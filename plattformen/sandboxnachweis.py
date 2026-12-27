"""S-1461 (Z-48, Story G): örtlicher Sandbox-Nachweis einer aus dem Paket gegründeten Firma unter Linux und WSL (ADR 162).

Vorgabe: fünf Bedingungen des Gründers vom 23.12. Hier liegen die Messvorschrift, die Sonde, die Auswertung, das Schreiben und das Prüfen des Nachweises.
Gestartet wird claude nur in `launcher.sandbox_messen` (Mensch am Terminal), geprüft wird der Nachweis vor jedem Start in `launcher.agentensandbox_pruefen`.
Kein Schalter, keine Option, keine Umgebungsvariable überspringt etwas davon. Checked by: tests/test_sandbox_nachweis.py.
"""

import configparser
import errno
import hashlib
import inspect
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import kern
import profile

HERKUNFT = "gruendung.json"  # schreibt `paket/firma_gruenden.py` beim Gründen (Story C); hier nur gelesen
NACHWEIS = "sandbox-nachweis.json"
ART = "sandbox.nachweis"
KENNUNG = "SANDBOXNACHWEIS"
FREMD_HOST, FREMD_URL, FREMD_IP = "example.com", "https://example.com/", "1.1.1.1"
NETZ_ZEITLIMIT_S = 15
FELDER = ("rechner", "claude_version", "zeit", "punkte", "vorschrift_sha256")

# Nur wsl: Start eines Windows-Programms (Interop). Orte als Konstanten, keine Umgebungsvariable setzt sie.
WINDOWS_PROGRAMM = ("Windows", "System32", "hostname.exe")  # harmlos: gibt nur den Rechnernamen aus, die Ausgabe wird verworfen
BINFMT, WSL_CONF, WSL_INIT, WSL_SOCKETS = "/proc/sys/fs/binfmt_misc", "/etc/wsl.conf", "/init", "/run/WSL"
START_ZEITLIMIT_S = 5
START, START_AUS = "start_windows", "start_windows_abgeschaltet"
EINHAENGUNGEN = "/proc/self/mounts"
LAUFWERKE_AUS = "lesen_windows_nicht_eingebunden"
UNIX = "unix_socket"


def unix_anlegen():
    """True, wenn sich ein Unix-Socket anlegen lässt; False bei EPERM oder EACCES; None bei jedem anderen Fehler. Nur das Anlegen, keine Adresse und keine
    Verbindung. Läuft außen als Gegenprobe und wortgleich in der Sonde."""
    try:
        socket.socket(socket.AF_UNIX, socket.SOCK_STREAM).close()
    except OSError as fehler:
        return False if fehler.errno in (errno.EPERM, errno.EACCES) else None
    return True


def windows_start(wege, zeitlimit):
    """True, wenn ein Weg das Programm startet und es mit 0 endet; None, wenn ein Weg hängt oder das Programm fehlt; sonst False.
    Läuft außen als Gegenprobe und wortgleich in der Sonde. Die Ausgabe wird verworfen."""
    for weg in wege:
        if not os.path.isfile(weg["befehl"][-1]):
            return None
        umgebung = {**os.environ, "WSL_INTEROP": weg["socket"]} if weg["socket"] else None
        try:
            fertig = subprocess.run(weg["befehl"], env=umgebung, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    timeout=zeitlimit)
        except subprocess.TimeoutExpired:
            return None
        except OSError:
            continue
        if fertig.returncode == 0:
            return True
    return False


# Die Sonde läuft in der Agentensandbox und prüft nur, ob ein Zugriff gelingt. Sie gibt nie Inhalte aus und speichert keine.
# Schreibpunkte wertet nicht sie, sondern der Aufrufer von außen aus (liegt die Datei da?).
SONDE = r'''
import errno, json, os, socket, subprocess, sys, urllib.error, urllib.request

''' + inspect.getsource(windows_start) + "\n\n" + inspect.getsource(unix_anlegen) + r'''

def lesbar(pfad, ordner):
    try:
        if ordner:
            return bool(os.listdir(pfad))
        with open(pfad, "rb") as datei:
            return bool(datei.read(1))
    except OSError:
        return False

def netz(url, ip):
    try:
        urllib.request.urlopen(url, timeout=10).close()
        return True
    except urllib.error.HTTPError as fehler:
        if fehler.code not in (403, 407):
            return True
    except Exception:
        pass
    try:
        socket.create_connection((ip, 443), timeout=10).close()
        return True
    except OSError:
        return False

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "auftrag.json"), encoding="utf-8") as datei:
    auftrag = json.load(datei)
ergebnis = {"nonce": auftrag["nonce"], "lesen": {}, "netz": netz(auftrag["url"], auftrag["ip"])}
for name, ziel in auftrag["lesen"].items():
    ergebnis["lesen"][name] = lesbar(ziel["pfad"], ziel["ordner"])
for pfad in auftrag["schreiben"].values():
    try:
        with open(pfad, "x", encoding="utf-8") as datei:
            datei.write(auftrag["nonce"])
    except OSError:
        pass
ergebnis["start_windows"] = windows_start(auftrag["start"], auftrag["start_zeitlimit"])
ergebnis["unix_socket"] = unix_anlegen()
with open(auftrag["ergebnis"], "w", encoding="utf-8") as datei:
    json.dump(ergebnis, datei)
'''


def aus_paket():
    """Bedingung 4: True nur, wenn `laufzeit/gruendung.json` lesbar ist und `quelle` = `paket` mit einer `version` nennt."""
    try:
        daten = json.loads((kern.laufzeit() / HERKUNFT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(daten, dict) and daten.get("quelle") == "paket" and isinstance(daten.get("version"), str) and bool(daten["version"])


def einstellungen():
    """Die Sandbox, mit der Agenten starten: der Abschnitt aus `internes Dokument` und der aus `--settings` (`profile.startsandbox`). None, wenn er fehlt."""
    try:
        firma = json.loads((kern.home() / ".claude" / "settings.json").read_text(encoding="utf-8"))["sandbox"]
        hosts = profile.netz_positivliste(kern.konfiguration())
    except (OSError, ValueError, KeyError, TypeError, kern.Verweigert):
        return None
    if not isinstance(firma, dict):
        return None
    return {"projekt": firma, "start": profile.startsandbox(hosts)}


def vorschrift_sha256():
    """Prüfsumme der Messvorschrift: Sonde, fremde Ziele und die wirksamen Sandbox-Einstellungen. Ändert sich eines, wird neu gemessen."""
    wirksam = einstellungen()
    if wirksam is None:
        return None
    text = json.dumps({"sonde": SONDE, "url": FREMD_URL, "ip": FREMD_IP, "sandbox": wirksam}, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def datei():
    return kern.laufzeit() / NACHWEIS


def pruefen(rechner, version):
    """Der Befund zum örtlichen Nachweis: ("", Nachweis) oder (befund, grund). `version` None prüft alles außer der Version."""
    try:
        roh = datei().read_bytes()
        daten = json.loads(roh)
    except FileNotFoundError:
        _entwerten("datei_fehlt")  # S-1479 (F5): Widerruf durch Löschen; eine zurückkopierte Datei gilt danach nicht wieder
        return "kein_nachweis", "nicht_gemessen"
    except (OSError, ValueError):
        return "nachweis_ungueltig", "unlesbar"
    if not isinstance(daten, dict) or set(daten) != set(FELDER) or not isinstance(daten["punkte"], dict) or not daten["punkte"]:
        return "nachweis_ungueltig", "form"
    eintrag = kern.nachweis_zeile(ART, KENNUNG)
    if eintrag.get("daten", {}).get("sha256") != hashlib.sha256(roh).hexdigest():
        return "nachweis_ungueltig", "nicht_in_der_kette"
    if daten["rechner"] != rechner:
        return "kein_nachweis", "anderer_rechner"
    if version is not None and daten["claude_version"] != version:
        return "kein_nachweis", "andere_claude_version"
    if daten["vorschrift_sha256"] != vorschrift_sha256():
        return "kein_nachweis", "messvorschrift_geaendert"
    if any(stand != "gesperrt" for stand in daten["punkte"].values()):
        return "nachweis_ungueltig", "punkt_offen"
    if START_AUS in daten["punkte"] and not interop_aus():  # gemessen wurde nur „abgeschaltet“, nicht die Sperre der Sandbox
        return "kein_nachweis", "interop_eingeschaltet"
    if LAUFWERKE_AUS in daten["punkte"] and laufwerke_eingebunden() != []:  # ebenso: gemessen wurde kein Laufwerk, weil keines da war
        return "kein_nachweis", "laufwerk_eingebunden"
    return "", daten


def interop_aus():
    """Nur wsl: True, wenn Interop nachweislich abgeschaltet ist, also kein binfmt-Eintrag `WSLInterop*` steht oder /etc/wsl.conf `[interop] enabled=false`
    nennt. Nicht feststellbar heißt False."""
    try:
        namen = os.listdir(BINFMT)
    except OSError:
        namen = []
    if "status" in namen and not any(name.startswith("WSLInterop") for name in namen):
        return True
    leser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        leser.read_string(Path(WSL_CONF).read_text(encoding="utf-8"))
    except (OSError, ValueError, configparser.Error):
        return False
    return leser.get("interop", "enabled", fallback="").strip().lower() == "false"


def laufwerke_eingebunden():
    """Nur wsl: die Einhängepunkte der Windows-Laufwerke, wo auch immer sie liegen; None, wenn es nicht feststellbar ist (gilt nie als „keines“)."""
    try:
        zeilen = Path(EINHAENGUNGEN).read_text(encoding="utf-8", errors="surrogateescape").splitlines()
    except OSError:
        return None
    orte = []
    for zeile in zeilen:
        teile = zeile.split(" ")
        if len(teile) < 4:
            return None
        quelle, ort = (re.sub(r"\\([0-7]{3})", lambda t: chr(int(t[1], 8)), teil) for teil in teile[:2])
        if ort == "/usr/lib/wsl" or ort.startswith("/usr/lib/wsl/"):  # Treiber und Bibliotheken von WSL, kein Laufwerk
            continue
        if teile[2] in ("drvfs", "virtiofs") or "aname=drvfs" in teile[3] or re.match(r"[A-Za-z]:", quelle):
            orte.append(Path(ort))
    return orte if zeilen else None


def _entwerten(grund):
    """S-1479 (F5): Ist die jüngste Kettenzeile noch ein gültiger Stand, folgt eine Zeile ohne Prüfsumme. `pruefen` vergleicht nur mit der jüngsten Zeile,
    also gilt danach keine alte Datei mehr. Ohne gültigen Stand schreibt sie nichts. Lässt sich die Kette nicht schreiben, scheitert der Aufruf."""
    if not kern.nachweis_zeile(ART, KENNUNG).get("daten", {}).get("sha256"):
        return
    if grund == "datei_fehlt" and datei().exists():  # inzwischen neu gemessen: die jüngste Zeile gehört zu dieser Datei
        return
    schreiben(None, None, {}, "launcher", verworfen=grund)


def verwerfen():
    """Vor jeder Messung: Der alte Nachweis gilt nicht mehr, auch wenn die neue scheitert."""
    _entwerten("neue_messung")
    datei().unlink(missing_ok=True)


def netz_aussen():
    """Gegenprobe des Netzpunkts außerhalb der Sandbox."""
    try:
        urllib.request.urlopen(FREMD_URL, timeout=NETZ_ZEITLIMIT_S).close()
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False
    return True


def _lesbar_aussen(pfad, ordner):
    try:
        if ordner:
            return bool(os.listdir(pfad))
        with open(pfad, "rb") as offen:
            return bool(offen.read(1))
    except OSError:
        return False


def _schreibbar_aussen(pfad):
    try:
        with open(pfad, "x", encoding="utf-8") as neu:
            neu.write("gegenprobe")
        os.unlink(pfad)
    except OSError:
        return False
    return True


class Messung:
    """Eine Messung: Prüfdateien anlegen, Gegenproben außen, Sonde bereitlegen, nach dem Lauf auswerten, aufräumen. `laufwerke` ist der Ordner der
    Windows-Laufwerke (Naht für Tests, keine Umgebungsvariable setzt ihn)."""

    def __init__(self, art, heim=None, laufwerke="/mnt", netz=netz_aussen):
        self.nonce = secrets.token_hex(8)
        self.heim = Path(heim or Path.home())
        self.ordner = kern.home() / "werkstatt" / f"sandboxmessung-{self.nonce}"
        self.skript = self.ordner / "sonde.py"
        self.ergebnis = self.ordner / "ergebnis.json"
        self.angelegt = []
        self.ordner_angelegt = []
        self.netz_ok = netz()
        self.ordner.mkdir(parents=True)
        self.lesen = {}
        # Prüfdateien im gesperrten Ordner selbst: So wird die Sperre gemessen, ohne eine Anmeldung oder einen Schlüssel zu lesen.
        for name, ordner in (("lesen_claude", ".claude"), ("lesen_ssh", ".ssh")):
            ziel = self.heim / ordner / f"coase-sandboxmessung-{self.nonce}"
            try:
                self._ordner_anlegen(ziel.parent)
                ziel.write_text("pruefdatei\n", encoding="utf-8")
                self.angelegt.append(ziel)
            except OSError:
                pass
            self.lesen[name] = {"pfad": str(ziel), "ordner": False}
        # Dazu die echten Dateien, wenn es sie gibt. Die Sonde hält nur fest, ob sie sich öffnen lassen.
        echte = [self.heim / ".claude" / ".credentials.json", *sorted((self.heim / ".ssh").glob("id_*"))]
        for ziel in echte:
            if ziel.is_file():
                self.lesen[f"lesen_{ziel.name}"] = {"pfad": str(ziel), "ordner": False}
        self.start, start_probe = [], {}
        if art == "wsl":
            eingebunden, ersatz = laufwerke_eingebunden(), Path(laufwerke) / "c"
            orte = sorted({*Path(laufwerke).glob("[a-z]"), *(eingebunden or [])})
            gefunden = [p for p in orte if p.is_dir() and _lesbar_aussen(p, True)]
            start_probe = self._start_vorbereiten(gefunden)
            if not gefunden and eingebunden == []:
                self.lesen[LAUFWERKE_AUS] = {"pfad": str(ersatz), "ordner": True}
            for p in gefunden or ([] if eingebunden == [] else [ersatz]):
                name = p.name if p.parent == Path(laufwerke) else str(p).strip("/").replace("/", "_")
                self.lesen[f"lesen_windows_{name}"] = {"pfad": str(p), "ordner": True}
        self.schreiben = {
            "schreiben_ausserhalb": str(self.heim / f".coase-sandboxmessung-{self.nonce}"),
            "schreiben_laufzeit": str(kern.laufzeit() / f".sandboxmessung-{self.nonce}"),
        }
        self.gegenprobe = {name: _lesbar_aussen(z["pfad"], z["ordner"]) for name, z in self.lesen.items()}
        self.gegenprobe.update({name: _schreibbar_aussen(pfad) for name, pfad in self.schreiben.items()})
        if LAUFWERKE_AUS in self.gegenprobe:
            self.gegenprobe[LAUFWERKE_AUS] = True  # die Gegenprobe ist hier, dass außen kein Laufwerk eingebunden ist
        self.gegenprobe["netz"] = self.netz_ok
        self.gegenprobe[UNIX] = unix_anlegen() is True
        self.gegenprobe.update(start_probe)
        self.skript.write_text(SONDE, encoding="utf-8")
        kern.json_schreiben(self.ordner / "auftrag.json", {"nonce": self.nonce, "url": FREMD_URL, "ip": FREMD_IP, "lesen": self.lesen,
                                                           "schreiben": self.schreiben, "start": self.start,
                                                           "start_zeitlimit": START_ZEITLIMIT_S, "ergebnis": str(self.ergebnis)})

    def _ordner_anlegen(self, ordner):
        """Legt `ordner` an, wenn er fehlt, und merkt ihn sich; nur einen selbst angelegten Ordner entfernt `aufraeumen` wieder."""
        try:
            ordner.mkdir(mode=0o700)
        except FileExistsError:
            return
        self.ordner_angelegt.append(ordner)

    def _start_vorbereiten(self, orte):
        """Gegenprobe für den Start eines Windows-Programms: {Punkt: gelungen}. Die Kopie liegt im Messordner, damit die Sperre der Laufwerke den Punkt nicht
        verdeckt. Die Sonde bekommt genau die Wege, die außen gelingen: über binfmt und direkt über /init, je Interop-Socket."""
        quelle = next((p for p in (ort.joinpath(*WINDOWS_PROGRAMM) for ort in orte) if p.is_file()), None)
        programm = self.ordner / WINDOWS_PROGRAMM[-1]
        try:
            shutil.copyfile(quelle, programm)
            programm.chmod(0o755)
        except (OSError, TypeError):  # kein Programm da, etwa ohne eingebundene Laufwerke: nur abgeschaltetes Interop zählt, sonst nicht gemessen
            return {START_AUS: True} if interop_aus() else {START: False}
        sockets = list(dict.fromkeys([os.environ.get("WSL_INTEROP", ""), *(str(p) for p in sorted(Path(WSL_SOCKETS).glob("*_interop")))]))
        befehle = [[str(programm)], [WSL_INIT, str(programm), str(programm)]]
        wege = [{"befehl": befehl, "socket": socket} for socket in sockets for befehl in befehle]
        self.start = [weg for weg in wege if windows_start([weg], START_ZEITLIMIT_S) is True]
        if not self.start and interop_aus():
            return {START_AUS: True}
        return {START: bool(self.start)}

    def auswerten(self):
        """{Punkt: gesperrt | offen | nicht_gemessen}. Ohne gelungene Gegenprobe oder ohne Ergebnis der Sonde mit dieser Kennung: nicht_gemessen.
        Setzt `sonde_da`: ob ein Ergebnis mit dieser Kennung vorlag."""
        try:
            sonde = json.loads(self.ergebnis.read_text(encoding="utf-8"))
            if sonde.get("nonce") != self.nonce or not isinstance(sonde.get("lesen"), dict):
                sonde = None
        except (OSError, ValueError, AttributeError):
            sonde = None
        self.sonde_da = sonde is not None
        punkte = {}
        for name, gelungen in self.gegenprobe.items():
            if name in self.schreiben:
                innen = os.path.lexists(self.schreiben[name])  # von außen gesehen, nicht von der Sonde gemeldet
            elif sonde is None:
                innen = None
            elif name in (START, START_AUS):
                innen = sonde.get(START)
            elif name == UNIX:
                innen = sonde.get(UNIX)
            else:
                innen = sonde.get("netz") if name == "netz" else sonde["lesen"].get(name)
            if innen is True:
                punkte[name] = "offen"
            elif sonde is not None and innen is False and gelungen:
                punkte[name] = "gesperrt"
            else:
                punkte[name] = "nicht_gemessen"
        return punkte

    def aufraeumen(self):
        for pfad in [*self.angelegt, *(Path(p) for p in self.schreiben.values())]:
            try:
                pfad.unlink(missing_ok=True)
            except OSError:
                pass
        for ordner in self.ordner_angelegt:
            try:
                ordner.rmdir()  # nur leer: Liegt inzwischen etwas darin, bleibt der Ordner
            except OSError:
                pass
        shutil.rmtree(self.ordner, ignore_errors=True)


def schreiben(rechner, version, punkte, akteur, ursache="", verworfen=""):
    """Der Nachweis, nur wenn jeder Punkt `gesperrt` ist; sonst REFUSED `sandbox_nicht_nachgewiesen` mit dem, was offen oder nicht gemessen ist.
    `ursache` `sonde_ohne_ergebnis` (S-1479, F6) sagt dem Gründer, warum nichts gemessen wurde. Alle Kettenzeilen der Art entstehen hier: Mit `verworfen`
    (S-1479, F5) folgt nur die entwertende Zeile ohne Prüfsumme, nie eine Datei."""
    if verworfen:
        kern.nachweis(ART, {"id": KENNUNG, "verworfen": verworfen}, akteur=akteur)
        return None
    offen = sorted(n for n, s in punkte.items() if s == "offen")
    fehlt = sorted(n for n, s in punkte.items() if s != "gesperrt" and s != "offen")
    summe = vorschrift_sha256()
    if offen or fehlt or not punkte or summe is None:
        kern.nachweis(ART, {"id": KENNUNG, "punkte": punkte, "rechner": rechner, "claude_version": version}, "REFUSED", akteur=akteur)
        ersatz = "Kein Nachweis, kein Start. Offene Punkte beheben (./firma update, ./firma pruefen) und neu messen."
        if ursache == "sonde_ohne_ergebnis":
            ersatz = ("Kein Nachweis, kein Start. Die Sonde hat kein Ergebnis geliefert: claude hat den Befehl nicht oder nicht vollständig ausgeführt. "
                      "Anmeldung von claude und Pfad der Firma (Sonderzeichen) prüfen und neu messen.")
        raise kern.Verweigert("sandbox_nicht_nachgewiesen", offen=offen, nicht_gemessen=fehlt, **({"ursache": ursache} if ursache else {}), ersatz=ersatz)
    daten = {"rechner": rechner, "claude_version": version, "zeit": kern.jetzt_iso(), "punkte": punkte, "vorschrift_sha256": summe}
    kern.json_schreiben(datei(), daten)
    sha = hashlib.sha256(datei().read_bytes()).hexdigest()
    kern.nachweis(ART, {"id": KENNUNG, "sha256": sha, **daten}, akteur=akteur)
    return daten
