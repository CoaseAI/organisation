"""S-929 (F-269, Q-6): Eine Fernmessung meldet nie fälschlich grün. Jeder Fehlerfall (a) bis (h) hat hier einen Test; 0 Fehlerfälle enden mit Status grün.

(a) Archiv mit export-ignore, (b) Rückmeldung ohne Feld, mit Netz, ohne Isolation, mit Übersprung, (c) JUnit an der Grenze JUNIT_MAX, (d) Messrechner, der in
Wahrheit der Firmenrechner ist, und die Kettenzeilen der Entsperrung, (e) leere Auswahl und Bereinigung der Diagnose, (f) JUnit-Ziel nur als Argument, (g) der
Sammler überschreibt das Ziel und lässt ohne zusammengeführte JUnit keine Datei stehen, (h) Zahl der testcases ungleich `Ran N`.

Die Tests schreiben ihre JUnit unter ihrem Testordner (ein temporärer Ordner), nie nach /ergebnis."""
import base64
import hashlib
import os
import subprocess
import sys
import tempfile
import types
import unittest
import zlib
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest  # setzt sys.path auf plattformen/; muss vor den Modulen stehen

import container_lauf
import fern_lauf
import kern
import messlauf
import prueflauf
import test_fern_lauf as fern_test
import test_messpacht as pacht
import xml.etree.ElementTree as ET

skript = fern_lauf.pruefskript().messrechner


def junit_text(anzahl):
    return ('<testsuite tests="%d">' % anzahl + "".join('<testcase name="test_%d" id="m.K.test_%d" />' % (i, i) for i in range(anzahl)) + "</testsuite>").encode()


class ArchivUndRueckmeldung(fern_test.Fern):
    """(a) und (b): Kein Grün aus einem unvollständigen Archiv oder aus einer Rückmeldung, die nicht vollständig und sauber ist."""

    def test_a_export_ignore_gibt_export_unvollstaendig_und_sendet_nichts(self):
        (self.repo / ".gitattributes").write_text("code.py export-ignore\n", encoding="utf-8")
        fern_test.git(self.repo, "add", "-A")
        fern_test.git(self.repo, "commit", "-q", "-m", "ignore")
        self.commit = fern_test.git(self.repo, "rev-parse", "HEAD")
        with self.assertRaises(prueflauf._Fehler) as fehler:
            self.messen()
        self.assertEqual(fehler.exception.grund, "export_unvollstaendig")
        self.assertEqual((self.ssh, self.protokoll), ([], []))  # nichts geht hinüber
        ziel = self.wurzel / "baum"
        with self.assertRaises(prueflauf._Fehler) as fehler:
            prueflauf._archiv(self.repo, self.commit, self.wurzel / "x.tar")
        self.assertEqual(fehler.exception.grund, "export_unvollstaendig")
        self.assertFalse(ziel.exists())

    def test_b_je_fehlendem_antwortfeld_rueckmeldung_feld_fehlt(self):
        for feld in fern_lauf.ANTWORT_FELDER:
            with self.subTest(feld=feld):
                self.verfaelschen = lambda antwort, f=feld: {k: v for k, v in antwort.items() if k != f}
                ergebnis = self.messen()
                self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("fehler", "rueckmeldung_feld_fehlt", ""))

    def test_b_netz_isolation_und_uebersprungen_ergeben_je_fehler(self):
        sauber = dict(self.meldung)
        offen = {**sauber["isolation"], "ergebnis": "offen", "erreicht": {"ssh": 1, "laufzeit": 0, "socket": 0}}
        for grund, aenderung in (("netz_gemeldet", {"netz": True}), ("isolation_offen", {"isolation": offen}), ("uebersprungene_tests", {"uebersprungen": 1})):
            with self.subTest(grund=grund):
                self.meldung = {**sauber, **aenderung}
                ergebnis = self.messen()
                self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("fehler", grund, ""))
                self.assertNotEqual(ergebnis["ergebnis"], "gruen")
        self.meldung = sauber
        self.assertEqual(self.messen()["ergebnis"], "gruen")  # Gegenprobe: ohne Fehlerfall zählt der Lauf

    def test_b_fehlende_isolation_zaehlt_nie(self):
        ohne = {k: v for k, v in self.meldung.items() if k != "isolation"}
        self.meldung = ohne
        ergebnis = self.messen()
        self.assertEqual(ergebnis["ergebnis"], "fehler")
        self.assertNotEqual(ergebnis["grund"], "")


class JunitGrenze(unittest.TestCase):
    """(c): Genau JUNIT_MAX Bytes werden angenommen, ein Byte mehr oder ein abgeschnittener Strom nie."""

    @staticmethod
    def verpackt(daten):
        return base64.b64encode(zlib.compress(daten, 6)).decode("ascii")

    def test_c_entpacken_am_mac(self):
        grenze = fern_lauf.JUNIT_MAX
        genau, zuviel = b"x" * grenze, b"x" * (grenze + 1)
        self.assertEqual(fern_lauf._junit_entpacken(self.verpackt(genau)), genau)
        self.assertEqual(fern_lauf._junit_entpacken(self.verpackt(zuviel)), b"")
        abgeschnitten = base64.b64encode(zlib.compress(junit_text(5), 6)[:-6]).decode("ascii")
        self.assertEqual(fern_lauf._junit_entpacken(abgeschnitten), b"")
        for kaputt in (None, "", "!!kein base64!!", "AAAA", 5):
            self.assertEqual(fern_lauf._junit_entpacken(kaputt), b"")

    def test_c_lesen_am_messrechner(self):
        self.assertEqual(skript.JUNIT_MAX, fern_lauf.JUNIT_MAX)
        with tempfile.TemporaryDirectory() as ordner:
            datei = Path(ordner) / "junit.xml"
            for groesse, angenommen in ((skript.JUNIT_MAX, True), (skript.JUNIT_MAX + 1, False)):
                with open(datei, "wb") as f:
                    f.truncate(groesse)
                    f.seek(0)
                    f.write(b"x")
                self.assertEqual(skript._junit_lesen(datei) is not None, angenommen, groesse)
            verweis = Path(ordner) / "verweis.xml"
            verweis.symlink_to(datei)
            self.assertIsNone(skript._junit_lesen(verweis))

    def test_c_lesen_im_pruefort(self):
        with tempfile.TemporaryDirectory() as ordner:
            temp = Path(ordner)
            (temp / "lauf-1").mkdir()
            datei = temp / "lauf-1" / prueflauf.JUNIT_DATEI
            for groesse, laenge in ((prueflauf.JUNIT_MAX, prueflauf.JUNIT_MAX), (prueflauf.JUNIT_MAX + 1, 0)):
                with open(datei, "wb") as f:
                    f.truncate(groesse)
                self.assertEqual(len(prueflauf._junit_bytes(temp)), laenge, groesse)


class MessrechnerIstDerFirmenrechner(FirmaTest):
    """(d): Ein Eintrag, der auf den Firmenrechner selbst zeigt, taugt nie als Messrechner; Entsperren und Rücknahme schreiben je genau eine Zeile."""

    def modell(self, **eintrag):
        return {"platforms": {**pacht.MODELL["platforms"], "messrechner": [{**pacht.EINTRAG, **eintrag}]}}

    def test_d_loopback_und_unspezifizierte_adresse_sind_kein_messrechner(self):
        for adresse in ("mess@::1", "mess@0.0.0.0", "mess@127.0.0.1", "mess@localhost", "mess@LOCALHOST."):
            with self.subTest(adresse=adresse):
                self.assertEqual(messlauf.fern_rechner(self.modell(adresse=adresse)), [])
        self.assertEqual(messlauf.fern_rechner(self.modell()), [pacht.EINTRAG])

    def test_d_der_eigene_host_schluessel_ist_kein_messrechner(self):
        eigener = "ssh-ed25519 AAAAEIGENERSCHLUESSEL kommentar\n"
        echt = Path.read_text

        def lesen(pfad, *args, **kw):  # nur der Host-Schlüssel des Rechners ist ersetzt, die Konfiguration der Firma bleibt
            return eigener if str(pfad).endswith("ssh_host_ed25519_key.pub") else echt(pfad, *args, **kw)
        with mock.patch.object(Path, "read_text", lesen):
            self.assertEqual(messlauf.fern_rechner(self.modell(host_schluessel="ssh-ed25519 AAAAEIGENERSCHLUESSEL")), [])
            self.assertTrue(messlauf._mac_selbst({**pacht.EINTRAG, "host_schluessel": "ssh-ed25519 AAAAEIGENERSCHLUESSEL"}))
            self.assertFalse(messlauf._mac_selbst({**pacht.EINTRAG, "host_schluessel": "ssh-ed25519 AAAAANDERER"}))

    def test_d_entsperren_schreibt_genau_eine_zeile_und_die_ruecknahme_genau_eine(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO messrechner_sperren (rechner, messlauf, gegen, gesperrt) VALUES (?, 'ML-1', 'ML-2', 'jetzt')", (pacht.fern_test.KENNUNG,))
        vorher = len([z for z in self.kette() if z["art"] in (messlauf.ENTSPERRT, messlauf.SPERRE)])
        with kern.transaktion() as db:
            messlauf.entsperren(db, pacht.fern_test.KENNUNG, "FG-9", "takt")
        zeilen = [z for z in self.kette() if z["art"] in (messlauf.ENTSPERRT, messlauf.SPERRE)]
        self.assertEqual(len(zeilen) - vorher, 1)
        self.assertEqual((zeilen[-1]["art"], zeilen[-1]["daten"]["freigabe"]), (messlauf.ENTSPERRT, "FG-9"))
        with kern.transaktion() as db:
            messlauf.entsperrung_zuruecknehmen(db, "FG-9", "takt")
        zeilen = [z for z in self.kette() if z["art"] in (messlauf.ENTSPERRT, messlauf.SPERRE)]
        self.assertEqual(len(zeilen) - vorher, 2)
        self.assertEqual((zeilen[-1]["art"], zeilen[-1]["daten"]["ruecknahme"]), (messlauf.SPERRE, "FG-9"))
        with kern.transaktion() as db:
            messlauf.entsperrung_zuruecknehmen(db, "FG-9", "takt")  # zweimal zurückgenommen: keine zweite Zeile
        self.assertEqual(len([z for z in self.kette() if z["art"] in (messlauf.ENTSPERRT, messlauf.SPERRE)]) - vorher, 2)


class AuswahlUndDiagnose(unittest.TestCase):
    """(e): Eine leere Auswahl kommt nie in den Container; die Diagnose trägt weder Secret noch HOME und bleibt kurz."""

    def test_e_auswahl_leer(self):
        for auswahl in ([], [""], [None]):
            with self.subTest(auswahl=auswahl):
                with self.assertRaises(container_lauf.Abgewiesen) as fehler:
                    container_lauf.teil_befehl(["python3", "-m", "unittest", "discover", "-s", "t"], auswahl)
                self.assertEqual(fehler.exception.grund, "auswahl_leer")
                with self.assertRaises(container_lauf.Abgewiesen) as fehler:
                    container_lauf.pytest_teil_befehl(["python3"], auswahl)
                self.assertEqual(fehler.exception.grund, "auswahl_leer")

    def test_e_diagnose_bereinigen(self):
        geheim = "sk-ant-" + "a" * 30
        with mock.patch.dict(os.environ, {"HOME": "[entfernt]"}):
            text = prueflauf.diagnose_bereinigen(f"fehler ANTHROPIC_API_" + f"KEY={geheim} {geheim} [entfernt]/ordner/datei und " + "x" * 5000)
        self.assertNotIn(geheim, text)
        self.assertNotIn("s929probe", text)
        self.assertLessEqual(len(text), prueflauf.NACHLAUF_DETAIL_MAX)
        self.assertNotIn("\n", prueflauf.diagnose_bereinigen("a\nb\n" + geheim))


class JunitZielNurAlsArgument(unittest.TestCase):
    """(f) und (g): Das Ziel der JUnit ist ein Argument des echten Laufs; der Sammler überschreibt es und lässt ohne zusammengeführte JUnit keine Datei stehen."""

    BEFEHL = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "tests"]

    @staticmethod
    def baum(ordner, dateien=1):
        wurzel = Path(ordner) / "baum"
        (wurzel / "model" / "abschnitte").mkdir(parents=True)
        (wurzel / "tests").mkdir()
        (wurzel / "model" / "abschnitte" / "macos_tests.yaml").write_text("macos_tests: []\n", encoding="utf-8")
        for nummer in range(dateien):
            (wurzel / "tests" / f"test_x{nummer}.py").write_text("import unittest\n\n\nclass A(unittest.TestCase):\n    def test_a(self):\n        pass\n\n"
                                                                  "    def test_b(self):\n        pass\n", encoding="utf-8")
        return wurzel

    @staticmethod
    def lauf(befehl, wurzel):
        return subprocess.run(befehl, cwd=wurzel, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)

    def test_f_der_sammler_kennt_kein_festes_ziel(self):
        self.assertNotIn("/ergebnis", container_lauf.SAMMLER)
        self.assertNotIn("--junit", container_lauf.container_befehl(self.BEFEHL))
        self.assertNotIn("--junit", container_lauf.container_befehl(self.BEFEHL, 4))
        self.assertNotIn("--junit", container_lauf.teil_befehl(self.BEFEHL, ["test_x"]))
        echt = container_lauf.befehl_fuer({}, self.BEFEHL)
        self.assertEqual(echt[echt.index("--junit") + 1], container_lauf.JUNIT_ZIEL)
        self.assertEqual(container_lauf.JUNIT_ZIEL, "/ergebnis/junit.xml")

    def test_f_ohne_argument_schreibt_der_sammler_keine_datei(self):
        for parallel in (1, 2):
            with self.subTest(parallel=parallel), tempfile.TemporaryDirectory() as ordner:
                wurzel = self.baum(ordner, 2)
                fertig = self.lauf(container_lauf.container_befehl(self.BEFEHL, parallel), wurzel)
                self.assertEqual(fertig.returncode, 0, fertig.stderr)
                self.assertEqual(sorted(p.name for p in Path(ordner).rglob("*.xml")), [])

    def test_g_mit_argument_wird_das_ziel_ueberschrieben_nicht_xb(self):
        for parallel in (1, 2):
            with self.subTest(parallel=parallel), tempfile.TemporaryDirectory() as ordner:
                wurzel = self.baum(ordner, 2)
                ziel = Path(ordner) / "ergebnis" / "junit.xml"
                ziel.parent.mkdir()
                ziel.write_bytes(b"ATTRAPPE")  # eine Datei, die schon da liegt (etwa aus einem Test im Container)
                fertig = self.lauf(container_lauf.container_befehl(self.BEFEHL, parallel, junit=str(ziel)), wurzel)
                self.assertEqual(fertig.returncode, 0, fertig.stderr)
                wurzel_xml = ET.fromstring(ziel.read_bytes())
                self.assertEqual(len(wurzel_xml.findall("testcase")), 4)

    def test_g_ohne_zusammengefuehrte_junit_bleibt_keine_datei(self):
        teil = container_lauf._PARALLEL_TEIL.split("def junit_ablegen", 1)[1].split("def parallel(n)", 1)[0]
        with tempfile.TemporaryDirectory() as ordner:
            ziel = Path(ordner) / "junit.xml"
            umgebung = {"os": os, "JUNIT_GESAMT_MAX": 20_000_000, "a": types.SimpleNamespace(junit=str(ziel))}
            exec("def junit_ablegen" + teil, umgebung)
            ablegen = umgebung["junit_ablegen"]
            for nichts in (b"", b"x" * 20_000_001):
                ziel.write_bytes(b"ALT")
                ablegen(nichts)
                self.assertFalse(ziel.exists(), len(nichts))
            ablegen(b"")  # ohne Datei: kein Fehler
            ablegen(b"<neu/>")
            ablegen(b"<neuer/>")  # überschreibt
            self.assertEqual(ziel.read_bytes(), b"<neuer/>")
            umgebung["a"].junit = None
            ablegen(b"<nie/>")
            self.assertEqual(ziel.read_bytes(), b"<neuer/>")
            umgebung["a"].junit = str(Path(ordner) / "fehlt" / "junit.xml")  # Ordner fehlt: kein Fehler, keine Datei
            ablegen(b"<x/>")
            self.assertFalse((Path(ordner) / "fehlt").exists())


class ZahlDerTestcases(unittest.TestCase):
    """(h): Weicht die Zahl der testcases von `Ran N` ab, weist Main den Lauf ab (junit_abweichung); so ein Lauf wird nie gezählt."""

    AUSGABE = "...\n----\nRan %d tests in 0.1s\n\nOK\n"

    def test_h_abweichung_wird_abgewiesen(self):
        for ran, tests in ((4, 3), (2, 3), (0, 1)):
            with self.subTest(ran=ran, tests=tests):
                self.assertEqual(messlauf.junit_gegen_summe({"tests": tests, "sha256": "x"}, self.AUSGABE % ran), {"grund": "junit_abweichung"})

    def test_h_gleiche_zahl_ohne_summe_und_letzte_summe_gilt(self):
        zahlen = {"tests": 3, "sha256": "x"}
        self.assertEqual(messlauf.junit_gegen_summe(zahlen, self.AUSGABE % 3), zahlen)
        self.assertEqual(messlauf.junit_gegen_summe(zahlen, "kein unittest\n"), zahlen)
        self.assertEqual(messlauf.junit_gegen_summe(zahlen, (self.AUSGABE % 9) + (self.AUSGABE % 3)), zahlen)
        self.assertEqual(messlauf.junit_gegen_summe({"grund": "junit_fehlt"}, self.AUSGABE % 3), {"grund": "junit_fehlt"})
        self.assertEqual(messlauf.junit_gegen_summe(zahlen, None), zahlen)

    def test_h_der_grund_zaehlt_nie(self):
        self.assertIn("junit_abweichung", messlauf.JUNIT_INFRA)
        self.assertIn("junit_abweichung", messlauf.OHNE_ERGEBNIS)


class AusfuehrenMitAbweichung(pacht.FernAufbau):
    """(h) im Lauf: Ein Fernlauf mit grüner Rückmeldung, dessen JUnit eine andere Zahl testcases hat als `Ran N`, endet als fehler/junit_abweichung ohne Ablage."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(kern, "betriebsart", return_value="macos")
        p.start()
        self.addCleanup(p.stop)

    def test_h_gruene_rueckmeldung_mit_abweichender_junit_zaehlt_nicht(self):
        import parallel_suite
        self.verifiziert()
        bericht = {"tests": 5, "faelle": [], "alle": [("ok", f"pkg.mod.K.test_{i}", "") for i in range(5)]}
        falsch = parallel_suite.junit_zusammenfuehren([bericht])  # fünf testcases, die Ausgabe nennt `Ran 3`
        self.antwort = {**self.antwort, "junit": falsch}
        messlauf.ausfuehren("ML-901")
        with kern.transaktion() as db:
            lauf = dict(db.execute("SELECT zustand, grund FROM messlaeufe WHERE id = 'ML-901'").fetchone())
            zeilen = [dict(z) for z in db.execute("SELECT * FROM messlauf_junit WHERE messlauf = 'ML-901'")]
        self.assertEqual((lauf["zustand"], lauf["grund"]), ("fehler", "junit_abweichung"))
        self.assertNotIn(hashlib.sha256(falsch).hexdigest(), [z["sha256"] for z in zeilen])  # die falsche JUnit liegt nie als Beleg ab


if __name__ == "__main__":
    unittest.main()
