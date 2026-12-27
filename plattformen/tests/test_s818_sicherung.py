"""S-818 (F-227): tägliche Sicherung unter WSL und Abholung per Windows-Aufgabe. Timer und Service (`coaseai-sicherung.*`), der Lauf
(`dauersicherung.py`), die Wiederherstellungsprobe, die Zahl der Stände N und die Windows-Vorlagen (`abholen.ps1`, `coaseai-abholen.xml`).

Alles läuft im Prozess, ohne Netz und ohne Windows: Der Lauf sichert eine kleine Test-Firma wirklich (`sicherung.sichern`), Windows-Dateien werden nur
gelesen und mit festen Erwartungen geprüft. Was nur echtes Windows und systemd zeigen (Timer-Lauf, Abholung über \\\\wsl$, Probe auf dem Laufwerk), misst
Gruender im Außenschritt (Art probe)."""
import importlib.util
import json
import os
import re
import sys
import tarfile
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from unittest import mock

import hilfe  # noqa: F401  setzt sys.path auf plattformen/

import kern
from hilfe import FirmaTest
from test_launcher import LauferTest
from test_sicherung import repo_anlegen

REPO = Path(__file__).resolve().parents[2]
WSL = REPO / "operator" / "werkzeuge" / "wsl"
NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
DATEIEN = ("coaseai-sicherung.service", "coaseai-sicherung.timer", "dauersicherung.py", "abholen.ps1", "coaseai-abholen.xml")


def _modul():
    angabe = importlib.util.spec_from_file_location("s818_dauersicherung", WSL / "dauersicherung.py")
    modul = importlib.util.module_from_spec(angabe)
    angabe.loader.exec_module(modul)
    return modul


DS = _modul()


def lesen(name):
    return (WSL / name).read_text(encoding="utf-8")


def unit_zeilen(text):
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


def aufgabe():
    text = lesen("coaseai-abholen.xml")
    _, trenner, rest = text.partition("?>")
    return ElementTree.fromstring(rest if trenner else text)


def namen(zahl):
    return [f"firma-202612{tag:02d}T033000Z.tar.gz" for tag in range(1, zahl + 1)]


class AuswahlStaende(FirmaTest):
    """Zahl der Stände N: die neuesten N bleiben, fremde Namen zählen nicht."""

    def test_s818_neueste_n_bleiben(self):
        alle = namen(10)
        self.assertEqual(DS.auswahl_behalten(alle, 3), alle[-3:])
        self.assertEqual(DS.auswahl_behalten(list(reversed(alle)), 3), alle[-3:])

    def test_s818_weniger_als_n_alle_bleiben(self):
        self.assertEqual(DS.auswahl_behalten(namen(2), 7), namen(2))

    def test_s818_fremde_namen_zaehlen_nicht(self):
        fremd = ["notizen.txt", "firma-x.tar.gz", "firma-20261201T033000Z.tar.gz.sha256", "../firma-20261201T033000Z.tar.gz"]
        self.assertEqual(DS.auswahl_behalten(fremd + namen(2), 1), namen(2)[-1:])

    def test_s818_n_aus_konfiguration(self):
        self.assertEqual(DS.staende_anzahl(), 7)
        kern.konfiguration_setzen(sicherung_staende=4)
        self.assertEqual(DS.staende_anzahl(), 4)

    def test_s818_n_ungueltig_wird_verweigert(self):
        for schlecht in (0, 366, -1, "7", 2.5, True, None):
            kern.konfiguration_setzen(sicherung_staende=schlecht)
            with self.assertRaises(kern.Verweigert, msg=repr(schlecht)):
                DS.staende_anzahl()


class WslFirma(LauferTest):
    """Eine kleine Test-Firma unter WSL, die `sicherung.sichern` wirklich sichern kann."""

    def setUp(self):
        super().setUp()
        for name, wert in (("GIT_CONFIG_GLOBAL", os.devnull), ("GIT_CONFIG_SYSTEM", os.devnull)):
            patcher = mock.patch.dict(os.environ, {name: wert})
            patcher.start()
            self.addCleanup(patcher.stop)
        repo_anlegen(self.home / "geruest")
        repo_anlegen(self.home / "produkte" / "coaseAI", "code.py", "print(1)\n")
        self.budget()
        art = mock.patch.object(kern, "betriebsart", return_value="wsl")
        art.start()
        self.addCleanup(art.stop)


class Meldung(WslFirma):
    """S-1358: Scheitert die tägliche Sicherung, bekommen Stab und Architekt je eine Nachricht, ohne den Treffer."""

    SECRET = "ghp_" + "a1B2c3D4e5" * 3

    def nachrichten(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT von, an, code, inhalt FROM nachrichten WHERE vorgang LIKE 'sicherung-%' ORDER BY rowid")]

    def protokoll_text(self):
        return (kern.laufzeit() / DS.PROTOKOLL).read_text(encoding="utf-8")

    def gescheitert(self):
        with self.assertRaises(kern.Verweigert):
            DS.lauf(umgebung={})
        nachrichten = self.nachrichten()
        self.assertEqual([n["an"] for n in nachrichten], ["stabs-agent", "unternehmensarchitekt"])
        self.assertEqual({(n["von"], n["code"]) for n in nachrichten}, {("plattform", "escalation.raise")})
        return nachrichten[0]["inhalt"]

    def treffer_legen(self):
        (kern.laufzeit() / "w.txt").write_text(self.SECRET, encoding="utf-8")

    def test_s1358_scan_treffer_meldet_grund_datei_und_ohne_fruehere_sicherung(self):
        self.treffer_legen()
        text = self.gescheitert()
        for teil in ("scan_treffer", "laufzeit/w.txt", "keine frühere volle Sicherung"):
            self.assertIn(teil, text)
        self.assertNotIn(self.SECRET, text)
        self.assertNotIn(self.SECRET, self.protokoll_text())

    def test_s1358_meldung_nennt_alter_der_letzten_vollen_sicherung(self):
        ablage = self.home / "sicherung"
        ablage.mkdir(exist_ok=True)
        (ablage / "firma-20200101T033000Z.tar.gz").write_bytes(b"x")
        self.treffer_legen()
        self.assertRegex(self.gescheitert(), r"Letzte volle Sicherung: 2020-01-01 03:30 UTC, vor [0-9]+ Stunden\.")

    def test_s1358_kein_safe_state_meldet(self):
        import sicherung
        with mock.patch.object(sicherung, "_safe_state_herstellen", side_effect=kern.Verweigert("kein_safe_state", laeufe=[], sperren=1)):
            self.assertIn("kein_safe_state", self.gescheitert())

    def test_s1358_ausnahme_meldet(self):
        import sicherung
        with mock.patch.object(sicherung, "sichern", side_effect=OSError("x")):
            with self.assertRaises(OSError):
                DS.lauf(umgebung={})
        self.assertEqual(len(self.nachrichten()), 2)

    def test_s1358_erfolg_meldet_nicht(self):
        DS.lauf(umgebung={})
        self.assertEqual(self.nachrichten(), [])

    def test_s1358_nur_dienst_meldet_nicht(self):
        with self.assertRaises(kern.Verweigert):
            DS.lauf(umgebung={"COASE_AGENT": "x"})
        self.assertEqual(self.nachrichten(), [])

    def test_s1358_scheitert_die_meldung_bleiben_weigerung_und_protokoll(self):
        import bus
        self.treffer_legen()
        with mock.patch.object(bus, "plattform_senden", side_effect=RuntimeError("x")):
            with self.assertRaises(kern.Verweigert) as fehler:
                DS.lauf(umgebung={})
        self.assertEqual(fehler.exception.grund, "sicherung_fehlgeschlagen")
        self.assertIn("sicherung_verweigert grund=sicherung_fehlgeschlagen ursache=scan_treffer", self.protokoll_text())
        self.assertEqual(self.protokoll_text().count("meldung_gescheitert"), 2)

    def test_s1358_dateinamen_ohne_treffer_und_ohne_fremde_zeichen(self):
        namen = DS._dateinamen([{"datei": "postfach/a b\n$(x).txt"}, {"datei": f"postfach/{self.SECRET}"}])
        self.assertEqual(namen, ["postfach/a_b___x_.txt", "(Name zurückgehalten)"])


class LaufUndProbe(WslFirma):
    """Der Lauf sichert wirklich, legt die Prüfsumme ab; die Probe entpackt in einen Probeordner."""

    def test_s818_lauf_sichert_und_schreibt_sha256(self):
        antwort = DS.lauf(umgebung={})
        archiv = self.home / "sicherung" / antwort["archiv"]
        self.assertTrue(archiv.is_file())
        sidecar = self.home / "sicherung" / (antwort["archiv"] + ".sha256")
        self.assertEqual(sidecar.read_text(encoding="utf-8"), f"{antwort['sha256']}  {antwort['archiv']}\n")
        self.assertEqual(antwort["sha256"], DS.sha256_datei(archiv))
        zeile = (kern.laufzeit() / DS.PROTOKOLL).read_text(encoding="utf-8").splitlines()[-1]
        self.assertRegex(zeile, r"^\S+ sicherung_ok archiv=firma-[0-9TZ]+\.tar\.gz sha256=[0-9a-f]{64}$")

    def _leere_umgebung(self):
        """S-853: wie unter systemd: nur COASE_HOME und PATH, kein COASE_AGENT, kein Terminal, kein gesetzter Kontext und kein Einstieg."""
        werte = {"COASE_HOME": str(self.home), "PATH": os.environ.get("PATH", "/usr/bin")}
        einstieg = kern._EINSTIEG.get()
        kern._EINSTIEG.set(None)
        self.addCleanup(kern._EINSTIEG.set, einstieg)
        marke = kern._TESTNAHT.set(None)
        self.addCleanup(kern._TESTNAHT.reset, marke)
        umgebung = mock.patch.dict(os.environ, werte, clear=True)
        umgebung.start()
        self.addCleanup(umgebung.stop)
        stack = kern.im_kontext(None)
        stack.__enter__()
        self.addCleanup(stack.__exit__, None, None, None)

    def test_s853_lauf_in_leerer_umgebung_legt_archiv_an(self):
        self._leere_umgebung()
        self.assertNotIn("COASE_AGENT", os.environ)
        antwort = DS.lauf()
        self.assertTrue((self.home / "sicherung" / antwort["archiv"]).is_file())
        zeile = (kern.laufzeit() / DS.PROTOKOLL).read_text(encoding="utf-8").splitlines()[-1]
        self.assertIn("sicherung_ok", zeile)

    def test_s853_lauf_in_leerer_umgebung_nennt_identitaet_cli_dauersicherung(self):
        self._leere_umgebung()
        DS.lauf()
        k = kern.kontext()
        self.assertEqual((k["agent"], k["prozess"], k["art_akteur"]), ("cli", "cli", "plattform"))
        self.assertEqual(kern._EINSTIEG.get()["befehl"], "dauersicherung")

    def test_s853_weigerung_nur_dienst_steht_mit_grund_im_protokoll(self):
        with self.assertRaises(kern.Verweigert):
            DS.lauf(umgebung={"COASE_AGENT": "x"})
        zeile = (kern.laufzeit() / DS.PROTOKOLL).read_text(encoding="utf-8").splitlines()[-1]
        self.assertRegex(zeile, r"sicherung_verweigert grund=nur_dienst")

    def test_s853_weigerung_betriebsart_steht_mit_grund_im_protokoll(self):
        with mock.patch.object(kern, "betriebsart", return_value="linux"):
            with self.assertRaises(kern.Verweigert):
                DS.lauf(umgebung={})
        zeile = (kern.laufzeit() / DS.PROTOKOLL).read_text(encoding="utf-8").splitlines()[-1]
        self.assertRegex(zeile, r"sicherung_verweigert grund=betriebsart_nicht_wsl betriebsart=linux")

    def test_s853_weigerung_der_sicherung_nennt_die_ursache(self):
        fehl = {"status": "REFUSED", "id": None, "grund": "identitaet_fehlt", "daten": {}}
        with mock.patch.dict(sys.modules, {"sicherung": mock.Mock(sichern=mock.Mock(return_value=fehl))}):
            with self.assertRaises(kern.Verweigert) as fehler:
                DS.lauf(umgebung={})
        self.assertEqual(fehler.exception.grund, "sicherung_fehlgeschlagen")
        zeile = (kern.laufzeit() / DS.PROTOKOLL).read_text(encoding="utf-8").splitlines()[-1]
        self.assertRegex(zeile, r"sicherung_verweigert grund=sicherung_fehlgeschlagen ursache=identitaet_fehlt")

    def test_s818_lauf_nur_dienst(self):
        with self.assertRaises(kern.Verweigert):
            DS.lauf(umgebung={"COASE_AGENT": "x"})
        with self.assertRaises(kern.Verweigert):
            DS.lauf(umgebung={"COASE_RUN": "L-1"})
        self.assertFalse((self.home / "sicherung").exists() and list((self.home / "sicherung").glob("firma-*")))

    def test_s818_lauf_nur_unter_wsl(self):
        with mock.patch.object(kern, "betriebsart", return_value="linux"):
            with self.assertRaises(kern.Verweigert):
                DS.lauf(umgebung={})

    def test_s818_probe_in_probeordner_gruen(self):
        antwort = DS.lauf(umgebung={})
        probe = self.home.parent / (self.home.name + "-probe")
        self.addCleanup(lambda: __import__("shutil").rmtree(probe, ignore_errors=True))
        zahl = DS.probe(self.home / "sicherung" / antwort["archiv"], probe)
        self.assertGreater(zahl, 3)
        self.assertTrue((probe / "manifest.json").is_file())
        self.assertTrue((probe / "laufzeit" / "nachweis.jsonl").is_file())

    def test_s818_probe_verweigert_nicht_leeren_ordner_und_firma(self):
        antwort = DS.lauf(umgebung={})
        archiv = self.home / "sicherung" / antwort["archiv"]
        with self.assertRaises(kern.Verweigert):
            DS.probe(archiv, self.home / "probe")  # in der Firma
        voll = self.home.parent / (self.home.name + "-voll")
        voll.mkdir()
        (voll / "x").write_text("x", encoding="utf-8")
        self.addCleanup(lambda: __import__("shutil").rmtree(voll, ignore_errors=True))
        with self.assertRaises(kern.Verweigert):
            DS.probe(archiv, voll)

    def test_s818_probe_erkennt_veraendertes_archiv(self):
        antwort = DS.lauf(umgebung={})
        archiv = self.home / "sicherung" / antwort["archiv"]
        kaputt = archiv.with_name("firma-20200101T000000Z.tar.gz")
        with tarfile.open(archiv, "r:gz") as quelle, tarfile.open(kaputt, "w:gz") as ziel:
            for m in quelle.getmembers():
                daten = quelle.extractfile(m).read() if m.isfile() else None
                if m.name == "geruest.bundle":
                    daten = daten + b"x"
                    m.size = len(daten)
                ziel.addfile(m, __import__("io").BytesIO(daten) if daten is not None else None)
        probe = self.home.parent / (self.home.name + "-kaputt")
        self.addCleanup(lambda: __import__("shutil").rmtree(probe, ignore_errors=True))
        with self.assertRaises(kern.Verweigert):
            DS.probe(kaputt, probe)

    def test_s818_sidecar_nur_fuer_archivnamen(self):
        fremd = self.home / "notizen.txt"
        fremd.write_text("x", encoding="utf-8")
        with self.assertRaises(kern.Verweigert):
            DS.pruefsumme_schreiben(fremd)


class WslUnits(FirmaTest):
    def test_s818_timer_taeglich_und_nachholend(self):
        timer = unit_zeilen(lesen("coaseai-sicherung.timer"))
        self.assertIn(("Timer", "OnCalendar", "*-*-* 03:30:00"), timer)
        self.assertIn(("Timer", "Persistent", "true"), timer)
        self.assertIn(("Install", "WantedBy", "timers.target"), timer)

    def test_s818_service_ein_lauf_ohne_netz(self):
        zeilen = unit_zeilen(lesen("coaseai-sicherung.service"))
        self.assertIn(("Service", "Type", "oneshot"), zeilen)
        self.assertIn(("Service", "RestrictAddressFamilies", "AF_UNIX"), zeilen)
        self.assertIn(("Service", "NoNewPrivileges", "yes"), zeilen)
        start = [w for a, s, w in zeilen if s == "ExecStart"]
        self.assertEqual(start, ["/usr/bin/python3 -I {{FIRMA}}/geruest/operator/werkzeuge/wsl/dauersicherung.py"])
        self.assertNotIn("Install", [a for a, _, _ in zeilen])  # nur über den Timer

    def _unit_lauf(self, mit_environment):
        """Startet die Vorlage wie systemd: leere Umgebung (env -i), nur die Environment-Zeilen der Unit, {{FIRMA}} durch eine Test-Firma ersetzt."""
        import subprocess
        import tempfile
        zeilen = unit_zeilen(lesen("coaseai-sicherung.service"))
        with tempfile.TemporaryDirectory() as ordner:
            firma = Path(ordner) / "firma"
            (firma / "laufzeit").mkdir(parents=True)
            umgebung = {}
            if mit_environment:
                for abschnitt, schluessel, wert in zeilen:
                    if abschnitt == "Service" and schluessel == "Environment":
                        name, _, inhalt = wert.partition("=")
                        umgebung[name] = inhalt.replace("{{FIRMA}}", str(firma))
            skript = WSL / "dauersicherung.py"
            fertig = subprocess.run([sys.executable, "-I", str(skript)], env=umgebung, cwd=ordner, capture_output=True, text=True, timeout=120)
            return umgebung, fertig.stdout + fertig.stderr

    def test_s843_service_setzt_coase_home(self):
        zeilen = unit_zeilen(lesen("coaseai-sicherung.service"))
        env = [w for a, s, w in zeilen if a == "Service" and s == "Environment"]
        self.assertIn("COASE_HOME={{FIRMA}}", env)

    def test_s843_start_mit_leerer_umgebung_nicht_kein_coase_home(self):
        umgebung, ausgabe = self._unit_lauf(True)
        self.assertIn("COASE_HOME", umgebung)
        self.assertNotIn("kein_coase_home", ausgabe)

    def test_s843_kontrolle_ohne_environment_zeilen_kein_coase_home(self):
        umgebung, ausgabe = self._unit_lauf(False)
        self.assertEqual(umgebung, {})
        self.assertIn("kein_coase_home", ausgabe)

    def test_s818_automount_bleibt_aus_kein_mnt(self):
        for name in DATEIEN:
            text = lesen(name)
            self.assertNotRegex(text, r"/mnt/", name)
            self.assertNotRegex(text, r"(?i)automount\s*\]?\s*\n?\s*enabled\s*=\s*true", name)
        self.assertIn("\\\\wsl$\\", lesen("abholen.ps1"))

    def test_s818_dauersicherung_ohne_netz_und_ohne_shell(self):
        text = lesen("dauersicherung.py")
        for verboten in ("socket", "urllib", "http", "requests", "shell=True", "os.system", "subprocess"):
            self.assertNotIn(verboten, text)


class WindowsAbholung(FirmaTest):
    def test_s818_aufgabe_taeglich_ohne_admin_ohne_fenster(self):
        wurzel = aufgabe()
        self.assertEqual(len(wurzel.findall("t:Triggers/t:CalendarTrigger/t:ScheduleByDay", NS)), 1)
        self.assertEqual(wurzel.findtext("t:Triggers/t:CalendarTrigger/t:ScheduleByDay/t:DaysInterval", namespaces=NS), "1")
        self.assertEqual(wurzel.findtext("t:Principals/t:Principal/t:RunLevel", namespaces=NS), "LeastPrivilege")
        self.assertEqual(wurzel.findtext("t:Principals/t:Principal/t:LogonType", namespaces=NS), "InteractiveToken")
        self.assertEqual(wurzel.findtext("t:Settings/t:StartWhenAvailable", namespaces=NS), "true")
        self.assertEqual(wurzel.findtext("t:Settings/t:MultipleInstancesPolicy", namespaces=NS), "IgnoreNew")
        self.assertEqual(wurzel.findtext("t:RegistrationInfo/t:URI", namespaces=NS), "\\coaseAI\\Abholen")
        argumente = wurzel.findtext("t:Actions/t:Exec/t:Arguments", namespaces=NS)
        for platzhalter in ("{{SKRIPT}}", "{{DISTRO}}", "{{FIRMA}}", "{{ZIEL}}"):
            self.assertIn(platzhalter, argumente)
        self.assertIn("-NonInteractive", argumente)

    def test_s818_skript_ersetzt_alle_platzhalter_der_vorlage(self):
        vorlage = set(re.findall(r"\{\{[A-Z]+\}\}", re.sub(r"<!--.*?-->", "", lesen("coaseai-abholen.xml"), flags=re.S)))
        ersetzt = set(re.findall(r"Replace\('(\{\{[A-Z]+\}\})'", lesen("abholen.ps1")))
        self.assertEqual(vorlage, ersetzt)

    def test_s818_skript_prueft_sha256_vor_dem_loeschen(self):
        text = lesen("abholen.ps1")
        pruefen = text.index("-ne $soll")
        self.assertLess(pruefen, text.index("Remove-Item -LiteralPath $alt.FullName"))
        self.assertIn("exit 3   # nichts loeschen", text)
        self.assertIn("Get-FileHash", text)
        self.assertIn(".sha256", text)

    def test_s818_skript_loescht_nur_nach_namensmuster_und_n_aus_konfiguration(self):
        text = lesen("abholen.ps1")
        self.assertIn("firma-[0-9]{8}T[0-9]{6}Z\\.tar\\.gz", text)
        self.assertIn("sicherung_staende", text)
        self.assertIn("$n -lt 1 -or $n -gt 365", text)
        self.assertEqual(text.count("Remove-Item"), 4)  # Skript beim Entfernen, Temp bei Abweichung, altes Archiv, sein sha256

    def test_s818_skript_weigert_ungueltige_eingaben_vor_jeder_wirkung(self):
        text = lesen("abholen.ps1")
        erste_wirkung = text.index("if ($Entfernen)")
        for weigerung in ("distro_ungueltig", "firma_pfad_ungueltig", "ziel_ungueltig", "schalter_widerspruch"):
            self.assertLess(text.index(weigerung + ":"), erste_wirkung)
        self.assertIn("-match '(?i)wsl'", text)  # Ziel nie auf \\wsl$

    def test_s818_skript_probe_in_neuen_probeordner(self):
        text = lesen("abholen.ps1")
        self.assertIn("'probe-'", text)
        self.assertIn("New-Item -ItemType Directory -Path $probeOrdner", text)  # ohne -Force: ein vorhandener Ordner scheitert
        self.assertIn("manifest.pruefsummen", text)
        self.assertIn("probe_ok", text)

    def test_s818_alle_neuen_dateien_vorhanden_ohne_secret_und_pfad(self):
        import sicherung
        for name in DATEIEN:
            self.assertEqual(sicherung.scan((WSL / name).read_bytes()), [], name)
        self.assertIn("coaseai-sicherung.timer", lesen("README.md"))
        self.assertIn("sicherung_staende", lesen("README.md"))
