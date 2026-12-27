"""S-677: Zeit je Test und je setUp für org-plattform, org-plattform-2, org-bootstrap und org-plattform-pytest.

Messhilfsmittel außerhalb der Suiten: Es ändert keinen Test, keine Suiten-Definition, kein Zeitlimit und nicht die Erfassung der Dateizeiten
(`parallel_suite.py`), und kein Teil der Plattform ruft es auf. Ein Mensch führt es im eigenen Terminal aus (Außenschritt der Art messung):

    python3 -B messung_testzeiten.py --firma <Ordner der Firma> --commit <hash> --quelle AS-n --aus <Ordner>

Das Skript braucht seinen Ordner `plattformen/` ganz und im Stand des gemessenen Commits: Für git nimmt es `sicherung.py` von dort, und das so
geladene `sicherung` und `kern` nutzt auch `prueflauf`.

Der gemessene Commit wird mit `git archive` in einen Ordner `testzeiten-*` unter `--aus` exportiert (nie in das Temp des Aufrufers oder das
aktuelle Verzeichnis; der Ordner bleibt mit den Ausgaben der Läufe stehen). Jede Suite läuft dort seriell in einem Prozess über `prueflauf._laufen` dieses
Commits (Sandbox ohne Netz, Umgebung und Prüfumgebung wie im Prüflauf). `--zeitlimit` gilt nur für diese Messung. Ergebnis: eine Datei internes Dokument
mit einer Zeile je Testfall und Suite; was nicht gemessen wurde, steht als „nicht gemessen“ mit Grund da. Nichts wird geschätzt.

setup_s: Zeit um `unittest.TestCase._callSetUp` (setUp samt super().setUp(), ohne setUpClass, setUpModule und Cleanups).
zeit_s unittest: startTest bis stopTest (setUp, Test, tearDown, Cleanups). zeit_s pytest: Summe der Phasen setup, call, teardown von pytest.

Checked by: tests/test_messung_testzeiten.py (ohne Sandbox; den Weg über `prueflauf._laufen` prüft erst die Messung selbst)."""
import argparse
import datetime
import json
import os
import platform
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

SUITEN = ("org-plattform", "org-plattform-2", "org-bootstrap", "org-plattform-pytest")
MUSTER = {"org-plattform": "test_[a-j]*.py", "org-plattform-2": "test_[k-z]*.py"}  # wie model/platforms.yaml; Checked by: der Test
SPALTEN = "suite\ttestfall\tzeit_s\tsetup_s\tergebnis\tpytest_setup_s\tpytest_call_s\tpytest_teardown_s\tgrund"
OHNE_WERT = "nicht gemessen"

# Gemeinsamer Kopf beider Läufer (läuft in der Sandbox, über `-c`).
KOPF = """\
import json, os, sys, time, unittest
from unittest import async_case
uhr = time.perf_counter  # vor jedem Test festgehalten: ein Patch auf time.* ändert die Messung nicht
tmp = os.environ["TMPDIR"]
protokoll = open(os.path.join(tmp, "messung.jsonl"), "a", encoding="utf-8", errors="replace")
dumps = json.dumps

def schreiben(**satz):
    protokoll.write(dumps(satz) + "\\n")
    protokoll.flush()

aktuell = {"test": None, "setup": None}

def umhuellen(klasse):
    original = klasse.__dict__["_callSetUp"]
    def mit_zeit(self):
        if self is not aktuell["test"]:  # innere Suiten, die ein Test selbst startet, zählen nicht
            return original(self)
        beginn = uhr()
        try:
            return original(self)
        finally:
            aktuell["setup"] = uhr() - beginn
    klasse._callSetUp = mit_zeit

umhuellen(unittest.TestCase)
umhuellen(async_case.IsolatedAsyncioTestCase)
"""

# argv: startordner, parallel ("1": eigenes COASE_HOME wie im parallelen Läufer), dateien ... (leer: ein discover über den Ordner)
LAEUFER_UNITTEST = KOPF + """
start, parallel, dateien = sys.argv[1], sys.argv[2], sys.argv[3:]
sys.argv = ["python3 -m unittest"]
if parallel == "1":
    os.environ["COASE_HOME"] = os.path.join(tmp, "coase_home")
    os.makedirs(os.environ["COASE_HOME"], exist_ok=True)

def faelle(suite):
    for teil in suite:
        if isinstance(teil, unittest.TestSuite):
            yield from faelle(teil)
        else:
            yield teil

lader = unittest.TestLoader()
if dateien:
    geladen = [lader.discover(start, pattern=d, top_level_dir=start) for d in dateien]
else:
    geladen = [lader.discover(start, top_level_dir=start)]
alle = unittest.TestSuite(geladen)
behalten = list(faelle(alle))  # die Suite gibt gelaufene Tests frei; ohne Verweis würde id() neu vergeben
nummer = {}
inventar = []
for n, test in enumerate(behalten):
    nummer[id(test)] = n
    modul = sys.modules.get(type(test).__module__)
    datei = os.path.relpath(os.path.realpath(getattr(modul, "__file__", "") or start))
    name = getattr(test, "_testMethodName", "")
    if type(test).__name__ == "_FailedTest":
        inventar.append(start + "::" + name + " (Laden fehlgeschlagen)")
    else:
        inventar.append(datei + "::" + type(test).__qualname__ + "::" + name)
schreiben(art="inventar", ids=inventar)

class Ergebnis(unittest.TextTestResult):
    def startTest(self, test):
        super().startTest(test)
        if id(test) in nummer:
            aktuell.update(test=test, setup=None)
            self._art, self._grund, self._beginn = "ok", "", uhr()

    def stopTest(self, test):
        if id(test) in nummer:
            schreiben(art="test", n=nummer[id(test)], zeit=uhr() - self._beginn, setup=aktuell["setup"], ergebnis=self._art, grund=self._grund)
            aktuell.update(test=None, setup=None)
        super().stopTest(test)

    def addFailure(self, test, err):
        self._art = "fail"
        super().addFailure(test, err)

    def addError(self, test, err):
        if aktuell["test"] is None:  # setUpClass, setUpModule und deren Abbau: kein Testfall
            schreiben(art="ausserhalb", name=str(test)[:300])
        self._art = "error"
        super().addError(test, err)

    def addSkip(self, test, reason):
        if aktuell["test"] is None:
            schreiben(art="ausserhalb", name=(str(test) + " übersprungen: " + str(reason))[:300])
        self._art, self._grund = "skip", str(reason)[:200]
        super().addSkip(test, reason)

    def addExpectedFailure(self, test, err):
        self._art = "xfail"
        super().addExpectedFailure(test, err)

    def addUnexpectedSuccess(self, test):
        self._art = "xpass"
        super().addUnexpectedSuccess(test)

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self._art = "fail"
        super().addSubTest(test, subtest, err)

lauf = unittest.TextTestRunner(resultclass=Ergebnis, warnings=None if sys.warnoptions else "default").run(alle)
schreiben(art="ende")
sys.exit(0 if lauf.wasSuccessful() else 1)
"""

LAEUFER_PYTEST = KOPF + """
import pytest
sys.path.insert(0, os.getcwd())  # wie `python3 -m pytest`

class Messung:
    def __init__(self):
        self.nummer = {}

    def pytest_collection_finish(self, session):
        self.nummer = {item.nodeid: n for n, item in enumerate(session.items)}
        unit = [bool(getattr(item, "cls", None)) and issubclass(item.cls, unittest.TestCase) for item in session.items]
        schreiben(art="inventar", ids=[item.nodeid for item in session.items], unittest=unit)

    def pytest_collectreport(self, report):
        if report.failed:
            schreiben(art="ausserhalb", name=("nicht sammelbar: " + report.nodeid)[:300])

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_call(self, item):
        fall = getattr(item, "instance", None)
        aktuell.update(test=fall if isinstance(fall, unittest.TestCase) else None, setup=None)
        try:
            yield
        finally:
            if aktuell["setup"] is not None and item.nodeid in self.nummer:
                schreiben(art="setup", n=self.nummer[item.nodeid], setup=aktuell["setup"])
            aktuell.update(test=None, setup=None)

    def pytest_runtest_logreport(self, report):
        if report.nodeid in self.nummer and getattr(report, "context", None) is None:  # Berichte von Unter-Tests zählen nicht
            schreiben(art="phase", n=self.nummer[report.nodeid], phase=report.when, dauer=report.duration, ergebnis=report.outcome)

code = pytest.main(["plattformen/tests", "-q", "-p", "no:cacheprovider"], plugins=[Messung()])
schreiben(art="ende")
sys.exit(int(code))
"""


def lesen(datei):
    """Die Sätze des Protokolls; eine angeschnittene letzte Zeile (Abbruch) zählt nicht."""
    saetze = []
    try:
        with open(datei, encoding="utf-8", errors="replace") as f:
            for zeile in f:
                try:
                    saetze.append(json.loads(zeile))
                except ValueError:
                    pass
    except OSError:
        pass
    return saetze


def sauber(text):
    return " ".join(str(text).split())


def zahl(wert):
    return f"{wert:.4f}"


def zeilen_bauen(suite, saetze, abbruch):
    """(Zeilen, Zahlen, Meldungen außerhalb der Tests). Jeder Fall des Inventars bekommt genau eine Zeile. Zahlen ist None ohne Inventar."""
    inventar = next((s for s in saetze if s.get("art") == "inventar"), None)
    ausserhalb = [sauber(s["name"]) for s in saetze if s.get("art") == "ausserhalb"]
    if inventar is None:
        return [], None, ausserhalb
    fertig = any(s.get("art") == "ende" for s in saetze)
    tests, phasen, setups = {}, {}, {}
    for s in saetze:
        if s.get("art") == "test":
            tests[s["n"]] = s
        elif s.get("art") == "phase":
            phasen.setdefault(s["n"], {})[s["phase"]] = s
        elif s.get("art") == "setup":
            setups[s["n"]] = s["setup"]
    ist_pytest = suite == "org-plattform-pytest"
    unit = inventar.get("unittest") or []
    zeilen, mit_zeit, mit_setup = [], 0, 0
    for n, fall in enumerate(inventar["ids"]):
        zeit = setup = None
        ergebnis, uebersprung, teile = "-", "", ("-", "-", "-")
        if ist_pytest:
            p = phasen.get(n, {})
            if "teardown" in p:  # erst dann ist der Fall zu Ende
                zeit = sum(x["dauer"] for x in p.values())
                teile = tuple(zahl(p[k]["dauer"]) if k in p else "-" for k in ("setup", "call", "teardown"))
                ergebnis = next((x["ergebnis"] for x in p.values() if x["ergebnis"] != "passed"), "passed")
            setup = setups.get(n)
        elif n in tests:
            s = tests[n]
            zeit, setup, ergebnis, uebersprung = s["zeit"], s["setup"], s["ergebnis"], s["grund"]
        gruende = []
        if zeit is None:
            gruende.append("Zeit nicht gemessen: " + ("Test lief nicht (Fehler oder Übersprung vor dem Test, etwa setUpClass)" if fertig
                                                      else f"Lauf endete vorher ({abbruch})"))
        else:
            mit_zeit += 1
        if setup is None:
            if ist_pytest and n < len(unit) and not unit[n]:
                gruende.append("setUp nicht gemessen: kein unittest.TestCase, es gibt kein setUp (Fixtures stehen in pytest_setup_s)")
            elif zeit is None:
                gruende.append("setUp nicht gemessen: aus demselben Grund wie die Zeit")
            else:
                gruende.append(f"setUp nicht gemessen: setUp lief nicht (Ergebnis {ergebnis})")
        else:
            mit_setup += 1
        if uebersprung:
            gruende.append("Übersprung: " + sauber(uebersprung))
        zeilen.append("\t".join([suite, sauber(fall), zahl(zeit) if zeit is not None else OHNE_WERT,
                                 zahl(setup) if setup is not None else OHNE_WERT, sauber(ergebnis), *teile, "; ".join(gruende) or "-"]))
    return zeilen, {"faelle": len(inventar["ids"]), "mit_zeit": mit_zeit, "mit_setup": mit_setup, "vollstaendig_gelaufen": fertig}, ausserhalb


def argumente(suite, programm, baum, parallel_suite):
    """Die Argumentliste der Suite; org-plattform und org-plattform-2 in der Folge der Phasen des Prüflaufs (parallel, seriell, zuletzt)."""
    if suite == "org-plattform-pytest":
        return [programm, "-c", LAEUFER_PYTEST]
    if suite == "org-bootstrap":
        return [programm, "-c", LAEUFER_UNITTEST, "bootstrap/tests", "0"]
    dateien = parallel_suite.dateien_finden(baum, "plattformen/tests", MUSTER[suite])
    if not dateien:
        raise SystemExit(f"{suite}: keine Testdateien")
    rang = {None: 0, parallel_suite.SERIELL: 1, parallel_suite.ZULETZT: 2}
    dateien.sort(key=lambda d: (rang[parallel_suite.kennzeichen(Path(baum) / "plattformen" / "tests" / d)], d))
    return [programm, "-c", LAEUFER_UNITTEST, "plattformen/tests", "1", *dateien]


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--firma", required=True, help="Ordner der Firma (enthält laufzeit/ und produkte/)")
    a.add_argument("--repo", help="Repo des Produkts, Standard <firma>/produkte/organisation")
    a.add_argument("--commit", required=True)
    a.add_argument("--quelle", required=True, help="Kennung des Außenschritts, AS-n")
    a.add_argument("--aus", required=True, help="Ordner für testzeiten.tsv (wird angelegt)")
    a.add_argument("--zeitlimit", type=int, default=21600, help="Sekunden je Suite, nur für diese Messung")
    a.add_argument("--suite", action="append", choices=SUITEN, help="nur diese Suite (wiederholbar), Standard alle vier")
    a.add_argument("--selbsttest-ohne-sandbox", action="store_true", help="NUR für den Test des Hilfsmittels: ohne Sandbox, mit dem eigenen Python")
    o = a.parse_args(argv)

    firma = Path(o.firma).resolve()
    repo = Path(o.repo).resolve() if o.repo else firma / "produkte" / "organisation"
    aus = Path(o.aus).resolve()
    aus.mkdir(parents=True, exist_ok=True)

    sys.dont_write_bytecode = True
    import sicherung  # aus dem Ordner des Skripts; jedes git läuft wie in der Plattform über `sicherung.git_umgebung` (ohne Netz und fremde Konfiguration)

    def git(*teile):
        return sicherung.git(*teile, ordner=repo).stdout.strip()

    commit = git("rev-parse", "--verify", o.commit + "^{commit}")
    # U6c (Nachbesserung Runde 2): Export und Ausgaben der Läufe liegen unter --aus, nie im Temp des Aufrufers. Ohne nutzbares Temp fällt
    # `tempfile` auf das aktuelle Verzeichnis zurück; so blieben Kopien des Commits im Arbeitsbaum liegen (Testartefakte im Commit).
    temp = Path(tempfile.mkdtemp(prefix="testzeiten-", dir=aus)).resolve()

    def exportieren(ziel):
        ziel.mkdir(parents=True)
        paket = ziel.parent / "export.tar"
        git("archive", "--format=tar", "-o", str(paket), commit)
        with tarfile.open(paket) as tar:
            tar.extractall(ziel, filter="data")
        paket.unlink()

    exportieren(temp / "module" / "baum")
    sys.path.insert(0, str(temp / "module" / "baum" / "plattformen"))
    import parallel_suite

    if o.selbsttest_ohne_sandbox:
        prueflauf, programm, lesbar, art = None, sys.executable, (), "keine (Selbsttest)"
    else:
        os.environ["COASE_HOME"] = str(firma)  # nur für diesen Prozess (STOP, Prüfumgebung, Lesesperren); die Tests bekommen die Umgebung des Prüflaufs
        import prueflauf
        art = prueflauf.sandbox_art()
        if not prueflauf.sandbox_pruefen(art, temp):
            raise SystemExit("Sandbox fehlt oder wirkt nicht: keine Messung.")
        programm, lesbar = prueflauf._programm({"umgebung": "pruefumgebung", "befehl": ["python3"]})

    version = subprocess.run([programm, "-c", "import sys\nprint(sys.version.split()[0])\ntry:\n import pytest\n print('pytest', pytest.__version__)\n"
                              "except ImportError:\n print('ohne pytest')"], capture_output=True, text=True).stdout.split("\n")
    kopf = ["# S-677: Zeit je Test und je setUp", f"# quelle: Außenschritt {sauber(o.quelle)}", f"# commit: {commit}",
            f"# rechner: {platform.platform()}, {platform.machine()}, {os.cpu_count()} Kerne; Python der Tests {', '.join(v for v in version if v)}",
            "# bedingungen: jede Suite seriell in einem Prozess, eine Suite nach der anderen (der Prüflauf verteilt org-plattform und org-plattform-2 auf "
            f"4 Prozesse); Sandbox: {art}; Export mit git archive; Zeitlimit der Messung {o.zeitlimit} s je Suite; einmal gemessen, ohne Wiederholung",
            "# setup_s: unittest.TestCase._callSetUp, ohne setUpClass, setUpModule, Cleanups. zeit_s: unittest startTest bis stopTest, "
            "pytest Summe setup+call+teardown. Sekunden."]
    nicht, alle_zeilen = [], []

    for suite in o.suite or SUITEN:
        platz = temp / suite
        platz.mkdir()
        exportieren(platz / "baum")
        befehl = argumente(suite, programm, platz / "baum", parallel_suite)
        beginn = datetime.datetime.now(datetime.timezone.utc)
        last = os.getloadavg()
        print(f"{suite}: Start {beginn.isoformat(timespec='seconds')}", flush=True)
        if prueflauf is None:
            (platz / "home").mkdir()
            (platz / "tmp").mkdir()
            umgebung = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(platz / "home"), "TMPDIR": str(platz / "tmp"), "LANG": "C.UTF-8",
                        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"}
            with open(temp / f"{suite}.ausgabe", "wb") as ziel:
                code = subprocess.run(befehl, cwd=platz / "baum", env=umgebung, stdin=subprocess.DEVNULL, stdout=ziel, stderr=subprocess.STDOUT,
                                      timeout=o.zeitlimit).returncode
            ergebnis, grund = ("gruen", "") if code == 0 else ("rot", f"exit {code}")
        else:
            ergebnis, grund, _ = prueflauf._laufen(art, befehl, platz / "baum", platz, o.zeitlimit, lesbar)
        sekunden = (datetime.datetime.now(datetime.timezone.utc) - beginn).total_seconds()
        zeilen, zahlen, ausserhalb = zeilen_bauen(suite, lesen(platz / "tmp" / "messung.jsonl"), grund or ergebnis)
        stand = f"{ergebnis} {grund}".strip()
        stand_zahlen = "ohne Inventar" if zahlen is None else (
            f"Fälle {zahlen['faelle']}, mit Zeit {zahlen['mit_zeit']}, mit setUp-Zeit {zahlen['mit_setup']}, "
            f"vollständig gelaufen {'ja' if zahlen['vollstaendig_gelaufen'] else 'nein'}")
        kopf.append(f"# suite {suite}: Start {beginn.isoformat(timespec='seconds')}, Wanduhr {sekunden:.0f} s, Ergebnis {stand}, "
                    f"Last (1 min) vorher {last[0]:.1f} nachher {os.getloadavg()[0]:.1f}, {stand_zahlen}")
        if zahlen is None:
            nicht.append(f"# nicht gemessen: Suite {suite} ganz (alle Testfälle): kein Inventar, Lauf endete mit {stand}")
        nicht += [f"# außerhalb eines Testfalls, {suite}: {m}" for m in ausserhalb]
        alle_zeilen += zeilen
        print(kopf[-1], flush=True)
        # Nach jeder Suite neu geschrieben: Ein Abbruch verliert nur die laufende Suite.
        fehlt = [f"# nicht gemessen: Suite {s} ganz (alle Testfälle): in diesem Aufruf nicht oder noch nicht gelaufen"
                 for s in SUITEN if not any(z.startswith(f"# suite {s}:") for z in kopf)]
        gesamt = kopf + nicht + fehlt + [
            "# nicht gemessen je Testfall: Zeilen mit „nicht gemessen“, Grund in der letzten Spalte",
            "# nicht gemessen als Gruppe: setUpClass, setUpModule und Cleanups auf Klassen- oder Modulebene aller Suiten (nicht Teil von setUp)",
            SPALTEN] + alle_zeilen
        (aus / "testzeiten.tsv").write_text("\n".join(gesamt) + "\n", encoding="utf-8")
    print(f"Ergebnis: {aus / 'testzeiten.tsv'}; Ausgaben der Läufe: {temp}")


if __name__ == "__main__":
    main()
