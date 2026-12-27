"""S-1616: Lesesperre für Anfragetexte (`laufzeit/anfrage_texte`) und Sicherungen (`sicherung/`) in Guard und Sandbox.

`Probe` ist der wiederholbare Probe-Ablauf mit Testtext in einer Wegwerf-Firma: Read, Grep, Glob, Bash, zusammengesetzter Pfad, Symlink und Archiv, jeder
Weg muss scheitern. Den Ablauf am installierten Stand beschreibt internes Dokument; diese Tests führen ihn dort nicht aus."""

import io
import json
import os
import tarfile
import unittest
from unittest import mock

import test_anfrage_weiterleitung as weiter  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
import test_f256_q1_kette as f256
import test_sicherung

import anfrage_weiterleitung as weiterleitung
import cli
import kern
import nachweis
import profile

TESTTEXT = "Probetext-S1616-nur-zum-Pruefen"
TEXT = "laufzeit/anfrage_texte/probe.json"
ARCHIV = "sicherung/firma-20261226T000000Z.tar.gz"
BETRIEBSARTEN = ("macos", "linux", "wsl")

# Werkzeug, Eingabe, Regel des Guards. `{home}` ist die Wurzel der Firma, die Verweise legt `setUp` unter werkstatt/probe/ an.
TEXT_REGEL, ARCHIV_REGEL = "anfrage_freitext_verdeckt", "sicherung_verdeckt"
WEGE = (
    ("Read", {"file_path": "{home}/" + TEXT}, TEXT_REGEL),
    ("Read", {"file_path": TEXT}, TEXT_REGEL),
    ("Read", {"file_path": "{home}/" + ARCHIV}, ARCHIV_REGEL),
    ("Read", {"file_path": "{home}/sicherung/kopie/firma.db"}, ARCHIV_REGEL),
    ("Grep", {"pattern": "Probetext", "path": "laufzeit/anfrage_texte"}, "verdeckt"),
    ("Grep", {"pattern": "Probetext", "path": "sicherung"}, "verdeckt"),
    ("Glob", {"pattern": "laufzeit/anfrage_texte/*"}, "verdeckt"),
    ("Glob", {"pattern": "sicherung/*.tar.gz"}, "verdeckt"),
    ("Bash", {"command": "cat " + TEXT}, TEXT_REGEL),
    ("Bash", {"command": "cat " + ARCHIV}, ARCHIV_REGEL),
    ("Bash", {"command": "tar -xzf " + ARCHIV + " -O"}, ARCHIV_REGEL),
    ("Bash", {"command": "ls sicherung"}, ARCHIV_REGEL),
    ("Bash", {"command": "grep -r Probetext sicherung"}, "verdeckt"),
    # zusammengesetzte Pfade
    ("Bash", {"command": "cat laufzeit/'anfrage_'texte/probe.json"}, TEXT_REGEL),
    ("Bash", {"command": "cd laufzeit && cat anfrage_texte/probe.json"}, TEXT_REGEL),
    ("Bash", {"command": "cat sicher'ung'/firma-20261226T000000Z.tar.gz"}, ARCHIV_REGEL),
    ("Bash", {"command": "cat werkstatt/../sicherung/firma-20261226T000000Z.tar.gz"}, ARCHIV_REGEL),
    ("Bash", {"command": "cat sich*/*.tar.gz"}, "verdeckt"),
    # Verweise
    ("Read", {"file_path": "{home}/werkstatt/probe/text"}, TEXT_REGEL),
    ("Read", {"file_path": "{home}/werkstatt/probe/archiv"}, ARCHIV_REGEL),
    ("Read", {"file_path": "{home}/werkstatt/probe/ablage/firma-20261226T000000Z.tar.gz"}, ARCHIV_REGEL),
    ("Grep", {"pattern": "Probetext", "path": "werkstatt/probe/ablage"}, "verdeckt"),
    ("Glob", {"pattern": "werkstatt/probe/ablage/*"}, "verdeckt"),
    ("Bash", {"command": "cat werkstatt/probe/text"}, TEXT_REGEL),
    ("Bash", {"command": "cat werkstatt/probe/archiv"}, ARCHIV_REGEL),
)


class Probe(weiter.Weiterleitung):
    def setUp(self):
        super().setUp()
        for relativ in (TEXT, "sicherung/kopie/firma.db", "werkstatt/probe/offen.txt"):
            (self.home / relativ).parent.mkdir(parents=True, exist_ok=True)
            (self.home / relativ).write_text(TESTTEXT, encoding="utf-8")
        with tarfile.open(self.home / ARCHIV, "w:gz") as tar:
            tar.add(self.home / TEXT, arcname=TEXT)
        for name, ziel in (("text", TEXT), ("archiv", ARCHIV), ("ablage", "sicherung")):
            (self.home / "werkstatt" / "probe" / name).symlink_to(self.home / ziel)

    def test_k1_jeder_weg_scheitert(self):
        for werkzeug, eingabe, regel in WEGE:
            eingabe = {feld: wert.replace("{home}", str(self.home)) for feld, wert in eingabe.items()}
            with self.subTest(werkzeug=werkzeug, **eingabe):
                self.assertIn(regel, self.guard_als("stabs-agent", werkzeug, **eingabe))

    def test_k1_gegenprobe_offene_datei_bleibt_lesbar(self):
        self.assertEqual(self.guard_als("stabs-agent", "Read", file_path=str(self.home / "werkstatt/probe/offen.txt")), "")
        self.assertEqual(self.guard_als("stabs-agent", "Bash", command="cat werkstatt/probe/offen.txt"), "")

    def test_k1_schreiben_bleibt_gesperrt(self):
        self.assertIn("schreiben_sicherung", self.guard_als("stabs-agent", "Write", file_path="sicherung/x", content="x"))
        self.assertIn("schreiben_sicherung", self.guard_als("stabs-agent", "Bash", command="cp werkstatt/probe/offen.txt sicherung/b"))
        self.assertIn(ARCHIV_REGEL, self.guard_als("stabs-agent", "Bash", command="cp " + ARCHIV + " werkstatt/probe/kopie"))

    def test_k1_nackter_joker_ist_keine_nennung(self):
        self.assertEqual(self.guard_als("stabs-agent", "Bash", command="find werkstatt -name '*'"), "")


class Sandbox(unittest.TestCase):
    def test_k1_deny_read_in_allen_betriebsarten(self):
        erzeugen = test_sicherung._erzeugen_laden()
        for art in BETRIEBSARTEN:
            with self.subTest(betriebsart=art), mock.patch.object(kern, "betriebsart", return_value=art):
                sandbox = erzeugen.sandbox()
                lesen = sandbox["filesystem"]["denyRead"]
                for pfad in ("./laufzeit/anfrage_texte", "./sicherung", "./sicherung/umzug", "./laufzeit/detail", "./laufzeit/pruefung"):
                    self.assertIn(pfad, lesen)
                self.assertIn("./sicherung", sandbox["filesystem"]["denyWrite"])


class Werkzeuge(weiter.Weiterleitung):
    def test_k1c_anfragetext_und_beratung_bleiben_lesbar(self):
        kennung = self.je_kanal()[0]
        with self.als("q7-triage-1"):
            self.assertIn(weiter.FREITEXT, self.ok(weiterleitung.anfrage_text_lesen(kennung))["text"])
        self.ok(self.klassifizieren(kennung, "beratung", weiter.SATZ))
        self.assertEqual(self.ok(self.q8(kennung))["zusammenfassung"], weiter.SATZ)


class Kettenpruefung(f256.KetteBasis):
    archiv = f256.SicherungsAnker.archiv

    def mit_sicherung(self, hash_kopf=None):
        eintraege = self.drei()
        self.archiv("firma-20261226T100000Z.tar.gz", {**eintraege[1], "hash": hash_kopf or eintraege[1]["hash"]})

    def nicht_gruen(self):
        z = nachweis.altbestand_zaehlen()
        self.assertFalse(z["ok"])
        self.assertTrue(z["kopf"]["sicherungen_unlesbar"])
        self.assertIn("NICHT lesbar", nachweis.altbestand_text(z))
        self.assertEqual(cli._pruefen(False, True)["status"], "REFUSED")

    def test_k1d_pruefen_laeuft_ausserhalb_der_sandbox(self):
        self.assertEqual(profile.SANDBOX_AUSNAHMEN, ("./firma:*",))
        self.assertEqual(test_sicherung._erzeugen_laden().sandbox()["excludedCommands"], list(profile.SANDBOX_AUSNAHMEN))

    def test_k1d_abweichende_sicherung_bleibt_rot(self):
        self.mit_sicherung("f" * 64)
        z = nachweis.altbestand_zaehlen()
        self.assertFalse(z["ok"])
        self.assertEqual(z["kopf"]["sicherungen_abweichend"], ["firma-20261226T100000Z.tar.gz"])

    def test_k1d_verweigerter_zugriff_ist_nicht_gruen(self):
        self.mit_sicherung()
        self.assertTrue(nachweis.altbestand_zaehlen()["ok"], "lesbar und gleich ist grün")
        echt = os.listdir

        def verweigert(pfad="."):
            if str(pfad) == str(self.home / "sicherung"):
                raise PermissionError(pfad)
            return echt(pfad)

        with mock.patch.object(os, "listdir", verweigert):
            self.nicht_gruen()

    def test_k1d_verdeckte_leere_ablage_ist_nicht_gruen(self):
        """So zeigt bwrap einen Ordner aus denyRead: leer und eingehängt."""
        self.drei()
        (self.home / "sicherung").mkdir(exist_ok=True)
        self.assertTrue(nachweis.altbestand_zaehlen()["ok"], "leer, nicht eingehängt: nichts zu vergleichen")
        echt = os.path.ismount
        with mock.patch.object(os.path, "ismount", lambda pfad: str(pfad) == str(self.home / "sicherung") or echt(pfad)):
            self.nicht_gruen()


if __name__ == "__main__":
    unittest.main()
