"""F-253:k1 (S-1040), Nachweis zu Z-44 P0-2 über `cli._pruefen`: die Prüfung `wurzel` ist rot bei einer fremden Datei in der Wurzel der Firma und bei einem
Brief in postfach/an-grundstruktur ohne Kettenzeile `nachweis.brief_an_grundstruktur` (`brief_an_grundstruktur`); mit Kettenzeile ist sie grün.
Die übrigen Prüfungen sind auf grün gestellt, damit nur `wurzel` den Ausschlag gibt.
S-1320:k1: `CLAUDE.local.md` geht nur als leere reguläre Datei ohne Schreibbit durch, mit Hinweis in der Info; Fälle (a) bis (e)."""
import os
from unittest import mock

from hilfe import FirmaTest

import cli
import detail


def _gruen(name):
    return lambda *a, **k: {"pruefung": name, "ok": True, "info": "ok"}


class PruefenWurzelBrief(FirmaTest):
    def setUp(self):
        super().setUp()
        for name in ("laufzeit", "geruest", "postfach", "produkte", "werkstatt", "sicherung", ".claude"):
            (self.home / name).mkdir(exist_ok=True)
        (self.home / "postfach" / "an-grundstruktur").mkdir(parents=True, exist_ok=True)
        for name in ("CLAUDE.md", "firma", "firma.cmd", ".mcp.json"):
            (self.home / name).write_text("", encoding="utf-8")

    def pruefen(self):
        with mock.patch.multiple(cli, _modell_pruefen=_gruen("modell"), _linter=_gruen("linter"), _plattformen=_gruen("plattformen"),
                                 _produkte=_gruen("produkte"), _ablage=_gruen("ablage")), \
                mock.patch.object(detail, "pruefung", return_value={"ok": True, "info": "ok", "tage": {}}):
            with self.als(None):
                antwort = cli._pruefen(False)
        zeile = [e for e in antwort["daten"]["ergebnisse"] if e["pruefung"] == "wurzel"]
        self.assertEqual(len(zeile), 1, antwort)
        return antwort, zeile[0]

    def test_fremde_datei_in_der_wurzel_ist_rot(self):
        (self.home / "fremd.txt").write_text("x", encoding="utf-8")
        antwort, wurzel = self.pruefen()
        self.assertFalse(wurzel["ok"])
        self.assertIn("unbekannt in der Wurzel: fremd.txt", wurzel["info"])
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "pruefung_fehlgeschlagen"))

    def test_brief_ohne_kettenzeile_ist_rot(self):
        (self.home / "postfach" / "an-grundstruktur" / "ohne-kette.md").write_text("x", encoding="utf-8")
        antwort, wurzel = self.pruefen()
        self.assertFalse(wurzel["ok"])
        self.assertIn("Brief ohne Kettenzeile: ohne-kette.md", wurzel["info"])
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "pruefung_fehlgeschlagen"))

    def test_saubere_wurzel_ist_gruen(self):
        _, wurzel = self.pruefen()
        self.assertTrue(wurzel["ok"], wurzel)
        self.assertNotIn("CLAUDE.local.md", wurzel["info"])

    def claude_local(self, inhalt="", rechte=0o444):
        datei = self.home / "CLAUDE.local.md"
        datei.write_text(inhalt, encoding="utf-8")
        datei.chmod(rechte)
        return datei

    def assert_claude_local_rot(self):
        antwort, wurzel = self.pruefen()
        self.assertFalse(wurzel["ok"], wurzel)
        self.assertEqual(wurzel["info"], "unbekannt in der Wurzel: CLAUDE.local.md")
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "pruefung_fehlgeschlagen"))

    def test_s1320_k1a_leer_ohne_schreibrecht_ist_gruen_mit_hinweis(self):
        self.claude_local()
        antwort, wurzel = self.pruefen()
        self.assertTrue(wurzel["ok"], wurzel)
        self.assertIn("Hinweis: CLAUDE.local.md", wurzel["info"])
        self.assertEqual(antwort["status"], "DECIDED", antwort)

    def test_s1320_k1a_os_access_entscheidet_nicht(self):
        self.claude_local()
        with mock.patch.object(os, "access", return_value=True):
            _, wurzel = self.pruefen()
        self.assertTrue(wurzel["ok"], wurzel)

    def test_s1320_k1b_mit_inhalt_ist_rot_auch_ohne_schreibrecht(self):
        for rechte in (0o444, 0o644):
            with self.subTest(rechte=oct(rechte)):
                (self.home / "CLAUDE.local.md").unlink(missing_ok=True)
                self.claude_local("Anweisung", rechte)
                self.assert_claude_local_rot()

    def test_s1320_k1c_leer_mit_schreibrecht_ist_rot(self):
        datei = self.claude_local()
        for rechte in (0o644, 0o464, 0o446):
            with self.subTest(rechte=oct(rechte)):
                datei.chmod(rechte)
                self.assert_claude_local_rot()

    def test_s1320_k1d_link_auf_leere_datei_ohne_schreibrecht_ist_rot(self):
        ziel = self.home / "laufzeit" / "leer"
        ziel.write_text("", encoding="utf-8")
        ziel.chmod(0o444)
        (self.home / "CLAUDE.local.md").symlink_to(ziel)
        self.assert_claude_local_rot()

    def test_s1320_k1e_verzeichnis_ist_rot(self):
        ordner = self.home / "CLAUDE.local.md"
        ordner.mkdir()
        ordner.chmod(0o555)
        self.assert_claude_local_rot()

    def test_s1320_platzhalter_deckt_nichts_anderes_Fremdes(self):
        self.claude_local()
        (self.home / "fremd.txt").write_text("x", encoding="utf-8")
        antwort, wurzel = self.pruefen()
        self.assertFalse(wurzel["ok"], wurzel)
        self.assertIn("unbekannt in der Wurzel: fremd.txt; Hinweis: CLAUDE.local.md", wurzel["info"])
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "pruefung_fehlgeschlagen"))

    def test_s1320_name_nicht_allgemein_freigegeben(self):
        self.assertNotIn("CLAUDE.local.md", cli.WURZEL_BEKANNT | cli.WURZEL_PLATZHALTER)
