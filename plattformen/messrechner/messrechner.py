#!/usr/bin/env python3
"""Festes Skript des entfernten Messrechners (S-745, S-754, F-215): `messen`, `einrichtung_pruefen` und `rueckbau`. Läuft in der WSL2-Distribution unter Windows 11.

S-754: `messen` liest von der Standardeingabe eine Kopfzeile (KOPF_FELDER), dann das Image (`docker save`) und das Archiv des Commits (`git archive`).
U18: Steht im Kopf `image_vorhanden` true (dann `image_bytes` 0), folgt kein Image; das Skript prüft selbst, dass das lokale Image genau das Digest des Kopfs
hat (`docker image inspect` Id), sonst `image_nicht_bereit`. Welche Images da sind, erfährt Main vorher aus `einrichtung_pruefen` (`reste.images`).

Nur Standardbibliothek und kein Import aus der Plattform: Auf den Rechner geht allein diese Datei. Sie nimmt keine Pfade und keine Schalter an; Arbeitsordner,
Marke des Schlüssels und Name des Images stehen fest, damit der Rückbau nie etwas anderes löscht.

S-744: Hinter `command=` läuft `messrechner.py ssh`. Der gewünschte Befehl steht dann nur in SSH_ORIGINAL_COMMAND und zählt allein, wenn er wörtlich ein Unterbefehl
ist; keine Shell liest ihn. Ein Lauf läuft in `lauf_mit_aufraeumen`: Der Rahmen merkt sich vorher den Bestand und entfernt danach alles, was neu ist (Container,
Volumes, Git-Objekte, Einträge im Home und unter TEMP); im Arbeitsordner bleibt nur dieses Skript. S-797: Bis zu PLAETZE Läufe gleichzeitig, jeder auf
seinem Platz (lauf-<n>, eigenes flock) mit eigenem Container; jeder räumt nur diese auf, das Aufräumen über den Bestand macht nur ein Lauf ohne andere.

`einrichtung_pruefen` ändert nichts und meldet je Prüfung ok und Befund, dazu die Reste (Schlüssel, Container, Image, Ordner), getrennt davon die Beschränkung der
Schlüsselzeile (`ssh`), was ein Lauf zurückgelassen hat (`laufreste`) und die feste Prüfliste der Zugangsdaten und der Daten aus laufzeit/ (`zugangsdaten`, S-754;
was ohne root nicht lesbar ist, steht in `nicht_geprueft`). S-1770: dazu `pruefliste` (Zeilen 1 bis 7 der Prüfliste Messrechner), `nicht_erlaubt`, `main`
(erreicht der Rechner Main von sich aus) und `schluessel_fingerprint`. S-800: Was einem laufenden Lauf gehört (Platz mit flock bei gültigem bestand.json, darin Quellstand
und Git-Objekte, dazu der Bestand und der im Platz vermerkte Container), zählt dort nicht als Laufrest (`aktive_laeufe`); alles andere wie ohne Lauf. `rueckbau` widerruft zuerst den
Schlüssel in einem Schritt, entfernt dann Container, Image und Arbeitsordner und meldet, was übrig ist. Die Ausgabe ist ein JSON-Objekt mit der Kennung des
Rechners und der Prüfsumme des Skripts. Rückgabewert 0 grün, 1 rot, 2 abgewiesen. Was sich nicht feststellen lässt, ist rot.
Checked by: plattformen/tests/test_messrechner.py."""
import base64
import concurrent.futures
import datetime
import errno
import fcntl
import hashlib
import ipaddress
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zlib
from pathlib import Path

ORDNER = "coase-messrechner"  # Arbeitsordner, fest unter dem Home des Messkontos
MARKE = "coase-messrechner"  # Kommentar der Zeile in authorized_keys, die den Schlüssel von Main trägt
IMAGE = "coase-messimage"  # `messimage.name` im Modell
CONTAINER = re.compile(r"coase-mess-[0-9a-f]{16}")  # wie container_lauf.NAME
UNTERBEFEHLE = ("messen", "einrichtung_pruefen", "rueckbau")
# S-754: die erste Zeile der Sendung von `messen`; U18: `image_vorhanden` true heißt, es folgt kein Image (`image_bytes` 0), der Rechner nimmt sein eigenes
KOPF_FELDER = ("befehl", "zeitlimit_s", "image_digest", "image_bytes", "image_vorhanden", "archiv_bytes")
KOPF_MAX = 1 << 16
IMAGE_MAX = 4 << 30
ARCHIV_MAX = 1 << 29
MELDUNG_MAX = 1 << 20
JUNIT_DATEI, JUNIT_MAX = "junit.xml", 20_000_000  # S-888: die JUnit-XML des Laufs im Ergebnisordner, wie `prueflauf.JUNIT_MAX`
ZEITLIMIT_MAX_S = 3600  # Obergrenze nach LR22
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
SCHLUESSELDATEIEN = ("authorized_keys", "authorized_keys2")
SYNCHRONISIERT = re.compile(r"onedrive|google ?drive|^my drive$|^meine ablage$|icloud ?drive|^mobile documents$|^cloudstorage$|dropbox", re.IGNORECASE)
POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
PROBEN_NIE = "2"  # Get-MpPreference SubmitSamplesConsent: 2 = nie senden
BEFEHL_ZEITLIMIT_S = 120
HERZSCHLAG = "coase-herzschlag"  # S-743: die Zeile eines Lebenszeichens auf der Fehlerausgabe
HERZSCHLAG_TAKT_S = 15  # S-743: so oft; das Intervall im Modell (`messpacht.herzschlag_s`) ist mindestens dreimal so lang
SKRIPT = "messrechner.py"  # liegt im Arbeitsordner und ist dort das Einzige, was zwischen zwei Läufen bleibt
BEFEHL = f"python3 -I {ORDNER}/{SKRIPT} ssh"  # relativ zum Home, dort startet sshd den erzwungenen Befehl
OPTIONEN = f'command="{BEFEHL}",no-pty,no-agent-forwarding,no-port-forwarding,no-X11-forwarding,no-user-rc'
OEFFENTLICH = r"ssh-ed25519 [A-Za-z0-9+/]+={0,2}"
BESCHRAENKT = re.compile(re.escape(OPTIONEN) + " " + OEFFENTLICH + " " + re.escape(MARKE))  # die einzige zulässige Form der Zeile
ZEITPUNKT_SIGNALE = (signal.SIGTERM, signal.SIGHUP, signal.SIGPIPE)
BESTAND = "bestand.json"  # im Arbeitsordner, solange ein Lauf nicht aufgeräumt ist: was vor ihm da war; alles Neue gehört dem Lauf
# S-797: feste Plätze im Arbeitsordner, je gleichzeitigem Lauf einer (lauf-1 bis lauf-PLAETZE), jeder mit eigenem flock. `laeufe` im Modell ist nie größer (Test).
PLAETZE = 2
# S-798: Auf die Koordinationssperre wartet ein Lauf höchstens so lange, dann ist er abgewiesen (koordination_zeitgrenze), statt unbegrenzt zu warten.
KOORDINATION_ZEITGRENZE_S = 60
KOORDINATION_TAKT_S = 0.1
PLATZ = re.compile(r"lauf-[1-9][0-9]?")
CONTAINER_DATEI = "container"  # S-800: im Platz eines Laufs der Name seines Containers, sobald er feststeht
ARTEN = ("container", "volumes", "git_objekte", "eintraege")
ALLE_CONTAINER = ["docker", "ps", "-a", "--format", "{{.Names}}"]
ALLE_VOLUMES = ["docker", "volume", "ls", "-q"]
# Windows-Seite: Die Plattform schreibt dort nichts. Geprüft werden nur Einträge mit ihrem Namen in Profil und TEMP (nicht rekursiv) und eine docker-CLI.
HOST_ABFRAGE = ("$f = @(Get-ChildItem -Path $env:USERPROFILE,$env:TEMP -Filter 'coase-mess*' -Force -ErrorAction Stop).Count; "
                "$d = [int][bool](Get-Command docker -ErrorAction SilentlyContinue); \"funde=$f docker=$d\"")
HOST_FREI = "funde=0 docker=0"
# S-754: die feste Prüfliste. Zugangsdaten und Daten aus laufzeit/ im Messkonto, dazu in den anderen Konten der Distribution, soweit ohne root lesbar.
ZUGANGSDATEIEN = (".git-credentials", ".config/git/credentials", ".config/gh/hosts.yml", ".netrc", ".aws/credentials")  # paket-wirkwert: Prüfliste, Orte im Messkonto
GITKONFIGURATIONEN = (".gitconfig", ".config/git/config")
CREDENTIAL_ABSCHNITT = re.compile(r"(?im)^\s*\[credential[\s\]\"]")
PRIVATER_SCHLUESSEL = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
GEHEIME_VARIABLE = re.compile(r"TOKEN|SECRET|PASSWORD|API_?KEY", re.IGNORECASE)
LAUFZEIT_DATEI = re.compile(r".+\.(db|sqlite3?)(-wal|-shm|-journal)?", re.IGNORECASE)
# S-1770 (F-359): die Prüfliste Messrechner, Zeilen 1 bis 7. Gemeldet werden je Fund nur Art und Fundstelle, nie der Inhalt. Erlaubt sind der Quellstand, die
# Testumgebung und der Auftrag eines laufenden Laufs, der eigene Schlüssel mit festem Befehl und das Ergebnis bis zur Abholung; alles andere ist `nicht_erlaubt`.
PRUEFLISTE = ((1, "zugangsdaten"), (2, "zugangskonfiguration"), (3, "werte_in_umgebung_und_dateien"), (4, "zugang_zu_main"),
              (5, "datenbank_nachweise_sicherung_laufdateien"), (6, "postfach_nachrichten_tickets_berichte"), (7, "konfiguration_und_kontaktdaten"))
ERLAUBT_HOME_DATEIEN = (".bashrc", ".profile", ".bash_logout", ".bash_profile", ".bash_history", ".hushlogin", ".motd_shown",
                        ".sudo_as_admin_successful")  # Grundausstattung eines Kontos, nur als eigene Datei; ihr Inhalt wird geprüft
ERLAUBT_HOME_ORDNER = {".cache": ("motd.legal-displayed",), ".landscape": ("sysinfo.log",), ".docker": ("config.json",)}  # darin nur diese Dateien
ZUGANGSPFADE = (".config/git/credentials", ".config/gh/hosts.yml", ".aws/credentials")  # paket-wirkwert: Prüfliste, Zeile 1
KONFIGURATIONSPFADE = (  # Prüfliste, Zeile 2: GitHub, Cloud, Mail, KI-Dienste, Messenger
    ".config/gh", ".config/hub", ".aws", ".azure", ".config/gcloud", ".kube", ".oci", ".terraform.d", ".msmtprc", ".mutt", ".muttrc", ".mailrc",
    ".fetchmailrc", ".config/msmtp", ".thunderbird", ".claude", ".claude.json", ".config/claude", ".anthropic", ".codex", ".openai", ".config/openai",
    ".gemini", ".config/Signal", ".config/Slack", ".config/discord", ".config/telegram", ".local/share/TelegramDesktop")
NAMENSREGELN = tuple((zeile, art, re.compile(muster, re.IGNORECASE)) for zeile, art, muster in (
    (1, "anmeldedatei", r"\.netrc|\.git-credentials|\.pgpass|\.my\.cnf|\.npmrc|\.pypirc|.*\.(pem|key|p12|pfx|kdbx)|cookies?(\..*)?|.*\.cookies?"),
    (3, "umgebungsdatei", r"\.env(\..*)?|.*\.env"),
    (5, "datenbank", LAUFZEIT_DATEI.pattern),
    (5, "nachweis_sicherung_oder_laufdatei", r"nachweis.*|kette.*\.jsonl|.*\.(bak|dump|sql)|L-\d+.*"),
    (6, "nachricht_ticket_oder_bericht", r".*\.(eml|mbox|msg)|(nachricht|ticket|bericht).*"),
    (7, "konfiguration", r"konfiguration\.json|rahmen.*\.ya?ml"),
    (7, "kontaktdatei", r"(kontakte|contacts).*|.*\.vcf")))
ORDNERREGELN = ((1, "schluesselbund", (".gnupg",)),
                (5, "laufzeit_sicherung_oder_nachweise", ("laufzeit", "sicherung", "sicherungen", "backup", "backups", "nachweis", "nachweise", "laeufe")),
                (6, "postfach_nachrichten_tickets_berichte", ("postfach", "nachrichten", "tickets", "berichte", "maildir", "mail")))
TOKEN = (r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{10,}"
         r"|AIza[0-9A-Za-z_-]{30,}|eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}|[0-9]{8,10}:[A-Za-z0-9_-]{35}")
GEHEIMER_WERT = re.compile((TOKEN + r"|(?i:password|passwd|passwort|api_?key|token|secret)[\"']?[ \t]*[=:][ \t]*[\"']?[^\s\"'$<{()]{6,}").encode())
INHALTSREGELN = (  # (Zeile, Art, Muster über den Inhalt)
    (1, "privater_schluessel", PRIVATER_SCHLUESSEL),
    (1, "cookie", re.compile(rb"(?m)^(# Netscape HTTP Cookie File|(Set-)?Cookie: \S)")),
    (3, "geheimer_wert", GEHEIMER_WERT),
    (7, "kontaktadresse", re.compile(rb"[A-Za-z0-9._%+-]{1,64}@(?:[A-Za-z0-9-]{1,63}\.){1,8}[A-Za-z]{2,24}")))
INHALT_MAX = 1 << 20  # so viel wird je Datei gelesen; eine größere Datei ist nicht ganz geprüft, also nicht_feststellbar (rot)
# S-1770: Ports, an denen der Messrechner Main versucht. Antwortet Main (auch mit Ablehnung) oder ist der Versuch unklar, ist die Prüfung rot.
MAIN_PORTS = (22, 80, 443, 445, 2201, 3389, 5985)
MAIN_FRIST_S = 3


def ausfuehren(argv):
    """(Rückgabewert, Standardausgabe). Fehlt das Programm oder hängt es, ist der Wert nicht 0."""
    try:
        lauf = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=BEFEHL_ZEITLIMIT_S, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""
    return lauf.returncode, lauf.stdout


def lang_ausfuehren(argv, zeitlimit_s):
    """Für `docker load` und den Messlauf: Rückgabewert ohne Ausgabe, None beim Überschreiten des Zeitlimits."""
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=zeitlimit_s).returncode
    except subprocess.TimeoutExpired:
        return None
    except OSError:
        return 127


def verbinden(adresse, port):
    """S-1770: ein TCP-Versuch vom Messrechner aus, ohne etwas zu senden. `erreicht`: verbunden oder abgelehnt, das Paket kam also bei Main an.
    `nicht_erreicht`: Zeitüberschreitung oder kein Weg. `unklar`: jeder andere Fehler, damit ist nichts festgestellt."""
    try:
        socket.create_connection((adresse, port), timeout=MAIN_FRIST_S).close()
    except (ConnectionRefusedError, ConnectionResetError):
        return "erreicht"
    except socket.timeout:
        return "nicht_erreicht"
    except OSError as e:
        return "nicht_erreicht" if e.errno in (errno.ETIMEDOUT, errno.EHOSTUNREACH, errno.ENETUNREACH) else "unklar"
    return "erreicht"


class Rechner:
    """Alles, was das Skript vom Rechner liest. Die Tests ersetzen die Werte."""

    def __init__(self, home=None, lauf=ausfuehren, umgebung=None, osrelease="/proc/sys/kernel/osrelease", mountinfo="/proc/self/mountinfo", kennung=None,
                 temp=("/tmp", "/var/tmp"), langlauf=lang_ausfuehren, konten=("/root", "/home"), system_gitconfig="/etc/gitconfig",
                 verbinden=verbinden, routen="/proc/net/route"):
        self.verbinden = verbinden
        self.routen = Path(routen)
        self.langlauf = langlauf
        self.konten = [Path(p) for p in konten]
        self.system_gitconfig = Path(system_gitconfig)
        self.temp = [Path(p) for p in temp]
        self.home = Path(home) if home else Path.home()
        self.lauf = lauf
        self.umgebung = os.environ if umgebung is None else umgebung
        self.osrelease = Path(osrelease)
        self.mountinfo = Path(mountinfo)
        self.kennung = kennung or socket.gethostname()

    @property
    def ordner(self):
        return self.home / ORDNER


def _lesen(pfad):
    try:
        return pfad.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def dateisystem(pfad, mountinfo):
    """Typ des Dateisystems, in dem `pfad` liegt, nach /proc/self/mountinfo (der längste Einhängepunkt gewinnt, bei Gleichstand der spätere); leer: unbekannt."""
    bester, typ = -1, ""
    for zeile in mountinfo.splitlines():
        vorne, trenner, hinten = zeile.partition(" - ")
        felder, rest = vorne.split(), hinten.split()
        if not trenner or len(felder) < 5 or not rest:
            continue
        punkt = felder[4].replace("\\040", " ")
        if (pfad == punkt or pfad.startswith(punkt.rstrip("/") + "/")) and len(punkt) >= bester:
            bester, typ = len(punkt), rest[0]
    return typ


def _ordner_pruefungen(r):
    ordner = r.ordner
    da = ordner.is_dir() and not ordner.is_symlink()
    echt = os.path.realpath(ordner)
    typ = dateisystem(echt, _lesen(r.mountinfo))
    synchron = [teil for teil in Path(echt).parts if SYNCHRONISIERT.search(teil)]
    return [("arbeitsordner", da, str(ordner) if da else f"{ordner} fehlt oder ist kein eigener Ordner"),
            ("wsl_dateisystem", typ == "ext4" and not echt.startswith("/mnt/"), f"{echt} auf {typ or 'unbekannt'}"),
            ("nicht_synchronisiert", not synchron, "synchronisiert: " + ", ".join(synchron) if synchron else echt)]


def _proben_pruefung(r):
    """Die Einstellung gilt für den ganzen Windows-Rechner und damit auch für den Arbeitsordner; Ausschlüsse je Ordner liest ohne Administrator niemand."""
    wert, ausgabe = r.lauf([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", "(Get-MpPreference).SubmitSamplesConsent"])
    stand = ausgabe.strip() if wert == 0 else ""
    return ("probenuebermittlung_aus", stand == PROBEN_NIE, f"SubmitSamplesConsent={stand or 'nicht lesbar'}")


def _konto(r):
    """Leer, wenn die docker-CLI kein Konto trägt; sonst der Befund."""
    datei = Path(r.umgebung.get("DOCKER_CONFIG") or r.home / ".docker") / "config.json"
    if not os.path.lexists(datei):
        return ""
    try:
        inhalt = json.loads(datei.read_text(encoding="utf-8"))
        funde = [feld for feld in ("auths", "credsStore", "credHelpers") if inhalt.get(feld)]
    except (OSError, ValueError, AttributeError):
        return "config.json nicht lesbar"
    return "config.json trägt " + ", ".join(funde) if funde else ""


def _laufzeit_pruefungen(r):
    """Docker Engine in der Distribution. Docker Desktop zählt nicht (Konto und Telemetrie), ein entfernter Daemon auch nicht."""
    wert, system = r.lauf(["docker", "info", "--format", "{{.OperatingSystem}}"])
    system = system.strip() if wert == 0 else ""
    wert, ziel = r.lauf(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"])
    ziel = r.umgebung.get("DOCKER_HOST") or (ziel.strip() if wert == 0 else "")
    konto = _konto(r)
    return [("container_laufzeit", bool(system) and "docker desktop" not in system.lower(), system or "docker nicht erreichbar"),
            ("laufzeit_lokal", ziel.startswith("unix://"), ziel or "Ziel nicht lesbar"),
            ("laufzeit_ohne_konto", not konto, konto or "kein Konto eingetragen")]


def _traegt_schluessel(zeile):
    text = zeile.strip()
    if not text or text.startswith("#"):
        return False
    return text.split()[-1] == MARKE or re.search(r'command="(?:\\.|[^"\\])*messrechner\.py', text) is not None


def schluesselzeilen(r):
    """Zahl der Zeilen mit dem Schlüssel von Main; None, wenn eine vorhandene Datei nicht lesbar ist."""
    zahl = 0
    for name in SCHLUESSELDATEIEN:
        datei = r.home / ".ssh" / name
        if not os.path.lexists(datei):
            continue
        try:
            zahl += sum(map(_traegt_schluessel, datei.read_bytes().decode("utf-8", "surrogateescape").split("\n")))
        except OSError:
            return None
    return zahl


def _container(r):
    wert, ausgabe = r.lauf(["docker", "ps", "-a", "--format", "{{.Names}}"])
    return [n for n in ausgabe.split() if CONTAINER.fullmatch(n)] if wert == 0 else None


def _images(r):
    wert, ausgabe = r.lauf(["docker", "images", "--no-trunc", "--format", "{{.ID}}", IMAGE])
    return sorted(set(ausgabe.split())) if wert == 0 else None


def reste(r):
    """Was vom Messrechner noch da ist; None heißt: nicht feststellbar."""
    return {"schluessel": schluesselzeilen(r), "container": _container(r), "images": _images(r), "ordner": os.path.lexists(r.ordner)}


def keine_reste(stand):
    return stand == {"schluessel": 0, "container": [], "images": [], "ordner": False}


def schluesselzeile(oeffentlich):
    """Die Zeile für authorized_keys zum öffentlichen Schlüssel von Main; sein Kommentar fällt weg."""
    teile = oeffentlich.strip().split()
    kern = " ".join(teile[:2])
    if "\n" in oeffentlich.strip() or not re.fullmatch(OEFFENTLICH, kern):
        raise ValueError("kein öffentlicher ed25519-Schlüssel")
    return f"{OPTIONEN} {kern} {MARKE}"


def ssh_pruefungen(r):
    """Genau eine Zeile trägt den Schlüssel (Widerruf in einem Schritt), sie hat die feste Form, und derselbe Schlüssel steht in keiner zweiten Zeile."""
    zeilen = []
    for name in SCHLUESSELDATEIEN:
        datei = r.home / ".ssh" / name
        if not os.path.lexists(datei):
            continue
        try:
            zeilen += [z.strip() for z in datei.read_bytes().decode("utf-8", "surrogateescape").split("\n") if z.strip() and not z.strip().startswith("#")]
        except OSError:
            return [("schluesselzeile_lesbar", False, f"{name} nicht lesbar")]
    eigene = [z for z in zeilen if _traegt_schluessel(z)]
    fest = len(eigene) == 1 and BESCHRAENKT.fullmatch(eigene[0]) is not None
    kern = eigene[0].split()[-2] if fest else None
    doppelt = sum(kern in z.split() for z in zeilen) if fest else 0
    return [("eine_schluesselzeile", len(eigene) == 1, f"{len(eigene)} Zeilen mit dem Schlüssel von Main"),
            ("schluessel_beschraenkt", fest, "feste Form" if fest else "Zeile weicht von der festen Form ab"),
            ("schluessel_nur_einmal", doppelt == 1, f"{doppelt} Zeilen mit diesem Schlüssel")]


def _quellstand(r):
    """Alles im Arbeitsordner außer dem Skript selbst."""
    try:
        if not os.path.lexists(r.ordner):
            return []
        if r.ordner.is_symlink() or not r.ordner.is_dir():
            return [str(r.ordner)]
        return sorted(str(p) for p in r.ordner.iterdir() if not (p.name == SKRIPT and p.is_file() and not p.is_symlink()))
    except OSError:
        return None


def _temp_eintraege(r):
    return [p for t in r.temp if t.is_dir() for p in t.iterdir() if p.lstat().st_uid == os.getuid()]


def _git_funde(r, auslassen=()):
    """Repos, Pakete und Bundles im Home des Messkontos und in dessen eigenen Einträgen unter TEMP; None, wenn ein Ordner nicht lesbar ist.
    S-800: `auslassen` sind die Plätze aktiver Läufe; in sie steigt die Suche nicht ab."""
    def abbrechen(fehler):
        raise fehler

    auslassen = {str(p) for p in auslassen}
    funde = []
    try:
        for wurzel in [r.home] + _temp_eintraege(r):
            if wurzel.is_file() and wurzel.suffix in (".pack", ".bundle"):
                funde.append(str(wurzel))
            if wurzel.is_symlink() or not wurzel.is_dir():
                continue
            for ordner, unter, dateien in os.walk(wurzel, onerror=abbrechen):
                unter[:] = [u for u in unter if os.path.join(ordner, u) not in auslassen]
                if ".git" in unter or ".git" in dateien:
                    funde.append(os.path.join(ordner, ".git"))
                    unter[:] = [u for u in unter if u != ".git"]
                if "objects" in unter and "HEAD" in dateien:  # nacktes Repo
                    funde.append(ordner)
                    unter[:] = []
                funde += [os.path.join(ordner, d) for d in dateien if d.endswith((".pack", ".bundle"))]
    except OSError:
        return None
    return sorted(funde)


def _eintraege(r):
    """Einträge oberster Ebene im Home (ohne Arbeitsordner und .ssh) und die eigenen unter TEMP; None, wenn nicht lesbar."""
    try:
        return sorted(map(str, [p for p in r.home.iterdir() if p.name not in (ORDNER, ".ssh")] + _temp_eintraege(r)))
    except OSError:
        return None


def _alle(r, argv):
    wert, ausgabe = r.lauf(argv)
    return ausgabe.split() if wert == 0 else None


def laufreste(r, aktive=None):
    """Was ein Lauf zurückgelassen hat, in der Distribution und auf der Windows-Seite. Jeder Container und jedes Volume zählt, auch ein fremdes; None heißt: nicht feststellbar.
    S-800: `aktive` ({Platz: Container oder None}, aus `aktive_laeufe`) nimmt aus, was einem laufenden Lauf gehört: seinen Platz samt Inhalt (Quellstand und
    Git-Objekte darin), bei einem aktiven Lauf den gemerkten Bestand und genau den Container, den der Platz vermerkt. Alles andere zählt wie ohne aktive Läufe."""
    aktive = aktive or {}
    plaetze = [str(r.ordner / name) for name in aktive]
    eigene_container = {c for c in aktive.values() if c}
    wert, host = r.lauf([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", HOST_ABFRAGE])
    git = _git_funde(r, plaetze)
    quellstand = _quellstand(r)
    if quellstand is not None and aktive:
        quellstand = [p for p in quellstand if p not in plaetze and p != str(r.ordner / BESTAND)]
    container = _alle(r, ALLE_CONTAINER)
    if container is not None:
        container = [n for n in container if n not in eigene_container]
    return {"quellstand": quellstand, "git_objekte": None if git is None else git[:20], "container": container,
            "volumes": _alle(r, ALLE_VOLUMES), "windows_host": host.strip() if wert == 0 else None}


def ohne_laufreste(stand):
    return stand == {"quellstand": [], "git_objekte": [], "container": [], "volumes": [], "windows_host": HOST_FREI}


def _bestand(r):
    """Was ein Lauf neu anlegen kann; je Art None, wenn nicht feststellbar."""
    return {"container": _alle(r, ALLE_CONTAINER), "volumes": _alle(r, ALLE_VOLUMES), "git_objekte": _git_funde(r), "eintraege": _eintraege(r)}


def _bestand_merken(r):
    """Vor der Arbeit. Ein liegengebliebener Bestand gilt weiter, sonst zählten die alten Reste als vorher da. Ohne Bestand kein Lauf."""
    datei = r.ordner / BESTAND
    if r.ordner.is_symlink() or not r.ordner.is_dir():
        raise RuntimeError("arbeitsordner_fehlt")
    if os.path.lexists(datei):
        return
    stand = _bestand(r)
    if None in stand.values():
        raise RuntimeError("bestand_nicht_feststellbar")
    neu = r.ordner / (BESTAND + ".neu")
    neu.write_text(json.dumps(stand), encoding="utf-8")
    os.replace(neu, datei)


def _entfernen(pfad):
    if pfad.is_dir() and not pfad.is_symlink():
        shutil.rmtree(pfad)
    else:
        pfad.unlink()  # ein Verweis wird gelöst, sein Ziel bleibt


def _neues(r, fehler):
    """Was seit dem gemerkten Bestand dazugekommen ist, je Art; ohne gemerkten Bestand nichts."""
    nichts = {art: [] for art in ARTEN}
    datei = r.ordner / BESTAND
    if r.ordner.is_symlink() or not os.path.lexists(datei):
        return nichts
    try:
        gemerkt = json.loads(datei.read_text(encoding="utf-8"))
        vorher = {art: set(gemerkt[art]) for art in ARTEN}
    except (OSError, ValueError, KeyError, TypeError):
        fehler.append("bestand: nicht lesbar")
        return nichts
    jetzt = _bestand(r)
    fehler += [f"bestand: {art} nicht feststellbar" for art in ARTEN if jetzt[art] is None]
    return {art: [x for x in jetzt[art] or [] if x not in vorher[art]] for art in ARTEN}


def aufraeumen(r):
    """Nach (und vor) jedem Lauf: die Container der Plattform samt anonymen Volumes, alles im Arbeitsordner außer dem Skript und, solange ein Bestand gemerkt ist,
    jeder seither neue Container, jedes neue Volume, Git-Objekt und jeder neue Eintrag im Home und unter TEMP. Was vorher da war, bleibt und macht rot."""
    fehler = []
    neu = _neues(r, fehler)
    for name in sorted(set(_container(r) or []) | set(neu["container"])):  # Container zuerst, sonst sind ihre Volumes belegt
        if r.lauf(["docker", "rm", "-f", "-v", name])[0] != 0:
            fehler.append(f"container: {name}")
    for name in neu["volumes"]:
        if name in (_alle(r, ALLE_VOLUMES) or []) and r.lauf(["docker", "volume", "rm", "-f", name])[0] != 0:
            fehler.append(f"volume: {name}")
    schluessel = r.home / ".ssh"
    for pfad in map(Path, neu["git_objekte"] + neu["eintraege"]):
        if pfad in (r.home, schluessel, *schluessel.parents, *r.temp):  # ein nacktes Repo direkt im Home löscht nie das Home
            fehler.append(f"geschuetzt: {pfad}")
        elif os.path.lexists(pfad):
            try:
                _entfernen(pfad)
            except OSError as e:
                fehler.append(f"neu: {pfad}: {e.strerror}")
    if r.ordner.is_dir() and not r.ordner.is_symlink():
        for pfad in map(Path, _quellstand(r) or []):
            if pfad.name == BESTAND or _belegt(pfad):  # S-797: den Platz eines laufenden Laufs nie
                continue
            try:
                _entfernen(pfad)
            except OSError as e:
                fehler.append(f"quellstand: {pfad.name}: {e.strerror}")
        if not fehler:  # sonst bleibt der Bestand für den nächsten Versuch
            try:
                (r.ordner / BESTAND).unlink(missing_ok=True)
            except OSError as e:
                fehler.append(f"bestand: {e.strerror}")
    stand = laufreste(r)
    return {"ergebnis": "gruen" if ohne_laufreste(stand) and not fehler else "rot", "fehler": fehler, "laufreste": stand}


class Platz:
    """S-797: der Platz eines Laufs, `lauf-<n>` im Arbeitsordner. Solange `griff` offen ist, hält der Lauf dessen flock; `container` ist der Name seines Containers."""

    def __init__(self, pfad, griff):
        self.pfad, self.griff, self.container = pfad, griff, None


def _ordner_oeffnen(pfad):
    return os.open(pfad, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)


def _belegt(pfad):
    """S-797: True, wenn ein laufender Lauf den Platz `pfad` hält (flock einer anderen Öffnung). Kein Platz oder kein Ordner: False."""
    if not PLATZ.fullmatch(pfad.name):
        return False
    try:
        griff = _ordner_oeffnen(pfad)
    except OSError:
        return False
    try:
        fcntl.flock(griff, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(griff)  # löst auch die eben gesetzte Probe


def _andere_belegt(r, eigener=None):
    """S-797: die Plätze, die ein anderer Lauf hält."""
    try:
        namen = sorted(os.listdir(r.ordner))
    except OSError:
        return []
    return [n for n in namen if (eigener is None or n != eigener.pfad.name) and _belegt(r.ordner / n)]


def _bestand_gueltig(r):
    """S-800: Der gemerkte Bestand ist eine reguläre Datei und trägt je Art eine Liste von Namen."""
    datei = r.ordner / BESTAND
    try:
        if datei.is_symlink() or not datei.is_file():
            return False
        gemerkt = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(gemerkt, dict) and all(isinstance(gemerkt.get(art), list) and all(isinstance(x, str) for x in gemerkt[art]) for art in ARTEN)


def _vermerkter_container(pfad):
    """S-800: der im Platz vermerkte Container; None, wenn keiner oder kein gültiger Name vermerkt ist."""
    datei = pfad / CONTAINER_DATEI
    try:
        if datei.is_symlink() or not datei.is_file() or datei.stat().st_size > 64:
            return None
        name = datei.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return None
    return name if CONTAINER.fullmatch(name) else None


def _container_vermerken(platz, name):
    """S-800: Der Lauf vermerkt seinen Container in seinem Platz, bevor er ihn startet; nur so zählt `einrichtung_pruefen` ihn als Teil des Laufs."""
    platz.container = name
    neu = platz.pfad / (CONTAINER_DATEI + ".neu")
    neu.write_text(name, encoding="utf-8")
    os.replace(neu, platz.pfad / CONTAINER_DATEI)


def aktive_laeufe(r):
    """S-800: die laufenden Läufe, {Platz: vermerkter Container oder None}. Aktiv heißt: Ein Lauf hält den Platz (flock) und der gemerkte Bestand ist gültig;
    ohne gültigen Bestand gibt es keinen aktiven Lauf, nie nach einer bloßen Namensregel."""
    if r.ordner.is_symlink() or not r.ordner.is_dir() or not _bestand_gueltig(r):
        return {}
    return {name: _vermerkter_container(r.ordner / name) for name in _andere_belegt(r)}


class _Koordination:
    """S-797: kurze Sperre über den Arbeitsordner (flock, wartend). Belegen und Freigeben der Plätze und das Aufräumen über den Bestand laufen nur unter ihr.
    S-798: gewartet wird höchstens KOORDINATION_ZEITGRENZE_S (Abfrage ohne Blockieren alle KOORDINATION_TAKT_S), danach RuntimeError koordination_zeitgrenze."""

    def __init__(self, r):
        self.r = r

    def __enter__(self):
        try:
            self.griff = _ordner_oeffnen(self.r.ordner)
        except OSError:
            raise RuntimeError("arbeitsordner_fehlt") from None
        try:
            ende = time.monotonic() + KOORDINATION_ZEITGRENZE_S
            while True:
                try:
                    fcntl.flock(self.griff, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= ende:
                        raise RuntimeError("koordination_zeitgrenze") from None
                    time.sleep(KOORDINATION_TAKT_S)
        except BaseException:
            os.close(self.griff)
            raise
        return self

    def __exit__(self, *_):
        os.close(self.griff)


def _platz_belegen(r):
    """S-797: der erste freie Platz von lauf-1 bis lauf-PLAETZE, mit flock und leer; sind alle belegt, ist der Lauf abgewiesen (lauf_aktiv)."""
    for nummer in range(1, PLAETZE + 1):
        pfad = r.ordner / f"lauf-{nummer}"
        try:
            if os.path.lexists(pfad) and (pfad.is_symlink() or not pfad.is_dir()):
                continue  # kein Ordner: nie benutzt, das Aufräumen ohne andere Läufe entfernt es
            pfad.mkdir(mode=0o755, exist_ok=True)
            griff = _ordner_oeffnen(pfad)
        except OSError:
            continue
        try:
            fcntl.flock(griff, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(griff)
            continue
        try:
            for alt in pfad.iterdir():  # was ein abgebrochener Lauf auf diesem Platz liegen ließ
                _entfernen(alt)
        except BaseException:
            os.close(griff)
            raise
        return Platz(pfad, griff)
    raise RuntimeError("lauf_aktiv")


def _platz_freigeben(r, platz):
    """S-797: Der Lauf entfernt seinen Container und seinen Platz. Läuft kein anderer Lauf mehr, folgt das Aufräumen über den Bestand; sonst bleiben Container,
    Volumes und Einträge der anderen unberührt, und grün heißt: vom eigenen Lauf ist nichts mehr da."""
    try:
        with _Koordination(r):
            fehler = []
            if platz.container and platz.container in (_container(r) or []) and r.lauf(["docker", "rm", "-f", "-v", platz.container])[0] != 0:
                fehler.append(f"container: {platz.container}")
            try:
                if os.path.lexists(platz.pfad):
                    _entfernen(platz.pfad)
            except OSError as e:
                fehler.append(f"platz: {platz.pfad.name}: {e.strerror}")
            andere = _andere_belegt(r, platz)
            if not andere:
                danach = aufraeumen(r)
                fehler += danach["fehler"]
                return {**danach, "ergebnis": "gruen" if danach["ergebnis"] == "gruen" and not fehler else "rot", "fehler": fehler}
            container = _container(r)
            eigene = {"platz": os.path.lexists(platz.pfad), "container": None if container is None else bool(platz.container in container)}
            sauber = eigene == {"platz": False, "container": False} and not fehler
            return {"ergebnis": "gruen" if sauber else "rot", "fehler": fehler, "eigene_reste": eigene, "andere_laeufe": andere}
    finally:
        os.close(platz.griff)


def lauf_mit_aufraeumen(r, arbeit):
    """Der Rahmen jedes Laufs: Platz belegen, aufräumen und Bestand merken (nur ohne andere Läufe), arbeiten (`arbeit(platz)`), Platz freigeben und aufräumen,
    auch bei Ausnahme oder Abbruch durch ein Signal. Rückgabe: (Ergebnis der Arbeit, Aufräumen danach). Gegen Stromausfall und SIGKILL hilft erst das Aufräumen
    vor dem nächsten Lauf ohne andere Läufe; der gemerkte Bestand liegt dafür im Arbeitsordner. S-797: Ein Lauf berührt nie Platz und Container eines anderen,
    und das Aufräumen über den Bestand, das Neues keinem Lauf zuordnen kann, läuft nur, wenn kein anderer Lauf einen Platz hält."""
    def abbrechen(nummer, _rahmen):
        for s in ZEITPUNKT_SIGNALE:
            signal.signal(s, signal.SIG_IGN)  # ein zweites Signal unterbricht das Aufräumen nicht
        raise SystemExit(128 + nummer)

    vorher = {s: signal.signal(s, abbrechen) for s in ZEITPUNKT_SIGNALE}
    try:
        with _Koordination(r):
            if not _andere_belegt(r):
                aufraeumen(r)
                _bestand_merken(r)
            elif not os.path.lexists(r.ordner / BESTAND):
                raise RuntimeError("bestand_fehlt")  # der erste Lauf hat ihn gemerkt; ohne ihn räumte der letzte nicht vollständig auf
            platz = _platz_belegen(r)
        try:
            ergebnis = arbeit(platz)
        finally:
            danach = _platz_freigeben(r, platz)
        return ergebnis, danach
    finally:
        for s, handler in vorher.items():
            signal.signal(s, handler)


def _traegt_privaten_schluessel(pfad):
    if pfad.is_symlink() or not pfad.is_file():
        return False
    with open(pfad, "rb") as datei:
        return PRIVATER_SCHLUESSEL.search(datei.read(4096)) is not None


def _dateifunde(r):
    """(private Schlüssel, Daten aus laufzeit/) im Home des Messkontos und in dessen eigenen Einträgen unter TEMP; None, wenn etwas nicht lesbar ist."""
    def abbrechen(fehler):
        raise fehler

    schluessel, laufzeit = [], []

    def datei(pfad):
        if (pfad.parent == r.home / ".ssh" and pfad.name.startswith("id_") and pfad.suffix != ".pub") or _traegt_privaten_schluessel(pfad):
            schluessel.append(str(pfad))
        if LAUFZEIT_DATEI.fullmatch(pfad.name):
            laufzeit.append(str(pfad))

    try:
        for wurzel in [r.home] + _temp_eintraege(r):
            if wurzel.is_symlink() or not wurzel.is_dir():
                datei(wurzel)
                continue
            if wurzel.name == "laufzeit":
                laufzeit.append(str(wurzel))
            for ordner, unter, dateien in os.walk(wurzel, onerror=abbrechen):
                laufzeit += [os.path.join(ordner, u) for u in unter if u == "laufzeit"]
                for name in dateien:
                    datei(Path(ordner) / name)
    except OSError:
        return None
    return sorted(schluessel), sorted(laufzeit)


def _andere_konten(r):
    """(Funde, nicht lesbare Ordner) in den übrigen Konten der Distribution. Ohne root bleibt ein fremdes Home zu; das wird genannt, nie als geprüft gezählt."""
    funde, zu = [], []
    eigenes = os.path.realpath(r.home)
    for wurzel in r.konten:
        try:
            ordner = [wurzel] if wurzel.name == "root" else sorted(wurzel.iterdir())
        except FileNotFoundError:
            continue
        except OSError:
            zu.append(str(wurzel))
            continue
        for home in ordner:
            if os.path.realpath(home) == eigenes:
                continue
            try:
                namen = os.listdir(home)
                for name in ZUGANGSDATEIEN:
                    try:
                        os.lstat(home / name)
                        funde.append(str(home / name))
                    except (FileNotFoundError, NotADirectoryError):
                        pass
                if ".ssh" in namen:
                    funde += [str(home / ".ssh" / n) for n in sorted(os.listdir(home / ".ssh")) if n.startswith("id_") and not n.endswith(".pub")]
            except FileNotFoundError:
                continue
            except NotADirectoryError:
                continue
            except OSError:
                zu.append(str(home))
    return funde, zu


def zugangsdaten(r):
    """S-754: die feste Prüfliste. Rückgabe: (Prüfungen, nicht geprüfte Ordner). Die Befunde nennen Pfade und Namen von Variablen, nie Inhalte oder Werte."""
    def keine(kennung, funde):
        if funde is None:
            return (kennung, False, "nicht feststellbar")
        return (kennung, not funde, ", ".join(funde[:20]) or "keine")

    dateien = _dateifunde(r)
    helfer = []
    for datei in [r.home / n for n in GITKONFIGURATIONEN] + [r.system_gitconfig]:
        try:
            if CREDENTIAL_ABSCHNITT.search(datei.read_text(encoding="utf-8", errors="replace")):
                helfer.append(str(datei))
        except (FileNotFoundError, NotADirectoryError):
            pass
        except OSError:
            helfer.append(f"{datei} nicht lesbar")
    konto = _konto(r)
    andere, zu = _andere_konten(r)
    return [keine("private_schluessel", None if dateien is None else dateien[0]),
            keine("zugangsdateien", [str(r.home / n) for n in ZUGANGSDATEIEN if os.path.lexists(r.home / n)]),
            keine("credential_helper", helfer),
            keine("docker_konto", [konto] if konto else []),
            keine("ssh_agent", ["SSH_AUTH_SOCK"] if r.umgebung.get("SSH_AUTH_SOCK") else []),
            keine("geheime_variablen", sorted(n for n in r.umgebung if GEHEIME_VARIABLE.search(n))),
            keine("laufzeit_daten", None if dateien is None else dateien[1]),
            keine("andere_konten", andere)], zu


def _schluesselbestand(r):
    """Alle Zeilen mit Inhalt aus den Schlüsseldateien; nicht lesbare Dateien fehlen (das meldet `ssh_pruefungen`)."""
    zeilen = []
    for name in SCHLUESSELDATEIEN:
        for zeile in _lesen(r.home / ".ssh" / name).split("\n"):
            if zeile.strip() and not zeile.strip().startswith("#"):
                zeilen.append(zeile.strip())
    return zeilen


def schluessel_fingerprint(r):
    """S-1770: Fingerprint (wie `ssh-keygen -lf`) des öffentlichen Schlüssels in der einen festen Zeile; None ohne genau eine solche Zeile."""
    eigene = [z for z in _schluesselbestand(r) if _traegt_schluessel(z)]
    if len(eigene) != 1 or not BESCHRAENKT.fullmatch(eigene[0]):
        return None
    try:
        roh = base64.b64decode(eigene[0].split()[-2], validate=True)
    except ValueError:
        return None
    return "SHA256:" + base64.b64encode(hashlib.sha256(roh).digest()).decode().rstrip("=")


def _gateways(routen):
    """Die Standard-Gateways (IPv4) aus /proc/net/route."""
    funde = set()
    for zeile in _lesen(routen).split("\n")[1:]:
        felder = zeile.split()
        if len(felder) > 2 and felder[1] == "00000000" and re.fullmatch(r"[0-9A-Fa-f]{8}", felder[2]):
            funde.add(socket.inet_ntoa(bytes.fromhex(felder[2])[::-1]))
    return funde


def main_zugang(r):
    """S-1770 (Prüfliste Zeile 4): Erreicht der Messrechner Main von sich aus? Die Adresse von Main kommt nur aus der laufenden SSH-Verbindung. Fehlt sie oder
    ist sie die einer Weiterleitung (Schleife, Standard-Gateway), ist nichts festgestellt, also rot. Die Meldung nennt Ports, nie die Adresse."""
    verbindung = r.umgebung.get("SSH_CONNECTION", "").split()
    try:
        adresse = ipaddress.ip_address(verbindung[0].split("%")[0]) if len(verbindung) == 4 else None
    except ValueError:
        adresse = None
    if adresse is None:
        return {"ok": False, "befund": "Adresse von Main fehlt in der SSH-Verbindung", "ports": []}
    adresse = getattr(adresse, "ipv4_mapped", None) or adresse
    if adresse.is_loopback or str(adresse) in _gateways(r.routen):
        return {"ok": False, "befund": "die SSH-Verbindung zeigt eine Weiterleitung, nicht die Adresse von Main", "ports": []}
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(MAIN_PORTS)) as pool:
        versuche = list(zip(MAIN_PORTS, pool.map(lambda p: r.verbinden(verbindung[0], p), MAIN_PORTS)))
    offen = [port for port, stand in versuche if stand == "erreicht"]
    unklar = [port for port, stand in versuche if stand not in ("erreicht", "nicht_erreicht")]
    if offen:
        return {"ok": False, "befund": "Main erreichbar", "ports": offen}
    if unklar:
        return {"ok": False, "befund": "Netzweg zu Main nicht feststellbar, Ports " + ", ".join(map(str, unklar)), "ports": []}
    return {"ok": True, "befund": "Main nicht erreichbar", "ports": []}


def _ohne_token(text):
    """Auch ein Pfad oder Name kann einen Wert tragen; er wird nie mitgemeldet."""
    return re.sub(TOKEN, "***", text)


def pruefliste(r, aktive=None, main=None):
    """S-1770: (Zeilen 1 bis 7 mit Funden aus Art und Fundstelle, nicht erlaubte Fundstellen). `aktive` sind die Plätze laufender Läufe: Quellstand,
    Testumgebung und Auftrag darin sind erlaubt und werden nicht durchsucht. Was nicht lesbar ist, ist rot."""
    funde = {zeile: [] for zeile, _ in PRUEFLISTE}
    nicht_erlaubt = []
    plaetze = {str(r.ordner / name) for name in aktive or {}}

    def fund(zeile, art, stelle):
        eintrag = {"art": art, "fundstelle": _ohne_token(str(stelle))}
        if eintrag not in funde[zeile]:
            funde[zeile].append(eintrag)

    def offen(stelle):
        for zeile in (1, 3, 5, 6, 7):
            fund(zeile, "nicht_feststellbar", stelle)

    def pruefen(pfad):
        for zeile, art, muster in NAMENSREGELN:
            if muster.fullmatch(pfad.name):
                fund(zeile, art, pfad)
        if pfad.parent == r.home / ".ssh":
            if pfad.name.startswith("id_") and pfad.suffix != ".pub":
                fund(1, "privater_schluessel", pfad)
            if pfad.name == "config":
                fund(4, "ssh_konfiguration", pfad)
        if pfad.is_symlink() or not pfad.is_file():
            return
        try:
            with open(pfad, "rb") as datei:
                inhalt = datei.read(INHALT_MAX + 1)
        except OSError:
            offen(pfad)
            return
        if len(inhalt) > INHALT_MAX:
            offen(pfad)
        for zeile, art, muster in INHALTSREGELN:
            if muster.search(inhalt):
                fund(zeile, art, pfad)

    def ordnername(pfad):
        for zeile, art, namen in ORDNERREGELN:
            if pfad.name.lower() in namen:
                fund(zeile, art, pfad)

    def abbrechen(fehler):
        raise fehler

    try:
        wurzeln = [r.home] + _temp_eintraege(r)
        for wurzel in wurzeln:
            if wurzel.is_symlink() or not wurzel.is_dir():
                pruefen(wurzel)
                continue
            ordnername(wurzel)
            for ordner, unter, dateien in os.walk(wurzel, onerror=abbrechen):
                unter[:] = [u for u in unter if os.path.join(ordner, u) not in plaetze]
                for name in unter:
                    ordnername(Path(ordner) / name)
                for name in dateien:
                    if Path(ordner) / name != r.ordner / SKRIPT:  # das Skript selbst trägt die Muster; seine Prüfsumme prüft Main
                        pruefen(Path(ordner) / name)
        for p in r.home.iterdir():
            if p.name in (ORDNER, ".ssh"):
                continue
            if p.name in ERLAUBT_HOME_ORDNER and p.is_dir() and not p.is_symlink():
                nicht_erlaubt += [str(u) for u in p.iterdir() if u.name not in ERLAUBT_HOME_ORDNER[p.name] or u.is_symlink() or not u.is_file()]
            elif p.name not in ERLAUBT_HOME_DATEIEN or p.is_symlink() or not p.is_file():
                nicht_erlaubt.append(str(p))
        if (r.home / ".ssh").is_dir():
            nicht_erlaubt += [str(p) for p in (r.home / ".ssh").iterdir() if p.name not in SCHLUESSELDATEIEN]
        nicht_erlaubt += [str(p) for p in wurzeln[1:]]
    except OSError:
        offen(r.home)
        nicht_erlaubt.append("nicht feststellbar")
    if any(not _traegt_schluessel(z) for z in _schluesselbestand(r)):
        nicht_erlaubt.append(f"{r.home / '.ssh'}: weitere Schlüsselzeile")

    for name in ZUGANGSPFADE:
        if os.path.lexists(r.home / name):
            fund(1, "anmeldedatei", r.home / name)
    for name in KONFIGURATIONSPFADE:
        if os.path.lexists(r.home / name):
            fund(2, "zugangskonfiguration", r.home / name)
    for datei in [r.home / n for n in GITKONFIGURATIONEN] + [r.system_gitconfig]:
        try:
            if CREDENTIAL_ABSCHNITT.search(datei.read_text(encoding="utf-8", errors="replace")):
                fund(2, "credential_helper", datei)
        except (FileNotFoundError, NotADirectoryError):
            pass
        except OSError:
            fund(2, "nicht_feststellbar", datei)
    if _konto(r):
        fund(2, "docker_konto", "docker config.json")
    andere, _ = _andere_konten(r)
    for stelle in andere:
        fund(1, "zugang_in_anderem_konto", stelle)
    for name, wert in sorted(r.umgebung.items()):
        roh = str(wert).encode("utf-8", "replace")
        if GEHEIME_VARIABLE.search(name) or GEHEIMER_WERT.search(roh) or PRIVATER_SCHLUESSEL.search(roh):
            fund(3, "umgebungsvariable", name)
    if r.umgebung.get("SSH_AUTH_SOCK"):
        fund(4, "ssh_agent", "SSH_AUTH_SOCK")
    main = main or main_zugang(r)
    for port in main["ports"]:
        fund(4, "netzweg_zu_main", f"Port {port}")
    if not main["ok"] and not main["ports"]:
        fund(4, "nicht_feststellbar", main["befund"])
    return ([{"zeile": zeile, "art": art, "ok": not funde[zeile], "funde": funde[zeile][:20]} for zeile, art in PRUEFLISTE],
            sorted(_ohne_token(p) for p in nicht_erlaubt)[:20])


def einrichtung_pruefen(r):
    kernel = _lesen(r.osrelease).strip()
    pruefungen = [("wsl2", "microsoft" in kernel.lower() and "wsl2" in kernel.lower(), kernel or "Kernel nicht lesbar"),
                  *_ordner_pruefungen(r), _proben_pruefung(r), *_laufzeit_pruefungen(r)]
    aktive = aktive_laeufe(r)  # S-800: was einem laufenden Lauf gehört, ist kein Rest
    stand, vom_lauf = reste(r), laufreste(r, aktive)
    geheim, nicht_geprueft = zugangsdaten(r)
    main_weg = main_zugang(r)
    zeilen, nicht_erlaubt = pruefliste(r, aktive, main_weg)

    def liste(eintraege):
        return [{"id": kennung, "ok": ok, "befund": befund} for kennung, ok, befund in eintraege]

    return {"ergebnis": "gruen" if all(ok for _, ok, _ in pruefungen) else "rot", "pruefungen": liste(pruefungen),
            "reste": stand, "keine_reste": keine_reste(stand),
            "ssh": liste(ssh_pruefungen(r)), "laufreste": vom_lauf, "ohne_laufreste": ohne_laufreste(vom_lauf), "aktive_laeufe": aktive,
            "zugangsdaten": liste(geheim), "ohne_zugangsdaten": all(ok for _, ok, _ in geheim), "nicht_geprueft": nicht_geprueft,
            "pruefliste": zeilen, "nicht_erlaubt": nicht_erlaubt, "main": main_weg, "schluessel_fingerprint": schluessel_fingerprint(r)}


def _widerrufen(r):
    """Jede Schlüsseldatei wird in einem Schritt ersetzt (neue Datei, dann `os.replace`); alle anderen Zeilen bleiben Byte für Byte."""
    fehler = []
    for name in SCHLUESSELDATEIEN:
        datei = r.home / ".ssh" / name
        if not os.path.lexists(datei):
            continue
        try:
            ziel = Path(os.path.realpath(datei))
            zeilen = ziel.read_bytes().decode("utf-8", "surrogateescape").split("\n")
            bleiben = [z for z in zeilen if not _traegt_schluessel(z)]
            if bleiben == zeilen:
                continue
            griff, neu = tempfile.mkstemp(dir=ziel.parent, prefix=".authorized_keys.")
            with os.fdopen(griff, "wb") as strom:
                strom.write("\n".join(bleiben).encode("utf-8", "surrogateescape"))
            os.chmod(neu, ziel.stat().st_mode & 0o777)
            os.replace(neu, ziel)
        except OSError as e:
            fehler.append(f"schluessel: {name}: {e.strerror}")
    return fehler


def rueckbau(r):
    """Reihenfolge: erst der Schlüssel (danach nimmt der Rechner keinen Lauf mehr an), dann Container, Image, Ordner. Ein Fehler hält die übrigen Schritte nicht auf."""
    fehler = _widerrufen(r)
    for name in _container(r) or []:
        if r.lauf(["docker", "rm", "-f", "-v", name])[0] != 0:
            fehler.append(f"container: {name}")
    for kennung in _images(r) or []:
        if r.lauf(["docker", "image", "rm", "-f", kennung])[0] != 0:
            fehler.append(f"image: {kennung}")
    try:
        if r.ordner.is_symlink() or (os.path.lexists(r.ordner) and not r.ordner.is_dir()):
            r.ordner.unlink()  # nur der Verweis, nie sein Ziel
        elif r.ordner.is_dir():
            shutil.rmtree(r.ordner)
    except OSError as e:
        fehler.append(f"ordner: {e.strerror}")
    stand = reste(r)
    return {"ergebnis": "gruen" if keine_reste(stand) and not fehler else "rot", "fehler": fehler, "reste": stand, "keine_reste": keine_reste(stand)}


class Abgewiesen(Exception):
    pass


def kopf_lesen(ein):
    """Die erste Zeile der Sendung: genau die Felder aus KOPF_FELDER, nichts darüber hinaus. U18: `image_vorhanden` ist bool; true verlangt `image_bytes`
    genau 0, false eine Länge über 0."""
    zeile = ein.readline(KOPF_MAX + 1)
    try:
        kopf = json.loads(zeile) if zeile.endswith(b"\n") and len(zeile) <= KOPF_MAX else None
    except ValueError:
        kopf = None

    def zahl(name, hoechstens):
        return type(kopf[name]) is int and 0 < kopf[name] <= hoechstens

    def image_teil():
        if type(kopf["image_vorhanden"]) is not bool:
            return False
        return type(kopf["image_bytes"]) is int and kopf["image_bytes"] == 0 if kopf["image_vorhanden"] else zahl("image_bytes", IMAGE_MAX)

    if not (isinstance(kopf, dict) and sorted(kopf) == sorted(KOPF_FELDER)
            and isinstance(kopf["befehl"], list) and kopf["befehl"] and all(isinstance(t, str) for t in kopf["befehl"])
            and zahl("zeitlimit_s", ZEITLIMIT_MAX_S) and image_teil() and zahl("archiv_bytes", ARCHIV_MAX)
            and isinstance(kopf["image_digest"], str) and DIGEST.fullmatch(kopf["image_digest"])):
        raise Abgewiesen("kopf_ungueltig")
    return kopf


def _empfangen(ein, zahl, ziel):
    """Genau `zahl` Bytes in die Datei `ziel`; Rückgabe ist ihre Prüfsumme."""
    summe = hashlib.sha256()
    with open(ziel, "xb") as datei:
        while zahl:
            stueck = ein.read(min(zahl, 1 << 20))
            if not stueck:
                raise Abgewiesen("uebertragung_unvollstaendig")
            summe.update(stueck)
            datei.write(stueck)
            zahl -= len(stueck)
    return summe.hexdigest()


def _auspacken(archiv, ziel):
    """Der Commit steht im Archiv selbst (`git archive` schreibt ihn als Kommentar in den Kopf), nicht in der Sendung daneben."""
    try:
        with tarfile.open(archiv, mode="r:") as tar:
            commit = tar.pax_headers.get("comment", "")
            if not COMMIT.fullmatch(commit):
                raise Abgewiesen("archiv_ohne_commit")
            tar.extractall(ziel, filter="data")
    except (tarfile.TarError, ValueError):
        raise Abgewiesen("archiv_ungueltig") from None
    return commit


PIDS_JE_PROZESS = 1024  # S-791: wie container_lauf.PIDS_JE_PROZESS
PIDS_MAX = 16384  # S-791: wie container_lauf.PIDS_MAX, feste Obergrenze


def pids_grenze(befehl):
    """S-791: dieselbe Rechnung wie `container_lauf.pids_grenze`: 1024 je Prozess aus `--prozesse` im Befehl, höchstens PIDS_MAX, `default` die Obergrenze,
    ein ungültiger Wert die Grenze eines Prozesses. Nie ohne Grenze."""
    befehl = list(befehl)
    gefordert = str(befehl[befehl.index("--prozesse") + 1]) if "--prozesse" in befehl[:-1] else "1"
    if gefordert == "default":
        return PIDS_MAX
    zahl = int(gefordert) if re.fullmatch(r"[1-9][0-9]{0,3}", gefordert) else 1
    return min(PIDS_JE_PROZESS * zahl, PIDS_MAX)


def container_aufruf(digest, quelle, ergebnis, befehl, zeitlimit_s, name):
    """Dieselben Eigenschaften wie `container_lauf.aufruf` (Eintrag 088), ohne den Kontext von Main; ein Test hält beide gleich."""
    return ["docker", "run", "--rm", "--init", "--name", name, "--pull", "never", "--network", "none", "--read-only",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", str(pids_grenze(befehl)), "--user", "65534:65534",
            "--tmpfs", "/tmp:rw,exec,nosuid,size=2g", "-v", f"{quelle}:/src:ro", "-v", f"{ergebnis}:/ergebnis:rw", "--workdir", "/src",
            digest, json.dumps(list(befehl)), str(int(zeitlimit_s))]


def _image_laden(r, datei, digest):
    """Lädt das Image und gibt ihm den Namen, unter dem der Rückbau es findet. Gemessen wird die Kennung am Rechner, nie die gemeldete übernommen."""
    if r.langlauf(["docker", "load", "-q", "-i", str(datei)], BEFEHL_ZEITLIMIT_S * 5) != 0:
        raise Abgewiesen("image_nicht_geladen")
    return _image_pruefen(r, digest, "digest_abweichend")


def _image_am_rechner(r, digest):
    """U18 k2: Main hat kein Image gesendet. Es zählt nur ein lokales Image, dessen Kennung am Rechner genau das Digest des Kopfs ist; sonst
    `image_nicht_bereit`. Danach wie nach dem Laden: Name für den Rückbau und Architektur der Laufzeit."""
    return _image_pruefen(r, digest, "image_nicht_bereit")


def _image_pruefen(r, digest, grund):
    """Kennung, Name und Architektur des Images `digest` am Rechner; `grund`, wenn die Kennung nicht genau `digest` ist."""
    wert, kennung = r.lauf(["docker", "image", "inspect", "--format", "{{.Id}}", digest])
    if wert != 0 or kennung.strip() != digest:
        raise Abgewiesen(grund)
    if r.lauf(["docker", "tag", digest, IMAGE])[0] != 0:
        raise Abgewiesen("image_nicht_benannt")
    # S-774: erst nach dem Benennen, damit der Rückbau auch ein abgewiesenes Image findet. Auch mit Emulation zählt nur die Architektur der Laufzeit selbst.
    wert_maschine, maschine = r.lauf(["docker", "version", "--format", "{{.Server.Arch}}"])
    wert_image, image = r.lauf(["docker", "image", "inspect", "--format", "{{.Architecture}}", digest])
    if wert_maschine != 0 or wert_image != 0 or not maschine.strip() or maschine.strip() != image.strip():
        raise Abgewiesen("architektur_abweichend")
    return maschine.strip()


def _meldung_lesen(datei):
    """Der Container schreibt in den Ordner: Ein Verweis oder Übergroßes wird nicht gelesen, sonst ginge eine fremde Datei an Main."""
    try:
        if datei.is_symlink() or not datei.is_file() or datei.stat().st_size > MELDUNG_MAX:
            return None
        meldung = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return meldung if isinstance(meldung, dict) else None


def _junit_lesen(datei):
    """S-888: die JUnit-XML, die der Lauf im Ergebnisordner ablegte, zlib-gepackt und base64 für die Rückmeldung; None ohne gültige Datei (Verweis,
    Übergroßes, nicht lesbar). Main prüft sie nochmals (`fern_lauf._junit_entpacken`) und die Plattform zählt aus ihr."""
    try:
        if datei.is_symlink() or not datei.is_file() or datei.stat().st_size > JUNIT_MAX:
            return None
        daten = datei.read_bytes()
    except OSError:
        return None
    return base64.b64encode(zlib.compress(daten, 6)).decode("ascii") if daten else None


class Puls:
    """S-743: Lebenszeichen über die von Main geöffnete Sitzung, alle HERZSCHLAG_TAKT_S Sekunden eine Zeile auf `aus` (Fehlerausgabe). Während der Container
    läuft, bleibt das Zeichen aus, wenn er angehalten ist oder docker nicht antwortet. Ist die Sitzung weg (Schreiben scheitert), wird der Container beendet,
    damit das Aufräumen läuft."""

    def __init__(self, r, aus, takt_s=HERZSCHLAG_TAKT_S):
        self.r, self.aus, self.takt_s, self.container = r, aus, takt_s, None
        self.ende = threading.Event()
        self.faden = threading.Thread(target=self._laufen, daemon=True)

    def _haengt(self):
        if not self.container:
            return False
        wert, stand = self.r.lauf(["docker", "inspect", "--format", "{{.State.Status}}", self.container])
        return wert == 0 and stand.strip() == "paused"

    def schlag(self):
        """False: Die Sitzung ist weg."""
        if self._haengt():
            return True
        try:
            self.aus.write((HERZSCHLAG + "\n").encode())
            self.aus.flush()
        except (OSError, ValueError):
            if self.container:
                self.r.lauf(["docker", "kill", self.container])
            return False
        return True

    def _laufen(self):
        while self.schlag() and not self.ende.wait(self.takt_s):
            pass

    def __enter__(self):
        if self.aus is not None:
            self.faden.start()
        return self

    def __exit__(self, *_):
        self.ende.set()
        if self.faden.is_alive():
            self.faden.join(timeout=5)


def _ein_lauf(r, platz, ein, puls):
    kopf = kopf_lesen(ein)
    lauf = platz.pfad  # S-797: der eigene Platz des Laufs
    quelle, ergebnis = lauf / "quelle", lauf / "ergebnis"
    quelle.mkdir()
    ergebnis.mkdir()
    os.chmod(quelle, 0o755)  # der Container läuft als 65534
    os.chmod(ergebnis, 0o777)
    image, archiv = lauf / "image.tar", lauf / "archiv.tar"
    vorhanden = kopf["image_vorhanden"]  # U18: dann kommt kein Image, und `empfangen` nennt nur das Archiv
    empfangen = {} if vorhanden else {"image_bytes": kopf["image_bytes"], "image_sha256": _empfangen(ein, kopf["image_bytes"], image)}
    empfangen.update({"archiv_bytes": kopf["archiv_bytes"], "archiv_sha256": _empfangen(ein, kopf["archiv_bytes"], archiv)})
    if ein.read(1):
        raise Abgewiesen("uebertragung_zu_viel")
    commit = _auspacken(archiv, quelle)
    architektur = _image_am_rechner(r, kopf["image_digest"]) if vorhanden else _image_laden(r, image, kopf["image_digest"])
    name = "coase-mess-" + secrets.token_hex(8)
    _container_vermerken(platz, name)  # S-797: das Freigeben entfernt genau diesen Container; S-800: vermerkt im Platz
    puls.container = name
    code = r.langlauf(container_aufruf(kopf["image_digest"], quelle, ergebnis, kopf["befehl"], kopf["zeitlimit_s"], name), kopf["zeitlimit_s"] + 60)
    puls.container = None
    if code is None:
        r.lauf(["docker", "kill", name])
    return {"commit": commit, "image_digest": kopf["image_digest"], "architektur": architektur, "empfangen": empfangen, "exit_container": code,
            "meldung": _meldung_lesen(ergebnis / "meldung.json"), "junit_zlib_base64": _junit_lesen(ergebnis / JUNIT_DATEI)}


def messen(r, ein, herz=None):
    """S-754: ein Messlauf. S-743: `herz` ist der Strom für die Lebenszeichen (`Puls`), ohne ihn gibt es keine. Über die Sitzung kommen nur die Kopfzeile, das Image und das Archiv des Commits; nach dem Lauf bleibt davon nur das Image.
    U18: mit `image_vorhanden` im Kopf kein Image, der Lauf nimmt das lokale Image nur mit genau dem Digest des Kopfs (`_image_am_rechner`).
    S-797: Jeder Lauf hat seinen Platz (`lauf_mit_aufraeumen`); bis zu PLAETZE Läufe gleichzeitig, ein weiterer ist abgewiesen (lauf_aktiv)."""
    try:
        with Puls(r, herz) as puls:
            gemessen, danach = lauf_mit_aufraeumen(r, lambda platz: _ein_lauf(r, platz, ein, puls))
    except (RuntimeError, OSError) as fehler:
        raise Abgewiesen(str(fehler)) from None
    gut = gemessen["meldung"] is not None and danach["ergebnis"] == "gruen"
    return {"ergebnis": "gruen" if gut else "rot", **gemessen, "aufraeumen": danach}


def main(argv=None, rechner=None, aus=None, ein=None, herz=None):
    argv = sys.argv[1:] if argv is None else argv
    aus = aus or sys.stdout
    r = rechner or Rechner()
    kopf = {"rechner": r.kennung, "zeit": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "skript_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    if list(argv) == ["ssh"]:  # hinter command=: der Wunsch der Gegenseite, als ein Stück und ungelesen von jeder Shell
        argv = [r.umgebung.get("SSH_ORIGINAL_COMMAND", "")]
    if len(argv) != 1 or argv[0] not in UNTERBEFEHLE:
        ergebnis, wert = {"ergebnis": "abgewiesen", "grund": "unterbefehl_unbekannt", "erlaubt": list(UNTERBEFEHLE)}, 2
    else:
        try:
            if argv[0] == "messen":
                ergebnis = messen(r, ein or sys.stdin.buffer, herz)
            else:
                ergebnis = einrichtung_pruefen(r) if argv[0] == "einrichtung_pruefen" else rueckbau(r)
            ergebnis, wert = {"unterbefehl": argv[0], **ergebnis}, 0 if ergebnis["ergebnis"] == "gruen" else 1
        except Abgewiesen as fehler:
            ergebnis, wert = {"unterbefehl": argv[0], "ergebnis": "abgewiesen", "grund": str(fehler)}, 2
    aus.write(json.dumps({**kopf, **ergebnis}, ensure_ascii=False, indent=1) + "\n")
    return wert


if __name__ == "__main__":
    sys.exit(main(herz=sys.stderr.buffer))
