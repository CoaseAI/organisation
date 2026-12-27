"""S-788 (U5): Beobachtungen der Suite org-plattform-2 (test_[k-z]*), die sonst nur Dateien der Mac-Liste machen.

Wie `test_c_s788_container.py`: je fehlender Beobachtung macht ein Test genau diese, ohne launchctl, Sandbox und echtes claude.
"""
from test_launcher import LauferTest
from test_zustimmung import ZustimmungTest

import kern
import launcher
import prueflauf
import statuszeile


class Zustimmen(ZustimmungTest):
    def test_s788_unbekannter_auftrag_verweigert(self):
        self.nein(self.zustimmen(self.version({"mandates/a1.md": "# neu\n"}), auftrag="FG-999"), "auftrag_ungueltig")


class Launcher(LauferTest):
    def test_s788_modellprobe_bei_stop(self):
        kern.stop_pfad().write_text("x", encoding="utf-8")
        self.nein(launcher.modellprobe(), "stop")
        self.assertEqual(self.claude.aufrufe(), [])

    def test_s788_ungueltige_statuszeile_ist_ungebucht(self):
        sitzung = "11111111-2201-4333-8444-555555555555"
        statuszeile.ordner().mkdir(parents=True, exist_ok=True)
        (statuszeile.ordner() / f"{sitzung}.json").write_text("[1]", encoding="utf-8")
        self.assertEqual(launcher.interaktiv_buchen("stabs-agent", sitzung, kern.jetzt_iso())["grund"], "statuszeile_ungueltig")
        self.assertEqual(self.letzter("launcher.interaktiv_ungebucht")["daten"]["grund"], "statuszeile_ungueltig")

    def test_s788_abgerissene_sitzung_wird_aufgeraeumt(self):
        sitzung = "22222222-3333-4444-8555-666666666666"
        ordner = kern.laufzeit() / "sitzungen_aktiv"
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / f"{sitzung}.json").write_text('{"agent": "stabs-agent"}', encoding="utf-8")  # ohne Launcher-Prozess: abgerissen
        self.assertEqual(launcher.sitzungen_aufraeumen(), [sitzung])
        self.assertEqual(self.letzter("launcher.sitzung_abgerissen")["daten"]["sitzung"], sitzung)


class Pruefen(LauferTest):
    def test_s788_prueflauf_unbekannte_story(self):
        self.nein(prueflauf.ausfuehren("S-99"), "eintrag_unbekannt")
