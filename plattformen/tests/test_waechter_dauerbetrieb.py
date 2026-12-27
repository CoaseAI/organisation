"""S-838 (Nachfolge S-827; U7c Umzug WSL): Die Dauerbetrieb-Prüfung liegt allein in `./firma waechter`. Halter im Windows-Taskplaner
(`operator/werkzeuge/wsl/coaseai-halter.xml`, `halter.ps1`), die Prüfung von Halter und Takt in `plattformen/dauerbetrieb.py`, aufgerufen von
`cli.waechter_pruefungen` als Liste mit Namen (`herzschlag`, `dauerbetrieb`) und gestartet von genau einer Unit (`coaseai-waechter`).

Alle Fälle laufen im Prozess mit Attrappen: `kern.betriebsart` ist ersetzt (wie U8, U10a), `/proc` ist ein Ordner im Temp, `systemctl` eine Funktion, die
Aufrufe aufzeichnet. XML und Skript werden nur gelesen und mit festen Erwartungen geprüft. Was nur echtes Windows, WSL und systemd zeigen, misst Gruender auf Main
(plattformen/OFFEN.md, Abschnitt U7c)."""
import ast
import importlib.util
import os
import re
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from unittest import mock

import hilfe  # noqa: F401  setzt sys.path auf plattformen/

import cli
import dauerbetrieb as DB
import einspielen
import kern
import launcher

REPO = Path(__file__).resolve().parents[2]
WSL = REPO / "operator" / "werkzeuge" / "wsl"
LINUX = REPO / "bootstrap" / "vorlagen" / "linux"
NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
NEUE_DATEIEN = ("README.md", "coaseai-halter.xml", "halter.ps1")
SYSTEMCTL_SHOW = ["/usr/bin/systemctl", "--user", "show", "-p", "ActiveState", "-p", "UnitFileState", "-p", "Result", "-p", "InactiveExitTimestampMonotonic",
                  "coaseai-takt.service"]
SYSTEMCTL_START = ["/usr/bin/systemctl", "--user", "start", "--no-block", "coaseai-takt.service"]
ZEILE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T\S+ [a-z_]+( [a-z_]+=[A-Za-z0-9_.,:-]+)*")
UNIT_NAME = re.compile(r"coaseai-[a-z]+\.(?:service|timer)")


def lesen(name):
    return (WSL / name).read_text(encoding="utf-8")


def aufgabe():
    """Die Aufgabe als XML-Baum. Die Deklaration nennt UTF-16 (so liest Register-ScheduledTask den Text), die Datei ist UTF-8: ohne Deklaration parsen."""
    text = lesen("coaseai-halter.xml")
    _, trenner, rest = text.partition("?>")
    return ElementTree.fromstring(rest if trenner else text)


def feld(wurzel, pfad):
    knoten = wurzel.findall(pfad, NS)
    assert len(knoten) == 1, (pfad, len(knoten))
    return (knoten[0].text or "").strip()


def unit_zeilen(text):
    """[(Abschnitt, Schlüssel, Wert)] ohne Kommentare und leere Zeilen (wie in test_plist_vorlage)."""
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


def skript_halter_zweig():
    """Der Teil von halter.ps1 nach den Schaltern: der Aufruf der Aufgabe."""
    text = lesen("halter.ps1")
    return text[text.index("# Halter: hoechstens einer je Distribution."):]


class System:
    """Attrappe für /proc und systemctl. `lauf` zeichnet jeden Aufruf auf; nach einem gelungenen Start ist der Takt aktiv. `ergebnis` ist Result,
    `gelaufen` InactiveExitTimestampMonotonic (0: seit dem Start des Dienst-Managers nie gelaufen); der Vorgabewert ist ein Takt, der nie lief."""

    def __init__(self, ordner, aktiv="active", datei="enabled", show_code=0, show_text=None, start_code=0, ergebnis="success", gelaufen="0"):
        self.proc = Path(tempfile.mkdtemp(dir=ordner))
        self.aktiv, self.datei, self.show_code, self.show_text, self.start_code = aktiv, datei, show_code, show_text, start_code
        self.ergebnis, self.gelaufen = ergebnis, gelaufen
        self.aufrufe = []

    def prozess(self, pid, *argv):
        ordner = self.proc / str(pid)
        ordner.mkdir()
        (ordner / "cmdline").write_bytes(("\0".join(argv) + "\0").encode("utf-8"))

    def weg(self, pid):
        shutil.rmtree(self.proc / str(pid))

    def lauf(self, argv):
        self.aufrufe.append(list(argv))
        if argv[:3] == ["/usr/bin/systemctl", "--user", "show"]:
            text = self.show_text if self.show_text is not None else (f"ActiveState={self.aktiv}\nUnitFileState={self.datei}\nResult={self.ergebnis}\n"
                                                                      f"InactiveExitTimestampMonotonic={self.gelaufen}\n")
            return self.show_code, text
        if argv[:3] == ["/usr/bin/systemctl", "--user", "start"]:
            if self.start_code == 0:
                self.aktiv, self.ergebnis, self.gelaufen = "active", "success", "4711000"
            return self.start_code, ""
        raise AssertionError(f"unerwarteter Aufruf {argv}")

    def starts(self):
        return [a for a in self.aufrufe if a[2] == "start"]

    def rechner(self, **umgebung):
        return DB.Rechner(proc=str(self.proc), lauf=self.lauf, umgebung=umgebung)


class Basis(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ordner = Path(temp.name)
        (self.ordner / "firma" / "laufzeit").mkdir(parents=True)
        umgebung = mock.patch.dict(os.environ, {"COASE_HOME": str(self.ordner / "firma")})
        umgebung.start()
        self.addCleanup(umgebung.stop)
        art = mock.patch.object(kern, "betriebsart", return_value="wsl")
        self.betriebsart = art.start()
        self.addCleanup(art.stop)
        self.system = System(self.ordner)

    def neu(self, **werte):
        """Frischer Stand: neue Attrappe, kein Protokoll, kein Stand, kein Merker."""
        for name in (DB.PROTOKOLL, DB.STAND, DB.EINSPIELEN_MERKER):
            (kern.laufzeit() / name).unlink(missing_ok=True)
        self.system = System(self.ordner, **werte)

    def durchgang(self, **umgebung):
        return DB.durchgang(self.system.rechner(**umgebung))

    def protokoll(self):
        pfad = kern.laufzeit() / DB.PROTOKOLL
        return pfad.read_text(encoding="utf-8").splitlines() if pfad.exists() else []

    def ereignisse(self):
        return [z.split(" ")[1] for z in self.protokoll()]


class EineUnitEinWeg(Basis):
    """S-838 k1: Die Prüfung liegt allein in `./firma waechter`; READMEs und Unit-Dateien stimmen überein."""

    def test_s838_eigener_weg_entfaellt(self):
        for name in ("dauerbetrieb.py", "coaseai-dauerbetrieb.service", "coaseai-dauerbetrieb.timer"):
            with self.subTest(name):
                self.assertFalse((WSL / name).exists(), "kein eigener Weg neben ./firma waechter")
        self.assertTrue((REPO / "plattformen" / "dauerbetrieb.py").is_file())
        self.assertEqual(sorted(p.name for p in (REPO / "operator" / "werkzeuge" / "wsl").glob("*dauerbetrieb*")), [])

    def test_s838_genau_eine_unit_ruft_den_waechter(self):
        dienst = [p for p in LINUX.glob("*.service") if "firma waechter" in p.read_text(encoding="utf-8")]
        self.assertEqual([p.name for p in dienst], ["coaseai-waechter.service"])
        for ordner in (LINUX, WSL):
            for pfad in ordner.glob("coaseai-*.service"):
                with self.subTest(pfad.name):
                    text = pfad.read_text(encoding="utf-8")
                    self.assertEqual("firma waechter" in text, pfad.name == "coaseai-waechter.service")
                    self.assertNotIn("dauerbetrieb.py", text)

    def test_s838_readmes_nennen_nur_units_im_produkt(self):
        vorhanden = {p.name for ordner in (LINUX, WSL) for p in ordner.glob("coaseai-*") if p.suffix in (".service", ".timer")}
        self.assertIn("coaseai-waechter.service", vorhanden)
        self.assertIn("coaseai-waechter.timer", vorhanden)
        for pfad in (WSL / "README.md", LINUX / "README.md"):
            namen = set(UNIT_NAME.findall(pfad.read_text(encoding="utf-8")))
            with self.subTest(pfad.parent.name):
                self.assertTrue(namen)
                self.assertEqual(sorted(namen - vorhanden), [], "jede genannte Unit liegt im Produkt")
                self.assertNotIn("dauerbetrieb.timer", " ".join(sorted(namen)))
        self.assertIn("coaseai-waechter.timer", lesen("README.md"))
        self.assertIn("coaseai-waechter.timer", (LINUX / "README.md").read_text(encoding="utf-8"))

    def test_s838_waechter_ruft_beide_pruefungen_als_liste_mit_namen(self):
        with mock.patch.object(cli.is_alive_waechter, "pruefen", return_value={"status": "DECIDED", "id": None, "daten": {"stand": "frisch"}}) as herz, \
                mock.patch.object(cli.dauerbetrieb, "pruefen", return_value={"name": "dauerbetrieb", "stand": "geprueft"}) as dauer:
            antwort = cli.waechter_pruefungen()
        herz.assert_called_once_with()
        dauer.assert_called_once_with()
        self.assertEqual(antwort["status"], "DECIDED")
        self.assertEqual([p["name"] for p in antwort["daten"]["pruefungen"]], ["herzschlag", "dauerbetrieb"])
        self.assertEqual(antwort["daten"]["pruefungen"][0]["stand"], "frisch")

    def test_s838_verweigert_der_herzschlag_laeuft_dauerbetrieb_trotzdem(self):
        with mock.patch.object(cli.is_alive_waechter, "pruefen", return_value={"status": "REFUSED", "grund": "x", "daten": {}}), \
                mock.patch.object(cli.dauerbetrieb, "pruefen", return_value={"name": "dauerbetrieb"}) as dauer:
            antwort = cli.waechter_pruefungen()
        self.assertEqual(antwort["status"], "REFUSED")
        dauer.assert_called_once_with()

    def test_s838_ausserhalb_wsl_uebersprungen_kein_fehler(self):
        self.betriebsart.return_value = "linux"
        ergebnis = DB.pruefen(self.system.rechner())
        self.assertEqual((ergebnis["name"], ergebnis["stand"], ergebnis["grund"]), ("dauerbetrieb", "uebersprungen", "betriebsart_nicht_wsl"))
        self.assertEqual(self.system.aufrufe, [])
        agent = DB.pruefen(self.system.rechner(COASE_AGENT="x"))
        self.assertEqual((agent["stand"], agent["grund"]), ("uebersprungen", "nur_dienst"))
        self.system.prozess(7, *DB.HALTER)
        self.betriebsart.return_value = "wsl"
        self.assertEqual(DB.pruefen(self.system.rechner())["stand"], "geprueft")

    def test_s838_einrichtungsdoku_beschreibt_die_eine_unit(self):
        text = lesen("README.md")
        for teil in ("coaseai-waechter.timer", "./firma waechter", "laufzeit/dauerbetrieb.log", "journalctl --user -u coaseai-waechter",
                     "systemctl --user stop coaseai-waechter.timer", "plattformen/dauerbetrieb.py"):
            with self.subTest(teil):
                self.assertIn(teil, text)
        unit = {(a, s): w for a, s, w in unit_zeilen((LINUX / "coaseai-waechter.service").read_text(encoding="utf-8"))}
        self.assertEqual(unit[("Service", "ExecStart")], "{{FIRMA}}/firma waechter")

    def test_s838_unit_so_eng_wie_die_entfallene(self):
        """FR-330 B1: Der Wächter startet den Takt; seine Unit hält NoNewPrivileges, nur Unix-Sockets und PATH ohne sbin fest, wie die entfallene eigene Unit."""
        zeilen = unit_zeilen((LINUX / "coaseai-waechter.service").read_text(encoding="utf-8"))
        self.assertIn(("Service", "NoNewPrivileges", "yes"), zeilen)
        self.assertIn(("Service", "RestrictAddressFamilies", "AF_UNIX"), zeilen)
        self.assertEqual([w for _, s, w in zeilen if s == "Environment" and w.startswith("PATH=")], ["PATH=/usr/bin:/bin"])
        self.assertEqual([s for _, s, _ in zeilen].count("RestrictAddressFamilies"), 1)

    def test_s838_linter_haelt_die_enge_fest(self):
        """FR-330 B1: LR34 meldet jede Lockerung der Wächter-Unit."""
        angabe = importlib.util.spec_from_file_location("lint_model_s838", REPO / "operator" / "uebergabe" / "linter" / "lint_model.py")
        modul = importlib.util.module_from_spec(angabe)
        angabe.loader.exec_module(modul)
        kopie = self.ordner / "linux"
        shutil.copytree(LINUX, kopie)
        pfad = kopie / "coaseai-waechter.service"
        original = pfad.read_text(encoding="utf-8")
        self.assertEqual(modul.unit_befunde(str(kopie)), [])
        for name, (alt, neu, erwartet) in {
                "ohne NoNewPrivileges": ("NoNewPrivileges=yes\n", "", "Pflichtschlüssel NoNewPrivileges"),
                "NoNewPrivileges no": ("NoNewPrivileges=yes", "NoNewPrivileges=no", "NoNewPrivileges ist nicht yes"),
                "ohne RestrictAddressFamilies": ("RestrictAddressFamilies=AF_UNIX\n", "", "Pflichtschlüssel RestrictAddressFamilies"),
                "mit Netz": ("RestrictAddressFamilies=AF_UNIX", "RestrictAddressFamilies=AF_UNIX AF_INET", "RestrictAddressFamilies ist nicht AF_UNIX"),
                "PATH mit sbin": ("PATH=/usr/bin:/bin", "PATH=/usr/bin:/bin:/usr/sbin:/sbin", "Environment PATH ist nicht /usr/bin:/bin")}.items():
            with self.subTest(name):
                self.assertIn(alt, original)
                pfad.write_text(original.replace(alt, neu, 1), encoding="utf-8")
                gefunden = modul.unit_befunde(str(kopie))
                self.assertTrue(any(z.startswith("coaseai-waechter.service") and erwartet in z for z in gefunden), gefunden)
        pfad.write_text(original, encoding="utf-8")
        self.assertEqual(modul.unit_befunde(str(kopie)), [])

    def test_s838_unerwarteter_fehler_ist_ein_eintrag(self):
        """FR-330 B2: Eine unerwartete Ausnahme der Dauerbetrieb-Prüfung beendet den Wächter nicht; der Herzschlag bleibt in der Liste."""
        for fehler in (OSError("weg"), ValueError("x"), RuntimeError("y")):
            with self.subTest(type(fehler).__name__), mock.patch.object(DB, "durchgang", side_effect=fehler):
                ergebnis = DB.pruefen(self.system.rechner())
                self.assertEqual((ergebnis["name"], ergebnis["stand"], ergebnis["grund"]), ("dauerbetrieb", "fehler", type(fehler).__name__))
        with mock.patch.object(cli.is_alive_waechter, "pruefen", return_value={"status": "DECIDED", "id": None, "daten": {"stand": "frisch"}}), \
                mock.patch.object(DB, "durchgang", side_effect=OSError("proc")):
            antwort = cli.waechter_pruefungen()
        self.assertEqual(antwort["status"], "DECIDED")
        pruefungen = antwort["daten"]["pruefungen"]
        self.assertEqual([(p["name"], p["stand"]) for p in pruefungen], [("herzschlag", "frisch"), ("dauerbetrieb", "fehler")])


class HalterAufgabe(unittest.TestCase):
    """Aufgabe für den Windows-Taskplaner."""

    def test_u7c_aufgabe_nur_fuer_den_benutzer_ohne_adminrechte(self):
        wurzel = aufgabe()
        self.assertEqual(wurzel.tag, "{%s}Task" % NS["t"])
        self.assertEqual(feld(wurzel, "t:Principals/t:Principal/t:UserId"), "{{BENUTZER}}")
        self.assertEqual(feld(wurzel, "t:Principals/t:Principal/t:LogonType"), "Password")
        self.assertEqual(feld(wurzel, "t:Principals/t:Principal/t:RunLevel"), "LeastPrivilege")
        text = lesen("coaseai-halter.xml")
        self.assertNotIn("S4U", text)
        self.assertNotIn("LogonTrigger", text)
        self.assertNotIn("InteractiveToken", text)
        self.assertEqual(len(wurzel.findall("t:Principals/t:Principal", NS)), 1)
        self.assertEqual(feld(wurzel, "t:RegistrationInfo/t:URI"), "\\coaseAI\\Halter")

    def test_u7c_aufgabe_ausloeser_bei_der_anmeldung_dann_je_minute(self):
        wurzel = aufgabe()
        ausloeser = list(wurzel.find("t:Triggers", NS))
        self.assertEqual([k.tag for k in ausloeser], ["{%s}BootTrigger" % NS["t"]], "genau ein Auslöser: beim Systemstart")
        self.assertEqual(feld(wurzel, "t:Triggers/t:BootTrigger/t:Enabled"), "true")
        self.assertEqual(feld(wurzel, "t:Triggers/t:BootTrigger/t:Repetition/t:Interval"), "PT1M")
        self.assertEqual(feld(wurzel, "t:Triggers/t:BootTrigger/t:Repetition/t:StopAtDurationEnd"), "false")
        self.assertEqual(wurzel.findall("t:Triggers/t:BootTrigger/t:Repetition/t:Duration", NS), [], "ohne Duration: unbegrenzt wiederholt")
        self.assertEqual(feld(wurzel, "t:Settings/t:Enabled"), "true")
        self.assertEqual(feld(wurzel, "t:Settings/t:DisallowStartIfOnBatteries"), "false")
        self.assertEqual(feld(wurzel, "t:Settings/t:StopIfGoingOnBatteries"), "false")

    def test_u7c_aufgabe_ohne_fenster(self):
        wurzel = aufgabe()
        self.assertEqual(feld(wurzel, "t:Settings/t:Hidden"), "true")
        aktionen = list(wurzel.find("t:Actions", NS))
        self.assertEqual([k.tag for k in aktionen], ["{%s}Exec" % NS["t"]])
        self.assertEqual(feld(wurzel, "t:Actions/t:Exec/t:Command"), "%SystemRoot%\\System32\\conhost.exe")
        argumente = feld(wurzel, "t:Actions/t:Exec/t:Arguments")
        self.assertTrue(argumente.startswith("--headless powershell.exe "), argumente)
        for teil in ("-NoProfile", "-NonInteractive", "-WindowStyle Hidden", '-File "{{SKRIPT}}"', "-Distro {{DISTRO}}"):
            with self.subTest(teil):
                self.assertIn(teil, argumente)
        for fremd in ("-Einrichten", "-Entfernen", "-NoExit", "Highest"):
            with self.subTest(fremd):
                self.assertNotIn(fremd, argumente)

    def test_u7c_aufgabe_idempotent(self):
        wurzel = aufgabe()
        self.assertEqual(feld(wurzel, "t:Settings/t:MultipleInstancesPolicy"), "IgnoreNew")
        self.assertEqual(feld(wurzel, "t:Settings/t:ExecutionTimeLimit"), "PT2M", "ein hängender Aufruf hält die Wiederholung nicht auf")

    def test_u7c_aufgabe_platzhalter_fuellt_das_skript(self):
        text = lesen("coaseai-halter.xml")
        platzhalter = set(re.findall(r"\{\{[A-Z_]+\}\}", text))
        self.assertEqual(platzhalter, {"{{BENUTZER}}", "{{SKRIPT}}", "{{DISTRO}}"})
        skript = lesen("halter.ps1")
        for name in sorted(platzhalter):
            with self.subTest(name):
                self.assertIn(f".Replace('{name}'", skript)
        self.assertIn("Register-ScheduledTask -TaskPath $AufgabePfad -TaskName $AufgabeName -Xml $xml -User $benutzer -Password $klartext -Force", skript, "Einrichten ersetzt eine vorhandene")

    def test_u7c_skript_fragt_kennwort_und_speichert_es_nicht(self):
        skript = lesen("halter.ps1")
        self.assertIn("Read-Host", skript)
        self.assertIn("-AsSecureString", skript)
        self.assertIn("-Password $klartext", skript)
        for fremd in ("ConvertFrom-SecureString", "Set-Content", "Out-File", "Add-Content", "cmdkey", "Export-Clixml"):
            with self.subTest(fremd):
                self.assertNotIn(fremd, skript)

    def test_u7c_aufgabe_und_skript_nur_ascii(self):
        """Windows PowerShell 5.1 liest ein Skript ohne BOM als ANSI: keine Umlaute."""
        for name in ("coaseai-halter.xml", "halter.ps1"):
            with self.subTest(name):
                (WSL / name).read_bytes().decode("ascii")


class HalterSkript(unittest.TestCase):
    """Das PowerShell-Skript des Halters."""

    def test_u7c_skript_startet_den_halter_ohne_fenster(self):
        zweig = skript_halter_zweig()
        self.assertEqual(lesen("halter.ps1").count("Start-Process"), 1)
        self.assertIn("Start-Process -FilePath $Wsl -ArgumentList $HalterArgumente -WindowStyle Hidden", zweig)
        self.assertIn("$Wsl = Join-Path $env:SystemRoot 'System32\\wsl.exe'", lesen("halter.ps1"))
        treffer = re.search(r"\$HalterArgumente = @\(([^)]*)\)", lesen("halter.ps1"))
        self.assertIsNotNone(treffer)
        argumente = [t.strip().strip("'") for t in treffer.group(1).split(",")]
        self.assertEqual(argumente, ["-d", "$Distro", "--exec", *DB.HALTER])
        self.assertEqual(DB.HALTER, ("/bin/sleep", "infinity"))

    def test_u7c_skript_idempotent(self):
        zweig = skript_halter_zweig()
        sperre = zweig.index("$mutex.WaitOne(0)")
        pruefung = zweig.index("if (@(Get-Halter).Count -eq 0) {")
        start = zweig.index("Start-Process")
        self.assertLess(sperre, pruefung)
        self.assertLess(pruefung, start)
        self.assertIn('"Local\\coaseai-halter-$Distro"', zweig, "ein Mutex je Distribution in der Sitzung des Benutzers")
        self.assertIn("if (-not $frei) {\n    exit 0", zweig, "ein zweiter gleichzeitiger Aufruf endet ohne Wirkung")
        self.assertIn("$mutex.ReleaseMutex()", zweig[start:])

    def test_u7c_skript_erkennt_genau_den_eigenen_halter(self):
        """Das Muster aus Get-Halter, in Python nachgebaut ([regex]::Escape lässt Buchstaben, Ziffern, `_`, `-` stehen; der Punkt wird maskiert)."""
        treffer = re.search(r"\$muster = '([^']*)' \+ \[regex\]::Escape\(\$Distro\) \+ '([^']*)'", lesen("halter.ps1"))
        self.assertIsNotNone(treffer)
        vorn, hinten = treffer.groups()
        muster = re.compile(vorn + re.escape("Ubuntu-24.04") + hinten)
        wsl = '"C:\\WINDOWS\\System32\\wsl.exe"'
        for zeile in (f"{wsl} -d Ubuntu-24.04 --exec /bin/sleep infinity", "wsl.exe -d \"Ubuntu-24.04\" --exec /bin/sleep infinity "):
            with self.subTest(zeile):
                self.assertTrue(muster.search(zeile))
        for zeile in (f"{wsl} -d Ubuntu-24.04x --exec /bin/sleep infinity", f"{wsl} -d Ubuntu-24.04 --exec /bin/sleep 10",
                      f"{wsl} -d Ubuntu-24.04 --exec /bin/sleep infinity; whoami", f"{wsl} -d Ubuntu-24.04", f"{wsl} -d Ubuntu-24-04 --exec /bin/sleep infinity",
                      f"{wsl} --exec /bin/sleep infinity"):
            with self.subTest(zeile):
                self.assertIsNone(muster.search(zeile))
        self.assertIn("Get-CimInstance -ClassName Win32_Process -Filter \"Name = 'wsl.exe'\"", lesen("halter.ps1"))

    def test_u7c_negativ_distro_wird_geprueft(self):
        treffer = re.search(r"if \(\$Distro -notmatch '([^']+)'\) \{\s*\[Console\]::Error\.WriteLine\('distro_ungueltig[^']*'\)\s*exit 2\s*\}", lesen("halter.ps1"))
        self.assertIsNotNone(treffer, "die Prüfung des Namens steht vor jeder Wirkung")
        muster = re.compile(treffer.group(1))
        self.assertLess(lesen("halter.ps1").index("distro_ungueltig"), lesen("halter.ps1").index("if ($Entfernen)"))
        for name in ("Ubuntu", "Ubuntu-24.04", "coase_main"):
            with self.subTest(name):
                self.assertTrue(muster.search(name))
        for name in ("", "Ubuntu 24", "a;b", 'a"b', "x" * 65, "$(x)", "a/b", "a\\b", "Ubuntu'"):
            with self.subTest(name):
                self.assertIsNone(muster.search(name))

    def test_u7c_negativ_einrichten_und_entfernen_zugleich(self):
        text = lesen("halter.ps1")
        self.assertRegex(text, r"if \(\$Einrichten -and \$Entfernen\) \{\s*\[Console\]::Error\.WriteLine\('schalter_widerspruch[^']*'\)\s*exit 2\s*\}")
        self.assertLess(text.index("schalter_widerspruch"), text.index("if ($Entfernen)"))

    def test_u7c_negativ_weigerungen_enden_mit_exit_2(self):
        """Mit `$ErrorActionPreference = 'Stop'` bricht Write-Error (wie throw) ab, `powershell.exe -File` endet dann mit Exit 1, und `exit 2` wird nie
        erreicht. Die Weigerungen dürfen darum weder Write-Error noch throw nutzen; ihr Text geht über [Console]::Error."""
        text = lesen("halter.ps1")
        self.assertIn("$ErrorActionPreference = 'Stop'", text)
        code = text.split("#>", 1)[1]
        self.assertNotRegex(code, r"(?i)\bWrite-Error\b")
        self.assertNotRegex(code, r"(?i)\bthrow\b")
        for grund in ("distro_ungueltig", "schalter_widerspruch"):
            with self.subTest(grund):
                block = code[max(0, code.index(grund) - 200):code.index(grund) + 200]
                self.assertRegex(block, r"\[Console\]::Error\.WriteLine\('" + grund + r"[^']*'\)\s*exit 2\s*\}")
        self.assertEqual(code.count("exit 2"), 2, "nur die zwei Weigerungen enden mit Exit 2")
        doku = (REPO / "plattformen" / "SCHNITTSTELLEN.md").read_text(encoding="utf-8").split("\n## U7c: ", 1)[1].split("\n## ", 1)[0]
        self.assertIn("Gründe des Skripts (Exit 2, Text auf stderr über `[Console]::Error`): `distro_ungueltig`, `schalter_widerspruch`", doku)

    def test_u7c_rueckweg_aufgabe_loeschen(self):
        text = lesen("halter.ps1")
        anfang = text.index("if ($Entfernen) {")
        ende = text.index("if ($Einrichten) {")
        block = text[anfang:ende]
        self.assertLess(ende, text.index("Start-Process"), "Entfernen kommt nie bis zum Start eines Halters")
        self.assertIn("Unregister-ScheduledTask -TaskPath $AufgabePfad -TaskName $AufgabeName -Confirm:$false", block)
        self.assertIn("foreach ($prozess in Get-Halter)", block)
        self.assertIn("-MethodName Terminate", block)
        self.assertIn("exit 0", block)
        self.assertIn("$AufgabePfad = '\\coaseAI\\'", text)
        self.assertIn("$AufgabeName = 'Halter'", text)
        self.assertEqual(feld(aufgabe(), "t:RegistrationInfo/t:URI"), "\\coaseAI\\Halter")
        anleitung = lesen("README.md")
        self.assertIn("-Entfernen", anleitung)
        self.assertIn('schtasks /Delete /TN "\\coaseAI\\Halter" /F', anleitung)


class Waechter(Basis):
    """Die Dauerbetrieb-Prüfung."""

    def test_u7c_alles_lebt_nichts_wird_gestartet(self):
        self.system.prozess(4711, *DB.HALTER)
        erst = self.durchgang()
        self.assertEqual(erst, {"halter": "laeuft", "halter_pids": [4711], "takt": "laeuft", "zeilen": ["halter_neu"]})
        self.assertEqual(self.system.aufrufe, [SYSTEMCTL_SHOW])
        self.betriebsart.assert_called_once_with()
        zweit = self.durchgang()
        self.assertEqual(zweit, {"halter": "laeuft", "halter_pids": [4711], "takt": "laeuft", "zeilen": []})
        self.assertEqual(self.system.starts(), [])
        self.assertEqual(self.ereignisse(), ["halter_neu"])
        self.assertIn(" pid=4711", self.protokoll()[0])
        for zustand in DB.GELADEN:
            with self.subTest(zustand=zustand):
                self.system.aktiv = zustand
                self.assertEqual(self.durchgang()["takt"], "laeuft")
                self.assertEqual(self.system.starts(), [])
        self.assertEqual(DB.GELADEN, ("active", "activating", "deactivating", "reloading"))

    def test_u7c_takt_steht_wird_neu_gestartet_mit_zeile(self):
        """Nie gelaufen seit dem Start des Dienst-Managers (nach einem Neustart der Distribution) oder abgestürzt ohne Neustart durch systemd."""
        faelle = (("inactive", {"gelaufen": "0"}), ("failed", {"ergebnis": "exit-code", "gelaufen": "81234567"}),
                  ("failed", {"ergebnis": "signal", "gelaufen": "81234567"}))
        for vorher, werte in faelle:
            with self.subTest(vorher=vorher, **werte):
                self.neu(aktiv=vorher, **werte)
                self.system.prozess(7, *DB.HALTER)
                ergebnis = self.durchgang()
                self.assertEqual(ergebnis["takt"], "neu_gestartet")
                self.assertEqual(self.system.aufrufe, [SYSTEMCTL_SHOW, SYSTEMCTL_START])
                self.assertEqual(self.ereignisse(), ["halter_neu", "takt_neu_gestartet"])
                self.assertTrue(self.protokoll()[-1].endswith(f" takt_neu_gestartet vorher={vorher}"), self.protokoll())
                self.assertEqual(self.durchgang()["takt"], "laeuft", "danach läuft er, kein zweiter Start")
                self.assertEqual(len(self.system.starts()), 1)
                self.assertEqual(self.ereignisse(), ["halter_neu", "takt_neu_gestartet"])

    def test_u7c_halter_fehlt_eine_zeile_je_ausfall(self):
        ergebnis = self.durchgang()
        self.assertEqual((ergebnis["halter"], ergebnis["halter_pids"], ergebnis["zeilen"]), ("fehlt", [], ["halter_fehlt"]))
        self.assertTrue(self.protokoll()[0].endswith(" halter_fehlt neustart=taskplaner"))
        self.assertEqual(self.durchgang()["zeilen"], [])
        self.system.prozess(99, *DB.HALTER)
        self.assertEqual(self.durchgang()["zeilen"], ["halter_neu"])
        self.system.weg(99)
        self.assertEqual(self.durchgang()["zeilen"], ["halter_fehlt"])
        self.system.prozess(100, *DB.HALTER)
        self.assertEqual(self.durchgang()["halter_pids"], [100])
        self.assertEqual(self.ereignisse(), ["halter_fehlt", "halter_neu", "halter_fehlt", "halter_neu"])
        self.assertIn(" pid=100", self.protokoll()[-1])
        self.assertEqual(self.system.starts(), [], "den Halter startet nur Windows neu, der Takt lief")

    def test_u7c_negativ_nur_genau_die_befehlszeile_des_halters(self):
        self.system.prozess(5, "/bin/sleep", "infinity", "x")
        self.system.prozess(6, "/usr/bin/sleep", "infinity")
        self.system.prozess(8, "sleep", "infinity")
        self.system.prozess(9, "/bin/sleep", "10")
        (self.system.proc / "self").mkdir()
        self.assertEqual(self.durchgang()["halter"], "fehlt")
        self.assertEqual(DB.halter_pids(str(self.ordner / "gibt_es_nicht")), [], "unlesbares /proc: der Halter gilt als fehlend")

    def test_u7c_start_fehlgeschlagen_je_versuch_eine_zeile(self):
        self.neu(aktiv="failed", start_code=1, ergebnis="exit-code")
        self.system.prozess(7, *DB.HALTER)
        self.assertEqual(self.durchgang()["takt"], "start_fehlgeschlagen")
        self.assertEqual(self.durchgang()["takt"], "start_fehlgeschlagen")
        self.assertEqual(self.system.starts(), [SYSTEMCTL_START, SYSTEMCTL_START])
        self.assertEqual(self.ereignisse(), ["halter_neu", "takt_start_fehlgeschlagen", "takt_start_fehlgeschlagen"])
        self.assertTrue(self.protokoll()[-1].endswith(" takt_start_fehlgeschlagen code=1 vorher=failed"), self.protokoll())

    def test_u7c_negativ_einspielen_haelt_den_takt(self):
        self.assertEqual(DB.EINSPIELEN_MERKER, einspielen.MERKER)
        self.assertEqual(DB.TAKT_UNIT, einspielen.TAKT_UNIT)
        self.neu(aktiv="inactive")
        self.system.prozess(7, *DB.HALTER)
        (kern.laufzeit() / DB.EINSPIELEN_MERKER).write_text("{}", encoding="utf-8")
        ergebnis = self.durchgang()
        self.assertEqual(ergebnis["takt"], "einspielen")
        self.assertEqual(self.system.aufrufe, [], "kein systemctl, solange einspielen den Takt hält")
        self.assertEqual(self.ereignisse(), ["halter_neu"])

    def test_u7c_negativ_angehaltener_takt_bleibt_angehalten(self):
        """`systemctl --user stop` von Hand (Weg von Hand, vor RS-04, nach den Ersatztexten von einspielen): inactive, Result success, lief schon."""
        self.neu(aktiv="inactive", ergebnis="success", gelaufen="81234567")
        self.system.prozess(7, *DB.HALTER)
        for _ in range(3):
            self.assertEqual(self.durchgang()["takt"], "angehalten")
        self.assertEqual(self.system.starts(), [], "kein Start, solange er gewollt steht")
        self.assertEqual(self.system.aufrufe, [SYSTEMCTL_SHOW] * 3)
        self.assertEqual(self.ereignisse(), ["halter_neu", "takt_angehalten"], "eine Zeile je Wechsel")
        self.assertTrue(self.protokoll()[-1].endswith(" takt_angehalten ergebnis=success vorher=inactive"), self.protokoll())
        self.system.aktiv = "active"  # Gruender startet ihn wieder
        self.assertEqual(self.durchgang()["takt"], "laeuft")
        self.system.aktiv = "inactive"  # und hält ihn noch einmal an
        self.assertEqual(self.durchgang()["takt"], "angehalten")
        self.assertEqual(self.system.starts(), [])
        self.assertEqual(self.ereignisse(), ["halter_neu", "takt_angehalten", "takt_angehalten"])

    def test_u7c_negativ_harter_stopp_bleibt_angehalten(self):
        """Ein Stopp, den systemd nach TimeoutStopSec hart beendet: failed mit Result timeout gilt als angehalten, nicht als Absturz."""
        self.neu(aktiv="failed", ergebnis="timeout", gelaufen="81234567")
        self.system.prozess(7, *DB.HALTER)
        self.assertEqual(self.durchgang()["takt"], "angehalten")
        self.assertEqual(self.durchgang()["takt"], "angehalten")
        self.assertEqual(self.system.starts(), [])
        self.assertTrue(self.protokoll()[-1].endswith(" takt_angehalten ergebnis=timeout vorher=failed"), self.protokoll())
        self.assertEqual(DB.HARTER_STOPP, "timeout")

    def test_u7c_angehalten_nur_bei_gewolltem_stand(self):
        faelle = {("inactive", "success", "0"): False, ("inactive", "success", "1"): True, ("inactive", "exit-code", "5"): True,
                  ("failed", "timeout", "5"): True, ("failed", "timeout", "0"): True, ("failed", "exit-code", "5"): False,
                  ("failed", "signal", "5"): False, ("failed", "success", "5"): False, ("maintenance", "success", "5"): False}
        for (aktiv, ergebnis, gelaufen), erwartet in faelle.items():
            with self.subTest(aktiv=aktiv, ergebnis=ergebnis, gelaufen=gelaufen):
                werte = {"ActiveState": aktiv, "UnitFileState": "enabled", "Result": ergebnis, "InactiveExitTimestampMonotonic": gelaufen}
                self.assertIs(DB.angehalten(werte), erwartet)

    def test_u7c_negativ_wege_von_hand_halten_vor_dem_waechter(self):
        """Jeder dokumentierte Weg, den Takt anzuhalten, endet in dem Stand, den der Wächter stehen lässt."""
        stopp = "systemctl --user stop coaseai-takt.service"
        systemd = einspielen.DienstSystemd()
        for art in ("takt_laeuft", "anhalten"):
            with self.subTest(ersatz=art):
                self.assertIn(stopp, systemd.ersatz(art))
        linux = (LINUX / "README.md").read_text(encoding="utf-8")
        fuenf = linux.split("\n## 5. ", 1)[1].split("\n## 6. ", 1)[0]
        sechs = linux.split("\n## 6. ", 1)[1].split("\n## 7. ", 1)[0]
        self.assertIn(stopp, fuenf)
        self.assertIn("lässt der Wächter stehen", sechs)
        self.assertIn("sicherung wiederherstellen", sechs)
        anleitung = lesen("README.md")
        self.assertIn("vor `./firma sicherung wiederherstellen --mensch gruender`) genügt", anleitung)
        self.neu(aktiv="inactive", ergebnis="success", gelaufen="81234567")
        self.system.prozess(7, *DB.HALTER)
        self.assertEqual(self.durchgang()["takt"], "angehalten")
        self.assertEqual(self.system.starts(), [])

    def test_u7c_negativ_abgeschalteter_takt_bleibt_aus(self):
        for datei in ("disabled", "masked", "static", ""):
            with self.subTest(datei=datei):
                self.neu(aktiv="inactive", datei=datei)
                self.system.prozess(7, *DB.HALTER)
                self.assertEqual(self.durchgang()["takt"], "nicht_enabled")
                self.assertEqual(self.durchgang()["takt"], "nicht_enabled")
                self.assertEqual(self.system.starts(), [])
                self.assertEqual(self.ereignisse(), ["halter_neu", "takt_nicht_enabled"], "eine Zeile je Wechsel")

    def test_u7c_negativ_dienst_unerreichbar_kein_start(self):
        voll = "ActiveState=inactive\nUnitFileState=enabled\nResult=success\nInactiveExitTimestampMonotonic=0\n"
        faelle = {"Exit 1": (1, None), "ohne Bus": (127, ""), "leer": (0, ""), "nur ein Feld": (0, "ActiveState=inactive\n"),
                  "alte Form ohne Result": (0, "ActiveState=inactive\nUnitFileState=enabled\n"),
                  "fremdes Feld": (0, "Fremd=1\n" + voll), "leerer Zustand": (0, voll.replace("ActiveState=inactive", "ActiveState=")),
                  "leeres Ergebnis": (0, voll.replace("Result=success", "Result=")),
                  "Zeitstempel keine Zahl": (0, voll.replace("Monotonic=0", "Monotonic=n/a")),
                  "Zeitstempel negativ": (0, voll.replace("Monotonic=0", "Monotonic=-1"))}
        for name, (code, text) in faelle.items():
            with self.subTest(name):
                self.neu(aktiv="inactive", show_code=code, show_text=text)
                self.system.prozess(7, *DB.HALTER)
                self.assertEqual(self.durchgang()["takt"], "dienst_unerreichbar")
                self.assertEqual(self.durchgang()["takt"], "dienst_unerreichbar")
                self.assertEqual(self.system.starts(), [])
                self.assertEqual(self.ereignisse(), ["halter_neu", "dienst_unerreichbar"])
                self.assertTrue(self.protokoll()[-1].endswith(f" dienst_unerreichbar code={code}"))

    def test_u7c_protokoll_nur_angehaengt_und_in_fester_form(self):
        self.neu(aktiv="fa iled;rm -rf\t/x", start_code=1)
        (kern.laufzeit() / DB.PROTOKOLL).write_text("alte Zeile\n", encoding="utf-8")
        self.durchgang()
        self.durchgang()
        zeilen = self.protokoll()
        self.assertEqual(zeilen[0], "alte Zeile")
        self.assertEqual(len(zeilen), 4)
        for zeile in zeilen[1:]:
            with self.subTest(zeile):
                self.assertRegex(zeile, ZEILE.pattern + "$")
        self.assertIn(" vorher=fa_iled_rm_-rf__x", zeilen[-1])


class Grenzen(Basis):
    """Keine neue Befugnis, kein Port, kein Netz; einrichten und entfernen nur Gruender im eigenen Terminal."""

    def test_u7c_negativ_nur_unter_wsl(self):
        for art in ("linux", "macos"):
            with self.subTest(art=art):
                self.betriebsart.return_value = art
                with self.assertRaises(kern.Verweigert) as fehler:
                    self.durchgang()
                self.assertEqual((fehler.exception.grund, fehler.exception.daten), ("betriebsart_nicht_wsl", {"betriebsart": art}))
        self.betriebsart.side_effect = kern.Verweigert("betriebsart_unbekannt", plattform="win32")
        with self.assertRaises(kern.Verweigert) as fehler:
            self.durchgang()
        self.assertEqual(fehler.exception.grund, "betriebsart_unbekannt")
        self.assertEqual(self.system.aufrufe, [])
        self.assertEqual(sorted(p.name for p in kern.laufzeit().iterdir()), [], "nichts geschrieben")

    def test_u7c_negativ_kein_agentenlauf(self):
        werte = launcher.saubere_umgebung("a1-autor-1", "L-1", "i-1", 1)
        for name in DB.AGENT_VARIABLEN:
            self.assertTrue(werte.get(name), f"der Launcher setzt {name}, daran erkennt der Wächter einen Agentenlauf")
        for umgebung in (werte, {"COASE_AGENT": "a1-autor-1"}, {"COASE_RUN": "L-1"}):
            with self.subTest(umgebung=sorted(umgebung)):
                with self.assertRaises(kern.Verweigert) as fehler:
                    self.durchgang(**umgebung)
                self.assertEqual(fehler.exception.grund, "nur_dienst")
        self.betriebsart.assert_not_called()
        self.assertEqual(self.system.aufrufe, [])
        self.assertEqual(sorted(p.name for p in kern.laufzeit().iterdir()), [])

    def test_u7c_nur_dienst_ist_als_hinweis_beschrieben(self):
        """`nur_dienst` liest nur die Umgebung. Die Doku darf es nicht als Grenze ausgeben: Sie sagt, dass es ein Hinweis ist, kein Beleg."""
        satz = "Hinweis aus der Umgebung, kein Beleg"
        schnitt = (REPO / "plattformen" / "SCHNITTSTELLEN.md").read_text(encoding="utf-8").split("\n## U7c: ", 1)[1].split("\n## ", 1)[0]
        for name, text in (("README.md", lesen("README.md")), ("dauerbetrieb.py", DB.__doc__), ("SCHNITTSTELLEN.md", schnitt)):  # OFFEN: privater Teil
            with self.subTest(name):
                stelle = text.index("nur_dienst")
                self.assertIn(satz, " ".join(text[stelle:stelle + 600].split()), "der Satz steht bei nur_dienst")
        self.system.prozess(7, *DB.HALTER)
        self.assertEqual(self.durchgang()["takt"], "laeuft")
        self.assertEqual(self.system.aufrufe, [SYSTEMCTL_SHOW])

    def test_u7c_systemctl_nur_fuer_den_benutzer(self):
        self.neu(aktiv="failed")
        self.durchgang()
        self.system.aktiv = "failed"
        self.durchgang()
        self.assertTrue(self.system.aufrufe)
        for aufruf in self.system.aufrufe:
            with self.subTest(aufruf=aufruf):
                self.assertEqual(aufruf[:2], ["/usr/bin/systemctl", "--user"])
                self.assertEqual(aufruf[-1], "coaseai-takt.service")
                self.assertIn(aufruf[2], ("show", "start"))

    def test_u7c_kein_port_kein_netz(self):
        baum = ast.parse((REPO / "plattformen" / "dauerbetrieb.py").read_text(encoding="utf-8"))
        module = {a.name.split(".")[0] for k in ast.walk(baum) if isinstance(k, ast.Import) for a in k.names}
        module |= {k.module.split(".")[0] for k in ast.walk(baum) if isinstance(k, ast.ImportFrom) and k.module}
        self.assertEqual(module, {"json", "os", "re", "subprocess", "kern"})
        skript = lesen("halter.ps1").lower()
        for fremd in ("invoke-webrequest", "invoke-restmethod", "net.sockets", "tcplistener", "httplistener", "new-netfirewallrule", "netsh",
                      "start-bitstransfer", "http://", "https://", "-port", "webclient"):
            with self.subTest(fremd):
                self.assertNotIn(fremd, skript)
        self.assertNotIn("Network", "".join(k.tag for k in aufgabe().iter()).replace("RunOnlyIfNetworkAvailable", ""))
        self.assertEqual(feld(aufgabe(), "t:Settings/t:RunOnlyIfNetworkAvailable"), "false")

    def test_u7c_keine_neue_befugnis(self):
        for pfad in sorted((REPO / "plattformen").glob("*.py")):
            with self.subTest(pfad.name):
                text = pfad.read_text(encoding="utf-8")
                if pfad.name not in ("cli.py", "dauerbetrieb.py"):
                    self.assertNotIn("dauerbetrieb", text, "nur der Wächter (cli) ruft die Prüfung")
                self.assertNotIn("werkzeuge/wsl/dauerbetrieb", text)
        self.assertNotIn("dauerbetrieb", (REPO / "model" / "werkzeug_positivliste.json").read_text(encoding="utf-8"))
        self.assertNotIn("kern.nachweis", (REPO / "plattformen" / "dauerbetrieb.py").read_text(encoding="utf-8"), "keine Zeile in der Kette")
        self.assertEqual(feld(aufgabe(), "t:Principals/t:Principal/t:RunLevel"), "LeastPrivilege")
        skript = lesen("halter.ps1")
        for fremd in ("RunAs", "Highest", "Set-ExecutionPolicy", "HKLM:", "Add-LocalGroupMember"):
            with self.subTest(fremd):
                self.assertNotIn(fremd, skript)
        dienst = {s for _, s, _ in unit_zeilen((LINUX / "coaseai-waechter.service").read_text(encoding="utf-8"))}
        self.assertFalse(dienst & {"User", "Group", "AmbientCapabilities", "CapabilityBoundingSet"}, dienst)

    def test_u7c_einrichten_und_entfernen_nur_gruender_im_eigenen_terminal(self):
        anleitung = lesen("README.md")
        einrichten = anleitung.split("## Einrichten", 1)[1].split("\n## ", 1)[0]
        entfernen = anleitung.split("## Entfernen (Rückweg)", 1)[1]
        for abschnitt, teile in ((einrichten, ("Nur du, im eigenen Terminal", "-Einrichten", "nicht als Administrator", "enable --now coaseai-takt.service coaseai-waechter.timer")),
                                 (entfernen, ("Nur du, im eigenen Terminal", "-Entfernen", "schtasks /Delete"))):
            for teil in teile:
                with self.subTest(teil):
                    self.assertIn(teil, abschnitt)
        start = (REPO / "bootstrap" / "START.md").read_text(encoding="utf-8")
        self.assertLess(len(start.splitlines()), 130)
        zeile = next(z for z in start.splitlines() if "operator/werkzeuge/wsl/README.md" in z)
        self.assertIn("im eigenen Terminal", zeile)
        self.assertIn("(U7c)", zeile)
        linux = (LINUX / "README.md").read_text(encoding="utf-8")
        sechs = linux.split("\n## 6. ", 1)[1].split("\n## 7. ", 1)[0]
        for teil in ("Taskplaner", "operator/werkzeuge/wsl/README.md", "im eigenen Terminal", "--exec /bin/sleep infinity", "coaseai-waechter.timer"):
            with self.subTest(teil):
                self.assertIn(teil, sechs)


class Offen(unittest.TestCase):
    """Sauberkeit."""

    def test_s838_neue_dateien_ohne_rechnerpfade_und_im_manifest(self):
        for name in NEUE_DATEIEN:
            with self.subTest(name):
                text = lesen(name)
                for fremd in ("/Users/", "/private/", "/home/", "/mnt/c"):
                    self.assertNotIn(fremd, text)
        manifest = set((REPO / "paket" / "manifest.txt").read_text(encoding="utf-8").splitlines())
        fehlt = [name for name in NEUE_DATEIEN if f"operator/werkzeuge/wsl/{name}" not in manifest]
        self.assertEqual(fehlt, [], "jede Datei steht in paket/manifest.txt")
        for pfad in ("plattformen/dauerbetrieb.py", "plattformen/tests/test_waechter_dauerbetrieb.py"):
            self.assertIn(pfad, manifest)
        for pfad in ("operator/werkzeuge/wsl/dauerbetrieb.py", "operator/werkzeuge/wsl/coaseai-dauerbetrieb.service",
                     "operator/werkzeuge/wsl/coaseai-dauerbetrieb.timer", "plattformen/tests/test_u7c_wsl_dauerbetrieb.py"):
            self.assertNotIn(pfad, manifest)


if __name__ == "__main__":
    unittest.main()
