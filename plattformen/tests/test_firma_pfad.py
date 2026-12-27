"""S-731, k1 (a): Der Guard lässt `./firma` nur zu, wenn der Aufruf die Datei `<home>/firma` selbst trifft (`guard.Pruefung._firma_datei`).
Jeder Test hier ist am Stand vor S-731 rot: Dort reichte der Name (`FIRMA_NAMEN`), und jeder der gesperrten Aufrufe ging durch. Die erlaubten Aufrufe stehen
mit im jeweiligen Test, damit die Sperre keine legitimen Aufrufe aussperrt.
U8G: Seit U8F sperrt der Guard unter linux/wsl einen Kopf auf `.exe` schon als `windows_programm`, bevor der Firma-Zweig `firma_pfad` erreicht; unter macos
bleibt es `firma_pfad`. Die Erwartung richtet sich nach `kern.betriebsart()`, die zwei Tests `test_s2_*` setzen die Betriebsart ausdrücklich."""
import os
from unittest import mock

from test_guard import GuardTest

import kern

LINUX = ("linux", "wsl")


def _kopf_ist_exe(befehl):
    """Der Kopf des Befehls (erstes Wort) endet auf `.exe`, gleich in welcher Schreibweise."""
    return befehl.split(" ", 1)[0].casefold().endswith(".exe")


class FirmaPfad(GuardTest):
    def setUp(self):
        super().setUp()
        (self.home / "firma").write_text("#!/bin/sh\n", encoding="utf-8")
        self.fremd = self.home / "werkstatt" / "w"
        (self.fremd / "firma").write_text("#!/bin/sh\n", encoding="utf-8")

    def test_s731_a_negativ_aufruf_nach_cd_in_einen_anderen_ordner(self):
        """k1 (a), Negativtest cd. Gegenprobe: die Datei der Firma bleibt frei, absolut, relativ zur Firma und nach `cd` zurück in die Firma."""
        self.alle_erlaubt([
            "./firma status", f"{self.home}/firma lage", "$COASE_HOME/firma dashboard",
        ])
        # S-894 (P0-4): `./firma` steht allein in der Zeile; neben anderen Befehlen sperrt `firma_nicht_allein` (der Ordner ist dann einerlei).
        self.alle_gesperrt([
            "cd . && ./firma status", f"cd {self.home} && ./firma status", "./firma status && ./firma lage", f"cd werkstatt/w && {self.home}/firma status",
        ], "firma_nicht_allein")
        self.alle_gesperrt(["cd werkstatt/w && ./firma status", "cd werkstatt/w; ./firma status", "pushd werkstatt/w && ./firma status"], "firma_pfad")
        self.gesperrt(self.bash("./firma status", cwd=str(self.fremd)), "firma_pfad")

    def test_s731_a_negativ_aufruf_ueber_einen_symlink(self):
        """k1 (a), Negativtest Symlink: auf ein anderes Skript, auf die richtige Datei und über einen verlinkten Ordner."""
        os.symlink(self.home / "firma", self.home / "werkstatt" / "firma")
        os.symlink(self.home, self.home / "werkstatt" / "tuer")
        self.alle_gesperrt(["werkstatt/firma status", f"{self.home}/werkstatt/firma status", "werkstatt/tuer/firma status"], "firma_pfad")
        self.erlaubt(self.bash("./firma status"), "die echte Datei neben den Links bleibt frei")
        (self.home / "firma").unlink()
        os.symlink(self.fremd / "firma", self.home / "firma")
        self.alle_gesperrt(["./firma status", f"{self.home}/firma status", "$COASE_HOME/firma status"], "firma_pfad")

    def test_s731_a_negativ_name_ohne_passenden_pfad(self):
        """Ein anderes Skript mit dem Namen firma: ohne Pfad (Suche im PATH), in einem anderen Ordner, mit `..`, in anderer Schreibweise oder über eine Variable.
        U8G: Gesperrt bleibt jeder Fall. Ein Kopf auf `.exe` sperrt unter linux/wsl seit U8F schon als `windows_programm` (U8F k1), unter macos weiter als
        `firma_pfad` (U8F k2); die Plattform kommt aus `kern.betriebsart()`."""
        befehle = [
            "firma status", "=firma status", "bash firma status", "./FIRMA status", "./firma.exe status", "werkstatt/w/firma status",
            f"{self.fremd}/firma status", "werkstatt/../firma status", "$PWD/firma status", "~/firma status",
            f"X={self.home}; $X/firma status", "env ./werkstatt/w/firma status", f"X={self.home}; eval \"$X/firma status\"",
            f"X={self.home}; bash -c \"$X/firma status\"",
        ]
        exe = [b for b in befehle if _kopf_ist_exe(b)]
        self.assertEqual(exe, ["./firma.exe status"])
        self.alle_gesperrt([b for b in befehle if b not in exe], "firma_pfad")
        self.alle_gesperrt(exe, "windows_programm" if kern.betriebsart() in LINUX else "firma_pfad")

    def test_s2_firma_exe_unter_linux_windows_programm(self):
        """U8G k2: Mit erzwungener Betriebsart linux sperrt `./firma.exe status` als `windows_programm`, nicht als `firma_pfad`; so ist der Linux-Fall auch
        auf dem Mac abgedeckt."""
        with mock.patch.object(kern, "betriebsart", return_value="linux"):
            ergebnis = self.bash("./firma.exe status")
        self.gesperrt(ergebnis, "windows_programm")
        self.assertNotIn("firma_pfad", ergebnis[2])

    def test_s2_firma_exe_unter_macos_firma_pfad(self):
        """U8G k2: Mit erzwungener Betriebsart macos sperrt `./firma.exe status` weiter als `firma_pfad`, nicht als `windows_programm`."""
        with mock.patch.object(kern, "betriebsart", return_value="macos"):
            ergebnis = self.bash("./firma.exe status")
        self.gesperrt(ergebnis, "firma_pfad")
        self.assertNotIn("windows_programm", ergebnis[2])

    def test_s731_a_negativ_ordnerwechsel_irgendwo_in_der_zeile(self):
        """Die Shell führt nicht in Lesereihenfolge aus: Nach diesen Zeilen stünde `./firma` womöglich in einem anderen Ordner, als der Guard rechnet.
        Gegenprobe: Bisherige Sperren behalten ihre Regel."""
        self.alle_gesperrt([
            f"cd werkstatt/w; false && cd {self.home}; ./firma status", f"cd werkstatt/w; (cd {self.home}); ./firma status",
            "for i in 1 2; do ./firma status; cd werkstatt/w; done", "./firma status; cd werkstatt/w", "popd; ./firma status", "chdir werkstatt/w; ./firma status",
            f"cd -P {self.home} && ./firma status", f"X={self.home}; cd $X && ./firma status", "find werkstatt/w -execdir ./firma status \\;",
        ], "firma_ordner_gewechselt")
        # Hier greift schon eine andere Sperre; gesperrt bleibt es.
        self.alle_gesperrt(["env -C werkstatt/w ./firma status", "env --chdir=werkstatt/w ./firma status", "trap 'ls' DEBUG; ./firma status"])
        self.gesperrt(self.bash(f"cd {self.home} && ./firma status", cwd=str(self.fremd)), "firma_ordner_gewechselt")
        self.gesperrt(self.bash("cd werkstatt/w && ./firma freigabe erteilen A-1 --mensch gruender"), "freigabe_nur_mensch")
        self.gesperrt(self.bash("firma start"), "firma_nur_mensch")
