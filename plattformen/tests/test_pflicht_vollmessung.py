"""S-643 (D-411, 3): die Entscheidungspflicht zusammen mit der Vormerkung aus S-652, auf dem Weg echter Läufe (`bericht_abgeben`, `messlauf.ausfuehren`,
`commit_erstellen`, `messlauf_anfordern`).

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie `test_messlauf.py`. In `test_entscheidungspflicht.py` (org-plattform) zöge der Import
die Messlauf-Testmodule in die erste Suite (test_nachmessen.py)."""
from unittest import mock

from hilfe import schreibe_json
from test_messen_gestuft import ROT, GestuftTest, modell_gestuft

import entscheidungspflicht
import festpruefung
import kern
import messlauf
import werkstatt

AGENT = "a1-autor-1"  # der Umsetzer in den Fixtures von `GestuftTest`
FELDER = {"entscheidung": "Weg A statt Weg B", "begruendung": "Beleg: Test rot, Ursache in Zeile 3", "optionen": ["Weg A", "Weg B"],
          "quellen": ["lesen S-1"], "bezug": "Zwischenschritt der Story"}


class MitVollmessung(GestuftTest):
    def setUp(self):
        super().setUp()
        self.basis()
        self.c = self.story(AGENT, {"plattformen/alpha.py": "x = 2\n"})
        m = modell_gestuft()  # eingeschaltet erst jetzt: Arbeitsbaum und erster Commit stehen
        m["platforms"]["entscheidungspflicht"] = list(entscheidungspflicht.SCHRITTE)
        schreibe_json(kern.modell_pfad(), m)

    def buchen(self, schritt):
        with self.als(self.c.agent):
            return self.ok(entscheidungspflicht.schritt_entscheidung_buchen(self.c.id, self.c.fence, schritt, **FELDER))["id"]

    def genutzt(self, schritt):
        return [z["entscheidung"] for z in self.zeilen("entscheidung_nutzung") if z["schritt"] == schritt]

    def vorgemerkt(self):
        return {x["pruefung"]: x["id"] for x in self.nein(self.berichten(self.c), "messplan_offen")["daten"]["laeufe"]}

    def werkzeug_commit(self, inhalt):
        self.schreiben(self.c.ordner, {"plattformen/alpha.py": inhalt})
        with self.als(self.c.agent), mock.patch.object(festpruefung, "pruefen", return_value=[]):
            return werkstatt.commit_erstellen(self.c.id, self.c.fence, "organisation", "Korrektur")

    def fehlt(self, antwort, schritt):
        self.assertEqual(self.nein(antwort, "entscheidung_fehlt")["daten"]["schritt"], schritt)

    def test_messplan_offen_sagt_dass_der_lauf_endet(self):
        """S-1334 (a): Code und Vormerkung wie bisher, der Antworttext beendet den Lauf."""
        self.buchen("bericht")
        daten = self.nein(self.berichten(self.c), "messplan_offen")["daten"]
        self.assertTrue(daten["vorgemerkt"])
        self.assertEqual(daten["ersatz"],
                         "Die Plattform hat die Vollmessung aller Pflicht-Suiten am Commit angefordert und den Bericht vorgemerkt. Ist sie grün, "
                         "nimmt die Plattform ihn ohne neue Abgabe an; sonst bleibt die Story bei dir (`messlaeufe`). Ein neuer Commit verwirft sie. "
                         "Beende den Lauf, die Plattform weckt dich.")

    def test_vormerkung_verbraucht_genau_einen_eintrag_die_annahme_keinen(self):
        erster = self.buchen("bericht")
        self.buchen("bericht")
        voll = self.vorgemerkt()
        self.assertEqual(self.genutzt("bericht"), [erster])
        self.laufen_lassen(*voll.values())
        self.assertEqual(self.eintrag(self.c.id)["bericht_fertig"], 1)
        self.assertEqual(self.genutzt("bericht"), [erster])

    def test_zwei_rote_in_der_vollmessung_commit_anfordern_und_messplan(self):
        self.buchen("bericht")
        voll = self.vorgemerkt()
        for pruefung in ("org-plattform", "org-plattform-2"):
            self.starts.ergebnis[voll[pruefung]] = ROT
        self.laufen_lassen(*voll.values())
        self.nein(self.berichten(self.c), "messplan_rot")  # am selben Commit: kostet keinen Eintrag
        self.assertEqual(len(self.genutzt("bericht")), 1)
        self.fehlt(self.werkzeug_commit("x = 3\n"), "messlauf_rot")
        with self.als(self.c.agent):
            self.fehlt(messlauf.messlauf_anfordern(self.c.id), "messlauf_rot")
        self.buchen("messlauf_rot")  # auf den ersten roten
        self.buchen("commit")
        self.c.commit = self.ok(self.werkzeug_commit("x = 3\n"))["commit"]
        frei = self.buchen("bericht")
        vorher = len(self.zeilen("messlaeufe"))
        self.fehlt(self.berichten(self.c), "messlauf_rot")  # der Messplan-Anstoß wartet auf die Reaktion auf den zweiten
        self.assertEqual((len(self.zeilen("messlaeufe")), self.zeilen("bericht_vormerkungen")), (vorher, []))
        self.assertNotIn(frei, self.genutzt("bericht"), "scheitert der Anstoß, bleibt der Eintrag frei")
        self.buchen("messlauf_rot")
        self.vorgemerkt()
        self.assertIn(frei, self.genutzt("bericht"))
        self.assertEqual(len(self.genutzt("messlauf_rot")), 2)

    def test_neuer_commit_nach_der_vormerkung_der_naechste_bericht_braucht_einen_neuen_eintrag(self):
        self.buchen("bericht")
        self.vorgemerkt()
        self.buchen("commit")
        self.c.commit = self.ok(self.werkzeug_commit("x = 3\n"))["commit"]
        self.assertEqual(self.zeilen("bericht_vormerkungen"), [])
        self.fehlt(self.berichten(self.c), "bericht")
        self.buchen("bericht")
        self.laufen_lassen(*self.vorgemerkt().values())
        self.assertEqual(self.eintrag(self.c.id)["bericht_fertig"], 1)
        self.assertEqual(len(self.genutzt("bericht")), 2)
