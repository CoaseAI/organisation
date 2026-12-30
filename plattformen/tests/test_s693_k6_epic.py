"""S-693 (Z-38 A-k6, Feature F-178, k1; Träger k6-Epic, k6-Negativ): Kriterienänderung 4. Epic durch den E-PO, Fortsetzen über die Grenze und Verwerfen eines
Features bei Neuplanung durch den Architekten, Rollentrennung bei Vier-Augen-Prozessen und Codes mit Decke `decke` außer an Zieltoren.

Jede neue Befugnis hängt an einem eigenen Schalter des Gründers (`prozesse.K6_SCHALTER`), ausgeliefert aus; eingeschaltet wird nur in der Fixture über den Weg
des Gründers im eigenen Terminal. Das Fortsetzen über die Grenze ist kein neues Recht (Antwort A3): Der Test belegt den bestehenden Weg unter einem
Dauerauftrag. Daueraufträge sind Fixtures in der Datenbank des Tests, nie echte; DA-2 ist widerrufen, Grundlage ist ein Dauerauftrag mit passendem Umfang."""
import contextlib
import contextvars
import importlib.util
import io
import json
import os
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest
from test_handlung_weg import architekt

from test_backlog import fortsetzungen_verbrauchen  # noqa: E402
import backlog
import bus
import cli
import dauerauftrag
import ergebnisse
import freigabe
import handlung_weg
import kern
import planung
import prozesse

SCHALTER = prozesse.K6_SCHALTER  # am alten Stand fehlt der Schalter: Jeder Test dieser Datei ist dort rot
GRUND = "Entscheidung des Gründers 03.12., Kriterienänderung 4"
TEXT = dict(was="Epic", fuer_wen="Kunden", wozu="Nutzen", konsequenz="Lücke", qualitaet="hoch")
EPIC_KRITERIEN = [{"schluessel": "e1", "messbar": "Muss: Umsatz > 0", "pruefart": "zahl"}]
TEXTE = dict(was="Was", warum="Warum", risiko="R1", rollback="Zurück", nachweis="Beleg")
DECKE = "decision.request.option"  # Code mit Decke `decke` im Testmodell, kein Zieltor
ZIELTOR_CODE = "incident.report.first"  # ebenso, als Zieltor eingetragen


def architekt_da(kennung):
    """Der Weg des Architekten unter dem Dauerauftrag `kennung`, wie `dauerauftrag.als_architekt` ihn setzt."""
    return {**architekt("dauerauftrag"), "herkunft": f"dauerauftrag:{kennung}", "auftrag": {"art": "dauerauftrag", "id": kennung}, "architekt_weg": "verwerfen"}


class Aufbau(FirmaTest):
    def schalten(self, schalter, an=True, grund=GRUND, mensch="gruender"):
        with self.als(None):
            aufruf = prozesse.k6_einschalten_mensch if an else prozesse.k6_ausschalten_mensch
            return aufruf(mensch, schalter, grund)

    def ein(self, schalter):
        return self.ok(self.schalten(schalter))["id"]

    def aus(self, schalter):
        return self.ok(self.schalten(schalter, an=False, grund="Befund"))["id"]

    def schalter(self, schalter):
        with kern.lesen() as db:
            return prozesse.k6_schalter(db, schalter)

    def zieltore_setzen(self, prozess_kennungen=(), codes=()):
        with self.als(None):
            return self.ok(prozesse.zieltore_setzen_mensch("gruender", list(prozess_kennungen), list(codes), GRUND))

    def sql(self, befehl, *werte):
        with kern.transaktion() as db:
            db.execute(befehl, werte)

    def wert(self, befehl, *werte):
        with kern.lesen() as db:
            zeile = db.execute(befehl, werte).fetchone()
        return zeile[0] if zeile is not None else None

    def eintrag(self, ebene, parent, status, einheit="A"):
        """Ein Eintrag ohne Planung, direkt angelegt (Fixture)."""
        with kern.transaktion() as db:
            return backlog._einfuegen(db, ebene, parent, ebene.capitalize(), "Nutzer", "Nutzen", "Lücke", "hoch", einheit, None, "1", status, "einheit-a-po")

    def status(self, kennung):
        return self.wert("SELECT status FROM eintraege WHERE id = ?", kennung)

    def da_erteilen(self, *umfang):
        with self.als(None):
            return self.ok(dauerauftrag.erteilen_mensch("gruender", list(umfang)))["id"]

    def k6_kette(self, art):
        return [e for e in self.kette() if e["art"] == art and e["ergebnis"] == "DECIDED"]


class S693Schalter(Aufbau):
    def test_s693_aus_bleibt_aus(self):
        """Ausgeliefert: keine Zeile je Schalter, also aus; keine Zieltor-Liste, also streng."""
        self.assertEqual(SCHALTER, ("epic_e_po", "feature_verwerfen_architekt", "zweites_auge_rolle"))
        for schalter in SCHALTER:
            self.assertIsNone(self.schalter(schalter))
        self.assertEqual(self.wert("SELECT COUNT(*) FROM k6_rechte_schalter"), 0)
        self.assertFalse(prozesse.zieltore_pfad().exists())
        self.assertIsNone(prozesse.zieltore())
        with kern.lesen() as db:
            self.assertIsNone(prozesse.k6_schalter(db, "gibt_es_nicht"))
            self.assertIsNone(prozesse.zweites_auge_pruefen(db, "PZ-1", "a1-autor-1", "a1-teamcoach"))

    def test_s693_gruender_schaltet_ein_und_aus(self):
        """Nur der Gründer im eigenen Terminal schaltet, mit Grund; der Grund steht nicht in der Kette. Die Schalter sind getrennt. Ein Stand, der nicht genau
        `an` ist, gilt als aus."""
        kennung = self.ein(prozesse.EPIC_E_PO)
        self.assertTrue(kennung.startswith("K6R-"))
        self.assertEqual(self.schalter(prozesse.EPIC_E_PO), kennung)
        self.assertIsNone(self.schalter(prozesse.FEATURE_VERWERFEN_ARCHITEKT), "die Schalter sind getrennt")
        eintrag = self.letzter("prozesse.k6_einschalten")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["schalter"], eintrag["daten"]["stand"]),
                         ("mensch:gruender", kennung, prozesse.EPIC_E_PO, "an"))
        self.assertNotIn(GRUND, json.dumps(eintrag["daten"], ensure_ascii=False))
        self.aus(prozesse.EPIC_E_PO)
        self.assertIsNone(self.schalter(prozesse.EPIC_E_PO))
        self.assertEqual(self.letzter("prozesse.k6_ausschalten")["agent"], "mensch:gruender")
        for grund in ("", "  ", None):
            with self.subTest(grund=grund):
                self.nein(self.schalten(prozesse.EPIC_E_PO, grund=grund), "pflichtfeld_leer:grund")
        self.nein(self.schalten("alles"), "schalter_unbekannt")
        self.ein(prozesse.FEATURE_VERWERFEN_ARCHITEKT)
        for stand in ("AN", "an ", "ein", ""):
            with self.subTest(stand=stand):
                self.sql("INSERT INTO k6_rechte_schalter (id, schalter, stand, grund, mensch, ts) VALUES (?, ?, ?, 'g', 'gruender', ?)",
                         f"K6R-9{len(stand)}{stand.strip()}", prozesse.FEATURE_VERWERFEN_ARCHITEKT, stand, kern.jetzt_iso())
                self.assertIsNone(self.schalter(prozesse.FEATURE_VERWERFEN_ARCHITEKT))

    def test_s693_kein_agentenweg_setzt_den_schalter(self):
        """Weder der Weg des Architekten (Chat, Dauerauftrag, Vollmacht) noch die Stab-Sitzung, ein Agent der Firma im Lauf, das Sparring oder ein Wert in der
        Konfiguration schalten ein oder aus."""
        for aufruf in (prozesse.k6_einschalten_mensch, prozesse.k6_ausschalten_mensch):
            for schalter in SCHALTER:
                for art in ("chat", "dauerauftrag", "vollmacht"):
                    with self.subTest(aufruf=aufruf.__name__, schalter=schalter, art=art), kern.im_kontext(architekt(art)):
                        self.assertEqual(self.nein(aufruf("gruender", schalter, GRUND), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
                for agent in ("stabs-agent", "unternehmensarchitekt", "einheit-a-po", "a1-po"):
                    with self.subTest(aufruf=aufruf.__name__, schalter=schalter, agent=agent), self.als(agent):
                        self.nein(aufruf("gruender", schalter, GRUND), "nur_gruender_terminal")
                with self.als_sitzung("stabs-agent"), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-1"}):
                    self.assertEqual(self.nein(aufruf("gruender", schalter, GRUND), "nur_gruender_terminal")["daten"]["weg"], "sitzung")
                with self.als(None):
                    self.nein(aufruf("sparring", schalter, GRUND), "nur_gruender_terminal")
        kern.konfiguration_setzen(epic_e_po="an", feature_verwerfen_architekt="an", zweites_auge_rolle="an", k6_rechte_schalter="an")
        for schalter in SCHALTER:
            self.assertIsNone(self.schalter(schalter))
        self.assertEqual(self.wert("SELECT COUNT(*) FROM k6_rechte_schalter"), 0)
        self.assertEqual(self.k6_kette("prozesse.k6_einschalten"), [])


class S693Epic(Aufbau):
    """k1: Der E-PO legt Epics an und nimmt sie ab (3.2, 3.8)."""

    def setUp(self):
        super().setUp()
        self.ziel = self.ziel_bereit()
        self.feature = self.eintrag("feature", self.ziel, "bereit")  # die Einheit A hat ein Feature unter dem Ziel

    def anlegen(self, agent="einheit-a-po", parent=None, kriterien=None):
        with self.als(agent):
            return backlog.epic_anlegen_e_po(parent or self.ziel, **TEXT, kriterien=EPIC_KRITERIEN if kriterien is None else kriterien)

    def abnehmen(self, epic, agent="einheit-a-po"):
        with self.als(agent):
            return backlog.epic_abnehmen_e_po(epic)

    def epic_des_gruenders(self):
        with self.als(None):
            return self.ok(backlog.epic_anlegen_mensch("gruender", self.ziel, **TEXT, kriterien=EPIC_KRITERIEN))["id"]

    def messen(self, epic, status="erfuellt"):
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, epic, "e1", status, ergebnisse.QUELLEN[0], "Beleg", "mensch:gruender")

    def abnahmebereit(self, epic):
        self.eintrag("feature", epic, "abgenommen")
        self.messen(epic)
        return epic

    def test_s693_aus_bleibt_aus(self):
        """Ausgeliefert ist der Weg des E-PO nicht erreichbar, vor jeder anderen Prüfung (`epic_e_po_aus`). Der Weg des Gründers bleibt, wie er war."""
        vorher = self.wert("SELECT COUNT(*) FROM eintraege WHERE ebene = 'epic'")
        self.nein(self.anlegen(), "epic_e_po_aus")
        self.nein(self.anlegen(agent="a1-po"), "epic_e_po_aus")
        self.assertEqual(self.wert("SELECT COUNT(*) FROM eintraege WHERE ebene = 'epic'"), vorher)
        epic = self.abnahmebereit(self.epic_des_gruenders())
        self.nein(self.abnehmen(epic), "epic_e_po_aus")
        self.assertEqual(self.status(epic), "bereit")
        self.assertEqual(self.k6_kette("backlog.epic_anlegen_e_po") + self.k6_kette("backlog.epic_abnehmen_e_po"), [])
        with self.als(None):
            self.ok(backlog.ziel_abnehmen_mensch("gruender", epic))
        self.assertEqual(self.status(epic), "abgenommen")

    def test_s693_e_po_legt_epic_an(self):
        schalter = self.ein(prozesse.EPIC_E_PO)
        daten = self.ok(self.anlegen())
        epic = daten["id"]
        self.assertTrue(epic.startswith("E-"))
        self.assertEqual(daten["status"], "bereit")
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (epic,)).fetchone()
            kriterium = db.execute("SELECT * FROM kriterien WHERE eintrag = ?", (epic,)).fetchone()
        self.assertEqual((zeile["ebene"], zeile["parent"], zeile["status"], zeile["ersteller"]), ("epic", self.ziel, "bereit", "einheit-a-po"))
        self.assertEqual((kriterium["schluessel"], kriterium["gesetzt_von"], kriterium["stufe"]), ("e1", "einheit-a-po", "muss"))
        eintrag = self.letzter("backlog.epic_anlegen_e_po")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["parent"], eintrag["daten"]["einheit"], eintrag["daten"]["schalter"]),
                         ("einheit-a-po", epic, self.ziel, "A", schalter))

    def test_s693_e_po_nimmt_epic_ab(self):
        schalter = self.ein(prozesse.EPIC_E_PO)
        epic = self.abnahmebereit(self.ok(self.anlegen())["id"])
        self.assertEqual(self.ok(self.abnehmen(epic))["status"], "abgenommen")
        self.assertEqual((self.status(epic), self.wert("SELECT abgenommen_von FROM eintraege WHERE id = ?", epic)), ("abgenommen", "einheit-a-po"))
        eintrag = self.letzter("backlog.epic_abnehmen_e_po")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["einheit"], eintrag["daten"]["schalter"]),
                         ("einheit-a-po", epic, "A", schalter))
        self.nein(self.abnehmen(epic), "status_falsch")

    def test_s693_negativ_nur_der_e_po_einer_betroffenen_einheit(self):
        self.ein(prozesse.EPIC_E_PO)
        for agent in ("a1-po", "stabs-agent", "unternehmensarchitekt", "a1-autor-1"):
            with self.subTest(agent=agent):
                self.nein(self.anlegen(agent=agent), "nur_e_po")
        self.nein(self.anlegen(agent="einheit-q-po"), "nicht_betroffen")
        self.nein(self.anlegen(parent=self.feature), "parent_nicht_gueltig")
        self.nein(self.anlegen(kriterien=[]), "ohne_kriterien")
        epic = self.abnahmebereit(self.epic_des_gruenders())
        self.nein(self.abnehmen(epic, agent="einheit-q-po"), "nicht_betroffen")
        self.nein(self.abnehmen(epic, agent="a1-po"), "nur_e_po")
        self.nein(self.abnehmen(self.feature), "nur_epic")
        self.assertEqual(self.status(epic), "bereit")

    def test_s693_negativ_abnahme_mit_offenem_kind_oder_offenem_muss(self):
        """Dieselben Pflichtprüfungen wie der Weg des Gründers; `trotz` gibt es für den E-PO nicht."""
        self.ein(prozesse.EPIC_E_PO)
        epic = self.ok(self.anlegen())["id"]
        self.eintrag("feature", epic, "bereit")
        self.nein(self.abnehmen(epic), "kinder_offen")
        zweites = self.ok(self.anlegen())["id"]
        self.eintrag("feature", zweites, "abgenommen")
        self.assertEqual(self.nein(self.abnehmen(zweites), "muss_nicht_erfuellt")["daten"]["kriterien"][0]["kriterium"], f"{zweites}:e1")
        self.assertEqual((self.status(epic), self.status(zweites)), ("bereit", "bereit"))

    def test_s693_ausschalten_nimmt_das_recht_zurueck(self):
        self.ein(prozesse.EPIC_E_PO)
        epic = self.abnahmebereit(self.ok(self.anlegen())["id"])
        self.aus(prozesse.EPIC_E_PO)
        self.nein(self.anlegen(), "epic_e_po_aus")
        self.nein(self.abnehmen(epic), "epic_e_po_aus")
        self.assertEqual(self.status(epic), "bereit")


class S693Fortsetzen(Aufbau):
    """k1: Der Architekt setzt unter einem Dauerauftrag mit `story.fortsetzen` über die Grenze fort (3.5). Kein neues Recht, kein Schalter (A3)."""

    def setUp(self):
        super().setUp()
        self.story = self.story_bereit()
        self.sql("UPDATE eintraege SET runde = ? WHERE id = ?", backlog.MAX_RUNDEN + 1, self.story)

    @contextmanager
    def architekt_sitzung(self):
        """Die Session des Architekten: Claude Code außerhalb der Firma, ohne Agentenvariable der Firma und ohne Terminal (wie test_architektweg.WegTest)."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def weg(self, **grundlage):
        """Nur der Weg des Architekten, wie an der CLI nach dem Einstieg (`kern.einstieg("cli")`, in einer eigenen Kopie des Kontexts wie ein eigener
        Prozess; Muster test_s487_option_b.Aufbau.im_weg). Ohne Einstieg fehlt dem Aufruf die Identität (`identitaet_fehlt`)."""
        with self.architekt_sitzung():
            return contextvars.copy_context().run(lambda: (kern.einstieg("cli"), dauerauftrag.als_architekt("story.fortsetzen", **grundlage))[1])

    def fortsetzungen(self):
        return self.wert("SELECT COUNT(*) FROM fortsetzungen WHERE story = ?", self.story)

    def test_s693_architekt_setzt_ueber_die_grenze_fort(self):
        fortsetzungen_verbrauchen(self.story)
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (self.story,)).fetchone()
            self.assertEqual(backlog.halt(db, zeile, kern.modell()), ["runden"])
            self.assertEqual(backlog.fortsetzungen_rest(db, self.story), 0, "der T-PO steht an der Grenze (grenze_fortsetzen)")
        da = self.da_erteilen("story.fortsetzen")
        kontext = self.ok(self.weg(dauerauftrag=da))["kontext"]
        with self.architekt_sitzung(), kern.im_kontext(kontext):
            daten = self.ok(backlog.fortsetzen_mensch("gruender", self.story, "Weiter nach der Neuplanung"))
        self.assertEqual((daten["halt"], daten["grenze"]), (["runden"], backlog.MAX_RUNDEN + 1))
        self.assertEqual(self.fortsetzungen(), backlog.FORTSETZEN_MAX + 1)
        eintrag = self.letzter("backlog.fortsetzen_mensch")
        self.assertEqual((eintrag["ergebnis"], eintrag["herkunft"], eintrag["auftrag"]), ("DECIDED", f"dauerauftrag:{da}", {"art": "dauerauftrag", "id": da}))

    def test_s693_negativ_fortsetzen_ohne_passenden_dauerauftrag(self):
        self.nein(self.weg(), "grundlage_fehlt")
        nur_verwerfen = self.da_erteilen("verwerfen")
        self.assertEqual(self.nein(self.weg(dauerauftrag=nur_verwerfen), "ausserhalb_dauerauftrag")["daten"]["handlung"], "story.fortsetzen")
        self.nein(self.weg(dauerauftrag="DA-99"), "dauerauftrag_unbekannt")
        widerrufen = self.da_erteilen("story.fortsetzen")
        with self.als(None):
            self.ok(dauerauftrag.widerrufen_mensch("gruender", widerrufen, "zurück"))
        self.nein(self.weg(dauerauftrag=widerrufen), "dauerauftrag_widerrufen")
        self.assertEqual(self.fortsetzungen(), 0)


class S693FeatureVerwerfen(Aufbau):
    """k1: Bei Neuplanung verwirft der Architekt unter einem Dauerauftrag mit `feature.verwerfen` ein Feature (3.6), hinter dem Schalter."""

    def setUp(self):
        super().setUp()
        self.ziel = self.ziel_bereit()
        self.feature = self.eintrag("feature", self.ziel, "bereit")

    def neuplanung(self):
        """Wie `backlog.ziel_nachplanen_mensch`: Das Ziel steht im Verlauf einer alten Planung, eine neue ist nicht freigegeben (hier: noch keine)."""
        self.sql("INSERT INTO planung_ziele_verlauf (ziel, planung, grund, mensch, ts) VALUES (?, 'PL-90', 'Neuplanung', 'gruender', ?)", self.ziel, kern.jetzt_iso())

    def verwerfen(self, da, eintrag=None):
        with self.als(None), kern.im_kontext(architekt_da(da)):
            return backlog.verwerfen_mensch("gruender", eintrag or self.feature, "bei der Neuplanung überholt")

    def alte_weigerung(self, antwort):
        daten = self.nein(antwort, "ausserhalb_dauerauftrag")["daten"]
        self.assertEqual((daten["handlung"], daten["erlaubt"]), ("verwerfen", "story"))

    def test_s693_aus_bleibt_aus(self):
        """Ausgeliefert verweigert der Dauerauftrag ein Feature wörtlich wie seit 0.14.0, auch mit `feature.verwerfen` im Umfang und bei Neuplanung."""
        self.neuplanung()
        da = self.da_erteilen("verwerfen", dauerauftrag.FEATURE_VERWERFEN)
        self.alte_weigerung(self.verwerfen(da))
        self.assertEqual(self.status(self.feature), "bereit")

    def test_s693_architekt_verwirft_feature_bei_neuplanung(self):
        self.ein(prozesse.FEATURE_VERWERFEN_ARCHITEKT)
        self.neuplanung()
        da = self.da_erteilen("verwerfen", dauerauftrag.FEATURE_VERWERFEN)
        self.assertEqual(self.ok(self.verwerfen(da))["status"], "verworfen")
        self.assertEqual(self.status(self.feature), "verworfen")
        eintrag = self.letzter("backlog.verwerfen_mensch")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["fuer"], eintrag["herkunft"], eintrag["auftrag"]["id"]),
                         ("DECIDED", "unternehmensarchitekt", "mensch:gruender", f"dauerauftrag:{da}", da))

    def test_s693_negativ_unter_da1_nur_verwerfen(self):
        """Ein Dauerauftrag wie DA-1 (nur `verwerfen`) deckt das neue Recht nicht, ebenso ein widerrufener."""
        self.ein(prozesse.FEATURE_VERWERFEN_ARCHITEKT)
        self.neuplanung()
        da1 = self.da_erteilen("verwerfen")
        daten = self.nein(self.verwerfen(da1), "ausserhalb_dauerauftrag")["daten"]
        self.assertEqual((daten["handlung"], daten["umfang"]), (dauerauftrag.FEATURE_VERWERFEN, ["verwerfen"]))
        widerrufen = self.da_erteilen("verwerfen", dauerauftrag.FEATURE_VERWERFEN)
        with self.als(None):
            self.ok(dauerauftrag.widerrufen_mensch("gruender", widerrufen, "zurück"))
        self.nein(self.verwerfen(widerrufen), "ausserhalb_dauerauftrag")
        self.assertEqual(self.status(self.feature), "bereit")

    def test_s693_negativ_ohne_neuplanung(self):
        self.ein(prozesse.FEATURE_VERWERFEN_ARCHITEKT)
        da = self.da_erteilen("verwerfen", dauerauftrag.FEATURE_VERWERFEN)
        self.nein(self.verwerfen(da), "feature_ohne_neuplanung")
        self.neuplanung()
        with mock.patch.object(planung, "planung_von", return_value={"id": "PL-91", "status": "freigegeben"}):
            self.nein(self.verwerfen(da), "feature_ohne_neuplanung")
        self.assertEqual(self.status(self.feature), "bereit")

    def test_s693_negativ_epic_bleibt_wie_bisher(self):
        """Nur Features: Ein Epic verweigert der Dauerauftrag auch eingeschaltet wie bisher."""
        self.ein(prozesse.FEATURE_VERWERFEN_ARCHITEKT)
        self.neuplanung()
        da = self.da_erteilen("verwerfen", dauerauftrag.FEATURE_VERWERFEN)
        epic = self.eintrag("epic", self.ziel, "bereit")
        self.alte_weigerung(self.verwerfen(da, epic))
        self.assertEqual(self.status(epic), "bereit")

    def test_s693_ausschalten_nimmt_das_recht_zurueck(self):
        self.ein(prozesse.FEATURE_VERWERFEN_ARCHITEKT)
        self.neuplanung()
        da = self.da_erteilen("verwerfen", dauerauftrag.FEATURE_VERWERFEN)
        self.aus(prozesse.FEATURE_VERWERFEN_ARCHITEKT)
        self.alte_weigerung(self.verwerfen(da))
        self.assertEqual(self.status(self.feature), "bereit")


class S693ZweitesAuge(Aufbau):
    """k1: Bei Vier-Augen-Prozessen und Codes mit Decke `decke` bestätigt eine andere Rolle, außer an Zieltoren (2.8). Rollentrennung, kein zweites
    Augenpaar (Entscheidung E1)."""

    def setUp(self):
        super().setUp()
        self.vorgaenge(6)
        with self.als("stabs-agent"):
            self.prozess = self.ok(prozesse.prozess_anlegen("Abnahme", "qualitaet", ["Prüfen", "Bestätigen"], vier_augen=True))["id"]
            self.tor = self.ok(prozesse.prozess_anlegen("Zieltor", "qualitaet", ["Prüfen", "Bestätigen"], vier_augen=True))["id"]

    def start(self, prozess=None, agent="a1-autor-1"):
        with self.als(agent):
            return self.ok(prozesse.durchlauf_start(prozess or self.prozess))["id"]

    def ende(self, durchlauf, agent="a1-teamcoach", freigabe_id=""):
        with self.als(agent):
            return prozesse.durchlauf_ende(durchlauf, "fertig", freigabe_id=freigabe_id)

    def senden(self, code, vorgang, an="a1-teamcoach", agent="a1-autor-1"):
        with self.als(agent):
            return bus.code_senden(an, code, vorgang)

    def eingeschaltet(self):
        self.zieltore_setzen([self.tor], [ZIELTOR_CODE])
        return self.ein(prozesse.ZWEITES_AUGE_ROLLE)

    def offen(self, durchlauf):
        return self.wert("SELECT ende FROM durchlaeufe WHERE id = ?", durchlauf) is None

    def test_s693_aus_bleibt_aus(self):
        """Ausgeliefert bleiben beide Weigerungen wörtlich gleich, auch mit gefüllter Zieltor-Liste."""
        self.zieltore_setzen([self.tor], [ZIELTOR_CODE])
        durchlauf = self.start()
        daten = self.nein(self.ende(durchlauf), "vier_augen_ohne_menschen")["daten"]
        self.assertEqual(daten["ersatz"], "freigabe_anfragen")
        self.assertNotIn("rollen", daten)
        daten = self.nein(self.senden(DECKE, "V-1"), "decke_mensch_entscheidet")["daten"]
        self.assertEqual((daten["code"], daten["ersatz"]), (DECKE, "freigabe_anfragen"))
        self.assertTrue(self.offen(durchlauf))
        self.assertEqual(self.wert("SELECT COUNT(*) FROM nachrichten WHERE code = ?", DECKE), 0)

    def test_s693_einschalten_erst_mit_gefuellter_zieltorliste(self):
        """Entscheidung E1: Einschalten erst, wenn der Gründer die Zieltor-Liste gefüllt hat."""
        self.nein(self.schalten(prozesse.ZWEITES_AUGE_ROLLE), "zieltore_leer")
        self.zieltore_setzen([], [])
        self.nein(self.schalten(prozesse.ZWEITES_AUGE_ROLLE), "zieltore_leer")
        self.assertIsNone(self.schalter(prozesse.ZWEITES_AUGE_ROLLE))
        daten = self.zieltore_setzen([self.tor], [ZIELTOR_CODE])
        self.assertEqual((daten["prozesse"], daten["codes"], daten["streng"]), ([self.tor], [ZIELTOR_CODE], False))
        self.assertEqual(prozesse.zieltore(), frozenset({self.tor, ZIELTOR_CODE}))
        self.assertEqual(self.letzter("prozesse.zieltore_setzen")["agent"], "mensch:gruender")
        self.assertTrue(self.ein(prozesse.ZWEITES_AUGE_ROLLE).startswith("K6R-"))

    def test_s693_andere_rolle_beendet_vier_augen_prozess(self):
        schalter = self.eingeschaltet()
        durchlauf = self.start()
        daten = self.ok(self.ende(durchlauf))
        self.assertEqual(daten["rollentrennung"], {"schalter": schalter, "erster": "a1-autor-1", "zweiter": "a1-teamcoach",
                                                   "rollen": ["spec-autor", "team-teamcoach"]})
        self.assertEqual((self.wert("SELECT beendet_von FROM durchlaeufe WHERE id = ?", durchlauf), self.wert("SELECT freigabe FROM durchlaeufe WHERE id = ?", durchlauf)),
                         ("a1-teamcoach", None))
        self.assertEqual(self.letzter("prozesse.durchlauf_ende")["daten"]["rollentrennung"]["rollen"], ["spec-autor", "team-teamcoach"])

    def test_s693_andere_rolle_bei_code_mit_decke(self):
        self.eingeschaltet()
        daten = self.ok(self.senden(DECKE, "V-1"))
        self.assertEqual((daten["decke"], daten["weckt"], daten["rollentrennung"]["rollen"]), ("decke", False, ["spec-autor", "team-teamcoach"]))
        self.assertEqual(self.wert("SELECT an FROM nachrichten WHERE id = ?", daten["id"]), "a1-teamcoach")
        self.assertEqual(self.letzter("bus.code_senden")["daten"]["rollentrennung"]["zweiter"], "a1-teamcoach")

    def test_s693_negativ_zweites_auge_am_zieltor(self):
        """k1, Negativtest: An einem Zieltor (Prozess oder Code auf der Liste) bestätigt keine Rolle; es entscheidet ein Mensch."""
        self.eingeschaltet()
        durchlauf = self.start(self.tor)
        daten = self.nein(self.ende(durchlauf), "zieltor_mensch_entscheidet")["daten"]
        self.assertEqual((daten["kennung"], daten["streng"]), (self.tor, False))
        self.assertTrue(self.offen(durchlauf))
        self.assertEqual(self.nein(self.senden(ZIELTOR_CODE, "V-2"), "zieltor_mensch_entscheidet")["daten"]["kennung"], ZIELTOR_CODE)
        self.assertEqual(self.wert("SELECT COUNT(*) FROM nachrichten WHERE code = ?", ZIELTOR_CODE), 0)
        with self.als("a1-autor-1"):
            anfrage = self.ok(freigabe.freigabe_anfragen("aktion", **TEXTE))["id"]
        with self.als(None):
            self.ok(freigabe.erteilen(anfrage, "gruender"))
        self.assertNotIn("rollentrennung", self.ok(self.ende(durchlauf, freigabe_id=anfrage)), "die Freigabe eines Menschen gilt am Zieltor weiter")

    def test_s693_negativ_leere_zieltorliste_wirkt_streng(self):
        """Leer, fehlend oder ungültig heißt streng: Jede Kennung gilt als Zieltor. Der Gründer leert die Liste; danach bestätigt keine Rolle mehr."""
        self.eingeschaltet()
        self.ok(self.senden(DECKE, "V-1"))
        self.assertTrue(self.zieltore_setzen([], [])["streng"])
        self.assertTrue(self.nein(self.senden(DECKE, "V-2"), "zieltor_mensch_entscheidet")["daten"]["streng"])
        for inhalt in (None, "kein json", json.dumps({"prozesse": [], "codes": [DECKE], "mehr": 1}), json.dumps({"prozesse": [], "codes": [" x"]}),
                       json.dumps({"prozesse": "PZ-1", "codes": []}), json.dumps([])):
            with self.subTest(inhalt=inhalt):
                if inhalt is None:
                    prozesse.zieltore_pfad().unlink(missing_ok=True)
                else:
                    prozesse.zieltore_pfad().write_text(inhalt, encoding="utf-8")
                self.assertIsNone(prozesse.zieltore())
                self.assertTrue(self.nein(self.senden(DECKE, "V-3"), "zieltor_mensch_entscheidet")["daten"]["streng"])
                durchlauf = self.start()
                self.assertTrue(self.nein(self.ende(durchlauf), "zieltor_mensch_entscheidet")["daten"]["streng"])
        self.assertIsNotNone(self.schalter(prozesse.ZWEITES_AUGE_ROLLE), "der Schalter bleibt an, die Liste macht streng")

    def test_s693_negativ_dieselbe_identitaet_oder_dieselbe_rolle(self):
        self.eingeschaltet()
        durchlauf = self.start()
        self.nein(self.ende(durchlauf, agent="a1-autor-1"), "vier_augen_selbst")
        self.assertEqual(self.nein(self.ende(durchlauf, agent="a1-autor-2"), "rollentrennung_gleiche_rolle")["daten"]["rollen"], ["spec-autor", "spec-autor"])
        self.assertTrue(self.offen(durchlauf))
        self.nein(self.senden(DECKE, "V-4", an="a1-autor-2"), "rollentrennung_gleiche_rolle")
        self.nein(self.senden(DECKE, "V-4", an="a1-autor-1"), "an_sich_selbst")
        with kern.lesen() as db, self.assertRaises(kern.Verweigert) as fehler:
            prozesse.zweites_auge_pruefen(db, self.prozess, "a1-autor-1", "a1-autor-1")
        self.assertEqual(fehler.exception.grund, "rollentrennung_selbst")
        with kern.lesen() as db, self.assertRaises(kern.Verweigert) as fehler:
            prozesse.zweites_auge_pruefen(db, self.prozess, "a1-autor-1", "niemand")
        self.assertEqual(fehler.exception.grund, "rollentrennung_gleiche_rolle")

    def test_s693_negativ_zieltorliste_durch_einen_agenten_geaendert(self):
        """SV-16: Die Liste ändert nur der Gründer im eigenen Terminal; kein Agent, kein Weg des Architekten, keine Stab-Sitzung, kein Wert in der Konfiguration."""
        self.zieltore_setzen([self.tor], [ZIELTOR_CODE])
        vorher = prozesse.zieltore_pfad().read_bytes()
        aufruf = prozesse.zieltore_setzen_mensch
        for agent in ("stabs-agent", "unternehmensarchitekt", "einheit-a-po", "a1-autor-1"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(aufruf("gruender", [], [], GRUND), "nur_gruender_terminal")
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                self.nein(aufruf("gruender", [], [], GRUND), "nur_gruender_terminal")
        with self.als_sitzung("stabs-agent"), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-1"}):
            self.nein(aufruf("gruender", [], [], GRUND), "nur_gruender_terminal")
        with self.als(None):
            self.nein(aufruf("sparring", [], [], GRUND), "nur_gruender_terminal")
            self.nein(aufruf("gruender", "PZ-1", [], GRUND), "zieltore_ungueltig")
            self.nein(aufruf("gruender", [], [""], GRUND), "zieltore_ungueltig")
            self.nein(aufruf("gruender", [], [], ""), "pflichtfeld_leer:grund")
        kern.konfiguration_setzen(zieltore={"prozesse": [], "codes": []}, zieltor_liste=[])
        self.assertEqual(prozesse.zieltore_pfad().read_bytes(), vorher)
        self.assertEqual(prozesse.zieltore(), frozenset({self.tor, ZIELTOR_CODE}))
        self.assertEqual(len(self.k6_kette("prozesse.zieltore_setzen")), 1)

    # --- Nachbesserung zu S-693 (Befunde der unabhängigen Prüfung) ------------------------------------------------------------------------------------------

    def anfrage(self, was):
        with self.als("a1-autor-1"):
            return self.ok(freigabe.freigabe_anfragen("aktion", **{**TEXTE, "was": was}))["id"]

    def test_s693_befund_1_abgelehnte_oder_offene_freigabe_gilt(self):
        """Befund 1: Nennt der Aufruf eine Freigabe, die Gruender abgelehnt hat, die noch offen ist oder die es nicht gibt, übergeht keine Rolle sie (restriktiv
        gewinnt). Am alten Stand beendete die andere Rolle den Durchlauf und schrieb die abgelehnte Kennung in `durchlaeufe.freigabe`."""
        self.eingeschaltet()
        durchlauf = self.start()
        abgelehnt = self.anfrage("Abnahme A")
        with self.als(None):
            self.ok(freigabe.ablehnen(abgelehnt, "gruender", "nein"))
        offen = self.anfrage("Abnahme B")
        for kennung in (abgelehnt, offen, "A-999"):
            with self.subTest(freigabe=kennung):
                daten = self.nein(self.ende(durchlauf, freigabe_id=kennung), "vier_augen_ohne_menschen")["daten"]
                self.assertEqual(daten["ersatz"], "freigabe_anfragen")
                self.assertTrue(self.offen(durchlauf))
                self.assertIsNone(self.wert("SELECT freigabe FROM durchlaeufe WHERE id = ?", durchlauf))
        self.assertEqual(self.k6_kette("prozesse.durchlauf_ende"), [])
        daten = self.ok(self.ende(durchlauf))  # ohne Kennung gilt die Rollentrennung weiter, und die Zeile trägt keine Freigabe
        self.assertEqual(daten["rollentrennung"]["zweiter"], "a1-teamcoach")
        self.assertIsNone(self.wert("SELECT freigabe FROM durchlaeufe WHERE id = ?", durchlauf))

    def test_s693_befund_2_weckruf_und_bestaetigung_durch_die_andere_rolle(self):
        """Befund 2: Der Code mit Decke `decke` an eine andere Rolle ist erst eine Anfrage. Die Plattform weckt den Empfänger mit einem Auftrag; das zweite Auge
        gibt erst sein Bestätigungsschritt `erledigen(<Kennung>, <derselbe Code>)`, mit der Rollentrennung im Nachweis. Am alten Stand fehlte beides."""
        schalter = self.eingeschaltet()
        daten = self.ok(self.senden(DECKE, "V-1"))
        self.assertEqual((daten["weckt"], daten["bestaetigung"]), (False, "offen"), "die Nachricht selbst weckt nicht, sie ist noch nicht bestätigt")
        with kern.lesen() as db:
            weckruf = db.execute("SELECT * FROM nachrichten WHERE id = ?", (daten["weckruf"],)).fetchone()
            self.assertEqual(bus.weckende(db, [weckruf["id"]]), [weckruf["id"]])
        self.assertEqual((weckruf["von"], weckruf["an"], weckruf["code"], weckruf["decke"], weckruf["vorgang"], weckruf["status"]),
                         ("plattform", "a1-teamcoach", bus.AUFTRAG, "auto", daten["id"], "offen"))
        self.assertEqual(self.letzter("bus.code_senden")["daten"]["bestaetigung"], "offen")
        with self.als("a1-teamcoach"):
            eingang = {n["id"] for n in self.ok(bus.eingang())["nachrichten"]}
        self.assertTrue({daten["id"], weckruf["id"]} <= eingang)
        with self.als("a1-teamcoach"):
            bestaetigt = self.ok(bus.erledigen(daten["id"], DECKE))
        self.assertEqual((bestaetigt["bestaetigung"], bestaetigt["rollentrennung"]),
                         ("erteilt", {"schalter": schalter, "erster": "a1-autor-1", "zweiter": "a1-teamcoach", "rollen": ["spec-autor", "team-teamcoach"]}))
        self.assertEqual((self.wert("SELECT status FROM nachrichten WHERE id = ?", daten["id"]), self.wert("SELECT erledigt_code FROM nachrichten WHERE id = ?", daten["id"])),
                         ("erledigt", DECKE))
        self.assertEqual(self.wert("SELECT erledigt_code FROM nachrichten WHERE id = ?", weckruf["id"]), bus.MITWISSEN)
        eintrag = self.letzter("bus.erledigen")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["bestaetigung"], eintrag["daten"]["rollentrennung"]["zweiter"]), ("a1-teamcoach", "erteilt", "a1-teamcoach"))

    def test_s693_befund_2_negativ_bestaetigung_nur_so(self):
        """Nur der Empfänger, nur mit demselben Code, nur solange Schalter, Zieltor-Liste und Rollen es tragen. Ein anderer Abschlusscode schließt ohne
        Bestätigung. Ausgeschaltet bleibt die Weigerung wörtlich gleich."""
        self.eingeschaltet()
        erste = self.ok(self.senden(DECKE, "V-1"))
        frage = self.ok(self.senden("info.request.clarification", "V-2"))["id"]
        with self.als("a1-autor-1"):
            self.nein(bus.erledigen(erste["id"], DECKE), "nicht_empfaenger")
        with self.als("a1-teamcoach"):
            self.nein(bus.erledigen(erste["id"], ZIELTOR_CODE), "decke_mensch_entscheidet")
            self.nein(bus.erledigen(frage, DECKE), "decke_mensch_entscheidet")
            ohne = self.ok(bus.erledigen(erste["id"], "task.misdirected"))
        self.assertNotIn("bestaetigung", ohne)
        self.assertNotIn("rollentrennung", self.letzter("bus.erledigen")["daten"])
        self.assertEqual(self.wert("SELECT status FROM nachrichten WHERE id = ?", erste["weckruf"]), "erledigt")
        zweite = self.ok(self.senden(DECKE, "V-3"))
        self.zieltore_setzen([self.tor], [ZIELTOR_CODE, DECKE])  # der Gründer macht den Code zum Zieltor, nachdem er gesendet wurde
        with self.als("a1-teamcoach"):
            self.assertEqual(self.nein(bus.erledigen(zweite["id"], DECKE), "zieltor_mensch_entscheidet")["daten"]["kennung"], DECKE)
        self.zieltore_setzen([self.tor], [ZIELTOR_CODE])
        self.aus(prozesse.ZWEITES_AUGE_ROLLE)
        with self.als("a1-teamcoach"):
            self.assertEqual(self.nein(bus.erledigen(zweite["id"], DECKE), "decke_mensch_entscheidet")["daten"]["code"], DECKE)
            self.nein(bus.erledigen("N-999", DECKE), "decke_mensch_entscheidet")
        self.assertEqual((self.wert("SELECT status FROM nachrichten WHERE id = ?", zweite["id"]),
                          self.wert("SELECT status FROM nachrichten WHERE id = ?", zweite["weckruf"])), ("offen", "offen"))


# --- Zweite Nachbesserung zu S-693 (Sammelnachbesserung, Befunde 1 bis 3 der blinden Prüfung) ------------------------------------------------------------

REPO = Path(__file__).resolve().parents[2]


def befehl(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts (wie test_s691_kriterien_k6.befehl). Liefert (Exit, Ausgabe)."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        code = contextvars.copy_context().run(cli.main, list(argumente))
    return code, ausgabe.getvalue()


class S693Befunde(Aufbau):
    """Je Befund ein Test, der am Stand davor rot ist."""

    @contextmanager
    def sitzung(self):
        """Die Session des Architekten: Claude Code außerhalb der Firma (wie test_s691_kriterien_k6.S691Befunde)."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def chat(self):
        return ["--als", "architekt", "--chat-klausel", "Schalte das ein.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-693"]

    def test_s693_befund_1_terminalweg_des_gruenders(self):
        """Befund 1: Der Gründer schaltet die drei Schalter und setzt die Zieltor-Liste im eigenen Terminal mit `./firma k6 schalten <Schalter> an|aus` und
        `./firma k6 zieltore [--prozess …] [--code …]`, je mit `--grund`. Beide Befehle stehen in `handlung_weg.CLI_NUR_GRUENDER`; der Weg des Architekten
        über denselben Befehl verweigert `nur_gruender_terminal`. Die Ersatztexte nennen den Befehl. Am alten Stand kannte der Parser `k6` nicht."""
        self.assertIn("k6.schalten", handlung_weg.CLI_NUR_GRUENDER)
        self.assertIn("k6.zieltore", handlung_weg.CLI_NUR_GRUENDER)
        with self.sitzung():
            code, text = befehl("k6", "zieltore", "--prozess", "PZ-1", "--grund", GRUND, *self.chat())
            self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
            code, text = befehl("k6", "schalten", prozesse.EPIC_E_PO, "an", "--grund", GRUND, *self.chat())
            self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertFalse(prozesse.zieltore_pfad().exists())
        self.assertIsNone(self.schalter(prozesse.EPIC_E_PO))
        with self.als(None):
            code, text = befehl("k6", "zieltore", "--prozess", "PZ-1", "--code", ZIELTOR_CODE, "--grund", GRUND, "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertEqual(prozesse.zieltore(), frozenset({"PZ-1", ZIELTOR_CODE}))
        self.assertEqual(self.letzter("prozesse.zieltore_setzen")["agent"], "mensch:gruender")
        for schalter in SCHALTER:
            with self.subTest(schalter=schalter), self.als(None):
                code, text = befehl("k6", "schalten", schalter, "an", "--grund", GRUND, "--mensch", "gruender")
                self.assertEqual(code, 0, text)
                self.assertIsNotNone(self.schalter(schalter))
                code, text = befehl("k6", "schalten", schalter, "aus", "--grund", "Befund", "--mensch", "gruender")
                self.assertEqual(code, 0, text)
                self.assertIsNone(self.schalter(schalter))
        self.assertEqual(self.letzter("prozesse.k6_ausschalten")["agent"], "mensch:gruender")
        with self.als(None):
            self.assertEqual(befehl("k6", "schalten", prozesse.EPIC_E_PO, "--grund", GRUND, "--mensch", "gruender"), (2, "REFUSED stand_noetig\n"))
            code, text = befehl("k6", "schalten", "alles", "an", "--grund", GRUND, "--mensch", "gruender")
            self.assertTrue(text.startswith("REFUSED schalter_unbekannt"), text)
            code, text = befehl("k6", "zieltore", "--grund", GRUND, "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertIsNone(prozesse.zieltore(), "ohne --prozess und --code leert der Gründer die Liste: streng")
        self.assertIn("./firma k6 schalten", prozesse.SCHALTER_ERSATZ)
        self.assertIn("./firma k6 zieltore", prozesse.ZIELTORE_ERSATZ)

    def test_s693_befund_2_scheitert_der_nachweis_bleibt_die_liste(self):
        """Befund 2: Scheitert der Ketteneintrag, bleibt die Datei, wie sie war, und es gilt die alte Liste. Am alten Stand war die Datei vor dem Eintrag
        geschrieben: Die neue Liste galt ohne Eintrag in der Kette."""
        self.zieltore_setzen(["PZ-1"])
        vorher = prozesse.zieltore_pfad().read_bytes()
        echt = kern.nachweis

        def gesperrt(art, *args, **kwargs):
            if art == "prozesse.zieltore_setzen":
                raise kern.Verweigert("kette_gesperrt")
            return echt(art, *args, **kwargs)

        with mock.patch.object(kern, "nachweis", side_effect=gesperrt), self.als(None):
            self.nein(prozesse.zieltore_setzen_mensch("gruender", ["PZ-2"], [], GRUND), "kette_gesperrt")
        self.assertEqual(prozesse.zieltore_pfad().read_bytes(), vorher)
        self.assertEqual(prozesse.zieltore(), frozenset({"PZ-1"}))
        self.assertEqual(len(self.k6_kette("prozesse.zieltore_setzen")), 1)

    def test_s693_befund_2_liste_gilt_nur_wie_in_der_kette(self):
        """Befund 2: Die Liste gilt nur, wenn ihr sha256 der des jüngsten Eintrags `prozesse.zieltore_setzen` ist. Eine gültige Datei ohne Eintrag, eine von Hand
        geänderte Datei oder ein Eintrag, nach dem die Datei nicht geschrieben wurde, heißt streng. Am alten Stand galt jede gültige Datei."""
        ohne_eintrag = json.dumps({"prozesse": ["PZ-1"], "codes": []})
        prozesse.zieltore_pfad().write_text(ohne_eintrag, encoding="utf-8")
        self.assertIsNone(prozesse.zieltore(), "eine Datei ohne Eintrag in der Kette gilt nicht")
        self.zieltore_setzen(["PZ-1"])
        self.assertEqual(prozesse.zieltore(), frozenset({"PZ-1"}))
        prozesse.zieltore_pfad().write_text(json.dumps({"prozesse": ["PZ-1", "PZ-9"], "codes": []}), encoding="utf-8")
        self.assertIsNone(prozesse.zieltore(), "von Hand geändert: streng")
        self.zieltore_setzen(["PZ-1"])
        with mock.patch.object(kern, "json_schreiben", side_effect=OSError("voll")), self.als(None), self.assertRaises(OSError):
            prozesse.zieltore_setzen_mensch.__wrapped__("gruender", ["PZ-3"], [], GRUND)
        self.assertEqual(self.letzter("prozesse.zieltore_setzen")["daten"]["prozesse"], ["PZ-3"])
        self.assertIsNone(prozesse.zieltore(), "die Kette nennt eine andere Liste als die Datei: streng")

    def pruefe_s693_befund_3_epic_abnahme_ist_k11_33_nr_8(self):
        """S-1486: liest das private Register, läuft in internes Dokument.
        Befund 3, Teil dieser Story: Die Epic-Abnahme durch den E-PO (k11-33 Nr. 8) ist mit S-693 gebaut und widerrufbar. Der Eintrag im Register nennt
        sie mit `k11-33 Nr. 8`, so fällt Nr. 8 aus den Lücken von test_widerruf.Mindestliste. Der Widerrufsweg nennt den Befehl des Gründers. Die übrigen
        Lücken dort sind nicht von S-693 (Ergebnisdatei der Umsetzung, Nicht behoben)."""
        import yaml
        spec = importlib.util.spec_from_file_location("messregeln_s693", REPO / "operator" / "werkzeuge" / "messregeln.py")
        mr = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mr)
        zeilen = yaml.safe_load((REPO / mr.HANDLUNGEN_DATEI).read_text(encoding="utf-8"))["handlungen"]
        eintraege = mr._register(REPO)["eintraege"]
        luecken = mr.handlungen_pruefen(zeilen, eintraege, REPO)
        self.assertEqual([x for x in luecken if ":8:" in x or x.endswith(":8")], [])
        nr8 = [e for e in eintraege if e["handlung"].startswith("k11-33 Nr. 8:")]
        self.assertEqual(len(nr8), 1)
        self.assertTrue(nr8[0]["quelle"].startswith("S-693"))
        self.assertIn("test_s693_k6_epic.py::S693Epic::test_s693_ausschalten_nimmt_das_recht_zurueck", nr8[0]["widerruf"])
        eigene = [e for e in eintraege if e["quelle"].startswith("S-693")]
        self.assertEqual(len(eigene), 4)
        for eintrag in eigene:
            with self.subTest(handlung=eintrag["handlung"]):
                self.assertIn("./firma k6 ", eintrag["widerruf"])


if __name__ == "__main__":
    unittest.main()
