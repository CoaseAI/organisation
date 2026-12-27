"""S-826 (F-233:k1): Ein test-Kriterium mit org-plattform-pytest braucht eine Auswahl (`<prüfung>@<datei>`), sonst REFUSED mit Vorschlag. Der Messlauf mit Auswahl (ML-3378) lief auf Main in 33 s, weit unter dem Zeitlimit von 3600 s."""
import unittest

import yaml

from hilfe import PLATTFORMEN_ORDNER

import kern
import prueflauf

MODELL = {"platforms": yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml").read_text(encoding="utf-8"))}
NAME = "org-plattform-pytest"


class PytestAuswahlKriterium(unittest.TestCase):
    def test_ohne_auswahl_wird_verweigert_mit_vorschlag(self):
        with self.assertRaises(kern.Verweigert) as r:
            prueflauf.pruefung_pruefen("test", NAME, MODELL)
        self.assertEqual(r.exception.grund, "pruefung_pytest_ohne_auswahl")
        self.assertIn(NAME + "@", r.exception.daten["vorschlag"])

    def test_mit_auswahl_ist_zugelassen(self):
        prueflauf.pruefung_pruefen("test", NAME + "@plattformen/tests/test_kern.py", MODELL)
        prueflauf.pruefung_pruefen("test", NAME + "@plattformen/tests/test_kern.py,plattformen/tests/test_zaehlbar.py", MODELL)

    def test_ungueltige_auswahl_wird_verweigert(self):
        for auswahl in ("-k x", "bootstrap/tests/test_x.py", "../x.py"):
            with self.assertRaises(kern.Verweigert):
                prueflauf.pruefung_pruefen("test", f"{NAME}@{auswahl}", MODELL)

    def test_falsche_art_und_unittest_suite_bleiben_verweigert(self):
        with self.assertRaises(kern.Verweigert):
            prueflauf.pruefung_pruefen("linter", NAME + "@plattformen/tests/test_kern.py", MODELL)
        with self.assertRaises(kern.Verweigert):
            prueflauf.pruefung_pruefen("test", "org-plattform@plattformen/tests/test_kern.py", MODELL)

    def test_aufteilen(self):
        self.assertEqual(prueflauf.pruefung_aufteilen(NAME), (NAME, []))
        self.assertEqual(prueflauf.pruefung_aufteilen("a@b.py, c.py"), ("a", ["b.py", "c.py"]))


class PrueflaufEinzelnMitAuswahl(unittest.TestCase):
    """FR-324 B2: der Prüflauf-Pfad `_einzeln` mit der Auswahl aus dem Kriterium."""

    BAUM = {"produkt": "organisation", "commit": "0" * 40, "grund": "", "ordner": "x"}

    def _lauf(self, pruefung, datei_pruefung=None):
        kriterium = {"schluessel": "k1", "version": 1, "pruefung": pruefung, "pruefart": "test"}
        sandbox = lambda: False  # noqa: E731  stoppt nach der Auswahlprüfung mit sandbox_fehlt
        alt = prueflauf.auswahl_dateien_pruefen
        if datei_pruefung is not None:
            prueflauf.auswahl_dateien_pruefen = datei_pruefung
        try:
            return prueflauf._einzeln(kriterium, MODELL, self.BAUM, sandbox, None, set())
        finally:
            prueflauf.auswahl_dateien_pruefen = alt

    def test_gueltige_auswahl_kommt_durch_die_pruefung(self):
        aufrufe = []
        zeile = self._lauf(NAME + "@plattformen/tests/test_kern.py", lambda p, c, a: aufrufe.append((p, c, tuple(a))))
        self.assertEqual(zeile["grund"], "sandbox_fehlt")
        self.assertEqual(aufrufe, [("organisation", "0" * 40, ("plattformen/tests/test_kern.py",))])

    def test_ungueltige_auswahl_gibt_auswahl_ungueltig(self):
        self.assertEqual(self._lauf(NAME + "@-k x")["grund"], "auswahl_ungueltig")

    def test_fehlende_datei_oder_symlink_gibt_auswahl_ungueltig(self):
        for ursache in ("symlink", None):
            def verweigern(p, c, a, ursache=ursache):
                raise kern.Verweigert("auswahl_datei_fehlt", datei=a[0], ursache=ursache or "")
            self.assertEqual(self._lauf(NAME + "@plattformen/tests/test_kern.py", verweigern)["grund"], "auswahl_ungueltig")


if __name__ == "__main__":
    unittest.main()
