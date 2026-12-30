"""`./firma einspielen --ref <ref>` (Patch 0.16.7, W6): einen neuen Stand des Gerüsts in einem Zug einspielen, ohne den Takt doppelt zu starten.

Ablauf, fail-closed in dieser Reihenfolge:
1. Rechte wie `update` (`kern.mensch_pruefen`): Gruender im eigenen Terminal, oder der Architekt mit `--als architekt` und seiner Grundlage.
2. Vorprüfungen ohne Wirkung: `ref_ungueltig`, `geruest_kein_repo`, `lauf_aktiv` (ein Lauf mit prozess.json, nach `launcher.aufraeumen`), offene Sitzung
   (`update_offene_sitzung`, wie `update`), `takt_ohne_dienst` (ein Takt läuft, aber nicht als Dienst: den hält einspielen nicht an), `takt_haelt_nicht`
   (ein früheres einspielen hat den Dienst entladen, der alte Prozess lebt noch), `takt_plist_ungueltig` (die Plist fehlt oder trägt ein anderes Label:
   dann würde der Takt nach dem Anhalten nicht wieder starten). Danach die Zustimmung (S-452, H-47, `zustimmung_pruefen`): `--ref` wird aufgelöst wie in
   `update` (`ref_unbekannt`), und genau dieser Commit geht an `update`. Ein Stand aus dem Produkt `organisation` braucht zum Commit oder zu einem Commit
   mit gleichem Baum eine Zeile in `zustimmungen` (zugestimmt, oder freigegeben mit Freigabe Art organisation), sonst `zustimmung_fehlt`. Ohne gehen nur
   der Rückweg auf einen schon einmal eingespielten Stand (Kette `sicherung.update`) und ein Gerüst-Patch: Er bringt keinen Dateiinhalt (Blob) aus den
   Zweigen des Produkts ohne die Herkunft aus dem Gerüst neu ins Gerüst, weder im Ziel noch in einem anderen neuen Commit (S-703). Antwort und Kette
   nennen `zustimmung`.
   Notfallpatch (S-703): Produktinhalt ohne gültige Zustimmung geht nur mit `--notfallpatch` und `--regel --ausnahme --warum --grenze --ablauf` (keine
   leer), nur mit `--mensch gruender` im eigenen Terminal des Gründers (`handlung_weg.nur_gruender_terminal`), nie vorgemerkt. Steht das Gerüst auf dem Stand,
   kommt `einspielen.notfallpatch` in die Kette; `./firma lage` und das Tagesblatt zeigen ihn.
   Als Letztes das Modell (S-492, N-8, `modell_pruefen`): Der Linter des Commits prüft den Baum desselben Commits, wie `org-modell` und danach
   `./firma pruefen`. Mit Befund `modell_ungueltig`, ohne Ergebnis `modell_nicht_pruefbar`; `update` läuft dann nicht, auch nicht als Rückweg, Patch oder
   Notfallpatch. Ein Stand, der nach seinen eigenen Regeln gültig ist, geht, auch wenn der laufende Stand andere hat: Der Rückweg bleibt offen.
3. „Der Takt lief“ heißt: der Dienst ist geladen, oder der Merker `laufzeit/einspielen_takt.json` steht (ein früheres einspielen hat ihn angehalten und
   nicht wieder gestartet, etwa nach `takt_haelt_nicht` oder rotem pruefen). Der Merker wird vor dem Anhalten gesetzt und erst gelöscht, wenn der Dienst
   wieder geladen ist; so geht „lief vorher“ über einen Abbruch hinweg nicht verloren.
4. Den Takt-Dienst anhalten, nur wenn er geladen ist (über die Naht `dienst`, macOS: `launchctl bootout gui/<uid>/<Dienst>`, linux/wsl:
   `systemctl --user stop --no-block coaseai-takt.service`), und warten, bis kein Takt-Prozess der Firma mehr lebt.
   Danach, bei jedem Einspielen (auch ohne geladenen Takt, als Rückweg, Patch oder Notfallpatch), die DB-Sicherung (RS-04, `_db_sichern`): eine Kopie von
   `firma.sqlite` über die Backup-API in `laufzeit/db_sicherungen/<JJJJMMTTThhmmssZ>-<alt[:12]>.sqlite`, daneben `.json` {alt, ziel, zeit, sha256,
   migrationen}; `alt` ist der HEAD des Gerüsts vor dem Update, `ziel` der geprüfte Commit. Die Migration des neuen Codes läuft erst in dessen Prozess
   (`pruefen`), die Kopie hat also das Schema des alten. Kein eigener Nachweis; das Feld `db_sicherung` {datei, alt, ziel, sha256} steht in der Antwort, in
   `einspielen.einspielen` und in den Weigerungen nach dem Update. Aufbewahrt wird je `alt` die jüngste, davon die jüngsten `DB_SICHERUNGEN_HOECHSTENS`.
   Scheitert die Sicherung, läuft kein Update, und der Takt startet wieder, wenn er lief. Zurück spielt sie `sicherung_wiederherstellen_mensch`.
5. `sicherung.update(ref)`. Verweigert es, startet der Takt wieder, wenn er vorher lief, und es bleibt beim Grund des Updates: Der Takt ist im Zustand von vorher.
6. `./firma pruefen` als eigener Prozess mit dem neuen Code (dieser Prozess hat noch die alten Module geladen). Rot: Der Takt bleibt angehalten
   (`pruefung_fehlgeschlagen`, mit Ersatz), damit kein Takt auf einem Stand läuft, den die Prüfung ablehnt.
   Ein Abbruch in 4 bis 6 (Ausnahme, Strg-C, SIGTERM, auch während pruefen) startet den Takt wieder, wenn er vorher lief, und gibt den Abbruch weiter.
7. Den Takt starten, nur wenn er vorher lief (über die Naht `dienst`, macOS: `launchctl bootstrap gui/<uid> <Plist>`, linux/wsl:
   `systemctl --user daemon-reload` und `start coaseai-takt.service`), nie solange noch ein Takt-Prozess lebt. Scheitert der Start, steht
   `takt.neustart: fehlgeschlagen` mit Ersatz in der Antwort.
8. Abschluss: genau ein Takt-Prozess der Firma, wenn er vorher lief, sonst keiner; sonst `abschluss_fehlgeschlagen`.

Dienstname aus `TAKT_DIENST` (wie bootstrap/vorlagen/de.coaseai.firma.takt.plist), der Pfad der Plist aus `laufzeit/konfiguration.json` (`takt_plist`),
sonst `~/Library/LaunchAgents/<Dienst>.plist` des Benutzers, der aufruft; kein fester Pfad im Repo. `launchctl`, `prozesse` und `warten` sind Nähte für
Tests. Den Takt-Dienst (abfragen, anhalten, starten, Konfiguration prüfen) spricht das Einspielen nur über die Naht `dienst()` an (U10a, Umzug WSL): Sie
wählt über `kern.betriebsart()` die Umsetzung aus `DIENSTE`, unter macOS `DienstLaunchd` (launchctl, im Verhalten wie vorher). Unter linux und wsl
`DienstSystemd` (U11a, Umzug WSL): Zustand über `systemctl --user show -p ActiveState,SubState` (active, activating, deactivating, reloading heißen
geladen; inactive und failed nicht), Anhalten mit `stop --no-block`, Start mit `daemon-reload` und `start`. Vor dem Anhalten prüft `unit_pruefen` die
installierte Unit (`takt_unit` in laufzeit/konfiguration.json, sonst `~/.config/systemd/user/coaseai-takt.service`; `takt_unit_ungueltig` {befund}).
Ohne User-Bus oder mit einer Antwort in fremder Form verweigert jede Abfrage `dienst_unerreichbar` {ursache, ersatz}, nie „nicht geladen“; so startet
kein zweiter Takt. Die Prozessliste kommt dort aus `/proc/<pid>/cmdline` statt aus `ps`. Ersatztexte nennen den Weg der eigenen Plattform
(`dienst().ersatz`). Eine Betriebsart ohne Umsetzung verweigert bei der ersten Abfrage `dienst_nicht_unterstuetzt` {betriebsart, ersatz}, vor jeder
Wirkung.
Ausgabe: Version alt und neu (Commit und Version des Modells), Konflikte aus `update`, Ergebnis von `pruefen`, PID des Takts. In der Kette
`einspielen.einspielen` ohne Pfade und ohne die Ausgabe von launchctl. Checked by: tests/test_einspielen.py.

`./firma einspielen --ref <ref> --vormerken` (S-628, „Einspielen steht an“):
- Rechte wie oben. Die Vormerkung {ref, seit, ablauf} liegt in `laufzeit/einspielen_vormerkung.json`, mit Nachweis; Stab und T-POs bekommen
  `info.system.notice` zum Vorgang `einspielen_vorgemerkt` ohne Text, Decke `ask` (weckt niemanden).
- Solange sie gilt, startet der Takt nichts (Grund `einspielen_vorgemerkt`): keine Läufe mit oder ohne Modell und keine Sitzungen. Laufendes endet normal.
- Der Befehl wartet im Terminal und spielt selbst ein, sobald kein Lauf, keine Arbeit des Takts (Marken in `laufzeit/takt_arbeit/`) und keine Sitzung mehr
  läuft, als `einspielen` unter dem Menschen, der vorgemerkt hat. Der Takt spielt nie ein: Er kann seinen Dienst nicht anhalten und danach weitermachen.
- Marke und Vormerkung prüft und schreibt `kern.transaktion`. So sieht der Wartende jede Arbeit, die vor der Vormerkung begann, und danach beginnt keine.
- Die Vormerkung fällt nach dem Einspielen (auch einem gescheiterten), bei Strg-C, SIGTERM oder SIGHUP, nach `VORMERKUNG_MIN` Minuten und, wenn der
  wartende Prozess nicht mehr lebt, im nächsten Durchgang des Takts. Außer nach Erfolg und Abbruch von Hand bekommt Gruender eine Nachricht.

`./firma sicherung wiederherstellen --mensch gruender` (RS-04, `sicherung_wiederherstellen_mensch`): spielt nach dem Code-Rückweg die DB-Sicherung zurück, deren
`alt` der HEAD des Gerüsts ist (bei mehreren die jüngste). Nur der Gründer im eigenen Terminal (`handlung_weg.nur_gruender_terminal`). Weigerungen in dieser
Reihenfolge, jede vor einer Änderung an der DB: `nur_gruender_terminal`, Menschenprüfung, `takt_laeuft`, `lauf_aktiv`, `update_offene_sitzung`,
`sicherung_fehlt`, `sicherung_veraendert`. Dann über die Backup-API in `firma.sqlite` (durch SQLite, also auch durch dessen WAL; danach Checkpoint) und
unmittelbar der Nachweis `sicherung.wiederhergestellt` in die zurückgespielte DB. Daten, die nach der Sicherung in die DB kamen, gehen verloren;
nachweis.jsonl bleibt, wie sie ist; der Kopf steht schon in der zurückgespielten Arbeitskopie auf ihrem Ende (O175r), der neue Nachweis schreibt dahinter.
Die Sicherungsdatei bleibt liegen und byte-gleich. Antwort und Nachweis nennen `nach_sicherung` {zeilen, von, bis}: die Kettenzeilen nach dem Stand der
Sicherung, vor dem Tausch gezählt (O175t)."""
import contextlib
import hashlib
import json
import os
import plistlib
import re
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import bus
import handlung_weg
import integration
import kern
import launcher
import prueflauf
import sicherung
import zustimmung

OHNE_ZUSTIMMUNG = "ohne Zustimmung: Patch/Rückweg"  # S-452: Vermerk in Antwort und Kette; `art` sagt, welches von beidem
ERSATZ_ZUSTIMMUNG = ("Der Architekt stimmt der Version zu (`zustimmen`), außerhalb des Rahmens gibt der Gründer die Freigabe Art organisation. Ohne Zustimmung "
                     "gehen nur ein Gerüst-Patch und der Rückweg auf einen schon eingespielten Stand; im Notfall der Gründer in seinem Terminal mit --notfallpatch, "
                     "--regel, --ausnahme, --warum, --grenze und --ablauf. Nichts wurde angehalten")
NOTFALL_FELDER = ("regel", "ausnahme", "warum", "grenze", "ablauf")  # S-703: Pflichtangaben des Notfallpatchs
NOTFALL_SCHALTER = "--notfallpatch"
NOTFALL_ART = "einspielen.notfallpatch"  # eigener Ketteneintrag als Nachweis
NOTFALL_VERMERK = "Notfallpatch ohne Zustimmung"

VORMERKUNG = "einspielen_vormerkung.json"  # in laufzeit/
VORMERKUNG_MIN = 120
VORMERKUNG_PAUSE_S = 5
VORMERKUNG_GRUND = "einspielen_vorgemerkt"  # Grund des Takts und Vorgang der Info an Stab und T-POs
TAKT_ARBEIT = "takt_arbeit"  # Ordner in laufzeit/: je laufende Arbeit des Takts eine Marke
# Weigerungen von `einspielen`, die nur heißen „noch nicht frei“: Der Wartende versucht es wieder, bis die Vormerkung abläuft.
NOCH_NICHT_FREI = ("lauf_aktiv", "update_offene_sitzung", "kein_safe_state")
MELDEN = ("abgelaufen", "verwaist", "unlesbar", "einspielen_gescheitert")

TAKT_DIENST = "de.coaseai.firma.takt"
TAKT_UNIT = "coaseai-takt.service"  # U11a (Umzug WSL): Name der systemd-User-Unit des Takts (bootstrap/vorlagen/linux/coaseai-takt.service)
PROC = "/proc"  # U11a: Wurzel der Prozessliste unter linux und wsl; erst beim Aufruf gelesen, Tests ersetzen den Text
ANHALTEN_FRIST_S = 90  # launchd beendet nach SIGTERM spätestens nach ExitTimeOut der Plist hart; danach ist der Prozess weg
START_FRIST_S = 60
PRUEFEN_FRIST_S = 900
MODELL_FRIST_S = 300  # S-492: je Aufruf (git oder Linter) der Modellprüfung vor `update`
MODELL_LINTER = "operator/uebergabe/linter/lint_model.py"
LINTER_BEFUND = re.compile(r"(LR[0-9]{1,3}): ")
SCHRITT_S = 0.5
MERKER = "einspielen_takt.json"  # in laufzeit/: der Takt lief vor einem einspielen, das ihn nicht wieder gestartet hat
ERSATZ_START = "Den Takt starten: launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/de.coaseai.firma.takt.plist (oder noch einmal einspielen)"
ERSATZ_MODELL = "Einen Stand einspielen, dessen Modell der Linter desselben Stands annimmt (Prüfung org-modell). Nichts wurde angehalten"
ERSATZ_PLIST = "takt_plist in laufzeit/konfiguration.json auf die Plist des Takt-Dienstes setzen (Label de.coaseai.firma.takt)"
ERSATZ_PRUEFUNG = ("Der Takt bleibt angehalten. Befund mit `./firma pruefen` lesen und beheben (oder mit `./firma einspielen --ref <alter Stand>` "
                   "zurück), danach den Takt starten: launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/de.coaseai.firma.takt.plist")
# RS-04 (FK-38, Gruender 09.12.): DB-Sicherung vor dem Update und ihr Rückweg, nur der Gründer im eigenen Terminal.
DB_SICHERUNGEN = "db_sicherungen"  # in laufzeit/, steht in sicherung.LAUFZEIT_OHNE
DB_SICHERUNGEN_HOECHSTENS = 3  # je `alt` die jüngste, davon so viele
WIEDERHERSTELLEN_HANDLUNG = "sicherung.wiederherstellen"
WIEDERHERSTELLEN_NACHWEIS = "sicherung.wiederhergestellt"
ERSATZ_WIEDERHERSTELLEN = ("Erst der Code-Rückweg (./firma einspielen --ref <alter Stand> --mensch gruender), dann ./firma sicherung wiederherstellen --mensch gruender; "
                           "die DB ist unverändert")
# U10a (Umzug WSL): ein Text für alle drei Stellen, an denen die Naht `dienst` verweigert, wenn es für die Betriebsart keine Umsetzung gibt (einspielen,
# vormerken, sicherung wiederherstellen). Seit U11a haben macos, linux und wsl je eine Umsetzung.
ERSATZ_DIENST = ("Für diese Betriebsart gibt es keine Umsetzung des Takt-Dienstes. "
                 "Nichts wurde angehalten, vorgemerkt oder zurückgespielt; die DB ist unverändert")
# U11a (Umzug WSL): Ersatztexte je Plattform. Die Texte für launchd stehen oben (ERSATZ_START, ERSATZ_PRUEFUNG) und hier (ERSATZ_ANHALTEN,
# ERSATZ_TAKT_LAEUFT), unverändert im Wortlaut; die Umsetzung der Naht wählt sie über `ersatz(art)`.
ERSATZ_ANHALTEN = "launchctl bootout gui/$(id -u)/de.coaseai.firma.takt, dann noch einmal einspielen"
ERSATZ_TAKT_LAEUFT = "Den Takt anhalten (launchctl bootout gui/$(id -u)/de.coaseai.firma.takt), dann noch einmal; die DB ist unverändert"
ERSATZ_START_SYSTEMD = "Den Takt starten: systemctl --user start coaseai-takt.service (oder noch einmal einspielen)"
ERSATZ_PRUEFUNG_SYSTEMD = ("Der Takt bleibt angehalten. Befund mit `./firma pruefen` lesen und beheben (oder mit `./firma einspielen --ref <alter Stand>` "
                           "zurück), danach den Takt starten: systemctl --user start coaseai-takt.service")
ERSATZ_ANHALTEN_SYSTEMD = "systemctl --user stop coaseai-takt.service, dann noch einmal einspielen"
ERSATZ_TAKT_LAEUFT_SYSTEMD = "Den Takt anhalten (systemctl --user stop coaseai-takt.service), dann noch einmal; die DB ist unverändert"
ERSATZ_UNIT = ("takt_unit in laufzeit/konfiguration.json auf die installierte Unit des Takts setzen (coaseai-takt.service nach "
               "bootstrap/vorlagen/linux/README.md), danach systemctl --user daemon-reload; nichts wurde angehalten")
ERSATZ_BUS = ("systemctl --user erreicht den Dienst-Manager nicht (User-Bus, XDG_RUNTIME_DIR): im eigenen Terminal des Firmenbenutzers mit Linger aufrufen "
              "(bootstrap/vorlagen/linux/README.md). Kein Takt wurde gestartet; Zustand mit systemctl --user status coaseai-takt.service prüfen")


def launchctl(*argumente):
    """Naht: ruft launchctl. Liefert (Exit, Ausgabe). Die Ausgabe geht nie in Kette oder Antwort (sie kann Pfade tragen)."""
    try:
        fertig = subprocess.run(["launchctl", *argumente], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""
    return fertig.returncode, fertig.stdout


def systemctl(*argumente):
    """Naht (U11a): ruft `systemctl --user` in der Umgebung des Aufrufers (User-Bus über XDG_RUNTIME_DIR). Liefert (Exit, Ausgabe), bei OSError oder
    Zeitlimit (127, ""). Die Ausgabe geht nie in Kette oder Antwort (sie kann Pfade tragen)."""
    try:
        fertig = subprocess.run(["systemctl", "--user", *argumente], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""
    return fertig.returncode, fertig.stdout


def _cmdline(ordner):
    """U11a: die Argumente eines Prozesses aus `<ordner>/cmdline` (durch NUL getrennt), mit Leerzeichen verbunden; leere Teile am Ende entfallen."""
    teile = (ordner / "cmdline").read_bytes().split(b"\0")
    while teile and not teile[-1]:
        teile.pop()
    return " ".join(os.fsdecode(teil) for teil in teile)


def _proc_pids(marke):
    """U11a: PIDs unter `PROC`, deren Argumente die Marke tragen, wie die `ps`-Zeilen unter macOS. Ein beendeter Prozess (FileNotFoundError,
    ProcessLookupError) und eine leere cmdline (Kernel-Thread, Zombie) zählen nicht; jeder andere Lesefehler ist `prozesse_unlesbar` (fail-closed)."""
    try:
        eintraege = [e for e in Path(PROC).iterdir() if e.name.isascii() and e.name.isdigit()]
    except OSError:
        raise kern.Verweigert("prozesse_unlesbar")
    pids = set()
    for ordner in eintraege:
        try:
            args = _cmdline(ordner)
        except (FileNotFoundError, ProcessLookupError):
            continue
        except OSError:
            raise kern.Verweigert("prozesse_unlesbar")
        pid = int(ordner.name)
        if args and pid != os.getpid() and (args.strip() + " ").find(marke + " ") >= 0:
            pids.add(pid)
    return pids


def prozesse():
    """Naht: PIDs der Takt-Prozesse dieser Firma. Zwei Quellen, vereinigt: die Prozessliste (`<python> <Firma>/geruest/plattformen/cli.py takt --dauer`,
    wie der Dienst ihn über ./firma startet) und der Dauerlauf des Takts (Herzschlag frisch, Prozess lebt; wie `sicherung._offen_beim_update`). Die
    Prozessliste kommt unter macOS (und bei `betriebsart_unbekannt`) aus `ps`, unter linux und wsl aus `PROC/<pid>/cmdline` (U11a)."""
    import takt
    marke = f"{kern.geruest() / 'plattformen' / 'cli.py'} takt --dauer"
    try:
        betriebsart = kern.betriebsart()
    except kern.Verweigert:
        betriebsart = None
    if betriebsart in ("linux", "wsl"):
        pids = _proc_pids(marke)
    else:
        try:
            ausgabe = subprocess.run(["ps", "-axww", "-o", "pid=,args="], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30,
                                     env={**os.environ, "LC_ALL": "C"}).stdout
        except (OSError, subprocess.TimeoutExpired):
            raise kern.Verweigert("prozesse_unlesbar")
        pids = set()
        for zeile in ausgabe.splitlines():
            pid, _, args = zeile.strip().partition(" ")
            if pid.isdigit() and int(pid) != os.getpid() and (args.strip() + " ").find(marke + " ") >= 0:
                pids.add(int(pid))
    dauer = takt._dauer_lesen() or {}
    pid = dauer.get("pid")
    if isinstance(pid, int) and not isinstance(pid, bool) and pid != os.getpid() and takt._dauer_frisch(dauer) and launcher.prozess_start(pid) is not None:
        pids.add(pid)
    return sorted(pids)


def warten(bedingung, frist_s):
    """Naht: wartet, bis `bedingung()` wahr ist, höchstens `frist_s`. Liefert das letzte Ergebnis."""
    ende = time.monotonic() + frist_s
    while True:
        wert = bedingung()
        if wert or time.monotonic() >= ende:
            return wert
        time.sleep(SCHRITT_S)


def _domain():
    return f"gui/{os.getuid()}"


def _plist():
    eigen = kern.konfiguration().get("takt_plist")
    if eigen and not isinstance(eigen, str):  # S-226 (OPL-68.a): kein Text in takt_plist ist eine ungültige Plist, kein interner_fehler
        raise kern.Verweigert("takt_plist_ungueltig", label=None, ersatz=ERSATZ_PLIST)
    return Path(eigen) if eigen else Path.home() / "Library" / "LaunchAgents" / f"{TAKT_DIENST}.plist"


def plist_pruefen():
    """Die Plist muss lesbar sein und das Label `TAKT_DIENST` tragen; sonst startet `launchctl bootstrap` einen anderen Dienst oder keinen.
    Fail-closed (S-226, OPL-68.a): Jeder Fehler beim Lesen oder Parsen, auch kaputtes XML (ExpatError) oder eine Wurzel ohne Wörterbuch, ist
    `takt_plist_ungueltig`, nie interner_fehler; es wird nichts angehalten."""
    pfad = _plist()
    try:
        with open(pfad, "rb") as datei:
            inhalt = plistlib.load(datei)
        label = inhalt.get("Label") if isinstance(inhalt, dict) else None
    except Exception:  # noqa: BLE001 – Parser werfen verschiedene Fehler (ExpatError, ValueError, OSError, ...); jeder heißt ungültig
        label = None
    if label != TAKT_DIENST:
        raise kern.Verweigert("takt_plist_ungueltig", label=label if isinstance(label, str) else None, ersatz=ERSATZ_PLIST)


# --- Unit des Takts unter systemd (U11a, Umzug WSL) ---------------------------

SHOW_WERT = re.compile(r"[a-z-]+")  # Form der Zustände in `systemctl show` (ActiveState, SubState, LoadState)
EXECSTART_VERBOTEN = re.compile(r"[\s%$~{}\"'\\]")  # im Pfad von ExecStart: Leerraum, Kennzeichner, Variablen, Platzhalter, Anführung


def _unit():
    """Pfad der Unit: `takt_unit` aus laufzeit/konfiguration.json, sonst `~/.config/systemd/user/coaseai-takt.service` des Aufrufers (kein XDG_CONFIG_HOME,
    wie `_plist`). Ein Wert, der kein Text ist, ist `takt_unit_ungueltig` {befund: kein_text}, nie interner_fehler (Gegenstück zu S-226)."""
    eigen = kern.konfiguration().get("takt_unit")
    if eigen is not None and not isinstance(eigen, str):
        raise kern.Verweigert("takt_unit_ungueltig", befund="kein_text", ersatz=ERSATZ_UNIT)
    return Path(eigen) if eigen else Path.home() / ".config" / "systemd" / "user" / TAKT_UNIT


def _unerreichbar(ursache):
    return kern.Verweigert("dienst_unerreichbar", ursache=ursache, ersatz=ERSATZ_BUS)


def _show_lesen(ausgabe, namen):
    """Die Zeilen `Name=Wert` aus `systemctl show -p`: genau die `namen`, je genau einmal, keine anderen; sonst None. Leere Zeilen zählen nicht."""
    felder = {}
    for zeile in ausgabe.splitlines():
        if not zeile:
            continue
        name, gleich, wert = zeile.partition("=")
        if not gleich or name not in namen or name in felder:
            return None
        felder[name] = wert
    return felder if set(felder) == set(namen) else None


def _unit_ungueltig(befund):
    return kern.Verweigert("takt_unit_ungueltig", befund=befund, ersatz=ERSATZ_UNIT)


def _unit_abschnitte(text):
    """Eigener Zeilenleser für die Unit (ohne configparser, ohne PyYAML): {Abschnitt: [(Schlüssel, Wert)]}. Befund `aufbau` bei einer Zeile vor dem ersten
    Abschnitt, einer Zeile ohne `=` und einer Zeile, die mit `\\` endet (Fortsetzung)."""
    abschnitte, aktuell = {}, None
    for zeile in text.splitlines():
        rein = zeile.strip()
        if not rein or rein.startswith(("#", ";")):
            continue
        if rein.endswith("\\"):
            raise _unit_ungueltig("aufbau")
        if rein.startswith("[") and rein.endswith("]"):
            aktuell = abschnitte.setdefault(rein[1:-1].strip(), [])
            continue
        if aktuell is None or "=" not in rein:
            raise _unit_ungueltig("aufbau")
        schluessel, _, wert = rein.partition("=")
        aktuell.append((schluessel.strip(), wert.strip()))
    return abschnitte


def _execstart_gut(wert):
    """`<Pfad> takt --dauer`, der Pfad absolut, ohne Leerraum und Sonderzeichen, auf `/firma` endend und gleich dem Wrapper dieser Firma."""
    pfad, _, rest = wert.partition(" ")
    if rest != "takt --dauer" or not pfad.startswith("/") or EXECSTART_VERBOTEN.search(pfad) or not pfad.endswith("/firma"):
        return False
    try:
        return Path(pfad).resolve() == (kern.home() / "firma").resolve()
    except (OSError, RuntimeError):
        return False


def unit_pruefen():
    """U11a: Die installierte Unit muss diese Firma im Dauerlauf starten und von systemd genau aus dieser Datei geladen sein; sonst startete
    `systemctl --user start` nach dem Anhalten einen anderen Takt oder keinen. Fail-closed, erster Befund in dieser Reihenfolge, ohne Pfad in der Antwort:
    `nicht_lesbar`, `aufbau`, `execstart`, `killmode`, `restart`, dann die Frage an systemd (`nicht_geladen`, `anderer_pfad`; ohne Antwort
    `dienst_unerreichbar`). Die übrigen Schlüssel prüft LR34 an der Vorlage."""
    pfad = _unit()
    try:
        text = pfad.read_bytes().decode("utf-8")
    except Exception:  # noqa: BLE001 – fehlt, Ordner, kein UTF-8, Lesefehler: jeder heißt nicht lesbar
        raise _unit_ungueltig("nicht_lesbar")
    service = _unit_abschnitte(text).get("Service", [])

    def werte(name):
        return [w for s, w in service if s == name]
    execstart = werte("ExecStart")
    if len(execstart) != 1 or not _execstart_gut(execstart[0]):
        raise _unit_ungueltig("execstart")
    if werte("KillMode") != ["mixed"]:
        raise _unit_ungueltig("killmode")
    if werte("Restart") != ["on-failure"]:
        raise _unit_ungueltig("restart")
    code, ausgabe = systemctl("show", "-p", "LoadState,FragmentPath", TAKT_UNIT)
    if code != 0:
        raise _unerreichbar("aufruf")
    felder = _show_lesen(ausgabe, ("LoadState", "FragmentPath"))
    if felder is None or not SHOW_WERT.fullmatch(felder["LoadState"]):
        raise _unerreichbar("ausgabe")
    if felder["LoadState"] != "loaded":
        raise _unit_ungueltig("nicht_geladen")
    try:
        gleich = bool(felder["FragmentPath"]) and Path(felder["FragmentPath"]).resolve() == pfad.resolve()
    except (OSError, RuntimeError, ValueError):
        gleich = False
    if not gleich:
        raise _unit_ungueltig("anderer_pfad")


def _merker():
    return kern.laufzeit() / MERKER


def merker_steht():
    return _merker().is_file()


def _merker_setzen():
    pfad = _merker()
    temp = pfad.with_name(pfad.name + ".tmp")
    temp.write_text(json.dumps({"lief": True, "seit": kern.jetzt_iso()}) + "\n", encoding="utf-8")
    temp.replace(pfad)


# --- Naht `dienst` (U10a, Umzug WSL) -----------------------------------------

class DienstLaunchd:
    """Umsetzung der Naht `dienst` unter macOS: der Takt-Dienst über launchctl. Jede Methode löst `launchctl`, `_domain`, `_plist`, `plist_pruefen` und
    `TAKT_DIENST` erst beim Aufruf über das Modul auf; nichts wird beim Import oder in `__init__` festgehalten, so wirken die Patches der Tests."""

    art = "launchd"

    def geladen(self):
        code, _ = launchctl("print", f"{_domain()}/{TAKT_DIENST}")
        return code == 0

    def stoppen(self):
        """bootout; der Exit wird nicht ausgewertet, entscheidend ist der Zustand danach (`_anhalten`)."""
        launchctl("bootout", f"{_domain()}/{TAKT_DIENST}")

    def laden(self):
        """bootstrap mit der Plist. False ohne Datei oder bei Exit ≠ 0."""
        plist = _plist()
        if not plist.is_file():
            return False
        code, _ = launchctl("bootstrap", _domain(), str(plist))
        return code == 0

    def konfiguration_pruefen(self):
        plist_pruefen()

    def ersatz(self, art):
        """U11a: Ersatztext für `start`, `pruefung`, `anhalten` oder `takt_laeuft`, wie vor U11a im Wortlaut."""
        return {"start": ERSATZ_START, "pruefung": ERSATZ_PRUEFUNG, "anhalten": ERSATZ_ANHALTEN, "takt_laeuft": ERSATZ_TAKT_LAEUFT}[art]


class DienstSystemd:
    """U11a (Umzug WSL): Umsetzung der Naht `dienst` unter linux und wsl, der Takt-Dienst über `systemctl --user`. Jede Methode löst `systemctl`,
    `TAKT_UNIT`, `_unit` und `unit_pruefen` erst beim Aufruf über das Modul auf, wie `DienstLaunchd`. Im Zweifel nie „nicht geladen“: Eine Antwort, die
    nicht die erwartete Form hat, ist `dienst_unerreichbar` {ursache: aufruf, ausgabe oder zustand}."""

    art = "systemd"
    LAUFEND = ("active", "activating", "deactivating", "reloading")  # activating auch als auto-restart: der Takt gilt als laufend
    NICHT_LAUFEND = ("inactive", "failed")  # failed: ein aufgegebener Takt gilt als nicht geladen, Einspielen startet ihn nicht

    def geladen(self):
        code, ausgabe = systemctl("show", "-p", "ActiveState,SubState", TAKT_UNIT)
        if code != 0:
            raise _unerreichbar("aufruf")
        felder = _show_lesen(ausgabe, ("ActiveState", "SubState"))
        if felder is None or not all(SHOW_WERT.fullmatch(w) for w in felder.values()):
            raise _unerreichbar("ausgabe")
        if felder["ActiveState"] in self.LAUFEND:
            return True
        if felder["ActiveState"] in self.NICHT_LAUFEND:
            return False
        raise _unerreichbar("zustand")

    def stoppen(self):
        """stop --no-block; der Exit wird nicht ausgewertet, entscheidend ist der Zustand danach (`_anhalten`)."""
        systemctl("stop", "--no-block", TAKT_UNIT)

    def laden(self):
        """daemon-reload, dann start. False ohne Datei der Unit, bei Exit ≠ 0 von daemon-reload (dann kein start) oder von start."""
        if not _unit().is_file():
            return False
        code, _ = systemctl("daemon-reload")
        if code != 0:
            return False
        code, _ = systemctl("start", TAKT_UNIT)
        return code == 0

    def konfiguration_pruefen(self):
        unit_pruefen()

    def ersatz(self, art):
        return {"start": ERSATZ_START_SYSTEMD, "pruefung": ERSATZ_PRUEFUNG_SYSTEMD, "anhalten": ERSATZ_ANHALTEN_SYSTEMD,
                "takt_laeuft": ERSATZ_TAKT_LAEUFT_SYSTEMD}[art]


# Je Betriebsart die Umsetzung (U10a; linux und wsl seit U11a).
DIENSTE = {"macos": DienstLaunchd, "linux": DienstSystemd, "wsl": DienstSystemd}


def dienst():
    """Naht: die Umsetzung für den Takt-Dienst, gewählt über `kern.betriebsart()` (spät über das Modul, ein Patch auf `kern.betriebsart` wirkt). Ruft selbst
    weder launchctl noch ps. Ohne Umsetzung `dienst_nicht_unterstuetzt` {betriebsart, ersatz}; `betriebsart_unbekannt` aus `kern.betriebsart` geht
    unverändert weiter."""
    betriebsart = kern.betriebsart()
    umsetzung = DIENSTE.get(betriebsart)
    if umsetzung is None:
        raise kern.Verweigert("dienst_nicht_unterstuetzt", betriebsart=betriebsart, ersatz=ERSATZ_DIENST)
    return umsetzung()


def dienst_geladen():
    return dienst().geladen()


def _anhalten():
    """bootout, dann bis `ANHALTEN_FRIST_S` warten, bis der Dienst entladen ist und kein Takt-Prozess lebt. launchd entlädt einen Dienst, der gerade endet,
    unter Umständen erst nach dem Exit von bootout (auch mit einem Exit ≠ 0); entscheidend ist der Zustand danach, nicht der Exit."""
    dienst().stoppen()
    warten(lambda: not dienst_geladen() and not prozesse(), ANHALTEN_FRIST_S)
    if dienst_geladen():
        raise kern.Verweigert("takt_nicht_angehalten", ersatz=dienst().ersatz("anhalten"))
    if prozesse():
        raise kern.Verweigert("takt_haelt_nicht", prozesse=len(prozesse()), ersatz="Warten, bis der Takt beendet ist, dann noch einmal einspielen")


def _starten():
    """Startet den Dienst nur, wenn kein Takt-Prozess der Firma lebt und er nicht geladen ist. Liefert die PID oder None."""
    if prozesse() or dienst_geladen():
        laufend = prozesse()
        return laufend[0] if len(laufend) == 1 else None
    if not dienst().laden():
        return None
    laufend = warten(prozesse, START_FRIST_S)
    return laufend[0] if len(laufend) == 1 else None


def _wieder_starten():
    """Startet den Takt (wie `_starten`) und löscht den Merker, sobald der Dienst geladen ist. Liefert {pid} und bei einem gescheiterten Start
    `neustart: fehlgeschlagen`."""
    pid = _starten()
    if dienst_geladen():
        _merker().unlink(missing_ok=True)
    return {"pid": pid} if pid is not None else {"pid": None, "neustart": "fehlgeschlagen"}


def _pruefen_als_prozess():
    """`./firma pruefen` mit dem Code des neuen Stands, als eigener Prozess. Liefert {ok, ergebnisse} ohne Infotexte (sie können Pfade tragen)."""
    cli = kern.geruest() / "plattformen" / "cli.py"
    umgebung = {k: v for k, v in os.environ.items() if not k.startswith(("COASE_", "CLAUDE"))}
    umgebung["COASE_HOME"] = str(kern.home())
    try:
        fertig = subprocess.run([sys.executable, str(cli), "pruefen"], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=umgebung,
                                timeout=PRUEFEN_FRIST_S)
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, "ergebnisse": {}, "grund": "pruefen_nicht_gelaufen"}
    zeilen = fertig.stdout.splitlines()
    try:
        daten = json.loads("\n".join(zeilen[1:]) or "{}")
    except ValueError:
        daten = {}
    ergebnisse = {e.get("pruefung"): bool(e.get("ok")) for e in daten.get("ergebnisse") or [] if isinstance(e, dict)}
    ok = fertig.returncode == 0 and bool(zeilen) and zeilen[0].startswith("DECIDED") and bool(ergebnisse) and all(ergebnisse.values())
    return {"ok": ok, "ergebnisse": ergebnisse, **({} if ok else {"grund": zeilen[0][:80] if zeilen else "ohne_ausgabe"})}


def _version():
    try:
        return str(kern.modell().get("organisation", {}).get("version", ""))
    except (kern.Verweigert, ValueError, OSError):
        return ""


def _ref_pruefen(ref):
    if not ref or ref.startswith("-"):
        raise kern.Verweigert("ref_ungueltig", ersatz="./firma einspielen --ref <Tag, Zweig oder Commit>")
    if not (kern.geruest() / ".git").exists():
        raise kern.Verweigert("geruest_kein_repo")


# --- Zustimmung (S-452, H-47) -----------------------------------------------

def _aufloesen(ref):
    """Der Commit, den `sicherung.update(ref)` auschecken würde: erst `git fetch --tags origin`, wenn es ein Remote gibt, ein Zweigname meint den Stand von
    origin. Der Arbeitsbaum bleibt unberührt."""
    geruest = kern.geruest()
    if sicherung.git("remote", ordner=geruest).stdout.strip():
        sicherung.git("fetch", "--tags", "origin", ordner=geruest, netz=True)
    entfernt = f"refs/remotes/origin/{ref}"
    ziel = entfernt if sicherung.git("rev-parse", "--verify", "-q", entfernt, ordner=geruest, pruefen=False).returncode == 0 else ref
    antwort = integration._git(geruest, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ziel}^{{commit}}")
    commit = antwort.stdout.strip()
    if antwort.returncode != 0 or not zustimmung.SHA.fullmatch(commit):
        raise kern.Verweigert("ref_unbekannt", ref=ref, ersatz="./firma einspielen --ref <Tag, Zweig oder Commit>")
    return commit


def vollmacht_stand_pruefen(commit):
    """S-697: Vergleicht den laufenden Stand des Gerüsts mit `commit` (`vollmacht.einspielen_pruefen`, `vollmacht_ausnahme:<id>`)."""
    import vollmacht
    if vollmacht.auftrag() is None:
        return
    geruest = kern.geruest()

    def leser(stand):
        def inhalt(pfad):
            antwort = integration._git(geruest, "show", "--end-of-options", f"{stand}:{pfad}")
            return antwort.stdout if antwort.returncode == 0 else None
        return inhalt

    geaendert = vollmacht.stand_pfade(integration._git(geruest, *vollmacht.STAND_DIFF, "--end-of-options", "HEAD", commit, "--"))
    vollmacht.einspielen_pruefen(leser("HEAD"), leser(commit), geaendert)


def zweite_stimme_pruefen(commit):
    """S-667 (E7-f3): unter Vollmacht nach den Ausnahmen (`vollmacht_stand_pruefen`) der Beleg der zweiten Stimme zu genau diesem Commit, bevor etwas angehalten
    wird (`vollmacht.zweite_stimme_vorab`). Verwendet wird er erst mit dem Nachweis der Handlung. Ohne Vollmacht oder bei ausgeschaltetem Schalter wirkungslos."""
    import vollmacht
    vollmacht.zweite_stimme_vorab(commit)


def _baum_von(ordner, commit):
    """Baum des Commits in diesem Repo, None wenn es ihn dort nicht gibt."""
    antwort = integration._git(ordner, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{commit}^{{tree}}")
    return antwort.stdout.strip() if antwort.returncode == 0 else None


def _baum_einer_zeile(commit):
    """Baum des Commits einer Zeile in `zustimmungen`: im Gerüst, sonst im Produkt. Ist das Produkt nicht lesbar, None: Dann zählt für diese Zeile nur der
    Commit selbst (der Rückweg hängt so nicht am Produkt; für einen neuen Stand liest `_aus_dem_produkt` das Produkt und verweigert)."""
    baum = _baum_von(kern.geruest(), commit)
    repo = kern.home() / "produkte" / zustimmung.ORG_PRODUKT
    if baum or not (repo / ".git").exists():
        return baum
    try:
        return _baum_von(repo, commit)
    except kern.Verweigert:
        return None


def _zeilen_zum_stand(commit):
    """Zeilen in `zustimmungen` zu diesem Commit oder zu einem Commit mit gleichem Baum, die zum Commit selbst zuerst, je neueste zuerst. Je Zeile
    `gilt`: zugestimmt, oder freigegeben mit erteilter Freigabe der Art organisation durch den Gründer."""
    baum = _baum_von(kern.geruest(), commit)
    with kern.lesen() as db:
        zeilen = kern.zeilen(db.execute(
            "SELECT z.id, z.commit_hash, z.ergebnis, z.freigabe, f.art AS f_art, f.status AS f_status, f.mensch AS f_mensch FROM zustimmungen z "
            "LEFT JOIN freigaben f ON f.id = z.freigabe WHERE z.produkt = ? ORDER BY z.rowid DESC", (zustimmung.ORG_PRODUKT,)))
    treffer = [z for z in zeilen if z["commit_hash"] == commit]
    treffer += [z for z in zeilen if z["commit_hash"] != commit and baum and _baum_einer_zeile(z["commit_hash"]) == baum]
    for z in treffer:
        z["gilt"] = z["ergebnis"] == "zugestimmt" or (
            z["ergebnis"] == "freigegeben" and (z["f_art"], z["f_status"], z["f_mensch"]) == ("organisation", "erteilt", "gruender"))
    return treffer


def _schon_eingespielt():
    """Commits, auf denen das Gerüst steht oder laut Kette schon einmal stand (`sicherung.update`, alt und neu)."""
    kopf = integration._git(kern.geruest(), "rev-parse", "--verify", "--quiet", "HEAD^{commit}").stdout.strip()
    staende = {kopf}
    for e in kern.nachweise_lesen():
        if e.get("art") == "sicherung.update" and e.get("ergebnis") == "DECIDED":
            staende |= {e["daten"].get("alt"), e["daten"].get("neu")}
    return {s for s in staende if isinstance(s, str) and zustimmung.SHA.fullmatch(s)}


def _blobs_der_aenderungen(ordner, *auswahl):
    """Alle Blobs, die ein Commit der Auswahl gegenüber einem seiner Eltern neu setzt (`-m`: gegen jeden Elternteil, `--root`: auch der erste Commit),
    ohne Untermodule und Löschungen. So zählt auch ein Inhalt, den ein späterer Commit wieder entfernt. None, wenn git die Auswahl nicht lesen kann."""
    antwort = integration._git(ordner, "log", "--raw", "--no-abbrev", "--no-renames", "-m", "--root", "--format=", *auswahl, "--")
    if antwort.returncode != 0:
        return None
    felder = (zeile.split("\t", 1)[0].split() for zeile in antwort.stdout.splitlines() if zeile.startswith(":"))
    return {f[3] for f in felder if f[1] not in ("000000", "160000")}


def _blobs_im_stand(ordner, commit):
    """Alle Blobs im Baum eines Stands. None, wenn git ihn nicht lesen kann."""
    antwort = integration._git(ordner, "ls-tree", "-r", "--full-tree", commit, "--")
    if antwort.returncode != 0:
        return None
    felder = (zeile.split("\t", 1)[0].split() for zeile in antwort.stdout.splitlines() if zeile)
    return {f[2] for f in felder if f[1] == "blob"}


def _aus_dem_produkt(commit, eingespielt):
    """Bringt dieser Stand Inhalt aus dem Produkt `organisation` neu ins Gerüst (S-703)? Gemessen an Dateiinhalten (Blobs), unabhängig von Pfad, Commit und
    Baum. Blobs aus Produktzweigen setzen die Commits der Zweige ohne alles, was aus dem Gerüst kam (die Kopie beim Anlegen und jeder mit `produkt
    abgleichen` geholte Stand, beides laut Kette). Nicht neu ist ein Blob im Baum eines dieser Stände aus dem Gerüst oder eines schon eingespielten Stands.
    Ja, wenn der Ziel-Commit oder ein anderer neu ins Gerüst gebrachter Commit (nicht Vorfahr eines schon eingespielten Stands) einen übrigen Blob trägt.
    Sonst ist es ein Gerüst-Patch, auch wenn sein Baum von allen bekannten abweicht.
    Fail-closed: Gab es das Produkt laut Kette und es ist samt Blobs nicht lesbar, `produkt_unlesbar`."""
    herkunft = {e["daten"].get("commit") for e in kern.nachweise_lesen() if e.get("ergebnis") == "DECIDED" and e["daten"].get("produkt") == zustimmung.ORG_PRODUKT
                and (e["art"] == "integration.geruest_geholt" or (e["art"] == "integration.produkt_anlegen" and e["daten"].get("herkunft") == "geruest"))}
    herkunft = sorted(h for h in herkunft if h)
    repo = kern.home() / "produkte" / zustimmung.ORG_PRODUKT
    unlesbar = kern.Verweigert("produkt_unlesbar", produkt=zustimmung.ORG_PRODUKT)
    if not (repo / ".git").exists():
        if herkunft:
            raise unlesbar
        return False
    geruest = kern.geruest()
    bekannt = sorted(s for s in eingespielt if _baum_von(geruest, s))
    auswahl = ("--branches", "--not", *herkunft)
    # `--verify-objects` liest jedes Objekt der Auswahl: Fehlt oder bricht ein Blob, ist das Produkt nicht lesbar.
    if integration._git(repo, "rev-list", "--objects", "--verify-objects", "--quiet", *auswahl, "--").returncode != 0:
        raise unlesbar
    produkt = _blobs_der_aenderungen(repo, *auswahl)
    gebracht = _blobs_der_aenderungen(geruest, commit, "--not", *bekannt)
    ziel = _blobs_im_stand(geruest, commit)
    alt = [_blobs_im_stand(repo, h) for h in herkunft] + [_blobs_im_stand(geruest, s) for s in bekannt]
    if produkt is None or gebracht is None or ziel is None or None in alt:
        raise unlesbar
    return bool(((gebracht | ziel) & produkt).difference(*alt))


def zustimmung_pruefen(commit, notfallpatch=None):
    """S-452 (H-47): Ein Stand aus dem Produkt `organisation` braucht eine Zustimmung (Zeile in `zustimmungen`: zugestimmt, oder freigegeben mit Freigabe Art
    organisation) zum Commit oder zu einem Commit mit gleichem Baum. Ein Gerüst-Patch und der Rückweg auf einen schon einmal eingespielten Stand gehen ohne.
    Produktinhalt ohne gültige Zustimmung geht nur als Notfallpatch (S-703, `notfallpatch`: die geprüften Angaben). Wo keiner nötig ist,
    `notfallpatch_nicht_noetig`, damit keiner zu Unrecht in der Kette steht.
    Liefert {id, ergebnis[, freigabe]} oder {vermerk, art: rueckweg|patch|notfallpatch}; sonst REFUSED zustimmung_fehlt."""
    zeilen = _zeilen_zum_stand(commit)
    bezug = next(({"id": z["id"], "ergebnis": z["ergebnis"], **({"freigabe": z["freigabe"]} if z["ergebnis"] == "freigegeben" else {})}
                  for z in zeilen if z["gilt"]), None)
    if bezug is None:
        eingespielt = _schon_eingespielt()
        if commit in eingespielt:
            bezug = {"vermerk": OHNE_ZUSTIMMUNG, "art": "rueckweg"}
        elif not zeilen and not _aus_dem_produkt(commit, eingespielt):
            bezug = {"vermerk": OHNE_ZUSTIMMUNG, "art": "patch"}
    if bezug is not None:
        if notfallpatch is not None:
            raise kern.Verweigert("notfallpatch_nicht_noetig", commit=commit, zustimmung=bezug,
                                  ersatz=f"Ohne {NOTFALL_SCHALTER} und die Angaben einspielen; nichts wurde angehalten")
        return bezug
    if notfallpatch is not None:
        return {"vermerk": NOTFALL_VERMERK, "art": "notfallpatch"}
    letzte = zeilen[0] if zeilen else None
    ursache = "keine_zeile" if letzte is None else "freigabe_fehlt" if letzte["ergebnis"] == "freigegeben" else letzte["ergebnis"]
    raise kern.Verweigert("zustimmung_fehlt", commit=commit, ursache=ursache,
                          **({"zustimmung": {"id": letzte["id"], "ergebnis": letzte["ergebnis"]}} if letzte else {}), ersatz=ERSATZ_ZUSTIMMUNG)


# --- Modell vor update (S-492, N-8) -----------------------------------------

def _modell_nicht_pruefbar(ursache, commit):
    return kern.Verweigert("modell_nicht_pruefbar", ursache=ursache, commit=commit, ersatz=ERSATZ_MODELL)


def _git_roh(*teile, eingabe=b""):
    """Wie `integration._git` im Gerüst, aber mit Bytes: Der Linter soll genau den Inhalt sehen, der im Commit steht. None, wenn git scheitert."""
    geruest = kern.geruest()
    prueflauf.git_konfiguration_pruefen(geruest)
    antwort = subprocess.run(["git", "-C", str(geruest), *integration.OHNE_HOOKS, *teile], input=eingabe, capture_output=True, timeout=MODELL_FRIST_S,
                             env={**sicherung.git_umgebung(), **prueflauf.git_orte(geruest)})
    return antwort.stdout if antwort.returncode == 0 else None


def _baum_schreiben(commit, ziel):
    """Schreibt die Dateien des Commits nach `ziel`, roh aus den Blobs: weder Attribute noch Filter ändern den Inhalt oder lassen Dateien weg. Verweise,
    Untermodule, Pfade aus dem Ziel hinaus und Pfade, die sich auf diesem Rechner überdecken, gehen nicht (fail-closed). Liefert die Ursache, leer bei
    Erfolg."""
    liste = _git_roh("ls-tree", "-r", "-z", "--full-tree", commit)
    if liste is None:
        return "stand_unlesbar"
    eintraege = []
    for zeile in filter(None, liste.split(b"\0")):
        kopf, _, pfad = zeile.partition(b"\t")
        modus, art, objekt = kopf.split()
        teile = pfad.split(b"/")
        if modus not in (b"100644", b"100755") or art != b"blob" or {b"", b".", b".."} & set(teile):
            return "stand_eintrag"
        eintraege.append((objekt, os.fsdecode(pfad)))
    roh = _git_roh("cat-file", "--batch", eingabe=b"".join(objekt + b"\n" for objekt, _ in eintraege))
    if roh is None:
        return "stand_unlesbar"
    stelle = 0
    for objekt, pfad in eintraege:
        ende = roh.find(b"\n", stelle)
        kopf = roh[stelle:ende].split() if ende >= 0 else []
        if len(kopf) != 3 or kopf[:2] != [objekt, b"blob"]:
            return "stand_unlesbar"
        stelle = ende + 1 + int(kopf[2]) + 1
        if stelle > len(roh):
            return "stand_unlesbar"
        datei = ziel / pfad
        datei.parent.mkdir(parents=True, exist_ok=True)
        with open(datei, "xb") as f:  # x: Zwei Pfade, die sich nur in der Schreibweise unterscheiden, überdecken sich nicht still
            f.write(roh[ende + 1:stelle - 1])
    return ""


def modell_pruefen(commit):
    """S-492 (N-8 Teil einspielen, A-k27): Das Modell von `commit` muss den Linter bestehen, bevor `update` läuft. Der Linter kommt aus demselben
    Commit: Regeln und feste Listen gehören zum Stand, und ein Linter des laufenden Stands sperrte den Rückweg und jedes Release, das beides zugleich ändert.
    Er liest eine Kopie des Stands; von dort läuft nur diese eine Datei, kein anderes Modul (`-I`, Arbeitsordner außerhalb der Kopie), und erst nach der
    Zustimmung. Grün heißt Exit 0 und als letzte Zeile `Befunde: 0`. Sonst REFUSED `modell_ungueltig` (Zahl der Befunde je Regel; die Texte nur auf
    stderr, sie tragen Inhalt des neuen Stands) oder `modell_nicht_pruefbar` (`ursache`: linter_fehlt, stand_unlesbar, stand_eintrag, zeitlimit, dateifehler)."""
    venv = kern.home() / ".venv" / "bin" / "python3"
    umgebung = {k: v for k, v in os.environ.items() if not k.startswith(("COASE_", "CLAUDE", "GIT_", "PYTHON"))}
    try:
        linter = _git_roh("cat-file", "blob", f"{commit}:{MODELL_LINTER}")
        if linter is None:
            raise _modell_nicht_pruefbar("linter_fehlt", commit)
        with tempfile.TemporaryDirectory(prefix="modell-") as ordner:
            ordner = Path(ordner).resolve()
            stand, skript = ordner / "stand", ordner / "linter" / "lint_model.py"
            for neu in (stand, skript.parent):
                neu.mkdir()
            skript.write_bytes(linter)
            ursache = _baum_schreiben(commit, stand)
            if ursache:
                raise _modell_nicht_pruefbar(ursache, commit)
            fertig = subprocess.run([str(venv if venv.exists() else sys.executable), "-I", "-B", "-X", "utf8", str(skript), str(stand)], cwd=skript.parent, env=umgebung,
                                    capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=MODELL_FRIST_S)
    except subprocess.TimeoutExpired:
        raise _modell_nicht_pruefbar("zeitlimit", commit) from None
    except (OSError, ValueError):
        raise _modell_nicht_pruefbar("dateifehler", commit) from None
    zeilen = fertig.stdout.strip().splitlines()
    if fertig.returncode == 0 and zeilen and zeilen[-1] == "Befunde: 0":
        return
    print("\n".join([fertig.stdout.strip(), fertig.stderr.strip()]).strip(), file=sys.stderr)
    regeln = {}
    for zeile in zeilen:
        treffer = LINTER_BEFUND.match(zeile)
        if treffer:
            regeln[treffer[1]] = regeln.get(treffer[1], 0) + 1
    raise kern.Verweigert("modell_ungueltig", commit=commit, befunde=regeln, exit_code=fertig.returncode, ersatz=ERSATZ_MODELL)


# --- Notfallpatch (S-703) ---------------------------------------------------

def _notfall_pruefen(angaben, mensch):
    """Weg und Pflichtangaben des Notfallpatchs, vor jeder Wirkung. Liefert die fünf Angaben ohne Leerraum am Rand."""
    handlung_weg.nur_gruender_terminal(mensch, NOTFALL_ART)
    angaben = angaben if isinstance(angaben, dict) else {}
    werte = {f: angaben[f].strip() if isinstance(angaben.get(f), str) else "" for f in NOTFALL_FELDER}
    fehlt = [f for f in NOTFALL_FELDER if not werte[f]]
    if fehlt:
        raise kern.Verweigert("notfallpatch_angabe_fehlt", fehlt=fehlt,
                              ersatz=f"{NOTFALL_SCHALTER} mit " + " ".join(f"--{f} <Text>" for f in NOTFALL_FELDER) + "; nichts wurde angehalten")
    return werte


def notfallpatches(tag=""):
    """Alle Notfallpatches laut Kette, älteste zuerst; mit `tag` (JJJJ-MM-TT, UTC) nur die dieses Tags. Keiner läuft von selbst ab."""
    return [e for e in kern.nachweise_lesen() if e.get("art") == NOTFALL_ART and e.get("ergebnis") == "DECIDED" and str(e.get("ts", "")).startswith(tag)]


def notfall_zeile(eintrag):
    """Eine Zeile für `lage` und Tagesblatt: Commit, Zeitpunkt und die fünf Angaben, Zeilenumbrüche darin als Leerzeichen."""
    daten = eintrag["daten"]
    angaben = "; ".join(f"{f.capitalize()}: {' '.join(str(daten.get(f, '')).split())}" for f in NOTFALL_FELDER)
    return f"Notfallpatch {daten.get('commit')} am {eintrag['ts']}: {angaben}"


def _notfall_nachweisen(commit, angaben, akteur):
    """Schreibt den Nachweis, wenn das Gerüst auf `commit` steht, unabhängig davon, wie `update` endete."""
    if integration._git(kern.geruest(), "rev-parse", "--verify", "--quiet", "HEAD^{commit}").stdout.strip() == commit:
        kern.nachweis(NOTFALL_ART, {"commit": commit, "schalter": NOTFALL_SCHALTER, **angaben}, akteur=akteur)


# --- DB-Sicherung vor dem Update und ihr Rückweg (RS-04) ----------------------

def _db_sicherungen():
    return kern.laufzeit() / DB_SICHERUNGEN


def _geruest_kopf():
    """HEAD des Gerüsts, gelesen wie in `_schon_eingespielt`; leer ohne Commit."""
    return integration._git(kern.geruest(), "rev-parse", "--verify", "--quiet", "HEAD^{commit}").stdout.strip()


def _sha256(pfad):
    summe = hashlib.sha256()
    with open(pfad, "rb") as datei:
        for block in iter(lambda: datei.read(1 << 20), b""):
            summe.update(block)
    return summe.hexdigest()


def _stamm(pfad):
    """`<zeit>-<alt[:12]>` einer Datei der Ablage, ohne jede Endung (.sqlite, .json, .tmp)."""
    return pfad.name.split(".", 1)[0]


def db_sicherungen_lesen():
    """[(Pfad der .json, Angaben)] aller lesbaren Sicherungen, die jüngste zuerst (nach `zeit`). Eine unlesbare .json zählt nicht."""
    ordner = _db_sicherungen()
    liste = []
    for datei in sorted(ordner.glob("*.json")) if ordner.is_dir() else []:
        try:
            angaben = json.loads(datei.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(angaben, dict) and isinstance(angaben.get("alt"), str) and isinstance(angaben.get("zeit"), str):
            liste.append((datei, angaben))
    return sorted(liste, key=lambda e: (e[1]["zeit"], e[0].name), reverse=True)


def _db_aufraeumen(neu):
    """Behält je `alt` die jüngste Sicherung und davon die jüngsten `DB_SICHERUNGEN_HOECHSTENS`, immer die eben geschriebene (`neu`, Stamm). Alles andere in
    der Ablage wird gelöscht, auch Reste ohne lesbare Angaben."""
    behalten, alte = {neu}, set()
    for datei, angaben in db_sicherungen_lesen():
        if angaben["alt"] in alte:
            continue
        alte.add(angaben["alt"])
        if len(behalten | {_stamm(datei)}) <= DB_SICHERUNGEN_HOECHSTENS:
            behalten.add(_stamm(datei))
    for datei in _db_sicherungen().iterdir():
        if datei.is_file() and _stamm(datei) not in behalten:
            datei.unlink(missing_ok=True)


def _db_sichern(alt, ziel):
    """RS-04: Kopie von `firma.sqlite` vor `sicherung.update`, über die Backup-API in einer Schreibtransaktion (Muster `sicherung._laufzeit_kopieren`, ohne
    Kette, Konfiguration und VACUUM), danach `journal_mode=DELETE` an der Kopie. Erst `.tmp`, dann umbenennen; danach räumt `_db_aufraeumen` auf. Kein
    Nachweis. Liefert {datei (nur der Name), alt, ziel, sha256}."""
    ordner = _db_sicherungen()
    ordner.mkdir(parents=True, exist_ok=True)
    jetzt = datetime.now(timezone.utc)
    stamm = f"{jetzt.strftime('%Y%m%dT%H%M%SZ')}-{alt[:12]}"
    datei, angaben_datei = ordner / f"{stamm}.sqlite", ordner / f"{stamm}.json"
    temp, angaben_temp = ordner / f"{stamm}.sqlite.tmp", ordner / f"{stamm}.json.tmp"
    try:
        temp.unlink(missing_ok=True)
        with kern.transaktion():
            with kern.lesen() as quelle:
                kopie = sqlite3.connect(temp)
                try:
                    quelle.backup(kopie)
                finally:
                    kopie.close()
        kopie = sqlite3.connect(temp)
        try:
            kopie.execute("PRAGMA journal_mode=DELETE")
            migrationen = sorted(z[0] for z in kopie.execute("SELECT name FROM migrationen"))
        finally:
            kopie.close()
        summe = _sha256(temp)
        angaben = {"alt": alt, "ziel": ziel, "zeit": jetzt.isoformat(timespec="microseconds"), "sha256": summe, "migrationen": migrationen}
        angaben_temp.write_text(json.dumps(angaben, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        temp.replace(datei)
        angaben_temp.replace(angaben_datei)
    except BaseException:
        for rest in (temp, angaben_temp):
            rest.unlink(missing_ok=True)
        raise
    _db_aufraeumen(stamm)
    return {"datei": datei.name, "alt": alt, "ziel": ziel, "sha256": summe}


def _db_migrationen(db):
    return sorted(z[0] for z in db.execute("SELECT name FROM migrationen"))


def _db_zurueckspielen(datei):
    """Spielt `datei` über die Backup-API in `kern.db_pfad()`. SQLite schreibt dabei wie jeder Schreiber durch das WAL der Betriebs-DB; kein `-wal` und kein
    `-shm` überdeckt danach einen alten Stand. Takt und Läufe sind vorher geprüft aus. Danach ein Checkpoint, der das WAL in die Datei schreibt. Liefert die
    Namen in `migrationen` der zurückgespielten DB, gelesen ohne `kern.verbinden` (das migrierte sonst)."""
    quelle = sqlite3.connect(f"{datei.resolve().as_uri()}?mode=ro", uri=True)
    try:
        ziel = sqlite3.connect(kern.db_pfad(), timeout=30)
        try:
            ziel.execute("PRAGMA busy_timeout=30000")
            quelle.backup(ziel)
            ziel.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            return _db_migrationen(ziel)
        finally:
            ziel.close()
    finally:
        quelle.close()


@kern.antwortet
def sicherung_wiederherstellen_mensch(mensch):
    """RS-04 (Gruender 09.12.): `./firma sicherung wiederherstellen --mensch gruender` spielt die DB-Sicherung zurück, die das Einspielen vor dem Update angelegt hat,
    passend zum HEAD des Gerüsts nach dem Code-Rückweg (`alt` == HEAD; bei mehreren die jüngste). Nur der Gründer im eigenen Terminal. Jede Weigerung vor einer
    Änderung an der DB: `nur_gruender_terminal`, Menschenprüfung, `dienst_nicht_unterstuetzt` (Betriebsart ohne Umsetzung, Naht `dienst`) bzw.
    `dienst_unerreichbar` (linux/wsl ohne User-Bus, U11a), `takt_laeuft` (Ersatz je Plattform),
    `lauf_aktiv`, `update_offene_sitzung`, `sicherung_fehlt` {kopf},
    `sicherung_veraendert` {datei}. Danach der Nachweis `sicherung.wiederhergestellt` in die zurückgespielte DB; nachweis.jsonl wird nie gekürzt oder kopiert,
    die Sicherungsdatei bleibt liegen und byte-gleich. O175r (k1): Zurückgespielt wird eine Arbeitskopie, in der `nachweis_kopf` schon auf dem Ende der Kette
    steht (`_db_zurueckspielen_mit_kopf`). O175t (k2): Antwort und Nachweis nennen in `nach_sicherung` {zeilen, von, bis} die Kettenzeilen nach dem
    Sicherungsstand (`_abstand_zur_kette`, vor dem Tausch)."""
    handlung_weg.nur_gruender_terminal(mensch, WIEDERHERSTELLEN_HANDLUNG)
    akteur = kern.mensch_pruefen(mensch)
    if dienst_geladen() or prozesse():
        raise kern.Verweigert("takt_laeuft", ersatz=dienst().ersatz("takt_laeuft"))
    launcher.aufraeumen()
    laeufe = [a["run"] for a in launcher.aktive_laeufe()]
    if laeufe:
        raise kern.Verweigert("lauf_aktiv", laeufe=laeufe, ersatz="Warten, bis die Läufe enden (./firma status), oder ./firma stop; die DB ist unverändert")
    sitzungen = launcher.offene_sitzungen()
    if sitzungen:
        raise kern.Verweigert("update_offene_sitzung", sitzungen=sitzungen, ersatz="Erst die Sitzung beenden (./firma stab, ./firma architekt)")
    kopf = _geruest_kopf()
    passend = [(d, a) for d, a in db_sicherungen_lesen() if kopf and a["alt"] == kopf]
    if not passend:
        raise kern.Verweigert("sicherung_fehlt", kopf=kopf, ersatz=ERSATZ_WIEDERHERSTELLEN)
    angaben_datei, angaben = passend[0]
    datei = angaben_datei.with_suffix(".sqlite")
    if not datei.is_file() or _sha256(datei) != angaben.get("sha256"):
        raise kern.Verweigert("sicherung_veraendert", datei=datei.name, ersatz="Die Sicherung ist nicht die, die das Einspielen geschrieben hat; "
                                                                               "die DB ist unverändert")
    with kern.lesen() as db:
        vorher = _db_migrationen(db)
    abstand = _abstand_zur_kette(datei)  # O175t (k2): vor dem Tausch, Kopf der Sicherung gegen das Ende der Kette
    nachher = _db_zurueckspielen_mit_kopf(datei, angaben)
    with kern.transaktion() as db:
        # O175r (k1): Der Kopf steht schon in der getauschten DB am Ende der Kette (`_db_zurueckspielen_mit_kopf`). Scheitert nur dieser Nachweis, bleiben
        # die Zeilen nach der Sicherung wirksam; kein späterer Nachweis gleicht sie als REVERTED aus.
        kern.nachweis(WIEDERHERSTELLEN_NACHWEIS, {"datei": datei.name, "alt": kopf, "zeit": angaben["zeit"], "migrationen_vorher": vorher,
                                                  "migrationen_nachher": nachher, NACH_SICHERUNG: abstand}, akteur=akteur, db=db)
    return {"datei": datei.name, "alt": kopf, "zeit": angaben["zeit"], NACH_SICHERUNG: abstand}


# O175t (k2): Feld in Antwort und Nachweis von `sicherung_wiederherstellen_mensch`: {zeilen, von, bis} der Kettenzeilen nach dem Sicherungsstand
NACH_SICHERUNG = "nach_sicherung"


def _abstand_zur_kette(datei):
    """O175t (k2): Wie viele Zeilen der Kette liegen nach dem Stand der Sicherung `datei`? Vergleicht `nachweis_kopf` der Sicherung (nur gelesen, ohne Kopf 0)
    mit der letzten Zeile der Kette vor dem Tausch. Liefert {zeilen, von, bis}; ohne Zeilen danach {0, 0, 0}. Schreibt nichts."""
    quelle = sqlite3.connect(f"{datei.resolve().as_uri()}?mode=ro", uri=True)
    try:
        zeile = quelle.execute("SELECT seq FROM nachweis_kopf WHERE id = 1").fetchone()
    finally:
        quelle.close()
    stand = zeile[0] if zeile and isinstance(zeile[0], int) else 0
    letzter = kern._letzter_eintrag()
    ende = letzter["seq"] if letzter and isinstance(letzter.get("seq"), int) else 0
    if ende <= stand:
        return {"zeilen": 0, "von": 0, "bis": 0}
    return {"zeilen": ende - stand, "von": stand + 1, "bis": ende}


ARBEITSKOPIE_ENDUNG = ".arbeit.tmp"  # O175r (k1): Arbeitskopie der Sicherung neben ihr, `_stamm` gleich, fällt nach dem Tausch


def _db_zurueckspielen_mit_kopf(datei, angaben):
    """O175r (k1): Kopiert die Sicherung `datei` in eine Arbeitskopie daneben, prüft deren sha256 gegen die Angaben (`sicherung_veraendert`), setzt in der
    Kopie `nachweis_kopf` auf die letzte Zeile der Kette (`kern._kopf_an_kette`) und spielt die Kopie mit `_db_zurueckspielen` zurück: Der Kopf ist so Teil des
    atomaren Tauschs. Die Sicherungsdatei wird nur gelesen und bleibt byte-gleich; die Arbeitskopie fällt in jedem Fall. Liefert die Migrationen."""
    arbeit = datei.with_name(datei.name + ARBEITSKOPIE_ENDUNG)
    try:
        with open(datei, "rb") as quelle, open(arbeit, "wb") as ziel:
            for block in iter(lambda: quelle.read(1 << 20), b""):
                ziel.write(block)
            ziel.flush()
            os.fsync(ziel.fileno())
        if _sha256(arbeit) != angaben.get("sha256"):
            raise kern.Verweigert("sicherung_veraendert", datei=datei.name, ersatz="Die Sicherung ist nicht die, die das Einspielen geschrieben hat; "
                                                                                   "die DB ist unverändert")
        kopie = sqlite3.connect(arbeit)
        try:
            kern._kopf_an_kette(kopie)
            kopie.commit()
        finally:
            kopie.close()
        return _db_zurueckspielen(arbeit)
    finally:
        for rest in (arbeit, arbeit.with_name(arbeit.name + "-journal")):
            rest.unlink(missing_ok=True)


@kern.antwortet
def einspielen(ref="", mensch="gruender", notfallpatch=None):
    """`notfallpatch`: None, oder mit `--notfallpatch` die Angaben {regel, ausnahme, warum, grenze, ablauf} (S-703)."""
    akteur = kern.mensch_pruefen(mensch)
    if notfallpatch is not None:
        notfallpatch = _notfall_pruefen(notfallpatch, mensch)
    _ref_pruefen(ref)
    launcher.aufraeumen()
    laeufe = [a["run"] for a in launcher.aktive_laeufe()]
    if laeufe:
        raise kern.Verweigert("lauf_aktiv", laeufe=laeufe, ersatz="Warten, bis die Läufe enden (./firma status), oder ./firma stop; nichts wurde angehalten")
    sitzungen = launcher.offene_sitzungen()
    if sitzungen:
        raise kern.Verweigert("update_offene_sitzung", sitzungen=sitzungen, ersatz="Erst die Sitzung beenden (./firma stab, ./firma architekt)")
    geladen = dienst_geladen()
    vorher = prozesse()
    lief = geladen or merker_steht()
    if vorher and not geladen:
        if lief:
            raise kern.Verweigert("takt_haelt_nicht", prozesse=len(vorher), ersatz="Warten, bis der alte Takt-Prozess endet, dann noch einmal einspielen; "
                                  "der Takt startet danach wieder")
        raise kern.Verweigert("takt_ohne_dienst", prozesse=len(vorher), ersatz="Der Takt läuft von Hand: dort mit Strg-C beenden, dann einspielen")
    if lief:
        dienst().konfiguration_pruefen()
    commit = _aufloesen(ref)
    vollmacht_stand_pruefen(commit)  # S-697: unter Vollmacht nie ein Stand, der ihre Grenzen ändert; ohne Vollmacht wirkungslos
    zweite_stimme_pruefen(commit)  # S-667: erst die Ausnahmen, dann der Beleg; noch ist nichts angehalten
    bezug = zustimmung_pruefen(commit, notfallpatch)  # S-452
    modell_pruefen(commit)  # S-492: letzte Vorprüfung, noch ist nichts angehalten
    version_alt = _version()
    if lief:
        _merker_setzen()
    try:
        if geladen:
            _anhalten()
        db_sicherung = _db_sichern(_geruest_kopf(), commit)  # RS-04: bei jedem Einspielen, vor update; scheitert sie, läuft kein update
        try:
            antwort = sicherung.update(commit, mensch)  # genau der geprüfte Commit, auch wenn sich der Zweig inzwischen bewegt
        finally:
            if notfallpatch is not None:  # S-703: vor pruefen und Taktstart; was danach scheitert, nimmt den Nachweis nicht mehr weg
                _notfall_nachweisen(commit, notfallpatch, akteur)
        if antwort["status"] == "DECIDED":
            version_neu = _version()
            pruefung = _pruefen_als_prozess()
    except BaseException:  # Ausnahme, Strg-C, SIGTERM (cli._sigterm): der Takt im Zustand von vorher, auch mitten in pruefen
        if lief:
            _wieder_starten()
        raise
    if antwort["status"] != "DECIDED":
        takt = {"lief": lief, **(_wieder_starten() if lief else {"pid": None})}
        raise kern.Verweigert(antwort["grund"], update=antwort["daten"], takt=takt, **({"ersatz": dienst().ersatz("start")} if takt.get("neustart") else {}))
    update = antwort["daten"]
    ergebnis = {"alt": update["alt"], "neu": update["neu"], "version_alt": version_alt, "version_neu": version_neu,
                "konflikte": update.get("konflikte") or [], "pruefen": pruefung, "zustimmung": bezug, "db_sicherung": db_sicherung}
    if not pruefung["ok"]:
        raise kern.Verweigert("pruefung_fehlgeschlagen", **ergebnis, takt={"lief": lief, "pid": None}, ersatz=dienst().ersatz("pruefung"))
    neustart = _wieder_starten() if lief else {"pid": None}
    pid = neustart["pid"]
    nachher = prozesse()
    abschluss = len(nachher) == (1 if lief else 0) and (not lief or pid is not None)
    takt = {"lief": lief, **neustart, "prozesse": len(nachher)}
    if not abschluss:
        if neustart.get("neustart"):
            raise kern.Verweigert("abschluss_fehlgeschlagen", **ergebnis, takt=takt, ersatz=dienst().ersatz("start"))
        raise kern.Verweigert("abschluss_fehlgeschlagen", **ergebnis, takt=takt,
                              ersatz="Takt-Prozesse mit `./firma architekt lage` prüfen; der Takt soll genau einmal laufen, wenn er vorher lief")
    import aussen
    ergebnis["arbeitsplatz"] = aussen.arbeitsplatz_nennen()  # S-441 (SV-08): Das Einspielen nennt den Schlüssel des Browser-Arbeitsplatzes
    ergebnis["ablage"] = aussen.ablage_nennen()  # S-442 (Z36-k4): Das Einspielen nennt ablage_go als Pflichtschritt
    kern.nachweis("einspielen.einspielen", {**ergebnis, "takt": takt}, akteur=akteur)
    return {**ergebnis, "takt": takt}


# --- Bündelübernahme (BP2-S2.1, Z-46 Punkt 7) ---------------------------------

BUENDEL_REF = "refs/buendel/"  # `<kopf>` dahinter; nie ein Hauptzweig, nie ein Story-Zweig
BUENDEL_FRIST_S = 120


@kern.antwortet
def buendel_uebernehmen_mensch(mensch, datei, kopf, produkt=""):
    """`./firma buendel uebernehmen <datei> <kopf>` (BP2-S2.1, ADR 126; Muster S-866/S-887: Übernahme des Bündels einer Vorarbeit): legt die Commits einer
    Git-Bundle-Datei als `refs/buendel/<kopf>` im Produkt ab (Standard `organisation`). Der Hauptzweig, die Story-Zweige und die Arbeitsbäume bewegen sich nicht;
    in den Hauptzweig kommt der Stand nur über eine Story und die Merge-Queue. Gruender oder das Sparring im eigenen Terminal (`kern.mensch_pruefen`), kein
    Agent der Firma. S-1745 (E16-21): Der Weg des Architekten geht nur unter seiner Vollmacht (`--als architekt --vollmacht --grund … --ruecknahme …`) und bei
    eingeschaltetem k9-Schalter `buendel_uebernehmen_architekt`, sonst `nur_gruender_terminal`. Für ihn zusätzlich `buendel_nur_organisation` und
    `buendel_ohne_hauptzweig` (der Kopf enthält den aktuellen Hauptzweig nicht), je ohne Ref. Fail-closed, vor jeder Wirkung: `buendel_kopf_ungueltig` (kein voller Commit-Hash), `buendel_fehlt` (keine reguläre Datei, auch kein Symlink),
    `produkt_unbekannt`, `buendel_ungueltig` (`git bundle verify` scheitert, etwa weil die Basis im Produkt fehlt), `buendel_kopf_abweichend` (kein Ref des
    Bündels trägt `kopf`), `buendel_schon_uebernommen`, `git_fehler`. Nur das Dateiprotokoll (`integration.NUR_DATEI`), ohne Hooks, ohne FETCH_HEAD."""
    architekt = bool(kern.architekt_auftrag())
    if architekt:  # sonst gälte der Weg des Architekten in `mensch_pruefen` für Gruender
        import backlog  # spät, wie `vollmacht`
        import vollmacht
        if vollmacht.auftrag() is None or not backlog.schalter_an(backlog.BUENDEL_ARCHITEKT_SCHALTER):
            raise kern.Verweigert("nur_gruender_terminal", handlung="buendel.uebernehmen", ersatz=handlung_weg.ERSATZ)
        handlung_weg.architektenweg_pruefen("buendel.uebernehmen")
    akteur = kern.mensch_pruefen(mensch)
    if not kopf or not zustimmung.SHA.fullmatch(kopf):
        raise kern.Verweigert("buendel_kopf_ungueltig", ersatz="Der volle Commit-Hash des Kopfes, den das Bündel tragen soll")
    pfad = Path(datei) if datei and not datei.startswith("-") else None
    if pfad is None or pfad.is_symlink() or not pfad.is_file():
        raise kern.Verweigert("buendel_fehlt", ersatz="Pfad einer regulären Bundle-Datei, kein Symlink")
    produkt = produkt or zustimmung.ORG_PRODUKT
    if architekt and produkt != zustimmung.ORG_PRODUKT:
        raise kern.Verweigert("buendel_nur_organisation", ersatz=handlung_weg.ERSATZ)
    repo = kern.home() / "produkte" / produkt
    if not prueflauf.NAME.fullmatch(produkt) or not (repo / ".git").is_dir():
        raise kern.Verweigert("produkt_unbekannt", produkt=produkt)
    if (repo / ".git" / "objects" / "info" / "alternates").exists():
        raise kern.Verweigert("git_fehler", schritt="alternates")
    pfad = pfad.resolve()
    pruefen = integration._git(repo, *integration.NUR_DATEI, "bundle", "verify", "--", str(pfad), zeit=BUENDEL_FRIST_S)
    if pruefen.returncode != 0:
        raise kern.Verweigert("buendel_ungueltig", ersatz="Das Bündel ist beschädigt, oder seine Basis liegt nicht im Produkt")
    koepfe = integration._git(repo, *integration.NUR_DATEI, "bundle", "list-heads", "--", str(pfad), zeit=BUENDEL_FRIST_S)
    namen = [z.split(maxsplit=1)[1] for z in koepfe.stdout.splitlines() if z.split(maxsplit=1)[:1] == [kopf] and len(z.split(maxsplit=1)) == 2]
    if koepfe.returncode != 0 or not namen:
        raise kern.Verweigert("buendel_kopf_abweichend", ersatz="Kein Ref des Bündels trägt diesen Kopf")
    ziel = BUENDEL_REF + kopf
    if integration._git(repo, "rev-parse", "--verify", "--quiet", ziel).returncode == 0:
        raise kern.Verweigert("buendel_schon_uebernommen", ref=ziel)
    if architekt:
        # S-1745: erst die Objekte ohne Ref ablegen, dann die Abstammung prüfen; so entsteht bei der Weigerung nie ein Ref.
        spitze = integration.hauptzweig_commit(produkt)
        if not spitze or integration._git(repo, *integration.NUR_DATEI, "bundle", "unbundle", "--", str(pfad), zeit=BUENDEL_FRIST_S).returncode != 0:
            raise kern.Verweigert("git_fehler", schritt="hauptzweig")
        if integration._git(repo, "merge-base", "--is-ancestor", spitze, kopf).returncode != 0:
            raise kern.Verweigert("buendel_ohne_hauptzweig", hauptzweig=spitze, ersatz="Das Bündel auf den aktuellen Hauptzweig bringen und neu übergeben")
        vollmacht.zweite_stimme_vorab(kopf)  # S-667: vor der Wirkung, denn der Ref liegt nicht in der Transaktion
        if not backlog.schalter_an(backlog.BUENDEL_ARCHITEKT_SCHALTER):  # S-1746: inzwischen ausgeschaltet, dann entsteht kein Ref
            raise kern.Verweigert("nur_gruender_terminal", handlung="buendel.uebernehmen", ersatz=handlung_weg.ERSATZ)
    zweige = integration._git(repo, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads/").stdout
    if integration._git(repo, *integration.NUR_DATEI, "-c", "core.logAllRefUpdates=false", "fetch", "--quiet", "--no-tags", "--no-write-fetch-head",
                        "--no-recurse-submodules", "--", str(pfad), namen[0], zeit=BUENDEL_FRIST_S).returncode != 0:
        raise kern.Verweigert("git_fehler", schritt="fetch")
    (repo / ".git" / "FETCH_HEAD").unlink(missing_ok=True)
    # Der fetch legt nur die Objekte ab. Den Ref legt allein dieser Aufruf an, und nur, wenn er fehlt; löschen darf er damit nur den eigenen.
    if integration._git(repo, "-c", "core.logAllRefUpdates=false", "update-ref", ziel, kopf, "0" * len(kopf)).returncode != 0:
        if integration._git(repo, "rev-parse", "--verify", "--quiet", ziel).returncode == 0:
            raise kern.Verweigert("buendel_schon_uebernommen", ref=ziel)
        raise kern.Verweigert("git_fehler", schritt="ref")
    if integration._git(repo, "rev-parse", "--verify", "--quiet", ziel).stdout.strip() != kopf \
            or integration._git(repo, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads/").stdout != zweige:
        integration._git(repo, "update-ref", "-d", ziel, kopf)
        raise kern.Verweigert("git_fehler", schritt="pruefen")
    ergebnis = {"produkt": produkt, "ref": ziel, "kopf": kopf, "sha256": _sha256(pfad)}
    try:  # unter Vollmacht entsteht hier die Nachricht an den Gründer; scheitert sie oder der Nachweis, bleibt kein Ref
        kern.nachweis("einspielen.buendel_uebernommen", ergebnis, akteur=akteur)
    except BaseException:
        integration._git(repo, "update-ref", "-d", ziel, kopf)
        raise
    return ergebnis


# --- Vormerken (S-628) ------------------------------------------------------

def pause(sekunden):
    """Naht für Tests."""
    time.sleep(sekunden)


def _vormerkung_datei():
    return kern.laufzeit() / VORMERKUNG


def vormerkung_lesen():
    """Die Vormerkung wie gespeichert; None ohne Datei, {} wenn sie unlesbar ist."""
    datei = _vormerkung_datei()
    if not datei.exists():
        return None
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return daten if isinstance(daten, dict) else {}


def _abgelaufen(vormerkung):
    try:
        return kern.zeit_lesen(vormerkung.get("ablauf")) <= kern.jetzt()
    except (TypeError, AttributeError, kern.Verweigert):
        return True


def _hinfaellig(vormerkung):
    """Warum die Vormerkung nicht mehr gilt, sonst leer. Läuft das Einspielen schon (`laeuft`), läuft sie nicht mehr ab, solange der Prozess lebt."""
    if not vormerkung or not vormerkung.get("kennung"):
        return "unlesbar"
    if not launcher.start_gleich(vormerkung.get("pid"), vormerkung.get("start"), vormerkung.get("start_genau")):
        return "abgelaufen" if _abgelaufen(vormerkung) else "verwaist"
    if not vormerkung.get("laeuft") and _abgelaufen(vormerkung):
        return "abgelaufen"
    return ""


def vormerkung_gueltig():
    """Die geltende Vormerkung, sonst None. Liest nur."""
    vormerkung = vormerkung_lesen()
    return vormerkung if vormerkung is not None and not _hinfaellig(vormerkung) else None


def _vormerkung_fallen(kennung, grund, akteur):
    """Löscht die Vormerkung mit dieser Kennung (None: die unlesbare), mit Nachweis und, bei einem Grund in MELDEN, einer Nachricht an Gruender. Genau einmal,
    auch wenn Takt und Wartender zugleich kommen: Wer sie nicht mehr findet, tut nichts."""
    with kern.transaktion() as db:
        vormerkung = vormerkung_lesen()
        if vormerkung is None or vormerkung.get("kennung") != kennung:
            return False
        daten = {k: vormerkung.get(k) for k in ("ref", "seit", "ablauf", "mensch")} | {"grund": grund}
        if grund in MELDEN:
            folge = ("Der Takt bleibt angehalten, wenn `pruefen` rot war (Antwort des wartenden Befehls)." if grund == "einspielen_gescheitert"
                     else "Nichts ist eingespielt, der Takt läuft weiter.")
            text = (f"Das vorgemerkte Einspielen von {daten['ref']} (vorgemerkt seit {daten['seit']}) ist nicht gelungen ({grund}). Die Vormerkung ist gelöscht. "
                    f"{folge} Neu: ./firma einspielen --ref <ref> --vormerken")
            daten["nachricht"] = bus.systemnachricht(db, "takt", "gruender", "info.system.notice", VORMERKUNG_GRUND, text, decke="ask")
        kern.nachweis("einspielen.vormerkung_gefallen", daten, "DECIDED" if grund == "eingespielt" else "REFUSED", akteur=akteur, db=db)
        _vormerkung_datei().unlink(missing_ok=True)
    return True


def vormerkung_pflegen():
    """Für den Takt, je Durchgang: Löscht eine hinfällige Vormerkung und liefert die geltende, sonst None. Eingespielt wird hier nie."""
    vormerkung = vormerkung_lesen()
    if vormerkung is None:
        return None
    grund = _hinfaellig(vormerkung)
    if not grund:
        return vormerkung
    _vormerkung_fallen(vormerkung.get("kennung"), grund, "takt")
    return vormerkung_gueltig()


def arbeit_beginnen(art, gegenstand):
    """Marke für eine Arbeit, die der Takt jetzt beginnt. None: Ein Einspielen ist vorgemerkt, die Arbeit beginnt nicht. Prüfung und Marke in einer
    Transaktion, wie das Setzen der Vormerkung."""
    start, genau = launcher.startzeit(os.getpid())
    marke = kern.laufzeit() / TAKT_ARBEIT / f"{os.getpid()}-{uuid.uuid4().hex}.json"
    with kern.transaktion():
        if vormerkung_gueltig():
            return None
        kern.json_schreiben(marke, {"art": art, "gegenstand": gegenstand, "pid": os.getpid(), "start": start, "start_genau": genau})
    return marke


def arbeit_beenden(marke):
    marke.unlink(missing_ok=True)


def laufende_arbeit():
    """Gegenstände der Arbeiten des Takts, deren Prozess lebt. Marken toter Prozesse werden gelöscht; eine unlesbare Marke zählt als laufend (fail closed)."""
    ordner = kern.laufzeit() / TAKT_ARBEIT
    laufend = []
    for datei in sorted(ordner.glob("*.json")) if ordner.exists() else []:
        try:
            daten = json.loads(datei.read_text(encoding="utf-8"))
            lebt = launcher.start_gleich(daten["pid"], daten.get("start"), daten.get("start_genau"))
        except FileNotFoundError:
            continue  # eben beendet
        except (OSError, ValueError, KeyError, TypeError):
            laufend.append("unlesbar")
            continue
        if lebt:
            laufend.append(str(daten.get("gegenstand") or daten.get("art") or ""))
        else:
            datei.unlink(missing_ok=True)
    return laufend


def arbeit_lesen():
    """RS-17: [{art, gegenstand}] der Arbeiten des Takts, deren Prozess lebt, in der Reihenfolge der Marken. Liest nur: Anders als `laufende_arbeit` löscht
    es keine Marke eines toten Prozesses (das bleibt dort), und eine unlesbare Marke fehlt, weil sie keinen Gegenstand nennt; fail closed bleibt
    `laufende_arbeit`. Für Is-alive (`is_alive.takt_arbeit`)."""
    ordner = kern.laufzeit() / TAKT_ARBEIT
    laufend = []
    for datei in sorted(ordner.glob("*.json")) if ordner.exists() else []:
        try:
            daten = json.loads(datei.read_text(encoding="utf-8"))
            lebt = launcher.start_gleich(daten["pid"], daten.get("start"), daten.get("start_genau"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # eben beendet oder unlesbar
        if lebt:
            laufend.append({"art": str(daten.get("art") or ""), "gegenstand": str(daten.get("gegenstand") or "")})
    return laufend


def _hindernisse():
    """Was noch läuft, nur die nicht leeren Teile; {} heißt frei."""
    launcher.aufraeumen()
    teile = {"laeufe": [a["run"] for a in launcher.aktive_laeufe()], "takt": laufende_arbeit(),
             "sitzungen": [s["sitzung"] for s in launcher.offene_sitzungen()]}
    return {k: v for k, v in teile.items() if v}


def _vormerkung_setzen(ref, mensch, akteur):
    start, genau = launcher.startzeit(os.getpid())
    m = kern.modell()
    empfaenger = ["stabs-agent", *(t.get("po_agent") for t in m["teams"].values())]
    empfaenger = [a for a in dict.fromkeys(empfaenger) if a in m["agents"] and m["agents"][a].get("status") in launcher.LAUFFAEHIG]
    vorher = vormerkung_lesen()
    if vorher is not None and _hinfaellig(vorher):
        _vormerkung_fallen(vorher.get("kennung"), _hinfaellig(vorher), akteur)
    with kern.transaktion() as db:
        steht = vormerkung_gueltig()
        if steht:
            raise kern.Verweigert(VORMERKUNG_GRUND, ref=steht.get("ref"), seit=steht.get("seit"), ablauf=steht.get("ablauf"),
                                  ersatz="Den wartenden Befehl mit Strg-C beenden, dann neu vormerken")
        eintrag = {"kennung": uuid.uuid4().hex, "ref": ref, "seit": kern.jetzt_iso(), "ablauf": kern.in_minuten(VORMERKUNG_MIN), "mensch": mensch,
                   "pid": os.getpid(), "start": start, "start_genau": genau}
        # Nur Code und Vorgang, kein Text: nichts, was ein Agent als Anweisung lesen könnte. Decke ask weckt niemanden.
        nachrichten = [bus.systemnachricht(db, "takt", an, "info.system.notice", VORMERKUNG_GRUND, decke="ask") for an in empfaenger]
        kern.nachweis("einspielen.vormerken", {k: eintrag[k] for k in ("ref", "seit", "ablauf")} | {"nachrichten": nachrichten}, akteur=akteur, db=db)
        kern.json_schreiben(_vormerkung_datei(), eintrag)
    return eintrag


def _einspielen_beginnt(eintrag):
    """Setzt `laeuft`, nur solange die eigene Vormerkung noch steht und nicht abgelaufen ist, in einer Transaktion: Sonst schriebe der Wartende eine neu,
    die der Takt eben gelöscht hat. Galt sie bis hier, hat seit der Prüfung `_hindernisse` keine Arbeit des Takts begonnen."""
    with kern.transaktion():
        if (vormerkung_lesen() or {}).get("kennung") != eintrag["kennung"] or _abgelaufen(eintrag):
            return False
        kern.json_schreiben(_vormerkung_datei(), {**eintrag, "laeuft": True})
    return True


def _melde_wartend(text):
    print(f"{kern.jetzt_iso()} einspielen vorgemerkt: {text}", file=sys.stderr, flush=True)


@kern.antwortet
def vormerken(ref="", mensch="gruender", notfallpatch=None):
    """Merkt das Einspielen von `ref` vor, wartet, bis nichts mehr läuft, und spielt dann mit `einspielen` ein. Nie als Notfallpatch (S-703)."""
    akteur = kern.mensch_pruefen(mensch)
    import vollmacht  # spät wie in `vollmacht_stand_pruefen`
    if vollmacht.auftrag() is not None:  # S-647: Die Vormerkung meldete eine Entscheidung, bevor etwas eingespielt ist
        raise kern.Verweigert("vollmacht_ohne_vormerken", ersatz="Unter der Vollmacht ohne --vormerken einspielen, sobald nichts mehr läuft")
    if notfallpatch is not None:
        raise kern.Verweigert("notfallpatch_nicht_vormerkbar", ersatz=f"Ohne --vormerken einspielen, mit {NOTFALL_SCHALTER} und allen Angaben")
    _ref_pruefen(ref)
    if dienst_geladen() or merker_steht():
        dienst().konfiguration_pruefen()  # jetzt prüfen, nicht erst nach dem Warten
    else:
        von_hand = prozesse()
        if von_hand:
            raise kern.Verweigert("takt_ohne_dienst", prozesse=len(von_hand), ersatz="Der Takt läuft von Hand: dort mit Strg-C beenden, dann vormerken")
    eintrag = _vormerkung_setzen(ref, mensch, akteur)
    angaben = {k: eintrag[k] for k in ("ref", "seit", "ablauf")}
    grund, gezeigt = "abbruch", None
    try:
        _melde_wartend(f"{ref} bis {eintrag['ablauf']}. Der Takt startet nichts Neues, Strg-C löscht die Vormerkung.")
        while True:
            aktuell = vormerkung_lesen()
            if _abgelaufen(eintrag):
                grund = "abgelaufen"
                raise kern.Verweigert("vormerkung_abgelaufen", vormerkung=angaben, ersatz="Neu vormerken, wenn die Läufe enden (./firma status)")
            if not aktuell or aktuell.get("kennung") != eintrag["kennung"]:
                raise kern.Verweigert("vormerkung_entfallen", vormerkung=angaben, ersatz="Neu vormerken")
            hindernis = _hindernisse()
            if not hindernis:
                if not _einspielen_beginnt(eintrag):
                    continue  # inzwischen abgelaufen oder gelöscht: Die nächste Runde verweigert
                antwort = einspielen(ref, mensch)
                if antwort["status"] == "DECIDED":
                    grund = "eingespielt"
                    return {**antwort["daten"], "vormerkung": angaben}
                if antwort["grund"] not in NOCH_NICHT_FREI:
                    grund = "einspielen_gescheitert"
                    raise kern.Verweigert(antwort["grund"], **{**antwort["daten"], "vormerkung": angaben})
                kern.json_schreiben(_vormerkung_datei(), eintrag)
                hindernis = {"einspielen": antwort["grund"]}
            if hindernis != gezeigt:
                gezeigt = hindernis
                _melde_wartend(f"wartet auf {json.dumps(hindernis, ensure_ascii=False)}")
            pause(VORMERKUNG_PAUSE_S)
    finally:
        try:
            _vormerkung_fallen(eintrag["kennung"], grund, akteur)
        except Exception:  # noqa: BLE001 – nach dem Update schreibt hier noch der alte Code; die Vormerkung darf trotzdem nicht stehen bleiben
            if (vormerkung_lesen() or {}).get("kennung") == eintrag["kennung"]:
                _vormerkung_datei().unlink(missing_ok=True)
            _melde_wartend("Vormerkung gelöscht, aber ohne Nachweis")


@contextlib.contextmanager
def abbruch_signale(handler):
    """SIGTERM und SIGHUP (Terminal geschlossen) brechen den wartenden Befehl wie Strg-C ab, damit die Vormerkung fällt."""
    vorher = {}
    try:
        for name in ("SIGTERM", "SIGHUP"):
            nummer = getattr(signal, name, None)
            if nummer is not None:
                try:
                    vorher[nummer] = signal.signal(nummer, handler)
                except ValueError:  # nicht im Hauptthread
                    pass
        yield
    finally:
        for nummer, alt in vorher.items():
            signal.signal(nummer, alt if alt is not None else signal.SIG_DFL)
