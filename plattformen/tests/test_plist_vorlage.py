"""S-422 (Z-38 A-k18; N-8 Teil Plist): Die Plist-Vorlage des Takt-Dienstes besteht den strengen Parser (LR31) und die Prüfung von `./firma einspielen` ohne
interner_fehler; eine Plist mit Fehler wird verweigert. `max_parallel` kommt aus kern.py: Die Konfigurationsvorlage nennt den Wert nicht, und der Linter meldet
eine Konfiguration mit Handwert. Der Linter läuft im Prozess auf einer Kopie, nie auf dem Repo."""
import importlib.util
import json
import plistlib
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import hilfe  # setzt den Suchpfad auf plattformen/

import einspielen
import kern

REPO = Path(__file__).resolve().parents[2]
VORLAGEN = REPO / "bootstrap" / "vorlagen"
TAKT_PLIST = VORLAGEN / "de.coaseai.firma.takt.plist"
KONFIG_VORLAGE = VORLAGEN / "konfiguration.json"


def ausgefuellt(text):
    """Die Vorlage so, wie sie installiert wird."""
    return text.replace("{{FIRMA}}", "/F").replace("{{CLAUDE_BIN_DIR}}", "/C").replace("{{HOME}}", "/H")


class Basis(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ordner = Path(temp.name)


class LinterAufKopie(Basis):
    def setUp(self):
        super().setUp()
        self.wurzel = self.ordner / "repo"
        shutil.copytree(REPO / "model", self.wurzel / "model")
        shutil.copytree(REPO / "playbooks", self.wurzel / "playbooks")
        shutil.copytree(VORLAGEN, self.wurzel / "bootstrap" / "vorlagen")
        (self.wurzel / "plattformen").mkdir()
        for datei in ("takt.py", "planung.py"):
            shutil.copy(REPO / "plattformen" / datei, self.wurzel / "plattformen" / datei)

    def linter(self, *argumente):
        return hilfe.linter(self.wurzel, *argumente)  # ein Absturz des Linters ist hier eine Ausnahme, der Test ist dann rot

    def befunde(self, *argumente):
        fertig = self.linter(*argumente)
        self.assertIn("Befunde: ", fertig.stdout, "der Linter läuft bis zum Ende")
        gefunden = [z for z in fertig.stdout.splitlines() if z.startswith("LR31:")]
        if gefunden:
            self.assertEqual(fertig.returncode, 1)
        return gefunden

    def plist_aendern(self, alt, neu):
        pfad = self.wurzel / "bootstrap" / "vorlagen" / TAKT_PLIST.name
        text = pfad.read_text(encoding="utf-8")
        self.assertIn(alt, text)
        pfad.write_text(text.replace(alt, neu, 1), encoding="utf-8")

    def konfiguration(self, text):
        pfad = self.ordner / "konfiguration.json"
        pfad.write_text(text, encoding="utf-8")
        return str(pfad)


class PlistImLinter(LinterAufKopie):
    def test_unveraendert_ohne_befund(self):
        self.assertEqual(self.befunde(), [])

    def test_plist_mit_fehler_ist_ein_befund(self):
        original = TAKT_PLIST.read_text(encoding="utf-8")
        faelle = {
            "zwei Bindestriche im Kommentar": ("mit der Option dauer", "mit der Option --dauer", "nicht lesbar"),
            "nicht geschlossen": ("</dict>\n</plist>", "</plist>", "nicht lesbar"),
            "doppelter Schlüssel": ("<key>RunAtLoad</key>", "<key>Label</key>\n\t<string>de.coaseai.firma.takt</string>\n\t<key>RunAtLoad</key>",
                                    "Schlüssel Label doppelt"),
            "unbekanntes Element": ("<string>takt</string>", "<string>takt</string>\n\t\t<wahr/>", "unbekanntes Element <wahr>"),
            "Text zwischen Elementen": ("<key>RunAtLoad</key>", "verirrt\n\t<key>RunAtLoad</key>", "Text zwischen den Elementen"),
            "vertippter Schlüssel": ("<key>KeepAlive</key>", "<key>KeepAlvie</key>", "unbekannter Schlüssel KeepAlvie"),
            "falscher Typ": ("<integer>60</integer>", "<string>60</string>", "ThrottleInterval fehlt oder ist nicht vom Typ int"),
            "falsches Label": ("<string>de.coaseai.firma.takt</string>", "<string>de.andere.firma</string>", "Label ist nicht"),
            "falscher Befehl": ("<string>--dauer</string>", "<string>dauer</string>", "ProgramArguments"),
            "unbekannter Platzhalter": ("<string>{{FIRMA}}</string>", "<string>{{ORDNER}}</string>", "unbekannter Platzhalter"),
            "Tilde": ("<string>{{HOME}}/Library", "<string>~/Library", "launchd ersetzt beides nicht"),
        }
        pfad = self.wurzel / "bootstrap" / "vorlagen" / TAKT_PLIST.name
        for name, (alt, neu, erwartet) in faelle.items():
            with self.subTest(name):
                pfad.write_text(original, encoding="utf-8")
                self.plist_aendern(alt, neu)
                gefunden = self.befunde()
                self.assertTrue(any(erwartet in z for z in gefunden), (erwartet, gefunden))

    def test_fehlende_vorlagen_sind_befunde(self):
        for datei in (TAKT_PLIST.name, KONFIG_VORLAGE.name):
            (self.wurzel / "bootstrap" / "vorlagen" / datei).unlink()
        gefunden = "\n".join(self.befunde())
        for datei in (TAKT_PLIST.name, KONFIG_VORLAGE.name):
            self.assertIn(f"{datei}: nicht lesbar", gefunden)


class HandwertImLinter(LinterAufKopie):
    def test_handwert_in_der_konfiguration_wird_gemeldet(self):
        """Negativtest A-k18: jeder Wert ist ein Handwert, auch der Standard 6 (S-1294), der frühere 3 und unbegrenzt (0)."""
        for wert in (6, 3, 0, 8, None):
            with self.subTest(wert=wert):
                gefunden = self.befunde("--konfiguration", self.konfiguration(json.dumps({"git_name": "x", "max_parallel": wert})))
                self.assertEqual(len(gefunden), 1, gefunden)
                self.assertIn("Handwert max_parallel", gefunden[0])

    def test_konfiguration_ohne_handwert_ohne_befund(self):
        self.assertEqual(self.befunde("--konfiguration", self.konfiguration(json.dumps({"lauf_deckel_usd": 8}))), [])

    def test_handwert_in_der_vorlage_wird_gemeldet(self):
        (self.wurzel / "bootstrap" / "vorlagen" / KONFIG_VORLAGE.name).write_text('{"max_parallel": 3}', encoding="utf-8")
        gefunden = self.befunde()
        self.assertEqual(len(gefunden), 1, gefunden)
        self.assertIn(f"{KONFIG_VORLAGE.name}: Handwert max_parallel", gefunden[0])

    def test_unlesbare_konfiguration_ist_ein_befund(self):
        for text, erwartet in (("{kaputt", "nicht lesbar"), ('["max_parallel"]', "kein JSON-Objekt")):
            with self.subTest(text=text):
                gefunden = self.befunde("--konfiguration", self.konfiguration(text))
                self.assertTrue(any(erwartet in z for z in gefunden), gefunden)
        gefunden = self.befunde("--konfiguration", str(self.ordner / "fehlt.json"))
        self.assertTrue(any("nicht lesbar" in z for z in gefunden), gefunden)

    def test_falscher_aufruf_prueft_nichts(self):
        for argumente in (("--konfiguration",), ("--konfig", "x.json")):
            with self.subTest(argumente=argumente):
                fertig = self.linter(*argumente)
                self.assertEqual(fertig.returncode, 2, fertig.stdout)
                self.assertNotIn("Befunde:", fertig.stdout)


class PlistBeimEinspielen(Basis):
    """`einspielen.plist_pruefen` an der ausgefüllten Vorlage: angenommen; mit Fehler `takt_plist_ungueltig`, nie ein anderer Fehler."""

    def pruefen(self, text):
        pfad = self.ordner / "takt.plist"
        pfad.write_text(text, encoding="utf-8")
        with mock.patch.object(einspielen, "_plist", return_value=pfad):
            einspielen.plist_pruefen()
        return pfad

    def test_vorlage_wird_angenommen(self):
        for text in (TAKT_PLIST.read_text(encoding="utf-8"), ausgefuellt(TAKT_PLIST.read_text(encoding="utf-8"))):
            inhalt = plistlib.loads(self.pruefen(text).read_bytes())
            self.assertEqual(inhalt["Label"], einspielen.TAKT_DIENST)

    def test_plist_mit_fehler_wird_verweigert(self):
        """Negativtest A-k18."""
        gut = ausgefuellt(TAKT_PLIST.read_text(encoding="utf-8"))
        for name, text in (("zwei Bindestriche im Kommentar", gut.replace("mit der Option dauer", "mit der Option --dauer")),
                           ("nicht geschlossen", gut.replace("</dict>\n</plist>", "</plist>")),
                           ("falsches Label", gut.replace("<string>de.coaseai.firma.takt</string>", "<string>de.andere.firma</string>")),
                           ("leer", "")):
            with self.subTest(name):
                self.assertNotEqual(text, gut)
                with self.assertRaises(kern.Verweigert) as fehler:
                    self.pruefen(text)
                self.assertEqual(fehler.exception.grund, "takt_plist_ungueltig")


# U9a (Umzug WSL): systemd-User-Units und wsl.conf als Vorlage mit Anleitung, Unit-Linter LR34. Alle Tests sind Attrappen und lesen nur Text.
LINUX = VORLAGEN / "linux"
TAKT_UNIT, WAECHTER_UNIT, WAECHTER_TIMER = "coaseai-takt.service", "coaseai-waechter.service", "coaseai-waechter.timer"
UNITS = (TAKT_UNIT, WAECHTER_UNIT, WAECHTER_TIMER)
LINUX_DATEIEN = (*UNITS, "wsl.conf", "README.md")


def unit_zeilen(text):
    """[(Abschnitt, Schlüssel, Wert)] einer Unit, ohne Kommentare und leere Zeilen; einfache Lesart nur für die Tests."""
    zeilen, abschnitt = [], None
    for zeile in (z.strip() for z in text.splitlines()):
        if not zeile or zeile.startswith(("#", ";")):
            continue
        if zeile.startswith("[") and zeile.endswith("]"):
            abschnitt = zeile[1:-1]
            continue
        schluessel, _, wert = zeile.partition("=")
        zeilen.append((abschnitt, schluessel, wert))
    return zeilen


class LinuxVorlagen(Basis):
    def lesen(self, name):
        return (LINUX / name).read_text(encoding="utf-8")

    def test_u9a_vorlagen_vorhanden_und_ohne_rechnerpfade(self):
        for name in LINUX_DATEIEN:
            with self.subTest(name):
                self.assertTrue((LINUX / name).is_file(), name)
                text = self.lesen(name)
                for fremd in ("/Users/", "/private/", "/home/"):
                    self.assertNotIn(fremd, text)
        for name in UNITS:
            with self.subTest(name):
                text = self.lesen(name)
                for fremd in ("/opt/homebrew", "/usr/local/bin"):
                    self.assertNotIn(fremd, text)
                self.assertIn("{{FIRMA}}", text)

    def test_u9a_takt_unit_wie_plist(self):
        plist = plistlib.loads(ausgefuellt(TAKT_PLIST.read_text(encoding="utf-8")).encode("utf-8"))
        zeilen = unit_zeilen(ausgefuellt(self.lesen(TAKT_UNIT)))
        werte = {(a, s): w for a, s, w in zeilen if s != "Environment"}
        umgebung = dict(w.split("=", 1) for a, s, w in zeilen if s == "Environment")
        self.assertEqual(werte[("Service", "ExecStart")], " ".join(plist["ProgramArguments"]))
        self.assertEqual(werte[("Service", "WorkingDirectory")], plist["WorkingDirectory"])
        self.assertEqual(umgebung["PATH"], plist["EnvironmentVariables"]["PATH"])
        self.assertEqual(umgebung["PYTHONUNBUFFERED"], plist["EnvironmentVariables"]["PYTHONUNBUFFERED"])
        self.assertEqual(werte[("Service", "RestartSec")], str(plist["ThrottleInterval"]))
        self.assertEqual(werte[("Service", "TimeoutStopSec")], str(plist["ExitTimeOut"]))

    def test_u9a_wsl_conf_regeln(self):
        import configparser
        conf = configparser.ConfigParser()
        conf.optionxform = str  # Schreibweise der Schlüssel erhalten
        conf.read_string(self.lesen("wsl.conf"))
        self.assertEqual(conf.sections(), ["boot", "interop", "automount", "gpu"])
        self.assertEqual(dict(conf["gpu"]), {"enabled": "false"})
        self.assertEqual(dict(conf["boot"]), {"systemd": "true"})
        self.assertEqual(dict(conf["interop"]), {"enabled": "false", "appendWindowsPath": "false"})
        self.assertEqual(dict(conf["automount"]), {"enabled": "false", "mountFsTab": "false"})
        for fremd in ("user", "network"):
            self.assertFalse(conf.has_section(fremd), fremd)

    def test_u9a_anleitung_nennt_die_schritte(self):
        text = self.lesen("README.md")
        for wort in ("/etc/wsl.conf", "wsl --shutdown", "mount -t drvfs", "umount", "COASE_HOME", "enable-linger", "ohne Leerzeichen",
                     "systemctl --user daemon-reload", "enable --now", "journalctl --user", "Taskplaner", "dienst_nicht_unterstuetzt"):
            with self.subTest(wort):
                self.assertIn(wort, text)

    def test_u9a_start_md_verweist(self):
        text = (REPO / "bootstrap" / "START.md").read_text(encoding="utf-8")
        self.assertIn("vorlagen/linux/", text)
        self.assertLess(len(text.splitlines()), 130)
        self.assertNotIn("/home/", text)

    def test_u9a_wrapper_setzt_coase_home(self):
        """Beleg für die Abweichung vom Gutachten: Der Wrapper setzt und exportiert COASE_HOME vor exec, eine Zeile in der Unit würde überschrieben."""
        zeilen = (VORLAGEN / "firma").read_text(encoding="utf-8").splitlines()
        setzen = zeilen.index('COASE_HOME="$FIRMA"')
        export = zeilen.index("export COASE_HOME")
        start = next(n for n, z in enumerate(zeilen) if z.startswith("exec "))
        self.assertLess(setzen, export)
        self.assertLess(export, start)


class UnitsImLinter(LinterAufKopie):
    def lr34(self, *argumente):
        fertig = self.linter(*argumente)
        self.assertIn("Befunde: ", fertig.stdout, "der Linter läuft bis zum Ende")
        gefunden = [z for z in fertig.stdout.splitlines() if z.startswith("LR34:")]
        if gefunden:
            self.assertEqual(fertig.returncode, 1)
        return gefunden

    def test_u9a_units_unveraendert_ohne_befund(self):
        self.assertTrue((self.wurzel / "bootstrap" / "vorlagen" / "linux" / TAKT_UNIT).is_file(), "die Kopie enthält die Units")
        self.assertEqual(self.lr34(), [])

    def test_u9a_fehlende_unit_ist_ein_befund(self):
        for name in UNITS:
            with self.subTest(name):
                pfad = self.wurzel / "bootstrap" / "vorlagen" / "linux" / name
                inhalt = pfad.read_bytes()
                pfad.unlink()
                self.addCleanup(pfad.write_bytes, inhalt)
                fertig = self.linter()
                self.assertEqual(fertig.returncode, 1)
                gefunden = [z for z in fertig.stdout.splitlines() if z.startswith("LR34:")]
                self.assertEqual(len(gefunden), 1, gefunden)
                self.assertIn(name, gefunden[0])
                self.assertIn("nicht lesbar", gefunden[0])
                pfad.write_bytes(inhalt)


class UnitRegeln(Basis):
    """`unit_befunde` des Linters direkt im Prozess auf einer Kopie von bootstrap/vorlagen/linux; je Fall genau eine Änderung an der Kopie."""

    def setUp(self):
        super().setUp()
        angabe = importlib.util.spec_from_file_location("lint_model_u9a", REPO / "operator" / "uebergabe" / "linter" / "lint_model.py")
        self.modul = importlib.util.module_from_spec(angabe)
        angabe.loader.exec_module(self.modul)
        self.kopie = self.ordner / "linux"
        shutil.copytree(LINUX, self.kopie)
        self.original = {name: (self.kopie / name).read_text(encoding="utf-8") for name in UNITS}

    def zuruecksetzen(self):
        for name, text in self.original.items():
            (self.kopie / name).write_text(text, encoding="utf-8")

    def aendern(self, datei, alt, neu):
        pfad = self.kopie / datei
        text = pfad.read_text(encoding="utf-8")
        self.assertIn(alt, text)
        pfad.write_text(text.replace(alt, neu, 1), encoding="utf-8")

    def befunde(self):
        return self.modul.unit_befunde(str(self.kopie))

    def faelle(self, faelle):
        """faelle: {Name: ([(Datei, alt, neu), …], Datei des Befunds, erwarteter Text)}."""
        self.assertEqual(self.befunde(), [], "die unveränderte Kopie ist ohne Befund")
        for name, (aenderungen, datei, erwartet) in faelle.items():
            with self.subTest(name):
                self.zuruecksetzen()
                for aenderung in aenderungen:
                    self.aendern(*aenderung)
                gefunden = self.befunde()
                self.assertTrue(any(z.startswith(datei) and erwartet in z for z in gefunden), (datei, erwartet, gefunden))
        self.zuruecksetzen()
        self.assertEqual(self.befunde(), [])

    def test_u9a_unit_ohne_tilde_und_variablen(self):
        alt = "WorkingDirectory={{FIRMA}}"
        self.faelle({
            "Tilde": ([(TAKT_UNIT, alt, "WorkingDirectory=~/x")], TAKT_UNIT, "~, $ oder %"),
            "Variable": ([(TAKT_UNIT, alt, "WorkingDirectory=$HOME/x")], TAKT_UNIT, "~, $ oder %"),
            "Kennzeichner": ([(TAKT_UNIT, alt, "WorkingDirectory=%h/x")], TAKT_UNIT, "~, $ oder %"),
            "unbekannter Platzhalter": ([(TAKT_UNIT, alt, "WorkingDirectory={{ORDNER}}")], TAKT_UNIT, "unbekannter Platzhalter"),
            "Wächter mit Tilde": ([(WAECHTER_UNIT, alt, "WorkingDirectory=~/x")], WAECHTER_UNIT, "~, $ oder %"),
        })

    def test_u9a_killmode_mixed(self):
        self.faelle({
            "fehlt": ([(TAKT_UNIT, "KillMode=mixed\n", "")], TAKT_UNIT, "Pflichtschlüssel KillMode"),
            "control-group": ([(TAKT_UNIT, "KillMode=mixed", "KillMode=control-group")], TAKT_UNIT, "KillMode ist nicht mixed"),
        })

    def test_u9a_startlimit_aus(self):
        self.faelle({
            "fehlt": ([(TAKT_UNIT, "StartLimitIntervalSec=0\n", "")], TAKT_UNIT, "Pflichtschlüssel StartLimitIntervalSec"),
            "Wert 10": ([(TAKT_UNIT, "StartLimitIntervalSec=0", "StartLimitIntervalSec=10")], TAKT_UNIT, "StartLimitIntervalSec ist nicht 0"),
            "in [Service]": ([(TAKT_UNIT, "StartLimitIntervalSec=0\n", ""), (TAKT_UNIT, "Type=simple", "Type=simple\nStartLimitIntervalSec=0")],
                             TAKT_UNIT, "gehört nach [Unit]"),
        })

    def test_u9a_execstart_ist_der_wrapper(self):
        alt = "ExecStart={{FIRMA}}/firma takt --dauer"
        text = "startet nicht den Wrapper mit dem Dauerlauf"
        self.faelle({
            "der Ordner": ([(TAKT_UNIT, alt, "ExecStart={{FIRMA}} takt --dauer")], TAKT_UNIT, text),
            "ohne Dauerlauf": ([(TAKT_UNIT, alt, "ExecStart={{FIRMA}}/firma takt")], TAKT_UNIT, text),
            "mit Zusatz": ([(TAKT_UNIT, alt, "ExecStart={{FIRMA}}/firma takt --dauer; true")], TAKT_UNIT, text),
        })

    def test_u9a_environment_regeln(self):
        unbuf = "Environment=PYTHONUNBUFFERED=1"
        self.faelle({
            "COASE_DIENST fehlt": ([(TAKT_UNIT, "Environment=COASE_DIENST=coaseai-takt\n", "")], TAKT_UNIT, "Environment COASE_DIENST fehlt"),
            "COASE_DIENST anders": ([(TAKT_UNIT, "COASE_DIENST=coaseai-takt", "COASE_DIENST=anders")], TAKT_UNIT, "COASE_DIENST ist nicht coaseai-takt"),
            "PATH ohne claude": ([(TAKT_UNIT, "Environment=PATH={{CLAUDE_BIN_DIR}}:/usr/bin:/bin:/usr/sbin:/sbin", "Environment=PATH=/usr/bin:/bin")],
                                 TAKT_UNIT, "PATH beginnt nicht mit {{CLAUDE_BIN_DIR}}:"),
            "PYTHONUNBUFFERED fehlt": ([(TAKT_UNIT, unbuf + "\n", "")], TAKT_UNIT, "Environment PYTHONUNBUFFERED fehlt"),
            "Wächter ohne PYTHONUNBUFFERED": ([(WAECHTER_UNIT, unbuf + "\n", "")], WAECHTER_UNIT, "Environment PYTHONUNBUFFERED fehlt"),
            "kleingeschrieben": ([(TAKT_UNIT, unbuf, unbuf + "\nEnvironment=path=/x")], TAKT_UNIT, "Environment nicht in der Form NAME=wert"),
            "Leerzeichen": ([(TAKT_UNIT, unbuf, unbuf + "\nEnvironment=A=1 B=2")], TAKT_UNIT, "Environment nicht in der Form NAME=wert"),
            "Anführungszeichen": ([(TAKT_UNIT, unbuf, unbuf + '\nEnvironment="A=b"')], TAKT_UNIT, "Environment nicht in der Form NAME=wert"),
            "doppelt": ([(TAKT_UNIT, unbuf, unbuf + "\n" + unbuf)], TAKT_UNIT, "Environment PYTHONUNBUFFERED doppelt"),
            "unbekannte Variable": ([(TAKT_UNIT, unbuf, unbuf + "\nEnvironment=FREMD=1")], TAKT_UNIT, "unbekannte Variable FREMD"),
        })

    def test_u9a_aufbau_fehler_sind_befunde(self):
        self.faelle({
            "Zeile ohne =": ([(TAKT_UNIT, "KillMode=mixed", "KillMode mixed")], TAKT_UNIT, "ohne ="),
            "vor dem ersten Abschnitt": ([(TAKT_UNIT, "[Unit]", "Verirrt=1\n[Unit]")], TAKT_UNIT, "außerhalb eines Abschnitts"),
            "Fortsetzung": ([(TAKT_UNIT, "Restart=on-failure", "Restart=on-failure \\")], TAKT_UNIT, "(Fortsetzung)"),
            "[Service] doppelt": ([(TAKT_UNIT, "[Install]", "[Service]\n\n[Install]")], TAKT_UNIT, "Abschnitt [Service] doppelt"),
            "RestartSec doppelt": ([(TAKT_UNIT, "RestartSec=60", "RestartSec=60\nRestartSec=60")], TAKT_UNIT, "Schlüssel RestartSec in [Service] doppelt"),
            "After": ([(TAKT_UNIT, "StartLimitIntervalSec=0", "StartLimitIntervalSec=0\nAfter=default.target")], TAKT_UNIT, "unbekannter Schlüssel After"),
            "Restart always": ([(TAKT_UNIT, "Restart=on-failure", "Restart=always")], TAKT_UNIT, "Restart ist nicht on-failure"),
            "[Timer] im Takt": ([(TAKT_UNIT, "[Install]", "[Timer]\nOnBootSec=300\n\n[Install]")], TAKT_UNIT, "unbekannter Abschnitt [Timer]"),
            "[Install] fehlt": ([(TAKT_UNIT, "[Install]\nWantedBy=default.target", "")], TAKT_UNIT, "Abschnitt [Install] fehlt"),
        })

    def test_u9a_waechter_getrennt(self):
        self.faelle({
            "mit Restart": ([(WAECHTER_UNIT, "Type=oneshot", "Type=oneshot\nRestart=on-failure")], WAECHTER_UNIT, "unbekannter Schlüssel Restart"),
            "mit [Install]": ([(WAECHTER_UNIT, "Environment=PYTHONUNBUFFERED=1", "Environment=PYTHONUNBUFFERED=1\n\n[Install]\nWantedBy=default.target")],
                              WAECHTER_UNIT, "unbekannter Abschnitt [Install]"),
            "Type simple": ([(WAECHTER_UNIT, "Type=oneshot", "Type=simple")], WAECHTER_UNIT, "Type ist nicht oneshot"),
            "startet den Takt": ([(WAECHTER_UNIT, "ExecStart={{FIRMA}}/firma waechter", "ExecStart={{FIRMA}}/firma takt --dauer")],
                                 WAECHTER_UNIT, "startet nicht den Wrapper mit dem Wächter"),
            "ohne WorkingDirectory": ([(WAECHTER_UNIT, "WorkingDirectory={{FIRMA}}\n", "")], WAECHTER_UNIT, "Pflichtschlüssel WorkingDirectory"),
            "Timer alle 60": ([(WAECHTER_TIMER, "OnUnitActiveSec=300", "OnUnitActiveSec=60")], WAECHTER_TIMER, "OnUnitActiveSec ist nicht 300"),
            "Timer ohne OnBootSec": ([(WAECHTER_TIMER, "OnBootSec=300\n", "")], WAECHTER_TIMER, "Pflichtschlüssel OnBootSec"),
            "Timer mit Persistent": ([(WAECHTER_TIMER, "OnUnitActiveSec=300", "OnUnitActiveSec=300\nPersistent=false")],
                                     WAECHTER_TIMER, "unbekannter Schlüssel Persistent"),
            "Timer ohne WantedBy": ([(WAECHTER_TIMER, "WantedBy=timers.target\n", "")], WAECHTER_TIMER, "Pflichtschlüssel WantedBy"),
        })

    def test_u9a_coase_home_nicht_in_der_unit(self):
        unbuf = "Environment=PYTHONUNBUFFERED=1"
        self.faelle({
            "Takt": ([(TAKT_UNIT, unbuf, unbuf + "\nEnvironment=COASE_HOME={{FIRMA}}")], TAKT_UNIT, "COASE_HOME setzt der Wrapper"),
            "Wächter": ([(WAECHTER_UNIT, unbuf, unbuf + "\nEnvironment=COASE_HOME={{FIRMA}}")], WAECHTER_UNIT, "COASE_HOME setzt der Wrapper"),
        })


class Konfigurationsvorlage(Basis):
    def spawn(self):
        angabe = importlib.util.spec_from_file_location("spawn_s422", REPO / "bootstrap" / "spawn.py")
        modul = importlib.util.module_from_spec(angabe)
        angabe.loader.exec_module(modul)
        return modul

    def gesetzt(self, ziel):
        self.spawn()._konfiguration_setzen(ziel, "Name", "name@example.invalid")
        return json.loads((ziel / "laufzeit" / "konfiguration.json").read_text(encoding="utf-8"))

    def test_vorlage_ohne_max_parallel_und_standard_aus_kern(self):
        self.assertNotIn("max_parallel", json.loads(KONFIG_VORLAGE.read_text(encoding="utf-8")))
        self.assertEqual(kern.KONFIG_STANDARD["max_parallel"], 6)  # S-1294, Entscheidung 136

    def test_neue_firma_beginnt_mit_der_vorlage_ohne_max_parallel(self):
        ziel = self.ordner / "firma"
        (ziel / "geruest" / "bootstrap" / "vorlagen").mkdir(parents=True)
        (ziel / "geruest" / "bootstrap" / "vorlagen" / KONFIG_VORLAGE.name).write_text('{"git_name": "", "probe": 1}', encoding="utf-8")
        self.assertEqual(self.gesetzt(ziel), {"git_name": "Name", "git_email": "name@example.invalid", "probe": 1})
        shutil.copy(KONFIG_VORLAGE, ziel / "geruest" / "bootstrap" / "vorlagen" / KONFIG_VORLAGE.name)
        (ziel / "laufzeit" / "konfiguration.json").unlink()
        self.assertEqual(self.gesetzt(ziel), {"git_name": "Name", "git_email": "name@example.invalid", "messlauf_slots": 12})  # S-1056 (OPL-215)

    def test_vorhandene_konfiguration_bleibt_und_stand_ohne_vorlage_geht(self):
        ziel = self.ordner / "firma"
        self.assertEqual(self.gesetzt(ziel), {"git_name": "Name", "git_email": "name@example.invalid"})
        (ziel / "laufzeit" / "konfiguration.json").write_text('{"max_turns": 7}', encoding="utf-8")
        (ziel / "geruest" / "bootstrap" / "vorlagen").mkdir(parents=True)
        (ziel / "geruest" / "bootstrap" / "vorlagen" / KONFIG_VORLAGE.name).write_text('{"probe": 1}', encoding="utf-8")
        self.assertEqual(self.gesetzt(ziel), {"max_turns": 7, "git_name": "Name", "git_email": "name@example.invalid"})


class UmzugVomMac(Basis):
    """U17 (Umzug WSL): Abschnitt 7 der Linux-Anleitung, Satz in START.md und Eintrag 106. Nur Text; die Namen der Dienste kommen aus Code und Vorlagen."""

    UEBERSCHRIFT = "## 7. Umzug vom Mac auf Main (U17)"

    def readme(self):
        return (LINUX / "README.md").read_text(encoding="utf-8")

    def abschnitt(self):
        teile = self.readme().split("\n## 7. ", 1)
        self.assertEqual(len(teile), 2, "Abschnitt 7 fehlt")
        return teile[1]

    def nacheinander(self, text, teile, ab=0):
        """Jedes Teil kommt vor, in dieser Reihenfolge; liefert die Fundstelle des letzten Teils."""
        stelle = ab
        for teil in teile:
            self.assertIn(teil, text[stelle:], (teil, "fehlt oder steht vor dem vorigen Teil"))
            stelle = text.index(teil, stelle)
        return stelle

    def waechter(self):
        pfad = VORLAGEN / "de.coaseai.firma.waechter.plist"
        return plistlib.loads(ausgefuellt(pfad.read_text(encoding="utf-8")).encode("utf-8"))["Label"]

    def mac_teile(self):
        takt, waechter = einspielen.TAKT_DIENST, self.waechter()
        return [f"launchctl bootout gui/$(id -u)/{takt}", f"launchctl bootout gui/$(id -u)/{waechter}",
                f"~/Library/LaunchAgents/{takt}.plist", f"~/Library/LaunchAgents/{waechter}.plist",
                "./firma stop", "takt_plist", "./firma sichern",
                f"launchctl print gui/$(id -u)/{takt}", f"launchctl print gui/$(id -u)/{waechter}", "cli.py takt --dauer"]

    def test_u17_abschnitt_sieben_am_ende(self):
        zeilen = self.readme().splitlines()
        ueberschriften = [z for z in zeilen if z.startswith("## ")]
        for nummer in range(1, 8):
            with self.subTest(nummer=nummer):
                self.assertEqual(sum(1 for z in ueberschriften if z.startswith(f"## {nummer}. ")), 1)
        self.assertEqual([int(z[3:].split(".", 1)[0]) for z in ueberschriften], list(range(1, 8)))
        self.assertEqual(ueberschriften[-1], self.UEBERSCHRIFT)
        letzte = zeilen.index(self.UEBERSCHRIFT)
        self.assertFalse(any(z.startswith("## ") for z in zeilen[letzte + 1:]))
        text = self.abschnitt()
        for fremd in ("/Users/", "/private/", "/home/", "/mnt/c"):
            with self.subTest(fremd):
                self.assertNotIn(fremd, text)

    def test_u17_voraussetzungen_vor_dem_ersten_befehl(self):
        text = self.abschnitt()
        self.assertIn("launchctl", text)
        erster = text.index("launchctl")
        for wort in ("eigenen Entscheidungseintrag", "Transitionsphase", "U16", "U14b", "org-linux-voll", "U7bb", "U15b", "OFFEN.md"):
            with self.subTest(wort):
                self.assertIn(wort, text)
                self.assertLess(text.index(wort), erster)

    def test_u17_schritte_auf_dem_mac_in_reihenfolge(self):
        self.assertEqual(self.waechter(), "de.coaseai.firma.waechter")
        self.nacheinander(self.abschnitt(), self.mac_teile())

    def test_u17_schritte_auf_main_nach_dem_mac(self):
        text = self.abschnitt()
        ende_mac = self.nacheinander(text, self.mac_teile()[:-1])
        self.nacheinander(text, ["Übergabeordner", "ActiveState=inactive", "--aus-sicherung", "./firma umgebung pruefen", "./firma pruefen",
                                 "./firma pruefumgebung bauen", f"systemctl --user enable --now {einspielen.TAKT_UNIT}", "ActiveState=active",
                                 ":systemd", "./firma waechter"], ab=ende_mac)

    def test_u17_kein_rueckweg(self):
        text = self.abschnitt()
        for wort in ("Es gibt keinen Weg zurück", "auf dem Mac startet nichts neu"):
            with self.subTest(wort):
                self.assertIn(wort, text)
        for fremd in ("launchctl bootstrap", "./firma start", "Rückspiel"):
            with self.subTest(fremd):
                self.assertNotIn(fremd, text)

    def test_u17_abschnitt_nennt_eintrag_106(self):
        """Den Eintrag selbst prüft der private Teil dieser Datei."""
        self.assertIn("Eintrag 106", self.abschnitt())

    def test_u17_start_md_verweist(self):
        text = (REPO / "bootstrap" / "START.md").read_text(encoding="utf-8")
        self.assertIn("vorlagen/linux/README.md", text)
        self.assertIn("Abschnitt 7 (U17)", text)
        self.assertLess(len(text.splitlines()), 130)
        for fremd in ("/Users/", "/private/", "/home/"):
            with self.subTest(fremd):
                self.assertNotIn(fremd, text)


if __name__ == "__main__":
    unittest.main()
