"""S-484 (k1, Träger k7-Zurueck; Eintrag 102, Entscheidung des Architekten 10.12. auf Gruenders „ich folge deinen Empfehlungen“): Die Vormerkung in Phase B
(`planpruefung.zurueckstellung_vormerken`) erreicht der E-PO über das Werkzeug `backlog.zurueckstellung_vormerken`, das auf der Positivliste und im Angebot
des Servers backlog steht. Wirken kann es nur mit dem Schalter `backlog.VORMERKEN_SCHALTER` (Tabelle `k9_schalter`, nur der Gründer im eigenen Terminal);
ausgeliefert ist er aus. Derselbe Schalter hält jeden Aufruf des Verbs über MCP (`planpruefung.vormerkung_buchen`); der Weg ohne MCP bleibt.

Aufbau wie `test_planfreigabe.PhaseB`: ein Muss-Zielkriterium ohne Träger, der Planprüfer gilt (Ersatz von `planpruefung.eingeschaltet`). Rot am Stand vor
diesem Bau: Werkzeug, Schalter und `vormerkung_buchen` gibt es dort nicht, das Verb wirkt auch über MCP."""
import contextvars
import json
import os
import pathlib
import unittest
from unittest import mock

import test_planpruefung as basis
from hilfe import FirmaTest
from test_mcp import Sitzung

import backlog
import kern
import planpruefung
import planung
import profile

NAME = "zurueckstellung_vormerken"
E_PO = "einheit-a-po"


class Aufbau(FirmaTest):
    """Wie `test_planfreigabe.PhaseB.setUp`, ohne dessen Tests: Feature bereit, sein Kriterium trägt das Ziel nicht, Planprüfer gilt, B und Sätze gesetzt."""
    sql, saetze, b, erteilen, beantragen = (basis.Aufbau.sql, basis.Aufbau.saetze, basis.Aufbau.b, basis.Aufbau.erteilen, basis.Aufbau.beantragen)

    def setUp(self):
        super().setUp()
        self.feature = self.feature_bereit()
        self.p = self.planung_von(self.feature)["id"]
        self.sql("DELETE FROM kriterium_traeger WHERE eintrag = ?", self.feature)
        for ziel, name, wert in ((planpruefung, "eingeschaltet", lambda db: True), (self, "traeger_nachtragen", lambda *a, **k: None)):
            ersatz = mock.patch.object(ziel, name, wert)
            ersatz.start()
            self.addCleanup(ersatz.stop)
        self.saetze(1.0, 1.0)
        self.b(self.ZIELBUDGET_EUR)
        with kern.lesen() as db:
            self.kriterium = f"{planung._ziele(db, self.p)[0]}:k1"

    def ein(self):
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.VORMERKEN_SCHALTER, "Probe S-484"))

    def aus(self):
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.VORMERKEN_SCHALTER, "Befund im Betrieb"))

    def werkzeug(self, wer=E_PO, planung_id=None, kriterium=None, grund="Folgeplanung"):
        with self.als(wer):
            return backlog.zurueckstellung_vormerken(planung_id or self.p, kriterium or self.kriterium, grund)

    def verb(self, wer=E_PO):
        with self.als(wer):
            return planpruefung.zurueckstellung_vormerken(self.p, self.kriterium, "Folgeplanung")

    def vorgemerkt(self):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT planung, kriterium, von FROM zurueckstellung_vorgemerkt ORDER BY rowid")]

    def entschieden(self, art):
        return [e for e in self.kette() if e["art"] == art and e["ergebnis"] == "DECIDED"]


class S484Werkzeug(Aufbau):
    def test_s484_positivliste_werkzeug_und_abdeckung(self):
        """Das Werkzeug steht unter backlog auf der Positivliste (sortiert), in `backlog.WERKZEUGE` mit Pflichtfeldern planung_id, kriterium und grund, in der
        Abdeckung unter org-plattform-2; sein Schalter ist Mitglied von `backlog.K9_SCHALTER`."""
        liste = profile.werkzeug_positivliste()["backlog"]
        self.assertIn(NAME, liste)
        self.assertEqual(liste, sorted(liste))
        werkzeuge = {w.werkzeug["name"]: w for w in backlog.WERKZEUGE}
        self.assertIn(NAME, werkzeuge)
        self.assertEqual(werkzeuge[NAME].werkzeug["inputSchema"]["required"], ["planung_id", "kriterium", "grund"])
        self.assertFalse(werkzeuge[NAME].werkzeug["liest"])
        self.assertEqual(backlog.VORMERKEN_SCHALTER, NAME)
        self.assertIn(backlog.VORMERKEN_SCHALTER, backlog.K9_SCHALTER)
        zuordnung = json.loads((pathlib.Path(__file__).resolve().parent / "abdeckung_zuordnung.json").read_text(encoding="utf-8"))
        self.assertIn(f"backlog.{NAME}", zuordnung["werkzeuge"]["org-plattform-2"])

    def test_s484_ausgeliefert_verweigert_das_werkzeug_ohne_wirkung(self):
        """Ausgeliefert ist der Schalter aus: Das Werkzeug verweigert `zurueckstellung_vormerken_aus` gleich nach der Identität, vor jeder anderen Prüfung
        (auch für eine unbekannte Planung und eine fremde Rolle), und es entsteht keine Vormerkung. Eine fremde Identität bleibt unbekannte_identitaet."""
        self.assertFalse(backlog.schalter_an(backlog.VORMERKEN_SCHALTER), "ausgeliefert: keine Zeile in k9_schalter, also aus")
        for wer, planung_id in ((E_PO, None), (E_PO, "PL-999"), ("a1-po", None), ("stabs-agent", None)):
            with self.subTest(wer=wer, planung=planung_id):
                daten = self.nein(self.werkzeug(wer, planung_id), "zurueckstellung_vormerken_aus")["daten"]
                self.assertEqual(daten["schluessel"], backlog.VORMERKEN_SCHALTER)
        with self.als("fremd"):
            self.nein(backlog.zurueckstellung_vormerken(self.p, self.kriterium, "g"), "unbekannte_identitaet")
        self.assertEqual(self.vorgemerkt(), [])
        self.assertEqual(self.entschieden("planung.zurueckstellung_vorgemerkt") + self.entschieden(f"backlog.{NAME}"), [])

    def test_s484_server_bietet_es_an_und_verweigert_ausgeschaltet(self):
        """Über den echten stdio-Server: tools/list enthält das Werkzeug; ein Aufruf mit vollständigen Argumenten verweigert `zurueckstellung_vormerken_aus`."""
        s = Sitzung("backlog", {**os.environ, "COASE_AGENT": E_PO})
        self.addCleanup(s.schliessen)
        namen = {w["name"] for w in s.anfrage("tools/list")["result"]["tools"]}
        self.assertIn(NAME, namen)
        antwort = s.anfrage("tools/call", {"name": NAME, "arguments": {"planung_id": self.p, "kriterium": self.kriterium, "grund": "Folgeplanung"}})
        self.assertNotIn("error", antwort)
        self.assertTrue(antwort["result"]["isError"], antwort)
        text = antwort["result"]["content"][0]["text"]
        self.assertTrue(text.startswith("REFUSED zurueckstellung_vormerken_aus"), text)
        self.assertEqual(s.schliessen(), b"")
        self.assertEqual(self.vorgemerkt(), [])

    def test_s484_eingeschaltet_fuehrt_die_vormerkung_bis_zur_erteilung(self):
        """k7-Zurueck auf dem Weg des Werkzeugs: Der Gründer schaltet ein, der E-PO merkt vor (Kette: das Werkzeug und das Verb), die Planung kommt bis
        zur Vorlage, die Liste der Vorlage geht in den Planantrag, und erst die Erteilung durch den Gründer stellt zurück."""
        self.ein()
        antwort = self.ok(self.werkzeug())
        self.assertEqual((antwort["planung"], antwort["kriterium"]), (self.p, self.kriterium))
        self.assertEqual(self.vorgemerkt(), [(self.p, self.kriterium, E_PO)])
        werkzeug, verb = self.letzter(f"backlog.{NAME}"), self.letzter("planung.zurueckstellung_vorgemerkt")
        self.assertEqual((werkzeug["agent"], werkzeug["daten"]["weg"], werkzeug["daten"]["kriterium"]), (E_PO, "werkzeug", self.kriterium))
        self.assertEqual((verb["agent"], verb["daten"]["kriterium"]), (E_PO, self.kriterium))
        self.assertNotIn("Folgeplanung", json.dumps([werkzeug["daten"], verb["daten"]], ensure_ascii=False), "der Grund steht nur in der Tabelle")
        self.einheiten_fertig(self.p)
        self.story_bereit(self.feature, freigeben=False, pruefung="unittest")
        self.teams_fertig(self.p)
        with self.als("a1-po"):
            liste = self.ok(planung.planung_lesen(self.p))["zurueckstellungen_vorgemerkt"]
        self.assertEqual(liste, [{"kriterium": self.kriterium, "grund": "Folgeplanung", "traeger": []}])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterium_zurueckgestellt").fetchone()[0], 0, "die Vormerkung deckt nichts")
        self.ok(self.erteilen(self.ok(self.beantragen(zurueckstellungen=liste))["id"]))
        with kern.lesen() as db:
            self.assertEqual([tuple(z) for z in db.execute("SELECT kriterium, mensch FROM kriterium_zurueckgestellt")], [(self.kriterium, "gruender")])

    def test_s484_werkzeug_haelt_die_pruefungen_des_verbs(self):
        """Eingeschaltet gibt das Werkzeug keine Befugnis dazu: dieselben Weigerungen wie das Verb, ohne Vormerkung."""
        self.ein()
        for wer in ("stabs-agent", "a1-po", "a1-autor-1", "unternehmensarchitekt"):
            with self.subTest(wer=wer):
                self.nein(self.werkzeug(wer), "nur_e_po")
        self.nein(self.werkzeug(grund=" "), "pflichtfeld_leer:grund")
        self.nein(self.werkzeug(grund="x" * (planung.GO_TEXT_MAX + 1)), "text_zu_lang:grund")
        self.nein(self.werkzeug(kriterium="k1"), "kriterium_ungueltig")
        self.nein(self.werkzeug(kriterium=self.kriterium + "9"), "kriterium_unbekannt")
        self.nein(self.werkzeug(kriterium=f"{self.feature}:f1"), "kriterium_nicht_in_planung")
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.nein(self.werkzeug(), "planpruefer_ausgeschaltet")
        self.assertEqual(self.vorgemerkt(), [])
        self.ok(self.werkzeug())
        self.nein(self.werkzeug(), "bereits_zurueckgestellt")
        self.sql("UPDATE planungen SET status = 'vorlage' WHERE id = ?", self.p)
        self.nein(self.werkzeug(), "planung_nicht_in_phase_einheiten")
        self.assertEqual(self.vorgemerkt(), [(self.p, self.kriterium, E_PO)])

    def test_s484_werkzeug_verweigert_ein_getragenes_kriterium(self):
        self.ein()
        self.sql("INSERT INTO kriterium_traeger (eintrag, schluessel, version, traeger, traeger_version, von, ts) VALUES (?, 'f1', 1, ?, 1, ?, ?)",
                 self.feature, self.kriterium, E_PO, kern.jetzt_iso())
        self.assertEqual(self.nein(self.werkzeug(), "kriterium_gedeckt")["daten"]["deckung"], "traeger")
        self.assertEqual(self.vorgemerkt(), [])

    def test_s484_ausschalten_nimmt_das_werkzeug_zurueck(self):
        """Widerruf (k11): Der Gründer schaltet im eigenen Terminal aus; danach verweigert das Werkzeug sofort wieder, die Kette trägt beide Wechsel ohne den
        Wortlaut des Grundes."""
        self.ein()
        self.ok(self.werkzeug())
        self.aus()
        self.assertFalse(backlog.schalter_an(backlog.VORMERKEN_SCHALTER))
        self.sql("DELETE FROM zurueckstellung_vorgemerkt")
        self.nein(self.werkzeug(), "zurueckstellung_vormerken_aus")
        self.assertEqual(self.vorgemerkt(), [])
        ein, aus = self.letzter(f"{NAME}.einschalten"), self.letzter(f"{NAME}.ausschalten")
        self.assertEqual((ein["agent"], aus["agent"], ein["daten"]["stand"], aus["daten"]["stand"]), ("mensch:gruender", "mensch:gruender", "an", "aus"))
        self.assertNotIn("Befund im Betrieb", json.dumps(aus["daten"], ensure_ascii=False))

    def test_s484_kein_agent_schaltet_das_werkzeug_ein(self):
        """Den Schalter setzt nur der Gründer im eigenen Terminal; ein Agent bekommt das Recht nicht über `k9_einschalten_mensch`."""
        for agent in (E_PO, "stabs-agent", "unternehmensarchitekt"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(backlog.k9_einschalten_mensch("gruender", backlog.VORMERKEN_SCHALTER, "x"), "nur_gruender_terminal")
        self.assertFalse(backlog.schalter_an(backlog.VORMERKEN_SCHALTER))
        self.nein(self.werkzeug(), "zurueckstellung_vormerken_aus")

    def test_s484_verb_ueber_mcp_haelt_den_schalter_der_regulaere_weg_bleibt(self):
        """Der Schalter hängt an der Wirkung (`planpruefung.vormerkung_buchen`) für jeden Aufruf über MCP, nicht nur am Werkzeug: Ein späteres zweites
        Werkzeug auf dem Verb umgeht ihn nicht. Der Weg ohne MCP bleibt bei Schalter aus, wie er ist."""
        def im_server(aufruf):
            def lauf():
                kern.einstieg("mcp", "backlog")
                self.assertTrue(kern.im_mcp_aufruf())
                return aufruf()
            return contextvars.copy_context().run(lauf)

        self.nein(im_server(self.verb), "zurueckstellung_vormerken_aus")
        self.nein(im_server(lambda: self.verb("a1-po")), "zurueckstellung_vormerken_aus")  # vor der Prüfung der Rolle
        self.assertEqual(self.vorgemerkt(), [])
        self.assertFalse(kern.im_mcp_aufruf())
        self.assertEqual(self.ok(self.verb())["kriterium"], self.kriterium, "ohne MCP wie bisher, auch bei Schalter aus")
        self.assertEqual(self.vorgemerkt(), [(self.p, self.kriterium, E_PO)])
        self.sql("DELETE FROM zurueckstellung_vorgemerkt")
        self.ein()
        self.assertEqual(self.ok(im_server(self.verb))["kriterium"], self.kriterium)
        self.assertEqual(self.vorgemerkt(), [(self.p, self.kriterium, E_PO)])

    def test_s484_werkzeug_verweigert_eine_einheit_ausserhalb_der_planung(self):
        """Nachbesserung S-484 (Befund 5 der blinden Prüfung): Die Werkzeugbeschreibung nennt einheit_nicht_in_planung. Nimmt die Einheit des E-PO an der
        Planung nicht teil (`planungen.einheiten` nennt eine andere), verweigert das eingeschaltete Werkzeug, ohne Vormerkung und ohne Eintrag des Verbs."""
        self.ein()
        with kern.lesen() as db:
            vorher = db.execute("SELECT einheiten FROM planungen WHERE id = ?", (self.p,)).fetchone()[0]
        self.sql("UPDATE planungen SET einheiten = 'GIBT-ES-NICHT' WHERE id = ?", self.p)
        daten = self.nein(self.werkzeug(), "einheit_nicht_in_planung")["daten"]
        self.assertEqual(daten["planung"], self.p)
        self.assertEqual(self.vorgemerkt(), [])
        self.assertEqual(self.entschieden("planung.zurueckstellung_vorgemerkt"), [])
        self.sql("UPDATE planungen SET einheiten = ? WHERE id = ?", vorher, self.p)
        self.ok(self.werkzeug())
        self.assertEqual(self.vorgemerkt(), [(self.p, self.kriterium, E_PO)])


if __name__ == "__main__":
    unittest.main()
