"""P10 Launcher: einziger Startpfad für Agentenläufe.

Prüft Identität, STOP, Tiefe, Sperre und Budget, startet `claude -p` mit sauberer Umgebung, schreibt den Run-Record und bucht.
Für laufende Läufe liegt `laufzeit/laeufe/<run>/prozess.json`: PIDs für den Kill-Switch und die Budgetreservierung, damit parallele Läufe den Rest nicht überziehen.
"""
import ctypes
import errno
import functools
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import struct
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ausfuehrbarkeit
import buchung
import bus
import controlling
import detail
import fristuhr
import handlung_weg
import kern
import profile
import rahmen
import sandboxnachweis
import sicherung

MAX_TIEFE = 3
# Eintrag 052 (E2, Mandat des Architekten 0.4): Der Architekt läuft nur auf einem dieser Wege, nie über den Takt.
WEGE_ARCHITEKT = ("gruender", "stab")
ARCHITEKT_LAEUFE_JE_AUFTRAG = 3  # wie `retry` im Rahmen des Stabs: höchstens 3 je Auftragskette
REFERENZ = re.compile(r"A-[0-9]{1,9}")
TOEPFE = ("betrieb", "weiterentwicklung", "steuerung")
UMGEBUNG = ("HOME", "PATH", "USER", "LANG", "TMPDIR")
UMGEBUNG_WINDOWS = ("USERPROFILE", "APPDATA", "LOCALAPPDATA", "SYSTEMROOT", "TEMP")
# U17r (k2): Darstellung der Stab-Sitzung wie im Terminal des Gründers: Terminaltyp, Farbtiefe, Sprache und Fenstergröße, nur für `interaktiv` des Stabs.
# NO_COLOR und FORCE_COLOR stehen bewusst nicht darin: Der Launcher setzt sie nie und reicht sie nicht weiter. Läufe (`lauf`) bekommen nichts davon.
DARSTELLUNG = ("TERM", "COLORTERM", "LANG", "COLUMNS", "LINES")
DARSTELLUNG_LC = re.compile(r"LC_[A-Z]+")
# Was nicht in `draft` oder aktiv steht, startet nicht. `draft` trägt heute jeder Agent im Modell (model/README.md).
LAUFFAEHIG = ("aktiv", "active", "draft")
TIMEOUT_STANDARD_S = 3600
PROBE_TIMEOUT_S = 120
PROBE_DECKEL_USD = 0.5  # Gemessen: Der erste Schritt kostet mit dem größten Modell rund 0,18 USD Listenpreis. Ein kleinerer Deckel meldete ein erreichbares Modell als Fehler.
KONTINGENT_PAUSE_MIN = 30
KONTINGENT_FEHLERFELD = re.compile(r"rate[ _-]?limit|usage[ _-]?limit|hit your [a-z ]*limit", re.IGNORECASE)
# Der freie Text eines gescheiterten Laufs kann jedes Wort enthalten, etwa beim Bau eines Rate-Limiters. Darum nur kurze Meldungen in genau dieser Form.
KONTINGENT_MELDUNG = re.compile(r"^\s*(claude ai )?(usage|session|weekly) limit reached|you'?ve hit your [a-z -]*limit|^\s*limit reached", re.IGNORECASE)
KURZTEXT = 200  # Länge, bis zu der ein Ergebnistext als Meldung von Claude Code gilt und nicht als freier Text des Agenten
# Block 5 von 0.13.0 (Lücke g): Ursache eines Fehllaufs. Wie beim Kontingent nur kurze Meldungen, die so beginnen.
AUTH_MELDUNG = re.compile(r"^\s*(failed to authenticate|api error:? *40[13]\b)", re.IGNORECASE)
API_5XX_MELDUNG = re.compile(r"^\s*api error:? *5[0-9][0-9]\b", re.IGNORECASE)
SUBTYPE = re.compile(r"[a-z][a-z0-9_]{0,39}")  # `subtype` ist fremde Ausgabe; nur diese Form kommt in Antwort und Kette
# Infrastruktur statt Sache: Solche Läufe zählt der Takt nicht als Weckversuch (takt._gelaufen).
URSACHEN_INFRA = ("auth", "kontingent", "api_5xx", "unlesbar", "abgebrochen", "start")


PFAD_STANDARD = "/usr/local/bin:/usr/bin:/bin"  # S-811: PATH ohne Login-Shell (`env -i HOME=… ./firma`, `wsl -- ./firma`), wenn keiner gesetzt ist
LOKALES_BIN = (".local", "bin")  # S-811: dort legt der Installer claude ab


def pfad_mit_lokalem_bin(pfad, home):
    """S-811 (F-222:k1): `pfad` mit `<HOME>/.local/bin` am Ende, damit claude auch ohne Login-Shell gefunden wird. Nur hinten (nie ein bwrap oder socat
    davor), nur bei absolutem HOME, nur wenn der Ordner besteht, nur einmal; ein leerer oder fehlender PATH wird `PFAD_STANDARD`."""
    pfad = pfad if pfad else PFAD_STANDARD
    if not home or not os.path.isabs(home):
        return pfad
    lokal = os.path.join(home, *LOKALES_BIN)
    if not os.path.isdir(lokal) or lokal in pfad.split(os.pathsep):
        return pfad
    return pfad + os.pathsep + lokal


def saubere_umgebung(agent, run, instanz, tiefe):
    """Nur das Nötige: nie ANTHROPIC_*, CLAUDECODE, CLAUDE_CODE_*."""
    namen = UMGEBUNG + (UMGEBUNG_WINDOWS if os.name == "nt" else ())
    umgebung = {name: os.environ[name] for name in namen if name in os.environ}
    umgebung["PATH"] = pfad_mit_lokalem_bin(umgebung.get("PATH", ""), umgebung.get("HOME", ""))
    umgebung.update(COASE_HOME=str(kern.home()), COASE_AGENT=agent, COASE_RUN=run, COASE_INSTANZ=instanz, COASE_TIEFE=str(tiefe))
    umgebung.update(profile.AUTOUPDATE_AUS)  # U7bb: Auto-Update aus, in jedem Lauf und jeder Sitzung
    if os.environ.get("COASE_MODELL_ERSATZ"):
        umgebung["COASE_MODELL_ERSATZ"] = os.environ["COASE_MODELL_ERSATZ"]
    return umgebung


def darstellung():
    """U17r (k2): {Name: Wert} der Darstellungsvariablen aus der Umgebung des Gründers (`DARSTELLUNG`, `LC_*`), nur die gesetzten. Für die Stab-Sitzung in
    `interaktiv`; nie NO_COLOR, nie FORCE_COLOR."""
    return {name: wert for name, wert in os.environ.items() if name in DARSTELLUNG or DARSTELLUNG_LC.fullmatch(name)}


def _lauf_ordner(run):
    return kern.laufzeit() / "laeufe" / run


# --- Prozesse -------------------------------------------------------------

# Startzeit ohne das setuid-Programm `ps`: Unter Seatbelt startet macOS kein setuid-Programm, und jeder Lauf in der Sandbox des Prüflaufs endete damit
# in interner_fehler:PermissionError (Eintrag 052, Richtung Gruender 2026-11-11: „Behebung von ps noch in 0.11.0 einbauen“; OFFEN e052-1).
PROC_PIDTBSDINFO = 3     # <sys/proc_info.h>
BSDINFO_GROESSE = 136    # sizeof(struct proc_bsdinfo); pbi_start_tvsec und pbi_start_tvusec stehen am Ende, ab Byte 120
PROC_PIDT_SHORTBSDINFO = 13   # sizeof(struct proc_bsdshortinfo) = 64, pbsi_uid ab Byte 36
MIT_ZOMBIES = 1          # Argument findzomb: Wie `ps` findet die Abfrage auch einen Zombie, sonst eskalierte der Kill-Switch nicht mehr zu SIGKILL.
ESRCH = 3
LSTART = "%a %b %e %H:%M:%S %Y"   # Ausgabe von `ps -o lstart=` mit LC_ALL=C (strftime %c); so stehen Einträge von vor 0.11.0 in prozess.json
# U4a (Umzug WSL): Kennung des Systemstarts unter Linux. Die Ticks in `proc:` beginnen nach einem Neustart (etwa `wsl --shutdown`) neu, eine PID mit
# zufällig gleichen Ticks gälte sonst als derselbe Prozess, und `aufraeumen` beendete eine fremde Gruppe.
BOOT_ID = "/proc/sys/kernel/random/boot_id"
BOOT_ID_FORM = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


@functools.lru_cache(maxsize=1)
def _proc_pidinfo():
    """`proc_pidinfo` aus libSystem (macOS), None ohne."""
    try:
        funktion = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True).proc_pidinfo
    except (OSError, AttributeError):
        return None
    funktion.restype, funktion.argtypes = ctypes.c_int, [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
    return funktion


def _start_macos(pid):
    """`bsd:<Sekunden>.<Mikrosekunden>` oder None, auch für einen Zombie. None nur, wenn es den Prozess nicht gibt (ESRCH) oder er einem anderen Benutzer gehört:
    Läufe gehören immer dem Benutzer der Firma, eine solche PID ist wiederverwendet. Jeder andere Fehler bricht ab wie früher `ps` (fail-closed), statt einen
    lebenden Lauf als tot abzuräumen."""
    puffer = ctypes.create_string_buffer(BSDINFO_GROESSE)
    if _proc_pidinfo()(int(pid), PROC_PIDTBSDINFO, MIT_ZOMBIES, puffer, BSDINFO_GROESSE) == BSDINFO_GROESSE:
        sekunden, mikro = struct.unpack_from("=QQ", puffer.raw, 120)
        return f"bsd:{sekunden}.{mikro:06d}"
    fehler = ctypes.get_errno()
    if fehler == ESRCH or int(pid) <= 0:
        return None
    kurz = ctypes.create_string_buffer(64)
    if _proc_pidinfo()(int(pid), PROC_PIDT_SHORTBSDINFO, MIT_ZOMBIES, kurz, 64) == 64:
        if struct.unpack_from("=I", kurz.raw, 36)[0] != os.getuid():
            return None
    elif ctypes.get_errno() == ESRCH:
        return None
    raise PermissionError(fehler, "Startzeit des Prozesses nicht lesbar", str(pid))


def _proc_eigentuemer(pid):
    """U4a: Benutzer, dem /proc/<pid> gehört. Naht für Tests (`mock.patch.object(launcher, "_proc_eigentuemer", …)`)."""
    return os.stat(f"/proc/{int(pid)}").st_uid


def _gibt_es_nicht(fehler):
    """U4a: Nur „gibt es nicht“ ergibt None, nach Typ oder errno. Ein FileNotFoundError mit nur einem Argument hat `errno is None`."""
    return isinstance(fehler, (FileNotFoundError, ProcessLookupError)) or fehler.errno in (errno.ENOENT, errno.ESRCH)


def _start_linux(pid):
    """`proc:<Ticks seit dem Systemstart>` aus /proc/<pid>/stat (Feld 22), oder None. U4a: fail-closed wie `_start_macos`, in dieser Reihenfolge:
    1. Eigentümer von /proc/<pid> (`_proc_eigentuemer`). Gibt es den Prozess nicht (FileNotFoundError, ProcessLookupError, errno ENOENT oder ESRCH): None.
       Jeder andere Fehler: PermissionError.
    2. Gehört er einem anderen Benutzer: None. Läufe gehören immer dem Benutzer der Firma, eine solche PID ist wiederverwendet. Die Prüfung kommt vor dem
       Lesen von `stat`, das bei `hidepid=1` für fremde Prozesse nicht lesbar ist.
    3. /proc/<pid>/stat lesen, Einordnung der Fehler wie in Schritt 1.
    4. Zerlegen; passt der Inhalt nicht: PermissionError (EIO) statt None, sonst räumte `aufraeumen` einen lebenden Lauf als tot ab."""
    try:
        uid = _proc_eigentuemer(pid)
    except OSError as fehler:
        if _gibt_es_nicht(fehler):
            return None
        raise PermissionError(fehler.errno or errno.EACCES, "Eigentümer des Prozesses nicht lesbar", str(pid)) from fehler
    if uid != os.getuid():
        return None
    try:
        # Endet der Prozess zwischen Schritt 1 und hier, kommt ENOENT/ESRCH und damit None: Das ist richtig, er läuft nicht mehr.
        text = Path(f"/proc/{int(pid)}/stat").read_text(encoding="utf-8", errors="replace")
    except OSError as fehler:
        if _gibt_es_nicht(fehler):
            return None
        raise PermissionError(fehler.errno or errno.EACCES, "Startzeit des Prozesses nicht lesbar", str(pid)) from fehler
    felder = text[text.rfind(")") + 2:].split()   # Der Name in Klammern kann Leerzeichen enthalten; danach folgen die Felder ab 3.
    if len(felder) > 19 and felder[19].isdigit():
        return f"proc:{felder[19]}"
    raise PermissionError(errno.EIO, "Startzeit des Prozesses nicht zerlegbar", str(pid))


def boot_id():
    """U4a: Kennung des Systemstarts unter Linux und WSL, sonst None. Windows und macOS lesen nichts. Unlesbar oder nicht in der Form `BOOT_ID_FORM`:
    PermissionError (fail-closed). Eine unbekannte Plattform: die Weigerung `betriebsart_unbekannt` aus `kern.betriebsart`. Kein Cache."""
    if os.name == "nt":
        return None
    if kern.betriebsart() == "macos":
        return None
    pfad = BOOT_ID  # beim Aufruf gelesen, damit Tests die Konstante ersetzen können
    try:
        with open(pfad, encoding="ascii", errors="replace") as datei:
            text = datei.read().strip()
    except OSError as fehler:
        raise PermissionError(errno.EACCES, "Boot-ID nicht lesbar", pfad) from fehler
    if not BOOT_ID_FORM.fullmatch(text):
        raise PermissionError(errno.EACCES, "Boot-ID nicht lesbar", pfad)
    return text


def _boot_passt(eintrag):
    """U4a: Stammt der Eintrag aus diesem Systemstart? Ohne Feld `boot_id` wie bisher (Restlücke U4b, OFFEN umzug-u4b), ohne `boot_id()` zu rufen.
    Mit Feld wird immer gelesen; eine unlesbare Boot-ID bricht mit PermissionError ab und meldet nie „tot“. Auf dem Mac (None) gilt ein Eintrag mit Feld als tot."""
    return "boot_id" not in eintrag or eintrag["boot_id"] == boot_id()


def prozess_start(pid):
    """Startzeit des Prozesses, None wenn er nicht läuft. Der Vergleich schützt vor wiederverwendeten PIDs. Ohne setuid-Programm: macOS über libproc,
    Linux über /proc; nur auf anderen Systemen bleibt `ps`."""
    if not pid:
        return None
    if os.name == "nt":
        ausgabe = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True, text=True).stdout
        return "laeuft" if f'"{pid}"' in ausgabe else None
    if sys.platform == "darwin" and _proc_pidinfo() is not None:
        return _start_macos(pid)
    if sys.platform.startswith("linux") and Path("/proc/self/stat").exists():
        return _start_linux(pid)
    ausgabe = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"}).stdout
    return ausgabe.strip() or None


def _als_lstart(start, versatz=0):
    """Dieselbe Startzeit im Format von `ps -o lstart=`; None, wenn sie sich nicht umrechnen lässt. `versatz` in Sekunden (Linux: procps rundet die Bootzeit
    nicht überall gleich)."""
    try:
        if start.startswith("bsd:"):
            sekunden = int(start[4:].split(".")[0])
        elif start.startswith("proc:"):
            boot = next(int(z.split()[1]) for z in Path("/proc/stat").read_text(encoding="utf-8").splitlines() if z.startswith("btime "))
            sekunden = boot + int(start[5:]) // os.sysconf("SC_CLK_TCK")
        else:
            return None
        return time.strftime(LSTART, time.localtime(sekunden + versatz))
    except (OSError, ValueError, StopIteration, IndexError):
        return None


def startzeit(pid):
    """Für prozess.json: (Feld im Format von `ps`, genaues Feld). Das erste Feld lesen auch Prozesse mit dem Code von vor 0.11.0, die über ein Update
    weiterlaufen (etwa `./firma takt --dauer`); sonst hielten sie jeden neuen Lauf für verwaist und räumten ihn ab. Verglichen wird mit dem genauen Feld."""
    genau = prozess_start(pid)
    return (_als_lstart(genau) or genau) if genau else None, genau


def start_gleich(pid, gespeichert, genau=None):
    """Läuft der Prozess noch mit der gespeicherten Startzeit? Mit genauem Feld zählt nur dieses. Ein Eintrag von vor 0.11.0 hat nur das Format von `ps`;
    so bleibt ein Lauf, der über ein Update läuft, für Kill-Switch und Sperren erkennbar."""
    jetzt = prozess_start(pid)
    if jetzt is None:
        return False
    if genau:
        return jetzt == genau
    if not gespeichert:
        return False
    if jetzt == gespeichert:
        return True
    versaetze = (0, -1, 1) if jetzt.startswith("proc:") else (0,)
    return any(_als_lstart(jetzt, v) == gespeichert for v in versaetze)


def _beenden(pid, hart=False):
    """Beendet den Prozess samt seiner Gruppe (Claude startet die MCP-Server als Kinder)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        else:
            os.killpg(pid, signal.SIGKILL if hart else signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass


def aktive_laeufe():
    """Alle Läufe mit prozess.json, auch verwaiste. `aufraeumen()` entfernt die verwaisten."""
    ordner = kern.laufzeit() / "laeufe"
    laeufe = []
    for datei in sorted(ordner.glob("*/prozess.json")) if ordner.exists() else []:
        try:
            laeufe.append(json.loads(datei.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return laeufe


def _kind_lebt(lauf):
    # U4a: die Boot-ID zuerst; bei fremdem Systemstart wird die PID gar nicht erst nachgeschlagen.
    return _boot_passt(lauf) and start_gleich(lauf.get("kind_pid"), lauf.get("kind_start"), lauf.get("kind_start_genau"))


def _launcher_lebt(lauf):
    return _boot_passt(lauf) and start_gleich(lauf.get("launcher_pid"), lauf.get("launcher_start"), lauf.get("launcher_start_genau"))


def _kind_beenden(lauf, hart=False):
    if _kind_lebt(lauf):
        _beenden(lauf["kind_pid"], hart)


def eigene_beenden():
    """Block 5: Beim geordneten Ende des Takts (SIGTERM von launchd, Strg-C) die Kinder der Läufe dieses Prozesses beenden, ohne STOP. Ihre Threads
    lesen danach das Ergebnis und buchen wie beim Kill-Switch (Ursache `abgebrochen`). Ein Lauf, dessen Kind noch nicht gestartet ist, läuft weiter."""
    beendet = []
    for lauf in aktive_laeufe():
        if lauf.get("launcher_pid") == os.getpid() and lauf.get("kind_pid"):
            _kind_beenden(lauf)
            beendet.append(lauf["run"])
    return beendet


def _ohne_meldung(funktion):
    """S-647: Hauswirtschaft ist nicht die Entscheidung unter der Vollmacht. Sie läuft oft vor deren Vorprüfungen (`einspielen`) und löst darum keine Nachricht an
    den Gründer aus; die Grundlage steht weiter am Nachweis. Checked by: tests/test_vollmacht_zeilen.py (Stand)."""
    @functools.wraps(funktion)
    def aufruf():
        k = kern.kontext_oder_none()
        if k is None or k.get("meldung") is None:
            return funktion()
        with kern.im_kontext({**k, "meldung": None}):  # danach gilt wieder der Kontext von vorher mit seinem Merker
            return funktion()

    return aufruf


@_ohne_meldung
def aufraeumen():
    """Räumt Läufe ab, deren Launcher gestorben ist (Absturz, Neustart). Die Kosten sind unbekannt, also wird der Deckel gebucht: Budgetgrenzen sind unbrechbar."""
    entfernt = []
    for lauf in aktive_laeufe():
        if _launcher_lebt(lauf):
            continue
        ordner = _lauf_ordner(lauf["run"])
        try:
            (ordner / "prozess.json").unlink()
        except FileNotFoundError:
            continue  # Ein anderer Prozess war schneller.
        _kind_beenden(lauf, hart=True)
        (ordner / "mcp.json").unlink(missing_ok=True)
        ergebnis = {"is_error": True, "subtype": "verwaist", "total_cost_usd": lauf["max_usd"], "kosten_geschaetzt": True}
        kern.json_schreiben(ordner / "ergebnis.json", ergebnis)
        buchung.lauf_buchen(lauf["run"], lauf["agent"], lauf["instanz"], lauf["modell"], ergebnis, story=lauf["story"], kette=lauf["kette"], topf=lauf["topf"],
                            org_version=lauf["org_version"], start=lauf["start"], art=str(lauf.get("art") or ""), modell_grund=str(lauf.get("modell_grund") or ""),  # 0.15.0: ohne `art` vor 0.15.0 geschrieben
                            ausloeser_code=str(lauf.get("ausloeser_code") or "") or "verwaist.alt")  # S-1032 (h): Lauf vor dem Einspielen gestartet
        kern.sperre_loesen(lauf["agent"], lauf["gegenstand"])
        kern.nachweis("launcher.lauf_verwaist", {"run": lauf["run"], "agent": lauf["agent"], "kosten_usd": lauf["max_usd"]}, akteur=lauf["agent"])
        _infra_nachtrag(lauf["run"])  # S-467 (Nachbesserung): ohne Ergebnis keine Verweigerung, also die gewöhnliche Rückgabe
        entfernt.append(lauf["run"])
    sitzungen_aufraeumen()  # Nachprüfung 0.14.0, R4-5: im Takt, im Safe State und beim Kill-Switch auch die abgerissenen Sitzungsmarken
    return entfernt


# --- Sitzungsmarken (`./firma stab`, `./firma architekt`) -------------------
# Nachprüfung 0.14.0, R4-5: Schließt Gruender das Fenster, endet die CLI ohne `finally`, und die Marke bleibt liegen. Eine Marke, deren Launcher nicht mehr lebt,
# deren Startzeit nicht passt (wiedervergebene PID) oder die keine Startzeit trägt (vor der Nachprüfung geschrieben), ist abgerissen: Sie sperrt nichts, weder
# das Update (R4-1) noch den Weg des Architekten (`dauerauftrag._firma_prozess`), und wird beim nächsten Start einer Sitzung oder im Takt mit Eintrag geräumt.
# Checked by: `sitzung_lebt`, `offene_sitzungen`, `sitzungen_aufraeumen`; tests/test_launcher_sitzung.py (Sitzungsmarken, UpdateMitOffenerSitzung).

def sitzung_lebt(marke):
    """Lebt der Launcher der Sitzung noch, mit der Startzeit aus der Marke? Ohne Startzeit nein."""
    if not isinstance(marke, dict) or isinstance(marke.get("launcher_pid"), bool) or not isinstance(marke.get("launcher_pid"), int):
        return False
    return start_gleich(marke["launcher_pid"], marke.get("launcher_start"), marke.get("launcher_start_genau"))


OVERLAY_ENDUNG = ".settings.json"  # U17f: Overlay der Stab-Sitzung neben ihrer Marke, `<sitzung>.settings.json`; keine Marke
MCP_ENDUNG = ".mcp.json"  # U17w: MCP-Datei der vollen Stab-Sitzung neben ihrer Marke, `<sitzung>.mcp.json`; keine Marke
NEBENDATEIEN = (OVERLAY_ENDUNG, MCP_ENDUNG)


def _overlay_pfad(sitzung):
    """U17f (k1): Ort des Overlays für `claude --settings` der Sitzung."""
    return kern.laufzeit() / "sitzungen_aktiv" / f"{sitzung}{OVERLAY_ENDUNG}"


def _mcp_pfad(sitzung):
    """U17w (k1): Ort der MCP-Datei für `claude --mcp-config` der vollen Stab-Sitzung, neben dem Overlay."""
    return kern.laufzeit() / "sitzungen_aktiv" / f"{sitzung}{MCP_ENDUNG}"


def _marken():
    """[(Datei, Inhalt)] aller Marken unter `laufzeit/sitzungen_aktiv/`; ein unlesbarer Inhalt als None. U17f: Ein Overlay (`*.settings.json`) ist keine Marke,
    U17w: die MCP-Datei (`*.mcp.json`) auch nicht."""
    ordner = kern.laufzeit() / "sitzungen_aktiv"
    marken = []
    for datei in sorted(ordner.glob("*.json")) if ordner.exists() else []:
        if datei.name.endswith(NEBENDATEIEN):
            continue
        try:
            marken.append((datei, json.loads(datei.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            marken.append((datei, None))
    return marken


def offene_sitzungen():
    """Sitzungen mit lebendem Launcher: [{sitzung, agent}]. Abgerissene zählen nicht."""
    return [{"sitzung": datei.stem, "agent": str(daten.get("agent") or "")} for datei, daten in _marken() if sitzung_lebt(daten)]


def sitzungen_aufraeumen():
    """Entfernt abgerissene Marken, je Marke ein Eintrag `launcher.sitzung_abgerissen` unter `launcher`. Liefert die Kennungen der Sitzungen.
    U17f: mit der Marke auch ihr Overlay; ein Overlay ohne Marke wird ohne Eintrag entfernt (es gibt keine Sitzung mehr, der es gälte).
    U17w: ebenso die MCP-Datei der vollen Stab-Sitzung."""
    entfernt = []
    for datei, daten in _marken():
        if sitzung_lebt(daten):
            continue
        try:
            datei.unlink()
        except FileNotFoundError:
            continue  # Ein anderer Prozess war schneller.
        _overlay_pfad(datei.stem).unlink(missing_ok=True)
        _mcp_pfad(datei.stem).unlink(missing_ok=True)
        agent = str((daten or {}).get("agent") or "") if isinstance(daten, dict) else ""
        kern.nachweis("launcher.sitzung_abgerissen", {"sitzung": datei.stem, "agent": agent if kern.KENNUNG_FORM.fullmatch(agent) else ""}, akteur="launcher")
        entfernt.append(datei.stem)
    ordner = kern.laufzeit() / "sitzungen_aktiv"
    for endung in NEBENDATEIEN:
        for neben in sorted(ordner.glob(f"*{endung}")) if ordner.exists() else []:
            if not (ordner / (neben.name[:-len(endung)] + ".json")).exists():
                neben.unlink(missing_ok=True)
    return entfernt


# --- Prüfungen ------------------------------------------------------------

STARTER_PLATTFORM = ("takt", "sitzung")


def _aufrufer_pruefen(m):
    """Der Guard sperrt `firma lauf` schon vorher. Diese Prüfung gilt auch, wenn der Launcher anders aufgerufen wird.
    Das Startrecht ist ausdrücklich (0.14.0), es gibt keinen Rückfall auf den Stab: Starten dürfen der Takt und die Sitzung als Plattformprozesse, der Mensch an
    der CLI (Beleg `tty`) und ein Agent, dessen Profil starten darf. Hat ein Agent Takt oder Sitzung aufgerufen (`fuer`), zählt sein Profil."""
    kern.mensch_am_terminal()
    k = kern.kontext()
    if k["art_akteur"] == "mensch":
        return
    kennung = k["agent"]
    if k["art_akteur"] == "plattform":
        if kennung not in STARTER_PLATTFORM:
            raise kern.Verweigert("start_nicht_erlaubt", aufrufer=kennung)
        if not k["fuer"] or k["fuer"].startswith("mensch:"):
            return
        kennung = k["fuer"]
    wer = kern.agent(kennung, m)
    name = kern.profil_von(wer, m)
    if name not in profile.PROFILE or not profile.darf_starten(name):
        raise kern.Verweigert("start_nicht_erlaubt", aufrufer=wer["id"])
    if kern.ist_architekt(wer["id"]) and os.environ.get("COASE_RUN"):
        raise kern.Verweigert("start_nicht_erlaubt", aufrufer=wer["id"])  # Mandat 0.4: Im Lauf startet der Architekt nichts, in der Session mit Gruender schon.


def _auftrag_kern(text):
    """Vergleichsform eines Auftrags: bereinigt wie über die CLI (`_texte_bereinigen`) und den MCP-Weg (`mcp_stdio._saeubern`), Leerraum zusammengefasst."""
    return " ".join(sicherung.bereinigen(text or "").split())


def _architekt_weg(agent, auftrag, weg, referenz, mensch):
    """Eintrag 052: Auf welchem Weg der Architekt beauftragt wird. None für jeden anderen Agenten. Liefert {weg, referenz, auftraggeber, auftrag, auftrag_sha256};
    beim Weg stab ist `auftrag` der Text der erteilten Freigabe (B-K7), ein mitgegebener Auftrag muss ihm gleichen."""
    if not kern.ist_architekt(agent):
        if weg or referenz or mensch:
            raise kern.Verweigert("weg_nur_fuer_architekt")
        return None
    if weg not in WEGE_ARCHITEKT:
        raise kern.Verweigert("weg_fehlt", erlaubt=list(WEGE_ARCHITEKT))
    if weg == "gruender":
        kern.mensch_pruefen(mensch or "")
        if mensch != "gruender":
            raise kern.Verweigert("nur_gruender")
        if referenz:
            raise kern.Verweigert("referenz_nur_bei_weg_stab")
        kern.pflicht(auftrag=auftrag)
        auftraggeber = "mensch:gruender"
    else:
        if not kern.ist_stab(kern.kontext()["agent"]):  # nur der Stab selbst; Takt, Sitzung und der Mensch an der CLI starten den Architekten so nicht
            raise kern.Verweigert("weg_stab_nur_stab")
        if mensch:
            raise kern.Verweigert("mensch_nur_bei_weg_gruender")
        if not REFERENZ.fullmatch(referenz or ""):
            raise kern.Verweigert("referenz_fehlt")
        with kern.lesen() as db:
            zeile = db.execute("SELECT art, status, mensch, gegenstand FROM freigaben WHERE id = ?", (referenz,)).fetchone()
        if zeile is None:
            raise kern.Verweigert("referenz_unbekannt", referenz=referenz)
        if zeile["art"] != "architekt":
            raise kern.Verweigert("referenz_falsche_art", art=zeile["art"])
        if zeile["status"] != "erteilt":
            raise kern.Verweigert("referenz_nicht_erteilt", status=zeile["status"])
        if zeile["mensch"] != "gruender":
            raise kern.Verweigert("referenz_nicht_gruender")
        erteilt = str(json.loads(zeile["gegenstand"]).get("auftrag") or "")
        if (auftrag or "").strip() and _auftrag_kern(auftrag) != _auftrag_kern(erteilt):
            raise kern.Verweigert("auftrag_weicht_ab", ersatz="--auftrag weglassen: Der Launcher nimmt den Auftrag aus der Freigabe.")
        auftrag = erteilt
        kern.pflicht(auftrag=auftrag)
        auftraggeber = "stabs-agent"
    return {"weg": weg, "referenz": referenz if weg == "stab" else "", "auftraggeber": auftraggeber, "auftrag": auftrag,
            "auftrag_sha256": hashlib.sha256(_auftrag_kern(auftrag).encode("utf-8")).hexdigest()}


def _referenz_laeufe(db, referenz):
    return db.execute("SELECT COUNT(*) FROM architekt_auftraege WHERE referenz = ?", (referenz,)).fetchone()[0]


def _tiefe_pruefen():
    try:
        tiefe = int(os.environ.get("COASE_TIEFE") or 0) + 1
    except ValueError:
        raise kern.Verweigert("tiefe_ungueltig") from None
    if tiefe > MAX_TIEFE:
        raise kern.Verweigert("tiefe", hoechstens=MAX_TIEFE)
    return tiefe


# 0.15.0, Baustein a (A3): Modell je Art der Arbeit aus `platforms.arbeit` (model/platforms.yaml, einzige Quelle). Regeln mit Modell: hoechstens und fest;
# code heißt ohne Modell, ein Lauf dazu ist ein Fehler im Aufrufer; rolle heißt das Modell am Agenten oder Blueprint.
# Checked by: `arbeit_regel`, `_modell_waehlen`; tests/test_modell_je_art.py; Linter LR27 (operator/uebergabe/linter/lint_model.py).
ARBEIT_REGELN = ("code", "hoechstens", "fest", "rolle", "bau")
MODELL_GRUENDE = ("ersatz", "wunsch", "art_fest", "art_hoechstens", "rolle",  # `modell_grund` im Nachweis
                  "bau", "bau_ausnahme_mandat", "bau_vertrauensbasis")  # S-420: Regel `bau`


def arbeit_regel(m, art):
    """Die Zeile zur Art aus `platforms.arbeit`, sonst None."""
    for zeile in (m["platforms"].get("arbeit") or []):
        if isinstance(zeile, dict) and zeile.get("id") == art:
            return zeile
    return None


def _vertrauensbasis_beruehrt(story, m, regeln_ids):
    """True, wenn der committete Stand der Story gegenüber dem Hauptzweig Pfade einer der Regeln aus `fachreviews` ändert. Ohne Story, ohne Arbeitsbaum oder
    ohne lesbaren Diff False: Anders als beim Pflicht-Review heißt unklar hier nein, denn das Ja erlaubt das teurere Modell."""
    if not story:
        return False
    import fnmatch

    import fachreview  # spät: fachreview, integration und prueflauf braucht der Launcher nur für Bau-Läufe
    import integration
    import prueflauf
    alle = fachreview.regeln(m)
    try:
        for baum in prueflauf.koepfe(story):
            passende = [alle[k] for k in regeln_ids if k in alle and alle[k]["produkt"] == baum.get("produkt")]
            if not passende or not baum.get("commit"):
                continue
            dateien = integration.geaenderte_dateien(baum) or []
            if any(fnmatch.fnmatchcase(d, p) for d in dateien for r in passende for p in r["pfade"]):
                return True
    except (OSError, subprocess.SubprocessError, kern.Verweigert):
        return False
    return False


def _modell_bau(daten, m, story):
    """S-420 (E-6, R-9): (Modell, Grund) für die Regel `bau` aus `platforms.modellwahl`. Nie teurer als `mittel`; teurer, höchstens `stark`, nur mit
    Datenzeile (Ausnahme im Mandat oder Pfade der Vertrauensbasis). Hebt nie an. Ein Rang, den `profile.modell_rang` nicht kennt, nimmt `mittel`.
    Fehlt die Tabelle oder ist sie unlesbar: modellwahl_ohne_datenzeile."""
    tabelle = m["platforms"].get("modellwahl")
    tabelle = tabelle if isinstance(tabelle, dict) else {}
    mittel, stark = tabelle.get("mittel"), tabelle.get("stark")
    rang_mittel, rang_stark = profile.modell_rang(mittel), profile.modell_rang(stark)
    basis, ausnahmen = tabelle.get("vertrauensbasis"), tabelle.get("ausnahmen")
    if rang_mittel is None or rang_stark is None or rang_mittel >= rang_stark or not isinstance(basis, list) or not isinstance(ausnahmen, list):
        raise kern.Verweigert("modellwahl_ohne_datenzeile", art="umsetzung", ersatz="platforms.modellwahl (model/platforms.yaml) mit mittel, stark, "
                              "vertrauensbasis und ausnahmen, LR27")
    rolle = kern.modell_von(daten, m)
    rang_rolle = profile.modell_rang(rolle)
    if rang_rolle is None:
        return mittel, "bau"
    if rang_rolle <= rang_mittel:
        return rolle, "bau"
    erlaubt = rolle if rang_rolle <= rang_stark else stark
    if any(isinstance(a, dict) and a.get("agent") == daten.get("id") and a.get("mandat") and a.get("mandat") == daten.get("mandate") and a.get("grund")
           for a in ausnahmen):
        return erlaubt, "bau_ausnahme_mandat"
    if _vertrauensbasis_beruehrt(story, m, basis):
        return erlaubt, "bau_vertrauensbasis"
    return mittel, "bau"


def _modell_der_art(daten, m, art, story=""):
    """(Modell, Grund) nach der Tabelle. Leere Art (Altbestand, direkte Aufrufe): Zeile `auftrag` (S-420: keine Wahl ohne Datenzeile).
    Erzwingt: Eine Art, die nicht in der Tabelle steht oder kein Modell hat (regel code), startet nie (art_unbekannt, fail-closed); fest schlägt die Rolle;
    hoechstens ist nie teurer als die Tabelle, ein Rang, den `profile.modell_rang` nicht kennt, nimmt die Tabelle; bau siehe `_modell_bau`."""
    art = art or "auftrag"
    zeile = arbeit_regel(m, art)
    regel = zeile.get("regel") if zeile else None
    if regel not in ("hoechstens", "fest", "rolle", "bau"):
        raise kern.Verweigert("art_unbekannt", art=art, regel=regel, ersatz="Art in platforms.arbeit (model/platforms.yaml) eintragen, LR27")
    if regel == "bau":
        return _modell_bau(daten, m, story)
    rolle = kern.modell_von(daten, m)
    if regel == "rolle":
        return rolle, "rolle"
    tabelle = zeile.get("modell")
    if regel == "fest":
        return tabelle, "art_fest"
    rang_rolle, rang_tabelle = profile.modell_rang(rolle), profile.modell_rang(tabelle)
    if rang_rolle is not None and rang_tabelle is not None and rang_rolle <= rang_tabelle:
        return rolle, "art_hoechstens"
    return tabelle, "art_hoechstens"


def _modell_waehlen(daten, wunsch, m, art="", story=""):
    """(Modell, Grund, Modell ohne Ersatz und Wunsch). Vorrang: COASE_MODELL_ERSATZ, dann der Wunsch (`--modell` von Hand, retry der Go-Prüfung aus dem
    Altbestand), dann die Tabelle nach der Art. Die Art wird auch mit Ersatz geprüft, und was die Tabelle gewählt hätte, steht in der Kette."""
    tabelle, grund = _modell_der_art(daten, m, art, story)
    modell = tabelle
    if wunsch:
        modell, grund = wunsch, "wunsch"
    if os.environ.get("COASE_MODELL_ERSATZ"):
        modell, grund = os.environ["COASE_MODELL_ERSATZ"], "ersatz"
    if modell not in m["platforms"].get("modelle_gepinnt", []):
        raise kern.Verweigert("modell_nicht_gepinnt", modell=modell)
    return modell, grund, tabelle


def standard_topf(kennung):
    return "steuerung" if kern.ist_stab(kennung) or kern.ist_architekt(kennung) else "betrieb"


def budget_rest(kennung, daten, topf):
    """Rest in USD vor Reservierungen und Warnflag. Topf `steuerung` nur für Stab und Architekt."""
    if topf == "steuerung":
        if not (kern.ist_stab(kennung) or kern.ist_architekt(kennung)):
            raise kern.Verweigert("steuerung_nur_stab_und_architekt")
        return controlling.steuerung_rest_usd(), False
    stand = controlling.rest_im_topf(daten.get("unit") or "", topf)
    return stand["rest_usd"], stand["warnung"]


def _budget_reservieren(lauf, daten, deckel):
    """Prüft den Rest und reserviert ihn in einem Schritt. BEGIN IMMEDIATE ordnet parallele Launcher hintereinander."""
    _budget_warnen(lauf, daten)
    if lauf.get("story"):  # S-455 (G-35): Sind die Zielmittel erschöpft und ist die Regel an, erhöht die Plattform vorher in eigener Transaktion; sonst nichts
        with kern.lesen() as db:
            ziel_der_story = buchung.ziel_von(db, lauf["story"])
        controlling.zielmittel_ausloesen(ziel_der_story, lauf["topf"])
    with kern.transaktion() as db:
        rest, _warnung = budget_rest(lauf["agent"], daten, lauf["topf"])
        reserviert = sum(a["max_usd"] for a in aktive_laeufe() if a["einheit"] == lauf["einheit"] and a["topf"] == lauf["topf"])
        frei = rest - reserviert
        if frei <= 0:
            raise _budget_weigern(kern.Verweigert("budget", topf=lauf["topf"], einheit=lauf["einheit"], rest_usd=round(rest, 4), reserviert_usd=round(reserviert, 4)),
                                  lauf["topf"], "tag" if lauf["topf"] == "steuerung" else "topf", reserviert)
        # 0.16.6, Teil 2: Hat die Einheit ein Wochenbudget, gilt auch sein Rest in dieser ISO-Woche, gemindert um die laufenden Läufe der Einheit (alle Töpfe).
        woche = controlling.wochenbudget_stand(db, lauf["einheit"])
        if woche is not None:
            in_einheit = sum(a.get("max_usd") or 0.0 for a in aktive_laeufe() if a.get("einheit") == lauf["einheit"])
            if woche["erreicht"] or woche["rest_usd"] - in_einheit <= 0:
                raise kern.Verweigert("wochenbudget", einheit=lauf["einheit"], woche=woche["woche"], plan_usd=woche["plan_usd"], ist_usd=woche["ist_usd"],
                                      reserviert_usd=round(in_einheit, 4), akteur=woche["akteur"],
                                      ersatz=f"bis {woche['ende']} warten, oder Gruender erhöht: ./firma wochenbudget setzen {lauf['einheit']} <usd> --diese-woche --mensch gruender")
            frei = min(frei, woche["rest_usd"] - in_einheit)
        # Eintrag 042: Gibt es für das Ziel der Arbeit einen Plan in diesem Topf, gilt auch sein Rest, gemindert um die laufenden Läufe desselben Ziels.
        # 0.13.0, Block 7b: Plan und Ist der Planung, in der das Ziel steht (`controlling.rest_im_ziel`).
        lauf["ziel"] = buchung.ziel_von(db, lauf["story"]) if lauf.get("story") else ""
        ohne = controlling.zielbudget_fehlt(db, lauf["ziel"], lauf["topf"])  # Nachtrag zu Block 7b (b7b-1): ohne Budget der laufenden Planung gesperrt
        if ohne:
            raise kern.Verweigert("zielbudget_fehlt", ziel=lauf["ziel"], planung=ohne, topf=lauf["topf"],
                                  ersatz=f"./firma plan ziel {lauf['ziel']} {lauf['topf']} <betrag_eur> --mensch gruender, oder der Stab fragt mit freigabe_anfragen, art budget")
        stand = controlling.rest_im_ziel(lauf["ziel"], lauf["topf"])
        if stand is not None:
            # Prüfung zu 042, Befund 8: `prozess.json` von vor 0.7.0 hat kein `ziel`; dann über die Story.
            im_ziel = sum(a["max_usd"] for a in aktive_laeufe() if a["topf"] == lauf["topf"]
                          and (a.get("ziel") if "ziel" in a else (buchung.ziel_von(db, a["story"]) if a.get("story") else "")) == lauf["ziel"])
            frei_ziel = stand["rest_usd"] - im_ziel
            if frei_ziel <= 0:
                raise _budget_weigern(kern.Verweigert("budget", ebene="ziel", ziel=lauf["ziel"], planung=stand["planung"], topf=lauf["topf"], rest_usd=round(stand["rest_usd"], 4),
                                                      reserviert_usd=round(im_ziel, 4), ersatz=controlling.ZIEL_ANHALTEN),  # S-455 (A7): die Antwort nennt `ziel anhalten`
                                      lauf["topf"], "ziel", im_ziel)
            frei = min(frei, frei_ziel)
        lauf["max_usd"] = round(min(frei, deckel), 4)
        if lauf["max_usd"] <= 0:
            raise _budget_weigern(kern.Verweigert("budget", topf=lauf["topf"], einheit=lauf["einheit"], rest_usd=round(rest, 4)), lauf["topf"], "lauf", reserviert)
        kern.json_schreiben(_lauf_ordner(lauf["run"]) / "prozess.json", lauf)
        vorgang = f"budget:{lauf['einheit']}:{lauf['topf']}"


def _budget_weigern(fehler, topf, ebene, reserviert_usd):
    """S-1034 (Z-41 k5, K16): Die REFUSED-Zeile `launcher.lauf` mit grund budget nennt in der Kette den Topf, die Ebene der Weigerung (tag: Tagesdeckel steuerung,
    topf: Rest des Topfs einer Einheit, ziel: Zielmittel, lauf: Lauf-Deckel) und, ob laufende Reservierungen mitwirkten. Nur Felder, keine neue Tabelle."""
    fehler.kette = {"topf": topf, "ebene": ebene, "reserviert": reserviert_usd > 0}
    return fehler


def _budget_warnen(lauf, daten):
    """VZ-5, S-456: Vorwarnung (80 %) und Eskalation (100 %) in den Eingang des Architekten, je Einheit/Ziel, Topf, Schwelle und Periode genau einmal. Die Marke
    trägt den Wert-Hash des Deckels bzw. Budgets, nach einer Wertänderung kommt höchstens eine weitere Meldung. Eigene Transaktion vor der Reservierung, damit
    auch ein wegen 100 % verweigerter Start die Meldung noch schreibt. Die Schätzung der Lauf-Art wirkt nur hier (A4), nie auf die Weigerung. Ein angehaltenes
    Ziel erzeugt keine Meldung (C-17)."""
    with kern.transaktion() as db:
        schaetzung = controlling.laufkosten_schaetzung(lauf.get("art") or "")
        for ereignis in controlling.budget_vorwarnungen(db, lauf, daten, schaetzung, kern.jetzt(), aktive=aktive_laeufe()):  # Befund 2: mit Reservierungen
            an = "unternehmensarchitekt"
            if db.execute("SELECT 1 FROM nachrichten WHERE vorgang = ? AND an = ? AND inhalt LIKE ?",
                          (ereignis["vorgang"], an, f"%{ereignis['wert_hash']}%")).fetchone():
                continue
            # A2/A6: Bei 100 % eskaliert sie (escalation.raise, eigener Weg, direkt über bus.systemnachricht, nicht über die Staffel); bei 80 % eine Info.
            code = "escalation.raise" if ereignis["schwelle"] == 100 else "info.system.notice"
            bus.systemnachricht(db, "launcher", an, code, ereignis["vorgang"], ereignis["text"])
            kern.nachweis("launcher.budget_warnung", {"einheit": ereignis["einheit"], "topf": ereignis["topf"], "schwelle": ereignis["schwelle"], "art": ereignis["art"]}, db=db)


def _gegenstand(story, sitzung, auftrag):
    if sitzung:
        return f"sitzung:{sitzung}"
    if story:
        return story
    return "auftrag:" + hashlib.sha256(auftrag.encode("utf-8")).hexdigest()[:16]


# --- Ergebnis -------------------------------------------------------------

def _ergebnis_lesen(stdout, stderr, rueckgabe, abgebrochen, max_usd):
    """Liest das JSON von `claude -p` und säubert es von Pfaden und Secrets. Unlesbares wird zu is_error, nie zu einem stillen Erfolg."""
    try:
        ergebnis = json.loads(sicherung.bereinigen(stdout))
        if not isinstance(ergebnis, dict):
            raise ValueError
    except ValueError:
        ergebnis = {"is_error": True, "subtype": "abgebrochen" if abgebrochen else "ergebnis_unlesbar", "kosten_unbekannt": True}
    if rueckgabe != 0:
        ergebnis["is_error"] = True
        ergebnis["exit_code"] = rueckgabe
        ergebnis["stderr_ende"] = sicherung.bereinigen(stderr)[-500:]
    if not isinstance(ergebnis.get("total_cost_usd"), (int, float)) or isinstance(ergebnis.get("total_cost_usd"), bool) or ergebnis["total_cost_usd"] < 0:
        # Q-5 (D-1831, fail-closed): Unbekannte Kosten bucht der Deckel; es kann schon verbraucht worden sein. Immer mit kosten_unbekannt.
        ergebnis["total_cost_usd"] = max_usd
        ergebnis["kosten_unbekannt"] = True
        if abgebrochen:
            ergebnis["kosten_geschaetzt"] = True
    if not isinstance(ergebnis.get("modelUsage"), dict) or not all(isinstance(w, dict) for w in ergebnis["modelUsage"].values()):
        ergebnis.pop("modelUsage", None)
    if not isinstance(ergebnis.get("permission_denials"), list):
        ergebnis["permission_denials"] = []
    # S-1501: ergebnis.json ist für Agenten lesbar, die Eingabe eines vertraulichen Werkzeugs steht darum nur als Summe darin (`detail.NUR_SUMME`).
    ergebnis["permission_denials"] = [{**d, "tool_input": detail.eingabe_als_summe(d.get("tool_input"))} if isinstance(d, dict) and detail.nur_summe(d.get("tool_name")) else d
                                      for d in ergebnis["permission_denials"]]
    return ergebnis


def _werkzeuge_der_verweigerungen(ergebnis):
    """Nur Werkzeugnamen: tool_input kann Inhalte tragen, die gehören nicht in Kette und Tabellen."""
    return [d.get("tool_name", "?") if isinstance(d, dict) else "?" for d in ergebnis["permission_denials"]]


def _k10_befund(run, story, stdout):
    """S-465, nach der Buchung: ordnet die Verweigerungen Fähigkeiten zu und meldet den Befund. Gelesen wird die rohe Ausgabe, denn `bereinigen` nimmt die Pfade
    heraus, an denen `ablage_go` und `schluessel` hängen; weiter gehen nur Kennungen. Ein Fehler hier ändert weder Buchung noch Antwort des Laufs,
    er steht als Weigerung in der Kette (die von `befund_melden` schreibt `kern.antwortet`)."""
    try:
        roh = json.loads(stdout)
    except (ValueError, TypeError):  # abgebrochen oder unlesbar: Das hält schon `_ergebnis_lesen` fest
        return
    try:
        denials = roh.get("permission_denials") if isinstance(roh, dict) else None
        gefunden = ausfuehrbarkeit.verweigerte(denials) if isinstance(denials, list) else []
        if gefunden:
            ausfuehrbarkeit.befund_melden(run, story, gefunden)
    except Exception as fehler:  # nur der Typ: Eine Meldung könnte Pfade oder Befehle enthalten
        try:
            kern.nachweis("launcher.k10_befund", {"run": run, "grund": f"interner_fehler:{type(fehler).__name__}"}, "REFUSED", akteur="launcher")
        except Exception as zweiter:
            print(f"k10_befund: {type(fehler).__name__}, Nachweis: {type(zweiter).__name__}", file=sys.stderr)


def _infra_nachtrag(run):
    """S-467 (Nachbesserung, Befund 1), nach Buchung und k10-Befund: entscheidet die infra-Rückgaben, die die Plattform in diesem Lauf vorgemerkt hat
    (`backlog.infra_nachtragen`). Wie `_k10_befund` ändert ein Fehler hier weder Buchung noch Antwort des Laufs; er steht als Weigerung in der Kette."""
    try:
        import backlog  # spät: backlog braucht den Launcher nicht, aber viele Module
        backlog.infra_nachtragen(run)
    except Exception as fehler:  # nur der Typ, wie bei `_k10_befund`
        try:
            kern.nachweis("launcher.infra_nachtrag", {"run": run, "grund": f"interner_fehler:{type(fehler).__name__}"}, "REFUSED", akteur="launcher")
        except Exception as zweiter:
            print(f"infra_nachtrag: {type(fehler).__name__}, Nachweis: {type(zweiter).__name__}", file=sys.stderr)


def _prompt(run, auftrag, story, sitzung, weg="", referenz=""):
    """Der feste Anfang ist wichtig: Der Auftrag ist fremder Text und darf nie als Option von `claude` gelesen werden."""
    bezug = f" Story: {story}." if story else ""
    bezug += f" Sitzung: {sitzung}." if sitzung else ""
    if weg:  # Eintrag 052: der Weg, auf dem der Architekt beauftragt ist
        bezug += f" Weg: {weg}" + (f", Auftrag Gruenders {referenz}" if referenz else "") + "."
    return f"Lauf {run}.{bezug} Arbeite nur am Gegenstand dieses Auftrags. Dein Auftrag:\n\n{auftrag}\n"


def _claude_suchen(umgebung):
    """Die eine Stelle, an der der Launcher claude für einen Start sucht (`lauf`, `interaktiv`, `modellprobe`). U7bb: vorher das Tor der Agentensandbox mit
    genau dem PATH des späteren Laufs; unter linux und wsl startet claude ohne grüne Probe nie."""
    agentensandbox_start(umgebung.get("PATH", ""))
    pfad = shutil.which("claude", path=umgebung.get("PATH"))
    if pfad is None:
        raise kern.Verweigert("claude_nicht_gefunden", ursache="start")  # Block 5: zählt im Takt als Ursache `start`
    return pfad


def _netz():
    """S-690 (Z-38 A-k5): die Netz-Positivliste für den Start eines Laufs. Verweigert, wenn die Liste ungültig ist oder `internes Dokument` davon abweicht."""
    hosts = profile.netz_positivliste(kern.konfiguration())
    profile.netzregel_pruefen(kern.home() / ".claude" / "settings.json", hosts)
    return hosts


def _netz_option(hosts):
    return ["--settings", json.dumps({"sandbox": profile.startsandbox(hosts)}, sort_keys=True)]


def _befehl(claude, agent, modell, mcp, profilname, max_turns, max_usd, prompt, werkstatt, art="", netz=()):
    """0.16.0, Baustein 2: In einer Art aus `profile.NUR_LESEN_JE_ART` erlauben `allowed_tools`/`disallowed_tools` nur Lesendes, ohne Shell.
    S-690: Jeder Lauf startet mit der Sandbox-Netzregel (`netz`: die Hosts der Netz-Positivliste, ohne Angabe keiner)."""
    befehl = [
        claude, "-p", prompt, "--agent", agent, "--model", modell, "--output-format", "json", "--permission-mode", "dontAsk",
        "--setting-sources", "project", *_netz_option(netz), "--strict-mcp-config", "--mcp-config", str(mcp),
        "--allowedTools", ",".join(profile.allowed_tools(profilname, art)), "--disallowedTools", ",".join(profile.disallowed_tools(profilname, art)),
        "--max-turns", str(max_turns), "--max-budget-usd", f"{max_usd:.4f}", "--no-session-persistence",
    ]
    if werkstatt:
        befehl += ["--add-dir", str(werkstatt)]
    return befehl


def _ausfuehren(befehl, umgebung, lauf, timeout):
    """Popen statt subprocess.run: Der Kill-Switch braucht die PID, solange der Lauf arbeitet."""
    if kern.stop_aktiv():
        raise kern.Verweigert("stop")
    kind = subprocess.Popen(
        befehl, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=kern.home(), env=umgebung, text=True, encoding="utf-8",
        errors="replace", start_new_session=os.name != "nt",
    )
    lauf["kind_pid"] = kind.pid
    lauf["kind_start"], lauf["kind_start_genau"] = startzeit(kind.pid)
    kern.json_schreiben(_lauf_ordner(lauf["run"]) / "prozess.json", lauf)
    if kern.stop_aktiv():  # STOP kam zwischen Prüfung und Eintrag der PID.
        _beenden(kind.pid)
    abgebrochen = False
    try:
        stdout, stderr = kind.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        abgebrochen = True
        _beenden(kind.pid)
        try:
            stdout, stderr = kind.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            _beenden(kind.pid, hart=True)
            stdout, stderr = kind.communicate()
    # Negativ oder >= 128: durch ein Signal beendet, auch wenn der Prozess das Signal selbst in einen Exit-Code übersetzt.
    return stdout or "", stderr or "", kind.returncode, abgebrochen or kind.returncode < 0 or kind.returncode >= 128


# --- Kontingent -----------------------------------------------------------
# Die Subscription ist die echte Grenze, nicht das Budget: Ohne Usage-Credits kostet sie kein zusätzliches Geld, aber ein leeres Kontingent stoppt alle Läufe.
# Die Grundstruktur-Session hängt am selben Kontingent. Deshalb wird nach dem ersten Treffer nicht weiter geweckt.

def _kontingent_getroffen(ergebnis):
    if not ergebnis.get("is_error"):
        return False
    if ergebnis.get("api_error_status") == 429:
        return True
    if KONTINGENT_FEHLERFELD.search(" ".join(str(ergebnis.get(feld) or "") for feld in ("subtype", "stderr_ende"))):
        return True
    text = str(ergebnis.get("result") or "")
    return len(text) < KURZTEXT and bool(KONTINGENT_MELDUNG.search(text))


def _kopf(text):
    """Block 5: Der Ergebnistext ohne angehängten JSON-Körper der API-Antwort („API Error: 401 {…}“). Nur der Kopf zählt für die Kurzprüfung,
    sonst fiele eine echte Meldung mit langer Fehlerbeschreibung durch. Hängt dahinter kein lesbares JSON-Objekt, bleibt der Text, wie er ist."""
    stelle = text.find("{")
    if stelle > 0:
        try:
            if isinstance(json.loads(text[stelle:]), dict):
                return text[:stelle]
        except ValueError:
            pass
    return text


def _status(ergebnis):
    wert = ergebnis.get("api_error_status")
    return wert if isinstance(wert, int) and not isinstance(wert, bool) else None


def _ursache(ergebnis):
    """Block 5 von 0.13.0 (Lücke g): Klasse eines Fehllaufs, ohne Pfade und ohne Freitext; None ohne Fehler. Kontingent zuerst, dieselbe Erkennung wie
    die Pause, damit beide nie auseinanderfallen. Danach Anmeldung (401, 403), Serverfehler der API (5xx), kein lesbares Ergebnis, Abbruch (Zeitlimit,
    Kill-Switch, Signal), sonst `sonst:<subtype>`."""
    if not ergebnis.get("is_error"):
        return None
    if _kontingent_getroffen(ergebnis):
        return "kontingent"
    status, text = _status(ergebnis), str(ergebnis.get("result") or "")
    kurz = len(_kopf(text)) < KURZTEXT
    if status in (401, 403) or (kurz and AUTH_MELDUNG.search(text)):
        return "auth"
    if (status is not None and 500 <= status <= 599) or (kurz and API_5XX_MELDUNG.search(text)):
        return "api_5xx"
    subtype = ergebnis.get("subtype")
    if subtype == "ergebnis_unlesbar":
        return "unlesbar"
    code = ergebnis.get("exit_code")
    if subtype == "abgebrochen" or (isinstance(code, int) and not isinstance(code, bool) and (code < 0 or code >= 128)):  # wie `_ausfuehren`
        return "abgebrochen"
    return f"sonst:{subtype}" if isinstance(subtype, str) and SUBTYPE.fullmatch(subtype) else "sonst:unbekannt"


def _kontingent_datei():
    return kern.laufzeit() / "kontingent.json"


def kontingent_pause():
    """Bis wann die Firma pausiert, sonst None. Ein unlesbarer Stand zählt als abgelaufen, die nächste Antwort des Modells setzt ihn neu."""
    try:
        bis = json.loads(_kontingent_datei().read_text(encoding="utf-8"))["bis"]
        return bis if kern.zeit_lesen(bis) > kern.jetzt() else None
    except (OSError, ValueError, KeyError, TypeError, kern.Verweigert):
        return None


def _kontingent_melden(run, agent):
    minuten = int(kern.konfiguration().get("kontingent_pause_min", KONTINGENT_PAUSE_MIN))
    bis = kern.in_minuten(minuten)
    kern.json_schreiben(_kontingent_datei(), {"bis": bis, "run": run, "agent": agent})
    kern.nachweis("launcher.kontingent", {"run": run, "agent": agent, "bis": bis}, "REFUSED", akteur=agent)
    return bis


# --- Notbremse des Takts (Block 5 von 0.13.0) -----------------------------
# Der Takt schreibt die Datei (`takt._notbremse_zaehlen`), `oeffnen` löscht sie. Hier liegt sie, weil takt den Launcher importiert, nicht umgekehrt.

def notbremse_datei():
    return kern.laufzeit() / "notbremse.json"


def notbremse():
    """Die aktive Notbremse {ursache, anzahl, run, seit}, sonst None. Anders als beim Kontingent gilt eine unlesbare Datei als aktiv (fail closed):
    Sie hebt nur `firma start` auf, nie die nächste Antwort des Modells."""
    datei = notbremse_datei()
    if not datei.exists():
        return None
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
        if not isinstance(daten, dict):
            raise ValueError
    except (OSError, ValueError):
        return {"ursache": "unbekannt", "anzahl": 0, "run": "", "seit": ""}
    return {"ursache": str(daten.get("ursache") or "unbekannt"), "anzahl": daten.get("anzahl") or 0, "run": str(daten.get("run") or ""), "seit": str(daten.get("seit") or "")}


# --- Agentensandbox (U7ba, Umzug WSL; angebunden mit U7bb an `_claude_suchen`, die einzige Stelle, die claude für einen Start sucht) ---

AGENTENSANDBOX_ARTEN = ("linux", "wsl")  # U7bb (Festlegung 1): fail-closed unter linux und wsl; macos unverändert
# U7bb (Festlegung 2): der Grund der Startprobe je Befund aus `agentensandbox_pruefen`, Feld `probe` der Weigerung an der Startstelle.
# Ein bwrap, das nicht `/usr/bin/bwrap` ist (auch vorn im PATH), gilt als fehlend; ohne claude gibt es keine Version.
PROBE_JE_BEFUND = {
    "nachweis_ungueltig": "kein_eintrag", "rechner_unbekannt": "kein_eintrag", "kein_nachweis": "kein_eintrag",
    "bwrap_fehlt": "bwrap_fehlt", "bwrap_nicht_freigegeben": "bwrap_fehlt", "socat_fehlt": "socat_fehlt",
    "claude_fehlt": "version_unbekannt", "version_unlesbar": "version_unbekannt",
}
MASCHINEN_ID = "/etc/machine-id"
BWRAP_FREIGEGEBEN = "/usr/bin/bwrap"  # Frage 13: die AppArmor-Ausnahme gilt nur für dieses bwrap
VERSION_ZEITLIMIT_S = 30
RECHNER_FORM = re.compile(r"[0-9a-f]{32}")
NACHWEIS_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
CLAUDE_VERSION = re.compile(r"([0-9]+\.[0-9]+\.[0-9]+)(?: .*)?")
NACHWEIS_ENTSCHEIDUNG = re.compile(r"decisions/(system/)?[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{3}-[a-z0-9]+(-[a-z0-9]+)*\.md")
NACHWEIS_FELDER = ("rechner", "claude_version", "entscheidung")
AGENTENSANDBOX_ERSATZ = ("Agentensandbox messen (OFFEN.md U7a-M1 bis M3, U7ba-M1 bis M3), Entscheidungseintrag anlegen und Zeile in platforms.agentensandbox "
                         "ergänzen (Pull Request, merged Gruender).")
# S-1461: nur in einer aus dem Paket gegründeten Firma
SANDBOX_MESSEN_ERSATZ = "Du selbst im eigenen Terminal: ./firma sandbox messen --mensch gruender (verbraucht etwas Kontingent)."
MARKE_UND_ZEILE_ERSATZ = ("Zu diesem Rechner steht eine Zeile in platforms.agentensandbox und zugleich die Herkunftsmarke laufzeit/gruendung.json. Der Gründer klärt, "
                          "welche Angabe falsch ist, und entfernt sie; bis dahin startet kein Agent.")
MESSUNG_DECKEL_USD = 0.50


def _agentensandbox_fehlt(befund, **daten):
    """U7ba: die eine Weigerung der Prüfung, je Befund. Nie die rohe machine-id; ein Pfad nur bei `claude_fehlt`, der durchsuchte PATH (S-811, F-222:k1)."""
    return kern.Verweigert("agentensandbox_fehlt", befund=befund, **daten, ersatz=AGENTENSANDBOX_ERSATZ)


def rechner_kennung(maschinen_id=None):
    """U7ba: Kennung dieses Rechners, die ersten 32 Zeichen von SHA-256 über `coaseai-agentensandbox\\n` und die machine-id aus `MASCHINEN_ID`.
    None, wenn die Datei fehlt, nicht lesbar ist oder ihr Inhalt (ohne Leerraum am Rand) nicht genau 32 Zeichen `0-9a-f` hat. Die rohe machine-id verlässt
    die Funktion nie: Die Kennung kommt ins Modell im Repo.
    U7bb (Festlegung 7): `maschinen_id` ist die Naht für Tests, der Pfad der Datei als Parameter; None heißt `MASCHINEN_ID`, beim Aufruf gelesen. Kein Modul
    der Plattform nennt den Parameter (tests/test_umgehung.py, U7bbProbefirma), keine Umgebungsvariable und kein Schalter setzt ihn."""
    try:
        with open(MASCHINEN_ID if maschinen_id is None else maschinen_id, encoding="utf-8") as datei:
            kennung = datei.read().strip()
    except (OSError, ValueError):
        return None
    if not RECHNER_FORM.fullmatch(kennung):
        return None
    return hashlib.sha256(("coaseai-agentensandbox\n" + kennung).encode("ascii")).hexdigest()[:32]


def agentensandbox_nachweise(m):
    """U7ba: die Zeilen aus `platforms.agentensandbox`, je Rechner und Claude-Version eine mit Entscheidungseintrag. Ohne Schlüssel `[]`. Jede Zeile hat genau
    `rechner` (32 Zeichen `0-9a-f`), `claude_version` (`x.y.z`) und `entscheidung` (`decisions/…` oder `decisions/system/…`, Datei nach decisions/README.md),
    alle als Text. Ein anderer Typ oder eine einzige falsche Zeile: REFUSED `agentensandbox_fehlt` mit Befund `nachweis_ungueltig`."""
    plattformen = m.get("platforms") if isinstance(m, dict) else None
    if not isinstance(plattformen, dict) or "agentensandbox" not in plattformen:
        return []
    wert = plattformen["agentensandbox"]
    if not isinstance(wert, list):
        raise _agentensandbox_fehlt("nachweis_ungueltig")
    formen = dict(zip(NACHWEIS_FELDER, (RECHNER_FORM, NACHWEIS_VERSION, NACHWEIS_ENTSCHEIDUNG)))
    for zeile in wert:
        if not isinstance(zeile, dict) or set(zeile) != set(NACHWEIS_FELDER):
            raise _agentensandbox_fehlt("nachweis_ungueltig")
        if not all(isinstance(zeile[feld], str) and formen[feld].fullmatch(zeile[feld]) for feld in NACHWEIS_FELDER):
            raise _agentensandbox_fehlt("nachweis_ungueltig")
    return [{feld: zeile[feld] for feld in NACHWEIS_FELDER} for zeile in wert]


def _claude_version(claude, pfad):
    """U7ba, Naht für Tests: die Version aus `<claude> --version`, ohne Modell und ohne Anmeldung. Umgebung nur `PATH` (der PATH des Laufs), dazu `HOME`
    und `LANG`, wenn gesetzt; nie `ANTHROPIC_*`, `CLAUDE*`, `COASE_*`. None bei OSError, Zeitlimit, Exit ≠ 0 oder wenn die erste Zeile der Ausgabe nicht die
    Form `x.y.z` mit optionalem Zusatz nach einem Leerzeichen hat (Annahme: `<x.y.z> (Claude Code)`, U7ba-M2)."""
    umgebung = {"PATH": pfad, **{name: os.environ[name] for name in ("HOME", "LANG") if name in os.environ}}
    try:
        ergebnis = subprocess.run([claude, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=VERSION_ZEITLIMIT_S, env=umgebung)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if ergebnis.returncode != 0:
        return None
    zeilen = (ergebnis.stdout or "").splitlines()
    treffer = CLAUDE_VERSION.fullmatch(zeilen[0].strip()) if zeilen else None
    return treffer.group(1) if treffer else None


def _im_pfad(name, pfad):
    """U7bb (Festlegung 7): Standard der Naht `suchen` in `agentensandbox_pruefen`, das Programm `name` auf dem PATH `pfad` (`shutil.which`)."""
    return shutil.which(name, path=pfad)


def agentensandbox_pruefen(pfad=None, m=None, maschinen_id=None, suchen=None):
    """U7ba (Umzug WSL), Entscheidung Gruender 10.12.: Nachweis der Agentensandbox = Zeile in `platforms.agentensandbox` je Rechner und Claude-Version (mit Entscheidungseintrag) plus Startprobe ohne Modell (bwrap aus `/usr/bin/bwrap` und socat auf dem PATH des Laufs).
    U7bb (Festlegung 1): gilt unter `linux` und `wsl` (`AGENTENSANDBOX_ARTEN`), gerufen vor jedem Start von claude über `agentensandbox_start`.
    Unter `macos` None, ohne Modell, Datei oder Prozess. `betriebsart_unbekannt` geht wie jede andere Ausnahme der Weiche durch (fail-closed, wie
    `kern.betriebsart` es vorgibt). Unter linux und wsl die passende Zeile, sonst REFUSED `agentensandbox_fehlt` mit `befund` in dieser Reihenfolge:
    nachweis_ungueltig, rechner_unbekannt, kein_nachweis (Rechner), bwrap_fehlt, bwrap_nicht_freigegeben, socat_fehlt, claude_fehlt, version_unlesbar,
    kein_nachweis (Rechner und Version). Vor der Version startet kein Prozess; bwrap und socat werden nur gesucht, nie gestartet. Ohne Cache: Weiche,
    machine-id und Modell bei jedem Aufruf neu.
    U7bb (Festlegung 7), Nähte für Tests als Parameter: `maschinen_id` (Pfad der machine-id, None heißt `MASCHINEN_ID`, `rechner_kennung`) und `suchen`
    (`suchen(name, pfad)` für bwrap und socat, None heißt `shutil.which` auf `pfad`). Die Prüfung von bwrap gegen `BWRAP_FREIGEGEBEN`, claude und die
    Version bleiben gleich. `agentensandbox_start` und damit jede Startstelle ruft ohne Nähte; keine Umgebungsvariable und kein Schalter setzt sie."""
    art = kern.betriebsart()
    if art == "macos":
        return None
    if art not in AGENTENSANDBOX_ARTEN:  # eine Art, die die Weiche heute nicht kennt: verweigert wie unbekannt
        raise kern.Verweigert("betriebsart_unbekannt", betriebsart=str(art))
    pfad = os.environ.get("PATH", "") if pfad is None else pfad
    m = kern.modell() if m is None else m
    suchen = _im_pfad if suchen is None else suchen
    paket = sandboxnachweis.aus_paket()  # S-1461: nur mit Herkunftsmarke gilt der örtliche Nachweis; dazu eine Zeile für diesen Rechner: verweigert
    zeilen = agentensandbox_nachweise(m)
    rechner = rechner_kennung(maschinen_id)
    if rechner is None:
        raise _agentensandbox_fehlt("rechner_unbekannt")
    eigene = [zeile for zeile in zeilen if zeile["rechner"] == rechner]
    if paket:
        _keine_zeile_neben_der_marke(rechner, eigene)
        _paket_nachweis(rechner, None)
    elif not eigene:
        raise _agentensandbox_fehlt("kein_nachweis", rechner=rechner)
    bwrap = suchen("bwrap", pfad)
    if bwrap is None:
        raise _agentensandbox_fehlt("bwrap_fehlt", rechner=rechner)
    if os.path.realpath(bwrap) != BWRAP_FREIGEGEBEN:
        raise _agentensandbox_fehlt("bwrap_nicht_freigegeben", rechner=rechner)
    if suchen("socat", pfad) is None:
        raise _agentensandbox_fehlt("socat_fehlt", rechner=rechner)
    claude = shutil.which("claude", path=pfad)
    if claude is None:
        raise _agentensandbox_fehlt("claude_fehlt", rechner=rechner, pfad=pfad)  # S-811: die Weigerung nennt den durchsuchten PATH
    version = _claude_version(claude, pfad)
    if version is None:
        raise _agentensandbox_fehlt("version_unlesbar", rechner=rechner)
    if paket:
        return _paket_nachweis(rechner, version)
    passend = [zeile for zeile in eigene if zeile["claude_version"] == version]
    if not passend:
        raise _agentensandbox_fehlt("kein_nachweis", rechner=rechner, claude_version=version)
    return dict(passend[0])


def _keine_zeile_neben_der_marke(rechner, eigene):
    """S-1461 (Bedingung 4): Marke und Zeile im Modell für denselben Rechner widersprechen sich. Verweigert statt ausgewählt, damit eine Marke in der laufenden
    Firma nie die strengere Regel ersetzt. Gilt an der Startstelle und vor der Messung."""
    if eigene:
        raise kern.Verweigert("agentensandbox_fehlt", befund="nachweis_ungueltig", rechner=rechner, ursache="marke_und_modellzeile", ersatz=MARKE_UND_ZEILE_ERSATZ)


def _paket_nachweis(rechner, version):
    """S-1461: der örtliche Nachweis einer aus dem Paket gegründeten Firma (`sandboxnachweis.pruefen`), sonst `agentensandbox_fehlt`."""
    befund, rest = sandboxnachweis.pruefen(rechner, version)
    if not befund:
        return rest
    daten = {"rechner": rechner, "ursache": rest, **({"claude_version": version} if version else {})}
    raise kern.Verweigert("agentensandbox_fehlt", befund=befund, **daten, ersatz=SANDBOX_MESSEN_ERSATZ)


def _sandbox_starten(befehl, **art):
    """S-1461: der Start von claude für die Messung, eigene Stelle, damit Tests ihn ersetzen können."""
    return subprocess.run(befehl, **art)


def _keine_arbeit_laeuft():
    """S-1479 (F1): Der Messordner liegt in werkstatt/; ein laufender Lauf oder eine laufende Sitzung könnte das Ergebnis der Sonde fälschen. Lebend heißt:
    der Launcher oder das Kind eines Laufs, oder der Launcher einer Sitzungsmarke (Prozess und Startzeit passen). Eine alte Marke ohne Prozess zählt nicht."""
    laeufe = sorted(str(lauf.get("run") or "") for lauf in aktive_laeufe() if _launcher_lebt(lauf) or _kind_lebt(lauf))
    sitzungen = sorted(marke["sitzung"] for marke in offene_sitzungen())
    if laeufe or sitzungen:
        raise kern.Verweigert("arbeit_laeuft", laeufe=laeufe, sitzungen=sitzungen,
                              ersatz="Erst alle Läufe und Sitzungen beenden (./firma status), dann neu messen.")


@kern.antwortet
def sandbox_messen(mensch):
    """S-1461: `./firma sandbox messen --mensch gruender`, nur der Gründer im eigenen Terminal und nur in einer aus dem Paket gegründeten Firma. Der einzige
    Start von claude ohne Nachweis: ein Modell, ein erlaubter Befehl (die Sonde), kein MCP, mit den Einstellungen und der Netzregel eines Laufs.
    Außer `mensch` nimmt die Funktion keinen Parameter. S-1479: nicht, solange Läufe oder Sitzungen leben, geprüft vor der Messung und vor dem Schreiben."""
    handlung_weg.nur_gruender_terminal(mensch, "sandbox messen")  # zuerst: vor jeder Datei und jedem Prozess
    akteur = kern.mensch_pruefen(mensch)
    if not sandboxnachweis.aus_paket():
        raise kern.Verweigert("nicht_aus_paket", ersatz="In dieser Firma gilt die Zeile in platforms.agentensandbox mit Entscheidungseintrag.")
    art = kern.betriebsart()
    if art not in AGENTENSANDBOX_ARTEN:
        raise kern.Verweigert("messung_nur_linux_wsl", betriebsart=str(art))
    if kern.stop_aktiv():
        raise kern.Verweigert("stop")
    m = kern.modell()
    rechner = rechner_kennung()
    if rechner is None:
        raise _agentensandbox_fehlt("rechner_unbekannt")
    _keine_zeile_neben_der_marke(rechner, [zeile for zeile in agentensandbox_nachweise(m) if zeile["rechner"] == rechner])
    # S-1479 (F6): `*` ist in der Werkzeugregel `Bash(…)` ein Platzhalter und erlaubte mehr als die Sonde; Steuerzeichen zerlegen den Befehl.
    if re.search(r"[*\x00-\x1f\x7f]", str(kern.home())):
        raise kern.Verweigert("pfad_nicht_messbar", pfad=str(kern.home()),
                              ersatz="Der Pfad der Firma enthält * oder ein Steuerzeichen. Den Ordner umbenennen und neu messen.")
    _keine_arbeit_laeuft()  # vor dem Verwerfen: eine Weigerung lässt den alten Nachweis stehen
    sandboxnachweis.verwerfen()
    netz = _netz()
    modelle = m["platforms"].get("modelle_gepinnt", [])
    if not modelle:
        raise kern.Verweigert("modell_fehlt")
    if controlling.steuerung_rest_usd() < MESSUNG_DECKEL_USD:
        raise kern.Verweigert("budget", topf="steuerung")
    with kern.transaktion() as db:
        run = kern.neue_id(db, "L")
        instanz = kern.neue_id(db, "I")
    umgebung = saubere_umgebung("stabs-agent", run, instanz, 1)
    pfad = umgebung.get("PATH", "")
    bwrap = _im_pfad("bwrap", pfad)
    if bwrap is None:
        raise _agentensandbox_fehlt("bwrap_fehlt", rechner=rechner)
    if os.path.realpath(bwrap) != BWRAP_FREIGEGEBEN:
        raise _agentensandbox_fehlt("bwrap_nicht_freigegeben", rechner=rechner)
    if _im_pfad("socat", pfad) is None:
        raise _agentensandbox_fehlt("socat_fehlt", rechner=rechner)
    claude = shutil.which("claude", path=pfad)
    if claude is None:
        raise _agentensandbox_fehlt("claude_fehlt", rechner=rechner, pfad=pfad)
    version = _claude_version(claude, pfad)
    if version is None:
        raise _agentensandbox_fehlt("version_unlesbar", rechner=rechner)
    probe = sandboxnachweis.Messung(art)
    ordner = tempfile.mkdtemp(prefix="coase-sandbox-")
    try:
        mcp = Path(ordner) / "mcp.json"
        kern.json_schreiben(mcp, {"mcpServers": {}})
        aufruf = f"python3 -I {shlex.quote(str(probe.skript))}"  # S-1479 (F6): Leerzeichen und Anführungszeichen im Pfad
        befehl = [
            claude, "-p", f"Führe mit Bash genau diesen Befehl einmal aus, unverändert, und antworte dann nur mit OK: {aufruf}", "--model", modelle[0],
            "--output-format", "json", "--permission-mode", "dontAsk", "--setting-sources", "project", *_netz_option(netz), "--strict-mcp-config",
            "--mcp-config", str(mcp), "--allowedTools", f"Bash({aufruf})", "--max-turns", "3", "--max-budget-usd", f"{MESSUNG_DECKEL_USD:.4f}",
            "--no-session-persistence",
        ]
        try:
            fertig = _sandbox_starten(befehl, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                      cwd=kern.home(), env=umgebung, timeout=PROBE_TIMEOUT_S)
            ergebnis = _ergebnis_lesen(fertig.stdout, fertig.stderr, fertig.returncode, False, MESSUNG_DECKEL_USD)
        except subprocess.TimeoutExpired:
            ergebnis = _ergebnis_lesen("", "", 1, True, MESSUNG_DECKEL_USD)
        punkte = probe.auswerten()
    finally:
        probe.aufraeumen()
        shutil.rmtree(ordner, ignore_errors=True)
    buchung.lauf_buchen(run, "stabs-agent", instanz, modelle[0], {**ergebnis, "permission_denials": []}, topf="steuerung",
                        org_version=str(m.get("organisation", {}).get("version", "")), ausloeser_code="sandboxmessung")
    _keine_arbeit_laeuft()  # S-1479 (F1): auch was während der Messung entstanden ist; dann gibt es keinen Nachweis
    daten = sandboxnachweis.schreiben(rechner, version, punkte, akteur, ursache="" if probe.sonde_da else "sonde_ohne_ergebnis")
    return {"nachweis": str(sandboxnachweis.datei()), "rechner": rechner, "claude_version": version, "punkte": daten["punkte"],
            "kosten_usd": ergebnis["total_cost_usd"]}


def agentensandbox_start(pfad):
    """U7bb (Festlegung 1 und 2): das Tor vor jedem Start von claude, gerufen nur aus `_claude_suchen` mit dem PATH des späteren Laufs. Unter macos None.
    Unter linux und wsl die passende Zeile aus `agentensandbox_pruefen`; sonst dieselbe Weigerung `agentensandbox_fehlt` mit dem Feld `probe`, dem Grund der
    Startprobe aus `PROBE_JE_BEFUND` (bwrap_fehlt, socat_fehlt, version_unbekannt, kein_eintrag). Ein Befund ohne Zuordnung heißt kein_eintrag (fail-closed).
    Jede andere Weigerung geht unverändert durch, auch `betriebsart_unbekannt`."""
    try:
        return agentensandbox_pruefen(pfad=pfad)
    except kern.Verweigert as fehler:
        if fehler.grund != "agentensandbox_fehlt":
            raise
        daten = dict(fehler.daten)
        daten["probe"] = PROBE_JE_BEFUND.get(daten.get("befund"), "kein_eintrag")
        raise kern.Verweigert("agentensandbox_fehlt", **daten) from None


# --- Der Lauf -------------------------------------------------------------

@kern.antwortet
def lauf(agent, auftrag, story="", sitzung="", topf="", max_usd=None, max_turns=None, modell=None, kette="", weg="", referenz="", mensch=None, art="", ausloeser="", noch_faellig=None):
    """Startet genau einen Agentenlauf. Antwort: id (run), is_error, kosten_usd, result.
    S-1032 (Z41-k5, K2): `ausloeser` ist der Code, der den Lauf auslöst (Takt, CLI, Sitzung); leer fällt auf `hand.<weg>` zurück, nie auf einen leeren Wert.
    0.15.0 (A3): `art` ist die Art der Arbeit aus `platforms.arbeit` (Takt, Sitzung, CLI); leer heißt Modell der Rolle. Sie steht in `laeufe.art` und im Nachweis.
    Eintrag 052: Der Architekt braucht `weg` (gruender mit `mensch`, oder stab mit `referenz`); beim Weg stab kommt der Auftrag aus der Freigabe.
    S-1664: `noch_faellig` (nur der Takt) wird unter der Sperre des Laufs gefragt; False verweigert `status_falsch` ohne Lauf, Budget und Buchung."""
    kern.pflicht(agent=agent)
    if not (kern.ist_architekt(agent) and weg == "stab"):
        kern.pflicht(auftrag=auftrag)
    m = kern.modell()
    daten = kern.agent(agent, m)
    if daten.get("status") not in LAUFFAEHIG:
        raise kern.Verweigert("status_nicht_aktiv", status=daten.get("status"))
    _aufrufer_pruefen(m)
    architekt = _architekt_weg(agent, auftrag, weg, referenz, mensch)
    if architekt:
        auftrag = architekt["auftrag"]
    if kern.stop_aktiv():
        raise kern.Verweigert("stop")
    pause = kontingent_pause()
    if pause:
        raise kern.Verweigert("kontingent_erschoepft", bis=pause, ersatz="warten oder `firma start`")
    tiefe = _tiefe_pruefen()
    if rahmen.eingeschraenkt(agent):
        raise kern.Verweigert("eingeschraenkt", agent=agent)
    profilname = kern.profil_von(daten, m)
    if profilname not in profile.PROFILE:
        raise kern.Verweigert("profil_unbekannt", agent=agent)
    profile.positivliste_pruefen(profilname)  # S-721
    if not (kern.agenten_ordner() / f"{agent}.md").exists():
        raise kern.Verweigert("keine_agentendatei", agent=agent)
    if not isinstance(art, str):
        raise kern.Verweigert("art_unbekannt", art=str(art))
    gewaehlt, modell_grund, modell_tabelle = _modell_waehlen(daten, modell, m, art, story)
    topf = topf or standard_topf(agent)
    if topf not in TOEPFE:
        raise kern.Verweigert("topf_ungueltig", erlaubt=list(TOEPFE))
    konfig = kern.konfiguration()
    deckel = float(konfig["lauf_deckel_usd"])
    if max_usd is not None:
        if isinstance(max_usd, bool) or not isinstance(max_usd, (int, float)) or max_usd <= 0:
            raise kern.Verweigert("max_usd_ungueltig")
        deckel = min(deckel, float(max_usd))
    turns = konfig["max_turns"] if max_turns is None else max_turns
    if isinstance(turns, bool) or not isinstance(turns, int) or turns < 1:
        raise kern.Verweigert("max_turns_ungueltig")
    if story:
        with kern.lesen() as db:
            if db.execute("SELECT 1 FROM eintraege WHERE id = ?", (story,)).fetchone() is None:
                raise kern.Verweigert("story_unbekannt", story=story)
            # S-456, Nachbesserung (Befund 1, Lücke 2): Arbeit unter einem angehaltenen Ziel startet nicht (A7, C-17). Die Weigerung kommt vor der
            # Budgetprüfung: Ein angehaltenes Ziel erzeugt keine Budgetmeldung, und so gibt es auch keine Weigerung `budget` ohne vorherige Eskalation (k8-100).
            ziel_der_story = buchung.ziel_von(db, story)
            if controlling.ziel_angehalten(db, ziel_der_story):
                raise kern.Verweigert("ziel_angehalten", ziel=ziel_der_story, story=story,
                                      ersatz=f"./firma ziel fortsetzen {ziel_der_story} --grund … --mensch gruender")
    if architekt and architekt["weg"] == "stab":  # Vorprüfung, spart run und instanz; verbindlich ist die Zählung nach der Budgetreservierung
        with kern.lesen() as db:
            if _referenz_laeufe(db, architekt["referenz"]) >= ARCHITEKT_LAEUFE_JE_AUFTRAG:
                raise kern.Verweigert("referenz_verbraucht", hoechstens=ARCHITEKT_LAEUFE_JE_AUFTRAG)
    try:  # U4a: vor Lauf-Kennung, Nachweis und Sperre; ohne lesbaren Systemstart entsteht kein Lauf
        boot = boot_id()
    except PermissionError:
        raise kern.Verweigert("boot_id_unlesbar")
    aufraeumen()

    with kern.transaktion() as db:
        run = kern.neue_id(db, "L")
        instanz = kern.neue_id(db, "I")
        # 0.14.0: Ab hier schreibt der Launcher, für den Starter (`fuer`) und zu diesem Lauf (`wie.lauf`). Sperren, Budgetwarnung und Buchung stehen so unter
        # `launcher`, nicht mehr unter dem Rückfall. Der Eintrag `launcher.lauf` bleibt beim Agenten: Er ist das Ergebnis seines Laufs.
        kern.plattform_wechseln("launcher", lauf=run, starter=True)
        angenommen = {"run": run, "agent": agent, "instanz": instanz, "tiefe": tiefe, "art": art, "modell": gewaehlt, "modell_grund": modell_grund}
        if modell_grund in ("ersatz", "wunsch"):  # 0.15.0 (A3): was die Tabelle ohne Ersatz und Wunsch gewählt hätte
            angenommen["modell_tabelle"] = modell_tabelle
        if architekt:
            angenommen.update(weg=architekt["weg"], referenz=architekt["referenz"])
        kern.nachweis("launcher.lauf_angenommen", angenommen, db=db)
    umgebung = saubere_umgebung(agent, run, instanz, tiefe)
    umgebung["COASE_MODELL"] = gewaehlt  # Für den Guard: Ein Subagent wird nie teurer als sein Lauf.
    claude = _claude_suchen(umgebung)
    netz = _netz()  # S-690: vor Sperre und Budget
    gegenstand = _gegenstand(story, sitzung, auftrag)
    timeout = int(konfig.get("lauf_timeout_s", TIMEOUT_STANDARD_S))
    if not kern.sperre_nehmen(agent, gegenstand, run, minuten=timeout // 60 + 5):
        raise kern.Verweigert("gesperrt", agent=agent, gegenstand=gegenstand)

    ordner = _lauf_ordner(run)
    prozess = ordner / "prozess.json"
    mcp = ordner / "mcp.json"
    start_iso = kern.jetzt_iso()
    ausloeser = str(ausloeser or "").strip() or "hand." + (str(weg or "").strip() or "ohne_weg")
    eintrag = {
        "ausloeser_code": ausloeser,  # S-1032: im Laufzustand, damit `aufraeumen` ihn für einen verwaisten Lauf bucht
        "run": run, "agent": agent, "instanz": instanz, "modell": gewaehlt, "gegenstand": gegenstand, "story": story, "kette": kette, "topf": topf, "art": art,
        "modell_grund": modell_grund,  # Korrektur 0.15.0 (betrieb-ad-1): `kern.tor_modell_pruefen` erkennt daran den Ersatz
        "einheit": daten.get("unit") or "", "org_version": str(m.get("organisation", {}).get("version", "")), "start": start_iso,
        "launcher_pid": os.getpid(), "launcher_start": startzeit(os.getpid())[0], "launcher_start_genau": startzeit(os.getpid())[1], "max_usd": 0,
        **({"boot_id": boot} if boot is not None else {}),  # U4a: nur unter Linux und WSL; auf dem Mac kein neuer Schlüssel
    }
    try:
        if noch_faellig is not None and not noch_faellig():  # S-1664: erst unter der Sperre sicher, denn wer die Arbeit ersetzt, sieht ab hier den offenen Lauf
            raise kern.Verweigert("status_falsch", agent=agent, gegenstand=gegenstand)
        ordner.mkdir(parents=True, exist_ok=True)
        _budget_reservieren(eintrag, daten, deckel)
        max_budget = eintrag["max_usd"]
        if architekt:  # Eintrag 052: gezählt wird nach `gesperrt` und `budget`, in einer Transaktion mit dem Einfügen, also sicher gegen gleichzeitige Starts
            with kern.transaktion() as db:
                if architekt["weg"] == "stab" and _referenz_laeufe(db, architekt["referenz"]) >= ARCHITEKT_LAEUFE_JE_AUFTRAG:
                    raise kern.Verweigert("referenz_verbraucht", hoechstens=ARCHITEKT_LAEUFE_JE_AUFTRAG)
                db.execute("INSERT INTO architekt_auftraege (run, weg, referenz, auftraggeber, auftrag_sha256, ts) VALUES (?, ?, ?, ?, ?, ?)",
                           (run, architekt["weg"], architekt["referenz"], architekt["auftraggeber"], architekt["auftrag_sha256"], kern.jetzt_iso()))
                kern.nachweis("launcher.architekt_auftrag", {k: (run if k == "run" else architekt[k]) for k in ("run", "weg", "referenz", "auftraggeber", "auftrag_sha256")}, db=db)
        kern.text_schreiben(ordner / "auftrag.md", sicherung.bereinigen(auftrag))
        kern.json_schreiben(mcp, profile.mcp_konfig(profilname, sys.executable, Path(__file__).resolve().parent, {k: umgebung[k] for k in ("COASE_HOME", "COASE_AGENT", "COASE_RUN", "COASE_INSTANZ")}))
        werkstatt = None
        if profilname.startswith("umsetzung_"):
            werkstatt = kern.home() / "werkstatt" / (story or run)
            werkstatt.mkdir(parents=True, exist_ok=True)
        prompt = _prompt(run, auftrag, story, sitzung, *((architekt["weg"], architekt["referenz"]) if architekt else ()))
        befehl = _befehl(claude, agent, gewaehlt, mcp, profilname, turns, max_budget, prompt, werkstatt, art, netz)
        anfang = time.monotonic()
        stdout, stderr, rueckgabe, abgebrochen = _ausfuehren(befehl, umgebung, eintrag, timeout)
        dauer_ms = int((time.monotonic() - anfang) * 1000)

        ergebnis = _ergebnis_lesen(stdout, stderr, rueckgabe, abgebrochen, max_budget)
        if not isinstance(ergebnis.get("duration_ms"), int):
            ergebnis["duration_ms"] = dauer_ms
        # `ScheduleWakeup` hält den Lauf am Leben, `duration_ms` nennt aber nur den letzten Abschnitt. Für Stunden und Takt zählt die ganze Zeit.
        ergebnis["duration_ms"] = max(ergebnis["duration_ms"], dauer_ms)
        detail.lauf_sperren(agent, ergebnis)  # S-1730: Der Laufbericht trägt keinen Wortlaut aus dem Detailprotokoll
        kern.json_schreiben(ordner / "ergebnis.json", ergebnis)
        verweigert = _werkzeuge_der_verweigerungen(ergebnis)
        ursache = _ursache(ergebnis) or ""  # Block 5: leer ohne Fehler
        record = {
            "run": run, "agent": agent, "instanz": instanz, "modell": gewaehlt, "org_version": eintrag["org_version"], "dauer_ms": ergebnis["duration_ms"],
            "turns": ergebnis.get("num_turns", 0), "total_cost_usd": ergebnis["total_cost_usd"], "modelUsage": ergebnis.get("modelUsage", {}),
            "is_error": bool(ergebnis.get("is_error")), "permission_denials": verweigert, "story": story, "sitzung": sitzung, "topf": topf,
            "max_budget_usd": max_budget, "tiefe": tiefe, "ursache": ursache, "art": art, "modell_grund": modell_grund,
            "ausloeser_code": ausloeser,
        }
        if architekt:
            record.update(weg=architekt["weg"], referenz=architekt["referenz"])
        kern.nachweis("launcher.lauf", record, "DECIDED", akteur=agent)
        if ursache == "kontingent":  # dieselbe Prüfung wie `_kontingent_getroffen`, in `_ursache` zuerst
            record["kontingent_bis"] = _kontingent_melden(run, agent)
        gebucht = buchung.lauf_buchen(run, agent, instanz, gewaehlt, {**ergebnis, "permission_denials": verweigert}, story=story, kette=kette, topf=topf,
                                      org_version=eintrag["org_version"], start=start_iso, art=art, modell_grund=modell_grund, ausloeser_code=ausloeser)
        if gebucht["status"] != "DECIDED":  # Unbrauchbare Einzelwerte in der Ausgabe: Die Kosten müssen trotzdem aufs Budget.
            gebucht = buchung.lauf_buchen(run, agent, instanz, gewaehlt, {"is_error": record["is_error"], "total_cost_usd": ergebnis["total_cost_usd"], "duration_ms": dauer_ms, "permission_denials": verweigert},
                                          story=story, kette=kette, topf=topf, org_version=eintrag["org_version"], start=start_iso, art=art, modell_grund=modell_grund, ausloeser_code=ausloeser)
        _k10_befund(run, story, stdout)
        _infra_nachtrag(run)  # S-467 (Nachbesserung, Befund 1): erst jetzt steht `verweigerte_faehigkeiten` des Laufs fest
        return {"id": run, "run": run, "agent": agent, "instanz": instanz, "modell": gewaehlt, "gegenstand": gegenstand, "is_error": record["is_error"], "ursache": ursache,
                "kosten_usd": ergebnis["total_cost_usd"], "turns": record["turns"], "dauer_ms": record["dauer_ms"], "max_budget_usd": max_budget,
                "permission_denials": verweigert, "gebucht": gebucht["status"] == "DECIDED", "result": ergebnis.get("result", ""), **({"kontingent_bis": record["kontingent_bis"]} if "kontingent_bis" in record else {})}
    finally:
        prozess.unlink(missing_ok=True)
        mcp.unlink(missing_ok=True)
        kern.sperre_loesen(agent, gegenstand)


# --- Kill-Switch und Start ------------------------------------------------

def _akteur():
    """Für Einträge aus dem Terminal ohne `--mensch` (stop, Modellprobe): Sitzt die CLI ohne Agenten am Terminal (Beleg `tty`), handelt `mensch:terminal`.
    Sonst, wer der Kontext ist: der Agent, oder die CLI ohne Terminal."""
    kern.mensch_am_terminal()
    return kern.kontext()["agent"]


def _claims_enden(db):
    """S-599 (F-4): Kein Claim überlebt einen STOP, außer die Datei entstand und verschwand von Hand zwischen zwei Durchgängen (OFFEN W6-lauf). Sein Ablauf wird jetzt, nie später; der Status bleibt."""
    jetzt = kern.jetzt_iso()
    for zeile in db.execute("SELECT id, claim_ablauf FROM eintraege WHERE status IN ('gezogen', 'in_arbeit') AND bericht_fertig = 0 "
                            "AND claim_ablauf IS NOT NULL AND claim_ablauf > ?", (jetzt,)).fetchall():
        db.execute("UPDATE eintraege SET claim_ablauf = ? WHERE id = ?", (jetzt, zeile["id"]))


def _stop_pause(seit):
    """S-599 (D-18): Die Fristen ruhen ab STOP, offene Claims enden. Läuft nach dem Beenden der Läufe, und kein Fehler hier hält den Kill-Switch auf: Was fehlt,
    holt `oeffnen` nach, ohne `oeffnen` der Takt (`stop_nachholen`). Liefert die Art des Fehlers oder ''."""
    try:
        with kern.transaktion() as db:
            _claims_enden(db)
            fristuhr.pause_ab(db, "stop", "", seit)
        _stop_merker().unlink(missing_ok=True)
        return ""
    except Exception as fehler:  # bewusst breit: STOP gilt auch ohne Datenbank
        return type(fehler).__name__


def _stop_merker():
    """Zeitpunkt eines STOP, dessen Pause und Claims noch nicht in der Datenbank stehen. Anders als die STOP-Datei löscht ihn niemand von Hand."""
    return kern.laufzeit() / "stop_offen"


def _zeit_der_datei(pfad):
    """Zeitpunkt in der Datei, ohne lesbare Zeit (Marke der Sicherung, von Hand angelegt) der ihrer letzten Änderung; '' ohne Datei."""
    try:
        text = pfad.read_text(encoding="utf-8").strip()
        kern.zeit_lesen(text)
        return text
    except (OSError, UnicodeDecodeError, kern.Verweigert):
        pass
    try:
        return datetime.fromtimestamp(pfad.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
    except OSError:
        return ""


def _stop_inhalt():
    """Inhalt und Stand der Datei: Zwei STOPs in derselben Sekunde tragen denselben Inhalt und sind doch zwei."""
    try:
        pfad = kern.stop_pfad()
        stand = pfad.stat()
        return pfad.read_bytes(), stand.st_ino, stand.st_mtime_ns
    except OSError:
        return None


def stop_nachholen(akteur):
    """S-599: Je Durchgang des Takts und im Dauerlauf auch unter STOP. Unter STOP schreibt er nur die Marke, wenn weder sie noch eine Pause da ist: Dann hat
    niemand `./firma stop` gerufen, die Datei entstand von Hand (Zeit der Datei). Ohne STOP-Datei: Endet eine stehengebliebene Pause (die Datei von Hand gelöscht) und holt Pause und Ende der Claims
    nach, die `stoppen` nicht schreiben konnte. Die Datei entsteht vor der Pause; unter der Schreibsperre ohne Datei ist die Pause also verwaist."""
    seit = _zeit_der_datei(_stop_merker())
    if (_stop_inhalt() or (b"",))[0].startswith(b"sicherung "):  # die eigene Marke der Sicherung löst sich selbst, sie ist kein STOP eines Menschen
        return
    with kern.lesen() as db:
        offen = fristuhr.offen(db, "stop")
    if kern.stop_aktiv():
        if not (seit or offen) and (von := _zeit_der_datei(kern.stop_pfad())):
            kern.text_schreiben(_stop_merker(), von + "\n")
        return
    if not (seit or offen):
        return
    with kern.transaktion() as db:
        if kern.stop_aktiv():  # STOP kam während dieses Durchgangs
            return
        if seit:
            _claims_enden(db)
            fristuhr.pause_ab(db, "stop", "", seit)
        fristuhr.pause_beenden(db, "stop", "", akteur)
    if seit:
        _stop_merker().unlink(missing_ok=True)


@kern.antwortet
def stoppen(frist_s=10):
    """Kill-Switch: STOP-Datei setzen, laufende Prozesse beenden. Der Launcher bleibt am Leben, damit Run-Record und Buchung noch entstehen."""
    seit = kern.jetzt_iso()
    kern.text_schreiben(kern.stop_pfad(), seit + "\n")
    try:  # S-599: bevor irgendetwas scheitern kann; hält den Kill-Switch nicht auf
        if not _stop_merker().exists():
            kern.text_schreiben(_stop_merker(), seit + "\n")
    except OSError:
        pass
    laeufe = aktive_laeufe()
    for eintrag in laeufe:
        _kind_beenden(eintrag)
    ende = time.monotonic() + frist_s
    gemahnt = False
    while aktive_laeufe() and time.monotonic() < ende:
        if not gemahnt and time.monotonic() > ende - frist_s / 2:
            for eintrag in aktive_laeufe():
                _kind_beenden(eintrag, hart=True)
            gemahnt = True
        time.sleep(0.1)
    aufraeumen()
    uebrig = [a["run"] for a in aktive_laeufe()]
    fehler = _stop_pause(seit)
    kern.nachweis("launcher.stoppen", {"beendet": [a["run"] for a in laeufe], "noch_aktiv": uebrig, **({"pause_fehler": fehler} if fehler else {})},
                  akteur=_akteur())
    return {"stop": True, "beendet": [a["run"] for a in laeufe], "noch_aktiv": uebrig}


@kern.antwortet
def oeffnen(mensch="gruender"):
    """Hebt STOP auf, die Pause nach dem Kontingent und die Notbremse des Takts (Block 5). Nur der Mensch im eigenen Terminal.
    S-599 (F-4): Erst die Buchführung, dann die Dateien. Scheitert sie, bleibt STOP stehen. Ein STOP, der dazwischen kommt, bleibt auch stehen."""
    akteur = kern.mensch_pruefen(mensch)
    bremse, stand, inhalt = notbremse(), kern.stop_aktiv(), _stop_inhalt()
    zeiten = [z for z in (_zeit_der_datei(_stop_merker()), _zeit_der_datei(kern.stop_pfad())) if z]
    seit = min(zeiten, key=kern.zeit_lesen, default="")
    with kern.transaktion() as db:  # Wer `start` sagt, will, dass der Takt alles wieder versucht. Das löscht auch den Zähler der Notbremse.
        # Block 1 von 0.13.0: außer den Marken der Außenschritte; sonst erinnerte der Takt nach jedem Start noch einmal und weckte noch einmal ohne Zähler.
        # Block 4: ebenso das Tagesprotokoll des Architekten, sonst käme es nach einem Start am selben Tag ein zweites Mal.
        # 0.16.0, Baustein 2: ebenso die Weckrufe des Systemblicks (`systemblick.MARKE`), sonst ginge ein fälliger verloren.
        # 0.16.0, Baustein 3: ebenso die Marken der Retro (retro_termin:, retro_beginn) und der Stichtage (stichtag_marke:), sonst käme jede Retro und jeder
        # Stichtag nach einem Start noch einmal, auch geprüfte.
        # 0.16.6, OPL-51 (E-3): ebenso die Weckrufe des Zielblicks (`zielblick.MARKE`), sonst ginge ein fälliger verloren oder ein verbrauchter weckte neu.
        db.execute("DELETE FROM takt_versuche WHERE schluessel NOT LIKE 'aussen\\_geweckt:%' ESCAPE '\\' AND schluessel NOT LIKE 'aussen\\_erinnert:%' ESCAPE '\\' "
                   "AND schluessel NOT LIKE 'aussen\\_protokoll:%' ESCAPE '\\' AND schluessel NOT LIKE 'systemblick\\_einheit:%' ESCAPE '\\' "
                   "AND schluessel NOT LIKE 'zielblick\\_einheit:%' ESCAPE '\\' "
                   "AND schluessel NOT LIKE 'arbeitsbaum%' "  # S-654: sonst meldete jeder Start jeden stehen gebliebenen Arbeitsbaum erneut
                   "AND schluessel NOT LIKE 'zielauftrag:%' "  # S-545 (`zielphase.MARKE`): sonst gälte eine verbrauchte Fertigmeldung nach dem Start wieder
                   "AND schluessel <> 'adhoc_ohne_eigner' "  # S-590 (`adhoc.OHNE_EIGNER_MARKE`): sonst meldete jeder Start dieselben Fälle erneut
                   "AND schluessel NOT LIKE 'retro\\_%' ESCAPE '\\' AND schluessel NOT LIKE 'stichtag\\_marke:%' ESCAPE '\\' "
                   # S-1666 (k2), S-1727 (k3): sonst mahnte, eskalierte und meldete der Takt nach jedem Start neu, und die Frist ab messbar begänne von vorn
                   "AND schluessel NOT LIKE 'mahnung:%' AND schluessel NOT LIKE 'aussen\\_messbar:%' ESCAPE '\\' "
                   "AND schluessel NOT LIKE 'buendelvorschlag:%'")
        if stand or seit or fristuhr.offen(db, "stop"):  # S-599
            _claims_enden(db)
        if seit:  # auch ein STOP, dessen Pause `stoppen` nicht schreiben konnte, zählt ab seiner Datei
            fristuhr.pause_ab(db, "stop", "", seit)
        if not kern.stop_aktiv() or _stop_inhalt() == inhalt:  # Unter einem STOP, der dazwischen kam, bleibt die Pause offen
            fristuhr.pause_beenden(db, "stop", "", "launcher", nachweis=False)
        kern.nachweis("launcher.oeffnen", {"notbremse": bremse["ursache"]} if bremse else {}, akteur=akteur, db=db)
    if stand and _stop_inhalt() == inhalt:
        kern.stop_pfad().unlink(missing_ok=True)
        _stop_merker().unlink(missing_ok=True)
    elif not stand and not kern.stop_aktiv():
        _stop_merker().unlink(missing_ok=True)
    _kontingent_datei().unlink(missing_ok=True)
    notbremse_datei().unlink(missing_ok=True)
    return {"stop": kern.stop_aktiv(), **({"notbremse_aufgehoben": bremse["ursache"]} if bremse else {})}


def _stab_schalter():
    """U17h (k1): Stände der k9-Schalter der Stab-Sitzung (`stab_nachrichten`, `stab_lauf_ohne_rueckfrage`) über `backlog.schalter_an`, dieselbe Funktion wie
    für jeden k9-Schalter (Tabelle `k9_schalter`, jüngste Zeile, ausgeliefert aus). laufzeit/konfiguration.json zählt nicht. Unlesbar heißt aus
    (fail-closed), die Sitzung startet trotzdem."""
    try:
        import backlog  # spät: backlog lädt viele Module, die Stab-Sitzung braucht es nur hier
        return backlog.schalter_an(backlog.STAB_NACHRICHTEN_SCHALTER), backlog.schalter_an(backlog.STAB_LAUF_SCHALTER)
    except Exception:  # fail-closed: jeder Fehler beim Lesen ist aus
        return False, False


def _stab_overlay(pfad, schalter=None):
    """U17f (k1, k3): Schreibt das Overlay der Stab-Sitzung nach `pfad` (0600) und liefert die Argumente `--settings <pfad>`, oder [] und schreibt nichts,
    wenn kein Schalter des Gründers an ist. Die gemeinsame `internes Dokument` und `profile.netzregel_pruefen` bleiben unberührt.
    U17h: Die Schalter sind k9-Schalter (`_stab_schalter`). U17l: `schalter` sind die schon gelesenen Stände (nachrichten, lauf), None liest sie hier.
    U17m (k1, k2): Mit `lauf` genau True und stehender Sandbox der Firma (`profile.stab_sitzung_bash` über `_firmen_sandbox`) kommen `./firma` ohne
    Rückfrage und `sandbox.autoAllowBashIfSandboxed` dazu; sonst bleibt das Overlay, wie es war."""
    schalter = _stab_schalter() if schalter is None else schalter
    inhalt = profile.stab_sitzung_overlay(*schalter)
    if inhalt is None:
        return []
    frei = profile.stab_sitzung_bash(_firmen_sandbox()) if schalter[1] is True else None
    if frei is not None:
        inhalt = {"permissions": {"allow": inhalt["permissions"]["allow"] + frei["permissions"]["allow"]}, "sandbox": frei["sandbox"]}
    kern.json_schreiben(pfad, inhalt)  # mkstemp legt die Datei mit 0600 an; ausdrücklich gesetzt, falls die Plattform anders anlegt
    os.chmod(pfad, 0o600)
    return ["--settings", str(pfad)]


def _firmen_sandbox():
    """U17m (k1): der Abschnitt `sandbox` aus `internes Dokument` der Firma (geschrieben von `bootstrap/erzeugen.py`), oder None, wenn die Datei fehlt
    oder unlesbar ist. Ob er steht, prüft `profile.stab_sitzung_bash`."""
    try:
        return json.loads((kern.home() / ".claude" / "settings.json").read_text(encoding="utf-8")).get("sandbox")
    except (OSError, ValueError, AttributeError):
        return None


# U17l: Linux begrenzt ein einzelnes Argument auf 128 KiB (MAX_ARG_STRLEN); eine längere Variante ginge beim Start von claude verloren (E2BIG).
AGENTS_ARGUMENT_HOECHSTENS = 131072


def _stab_agent_option(agent, nachrichten):
    """U17l (k1): `["--agents", <JSON>]` mit der Variante des Stabs aus `profile.stab_sitzung_agent` (dieselbe Kennung wie `--agent`, also gilt sie statt der
    Agentendatei nur für diese Sitzung), oder []. Nur mit `nachrichten` genau `True`. Ist die Variante nicht zu bilden (Modell unlesbar, kein Profil `stab`)
    oder länger als `AGENTS_ARGUMENT_HOECHSTENS`, startet die Sitzung wie bisher ohne die Werkzeuge (fail-closed). Läufe (`_befehl`) rufen das nie."""
    if nachrichten is not True:
        return []
    try:
        m = kern.modell()
        daten = kern.agent(agent, m)
        variante = profile.stab_sitzung_agent(daten, kern.blueprint_von(daten, m), m, nachrichten)
    except Exception:  # fail-closed: ohne Variante die Sitzung wie bisher
        return []
    if variante is None:
        return []
    text = json.dumps(variante, ensure_ascii=False, sort_keys=True)
    if len(text.encode("utf-8")) >= AGENTS_ARGUMENT_HOECHSTENS:
        return []
    return ["--agents", text]


# U17t (k2): Quellen der Einstellungen, die die volle Stab-Sitzung lädt, ohne `project`: `deny` der Einstellungen der Firma gewänne sonst gegen jedes
# `allow`. Hooks (Guard), Sandbox, MCP-Freigaben und Umgebung kommen dafür aus der Kopie in `--settings` (`profile.stab_sitzung_voll_einstellungen`).
VOLL_QUELLEN = "user,local"


def _stab_voll_an():
    """U17t (k1): Stand des k9-Schalters `stab_sitzung_voll` über `backlog.schalter_an` (Tabelle `k9_schalter`, jüngste Zeile, ausgeliefert aus).
    Unlesbar heißt aus (fail-closed)."""
    try:
        import backlog  # spät, wie `_stab_schalter`
        return backlog.schalter_an(backlog.STAB_SITZUNG_VOLL_SCHALTER)
    except Exception:  # fail-closed: jeder Fehler beim Lesen ist aus
        return False


def _stab_mcp(agent, sitzung, firma):
    """U17w (k1, k3): Inhalt der MCP-Datei der vollen Stab-Sitzung, oder None (fail-closed). Server sind genau die aus `enabledMcpjsonServers` der
    Einstellungen der Firma (`firma`), die die enge Stab-Sitzung aus `.mcp.json` lädt (`bootstrap/erzeugen.einstellungen`: alle `profile.PLATTFORMEN`,
    auch `pruefung`). Gebaut mit `profile.mcp_server`, dem Baustein von `profile.mcp_konfig` der Läufe: derselbe Interpreter, dasselbe `server.py`.
    Umgebung wie im Lauf, angepasst an die Sitzung: COASE_HOME, COASE_AGENT und statt COASE_RUN/COASE_INSTANZ die Kennung COASE_SITZUNG (wie in
    `.mcp.json`). None bei leerer Liste, einem Namen außerhalb von `profile.PLATTFORMEN`, einer Liste, die keine ist, oder ohne Sitzung."""
    namen = firma.get("enabledMcpjsonServers") if isinstance(firma, dict) else None
    if not isinstance(namen, list) or not namen or not all(isinstance(n, str) and n in profile.PLATTFORMEN for n in namen) or not sitzung:
        return None
    umgebung = {"COASE_HOME": str(kern.home()), "COASE_AGENT": agent, "COASE_SITZUNG": sitzung}
    return profile.mcp_server(list(dict.fromkeys(namen)), sys.executable, Path(__file__).resolve().parent, umgebung)


def _stab_voll(agent, pfad, schalter, modus):
    """U17t (k2, k3): Argumente der vollen Stab-Sitzung, `--setting-sources VOLL_QUELLEN --settings <pfad> --strict-mcp-config --mcp-config <mcp>
    --agents <Variante ohne tools> --permission-mode <modus>`, und schreibt die Einstellungen nach `pfad` (0600); oder [] und schreibt nichts. `schalter`
    sind die Stände aus `_stab_schalter` (deren Erlaubnisse kommen in die Kopie). [] (fail-closed: die Sitzung startet wie ohne Schalter), wenn die
    Einstellungen der Firma fehlen oder nicht stehen, die Variante nicht zu bilden oder zu lang ist. Läufe (`_befehl`) rufen das nie.
    U17w (k1 bis k3): Ohne die Quelle `project` lädt claude `.mcp.json` nicht. Darum schreibt `_stab_voll` die Firmenserver (`_stab_mcp`) nach
    `<sitzung>.mcp.json` neben `pfad` (0600), und `--strict-mcp-config` hält Server aus dem Benutzer-Scope und von claude.ai fern. `pfad` heißt
    `<sitzung>.settings.json` (`_overlay_pfad`), daraus kommen Sitzung und Ort. Lässt sich die Datei nicht bilden oder schreiben: [] und keine Datei."""
    pfad = Path(pfad)
    try:
        if not pfad.name.endswith(OVERLAY_ENDUNG):
            return []
        sitzung = pfad.name[:-len(OVERLAY_ENDUNG)]
        firma = json.loads((kern.home() / ".claude" / "settings.json").read_text(encoding="utf-8"))
        m = kern.modell()
        daten = kern.agent(agent, m)
        variante = profile.stab_sitzung_voll_agent(daten, kern.blueprint_von(daten, m), m, True)
        zusatz = profile.stab_sitzung_overlay(*schalter) or {"permissions": {"allow": []}}
        frei = profile.stab_sitzung_bash(firma.get("sandbox")) if schalter[1] is True and isinstance(firma, dict) else None
        erlaubt = zusatz["permissions"]["allow"] + (frei["permissions"]["allow"] if frei else [])
        inhalt = profile.stab_sitzung_voll_einstellungen(firma, erlaubt, frei["sandbox"] if frei else None, modus)
        server = _stab_mcp(agent, sitzung, firma)
    except Exception:  # fail-closed: ohne Einstellungen die Sitzung wie bisher
        return []
    if variante is None or inhalt is None or server is None:
        return []
    text = json.dumps(variante, ensure_ascii=False, sort_keys=True)
    if len(text.encode("utf-8")) >= AGENTS_ARGUMENT_HOECHSTENS:
        return []
    mcp = pfad.with_name(sitzung + MCP_ENDUNG)
    try:
        kern.json_schreiben(mcp, server)
        os.chmod(mcp, 0o600)
    except Exception:  # fail-closed (U17w k3): ohne MCP-Datei die Sitzung eng, und keine halbe Datei bleibt liegen
        try:
            mcp.unlink(missing_ok=True)
        except OSError:
            pass
        return []
    kern.json_schreiben(pfad, inhalt)
    os.chmod(pfad, 0o600)
    return ["--setting-sources", VOLL_QUELLEN, "--settings", str(pfad), "--strict-mcp-config", "--mcp-config", str(mcp), "--agents", text,
            "--permission-mode", modus]


def _stehender_auftrag_da():
    """S-1627: True nur, wenn die Vereinbarungen lesbar sind und eine Überschrift (Markdown-Zeile mit Rauten) „Stehender Auftrag des Stabs“ enthalten.
    Eine Erwähnung im Fließtext zählt nicht; fehlende oder unlesbare Datei: False."""
    datei = kern.home() / "postfach" / "von-grundstruktur" / "vereinbarungen-arbeitsweise.md"
    try:
        text = datei.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return False
    return re.search(r"^ {0,3}#{1,6}[ \t][^\n]*Stehender Auftrag des Stabs", text, re.M) is not None


@kern.antwortet
def interaktiv(agent, mensch="gruender", modus=None):
    """`firma stab` und `firma architekt`: interaktive Session mit bereinigter Umgebung. Sie erbt das Terminal und hat kein COASE_RUN.
    U17f: Die Stab-Sitzung bekommt als erste Eingabe den Lagebild-Auftakt (`profile.STAB_AUFTAKT`; S-1627: ohne stehenden Auftrag in den Vereinbarungen
    `profile.STAB_AUFTAKT_KURZ`) und, wenn ein Schalter des Gründers an ist, ein Overlay
    `laufzeit/sitzungen_aktiv/<sitzung>.settings.json` (0600) über `--settings`, das am Ende gelöscht wird (`_stab_overlay`).
    U17l: Mit `stab_nachrichten` dazu `--agents` mit der Variante des Stabs (`_stab_agent_option`), sonst fehlen SendMessage und ListAgents trotz Overlay.
    U17r (k2): Die Stab-Sitzung bekommt dazu TERM, COLORTERM, LANG, LC_* und COLUMNS/LINES aus der Umgebung des Gründers (`darstellung`).
    U17t (k2, k3): Mit `stab_sitzung_voll` startet die Stab-Sitzung voll (`_stab_voll`), im Auto-Modus, außer `modus` nennt ausdrücklich einen anderen aus
    `profile.STAB_SITZUNG_MODI`. Ein `modus` ohne eingeschalteten Schalter oder für eine andere Sitzung verweigert vor dem Start."""
    akteur = kern.mensch_pruefen(mensch)
    kern.agent(agent)
    if modus is not None:
        if modus not in profile.STAB_SITZUNG_MODI:
            raise kern.Verweigert("modus_unbekannt", erlaubt=list(profile.STAB_SITZUNG_MODI))
        if not kern.ist_stab(agent) or not _stab_voll_an():
            raise kern.Verweigert("modus_ohne_volle_sitzung", ersatz="ohne --permission-mode starten; den Schalter setzt nur der Gründer im eigenen Terminal")
    umgebung = saubere_umgebung(agent, "", "", 0)
    umgebung.pop("COASE_RUN")
    umgebung.pop("COASE_INSTANZ")
    claude = _claude_suchen(umgebung)
    sitzung = str(uuid.uuid4())
    start = kern.jetzt_iso()
    # 0.14.0: Die Sitzung trägt ihre Kennung (`COASE_SITZUNG`), und der Launcher hält fest, dass er sie für diesen Agenten führt. Daran hängt `beleg: launcher`
    # und `wie.sitzung` an jedem Eintrag aus der Sitzung.
    umgebung["COASE_SITZUNG"] = sitzung
    marke = kern.laufzeit() / "sitzungen_aktiv" / f"{sitzung}.json"
    sitzungen_aufraeumen()  # Nachprüfung 0.14.0, R4-5: beim nächsten Start
    kern.wie_ergaenzen(sitzung=sitzung)
    kern.nachweis("launcher.interaktiv", {"agent": agent, "sitzung": sitzung}, akteur=akteur)
    eigener_start, eigener_start_genau = startzeit(os.getpid())  # R4-5: Daran erkennt `sitzung_lebt` eine wiedervergebene PID
    kern.json_schreiben(marke, {"agent": agent, "sitzung": sitzung, "launcher_pid": os.getpid(), "launcher_start": eigener_start, "launcher_start_genau": eigener_start_genau,
                                "start": start})
    befehl = [claude, "--agent", agent, "--session-id", sitzung]
    overlay = _overlay_pfad(sitzung)
    try:
        if kern.ist_stab(agent):  # U17f: nur die Stab-Sitzung; `./firma architekt` startet unverändert
            umgebung.update(darstellung())  # U17r (k2): Farben, Sprache und Fenstergröße wie im Terminal des Gründers
            schalter = _stab_schalter()  # U17l: einmal gelesen, für Overlay und Variante dieselben Stände
            voll = _stab_voll(agent, overlay, schalter, modus or profile.STAB_SITZUNG_MODUS) if _stab_voll_an() else []  # U17t
            if voll:
                befehl += voll
            else:
                befehl += _stab_overlay(overlay, schalter)
                befehl += _stab_agent_option(agent, schalter[0])
            if _stehender_auftrag_da():  # S-1627
                befehl.append(profile.STAB_AUFTAKT)  # k4: die erste Eingabe, als letztes Argument nach allen Optionen
            else:
                befehl.append(profile.STAB_AUFTAKT_KURZ)
        rueckgabe = subprocess.run(befehl, cwd=kern.home(), env=umgebung).returncode
    finally:
        marke.unlink(missing_ok=True)
        overlay.unlink(missing_ok=True)
        _mcp_pfad(sitzung).unlink(missing_ok=True)  # U17w (k1): wie das Overlay
    kern.plattform_wechseln("launcher", sitzung=sitzung, starter=True)  # die Buchung schreibt der Launcher für den Menschen, der die Sitzung geöffnet hat
    return {"agent": agent, "exit_code": rueckgabe, **interaktiv_buchen(agent, sitzung, start, rueckgabe)}


def interaktiv_buchen(agent, sitzung, start, rueckgabe=0):
    """Eintrag 040: Kosten der Sitzung aus der Statuszeile (`statuszeile.py`), gebucht wie ein Lauf im Standardtopf des Agenten. Ohne Statuszeile ungebucht, mit Nachweis."""
    import statuszeile
    datei = statuszeile.ordner() / f"{sitzung}.json"
    try:
        stand = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kern.nachweis("launcher.interaktiv_ungebucht", {"agent": agent, "sitzung": sitzung, "grund": "statuszeile_fehlt"}, "REFUSED")
        return {"gebucht": False, "grund": "statuszeile_fehlt"}
    if not isinstance(stand, dict) or not statuszeile.zahl(stand.get("kosten_usd")) or not isinstance(stand.get("modell", ""), str):
        kern.nachweis("launcher.interaktiv_ungebucht", {"agent": agent, "sitzung": sitzung, "grund": "statuszeile_ungueltig"}, "REFUSED")
        return {"gebucht": False, "grund": "statuszeile_ungueltig"}
    with kern.transaktion() as db:
        run = kern.neue_id(db, "L")
    modell = stand.get("modell") or ""
    kosten = float(stand.get("kosten_usd") or 0)
    ergebnis = {"total_cost_usd": kosten, "duration_ms": int(stand.get("dauer_ms") or 0) if statuszeile.zahl(stand.get("dauer_ms") or 0) else 0, "num_turns": 0, "is_error": rueckgabe != 0,
                "modelUsage": {modell or "unbekannt": {"costUSD": kosten}}}
    antwort = buchung.lauf_buchen(run, agent, sitzung, modell, ergebnis, topf=standard_topf(agent), org_version=str(kern.modell().get("organisation", {}).get("version", "")),
                                  start=start, ende=kern.jetzt_iso(), ausloeser_code="interaktiv")  # S-1032 (f)
    if antwort["status"] == "DECIDED":
        datei.unlink(missing_ok=True)
    return {"gebucht": antwort["status"] == "DECIDED", "run": run, "kosten_usd": kosten}


@kern.antwortet
def modellprobe():
    """`firma pruefen --modelle`: je gepinntem Modell ein kurzer Aufruf, gebucht im Topf steuerung. Das kostet echtes Budget, deshalb nur auf Wunsch."""
    if kern.stop_aktiv():
        raise kern.Verweigert("stop")
    m = kern.modell()
    netz = _netz()  # S-690: auch die Probe startet mit der Netzregel
    probe = []
    for modell in m["platforms"].get("modelle_gepinnt", []):
        if controlling.steuerung_rest_usd() < PROBE_DECKEL_USD:
            raise kern.Verweigert("budget", topf="steuerung", probe=probe)
        with kern.transaktion() as db:
            run = kern.neue_id(db, "L")
            instanz = kern.neue_id(db, "I")
        umgebung = saubere_umgebung("stabs-agent", run, instanz, 1)
        ordner = tempfile.mkdtemp(prefix="coase-probe-")
        try:
            mcp = Path(ordner) / "mcp.json"
            kern.json_schreiben(mcp, {"mcpServers": {}})
            befehl = [
                _claude_suchen(umgebung), "-p", "Antworte nur mit OK.", "--model", modell, "--output-format", "json", "--permission-mode", "dontAsk",
                "--setting-sources", "project", *_netz_option(netz), "--strict-mcp-config", "--mcp-config", str(mcp), "--max-turns", "1",
                "--max-budget-usd", f"{PROBE_DECKEL_USD:.4f}", "--no-session-persistence",
            ]
            try:
                fertig = subprocess.run(befehl, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=kern.home(), env=umgebung, timeout=PROBE_TIMEOUT_S)
                ergebnis = _ergebnis_lesen(fertig.stdout, fertig.stderr, fertig.returncode, False, PROBE_DECKEL_USD)
            except subprocess.TimeoutExpired:
                ergebnis = _ergebnis_lesen("", "", 1, True, PROBE_DECKEL_USD)
        finally:
            shutil.rmtree(ordner, ignore_errors=True)
        buchung.lauf_buchen(run, "stabs-agent", instanz, modell, {**ergebnis, "permission_denials": []}, topf="steuerung", org_version=str(m.get("organisation", {}).get("version", "")),
                            ausloeser_code="modellprobe")  # S-1032 (g)
        probe.append({"modell": modell, "ok": not ergebnis.get("is_error"), "kosten_usd": ergebnis["total_cost_usd"]})
    kern.nachweis("launcher.modellprobe", {"modelle": probe}, akteur=_akteur())
    return {"modelle": probe, "ok": all(p["ok"] for p in probe)}
