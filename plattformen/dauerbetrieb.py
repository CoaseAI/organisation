"""S-838 (Nachfolge S-827, U7c Umzug WSL): die Dauerbetrieb-Prüfung des Wächters. Sie ist eine der Prüfungen von `./firma waechter` (cli.waechter_pruefen,
neben dem Herzschlag von Is-alive) und läuft in der einen Unit `coaseai-waechter`; einen eigenen Weg (eigene Unit, eigenes Skript) gibt es nicht mehr.

Ein Durchgang, in dieser Reihenfolge und fail-closed:
1. Nur der Dienst: Steht `COASE_AGENT` oder `COASE_RUN` in der Umgebung (ein Agentenlauf, `launcher.saubere_umgebung`), verweigert er `nur_dienst`
   {variablen}, bevor er etwas liest oder aufruft. Das ist ein Hinweis aus der Umgebung, kein Beleg und kein Schutz (wie `COASE_DIENST`): Wer die
   Variablen entfernt, erreicht den Durchgang. Eine Befugnis entsteht dadurch nicht, denn der Durchgang ruft nur `systemctl --user show` und `start`
   für den Takt, und das kann, wer es ausführen kann, auch direkt.
2. Nur unter WSL (`kern.betriebsart()`): sonst `betriebsart_nicht_wsl` {betriebsart}; `betriebsart_unbekannt` geht unverändert weiter.
3. Halter: Lebt ein Prozess mit genau der Befehlszeile `/bin/sleep infinity` (`/proc/<pid>/cmdline`)? Neu starten kann den Halter nur Windows, denn in der
   Distribution ist Interop aus (wsl.conf, Entscheidung Gruender, Frage 10). Das tut die Aufgabe im Taskplaner (`halter.ps1`). Der Wächter schreibt eine Zeile,
   wenn der Halter fehlt (einmal je Ausfall) und wenn ein neuer da ist.
4. Takt: `systemctl --user show` mit ActiveState, UnitFileState, Result und InactiveExitTimestampMonotonic von `coaseai-takt.service`. Ist er geladen
   (active, activating, deactivating, reloading, wie `einspielen.DienstSystemd`), geschieht nichts. Nicht angefasst wird er, solange
   `laufzeit/einspielen_takt.json` steht (`einspielen.MERKER`), wenn seine Unit nicht `enabled` ist und wenn er gewollt steht (`angehalten`). Je eine Zeile
   je Wechsel. Sonst startet der Wächter ihn mit `systemctl --user start --no-block coaseai-takt.service` und schreibt eine Zeile, je Versuch. Ohne
   User-Bus oder mit einer Antwort in fremder Form: `dienst_unerreichbar`, eine Zeile je Wechsel, kein Start.
Protokoll: `laufzeit/dauerbetrieb.log`, nur anhängen, je Ereignis eine Zeile `<Zeit> <ereignis> <schluessel=wert> …`. Der Stand zwischen den Durchgängen
(`laufzeit/dauerbetrieb.json`) sorgt für eine Zeile je Wechsel. Kein Netz, kein Port: gelesen werden nur `/proc` und `laufzeit/`, aufgerufen wird nur
`systemctl --user` über den User-Bus. Die Unit `coaseai-waechter.service` hält das fest (FR-330 B1, LR34): `NoNewPrivileges=yes`,
`RestrictAddressFamilies=AF_UNIX`, `PATH=/usr/bin:/bin`. Anders als die entfallene eigene Unit startet sie den Wrapper `./firma`, nicht `python3 -I`:
cli.py braucht seinen Ordner auf `sys.path`, und die Umgebung der Unit setzen nur ihre Zeilen Environment (LR34). Keine neue Befugnis: kein Verb, kein
Werkzeug, keine Zeile in der Nachweiskette. Unerwartete Fehler des Durchgangs meldet `pruefen` als `stand` `fehler`, der Wächterlauf endet nicht
(FR-330 B2). Nur Standardbibliothek.
Checked by: plattformen/tests/test_waechter_dauerbetrieb.py.
"""
import json
import os
import re
import subprocess

import kern

TAKT_UNIT = "coaseai-takt.service"  # wie einspielen.TAKT_UNIT
SYSTEMCTL = "/usr/bin/systemctl"
HALTER = ("/bin/sleep", "infinity")  # Befehlszeile des Halters, wie in halter.ps1
PROTOKOLL = "dauerbetrieb.log"  # in laufzeit/
STAND = "dauerbetrieb.json"  # in laufzeit/
EINSPIELEN_MERKER = "einspielen_takt.json"  # in laufzeit/, wie einspielen.MERKER
GELADEN = ("active", "activating", "deactivating", "reloading")  # wie einspielen.DienstSystemd
FELDER = ("ActiveState", "UnitFileState", "Result", "InactiveExitTimestampMonotonic")  # Antwort von systemctl show, genau diese
SHOW = [SYSTEMCTL, "--user", "show", *(t for name in FELDER for t in ("-p", name)), TAKT_UNIT]
START = [SYSTEMCTL, "--user", "start", "--no-block", TAKT_UNIT]
HARTER_STOPP = "timeout"  # Result nach einem Stopp, den systemd nach TimeoutStopSec mit SIGKILL beendet
AGENT_VARIABLEN = ("COASE_AGENT", "COASE_RUN")  # setzt der Launcher jedem Agentenlauf
ZEITLIMIT_S = 30
WERT = re.compile(r"[^A-Za-z0-9_.,:-]")


def ausfuehren(argv):
    """(Rückgabewert, Standardausgabe). Fehlt das Programm oder hängt es: (127, "")."""
    try:
        lauf = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=ZEITLIMIT_S, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return 127, ""
    return lauf.returncode, lauf.stdout


class Rechner:
    """Alles, was der Wächter liest oder aufruft. Tests ersetzen die Felder, nie die Konstanten."""

    def __init__(self, proc="/proc", lauf=ausfuehren, umgebung=None):
        self.proc = proc
        self.lauf = lauf
        self.umgebung = os.environ if umgebung is None else umgebung


def halter_pids(proc):
    """PIDs aller Prozesse mit genau der Befehlszeile des Halters, aufsteigend. Ist `proc` nicht lesbar: keine (der Halter gilt als fehlend)."""
    ziel = ("\0".join(HALTER) + "\0").encode("utf-8")
    try:
        namen = os.listdir(proc)
    except OSError:
        return []
    pids = []
    for name in namen:
        if not name.isdigit():
            continue
        try:
            with open(os.path.join(proc, name, "cmdline"), "rb") as datei:
                if datei.read() == ziel:
                    pids.append(int(name))
        except OSError:
            continue
    return sorted(pids)


def takt_zustand(r):
    """{ActiveState, UnitFileState, Result, InactiveExitTimestampMonotonic} der Unit des Takts. Ohne User-Bus oder mit fremder Antwort (andere Felder,
    leerer Zustand, leeres Ergebnis, Zeitstempel keine Zahl) `dienst_unerreichbar`."""
    code, ausgabe = r.lauf(SHOW)
    werte = {}
    for zeile in (ausgabe or "").splitlines():
        schluessel, trenner, wert = zeile.partition("=")
        if trenner:
            werte[schluessel.strip()] = wert.strip()
    if (code != 0 or set(werte) != set(FELDER) or not werte["ActiveState"] or not werte["Result"]
            or not werte["InactiveExitTimestampMonotonic"].isascii() or not werte["InactiveExitTimestampMonotonic"].isdigit()):
        raise kern.Verweigert("dienst_unerreichbar", code=code)
    return werte


def angehalten(werte):
    """Wahr, wenn der Takt gewollt steht: inactive, nachdem er seit dem Start des Dienst-Managers schon lief, oder failed mit Result `timeout`
    (ein Stopp, den systemd nach `TimeoutStopSec` hart beendet hat). Nicht gewollt: inactive und seit dem Start nie gelaufen
    (`InactiveExitTimestampMonotonic` 0), failed mit anderem Ergebnis und jeder andere Zustand."""
    if werte["ActiveState"] == "inactive":
        return int(werte["InactiveExitTimestampMonotonic"]) > 0
    return werte["ActiveState"] == "failed" and werte["Result"] == HARTER_STOPP


def _wert(text):
    return WERT.sub("_", str(text))[:64] or "-"


def zeile_schreiben(ereignis, felder):
    """Hängt eine Zeile an `laufzeit/dauerbetrieb.log` an; nie überschreiben."""
    teile = [kern.jetzt_iso(), ereignis] + [f"{k}={_wert(v)}" for k, v in sorted(felder.items())]
    datei = os.open(kern.laufzeit() / PROTOKOLL, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(datei, (" ".join(teile) + "\n").encode("utf-8"))
    finally:
        os.close(datei)


def stand_lesen():
    try:
        daten = json.loads((kern.laufzeit() / STAND).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return daten if isinstance(daten, dict) else {}


def _takt(r, alt, zeilen):
    """Zustand des Takts nach diesem Durchgang; startet ihn höchstens einmal."""
    if (kern.laufzeit() / EINSPIELEN_MERKER).exists():
        return "einspielen"
    try:
        werte = takt_zustand(r)
    except kern.Verweigert as fehler:
        if alt.get("takt") != "dienst_unerreichbar":
            zeilen.append(("dienst_unerreichbar", {"code": fehler.daten.get("code")}))
        return "dienst_unerreichbar"
    aktiv, unit_datei = werte["ActiveState"], werte["UnitFileState"]
    if aktiv in GELADEN:
        return "laeuft"
    if unit_datei != "enabled":
        if alt.get("takt") != "nicht_enabled":
            zeilen.append(("takt_nicht_enabled", {"vorher": aktiv, "unit": unit_datei}))
        return "nicht_enabled"
    if angehalten(werte):
        if alt.get("takt") != "angehalten":
            zeilen.append(("takt_angehalten", {"vorher": aktiv, "ergebnis": werte["Result"]}))
        return "angehalten"
    code, _ = r.lauf(START)
    if code == 0:
        zeilen.append(("takt_neu_gestartet", {"vorher": aktiv}))
        return "neu_gestartet"
    zeilen.append(("takt_start_fehlgeschlagen", {"vorher": aktiv, "code": code}))
    return "start_fehlgeschlagen"


def durchgang(r=None):
    """Ein Durchgang. Liefert {halter: laeuft | fehlt, halter_pids, takt, zeilen: [Ereignis, …]}."""
    r = r or Rechner()
    belegt = [name for name in AGENT_VARIABLEN if r.umgebung.get(name)]
    if belegt:
        raise kern.Verweigert("nur_dienst", variablen=belegt)
    art = kern.betriebsart()  # über das Modul, damit ein Patch wirkt (wie U8, U10a)
    if art != "wsl":
        raise kern.Verweigert("betriebsart_nicht_wsl", betriebsart=art)
    alt = stand_lesen()
    zeilen = []
    pids = halter_pids(r.proc)
    if pids:
        if alt.get("halter") != pids:
            zeilen.append(("halter_neu", {"pid": ",".join(map(str, pids))}))
    elif alt.get("halter") != "fehlt":
        zeilen.append(("halter_fehlt", {"neustart": "taskplaner"}))
    takt = _takt(r, alt, zeilen)
    for ereignis, felder in zeilen:
        zeile_schreiben(ereignis, felder)
    kern.json_schreiben(kern.laufzeit() / STAND, {"halter": pids or "fehlt", "takt": takt})
    return {"halter": "laeuft" if pids else "fehlt", "halter_pids": pids, "takt": takt, "zeilen": [e for e, _ in zeilen]}


def pruefen(r=None):
    """Für `./firma waechter`: der Durchgang als Eintrag der Liste der Prüfungen. Eine Verweigerung (Agentenlauf, nicht WSL) heißt `uebersprungen` mit
    Grund, nie ein Fehler des Wächters: Außerhalb von WSL gibt es diese Prüfung nicht. Jede andere Ausnahme (FR-330 B2) heißt `fehler` mit der Art der
    Ausnahme, damit der Herzschlag in derselben Liste nicht verloren geht."""
    try:
        return {"name": "dauerbetrieb", "stand": "geprueft"} | durchgang(r)
    except kern.Verweigert as fehler:
        return {"name": "dauerbetrieb", "stand": "uebersprungen", "grund": fehler.grund, "daten": fehler.daten}
    except Exception as fehler:  # noqa: BLE001  der Wächter bricht an der Dauerbetrieb-Prüfung nie ab
        return {"name": "dauerbetrieb", "stand": "fehler", "grund": type(fehler).__name__}
