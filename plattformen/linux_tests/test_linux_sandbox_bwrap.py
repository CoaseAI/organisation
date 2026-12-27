"""U3bb (Festlegung 4; Folgehinweis U6bb, U11a-1): erste Linux-Testdatei. Ein echter Lauf von `prueflauf.sandbox_pruefen("bwrap", …)`: echtes bwrap, echtes
/proc, kein ersetztes `Popen` oder `subprocess.run`.

Läuft nur im Linux-Rest-Lauf (Prüfung org-linux, plattformen/linux_rest/linux_rest_lauf.py) auf der Testinstanz aus `linux_pruefort`, Behandlung bleibt_auf_linux
(Eintrag 112). Auf dem Mac und im Container sammelt sie keine Prüfung (Ordner außerhalb jedes Startordners, plattformen/linux_tests/conftest.py für pytest).
Kein Test hier überspringt: Unter einem anderen System ist schon der Sammler rot. Was die Attrappen in tests/test_u5a_bwrap_wsl.py, test_u6a_bwrap_nachlauf.py und
test_u6ba_bwrap_huelle.py nur nachstellen, zeigt diese Datei am echten System (Messungen U6a-M2, U6b-M1 in OFFEN.md)."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest  # setzt sys.path auf plattformen/

import kern
import prueflauf


class SandboxBwrap(FirmaTest):
    """Die Probe der Sandbox des Prüflaufs unter bwrap, so wie `_Sandbox` sie vor jedem Prüflauf ruft."""

    # U6i (k1): Der Ordner des Tests trägt kein Präfix der Probe. Bis U6h hieß er `probe-temp`; `reste()` sucht auch in `self.home` und fand so immer
    # ihn selbst (Befund Main, coase-probe, 13.12.: `['probe-temp'] != []`), obwohl die Probe aufgeräumt hatte.
    TEMP = "sandbox-temp"
    RESTE = ("probe-", "coase-probe-")  # Präfixe der Ordner, die `prueflauf.sandbox_pruefen` anlegt (mkdtemp) und wieder wegräumen muss

    def setUp(self):
        super().setUp()
        self.temp = self.home / self.TEMP
        self.temp.mkdir()

    def reste(self):
        return sorted(p.name for ort in (self.temp, self.home) for p in ort.iterdir() if p.name.startswith(self.RESTE))

    def test_s2_gegenprobe_liegen_gelassener_rest_bleibt_sichtbar(self):
        """U6i (k2). Am alten Stand rot: `reste()` fand den eigenen Ordner `probe-temp` und war darum nie leer, auch ohne einen Rest der Probe.
        Ohne Probe ist `reste()` leer; ein liegen gelassener Ordner mit Präfix der Probe, im Temp oder im Home, macht ihn nicht leer."""
        self.assertFalse(self.TEMP.startswith(self.RESTE), "der Ordner des Tests zählt nie als Rest")
        self.assertEqual(self.reste(), [], "ohne Probe kein Rest")
        (self.temp / "probe-x").mkdir()
        self.assertEqual(self.reste(), ["probe-x"], "ein Rest im Temp bleibt sichtbar")
        (self.home / "coase-probe-x").mkdir()
        self.assertEqual(self.reste(), ["coase-probe-x", "probe-x"], "ein Rest im Home bleibt sichtbar")
        shutil.rmtree(self.temp / "probe-x")
        shutil.rmtree(self.home / "coase-probe-x")
        self.assertEqual(self.reste(), [])

    def test_s4_echte_probe_bwrap_gruen(self):
        """Am alten Stand rot: Die Datei gab es nicht, org-linux sammelte keinen Test (`keine_tests`)."""
        self.assertIn(kern.betriebsart(), ("linux", "wsl"))
        self.assertIsNotNone(shutil.which("bwrap", path=prueflauf.PFAD), "bwrap im Pfad des Prüflaufs")
        self.assertIs(prueflauf.sandbox_pruefen("bwrap", self.temp), True)
        self.assertEqual(self.reste(), [], "die Probe räumt auf")

    def test_s4_negativ_echte_probe_in_einer_huelle_rot(self):
        """Am alten Stand rot: Die Datei gab es nicht. Zeigt PID 1 des Namensraums `bwrap` (U6ba), ist die echte Probe rot, ohne ein zweites bwrap."""
        proc = Path(tempfile.mkdtemp(dir=self.temp)).resolve() / "proc"
        (proc / "1").mkdir(parents=True)
        (proc / "1" / "comm").write_bytes(b"bwrap\n")
        with mock.patch.object(prueflauf, "PROC", proc):
            self.assertIs(prueflauf._in_bwrap_huelle(), True)
            self.assertIs(prueflauf.sandbox_pruefen("bwrap", self.temp), False)
        shutil.rmtree(proc.parent)
        self.assertEqual(self.reste(), [], "auch die rote Probe räumt auf")


class NachlaufBwrap(FirmaTest):
    """U6h (k1): `prueflauf._laufen` mit echtem bwrap und echtem /proc. Bis U6g startete das Trampolin beim Warten je 0,05 s ein `/bin/sleep` in seiner
    Gruppe; `_nachlauf_bwrap` beendete es still, das nächste stand schon, und der Lauf war fast immer `prozess_ueberlebt` (Befund WSL 12.12.: 9 von 10 rot).
    Jetzt wartet das Trampolin ohne Kindprozess auf der FIFO der Freigabe."""

    WIEDERHOLUNGEN = 20

    def test_s1_sofort_exit_0_zwanzigmal_gruen(self):
        """Am alten Stand rot: In fast jedem Lauf überlebte das `sleep 0.05` der Warteschleife (`fehler`/`prozess_ueberlebt`)."""
        self.assertIn(kern.betriebsart(), ("linux", "wsl"))
        self.assertIsNotNone(shutil.which("bwrap", path=prueflauf.PFAD), "bwrap im Pfad des Prüflaufs")
        wurzel = Path(tempfile.mkdtemp(prefix="coase-prueflauf-", **prueflauf._temp_ort())).resolve()  # wie der Prüflauf, nie unter /dev (U6c)
        self.addCleanup(shutil.rmtree, wurzel, ignore_errors=True)
        ergebnisse = []
        for nummer in range(self.WIEDERHOLUNGEN):
            platz = wurzel / f"p{nummer}"
            platz.mkdir()
            ergebnis, grund, text = prueflauf._laufen("bwrap", ["/bin/sh", "-c", "exit 0"], platz, platz, 30)
            ergebnisse.append((ergebnis, grund, text if ergebnis != "gruen" else ""))
        self.assertNotIn("prozess_ueberlebt", [grund for _, grund, _ in ergebnisse])
        self.assertEqual(ergebnisse, [("gruen", "", "")] * self.WIEDERHOLUNGEN)
        self.assertEqual(prueflauf._FREIGABEN, {}, "jeder Deskriptor der Freigabe ist am Ende seines Laufs zu")


if __name__ == "__main__":
    unittest.main()
