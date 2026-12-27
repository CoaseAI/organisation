"""RS-03n (Nachbesserung zu RS-03, Feature FK-38): Der Abbruch greift auch in parallelen Suiten.

`prueflauf.ABBRUCH` ist ein `threading.local`. Bei `prozesse > 1` startet `parallel_suite._gleichzeitig` jeden Einzellauf in einem eigenen Faden; dort war die
Naht leer, `prueflauf._abgeloest()` also immer False, und ein verworfener oder abgelöster Lauf lief bis zu seinem Zeitlimit weiter. Seit RS-03n gibt
`_gleichzeitig` die Felder `pruefen` und `beginn` des aufrufenden Fadens an jeden Faden weiter, ohne globale Variable.

Keine echten Sandbox-Prozesse: Der Einzellauf ist ersetzt und fragt die Naht wie `prueflauf._laufen` im Abfragetakt.
Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie `test_rs03_verwerfen_bricht_messlauf.py`.
"""
import threading
import unittest

import hilfe  # noqa: F401  zuerst: legt plattformen/ in sys.path, auch unter pytest
import parallel_suite as ps
import prueflauf
import test_prueflauf as tp

BEFEHL = ["python3", "-m", "unittest", "discover", "-s", "tests"]


def _naht_leeren():
    """Die Naht im aufrufenden Faden wieder leer, wie vor dem Test."""
    for feld in ps.NAHT_FELDER:
        if hasattr(prueflauf.ABBRUCH, feld):
            delattr(prueflauf.ABBRUCH, feld)


class NahtSetzen:
    def naht(self, **werte):
        _naht_leeren()
        self.addCleanup(_naht_leeren)
        for feld, wert in werte.items():
            setattr(prueflauf.ABBRUCH, feld, wert)


class NahtInFaeden(NahtSetzen, unittest.TestCase):
    def test_rs03n_naht_in_worker_faeden(self):
        """k1, k2: Mit gesetzter Naht im aufrufenden Faden liefert `_abgeloest()` in jedem Faden von `_gleichzeitig` True, und `beginn` kommt dort an.
        Gegenprobe: ohne Naht bleibt es False. Die Aufträge laufen wirklich in anderen Fäden."""
        def beginn(gewartet_ms):
            return True

        self.naht(pruefen=lambda: True, beginn=beginn)
        haupt = threading.get_ident()
        self.assertTrue(prueflauf._abgeloest(), "Vorbedingung: im aufrufenden Faden gesetzt")
        self.assertEqual(ps._gleichzeitig([prueflauf._abgeloest] * 3), [True, True, True])
        self.assertEqual(ps._gleichzeitig([lambda: getattr(prueflauf.ABBRUCH, "beginn", None)] * 2), [beginn, beginn])
        self.assertNotIn(haupt, ps._gleichzeitig([threading.get_ident] * 2), "die Aufträge laufen in eigenen Fäden")
        # `prueflauf.beginnt` im Faden fragt den weitergegebenen Haken: False bricht dort ab wie im aufrufenden Faden
        self.naht(pruefen=lambda: False, beginn=lambda gewartet_ms: False)
        with self.assertRaises(prueflauf._Fehler) as fehler:
            ps._gleichzeitig([lambda: prueflauf.beginnt(0)])
        self.assertEqual(fehler.exception.grund, "abgeloest")
        self.assertEqual(ps._gleichzeitig([prueflauf._abgeloest] * 2), [False, False])
        _naht_leeren()
        self.assertEqual(ps._gleichzeitig([prueflauf._abgeloest] * 2), [False, False], "ohne Naht kein Abbruch")
        self.assertFalse(hasattr(prueflauf.ABBRUCH, "pruefen"), "die Fäden setzen nichts im aufrufenden Faden")

    def test_rs03n_naehte_getrennt_je_aufrufer(self):
        """k3 (Negativtest): Zwei gleichzeitige `_gleichzeitig`-Aufrufe aus zwei Fäden mit verschiedenen Nähten (True und False) beeinflussen sich nicht.
        Die Schranke hält alle vier Aufträge, bis beide Aufrufer ihre Naht gesetzt und ihre Fäden gestartet haben.
        RS-03n2: reihenfolgefest. Der Hauptfaden setzt seine eigene Naht (und räumt sie weg), statt eine leere vorauszusetzen; sie bleibt unverändert."""
        def haupt():
            return "haupt"

        self.naht(pruefen=haupt)
        schranke = threading.Barrier(4, timeout=20)
        ergebnisse, fehler = {}, []

        def auftrag():
            schranke.wait()
            return prueflauf._abgeloest()

        def aufrufer(name, wert):
            try:
                prueflauf.ABBRUCH.pruefen = lambda: wert
                ergebnisse[name] = (ps._gleichzeitig([auftrag, auftrag]), prueflauf._abgeloest())
            except BaseException as e:  # noqa: BLE001  im Test festhalten, im Hauptfaden melden
                fehler.append(e)

        faeden = [threading.Thread(target=aufrufer, args=("verworfen", True)), threading.Thread(target=aufrufer, args=("aktiv", False))]
        for faden in faeden:
            faden.start()
        for faden in faeden:
            faden.join(30)
        self.assertEqual(fehler, [])
        self.assertEqual(ergebnisse, {"verworfen": ([True, True], True), "aktiv": ([False, False], False)})
        self.assertIs(getattr(prueflauf.ABBRUCH, "pruefen", None), haupt, "der Hauptfaden behält seine Naht")
        self.assertFalse(hasattr(prueflauf.ABBRUCH, "beginn"), "die Fäden setzen nichts im Hauptfaden")


class ParallelSuiteBrichtAb(NahtSetzen, tp.PrueflaufTest):
    def laufen(self, name):
        """`parallel_suite.laufen` mit zwei Testdateien und ersetztem Einzellauf. Der Ersatz fragt die Naht wie `prueflauf._laufen` im Abfragetakt: bei True
        endet er als fehler `abgeloest`, sonst grün mit Summe und JUnit-Bericht wie ein echter Prozess."""
        temp = self.home / name
        temp.mkdir()
        abgefragt = []

        def exportieren(ziel):
            (ziel / "tests").mkdir(parents=True)
            for datei in ("test_a.py", "test_b.py"):
                (ziel / "tests" / datei).write_text("", encoding="utf-8")

        def einzellauf(art, argv, baum, platz, zeitlimit, lesbar):
            abbruch = prueflauf._abgeloest()
            abgefragt.append(abbruch)
            (platz / "tmp").mkdir()
            if abbruch:
                return "fehler", "abgeloest", ""
            (platz / "tmp" / ps.JUNIT_NAME).write_text('<testsuite tests="1" />', encoding="utf-8")
            (platz.parent / f"{platz.name}.ausgabe").write_text("Ran 1 test in 0s\n\nOK\n", encoding="utf-8")
            return "gruen", "", ""

        pruefung = {"id": f"p-{name}", "befehl": BEFEHL, "zeitlimit_s": 3600, "prozesse": 2}
        ergebnis, grund, _ = ps.laufen(pruefung, None, "python3", temp, (), exportieren, einzellauf, lambda datei, _: datei.read_text(), 10 ** 7)
        return ergebnis, grund, abgefragt

    def test_rs03n_parallel_suite_bricht_ab(self):
        """k2: Über `parallel_suite.laufen` (prozesse 2) befragt der Einzellauf in jedem Faden die Naht des aufrufenden Fadens; bei True brechen beide ab,
        und im Ergebnis steht der Abbruch, nicht grün. Gegenprobe mit False: derselbe Lauf ist grün."""
        self.naht(pruefen=lambda: True)
        ergebnis, grund, abgefragt = self.laufen("abbruch")
        self.assertEqual(abgefragt, [True, True], "jeder Faden sieht die Naht")
        self.assertEqual((ergebnis, grund), ("fehler", "abgeloest"))
        self.naht(pruefen=lambda: False)
        ergebnis, grund, abgefragt = self.laufen("weiter")
        self.assertEqual(abgefragt, [False, False])
        self.assertEqual((ergebnis, grund), ("gruen", ""))


if __name__ == "__main__":
    unittest.main()
