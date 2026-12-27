"""Testkarte (A-k24 Teil 1): model/testkarte.yaml ordnet jede Testdatei einem Bereich oder dem Querschnittssatz zu, nennt je Teil der Zielkriterien die Testknoten
und fixiert die Testbasis (Suiten, vor_zustimmung und Befehle gleich model/platforms.yaml, N-10). Der Linter (LR29) prüft dieselben Regeln; seine Negativtests
stehen in operator/uebergabe/linter/test_lint_model.py (Testkarte), die der Testbasis hier (TestbasisLinter). Die Plattform prüft die Testbasis bei `zustimmen`
(TestbasisPlattform, TestbasisZustimmen, TestbasisImGeruest). Fail-closed: Ohne PyYAML ist dieser Test rot,
nicht übersprungen."""
import ast
import fnmatch
import glob
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from hilfe import PLATTFORMEN_ORDNER, linter
import messlauf
import test_zustimmung
import zustimmung
from test_zustimmung import ZustimmungTest

REPO = PLATTFORMEN_ORDNER.parent
KARTE = REPO / "model" / "testkarte.yaml"
PLATFORMS = REPO / "model" / "platforms.yaml"
TESTS = PLATTFORMEN_ORDNER / "tests"


def karte():
    return yaml.safe_load(KARTE.read_text(encoding="utf-8"))


def treffer(muster):
    return sorted(p for p in glob.glob(str(REPO / muster)) if (REPO / p).is_file())


def abgedeckt():
    daten = karte()
    muster = [m for b in daten["bereiche"] for m in b["tests"]] + [m for liste in daten["querschnitt"].values() for m in liste]
    return {p for m in muster for p in treffer(m)}


def knoten_gibt_es(knoten):
    teile = knoten.split("::")
    datei = REPO / teile[0]
    if not datei.is_file():
        return False
    ebene = ast.parse(datei.read_text(encoding="utf-8")).body
    for name in teile[1:]:
        gefunden = next((n for n in ebene if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name == name), None)
        if gefunden is None:
            return False
        ebene = gefunden.body
    return True


class Testkarte(unittest.TestCase):
    def test_jede_testdatei_hat_einen_bereich(self):
        """Jede plattformen/tests/test_*.py steht in einem Bereich oder im Querschnittssatz."""
        ohne = [p.name for p in sorted(TESTS.glob("test_*.py")) if str(p) not in abgedeckt()]
        self.assertEqual(ohne, [], "Testdateien ohne Bereich in model/testkarte.yaml")

    def test_bereiche_und_querschnitt_treffen_dateien(self):
        """Jedes Muster eines Bereichs (Module und Tests) und des Querschnittssatzes trifft mindestens eine Datei; Bereichs-IDs sind eindeutig."""
        daten = karte()
        ids = [b["id"] for b in daten["bereiche"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(daten["querschnitt"]), {"linter", "wege_matrix", "statisch"})  # S-685: nachpruefungen gestrichen
        for b in daten["bereiche"]:
            for feld in ("module", "tests"):
                self.assertTrue(b[feld], f"{b['id']}: {feld} leer")
                for m in b[feld]:
                    self.assertTrue(treffer(m), f"{b['id']} {feld}: {m} trifft keine Datei")
        for schluessel, liste in daten["querschnitt"].items():
            self.assertTrue(liste, schluessel)
            for m in liste:
                self.assertTrue(treffer(m), f"querschnitt {schluessel}: {m} trifft keine Datei")

    def test_jeder_knoten_der_kriterien_ist_aufloesbar(self):
        """A-k24 hat die Teile 1a, 1b, 1c, 3 und 4 mit je mindestens einem Testknoten; jeder Knoten ist Datei::Klasse::Methode im Baum."""
        eintrag = next(k for k in karte()["kriterien"] if (k["ziel"], k["kriterium"]) == ("Z-38", "A-k24"))
        self.assertEqual([t["teil"] for t in eintrag["teile"]], ["1a", "1b", "1c", "3", "4"])
        for teil in eintrag["teile"]:
            self.assertTrue(teil["knoten"], f"Teil {teil['teil']} ohne Testknoten")
            for k in teil["knoten"]:
                self.assertTrue(knoten_gibt_es(k), f"Teil {teil['teil']}: Knoten {k} gibt es nicht")

    def test_knotenpruefung_erkennt_fehlende_knoten(self):
        """Negativtest der Auflösung selbst: ein Knoten mit falscher Datei, Klasse oder Methode wird nicht gefunden."""
        gut = "plattformen/tests/test_testkarte.py::Testkarte::test_jede_testdatei_hat_einen_bereich"
        self.assertTrue(knoten_gibt_es(gut))
        for schlecht in ("plattformen/tests/test_gibt_es_nicht.py", gut.replace("Testkarte::", "Nope::"), gut.replace("test_jede", "test_nie")):
            with self.subTest(knoten=schlecht):
                self.assertFalse(knoten_gibt_es(schlecht))


def plattformmodule():
    return sorted(p.relative_to(REPO).as_posix() for p in PLATTFORMEN_ORDNER.glob("*.py"))


def ohne_bereich(daten, module):
    """Die Module, die in keinem Bereich stehen. Es gilt derselbe Leser und Vergleich wie im Messplan (`messlauf.karte_module`, `*` bleibt im Ordner)."""
    muster = messlauf.karte_module(daten)
    return [d for d in module if not any(messlauf._trifft(d, m) for m in muster)]


class Modulabdeckung(unittest.TestCase):
    """S-686: Jedes Plattformmodul steht in mindestens einem Bereich; sonst wählt keine Teilmessung seine Tests."""

    def test_jedes_modul_in_einem_bereich(self):
        module = plattformmodule()
        self.assertIn("plattformen/messlauf.py", module)
        self.assertEqual(ohne_bereich(karte(), module), [], "Plattformmodule ohne Bereich in model/testkarte.yaml")

    def test_modul_ohne_bereich_macht_den_test_rot(self):
        """Negativfall: Fehlt ein Modul in der Karte, schlägt test_jedes_modul_in_einem_bereich fehl und nennt es. Querschnitt und tests zählen nicht."""
        daten = karte()
        for bereich in daten["bereiche"]:
            bereich["module"] = [m for m in bereich["module"] if m != "plattformen/k2.py"]
        daten["bereiche"][0]["tests"].append("plattformen/k2.py")
        daten["querschnitt"]["statisch"].append("plattformen/k2.py")
        with mock.patch(f"{__name__}.karte", return_value=daten):
            with self.assertRaisesRegex(AssertionError, r"plattformen/k2\.py"):
                self.test_jedes_modul_in_einem_bereich()

    def test_neues_modul_ohne_eintrag_wird_gefunden(self):
        """Negativfall: Ein neues Modul, das kein Muster trifft, wird genannt."""
        neu = "plattformen/modul_ohne_eintrag.py"
        self.assertEqual(ohne_bereich(karte(), plattformmodule() + [neu]), [neu])

    def test_aenderung_an_aussen_waehlt_die_tests_im_bereich_freigabe(self):
        """S-686 k1 (b): Beide Dateien stehen im Bereich freigabe, und die Auswahl des Messplans für aussen.py enthält sie."""
        dateien = {"plattformen/tests/test_regeln_rechte_takt.py", "plattformen/tests/test_rollenschnitt_go_pruefung.py"}  # S-685: vorher _pruefung_0130, _rollenschnitt_0140
        freigabe = next(b for b in karte()["bereiche"] if b["id"] == "freigabe")
        self.assertIn("plattformen/aussen.py", freigabe["module"])
        self.assertLessEqual(dateien, set(freigabe["tests"]))
        self.assertLessEqual(dateien, messlauf.karte_auswahl(karte(), ["plattformen/aussen.py"]))

    def test_die_karte_gilt_nicht_fuer_bootstrap(self):
        """S-686 k1 (d), wie im Kopf der Karte festgehalten: Kein Bereich nennt etwas unter bootstrap/. Damit hat jedes Modul dort keinen Eintrag, und der
        Messplan misst bei seiner Änderung voll."""
        muster = [m for b in karte()["bereiche"] for feld in ("module", "tests") for m in b[feld]]
        self.assertEqual([m for m in muster if m.startswith("bootstrap/")], [])
        module = ["bootstrap/erzeugen.py", "bootstrap/spawn.py", "bootstrap/tests/bootstrap_hilfe.py"]
        self.assertEqual(ohne_bereich(karte(), module), module)


# S-685: die aufgelösten Versionsdateien. Je alte Datei: neue Datei, ihre Klassen (unverändert übernommen) und die Bereiche der Module, die sie prüft.
VERSIONSDATEIEN = {
    "test_dashboard_0150.py": ("test_dashboard_bei_dir.py", {"BeiDir", "Fortschritt", "Token", "Rueckgaben", "Tragfaehigkeit"}, {"betrieb"}),
    "test_korrektur_0150_abnahme.py": ("test_messakteur_abnahme.py", {
        "Hilfe", "MessakteurImEigenenSchritt", "SchrittRest", "SchrittNachEinarbeitung", "ZaehlungNurLautDaten", "MisstAussenRegel", "MisstAussen",
        "MessungMitEntscheidung", "ArbeitsbaumSymlink", "StufeAmAnfang"}, {"backlog"}),
    "test_korrektur_0150_betrieb.py": ("test_takt_meldungen_betrieb.py", {
        "BeiDirTakt", "OhneStufe", "TokenBerichtProjekt", "TagesblattStillstand", "NebenherMarken", "FreigabeKommentar"}, {"betrieb"}),
    "test_korrektur_0150_sicherheit.py": ("test_sicherheit_git_programme.py", {"GrepUndCatFile", "EchtesGit", "ConfigUndSchalter", "OhneFremdeKonfiguration"},
                                          {"sicherheit"}),
    "test_korrektur_0150_tore.py": ("test_tore_und_messungen.py", {
        "LaufHilfe", "Bequem", "MessungNachgeholt", "ToreAussen", "ToreFachreview", "ToreGo", "LauncherSchreibtGrund", "LauncherSchreibtErsatz", "TexteN2"},
                                    {"backlog"}),
    "test_nachpruefung_0130.py": ("test_objektdatenbank_einwand.py", {"Objektdatenbank", "EinwandBindet", "SchaerfenNurAngehaengt", "KorrekturBeimAbschluss"},
                                  {"werkstatt", "freigabe", "backlog", "planung"}),
    "test_nachpruefung_0140_r1.py": ("test_kern_identitaet.py", {
        "Reserviert", "BelegLauncher", "BelegLauncherEcht", "CliOhneMensch", "TaktAufGruendersWort", "GuardAbkuerzungen", "GuardFreigabe", "GoVorab", "Terminal",
        "ChatZeit", "WeitereWegeAufGruendersWort"}, {"organisation", "betrieb", "takt", "sicherheit", "planung", "freigabe"}),
    "test_nachpruefung_0140_r2.py": ("test_nachweis_detaildaten.py", {
        "Basis", "FassungEinsNachGrenze", "Korrektur", "Loeschen", "Retry", "VeraenderteTagesdatei", "Uhr"}, {"nachrichten", "betrieb", "takt", "freigabe"}),
    "test_nachpruefung_0140_r3.py": ("test_takt_go_pruefung.py", {
        "PaketGeaendert", "OSperreTeamLeer", "OSperreMitO", "Zwilling", "ModellGepinnt", "ModellNichtGepinnt", "RetryBehaeltModell", "WeckwegReparatur"},
                                     {"takt", "freigabe", "nachrichten"}),
    "test_nachpruefung_0140_r4.py": ("test_launcher_sitzung.py", {
        "Prozesse", "UpdateMitOffenerSitzung", "Sitzungsmarken", "StartVonHand", "PseudoTerminalImPrueflauf"}, {"betrieb", "freigabe", "takt", "pruefung"}),
    "test_pruefung_0130.py": ("test_regeln_rechte_takt.py", {
        "PaketAmBezug", "VeroeffentlichungUndFaltung", "SchaerfenOhneAufweichen", "PruefzelleNurVeto", "KorrekturImEntwurf", "VerwerfenBeendetGo",
        "MessungErstWennMessbar", "TaktMeldungen", "GoNebenbefunde", "NachplanenUnterVormerkung"}, {"pruefung", "freigabe"}),
    "test_rollenschnitt_0140.py": ("test_rollenschnitt_go_pruefung.py", {"GoPruefungImTakt", "Selbstpruefung", "Organisation", "MessungErstMessbar", "Texte"},
                                   {"sicherheit", "freigabe"}),
}
VERSION_IM_NAMEN = re.compile(r"_0\d{3}(?:_|\.py$)")  # 0.13.0 als 0130, 0.14.0 als 0140, 0.15.0 als 0150


def nach_version_benannt(namen):
    """Die Testdateien, deren Name eine Plattformversion trägt (`_0130`, `_0140_r1`, `_0150_tore`). Ziel- und Storykennungen (z19, s489, k10) sind keine."""
    return sorted(n for n in namen if n.startswith("test_") and n.endswith(".py") and VERSION_IM_NAMEN.search(n))


def importierte_module(datei):
    namen = set()
    for knoten in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
        if isinstance(knoten, ast.Import):
            namen |= {a.name for a in knoten.names}
        elif isinstance(knoten, ast.ImportFrom) and knoten.module:
            namen.add(knoten.module)
    return namen


class Versionsdateien(unittest.TestCase):
    """S-685: Die nach Version benannten Testdateien sind nach Modul einsortiert; der Querschnitt nachpruefungen ist erst danach gestrichen."""

    def test_s685_a_keine_testdatei_traegt_eine_version_im_namen(self):
        self.assertEqual(nach_version_benannt(p.name for p in TESTS.glob("test_*.py")), [])

    def test_s685_a_negativ_versionsname_wird_erkannt(self):
        """Negativfall: jede alte Datei wird erkannt, Dateien mit Ziel- oder Storykennung nicht."""
        self.assertEqual(nach_version_benannt(VERSIONSDATEIEN), sorted(VERSIONSDATEIEN))
        self.assertEqual(nach_version_benannt(["test_zielkette_z19.py", "test_s489_plan_an_stand.py", "test_k10.py", "test_c_k14_eskalation.py",
                                               "test_b_k2_neuschnitt.py", "test_dashboard_bei_dir.py"]), [])

    def test_s685_a_neue_datei_je_alte_mit_herkunft_und_klassen(self):
        """Je alte Datei genau eine neue mit Modulnamen; im Kopf steht die Herkunft als Kommentar, die Klassen sind dieselben."""
        neue = [neu for neu, _, _ in VERSIONSDATEIEN.values()]
        self.assertEqual(len(set(neue)), len(VERSIONSDATEIEN))
        for alt, (neu, klassen, _) in VERSIONSDATEIEN.items():
            with self.subTest(alt=alt):
                text = (TESTS / neu).read_text(encoding="utf-8")
                kopf = [z for z in text.splitlines()[:5] if z.startswith("#")]
                self.assertTrue(any(z.startswith(f"# Herkunft: {alt} ") for z in kopf), kopf)
                self.assertEqual({k.name for k in ast.parse(text).body if isinstance(k, ast.ClassDef)}, klassen)

    def test_s685_b_jede_testklasse_hat_tests_und_keine_ist_neu_uebersprungen(self):
        """Keine Klasse ohne Testmethode außer den Hilfen der alten Dateien; übersprungen wird nur, was schon die alte Datei übersprang (zwei Stellen)."""
        hilfen = {"Hilfe", "LaufHilfe", "Bequem", "Basis", "Prozesse"}
        uebersprungen = {}
        for neu, klassen, _ in VERSIONSDATEIEN.values():
            baum = ast.parse((TESTS / neu).read_text(encoding="utf-8"))
            for klasse in (k for k in baum.body if isinstance(k, ast.ClassDef)):
                methoden = [f.name for f in klasse.body if isinstance(f, ast.FunctionDef) and f.name.startswith("test_")]
                with self.subTest(datei=neu, klasse=klasse.name):
                    self.assertEqual(bool(methoden), klasse.name not in hilfen)
            for knoten in ast.walk(baum):
                if isinstance(knoten, ast.Attribute) and knoten.attr in ("skip", "skipIf", "skipUnless", "skipTest"):
                    uebersprungen[neu] = uebersprungen.get(neu, 0) + 1
        self.assertEqual(uebersprungen, {"test_takt_go_pruefung.py": 1, "test_launcher_sitzung.py": 3})

    def test_s685_a_kein_testmodul_importiert_eine_alte_datei(self):
        """Wer aus einer Versionsdatei importierte, importiert jetzt aus der neuen Datei oder aus `aufrufe.py`; AUFRUFE steht in keiner Testdatei mehr."""
        alte = {n[:-3] for n in VERSIONSDATEIEN}
        for datei in sorted(TESTS.glob("*.py")):
            with self.subTest(datei=datei.name):
                self.assertEqual(importierte_module(datei) & alte, set())
        import aufrufe
        self.assertIn("eingriff.melden", aufrufe.AUFRUFE)
        self.assertEqual(aufrufe._handlungen(), set(aufrufe.AUFRUFE))
        definiert = [p.name for p in TESTS.glob("test_*.py")
                     if any(isinstance(k, ast.Assign) and any(getattr(z, "id", "") == "AUFRUFE" for z in k.targets) for k in ast.parse(p.read_text(encoding="utf-8")).body)]
        self.assertEqual(definiert, [])

    def test_s685_c_jede_neue_datei_steht_in_den_bereichen_ihrer_module(self):
        bereiche = {b["id"]: set(b["tests"]) for b in karte()["bereiche"]}
        for alt, (neu, _, soll) in VERSIONSDATEIEN.items():
            with self.subTest(neu=neu):
                ist = {bid for bid, tests in bereiche.items() if f"plattformen/tests/{neu}" in tests}
                self.assertEqual(ist, soll)
                self.assertFalse(any(alt in m for tests in bereiche.values() for m in tests), alt)

    def test_s685_c_querschnitt_ohne_nachpruefungen_und_ohne_alte_muster(self):
        quer = karte()["querschnitt"]
        self.assertNotIn("nachpruefungen", quer)
        self.assertEqual([m for liste in quer.values() for m in liste if "nachpruefung" in m], [])

    def test_s685_d_suiten_pfade_ohne_alte_dateien_und_zeitlimits_wie_vorher(self):
        """`suiten_pfade` nennt keine alte Datei; jede genannte Datei gibt es. Die Zeitlimits der Pflicht-Suiten sind die von vor der Story."""
        daten = yaml.safe_load(PLATFORMS.read_text(encoding="utf-8"))
        org = next(z for z in daten["produkt_pruefungen"] if z["produkt"] == "organisation")
        for suite, muster in org["suiten_pfade"].items():
            for m in muster:
                with self.subTest(suite=suite, muster=m):
                    self.assertFalse(any(alt in m for alt in VERSIONSDATEIEN))
                    self.assertTrue(treffer(m), m)
        limits = {p["id"]: p["zeitlimit_s"] for p in daten["pruefungen"] if p["id"] in org["vor_zustimmung"]}
        self.assertEqual(limits, {"org-modell": 300, "org-plattform": 3600, "org-plattform-2": 3600, "org-bootstrap": 3600})

    # Nachbesserung nach der blinden Prüfung (Befund der Prüfung S-685).

    def test_s685_befund_nbsp_fall_wieder_im_test(self):
        """Befunde 1 und 4: Im Fall „Ladezeit unter 200<NBSP>000“ steht wieder das geschützte Leerzeichen U+00A0 wie in der alten Datei, nicht das normale
        Leerzeichen. Nur so prüft der Subtest, dass `backlog._antrag_art` Nicht-ASCII-Leerraum als Leerraum liest."""
        texte = konstanten(methode(TESTS / "test_objektdatenbank_einwand.py", "SchaerfenNurAngehaengt", "test_n3_verneinung_bedingung_toleranz_und_fortsetzung"))
        self.assertIn("Ladezeit unter 200\xa0000", texte)
        self.assertNotIn("Ladezeit unter 200 000", texte)

    def pruefe_s685_befund_eintrag_077_nennt_rumpfaenderung_und_prueflauf(self):
        """Befunde 3, 5 und 7: Eintrag 077 nennt die Rumpfänderung im Sandbox-Test (`lesbar=`) in der Tabelle der Dateien und als geänderte Testerwartung
        und nennt die Änderung an `plattformen/prueflauf.py`. Vorher stand dort „keine“."""
        text = (REPO / "decisions" / "2026-12-02-077-s685-versionsdateien-nach-modul.md").read_text(encoding="utf-8")
        zeilen = text.splitlines()
        r4 = next(z for z in zeilen if z.startswith("| `test_nachpruefung_0140_r4.py` |"))
        self.assertFalse(r4.rstrip().endswith("| keine |"), r4)
        self.assertIn("lesbar=", r4)
        erwartung = [z for z in zeilen if z.startswith("| `test_launcher_sitzung.py`, "
                                                          "`PseudoTerminalImPrueflauf.test_in_der_sandbox_kein_pseudo_terminal_und_kein_fremdes_terminal` |")]
        self.assertEqual(len(erwartung), 1, "geänderte Testerwartung des Sandbox-Tests fehlt in 077")
        self.assertIn("sys.base_prefix", erwartung[0])
        self.assertIn("plattformen/prueflauf.py", text)

    def test_s685_befund_kopf_von_test_launcher_sitzung_nennt_die_ausnahme(self):
        """Befund 7: Der Kopf sagt nicht mehr „unverändert übernommen“, sondern nennt die eine Rumpfänderung; der Rumpf ruft `in_sandbox` mit `lesbar=`."""
        datei = TESTS / "test_launcher_sitzung.py"
        kopf = [z for z in datei.read_text(encoding="utf-8").splitlines()[:5] if z.startswith("#")]
        self.assertFalse(any("unverändert übernommen" in z for z in kopf), kopf)
        self.assertTrue(any("test_in_der_sandbox_kein_pseudo_terminal_und_kein_fremdes_terminal" in z and "lesbar=" in z for z in kopf), kopf)
        rumpf = methode(datei, "PseudoTerminalImPrueflauf", "test_in_der_sandbox_kein_pseudo_terminal_und_kein_fremdes_terminal")
        aufrufe_in_sandbox = [k for k in ast.walk(rumpf) if isinstance(k, ast.Call) and getattr(k.func, "attr", "") == "in_sandbox"]
        self.assertEqual([[w.arg for w in k.keywords] for k in aufrufe_in_sandbox], [["lesbar"]])

    def test_s685_befund_checked_by_nennt_die_neuen_dateien(self):
        """Befunde 2 und 6: Die Kommentare „Checked by“ an den gemeldeten Stellen nennen die neue Datei statt der gelöschten, und der Hinweis in `cli.py`
        nennt `tests/aufrufe.py` als Ort von `AUFRUFE`. Geprüft wird je Stelle der Testname vor der Klasse in Klammern."""
        alte = {n[:-3] for n in VERSIONSDATEIEN}
        stellen = {"cli.py": ["CliOhneMensch"], "kern.py": ["Reserviert", "BelegLauncher", "Terminal"], "guard.py": ["GuardAbkuerzungen", "GuardFreigabe"],
                   "dauerauftrag.py": ["ChatZeit"]}
        for modul, klassen in stellen.items():
            text = (PLATTFORMEN_ORDNER / modul).read_text(encoding="utf-8")
            for klasse in klassen:
                with self.subTest(modul=modul, klasse=klasse):
                    genannt = set(re.findall(rf"(test_[a-z0-9_]+)(?=(?:\.py)? \({klasse}\b)", text))
                    self.assertIn("test_kern_identitaet", genannt)
                    self.assertEqual(genannt & alte, set())
        self.assertIn("tests/aufrufe.py", (PLATTFORMEN_ORDNER / "cli.py").read_text(encoding="utf-8"))
        quelle = (PLATTFORMEN_ORDNER / "prueflauf.py").read_text(encoding="utf-8")
        profil = ast.get_source_segment(quelle, next(f for f in ast.parse(quelle).body if isinstance(f, ast.FunctionDef) and f.name == "profil"))
        self.assertIn("tests/test_launcher_sitzung.py", profil)
        self.assertFalse(any(alt in profil for alt in alte))

    def test_s685_befund_model_readme_nennt_drei_schluessel_des_querschnitts(self):
        """Befund 6: `model/README.md` beschreibt den Querschnitt der Testkarte mit den drei übrigen Schlüsseln, nicht mehr mit `nachpruefungen`."""
        text = (REPO / "model" / "README.md").read_text(encoding="utf-8")
        self.assertIn("`querschnitt` (`linter`, `wege_matrix`, `statisch`", text)
        self.assertNotIn("`linter`, `nachpruefungen`", text)

    # Zweite Nachbesserung (Befund der Prüfung S-685, Befund 1): restliche Verweise auf die gelöschten Dateien und den gestrichenen Schlüssel.

    def test_s685_befund_kein_verweis_auf_alte_dateien_in_code_modell_und_linter(self):
        """Befund 1: In Code, Tests, Modell und Linter nennt keine Zeile mehr eine der zwölf gelöschten Dateien oder den Schlüssel `nachpruefungen`.
        Ausgenommen sind nur diese Datei (sie prüft das Fehlen der alten Namen), der Herkunftskopf der neuen Dateien (`# Herkunft: <alt>` und die
        Kommentarzeilen direkt darunter) und je gesperrter Regeldatei genau die Namen in `GESPERRTE_VERWEISE` (Änderung nur durch den Gründer).
        Geschichte (CHANGELOG, decisions/, internes Dokument, Messdaten) liegt außerhalb der gelesenen Ordner."""
        self.assertEqual(alte_verweise(verweisdateien()), [])

    # Dritte Nachbesserung (Befund der Prüfung S-685, Befund 1): die gesperrte Regeldatei bleibt unverändert und ist nur mit ihrem einen alten Namen ausgenommen.

    def test_s685_befund_gesperrte_regeldatei_nur_mit_ihrem_alten_namen_ausgenommen(self):
        """Befund 1: `model/policies/unumstoesslich.yaml` ist gesperrt (Blob-ID in `test_vollmacht.REGELDATEIEN`) und nennt im Kommentar zu X6 weiter
        `test_rollenschnitt_0140`. Ausgenommen ist genau dieser Name in genau dieser Datei: Ein anderer alter Name oder der Schlüssel `nachpruefungen` in
        derselben Datei, auch in derselben Zeile, bleibt ein Fund, ebenso derselbe Name in jeder anderen Datei. Die Datei wird weiter gelesen."""
        pfad = "model/policies/unumstoesslich.yaml"
        self.assertEqual(GESPERRTE_VERWEISE, {pfad: frozenset({"test_rollenschnitt_0140"})})
        baum = ast.parse((TESTS / "test_vollmacht.py").read_text(encoding="utf-8"))
        regeldateien = next(k.value for k in baum.body if isinstance(k, ast.Assign) and any(getattr(z, "id", "") == "REGELDATEIEN" for z in k.targets))
        self.assertIn(pfad, [s.value for s in regeldateien.keys])
        dateien = [
            (pfad, "  # (plattformen/aussen.py: go_gilt; test_rollenschnitt_0140). Ein Befund\n  # siehe test_nachpruefung_0130\nnachpruefungen: []\n"
                   "  # test_rollenschnitt_0140 und test_pruefung_0130\n"),
            ("model/policies/unvereinbarkeiten.yaml", "# test_rollenschnitt_0140\n"),
            ("plattformen/aussen.py", "x = 1  # test_rollenschnitt_0140\n"),
        ]
        self.assertEqual(alte_verweise(dateien), [(pfad, 2), (pfad, 3), (pfad, 4), ("model/policies/unvereinbarkeiten.yaml", 1), ("plattformen/aussen.py", 1)])
        echt = dict(verweisdateien())
        self.assertIn(pfad, echt)
        self.assertEqual(alte_verweise([(pfad, echt[pfad])]), [])

    def test_s685_befund_negativ_alter_verweis_wird_gefunden(self):
        """Negativfall: Ein alter Dateiname in einem Kommentar oder Docstring und der gestrichene Schlüssel werden gefunden, auch unter dem Herkunftskopf;
        der Herkunftskopf selbst nicht."""
        kopf = "# Herkunft: plattformen/tests/test_nachpruefung_0140_r2.py (S-685).\n# Hilfe aus test_korrektur_0150_tore (vorher).\n"
        dateien = [
            ("plattformen/a.py", "x = 1  # Checked by: tests/test_nachpruefung_0140_r4.py (StartVonHand)\n"),
            ("plattformen/tests/test_b.py", kopf + '"""Prüft test_rollenschnitt_0140."""\n'),
            ("model/c.yaml", "querschnitt:\n  nachpruefungen: [x]\n"),
            ("plattformen/tests/test_d.py", kopf + "import os\n"),
        ]
        self.assertEqual(alte_verweise(dateien), [("plattformen/a.py", 1), ("plattformen/tests/test_b.py", 3), ("model/c.yaml", 2)])
        self.assertTrue(any(p == "plattformen/kern.py" for p, _ in verweisdateien()))
        self.assertTrue(any(p == "model/testkarte.yaml" for p, _ in verweisdateien()))
        self.assertTrue(any(p == "operator/uebergabe/linter/lint_model.py" for p, _ in verweisdateien()))
        self.assertFalse(any(p == "plattformen/tests/test_testkarte.py" for p, _ in verweisdateien()))


def methode(datei, klasse, name):
    """Der Syntaxbaum der Methode `klasse.name` in `datei`."""
    baum = ast.parse(datei.read_text(encoding="utf-8"))
    knoten = next(k for k in baum.body if isinstance(k, ast.ClassDef) and k.name == klasse)
    return next(f for f in knoten.body if isinstance(f, ast.FunctionDef) and f.name == name)


def konstanten(knoten):
    """Alle Zeichenketten im Syntaxbaum, genau wie Python sie liest (Escapes aufgelöst)."""
    return {k.value for k in ast.walk(knoten) if isinstance(k, ast.Constant) and isinstance(k.value, str)}


# Befund 1 der zweiten Nachbesserung: die Namen der gelöschten Dateien (ohne .py) und der gestrichene Schlüssel des Querschnitts.
ALTE_NAMEN = tuple(sorted(n[:-3] for n in VERSIONSDATEIEN)) + ("nachpruefungen",)
VERWEIS_MUSTER = ("plattformen/*.py", "plattformen/tests/*.py", "model/**/*.yaml", "model/**/*.md", "operator/uebergabe/linter/*.py",
                  "bootstrap/*.py", "bootstrap/tests/*.py")
# Gesperrte Regeldateien mit einem veralteten Namen, je Datei genau die ausgenommenen Namen. model/policies/unumstoesslich.yaml ist unumstößlich und gegen
# jede Änderung gesperrt (test_vollmacht.Unveraendert.test_regeldateien_wie_vor_der_story, Blob-ID vom Merge-Base); ändern darf sie nur der Gründer. Ihr
# Kommentar zu X6 nennt noch test_rollenschnitt_0140 (heute test_rollenschnitt_go_pruefung). Die Korrektur ist offen auf der OPL, beim Gründer. Ändert er die
# Datei, entfällt der Eintrag hier mit derselben Story, die REGELDATEIEN nachzieht.
GESPERRTE_VERWEISE = {"model/policies/unumstoesslich.yaml": frozenset({"test_rollenschnitt_0140"})}


def verweisdateien():
    """(Repo-Pfad, Text) je Datei in Code, Tests, Modell, Linter und Bootstrap, ohne diese Datei. Statisch, nichts läuft."""
    eigene = Path(__file__).resolve()
    pfade = sorted({p for m in VERWEIS_MUSTER for p in REPO.glob(m) if p.is_file() and p.resolve() != eigene})
    return [(p.relative_to(REPO).as_posix(), p.read_text(encoding="utf-8")) for p in pfade]


def alte_verweise(dateien):
    """(Pfad, Zeile) jeder Zeile, die einen alten Namen nennt. Ausgenommen sind der Herkunftskopf (beginnt eine Datei mit `# Herkunft:`, zählen die
    Kommentarzeilen bis zur ersten Zeile ohne `#` nicht) und in einer gesperrten Regeldatei genau ihre Namen aus `GESPERRTE_VERWEISE`."""
    funde = []
    for pfad, text in dateien:
        zeilen = text.splitlines()
        kopf = 0
        if zeilen and zeilen[0].startswith("# Herkunft:"):
            while kopf < len(zeilen) and zeilen[kopf].startswith("#"):
                kopf += 1
        gesperrt = GESPERRTE_VERWEISE.get(pfad, frozenset())
        funde += [(pfad, nr) for nr, z in enumerate(zeilen, 1) if nr > kopf and any(n in z for n in ALTE_NAMEN if n not in gesperrt)]
    return funde


class Testbasis(unittest.TestCase):
    def suiten_aus_platforms(self):
        daten = yaml.safe_load(PLATFORMS.read_text(encoding="utf-8"))
        return {p["id"]: p for p in daten["pruefungen"] if "unittest" in p["befehl"] and "plattformen/tests" in p["befehl"]}

    def test_suiten_gleich_platforms_yaml(self):
        """Die Suiten der Testkarte sind gleich den unittest-Suiten über plattformen/tests in platforms.yaml; jede Suite bleibt unter dem festen Zeitlimit."""
        basis = karte()["testbasis"]
        suiten = self.suiten_aus_platforms()
        self.assertEqual(set(basis["suiten"]), set(suiten))
        self.assertEqual(basis["zeitlimit_max_s"], 3600)
        for name, pruefung in suiten.items():
            self.assertLessEqual(pruefung["zeitlimit_s"], basis["zeitlimit_max_s"], name)

    def test_vor_zustimmung_und_befehle_gleich_platforms_yaml(self):
        """N-10: Alle Suiten vor der Zustimmung und ihre Befehle stehen fest und sind gleich platforms.yaml; die unittest-Suiten gehören dazu."""
        basis = karte()["testbasis"]
        daten = yaml.safe_load(PLATFORMS.read_text(encoding="utf-8"))
        org = next(z for z in daten["produkt_pruefungen"] if z["produkt"] == "organisation")
        pruefungen = {p["id"]: p for p in daten["pruefungen"]}
        self.assertEqual(basis["vor_zustimmung"], org["vor_zustimmung"])
        self.assertLessEqual(set(basis["suiten"]), set(basis["vor_zustimmung"]))
        self.assertEqual(basis["befehle"], {name: pruefungen[name]["befehl"] for name in basis["vor_zustimmung"]})

    def test_jede_testdatei_in_genau_einer_suite(self):
        """Die Muster der festen Befehle decken jede plattformen/tests/test_*.py genau einmal ab."""
        basis = karte()["testbasis"]
        muster = {name: basis["befehle"][name][basis["befehle"][name].index("-p") + 1] for name in basis["suiten"]}
        for datei in sorted(p.name for p in TESTS.glob("test_*.py")):
            with self.subTest(datei=datei):
                self.assertEqual(len([n for n, m in muster.items() if fnmatch.fnmatchcase(datei, m)]), 1)

    def test_pyyaml_fehlt_ist_rot_nicht_uebersprungen(self):
        """Ohne PyYAML laden die Tests der Suiten nicht: ImportError statt SkipTest."""
        import test_suiten_pfade
        with mock.patch.dict(sys.modules, {"yaml": None}):
            with self.assertRaises(ImportError):
                test_suiten_pfade.laden()
        self.assertNotIn("SkipTest", open(TESTS / "test_suiten_pfade.py", encoding="utf-8").read())


class TestbasisLinter(unittest.TestCase):
    """N-10, Negativtests zu LR29: Jede Abweichung zwischen Testbasis, platforms.yaml und Testdateien macht den Linter rot. Auf einer Kopie, nie auf dem Repo."""

    def lauf(self, karte_aendern=None, platforms_aendern=None, neue_datei=None):
        """Gibt (Befunde LR29, Exit-Code) des Linters auf der geänderten Kopie zurück."""
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            ohne_cache = shutil.ignore_patterns("__pycache__")
            for teil in ("model", "playbooks", "plattformen/tests", "operator/uebergabe/linter"):
                shutil.copytree(REPO / teil, wurzel / teil, ignore=ohne_cache)
            for modul in PLATTFORMEN_ORDNER.glob("*.py"):
                shutil.copy(modul, wurzel / "plattformen" / modul.name)
            for name, aendern in (("testkarte.yaml", karte_aendern), ("platforms.yaml", platforms_aendern)):
                if aendern:
                    pfad = wurzel / "model" / name
                    daten = yaml.safe_load(pfad.read_text(encoding="utf-8"))
                    aendern(daten)
                    pfad.write_text(yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8")
            if neue_datei:
                (wurzel / "plattformen" / "tests" / neue_datei).write_text("", encoding="utf-8")
            fertig = linter(wurzel)
        return [z for z in fertig.stdout.splitlines() if z.startswith("LR29:")], fertig.returncode

    def assert_befund(self, ergebnis, text):
        befunde, code = ergebnis
        self.assertEqual(code, 1, befunde)
        self.assertTrue(any(text in z for z in befunde), befunde)

    def test_unveraendert_ohne_befund(self):
        befunde, _ = self.lauf()
        self.assertEqual(befunde, [])

    def test_abweichung_der_testkarte_ist_ein_befund(self):
        faelle = {
            "Suite fehlt": (lambda k: k["testbasis"]["suiten"].remove("org-plattform-2"), "testbasis.suiten ['org-plattform'] ist ungleich"),
            "Suite vor Zustimmung fehlt": (lambda k: k["testbasis"]["vor_zustimmung"].remove("org-bootstrap"), "testbasis.vor_zustimmung"),
            "vor_zustimmung fehlt": (lambda k: k["testbasis"].pop("vor_zustimmung"), "testbasis.vor_zustimmung fehlt"),
            "befehle fehlt": (lambda k: k["testbasis"].pop("befehle"), "testbasis.befehle fehlt"),
            "ein Befehl fehlt": (lambda k: k["testbasis"]["befehle"].pop("org-modell"), "testbasis.befehle nennt"),
        }
        for name, (aendern, text) in faelle.items():
            with self.subTest(fall=name):
                self.assert_befund(self.lauf(karte_aendern=aendern), text)

    def test_abweichung_in_platforms_yaml_ist_ein_befund(self):
        def pruefung(daten, name):
            return next(p for p in daten["pruefungen"] if p["id"] == name)

        def organisation(daten):
            return next(z for z in daten["produkt_pruefungen"] if z["produkt"] == "organisation")

        faelle = {
            "Befehl geändert": (lambda d: pruefung(d, "org-bootstrap")["befehl"].append("-f"), "befehle org-bootstrap ist ungleich"),
            "neue Suite über plattformen/tests": (lambda d: d["pruefungen"].append({**pruefung(d, "org-plattform"), "id": "org-plattform-3"}),
                                                   "ist ungleich den unittest-Suiten"),
            "vor_zustimmung gekürzt": (lambda d: organisation(d)["vor_zustimmung"].remove("org-plattform-2"), "testbasis.vor_zustimmung"),
        }
        for name, (aendern, text) in faelle.items():
            with self.subTest(fall=name):
                self.assert_befund(self.lauf(platforms_aendern=aendern), text)

    def test_testdatei_in_keiner_oder_zwei_suiten_ist_ein_befund(self):
        """Ziffer nach test_ passt in keines der Muster [a-j] und [k-z]; ein Muster test_*.py trifft jede Datei der ersten Suite doppelt."""
        self.assert_befund(self.lauf(neue_datei="test_9_ohne_suite.py"), "test_9_ohne_suite.py: in 0 Suiten")

        def doppelt(daten):
            befehl = next(p for p in daten["pruefungen"] if p["id"] == "org-plattform-2")["befehl"]
            befehl[befehl.index("-p") + 1] = "test_*.py"

        self.assert_befund(self.lauf(platforms_aendern=doppelt), "test_backlog.py: in 2 Suiten")


class TestbasisPlattform(unittest.TestCase):
    """N-10: Die Prüfung der Plattform (`zustimmung.abweichungen_der_testbasis`) auf den echten Dateien des Repos, je Fall einzeln verfälscht."""

    def abweichungen(self, karte_aendern=None, platforms_aendern=None, neue_datei=None):
        basis, platforms = karte(), yaml.safe_load(PLATFORMS.read_text(encoding="utf-8"))
        if karte_aendern:
            karte_aendern(basis)
        if platforms_aendern:
            platforms_aendern(platforms)
        namen = [p.name for p in TESTS.glob("test_*.py")] + ([neue_datei] if neue_datei else [])
        return zustimmung.abweichungen_der_testbasis(basis, platforms, namen)

    def assert_abweichung(self, funde, text):
        self.assertTrue(any(text in z for z in funde), funde)

    def test_das_repo_hat_keine_abweichung(self):
        self.assertEqual(self.abweichungen(), [])

    def test_der_leser_der_plattform_liest_die_echten_dateien_gleich(self):
        texte = [p.read_text(encoding="utf-8") for p in (KARTE, PLATFORMS)]
        with tempfile.TemporaryDirectory() as firma, mock.patch.dict(os.environ, {"COASE_HOME": firma}):  # ohne .venv: der eigene Interpreter
            self.assertEqual(zustimmung._yaml_lesen(texte), [yaml.safe_load(x) for x in texte])

    def test_jede_abweichung_der_testkarte_wird_gefunden(self):
        faelle = {
            "testbasis fehlt": (lambda k: k.pop("testbasis"), "testbasis fehlt"),
            "Suite fehlt": (lambda k: k["testbasis"]["suiten"].remove("org-plattform-2"), "ist ungleich den unittest-Suiten"),
            "Suite vor Zustimmung fehlt": (lambda k: k["testbasis"]["vor_zustimmung"].remove("org-bootstrap"), "testbasis.vor_zustimmung"),
            "befehle fehlt": (lambda k: k["testbasis"].pop("befehle"), "hat die falsche Form"),
            "ein Befehl fehlt": (lambda k: k["testbasis"]["befehle"].pop("org-modell"), "befehle nennt nicht genau"),
            "Zeitlimit der Basis": (lambda k: k["testbasis"].update(zeitlimit_max_s=7200), "zeitlimit_max_s ist nicht 3600"),
        }
        for name, (aendern, text) in faelle.items():
            with self.subTest(fall=name):
                self.assert_abweichung(self.abweichungen(karte_aendern=aendern), text)

    def test_jede_abweichung_in_platforms_yaml_wird_gefunden(self):
        def pruefung(daten, name):
            return next(p for p in daten["pruefungen"] if p["id"] == name)

        def organisation(daten):
            return next(z for z in daten["produkt_pruefungen"] if z["produkt"] == "organisation")

        faelle = {
            "Befehl geändert": (lambda d: pruefung(d, "org-bootstrap")["befehl"].append("-f"), "befehle org-bootstrap ist ungleich"),
            "neue Suite": (lambda d: d["pruefungen"].append({**pruefung(d, "org-plattform"), "id": "org-plattform-3"}), "ist ungleich den unittest-Suiten"),
            "doppelte Prüfung": (lambda d: d["pruefungen"].append(dict(pruefung(d, "org-modell"))), "steht doppelt"),
            "vor_zustimmung gekürzt": (lambda d: organisation(d)["vor_zustimmung"].remove("org-plattform-2"), "testbasis.vor_zustimmung"),
            "zweite Zeile organisation": (lambda d: d["produkt_pruefungen"].append({"produkt": "organisation", "vor_zustimmung": ["unbekannt"]}),
                                          "testbasis.vor_zustimmung"),
            "Zeitlimit über 3600": (lambda d: pruefung(d, "org-modell").update(zeitlimit_s=3601), "zeitlimit_s über 3600"),
        }
        for name, (aendern, text) in faelle.items():
            with self.subTest(fall=name):
                self.assert_abweichung(self.abweichungen(platforms_aendern=aendern), text)

    def test_testdatei_in_keiner_suite_wird_gefunden(self):
        self.assert_abweichung(self.abweichungen(neue_datei="test_9_ohne_suite.py"), "test_9_ohne_suite.py: in 0 Suiten")


SUITE = ["python3", "-m", "unittest", "discover", "-s", "plattformen/tests"]
KLEINE_KARTE = {"testbasis": {"suiten": ["suite"], "zeitlimit_max_s": 3600, "vor_zustimmung": ["suite"], "befehle": {"suite": SUITE}}}
KLEINE_PLATFORMS = {"pruefungen": [{"id": "suite", "befehl": SUITE, "zeitlimit_s": 60}],
                    "produkt_pruefungen": [{"produkt": "organisation", "vor_zustimmung": ["suite"]}]}


def als_dateien(karte_=KLEINE_KARTE, platforms=KLEINE_PLATFORMS):
    return {"model/testkarte.yaml": yaml.safe_dump(karte_), "model/platforms.yaml": yaml.safe_dump(platforms)}


class TestbasisZustimmen(ZustimmungTest):
    """N-10: `zustimmen` verweigert eine Version mit abweichender Testbasis, bevor ein Suitenlauf angefordert wird. `tests_ausstehend` heißt: Die Testbasis
    hat bestanden."""

    def assert_verweigert(self, dateien, text):
        antwort = self.zustimmen(self.version(dateien, tests=None))
        self.nein(antwort, "testbasis_abweichung")
        self.assertTrue(any(text in z for z in antwort["daten"]["abweichungen"]), antwort["daten"])
        self.assertEqual(self.zeilen("zustimmungslaeufe"), [], "kein Suitenlauf angefordert")
        self.assertEqual(self.zeilen("zustimmungen"), [])

    def test_gleiche_testbasis_geht_weiter(self):
        self.nein(self.zustimmen(self.version(als_dateien(), tests=None)), "tests_ausstehend")

    def test_abweichender_befehl_wird_verweigert(self):
        platforms = {**KLEINE_PLATFORMS, "pruefungen": [{"id": "suite", "befehl": SUITE + ["-f"], "zeitlimit_s": 60}]}
        self.assert_verweigert(als_dateien(platforms=platforms), "befehle suite ist ungleich")

    def test_testdatei_ausserhalb_der_suiten_wird_verweigert(self):
        befehl = SUITE + ["-p", "test_a*.py"]
        karte_ = {"testbasis": {**KLEINE_KARTE["testbasis"], "befehle": {"suite": befehl}}}
        platforms = {**KLEINE_PLATFORMS, "pruefungen": [{"id": "suite", "befehl": befehl, "zeitlimit_s": 60}]}
        self.assert_verweigert({**als_dateien(karte_, platforms), "plattformen/tests/test_neu.py": "x = 1\n"}, "test_neu.py: in 0 Suiten")

    def test_unlesbare_testkarte_wird_verweigert(self):
        self.assert_verweigert({**als_dateien(), "model/testkarte.yaml": "testbasis: [\n"}, "kein lesbares YAML")

    def test_ohne_pyyaml_verweigert(self):
        commit = self.version(als_dateien(), tests=None)
        with mock.patch.object(zustimmung, "YAML_LESER", "import sys\nsys.modules['yaml'] = None\n" + zustimmung.YAML_LESER):
            self.nein(self.zustimmen(commit), "pyyaml_fehlt")
        self.assertEqual(self.zeilen("zustimmungslaeufe"), [])

    def test_gescheiterter_leser_wird_verweigert(self):
        commit = self.version(als_dateien(), tests=None)
        with mock.patch.object(zustimmung, "YAML_LESER", "raise SystemExit(1)"):
            self.nein(self.zustimmen(commit), "yaml_leser_gescheitert")
        self.assertEqual(self.zeilen("zustimmungslaeufe"), [])

    def test_trotz_gruener_suiten_verweigert(self):
        commit = self.version(als_dateien(karte_={"bereiche": []}))
        self.nein(self.zustimmen(commit), "testbasis_abweichung")
        self.assertEqual(self.zeilen("zustimmungen"), [])


class TestbasisImGeruest(ZustimmungTest):
    """Hat das laufende Gerüst eine Testkarte, wird eine Version sie nicht durch Löschen los."""

    def setUp(self):
        with mock.patch.dict(test_zustimmung.GERUEST, als_dateien()):
            super().setUp()

    def test_version_ohne_testkarte_wird_verweigert(self):
        antwort = self.zustimmen(self.version({"model/testkarte.yaml": None}, tests=None))
        self.nein(antwort, "testbasis_abweichung")
        self.assertEqual(self.zeilen("zustimmungslaeufe"), [])


if __name__ == "__main__":
    unittest.main()
