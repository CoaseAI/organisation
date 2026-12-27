"""Eintrag 054, Teil A: Messlauf. Ein T-UT mit Claim oder der T-PO des Teams lässt die Suiten aus `vor_zustimmung` auf dem HEAD des Arbeitsbaums seiner Story
messen; der Takt führt je Durchgang höchstens einen Suitenlauf aus, ein Zustimmungslauf geht vor. Für `zustimmen` zählt ein Messlauf nur nach S-702 (e).

Team A1 steht für ein Team der Einheit O (wie `test_zustimmung.EchteAbnahme`): Es nennt `organisation` in `produkte`, die Hilfen für Stories arbeiten mit A1.
Die Sandbox ist ersetzt (Mock von `prueflauf.commit_pruefen`), wie in den Tests von Prüflauf und Zustimmung.

S-653: Die Klassen `Anfordern`, `Zeitgrenze`, `CoaseAI`, `Lesen` und `Trennung` stehen in `test_messlauf_anfordern.py`, `NeueFaelle` und
`PruefungenDesCommits` in `test_messlauf_neue_faelle.py`, `ImTakt`, `Arbeiter` und `Warten` in `test_messlauf_takt.py`. Basisklasse und Hilfen bleiben hier."""
import copy
import functools
import json
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, schreibe_json
from test_launcher import LauferTest
from test_zustimmung import GIT_ICH, ZustimmungTest, modell_mit_o

import backlog
import kern
import messlauf
import prueflauf
import takt

DREI = ["unittest", "org-plattform", "org-bootstrap"]
BEFUND = {"tests": 3, "fehlschlaege": 1, "fehler": 1, "uebersprungen": 0, "namen": ["test_a (paket.Klasse.test_a)", "test_b (paket.Klasse.test_b)"]}
ROT = {"ergebnis": "rot", "grund": "exit 1", "ausgabe": "FAIL: test_a (paket.Klasse.test_a)\nRan 3 tests in 0.1s\n\nFAILED (failures=1, errors=1)\n", "dauer_ms": 7,
       "befund": BEFUND}
GRUEN = {"ergebnis": "gruen", "grund": "", "ausgabe": "Ran 3 tests in 0.1s\n\nOK\n", "dauer_ms": 5, "befund": {"tests": 3, "fehlschlaege": 0, "fehler": 0, "uebersprungen": 0, "namen": []}}


def modell_mit_messen():
    m = modell_mit_o()
    next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = ["organisation"]
    m["platforms"]["pruefungen"].append({"id": "org-bootstrap", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "bootstrap/tests"],
                                         "zeitlimit_s": 60, "nur_vor_zustimmung": True})
    m["platforms"]["produkt_pruefungen"][0]["vor_zustimmung"] = list(DREI)
    return m


@functools.lru_cache(maxsize=None)
def _platforms_yaml():
    import yaml
    return yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml").read_text(encoding="utf-8"))


def platforms_daten():
    """model/platforms.yaml des Repos, je Prozess einmal gelesen; jeder Aufruf bekommt eine tiefe Kopie."""
    return copy.deepcopy(_platforms_yaml())


class MessTest(LauferTest, ZustimmungTest):
    def setUp(self):
        super().setUp()
        schreibe_json(kern.modell_pfad(), modell_mit_messen())
        for kennung in kern.modell()["agents"]:
            (kern.agenten_ordner() / f"{kennung}.md").write_text("---\nname: x\n---\n", encoding="utf-8")
        self.budget()
        self.nummer = 100  # `ZustimmungTest.version` legt Stories S-<nummer> direkt an; die Hilfen für Stories zählen über kern.neue_id.

    def eintrag(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone())

    def committen(self, ordner, dateien=None, text="Story"):
        self.schreiben(ordner, dateien or {})
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "--allow-empty", "-m", text)
        return self.git(ordner, "rev-parse", "HEAD")

    def mit_baum(self, agent="a1-autor-1", story=None, inhalt="# Mandat A1, Story\n"):
        story, fence = self.story_gezogen(agent, story)
        with self.als(agent):
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, "organisation"))["ordner"]
        return story, ordner, self.committen(ordner, {"mandates/a1.md": inhalt})

    def anfordern(self, agent, story, pruefung=""):
        with self.als(agent):
            return messlauf.messlauf_anfordern(story, pruefung)

    def offener_lauf(self, story, commit, pruefung="unittest"):
        """Legt einen offenen Messlauf an, auch wenn die Plattform denselben Stand schon gemessen hat (Entdopplung `schon_gemessen`)."""
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT runde, team FROM eintraege WHERE id = ?", (story,)).fetchone()
            kennung = kern.neue_id(db, "ML")
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, auswahl) "
                       "VALUES (?, 'organisation', ?, ?, ?, ?, ?, 'angefordert', 'a1-po', ?, '')",
                       (kennung, story, eintrag["runde"], eintrag["team"], commit, pruefung, kern.jetzt_iso()))
        return kennung

    def laeufe(self):
        return [(z["id"], z["pruefung"], z["zustand"], z["grund"]) for z in self.zeilen("messlaeufe")]

    def setzen(self, kennung, **werte):
        with kern.transaktion() as db:
            db.execute(f"UPDATE messlaeufe SET {', '.join(f'{k} = ?' for k in werte)} WHERE id = ?", (*werte.values(), kennung))

    def zeile(self, kennung):
        return next(z for z in self.zeilen("messlaeufe") if z["id"] == kennung)

    def gestartet(self, art="messlauf"):
        return [(g["gegenstand"], g["status"], g["grund"]) for g in self.ok(takt.einmal())["gestartet"] if g["art"] == art]

    def coaseai_repo(self):
        """A1 nennt coaseAI (Zeile und Prüfungen aus dem Repo-Modell) und das Produkt ist ein leeres Repo. Liefert (Repo, Zeile, Prüfungen je Kennung)."""
        try:
            daten = platforms_daten()
        except ImportError:
            self.skipTest("PyYAML fehlt")
        zeile = next(z for z in daten["produkt_pruefungen"] if z["produkt"] == "coaseAI")
        eintraege = {p["id"]: p for p in daten["pruefungen"]}
        m = modell_mit_messen()
        m["platforms"]["pruefungen"] += [eintraege[pid] for pid in zeile["pruefungen"]]
        m["platforms"]["produkt_pruefungen"].append(zeile)
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = ["coaseAI"]
        schreibe_json(kern.modell_pfad(), m)
        repo = self.home / "produkte" / "coaseAI"  # wie `test_prueflauf.produkt`: ein Produkt mit Zeile im Modell kommt nicht über `produkt anlegen`
        repo.mkdir(parents=True)
        self.git(repo, "init", "--quiet", "-b", "main")
        return repo, zeile, eintraege


PYTEST_GRUEN = ("..x\n"
                "============================= short test summary info ==============================\n"
                "PASSED tests/unit/test_modul.py::test_x\n"
                "PASSED tests/unit/test_modul.py::Gruppe::test_y[1-2]\n"
                "XFAIL tests/unit/test_modul.py::test_z - bekannt\n"
                "2 passed, 1 xfailed, 3 deselected in 0.12s\n")
PYTEST_ROT = ("F.s\n"
              "=================================== FAILURES ===================================\n"
              "___________________________________ test_x ___________________________________\n"
              "PASSED tests/unit/test_falle.py::test_nur_ausgabe\n"
              "=========================== short test summary info ============================\n"
              "PASSED tests/unit/test_modul.py::Gruppe::test_y[1-2]\n"
              "SKIPPED [1] tests/unit/test_modul.py:12: ohne Netz\n"
              "FAILED tests/unit/test_modul.py::test_x - assert 1 == 2\n"
              "1 failed, 1 passed, 1 skipped in 0.20s\n")


class Teilmessung(MessTest):
    """Patch 0.16.3, Teil 2 (OPL-53, Richtung Gruender 2026-11-16: „der messlauf muss entsprechend so bedient werden können, dass nur Teiltest ausgeführt
    werden“): `messlauf_anfordern` mit `auswahl` aus Testdateien oder Testknoten, nur für Suiten mit `python3 -m pytest`. Die Plattform prüft die Auswahl
    deterministisch, misst `python3 -m pytest <auswahl> -q -rA` in derselben Sandbox und legt Zahlen und Testknoten mit Ergebnis ab. Ohne echtes pytest:
    `_laufen` ist durch einen Stub ersetzt, der die Ausgabe von pytest schreibt (wie `test_prueflauf.Befund`); Export, Befehl und Zählung laufen echt."""

    def setUp(self):
        super().setUp()
        repo, _, _ = self.coaseai_repo()
        # Die Testdateien stehen schon im Hauptzweig: So misst diese Klasse die reine Auswahl; neue Testdateien laufen sonst mit (A-k24 Teil 4).
        self.committen(repo, {"README.md": "coaseAI\n", "tests/unit/test_modul.py": "def test_x():\n    assert True\n",
                              "tests/contract/test_vertrag.py": "def test_v():\n    assert True\n"}, "Start")
        self.story, _ = self.story_gezogen("a1-autor-1")
        with self.als("a1-autor-1"):
            self.ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(self.story, self.eintrag(self.story)["fence"], "coaseAI"))["ordner"]
        self.commit = self.committen(self.ordner, {"src/modul.py": "x = 1\n"})

    def teil(self, auswahl, pruefung="", agent="a1-autor-1"):
        with self.als(agent):
            return messlauf.messlauf_anfordern(self.story, pruefung, auswahl)

    def test_auswahl_angefordert_gespeichert_und_sichtbar(self):
        auswahl = ["tests/unit/test_modul.py::test_x", "tests/unit/test_modul.py", "tests/unit/test_modul.py::test_x", "tests/contract/test_vertrag.py"]
        fest = ["tests/contract/test_vertrag.py", "tests/unit/test_modul.py", "tests/unit/test_modul.py::test_x"]  # ohne Doppelte, sortiert
        daten = self.ok(self.teil(auswahl))
        self.assertEqual([(a["pruefung"], a["commit"], a["auswahl"]) for a in daten["angefordert"]],
                         [("coaseai-pytest", self.commit, fest), ("coaseai-pytest-3.14", self.commit, fest)])
        self.assertEqual([json.loads(z["auswahl"]) for z in self.zeilen("messlaeufe")], [fest, fest], "eigenes Feld in messlaeufe")
        self.assertEqual([n["daten"]["auswahl"] for n in self.kette() if n["art"] == "messlauf.angefordert"], [fest, fest])
        with self.als("a1-teamcoach"):
            self.assertEqual([z["auswahl"] for z in self.ok(messlauf.messlaeufe(story=self.story))["messlaeufe"]], [fest, fest])
            self.assertEqual(self.ok(messlauf.messlaeufe(messlauf_id="ML-1"))["messlauf"]["auswahl"], fest)
            self.assertEqual(self.ok(backlog.lesen_voll(self.story))["messlaeufe"][0]["auswahl"], fest)
        self.assertEqual(len(self.zeilen("messlaeufe")), 2, "eine Teilmessung zählt als ein Lauf je Prüfung")

    def test_weigerungen(self):
        """Jeder Verstoß verweigert mit eigenem Code, bevor eine Zeile entsteht."""
        zu_viele = [f"tests/unit/test_modul.py::test_{n}" for n in range(prueflauf.AUSWAHL_MAX + 1)]
        for auswahl, grund in (
                (["src/modul.py"], "auswahl_ausserhalb"),  # außerhalb des Testordners der Suite (tests/)
                (["README.md"], "auswahl_ausserhalb"),
                (["/etc/passwd"], "auswahl_pfad"),
                (["tests/../src/modul.py"], "auswahl_pfad"),
                (["../tests/unit/test_modul.py"], "auswahl_pfad"),
                (["tests/unit/.versteckt.py"], "auswahl_pfad"),
                (["-k", "test_x"], "auswahl_option"),
                (["tests/unit/test_modul.py", "-k test_x"], "auswahl_option"),
                (["--deselect=tests/unit/test_modul.py::test_x"], "auswahl_option"),
                (["-p", "pytest_plugin"], "auswahl_option"),
                (["tests/unit/test_modul.py;rm -rf x"], "auswahl_zeichen"),
                (["tests/unit/test_modul.py $(id)"], "auswahl_zeichen"),
                (["tests/unit/test_modul.py|x"], "auswahl_zeichen"),
                (["@tests/unit/args.txt"], "auswahl_zeichen"),
                (["tests/unit/test_modul.py::test_x[a=b]"], "auswahl_zeichen"),
                (["tests/unit/test_modul.py::a::b::c"], "auswahl_knoten"),
                (["tests/unit/test_modul.py::"], "auswahl_knoten"),
                (["tests/unit/test_modul.py::test.x"], "auswahl_knoten"),
                (zu_viele, "auswahl_zu_viele"),
                (["tests/unit/test_fehlt.py"], "auswahl_datei_fehlt"),
                (["tests/unit/test_fehlt.py::test_x"], "auswahl_datei_fehlt"),
                (["tests/unit"], "auswahl_datei_fehlt"),  # ein Ordner ist keine Datei
                ("tests/unit/test_modul.py", "auswahl_ungueltig"),
                ([""], "auswahl_ungueltig"),
                ([7], "auswahl_ungueltig")):
            with self.subTest(auswahl=auswahl):
                self.nein(self.teil(auswahl), grund)
        self.assertEqual(self.nein(self.teil(zu_viele), "auswahl_zu_viele")["daten"]["hoechstens"], 20)
        self.assertEqual(self.nein(self.teil(["src/modul.py"]), "auswahl_ausserhalb")["daten"]["testordner"], "tests")
        fehlt = self.nein(self.teil(["tests/unit/test_modul.py", "tests/unit/test_fehlt.py"]), "auswahl_datei_fehlt")["daten"]
        self.assertEqual((fehlt["datei"], fehlt["produkt"], fehlt["commit"]), ("tests/unit/test_fehlt.py", "coaseAI", self.commit))
        self.schreiben(self.ordner, {"tests/unit/test_neu.py": "def test_n():\n    pass\n"})  # nicht committet: zählt nicht
        self.nein(self.teil(["tests/unit/test_neu.py"]), "auswahl_datei_fehlt")
        self.assertEqual(self.zeilen("messlaeufe"), [])
        self.assertEqual([n for n in self.kette() if n["art"] == "messlauf.angefordert"], [])

    def test_auswahl_nicht_moeglich_ohne_pytest(self):
        """Eine unittest-Suite ohne die Form `discover` (S-431) hat keine Auswahl, auch nicht für eine einzelne Prüfung."""
        m = modell_mit_messen()
        for pruefung in m["platforms"]["pruefungen"]:
            if pruefung["id"] in DREI:
                pruefung["befehl"] = ["python3", "-m", "unittest", "tests.test_x"]
        schreibe_json(kern.modell_pfad(), m)
        story, _, _ = self.mit_baum("a1-autor-2", story=self.story_bereit(self.eintrag(self.story)["parent"]))
        with self.als("a1-autor-2"):
            for pruefung in ("", "unittest", "org-plattform"):
                with self.subTest(pruefung=pruefung):
                    antwort = self.nein(messlauf.messlauf_anfordern(story, pruefung, ["mandates/a1.md"]), "auswahl_nicht_moeglich")
                    self.assertIn(antwort["daten"]["pruefung"], DREI)
            self.ok(messlauf.messlauf_anfordern(story, "unittest", []))  # leere Auswahl: die ganze Suite wie bisher
        self.assertEqual(self.zeile("ML-1")["auswahl"], "")

    def test_je_commit_pruefung_und_auswahl_ein_ergebnis(self):
        """Eine Teilmessung ersetzt keinen Suitenlauf und umgekehrt; dieselbe Auswahl (in anderer Reihe, mit Doppelten) auf demselben Commit ist schon
        gemessen, eine andere nicht. Je Story und Prüfung bleibt eine offene Anforderung."""
        self.ok(self.anfordern("a1-autor-1", self.story, "coaseai-pytest"))  # ganze Suite
        self.assertEqual(self.nein(self.teil(["tests/unit/test_modul.py"], "coaseai-pytest"), "messlauf_offen")["daten"]["id"], "ML-1")
        self.setzen("ML-1", zustand="gruen")
        self.assertEqual(self.ok(self.teil(["tests/unit/test_modul.py"], "coaseai-pytest"))["angefordert"][0]["id"], "ML-2", "Suite grün: Teil nicht gemessen")
        self.setzen("ML-2", zustand="rot", grund="exit 1")
        doppelt = ["tests/unit/test_modul.py", "tests/unit/test_modul.py"]
        self.assertEqual(self.nein(self.teil(doppelt, "coaseai-pytest"), "schon_gemessen")["daten"]["id"], "ML-2")
        self.assertEqual(self.ok(self.teil(["tests/contract/test_vertrag.py", "tests/unit/test_modul.py"], "coaseai-pytest"))["angefordert"][0]["id"], "ML-3")
        self.setzen("ML-3", zustand="gruen")
        self.nein(self.teil(["tests/unit/test_modul.py", "tests/contract/test_vertrag.py"], "coaseai-pytest"), "schon_gemessen")
        self.nein(self.anfordern("a1-autor-1", self.story, "coaseai-pytest"), "schon_gemessen")  # Suite: ML-1, nicht eine Teilmessung
        daten = self.ok(self.teil(["tests/unit/test_modul.py"]))  # alle: 3.12 schon gemessen, 3.14 nicht
        self.assertEqual([a["pruefung"] for a in daten["angefordert"]], ["coaseai-pytest-3.14"])
        self.assertEqual(daten["uebersprungen"], [{"pruefung": "coaseai-pytest", "produkt": "coaseAI", "grund": "schon_gemessen", "id": "ML-2"}])
        neu = self.committen(self.ordner, {"tests/unit/test_modul.py": "def test_x():\n    assert 1\n"})
        self.setzen("ML-4", zustand="gruen")
        self.assertEqual(self.ok(self.teil(["tests/unit/test_modul.py"], "coaseai-pytest"))["angefordert"][0]["commit"], neu)

    def laufen(self, ausgabe, ergebnis, aufrufe, grund="exit 1"):
        def stub(art, argv, baum, platz, zeitlimit, lesbar=()):
            aufrufe.append({"argv": list(argv), "baum": sorted(str(p.relative_to(baum)) for p in baum.rglob("*.py")), "zeitlimit": zeitlimit, "lesbar": lesbar})
            text = ausgabe(platz) if callable(ausgabe) else ausgabe
            (platz.parent / f"{platz.name}.ausgabe").write_text(text, encoding="utf-8")
            return ergebnis, "" if ergebnis == "gruen" else grund, prueflauf._ausgabe(platz.parent / f"{platz.name}.ausgabe", platz)
        umgebung = self.home / "umgebung"
        return (mock.patch.object(prueflauf, "sandbox_art", return_value="seatbelt"), mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True),
                mock.patch.object(prueflauf.pruefumgebung, "zustand", return_value={"ok": True, "grund": "", "python": "/umgebung/bin/python3"}),
                mock.patch.object(prueflauf.pruefumgebung, "ordner", return_value=umgebung), mock.patch.object(prueflauf, "_laufen", side_effect=stub))

    def test_teilmessung_gruen_im_takt(self):
        auswahl = ["tests/unit/test_modul.py::test_x", "tests/unit/test_modul.py::Gruppe::test_y[1-2]"]
        self.ok(self.teil(auswahl, "coaseai-pytest"))
        aufrufe = []
        a, b, c, d, e = self.laufen(PYTEST_GRUEN, "gruen", aufrufe)
        with a, b, c, d, e:
            self.assertEqual(self.gestartet(), [("messlauf:ML-1", "DECIDED", None)])
        self.assertEqual(aufrufe[0]["argv"], ["/umgebung/bin/python3", "-m", "pytest", *sorted(auswahl), "-q", "-rA"], "Präfix, Auswahl, -q -rA")
        self.assertEqual(aufrufe[0]["zeitlimit"], 600, "Zeitlimit der Suite")
        self.assertEqual(aufrufe[0]["lesbar"], ((self.home / "umgebung").resolve(),), "dieselbe Prüfumgebung, nur lesend")
        self.assertEqual(aufrufe[0]["baum"], ["src/modul.py", "tests/contract/test_vertrag.py", "tests/unit/test_modul.py"], "Export des Commits")
        zeile = self.zeile("ML-1")
        befund = json.loads(zeile["befund"])
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("gruen", ""))
        self.assertEqual({k: befund[k] for k in (*messlauf.ZAHLEN, *messlauf.ZAHLEN_PYTEST)},
                         {"tests": 3, "fehlschlaege": 0, "fehler": 0, "uebersprungen": 0, "bestanden": 2, "xfail": 1, "xpass": 0, "abgewaehlt": 3,
                          "teiltests_bestanden": 0})
        self.assertEqual(befund["knoten"], [{"knoten": "tests/unit/test_modul.py::test_x", "ergebnis": "passed"},
                                            {"knoten": "tests/unit/test_modul.py::Gruppe::test_y[1-2]", "ergebnis": "passed"},
                                            {"knoten": "tests/unit/test_modul.py::test_z", "ergebnis": "xfail"}])
        nachweis = self.letzter("messlauf.ende")["daten"]
        self.assertEqual((nachweis["auswahl"], nachweis["bestanden"], nachweis["xfail"], nachweis["abgewaehlt"]), (sorted(auswahl), 2, 1, 3))
        self.assertNotIn("knoten", nachweis)
        with self.als("a1-autor-1"):
            liste = self.ok(messlauf.messlaeufe(story=self.story))["messlaeufe"][0]
        self.assertNotIn("knoten", liste["befund"], "die Liste zeigt nur Zahlen")
        self.assertEqual(liste["befund"]["xfail"], 1)
        with kern.lesen() as db:
            hinweis = messlauf.hinweis(db, self.story)
        self.assertIn("ML-1 coaseai-pytest (Teilmessung: tests/unit/test_modul.py::Gruppe::test_y[1-2], tests/unit/test_modul.py::test_x)", hinweis)
        self.assertIn("3 Tests, 0 Fehlschläge, 0 Fehler, 0 übersprungen, 2 bestanden, 1 xfail, 0 xpass, 3 abgewaehlt, 0 teiltests_bestanden", hinweis)

    def test_teilmessung_rot_im_takt_mit_namen(self):
        self.ok(self.teil(["tests/unit/test_modul.py"], "coaseai-pytest-3.14", agent="a1-po"))
        aufrufe = []
        a, b, c, d, e = self.laufen(PYTEST_ROT, "rot", aufrufe)
        with a, b, c, d, e:
            self.assertEqual(self.gestartet(), [("messlauf:ML-1", "DECIDED", None)])
        self.assertEqual(aufrufe[0]["argv"][1:], ["-m", "pytest", "tests/unit/test_modul.py", "-q", "-rA"])
        zeile = self.zeile("ML-1")
        befund = json.loads(zeile["befund"])
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("rot", "exit 1"))
        self.assertEqual({k: befund[k] for k in messlauf.ZAHLEN}, {"tests": 3, "fehlschlaege": 1, "fehler": 0, "uebersprungen": 1})
        self.assertEqual(befund["namen"], ["tests/unit/test_modul.py::test_x"])
        self.assertEqual(befund["knoten"], [{"knoten": "tests/unit/test_modul.py::Gruppe::test_y[1-2]", "ergebnis": "passed"},
                                            {"knoten": "tests/unit/test_modul.py:12", "ergebnis": "skipped", "anzahl": 1},
                                            {"knoten": "tests/unit/test_modul.py::test_x", "ergebnis": "failed"}], "nur die Kurzübersicht, nicht die Ausgabe davor")
        text = next(n["inhalt"] for n in self.zeilen("nachrichten") if n["an"] == "a1-po" and n["vorgang"] == self.story)
        self.assertIn("(coaseai-pytest-3.14 (Teilmessung: tests/unit/test_modul.py), Commit", text)
        self.assertIn("rot, exit 1", text)

    def test_unter_tests_von_pytest_9(self):
        """Prüfung zu Teil 2, Befund 1: pytest 9.2 schreibt bei `subTest` `… 2 subtests passed in …` und `SUBFAILED(i=2) <knoten> - …`. Der Messlauf hat
        trotzdem Zahlen, und der rote Unter-Test steht in den Namen (wörtliche Ausgabe aus `test_prueflauf.PYTEST_9_SUBTEST_UNITTEST`)."""
        from test_prueflauf import PYTEST_9_SUBTEST_UNITTEST
        self.ok(self.teil(["tests/unit/test_modul.py"], "coaseai-pytest"))
        a, b, c, d, e = self.laufen(PYTEST_9_SUBTEST_UNITTEST, "rot", [])
        with a, b, c, d, e:
            self.gestartet()
        befund = json.loads(self.zeile("ML-1")["befund"])
        self.assertEqual({k: befund[k] for k in (*messlauf.ZAHLEN, *messlauf.ZAHLEN_PYTEST)},
                         {"tests": 5, "fehlschlaege": 1, "fehler": 0, "uebersprungen": 1, "bestanden": 3, "xfail": 0, "xpass": 0, "abgewaehlt": 0,
                          "teiltests_bestanden": 5})
        self.assertEqual(befund["namen"], ["tests/unit/test_ut.py::T::test_s"])
        self.assertEqual(self.letzter("messlauf.ende")["daten"]["teiltests_bestanden"], 5)

    def test_nichts_gesammelt_und_knoten_fehlt(self):
        """Prüfung zu Teil 2, Befund 12: Exit 5 (`no tests ran`) und Exit 4 (Knoten nicht gefunden) enden über `ausfuehren` als `rot` mit dem Exit, alle
        Zahlen 0 (Ausgabe von pytest 9.2)."""
        for nummer, (ausgabe, grund) in enumerate((("\nno tests ran in 0.00s\n", "exit 5"),
                                                    (lambda platz: f"ERROR: not found: {platz}/baum/tests/unit/test_modul.py::test_nope\n"
                                                                   "(no match in any of [<Module test_modul.py>])\n\n\nno tests ran in 0.00s\n", "exit 4")), 1):
            with self.subTest(grund=grund):
                self.ok(self.teil(["tests/unit/test_modul.py::test_nope" if nummer == 2 else "tests/unit/test_modul.py"], "coaseai-pytest"))
                a, b, c, d, e = self.laufen(ausgabe, "rot", [], grund)
                with a, b, c, d, e:
                    self.gestartet()
                zeile = self.zeile(f"ML-{nummer}")
                befund = json.loads(zeile["befund"])
                self.assertEqual((zeile["zustand"], zeile["grund"]), ("rot", grund))
                self.assertEqual({k: befund[k] for k in (*messlauf.ZAHLEN, *messlauf.ZAHLEN_PYTEST)}, dict.fromkeys((*messlauf.ZAHLEN, *messlauf.ZAHLEN_PYTEST), 0))
                self.assertEqual((befund["namen"], befund["knoten"]), ([], []))

    def test_suitenlauf_pytest_bekommt_zahlen(self):
        """Ohne Auswahl läuft der Befehl der Suite unverändert; die Summe von pytest wird jetzt auch dort gezählt (OFFEN.md m0163-1)."""
        self.ok(self.anfordern("a1-autor-1", self.story, "coaseai-pytest"))
        aufrufe = []
        a, b, c, d, e = self.laufen(PYTEST_GRUEN, "gruen", aufrufe)
        with a, b, c, d, e:
            self.gestartet()
        # S-849: auch der volle Lauf auf Anforderung des Agenten hält die echte JUnit-XML fest
        self.assertEqual(aufrufe[0]["argv"][:5], ["/umgebung/bin/python3", "-m", "pytest", "tests/unit", "-q"])
        self.assertEqual(aufrufe[0]["argv"][5], "--junitxml")
        befund = json.loads(self.zeile("ML-1")["befund"])
        self.assertEqual((befund["tests"], befund["xfail"], befund["abgewaehlt"]), (3, 1, 3))
        self.assertNotIn("auswahl", self.letzter("messlauf.ende")["daten"])

    def test_verdorbene_auswahl_wird_kein_suitenlauf(self):
        """Fail-closed: Ist die gespeicherte Auswahl keine Liste, läuft nicht die ganze Suite, sondern `commit_pruefen` verweigert sie ohne Lauf."""
        self.ok(self.teil(["tests/unit/test_modul.py"], "coaseai-pytest"))
        self.setzen("ML-1", auswahl="tests/unit/test_modul.py -k x")
        aufrufe = []
        a, b, c, d, e = self.laufen(PYTEST_GRUEN, "gruen", aufrufe)
        with a, b, c, d, e:
            self.gestartet()
        self.assertEqual(aufrufe, [])
        self.assertEqual((self.zeile("ML-1")["zustand"], self.zeile("ML-1")["grund"]), ("fehler", "auswahl_zeichen"))


class TeilmessungOhneGit(FirmaTest):
    """S-680: aus `Teilmessung`, der Rumpf unverändert."""

    def test_werkzeug_nennt_auswahl(self):
        werkzeug = messlauf.messlauf_anfordern.werkzeug
        self.assertEqual(werkzeug["inputSchema"]["properties"]["auswahl"], {"type": "array"})
        self.assertNotIn("auswahl", werkzeug["inputSchema"]["required"])
        for text in ("auswahl", "python3 -m pytest <auswahl> -q -rA", "kein -k", "kein --deselect", "höchstens 20", "Ergebnis-Meldungen", "bestanden"):
            self.assertIn(text, werkzeug["description"])
        self.assertIn("teiltests_bestanden", messlauf.messlaeufe.werkzeug["description"])
        import profile
        regeln = " ".join(profile.PROFILE["umsetzung_code"]["regeln"])
        for text in ("`messlauf_anfordern` und `auswahl`", "ohne Außenschritt", "Abnahme zählt weiter der Prüflauf", "kein Tor", "mit Kennung und Commit",
                     "älteren Commit"):
            self.assertIn(text, regeln)
        self.assertIn("mit `auswahl`", profile.PLATTFORM_WANN["backlog"])


def sammeln_wie_pytest(argv, baum):
    """Stub für `--collect-only --verbosity=-1` (Patch 0.16.5), Form wie pytest 9.2 (`test_prueflauf.PYTEST_9_SAMMELN`): ein Ordner sammelt `test_*.py`,
    eine genannte Datei jeden Namen. Knoten: `def test_*` oben und in `class`. Eine Datei mit `KAPUTT` ist nicht sammelbar: mit
    `--continue-on-collection-errors` Exit 1 und `ERROR <datei>` (Form wie `test_prueflauf.PYTEST_9_SAMMELN_WEITER`), sonst Exit 2. Eine Datei mit `ABBRUCH`
    bricht das Sammeln ab wie ein Fehler in `conftest.py` (Exit 4, ohne Summe)."""
    rest = argv[argv.index("pytest") + 1:argv.index("--collect-only")]
    pfade = [a for i, a in enumerate(rest) if not a.startswith("-") and (i == 0 or rest[i - 1] != "-m")]
    dateien = []
    for pfad in pfade:
        ziel = baum / pfad
        dateien += sorted(str(d.relative_to(baum)) for d in ziel.rglob("test_*.py")) if ziel.is_dir() else [pfad]
    knoten, kaputt = [], []
    for datei in dateien:
        klasse = None
        text = (baum / datei).read_text(encoding="utf-8")
        if "ABBRUCH" in text:
            return "ImportError while loading conftest '<baum>/tests/unit/conftest.py'.\n", "rot", "exit 4"
        if "KAPUTT" in text:
            kaputt.append(datei)
            continue
        for zeile in text.splitlines():
            if zeile.startswith("class "):
                klasse = zeile[6:].split("(")[0].split(":")[0]
            elif zeile.startswith("def test_"):
                klasse = None
                knoten.append(f"{datei}::{zeile[4:].split('(')[0]}")
            elif zeile.startswith("    def test_") and klasse:
                knoten.append(f"{datei}::{klasse}::{zeile[8:].split('(')[0]}")
    if kaputt and "--continue-on-collection-errors" in argv:
        return ("\n".join(knoten) + "\n\n==================================== ERRORS ====================================\n"
                + "".join(f"__________________ ERROR collecting {k} __________________\nE   SyntaxError: invalid syntax\n" for k in kaputt)
                + "=========================== short test summary info ============================\n"
                + "".join(f"ERROR {k}\n" for k in kaputt)
                + f"{len(knoten) or 'no'} test{'s' if len(knoten) != 1 else ''} collected, {len(kaputt)} error{'s' if len(kaputt) > 1 else ''} in 0.15s\n"), \
            "rot", "exit 1"
    if kaputt:
        return ("\n".join(knoten) + "\n\n==================================== ERRORS ====================================\n"
                f"__________________ ERROR collecting {kaputt[0]} __________________\nE   SyntaxError: invalid syntax\n"
                "=========================== short test summary info ============================\n"
                f"ERROR {kaputt[0]}\n!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!\n"
                f"{len(knoten)} tests collected, 1 error in 0.15s\n"), "rot", "exit 2"
    if not knoten:
        return "\nno tests collected in 0.00s\n", "rot", "exit 5"
    return "\n".join(knoten) + f"\n\n{len(knoten)} test{'s' if len(knoten) > 1 else ''} collected in 0.01s\n", "gruen", ""


PLAN_VOR = ["org-modell", "org-plattform", "org-plattform-pytest"]
PLAN_KARTE = {
    "bereiche": [{"id": "alpha", "module": ["plattformen/alpha.py"], "tests": ["plattformen/tests/test_alpha.py"]},
                 {"id": "beta", "module": ["plattformen/beta.py"], "tests": ["plattformen/tests/test_beta.py"]}],
    "querschnitt": {"linter": ["operator/uebergabe/linter/test_lint.py"], "statisch": ["plattformen/tests/test_statisch.py"]},
}
PLAN_DATEIEN = {"plattformen/alpha.py": "x = 1\n", "plattformen/beta.py": "x = 1\n", "plattformen/tests/test_alpha.py": "x = 1\n",
                "plattformen/tests/test_beta.py": "x = 1\n", "plattformen/tests/test_statisch.py": "x = 1\n", "plattformen/tests/test_kriterium.py": "x = 1\n",
                "operator/uebergabe/linter/test_lint.py": "x = 1\n"}
PLAN_AUSWAHL = ["plattformen/tests/test_alpha.py", "plattformen/tests/test_statisch.py"]


def modell_mit_messplan():
    m = modell_mit_messen()
    m["platforms"]["pruefungen"] = [p for p in m["platforms"]["pruefungen"] if p["id"] != "org-plattform"] + [
        {"id": "org-modell", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "operator/uebergabe/linter", "-p", "test_*.py"],
         "zeitlimit_s": 60, "nur_vor_zustimmung": True},
        {"id": "org-plattform", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "plattformen/tests", "-p", "test_*.py"],
         "zeitlimit_s": 60, "nur_vor_zustimmung": True},
        {"id": "org-plattform-pytest", "art": "test", "befehl": ["python3", "-m", "pytest", "plattformen/tests", "-q"], "zeitlimit_s": 60, "nur_vor_zustimmung": True}]
    m["platforms"]["produkt_pruefungen"][0]["vor_zustimmung"] = list(PLAN_VOR)
    return m


PLAN_VOLL = [(pid, []) for pid in PLAN_VOR]


class Messplan(MessTest):
    """S-429 (Z-38 A-k24 Teil 3, T-97): Die Plattform leitet den Messplan aus Testkarte und Kriterien ab, stößt ihn beim fertigen Bericht selbst an und nimmt
    den Bericht erst an, wenn er am Commit grün ist.
    S-652 (gestuft messen): Der Messplan ist die Auswahl, die ein Messlauf vor dem fertigen Bericht misst (`messlauf_anfordern`); der fertige Bericht verlangt
    die volle grüne Messung jeder Pflicht-Suite am Commit (PLAN_VOLL). Die Erwartungen an den Inhalt der Auswahl stehen deshalb am Messlauf vor dem Bericht,
    die Erwartungen an das Tor an der Vollmessung. Den Weg bis zur Annahme ohne neue Abgabe prüft `test_messen_gestuft.py`."""

    def setUp(self):
        super().setUp()
        schreibe_json(kern.modell_pfad(), modell_mit_messplan())

    def mit_karte(self, aenderung=None, karte=PLAN_KARTE):
        """Hauptzweig mit Testkarte (JSON ist YAML) und Testdateien, darauf eine Story, die `aenderung` committet."""
        self.committen(self.repo, {**PLAN_DATEIEN, **({} if karte is None else {"model/testkarte.yaml": json.dumps(karte)})}, "Basis")
        story, fence = self.story_gezogen("a1-autor-1")
        with self.als("a1-autor-1"):
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, "organisation"))["ordner"]
        return story, ordner, self.committen(ordner, aenderung or {"plattformen/alpha.py": "x = 2\n"})

    def berichten(self, story):
        with self.als("a1-autor-1"):
            return backlog.bericht_abgeben(story, self.eintrag(story)["fence"], "fertig", ["commit"])

    def plan(self):
        return [(z["pruefung"], messlauf._auswahl_lesen(z)) for z in self.zeilen("messlaeufe")]

    def alle_setzen(self, zustand, grund=""):
        for zeile in self.zeilen("messlaeufe"):
            if zeile["zustand"] == "angefordert":
                self.setzen(zeile["id"], zustand=zustand, grund=grund)

    def test_bericht_stoesst_den_messplan_an_und_geht_erst_nach_gruen(self):
        story, _, commit = self.mit_karte()
        self.ok(self.anfordern("a1-autor-1", story))  # S-652: vor dem Bericht die Auswahl
        self.assertEqual(self.plan(), [("org-modell", []), ("org-plattform-pytest", PLAN_AUSWAHL)])
        self.alle_setzen("gruen")
        daten = self.nein(self.berichten(story), "messplan_offen")["daten"]  # S-652: die grüne Teilmessung von pytest ersetzt die volle Messung nicht
        self.assertEqual(self.plan()[2:], [("org-plattform", []), ("org-plattform-pytest", [])])
        self.assertEqual([x["commit"] for x in daten["laeufe"]], [commit, commit])
        self.assertEqual({z["angefordert_von"] for z in self.zeilen("messlaeufe")}, {"a1-autor-1"})
        self.assertEqual([n["daten"].get("messplan") for n in self.kette() if n["art"] == "messlauf.angefordert"], [None, None, True, True])
        self.assertEqual((self.eintrag(story)["bericht_fertig"], self.zeilen("berichte")), (0, []))
        self.nein(self.berichten(story), "messlauf_offen")
        self.alle_setzen("gruen")
        self.ok(self.berichten(story))
        self.assertEqual(self.eintrag(story)["bericht_fertig"], 1)
        self.assertEqual(len(self.zeilen("messlaeufe")), 4)

    def test_bericht_ohne_messlauf_davor_fordert_jede_pflicht_suite_voll_an(self):
        """S-652: Ohne Messlauf davor stößt der Bericht die Vollmessung aller Pflicht-Suiten an."""
        story, _, commit = self.mit_karte()
        daten = self.nein(self.berichten(story), "messplan_offen")["daten"]
        self.assertEqual(self.plan(), PLAN_VOLL)
        self.assertEqual([x["commit"] for x in daten["laeufe"]], [commit] * 3)
        self.assertEqual([n["daten"].get("messplan") for n in self.kette() if n["art"] == "messlauf.angefordert"], [True] * 3)
        self.assertEqual((self.eintrag(story)["bericht_fertig"], self.zeilen("berichte")), (0, []))
        self.alle_setzen("gruen")
        self.ok(self.berichten(story))
        self.assertEqual((self.eintrag(story)["bericht_fertig"], len(self.zeilen("messlaeufe"))), (1, 3))

    def test_roter_messplan_haelt_die_story_beim_t_ut(self):
        """Negativtest: Ein roter Lauf verweigert den fertigen Bericht, keine Prüfung wird geweckt, und derselbe Commit wird nicht neu angefordert."""
        story, _, _ = self.mit_karte()
        self.nein(self.berichten(story), "messplan_offen")
        self.setzen("ML-1", zustand="rot", grund="exit 1")  # S-824: org-modell steht in der Auswahl der Story (Messplan), org-plattform nicht
        self.setzen("ML-2", zustand="gruen")
        self.setzen("ML-3", zustand="gruen")  # S-652: drei volle Läufe statt zwei
        daten = self.nein(self.berichten(story), "messplan_rot")["daten"]
        self.assertEqual([(x["id"], x["zustand"]) for x in daten["laeufe"]], [("ML-1", "rot")])
        self.assertEqual((len(self.zeilen("messlaeufe")), self.zeilen("berichte")), (3, []))
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["bericht_fertig"], eintrag["claim_agent"], eintrag["runde"]), (0, "a1-autor-1", 1))

    def test_infrastruktur_ist_kein_ergebnis(self):
        story, _, _ = self.mit_karte()
        self.nein(self.berichten(story), "messplan_offen")
        self.alle_setzen("fehler", "lauf_abgebrochen")
        self.nein(self.berichten(story), "messplan_offen")
        self.assertEqual(len(self.zeilen("messlaeufe")), 6)  # S-652: je Anstoß drei volle Läufe

    def test_neuer_commit_braucht_einen_neuen_messplan(self):
        story, ordner, _ = self.mit_karte()
        self.nein(self.berichten(story), "messplan_offen")
        self.alle_setzen("gruen")
        neu = self.committen(ordner, {"plattformen/beta.py": "x = 2\n"})
        daten = self.nein(self.berichten(story), "messplan_offen")["daten"]
        self.assertEqual({x["commit"] for x in daten["laeufe"]}, {neu})
        self.assertEqual(self.plan()[-3:], PLAN_VOLL)  # S-652: am neuen Commit wieder jede Pflicht-Suite voll
        # Die Auswahl am neuen Commit (S-652: der Messplan des Messlaufs vor dem Bericht) nennt jetzt auch die Tests zu beta.py.
        auswahl = messlauf.messplan(story, prueflauf.koepfe(story), kern.modell())
        self.assertEqual({lauf[1] for lauf in auswahl}, {neu})
        self.assertEqual(auswahl[-1][2:], ("org-plattform-pytest", sorted(PLAN_AUSWAHL + ["plattformen/tests/test_beta.py"])))

    def test_geaenderte_und_im_kriterium_genannte_testdateien_und_ganze_suite(self):
        story, _, _ = self.mit_karte({"plattformen/tests/test_beta.py": "x = 2\n"})
        with kern.transaktion() as db:
            db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, pruefung, gesetzt_von, ts) "
                       "VALUES (?, 'k9', 1, 'plattformen/tests/test_kriterium.py ist grün.', 'urteil', '', 'a1-po', ?)", (story, kern.jetzt_iso()))
        self.ok(self.anfordern("a1-autor-1", story))  # S-652: die Auswahl misst der Messlauf vor dem Bericht
        self.assertEqual(self.plan(), [("org-modell", []), ("org-plattform-pytest", ["plattformen/tests/test_beta.py", "plattformen/tests/test_kriterium.py",
                                                                                    "plattformen/tests/test_statisch.py"])])
        self.alle_setzen("gruen")
        self.nein(self.berichten(story), "messplan_offen")
        self.assertEqual(self.plan()[2:], [("org-plattform", []), ("org-plattform-pytest", [])])

    def test_abdeckung_je_suite_laeuft_nicht_als_teilmessung(self):
        """Die suitenweiten Prüfungen fallen aus der Teilmessung (ML-619), die übrigen Dateien und Knoten bleiben."""
        bekannt = prueflauf.pruefungen(kern.modell())
        dateien = {"plattformen/tests/test_statisch.py", *messlauf.PLAN_SUITENWEIT}
        (lauf,) = messlauf.plan_laeufe("organisation", "a" * 40, dateien, set(), PLAN_VOR, bekannt)
        self.assertEqual(lauf[2:], ("org-plattform-pytest", ["plattformen/tests/test_jz_abdeckung.py::Zuordnung", "plattformen/tests/test_statisch.py"]))

    def test_suitenweit_nennt_genau_die_dateien_mit_vergleich_je_suite(self):
        """Negativtest gegen den echten Baum: Eine neue Datei mit Abdeckung je Suite ohne Eintrag in PLAN_SUITENWEIT macht rot, ein fehlender Knoten auch."""
        wurzel = Path(__file__).resolve().parents[2]
        aufruf = "ab.fehlende(" + '"org-plattform'  # zusammengesetzt, damit diese Datei sich nicht selbst trifft
        mit = {f"plattformen/tests/{p.name}" for p in (wurzel / "plattformen/tests").glob("test_*.py") if aufruf in p.read_text(encoding="utf-8")}
        self.assertEqual(mit, set(messlauf.PLAN_SUITENWEIT))
        for knoten in (k for liste in messlauf.PLAN_SUITENWEIT.values() for k in liste):
            datei, klasse = knoten.split("::")
            self.assertIn(f"\nclass {klasse}(", (wurzel / datei).read_text(encoding="utf-8"))
        self.assertEqual([d for d in messlauf.PLAN_ABDECKUNG_DATEN if not (wurzel / d).is_file()], [])

    def test_geaenderte_abdeckungsdaten_ziehen_die_ganze_suite(self):
        self.committen(self.repo, {**PLAN_DATEIEN, **{d: "x = 1\n" for d in messlauf.PLAN_SUITENWEIT}, "model/testkarte.yaml": json.dumps(PLAN_KARTE)}, "Basis")
        story, fence = self.story_gezogen("a1-autor-1")
        with self.als("a1-autor-1"):
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, "organisation"))["ordner"]
        self.committen(ordner, {"plattformen/tests/abdeckung_zuordnung.json": "{}\n"})
        self.ok(self.anfordern("a1-autor-1", story))  # S-652: am Messlauf vor dem Bericht; der Bericht verlangt die ganze Suite ohnehin
        self.assertIn(("org-plattform", []), self.plan())
        self.alle_setzen("gruen")
        self.nein(self.berichten(story), "messplan_offen")
        self.assertEqual(self.plan()[-1], ("org-plattform-pytest", []))

    def test_die_story_verkleinert_den_plan_nicht_ueber_die_karte(self):
        """Negativtest: Löscht die Story die Testkarte oder nimmt sie den Bereich heraus, gilt die Karte des Hauptzweigs weiter."""
        for karte in (None, json.dumps({**PLAN_KARTE, "bereiche": [PLAN_KARTE["bereiche"][1]]})):
            with self.subTest(geloescht=karte is None):
                baum = {"model/testkarte.yaml": karte, "plattformen/alpha.py": "x = 3\n"}
                if not self.zeilen("messlaeufe"):
                    story, ordner, _ = self.mit_karte(baum)
                else:
                    self.alle_setzen("gruen")
                    self.committen(ordner, {**baum, "plattformen/alpha.py": "x = 4\n"})
                self.ok(self.anfordern("a1-autor-1", story))  # S-652: die Auswahl misst der Messlauf vor dem Bericht
                self.assertEqual(self.plan()[-1], ("org-plattform-pytest", PLAN_AUSWAHL))
                self.alle_setzen("gruen")
                self.nein(self.berichten(story), "messplan_offen")  # und auch der Bericht folgt der Karte des Hauptzweigs: Es gibt das Tor weiter
                self.assertEqual(self.plan()[-2:], [("org-plattform", []), ("org-plattform-pytest", [])])

    def test_unlesbare_karte_verweigert(self):
        """Negativtest: fail-closed, ohne Lauf und ohne Bericht."""
        story, _, _ = self.mit_karte(karte={"bereiche": []})
        self.assertEqual(self.nein(self.berichten(story), "messplan_unlesbar")["daten"]["ursache"], "testkarte_form")
        self.assertEqual((self.zeilen("messlaeufe"), self.zeilen("berichte")), ([], []))

    def test_ohne_testkarte_kein_messplan(self):
        """Ohne Testkarte gibt es keinen Messplan, also keine Auswahl. Nacharbeit zu S-652 (blinde Prüfung): Das Tor beim fertigen Bericht hängt nicht an
        der Testkarte; der Bericht verlangt auch hier die volle grüne Messung jeder Pflicht-Suite am Commit. Vorher nahm die Plattform ihn ohne Messung an."""
        story, _, commit = self.mit_karte(karte=None)
        self.assertEqual(messlauf.messplan(story, prueflauf.koepfe(story), kern.modell()), [])
        daten = self.nein(self.berichten(story), "messplan_offen")["daten"]
        self.assertEqual((self.plan(), [x["commit"] for x in daten["laeufe"]], daten["vorgemerkt"]), (PLAN_VOLL, [commit] * len(PLAN_VOLL), True))
        self.assertEqual((self.eintrag(story)["bericht_fertig"], self.zeilen("berichte")), (0, []))
        self.alle_setzen("gruen")
        self.ok(self.berichten(story))
        self.assertEqual((self.eintrag(story)["bericht_fertig"], len(self.zeilen("messlaeufe"))), (1, len(PLAN_VOLL)))

    def test_bloecke_und_datei_ohne_suite(self):
        bekannt = prueflauf.pruefungen(kern.modell())
        dateien = {f"plattformen/tests/test_n{i:02d}.py" for i in range(prueflauf.AUSWAHL_MAX + 1)}
        laeufe = messlauf.plan_laeufe("organisation", "a" * 40, dateien, set(), PLAN_VOR, bekannt)
        self.assertEqual([(pid, len(auswahl)) for _, _, pid, auswahl in laeufe], [("org-plattform-pytest", prueflauf.AUSWAHL_MAX), ("org-plattform-pytest", 1)])
        ganz = messlauf.plan_laeufe("organisation", "a" * 40, dateien, {"org-plattform-pytest"}, PLAN_VOR, bekannt)
        self.assertEqual([(pid, auswahl) for _, _, pid, auswahl in ganz], [("org-plattform-pytest", [])])
        with self.assertRaises(kern.Verweigert):
            messlauf.plan_laeufe("organisation", "a" * 40, {"anderswo/test_x.py"}, set(), PLAN_VOR, bekannt)


ORG_SUITEN = ["org-modell", "org-plattform", "org-plattform-2", "org-bootstrap"]
ORG_PYTEST = "org-plattform-pytest"
ORG_AUSWAHL = ["plattformen/tests/test_org_pytest_auswahl.py"]


def echte_daten(name):
    """Eine Datei aus model/ des gemessenen Stands. Ohne PyYAML ist der Test rot, nicht übersprungen."""
    import yaml
    from hilfe import PLATTFORMEN_ORDNER
    return yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / name).read_text(encoding="utf-8"))


def echte_organisation():
    daten = echte_daten("platforms.yaml")
    return daten, next(z for z in daten["produkt_pruefungen"] if z["produkt"] == "organisation")


def modell_mit_echten_suiten():
    """`modell_mit_messen` mit den Suiten von organisation aus model/platforms.yaml: ihre Definitionen, vor_zustimmung und messlauf_nur_mit_auswahl. Die
    Pflichtprüfung je Story bleibt die der Testfirma."""
    daten, zeile = echte_organisation()
    m = modell_mit_messen()
    namen = {*zeile["vor_zustimmung"], *zeile["messlauf_nur_mit_auswahl"]}
    m["platforms"]["pruefungen"] = ([p for p in m["platforms"]["pruefungen"] if p["id"] not in namen]
                                    + [p for p in daten["pruefungen"] if p["id"] in namen])
    m["platforms"]["produkt_pruefungen"][0].update({k: zeile[k] for k in ("vor_zustimmung", "messlauf_nur_mit_auswahl")})
    return m


class PytestNurMitAuswahlDaten(FirmaTest):
    """S-680: aus `PytestNurMitAuswahl`, die Rümpfe unverändert. Beide lesen nur die Daten des Stands."""

    def test_daten(self):
        daten, zeile = echte_organisation()
        basis = echte_daten("testkarte.yaml")["testbasis"]
        self.assertEqual(zeile["vor_zustimmung"], ORG_SUITEN)
        self.assertEqual(basis["vor_zustimmung"], ORG_SUITEN)
        self.assertEqual(sorted(basis["befehle"]), sorted(ORG_SUITEN))
        self.assertEqual([p for p in daten["pruefungen"] if p["id"] == ORG_PYTEST],
                         [{"id": ORG_PYTEST, "art": "test", "befehl": ["python3", "-m", "pytest", "plattformen/tests", "-q"], "zeitlimit_s": 3600,
                           "umgebung": "pruefumgebung", "nur_vor_zustimmung": True}])
        self.assertEqual(prueflauf.messlauf_nur_mit_auswahl({"platforms": daten}), {"organisation": [ORG_PYTEST]})  # S-1437: mdoffice-pytest ist Pflicht-Suite

    def test_messplan_ueber_alle_testdateien_des_repos_ohne_pytest(self):
        """Mit den echten Dateien und der echten Testkarte hat jede verlangte Testdatei eine Suite: kein `datei_ohne_suite` ohne die pytest-Suite."""
        from hilfe import PLATTFORMEN_ORDNER
        wurzel = PLATTFORMEN_ORDNER.parent
        dateien = {str(p.relative_to(wurzel)) for ordner in ("plattformen", "operator", "bootstrap") for p in (wurzel / ordner).rglob("test_*.py")}
        karte = echte_daten("testkarte.yaml")
        muster = messlauf.karte_auswahl(karte, [m.replace("*", "x") for bereich in karte["bereiche"] for m in bereich["module"]])
        gewaehlt = {d for d in dateien if any(messlauf._trifft(d, x) for x in muster)}
        daten, zeile = echte_organisation()
        laeufe = messlauf.plan_laeufe("organisation", "a" * 40, gewaehlt, set(), zeile["vor_zustimmung"], prueflauf.pruefungen({"platforms": daten}))
        self.assertTrue(laeufe)
        self.assertLessEqual({(pid, tuple(auswahl)) for _, _, pid, auswahl in laeufe}, {(pid, ()) for pid in ORG_SUITEN})


class PytestNurMitAuswahl(MessTest):
    """S-676 (S-653a): org-plattform-pytest ist keine Pflicht-Suite mehr, ein Messlauf mit Auswahl bleibt möglich. Die Daten sind die des Stands, der
    Prozessstart ist ersetzt."""

    def setUp(self):
        super().setUp()
        schreibe_json(kern.modell_pfad(), modell_mit_echten_suiten())

    def story_mit_testdatei(self):
        """Die Testdatei liegt schon auf dem Hauptzweig, die Story ändert nur ein Mandat: Es gibt keine neuen Testfälle."""
        self.committen(self.repo, {ORG_AUSWAHL[0]: "def test_x():\n    pass\n"}, "Basis")
        return self.mit_baum()[0]

    def teil(self, story, pruefung, auswahl, agent="a1-autor-1"):
        with self.als(agent):
            return messlauf.messlauf_anfordern(story, pruefung, auswahl)

    def test_messplan_des_berichts_ohne_pytest(self):
        story, _, _ = Messplan.mit_karte(self)
        daten = self.nein(Messplan.berichten(self, story), "messplan_offen")["daten"]
        erwartet = [(pid, []) for pid in ORG_SUITEN]  # S-652: der Bericht verlangt jede Pflicht-Suite voll, auch org-bootstrap; pytest bleibt draußen
        self.assertEqual(Messplan.plan(self), erwartet)
        self.assertEqual(len(daten["laeufe"]), len(erwartet))
        Messplan.alle_setzen(self, "gruen")
        self.ok(Messplan.berichten(self, story))
        self.assertEqual(Messplan.plan(self), erwartet, "der Bericht fordert nichts nach")

    def test_zustimmen_verlangt_vier_suiten_ohne_pytest(self):
        commit = self.version({"mandates/a1.md": "# neu\n"}, tests=None)
        daten = self.nein(self.zustimmen(commit), "tests_ausstehend")["daten"]
        self.assertEqual(daten["pruefungen"], ORG_SUITEN)
        self.assertEqual([z["pruefung"] for z in self.zeilen("zustimmungslaeufe")], ORG_SUITEN)
        self.suiten(commit, "gruen", ORG_SUITEN)
        self.assertEqual(self.ok(self.zustimmen(commit))["ergebnis"], "zugestimmt")
        self.assertNotIn(ORG_PYTEST, [z["pruefung"] for z in self.zeilen("zustimmungslaeufe")])

    def test_zustimmen_verweigert_wenn_eine_der_vier_fehlt_oder_rot_ist(self):
        for fehlt in ORG_SUITEN:
            with self.subTest(suite=fehlt):
                commit = self.version({"mandates/a1.md": f"# ohne {fehlt}\n"}, tests=None)
                self.suiten(commit, "gruen", [s for s in ORG_SUITEN if s != fehlt])
                self.assertEqual(self.nein(self.zustimmen(commit), "tests_ausstehend")["daten"]["pruefungen"], [fehlt])
                self.suiten(commit, "rot", [fehlt], grund="exit 1")
                self.assertEqual(self.nein(self.zustimmen(commit), "tests_rot")["daten"]["pruefungen"], [fehlt])
        self.assertEqual(self.zeilen("zustimmungen"), [])

    def test_messlauf_ohne_pruefung_und_auswahl_ohne_pytest(self):
        story = self.story_mit_testdatei()
        daten = self.ok(self.anfordern("a1-autor-1", story))
        self.assertEqual([a["pruefung"] for a in daten["angefordert"]], ORG_SUITEN)
        self.assertEqual([z["pruefung"] for z in self.zeilen("messlaeufe")], ORG_SUITEN)

    def test_messlauf_mit_auswahl_misst_pytest_in_der_pruefumgebung(self):
        story = self.story_mit_testdatei()
        daten = self.ok(self.teil(story, ORG_PYTEST, ORG_AUSWAHL))
        self.assertEqual([(a["pruefung"], a["auswahl"]) for a in daten["angefordert"]], [(ORG_PYTEST, ORG_AUSWAHL)])
        aufrufe = []
        a, b, c, d, e = Teilmessung.laufen(self, PYTEST_GRUEN, "gruen", aufrufe)
        with a, b, c, d, e:
            self.assertEqual(self.gestartet(), [("messlauf:ML-1", "DECIDED", None)])
        self.assertEqual([x["argv"] for x in aufrufe], [["/umgebung/bin/python3", "-m", "pytest", *ORG_AUSWAHL, "-q", "-rA"]])
        self.assertEqual((aufrufe[0]["zeitlimit"], aufrufe[0]["lesbar"]), (3600, ((self.home / "umgebung").resolve(),)))
        self.assertEqual(self.zeile("ML-1")["zustand"], "gruen")

    def test_messlauf_pytest_ohne_auswahl_wird_verweigert(self):
        story = self.story_mit_testdatei()
        for auswahl in (None, []):
            for agent in ("a1-autor-1", "a1-po"):
                with self.subTest(auswahl=auswahl, agent=agent):
                    self.nein(self.teil(story, ORG_PYTEST, auswahl, agent), "pruefung_nur_mit_auswahl")
        self.assertEqual(self.zeilen("messlaeufe"), [])

    def test_regeln_der_auswahl_gelten_unveraendert(self):
        story = self.story_mit_testdatei()
        for auswahl, grund in ((["-k"], "auswahl_option"), (["bootstrap/tests/test_x.py"], "auswahl_ausserhalb"),
                               (["plattformen/../x.py"], "auswahl_pfad"), (["plattformen/tests/test_fehlt.py"], "auswahl_datei_fehlt")):
            with self.subTest(grund=grund):
                self.nein(self.teil(story, ORG_PYTEST, auswahl), grund)
        self.assertEqual(self.zeilen("messlaeufe"), [])

    def test_andere_pruefung_ausserhalb_bleibt_unbekannt(self):
        """Weder eine fremde pytest-Prüfung noch eine unittest-Suite in messlauf_nur_mit_auswahl wird so zulässig."""
        m = modell_mit_echten_suiten()
        m["platforms"]["pruefungen"] += [
            {"id": "andere-pytest", "art": "test", "befehl": ["python3", "-m", "pytest", "plattformen/tests", "-q"], "zeitlimit_s": 60, "nur_vor_zustimmung": True},
            {"id": "andere-unittest", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "plattformen/tests"], "zeitlimit_s": 60,
             "nur_vor_zustimmung": True}]
        m["platforms"]["produkt_pruefungen"][0]["messlauf_nur_mit_auswahl"] = [ORG_PYTEST, "andere-unittest"]
        schreibe_json(kern.modell_pfad(), m)
        story = self.story_mit_testdatei()
        for pruefung in ("andere-pytest", "andere-unittest", "gibtsnicht"):
            for auswahl in (ORG_AUSWAHL, None):
                with self.subTest(pruefung=pruefung, auswahl=auswahl):
                    self.assertEqual(self.nein(self.teil(story, pruefung, auswahl), "pruefung_unbekannt")["daten"]["erlaubt"], sorted(ORG_SUITEN))
        self.assertEqual(self.zeilen("messlaeufe"), [])
