"""U9b (Umzug WSL, Gutachten v2 Abschnitt 4, Story U9, Rest nach U9a): Herkunft `systemd` in `cli._start_vermerken`.

Alle Fälle laufen im Prozess mit Attrappen: `kern.mensch_am_terminal`, `kern.kontext_oder_none`, `kern.kontext_wechseln` und `kern.betriebsart` sind ersetzt,
die drei Umgebungsvariablen `XPC_SERVICE_NAME`, `COASE_DIENST` und `INVOCATION_ID` setzt oder entfernt jeder Fall ausdrücklich. Keine Firma, kein systemd.
Was nur echtes systemd zeigt, misst der Architekt auf Linux/WSL (plattformen/OFFEN.md, Abschnitt U9b)."""
import argparse
import contextlib
import io
import os
import signal
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import hilfe  # noqa: F401  setzt sys.path auf plattformen/

import cli
import dauerauftrag
import kern
import launcher
import takt

PLATTFORMEN = Path(__file__).resolve().parent.parent
UNIT = PLATTFORMEN.parent / "bootstrap" / "vorlagen" / "linux" / "coaseai-takt.service"
INVOCATION = "0123456789abcdef0123456789abcdef"  # fester Wert aus 32 Hexzeichen
VARIABLEN = ("XPC_SERVICE_NAME", "COASE_DIENST", "INVOCATION_ID")
KONTEXT = {"agent": "cli", "herkunft": "cli", "run": None, "instanz": None}


@contextlib.contextmanager
def umgebung(**werte):
    """Setzt genau die übergebenen der drei Variablen und entfernt die übrigen; danach gilt die Umgebung von vorher."""
    with mock.patch.dict(os.environ, {}, clear=False):
        for name in VARIABLEN:
            os.environ.pop(name, None)
        os.environ.update(werte)
        yield


class Attrappe(unittest.TestCase):
    def vermerken(self, betriebsart=None, terminal=False, kontext=None, **variablen):
        """Ruft `cli._start_vermerken()` mit Attrappen; Rückgabe (kontext_wechseln, betriebsart)."""
        art = mock.Mock(**({"side_effect": betriebsart} if isinstance(betriebsart, BaseException) else {"return_value": betriebsart}))
        with umgebung(**variablen), \
                mock.patch.object(kern, "mensch_am_terminal", return_value=terminal), \
                mock.patch.object(kern, "kontext_oder_none", return_value=dict(kontext or KONTEXT)), \
                mock.patch.object(kern, "kontext_wechseln") as wechseln, \
                mock.patch.object(kern, "betriebsart", art):
            cli._start_vermerken()
        return wechseln, art

    def herkunft(self, wechseln):
        wechseln.assert_called_once()
        return wechseln.call_args.args[0]["herkunft"]


class Herkunft(Attrappe):
    def test_u9b_systemd_unter_linux_und_wsl(self):
        for art in ("linux", "wsl"):
            with self.subTest(betriebsart=art):
                wechseln, betriebsart = self.vermerken(art, COASE_DIENST="coaseai-takt", INVOCATION_ID=INVOCATION)
                self.assertEqual(wechseln.call_args.args[0], {**KONTEXT, "herkunft": "systemd"})  # übrige Schlüssel unverändert
                wechseln.assert_called_once()
                betriebsart.assert_called_once_with()

    def test_u9b_ohne_invocation_id_ohne_terminal(self):
        for fall in ({}, {"INVOCATION_ID": ""}):
            with self.subTest(invocation=fall):
                wechseln, betriebsart = self.vermerken("linux", COASE_DIENST=cli.SYSTEMD_DIENST, **fall)
                self.assertEqual(self.herkunft(wechseln), "ohne_terminal")
                betriebsart.assert_not_called()

    def test_u9b_falscher_dienst_ohne_terminal(self):
        for wert in (None, "", "anders", "coaseai-takt.service", " coaseai-takt"):
            with self.subTest(coase_dienst=wert):
                self.assertNotEqual(wert, cli.SYSTEMD_DIENST)  # nur genau der Wert der Unit zählt, ohne strip
                variablen = {"INVOCATION_ID": INVOCATION} if wert is None else {"INVOCATION_ID": INVOCATION, "COASE_DIENST": wert}
                wechseln, betriebsart = self.vermerken("linux", **variablen)
                self.assertEqual(self.herkunft(wechseln), "ohne_terminal")
                betriebsart.assert_not_called()

    def test_u9b_mac_unveraendert(self):
        self.assertEqual(cli.TAKT_DIENST, "de.coaseai.firma.takt")
        with self.subTest("a: launchd vor systemd"):
            wechseln, betriebsart = self.vermerken("linux", XPC_SERVICE_NAME=cli.TAKT_DIENST, COASE_DIENST=cli.SYSTEMD_DIENST, INVOCATION_ID=INVOCATION)
            self.assertEqual(self.herkunft(wechseln), "launchd")
            betriebsart.assert_not_called()
        with self.subTest("b: macos mit beiden Variablen"):
            wechseln, betriebsart = self.vermerken("macos", COASE_DIENST=cli.SYSTEMD_DIENST, INVOCATION_ID=INVOCATION)
            self.assertEqual(self.herkunft(wechseln), "ohne_terminal")
            betriebsart.assert_called_once_with()
        with self.subTest("c: keine der drei Variablen"):
            wechseln, betriebsart = self.vermerken("macos")
            self.assertEqual(self.herkunft(wechseln), "ohne_terminal")
            betriebsart.assert_not_called()

    def test_u9b_betriebsart_unbekannt_ohne_terminal(self):
        wechseln, betriebsart = self.vermerken(kern.Verweigert("betriebsart_unbekannt", plattform="win32"), COASE_DIENST=cli.SYSTEMD_DIENST, INVOCATION_ID=INVOCATION)
        self.assertEqual(self.herkunft(wechseln), "ohne_terminal")
        betriebsart.assert_called_once_with()
        with self.assertRaises(RuntimeError):
            self.vermerken(RuntimeError("anders"), COASE_DIENST=cli.SYSTEMD_DIENST, INVOCATION_ID=INVOCATION)

    def test_u9b_terminal_und_agent_unveraendert(self):
        variablen = {"COASE_DIENST": cli.SYSTEMD_DIENST, "INVOCATION_ID": INVOCATION}
        with self.subTest("am Terminal"):
            wechseln, betriebsart = self.vermerken("linux", terminal=True, **variablen)
            wechseln.assert_not_called()
            betriebsart.assert_not_called()
        with self.subTest("Agent im Kontext"):
            wechseln, betriebsart = self.vermerken("linux", kontext={**KONTEXT, "agent": "a1-po", "herkunft": "a1-po"}, **variablen)
            wechseln.assert_not_called()
            betriebsart.assert_not_called()


class Sigterm(unittest.TestCase):
    def test_u9b_sigterm_unter_systemd_exit_0(self):
        """Wie test_cli.TaktSitzung.test_sigterm_loest_taktsperre (Teil `--dauer`): systemd stoppt mit SIGTERM, `_sigterm` wirft KeyboardInterrupt, Exit 0."""
        vorher = signal.getsignal(signal.SIGTERM)
        ausgabe = io.StringIO()
        with umgebung(COASE_DIENST=cli.SYSTEMD_DIENST, INVOCATION_ID=INVOCATION), \
                mock.patch.object(kern, "mensch_am_terminal", return_value=False), \
                mock.patch.object(kern, "kontext_oder_none", return_value=dict(KONTEXT)), \
                mock.patch.object(kern, "kontext_wechseln") as wechseln, \
                mock.patch.object(kern, "betriebsart", return_value="linux"), \
                mock.patch.object(takt, "dauer", side_effect=KeyboardInterrupt) as dauer, \
                contextlib.redirect_stdout(ausgabe):
            code = cli.takt_starten(argparse.Namespace(dauer=True, pause=60.0, max_parallel=None))
        self.assertEqual(code, 0, "Exit 0, damit Restart=on-failure nicht neu startet")
        self.assertIn("takt: beendet", ausgabe.getvalue())
        dauer.assert_called_once_with(60.0, None)
        self.assertEqual(wechseln.call_args.args[0]["herkunft"], "systemd")
        self.assertIs(signal.getsignal(signal.SIGTERM), vorher)


class Grenzen(unittest.TestCase):
    def test_u9b_dienstname_wie_vorlage(self):
        self.assertEqual(cli.SYSTEMD_DIENST, "coaseai-takt")
        zeilen = [z for z in UNIT.read_text(encoding="utf-8").splitlines() if z.startswith("Environment=COASE_DIENST=")]
        self.assertEqual(zeilen, ["Environment=COASE_DIENST=coaseai-takt"])
        self.assertEqual(zeilen[0].split("=", 2)[2], cli.SYSTEMD_DIENST)

    def test_u9b_kein_agent_sieht_die_variablen(self):
        with tempfile.TemporaryDirectory() as t, umgebung(COASE_DIENST=cli.SYSTEMD_DIENST, INVOCATION_ID=INVOCATION, XPC_SERVICE_NAME=cli.TAKT_DIENST), \
                mock.patch.dict(os.environ, {"COASE_HOME": t}):
            werte = launcher.saubere_umgebung("a1-autor-1", "L-1", "i-1", 1)
        self.assertEqual(werte["COASE_HOME"], t)
        for name in VARIABLEN:
            self.assertNotIn(name, werte)
        self.assertNotIn("COASE_DIENST", dauerauftrag.FIRMA_VARIABLEN)


if __name__ == "__main__":
    unittest.main()
