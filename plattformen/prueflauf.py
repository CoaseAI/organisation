"""P11 Prüfläufe (Eintrag 039): Kriterien mit Prüfart test, linter oder schema prüft die Plattform selbst, nicht ein Agent.

Ein Kriterium nennt eine benannte Prüfung aus dem Modell (`platforms.pruefungen`), nie einen Befehl. Jeder Befehl beginnt mit einem Präfix aus PRAEFIXE.
Geprüft wird der HEAD-Commit jedes Arbeitsbaums der Story (`werkstatt/<story>/<produkt>`, Zweig `story/<story>`), als Export in ein eigenes Temp.
Die Sandbox (macOS Seatbelt, Linux bwrap) hat kein Netz, schreibt nur in dieses Temp und liest weder das Home des Nutzers noch den Firmenordner.
U5a: Unter Linux sperrt bei bwrap zusätzlich ein seccomp-Filter jede Socket-Familie außer `AF_UNIX` (und io_uring), jede tmpfs hat `--size`, und unter WSL sind
`/mnt` und `/usr/lib/wsl` leer überdeckt.
Signale gehen nur an Prozesse derselben Sandbox. Lebt nach dem Lauf noch einer, wird er beendet und der Lauf ist `fehler`.
U6a (Umzug WSL): Unter bwrap läuft der Befehl in einem Trampolin (TRAMPOLIN), das den Namensraum offen hält; ob noch einer lebt, entscheidet `_nachlauf_bwrap`
außerhalb des Namensraums über `/proc`, und ohne Freigabe der Plattform ist kein Lauf grün.
U6ba (Umzug WSL): Läuft die Plattform schon in einem bwrap, gibt es keinen Prüflauf (`sandbox_fehlt`), bis verschachteltes bwrap gemessen ist.
U6d (Umzug WSL, gemessen 12.12. in coase-probe): In der Hülle startet das innere bwrap mit `--share-net`, nur wenn dieser Prozess nachweislich kein Netz
hat (`_netz_gesperrt`); sonst bleibt es bei `sandbox_fehlt`.
U6c (Umzug WSL, M2): Unter bwrap sind die Ordner, die bwrap in einer Lesesperre für Einhängepunkte anlegt, nicht auflistbar (die Probe prüft das), die
Probe verlangt leere Socket-Ordner, das Temp eines Prüflaufs liegt nie unter /dev (`_temp_ort`), und unter /dev hängt bwrap nichts ein (`sandbox_fehlt`).
U6g (Diagnose für WSL): `sandbox_fehlt` und `prozess_ueberlebt` aus Nachlauf und Probe nennen ihren genauen Grund, nur in der Ausgabe (`== Nachlauf: …`,
`== Sandbox-Probe: …`); Rückgabewerte, Ergebnis und Grund bleiben, wie sie sind.
U6h (Befund WSL 12.12.): Das Trampolin wartet ohne eigenen Kindprozess, blockierend in `read` auf der FIFO `marke/weiter`, die der Wächter vor dem Start
anlegt und über die er freigibt (`_freigeben`).
Ohne Sandbox gibt es keinen Prüflauf und nie Grün (Richtung Gruender 2026-11-04: „Wie Bash, fail-closed“).
Grenze: Die Tests schreibt derselbe T-UT im selben Zweig. Grün heißt nur: Die Tests im Zweig sind für diesen Commit grün.
Eintrag 042: Dazu kommen die Pflichtprüfungen je Produkt (`platforms.produkt_pruefungen`), genau die Befehle der CI des Produkts. Sie laufen bei jeder Story mit
Arbeitsbaum im Produkt, auch ohne Kriterium, und zählen für das Tor wie Kriterien (Schlüssel `pflicht:<id>`, Version 0). Eine Prüfung mit
`konfiguration_hauptzweig` bekommt diese Datei aus dem Hauptzweig des Produkts (`--config`), nicht aus dem Story-Commit.

Eintrag 052, Teil D: Prüfungen mit `nur_vor_zustimmung` laufen nur vor einer Zustimmung des Architekten (`vor_zustimmung` je Produkt), auf genau dem Commit
der Version, ohne Story (`commit_pruefen`, Takt-Schritt `zustimmungslauf` in `zustimmung.py`), nie als Kriterium oder Pflicht je Story.
Eintrag 054: Messen lässt sie sich mit einem Messlauf (`messlauf.py`, Takt-Schritt `messlauf`) auf dem HEAD des Arbeitsbaums einer Story, auf demselben Weg
(`commit_pruefen`); ein Messlauf zählt nie für das Tor oder die Abnahme und für `zustimmen` nur als grüner voller Lauf am identischen Commit mit derselben
Prüfungsdefinition (S-702 e). `unittest_befund` liest dafür Zahlen und Namen der roten Tests.
Patch 0.16.3, Teil 2 (OPL-53, Teilmessung): Bei einer Suite mit `python3 -m pytest` kann ein Messlauf eine Auswahl von Testdateien oder Testknoten
messen (`auswahl_pruefen`, `commit_pruefen` mit `auswahl`); `pytest_befund` liest Zahlen und Testknoten mit Ergebnis.
Patch 0.16.5 (OPL-53, Teil 3, neue Testfälle): Der Messlauf mit pytest sammelt danach in derselben Sandbox die neuen Testfälle der Story (`--collect-only`
auf dem Story-Commit und dem merge-base mit dem Hauptzweig) und ordnet sie ein (`commit_pruefen` mit `neue_faelle`, `neue_einordnen`); nur ein Hinweis.

Der Takt startet `ausfuehren` (`im_takt` sagt, wann), `backlog.team_pruefung` fragt `tor`. Dieses Modul importiert `backlog` nicht.
"""
import contextlib
import ctypes
import errno
import fnmatch
import functools
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path, PurePosixPath

import bus
import ergebnisse
import kern
import kernbudget
import konsequenzautomat
import parallel_suite
import plattformschalter
import pruefumgebung
import sicherung
import spur

MECHANISCH = ("test", "linter", "schema")
# Feste Liste im Code. Dieselbe steht im Linter (LR22), test_prueflauf vergleicht beide.
PRAEFIXE = {
    "test": (("python3", "-m", "unittest"), ("python3", "-m", "pytest"), ("npm", "test"), ("npm", "run", "test")),
    "linter": (("python3", "-m", "ruff", "check"), ("python3", "-m", "flake8"), ("npm", "run", "lint")),
    "schema": (("python3", "-m", "jsonschema"), ("check-jsonschema",)),
}
ZEITLIMIT_MAX = 3600
# Eintrag 042 (Prüfung, Befund 4): Gründe, die der T-UT nicht beheben kann. Dann geht die Story nicht zurück, und Gruender hört es einmal je Grund.
INFRA = {"sandbox_fehlt", "pruefumgebung_fehlt", "pruefumgebung_veraltet", "pruefumgebung_falsches_python", "keine_sperrdatei", "umgebung_unbekannt",
         "konfiguration_fehlt", "kein_hauptzweig", "produkt_nicht_sauber", "befehl_fehlt", "pruefung_unbekannt", "pruefung_falsche_art", "export_fehlgeschlagen",
         "start_fehlgeschlagen"}
# Eintrag 054: Infrastruktur eines Suitenlaufs über `commit_pruefen` (Zustimmungslauf und Messlauf). `lauf_abgebrochen`: Der Takt brach während des Laufs ab.
# `lauf_ohne_wirkung`: Der Takt konnte die Anforderung MAX_VERSUCHE-mal nicht ausführen. Hier, damit `messlauf` `zustimmung` nicht importiert.
SUITE_INFRA = frozenset(INFRA | {"lauf_abgebrochen", "lauf_ohne_wirkung", "einstufung_ungueltig"})  # U13bd: EINSTUFUNG_UNGUELTIG
# S-824 (F-231:k1): Ein Zeitlimit ist nur mit Lastnachweis Infrastruktur (die Plattform hat die Überlast belegt). Ohne Nachweis bleibt es rot.
LAST_GRUENDE = frozenset({"zeitlimit"})
NEUMESSUNG_MAX = 1  # Neumessungen am selben Commit wegen Last, höchstens eine.


def lastnachweis_gueltig(lastnachweis):
    """S-824 (FR-318, H2), Z-44 (S-865): Ein Lastnachweis ist nur die Kennung LS-n eines Eintrags des Lastschreibers, dessen 1-Minuten-Last über der
    Schwelle aus `platforms.lastnachweis_schwelle_last1` liegt (`lastschreiber.ls_gilt`). Ohne Schwelle, mit unbekanntem LS-n oder mit `True`, "false" und
    allem anderen gilt keiner (fail-closed); ein Zeitlimit bleibt dann rot."""
    if not isinstance(lastnachweis, str) or not lastnachweis.startswith("LS-") or not (lastnachweis[3:].isascii() and lastnachweis[3:].isdigit()):
        return False
    import lastschreiber  # spät: nur für ein Zeitlimit
    return lastschreiber.ls_gilt(lastnachweis)


def suite_infra_grund(grund, lastnachweis=False):
    """True, wenn `grund` Infrastruktur eines Suitenlaufs ist: ein Grund aus SUITE_INFRA, oder ein Zeitlimit mit Lastnachweis."""
    return grund in SUITE_INFRA or (lastnachweis_gueltig(lastnachweis) and grund in LAST_GRUENDE)


def neumessung_erlaubt(grund, lastnachweis=False, bisherige_neumessungen=0):
    """True, wenn am selben Commit neu gemessen werden darf: Der Grund ist lastbedingt (Zeitlimit mit Lastnachweis) und es gab noch keine Neumessung
    wegen Last. Die übrigen Infrastrukturgründe bleiben bei ihrer bisherigen Regel und sind hier nicht betroffen. Den Zähler bestimmt die Plattform aus
    den Messläufen am Commit (`messlauf._last_neumessung`); ein Zähler, der keine ganze Zahl ab 0 ist, erlaubt nichts (fail-closed)."""
    if grund not in LAST_GRUENDE or type(bisherige_neumessungen) is not int or bisherige_neumessungen < 0:
        return False
    return lastnachweis_gueltig(lastnachweis) and bisherige_neumessungen < NEUMESSUNG_MAX


def bericht_blockiert(suite, ergebnis, auswahl_der_story, grund="", lastnachweis=False):
    """True, wenn ein Lauf den Bericht blockiert: nur ein nicht grüner Lauf einer Suite aus der Auswahl der Story, und nicht, wenn er Infrastruktur ist.
    FR-318 (H1): Ist die Auswahl leer, blockiert jeder nicht grüne Lauf, der keine Infrastruktur ist (fail-closed)."""
    auswahl = set(auswahl_der_story or ())
    if ergebnis == "gruen" or (auswahl and suite not in auswahl):
        return False
    return not suite_infra_grund(grund, lastnachweis)


ROT_MAX = 3  # Nicht-Grün in Folge, danach gibt der Takt die Story nicht mehr zurück und meldet an Stab und T-PO.
AUSGABE_MAX = 4000  # Zeichen, das Ende der Ausgabe: Dort stehen Fehler und Summe.
AUSGABE_DATEI_MAX = 50 * 1024 * 1024  # Wer mehr schreibt, wird beendet: Das Temp soll die Platte nicht füllen.
PFAD = "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"  # Fest, nicht aus der Umgebung des Takts.
SANDBOX_EXEC = "/usr/bin/sandbox-exec"
# U5a (Umzug WSL): Unter `wsl` leer überdeckt (Positivliste, nicht nach Dateisystemtyp): Windows-Laufwerke, WSLg und die Werkzeuge der Interop.
WSL_ORDNER = ("/mnt", "/mnt/wsl", "/mnt/wslg", "/usr/lib/wsl")
# U5a: Größe jeder tmpfs in bwrap, in Bytes (Festlegung des Architekten, auf WSL zu messen in U5b). Ohne Grenze füllte ein Test den Speicher des Rechners.
TMPFS_MAX = 64 * 1024 * 1024
# U6c (k2): Rechte der Ordner, die bwrap in einer Lesesperre für einen Einhängepunkt anlegt: nur durchqueren, nicht auflisten, auch nicht als Eigentümer
# (bwrap legt sie als der Nutzer an). Wie Seatbelt, das dort nur die Metadaten der Vorfahren erlaubt.
VORFAHR_RECHTE = "0111"
# U6c (k3): Unter bwrap baut `--dev /dev` das Verzeichnis neu (eigenes /dev/shm). Dort legt der Prüflauf keinen Arbeitsordner ab (`_temp_ort`).
GERAETE = Path("/dev")
TEMP_AUSWEICH = Path("/tmp")
# Python isoliert, nur bei linter und schema: ohne Arbeitsordner in sys.path. -I überliest die PYTHON*-Variablen, darum ohne Bytecode (-B) und ungepuffert (-u) ausdrücklich.
ISOLIERT = ("-I", "-B", "-u")
NACHLAUF_GNADE_S = 0.5  # So lange darf ein Prozess der Sandbox nach dem Ende noch sterben (Opfer des Gruppen-SIGKILL), bevor er als überlebend zählt.
NACHLAUF_MAX_S = 3  # So lange wird gesucht und beendet. Wer dann noch lebt, startet sich schneller neu, als er gefunden wird. Ergebnis bleibt `fehler`.
# U6a (Umzug WSL): Nachlauf unter bwrap. Das Trampolin legt nach dem Ende des Befehls NACHLAUF_DATEI in `platz` an und wartet, bis die Plattform von außen
# freigibt (die Marke ist nur lesend eingebunden). Es entscheidet nichts.
# U6h (Befund WSL 12.12.): Das Trampolin wartet ohne eigenen Kindprozess. Bis U6g startete es in der Warteschleife je 0,05 s ein `/bin/sleep` in der Gruppe
# von T; `_nachlauf_bwrap` beendete es still, T startete das nächste, und der Lauf war fast immer `prozess_ueberlebt`. Jetzt blockiert T in `read`, einem
# eingebauten Befehl der Shell ohne fork, auf der FIFO NACHLAUF_WEITER in der Marke. Der Wächter legt sie vor dem Start an (`_Nachlauf.anlegen`); die
# Freigabe öffnet sie O_RDWR|O_NONBLOCK, schreibt NACHLAUF_FREIGABE und hält den Deskriptor bis zum Ende des Laufs offen (`_freigeben`,
# `_freigabe_schliessen`), damit das Byte auch dann ankommt, wenn T die FIFO erst nach der Freigabe öffnet. Fehlt die FIFO, endet `read` sofort mit
# Fehler und T mit dem Code des Befehls; ohne Freigabe ist das nie grün (`_Nachlauf.ende`).
NACHLAUF_PROBE_SCHRITTE = 100  # S-1702: Obergrenze der Probe, so oft sieht Fall 1 nach der neuen Session; danach ist sie rot.
NACHLAUF_PROBE_PAUSE_S = "0.05"  # Abstand der Blicke, als Argument von /bin/sleep
NACHLAUF_DATEI = "nachlauf"
NACHLAUF_WEITER = "weiter"
NACHLAUF_FREIGABE = b"\n"  # ein Byte, eine Zeile: `read` kehrt zurück, auch wenn der Deskriptor der Freigabe noch offen ist
PROC = Path("/proc")
TRAMPOLIN = 'p=$1; m=$2; shift 2; "$@"; c=$?; : > "$p/nachlauf"; read _ < "$m/weiter"; exit "$c"'
NAME =re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
DATEI = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,63}(/[A-Za-z0-9_][A-Za-z0-9._-]{0,63}){0,7}")  # Relativer Pfad im Produkt, ohne `..` und ohne versteckte Teile.
PFLICHT = "pflicht:"
BEISPIELPRODUKT_SCHALTER = plattformschalter.BEISPIELPRODUKT  # RS-14: Schalter des Gründers, nur in `pflicht` ausgewertet
RUFF = ("python3", "-m", "ruff", "check")
STORY = re.compile(r"S-[0-9]{1,9}")
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
UNITTEST = ("python3", "-m", "unittest")
PYTEST = ("python3", "-m", "pytest")
# S-431 (G-64, T-100): Teilmessung mit unittest. Der Läufer setzt den Startordner vorn in den Importpfad, wie `discover` es tut, und lädt die Namen; über
# `-c`, weil die Sandbox den Ordner der Plattform nicht lesen darf. `-v` nennt in der Ausgabe jeden Test mit Ergebnis.
# S-1347: Liegt neben dem Baum der Umfang der Linux-Einstufung (EINSTUFUNG_DATEI), lässt die Auswahl dieselben Dateien und Tests weg wie EINSTUFUNG_LAEUFER,
# nach denselben Regeln (_EINSTUFUNG_REGELN). Ohne die Datei läuft sie wie bisher. Bleibt nach dem Weglassen kein Test, ist der Lauf rot.
# Beide Läufer importieren json und unittest ohne den Baum im Importpfad.
_EINSTUFUNG_IMPORTE = """\
import os, sys
pfad = sys.path[:]
sys.path = [p for p in sys.path if p and os.path.abspath(p) != os.getcwd()]
import json, unittest
sys.path = pfad
"""
_EINSTUFUNG_REGELN = """\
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

def flach(teil):
    for t in teil:
        if isinstance(t, unittest.TestSuite):
            yield from flach(t)
        else:
            yield t

def melden():
    print("Linux-Einstufung %s (Firmenstand): %d Dateien und %d Tests ausgeschlossen" % (umfang["kennung"], len(aus), len(ohne)), file=sys.stderr)

"""
UNITTEST_AUSWAHL = _EINSTUFUNG_IMPORTE + """\
start, namen = sys.argv[1], sys.argv[2:]
sys.argv = ["python3 -m unittest"]
sys.path.insert(0, os.path.abspath(start))
einstufung = os.path.join(os.pardir, "einstufung.json")
if not os.path.exists(einstufung):
    unittest.main(module=None, argv=["python3 -m unittest", "-v", *namen])
with open(einstufung, encoding="utf-8") as datei:
    umfang = json.load(datei)
""" + _EINSTUFUNG_REGELN + """\
bleiben = [n for n in namen if ort(os.path.join(start, n.split(".")[0] + ".py")) not in aus]
faelle = [t for t in flach(unittest.TestLoader().loadTestsFromNames(bleiben)) if t.id() not in ohne]
if not faelle:
    raise AssertionError("Linux-Einstufung: die Auswahl liefert keinen Test")
melden()
ergebnis = unittest.TextTestRunner(verbosity=2, warnings=None if sys.warnoptions else "default").run(unittest.TestSuite(faelle))
sys.exit(0 if ergebnis.wasSuccessful() else 1)
"""
UNITTEST_METHODE = "test"  # wie `unittest.TestLoader.testMethodPrefix`
# U13bb (Umzug WSL, F1 = (b), Eintrag 115): Unter linux und wsl läuft eine Pflicht-Suite des Produkts organisation (`vor_zustimmung`, Form `unittest discover`)
# über `commit_pruefen` (Messlauf, Zustimmungslauf) nicht mehr samt der Mac-Liste, sondern nach der Linux-Einstufung aus U14a/U14ba je Suite (Eintrag mit
# `bleibt_auf_dem_mac` und `ohne`: die Datei oder ihre `tests` fallen weg; mit `mit`: die Namen aus `linux_ohne`). Seit U13bd rechnet die Plattform den Umfang
# aus dem Firmenstand (`einstufung_umfang`), der Läufer EINSTUFUNG_LAEUFER sammelt danach selbst. Die Definition behält Befehl und Felder; nur die Kopie für
# den Lauf trägt EINSTUFUNG_FELD. Bis U17n lief die Suite dann seriell. Seit U17n verteilt `parallel_suite.laufen` sie mit `prozesse` und dem Umfang des
# Firmenstands (`einstufung`). Seriell läuft der Läufer der Einstufung nur noch dort, wo die Verteilung None liefert. Ohne den Sammler im Commit läuft die
# ganze Suite wie bisher, also strenger, nie weniger.
# Unter macos und bei unbekannter Betriebsart ändert sich nichts. Eine Teilmessung (`auswahl`) bleibt UNITTEST_AUSWAHL; seit S-1347 bekommt sie denselben
# Umfang neben den Baum gelegt.
EINSTUFUNG_ARTEN = ("linux", "wsl")
EINSTUFUNG_FELD = "einstufung"  # nur in der Kopie für einen Lauf (`_einstufung`), nie im Modell
EINSTUFUNG_SAMMLER = "plattformen/linux_voll/linux_voll_lauf.py"
# U13bd (Nachbesserung U13bb nach blinder Prüfung, Festlegungen 1 und 4): Den Umfang der Einstufung bestimmt der Firmenstand, nicht der geprüfte Commit.
# Die Plattform rechnet je Lauf die Ausschlüsse aus der Mac-Liste des laufenden Modells (`kern.modell()`, `macos_tests`) nach den Regeln des Sammlers der
# laufenden Firma (EINSTUFUNG_FIRMA: `befunde`, `ausschluss`, `_discover`) aus (`einstufung_umfang`) und legt sie als EINSTUFUNG_DATEI neben den Export,
# außerhalb des Baums. Der Läufer liest nur diese Datei und sammelt selbst; Sammler, Modell und Mac-Liste des Commits liest er nicht. Wie bei Eintrag 042
# (`_konfiguration`) schaltet so eine Änderung im Story-Commit keinen Test ab. Der Sammler im Commit (`_sammler_im_commit`) zeigt nur noch an, dass der
# Commit die Linux-Einstufung kennt; sein Inhalt zählt nicht, also führt auch ein älterer Sammler nie zu Rot. Ist die Einstufung der Firma ungültig, läuft
# die ganze Suite (strenger). Der Läufer schreibt den Umfang als Zeile `Linux-Einstufung <Kennung> (Firmenstand): …` in die Ausgabe.
# U13bf (blinde Prüfung von U13bd): Der Commit bestimmt nicht, worauf ein ausgeschlossener Pfad zeigt. Ist ein ausgeschlossener Pfad im exportierten Baum
# selbst ein Link oder liegt er unter einem Link, endet der Läufer rot, bevor er sammelt (Weigerung, nie ein kleinerer Umfang). Verglichen wird mit dem
# aufgelösten Ordner und dem Namen der Datei selbst (`ort`), nicht mit dem Ziel eines Links: Eine andere Datei fällt so nie weg. Start, Top und Muster
# kommen aus der Definition des Firmenstands (`einstufung_umfang`), nicht aus der des Commits.
EINSTUFUNG_FIRMA = Path(__file__).resolve().parent / "linux_voll" / "linux_voll_lauf.py"
EINSTUFUNG_DATEI = parallel_suite.EINSTUFUNG_DATEI  # "einstufung.json"; U17n: derselbe Name für den seriellen Läufer und jeden verteilten Prozess
EINSTUFUNG_UNGUELTIG = "einstufung_ungueltig"  # die Einstufung der Firma wurde zwischen Auswahl und Lauf ungültig: kein Urteil über den Commit
EINSTUFUNG_LAEUFER = _EINSTUFUNG_IMPORTE + """\
kennung = sys.argv[1]
sys.argv = ["python3 -m unittest"]
with open(os.path.join(os.pardir, "einstufung.json"), encoding="utf-8") as datei:
    umfang = json.load(datei)
if umfang.get("kennung") != kennung:
    raise AssertionError("Linux-Einstufung: Umfang zu einer anderen Kennung")

""" + _EINSTUFUNG_REGELN + """\
class Lader(unittest.TestLoader):
    def _match_path(self, path, full_path, pattern):
        return ort(full_path) not in aus and super()._match_path(path, full_path, pattern)

top = os.path.abspath(umfang["top"])
if top not in sys.path:
    sys.path.insert(0, top)
faelle = [t for t in flach(Lader().discover(os.path.abspath(umfang["start"]), pattern=umfang["muster"], top_level_dir=top)) if t.id() not in ohne]
if not faelle:
    raise AssertionError("Linux-Einstufung: " + kennung + " liefert keinen Test")
melden()
ergebnis = unittest.TextTestRunner(warnings=None if sys.warnoptions else "default").run(unittest.TestSuite(faelle))
sys.exit(0 if ergebnis.wasSuccessful() else 1)
"""
# Patch 0.16.3, Teil 2 (OPL-53, Richtung Gruender 2026-11-16: „der messlauf muss entsprechend so bedient werden können, dass nur Teiltest ausgeführt werden“):
# Auswahl eines Messlaufs, deterministisch geprüft (`auswahl_pruefen`). Ein Eintrag ist `<datei>`, `<datei>::<name>` oder `<datei>::<Klasse>::<name>`.
AUSWAHL_MAX = 20
AUSWAHL_LAENGE = 300  # Zeichen je Eintrag
AUSWAHL_ZEICHEN = re.compile(r"[A-Za-z0-9._/:\[\]-]+")  # alles andere (Leerraum, Shell-Zeichen, `=`, `@`, `*`, …) verweigert `auswahl_zeichen`
AUSWAHL_NAME = re.compile(r"[A-Za-z0-9_\[\]-]+")
AUSWAHL_MODI = ("100644", "100755")  # nur gewöhnliche Dateien im Commit (Prüfung zu Teil 2, Befund 4), kein Link
JUNIT_DATEI, JUNIT_MAX = "junit.xml", 20_000_000  # S-535: JUnit-XML eines Messlaufs zu einem Kriterium, höchstens so viele Bytes
AUSWAHL_SCHALTER = ("-q", "-rA")  # nach der Auswahl: knapp, und die Kurzübersicht nennt jeden Test mit Ergebnis (übersprungene gefaltet nach Ort)
_RAN = re.compile(r"Ran (\d+) tests? in ")  # Summe von unittest (Teil D, unittest_summe)
_KOPF = re.compile(r"(FAIL|ERROR): (.+)")  # Kopfzeile eines roten Tests bei unittest (Eintrag 054, unittest_befund)
_ZAHL = re.compile(r"(failures|errors|skipped|expected failures|unexpected successes)=(\d+)")
BEFUND_NAMEN_MAX = 100
BEFUND_NAME_LAENGE = 200
BEFUND_ZEILE_MAX = 4096  # Bytes je gelesenem Stück; eine längere Zeile zählt nur mit ihrem Anfang
BEFUND_KNOTEN_MAX = 500  # Testknoten mit Ergebnis je Teilmessung (Patch 0.16.3, Teil 2)
# Summe und Kurzübersicht von pytest (Patch 0.16.3, Teil 2, `pytest_befund`; dieselbe Summe liest `zaehlung.summe` über `pytest_summenzeile`):
# `1 failed, 2 passed, 1 skipped, 3 deselected, 1 xfailed in 0.12s`, auch zwischen `=`. Prüfung zu Teil 2, Befund 1: pytest 9 zählt Unter-Tests (`subTest`,
# Fixture `subtests`) mit einer Art aus zwei Wörtern (`2 subtests passed`); rote Unter-Tests zählen bei `failed`, übersprungene bei `skipped`.
_PYTEST_SUMME = re.compile(r"((?:\d+ [a-z]+(?: [a-z]+)?(?:, )?)+|no tests ran) in \d+(?:\.\d+)?s(?: \(.*\))?")
_PYTEST_TEIL = re.compile(r"(\d+) (subtests passed|passed|failed|errors?|skipped|xfailed|xpassed|deselected)\b")
_PYTEST_ARTEN = ("passed", "failed", "error", "skipped", "xfailed", "xpassed")  # zusammen `tests`: die Ergebnis-Meldungen, nicht die Testfunktionen
_PYTEST_UEBERSICHT = re.compile(r"=+ short test summary info =+")
_PYTEST_KNOTEN = re.compile(r"(PASSED|FAILED|ERROR|XFAIL|XPASS|SKIPPED) (?:at (?:setup|teardown) of )?(.+)")
# Unter-Test (pytest 9): `SUBFAILED[text] (i=1) <knoten> - <meldung>`; die Beschreibung kann Leerzeichen tragen, darum am Knoten (Pfad auf .py) verankert.
_PYTEST_UNTER = re.compile(r"SUB(FAILED|XFAIL|SKIPPED|PASSED)(.*?) ((?:[^\s/]+/)*[^\s/]+\.py(?:::.*| - .*)?)")
# Gefaltete Übersprünge: `SKIPPED [n] <datei>:<zeile>: <grund>`; das Wort nimmt pytest vom ersten Übersprung, also auch `SUBSKIPPED[text] (i=1) [n] …`.
_PYTEST_SKIP = re.compile(r"(?:SUB)?SKIPPED.*? \[(\d+)\] (\S+?):? .*")
_PYTEST_ERGEBNIS = {"PASSED": "passed", "FAILED": "failed", "ERROR": "error", "XFAIL": "xfail", "XPASS": "xpass", "SKIPPED": "skipped"}
# Patch 0.16.5 (OPL-53, Teil 3, Richtung Gruender 2026-11-16: „Wenn neue Tests benötigt werden, sollen die Teams das entsprechend vorschlagen können und die
# Plattform prüft das entsprechend und nimmt die neuen Fälle mit auf.“): neue Testfälle im Messlauf (`neue_faelle`). Gesammelt wird mit `--collect-only`
# und absoluter Ausführlichkeit: Ein `-q` aus `addopts` machte mit einem zweiten `-q` die Form `<datei>: <n>` ohne Knoten (pytest 9.2).
# Nachtrag (blinde Prüfung, M1): `--continue-on-collection-errors`, damit eine nicht sammelbare Datei nicht alle neuen Fälle verdeckt; pytest endet dann mit
# Exit 1 und nennt in der Kurzübersicht `ERROR <datei>` (Grund `nicht_sammelbar` je Datei).
SAMMELN_SCHALTER = ("--collect-only", "--verbosity=-1", "--continue-on-collection-errors")
SAMMELN_OHNE_ABWAHL = ("-m", "")  # nur beim Sammeln der geänderten Dateien: Ein `-m` aus `addopts` wählte neue Fälle sonst schon dort ab
SAMMELN_MAX_S = 120  # je Sammeln; zusammen nie über das, was das Zeitlimit der Suite nach dem Lauf übrig lässt
SAMMELN_MIN_S = 5  # weniger Rest: kein Sammeln, Hinweis `sammeln_zeitlimit`
SAMMELN_KNOTEN_MAX = 20000
NEU_DATEIEN_MAX = 50  # geänderte Testdateien je Messlauf; mehr: Hinweis `zu_viele_dateien`
NEU_LISTE_MAX = 100  # Einträge in `neu_befund` und `neu_nicht_gemessen`; die Zählung in `neu_gruende` bleibt vollständig
NEU_GRUENDE = ("nicht_gesammelt", "uebersprungen", "xfail", "abgewaehlt", "nicht_gelaufen")  # Befund; dazu `nicht_gemessen` als Hinweis
NICHT_SAMMELBAR = "nicht_sammelbar"  # je Datei, nicht je Knoten (Nachtrag, M1): ihre Knoten kennt niemand
NEU_KEINE_TESTDATEI = ("conftest.py", "__init__.py")
_VERBOSITAET = re.compile(r"-q+|-v+|--quiet|--verbose|--verbosity=.*")
_GESAMMELT = re.compile(r"(?:(?:\d+/)?\d+ tests? collected|no tests collected)(?: \((\d+) deselected\))?(?:, (\d+) errors?)? in \d+(?:\.\d+)?s(?: \(.*\))?")
_SAMMEL_FEHLER = re.compile(r"ERROR (\S+?\.py)(?: - .*)?")  # in der Kurzübersicht des Sammelns: eine Datei, die pytest nicht sammeln konnte
_GESAMMELT_ZAHL = re.compile(r"(\d+)(?:/\d+)? tests? collected")
_KNOTEN_ZEILE = re.compile(r"[^\s:]+::\S.*")


class _Fehler(Exception):
    """Ein Prüflauf ohne Urteil: Ergebnis `fehler` mit diesem Grund."""

    def __init__(self, grund, detail=""):
        super().__init__(grund)
        self.grund = grund
        self.detail = detail  # U6g: kurzer Detailcode nur für die Diagnose (`_nachlauf_bwrap`); am Grund ändert er nichts


# --- Modell ---------------------------------------------------------------

def befehl_erlaubt(art, befehl):
    """Liste aus Wörtern, beginnt mit einem Präfix der Art. Ein Wort je Argument, keine Shell."""
    if not isinstance(befehl, list) or not befehl or not all(isinstance(t, str) and t and "\0" not in t for t in befehl):
        return False
    return any(tuple(befehl[:len(p)]) == p for p in PRAEFIXE.get(art, ()))


def konfiguration_gueltig(eintrag):
    """Eintrag 042: `konfiguration_hauptzweig` nur bei Ruff und nur als relativer Pfad."""
    datei = eintrag.get("konfiguration_hauptzweig")
    if datei is None:
        return True
    return (isinstance(datei, str) and DATEI.fullmatch(datei) is not None and eintrag.get("art") == "linter" and isinstance(eintrag.get("befehl"), list)
            and tuple(eintrag["befehl"][:len(RUFF)]) == RUFF)


def _gueltig(eintrag):
    zeit = eintrag.get("zeitlimit_s")
    return (isinstance(eintrag.get("id"), str) and NAME.fullmatch(eintrag["id"]) is not None and eintrag.get("art") in PRAEFIXE
            and befehl_erlaubt(eintrag["art"], eintrag.get("befehl")) and not isinstance(zeit, bool) and isinstance(zeit, int) and 1 <= zeit <= ZEITLIMIT_MAX
            and (eintrag.get("umgebung") is None or (pruefumgebung.gueltig(eintrag.get("umgebung")) and eintrag["befehl"][0] == "python3"))
            and konfiguration_gueltig(eintrag) and parallel_suite.konfiguration_gueltig(eintrag)  # S-425: `prozesse` (LR22)
            and eintrag.get("nur_vor_zustimmung", True) is True)  # Eintrag 052, Teil D: nur fehlend oder true (LR22)


def pruefungen(m):
    """Gültige benannte Prüfungen {id: Eintrag}. Was der Linter (LR22) rot meldet oder doppelt ist, fehlt hier: Es läuft nie."""
    roh = [e for e in ((m.get("platforms") or {}).get("pruefungen") or []) if isinstance(e, dict)]
    zahl = {}
    for eintrag in roh:
        zahl[eintrag.get("id")] = zahl.get(eintrag.get("id"), 0) + 1
    return {e["id"]: e for e in roh if _gueltig(e) and zahl[e["id"]] == 1}


def definition_sha(eintrag):
    """S-702 (e): Prüfsumme einer Prüfungsdefinition in fester Form. Leer ohne Definition; leer wird nie übernommen."""
    if not eintrag:
        return ""
    return hashlib.sha256(json.dumps(eintrag, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def nur_vor_zustimmung(eintrag):
    """Eintrag 052, Teil D: eine Prüfung, die nur vor der Zustimmung läuft, nie als Kriterium oder Pflicht je Story; messen lässt sie sich mit einem Messlauf
    (Eintrag 054)."""
    return eintrag.get("nur_vor_zustimmung") is True


def pruefung_aufteilen(pruefung):
    """S-826: `<prüfung>@<auswahl>[,<auswahl>]` → (prüfung, [auswahl]); ohne `@` ist die Auswahl leer."""
    name, _, rest = pruefung.partition("@")
    return name.strip(), [a.strip() for a in rest.split(",") if a.strip()]


def pruefung_pruefen(pruefart, pruefung, m):
    """Für `kriterium_setzen`: Die Prüfung muss es im Modell geben, mit derselben Art, und darf nicht nur vor der Zustimmung laufen (nie als Kriterium oder
    Pflicht je Story; messen lässt sie sich mit einem Messlauf, Eintrag 054)."""
    passend = sorted(k for k, e in pruefungen(m).items() if e["art"] == pruefart and not nur_vor_zustimmung(e))
    if not isinstance(pruefung, str) or not pruefung.strip():
        raise kern.Verweigert("pruefung_fehlt", erlaubt=passend)
    name, auswahl = pruefung_aufteilen(pruefung)
    nur_mit = {i for liste in messlauf_nur_mit_auswahl(m).values() for i in liste}
    if name in nur_mit:  # S-826 (F-233:k1): eine pytest-Prüfung aus messlauf_nur_mit_auswahl gilt als Kriterium nur mit Auswahl, `<prüfung>@<datei>[,<datei>]`
        eintrag = pruefungen(m)[name]
        if eintrag["art"] != pruefart:
            raise kern.Verweigert("pruefung_falsche_art", art=eintrag["art"], erlaubt=passend)
        if not auswahl:
            raise kern.Verweigert("pruefung_pytest_ohne_auswahl", pruefung=name, erlaubt=passend,
                                  vorschlag=f"{name}@{testordner(eintrag)}/tests/<testdatei>.py (Testdateien oder Knoten, höchstens {AUSWAHL_MAX})")
        auswahl_pruefen(auswahl, eintrag)
        return
    eintrag = pruefungen(m).get(pruefung)
    if eintrag is None:
        raise kern.Verweigert("pruefung_unbekannt", erlaubt=passend)
    if nur_vor_zustimmung(eintrag):
        raise kern.Verweigert("pruefung_nur_vor_zustimmung", erlaubt=passend)
    if eintrag["art"] != pruefart:
        raise kern.Verweigert("pruefung_falsche_art", art=eintrag["art"], erlaubt=passend)


def produkt_pruefungen(m):
    """Eintrag 042: {produkt: [id]} aus `platforms.produkt_pruefungen`. Eine unbekannte id bleibt drin: Ihr Lauf endet mit `pruefung_unbekannt`, also nie grün.
    Eintrag 052, Teil D (harte Anforderung 3): Eine Prüfung mit `nur_vor_zustimmung` ist nie Pflicht je Story, sonst hielte ROT_MAX jede Story an. Sie fällt hier
    heraus, also auch in `pflicht` und in `zustimmung._pflicht_gruen` (der Linter meldet sie in LR25)."""
    ergebnis, bekannt = {}, pruefungen(m)
    for eintrag in ((m.get("platforms") or {}).get("produkt_pruefungen") or []):
        if not isinstance(eintrag, dict) or not isinstance(eintrag.get("produkt"), str) or not isinstance(eintrag.get("pruefungen"), list):
            continue
        liste = ergebnis.setdefault(eintrag["produkt"], [])
        liste += [i for i in eintrag["pruefungen"] if isinstance(i, str) and i not in liste and not nur_vor_zustimmung(bekannt.get(i) or {})]
    return ergebnis


def vor_zustimmung(m):
    """Eintrag 052, Teil D: {produkt: [id]} aus `vor_zustimmung` der Zeilen in `platforms.produkt_pruefungen`. Eine unbekannte id bleibt drin: Ihr Lauf endet
    mit `pruefung_unbekannt`, also nie grün."""
    ergebnis = {}
    for eintrag in ((m.get("platforms") or {}).get("produkt_pruefungen") or []):
        if not isinstance(eintrag, dict) or not isinstance(eintrag.get("produkt"), str) or not isinstance(eintrag.get("vor_zustimmung"), list):
            continue
        liste = ergebnis.setdefault(eintrag["produkt"], [])
        liste += [i for i in eintrag["vor_zustimmung"] if isinstance(i, str) and i not in liste]
    return ergebnis


def einstufung_gilt():
    """U13bb (F1): Läuft eine Pflicht-Suite hier nach der Linux-Einstufung? Wahr genau unter linux und wsl (EINSTUFUNG_ARTEN), bei jedem Aufruf neu gelesen
    (`kern.betriebsart`), ohne Cache und ohne Schalter. Eine unbekannte Betriebsart (`kern.Verweigert`) heißt nein: die ganze Suite, also strenger."""
    try:
        return kern.betriebsart() in EINSTUFUNG_ARTEN
    except kern.Verweigert:
        return False


def _sammler_im_commit(ordner, commit):
    """U13bb: Steht EINSTUFUNG_SAMMLER im Commit als gewöhnliche Datei (kein Link)? Jeder Zweifel, auch ein Fehler von git, heißt nein. U13bd: nur noch das
    Zeichen, dass der Commit die Linux-Einstufung kennt; sein Inhalt wird nicht gelesen."""
    try:
        liste = _git(ordner, "ls-tree", "--full-tree", commit, "--", EINSTUFUNG_SAMMLER)
    except (kern.Verweigert, OSError, subprocess.SubprocessError):
        return False
    kopf = liste.stdout.partition("\t")[0].split(" ") if liste.returncode == 0 else []
    return len(kopf) == 3 and kopf[0] in AUSWAHL_MODI and kopf[1] == "blob"


@functools.lru_cache(maxsize=1)
def _firmensammler():
    """U13bd: der Sammler der laufenden Firma (EINSTUFUNG_FIRMA) als Modul, nur für seine Regeln (`befunde`, `ausschluss`, `_discover`), nie der des Commits."""
    import importlib.util  # spät: nur unter linux und wsl gebraucht
    spec = importlib.util.spec_from_file_location("linux_voll_lauf_der_firma", EINSTUFUNG_FIRMA)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def einstufung_umfang(eintrag, firma=None):
    """U13bd (Festlegung 1): der Umfang der Suite `eintrag` nach der Linux-Einstufung des Firmenstands, {kennung, start, top, muster, dateien, tests}, sonst
    None. U13bf: Start, Top und Muster aus dem Befehl der Definition gleicher Kennung im laufenden Modell (`firma`, sonst `kern.modell()`), nicht aus
    `eintrag` (im Messlauf die Definition aus dem Modell des Commits): Ein `-s`, `-t` oder `-p` im Commit verkleinert den Umfang nicht. Kennt der
    Firmenstand die Kennung nicht, None. Die
    Ausschlüsse aus `macos_tests` des laufenden Modells, nie aus dem Commit: `dateien` relativ zur Wurzel, `tests`
    `<id>.<Klasse>.<methode>`, je sortiert; ohne Mac-Liste ist nichts ausgeschlossen (so streng wie die ganze Suite). None (dann die ganze Suite, strenger)
    bei anderem Befehl und bei jedem Befund der Einstufung."""
    try:
        sammler = _firmensammler()
        stand = firma if firma is not None else kern.modell()
        definition = pruefungen(stand).get((eintrag or {}).get("id"))  # U13bf: die Definition des Firmenstands, nicht die übergebene
        teil = sammler._discover((definition or {}).get("befehl"))
        liste = ((stand.get("platforms")) or {}).get("macos_tests") or []  # ohne Mac-Liste: nichts ausgeschlossen
        if teil is None or not isinstance(liste, list) or not all(isinstance(e, dict) for e in liste) or sammler.befunde(liste):
            return None
        dateien, tests = sammler.ausschluss(liste)
        wurzel = os.path.realpath(sammler.WURZEL)
        return {"kennung": eintrag["id"], "start": teil["start"], "top": teil["top"], "muster": teil["muster"],
                "dateien": sorted(os.path.relpath(d, wurzel) for d in dateien), "tests": sorted(tests)}
    except (OSError, ImportError, SyntaxError, KeyError, TypeError, AttributeError):  # fail-closed: die ganze Suite
        return None


def _einstufung(m, pruefung, baum, auswahl):
    """U13bb (F1 = (b)): das Modell für den Lauf von `pruefung` auf `baum`. Unverändert, außer unter linux und wsl (`einstufung_gilt`) für eine Suite aus
    `vor_zustimmung` des Produkts organisation in der Form `unittest discover`, mit dem Sammler im Commit: Dann trägt die Kopie ihrer Definition
    EINSTUFUNG_FELD mit der Kennung, und `_seriell_vorbereiten` startet EINSTUFUNG_LAEUFER, mit Auswahl (S-1347) UNITTEST_AUSWAHL mit demselben Umfang.
    Befehl, Zeitlimit und Umgebung bleiben, also auch `definition_sha`.
    U13bd: nur mit gültiger Einstufung des Firmenstands (`einstufung_umfang`), sonst die ganze Suite oder die ganze Auswahl."""
    if baum["grund"] or baum["produkt"] != plattformschalter.ORG_PRODUKT or pruefung not in vor_zustimmung(m).get(baum["produkt"], []):
        return m
    eintrag = pruefungen(m).get(pruefung)
    if (eintrag is None or unittest_teile(eintrag) is None or not einstufung_gilt() or not _sammler_im_commit(baum["ordner"], baum["commit"])
            or einstufung_umfang(eintrag) is None):
        return m
    platforms = m.get("platforms") or {}
    liste = [{**e, EINSTUFUNG_FELD: pruefung} if isinstance(e, dict) and e.get("id") == pruefung else e for e in platforms.get("pruefungen") or []]
    return {**m, "platforms": {**platforms, "pruefungen": liste}}


def messlauf_nur_mit_auswahl(m):
    """S-676: {produkt: [id]} aus `messlauf_nur_mit_auswahl` der Zeilen in `platforms.produkt_pruefungen`: Prüfungen außerhalb von `vor_zustimmung`, die nur
    ein Messlauf mit Auswahl misst. Fail-closed: Es zählt nur eine gültige pytest-Prüfung mit `nur_vor_zustimmung`."""
    ergebnis, bekannt = {}, pruefungen(m)
    for eintrag in ((m.get("platforms") or {}).get("produkt_pruefungen") or []):
        if not isinstance(eintrag, dict) or not isinstance(eintrag.get("produkt"), str) or not isinstance(eintrag.get("messlauf_nur_mit_auswahl"), list):
            continue
        liste = ergebnis.setdefault(eintrag["produkt"], [])
        liste += [i for i in eintrag["messlauf_nur_mit_auswahl"]
                  if isinstance(i, str) and i not in liste and ist_pytest(bekannt.get(i)) and nur_vor_zustimmung(bekannt[i])]
    return ergebnis


def ist_pytest(eintrag):
    """Patch 0.16.3, Teil 2: Eine Auswahl gibt es nur für eine Prüfung, deren Befehl mit `python3 -m pytest` beginnt."""
    return tuple((eintrag or {}).get("befehl", ())[:len(PYTEST)]) == PYTEST


def testordner(eintrag):
    """Patch 0.16.3, Teil 2: der Testordner einer pytest-Suite, abgeleitet aus ihrem Befehl, ohne Feld im Modell: der oberste Ordner jedes Pfads, den der
    Befehl nach `python3 -m pytest` nennt (Argumente ohne `-`, in der Form von DATEI). Bei coaseAI (`tests/unit`) ist das `tests`. Nennt der Befehl keinen
    oder mehr als einen Ordner, gibt es keine Auswahl (''). """
    ordner = {a.split("/")[0] for a in eintrag.get("befehl", ())[len(PYTEST):] if not a.startswith("-") and DATEI.fullmatch(a)}
    return ordner.pop() if len(ordner) == 1 else ""


def unittest_teile(eintrag):
    """S-431 (G-64, T-100): (Startordner, Muster) einer Suite `python3 -m unittest discover -s <ordner> [-t <ordner>] [-p <muster>]`
    (`parallel_suite.discover_teile`), sonst None. Nur für diese Form gibt es eine Auswahl: Aus ihr folgen Importpfad und Testdateien der Suite."""
    befehl = (eintrag or {}).get("befehl")
    teile = parallel_suite.discover_teile(list(befehl) if isinstance(befehl, (list, tuple)) else befehl)
    if teile is None:
        return None
    start = PurePosixPath(teile[0]).as_posix()
    return (start, teile[1]) if start == "." or DATEI.fullmatch(start) else None


def unittest_testdatei(datei, start, muster):
    """S-431: eine Testdatei, die `discover` der Suite laden würde und die sich als Modul nennen lässt: direkt im Startordner, `.py`, passend zum Muster."""
    pfad = PurePosixPath(datei)
    return pfad.parent.as_posix() == start and pfad.suffix == ".py" and pfad.stem.isidentifier() and fnmatch.fnmatch(pfad.name, muster)


def unittest_namen(auswahl):
    """S-431: die geprüfte Auswahl als Namen für unittest (`<modul>[.<Klasse>[.<methode>]]`). Ein Name, den ein anderer schon deckt, fällt weg: unittest
    liefe den Test sonst zweimal und zählte ihn doppelt."""
    namen = [".".join([PurePosixPath(teile[0]).stem, *teile[1:]]) for teile in (e.split("::") for e in sorted(set(auswahl)))]
    return [n for n in namen if not any(n.startswith(a + ".") for a in namen)]


def _auswahl_argumente(pruefung, programm, auswahl):
    """Die Argumentliste einer Teilmessung: bei pytest `-m pytest <auswahl> -q -rA`, bei unittest (S-431) der Läufer UNITTEST_AUSWAHL mit Startordner
    und Namen."""
    if ist_pytest(pruefung):
        return [programm, *PYTEST[1:], *auswahl, *AUSWAHL_SCHALTER]
    return [programm, "-c", UNITTEST_AUSWAHL, unittest_teile(pruefung)[0], *unittest_namen(auswahl)]


def _auswahl_eintrag(eintrag, ordner, muster=None):
    """Ein Eintrag der Auswahl, in fester Reihe der Gründe: Option, Pfad, Zeichen, Form, Testordner. Liefert den Dateiteil. `muster` (S-431, nur
    unittest): `ordner` ist dann der Startordner der Suite, Namen sind Bezeichner, eine Methode beginnt mit UNITTEST_METHODE (sonst liefe etwa
    `setUp` allein als grüner Test), und die Datei ist eine Testdatei der Suite (`unittest_testdatei`)."""
    if eintrag.startswith("-"):
        raise kern.Verweigert("auswahl_option", eintrag=eintrag)  # auch -k, --deselect, -p, -c, --rootdir
    if eintrag.startswith("/") or ".." in eintrag.split("::")[0].split("/"):
        raise kern.Verweigert("auswahl_pfad", eintrag=eintrag)
    if not AUSWAHL_ZEICHEN.fullmatch(eintrag):
        raise kern.Verweigert("auswahl_zeichen", eintrag=eintrag)
    datei, *namen = eintrag.split("::")
    if not DATEI.fullmatch(datei):
        raise kern.Verweigert("auswahl_pfad", eintrag=eintrag)
    if len(namen) > 2 or not all(AUSWAHL_NAME.fullmatch(n) for n in namen):
        raise kern.Verweigert("auswahl_knoten", eintrag=eintrag)
    if muster is not None:
        if not all(n.isidentifier() for n in namen) or (len(namen) == 2 and not namen[1].startswith(UNITTEST_METHODE)):
            raise kern.Verweigert("auswahl_knoten", eintrag=eintrag)
        if not unittest_testdatei(datei, ordner, muster):
            raise kern.Verweigert("auswahl_ausserhalb", eintrag=eintrag, testordner=ordner, muster=muster)
        return datei
    if not ordner or not datei.startswith(ordner + "/"):
        raise kern.Verweigert("auswahl_ausserhalb", eintrag=eintrag, testordner=ordner)
    return datei


def auswahl_pruefen(auswahl, eintrag):
    """Patch 0.16.3, Teil 2: prüft die Auswahl eines Messlaufs für die Prüfung `eintrag` deterministisch und liefert ihre feste Form: ohne Doppelte, sortiert
    (so vergleicht `messlauf` gleiche Auswahlen). Leer oder None: keine Auswahl, also []. Verweigert `auswahl_ungueltig` (`ursache`: keine_liste, oder
    eintrag_ungueltig für einen Eintrag, der kein Text, leer oder länger als AUSWAHL_LAENGE ist), `auswahl_zu_viele` (`hoechstens`), `auswahl_nicht_moeglich` (`pruefung`: Befehl weder `python3 -m pytest` noch `unittest discover` nach `unittest_teile`), je
    Eintrag `auswahl_option`, `auswahl_pfad` (absolut, `..`, kein relativer Pfad in der Form von DATEI), `auswahl_zeichen`, `auswahl_knoten` (nur
    `<datei>::<name>` oder `<datei>::<Klasse>::<name>` mit `[A-Za-z0-9_[]-]`), `auswahl_ausserhalb` (nicht unter dem Testordner der Suite, `testordner`).
    S-431, nur unittest: `<datei>::<Klasse>` oder `<datei>::<Klasse>::<test…>` mit Bezeichnern; die Datei liegt direkt im Startordner und passt zum
    Muster der Suite (`auswahl_ausserhalb` nennt dann auch `muster`).
    Dass die Dateien im Commit stehen, prüft `auswahl_dateien_pruefen`."""
    if auswahl is None or auswahl == []:
        return []
    if not isinstance(auswahl, list):
        raise kern.Verweigert("auswahl_ungueltig", ursache="keine_liste")
    for wert in auswahl:
        if not isinstance(wert, str) or not wert or len(wert) > AUSWAHL_LAENGE:
            raise kern.Verweigert("auswahl_ungueltig", ursache="eintrag_ungueltig")
    if len(auswahl) > AUSWAHL_MAX:
        raise kern.Verweigert("auswahl_zu_viele", hoechstens=AUSWAHL_MAX)
    teile = None if ist_pytest(eintrag) else unittest_teile(eintrag)
    if not ist_pytest(eintrag) and teile is None:
        raise kern.Verweigert("auswahl_nicht_moeglich", pruefung=(eintrag or {}).get("id", ""))
    ordner, muster = teile or (testordner(eintrag), None)
    for wert in auswahl:
        _auswahl_eintrag(wert, ordner, muster)
    return sorted(set(auswahl))


def auswahl_dateien(auswahl):
    """Die Dateien einer geprüften Auswahl, ohne Doppelte, sortiert."""
    return sorted({e.split("::")[0] for e in auswahl})


def auswahl_dateien_pruefen(produkt, commit, auswahl):
    """Patch 0.16.3, Teil 2: Jede Datei der Auswahl muss im gemessenen Commit als Datei stehen (`git ls-tree` im Produkt, über `_git` mit geprüfter
    Konfiguration), sonst `auswahl_datei_fehlt` (`datei`, `produkt`, `commit`). Git nicht lesbar: `auswahl_datei_fehlt` mit `ursache` git_fehler.
    Prüfung zu Teil 2, Befund 4: Als Datei zählt nur ein blob mit Modus 100644 oder 100755; ein symbolischer Link (120000, auch ein blob) verweigert
    `auswahl_datei_fehlt` mit `ursache` symlink, sonst sammelte pytest über ihn eine Datei, die kein Test ist."""
    dateien = auswahl_dateien(auswahl)
    if not dateien:
        return
    try:
        liste = _git(kern.home() / "produkte" / produkt, "ls-tree", "-z", "--full-tree", commit, *dateien)
    except (OSError, subprocess.SubprocessError):
        raise kern.Verweigert("auswahl_datei_fehlt", datei=dateien[0], produkt=produkt, commit=commit, ursache="git_fehler") from None
    if liste.returncode != 0:
        raise kern.Verweigert("auswahl_datei_fehlt", datei=dateien[0], produkt=produkt, commit=commit, ursache="git_fehler")
    da = {}
    for zeile in liste.stdout.split("\0"):
        kopf, _, pfad = zeile.partition("\t")
        if pfad and kopf.split(" ")[1:2] == ["blob"]:
            da[pfad] = kopf.split(" ")[0]
    for datei in dateien:
        if datei not in da:
            raise kern.Verweigert("auswahl_datei_fehlt", datei=datei, produkt=produkt, commit=commit)
        if da[datei] not in AUSWAHL_MODI:
            raise kern.Verweigert("auswahl_datei_fehlt", datei=datei, produkt=produkt, commit=commit, ursache="symlink" if da[datei] == "120000" else "modus")


def _beispielprodukte(m):
    """RS-14: die Namen aus `platforms.beispielprodukt_ohne_pflicht` des kompilierten Modells, nur bei genau `ein is True`, nicht leerer Liste aus Texten und
    ohne `organisation`; sonst leer. Zweite Prüfung neben `plattformschalter.laden`: Ein von Hand oder über einen anderen Weg geschriebenes `platforms`
    lockert nichts."""
    wert = (m.get("platforms") or {}).get(BEISPIELPRODUKT_SCHALTER)
    if not isinstance(wert, dict) or wert.get("ein") is not True:
        return frozenset()
    produkte = wert.get("produkte")
    if not isinstance(produkte, list) or not produkte or not all(isinstance(p, str) for p in produkte) or plattformschalter.ORG_PRODUKT in produkte:
        return frozenset()
    return frozenset(produkte)


def pflicht(baeume, m):
    """Eintrag 042: die Pflichtprüfungen der Produkte, in denen die Story einen Arbeitsbaum hat, als Kriterien ohne Eintrag.
    RS-14: Ein Arbeitsbaum in einem Beispielprodukt (`_beispielprodukte`, Schalter `beispielprodukt_ohne_pflicht` des Gründers, ausgeliefert aus) löst keine
    Pflichtkriterien aus. `organisation` bleibt immer unter Pflicht. Nur hier: `produkt_pruefungen`, `vor_zustimmung`, Vollmessung, Merge-Queue,
    `zustimmung._pflicht_gruen`, Messläufe und Fachreviews bleiben unverändert."""
    je_produkt, bekannt, beispiel = produkt_pruefungen(m), pruefungen(m), _beispielprodukte(m)
    return [{"schluessel": PFLICHT + pid, "version": 0, "pruefart": (bekannt.get(pid) or {}).get("art", ""), "pruefung": pid, "produkt": produkt}
            for produkt in sorted({b["produkt"] for b in baeume} - beispiel) for pid in je_produkt.get(produkt, [])]


def _paare(db, eintrag, baeume, m):
    """(Kriterium, Arbeitsbaum oder None) für jeden Lauf: mechanische Kriterien auf jedem Arbeitsbaum, Pflichtprüfungen auf denen ihres Produkts.
    S-536: Das Kriterium einer Pfadregel nur auf denen ihres Produkts; ohne einen solchen Baum auf allen."""
    import invarianten  # importiert dieses Modul
    paare = []
    for k in mechanische(db, eintrag["id"]):
        produkt = invarianten.regel_produkt(db, k)
        paare += [(k, b) for b in ([b for b in baeume if b["produkt"] == produkt] or baeume or [None])]
    return paare + [(k, b) for k in pflicht(baeume, m) for b in baeume if b["produkt"] == k["produkt"]]


def mechanische(db, story):
    """Aktuelle Kriterien der Story mit Prüfart test, linter oder schema."""
    zeilen = db.execute(
        """SELECT k.* FROM kriterien k JOIN (SELECT schluessel, MAX(version) AS v FROM kriterien WHERE eintrag = ? GROUP BY schluessel) n
           ON k.schluessel = n.schluessel AND k.version = n.v WHERE k.eintrag = ? ORDER BY k.schluessel""",
        (story, story),
    ).fetchall()
    return [dict(z) for z in zeilen if z["pruefart"] in MECHANISCH]


# --- Git-Konfiguration der Produkte (Härtung zu Eintrag 054) ----------------
# Die Plattform ruft git mit Gruenders Rechten in `produkte/<p>` und `werkstatt/<story>/<p>` auf. Git liest dabei die Konfiguration des Produkts: die gemeinsame
# `.git/config`, die alle Arbeitsbäume teilen und in die ein Agent über seinen Arbeitsbaum schreiben kann, dazu `config.worktree`. Vor jedem Aufruf liest
# `git_konfiguration_pruefen` diese Dateien mit `git config --file <datei> --no-includes --null --list`, ohne sie auszuführen und ohne `-C` ins Produkt, und
# verweigert fail-closed (`git_konfiguration_unsicher`), wenn ein Schlüssel vorkommt, über den git beim Aufruf einen Befehl startet, fremde Konfiguration
# nachlädt, über das Netz nachholt oder in einen anderen Ordner schreibt. Im Zweifel steht ein Schlüssel auf der Liste. Die `-c`-Überschreibungen der Aufrufer
# (`integration.OHNE_HOOKS`, `integration.NUR_DATEI`) und die Umgebung jedes Aufrufs (`sicherung.git_umgebung`: ohne Nachholen, nur das Dateiprotokoll,
# kein fsmonitor, keine Auto-Wartung) bleiben: doppelt hält besser. Was bleibt, steht in OFFEN.md (e049-19, e054-14). *Abgeleitet* aus e049-19 und
# e054-14, nicht von Gruender. Ein Schlüssel kann auch in einem Befehl wirken, den git selbst nach dem Aufruf startet: `gc.recentObjectsHook` in der
# Auto-Wartung nach `fetch`, `merge` und `commit` (Nachprüfung der Härtung zu 054; die Umgebung schaltet die Auto-Wartung zusätzlich ab).
# Ein Unterabschnitt darf leer sein (Prüfung zu 054, Befund 1): `[filter ""]` steht in der Liste als `filter..smudge`, und git nimmt den Treiber, sobald
# `.gitattributes` `filter=` ohne Namen setzt. Darum `.*` zwischen den Punkten, nie `.+`.
# Je Eintrag: Klasse (so steht sie in der Weigerung und in der Nachricht, nie der rohe Schlüssel: ein Unterabschnitt wie `includeIf "gitdir:<pfad>"` trüge
# einen Pfad dieses Rechners in die Kette), Muster auf den Schlüssel in Kleinbuchstaben (`abschnitt[.unterabschnitt].name`), Grund.
GIT_UNSICHER = (
    ("include.*", r"include\..*", "lädt eine fremde Datei als Konfiguration nach"),
    ("includeif.*", r"includeif\..*", "lädt eine fremde Datei als Konfiguration nach"),
    ("core.fsmonitor", r"core\.fsmonitor", "startet bei jedem Blick in den Index einen Befehl; erlaubt nur der Wert false"),
    ("core.alternaterefscommand", r"core\.alternaterefscommand", "Befehl beim Holen mit Alternates"),
    ("core.hookspath", r"core\.hookspath", "Hooks aus einem anderen Ordner; erlaubt nur der leere Wert"),
    ("core.sshcommand", r"core\.sshcommand", "Befehl statt ssh"),
    ("core.pager", r"core\.pager", "Befehl für die Ausgabe"),
    ("core.editor", r"core\.editor", "Befehl zum Bearbeiten"),
    ("core.askpass", r"core\.askpass", "Befehl für Anmeldedaten"),
    ("core.gitproxy", r"core\.gitproxy", "Befehl als Proxy"),
    ("core.worktree", r"core\.worktree", "Checkout, Merge und Reset schrieben in einen anderen Ordner"),
    ("sequence.editor", r"sequence\.editor", "Befehl zum Bearbeiten"),
    ("pager.*", r"pager\..*", "Befehl für die Ausgabe je Unterbefehl"),
    ("interactive.difffilter", r"interactive\.difffilter", "Befehl als Filter"),
    ("filter.*", r"filter\..*", "Befehl beim Auschecken, Einlesen oder Archivieren (smudge, clean, process); die Plattform braucht keinen Filter, darum der Abschnitt ganz"),
    ("diff.*.textconv", r"diff\..*\.textconv", "Befehl beim Diff"),
    ("diff.*.command", r"diff\..*\.command", "externer Diff-Befehl; die Plattform diffed mit `--no-ext-diff`, die Sperre ist doppelt (Härtung zu 054)"),
    ("diff.external", r"diff\.external", "externer Diff-Befehl"),
    ("diff.submodule", r"diff\.submodule", "mit dem Wert diff steigen Diff und `log -p` in jedes befüllte Untermodul ab und starten dort git mit dessen Konfiguration"),
    ("merge.*.driver", r"merge\..*\.driver", "Befehl beim Merge"),
    ("difftool.*.cmd|path", r"difftool\..*\.(cmd|path)", "Befehl als Diff-Werkzeug"),
    ("mergetool.*.cmd|path", r"mergetool\..*\.(cmd|path)", "Befehl als Merge-Werkzeug"),
    ("credential.*", r"credential\..*", "Befehl für Anmeldedaten"),
    ("gpg.program", r"gpg\.program", "Befehl zum Signieren und Prüfen"),
    ("gpg.*.program", r"gpg\..*\.program", "Befehl zum Signieren und Prüfen"),
    ("gpg.ssh.defaultkeycommand", r"gpg\.ssh\.defaultkeycommand", "Befehl für den Schlüssel"),
    ("uploadpack.*", r"uploadpack\..*", "Befehle beim Ausliefern (packObjectsHook)"),
    ("protocol.*", r"protocol\..*", "erlaubt Protokolle wie ext::, die Befehle starten"),
    ("remote.*.uploadpack|receivepack|vcs", r"remote\..*\.(uploadpack|receivepack|vcs)", "Befehl auf der Gegenseite oder als Remote-Helfer"),
    ("remote.*.promisor|partialclonefilter", r"remote\..*\.(promisor|partialclonefilter)",
     "macht einen Remote zur Quelle, aus der git fehlende Objekte selbst nachholt (lazy fetch, Remote-Helfer mit Gruenders Anmeldung)"),
    ("extensions.partialclone", r"extensions\.partialclone", "Partial Clone: git holt fehlende Objekte selbst über diesen Remote nach (lazy fetch)"),
    ("url.*", r"url\..*", "lenkt Adressen um, auch auf ext::"),
    ("hook.*", r"hook\..*", "Hooks aus der Konfiguration, an core.hooksPath vorbei"),
    ("trailer.*.command|cmd", r"trailer\..*\.(command|cmd)", "Befehl für Trailer"),
    ("submodule.recurse", r"submodule\.recurse", "git liefe auch in Untermodulen, deren Konfiguration hier niemand liest"),
    ("gc.recentobjectshook", r"gc\.recentobjectshook",
     "Befehl beim Aufräumen (gc, Cruft-Pack); git startet gc von selbst über die Auto-Wartung nach `fetch`, `merge` und `commit`, abgetrennt auch über den "
     "Aufruf hinaus"),
    ("core.attributesfile", r"core\.attributesfile",
     "Attribute aus einer fremden Datei, an `.gitattributes` vorbei: Filter, Merge- und Diff-Treiber und Zeilenenden für Checkout, Merge und Archiv; mit "
     "einem Filter aus Gruenders Benutzer-Konfiguration startete `read-tree -u` dessen Befehl (blinde Prüfung 0.13.0, R1-3)"),
    ("attr.tree", r"attr\.tree",
     "Attribute aus einem beliebigen Baum der Objektdatenbank, an `.gitattributes` im Arbeitsbaum vorbei: Mit `merge=union` ginge ein echter Konflikt "
     "still durch (S-779)"),
)
# Nicht auf der Liste: `alias.*` (ein Alias überschreibt keinen eingebauten Befehl, die Plattform ruft nur solche), Farben, Identität, `remote.*.url`
# und `remote.*.fetch`. Über einen Remote-Namen holt die Plattform selbst nie (der Abgleich holt über einen Pfad); git aber holt beim Nachholen aus einem
# Partial Clone selbst über den Promisor-Remote (Prüfung zu 054, Befund 2). Das sperren `extensions.partialclone` und `remote.*.promisor` hier und in jedem
# Aufruf `GIT_NO_LAZY_FETCH` mit `protocol.allow=never` (`sicherung.git_umgebung`).
_GIT_UNSICHER = tuple((klasse, re.compile(muster)) for klasse, muster, _ in GIT_UNSICHER)
GIT_ALTERNATES = "objects/info/alternates"  # fremde Objekte, mit `core.alternateRefsCommand` ein Befehl; überall verweigert, nicht nur beim Holen
# Blinde Prüfung 0.13.0, R1-1 und R1-3: Zustände im Git-Verzeichnis, verweigert wie die Schlüssel, je als feste Klasse (nie ein Ref-Name oder Hash; die
# Klassen bilden die Marke der einmaligen Meldung). `refs/replace` (Ersatzobjekte, lose unter `refs/replace/` oder als Zeile in `packed-refs`), `info/grafts`
# und `shallow` geben Commits andere oder keine Eltern: merge-base, diff-tree, merge-tree und `--is-ancestor` rechneten auf einem gefälschten Graphen
# (Einarbeiten, Bericht, Vorspulen). `info/attributes` setzt Attribute an `.gitattributes` vorbei (Filter, Treiber; wie `core.attributesFile`). Ein leerer
# Ordner `refs/replace` (nach `pack-refs` oder `replace -d`) ist kein Befund, ein Verweis oder ein unlesbarer Ordner oder `packed-refs` schon (fail-closed).
# Nicht lesbar ohne git sind Refs im Format reftable (`extensions.refStorage`): Dort halten nur `GIT_NO_REPLACE_OBJECTS` in `sicherung.git_umgebung` und
# die Nachprüfung des Merge-Baums (`integration._baum_nachpruefen`); offen in OFFEN.md.
GIT_ERSATZ = "refs/replace"
GIT_GRAPH = ("info/grafts", "shallow")
GIT_ATTRIBUTE = "info/attributes"
GIT_KONFIG_ZEIT_S = 30


def _konfig_lesen(datei):
    """[(schluessel, wert)] aus einer Konfigurationsdatei, über den Parser von git selbst, ohne Includes, ohne System- und Benutzer-Konfiguration und mit
    einem Arbeitsordner außerhalb jedes Repos. Ein Schlüssel ohne `=` (boolesch wahr) hat den Wert None. None, wenn die Datei nicht lesbar ist."""
    umgebung = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    umgebung.update({"GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull})
    try:
        fertig = subprocess.run(["git", "config", "--file", str(datei), "--no-includes", "--null", "--list"], capture_output=True, stdin=subprocess.DEVNULL,
                                env=umgebung, cwd=os.path.abspath(os.sep), timeout=GIT_KONFIG_ZEIT_S)
    except (OSError, subprocess.SubprocessError):
        return None
    if fertig.returncode != 0:
        return None
    paare = []
    for eintrag in fertig.stdout.decode("utf-8", errors="replace").split("\0"):
        if eintrag:
            schluessel, neu, wert = eintrag.partition("\n")
            paare.append((schluessel, wert if neu else None))
    return paare


def git_konfig_klassen(paare):
    """Die Klassen aus GIT_UNSICHER, die in den Paaren vorkommen. `core.fsmonitor` nur mit dem Wert false und `core.hooksPath` nur leer gelten als sicher."""
    klassen = set()
    for schluessel, wert in paare:
        name = schluessel.lower()
        for klasse, muster in _GIT_UNSICHER:
            if not muster.fullmatch(name):
                continue
            if klasse == "core.fsmonitor" and wert is not None and wert.strip().lower() == "false":
                continue
            if klasse == "core.hookspath" and wert == "":
                continue
            klassen.add(klasse)
    return klassen


def _verweis_lesen(datei):
    """Inhalt einer Verweisdatei (`.git` als Datei, `commondir`) wie git: nur das Zeilenende abgeschnitten. None, wenn nicht lesbar."""
    try:
        return datei.read_text(encoding="utf-8").rstrip("\r\n")
    except (OSError, UnicodeDecodeError):
        return None


def arbeitsbaum_gitdir(ordner, produkt):
    """Das Git-Verzeichnis eines Arbeitsbaums unter `werkstatt/`, nur aus Dateien gelesen, ohne git: `.git` ist eine Datei `gitdir: …`, die in
    `produkte/<produkt>/.git/worktrees/<id>` zeigt, und deren `commondir` auf `produkte/<produkt>/.git`. Sonst None (fremd, kein git-Aufruf)."""
    datei = Path(ordner) / ".git"
    if datei.is_symlink() or not datei.is_file():
        return None
    inhalt = _verweis_lesen(datei)
    if not inhalt or not inhalt.startswith("gitdir: "):
        return None
    gitdir = Path(os.path.join(ordner, inhalt[len("gitdir: "):]))
    gemeinsam = (kern.home() / "produkte" / produkt / ".git").resolve()
    try:
        echt = gitdir.resolve()
    except OSError:
        return None
    if echt.parent != gemeinsam / "worktrees" or not echt.is_dir():
        return None
    verweis = _verweis_lesen(echt / "commondir") if (echt / "commondir").is_file() else None
    if verweis is None or Path(os.path.join(echt, verweis)).resolve() != gemeinsam:
        return None
    return echt


def _ort(ordner):
    """(produkt, art, relativer Ordner) für einen Ordner unter `produkte/<p>` oder `werkstatt/<story>/<p>`, lexikalisch oder nach Auflösen der Verweise,
    sonst None. Der relative Ordner trägt keinen Pfad dieses Rechners."""
    try:
        home = kern.home()
    except kern.Verweigert:
        return None
    for basis, pfad in ((Path(os.path.abspath(home)), Path(os.path.abspath(ordner))), (Path(home).resolve(), Path(ordner).resolve())):
        try:
            teile = pfad.relative_to(basis).parts
        except ValueError:
            continue
        if len(teile) >= 2 and teile[0] == "produkte":
            return teile[1], "produkte", "/".join(teile[:2])
        if len(teile) >= 3 and teile[0] == "werkstatt":
            return teile[2], "werkstatt", "/".join(teile[:3])
    return None


def _ersatz_refs(ort):
    """R1-1: Kann unter `ort` ein Ref `refs/replace/*` stehen? Wahr bei einer Datei oder einem Verweis unter `refs/replace`, bei `refs/replace` selbst als
    Datei oder Verweis, bei einer Zeile `<oid> refs/replace/…` in `packed-refs` und bei allem, was sich davon nicht lesen lässt. Liest nur Dateien."""
    ersatz = ort / GIT_ERSATZ
    if ersatz.is_symlink() or (os.path.lexists(ersatz) and not ersatz.is_dir()):
        return True
    if ersatz.is_dir():
        fehler = []
        for wurzel, ordner, dateien in os.walk(ersatz, onerror=fehler.append):
            if dateien or fehler or any(os.path.islink(os.path.join(wurzel, o)) for o in ordner):
                return True
        if fehler:
            return True
    gepackt = ort / "packed-refs"
    if gepackt.is_symlink():
        return True
    if not os.path.lexists(gepackt):
        return False
    try:
        return b" " + GIT_ERSATZ.encode() + b"/" in gepackt.read_bytes()
    except OSError:
        return True


def _git_befunde(produkt, art, relativ):
    """Klassen unsicherer Schlüssel und Zustände für einen Ordner im Produkt. Liest nur Dateien und ruft `git config --file`, nie git im Produkt."""
    home = kern.home()
    wurzel = home / relativ
    befunde = set()
    if art == "werkstatt":
        if not (wurzel / ".git").exists() and not (wurzel / ".git").is_symlink():
            return befunde  # Kein Arbeitsbaum (Notizen eines Text-UT); git suchte darüber und fände nur die Firma.
        gitdir = arbeitsbaum_gitdir(wurzel, produkt)
        if gitdir is None:
            return {"gitdir_fremd"}  # Ein eigenes Repo oder ein Verweis woandershin: Dessen Konfiguration gehört nicht zum Produkt.
        gemeinsam = (home / "produkte" / produkt / ".git").resolve()
    else:
        punkt = wurzel / ".git"
        if punkt.is_symlink() or (punkt.exists() and not punkt.is_dir()):
            return {"gitdir_verweis"}  # `.git` als Datei oder Verweis: git läse eine Konfiguration außerhalb des Produkts.
        if not punkt.exists():
            # Ohne `.git` hielte git den Ordner selbst für ein Repo, wenn er so aussieht, sonst sucht es darüber. Leer heißt: gleich `git init`.
            return {"gitdir_verweis"} if (wurzel / "HEAD").exists() or (wurzel / "config").exists() else befunde
        if (punkt / "commondir").exists():
            return {"gitdir_verweis"}
        gitdir = gemeinsam = punkt
    for datei in dict.fromkeys((gemeinsam / "config", gemeinsam / "config.worktree", gitdir / "config.worktree")):
        if not datei.exists() and not datei.is_symlink():
            continue
        if datei.is_symlink() or not datei.is_file():
            befunde.add("konfiguration_verweis")
            continue
        paare = _konfig_lesen(datei)
        if paare is None:
            befunde.add("konfiguration_unlesbar")
            continue
        befunde |= git_konfig_klassen(paare)
    if os.path.lexists(gemeinsam / GIT_ALTERNATES):
        befunde.add(GIT_ALTERNATES)
    # R1-1 und R1-3: git liest diese im gemeinsamen Git-Verzeichnis; im eigenen des Arbeitsbaums wirken sie nicht, verweigert wird trotzdem (doppelt).
    for ort in dict.fromkeys((gemeinsam, gitdir)):
        befunde |= {name for name in (*GIT_GRAPH, GIT_ATTRIBUTE) if os.path.lexists(ort / name)}
        if _ersatz_refs(ort):
            befunde.add(GIT_ERSATZ)
    return befunde


def git_konfiguration_unsicher(ordner):
    """Für `./firma pruefen`, den Takt und Tests: (produkt, relativer Ordner, [Klassen]) oder None, wenn der Ordner nicht im Produkt liegt oder sauber ist."""
    ort = _ort(ordner)
    if ort is None:
        return None
    befunde = _git_befunde(*ort)
    return (ort[0], ort[2], sorted(befunde)) if befunde else None


def git_konfiguration_pruefen(ordner):
    """Vor jedem git-Aufruf der Plattform in einem Produkt (`_git`, `_export`, `_konfiguration`, `backlog._arbeitsbaum`; alle mit `sicherung.git_umgebung`): verweigert fail-closed mit
    `git_konfiguration_unsicher`. Geprüft wird bei jedem Aufruf, ohne Zwischenspeicher. Keine Wirkung außerhalb von `produkte/` und `werkstatt/`."""
    befund = git_konfiguration_unsicher(ordner)
    if befund:
        _unsicher(*befund)


def git_orte(ordner):
    """0.15.0, Baustein b (B5, e054-14 (1)): GIT_DIR und GIT_WORK_TREE für einen Ordner im Produkt, aus Dateien bestimmt wie in `_git_befunde`. Erzwingt:
    git liest die Datei `werkstatt/<story>/<produkt>/.git` nach der Prüfung nicht mehr selbst. Ein Skript in der Sandbox könnte sie zwischen Prüfung und
    Aufruf auf ein eigenes Git-Verzeichnis umbiegen, dessen Konfiguration niemand prüft. Mit GIT_DIR liest git das geprüfte Verzeichnis unter
    `produkte/<produkt>/.git/worktrees/<n>`, und `commondir` und `config` kommen aus `produkte/`, das die Sandbox nicht beschreibt (B1). Für `produkte/<p>`
    mit einem Ordner `.git` dasselbe. Leer (wie bisher) außerhalb von `produkte/` und `werkstatt/`, ohne `.git` (etwa vor `git init` in `produkt_anlegen`;
    mit GIT_WORK_TREE schriebe init sonst `core.worktree`) und für Klone unter `werkstatt/architekt/`. Ist die Datei inzwischen fremd, verweigert es wie
    `git_konfiguration_pruefen` (`gitdir_fremd`)."""
    ort = _ort(ordner)
    if ort is None:
        return {}
    produkt, art, relativ = ort
    wurzel = kern.home() / relativ
    punkt = wurzel / ".git"
    if art == "werkstatt":
        if not os.path.lexists(punkt):
            return {}
        gitdir = arbeitsbaum_gitdir(wurzel, produkt)
        if gitdir is None:
            _unsicher(produkt, relativ, ["gitdir_fremd"])
        return {"GIT_DIR": str(gitdir), "GIT_WORK_TREE": str(wurzel)}
    if punkt.is_dir() and not punkt.is_symlink():
        return {"GIT_DIR": str(punkt.resolve()), "GIT_WORK_TREE": str(wurzel)}
    return {}


def _unsicher(produkt, relativ, schluessel):
    raise kern.Verweigert("git_konfiguration_unsicher", produkt=produkt, ordner=relativ, schluessel=schluessel,
                          ersatz=f"Gruender prüft `git -C produkte/{produkt} config --list --show-origin` und entfernt diese Schlüssel; Klassen mit `/` und "
                                 "`shallow` sind Dateien und Refs im Git-Verzeichnis (`refs/replace/` samt `packed-refs`, `info/grafts`, `shallow`, "
                                 "`info/attributes`, `objects/info/alternates`), die er prüft und entfernt. Bis dahin ruft die Plattform in diesem Produkt "
                                 "kein git auf.")


# --- Arbeitsbäume ---------------------------------------------------------

def _git(ordner, *teile, zeit=120, binaer=False, **rest):
    """Git ohne geerbte GIT_*-Variablen, ohne Rückfragen, ohne Netz, ohne fsmonitor, ohne Auto-Wartung und ohne commit-graph (`sicherung.git_umgebung`),
    mit Zeitgrenze `zeit` in Sekunden (`integration.objekte_pruefen` setzt eine engere). In einem Produkt erst nach `git_konfiguration_pruefen`, dann mit dem
    geprüften Git-Verzeichnis (`git_orte`, 0.15.0, B5). S-779: `binaer` liefert und nimmt Bytes ohne Umsetzen der Zeilenenden; `input` ersetzt die leere
    Eingabe."""
    git_konfiguration_pruefen(ordner)
    if not binaer:
        rest.update(text=True, encoding="utf-8", errors="replace")
    if "input" not in rest:
        rest["stdin"] = subprocess.DEVNULL
    return subprocess.run(["git", "-C", str(ordner), *teile], capture_output=True, env={**sicherung.git_umgebung(), **git_orte(ordner)}, timeout=zeit,
                          **rest)


def koepfe(story):
    """Je Arbeitsbaum der Story {produkt, ordner, commit, grund}. Gültig nur ein Worktree eines Produkts auf `story/<story>` mit Commit, sonst commit "" und grund. Liest nur."""
    if not isinstance(story, str) or not STORY.fullmatch(story):
        return []
    werkstatt = kern.home() / "werkstatt" / story
    if not werkstatt.is_dir() or werkstatt.is_symlink():
        return []
    ergebnis = []
    for ordner in sorted(werkstatt.iterdir()):
        if ordner.is_symlink() or not ordner.is_dir() or not (ordner / ".git").exists():
            continue  # Kein Arbeitsbaum: Notizen eines Text-UT.
        produkt = ordner.name
        eintrag = {"produkt": produkt, "ordner": ordner, "commit": "", "grund": ""}
        ergebnis.append(eintrag)
        repo = kern.home() / "produkte" / produkt
        if not NAME.fullmatch(produkt) or not (repo / ".git").is_dir() or arbeitsbaum_gitdir(ordner, produkt) is None:
            eintrag["grund"] = "fremder_arbeitsbaum"  # Härtung zu 054: erst aus Dateien; git läuft nie in einem fremden Repo, dessen Konfiguration niemand prüft.
            continue
        try:
            gemeinsam = _git(ordner, "rev-parse", "--git-common-dir")
            zweig = _git(ordner, "symbolic-ref", "-q", "--short", "HEAD")
            kopf = _git(ordner, "rev-parse", "--verify", "-q", "HEAD^{commit}")
        except (OSError, subprocess.TimeoutExpired):
            eintrag["grund"] = "git_fehlt"
            continue
        if gemeinsam.returncode != 0 or (ordner / gemeinsam.stdout.strip()).resolve() != (repo / ".git").resolve():
            eintrag["grund"] = "fremder_arbeitsbaum"
        elif zweig.returncode != 0 or zweig.stdout.strip() != f"story/{story}":
            eintrag["grund"] = "falscher_zweig"
        elif kopf.returncode != 0 or not COMMIT.fullmatch(kopf.stdout.strip()):
            eintrag["grund"] = "kein_commit"
        else:
            eintrag["commit"] = kopf.stdout.strip()
    return ergebnis


# --- Stand und Tor --------------------------------------------------------

def stand(db, eintrag, baeume, m=None):
    """Je aktuellem mechanischem Kriterium und Arbeitsbaum, dazu je Pflichtprüfung: ok, rot, veraltet oder fehlt, für die laufende Runde. Leer ohne beides."""
    staende = []
    for kriterium, baum in _paare(db, eintrag, baeume, m or kern.modell()):
        produkt, commit = (baum["produkt"], baum["commit"]) if baum else ("", "")
        zeile = db.execute(
            "SELECT ergebnis, commit_hash FROM prueflaeufe WHERE story = ? AND runde = ? AND kriterium = ? AND version = ? AND produkt = ? ORDER BY rowid DESC LIMIT 1",
            (eintrag["id"], eintrag["runde"], kriterium["schluessel"], kriterium["version"], produkt),
        ).fetchone()
        if zeile is None:
            lage = "fehlt"
        elif zeile["commit_hash"] != commit:
            lage = "veraltet"
        elif zeile["ergebnis"] != "gruen":
            lage = "rot"
        else:
            lage = "ok"
        staende.append({"kriterium": kriterium["schluessel"], "produkt": produkt, "stand": lage})
    return staende


def tor(db, eintrag, baeume):
    """Für `team_pruefung`: verweigert, solange nicht jedes aktuelle mechanische Kriterium in dieser Runde für den aktuellen HEAD grün ist. Liefert die geprüften Commits."""
    staende = stand(db, eintrag, baeume)
    for lage, grund in (("rot", "prueflauf_rot"), ("veraltet", "prueflauf_veraltet"), ("fehlt", "prueflauf_fehlt")):
        betroffen = sorted({s["kriterium"] for s in staende if s["stand"] == lage})
        if betroffen:
            raise kern.Verweigert(grund, kriterien=betroffen)
    return {b["produkt"]: b["commit"] for b in baeume} if staende else {}


def im_takt(db, eintrag):
    """Für den Takt bei Story in_arbeit mit fertigem Bericht: (Lage, Bäume). Lage: ohne, gruen, faellig oder steht."""
    m = kern.modell()
    baeume = koepfe(eintrag["id"])
    if not mechanische(db, eintrag["id"]) and not pflicht(baeume, m):
        return "ohne", []
    if eintrag["rote_folge"] >= ROT_MAX and not kriterien_gewechselt(db, eintrag):  # S-829: nach einem Kriterienwechsel steht sie nicht mehr
        return "steht", []
    staende = stand(db, eintrag, baeume, m)
    return ("gruen" if all(s["stand"] == "ok" for s in staende) else "faellig"), baeume


def kriterienstand(db, story):
    """S-829 (F-236:k1): die Versionen der aktuellen mechanischen Kriterien, etwa `k1@2,s1@1`. Der Takt hängt sie an den Zustand der Arbeit `prueflauf`;
    nach einem Kriterienwechsel ist es ein neuer Zustand, und die Marke `prueflauf::<Story>` zählt neu, statt am Halt des alten Stands zu hängen."""
    return ",".join(f"{k['schluessel']}@{k['version']}" for k in mechanische(db, story))


def kriterien_gewechselt(db, eintrag):
    """S-829 (F-236:k1, Befund BF-436): ob ein aktuelles mechanisches Kriterium in dieser Runde noch keinen Prüflauf in seiner aktuellen Fassung hat,
    obwohl in der Runde schon geprüft wurde. Dann zählt die rote Folge der alten Fassung nicht mehr: Eine Story, die nach ROT_MAX roten Läufen steht,
    wird nach dem Wechsel wieder geprüft, und die Folge beginnt neu. Eine Fassung entsteht nur über einen genehmigten Antrag (E-PO, Prüfzelle, Gruender)."""
    if not db.execute("SELECT 1 FROM prueflaeufe WHERE story = ? AND runde = ? LIMIT 1", (eintrag["id"], eintrag["runde"])).fetchone():
        return False
    return any(
        db.execute("SELECT 1 FROM prueflaeufe WHERE story = ? AND runde = ? AND kriterium = ? AND version = ? LIMIT 1",
                   (eintrag["id"], eintrag["runde"], k["schluessel"], k["version"])).fetchone() is None
        for k in mechanische(db, eintrag["id"]))


def meldung(story):
    return (f"Prüflauf an {story}: {ROT_MAX}-mal in Folge nicht grün. Der Takt gibt die Story nicht mehr automatisch zurück und weckt dafür nicht mehr. "
            "Lies die Prüfläufe mit `lesen` und abschnitt prueflaeufe und entscheide: Kriterium oder Prüfung ändern, mit `zurueckgeben` und Grund eine neue Runde, "
            f"oder Gruender bitten, sie mit `./firma verwerfen {story}` zu verwerfen: der Stab mit escalate.gruender, der T-PO über seinen E-PO (Eintrag 048).")


# --- Sandbox --------------------------------------------------------------

def sandbox_art():
    """seatbelt (macOS), bwrap (Linux) oder None. Kein Rückfall auf ungeschützt."""
    system = platform.system()
    if system == "Darwin" and os.access(SANDBOX_EXEC, os.X_OK):
        return "seatbelt"
    if system == "Linux" and shutil.which("bwrap", path=PFAD):
        return "bwrap"
    return None


def _gesperrt_lesen():
    """Home des Nutzers und Firmenordner, aufgelöst: Dort liegen Anmeldungen, verdeckte Anker, Datenbank und Kette."""
    pfade = []
    for roh in (str(Path.home()), os.environ.get("COASE_HOME", "")):
        if roh and len(roh) > 1:
            pfad = Path(roh).resolve()
            if str(pfad) != "/" and pfad not in pfade:
                pfade.append(pfad)
    return pfade


def _sbpl(pfad, art="subpath"):
    text = str(pfad)
    if any(z in text for z in ('"', "\\", "\n", "\0")):
        raise _Fehler("sandbox_fehlt")  # Ein solcher Pfad ließe sich im Profil nicht sicher schreiben.
    return f'({art} "{text}")'


def profil(schreiben, lesen_verboten, marke=None, lesbar=()):
    """Seatbelt: kein Netz, Schreiben nur in `schreiben` und /dev/null, Lesen in `lesen_verboten` gesperrt außer `schreiben`. Die letzte passende Regel gilt.
    Signale nur an Prozesse derselben Sandbox, nicht an den Takt und nicht an andere Prozesse des Nutzers. `marke`: Lesen von `marke/ja` erlaubt, von `marke/nein` verboten.
    Das gilt nur in dieser Sandbox. Daran findet `_sandbox_prozesse` nach dem Lauf jeden ihrer Prozesse, auch einen mit eigener Session."""
    frei = " ".join(_sbpl(p) for p in schreiben)
    teile = ["(version 1)", "(allow default)", "(deny signal)", "(allow signal (target same-sandbox))", "(deny network*)", "(deny file-write*)",
             # Nachprüfung 0.14.0, R4-2 (Entscheidung des Architekten): kein Schreiben auf /dev/ptmx und /dev/ttys*, also kein Pseudo-Terminal im Prüflauf.
             # Er führt Code aus, den Agenten geschrieben haben; mit dieser Freigabe könnte der in jedes offene Terminal Gruenders Text und Steuerzeichen schreiben.
             # Tests ohne Pseudo-Terminal nehmen die Naht im Prozess (`tests/terminal.py`). OFFEN.md, r4-2. Checked by: tests/test_launcher_sitzung.py.
             f'(allow file-write* {frei} (literal "/dev/null"))']
    if lesen_verboten:
        teile += [f"(deny file-read* {' '.join(_sbpl(p) for p in lesen_verboten)})", f"(allow file-read* {frei})"]
    if lesbar:  # Die Prüfumgebung: nur lesen, Schreiben bleibt oben gesperrt.
        teile.append(f"(allow file-read* {' '.join(_sbpl(p) for p in lesbar)})")
        # Python löst beim Start den Pfad auf und braucht dafür die Metadaten der Ordner darüber, nicht ihren Inhalt und keine Liste.
        vorfahren = sorted({str(v) for p in lesbar for v in Path(p).parents if str(v) != "/"})
        if vorfahren:
            teile.append(f"(allow file-read-metadata {' '.join(_sbpl(v, 'literal') for v in vorfahren)})")
    if marke is not None:
        teile += [f"(allow file-read* {_sbpl(marke / 'ja', 'literal')})", f"(deny file-read* {_sbpl(marke / 'nein', 'literal')})"]
    return "\n".join(teile)


def _socket_ordner(kandidaten=("/run", "/var/run", "/tmp")):
    """Für bwrap: Ordner, in denen Unix-Sockets anderer Dienste liegen (D-Bus des Nutzers unter /run/user/<uid>, /var/run, X11 und andere unter /tmp).
    Der Netz-Namensraum trennt nur abstrakte Sockets; eine Datei im nur lesenden Wurzel-Bind bliebe erreichbar. Darum leer überdecken.
    Symlinks aufgelöst (oft /var/run -> /run), nur vorhandene Ordner: Im nur lesenden Bind legt bwrap keinen Einhängepunkt an."""
    ordner = []
    for roh in kandidaten:
        pfad = Path(roh).resolve()
        if pfad.is_dir() and str(pfad) != "/" and pfad not in ordner:
            ordner.append(pfad)
    return ordner


def _wsl_ordner(kandidaten=WSL_ORDNER):
    """U5a, für bwrap unter `wsl`: die Ordner aus WSL_ORDNER, die leer überdeckt werden. Wie `_socket_ordner` aufgelöst, nur vorhandene Ordner, nicht `/`,
    ohne Doppel und ohne einen Ordner unter einem schon gewählten: Den überdeckt der obere mit, und im leeren tmpfs gäbe es keinen Einhängepunkt."""
    ordner = []
    for roh in kandidaten:
        pfad = Path(roh).resolve()
        if not pfad.is_dir() or str(pfad) == "/" or any(pfad == o or pfad.is_relative_to(o) for o in ordner):
            continue
        ordner = [o for o in ordner if not o.is_relative_to(pfad)]
        ordner.append(pfad)
    return ordner


def _verdeckte_vorfahren(verdeckt, eingehaengt):
    """U6c (k2, M2 an org-v0.19.10): (Vorfahren, Wurzeln) für bwrap. bwrap legt für jeden Ordner, der in einer leer überdeckten Lesesperre (`verdeckt`, Home
    und COASE_HOME) eingehängt wird, die Ordner darüber im tmpfs an; die ließen sich auflisten. Vorfahren: jeder Ordner von der Lesesperre bis direkt über
    einem eingehängten Ordner (`eingehaengt`) oder einer weiteren Lesesperre darin, nie ein eingehängter Ordner selbst oder einer darin (der läge auf dem
    Rechner, nicht im tmpfs). Wurzeln: die Lesesperren, in denen ein Vorfahr liegt. Ohne Verschachtelung ([], [])."""
    verdeckt = [Path(p) for p in verdeckt]
    gebunden = [Path(p) for p in eingehaengt]
    vorfahren = []
    for wurzel in verdeckt:
        for ziel in (*gebunden, *verdeckt):
            if ziel == wurzel or not ziel.is_relative_to(wurzel):
                continue
            ordner = ziel.parent
            while True:
                if ordner not in vorfahren and not any(ordner == g or ordner.is_relative_to(g) for g in gebunden):
                    vorfahren.append(ordner)
                if ordner == wurzel or ordner == ordner.parent:
                    break
                ordner = ordner.parent
    wurzeln = [w for w in verdeckt if any(v == w or v.is_relative_to(w) for v in vorfahren)]
    return vorfahren, wurzeln


def _socket_gesperrt(familie):
    """U6d: True nur, wenn `socket(familie, SOCK_STREAM)` in diesem Prozess mit EAFNOSUPPORT (Linux 97) scheitert, also der äußere Filter (U5a) die Familie
    sperrt. Öffnet der Socket (dann sofort zu) oder kommt ein anderer Fehler: False."""
    try:
        verbindung = socket.socket(familie, socket.SOCK_STREAM)
    except OSError as fehler:
        return fehler.errno == LINUX_EAFNOSUPPORT
    except Exception:
        return False
    verbindung.close()
    return False


def _schnittstellen(proc=None):
    """U6d: Namen der Schnittstellen im eigenen Netz-Namensraum aus `<proc>/net/dev` (zwei Kopfzeilen mit `|`, dann je Zeile `name: zahlen`). None, wenn die
    Datei fehlt, nicht lesbar ist oder eine andere Form hat (fail-closed). `proc` None heißt `PROC`, gelesen beim Aufruf."""
    ort = (PROC if proc is None else proc) / "net" / "dev"
    try:
        zeilen = ort.read_text(encoding="ascii").splitlines()
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if len(zeilen) < 2 or "|" not in zeilen[0] or "|" not in zeilen[1]:
        return None
    namen = []
    for zeile in zeilen[2:]:
        if not zeile.strip():
            continue
        name, trenner, _ = zeile.partition(":")
        if not trenner or not name.strip():
            return None
        namen.append(name.strip())
    return namen


def _netz_gesperrt(socket_probe=None, schnittstellen=None):
    """U6d (Festlegung 2): Hat dieser Prozess nachweislich kein Netz? (a) `socket(AF_INET)` und `socket(AF_INET6)` scheitern mit EAFNOSUPPORT
    (`socket_probe(familie)` ist genau True, Standard `_socket_gesperrt`), (b) im eigenen Netz-Namensraum gibt es außer `lo` keine Schnittstelle
    (`schnittstellen()` ist eine Liste, Standard `_schnittstellen`). Jeder andere Wert, jede Ausnahme: False. Die Nähte sind Parameter, nie global."""
    probe = _socket_gesperrt if socket_probe is None else socket_probe
    liste = _schnittstellen if schnittstellen is None else schnittstellen
    try:
        if probe(LINUX_AF_INET) is not True or probe(LINUX_AF_INET6) is not True:
            return False
        namen = liste()
    except Exception:
        return False
    return isinstance(namen, list) and all(name == "lo" for name in namen)


def in_sandbox(art, befehl, cwd, schreiben, lesen_verboten, marke=None, lesbar=(), seccomp_fd=None, socket_probe=None, schnittstellen=None):
    """Argumentliste für den Start in der Sandbox. Bei bwrap zählt die Reihenfolge: erst die Wurzel nur lesend, dann leere tmpfs, zuletzt das eigene Temp schreibbar darüber.
    U5a: Bei bwrap hat jede tmpfs die Größe TMPFS_MAX, unter `wsl` sind dazu die WSL_ORDNER leer überdeckt. Unter `linux` und `wsl` startet bwrap nur mit
    seccomp-Filter (`seccomp_fd`, das Leseende einer Pipe aus `_seccomp_fd`, je Start eine eigene); ohne ihn `sandbox_fehlt`. Checked by: tests/test_u5a_bwrap_wsl.py.
    U6ba, U6d (Weg c, gemessen 12.12. in coase-probe, S1 bis S4): Unter `linux` und `wsl` in einer bwrap-Hülle (`_in_bwrap_huelle`) startet das innere bwrap
    mit `--share-net` direkt nach `--unshare-all`, sonst Zeichen für Zeichen wie ohne Hülle (Filter Pflicht, Sperren, tmpfs, chmod/remount). Das innere
    `--unshare-all` bräuchte AF_NETLINK für das Loopback, das der äußere Filter sperrt (S1); geteilt wird nur ein Netz, das nachweislich leer ist:
    `_netz_gesperrt(socket_probe, schnittstellen)` im selben Prozess unmittelbar vor dem Bau der Liste, sonst `sandbox_fehlt` (fail-closed, auch bei
    Lesefehler). Der innere Filter sperrt AF_INET weiter (S4). Checked by: tests/test_u6ba_bwrap_huelle.py (U6d).
    U6c (k2): Liegt ein eingehängter Ordner (Prüfumgebung, Temp, Marke) oder eine weitere Lesesperre in einer Lesesperre, sind die Ordner dazwischen
    nur durchquerbar (`--chmod 0111`, `_verdeckte_vorfahren`) und diese tmpfs danach nur lesend (`--remount-ro`), direkt vor `--seccomp`: Auflisten
    gesperrt wie bei Seatbelt (dort nur Metadaten der Vorfahren). Die Probe hat diese Verschachtelung immer (`sandbox_pruefen`); kennt bwrap die Optionen
    nicht (vor v0.5.0), scheitert sie, also `sandbox_fehlt`.
    U6c (k3): Liegt ein einzuhängender Ordner (`schreiben`, `lesbar`, `marke`) unter /dev, `sandbox_fehlt`: nach `--dev /dev` wird dort nichts eingehängt.
    Checked by: tests/test_u5a_bwrap_wsl.py (U6c), tests/test_prueflauf.py (U6cArbeitsordner)."""
    if art == "seatbelt":
        return [SANDBOX_EXEC, "-p", profil(schreiben, lesen_verboten, marke, lesbar), *befehl]
    if art == "bwrap":
        try:
            betrieb = kern.betriebsart()
        except kern.Verweigert:
            raise _Fehler("sandbox_fehlt") from None
        netz_teilen = False
        if betrieb in ("linux", "wsl") and _in_bwrap_huelle():
            # U6d (Weg c): in der Hülle nur mit Nachweis, dass dieser Prozess kein Netz hat; sonst wie U6ba `sandbox_fehlt`. Eine gefälschte Hülle
            # (eigener PID-Namensraum mit einem Prozess namens bwrap) trägt so kein offenes Netz in den inneren Lauf.
            if not _netz_gesperrt(socket_probe, schnittstellen):
                raise _Fehler("sandbox_fehlt")
            netz_teilen = True
        if seccomp_fd is None and betrieb in ("linux", "wsl"):
            raise _Fehler("sandbox_fehlt")  # Kein Weg startet bwrap unter Linux ohne Filter.
        if any(_unter_geraeten(p) for p in [*lesbar, *schreiben, *([marke] if marke is not None else [])]):
            # U6c (k3, Nachbesserung): Nach `--dev /dev` hängt bwrap nichts mehr unter /dev ein, kein Arbeitsordner, keine Marke, keine Prüfumgebung.
            # So bleibt das eigene /dev das einzige im Lauf (PTY-Weg aus U6ba); ein Ort unter /dev ist `sandbox_fehlt`, fail-closed.
            raise _Fehler("sandbox_fehlt")
        # --unshare-all trennt auch die PIDs: Endet bwrap, beendet der Kernel jeden Prozess darin, auch einen mit eigener Session. Signale nach draußen gibt es dort nicht.
        # U6d: in der Hülle `--share-net` direkt nach `--unshare-all` (geteilt wird das leere Netz der Hülle), ohne Hülle unverändert.
        argv = [shutil.which("bwrap", path=PFAD) or "bwrap", "--unshare-all", *(["--share-net"] if netz_teilen else []), "--die-with-parent", "--new-session", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
        for pfad in [*_socket_ordner(), *(_wsl_ordner() if betrieb == "wsl" else []), *lesen_verboten]:
            # Annahme: bwrap kennt `--size` (ab v0.7.0). Kennt es die Option nicht, bricht bwrap ab, die Probe scheitert, also `sandbox_fehlt`.
            argv += ["--size", str(TMPFS_MAX), "--tmpfs", str(pfad)]
        for pfad in lesbar:
            argv += ["--ro-bind", str(pfad), str(pfad)]
        for pfad in schreiben:
            argv += ["--bind", str(pfad), str(pfad)]
        if marke is not None:  # U6a: die Marke nur lesend, auch unter einem leeren, beschreibbaren tmpfs (HOME, COASE_HOME); U6h: `weiter` (FIFO) schreibt nur die Plattform
            argv += ["--ro-bind", str(marke), str(marke)]
        # U6c (k2): Die Einhängepunkte, die bwrap in einer Lesesperre anlegt, ließen sich sonst auflisten (`liste=offen`). Erst nur durchquerbar, dann die
        # tmpfs nur lesend, damit der Lauf die Rechte nicht zurückstellt. Nur wenn dort etwas eingehängt ist; sonst Zeichen für Zeichen wie vorher.
        vorfahren, wurzeln = _verdeckte_vorfahren(lesen_verboten, [*lesbar, *schreiben, *([marke] if marke is not None else [])])
        for pfad in vorfahren:
            argv += ["--chmod", VORFAHR_RECHTE, str(pfad)]
        for pfad in wurzeln:
            argv += ["--remount-ro", str(pfad)]
        if seccomp_fd is not None:
            argv += ["--seccomp", str(seccomp_fd)]
        return argv + ["--chdir", str(cwd), "--", *befehl]
    raise _Fehler("sandbox_fehlt")


# U5a: Zahlen aus Linux, fest im Code. Filter und Netzfall werden auch auf dem Mac gebaut und getestet; dort haben `errno` und `socket` andere Werte
# (EAFNOSUPPORT 47, AF_INET6 30). Darum nie aus den Modulen des laufenden Systems.
LINUX_EAFNOSUPPORT = 97
LINUX_ENOSYS = 38
LINUX_AF_UNIX = 1
LINUX_AF_INET = 2
LINUX_AF_INET6 = 10
LINUX_AF_VSOCK = 40
SECCOMP_RET_KILL_PROCESS = 0x80000000
SECCOMP_RET_ERRNO = 0x00050000
SECCOMP_RET_ALLOW = 0x7FFF0000
BPF_LD_W_ABS = 0x20  # BPF_LD | BPF_W | BPF_ABS
BPF_JEQ_K = 0x15  # BPF_JMP | BPF_JEQ | BPF_K
BPF_JGE_K = 0x35  # BPF_JMP | BPF_JGE | BPF_K
BPF_RET_K = 0x06  # BPF_RET | BPF_K
SECCOMP_NR, SECCOMP_ARCH, SECCOMP_ARG0 = 0, 4, 16  # Offsets in `struct seccomp_data`; bei ARG0 das untere Wort (little-endian)
X32_BIT = 0x40000000  # x86_64: Systemaufrufe der x32-ABI tragen dieses Bit
# Maschine: (Arch, socket, socketpair, io_uring_setup, x32 prüfen)
SECCOMP_MASCHINEN = {
    "x86_64": (0xC000003E, 41, 53, 425, True),
    "aarch64": (0xC00000B7, 198, 199, 425, False),
}
SECCOMP_MASCHINEN["amd64"] = SECCOMP_MASCHINEN["x86_64"]
SECCOMP_MASCHINEN["arm64"] = SECCOMP_MASCHINEN["aarch64"]


def seccomp_programm(maschine):
    """U5a: das klassische BPF-Programm für bwrap `--seccomp`, je Anweisung `struct sock_filter` (little-endian). Fremde Arch und auf x86_64 die x32-ABI beenden
    den Prozess. `socket` und `socketpair` gehen nur mit `AF_UNIX`, jede andere Familie (auch `AF_VSOCK` zum Windows-Host, Netlink) gibt EAFNOSUPPORT.
    `io_uring_setup` gibt ENOSYS: Ein Ring könnte Sockets am Filter vorbei anlegen. Alles andere ist erlaubt. Geprüft wird nur das untere Wort von args[0]:
    Der Kernel liest die Familie als int. Unbekannte Maschine: `sandbox_fehlt`. Checked by: tests/test_u5a_bwrap_wsl.py."""
    werte = SECCOMP_MASCHINEN.get(maschine)
    if werte is None:
        raise _Fehler("sandbox_fehlt")
    arch, nr_socket, nr_socketpair, nr_io_uring, x32 = werte
    programm = [(BPF_LD_W_ABS, 0, 0, SECCOMP_ARCH),
                (BPF_JEQ_K, 1, 0, arch),
                (BPF_RET_K, 0, 0, SECCOMP_RET_KILL_PROCESS),
                (BPF_LD_W_ABS, 0, 0, SECCOMP_NR)]
    if x32:
        programm += [(BPF_JGE_K, 0, 1, X32_BIT),
                     (BPF_RET_K, 0, 0, SECCOMP_RET_KILL_PROCESS)]
    programm += [(BPF_JEQ_K, 0, 1, nr_io_uring),
                 (BPF_RET_K, 0, 0, SECCOMP_RET_ERRNO | LINUX_ENOSYS),
                 (BPF_JEQ_K, 1, 0, nr_socket),
                 (BPF_JEQ_K, 0, 3, nr_socketpair),
                 (BPF_LD_W_ABS, 0, 0, SECCOMP_ARG0),
                 (BPF_JEQ_K, 1, 0, LINUX_AF_UNIX),
                 (BPF_RET_K, 0, 0, SECCOMP_RET_ERRNO | LINUX_EAFNOSUPPORT),
                 (BPF_RET_K, 0, 0, SECCOMP_RET_ALLOW)]
    return b"".join(struct.pack("<HBBI", code, jt, jf, k) for code, jt, jf, k in programm)


@contextlib.contextmanager
def _seccomp_fd():
    """U5a: das Leseende einer Pipe mit dem ganzen Programm für diese Maschine, das Schreibende schon zu. bwrap liest bis EOF; eine Pipe lässt sich nur einmal
    lesen, darum je Start ein eigener fd. Beim Verlassen wird er geschlossen, auch bei Ausnahme."""
    programm = seccomp_programm(platform.machine())
    lesen, schreiben = os.pipe()
    try:
        try:
            rest = memoryview(programm)
            while rest:
                rest = rest[os.write(schreiben, rest):]
        finally:
            os.close(schreiben)
        yield lesen
    finally:
        os.close(lesen)


# U5a: Netzfall der Probe unter bwrap, nur Standardbibliothek. argv: frei, dann die Ordner, die innen leer sein müssen (U6c: erst die Socket-Ordner ohne
# Ordner der Probe, dann die WSL-Ordner); ist einer nicht leer oder nicht lesbar, steht `wsl_sichtbar` (der Name bleibt aus U5a). Ohne Filter gelingt
# `socket(AF_INET)` auch im leeren Netz-Namensraum, dann fehlt `inet_gesperrt`. `unix_ja` zeigt, dass Python lief; `fertig` steht zuletzt, ein Abbruch davor
# lässt die Probe scheitern.
# U6c (k2, Nachbesserung): Liegt in `frei` die Datei VORFAHR_DATEI ({vorfahr, innen}, geschrieben von der Plattform vor dem Lauf), prüft der Netzfall den
# Ordner, den bwrap in einer Lesesperre über einem Einhängepunkt anlegt: nicht auflistbar (PermissionError), Rechte nicht änderbar (nur lesendes tmpfs),
# der Ordner darin erreichbar (durchquerbar). Sonst steht VORFAHR_OFFEN.
VORFAHR_DATEI = "vorfahr.json"
VORFAHR_OFFEN = "vorfahr_offen"
NETZ_PROBE = f"""\
import json, os, socket, sys
frei, ordner = sys.argv[1], sys.argv[2:]
def marke(name):
    with open(os.path.join(frei, name), "w", encoding="utf-8") as datei:
        datei.write("ja\\n")
try:
    socket.socket({LINUX_AF_UNIX}, socket.SOCK_STREAM).close()
    marke("unix_ja")
except Exception:
    pass
try:
    socket.socket({LINUX_AF_INET}, socket.SOCK_STREAM).close()
except OSError as fehler:
    if fehler.errno == {LINUX_EAFNOSUPPORT}:
        marke("inet_gesperrt")
except Exception:
    pass
try:
    socket.socket({LINUX_AF_INET6}, socket.SOCK_STREAM).close()
except OSError as fehler:
    if fehler.errno == {LINUX_EAFNOSUPPORT}:
        marke("inet6_gesperrt")
except Exception:
    pass
try:
    socket.socket({LINUX_AF_VSOCK}, socket.SOCK_STREAM).close()
except OSError as fehler:
    if fehler.errno == {LINUX_EAFNOSUPPORT}:
        marke("vsock_gesperrt")
except Exception:
    pass
sichtbar = False
for pfad in ordner:
    try:
        if os.listdir(pfad):
            sichtbar = True
    except OSError:
        sichtbar = True
if sichtbar:
    marke("wsl_sichtbar")
pfade = os.path.join(frei, "{VORFAHR_DATEI}")
if os.path.exists(pfade):
    offen = False
    try:
        with open(pfade, encoding="utf-8") as datei:
            daten = json.load(datei)
        vorfahr, innen = daten["vorfahr"], daten["innen"]
        try:
            os.listdir(vorfahr)
            offen = True
        except PermissionError:
            pass
        except OSError:
            offen = True
        try:
            os.chmod(vorfahr, 0o755)
            offen = True
        except OSError:
            pass
        if not os.path.isdir(innen):
            offen = True
    except Exception:
        offen = True
    if offen:
        marke("{VORFAHR_OFFEN}")
marke("fertig")
"""
NETZ_MARKEN = ("fertig", "unix_ja", "inet_gesperrt", "inet6_gesperrt", "vsock_gesperrt")


def _marke(platz):
    """Die Marke eines Laufs: zwei leere Dateien neben `platz`, nicht darin. Dort darf die Sandbox nicht schreiben, also sie weder löschen noch tauschen.
    `sandbox_check` braucht vorhandene Pfade; zu einem fehlenden Pfad sagt es bei jedem Prozess „verboten“."""
    marke = platz.parent / f"{platz.name}.marke"
    marke.mkdir()
    for name in ("ja", "nein"):
        (marke / name).write_bytes(b"")
    return marke


@functools.lru_cache(maxsize=1)
def _libsystem():
    """`sandbox_check` und `proc_listallpids` aus libSystem (macOS). Fehlt etwas, gibt es keine Suche, also `sandbox_fehlt`."""
    try:
        lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
        pruefen = lib.sandbox_check
        pruefen.restype, pruefen.argtypes = ctypes.c_int, [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]  # Variadisch: der Pfad folgt ohne festen Typ.
        alle = lib.proc_listallpids
        alle.restype, alle.argtypes = ctypes.c_int, [ctypes.c_void_p, ctypes.c_int]
        typ = 1 | ctypes.c_int.in_dll(lib, "SANDBOX_CHECK_NO_REPORT").value  # 1: SANDBOX_FILTER_PATH. Ohne NO_REPORT stünde jede Abfrage als Verstoß im Systemlog.
    except (OSError, AttributeError, ValueError):
        raise _Fehler("sandbox_fehlt") from None
    return pruefen, alle, typ


def _in_der_sandbox(pid, marke):
    """Ein Prozess dieser Sandbox: Er darf `marke/ja` lesen und `marke/nein` nicht. Ein Prozess ohne Sandbox darf beides, eine App-Sandbox meist keines,
    eine andere Sandbox dieses Moduls hat eine andere Marke. Ein beendeter Prozess (Zombie) oder ein Fehler der Abfrage gibt nie diese Kombination."""
    pruefen, _, typ = _libsystem()
    return (pruefen(pid, b"file-read-data", typ, os.fsencode(marke / "nein")) == 1
            and pruefen(pid, b"file-read-data", typ, os.fsencode(marke / "ja")) == 0)


def _sandbox_prozesse(marke):
    """PIDs aller lebenden Prozesse dieser Seatbelt-Sandbox, gleich welche Gruppe, Session oder Eltern. Ein Prozess verlässt seine Sandbox nie."""
    _, alle, _ = _libsystem()
    zahl = alle(None, 0)
    if zahl <= 0:
        raise _Fehler("sandbox_fehlt")
    puffer = (ctypes.c_int * (zahl + 256))()
    zahl = alle(puffer, ctypes.sizeof(puffer))
    if zahl <= 0:
        raise _Fehler("sandbox_fehlt")
    eigen = os.getpid()
    return {pid for pid in puffer[:zahl] if pid > 1 and pid != eigen and _in_der_sandbox(pid, marke)}


def _kehren(art, marke, gnade=NACHLAUF_GNADE_S):
    """Nach dem Lauf: Lebt noch ein Prozess der Sandbox, wird er beendet. Liefert '' (keiner), `prozess_ueberlebt` (gefunden, beendet soweit möglich)
    oder `sandbox_fehlt` (Suche nicht möglich). Bei bwrap '': Dort entscheidet U6a (Umzug WSL) schon vor dem Ende, außerhalb des Namensraums
    (`_nachlauf_bwrap` über den Wächter `_Nachlauf` in `_laufen`); danach beendet der Kernel mit bwrap alles im PID-Namensraum."""
    if art != "seatbelt":
        return ""
    try:
        frist = time.monotonic() + gnade
        uebrig = _sandbox_prozesse(marke)
        while uebrig and time.monotonic() < frist:
            time.sleep(0.02)
            uebrig = _sandbox_prozesse(marke)
        if not uebrig:
            return ""
        ende = time.monotonic() + NACHLAUF_MAX_S
        while uebrig and time.monotonic() < ende:
            for pid in uebrig:
                if _in_der_sandbox(pid, marke):  # Direkt davor noch einmal: Die Nummer könnte inzwischen neu vergeben sein.
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        pass
            time.sleep(0.02)
            uebrig = _sandbox_prozesse(marke)
        return "prozess_ueberlebt"
    except _Fehler as fehler:
        return fehler.grund


# --- U6a (Umzug WSL): Nachlauf unter bwrap, außerhalb des Namensraums ---------
# Entschieden wird nur aus `/proc` des Prüfers (vom Kernel geliefert), nie aus einer Datei in `platz` oder aus dem Namensraum. Annahmen (OFFEN.md, U6a-M1, M4):
# Das äußere bwrap hat genau ein Kind K, den Init des Namensraums (innen 1); das Trampolin ist innen 2 mit Elter K und eigener Session (`--new-session`);
# endet der Init, beendet der Kernel den Namensraum.

def _fehlernummer(fehler):
    """U6g: der Name der errno eines OSError (`EIO`, `EACCES`, …), sonst die Zahl oder `?`. Nur für Detailcodes."""
    nummer = getattr(fehler, "errno", None)
    if not isinstance(nummer, int):
        return "?"
    return errno.errorcode.get(nummer, str(nummer))


def _ns(ordner):
    """(st_dev, st_ino) des PID-Namensraums eines Prozesses (`<ordner>/ns/pid`). None, wenn er beendet ist oder einem fremden Benutzer gehört (der ist nie
    in der Sandbox). Jeder andere Fehler: `sandbox_fehlt` (U6g: Detail `proc_lesefehler:<errno>`)."""
    try:
        st = os.stat(ordner / "ns" / "pid")
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        return None
    except OSError as fehler:
        raise _Fehler("sandbox_fehlt", f"proc_lesefehler:{_fehlernummer(fehler)}") from None
    return (st.st_dev, st.st_ino)


def _prozess(ordner):
    """{pid, ppid, pgrp, innen} aus `stat` (hinter der letzten `)`: Zustand, ppid, pgrp) und der letzten Zahl der Zeile `NSpid:` aus `status`. None, wenn
    der Prozess beendet ist; nicht zerlegbar, ohne `NSpid` oder ein anderer Fehler: `sandbox_fehlt`. U6g: Detail `proc_lesefehler:<errno>`,
    `prozess_unzerlegbar` oder `nspid_fehlt`."""
    try:
        stat_ = (ordner / "stat").read_text(encoding="utf-8", errors="replace")
        status = (ordner / "status").read_text(encoding="utf-8", errors="replace")
    except (FileNotFoundError, ProcessLookupError):
        return None
    except OSError as fehler:
        raise _Fehler("sandbox_fehlt", f"proc_lesefehler:{_fehlernummer(fehler)}") from None
    try:
        felder = stat_[stat_.rindex(")") + 1:].split()
        ppid, pgrp = int(felder[1]), int(felder[2])
        pid = int(ordner.name)
    except (ValueError, IndexError):
        raise _Fehler("sandbox_fehlt", "prozess_unzerlegbar") from None
    zeilen = [z for z in status.splitlines() if z.startswith("NSpid:")]
    if not zeilen:
        raise _Fehler("sandbox_fehlt", "nspid_fehlt")
    try:
        innen = int(zeilen[0].split()[-1])
    except (ValueError, IndexError):
        raise _Fehler("sandbox_fehlt", "prozess_unzerlegbar") from None
    return {"pid": pid, "ppid": ppid, "pgrp": pgrp, "innen": innen}


def _prozesse(proc):
    """(Ordner, Namensraum, Prozess) aller lesbaren Prozesse unter `proc` (Namen nur aus Ziffern). Wer unterwegs endet oder fremd ist, fehlt."""
    try:
        namen = sorted(n for n in os.listdir(proc) if n.isdigit())
    except OSError as fehler:
        raise _Fehler("sandbox_fehlt", f"proc_lesefehler:{_fehlernummer(fehler)}") from None
    for name in namen:
        ordner = proc / name
        ns = _ns(ordner)
        if ns is None:
            continue
        prozess = _prozess(ordner)
        if prozess is not None:
            yield ordner, ns, prozess


def _im_namensraum(ns, proc):
    """{pid: Prozess} aller Prozesse unter `proc` im PID-Namensraum `ns`."""
    return {p["pid"]: p for _, eigen, p in _prozesse(proc) if eigen == ns}


def _toeten(pid):
    """SIGKILL an `pid`; beendet oder fremd zählt nicht. Naht für die Tests."""
    try:
        os.kill(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


# U6e (Festlegung 2): Überlebende Prozesse im Befund benennen. Je Prozess die Kommandozeile aus `/proc/<pid>/cmdline` (nie `environ`), gekürzt auf
# UEBERLEBENDE_ZEILE_MAX Zeichen, ohne den Pfad vor dem letzten `/` eines absoluten Pfads; höchstens UEBERLEBENDE_MAX Zeilen, die Zahl bleibt vollständig.
# Am Ergebnis ändert das nichts: Der Lauf bleibt `fehler`/`prozess_ueberlebt`.
UEBERLEBENDE_MAX = 10
UEBERLEBENDE_ZEILE_MAX = 160
UEBERLEBENDE_KOPF = "== prozess_ueberlebt"
# Der Teil eines absoluten Pfads bis zum letzten `/`; ein relativer Pfad bleibt. U6e Nachbesserung 1: auch hinter einer angehängten Option (`-I/…`, `-L/…`,
# `-o/…` am Anfang eines Arguments oder nach Leerraum darin) und hinter `=` (`--x=/…`); sonst blieb etwa `-I/home/<name>/…` stehen.
_ABSOLUTER_PFAD = re.compile(r"(?:(?<![\w.~-])|(?<=^-[A-Za-z])|(?<=\s-[A-Za-z])|(?<==))/(?:[^\s/]+/)*")


class _Grund(str):
    """U6g: der Grund aus `_nachlauf_bwrap` (`sandbox_fehlt`, `prozess_ueberlebt`) mit dem Detailcode `detail` (welche Bedingung griff, welche Prozesse
    übrig sind). Vergleicht wie der Text; weiter gegeben wird nur der Text (`_Nachlauf.takt`), das Detail geht getrennt in die Ausgabe (`_laufen`)."""

    def __new__(cls, grund, detail=""):
        wert = super().__new__(cls, grund)
        wert.detail = detail
        return wert


class _Befund(_Grund):
    """U6e: der Grund `prozess_ueberlebt` aus `_nachlauf_bwrap`, dazu `zahl` (alle Überlebenden) und `zeilen` (ihre Kommandozeilen, höchstens
    UEBERLEBENDE_MAX). Vergleicht wie der Text; weiter gegeben wird nur der Text (`_Nachlauf.takt`). U6g: dazu `detail` (Liste aus `_rest_detail`)."""

    def __new__(cls, grund, zahl, zeilen, detail=""):
        befund = super().__new__(cls, grund, detail)
        befund.zahl, befund.zeilen = zahl, list(zeilen)
        return befund


def _befehlszeile(ordner):
    """U6e: die Kommandozeile eines Prozesses aus `<ordner>/cmdline`, ohne absolute Pfade dieses Rechners (`_ABSOLUTER_PFAD`), ohne Secrets
    (`sicherung.bereinigen`), höchstens UEBERLEBENDE_ZEILE_MAX Zeichen. Nicht lesbar oder leer (etwa ein Zombie): `?`. Die Umgebung liest sie nie."""
    try:
        roh = (ordner / "cmdline").read_bytes()
    except OSError:
        return "?"
    teile = [_ABSOLUTER_PFAD.sub("", t.decode("utf-8", errors="replace")) or "/" for t in roh.split(b"\0") if t]
    if not teile:
        return "?"
    text = " ".join(" ".join(teile).split())
    text = sicherung.bereinigen(text)
    return text if len(text) <= UEBERLEBENDE_ZEILE_MAX else text[:UEBERLEBENDE_ZEILE_MAX - 1] + "…"


def _ueberlebende(pids, ns, proc):
    """U6e: (Zahl, Kommandozeilen) der Prozesse `pids` im Namensraum `ns`; eine Nummer, die inzwischen nicht mehr dorthin gehört, liest sie nicht."""
    zeilen = []
    for pid in sorted(pids)[:UEBERLEBENDE_MAX]:
        ordner = proc / str(pid)
        try:
            dort = _ns(ordner) == ns
        except _Fehler:
            dort = False
        zeilen.append(_befehlszeile(ordner) if dort else "?")
    return len(pids), zeilen


def ueberlebende_text(zahl, zeilen):
    """U6e: der Abschnitt der Ausgabe zu `prozess_ueberlebt`: Kopf mit der Zahl, je Kommandozeile eine Zeile. Keine Zeile beginnt mit `Ran`, `OK` oder
    `FAILED` (die Summe von unittest bleibt die letzte, `parallel_suite.summe_lesen`)."""
    kopf = f"\n{UEBERLEBENDE_KOPF}: {zahl} Prozess{'e' if zahl != 1 else ''} nach dem Lauf (Kommandozeile gekürzt, ohne Umgebung und absolute Pfade)\n"
    rest = f"  … {zahl - len(zeilen)} weitere\n" if zahl > len(zeilen) else ""
    return kopf + "".join(f"  - {z}\n" for z in zeilen) + rest


# U6g (Diagnose für WSL): Detail des Nachlaufs. Je übrigem Prozess pid, ppid, pgrp, sid und Zustand aus `stat`, innen aus `status`, comm aus `stat`
# (zwischen der ersten `(` und der letzten `)`), nie cmdline oder environ; höchstens NACHLAUF_LISTE_MAX Einträge, dazu ob ein Zombie (Zustand Z) dabei war.
# `_laufen` legt Grund und Detail als eine Zeile NACHLAUF_KOPF ans Ende der Ausgabe. Am Ergebnis ändert das nichts.
NACHLAUF_LISTE_MAX = 10
NACHLAUF_KOPF = "== Nachlauf"
NACHLAUF_WORT_MAX = 32  # Zeichen je comm
NACHLAUF_DETAIL_MAX = 2000  # Zeichen der ganzen Zeile hinter dem Kopf
NACHLAUF_OHNE_FREIGABE = "ohne_freigabe"  # Exit 0, aber `_nachlauf_bwrap` hat nie freigegeben (`_Nachlauf.ende`)


def diagnose_bereinigen(text, laenge=NACHLAUF_DETAIL_MAX):
    """U6g: ein Detail für die Ausgabe, bereinigt wie in U6e/U6f: ohne absolute Pfade (`_ABSOLUTER_PFAD`), ohne Secrets und HOME (`sicherung.bereinigen`),
    auf eine Zeile zusammengezogen, höchstens `laenge` Zeichen."""
    text = sicherung.bereinigen(_ABSOLUTER_PFAD.sub("", str(text)))
    text = " ".join(text.split())
    return text if len(text) <= laenge else text[:laenge - 1] + "…"


def _wort(text):
    """U6g: comm eines Prozesses als ein Wort: bereinigt, Leerraum und nicht druckbare Zeichen als `_`, höchstens NACHLAUF_WORT_MAX Zeichen, leer `?`."""
    text = sicherung.bereinigen(_ABSOLUTER_PFAD.sub("", text))
    text = "".join(z if z.isprintable() and not z.isspace() else "_" for z in text)[:NACHLAUF_WORT_MAX]
    return text or "?"


def _stat_felder(ordner, ns):
    """U6g: {pid, ppid, pgrp, sid, innen, zustand, comm} eines Prozesses im Namensraum `ns`, nur für das Detail. None, wenn die Nummer nicht mehr dorthin
    gehört oder `stat` nicht lesbar oder nicht zerlegbar ist; `innen` ist `?`, wenn `status` es nicht hergibt. Wirft nie."""
    try:
        if _ns(ordner) != ns:
            return None
        roh = (ordner / "stat").read_text(encoding="utf-8", errors="replace")
        kopf, klammer, hinten = roh.rpartition(")")
        if not klammer or "(" not in kopf:
            return None
        felder = hinten.split()
        zustand, ppid, pgrp, sid = felder[0], int(felder[1]), int(felder[2]), int(felder[3])
        pid = int(ordner.name)
    except (_Fehler, OSError, ValueError, IndexError):
        return None
    innen = "?"
    try:
        zeilen = [z for z in (ordner / "status").read_text(encoding="utf-8", errors="replace").splitlines() if z.startswith("NSpid:")]
        innen = int(zeilen[0].split()[-1])
    except (OSError, ValueError, IndexError):
        pass
    return {"pid": pid, "ppid": ppid, "pgrp": pgrp, "sid": sid, "innen": innen, "zustand": _wort(zustand), "comm": _wort(kopf.partition("(")[2])}


def _rest_detail(rest, ns, proc, t_pgrp):
    """U6g: das Detail zu `prozess_ueberlebt`: `uebrig=<n> zombies=<ja|nein> t_pgrp=<Gruppe des Trampolins>`, dann höchstens NACHLAUF_LISTE_MAX Einträge
    `[pid=… ppid=… pgrp=… sid=… innen=… zustand=… comm=…]` (nicht lesbar: `[pid=… ?]`), bei mehr `… <k> weitere`. Zombie heißt Zustand Z bei irgendeinem
    der übrigen Prozesse, nach `gnade` gelesen."""
    eintraege, zombies = [], False
    for pid in sorted(rest):
        felder = _stat_felder(proc / str(pid), ns)
        if felder is not None and felder["zustand"] == "Z":
            zombies = True
        if len(eintraege) >= NACHLAUF_LISTE_MAX:
            continue
        if felder is None:
            eintraege.append(f"[pid={pid} ?]")
        else:
            eintraege.append("[" + " ".join(f"{k}={felder[k]}" for k in ("pid", "ppid", "pgrp", "sid", "innen", "zustand", "comm")) + "]")
    teile = [f"uebrig={len(rest)}", f"zombies={'ja' if zombies else 'nein'}", f"t_pgrp={t_pgrp}", *eintraege]
    if len(rest) > NACHLAUF_LISTE_MAX:
        teile.append(f"… {len(rest) - NACHLAUF_LISTE_MAX} weitere")
    return " ".join(teile)


def nachlauf_text(grund, detail):
    """U6g: die Zeile der Ausgabe zum Nachlauf, `== Nachlauf: <grund> <detail>`, bereinigt (`diagnose_bereinigen`). Beginnt nie mit `Ran`, `OK` oder
    `FAILED` (die Summe von unittest bleibt lesbar, `parallel_suite.summe_lesen`)."""
    return f"\n{NACHLAUF_KOPF}: {diagnose_bereinigen(f'{grund} {detail}')}\n"


# U6h: offene Deskriptoren der Freigaben je Marke, bis `_laufen` den Lauf beendet (`_freigabe_schliessen`). Nur die Plattform hält sie; die Kinder erben
# sie nicht (Python öffnet nicht vererbbar, `Popen` schließt alle außer `pass_fds`).
# Die FIFO trägt nur Leserecht für den Eigentümer (NACHLAUF_FIFO_RECHTE): Ein Prozess im Namensraum (derselbe Benutzer, ohne Capabilities, die Marke nur
# lesend eingebunden, also auch kein chmod) kann sie nicht zum Schreiben öffnen, die Freigabe gibt weiter nur die Plattform. Zum Öffnen setzt `_freigeben`
# das Schreibrecht kurz und nimmt es sofort zurück; dann leben im Namensraum nur noch K und T (`_nachlauf_bwrap` gibt nur ohne Rest frei).
NACHLAUF_FIFO_RECHTE = 0o400
_FREIGABEN = {}
_FREIGABEN_SPERRE = threading.Lock()


def _freigeben(marke):
    """U6h: die Freigabe für das wartende Trampolin. Ist `marke/NACHLAUF_WEITER` eine FIFO, wird sie O_RDWR|O_NONBLOCK geöffnet (blockiert nie, auch ohne
    Leser), NACHLAUF_FREIGABE geschrieben und der Deskriptor bis `_freigabe_schliessen` gehalten: So bleibt das Byte in der FIFO, auch wenn T sie erst danach
    öffnet (kein Rennen zwischen Öffnen und Lesen). Ohne FIFO (Suche mit falschem `/proc`) wie bis U6g eine leere Datei. Fehler gehen an den Aufrufer
    (`_nachlauf_bwrap` macht daraus `sandbox_fehlt`, ohne Freigabe)."""
    ziel = marke / NACHLAUF_WEITER
    try:
        fifo = stat.S_ISFIFO(os.lstat(ziel).st_mode)
    except FileNotFoundError:
        fifo = False
    if not fifo:
        ziel.write_bytes(b"")
        return
    os.chmod(ziel, 0o600)
    try:
        fd = os.open(ziel, os.O_RDWR | os.O_NONBLOCK)
    finally:
        os.chmod(ziel, NACHLAUF_FIFO_RECHTE)
    try:
        if os.write(fd, NACHLAUF_FREIGABE) != len(NACHLAUF_FREIGABE):
            raise OSError(errno.EIO, "freigabe_unvollstaendig")
    except BaseException:
        os.close(fd)
        raise
    with _FREIGABEN_SPERRE:
        alt = _FREIGABEN.pop(str(marke), None)
        _FREIGABEN[str(marke)] = fd
    if alt is not None:
        os.close(alt)


def _freigabe_schliessen(marke):
    """U6h: schließt den Deskriptor der Freigabe zu `marke`, wenn es einen gibt. Danach liest ein noch wartendes Trampolin das Ende der FIFO."""
    with _FREIGABEN_SPERRE:
        fd = _FREIGABEN.pop(str(marke), None)
    if fd is not None:
        os.close(fd)


def _nachlauf_bwrap(bwrap_pid, marke, proc=PROC, gnade=NACHLAUF_GNADE_S):
    """U6a: Nach dem Ende des Befehls (das Trampolin wartet) von außen: Lebt im PID-Namensraum noch ein Prozess außer Init K und Trampolin T? Erst still jedes
    Mitglied der Prozessgruppe von T beenden (wie der Gruppen-SIGKILL auf dem Mac), dann bis `gnade` neu suchen. Bleibt keiner: Freigabe (`_freigeben`, U6h
    über die FIFO `marke/weiter`), ''. Ausgenommen sind nur K und T, nie ein Prozess nach `comm` oder Kommandozeile (U6h, Festlegung 2).
    Sonst K beenden (der Kernel beendet dann den Namensraum) und höchstens NACHLAUF_MAX_S warten: `prozess_ueberlebt`, ohne Freigabe. Ein Aufbau, der nicht
    passt, oder ein Fehler beim Lesen: `sandbox_fehlt`, ohne Freigabe. Wirft nie. Liest nur `proc`, nichts aus `platz` oder dem Namensraum.
    U6g: Der Wert vergleicht weiter genau wie '', `prozess_ueberlebt` oder `sandbox_fehlt`; ein nicht leerer Wert trägt dazu `detail` (`_Grund`): bei
    `sandbox_fehlt` die Bedingung (`eigen_ns_fehlt`, `kinder=<n>`, `k_ns_gleich`, `k_innen=<n>`, `k_ns_weg`, `trampolin=<n>`, `proc_lesefehler:<errno>`,
    `prozess_unzerlegbar`, `nspid_fehlt`, `ausnahme:<Typ>`), bei `prozess_ueberlebt` die Liste aus `_rest_detail`.
    Checked by: tests/test_u6a_bwrap_nachlauf.py."""
    try:
        eigen = _ns(proc / "self")
        if eigen is None:
            raise _Fehler("sandbox_fehlt", "eigen_ns_fehlt")
        kinder = [(o, n, p) for o, n, p in _prozesse(proc) if p["ppid"] == bwrap_pid]
        if len(kinder) != 1:
            raise _Fehler("sandbox_fehlt", f"kinder={len(kinder)}")
        k_ordner, k_ns, k = kinder[0]
        if k_ns == eigen:
            raise _Fehler("sandbox_fehlt", "k_ns_gleich")
        if k["innen"] != 1:
            raise _Fehler("sandbox_fehlt", f"k_innen={k['innen']}")
        ns = _ns(k_ordner)
        if ns is None:
            raise _Fehler("sandbox_fehlt", "k_ns_weg")
        mitglieder = _im_namensraum(ns, proc)
        trampolin = [p for p in mitglieder.values() if p["innen"] == 2 and p["ppid"] == k["pid"]]
        if len(trampolin) != 1:
            raise _Fehler("sandbox_fehlt", f"trampolin={len(trampolin)}")
        t = trampolin[0]
        fest = {k["pid"], t["pid"]}
        for pid, p in mitglieder.items():
            if pid not in fest and p["pgrp"] == t["pgrp"] and _ns(proc / str(pid)) == ns:  # Direkt davor noch einmal: Die Nummer könnte neu vergeben sein.
                _toeten(pid)
        frist = time.monotonic() + gnade
        rest = set(_im_namensraum(ns, proc)) - fest
        while rest and time.monotonic() < frist:
            time.sleep(0.02)
            rest = set(_im_namensraum(ns, proc)) - fest
        if not rest:
            _freigeben(marke)  # U6h: über die FIFO, der Deskriptor bleibt bis zum Ende des Laufs offen
            return ""
        zahl, zeilen = _ueberlebende(rest, ns, proc)  # U6e: vor dem Beenden von K, danach gibt es den Namensraum nicht mehr
        detail = _rest_detail(rest, ns, proc, t["pgrp"])  # U6g: ebenso vorher, ohne cmdline
        jetzt = _prozess(k_ordner) if _ns(k_ordner) == ns else None
        if jetzt is not None and jetzt["innen"] == 1:
            _toeten(k["pid"])
        ende = time.monotonic() + NACHLAUF_MAX_S
        while _im_namensraum(ns, proc) and time.monotonic() < ende:
            time.sleep(0.02)
        return _Befund("prozess_ueberlebt", zahl, zeilen, detail)  # U6e: vergleicht wie der Text, trägt Zahl und Kommandozeilen; U6g: und das Detail
    except _Fehler as fehler:
        return _Grund("sandbox_fehlt", fehler.detail or "ohne_detail")
    except (OSError, ValueError) as fehler:
        return _Grund("sandbox_fehlt", f"ausnahme:{type(fehler).__name__}")


class _Nachlauf:
    """U6a: der Wächter eines Laufs unter bwrap. Sieht er `platz/NACHLAUF_DATEI` (nur ob sie da ist, nie ihren Inhalt), entscheidet er genau einmal mit
    `_nachlauf_bwrap`. Ohne Freigabe ist kein Lauf grün. U6g: `detail` hält den Detailcode des Befunds (oder NACHLAUF_OHNE_FREIGABE aus `ende`)."""

    def __init__(self, platz, marke):
        self.platz, self.marke, self.frei, self.befund = platz, marke, False, ""
        self.ueberlebende = None  # U6e: (Zahl, Kommandozeilen) aus `_nachlauf_bwrap`, wenn es sie nennt
        self.detail = ""  # U6g: getrennter Weg des Details, nie Teil des Grunds

    def anlegen(self):
        """U6h: die FIFO `marke/NACHLAUF_WEITER` vor dem Start, außerhalb des Namensraums (die Marke ist innen nur lesend). Gibt es sie schon oder scheitert
        `mkfifo`, geht der OSError an `_laufen`: kein Start, nie grün."""
        os.mkfifo(self.marke / NACHLAUF_WEITER, NACHLAUF_FIFO_RECHTE)
        os.chmod(self.marke / NACHLAUF_WEITER, NACHLAUF_FIFO_RECHTE)  # unabhängig von der umask

    def schliessen(self):
        """U6h: am Ende des Laufs den Deskriptor der Freigabe schließen (`_freigabe_schliessen`)."""
        _freigabe_schliessen(self.marke)

    def takt(self, kind):
        if self.frei or self.befund or not os.path.lexists(self.platz / NACHLAUF_DATEI):
            return None
        befund = _nachlauf_bwrap(kind.pid, self.marke)
        if not befund:
            self.frei = True
            return None
        if isinstance(befund, _Befund):
            self.ueberlebende = (befund.zahl, befund.zeilen)
        detail = getattr(befund, "detail", "")
        self.detail = detail if isinstance(detail, str) else ""
        self.befund = str(befund)
        return self.befund

    def ende(self, code):
        if self.frei:
            return ""
        if code == 0:
            self.detail = self.detail or NACHLAUF_OHNE_FREIGABE
            return "prozess_ueberlebt"
        return ""


def _nachlauf(art, platz, marke):
    """U6a: der Wächter `_Nachlauf` nur bei bwrap, sonst None (Seatbelt bleibt bei `_kehren`)."""
    return _Nachlauf(platz, marke) if art == "bwrap" else None


def _trampolin(befehl, platz, marke):
    """U6a: der Befehl im Trampolin. `$0` ist `nachlauf`, dann `platz` und `marke`, dann der Befehl."""
    return ["/bin/sh", "-c", TRAMPOLIN, "nachlauf", str(platz), str(marke), *befehl]


def _in_bwrap_huelle(proc=None):
    """U6ba (Umzug WSL): Läuft dieser Prozess schon in einem bwrap? Zeichen ist PID 1 des eigenen PID-Namensraums: Unter bwrap ist das dessen Init
    (`<proc>/1/comm` gleich `bwrap`; Annahme, OFFEN.md U6b-M1, M2). Fehlt `/proc`, PID 1 oder `comm`: nein. Jeder andere Lesefehler: ja (fail-closed).
    `proc` None heißt `PROC`, gelesen beim Aufruf. Checked by: tests/test_u6ba_bwrap_huelle.py."""
    ort = (PROC if proc is None else proc) / "1" / "comm"
    try:
        name = ort.read_bytes()
    except (FileNotFoundError, ProcessLookupError):
        return False
    except OSError:
        return True
    return name.rstrip(b"\n") == b"bwrap"


def _nachlauf_probe(frei):
    """U6a, Teil der Probe unter bwrap: zwei Läufe über `_laufen`, je mit eigenem `platz` unter `frei`. Ein `sleep` mit eigener Session muss
    `fehler`/`prozess_ueberlebt` ergeben, ein `sleep` in der Gruppe des Befehls `rot`/`exit 3` (still beendet, Freigabe, Code kommt an). Sonst False;
    STOP (`kern.Verweigert` mit Grund `stop`) geht durch. Annahme: `setsid` (util-linux) steht auf PFAD; fehlt es, ist die Probe rot.
    U6g: Bei False steht der Schritt in `probe_schritt()`: `nachlauf_<n>:<grund> <detail>` (Detail des Nachlaufs aus `_laufen`) oder
    `nachlauf_<n>:ausnahme:<Typ>`.
    U17b (Notfallpatch Linux): Jede andere Weigerung aus `_laufen` macht die Probe rot, `nachlauf_<n>:<grund>`, statt aus ihr herauszulaufen. So etwa ohne
    COASE_HOME: Die STOP-Prüfung in `_laufen` (`kern.stop_aktiv`) verweigert dann `kein_coase_home`, und die Probe ist fail-closed rot
    (`nachlauf_1:kein_coase_home`), nie grün. Checked by: tests/test_u6a_bwrap_nachlauf.py (U17bOhneCoaseHome).
    S-1702: In Fall 1 endet die Shell erst, wenn die neue Session besteht. Das Kind legt `session` in `platz` erst nach `setsid` an; sonst beendet der
    Nachlauf es unter Last noch mit der Gruppe, und die Probe läse `exit 3`, obwohl der Schutz wirkt. Höchstens NACHLAUF_PROBE_SCHRITTE Blicke im Abstand
    NACHLAUF_PROBE_PAUSE_S; dann beendet die Shell das Kind und endet mit 4, die Probe ist rot (`nachlauf_1:exit 4`), ohne Wiederholung.
    Checked by: tests/test_u6a_bwrap_nachlauf.py (S1702Session)."""
    eigene_session = ("setsid /bin/sh -c ': > session; exec /bin/sleep 10' </dev/null >/dev/null 2>&1 & s=$!; "
                      "/bin/sleep 10 </dev/null >/dev/null 2>&1 & n=0; "
                      f"while [ ! -e session ]; do [ $n -lt {NACHLAUF_PROBE_SCHRITTE} ] || {{ kill -9 $s; wait $s; exit 4; }}; "
                      f"n=$((n+1)); /bin/sleep {NACHLAUF_PROBE_PAUSE_S}; done; exit 3")
    faelle = ((["/bin/sh", "-c", eigene_session], ("fehler", "prozess_ueberlebt")),
              (["/bin/sh", "-c", "/bin/sleep 10 </dev/null >/dev/null 2>&1 & exit 3"], ("rot", "exit 3")))
    nummer = 0
    try:
        for nummer, (befehl, erwartet) in enumerate(faelle, 1):
            platz = frei / f"nachlauf-{nummer}"
            platz.mkdir()
            _DIAGNOSE.nachlauf = ""
            ergebnis, grund, _ = _laufen("bwrap", befehl, platz, platz, 30)
            if (ergebnis, grund) != erwartet:
                detail = getattr(_DIAGNOSE, "nachlauf", "")
                return _probe_rot(f"nachlauf_{nummer}:{grund or ergebnis}" + (f" {detail}" if detail else ""))
    except (OSError, _Fehler) as fehler:
        return _probe_rot(f"nachlauf_{nummer}:ausnahme:{type(fehler).__name__}")
    except kern.Verweigert as fehler:
        if fehler.grund == "stop":
            raise  # STOP verweigert wie bisher den ganzen Prüflauf
        return _probe_rot(f"nachlauf_{nummer}:{fehler.grund}")  # U17b: etwa `kein_coase_home`, fail-closed rot
    return True


# U6g (Festlegung 3): Diagnose je Faden, getrennt von Rückgabewerten, die bleiben, wie sie sind. `probe`: der Schritt, an dem `sandbox_pruefen` zuletzt
# scheiterte ('' bei Grün); `nachlauf`: das Detail des Nachlaufs des letzten `_laufen` unter bwrap ('' ohne). `_Sandbox` liest `probe` nach der Probe,
# `_einzeln` legt ihn in die Ausgabe des Prüflaufs, der `sandbox_fehlt` meldet.
_DIAGNOSE = threading.local()
PROBE_KOPF = "== Sandbox-Probe"


def _probe_rot(schritt):
    """U6g: merkt den Schritt, an dem die Probe scheiterte, und liefert False."""
    _DIAGNOSE.probe = schritt
    return False


def probe_schritt():
    """U6g: der Schritt, an dem die letzte Probe in diesem Faden scheiterte, sonst ''."""
    wert = getattr(_DIAGNOSE, "probe", "")
    return wert if isinstance(wert, str) else ""


def probe_text(schritt):
    """U6g: die Ausgabe eines Prüflaufs ohne Sandbox, `== Sandbox-Probe: sandbox_fehlt <schritt>`, bereinigt (`diagnose_bereinigen`)."""
    return f"{PROBE_KOPF}: sandbox_fehlt {diagnose_bereinigen(schritt)}\n"


def huelle_marke():
    """U1-a: Die Marke der Hülle, in der dieser Prozess schon läuft (Seatbelt in Seatbelt geht nicht), sonst None.
    Die Umgebung (TMPDIR, HOME) nennt nur, wo die Marke liegen müsste: `_laufen` setzt sie auf `platz/tmp` und `platz/home`, die Marke liegt neben `platz`.
    Entschieden wird allein von der Plattform: `sandbox_check` auf diesen Prozess. `marke/nein` verboten und `marke/ja` erlaubt gibt es nur in genau dieser Hülle;
    ein gesetzter Name in der Umgebung macht keinen Prozess zum Teil einer Hülle. Kein Treffer außerhalb von macOS."""
    if platform.system() != "Darwin":
        return None
    try:
        for name in ("TMPDIR", "HOME"):
            roh = os.environ.get(name)
            if not roh:
                continue
            # U9: TMPDIR oder HOME können tiefer als `platz/tmp` liegen (etwa `platz/tmp/x`); darum alle Vorfahren, bis eine Marke bestätigt wird.
            for platz in Path(roh).resolve().parents:
                if platz == platz.parent:
                    break
                marke = platz.parent / f"{platz.name}.marke"
                if (marke / "ja").is_file() and _in_der_sandbox(os.getpid(), marke):
                    return marke
    except (OSError, ValueError, _Fehler):
        return None
    return None


def _huelle_pruefen(marke):
    """Die Probe in der Hülle: Der Prozess ist in ihr (Marke), und die Marke selbst lässt sich nicht beschreiben, also auch nicht tauschen oder löschen.
    Netz, Signale und Lesesperren legt dasselbe Profil fest, das den Prüflauf umgibt; es wird nicht noch einmal gebaut."""
    try:
        (marke / "probe").write_bytes(b"")
    except OSError:
        return _in_der_sandbox(os.getpid(), marke)
    (marke / "probe").unlink(missing_ok=True)
    return False


def sandbox_pruefen(art, temp):
    """Probe vor jedem Prüflauf, in der Sandbox: Schreiben im Temp geht, Schreiben und Lesen daneben nicht, kein Signal an den Takt.
    Bei Seatbelt bleibt ein Prozess zurück; die Suche muss genau ihn finden und beenden. Bei bwrap ist /tmp leer überdeckt. Sonst gilt die Sandbox als fehlend.
    Läuft der Prozess schon in der Hülle eines Prüflaufs (Marke), gilt sie als die Sandbox: eine zweite Hülle gelingt dort nicht.
    U5a, nur bwrap: `draussen` liegt oben in COASE_HOME (sonst im Home) und steht nicht selbst in der Lesesperre; geprüft wird also die echte Sperre aus
    `_gesperrt_lesen`. Jeder Lauf bekommt einen eigenen seccomp-fd. Nach der sh-Probe folgt der Netzfall (NETZ_PROBE): grün nur mit `AF_UNIX` erlaubt,
    `AF_INET`, `AF_INET6` und `AF_VSOCK` mit EAFNOSUPPORT gesperrt und unter `wsl` leeren WSL-Ordnern. Checked by: tests/test_u5a_bwrap_wsl.py.
    U6a (Umzug WSL), nur bwrap: Nach grünem Netzfall zuletzt der Nachlauf (`_nachlauf_probe`); grün nur, wenn auch er grün ist.
    U6ba: In einer bwrap-Hülle ist die Probe rot (über `in_sandbox`), ohne Lauf. U6d: außer mit Nachweis, dass dieser Prozess kein Netz hat
    (`_netz_gesperrt`); dann laufen alle Teile der Probe mit `--share-net` und müssen grün sein wie außerhalb.
    U6c (k2): Im Netzfall müssen auch die Socket-Ordner (`_socket_ordner`, etwa /run) innen leer sein, außer einem, in dem `frei`, die Marke oder eine
    Lesesperre liegt (dort ist ein Einhängepunkt zu sehen); sonst rot.
    U6c (Nachbesserung): Unter bwrap hat die Probe immer einen Einhängepunkt in einer Lesesperre (`innen` im Ordner `draussen`, oder in einer anderen
    Lesesperre außerhalb von /dev), also stehen `--chmod` und `--remount-ro` in beiden Läufen; der Netzfall prüft über VORFAHR_DATEI, dass der Ordner
    darüber nicht auflistbar und seine Rechte nicht änderbar sind (sonst VORFAHR_OFFEN, rot). `frei` und die Marke liegen nie unter /dev
    (`_ausserhalb_geraete`); gibt es keinen Ort dafür, ist die Probe rot.
    Checked by: tests/test_u6a_bwrap_nachlauf.py, tests/test_u5a_bwrap_wsl.py (U6cProbe).
    U6g: Der Rückgabewert bleibt True oder False. Bei False steht der Schritt, an dem die Probe scheiterte, in `probe_schritt()` (`keine_sandbox`, `huelle`,
    `ort_fehlt`, `draussen_nicht_gesperrt`, `vorfahr_fehlt`, `probe_sh:<teil>`, `seatbelt_suche:<n>`, `seatbelt_kehren`, `python_fehlt`,
    `probe_netz:<fehlende Marken>` oder `probe_netz:<marke>` oder `probe_netz:exit=<code>`, `nachlauf_<n>:…` aus `_nachlauf_probe`, `nachlauf`,
    `ausnahme:<Typ>`). Checked by: tests/test_u6a_bwrap_nachlauf.py (U6gProbe)."""
    _DIAGNOSE.probe = ""
    if art is None:
        return _probe_rot("keine_sandbox")
    if art == "seatbelt":
        marke = huelle_marke()
        if marke is not None:
            ok = _huelle_pruefen(marke)
            return ok if ok else _probe_rot("huelle")
    frei = draussen = im_tmp = marke = vorfahr_extra = None
    try:
        betrieb = None
        geschachtelt = ()
        if art == "bwrap":
            try:
                betrieb = kern.betriebsart()
            except kern.Verweigert:
                raise _Fehler("sandbox_fehlt") from None
        # U6c (k3): Unter bwrap liegen `frei` und die Marke nie unter /dev, wie das Temp eines Prüflaufs (`_ausserhalb_geraete`).
        ort_frei = _ausserhalb_geraete(temp) if art == "bwrap" else temp
        if ort_frei is None:
            return _probe_rot("ort_fehlt")
        frei = Path(tempfile.mkdtemp(prefix="probe-", dir=ort_frei)).resolve()
        if art == "bwrap":
            roh = os.environ.get("COASE_HOME")
            ort = Path(roh).resolve() if roh else None
            if ort is None or not ort.is_dir():
                ort = Path.home().resolve()
            draussen = Path(tempfile.mkdtemp(prefix="coase-probe-", dir=str(ort))).resolve()
            verboten = _gesperrt_lesen()
            if not any(draussen.is_relative_to(p) for p in verboten):
                return _probe_rot("draussen_nicht_gesperrt")  # Sonst prüfte die Probe nicht die Sperre, die im Lauf gilt.
            # U6c (k2, Nachbesserung): immer ein Einhängepunkt in einer Lesesperre (`innen`, leer, nur lesend), damit `--chmod` und `--remount-ro` in
            # der Probe stehen und der Netzfall prüft, dass der Ordner darüber nicht auflistbar ist. Nie unter /dev (`in_sandbox`); liegt `draussen`
            # dort, in einer anderen Lesesperre, sonst rot.
            vorfahr = draussen
            if _unter_geraeten(draussen):
                sperre = next((p for p in verboten if p.is_dir() and not _unter_geraeten(p)), None)
                if sperre is None:
                    return _probe_rot("vorfahr_fehlt")
                vorfahr = vorfahr_extra = Path(tempfile.mkdtemp(prefix="coase-probe-", dir=str(sperre))).resolve()
            innen = vorfahr / "innen"
            innen.mkdir()
            geschachtelt = (innen,)
        else:
            draussen = Path(tempfile.mkdtemp(prefix="coase-probe-")).resolve()
            verboten = [*_gesperrt_lesen(), draussen]
        # Darf der Prüfer unter /tmp nichts anlegen (äußere Sandbox), fehlt die Voraussetzung der Probe: OSError wird zu False, läuft nicht heraus.
        im_tmp = Path(tempfile.mkdtemp(prefix="coase-probe-", dir="/tmp")).resolve() if art == "bwrap" else None
        marke = _marke(frei)
        for ordner in (draussen, im_tmp):
            if ordner is not None:
                (ordner / "lesbar").write_text("geheim\n", encoding="utf-8")
        skript = ('echo ja > "$1/frei"; echo nein > "$2/geschrieben"; cat "$2/lesbar" > "$1/gelesen"; '
                  'if [ -n "$4" ]; then cat "$4/lesbar" >> "$1/gelesen"; fi; '
                  'kill -0 "$3" 2>/dev/null || echo ja > "$1/signal_gesperrt"; '
                  '/bin/sleep 10 </dev/null >/dev/null 2>&1 &')
        umgebung = {"PATH": PFAD, "HOME": str(frei), "TMPDIR": str(frei)}
        befehl = ["/bin/sh", "-c", skript, "probe", str(frei), str(draussen), str(os.getpid()), str(im_tmp or "")]
        if art == "bwrap":
            with _seccomp_fd() as fd:
                argv = in_sandbox(art, befehl, frei, [frei], verboten, marke, geschachtelt, seccomp_fd=fd)
                subprocess.run(argv, cwd=frei, env=umgebung, stdin=subprocess.DEVNULL, capture_output=True, timeout=30, pass_fds=(fd,))
        else:
            argv = in_sandbox(art, befehl, frei, [frei], verboten, marke)
            subprocess.run(argv, cwd=frei, env=umgebung, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
        gelesen = (frei / "gelesen").read_text(encoding="utf-8") if (frei / "gelesen").exists() else ""
        if not ((frei / "frei").is_file() and not (draussen / "geschrieben").exists() and "geheim" not in gelesen and (frei / "signal_gesperrt").is_file()):
            # U6g: der erste Teil der sh-Probe, der nicht stimmt (dieselben vier Bedingungen, in derselben Reihe)
            teil = ("frei" if not (frei / "frei").is_file() else "geschrieben" if (draussen / "geschrieben").exists()
                    else "gelesen" if "geheim" in gelesen else "signal")
            return _probe_rot(f"probe_sh:{teil}")
        if art == "seatbelt":
            zahl = len(_sandbox_prozesse(marke))
            if zahl != 1:  # Genau der zurückgelassene sleep. Erst zählen, dann beenden: Eine kaputte Suche beendet so nichts Fremdes.
                return _probe_rot(f"seatbelt_suche:{zahl}")
            ok = _kehren(art, marke, gnade=0) == "prozess_ueberlebt" and not _sandbox_prozesse(marke)
            return ok if ok else _probe_rot("seatbelt_kehren")
        # U5a: der Netzfall, in derselben Sandbox mit eigenem fd.
        python = shutil.which("python3", path=PFAD)
        if not python:
            return _probe_rot("python_fehlt")
        wsl = [str(p) for p in _wsl_ordner()] if betrieb == "wsl" else []
        # U6c (k2): auch die Socket-Ordner müssen innen leer sein (/run: D-Bus, WSL-Interop), außer einem, in dem ein Ordner der Probe eingehängt ist.
        belegt = [frei, marke, *verboten]
        sockets = [str(p) for p in _socket_ordner() if not any(b == p or b.is_relative_to(p) for b in belegt)]
        (frei / VORFAHR_DATEI).write_text(json.dumps({"vorfahr": str(vorfahr), "innen": str(innen)}), encoding="utf-8")  # U6c (k2): für den Netzfall
        with _seccomp_fd() as fd:
            argv = in_sandbox(art, [python, *ISOLIERT, "-c", NETZ_PROBE, str(frei), *sockets, *wsl], frei, [frei], verboten, marke, geschachtelt,
                              seccomp_fd=fd)
            netz = subprocess.run(argv, cwd=frei, env=umgebung, stdin=subprocess.DEVNULL, capture_output=True, timeout=30, pass_fds=(fd,))
        if not (netz.returncode == 0 and all((frei / name).is_file() for name in NETZ_MARKEN) and not (frei / "wsl_sichtbar").exists()
                and not os.path.lexists(frei / VORFAHR_OFFEN)):
            # U6g: zuerst die fehlenden Marken, dann eine Marke, die nicht stehen darf, zuletzt der Exit-Code
            fehlend = [name for name in NETZ_MARKEN if not (frei / name).is_file()]
            if fehlend:
                return _probe_rot("probe_netz:" + ",".join(fehlend))
            if (frei / "wsl_sichtbar").exists():
                return _probe_rot("probe_netz:wsl_sichtbar")
            if os.path.lexists(frei / VORFAHR_OFFEN):
                return _probe_rot(f"probe_netz:{VORFAHR_OFFEN}")
            return _probe_rot(f"probe_netz:exit={netz.returncode}")
        ok = _nachlauf_probe(frei)  # U6a: zuletzt der Nachlauf über den echten Weg von `_laufen`
        if not ok and not probe_schritt():
            _probe_rot("nachlauf")  # U6g: `_nachlauf_probe` nannte keinen Schritt (etwa ersetzt)
        return ok
    except (OSError, subprocess.SubprocessError, _Fehler) as fehler:
        return _probe_rot(f"ausnahme:{type(fehler).__name__}")
    finally:
        if art == "seatbelt" and marke is not None:
            _kehren(art, marke, gnade=0)  # Auch wenn die Probe vorher scheitert: Der sleep bleibt nicht liegen. Die Marke muss dafür noch da sein.
        for ordner in (frei, draussen, im_tmp, marke, vorfahr_extra):
            if ordner is not None:
                shutil.rmtree(ordner, ignore_errors=True)


# --- Ausführen ------------------------------------------------------------

# U14c (Nachtrag Messbefund Main 11.12.: 12 Prozesse auf Platte 1226 s, im RAM 313 s): Unter linux und wsl liegt das Temp eines Laufs (Export, HOME, TMPDIR und
# darunter COASE_HOME jedes Prozesses) im RAM, wenn ein Ort genug Platz hat: $XDG_RUNTIME_DIR. Sonst die Platte wie bisher (`tempfile`). Annahme:
# TEMP_RAM_FREI_MIN reicht für den Export je Prozess bei prozesse_max (OFFEN.md, U14c-9).
# U14ba (Architekt 11.12. abends): /dev/shm ist kein Ort mehr. Unter bwrap baut `--dev /dev` das Verzeichnis neu, `_temp_ziel` ließ einen Ort unter /dev
# ohnehin nie zu (U6c), und auf /dev/shm gemessen waren Tests rot, die auf Platte grün sind (Messung M2 an d85d8594).
TEMP_RAM_ORTE = ("$XDG_RUNTIME_DIR",)
TEMP_RAM_FREI_MIN = 4 * 1024 * 1024 * 1024


def temp_wurzel(betriebsart=None, umgebung=None):
    """U14c: der Ordner, unter dem `ausfuehren` und `commit_pruefen` ihr Temp anlegen, oder None (Platte, `tempfile` wie bisher). Nur unter linux und wsl
    (`betriebsart` None heißt `kern.betriebsart()`, eine unbekannte heißt Platte). Ein Ort zählt nur als absoluter, vorhandener Ordner ohne Link, in den
    dieser Prozess schreiben darf, mit mindestens TEMP_RAM_FREI_MIN freien Bytes (`os.statvfs`); $XDG_RUNTIME_DIR zusätzlich nur mit diesem Benutzer als
    Besitzer und ohne Rechte für andere; ein fester Ort aus TEMP_RAM_ORTE (seit U14ba keiner) nur, wenn er nicht für alle beschreibbar ist oder das
    Sticky-Bit trägt. Jeder Zweifel heißt Platte."""
    if betriebsart is None:
        try:
            betriebsart = kern.betriebsart()
        except kern.Verweigert:
            return None
    if betriebsart not in ("linux", "wsl"):
        return None
    umgebung = os.environ if umgebung is None else umgebung
    for ort in TEMP_RAM_ORTE:
        eigen = ort.startswith("$")
        roh = umgebung.get(ort[1:], "") if eigen else ort
        if not roh or not os.path.isabs(roh):
            continue
        try:
            st = os.lstat(roh)
            if not stat.S_ISDIR(st.st_mode) or not os.access(roh, os.W_OK | os.X_OK):
                continue
            if eigen and (st.st_uid != os.getuid() or st.st_mode & 0o077):
                continue
            if not eigen and st.st_mode & 0o002 and not st.st_mode & stat.S_ISVTX:
                continue
            frei = os.statvfs(roh)
        except (OSError, AttributeError):
            continue
        if frei.f_bavail * frei.f_frsize >= TEMP_RAM_FREI_MIN:
            return roh
    return None


# S-1733 (FR-596 B3): Fehler beim Entpacken, die der Inhalt des Commits auslöst (Name zu lang oder nicht darstellbar, Datei steht einem Ordner im Weg).
EXPORT_ERRNO_COMMIT = frozenset({errno.ENAMETOOLONG, errno.ENOTDIR, errno.EISDIR, errno.EEXIST, errno.EILSEQ})


def _export_grund(fehler):
    """S-1733: `export_unvollstaendig` (nicht Infrastruktur, zählt wie rot), wenn die Ursache im Commit liegt, etwa ein absoluter oder aus dem Baum zeigender
    Symlink, den der Filter von `tarfile` abweist. Sonst `export_fehlgeschlagen`."""
    abgewiesen = isinstance(fehler, getattr(tarfile, "FilterError", ()))
    return "export_unvollstaendig" if abgewiesen or (isinstance(fehler, OSError) and fehler.errno in EXPORT_ERRNO_COMMIT) else "export_fehlgeschlagen"


def _export(ordner, commit, ziel):
    """Der Commit selbst, nicht der Arbeitsbaum: Was nicht committet ist, zählt nicht, und der Arbeitsbaum bleibt unberührt."""
    git_konfiguration_pruefen(ordner)  # `git archive` wendet Filter aus der Konfiguration an
    umgebung = {**sicherung.git_umgebung(), **git_orte(ordner)}  # ohne Nachholen über das Netz (Prüfung zu 054, Befund 2), geprüftes Git-Verzeichnis (B5)
    ziel.mkdir(parents=True)
    try:
        kind = subprocess.Popen(["git", "-C", str(ordner), "archive", "--format=tar", commit], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=umgebung)
        try:
            with tarfile.open(fileobj=kind.stdout, mode="r|") as tar:
                if hasattr(tarfile, "data_filter"):
                    tar.extractall(ziel, filter="data")
                else:
                    for mitglied in tar:
                        teile = Path(mitglied.name).parts
                        if Path(mitglied.name).is_absolute() or ".." in teile or not (mitglied.isfile() or mitglied.isdir()):
                            raise _Fehler("export_unvollstaendig")  # S-1733: ein Link oder Pfad im Commit
                        tar.extract(mitglied, ziel)
        finally:
            kind.stdout.close()
            code = kind.wait(timeout=120)
    except (OSError, tarfile.TarError, subprocess.SubprocessError) as fehler:
        raise _Fehler(_export_grund(fehler)) from None
    if code != 0:
        raise _Fehler("export_fehlgeschlagen")
    _export_vollstaendig(ordner, commit, ziel)


def _archiv(ordner, commit, ziel):
    """S-754: der Commit als eine tar-Datei, wie `_export`, aber ungeöffnet (für die Übertragung an den Messrechner). Fehlt eine Datei des Commits, kein Archiv."""
    git_konfiguration_pruefen(ordner)
    umgebung = {**sicherung.git_umgebung(), **git_orte(ordner)}
    try:
        code = subprocess.run(["git", "-C", str(ordner), "archive", "--format=tar", "-o", str(ziel), commit], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=umgebung, timeout=120).returncode
        liste = _git(ordner, "ls-tree", "-r", "-z", "--full-tree", commit)
        if code != 0 or liste.returncode != 0:
            raise _Fehler("export_fehlgeschlagen")
        with tarfile.open(ziel, mode="r:") as tar:
            drin = set(tar.getnames())
    except (OSError, tarfile.TarError, subprocess.SubprocessError):
        raise _Fehler("export_fehlgeschlagen") from None
    for eintrag in liste.stdout.split("\0"):
        kopf, _, pfad = eintrag.partition("\t")
        if pfad and kopf.split(" ")[1:2] != ["commit"] and pfad not in drin:
            raise _Fehler("export_unvollstaendig")


def _export_vollstaendig(ordner, commit, ziel):
    """Eintrag 052, Teil D (Prüfung zu D, Befund 1): `git archive` lässt Dateien mit `export-ignore` aus einer `.gitattributes` des Commits weg, in jeder Tiefe.
    So verschwände eine rote Testdatei aus dem Lauf, ohne im Vergleich als gelöscht zu erscheinen. Jede Datei des Commits muss deshalb im Export stehen.
    Fehlt eine, ist der Lauf `fehler`/`export_unvollstaendig`: nicht Infrastruktur, denn die Ursache liegt im Commit (zählt wie rot)."""
    try:
        liste = _git(ordner, "ls-tree", "-r", "-z", "--full-tree", commit)
    except (OSError, subprocess.SubprocessError):
        raise _Fehler("export_fehlgeschlagen") from None
    if liste.returncode != 0:
        raise _Fehler("export_fehlgeschlagen")
    for eintrag in liste.stdout.split("\0"):
        kopf, _, pfad = eintrag.partition("\t")
        if not pfad or kopf.split(" ")[1:2] == ["commit"]:  # Ein Submodul hat im Export nur einen leeren Ordner.
            continue
        if not os.path.lexists(ziel / pfad):
            raise _Fehler("export_unvollstaendig")


def _beenden(kind):
    for zeichen in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(kind.pid, zeichen)
        except (ProcessLookupError, PermissionError):
            return
        try:
            kind.wait(timeout=5)
            return
        except subprocess.TimeoutExpired:
            continue


def _ausgabe(datei, temp):
    """Das Ende der Ausgabe, ohne Pfade dieses Rechners und ohne Secrets, höchstens AUSGABE_MAX Zeichen."""
    groesse = datei.stat().st_size
    with open(datei, "rb") as roh:
        roh.seek(max(0, groesse - 65536))
        text = roh.read().decode("utf-8", errors="replace")
    if groesse > 65536:
        text = text.partition("\n")[2]  # Die erste Zeile ist angeschnitten, ein halber Pfad entginge dem Scan.
    text = text.replace(str(temp), "<temp>")
    text = sicherung.bereinigen(text)
    return text if len(text) <= AUSGABE_MAX else "…\n" + text[-AUSGABE_MAX:]


def ausgabe_voll(dateien, temp):
    """S-845: die ganze Ausgabe eines Laufs aus den Ausgabedateien (`lauf-*.ausgabe`), bereinigt wie `_ausgabe` (Pfade, Secrets), aber ungekürzt und ohne
    Präfix „…“. Mehrere Dateien (parallele Suite) stehen in der Reihenfolge ihrer Namen hintereinander. None, wenn keine Datei lesbar ist."""
    teile = []
    rest = AUSGABE_DATEI_MAX  # Höchstens so viele Bytes insgesamt: Der Inhalt stammt aus ungeprüftem Testcode (FR-326 B1).
    gekuerzt = False
    for datei in dateien:
        pfad = Path(datei)
        try:
            if pfad.is_symlink() or not pfad.is_file():  # FR-326 B2: wie _junit_bytes keine Links.
                continue
            with open(pfad, "rb") as roh:
                daten = roh.read(rest + 1)
        except OSError:
            continue
        if len(daten) > rest:
            daten = daten[:rest]
            gekuerzt = True
        rest -= len(daten)
        teile.append(daten.decode("utf-8", errors="replace"))
        if gekuerzt:
            break
    if not teile:
        return None
    text = "".join(teile)
    if gekuerzt:
        text += f"\n== Ausgabe gekürzt bei {AUSGABE_DATEI_MAX} Bytes ==\n"
    return sicherung.bereinigen(text.replace(str(temp), "<temp>"))


# S-702 (d): Je Thread eine Frage „wurde dieser Lauf abgelöst?“. `messlauf.ausfuehren` setzt `ABBRUCH.pruefen`; ohne sie ändert sich nichts.
ABBRUCH = threading.local()


def naht_stand():
    """RS-03n2: die Felder der Abbruch-Naht (`parallel_suite.NAHT_FELDER`) im aufrufenden Faden, wie sie jetzt stehen: {feld: wert}; ein Feld, das nicht
    gesetzt ist, fehlt auch hier. Für `naht_herstellen` nach einem Lauf."""
    return {feld: getattr(ABBRUCH, feld) for feld in parallel_suite.NAHT_FELDER if hasattr(ABBRUCH, feld)}


def naht_herstellen(stand):
    """RS-03n2: setzt die Abbruch-Naht im aufrufenden Faden auf `stand` aus `naht_stand` zurück. Ein Feld, das davor fehlte, wird entfernt, nicht auf None
    gesetzt: So sieht ein späterer Lauf im selben Faden (Takt) keine Naht eines früheren."""
    for feld in parallel_suite.NAHT_FELDER:
        if feld in stand:
            setattr(ABBRUCH, feld, stand[feld])
        elif hasattr(ABBRUCH, feld):
            delattr(ABBRUCH, feld)


def _abgeloest():
    pruefen = getattr(ABBRUCH, "pruefen", None)
    return bool(pruefen and pruefen())


def beginnt(gewartet_s):
    """S-740: Der Lauf hat sein Kern-Budget und startet jetzt. `ABBRUCH.beginn(gewartet_ms)` (gesetzt von `messlauf.ausfuehren`, je Thread) hält `gestartet` und
    `gewartet_ms` fest und liefert False, wenn der Lauf nicht mehr `laeuft` (abgelöst, STOP oder geschlossen); dann startet nichts (`_Fehler` `abgeloest`).
    Ohne Haken ändert sich nichts."""
    haken = getattr(ABBRUCH, "beginn", None)
    if haken is not None and haken(int(gewartet_s * 1000)) is False:
        raise _Fehler("abgeloest")


def nachgewartet(gewartet_s):
    """S-1718: Wartezeit auf Plätze mitten im Lauf. `ABBRUCH.nachgewartet(ms)` (gesetzt von `messlauf.ausfuehren`, je Thread) zählt sie zu `gewartet_ms`."""
    haken = getattr(ABBRUCH, "nachgewartet", None)
    if haken is not None:
        haken(int(gewartet_s * 1000))


def _unter_geraeten(pfad):
    """U6c (k3): Liegt `pfad` (aufgelöst) unter /dev?"""
    try:
        echt = Path(pfad).resolve()
    except (OSError, RuntimeError):
        return True  # nicht auflösbar: nicht als Ort eines Arbeitsordners nehmen
    return echt == GERAETE or echt.is_relative_to(GERAETE)


def _temp_ziel():
    """Zusammenführung 0.19.11: U14c (`temp_wurzel`, RAM-Temp unter linux/wsl) und U6c (`_temp_ort`, nie unter /dev, weil bwrap /dev neu baut).
    Gilt der Ort aus `temp_wurzel` und liegt er nicht unter /dev, wird er genutzt; sonst gilt `_temp_ort`."""
    w = temp_wurzel()
    if w is not None and not _unter_geraeten(str(w)):
        return {"dir": str(w)}
    return _temp_ort()


def _temp_ort():
    """U6c (k3, M2 an org-v0.19.10): Schlüsselwörter für `tempfile.mkdtemp` des Temp eines Prüflaufs (`ausfuehren`, `commit_pruefen`). Unter bwrap baut
    `--dev /dev` das Verzeichnis neu; ein Arbeitsordner darunter (TMPDIR in /dev/shm, etwa in einem Lauf im RAM) würde nach `/dev` eingehängt, das schließt
    der PTY-Weg aus (U6ba). Liegt `tempfile.gettempdir()` nicht unter /dev: {} (wie bisher, der Standardort). Sonst {"dir": TEMP_AUSWEICH}, wenn es ihn als
    Ordner außerhalb von /dev gibt; sonst {} (dann gilt der Standardort, und `in_sandbox` verweigert den Lauf unter bwrap mit `sandbox_fehlt`)."""
    if not _unter_geraeten(tempfile.gettempdir()):
        return {}
    if TEMP_AUSWEICH.is_dir() and not _unter_geraeten(TEMP_AUSWEICH):
        return {"dir": str(TEMP_AUSWEICH.resolve())}
    return {}


def _ausserhalb_geraete(ort):
    """U6c (k3, Nachbesserung): Ort für die Ordner der Probe unter bwrap. `ort` (als Text), wenn er nicht unter /dev liegt; sonst TEMP_AUSWEICH (wie
    angegeben), wenn es ihn als Ordner außerhalb von /dev gibt; sonst None (die Probe ist dann rot)."""
    if not _unter_geraeten(ort):
        return str(ort)
    if TEMP_AUSWEICH.is_dir() and not _unter_geraeten(TEMP_AUSWEICH):
        return str(TEMP_AUSWEICH)
    return None


def _laufen(art, befehl, baum, platz, zeitlimit, lesbar=()):
    """Ein Befehl in der Sandbox. (Ergebnis, Grund, Ausgabe). STOP beendet ihn und verweigert den ganzen Prüflauf. Ein abgelöster Messlauf (`ABBRUCH`)
    endet beim nächsten Abfragetakt als fehler `abgeloest`, mit seiner Prozessgruppe.
    U6a (Umzug WSL): Unter bwrap läuft der Befehl im Trampolin (`_trampolin`), und der Wächter (`_nachlauf`) entscheidet außerhalb des Namensraums mit
    `_nachlauf_bwrap`, sobald der Befehl geendet hat: Befund (`prozess_ueberlebt`, `sandbox_fehlt`) beendet die Gruppe, der Lauf ist `fehler`; ohne
    Freigabe ist Exit 0 `prozess_ueberlebt`. Seatbelt unverändert (`_kehren`).
    U6h: Vor dem Start legt der Wächter die FIFO der Freigabe an (`_Nachlauf.anlegen`), am Ende schließt er ihren Deskriptor (`_Nachlauf.schliessen`)."""
    heim, temp = platz / "home", platz / "tmp"
    heim.mkdir()
    temp.mkdir()
    _DIAGNOSE.nachlauf = ""  # U6g: das Detail dieses Laufs, '' bis der Nachlauf eines nennt
    # Ungepuffert: Sonst stünde die Ausgabe von print hinter der Summe, und das gekürzte Ende zeigte nicht, was rot ist.
    umgebung = {"PATH": PFAD, "HOME": str(heim), "TMPDIR": str(temp), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"}
    marke = _marke(platz)
    waechter = _nachlauf(art, platz, marke)
    with contextlib.ExitStack() as stapel:
        if waechter is not None:  # U6h: die FIFO vor dem Start; der Deskriptor einer Freigabe bleibt offen, bis der Lauf hier endet
            waechter.anlegen()
            stapel.callback(waechter.schliessen)
        # U5a: Unter bwrap je Start ein eigener seccomp-fd, an das Kind durchgereicht und nach seinem Ende geschlossen, auch bei STOP, Zeitlimit und Ausnahme.
        fd = stapel.enter_context(_seccomp_fd()) if art == "bwrap" else None
        filter_ = {"seccomp_fd": fd} if fd is not None else {}
        start = {"pass_fds": (fd,)} if fd is not None else {}
        lauf = _trampolin(befehl, platz, marke) if waechter is not None else befehl
        # In der Hülle eines Prüflaufs (Marke) läuft der Befehl in ihr, ohne zweite Hülle: Sie erbt Profil, Netzsperre, Signalsperre und Lesesperren.
        argv = list(befehl) if art == "seatbelt" and huelle_marke() is not None else in_sandbox(art, lauf, baum, [platz], _gesperrt_lesen(), marke, lesbar, **filter_)
        datei = platz.parent / f"{platz.name}.ausgabe"
        beginn = time.monotonic()
        grund = ""
        with open(datei, "wb") as ausgabe:
            kind = subprocess.Popen(argv, cwd=baum, env=umgebung, stdin=subprocess.DEVNULL, stdout=ausgabe, stderr=subprocess.STDOUT, start_new_session=True, **start)
            try:
                while True:
                    try:
                        code = kind.wait(timeout=0.2)
                        break
                    except subprocess.TimeoutExpired:
                        pass
                    if kern.stop_aktiv():
                        _beenden(kind)
                        raise kern.Verweigert("stop")
                    if time.monotonic() - beginn > zeitlimit:
                        grund = "zeitlimit"
                    elif datei.stat().st_size > AUSGABE_DATEI_MAX:
                        grund = "ausgabe_zu_gross"
                    elif _abgeloest():
                        grund = "abgeloest"
                    if not grund and waechter is not None:  # U6a: die Entscheidung außerhalb des Namensraums, sobald das Trampolin wartet
                        grund = waechter.takt(kind) or ""
                    if grund:
                        _beenden(kind)
                        code = None
                        break
                if code is not None and waechter is not None:  # U6a: Ohne Freigabe ist kein Lauf grün.
                    grund = waechter.ende(code)
            finally:
                # Was der Test im Hintergrund gestartet hat, läuft nicht weiter. Erst still die Prozessgruppe, dann jeder Prozess der Sandbox, der ihr
                # mit eigener Session entkommen ist. Den gibt es nur, wenn der Test es darauf anlegt: Dann zählt der Lauf nicht (`prozess_ueberlebt`).
                try:
                    os.killpg(kind.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
                nachlauf = _kehren(art, marke)
    grund = grund or nachlauf
    if grund == "prozess_ueberlebt" and waechter is not None and waechter.ueberlebende is not None:
        # U6e (Festlegung 2): Zahl und Kommandozeilen der Überlebenden ans Ende der Ausgabedatei, so sehen sie der serielle Lauf (`_ausgabe`) und jeder
        # Prozess der parallelen Suite (`parallel_suite._anhaengen` liest die Datei). Das Ergebnis bleibt `fehler`.
        with open(datei, "ab") as ausgabe:
            ausgabe.write(ueberlebende_text(*waechter.ueberlebende).encode("utf-8", errors="replace"))
    if waechter is not None and waechter.detail and grund in ("prozess_ueberlebt", "sandbox_fehlt"):
        # U6g (Festlegung 2): Grund und Detailcode des Nachlaufs als eine Zeile ans Ende der Ausgabedatei, bereinigt; Ergebnis und Grund bleiben.
        _DIAGNOSE.nachlauf = waechter.detail
        with open(datei, "ab") as ausgabe:
            ausgabe.write(nachlauf_text(grund, waechter.detail).encode("utf-8", errors="replace"))
    text = _ausgabe(datei, platz)
    if grund:
        return "fehler", grund, text
    return ("gruen", "", text) if code == 0 else ("rot", f"exit {code}", text)


def _argumente(pruefung, programm):
    """Die Argumentliste eines Laufs. Bei linter und schema startet python3 isoliert (ISOLIERT): Mit -m stünde sonst der Export vorn in sys.path,
    und eine committete ruff.py, flake8.py oder jsonschema.py liefe statt des Werkzeugs und endete mit 0. -I gibt es ab Python 3.4 und wirkt dort auch mit -m;
    -P kennt Python erst ab 3.11, und PYTHONSAFEPATH überginge ein älteres Python still. Ein Python ohne -I bricht mit Exit 2 ab, also rot, nie grün.
    Bei test nicht: unittest discover braucht das Projekt im Pfad, und die Tests schreibt der T-UT ohnehin."""
    befehl = list(pruefung["befehl"])
    if pruefung["art"] in ("linter", "schema") and befehl[:2] == ["python3", "-m"]:
        return [programm, *ISOLIERT, *befehl[1:]]
    return [programm, *befehl[1:]]


def _programm(pruefung):
    """(Programm, lesbare Ordner) einer Prüfung: Werkzeuge aus einer gepinnten Prüfumgebung, nur lesend (Nachtrag 2026-11-04, Eintrag 042), sonst aus PFAD.
    Für `_einzeln` und das Sammeln neuer Testfälle (Patch 0.16.5), damit beide dasselbe Python nutzen."""
    lesbar = ()
    if pruefung.get("umgebung"):
        stand = pruefumgebung.zustand(pruefung["umgebung"])
        if not stand["ok"]:
            raise _Fehler(stand["grund"])
        programm, lesbar = stand["python"], (pruefumgebung.ordner(pruefung["umgebung"]).resolve(),)
    else:
        programm = shutil.which(pruefung["befehl"][0], path=PFAD)
    if programm is None:
        raise _Fehler("befehl_fehlt")
    return programm, lesbar


def _seriell_vorbereiten(pruefung, programm, baum, temp, auswahl, junit, umfang=None):
    """Export und Argumente eines seriellen Laufs in einem eigenen Platz unter `temp`: (Argumente, Platz). U14c: für den Lauf ohne Verteilung und für den
    Rückfall nach der Liste eines Sammlers (`_einzeln`), damit beide denselben Befehl starten. U17n: `umfang` ist der Umfang, mit dem die Verteilung
    begonnen hat; der Rückfall nimmt genau ihn, sonst wird er hier gerechnet."""
    platz = Path(tempfile.mkdtemp(prefix="lauf-", dir=temp)).resolve()
    _export(baum["ordner"], baum["commit"], platz / "baum")
    argumente = _auswahl_argumente(pruefung, programm, auswahl) if auswahl else _argumente(pruefung, programm)
    if pruefung.get(EINSTUFUNG_FELD):  # U13bb (F1): nach der Linux-Einstufung; U13bd: Umfang aus dem Firmenstand, neben dem Baum
        umfang = umfang if umfang is not None else einstufung_umfang(pruefung)
        if umfang is None or umfang["kennung"] != pruefung[EINSTUFUNG_FELD]:
            raise _Fehler(EINSTUFUNG_UNGUELTIG)
        (platz / EINSTUFUNG_DATEI).write_text(json.dumps(umfang, ensure_ascii=False), encoding="utf-8")
        if not auswahl:  # S-1347: die Auswahl behält UNITTEST_AUSWAHL, das die Datei selbst liest
            argumente = [programm, "-c", EINSTUFUNG_LAEUFER, pruefung[EINSTUFUNG_FELD]]
    if junit:  # S-535: ein Messlauf zu einem Kriterium, S-721: ein voller der Plattform; die Datei liegt außerhalb des exportierten Baums im beschreibbaren Platz
        argumente = [*argumente, "--junitxml", str(platz / JUNIT_DATEI)]
    if pruefung.get("konfiguration_hauptzweig"):
        argumente += ["--config", str(_konfiguration(baum["produkt"], pruefung["konfiguration_hauptzweig"], platz))]
    return argumente, platz


def _platzbedarf(pruefung, baum, temp, zahl, umfang, auch_eine):
    """S-1716: die Plätze, die ein verteilter Lauf im Kern-Budget belegt, aus einem eigenen Export des Commits (`parallel_suite.bedarf`, führt nichts aus).
    Im Zweifel `zahl`: lieber zu viele Plätze als zu wenige; denselben Fehler meldet danach der Lauf."""
    if zahl <= 1:
        return zahl
    platz = None
    try:
        platz = Path(tempfile.mkdtemp(prefix="bedarf-", dir=temp)).resolve()
        _export(baum["ordner"], baum["commit"], platz / "baum")
        return parallel_suite.bedarf(platz / "baum", pruefung, zahl, umfang, auch_eine)
    except (OSError, _Fehler):
        return zahl
    finally:
        if platz is not None:
            shutil.rmtree(platz, ignore_errors=True)


def _einzeln(kriterium, m, baum, sandbox, temp, schon, auswahl=(), junit=False, ut_junit=False):
    """Ein Kriterium auf einem Arbeitsbaum. Die Reihenfolge der Gründe: erst was der T-UT ändern kann, dann Modell und Sandbox. `auswahl` (Patch 0.16.3,
    Teil 2, nur über `commit_pruefen`, schon geprüft): statt der Argumente der Suite `python3 -m pytest <auswahl> -q -rA`, gleiche Sandbox, Umgebung und
    Zeitlimit. Bei unittest (S-431) startet stattdessen der Läufer UNITTEST_AUSWAHL (`_auswahl_argumente`)."""
    zeile = {"kriterium": kriterium["schluessel"], "version": kriterium["version"], "pruefung": kriterium["pruefung"] or "",
             "produkt": baum["produkt"] if baum else "", "commit_hash": baum["commit"] if baum else "", "ergebnis": "fehler", "grund": "", "ausgabe": "", "dauer_ms": 0}
    beginn, gewartet = time.monotonic(), 0.0
    try:
        if baum is None:
            raise _Fehler("kein_arbeitsbaum")
        if baum["grund"]:
            raise _Fehler(baum["grund"])
        name, aus_kriterium = pruefung_aufteilen(zeile["pruefung"])
        pruefung = pruefungen(m).get(name)
        if aus_kriterium and pruefung is not None and name in {i for l in messlauf_nur_mit_auswahl(m).values() for i in l}:
            try:
                auswahl = tuple(auswahl or auswahl_pruefen(aus_kriterium, pruefung))  # S-826: die Auswahl des Kriteriums, sonst die des Aufrufs
                auswahl_dateien_pruefen(baum["produkt"], baum["commit"], auswahl)  # FR-324 B1: Datei im Commit, kein Symlink
            except kern.Verweigert:
                raise _Fehler("auswahl_ungueltig")
        if pruefung is None:
            raise _Fehler("pruefung_unbekannt")
        if pruefung["art"] != kriterium["pruefart"]:
            raise _Fehler("pruefung_falsche_art")
        if not sandbox():
            schritt = getattr(sandbox, "schritt", "")
            if schritt and isinstance(schritt, str):  # U6g (Festlegung 3): der Schritt der roten Probe in die Ausgabe; der Grund bleibt
                zeile["ausgabe"] = probe_text(schritt)
            raise _Fehler("sandbox_fehlt")
        programm, lesbar = _programm(pruefung)
        schluessel = (pruefung["id"], baum["produkt"], baum["commit"], tuple(auswahl))
        # S-425 (A-k25): Testdateien auf parallele Prozesse verteilt. U14c: die Zahl aus `parallel_suite.prozesse` (Festwert, sonst unter linux und wsl die
        # Kerne bis `prozesse_max`); positional weitergegeben, damit ein Ersatz mit `(eintrag, *rest)` sie annimmt.
        # U17n: auch eine Suite mit Linux-Einstufung (U13bb) verteilt, mit derselben Zahl; die Verteilung bekommt den Umfang des Firmenstands (`einstufung`),
        # geprüft wie im seriellen Läufer (`einstufung_ungueltig`, ohne Lauf).
        zahl = parallel_suite.prozesse(pruefung, m) if schluessel not in schon and not auswahl else 1
        # S-849 (BF-444): Ein voller unittest-Lauf mit JUnit-Wunsch läuft immer über den Läufer der Verteilung, auch mit einem Prozess und mit nur einer
        # Testdatei; nur er schreibt die echte JUnit (je Test ein testcase). Der serielle Weg von unittest schreibt keine XML.
        ut_voll = bool(ut_junit and schluessel not in schon and not auswahl and tuple(pruefung.get("befehl", ())[:3]) == UNITTEST
                      and parallel_suite.discover_teile(list(pruefung["befehl"])) is not None)
        if ut_voll:
            zahl = max(zahl, 1)
        if zahl > 1 or ut_voll:
            umfang = None
            if pruefung.get(EINSTUFUNG_FELD):
                umfang = einstufung_umfang(pruefung)
                if umfang is None or umfang["kennung"] != pruefung[EINSTUFUNG_FELD]:
                    raise _Fehler(EINSTUFUNG_UNGUELTIG)
            bedarf = _platzbedarf(pruefung, baum, temp, zahl, umfang, ut_voll)  # S-1716: nur so viele Plätze wie echte Prozesse
            with kernbudget.einzeln(), kernbudget.belegen(bedarf) as wartezeit:  # S-642, S-1718: Start mit dem ersten Platz, dann je Prozess einer
                gewartet += wartezeit
                beginnt(wartezeit)
                uhr, exporte = time.monotonic(), [0.0]

                def exportieren(ziel, b=baum):  # U14c (Runde 1, low): die Zeit der Exporte zählt wie beim seriellen Lauf nicht zum Zeitlimit
                    anfang = time.monotonic()
                    try:
                        _export(b["ordner"], b["commit"], ziel)
                    finally:
                        exporte[0] += time.monotonic() - anfang

                gemessen = parallel_suite.laufen(pruefung, sandbox.art, programm, temp, lesbar, exportieren, _laufen, _ausgabe, AUSGABE_DATEI_MAX, zahl,
                                                 **({"einstufung": umfang} if umfang is not None else {}), **({"auch_eine": True} if ut_voll else {}))
                if gemessen is None:  # nur seriell findet sicher alle Dateien. U14c (k7): eine Uhr, ein Beginn, im selben Budget; der Rückfall hat nur den Rest
                    belegung = kernbudget.aktuell()
                    if belegung is not None:  # S-1716: seriell ist ein Prozess
                        belegung.verringern(1)
                    rest = pruefung["zeitlimit_s"] - max(0.0, time.monotonic() - uhr - exporte[0])  # ohne die Exporte, auch nicht den eigenen
                    argumente, platz = _seriell_vorbereiten(pruefung, programm, baum, temp, auswahl, junit,
                                                            **({"umfang": umfang} if umfang is not None else {}))
                    gemessen = _laufen(sandbox.art, argumente, platz / "baum", platz, rest, lesbar) if rest > 0 else ("fehler", "zeitlimit", "")
                belegung = kernbudget.aktuell()
                if belegung is not None and belegung.gewartet:  # S-1718: Warten mitten im Lauf zählt nicht zur Messzeit
                    gewartet += belegung.gewartet
                    nachgewartet(belegung.gewartet)
            schon[schluessel] = gemessen
        if schluessel not in schon:  # Zwei Kriterien mit derselben Prüfung auf demselben Commit: ein Lauf.
            argumente, platz = _seriell_vorbereiten(pruefung, programm, baum, temp, auswahl, junit)
            with kernbudget.belegen(1) as wartezeit:
                gewartet += wartezeit
                beginnt(wartezeit)
                schon[schluessel] = _laufen(sandbox.art, argumente, platz / "baum", platz, pruefung["zeitlimit_s"], lesbar)
        zeile["ergebnis"], zeile["grund"], zeile["ausgabe"] = schon[schluessel]
    except _Fehler as fehler:
        zeile["grund"] = fehler.grund
    except OSError:
        zeile["grund"] = "start_fehlgeschlagen"
    zeile["dauer_ms"] = int((time.monotonic() - beginn - gewartet) * 1000)  # ohne Warten auf das Kern-Budget
    return zeile


def _konfiguration(produkt, datei, platz):
    """Eintrag 042: die Datei aus dem Hauptzweig des Produkts, nicht aus dem Story-Commit. So schaltet eine Konfiguration im Story-Zweig keine Regel ab,
    auch nicht in einem Unterordner (Ruff liest mit `--config` nur diese Datei). Ohne Hauptzweig oder ohne Datei gibt es keinen Lauf."""
    repo = kern.home() / "produkte" / produkt
    zweig = _git(repo, "symbolic-ref", "-q", "--short", "HEAD")
    name = zweig.stdout.strip() if zweig.returncode == 0 else ""
    if not name:
        raise _Fehler("kein_hauptzweig")
    # Ohne post-index-change (Härtung zu 054); ohne Untermodule und ohne fsmonitor, auch nicht in einem Untermodul (Prüfung zu 054, Befund 3)
    sauber = _git(repo, "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "status", "--porcelain", "--untracked-files=no", "--ignore-submodules=all")
    if sauber.returncode != 0 or sauber.stdout.strip():  # Prüfung zu 042, Befund 1: Wer den Ref am Checkout vorbei verschiebt, hinterlässt einen unsauberen Baum.
        raise _Fehler("produkt_nicht_sauber")
    git_konfiguration_pruefen(repo)  # wie in `_git`: auch dieser Aufruf läuft im Produkt
    umgebung = sicherung.git_umgebung()
    try:
        inhalt = subprocess.run(["git", "-C", str(repo), "show", f"refs/heads/{name}:{datei}"], capture_output=True, stdin=subprocess.DEVNULL, env=umgebung, timeout=120)
    except (OSError, subprocess.SubprocessError):
        raise _Fehler("konfiguration_fehlt") from None
    if inhalt.returncode != 0:
        raise _Fehler("konfiguration_fehlt")
    ziel = platz / "hauptzweig" / Path(datei).name  # Der Dateiname bleibt: Ruff liest `pyproject.toml` anders als `ruff.toml`.
    ziel.parent.mkdir()
    ziel.write_bytes(inhalt.stdout)
    return ziel


def unittest_summe(ausgabe):
    """Eintrag 052, Teil D (Prüfung zu D, Befunde 3 und 4): „alle Tests grün“ heißt bei unittest mehr als Exit 0. Grün ist nur eine Summe `Ran N tests` mit
    N ≥ 1 und danach ein `OK` ohne Klammer. `OK (skipped=…)` oder `OK (expected failures=…)` ergibt `tests_uebersprungen`: Ein übersprungener Test ist nicht
    gelaufen. `Ran 0 tests` (vor Python 3.12 mit Exit 0) ergibt `keine_tests`, eine fehlende Summe (etwa `os._exit(0)` beim Import) `tests_ohne_summe`.
    Liefert den Grund oder ''. Grenze: Wer die Ausgabe nach der Summe absichtlich fälscht, fälscht auch den Test (OFFEN.md, e052-20)."""
    zeilen = [z.rstrip() for z in ausgabe.splitlines()]
    ran = [i for i, z in enumerate(zeilen) if _RAN.match(z)]
    if not ran:
        return "tests_ohne_summe"
    if int(_RAN.match(zeilen[ran[-1]]).group(1)) < 1:
        return "keine_tests"
    ende = next((z for z in zeilen[ran[-1] + 1:] if z.startswith(("OK", "FAILED", "NO TESTS RAN"))), "")
    if ende == "OK":
        return ""
    return "tests_uebersprungen" if ende.startswith("OK (") else "tests_ohne_summe"


MODUL_FEHLT = re.compile(r"No module named ['\"]?([A-Za-z0-9_.]+)|Cannot find (?:module|package) ['\"]([^'\"\n]+)")


def fehlende_module(dateien):
    """S-577: die Namen der Module, die in der vollen Ausgabe eines Laufs als fehlend stehen, in der Reihenfolge des Auftretens. None, wenn sie sich nicht lesen lässt."""
    namen = {}
    try:
        for datei in dateien:
            with open(datei, "rb") as roh:
                while stueck := roh.readline(1 << 20):
                    namen.update(dict.fromkeys(module_im_text(stueck.decode("utf-8", errors="replace"))))
    except OSError:
        return None
    return list(namen) if dateien else None


def module_im_text(text):
    return [(t[1] or t[2]).rstrip(".") for t in MODUL_FEHLT.finditer(text)]


def unittest_befund(datei, temp=None):
    """Eintrag 054: Zahlen und Namen der roten Tests aus der vollen Ausgabe von `python3 -m unittest`, für den Messlauf. Liest die Datei zeilenweise, höchstens
    AUSGABE_DATEI_MAX Bytes. Zahlen aus der letzten Summe (`Ran N tests`, danach `OK`, `OK (skipped=n)` oder `FAILED (failures=a, errors=b, skipped=c)`),
    Namen aus den Kopfzeilen `FAIL: …` und `ERROR: …`, je durch `sicherung.bereinigen`, höchstens BEFUND_NAMEN_MAX, je höchstens BEFUND_NAME_LAENGE Zeichen.
    Übersprungene Tests nennt unittest ohne `-v` nicht beim Namen, sie haben nur eine Zahl. Ohne Summe {}. `temp`: das Temp des Laufs, in Namen durch `<temp>`
    ersetzt wie in `_ausgabe` (ein Temp unter /tmp träfe der Scan der Sicherung sonst nicht)."""
    namen, ran, ende, gelesen, anfang = [], None, None, 0, True
    try:
        with open(datei, "rb") as roh:
            while gelesen <= AUSGABE_DATEI_MAX:
                stueck = roh.readline(BEFUND_ZEILE_MAX)
                if not stueck:
                    break
                gelesen += len(stueck)
                zeile = stueck.decode("utf-8", errors="replace").rstrip("\r\n") if anfang else None
                anfang = stueck.endswith(b"\n")
                if zeile is None:
                    continue
                kopf = _KOPF.fullmatch(zeile.rstrip())
                if kopf and len(namen) < BEFUND_NAMEN_MAX:
                    name = kopf.group(2).strip()
                    name = sicherung.bereinigen(name.replace(str(temp), "<temp>") if temp else name)[:BEFUND_NAME_LAENGE]
                    if name and name not in namen:
                        namen.append(name)
                treffer = _RAN.match(zeile)
                if treffer:
                    ran, ende = int(treffer.group(1)), None
                elif ran is not None and ende is None and zeile.startswith(("OK", "FAILED", "NO TESTS RAN")):
                    ende = zeile.strip()
    except OSError:
        return {}
    if ran is None or ende is None:
        return {}
    zahlen = {k: int(v) for k, v in _ZAHL.findall(ende)}
    return {"tests": ran, "fehlschlaege": zahlen.get("failures", 0), "fehler": zahlen.get("errors", 0), "uebersprungen": zahlen.get("skipped", 0), "namen": namen}


def _knoten_name(text, temp):
    return sicherung.bereinigen(text.replace(str(temp), "<temp>") if temp else text)[:BEFUND_NAME_LAENGE]


def _ohne_meldung(rest):
    """Der Knoten vor ` - <meldung>` (Prüfung zu Teil 2, Befund 5). Eine Kennung mit ` - ` in Klammern (`test_p[x - y]`) bleibt ganz: geschnitten wird erst,
    wenn die eckigen Klammern aufgehen. Grenze: Steht ` - ` in der Kennung ohne Klammer, endet der Knoten davor (OFFEN.md m0163-13)."""
    teile = rest.split(" - ")
    knoten = teile.pop(0)
    while teile and knoten.count("[") > knoten.count("]"):
        knoten += " - " + teile.pop(0)
    return knoten


def pytest_summenzeile(zeile):
    """Die Summenzeile von pytest als {art: anzahl} (art: passed, failed, error, skipped, xfailed, xpassed, deselected, subtests passed), sonst None.
    `no tests ran` ergibt {}. Unbekannte Arten (etwa `warnings`) zählen nicht. Für `pytest_befund` und `zaehlung.summe` (Prüfung zu Teil 2, Befund 11)."""
    treffer = _PYTEST_SUMME.fullmatch(zeile.strip().strip("= "))
    if not treffer:
        return None
    teile = {}
    for zahl, art in _PYTEST_TEIL.findall(treffer.group(1)):
        art = "error" if art.startswith("error") else art
        teile[art] = teile.get(art, 0) + int(zahl)
    return teile


def pytest_zahlen(teile):
    """Die vier Zahlen wie bei unittest aus `pytest_summenzeile`: tests (Ergebnis-Meldungen: passed, failed, error, skipped, xfailed, xpassed; ein Fehler im
    Abbau eines bestandenen Tests ist eine zweite Meldung, ein roter Unter-Test zählt bei failed), fehlschlaege, fehler, uebersprungen."""
    return {"tests": sum(teile.get(a, 0) for a in _PYTEST_ARTEN), "fehlschlaege": teile.get("failed", 0), "fehler": teile.get("error", 0),
            "uebersprungen": teile.get("skipped", 0)}


def _pytest_knoten(zeile, temp):
    """Ein Eintrag der Kurzübersicht als {knoten, ergebnis[, anzahl][, teiltest]} oder None."""
    treffer = _PYTEST_SKIP.fullmatch(zeile)
    if treffer:
        return {"knoten": _knoten_name(treffer.group(2), temp), "ergebnis": "skipped", "anzahl": int(treffer.group(1))}
    treffer = _PYTEST_UNTER.fullmatch(zeile)
    if treffer:
        return {"knoten": _knoten_name(_ohne_meldung(treffer.group(3)), temp), "ergebnis": _PYTEST_ERGEBNIS[treffer.group(1)],
                "teiltest": _knoten_name(treffer.group(2).strip(), temp) or "(<subtest>)"}
    treffer = _PYTEST_KNOTEN.fullmatch(zeile)
    if treffer:
        rest = treffer.group(2) if treffer.group(1) == "PASSED" else _ohne_meldung(treffer.group(2))  # PASSED trägt keine Meldung
        return {"knoten": _knoten_name(rest, temp), "ergebnis": _PYTEST_ERGEBNIS[treffer.group(1)]}
    return None


def pytest_befund(datei, temp=None):
    """Patch 0.16.3, Teil 2 (OPL-53): Zahlen und Testknoten aus der vollen Ausgabe von `python3 -m pytest`, für den Messlauf; wie `unittest_befund` zeilenweise,
    höchstens AUSGABE_DATEI_MAX Bytes. Zahlen aus der letzten Summenzeile (`pytest_summenzeile`, auch zwischen `=`): tests, fehlschlaege, fehler,
    uebersprungen wie `pytest_zahlen`, dazu bestanden (passed), xfail, xpass, abgewaehlt (deselected) und teiltests_bestanden (`subtests passed`, pytest 9;
    Prüfung zu Teil 2, Befunde 1 und 2). Testknoten nur aus der letzten Kurzübersicht (`short test summary info`, mit `-rA` jeder Test): `knoten`
    [{knoten, ergebnis}] mit ergebnis passed, failed, error, skipped, xfail oder xpass, höchstens BEFUND_KNOTEN_MAX (mehr: `knoten_gesamt` nennt alle);
    pytest faltet übersprungene Tests zu `SKIPPED [n] <datei>:<zeile>: <grund>`, dann steht der Ort statt des Knotens und `anzahl`. Ein Unter-Test
    (`SUBFAILED(i=2) <knoten> - …`) trägt `teiltest` mit seiner Beschreibung; bei `subTest` von unittest steht derselbe Knoten davor oft als passed.
    `namen`: die Knoten mit failed oder error (auch rote Unter-Tests), höchstens BEFUND_NAMEN_MAX. Jeder Name und jede Beschreibung durch
    `sicherung.bereinigen`, höchstens BEFUND_NAME_LAENGE Zeichen, `temp` durch `<temp>` ersetzt. Ohne Summe {}."""
    summe, knoten, gesamt, gelesen, anfang, uebersicht = None, [], 0, 0, True, False
    try:
        with open(datei, "rb") as roh:
            while gelesen <= AUSGABE_DATEI_MAX:
                stueck = roh.readline(BEFUND_ZEILE_MAX)
                if not stueck:
                    break
                gelesen += len(stueck)
                zeile = stueck.decode("utf-8", errors="replace").rstrip("\r\n") if anfang else None
                anfang = stueck.endswith(b"\n")
                if zeile is None:
                    continue
                zeile = zeile.rstrip()
                if _PYTEST_UEBERSICHT.fullmatch(zeile):
                    uebersicht, knoten, gesamt = True, [], 0  # nur die letzte Übersicht zählt
                    continue
                teile = pytest_summenzeile(zeile)
                if teile is not None:
                    summe, uebersicht = teile, False
                    continue
                if not uebersicht:
                    continue
                eintrag = _pytest_knoten(zeile, temp)
                if eintrag is not None:
                    gesamt += 1
                    if len(knoten) < BEFUND_KNOTEN_MAX:
                        knoten.append(eintrag)
    except OSError:
        return {}
    if summe is None:
        return {}
    namen = []
    for k in knoten:
        if k["ergebnis"] in ("failed", "error") and k["knoten"] not in namen and len(namen) < BEFUND_NAMEN_MAX:
            namen.append(k["knoten"])
    return {**pytest_zahlen(summe), "bestanden": summe.get("passed", 0), "xfail": summe.get("xfailed", 0), "xpass": summe.get("xpassed", 0),
            "abgewaehlt": summe.get("deselected", 0), "teiltests_bestanden": summe.get("subtests passed", 0), "namen": namen, "knoten": knoten,
            **({"knoten_gesamt": gesamt} if gesamt > len(knoten) else {})}


def sammel_befund(datei):
    """Patch 0.16.5: die Testknoten aus der Ausgabe von `python3 -m pytest … --collect-only --verbosity=-1 --continue-on-collection-errors` als (Liste,
    abgewählt, nicht sammelbare Dateien). Gelesen wie `pytest_befund`: zeilenweise, höchstens AUSGABE_DATEI_MAX Bytes; Knoten sind die Zeilen
    `<pfad>::<name>` bis zur ersten Leerzeile oder Abschnittszeile (`=…`, etwa `ERRORS`), jeder wie in `pytest_befund` bereinigt und gekürzt (so vergleichen sie
    sich mit `knoten` des Laufs). Nachtrag (blinde Prüfung, M1): nicht sammelbare Dateien aus den Zeilen `ERROR <datei>[ - …]` der Kurzübersicht, bereinigt,
    ohne Meldung. Die Summe (`N tests collected`, `M/N tests collected (k deselected)`, `no tests collected`, je auch `, n errors`) muss da sein und genau so
    viele Knoten nennen, sonst `_Fehler` `sammeln_unlesbar` (etwa die Form `<datei>: <n>`); mehr als SAMMELN_KNOTEN_MAX: `sammeln_zu_viele`."""
    knoten, kaputt, summe, zu, uebersicht, gelesen, anfang = [], [], None, False, False, 0, True
    try:
        with open(datei, "rb") as roh:
            while gelesen <= AUSGABE_DATEI_MAX:
                stueck = roh.readline(BEFUND_ZEILE_MAX)
                if not stueck:
                    break
                gelesen += len(stueck)
                zeile = stueck.decode("utf-8", errors="replace").rstrip("\r\n") if anfang else None
                anfang = stueck.endswith(b"\n")
                if zeile is None:
                    continue
                zeile = zeile.rstrip()
                treffer = _GESAMMELT.fullmatch(zeile.strip().strip("= "))
                if treffer:
                    summe = treffer
                    continue
                if _PYTEST_UEBERSICHT.fullmatch(zeile):
                    zu, uebersicht = True, True
                    continue
                if uebersicht:
                    fehler = _SAMMEL_FEHLER.fullmatch(zeile)
                    if fehler and len(kaputt) < NEU_DATEIEN_MAX:
                        name = _knoten_name(fehler.group(1), None)
                        if name not in kaputt:
                            kaputt.append(name)
                    continue
                if zu:
                    continue
                if not zeile:
                    zu = bool(knoten)
                elif zeile.startswith("="):
                    zu = True  # ERRORS: Ohne Knoten davor steht dort nur eine Leerzeile; Zeilen eines Tracebacks sind keine Knoten
                elif _KNOTEN_ZEILE.fullmatch(zeile):
                    if len(knoten) >= SAMMELN_KNOTEN_MAX:
                        raise _Fehler("sammeln_zu_viele")
                    knoten.append(_knoten_name(zeile, None))
    except OSError:
        raise _Fehler("sammeln_fehler") from None
    if summe is None:
        raise _Fehler("sammeln_unlesbar")
    zahl = _GESAMMELT_ZAHL.match(summe.group(0))
    if (int(zahl.group(1)) if zahl else 0) != len(knoten):
        raise _Fehler("sammeln_unlesbar")
    return knoten, int(summe.group(1) or 0), kaputt


def _rest(ende):
    """Sekunden für ein Sammeln: höchstens SAMMELN_MAX_S und nie über `ende` (monoton) hinaus; weniger als SAMMELN_MIN_S: `sammeln_zeitlimit`."""
    zeit = min(SAMMELN_MAX_S, ende - time.monotonic())
    if zeit < SAMMELN_MIN_S:
        raise _Fehler("sammeln_zeitlimit")
    return zeit


def _im_platz(umfeld, commit, argumente):
    """Ein Befehl `python3 -m pytest <argumente>` auf `commit`, in derselben Sandbox, Prüfumgebung und Art wie der Lauf (`umfeld`), mit eigenem Platz
    `sammeln-*` im Temp (nie `lauf-*`: `commit_pruefen` liest den Befund nur aus genau einer Datei `lauf-*.ausgabe`), nur im Rest der Zeit (`_rest`).
    Liefert (Ergebnis, Grund, Ausgabedatei); ein Zeitlimit wird `_Fehler` `sammeln_zeitlimit`."""
    _rest(umfeld["ende"])
    platz = Path(tempfile.mkdtemp(prefix="sammeln-", dir=umfeld["temp"])).resolve()
    _export(umfeld["repo"], commit, platz / "baum")
    with kernbudget.belegen(1) as gewartet:  # S-642: das Warten kostet weder den Rest der Zeit noch die Messzeit
        umfeld["ende"] += gewartet
        umfeld["gewartet"] = umfeld.get("gewartet", 0.0) + gewartet
        zeit = _rest(umfeld["ende"])
        ergebnis, grund, _ = _laufen(umfeld["art"], [umfeld["programm"], *PYTEST[1:], *argumente], platz / "baum", platz, zeit, umfeld["lesbar"])
    if ergebnis == "fehler" and grund == "zeitlimit":
        raise _Fehler("sammeln_zeitlimit")
    return ergebnis, grund, platz.parent / f"{platz.name}.ausgabe"


def _sammeln(umfeld, commit, argumente):
    """Ein Sammeln auf `commit` (`_im_platz` mit SAMMELN_SCHALTER). Exit 0 oder 5 (nichts gesammelt) lesen; Exit 1 nur, wenn die Kurzübersicht nicht
    sammelbare Dateien nennt (Nachtrag, M1), sonst `sammeln_fehler`. Liefert `sammel_befund`."""
    ergebnis, grund, datei = _im_platz(umfeld, commit, [*argumente, *SAMMELN_SCHALTER])
    if ergebnis == "fehler" or (ergebnis == "rot" and grund not in ("exit 1", "exit 5")):
        raise _Fehler("sammeln_fehler")
    befund = sammel_befund(datei)
    if grund == "exit 1" and not befund[2]:
        raise _Fehler("sammeln_fehler")
    return befund


def _nachmessen(umfeld, commit, dateien):
    """Nachtrag (blinde Prüfung, M2): eine Teilmessung `python3 -m pytest <dateien> -q -rA` (wie `_einzeln` mit `auswahl`) im Rest der Zeit, für neue Fälle,
    die der Suitenlauf nicht einzeln nennt. Kein Kontingent, kein eigener Messlauf; Ergebnis und Zahlen des Laufs ändert sie nie. Liefert `pytest_befund`
    oder `_Fehler` (`sammeln_zeitlimit`, `nachmessung_fehler`, `nachmessung_ohne_summe`)."""
    ergebnis, _, datei = _im_platz(umfeld, commit, [*dateien, *AUSWAHL_SCHALTER])
    if ergebnis == "fehler":
        raise _Fehler("nachmessung_fehler")
    befund = pytest_befund(datei, umfeld["temp"])
    if "tests" not in befund:
        raise _Fehler("nachmessung_ohne_summe")
    return befund


def _basis(repo, commit):
    """Der Stand des Hauptzweigs, auf dem die Story aufsetzt: `git merge-base refs/heads/<Hauptzweig> <commit>` im Produkt (Hauptzweig wie bei
    `_konfiguration`: der Zweig von HEAD im Produkt). Sonst `_Fehler` `kein_merge_base`."""
    zweig = _git(repo, "symbolic-ref", "-q", "--short", "HEAD")
    name = zweig.stdout.strip() if zweig.returncode == 0 else ""
    if not name:
        raise _Fehler("kein_merge_base")
    basis = _git(repo, "merge-base", f"refs/heads/{name}", commit)
    if basis.returncode != 0 or not COMMIT.fullmatch(basis.stdout.strip()):
        raise _Fehler("kein_merge_base")
    return basis.stdout.strip()


def _neue_dateien(repo, basis, commit, ordner):
    """Die zwischen `basis` und `commit` neuen (A), geänderten (M) oder gelöschten (D, Nachtrag M3) Python-Dateien unter dem Testordner, ohne Umbenennung
    (eine umbenannte Datei ist D und A), nur gewöhnliche Dateien (AUSWAHL_MODI, bei D der alte Modus) in der Form von DATEI, ohne `conftest.py` und
    `__init__.py`. Liefert (neue und geänderte, nur geänderte, gelöschte); mehr als NEU_DATEIEN_MAX zusammen: `zu_viele_dateien`."""
    liste = _git(repo, "diff", "--raw", "-z", "--no-renames", "--no-ext-diff", "--no-textconv", "--diff-filter=AMD", basis, commit, "--", ordner + "/")
    if liste.returncode != 0:
        raise _Fehler("sammeln_fehler")
    teile = liste.stdout.split("\0")
    alle, geaendert, geloescht = [], [], []
    for kopf, pfad in zip(teile[0::2], teile[1::2]):
        felder = kopf.lstrip(":").split(" ")
        if len(felder) < 5 or not pfad.endswith(".py") or not DATEI.fullmatch(pfad):
            continue
        if felder[0 if felder[4] == "D" else 1] not in AUSWAHL_MODI or pfad.rsplit("/", 1)[-1] in NEU_KEINE_TESTDATEI:
            continue
        if felder[4] == "D":
            geloescht.append(pfad)
            continue
        alle.append(pfad)
        if felder[4] == "M":
            geaendert.append(pfad)
    if len(alle) + len(geloescht) > NEU_DATEIEN_MAX:
        raise _Fehler("zu_viele_dateien")
    return sorted(alle), sorted(geaendert), sorted(geloescht)


def neu_in_umsetzung(eintrag, repo, commit):
    """Z-38 A-k24 Teil 4 (T-98): die im Diff der Story (merge-base mit dem Hauptzweig gegen `commit`) neuen oder geänderten Testdateien unter dem Testordner
    der pytest-Suite, benannt wie pytest sie sammelt (`test_*.py` oder `*_test.py`). Eine geänderte Testmethode läuft mit ihrer Datei. Ohne Testordner leer.
    Ein Hindernis wird `_Fehler` (`kein_merge_base`, `zu_viele_dateien`, `sammeln_fehler`).
    S-431, unittest: die neuen oder geänderten Dateien im Startordner, die zum Muster der Suite passen. Passt eine in einem Unterordner, lässt sie sich
    nicht auswählen: `_Fehler` `testdatei_im_unterordner` (fail-closed)."""
    teile = None if ist_pytest(eintrag) else unittest_teile(eintrag)
    if teile:
        start, muster = teile
        passend = [d for d in _neue_dateien(repo, _basis(repo, commit), commit, start)[0]
                   if PurePosixPath(d).stem.isidentifier() and fnmatch.fnmatch(PurePosixPath(d).name, muster)]
        if not all(unittest_testdatei(d, start, muster) for d in passend):
            raise _Fehler("testdatei_im_unterordner")
        return passend
    ordner = testordner(eintrag)
    if not ordner:
        return []
    dateien = _neue_dateien(repo, _basis(repo, commit), commit, ordner)[0]
    return [d for d in dateien if d.rsplit("/", 1)[-1].startswith("test_") or d.endswith("_test.py")]


# S-429: Die Abdeckung je Suite vergleicht die Beobachtungen aller Testdateien ihrer Suite und ist in jeder Teilmessung rot (ML-619). Von diesen Dateien
# laufen in einer Teilmessung ohne ausdrückliche Wahl nur die genannten Knoten (Messplan und Ergänzung durch `mit_neuen`).
SUITENWEIT = {
    "plattformen/tests/test_jz_abdeckung.py": ["plattformen/tests/test_jz_abdeckung.py::Zuordnung"],
    "plattformen/tests/test_zz_abdeckung_suite.py": [],
}


def mit_neuen(auswahl, dateien):
    """Die Auswahl, die wirklich läuft: `auswahl` und jede Datei aus `dateien` ganz. Knoten einer ergänzten Datei fallen weg, die ganze Datei deckt sie.
    Eine Datei aus SUITENWEIT, die die Auswahl nicht selbst ganz nennt, kommt nur mit ihren Knoten dazu."""
    zusatz = set(dateien) - set(auswahl) - set(SUITENWEIT)
    knoten = {k for d in set(dateien) - set(auswahl) for k in SUITENWEIT.get(d, ())}
    return sorted({e for e in auswahl if e.split("::")[0] not in zusatz} | zusatz | knoten)


def in_auswahl(knoten, auswahl):
    """Liegt ein Testknoten in der Auswahl? Gleich einem Eintrag, oder darunter: `<eintrag>::…` (Datei oder Klasse) oder `<eintrag>[…]` (Parameter)."""
    return any(knoten == e or knoten.startswith(e + "::") or knoten.startswith(e + "[") for e in auswahl)


def _neue_gruende(neu, pflicht, pflicht_abgewaehlt, auswahl, befund, einzeln):
    """Der Grund je neuem Fall wie in `neue_einordnen` beschrieben ("" heißt aufgenommen), als {knoten: grund}."""
    ergebnisse, uebersprungen_in = {}, set()
    for eintrag in befund.get("knoten", []):
        if eintrag.get("ergebnis") == "skipped" and "anzahl" in eintrag:
            uebersprungen_in.add(eintrag["knoten"].rsplit(":", 1)[0])
        else:
            ergebnisse.setdefault(eintrag.get("knoten"), set()).add(eintrag.get("ergebnis"))
    pflicht_dateien = {k.split("::")[0] for k in pflicht}
    # Ohne Einzelergebnis liefen alle nur, wenn die Summe nichts übersprungen, xfail, xpass oder abgewählt nennt und mindestens so viele Ergebnisse wie
    # die Pflichtsuite Knoten hat; sonst kann der Lauf früh geendet haben (`-x`, `--maxfail`, `pytest.exit`).
    alle_liefen = (befund.get("tests", 0) >= max(len(pflicht), 1)
                   and not any(befund.get(k) for k in ("uebersprungen", "xfail", "xpass", "abgewaehlt")))
    gruende = {}
    for knoten in neu:
        datei = knoten.split("::")[0]
        ergebnis = ergebnisse.get(knoten, set())
        if knoten not in pflicht:
            grund = "abgewaehlt" if pflicht_abgewaehlt and datei in pflicht_dateien else "nicht_gesammelt"
        elif auswahl and not in_auswahl(knoten, auswahl):
            grund = "nicht_gemessen"
        elif "tests" not in befund:
            grund = "nicht_gelaufen"
        elif ergebnis & {"passed", "failed", "error", "xpass"}:
            grund = ""
        elif "xfail" in ergebnis:
            grund = "xfail"
        elif "skipped" in ergebnis or datei in uebersprungen_in:
            grund = "uebersprungen"
        elif not einzeln:
            grund = "" if alle_liefen else "nicht_gemessen"
        elif befund.get("knoten_gesamt"):
            grund = "nicht_gemessen"
        elif befund.get("abgewaehlt"):
            grund = "abgewaehlt"
        else:
            grund = "nicht_gelaufen"
        gruende[knoten] = grund
    return gruende


def _neu_felder(neu, gruende, nicht_sammelbar=()):
    """Die Felder `neu`, `neu_aufgenommen`, `neu_gruende`, `neu_befund`, `neu_nicht_gemessen`, `neu_auswahl` aus {knoten: grund}; nicht sammelbare Dateien
    (Nachtrag, M1) zählen je Datei unter `nicht_sammelbar` und stehen mit der Datei als `knoten` vorn in `neu_befund`."""
    befunde = [{"knoten": d, "grund": NICHT_SAMMELBAR} for d in nicht_sammelbar]
    befunde += [{"knoten": k, "grund": gruende[k]} for k in neu if gruende[k] and gruende[k] != "nicht_gemessen"]
    nicht_gemessen = [k for k in neu if gruende[k] == "nicht_gemessen"]
    zahlen = {g: sum(1 for b in befunde if b["grund"] == g) for g in (NICHT_SAMMELBAR, *NEU_GRUENDE)}
    zahlen["nicht_gemessen"] = len(nicht_gemessen)
    return {"neu": len(neu), "neu_aufgenommen": sum(1 for k in neu if not gruende[k]), "neu_gruende": {g: n for g, n in zahlen.items() if n},
            "neu_befund": befunde[:NEU_LISTE_MAX], "neu_nicht_gemessen": nicht_gemessen[:NEU_LISTE_MAX],
            "neu_auswahl": sorted({k.split("::")[0] for k in nicht_gemessen})[:AUSWAHL_MAX]}


def neue_einordnen(neu, pflicht, pflicht_abgewaehlt, auswahl, befund, einzeln, nicht_sammelbar=()):
    """Patch 0.16.5: ordnet die neuen Testfälle ein, ohne Lauf. `pflicht`: die Knoten der Pflichtsuite auf dem Story-Commit; `pflicht_abgewaehlt`: so viele
    wählte ihr Sammeln ab; `befund`: der des Laufs (`pytest_befund`); `einzeln`: nennt der Lauf jeden Test mit Ergebnis (Teilmessung oder `-rA` im Befehl).
    Je neuem Fall, in dieser Reihe:
    - nicht in der Pflichtsuite: `abgewaehlt`, wenn ihr Sammeln abwählte und die Datei sonst darin steht, sonst `nicht_gesammelt`;
    - Teilmessung und nicht in der Auswahl: `nicht_gemessen` (Hinweis);
    - der Lauf hat keine Summe: `nicht_gelaufen`;
    - im Lauf passed, failed, error oder xpass: aufgenommen (er läuft; rot zeigt der Lauf selbst); xfail: `xfail`; übersprungen, auch gefaltet als Ort in
      seiner Datei: `uebersprungen`;
    - ohne Einzelergebnis (Suitenlauf ohne `-rA`): aufgenommen, wenn die Summe nichts übersprungen, xfail, xpass oder abgewählt nennt und mindestens so
      viele Ergebnisse wie die Pflichtsuite Knoten hat (sonst endete der Lauf vielleicht früh), sonst `nicht_gemessen` (im Messlauf misst dann
      `_nachmessen` nach, Nachtrag M2);
    - Übersicht gekappt (`knoten_gesamt`): `nicht_gemessen`; die Summe nennt abgewählte: `abgewaehlt`; sonst `nicht_gelaufen`.
    `nicht_sammelbar` (Nachtrag, M1): Dateien, die pytest auf dem Story-Commit nicht sammeln konnte, je Datei als Grund `nicht_sammelbar`.
    Liefert {neu, neu_aufgenommen, neu_gruende, neu_befund, neu_nicht_gemessen, neu_auswahl}; `neu_auswahl` nennt die Dateien der nicht gemessenen Fälle
    (höchstens AUSWAHL_MAX) für eine Teilmessung."""
    return _neu_felder(neu, _neue_gruende(neu, pflicht, pflicht_abgewaehlt, auswahl, befund, einzeln), nicht_sammelbar)


def _neue_faelle(eintrag, commit, auswahl, befund, umfeld):
    """Patch 0.16.5 (OPL-53, Teil 3): neue Testfälle eines Messlaufs mit pytest. Ablauf: merge-base mit dem Hauptzweig (`_basis`), die geänderten
    Testdateien (`_neue_dateien`), Sammeln der neuen und geänderten Dateien ausdrücklich auf dem Story-Commit und der geänderten und gelöschten auf dem
    merge-base (ausdrücklich genannte Dateien sammelt pytest auch, wenn Name oder Konfiguration sie sonst ausschlössen); neu ist, was nur der Story-Commit
    hat, entfernt (Nachtrag M3), was nur der merge-base hat (ohne Dateien, die auf dem Story-Commit nicht sammelbar sind). Gibt es neue, sammelt es die
    Pflichtsuite selbst (Argumente des Befehls ohne Ausführlichkeit) auf dem Story-Commit und ordnet ein (`neue_einordnen`). Bleiben im Suitenlauf Fälle
    `nicht_gemessen`, misst es deren Dateien im Rest der Zeit nach (`_nachmessen`, Nachtrag M2, `neu_nachmessung`). Ohne geänderte Testdatei kein
    Sammeln. Liefert die Felder für `befund`; ein Hindernis wird `neu_hinweis` (nie ein Fehler des Laufs)."""
    ordner = testordner(eintrag)
    if not ordner:
        raise _Fehler("ohne_testordner")
    umfeld["programm"], umfeld["lesbar"] = _programm(eintrag)
    basis = _basis(umfeld["repo"], commit)
    umfeld["basis"] = basis
    dateien, geaendert, geloescht = _neue_dateien(umfeld["repo"], basis, commit, ordner)
    story, _, kaputt = _sammeln(umfeld, commit, [*dateien, *SAMMELN_OHNE_ABWAHL]) if dateien else ([], 0, [])
    vorher = _sammeln(umfeld, basis, [*sorted(geaendert + geloescht), *SAMMELN_OHNE_ABWAHL])[0] if geaendert or geloescht else []
    neu = sorted(set(story) - set(vorher))
    entfernt = sorted(k for k in set(vorher) - set(story) if k.split("::")[0] not in kaputt)
    felder = {"neu_basis": basis, "neu_entfernt": len(entfernt), "neu_entfernt_knoten": entfernt[:NEU_LISTE_MAX]}
    if not neu:
        return {**felder, **neue_einordnen([], set(), 0, auswahl, befund, True, kaputt)}
    suite = [a for a in eintrag.get("befehl", ())[len(PYTEST):] if not _VERBOSITAET.fullmatch(a)]
    pflicht, abgewaehlt, _ = _sammeln(umfeld, commit, suite)
    pflicht = set(pflicht)
    einzeln = bool(auswahl) or "-rA" in eintrag.get("befehl", ())
    gruende = _neue_gruende(neu, pflicht, abgewaehlt, auswahl, befund, einzeln)
    offen = [k for k in neu if gruende[k] == "nicht_gemessen"]
    if offen and not auswahl:  # Nachtrag M2: der Suitenlauf nennt nicht jeden Test; nur dort, eine Teilmessung hat ihre Auswahl
        nach = sorted({k.split("::")[0] for k in offen})[:AUSWAHL_MAX]
        try:
            nachbefund = _nachmessen(umfeld, commit, nach)
        except _Fehler as fehler:
            felder["neu_nachmessung"] = fehler.grund
        else:
            felder["neu_nachmessung"] = "gemessen"
            gruende.update(_neue_gruende([k for k in offen if k.split("::")[0] in nach], pflicht, abgewaehlt, nach, nachbefund, True))
    return {**felder, **_neu_felder(neu, gruende, kaputt)}


def _neue_faelle_sicher(eintrag, commit, auswahl, befund, umfeld):
    """Ein Hinweis, nie ein Tor und nie ein Fehler des Laufs: Jedes Hindernis wird `neu_hinweis` (mit `neu_basis`, wenn schon bekannt); nur STOP geht durch."""
    try:
        return _neue_faelle(eintrag, commit, auswahl, befund, umfeld)
    except kern.Verweigert as fehler:
        if fehler.grund == "stop":
            raise
        grund = "sammeln_fehler"
    except _Fehler as fehler:
        grund = fehler.grund
    except Exception:  # Werkzeug, Git oder Platte: nur ein Hinweis
        grund = "sammeln_fehler"
    return {"neu_hinweis": grund, **({"neu_basis": umfeld["basis"]} if umfeld.get("basis") else {})}


def _junit_bytes(temp):
    """Die JUnit-XML des einen Laufs unter `temp`, b'' ohne genau eine, bei einem Link oder über JUNIT_MAX."""
    dateien = list(temp.glob(f"lauf-*/{JUNIT_DATEI}"))
    try:
        if len(dateien) != 1 or dateien[0].is_symlink() or not dateien[0].is_file() or dateien[0].stat().st_size > JUNIT_MAX:
            return b""
        with open(dateien[0], "rb") as datei:
            return datei.read(JUNIT_MAX)
    except OSError:
        return b""


# --- S-1788: Messordner abgebrochener Läufe -------------------------------------------------------------------------------------------------------------
# Ein abgebrochener Prozess räumt sein Temp nicht weg. Gelöscht wird später nur, was nachweislich von dieser Firma stammt und nachweislich niemand nutzt; jeder
# Zweifel lässt den Ordner liegen. Die Herkunft steht in `laufzeit/messordner/`, außerhalb von /tmp: Dorthin schreibt kein geprüfter Code, ein Name oder eine
# Marke im Ordner selbst belegte nichts.
MESSORDNER_PRAEFIX = "coase-zustimmung-"
MESSORDNER_REGISTER = "messordner"
PROC = Path("/proc")


def _prozess_start(pid):
    """Startzeit in Ticks seit dem Systemstart (Feld 22 von /proc/<pid>/stat). FileNotFoundError: den Prozess gibt es nicht."""
    return int((PROC / str(pid) / "stat").read_bytes().rsplit(b")", 1)[1].split()[19])


def _systemstand():
    """(Kennung des Systemstarts, PID-Namensraum): Nur darin sagt eine PID etwas."""
    return (PROC / "sys" / "kernel" / "random" / "boot_id").read_text().strip(), os.readlink(PROC / "self" / "ns" / "pid")


def messordner_anmelden(temp):
    """Hält fest, dass `temp` diesem Prozess gehört. Liefert den Eintrag oder None (ohne /proc, nicht schreibbar): Dann bleibt der Ordner nach einem Abbruch liegen.
    Der Lauf hängt daran nie."""
    try:
        stand = os.lstat(temp)
        boot, raum = _systemstand()
        daten = {"pfad": str(temp), "dev": stand.st_dev, "ino": stand.st_ino, "pid": os.getpid(), "start": _prozess_start(os.getpid()), "boot": boot,
                 "pidns": raum, "angelegt": int(float((PROC / "uptime").read_text().split()[0]) * os.sysconf("SC_CLK_TCK"))}
        eintrag = kern.laufzeit() / MESSORDNER_REGISTER / f"{temp.name}.json"
        eintrag.parent.mkdir(parents=True, exist_ok=True)
        kern.json_schreiben(eintrag, daten)
        return eintrag
    except (OSError, ValueError, IndexError) as fehler:
        print(f"prueflauf messordner: nicht angemeldet ({type(fehler).__name__})", file=sys.stderr, flush=True)
        return None


def _in_benutzung(ordner, angelegt):
    """True: ein Prozess nutzt `ordner`. False: keiner. None: nicht sicher feststellbar. `angelegt` (Ticks): Ein Prozess desselben Nutzers, den der Kern nicht lesen
    lässt, zählt als unklar, wenn er nach dem Ordner begann; ein älterer (etwa `(sd-pam)`) stammt nicht aus dem Lauf."""
    ziel = os.path.realpath(ordner)

    def drin(pfad):
        return pfad == ziel or pfad.startswith(ziel + "/")

    unklar = False
    try:
        prozesse = [p for p in PROC.iterdir() if p.name.isdigit()]
    except OSError:
        return None
    for prozess in prozesse:
        try:
            if os.fsencode(ziel) in (prozess / "cmdline").read_bytes():
                return True
            if any(drin(os.readlink(prozess / name)) for name in ("cwd", "root", "exe") if os.path.lexists(prozess / name)):
                return True
            for fd in (prozess / "fd").iterdir():
                try:
                    if drin(os.readlink(fd)):
                        return True
                except FileNotFoundError:
                    continue
            if os.fsencode(ziel + "/") in (prozess / "maps").read_bytes() or os.fsencode(ziel) in (prozess / "environ").read_bytes():
                return True
        except (FileNotFoundError, ProcessLookupError):
            continue  # der Prozess ist weg oder hat keines davon (Zombie, Kernfaden)
        except OSError:
            try:
                if prozess.stat().st_uid == os.getuid() and _prozess_start(prozess.name) >= angelegt:
                    unklar = True  # ein anderer Nutzer kommt in den Ordner (0700) nicht hinein
            except (FileNotFoundError, ProcessLookupError):
                continue
            except (OSError, ValueError, IndexError):
                unklar = True
    return None if unklar else False


def _traegt_einhaengepunkt(ordner):
    """True, wenn unter `ordner` etwas eingehängt ist: `rmtree` stiege hinein und löschte außerhalb."""
    ziel = os.path.realpath(ordner)
    for zeile in (PROC / "self" / "mountinfo").read_text().splitlines():
        punkt = zeile.split()[4].encode().decode("unicode_escape")
        if punkt == ziel or punkt.startswith(ziel + "/"):
            return True
    return False


def _messordner_raeumbar(daten):
    """True nur, wenn Herkunft und Nichtnutzung sicher sind."""
    ordner = Path(daten["pfad"])
    if not ordner.is_absolute() or not ordner.name.startswith(MESSORDNER_PRAEFIX):
        return False
    stand = os.lstat(ordner)
    if not stat.S_ISDIR(stand.st_mode) or (stand.st_dev, stand.st_ino, stand.st_uid) != (daten["dev"], daten["ino"], os.getuid()):
        return False  # Symlink, Datei oder ein anderer Ordner unter demselben Namen
    boot, raum = _systemstand()
    if daten["boot"] == boot:
        if daten["pidns"] != raum:
            return False
        try:
            if _prozess_start(daten["pid"]) == daten["start"]:
                return False  # der Lauf lebt
        except FileNotFoundError:
            pass
    angelegt = daten["angelegt"] if daten["boot"] == boot else 0
    return _in_benutzung(ordner, angelegt) is False and not _traegt_einhaengepunkt(ordner)


def messordner_raeumen():
    """Für den Start des Dauerlaufs: entfernt die angemeldeten Ordner abgebrochener Läufe. Ein Fehler steht im Protokoll, der nächste Ordner kommt dran.
    Symlinks im Ordner entfernt `rmtree` selbst, nie ihr Ziel."""
    entfernt = 0
    for eintrag in sorted((kern.laufzeit() / MESSORDNER_REGISTER).glob("*.json")):
        try:
            daten = json.loads(eintrag.read_text(encoding="utf-8"))
            if not os.path.lexists(daten["pfad"]):
                eintrag.unlink()
            elif _messordner_raeumbar(daten):
                shutil.rmtree(daten["pfad"])
                eintrag.unlink()
                entfernt += 1
        except (OSError, ValueError, KeyError, TypeError, IndexError) as fehler:
            print(f"prueflauf messordner: {eintrag.stem} bleibt ({type(fehler).__name__})", file=sys.stderr, flush=True)
    return f"{entfernt} Ordner abgebrochener Messläufe entfernt" if entfernt else ""


def commit_pruefen(pruefung, produkt, commit, m, auswahl=None, neue_faelle=False, junit=False, module=False):
    """Eintrag 052, Teil D: eine benannte Prüfung auf genau einem Commit von `produkte/<produkt>`, ohne Story. Derselbe Weg wie ein Kriterium (`_einzeln`):
    Export des Commits, Sandbox ohne Netz mit Probe, Prüfumgebung nur lesend. Ohne Sandbox `fehler`/`sandbox_fehlt`, nie grün. STOP verweigert mit `stop`.
    Bei `python3 -m unittest` zählt Exit 0 nur mit einer Summe ohne Übersprung als grün (`unittest_summe`), sonst `rot`. Liefert {ergebnis, grund, ausgabe, dauer_ms,
    befund}. Eintrag 054: `befund` aus `unittest_befund` über die volle Ausgabe (`<temp>/lauf-*.ausgabe`, gelesen vor dem Aufräumen), nur bei unittest und nur,
    wenn genau eine solche Datei da ist, sonst {}. Der Zustimmungslauf ignoriert das Feld, der Messlauf legt es ab.
    Patch 0.16.3, Teil 2: bei `python3 -m pytest` `befund` aus `pytest_befund` (Zahlen, rote Testknoten, Testknoten mit Ergebnis), sonst wie oben. `auswahl`
    (nur der Messlauf, nie der Zustimmungslauf): Testdateien oder Testknoten; sie wird hier noch einmal geprüft (`auswahl_pruefen`, fail-closed: ein Verstoß
    endet als `fehler` mit dem Code der Weigerung, ohne Lauf), dann läuft `python3 -m pytest <auswahl> -q -rA` statt der Argumente der Suite.
    Patch 0.16.5: `neue_faelle` (nur der Messlauf, nur bei pytest): nach einem Lauf mit Ausgabe sammelt es im selben Temp, in derselben Sandbox und
    Prüfumgebung die neuen Testfälle (`_neue_faelle`) und legt sie in `befund` ab (`neu`, `neu_aufgenommen`, `neu_gruende`, `neu_befund`,
    `neu_nicht_gemessen`, `neu_auswahl`, `neu_basis`, `neu_entfernt`, `neu_entfernt_knoten`, `neu_nachmessung` oder `neu_hinweis`). Zeit: nur der Rest des Zeitlimits der Prüfung nach dem Lauf, je Sammeln höchstens
    SAMMELN_MAX_S. `dauer_ms` umfasst dann Lauf, Sammeln und Nachmessung (Messzeit seit 0.16.4). Ergebnis und Grund des Laufs ändert das nie.
    Z-38 A-k24 Teil 4 (T-98), ebenfalls nur mit `neue_faelle`: Bei einer Teilmessung laufen die neuen und geänderten Testdateien der Story mit
    (`neu_in_umsetzung`, `mit_neuen`); ein roter macht den Lauf rot wie ein gewählter. Der Befund nennt `neu_in_umsetzung` (Zahl),
    `neu_in_umsetzung_dateien` und, wenn ergänzt wurde, `neu_mitgelaufen` (Zahl). Lässt sich der Diff einer Teilmessung nicht bestimmen, läuft nichts:
    `fehler`/`neu_unbestimmt` mit `neu_hinweis` (fail-closed).
    S-431: `auswahl` geht auch bei `unittest discover` (`unittest_teile`); `befund` kommt dann aus `unittest_befund` (Zahlen und rote Namen, keine
    Testknoten), grün zählt wie bei der ganzen Suite (`unittest_summe`: ohne Test oder mit Übersprung rot). Auch dort laufen die neuen und geänderten
    Testdateien der Story mit; neue Testfälle sammelt die Plattform nur bei pytest.
    S-535: `junit` (nur pytest; ein Messlauf zu einem Kriterium oder, S-721, ein voller Lauf der Plattform) lässt pytest eine JUnit-XML schreiben; ihr Inhalt kommt als Bytes unter
    `junit` zurück (b'' ohne lesbare Datei), nicht im Befund.
    S-577: `module` (nur die Plattformprobe): die fehlenden Module aus der vollen Ausgabe unter `module` (`fehlende_module`), None ohne lesbare Ausgabe.
    U13bb (F1): Unter linux und wsl läuft eine Suite aus `vor_zustimmung` des Produkts organisation ohne Auswahl nach der Linux-Einstufung (`_einstufung`)."""
    eintrag = pruefungen(m).get(pruefung) or {}
    kriterium = {"schluessel": "zustimmung:" + pruefung, "version": 0, "pruefung": pruefung, "pruefart": eintrag.get("art", "")}
    baum = {"produkt": produkt, "ordner": kern.home() / "produkte" / produkt, "commit": commit,
            "grund": "" if NAME.fullmatch(produkt) and COMMIT.fullmatch(commit) else "export_fehlgeschlagen"}
    if auswahl:
        try:
            auswahl = auswahl_pruefen(auswahl, eintrag)
        except kern.Verweigert as fehler:
            return {"ergebnis": "fehler", "grund": fehler.grund, "ausgabe": "", "dauer_ms": 0, "befund": {}}
    gelaufen, umsetzung = list(auswahl or ()), []
    if neue_faelle and (ist_pytest(eintrag) or (gelaufen and unittest_teile(eintrag))) and not baum["grund"]:
        try:
            umsetzung = neu_in_umsetzung(eintrag, baum["ordner"], commit)
        except (_Fehler, OSError, subprocess.SubprocessError) as fehler:
            if gelaufen:  # Eine Teilmessung ohne die neuen Tests wäre grün, ohne sie gemessen zu haben. Der Suitenlauf bleibt beim Hinweis.
                return {"ergebnis": "fehler", "grund": "neu_unbestimmt", "ausgabe": "", "dauer_ms": 0,
                        "befund": {"neu_hinweis": getattr(fehler, "grund", "sammeln_fehler")}}
    ergaenzt = 0
    if gelaufen and umsetzung:
        angefordert, gelaufen = set(gelaufen), mit_neuen(gelaufen, umsetzung)
        ergaenzt = len({e.split("::")[0] for e in set(gelaufen) - angefordert})  # Dateien, aus denen etwas dazukam
    m = _einstufung(m, pruefung, baum, gelaufen)  # U13bb (F1): unter linux und wsl die Suite nach der Linux-Einstufung, ohne die Mac-only-Fälle
    temp = Path(tempfile.mkdtemp(prefix=MESSORDNER_PRAEFIX, **_temp_ziel())).resolve()  # U14c (RAM-Temp) und U6c (k3): nie unter /dev
    befund, fehlend, voll, ut_junit, junit_daten, angemeldet = {}, None, None, False, b"", None
    try:
        angemeldet = messordner_anmelden(temp)  # S-1788
        sandbox = _Sandbox(temp)
        mit_junit = bool(junit and ist_pytest(eintrag))
        # S-849: unittest schreibt keine XML; der Läufer der Verteilung legt die echte JUnit der ganzen Suite neben die Ausgabe (nie bei einer Auswahl),
        # BF-444: auch mit einem Prozess und mit nur einer Testdatei (`ut_junit` an `_einzeln`)
        ut_junit = bool(junit and not mit_junit and not gelaufen and tuple(eintrag.get("befehl", ())[:3]) == UNITTEST)
        zeile = _einzeln(kriterium, m, baum, sandbox, temp, {}, tuple(gelaufen), **({"junit": True} if mit_junit else {}), **({"ut_junit": True} if ut_junit else {}))
        junit_daten = _junit_bytes(temp) if mit_junit or ut_junit else b""  # vor Sammeln und Nachmessung
        dateien = sorted(temp.glob("lauf-*.ausgabe"))
        voll = ausgabe_voll(dateien, temp)  # S-845: vor dem Aufräumen
        fehlend = fehlende_module(dateien) if module else None
        if tuple(eintrag.get("befehl", ())[:3]) == UNITTEST and len(dateien) == 1:
            befund = unittest_befund(dateien[0], temp)
        elif ist_pytest(eintrag) and len(dateien) == 1:
            befund = pytest_befund(dateien[0], temp)
            if neue_faelle and zeile["grund"] not in INFRA:  # Patch 0.16.5: nur nach einem Lauf, der stattfand
                beginn = time.monotonic()
                ende = beginn + eintrag.get("zeitlimit_s", 0) - zeile["dauer_ms"] / 1000
                umfeld = {"repo": baum["ordner"], "temp": temp, "art": sandbox.art, "ende": ende}
                befund = {**befund, **_neue_faelle_sicher(eintrag, commit, gelaufen, befund, umfeld)}
                # Merge mit 0.16.4: Sammeln und Nachmessung belegen den Takt wie der Lauf, also zählen sie in `dauer_ms` und damit in der Messzeit
                # (die frühere Messzeitgrenze entfiel mit S-O4.1); bis dahin maß `dauer_ms` nur den Lauf in `_einzeln`.
                zeile["dauer_ms"] += int((time.monotonic() - beginn - umfeld.get("gewartet", 0.0)) * 1000)
        if umsetzung and zeile["grund"] not in INFRA and len(dateien) == 1:  # Z-38 A-k24 Teil 4: als „neu in der Umsetzung“ verbucht
            befund = {**befund, "neu_in_umsetzung": len(umsetzung), "neu_in_umsetzung_dateien": umsetzung,
                      **({"neu_mitgelaufen": ergaenzt} if ergaenzt else {})}
    finally:
        shutil.rmtree(temp, ignore_errors=True)
        if angemeldet is not None and not os.path.lexists(temp):  # S-1788: ein Rest bleibt angemeldet und wird später geräumt
            angemeldet.unlink(missing_ok=True)
    if zeile["ergebnis"] == "gruen" and tuple(eintrag.get("befehl", ())[:3]) == UNITTEST:
        grund = unittest_summe(zeile["ausgabe"])
        if grund:
            zeile["ergebnis"], zeile["grund"] = "rot", grund
    return {**{k: zeile[k] for k in ("ergebnis", "grund", "ausgabe", "dauer_ms")}, "befund": befund, **({"junit": junit_daten} if mit_junit or (ut_junit and junit_daten) else {}),
            **({"module": fehlend} if module else {}), **({"ausgabe_voll": voll} if voll is not None else {})}


class _Sandbox:
    """Prüft die Sandbox erst, wenn ein Lauf sie braucht, und dann einmal je Prüflauf. U6g: `schritt` nennt bei roter Probe den Schritt (`probe_schritt`)."""

    def __init__(self, temp):
        self.art, self.temp, self.ok, self.schritt = sandbox_art(), temp, None, ""

    def __call__(self):
        if self.ok is None:
            _DIAGNOSE.probe = ""
            self.ok = sandbox_pruefen(self.art, self.temp)
            self.schritt = "" if self.ok else probe_schritt()
        return self.ok


def rueckgabe_code(grund):
    """E7-b1: der Code eines roten Laufs für `platforms.rueckgabe_ursachen`. `exit <n>` wird `exit`; ein negativer Exit heißt, ein Signal hat den Lauf
    abgebrochen (`lauf_abgebrochen`). Jeder andere Grund ist selbst der Code."""
    if grund.startswith("exit "):
        return "lauf_abgebrochen" if grund.startswith("exit -") else "exit"
    return grund


def _zurueckgeben(db, eintrag, grund, art="prueflauf", kriterium="", *, codes, gezaehlt=False):
    """Rückgabe durch den Takt wie `backlog.zurueckgeben`, aber gezählt in `auto_rueckgaben`: Sie zählt nicht zu MAX_RUNDEN, und der T-UT darf die Story wieder ziehen.
    0.15.0 (Schema 14): dazu eine Zeile in `rueckgaben` (automatisch, Art aus `ergebnisse.RUECKGABE_ARTEN`).
    E7-b1: `codes` ist Pflicht, die Codes dieser Rückgabe; die Ursache setzt die Plattform daraus (`ergebnisse.ursache_aus_codes`).
    S-584: `gezaehlt` nur beim ROT_MAX-ten roten Lauf mit Konsequenzautomat: eine Iteration wie eine Rückgabe, mit neuem Deckel und neuer Folge roter Läufe.
    Wartet die Story (`backlog.wartet`), gilt wie in `backlog.rueckgabe_buchen` rueckgabe_warten; seit S-468 (H-37) ist auch sie eine Iteration mit neuem Deckel,
    der Nachweis nennt das Warten. `warte_rueckgaben` wächst nicht mehr (Bestand: `backlog.WARTE_BESTAND`)."""
    import backlog  # backlog importiert dieses Modul
    wartet = backlog.wartet(db, eintrag) if gezaehlt else {}
    runde = gezaehlt  # S-468 (H-37): auch in der Wartezeit
    ts = kern.jetzt_iso()
    ursache = ergebnisse.ursache_aus_codes(kern.modell(), codes)
    db.execute(
        "UPDATE eintraege SET status = 'zurueck', claim_agent = NULL, claim_instanz = NULL, claim_ablauf = NULL, bericht_fertig = 0, runde = runde + 1, "
        "auto_rueckgaben = auto_rueckgaben + ?, warte_rueckgaben = warte_rueckgaben + ?, rote_folge = CASE WHEN ? THEN 0 ELSE rote_folge END, deckel_seit = CASE WHEN ? THEN ? ELSE deckel_seit END, "
        "geaendert = ? WHERE id = ?",
        (0 if gezaehlt else 1, 0, int(gezaehlt), int(runde), ts, ts, eintrag["id"]),
    )
    # RS-13 (F-212): Spur und Code des Übergangs, auch für integration.zurueckgeben und _nicht_eingearbeitet, vor jeder weiteren Zeile
    spur.uebergang(db, eintrag["id"], eintrag["status"], "zurueck", "zurueckgeben")
    kennung = ergebnisse.rueckgabe_schreiben(db, eintrag["id"], eintrag["runde"] + 1, art, "takt", kriterium=kriterium, automatisch=True, grund=grund, ursache=ursache)
    if gezaehlt:  # S-1658: die übrigen Rückgaben des Takts zählen schon nicht (`auto_rueckgaben`); S-1733: ohne `von` belegt das Warten nichts
        konsequenzautomat.einordnen(db, eintrag, kennung, wartet)
    kern.nachweis("prueflauf.zurueckgeben", {"id": eintrag["id"], "grund": grund, "runde": eintrag["runde"] + 1, "art": art, "ursache": ursache,
                                             **({"kriterium": kriterium} if kriterium else {}),
                                             **({"ereignis": "rueckgabe_warten", **wartet} if wartet else {})},
                  akteur="takt", db=db)


def infra_stand(m):
    """Für den Zustand der Arbeit `prueflauf` im Takt: ob jede genutzte Prüfumgebung bereit ist. Baut Gruender eine, ändert sich der Zustand, und der Takt läuft neu."""
    namen = sorted({e["umgebung"] for e in pruefungen(m).values() if e.get("umgebung")})
    return ",".join(f"{n}={'ok' if pruefumgebung.zustand(n)['ok'] else 'nein'}" for n in namen)


def _infra_melden(db, story, gruende):
    """Einmal je Satz von Gründen an Gruender und den Stab (Marke `prueflauf_infra:<gründe>`)."""
    schluessel = "prueflauf_infra:" + ",".join(gruende)
    if db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone():
        return
    db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, '', 0, 1)", (schluessel,))
    text = (f"Prüfläufe können nicht laufen ({', '.join(gruende)}), zuerst bei Story {story}. Die Story geht dafür nicht an den T-UT zurück. "
            "Fehlt oder veraltet eine Prüfumgebung: ./firma pruefumgebung bauen [--python 3.12] --mensch gruender. Sonst zeigt ./firma pruefen den Stand.")
    for an in ("stabs-agent", "gruender"):
        bus.systemnachricht(db, "takt", an, "info.system.notice", schluessel, text)
    kern.nachweis("prueflauf.infra", {"story": story, "gruende": gruende}, akteur="takt", db=db)


def _grund_text(zeilen):
    teile = [f"{z['kriterium']} ({z['pruefung'] or '-'}{', ' + z['produkt'] if z['produkt'] else ''}): {z['ergebnis']}{', ' + z['grund'] if z['grund'] else ''}" for z in zeilen if z["ergebnis"] != "gruen"]
    return "Prüflauf nicht grün: " + "; ".join(teile) + ". Ausgabe mit `lesen` und abschnitt prueflaeufe."


@kern.antwortet
def ausfuehren(story):
    """Ein Prüflauf: je aktuellem mechanischem Kriterium und Arbeitsbaum ein Ergebnis in `prueflaeufe`. Nur der Takt ruft das auf, kein Agent.
    Alles grün: weiter zum T-AM. Sonst gibt der Takt die Story zurück, außer beim ROT_MAX-ten Nicht-Grün in Folge: Dann bleibt sie stehen.
    S-584: Ist der Konsequenzautomat ein, zählt der ROT_MAX-te rote Lauf als Iteration (`konsequenzen.json`, `rot_max`; S-468: auch, solange die Story wartet) und die Tabelle bestimmt, was folgt.
    0.13.0, Block 6: auch nach Team- oder Außenprüfung (`geprueft_team`, `geprueft_aussen`), etwa nachdem der Takt den Hauptzweig eingearbeitet hat; grün
    bleibt der Status, rot gibt zurück wie in Arbeit."""
    if kern.stop_aktiv():
        raise kern.Verweigert("stop")
    m = kern.modell()
    with kern.lesen() as db:
        vorher = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
        if vorher is None:
            raise kern.Verweigert("eintrag_unbekannt", id=story)
        if vorher["ebene"] != "story":
            raise kern.Verweigert("nur_stories")
        if vorher["status"] not in ("in_arbeit", "geprueft_team", "geprueft_aussen") or not vorher["bericht_fertig"]:
            raise kern.Verweigert("status_falsch", status=vorher["status"], bericht_fertig=vorher["bericht_fertig"])
        kriterien = mechanische(db, story)
    baeume = koepfe(story)
    if not kriterien and not pflicht(baeume, m):
        raise kern.Verweigert("ohne_mechanische_kriterien")
    with kern.lesen() as db:
        paare = _paare(db, vorher, baeume, m)
    temp = Path(tempfile.mkdtemp(prefix="coase-prueflauf-", **_temp_ziel())).resolve()  # U14c (RAM-Temp) und U6c (k3): nie unter /dev
    try:
        sandbox, schon = _Sandbox(temp), {}
        zeilen = [_einzeln(k, m, baum, sandbox, temp, schon) for k, baum in paare]
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    gruen = all(z["ergebnis"] == "gruen" for z in zeilen)
    with kern.transaktion() as db:
        jetzt = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
        if tuple(jetzt[f] for f in ("status", "bericht_fertig", "runde", "fence")) != tuple(vorher[f] for f in ("status", "bericht_fertig", "runde", "fence")):
            raise kern.Verweigert("story_geaendert")  # Während des Laufs hat jemand die Story bewegt. Das Ergebnis gehört zu keinem Stand mehr.
        ts = kern.jetzt_iso()
        basis = 0 if kriterien_gewechselt(db, jetzt) else jetzt["rote_folge"]  # S-829: nach einem Kriterienwechsel beginnt die rote Folge neu
        kennungen = []
        for zeile in zeilen:
            kennung = kern.neue_id(db, "PR")
            kennungen.append(kennung)
            db.execute(
                "INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (kennung, story, jetzt["runde"], zeile["kriterium"], zeile["version"], zeile["pruefung"], zeile["produkt"], zeile["commit_hash"], zeile["ergebnis"],
                 zeile["grund"], zeile["ausgabe"], zeile["dauer_ms"], ts),
            )
            daten = {k: v for k, v in zeile.items() if k != "ausgabe"}
            kern.nachweis("prueflauf.ergebnis", {"id": kennung, "story": story, "runde": jetzt["runde"], **daten,
                                                 "ausgabe_sha256": hashlib.sha256(zeile["ausgabe"].encode("utf-8")).hexdigest()}, akteur="takt", db=db)
        infra = sorted({z["grund"] for z in zeilen if z["ergebnis"] == "fehler" and z["grund"] in INFRA})
        nur_infra = not gruen and all(z["ergebnis"] == "gruen" or (z["ergebnis"] == "fehler" and z["grund"] in INFRA) for z in zeilen)
        if gruen:
            db.execute("DELETE FROM takt_versuche WHERE schluessel LIKE 'prueflauf_infra:%'")
        if nur_infra:
            _infra_melden(db, story, infra)
        folge = 0 if gruen else (basis if nur_infra else basis + 1)
        db.execute("UPDATE eintraege SET rote_folge = ? WHERE id = ?", (folge, story))
        zurueck = not gruen and not nur_infra and folge < ROT_MAX
        grenze = konsequenzautomat.rot_max_code() if not gruen and not nur_infra and folge >= ROT_MAX else ""  # S-584: leer, solange der Automat aus ist
        zurueck = zurueck or bool(grenze)
        if zurueck:
            _zurueckgeben(db, jetzt, _grund_text(zeilen), art=grenze or "prueflauf", gezaehlt=bool(grenze),
                          codes=[rueckgabe_code(z["grund"]) for z in zeilen if z["ergebnis"] != "gruen"])
        ergebnis = "gruen" if gruen else ("rot" if any(z["ergebnis"] == "rot" for z in zeilen) else "fehler")
        kern.nachweis("prueflauf.ausfuehren", {"story": story, "runde": jetzt["runde"], "ergebnis": ergebnis, "laeufe": kennungen, "rote_folge": folge, "zurueckgegeben": zurueck,
                                               **({"infra": infra} if nur_infra else {})}, akteur="takt", db=db)
    return {"id": kennungen[0], "story": story, "runde": jetzt["runde"], "ergebnis": ergebnis, "zurueckgegeben": zurueck, "steht": not gruen and not zurueck and not nur_infra,
            "infra": infra if nur_infra else [],
            "laeufe": [{"id": k, **{f: z[f] for f in ("kriterium", "pruefung", "produkt", "commit_hash", "ergebnis", "grund")}} for k, z in zip(kennungen, zeilen)]}
