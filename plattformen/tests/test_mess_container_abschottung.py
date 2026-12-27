"""S-928 (F-268, OPL-220 B): Abschottung des Mess-Containers. Der Start behaelt kein Netz, read-only, cap-drop ALL und einen Nutzer ohne root.
Je Option ein Negativtest: Wird sie verfaelscht oder durch eine Lockerung ersetzt, weist die Gegenprobe den Aufruf ab. Dazu die benannte Abwahl:
die zwei bwrap-Tests aus S-849 laufen in test_parallel_suite.BF444OhneSandbox ohne Sandbox-Attrappe-Lockerung der Produktion."""
import unittest

import hilfe  # noqa: F401  zuerst: legt plattformen/ in sys.path
import container_lauf

from test_container_lauf import BEFEHL, DIGEST

NAME = "coase-mess-0123456789abcdef"


def aufruf():
    return container_lauf.aufruf({"digest": DIGEST}, "/x/coase-messraum/q", "/x/coase-messraum/e", BEFEHL, 60, NAME)


def ersetzt(argv, option, wert):
    i = argv.index(option)
    return [*argv[:i + 1], wert, *argv[i + 2:]]


class Abschottung(unittest.TestCase):
    def test_start_behaelt_alle_optionen(self):
        argv = aufruf()
        i = argv.index("--network")
        self.assertEqual(argv[i + 1], "none")
        self.assertIn("--read-only", argv)
        self.assertEqual(argv[argv.index("--cap-drop") + 1], "ALL")
        self.assertEqual(argv[argv.index("--user") + 1], "65534:65534")
        self.assertEqual(argv[argv.index("--security-opt") + 1], "no-new-privileges")
        for verboten in ("--privileged", "--cap-add"):
            self.assertNotIn(verboten, argv)
        container_lauf.aufruf_pruefen(argv)
        container_lauf.optionen_pruefen(argv)

    def abgewiesen(self, argv):
        with self.assertRaises(container_lauf.Abgewiesen):
            container_lauf.aufruf_pruefen(argv)

    def test_negativ_netz(self):
        for wert in ("bridge", "host"):
            with self.subTest(wert=wert):
                self.abgewiesen(ersetzt(aufruf(), "--network", wert))

    def test_negativ_read_only(self):
        self.abgewiesen([t for t in aufruf() if t != "--read-only"])

    def test_negativ_cap_drop(self):
        argv = ersetzt(aufruf(), "--cap-drop", "NET_RAW")
        with self.assertRaises(container_lauf.Abgewiesen):
            container_lauf.optionen_pruefen(argv)
        i = argv.index("--cap-drop")
        self.abgewiesen([*argv[:i], "--cap-add", "SYS_ADMIN", *argv[i:]])

    def test_negativ_root(self):
        for wert in ("0:0", "root", "0"):
            with self.subTest(wert=wert), self.assertRaises(container_lauf.Abgewiesen):
                container_lauf.optionen_pruefen(ersetzt(aufruf(), "--user", wert))

    def test_negativ_privileged(self):
        argv = aufruf()
        self.abgewiesen([*argv[:2], "--privileged", *argv[2:]])


class BenannteAbwahl(unittest.TestCase):
    """S-1042: Die zwei S-849-Tests stehen in echter Sandbox-Fassung (GleichWieSeriell, mit_sandbox, ohne Attrappe); im Mess-Container sind sie gezielt und
    namentlich ueber die Mac-Liste abgewaehlt (macos_tests.yaml), keine pauschale Abwahl. Die Attrappen-Klasse BF444OhneSandbox darf bleiben."""
    NAMEN = ("test_s849_bf444_serieller_vollauf_mit_einer_testdatei_schreibt_echte_junit",
             "test_s849_bf444_auswahl_laeuft_weiter_ohne_junit_der_suite")

    def test_bf444_tests_stehen_in_echter_sandbox_fassung(self):
        import test_parallel_suite as tps
        for name in self.NAMEN:
            with self.subTest(name=name):
                self.assertTrue(hasattr(tps.GleichWieSeriell, name))
                self.assertTrue(hasattr(tps.BF444OhneSandbox, name))
                # Die echte Fassung patcht weder _Sandbox noch _laufen; nur die Attrappe ueberschreibt run().
                self.assertNotIn("run", vars(tps.GleichWieSeriell))
                self.assertIn("run", vars(tps.BF444OhneSandbox))

    def test_abwahl_im_container_gezielt_und_namentlich(self):
        import test_mac_liste as tml
        eintrag = next(e for e in tml.laden()["macos_tests"] if e["id"] == "test_parallel_suite")
        self.assertEqual(eintrag["behandlung"], "bleibt_auf_dem_mac")
        for name in self.NAMEN:
            with self.subTest(name=name):
                self.assertIn("GleichWieSeriell." + name, eintrag["tests"])
                self.assertNotIn("BF444OhneSandbox." + name, eintrag["tests"])
        self.assertIn("tests", eintrag, "keine pauschale Abwahl der Datei")
        self.assertEqual(eintrag["linux_lauf"], "mit")
        self.assertNotIn("linux_ohne", eintrag, "im Linux-Vollauf laufen die Tests mit")


if __name__ == "__main__":
    unittest.main()
