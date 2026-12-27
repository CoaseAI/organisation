"""S-489 (Z-38 A-k7, Feature F-178, k1; Träger H-24, H-34, Q-Begriff-PlanHash): Plan an Stand.

Der Planantrag hält den Stand des Hauptzweigs je Produkt der Planung fest, und die Planfreigabe gilt nur für diesen Stand: Hat sich der Hauptzweig seit dem
Antrag bewegt, wird die Erteilung verweigert (`plan_stand_veraltet`). Ein Antrag aus dem Bestand ohne das Feld (keine Produkte oder vor S-489) wird nicht
geprüft; die Bindung steht als Daten im gegenstand-JSON, es gibt keine Migration. Der Git-Stand wird über `integration.hauptzweig_commit` gelesen; die Tests
setzen ihn fest, statt echte Repos zu bauen.
"""
import json
import unittest
from unittest import mock

from hilfe import FirmaTest, schreibe_json

import freigabe
import integration
import kern
import planung


class PlanAnStand(FirmaTest):
    def setUp(self):
        super().setUp()
        # Team A1 bekommt ein Produkt, damit der Plan an dessen Hauptzweig gebunden wird.
        m = json.loads((self.home / "laufzeit" / "modell.json").read_text(encoding="utf-8"))
        for t in m["teams"]:
            if t["id"] == "A1":
                t["produkte"] = ["probe"]
        schreibe_json(self.home / "laufzeit" / "modell.json", m)
        self.commit = {"probe": "c1"}
        patcher = mock.patch.object(integration, "hauptzweig_commit", lambda produkt: self.commit.get(produkt))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.story = self.story_bereit(freigeben=False, pruefung="unittest")
        self.p = self.planung_von(self.story)["id"]
        self.teams_fertig(self.p)

    def beantragen(self):
        with self.als("stabs-agent"):
            return freigabe.freigabe_anfragen("planung", "Planung", "Probe", "keines", "ablehnen", "Vorlage", {"planung": self.p})

    def erteilen(self, antrag, mensch="gruender"):
        with self.als(None):
            return freigabe.erteilen(antrag, mensch)

    def gegenstand(self, antrag):
        with kern.lesen() as db:
            return json.loads(db.execute("SELECT gegenstand FROM freigaben WHERE id = ?", (antrag,)).fetchone()["gegenstand"])

    def test_s489_stand_je_produkt_der_teams(self):
        """Teilaussage „an den Stand des Hauptzweigs gebunden“: Der Stand ist der Commit je Produkt der Teams der Planung."""
        with kern.lesen() as db:
            self.assertEqual(planung._planung_produkte(db, self.p, kern.modell()), ["probe"])
            self.assertEqual(planung.hauptzweig_stand(db, self.p), {"probe": "c1"})

    def test_s489_antrag_bindet_plan_an_hauptzweig_stand_und_erteilt_bei_gleichem_stand(self):
        """Der Antrag hält den Stand fest (H-24); bei unverändertem Stand wird erteilt."""
        antrag = self.ok(self.beantragen())["id"]
        self.assertEqual(self.gegenstand(antrag)["hauptzweig_stand"], {"probe": "c1"})
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.planung_von(self.story)["status"], "freigegeben")

    def test_s489_negativ_veralteter_stand_wird_verweigert_bestand_ausgenommen(self):
        """Teilaussage „ein veralteter Plan wird verweigert“: Bewegt sich der Hauptzweig nach dem Antrag, verweigert die Erteilung. Ohne das Feld (Bestand)
        wird nicht geprüft, auch bei bewegtem Hauptzweig."""
        antrag = self.ok(self.beantragen())["id"]
        self.commit["probe"] = "c2"  # der Hauptzweig ist weiter
        with self.als(None):
            antwort = self.nein(freigabe.erteilen(antrag, "gruender"), "plan_stand_veraltet")
        self.assertEqual(antwort["daten"]["produkte"], ["probe"])
        self.assertEqual(antwort["daten"]["beantragt"], {"probe": "c1"})
        self.assertEqual(antwort["daten"]["jetzt"], {"probe": "c2"})
        self.assertEqual(self.planung_von(self.story)["status"], "beantragt")
        # Bestand: ohne das Feld keine Prüfung, auch bei bewegtem Hauptzweig.
        with kern.transaktion() as db:
            g = json.loads(db.execute("SELECT gegenstand FROM freigaben WHERE id = ?", (antrag,)).fetchone()["gegenstand"])
            del g["hauptzweig_stand"]
            db.execute("UPDATE freigaben SET gegenstand = ? WHERE id = ?", (json.dumps(g), antrag))
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.planung_von(self.story)["status"], "freigegeben")

    def test_s489_befund_stand_beim_antrag_unlesbar_verweigert_die_erteilung(self):
        """Befund 1: Ist der Stand beim Antrag nicht lesbar (None, z. B. HEAD losgelöst) und bei der Erteilung wieder None, galt None == None als unverändert.
        Jetzt verweigert die Erteilung fail-closed, auch wenn der Hauptzweig danach lesbar ist."""
        self.commit.clear()  # hauptzweig_commit liefert None
        antrag = self.ok(self.beantragen())["id"]
        self.assertEqual(self.gegenstand(antrag)["hauptzweig_stand"], {"probe": None})
        with self.als(None):
            antwort = self.nein(freigabe.erteilen(antrag, "gruender"), "plan_stand_unlesbar")
        self.assertEqual(antwort["daten"]["produkte"], ["probe"])
        self.assertEqual(self.planung_von(self.story)["status"], "beantragt")
        self.commit["probe"] = "c1"  # auch ein inzwischen lesbarer Stand bindet den Antrag nicht nachträglich
        with self.als(None):
            self.nein(freigabe.erteilen(antrag, "gruender"), "plan_stand_unlesbar")
        self.assertEqual(self.planung_von(self.story)["status"], "beantragt")

    def _modell_pruefung(self, befehl):
        pfad = self.home / "laufzeit" / "modell.json"
        m = json.loads(pfad.read_text(encoding="utf-8"))
        next(e for e in m["platforms"]["pruefungen"] if e["id"] == "unittest")["befehl"] = befehl
        schreibe_json(pfad, m)

    def test_s489_befund_anderer_plan_hash_verweigert_die_erteilung_messbefehl(self):
        """Befund 2: Ändert sich nach dem Antrag ein Messbefehl im Modell, ist der Plan-Hash ein anderer; die Erteilung verweigert (`plan_hash_abweichend`),
        bei unverändertem Hauptzweig. Mit dem alten Befehl ist der Hash wieder derselbe, dann wird erteilt."""
        antrag = self.ok(self.beantragen())["id"]
        beantragt = self.gegenstand(antrag)["plan_hash"]
        alt = next(e for e in kern.modell()["platforms"]["pruefungen"] if e["id"] == "unittest")["befehl"]
        self._modell_pruefung(["python3", "-m", "unittest", "discover", "-s", "tests/anders"])
        with self.als(None):
            antwort = self.nein(freigabe.erteilen(antrag, "gruender"), "plan_hash_abweichend")
        self.assertEqual(antwort["daten"]["beantragt"], beantragt)
        self.assertNotEqual(antwort["daten"]["jetzt"], beantragt)
        self.assertEqual(self.planung_von(self.story)["status"], "beantragt")
        self._modell_pruefung(alt)
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.planung_von(self.story)["status"], "freigegeben")

    def test_s489_befund_anderer_plan_hash_verweigert_die_erteilung_auswertungsskript(self):
        """Befund 2: Ein anderes Auswertungsskript (sha256 im Planinhalt) nach dem Antrag verweigert die Erteilung ebenso."""
        antrag = self.ok(self.beantragen())["id"]
        with mock.patch.object(planung, "_auswertungsskript", lambda: {"pfad": planung.AUSWERTUNGSSKRIPT, "sha256": "f" * 64}):
            with self.als(None):
                self.nein(freigabe.erteilen(antrag, "gruender"), "plan_hash_abweichend")
        self.assertEqual(self.planung_von(self.story)["status"], "beantragt")

    def test_s489_negativ_bestand_ohne_plan_hash_wird_nicht_nachgerechnet(self):
        """Befund 2, Negativ: Ein Antrag aus dem Bestand ohne `plan_hash` wird darin nicht geprüft (keine Migration)."""
        antrag = self.ok(self.beantragen())["id"]
        with kern.transaktion() as db:
            g = json.loads(db.execute("SELECT gegenstand FROM freigaben WHERE id = ?", (antrag,)).fetchone()["gegenstand"])
            del g["plan_hash"]
            db.execute("UPDATE freigaben SET gegenstand = ? WHERE id = ?", (json.dumps(g), antrag))
        self._modell_pruefung(["python3", "-m", "unittest", "discover", "-s", "tests/anders"])
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.planung_von(self.story)["status"], "freigegeben")


if __name__ == "__main__":
    unittest.main()
