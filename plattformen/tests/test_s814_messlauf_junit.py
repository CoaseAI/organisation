"""S-814/S-836 (F-224:k1): Jeder beendete Messlauf hat genau eine Zeile in `messlauf_junit` und eine JUnit-Datei; die volle Ausgabe liegt unter `laufzeit/detail/messlauf`.

Je Endweg ein Testknoten (BF-429): normal, abgelöst, Ablösung durch neuen Commit, abgebrochen, ohne Wirkung, Story verworfen; dazu der Ersatz-JUnit-Pfad für
Läufe ohne eigene Datei und das verspätete Ergebnis nach einer Ablösung (genau eine Zeile, die erste Ablage bleibt unverändert).
"""
import hashlib
import stat
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET
from unittest import mock

import test_b_k5_messregeln as basis  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_messpacht as pacht  # ebenso; FernAufbau selbst hat keine Testfälle
import test_fern_lauf as fern_test  # ebenso; Fern selbst hat keine Testfälle

import kern
import messlauf
import prueflauf

JUNIT = basis.JUNIT


class ErsatzDatei(unittest.TestCase):
    def test_s814_ersatz_junit_ist_lesbar_und_traegt_ergebnis(self):
        with mock.patch.object(kern, "laufzeit", return_value=Path("/nirgends")), \
                mock.patch.object(messlauf, "_datei_ablegen", return_value=True) as ablegen:
            sha = messlauf.ersatz_junit_ablegen("ML-7", {"pruefung": "unittest"}, {"ergebnis": "rot", "grund": "exit 1"})
        daten = ablegen.call_args[0][2]
        self.assertEqual(sha, hashlib.sha256(daten).hexdigest())
        wurzel = ET.fromstring(daten)
        self.assertEqual(wurzel.get("failures"), "1")
        self.assertEqual(wurzel.find("testcase/failure").get("message"), "exit 1")

    def test_s814_ersatz_junit_ohne_datei_gibt_keine_summe(self):
        with mock.patch.object(kern, "laufzeit", return_value=Path("/nirgends")), \
                mock.patch.object(messlauf, "_datei_ablegen", return_value=False):
            self.assertEqual(messlauf.ersatz_junit_ablegen("ML-7", {"pruefung": "unittest"}, {"ergebnis": "gruen"}), "")


class AmMesslauf(basis.PruefskriptTest):
    def vorbereiten(self):
        self.repo = self.home / "produkte" / "coaseAI"
        self.commit = self.committen(self.repo, {basis.DATEI: "def test_x():\n    pass\n"}, "Start")
        self.berichten_am(self.commit)

    def messen(self, **lauf):
        self.schritt()
        voll = {"ergebnis": "gruen", "grund": "", "ausgabe": "volle Ausgabe", "dauer_ms": 1, "befund": {}, **lauf}
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=voll), \
                mock.patch.object(messlauf, "modell_des_commits", side_effect=lambda produkt, commit, m: m), self.als(None):
            messlauf.ausfuehren("ML-1")

    def test_s814_lauf_ohne_junit_bekommt_zeile_datei_und_ausgabe(self):
        self.messen()
        zeilen = self.zeilen("messlauf_junit")
        self.assertEqual([z["messlauf"] for z in zeilen], ["ML-1"])
        datei = kern.laufzeit() / "messlauf_junit" / "ML-1.xml"
        self.assertEqual(zeilen[0]["sha256"], hashlib.sha256(datei.read_bytes()).hexdigest())
        ausgabe = kern.laufzeit() / "detail" / "messlauf" / "ML-1.txt"
        self.assertEqual(ausgabe.read_text(encoding="utf-8"), "volle Ausgabe")
        self.assertEqual(stat.S_IMODE(ausgabe.stat().st_mode), 0o600)

    def test_s814_lauf_mit_junit_behaelt_die_echte_datei(self):
        self.messen(junit=JUNIT)
        zeilen = self.zeilen("messlauf_junit")
        self.assertEqual(len(zeilen), 1)
        self.assertEqual((kern.laufzeit() / "messlauf_junit" / "ML-1.xml").read_bytes(), JUNIT)
        self.assertTrue((kern.laufzeit() / "detail" / "messlauf" / "ML-1.txt").is_file())

    def test_s836_lauf_rot_legt_eine_zeile_ersatz_junit_mit_failure_und_ausgabe_an(self):
        self.messen(ergebnis="rot", grund="Test rot", ausgabe="rote Ausgabe")  # nicht "exit 1": das ist bei Läufen mit JUnit ohne Datei ein Fehler
        zeilen = self.zeilen("messlauf_junit")
        self.assertEqual([z["messlauf"] for z in zeilen], ["ML-1"])
        datei = kern.laufzeit() / "messlauf_junit" / "ML-1.xml"
        daten = datei.read_bytes()
        self.assertEqual(zeilen[0]["sha256"], hashlib.sha256(daten).hexdigest())
        wurzel = ET.fromstring(daten)
        self.assertEqual(wurzel.get("failures"), "1")
        self.assertEqual(wurzel.find("testcase/failure").get("message"), "Test rot")
        ausgabe = kern.laufzeit() / "detail" / "messlauf" / "ML-1.txt"
        self.assertEqual(ausgabe.read_text(encoding="utf-8"), "rote Ausgabe")
        self.assertEqual(self.zeile()["zustand"], "rot")

    def test_s845_ausgabe_ueber_4000_zeichen_liegt_ungekuerzt_ohne_praefix_ab(self):
        voll = "".join(f"zeile {i:05d} ok\n" for i in range(800))  # 12000 Zeichen
        gekuerzt = "…\n" + voll[-4000:]
        self.assertGreater(len(voll), 4000)
        self.messen(ausgabe=gekuerzt, ausgabe_voll=voll)
        datei = kern.laufzeit() / "detail" / "messlauf" / "ML-1.txt"
        text = datei.read_bytes().decode("utf-8")
        self.assertEqual(text, voll)
        self.assertFalse(text.startswith("…"))
        self.assertEqual(self.zeile()["ausgabe"], gekuerzt)  # die Zeile in der Datenbank bleibt gekürzt

    def test_s845_ersatz_junit_hat_je_testfall_ein_testcase_gleich_befund_tests(self):
        """S-851: Namen kommen aus der Ausgabe (hier die Kurzübersicht von pytest), nie aus einer Auffüllung."""
        zeilen = ["=" * 5 + " short test summary info " + "=" * 5, "FAILED tests/a.py::test_rot"] + [f"PASSED tests/a.py::test_ok{i}" for i in range(6)]
        voll = "\n".join(zeilen + ["===== 1 failed, 6 passed in 1.00s ====="]) + "\n"
        befund = {"tests": 7, "fehlschlaege": 1, "fehler": 0, "uebersprungen": 0, "namen": ["tests/a.py::test_rot"],
                  "knoten": [{"knoten": "tests/a.py::test_rot", "ergebnis": "failed"}] + [{"knoten": f"tests/a.py::test_ok{i}", "ergebnis": "passed"} for i in range(6)]}
        self.messen(ergebnis="rot", grund="Test rot", ausgabe="x", ausgabe_voll=voll, befund=befund)
        wurzel = ET.fromstring((kern.laufzeit() / "messlauf_junit" / "ML-1.xml").read_bytes())
        faelle = wurzel.findall("testcase")
        self.assertEqual(len(faelle), 7)
        self.assertEqual(wurzel.get("tests"), "7")
        self.assertEqual(wurzel.get("failures"), "1")
        self.assertEqual(len(wurzel.findall("testcase/failure")), 1)
        self.assertIn("tests/a.py::test_rot", [f.get("name") for f in faelle])
        self.assertEqual(len({f.get("name") for f in faelle}), 7)

    def test_s845_ersatz_junit_mit_pytest_knoten_traegt_deren_namen_und_skips(self):
        befund = {"tests": 4, "knoten": [{"knoten": "t.py::a", "ergebnis": "passed"}, {"knoten": "t.py::b", "ergebnis": "failed"},
                                         {"knoten": "t.py:3", "ergebnis": "skipped", "anzahl": 2}], "namen": ["t.py::b"]}
        faelle = messlauf._testfaelle(befund)
        self.assertEqual(faelle, [("t.py::a", "passed"), ("t.py::b", "failed"), ("t.py:3", "skipped"), ("t.py:3", "skipped")])

    def _pytest_lauf(self, gesamt, rot_index):
        """Ausgabe mit voller Kurzübersicht (-rA) und der gekappten Befund-Sicht (BEFUND_KNOTEN_MAX) wie bei einem vollen Lauf."""
        knoten = [("FAILED" if i == rot_index else "PASSED", f"tests/t.py::test_{i:05d}") for i in range(gesamt)]
        zeilen = ["=" * 5 + " short test summary info " + "=" * 5] + [f"{a} {n}" for a, n in knoten]
        zeilen.append(f"===== 1 failed, {gesamt - 1} passed in 1.00s =====")
        voll = "\n".join(zeilen) + "\n"
        gekappt = [{"knoten": n, "ergebnis": "failed" if a == "FAILED" else "passed"} for a, n in knoten[:prueflauf.BEFUND_KNOTEN_MAX]]
        befund = {"tests": gesamt, "fehlschlaege": 1, "fehler": 0, "uebersprungen": 0, "namen": [], "knoten": gekappt, "knoten_gesamt": gesamt}
        return voll, befund, knoten[rot_index][1]

    def test_s849_voller_lauf_auf_anforderung_des_agenten_haelt_die_echte_junit_fest(self):
        self.schritt()
        self.assertNotEqual(self.zeile()["angefordert_von"], "takt")
        lauf = {"ergebnis": "gruen", "grund": "", "ausgabe": "x", "dauer_ms": 1, "befund": {}, "junit": JUNIT}
        with mock.patch.object(prueflauf, "ist_pytest", return_value=True), \
                mock.patch.object(prueflauf, "commit_pruefen", return_value=lauf) as pruefen, \
                mock.patch.object(messlauf, "modell_des_commits", side_effect=lambda produkt, commit, m: m), self.als(None):
            messlauf.ausfuehren("ML-1")
        self.assertTrue(pruefen.call_args.kwargs.get("junit"))
        self.assertEqual((kern.laufzeit() / "messlauf_junit" / "ML-1.xml").read_bytes(), JUNIT)

    def test_s849_voller_unittest_lauf_haelt_die_echte_junit_fest_statt_der_ersatzdatei(self):
        """BF-442: Die Pflicht-Suiten laufen über `unittest discover`; ihre JUnit aus dem Lauf ersetzt die Ersatzdatei mit test_<n>."""
        self.schritt()
        echt = (b'<?xml version="1.0" encoding="utf-8"?><testsuite name="unittest" tests="3" failures="1" errors="0" skipped="0">'
                b'<testcase classname="m.K" name="test_a"/><testcase classname="m.K" name="test_b"/>'
                b'<testcase classname="m.K" name="test_c"><failure message=""/></testcase></testsuite>')
        lauf = {"ergebnis": "rot", "grund": "exit 1", "ausgabe": "x", "dauer_ms": 1, "junit": echt,
                "befund": {"tests": 3, "fehlschlaege": 1, "fehler": 0, "uebersprungen": 0, "namen": ["test_c (m.K.test_c)"]}}
        with mock.patch.object(prueflauf, "ist_pytest", return_value=False), \
                mock.patch.object(prueflauf, "unittest_teile", return_value=(".", "test*.py")), \
                mock.patch.object(prueflauf, "commit_pruefen", return_value=lauf) as pruefen, \
                mock.patch.object(messlauf, "modell_des_commits", side_effect=lambda produkt, commit, m: m), self.als(None):
            messlauf.ausfuehren("ML-1")
        self.assertTrue(pruefen.call_args.kwargs.get("junit"))
        daten = (kern.laufzeit() / "messlauf_junit" / "ML-1.xml").read_bytes()
        self.assertEqual(daten, echt)
        namen = [f.get("name") for f in ET.fromstring(daten).findall("testcase")]
        self.assertEqual(namen, ["test_a", "test_b", "test_c"])
        self.assertEqual(self.zeile()["zustand"], "rot")  # Ergebnis und Grund ändert die JUnit nie

    def test_s845_ersatz_junit_ueber_500_tests_nennt_den_roten_fall_jenseits_der_kappung(self):
        voll, befund, rot_name = self._pytest_lauf(1200, 900)
        self.messen(ergebnis="rot", grund="Test rot", ausgabe="…gekürzt", ausgabe_voll=voll, befund=befund)
        wurzel = ET.fromstring((kern.laufzeit() / "messlauf_junit" / "ML-1.xml").read_bytes())
        faelle = wurzel.findall("testcase")
        self.assertEqual(len(faelle), 1200)
        self.assertEqual(wurzel.get("failures"), "1")
        self.assertEqual(wurzel.get("errors"), "0")
        self.assertEqual(len(wurzel.findall("testcase/failure")), 1)
        rot = [f.get("name") for f in faelle if f.find("failure") is not None]
        self.assertEqual(rot, [rot_name])
        self.assertEqual(len({f.get("name") for f in faelle}), 1200)  # keine erfundenen test_<n>
        self.assertFalse([f for f in faelle if f.get("name").startswith("test_")])

    def test_s845_knoten_aus_voll_kappt_bei_der_grenze_und_ueberspringt_lange_zeilen(self):
        voll, _befund, _rot = self._pytest_lauf(1200, 900)
        self.assertEqual(len(messlauf._knoten_aus_voll(voll, 50)), 50)
        self.assertEqual(len(messlauf._knoten_aus_voll(voll, 1200)), 1200)
        lang = voll + "\nPASSED " + "x" * (prueflauf.BEFUND_ZEILE_MAX + 10) + "\n"
        self.assertEqual(len(messlauf._knoten_aus_voll(lang, 5000)), 1200)

    def test_s845_ersatz_junit_ohne_testzahl_bleibt_bei_einem_testfall(self):
        self.messen()
        wurzel = ET.fromstring((kern.laufzeit() / "messlauf_junit" / "ML-1.xml").read_bytes())
        self.assertEqual(len(wurzel.findall("testcase")), 1)

    UNITTEST_V = ("test_a (m.K.test_a) ... ok\ntest_b (m.K.test_b) ... FAIL\ntest_c (m.K.test_c) ... skipped 'grund'\n"
                  "test_d (m.K.test_d)\nDoc der Methode ... ERROR\n\n" + "-" * 70 + "\nRan 4 tests in 0.001s\n\nFAILED (failures=1, errors=1, skipped=1)\n")
    BEFUND_V = {"tests": 4, "fehlschlaege": 1, "fehler": 1, "uebersprungen": 1, "namen": ["test_b (m.K.test_b)", "test_d (m.K.test_d)"]}
    ERWARTET_V = [("test_a (m.K.test_a)", "passed"), ("test_b (m.K.test_b)", "failed"), ("test_c (m.K.test_c)", "skipped"), ("test_d (m.K.test_d)", "error")]

    def test_s851_derselbe_leser_liest_die_v_ausgabe_unabhaengig_vom_weg(self):
        """k1: Der volle lokale Lauf liefert `voll`, Auswahl-, Container- und Fernläufe nur `ausgabe`; beide gehen durch denselben Leser."""
        self.assertEqual(messlauf._testfaelle(self.BEFUND_V, self.UNITTEST_V), self.ERWARTET_V)
        self.assertEqual(messlauf._unittest_faelle(self.UNITTEST_V), self.ERWARTET_V)
        self.messen(ergebnis="rot", grund="Test rot", ausgabe=self.UNITTEST_V, befund=self.BEFUND_V)  # kein ausgabe_voll: wie Container und Fern
        wurzel = ET.fromstring((kern.laufzeit() / "messlauf_junit" / "ML-1.xml").read_bytes())
        faelle = wurzel.findall("testcase")
        self.assertEqual([f.get("name") for f in faelle], [n for n, _ in self.ERWARTET_V])  # je Test ein testcase, kein test_<n>
        self.assertEqual((wurzel.get("tests"), wurzel.get("failures"), wurzel.get("errors"), wurzel.get("skipped")), ("4", "1", "1", "1"))
        self.assertEqual(len(wurzel.findall("testcase/skipped")), 1)

    def test_s851_ohne_lesbare_ausgabe_genau_ein_testcase_ausgabe_fehlt(self):
        """k2: leere oder nicht lesbare Ausgabe, auch bei bekannter Testzahl, auch mit Zahlen und Namen im Befund: nie ein erfundenes test_<n>."""
        for ausgabe, befund in (("", {}), ("", self.BEFUND_V), ("irgendein Text ohne Tests\n", self.BEFUND_V),
                                ("test_a (m.K.test_a) ... ok\n", self.BEFUND_V)):  # zu wenige Fälle sind nicht alle benannt
            with self.subTest(ausgabe=ausgabe[:20], tests=befund.get("tests")):
                self.assertEqual(messlauf._testfaelle(befund, ausgabe), [])
                with mock.patch.object(kern, "laufzeit", return_value=Path("/nirgends")), \
                        mock.patch.object(messlauf, "_datei_ablegen", return_value=True) as ablegen:
                    messlauf.ersatz_junit_ablegen("ML-7", {"pruefung": "unittest"}, {"ergebnis": "rot", "grund": "Test rot"}, befund, ausgabe)
                wurzel = ET.fromstring(ablegen.call_args[0][2])
                self.assertEqual([f.get("name") for f in wurzel.findall("testcase")], ["ausgabe_fehlt"])
                self.assertEqual((wurzel.get("tests"), wurzel.get("failures")), ("1", "1"))
        self.messen(ergebnis="rot", grund="Test rot", ausgabe="", befund=self.BEFUND_V)  # und auf dem Weg des Laufs selbst
        wurzel = ET.fromstring((kern.laufzeit() / "messlauf_junit" / "ML-1.xml").read_bytes())
        self.assertEqual([f.get("name") for f in wurzel.findall("testcase")], ["ausgabe_fehlt"])

    def test_s851_ohne_ausgabe_und_ohne_rotes_ergebnis_ist_ausgabe_fehlt_ein_fehler(self):
        self.messen(ausgabe="", befund={})
        wurzel = ET.fromstring((kern.laufzeit() / "messlauf_junit" / "ML-1.xml").read_bytes())
        self.assertEqual([f.get("name") for f in wurzel.findall("testcase")], ["ausgabe_fehlt"])
        self.assertEqual((wurzel.get("failures"), wurzel.get("errors")), ("0", "1"))

    def test_s845_ausgabe_voll_liest_hoechstens_die_grenze_und_haengt_eine_marke_an(self):
        import tempfile
        with tempfile.TemporaryDirectory() as verz:
            gross = Path(verz) / "lauf-1.ausgabe"
            gross.write_bytes(b"x" * 1000)
            with mock.patch.object(prueflauf, "AUSGABE_DATEI_MAX", 100):
                text = prueflauf.ausgabe_voll([gross], Path(verz))
            self.assertTrue(text.startswith("x" * 100 + "\n"))
            self.assertNotIn("x" * 101, text)
            self.assertIn("Ausgabe gekürzt bei 100 Bytes", text)
            self.assertLessEqual(len(text), 100 + 80)

    def test_s845_ausgabe_voll_ueberspringt_symlinks(self):
        import tempfile
        with tempfile.TemporaryDirectory() as verz:
            ziel = Path(verz) / "ziel.txt"
            ziel.write_text("geheim")
            link = Path(verz) / "lauf-1.ausgabe"
            link.symlink_to(ziel)
            echt = Path(verz) / "lauf-2.ausgabe"
            echt.write_text("echt")
            self.assertEqual(prueflauf.ausgabe_voll([link, echt], Path(verz)), "echt")
            self.assertIsNone(prueflauf.ausgabe_voll([link], Path(verz)))

    def pruefen_abgelegt(self, kennung="ML-1", leer=False):
        zeilen = [z for z in self.zeilen("messlauf_junit") if z["messlauf"] == kennung]
        self.assertEqual(len(zeilen), 1)
        datei = kern.laufzeit() / "messlauf_junit" / f"{kennung}.xml"
        self.assertEqual(zeilen[0]["sha256"], hashlib.sha256(datei.read_bytes()).hexdigest())
        ausgabe = kern.laufzeit() / "detail" / "messlauf" / f"{kennung}.txt"
        self.assertTrue(ausgabe.is_file())
        if leer:  # Weg ohne Ausgabe: die Datei ist leer
            self.assertEqual(ausgabe.read_bytes(), b"")

    def zeile(self, kennung="ML-1"):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM messlaeufe WHERE id = ?", (kennung,)).fetchone())

    def test_s814_aufgeben_legt_zeile_und_datei_an(self):
        self.schritt()
        self.assertTrue(messlauf.aufgeben("ML-1"))
        self.assertEqual(self.zeile()["grund"], "lauf_ohne_wirkung")
        self.pruefen_abgelegt(leer=True)

    def test_s814_abgebrochener_lauf_legt_zeile_und_datei_an(self):
        self.schritt()
        self.setzen("ML-1", zustand="laeuft")
        self.assertEqual(messlauf.abgebrochene_schliessen(), ["ML-1"])
        self.assertEqual(self.zeile()["grund"], "lauf_abgebrochen")
        self.pruefen_abgelegt(leer=True)

    def test_s814_abloesung_legt_zeile_und_datei_an(self):
        self.schritt()
        alt = self.zeile()
        with kern.transaktion() as db:
            messlauf._abloesen(db, alt, {"id": "ML-99", "commit": "x" * 40})
        self.assertEqual(self.zeile()["grund"], messlauf.ABGELOEST)
        self.pruefen_abgelegt(leer=True)

    def test_s814_abloesung_durch_neuen_commit_legt_zeile_und_datei_an(self):
        self.schritt()
        self.setzen("ML-1", auswahl="")  # die Vollmessung (ohne Auswahl) ist es, die ein neuer Commit verwirft
        with kern.transaktion() as db:
            with mock.patch.object(messlauf, "vormerkung", return_value={"story": self.zeile()["story"]}):
                abgeloest = messlauf.vormerkung_bei_commit(db, self.zeile()["story"])
        self.assertEqual(abgeloest, ["ML-1"])
        self.assertEqual(self.zeile()["grund"], messlauf.ABGELOEST)
        self.pruefen_abgelegt(leer=True)

    def test_s814_verworfene_story_legt_zeile_und_datei_an(self):
        self.schritt()
        with kern.transaktion() as db:
            messlauf._verworfen_schliessen(db, self.zeile())
        self.assertEqual(self.zeile()["grund"], messlauf.STORY_VERWORFEN)
        self.pruefen_abgelegt(leer=True)

    def test_s836_spaetes_ergebnis_nach_abloesung_laesst_erste_ablage_unveraendert(self):
        """Pflichttest (BF-429): Lauf abgelöst, danach kommt das späte Ergebnis des Pächters: genau eine Zeile, eine Datei, unverändert."""
        self.schritt()
        with kern.transaktion() as db:
            messlauf._abloesen(db, self.zeile(), {"id": "ML-99", "commit": "x" * 40})
        zeile_vorher = self.zeilen("messlauf_junit")
        datei = kern.laufzeit() / "messlauf_junit" / "ML-1.xml"
        ausgabe = kern.laufzeit() / "detail" / "messlauf" / "ML-1.txt"
        bytes_vorher, ausgabe_vorher = datei.read_bytes(), ausgabe.read_bytes()
        self.assertFalse(messlauf.junit_ablegen("ML-1", JUNIT))  # die späte echte Datei überschreibt nichts
        with kern.transaktion() as db:
            ende = messlauf._beenden(db, self.zeile(), "gruen", "", "spaete Ausgabe", {"junit": {"sha256": "a" * 64}}, 1, nur_laufend=True)
        self.assertIsNone(ende)
        self.assertEqual(self.zeile()["grund"], messlauf.ABGELOEST)
        self.assertEqual(self.zeilen("messlauf_junit"), zeile_vorher)
        self.pruefen_abgelegt()
        self.assertEqual(datei.read_bytes(), bytes_vorher)
        self.assertEqual(ausgabe.read_bytes(), ausgabe_vorher)

    def test_s836_zweites_ende_legt_keine_zweite_zeile_an(self):
        self.messen()
        zeile_vorher = self.zeilen("messlauf_junit")
        datei = kern.laufzeit() / "messlauf_junit" / "ML-1.xml"
        bytes_vorher = datei.read_bytes()
        with kern.transaktion() as db:
            messlauf._ende_ablegen(db, self.zeile(), "rot", "anders", "andere Ausgabe")
        self.assertEqual(self.zeilen("messlauf_junit"), zeile_vorher)
        self.assertEqual(datei.read_bytes(), bytes_vorher)
        self.assertEqual((kern.laufzeit() / "detail" / "messlauf" / "ML-1.txt").read_text(encoding="utf-8"), "volle Ausgabe")


class AmFernlauf(pacht.FernAufbau):
    """Abgewiesener Pächter und Stichproben-Gegenmessung (F-224:k1): Der Fernlauf-Aufbau aus test_messpacht, als Modul eingebunden."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(kern, "betriebsart", return_value="macos")  # wie in test_messpacht.Vergabe und .Stichprobe
        p.start()
        self.addCleanup(p.stop)

    def junit_zeilen(self, kennung):
        with kern.transaktion() as db:
            return [dict(z) for z in db.execute("SELECT * FROM messlauf_junit WHERE messlauf = ?", (kennung,))]

    def ablage(self, kennung):
        """(Zeile, Bytes der JUnit-Datei, Bytes der Ausgabe): Es gibt genau eine Zeile, eine Datei und die Ausgabedatei."""
        zeilen = self.junit_zeilen(kennung)
        self.assertEqual(len(zeilen), 1, kennung)
        datei = kern.laufzeit() / "messlauf_junit" / f"{kennung}.xml"
        ausgabe = kern.laufzeit() / "detail" / "messlauf" / f"{kennung}.txt"
        self.assertEqual(zeilen[0]["sha256"], hashlib.sha256(datei.read_bytes()).hexdigest())
        self.assertTrue(ausgabe.is_file())
        return zeilen[0], datei.read_bytes(), ausgabe.read_bytes()

    def test_s836_abgewiesener_paechter_aendert_die_ablage_der_abloesung_nicht(self):
        def abloesen(kennung):  # die Ablösung läuft über `_abloesen` und legt die Ablage an, bevor der Pächter antwortet
            with kern.transaktion() as db:
                alt = dict(db.execute("SELECT * FROM messlaeufe WHERE id = ?", (kennung,)).fetchone())
                messlauf._abloesen(db, alt, {"id": "ML-99", "commit": "x" * 40})
            self.vorher = self.ablage(kennung)
        self.waehrenddessen = abloesen
        messlauf.ausfuehren("ML-901")
        self.assertEqual(self.letzter(messlauf.PACHT_ABGEWIESEN)["daten"]["grund"], messlauf.ABGELOEST)
        self.assertEqual(self.ablage("ML-901"), self.vorher)

    def test_s836_abgewiesene_rueckmeldung_eines_gesperrten_rechners_legt_genau_eine_ablage_an(self):
        self.waehrenddessen = lambda kennung: self.sperren()
        messlauf.ausfuehren("ML-901")
        lauf = self.zeilen()[0]
        self.assertEqual((lauf["zustand"], lauf["grund"]), ("fehler", messlauf.RECHNER_GESPERRT))
        self.ablage("ML-901")

    def sperren(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO messrechner_sperren (rechner, messlauf, gegen, gesperrt) VALUES (?, 'ML-1', 'ML-2', 'jetzt')", (pacht.fern_test.KENNUNG,))

    def test_s836_nachtraegliches_ergebnis_der_gegenmessung_legt_keine_zweite_ablage_an(self):
        messlauf.ausfuehren("ML-901")  # erster Lauf unter Pacht wird gezogen: endet als gegenmessung_offen, mit Ablage
        with kern.transaktion() as db:
            gegen = db.execute("SELECT gegen FROM messlauf_stichproben WHERE messlauf = 'ML-901'").fetchone()["gegen"]
        self.assertEqual(next(z for z in self.zeilen() if z["id"] == "ML-901")["grund"], messlauf.GEGENMESSUNG_OFFEN)
        vorher = self.ablage("ML-901")
        container = lambda *_a: {"ergebnis": "gruen", "grund": "", "ausgabe": pacht.AUSGABE, "image_digest": self.digest, "dauer_ms": 1, "befund": {}}
        with mock.patch.object(messlauf, "container_messen", container):
            messlauf.ausfuehren(gegen)  # das Ergebnis der Gegenmessung entscheidet die Ziehung nachträglich
        self.assertEqual(next(z for z in self.zeilen() if z["id"] == "ML-901")["zustand"], "gruen")
        self.assertEqual(self.ablage("ML-901"), vorher)  # keine zweite Zeile, keine zweite Datei, die erste Ablage unverändert
        self.ablage(gegen)  # die Gegenmessung hat ihre eigene Ablage, genau einmal


class LaeuferJunit(unittest.TestCase):
    """S-849: Der Läufer der parallelen Suite schreibt je bestandenen Test einen testcase mit Kennung; die Plattform führt sie ohne Auffüllung zusammen."""

    def laufen(self, quelle):
        import os
        import subprocess
        import sys
        import tempfile
        import parallel_suite
        with tempfile.TemporaryDirectory() as wurzel:
            start = Path(wurzel) / "t"
            start.mkdir()
            (start / "test_x.py").write_text(quelle, encoding="utf-8")
            tmp = Path(wurzel) / "tmp"
            tmp.mkdir()
            env = {**os.environ, "TMPDIR": str(tmp)}
            subprocess.run([sys.executable, "-c", parallel_suite.LAEUFER, str(start), "-", "test_x.py"], cwd=wurzel, env=env, capture_output=True, timeout=120)
            return (tmp / parallel_suite.JUNIT_NAME).read_bytes()

    def test_s849_laeufer_nennt_bestandene_rote_und_uebersprungene_tests_mit_kennung(self):
        daten = self.laufen("import unittest\n\nclass K(unittest.TestCase):\n    def test_a(self):\n        pass\n\n    def test_b(self):\n        self.fail('rot')\n\n"
                            "    @unittest.skip('grund')\n    def test_c(self):\n        pass\n")
        import parallel_suite
        bericht = parallel_suite.junit_lesen(daten)
        self.assertEqual(bericht["tests"], 3)
        self.assertEqual([(a, k) for a, k, _ in bericht["alle"] if a == "ok"], [("ok", "test_x.K.test_a")])
        zusammen = parallel_suite.junit_zusammenfuehren([bericht])
        wurzel = ET.fromstring(zusammen)
        self.assertEqual((wurzel.get("tests"), wurzel.get("failures"), wurzel.get("skipped")), ("3", "1", "1"))
        self.assertEqual(sorted(f.get("name") for f in wurzel.findall("testcase")), ["test_a", "test_b", "test_c"])
        self.assertFalse([f for f in wurzel.findall("testcase") if f.get("name").startswith("test_") and f.get("classname") == ""])

    def test_s849_zusammenfuehren_gibt_nichts_bei_fehlendem_bericht_oder_falscher_zahl(self):
        import parallel_suite
        gut = {"tests": 1, "faelle": [], "alle": [("ok", "m.K.test_a", "")]}
        self.assertTrue(parallel_suite.junit_zusammenfuehren([gut]))
        self.assertEqual(parallel_suite.junit_zusammenfuehren([None]), b"")
        self.assertEqual(parallel_suite.junit_zusammenfuehren([{**gut, "tests": 2}]), b"")  # kein Auffüllen auf die Zahl
        self.assertEqual(parallel_suite.junit_zusammenfuehren([{**gut, "alle": [("ok", None, "")]}]), b"")

    def test_s851_zusammenfuehren_erzeugt_nie_einen_testcase_test_n_als_rueckfall(self):
        import parallel_suite
        gut = {"tests": 2, "faelle": [("failure", "x", "")], "alle": [("ok", "m.K.test_a", ""), ("failure", "m.K.test_b", "rot")]}
        wurzel = ET.fromstring(parallel_suite.junit_zusammenfuehren([gut]))
        self.assertEqual([f.get("name") for f in wurzel.findall("testcase")], ["test_a", "test_b"])  # die echten Namen der Läufer, nicht test_<n>
        for kaputt in ([{**gut, "tests": 5}], [None], [{**gut, "alle": gut["alle"][:1]}], [{"tests": 3, "faelle": [], "alle": []}], []):
            self.assertEqual(parallel_suite.junit_zusammenfuehren(kaputt), b"")  # nie aufgefüllt: dann gilt die Ersatzdatei mit `ausgabe_fehlt`
        quelle = Path(parallel_suite.__file__).read_text(encoding="utf-8")
        self.assertNotIn('f"test_{', quelle)

    @staticmethod
    def _prozess(namen):
        return {"tests": len(namen), "faelle": [], "alle": [("ok", n, "") for n in namen]}

    def test_s862_aufgeteilter_lauf_mit_mehreren_prozessen_hat_je_test_einen_testcase_und_errors_null(self):
        """k1: 23 Prozesse, zusammen 4006 Tests: testcases gleich Testzahl, grün heißt errors=0 und failures=0."""
        import parallel_suite
        berichte = [self._prozess([f"pkg.mod{p}.K.test_{i}" for i in range(174 if p < 22 else 178)]) for p in range(23)]
        summe = sum(b["tests"] for b in berichte)
        self.assertEqual(summe, 4006)
        wurzel = ET.fromstring(parallel_suite.junit_zusammenfuehren(berichte))
        faelle = wurzel.findall("testcase")
        self.assertEqual((len(faelle), wurzel.get("tests")), (summe, str(summe)))
        self.assertEqual((wurzel.get("errors"), wurzel.get("failures"), wurzel.get("skipped")), ("0", "0", "0"))
        self.assertEqual(len({(f.get("classname"), f.get("name")) for f in faelle}), summe)

    def test_s862_mehrere_sammler_mit_derselben_kennung_geben_eindeutige_testcases(self):
        """k1: Dieselbe Kennung in zwei Prozessen oder Sammlern (eingeführte Testklasse) bleibt je Lauf ein testcase, nie `junit_doppelt`, nie ausgabe_fehlt."""
        import parallel_suite
        berichte = [self._prozess(["basis.K.test_a", "a.K.test_x"]), self._prozess(["basis.K.test_a", "b.K.test_y"]), self._prozess(["basis.K.test_a"])]
        wurzel = ET.fromstring(parallel_suite.junit_zusammenfuehren(berichte))
        faelle = wurzel.findall("testcase")
        self.assertEqual((len(faelle), wurzel.get("tests"), wurzel.get("errors")), (5, "5", "0"))
        self.assertEqual(len({(f.get("classname"), f.get("name")) for f in faelle}), 5)
        self.assertEqual(sorted(f.get("name") for f in faelle if f.get("classname") == "basis.K"), ["test_a", "test_a [Lauf 2]", "test_a [Lauf 3]"])
        self.assertNotIn("ausgabe_fehlt", {f.get("name") for f in faelle})


class S1045FehlendeProzessberichte(unittest.TestCase):
    def test_s1045_zusammenfuehren_mit_fehlenden_prozessberichten_gibt_echte_testcases(self):
        """k1: Fehlt ein Prozessbericht (setUpClass-Abbruch), bleibt die JUnit nichtleer mit den echten testcases; errors, failures, skipped stehen als Attribut."""
        import parallel_suite
        gut = {"tests": 2, "faelle": [], "alle": [("ok", "m.K.test_a", ""), ("failure", "m.K.test_b", "rot")]}
        abbruch = {"tests": 0, "faelle": [], "alle": [("error", "setUpClass (m.L)", "")]}  # setUpClass zählt nicht in `tests`
        zusammen = parallel_suite.junit_zusammenfuehren([gut, None, abbruch])
        self.assertTrue(zusammen)
        wurzel = ET.fromstring(zusammen)
        faelle = wurzel.findall("testcase")
        self.assertEqual((len(faelle), wurzel.get("tests")), (3, "3"))
        self.assertEqual((wurzel.get("errors"), wurzel.get("failures"), wurzel.get("skipped")), ("1", "1", "0"))
        self.assertNotIn("ausgabe_fehlt", {f.get("name") for f in faelle})

    def test_s1045_serielle_junit_traegt_errors_failures_skipped_als_attribut(self):
        wurzel = ET.fromstring(LaeuferJunit.laufen(self,"import unittest\n\nclass K(unittest.TestCase):\n    def test_a(self):\n        self.fail('x')\n\n"
                                              "    @unittest.skip('g')\n    def test_c(self):\n        pass\n"))
        self.assertEqual((wurzel.get("errors"), wurzel.get("failures"), wurzel.get("skipped")), ("0", "1", "1"))


def _echte_junit(anzahl):
    """Die zusammengeführte JUnit eines Laufs mit `anzahl` Tests, wie der Sammler im Container sie schreibt."""
    import parallel_suite
    bericht = {"tests": anzahl, "faelle": [], "alle": [("ok", f"pkg.mod.K.test_{i}", "") for i in range(anzahl)]}
    return parallel_suite.junit_zusammenfuehren([bericht])


class FernRueckweg(fern_test.Fern):
    """S-888 (F-224:k1): Der Messrechner schickt die JUnit-XML des Containers mit zurück; `fern_lauf.messen` gibt sie als `junit` weiter."""
    JUNIT = _echte_junit(7)

    def _langlauf(self, argv, zeitlimit_s):
        code = super()._langlauf(argv, zeitlimit_s)
        if argv[1] == "run" and self.JUNIT is not None:
            einhaengungen = dict(argv[i + 1].split(":")[1::-1] for i, teil in enumerate(argv) if teil == "-v")
            (Path(einhaengungen["/ergebnis"]) / "junit.xml").write_bytes(self.JUNIT)
        return code

    def test_s888_fernlauf_gibt_die_junit_des_rechners_unveraendert_zurueck(self):
        ergebnis = self.messen()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("gruen", ""))
        self.assertEqual(ergebnis["junit"], self.JUNIT)
        self.assertEqual(len(ET.fromstring(ergebnis["junit"]).findall("testcase")), 7)

    def test_s888_ohne_datei_oder_mit_kaputter_rueckmeldung_gibt_es_keine_junit(self):
        for verfaelscht in ({}, {"junit_zlib_base64": "!!kein base64!!"}, {"junit_zlib_base64": "AAAA"}, {"junit_zlib_base64": None}):
            with self.subTest(verfaelscht=verfaelscht):
                self.verfaelschen = lambda antwort, v=verfaelscht: {**antwort, **v}
                self.JUNIT = None if not verfaelscht else self.JUNIT
                ergebnis = self.messen()
                self.assertNotIn("junit", ergebnis)
                self.assertEqual(ergebnis["ergebnis"], "gruen")


class FernlaufAblage(pacht.FernAufbau):
    """S-888 (F-224:k1): Mit der JUnit des Rechners legt `messlauf.ausfuehren` die echte Datei ab, nie die Ersatzdatei `ausgabe_fehlt`."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(kern, "betriebsart", return_value="macos")
        p.start()
        self.addCleanup(p.stop)

    def ablegen(self, antwort):
        self.verifiziert()  # keine Stichprobe: der Fernlauf zählt selbst
        self.antwort = {**self.antwort, **antwort}
        messlauf.ausfuehren("ML-901")
        self.assertEqual(self.fernlaeufe, [("ML-901", pacht.fern_test.KENNUNG)])
        with kern.transaktion() as db:
            zeilen = [dict(z) for z in db.execute("SELECT * FROM messlauf_junit WHERE messlauf = 'ML-901'")]
        self.assertEqual(len(zeilen), 1)
        daten = (kern.laufzeit() / "messlauf_junit" / "ML-901.xml").read_bytes()
        self.assertEqual(zeilen[0]["sha256"], hashlib.sha256(daten).hexdigest())
        return daten

    def test_s888_fernlauf_mit_mehreren_tests_ergibt_echte_testcases_gleich_testzahl_und_errors_null(self):
        junit = _echte_junit(12)
        self.ausgabe = pacht.AUSGABE.replace("Ran 3 ", "Ran 12 ")  # S-929 (h): die Zahl der testcases ist die Zahl der Summe
        daten = self.ablegen({"junit": junit})
        self.assertEqual(daten, junit)
        wurzel = ET.fromstring(daten)
        faelle = wurzel.findall("testcase")
        self.assertEqual((len(faelle), wurzel.get("tests"), wurzel.get("errors"), wurzel.get("failures")), (12, "12", "0", "0"))
        self.assertNotIn("ausgabe_fehlt", {f.get("name") for f in faelle})

    def test_s888_fernlauf_ohne_junit_behaelt_die_ersatzdatei(self):
        wurzel = ET.fromstring(self.ablegen({}))
        self.assertEqual([f.get("name") for f in wurzel.findall("testcase")], ["ausgabe_fehlt"])


class UnittestMitV(unittest.TestCase):
    """S-906 (F-255, AS-500): Der Sammler des Containers (unittest-Prüfungen org-modell und org-bootstrap auf MR1/MR2) läuft mit -v: Die Ausgabe nennt jeden
    Test, die Plattform liest daraus echte testcases, Zahl gleich Testzahl, errors=0, nicht die Ersatzdatei `ausgabe_fehlt`."""

    def test_s906_unittest_lauf_im_container_traegt_jeden_test_in_der_ausgabe_und_in_der_junit(self):
        import subprocess
        import sys
        import tempfile
        import container_lauf
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            (wurzel / "model" / "abschnitte").mkdir(parents=True)
            (wurzel / "tests").mkdir()
            (wurzel / "model" / "abschnitte" / "macos_tests.yaml").write_text("macos_tests: []\n", encoding="utf-8")
            (wurzel / "tests" / "test_x.py").write_text(
                "import unittest\n\n\nclass A(unittest.TestCase):\n" + "".join(f"    def test_{i}(self):\n        pass\n\n" for i in range(5)), encoding="utf-8")
            befehl = container_lauf.container_befehl([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "tests"])
            fertig = subprocess.run(befehl, cwd=wurzel, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        faelle = messlauf._unittest_faelle(fertig.stdout + fertig.stderr)
        self.assertEqual(len(faelle), 5)
        self.assertEqual({a for _, a in faelle}, {"passed"})
        with mock.patch.object(kern, "laufzeit", return_value=Path("/nirgends")), mock.patch.object(messlauf, "_datei_ablegen", return_value=True) as ablegen:
            messlauf.ersatz_junit_ablegen("ML-7", {"pruefung": "org-modell"}, {"ergebnis": "gruen"}, {"tests": 5}, fertig.stdout + fertig.stderr)
        wurzel_xml = ET.fromstring(ablegen.call_args[0][2])
        namen = [f.get("name") for f in wurzel_xml.findall("testcase")]
        self.assertEqual((len(namen), wurzel_xml.get("tests"), wurzel_xml.get("errors")), (5, "5", "0"))
        self.assertNotIn("ausgabe_fehlt", namen)

    def test_s1365_serieller_sammler_setzt_errors_failures_skipped_als_attribut(self):
        """k1 (F-302): Fehlschlag, Übersprung und setUpClass-Abbruch über den seriellen Sammler; die testsuite trägt alle drei Zahlen als Attribut."""
        import subprocess
        import sys
        import tempfile
        import container_lauf
        quelle = ("import unittest\n\n\nclass A(unittest.TestCase):\n    def test_a(self):\n        pass\n\n    def test_b(self):\n        self.fail('rot')\n\n"
                  "    @unittest.skip('grund')\n    def test_c(self):\n        pass\n\n\n"
                  "class B(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n        raise RuntimeError('abbruch')\n\n    def test_d(self):\n        pass\n")
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            (wurzel / "model" / "abschnitte").mkdir(parents=True)
            (wurzel / "tests").mkdir()
            (wurzel / "model" / "abschnitte" / "macos_tests.yaml").write_text("macos_tests: []\n", encoding="utf-8")
            (wurzel / "tests" / "test_x.py").write_text(quelle, encoding="utf-8")
            ziel = wurzel / "junit.xml"
            befehl = container_lauf.container_befehl([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "tests"], junit=str(ziel))
            fertig = subprocess.run(befehl, cwd=wurzel, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
            self.assertEqual(fertig.returncode, 1, fertig.stderr)
            suite = ET.fromstring(ziel.read_bytes())
        self.assertEqual((suite.tag, suite.get("tests"), suite.get("errors"), suite.get("failures"), suite.get("skipped")), ("testsuite", "3", "1", "1", "1"))
        self.assertEqual([len(suite.findall(f"testcase/{art}")) for art in ("error", "failure", "skipped")], [1, 1, 1])

    def test_s906_serieller_sammler_legt_echte_junit_in_den_ergebnisordner(self):
        import container_lauf
        compile(container_lauf.SAMMLER, "sammler", "exec")
        seriell = container_lauf.SAMMLER.split("def seriell():", 1)[1].split("code = parallel", 1)[0]
        self.assertIn("junit_ablegen(daten)", seriell)  # S-929 (a, b): das Ziel kommt als Argument, überschrieben statt xb
        self.assertNotIn("/ergebnis", container_lauf.SAMMLER)
        self.assertIn("resultclass=Spur", seriell)


if __name__ == "__main__":
    unittest.main()
