"""S-476 (SV-23, M-3, M-5, Z36-k11): Messregeln, Widerruf einer Messung bei geändertem Commit, Abgleich des Registers k11-widerruf.
Je Teil Negativfälle; die Stände sind Fixtures. Der Diff gegen 0.18.0 läuft gegen `operator/werkzeuge/k11-basis.json`; solange die Datei fehlt, ist er
bewusst rot und Z36-k11 nicht erfüllt.
S-477 (M-6, M-7, k11-33, k11-Negativ): Reihenfolge und Ausgang der Messungen, Mindestliste der 33 Handlungen, Widerruf durch den Gründer, kein Agent widerruft
seinen Widerruf. `Mindestliste::test_k11_33_keine_handlung_ohne_widerrufstest` ist rot, solange eine der 33 Handlungen fehlt; das ist der Stand von k11-33."""
import copy
import datetime
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import yaml
import hilfe  # als Modul, wie die folgenden: Ihre Testklassen laufen so nicht ein zweites Mal
import test_ausfuehrbarkeit  # als Modul, wie test_vollmacht_zeilen
import test_infra_rueckgabe
import test_s691_kriterien_k6
import test_takt_wecken
import test_vollmacht_zeilen  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_zielmittelregel  # E1-c2: als Modul, wie die anderen
from test_architektweg import WegTest
from test_handlung_weg import architekt

import ausfuehrbarkeit
import backlog
import controlling
import dauerauftrag
import freigabe
import handlung_weg
import kern
import planpruefung
import planung
import takt
import vollmacht

REPO = Path(__file__).resolve().parents[2]
SKRIPT = REPO / "operator" / "werkzeuge" / "messregeln.py"
_spec = importlib.util.spec_from_file_location("messregeln_s476", SKRIPT)
mr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mr)

A, B, C = "tests/test_a.py::test_a", "tests/test_a.py::K::test_b", "tests/test_a.py::test_c"
LISTE = f"{A}\n{B} zeit\n{C}\n"
ARTEN = f"# Arten\n{A} neu\n{B} neu\n{C} regression\n"
BASIS, ENDE = "a" * 40, "b" * 40


def im_register(testfall, nr):
    """S-477: Genau ein Eintrag im Register k11-widerruf nennt `k11-33 Nr. <nr>`, und sein Widerrufstest ist dieser Test."""
    knoten = f"plattformen/tests/test_widerruf.py::{type(testfall).__name__}::{testfall._testMethodName}"
    eintraege = [e for e in mr._register(REPO)["eintraege"] if mr._NUMMER.findall(str(e.get("handlung") or "")) == [str(nr)]]
    testfall.assertEqual([mr._TEST.findall(e["widerruf"]) for e in eintraege], [[knoten]])


def junit(**inhalt):
    """Fälle a, b, c mit dem gegebenen Inhalt; None lässt den Fall weg."""
    orte = {"a": ("tests.test_a", "test_a"), "b": ("tests.test_a.K", "test_b"), "c": ("tests.test_a", "test_c")}
    faelle = []
    for name, (klasse, fall) in orte.items():
        inneres = inhalt.get(name, "")
        if inneres is not None:
            uhr = '<properties><property name="uhr" value="ja"/></properties>' if name == "b" else ""
            faelle.append(f'<testcase classname="{klasse}" name="{fall}">{uhr}{inneres}</testcase>')
    return ("<testsuites><testsuite>" + "".join(faelle) + "</testsuite></testsuites>").encode()


class Basiswert(unittest.TestCase):
    """M-3."""

    def wert(self, daten, liste=LISTE, arten=ARTEN, basis=BASIS, ende=ENDE):
        return mr.basiswert(liste, arten, daten, basis, ende)

    def nein(self, grund, **kw):
        with self.assertRaises(mr.MessregelFehler) as f:
            self.wert(junit(), **kw)
        self.assertEqual(str(f.exception), grund)

    def test_rot_und_nicht_vorhanden_zaehlen(self):
        w = self.wert(junit(a="<failure/>", b=None))
        self.assertEqual((w["rot_oder_nicht_vorhanden"], w["neu"], w["regression"], w["befunde"]), (2, 2, 1, []))
        self.assertEqual(w["text"], f"Pflichttests `neu` auf dem Commit {BASIS}: 2 von 2 rot oder nicht vorhanden")

    def test_negativ_neu_und_gruen_auf_der_basis_ist_befund_und_kein_beleg(self):
        w = self.wert(junit(b=None))
        self.assertEqual((w["belege"], w["befunde"]), ([B], [f"neu_gruen_auf_basis:{A}"]))

    def test_negativ_uebersprungen_und_xfail_sind_kein_beleg(self):
        w = self.wert(junit(a='<skipped type="pytest.skip"/>', b='<skipped type="pytest.xfail"/>'))
        self.assertEqual((w["belege"], w["befunde"]), ([], [f"neu_uebersprungen_auf_basis:{A}", f"neu_xfail_auf_basis:{B}"]))

    def test_regression_auf_der_basis_zaehlt_nicht(self):
        self.assertEqual(self.wert(junit(a=None, b=None, c="<failure/>"))["belege"], sorted([A, B]))

    def test_zwei_aufrufe_gleich(self):
        self.assertEqual(self.wert(junit()), self.wert(junit()))

    def test_negativ_pflichttest_ohne_art(self):
        self.nein(f"art_fehlt:{C}", arten=f"{A} neu\n{B} neu\n")

    def test_negativ_art_ungueltig_doppelt_fremd(self):
        self.nein(f"art_ungueltig:{A} alt", arten=f"{A} alt\n")
        self.nein(f"art_ungueltig:{A}", arten=f"{A}\n")
        self.nein(f"art_doppelt:{A}", arten=f"{A} neu\n{A} regression\n")
        self.nein("art_ohne_pflichttest:tests/x.py::test_x", arten=ARTEN + "tests/x.py::test_x neu\n")

    def test_negativ_commit_und_leere_liste(self):
        self.nein("basis_ist_endstand", basis=ENDE)
        self.nein("commit_ungueltig:HEAD", basis="HEAD")
        self.nein("liste_leer", liste="", arten="")

    def test_negativ_nicht_gelaufene_basismessung(self):
        for daten, grund in ((b"<testsuites/>", "junit_leer"), (junit(a=None, b=None, c=None), "junit_leer"),
                             (junit(a=None, b=None, c=None).replace(b"<testsuite>", b'<testsuite><testcase classname="x" name="test_x"/>'),
                              f"regression_fehlt_auf_basis:{C}"), (junit(c=None), f"regression_fehlt_auf_basis:{C}")):
            with self.subTest(grund=grund), self.assertRaises(mr.MessregelFehler) as f:
                self.wert(daten)
            self.assertEqual(str(f.exception), grund)


class MitRepo(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)
        self.repo = Path(self.ordner.name) / "repo"
        self.repo.mkdir()
        self.datei = Path(self.ordner.name) / "messungen.jsonl"
        self.git("init", "-q")
        self.eins = self.commit("eins")

    def git(self, *argumente):
        return subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                               "-c", "core.hooksPath=/dev/null", *argumente], capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, text):
        (self.repo / "a.txt").write_text(text, encoding="utf-8")
        self.git("add", "a.txt")
        self.git("commit", "-q", "-m", text)
        return self.git("rev-parse", "HEAD")

    def messen(self, kriterium="k1", daten=None):
        return mr.festhalten(self.datei, self.repo, kriterium, daten or junit(), LISTE)

    def nein(self, grund, aufruf, *argumente):
        with self.assertRaises(mr.MessregelFehler) as f:
            aufruf(*argumente)
        self.assertEqual(str(f.exception), grund)


class BasisCommit(MitRepo):
    """M-3: Der Basis-Commit kommt aus git und ist der der Marke org-v0.18.0."""

    def messen_basis(self):
        return mr.basiswert_messen(LISTE, ARTEN, junit(a="<failure/>", b=None), self.repo, self.ende)

    def setUp(self):
        super().setUp()
        self.ende = Path(self.ordner.name) / "ende"
        self.git("clone", "-q", str(self.repo), str(self.ende))
        subprocess.run(["git", "-C", str(self.ende), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                        "commit", "-q", "--allow-empty", "-m", "ende"], capture_output=True, check=True)

    def test_commits_aus_git(self):
        self.git("tag", mr.BASIS_MARKE)
        w = self.messen_basis()
        self.assertEqual((w["basis_commit"], w["endstand"]), (self.eins, mr.endstand(self.ende)))

    def test_negativ_marke_fehlt_oder_anderer_commit(self):
        self.nein("basis_marke_fehlt", self.messen_basis)
        self.git("tag", mr.BASIS_MARKE)
        self.commit("zwei")
        self.nein("basis_nicht_0180", self.messen_basis)

    def test_pflichttests_auf_der_basis_erlaubt_anderes_nicht(self):
        self.git("tag", mr.BASIS_MARKE)
        (self.repo / "tests").mkdir()
        (self.repo / "tests" / "test_a.py").write_text("", encoding="utf-8")
        self.assertEqual(self.messen_basis()["basis_commit"], self.eins)
        (self.repo / "conftest.py").write_text("", encoding="utf-8")
        self.nein("basis_geaendert", self.messen_basis)
        (self.repo / "conftest.py").unlink()
        (self.repo / "a.txt").write_text("offen", encoding="utf-8")
        self.nein("basis_geaendert", self.messen_basis)


class Widerruf(MitRepo):
    """M-5: Eine Messung gilt nur an ihrem Commit."""

    def test_messung_gilt_am_selben_commit(self):
        z = self.messen()
        self.assertEqual((z["id"], z["commit"], z["ergebnis"]), ("M-1", self.eins, "erfuellt"))
        self.assertEqual(mr.widerrufen(self.datei, self.repo), [])
        self.assertEqual(mr.gueltige(self.datei, self.repo), {"k1": z})

    def test_neuer_commit_widerruft(self):
        z = self.messen()
        zwei = self.commit("zwei")
        self.assertEqual(mr.gueltige(self.datei, self.repo), {})
        self.assertEqual(mr.lesen(self.datei), [z, {"art": "widerruf", "messung": "M-1", "grund": "commit_geaendert", "commit_alt": self.eins,
                                                   "commit_neu": zwei}])

    def test_geaenderter_commit_bei_gleichem_inhalt_widerruft(self):
        self.messen()
        self.git("commit", "-q", "--amend", "-m", "anders")
        self.assertEqual(mr.widerrufen(self.datei, self.repo), ["M-1"])

    def test_widerruf_schreibt_einmal(self):
        self.messen()
        self.commit("zwei")
        self.assertEqual(mr.widerrufen(self.datei, self.repo), ["M-1"])
        self.assertEqual(mr.widerrufen(self.datei, self.repo), [])
        self.assertEqual(len(mr.lesen(self.datei)), 2)

    def test_negativ_rueckkehr_zum_alten_commit_belebt_nichts(self):
        self.messen()
        self.commit("zwei")
        mr.widerrufen(self.datei, self.repo)
        self.git("reset", "-q", "--hard", self.eins)
        self.assertEqual(mr.gueltige(self.datei, self.repo), {})
        neu = self.messen()
        self.assertEqual((neu["id"], mr.gueltige(self.datei, self.repo)), ("M-2", {"k1": neu}))

    def test_neue_messung_widerruft_auch_die_der_anderen_kriterien(self):
        self.messen("k1")
        self.messen("k2")
        self.commit("zwei")
        neu = self.messen("k1", junit(c="<failure/>"))
        self.assertEqual(mr.gueltige(self.datei, self.repo), {"k1": neu})

    def test_juengste_messung_gilt_auch_rot(self):
        self.messen()
        rot = self.messen(daten=junit(a="<failure/>"))
        self.assertEqual(mr.gueltige(self.datei, self.repo), {"k1": rot})
        self.assertEqual(mr.endstand_pruefen(self.datei, self.repo, ["k1"]), ["nicht_erfuellt:k1"])

    def test_negativ_junit_eines_anderen_commits(self):
        self.messen()
        self.commit("zwei")
        self.nein("junit_von_anderem_commit", self.messen)
        self.assertEqual(mr.gueltige(self.datei, self.repo), {})

    def test_negativ_geaenderter_arbeitsbaum(self):
        (self.repo / "a.txt").write_text("offen", encoding="utf-8")
        self.nein("arbeitsbaum_geaendert", self.messen)
        self.nein("arbeitsbaum_geaendert", mr.gueltige, self.datei, self.repo)

    def test_negativ_unverfolgte_datei(self):
        self.messen()
        (self.repo / "conftest.py").write_text("", encoding="utf-8")
        self.nein("arbeitsbaum_geaendert", self.messen)
        self.nein("arbeitsbaum_geaendert", mr.gueltige, self.datei, self.repo)

    def test_grenze_nicht_festgehaltene_junit_eines_anderen_commits_wird_nicht_erkannt(self):
        """Offen bis S-532 (M-1-Rest): Die JUnit-XML nennt keinen Commit."""
        alt = junit(a="<!-- an eins erzeugt -->")
        zwei = self.commit("zwei")
        self.assertEqual(self.messen(daten=alt)["commit"], zwei)

    def test_negativ_kein_repo(self):
        self.nein("commit_unlesbar", mr.gueltige, self.datei, Path(self.ordner.name) / "fehlt")

    def test_negativ_kriterium_fehlt(self):
        self.nein("kriterium_fehlt", self.messen, "")

    def test_negativ_unlesbare_oder_fremde_zeile(self):
        z = self.messen()
        gut = self.datei.read_text(encoding="utf-8")
        ohne = {k: v for k, v in z.items() if k != "commit"}
        fremd = {"art": "widerruf", "messung": "M-9", "grund": "commit_geaendert", "commit_alt": self.eins, "commit_neu": ENDE}
        zweite = {**z, "id": "M-2"}
        self.datei.write_text(gut + json.dumps(zweite) + "\n", encoding="utf-8")
        self.assertEqual(len(mr.lesen(self.datei)), 2)  # Gegenprobe: in sich stimmig
        schlecht = [{**zweite, **a} for a in ({"commit": "HEAD"}, {"ergebnis": "gut"}, {"ergebnis": "nicht_erfuellt"}, {"grund": [f"rot:{A}"]}, {"id": "M-7"},
                                              {"sha256_junit": "x"}, {"zaehler": {}}, {"zaehler": {**z["zaehler"], "rot": 1}},
                                              {"zaehler": {**z["zaehler"], "pflicht": 0, "bestanden": 0}})]
        schlecht += [{**fremd, "messung": "M-1", "commit_alt": BASIS}, {**fremd, "messung": "M-1", "commit_neu": "x"}]
        for zusatz in ("kein json\n", "[]\n", '{"art": "frei"}\n', json.dumps(fremd) + "\n", json.dumps({**ohne, "id": "M-2"}) + "\n", gut,
                       *(json.dumps(x) + "\n" for x in schlecht)):
            with self.subTest(zusatz=zusatz):
                self.datei.write_text(gut + zusatz, encoding="utf-8")
                self.nein("messungen_unlesbar:2", mr.gueltige, self.datei, self.repo)

    def test_m5_vollstaendig_nur_wenn_alle_am_endstand(self):
        self.messen("k1")
        self.assertEqual(mr.endstand_pruefen(self.datei, self.repo, ["k1", "k2"]), ["messung_fehlt:k2"])
        self.messen("k2")
        self.assertEqual(mr.endstand_pruefen(self.datei, self.repo, ["k1", "k2"]), [])
        self.commit("zwei")
        self.assertEqual(mr.endstand_pruefen(self.datei, self.repo, ["k1", "k2"]), ["messung_fehlt:k1", "messung_fehlt:k2"])
        self.assertEqual(mr.endstand_pruefen(self.datei, self.repo, []), ["kriterien_leer"])

    def test_parallele_schreiber_verlieren_nichts(self):
        faeden = [threading.Thread(target=self.messen, args=(f"k{i}",)) for i in range(6)]
        for f in faeden:
            f.start()
        for f in faeden:
            f.join()
        self.assertEqual({z["id"] for z in mr.lesen(self.datei)}, {f"M-{i}" for i in range(1, 7)})

    def test_cli(self):
        """S-532: Der Befehl `festhalten` verweigert (`festhalten_ohne_messlauf`); die erste Messung legt darum die Funktion an."""
        j, l = Path(self.ordner.name) / "j.xml", Path(self.ordner.name) / "l.txt"
        j.write_bytes(junit())
        l.write_text(LISTE, encoding="utf-8")

        def ruf(*argumente):
            return subprocess.run([sys.executable, str(SKRIPT), *argumente, "--messungen", str(self.datei), "--repo", str(self.repo)],
                                  capture_output=True, text=True)
        self.assertEqual(mr.festhalten(self.datei, self.repo, "k1", j.read_bytes(), l.read_text(encoding="utf-8"))["id"], "M-1")
        self.commit("zwei")
        self.assertEqual(json.loads(ruf("widerrufen").stdout), ["M-1"])
        self.assertEqual(json.loads(ruf("gueltige").stdout), {})
        vorher = len(mr.lesen(self.datei))
        antwort = ruf("festhalten", "--kriterium", "k1", "--junit", str(j), "--liste", str(l))
        self.assertEqual((antwort.returncode, antwort.stderr.strip()), (1, "REFUSED festhalten_ohne_messlauf"))
        self.assertEqual(len(mr.lesen(self.datei)), vorher)
        self.nein("junit_von_anderem_commit", mr.festhalten, self.datei, self.repo, "k1", j.read_bytes(), l.read_text(encoding="utf-8"))


class Register(unittest.TestCase):
    """SV-23, Z36-k11: 1:1 mit den Tests, Diff gegen einen Basisstand."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)

    def stand(self, name, handlungen, quelle):
        plattformen = Path(self.ordner.name) / name / "plattformen"
        plattformen.mkdir(parents=True)
        (plattformen / "dauerauftrag.py").write_text(f"HANDLUNGEN = {handlungen!r}\n", encoding="utf-8")
        (plattformen / "modul.py").write_text(quelle, encoding="utf-8")
        return mr.grundmenge(plattformen.parent)

    # S-1486: Die `pruefe_`-Fälle dieser Datei lesen private Dateien und laufen aus internes Dokument.
    def pruefe_register_nennt_je_eintrag_genau_einen_vorhandenen_test(self):
        eintraege = mr._register(REPO)["eintraege"]
        self.assertGreater(len(eintraege), 0)
        self.assertEqual(mr.register_tests(eintraege, REPO), [])

    def test_negativ_register_ohne_doppelt_und_unbekannter_test(self):
        da = "plattformen/tests/test_widerruf.py::Register::test_grundmenge_aus_dem_code"
        for widerruf, grund in (("nur Text", "test_anzahl:1:0"), (f"{da} {da}", "test_anzahl:1:2"), (f"Test {da}", f"test_doppelt:{da}"),
                                (f"{da}_x", f"test_unbekannt:{da}_x"), ("plattformen/tests/test_gibt_es_nicht.py::test_x",
                                                                       "test_unbekannt:plattformen/tests/test_gibt_es_nicht.py::test_x")):
            with self.subTest(widerruf=widerruf):
                self.assertEqual(mr.register_tests([{"widerruf": f"x; Test {da}"}, {"widerruf": widerruf}], REPO), [grund])

    def test_grundmenge_aus_dem_code(self):
        g = self.stand("s", ("a.b",), 'ART = "m.konstante"\nkern.nachweis("m.text", {})\nnachweis(ART)\nkern.nachweis(art="m.name")\n'
                                      'kern.nachweis(f"m.{x}")\nkern.andere("m.nie")\n')
        self.assertEqual((g["handlungen"], g["kettentypen"]), ({"a.b"}, {"m.text", "m.konstante", "m.name"}))
        self.assertEqual(len(g["unaufgeloest"]), 1)

    def test_kettentyp_ueber_helfer_lokalen_namen_und_fremde_konstante(self):
        g = self.stand("s", ("a.b",), """import modul
KONST = "m.konst"
def helfer(db, art, zusatz="m.vorgabe"):
    kern.nachweis(art)
    kern.nachweis(zusatz)
def ruft(x):
    helfer(1, "m.eins")
    modul.helfer(1, art="m.zwei", zusatz=modul.KONST)
    typ, y = KONST, x
    if x:
        typ = "m.drei"
    kern.nachweis(typ)
    kern.nachweis(f"m.{'vier' if x else 'fuenf'}")
""")
        self.assertEqual((g["kettentypen"], g["unaufgeloest"]),
                         ({"m.eins", "m.zwei", "m.vorgabe", "m.konst", "m.drei", "m.vier", "m.fuenf"}, set()))

    def test_negativ_neuer_typ_hinter_gleichem_ausdruck(self):
        helfer = "def h(art):\n    kern.nachweis(art)\n"
        offen = "def f(z):\n    kern.nachweis(z['a'])\n"
        for nr, (alt, neu, erwartet) in enumerate((
                (helfer + "h('m.alt')\n", helfer + "h('m.alt')\nh('m.neu')\n", "kettentyp_fehlt:m.neu"),
                (offen, offen + "    kern.nachweis(z['a'])\n", "unaufgeloest:modul.py:f:z['a']#"),
                (offen, offen + "def g(z):\n    kern.nachweis(z['a'])\n", "unaufgeloest:modul.py:g:z['a']#"),
                (helfer + "h('m.alt')\n", helfer + "h('m.alt')\nh(x())\n", "unaufgeloest:modul.py::x()#"),
                (helfer + "h('m.alt')\n", helfer + "h('m.alt')\nrufe(h)\n", "unaufgeloest:modul.py::h#"),
                (helfer + "h('m.alt')\n", helfer + "h('m.alt')\nh(*x)\n", "unaufgeloest:modul.py::h#"),
                ("", "rufe(kern.nachweis)\n", "unaufgeloest:modul.py::kern.nachweis#"),
                ("", "from kern import nachweis as n\n", "unaufgeloest:modul.py::from kern import nachweis as n#"),
                ("", "X = 'm.a'\ndef f():\n    global X\n    X = 'm.b'\ndef g():\n    kern.nachweis(X)\n", "unaufgeloest:modul.py:g:X#"))):
            with self.subTest(neu=neu):
                fehlt = mr.luecken(self.stand(f"neu{nr}", ("a",), neu), self.stand(f"alt{nr}", ("a",), alt), [])
                self.assertEqual(len(fehlt), 1, fehlt)
                self.assertTrue(fehlt[0].startswith(erwartet), fehlt)

    def pruefe_1_zu_1_in_beiden_richtungen(self):
        eintraege = mr._register(REPO)["eintraege"]
        liste = [t for e in eintraege for t in mr._TEST.findall(e["widerruf"])]
        self.assertEqual(mr.register_tests(eintraege, REPO, liste), [])
        self.assertEqual(mr.register_tests(eintraege[1:], REPO, liste), [f"eintrag_fehlt:{liste[0]}"])
        self.assertEqual(mr.register_tests(eintraege, REPO, liste[1:]), [f"kein_positivtest:{liste[0]}"])

    def pruefe_register_nennt_die_kettentypen_des_arbeitsplatzes(self):
        eintraege = mr._register(REPO)["eintraege"]
        stand = mr.grundmenge(REPO)
        typen = {"aussen.arbeitsplatz_erteilen", "aussen.arbeitsplatz_abschliessen"}
        self.assertLessEqual(typen, stand["kettentypen"])
        basis = {**stand, "kettentypen": stand["kettentypen"] - typen}
        self.assertEqual(mr.luecken(stand, basis, eintraege), [])
        # O166s: Der Eintrag zum Arbeitsplatz (S-441, SV-08) ist nicht mehr zwingend der erste der Vereinigung (O-Teile stehen vor den S-Teilen); ohne ihn
        # fehlt der Kettentyp, wie bisher.
        erster = next(i for i, e in enumerate(eintraege) if e["quelle"].startswith("S-441"))
        self.assertEqual(mr.luecken(stand, basis, eintraege[:erster] + eintraege[erster + 1:]), ["kettentyp_fehlt:aussen.arbeitsplatz_erteilen"])

    def pruefe_register_deckt_den_diff_gegen_0180(self):
        """Z36-k11. Ohne Basisdatei rot, nicht übersprungen: Z36-k11 ist dann nicht erfüllt."""
        if not (REPO / mr.BASIS_DATEI).exists():
            self.fail(f"{mr.BASIS_DATEI} fehlt: Basisstand 0.18.0 ist nicht eingefroren (OFFEN S-476-1)")
        self.assertEqual(mr.register_pruefen(REPO), [])

    def pruefe_negativ_neue_handlung_ohne_eintrag_im_echten_stand(self):
        eintraege = mr._register(REPO)["eintraege"]
        stand = mr.grundmenge(REPO)
        datei = Path(self.ordner.name) / "basis.json"

        def basis(**anders):
            datei.write_text(json.dumps({"commit": BASIS, **{f: sorted(m) for f, m in stand.items()}, **anders}), encoding="utf-8")
            with mock.patch.object(mr, "grundmenge", return_value=stand):  # derselbe Stand, nur einmal gelesen
                return mr.register_pruefen(REPO, basis=datei, eintraege=eintraege)
        self.assertEqual(basis(), [])
        self.assertEqual(basis(handlungen=sorted(stand["handlungen"] - {"story.fortsetzen"})), ["handlung_fehlt:story.fortsetzen"])
        self.assertEqual(basis(kettentypen=sorted(stand["kettentypen"] - {"messlauf.abgeloest"})), ["kettentyp_fehlt:messlauf.abgeloest"])

    def test_negativ_basis_fehlt_oder_unlesbar(self):
        datei = Path(self.ordner.name) / "basis.json"
        gut = {"commit": BASIS, "handlungen": ["a"], "kettentypen": ["b"], "unaufgeloest": []}
        for inhalt, grund in ((None, "basis_fehlt"), ("x", "basis_unlesbar"), ("[]", "basis_unlesbar"), (json.dumps({**gut, "commit": "x"}), "basis_unlesbar"),
                              (json.dumps({**gut, "handlungen": []}), "basis_unlesbar"), (json.dumps({**gut, "unaufgeloest": [1]}), "basis_unlesbar")):
            if inhalt is not None:
                datei.write_text(inhalt, encoding="utf-8")
            with self.subTest(inhalt=inhalt), self.assertRaises(mr.MessregelFehler) as f:
                mr.register_pruefen(REPO, basis=datei, eintraege=[])
            self.assertEqual(str(f.exception), grund)

    def test_diff_nennt_neues_ohne_eintrag(self):
        basis = self.stand("basis", ("a.alt",), 'nachweis("m.alt")\n')
        neu = self.stand("neu", ("a.alt", "a.neu"), 'nachweis("m.alt")\nnachweis("m.neu")\nnachweis(f"m.{x}")\n')
        offen = mr.luecken(neu, basis, [])
        self.assertEqual(offen[:2], ["handlung_fehlt:a.neu", "kettentyp_fehlt:m.neu"])
        self.assertTrue(len(offen) == 3 and offen[2].startswith("unaufgeloest:modul.py:"))
        self.assertEqual(mr.luecken(basis, basis, []), [])

    def test_diff_mit_eintrag_hat_keine_luecke(self):
        basis, neu = self.stand("basis", (), ""), self.stand("neu", ("a.neu",), 'nachweis("m.neu")\n')
        self.assertEqual(mr.luecken(neu, basis, [{"handlung": "Handlung (a.neu), Kettentyp m.neu"}]), [])

    def test_negativ_teilwort_im_register_zaehlt_nicht(self):
        basis, neu = self.stand("basis", (), ""), self.stand("neu", ("a.neu",), "")
        for text in ("a.neues", "x.a.neu", "a.neu.mehr", ""):
            with self.subTest(text=text):
                self.assertEqual(mr.luecken(neu, basis, [{"handlung": text}]), ["handlung_fehlt:a.neu"])

    def test_negativ_stand_ohne_handlungen(self):
        for name, inhalt in (("leer", ""), ("ausdruck", "HANDLUNGEN = tuple(x)\n"), ("syntax", "HANDLUNGEN = (\n")):
            plattformen = Path(self.ordner.name) / name / "plattformen"
            plattformen.mkdir(parents=True)
            (plattformen / "dauerauftrag.py").write_text(inhalt, encoding="utf-8")
            with self.subTest(name=name), self.assertRaises(mr.MessregelFehler):
                mr.grundmenge(plattformen.parent)
        with self.assertRaises(mr.MessregelFehler):
            mr.grundmenge(Path(self.ordner.name) / "fehlt")

    def test_grundmenge_des_produkts_ist_lesbar(self):
        g = mr.grundmenge(REPO)
        self.assertIn("aussen.beginnen", g["handlungen"])
        self.assertIn("messlauf.abgeloest", g["kettentypen"])


FREI = ("stories_abgenommen", "")
KRITERIEN = ("a", "b", "c", "d", "e", "f", "g")  # Fixture: keine Zuordnung des Ziels
WELLEN = (("a", "b", "c", "d", "e"), ("f",), ("g",))


def lauf(*kriterien):
    return [("angelegt", k) for k in kriterien] + [("abgeschlossen", k) for k in kriterien]


class Reihenfolge(unittest.TestCase):
    """M-6."""

    def grund(self, ereignisse, wellen=WELLEN, kriterien=KRITERIEN):
        e = mr.reihenfolge_pruefen(kriterien, wellen, ereignisse)
        self.assertEqual(e["ergebnis"], "nicht_erfuellt" if e["grund"] else "erfuellt")
        return e["grund"]

    def test_wellen_nacheinander_erfuellt(self):
        self.assertEqual(self.grund([FREI, *lauf(*"abcde"), *lauf("f"), *lauf("g")]), [])

    def test_negativ_welle_beginnt_vor_dem_abschluss_der_vorigen(self):
        self.assertEqual(self.grund([FREI, *lauf(*"abcd"), *lauf("f"), *lauf("e"), *lauf("g")]), ["welle_zu_frueh:f"])

    def test_negativ_mehr_als_fuenf_offen(self):
        wellen = (KRITERIEN,)
        self.assertEqual(self.grund([FREI, *lauf(*KRITERIEN)], wellen), ["zu_viele_offen:f", "zu_viele_offen:g"])
        self.assertEqual(self.grund([FREI, *lauf(*"abcde"), *lauf("f", "g")], wellen), [])

    def test_negativ_zweimal_gemessen_und_nicht_gemessen(self):
        gut = [FREI, *lauf(*"abcde"), *lauf("f"), *lauf("g")]
        self.assertEqual(self.grund([*gut, *lauf("g")]), ["mehrfach_gemessen:g"])
        self.assertEqual(self.grund(gut[:-1]), ["messung_fehlt:g"])

    def test_negativ_vor_der_abnahme_der_letzten_story(self):
        self.assertEqual(self.grund([*lauf("a"), FREI, *lauf(*"bcde"), *lauf("f"), *lauf("g")]), ["vor_abnahme_der_stories:a"])

    def test_negativ_kriterium_ohne_mehrfach_oder_fremd_zugeordnet(self):
        for wellen, grund in (((("a",),), "welle_fehlt:b"), ((("a", "b"), ("b",)), "welle_mehrfach:b"), ((("a", "b", "x"),), "welle_fremd:x")):
            with self.subTest(grund=grund):
                self.assertEqual(self.grund([FREI, *lauf("a"), *lauf("b")], wellen, ("a", "b")), [grund])

    def test_negativ_leere_oder_unbekannte_angaben(self):
        self.assertEqual(self.grund([], (), ()), ["kriterien_leer"])
        for ereignis in (("angelegt", "x"), ("abgeschlossen", "a"), ("frei", "a")):
            with self.subTest(ereignis=ereignis):
                self.assertEqual(self.grund([FREI, *lauf("a"), ereignis], (("a",),), ("a",)), [f"ereignis_ungueltig:{ereignis[0]}:{ereignis[1]}"])

    def test_cli_reihenfolge(self):
        with tempfile.TemporaryDirectory() as ordner:
            datei = Path(ordner) / "eingabe.json"
            gut = [["stories_abgenommen", ""], ["angelegt", "a"], ["abgeschlossen", "a"]]
            for eingabe, code in (({"kriterien": ["a"], "wellen": [["a"]], "ereignisse": gut}, 0), ({"kriterien": ["a"], "wellen": [], "ereignisse": gut}, 1),
                                  ({"kriterien": ["a"]}, 1), ([], 1), ({"kriterien": ["a"], "wellen": 1, "ereignisse": gut}, 1)):
                datei.write_text(json.dumps(eingabe), encoding="utf-8")
                with self.subTest(eingabe=eingabe):
                    antwort = subprocess.run([sys.executable, str(SKRIPT), "reihenfolge", "--eingabe", str(datei)], capture_output=True, text=True)
                    self.assertEqual(antwort.returncode, code, antwort.stderr)
                    self.assertNotIn("Traceback", antwort.stderr)


class AusgangK14(unittest.TestCase):
    """M-7."""

    def test_k1_nicht_erfuellt_setzt_k14(self):
        self.assertEqual(mr.ausgang_k14({"ergebnis": "nicht_erfuellt"}, {"kriterium": "k14", "ergebnis": "erfuellt", "grund": []}),
                         {"kriterium": "k14", "ergebnis": "nicht_erfuellt", "grund": ["k1_fehlt"]})

    def test_k1_erfuellt_laesst_k14(self):
        for k14 in ({"ergebnis": "erfuellt", "grund": []}, {"ergebnis": "nicht_erfuellt", "grund": ["rot:x"]}):
            self.assertEqual(mr.ausgang_k14({"ergebnis": "erfuellt"}, k14), k14)

    def test_negativ_ohne_ergebnis(self):
        for k1, k14 in (({}, {"ergebnis": "erfuellt"}), ({"ergebnis": "nicht_messbar"}, {"ergebnis": "erfuellt"}), ({"ergebnis": "erfuellt"}, {})):
            with self.subTest(k1=k1), self.assertRaises(mr.MessregelFehler):
                mr.ausgang_k14(k1, k14)

    def test_m7_endstand_wendet_den_ausgang_an(self):
        auswertung = {"k1": {"ergebnis": "nicht_erfuellt"}, "k14": {"ergebnis": "erfuellt", "grund": []}}
        with mock.patch.object(mr, "gueltige", return_value=auswertung):
            self.assertEqual(mr.endstand_pruefen("x", "x", ["k1", "k14"]), ["nicht_erfuellt:k1", "nicht_erfuellt:k14"])
            auswertung["k1"]["ergebnis"] = "erfuellt"
            self.assertEqual(mr.endstand_pruefen("x", "x", ["k1", "k14"]), [])


class Mindestliste(unittest.TestCase):
    """k11-33: gedeckt ist eine Handlung nur durch einen Eintrag im Register."""

    def setUp(self):
        self.zeilen = yaml.safe_load((REPO / mr.HANDLUNGEN_DATEI).read_text(encoding="utf-8"))["handlungen"]
        self.eintraege = []  # das echte Register setzt nur internes Dokument

    def pruefen(self, zeilen=None, eintraege=None):
        return mr.handlungen_pruefen(self.zeilen if zeilen is None else zeilen, self.eintraege if eintraege is None else eintraege, REPO)

    def pruefe_k11_33_keine_handlung_ohne_widerrufstest(self):
        """Pflichttest k11-33 und erster Teil von k11-Negativ. Er ist rot, bis jede der 33 Handlungen gebaut und widerrufbar ist; er meldet, welche fehlen."""
        self.assertEqual(self.pruefen(), [])

    def pruefe_33_handlungen_und_jeder_verstoss_ist_eine_benannte_luecke(self):
        self.assertEqual([z["nr"] for z in self.zeilen], list(range(1, 34)))
        for grund in self.pruefen():
            self.assertRegex(grund, r"^widerrufstest_fehlt:[0-9]+:(nicht_gebaut|widerrufsweg_fehlt)$", "eine gebaute Handlung hat ihren Test")

    def test_eintrag_im_register_deckt_und_nur_er(self):
        zeilen = [{"nr": nr, "handlung": f"H {nr}", "offen": {"art": "nicht_gebaut", "grund": "Probe"}} for nr in range(1, 34)]
        luecken = self.pruefen(zeilen, [])
        self.assertEqual(luecken, [f"widerrufstest_fehlt:{nr}:nicht_gebaut" for nr in range(1, 34)])
        eintrag = {"handlung": "k11-33 Nr. 2: x", "widerruf": "plattformen/tests/test_widerruf.py::Mindestliste::test_negativ_unlesbar", "quelle": "S-1"}
        self.assertEqual(self.pruefen(zeilen, [eintrag]), [x for x in luecken if not x.startswith("widerrufstest_fehlt:2:")])
        ohne = self.pruefen(eintraege=[])
        for nr in (1, 5, 9, 13, 15):
            self.assertIn(f"offen_ohne_grund:{nr}", ohne)
        for text in ("k11-33 Nr. 22x", "Nr. 2", "xk11-33 Nr. 2"):
            with self.subTest(text=text):
                self.assertEqual(self.pruefen(zeilen, [{**eintrag, "handlung": text}]), luecken)

    def pruefe_ohne_luecke_leer(self):
        with mock.patch.object(mr, "HANDLUNGEN_ZAHL", 1):
            self.assertEqual(self.pruefen(self.zeilen[:1], [e for e in self.eintraege if e["handlung"].startswith("k11-33 Nr. 1:")]), [])

    def test_negativ_handlung_fehlt_doppelt_oder_vertauscht(self):
        falsch = "handlungen_nicht_genau_1_bis_33"
        for zeilen in (self.zeilen[:-1], [*self.zeilen, self.zeilen[-1]], self.zeilen[::-1], []):
            self.assertIn(falsch, self.pruefen(zeilen))
        doppelt = copy.deepcopy(self.zeilen)
        doppelt[1]["handlung"] = doppelt[0]["handlung"]
        self.assertIn("handlung_ungueltig:2", self.pruefen(doppelt))

    def pruefe_negativ_eintrag_doppelt_unbekannt_oder_ohne_test(self):
        erster = next(e for e in self.eintraege if e["handlung"].startswith("k11-33 Nr. 1:"))
        offen = {"art": "nicht_gebaut", "grund": "Probe"}
        zeilen = [{"nr": nr, "handlung": f"H {nr}", "offen": offen} for nr in range(1, 34)]
        for handlung, widerruf, grund in (("k11-33 Nr. 1: x", "x", "nummer_doppelt:1"), ("k11-33 Nr. 34: x", "x", "nummer_unbekannt:34"),
                                          ("k11-33 Nr. 2, k11-33 Nr. 3", "x", "eintrag_mehrere_nummern:2,3"),
                                          ("k11-33 Nr. 2", "plattformen/tests/test_widerruf.py::Mindestliste::test_gibt_es_nicht",
                                           "test_unbekannt:plattformen/tests/test_widerruf.py::Mindestliste::test_gibt_es_nicht"),
                                          ("k11-33 Nr. 2", "nur Text", "test_anzahl:1:0")):
            with self.subTest(grund=grund):
                self.assertIn(grund, self.pruefen(zeilen, [erster, {"handlung": handlung, "widerruf": widerruf}]))

    def test_negativ_luecke_ohne_art_oder_grund(self):
        self.eintraege = []
        for offen in (None, "x", {"art": "nicht_gebaut"}, {"art": "nicht_gebaut", "grund": " "}, {"art": "erledigt", "grund": "x"}):
            zeilen = copy.deepcopy(self.zeilen)
            zeilen[1]["offen"] = offen
            with self.subTest(offen=offen):
                self.assertIn("offen_ohne_grund:2", self.pruefen(zeilen))

    def test_negativ_unlesbar(self):
        for zeilen in ({}, ["x"]):
            with self.subTest(zeilen=zeilen), self.assertRaises(mr.MessregelFehler):
                self.pruefen(zeilen)

    def pruefe_cli_meldet_die_luecken_mit_exit_1(self):
        luecken = self.pruefen()
        antwort = subprocess.run([sys.executable, str(SKRIPT), "handlungen", "--repo", str(REPO)], capture_output=True, text=True)
        self.assertEqual((antwort.returncode, json.loads(antwort.stdout)), (int(bool(luecken)), luecken), antwort.stderr)


class GruenderNimmtZurueck(test_vollmacht_zeilen.Basis):
    """k11-33 Nr. 1 und 5, mit dem echten Block der Vollmacht: Der Gründer widerruft im eigenen Terminal, die Folgehandlung des Architekten wird verweigert.
    Gegenprobe: Setzt der Gründer die Vollmacht wieder, gelingt genau dieselbe Handlung. Mit dem Wort des Gründers im Chat oder unter einem Dauerauftrag
    verweigert E16-01 die Planfreigabe schon vorher."""

    def zurueckgenommen(self, kennung):
        with self.als(None):
            self.ok(vollmacht.widerrufen_mensch("gruender"))
        self.verweigert("nur_gruender_terminal", "freigabe", "erteilen", kennung, "--mensch", "gruender")
        self.assertEqual(self.wert("SELECT status FROM freigaben WHERE id = ?", kennung), "offen")

    def wieder(self, kennung):
        with self.als(None):
            self.ok(vollmacht.setzen_mensch("gruender", test_vollmacht_zeilen.BLOCK["fassung"]))
        self.gelingt("freigabe", "erteilen", kennung, "--mensch", "gruender")
        self.assertEqual(self.wert("SELECT status FROM freigaben WHERE id = ?", kennung), "erteilt")

    def test_planfreigabe_unter_vollmacht(self):
        feature = self.feature_bereit()
        self.story_bereit(feature, freigeben=False)
        p = self.planung_von(feature)["id"]
        self.teams_fertig(p)
        with self.als("stabs-agent"):
            kennung = self.ok(freigabe.freigabe_anfragen("planung", "P", "w", "r", "rb", "n", {"planung": p}))["id"]
        self.zurueckgenommen(kennung)
        self.assertEqual(self.wert("SELECT status FROM planungen WHERE id = ?", p), "beantragt")
        self.wieder(kennung)
        self.assertEqual(self.wert("SELECT status FROM planungen WHERE id = ?", p), "freigegeben")

    def test_planfreigabe_mit_zurueckstellungsliste_unter_vollmacht(self):
        """S-477, k11-33 Nr. 2: wie Nr. 1, aber die Planung trägt eine nicht leere Zurückstellungsliste (planinhalt `zurueckstellungsliste`). Der Architekt
        erteilt sie unter Vollmacht nur, wenn Gruender die Zurückstellung schon selbst eingetragen hat (`planung._zurueckstellungen_wirksam`, S-488); die
        Erteilung macht die Liste mit der Planfreigabe wirksam. Nach dem Widerruf bleibt die Planung beantragt, Gegenprobe wie bei Nr. 1."""
        feature = self.feature_bereit()
        story = self.story_bereit(feature, freigeben=False)
        p = self.planung_von(feature)["id"]
        self.teams_fertig(p)
        ziel = self.wert("SELECT parent FROM eintraege WHERE id = ?", feature)
        kriterium, grund = f"{ziel}:k1", "trägt erst die Folgeplanung"
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", p, kriterium, grund))
        liste = [{"kriterium": kriterium, "grund": grund, "traeger": [f"{feature}:f1", f"{story}:s1"]}]
        with self.als("stabs-agent"):
            kennung = self.ok(freigabe.freigabe_anfragen("planung", "P", "w", "r", "rb", "n", {"planung": p, "zurueckstellungen": liste}))["id"]
        with kern.lesen() as db:
            self.assertEqual([(z["kriterium"], z["grund"]) for z in planung.planinhalt(db, p)["zurueckstellungsliste"]], [(kriterium, grund)])
        self.zurueckgenommen(kennung)
        self.assertEqual(self.wert("SELECT status FROM planungen WHERE id = ?", p), "beantragt")
        self.wieder(kennung)
        self.assertEqual(self.wert("SELECT status FROM planungen WHERE id = ?", p), "freigegeben")
        erteilung = self.letzter("freigabe.erteilen")
        self.assertEqual((erteilung["agent"], [z["kriterium"] for z in erteilung["daten"]["gegenstand"]["zurueckstellungen"]]),
                         ("unternehmensarchitekt", [kriterium]))

    def test_kriterium_unter_vollmacht(self):
        story = self.story_bereit()
        with self.als("a1-po"):
            antrag = self.ok(backlog.kriterium_aendern_beantragen(story, "s1", "Ladezeit unter 2 s", "zahl", "Urteil war nicht messbar"))["id"]
        with self.als("einheit-a-po"):
            kennung = self.ok(backlog.kriterium_zustimmen(antrag))["freigabe"]
        version = "SELECT MAX(version) FROM kriterien WHERE eintrag = ? AND schluessel = 's1'"
        self.zurueckgenommen(kennung)
        self.assertEqual(self.wert(version, story), 1)
        self.wieder(kennung)
        self.assertEqual(self.wert(version, story), 2)


class GruenderNimmtDauerauftragZurueck(test_ausfuehrbarkeit.Basis):
    """S-477, k11-33 Nr. 20: der Vorbereitungsschritt zur Planung (S-464, Außenschritt der Art werkzeug mit `vorbereitung_planung`), den der Architekt unter
    einem Dauerauftrag bedient. Der Gründer widerruft den Dauerauftrag im eigenen Terminal, danach verweigert der nächste Schritt `dauerauftrag_widerrufen`.
    Gegenprobe: Unter einem neu erteilten Dauerauftrag gelingt derselbe Schritt. Die Schwelle B setzt nur die Fixture; ausgeliefert bleibt sie None."""
    architekt_sitzung = WegTest.architekt_sitzung
    firma = WegTest.firma
    da = WegTest.da

    def beginnen(self, schritt, kennung):
        with self.architekt_sitzung():
            return self.firma("aussen", "beginnen", schritt, *self.da(kennung))

    def status(self, schritt):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM aussenschritte WHERE id = ?", (schritt,)).fetchone()[0]

    def test_vorbereitungsschritt_unter_dauerauftrag(self):
        self.assertIsNone(ausfuehrbarkeit.schwelle_b(), "den Wert setzt der Gründer")
        with mock.patch.object(ausfuehrbarkeit, "schwelle_b", return_value=10):
            schritt = self.ok(self.schritt())["id"]
            with self.als(None):
                kennung = self.ok(dauerauftrag.erteilen_mensch("gruender", ["aussen.beginnen"]))["id"]
                self.ok(dauerauftrag.widerrufen_mensch("gruender", kennung, "zurück"))
            code, text = self.beginnen(schritt, kennung)
            self.assertEqual(code, 1, text)
            self.assertTrue(text.startswith("REFUSED dauerauftrag_widerrufen"), text)
            self.assertEqual(self.status(schritt), "anfrage")
            with self.als(None):
                neu = self.ok(dauerauftrag.erteilen_mensch("gruender", ["aussen.beginnen"]))["id"]
            code, text = self.beginnen(schritt, neu)
            self.assertEqual(code, 0, text)
        self.assertNotEqual(self.status(schritt), "anfrage")
        daten = self.letzter("aussen.beginnen")["daten"]
        self.assertEqual((daten["planung"], daten["grundlage"]), (self.p, f"dauerauftrag:{neu}"))


# --- E1-c (Startvorlage 0.19.0, Entscheidung des Gründers 04.12.): Widerrufstests der gebauten Handlungen 4, 6, 18, 19, 21 -----------------------------------
# Je Handlung ein Test nach dem Muster von `GruenderNimmtZurueck`: Die Handlung gelingt, der Gründer nimmt ihre Grundlage im eigenen Terminal zurück, dieselbe
# Folgehandlung wird verweigert und ändert nichts; Gegenprobe: Setzt der Gründer die Grundlage wieder, gelingt genau dieselbe Handlung.

class GruenderNimmtKriteriumK6Zurueck(test_s691_kriterien_k6.Aufbau):
    """k11-33 Nr. 4 und 6 (S-691): Ersetzen und Schärfen eines Kriteriums durch den Architekten mit Prüfbericht und die Fortschreibung der Planfreigabe durch
    die Plattform hängen am Schalter k6 des Gründers. Geprüft am Feature-Kriterium: Dort erteilt der Architekt ohne k6 nie (`nur_gruender_terminal`), die Wirkung
    des Schalters ist also allein zu sehen. Schaltet der Gründer ihn aus, bleibt die offene Freigabe der Art kriterium offen, obwohl eine Zustimmung und ein
    bestandener Bericht vorliegen: keine neue Fassung, keine Fortschreibung. Die Zustimmung einer zweiten Stimme setzt die Fixture (wie in
    `test_s691_kriterien_k6.S691Negativ.test_s691_negativ_zielkriterium_ohne_traeger`): Den Antrag am Feature stellt der E-PO selbst."""

    def ausschalten(self):
        with self.als(None):
            self.ok(planpruefung.k6_ausschalten_mensch("gruender", "zurück"))
        self.assertIsNone(self.schalter())

    def feature_antrag(self, messbar=test_s691_kriterien_k6.SCHAERFEN):
        """Antrag des E-PO am Feature-Kriterium, Zustimmung der zweiten Stimme, bestandener Bericht. Liefert (Antrag, Freigabe der Art kriterium)."""
        with self.als("einheit-a-po"):
            oben = self.ok(backlog.kriterium_aendern_beantragen(self.feature, self.f1, messbar, "urteil", "schärfer"))
        self.sql("UPDATE kriterium_antraege SET e_po = 'zweite-stimme', e_po_ts = ? WHERE id = ?", kern.jetzt_iso(), oben["id"])
        self.ok(self.bericht(oben["id"]))
        return oben["id"], oben["freigabe"]

    def freigegebener_hash(self):
        with kern.lesen() as db:
            return planpruefung.freigegebener_plan_hash(db, self.p)

    def antrag_status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM kriterium_antraege WHERE id = ?", (kennung,)).fetchone()["status"]

    def test_e1c_befund_nr4_gruender_nimmt_ersetzen_und_schaerfen_zurueck(self):
        self.einschalten()
        kennung, freigabe_id = self.feature_antrag()
        traeger = self.traeger(self.feature, self.f1)
        self.ausschalten()
        self.nicht_erteilt(freigabe_id, "nur_gruender_terminal", self.feature, self.f1)
        self.assertEqual((self.antrag_status(kennung), self.traeger(self.feature, self.f1)), ("offen", traeger))
        self.einschalten()
        self.ok(self.architekt_erteilt(freigabe_id))
        self.assertEqual((self.version(self.feature, self.f1), self.antrag_status(kennung)), (2, "angenommen"))
        erteilung = self.letzter("freigabe.erteilen")
        self.assertEqual((erteilung["agent"], erteilung["daten"]["grundlage"]), ("unternehmensarchitekt", "k6"))

    def test_e1c_befund_nr6_gruender_nimmt_fortschreibung_der_planfreigabe_zurueck(self):
        self.einschalten()
        erster, erste_freigabe = self.feature_antrag()
        self.ok(self.architekt_erteilt(erste_freigabe))
        self.assertEqual([z["antrag"] for z in self.fortschreibungen()], [erster], "die Plattform schreibt fort")
        zweiter, zweite_freigabe = self.feature_antrag("Test grün, auch unter Last und nach dem Neustart")
        vorher, nachher = self.freigegebener_hash(), self.stand(zweiter)["nachher"]
        self.assertNotEqual(vorher, nachher)
        self.ausschalten()
        self.nein(self.architekt_erteilt(zweite_freigabe), "nur_gruender_terminal")
        self.assertEqual(([z["antrag"] for z in self.fortschreibungen()], self.freigegebener_hash()), ([erster], vorher))
        self.assertEqual(len([e for e in self.kette() if e["art"] == "planung.freigabe_fortgeschrieben" and e["ergebnis"] == "DECIDED"]), 1)
        self.einschalten()
        self.ok(self.architekt_erteilt(zweite_freigabe))
        self.assertEqual([(z["antrag"], z["freigabe"]) for z in self.fortschreibungen()], [(erster, erste_freigabe), (zweiter, zweite_freigabe)])
        self.assertEqual(self.freigegebener_hash(), nachher)


class GruenderNimmtBesetzenZurueck(hilfe.FirmaTest):
    """k11-33 Nr. 18 (S-459): Wechsel von bauend und fachreviewer über `story_besetzen`, nur der T-PO, hinter dem Schalter story_besetzen des Gründers."""

    def schalten(self, an):
        with self.als(None):
            weg = backlog.k9_einschalten_mensch if an else backlog.k9_ausschalten_mensch
            self.ok(weg("gruender", backlog.BESETZEN_SCHALTER, "E1-c"))
        self.assertIs(backlog.schalter_an(backlog.BESETZEN_SCHALTER), an)

    def felder(self, story):
        with kern.lesen() as db:
            z = db.execute("SELECT bauend, fachreviewer FROM eintraege WHERE id = ?", (story,)).fetchone()
        return z["bauend"], z["fachreviewer"]

    def besetzt(self):
        return [e["daten"] for e in self.kette() if e["art"] == "backlog.story_besetzen" and e["ergebnis"] == "DECIDED"]

    def test_e1c_befund_nr18_gruender_nimmt_story_besetzen_zurueck(self):
        self.schalten(True)
        story = self.story_bereit()
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-2", fachreviewer="a1-autor-1"))
        self.schalten(False)
        with self.als("a1-po"):
            self.nein(backlog.story_besetzen(story, bauend="a1-autor-1", fachreviewer="a1-autor-2"), "story_besetzen_aus")
        self.assertEqual((self.felder(story), len(self.besetzt())), (("a1-autor-2", "a1-autor-1"), 1))
        self.schalten(True)
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-1", fachreviewer="a1-autor-2"))
        self.assertEqual(self.felder(story), ("a1-autor-1", "a1-autor-2"))
        self.assertEqual(self.besetzt()[-1], {"id": story, "bauend": "a1-autor-1", "fachreviewer": "a1-autor-2"})


class GruenderNimmtFortsetzenMitZielagentZurueck(test_takt_wecken.Basis):
    """k11-33 Nr. 19 (S-459): Fortsetzen mit Zielagent (`--an`), hinter dem Schalter fortsetzen_k9 des Gründers. Ausgeschaltet verweigert `--an`, und ein
    schon gesetztes `an` wirkt nicht mehr; wieder eingeschaltet wirkt es wieder."""

    def runden(self, story, n, agent="a1-autor-1"):
        for _ in range(n):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))

    def zielagent(self, story):
        eintrag = self.eintrag(story)
        with kern.lesen() as db:
            return backlog.fortsetzung_an(db, eintrag, kern.modell())

    def fortsetzungen(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM fortsetzungen WHERE story = ?", (story,)).fetchone()[0]

    def test_e1c_befund_nr19_gruender_nimmt_fortsetzen_mit_zielagent_zurueck(self):
        self.k9_ein()
        erste, zweite = self.story_bereit(), self.story_bereit()
        for story in (erste, zweite):
            self.runden(story, takt.MAX_RUNDEN)
        with self.als(None):
            self.assertEqual(self.ok(backlog.fortsetzen_mensch("sparring", erste, "weiter", an="a1-autor-2"))["an"], "a1-autor-2")
        self.assertEqual(self.zielagent(erste), "a1-autor-2")
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.FORTSETZEN_SCHALTER, "zurück"))
        self.assertFalse(backlog.schalter_an(backlog.FORTSETZEN_SCHALTER))
        self.assertEqual(self.zielagent(erste), "", "ein schon gesetztes an wirkt nicht mehr")
        with self.als(None):
            self.nein(backlog.fortsetzen_mensch("sparring", zweite, "weiter", an="a1-autor-2"), "fortsetzen_an_aus")
        self.assertEqual(self.fortsetzungen(zweite), 0)
        self.k9_ein()
        self.assertEqual(self.zielagent(erste), "a1-autor-2")
        with self.als(None):
            self.assertEqual(self.ok(backlog.fortsetzen_mensch("sparring", zweite, "weiter", an="a1-autor-2"))["an"], "a1-autor-2")
        self.assertEqual(self.fortsetzungen(zweite), 1)


class GruenderNimmtUmgetragenesBauendZurueck(test_takt_wecken.Basis):
    """S-1331 (Eintrag 139): `fortsetzen --an` trägt `bauend` um. Der Widerruf von fortsetzen_k9 dreht das nicht zurück; wirkungslos macht das Feld erst
    das Ausschalten von story_besetzen."""

    def test_s1331_bauend_bleibt_nach_widerruf_und_wirkt_nur_mit_story_besetzen(self):
        self.k9_ein(backlog.BESETZEN_SCHALTER)
        self.k9_ein()
        story = self.story_bereit()
        for _ in range(takt.MAX_RUNDEN):
            with self.als("a1-autor-1"):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))
        with self.als(None):
            self.ok(backlog.fortsetzen_mensch("sparring", story, "weiter", an="a1-autor-2"))
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.FORTSETZEN_SCHALTER, "zurück"))
            self.nein(backlog.fortsetzen_mensch("sparring", story, "weiter", an="a1-autor-2"), "fortsetzen_an_aus")
        m = kern.modell()
        self.assertEqual(self.eintrag(story)["bauend"], "a1-autor-2", "das umgetragene Feld bleibt")
        with kern.lesen() as db:
            self.assertEqual(backlog.bauend_aktiv(self.eintrag(story), m, db), "a1-autor-2", "und wirkt mit story_besetzen weiter")
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.BESETZEN_SCHALTER, "zurück"))
        with kern.lesen() as db:
            self.assertEqual(backlog.bauend_aktiv(self.eintrag(story), m, db), "", "ohne story_besetzen ist es wirkungslos")


class GruenderNimmtEntsperrenZurueck(test_infra_rueckgabe.Blockiert):
    """k11-33 Nr. 21 (S-467): story entsperren durch den Architekten unter einem Dauerauftrag mit story.entsperren, hinter dem Schalter des Gründers. Beide
    Grundlagen nimmt der Gründer zurück: den Dauerauftrag (dauerauftrag_fehlt) und den Schalter (schalter_aus); die Story bleibt blockiert."""

    def test_e1c_befund_nr21_gruender_nimmt_story_entsperren_zurueck(self):
        self.einschalten()
        self.abschliessen(self.schritt_id)
        alt = self.erteilen()
        with self.als(None):
            self.ok(dauerauftrag.widerrufen_mensch("gruender", alt, "zurück"))
        self.nein(self.entsperren(), "dauerauftrag_fehlt")
        self.bleibt_blockiert()
        neu = self.erteilen()
        self.ausschalten()
        self.nein(self.entsperren(), "schalter_aus")
        self.bleibt_blockiert()
        self.einschalten()
        daten = self.ok(self.entsperren())
        self.assertEqual((daten["status"], daten["grundlage"], self.zeile()["status"]), ("bereit", f"dauerauftrag:{neu}", "bereit"))


# --- E1-c2 (Gründer 04.12.: „Tests müssen grün sein“): k11-33 Nr. 3 und Nr. 11 gebaut, ausgeschaltet hinter je einem Schalter des Gründers -------------------

class GruenderNimmtRuecknahmeZurueck(test_vollmacht_zeilen.Basis):
    """k11-33 Nr. 3 (E1-c2): Rücknahme einer eigenen Planfreigabe durch den Architekten (`freigabe ablehnen` auf seinem Weg, hier unter der Vollmacht mit dem
    echten Block), nur bei eingeschaltetem Schalter des Gründers (`freigabe.ruecknahme_an`). Ausgeschaltet bleibt alles wie vorher (`bereits_entschieden`)."""
    GRUND = "Entscheidung des Gründers 04.12."
    ABLEHNEN = ("--grund", "Befund im Prüfbericht", "--impuls", "ziele", "--mensch", "gruender")

    def ablehnen_chat(self, kennung):
        """OPL-205 (S-1168): Die Vollmacht lehnt eine Planung nicht mehr ab (Zeile E16-01a, nur Chat-Klausel); die Rücknahme geht deshalb über die Chat-Klausel."""
        import contextlib
        import contextvars
        import io
        import cli
        ausgabe = io.StringIO()
        argumente = ["freigabe", "ablehnen", kennung, "--grund", "Befund im Prüfbericht", "--impuls", "ziele", "--mensch", "gruender", "--als", "architekt",
                     "--chat-klausel", "Lehne die Planung ab.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "session_opl205_widerruf"]
        with self.sitzung(), contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, argumente)
        return code, ausgabe.getvalue()

    def chat_verweigert(self, grund, kennung):
        code, text = self.ablehnen_chat(kennung)
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith(f"REFUSED {grund}"), text)

    def chat_gelingt(self, kennung):
        code, text = self.ablehnen_chat(kennung)
        self.assertEqual(code, 0, text)

    def erteilt_vom_architekten(self):
        feature = self.feature_bereit()
        self.story_bereit(feature, freigeben=False)
        p = self.planung_von(feature)["id"]
        self.teams_fertig(p)
        with self.als("stabs-agent"):
            kennung = self.ok(freigabe.freigabe_anfragen("planung", "P", "w", "r", "rb", "n", {"planung": p}))["id"]
        return p, kennung

    def schalten(self, an):
        with self.als(None):
            weg = freigabe.ruecknahme_einschalten_mensch if an else freigabe.ruecknahme_ausschalten_mensch
            self.ok(weg("gruender", self.GRUND))
        with kern.lesen() as db:
            self.assertEqual(freigabe.ruecknahme_an(db) is not None, an)

    def stand(self, p, kennung):
        return (self.wert("SELECT status FROM planungen WHERE id = ?", p), self.wert("SELECT status FROM freigaben WHERE id = ?", kennung))

    def test_e1c2_befund_nr3_gruender_nimmt_ruecknahme_der_planfreigabe_zurueck(self):
        p, kennung = self.erteilt_vom_architekten()
        self.gelingt("freigabe", "erteilen", kennung, "--mensch", "gruender")
        self.assertEqual(self.wert("SELECT akteur FROM freigaben WHERE id = ?", kennung), "unternehmensarchitekt")
        self.assertEqual(self.stand(p, kennung), ("freigegeben", "erteilt"))
        self.chat_verweigert("bereits_entschieden", kennung)  # ausgeliefert aus: wie bisher
        self.schalten(True)
        self.schalten(False)  # der Gründer nimmt die Grundlage zurück
        self.chat_verweigert("bereits_entschieden", kennung)
        self.assertEqual(self.stand(p, kennung), ("freigegeben", "erteilt"))
        self.assertEqual([e for e in self.kette() if e["art"] == "freigabe.ablehnen" and e["ergebnis"] == "DECIDED"], [])
        self.schalten(True)  # Gegenprobe: dieselbe Handlung gelingt
        self.chat_gelingt(kennung)
        self.assertNotEqual(self.stand(p, kennung)[0], "freigegeben")
        self.assertEqual(self.stand(p, kennung)[1], "abgelehnt")
        eintrag = self.letzter("freigabe.ablehnen")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["zurueckgenommen"], eintrag["daten"]["ruecknahme"]),
                         ("unternehmensarchitekt", True, freigabe.RUECKNAHME_EIGENE))

    def test_e1c2_befund_nr3_nie_eine_erteilung_des_gruenders(self):
        p, kennung = self.erteilt_vom_architekten()
        with self.als(None):
            self.ok(freigabe.erteilen(kennung, "gruender"))
        self.schalten(True)
        self.chat_verweigert("bereits_entschieden", kennung)
        self.assertEqual(self.stand(p, kennung), ("freigegeben", "erteilt"))

    def test_e1c2_befund_nr3_aus_bleibt_aus_kein_agentenweg_setzt_den_schalter(self):
        for aufruf in (freigabe.ruecknahme_einschalten_mensch, freigabe.ruecknahme_ausschalten_mensch):
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with self.subTest(aufruf=aufruf.__name__, art=art), kern.im_kontext(architekt(art)):
                    self.assertEqual(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
            for agent in ("stabs-agent", "unternehmensarchitekt", "a1-po"):
                with self.subTest(aufruf=aufruf.__name__, agent=agent), self.als(agent):
                    self.assertEqual(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"], "agent")
            with self.als(None):
                self.assertEqual(self.nein(aufruf("sparring", "g"), "nur_gruender_terminal")["daten"]["weg"], "nur_gruender")
                self.nein(aufruf("gruender", " "), "pflichtfeld_leer:grund")
        self.assertEqual(self.wert("SELECT COUNT(*) FROM planfreigabe_ruecknahme_schalter"), 0)
        with kern.lesen() as db:
            self.assertIsNone(freigabe.ruecknahme_an(db))
        self.assertIn("planpruefer.ruecknahme-einschalten", handlung_weg.CLI_NUR_GRUENDER)
        with self.als(None):
            text = test_zielmittelregel.befehl("planpruefer", "ruecknahme-einschalten", "--grund", self.GRUND, "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        with kern.lesen() as db:
            self.assertIsNotNone(freigabe.ruecknahme_an(db))


class GruenderNimmtUmbuchungZurueck(test_zielmittelregel.Basis):
    """k11-33 Nr. 11 (E1-c2): Umbuchung von Zielmitteln zwischen zwei Zielen derselben Einheit durch den Architekten mit dem Wort des Gründers im Chat, bis D,
    hinter dem Schalter k8-UB des Gründers (`controlling.umbuchung_bis_d`). Fixture wie S-455: B = 100 EUR, f = 2, D = 200 EUR je Ziel."""

    def setUp(self):
        super().setUp()
        self.zweites = self.ziel_bereit()
        jetzt = kern.jetzt_iso()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET einheit = 'A' WHERE id IN (?, ?)", (self.ziel, self.zweites))  # Fixture: beide Ziele der Einheit A
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, mensch, grund, vorher, erstellt, entschieden) "
                       "VALUES ('A-901', 'ziel', ?, 'w', 'w', 'r', 'r', 'n', 'stabs-agent', 'erteilt', 'gruender', '', '{}', ?, ?)",
                       (json.dumps({"eintrag": self.zweites}), jetzt, jetzt))
            db.execute("INSERT INTO zielfreigabe_b (freigabe, b_eur, ts) VALUES ('A-901', 100.0, ?)", (jetzt,))
        self.ok(self.zielmittel_setzen(150))
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "ziel", self.zweites, "betrieb", 50))

    def stand(self):
        with kern.lesen() as db:
            return tuple(controlling.zielbudget_eur(db, z, controlling.planung_des_ziels(db, z)[0], "betrieb") for z in (self.ziel, self.zweites))

    def umbuchen(self, betrag, art="chat", von=None, nach=None, regel=controlling.UMBUCHUNG_REGEL):
        with kern.im_kontext(architekt(art)):
            return controlling.umbuchung_bis_d(von or self.ziel, nach or self.zweites, "betrieb", betrag, regel)

    def schalten(self, an):
        with self.als(None):
            weg = controlling.zielmittel_einschalten_mensch if an else controlling.zielmittel_ausschalten_mensch
            self.ok(weg("gruender", controlling.UMBUCHUNG_REGEL, "Entscheidung des Gründers 04.12."))
        self.assertIs(self.an(controlling.UMBUCHUNG_REGEL), an)

    def test_e1c2_befund_nr11_gruender_nimmt_umbuchung_zurueck(self):
        self.nein(self.umbuchen(30), "k8ub_aus")  # ausgeliefert aus
        self.schalten(True)
        daten = self.ok(self.umbuchen(30))
        self.assertEqual(self.stand(), (120.0, 80.0))
        eintrag = self.letzter(controlling.UMBUCHUNG_ART)
        self.assertEqual((eintrag["agent"], eintrag["daten"]["betrag_eur"], eintrag["daten"]["nach_ziel"]["d_eur"]), ("unternehmensarchitekt", 30.0, 200.0))
        self.assertEqual(daten["von_ziel"]["hash_nachher"], test_zielmittelregel.erwarteter_hash(self.ziel, "", "betrieb", 120.0))
        self.assertEqual(self.nachrichten_an_gruender_zu(self.zweites), [("plattform", "info.system.notice")])
        self.schalten(False)  # der Gründer nimmt zurück
        self.nein(self.umbuchen(30), "k8ub_aus")
        self.assertEqual(self.stand(), (120.0, 80.0))
        self.assertEqual(len([e for e in self.kette() if e["art"] == controlling.UMBUCHUNG_ART and e["ergebnis"] == "DECIDED"]), 1)
        self.schalten(True)  # Gegenprobe
        self.ok(self.umbuchen(30))
        self.assertEqual(self.stand(), (90.0, 110.0))
        self.assertEqual(controlling.ZIELMITTEL_REGELN, ("G-35", "k8-BD"), "die Schalter aus S-455 bleiben, wie sie sind")

    def nachrichten_an_gruender_zu(self, ziel):
        with kern.lesen() as db:
            return [(z["von"], z["code"]) for z in db.execute("SELECT von, code FROM nachrichten WHERE an = 'gruender' AND vorgang = ? ORDER BY rowid", (ziel,))]

    def test_e1c2_befund_nr11_nie_ueber_d_nie_unter_dem_verbrauch(self):
        self.schalten(True)
        self.nein(self.umbuchen(150.01), "zielmittel_unter_verbrauch")  # das abgebende Ziel ginge unter 0
        self.buchen(200)  # Verbrauch am ersten Ziel 100,00 EUR
        self.nein(self.umbuchen(50.01), "zielmittel_unter_verbrauch")
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "ziel", self.zweites, "betrieb", 170))
        self.nein(self.umbuchen(30.01), "zielmittel_ueber_d")  # 200,01 über D des empfangenden Ziels
        self.assertEqual(self.stand(), (150.0, 170.0))
        self.ok(self.umbuchen(30))  # genau D
        self.assertEqual(self.stand(), (120.0, 200.0))

    def test_e1c2_befund_nr11_negativ_ziel_einheit_betrag_regel_weg(self):
        self.schalten(True)
        self.nein(self.umbuchen(10, von=self.ziel, nach=self.ziel), "umbuchung_selbes_ziel")
        for betrag in (0, -1, "10", float("nan"), True):
            with self.subTest(betrag=betrag):
                self.nein(self.umbuchen(betrag), "betrag_ungueltig")
        self.nein(self.umbuchen(10, regel="k8-BD"), "zielmittel_regel_unbekannt")
        for art in ("dauerauftrag", "vollmacht"):
            with self.subTest(art=art):
                self.nein(self.umbuchen(10, art=art), "nur_architekt_chat")
        with self.als("unternehmensarchitekt"):
            self.nein(controlling.umbuchung_bis_d(self.ziel, self.zweites, "betrieb", 10, controlling.UMBUCHUNG_REGEL), "nur_architekt")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET einheit = 'B' WHERE id = ?", (self.zweites,))
        self.nein(self.umbuchen(10), "umbuchung_andere_einheit")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET einheit = '' WHERE id IN (?, ?)", (self.ziel, self.zweites))
        self.nein(self.umbuchen(10), "umbuchung_andere_einheit")  # ohne Einheit: fail closed
        self.assertEqual(self.stand(), (150.0, 50.0))

    def test_e1c2_befund_nr11_aus_bleibt_aus_kein_agentenweg_setzt_den_schalter(self):
        regel = controlling.UMBUCHUNG_REGEL
        for aufruf in (controlling.zielmittel_einschalten_mensch, controlling.zielmittel_ausschalten_mensch):
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with self.subTest(aufruf=aufruf.__name__, art=art), kern.im_kontext(architekt(art)):
                    self.assertEqual(self.nein(aufruf("gruender", regel, "g"), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
            for agent in ("stabs-agent", "unternehmensarchitekt", "a1-po"):
                with self.subTest(aufruf=aufruf.__name__, agent=agent), self.als(agent):
                    self.assertEqual(self.nein(aufruf("gruender", regel, "g"), "nur_gruender_terminal")["daten"]["weg"], "agent")
        kern.konfiguration_setzen(**{regel: "an", "zielmittel_schalter": {regel: "an"}})
        self.assertEqual(self.schalter_zeilen(), 0)
        self.assertFalse(self.an(regel))
        self.nein(self.umbuchen(10), "k8ub_aus")
        with self.als(None):
            text = test_zielmittelregel.befehl("zielmittel", "einschalten", regel, "--grund", "Testkatalog")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertTrue(self.an(regel))
        self.assertFalse(self.an("k8-BD"), "die Schalter sind unabhängig")


class E1cAusnahme:  # S-1486: liest decisions/, läuft aus internes Dokument
    """E1-c: Was nach den Widerrufstests offen bleibt, ist genau die dokumentierte Ausnahme des Eintrags 078 (Release 0.19.0, Ablauf 0.20.0): jede Lücke hat die
    Art nicht_gebaut und steht in der Zeile „Offen bleiben die Zeilen …“. Eine weitere Lücke ist rot; eine gebaute Zeile fällt aus der Ausnahme und lässt
    den Test grün. Der Pflichttest k11-33 bleibt davon unberührt. E1-c2: Nr. 3 und Nr. 11 sind gebaut und gedeckt; offen bleibt nur Nr. 22. E1-c3: Nr. 22
    entfällt durch E-16; die Ausnahme ist leer."""
    ENTSCHEIDUNG = REPO / "decisions" / "2026-12-04-078-k11-ausnahme-0190.md"

    def pruefen(self):
        zeilen = yaml.safe_load((REPO / mr.HANDLUNGEN_DATEI).read_text(encoding="utf-8"))["handlungen"]
        return mr.handlungen_pruefen(zeilen, mr._register(REPO)["eintraege"], REPO)

    def ausnahme(self):
        zeilen = [z for z in self.ENTSCHEIDUNG.read_text(encoding="utf-8").splitlines() if "Offen bleiben die Zeilen" in z]
        self.assertEqual(len(zeilen), 1, "genau eine Zeile nennt die Ausnahme")
        return {int(n) for n in re.findall(r"\b([0-9]+)\b", zeilen[0].split("Offen bleiben die Zeilen", 1)[1])}

    def test_e1c_befund_offen_nur_die_ausnahmen_der_entscheidung_078(self):
        """E1-c3: Die Ausnahme ist leer, k11-33 hat keine Lücke; entfallen ist nur Zeile 22 und nur mit Verweis auf diesen Eintrag und E-16."""
        ausnahme = self.ausnahme()
        self.assertEqual(ausnahme, set())
        luecken = self.pruefen()
        self.assertEqual(luecken, [], "E1-c3: keine Lücke, keine Ausnahme")
        zeilen = yaml.safe_load((REPO / mr.HANDLUNGEN_DATEI).read_text(encoding="utf-8"))["handlungen"]
        entfallen = {z["nr"]: z["entfaellt"] for z in zeilen if "entfaellt" in z}
        self.assertEqual(list(entfallen), [22], "nur Zeile 22 entfällt")
        self.assertEqual(entfallen[22]["entscheidung"], str(self.ENTSCHEIDUNG.relative_to(REPO)))
        self.assertTrue(mr.entfaellt_gueltig(entfallen[22], REPO))
        text = self.ENTSCHEIDUNG.read_text(encoding="utf-8")
        self.assertIn("Zeile 22 entfällt durch E-16", text)
        self.assertNotIn("Release 0.19.0 geht mit rotem Pflichttest", text)
        for grund in luecken:
            with self.subTest(grund=grund):
                treffer = re.fullmatch(r"widerrufstest_fehlt:([0-9]+):nicht_gebaut", grund)
                self.assertIsNotNone(treffer, "nur nicht gebaute Handlungen sind ausgenommen")
                self.assertIn(int(treffer.group(1)), ausnahme)


class E1c3Entfaellt(unittest.TestCase):
    """E1-c3 (Entscheidung des Gründers 04.12.): k11-33 Nr. 22 „A über Chat“ entfällt durch E-16 (24.11., „nur über den Terminal“); kein Chat-Weg.
    Eine Zeile entfällt nur mit vollständigem Feld `entfaellt` = {grund, entscheidung, datum}; sonst bleibt sie Pflicht. Die Liste hat weiter 33 Zeilen."""
    ENTSCHEIDUNG = "decisions/2026-12-04-078-k11-ausnahme-0190.md"
    E16 = "decisions/2026-11-24-080-e16-nur-terminal.md"  # R-start2: im Repo, nicht mehr unter _quellen/
    GUT = {"grund": "entfällt durch E-16", "entscheidung": ENTSCHEIDUNG, "datum": "2026-12-04"}
    OFFEN = {"art": "nicht_gebaut", "grund": "Probe"}

    def zeilen(self):
        return yaml.safe_load((REPO / mr.HANDLUNGEN_DATEI).read_text(encoding="utf-8"))["handlungen"]

    def probe(self, **zeile_2):
        """33 offene Probezeilen; Zeile 2 mit den gegebenen Feldern statt `offen`."""
        zeilen = [{"nr": nr, "handlung": f"H {nr}", "offen": self.OFFEN} for nr in range(1, 34)]
        zeilen[1] = {"nr": 2, "handlung": "H 2", **zeile_2}
        return zeilen

    def pruefen(self, zeilen, eintraege=()):
        return mr.handlungen_pruefen(zeilen, list(eintraege), REPO)

    def pruefe_e1c3_befund_nr22_entfaellt_durch_e16_und_k11_33_ist_gruen(self):
        zeilen = self.zeilen()
        self.assertEqual([z["nr"] for z in zeilen], list(range(1, 34)), "weiter 33 Einträge, nicht 32")
        z22 = zeilen[21]
        self.assertEqual(z22["nr"], 22)
        self.assertNotIn("offen", z22)
        self.assertEqual(set(z22["entfaellt"]), {"grund", "entscheidung", "datum"})
        self.assertEqual((z22["entfaellt"]["entscheidung"], z22["entfaellt"]["datum"]), (self.ENTSCHEIDUNG, "2026-12-04"))
        self.assertIn("E-16", z22["entfaellt"]["grund"])
        self.assertIn("24.11.", z22["entfaellt"]["grund"])
        self.assertIn(self.E16, z22["entfaellt"]["grund"])
        self.assertTrue((REPO / self.E16).is_file())
        self.assertTrue(mr.entfaellt_gueltig(z22["entfaellt"], REPO))
        self.assertEqual([z["nr"] for z in zeilen if "entfaellt" in z], [22], "nur Zeile 22 entfällt; die übrigen bleiben Pflicht")
        self.assertEqual(self.pruefen(zeilen, mr._register(REPO)["eintraege"]), [])
        text = (REPO / self.ENTSCHEIDUNG).read_text(encoding="utf-8")
        self.assertIn("E1-c3", text)
        self.assertIn("E-16", text)
        self.assertNotIn("Release 0.19.0 geht mit rotem Pflichttest", text)

    def pruefe_e1c3_befund_entfaellt_vollstaendig_deckt_genau_seine_zeile(self):
        luecken = [f"widerrufstest_fehlt:{nr}:nicht_gebaut" for nr in range(1, 34) if nr != 2]
        self.assertEqual(self.pruefen(self.probe(entfaellt=self.GUT)), luecken)
        self.assertEqual(self.pruefen(self.probe(entfaellt={**self.GUT, "entscheidung": self.E16})), luecken)
        weniger = self.pruefen([z for z in self.probe(entfaellt=self.GUT) if z["nr"] != 2])
        self.assertEqual(weniger, ["handlungen_nicht_genau_1_bis_33", *luecken], "die entfallene Zeile zählt weiter als eine der 33")

    def test_e1c3_befund_negativ_unvollstaendiges_entfaellt_bleibt_pflicht(self):
        schlecht = [None, "E-16", [], {}, {"grund": "x"}, {k: v for k, v in self.GUT.items() if k != "datum"},
                    {k: v for k, v in self.GUT.items() if k != "entscheidung"}, {k: v for k, v in self.GUT.items() if k != "grund"},
                    {**self.GUT, "grund": " "}, {**self.GUT, "grund": 1}, {**self.GUT, "extra": "x"},
                    {**self.GUT, "datum": "04.12."}, {**self.GUT, "datum": "2026-13-04"}, {**self.GUT, "datum": "20261204"}, {**self.GUT, "datum": None},
                    {**self.GUT, "entscheidung": "decisions/gibt-es-nicht.md"}, {**self.GUT, "entscheidung": "decisions"},
                    {**self.GUT, "entscheidung": "decisions/"}, {**self.GUT, "entscheidung": "README.md"},
                    {**self.GUT, "entscheidung": "operator/werkzeuge/k11-handlungen.yaml"},
                    {**self.GUT, "entscheidung": "decisions/../README.md"}, {**self.GUT, "entscheidung": str(REPO / self.ENTSCHEIDUNG)},
                    {**self.GUT, "entscheidung": "_quellen"}]
        for feld in schlecht:
            with self.subTest(feld=feld):
                self.assertFalse(mr.entfaellt_gueltig(feld, REPO))
                self.assertEqual(self.zeile_2(self.pruefen(self.probe(entfaellt=feld))), ["entfaellt_unvollstaendig:2", "offen_ohne_grund:2"])
                mit_offen = self.zeile_2(self.pruefen(self.probe(entfaellt=feld, offen=self.OFFEN)))
                self.assertEqual(mit_offen, ["entfaellt_unvollstaendig:2", "widerrufstest_fehlt:2:nicht_gebaut"], "die Zeile bleibt Pflicht")

    @staticmethod
    def zeile_2(fehler):
        return [f for f in fehler if re.fullmatch(r"[a-z_]+:2(:[a-z_]+)?", f)]

    def pruefe_e1c3_befund_negativ_entfaellt_neben_offen_oder_eintrag_widerspricht(self):
        self.assertEqual(self.zeile_2(self.pruefen(self.probe(entfaellt=self.GUT, offen=self.OFFEN))),
                         ["entfaellt_und_offen:2", "widerrufstest_fehlt:2:nicht_gebaut"])
        eintrag = {"handlung": "k11-33 Nr. 2: x", "widerruf": "plattformen/tests/test_widerruf.py::Mindestliste::test_negativ_unlesbar"}
        self.assertEqual(self.zeile_2(self.pruefen(self.probe(entfaellt=self.GUT), [eintrag])), ["entfaellt_und_gedeckt:2"])


class RStart2Befund(unittest.TestCase):
    """R-start2, Nachbesserung. Befund 1: Die beiden unaufgelösten Stellen in `kern._ausfuehren_im_kontext` stehen mit genau ihrer Prüfsumme im Register
    (Teil S-446, seit R-start3 in der Liste `unaufgeloest` mit Grund; vorher `ausgenommen`); kern.py bleibt, wie es ist. Eine Stelle ist nur mit ganzer Kennung samt Prüfsumme gedeckt: Ändert sich die
    umgebende Funktion, ist sie wieder offen. Befund 2: E-16 steht als Entscheidungseintrag im Repo; `entfaellt` verweist nur noch auf decisions/."""
    STELLEN = ("kern.py:_ausfuehren_im_kontext:funktion.__module__#b5d5024ed16ab15a",  # O166u: Prüfsumme neu, Funktion übernimmt `Verweigert.kette`
               "kern.py:_ausfuehren_im_kontext:funktion.__name__#b5d5024ed16ab15a")
    TEIL = REPO / "operator" / "werkzeuge" / "k11-widerruf.d" / "S-446.yaml"
    E16 = "decisions/2026-11-24-080-e16-nur-terminal.md"
    E16_QUELLE = "_quellen/postfach/von-grundstruktur/20261124T020500-e16-entscheidung-terminal.md"
    FUNKTION = "def f(z):\n    kern.nachweis(z['a'])\n"

    def stand(self, ordner, quelle):
        wurzel = Path(ordner)
        (wurzel / "plattformen").mkdir(exist_ok=True)
        (wurzel / "plattformen" / "dauerauftrag.py").write_text('HANDLUNGEN = ("a.alt",)\n', encoding="utf-8")
        (wurzel / "plattformen" / "m.py").write_text(quelle, encoding="utf-8")
        basis = wurzel / "basis.json"
        basis.write_text(json.dumps({"commit": "a" * 40, "handlungen": ["a.alt"], "kettentypen": ["m.alt"], "unaufgeloest": []}), encoding="utf-8")
        (stelle,) = mr.grundmenge(wurzel)["unaufgeloest"]
        return wurzel, basis, stelle

    def pruefe_rstart2_befund_1_kern_stellen_mit_pruefsumme_im_register(self):
        """R-start3: Die Stellen stehen nicht mehr unter `ausgenommen` (E1-d2: das deckt nur neue Kettentypen), sondern in der eigenen Liste
        `unaufgeloest` des Teils S-446, je mit genau ihrer ganzen Kennung samt Prüfsumme, Grund und Quelle S-446."""
        neu = mr.grundmenge(REPO)["unaufgeloest"] - mr.basis_lesen(REPO / mr.BASIS_DATEI)["unaufgeloest"]
        self.assertLessEqual(set(self.STELLEN), neu, "kern.py unverändert: die Prüfsumme ist die des heutigen Stands")
        teil = yaml.safe_load(self.TEIL.read_text(encoding="utf-8"))
        self.assertEqual(teil["eintraege"], [], "keine widerrufbare Handlung")
        self.assertNotIn("ausgenommen", teil)
        for stelle in self.STELLEN:
            with self.subTest(stelle=stelle):
                treffer = [e for e in teil["unaufgeloest"] if e["stelle"] == f"unaufgeloest:{stelle}"]
                self.assertEqual(len(treffer), 1)
                self.assertTrue(treffer[0]["grund"].strip())
                self.assertTrue(treffer[0]["quelle"].startswith("S-446"))
        self.assertEqual(mr.register_pruefen(REPO), [])

    def test_rstart2_befund_1_stelle_nur_mit_genauer_pruefsumme_und_grund_gedeckt(self):
        """R-start3: derselbe Prüfgegenstand auf dem neuen Weg (Liste `unaufgeloest`): gedeckt nur mit ganzer Kennung samt Prüfsumme und Grund,
        nach einer Änderung der Funktion wieder offen."""
        with tempfile.TemporaryDirectory() as ordner:
            wurzel, basis, stelle = self.stand(ordner, self.FUNKTION)
            ohne_hash = stelle.split("#")[0]

            def pruefen(unaufgeloest):
                return mr.register_pruefen(wurzel, basis=basis, eintraege=[], unaufgeloest=unaufgeloest)

            def eintrag(text, grund="keine Befugnis"):
                return {"stelle": text, "grund": grund, "quelle": "S-900"}
            self.assertEqual(pruefen([]), [f"unaufgeloest:{stelle}"])
            self.assertEqual(pruefen([eintrag(f"unaufgeloest:{stelle}")]), [])
            self.assertEqual(pruefen([eintrag(f"unaufgeloest:{stelle}", " ")]), [f"unaufgeloest:{stelle}", "unaufgeloest_ohne_grund:0"])
            for text in (f"unaufgeloest:{ohne_hash}", f"unaufgeloest:{ohne_hash}#", f"unaufgeloest:{stelle}0", f"xunaufgeloest:{stelle}", stelle,
                         f"Stelle unaufgeloest:{stelle}"):
                with self.subTest(text=text):
                    self.assertEqual(pruefen([eintrag(text)]), [f"unaufgeloest:{stelle}", "unaufgeloest_form:0"])
            gedeckt = [eintrag(f"unaufgeloest:{stelle}")]
            wurzel2, basis2, geaendert = self.stand(ordner, self.FUNKTION + "    kern.nachweis(z['a'])\n")
            self.assertNotEqual(geaendert, stelle, "eine Änderung an der Funktion ändert die Prüfsumme")
            self.assertEqual(mr.register_pruefen(wurzel2, basis=basis2, eintraege=[], unaufgeloest=gedeckt), [f"unaufgeloest:{geaendert}"])

    def pruefe_rstart2_befund_2_e16_als_entscheidung_im_repo(self):
        text = (REPO / self.E16).read_text(encoding="utf-8")
        for teil in ("E-16", "24.11.", "„Es soll nur über den Terminal möglich sein", "Postfach des Gründers", "Z-38 A-k5"):
            with self.subTest(teil=teil):
                self.assertIn(teil, text)
        self.assertEqual(E1c3Entfaellt.E16, self.E16)
        z22 = yaml.safe_load((REPO / mr.HANDLUNGEN_DATEI).read_text(encoding="utf-8"))["handlungen"][21]
        self.assertIn(self.E16, z22["entfaellt"]["grund"])
        self.assertNotIn("_quellen", z22["entfaellt"]["grund"])
        self.assertTrue(mr.entfaellt_gueltig(z22["entfaellt"], REPO))

    def test_rstart2_befund_2_negativ_entscheidung_nur_unter_decisions(self):
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            for pfad in (self.E16, self.E16_QUELLE):
                (wurzel / pfad).parent.mkdir(parents=True, exist_ok=True)
                (wurzel / pfad).write_text("E-16", encoding="utf-8")
            gut = {"grund": "entfällt durch E-16", "entscheidung": self.E16, "datum": "2026-12-04"}
            self.assertTrue(mr.entfaellt_gueltig(gut, wurzel))
            self.assertFalse(mr.entfaellt_gueltig({**gut, "entscheidung": self.E16_QUELLE}, wurzel), "_quellen/ ist nicht im Repo")


class RStart3Befund(unittest.TestCase):
    """R-start3, Nachbesserung, Befund 1: Register k11 ohne Code-Umbau sauber. kern.py und backlog.py bleiben, wie sie sind; jede gegenüber 0.18.0 neue
    unaufgelöste Stelle steht mit ganzer Kennung samt Prüfsumme im Teil der Story, die sie eingeführt hat. Eine Stelle mit widerrufbarer Handlung nennt der
    Eintrag in `handlung`, der die Handlung beschreibt (mit Widerrufstest); eine ohne widerrufbare Handlung steht in der eigenen, eng begrenzten Liste
    `unaufgeloest` ({stelle, grund, quelle}). `ausgenommen` deckt nur neue Kettentypen (E1-d2) und keine Stelle mehr."""
    TEILE = REPO / "operator" / "werkzeuge" / "k11-widerruf.d"
    # Stelle -> (Teil der Story, Liste). Quelle der Zuordnung: Docstring `backlog._k9_schalten` (S-459, Nachbesserung Befund 3), CHANGELOG S-471
    # (Teamprüfung verweigert nachmessung_rot), Teil S-446 aus R-start2.
    ERWARTET = {"backlog.py:k9_einschalten_mensch:schalter#952bbb7b3e24a551": ("S-459", "eintraege"),
                "backlog.py:k9_ausschalten_mensch:schalter#9816e6eaba861525": ("S-459", "eintraege"),
                "backlog.py:k9_schalten_mensch:schalter#1ab0dc9640019d82": ("S-817", "eintraege"),  # ./firma k9 schalten (F-226 k1)
                "cli.py:k9_befehl:a.schalter#8a7c26a8185cb3f4": ("S-817", "eintraege"),
                "backlog.py:team_pruefung:_pruefung_eintragen#7e05436ef198cbdf": ("S-471", "unaufgeloest"),  # S-1334: nur Antworttext messlauf_offen
                # O166u: Prüfsumme neu, `_ausfuehren_im_kontext` übernimmt `Verweigert.kette`; Stelle, Teil und Liste unverändert
                "kern.py:_ausfuehren_im_kontext:funktion.__module__#b5d5024ed16ab15a": ("S-446", "unaufgeloest"),
                "kern.py:_ausfuehren_im_kontext:funktion.__name__#b5d5024ed16ab15a": ("S-446", "unaufgeloest")}
    LEER = {"handlungen": set(), "kettentypen": set(), "unaufgeloest": set()}
    QUELLE = ('HANDLUNGEN = ("a.alt", "a.neu")\n', 'nachweis("m.alt")\nnachweis("m.neu")\ndef f(z):\n    kern.nachweis(z[\'a\'])\n')

    def teil(self, story):
        return yaml.safe_load((self.TEILE / f"{story}.yaml").read_text(encoding="utf-8"))

    def stand(self, ordner):
        """Ein Stand mit neuer Handlung a.neu, neuem Kettentyp m.neu und genau einer neuen unaufgelösten Stelle."""
        wurzel = Path(ordner)
        (wurzel / "plattformen").mkdir(exist_ok=True)
        (wurzel / "plattformen" / "dauerauftrag.py").write_text(self.QUELLE[0], encoding="utf-8")
        (wurzel / "plattformen" / "m.py").write_text(self.QUELLE[1], encoding="utf-8")
        basis = wurzel / "basis.json"
        basis.write_text(json.dumps({"commit": "a" * 40, "handlungen": ["a.alt"], "kettentypen": ["m.alt"], "unaufgeloest": []}), encoding="utf-8")
        (stelle,) = mr.grundmenge(wurzel)["unaufgeloest"]
        return wurzel, basis, f"unaufgeloest:{stelle}"

    def pruefe_rstart3_befund_1_jede_stelle_im_teil_ihrer_story(self):
        neu = mr.grundmenge(REPO)["unaufgeloest"] - mr.basis_lesen(REPO / mr.BASIS_DATEI)["unaufgeloest"]
        self.assertEqual(neu, set(self.ERWARTET), "kern.py und backlog.py unverändert: genau diese Stellen mit genau diesen Prüfsummen")
        register = mr._register(REPO)
        self.assertEqual([e["handlung"] for e in register["ausgenommen"] if "unaufgeloest:" in e["handlung"]], [], "ausgenommen nennt keine Stelle")
        for stelle, (story, liste) in self.ERWARTET.items():
            kennung = f"unaufgeloest:{stelle}"
            with self.subTest(stelle=stelle):
                teil = self.teil(story)
                if liste == "eintraege":
                    treffer = [e for e in teil["eintraege"] if not mr.luecken({**self.LEER, "unaufgeloest": {stelle}}, self.LEER, [e])]
                    self.assertTrue(treffer, "im Eintrag, der die Handlung beschreibt")
                    for e in treffer:
                        self.assertRegex(e["handlung"], r"\.einschalten.*\.ausschalten", "der Eintrag nennt die Kettentypen der Stelle")
                        self.assertTrue(e["quelle"].startswith(story))
                        self.assertEqual(mr.register_tests([e], REPO), [], "mit vorhandenem Widerrufstest")
                else:
                    treffer = [e for e in teil.get("unaufgeloest", []) if e["stelle"] == kennung]
                    self.assertEqual(len(treffer), 1)
                    self.assertTrue(treffer[0]["grund"].strip())
                    self.assertTrue(treffer[0]["quelle"].startswith(story))
                fremd = [p.name for p in sorted(self.TEILE.glob("S-*.yaml")) if p.stem != story and kennung in p.read_text(encoding="utf-8")]
                self.assertEqual(fremd, [], "nur im Teil der Story, die sie eingeführt hat")
        self.assertEqual(mr.register_pruefen(REPO), [])

    def test_rstart3_befund_1_negativ_ausgenommen_deckt_keine_stelle(self):
        with tempfile.TemporaryDirectory() as ordner:
            wurzel, basis, stelle = self.stand(ordner)
            ausgenommen = [{"handlung": f"m.neu, Stelle {stelle}", "grund": "keine Befugnis"}]
            self.assertEqual(mr.register_pruefen(wurzel, basis=basis, eintraege=[], ausgenommen=ausgenommen), ["handlung_fehlt:a.neu", stelle],
                             "der Kettentyp ist gedeckt, die Stelle nicht")
            eintrag = {"handlung": f"Handlung mit Widerruf, Stelle {stelle}", "widerruf": "w", "quelle": "S-900"}
            self.assertEqual(mr.luecken(mr.grundmenge(wurzel), mr.basis_lesen(basis), [eintrag]), ["handlung_fehlt:a.neu", "kettentyp_fehlt:m.neu"],
                             "der Weg über einen Eintrag mit Widerrufstest (R-start2) bleibt")

    def test_rstart3_befund_1_negativ_liste_unaufgeloest_deckt_nur_ihre_stelle(self):
        with tempfile.TemporaryDirectory() as ordner:
            wurzel, basis, stelle = self.stand(ordner)

            def pruefen(*liste):
                return mr.register_pruefen(wurzel, basis=basis, eintraege=[], unaufgeloest=list(liste))
            offen = ["handlung_fehlt:a.neu", "kettentyp_fehlt:m.neu"]
            gut = {"stelle": stelle, "grund": "keine Befugnis", "quelle": "S-900"}
            self.assertEqual(pruefen(), [*offen, stelle])
            self.assertEqual(pruefen(gut), offen, "deckt genau die Stelle, nie Handlung oder Kettentyp")
            for text in ("a.neu", "m.neu", f"{stelle} m.neu"):
                with self.subTest(text=text):
                    self.assertEqual(pruefen({**gut, "stelle": text}), [*offen, stelle, "unaufgeloest_form:0"])
            self.assertEqual(pruefen({**gut, "handlung": "a.neu"}), [*offen, stelle, "unaufgeloest_felder:0"])
            self.assertEqual(pruefen({k: v for k, v in gut.items() if k != "quelle"}), [*offen, stelle, "unaufgeloest_felder:0"])
            self.assertEqual(pruefen({**gut, "quelle": " "}), [*offen, stelle, "unaufgeloest_ohne_quelle:0"])
            fremd = f"{stelle[:-16]}{'0' * 16}"
            self.assertEqual(pruefen({**gut, "stelle": fremd}), [*offen, stelle], "eine andere Prüfsumme deckt die Stelle nicht")
            with self.assertRaises(mr.MessregelFehler):
                mr.register_pruefen(wurzel, basis=basis, eintraege=[], unaufgeloest=[stelle])

    def pruefe_rstart3_befund_1_negativ_teile_pruefen_die_liste(self):
        import shutil
        gr = mr.geteilte_register
        with tempfile.TemporaryDirectory() as ordner:
            repo = Path(ordner)
            (repo / gr.REGISTER).parent.mkdir(parents=True)
            shutil.copy(REPO / gr.REGISTER, repo / gr.REGISTER)
            shutil.copytree(REPO / gr.TEILE, repo / gr.TEILE)
            bestand = gr.pruefen(repo)["unaufgeloest"]
            self.assertEqual(len(bestand), 3, "S-446 (zwei) und S-471 (eine)")
            gut = {"stelle": "unaufgeloest:m.py:f:x#" + "a" * 16, "grund": "g", "quelle": "S-900, Probe"}

            def schreiben(story, *liste):
                (repo / gr.TEILE / f"{story}.yaml").write_text(yaml.safe_dump({"eintraege": [], "unaufgeloest": list(liste)}, allow_unicode=True),
                                                               encoding="utf-8")
            schreiben("S-900", gut)
            self.assertEqual(gr.pruefen(repo)["unaufgeloest"], [*bestand, gut])
            for grund, story, e in (("quelle_fremd:S-900", "S-900", {**gut, "quelle": "S-901"}),
                                    ("eintrag_unvollstaendig:S-900", "S-900", {**gut, "grund": " "}),
                                    ("eintrag_unvollstaendig:S-900", "S-900", {k: v for k, v in gut.items() if k != "stelle"})):
                with self.subTest(grund=grund):
                    schreiben(story, e)
                    with self.assertRaises(gr.RegisterFehler) as f:
                        gr.pruefen(repo)
                    self.assertTrue(str(f.exception).startswith(grund), f.exception)
            schreiben("S-900", gut)
            schreiben("S-901", {**gut, "quelle": "S-901"})
            with self.assertRaises(gr.RegisterFehler) as f:
                gr.pruefen(repo)
            self.assertTrue(str(f.exception).startswith("stelle_doppelt:S-901"), f.exception)


class Ausgenommen(unittest.TestCase):
    """Z36-k11: `ausgenommen` mit Pflichtfeld Grund; es deckt nie eine Handlung eines Dauerauftrags."""

    def pruefen(self, ausgenommen):
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            (wurzel / "plattformen").mkdir()
            (wurzel / "plattformen" / "dauerauftrag.py").write_text('HANDLUNGEN = ("a.alt", "a.neu")\n', encoding="utf-8")
            (wurzel / "plattformen" / "m.py").write_text('nachweis("m.alt")\nnachweis("m.neu")\n', encoding="utf-8")
            basis = wurzel / "basis.json"
            basis.write_text(json.dumps({"commit": "a" * 40, "handlungen": ["a.alt"], "kettentypen": ["m.alt"], "unaufgeloest": []}), encoding="utf-8")
            return mr.register_pruefen(wurzel, basis=basis, eintraege=[], ausgenommen=ausgenommen)

    def test_mit_grund_deckt_den_kettentyp_und_nie_die_handlung(self):
        self.assertEqual(self.pruefen([{"handlung": "m.neu und a.neu", "grund": "keine widerrufbare Handlung"}]), ["handlung_fehlt:a.neu"])

    def test_negativ_ohne_grund_deckt_nichts(self):
        for grund in ({}, {"grund": " "}):
            with self.subTest(grund=grund):
                self.assertEqual(self.pruefen([{"handlung": "m.neu", **grund}]),
                                 ["handlung_fehlt:a.neu", "kettentyp_fehlt:m.neu", "ausgenommen_ohne_grund:0"])

    def test_negativ_keine_liste(self):
        with self.assertRaises(mr.MessregelFehler):
            self.pruefen(["m.neu"])

    def pruefe_echtes_register_nennt_je_ausnahme_einen_grund(self):
        daten = mr._register(REPO)
        self.assertEqual(mr.ausgenommen_fehler(daten.get("ausgenommen", [])), [])


class Negativ(WegTest):
    """k11-Negativ. Belegt sind die bestehenden Sperren an Dauerauftrag und Go vorab (Schlüssel: test_arbeitsplatz, Vollmacht: test_vollmacht). Dass ein neuer
    Dauerauftrag unter Vollmacht nach dem Widerruf des Gründers als Widerruf des Widerrufs zählt und verweigert wird (Entscheidung E3 des Gründers 03.12.),
    prüft `WiderrufDesWiderrufs`."""

    def test_kein_agent_widerruft_widerruf_des_gruenders(self):
        kennung = self.erteilt()
        self.ok(self.go_vorab())
        self.ok(self.mensch(dauerauftrag.widerrufen_mensch, "gruender", kennung, "zurück"))
        self.ok(self.mensch(planung.go_vorab_widerrufen_mensch, "gruender", self.p))

        def stand():
            with kern.lesen() as db:
                return ([tuple(z) for z in db.execute("SELECT id, widerrufen, widerruf_von FROM dauerauftraege ORDER BY rowid")],
                        tuple(db.execute("SELECT go_vorab, go_vorab_widerruf_von FROM planungen WHERE id = ?", (self.p,)).fetchone()))
        vorher = stand()
        self.assertTrue(vorher[0][0][1])
        self.assertEqual(vorher[1], ("widerrufen", "gruender"))
        for agent in ("stabs-agent", "unternehmensarchitekt", "einheit-a-po", "a1-po", "a1-autor-1"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(dauerauftrag.erteilen_mensch("gruender", ["story.fortsetzen"]))
                self.nein(planung.go_vorab_mensch("gruender", self.p, "wieder"))
        schritt = self.ok(self.anlegen("stabs-agent", self.story, art="probe"))["id"]
        with self.architekt_sitzung():
            self.verweigert(self.firma("aussen", "beginnen", schritt, *self.da(kennung)), "dauerauftrag_widerrufen")
            for befehl in (("dauerauftrag", "erteilen", "--umfang", "story.fortsetzen"), ("planung", "go-vorab", self.p, "--grund", "wieder")):
                with self.subTest(befehl=befehl):
                    self.verweigert(self.firma(*befehl, *self.chat()), "nur_gruender_terminal")
        self.assertEqual(stand(), vorher)


class WiderrufDesWiderrufs(test_vollmacht_zeilen.Basis):
    """S-477, k11-Negativ, Entscheidung E3 des Gründers 03.12.: Widerruft Gruender einen Dauerauftrag, erteilt der Architekt unter Vollmacht (E16-13, echter
    Block) keinen neuen, der eine der zurückgenommenen Handlungen wieder deckt (`vollmacht_widerruf_des_gruenders`), bis Gruender selbst im eigenen Terminal
    neu erteilt. Die Regel schränkt nur ein und hat keinen Schalter."""
    UMFANG = ("dauerauftrag", "erteilen", "--umfang", "story.fortsetzen")

    def zurueckgenommen(self):
        kennung = self.gruender(dauerauftrag.erteilen_mensch, ["story.fortsetzen"])["id"]
        self.gruender(dauerauftrag.widerrufen_mensch, kennung, "zurück")
        self.assertEqual(self.wert("SELECT widerruf_akteur FROM dauerauftraege WHERE id = ?", kennung), dauerauftrag.GRUENDER)
        return kennung

    def zahl(self):
        return self.wert("SELECT COUNT(*) FROM dauerauftraege")

    def test_s477_neu_erteilen_nach_widerruf_des_gruenders_verweigert(self):
        self.zurueckgenommen()
        self.verweigert(dauerauftrag.WIDERRUF_DES_GRUENDERS, *self.UMFANG, "--mensch", "gruender")
        self.assertEqual((self.zahl(), self.meldungen()), (1, []))

    def test_s477_negativ_obermenge_deckt_die_zurueckgenommene_handlung_wieder(self):
        self.zurueckgenommen()
        antwort = self.im_weg("dauerauftrag.erteilen", lambda: dauerauftrag.erteilen_mensch("gruender", ["story.fortsetzen", "verwerfen"]))
        self.assertEqual(self.nein(antwort, dauerauftrag.WIDERRUF_DES_GRUENDERS)["daten"]["handlungen"], ["story.fortsetzen"])
        self.assertEqual((self.zahl(), self.meldungen()), (1, []))

    def test_s477_andere_handlung_bleibt_unter_vollmacht_erteilbar(self):
        self.zurueckgenommen()
        self.handeln("dauerauftrag.erteilen", "dauerauftrag", "erteilen", "--umfang", "verwerfen")
        self.assertEqual(self.zahl(), 2)

    def test_s477_gegenprobe_gruender_erteilt_selbst_neu(self):
        self.zurueckgenommen()
        self.gruender(dauerauftrag.erteilen_mensch, ["story.fortsetzen"])
        self.handeln("dauerauftrag.erteilen", *self.UMFANG)
        self.assertEqual(self.zahl(), 3)

    def test_s477_negativ_neu_erteilt_und_wieder_widerrufen_sperrt_weiter(self):
        self.zurueckgenommen()
        self.zurueckgenommen()
        self.verweigert(dauerauftrag.WIDERRUF_DES_GRUENDERS, *self.UMFANG, "--mensch", "gruender")
        self.assertEqual(self.zahl(), 2)

    def test_s477_widerruf_des_architekten_unter_vollmacht_zaehlt_nicht(self):
        kennung = self.gruender(dauerauftrag.erteilen_mensch, ["story.fortsetzen"])["id"]
        self.handeln("dauerauftrag.widerrufen", "dauerauftrag", "widerrufen", kennung)
        self.assertEqual(self.wert("SELECT widerruf_akteur FROM dauerauftraege WHERE id = ?", kennung), "unternehmensarchitekt")
        with kern.lesen() as db:
            self.assertEqual(dauerauftrag.vom_gruender_zurueckgenommen(db, ["story.fortsetzen"]), [])
        self.handeln("dauerauftrag.erteilen", *self.UMFANG)
        self.assertEqual(self.zahl(), 2)

    def test_s477_negativ_bestand_ohne_akteur_zaehlt_als_widerruf_des_gruenders(self):
        kennung = self.zurueckgenommen()
        with kern.transaktion() as db:
            db.execute("UPDATE dauerauftraege SET widerruf_akteur = '' WHERE id = ?", (kennung,))
        self.verweigert(dauerauftrag.WIDERRUF_DES_GRUENDERS, *self.UMFANG, "--mensch", "gruender")

    def test_s477_der_gruender_selbst_bleibt_frei(self):
        self.zurueckgenommen()
        self.gruender(dauerauftrag.erteilen_mensch, ["story.fortsetzen"])
        self.assertEqual(self.zahl(), 2)

    def test_s477_befund_kaskade_des_vollmachtwiderrufs_zaehlt_als_widerruf_des_gruenders(self):
        """Befund 1 der Nachbesserung: Widerruft Gruender die Vollmacht, erlöschen die unter ihr erteilten Daueraufträge mit `widerruf_von` gruender und
        `widerruf_akteur` mensch:gruender (`vollmacht.widerrufen_mensch`). Das ist der Widerruf der Grundlage durch den Gründer (E3): Auch nachdem Gruender die
        Vollmacht wieder gesetzt hat, erteilt der Architekt dieselbe Handlung nicht neu. Gegenprobe: Erteilt Gruender sie selbst, geht es wieder."""
        self.handeln("dauerauftrag.erteilen", *self.UMFANG)
        kennung = self.wert("SELECT id FROM dauerauftraege ORDER BY rowid DESC LIMIT 1")
        with self.als(None):
            self.assertEqual(self.ok(vollmacht.widerrufen_mensch("gruender"))["dauerauftraege"], [kennung])
        self.assertEqual(self.wert("SELECT widerruf_von || '|' || widerruf_akteur || '|' || widerruf_grund FROM dauerauftraege WHERE id = ?", kennung),
                         f"gruender|{dauerauftrag.GRUENDER}|Vollmacht widerrufen")
        with self.als(None):
            self.ok(vollmacht.setzen_mensch("gruender", test_vollmacht_zeilen.BLOCK["fassung"]))
        with kern.lesen() as db:
            self.assertEqual(dauerauftrag.vom_gruender_zurueckgenommen(db, ["story.fortsetzen", "verwerfen"]), ["story.fortsetzen"])
        nachrichten = len(self.meldungen())
        self.verweigert(dauerauftrag.WIDERRUF_DES_GRUENDERS, *self.UMFANG, "--mensch", "gruender")
        self.assertEqual((self.zahl(), len(self.meldungen())), (1, nachrichten))
        self.gruender(dauerauftrag.erteilen_mensch, ["story.fortsetzen"])
        self.handeln("dauerauftrag.erteilen", *self.UMFANG)
        self.assertEqual(self.zahl(), 3)

    def test_s477_befund_eigene_zeile_vor_dem_widerruf_hebt_die_sperre_nicht_auf(self):
        """Befund 2 der Nachbesserung: Eine Zeile Gruenders hebt die Sperre nur auf, wenn sie nicht vor dem letzten Widerruf erteilt wurde. Gruender erteilt DA-1 und
        DA-2 mit derselben Handlung und widerruft danach nur DA-2. DA-1 gilt weiter, ist aber älter als der Widerruf: Der Architekt erteilt unter Vollmacht
        nicht neu. Die Erteilung von DA-1 liegt eine Stunde zurück, sonst fiele sie in dieselbe Sekunde wie der Widerruf."""
        erster = self.gruender(dauerauftrag.erteilen_mensch, ["story.fortsetzen"])["id"]
        frueher = (kern.zeit_lesen(self.wert("SELECT erteilt FROM dauerauftraege WHERE id = ?", erster)) - datetime.timedelta(hours=1)).isoformat(timespec="seconds")
        with kern.transaktion() as db:
            db.execute("UPDATE dauerauftraege SET erteilt = ?, beginn = ? WHERE id = ?", (frueher, frueher, erster))
        self.zurueckgenommen()
        with self.als(None):
            gilt = {z["id"]: z["gilt"] for z in self.ok(dauerauftrag.liste_mensch())["dauerauftraege"]}
        self.assertTrue(gilt[erster], "DA-1 ist nicht widerrufen")
        with kern.lesen() as db:
            self.assertEqual(dauerauftrag.vom_gruender_zurueckgenommen(db, ["story.fortsetzen"]), ["story.fortsetzen"])
        self.verweigert(dauerauftrag.WIDERRUF_DES_GRUENDERS, *self.UMFANG, "--mensch", "gruender")
        self.assertEqual((self.zahl(), self.meldungen()), (2, []))


if __name__ == "__main__":
    unittest.main()
