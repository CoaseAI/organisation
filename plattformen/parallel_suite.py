"""Parallele Suite (Z-38 A-k25): Verteilung und Zusammenführung (S-425, T-101), Isolation und Phasen (S-426, T-102, T-103).

Nennt eine Prüfung in model/platforms.yaml `prozesse` über 1, verteilt die Plattform ihre Testdateien nach gemessener Laufzeit (längste zuerst, jeweils an den
bisher leichtesten Prozess) auf so viele parallele Prozesse. Jeder Prozess läuft wie ein serieller Lauf in der Sandbox (`prueflauf._laufen`) mit eigenem Export
des Commits, eigenem HOME, TMPDIR und COASE_HOME (unter seinem TMPDIR). Die Ergebnisse werden zu einer Ausgabe mit einer gemeinsamen Summe in der Form von
unittest zusammengeführt, die `unittest_summe` und `unittest_befund` unverändert lesen. Ein roter oder gescheiterter Prozess macht das Gesamtergebnis rot oder
`fehler`; fehlt einem Prozess die Summe, gibt es keine gemeinsame, also nie Grün.

Kennzeichnung: Eine Testdatei mit der Zeile `PARALLEL = "seriell"` oder `PARALLEL = "zuletzt"` am Zeilenanfang läuft nicht in den parallelen Prozessen. Die
Phasen laufen nacheinander: erst die parallelen Prozesse, dann ein eigener Prozess für `seriell` (nichts läuft neben ihm), dann ein eigener Prozess für
`zuletzt` (Dateien, die sehen müssen, was alle anderen beobachtet haben: Abdeckung, `test_zz_*`). Ein anderer Wert ist `fehler`, nie stilles Weglassen.

Übergabe: Hat das Testmodul `hilfe` die Funktionen `beobachtungen_ausgeben()` (Rückgabe für JSON) und `beobachtungen_laden(daten)`, schreibt jeder Prozess
seine Beobachtungen, und der Prozess `zuletzt` lädt die aller vorherigen vor seinen Tests. Fehlt einem grünen Prozess die Übergabedatei, ist er rot
(`uebergabe_fehlt`). Die Plattform liest jede Datei aus dem TMPDIR eines Prozesses ohne Links, auch nicht im Ordner davor (FR-181, Hinweis 2).

Plätze im Kern-Budget (S-1718): Jeder Testprozess startet einzeln, sobald ein Platz für ihn frei ist; die Verteilung der Dateien auf die Prozesse steht vorher
fest und hängt nicht davon ab. `seriell` und `zuletzt` beginnen erst, wenn alle Prozesse der Phase davor beendet sind; neben ihnen dürfen wie bisher andere
Läufe der Firma rechnen.

Zeitlimit: Es gilt als Laufzeit über alle Phasen, ohne das Warten auf Plätze: Musste ein Prozess einer Phase warten, zählt die Phase so lange wie ihr längster
Prozess. Eine spätere Phase bekommt nur den Rest; ist keiner da, startet sie nicht, das Ergebnis ist `fehler`
(`zeitlimit`), und die Ausgabe nennt die nicht gelaufenen Dateien.

JUnit: unittest erzeugt keine Berichte, deshalb schreibt der Läufer je Prozess einen. Die Plattform führt sie zusammen: Die Zahlen müssen zur Summe des
Prozesses passen (`junit_abweichung`, `junit_fehlt`, nie grün), die Namen der roten und jeder übersprungene Test mit Grund stehen vor der gemeinsamen Summe,
auch wenn die Ausgabe eines Prozesses gekürzt ist.

Die Laufzeit je Datei misst jeder Prozess selbst und legt sie unter COASE_HOME/laufzeit/suitenzeiten/<prüfung>.json ab. Sie kommt aus Code des Commits und
ist nur ein Gewicht für die nächste Verteilung: Sie ändert nie, welche Tests laufen, und nie das Ergebnis.

Seriell bleibt eine Prüfung mit einer Prozesszahl 1 (`prozesse`), mit weniger als zwei Testdateien oder mit passenden Testdateien in Unterordnern (die fände
nur `discover`).

U14c (Pflicht-Suiten parallel, Antwort des Architekten 11.12.): Die Prozesszahl einer Prüfung ist `prozesse` (Festwert, 1 bis PROZESSE_MAX), sonst nur für
die Pflicht-Suiten (Kennung beginnt mit STANDARD_PRAEFIX `org-`) unter linux und wsl die Zahl der Kerne (`os.cpu_count`), gedeckelt auf `prozesse_max` des
Modells und auf das Kern-Budget (`kern_budget`, sonst Kerne minus 2 wie `kernbudget.standard`; ab einem Budget von 8 auf das Budget minus 2, S-1323);
jede andere Prüfung ohne Festwert, unter macos und bei
unbekannter Betriebsart, ohne gültiges `prozesse_max` und bei einem Befehl, den `discover_teile` nicht verteilen kann, 1 (`prozesse`). Auf dem Mac bleiben
also die Festwerte (Speicher, Export).
Erkennung (k3): Vor jedem Lauf zerlegt ein eigener Prozess in der Sandbox (ERKENNUNG, eigener Export, Zeit zählt zum Zeitlimit) jede Testdatei ohne
Kennzeichnung als Text (`ast`, nichts wird ausgeführt; im Plattformprozess läuft dabei kein `ast.parse` über Code des Commits) und legt sie in die serielle
Restgruppe, wenn sie einen festen Port öffnet (`bind`, `create_server`, Server-Klassen mit einer Zahl im Adresstupel), einen abstrakten Unix-Socket nutzt
(`bind`/`connect` auf "\\0…") oder einen festen Pfad außerhalb ihres eigenen TMPDIR und HOME anfasst (Text auf KONFLIKT_PFADE als Pfad von `open`, `mkdir`,
`Path("…").write_text` …, auch `Path("/tmp") / "x"` und `os.path.join("/tmp", "x")`); der Grund steht als `erkannt: …` in der Ausgabe. Eine Datei, die
sich nicht zerlegen lässt, läuft ebenso seriell (`nicht analysierbar`). Die Plattform liest das Ergebnis wie jede Datei aus dem TMPDIR (`erkennung_lesen`);
rot oder ungültig heißt seriell (None), `fehler` (etwa `zeitlimit`) ist das Ergebnis. Grenze: eine Heuristik; was sie nicht sieht (Port oder Pfad aus einer
Variablen, eine Sperre in einem Hilfsmodul), kennzeichnet die Datei selbst mit `PARALLEL = "seriell"  # Grund` (OFFEN.md, U14c-4).
Uhr (k7): Liste und Erkennung zählen mit ihrer Laufzeit in der Sandbox zum Zeitlimit, ihre Exporte nicht (wie beim seriellen Lauf); die erste Phase hat
den Rest.
Sammler: Liegt im Startordner genau eine passende Datei und trägt sie die Zeile `SAMMLER = "module"` am Zeilenanfang (gelesen wird nur Text), ist sie ein
Sammler wie plattformen/linux_voll/linux_voll_lauf.py. Ein eigener Prozess in der Sandbox ruft dann `module_liste(loader)` auf (LISTE, eigener Export) und legt
die Testdateien relativ zur Wurzel des Commits in seinem TMPDIR ab (`module_lesen`); verteilt wird je Datei, und jeder Prozess lädt seinen Teil mit
`teile_laden(loader, dateien)` (LAEUFER_SAMMLER). Ist die Liste rot oder ungültig oder kürzer als zwei, läuft die Prüfung seriell (der serielle Lauf ist der
Maßstab und findet denselben Fehler); endet die Liste als `fehler` (etwa `zeitlimit`), ist das Ergebnis dieser `fehler`. Liste und Erkennung zählen zur
Wanduhrzeit, auch im seriellen Rückfall: `prueflauf._einzeln` gibt ihm nur den Rest des Zeitlimits ohne die Exporte, im selben Kern-Budget und ohne zweiten
Beginn.
Serielle Restgruppe: Die Gründe hinter `PARALLEL = "seriell"` oder `"zuletzt"` (Kommentar nach `#`) stehen je Datei in der Ausgabe (`Grund: …`).
Grenze: Die Liste kommt aus dem Commit wie der Sammler selbst (OFFEN.md, U14a-2); Gegenmittel bleibt der Abgleich der Testzahl.

Grenze: Übergabe, JUnit-Bericht und Laufzeit schreibt Code des Commits, wie die Ausgabe eines seriellen Laufs auch (OFFEN.md, e052-20).

U17n (Befund Main 14.12., S-801 Runde 6; Gruenders Wunsch seit 10.12.: mehrere Prozesse parallel): Eine Pflicht-Suite mit Linux-Einstufung (U13bb, U13bd,
U13bf) läuft unter linux und wsl verteilt, mit der Prozesszahl aus `prozesse()`. `prueflauf._einzeln` übergibt dafür den Umfang des Firmenstands
(`einstufung`: {kennung, start, top, muster, dateien, tests}, `prueflauf.einstufung_umfang`). Start und Muster kommen dann aus dem Umfang, nicht aus dem
Befehl des Commits. Eine ausgeschlossene Datei (`dateien`, Pfad relativ zur Wurzel) wird nicht verteilt. Die Verteilung lässt damit nichts weg, was der
serielle Läufer liefe, denn gleiche Pfade im Startordner haben denselben `ort`. Jeder Prozess bekommt EINSTUFUNG_DATEI neben seinen Baum und startet
LAEUFER_EINSTUFUNG. Der Läufer prüft wie `prueflauf.EINSTUFUNG_LAEUFER` vor jedem Import Kennung und Links (U13bf: ein ausgeschlossener Pfad, der im Commit
ein Link ist oder unter einem liegt, macht ihn rot). Danach sammelt er nur seine Dateien mit denselben Ausschlüssen (`ort`, `tests`) und schreibt wie LAEUFER
Zeiten, Übergabe und JUnit. Die zusammengeführte Ausgabe trägt die Zeile `Linux-Einstufung <Kennung> (Firmenstand): …` vor der gemeinsamen Summe. Liefern
alle Prozesse zusammen keinen Test, ist der Lauf rot (`keine_tests`), wie seriell. Mit weniger als zwei verteilbaren Dateien oder einer Datei im Unterordner
gilt None, dann läuft `prueflauf` den seriellen Läufer der Einstufung. Ohne `einstufung`, also unter macos, bei unbekannter Betriebsart und bei jeder
anderen Prüfung, bleibt alles wie vorher.
"""
import ast
import fnmatch
import inspect
import json
import math
import os
import re
import stat
import statistics
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import kern
import kernbudget

PROZESSE_MAX = 32  # U14c (Antwort des Architekten 11.12., 3): Obergrenze im Code, gleich LR22; `prozesse_max` im Modell liegt darunter oder darauf
BETRIEBSARTEN_STANDARD = ("linux", "wsl")  # U14c: nur hier gilt ohne Festwert der Standard os.cpu_count
STANDARD_PRAEFIX = "org-"  # U14c (Nachbesserung 11.12.): der Standard gilt nur für die Pflicht-Suiten (org-*, org-linux*), jede andere Prüfung behält ihren Wert
# U14c (k3): Erkennung von Dateien, die nicht neben anderen laufen können. Ein fester Pfad hier ist einer außerhalb des eigenen TMPDIR und HOME des Prozesses.
KONFLIKT_PFADE = ("/tmp/", "/var/tmp/", "/dev/shm/", "/run/")
KONFLIKT_PORT_AUFRUFE = frozenset({"bind", "create_server", "HTTPServer", "ThreadingHTTPServer", "TCPServer", "ThreadingTCPServer", "UDPServer",
                                   "ThreadingUDPServer"})
KONFLIKT_PFAD_AUFRUFE = frozenset({"open", "mkdir", "makedirs", "rmtree", "remove", "unlink", "rmdir", "rename", "replace", "connect", "symlink", "symlink_to",
                                   "mkfifo", "bind", "copy", "copyfile", "copytree", "move", "chdir", "write_text", "write_bytes", "touch"})
KONFLIKT_PFAD_KLASSEN = frozenset({"Path", "PurePath", "PosixPath"})  # `Path("/tmp/x").mkdir()`: der Pfad steht am Empfänger; `Path(...)` allein fasst nichts an
KONFLIKT_SOCKET_AUFRUFE = frozenset({"bind", "connect"})  # U14c (Runde 1, low): ein abstrakter Unix-Socket ("\0name") gilt für den ganzen Rechner
KONFLIKTE_MAX = 5  # Gründe je Datei in der Ausgabe
ERKENNUNG_NAME = "erkennung.json"  # U14c (Runde 1, medium): das Ergebnis der Erkennung, im TMPDIR ihres Prozesses
ERKENNUNG_BYTES_MAX = 16 * 1024 * 1024
MODULE_NAME = "module.json"  # U14c: die Liste des Sammlers, im TMPDIR seines Prozesses
MODULE_MAX = 20000
MODULE_BYTES_MAX = 4 * 1024 * 1024
ZEITEN_BYTES_MAX = 1024 * 1024
ZEIT_MAX_S = 3600.0
UEBERGABE_BYTES_MAX = 16 * 1024 * 1024
JUNIT_BYTES_MAX = 8 * 1024 * 1024
JUNIT_GESAMT_MAX = 20_000_000  # S-849: wie `prueflauf.JUNIT_MAX`
KENNZEICHEN_BYTES_MAX = 4 * 1024 * 1024
AUSGABE_RESERVE = 1024 * 1024  # Platz für Namen und gemeinsame Summe unter der Lesegrenze von `unittest_befund`
NAMEN_BYTES_MAX = AUSGABE_RESERVE // 2
NAME_LAENGE_MAX = 400
ZEITEN_NAME = "suitenzeiten.json"  # im TMPDIR des Prozesses, wie die beiden folgenden
UEBERGABE_NAME = "uebergabe.json"
JUNIT_NAME = "junit.xml"
EINGANG_NAME = "uebergabe-ein.json"  # im Platz des Prozesses `zuletzt`, von der Plattform geschrieben
SERIELL, ZULETZT = "seriell", "zuletzt"
NAHT_FELDER = ("pruefen", "beginn", "nachgewartet")  # RS-03n: Felder der Abbruch-Naht `prueflauf.ABBRUCH`, die `_gleichzeitig` an jeden Faden weitergibt
_KENNZEICHEN = re.compile(r"^PARALLEL[ \t]*=(.*)$", re.MULTILINE)
_WERT = re.compile(r"""[ \t]*(["'])(seriell|zuletzt)\1[ \t]*(#.*)?\r?""")
_SAMMLER = re.compile(r"""^SAMMLER[ \t]*=[ \t]*(["'])module\1[ \t]*(#[^\n]*)?\r?$""", re.MULTILINE)  # U14c
_MODUL_TEIL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,63}")  # U14c: ein Glied eines Pfads der Liste, ohne `..` und ohne versteckte Teile
MODUL_TIEFE_MAX = 8
_SUMME = re.compile(r"Ran (\d+) tests? in ")
_ZAHL = re.compile(r"(failures|errors|skipped|expected failures|unexpected successes)=(\d+)")
_ARTEN = ("failures", "errors", "skipped", "expected failures", "unexpected successes")

# Läuft im Prozess der Sandbox: dieselben Dateien, wie `discover` sie lädt, in Namensfolge, mit einer Summe von unittest, der Zeit je Datei, der Übergabe und
# dem JUnit-Bericht. Über `-c`, weil die Sandbox den Ordner der Plattform nicht lesen darf.
LAEUFER = """\
import json, os, re, sys, time, unittest
import xml.etree.ElementTree as ET
start, eingang, dateien = sys.argv[1], sys.argv[2], sys.argv[3:]
sys.argv = ["python3 -m unittest"]
tmp = os.environ["TMPDIR"]
os.environ["COASE_HOME"] = os.path.join(tmp, "coase_home")  # je Prozess ein eigenes
os.makedirs(os.environ["COASE_HOME"], exist_ok=True)
zeiten = {}

class Datei(unittest.TestSuite):
    def __init__(self, name, tests):
        super().__init__([tests])
        self.name = name

    def run(self, result, debug=False):
        beginn = time.monotonic()
        try:
            return super().run(result, debug)
        finally:
            zeiten[self.name] = time.monotonic() - beginn

def ablegen(name, text):
    with open(os.path.join(tmp, name), "w", encoding="utf-8", errors="replace") as f:
        f.write(text)

lader = unittest.TestLoader()
alle = unittest.TestSuite(Datei(d, lader.discover(start, pattern=d, top_level_dir=start)) for d in sorted(dateien))
hilfe = sys.modules.get("hilfe")
if eingang != "-":
    with open(eingang, encoding="utf-8") as f:
        vorher = [v for v in json.load(f) if v is not None]
    if vorher:
        import hilfe
        for daten in vorher:
            hilfe.beobachtungen_laden(daten)
gelaufen = []

def kennung(test):
    return getattr(test, "test_case", test).id()

class Spur(unittest.TextTestResult):
    def startTest(self, test):
        gelaufen.append(kennung(test))
        super().startTest(test)

ergebnis = unittest.TextTestRunner(warnings=None if sys.warnoptions else "default", resultclass=Spur).run(alle)
try:
    ablegen(ZEITEN_NAME, json.dumps(zeiten))
except OSError:
    pass
hilfe = sys.modules.get("hilfe")
ablegen(UEBERGABE_NAME, json.dumps({"daten": hilfe.beobachtungen_ausgeben() if hasattr(hilfe, "beobachtungen_ausgeben") else None}))

def rein(text):
    return re.sub("[^ -~\\u00a0-\\ud7ff\\ue000-\\ufffd]+", " ", str(text))[:400]

bericht = ET.Element("testsuite", tests=str(ergebnis.testsRun), errors=str(len(ergebnis.errors)), failures=str(len(ergebnis.failures)), skipped=str(len(ergebnis.skipped)))  # S-1045
schlecht = set()
for art, eintraege in (("failure", ergebnis.failures), ("error", ergebnis.errors), ("skipped", ergebnis.skipped)):
    for test, grund in eintraege:
        schlecht.add(kennung(test))
        fall = ET.SubElement(bericht, "testcase", name=rein(test), id=rein(kennung(test)))
        ET.SubElement(fall, art, message=rein(grund) if art == "skipped" else "")
for k in gelaufen:  # S-849: auch jeder bestandene Test steht mit seiner Kennung in der XML, nie als Auffüllung
    if k not in schlecht:
        ET.SubElement(bericht, "testcase", name=rein(k), id=rein(k))
ablegen(JUNIT_NAME, ET.tostring(bericht, encoding="unicode"))
sys.exit(0 if ergebnis.wasSuccessful() else 1)
""".replace("ZEITEN_NAME", repr(ZEITEN_NAME)).replace("UEBERGABE_NAME", repr(UEBERGABE_NAME)).replace("JUNIT_NAME", repr(JUNIT_NAME))

# U14c: Mit einem Sammler (`SAMMLER = "module"`) lädt jeder Prozess statt der Dateien des Startordners seinen Teil über `teile_laden`. Das erste Argument nach
# der Übergabe ist dann der Modulname des Sammlers, der Rest die Testdateien relativ zur Wurzel des Commits. Sonst gleich LAEUFER (Zeiten, Übergabe, JUnit).
_LAEUFER_ENTDECKEN = "alle = unittest.TestSuite(Datei(d, lader.discover(start, pattern=d, top_level_dir=start)) for d in sorted(dateien))\n"
_LAEUFER_SAMMLER = ("import importlib\n"
                    "sys.path.insert(0, os.path.abspath(start))\n"
                    "sammler = importlib.import_module(dateien[0])\n"
                    "alle = unittest.TestSuite(Datei(d, teil) for d, teil in sammler.teile_laden(lader, dateien[1:]))\n")
assert LAEUFER.count(_LAEUFER_ENTDECKEN) == 1
LAEUFER_SAMMLER = LAEUFER.replace(_LAEUFER_ENTDECKEN, _LAEUFER_SAMMLER)

# U17n: Mit Linux-Einstufung lädt jeder Prozess seine Dateien wie `prueflauf.EINSTUFUNG_LAEUFER` nach dem Umfang des Firmenstands aus EINSTUFUNG_DATEI
# neben dem Baum. Das erste Argument ist die Kennung statt des Startordners. Kennung und Links werden vor jedem Import einer Testdatei geprüft. Beim Import
# der Standardbibliothek fällt der Export aus sys.path, sonst liefe eine committete `json.py` statt der echten. Sonst gleich LAEUFER (Zeiten, Übergabe, JUnit).
EINSTUFUNG_DATEI = "einstufung.json"  # neben dem Baum jedes Prozesses, von der Plattform geschrieben; derselbe Name wie `prueflauf.EINSTUFUNG_DATEI`
_LAEUFER_IMPORTE = "import json, os, re, sys, time, unittest\nimport xml.etree.ElementTree as ET\n"
_LAEUFER_EINSTUFUNG_KOPF = ("import os, sys\n"
                            "pfad = sys.path[:]\n"
                            "sys.path = [p for p in sys.path if p and os.path.abspath(p) != os.getcwd()]\n")
_LAEUFER_EINSTUFUNG = """\
kennung = start
with open(os.path.join(os.pardir, EINSTUFUNG_DATEI), encoding="utf-8") as datei:
    umfang = json.load(datei)
if umfang.get("kennung") != kennung:
    raise AssertionError("Linux-Einstufung: Umfang zu einer anderen Kennung")

def link_im_pfad(datei):
    teil = ""
    for name in datei.split("/"):
        teil = os.path.join(teil, name) if teil else name
        if os.path.islink(teil):
            return True
    return False

links = sorted(d for d in umfang["dateien"] if link_im_pfad(d))
if links:
    raise AssertionError("Linux-Einstufung: ausgeschlossener Pfad ist im Commit ein Link: " + ", ".join(links))

def ort(pfad):
    pfad = os.path.abspath(pfad)
    return os.path.join(os.path.realpath(os.path.dirname(pfad)), os.path.basename(pfad))

aus = {ort(d) for d in umfang["dateien"]}
ohne = set(umfang["tests"])

class Lader(unittest.TestLoader):
    def _match_path(self, path, full_path, pattern):
        return ort(full_path) not in aus and super()._match_path(path, full_path, pattern)

def flach(teil):
    for t in teil:
        if isinstance(t, unittest.TestSuite):
            yield from flach(t)
        else:
            yield t

top = os.path.abspath(umfang["top"])
if top not in sys.path:
    sys.path.insert(0, top)
lader = Lader()
anfang = os.path.abspath(umfang["start"])
alle = unittest.TestSuite(Datei(d, unittest.TestSuite([t for t in flach(lader.discover(anfang, pattern=d, top_level_dir=top)) if t.id() not in ohne]))
                          for d in sorted(dateien))
print("Linux-Einstufung %s (Firmenstand): %d Dateien und %d Tests ausgeschlossen" % (kennung, len(umfang["dateien"]), len(ohne)), file=sys.stderr)
""".replace("EINSTUFUNG_DATEI", repr(EINSTUFUNG_DATEI))
assert LAEUFER.startswith(_LAEUFER_IMPORTE)
LAEUFER_EINSTUFUNG = (_LAEUFER_EINSTUFUNG_KOPF + _LAEUFER_IMPORTE + "sys.path = pfad\n"
                      + LAEUFER[len(_LAEUFER_IMPORTE):].replace(_LAEUFER_ENTDECKEN, _LAEUFER_EINSTUFUNG))

# U14c: Die Liste des Sammlers, in einem eigenen Prozess der Sandbox mit eigenem Export: `module_liste(loader)` prüft und sammelt wie der serielle Lauf und
# nennt die Testdateien. Ein Fehler endet mit Exit ungleich 0, dann läuft die Prüfung seriell.
LISTE = """\
import importlib, json, os, sys, unittest
start, name = sys.argv[1], sys.argv[2]
sys.argv = ["python3 -m unittest"]
tmp = os.environ["TMPDIR"]
os.environ["COASE_HOME"] = os.path.join(tmp, "coase_home")
os.makedirs(os.environ["COASE_HOME"], exist_ok=True)
sys.path.insert(0, os.path.abspath(start))
dateien = importlib.import_module(name).module_liste(unittest.TestLoader())
with open(os.path.join(tmp, MODULE_NAME), "w", encoding="utf-8") as f:
    json.dump(list(dateien), f)
""".replace("MODULE_NAME", repr(MODULE_NAME))


def discover_teile(befehl):
    """(Startordner, Muster) bei `python3 -m unittest discover -s <ordner> [-t <ordner>] [-p <muster>]`, sonst None. Nur diese Form lässt sich verteilen:
    jeder andere Schalter ginge im Läufer verloren."""
    if not isinstance(befehl, list) or befehl[:4] != ["python3", "-m", "unittest", "discover"] or len(befehl) % 2:
        return None
    paare = list(zip(befehl[4::2], befehl[5::2]))
    werte = dict(paare)
    if len(werte) != len(paare) or set(werte) - {"-s", "-t", "-p"} or "-s" not in werte or werte.get("-t", werte["-s"]) != werte["-s"]:
        return None
    start = werte["-s"]
    if not isinstance(start, str) or start.startswith(("/", "-")) or ".." in start.split("/"):
        return None
    return start, werte.get("-p", "test*.py")


def konfiguration_gueltig(eintrag):
    """`prozesse` fehlt oder ist eine ganze Zahl von 1 bis PROZESSE_MAX an einer Prüfung der Art test in der Form von `discover_teile` (dieselbe Regel im
    Linter, LR22)."""
    if "prozesse" not in eintrag:
        return True
    n = eintrag["prozesse"]
    return (not isinstance(n, bool) and isinstance(n, int) and 1 <= n <= PROZESSE_MAX and eintrag.get("art") == "test"
            and discover_teile(eintrag.get("befehl")) is not None)


def prozesse_max(m):
    """U14c: `prozesse_max` aus `platforms` des Modells, eine ganze Zahl von 1 bis PROZESSE_MAX, sonst None (dann gibt es keinen Standard, LR22)."""
    wert = ((m or {}).get("platforms") or {}).get("prozesse_max")
    return wert if isinstance(wert, int) and not isinstance(wert, bool) and 1 <= wert <= PROZESSE_MAX else None


def kern_budget(m, kerne):
    """U14c (Nachbesserung 11.12.): das Kern-Budget wie `kernbudget.budget`: `kern_budget` aus `platforms` (ganze Zahl ab 1), sonst `kerne` minus 2,
    mindestens 1 (`kernbudget.standard` mit derselben Kernzahl). Ein Standardlauf belegt so nie mehr Plätze als das Budget, ab `kernbudget.SPUREN_AB`
    höchstens das Budget minus `kernbudget.RESERVE` (S-1323, in `prozesse`)."""
    wert = ((m or {}).get("platforms") or {}).get("kern_budget")
    if isinstance(wert, int) and not isinstance(wert, bool) and wert >= 1:
        return wert
    return max(1, kerne - 2)


def prozesse(pruefung, m, betriebsart=None, kerne=None):
    """U14c (Antwort des Architekten 11.12., 3 und 4): die Prozesszahl eines Laufs der Prüfung. Ein Festwert `prozesse` gilt, wie er steht. Ohne ihn nur bei
    einer Pflicht-Suite (Kennung beginnt mit STANDARD_PRAEFIX) unter linux und wsl die Zahl der Kerne (`kerne`, sonst `os.cpu_count`), gedeckelt auf
    `prozesse_max` und das Kern-Budget (`kern_budget`); sonst 1: jede andere Prüfung (etwa `unittest` für Kriterien, Nachbesserung 11.12.), unter macos
    (dort bleiben die Festwerte), bei unbekannter Betriebsart (`kern.Verweigert`), ohne gültiges `prozesse_max` und bei einer Prüfung, die sich nicht
    verteilen lässt (nur `art: test` in der Form von `discover_teile`). Fail-closed heißt hier: im Zweifel seriell. `betriebsart` None heißt
    `kern.betriebsart()`, gelesen bei jedem Aufruf."""
    if "prozesse" in pruefung:
        return pruefung["prozesse"]
    if pruefung.get("art") != "test" or discover_teile(pruefung.get("befehl")) is None:
        return 1
    kennung = pruefung.get("id")
    if not isinstance(kennung, str) or not kennung.startswith(STANDARD_PRAEFIX):
        return 1
    if betriebsart is None:
        try:
            betriebsart = kern.betriebsart()
        except kern.Verweigert:
            return 1
    grenze = prozesse_max(m)
    if betriebsart not in BETRIEBSARTEN_STANDARD or grenze is None:
        return 1
    zahl = os.cpu_count() if kerne is None else kerne
    zahl = zahl if isinstance(zahl, int) and not isinstance(zahl, bool) and zahl >= 1 else 1
    budget = kern_budget(m, zahl)
    if budget >= kernbudget.SPUREN_AB:  # S-1323: die Plätze der kleinen Spur bleiben frei
        budget -= kernbudget.RESERVE
    return max(1, min(zahl, grenze, budget))


def _text_lesen(datei):
    """Text einer Datei wie in `kennzeichen`: kein Link, nur eine gewöhnliche Datei bis KENNZEICHEN_BYTES_MAX, None bei jedem Zweifel."""
    try:
        inhalt = _inhalt_lesen(os.open(datei, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), KENNZEICHEN_BYTES_MAX)
    except OSError:
        return None
    return None if inhalt is None else inhalt.decode("utf-8", errors="replace")


def sammler_erkannt(datei):
    """U14c: Trägt `datei` die Zeile `SAMMLER = "module"` am Zeilenanfang? Gelesen wird nur Text, nichts wird ausgeführt."""
    text = _text_lesen(datei)
    return text is not None and _SAMMLER.search(text) is not None


def begruendung(datei):
    """U14c (k3): der Grund hinter `PARALLEL = "seriell"` oder `"zuletzt"` (Kommentar nach `#`, eine Zeile, höchstens NAME_LAENGE_MAX Zeichen), sonst ''."""
    text = _text_lesen(datei)
    for rest in _KENNZEICHEN.findall(text or ""):
        treffer = _WERT.fullmatch(rest)
        if treffer and treffer.group(3):
            return _eine_zeile(treffer.group(3)[1:])
    return ""


def _aufruf_name(knoten):
    """Der Name einer aufgerufenen Funktion oder Methode (`open`, `os.makedirs` → `makedirs`), sonst ''."""
    ziel = knoten.func
    return ziel.id if isinstance(ziel, ast.Name) else ziel.attr if isinstance(ziel, ast.Attribute) else ""


def _pfad_text(knoten, tiefe=0):
    """U14c (Runde 1, low): der feste Anfang eines Pfads als Text, sonst None. Text (`"/tmp/x"`), `Path("/tmp/x")`, `Path("/tmp") / "x"`,
    `os.path.join("/tmp", "x")` und ein f-String mit festem Anfang (`f"/tmp/{x}"`); ein Teil, der kein Text ist, steht als `…`."""
    if tiefe > 20:
        return None
    if isinstance(knoten, ast.Constant):
        return knoten.value if isinstance(knoten.value, str) else None
    if isinstance(knoten, ast.Call) and knoten.args:
        name = _aufruf_name(knoten)
        if name in KONFLIKT_PFAD_KLASSEN:
            return _pfad_text(knoten.args[0], tiefe + 1)
        if name == "join" and not (isinstance(knoten.func, ast.Attribute) and isinstance(knoten.func.value, ast.Constant)):  # `"".join(…)` ist kein Pfad
            erstes = _pfad_text(knoten.args[0], tiefe + 1)
            if erstes is None:
                return None
            return "/".join([erstes.rstrip("/"), *((_pfad_text(a, tiefe + 1) or "…").strip("/") for a in knoten.args[1:])])
    if isinstance(knoten, ast.BinOp) and isinstance(knoten.op, ast.Div):
        links = _pfad_text(knoten.left, tiefe + 1)
        if links is None:
            return None
        return links.rstrip("/") + "/" + (_pfad_text(knoten.right, tiefe + 1) or "…").lstrip("/")
    if isinstance(knoten, ast.JoinedStr) and knoten.values and isinstance(knoten.values[0], ast.Constant) and isinstance(knoten.values[0].value, str):
        return knoten.values[0].value + "…"
    return None


def konflikte_text(text, name="<datei>"):
    """U14c (k3): die Gründe, aus denen eine Testdatei mit dem Inhalt `text` nicht neben anderen Prozessen laufen kann, als Liste kurzer Texte (höchstens
    KONFLIKTE_MAX), leer ohne Fund. Gelesen wird nur Text (`ast.parse`), nichts wird ausgeführt. Läuft im Betrieb nur im Prozess ERKENNUNG in der Sandbox.
    Ein fester Port: ein Aufruf aus KONFLIKT_PORT_AUFRUFE mit einem Tupel, dessen zweites Glied eine ganze Zahl über 0 ist. Ein abstrakter Unix-Socket: `bind`
    oder `connect` mit einem Text, der mit `\\0` beginnt. Ein fester Pfad: ein Aufruf aus KONFLIKT_PFAD_AUFRUFE, dessen erstes Argument (oder bei
    `Path("…").mkdir()` und `(Path("/tmp") / "x").mkdir()` der Empfänger) nach `_pfad_text` mit einem Eintrag aus KONFLIKT_PFADE beginnt und danach einen
    Namen hat; ein Pfad nur als Wert (`Path("/tmp/x")` ohne Zugriff) zählt nicht. `text` None oder nicht zerlegbar: `nicht analysierbar` (also seriell)."""
    try:
        baum = ast.parse(text, filename=name) if text is not None else None
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        baum = None
    if baum is None:
        return ["nicht analysierbar"]
    funde = []
    for knoten in ast.walk(baum):
        if not isinstance(knoten, ast.Call):
            continue
        aufruf = _aufruf_name(knoten)
        if aufruf in KONFLIKT_PORT_AUFRUFE:
            for arg in knoten.args:
                if (isinstance(arg, ast.Tuple) and len(arg.elts) >= 2 and isinstance(arg.elts[1], ast.Constant)
                        and type(arg.elts[1].value) is int and arg.elts[1].value > 0):
                    funde.append((knoten.lineno, f"fester Port {arg.elts[1].value} (Zeile {knoten.lineno})"))
        if aufruf in KONFLIKT_SOCKET_AUFRUFE and knoten.args and isinstance(knoten.args[0], ast.Constant):
            wert = knoten.args[0].value
            if isinstance(wert, (str, bytes)) and len(wert) > 1 and wert[:1] in ("\0", b"\0"):
                anzeige = wert[1:].decode("utf-8", errors="replace") if isinstance(wert, bytes) else wert[1:]
                funde.append((knoten.lineno, f"abstrakter Socket {_eine_zeile(anzeige)[:80]} (Zeile {knoten.lineno})"))
        if aufruf in KONFLIKT_PFAD_AUFRUFE:
            kandidaten = list(knoten.args[:1])
            empfaenger = knoten.func.value if isinstance(knoten.func, ast.Attribute) else None
            if (isinstance(empfaenger, ast.Call) and _aufruf_name(empfaenger) in KONFLIKT_PFAD_KLASSEN) or isinstance(empfaenger, ast.BinOp):
                kandidaten.append(empfaenger)
            for kandidat in kandidaten:
                pfad = _pfad_text(kandidat)
                if pfad is not None and any(pfad.startswith(p) and len(pfad) > len(p) for p in KONFLIKT_PFADE):
                    funde.append((knoten.lineno, f"fester Pfad {_eine_zeile(pfad)[:80]} (Zeile {knoten.lineno})"))
    return list(dict.fromkeys(text for _, text in sorted(funde)))[:KONFLIKTE_MAX]


def konflikte(datei):
    """U14c (k3): `konflikte_text` für eine Datei, gelesen wie in `kennzeichen` (kein Link, gewöhnliche Datei begrenzter Größe). Für Tests und Werkzeuge;
    `laufen` zerlegt Code des Commits nie im eigenen Prozess, sondern über ERKENNUNG in der Sandbox."""
    return konflikte_text(_text_lesen(datei), str(datei))


def erkennung_lesen(platz, dateien):
    """U14c: das Ergebnis von ERKENNUNG aus dem TMPDIR ihres Prozesses, None bei jedem Zweifel: ein JSON-Objekt mit genau den Schlüsseln `dateien`, je eine
    Liste von höchstens KONFLIKTE_MAX Texten. Jeder Text wird auf eine Zeile von höchstens NAME_LAENGE_MAX Zeichen gekürzt."""
    inhalt = _aus_tmp(platz, ERKENNUNG_NAME, ERKENNUNG_BYTES_MAX)
    try:
        daten = json.loads(inhalt.decode("utf-8")) if inhalt is not None else None
    except (ValueError, RecursionError):
        return None
    if not isinstance(daten, dict) or set(daten) != set(dateien):
        return None
    ergebnis = {}
    for datei, funde in daten.items():
        if not isinstance(funde, list) or len(funde) > KONFLIKTE_MAX or not all(isinstance(f, str) and f.strip() for f in funde):
            return None
        ergebnis[datei] = [_eine_zeile(f) for f in funde]
    return ergebnis


def module_lesen(platz, baum):
    """U14c: die Liste des Sammlers aus dem TMPDIR seines Prozesses, None bei jedem Zweifel: eine JSON-Liste von 1 bis MODULE_MAX verschiedenen relativen
    Pfaden auf `.py`, je Glied in der Form von _MODUL_TEIL (kein `..`, nichts Verstecktes), höchstens MODUL_TIEFE_MAX Glieder, und jede eine gewöhnliche
    Datei in `baum` (dem Export, den kein Code des Commits angefasst hat), ohne Link auf dem Weg dorthin."""
    inhalt = _aus_tmp(platz, MODULE_NAME, MODULE_BYTES_MAX)
    try:
        liste = json.loads(inhalt.decode("utf-8")) if inhalt is not None else None
    except (ValueError, RecursionError):
        return None
    if not isinstance(liste, list) or not 1 <= len(liste) <= MODULE_MAX or not all(isinstance(d, str) for d in liste) or len(set(liste)) != len(liste):
        return None
    for datei in liste:
        teile = datei.split("/")
        if not datei.endswith(".py") or len(teile) > MODUL_TIEFE_MAX or not all(_MODUL_TEIL.fullmatch(t) for t in teile):
            return None
        ort = Path(baum)
        for teil in teile:
            ort = ort / teil
            if ort.is_symlink():
                return None
        if not os.path.lexists(ort) or not stat.S_ISREG(os.lstat(ort).st_mode):
            return None
    return liste


def dateien_finden(baum, start, muster):
    """Die Testdateien direkt im Startordner, sortiert; None, wenn nur der serielle Lauf alle sicher findet (kein Ordner, passende Datei in einem
    Unterordner, ein Name, der kein Modul ist)."""
    ordner = Path(baum) / start
    if not ordner.is_dir():
        return None
    dateien = []
    for wurzel, _, namen in os.walk(ordner):
        for name in namen:
            if name.endswith(".py") and fnmatch.fnmatch(name, muster):
                if Path(wurzel) != ordner or not name[:-3].isidentifier():
                    return None
                dateien.append(name)
    return sorted(dateien)


def kennzeichen(datei):
    """None (läuft parallel), SERIELL oder ZULETZT nach den Zeilen `PARALLEL = …` am Zeilenanfang. Gelesen wird nur Text, nichts wird ausgeführt.
    ValueError bei jedem anderen Wert, bei zwei verschiedenen und bei allem, was sich nicht ganz lesen lässt. Gelesen wird außerhalb der Sandbox, deshalb
    wie aus dem TMPDIR eines Prozesses: kein Link, nur eine gewöhnliche Datei begrenzter Größe (FR-185)."""
    try:
        inhalt = _inhalt_lesen(os.open(datei, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), KENNZEICHEN_BYTES_MAX)
    except OSError as e:
        raise ValueError("nicht lesbar") from e
    if inhalt is None:
        raise ValueError("keine gewöhnliche Datei oder zu groß")
    werte = set()
    for rest in _KENNZEICHEN.findall(inhalt.decode("utf-8", errors="replace")):
        treffer = _WERT.fullmatch(rest)
        if treffer is None:
            raise ValueError("unbekannter Wert")
        werte.add(treffer.group(2))
    if len(werte) > 1:
        raise ValueError("zwei Werte")
    return werte.pop() if werte else None


def verteilen(dateien, zeiten, prozesse):
    """Längste zuerst, jede an den Prozess mit der kleinsten Summe (bei Gleichstand der mit weniger Dateien, dann der erste). Eine Datei ohne Messung wiegt
    wie der Median der gemessenen, ohne jede Messung wiegt jede 1. Jede Datei kommt genau einmal vor, kein Prozess ist leer."""
    gemessen = [zeiten[d] for d in dateien if d in zeiten]
    ersatz = statistics.median(gemessen) if gemessen else 1.0
    gewicht = {d: zeiten.get(d, ersatz) for d in dateien}
    gruppen = [[] for _ in range(min(prozesse, len(dateien)))]
    summen = [0.0] * len(gruppen)
    for datei in sorted(dateien, key=lambda d: (-gewicht[d], d)):
        i = min(range(len(gruppen)), key=lambda k: (summen[k], len(gruppen[k]), k))
        gruppen[i].append(datei)
        summen[i] += gewicht[datei]
    return gruppen


def _inhalt_lesen(fd, grenze):
    """Bytes einer gewöhnlichen Datei bis `grenze` aus einem offenen Deskriptor (wird geschlossen), sonst None."""
    with os.fdopen(fd, "rb") as roh:
        if not stat.S_ISREG(os.fstat(roh.fileno()).st_mode):
            return None
        inhalt = roh.read(grenze + 1)
    return None if len(inhalt) > grenze else inhalt


def _aus_tmp(platz, name, grenze):
    """Eine Datei aus dem TMPDIR eines Prozesses, None bei jedem Zweifel. Den Platz kann die Sandbox beschreiben, also kann Code des Commits auch `tmp` selbst
    durch einen Link ersetzen: Jedes Glied wird ohne Link geöffnet, relativ zum offenen Ordner davor (FR-181, Hinweis 2)."""
    offen = []
    try:
        offen.append(os.open(platz, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW))
        offen.append(os.open("tmp", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=offen[0]))
        return _inhalt_lesen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=offen[1]), grenze)
    except OSError:
        return None
    finally:
        for fd in offen:
            os.close(fd)


def _zeiten_aus(inhalt):
    """{Datei: Sekunden} aus JSON-Bytes, {} bei jedem Zweifel: nur endliche Zahlen von 0 bis ZEIT_MAX_S."""
    if inhalt is None:
        return {}
    try:
        daten = json.loads(inhalt.decode("utf-8"))
        return {k: float(v) for k, v in daten.items()
                if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= ZEIT_MAX_S and math.isfinite(v)}
    except (ValueError, AttributeError, RecursionError):
        return {}


def _zeiten_lesen(datei):
    """Die Zeiten aus einer Datei: kein Link, nur eine gewöhnliche Datei begrenzter Größe."""
    try:
        inhalt = _inhalt_lesen(os.open(datei, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), ZEITEN_BYTES_MAX)
    except OSError:
        return {}
    return _zeiten_aus(inhalt)


def zeiten_pfad(pruefung_id):
    return kern.home() / "laufzeit" / "suitenzeiten" / f"{pruefung_id}.json"


def _zeiten_merken(pruefung_id, dateien, neu):
    """Die neuen Messungen über die alten, nur für Dateien, die es noch gibt. Nur ein Gewicht: Ein Fehler beim Schreiben ändert am Lauf nichts."""
    ziel = zeiten_pfad(pruefung_id)
    try:
        werte = {k: v for k, v in {**_zeiten_lesen(ziel), **neu}.items() if k in dateien}
        ziel.parent.mkdir(parents=True, exist_ok=True)
        fd, vorlaeufig = tempfile.mkstemp(prefix=".zeiten-", dir=ziel.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(werte, f, sort_keys=True)
        os.replace(vorlaeufig, ziel)
    except OSError:
        pass


def uebergabe_lesen(platz):
    """(gültig, Daten) der Übergabe eines Prozesses. Daten ist None, wenn die Suite nichts übergibt."""
    inhalt = _aus_tmp(platz, UEBERGABE_NAME, UEBERGABE_BYTES_MAX)
    try:
        huelle = json.loads(inhalt.decode("utf-8")) if inhalt is not None else None
    except (ValueError, RecursionError):
        return False, None
    if not isinstance(huelle, dict) or "daten" not in huelle:
        return False, None
    return True, huelle["daten"]


def junit_lesen(inhalt):
    """{'tests': n, 'faelle': [(art, name, grund)]} aus dem JUnit-Bericht eines Prozesses, None bei jedem Zweifel. Ohne DTD, Entitäten und Kommentare
    (`<!`), damit der Parser der Plattform nichts aufbläst."""
    if inhalt is None:
        return None
    try:
        text = inhalt.decode("utf-8")
        if "<!" in text:
            return None
        wurzel = ET.fromstring(text)
        tests = int(wurzel.get("tests"))
        faelle, alle = [], []
        for fall in wurzel.findall("testcase"):
            teil = list(fall)
            if len(teil) > 1 or (teil and teil[0].tag not in ("failure", "error", "skipped")):
                return None
            kennung = fall.get("id")
            if not teil:  # S-849: ein bestandener Test, nur mit Kennung; ohne sie bleibt es die unerwartete Form
                if not kennung:
                    return None
                alle.append(("ok", kennung, ""))
                continue
            faelle.append((teil[0].tag, _eine_zeile(fall.get("name", "")), _eine_zeile(teil[0].get("message", ""))))
            alle.append((teil[0].tag, kennung, _eine_zeile(teil[0].get("message", ""))))
    except (ValueError, TypeError, ET.ParseError, RecursionError, LookupError):
        return None
    return {"tests": tests, "faelle": faelle, "alle": alle} if wurzel.tag == "testsuite" and tests >= 0 else None


def junit_zusammenfuehren(berichte):
    """S-849: die JUnit-XML des ganzen Laufs aus den Berichten aller Prozesse, je Test ein testcase mit seiner Kennung (classname, name), nie aufgefüllt.
    b'' bei jedem Zweifel: ein Bericht fehlt, ein Test ohne Kennung oder die Zahl der Testfälle ist nicht die der gelaufenen Tests; dann legt die
    Plattform die Ersatzdatei an."""
    # S-1045: Ein fehlender Prozessbericht (setUpClass-Abbruch, Prozess nicht gestartet) lässt die übrigen testcases gelten; ein Abbruch außerhalb eines Tests
    # (setUpClass, Modulimport) steht als eigener roter testcase mehr im Bericht als `tests` zählt, nie als bestandener.
    vorhanden = [b for b in (berichte or []) if b is not None]
    if not vorhanden:
        return b""
    faelle = [f for b in vorhanden for f in b["alle"]]
    mehr = len(faelle) - sum(b["tests"] for b in vorhanden)
    if not faelle or any(not kennung for _, kennung, _ in faelle) or mehr < 0 or mehr > sum(1 for a, _, _ in faelle if a in ("failure", "error")):
        return b""
    summe = {art: sum(1 for a, _, _ in faelle if a == art) for art in ("failure", "error", "skipped")}
    wurzel = ET.Element("testsuite", name="unittest", tests=str(len(faelle)), failures=str(summe["failure"]), errors=str(summe["error"]),
                        skipped=str(summe["skipped"]))
    gesehen = {}
    for art, kennung, grund in faelle:
        klasse, _, name = kennung.rpartition(".")
        name = name or kennung
        # S-862: Läuft dieselbe Kennung mehrfach (etwa eine Testklasse, die zwei Testdateien einführen, oder mehrere Prozesse), ist jeder Lauf ein eigener
        # testcase mit eindeutigem Namen; sonst verwirft `zaehlung.junit_zahlen` die Datei als `junit_doppelt` und es bliebe die Ersatzdatei `ausgabe_fehlt`.
        gesehen[(klasse, name)] = gesehen.get((klasse, name), 0) + 1
        if gesehen[(klasse, name)] > 1:
            name = f"{name} [Lauf {gesehen[(klasse, name)]}]"
        fall = ET.SubElement(wurzel, "testcase", classname=klasse, name=name)
        if art != "ok":
            ET.SubElement(fall, art, message=grund if art == "skipped" else "")
    return ET.tostring(wurzel, encoding="utf-8", xml_declaration=True)


def _eine_zeile(text):
    return " ".join(str(text).split())[:NAME_LAENGE_MAX]


def junit_passt(bericht, summe):
    """Zahlen des Berichts gleich denen der Summe (Zahl, Ende-Zeile) desselben Prozesses."""
    zahlen = {art: int(wert) for art, wert in _ZAHL.findall(summe[1])}
    je_art = [sum(1 for art, _, _ in bericht["faelle"] if art == gesucht) for gesucht in ("failure", "error", "skipped")]
    return bericht["tests"] == summe[0] and je_art == [zahlen.get(k, 0) for k in ("failures", "errors", "skipped")]


def namen_zusammenfuehren(berichte):
    """Die Zeilen aller Berichte: rote Tests in der Form von unittest (`FAIL: …`, `ERROR: …`, so liest sie `unittest_befund`), dann jeder übersprungene mit
    Grund. Über NAMEN_BYTES_MAX nennt die letzte Zeile, wie viele fehlen."""
    faelle = [f for b in berichte if b is not None for f in b["faelle"]]
    zeilen = [f"{'FAIL' if art == 'failure' else 'ERROR'}: {name}" for art, name, _ in faelle if art != "skipped"]
    zeilen += [f"übersprungen: {name}: {grund}" for art, name, grund in faelle if art == "skipped"]
    text, groesse = [], 0
    for i, zeile in enumerate(zeilen):
        groesse += len(zeile.encode("utf-8", errors="replace")) + 1
        if groesse > NAMEN_BYTES_MAX:
            text.append(f"… {len(zeilen) - i} weitere Zeilen")
            break
        text.append(zeile)
    return "".join(f"{z}\n" for z in text)


def summe_lesen(datei, grenze):
    """(Zahl der Tests, Ende-Zeile) der letzten Summe in der vollen Ausgabe eines Prozesses, None ohne Summe mit `OK` oder `FAILED` danach."""
    ran, ende, gelesen = None, None, 0
    try:
        with open(datei, "rb") as roh:
            while gelesen <= grenze:
                stueck = roh.readline(4096)
                if not stueck:
                    break
                gelesen += len(stueck)
                zeile = stueck.decode("utf-8", errors="replace").rstrip()
                treffer = _SUMME.match(zeile)
                if treffer:
                    ran, ende = int(treffer.group(1)), None
                elif ran is not None and ende is None and zeile.startswith(("OK", "FAILED", "NO TESTS RAN")):
                    ende = zeile
    except FileNotFoundError:  # nicht gestartet
        return None
    return None if ran is None or ende is None else (ran, ende)


def gemeinsame_summe(summen, rot, sekunden):
    """Die Summe aller Prozesse in der Form von unittest. `summen` je Prozess (Zahl, Ende) oder None. Fehlt eine, endet der Text auf `Ran 0 tests` ohne
    `OK`: `unittest_summe` und `unittest_befund` lesen die letzte Summe und finden dann nie ein Grün und keine Teilsumme."""
    if any(s is None for s in summen):
        return "\nRan 0 tests in 0.000s\n\nohne Summe: mindestens ein Prozess endete ohne Ergebnis\n"
    zahlen = {art: 0 for art in _ARTEN}
    for _, ende in summen:
        for art, wert in _ZAHL.findall(ende):
            zahlen[art] += int(wert)
    klammer = ", ".join(f"{art}={wert}" for art, wert in zahlen.items() if wert)
    wort = "FAILED" if rot else "OK"
    return f"\nRan {sum(n for n, _ in summen)} tests in {sekunden:.3f}s\n\n{wort}{f' ({klammer})' if klammer else ''}\n"


def zusammenfuehren(laeufe):
    """(Ergebnis, Grund) aus den Ergebnissen der Prozesse [(ergebnis, grund)]: `fehler` vor `rot` vor `gruen`; grün nur, wenn jeder grün ist."""
    for art in ("fehler", "rot"):
        for ergebnis, grund in laeufe:
            if ergebnis == art:
                return ergebnis, grund
    if laeufe and all(ergebnis == "gruen" for ergebnis, _ in laeufe):
        return "gruen", ""
    return "fehler", "start_fehlgeschlagen"


def _anhaengen(ziel, quelle, hoechstens):
    """Das Ende der Ausgabe eines Prozesses, höchstens `hoechstens` Bytes: Dort stehen die roten Tests und die Summe."""
    try:
        roh = open(quelle, "rb")
    except FileNotFoundError:  # nicht gestartet
        return
    with roh:
        groesse = os.fstat(roh.fileno()).st_size
        roh.seek(max(0, groesse - hoechstens))
        while True:
            stueck = roh.read(65536)
            if not stueck:
                break
            ziel.write(stueck)


def _naht():
    """RS-03n: die Abbruch-Naht `prueflauf.ABBRUCH` (ein `threading.local`), wenn `prueflauf` geladen ist, sonst None. Ohne Import, weil `prueflauf` dieses
    Modul importiert; ist es nicht geladen, hat auch niemand die Naht gesetzt."""
    return getattr(sys.modules.get("prueflauf"), "ABBRUCH", None)


def _gleichzeitig(auftraege):
    """Führt die Aufrufe gleichzeitig aus und liefert ihre Rückgaben in derselben Folge. Eine Ausnahme (auch STOP) geht erst weiter, wenn alle beendet sind.
    RS-03n: Die Felder NAHT_FELDER der Abbruch-Naht im aufrufenden Faden gelten in jedem Faden der Aufrufe (dort ist das `threading.local` sonst leer, und
    ein verworfener oder abgelöster Lauf liefe bis zum Zeitlimit weiter). Gelesen vor dem Start, gesetzt je Faden: Kein Wert wird global, die Nähte zweier
    gleichzeitiger Aufrufer bleiben getrennt."""
    ergebnisse, fehler = [None] * len(auftraege), [None] * len(auftraege)
    naht = _naht()
    werte = {feld: getattr(naht, feld) for feld in NAHT_FELDER if hasattr(naht, feld)} if naht is not None else {}

    def arbeit(i):
        try:
            for feld, wert in werte.items():
                setattr(naht, feld, wert)
            ergebnisse[i] = auftraege[i]()
        except BaseException as e:
            fehler[i] = e

    faeden = [threading.Thread(target=arbeit, args=(i,)) for i in range(len(auftraege))]
    for faden in faeden:
        faden.start()
    for faden in faeden:
        faden.join()
    for e in fehler:
        if e is not None:
            raise e
    return ergebnisse


def _vorlauf(art, argv, temp, lesbar, exportieren, einzellauf, zeitlimit):
    """U14c: ein Prozess vor den Tests (Liste des Sammlers, Erkennung) in der Sandbox, mit eigenem Platz und eigenem Export (der Export der Probe bleibt
    unberührt). (Ergebnis, Grund, Platz, Sekunden in der Sandbox): Nur diese zählen zum Zeitlimit, der Export nicht. Ohne Rest startet nichts."""
    platz = Path(tempfile.mkdtemp(prefix="teil-", dir=temp)).resolve()
    exportieren(platz / "baum")
    if zeitlimit <= 0:
        return "fehler", "zeitlimit", platz, 0.0
    beginn = time.monotonic()
    ergebnis, grund, _ = einzellauf(art, argv, platz / "baum", platz, zeitlimit, lesbar)
    return ergebnis, grund, platz, time.monotonic() - beginn


def _liste_holen(pruefung, art, programm, temp, lesbar, exportieren, einzellauf, start, name):
    """U14c: die Liste des Sammlers `name` in einem eigenen Prozess mit eigenem Export (der Export der Probe bleibt unberührt). (Ergebnis, Grund, Platz)."""
    ergebnis, grund, platz, _ = _vorlauf(art, [programm, "-c", LISTE, start, name], temp, lesbar, exportieren, einzellauf, pruefung["zeitlimit_s"])
    return ergebnis, grund, platz


def _nur_liste_ablegen(temp, platz, name, grund, sekunden, ausgabe_max, titel=None):
    """U14c: endet die Liste (oder die Erkennung, `titel`) als `fehler`, ist das die eine Ausgabe `lauf-*.ausgabe`: ihr Ende und eine Summe ohne `OK`, also
    nie Grün."""
    gemeinsam = Path(tempfile.mkdtemp(prefix="lauf-", dir=temp)).resolve()
    datei = gemeinsam.parent / f"{gemeinsam.name}.ausgabe"
    with open(datei, "wb") as ziel:
        ziel.write(f"\n== {titel or f'Liste des Sammlers {name}'}: fehler {grund}\n".encode("utf-8"))
        _anhaengen(ziel, platz.parent / f"{platz.name}.ausgabe", max(0, ausgabe_max - AUSGABE_RESERVE))
        ziel.write(gemeinsame_summe([None], True, sekunden).encode("utf-8"))
    return datei


def _leer(pfad):
    """Eine leere gewöhnliche Datei: Darin gibt es nichts zu erkennen (`konflikte_text("")` ist leer), ein Prozess der Erkennung wäre überflüssig."""
    try:
        werte = os.lstat(pfad)
    except OSError:
        return False
    return stat.S_ISREG(werte.st_mode) and werte.st_size == 0


def _erkennung_quelle():
    """Der Text von ERKENNUNG: die Konstanten und Funktionen der Erkennung aus diesem Modul (eine Quelle, kein zweiter Text), dann der Aufruf je Datei.
    `""` fällt zuerst aus sys.path: Kein Modul des Exports (etwa eine committete `ast.py`) läuft statt der Standardbibliothek."""
    werte = {"KENNZEICHEN_BYTES_MAX": KENNZEICHEN_BYTES_MAX, "NAME_LAENGE_MAX": NAME_LAENGE_MAX, "KONFLIKT_PFADE": KONFLIKT_PFADE,
             "KONFLIKTE_MAX": KONFLIKTE_MAX, "ERKENNUNG_NAME": ERKENNUNG_NAME}
    mengen = {"KONFLIKT_PORT_AUFRUFE": KONFLIKT_PORT_AUFRUFE, "KONFLIKT_PFAD_AUFRUFE": KONFLIKT_PFAD_AUFRUFE,
              "KONFLIKT_PFAD_KLASSEN": KONFLIKT_PFAD_KLASSEN, "KONFLIKT_SOCKET_AUFRUFE": KONFLIKT_SOCKET_AUFRUFE}
    kopf = "import sys\nsys.path[:] = [p for p in sys.path if p not in ('', '.')]\nimport ast, json, os, stat\n"
    kopf += "".join(f"{k} = {v!r}\n" for k, v in werte.items()) + "".join(f"{k} = frozenset({sorted(v)!r})\n" for k, v in mengen.items())
    teile = [inspect.getsource(f) for f in (_inhalt_lesen, _text_lesen, _eine_zeile, _aufruf_name, _pfad_text, konflikte_text)]
    ende = ("ergebnis = {d: konflikte_text(_text_lesen(d), d) for d in sys.argv[1:]}\n"
            "with open(os.path.join(os.environ['TMPDIR'], ERKENNUNG_NAME), 'w', encoding='utf-8') as f:\n"
            "    json.dump(ergebnis, f)\n")
    return kopf + "\n".join(teile) + ende


# U14c (Runde 1, medium): Die Erkennung (k3) läuft in einem eigenen Prozess der Sandbox: argv sind die Testdateien relativ zum Export, das Ergebnis liegt
# als ERKENNUNG_NAME im TMPDIR. So zerlegt der Plattformprozess keinen Code des Commits, und die Zeit zählt zum Zeitlimit.
ERKENNUNG = _erkennung_quelle()


def _verteilbar(dateien, start, einstufung):
    """U17n: was der Firmenstand ausschließt, läuft auch seriell nicht; der Läufer schließt es zusätzlich selbst aus."""
    if einstufung is None:
        return dateien
    ausgeschlossen = {os.path.normpath(d) for d in einstufung["dateien"]}
    return [d for d in dateien if os.path.normpath(os.path.join(start, d)) not in ausgeschlossen]


def bedarf(baum, pruefung, zahl, einstufung=None, auch_eine=False):
    """S-1716: wie viele Testprozesse `laufen` mit diesem Export höchstens gleichzeitig startet, ohne etwas auszuführen (nur Namen und Kennzeichnung).
    Nie weniger als `laufen` startet: Die Erkennung schiebt Dateien nur noch in die serielle Gruppe. `zahl`, wo sich das hier nicht sagen lässt (kein
    Startordner im Export, Liste eines Sammlers)."""
    teile = (einstufung["start"], einstufung["muster"]) if einstufung is not None else discover_teile(pruefung.get("befehl"))
    if teile is None or not (Path(baum) / teile[0]).is_dir():
        return zahl
    start, muster = teile
    dateien = dateien_finden(baum, start, muster)
    if dateien is None:
        return 1  # seriell
    dateien = _verteilbar(dateien, start, einstufung)
    if einstufung is None and len(dateien) == 1 and sammler_erkannt(Path(baum) / start / dateien[0]):
        return zahl
    if len(dateien) < (1 if auch_eine else 2):
        return 1  # seriell
    try:
        parallel = sum(1 for d in dateien if kennzeichen(Path(baum) / start / d) is None)
    except ValueError:
        return 1  # `parallel_kennzeichnung`: es startet kein Test
    return max(1, min(zahl, parallel))


def _mit_platz(auftraege, belegung, behalten, zeiten):
    """S-1718: Jeder Prozess einer Phase holt sich seinen Platz selbst und startet, sobald er ihn hat; endet er, gibt er ihn zurück (S-1716), den letzten
    nicht, solange eine Phase aussteht (`behalten`). `zeiten` bekommt je gestartetem Prozess (Wartezeit, Laufzeit). Ein abgelöster Lauf wartet nicht weiter."""
    if belegung is None:
        return auftraege

    def lauf(auftrag):
        with belegung.platz(behalten, getattr(sys.modules.get("prueflauf"), "_abgeloest", None)) as gewartet:
            if gewartet is None:
                return "fehler", "abgeloest", ""
            anfang = time.monotonic()
            try:
                return auftrag()
            finally:  # auch bei einer Ausnahme: `_laufen` hat seine Prozesse dann schon beendet
                zeiten.append((gewartet, time.monotonic() - anfang))

    return [lambda a=a: lauf(a) for a in auftraege]


def laufen(pruefung, art, programm, temp, lesbar, exportieren, einzellauf, ausgabe_lesen, ausgabe_max, prozesse=None, einstufung=None, auch_eine=False):
    """Der parallele Lauf einer Prüfung. `exportieren(ziel)` legt den Commit ab, `einzellauf` ist `prueflauf._laufen`, `ausgabe_lesen` ist
    `prueflauf._ausgabe`, `ausgabe_max` die Lesegrenze von `unittest_befund`. Liefert (Ergebnis, Grund, Ausgabe) wie `_laufen` und legt genau eine Datei
    `<temp>/lauf-*.ausgabe` mit der zusammengeführten Ausgabe ab, oder None, wenn die Prüfung seriell laufen muss (dann ist nichts angelegt, was zählt).
    U14c: `prozesse` ist die Prozesszahl aus `prozesse()`, None heißt der Festwert der Prüfung. Mit einem Sammler im Startordner kommt die Liste der
    Testdateien von ihm (`module_lesen`), verteilt wird je Datei.
    U17n: `einstufung` ist der Umfang des Firmenstands (`prueflauf.einstufung_umfang`). Mit ihm kommen Start und Muster aus dem Umfang, ausgeschlossene
    Dateien werden nicht verteilt, kein Sammler wird gelesen, und jeder Prozess startet LAEUFER_EINSTUFUNG mit EINSTUFUNG_DATEI neben seinem Baum."""
    zahl = pruefung["prozesse"] if prozesse is None else prozesse
    start, muster = (einstufung["start"], einstufung["muster"]) if einstufung is not None else discover_teile(pruefung["befehl"])
    probe = Path(tempfile.mkdtemp(prefix="teil-", dir=temp)).resolve()
    exportieren(probe / "baum")
    dateien = dateien_finden(probe / "baum", start, muster)
    if dateien is None:
        return None
    dateien = _verteilbar(dateien, start, einstufung)
    sammler, verbraucht = None, 0.0  # verbraucht: Sekunden von Liste und Erkennung in der Sandbox, ohne Exporte (k7)
    if einstufung is None and len(dateien) == 1 and sammler_erkannt(probe / "baum" / start / dateien[0]):  # U14c: die Liste kommt vom Sammler
        sammler = dateien[0][:-3]
        ergebnis, grund, liste, verbraucht = _vorlauf(art, [programm, "-c", LISTE, start, sammler], temp, lesbar, exportieren, einzellauf,
                                                      pruefung["zeitlimit_s"])
        if ergebnis == "fehler":
            return ergebnis, grund, ausgabe_lesen(_nur_liste_ablegen(temp, liste, sammler, grund, verbraucht, ausgabe_max), temp)
        dateien = module_lesen(liste, probe / "baum") if ergebnis == "gruen" else None
        if dateien is None:
            return None  # rot oder ungültig: der serielle Lauf ist der Maßstab
        if (belegung := kernbudget.aktuell()) is not None:  # S-1716: erst hier steht die Zahl der Dateien fest
            belegung.verringern(max(1, min(zahl, len(dateien))))
    if len(dateien) < (1 if auch_eine else 2):  # S-849 (BF-444): `auch_eine` für den Volllauf mit JUnit; auch eine einzige Testdatei läuft im Läufer
        return None
    relativ = {d: d if sammler else f"{start}/{d}" for d in dateien}
    pfade = {d: probe / "baum" / relativ[d] for d in dateien}
    marken, gruende, ungueltig = {}, {}, []
    for datei in dateien:  # vor jedem Lauf: Noch hat kein Code des Commits den Export angefasst
        try:
            marken[datei] = kennzeichen(pfade[datei])
        except ValueError:
            ungueltig.append(datei)
        else:
            gruende[datei] = begruendung(pfade[datei]) if marken[datei] else ""
    if ungueltig:
        return "fehler", "parallel_kennzeichnung", f"Kennzeichnung PARALLEL ungültig (nur \"seriell\" oder \"zuletzt\"): {', '.join(ungueltig)}\n"
    offen = [d for d in dateien if marken[d] is None and not _leer(pfade[d])]
    if offen:  # U14c (k3): erkannt, nicht gekennzeichnet: in die serielle Restgruppe, mit Grund. Zerlegt wird in der Sandbox (ERKENNUNG).
        ergebnis, grund, platz, sekunden = _vorlauf(art, [programm, "-c", ERKENNUNG, *(relativ[d] for d in offen)], temp, lesbar, exportieren, einzellauf,
                                                    pruefung["zeitlimit_s"] - verbraucht)
        verbraucht += sekunden
        if ergebnis == "fehler":
            return ergebnis, grund, ausgabe_lesen(_nur_liste_ablegen(temp, platz, sammler, grund, verbraucht, ausgabe_max, "Erkennung (k3)"), temp)
        funde = erkennung_lesen(platz, [relativ[d] for d in offen]) if ergebnis == "gruen" else None
        if funde is None:
            return None  # rot oder ungültig: seriell, dort braucht es keine Erkennung
        for datei in offen:
            if funde[relativ[datei]]:
                marken[datei], gruende[datei] = SERIELL, "erkannt: " + "; ".join(funde[relativ[datei]])
    parallel = [d for d in dateien if marken[d] is None]
    phasen = [[(None, g) for g in verteilen(parallel, _zeiten_lesen(zeiten_pfad(pruefung["id"])), zahl)]]
    phasen += [[(marke, gruppe)] for marke in (SERIELL, ZULETZT) if (gruppe := [d for d in dateien if marken[d] == marke])]
    mit_uebergabe = any(marken[d] == ZULETZT for d in dateien)
    prozesse, uebergaben, frei = [], [], probe  # prozesse: (marke, gruppe, platz, ergebnis, grund)
    gelaufen, gewartet = 0.0, 0.0  # S-1718: Laufzeit der Phasen und die Verzögerung durch das Warten auf Plätze
    belegung = kernbudget.aktuell()  # S-1716: die Plätze dieses Laufs, gelesen im aufrufenden Faden
    phasen = [phase for phase in phasen if phase]
    for nummer, phase in enumerate(phasen):
        behalten = nummer + 1 < len(phasen)
        if belegung is not None:
            belegung.verringern(len(phase))
        plaetze = []
        for marke, gruppe in phase:
            platz = frei
            if platz is None:
                platz = Path(tempfile.mkdtemp(prefix="teil-", dir=temp)).resolve()
                exportieren(platz / "baum")
            frei = None
            eingang = "-"
            if marke == ZULETZT:
                ziel = platz / EINGANG_NAME
                with open(ziel, "x", encoding="utf-8") as f:
                    json.dump(uebergaben, f)
                eingang = str(ziel)
            argv = [programm, "-c", LAEUFER_SAMMLER, start, eingang, sammler, *gruppe] if sammler else [programm, "-c", LAEUFER, start, eingang, *gruppe]
            if einstufung is not None:  # U17n: der Umfang des Firmenstands neben dem Baum, wie beim seriellen Läufer der Einstufung
                (platz / EINSTUFUNG_DATEI).write_text(json.dumps(einstufung, ensure_ascii=False), encoding="utf-8")
                argv = [programm, "-c", LAEUFER_EINSTUFUNG, einstufung["kennung"], eingang, *gruppe]
            plaetze.append((platz, argv))
        # Laufzeit über alle Phasen: Die erste hat das Zeitlimit ohne die Zeit von Liste und Erkennung in der Sandbox, jede spätere den Rest. Exporte zählen
        # nicht mit, S-1718: das Warten auf einen Platz auch nicht. Jeder Prozess hat den Rest ab seinem eigenen Start.
        rest = pruefung["zeitlimit_s"] - verbraucht - gelaufen
        if rest <= 0:
            stand = [("fehler", "zeitlimit", "")] * len(plaetze)
        else:
            auftraege = [lambda p=platz, a=argv, r=rest: einzellauf(art, a, p / "baum", p, r, lesbar) for platz, argv in plaetze]
            zeiten = []
            anfang = time.monotonic()
            stand = _gleichzeitig(_mit_platz(auftraege, belegung, behalten, zeiten))
            dauer = time.monotonic() - anfang
            if any(warten > 0 for warten, _ in zeiten):  # wären alle zugleich gestartet, hätte die Phase so lange gedauert wie ihr längster Prozess
                laengste = max(laufzeit for _, laufzeit in zeiten)
                gewartet, dauer = gewartet + max(0.0, dauer - laengste), laengste
            gelaufen += dauer
        for (marke, gruppe), (platz, _), (ergebnis, grund, _) in zip(phase, plaetze, stand):
            summe = summe_lesen(platz.parent / f"{platz.name}.ausgabe", ausgabe_max)
            bericht = junit_lesen(_aus_tmp(platz, JUNIT_NAME, JUNIT_BYTES_MAX))
            if ergebnis == "gruen" and summe is None:  # Exit 0 ohne Summe (etwa `os._exit(0)` beim Import)
                ergebnis, grund = "rot", "tests_ohne_summe"
            elif ergebnis == "gruen" and bericht is None:
                ergebnis, grund = "rot", "junit_fehlt"
            elif bericht is not None and summe is not None and not junit_passt(bericht, summe):
                if ergebnis == "gruen":
                    ergebnis, grund = "rot", "junit_abweichung"
            if mit_uebergabe and marke != ZULETZT:
                gueltig, daten = uebergabe_lesen(platz)
                if gueltig:
                    uebergaben.append(daten)
                elif ergebnis == "gruen":  # Sonst sähen die Dateien `zuletzt` still weniger, als gelaufen ist
                    ergebnis, grund = "rot", "uebergabe_fehlt"
            prozesse.append((marke, gruppe, platz, ergebnis, grund, summe, bericht, rest > 0))
    sekunden = verbraucht + gelaufen
    if belegung is not None:
        belegung.gewartet += gewartet
    ergebnis, grund = zusammenfuehren([(p[3], p[4]) for p in prozesse])
    leer = einstufung is not None and ergebnis == "gruen" and sum(p[5][0] for p in prozesse) == 0
    if leer:  # U17n: wie der serielle Läufer der Einstufung („liefert keinen Test“), nie grün
        ergebnis, grund = "rot", "keine_tests"
    gemeinsam = Path(tempfile.mkdtemp(prefix="lauf-", dir=temp)).resolve()
    datei = gemeinsam.parent / f"{gemeinsam.name}.ausgabe"
    je_prozess = max(0, ausgabe_max - AUSGABE_RESERVE) // len(prozesse)
    with open(datei, "wb") as ziel:
        if sammler:
            ziel.write(f"\n== Sammler {sammler}: {len(dateien)} Testdateien aus seiner Liste\n".encode("utf-8"))
        for i in sorted(range(len(prozesse)), key=lambda k: prozesse[k][3] != "gruen"):  # rote zuletzt: Das gekürzte Ende zeigt sie
            marke, gruppe, platz, teil_ergebnis, teil_grund, _, _, gestartet = prozesse[i]
            kopf = f"\n== Prozess {i + 1} von {len(prozesse)}{f' ({marke})' if marke else ''}: {len(gruppe)} Dateien, {teil_ergebnis} {teil_grund}\n"
            kopf += f"Dateien: {' '.join(gruppe)}\n" if gestartet else f"NICHT GELAUFEN (Zeitlimit): {' '.join(gruppe)}\n"
            if marke:  # U14c (k3): die serielle Restgruppe mit Liste und Begründung
                kopf += "".join(f"Grund: {d}: {gruende.get(d) or 'ohne Begründung in der Datei'}\n" for d in gruppe)
            ziel.write(kopf.encode("utf-8"))
            _anhaengen(ziel, platz.parent / f"{platz.name}.ausgabe", je_prozess)
        if einstufung is not None:  # U17n (k2): die Zeile des Umfangs auch im Ende der Ausgabe, das `_ausgabe` liest
            zeile = (f"Linux-Einstufung {einstufung['kennung']} (Firmenstand): {len(einstufung['dateien'])} Dateien und {len(einstufung['tests'])} Tests "
                     f"ausgeschlossen, verteilt auf {len(prozesse)} Prozesse\n")
            if leer:
                zeile += f"Linux-Einstufung: {einstufung['kennung']} liefert keinen Test\n"
            ziel.write(f"\n{zeile}".encode("utf-8", errors="replace"))
        ziel.write(f"\n== zusammengeführt aus den JUnit-Berichten\n{namen_zusammenfuehren([p[6] for p in prozesse])}".encode("utf-8", errors="replace"))
        if gewartet:  # S-1718: getrennt ausgewiesen
            ziel.write(f"\nWartezeit auf Plätze im Kern-Budget mitten im Lauf: {gewartet:.1f} s, Laufzeit: {sekunden:.1f} s\n".encode("utf-8"))
        ziel.write(gemeinsame_summe([p[5] for p in prozesse], ergebnis != "gruen", sekunden).encode("utf-8"))
    junit = junit_zusammenfuehren([p[6] for p in prozesse])  # S-849: die echte JUnit des ganzen Laufs neben der Ausgabe (`prueflauf._junit_bytes`)
    if junit and len(junit) <= JUNIT_GESAMT_MAX:
        try:
            (gemeinsam / JUNIT_NAME).write_bytes(junit)
        except OSError:
            pass
    neu = {}
    for _, gruppe, platz, *_ in prozesse:
        neu.update({k: v for k, v in _zeiten_aus(_aus_tmp(platz, ZEITEN_NAME, ZEITEN_BYTES_MAX)).items() if k in gruppe})
    _zeiten_merken(pruefung["id"], dateien, neu)
    return ergebnis, grund, ausgabe_lesen(datei, temp)
