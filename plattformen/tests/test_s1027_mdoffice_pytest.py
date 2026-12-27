"""S-1027 (Z-44, PL-40), S-1437 (OPL-407, BR-347): mdoffice-pytest ist die Pflichtprüfung des Produkts mdoffice.

Gemessen wird mit den Definitionen aus model/platforms.yaml an einem Fixture-Repo, über die echten Verben (Messlauf, fertiger Bericht, Prüflauf, Teamprüfung,
Abnahme). Ersetzt ist nur die Sandbox: `prueflauf._laufen` startet denselben Befehl als Prozess im exportierten Baum, mit echtem pytest.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2). Ohne PyYAML oder pytest ist der Test rot, nicht übersprungen (beides steht in der Prüfumgebung).
"""
import copy
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from hilfe import PLATTFORMEN_ORDNER, linter, schreibe_json

import backlog
import kern
import messlauf
import prueflauf
import test_messlauf as ml

REPO = PLATTFORMEN_ORDNER.parent
MODELL = REPO / "model" / "platforms.yaml"
NAME = "mdoffice-pytest"
PRODUKT = "mdoffice"
PAGES = ".github/pages/test_pages_build.py"
BEFEHL = ["python3", "-m", "pytest", "tests", PAGES, "-q"]
PLATZHALTER = "tests/test_platzhalter.py"
GRUEN = "def test_platzhalter():\n    assert True\n"
ROT = "def test_pages():\n    assert False\n"
FIXTURE = {PLATZHALTER: GRUEN, PAGES: "def test_pages():\n    assert True\n"}


def ohne_junit(befehl):
    """Der Befehl der Definition ohne `--junitxml <datei>`, das die Plattform bei einem Messlauf anhängt."""
    if "--junitxml" not in befehl:
        return befehl
    stelle = befehl.index("--junitxml")
    return befehl[:stelle] + befehl[stelle + 2:]


def laden():
    return {"platforms": yaml.safe_load(MODELL.read_text(encoding="utf-8"))}


def pruefen(modell):
    """Fehler der Prüfung mdoffice-pytest im Modell (leer = in Ordnung)."""
    fehler = []
    eintrag = prueflauf.pruefungen(modell).get(NAME)
    if eintrag is None:
        return [f"{NAME} ist keine gültige Prüfung in pruefungen()"]
    if eintrag["befehl"] != BEFEHL or eintrag["umgebung"] != "pruefumgebung" or eintrag["art"] != "test" or not 1 <= eintrag["zeitlimit_s"] <= 3600 \
            or prueflauf.nur_vor_zustimmung(eintrag):
        fehler.append("Befehl, Art, Umgebung, Zeitlimit oder nur_vor_zustimmung weichen ab")
    if not prueflauf.ist_pytest(eintrag) or prueflauf.testordner(eintrag) != "tests":
        fehler.append("kein pytest-Befehl mit Testordner tests")
    if prueflauf.produkt_pruefungen(modell).get(PRODUKT) != [NAME]:
        fehler.append(f"{NAME} ist nicht die Pflichtprüfung von {PRODUKT}")
    if prueflauf.vor_zustimmung(modell).get(PRODUKT) != [NAME]:
        fehler.append(f"{NAME} steht nicht in vor_zustimmung von {PRODUKT}")
    if any(NAME in liste for liste in prueflauf.messlauf_nur_mit_auswahl(modell).values()):
        fehler.append(f"{NAME} steht noch in messlauf_nur_mit_auswahl")
    try:
        prueflauf.pruefung_pruefen("test", NAME, modell)
    except kern.Verweigert as v:
        fehler.append(f"Kriterium {NAME} verweigert: {v}")
    return fehler


class Modell(unittest.TestCase):
    def test_pruefung_definiert(self):
        self.assertEqual(pruefen(laden()), [])

    def test_auswahl_ausserhalb_testordner_verweigert(self):
        eintrag = prueflauf.pruefungen(laden())[NAME]
        self.assertEqual(prueflauf.auswahl_pruefen([PLATZHALTER], eintrag), [PLATZHALTER])
        for schlecht in (["plattformen/tests/test_kern.py"], [PAGES], ["-k", "x"], ["../tests/test_x.py"]):
            with self.assertRaises(kern.Verweigert):
                prueflauf.auswahl_pruefen(schlecht, eintrag)

    def test_eingebauter_fehler_wird_rot(self):
        """Ohne die Pages-Datei, mit nur_vor_zustimmung, ohne Zeile von mdoffice oder ohne vor_zustimmung findet die Prüfung einen Fehler."""
        ohne_datei = laden()
        nur_vor = laden()
        for modell, aenderung in ((ohne_datei, {"befehl": ["python3", "-m", "pytest", "tests", "-q"]}), (nur_vor, {"nur_vor_zustimmung": True})):
            next(e for e in modell["platforms"]["pruefungen"] if e["id"] == NAME).update(aenderung)
        ohne_zeile = laden()
        ohne_zeile["platforms"]["produkt_pruefungen"] = [z for z in ohne_zeile["platforms"]["produkt_pruefungen"] if z["produkt"] != PRODUKT]
        ohne_vor = laden()
        del next(z for z in ohne_vor["platforms"]["produkt_pruefungen"] if z["produkt"] == PRODUKT)["vor_zustimmung"]
        for fall, modell in (("Pages-Datei", ohne_datei), ("nur_vor_zustimmung", nur_vor), ("Zeile", ohne_zeile), ("vor_zustimmung", ohne_vor)):
            with self.subTest(fall):
                self.assertNotEqual(pruefen(modell), [])

    def test_linter_ohne_befund_und_lr25_wirkt(self):
        with tempfile.TemporaryDirectory() as t:
            wurzel = Path(t)
            for teil in ("model", "mandates", "playbooks", "plattformen"):  # LR28 prüft die Einträge gegen die Module in plattformen/
                shutil.copytree(REPO / teil, wurzel / teil, ignore=shutil.ignore_patterns("__pycache__", "tests"))
            gruen = linter(wurzel)
            self.assertEqual(gruen.returncode, 0, gruen.stdout[-3000:] + gruen.stderr[-3000:])
            datei = wurzel / "model" / "platforms.yaml"
            text = datei.read_text(encoding="utf-8")
            # Hinter dem Befehl steht höchstens die Marke für Wirkwerte mit Grund (S-1580, k2), sonst nichts.
            zeile = re.escape(f"    befehl: [python3, -m, pytest, tests, {PAGES}, -q]") + r"(?:  # paket-wirkwert: \S[^\n]*)?\n"
            treffer = re.findall(f"^{zeile}", text, re.MULTILINE)
            self.assertEqual(len(treffer), 1)
            datei.write_text(text.replace(treffer[0], treffer[0] + "    nur_vor_zustimmung: true\n"), encoding="utf-8")
            rot = linter(wurzel)
        self.assertEqual(rot.returncode, 1, rot.stdout[-3000:])
        self.assertIn(f"LR25: Pflichtprüfungen {PRODUKT}: Prüfung {NAME} nur vor der Zustimmung, nie Pflicht je Story", rot.stdout)

    def test_pflichtpruefungen_der_anderen_produkte_gleich(self):
        modell = laden()
        self.assertEqual(prueflauf.produkt_pruefungen(modell), {"coaseAI": ["coaseai-ruff", "coaseai-pytest", "coaseai-pytest-3.14"],
                                                                "organisation": ["org-modell"], PRODUKT: [NAME]})
        self.assertEqual(prueflauf.vor_zustimmung(modell), {"coaseAI": ["coaseai-pytest", "coaseai-pytest-3.14"],
                                                            "organisation": ["org-modell", "org-plattform", "org-plattform-2", "org-bootstrap"],
                                                            PRODUKT: [NAME]})


class Ablauf(ml.MessTest):
    """Eine mdOffice-Story ohne eigenes Kriterium zu mdoffice-pytest (ihr s1 ist ein Urteil)."""

    def setUp(self):
        super().setUp()
        schreibe_json(kern.modell_pfad(), self.firmenmodell(laden()["platforms"]))
        self.repo = self.home / "produkte" / PRODUKT
        self.repo.mkdir(parents=True)
        self.git(self.repo, "init", "--quiet", "-b", "main")
        self.schreiben(self.repo, FIXTURE)
        self.git(self.repo, "add", "-A")
        self.git(self.repo, *ml.GIT_ICH, "commit", "--quiet", "-m", "Start")
        self.aufrufe = []
        for patch in (mock.patch.object(prueflauf, "sandbox_art", return_value="seatbelt"), mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True),
                      mock.patch.object(prueflauf.pruefumgebung, "zustand", return_value={"ok": True, "grund": "", "python": sys.executable}),
                      mock.patch.object(prueflauf.pruefumgebung, "ordner", return_value=self.home / "umgebung"),
                      mock.patch.object(prueflauf, "_laufen", side_effect=self.prozess)):
            patch.start()
            self.addCleanup(patch.stop)

    @staticmethod
    def firmenmodell(echt):
        """Testfirma mit der Definition und der Zeile von mdoffice aus `echt`; A1 arbeitet im Produkt mdoffice."""
        m = ml.modell_mit_messen()
        m["platforms"]["pruefungen"] += [copy.deepcopy(e) for e in echt["pruefungen"] if e["id"] == NAME]
        m["platforms"]["produkt_pruefungen"] += [copy.deepcopy(z) for z in echt["produkt_pruefungen"] if z["produkt"] == PRODUKT]
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = [PRODUKT]
        return m

    def prozess(self, art, befehl, baum, platz, zeitlimit, lesbar=()):
        """Statt der Sandbox: derselbe Befehl als Prozess im exportierten Baum."""
        fertig = subprocess.run(befehl, cwd=baum, capture_output=True, text=True, timeout=300, env={"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"})
        datei = platz.parent / f"{platz.name}.ausgabe"
        datei.write_text(fertig.stdout + fertig.stderr, encoding="utf-8")
        self.aufrufe.append((list(befehl[1:]), fertig.stdout))
        rot = fertig.returncode != 0
        return "rot" if rot else "gruen", f"exit {fertig.returncode}" if rot else "", prueflauf._ausgabe(datei, platz)

    def story_mit_commit(self, dateien=None, story=None):
        story, fence = self.story_gezogen("a1-autor-1", story)
        with self.als("a1-autor-1"):
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        self.committen(ordner, dateien or {"src/modul.py": "x = 1\n"})
        return story, fence

    def messen(self, story, auswahl=None):
        with self.als("a1-autor-1"):
            daten = self.ok(messlauf.messlauf_anfordern(story, NAME if auswahl else "", auswahl))
        self.assertEqual([a["pruefung"] for a in daten["angefordert"]], [NAME])
        self.gestartet()
        return self.zeilen("messlaeufe")[-1]

    def bericht(self, story, fence):
        with self.als("a1-autor-1"):
            return backlog.bericht_abgeben(story, fence, "fertig", ["commit"])

    def test_k1_ganze_suite_mit_pages_tests(self):
        story, _ = self.story_mit_commit()
        lauf = self.messen(story)
        self.assertEqual((lauf["zustand"], lauf["grund"]), ("gruen", ""))
        befehl, ausgabe = self.aufrufe[-1]
        self.assertEqual(ohne_junit(befehl), BEFEHL[1:])
        self.assertIn("2 passed", ausgabe, "tests/ und die Pages-Datei, je ein Test")
        self.assertNotRegex(ausgabe, r"skipped|failed|error")

    def test_k1_auswahl_geht_weiter(self):
        story, _ = self.story_mit_commit()
        lauf = self.messen(story, [PLATZHALTER])
        self.assertEqual(lauf["zustand"], "gruen")
        self.assertIn("1 passed", self.aufrufe[-1][1])

    def test_k1_roter_pages_test_macht_den_lauf_rot(self):
        story, _ = self.story_mit_commit({PAGES: ROT})
        self.assertEqual(self.messen(story)["zustand"], "rot")
        self.assertIn("1 failed, 1 passed", self.aufrufe[-1][1])

    def test_k1_fehlende_pages_datei_ist_rot(self):
        story, fence = self.story_gezogen("a1-autor-1")
        with self.als("a1-autor-1"):
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        (ordner / PAGES).unlink()
        self.committen(ordner)
        self.assertEqual(self.messen(story)["zustand"], "rot")

    def test_k2_rote_suite_haelt_den_fertigen_bericht(self):
        story, fence = self.story_mit_commit({PAGES: ROT})
        with self.als("a1-autor-1"):
            self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]), "messplan_offen")
        self.gestartet()
        self.assertEqual([z["zustand"] for z in self.zeilen("messlaeufe")], ["rot"])
        self.nein(self.bericht(story, fence), "messplan_rot")
        self.assertEqual((self.eintrag(story)["bericht_fertig"], self.zeilen("berichte")), (0, []))

    def test_k2_roter_pflichtlauf_haelt_teampruefung_und_abnahme(self):
        story, fence = self.story_mit_commit({PAGES: ROT})
        with self.als("a1-autor-1"):
            self.ok(self.bericht_mit_vollmessung(story, fence))  # der Prüflauf ist eine eigene Schranke, auch ohne roten Messlauf davor
        with kern.transaktion() as db:  # damit die Story nach dem roten Lauf stehen bleibt und das Tor zu sehen ist
            db.execute("UPDATE eintraege SET rote_folge = ? WHERE id = ?", (prueflauf.ROT_MAX - 1, story))
        laeufe = self.ok(prueflauf.ausfuehren(story))["laeufe"]
        self.assertEqual([(z["pruefung"], z["ergebnis"]) for z in laeufe], [(NAME, "rot")])
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "prueflauf_rot")
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story))
        self.assertNotEqual(self.eintrag(story)["status"], "abgenommen")

    def test_k2_gegenprobe_gruene_suite_geht_bis_zur_abnahme(self):
        story, fence = self.story_mit_commit()
        with self.als("a1-autor-1"):
            self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]), "messplan_offen")
        self.gestartet()
        if not self.eintrag(story)["bericht_fertig"]:  # der Takt nimmt den vorgemerkten Bericht selbst an
            self.ok(self.bericht(story, fence))
        laeufe = self.ok(prueflauf.ausfuehren(story))["laeufe"]
        self.assertEqual([(z["pruefung"], z["ergebnis"]) for z in laeufe], [(NAME, "gruen")])
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))

    def test_k3_bestehendes_kriterium_mit_auswahl_laeuft_als_ganze_suite(self):
        """Das Kriterium entsteht im Stand vor S-1437 (nur mit Auswahl) und wird danach geprüft: ganze Suite, nie pruefung_unbekannt."""
        alt = copy.deepcopy(laden()["platforms"])
        next(e for e in alt["pruefungen"] if e["id"] == NAME).update({"befehl": ["python3", "-m", "pytest", "tests", "-q"], "nur_vor_zustimmung": True})
        alt["produkt_pruefungen"] = [z for z in alt["produkt_pruefungen"] if z["produkt"] != PRODUKT]
        modell = self.firmenmodell(alt)
        modell["platforms"]["produkt_pruefungen"][0]["messlauf_nur_mit_auswahl"] = [NAME]
        schreibe_json(kern.modell_pfad(), modell)
        story = self.story_bereit(pruefung=f"{NAME}@{PLATZHALTER}")
        schreibe_json(kern.modell_pfad(), self.firmenmodell(laden()["platforms"]))
        story, fence = self.story_mit_commit(story=story)
        with self.als("a1-autor-1"):
            self.ok(self.bericht_mit_vollmessung(story, fence))
        laeufe = self.ok(prueflauf.ausfuehren(story))["laeufe"]
        self.assertEqual({(z["ergebnis"], z["grund"]) for z in laeufe}, {("gruen", "")})
        self.assertEqual(sorted(z["kriterium"] for z in laeufe), [f"{prueflauf.PFLICHT}{NAME}", "s1"])
        self.assertIn(BEFEHL[1:], [ohne_junit(befehl) for befehl, _ in self.aufrufe])
        with self.assertRaises(kern.Verweigert) as neu:
            prueflauf.pruefung_pruefen("test", f"{NAME}@{PLATZHALTER}", kern.modell())
        self.assertIn("pruefung_unbekannt", str(neu.exception))


if __name__ == "__main__":
    unittest.main()
