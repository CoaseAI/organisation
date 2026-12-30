"""S-1500 (Z-52, Vorlage v0.4 k2): Teilauftrag anlegen. Je Weigerung ein Negativtest, der Schalter `teilauftrag_anlegen` (ausgeliefert aus, nur der Gründer),
und (Bau 6) die Verengung von `security_review` im Register eines Firmenprodukts allein durch den Gründer."""
import copy
import datetime
import json
import os
import unittest
from unittest import mock

import yaml

from hilfe import FirmaTest
from test_dienstleister_register import MODELL, PARTNER, linter
from test_handlung_weg import architekt
from test_prueflauf import PRODUKT, PrueflaufTest
from test_zustimmung import ZustimmungTest

import aussen
import backlog
import buchung
import dienstleister
import integration
import kern
import launcher
import prueflauf

FERN = "2099-01-01T12:00:00+00:00"
ID = MODELL["id"]


class Teilauftrag(FirmaTest):
    def setUp(self):
        super().setUp()
        self.register(MODELL)
        self.einheiten(["A"])

    def _modelldatei(self, name, inhalt):
        pfad = self.home / "geruest" / "model" / name
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text(yaml.safe_dump(inhalt, allow_unicode=True), encoding="utf-8")

    def register(self, *eintraege):
        self._modelldatei("dienstleister.yaml", {"dienstleister": list(eintraege)})

    def einheiten(self, liste, hoechstens=1):
        self._modelldatei("dienstleister_einheiten.yaml", {"einheiten": liste, "offene_teilauftraege_je_dienstleister": hoechstens})

    def einschalten(self):
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.TEILAUFTRAG_SCHALTER, "Probe"))

    def story(self, pruefung="unittest", budget=1000.0):
        """Eine bereite Story der Einheit A, das gesetzte Zielbudget ihres Ziels auf `budget`; der Schalter ist an."""
        story = self.story_bereit(pruefung=pruefung)
        with kern.transaktion() as db:
            self.ziel = buchung.ziel_von(db, story)
            db.execute("UPDATE ziel_budgets SET betrag_eur = ? WHERE ziel = ?", (budget, self.ziel))
        self.einschalten()
        return story

    def anlegen(self, story, agent="einheit-a-po", **anders):
        angaben = {"story": story, "dienstleister": ID, "paket": [], "frist": FERN, "topf": "betrieb", "teilbudget_eur": 50.0, "kriterien": ["Liefert die Datei"]}
        angaben.update(anders)
        with self.als(agent):
            return dienstleister.teilauftrag_anlegen(**angaben)

    def zahl(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM dienstleister_teilauftraege").fetchone()[0]

    def verweigert(self, antwort, grund):
        antwort = self.nein(antwort, grund)
        self.assertEqual(self.zahl(), 0)
        return antwort

    def test_e_po_legt_an(self):
        story = self.story()
        daten = self.ok(self.anlegen(story, paket=["auftrag.md"]))
        with kern.lesen() as db:
            zeile = dict(db.execute("SELECT * FROM dienstleister_teilauftraege WHERE id = ?", (daten["id"],)).fetchone())
        self.assertEqual((zeile["story"], zeile["dienstleister"], zeile["einheit"], zeile["ziel"], zeile["status"], zeile["von"]),
                         (story, ID, "A", self.ziel, "offen", "einheit-a-po"))
        self.assertEqual(json.loads(zeile["paket"]), ["auftrag.md"])
        kette = self.letzter("dienstleister.teilauftrag_anlegen")["daten"]
        self.assertEqual((kette["id"], kette["teilbudget_eur"]), (daten["id"], 50.0))
        self.assertNotIn("Liefert die Datei", json.dumps(self.kette(), ensure_ascii=False).split("dienstleister.teilauftrag_anlegen")[-1])

    def test_schalter_aus_und_nur_der_gruender(self):
        story = self.story_bereit(pruefung="unittest")
        self.verweigert(self.anlegen(story), "teilauftrag_anlegen_aus")

        def schalten(mensch="gruender", funktion=backlog.k9_einschalten_mensch):
            return funktion(mensch, backlog.TEILAUFTRAG_SCHALTER, "Probe")

        for agent in ("stabs-agent", "unternehmensarchitekt", "einheit-a-po"):
            with self.als(agent):
                self.nein(schalten(), "nur_gruender_terminal")
        with self.als(None):
            self.nein(schalten("sparring"), "nur_gruender_terminal")
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with kern.im_kontext(architekt(art)):
                self.nein(schalten(), "nur_gruender_terminal")
        self.assertFalse(backlog.schalter_an(backlog.TEILAUFTRAG_SCHALTER))
        self.einschalten()
        with self.als("stabs-agent"):
            self.nein(schalten(funktion=backlog.k9_ausschalten_mensch), "nur_gruender_terminal")
        with self.als(None):
            self.ok(schalten(funktion=backlog.k9_ausschalten_mensch))
        self.verweigert(self.anlegen(story), "teilauftrag_anlegen_aus")

    def test_bestandsschritt_bleibt_bei_ausgeschaltetem_schalter_abschliessbar(self):
        story = self.story_bereit()
        with self.als("a1-po"):
            schritt = self.ok(aussen.aussenschritt_anlegen("werkzeug", story, "Werkzeug bauen und starten", "Protokoll der Ausgabe", wirkung="keine"))["id"]
        self.assertFalse(backlog.schalter_an(backlog.TEILAUFTRAG_SCHALTER))
        with self.als(None):
            self.ok(aussen.abschliessen_mensch("gruender", schritt, notiz="erledigt"))

    def test_nur_der_e_po_einer_zugelassenen_einheit(self):
        story = self.story()
        for agent in ("a1-po", "a1-autor-1", "stabs-agent", "unternehmensarchitekt", "einheit-a-teamcoach", "einheit-q-po"):
            with self.subTest(agent=agent):
                self.verweigert(self.anlegen(story, agent), "nur_e_po")
        self.einheiten([])
        self.verweigert(self.anlegen(story), "nur_e_po")
        self.einheiten(["A", "Q"])
        self.verweigert(self.anlegen(story, "einheit-q-po"), "ausserhalb_einheit")
        (self.home / "geruest" / "model" / "dienstleister_einheiten.yaml").unlink()
        self.verweigert(self.anlegen(story), "dienstleister_einheiten_unlesbar")

    def test_agb_pruefung_von_q6_mit_datum_vor_der_einbindung(self):
        story = self.story()
        heute = datetime.date.fromisoformat(kern.jetzt_iso()[:10])
        gut = MODELL["agb_pruefung"]
        faelle = {"fehlt": None, "pruefer_nicht_q6": {**gut, "pruefer": "a1-po"}, "datum_fehlt": {**gut, "datum": "bald"},
                  "datum_nicht_vor_einbindung": {**gut, "datum": heute.isoformat()}}
        for ursache, agb in faelle.items():
            with self.subTest(ursache=ursache):
                self.register({**MODELL, "agb_pruefung": agb})
                antwort = self.verweigert(self.anlegen(story), "agb_pruefung_fehlt")
                self.assertEqual(antwort["daten"]["ursache"], ursache)
        self.register({**MODELL, "agb_pruefung": {**gut, "datum": (heute + datetime.timedelta(days=1)).isoformat()}})
        self.verweigert(self.anlegen(story), "agb_pruefung_fehlt")
        self.register({**MODELL, "agb_pruefung": {**gut, "datum": (heute - datetime.timedelta(days=1)).isoformat()}})
        self.ok(self.anlegen(story))

    def test_dienstleister_unbekannt_gesperrt_oder_schon_belegt(self):
        story = self.story()
        self.verweigert(self.anlegen(story, dienstleister="niemand"), "dienstleister_unbekannt")
        with kern.transaktion() as db:
            db.execute("INSERT INTO dienstleister_sperren (dienstleister, grund, von, ts) VALUES (?, 'Probe', 'mensch:gruender', ?)", (ID, kern.jetzt_iso()))
        self.verweigert(self.anlegen(story), "dienstleister_gesperrt")
        with kern.transaktion() as db:
            db.execute("DELETE FROM dienstleister_sperren")
        self.ok(self.anlegen(story))
        self.nein(self.anlegen(story), "teilauftrag_offen")
        self.assertEqual(self.zahl(), 1)

    def test_angaben(self):
        story = self.story()
        faelle = (({"teilbudget_eur": 0.0}, "teilbudget_fehlt"), ({"teilbudget_eur": -5.0}, "teilbudget_fehlt"), ({"teilbudget_eur": None}, "teilbudget_fehlt"),
                  ({"teilbudget_eur": float("nan")}, "teilbudget_fehlt"), ({"frist": "2000-01-01"}, "frist_ungueltig"), ({"frist": "bald"}, "frist_ungueltig"),
                  ({"topf": "steuerung"}, "topf_ungueltig"), ({"kriterien": []}, "pflichtfeld_leer:kriterien"), ({"kriterien": [" "]}, "pflichtfeld_leer:kriterien"),
                  ({"paket": ["../a.md"]}, "paket_ungueltig"), ({"paket": ["/etc/passwd"]}, "paket_ungueltig"), ({"story": "S-9999"}, "story_unbekannt"))
        for anders, grund in faelle:
            with self.subTest(anders=anders):
                self.verweigert(self.anlegen(anders.pop("story", story), **anders), grund)

    def test_datenklasse(self):
        story = self.story()
        antwort = self.verweigert(self.anlegen(story, paket=["produkte/coaseAI/README.md"]), "datenklasse_ueber_max")
        self.assertEqual(antwort["daten"]["klasse"], "ohne_klasse")
        with mock.patch.object(dienstleister, "datenklasse", return_value="intern-unkritisch"):
            self.verweigert(self.anlegen(story, paket=["a.md"]), "datenklasse_ueber_max")
        with mock.patch.object(dienstleister, "datenklasse", return_value="oeffentlich"):
            self.assertEqual(self.ok(self.anlegen(story, paket=["a.md"]))["paket"], ["auftrag.md", "a.md"])

    def test_zielbudget(self):
        story = self.story(budget=100.0)
        self.verweigert(self.anlegen(story, teilbudget_eur=100.01), "teilbudget_ueber_rest")
        with mock.patch.object(launcher, "aktive_laeufe", return_value=[{"topf": "betrieb", "ziel": self.ziel, "max_usd": 50.0}]):
            self.verweigert(self.anlegen(story, teilbudget_eur=60.0), "teilbudget_ueber_rest")
        self.einheiten(["A"], hoechstens=5)
        self.ok(self.anlegen(story, teilbudget_eur=60.0))
        self.nein(self.anlegen(story, teilbudget_eur=40.01), "teilbudget_ueber_rest")  # das offene Teilbudget bindet
        self.ok(self.anlegen(story, teilbudget_eur=40.0))
        with kern.transaktion() as db:
            db.execute("DELETE FROM ziel_budgets WHERE ziel = ? AND topf = 'weiterentwicklung'", (self.ziel,))
        self.nein(self.anlegen(story, topf="weiterentwicklung", teilbudget_eur=1.0), "zielbudget_fehlt")

    def test_story_ohne_pruefkriterium(self):
        self.verweigert(self.anlegen(self.story(pruefung="")), "pruefkriterium_fehlt")

    def test_partner_nur_fuer_sein_team(self):
        story = self.story()
        self.register(PARTNER)
        self.verweigert(self.anlegen(story, dienstleister=PARTNER["id"]), "falsches_team")
        self.register({**PARTNER, "team": "A1"})
        self.ok(self.anlegen(story, dienstleister=PARTNER["id"]))

    def test_einheit_o_und_produkt_organisation(self):
        story = self.story()
        modell = copy.deepcopy(kern.modell())
        modell["teams"]["A1"]["produkte"] = ["organisation"]
        with mock.patch.object(kern, "modell", return_value=modell):
            self.verweigert(self.anlegen(story), "teilauftrag_ausgeschlossen")
        with mock.patch.object(prueflauf, "koepfe", return_value=[{"produkt": "organisation", "commit": "x"}]):
            self.verweigert(self.anlegen(story), "teilauftrag_ausgeschlossen")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET einheit = 'O' WHERE id = ?", (story,))
        self.verweigert(self.anlegen(story), "teilauftrag_ausgeschlossen")

    def test_security_pfade_aus_modell_und_register_der_firma(self):
        story = self.story()
        pfad = self.home / "laufzeit" / "modell.json"
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        modell["platforms"]["fachreviews"] = [{"id": "sec-modell", "produkt": "coaseAI", "faehigkeit": "security_review", "pfade": ["src/*"], "quelle": "Probe"}]
        pfad.write_text(json.dumps(modell), encoding="utf-8")
        register = kern.overlay_produkte_ordner() / "firmenprodukt.json"
        register.parent.mkdir(parents=True, exist_ok=True)
        register.write_text(json.dumps({"produkt": "firmenprodukt", "pruefungen": [], "fachreviews": [
            {"id": "sec-firma", "faehigkeit": "security_review", "pfade": ["geheim/*"], "quelle": "Probe"}]}), encoding="utf-8")
        for produkt, datei, regel in (("coaseAI", "src/a.py", "sec-modell"), ("firmenprodukt", "geheim/b.md", "sec-firma")):
            with self.subTest(regel=regel), mock.patch.object(prueflauf, "koepfe", return_value=[{"produkt": produkt, "commit": "x"}]), \
                    mock.patch.object(integration, "geaenderte_dateien", return_value=["README.md", datei]):
                antwort = self.verweigert(self.anlegen(story), "teilauftrag_ausgeschlossen")
                self.assertEqual(antwort["daten"]["regel"], regel)
        with mock.patch.object(prueflauf, "koepfe", return_value=[{"produkt": "coaseAI", "commit": "x"}]):
            with mock.patch.object(integration, "geaenderte_dateien", return_value=None):
                self.assertEqual(self.verweigert(self.anlegen(story), "teilauftrag_ausgeschlossen")["daten"]["ursache"], "diff_nicht_lesbar")
            with mock.patch.object(integration, "geaenderte_dateien", return_value=["README.md"]):
                self.ok(self.anlegen(story))


class Verengen(PrueflaufTest):
    """Bau 6: Fällt im Register eines Firmenprodukts eine Regel mit security_review weg oder erfasst sie weniger Pfade, ist das Nur der Gründer."""

    REGEL = "sec-neu|security_review|a/*,b/*"

    def setUp(self):
        super().setUp()
        kern.konfiguration_setzen(git_name="Firma", git_email="firma@example.invalid")
        with self.als(None):
            self.ok(integration.produkt_anlegen_mensch("gruender", PRODUKT))
            self.ok(self.regeln([self.REGEL]))

    def register(self):
        return json.loads((kern.overlay_ordner() / "produkte" / f"{PRODUKT}.json").read_text(encoding="utf-8"))

    def regeln(self, fachreviews, mensch="gruender"):
        return integration.produkt_regeln_mensch(mensch, PRODUKT, None, fachreviews)

    def verweigert_je_weg(self, fachreviews):
        vorher = self.register()
        with self.als(None):
            self.nein(self.regeln(fachreviews, "sparring"), "nur_gruender_terminal")
        for agent in ("stabs-agent", "unternehmensarchitekt"):
            with self.als(agent):
                self.nein(self.regeln(fachreviews))
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with kern.im_kontext(architekt(art)):
                self.nein(self.regeln(fachreviews), "nur_gruender_terminal")
        with self.als("stabs-agent"), mock.patch.dict(os.environ, {"COASE_SITZUNG": "sitzung-1"}):
            self.nein(self.regeln(fachreviews))  # Stab-Sitzung ohne Klausel
            with mock.patch.object(kern, "mensch_pruefen", return_value="mensch:gruender"):  # mit Klausel: das Tor der Sitzung ließe durch
                self.nein(self.regeln(fachreviews), "nur_gruender_terminal")
        self.assertEqual(self.register(), vorher)

    def test_regel_entfernt(self):
        self.verweigert_je_weg([])

    def test_pfade_bei_gleicher_id_verengt(self):
        self.verweigert_je_weg(["sec-neu|security_review|a/*"])

    def test_erweitern_bleibt_und_der_nachweis_nennt_die_pfade(self):
        with self.als(None):
            self.ok(self.regeln(["sec-neu|security_review|a/*,b/*,c/*"]))
        self.assertEqual(self.letzter("integration.produkt_regeln")["daten"]["security_pfade"],
                         {"vorher": {"sec-neu": ["a/*", "b/*"]}, "nachher": {"sec-neu": ["a/*", "b/*", "c/*"]}})

    def test_der_gruender_darf_verengen(self):
        with self.als(None):
            self.ok(self.regeln([]))
        self.assertEqual(self.register()["fachreviews"], [])


class Zugelassene(unittest.TestCase):
    """LR36: model/dienstleister_einheiten.yaml."""

    def test_befunde(self):
        befunde = linter().dienstleister_einheiten_befunde
        je = "offene_teilauftraege_je_dienstleister"
        self.assertEqual(befunde({"einheiten": ["A"], je: 1}, {"A": {}, "O": {}}), [])
        for inhalt in ({"einheiten": ["X"], je: 1}, {"einheiten": ["O"], je: 1}, {"einheiten": [], je: 0}, {"einheiten": []}):
            with self.subTest(inhalt=inhalt):
                self.assertEqual(len(befunde(inhalt, {"A": {}, "O": {}})), 1)


class Rahmen(ZustimmungTest):
    def test_zugelassene_einheiten_brauchen_die_freigabe_des_gruenders(self):
        dateien = {"model/dienstleister_einheiten.yaml": "einheiten: [A]\noffene_teilauftraege_je_dienstleister: 1\n"}
        antwort = self.nein(self.zustimmen(self.version(dateien)), "ausserhalb_rahmen")
        self.assertEqual(self.regeln(antwort), ["A5"])


if __name__ == "__main__":
    unittest.main()
