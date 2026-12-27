"""S-653 (Messzeit senken, Teil c): aus `test_messlauf.py` unverändert hierher verschoben, damit keine Testdatei die Dauer der Suite bestimmt:
neue Testfälle der Story und Prüfungen des Commits. Basisklasse und Hilfen bleiben in `test_messlauf.py`.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie `test_messlauf.py`.
"""
import json
from unittest import mock

from hilfe import FirmaTest, schreibe_json
from test_messlauf import GRUEN, MessTest, modell_mit_messen, sammeln_wie_pytest
from test_zustimmung import GIT_ICH

import backlog
import kern
import messlauf
import prueflauf


class NeueFaelle(MessTest):
    """Patch 0.16.5 (OPL-53, Teil 3, Richtung Gruender 2026-11-16: „Wenn neue Tests benötigt werden, sollen die Teams das entsprechend vorschlagen können und
    die Plattform prüft das entsprechend und nimmt die neuen Fälle mit auf.“): Nach einem Messlauf mit pytest sammelt die Plattform die neuen Testfälle der
    Story (Story-Commit gegen merge-base mit dem Hauptzweig) und legt im Befund ab, ob sie in der Pflichtsuite gesammelt werden und laufen. Nur ein Hinweis.
    Ohne echtes pytest: `_laufen` ist ein Stub, der für `--collect-only` die Knoten aus dem exportierten Baum liest (`sammeln_wie_pytest`) und für den
    Lauf die Ausgabe von pytest schreibt; Export, merge-base, Diff, Befehle und Einordnung laufen echt."""

    ALT = "def test_alt():\n    assert True\n"

    def setUp(self):
        super().setUp()
        self.repo, _, _ = self.coaseai_repo()
        self.basis = self.committen(self.repo, {"README.md": "coaseAI\n", "tests/unit/test_alt.py": self.ALT,
                                                "tests/contract/test_vertrag.py": "def test_v():\n    assert True\n"}, "Start")
        self.story, _ = self.story_gezogen("a1-autor-1")
        with self.als("a1-autor-1"):
            self.ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(self.story, self.eintrag(self.story)["fence"], "coaseAI"))["ordner"]

    def messen(self, dateien, ausgabe, ergebnis="gruen", auswahl=None, pruefung="coaseai-pytest", agent="a1-autor-1", grund="exit 1", nachmessung=None,
               schritt=None):
        """Committet `dateien` im Arbeitsbaum, fordert an und lässt den Takt messen. Liefert (Zeile, Befund, Aufrufe). `nachmessung`: die Ausgabe einer
        Nachmessung (Nachtrag M2: ein Lauf ohne `--collect-only` im Platz `sammeln-*`); ohne sie endet eine Nachmessung im Zeitlimit. `schritt`: wird
        mit argv und Platz zu Beginn jedes Aufrufs von `_laufen` gerufen (etwa um eine Uhr vorzustellen)."""
        self.committen(self.ordner, dateien)
        with self.als(agent):
            self.ok(messlauf.messlauf_anfordern(self.story, pruefung, auswahl))
        aufrufe = []

        def stub(art, argv, baum, platz, zeitlimit, lesbar=()):
            aufrufe.append({"argv": list(argv), "baum": sorted(str(p.relative_to(baum)) for p in baum.rglob("*.py")), "zeitlimit": zeitlimit,
                            "lesbar": lesbar, "platz": platz.name})
            if schritt is not None:
                schritt(argv, platz)
            if "--collect-only" in argv:
                text, wie, warum = sammeln_wie_pytest(argv, baum)
            elif platz.name.startswith("sammeln-"):
                text, wie, warum = (nachmessung, "gruen", "") if nachmessung is not None else ("", "fehler", "zeitlimit")
            else:
                text, wie, warum = ausgabe, ergebnis, "" if ergebnis == "gruen" else grund
            (platz.parent / f"{platz.name}.ausgabe").write_text(text, encoding="utf-8")
            return wie, warum, prueflauf._ausgabe(platz.parent / f"{platz.name}.ausgabe", platz)

        with mock.patch.object(prueflauf, "sandbox_art", return_value="seatbelt"), mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True), \
                mock.patch.object(prueflauf.pruefumgebung, "zustand", return_value={"ok": True, "grund": "", "python": "/umgebung/bin/python3"}), \
                mock.patch.object(prueflauf.pruefumgebung, "ordner", return_value=self.home / "umgebung"), \
                mock.patch.object(prueflauf, "_laufen", side_effect=stub):
            self.assertEqual(self.gestartet(), [(f"messlauf:{self.zeilen('messlaeufe')[-1]['id']}", "DECIDED", None)])
        zeile = self.zeilen("messlaeufe")[-1]
        return zeile, json.loads(zeile["befund"] or "{}"), aufrufe

    def test_neuer_fall_gesammelt_und_gelaufen(self):
        """Teilmessung über eine neue und eine geänderte Datei: Sammeln der beiden Dateien auf dem Story-Commit, der geänderten auf dem merge-base, dann
        die Pflichtsuite; alle drei neuen Fälle laufen und sind aufgenommen. Ergebnis und Zahlen des Laufs bleiben."""
        ausgabe = ("...                                                                      [100%]\n"
                   "=========================== short test summary info ============================\n"
                   "PASSED tests/unit/test_alt.py::test_alt\nPASSED tests/unit/test_alt.py::test_alt_zwei\nPASSED tests/unit/test_neu.py::test_eins\n"
                   "PASSED tests/unit/test_neu.py::Gruppe::test_zwei\n4 passed in 0.02s\n")
        zeile, befund, aufrufe = self.messen({"tests/unit/test_alt.py": self.ALT + "def test_alt_zwei():\n    assert True\n",
                                              "tests/unit/test_neu.py": "def test_eins():\n    pass\nclass Gruppe:\n    def test_zwei(self):\n        pass\n"},
                                             ausgabe, auswahl=["tests/unit/test_neu.py", "tests/unit/test_alt.py"])
        self.assertEqual((zeile["zustand"], zeile["grund"], befund["tests"], befund["bestanden"]), ("gruen", "", 4, 4))
        self.assertEqual({k: befund[k] for k in ("neu", "neu_aufgenommen", "neu_gruende", "neu_befund", "neu_nicht_gemessen", "neu_auswahl", "neu_basis")},
                         {"neu": 3, "neu_aufgenommen": 3, "neu_gruende": {}, "neu_befund": [], "neu_nicht_gemessen": [], "neu_auswahl": [],
                          "neu_basis": self.basis})
        python = "/umgebung/bin/python3"
        self.assertEqual([a["argv"] for a in aufrufe], [
            [python, "-m", "pytest", "tests/unit/test_alt.py", "tests/unit/test_neu.py", "-q", "-rA"],
            [python, "-m", "pytest", "tests/unit/test_alt.py", "tests/unit/test_neu.py", "-m", "", "--collect-only", "--verbosity=-1", "--continue-on-collection-errors"],
            [python, "-m", "pytest", "tests/unit/test_alt.py", "-m", "", "--collect-only", "--verbosity=-1", "--continue-on-collection-errors"],
            [python, "-m", "pytest", "tests/unit", "--collect-only", "--verbosity=-1", "--continue-on-collection-errors"]],
            "Lauf, Sammeln Story, Sammeln merge-base, Pflichtsuite; Teilmessung: keine Nachmessung")
        self.assertNotIn("tests/unit/test_neu.py", aufrufe[2]["baum"], "der merge-base ist exportiert, nicht der Story-Commit")
        self.assertIn("tests/unit/test_neu.py", aufrufe[3]["baum"])
        self.assertEqual({a["lesbar"] for a in aufrufe}, {((self.home / "umgebung").resolve(),)}, "dieselbe Prüfumgebung")
        self.assertTrue(all(a["platz"].startswith("sammeln-") for a in aufrufe[1:]), "eigener Platz, nie lauf-*")
        self.assertTrue(all(a["zeitlimit"] <= prueflauf.SAMMELN_MAX_S for a in aufrufe[1:]))
        with kern.lesen() as db:
            hinweis = messlauf.hinweis(db, self.story)
        self.assertIn("4 Tests, 0 Fehlschläge, 0 Fehler, 0 übersprungen, 4 bestanden", hinweis)
        self.assertIn("; neue Testfälle 3, aufgenommen 3 (Hinweis, kein Tor)", hinweis)
        nachweis = self.letzter("messlauf.ende")["daten"]
        self.assertEqual((nachweis["neu"], nachweis["neu_aufgenommen"]), (3, 3))
        self.assertNotIn("test_eins", json.dumps(nachweis), "der Nachweis nennt keine Knoten")
        with self.als("a1-po"):
            liste = self.ok(messlauf.messlaeufe(story=self.story))["messlaeufe"][0]["befund"]
        self.assertEqual((liste["neu"], liste["neu_aufgenommen"]), (3, 3))
        self.assertNotIn("neu_befund", liste, "die Liste zeigt nur Zahlen")

    def test_sammeln_zaehlt_in_dauer_und_messzeit(self):
        """Merge mit 0.16.4 (Patch 0.16.5): `dauer_ms` des Messlaufs umfasst Lauf, Sammeln und Nachmessung, nicht nur den Lauf; damit zählt das Sammeln
        in der gemessenen Dauer. Uhr nur in `prueflauf`: der Lauf 2 s, jedes Sammeln 30 s."""
        uhr = [1000.0]

        def schritt(argv, platz):
            uhr[0] += 30 if "--collect-only" in argv else 2

        ausgabe = ("..                                                                       [100%]\n"
                   "=========================== short test summary info ============================\n"
                   "PASSED tests/unit/test_neu.py::test_eins\nPASSED tests/unit/test_neu.py::test_zwei\n2 passed in 0.02s\n")
        with mock.patch.object(prueflauf, "time", mock.Mock(monotonic=lambda: uhr[0], sleep=lambda s: None)):
            zeile, befund, aufrufe = self.messen({"tests/unit/test_neu.py": "def test_eins():\n    pass\ndef test_zwei():\n    pass\n"}, ausgabe,
                                                 auswahl=["tests/unit/test_neu.py"], schritt=schritt)
        sammeln = sum("--collect-only" in a["argv"] for a in aufrufe)
        self.assertEqual((befund["neu"], befund["neu_aufgenommen"], sammeln), (2, 2, 2), "Sammeln Story-Commit und Pflichtsuite (neue Datei: kein merge-base)")
        self.assertEqual(zeile["dauer_ms"], 2000 + sammeln * 30000, "Lauf und Sammeln, nicht nur der Lauf")
        self.assertEqual(self.letzter("messlauf.ende")["daten"]["dauer_ms"], zeile["dauer_ms"])

    def test_neuer_fall_uebersprungen_und_xfail(self):
        """Ein neuer Fall übersprungen (pytest faltet ihn zum Ort), einer xfail: Befund mit Grund; der grüne Lauf bleibt grün, der T-PO bekommt die
        Gründe in der Nachricht und sieht die Knoten mit `messlauf_id`."""
        ausgabe = ("..sx                                                                     [100%]\n"
                   "=========================== short test summary info ============================\n"
                   "PASSED tests/unit/test_neu.py::test_ok\nSKIPPED [1] tests/unit/test_neu.py:4: ohne Netz\nXFAIL tests/unit/test_neu.py::test_x - bekannt\n"
                   "1 passed, 1 skipped, 1 xfailed in 0.02s\n")
        zeile, befund, _ = self.messen({"tests/unit/test_neu.py": "import pytest\ndef test_ok():\n    pass\n@pytest.mark.skip(reason='ohne Netz')\n"
                                                                  "def test_s():\n    pass\n@pytest.mark.xfail\ndef test_x():\n    assert 0\n"},
                                       ausgabe, auswahl=["tests/unit/test_neu.py"], pruefung="coaseai-pytest-3.14", agent="a1-po")
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("gruen", ""), "nur ein Hinweis, kein Tor")
        self.assertEqual((befund["neu"], befund["neu_aufgenommen"], befund["neu_gruende"]), (3, 1, {"uebersprungen": 1, "xfail": 1}))
        self.assertEqual(befund["neu_befund"], [{"knoten": "tests/unit/test_neu.py::test_s", "grund": "uebersprungen"},
                                                {"knoten": "tests/unit/test_neu.py::test_x", "grund": "xfail"}])
        text = next(n["inhalt"] for n in self.zeilen("nachrichten") if n["an"] == "a1-po" and n["vorgang"] == self.story)
        self.assertIn("neue Testfälle 3, aufgenommen 1, 1 uebersprungen, 1 xfail (Hinweis, kein Tor)", text)
        with self.als("a1-po"):
            self.assertEqual(self.ok(messlauf.messlaeufe(messlauf_id=zeile["id"]))["messlauf"]["befund"]["neu_befund"], befund["neu_befund"])

    def test_nicht_gesammelt_ausserhalb_der_pflichtsuite(self):
        """Suitenlauf: ein neuer Fall unter tests/contract und einer in einer Datei, die pytest im Ordner nicht sammelt (Name ohne test_), sind
        `nicht_gesammelt`; der neue Fall in tests/unit ist aufgenommen, weil die Summe nichts übersprungen, xfail oder abgewählt nennt."""
        zeile, befund, aufrufe = self.messen({"tests/contract/test_vertrag_neu.py": "def test_v2():\n    pass\n",
                                              "tests/unit/pruefe_neu.py": "def test_c():\n    pass\n",
                                              "tests/unit/test_neu.py": "def test_n():\n    pass\n"}, "...\n3 passed in 0.10s\n")
        self.assertEqual(aufrufe[0]["argv"][1:5], ["-m", "pytest", "tests/unit", "-q"], "der Suitenlauf bleibt der Befehl der Suite (S-849: dazu --junitxml)")
        self.assertEqual(aufrufe[0]["argv"][5], "--junitxml")
        self.assertEqual(len(aufrufe), 3, "keine geänderte Datei gab es vorher: kein Sammeln auf dem merge-base")
        self.assertEqual((befund["neu"], befund["neu_aufgenommen"], befund["neu_gruende"]), (3, 1, {"nicht_gesammelt": 2}))
        self.assertEqual(befund["neu_befund"], [{"knoten": "tests/contract/test_vertrag_neu.py::test_v2", "grund": "nicht_gesammelt"},
                                                {"knoten": "tests/unit/pruefe_neu.py::test_c", "grund": "nicht_gesammelt"}])
        self.assertEqual(zeile["zustand"], "gruen")

    def test_suitenlauf_mit_uebersprungenen_misst_nach(self):
        """Nachtrag (blinde Prüfung, M2): Im Suitenlauf (`-q`, ohne `-rA`) steht nicht jeder Test mit Ergebnis; nennt die Summe Übersprungene (bei coaseAI
        schon heute einer), misst die Plattform die Dateien der nicht zugeordneten neuen Fälle im Rest der Zeit nach (`<dateien> -q -rA`, eigener Platz
        `sammeln-*`, kein zweiter Messlauf). Der Lauf, seine Zahlen und der Befehl der Suite bleiben."""
        nach = ("..s\n=========================== short test summary info ============================\n"
                "PASSED tests/unit/test_neu.py::test_n\nPASSED tests/unit/test_neu.py::test_m\nSKIPPED [1] tests/unit/test_neu.py:5: später\n"
                "2 passed, 1 skipped in 0.01s\n")
        zeile, befund, aufrufe = self.messen({"tests/unit/test_neu.py": "def test_n():\n    pass\ndef test_m():\n    pass\ndef test_s():\n    pass\n"},
                                             "..s\n2 passed, 1 skipped in 0.10s\n", nachmessung=nach)
        self.assertEqual(aufrufe[0]["argv"][1:5], ["-m", "pytest", "tests/unit", "-q"], "der Suitenlauf bleibt der Befehl der Suite (S-849: dazu --junitxml)")
        self.assertEqual((aufrufe[-1]["argv"][1:], aufrufe[-1]["platz"][:8]), (["-m", "pytest", "tests/unit/test_neu.py", "-q", "-rA"], "sammeln-"))
        self.assertEqual((zeile["zustand"], befund["tests"], befund["bestanden"], befund["uebersprungen"]), ("gruen", 3, 2, 1), "Zahlen des Laufs")
        self.assertEqual((befund["neu"], befund["neu_aufgenommen"], befund["neu_gruende"], befund["neu_nachmessung"]), (3, 2, {"uebersprungen": 1}, "gemessen"))
        self.assertEqual((befund["neu_befund"], befund["neu_nicht_gemessen"], befund["neu_auswahl"]),
                         ([{"knoten": "tests/unit/test_neu.py::test_s", "grund": "uebersprungen"}], [], []))
        with kern.lesen() as db:
            self.assertIn("; neue Testfälle 3, aufgenommen 2, 1 uebersprungen (Hinweis, kein Tor)", messlauf.hinweis(db, self.story))

    def test_suitenlauf_ohne_nachmessung_nennt_teilmessung(self):
        """Reicht die Zeit für die Nachmessung nicht (oder hat sie keine Summe), bleibt der neue Fall `nicht_gemessen`, `neu_nachmessung` nennt den Grund
        und `neu_auswahl` die Dateien für eine Teilmessung."""
        _, befund, _ = self.messen({"tests/unit/test_neu.py": "def test_n():\n    pass\n"}, "..s\n2 passed, 1 skipped in 0.10s\n")
        self.assertEqual((befund["neu"], befund["neu_aufgenommen"], befund["neu_gruende"], befund["neu_befund"]), (1, 0, {"nicht_gemessen": 1}, []))
        self.assertEqual((befund["neu_nicht_gemessen"], befund["neu_auswahl"]), (["tests/unit/test_neu.py::test_n"], ["tests/unit/test_neu.py"]))
        self.assertEqual(befund["neu_nachmessung"], "sammeln_zeitlimit")
        with kern.lesen() as db:
            self.assertIn("1 nicht_gemessen, Nachmessung sammeln_zeitlimit; für nicht_gemessen Teilmessung mit auswahl tests/unit/test_neu.py",
                          messlauf.hinweis(db, self.story))
        _, befund, _ = self.messen({"tests/unit/test_neu.py": "def test_n():\n    pass\ndef test_o():\n    pass\n"}, "..s\n2 passed, 1 skipped in 0.10s\n",
                                   nachmessung="kein Ende\n")
        self.assertEqual((befund["neu_nachmessung"], befund["neu_gruende"]), ("nachmessung_ohne_summe", {"nicht_gemessen": 2}))

    def test_neue_testdateien_laufen_bei_einer_teilmessung_mit(self):
        """A-k24 Teil 4 (T-98): Eine neue Datei außerhalb der Auswahl läuft mit, eine nur mit Knoten gewählte neue Datei läuft ganz; alle neuen Fälle sind
        gemessen und als „neu in der Umsetzung“ verbucht. Die gespeicherte Auswahl bleibt die angeforderte."""
        ausgabe = ("....\n=========================== short test summary info ============================\n"
                   "PASSED tests/unit/test_neu.py::test_a\nPASSED tests/unit/test_neu.py::test_b\nPASSED tests/unit/test_neu.py::K::test_k\n"
                   "PASSED tests/unit/test_neu2.py::test_c\n4 passed in 0.01s\n")
        auswahl = ["tests/unit/test_neu.py::K", "tests/unit/test_neu.py::test_a"]
        zeile, befund, aufrufe = self.messen(
            {"tests/unit/test_neu.py": "def test_a():\n    pass\ndef test_b():\n    pass\nclass K:\n    def test_k(self):\n        pass\n",
             "tests/unit/test_neu2.py": "def test_c():\n    pass\n"}, ausgabe, auswahl=auswahl)
        self.assertEqual(aufrufe[0]["argv"][1:], ["-m", "pytest", "tests/unit/test_neu.py", "tests/unit/test_neu2.py", "-q", "-rA"])
        self.assertEqual((befund["neu"], befund["neu_aufgenommen"], befund["neu_nicht_gemessen"]), (4, 4, []))
        self.assertEqual((befund["neu_in_umsetzung"], befund["neu_mitgelaufen"], befund["neu_in_umsetzung_dateien"]),
                         (2, 2, ["tests/unit/test_neu.py", "tests/unit/test_neu2.py"]))
        self.assertEqual(json.loads(zeile["auswahl"]), auswahl)
        with kern.lesen() as db:
            self.assertIn("; neu in der Umsetzung: 2 Testdateien, 2 zur Auswahl ergänzt", messlauf.hinweis(db, self.story))
        nachweis = self.letzter("messlauf.ende")["daten"]
        self.assertEqual((nachweis["neu_in_umsetzung"], nachweis["neu_mitgelaufen"]), (2, 2))
        self.assertNotIn("neu_in_umsetzung_dateien", nachweis)

    def test_roter_neuer_test_macht_die_teilmessung_rot(self):
        """A-k24 Teil 4: Ein roter neuer Test blockiert wie ein gewählter, auch wenn die Auswahl ihn nicht nennt."""
        ausgabe = (".F\n=========================== short test summary info ============================\n"
                   "PASSED tests/unit/test_alt.py::test_alt\nFAILED tests/unit/test_neu.py::test_rot - assert 0\n1 failed, 1 passed in 0.01s\n")
        zeile, befund, aufrufe = self.messen({"tests/unit/test_neu.py": "def test_rot():\n    assert 0\n"}, ausgabe, ergebnis="rot",
                                             auswahl=["tests/unit/test_alt.py"])
        self.assertEqual(aufrufe[0]["argv"][1:], ["-m", "pytest", "tests/unit/test_alt.py", "tests/unit/test_neu.py", "-q", "-rA"])
        self.assertEqual((zeile["zustand"], befund["namen"], befund["neu_mitgelaufen"]), ("rot", ["tests/unit/test_neu.py::test_rot"], 1))

    def test_suitenweite_datei_wird_nur_mit_ihren_knoten_ergaenzt(self):
        """S-429 mit A-k24 Teil 4: Eine geänderte Datei mit Abdeckung je Suite läuft nicht ganz mit, sonst wäre die Teilmessung immer rot. Es kommen nur ihre
        Knoten dazu. Negativfall: Wählt die Auswahl die Datei selbst ganz, bleibt sie ganz."""
        weit, knoten = "tests/unit/test_weit.py", "tests/unit/test_weit.py::Zuordnung"
        with mock.patch.dict(messlauf.PLAN_SUITENWEIT, {weit: [knoten], "tests/unit/test_nie.py": []}):
            self.assertEqual(prueflauf.mit_neuen(["tests/unit/test_alt.py"], [weit, "tests/unit/test_nie.py", "tests/unit/test_neu.py"]),
                             ["tests/unit/test_alt.py", "tests/unit/test_neu.py", knoten])
            self.assertEqual(prueflauf.mit_neuen([knoten], [weit]), [knoten])
            self.assertEqual(prueflauf.mit_neuen([weit], [weit]), [weit])
            ausgabe = (".\n=========================== short test summary info ============================\n"
                       "PASSED tests/unit/test_weit.py::Zuordnung::test_z\n1 passed in 0.01s\n")
            _, befund, aufrufe = self.messen({weit: "class Zuordnung:\n    def test_z(self):\n        pass\n"}, ausgabe, auswahl=[knoten])
        self.assertEqual(aufrufe[0]["argv"][1:], ["-m", "pytest", knoten, "-q", "-rA"])
        self.assertEqual((befund["neu_in_umsetzung"], befund.get("neu_mitgelaufen")), (1, None))

    def test_nicht_gesammelter_neuer_fall_wird_gemeldet(self):
        """Negativtest (S-430, k1): Ein neuer Fall in einer Datei, die pytest im Ordner nicht sammelt, läuft nicht mit und steht als `nicht_gesammelt` im
        Befund; er gilt nie als aufgenommen und nicht als „neu in der Umsetzung“ gemessen."""
        ausgabe = (".\n=========================== short test summary info ============================\n"
                   "PASSED tests/unit/test_alt.py::test_alt\n1 passed in 0.01s\n")
        _, befund, aufrufe = self.messen({"tests/unit/pruefe_neu.py": "def test_c():\n    pass\n"}, ausgabe, auswahl=["tests/unit/test_alt.py"])
        self.assertEqual(aufrufe[0]["argv"][1:], ["-m", "pytest", "tests/unit/test_alt.py", "-q", "-rA"])
        self.assertEqual((befund["neu"], befund["neu_aufgenommen"], befund["neu_befund"]),
                         (1, 0, [{"knoten": "tests/unit/pruefe_neu.py::test_c", "grund": "nicht_gesammelt"}]))
        self.assertNotIn("neu_in_umsetzung", befund)

    def test_teilmessung_ohne_bestimmbaren_diff_laeuft_nicht(self):
        """Fail-closed: Ohne merge-base ist nicht bestimmbar, was neu ist. Die Teilmessung endet als `fehler`/`neu_unbestimmt` ohne Lauf."""
        self.committen(self.ordner, {"tests/unit/test_neu.py": "def test_n():\n    pass\n"})
        waise = self.git(self.ordner, *GIT_ICH, "commit-tree", self.git(self.ordner, "rev-parse", "HEAD^{tree}"), "-m", "ohne Eltern")
        self.git(self.ordner, "reset", "--quiet", "--hard", waise)
        zeile, befund, aufrufe = self.messen({}, ".\n1 passed in 0.01s\n", auswahl=["tests/unit/test_alt.py"])
        self.assertEqual((zeile["zustand"], zeile["grund"], befund["neu_hinweis"], aufrufe), ("fehler", "neu_unbestimmt", "kein_merge_base", []))

    def test_kein_merge_base(self):
        """Hat der Story-Commit keinen gemeinsamen Stand mit dem Hauptzweig, steht das als Hinweis im Ergebnis, ohne Fehler und ohne Sammeln."""
        self.committen(self.ordner, {"tests/unit/test_neu.py": "def test_n():\n    pass\n"})
        waise = self.git(self.ordner, *GIT_ICH, "commit-tree", self.git(self.ordner, "rev-parse", "HEAD^{tree}"), "-m", "ohne Eltern")
        self.git(self.ordner, "reset", "--quiet", "--hard", waise)
        zeile, befund, aufrufe = self.messen({}, "..\n2 passed in 0.01s\n")
        self.assertEqual(zeile["commit_hash"], self.git(self.ordner, "rev-parse", "HEAD"))
        self.assertEqual((zeile["zustand"], befund["tests"], befund["neu_hinweis"]), ("gruen", 2, "kein_merge_base"))
        self.assertNotIn("neu", befund)
        self.assertEqual(len(aufrufe), 1, "nur der Lauf")
        with kern.lesen() as db:
            self.assertIn("; neue Testfälle nicht geprüft (kein_merge_base)", messlauf.hinweis(db, self.story))
        self.assertEqual(self.letzter("messlauf.ende")["daten"]["neu_hinweis"], "kein_merge_base")

    def test_nicht_sammelbare_datei(self):
        """Nachtrag (blinde Prüfung, M1): Eine neue Datei, die pytest nicht sammeln kann (etwa ein Syntaxfehler), verdeckt die anderen neuen Fälle nicht: Sie
        steht je Datei als `nicht_sammelbar` im Befund, der andere neue Fall wird eingeordnet; Ergebnis und Grund des Laufs bleiben."""
        ausgabe = ("E\n=========================== short test summary info ============================\nPASSED tests/unit/test_neu.py::test_n\n"
                   "ERROR tests/unit/test_kaputt.py\n!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!\n1 passed, 1 error in 0.02s\n")
        zeile, befund, _ = self.messen({"tests/unit/test_kaputt.py": "KAPUTT\ndef test_k(:\n", "tests/unit/test_neu.py": "def test_n():\n    pass\n"},
                                       ausgabe, ergebnis="rot", grund="exit 2", auswahl=["tests/unit/test_neu.py", "tests/unit/test_kaputt.py"])
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("rot", "exit 2"))
        self.assertNotIn("neu_hinweis", befund)
        self.assertEqual((befund["neu"], befund["neu_aufgenommen"], befund["neu_gruende"], befund["neu_befund"]),
                         (1, 1, {"nicht_sammelbar": 1}, [{"knoten": "tests/unit/test_kaputt.py", "grund": "nicht_sammelbar"}]))
        with kern.lesen() as db:
            self.assertIn("; neue Testfälle 1, aufgenommen 1, 1 nicht_sammelbar (Hinweis, kein Tor)", messlauf.hinweis(db, self.story))

    def test_geloeschte_und_umbenannte_faelle(self):
        """Nachtrag (blinde Prüfung, M3): Fälle, die der merge-base hat und der Story-Commit nicht mehr (gelöschte Datei, entfernte Funktion), zählt
        `neu_entfernt`; eine Umbenennung ist entfernt plus neu. Die Knoten stehen nur im vollen Befund."""
        zeile, befund, aufrufe = self.messen({"tests/contract/test_vertrag.py": None, "tests/unit/test_alt.py": "def test_alt_neu():\n    assert True\n"},
                                             "..\n=========================== short test summary info ============================\n"
                                             "PASSED tests/unit/test_alt.py::test_alt_neu\n1 passed in 0.01s\n", auswahl=["tests/unit/test_alt.py"])
        self.assertEqual(aufrufe[2]["argv"][3:5], ["tests/contract/test_vertrag.py", "tests/unit/test_alt.py"], "merge-base: geänderte und gelöschte Dateien")
        self.assertEqual((befund["neu"], befund["neu_aufgenommen"], befund["neu_entfernt"]), (1, 1, 2))
        self.assertEqual(befund["neu_entfernt_knoten"], ["tests/contract/test_vertrag.py::test_v", "tests/unit/test_alt.py::test_alt"])
        with kern.lesen() as db:
            self.assertIn("; neue Testfälle 1, aufgenommen 1, entfernt 2 (Hinweis, kein Tor)", messlauf.hinweis(db, self.story))
        self.assertEqual(self.letzter("messlauf.ende")["daten"]["neu_entfernt"], 2)
        self.assertNotIn("test_vertrag", json.dumps(self.letzter("messlauf.ende")["daten"]), "der Nachweis nennt keine Knoten")
        _, befund, aufrufe = self.messen({"tests/unit/test_alt.py": None}, ".\n1 passed in 0.01s\n")
        self.assertEqual((befund["neu"], befund["neu_entfernt"], len(aufrufe)), (0, 2, 2), "nur gelöscht: Sammeln nur auf dem merge-base")

    def test_fehler_beim_sammeln(self):
        """Bricht das Sammeln ab (etwa ein Fehler in `conftest.py`, ohne Summe), steht `sammeln_fehler` als Hinweis; Ergebnis und Grund des Laufs
        bleiben, und kein Pfad des Temps steht im Befund."""
        zeile, befund, _ = self.messen({"tests/unit/test_neu.py": "ABBRUCH\ndef test_n(:\n"}, "E\n1 error in 0.02s\n", ergebnis="rot", grund="exit 2")
        self.assertEqual((zeile["zustand"], zeile["grund"], befund["neu_hinweis"], befund["neu_basis"]), ("rot", "exit 2", "sammeln_fehler", self.basis))
        self.assertNotIn("neu", befund)
        for teil in ("sammeln-", "coase-zustimmung", str(self.home)):
            self.assertNotIn(teil, zeile["befund"])

    def test_zeitlimit(self):
        """Das Sammeln nutzt nur den Rest des Zeitlimits der Suite nach dem Lauf; reicht er nicht, Hinweis `sammeln_zeitlimit` ohne Sammeln."""
        with mock.patch.object(prueflauf, "SAMMELN_MIN_S", 10 ** 6):
            zeile, befund, aufrufe = self.messen({"tests/unit/test_neu.py": "def test_n():\n    pass\n"}, ".\n1 passed in 0.01s\n")
        self.assertEqual((zeile["zustand"], befund["neu_hinweis"], befund["neu_basis"], len(aufrufe)), ("gruen", "sammeln_zeitlimit", self.basis, 1))

    def test_ohne_neue_testdatei_kein_sammeln(self):
        """Ohne geänderte Testdatei unter dem Testordner (conftest.py zählt nicht) gibt es kein Sammeln und `neu` 0."""
        _, befund, aufrufe = self.messen({"README.md": "geändert\n", "tests/unit/conftest.py": "X = 1\n"}, ".\n1 passed in 0.01s\n")
        self.assertEqual((befund["neu"], befund["neu_aufgenommen"], befund["neu_befund"], len(aufrufe)), (0, 0, [], 1))
        with kern.lesen() as db:
            self.assertIn("; neue Testfälle 0, aufgenommen 0 (Hinweis, kein Tor)", messlauf.hinweis(db, self.story))

    def test_unittest_ohne_neue_faelle(self):
        """Suiten mit unittest (organisation) und der Zustimmungslauf sammeln nicht: `commit_pruefen` bekommt `neue_faelle` nur bei pytest."""
        m = modell_mit_messen()
        schreibe_json(kern.modell_pfad(), m)
        story, _, _ = self.mit_baum("a1-autor-2", story=self.story_bereit(self.eintrag(self.story)["parent"]))
        self.ok(self.anfordern("a1-autor-2", story, "unittest"))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as pruefen:
            self.gestartet()
        self.assertNotIn("neue_faelle", pruefen.call_args.kwargs)

    def test_unittest_teilmessung_im_takt(self):
        """S-431: Eine Teilmessung mit unittest wird angenommen, mit ihrer Auswahl gespeichert, und der Takt übergibt `neue_faelle`, damit neue
        Testdateien mitlaufen."""
        schreibe_json(kern.modell_pfad(), modell_mit_messen())
        story, ordner, _ = self.mit_baum("a1-autor-2", story=self.story_bereit(self.eintrag(self.story)["parent"]))
        self.committen(ordner, {"tests/test_teil.py": "import unittest\n"})
        auswahl = ["tests/test_teil.py::K::test_x"]
        with self.als("a1-autor-2"):
            kennung = self.ok(messlauf.messlauf_anfordern(story, "unittest", auswahl))["id"]
        self.assertEqual(json.loads(self.zeile(kennung)["auswahl"]), auswahl)
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as pruefen:
            self.gestartet()
        self.assertEqual((pruefen.call_args.kwargs.get("auswahl"), pruefen.call_args.kwargs.get("neue_faelle")), (auswahl, True))


class NeueFaelleOhneGit(FirmaTest):
    """S-680: aus `NeueFaelle`, der Rumpf unverändert."""

    def test_werkzeug_und_regel_nennen_neue_tests(self):
        werkzeug = messlauf.messlauf_anfordern.werkzeug["description"]
        for text in ("Neue Tests: Schreib sie in deinem Arbeitsbaum, committe sie und fordere einen Messlauf an", "merge-base", "neu_aufgenommen",
                     "nicht_gesammelt", "nicht_gemessen", "Ab dem Merge der Story gehören die aufgenommenen Fälle zum Prüflauf", "kein Tor"):
            self.assertIn(text, werkzeug)
        self.assertIn("neu_befund", messlauf.messlaeufe.werkzeug["description"])
        import profile
        regeln = " ".join(profile.PROFILE["umsetzung_code"]["regeln"])
        for text in ("schreibst du sie in deinem Arbeitsbaum, committest sie und forderst einen Messlauf an", "in der Pflichtsuite gesammelt werden und laufen",
                     "Ab dem Merge der Story gehören sie zum Prüflauf", "Ein Befund ist ein Hinweis, kein Tor"):
            self.assertIn(text, regeln)


class PruefungenDesCommits(MessTest):
    """A-k24 Teil 4 (T-98, PL-32 Nr. 4.2): Im Produkt organisation misst ein Messlauf mit den Prüfungen aus `model/platforms.yaml` des gemessenen Commits,
    mit der Positivliste der Präfixe. YAML-Leser und Git laufen echt; die Sandbox ist ersetzt."""

    SUITE = {"id": "neue-suite", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "neu/tests"], "zeitlimit_s": 60}

    def stand(self, suite=None, text=None):
        """Story mit Arbeitsbaum, deren Commit `suite` in `pruefungen` und `vor_zustimmung` führt (oder `text` als platforms.yaml)."""
        story, ordner, _ = self.mit_baum()
        suite = suite or self.SUITE
        text = text if text is not None else json.dumps({"pruefungen": [suite], "produkt_pruefungen": [
            {"produkt": "organisation", "pruefungen": [], "vor_zustimmung": [suite["id"]]}]})  # JSON ist YAML
        return story, self.committen(ordner, {"model/platforms.yaml": text})

    def test_neue_suite_des_commits_wird_gemessen(self):
        story, commit = self.stand()
        daten = self.ok(self.anfordern("a1-autor-1", story, "neue-suite"))
        self.assertEqual([(a["pruefung"], a["commit"]) for a in daten["angefordert"]], [("neue-suite", commit)])
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as pruefen:
            self.gestartet()
        self.assertEqual(prueflauf.pruefungen(pruefen.call_args.args[3])["neue-suite"], self.SUITE)
        befund = json.loads(self.zeile("ML-1")["befund"])
        self.assertEqual((befund["pruefung_aus_commit"], befund["pruefung_befehl"]), (True, self.SUITE["befehl"]))
        self.assertNotIn("neue-suite", prueflauf.pruefungen(kern.modell()), "das laufende Modell bleibt")
        self.assertNotIn("pruefung_befehl", self.letzter("messlauf.ende")["daten"])
        with kern.lesen() as db:
            self.assertIn("Prüfung aus dem gemessenen Commit", messlauf.hinweis(db, story))

    def test_befehl_ausserhalb_der_positivliste_wird_nie_gemessen(self):
        """Negativtest: Eine Suite des Commits mit einem Befehl ohne erlaubtes Präfix verweigert schon die Anforderung."""
        story, _ = self.stand({**self.SUITE, "befehl": ["bash", "-c", "true"]})
        self.nein(self.anfordern("a1-autor-1", story, "neue-suite"), "pruefung_unbekannt")
        self.assertEqual(self.zeilen("messlaeufe"), [])

    def test_ungueltige_definition_laeuft_nie_mit_der_laufenden(self):
        """Führt der Commit eine laufende Prüfung ungültig, läuft sie nicht: echtes `commit_pruefen`, `fehler`/`pruefung_unbekannt`, kein Rückfall."""
        story, _ = self.stand({**self.SUITE, "id": "unittest", "befehl": ["sh", "x.sh"]})
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        with mock.patch.object(prueflauf, "_laufen") as laufen:
            self.gestartet()
        laufen.assert_not_called()
        self.assertEqual((self.zeile("ML-1")["zustand"], self.zeile("ML-1")["grund"]), ("fehler", "pruefung_unbekannt"))

    def test_unlesbare_datei_ist_ein_fehler_ohne_lauf(self):
        story, _ = self.stand(text="pruefungen: [\n")
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        with mock.patch.object(prueflauf, "commit_pruefen") as pruefen:
            self.gestartet()
        pruefen.assert_not_called()
        self.assertEqual((self.zeile("ML-1")["zustand"], self.zeile("ML-1")["grund"]), ("fehler", "commit_pruefungen_unlesbar"))

    def test_ohne_liste_und_in_anderen_produkten_gilt_das_laufende_modell(self):
        story, commit = self.stand(text="plattformen: []\n")
        m = kern.modell()
        self.assertIs(messlauf.modell_des_commits("organisation", commit, m), m)
        self.assertIs(messlauf.modell_des_commits("coaseAI", commit, m), m)
        self.nein(self.anfordern("a1-autor-1", story, "neue-suite"), "pruefung_unbekannt")
