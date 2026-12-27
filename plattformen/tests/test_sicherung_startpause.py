"""S-1360 (ADR 157): Die tägliche Sicherung kündigt sich an. Startpause des Takts, Obergrenze, Ende ohne Handgriff; von Hand bleibt alles wie zuvor."""
import os
import re
import subprocess
import sys
import tarfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER

import einspielen
import kern
import sicherung
import takt
from test_s818_sicherung import DS, WslFirma

REPO = Path(__file__).resolve().parents[2]


class Startpause(WslFirma):
    def marke_datei(self):
        return kern.laufzeit() / sicherung.PAUSE_DATEI

    def archive(self):
        ablage = self.home / "sicherung"
        return sorted(ablage.glob("firma-*.tar.gz")) if ablage.exists() else []

    def lauf_aktiv(self):
        """Ein Agentenlauf (Sperre und Marke des Takts)."""
        self.assertTrue(kern.sperre_nehmen("a1-autor-2", "S-laeuft", "L-7", minuten=60))
        marke = einspielen.arbeit_beginnen("umsetzung", "S-laeuft")

        def ende():
            einspielen.arbeit_beenden(marke)
            kern.sperre_loesen("a1-autor-2", "S-laeuft", "L-7")
        return ende


class Warten(Startpause):
    """k1: Laufende Arbeit geht zu Ende, neue beginnt nicht, STOP bleibt bis dahin aus."""

    def test_k1_takt_startet_nichts_laufende_enden_dann_archiv(self):
        story = self.story_bereit()
        ende_lauf = self.lauf_aktiv()
        messlauf = einspielen.arbeit_beginnen("messlauf", "ML-1")
        gesehen = []

        def takt_startet_nichts():
            daten = self.ok(takt.einmal())
            self.assertEqual(daten["gestartet"], [])
            self.assertIn((story, sicherung.PAUSE_GRUND), [(u["gegenstand"], u["grund"]) for u in daten["uebersprungen"]])
            self.assertEqual(self.claude.aufrufe(), [])

        def messlauf_endet():
            self.assertTrue(messlauf.is_file(), "die laufende Messung bleibt")
            einspielen.arbeit_beenden(messlauf)

        schritte = [takt_startet_nichts, ende_lauf, messlauf_endet]

        def warten(_):
            gesehen.append((kern.stop_aktiv(), self.archive()))
            self.assertTrue(schritte, "die Sicherung wartet länger als erwartet")
            schritte.pop(0)()

        with mock.patch.object(sicherung, "_warten", warten):
            self.ok(sicherung.sichern(ankuendigen=True))
        self.assertEqual(schritte, [], "gewartet, bis Lauf und Messung zu Ende waren")
        self.assertEqual(gesehen, [(False, [])] * 3, "beim Warten weder STOP noch Archiv")
        self.assertEqual(len(self.archive()), 1)
        self.assertFalse(kern.stop_aktiv())
        self.assertFalse(self.marke_datei().exists())
        self.assertIn(("umsetzung", story), [(g["art"], g["gegenstand"]) for g in self.ok(takt.einmal())["gestartet"]])

    def test_k1_keine_art_von_arbeit_beginnt(self):
        sicherung._startpause_ankuendigen()
        for art in ("umsetzung", "retry", "eingang", "messlauf", "prueflauf", "zustimmungslauf", "sitzung", "einarbeiten", "integration"):
            with self.subTest(art=art), mock.patch.object(takt, "_ausfuehren_arbeit", side_effect=AssertionError("Arbeit beginnt")):
                ergebnis = takt._starten({"art": art, "agent": "a1-autor-1", "gegenstand": "S-1"})
            self.assertEqual((ergebnis["status"], ergebnis["grund"], ergebnis["is_error"]), ("REFUSED", sicherung.PAUSE_GRUND, None))
        self.assertEqual(einspielen.laufende_arbeit(), [], "keine Marke bleibt liegen")

    def test_k1_marke_kommt_nicht_ins_archiv(self):
        self.ok(sicherung.sichern(ankuendigen=True))
        with tarfile.open(self.archive()[0]) as archiv:
            self.assertNotIn(f"laufzeit/{sicherung.PAUSE_DATEI}", archiv.getnames())
        self.assertIn(sicherung.PAUSE_DATEI, sicherung.LAUFZEIT_OHNE)


class Obergrenze(Startpause):
    """k2: Nach der Obergrenze STOP und Verhalten wie zuvor; von Hand keine Ankündigung."""

    def test_k2_nach_der_obergrenze_stop_und_kein_safe_state(self):
        self.lauf_aktiv()
        echt, stand = sicherung.safe_state_pruefen, []

        def pruefen():
            stand.append((kern.stop_aktiv(), sicherung.startpause_gueltig()))
            return echt()

        with mock.patch.object(sicherung, "PAUSE_OBERGRENZE_S", 2), mock.patch.object(sicherung, "PAUSE_TAKT_S", 0.05), \
                mock.patch.object(sicherung, "safe_state_pruefen", pruefen):
            self.nein(sicherung.sichern(frist_s=0.2, ankuendigen=True), "kein_safe_state")
        self.assertFalse(stand[0][0], "erst warten ohne STOP")
        self.assertTrue(stand[0][1])
        self.assertTrue(stand[-1][0], "dann STOP")
        self.assertFalse(kern.stop_aktiv(), "die eigene Marke ist gelöst")
        self.assertFalse(self.marke_datei().exists(), "die Startpause endet")
        self.assertEqual(self.archive(), [])

    def test_k2_obergrenze_und_diensteinheit(self):
        self.assertEqual(sicherung.PAUSE_OBERGRENZE_S, 30 * 60)
        einheit = (REPO / "operator" / "werkzeuge" / "wsl" / "coaseai-sicherung.service").read_text(encoding="utf-8")
        frist = int(re.search(r"^TimeoutStartSec=([0-9]+)$", einheit, re.M).group(1))
        self.assertGreaterEqual(frist, sicherung.PAUSE_OBERGRENZE_S + 900)

    def test_k2_von_hand_kuendigt_nichts_an_und_wartet_nicht(self):
        self.lauf_aktiv()
        nie = AssertionError("von Hand wird nichts angekündigt")
        with mock.patch.object(sicherung, "_startpause_ankuendigen", side_effect=nie), mock.patch.object(sicherung, "_auslaufen_lassen", side_effect=nie):
            self.nein(sicherung.sichern(frist_s=0.2), "kein_safe_state")
        self.assertFalse(self.marke_datei().exists())
        self.assertFalse(kern.stop_aktiv())

    def test_k2_nur_die_taegliche_sicherung_kuendigt_an(self):
        """Auch das Einspielen und `./firma sichern` rufen nie mit Ankündigung auf."""
        aufrufer = []
        for ordner in ("plattformen", "bootstrap", "operator"):
            for datei in (REPO / ordner).rglob("*.py"):
                if "tests" in datei.parts or datei.name.startswith("test_"):
                    continue
                if re.search(r"ankuendigen=True|_startpause_ankuendigen\(\)$", datei.read_text(encoding="utf-8"), re.M):
                    aufrufer.append(datei.name)
        self.assertEqual(aufrufer, ["dauersicherung.py"])


class Ende(Startpause):
    """k3: Die Pause endet von selbst; ein STOP eines Menschen bleibt."""

    def takt_startet(self, story):
        self.assertIn(("umsetzung", story), [(g["art"], g["gegenstand"]) for g in self.ok(takt.einmal())["gestartet"]])

    def test_k3_hart_beendeter_prozess(self):
        story = self.story_bereit()
        code = ("import sys, time; sys.path.insert(0, sys.argv[1]); import sicherung; sicherung._startpause_ankuendigen(); "
                "print('da', flush=True); time.sleep(120)")
        kind = subprocess.Popen([sys.executable, "-c", code, str(PLATTFORMEN_ORDNER)], stdout=subprocess.PIPE, text=True, env=dict(os.environ))
        self.addCleanup(kind.stdout.close)
        self.addCleanup(kind.wait)
        self.addCleanup(kind.kill)
        self.assertEqual(kind.stdout.readline().strip(), "da")
        self.assertTrue(sicherung.startpause_gueltig())
        self.assertEqual(self.ok(takt.einmal())["gestartet"], [])
        kind.kill()
        kind.wait()
        self.assertTrue(self.marke_datei().exists(), "niemand hat aufgeräumt")
        self.assertFalse(sicherung.startpause_gueltig())
        self.takt_startet(story)

    def test_k3_nach_erfolg(self):
        story = self.story_bereit()
        DS.lauf(umgebung={})
        self.assertFalse(self.marke_datei().exists())
        self.takt_startet(story)

    def test_k3_nach_weigerung(self):
        story = self.story_bereit()
        (kern.laufzeit() / "w.txt").write_text("ghp_" + "a1B2c3D4e5" * 3, encoding="utf-8")
        self.nein(sicherung.sichern(ankuendigen=True), "scan_treffer")
        self.assertFalse(self.marke_datei().exists())
        self.assertFalse(kern.stop_aktiv())
        self.takt_startet(story)

    def test_k3_stop_eines_menschen_bleibt(self):
        ende_lauf = self.lauf_aktiv()

        def warten(_):
            kern.text_schreiben(kern.stop_pfad(), "mensch\n")
            ende_lauf()

        with mock.patch.object(sicherung, "_warten", warten):
            self.ok(sicherung.sichern(ankuendigen=True))
        self.assertEqual(kern.stop_pfad().read_text(encoding="utf-8"), "mensch\n")
        self.assertFalse(self.marke_datei().exists())

    def test_k3_ungueltige_marken_halten_den_takt_nicht_an(self):
        kennung = sicherung._startpause_ankuendigen()
        self.assertTrue(sicherung.startpause_gueltig())
        daten = sicherung._startpause_lesen()
        for name, ablauf in (("abgelaufen", -1), ("weiter als die Obergrenze", sicherung.PAUSE_OBERGRENZE_S + 60)):
            with self.subTest(name):
                kern.json_schreiben(self.marke_datei(), daten | {"ablauf": (kern.jetzt() + timedelta(seconds=ablauf)).isoformat()})
                self.assertFalse(sicherung.startpause_gueltig())
        for name, text in (("unlesbar", "{"), ("keine Angaben", "{}"), ("Liste", "[]"), ("ohne PID", '{"ablauf": "x"}')):
            with self.subTest(name):
                self.marke_datei().write_text(text, encoding="utf-8")
                self.assertFalse(sicherung.startpause_gueltig())
        kern.json_schreiben(self.marke_datei(), daten)
        sicherung._startpause_beenden("fremd")
        self.assertTrue(self.marke_datei().exists(), "nur die eigene Marke")
        sicherung._startpause_beenden(kennung)
        self.assertFalse(self.marke_datei().exists())


if __name__ == "__main__":
    unittest.main()
