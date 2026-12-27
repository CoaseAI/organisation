"""U11b (Umzug WSL; Folgehinweis U11a-1, Messungen U11a-M5 und U11a-M6): die Umsetzung `einspielen.DienstSystemd` mit echtem `systemctl --user`, echtem
User-Bus und echtem /proc. Auf dem Mac prüft tests/test_einspielen.py::EinspielenSystemd dasselbe nur mit der Attrappe `Systemd`.

S-858 (F-231): Diese Datei (bis S-858 test_linux_takt_systemd.py unter linux_tests) läuft nicht mehr in org-linux. Sie gehört der Prüfung
org-linux-systemd (Sammler plattformen/linux_systemd/linux_systemd_lauf.py), die nur als Außenschritt probe am echten System misst, nie im gehärteten
Prüflauf (U5/U6) und nie gekoppelt an org-linux. Der Benutzerbus wird nirgends durchgereicht. Auf dem Mac und im Container sammelt sie keine Prüfung (Ordner
außerhalb jedes Startordners, conftest.py für pytest). Der Name folgt keinem Muster von pytest (`test_*.py`, `*_test.py`), damit kein Messlauf sie als neue
Testdatei der Story in eine Auswahl von org-plattform-pytest nimmt (ML-3713).
Festlegung 2: Gibt es kein `systemctl` oder keinen laufenden Benutzer-Manager (`systemctl --user show -p Version` ohne Antwort), überspringt jede Klasse in
`setUpClass` mit dem Grund aus `manager_fehlt`. Das steht im Lauf als Übersprung und zählt nie als grün (S-858 k3: keine Lockerung). Unter einem anderen System als
Linux ist schon der Sammler rot.
Festlegung 3: Jede Unit liegt als Datei im Temp des Tests und trägt einen eindeutigen Namen (`eindeutiger_name`, nie `coaseai-takt.service`); systemd kennt
sie nur über `systemctl --user link` (ein Verweis im Unit-Ordner des Benutzer-Managers). `abraeumen` (stop, disable, reset-failed, daemon-reload, danach jeden
übrigen Prozess mit der Marke dieses Tests beenden) läuft als Cleanup auch nach einem Fehler. Für die Dauer jedes Tests ist `einspielen.TAKT_UNIT` der
eindeutige Name; den echten Takt der Firma startet, stoppt oder verknüpft kein Test. Der Takt ist eine Attrappe: `<COASE_HOME>/firma` startet ein Python, das
nur schläft und in seinen Argumenten die Marke `<geruest>/plattformen/cli.py takt --dauer` trägt, nach der `einspielen.prozesse` sucht.
Basis ist `tests/test_einspielen.py::SystemdTest` (kleines Gerüst mit echtem `update`, Naht `dienst` auf `DienstSystemd`, Unit aus der Vorlage). Deren
Betriebsart bleibt macos, damit `launcher` und `sicherung` wie dort laufen; echt sind `systemctl` (nicht ersetzt) und die Prozessliste (`prozesse`: die echte
Funktion unter der echten Betriebsart, also über /proc).
Festlegung 4: Am Verhalten von `DienstSystemd` ändert diese Datei nichts. Gemessen wird auf Main (Festlegung 5, OFFEN.md U11a, U11b)."""
import contextlib
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER  # setzt sys.path auf plattformen/

import einspielen
import kern
import test_einspielen

ECHTE_UNIT = einspielen.TAKT_UNIT  # coaseai-takt.service: der Takt der Firma; kein Test startet, stoppt oder verknüpft ihn
VORLAGEN = PLATTFORMEN_ORDNER.parent / "bootstrap" / "vorlagen" / "linux"
VORLAGE_TIMER = VORLAGEN / "coaseai-waechter.timer"  # der Timer des Wächters, unverändert als Probe für M6
NAME = re.compile(r"coaseai-(takt|waechter)-u11b-[0-9a-f]{12}\.(service|timer)")
ATTRAPPE = "u11b-attrappe-des-takts"  # steht in der Kommandozeile des Takts der Attrappe, nie in der des echten
SYSTEMCTL_FRIST_S = 60
WARTEN_S = 30
SCHRITT_S = 0.2


def _systemctl(*argumente):
    """`systemctl --user` in der Umgebung des Tests (User-Bus über XDG_RUNTIME_DIR), mit Zeitgrenze. Die Ausgabe dient nur den Zusicherungen."""
    return subprocess.run(["systemctl", "--user", *argumente], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=SYSTEMCTL_FRIST_S)


def manager_fehlt():
    """Festlegung 2: der Grund zum Überspringen, leer, wenn `systemctl --user` einen laufenden Benutzer-Manager erreicht (`show -p Version` mit Exit 0 und
    einem Wert)."""
    if shutil.which("systemctl") is None:
        return "kein systemctl auf dem PATH"
    try:
        fertig = _systemctl("show", "-p", "Version")
    except (OSError, subprocess.TimeoutExpired) as fehler:
        return f"systemctl --user nicht aufrufbar ({type(fehler).__name__})"
    wert = fertig.stdout.strip()
    if fertig.returncode != 0 or not wert.startswith("Version=") or wert == "Version=":
        meldung = " ".join((fertig.stderr or "").split())[:160]
        return f"kein laufender Benutzer-Manager (systemctl --user show -p Version: Exit {fertig.returncode}{', ' + meldung if meldung else ''})"
    return ""


def eindeutiger_name(art, endung):
    """Festlegung 3: `coaseai-<art>-u11b-<12 Hexzeichen><endung>`, je Aufruf neu; nie der Name einer Unit der Firma."""
    return f"coaseai-{art}-u11b-{uuid.uuid4().hex[:12]}{endung}"


def abraeumen(namen, marke):
    """Festlegung 3: Für jede verknüpfte Unit (jüngste zuerst) stop, disable (entfernt den Verweis aus `link`), reset-failed; danach einmal daemon-reload,
    dann wird jeder Prozess mit `marke` beendet (nur die Attrappe dieses Tests trägt sie, der Pfad liegt im Temp). Ein Schritt, der scheitert, hält die übrigen
    nicht auf. Liefert die Fehler als Text, wirft nicht."""
    fehler = []
    namen = list(namen)
    schritte = [(art, name) for name in reversed(namen) for art in ("stop", "disable", "reset-failed")] + ([("daemon-reload",)] if namen else [])
    for schritt in schritte:
        try:
            _systemctl(*schritt)
        except (OSError, subprocess.TimeoutExpired) as f:
            fehler.append(f"{' '.join(schritt)}: {type(f).__name__}")
    if marke:
        try:
            pids = einspielen._proc_pids(marke)
        except kern.Verweigert as f:
            fehler.append(f"prozesse: {f.grund}")
            pids = set()
        for pid in sorted(pids):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except OSError as f:
                fehler.append(f"kill {pid}: {type(f).__name__}")
    return fehler


def kommandozeile(pid):
    """Die Argumente eines Prozesses aus dem echten /proc, wie `einspielen.prozesse` sie liest."""
    return einspielen._cmdline(Path(einspielen.PROC) / str(pid))


class TaktSystemdTest(test_einspielen.SystemdTest):
    """Basis ohne eigene Tests: eindeutiger Name des Takts, Attrappe `./firma`, Unit aus der Vorlage im Temp, Aufräumen auch bei Fehler."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        grund = manager_fehlt()
        if grund:
            raise unittest.SkipTest(f"U11b: {grund}")

    def setUp(self):
        self.echte_art = kern.betriebsart()  # vor EinspielenTest.setUp, das macos setzt
        self.takt_unit = eindeutiger_name("takt", ".service")
        self.assertNotEqual(self.takt_unit, ECHTE_UNIT)
        naht = mock.patch.object(einspielen, "TAKT_UNIT", self.takt_unit)
        naht.start()
        self.addCleanup(naht.stop)
        self.verknuepft = []
        super().setUp()  # SystemdTest: Unit aus der Vorlage unter self.home/<eindeutiger Name>, takt_unit gesetzt
        self.marke = f"{kern.geruest() / 'plattformen' / 'cli.py'} takt --dauer"
        self.addCleanup(self._abraeumen)  # nach dem setUp der Basis: läuft vor dem Löschen des Temp
        self.assertIn(self.echte_art, ("linux", "wsl"))
        self.assertEqual(self.unit, self.home / self.takt_unit)
        self.assertIsNone(einspielen.EXECSTART_VERBOTEN.search(str(self.home)), "Temp ohne Leerraum und Sonderzeichen, sonst gilt ExecStart nicht")
        self.exec_gut = f"ExecStart={self.home}/firma takt --dauer"
        self.assertIn(self.exec_gut, self.unit_text)
        self._prozesse_echt = einspielen.prozesse
        self.firma = self.firma_attrappe()

    def _abraeumen(self):
        fehler = abraeumen(self.verknuepft, self.marke)
        self.verknuepft = []
        self.assertEqual(fehler, [], "U11b: Aufräumen")

    def firma_attrappe(self):
        """`<COASE_HOME>/firma`: ein Python, das nur schläft; die Argumente tragen die Marke des Takts (`<geruest>/plattformen/cli.py takt --dauer`)."""
        ziel = kern.home() / "firma"
        code = f"import time; time.sleep(86400)  # {ATTRAPPE}"
        ziel.write_text("#!/bin/sh\n# U11b: Attrappe von ./firma für den Takt unter systemd; schläft nur, die Argumente tragen die Marke des Takts.\n"
                        f"exec {shlex.quote(sys.executable)} -c {shlex.quote(code)} {shlex.quote(str(kern.geruest() / 'plattformen' / 'cli.py'))} \"$@\"\n",
                        encoding="utf-8")
        ziel.chmod(0o755)
        return ziel

    def prozesse(self):
        """Die echte `einspielen.prozesse` unter der echten Betriebsart: die Prozessliste aus /proc."""
        with mock.patch.object(kern, "betriebsart", return_value=self.echte_art):
            return self._prozesse_echt()

    @contextlib.contextmanager
    def echt(self):
        """Für `einspielen`: Prozessliste aus /proc, `pruefen` grün wie in SystemdTest, launchctl nie."""
        with mock.patch.object(einspielen, "prozesse", self.prozesse), mock.patch.object(einspielen, "_pruefen_als_prozess", return_value=self.pruefung), \
                mock.patch.object(einspielen, "launchctl", side_effect=AssertionError("U11b: launchctl unter systemd")):
            yield

    def verknuepfen(self, pfad):
        """`systemctl --user link <pfad>` und daemon-reload; der Name kommt vorher in die Liste zum Aufräumen."""
        name = Path(pfad).name
        self.assertRegex(name, NAME)
        if name not in self.verknuepft:
            self.verknuepft.append(name)
        for schritt in (("link", str(pfad)), ("daemon-reload",)):
            fertig = _systemctl(*schritt)
            self.assertEqual(fertig.returncode, 0, f"{schritt}: {fertig.stderr}")

    def starten(self, name):
        self.assertIn(name, self.verknuepft)
        fertig = _systemctl("start", name)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)

    def eigenschaften(self, name, *namen):
        fertig = _systemctl("show", "-p", ",".join(namen), name)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        werte = {}
        for zeile in fertig.stdout.splitlines():
            schluessel, gleich, wert = zeile.partition("=")
            if gleich:
                werte[schluessel] = wert
        return werte

    def bis(self, bedingung, text, frist_s=WARTEN_S):
        ende = time.monotonic() + frist_s
        while True:
            wert = bedingung()
            if wert:
                return wert
            if time.monotonic() >= ende:
                self.fail(f"U11b: nach {frist_s} s nicht erreicht: {text}")
            time.sleep(SCHRITT_S)

    def ein_takt(self):
        """Wartet, bis genau ein Prozess die Marke trägt und er der MainPID der Unit ist; liefert die PID."""
        def lesen():
            pids = self.prozesse()
            haupt = int(self.eigenschaften(self.takt_unit, "MainPID").get("MainPID") or 0)
            return haupt if haupt > 0 and pids == [haupt] else None
        return self.bis(lesen, "genau ein Takt-Prozess, gleich MainPID")

    def zustand(self, name=None):
        return self.eigenschaften(name or self.takt_unit, "ActiveState").get("ActiveState")

    def aufgegeben(self):
        """Die Unit so, dass systemd sie aufgibt: ExecStart endet mit Fehler, kein Neustart; gestartet, bis sie `failed` ist."""
        falsch = shutil.which("false") or "/bin/false"
        self.unit.write_text(self.unit_text.replace(self.exec_gut, f"ExecStart={falsch}").replace("Restart=on-failure", "Restart=no"), encoding="utf-8")
        self.verknuepfen(self.unit)
        _systemctl("start", self.takt_unit)  # Type=simple: der Exit des Starts sagt nichts, entscheidend ist der Zustand danach
        self.bis(lambda: self.zustand() == "failed", "failed")

    def ohne_bus(self):
        """Umgebung ohne erreichbaren User-Bus (leerer Ordner als XDG_RUNTIME_DIR, Adresse ins Leere)."""
        leer = self.home / "kein-bus"
        leer.mkdir(exist_ok=True)
        return mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": str(leer), "DBUS_SESSION_BUS_ADDRESS": f"unix:path={leer}/bus"})

    def neuer_stand(self):
        alt = self.kopf()
        neu = self.erzeugen("import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text('u11b')\n")
        subprocess.run(["git", "checkout", "-q", alt], cwd=self.home / "geruest", check=True)
        return alt, neu


class ZustandUndUnit(TaktSystemdTest):
    """k1: Zustand lesen und `unit_pruefen` gegen eine echt installierte Unit, dazu die Weigerungen ohne Verknüpfung und ohne User-Bus."""

    def test_s1_zustand_lesen_echt(self):
        """Am alten Stand rot: Die Datei gab es nicht, org-linux sammelte keinen Test dazu. verknüpft und nicht gestartet: inactive, nicht geladen, kein
        Prozess; gestartet: active/running, geladen, genau ein Prozess aus /proc gleich MainPID; nach `stoppen` wieder nicht geladen, kein Prozess."""
        dienst = einspielen.DienstSystemd()
        self.verknuepfen(self.unit)
        self.assertEqual(self.eigenschaften(self.takt_unit, "LoadState", "ActiveState", "SubState"),
                         {"LoadState": "loaded", "ActiveState": "inactive", "SubState": "dead"})
        self.assertIs(dienst.geladen(), False)
        self.assertEqual(self.prozesse(), [])
        self.starten(self.takt_unit)
        pid = self.ein_takt()
        self.assertIs(dienst.geladen(), True)
        self.assertEqual(self.eigenschaften(self.takt_unit, "ActiveState", "SubState"), {"ActiveState": "active", "SubState": "running"})
        self.assertIn(ATTRAPPE, kommandozeile(pid))
        self.assertIn(self.marke, kommandozeile(pid))
        dienst.stoppen()
        self.bis(lambda: not dienst.geladen() and not self.prozesse(), "angehalten")
        self.assertEqual(self.zustand(), "inactive")

    def test_s1_failed_gilt_als_nicht_geladen(self):
        """Am alten Stand rot: Die Datei gab es nicht. U11a-2: Ein von systemd aufgegebener Takt (`failed`) ist nicht geladen; nach reset-failed `inactive`,
        ebenfalls nicht geladen. Kein Prozess trägt die Marke."""
        self.aufgegeben()
        self.assertIs(einspielen.DienstSystemd().geladen(), False)
        self.assertEqual(self.prozesse(), [])
        self.assertEqual(_systemctl("reset-failed", self.takt_unit).returncode, 0)
        self.assertEqual(self.zustand(), "inactive")
        self.assertIs(einspielen.DienstSystemd().geladen(), False)

    def test_s1_unit_pruefen_mit_installierter_unit(self):
        """Am alten Stand rot: Die Datei gab es nicht. Die ausgefüllte Vorlage, von systemd über link geladen, besteht `unit_pruefen`, gestoppt und laufend."""
        self.verknuepfen(self.unit)
        self.assertIsNone(einspielen.unit_pruefen())
        self.starten(self.takt_unit)
        self.ein_takt()
        self.assertIsNone(einspielen.unit_pruefen())

    def test_s1_negativ_nicht_verknuepft_nicht_geladen(self):
        """Am alten Stand rot: Die Datei gab es nicht. Die Datei ist da, systemd kennt sie nicht: `show` mit Exit 0, LoadState not-found, FragmentPath leer
        (U11a-M1); geladen() ist False, `unit_pruefen` verweigert `takt_unit_ungueltig` {befund: nicht_geladen}."""
        self.assertEqual(self.eigenschaften(self.takt_unit, "LoadState", "FragmentPath"), {"LoadState": "not-found", "FragmentPath": ""})
        self.assertIs(einspielen.DienstSystemd().geladen(), False)
        with self.assertRaises(kern.Verweigert) as fall:
            einspielen.unit_pruefen()
        self.assertEqual((fall.exception.grund, fall.exception.daten), ("takt_unit_ungueltig", {"befund": "nicht_geladen", "ersatz": einspielen.ERSATZ_UNIT}))

    def test_s1_negativ_ohne_bus_dienst_unerreichbar(self):
        """Am alten Stand rot: Die Datei gab es nicht. Ohne User-Bus verweigern geladen() und `unit_pruefen` `dienst_unerreichbar` {ursache: aufruf}, nie
        „nicht geladen“; `laden` ist False und startet nichts (die Unit ist danach weiter inactive, kein Prozess)."""
        dienst = einspielen.DienstSystemd()
        self.verknuepfen(self.unit)
        with self.ohne_bus():
            for aufruf in (dienst.geladen, einspielen.unit_pruefen):
                with self.subTest(aufruf=aufruf.__name__), self.assertRaises(kern.Verweigert) as fall:
                    aufruf()
                self.assertEqual((fall.exception.grund, fall.exception.daten),
                                 ("dienst_unerreichbar", {"ursache": "aufruf", "ersatz": einspielen.ERSATZ_BUS}))
            self.assertIs(dienst.laden(), False)
        self.assertEqual(self.zustand(), "inactive")
        self.assertEqual(self.prozesse(), [])


class Fragment(TaktSystemdTest):
    """k2: FragmentPath nach `systemctl --user link` (M5) und die Gegenprobe `anderer_pfad`."""

    def test_s2_fragmentpath_nach_link(self):
        """Am alten Stand rot: Die Datei gab es nicht. M5: Nach link meldet systemd LoadState loaded und einen FragmentPath, der aufgelöst die Datei im Temp
        ist; `unit_pruefen` ist grün."""
        self.verknuepfen(self.unit)
        werte = self.eigenschaften(self.takt_unit, "LoadState", "FragmentPath")
        self.assertEqual(werte["LoadState"], "loaded")
        self.assertTrue(werte["FragmentPath"], werte)
        self.assertEqual(Path(werte["FragmentPath"]).resolve(), self.unit.resolve(), f"FragmentPath={werte['FragmentPath']}")
        self.assertIsNone(einspielen.unit_pruefen())

    def test_s2_negativ_anderer_pfad(self):
        """Am alten Stand rot: Die Datei gab es nicht. Verknüpft ist die Datei A, `takt_unit` nennt eine gleiche Kopie B an anderem Ort: `takt_unit_ungueltig`
        {befund: anderer_pfad}. Gegenprobe: Ein Verweis auf A ist derselbe Ort und besteht."""
        self.verknuepfen(self.unit)
        andere = self.home / "anders" / self.takt_unit
        andere.parent.mkdir()
        andere.write_text(self.unit_text, encoding="utf-8")
        kern.konfiguration_setzen(takt_unit=str(andere))
        with self.assertRaises(kern.Verweigert) as fall:
            einspielen.unit_pruefen()
        self.assertEqual((fall.exception.grund, fall.exception.daten), ("takt_unit_ungueltig", {"befund": "anderer_pfad", "ersatz": einspielen.ERSATZ_UNIT}))
        verweis = self.home / "verweis" / self.takt_unit
        verweis.parent.mkdir()
        verweis.symlink_to(self.unit)
        kern.konfiguration_setzen(takt_unit=str(verweis))
        self.assertIsNone(einspielen.unit_pruefen())

    def test_s2_negativ_einspielen_mit_anderem_pfad_haelt_nichts_an(self):
        """Am alten Stand rot: Die Datei gab es nicht. Läuft der Takt aus A und nennt `takt_unit` B, verweigert `einspielen` `takt_unit_ungueltig`
        {befund: anderer_pfad} vor jeder Wirkung: derselbe Prozess lebt, kein Merker, das Gerüst auf dem alten Stand."""
        alt, neu = self.neuer_stand()
        self.verknuepfen(self.unit)
        self.starten(self.takt_unit)
        pid = self.ein_takt()
        andere = self.home / "anders" / self.takt_unit
        andere.parent.mkdir()
        andere.write_text(self.unit_text, encoding="utf-8")
        kern.konfiguration_setzen(takt_unit=str(andere))
        with self.echt():
            antwort = self.nein(self.einspielen(neu), "takt_unit_ungueltig")
        self.assertEqual(antwort["daten"], {"befund": "anderer_pfad", "ersatz": einspielen.ERSATZ_UNIT})
        self.assertEqual(self.ein_takt(), pid)
        self.assertFalse(einspielen.merker_steht())
        self.assertEqual(self.kopf(), alt)


class DaemonReload(TaktSystemdTest):
    """k3 (M6): `daemon-reload` zweimal, über den Weg des Einspielens (`DienstSystemd.laden`), ohne Wirkung auf einen laufenden Timer mit den Werten des
    Wächter-Timers (Vorlage coaseai-waechter.timer) und ohne zweiten Takt."""

    def stand(self, timer, dienst, zaehler):
        return {"timer": self.eigenschaften(timer, "ActiveState", "SubState", "ActiveEnterTimestampMonotonic", "LastTriggerUSecMonotonic",
                                            "NextElapseUSecMonotonic"),
                "dienst": self.eigenschaften(dienst, "ActiveState", "ExecMainStartTimestampMonotonic", "ExecMainExitTimestampMonotonic"),
                "laeufe": len(zaehler.read_text(encoding="utf-8").splitlines()) if zaehler.exists() else 0}

    def ruhig(self, timer, dienst, zaehler):
        """Wartet, bis der Timer läuft, sein Dienst nicht arbeitet und zwei Blicke im Abstand von einer Sekunde gleich sind."""
        ende, letzter = time.monotonic() + WARTEN_S, None
        while True:
            jetzt = self.stand(timer, dienst, zaehler)
            if jetzt == letzter and jetzt["timer"].get("ActiveState") == "active" and jetzt["dienst"].get("ActiveState") == "inactive":
                return jetzt
            if time.monotonic() >= ende:
                self.fail(f"U11b: Timer nach {WARTEN_S} s nicht ruhig: {jetzt}")
            letzter = jetzt
            time.sleep(1)

    def test_s3_daemon_reload_zweimal_ohne_wirkung_auf_laufenden_timer(self):
        """Am alten Stand rot: Die Datei gab es nicht. Ein Timer mit den Werten des Wächter-Timers läuft; `laden` zweimal (je daemon-reload und start):
        der Timer bleibt active mit gleichem Eintritt, gleichem letzten Auslösen und gleichem nächsten Termin, sein Dienst lief nicht noch einmal; der Takt
        läuft genau einmal, der zweite Aufruf startet keinen zweiten."""
        stamm = eindeutiger_name("waechter", "")
        zaehler = self.home / "waechter-laeufe.txt"
        sh = shutil.which("sh") or "/bin/sh"
        dienst_datei = self.home / f"{stamm}.service"
        dienst_datei.write_text("[Unit]\nDescription=U11b Probe des Waechters\n\n[Service]\nType=oneshot\n"
                                f"ExecStart={sh} -c \"echo x >> {zaehler}\"\n", encoding="utf-8")
        timer = self.home / f"{stamm}.timer"
        timer.write_text(VORLAGE_TIMER.read_text(encoding="utf-8"), encoding="utf-8")
        for datei in (self.unit, dienst_datei, timer):
            self.verknuepfen(datei)
        self.starten(timer.name)
        vorher = self.ruhig(timer.name, dienst_datei.name, zaehler)
        dienst = einspielen.DienstSystemd()
        self.assertIs(dienst.laden(), True)
        pid = self.ein_takt()
        self.assertIs(dienst.laden(), True)
        self.assertEqual(self.ein_takt(), pid, "kein zweiter Takt")
        time.sleep(2)
        self.assertEqual(self.stand(timer.name, dienst_datei.name, zaehler), vorher)
        self.assertEqual(self.prozesse(), [pid])


class Einspielen(TaktSystemdTest):
    """k4: ein ganzes `einspielen` mit genau einem Takt (Attrappe der Firma, echter systemd), danach genau ein Prozess; dazu der aufgegebene Takt und
    der fehlende Bus."""

    def test_s4_einspielen_mit_genau_einem_takt(self):
        """Am alten Stand rot: Die Datei gab es nicht. U11a-M3: Der Takt läuft unter systemd; `einspielen` hält ihn an (`stop --no-block`), spielt ein,
        startet ihn über daemon-reload und start neu. Danach genau ein Prozess mit der Marke, gleich MainPID und der PID der Antwort, neu gestartet, Merker
        weg, Gerüst auf dem neuen Stand, die Attrappe unverändert, der echte Takt der Firma unberührt."""
        echt_vorher = self.eigenschaften(ECHTE_UNIT, "LoadState", "ActiveState", "MainPID", "ExecMainStartTimestampMonotonic")
        alt, neu = self.neuer_stand()
        attrappe = self.firma.read_bytes()
        self.verknuepfen(self.unit)
        self.starten(self.takt_unit)
        self.ein_takt()
        beginn = int(self.eigenschaften(self.takt_unit, "ExecMainStartTimestampMonotonic")["ExecMainStartTimestampMonotonic"])
        with self.echt():
            daten = self.ok(self.einspielen(neu))
        pid = self.ein_takt()
        self.assertEqual(self.prozesse(), [pid], "danach genau ein Prozess")
        self.assertEqual(daten["takt"], {"lief": True, "pid": pid, "prozesse": 1})
        self.assertGreater(int(self.eigenschaften(self.takt_unit, "ExecMainStartTimestampMonotonic")["ExecMainStartTimestampMonotonic"]), beginn,
                           "angehalten und neu gestartet")
        self.assertEqual((daten["alt"], daten["neu"], self.kopf()), (alt, neu, neu))
        self.assertIs(einspielen.DienstSystemd().geladen(), True)
        self.assertFalse(einspielen.merker_steht())
        self.assertIn(ATTRAPPE, kommandozeile(pid))
        self.assertEqual(self.firma.read_bytes(), attrappe)
        eintrag = self.letzter("einspielen.einspielen")
        self.assertEqual((eintrag["ergebnis"], eintrag["daten"]["takt"]["pid"]), ("DECIDED", pid))
        self.assertEqual(self.eigenschaften(ECHTE_UNIT, "LoadState", "ActiveState", "MainPID", "ExecMainStartTimestampMonotonic"), echt_vorher,
                         "der Takt der Firma unberührt")

    def test_s4_negativ_aufgegebener_takt_startet_nicht(self):
        """Am alten Stand rot: Die Datei gab es nicht. U11a-2: Hat systemd den Takt aufgegeben (`failed`), gilt er als nicht gelaufen; `einspielen` spielt
        ein und startet ihn nicht: Antwort ohne Takt, die Unit bleibt failed mit demselben Start, kein Prozess."""
        alt, neu = self.neuer_stand()
        self.aufgegeben()
        start = self.eigenschaften(self.takt_unit, "ExecMainStartTimestampMonotonic")
        with self.echt():
            daten = self.ok(self.einspielen(neu))
        self.assertEqual(daten["takt"], {"lief": False, "pid": None, "prozesse": 0})
        self.assertEqual(self.zustand(), "failed")
        self.assertEqual(self.eigenschaften(self.takt_unit, "ExecMainStartTimestampMonotonic"), start)
        self.assertEqual(self.prozesse(), [])
        self.assertNotEqual(alt, neu)
        self.assertEqual(self.kopf(), neu)

    def test_s4_negativ_ohne_bus_haelt_nichts_an(self):
        """Am alten Stand rot: Die Datei gab es nicht. U11a-M2: Ohne User-Bus verweigert `einspielen` `dienst_unerreichbar` {ursache: aufruf} vor jeder
        Wirkung: derselbe Takt-Prozess lebt, kein Merker, kein Update."""
        alt, neu = self.neuer_stand()
        self.verknuepfen(self.unit)
        self.starten(self.takt_unit)
        pid = self.ein_takt()
        with self.echt(), self.ohne_bus():
            antwort = self.nein(self.einspielen(neu), "dienst_unerreichbar")
        self.assertEqual((antwort["daten"]["ursache"], antwort["daten"]["ersatz"]), ("aufruf", einspielen.ERSATZ_BUS))
        self.assertEqual(self.ein_takt(), pid)
        self.assertFalse(einspielen.merker_steht())
        self.assertEqual(self.kopf(), alt)
        self.assertIsNone(self.letzter("sicherung.update"))


if __name__ == "__main__":
    unittest.main()
