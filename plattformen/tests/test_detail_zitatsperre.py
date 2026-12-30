"""S-1730: Zitatsperre. Gelesener Wortlaut aus dem Detailprotokoll wird auf jedem Ausgabeweg verweigert, die Fundstelle geht durch. Je Weg ein Test mit
Gegenfall."""
import contextlib
import importlib
import inspect
import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

from hilfe import FirmaTest
from test_launcher import LauferTest

import anfrage_vertraulich
import anfrage_weiterleitung
import aussen
import backlog
import bus
import detail
import dienstleister
import entscheidungspflicht
import fachreview
import falsches_claude
import freigabe
import invarianten
import kern
import launcher
import messlauf
import nachweis
import p2_halt
import p2_werkzeuge
import planung
import profile
import pruefung
import retro
import tickets
import werkstatt

# Wie die Eingabe eines Produzenten: Umbruch und Anführungszeichen stehen in der Tagesdatei maskiert.
WORTLAUT = "Der Grenzwert liegt bei siebzehn Einheiten\nund gilt \"nur\" für den verdeckten Fall B."
ZITAT = "Im Lauf stand: liegt bei Siebzehn Einheiten und gilt, nur für den verdeckten Fall."
KURZ = "liegt bei siebzehn Einheiten und"  # fünf Wörter: unter der Schwelle
PRUEFER = "qs-pruefer-1"
QUELLE = "toolu_01quelle"


QUELLMODULE = ("planung", "werkstatt", "invarianten", "entscheidungspflicht", "firmenwissen", "dienstleister")  # S-1748: backlog übernimmt ihre Werkzeuge
# S-1748: Nur so heißen Felder, die eine Ausnahme von der Sperre als Text oder Liste nehmen darf; bool, int und float tragen keinen Wortlaut.
KENNUNGSFELDER = frozenset((
    "an", "antrag_id", "aussenschritt_id", "bauend", "bereich", "code", "eintrag_id", "fachreviewer", "feature_id", "frist", "id", "planung_id",
    "produkt", "quelle", "schluessel", "sprint_id", "story", "story_id", "team", "termin_id", "ticket_id", "traeger", "verschiebung_id", "vorgaengerin",
    "vorgang", "zeitpunkt", "ziel",
))
# Diese Namen tragen anderswo Freitext (`bus.termin_anfragen`, `freigabe.freigabe_anfragen`): als Kennung nur an dem genannten Werkzeug.
KENNUNG_JE_WERKZEUG = {"backlog.vorschlag_arbeitsbaum": {"thema"}, "pruefung.anker_lesen": {"gegenstand"}}
GESCHALTET = (p2_werkzeuge, p2_halt)  # `server.py` ergänzt backlog um ihre Werkzeuge; sie stehen in keiner Liste WERKZEUGE


def schreibend(modul):
    """Name (`<Modul>.<Werkzeug>`) -> Funktion je schreibendem Werkzeug: die aus der Liste der Plattform, gleich aus welchem Modul, und die des Moduls."""
    gefunden = {}
    for funktion in [*getattr(modul, "WERKZEUGE", []), *getattr(modul, "GESCHALTET", []), *vars(modul).values()]:
        merkmale = getattr(funktion, "werkzeug", None)
        if isinstance(merkmale, dict) and not merkmale["liest"]:
            gefunden[f"{funktion.__module__}.{merkmale['name']}"] = funktion
    return gefunden


def ohne_sperre(modul):
    return {name for name, funktion in schreibend(modul).items() if not getattr(funktion, "zitatsperre", False)}


def mit_freitext(funktion):
    """Die Felder, die Wortlaut tragen können (fail-closed: alles, was nicht als Kennungsfeld oder Zahl erkennbar ist; ein `dict` immer)."""
    felder = inspect.signature(funktion).parameters.values()
    kennungen = KENNUNGSFELDER | KENNUNG_JE_WERKZEUG.get(f"{funktion.__module__}.{funktion.werkzeug['name']}", set())
    return {f.name for f in felder if f.annotation is dict or (f.annotation not in (bool, int, float) and f.name not in kennungen)}


def probewerkzeug(modul, funktion):
    werkzeug = kern.werkzeug("Probe")(funktion)
    werkzeug.__module__ = modul
    return werkzeug


class Gelesen:
    """Ein Satz eines Produzenten im Detailprotokoll, den der Prüfer gelesen hat."""

    def gelesen(self, agent="a1-autor-1", leser=PRUEFER, text=WORTLAUT):
        with self.als(agent):
            self.fundstelle = detail.satz_schreiben("Write", "pre", "erlaubt", {"file_path": "x.md", "content": text}, tool_use_id=QUELLE)
        if leser:
            with self.als(leser):
                detail.lesen_buchen({self.fundstelle.split("#")[0]})

    def gesperrt(self, antwort):
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "detail_zitat"), antwort)
        self.assertEqual(antwort["daten"]["fundstelle"], self.fundstelle)
        self.assertNotIn("siebzehn", str(antwort).casefold())


class Wege(Gelesen, FirmaTest):
    def bis_teampruefung(self):
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        return story

    def test_befund(self):
        story = self.bis_teampruefung()
        self.gelesen()
        with self.als(PRUEFER):
            self.gesperrt(backlog.befund(story, "meinung", text=ZITAT))
            self.gesperrt(backlog.befund(story, "meinung", text="Fundstelle", beleg=ZITAT))
            self.ok(backlog.befund(story, "meinung", text=f"Fundstelle {self.fundstelle}"))

    def test_urteil_und_notiz(self):
        story = self.bis_teampruefung()
        self.gelesen()
        with self.als(PRUEFER):
            self.gesperrt(backlog.aussen_pruefung(story, notiz=ZITAT))
            self.gesperrt(backlog.aussen_pruefung(story, messungen={"s1": {"status": "erfuellt", "beleg": ZITAT}}))
            self.ok(backlog.aussen_pruefung(story, notiz=f"Siehe {self.fundstelle}"))

    def test_rueckgabe(self):
        story = self.bis_teampruefung()
        self.gelesen()
        with self.als(PRUEFER):
            self.gesperrt(backlog.zurueckgeben(story, ZITAT, ursache="bau"))
            self.ok(backlog.zurueckgeben(story, f"Siehe {self.fundstelle}", ursache="bau"))

    def test_fachreview(self):
        story = self.story_berichtet()
        self.gelesen()
        with self.als(PRUEFER):
            self.gesperrt(fachreview.fachreview_abgeben(story, "security-org", "einwand", befunde=ZITAT))
            antwort = fachreview.fachreview_abgeben(story, "security-org", "einwand", befunde=f"Siehe {self.fundstelle}")
            self.assertNotEqual(antwort["grund"], "detail_zitat", antwort)

    def test_bus_nachricht_und_termin(self):
        story = self.story_bereit()
        self.gelesen()
        with self.als(PRUEFER):
            nachricht = self.ok(bus.code_senden("a1-po", "info.share", story))["id"]
            self.gesperrt(bus.inhalt_senden(nachricht, ZITAT))
            self.gesperrt(bus.termin_anfragen(["a1-po"], ZITAT))
            self.ok(bus.inhalt_senden(nachricht, f"Siehe {self.fundstelle}"))

    def test_entscheidung_und_ihre_pruefung(self):
        self.gelesen()
        felder = {"ebene": "agent", "titel": "Titel", "optionen": ["a", "b"], "entscheidung": "a", "begruendung": "Grund", "erwartung": "Erwartung",
                  "stichtag": "2030-01-01", "quellen": ["Quelle"], "bezug": "Bezug"}
        with self.als(PRUEFER):
            for feld in ("titel", "entscheidung", "begruendung", "erwartung", "bezug"):
                self.gesperrt(nachweis.entscheidung_buchen(**{**felder, feld: ZITAT}))
            self.gesperrt(nachweis.entscheidung_buchen(**{**felder, "quellen": [ZITAT]}))
            kennung = self.ok(nachweis.entscheidung_buchen(**{**felder, "quellen": [self.fundstelle]}))["id"]
            self.gesperrt(nachweis.entscheidung_pruefen(kennung, True, ZITAT))
            self.ok(nachweis.entscheidung_pruefen(kennung, True, f"Siehe {self.fundstelle}"))

    def test_pruefanker(self):
        self.gelesen()
        with self.als(PRUEFER):
            self.gesperrt(pruefung.anker_anlegen("S-1", ZITAT))

    def test_auf_felder_verteiltes_zitat(self):
        story = self.bis_teampruefung()
        self.gelesen()
        with self.als(PRUEFER):
            self.gesperrt(backlog.befund(story, "meinung", text="liegt bei siebzehn", beleg="Einheiten und gilt nur"))

    def test_uebernommene_werkzeuge(self):
        """S-1741: auch, was backlog und bus aus aussen, messlauf und retro übernehmen."""
        self.gelesen()
        with self.als(PRUEFER):
            self.gesperrt(aussen.aussenschritt_anlegen("probe", "S-1", ZITAT, "x"))
            self.gesperrt(aussen.aussenschritt_zurueckziehen("AS-1", ZITAT))
            self.gesperrt(aussen.aussenschritt_abschliessen("AS-1", notiz=ZITAT))
            self.gesperrt(aussen.aussenschritt_ablehnen("AS-1", ZITAT))
            self.gesperrt(aussen.go_pruefung_vermerken("AS-1", "einwand", ZITAT))
            self.gesperrt(aussen.aussen_uebernehmen("AS-1", "a", "S-1", 1, ZITAT))
            self.gesperrt(messlauf.messlauf_anfordern("S-1", auswahl=[ZITAT]))
            self.gesperrt(retro.lehre_buchen("A1", "PL-1", ZITAT, "x", "a1-po", "2030-01-01"))

    def test_werkzeuge_aus_planung_bis_dienstleister(self):
        """S-1748: Mit der Fundstelle statt des Zitats kommt kein detail_zitat."""
        self.gelesen()
        wege = (
            lambda t: planung.nicht_betroffen("PL-1", "Z-1", t),
            lambda t: planung.abhaengigkeit_anfragen("F-1", "F-2", t),
            lambda t: planung.abhaengigkeit_annehmen("AB-1", t),
            lambda t: planung.abhaengigkeit_ablehnen("AB-1", t),
            lambda t: planung.impuls_beantworten("IM-1", "abgelehnt", t),
            lambda t: planung.story_neu_schneiden("S-1", ["S-2"], t),
            lambda t: werkstatt.commit_erstellen("S-1", 1, "organisation", t),
            lambda t: werkstatt.commit_erstellen("S-1", 1, "organisation", "x", entfernen=[t]),
            lambda t: invarianten.invariante_setzen("F-1", "pfad_gesperrt", "organisation", ["x/"], t),
            lambda t: entscheidungspflicht.schritt_entscheidung_buchen("S-1", 1, "weg", "a", t, ["b"], ["c"], "d"),
            lambda t: dienstleister.teilauftrag_anlegen("S-1", "DL-1", ["auftrag.md"], "2030-01-01", "betrieb", 1.0, [t]),
            lambda t: tickets.ticket_beginnen("T-1", t),
            lambda t: tickets.ticket_loesen("T-1", t),
            lambda t: tickets.ticket_ablehnen("T-1", t),
            lambda t: tickets.ticket_wieder_oeffnen("T-1", "k1", t),
            lambda t: tickets.ticket_entfallen("T-1", t),
            lambda t: anfrage_vertraulich.anfrage_entwurf_anlegen("AT-1", t),
            lambda t: anfrage_weiterleitung.anfrage_klassifizieren("AT-1", "beratung", t),
        )
        with self.als(PRUEFER):
            for nummer, weg in enumerate(wege):
                with self.subTest(weg=nummer):
                    self.gesperrt(weg(ZITAT))
                    antwort = weg(f"Siehe {self.fundstelle}")
                    self.assertNotEqual(antwort.get("grund"), "detail_zitat", antwort)

    def test_geschaltete_werkzeuge_und_die_alte_fassung(self):
        """Die Werkzeuge, die der Server backlog nur unter Schaltern anbietet, und `planung.story_schneiden`, das in keiner Liste steht."""
        self.gelesen()
        wege = (
            lambda t: p2_werkzeuge.p2_beitrag_abgeben("PL-1", "F-1", t),
            lambda t: p2_werkzeuge.p2_impuls_geben("PL-1", "team", "a1", t),
            lambda t: p2_halt.p2_halt_melden("PL-1", ["F-1"], t),
            lambda t: p2_halt.p2_halt_beenden("H-1", t),
            lambda t: planung.story_schneiden("S-1", ["S-2"], t),
        )
        with self.als(PRUEFER):
            for nummer, weg in enumerate(wege):
                with self.subTest(weg=nummer):
                    self.gesperrt(weg(ZITAT))
                    antwort = weg(f"Siehe {self.fundstelle}")
                    self.assertNotEqual(antwort.get("grund"), "detail_zitat", antwort)

    def test_uebernommenes_werkzeug_ohne_sperre_faellt_auf(self):
        """Gegenfall (S-1741, S-1748): Ein schreibendes Werkzeug ohne Sperre in der Liste einer Plattform wird mit Modul und Werkzeug gemeldet, mit Sperre
        nicht; auch aus einem Modul, das dieser Test sonst nicht kennt."""
        def probe(grund: str):
            return {}

        for modul in ("aussen", *QUELLMODULE, "neues_modul"):
            for funktion, erwartet in ((probe, {f"{modul}.probe"}), (detail.ohne_zitat(probe), set())):
                with self.subTest(modul=modul, gemeldet=bool(erwartet)):
                    plattform = SimpleNamespace(__name__="backlog", WERKZEUGE=[probewerkzeug(modul, funktion)])
                    self.assertEqual(ohne_sperre(plattform), erwartet)

    def test_ausnahme_mit_freitextfeld_faellt_auf(self):
        """Gegenfall (S-1748): Ein Werkzeug mit `grund`, `text` oder `notiz` darf nicht in der Ausnahmeliste stehen."""
        def mit_grund(eintrag_id: str, grund: str):
            return {}

        def mit_text(text: str = ""):
            return {}

        def mit_notiz(notiz: list):
            return {}

        def mit_thema(thema: str):
            return {}

        def mit_gegenstand(gegenstand: str):
            return {}

        def mit_dict(ziel: dict):
            return {}

        def nur_kennung(eintrag_id: str, fence: int, entfernen: bool = False):
            return {}

        for funktion, erwartet in ((mit_grund, {"grund"}), (mit_text, {"text"}), (mit_notiz, {"notiz"}), (mit_thema, {"thema"}),
                                   (mit_gegenstand, {"gegenstand"}), (mit_dict, {"ziel"}), (nur_kennung, set())):
            self.assertEqual(mit_freitext(probewerkzeug("neues_modul", funktion)), erwartet, funktion.__name__)

    def test_jedes_schreibende_werkzeug_mit_freitext_traegt_die_sperre(self):
        """Die Werkzeuge des Profils der Prüfzelle: Wer keine Sperre trägt, steht hier mit Namen und nimmt nur Kennungen, Codes, Zeiten und Zahlen."""
        nur_kennungen = {
            "backlog.bereit_setzen", "backlog.release_kennzeichnen", "backlog.ziehen", "backlog.arbeitsbaum_anlegen", "backlog.vorschlag_arbeitsbaum",
            "backlog.story_besetzen", "backlog.nacharbeit_erledigen", "backlog.kriterium_zustimmen", "backlog.verwerfen_bestaetigen", "backlog.mangel_zustimmen",
            "backlog.planpruefung_lesen", "backlog.planpruefung_kriterium_lesen", "backlog.kriterium_traegt", "bus.code_senden", "bus.erledigen",
            "bus.termin_verschieben", "vorgaben.vorgabe_lesen", "pruefung.anker_lesen", "aussen.aussenschritt_beginnen",
            "planung.einheit_fertig", "planung.sprint_anlegen", "planung.story_einplanen", "planung.story_vorgaenger_setzen",
            "planung.story_vorgaenger_entfernen", "planung.sprint_schaetzen", "planung.team_fertig", "werkstatt.einarbeiten_anfordern",
            "firmenwissen.firmenwissen_beginnen", "firmenwissen.firmenwissen_lesen", "tickets.ticket_schliessen",
        }
        alle = {}
        for name in profile.PROFILE["pruefung_aussen"]["plattformen"]:
            alle.update(schreibend(importlib.import_module(name)))
        for modul in GESCHALTET:
            self.assertLessEqual({f"{modul.__name__}.{f.werkzeug['name']}" for f in modul.GESCHALTET}, set(schreibend(modul)))
            alle.update(schreibend(modul))
        ohne = {name for name, funktion in alle.items() if not getattr(funktion, "zitatsperre", False)}
        self.assertEqual(ohne - nur_kennungen, set())
        self.assertEqual(nur_kennungen - ohne, set(), "Ausnahme ohne Werkzeug oder mit Sperre")
        self.assertEqual({name: mit_freitext(alle[name]) for name in nur_kennungen if mit_freitext(alle[name])}, {})
        for modul in ("aussen", "messlauf", "planung", "werkstatt", "invarianten", "firmenwissen"):
            self.assertLessEqual(set(importlib.import_module(modul).WERKZEUGE), set(backlog.WERKZEUGE), modul)
        self.assertLessEqual({entscheidungspflicht.schritt_entscheidung_buchen, dienstleister.teilauftrag_anlegen}, set(backlog.WERKZEUGE))
        self.assertLessEqual(set(retro.WERKZEUGE), set(bus.WERKZEUGE))

    def test_freigabeanfrage(self):
        self.gelesen()
        felder = {"was": "Etwas tun", "warum": "Warum", "risiko": "R1", "rollback": "Zurück", "nachweis": "Beleg"}
        with self.als(PRUEFER):
            self.gesperrt(freigabe.freigabe_anfragen("aktion", **{**felder, "warum": ZITAT}, gegenstand={"frei": "x"}))
            self.gesperrt(freigabe.freigabe_anfragen("aktion", **felder, gegenstand={"frei": ZITAT}))
            antwort = freigabe.freigabe_anfragen("aktion", **{**felder, "nachweis": self.fundstelle}, gegenstand={"frei": "x"})
            self.assertNotEqual(antwort["grund"], "detail_zitat", antwort)


class Grenzen(Gelesen, FirmaTest):
    def fund(self, wert, agent=PRUEFER):
        return detail.zitat_fundstelle(agent, wert)

    def test_ohne_lesen_keine_sperre(self):
        self.gelesen(leser="")
        self.assertEqual(self.fund(ZITAT), "")
        with self.als(PRUEFER):
            detail.lesen_buchen({"aufrufe"})  # trägt keinen Inhalt
        self.assertEqual(self.fund(ZITAT), "")

    def test_lesen_des_ordners_umfasst_jeden_tag(self):
        self.gelesen(leser="")
        with self.als(PRUEFER):
            detail.lesen_buchen({"alle"})
        self.assertEqual(self.fund(ZITAT), self.fundstelle)

    def test_nur_wer_gelesen_hat(self):
        self.gelesen()
        self.assertEqual(self.fund(ZITAT), self.fundstelle)
        for agent in ("a1-po", "a1-autor-1", "gibt-es-nicht"):
            self.assertEqual(self.fund(ZITAT, agent), "", agent)

    def test_eigene_saetze_kurze_stuecke_und_fundstellen_gehen_durch(self):
        self.gelesen()
        self.assertEqual(self.fund(KURZ), "")
        self.assertEqual(self.fund(f"{self.fundstelle} L-12 plattformen/detail.py:10"), "")
        eigen = "Diesen Satz hat der Prüfer selbst in seinem Aufruf geschrieben."
        with self.als(PRUEFER):
            detail.satz_schreiben("mcp__backlog__befund", "pre", "erlaubt", {"text": eigen}, tool_use_id="toolu_02eigen")
        self.assertEqual(self.fund(eigen), "")

    def test_anfuehrungszeichen_im_wort_maskiert_und_nicht(self):
        code = 'if werte["a"] and werte["b"] or liste["c"] == ziel["d"] then ende'
        self.gelesen(text=code)
        for zitat in (code, code.replace('"', '\\"'), code.replace('"', '\\\\\\"')):
            self.assertEqual(self.fund(zitat), self.fundstelle, zitat)

    def test_nach_dem_lesen_entstandene_saetze_sperren_nicht(self):
        self.gelesen()
        datei = detail.tagesdatei(self.fundstelle.split("#")[0])
        satz = json.loads(datei.read_text(encoding="utf-8").splitlines()[0])
        zeit = datetime.fromisoformat(satz["ts"])
        for minuten, erwartet in ((5, self.fundstelle), (60, "")):
            datei.write_text(json.dumps({**satz, "ts": (zeit + timedelta(minutes=minuten)).isoformat()}) + "\n", encoding="utf-8")
            self.assertEqual(self.fund(ZITAT), erwartet, minuten)
        datei.write_text(json.dumps({**satz, "ts": "kaputt"}) + "\n", encoding="utf-8")
        self.assertEqual(self.fund(ZITAT), self.fundstelle, "ohne lesbare Zeit gilt die Sperre")

    def test_wortlaut_eines_kriteriums_geht_durch(self):
        messbar = "Muss: Der Prüfer nennt zu jedem einzelnen Weg genau eine eigene Fundstelle."
        self.gelesen(text=messbar + " " + WORTLAUT)
        self.assertEqual(self.fund(messbar), self.fundstelle)
        with contextlib.closing(kern.verbinden()) as db:
            felder = [z["name"] for z in db.execute("PRAGMA table_info(kriterien)") if z["notnull"] or z["pk"]]
            werte = {**{f: "x" for f in felder}, "version": 1, "messbar": messbar}
            db.execute("PRAGMA foreign_keys = OFF")
            db.execute(f"INSERT INTO kriterien ({', '.join(werte)}) VALUES ({', '.join('?' * len(werte))})", list(werte.values()))
        self.assertEqual(self.fund(messbar), "")
        self.assertEqual(self.fund(messbar + " " + ZITAT), self.fundstelle)

    def test_kaputte_zeile_und_unlesbare_datei_oeffnen_die_sperre_nicht(self):
        self.gelesen()
        datei = detail.tagesdatei(self.fundstelle.split("#")[0])
        datei.write_bytes(datei.read_bytes().rstrip()[:-1] + b"\n")
        self.assertEqual(self.fund(ZITAT), datei.stem)
        with mock.patch.object(type(datei), "read_bytes", side_effect=PermissionError("x")), self.assertRaises(PermissionError):
            self.fund(ZITAT)
        datei.unlink()  # nach der Frist gelöscht
        self.assertEqual(self.fund(ZITAT), "")

    def test_laufbericht_felder_und_verweigerungen(self):
        self.gelesen()
        ergebnis = {"result": ZITAT, "subtype": "success", "total_cost_usd": 1.0,
                    "permission_denials": [{"tool_name": "Write", "tool_input": {"content": ZITAT}}, {"tool_name": "Read", "tool_input": {"file_path": "a"}}]}
        detail.lauf_sperren(PRUEFER, ergebnis)
        self.assertIn(self.fundstelle, ergebnis["result"])
        self.assertNotIn("siebzehn", str(ergebnis).casefold())
        self.assertEqual((ergebnis["subtype"], ergebnis["total_cost_usd"]), ("success", 1.0))
        self.assertEqual(ergebnis["permission_denials"][1]["tool_input"], {"file_path": "a"})

    def test_laufbericht_ohne_pruefbarkeit_bleibt_leer(self):
        ergebnis = {"result": ZITAT}
        with mock.patch.object(detail, "zitat_fundstelle", side_effect=OSError("x")):
            detail.lauf_sperren(PRUEFER, ergebnis)
        self.assertNotIn("Fall", ergebnis["result"])


class Laufbericht(Gelesen, LauferTest):
    """Der Weg durch `launcher.lauf`: Antwort und `ergebnis.json`."""

    def setUp(self):
        super().setUp()
        roh = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))  # der Läufer wird zur Prüfstelle: nur K5 kann gelesen haben
        agenten = roh["agents"]
        paare = agenten.items() if isinstance(agenten, dict) else ((a.get("id"), a) for a in agenten)
        dict(paare)["a1-autor-1"]["chain_link"] = "K5"
        kern.modell_pfad().write_text(json.dumps(roh, ensure_ascii=False), encoding="utf-8")
        self.budget()
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=ZITAT))

    def test_laufbericht(self):
        self.gelesen(agent="a1-po", leser="a1-autor-1")
        daten = self.ok(launcher.lauf("a1-autor-1", "x"))
        self.assertIn(self.fundstelle, daten["result"])
        datei = kern.laufzeit() / "laeufe" / daten["run"] / "ergebnis.json"
        self.assertNotIn("iebzehn", datei.read_text(encoding="utf-8"))

    def test_ohne_lesen_bleibt_der_bericht(self):
        self.gelesen(agent="a1-po", leser="")
        self.assertEqual(self.ok(launcher.lauf("a1-autor-1", "x"))["result"], ZITAT)
