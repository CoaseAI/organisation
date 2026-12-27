"""S-892 (Z-44, P0-3): Terminal-Ausgabe säubern. Agententext wird in `cli._ausgeben` und `cli._freigabe_zeile` maskiert (Unicode Cc außer \\n, Cf, Co, Cs, Zl, Zp);
`mcp_stdio._saeubern` verweigert die Annahme solcher Zeichen. k1 v2 (BF-465): cli.main maskiert die gesamte Ausgabe (Messläufe, Altdaten),
`cli._texte_bereinigen` verweigert solche Zeichen mit zeichen_unzulaessig."""
import contextlib
import io
import json
import sys
import unicodedata
import unittest
from unittest import mock

import hilfe  # setzt den Pfad zu plattformen/, wie in den übrigen Tests

import cli
import kern
import mcp_stdio

GIFT = "\x1b[8m" + "\u009b" + "‮"
VERBOTEN = {"Cc", "Cf", "Co", "Cs", "Zl", "Zp"}


def _sauber(text):
    return not any(z != "\n" and unicodedata.category(z) in VERBOTEN for z in text)


class Maskierung(unittest.TestCase):
    def test_maskieren_ersetzt_sichtbar(self):
        aus = mcp_stdio.maskieren(f"a{GIFT}b")
        self.assertTrue(_sauber(aus))
        self.assertIn("<U+001B>", aus)
        self.assertIn("<U+009B>", aus)
        self.assertIn("<U+202E>", aus)
        self.assertTrue(aus.startswith("a") and aus.endswith("b"))

    def test_alle_kategorien(self):
        for z in ("\x07", "​", "", "\ud800", " ", " ", "\r", "\t"):
            self.assertTrue(_sauber(mcp_stdio.maskieren(z)), repr(z))

    def test_zeilenumbruch_und_text_bleiben(self):
        self.assertEqual(mcp_stdio.maskieren("zeile 1\nzeile 2 äöü"), "zeile 1\nzeile 2 äöü")


class Ausgabe(unittest.TestCase):
    def test_ausgeben_maskiert(self):
        puffer = io.StringIO()
        with contextlib.redirect_stdout(puffer):
            code = cli._ausgeben({"status": "DECIDED", "id": f"X{GIFT}", "daten": {"text": f"t{GIFT}"}})
        self.assertEqual(code, 0)
        self.assertTrue(_sauber(puffer.getvalue()))
        self.assertIn("<U+202E>", puffer.getvalue())

    def test_ausgeben_refused_maskiert(self):
        puffer = io.StringIO()
        with contextlib.redirect_stdout(puffer):
            code = cli._ausgeben({"status": "REFUSED", "grund": f"g{GIFT}", "daten": {}})
        self.assertEqual(code, 1)
        self.assertTrue(_sauber(puffer.getvalue()))

    def test_freigabe_zeile_jedes_feld(self):
        z = {"id": f"F-1{GIFT}", "art": f"frei{GIFT}", "von": f"v{GIFT}", "was": f"w{GIFT}", "warum": f"wa{GIFT}", "risiko": f"r{GIFT}", "rollback": f"ro{GIFT}",
             "nachweis": f"n{GIFT}", "gegenstand": {f"k{GIFT}": f"v{GIFT}"}}
        text = cli._freigabe_zeile(z)
        self.assertTrue(_sauber(text))
        # Im Gegenstand schreibt json.dumps ESC (< U+0020) schon selbst sichtbar als \u001b; die acht Textfelder maskiert _freigabe_zeile.
        self.assertGreaterEqual(text.count("<U+001B>"), 8)
        self.assertGreaterEqual(text.count("\\u001b"), 2)
        self.assertGreaterEqual(text.count("<U+009B>"), 9)
        self.assertGreaterEqual(text.count("<U+202E>"), 9)


class Annahme(unittest.TestCase):
    def test_saeubern_verweigert_je_zeichen(self):
        for z in ("\x1b[8m", "\u009b", "‮", " ", ""):
            with self.assertRaises(kern.Verweigert) as ctx:
                mcp_stdio._saeubern({"a": [f"x{z}y"]})
            self.assertEqual(ctx.exception.grund, "zeichen_unzulaessig")

    def test_saeubern_verweigert_schluessel(self):
        with self.assertRaises(kern.Verweigert):
            mcp_stdio._saeubern({f"k{GIFT}": "v"})

    def test_saeubern_laesst_normalen_text(self):
        self.assertEqual(mcp_stdio._saeubern({"a": ["zeile\nzwei äö", 3]}), {"a": ["zeile\nzwei äö", 3]})


OSC52 = "\x1b]52;c;ZWNobyBnZWZhZWhybGljaA==\x07"  # Terminal schreibt sonst in die Zwischenablage


class CliGesamt(hilfe.FirmaTest):
    """S-892 k1 v2 (BF-465): cli.main maskiert jede Ausgabe, cli._texte_bereinigen verweigert verbotene Zeichen."""

    def _messlauf_altdaten(self):
        befund = {"namen": [f"test_rot{OSC52}"], "knoten": [{"ergebnis": "failed", "knoten": f"tests/test_x.py::test_{GIFT}"}]}
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, ausgabe, befund) "
                       "VALUES ('ML-1', 'organisation', 'S-1', 1, 'O1', 'abc0123456789', 'org-plattform-pytest', 'rot', ?, 'o1-x', '2026-12-18T00:00:00+00:00', ?, ?)",
                       (f"grund{GIFT}", f"zeile 1 \x1b[8mverdeckt\nzeile 2 {OSC52}\x1b[2J", json.dumps(befund)))

    def _cli(self, argumente):
        puffer = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(puffer):
            code = cli.main(argumente)
        return code, puffer.getvalue()

    def test_messlauf_ausgabe_und_testname(self):
        self._messlauf_altdaten()
        code, text = self._cli(["messlaeufe", "--id", "ML-1"])
        self.assertEqual(code, 0, text)
        self.assertTrue(_sauber(text), repr(text))
        self.assertIn("test_rot<U+001B>]52;c;", text)
        self.assertIn("<U+0007>", text)
        self.assertIn("<U+001B>[8mverdeckt", text)
        self.assertIn("<U+202E>", text)

    def test_altdaten_zeile_in_liste(self):
        self._messlauf_altdaten()
        code, text = self._cli(["messlaeufe"])
        self.assertEqual(code, 0, text)
        self.assertIn("ML-1", text)
        self.assertTrue(_sauber(text), repr(text))
        self.assertIn("grund<U+001B>[8m", text)

    def test_stdout_danach_wieder_echt(self):
        vorher = sys.stdout
        self._cli(["messlaeufe"])
        self.assertIs(sys.stdout, vorher)

    def test_freitext_argument_verweigert(self):
        with mock.patch.object(cli.messlauf, "liste_mensch") as liste:
            code, text = self._cli(["messlaeufe", "--story", "S-1\x1b[8m"])
        self.assertEqual(code, 1)
        self.assertIn("REFUSED zeichen_unzulaessig", text)
        liste.assert_not_called()
        self.assertTrue(_sauber(text))

    def test_freitext_jedes_gift_verweigert(self):
        for z in ("\x1b[8m", "\u009b", "‮", OSC52):
            code, text = self._cli(["messlaeufe", "--story", f"S-1{z}"])
            self.assertEqual((code, "REFUSED zeichen_unzulaessig" in text), (1, True), repr(z))

    def test_zeilenumbruch_im_einzeiligen_feld_faelscht_keine_zeile(self):
        z = {"id": "F-1", "art": "frei", "von": "v", "was": "w", "warum": "wa", "risiko": "r", "rollback": "ro",
             "nachweis": "n\n  Es wirkt: {\"harmlos\": true}", "gegenstand": {"echt": 1}}
        text = cli._freigabe_zeile(z)
        self.assertEqual([zeile for zeile in text.splitlines() if zeile.startswith("  Es wirkt:")], ['  Es wirkt:{"echt": 1}'])
        self.assertIn("n⏎  Es wirkt:", text)


if __name__ == "__main__":
    unittest.main()
