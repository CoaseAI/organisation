"""Sicherung im Safe State, Prüfung des Archivs, Update des Gerüsts. Dazu der Scan auf Pfade und Secrets, den auch Launcher und Austausch nutzen.

Das Archiv enthält keine Pfade dieses Rechners und keine Secrets. Einspielen macht `bootstrap/spawn.py`.
Pfade dieses Rechners nimmt `bereinigen` unter macOS mit `ABS_PFAD`, unter linux/wsl mit `ABS_PFAD_LINUX` heraus (U15a, gewählt in `_abs_pfad()`); `scan` prüft auf jeder Plattform mit `ABS_PFAD` (strenger erst mit U15c).
"""
import hashlib
import io
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kern

FORMAT = 1
# Erzeugt, ersetzt oder maschinenabhängig. firma.sqlite und nachweis.jsonl kommen als Schnappschuss hinein.
LAUFZEIT_OHNE = {"pruefumgebung", "pruefumgebung.neu", "pruefumgebung.alt", "mcp", "dashboards", "bericht", "austausch", "STOP", "stop_offen", "modell.json", "firma.sqlite", "firma.sqlite-wal", "firma.sqlite-shm", "nachweis.jsonl", "konfiguration.json",
                 "takt-dauer.json", "sitzungen_aktiv",  # Block 5 von 0.13.0: Sperre des laufenden Dauerlaufs, gilt nur für diesen Prozess
                 "is-alive-herzschlag.json",  # S-405: Lebenszeichen von Is-alive, je Durchgang neu
                 "sicherung_pause.json",  # S-1360: die angekündigte Startpause, gilt nur für den laufenden Prozess der Sicherung
                 # 0.14.0, K3: Detaildaten und die Dateien der Läufe (auftrag.md, ergebnis.json) bleiben mindestens 30 Tage und werden danach gelöscht (`detail.pflegen`).
                 # In einem Archiv überlebten sie die Frist. Die Kennzahlen der Läufe stehen in firma.sqlite, die Tageseinträge in der Kette.
                 "detail", "laeufe",
                 "db_sicherungen"}  # RS-04: DB-Kopien vor dem Einspielen, ungeprüft und nur für diesen Rechner (`einspielen._db_sichern`)
# S-1497 (FR-559 B2): Absenderangaben, zurückgehaltener Text und `salz` der Anfragen (`anfrage_eingang.ORDNER`) stehen nie im Archiv, das Agenten lesen können.
# Nur dieser Ordner; der übrige Ordner `pruefung` bleibt in der Sicherung. Nach dem Wiederherstellen fehlt er (internes Dokument).
ANFRAGE_GESPERRT = ("pruefung", "anfrage_gesperrt")
PRUEFUMGEBUNGEN = re.compile(r"pruefumgebung(-3\.[0-9]{1,2})?(\.neu|\.alt)?")  # Eintrag 042: auch die Umgebungen mit fester Python-Version, neu gebaut statt gesichert.
# Bleibt beim Umzug nicht: Git-Name und -Adresse kommen auf dem neuen Rechner aus den Argumenten des Spawn.
# 0.13.0, Block 9: der Ablageort für Pakete mit Go (`aussen.ABLAGE_SCHLUESSEL`), ein Pfad dieses Rechners; auf dem neuen Rechner trägt Gruender ihn neu ein.
# U15b (U11a-3, Umzug WSL): der Pfad der Plist des Takts unter macOS (`einspielen.DienstLaunchd`); unter linux und wsl liest `DienstSystemd` ihn nicht, auf dem
# neuen Rechner gilt `takt_unit`. Ein Archiv vom Mac bringt ihn darum nicht mit.
KONFIG_OHNE = {"git_name", "git_email", "ablage_go", "takt_plist"}
# U15b (Umzug WSL): eigener Weg nur für den Umzug, getrennt von der normalen Sicherung (sie bleibt ohne `detail` und `laeufe`, K3 unverändert).
# Das Umzugsarchiv `sicherung/umzug/umzug-<ts>.tar.gz` trägt genau `laufzeit/detail/` und `laufzeit/laeufe/` und `manifest.json` (Art umzug, je Datei Größe und
# sha256). Eingespielt wird es mit `bootstrap/spawn.py --aus-sicherung <Archiv> --umzug-archiv <Umzugsarchiv>` (`spawn.umzug_einspielen`).
UMZUG_ART = "umzug"
UMZUG_TEILE = ("detail", "laeufe")
UMZUG_PRAEFIX = "umzug-"
# U15c (blinde Prüfung von U15b, Befund medium): Ablage der Umzugsarchive, Unterordner von `sicherung/`. Guard (`guard.UMZUG`) und Sandbox (`denyRead`
# `./sicherung/umzug`, `bootstrap/erzeugen.sandbox`) verdecken ihn jedem Agenten, wie `laufzeit/detail/` (S-616, T-79). Nicht unter `laufzeit/detail/`:
# Dort läse ihn ein Agent mit Leserecht auf das Detailprotokoll, und das nächste Umzugsarchiv nähme das vorige mit.
UMZUG_ABLAGE = "umzug"

# Eine Form für Python und `git grep -E`.
SECRET_ERE = (
    "sk-ant-[A-Za-z0-9_-]{10,}|ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}"
    "|xox[bp]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|(ANTHROPIC_API_KEY|ANTHROPIC_AUTH_TOKEN|AWS_SECRET_ACCESS_KEY)[=:] *[^ $<]+"
)
SECRET = re.compile(SECRET_ERE)
ABS_PFAD = re.compile(r"(?<![\w.-])(/Users/|/home/|/private/(tmp|var)/|/var/folders/|[A-Za-z]:\\Users\\)[^\s\"'`<>|]*")
# U15a (Umzug WSL): nur für bereinigen und austausch_remote unter linux/wsl, zusätzlich /tmp/, /root/ und /mnt/<Laufwerk>/; scan bleibt bei ABS_PFAD bis U15c; offen bleiben /var/tmp, /Volumes, /opt, /media, /srv, /mnt/wslg (OFFEN.md umzug-14)
ABS_PFAD_LINUX = re.compile(r"(?<![\w.-])(/Users/|/home/|/private/(tmp|var)/|/var/folders/|[A-Za-z]:\\Users\\|/tmp/|/root/|/mnt/[A-Za-z]/)[^\s\"'`<>|]*")


def _abs_pfad():
    """U15a (Umzug WSL): `ABS_PFAD` unter macOS, `ABS_PFAD_LINUX` unter linux und wsl. Bei unbekannter Betriebsart (`kern.Verweigert`, etwa natives Windows)
    fail-closed `ABS_PFAD_LINUX`; andere Ausnahmen gehen durch. Bei jedem Aufruf neu, ohne Cache. Nur für bereinigen und austausch_remote; scan nutzt ABS_PFAD
    bis U15c. Checked by: tests/test_sicherung.py (UmzugPfade, UmzugScan)."""
    try:
        art = kern.betriebsart()
    except kern.Verweigert:
        return ABS_PFAD_LINUX
    return ABS_PFAD if art == "macos" else ABS_PFAD_LINUX


# --- Scan -----------------------------------------------------------------

def _eigene_pfade():
    """(Pfad, Ersatz) für den Ordner der Firma und des Nutzers, roh und aufgelöst, längste zuerst."""
    pfade = {}
    for ordner, ersatz in ((str(Path.home()), "~"), (os.environ.get("COASE_HOME"), "<firma>")):
        if ordner and len(ordner) > 1:  # HOME=/ in einem Container träfe sonst jeden Pfad.
            pfade.update({ordner: ersatz, str(Path(ordner).resolve()): ersatz})
    return sorted(pfade.items(), key=lambda p: len(p[0]), reverse=True)


def bereinigen(text):
    """Nimmt Pfade dieses Rechners und Secrets aus Text, der in die Laufzeit geht. Sonst bricht später die Sicherung ab."""
    for pfad, ersatz in _eigene_pfade():
        # S-788 (U3): nur an Pfadgrenzen. Sonst zerstückelt HOME=/tmp den Pfad /private/tmp/… und der Rest geht an ABS_PFAD vorbei.
        # Grenze vorn auch nach \n, \t, \r aus serialisiertem JSON; hinten zählt der Punkt am Satzende, `.bak` nicht.
        grenzen = r"(?:(?<![\w.-])|(?<=\\[ntr]))" + re.escape(pfad.rstrip("/")) + r"(?![\w-]|\.\w)"
        text = re.sub(grenzen, lambda _, e=ersatz: e, text)
    # U15F: Die Weiche (`kern.betriebsart`) nur fragen, wenn das weitere Muster überhaupt trifft. Jeder Treffer von ABS_PFAD ist auch einer von
    # ABS_PFAD_LINUX (gleiche Grenze vorn, gleicher Rest, Teilmenge der Anfänge); ohne Treffer ersetzen beide Muster nichts, das Ergebnis ist dasselbe.
    # So fragt der Guard-Weg (`detail.satz_schreiben`) für einen Befehl wie `ls` die Weiche nie (Zusage U8:k8). Trifft das Muster, gilt `_abs_pfad()`
    # unverändert, ohne Cache. Checked by: tests/test_sicherung.py (UmzugWeiche), tests/test_guard.py (U8LinuxGuard.test_u8_betriebsart_fehler_sperrt).
    if ABS_PFAD_LINUX.search(text):
        text = _abs_pfad().sub("<pfad>", text)
    return SECRET.sub("<entfernt>", text)


def scan(daten):
    """Liefert die Arten der Treffer in Bytes, nie den Treffer selbst."""
    text = daten.decode("utf-8", errors="replace")
    arten = []
    if any(pfad in text for pfad, _ in _eigene_pfade()) or ABS_PFAD.search(text):
        arten.append("absoluter_pfad")
    if SECRET.search(text):
        arten.append("secret")
    return arten


def scan_dateien(ordner):
    """Scannt alle Dateien unter `ordner`. Liefert [{datei, arten}] mit relativen Namen."""
    ordner = Path(ordner)
    treffer = []
    for datei in sorted(ordner.rglob("*")):
        if datei.is_symlink():
            treffer.append({"datei": datei.relative_to(ordner).as_posix(), "arten": ["symlink"]})
        elif datei.is_file():
            arten = scan(datei.read_bytes())
            if arten:
                treffer.append({"datei": datei.relative_to(ordner).as_posix(), "arten": arten})
    return treffer


# --- Git ------------------------------------------------------------------

# Härtung zu 054 (Prüfung zu 054, Befunde 2 und 3): Kein git der Plattform in einem Produkt geht ans Netz oder startet einen fsmonitor. Ein Partial Clone
# (`extensions.partialClone`, ein Remote mit `promisor`) holte ein fehlendes Objekt von selbst nach (lazy fetch) und startete dafür einen Remote-Helfer mit
# Gruenders Anmeldung; `git status` steigt in jedes befüllte Untermodul ab und startete dort dessen `core.fsmonitor` (beides nachgestellt mit git 2.53).
# `GIT_NO_LAZY_FETCH` unterdrückt das Nachholen, `protocol.allow=never` sperrt jedes Protokoll außer dem Dateiprotokoll (auch wo git die Variable nicht kennt),
# `core.fsmonitor=false` den fsmonitor. Über `GIT_CONFIG_COUNT` statt `-c`: So gilt es für jeden Aufruf, ohne dass ein Aufrufer es vergisst, und auch die
# Kindprozesse von git erben es (etwa das `status` im Untermodul). Ein `-c` des Aufrufers geht vor, die Konfiguration des Produkts nicht.
# Nachprüfung der Härtung zu 054: `fetch`, `merge` und `commit` starten danach die Auto-Wartung (`git maintenance run --auto`), deren gc und geometrischer
# Repack `gc.recentObjectsHook` aus der Konfiguration des Produkts über die Shell ausführen (nachgestellt mit git 2.53; ohne `gc.autoDetach=false` abgetrennt,
# über den Aufruf hinaus). `maintenance.auto=false` schaltet die Auto-Wartung ganz ab, `gc.auto=0` dazu das gc (doppelt hält besser). `gc.auto=0` allein reicht
# nicht: Mit `maintenance.strategy=geometric` im Produkt lief der Hook trotzdem. Kein Aufruf der Plattform braucht die Auto-Wartung; das Aufräumen bleibt
# Gruenders eigenem git.
GIT_OHNE_NETZ = (("protocol.allow", "never"), ("protocol.file.allow", "always"), ("core.fsmonitor", "false"), ("maintenance.auto", "false"), ("gc.auto", "0"))
# Blinde Prüfung 0.13.0, R1-1: Ersatzobjekte (`refs/replace/*`) und Grafts (`info/grafts`) ändern die Eltern, die git einem Commit gibt. Ein Skript mit
# Schreibrecht auf `produkte/<p>/.git` (e049-19) machte so den alten Stand einer Story zum Elter von main: merge-base, diff-tree und merge-tree rechneten auf
# dem gefälschten Graphen, der Takt baute einen Merge ohne den Inhalt der Story, und `merge-base --is-ancestor` (Bericht, Vorspulen) folgte ihm auch.
# `GIT_NO_REPLACE_OBJECTS` schaltet die Ersatzobjekte ab (dokumentiert). Die Grafts schaltet es nicht ab (nachgestellt mit git 2.53); dafür zeigt
# `GIT_GRAFT_FILE` auf einen Pfad, den es nicht gibt (nicht dokumentiert, mit git 2.53 nachgestellt: git liest dann keine Grafts und schweigt). Für `shallow`
# gibt es keinen Schalter; den und alle drei als Datei verweigert `prueflauf._git_befunde` (doppelt hält besser). Kein git der Plattform braucht sie.
GIT_OHNE_GRAFTS = os.path.join(os.devnull, "keine-grafts")
# Nachprüfung zu 0.13.0, N-1 (Rest von R1-1): Auch eine gefälschte `objects/info/commit-graph` (oder Kette unter `objects/info/commit-graphs/`) gibt einem
# Commit andere Eltern; git liest die Eltern dann aus der Datei, nicht aus dem Objekt, und prüft das nicht (nachgestellt mit git 2.53: merge-base lieferte den
# alten Stand der Story, der Takt baute einen Merge ohne ihren Inhalt). `core.commitGraph=false` schaltet das Lesen ab, auch für eine Kette (nachgestellt).
# Es gilt in jeder Umgebung, auch mit `netz` (Update, Austausch). Kein git der Plattform braucht die Datei, sie macht nur schneller. Ein überschriebenes loses
# Objekt hält es nicht: dafür `git fsck` vor dem Einarbeiten und Vorspulen (`integration.objekte_pruefen`).
GIT_IMMER = (("core.commitGraph", "false"),)
# Blinde Sicherheitsprüfung 0.15.0, sicherheit-b-3 (OFFEN.md o0150-b5): Ohne `netz` liest kein git der Plattform die Konfiguration des Menschen
# (`~/.gitconfig`, `$XDG_CONFIG_HOME/git/config`) oder des Systems (`/etc/gitconfig`) und keine Attribute oder Ausschlüsse außerhalb des Repos. Sonst griffe
# etwa ein Smudge-Filter aus Gruenders globaler Konfiguration bei `git archive` (`prueflauf._export`) oder `read-tree -u` (Einarbeiten, Rücknahme) auf Inhalt, den
# ein Agent über `.gitattributes` einem Filter zuordnet, und liefe mit Gruenders Rechten. `GIT_CONFIG_GLOBAL` auf das Nullgerät ersetzt beide globalen Dateien,
# `GIT_CONFIG_NOSYSTEM` und `GIT_ATTR_NOSYSTEM` schalten System-Konfiguration und System-Attribute ab. `core.attributesFile` und `core.excludesFile` auf das
# Nullgerät (`GIT_OHNE_FREMDE`) schalten auch ihre Vorgaben unter `$XDG_CONFIG_HOME/git/` ab, die ohne Schlüssel gelten (nachgestellt mit git 2.53).
# Keine Identität geht verloren: Commits der Plattform setzen sie mit `-c` (`integration._merge_konfig`, `werkstatt._konfig`) oder lokal im Repo
# (`produkt anlegen`, Austausch); ein Reflog ohne `user.*` trägt die Vorgabe von git (Konto und Rechnername).
# S-779: `attr.tree` im Produkt liest Attribute aus einem beliebigen Baum, etwa `* merge=union`. Der leere Wert überschreibt es: git übergeht einen Wert aus
# der Konfiguration, der keinen Baum nennt, und liest die Attribute wie ohne den Schlüssel. Den Schlüssel verweigert dazu `prueflauf.GIT_UNSICHER`.
GIT_OHNE_FREMDE = (("core.attributesFile", os.devnull), ("core.excludesFile", os.devnull), ("attr.tree", ""))
GIT_OHNE_FREMDE_VARIABLEN = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_ATTR_NOSYSTEM": "1"}


def git_umgebung(netz=False):
    """Umgebung für git: ohne geerbte GIT_*-Variablen, ohne Rückfragen, ohne Ersatzobjekte und Grafts (R1-1) und ohne commit-graph (`GIT_IMMER`, N-1),
    beides auch mit `netz`. Ohne `netz` dazu `GIT_NO_LAZY_FETCH=1` und `GIT_OHNE_NETZ`, und ohne Konfiguration und Attribute des Menschen und des Systems
    (`GIT_OHNE_FREMDE_VARIABLEN`, `GIT_OHNE_FREMDE`, sicherheit-b-3); so läuft jedes git der Plattform in einem Produkt (`prueflauf._git` samt
    `integration._git`, `prueflauf._export`, `prueflauf._konfiguration`, `backlog._arbeitsbaum`, `werkstatt._git`, `aussen`, `git` hier für
    `./firma sichern` und `update` ohne den Fetch).
    `netz=True` nur für den Fetch des Gerüsts in `update` und für Klon, Pull und Push des Austauschs. Dort bleiben globale und System-Konfiguration: Die
    Anmeldung beim Remote braucht Gruenders Credential-Helper (`credential.helper` steht dort, unter macOS etwa in der System-Konfiguration von git), auch
    `url.*.insteadOf` und Proxy-Einstellungen. Der Inhalt kommt dort aus Gruenders eigenen Remotes (Gerüst, Austausch), nicht aus einem Arbeitsbaum eines
    Agenten. Die Paare zählen fortlaufend (`GIT_CONFIG_KEY_<n>`): ohne `netz` erst `GIT_OHNE_NETZ`, dann `GIT_OHNE_FREMDE`, dann `GIT_IMMER`, mit `netz`
    nur `GIT_IMMER`; geerbte Paare fallen mit den übrigen GIT_*-Variablen weg."""
    umgebung = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    umgebung["GIT_TERMINAL_PROMPT"] = "0"
    umgebung["GIT_NO_REPLACE_OBJECTS"] = "1"
    umgebung["GIT_GRAFT_FILE"] = GIT_OHNE_GRAFTS
    paare = GIT_IMMER
    if not netz:
        umgebung["GIT_NO_LAZY_FETCH"] = "1"
        umgebung.update(GIT_OHNE_FREMDE_VARIABLEN)
        paare = (*GIT_OHNE_NETZ, *GIT_OHNE_FREMDE, *GIT_IMMER)
    umgebung["GIT_CONFIG_COUNT"] = str(len(paare))
    for nummer, (schluessel, wert) in enumerate(paare):
        umgebung[f"GIT_CONFIG_KEY_{nummer}"], umgebung[f"GIT_CONFIG_VALUE_{nummer}"] = schluessel, wert
    return umgebung


def git(*argumente, ordner=None, pruefen=True, netz=False):
    """Git über `git_umgebung`: ohne geerbte GIT_*-Variablen, ohne Rückfragen und ohne Netz. Nutzt die Anmeldung des Menschen auf diesem Rechner, liest sie
    aber nicht; ans Netz nur mit `netz=True`."""
    fertig = subprocess.run(["git", *argumente], cwd=ordner, env=git_umgebung(netz), capture_output=True, text=True, encoding="utf-8", errors="replace",
                            stdin=subprocess.DEVNULL)
    if pruefen and fertig.returncode != 0:
        # Die Meldung kann Pfade enthalten, also nur auf stderr, nie in die Antwort.
        print(fertig.stderr, file=sys.stderr)
        raise kern.Verweigert("git_fehler", befehl=argumente[0])
    return fertig


def _hat_commits(repo):
    return bool(git("for-each-ref", "--format=%(objectname)", ordner=repo).stdout.strip())


def _repo_secrets(repo):
    """Sucht Secret-Muster in den Spitzen aller Referenzen. Die Geschichte davor deckt der Scan nicht ab."""
    spitzen = sorted(set(git("for-each-ref", "--format=%(objectname)", ordner=repo).stdout.split()))
    if not spitzen:
        return []
    fertig = git("grep", "-I", "-l", "-E", SECRET_ERE, *spitzen, ordner=repo, pruefen=False)
    return sorted({zeile.split(":", 1)[1] for zeile in fertig.stdout.splitlines() if ":" in zeile})


def _bundle(repo, ziel):
    git("bundle", "create", str(ziel), "--all", ordner=repo)


# --- Safe State -----------------------------------------------------------

def safe_state_pruefen():
    """Ein Skript meldet Safe State, nicht ein Agent: kein Prozess und keine gültige Sperre."""
    import launcher

    launcher.aufraeumen()
    with kern.lesen() as db:
        sperren = [dict(z) for z in db.execute("SELECT agent, gegenstand, run FROM sperren WHERE ablauf > ?", (kern.jetzt_iso(),))]
    laeufe = [a["run"] for a in launcher.aktive_laeufe()]
    return {"sicher": not sperren and not laeufe, "sperren": sperren, "laeufe": laeufe}


def _stop_loesen(marke):
    """Nur die eigene Marke. Wer während der Sicherung den Kill-Switch drückt, überschreibt sie, und STOP bleibt stehen.
    Liefert True nur, wenn die Marke entfernt wurde."""
    if not marke:
        return False
    try:
        if kern.stop_pfad().read_text(encoding="utf-8") == marke:
            kern.stop_pfad().unlink()
            return True
    except OSError:
        pass
    return False


class _Sigterm(BaseException):
    """SIGTERM während der Sicherung. BaseException, damit kein `except Exception` darunter den Abbruch verschluckt."""


@contextmanager
def _abbruch_abfangen():
    """S-1695: Bei SIGTERM nimmt die Sicherung nur ihre eigene STOP-Marke zurück und verweigert mit `sicherung_abgebrochen`, `stop_zurueckgenommen` sagt, ob
    eine Marke entfernt wurde. Die Marke steht in `eigene["marke"]`, bevor sie geschrieben wird; der Handler löst sie sofort, also auch dann, wenn das
    Aufräumen danach hart beendet wird. Ein zweites SIGTERM unterbricht das Aufräumen nicht. Gegen SIGKILL hilft das nicht. Außerhalb des Hauptthreads
    lässt sich kein Handler setzen, dann bleibt der vorhandene. Checked by: tests/test_sicherung_abbruch.py."""
    eigene = {"marke": None, "zurueckgenommen": False}

    def abbrechen(nummer, rahmen):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        eigene["zurueckgenommen"] = _stop_loesen(eigene["marke"])
        raise _Sigterm

    vorher = signal.getsignal(signal.SIGTERM)
    try:
        signal.signal(signal.SIGTERM, abbrechen)
        gesetzt = True
    except ValueError:
        gesetzt = False
    try:
        yield eigene
    except _Sigterm:
        daten = {"stop_zurueckgenommen": eigene["zurueckgenommen"]}
        fehler = kern.Verweigert("sicherung_abgebrochen", signal="SIGTERM", **daten)
        fehler.kette = daten
        raise fehler from None
    finally:
        if gesetzt:
            signal.signal(signal.SIGTERM, vorher if vorher is not None else signal.SIG_DFL)


def _safe_state_herstellen(frist_s, eigene=None):
    """Setzt STOP und wartet. Liefert die eigene Marke, oder None, wenn STOP schon vorher stand. `eigene` (aus `_abbruch_abfangen`) bekommt die Marke
    schon vor dem Warten."""
    marke = None
    if not kern.stop_aktiv():
        marke = f"sicherung {kern.jetzt_iso()} {os.getpid()}\n"
        if eigene is not None:
            eigene["marke"] = marke
        kern.text_schreiben(kern.stop_pfad(), marke)
    ende = time.monotonic() + frist_s
    stand = safe_state_pruefen()
    while not stand["sicher"] and time.monotonic() < ende:
        time.sleep(0.2)
        stand = safe_state_pruefen()
    if not stand["sicher"]:
        _stop_loesen(marke)
        raise kern.Verweigert("kein_safe_state", laeufe=stand["laeufe"], sperren=len(stand["sperren"]))
    return marke


# --- Angekündigte Startpause (S-1360, ADR 157) ------------------------------
# Nur die tägliche Sicherung (`dauersicherung.py`) kündigt sich an. Solange die Marke gilt, beginnt der Takt keine Arbeit (`takt._starten`, `takt._einmal`);
# laufende Arbeit geht zu Ende, STOP bleibt aus. Die Marke ist kein STOP und ersetzt ihn nicht: Sie hält nur den Takt an und hebt nichts auf. Sie gilt nur,
# solange der Prozess lebt, der sie gesetzt hat (PID und Startzeit), und höchstens bis zur Obergrenze; bei Absturz endet sie also ohne Handgriff. Kein Verb und
# kein Werkzeug setzt oder verlängert sie, und `laufzeit/` schreibt kein Agent.
PAUSE_DATEI = "sicherung_pause.json"
PAUSE_GRUND = "sicherung_angekuendigt"  # Grund, mit dem der Takt eine Arbeit überspringt
PAUSE_OBERGRENZE_S = 30 * 60
PAUSE_TAKT_S = 1.0


def _startpause_lesen():
    try:
        daten = json.loads((kern.laufzeit() / PAUSE_DATEI).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return daten if isinstance(daten, dict) else {}


def startpause_gueltig():
    """Gilt gerade eine angekündigte Startpause? Liest nur. Ohne Datei, unlesbar, ohne lebenden Prozess, abgelaufen oder mit einem Ablauf weiter als die
    Obergrenze voraus: nein. Checked by: tests/test_sicherung_startpause.py."""
    daten = _startpause_lesen()
    if not daten:
        return False
    import launcher
    try:
        rest = (kern.zeit_lesen(daten["ablauf"]) - kern.jetzt()).total_seconds()
        return 0 < rest <= PAUSE_OBERGRENZE_S and bool(launcher.start_gleich(daten["pid"], daten.get("start"), daten.get("start_genau")))
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, kern.Verweigert):
        return False


def _startpause_ankuendigen():
    """Setzt die Marke für diesen Prozess und liefert ihre Kennung."""
    import launcher
    kennung = uuid.uuid4().hex
    start, genau = launcher.startzeit(os.getpid())
    ablauf = (kern.jetzt() + timedelta(seconds=PAUSE_OBERGRENZE_S)).isoformat(timespec="seconds")
    kern.json_schreiben(kern.laufzeit() / PAUSE_DATEI, {"kennung": kennung, "pid": os.getpid(), "start": start, "start_genau": genau, "ablauf": ablauf})
    return kennung


def _startpause_beenden(kennung):
    """Nur die eigene Marke."""
    if _startpause_lesen().get("kennung") == kennung:
        (kern.laufzeit() / PAUSE_DATEI).unlink(missing_ok=True)


def _warten(sekunden):
    """Naht für Tests."""
    time.sleep(sekunden)


def _auslaufen_lassen():
    """Wartet, bis kein Lauf, keine Sperre und keine Arbeit des Takts mehr aktiv ist, höchstens bis zur Obergrenze. Ein STOP, den jemand setzt, oder eine Marke,
    die nicht mehr gilt, beendet das Warten; danach geht es wie ohne Ankündigung weiter (`_safe_state_herstellen`)."""
    import einspielen
    ende = time.monotonic() + PAUSE_OBERGRENZE_S
    while not kern.stop_aktiv() and time.monotonic() < ende and startpause_gueltig():
        if safe_state_pruefen()["sicher"] and not einspielen.laufende_arbeit():
            return
        _warten(PAUSE_TAKT_S)


# --- Sichern --------------------------------------------------------------

def _laufzeit_kopieren(ziel):
    """Schnappschuss der Laufzeit. Die Transaktion hält auch Schreiber fern, die der Launcher nicht kennt, etwa eine interaktive Session."""
    laufzeit = kern.laufzeit()
    for pfad in sorted(laufzeit.rglob("*")):
        relativ = pfad.relative_to(laufzeit)
        if relativ.parts[:2] == ANFRAGE_GESPERRT or relativ.parts[0] in LAUFZEIT_OHNE or PRUEFUMGEBUNGEN.fullmatch(relativ.parts[0]) or pfad.is_symlink() or not pfad.is_file() or pfad.name.endswith(".tmp"):
            continue
        (ziel / relativ).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pfad, ziel / relativ)
    konfig = {k: v for k, v in _konfig_roh().items() if k not in KONFIG_OHNE}
    if _abs_pfad().search(str(konfig.get("austausch_remote", ""))) or str(konfig.get("austausch_remote", "")).startswith("/"):
        konfig.pop("austausch_remote")  # Ein lokaler Pfad gilt nur auf diesem Rechner.
    kern.json_schreiben(ziel / "konfiguration.json", konfig)
    with kern.transaktion():
        if kern.nachweis_pfad().exists():
            shutil.copyfile(kern.nachweis_pfad(), ziel / "nachweis.jsonl")
        with kern.lesen() as quelle:
            kopie = sqlite3.connect(ziel / "firma.sqlite")
            try:
                quelle.backup(kopie)
            finally:
                kopie.close()
    # VACUUM wirft freie Seiten weg, sonst blieben dort alte Inhalte für Scan und Archiv.
    kopie = sqlite3.connect(ziel / "firma.sqlite")
    try:
        kopie.execute("PRAGMA journal_mode=DELETE")
        kopie.execute("VACUUM")
    finally:
        kopie.close()


def _konfig_roh():
    pfad = kern.konfiguration_pfad()
    return json.loads(pfad.read_text(encoding="utf-8")) if pfad.exists() else {}


def _sha256(pfad):
    return hashlib.sha256(Path(pfad).read_bytes()).hexdigest()


def _tar_filter(info):
    """Kein Benutzername und keine Benutzernummer dieses Rechners im Archiv."""
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def _bauen(arbeit):
    """Füllt den Ordner `arbeit` mit laufzeit/, postfach/, Bundles. Liefert (Commit, leere Repos, Scan-Treffer)."""
    home = kern.home()
    (arbeit / "laufzeit").mkdir()
    _laufzeit_kopieren(arbeit / "laufzeit")
    if (home / "postfach").exists():
        shutil.copytree(home / "postfach", arbeit / "postfach", symlinks=True)
    geruest = kern.geruest()
    if not (geruest / ".git").exists():
        raise kern.Verweigert("geruest_kein_repo")
    commit = git("rev-parse", "HEAD", ordner=geruest).stdout.strip()
    treffer = [{"datei": f"geruest.bundle:{d}", "arten": ["secret"]} for d in _repo_secrets(geruest)]
    _bundle(geruest, arbeit / "geruest.bundle")
    leer = []
    produkte = home / "produkte"
    for repo in sorted(produkte.iterdir()) if produkte.exists() else []:
        if not (repo / ".git").exists():
            continue
        if not _hat_commits(repo):
            leer.append(repo.name)
            continue
        treffer += [{"datei": f"produkte/{repo.name}.bundle:{d}", "arten": ["secret"]} for d in _repo_secrets(repo)]
        (arbeit / "produkte").mkdir(exist_ok=True)
        _bundle(repo, arbeit / "produkte" / f"{repo.name}.bundle")
    # Bundles sind komprimiert, sie prüft oben _repo_secrets. Alles andere wird roh gelesen.
    bundles = {arbeit / "geruest.bundle", *(arbeit / "produkte").glob("*.bundle")}
    return commit, leer, treffer + [t for t in scan_dateien(arbeit) if arbeit / t["datei"] not in bundles]


# S-1250 (OPL-275): Die JUnit-XML der Messläufe (`laufzeit/messlauf_junit/ML-<n>.xml`) nennen den Pfad der Prüfumgebung. Nur dieser eine Treffer (Art
# absoluter_pfad, keine andere Art, kein anderer Ordner) bricht die Sicherung nicht ab; die Prüfsumme der rohen XML (S-532) bleibt unverändert. Still
# bleibt es nicht: Das Manifest nennt jede Datei unter `pfad_dateien`. Secret, Symlink und Pfad-Treffer anderswo verweigern wie zuvor.
JUNIT_ORDNER = "laufzeit/messlauf_junit/"
JUNIT_NAME = re.compile(r"ML-[0-9]+\.xml")


def _junit_pfade_vermerken(treffer):
    """(Treffer ohne den erlaubten Altbestand, Namen der vermerkten Dateien)."""
    uebrig, vermerkt = [], []
    for t in treffer:
        datei = t["datei"]
        if (t["arten"] == ["absoluter_pfad"] and datei.startswith(JUNIT_ORDNER) and "/" not in datei[len(JUNIT_ORDNER):]
                and JUNIT_NAME.fullmatch(datei[len(JUNIT_ORDNER):])):
            vermerkt.append(datei)
        else:
            uebrig.append(t)
    return uebrig, sorted(vermerkt)


# S-1358 (OPL-374, ADR 156): Altbestand in `messlaeufe.ausgabe`, dessen einzige Trefferart absoluter_pfad ist, bricht die Sicherung nicht ab. Der Scan liest
# firma.sqlite als eine Datei; darum prüft eine Wegwerf-Kopie ohne genau diese Zellen, ob der Rest sauber ist, roh und je Zelle. Archiviert wird die unveränderte Datenbank.
# Secret (in der Zelle oder sonst), jede andere Spalte, Tabelle oder Datei verweigern wie zuvor. Das Manifest nennt die Läufe unter `pfad_messlaeufe`.
DB_DATEI = "laufzeit/firma.sqlite"
MESSLAUF_KENNUNG = re.compile(r"ML-[0-9]+")


def _zellen_arten(db):
    """Arten der Treffer in allen Text- und Blob-Zellen aller Tabellen, jede Zelle für sich. SQLite legt Spalten ohne Trenner hintereinander ab: Aus `rot` und
    `/home/…` wird roh `rot/home/…`, die Grenze vorn in ABS_PFAD greift dann nicht, und der rohe Scan übersieht den Pfad. `db` liefert Bytes (`text_factory`)."""
    arten = set()
    for (tabelle,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        name = tabelle.decode("utf-8").replace('"', '""')
        for zeile in db.execute(f'SELECT * FROM "{name}"'):
            for zelle in zeile:
                if isinstance(zelle, bytes):
                    arten.update(scan(zelle))
    return arten


def _messlauf_pfade_vermerken(arbeit, treffer):
    """(Treffer ohne den erlaubten Altbestand, ML-Kennungen der vermerkten Zeilen)."""
    eintrag = next((t for t in treffer if t["datei"] == DB_DATEI), None)
    if eintrag is None or eintrag["arten"] != ["absoluter_pfad"]:
        return treffer, []
    vermerkt = []
    with tempfile.TemporaryDirectory(prefix=".bau-", dir=arbeit.parent) as ordner:  # neben `arbeit`, nie im Archiv
        probe = Path(ordner) / "firma.sqlite"
        shutil.copyfile(arbeit / DB_DATEI, probe)
        db = sqlite3.connect(probe)
        try:
            db.text_factory = bytes
            for rowid, kennung, ausgabe in db.execute("SELECT rowid, id, ausgabe FROM messlaeufe WHERE typeof(ausgabe) = 'text'").fetchall():
                arten = scan(ausgabe)
                if "secret" in arten:  # auch dann, wenn der rohe Scan es über eine Seitengrenze nicht sah
                    return [t if t is not eintrag else {"datei": DB_DATEI, "arten": ["absoluter_pfad", "secret"]} for t in treffer], []
                kennung = kennung.decode("utf-8", errors="replace")
                if arten == ["absoluter_pfad"] and MESSLAUF_KENNUNG.fullmatch(kennung):
                    db.execute("UPDATE messlaeufe SET ausgabe = '' WHERE rowid = ?", (rowid,))
                    vermerkt.append(kennung)
            db.commit()
            db.execute("VACUUM")  # sonst stünde der alte Inhalt noch auf freien Seiten
            rest = _zellen_arten(db)
        finally:
            db.close()
        rest |= set(scan(probe.read_bytes()))
        if rest:
            return [t if t is not eintrag else {"datei": DB_DATEI, "arten": sorted({"absoluter_pfad"} | rest)} for t in treffer], []
    return [t for t in treffer if t is not eintrag], sorted(vermerkt, key=lambda k: int(k[3:]))


@kern.antwortet
def sichern(frist_s=60, ankuendigen=False):
    """Safe State, dann Archiv `sicherung/firma-<ts>.tar.gz`. Bei einem Treffer des Scans entsteht kein Archiv.
    S-1360: `ankuendigen` setzt nur die tägliche Sicherung. Dann erst die Startpause und Warten, bis nichts mehr läuft (höchstens PAUSE_OBERGRENZE_S), danach
    der Safe State wie sonst. Die Startpause endet, sobald STOP steht oder die Sicherung verweigert.
    S-1695: SIGTERM verweigert mit `sicherung_abgebrochen` und nimmt die eigene STOP-Marke zurück (`_abbruch_abfangen`)."""
    m = kern.modell()
    with _abbruch_abfangen() as eigene:
        pause = _startpause_ankuendigen() if ankuendigen else ""
        try:
            if pause:
                _auslaufen_lassen()
            marke = _safe_state_herstellen(frist_s, eigene)
        finally:
            if pause:
                _startpause_beenden(pause)
        try:
            return _sichern_im_safe_state(m)
        finally:
            _stop_loesen(marke)


def _sichern_im_safe_state(m, vor_dem_archiv=None):
    """Der Rumpf von `sichern`, im schon hergestellten Safe State (U15c: auch aus `umzug_sichern`, im selben Safe State). `vor_dem_archiv` läuft nach dem
    Schnappschuss (`_bauen`) und vor dem Archiv; eine Weigerung dort lässt kein Archiv entstehen."""
    kette = kern.kette_pruefen()
    if not kette["ok"]:
        raise kern.Verweigert("kette_defekt", fehler=kette["fehler"])
    ablage = kern.home() / "sicherung"
    ablage.mkdir(exist_ok=True)
    arbeit = Path(tempfile.mkdtemp(prefix=".bau-", dir=ablage))
    try:
        commit, leer, treffer = _bauen(arbeit)
        treffer, junit_pfade = _junit_pfade_vermerken(treffer)
        treffer, messlauf_pfade = _messlauf_pfade_vermerken(arbeit, treffer)
        if vor_dem_archiv is not None:
            vor_dem_archiv()
        if treffer:
            raise kern.Verweigert("scan_treffer", treffer=treffer)
        pruefsummen = {d.relative_to(arbeit).as_posix(): _sha256(d) for d in sorted(arbeit.rglob("*")) if d.is_file()}
        manifest = {
            "format": FORMAT, "version": str(m.get("organisation", {}).get("version", "")), "commit": commit, "erstellt": kern.jetzt_iso(),
            "hash_kopf": kette["kopf"], "eintraege": kette["eintraege"], "pruefsummen": pruefsummen, "leere_repos": leer,
        }
        if junit_pfade:
            manifest["pfad_dateien"] = junit_pfade
        if messlauf_pfade:
            manifest["pfad_messlaeufe"] = messlauf_pfade
        roh = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
        arten = scan(roh)
        if arten:
            raise kern.Verweigert("scan_treffer", treffer=[{"datei": "manifest.json", "arten": arten}])
        name = f"firma-{kern.jetzt().strftime('%Y%m%dT%H%M%SZ')}.tar.gz"
        bau = ablage / f".{name}.tmp"
        with tarfile.open(bau, "w:gz") as archiv:
            info = tarfile.TarInfo("manifest.json")
            info.size = len(roh)
            info.mtime = int(time.time())
            archiv.addfile(_tar_filter(info), io.BytesIO(roh))
            for relativ in pruefsummen:
                archiv.add(arbeit / relativ, arcname=relativ, recursive=False, filter=_tar_filter)
        os.replace(bau, ablage / name)
    finally:
        shutil.rmtree(arbeit, ignore_errors=True)
        for rest in ablage.glob(".firma-*.tmp"):
            rest.unlink(missing_ok=True)
    sha = _sha256(ablage / name)
    kern.nachweis("sicherung.sichern", {"archiv": name, "sha256": sha, "hash_kopf": kette["kopf"], "dateien": len(pruefsummen)}, akteur="sicherung")
    return {"id": name, "archiv": f"sicherung/{name}", "sha256": sha, "hash_kopf": kette["kopf"], "dateien": len(pruefsummen), "leere_repos": leer}


# --- Umzug (U15b) ----------------------------------------------------------

def _umzug_kopieren(ziel):
    """U15b: kopiert `laufzeit/detail/` und `laufzeit/laeufe/` nach `ziel/laufzeit/…`, ohne Verknüpfungen zu folgen. Liefert (Ordner, Treffer) mit relativen
    Namen ab dem Ordner der Firma. Eine Verknüpfung oder etwas anderes als Datei und Ordner ist ein Treffer (nicht still übergangen, sonst wäre die Kopie
    nicht vollständig); `.tmp` sind halb geschriebene Dateien und bleiben weg wie in `_laufzeit_kopieren`."""
    laufzeit = kern.laufzeit()
    ordner, treffer = [], []
    for teil in UMZUG_TEILE:
        wurzel = laufzeit / teil
        if wurzel.is_symlink():
            treffer.append({"datei": f"laufzeit/{teil}", "arten": ["symlink"]})
            continue
        if not wurzel.is_dir():
            continue
        ordner.append(f"laufzeit/{teil}")
        (ziel / "laufzeit" / teil).mkdir(parents=True, exist_ok=True)
        for oben, unterordner, dateien in os.walk(wurzel, followlinks=False):
            for name in sorted(unterordner + dateien):
                pfad = Path(oben) / name
                relativ = "laufzeit/" + pfad.relative_to(laufzeit).as_posix()
                if pfad.is_symlink():
                    treffer.append({"datei": relativ, "arten": ["symlink"]})
                elif pfad.is_dir():
                    ordner.append(relativ)
                    (ziel / relativ).mkdir(parents=True, exist_ok=True)
                elif not pfad.is_file():
                    treffer.append({"datei": relativ, "arten": ["keine_datei"]})
                elif not name.endswith(".tmp"):
                    shutil.copyfile(pfad, ziel / relativ)
    return ordner, treffer


def _umzug_stand():
    """U15c: was `_umzug_kopieren` jetzt nähme, ohne zu kopieren: (Ordner, {Name: sha256}) mit Namen ab dem Ordner der Firma. Eine Verknüpfung oder eine Datei
    anderer Art steht mit None darin (sie wäre ein Treffer gewesen)."""
    laufzeit = kern.laufzeit()
    ordner, dateien = [], {}
    for teil in UMZUG_TEILE:
        wurzel = laufzeit / teil
        if wurzel.is_symlink():
            dateien[f"laufzeit/{teil}"] = None
            continue
        if not wurzel.is_dir():
            continue
        ordner.append(f"laufzeit/{teil}")
        for oben, unterordner, namen in os.walk(wurzel, followlinks=False):
            for name in sorted(unterordner + namen):
                pfad = Path(oben) / name
                relativ = "laufzeit/" + pfad.relative_to(laufzeit).as_posix()
                if pfad.is_symlink() or not (pfad.is_dir() or pfad.is_file()):
                    dateien[relativ] = None
                elif pfad.is_dir():
                    ordner.append(relativ)
                elif not name.endswith(".tmp"):
                    dateien[relativ] = hashlib.sha256(pfad.read_bytes()).hexdigest()
    return ordner, dateien


def _umzug_unveraendert(ordner, dateien):
    """U15c (blinde Prüfung von U15b, Befund low): Nach dem Schnappschuss der normalen Sicherung im selben Safe State müssen `laufzeit/detail/` und
    `laufzeit/laeufe/` genau so dastehen wie im Umzugsarchiv. Sonst hätte ein Tag im Umzugsarchiv eine Lücke gegenüber der Kette der Sicherung (etwa einen
    späteren `detail.tag` mit anderem sha256): REFUSED `umzug_daten_geaendert` {abweichend: Anzahl}, ohne Namen."""
    jetzt_ordner, jetzt_dateien = _umzug_stand()
    soll = {name: angabe["sha256"] for name, angabe in dateien.items()}
    abweichend = len(set(jetzt_ordner) ^ set(ordner)) + sum(1 for name in set(soll) | set(jetzt_dateien) if soll.get(name) != jetzt_dateien.get(name))
    if abweichend:
        raise kern.Verweigert("umzug_daten_geaendert", abweichend=abweichend)


@kern.antwortet
def umzug_sichern(frist_s=60, mensch="gruender"):
    """U15b: `./firma sicherung umzug --mensch gruender`. Im Safe State (wie `sichern`) ein eigenes Archiv `sicherung/umzug/umzug-<ts>.tar.gz` nur mit
    `laufzeit/detail/` und `laufzeit/laeufe/`, für genau einen Umzug auf einen neuen Rechner. Die normale Sicherung bleibt ohne beides (K3). Nur der Gründer
    im eigenen Terminal (`handlung_weg.lesen_nur_terminal`, wie `./firma detail`): Das Archiv trägt die Detaildaten, die sonst nur er liest.
    U15c, Befund medium: Die Ablage `sicherung/umzug/` (`UMZUG_ABLAGE`) verdecken Guard und Sandbox jedem Agenten; ist `sicherung` oder die Ablage eine
    Verknüpfung, verweigert der Aufruf vor dem Safe State (`umzug_ablage_verknuepfung`), denn dann läge das Archiv woanders.

    Manifest `manifest.json`: {format, art umzug, version, erstellt, hash_kopf, eintraege, ordner, dateien {Name: {groesse, sha256}}, pfad_dateien}. Der
    Scan verweigert bei einem Secret, einer Verknüpfung oder einer Datei anderer Art (`scan_treffer`, nur Stelle und Art). Absolute Pfade dieses Rechners
    bleiben im Inhalt (Festlegung 4): `bereinigen` änderte die Bytes, dann passten `detail.tag` (sha256 je Tag in der Kette) und die Absichten der Löschung
    nicht mehr, und die Daten wären nicht mehr, was geschah. Still bleiben sie nicht: `pfad_dateien` nennt jede betroffene Datei in Manifest und Antwort,
    die Kette die Anzahl. Das Archiv bleibt lokal, es geht nur von Hand auf den neuen Rechner.
    Nachweis `sicherung.umzug_sichern` {archiv, sha256, manifest_sha256, dateien, bytes, pfad_dateien, hash_kopf}; `spawn.umzug_einspielen` spielt nur ein
    Archiv ein, dessen sha256 so in der eingespielten Kette steht.
    U15c, Befund low: Danach entsteht im selben Safe State, ohne STOP dazwischen zu lösen, die normale Sicherung (`_sichern_im_safe_state`); ihre Kette endet
    mit diesem Nachweis. Vor ihrem Archiv prüft `_umzug_unveraendert`, dass `detail/` und `laeufe/` noch dem Umzugsarchiv gleichen
    (`umzug_daten_geaendert`). Scheitert die normale Sicherung, wird auch das Umzugsarchiv wieder entfernt. Antwortfeld `sicherung` {id, archiv, sha256}:
    dieses Paar spielt der neue Rechner ein. `spawn.umzug_einspielen` lässt hinter dem Nachweis in der Kette nur `sicherung.sichern` zu.
    Checked by: tests/test_sicherung.py (U15bUmzug, U15cUmzug)."""
    import handlung_weg
    akteur = handlung_weg.lesen_nur_terminal(mensch, "sicherung.umzug")
    m = kern.modell()
    ablage = kern.home() / "sicherung" / UMZUG_ABLAGE
    if ablage.parent.is_symlink() or ablage.is_symlink():
        raise kern.Verweigert("umzug_ablage_verknuepfung")
    with _abbruch_abfangen() as eigene:  # S-1695: wie in `sichern`
        return _umzug_im_safe_state(m, ablage, akteur, _safe_state_herstellen(frist_s, eigene))


def _umzug_im_safe_state(m, ablage, akteur, marke):
    """Der Rumpf von `umzug_sichern`; löst am Ende die eigene STOP-Marke."""
    try:
        kette = kern.kette_pruefen()
        if not kette["ok"]:
            raise kern.Verweigert("kette_defekt", fehler=kette["fehler"])
        ablage.mkdir(parents=True, exist_ok=True)
        arbeit = Path(tempfile.mkdtemp(prefix=".umzug-bau-", dir=ablage))
        try:
            ordner, treffer = _umzug_kopieren(arbeit)
            dateien, pfad_dateien = {}, []
            for datei in sorted(d for d in arbeit.rglob("*") if d.is_file()):
                relativ = datei.relative_to(arbeit).as_posix()
                roh = datei.read_bytes()
                arten = scan(roh)
                if "secret" in arten:
                    treffer.append({"datei": relativ, "arten": ["secret"]})
                if "absoluter_pfad" in arten:
                    pfad_dateien.append(relativ)
                dateien[relativ] = {"groesse": len(roh), "sha256": hashlib.sha256(roh).hexdigest()}
            if treffer:
                raise kern.Verweigert("scan_treffer", treffer=treffer)
            manifest = {
                "format": FORMAT, "art": UMZUG_ART, "version": str(m.get("organisation", {}).get("version", "")), "erstellt": kern.jetzt_iso(),
                "hash_kopf": kette["kopf"], "eintraege": kette["eintraege"], "ordner": ordner, "dateien": dateien, "pfad_dateien": pfad_dateien,
            }
            roh = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
            if "secret" in scan(roh):
                raise kern.Verweigert("scan_treffer", treffer=[{"datei": "manifest.json", "arten": ["secret"]}])
            name = f"{UMZUG_PRAEFIX}{kern.jetzt().strftime('%Y%m%dT%H%M%SZ')}.tar.gz"
            bau = ablage / f".{name}.tmp"
            with tarfile.open(bau, "w:gz") as archiv:
                info = tarfile.TarInfo("manifest.json")
                info.size = len(roh)
                info.mtime = int(time.time())
                archiv.addfile(_tar_filter(info), io.BytesIO(roh))
                for relativ in [*ordner, *dateien]:
                    archiv.add(arbeit / relativ, arcname=relativ, recursive=False, filter=_tar_filter)
            os.replace(bau, ablage / name)
        finally:
            shutil.rmtree(arbeit, ignore_errors=True)
            for rest in ablage.glob(f".{UMZUG_PRAEFIX}*.tmp"):
                rest.unlink(missing_ok=True)
        daten = {"archiv": name, "sha256": _sha256(ablage / name), "manifest_sha256": hashlib.sha256(roh).hexdigest(), "dateien": len(dateien),
                 "bytes": sum(d["groesse"] for d in dateien.values()), "pfad_dateien": len(pfad_dateien), "hash_kopf": kette["kopf"]}
        try:
            kern.nachweis("sicherung.umzug_sichern", daten, akteur=akteur)
            normal = _sichern_im_safe_state(m, vor_dem_archiv=lambda: _umzug_unveraendert(ordner, dateien))  # U15c: derselbe Safe State
        except BaseException:
            (ablage / name).unlink(missing_ok=True)
            raise
        return {"id": name, **daten, "archiv": f"sicherung/{UMZUG_ABLAGE}/{name}", "pfad_dateien": pfad_dateien,
                "sicherung": {"id": normal["id"], "archiv": normal["archiv"], "sha256": normal["sha256"]}}
    finally:
        _stop_loesen(marke)


@kern.antwortet
def archiv_pruefen(archiv):
    """Prüft ein Archiv, ohne die Firma zu berühren: Namen, Prüfsummen, Hash-Kette, Kopf gegen das Manifest, Scan."""
    kern.pflicht(archiv=str(archiv))
    pfad = Path(archiv)
    if not pfad.is_file():
        raise kern.Verweigert("archiv_fehlt")
    with tempfile.TemporaryDirectory(prefix="coase-pruefen-") as ablage:
        ziel = Path(ablage)
        try:
            with tarfile.open(pfad, "r:gz") as tar:
                for mitglied in tar.getmembers():
                    teile = Path(mitglied.name).parts
                    if mitglied.name.startswith(("/", "\\")) or ".." in teile or not (mitglied.isfile() or mitglied.isdir()):
                        raise kern.Verweigert("archiv_unsicherer_eintrag", eintrag=mitglied.name)
                tar.extractall(ziel, filter="data")
        except (tarfile.TarError, OSError, EOFError) as fehler:
            raise kern.Verweigert("archiv_unlesbar", typ=type(fehler).__name__) from None
        try:
            manifest = json.loads((ziel / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise kern.Verweigert("manifest_fehlt") from None
        vorhanden = {d.relative_to(ziel).as_posix() for d in ziel.rglob("*") if d.is_file()} - {"manifest.json"}
        if vorhanden != set(manifest.get("pruefsummen", {})):
            raise kern.Verweigert("archiv_unvollstaendig", fehlt=sorted(set(manifest.get("pruefsummen", {})) - vorhanden), zuviel=sorted(vorhanden - set(manifest.get("pruefsummen", {}))))
        for relativ, summe in manifest["pruefsummen"].items():
            if _sha256(ziel / relativ) != summe:
                raise kern.Verweigert("pruefsumme_falsch", datei=relativ)
        # kern arbeitet immer gegen COASE_HOME, also die Prüfung im entpackten Ordner laufen lassen.
        alt = os.environ.get("COASE_HOME")
        os.environ["COASE_HOME"] = str(ziel)
        try:
            kette = kern.kette_pruefen()
        finally:
            if alt is None:
                os.environ.pop("COASE_HOME", None)
            else:
                os.environ["COASE_HOME"] = alt
        if not kette["ok"]:
            raise kern.Verweigert("kette_defekt", fehler=kette["fehler"])
        if kette["kopf"] != manifest.get("hash_kopf") or kette["eintraege"] != manifest.get("eintraege"):
            raise kern.Verweigert("kopf_passt_nicht_zum_manifest")
    kern.nachweis("sicherung.archiv_pruefen", {"archiv": pfad.name, "hash_kopf": kette["kopf"]}, akteur="sicherung")
    return {"id": pfad.name, "version": manifest.get("version"), "commit": manifest.get("commit"), "hash_kopf": kette["kopf"], "eintraege": kette["eintraege"], "dateien": len(vorhanden)}


# --- Update ---------------------------------------------------------------

def _erzeugen():
    """Kompiliert das Gerüst neu, in der venv der Firma, denn nur dort gibt es PyYAML."""
    skript = kern.geruest() / "bootstrap" / "erzeugen.py"
    if not skript.exists():
        raise kern.Verweigert("erzeugen_fehlt")
    python = kern.home() / ".venv" / "bin" / "python3"
    fertig = subprocess.run([str(python if python.exists() else sys.executable), str(skript), str(kern.home())], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if fertig.returncode != 0:
        print(fertig.stderr, file=sys.stderr)
        raise kern.Verweigert("erzeugen_fehlgeschlagen", exit_code=fertig.returncode)


# Nachprüfung 0.14.0, R4-1: Ein Prozess mit dem Code von vorher im Speicher schreibt nach dem Update weiter (beim Schritt von 0.13.0 Zeilen der Fassung 1
# hinter der Grenze, `./firma pruefen` bliebe rot). Darum verweigert das Update, solange eine Sitzung offen ist (Marke mit lebendem Launcher,
# `launcher.offene_sitzungen`) oder ein Takt-Dauerlauf außerhalb dieses Prozesses läuft (Sperre `takt-dauer` mit lebender PID und frischem Herzschlag; so ist
# der Dienst unter launchd erkennbar, je Firma). Ein `takt --einmal` hält die Sperre `takt` und damit schon den Safe State an (`kein_safe_state`).
# Checked by: `_offen_beim_update`; tests/test_launcher_sitzung.py (UpdateMitOffenerSitzung).
UPDATE_WEG = ("Erst die Sitzung beenden (./firma stab, ./firma architekt), dann den Takt-Dienst stoppen (launchctl bootout gui/$(id -u)/de.coaseai.firma.takt), "
              "dann ./firma update, danach den Takt wieder starten (launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/de.coaseai.firma.takt.plist).")
# U11a (Umzug WSL): derselbe Weg unter linux und wsl. Die Unit steht als Text hier; sicherung importiert einspielen nicht.
UPDATE_WEG_SYSTEMD = ("Erst die Sitzung beenden (./firma stab, ./firma architekt), dann den Takt-Dienst stoppen (systemctl --user stop coaseai-takt.service), "
                      "dann ./firma update, danach den Takt wieder starten (systemctl --user start coaseai-takt.service).")


def _update_weg():
    """U11a: der Weg von Hand für die eigene Plattform. Gefragt wird nur an der Weigerung, nie vorher (keine Weiche auf heißen Wegen, U15F)."""
    try:
        betriebsart = kern.betriebsart()
    except kern.Verweigert:
        return UPDATE_WEG
    return UPDATE_WEG_SYSTEMD if betriebsart in ("linux", "wsl") else UPDATE_WEG


def _offen_beim_update():
    import launcher
    import takt
    sitzungen = launcher.offene_sitzungen()
    dauer = takt._dauer_lesen() or {}
    pid = dauer.get("pid")
    laeuft = isinstance(pid, int) and not isinstance(pid, bool) and pid != os.getpid() and takt._dauer_frisch(dauer) and launcher.prozess_start(pid) is not None
    if sitzungen or laeuft:
        raise kern.Verweigert("update_offene_sitzung", sitzungen=sitzungen, takt={"pid": pid, "herzschlag": dauer.get("herzschlag")} if laeuft else {}, ersatz=_update_weg())


def _vollmacht_pruefen(alt, neu):
    """S-697: `update` unter Vollmacht nimmt keinen Stand an, der ihre Grenzen ändert (`vollmacht.einspielen_pruefen`). Ohne Vollmacht wirkungslos."""
    import vollmacht
    if vollmacht.auftrag() is None:
        return

    def leser(stand):
        def inhalt(pfad):
            antwort = git("show", f"{stand}:{pfad}", ordner=kern.geruest(), pruefen=False)
            return antwort.stdout if antwort.returncode == 0 else None
        return inhalt

    geaendert = vollmacht.stand_pfade(git(*vollmacht.STAND_DIFF, "--end-of-options", alt, neu, "--", ordner=kern.geruest(), pruefen=False))
    vollmacht.einspielen_pruefen(leser(alt), leser(neu), geaendert)


def _zweite_stimme_pruefen(neu):
    """S-667 (E7-f3): unter Vollmacht nach den Ausnahmen der Beleg der zweiten Stimme zum aufgelösten Commit `neu` (`vollmacht.zweite_stimme_vorab`), vor dem
    Erzeugen. Ohne `--ref` bindet er so an den Stand, auf den das Gerüst vorgespult wurde. Ohne Vollmacht oder bei ausgeschaltetem Schalter wirkungslos."""
    import vollmacht
    vollmacht.zweite_stimme_vorab(neu)


class _RueckwegFehlgeschlagen(Exception):
    """Intern: Der Rückweg des Updates ist selbst gescheitert. `update` lässt STOP stehen und eskaliert an Gruender (D-1831)."""


def _rueckweg(geruest, alt):
    """Zurück auf den alten Commit und neu erzeugen. Scheitert das ein zweites Mal, gibt es keinen sicheren Stand mehr: `_RueckwegFehlgeschlagen`."""
    try:
        git("checkout", "--detach", alt, ordner=geruest)
        _erzeugen()
    except Exception as fehler:
        raise _RueckwegFehlgeschlagen(getattr(fehler, "grund", type(fehler).__name__)) from None


def _rueckweg_eskalieren(alt, neu, ursache, akteur):
    """D-1831: Nachweis und Nachricht an Gruender und den Stab. Scheitert die Meldung, bleibt STOP trotzdem stehen und der Fehlercode ist derselbe."""
    try:
        import bus
        text = (f"Update des Gerüsts: Der Rückweg auf {alt[:12]} ist gescheitert (Ursache {ursache}, versucht war {neu[:12]}). Die Firma bleibt auf STOP. "
                "Prüfen: `git -C geruest status`, `./firma pruefen`; STOP löst nur Gruender (`./firma stop aufheben`).")
        with kern.transaktion() as db:
            nachrichten = [bus.systemnachricht(db, "takt", an, "info.system.notice", "sicherung.update", text) for an in ("gruender", "stabs-agent")]
            kern.nachweis("sicherung.update_rueckweg_fehlgeschlagen", {"alt": alt, "neu": neu, "ursache": ursache, "nachrichten": nachrichten},
                          "REFUSED", akteur=akteur, db=db)
    except Exception:
        import traceback
        traceback.print_exc(file=sys.stderr)


@kern.antwortet
def update(ref="", mensch="gruender"):
    """`firma update [--ref R]`: im Safe State das Gerüst auf einen neuen Stand bringen und alles neu erzeugen. Schlägt das fehl, geht es zurück auf den alten Commit."""
    akteur = kern.mensch_pruefen(mensch)
    if ref.startswith("-"):
        raise kern.Verweigert("ref_ungueltig")
    geruest = kern.geruest()
    if not (geruest / ".git").exists():
        raise kern.Verweigert("geruest_kein_repo")
    _offen_beim_update()  # R4-1: vor STOP, sonst wartete Gruender 60 s auf `kein_safe_state`
    marke = _safe_state_herstellen(60)
    try:
        alt = git("rev-parse", "HEAD", ordner=geruest).stdout.strip()
        if git("remote", ordner=geruest).stdout.strip():
            git("fetch", "--tags", "origin", ordner=geruest, netz=True)
        if ref:
            # Ein Branchname meint den Stand von origin: Der gleichnamige lokale Zweig aus dem Klon bliebe sonst auf dem alten Commit stehen.
            entfernt = f"refs/remotes/origin/{ref}"
            ziel = entfernt if git("rev-parse", "--verify", "-q", entfernt, ordner=geruest, pruefen=False).returncode == 0 else ref
            git("checkout", "--detach", ziel, ordner=geruest)
        elif git("symbolic-ref", "-q", "HEAD", ordner=geruest, pruefen=False).stdout.strip() and git("rev-parse", "--abbrev-ref", "@{upstream}", ordner=geruest, pruefen=False).returncode == 0:
            git("merge", "--ff-only", "@{upstream}", ordner=geruest)
        neu = git("rev-parse", "HEAD", ordner=geruest).stdout.strip()
        try:
            try:
                _vollmacht_pruefen(alt, neu)  # S-697: vor dem Erzeugen
                _zweite_stimme_pruefen(neu)  # S-667: nach den Ausnahmen, mit derselben Rücknahme
            except kern.Verweigert:
                git("checkout", "--detach", alt, ordner=geruest)
                raise
            try:
                _erzeugen()
            except kern.Verweigert:
                if neu != alt:
                    _rueckweg(geruest, alt)
                raise
        except _RueckwegFehlgeschlagen as fehler:
            marke = None  # STOP bleibt stehen
            _rueckweg_eskalieren(alt, neu, str(fehler), akteur)
            raise kern.Verweigert("update_rueckweg_fehlgeschlagen", alt=alt, neu=neu, ursache=str(fehler)) from None
        # Prüfung zu 049: Bringt das Gerüst ein Team, einen Agenten, ein Produkt oder eine Regel, die es im Laufbetrieb schon gibt, gewinnt das Modell.
        # Das Update bleibt (sonst käme Gruender nie auf den neuen Stand), nennt die Konflikte aber; `./firma pruefen` und `erzeugen.py --pruefen` melden sie als Fehler.
        try:
            konflikte = list(kern.modell().get("laufzeit_konflikte") or [])
        except (kern.Verweigert, ValueError):  # Ein kaputtes Modell meldet `./firma pruefen` ohnehin.
            konflikte = []
        try:
            kern.nachweis("sicherung.update", {"alt": alt, "neu": neu, **({"konflikte": konflikte} if konflikte else {})}, akteur=akteur)
        except BaseException:
            # S-647: Unter Vollmacht hängt an diesem Eintrag die Nachricht an den Gründer. Ohne sie keine Zustandsänderung: zurück auf den alten Stand.
            if kern.architekt_auftrag() and neu != alt:
                try:
                    _rueckweg(geruest, alt)
                except _RueckwegFehlgeschlagen as fehler:
                    marke = None  # STOP bleibt stehen
                    _rueckweg_eskalieren(alt, neu, str(fehler), akteur)
                    raise kern.Verweigert("update_rueckweg_fehlgeschlagen", alt=alt, neu=neu, ursache=str(fehler)) from None
            raise
        return {"alt": alt, "neu": neu, **({"konflikte": konflikte, "hinweis": "Konflikte mit dem Laufbetrieb, das Modell gewinnt: ./firma pruefen"} if konflikte else {})}
    finally:
        _stop_loesen(marke)
