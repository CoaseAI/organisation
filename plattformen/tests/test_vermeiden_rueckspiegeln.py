"""S-1734 (D-8222): Vermeidungsfrage beim Schließen einer escalate.gruender (k1, k2) und die zwei Regeln im Auftrag jedes Agenten (k3)."""
import hashlib
import json
import unittest

from hilfe import FirmaTest

import bus
import kern
import profile
import rahmen
import test_modell_echt

ESKALIEREND = "vom Eskalierenden"
ABSCHLIESSEND = "Einschätzung des Abschließenden"
ANTWORT = {"frage": "Gilt die Grenze auch für Bündel?", "zeitpunkt": "beim Schneiden der Story", "adressat": "T-PO O2", "herkunft": ESKALIEREND}
NICHT_VERMEIDBAR = {"nicht_vermeidbar": "Nur der Gründer setzt diesen Wert.", "herkunft": ABSCHLIESSEND}


class Vermeidungsfrage(FirmaTest):
    def setUp(self):
        super().setUp()
        rahmen.festlegen("mensch:gruender")

    def eskalieren(self, gegenstand="G-1"):
        with self.als("einheit-a-po"):
            verb = self.ok(rahmen.verb("escalate.gruender", gegenstand, "Konflikt", einheit="A"))["id"]
        self.lauf_buchen("sauber", ende="2099-01-01T00:00:00+00:00")
        return verb

    def schliessen(self, verb, vermeidung=None):
        return rahmen.verb("resolve.evidence", verb, "entschieden", nachweis_lauf="sauber", vermeidung=vermeidung)

    def stand(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM verben ORDER BY rowid"))

    def test_ohne_antwort_verweigert_und_ohne_wirkung(self):
        verb = self.eskalieren()
        vorher, laenge = self.stand(), len(self.kette())
        for leer in (None, {}):
            with self.subTest(vermeidung=leer):
                self.nein(self.schliessen(verb, leer), "vermeidung_fehlt")
        self.assertEqual(self.stand(), vorher, "die Eskalation bleibt offen, kein neues Verb")
        neu = [(e["art"], e["ergebnis"]) for e in self.kette()[laenge:]]
        self.assertEqual(neu, [("rahmen.verb", "REFUSED")] * 2, "außer der üblichen REFUSED-Zeile entsteht nichts")

    def test_unvollstaendig_oder_falsch_verweigert(self):
        verb = self.eskalieren()
        faelle = [({f: w for f, w in ANTWORT.items() if f != feld}, "vermeidung_fehlt") for feld in ANTWORT]
        faelle += [({**ANTWORT, "frage": "  "}, "vermeidung_fehlt"), ({"nicht_vermeidbar": "", "herkunft": ABSCHLIESSEND}, "vermeidung_fehlt"),
                   ({"nicht_vermeidbar": "Grund"}, "vermeidung_fehlt"), ({**ANTWORT, "herkunft": "geraten"}, "vermeidung_herkunft_ungueltig"),
                   ({**ANTWORT, "nicht_vermeidbar": "beides"}, "vermeidung_ungueltig"), ({**ANTWORT, "zusatz": "x"}, "vermeidung_ungueltig"),
                   ("nicht vermeidbar", "vermeidung_ungueltig"), ({**ANTWORT, "frage": "x" * (rahmen.VERMEIDUNG_TEXT_MAX + 1)}, "text_zu_lang:vermeidung")]
        for vermeidung, grund in faelle:
            with self.subTest(vermeidung=vermeidung):
                self.nein(self.schliessen(verb, vermeidung), grund)
        self.assertEqual([v["status"] for v in self.stand()], ["offen"])

    def test_mit_antwort_oder_nicht_vermeidbar_geht_er_durch(self):
        for gegenstand, vermeidung in (("G-1", ANTWORT), ("G-2", NICHT_VERMEIDBAR)):
            with self.subTest(gegenstand=gegenstand):
                with self.als("einheit-a-po"):
                    verb = self.ok(rahmen.verb("escalate.gruender", gegenstand, "Konflikt", einheit="A"))["id"]
                self.lauf_buchen("lauf-" + gegenstand, ende="2099-01-01T00:00:00+00:00")
                antwort = self.ok(rahmen.verb("resolve.evidence", verb, "entschieden", nachweis_lauf="lauf-" + gegenstand, vermeidung=vermeidung))
                self.assertEqual(antwort["vermeidung"], vermeidung)
                zeilen = {v["id"]: v for v in self.stand()}
                self.assertEqual(zeilen[verb]["status"], "geschlossen")
                self.assertEqual(json.loads(zeilen[antwort["id"]]["daten"])["vermeidung"], vermeidung)

    def test_freitext_nur_in_der_tabelle_nicht_in_der_kette(self):
        verb = self.eskalieren()
        self.ok(self.schliessen(verb, ANTWORT))
        eintrag = self.letzter("rahmen.verb")
        roh = json.dumps(ANTWORT, ensure_ascii=False, sort_keys=True).encode("utf-8")
        self.assertEqual(eintrag["daten"]["daten"]["vermeidung"], {"vermeidbar": True, "herkunft": ESKALIEREND, "sha256": hashlib.sha256(roh).hexdigest()})
        self.assertNotIn(ANTWORT["frage"], json.dumps(eintrag, ensure_ascii=False))

    def test_andere_verben_brauchen_die_antwort_nicht(self):
        with self.als("einheit-a-po"):
            verb = self.ok(rahmen.verb("restrict", "A1", "Grund"))["id"]
        self.lauf_buchen("sauber", ende="2099-01-01T00:00:00+00:00")
        self.ok(self.schliessen(verb))

    def test_werkzeug_nennt_das_feld_als_objekt(self):
        schema = rahmen.verb.werkzeug["inputSchema"]
        self.assertEqual(schema["properties"]["vermeidung"], {"type": "object"})
        self.assertNotIn("vermeidung", schema["required"])

    def test_gruender_erledigt_ohne_das_feld(self):
        self.eskalieren()
        with self.als(None):
            nachricht = self.ok(bus.eingang_mensch("gruender"))["nachrichten"][0]
            self.assertEqual(nachricht["code"], "escalation.raise")
            self.ok(bus.erledigen_mensch("gruender", nachricht["id"]))
            self.assertEqual(self.ok(bus.eingang_mensch("gruender"))["nachrichten"], [])


@unittest.skipIf(test_modell_echt.yaml is None or not test_modell_echt.MODELL.exists(), "PyYAML oder model/ fehlt")
class RegeltextImAuftrag(FirmaTest):
    REGELN = (profile.VERMEIDUNGSFRAGE_REGEL, profile.RUECKSPIEGELN_REGEL)

    def setUp(self):
        super().setUp()
        kern.modell_pfad().write_text(json.dumps(test_modell_echt.kompilieren(), ensure_ascii=False, default=str), encoding="utf-8")
        self.m = kern.modell()

    def einmal(self, text):
        for regel in self.REGELN:
            self.assertEqual(text.count(regel), 1)
        for anfang in ("Vermeidungsfrage:", "Rückspiegeln vor jeder Übergabe:"):
            self.assertEqual(text.count(anfang), 1, anfang)

    def test_jeder_agent_und_subagent_genau_einmal(self):
        self.assertTrue(self.m["agents"])
        for kennung in self.m["agents"]:
            with self.subTest(agent=kennung):
                daten = kern.agent(kennung, self.m)
                blueprint = kern.blueprint_von(daten, self.m)
                self.einmal(profile.agentendatei(daten, blueprint, self.m))
                self.einmal(profile.subagent_regeln(daten, blueprint, self.m))
                for variante in (profile.stab_sitzung_agent(daten, blueprint, self.m, nachrichten=True),
                                 profile.stab_sitzung_voll_agent(daten, blueprint, self.m, voll=True)):
                    if variante is not None:
                        self.einmal(variante[kennung]["prompt"])

    def test_eskalieren_bleibt_erwuenscht_und_ist_keine_kennzahl(self):
        for teil in ("Die Zahl der Eskalationen ist keine Kennzahl", "Eskalieren bleibt erlaubt und erwünscht", "Der Gründer wird nie danach gefragt",
                     ESKALIEREND, ABSCHLIESSEND, "nicht vermeidbar"):
            self.assertIn(teil, profile.VERMEIDUNGSFRAGE_REGEL)
        for teil in ("bestätigt oder berichtigt", "Schweigen ist keine Zustimmung", "Innerhalb eines Teams", "Nach außen geht weiter nichts ohne Freigabe"):
            self.assertIn(teil, profile.RUECKSPIEGELN_REGEL)


if __name__ == "__main__":
    unittest.main()
