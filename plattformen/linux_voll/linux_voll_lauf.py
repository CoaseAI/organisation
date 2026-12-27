"""U14a (Umzug WSL, Gutachten „Plattform organisation auf Linux (WSL2)“, Fassung 2, Abschnitt 4, Story U14, Teil a; Blocker 8): Linux-Vollauf, die künftige
Prüfung org-linux-voll (U14b legt sie an; der Name org-linux bleibt der Linux-Rest aus U2).

Er setzt den Vollauf auf Linux aus dem Modell zusammen: je Suite aus `vor_zustimmung` des Produkts organisation (`model/platforms.yaml`, Befehl
`python3 -m unittest discover` mit `-s`, optional `-t` und `-p`) derselbe Umfang wie im Container, dazu die Tests der Mac-Liste (`macos_tests`), die unter Linux
laufen. Je Eintrag mit `bleibt_auf_dem_mac` sagt das Feld `linux_lauf`, ob er mitläuft: `mit` (die ganze Datei, abzüglich der Namen in `linux_ohne`) oder `ohne`
(ohne `tests` die ganze Datei nicht, mit `tests` nur diese Tests nicht, der Rest wie im Container). `linux_entscheidung` nennt den Entscheidungseintrag; dessen
Zeile prüft plattformen/tests/test_mac_liste.py, nicht dieses Modul. Darwin-only-Fälle und Tests, die unter Linux ohne Prüfung still enden, stehen in
`linux_ohne` oder ihr Eintrag auf `ohne` (Festlegung 4). Die Listen stehen nur im Modell, hier steht keine zweite.
Die Linux-Liste (`bleibt_auf_linux`, plattformen/linux_tests/) läuft nicht hier, sondern in org-linux; sie liegt in keinem Startordner.
Rot, nie übersprungen: unter einem anderen System als Linux, ohne vollständige Einstufung (fail-closed, jeder Eintrag mit `bleibt_auf_dem_mac` braucht
`linux_lauf`), bei einer Suite ohne gültigen Befehl und bei einer Suite ohne Test; alles vor dem Import einer Testdatei, bis auf die leere Suite.
U14c: Die Prüfung `org-linux-voll` steht im Modell, die Einstufung je Eintrag in model/abschnitte/macos_tests.yaml (Eintrag 108).
Seit U14ba ist jeder Eintrag eingestuft und die Prüfung org-linux-voll angelegt; angebunden wird sie mit U14bb (Einstufung nach Messung M2, Eintrag 111).
Läuft über `python3 -m unittest discover -s plattformen/linux_voll -t plattformen/linux_voll -p linux_voll_lauf.py`.
U14c (Schnittstelle zu plattformen/parallel_suite.py, Zeile `SAMMLER`): `module_liste(loader)` prüft und sammelt wie der serielle Lauf und nennt die Testdateien
relativ zur Wurzel; `teile_laden(loader, dateien)` lädt nur diese, je Datei ein eigenes `discover` mit ihrem Namen als Muster, mit denselben Ausschlüssen.

Benannte Schwäche: Der Sammler kommt aus dem Commit (wie mac_rest_lauf.py und linux_rest_lauf.py, anders als `container_lauf.SAMMLER` aus dem laufenden Gerüst).
Ein Commit kann also selbst bestimmen, was gesammelt wird. Gegenmittel ist der Abgleich der Testzahl (U14b, Messung des Architekten).
Checked by: plattformen/tests/test_mac_liste.py."""
import fnmatch
import os
import re
import sys
import unittest
from collections import Counter
from pathlib import Path, PurePosixPath

WURZEL = Path(__file__).resolve().parents[2]
SAMMLER = "module"  # U14c: Kennzeichen für plattformen/parallel_suite.py (`module_liste`, `teile_laden`); gelesen wird nur diese Zeile
PRUEFUNG = "org-linux-voll"  # U14b/U14c legt sie an; org-linux ist der Linux-Rest (U2)
PRODUKT = "organisation"
MAC = "bleibt_auf_dem_mac"
FELD = "linux_lauf"
WERTE = ("mit", "ohne")
OHNE_FELD = "linux_ohne"
ENTSCHEIDUNG_FELD = "linux_entscheidung"
FELDER = (FELD, OHNE_FELD, ENTSCHEIDUNG_FELD)
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\.test[A-Za-z0-9_]*")
DISCOVER = ("python3", "-m", "unittest", "discover")
OPTIONEN = ("-s", "-t", "-p")
MUSTER_STANDARD = "test*.py"  # Standard von unittest discover ohne -p


sys.path.append(str(Path(__file__).resolve().parents[1]))
import modell_abschnitte  # noqa: E402  (wie linux_rest_lauf.py; ohne Importe der Plattform)


def _namen_gueltig(namen):
    return (isinstance(namen, list) and bool(namen) and all(isinstance(n, str) and NAME.fullmatch(n) for n in namen)
            and len(namen) == len(set(namen)))


def befunde(eintraege):
    """Befunde zur Linux-Einstufung der Einträge in `eintraege`, in der Reihenfolge des Modells, alle gesammelt; leer heißt gültig. Je Text `<id>: …`:
    1 eines der drei Felder bei anderer Behandlung als bleibt_auf_dem_mac; 2 bleibt_auf_dem_mac ohne `linux_lauf` (für diesen Eintrag nur dieser Befund);
    3 Wert nicht `mit` oder `ohne`; 4 `linux_entscheidung` kein nicht leerer Text; 5 `linux_ohne` bei `ohne`; 6 `linux_ohne` keine nicht leere Liste
    eindeutiger Namen `Klasse.methode`; 7 nennt der Eintrag `tests`, ein Name aus `linux_ohne` fehlt dort."""
    ergebnis = []
    for e in eintraege:
        kennung = e.get("id")
        if e.get("behandlung") != MAC:
            if any(feld in e for feld in FELDER):
                ergebnis.append(f"{kennung}: linux_lauf nur bei bleibt_auf_dem_mac")
            continue
        if FELD not in e:
            ergebnis.append(f"{kennung}: linux_lauf fehlt")
            continue
        wert = e[FELD]
        if not (isinstance(wert, str) and wert in WERTE):
            ergebnis.append(f"{kennung}: linux_lauf ungültig")
        entscheidung = e.get(ENTSCHEIDUNG_FELD)
        if not isinstance(entscheidung, str) or not entscheidung.strip():
            ergebnis.append(f"{kennung}: linux_entscheidung fehlt")
        if OHNE_FELD in e:
            namen = e[OHNE_FELD]
            if wert == "ohne":
                ergebnis.append(f"{kennung}: linux_ohne nur bei linux_lauf mit")
            if not _namen_gueltig(namen):
                ergebnis.append(f"{kennung}: linux_ohne ungültig")
            elif "tests" in e and any(n not in (e.get("tests") or ()) for n in namen):
                ergebnis.append(f"{kennung}: linux_ohne nicht in tests")
    return ergebnis


def _vor_zustimmung(platforms):
    if not isinstance(platforms, dict):
        return []
    zeile = next((z for z in platforms.get("produkt_pruefungen") or [] if isinstance(z, dict) and z.get("produkt") == PRODUKT), None)
    kennungen = (zeile or {}).get("vor_zustimmung") or []
    return list(kennungen) if isinstance(kennungen, list) else []


def _discover(befehl):
    """{start, top, muster} zu einem Befehl `python3 -m unittest discover` mit Paaren aus -s, -t, -p (je höchstens einmal, -s Pflicht), sonst None."""
    if not isinstance(befehl, list) or not all(isinstance(t, str) for t in befehl) or tuple(befehl[:len(DISCOVER)]) != DISCOVER:
        return None
    rest = befehl[len(DISCOVER):]
    if len(rest) % 2:
        return None
    werte = {}
    for option, wert in zip(rest[::2], rest[1::2]):
        if option not in OPTIONEN or option in werte or not wert:
            return None
        werte[option] = wert
    if "-s" not in werte:
        return None
    return {"start": werte["-s"], "top": werte.get("-t", werte["-s"]), "muster": werte.get("-p", MUSTER_STANDARD)}


def suiten(platforms):
    """(liste, befunde): je Kennung aus `vor_zustimmung` des Produkts organisation, in dieser Reihenfolge, {id, start, top, muster}.
    Befunde: `keine_suiten` (Produkt fehlt oder `vor_zustimmung` leer), `<id>: pruefung fehlt`, `<id>: befehl nicht unittest discover`."""
    kennungen = _vor_zustimmung(platforms)
    if not kennungen:
        return [], ["keine_suiten"]
    pruefungen = {p.get("id"): p for p in platforms.get("pruefungen") or [] if isinstance(p, dict)}
    liste, gefunden = [], []
    for kennung in kennungen:
        pruefung = pruefungen.get(kennung)
        if pruefung is None:
            gefunden.append(f"{kennung}: pruefung fehlt")
            continue
        teil = _discover(pruefung.get("befehl"))
        if teil is None:
            gefunden.append(f"{kennung}: befehl nicht unittest discover")
            continue
        liste.append({"id": kennung, **teil})
    return liste, gefunden


def ausschluss(eintraege):
    """(dateien, tests) aus den gültigen Einträgen mit bleibt_auf_dem_mac: `dateien` die realpath von WURZEL/<datei> bei `ohne` ohne `tests`; `tests` die
    Kennungen `<id>.<name>` bei `ohne` mit `tests` (die Namen aus `tests`) und bei `mit` (die Namen aus `linux_ohne`)."""
    dateien, tests = set(), set()
    for e in eintraege:
        if e.get("behandlung") != MAC or FELD not in e or befunde([e]):
            continue
        if e[FELD] == "ohne":
            if "tests" in e:
                tests.update(f"{e['id']}.{name}" for name in e["tests"])
            else:
                dateien.add(os.path.realpath(WURZEL / e["datei"]))
        else:
            tests.update(f"{e['id']}.{name}" for name in e.get(OHNE_FELD, ()))
    return dateien, tests


class _Sammler(unittest.TestLoader):
    """Wie der Sammler im Container (`container_lauf.SAMMLER`): eine ausgeschlossene Datei wird nicht importiert und nicht gesammelt."""

    def __init__(self, dateien):
        super().__init__()
        self._ausgeschlossen = dateien

    def _match_path(self, path, full_path, pattern):
        return os.path.realpath(full_path) not in self._ausgeschlossen and super()._match_path(path, full_path, pattern)


def _flach(teil):
    for t in teil:
        if isinstance(t, unittest.TestSuite):
            yield from _flach(t)
        else:
            yield t


def _vorbereiten(kennungen=None):
    """(liste, dateien, tests) des Vollaufs: die Prüfungen von `suite_laden`, jede vor dem Import einer Testdatei, in dieser Reihenfolge: System, Modell lesen
    (ein ModellFehler geht durch), Einstufung, Suiten und Kennungen. Dann die Ausschlüsse (`ausschluss`)."""
    if sys.platform != "linux":  # rot, nie übersprungen
        raise AssertionError(f"Linux-Vollauf: nur unter Linux, sys.platform={sys.platform}")
    platforms = modell_abschnitte.lesen(WURZEL / "model" / "platforms.yaml")
    eintraege = modell_abschnitte.abschnitt(WURZEL / "model", "macos_tests")
    gefunden = befunde(eintraege)
    if gefunden:
        raise AssertionError("Linux-Vollauf: ungültige Einstufung: " + "; ".join(gefunden))
    liste, gefunden = suiten(platforms)
    if kennungen is not None:
        erlaubt = _vor_zustimmung(platforms)
        gefunden = gefunden + [f"{k}: nicht in vor_zustimmung" for k in kennungen if k not in erlaubt]
        liste = [s for s in liste if s["id"] in kennungen]
    if gefunden:
        raise AssertionError("Linux-Vollauf: ungültige Suiten: " + "; ".join(gefunden))
    dateien, tests = ausschluss(eintraege)
    return liste, dateien, tests


def suite_laden(loader, kennungen=None):
    """Der Linux-Vollauf als eine TestSuite, die Suiten in der Reihenfolge des Modells. `kennungen` None heißt alle aus `vor_zustimmung`; sonst nur diese
    (für je eine Prüfung je Suite, Frage F3). `loader` ist nur die Schnittstelle von unittest; gesammelt wird mit einem eigenen Lader je Suite.
    Reihenfolge der Prüfungen, jede vor dem Import einer Testdatei: System, Modell lesen (ein ModellFehler geht durch), Einstufung, Suiten und Kennungen."""
    liste, dateien, tests = _vorbereiten(kennungen)
    suite = unittest.TestSuite()
    for teil in liste:
        top = str(WURZEL / teil["top"])
        if top not in sys.path:
            sys.path.insert(0, top)
        gesammelt = _Sammler(dateien).discover(str(WURZEL / teil["start"]), pattern=teil["muster"], top_level_dir=top)
        faelle = [t for t in _flach(gesammelt) if t.id() not in tests]
        if not faelle:
            raise AssertionError(f"Linux-Vollauf: {teil['id']} liefert keinen Test")
        suite.addTests(faelle)
    return suite


def _kandidaten(liste, aus_dateien):
    """U14c: die Dateien, die `discover` je Suite direkt im Startordner lädt (Name passt zum Muster und ist ein Modulname), ohne die ausgeschlossenen, relativ
    zur Wurzel, Suiten in der Reihenfolge des Modells, je Suite in Namensfolge, ohne Doppel."""
    gefunden = []
    for teil in liste:
        ordner = WURZEL / teil["start"]
        for name in sorted(os.listdir(ordner)):
            pfad = ordner / name
            if (name.endswith(".py") and name[:-3].isidentifier() and fnmatch.fnmatch(name, teil["muster"]) and pfad.is_file()
                    and os.path.realpath(pfad) not in aus_dateien):
                gefunden.append(f"{teil['start']}/{name}")
    return list(dict.fromkeys(gefunden))


def module_liste(loader):
    """U14c (Schnittstelle zu parallel_suite): die Testdateien des Vollaufs, relativ zur Wurzel, in der Reihenfolge des seriellen Laufs, ohne Doppel und ohne
    Dateien ohne Test. Erst der ganze serielle Aufbau (`suite_laden` mit allen Prüfungen und Importen; eine Suite ohne Test ist hier rot wie seriell), dann je
    Datei der Teil aus `teile_laden`. Rot (AssertionError), wenn die Teile zusammen nicht genau dieselben Tests ergeben wie der serielle Lauf (gleiche
    Kennungen, gleich oft; etwa bei Tests in einem Unterordner, die nur `discover` findet) oder wenn zwei Dateien denselben Modulnamen haben. Rot heißt
    für parallel_suite: Die Prüfung läuft seriell."""
    seriell = Counter(t.id() for t in _flach(suite_laden(loader)))
    liste, aus_dateien, _ = _vorbereiten()
    teile = teile_laden(loader, _kandidaten(liste, aus_dateien))
    parallel = Counter(t.id() for _, teil in teile for t in _flach(teil))
    if parallel != seriell:
        fehlt, mehr = sorted((seriell - parallel).elements()), sorted((parallel - seriell).elements())
        raise AssertionError(f"Linux-Vollauf: Teile ungleich dem seriellen Lauf, fehlt {fehlt[:5]}, zusätzlich {mehr[:5]}")
    dateien = list(dict.fromkeys(datei for datei, teil in teile if teil.countTestCases()))
    namen = [PurePosixPath(d).stem for d in dateien]
    doppelt = sorted({n for n in namen if namen.count(n) > 1})
    if doppelt:
        raise AssertionError("Linux-Vollauf: Modulname doppelt: " + ", ".join(doppelt))
    return dateien


def teile_laden(loader, dateien):
    """U14c (Schnittstelle zu parallel_suite): nur die Testdateien `dateien` (aus `module_liste`) als [(Datei, TestSuite)], die Suiten in der Reihenfolge des
    Modells, je Suite die Dateien in Namensfolge wie `discover`. Dieselben Prüfungen wie `suite_laden` vor dem Import einer Testdatei, derselbe Importpfad
    (jede Suite setzt ihren Ordner vorn), dieselben Ausschlüsse. Rot vor jedem Import bei einer doppelt genannten Datei und bei einer, die in keiner Suite
    liegt oder ausgeschlossen ist (`ohne`); eine leere Suite prüft `module_liste` (seriell ist die Prüfung je Suite)."""
    liste, aus_dateien, tests = _vorbereiten()
    gewuenscht = list(dateien)
    if len(set(gewuenscht)) != len(gewuenscht):
        raise AssertionError("Linux-Vollauf: Testdatei doppelt genannt")

    def passt(datei, teil):
        name = PurePosixPath(datei).name
        return (PurePosixPath(datei).parent.as_posix() == teil["start"] and name.endswith(".py") and name[:-3].isidentifier()
                and fnmatch.fnmatch(name, teil["muster"]))

    fremd = [d for d in gewuenscht if not any(passt(d, teil) for teil in liste) or os.path.realpath(WURZEL / d) in aus_dateien]
    if fremd:
        raise AssertionError("Linux-Vollauf: nicht im Vollauf: " + ", ".join(fremd))
    teile = []
    for teil in liste:
        top = str(WURZEL / teil["top"])
        if top not in sys.path:
            sys.path.insert(0, top)
        for datei in sorted(d for d in gewuenscht if passt(d, teil)):
            gesammelt = _Sammler(aus_dateien).discover(str(WURZEL / teil["start"]), pattern=PurePosixPath(datei).name, top_level_dir=top)
            teile.append((datei, unittest.TestSuite([t for t in _flach(gesammelt) if t.id() not in tests])))
    return teile


def load_tests(loader, standard_tests, pattern):
    return suite_laden(loader)


if __name__ == "__main__":
    unittest.main()
