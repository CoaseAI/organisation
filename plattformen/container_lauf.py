"""Messlauf im frischen Container (S-739, Entscheidung 088, F-213:k2): Aufruf bauen, Meldung prüfen, jeden Lauf ohne die festen Eigenschaften abweisen.

Was als Sandbox zählt (088, Punkt 1): Container aus einem Image, das im Modell (`model/abschnitte/messimage.yaml`, Schlüssel `messimage`) mit Digest steht; `--network none`;
`--read-only`, beschreibbar nur Ergebnis und TMP, Quellstand nur lesbar; kein Home, kein `laufzeit/`, kein Socket der Laufzeit, kein `--privileged`, kein
`seccomp=unconfined`; den Aufruf baut nur dieses Skript (`aufruf`), die Meldung trägt die Prüfsumme des festen Messausführers; 0 übersprungene Tests.
`digest` ist die ID des gebauten Images (`docker image inspect --format {{.Id}}`, `sha256:` und 64 Hexzeichen); der Host misst sie vor dem Lauf selbst.
Vertrauensgrenze (088, Punkt 3): Netz, Dateisystem und Übersprünge meldet der Rechner selbst. Ein leerer oder fehlender Digest im Modell heißt: kein Lauf zählt.
U12a (Entscheidung Gruender 08.12., Frage 4): Docker läuft nur unter macos; unter linux, wsl oder unbekannter Betriebsart startet `messen`/`ausfuehren` keinen Prozess
und liefert `abgewiesen`/`kein_docker_auf_diesem_rechner`.
"""
import contextlib
import hashlib
import inspect
import json
import os
import platform
import re
import secrets
import stat
import subprocess
import tempfile
import time
from pathlib import Path

import parallel_suite
import kern

KONTEXT = "colima"  # S-739 k2: der Kontext der docker-CLI ist ausdrücklich gesetzt, nie der Standard
MESSRAUM = "coase-messraum"  # AS-370: nur ~/coase-messraum ist in der VM eingehängt
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
# S-774 (F-215, Entscheidung 094): je Architektur ein eigener Pin in `messimage.digests`; die Namen sind die von docker (`{{.Server.Arch}}`, `{{.Architecture}}`).
ARCHITEKTUREN = ("arm64", "amd64")
RECHNER_ARCHITEKTUR = platform.machine()  # S-807: die dieses Rechners (Main: x86_64), nie festgeschrieben; ein entfernter Rechner nennt seine im Modell (`messrechner[].architektur`)
DOCKER_ARCHITEKTUR = "arm64"  # Docker läuft nur auf einem Rechner mit Docker, nicht auf Main (U12a, arm64): der Pin des Mess-Images ohne Angabe; Main hat keinen Docker
AUSFUEHRER = Path(__file__).resolve().parent / "messcontainer" / "messausfuehrer.py"
# S-795 (F-214:k1, Eintrag 097): die feste Isolationsprobe; sie steckt neben dem Messausführer im Image, ihre Prüfsumme meldet sie selbst (`isolation.probe_sha256`).
ISOLATIONSPROBE = Path(__file__).resolve().parent / "messcontainer" / "isolationsprobe.py"
ISOLATION_ZIELE = ("ssh", "laufzeit", "socket")
# S-739 k1: der benannte Container-Netz-Testfall; Pfad relativ zum Quellstand (/src im Container), ausgeführt vom Messausführer mit dem Aufruf aus `aufruf`.
NETZPROBE = ["python3", "plattformen/messcontainer/netzprobe.py"]
NETZPROBE_ZEITLIMIT_S = 300
KEIN_DOCKER = "kein_docker_auf_diesem_rechner"  # U12a: unter linux/wsl (und unbekannter Betriebsart) kein Docker
ABGEWIESEN = ("messimage_ohne_digest", "digest_abweichend", "skript_pruefsumme_falsch", "netz_gemeldet", "dateisystem_beschreibbar", "uebersprungene_tests",
              "meldung_unvollstaendig", "aufruf_unzulaessig", "architektur_ohne_pin", "architektur_abweichend", "image_nicht_bereit",
              "parallel_ungueltig", "prozesszahl_fehlt", "auswahl_leer",  # S-789; S-793: auswahl_leer
              "isolation_fehlt", "isolation_offen",  # S-795
              KEIN_DOCKER)  # U12a: der Lauf zählt nie als Ergebnis


def docker_auf_diesem_rechner():
    """U12a (Entscheidung Gruender 08.12., Frage 4: kein Docker auf Main): wahr genau unter macos. Liest bei jedem Aufruf neu (`kern.betriebsart`), ohne Cache und
    ohne Schalter; eine unbekannte Betriebsart (`kern.Verweigert`) heißt kein Docker."""
    try:
        return kern.betriebsart() == "macos"
    except kern.Verweigert:
        return False


# S-749 (F-214): Die Listentests (`macos_tests`, bleibt_auf_dem_mac) werden im Container nicht gesammelt, also weder importiert noch als Übersprung gezählt; sie
# laufen im Mac-Rest-Lauf (`org-mac-rest`). Der Sammler kommt als Text vom laufenden Gerüst, nicht aus dem Commit; die Liste liest er aus dem Modell des Commits,
# aus derselben Quelle wie plattformen/mac_rest/mac_rest_lauf.py. So ergeben Container und Mac-Rest zusammen den Vollauf.
# S-773 (Entscheidung 093): Nennt ein Eintrag `tests` (Klasse.methode), bleiben nur diese auf Main, der Rest der Datei läuft im Container. Jeden verbleibenden
# Übersprung nennt der Sammler am Ende der Ausgabe als Zeile `uebersprungen: <test>: <grund>`; abgewiesen wird der Lauf weiter (`meldung_pruefen`).
# O169 (OPL-169, Eintrag 119): Ein Eintrag mit `laeuft_gleich` kann im Feld `nur_referenzort` (Klasse.methode) Tests nennen, die nur am Referenzort gelten
# (etwa Zeit-Tests mit fester Grenze). O169r (k2, Nachtrag an Eintrag 119): Referenzort ist Main (Konfiguration `rechner: main`, Linux, nicht im Container);
# ein Firmenrechner unter macos ist kein Referenzort. Der Sammler im Container (Main-Container, MR1, MR2, also auch Fernlauf) sammelt sie nicht und nennt sie in
# einer Zeile `Referenzort: …`; auf Main laufen sie wie bisher (die Linux-Einstufung kennt das Feld nicht). Ein ungültiges Feld bricht den Lauf ab
# (`nur_referenzort_ungueltig`), nie ein kleinerer Umfang. O169r (k3): Jeder Name muss eine Methode `test…` einer Klasse genau dieser Datei sein (statisch über
# ast gelesen, ohne Import), die Datei muss es geben und ihr Name gleich `id` sein; sonst Abbruch `nur_referenzort_unbekannt: <id>[.<Name>]` vor dem Sammeln,
# nie ein still nicht ausgeschlossener Test.
#
# S-789 (F-215, Richtung Gruender 09.12.): Der Sammler kann die Testdateien auf N Prozesse verteilen (`--prozesse`, Zahl 1 bis 64 oder `default` = alle Kerne des
# Rechners, an dem der Container läuft). Er benutzt dieselben Regeln und denselben Quelltext wie `parallel_suite` (Verteilung nach gemessener Laufzeit aus
# `--zeiten`, Phasen `seriell` und `zuletzt`, Beobachtungs-Übergabe an `zuletzt`, JUnit-Abgleich, je Prozess eigenes HOME, TMPDIR und COASE_HOME, gemeinsame
# Summe; fehlt eine Summe, gibt es keine gemeinsame und nie Grün). Die Dateien der Mac-Liste und die einzeln genannten Tests bleiben draußen. Seine letzte Zeile
# nennt die genutzte Prozesszahl (`prozesse: n`); sie steht nach der Summe, die Leser der Summe lesen die letzte `Ran`-Zeile.
PARALLEL_KONSTANTEN = ("PROZESSE_MAX", "UEBERGABE_BYTES_MAX", "JUNIT_BYTES_MAX", "JUNIT_GESAMT_MAX", "KENNZEICHEN_BYTES_MAX", "NAME_LAENGE_MAX", "UEBERGABE_NAME", "JUNIT_NAME",
                       "EINGANG_NAME", "SERIELL", "ZULETZT", "_KENNZEICHEN", "_WERT", "_SUMME", "_ZAHL", "_ARTEN")
PARALLEL_FUNKTIONEN = ("_inhalt_lesen", "_aus_tmp", "kennzeichen", "verteilen", "uebergabe_lesen", "junit_lesen", "junit_zusammenfuehren", "_eine_zeile", "junit_passt", "summe_lesen",
                       "gemeinsame_summe")
PARALLEL_MAX = 64  # Obergrenze der Einstellung `parallel` (S-789 k2)
# S-791 (Eintrag 088): `--pids-limit` wächst mit der Prozesszahl des Sammlers (`--prozesse` im Befehl), je Prozess PIDS_JE_PROZESS, nie über PIDS_MAX und nie
# ohne Grenze. `default` (Zahl erst im Container bekannt) bekommt die Obergrenze. Auf MR2 stieß ein Lauf mit 4 und 8 Prozessen an die feste Grenze 1024
# (Errno 11, Diagnose 09.12.). Dieselbe Rechnung steht in plattformen/messrechner/messrechner.py (`pids_grenze`); ein Test hält beide gleich.
PIDS_JE_PROZESS = 1024
PIDS_MAX = 16384
# S-791: Im Container begrenzt der Sammler die Threads je Prozess: git packt mit einem Thread (`pack.threads=1`, über GIT_CONFIG_* und eine .gitconfig im
# HOME des Prozesses), und `PYTHON_CPU_COUNT` (Python 3.13 und neuer; das Image hat 3.14) setzt `os.cpu_count()` auf Kerne // Prozesszahl, mindestens 1. So
# richtet sich das Kern-Budget (`kernbudget.standard`) und jede andere Rechnung nach `os.cpu_count()` im Test nach der Prozesszahl statt nach allen Kernen.
# Der Messausführer im Image bleibt unverändert (seine Prüfsumme ist gepinnt, `meldung_pruefen`); die Grenze setzt der Befehl, den er ausführt.
GIT_THREADS = (("pack.threads", "1"),)

# Der Läufer je Prozess ist der von `parallel_suite`, dazu ein Filter: Tests aus COASE_AUSSER (Klasse.methode der Mac-Liste) laufen nicht.
_LAEUFER_FILTER = ('ausser = set(json.loads(os.environ.get("COASE_AUSSER", "[]")))\n'
                   "def ohne(teil):\n"
                   "    if isinstance(teil, unittest.TestSuite):\n"
                   "        return unittest.TestSuite([k for k in (ohne(t) for t in teil) if k is not None])\n"
                   "    return None if teil.id() in ausser else teil\n"
                   "lader = unittest.TestLoader()\n")
_LAEUFER_ENTDECKEN = "lader.discover(start, pattern=d, top_level_dir=start)"
assert "lader = unittest.TestLoader()\n" in parallel_suite.LAEUFER and _LAEUFER_ENTDECKEN in parallel_suite.LAEUFER
LAEUFER = (parallel_suite.LAEUFER.replace("lader = unittest.TestLoader()\n", _LAEUFER_FILTER, 1)
           .replace(_LAEUFER_ENTDECKEN, f"ohne({_LAEUFER_ENTDECKEN})", 1))

_PARALLEL_TEIL = r'''
def junit_ablegen(daten):
    """S-929 (a, b, g): Ohne `--junit` schreibt der Sammler nie. Mit Ziel überschreibt er es mit der zusammengeführten JUnit; ist sie leer, zu groß oder das
    Schreiben scheitert, bleibt am Ziel keine Datei stehen."""
    if not a.junit:
        return
    try:
        if daten and len(daten) <= JUNIT_GESAMT_MAX:
            with open(a.junit, "wb") as f:
                f.write(daten)
            return
    except OSError:
        pass
    try:
        os.remove(a.junit)
    except OSError:
        pass


def parallel(n):
    """Der parallele Lauf; None heißt: Er läuft seriell (weniger als zwei Dateien, passende Datei in einem Unterordner, Name ohne Modul)."""
    dateien = []
    for wurzel, _, namen in os.walk(a.s):
        for name in namen:
            if name.endswith(".py") and fnmatch.fnmatch(name, a.p):
                if os.path.normpath(wurzel) != os.path.normpath(a.s) or not name[:-3].isidentifier():
                    return None
                dateien.append(name)
    dateien = sorted(d for d in dateien if os.path.realpath(os.path.join(a.s, d)) not in auf_dem_mac)
    if len(dateien) < 2:
        return None
    marken, ungueltig = {}, []
    for d in dateien:
        try:
            marken[d] = kennzeichen(os.path.join(a.s, d))
        except ValueError:
            ungueltig.append(d)
    if ungueltig:
        print("Kennzeichnung PARALLEL ungueltig (nur seriell oder zuletzt): " + " ".join(ungueltig), file=sys.stderr)
        return 1
    try:
        zeiten = {k: float(v) for k, v in json.loads(a.zeiten).items() if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 3600}
    except (ValueError, AttributeError):
        zeiten = {}
    parallel_dateien = [d for d in dateien if marken[d] is None]
    phasen = [[(None, g) for g in verteilen(parallel_dateien, zeiten, n)]] if parallel_dateien else []
    phasen += [[(marke, gruppe)] for marke in (SERIELL, ZULETZT) if (gruppe := [d for d in dateien if marken[d] == marke])]
    mit_uebergabe = any(marken[d] == ZULETZT for d in dateien)
    wurzel = tempfile.mkdtemp(prefix="teil-")
    ausser = json.dumps(sorted(einzeln))
    try:
        kerne = len(os.sched_getaffinity(0))
    except AttributeError:
        kerne = os.cpu_count() or 1
    grenze = {"PYTHON_CPU_COUNT": str(max(1, kerne // n)), "GIT_CONFIG_COUNT": str(len(GIT_THREADS))}
    for nummer, (schluessel, wert) in enumerate(GIT_THREADS):
        grenze["GIT_CONFIG_KEY_%d" % nummer], grenze["GIT_CONFIG_VALUE_%d" % nummer] = schluessel, wert
    prozesse, uebergaben = [], []
    beginn = time.monotonic()
    for phase in phasen:
        laufende = []
        for marke, gruppe in phase:
            platz = os.path.join(wurzel, str(len(prozesse) + len(laufende)))
            os.makedirs(os.path.join(platz, "tmp"))
            os.makedirs(os.path.join(platz, "home"))
            with open(os.path.join(platz, "home", ".gitconfig"), "x", encoding="utf-8") as f:
                f.write("".join("[%s]\n\t%s = %s\n" % (*k.split(".", 1), w) for k, w in GIT_THREADS))
            eingang = "-"
            if marke == ZULETZT:
                eingang = os.path.join(platz, EINGANG_NAME)
                with open(eingang, "x", encoding="utf-8") as f:
                    json.dump(uebergaben, f)
            umgebung = {**os.environ, "HOME": os.path.join(platz, "home"), "TMPDIR": os.path.join(platz, "tmp"), "COASE_AUSSER": ausser, **grenze}
            umgebung.pop("COASE_HOME", None)  # der Läufer setzt es je Prozess unter TMPDIR
            ziel = open(os.path.join(platz, "ausgabe"), "wb")
            kind = subprocess.Popen([sys.executable, "-c", LAEUFER, a.s, eingang, *gruppe], env=umgebung, stdin=subprocess.DEVNULL, stdout=ziel,
                                    stderr=subprocess.STDOUT)
            laufende.append((marke, gruppe, platz, kind, ziel))
        for marke, gruppe, platz, kind, ziel in laufende:
            code = kind.wait()
            ziel.close()
            summe = summe_lesen(os.path.join(platz, "ausgabe"), 64 * 1024 * 1024)
            bericht = junit_lesen(_aus_tmp(platz, JUNIT_NAME, JUNIT_BYTES_MAX))
            ergebnis, grund = ("gruen", "") if code == 0 else ("rot", "exit %d" % code)
            if ergebnis == "gruen" and summe is None:
                ergebnis, grund = "rot", "tests_ohne_summe"
            elif ergebnis == "gruen" and bericht is None:
                ergebnis, grund = "rot", "junit_fehlt"
            elif ergebnis == "gruen" and bericht is not None and not junit_passt(bericht, summe):
                ergebnis, grund = "rot", "junit_abweichung"
            if mit_uebergabe and marke != ZULETZT:
                gueltig, daten = uebergabe_lesen(platz)
                if gueltig:
                    uebergaben.append(daten)
                elif ergebnis == "gruen":
                    ergebnis, grund = "rot", "uebergabe_fehlt"
            prozesse.append((marke, gruppe, platz, ergebnis, grund, summe, bericht))
    sekunden = time.monotonic() - beginn
    # S-888: die echte JUnit des ganzen Laufs geht neben der Meldung in den Ergebnisordner; der Messrechner schickt sie mit zurück. Ohne Ordner (kein
    # Container) oder bei jedem Zweifel (b'') bleibt es bei keiner Datei, dann gilt die Ersatzdatei der Plattform.
    # S-929 (b, g): Das Ziel nennt nur der echte Lauf (`--junit`); es wird überschrieben, nie mit xb angelegt. Ohne zusammengeführte JUnit bleibt dort keine Datei.
    junit_ablegen(junit_zusammenfuehren([p[6] for p in prozesse]))
    rot = any(p[3] != "gruen" for p in prozesse)
    for i in sorted(range(len(prozesse)), key=lambda k: prozesse[k][3] != "gruen"):  # rote zuletzt: Das gekürzte Ende zeigt sie
        marke, gruppe, platz, ergebnis, grund, _, _ = prozesse[i]
        print("\n== Prozess %d von %d%s: %d Dateien, %s %s" % (i + 1, len(prozesse), " (" + marke + ")" if marke else "", len(gruppe), ergebnis, grund), file=sys.stderr)
        if ergebnis != "gruen":
            print("Dateien: " + " ".join(gruppe), file=sys.stderr)
            with open(os.path.join(platz, "ausgabe"), "rb") as roh:
                roh.seek(0, 2)
                roh.seek(max(0, roh.tell() - 6000))
                sys.stderr.write(roh.read().decode("utf-8", errors="replace"))
    print("\n== zusammengefuehrt aus den JUnit-Berichten", file=sys.stderr)
    for p in prozesse:
        for art, name, grund in (p[6] or {"faelle": []})["faelle"]:
            print(("uebersprungen: %s: %s" % (name, grund)) if art == "skipped" else "%s: %s" % ("FAIL" if art == "failure" else "ERROR", name), file=sys.stderr)
    summen = [p[5] for p in prozesse]
    sys.stderr.write(gemeinsame_summe(summen, rot, sekunden))
    print("prozesse: %d" % max(len(phase) for phase in phasen), file=sys.stderr)
    if any(s is None for s in summen) or rot:
        return 1
    return 0 if sum(s[0] for s in summen) else 5
'''

_SAMMLER_KOPF = r'''import argparse, ast, fnmatch, json, math, os, re, stat, statistics, subprocess, sys, tempfile, time, unittest, yaml
import xml.etree.ElementTree as ET
wahl = argparse.ArgumentParser()
wahl.add_argument("-s", required=True)
wahl.add_argument("-t")
wahl.add_argument("-p", default="test*.py")
wahl.add_argument("--prozesse", default="1")
wahl.add_argument("--zeiten", default="{}")
wahl.add_argument("--namen")
wahl.add_argument("--junit")
a = wahl.parse_args(sys.argv[1:])
if a.prozesse == "default":
    try:
        n = len(os.sched_getaffinity(0))
    except AttributeError:
        n = os.cpu_count() or 1
    n = max(1, min(n, @@MAX@@))
elif re.fullmatch("[1-9][0-9]?", a.prozesse) and int(a.prozesse) <= @@MAX@@:
    n = int(a.prozesse)
else:
    sys.exit("parallel_ungueltig")
def kein_doppel(lader, knoten, deep=False):'''

_SAMMLER_REST = r'''
    namen = [k.value for k, _ in knoten.value if isinstance(k, yaml.ScalarNode)]
    if len(namen) != len(set(namen)):
        sys.exit("modell_schluessel_doppelt")
    return yaml.SafeLoader.construct_mapping(lader, knoten, deep)
class Strikt(yaml.SafeLoader):
    construct_mapping = kein_doppel
# S-780: ein Commit von vor der Entflechtung hat keinen Ordner model/abschnitte; mit Ordner zählt nur dessen Datei. Beides ohne Standardwert.
ort = "model/abschnitte/macos_tests.yaml" if os.path.isdir("model/abschnitte") else "model/platforms.yaml"
with open(ort, encoding="utf-8") as datei:
    liste = yaml.load(datei, Loader=Strikt)["macos_tests"]
mac = [e for e in liste if e["behandlung"] == "bleibt_auf_dem_mac"]
auf_dem_mac = {os.path.realpath(e["datei"]) for e in mac if "tests" not in e}
einzeln = {e["id"] + "." + name for e in mac for name in e.get("tests", ())}
referenzort = [e for e in liste if "nur_referenzort" in e]
if any(e["behandlung"] != "laeuft_gleich" or not isinstance(e["nur_referenzort"], list) or not e["nur_referenzort"]
       or not all(isinstance(n, str) and n for n in e["nur_referenzort"]) for e in referenzort):
    sys.exit("nur_referenzort_ungueltig")
for e in referenzort:
    datei = e.get("datei")
    if not isinstance(datei, str) or os.path.splitext(os.path.basename(datei))[0] != e["id"] or not os.path.isfile(datei):
        sys.exit("nur_referenzort_unbekannt: " + str(e["id"]))
    with open(datei, encoding="utf-8") as quelle:
        baum = ast.parse(quelle.read(), filename=datei)
    methoden = {}
    for k in baum.body:
        if isinstance(k, ast.ClassDef):
            methoden.setdefault(k.name, set()).update(f.name for f in k.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)))
    for name in e["nur_referenzort"]:
        klasse, punkt, methode = name.partition(".")
        if not punkt or not methode.startswith("test") or methode not in methoden.get(klasse, ()):
            sys.exit("nur_referenzort_unbekannt: " + e["id"] + "." + name)
ortsgebunden = {e["id"] + "." + name for e in referenzort for name in e["nur_referenzort"]}
if ortsgebunden:
    print("Referenzort: %d Tests nur am Referenzort, hier ausgeschlossen: %s" % (len(ortsgebunden), " ".join(sorted(ortsgebunden))), file=sys.stderr)
einzeln |= ortsgebunden
class Sammler(unittest.TestLoader):
    def _match_path(self, path, full_path, pattern):
        return os.path.realpath(full_path) not in auf_dem_mac and super()._match_path(path, full_path, pattern)
def flach(teil):
    for t in teil:
        if isinstance(t, unittest.TestSuite):
            yield from flach(t)
        else:
            yield t
def gelistet(test):
    modul = sys.modules.get(type(test).__module__)
    datei = getattr(modul, "__file__", None)
    return bool(datei) and os.path.realpath(datei) in auf_dem_mac
def seriell():
    # S-1347: wie der parallele Lauf ein eigener Ordner für HOME und TMPDIR, vor jedem Import einer Testdatei; sonst gilt die Umgebung des Containers
    platz = tempfile.mkdtemp(prefix="teil-")
    for name, ordner in (("HOME", "home"), ("TMPDIR", "tmp")):
        os.environ[name] = os.path.join(platz, ordner)
        os.mkdir(os.environ[name])
    tempfile.tempdir = None  # tempfile merkt sich den alten Ordner
    if a.namen is not None:
        sys.path.insert(0, os.path.abspath(a.t or a.s))
        gefunden = unittest.TestLoader().loadTestsFromNames(json.loads(a.namen))
        suite = unittest.TestSuite([t for t in flach(gefunden) if t.id() not in einzeln and not gelistet(t)])
    else:
        gefunden = Sammler().discover(a.s, pattern=a.p, top_level_dir=a.t)
        suite = unittest.TestSuite([t for t in flach(gefunden) if t.id() not in einzeln])
    # S-906 (AS-500): wie `python3 -m unittest discover -v`: jeder Test steht mit Ergebnis in der Ausgabe, daraus liest die Plattform die Testfälle der JUnit
    # Der serielle Lauf legt wie der parallele die echte JUnit des ganzen Laufs neben die Meldung (nur mit Ergebnisordner; bei jedem Zweifel keine Datei).
    gelaufen = []
    class Spur(unittest.TextTestResult):
        def startTest(self, test):
            gelaufen.append(test.id())
            super().startTest(test)
    ergebnis = unittest.TextTestRunner(verbosity=2, warnings=None if sys.warnoptions else "default", resultclass=Spur).run(suite)
    daten = b""
    try:
        def rein(text):
            return re.sub("[^ -~ -퟿-�]+", " ", str(text))[:400]
        bericht = ET.Element("testsuite", tests=str(ergebnis.testsRun), errors=str(len(ergebnis.errors)), failures=str(len(ergebnis.failures)), skipped=str(len(ergebnis.skipped)))  # S-1365
        schlecht = set()
        for art, eintraege in (("failure", ergebnis.failures), ("error", ergebnis.errors), ("skipped", ergebnis.skipped)):
            for test, grund in eintraege:
                schlecht.add(test.id())
                fall = ET.SubElement(bericht, "testcase", name=rein(test), id=rein(test.id()))
                ET.SubElement(fall, art, message=rein(grund) if art == "skipped" else "")
        for k in gelaufen:
            if k not in schlecht:
                ET.SubElement(bericht, "testcase", name=rein(k), id=rein(k))
        daten = ET.tostring(bericht, encoding="unicode").encode("utf-8")
    except OSError:
        daten = b""
    junit_ablegen(daten)
    for test, grund in ergebnis.skipped:
        print("uebersprungen: " + test.id() + ": " + " ".join(str(grund).split()), file=sys.stderr)
    print("prozesse: 1", file=sys.stderr)
    if not ergebnis.testsRun and not ergebnis.skipped:
        return 5
    return 0 if ergebnis.wasSuccessful() else 1
code = parallel(n) if n > 1 and a.t in (None, a.s) and a.namen is None else None
sys.exit(seriell() if code is None else code)
'''


def _sammler():
    quellen = "".join(inspect.getsource(getattr(parallel_suite, name)) + "\n\n" for name in PARALLEL_FUNKTIONEN)
    konstanten = "".join(f"{name} = {getattr(parallel_suite, name)!r}\n" for name in PARALLEL_KONSTANTEN) + f"GIT_THREADS = {GIT_THREADS!r}\n"
    kopf = _SAMMLER_KOPF.replace("@@MAX@@", str(PARALLEL_MAX))
    # Die Kopfzeilen stehen in einem Stück vor `kein_doppel`; Konstanten, Funktionen und `parallel` brauchen `auf_dem_mac` und `einzeln` erst beim Aufruf.
    erste, rest = kopf.rsplit("def kein_doppel", 1)
    return (erste + konstanten + quellen + f"LAEUFER = {LAEUFER!r}\n" + "def kein_doppel" + rest + _SAMMLER_REST.replace("code = parallel", _PARALLEL_TEIL + "code = parallel"))


SAMMLER = _sammler()


def parallel_aus(eintrag):
    """S-789 k2: die Einstellung `parallel` eines Eintrags (`messimage` für den Container von Main, ein Eintrag aus `messrechner` für diesen Rechner):
    `default` (alle Kerne des Rechners) oder eine ganze Zahl von 1 bis PARALLEL_MAX. Fehlt der Schlüssel, läuft der Lauf in einem Prozess. Jeder andere Wert
    (auch leer, Wahrheitswert, Text, Kommazahl, außerhalb der Grenzen) ist `Abgewiesen('parallel_ungueltig')`, nie ein stilles Default."""
    if not isinstance(eintrag, dict) or "parallel" not in eintrag:
        return 1
    wert = eintrag["parallel"]
    if wert == "default" and isinstance(wert, str):
        return wert
    if type(wert) is int and 1 <= wert <= PARALLEL_MAX:
        return wert
    raise Abgewiesen("parallel_ungueltig", wert=repr(wert))


JUNIT_ZIEL = "/ergebnis/" + parallel_suite.JUNIT_NAME # S-929 (a): der Zielort der JUnit im echten Lauf; er kommt nur als Argument (`--junit`), nie aus dem Sammler


def container_befehl(befehl, parallel=1, zeiten=None, junit=None):
    """Der Befehl im Container zu `python3 -m unittest discover …`: derselbe Lauf ohne die Listentests. Nur für diese Form (der Aufrufer prüft sie).
    S-789: `parallel` (Ergebnis von `parallel_aus`) über 1 oder `default` verteilt die Testdateien im Container auf Prozesse; `zeiten` ({Datei: Sekunden}, die
    gemessene Laufzeit je Datei) sind nur das Gewicht der Verteilung. Bei 1 bleibt der Befehl der von vorher."""
    parallel = parallel_aus({"parallel": parallel})
    befehl = list(befehl)
    teile = [] if parallel == 1 else ["--prozesse", str(parallel), "--zeiten", json.dumps({k: round(float(v), 3) for k, v in sorted((zeiten or {}).items())})]
    if junit is not None:  # S-929 (a): ohne Ziel schreibt der Sammler keine JUnit (Tests im Container schreiben nie nach /ergebnis)
        teile += ["--junit", str(junit)]
    return [befehl[0], "-c", SAMMLER, *teile, *befehl[befehl.index("discover") + 1:]]


def teil_befehl(befehl, namen, junit=None):
    """S-793 k2: Teilmessung einer `unittest discover`-Suite im Container: derselbe Sammler, ohne Verteilung (ein Prozess), statt der Entdeckung die Namen
    (`prueflauf.unittest_namen`, `<modul>[.<Klasse>[.<methode>]]`). Tests der Mac-Liste lässt er auch hier aus; eine Auswahl, die eine Datei der Mac-Liste
    nennt, kommt gar nicht erst in den Container (`messlauf.container_teil`). Ohne Namen `Abgewiesen('auswahl_leer')`."""
    if not namen or not all(isinstance(n, str) and n for n in namen):
        raise Abgewiesen("auswahl_leer")
    return [*container_befehl(befehl, 1, junit=junit), "--namen", json.dumps(sorted(namen))]


def pytest_teil_befehl(befehl, auswahl):
    """S-793 k2: Teilmessung einer pytest-Suite im Container: `python3 -m pytest <auswahl> -q -rA` wie auf Main (`prueflauf.commit_pruefen`), dazu ohne
    Cache (der Quellstand ist nur lesbar). Ohne Auswahl `Abgewiesen('auswahl_leer')`."""
    if not auswahl or not all(isinstance(e, str) and e and not e.startswith("-") for e in auswahl):
        raise Abgewiesen("auswahl_leer")
    return [befehl[0], "-m", "pytest", *auswahl, "-q", "-rA", "-p", "no:cacheprovider"]


PROZESSE_ZEILE = re.compile(r"^prozesse: (\d+)$", re.MULTILINE)


def prozesszahl(ausgabe):
    """S-789 k4: die Prozesszahl, die der Sammler als letzte Zeile `prozesse: n` nennt (die letzte Zeile der Ausgabe gilt), sonst None."""
    treffer = PROZESSE_ZEILE.findall(ausgabe or "")
    return int(treffer[-1]) if treffer else None


def prozesse_gefordert(befehl):
    """Der Wert hinter `--prozesse` im Befehl des Sammlers (Text), sonst "1"."""
    befehl = list(befehl)
    return befehl[befehl.index("--prozesse") + 1] if "--prozesse" in befehl else "1"


def pids_grenze(befehl):
    """S-791: `--pids-limit` für den Befehl: PIDS_JE_PROZESS je geforderten Prozess, höchstens PIDS_MAX; `default` die Obergrenze, ein ungültiger Wert (der
    Sammler bricht dann mit `parallel_ungueltig` ab) die Grenze eines Prozesses. Nie ohne Grenze."""
    befehl = list(befehl)
    gefordert = str(befehl[befehl.index("--prozesse") + 1]) if "--prozesse" in befehl[:-1] else "1"
    if gefordert == "default":
        return PIDS_MAX
    zahl = int(gefordert) if re.fullmatch(r"[1-9][0-9]{0,3}", str(gefordert)) else 1
    return min(PIDS_JE_PROZESS * zahl, PIDS_MAX)


def prozesszahl_pruefen(befehl, exit_code, ausgabe):
    """None oder `prozesszahl_fehlt`: Ein Lauf, der mit mehr als einem Prozess gefordert war und Exit 0 meldet, nennt die genutzte Prozesszahl; sonst zählt er nie."""
    if exit_code == 0 and prozesse_gefordert(befehl) != "1" and prozesszahl(ausgabe) is None:
        return "prozesszahl_fehlt"
    return None


def prozesse_gemeldet(befehl, ausgabe):
    """S-789 k4: die genutzte Prozesszahl für die Meldung eines Laufs: die aus der Ausgabe, sonst 1 bei einem Lauf, der keine Verteilung forderte, sonst None."""
    zahl = prozesszahl(ausgabe)
    return zahl if zahl is not None else (1 if prozesse_gefordert(befehl) == "1" else None)


UEBERSPRUNGEN_ZEILE = re.compile(r"^uebersprungen: (.+?): ", re.MULTILINE)


def uebersprungene(ausgabe):
    """S-773: die Namen der übersprungenen Tests aus den Zeilen des Sammlers; nur Auskunft, ob abgewiesen wird, entscheidet die Zahl in der Meldung."""
    return sorted(set(UEBERSPRUNGEN_ZEILE.findall(ausgabe)))


class Abgewiesen(Exception):
    def __init__(self, grund, **daten):
        super().__init__(grund)
        self.grund, self.daten = grund, daten


def ausfuehrer_sha256():
    return hashlib.sha256(AUSFUEHRER.read_bytes()).hexdigest()


def isolationsprobe_sha256():
    return hashlib.sha256(ISOLATIONSPROBE.read_bytes()).hexdigest()


def isolation_pruefen(isolation):
    """S-795 (F-214:k1 b): None oder der Grund der Abweisung. `isolation_fehlt`: kein Feld, falsche Form, Probe gescheitert oder unvollständig;
    `skript_pruefsumme_falsch`: eine andere Probe als die im Repo; `isolation_offen`: die Probe hat ~/.ssh, laufzeit/ oder einen Socket der Laufzeit erreicht."""
    if not isinstance(isolation, dict):
        return "isolation_fehlt"
    erreicht = isolation.get("erreicht")
    if isolation.get("ergebnis") not in ("gesperrt", "offen") or not isinstance(erreicht, dict) or sorted(erreicht) != sorted(ISOLATION_ZIELE) \
            or not all(type(erreicht[z]) is int and erreicht[z] >= 0 for z in ISOLATION_ZIELE):
        return "isolation_fehlt"
    if isolation.get("probe_sha256") != isolationsprobe_sha256():
        return "skript_pruefsumme_falsch"
    if isolation["ergebnis"] != "gesperrt" or any(erreicht.values()):
        return "isolation_offen"
    return None


def messimage(modell, architektur=DOCKER_ARCHITEKTUR):
    """Der Eintrag `messimage` des Modells mit dem Pin der `architektur` als `digest`; ein Pin zählt nur in der Form sha256:<64 hex> (ein Tag allein zählt
    nicht). Ohne jeden Pin `messimage_ohne_digest`, ohne Pin für diese Architektur `architektur_ohne_pin`; nie gilt ersatzweise der Pin einer anderen."""
    eintrag = (modell or {}).get("messimage") or {}
    digests = eintrag.get("digests")
    pins = {a: str(d) for a, d in digests.items() if a in ARCHITEKTUREN and DIGEST.fullmatch(str(d or ""))} if isinstance(digests, dict) else {}
    if not pins:
        raise Abgewiesen("messimage_ohne_digest")
    architektur = str(architektur or "")
    if architektur not in pins:
        raise Abgewiesen("architektur_ohne_pin")
    return {**eintrag, "digest": pins[architektur], "architektur": architektur}


NAME = re.compile(r"coase-mess-[0-9a-f]{16}")


def aufruf(eintrag, quelle, ergebnis, befehl, zeitlimit_s, name=None):
    """Der einzige Weg zum Container-Aufruf: genau diese Eigenschaften, nichts aus der Umgebung. `quelle` (nur lesbar) und `ergebnis` liegen unter einem Ordner
    `coase-messraum` (in der VM nur dort eingehängt); TMP ist ein tmpfs im Container. `name` (coase-mess-<16 hex>) macht den Container ansprechbar: STOP,
    Ablösung und Zeitlimit beenden ihn mit `docker kill` (S-740, FR-273 B1)."""
    for ordner in (quelle, ergebnis):
        if MESSRAUM not in Path(ordner).parts:
            raise Abgewiesen("aufruf_unzulaessig", ordner=str(ordner))
    if name is not None and not NAME.fullmatch(name):
        raise Abgewiesen("aufruf_unzulaessig", detail="name")
    benannt = ["--name", name] if name else []
    # S-788 (U1): `--init` setzt ein Init als PID 1, das verwaiste Prozesse abräumt; sonst zählen Zombies auf die PID-Grenze.
    # S-791: die PID-Grenze nach der Prozesszahl des Befehls (`pids_grenze`), mit Obergrenze.
    return ["docker", "--context", KONTEXT, "run", "--rm", "--init", *benannt, "--pull", "never", "--network", "none", "--read-only",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", str(pids_grenze(befehl)), "--user", "65534:65534",
            "--tmpfs", "/tmp:rw,exec,nosuid,size=2g",  # S-773: ohne `exec` setzt docker noexec, Tests führen Skripte aus TMP aus
"-v", f"{quelle}:/src:ro", "-v", f"{ergebnis}:/ergebnis:rw", "--workdir", "/src",
            eintrag["digest"], json.dumps(list(befehl)), str(int(zeitlimit_s))]


def aufruf_pruefen(argv):
    """Gegenprobe auf einen fertigen Aufruf (Zustimmung und Bericht): ein Aufruf mit Netz, ohne `--read-only`, mit Home, Socket oder erweiterten Rechten wird abgewiesen."""
    text = " ".join(argv)

    def option(name):
        return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None

    if option("--network") != "none" or "--read-only" not in argv:
        raise Abgewiesen("aufruf_unzulaessig", detail="netz_oder_dateisystem")
    if "--privileged" in argv or "seccomp=unconfined" in text or "--cap-add" in argv or "--net" in argv or "--pid" in argv:
        raise Abgewiesen("aufruf_unzulaessig", detail="rechte")
    if any(muster in text.casefold() for muster in ("docker.sock", "/laufzeit", "/.ssh", "$home", "~/")):  # FR-308 B1: macOS unterscheidet keine Schreibweise
        raise Abgewiesen("aufruf_unzulaessig", detail="einhaengung")
    grenze = option("--pids-limit")  # S-791: immer gesetzt, ganze Zahl von 1 bis PIDS_MAX
    if argv.count("--pids-limit") != 1 or not re.fullmatch(r"[1-9][0-9]*", grenze or "") or int(grenze) > PIDS_MAX:
        raise Abgewiesen("aufruf_unzulaessig", detail="pids_limit")
    if "--name" in argv and not NAME.fullmatch(option("--name") or ""):
        raise Abgewiesen("aufruf_unzulaessig", detail="name")
    if not DIGEST.fullmatch(argv[-3] if len(argv) >= 3 else ""):
        raise Abgewiesen("aufruf_unzulaessig", detail="kein_digest")
    einhaengungen_pruefen(argv)


EINHAENGE_OPTIONEN = ("--mount", "--volume", "--volumes-from", "--device")  # S-795: nur `-v` in genau zwei Formen
EINHAENGE_ZIELE = (":/src:ro", ":/ergebnis:rw")
GESPERRTE_TEILE = ("laufzeit", ".ssh")
# S-795 (FR-302): Erlaubtliste der Optionen aus `aufruf()`. Ohne Wert; mit Wert, dabei None für einen geprüften freien Wert, sonst der feste Wert oder ein Präfix.
OPTIONEN_OHNE_WERT = ("--rm", "--init", "--read-only")
OPTIONEN_MIT_WERT = {"--name": None, "--pull": "never", "--network": "none", "--cap-drop": "ALL", "--security-opt": "no-new-privileges",
                     "--pids-limit": None, "--user": "65534:65534", "--tmpfs": "/tmp:", "--workdir": "/src", "-v": None}


def optionen_pruefen(argv):
    """S-795 (FR-302, k2): Der Aufruf hat genau die Form aus `aufruf()`: `docker [--context <KONTEXT>] run`, dann nur Optionen der Erlaubtliste, je als eigenes
    Token (nie `-v<pfad>`, nie zusammengezogene Kurzoptionen wie `-tv`, nie `--option=wert`), dann Digest, Befehl und Zeitlimit. Alles andere wird abgewiesen."""
    i = 1
    if argv[:1] != ["docker"]:
        raise Abgewiesen("aufruf_unzulaessig", detail="einhaengung")
    if argv[1:2] == ["--context"]:
        if argv[2:3] != [KONTEXT]:
            raise Abgewiesen("aufruf_unzulaessig", detail="einhaengung")
        i = 3
    if argv[i:i + 1] != ["run"]:
        raise Abgewiesen("aufruf_unzulaessig", detail="einhaengung")
    i += 1
    ende = len(argv) - 3
    while i < ende:
        teil = argv[i]
        if teil in OPTIONEN_OHNE_WERT:
            i += 1
            continue
        if teil not in OPTIONEN_MIT_WERT or i + 1 >= ende:
            raise Abgewiesen("aufruf_unzulaessig", detail="einhaengung", option=teil)
        soll, wert = OPTIONEN_MIT_WERT[teil], argv[i + 1]
        if soll is not None and not (wert.startswith(soll) if soll.endswith(":") else wert == soll):
            raise Abgewiesen("aufruf_unzulaessig", detail="option", option=teil)
        i += 2
    if i != ende:
        raise Abgewiesen("aufruf_unzulaessig", detail="einhaengung")


def einhaengungen_pruefen(argv):
    """S-795 (F-214:k1 und S-795 k2): Eingehängt werden genau ein Quellstand nach /src (nur lesbar) und ein Ergebnisordner nach /ergebnis (beschreibbar), beide mit
    absolutem Pfad. Abgewiesen wird jede andere Form (`--mount`, `--volume`, `--volumes-from`, `-v=`, `-v<pfad>`, `-tv`, jede Option außerhalb der Erlaubtliste,
    ein drittes `-v`) und jede Quelle, deren Pfad, wörtlich oder aufgelöst (Verweise), einen Teil `laufzeit` oder `.ssh` hat oder auf einen Socket zeigt; auch nur lesbar.
    FR-308: Die Teile werden ohne Rücksicht auf die Schreibweise verglichen (casefold; das Dateisystem von Main löst LAUFZEIT auf laufzeit/ auf), und jede Quelle
    muss wörtlich, normalisiert und aufgelöst unter einem Teil `coase-messraum` liegen wie in `aufruf()`; ein Elternordner von laufzeit/ (Firma, Home) fällt so ab.
    Grenzen (B3): realpath und stat laufen auf Main, für einen entfernten Messrechner also gegen den Pfad von Main; zwischen Prüfung und Einhängen liegt
    eine Lücke (TOCTOU). Beides trägt, weil die Quelle auf coase-messraum festgelegt ist und die VM nur diesen Ordner einhängt (AS-370)."""
    for teil in argv:
        if teil in EINHAENGE_OPTIONEN or any(teil.startswith(o + "=") for o in (*EINHAENGE_OPTIONEN, "-v")):
            raise Abgewiesen("aufruf_unzulaessig", detail="einhaengung")
    optionen_pruefen(argv)
    gesehen = []
    for i, teil in enumerate(argv):
        if teil != "-v":
            continue
        wert = argv[i + 1] if i + 1 < len(argv) else ""
        ziel = next((z for z in EINHAENGE_ZIELE if wert.endswith(z)), None)
        if ziel is None:
            raise Abgewiesen("aufruf_unzulaessig", detail="einhaengung")
        quelle = wert[: -len(ziel)]
        if not quelle.startswith("/"):
            raise Abgewiesen("aufruf_unzulaessig", detail="einhaengung")
        aufgeloest = os.path.realpath(quelle)
        for pfad in (quelle, os.path.normpath(quelle), aufgeloest):
            teile = [t.casefold() for t in Path(pfad).parts]
            if any(t in GESPERRTE_TEILE or t.endswith(".sock") for t in teile):
                raise Abgewiesen("aufruf_unzulaessig", detail="einhaengung_gesperrt", quelle=quelle)
            if MESSRAUM not in Path(pfad).parts:
                raise Abgewiesen("aufruf_unzulaessig", detail="einhaengung_ausserhalb_messraum", quelle=quelle)
        try:
            if stat.S_ISSOCK(os.stat(aufgeloest).st_mode):
                raise Abgewiesen("aufruf_unzulaessig", detail="einhaengung_gesperrt", quelle=quelle)
        except OSError:
            pass
        gesehen.append(ziel)
    if sorted(gesehen) != sorted(EINHAENGE_ZIELE):
        raise Abgewiesen("aufruf_unzulaessig", detail="einhaengung")


def meldung_pruefen(meldung, eintrag, gemessene_image_id):
    """Entscheidung 088, Punkt 2 und 4: angenommen (None) oder abgewiesen (Grund). `gemessene_image_id` hat der Host selbst am Image gemessen."""
    if not isinstance(meldung, dict) or not all(k in meldung for k in ("ausfuehrer_sha256", "netz", "schreibbar_ausserhalb", "uebersprungen", "exit")):
        return "meldung_unvollstaendig"
    if gemessene_image_id != eintrag.get("digest"):
        return "digest_abweichend"
    if meldung["ausfuehrer_sha256"] != ausfuehrer_sha256():  # das Skript steckt im Image (Digest) und im Repo; beide müssen dasselbe Skript sein
        return "skript_pruefsumme_falsch"
    if meldung["netz"] is not False:
        return "netz_gemeldet"
    if meldung["schreibbar_ausserhalb"] is not False:
        return "dateisystem_beschreibbar"
    grund = isolation_pruefen(meldung.get("isolation"))  # S-795: fehlt die Probe, zählt der Lauf nie
    if grund:
        return grund
    if meldung["uebersprungen"] != 0:
        return "uebersprungene_tests"
    return None


def _docker(argv, runner, **kw):
    return runner(argv, capture_output=True, text=True, stdin=subprocess.DEVNULL, **kw)


def image_id(runner=subprocess.run, eintrag=None):
    fertig = _docker(["docker", "--context", KONTEXT, "image", "inspect", "--format", "{{.Id}}", eintrag["digest"]], runner, timeout=60)
    return fertig.stdout.strip() if fertig.returncode == 0 else ""


def _wert(argv, runner):
    fertig = _docker(["docker", "--context", KONTEXT, *argv], runner, timeout=60)
    return fertig.stdout.strip() if fertig.returncode == 0 else ""


def image_architektur(runner, eintrag):
    return _wert(["image", "inspect", "--format", "{{.Architecture}}", eintrag["digest"]], runner)


def architektur_pruefen(eintrag, runner):
    """S-774: vor dem Start, am Host gemessen: Die Laufzeit hat die Architektur des Pins und das gepinnte Image auch. None oder der Grund der Abweisung."""
    maschine = _wert(["version", "--format", "{{.Server.Arch}}"], runner)
    if maschine and maschine != eintrag["architektur"]:
        return "architektur_abweichend"
    image = image_architektur(runner, eintrag) if maschine else ""
    if not image:  # Laufzeit nicht erreichbar oder Image nicht da: nichts zu vergleichen, also kein Lauf
        return "image_nicht_bereit"
    return None if image == eintrag["architektur"] else "architektur_abweichend"


TAKT_S = 0.2  # Abfragetakt wie `prueflauf._laufen`


def _lauf_mit_abbruch(argv, name, zeitlimit_s, abbruch, runner, popen, takt=TAKT_S):
    """S-740 (FR-273 B1): `docker run` als Popen im Abfragetakt. `abbruch()` liefert "stop", "abgeloest" oder nichts; bei Treffer und beim Zeitlimit
    (+120 s) beendet `docker kill <name>` den Container in der VM, nicht nur den CLI-Prozess. Liefert (returncode|None, grund)."""
    kind = popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    beginn = time.monotonic()
    grund = ""
    try:
        while True:
            try:
                return kind.wait(timeout=takt), ""
            except subprocess.TimeoutExpired:
                pass
            grund = abbruch() or ("zeitlimit" if time.monotonic() - beginn > zeitlimit_s + 120 else "")
            if grund:
                break
    finally:
        if kind.poll() is None:  # auch bei einer Ausnahme im Abfragetakt bleibt kein Container zurück
            _kill(name, runner)
            kind.kill()
            kind.wait()
    return None, grund


def _kill(name, runner):
    try:
        _docker(["docker", "--context", KONTEXT, "kill", name], runner, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass


def ausfuehren(modell, quelle, befehl, zeitlimit_s, runner=subprocess.run, ergebnis_ordner=None, abbruch=None, popen=subprocess.Popen, takt=TAKT_S):
    """Ein Messlauf im frischen Container. Liefert {ergebnis: gruen|rot|abgewiesen|abgebrochen, grund, ausgabe, ...}; `abgewiesen` zählt nie als Ergebnis (088, Punkt 2).
    `runner` ist die Naht für Tests (subprocess.run). Mit `abbruch` (S-740) läuft der benannte Container unter Aufsicht: STOP oder Ablösung beenden ihn
    (`abgebrochen`, Grund stop oder abgeloest, kein Ergebnis); das Zeitlimit endet als `fehler`/`zeitlimit`."""
    if not docker_auf_diesem_rechner():  # U12a: vor jedem Prozess, unabhängig von der Naht
        return {"ergebnis": "abgewiesen", "grund": KEIN_DOCKER, "ausgabe": ""}
    try:
        eintrag = messimage(modell)
    except Abgewiesen as fehler:
        return {"ergebnis": "abgewiesen", "grund": fehler.grund, "ausgabe": ""}
    grund = architektur_pruefen(eintrag, runner)
    if grund:
        return {"ergebnis": "abgewiesen", "grund": grund, "ausgabe": ""}
    with tempfile.TemporaryDirectory(prefix="coase-ergebnis-", dir=ergebnis_ordner) as ordner:
        name = "coase-mess-" + secrets.token_hex(8) if abbruch else None
        argv = aufruf(eintrag, quelle, ordner, befehl, zeitlimit_s, name)
        aufruf_pruefen(argv)
        if abbruch:
            code, abbruchgrund = _lauf_mit_abbruch(argv, name, zeitlimit_s, abbruch, runner, popen, takt)
            if abbruchgrund in ("stop", "abgeloest"):
                return {"ergebnis": "abgebrochen", "grund": abbruchgrund, "ausgabe": ""}
            if abbruchgrund:
                return {"ergebnis": "fehler", "grund": abbruchgrund, "ausgabe": ""}
            fertig = subprocess.CompletedProcess(argv, code)
        else:
            fertig = _docker(argv, runner, timeout=zeitlimit_s + 120)
        pfad = Path(ordner) / "meldung.json"
        try:
            meldung = json.loads(pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meldung = None
    gemessen = image_id(runner, eintrag)
    grund = meldung_pruefen(meldung, eintrag, gemessen)
    if grund:  # S-773: Die Ausgabe bleibt zur Ursachensuche, der Lauf zählt trotzdem nie als Ergebnis
        ausgabe = meldung.get("ausgabe_ende") if isinstance(meldung, dict) else ""
        ausgabe = ausgabe if isinstance(ausgabe, str) else ""
        abgewiesen = {"ergebnis": "abgewiesen", "grund": grund, "ausgabe": ausgabe, "image_digest": gemessen}
        if grund == "uebersprungene_tests":
            abgewiesen["uebersprungene"] = uebersprungene(ausgabe)
        return abgewiesen
    ausgabe = meldung.get("ausgabe_ende", "")
    if meldung.get("zeitlimit"):
        return {"ergebnis": "fehler", "grund": "zeitlimit", "ausgabe": ausgabe, "image_digest": gemessen}
    grund = prozesszahl_pruefen(befehl, meldung["exit"], ausgabe)  # S-789 k4: ohne genannte Prozesszahl zählt ein Lauf mit Verteilung nie
    if grund:
        return {"ergebnis": "abgewiesen", "grund": grund, "ausgabe": ausgabe, "image_digest": gemessen}
    return {"ergebnis": "gruen" if meldung["exit"] == 0 and fertig.returncode == 0 else "rot", "grund": "" if meldung["exit"] == 0 else f"exit {meldung['exit']}",
            "ausgabe": ausgabe, "image_digest": gemessen, "prozesse": prozesse_gemeldet(befehl, ausgabe), "uebersprungen": meldung["uebersprungen"]}


def rechner_aus_konfiguration():
    """S-807 (BF-428, fail-closed): die Kennung dieses Rechners aus `laufzeit/konfiguration.json` (Schlüssel `rechner`, auf Main `main`). Es gibt keinen
    Standard: Fehlt der Schlüssel (oder der Firmenordner), verweigert es `konfiguration_fehlt` (schluessel rechner); ein Wert, der kein nichtleerer Text ist,
    verweigert `konfiguration_ungueltig`. Nie gilt still ein Rechner, den es vielleicht nicht mehr gibt."""
    try:
        konfig = kern.konfiguration()
    except kern.Verweigert as fehler:
        if fehler.grund != "kein_coase_home":
            raise
        raise kern.Verweigert("konfiguration_fehlt", schluessel="rechner")
    if "rechner" not in konfig:
        raise kern.Verweigert("konfiguration_fehlt", schluessel="rechner")
    wert = konfig["rechner"]
    if not isinstance(wert, str) or not wert.strip():
        raise kern.Verweigert("konfiguration_ungueltig", schluessel="rechner", wert=str(wert))
    return wert.strip()


# O168 (OPL-168): `./firma rechner setzen <kennung>` und `./firma rechner zeigen`. Eine Liste erlaubter Rechner kennt die Plattform nicht: `messrechner` im
# Modell nennt nur entfernte Messrechner, nicht den Rechner, auf dem die Firma läuft (Mac `firmen-mac`, Main `main`). Geprüft wird darum das Format, dasselbe wie
# `--rechner` in `umzug/einrichten.sh`: Buchstaben, Ziffern, Punkt, Unterstrich und Bindestrich, vorn kein Satzzeichen. So kommt kein Pfad und kein Leerraum
# in Konfiguration, Messläufe und Kette.
RECHNER_FORM = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
RECHNER_DATEI = "laufzeit/konfiguration.json"  # nur für Antwort und Kette, nie ein Pfad dieses Rechners
KONFIGURATION_KEIN_OBJEKT = "konfiguration_kein_objekt"  # `./firma rechner setzen` endet damit mit Exit 3 (wie bis O168 `rechner_tun`)
SCHON_DA, GESETZT = "schon da", "gesetzt"


def _konfiguration_roh(pfad):
    """O168: laufzeit/konfiguration.json, wie sie in der Datei steht (ohne die Standardwerte, die `kern.konfiguration` dazumischt). Fehlt sie:
    `konfiguration_fehlt`; kein JSON: `konfiguration_unlesbar`; kein JSON-Objekt: `konfiguration_kein_objekt`. Liest nur."""
    try:
        with open(pfad, encoding="utf-8") as datei:
            daten = json.load(datei)
    except FileNotFoundError:
        raise kern.Verweigert("konfiguration_fehlt", datei=RECHNER_DATEI) from None
    except (OSError, ValueError):
        raise kern.Verweigert("konfiguration_unlesbar", datei=RECHNER_DATEI) from None
    if not isinstance(daten, dict):
        raise kern.Verweigert(KONFIGURATION_KEIN_OBJEKT, datei=RECHNER_DATEI)
    return daten


@contextlib.contextmanager
def rechner_schreiben(pfad, daten, kennung):
    """O168 (k1): der eine Schreibweg für den Schlüssel `rechner`, genau der von `rechner_tun` in `umzug/einrichten.sh` bis O168 (FR-313 B2): `daten` (das
    gelesene JSON-Objekt) mit `rechner` = `kennung`, als `json.dumps(…, indent=2, ensure_ascii=False)` plus Zeilenende in UTF-8, in eine temporäre Datei im
    selben Ordner (`mkstemp`, `.konfiguration-…tmp`), `fsync`, Rechte der alten Datei, dann `os.replace`. Bricht es ab, bleibt die alte Datei ganz und keine
    temporäre Datei zurück. Prüft keine Rechte: Aufrufer ist nur `rechner_setzen_mensch`.
    O168r (k3, fail-closed): ein Kontextmanager, nur mit `with`. Der Block läuft, wenn die temporäre Datei fertig ist, und vor `os.replace`; dort schreibt
    der Aufrufer den Nachweis. Wirft der Block (der Nachweis scheitert), ersetzt nichts die Datei und die temporäre Datei fällt: keine Änderung ohne Nachweis."""
    pfad = str(pfad)
    daten["rechner"] = kennung
    modus = os.stat(pfad).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(pfad), prefix=".konfiguration-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as datei:
            datei.write(json.dumps(daten, indent=2, ensure_ascii=False) + "\n")
            datei.flush()
            os.fsync(datei.fileno())
        os.chmod(tmp, modus)
        yield tmp
        os.replace(tmp, pfad)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


@kern.antwortet
def rechner_setzen_mensch(mensch, kennung):
    """O168 (k1, k2): `./firma rechner setzen <kennung> --mensch gruender`. Nur der Gründer im eigenen Terminal (`handlung_weg.nur_gruender_terminal`, dann
    `kern.mensch_pruefen`): kein Agent, keine Sitzung, kein Weg des Architekten mit Wort im Chat oder Dauerauftrag (Vollmacht: siehe O168r), kein Aufruf ohne
    Terminal. STOP hält es nicht auf: Beim Einspielen steht die Firma unter STOP, bevor der Takt läuft (`umzug/einrichten.sh`, C3 nach C5).
    Danach: Kennung im Format `RECHNER_FORM` (`rechner_ungueltig`), Datei lesbar und ein JSON-Objekt (`konfiguration_fehlt`, `konfiguration_unlesbar`,
    `konfiguration_kein_objekt`; die CLI endet bei Letzterem mit Exit 3). Steht der Wert schon so da: `schon da`, nichts geschrieben, keine Zeile in der Kette.
    Sonst `rechner_schreiben` und die Zeile `container_lauf.rechner_setzen` {rechner, vorher, datei}. Checked by: tests/test_s807_rechner.py (O168…).
    O168r (k1): Auf dem Weg `--als architekt --vollmacht` gilt das bestehende Muster der Vollmacht (wie `dauerauftrag._nur_gruender`): `vollmacht.zeile_pruefen`
    lässt nur eine wirksame Zeile von E-16 durch (`vollmacht.WIRKSAM`, Block `vollmacht_architekt`, kein Widerruf). `rechner.setzen` hat keine Zeile, also
    verweigert es heute immer `nur_gruender_terminal` (mit `vollmacht`); jeder andere Weg bleibt bei `nur_gruender_terminal`.
    O168r (k3, fail-closed): Vor dem `os.replace` steht die Zeile `container_lauf.rechner_setzen_vorab` {rechner, vorher, datei} in der Kette; scheitert sie,
    bleibt die Datei, wie sie war. Nach dem Ersetzen folgt die Abschlusszeile `container_lauf.rechner_setzen` mit denselben Daten.
    O168s (k1): Der Weg der Vollmacht ist `dauerauftrag._nur_gruender`: zusätzlich nur `mensch == 'gruender'` (sonst `nur_gruender`), auch auf wirksamer Zeile.
    O168s (k2): Scheitert die Abschlusszeile (oder sonst etwas nach dem Ersetzen), stellt `_konfiguration_zurueck` den alten Inhalt wieder her, dann REFUSED.
    Nie ist der Wert geschrieben und das Verb meldet REFUSED."""
    import handlung_weg  # spät, wie in `sicherung.umzug_sichern`
    import vollmacht  # spät: vollmacht braucht handlung_weg und bus
    if vollmacht.auftrag() is not None:
        import dauerauftrag  # spät: dauerauftrag braucht vollmacht, handlung_weg und sicherung
        # O168s (k1): genau `dauerauftrag._nur_gruender`: wirksame Zeile (`vollmacht.zeile_pruefen`), `kern.mensch_pruefen`, dann nur `mensch == 'gruender'`
        akteur = dauerauftrag._nur_gruender(mensch, "rechner.setzen")
    else:
        handlung_weg.nur_gruender_terminal(mensch, "rechner.setzen")
        akteur = kern.mensch_pruefen(mensch)
    if not isinstance(kennung, str) or not RECHNER_FORM.fullmatch(kennung):
        raise kern.Verweigert("rechner_ungueltig", erwartet="Buchstaben, Ziffern, Punkt, Unterstrich und Bindestrich, vorn ein Buchstabe oder eine Ziffer")
    pfad = kern.konfiguration_pfad()
    daten = _konfiguration_roh(pfad)
    vorher = daten.get("rechner")
    if vorher == kennung:
        return {"rechner": kennung, "ergebnis": SCHON_DA}
    alt = vorher if isinstance(vorher, str) and RECHNER_FORM.fullmatch(vorher) else ("" if vorher is None else "ungueltig")
    kette = {"rechner": kennung, "vorher": alt, "datei": RECHNER_DATEI}
    inhalt_vorher, modus_vorher = Path(pfad).read_bytes(), os.stat(pfad).st_mode & 0o777  # O168s (k2): für die Wiederherstellung
    with rechner_schreiben(pfad, daten, kennung):
        kern.nachweis("container_lauf.rechner_setzen_vorab", kette, akteur=akteur)
    try:
        kern.nachweis("container_lauf.rechner_setzen", kette, akteur=akteur)
    except BaseException:
        # O168s (k2, Variante Wiederherstellen): Nie ist der Wert geschrieben und das Verb meldet REFUSED. Scheitert etwas nach dem Ersetzen, steht erst der
        # alte Inhalt wieder da (byteidentisch, Rechte wie vorher, atomar), dann erst geht der Fehler an `kern.antwortet` (REFUSED interner_fehler:…).
        _konfiguration_zurueck(pfad, inhalt_vorher, modus_vorher)
        raise
    return {"rechner": kennung, "ergebnis": GESETZT}


def _konfiguration_zurueck(pfad, inhalt, modus):
    """O168s (k2): legt `inhalt` (die Bytes der Datei vor dem Setzen) mit den Rechten `modus` wieder unter `pfad` ab: temporäre Datei im selben Ordner
    (`mkstemp`, `.konfiguration-…tmp`), `fsync`, `chmod`, dann `os.replace`. Bricht es ab, fällt die temporäre Datei; der Fehler geht weiter (OFFEN O168s-1)."""
    pfad = str(pfad)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(pfad), prefix=".konfiguration-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as datei:
            datei.write(inhalt)
            datei.flush()
            os.fsync(datei.fileno())
        os.chmod(tmp, modus)
        os.replace(tmp, pfad)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


@kern.antwortet
def rechner_zeigen():
    """O168 (k3): `./firma rechner zeigen`, liest nur, für jeden. DECIDED {rechner: <Wert, wie er in der Datei steht>}. Fehlt der Schlüssel (oder die Datei):
    REFUSED `konfiguration_fehlt:rechner`; kein nichtleerer Text: `konfiguration_ungueltig:rechner` (wie `rechner_aus_konfiguration`, ohne den Wert zu nennen);
    Datei kein JSON oder kein JSON-Objekt: `konfiguration_unlesbar`, `konfiguration_kein_objekt`. Schreibt bei Erfolg nichts."""
    try:
        daten = _konfiguration_roh(kern.konfiguration_pfad())
    except kern.Verweigert as fehler:
        if fehler.grund != "konfiguration_fehlt":
            raise
        raise kern.Verweigert("konfiguration_fehlt:rechner", schluessel="rechner") from None
    if "rechner" not in daten:
        raise kern.Verweigert("konfiguration_fehlt:rechner", schluessel="rechner")
    wert = daten["rechner"]
    if not isinstance(wert, str) or not wert.strip():
        raise kern.Verweigert("konfiguration_ungueltig:rechner", schluessel="rechner")
    return {"rechner": wert}


def __getattr__(name):
    """S-740/S-807: `container_lauf.RECHNER` wird bei jedem Zugriff aus der Konfiguration gelesen (nicht beim Import), damit ein fehlender Schlüssel dort
    verweigert, wo gewertet oder gebucht wird, und nicht jeden Import bricht."""
    if name == "RECHNER":
        return rechner_aus_konfiguration()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")



RUECKMELDUNG_FELDER = ("commit", "image_digest", "rechner", "gestartet", "gewartet_ms")
ABGEWIESEN_RUECKMELDUNG = ("rueckmeldung_feld_fehlt", "commit_abweichend", "digest_abweichend", "rechner_unbekannt")


def rueckmeldung_pruefen(rueckmeldung, commit, digest):
    """S-740: die Rückmeldung eines Container-Laufs gegen die Anforderung. Angenommen (None) oder abgewiesen (Grund): ein fehlendes oder falsch geformtes Feld,
    ein anderer Commit als der angeforderte, ein anderer Image-Digest als der im Modell oder ein fremder Rechner. Abgewiesen zählt nie als Ergebnis."""
    if not isinstance(rueckmeldung, dict) or any(f not in rueckmeldung for f in RUECKMELDUNG_FELDER):
        return "rueckmeldung_feld_fehlt"
    ms = rueckmeldung["gewartet_ms"]
    if not rueckmeldung["gestartet"] or not isinstance(ms, int) or isinstance(ms, bool) or ms < 0:
        return "rueckmeldung_feld_fehlt"
    if rueckmeldung["commit"] != commit:
        return "commit_abweichend"
    if rueckmeldung["image_digest"] != digest:
        return "digest_abweichend"
    if rueckmeldung["rechner"] != rechner_aus_konfiguration():
        return "rechner_unbekannt"
    return None


def befehl_fuer(modell, befehl, pruefung=None, rechner=None):
    """S-789: `container_befehl` mit der Einstellung `parallel` aus dem Modell: für den Container von Main aus `messimage`, für einen entfernten Rechner
    (`rechner` = seine Kennung) aus seinem Eintrag in `messrechner`. `pruefung` ist die Definition der Prüfung (Kennung `id`): Ihre gemessenen Laufzeiten aus
    `parallel_suite` gewichten die Verteilung. Ungültig: `Abgewiesen('parallel_ungueltig')`."""
    if rechner is None:
        eintrag = (modell or {}).get("messimage")
    else:
        eintrag = next((e for e in (modell or {}).get("messrechner") or [] if isinstance(e, dict) and e.get("kennung") == rechner), None)
    parallel = parallel_aus(eintrag)
    zeiten = {}
    if parallel != 1 and isinstance(pruefung, dict) and pruefung.get("id"):
        zeiten = parallel_suite._zeiten_lesen(parallel_suite.zeiten_pfad(pruefung["id"]))
    return container_befehl(befehl, parallel, zeiten, junit=JUNIT_ZIEL)  # S-929 (a): nur der echte Lauf nennt das Ziel


def messen(modell, commit, befehl, zeitlimit_s, exportieren, belegen, beginn=None, runner=subprocess.run, raum=None, jetzt=None, abbruch=None, popen=subprocess.Popen, takt=TAKT_S):
    """S-740: ein Messlauf im frischen Container, angebunden an `messlauf.ausfuehren`. `exportieren(ziel)` legt den Quellstand des Commits unter `ziel` ab,
    `belegen` ist `kernbudget.belegen` (ein Prozess, seriell: Wartezeit und Start stehen in der Rückmeldung), `beginn(gewartet_ms, gestartet)` meldet den echten
    Start; liefert es False (der Lauf gilt nicht mehr), startet kein Container und das Ergebnis ist `fehler`/`abgeloest`. Liefert wie `ausfuehren` {ergebnis, grund, ausgabe} und dazu `rueckmeldung` {commit, image_digest, rechner, gestartet, gewartet_ms}; ohne gültigen
    Digest im Modell `abgewiesen`/`messimage_ohne_digest` ohne Lauf (der Aufrufer fällt dann auf den Main-Lauf zurück)."""
    if not docker_auf_diesem_rechner():  # U12a: kein Messraum, kein Export, kein Kern-Budget, kein Prozess
        return {"ergebnis": "abgewiesen", "grund": KEIN_DOCKER, "ausgabe": ""}
    try:
        eintrag = messimage(modell)
    except Abgewiesen as fehler:
        return {"ergebnis": "abgewiesen", "grund": fehler.grund, "ausgabe": ""}
    wurzel = Path(raum) if raum else Path.home() / MESSRAUM
    wurzel.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="coase-quelle-", dir=wurzel) as ordner:
        quelle = Path(ordner) / "baum"
        exportieren(quelle)
        with belegen(1) as gewartet:
            gestartet = (jetzt or _jetzt)()
            if beginn and beginn(int(gewartet * 1000), gestartet) is False:  # abgelöst oder STOP im Warten: es startet kein Container
                return {"ergebnis": "fehler", "grund": "abgeloest", "ausgabe": ""}
            ergebnis = ausfuehren(modell, quelle, befehl, zeitlimit_s, runner=runner, ergebnis_ordner=wurzel, abbruch=abbruch, popen=popen, takt=takt)
    if ergebnis["ergebnis"] == "abgebrochen":  # STOP oder Ablösung im Lauf: der Container ist beendet, es gibt kein Ergebnis und keine Rückmeldung
        return ergebnis
    rueckmeldung = {"commit": commit, "image_digest": ergebnis.get("image_digest", eintrag["digest"]), "rechner": rechner_aus_konfiguration(), "gestartet": gestartet,
                    "gewartet_ms": int(gewartet * 1000)}
    return {**ergebnis, "rueckmeldung": rueckmeldung}


def _jetzt():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def netzprobe(modell, quelle, runner=subprocess.run, ergebnis_ordner=None):
    """Container-Netz-Testfall (S-739 k1): die Netzprobe als Prüfbefehl im Mess-Image, über denselben Weg wie jeder Messlauf (`ausfuehren`, also `aufruf`,
    `aufruf_pruefen`, `meldung_pruefen`). Grün nur, wenn die Verbindung nach außen und zum Host scheitert und die Meldung netz false, schreibbar_ausserhalb
    false und 0 übersprungen zeigt."""
    return ausfuehren(modell, quelle, NETZPROBE, NETZPROBE_ZEITLIMIT_S, runner=runner, ergebnis_ordner=ergebnis_ordner)
