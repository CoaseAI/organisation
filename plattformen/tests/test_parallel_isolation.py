"""S-426 (Z-38 A-k25, T-102, T-103): Isolation der parallelen Suite (`parallel_suite.py`). Die Läufe gehen über `prueflauf.commit_pruefen`, also denselben Weg wie
Zustimmungs- und Messlauf, auf Probesuiten. Die Probesuite der Abdeckung nutzt dasselbe Protokoll wie `hilfe.py` (beobachtungen_ausgeben, beobachtungen_laden)."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

import hilfe  # zuerst: legt plattformen/ in sys.path, auch unter pytest
import abdeckung_suite as ab
import kern
import parallel_suite as ps
import prueflauf
import test_parallel_suite as basis
import test_prueflauf as tp

TESTS = Path(__file__).resolve().parent
BEFEHL = basis.BEFEHL

# Die Hilfe der Probesuite: Wer läuft, merkt sich seinen Namen; die Übergabe reicht ihn in den Prozess `zuletzt`.
PROBE_HILFE = """\
GESEHEN = set()


def beobachtungen_ausgeben():
    return sorted(GESEHEN)


def beobachtungen_laden(daten):
    GESEHEN.update(daten)
"""


def beobachtet(klasse, name, kopf=""):
    return f"import unittest\nimport hilfe\n{kopf}\n\nclass {klasse}(unittest.TestCase):\n    def test_sieht(self):\n        hilfe.GESEHEN.add({name!r})\n"


# Wie test_zz_abdeckung: grün nur, wenn die Beobachtungen aller anderen Dateien da sind. Nichts wird übersprungen.
ABDECKUNG = """\
import unittest
import hilfe

KENNZEICHEN


class Abdeckung(unittest.TestCase):
    def test_alle_gesehen(self):
        self.assertEqual(sorted(hilfe.GESEHEN), ['a', 'b', 'c', 's'])
""".replace("KENNZEICHEN", 'PARALLEL = "zuletzt"')  # nicht am Zeilenanfang dieser Datei: Sie selbst läuft parallel

ABDECKUNG_SUITE = {"tests/hilfe.py": PROBE_HILFE, "tests/test_a.py": beobachtet("A", "a"), "tests/test_b.py": beobachtet("B", "b"),
                   "tests/test_c.py": beobachtet("C", "c"), "tests/test_s.py": beobachtet("S", "s", 'PARALLEL = "seriell"'),
                   "tests/test_zz_abdeckung.py": ABDECKUNG}

# Eine isolierte Datei: legt in TMPDIR, COASE_HOME und HOME dieselbe Datei an und darf dort nie die einer anderen finden, solange beide parallel laufen.
ALLEIN = """\
import os
import unittest


class {klasse}(unittest.TestCase):
    def test_eigene_ordner(self):
        for name in ("TMPDIR", "COASE_HOME", "HOME"):
            with open(os.path.join(os.environ[name], "marke"), "x") as f:
                f.write("{klasse}")
        if "COASE_HOME" in os.environ:
            platz = os.path.basename(os.path.dirname(os.environ["TMPDIR"]))
            print("ORT", platz, os.path.relpath(os.environ["COASE_HOME"], os.environ["TMPDIR"]))
"""


@tp.mit_sandbox
class ProbeSuite(tp.PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.modell_mit({"id": "seriell", "art": "test", "befehl": BEFEHL, "zeitlimit_s": 120},
                        {"id": "parallel", "art": "test", "befehl": BEFEHL, "zeitlimit_s": 120, "prozesse": 2},
                        {"id": "knapp", "art": "test", "befehl": BEFEHL, "zeitlimit_s": 8, "prozesse": 2})

    def produkt(self, dateien):
        """Wie `PrueflaufTest.produkt`, aber nur mit den Dateien der Probesuite: ohne dessen test_probe.py."""
        return self.produkt_aus_vorlage({}, dateien)

    def lauf(self, dateien, *pruefungen):
        repo = self.produkt(dateien)
        commit = self.git(repo, "rev-parse", "HEAD")
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        return [prueflauf.commit_pruefen(p, tp.PRODUKT, commit, m) for p in pruefungen], (commit, m)


class AbdeckungUeberProzesse(ProbeSuite):
    """T-102."""

    def test_zuletzt_sieht_alle_prozesse_wie_seriell(self):
        (seriell, parallel), _ = self.lauf(ABDECKUNG_SUITE, "seriell", "parallel")
        self.assertEqual((seriell["ergebnis"], parallel["ergebnis"]), ("gruen", "gruen"), parallel["ausgabe"])
        self.assertEqual(parallel["befund"], seriell["befund"])
        self.assertEqual(parallel["befund"]["tests"], 5)
        self.assertIn("von 4 (seriell): 1 Dateien", parallel["ausgabe"])
        self.assertIn("von 4 (zuletzt): 1 Dateien", parallel["ausgabe"])

    def test_eingebauter_fehler_eine_beobachtung_fehlt(self):
        """T-102 mit eingebautem Fehler: Eine Datei beobachtet nichts mehr, die Abdeckung in einem anderen Prozess wird rot."""
        stumm = "import unittest\n\n\nclass B(unittest.TestCase):\n    def test_sieht(self):\n        pass\n"
        (parallel,), _ = self.lauf({**ABDECKUNG_SUITE, "tests/test_b.py": stumm}, "parallel")
        self.assertEqual(parallel["ergebnis"], "rot", parallel["ausgabe"])
        self.assertEqual(len(parallel["befund"]["namen"]), 1)
        self.assertIn("test_alle_gesehen", parallel["befund"]["namen"][0])

    def test_eingebauter_fehler_uebergabe_geht_verloren(self):
        """Löscht ein Prozess seine Übergabe, ist er rot, auch wenn alle seine Tests grün sind. Hier beim seriellen Prozess."""
        weg = "import atexit\nimport os\n" + beobachtet("S", "s", 'PARALLEL = "seriell"') + \
              f"\natexit.register(lambda: os.unlink(os.path.join(os.environ['TMPDIR'], {ps.UEBERGABE_NAME!r})))\n"
        (parallel,), _ = self.lauf({**ABDECKUNG_SUITE, "tests/test_s.py": weg}, "parallel")
        self.assertEqual(parallel["ergebnis"], "rot", parallel["ausgabe"])
        self.assertIn("rot uebergabe_fehlt", parallel["ausgabe"])

    def test_jedes_ueberspringen_wird_gemeldet(self):
        aus = "import unittest\n\n\nclass C(unittest.TestCase):\n    @unittest.skip('grund-der-ausnahme')\n    def test_aus(self):\n        pass\n"
        (parallel,), _ = self.lauf({**ABDECKUNG_SUITE, "tests/test_d.py": aus}, "parallel")
        self.assertEqual((parallel["ergebnis"], parallel["grund"]), ("rot", "tests_uebersprungen"), parallel["ausgabe"])
        zeilen = [z for z in parallel["ausgabe"].splitlines() if z.startswith("übersprungen: ")]
        self.assertEqual(len(zeilen), 1, parallel["ausgabe"])
        self.assertIn("test_aus", zeilen[0])
        self.assertIn("grund-der-ausnahme", zeilen[0])

    def test_unbekannte_kennzeichnung_startet_nichts(self):
        (parallel,), _ = self.lauf({**ABDECKUNG_SUITE, "tests/test_a.py": beobachtet("A", "a", 'PARALLEL = "serial"')}, "parallel")
        self.assertEqual((parallel["ergebnis"], parallel["grund"]), ("fehler", "parallel_kennzeichnung"), parallel["ausgabe"])
        self.assertIn("test_a.py", parallel["ausgabe"])
        self.assertEqual(parallel["befund"], {})


class Isolation(ProbeSuite):
    def test_jeder_prozess_hat_eigenes_temp_und_coase_home(self):
        (parallel,), _ = self.lauf({"tests/test_a.py": ALLEIN.format(klasse="A"), "tests/test_b.py": ALLEIN.format(klasse="B")}, "parallel")
        self.assertEqual(parallel["ergebnis"], "gruen", parallel["ausgabe"])
        orte = [z.split()[1:] for z in parallel["ausgabe"].splitlines() if z.startswith("ORT ")]
        self.assertEqual(len(orte), 2, parallel["ausgabe"])
        self.assertEqual(len({o[0] for o in orte}), 2, "zwei Prozesse, zwei Plätze")
        self.assertEqual({o[1] for o in orte}, {"coase_home"}, "COASE_HOME liegt im eigenen TMPDIR")

    def test_negativ_gemeinsame_ordner_fallen_in_einem_prozess_auf(self):
        """Gegenprobe zum Test davor: Seriell teilen sich beide Dateien die Ordner, und dieselbe Probe wird rot. Sie misst also wirklich die Trennung."""
        gemeinsam = ALLEIN.replace('("TMPDIR", "COASE_HOME", "HOME")', '("TMPDIR", "HOME")')  # seriell gibt es kein COASE_HOME
        (seriell, parallel), _ = self.lauf({"tests/test_a.py": gemeinsam.format(klasse="A"), "tests/test_b.py": gemeinsam.format(klasse="B")},
                                           "seriell", "parallel")
        self.assertEqual((seriell["ergebnis"], parallel["ergebnis"]), ("rot", "gruen"), seriell["ausgabe"] + parallel["ausgabe"])


class GeaenderteReihenfolge(ProbeSuite):
    """T-103: Gleichwertigkeit am Commit, auch wenn sich Verteilung und Reihenfolge ändern."""

    DATEIEN = ("test_a.py", "test_b.py", "test_c.py", "test_d.py", "test_e.py")

    def gewichten(self, zeiten):
        ziel = ps.zeiten_pfad("parallel")
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text(json.dumps(zeiten), encoding="utf-8")

    @staticmethod
    def verteilung(ausgabe):
        return sorted(z for z in ausgabe.splitlines() if z.startswith("Dateien: "))

    def zwei_reihenfolgen(self, dateien):
        (seriell,), (commit, m) = self.lauf(dateien, "seriell")
        laeufe = []
        for zeiten in (dict(zip(self.DATEIEN, (50, 40, 3, 2, 1))), dict(zip(self.DATEIEN, (1, 2, 3, 40, 50)))):
            self.gewichten(zeiten)
            laeufe.append(prueflauf.commit_pruefen("parallel", tp.PRODUKT, commit, m))
        self.assertNotEqual(self.verteilung(laeufe[0]["ausgabe"]), self.verteilung(laeufe[1]["ausgabe"]), "die Probe hat nichts geändert")
        return seriell, laeufe

    def test_negativtest_gleiches_ergebnis_bei_geaenderter_reihenfolge(self):
        dateien = {f"tests/{name}": basis.quelltext(name[5].upper(), i + 1) for i, name in enumerate(self.DATEIEN)}
        dateien["tests/test_d.py"] = basis.quelltext("D", 4, "    def test_rot(self):\n        self.fail('absichtlich')\n")
        seriell, laeufe = self.zwei_reihenfolgen(dateien)
        for parallel in laeufe:
            self.assertEqual((parallel["ergebnis"], parallel["befund"]), (seriell["ergebnis"], seriell["befund"]), parallel["ausgabe"])
            self.assertEqual(basis.lief(parallel["ausgabe"]), basis.lief(seriell["ausgabe"]))
        self.assertEqual((seriell["ergebnis"], seriell["befund"]["tests"]), ("rot", 16))

    def test_isolierte_dateien_bleiben_gruen_in_jeder_reihenfolge(self):
        """Jede Datei setzt einen Zustand im Prozess und stellt ihn wieder her; keine verlässt sich auf eine andere."""
        sauber = ("import os\nimport unittest\n\n\nclass {k}(unittest.TestCase):\n    def test_allein(self):\n"
                  "        self.assertNotIn('PROBE', os.environ)\n        os.environ['PROBE'] = '1'\n        self.addCleanup(os.environ.pop, 'PROBE')\n")
        seriell, laeufe = self.zwei_reihenfolgen({f"tests/{n}": sauber.format(k=n[5].upper()) for n in self.DATEIEN})
        self.assertEqual([r["ergebnis"] for r in (seriell, *laeufe)], ["gruen"] * 3, laeufe[1]["ausgabe"])

    def test_eingebauter_fehler_abhaengigkeit_von_der_reihenfolge_faellt_auf(self):
        """Eine Datei lässt Zustand liegen, den eine andere nicht verträgt: seriell rot, getrennt auf Prozesse grün. Genau diese Abweichung zeigt der Vergleich."""
        schmutzig = "import os\nimport unittest\n\n\nclass A(unittest.TestCase):\n    def test_liegen_lassen(self):\n        os.environ['PROBE'] = '1'\n"
        empfindlich = "import os\nimport unittest\n\n\nclass B(unittest.TestCase):\n    def test_sauber(self):\n        self.assertNotIn('PROBE', os.environ)\n"
        (seriell, parallel), _ = self.lauf({"tests/test_a.py": schmutzig, "tests/test_b.py": empfindlich}, "seriell", "parallel")
        self.assertNotEqual((seriell["ergebnis"], seriell["befund"]), (parallel["ergebnis"], parallel["befund"]))


class Wanduhrzeit(ProbeSuite):
    """Das Zeitlimit (`knapp`: 8 s) gilt über alle Phasen als Wanduhrzeit."""

    @staticmethod
    def schlaeft(klasse, sekunden, kopf=""):
        return f"import time\nimport unittest\n{kopf}\n\nclass {klasse}(unittest.TestCase):\n    def test_schlaeft(self):\n        time.sleep({sekunden})\n"

    def test_parallel_unter_dem_limit_ist_gruen_obwohl_die_summe_darueber_liegt(self):
        (parallel,), _ = self.lauf({"tests/test_a.py": self.schlaeft("A", 5), "tests/test_b.py": self.schlaeft("B", 5)}, "knapp")
        self.assertEqual(parallel["ergebnis"], "gruen", parallel["ausgabe"])

    def test_negativ_phasen_zusammen_ueber_dem_limit(self):
        """Jede Phase für sich bliebe unter 8 s, zusammen nicht: `fehler zeitlimit`, nie grün."""
        (parallel,), _ = self.lauf({"tests/test_a.py": self.schlaeft("A", 5), "tests/test_b.py": self.schlaeft("B", 0),
                                    "tests/test_s.py": self.schlaeft("S", 5, 'PARALLEL = "seriell"')}, "knapp")
        self.assertEqual((parallel["ergebnis"], parallel["grund"]), ("fehler", "zeitlimit"), parallel["ausgabe"])
        self.assertEqual(parallel["befund"], {})

    def test_negativ_ein_paralleler_prozess_ueber_dem_limit(self):
        (parallel,), _ = self.lauf({"tests/test_a.py": self.schlaeft("A", 60), "tests/test_b.py": self.schlaeft("B", 0)}, "knapp")
        self.assertEqual((parallel["ergebnis"], parallel["grund"]), ("fehler", "zeitlimit"), parallel["ausgabe"])


class Ablauf(tp.PrueflaufTest):
    """Phasen, Restzeit und JUnit ohne Sandbox, mit einem nachgestellten Einzellauf."""

    def laufen(self, dauer=0.0, zeitlimit=60, bericht='<testsuite tests="1" />', ende="Ran 1 test in 0s\n\nOK\n", quellen=None):
        quellen = quellen or {"test_a.py": "", "test_b.py": "", "test_s.py": 'PARALLEL = "seriell"\n', "test_zz.py": 'PARALLEL = "zuletzt"\n'}
        temp = self.home / "temp"
        temp.mkdir(exist_ok=True)
        aufrufe, uhr = [], [1000.0]

        def exportieren(ziel):
            (ziel / "tests").mkdir(parents=True)
            for name, text in quellen.items():
                (ziel / "tests" / name).write_text(text, encoding="utf-8")

        def einzellauf(art, argv, baum, platz, rest, lesbar):
            dateien = argv[5:]
            eingang = None if argv[4] == "-" else json.loads(Path(argv[4]).read_text(encoding="utf-8"))
            aufrufe.append((dateien, rest, eingang))
            (platz / "tmp").mkdir()
            (platz / "tmp" / ps.UEBERGABE_NAME).write_text(json.dumps({"daten": dateien}), encoding="utf-8")
            if bericht is not None:
                (platz / "tmp" / ps.JUNIT_NAME).write_text(bericht, encoding="utf-8")
            (platz.parent / f"{platz.name}.ausgabe").write_text(ende, encoding="utf-8")
            if len(dateien) == 1 and dateien[0] != "test_zz.py":
                uhr[0] += dauer / (3 if dateien[0] != "test_s.py" else 1)
            return "gruen", "", ""

        pruefung = {"id": "p", "befehl": BEFEHL, "zeitlimit_s": zeitlimit, "prozesse": 2}
        with mock.patch.object(ps.time, "monotonic", lambda: uhr[0]):
            ergebnis = ps.laufen(pruefung, None, "python3", temp, (), exportieren, einzellauf, lambda datei, _: datei.read_text(encoding="utf-8"), 10 ** 7)
        return ergebnis, aufrufe

    def test_phasen_nacheinander_und_zuletzt_bekommt_alle_uebergaben(self):
        (ergebnis, grund, _), aufrufe = self.laufen()
        self.assertEqual((ergebnis, grund), ("gruen", ""))
        self.assertEqual(sorted(a[0] for a in aufrufe[:2]), [["test_a.py"], ["test_b.py"]])
        self.assertEqual([a[0] for a in aufrufe[2:]], [["test_s.py"], ["test_zz.py"]])
        self.assertEqual([a[2] for a in aufrufe[:3]], [None, None, None])
        self.assertEqual(sorted(aufrufe[3][2]), [["test_a.py"], ["test_b.py"], ["test_s.py"]])

    def test_spaetere_phase_bekommt_nur_den_rest_und_ohne_rest_startet_sie_nicht(self):
        (ergebnis, _, _), aufrufe = self.laufen(dauer=30)
        self.assertEqual(ergebnis, "gruen")
        self.assertEqual([a[1] for a in aufrufe], [60, 60, 40.0, 10.0])
        (ergebnis, grund, ausgabe), aufrufe = self.laufen(dauer=90)
        self.assertEqual((ergebnis, grund), ("fehler", "zeitlimit"))
        self.assertEqual(len(aufrufe), 2)
        self.assertIn("NICHT GELAUFEN (Zeitlimit): test_s.py", ausgabe)
        self.assertIn("NICHT GELAUFEN (Zeitlimit): test_zz.py", ausgabe)
        self.assertNotEqual(prueflauf.unittest_summe(ausgabe), "")

    def test_junit_fehlt_oder_weicht_ab_ist_nie_gruen(self):
        for bericht, grund in ((None, "junit_fehlt"), ("kein xml", "junit_fehlt"), ('<testsuite tests="2" />', "junit_abweichung"),
                               ('<testsuite tests="1"><testcase name="x"><failure /></testcase></testsuite>', "junit_abweichung")):
            with self.subTest(bericht=bericht):
                (ergebnis, ist, _), _ = self.laufen(bericht=bericht)
                self.assertEqual((ergebnis, ist), ("rot", grund))


class JUnit(tp.PrueflaufTest):
    def test_namen_aller_prozesse_in_einem_befund(self):
        """Auch ohne die Ausgaben der Prozesse liest `unittest_befund` Zahlen und alle Namen aus dem Zusammengeführten."""
        eins = ps.junit_lesen(b'<testsuite tests="3"><testcase name="test_a (m.A.test_a)"><failure message="" /></testcase></testsuite>')
        zwei = ps.junit_lesen(b'<testsuite tests="2"><testcase name="test_b (m.B.test_b)"><error message="" /></testcase>'
                              b'<testcase name="test_c (m.B.test_c)"><skipped message="spaeter&#10;Ran 9 tests in 1s" /></testcase></testsuite>')
        self.assertTrue(ps.junit_passt(eins, (3, "FAILED (failures=1)")))
        self.assertTrue(ps.junit_passt(zwei, (2, "FAILED (errors=1, skipped=1)")))
        text = ps.namen_zusammenfuehren([eins, None, zwei]) + ps.gemeinsame_summe([(3, "FAILED (failures=1)"), (2, "FAILED (errors=1, skipped=1)")], True, 1.0)
        datei = self.home / "j.ausgabe"
        datei.write_text(text, encoding="utf-8")
        self.assertEqual(prueflauf.unittest_befund(datei),
                         {"tests": 5, "fehlschlaege": 1, "fehler": 1, "uebersprungen": 1, "namen": ["test_a (m.A.test_a)", "test_b (m.B.test_b)"]})
        self.assertIn("übersprungen: test_c (m.B.test_c): spaeter Ran 9 tests in 1s\n", text)

    def test_ohne_dtd_und_nur_die_erwartete_form(self):
        for inhalt in (None, b'<!DOCTYPE x [<!ENTITY a "b">]><testsuite tests="1" />', '<testsuite tests="1" />'.encode("utf-16"),
                       b'<testsuite />', b'<testsuite tests="-1" />', b'<anders tests="1" />', b'<testsuite tests="1"><testcase name="x" /></testsuite>'):
            with self.subTest(inhalt=inhalt):
                self.assertIsNone(ps.junit_lesen(inhalt))


class OhneLinks(tp.PrueflaufTest):
    """FR-181, Hinweis 2: Weder die Datei noch der Ordner `tmp` davor darf ein Link sein."""

    def test_tmp_als_link_wird_nicht_gelesen(self):
        fremd = self.home / "fremd"
        fremd.mkdir()
        (fremd / ps.ZEITEN_NAME).write_text('{"test_a.py": 7}', encoding="utf-8")
        platz = self.home / "platz"
        platz.mkdir()
        os.symlink(fremd, platz / "tmp")
        self.assertIsNone(ps._aus_tmp(platz, ps.ZEITEN_NAME, 1000))
        (platz / "tmp").unlink()
        (platz / "tmp").mkdir()
        os.symlink(fremd / ps.ZEITEN_NAME, platz / "tmp" / ps.ZEITEN_NAME)
        self.assertIsNone(ps._aus_tmp(platz, ps.ZEITEN_NAME, 1000))
        (platz / "tmp" / ps.ZEITEN_NAME).unlink()
        (platz / "tmp" / ps.ZEITEN_NAME).write_text("{}", encoding="utf-8")
        self.assertEqual(ps._aus_tmp(platz, ps.ZEITEN_NAME, 1000), b"{}")
        self.assertIsNone(ps._aus_tmp(platz, ps.ZEITEN_NAME, 1))

    def test_kennzeichnung_nur_aus_gewoehnlichen_dateien_ohne_link(self):
        """FR-185: `kennzeichen` liest den Export außerhalb der Sandbox. Ein Link, eine Pipe, ein Ordner und eine zu große Datei sind `ValueError`."""
        echt = self.home / "test_echt.py"
        echt.write_text('PARALLEL = "seriell"\n', encoding="utf-8")
        self.assertEqual(ps.kennzeichen(echt), ps.SERIELL)
        link, pipe, ordner = (self.home / n for n in ("test_link.py", "test_pipe.py", "test_ordner.py"))
        os.symlink(echt, link)
        os.mkfifo(pipe)  # ohne O_NONBLOCK hinge das Öffnen hier
        ordner.mkdir()
        for datei in (link, pipe, ordner, self.home / "fehlt.py"):
            with self.subTest(datei=datei.name), self.assertRaises(ValueError):
                ps.kennzeichen(datei)
        with mock.patch.object(ps, "KENNZEICHEN_BYTES_MAX", 5), self.assertRaises(ValueError):
            ps.kennzeichen(echt)


class Katalog(unittest.TestCase):
    """T-101 bis T-103 stehen mit ihren Testknoten in einer Tabelle des TESTKATALOG; Release-E2 misst über diese Knoten."""

    @staticmethod
    def knoten(text):
        """{T-Kennung: Testknoten} aus der Tabelle des Abschnitts zur parallelen Suite. Die Tabelle endet wie in Markdown an der ersten Zeile ohne `|`."""
        abschnitt = text.split("## Knoten je Kriterium, Z-38 Etappe 2: parallele Suite (A-k25)\n", 1)[1].lstrip("\n")
        gefunden = {}
        for zeile in abschnitt.splitlines():
            if not zeile.startswith("|"):
                break
            zellen = [z.strip() for z in zeile.strip("|").split("|")]
            if zellen[0].startswith("T-"):
                gefunden[zellen[0]] = zellen[1]
        return gefunden

    def test_negativ_leerzeile_trennt_zeilen_von_der_tabelle(self):
        text = "## Knoten je Kriterium, Z-38 Etappe 2: parallele Suite (A-k25)\n\n| T | Test |\n|---|---|\n| T-101 | a |\n\n| T-102 | b |\n"
        self.assertEqual(self.knoten(text), {"T-101": "a"})


class EchteSuiten(unittest.TestCase):
    """Die Kennzeichnung und die Übergabe in den Suiten des Gerüsts."""

    def test_wer_beobachtungen_aller_dateien_braucht_laeuft_zuletzt(self):
        marken = {p.name: ps.kennzeichen(p) for p in TESTS.glob("test_*.py")}
        brauchen = {n for n in marken if n.startswith("test_zz_") or n == "test_jz_abdeckung.py"}
        self.assertGreaterEqual(len(brauchen), 5)
        self.assertEqual({n for n, m in marken.items() if m == ps.ZULETZT}, brauchen)

    def test_uebergabe_von_hilfe_traegt_die_abdeckung(self):
        """Was ein Prozess ausgibt, ergibt nach JSON in einem leeren Prozess dieselben Beobachtungen je Suite."""
        namen = ("BEOBACHTET", "BEOBACHTET_ARGUMENTE", "NACHWEIS_ZEILEN", "NACHWEIS_STELLEN", "BEOBACHTET_JE_MODUL", "BEOBACHTET_ARGUMENTE_JE_MODUL",
                 "NACHWEIS_ZEILEN_JE_MODUL", "NACHWEIS_STELLEN_JE_MODUL")
        voll = {"BEOBACHTET_JE_MODUL": {"test_kern": {("kern.x", "DECIDED")}}, "BEOBACHTET_ARGUMENTE_JE_MODUL": {"test_kern": {("kern.x", "REFUSED", "a")}},
                "NACHWEIS_ZEILEN_JE_MODUL": {"test_kern": {("kern", 7)}}, "NACHWEIS_STELLEN_JE_MODUL": {"test_kern": {("kern", "f"): {"art: wer"}}}}
        with mock.patch.multiple(hilfe, **{n: voll.get(n, type(getattr(hilfe, n))()) for n in namen}):
            vorher = ab.beobachtungen("org-plattform-2")
            text = json.dumps(hilfe.beobachtungen_ausgeben())
        with mock.patch.multiple(hilfe, **{n: type(getattr(hilfe, n))() for n in namen}):
            self.assertEqual(ab.beobachtungen("org-plattform-2")["status"], set())
            hilfe.beobachtungen_laden(json.loads(text))
            self.assertEqual(ab.beobachtungen("org-plattform-2"), vorher)
            self.assertEqual(hilfe.BEOBACHTET, {("kern.x", "DECIDED")})
            self.assertEqual(hilfe.NACHWEIS_ZEILEN, {("kern", 7)})
            self.assertEqual(hilfe.NACHWEIS_STELLEN, {("kern", "f"): {"art: wer"}})


class Einschalten(unittest.TestCase):
    def test_beide_suiten_haben_vier_prozesse_und_das_fachreview_deckt_die_datei(self):
        """U17o (Gruender 14.12.): Der Name stammt aus S-425 (Festwert 4). Seit U17o tragen beide Suiten keinen Festwert; geprüft wird, dass sie gültig bleiben,
        unter linux auf Main (24 Kerne) den Standard 20 bekommen (S-1323) und das Fachreview die Datei weiter deckt."""
        import yaml

        daten = yaml.safe_load((TESTS.parent.parent / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        je = {p["id"]: p for p in daten["pruefungen"]}
        for name in ("org-plattform", "org-plattform-2"):
            self.assertNotIn("prozesse", je[name], name)
            self.assertTrue(ps.konfiguration_gueltig(je[name]), name)
            self.assertEqual(ps.prozesse(je[name], {"platforms": daten}, "linux", 24), 20, name)
        self.assertIn("plattformen/parallel_suite.py", next(r for r in daten["fachreviews"] if r["id"] == "security-org")["pfade"])


if __name__ == "__main__":
    unittest.main()
