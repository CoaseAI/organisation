"""Z-39 B-k8 (ON-k13, I-9): Der Probelauf ist deterministisch. Derselbe Startstand, in zwei frischen Probefirmen gespielt, ergibt dieselbe sha256 der Steuerfolge.
S-550 Fall a: ein Plan mit Reihenfolgefehler; der Plan-Linter weist ihn mit Regel-ID ab, nach der Korrektur wird er freigegeben.
S-551 Fall b: eine Story mit Vorgänger-Außenschritt (nachgestellt AS-127/S-278); sie wird erst nach Erfüllung gezogen, gezählt wird dafür keine Runde.

Die Steuerfolge sind Weckrufe, Ziehungen, Einwände mit Regel-ID und Zustandsübergänge in ihrer Reihenfolge, dazu Art, Akteur, Ausgang und Kennung jeder
Kettenzeile. Nicht darin: Zeit, Laufkennung, Pfade und der Inhalt der Antworten. Alle Rollen sind Stubs der Probefirma, kein Modell, kein Netz; die Uhr steht, denn
sie gehört zur Eingabe. Schwere und Grenzwert sind Testwerte, keine Werte der Firma."""
import contextvars
import hashlib
import json
import os
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import test_b_k4_planlinter as linter  # beide als Modul, damit ihre Testklassen hier nicht noch einmal laufen
import durchlauf_geruest as durchlauf

import ablaufgraph
import aussen
import backlog
import kern
import planlinter
import planung
import takt

SAATEN = ("0", "1", "4711")  # PYTHONHASHSEED
UHR = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
REGELN, BEFUNDREGELN, GRAPH, LADEN = planlinter.REGELN, planlinter.BEFUNDREGELN, planlinter._graph, planlinter.laden  # vor den Ersetzungen aus `TorFall.mit`


def sha256(wert):
    return hashlib.sha256(json.dumps(wert, ensure_ascii=False).encode("utf-8")).hexdigest()


def kurz(einwaende):
    return [[e["regel"], e["schwere"], e["code"], e["kennung"]] for e in einwaende]


class Probe(durchlauf.DurchlaufTest, linter.TorFall):
    """Eine Probefirma ohne eigene Tests; `gespielt` baut je Lauf eine frische."""

    def setUp(self):
        super().setUp()
        self.folge = []

    def merken(self, was, *werte):
        self.folge.append([was, *werte])

    def ausgang(self, was, antwort):
        self.merken(was, antwort["status"], antwort["grund"])
        return antwort

    def weckrufe(self):
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.merken("weckrufe", [[a["art"], a["agent"], a["gegenstand"]] for a in arbeit], [[u["gegenstand"], u["grund"]] for u in uebersprungen])
        return arbeit, uebersprungen

    def zustand(self):
        with kern.lesen() as db:
            self.merken("zustand", *[[[z["id"], z["status"]] for z in db.execute(f"SELECT id, status FROM {t} ORDER BY rowid")]
                                     for t in ("planungen", "eintraege", "aussenschritte")])

    def ende(self):
        self.zustand()
        self.merken("kette", [[e["art"], e["agent"], e.get("ergebnis"), (e.get("daten") or {}).get("id")] for e in self.kette()])
        self.assertEqual(self.claude.aufrufe(), [], "kein Modell im Probelauf")

    # --- Fall a: Plan-Linter ---

    def alle_regeln(self, p):
        """Der ganze Linter über dieselbe Datenbank, jede Regel eingeschaltet, zweimal gelesen und gerechnet."""
        with mock.patch.object(planlinter, "laden", LADEN):  # nicht die Testregel G-5 allein
            daten = linter.eingeschaltet(*planlinter.SCHALTBAR)
        with mock.patch.object(planlinter, "REGELN", REGELN), mock.patch.object(planlinter, "BEFUNDREGELN", BEFUNDREGELN), kern.lesen() as db:
            eins, zwei = (planlinter.einwaende(planlinter.plan_lesen(db, p), daten) for _ in range(2))
        self.assertTrue(eins)
        self.assertEqual(sha256(eins), sha256(zwei))
        self.merken("alle_regeln", eins)

    def team_fertig(self, p):
        self.traeger_nachtragen(p, team="A1")
        termin = self.sitzung_einig(p)
        with kern.lesen() as db:
            sprints = [s["id"] for s in planung._sprints(db, p, "A1") if s["schaetzung_h"] is None]
        with self.als("a1-po"):
            for sprint in sprints:
                self.ok(planung.sprint_schaetzen(sprint, 2.0, termin))
            return self.ausgang("team_fertig", planung.team_fertig(p))

    def fall_a(self, fehler=True, korrektur=True):
        """Zwei Stories in zwei Etappen. Mit `fehler` wartet die frühere auf die spätere; mit `korrektur` löst der T-PO diese Kante wieder."""
        self.mit("G-5")
        patch = mock.patch.object(planlinter, "_graph", GRAPH)
        patch.start()
        self.addCleanup(patch.stop)
        ziel = self.ziel_bereit()
        frueh, spaet = self.feature_bereit(ziel, etappe="1", etappen=2), self.feature_bereit(ziel, etappe="2")
        self.p = p = self.phase_teams(frueh)
        a, b = self.story_eingeplant(p, frueh, 1), self.story_eingeplant(p, spaet, 2)
        if fehler:
            with self.als("a1-po"):
                antwort = self.ausgang("vorgaenger_setzen", planung.story_vorgaenger_setzen(a, b))
            self.assertEqual(self.nein(antwort, "spaetere_etappe")["daten"]["regel"], "G-5")
            with kern.transaktion() as db:  # an den Verben vorbei: ein Plan mit Reihenfolgefehler entsteht über sie nicht
                db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', 't')", (a, b))
            self.alle_regeln(p)
            daten = self.nein(self.team_fertig(p), "planlinter_verstoss")["daten"]
            self.merken("einwaende", kurz(daten["einwaende"]))
            self.assertEqual((daten["regel"], kurz(daten["einwaende"])), ("G-5", [["G-5", linter.SCHWERE, "spaetere_etappe", a]]))
            self.zustand()
        if fehler and not korrektur:
            return self.ende()
        if fehler:
            with self.als("a1-po"):
                self.ok(self.ausgang("vorgaenger_entfernen", planung.story_vorgaenger_entfernen(a, b)))
        self.alle_regeln(p)
        self.teams_fertig(p)
        self.zustand()
        self.planung_freigeben(p)
        with kern.lesen() as db:
            self.assertEqual(planung._planung(db, p)["status"], "freigegeben")
        self.weckrufe()
        self.ende()

    # --- Fall b: Vorgänger-Außenschritt ---

    def ziehen(self):
        """Ein Versuch des T-UT zu ziehen, samt Status und Runde der Story danach."""
        with self.als("a1-autor-1"):
            antwort = self.ausgang("ziehen", backlog.ziehen(self.story))
        with kern.lesen() as db:
            self.merken("story", *db.execute("SELECT status, runde FROM eintraege WHERE id = ?", (self.story,)).fetchone())
        return antwort

    def vergeben(self, arbeit):
        return [(a["art"], a["agent"]) for a in arbeit if a["gegenstand"] == self.story]

    def fall_b(self, kante=True, ende="erfuellt"):
        """`kante`: ein Außenschritt am Feature ist über den Ablaufgraphen Vorgänger der Story; sonst hängt der Schritt an der Story selbst. `ende` ist das
        feste Ereignis der Eingabe: erfuellt, abgelehnt oder offen. Den Schritt beendet ein Mensch am Terminal (Bediener gruender); einen Stub dafür gibt es nicht."""
        self.freigeben()
        with self.als("stabs-agent"):
            schritt = self.ok(aussen.aussenschritt_anlegen("probe", self.feature if kante else self.story, "Zweck", "Erwartet", wirkung="keine"))["id"]
        if kante:
            with kern.transaktion() as db:
                ablaufgraph.kante_setzen(db, f"aussenschritt:{schritt}", f"story:{self.story}", "test")
        grund = {"gegenstand": self.story, "grund": "vorgaenger_offen"} if kante else {"gegenstand": self.story, "grund": "aussenschritt"}
        self.wartet(grund)
        if ende == "offen":
            return self.ende()
        with self.als(None):
            if ende == "erfuellt":
                self.ok(self.ausgang("abschliessen", aussen.abschliessen_mensch("gruender", schritt, notiz="bestanden")))
            else:
                self.ok(self.ausgang("ablehnen", aussen.ablehnen_mensch("gruender", schritt, "nicht ausgeführt")))
        if kante and ende == "abgelehnt":  # nicht erfüllt: Die Story wartet weiter
            self.wartet(grund)
            return self.ende()
        self.assertEqual(self.vergeben(self.weckrufe()[0]), [("umsetzung", "a1-autor-1")])
        self.ok(self.ziehen())
        self.ende()

    def wartet(self, grund):
        arbeit, uebersprungen = self.weckrufe()
        self.assertEqual(self.vergeben(arbeit), [])
        self.assertIn(grund, [{"gegenstand": u["gegenstand"], "grund": u["grund"]} for u in uebersprungen])
        self.nein(self.ziehen(), {"vorgaenger_offen": "vorgaenger_offen", "aussenschritt": "aussenschritt_offen"}[grund["grund"]])


def gespielt(fall, **werte):
    """Die Steuerfolge eines Laufs: frische Probefirma, eigener Kontext, stehende Uhr."""
    def lauf():
        probe = Probe()
        try:
            probe.setUp()
            getattr(probe, fall)(**werte)
            return probe.folge
        finally:
            probe.doCleanups()

    with mock.patch.object(kern, "jetzt", return_value=UHR):
        return contextvars.copy_context().run(lauf)


class ProbelaufTest(unittest.TestCase):
    maxDiff = None

    def gleich(self, fall, **werte):
        eins, zwei = gespielt(fall, **werte), gespielt(fall, **werte)
        self.assertEqual(eins, zwei)  # zuerst der Vergleich, der die Stelle nennt
        self.assertEqual(sha256(eins), sha256(zwei))
        return eins

    def anders(self, *folgen):
        """Verschiedene Eingaben, verschiedene Folgen: Der Hash ist nicht blind."""
        self.assertEqual(len({sha256(f) for f in folgen}), len(folgen))


    KIND = ("import json, sys\n"
            "sys.path[:0] = sys.argv[1:3]\n"
            "import test_b_k8_probelauf as probelauf\n"
            "e = json.load(sys.stdin)\n"
            "print(json.dumps(probelauf.gespielt(e['fall'], **e['werte'])))\n")

    def mit_jeder_saat(self, fall, **werte):
        """Derselbe Lauf in eigenen Prozessen mit anderer Hash-Saat: Die Steuerfolge hängt nicht an der Reihenfolge von Mengen."""
        folge = json.loads(json.dumps(gespielt(fall, **werte)))
        ordner = Path(__file__).resolve().parent
        for saat in SAATEN:
            fertig = subprocess.run([sys.executable, "-c", self.KIND, str(ordner), str(ordner.parent)], input=json.dumps({"fall": fall, "werte": werte}),
                                    capture_output=True, text=True, env={**os.environ, "PYTHONHASHSEED": saat}, timeout=300)
            self.assertEqual(fertig.returncode, 0, fertig.stderr)
            andere = json.loads(fertig.stdout.splitlines()[-1])
            self.assertEqual(folge, andere, f"PYTHONHASHSEED={saat}")
            self.assertEqual(sha256(folge), sha256(andere))


class FallA(ProbelaufTest):
    def test_fall_a_mit_anderer_hash_saat(self):
        self.mit_jeder_saat("fall_a")

    def test_fall_a_zwei_laeufe_gleiche_sha256(self):
        folge = self.gleich("fall_a")
        self.assertEqual([f[0] for f in folge], ["vorgaenger_setzen", "alle_regeln", "team_fertig", "einwaende", "zustand", "vorgaenger_entfernen", "alle_regeln",
                                                 "zustand", "weckrufe", "zustand", "kette"])
        self.assertEqual([f[1:] for f in folge if f[0] == "einwaende"][0][0][0][0], "G-5")
        self.assertTrue(folge[-1][1])

    def test_fall_a_fehlerfrei_und_unkorrigiert_je_zwei_laeufe_und_andere_sha256(self):
        self.anders(gespielt("fall_a"), self.gleich("fall_a", fehler=False), self.gleich("fall_a", korrektur=False))


class FallB(ProbelaufTest):
    def gezogen(self, folge):
        return [f[1:] for f in folge if f[0] in ("ziehen", "story")]

    def test_fall_b_zwei_laeufe_gleiche_sha256(self):
        folge = self.gleich("fall_b")
        self.assertEqual(self.gezogen(folge), [["REFUSED", "vorgaenger_offen"], ["bereit", 1], ["DECIDED", None], ["gezogen", 1]])
        self.assertEqual([f[0] for f in folge], ["weckrufe", "ziehen", "story", "abschliessen", "weckrufe", "ziehen", "story", "zustand", "kette"])

    def test_fall_b_am_bezug_der_story_zwei_laeufe_gleiche_sha256(self):
        folge = self.gleich("fall_b", kante=False)
        self.assertEqual(self.gezogen(folge), [["REFUSED", "aussenschritt_offen"], ["bereit", 1], ["DECIDED", None], ["gezogen", 1]])

    def test_fall_b_mit_anderer_hash_saat(self):
        for kante in (True, False):
            with self.subTest(kante=kante):
                self.mit_jeder_saat("fall_b", kante=kante)

    def test_fall_b_abgelehnt_ist_nicht_erfuellt(self):
        folge = self.gleich("fall_b", ende="abgelehnt")
        self.assertEqual(self.gezogen(folge), [["REFUSED", "vorgaenger_offen"], ["bereit", 1]] * 2)

    def test_fall_b_andere_eingabe_andere_sha256(self):
        self.anders(gespielt("fall_b"), gespielt("fall_b", kante=False), gespielt("fall_b", ende="abgelehnt"), gespielt("fall_b", ende="offen"))


if __name__ == "__main__":
    unittest.main()
