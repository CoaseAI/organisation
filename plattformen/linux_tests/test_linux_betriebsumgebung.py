"""U3bb (Festlegung 4): erste Linux-Testdatei. Die Umgebungsprobe aus U1 (`betriebsumgebung.pruefen`) am echten System: echtes /proc, echte Programme, echte
Dateien; je Grund ein Befund.

Läuft nur im Linux-Rest-Lauf (Prüfung org-linux, plattformen/linux_rest/linux_rest_lauf.py) auf der Testinstanz aus `linux_pruefort`, Behandlung bleibt_auf_linux
(Eintrag 112). Auf dem Mac und im Container sammelt sie keine Prüfung. Die Testinstanz ist keine eingerichtete Firma (Lauf im Laufkonto, kein COASE_HOME):
Ob die Probe dort grün ist, prüft diese Datei nicht, sondern dass jeder gemeldete Grund benannt ist und einen Beleg trägt. Die Gründe ruft sie mit einzelnen
Feldern von `Rechner` an echten Pfaden hervor (kein ersetztes `subprocess`, keine falsche Betriebsart); tests/test_u1a_betriebsumgebung.py prüft dasselbe
auf dem Mac nur mit Attrappen."""
import os
import tempfile
import unittest
from pathlib import Path

from hilfe import PLATTFORMEN_ORDNER  # noqa: F401  (setzt sys.path auf plattformen/)

import betriebsumgebung
import kern

LINUX_GRUENDE = {"systemd_fehlt", "home_fehlt", "coase_home_fehlt", "firma_nicht_auf_ext4", "einhaengepunkt_in_firma", "bwrap_fehlt", "python_version_falsch",
                 "python_venv_fehlt", "docker_socket_erreichbar"}
WSL_GRUENDE = {"interop_an", "windows_laufwerk_eingehaengt", "wsl_conf_unvollstaendig"}


class Umgebungsprobe(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.wurzel = Path(ordner.name).resolve()
        self.art = kern.betriebsart()

    def form(self, ergebnis):
        """Die Form eines Ergebnisses unter Linux: geprüft, Gründe sortiert ohne Doppel, je Grund genau ein nicht leerer Befund, ok genau ohne Grund."""
        self.assertEqual((ergebnis["betriebsart"], ergebnis["geprueft"]), (self.art, True))
        gruende = ergebnis["gruende"]
        self.assertEqual(gruende, sorted(set(gruende)))
        self.assertEqual(sorted(ergebnis["befunde"]), gruende)
        erlaubt = LINUX_GRUENDE | (WSL_GRUENDE if self.art == "wsl" else set())
        for grund in gruende:
            with self.subTest(grund=grund):
                self.assertIn(grund, erlaubt)
                self.assertIsInstance(ergebnis["befunde"][grund], str)
                self.assertTrue(ergebnis["befunde"][grund].strip())
        self.assertIs(ergebnis["ok"], not gruende)

    def test_s4_echte_probe_befund_je_grund(self):
        """Am alten Stand rot: Die Datei gab es nicht, org-linux sammelte keinen Test (`keine_tests`)."""
        self.assertIn(self.art, ("linux", "wsl"))
        self.form(betriebsumgebung.pruefen(betriebsumgebung.rechner()))

    def test_s4_negativ_jeder_grund_mit_befund(self):
        """Am alten Stand rot: Die Datei gab es nicht. Je Feld von `Rechner` ein echter Pfad oder Wert, der den Grund hervorruft; der Befund nennt ihn."""
        socket = self.wurzel / "docker.sock"
        socket.write_text("", encoding="utf-8")
        ohne_laufzeit = self.wurzel / "firma"
        ohne_laufzeit.mkdir()
        fehlt = str(self.wurzel / "fehlt")
        faelle = [("systemd_fehlt", {"pid1_comm": fehlt}, "nicht lesbar"),
                  ("home_fehlt", {"umgebung": {**os.environ, "HOME": ""}}, "HOME leer"),
                  ("coase_home_fehlt", {"umgebung": {**os.environ, "COASE_HOME": ""}}, "COASE_HOME leer"),
                  ("coase_home_fehlt", {"umgebung": {**os.environ, "COASE_HOME": str(ohne_laufzeit)}}, "ohne Ordner laufzeit"),
                  ("bwrap_fehlt", {"which": lambda name, path=None: None}, "bwrap"),
                  ("python_version_falsch", {"which": lambda name, path=None: None}, "python3"),
                  ("python_venv_fehlt", {"which": lambda name, path=None: None}, "python3"),
                  ("docker_socket_erreichbar", {"docker_sockets": (str(socket),)}, str(socket))]
        if self.art == "wsl":
            faelle += [("interop_an", {"binfmt": fehlt}, "nicht lesbar"), ("wsl_conf_unvollstaendig", {"wsl_conf": fehlt}, "nicht lesbar"),
                       ("windows_laufwerk_eingehaengt", {"mountinfo": fehlt}, "nicht lesbar")]
        for grund, felder, beleg in faelle:
            with self.subTest(grund=grund, felder=sorted(felder)):
                ergebnis = betriebsumgebung.pruefen(betriebsumgebung.Rechner(**felder))
                self.form(ergebnis)
                self.assertIn(grund, ergebnis["gruende"])
                self.assertIn(beleg, ergebnis["befunde"][grund])
                self.assertIs(ergebnis["ok"], False)


if __name__ == "__main__":
    unittest.main()
