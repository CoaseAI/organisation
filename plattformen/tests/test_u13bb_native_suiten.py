"""U13bb (Umzug WSL; Entscheidungen Gruender 13.12. über den Architekten, Eintrag 115): native Pflicht-Suiten nach der Linux-Einstufung (F1 = (b)) und die
Kopplung an org-linux und org-linux-voll statt an den Mac-Rest (F3), an genau einer Stelle (`messlauf.kopplung`).

F1: Unter linux und wsl laufen Messlauf und Zustimmungslauf (`prueflauf.commit_pruefen`) eine Suite aus `vor_zustimmung` des Produkts organisation über
`linux_voll_lauf.suite_laden(loader, [<Kennung>])` aus dem Commit (`prueflauf.EINSTUFUNG_LAEUFER`), seriell; unter macos und bei unbekannter Betriebsart
unverändert. Die Sandbox ist ersetzt (`_laufen`, Probe, Kern-Budget), Export und git laufen echt. Der Läufer selbst läuft echt, mit einem nachgestellten
Sammler (der echte läuft nur unter Linux und ist in `tests/test_mac_liste.py` geprüft).
F3: wie `test_messlauf_herkunft.U13bKopplungUnterLinux`, mit Partnern. Jeder Test setzt die Betriebsart ausdrücklich (Muster U10a)."""
import ast
import contextlib
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, schreibe_json

import container_lauf
import etappenlauf
import kern
import messlauf
import prueflauf
import test_messlauf_herkunft as herkunft
import zustimmung

GRUEN = ("gruen", "", "Ran 1 test in 0.001s\n\nOK\n")
SUITE = "org-plattform"
BEFEHL = ["python3", "-m", "unittest", "discover", "-s", "plattformen/tests", "-t", "plattformen/tests", "-p", "test_*.py"]
LINUX = ("org-linux", "org-linux-voll")
UNBEKANNT = kern.Verweigert("betriebsart_unbekannt", plattform="win32")


def betriebsart(art):
    if isinstance(art, BaseException):
        return mock.patch.object(kern, "betriebsart", side_effect=art)
    return mock.patch.object(kern, "betriebsart", return_value=art)


def git(ordner, *argumente):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-C", str(ordner), *argumente],
                          capture_output=True, text=True, check=True).stdout.strip()


class Einstufung(FirmaTest):
    """k1 (F1): Welcher Befehl läuft über `commit_pruefen`, je Betriebsart."""

    def setUp(self):
        super().setUp()
        roh = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        platforms = roh.setdefault("platforms", {})
        platforms["pruefungen"] = [{"id": SUITE, "art": "test", "befehl": list(BEFEHL), "zeitlimit_s": 60, "prozesse": 4, "nur_vor_zustimmung": True},
                                   {"id": "nachbar", "art": "test", "befehl": list(BEFEHL), "zeitlimit_s": 60, "nur_vor_zustimmung": True}]
        platforms["produkt_pruefungen"] = [{"produkt": "organisation", "pruefungen": [], "vor_zustimmung": [SUITE], "quelle": "Test"}]
        platforms["prozesse_max"] = 32
        schreibe_json(kern.modell_pfad(), roh)
        self.m = kern.modell()

    def repo(self, produkt="organisation", mit_sammler=True):
        ordner = self.home / "produkte" / produkt
        (ordner / "plattformen" / "tests").mkdir(parents=True)
        (ordner / "plattformen" / "tests" / "test_a.py").write_text("import unittest\n", encoding="utf-8")
        if mit_sammler:
            (ordner / "plattformen" / "linux_voll").mkdir(parents=True)
            (ordner / "plattformen" / "linux_voll" / "linux_voll_lauf.py").write_text("SAMMLER = 'module'\n", encoding="utf-8")
        git(ordner, "init", "-q", "-b", "main")
        git(ordner, "add", "-A")
        git(ordner, "commit", "-q", "-m", "Stand")
        return git(ordner, "rev-parse", "HEAD")

    @contextlib.contextmanager
    def sandbox(self, art):
        """Sandbox, Probe, Kern-Budget und Programm ersetzt; liefert die Argumente jedes seriellen Laufs und die Prozesszahl jedes verteilten Laufs.
        U17n: Den Umfang, den ein verteilter Lauf bekommt (`einstufung`, sonst None), hält `self.einstufungen` je verteiltem Lauf fest."""
        seriell, verteilt = [], []
        self.einstufungen = []

        def laufen(art_, befehl, baum, platz, zeitlimit, lesbar=()):
            seriell.append(list(befehl))
            return GRUEN

        def parallel(pruefung, *rest, **benannt):
            verteilt.append(rest[-1])
            self.einstufungen.append(benannt.get("einstufung"))
            return GRUEN

        @contextlib.contextmanager
        def belegen(zahl):
            yield 0.0

        with betriebsart(art), mock.patch.object(prueflauf, "_laufen", laufen), mock.patch.object(prueflauf.parallel_suite, "laufen", parallel), \
                mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True), mock.patch.object(prueflauf, "sandbox_art", return_value="bwrap"), \
                mock.patch.object(prueflauf.kernbudget, "belegen", belegen), mock.patch.object(prueflauf, "_programm", return_value=("/usr/bin/python3", ())):
            yield seriell, verteilt

    def pruefen(self, art, commit, pruefung=SUITE, produkt="organisation", **weiter):
        with self.sandbox(art) as (seriell, verteilt):
            ergebnis = prueflauf.commit_pruefen(pruefung, produkt, commit, self.m, **weiter)
        return ergebnis, seriell, verteilt

    def test_s1_linux_und_wsl_laufen_die_einstufung_seriell(self):
        """U17n: Der Name bleibt aus U13bb. Seit U17n läuft die Einstufung unter linux und wsl verteilt, mit `prozesse: 4` und dem Umfang des Firmenstands,
        nicht mehr seriell."""
        commit = self.repo()
        for art in ("linux", "wsl"):
            with self.subTest(art=art):
                ergebnis, seriell, verteilt = self.pruefen(art, commit)
                self.assertEqual(ergebnis["ergebnis"], "gruen")
                self.assertEqual(seriell, [], "U17n: kein serieller Lauf, wenn die Verteilung läuft")
                self.assertEqual(verteilt, [4], "U17n: verteilt mit dem Festwert prozesse: 4")
                self.assertEqual(self.einstufungen, [prueflauf.einstufung_umfang(prueflauf.pruefungen(self.m)[SUITE])])
                self.assertEqual(self.einstufungen[0]["kennung"], SUITE, "der Umfang zur Kennung, aus dem Firmenstand")
        self.assertNotIn("linux_voll_lauf", prueflauf.EINSTUFUNG_LAEUFER, "U13bd: kein Sammler aus dem Commit")
        self.assertIn(prueflauf.EINSTUFUNG_DATEI, prueflauf.EINSTUFUNG_LAEUFER, "U13bd: der Umfang aus dem Firmenstand neben dem Baum")
        self.assertEqual(prueflauf.EINSTUFUNG_SAMMLER, "plattformen/linux_voll/linux_voll_lauf.py")

    def test_s1_definition_bleibt_gleich(self):
        """Befehl, Zeitlimit und Prüfsumme der Definition ändern sich nicht; nur die Kopie für den Lauf trägt das Feld."""
        commit = self.repo()
        baum = {"produkt": "organisation", "ordner": self.home / "produkte" / "organisation", "commit": commit, "grund": ""}
        with betriebsart("wsl"):
            lauf = prueflauf._einstufung(self.m, SUITE, baum, [])
        eintrag = prueflauf.pruefungen(lauf)[SUITE]
        self.assertEqual(eintrag[prueflauf.EINSTUFUNG_FELD], SUITE)
        self.assertEqual({k: v for k, v in eintrag.items() if k != prueflauf.EINSTUFUNG_FELD}, prueflauf.pruefungen(self.m)[SUITE])
        self.assertNotIn(prueflauf.EINSTUFUNG_FELD, prueflauf.pruefungen(self.m)[SUITE], "das Modell selbst bleibt unverändert")

    def test_s1_darwin_unveraendert(self):
        """Gegenprobe: unter macos die Suite wie bisher, verteilt mit dem Festwert, ohne Läufer der Einstufung."""
        commit = self.repo()
        with betriebsart("macos"):
            self.assertFalse(prueflauf.einstufung_gilt())
        ergebnis, seriell, verteilt = self.pruefen("macos", commit)
        self.assertEqual((ergebnis["ergebnis"], seriell, verteilt), ("gruen", [], [4]))
        ergebnis, seriell, verteilt = self.pruefen("macos", commit, "nachbar")
        self.assertEqual((seriell, verteilt), ([["/usr/bin/python3", *BEFEHL[1:]]], []))

    def test_s1_betriebsart_unbekannt_unveraendert(self):
        commit = self.repo()
        with betriebsart(UNBEKANNT):
            self.assertFalse(prueflauf.einstufung_gilt())
        ergebnis, seriell, verteilt = self.pruefen(UNBEKANNT, commit)
        self.assertEqual((ergebnis["ergebnis"], seriell, verteilt), ("gruen", [], [4]))

    def test_s1_einstufung_liest_die_betriebsart_neu(self):
        for art, erwartet in (("linux", True), ("wsl", True), ("macos", False)):
            with self.subTest(art=art), betriebsart(art):
                self.assertIs(prueflauf.einstufung_gilt(), erwartet)
        with betriebsart("wsl") as weiche:
            erst = prueflauf.einstufung_gilt()
            weiche.return_value = "macos"
            dann = prueflauf.einstufung_gilt()
        self.assertEqual((erst, dann, weiche.call_count), (True, False, 2))

    def test_s1_negativ_ohne_sammler_im_commit_die_ganze_suite(self):
        """Fehlt der Sammler im Commit, läuft unter wsl die ganze Suite wie bisher, also strenger (mit der Mac-Liste), nie weniger."""
        commit = self.repo(mit_sammler=False)
        ordner = self.home / "produkte" / "organisation"
        self.assertFalse(prueflauf._sammler_im_commit(ordner, commit))
        self.assertFalse(prueflauf._sammler_im_commit(ordner, "f" * 40), "unbekannter Commit: nein")
        ergebnis, seriell, verteilt = self.pruefen("wsl", commit)
        self.assertEqual((ergebnis["ergebnis"], seriell), ("gruen", []))
        self.assertEqual(len(verteilt), 1, "die ganze Suite, verteilt wie bisher")

    def test_s1_negativ_teilmessung_anderes_produkt_und_andere_pruefung_unveraendert(self):
        commit = self.repo()
        ergebnis, seriell, _ = self.pruefen("wsl", commit, auswahl=["plattformen/tests/test_a.py"])
        self.assertEqual(seriell[0][:2], ["/usr/bin/python3", "-c"])
        self.assertEqual(seriell[0][2], prueflauf.UNITTEST_AUSWAHL, "eine Teilmessung bleibt die Auswahl")
        _, seriell, _ = self.pruefen("wsl", commit, "nachbar")
        self.assertEqual(seriell, [["/usr/bin/python3", *BEFEHL[1:]]], "nicht in vor_zustimmung: unverändert")
        baum = {"produkt": "andere", "ordner": self.home / "produkte" / "andere", "commit": commit, "grund": ""}
        with betriebsart("wsl"):
            self.assertIs(prueflauf._einstufung(self.m, SUITE, baum, []), self.m, "nur das Produkt organisation")

    def test_s1_zustimmungslauf_und_messlauf_laufen_ohne_die_mac_liste(self):
        """Festlegung 1: beide Wege über `commit_pruefen`, unter wsl mit der Einstufung. U17n: verteilt mit dem Umfang des Firmenstands statt seriell."""
        commit = self.repo()
        with kern.transaktion() as db:
            db.execute("INSERT INTO zustimmungslaeufe (id, produkt, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                       "VALUES ('ZL-1', 'organisation', ?, ?, 'angefordert', 'unternehmensarchitekt', ?)", (commit, SUITE, kern.jetzt_iso()))
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, rechner) "
                       "VALUES ('ML-1', 'organisation', 'S-1', 1, 'O1', ?, ?, 'angefordert', 'a1-ut', ?, 'firmen-mac')", (commit, SUITE, kern.jetzt_iso()))
        with self.sandbox("wsl") as (seriell, verteilt), mock.patch.object(messlauf, "_melden", lambda *a: None):
            self.assertEqual(self.ok(zustimmung.testlauf("ZL-1"))["ergebnis"], "gruen")
            self.assertEqual(self.ok(messlauf.ausfuehren("ML-1"))["ergebnis"], "gruen")
        self.assertEqual(seriell, [])
        self.assertEqual(verteilt, [4, 4])
        self.assertEqual([e["kennung"] for e in self.einstufungen], [SUITE, SUITE], "beide Wege mit dem Umfang der Einstufung")
        with kern.lesen() as db:
            definition = db.execute("SELECT definition FROM messlaeufe WHERE id = 'ML-1'").fetchone()["definition"]
        self.assertEqual(definition, prueflauf.definition_sha(prueflauf.pruefungen(self.m)[SUITE]), "dieselbe Definition wie auf dem Mac")


class Laeufer(unittest.TestCase):
    """k1 (F1): `EINSTUFUNG_LAEUFER` läuft genau die Kennung und endet wie unittest (Summe, Exit). U13bd: Er sammelt selbst nach dem Umfang neben dem Baum
    (EINSTUFUNG_DATEI, aus dem Firmenstand); Sammler und Mac-Liste des Commits liest er nicht."""

    TESTS = ("import unittest\n\n"
             "class T(unittest.TestCase):\n"
             "    def test_a(self):\n"
             "        print('LIEF a')\n"
             "    def test_b(self):\n"
             "        self.assertEqual(1, {rot})\n")
    DATEI = "plattformen/tests/test_laeufer_probe.py"
    # U13bd: ein Sammler im Commit, der nur test_a liefert, und eine Mac-Liste im Commit, die die Datei ausschließt; beides darf nicht zählen
    KLEINER_SAMMLER = ("import unittest, sys, os\n"
                       "sys.path.insert(0, os.path.abspath(os.path.join('plattformen', 'tests')))\n"
                       "import test_laeufer_probe\n"
                       "def suite_laden(loader, kennungen):\n"
                       "    return unittest.TestSuite([test_laeufer_probe.T('test_a')])\n")
    ALTER_SAMMLER = ("def suite_laden(loader, kennungen=None):\n"
                     "    raise AssertionError('Linux-Vollauf: ungültige Einstufung: test_laeufer_probe: linux_lauf fehlt')\n")
    LISTE_IM_COMMIT = ("macos_tests:\n"
                       "  - {id: test_laeufer_probe, datei: plattformen/tests/test_laeufer_probe.py, behandlung: bleibt_auf_dem_mac, linux_lauf: ohne,"
                       " linux_entscheidung: x}\n")

    def lauf(self, rot=1, dateien=(), tests=(), kennung=SUITE, sammler=None, liste=None):
        with tempfile.TemporaryDirectory() as ordner:
            platz = Path(ordner)
            baum = platz / "baum"
            (baum / "plattformen" / "tests").mkdir(parents=True)
            (baum / self.DATEI).write_text(self.TESTS.format(rot=rot), encoding="utf-8")
            if sammler is not None:
                (baum / "plattformen" / "linux_voll").mkdir(parents=True)
                (baum / "plattformen" / "linux_voll" / "linux_voll_lauf.py").write_text(sammler, encoding="utf-8")
            if liste is not None:
                (baum / "model" / "abschnitte").mkdir(parents=True)
                (baum / "model" / "abschnitte" / "macos_tests.yaml").write_text(liste, encoding="utf-8")
            umfang = {"kennung": kennung, "start": "plattformen/tests", "top": "plattformen/tests", "muster": "test_*.py", "dateien": list(dateien),
                      "tests": list(tests)}
            (platz / prueflauf.EINSTUFUNG_DATEI).write_text(json.dumps(umfang), encoding="utf-8")
            umgebung = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            fertig = subprocess.run([sys.executable, "-c", prueflauf.EINSTUFUNG_LAEUFER, SUITE], cwd=baum, capture_output=True, text=True, timeout=120,
                                    env=umgebung)
        return fertig.returncode, fertig.stdout + fertig.stderr

    def test_s1_laeufer_gruen_mit_genau_der_kennung(self):
        code, ausgabe = self.lauf()
        self.assertEqual(code, 0, ausgabe)
        self.assertIn(f"Linux-Einstufung {SUITE} (Firmenstand): 0 Dateien und 0 Tests ausgeschlossen", ausgabe)
        self.assertIn("LIEF a", ausgabe)
        self.assertEqual(prueflauf.unittest_summe(ausgabe), "", "Summe wie unittest, ohne Übersprung")

    def test_s1_negativ_roter_test_und_leere_suite_sind_rot(self):
        code, ausgabe = self.lauf(rot=2)
        self.assertEqual(code, 1, ausgabe)
        self.assertIn("FAIL: test_b", ausgabe)
        code, ausgabe = self.lauf(dateien=[self.DATEI])
        self.assertNotEqual(code, 0, ausgabe)
        self.assertIn(f"Linux-Einstufung: {SUITE} liefert keinen Test", ausgabe)

    def test_s1_u13bd_laeufer_liest_weder_sammler_noch_liste_des_commits(self):
        """Festlegung 1: Sammler (nur test_a) und Mac-Liste (die Datei `ohne`) des Commits verkleinern den Umfang nicht; der rote test_b läuft."""
        code, ausgabe = self.lauf(rot=2, sammler=self.KLEINER_SAMMLER, liste=self.LISTE_IM_COMMIT)
        self.assertEqual(code, 1, ausgabe)
        self.assertIn("FAIL: test_b", ausgabe)
        self.assertIn("Ran 2 tests", ausgabe)

    def test_s1_u13bd_ausschluss_kommt_aus_dem_firmenstand(self):
        """Was der Firmenstand ausschließt (hier test_b), läuft nicht, auch ohne Sammler im Baum; eine Datei der Firma fällt ganz weg."""
        code, ausgabe = self.lauf(rot=2, tests=["test_laeufer_probe.T.test_b"])
        self.assertEqual(code, 0, ausgabe)
        self.assertIn("Ran 1 test", ausgabe)
        self.assertIn(f"Linux-Einstufung {SUITE} (Firmenstand): 0 Dateien und 1 Tests ausgeschlossen", ausgabe)

    def test_s1_u13bd_negativ_umfang_einer_anderen_kennung(self):
        code, ausgabe = self.lauf(kennung="andere")
        self.assertNotEqual(code, 0, ausgabe)
        self.assertIn("Linux-Einstufung: Umfang zu einer anderen Kennung", ausgabe)
        self.assertNotIn("LIEF a", ausgabe)

    def test_s4_u13bd_aelterer_sammler_im_commit_fuehrt_nicht_zu_rot(self):
        """Festlegung 4: Ein Sammler im Commit, der an einer unvollständigen Einstufung scheitert (Stand vor U14ba), macht den Lauf nicht rot."""
        code, ausgabe = self.lauf(sammler=self.ALTER_SAMMLER, liste="macos_tests:\n  - {id: test_x, datei: x.py, behandlung: bleibt_auf_dem_mac}\n")
        self.assertEqual(code, 0, ausgabe)
        self.assertNotIn("ungültige Einstufung", ausgabe)
        self.assertIn("Ran 2 tests", ausgabe)


class KopplungTest(herkunft.ContainerTest):
    """k3 (F3): Unter linux und wsl zählt ein grüner Container- oder Fernlauf erst mit grünem org-linux und org-linux-voll am selben Commit."""

    def stand(self, commit):
        plan = [("organisation", commit, "unittest", [])]
        definition = prueflauf.definition_sha(prueflauf.pruefungen(kern.modell())["unittest"])
        with kern.lesen() as db:
            return (messlauf.vollmessung_stand(db, plan), messlauf.messplan_stand(db, plan),
                    zustimmung._messlauf_uebernehmbar(db, commit, "unittest", definition),
                    messlauf.mac_rest_rot(db, "organisation", commit, "unittest", definition))

    def container_gruen(self, art):
        with betriebsart(art):
            story, _, commit = self.mit_baum()
            self.messen({}, story, commit)
        return story, commit

    def partner(self, story, commit, pruefung, zustand="gruen", grund=""):
        """Ein volles Ergebnis von `pruefung` am Commit, wie es die Testinstanz liefert (U14bb)."""
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT runde, team FROM eintraege WHERE id = ?", (story,)).fetchone()
            kennung = kern.neue_id(db, "ML")
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, beendet, "
                       "auswahl, rechner) VALUES (?, 'organisation', ?, ?, ?, ?, ?, ?, ?, 'takt', ?, ?, '', 'rechner-beispiel-1')",
                       (kennung, story, eintrag["runde"], eintrag["team"], commit, pruefung, zustand, grund, kern.jetzt_iso(), kern.jetzt_iso()))
        return kennung

    def liste(self, story):
        return {z["id"]: z for z in messlauf.liste_mensch(story)["daten"]["messlaeufe"]}

    def fehlt(self, commit, *pruefungen):
        return [("organisation", commit, p, []) for p in pruefungen]


class Kopplung(KopplungTest):
    def zaehlt_erst_mit_org_linux_voll_gruen(self, art):
        story, commit = self.container_gruen(art)
        with betriebsart(art):
            self.assertEqual(messlauf.kopplung(), LINUX)
            voll, plan, uebernehmbar, rot = self.stand(commit)
            self.assertEqual((voll["fehlt"], voll["gruen"], plan["fehlt"], uebernehmbar, rot), (self.fehlt(commit, *LINUX), [], self.fehlt(commit, *LINUX), None, None))
            eins = self.partner(story, commit, "org-linux")
            voll, _, uebernehmbar, _ = self.stand(commit)
            self.assertEqual((voll["fehlt"], voll["gruen"], uebernehmbar), (self.fehlt(commit, "org-linux-voll"), [], None), "ein Partner reicht nicht")
            zwei = self.partner(story, commit, "org-linux-voll")
            voll, plan, uebernehmbar, rot = self.stand(commit)
            self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"], plan, uebernehmbar, rot), ([], [], ["ML-1"], {"fehlt": [], "rot": []}, "ML-1", None))
            self.assertEqual(self.liste(story)["ML-1"]["org_linux_voll"], {"stand": "gruen", "laeufe": {"org-linux": eins, "org-linux-voll": zwei}})
        self.assertEqual([z for z in self.zeilen("messlaeufe") if z["pruefung"] == messlauf.MAC_REST], [], "kein Mac-Rest")

    def test_s3_linux_zaehlt_erst_mit_org_linux_voll_gruen(self):
        self.zaehlt_erst_mit_org_linux_voll_gruen("linux")

    def test_s3_wsl_zaehlt_erst_mit_org_linux_voll_gruen(self):
        self.zaehlt_erst_mit_org_linux_voll_gruen("wsl")

    def test_s3_negativ_roter_partner_macht_die_messung_rot(self):
        story, commit = self.container_gruen("wsl")
        with betriebsart("wsl"):
            self.partner(story, commit, "org-linux")
            rot_id = self.partner(story, commit, "org-linux-voll", "rot", "exit 1")
            voll, plan, uebernehmbar, rot = self.stand(commit)
            erwartet = [{"id": rot_id, "pruefung": "unittest", "zustand": "rot", "ursache": "org_linux_voll_rot"}]
            self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"], plan["rot"], uebernehmbar, rot), ([], erwartet, [], erwartet, None, rot_id))
            grund, daten = zustimmung._tests_vor_zustimmung(commit, kern.modell(), {"id": "unternehmensarchitekt"})
            self.assertEqual((grund, daten["pruefungen"], daten["laeufe"][0]["id"]), ("tests_rot", ["unittest"], rot_id))
            self.assertEqual(self.liste(story)["ML-1"]["org_linux_voll"]["stand"], "rot")
        self.assertEqual(messlauf.KOPPLUNG_ROT, {messlauf.MAC_REST: "mac_rest_rot", "org-linux": "org_linux_rot", "org-linux-voll": "org_linux_voll_rot"})

    def test_s3_negativ_partner_laufen_nie_lokal_und_nie_im_container(self):
        """O170 (OPL-170): Der Name bleibt aus U13bb. Seit O170 laufen die Partner unter wsl lokal über `commit_pruefen` wie jede Suite (vorher
        `fehler`/`nur_auf_der_testinstanz` ohne Lauf), weiter nie im Container. Ohne Ergebnis bleibt der gekoppelte Lauf ausstehend, mit grünem zählt er."""
        story, commit = self.container_gruen("wsl")
        for pruefung in LINUX:
            with self.subTest(pruefung=pruefung):
                kennung = next(z["id"] for z in self.zeilen("messlaeufe") if z["pruefung"] == pruefung and z["zustand"] == "angefordert")
                with betriebsart("wsl"), mock.patch.object(container_lauf, "messen") as container, \
                        mock.patch.object(prueflauf, "commit_pruefen", return_value=herkunft.GRUEN) as mac:
                    self.ok(messlauf.ausfuehren(kennung))
                mac.assert_called_once()
                self.assertEqual(mac.call_args.args[:3], (pruefung, "organisation", commit))
                container.assert_not_called()
                zeile = self.zeile(kennung)
                self.assertEqual((zeile["zustand"], zeile["image_digest"]), ("gruen", ""))
                if pruefung == LINUX[0]:
                    with betriebsart("wsl"):
                        voll, _, _, _ = self.stand(commit)
                    self.assertEqual(voll["fehlt"], self.fehlt(commit, LINUX[1]), "ohne Ergebnis des zweiten bleibt der Lauf ausstehend")
        self.assertIn(messlauf.LINUX_NICHT_HIER, messlauf.OHNE_ERGEBNIS, "Zeilen aus dem Bestand bleiben ohne Ergebnis")
        with betriebsart("wsl"):
            voll, _, _, _ = self.stand(commit)
        self.assertEqual((voll["fehlt"], voll["gruen"]), ([], ["ML-1"]), "beide Partner grün: der Lauf zählt")

    def test_s3_darwin_unveraendert(self):
        """Gegenprobe: unter macos koppelt der Lauf an den Mac-Rest, die Plattform fordert ihn an, und ein Partner unter Linux läuft wie jede Prüfung."""
        story, commit = self.container_gruen("macos")
        [rest] = [z for z in self.zeilen("messlaeufe") if z["pruefung"] == messlauf.MAC_REST]
        self.assertEqual((rest["commit_hash"], rest["zustand"]), (commit, "angefordert"))
        with betriebsart("macos"):
            self.assertEqual(messlauf.kopplung(), (messlauf.MAC_REST,))
            self.assertIs(messlauf.mac_rest_gekoppelt(), True)
            self.partner(story, commit, "org-linux")
            self.partner(story, commit, "org-linux-voll")
            voll, _, uebernehmbar, _ = self.stand(commit)
            self.assertEqual((voll["fehlt"], voll["gruen"], uebernehmbar), (self.fehlt(commit, messlauf.MAC_REST), [], None), "org-linux* zählen hier nicht")
            self.assertEqual(self.liste(story)["ML-1"]["mac_rest"], {"stand": "ausstehend", "id": ""})
        with kern.transaktion() as db:
            eintrag = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())
            kennung = messlauf._anlegen(db, eintrag, "a1-po", "organisation", commit, "org-linux-voll", [], messplan=True)["id"]
        with betriebsart("macos"), mock.patch.object(container_lauf, "messen") as container, \
                mock.patch.object(prueflauf, "commit_pruefen", return_value=herkunft.GRUEN) as mac:
            self.ok(messlauf.ausfuehren(kennung))
        container.assert_not_called()
        mac.assert_called_once()

    def test_s3_betriebsart_unbekannt_koppelt_an_den_mac_rest(self):
        with betriebsart(UNBEKANNT):
            self.assertEqual(messlauf.kopplung(), (messlauf.MAC_REST,))
        with betriebsart(RuntimeError("anders")), self.assertRaises(RuntimeError):
            messlauf.kopplung()

    def test_s4_negativ_mac_only_suite_unter_wsl_nicht_verlangt(self):
        """Festlegung 4: Unter wsl verlangt keine Messung den Mac-Rest: kein Lauf angefordert, keiner fehlt, ein roter macht nichts rot."""
        story, commit = self.container_gruen("wsl")
        with betriebsart("wsl"):
            voll, plan, _, _ = self.stand(commit)
            self.assertEqual((voll["fehlt"], plan["fehlt"]), (self.fehlt(commit, *LINUX), self.fehlt(commit, *LINUX)), "verlangt sind die Linux-Partner")
            self.assertNotIn(messlauf.MAC_REST, [p for _, _, p, _ in voll["fehlt"] + plan["fehlt"]])
            self.assertIs(messlauf.mac_rest_gekoppelt(), False)
            for pruefung in LINUX:
                self.partner(story, commit, pruefung)
            self.partner(story, commit, messlauf.MAC_REST, "rot", "exit 1")
            voll, _, uebernehmbar, rot = self.stand(commit)
        self.assertEqual((voll["rot"], voll["gruen"], uebernehmbar, rot), ([], ["ML-1"], "ML-1", None))
        self.assertEqual([z["id"] for z in self.zeilen("messlaeufe") if z["pruefung"] == messlauf.MAC_REST and z["zustand"] == "angefordert"], [])


class KeineZweiteWeiche(KopplungTest):
    """k3 (F3): `KOPPLUNG_OHNE_MAC_REST` ist an genau einer Stelle durch `KOPPLUNG` ersetzt; jede Stelle der Kopplung fragt nur `kopplung()`."""

    QUELLE = PLATTFORMEN_ORDNER / "messlauf.py"

    def aufrufer(self, ziel):
        """Die Funktionen in messlauf.py, die `ziel` (Attribut oder Name) aufrufen."""
        baum = ast.parse(self.QUELLE.read_text(encoding="utf-8"))
        gefunden = set()
        for funktion in (k for k in ast.walk(baum) if isinstance(k, ast.FunctionDef)):
            for knoten in ast.walk(funktion):
                if isinstance(knoten, ast.Call) and ((isinstance(knoten.func, ast.Attribute) and knoten.func.attr == ziel)
                                                     or (isinstance(knoten.func, ast.Name) and knoten.func.id == ziel)):
                    gefunden.add(funktion.name)
        return gefunden

    def test_s3_eine_weiche_statt_kopplung_ohne_mac_rest(self):
        self.assertFalse(hasattr(messlauf, "KOPPLUNG_OHNE_MAC_REST"))
        self.assertEqual(messlauf.KOPPLUNG, {"linux": LINUX, "wsl": LINUX})
        self.assertEqual(self.aufrufer("betriebsart"), {"kopplung", "mac_rest_auf_diesem_rechner"}, "nur die Weiche und der Ort des Mac-Rests (U13a)")
        # U13bd: `ausfuehren` fragte den Ort der Partner über `partner_ohne_ort`; O170: sie ist immer falsch, fragt die Weiche nicht, und niemand ruft sie auf
        # O170r (k1): `_nachmessen` fragt die Weiche, welche Prüfungen Partner sind, und prüft sie über dieselbe Prüfstelle wie `_partner_sichern`
        # S-1333: `_partner_linux` fragt dieselbe Weiche, ob beide Partner zum Plan gehören (Einarbeiten und Messtor, auch ohne Einarbeitung)
        self.assertEqual(self.aufrufer("kopplung"), {"mac_rest_gekoppelt", "_partner_lage", "_partner_sichern", "_nachmessen", "_partner_linux"})
        self.assertEqual(self.aufrufer("_partner_da"), {"_partner_sichern", "_nachmessen"}, "O170r: eine Prüfstelle, keine zweite Logik")
        self.assertEqual(self.aufrufer("partner_ohne_ort"), set(), "O170: kein Aufrufer mehr")
        self.assertLessEqual({"gekoppelt", "mac_rest_rot", "_kopplung", "_fehlende_partner"}, self.aufrufer("_partner_lage"))
        for datei in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            if datei.name != "messlauf.py":
                with self.subTest(datei=datei.name):
                    text = datei.read_text(encoding="utf-8")
                    self.assertNotIn("KOPPLUNG_OHNE_MAC_REST", text)
                    self.assertNotIn("LINUX_PARTNER", text, "keine zweite Liste der Partner")

    def test_s3_jede_stelle_folgt_der_weiche(self):
        """Mit ersetzter Weiche (Partner unter Linux bei Betriebsart macos) folgen Vollmessung, Messplan, Übernahme, Anzeige und Anforderung allein ihr."""
        with betriebsart("macos"), mock.patch.object(messlauf, "kopplung", return_value=LINUX):
            story, _, commit = self.mit_baum()
            self.messen({}, story, commit)
            voll, plan, uebernehmbar, _ = self.stand(commit)
            liste = self.liste(story)
        self.assertEqual((voll["fehlt"], plan["fehlt"], uebernehmbar), (self.fehlt(commit, *LINUX), self.fehlt(commit, *LINUX), None))
        self.assertEqual(liste["ML-1"]["org_linux_voll"]["stand"], "ausstehend")
        self.assertNotIn("mac_rest", liste["ML-1"])
        self.assertEqual([z for z in self.zeilen("messlaeufe") if z["pruefung"] == messlauf.MAC_REST], [], "kein Mac-Rest angefordert, obwohl macos")


# --- U13bd: Nachbesserung U13bb nach blinder Prüfung ------------------------------------------------------------------------------------------------------

def feste_kopplung(text):
    """U13bd (Festlegung 2): Stellen einer festen Kopplung an den Mac-Rest neben der Weiche: der Name MAC_REST (als Name, Attribut wie `messlauf.MAC_REST`
    oder Import) oder der Wert 'org-mac-rest' als Text. Docstrings und Kommentare zählen nicht."""
    funde = []
    for k in ast.walk(ast.parse(text)):
        if ((isinstance(k, ast.Attribute) and k.attr == "MAC_REST") or (isinstance(k, ast.Name) and k.id == "MAC_REST")
                or (isinstance(k, ast.alias) and k.name == "MAC_REST") or (isinstance(k, ast.Constant) and k.value == messlauf.MAC_REST)):
            funde.append(getattr(k, "lineno", 0))
    return funde


def aufrufer_in(text, ziel):
    """Die Funktionen in `text`, die `ziel` (Attribut oder Name) aufrufen."""
    gefunden = set()
    for funktion in (k for k in ast.walk(ast.parse(text)) if isinstance(k, ast.FunctionDef)):
        for knoten in ast.walk(funktion):
            if isinstance(knoten, ast.Call) and ((isinstance(knoten.func, ast.Attribute) and knoten.func.attr == ziel)
                                                 or (isinstance(knoten.func, ast.Name) and knoten.func.id == ziel)):
                gefunden.add(funktion.name)
    return gefunden


class U13bdUmfang(FirmaTest):
    """U13bd, Festlegungen 1 und 4: Unter linux und wsl bestimmt der Firmenstand den Umfang der Pflicht-Suite, nicht der geprüfte Commit. Über
    `commit_pruefen`, der Läufer läuft echt (ohne Sandbox, Ersatz für `_laufen`), Sammler und Mac-Liste des Commits liegen im Commit."""

    ROT = {"id": "test_u13bd_probe_rot", "datei": "plattformen/tests/test_u13bd_probe_rot.py", "behandlung": "bleibt_auf_dem_mac", "linux_lauf": "ohne",
           "linux_entscheidung": "Test U13bd"}
    KLEINER_SAMMLER = ("import os, sys, unittest\n"
                       "sys.path.insert(0, os.path.abspath(os.path.join('plattformen', 'tests')))\n"
                       "import test_u13bd_probe_gruen\n"
                       "def suite_laden(loader, kennungen):\n"
                       "    return unittest.TestSuite([test_u13bd_probe_gruen.G('test_g')])\n")
    ALTER_SAMMLER = ("def suite_laden(loader, kennungen=None):\n"
                     "    raise AssertionError('Linux-Vollauf: ungültige Einstufung: test_u13bd_probe_rot: linux_lauf fehlt')\n")
    KLEINE_LISTE = ("macos_tests:\n  - {id: test_u13bd_probe_rot, datei: plattformen/tests/test_u13bd_probe_rot.py, behandlung: bleibt_auf_dem_mac,"
                    " linux_lauf: ohne, linux_entscheidung: x}\n")
    ALTE_LISTE = "macos_tests:\n  - {id: test_u13bd_probe_rot, datei: plattformen/tests/test_u13bd_probe_rot.py, behandlung: bleibt_auf_dem_mac}\n"

    def setUp(self):
        super().setUp()
        self.firma([])

    def firma(self, liste):
        """Das laufende Modell (der Firmenstand) mit der Suite und der Mac-Liste `liste`."""
        roh = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        platforms = roh.setdefault("platforms", {})
        platforms["pruefungen"] = [{"id": SUITE, "art": "test", "befehl": list(BEFEHL), "zeitlimit_s": 60, "prozesse": 4, "nur_vor_zustimmung": True}]
        platforms["produkt_pruefungen"] = [{"produkt": "organisation", "pruefungen": [], "vor_zustimmung": [SUITE], "quelle": "Test"}]
        platforms["prozesse_max"] = 32
        platforms["macos_tests"] = liste
        schreibe_json(kern.modell_pfad(), roh)
        self.m = kern.modell()

    def repo(self, rot=True, sammler="SAMMLER = 'module'\n", liste="macos_tests: []\n"):
        ordner = self.home / "produkte" / "organisation"
        tests = ordner / "plattformen" / "tests"
        tests.mkdir(parents=True)
        (tests / "test_u13bd_probe_gruen.py").write_text("import unittest\n\nclass G(unittest.TestCase):\n    def test_g(self):\n        pass\n", encoding="utf-8")
        (tests / "test_u13bd_probe_rot.py").write_text(f"import unittest\n\nclass R(unittest.TestCase):\n    def test_r(self):\n        self.assertTrue({not rot})\n",
                                                       encoding="utf-8")
        (ordner / "plattformen" / "linux_voll").mkdir()
        (ordner / "plattformen" / "linux_voll" / "linux_voll_lauf.py").write_text(sammler, encoding="utf-8")
        (ordner / "model" / "abschnitte").mkdir(parents=True)
        (ordner / "model" / "abschnitte" / "macos_tests.yaml").write_text(liste, encoding="utf-8")
        git(ordner, "init", "-q", "-b", "main")
        git(ordner, "add", "-A")
        git(ordner, "commit", "-q", "-m", "Stand")
        return git(ordner, "rev-parse", "HEAD")

    def pruefen(self, art, commit):
        """`commit_pruefen` mit echtem Lauf: je serieller Lauf {befehl, umfang (die Datei neben dem Baum)}, je verteilter Lauf {verteilt}.
        U17n: Ein verteilter Lauf mit Linux-Einstufung (`einstufung`) läuft echt über `parallel_suite.laufen`; jeder seiner Prozesse (Erkennung und
        Läufer) steht dann wie ein serieller Lauf in der Liste. Der Ersatz für `_laufen` gibt dafür wie `_laufen` jedem Platz eigenes HOME und TMPDIR
        und legt die Ausgabe neben den Platz."""
        laeufe = []
        echt = prueflauf.parallel_suite.laufen

        def laufen(art_, befehl, baum, platz, zeitlimit, lesbar=()):
            platz = Path(platz)
            datei = platz / prueflauf.EINSTUFUNG_DATEI
            laeufe.append({"befehl": list(befehl), "umfang": json.loads(datei.read_text(encoding="utf-8")) if datei.exists() else None})
            (platz / "home").mkdir(exist_ok=True)
            (platz / "tmp").mkdir(exist_ok=True)
            umgebung = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            umgebung.update(HOME=str(platz / "home"), TMPDIR=str(platz / "tmp"))
            fertig = subprocess.run([sys.executable, *befehl[1:]], cwd=baum, capture_output=True, text=True, timeout=120, env=umgebung)
            text = fertig.stdout + fertig.stderr
            (platz.parent / f"{platz.name}.ausgabe").write_text(text, encoding="utf-8")
            return ("gruen", "", text) if fertig.returncode == 0 else ("rot", f"exit {fertig.returncode}", text)

        def parallel(pruefung, *rest, **benannt):
            if benannt.get("einstufung") is not None:
                return echt(pruefung, *rest, **benannt)
            laeufe.append({"verteilt": rest[-1]})
            return GRUEN

        @contextlib.contextmanager
        def belegen(zahl):
            yield 0.0

        with betriebsart(art), mock.patch.object(prueflauf, "_laufen", laufen), mock.patch.object(prueflauf.parallel_suite, "laufen", parallel), \
                mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True), mock.patch.object(prueflauf, "sandbox_art", return_value="bwrap"), \
                mock.patch.object(prueflauf.kernbudget, "belegen", belegen), mock.patch.object(prueflauf, "_programm", return_value=("/usr/bin/python3", ())):
            ergebnis = prueflauf.commit_pruefen(SUITE, "organisation", commit, self.m)
        return ergebnis, laeufe

    def test_s1_u13bd_negativ_commit_verkleinert_seine_liste_zaehlt_nicht(self):
        """Szenario der Prüfung: Der Commit trägt den roten Test in seine Mac-Liste ein und ersetzt `suite_laden` durch eine Suite mit einem trivialen Test.
        Unter linux und wsl läuft der rote Test trotzdem, der Lauf ist rot."""
        commit = self.repo(rot=True, sammler=self.KLEINER_SAMMLER, liste=self.KLEINE_LISTE)
        for art in ("wsl", "linux"):
            with self.subTest(art=art):
                ergebnis, laeufe = self.pruefen(art, commit)
                self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("rot", "exit 1"), ergebnis["ausgabe"])
                self.assertIn("test_r", ergebnis["ausgabe"])
                # U17n: zwei Testdateien, verteilt; jeder Prozess läuft den Läufer der Einstufung mit dem Umfang des Firmenstands, davor die Erkennung
                mit_umfang = [l for l in laeufe if l["umfang"] is not None]
                self.assertEqual([l["befehl"][2] for l in mit_umfang], [prueflauf.parallel_suite.LAEUFER_EINSTUFUNG] * 2)
                self.assertEqual({l["befehl"][2] for l in laeufe if l["umfang"] is None}, {prueflauf.parallel_suite.ERKENNUNG})
                self.assertEqual({(tuple(l["umfang"]["dateien"]), tuple(l["umfang"]["tests"])) for l in mit_umfang}, {((), ())},
                                 "der Umfang des Firmenstands, nicht der des Commits")

    def test_s1_u13bd_umfang_kommt_aus_dem_firmenstand(self):
        """Schließt der Firmenstand den roten Test aus, läuft er nicht, obwohl die Mac-Liste des Commits leer ist; die Datei neben dem Baum ist genau
        `einstufung_umfang` des laufenden Modells und als Zeile in der Ausgabe sichtbar."""
        self.firma([dict(self.ROT)])
        commit = self.repo(rot=True)
        ergebnis, laeufe = self.pruefen("wsl", commit)
        self.assertEqual(ergebnis["ergebnis"], "gruen", ergebnis["ausgabe"])
        definition = prueflauf.pruefungen(self.m)[SUITE]
        erwartet = {"kennung": SUITE, "start": "plattformen/tests", "top": "plattformen/tests", "muster": "test_*.py",
                    "dateien": ["plattformen/tests/test_u13bd_probe_rot.py"], "tests": []}
        self.assertEqual(prueflauf.einstufung_umfang(definition), erwartet)
        self.assertEqual(laeufe[0]["umfang"], erwartet)
        self.assertIn(f"Linux-Einstufung {SUITE} (Firmenstand): 1 Dateien und 0 Tests ausgeschlossen", ergebnis["ausgabe"])
        self.firma([])
        ergebnis, _ = self.pruefen("wsl", commit)
        self.assertEqual(ergebnis["ergebnis"], "rot", "ohne Eintrag im Firmenstand läuft der rote Test")

    def test_s1_u13bd_negativ_ungueltige_einstufung_der_firma_ganze_suite(self):
        """Ist die Einstufung des Firmenstands ungültig (bleibt_auf_dem_mac ohne linux_lauf), läuft die ganze Suite wie bisher, also strenger."""
        self.firma([{k: v for k, v in self.ROT.items() if k not in ("linux_lauf", "linux_entscheidung")}])
        self.assertIsNone(prueflauf.einstufung_umfang(prueflauf.pruefungen(self.m)[SUITE]))
        commit = self.repo(rot=False)
        baum = {"produkt": "organisation", "ordner": self.home / "produkte" / "organisation", "commit": commit, "grund": ""}
        with betriebsart("wsl"):
            self.assertIs(prueflauf._einstufung(self.m, SUITE, baum, []), self.m)
        _, laeufe = self.pruefen("wsl", commit)
        self.assertEqual(laeufe, [{"verteilt": 4}], "die ganze Suite, verteilt wie bisher, ohne Läufer der Einstufung")

    def test_s1_u13bd_negativ_firmenstand_vor_dem_lauf_ungueltig_ohne_ergebnis(self):
        """Wird die Einstufung zwischen Auswahl und Lauf ungültig, endet der Lauf als `fehler`/`einstufung_ungueltig`, kein Urteil über den Commit."""
        commit = self.repo(rot=False)
        umfang = prueflauf.einstufung_umfang(prueflauf.pruefungen(self.m)[SUITE])
        with mock.patch.object(prueflauf, "einstufung_umfang", side_effect=[umfang, None]):
            ergebnis, laeufe = self.pruefen("wsl", commit)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], laeufe), ("fehler", prueflauf.EINSTUFUNG_UNGUELTIG, []))
        self.assertIn(prueflauf.EINSTUFUNG_UNGUELTIG, prueflauf.SUITE_INFRA)
        self.assertIn(prueflauf.EINSTUFUNG_UNGUELTIG, messlauf.OHNE_ERGEBNIS)

    def test_s4_u13bd_aelterer_sammler_im_commit_kein_rot(self):
        """Festlegung 4: Liegt ein Sammler im Commit, dessen Einstufung unvollständig ist (Stand vor U14ba), ist der Lauf nicht rot: Er läuft nach dem
        Firmenstand, der Sammler des Commits wird nicht geladen."""
        commit = self.repo(rot=False, sammler=self.ALTER_SAMMLER, liste=self.ALTE_LISTE)
        ergebnis, laeufe = self.pruefen("wsl", commit)
        self.assertEqual(ergebnis["ergebnis"], "gruen", ergebnis["ausgabe"])
        self.assertNotIn("ungültige Einstufung", ergebnis["ausgabe"])
        # U17n: verteilt, je Testdatei ein Prozess mit dem Läufer der Einstufung
        self.assertEqual([l["befehl"][2] for l in laeufe if l["umfang"] is not None], [prueflauf.parallel_suite.LAEUFER_EINSTUFUNG] * 2)


class U13bdEtappenlauf(KopplungTest):
    """U13bd, Festlegung 2: Der Etappenlauf koppelt über `messlauf.kopplung()`, die eine Weiche, statt fest an den Mac-Rest."""

    def etappenlauf(self, art):
        story, commit = self.container_gruen(art)
        with kern.transaktion() as db:
            db.execute("INSERT INTO etappenlaeufe (id, planung, etappe, produkt, kopf, stories, zustand, infra, vorher_rot, begonnen) "
                       "VALUES ('EL-1', 'PL-1', '1', 'organisation', ?, ?, 'messen', '', '', ?)", (commit, json.dumps([story]), kern.jetzt_iso()))
            db.execute("INSERT INTO etappenlauf_messungen (etappenlauf, messlauf, commit_hash, pruefung, art) VALUES ('EL-1', 'ML-1', ?, 'unittest', ?)",
                       (commit, etappenlauf.KOPF))
        return story, commit

    def schritt(self, art, weiche=None):
        """`mac_rest_anfordern` und das Urteil über die Kopf-Messung, unter `art`; `weiche` ersetzt `messlauf.kopplung`."""
        ersatz = mock.patch.object(messlauf, "kopplung", return_value=weiche) if weiche is not None else contextlib.nullcontext()
        with betriebsart(art), ersatz, kern.transaktion() as db:
            lauf = dict(db.execute("SELECT * FROM etappenlaeufe WHERE id = 'EL-1'").fetchone())
            neu = etappenlauf.mac_rest_anfordern(db, lauf)
            kopf = next(z for z in etappenlauf._messungen(db, lauf) if z["art"] == etappenlauf.KOPF)
        return neu, kopf

    def im_lauf(self, story, commit, pruefung, zustand="gruen", grund=""):
        kennung = self.partner(story, commit, pruefung, zustand, grund)
        with kern.transaktion() as db:
            db.execute("INSERT INTO etappenlauf_messungen (etappenlauf, messlauf, commit_hash, pruefung, art) VALUES ('EL-1', ?, ?, ?, ?)",
                       (kennung, commit, pruefung, etappenlauf.MAC))
        return kennung

    def im_etappenlauf(self, pruefung):
        with kern.lesen() as db:
            return [z["messlauf"] for z in db.execute("SELECT messlauf FROM etappenlauf_messungen WHERE etappenlauf = 'EL-1' AND pruefung = ?", (pruefung,))]

    def test_s2_u13bd_etappenlauf_unter_wsl_koppelt_an_org_linux_voll(self):
        """Szenario der Prüfung: Unter wsl fordert der Etappenlauf keinen Mac-Rest an; er urteilt wie `messlauf.kopplung()` (org-linux, org-linux-voll).
        O170: Die Partner fordert er an (vorher U13bd: nicht angefordert, Kopf infra), einmal je Commit und Partner; bis zu ihrem Ergebnis ist der Kopf offen."""
        story, commit = self.etappenlauf("wsl")
        neu, kopf = self.schritt("wsl")
        self.assertEqual((neu, kopf["ergebnis"]), ([commit], "offen"), "O170: Partner angefordert, bis zum Ergebnis offen")
        self.assertEqual([z for z in self.zeilen("messlaeufe") if z["pruefung"] == messlauf.MAC_REST], [], "kein Mac-Rest")
        self.assertEqual([len(self.im_etappenlauf(p)) for p in LINUX], [1, 1], "je Partner ein Lauf im Etappenlauf")
        neu, _ = self.schritt("wsl")
        self.assertEqual(neu, [], "einmal je Commit und Partner")
        with kern.transaktion() as db:
            db.execute("DELETE FROM etappenlauf_messungen WHERE art = ?", (etappenlauf.MAC,))
        with betriebsart("wsl"), kern.transaktion() as db:
            lauf = dict(db.execute("SELECT * FROM etappenlaeufe WHERE id = 'EL-1'").fetchone())
            self.assertEqual(etappenlauf._weiter(db, kern.modell(), lauf, []), "", "ohne Partner offen: kein Ende")
            self.assertEqual(tuple(db.execute("SELECT zustand, grund FROM etappenlaeufe WHERE id = 'EL-1'").fetchone()), ("messen", ""))
        self.im_lauf(story, commit, "org-linux")
        rot = self.im_lauf(story, commit, "org-linux-voll", "rot", "exit 1")
        _, kopf = self.schritt("wsl")
        self.assertEqual((kopf["ergebnis"], kopf["grund"], kopf["mac_rest"]), ("rot", "org_linux_voll_rot", rot))
        self.im_lauf(story, commit, "org-linux-voll")
        _, kopf = self.schritt("wsl")
        self.assertEqual(kopf["ergebnis"], "gruen", "beide Partner grün: zählt")
        self.im_lauf(story, commit, messlauf.MAC_REST, "rot", "exit 1")
        _, kopf = self.schritt("wsl")
        self.assertEqual(kopf["ergebnis"], "gruen", "ein roter Mac-Rest wirkt unter wsl nicht (Festlegung 4 aus U13bb)")

    def test_s2_u13bd_etappenlauf_folgt_der_weiche(self):
        """Mit ersetzter Weiche folgt der Etappenlauf allein ihr: unter wsl mit (org-mac-rest,) fordert er den Mac-Rest an, unter macos mit den Partnern
        unter Linux nicht den Mac-Rest, sondern (O170) die Partner (vorher U13bd: nichts, Kopf infra). Gegenprobe: unter macos ohne Ersatz wie bisher der
        Mac-Rest, einmal je Commit."""
        _, commit = self.etappenlauf("wsl")
        neu, kopf = self.schritt("wsl", weiche=(messlauf.MAC_REST,))
        self.assertEqual((neu, kopf["ergebnis"], len(self.im_etappenlauf(messlauf.MAC_REST))), ([commit], "offen", 1))
        with kern.transaktion() as db:
            db.execute("DELETE FROM etappenlauf_messungen WHERE art = ?", (etappenlauf.MAC,))
        neu, kopf = self.schritt("macos", weiche=LINUX)
        self.assertEqual((neu, kopf["ergebnis"], self.im_etappenlauf(messlauf.MAC_REST)), ([commit], "offen", []), "unter macos, aber die Weiche sagt Linux")
        self.assertEqual([len(self.im_etappenlauf(p)) for p in LINUX], [1, 1])
        with kern.transaktion() as db:
            db.execute("DELETE FROM etappenlauf_messungen WHERE art = ?", (etappenlauf.MAC,))
        neu, kopf = self.schritt("macos")
        self.assertEqual((neu, kopf["ergebnis"], len(self.im_etappenlauf(messlauf.MAC_REST))), ([commit], "offen", 1))
        neu, _ = self.schritt("macos")
        self.assertEqual(neu, [], "einmal je Commit und Partner")


class U13bdKeineFesteKopplung(unittest.TestCase):
    """U13bd, Festlegung 2: Außer der Weiche in messlauf.py koppelt kein Modul fest an den Mac-Rest; der Etappenlauf fragt `messlauf.kopplung()`."""

    def test_s2_u13bd_keine_feste_kopplung_ausserhalb_der_weiche(self):
        for datei in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            if datei.name != "messlauf.py":
                with self.subTest(datei=datei.name):
                    self.assertEqual(feste_kopplung(datei.read_text(encoding="utf-8")), [])
        text = (PLATTFORMEN_ORDNER / "etappenlauf.py").read_text(encoding="utf-8")
        self.assertLessEqual({"_messungen", "mac_rest_anfordern"}, aufrufer_in(text, "kopplung"))
        self.assertEqual(aufrufer_in(text, "partner_ohne_ort"), set(), "O170: der Filter `partner_ohne_ort` fällt im Etappenlauf weg")

    def test_s2_u13bd_gegenprobe_alte_stelle_wird_gefunden(self):
        """Setzt man im Etappenlauf die alte feste Kopplung wieder ein (statt der Weiche der Mac-Rest), findet die Prüfung sie, und die Weiche fehlt."""
        text = (PLATTFORMEN_ORDNER / "etappenlauf.py").read_text(encoding="utf-8")
        self.assertIn("messlauf.kopplung()", text)
        alt = text.replace("messlauf.kopplung()", "(messlauf.MAC_REST,)")
        self.assertGreaterEqual(len(feste_kopplung(alt)), 2)
        self.assertEqual(aufrufer_in(alt, "kopplung") & {"_messungen", "mac_rest_anfordern"}, set())
        self.assertEqual(len(feste_kopplung('ziel = "org-mac-rest"\nfrom messlauf import MAC_REST\n')), 2, "auch als Text und als Import")


class U13bdPartnerOhneOrt(KopplungTest):
    """U13bd, Festlegung 3, bis O170: Unter linux und wsl forderte die Plattform org-linux und org-linux-voll nicht an. O170 (OPL-170): Die Partner haben
    ihren Ort in der Firma; die Plattform fordert sie an und misst sie nativ. Die Namen der Tests bleiben aus U13bd, die Erwartungen folgen O170."""

    def eintrag(self, story):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())

    def test_s3_u13bd_partner_ohne_ort_je_betriebsart(self):
        """O170: `partner_ohne_ort` ist unter jeder Betriebsart falsch (vorher wahr für die Partner unter linux und wsl)."""
        for art in ("linux", "wsl", "macos", UNBEKANNT):
            with self.subTest(art=art), betriebsart(art):
                self.assertEqual([messlauf.partner_ohne_ort(p) for p in (*LINUX, messlauf.MAC_REST, "unittest")], [False, False, False, False])

    def test_s3_u13bd_negativ_nach_dem_einarbeiten_keine_endlosen_partner_laeufe(self):
        """Szenario der Prüfung: grüner Fernlauf unter wsl, danach misst die Plattform je Durchgang nach. O170r (Eingabe wie vor O170, nur die Erwartung
        folgt O170): Die Partner hat sie zum grünen Lauf schon angefordert; `nach_einarbeiten` legt danach keinen weiteren an, an dem Commit gibt es je
        Partner (org-linux, org-linux-voll) genau einen Lauf. Ohne ihr Ergebnis zählt die Messung nicht (nichts gelockert)."""
        story, commit = self.container_gruen("wsl")
        m = kern.modell()  # die Pflicht-Suite ist hier `unittest`, die der grüne Container-Lauf gemessen hat
        m["platforms"]["produkt_pruefungen"] = [{"produkt": "organisation", "pruefungen": [], "vor_zustimmung": ["unittest"], "quelle": "Test"}]
        with betriebsart("wsl"):
            for _ in range(prueflauf.ROT_MAX + 2):
                with kern.transaktion() as db:
                    neu = messlauf.nach_einarbeiten(db, m, self.eintrag(story), [{"produkt": "organisation", "nach": commit}])
                self.assertEqual(neu, [])
            voll, _, uebernehmbar, _ = self.stand(commit)
        self.assertEqual(sorted(z["pruefung"] for z in self.zeilen("messlaeufe") if z["pruefung"] in LINUX and z["commit_hash"] == commit), sorted(LINUX),
                         "O170r: je Partner genau ein Lauf, nicht mehr")
        self.assertEqual((voll["fehlt"], voll["gruen"], uebernehmbar), (self.fehlt(commit, *LINUX), [], None))

    def test_s3_u13bd_partner_sichern_keine_endlosen_partner_laeufe(self):
        """Der Test, den O170 an die Stelle des Schutztests gesetzt hatte, als eigener Test (O170r, k3 und k4 e): grüner Fernlauf unter wsl, danach fragt
        `_partner_sichern` je Durchgang wieder. Die Partner hat die Plattform zum grünen Lauf schon angefordert (je einer); solange sie offen sind, legt sie
        keine weiteren an, und ohne ihr Ergebnis zählt die Messung nicht (nichts gelockert)."""
        story, commit = self.container_gruen("wsl")
        with betriebsart("wsl"):
            for _ in range(prueflauf.ROT_MAX + 2):
                with kern.transaktion() as db:
                    self.assertEqual(messlauf._partner_sichern(db, self.zeile("ML-1")), {}, "die offenen Partner werden nicht noch einmal angefordert")
            voll, _, uebernehmbar, _ = self.stand(commit)
        self.assertEqual(sorted(z["pruefung"] for z in self.zeilen("messlaeufe") if z["pruefung"] in LINUX), sorted(LINUX), "je Partner genau ein Lauf")
        self.assertEqual((voll["fehlt"], voll["gruen"], uebernehmbar), (self.fehlt(commit, *LINUX), [], None))

    def test_s3_u13bd_suite_und_partner_mit_ort_werden_weiter_angefordert(self):
        """O170: `_nachmessen` fordert unter wsl wie unter macos die Suite und den Partner an (vorher unter wsl ohne org-linux). O170r: Die Partner, die
        der grüne Lauf angefordert hat, enden hier ohne Ergebnis (Bestand `nur_auf_der_testinstanz`); ein solcher Lauf zählt für die Prüfstelle
        `_partner_da` nicht, der Partner fehlt also und wird angefordert. Mit offenem Partnerlauf legt `_nachmessen` keinen an
        (tests/test_o170_partner_nativ.py, O170rBefunde)."""
        story, commit = self.container_gruen("wsl")
        with kern.transaktion() as db:
            db.execute(f"UPDATE messlaeufe SET zustand = 'fehler', grund = ?, beendet = ? WHERE pruefung IN ({', '.join('?' * len(LINUX))})",
                       (messlauf.LINUX_NICHT_HIER, kern.jetzt_iso(), *LINUX))
        fehlt = [("organisation", commit, "unittest"), ("organisation", commit, "org-linux")]
        for art in ("wsl", "macos"):
            with self.subTest(art=art), betriebsart(art), kern.transaktion() as db:
                neu = messlauf._nachmessen(db, kern.modell(), self.eintrag(story), fehlt)
                self.assertEqual([z["pruefung"] for z in neu], ["unittest", "org-linux"])


# --- U13bf: Befunde der blinden Prüfung von U13bd ---------------------------------------------------------------------------------------------------------

class U13bfLaeuferLink(unittest.TestCase):
    """U13bf, Befund 1 (medium): Ein Link im Commit an einem ausgeschlossenen Pfad schließt keine andere Datei aus. Der Läufer läuft echt im Baum."""

    GRUEN = "import unittest\n\nclass G(unittest.TestCase):\n    def test_g(self):\n        pass\n"
    ROT = "import unittest\n\nclass R(unittest.TestCase):\n    def test_r(self):\n        self.assertTrue(False)\n"

    def lauf(self, dateien, aufbau):
        """`aufbau(baum)` legt die Dateien im Baum an; der Umfang schließt `dateien` aus. (Code, Ausgabe)."""
        with tempfile.TemporaryDirectory() as ordner:
            platz = Path(ordner)
            baum = platz / "baum"
            (baum / "plattformen" / "tests").mkdir(parents=True)
            aufbau(baum)
            umfang = {"kennung": SUITE, "start": "plattformen/tests", "top": "plattformen/tests", "muster": "test_*.py", "dateien": list(dateien), "tests": []}
            (platz / prueflauf.EINSTUFUNG_DATEI).write_text(json.dumps(umfang), encoding="utf-8")
            umgebung = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            fertig = subprocess.run([sys.executable, "-c", prueflauf.EINSTUFUNG_LAEUFER, SUITE], cwd=baum, capture_output=True, text=True, timeout=120,
                                    env=umgebung)
        return fertig.returncode, fertig.stdout + fertig.stderr

    def test_s13bf_k1_negativ_link_an_ausgeschlossener_datei_verweigert(self):
        """Szenario der Prüfung: test_mac_only.py ist ein Link auf die rote test_zustimmung_probe.py. Bis U13bd fielen beide weg und der Lauf war grün."""
        def aufbau(baum):
            tests = baum / "plattformen" / "tests"
            (tests / "test_g.py").write_text(self.GRUEN, encoding="utf-8")
            (tests / "test_zustimmung_probe.py").write_text(self.ROT, encoding="utf-8")
            os.symlink("test_zustimmung_probe.py", tests / "test_mac_only.py")
        code, ausgabe = self.lauf(["plattformen/tests/test_mac_only.py"], aufbau)
        self.assertNotEqual(code, 0, ausgabe)
        self.assertIn("Linux-Einstufung: ausgeschlossener Pfad ist im Commit ein Link: plattformen/tests/test_mac_only.py", ausgabe)
        self.assertNotIn("Ran ", ausgabe, "verweigert vor dem Sammeln")

    def test_s13bf_k1_negativ_link_im_ordner_eines_ausgeschlossenen_pfads_verweigert(self):
        """Ein Ordner auf dem Weg ist ein Link: Der Pfad zeigte sonst auf die rote Datei im Startordner."""
        def aufbau(baum):
            tests = baum / "plattformen" / "tests"
            (tests / "test_g.py").write_text(self.GRUEN, encoding="utf-8")
            (tests / "test_m.py").write_text(self.ROT, encoding="utf-8")
            os.symlink("tests", baum / "plattformen" / "mac")
        code, ausgabe = self.lauf(["plattformen/mac/test_m.py"], aufbau)
        self.assertNotEqual(code, 0, ausgabe)
        self.assertIn("ausgeschlossener Pfad ist im Commit ein Link: plattformen/mac/test_m.py", ausgabe)

    def test_s13bf_k1_link_auf_ausgeschlossene_datei_faellt_nicht_mit_weg(self):
        """Kein Ausschluss fremder Dateien: Ein Link unter anderem Namen auf eine ausgeschlossene Datei läuft (bis U13bd fiel er über realpath mit weg).
        Gegenprobe im selben Test: ohne den Link bleibt die gewöhnliche Datei ausgeschlossen."""
        def aufbau(baum, link=True):
            tests = baum / "plattformen" / "tests"
            (tests / "test_g.py").write_text(self.GRUEN, encoding="utf-8")
            (tests / "test_mac_only.py").write_text(self.ROT, encoding="utf-8")
            if link:
                os.symlink("test_mac_only.py", tests / "test_neu.py")
        code, ausgabe = self.lauf(["plattformen/tests/test_mac_only.py"], aufbau)
        self.assertEqual(code, 1, ausgabe)
        self.assertIn("test_neu", ausgabe)
        self.assertIn("Ran 2 tests", ausgabe, "test_g und test_neu, die ausgeschlossene Datei selbst nicht")
        self.assertIn(f"Linux-Einstufung {SUITE} (Firmenstand): 1 Dateien und 0 Tests ausgeschlossen", ausgabe)
        code, ausgabe = self.lauf(["plattformen/tests/test_mac_only.py"], lambda baum: aufbau(baum, link=False))
        self.assertEqual(code, 0, ausgabe)
        self.assertIn("Ran 1 test", ausgabe)


class U13bfUmfang(FirmaTest):
    """U13bf, Befunde 1 und 2 über `commit_pruefen` mit echtem Export (git archive) und echtem Läufer, wie `U13bdUmfang`."""

    firma = U13bdUmfang.firma
    pruefen = U13bdUmfang.pruefen
    MAC_ONLY = {"id": "test_mac_only", "datei": "plattformen/tests/test_mac_only.py", "behandlung": "bleibt_auf_dem_mac", "linux_lauf": "ohne",
                "linux_entscheidung": "Test U13bf"}

    def setUp(self):
        super().setUp()
        self.firma([])

    def repo(self, link=False):
        ordner = self.home / "produkte" / "organisation"
        tests = ordner / "plattformen" / "tests"
        tests.mkdir(parents=True)
        (tests / "test_u13bd_probe_gruen.py").write_text(U13bfLaeuferLink.GRUEN, encoding="utf-8")
        (tests / "test_u13bd_probe_rot.py").write_text(U13bfLaeuferLink.ROT, encoding="utf-8")
        if link:
            os.symlink("test_u13bd_probe_rot.py", tests / "test_mac_only.py")
        (ordner / "plattformen" / "linux_voll").mkdir()
        (ordner / "plattformen" / "linux_voll" / "linux_voll_lauf.py").write_text("SAMMLER = 'module'\n", encoding="utf-8")
        git(ordner, "init", "-q", "-b", "main")
        git(ordner, "add", "-A")
        git(ordner, "commit", "-q", "-m", "Stand")
        return git(ordner, "rev-parse", "HEAD")

    def test_s13bf_k1_negativ_symlink_im_commit_macht_den_lauf_rot(self):
        """Szenario der Prüfung über den ganzen Weg: Der Firmenstand schließt test_mac_only.py aus, der Commit macht sie zum Link auf die rote Datei.
        Unter wsl und linux ist der Lauf rot (bis U13bd grün: beide Dateien fielen weg)."""
        self.firma([dict(self.MAC_ONLY)])
        commit = self.repo(link=True)
        for art in ("wsl", "linux"):
            with self.subTest(art=art):
                ergebnis, laeufe = self.pruefen(art, commit)
                self.assertEqual(ergebnis["ergebnis"], "rot", ergebnis["ausgabe"])
                self.assertIn("ausgeschlossener Pfad ist im Commit ein Link", ergebnis["ausgabe"])
                # U17n: die ausgeschlossene Datei wird nicht verteilt; jeder Prozess prüft den Link selbst und endet rot
                self.assertEqual([l["befehl"][2] for l in laeufe if l["umfang"] is not None], [prueflauf.parallel_suite.LAEUFER_EINSTUFUNG] * 2)

    def test_s13bf_k2_start_top_muster_aus_dem_firmenstand(self):
        """Befund 2: `einstufung_umfang` nimmt -s, -t und -p aus der Definition des Firmenstands, nicht aus der übergebenen (des Commits)."""
        firma = prueflauf.pruefungen(self.m)[SUITE]
        for option, wert in (("-p", "test_trivial*.py"), ("-s", "plattformen/tests/leer"), ("-t", "plattformen")):
            with self.subTest(option=option):
                befehl = list(BEFEHL)
                befehl[befehl.index(option) + 1] = wert
                umfang = prueflauf.einstufung_umfang({**firma, "befehl": befehl})
                self.assertEqual((umfang["start"], umfang["top"], umfang["muster"]), ("plattformen/tests", "plattformen/tests", "test_*.py"))
        self.assertIsNone(prueflauf.einstufung_umfang({**firma, "id": "unbekannt"}), "eine Suite, die der Firmenstand nicht kennt: fail-closed")

    def test_s13bf_k2_negativ_muster_im_commit_verkleinert_den_messlauf_nicht(self):
        """Szenario der Prüfung: Das Modell des Commits setzt für die Suite `-p test_u13bd_probe_gruen*.py`. Unter wsl läuft trotzdem der rote Test, der Lauf
        ist rot (bis U13bd grün mit nur der trivialen Datei)."""
        commit = self.repo()
        firmenstand = self.m
        roh = copy.deepcopy(self.m)
        roh["platforms"]["pruefungen"][0]["befehl"] = [*BEFEHL[:-1], "test_u13bd_probe_gruen*.py"]
        self.assertIn(SUITE, prueflauf.pruefungen(roh), "die Definition des Commits ist gültig")
        self.m = roh
        try:
            ergebnis, laeufe = self.pruefen("wsl", commit)
        finally:
            self.m = firmenstand
        self.assertEqual(ergebnis["ergebnis"], "rot", ergebnis["ausgabe"])
        self.assertIn("test_r", ergebnis["ausgabe"])
        mit_umfang = [l for l in laeufe if l["umfang"] is not None]  # U17n: verteilt, jeder Prozess mit dem Muster des Firmenstands
        self.assertEqual(len(mit_umfang), 2, laeufe)
        self.assertEqual({l["umfang"]["muster"] for l in mit_umfang}, {"test_*.py"})


class U13bfEtappenlauf(KopplungTest):
    """U13bf, Befund 3, bis O170: Fehlten unter linux und wsl nur Partner ohne Ort, maß der Etappenlauf am selben Stand nicht neu. O170 (OPL-170): Es gibt
    keine Partner ohne Ort mehr (Merkmal `partner_ohne_ort` und `_wartet_auf_partner` entfallen); die Plattform fordert sie an, und ohne ihr Ergebnis gilt
    `_neu_noetig` wie für jede Messung. Die Namen der Tests bleiben aus U13bf."""

    MERKMAL = "partner_ohne_ort"  # bis O170 `etappenlauf.PARTNER_OHNE_ORT`

    etappenlauf = U13bdEtappenlauf.etappenlauf
    schritt = U13bdEtappenlauf.schritt
    im_lauf = U13bdEtappenlauf.im_lauf

    def ende(self):
        """Ein Schritt `_weiter` unter wsl, dann der Lauf, wie er in der Datenbank steht."""
        with betriebsart("wsl"), kern.transaktion() as db:
            lauf = dict(db.execute("SELECT * FROM etappenlaeufe WHERE id = 'EL-1'").fetchone())
            etappenlauf._weiter(db, kern.modell(), lauf, [])
            return dict(db.execute("SELECT * FROM etappenlaeufe WHERE id = 'EL-1'").fetchone())

    def neu(self, lauf, kopf=None):
        with betriebsart("wsl"), kern.lesen() as db:
            return etappenlauf._neu_noetig(db, lauf, json.loads(lauf["stories"]), kopf or lauf["kopf"], lauf["infra"], ["unittest"])

    def test_s13bf_k2_negativ_partner_ohne_ort_kein_neuer_lauf_am_selben_stand(self):
        """O170: grüner Container-Lauf am Kopf unter wsl. Die Plattform fordert die Partner an, der Kopf ist offen und der Etappenlauf endet nicht (vorher
        U13bf: infra mit Merkmal, Ende ohne Ergebnis, nie neu am selben Stand). Enden die Partner ohne Ergebnis, ist der Kopf infra, der Etappenlauf endet
        ohne Ergebnis und misst wie jede Messung neu (bis ROT_MAX sofort). Ein neuer Kopf beginnt einen neuen Lauf."""
        self.etappenlauf("wsl")
        neu, kopf = self.schritt("wsl")
        self.assertEqual((len(neu), kopf["ergebnis"]), (1, "offen"))
        self.assertNotIn(self.MERKMAL, kopf)
        self.assertFalse(hasattr(etappenlauf, "_wartet_auf_partner"))
        self.assertFalse(hasattr(etappenlauf, "PARTNER_OHNE_ORT"))
        self.assertEqual(self.ende()["zustand"], "messen", "offen: kein Ende")
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'fehler', grund = 'lauf_abgebrochen', beendet = ? WHERE pruefung IN (?, ?)",
                       (kern.jetzt_iso(), *LINUX))
        _, kopf = self.schritt("wsl")
        self.assertEqual(kopf["ergebnis"], "infra")
        self.assertNotIn(self.MERKMAL, kopf)
        lauf = self.ende()
        self.assertEqual((lauf["zustand"], lauf["grund"]), ("ohne_ergebnis", "infrastruktur"))
        with betriebsart("wsl"), kern.lesen() as db:
            self.assertLess(etappenlauf._ohne_ergebnis_zahl(db, lauf), prueflauf.ROT_MAX)
        self.assertIs(self.neu(lauf), True, "O170: wie jede Messung sofort neu bis ROT_MAX")
        self.assertIs(self.neu(lauf, kopf="f" * 40), True, "ein neuer Kopf misst neu")

    def test_s13bf_k2_gegenprobe_echte_infrastruktur_misst_wie_bisher_neu(self):
        """Hat ein Partner ein Ergebnis ohne Urteil (echte Infrastruktur, hier eine Zeile aus dem Bestand mit `nur_auf_der_testinstanz`), gilt `_neu_noetig`
        wie bisher: sofort neu bis ROT_MAX. O170: Der zweite Partner ist grün gemessen; sonst wäre er angefordert und der Kopf offen."""
        story, commit = self.etappenlauf("wsl")
        self.im_lauf(story, commit, "org-linux", "fehler", messlauf.LINUX_NICHT_HIER)
        self.im_lauf(story, commit, "org-linux-voll")
        _, kopf = self.schritt("wsl")
        self.assertEqual(kopf["ergebnis"], "infra")
        self.assertNotIn(self.MERKMAL, kopf)
        lauf = self.ende()
        self.assertEqual(lauf["zustand"], "ohne_ergebnis")
        self.assertIs(self.neu(lauf), True)

    def test_s13bf_k2_gegenprobe_rot_und_offen_unveraendert(self):
        """Ein roter Partner macht den Kopf rot, kein Merkmal; unter macos bleibt der Mac-Rest offen (er hat dort einen Ort)."""
        story, commit = self.etappenlauf("wsl")
        self.im_lauf(story, commit, "org-linux-voll", "rot", "exit 1")
        _, kopf = self.schritt("wsl")
        self.assertEqual(kopf["ergebnis"], "rot")
        self.assertNotIn(self.MERKMAL, kopf)
        with kern.transaktion() as db:
            db.execute("DELETE FROM etappenlauf_messungen WHERE art = ?", (etappenlauf.MAC,))
        _, kopf = self.schritt("macos")
        self.assertEqual(kopf["ergebnis"], "offen")
        self.assertNotIn(self.MERKMAL, kopf)


# --- U17n: Pflicht-Suiten mit Linux-Einstufung laufen verteilt --------------------------------------------------------------------------------------------

def u17n_quelle(klasse, gruen=1, rot=0, fehler=0, aus=0, namen=()):
    """Eine Testdatei: `gruen` grüne, `rot` rote, `fehler` mit Ausnahme, `aus` übersprungene Tests; `namen` zusätzliche rote Tests mit diesem Namen. Jeder
    gelaufene Test gibt `LIEF <id>` aus."""
    teile = [f"    def test_g{i}(self):\n        print('LIEF', self.id())\n" for i in range(gruen)]
    teile += [f"    def test_r{i}(self):\n        print('LIEF', self.id())\n        self.fail('absichtlich')\n" for i in range(rot)]
    teile += [f"    def test_e{i}(self):\n        print('LIEF', self.id())\n        raise RuntimeError('absichtlich')\n" for i in range(fehler)]
    teile += [f"    @unittest.skip('grund-u17n')\n    def test_s{i}(self):\n        pass\n" for i in range(aus)]
    teile += [f"    def {n}(self):\n        print('LIEF', self.id())\n        self.fail('mac')\n" for n in namen]
    return f"import unittest\n\n\nclass {klasse}(unittest.TestCase):\n" + "".join(teile)


def u17n_lief(ausgabe):
    return sorted(z.split("LIEF ", 1)[1].strip() for z in ausgabe.splitlines() if z.startswith("LIEF "))


class U17nTest(FirmaTest):
    """U17n: zwei Pflicht-Suiten aus `vor_zustimmung` mit demselben Befehl, eine seriell (`prozesse: 1`), eine verteilt (`prozesse: 3`). `commit_pruefen`
    läuft wie in `U13bdUmfang` mit echtem Export, echtem Läufer und echter Verteilung; ersetzt sind nur Sandbox, Probe, Kern-Budget und Programm. Der Ersatz
    für `_laufen` gibt jedem Platz wie `_laufen` eigenes HOME und TMPDIR und legt die Ausgabe neben den Platz."""

    SERIELL, PARALLEL = "org-u17n-seriell", "org-u17n-parallel"
    MAC = {"id": "test_u17n_mac", "datei": "plattformen/tests/test_u17n_mac.py", "behandlung": "bleibt_auf_dem_mac", "linux_lauf": "ohne",
           "linux_entscheidung": "Test U17n"}
    OHNE = {"id": "test_u17n_c", "datei": "plattformen/tests/test_u17n_c.py", "behandlung": "bleibt_auf_dem_mac", "linux_lauf": "ohne",
            "tests": ["C.test_mac"], "linux_entscheidung": "Test U17n"}

    def setUp(self):
        super().setUp()
        self.firma([])

    def firma(self, liste, prozesse=3):
        roh = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        platforms = roh.setdefault("platforms", {})
        platforms["pruefungen"] = [
            {"id": self.SERIELL, "art": "test", "befehl": list(BEFEHL), "zeitlimit_s": 120, "prozesse": 1, "nur_vor_zustimmung": True},
            {"id": self.PARALLEL, "art": "test", "befehl": list(BEFEHL), "zeitlimit_s": 120, "prozesse": prozesse, "nur_vor_zustimmung": True}]
        platforms["produkt_pruefungen"] = [{"produkt": "organisation", "pruefungen": [], "vor_zustimmung": [self.SERIELL, self.PARALLEL], "quelle": "Test"}]
        platforms["prozesse_max"] = 32
        platforms["macos_tests"] = liste
        schreibe_json(kern.modell_pfad(), roh)
        self.m = kern.modell()

    def repo(self, dateien, links=()):
        """Ein Commit im Produkt organisation mit `dateien` ({Name: Text} unter plattformen/tests), `links` ((Name, Ziel)) und dem Sammler."""
        ordner = self.home / "produkte" / "organisation"
        tests = ordner / "plattformen" / "tests"
        tests.mkdir(parents=True)
        for name, text in dateien.items():
            (tests / name).write_text(text, encoding="utf-8")
        for name, ziel in links:
            os.symlink(ziel, tests / name)
        (ordner / "plattformen" / "linux_voll").mkdir()
        (ordner / "plattformen" / "linux_voll" / "linux_voll_lauf.py").write_text("SAMMLER = 'module'\n", encoding="utf-8")
        git(ordner, "init", "-q", "-b", "main")
        git(ordner, "add", "-A")
        git(ordner, "commit", "-q", "-m", "Stand")
        return git(ordner, "rev-parse", "HEAD")

    def pruefen(self, art, commit, pruefung):
        """(Ergebnis von `commit_pruefen`, Läufe). Je Lauf in der Sandbox {art, befehl, umfang, platz}; je Aufruf der Verteilung zusätzlich
        `self.verteilt` mit (Prozesszahl, Umfang oder None)."""
        laeufe, self.verteilt = [], []
        echt = prueflauf.parallel_suite.laufen

        def laufen(art_, befehl, baum, platz, zeitlimit, lesbar=()):
            platz = Path(platz)
            datei = platz / prueflauf.EINSTUFUNG_DATEI
            laeufe.append({"art": art_, "befehl": list(befehl), "umfang": json.loads(datei.read_text(encoding="utf-8")) if datei.exists() else None,
                           "platz": platz.name})
            (platz / "home").mkdir()
            (platz / "tmp").mkdir()
            umgebung = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            umgebung.update(HOME=str(platz / "home"), TMPDIR=str(platz / "tmp"))
            fertig = subprocess.run([sys.executable, *befehl[1:]], cwd=baum, capture_output=True, text=True, timeout=120, env=umgebung)
            text = fertig.stdout + fertig.stderr
            (platz.parent / f"{platz.name}.ausgabe").write_text(text, encoding="utf-8")
            return ("gruen", "", text) if fertig.returncode == 0 else ("rot", f"exit {fertig.returncode}", text)

        def parallel(eintrag, *rest, **benannt):
            self.verteilt.append((rest[-1], benannt.get("einstufung")))
            return echt(eintrag, *rest, **benannt)

        @contextlib.contextmanager
        def belegen(zahl):
            yield 0.0

        with betriebsart(art), mock.patch.object(prueflauf, "_laufen", laufen), mock.patch.object(prueflauf.parallel_suite, "laufen", parallel), \
                mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True), mock.patch.object(prueflauf, "sandbox_art", return_value="bwrap"), \
                mock.patch.object(prueflauf.kernbudget, "belegen", belegen), mock.patch.object(prueflauf, "_programm", return_value=("/usr/bin/python3", ())):
            ergebnis = prueflauf.commit_pruefen(pruefung, "organisation", commit, self.m)
        return ergebnis, laeufe

    def beide(self, commit, art="wsl"):
        """Seriell und verteilt auf demselben Commit: (seriell, verteilt, Läufe des verteilten)."""
        seriell, _ = self.pruefen(art, commit, self.SERIELL)
        parallel, laeufe = self.pruefen(art, commit, self.PARALLEL)
        return seriell, parallel, laeufe

    @staticmethod
    def prozesse_mit_umfang(laeufe):
        return [l for l in laeufe if l["umfang"] is not None]

    def gleicher_befund(self, parallel, seriell):
        """Zahlen gleich, rote Namen als Menge gleich: Die Reihenfolge der Namen folgt bei der Verteilung den Prozessen."""
        self.assertEqual({k: v for k, v in parallel["befund"].items() if k != "namen"}, {k: v for k, v in seriell["befund"].items() if k != "namen"},
                         parallel["ausgabe"])
        self.assertEqual(sorted(parallel["befund"]["namen"]), sorted(seriell["befund"]["namen"]))


class U17nVerteilt(U17nTest):
    """U17n k1 und k2 über `commit_pruefen`."""

    BEISPIEL = {"test_u17n_a.py": u17n_quelle("A", gruen=2), "test_u17n_b.py": u17n_quelle("B", gruen=2, rot=1),
                "test_u17n_c.py": u17n_quelle("C", gruen=1, namen=("test_mac",)), "test_u17n_d.py": u17n_quelle("D", gruen=1),
                "test_u17n_mac.py": u17n_quelle("Mac", gruen=1, rot=1)}

    def test_s17n_k1_parallel_und_seriell_gleich_auf_kleinem_beispiel(self):
        """k1: Auf demselben Commit liefern seriell (Läufer der Einstufung) und verteilt dieselben Tests, dieselben Zahlen und dieselben roten Namen. Der
        Firmenstand schließt eine Datei ganz und einen Test einzeln aus; keiner kommt dazu, keiner fällt weg."""
        self.firma([dict(self.MAC), dict(self.OHNE)])
        seriell, parallel, laeufe = self.beide(self.repo(self.BEISPIEL))
        self.assertEqual((seriell["ergebnis"], seriell["grund"]), ("rot", "exit 1"), seriell["ausgabe"])
        self.assertEqual((parallel["ergebnis"], parallel["grund"]), ("rot", "exit 1"), parallel["ausgabe"])
        self.gleicher_befund(parallel, seriell)
        self.assertEqual(len(seriell["befund"]["namen"]), 1)
        self.assertEqual((seriell["befund"]["tests"], seriell["befund"]["fehlschlaege"], seriell["befund"]["uebersprungen"]), (7, 1, 0))
        self.assertEqual(u17n_lief(parallel["ausgabe"]), u17n_lief(seriell["ausgabe"]))
        self.assertEqual(len(u17n_lief(seriell["ausgabe"])), 7)
        self.assertNotIn("test_u17n_mac", " ".join(u17n_lief(parallel["ausgabe"])), "die ausgeschlossene Datei läuft nicht")
        self.assertNotIn("test_u17n_c.C.test_mac", u17n_lief(parallel["ausgabe"]), "der ausgeschlossene Test läuft nicht")
        self.assertIn("== Prozess 1 von 3", parallel["ausgabe"], "verteilt")
        self.assertNotIn("== Prozess", seriell["ausgabe"], "seriell")
        verteilte = sorted(d for l in self.prozesse_mit_umfang(laeufe) for d in l["befehl"][5:])
        self.assertEqual(verteilte, ["test_u17n_a.py", "test_u17n_b.py", "test_u17n_c.py", "test_u17n_d.py"], "jede Datei genau einmal, ohne die ausgeschlossene")

    def test_s17n_k1_prozesszahl_wie_im_modell(self):
        """k1: unter linux und wsl mit derselben Zahl `prozesse` wie im Modell, und die Verteilung bekommt den Umfang des Firmenstands."""
        commit = self.repo(self.BEISPIEL)
        for art, zahl in (("wsl", 3), ("linux", 2)):
            with self.subTest(art=art, zahl=zahl):
                self.firma([dict(self.MAC)], prozesse=zahl)
                ergebnis, laeufe = self.pruefen(art, commit, self.PARALLEL)
                umfang = prueflauf.einstufung_umfang(prueflauf.pruefungen(self.m)[self.PARALLEL])
                self.assertEqual(self.verteilt, [(zahl, umfang)])
                self.assertEqual(len({l["platz"] for l in self.prozesse_mit_umfang(laeufe)}), zahl, ergebnis["ausgabe"])
                self.assertIn(f"von {zahl}:", ergebnis["ausgabe"])

    def test_s17n_k1_negativ_sperren_aus_u13bd_und_u13bf_bleiben(self):
        """k1, Sperren: Mit gültiger Einstufung verteilt die Plattform mit dem Umfang. Ein ausgeschlossener Pfad, der im Commit ein Link ist, macht jeden
        Prozess rot. Ist die Einstufung der Firma ungültig, läuft die ganze Suite (Verteilung ohne Umfang). Wird sie zwischen Auswahl und Lauf ungültig,
        startet nichts (`einstufung_ungueltig`)."""
        self.firma([dict(self.MAC)])
        commit = self.repo({k: v for k, v in self.BEISPIEL.items() if k != "test_u17n_mac.py"}, links=[("test_u17n_mac.py", "test_u17n_b.py")])
        ergebnis, laeufe = self.pruefen("wsl", commit, self.PARALLEL)
        self.assertEqual(ergebnis["ergebnis"], "rot", ergebnis["ausgabe"])
        self.assertIn("ausgeschlossener Pfad ist im Commit ein Link: plattformen/tests/test_u17n_mac.py", ergebnis["ausgabe"])
        self.assertIn("== Prozess", ergebnis["ausgabe"], "verteilt, nicht seriell")
        self.assertNotIn("LIEF", ergebnis["ausgabe"], "kein Test lief: verweigert vor dem Sammeln")
        self.assertEqual([z for z, _ in self.verteilt], [3])
        self.firma([{k: v for k, v in self.MAC.items() if k != "linux_lauf"}])
        ergebnis, laeufe = self.pruefen("wsl", commit, self.PARALLEL)
        self.assertEqual(self.verteilt, [(3, None)], "ungültige Einstufung: die ganze Suite, ohne Umfang")
        self.assertEqual(self.prozesse_mit_umfang(laeufe), [])
        self.firma([dict(self.MAC)])
        umfang = prueflauf.einstufung_umfang(prueflauf.pruefungen(self.m)[self.PARALLEL])
        with mock.patch.object(prueflauf, "einstufung_umfang", side_effect=[umfang, None]):
            ergebnis, laeufe = self.pruefen("wsl", commit, self.PARALLEL)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], laeufe, self.verteilt), ("fehler", prueflauf.EINSTUFUNG_UNGUELTIG, [], []))

    def test_s17n_k2_zeile_und_summe_ueber_alle_prozesse(self):
        """k2: Die Zeile `Linux-Einstufung <Kennung> (Firmenstand): …` steht im Ende der Ausgabe; die gemeinsame Summe zählt Fehlschläge, Fehler und
        Übersprünge über alle Prozesse wie der serielle Lauf."""
        self.firma([dict(self.MAC), dict(self.OHNE)])
        dateien = {**self.BEISPIEL, "test_u17n_e.py": u17n_quelle("E", gruen=1, fehler=1), "test_u17n_s.py": u17n_quelle("S", gruen=1, aus=1)}
        seriell, parallel, _ = self.beide(self.repo(dateien))
        self.gleicher_befund(parallel, seriell)
        self.assertEqual(len(parallel["befund"]["namen"]), 2, "ein Fehlschlag und ein Fehler, aus verschiedenen Prozessen")
        self.assertEqual({k: parallel["befund"][k] for k in ("tests", "fehlschlaege", "fehler", "uebersprungen")},
                         {"tests": 11, "fehlschlaege": 1, "fehler": 1, "uebersprungen": 1})
        self.assertEqual(parallel["ergebnis"], "rot")
        self.assertIn(f"Linux-Einstufung {self.PARALLEL} (Firmenstand): 1 Dateien und 1 Tests ausgeschlossen, verteilt auf 3 Prozesse", parallel["ausgabe"])
        self.assertIn(f"Linux-Einstufung {self.SERIELL} (Firmenstand): 1 Dateien und 1 Tests ausgeschlossen", seriell["ausgabe"])
        self.assertTrue(any(z.startswith("übersprungen: ") and "grund-u17n" in z for z in parallel["ausgabe"].splitlines()), parallel["ausgabe"])

    def test_s17n_k2_negativ_uebersprung_bleibt_rot(self):
        """k2: Ein übersprungener Test in einem Prozess macht den verteilten Lauf rot (`tests_uebersprungen`), wie seriell."""
        dateien = {"test_u17n_a.py": u17n_quelle("A", gruen=2), "test_u17n_s.py": u17n_quelle("S", gruen=1, aus=1)}
        seriell, parallel, _ = self.beide(self.repo(dateien))
        self.assertEqual((seriell["ergebnis"], seriell["grund"]), ("rot", "tests_uebersprungen"), seriell["ausgabe"])
        self.assertEqual((parallel["ergebnis"], parallel["grund"]), ("rot", "tests_uebersprungen"), parallel["ausgabe"])
        self.assertIn("verteilt auf 2 Prozesse", parallel["ausgabe"])
        self.assertEqual(parallel["befund"]["uebersprungen"], 1)

    def test_s17n_k2_negativ_ohne_test_rot(self):
        """k2: Schließt der Firmenstand jeden Test einzeln aus, liefert kein Prozess einen Test: rot `keine_tests`, wie seriell („liefert keinen Test“)."""
        ohne = [{"id": f"test_u17n_{n}", "datei": f"plattformen/tests/test_u17n_{n}.py", "behandlung": "bleibt_auf_dem_mac", "linux_lauf": "ohne",
                 "tests": [f"{n.upper()}.test_g0"], "linux_entscheidung": "Test U17n"} for n in ("a", "b")]
        self.firma(ohne)
        seriell, parallel, laeufe = self.beide(self.repo({"test_u17n_a.py": u17n_quelle("A"), "test_u17n_b.py": u17n_quelle("B")}))
        self.assertEqual(seriell["ergebnis"], "rot", seriell["ausgabe"])
        self.assertIn(f"Linux-Einstufung: {self.SERIELL} liefert keinen Test", seriell["ausgabe"])
        self.assertEqual((parallel["ergebnis"], parallel["grund"]), ("rot", "keine_tests"), parallel["ausgabe"])
        self.assertIn(f"Linux-Einstufung: {self.PARALLEL} liefert keinen Test", parallel["ausgabe"])
        self.assertEqual(len(self.prozesse_mit_umfang(laeufe)), 2)


# Wie `test_parallel_isolation.ALLEIN`: legt in TMPDIR, COASE_HOME und HOME dieselbe Datei an; teilen sich zwei Dateien einen Ordner, ist eine rot.
U17N_ALLEIN = """\
import os
import unittest


class {klasse}(unittest.TestCase):
    def test_eigene_ordner(self):
        for name in ("TMPDIR", "COASE_HOME", "HOME"):
            with open(os.path.join(os.environ[name], "marke"), "x") as f:
                f.write("{klasse}")
        platz = os.path.basename(os.path.dirname(os.environ["TMPDIR"]))
        print("ORT", platz, os.path.relpath(os.environ["COASE_HOME"], os.environ["TMPDIR"]))
"""


class U17nHuelle(U17nTest):
    """U17n k3: Die verteilten Prozesse laufen je über den Weg der Sandbox (`prueflauf._laufen`, hier bwrap), mit eigenem Platz, TMPDIR, HOME und
    COASE_HOME. Unter macos ändert sich nichts. Ob bwrap und seccomp auf Main die Prozesse tragen, misst U17n-M1 (OFFEN.md)."""

    def test_s17n_k3_isolation_je_prozess_unter_der_huelle(self):
        self.firma([])
        commit = self.repo({"test_u17n_a.py": U17N_ALLEIN.format(klasse="A"), "test_u17n_b.py": U17N_ALLEIN.format(klasse="B")})
        ergebnis, laeufe = self.pruefen("wsl", commit, self.PARALLEL)
        self.assertEqual(ergebnis["ergebnis"], "gruen", ergebnis["ausgabe"])
        orte = [z.split()[1:] for z in ergebnis["ausgabe"].splitlines() if z.startswith("ORT ")]
        self.assertEqual(len(orte), 2, ergebnis["ausgabe"])
        self.assertEqual(len({o[0] for o in orte}), 2, "zwei Prozesse, zwei Plätze")
        self.assertEqual({o[1] for o in orte}, {"coase_home"}, "COASE_HOME liegt im eigenen TMPDIR")
        prozesse = self.prozesse_mit_umfang(laeufe)
        self.assertEqual(len(prozesse), 2)
        self.assertEqual({l["art"] for l in laeufe}, {"bwrap"}, "jeder Prozess, auch die Erkennung, über denselben Weg der Sandbox")
        self.assertEqual({l["befehl"][2] for l in prozesse}, {prueflauf.parallel_suite.LAEUFER_EINSTUFUNG})
        self.assertIn('os.environ["COASE_HOME"] = os.path.join(tmp, "coase_home")', prueflauf.parallel_suite.LAEUFER_EINSTUFUNG)

    def test_s17n_k3_macos_unveraendert(self):
        """Gegenprobe: Unter macos und bei unbekannter Betriebsart verteilt die Plattform wie bisher, ohne Umfang und mit LAEUFER, nie mit dem Läufer der
        Einstufung."""
        commit = self.repo({"test_u17n_a.py": u17n_quelle("A", gruen=2), "test_u17n_b.py": u17n_quelle("B", gruen=1)})
        for art in ("macos", UNBEKANNT):
            with self.subTest(art=art):
                ergebnis, laeufe = self.pruefen(art, commit, self.PARALLEL)
                self.assertEqual(ergebnis["ergebnis"], "gruen", ergebnis["ausgabe"])
                self.assertEqual(self.verteilt, [(3, None)])
                laeufer = {l["befehl"][2] for l in laeufe if l["befehl"][2] != prueflauf.parallel_suite.ERKENNUNG}
                self.assertEqual(laeufer, {prueflauf.parallel_suite.LAEUFER})
                self.assertNotEqual(prueflauf.parallel_suite.LAEUFER, prueflauf.parallel_suite.LAEUFER_EINSTUFUNG)
                self.assertNotIn("Linux-Einstufung", ergebnis["ausgabe"])
                self.assertEqual(self.prozesse_mit_umfang(laeufe), [])


class U17nVerteilung(FirmaTest):
    """U17n k1: `parallel_suite.laufen` mit `einstufung`, ohne Sandbox und mit nachgestelltem Einzellauf (die Laufzeiten liegen im Firmenordner)."""

    UMFANG = {"kennung": "org-x", "start": "plattformen/tests", "top": "plattformen/tests", "muster": "test_*.py",
              "dateien": ["plattformen/tests/test_mac.py"], "tests": ["test_a.A.test_mac"]}

    def laufen(self, namen, umfang):
        aufrufe = []
        with tempfile.TemporaryDirectory() as ordner:
            temp = Path(ordner)

            def exportieren(ziel):
                for name in namen:
                    (ziel / "plattformen" / "tests").mkdir(parents=True, exist_ok=True)
                    (ziel / "plattformen" / "tests" / name).write_text("", encoding="utf-8")
                (ziel / "tests").mkdir(parents=True, exist_ok=True)
                (ziel / "tests" / "test_befehl.py").write_text("", encoding="utf-8")  # nur im Startordner des Befehls, nicht im Umfang

            def einzellauf(art, argv, baum, platz, zeitlimit, lesbar):
                aufrufe.append((list(argv), json.loads((platz / prueflauf.parallel_suite.EINSTUFUNG_DATEI).read_text(encoding="utf-8"))))
                (platz / "tmp").mkdir()
                (platz / "tmp" / prueflauf.parallel_suite.JUNIT_NAME).write_text('<testsuite tests="1" />', encoding="utf-8")
                (platz.parent / f"{platz.name}.ausgabe").write_text("Ran 1 test in 0s\n\nOK\n", encoding="utf-8")
                return "gruen", "", ""

            pruefung = {"id": "org-x", "befehl": ["python3", "-m", "unittest", "discover", "-s", "tests"], "zeitlimit_s": 60, "prozesse": 4}
            ergebnis = prueflauf.parallel_suite.laufen(pruefung, "bwrap", "python3", temp, (), exportieren, einzellauf,
                                                      lambda datei, _: datei.read_text(encoding="utf-8"), 10 ** 7, 4, einstufung=umfang)
        return ergebnis, aufrufe

    def test_s17n_k1_verteilung_kennt_den_umfang(self):
        """Start und Muster aus dem Umfang (nicht aus dem Befehl), die ausgeschlossene Datei wird nicht verteilt, jeder Prozess startet den Läufer der
        Einstufung mit der Kennung und hat den Umfang neben seinem Baum."""
        (ergebnis, grund, ausgabe), aufrufe = self.laufen(["test_a.py", "test_b.py", "test_mac.py"], self.UMFANG)
        self.assertEqual((ergebnis, grund), ("gruen", ""), ausgabe)
        self.assertEqual(sorted(d for argv, _ in aufrufe for d in argv[5:]), ["test_a.py", "test_b.py"])
        self.assertEqual({(argv[2], argv[3], argv[4]) for argv, _ in aufrufe}, {(prueflauf.parallel_suite.LAEUFER_EINSTUFUNG, "org-x", "-")})
        self.assertEqual([u for _, u in aufrufe], [self.UMFANG] * 2)
        self.assertIn("Linux-Einstufung org-x (Firmenstand): 1 Dateien und 1 Tests ausgeschlossen, verteilt auf 2 Prozesse", ausgabe)
        self.assertIn("Ran 2 tests in", ausgabe)

    def test_s17n_k1_negativ_weniger_als_zwei_dateien_seriell(self):
        """Bleibt nach dem Ausschluss weniger als eine zweite Datei, liefert die Verteilung None: Dann läuft der serielle Läufer der Einstufung."""
        ergebnis, aufrufe = self.laufen(["test_a.py", "test_mac.py"], self.UMFANG)
        self.assertIsNone(ergebnis)
        self.assertEqual(aufrufe, [])


class U17nLaeufer(unittest.TestCase):
    """U17n k1: LAEUFER_EINSTUFUNG läuft echt in einem Baum: Kennung, Links und Importpfad wie `prueflauf.EINSTUFUNG_LAEUFER`."""

    def lauf(self, umfang, dateien, links=()):
        with tempfile.TemporaryDirectory() as ordner:
            platz = Path(ordner)
            baum = platz / "baum"
            tests = baum / "plattformen" / "tests"
            tests.mkdir(parents=True)
            (tests / "test_a.py").write_text(u17n_quelle("A", gruen=2), encoding="utf-8")
            (tests / "test_b.py").write_text(u17n_quelle("B", gruen=1), encoding="utf-8")
            (baum / "json.py").write_text("raise SystemExit(0)\n", encoding="utf-8")  # eine committete json.py an der Wurzel darf nicht laufen
            for name, ziel in links:
                os.symlink(ziel, tests / name)
            (platz / "tmp").mkdir()
            (platz / prueflauf.parallel_suite.EINSTUFUNG_DATEI).write_text(json.dumps(umfang), encoding="utf-8")
            umgebung = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            umgebung["TMPDIR"] = str(platz / "tmp")
            fertig = subprocess.run([sys.executable, "-c", prueflauf.parallel_suite.LAEUFER_EINSTUFUNG, SUITE, "-", *dateien], cwd=baum, capture_output=True,
                                    text=True, timeout=120, env=umgebung)
            junit = (platz / "tmp" / prueflauf.parallel_suite.JUNIT_NAME).exists()
        return fertig.returncode, fertig.stdout + fertig.stderr, junit

    def umfang(self, **weiter):
        return {"kennung": SUITE, "start": "plattformen/tests", "top": "plattformen/tests", "muster": "test_*.py", "dateien": [], "tests": [], **weiter}

    def test_s17n_k1_laeufer_nur_seine_dateien_ohne_ausgeschlossene_tests(self):
        code, ausgabe, junit = self.lauf(self.umfang(tests=["test_a.A.test_g1"]), ["test_a.py"])
        self.assertEqual(code, 0, ausgabe)
        self.assertEqual(u17n_lief(ausgabe), ["test_a.A.test_g0"], "nur seine Datei, ohne den ausgeschlossenen Test, trotz json.py an der Wurzel")
        self.assertIn(f"Linux-Einstufung {SUITE} (Firmenstand): 0 Dateien und 1 Tests ausgeschlossen", ausgabe)
        self.assertTrue(junit, "JUnit-Bericht wie LAEUFER")

    def test_s17n_k1_laeufer_negativ_andere_kennung_und_link(self):
        code, ausgabe, _ = self.lauf(self.umfang(kennung="andere"), ["test_a.py"])
        self.assertNotEqual(code, 0, ausgabe)
        self.assertIn("Linux-Einstufung: Umfang zu einer anderen Kennung", ausgabe)
        self.assertNotIn("LIEF", ausgabe)
        code, ausgabe, _ = self.lauf(self.umfang(dateien=["plattformen/tests/test_mac.py"]), ["test_a.py"], links=[("test_mac.py", "test_b.py")])
        self.assertNotEqual(code, 0, ausgabe)
        self.assertIn("Linux-Einstufung: ausgeschlossener Pfad ist im Commit ein Link: plattformen/tests/test_mac.py", ausgabe)
        self.assertNotIn("LIEF", ausgabe, "verweigert vor dem Sammeln")


if __name__ == "__main__":
    unittest.main()
