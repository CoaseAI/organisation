"""S-466 (H-k10-Regel, H-k10-Wert): der Hash der Fähigkeiten-Tabelle und sein Vergleich mit der Referenz in der Zielfreigabe."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import hilfe  # zuerst: legt plattformen/ in sys.path, auch wenn die Datei allein läuft
import ausfuehrbarkeit
import k10
import kern

FIXTURE = Path(__file__).resolve().parent / "daten_k10" / "zieltext-tabelle.md"  # z35neu-ziel.md:711-723
# S-1486, D-5988: zwei feste Sollwerte. Im Quellrepo der freigegebene Wert; am gebauten Stand heißt die Sperre in Zeile `terminal_mensch` nach dem
# Gründer, dort gilt der Wert des veröffentlichten Texts. Erkannt an der Zuordnungstabelle (steuert den Bau, geht nie hinaus), nie aus der geprüften Datei gerechnet.
QUELLREPO = (Path(__file__).resolve().parents[2] / "oeffentlich" / "zuordnung.tsv").is_file()
FREIGEGEBEN = ("54e1b5f7992035b2e06c854eefa069cfd0fb21d1c3941f528c1f5f85fb7a4638" if QUELLREPO
               else "54e1b5f7992035b2e06c854eefa069cfd0fb21d1c3941f528c1f5f85fb7a4638")


class HK10Wert(unittest.TestCase):
    def setUp(self):
        self.text = FIXTURE.read_text(encoding="utf-8")

    def test_reproduktion_fixture(self):
        self.assertEqual(len(self.text.splitlines()), 13)
        self.assertEqual(k10.block_hash(self.text), FREIGEGEBEN)

    def test_reproduktion_modell(self):
        self.assertEqual(k10.block_hash(k10.block_aus_modell()), FREIGEGEBEN)

    def test_vergleich_gleich(self):
        gegenstand = {"k10_hash": k10.block_hash(k10.block_aus_modell())}
        for form in (gegenstand, json.dumps(gegenstand)):
            self.assertEqual(k10.vergleich(form)["gleich"], True)
        self.assertEqual(k10.pruefen(gegenstand), gegenstand["k10_hash"])

    def test_vergleich_referenz_fehlt(self):
        for gegenstand in ({}, {"k10_hash": ""}, {"k10_hash": None}, {"k10_hash": 1}, None, "kein json", "[]"):
            with self.subTest(gegenstand=gegenstand):
                ergebnis = k10.vergleich(gegenstand)
                self.assertEqual((ergebnis["gleich"], ergebnis["grund"]), (False, "Referenz fehlt (Gründer setzt)"))
                with self.assertRaises(kern.Verweigert) as fall:
                    k10.pruefen(gegenstand)
                self.assertEqual(fall.exception.grund, "k10_referenz_fehlt")

    def test_geaenderte_zeile_bei_altem_hash_verweigert(self):
        alt = {"k10_hash": k10.block_hash(k10.block_aus_modell())}
        inhalt = ausfuehrbarkeit.DATEI.read_text(encoding="utf-8")
        self.assertEqual(inhalt.count("argv[0] = `rm`"), 1)
        with tempfile.TemporaryDirectory() as ordner:  # die geänderte Zeile steht in der Datei des Modells, nicht nur in einem Text
            datei = Path(ordner) / "k10-faehigkeiten.yaml"
            datei.write_text(inhalt.replace("argv[0] = `rm`", "argv[0] = `unlink`"), encoding="utf-8")
            with mock.patch.object(ausfuehrbarkeit, "DATEI", datei), self.assertRaises(kern.Verweigert) as fall:
                k10.pruefen(alt)
        self.assertEqual(fall.exception.grund, "k10_hash_abweichend")
        self.assertEqual(k10.pruefen(alt), alt["k10_hash"])


class HK10Regel(unittest.TestCase):
    def setUp(self):
        self.text = FIXTURE.read_text(encoding="utf-8")
        self.wert = k10.block_hash(self.text)

    def gleich(self, text):
        self.assertEqual(k10.block_hash(text), self.wert)

    def test_crlf(self):
        self.gleich(self.text.replace("\n", "\r\n"))

    def test_leerzeichen_am_zeilenende(self):
        self.gleich(self.text.replace("\n", "  \n"))

    def test_nur_leerzeichen_fallen_am_zeilenende_weg(self):
        for zeichen in (chr(9), chr(0xA0), chr(13)):
            with self.subTest(zeichen=ord(zeichen)):
                zeilen = self.text.split("\n")
                zeilen[3] += zeichen + " "
                self.assertNotEqual(k10.block_hash("\n".join(zeilen)), self.wert)

    def test_leerzeilen_vor_und_nach(self):
        self.gleich("\n\n" + self.text + "\n\n")

    def test_text_ausserhalb(self):
        self.gleich("Einleitung\n| andere | Tabelle |\n|---|---|\n\n" + self.text + "\nDazu der Wert `keine`.\n| noch | eine |\n")

    def test_zeile_innerhalb_aendert_den_wert(self):
        self.assertNotEqual(k10.block_hash(self.text.rstrip("\n") + "\n| `neu` | a | b | – |\n"), self.wert)

    def test_ohne_block_verweigert(self):
        for text in ("", "| Fähigkeit | x |\nohne Trennzeile", "| anders |\n|---|\n"):
            with self.assertRaises(kern.Verweigert) as fall:
                k10.block_hash(text)
            self.assertEqual(fall.exception.grund, "k10_block_fehlt")


class Begriff(unittest.TestCase):
    def test_begriff_in_code_und_modell_gleich(self):
        wurzel = Path(__file__).resolve().parents[2]
        for datei in ("plattformen/k10.py", "model/k10-faehigkeiten.yaml"):
            self.assertIn("Vorbereitungsschritt zur Planung", (wurzel / datei).read_text(encoding="utf-8"), datei)
