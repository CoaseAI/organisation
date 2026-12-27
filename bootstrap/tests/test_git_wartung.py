"""Patch 0.16.7, W2: Die Testhilfe schaltet die Git-Autowartung für jeden Kindprozess der Bootstrap-Tests ab, ohne Umgebungsvariablen von außen."""
import os
import subprocess
import unittest

from bootstrap_hilfe import GIT_LOKAL_OHNE_WARTUNG, GIT_OHNE_WARTUNG, Werkbank, git_wartung_abschalten


def _wert(schluessel, env):
    return subprocess.run(["git", "config", "--get", schluessel], capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL).stdout.strip()


class GitWartung(unittest.TestCase):
    def test_kindprozesse_sehen_die_abgeschaltete_wartung(self):
        for schluessel, wert in GIT_OHNE_WARTUNG:
            self.assertEqual(_wert(schluessel, dict(os.environ)), wert, schluessel)
        bank = Werkbank()
        self.addCleanup(bank.aufraeumen)
        for schluessel, wert in GIT_OHNE_WARTUNG:
            self.assertEqual(_wert(schluessel, bank.umgebung), wert, schluessel)

    def test_anhaengen_ohne_ueberschreiben_und_nur_einmal(self):
        umgebung = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "maintenance.auto", "GIT_CONFIG_VALUE_0": "true"}
        git_wartung_abschalten(umgebung)
        git_wartung_abschalten(umgebung)
        self.assertEqual(umgebung["GIT_CONFIG_COUNT"], "3")
        self.assertEqual((umgebung["GIT_CONFIG_KEY_0"], umgebung["GIT_CONFIG_VALUE_0"]), ("maintenance.auto", "true"))
        self.assertEqual([(umgebung[f"GIT_CONFIG_KEY_{n}"], umgebung[f"GIT_CONFIG_VALUE_{n}"]) for n in (1, 2)], list(GIT_OHNE_WARTUNG))
        self.assertEqual(_wert("maintenance.auto", {**os.environ, **umgebung}), "false", "das letzte Paar gewinnt")

    def test_s3_repos_der_werkbank_lokal_ohne_wartung(self):
        """U6e (Festlegung 3, k3): Gerüst und Produkt der Werkbank tragen die Werte auch lokal, dazu core.fsmonitor=false; gelesen ohne die Paare der
        Umgebung, also auch für einen Kindprozess mit eigener Umgebung. Am alten Stand rot: GIT_LOKAL_OHNE_WARTUNG fehlte."""
        self.assertEqual(GIT_LOKAL_OHNE_WARTUNG, (*GIT_OHNE_WARTUNG, ("core.fsmonitor", "false")))
        bank = Werkbank()
        self.addCleanup(bank.aufraeumen)
        ohne_paare = {"PATH": os.environ["PATH"], "HOME": str(bank.wurzel / "home"), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
        for repo in (bank.geruest, bank.produkt):
            for schluessel, wert in GIT_LOKAL_OHNE_WARTUNG:
                with self.subTest(repo=repo.name, schluessel=schluessel):
                    fertig = subprocess.run(["git", "-C", str(repo), "config", "--local", "--get", schluessel], capture_output=True, text=True,
                                            env=ohne_paare, stdin=subprocess.DEVNULL)
                    self.assertEqual(fertig.stdout.strip(), wert)
