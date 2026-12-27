"""RS-13 (F-212, Abh. RS-12; Neuschnitt T-101, Bau-Welle 2): Spur an Rückgabe und Abnahme einer Story.

Jede Schreibstelle von `eintraege.status` einer Story nach zurueck oder abgenommen (statuslint.json, Ebene story) schreibt mit dem Wechsel genau eine
Kettenzeile `story.uebergang` (`spur.uebergang`), mit Trace-ID, Code nach RS-12 (Ereignis aus uebergaenge.json: zurueckgeben, abnehmen, extern_abnehmen) und
antwort_auf = spur_seq der vorigen Übergangszeile derselben Story. Der Aufruf steht in der Funktion der Stelle (`backlog._abnehmen`,
`backlog.extern_abnehmen_mensch`) oder im registrierten Helfer, den sie für genau diesen Wechsel ruft (`backlog.rueckgabe_buchen`, `prueflauf._zurueckgeben`;
`integration.zurueckgeben` und `integration._nicht_eingearbeitet` gehen über `prueflauf._zurueckgeben`). `rueckgaben.art` bleibt die Art, nicht der Code.

Jeder Test ist am Stand vor RS-13 rot: Dort ruft keine dieser Stellen `spur.uebergang`, es entsteht an Rückgabe und Abnahme keine Übergangszeile, eine leere
Trace-ID kann dort nichts verweigern, und `./firma trace S-n` zeigt auf dem Weg unten 6 statt 8 Übergänge.
Dateiname außerhalb von test_[a-j]*.py: Suite org-plattform-2."""
import argparse
import ast
import contextlib
import functools
import io
import re
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import backlog
import cli
import integration
import kern
import prueflauf
import spur
import statuslint

WURZEL = PLATTFORMEN_ORDNER.parent
# k1: Die Ausnahmeliste ist leer. Jede Story-Stelle aus statuslint.json außer der Anlage ruft spur.uebergang.
AUSNAHMEN = {}
# Die Schreibstellen der Korrektur (Ebene story, nach zurueck oder abgenommen); integration.einarbeiten hat zwei Stellen im Register.
RS13_STELLEN = {
    ("plattformen/backlog.py", "_abnehmen"), ("plattformen/backlog.py", "extern_abnehmen_mensch"), ("plattformen/backlog.py", "zurueckgeben"),
    ("plattformen/backlog.py", "_infra_nachtrag"), ("plattformen/fachreview.py", "fachreview_abgeben"), ("plattformen/prueflauf.py", "ausfuehren"),
    ("plattformen/zaehlung.py", "nach_prueflauf"), ("plattformen/integration.py", "einarbeiten"), ("plattformen/takt.py", "_integration_zurueck"),
}
TRACE_ZEILE = re.compile(r"^(\d+) story\.uebergang (\S+) (\S+) -> (\S+) · Code (\S+) · Spur (\S+) · antwortet auf (\S+) · ")


@functools.lru_cache(maxsize=None)
def _funktionen(datei):
    """Jede Funktion der Datei mit ihrem Namen wie im Register (Klasse.methode, verschachtelt mit Punkt)."""
    ergebnis = {}

    def gehen(knoten, weg):
        for kind in ast.iter_child_nodes(knoten):
            if isinstance(kind, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if not isinstance(kind, ast.ClassDef):
                    ergebnis[".".join([*weg, kind.name])] = kind
                gehen(kind, [*weg, kind.name])
            else:
                gehen(kind, weg)

    gehen(ast.parse((WURZEL / datei).read_text(encoding="utf-8")), [])
    return ergebnis


def _aufrufe(knoten):
    """(Modul oder None, Name) jedes Aufrufs im Rumpf."""
    for k in ast.walk(knoten):
        if isinstance(k, ast.Call):
            if isinstance(k.func, ast.Name):
                yield None, k.func.id
            elif isinstance(k.func, ast.Attribute) and isinstance(k.func.value, ast.Name):
                yield k.func.value.id, k.func.attr


def ruft_spur(datei, funktion, helfer, gesehen=frozenset()):
    """Ruft die Funktion `spur.uebergang` selbst oder über einen registrierten Helfer aus statuslint.json, der es tut?"""
    knoten = _funktionen(datei).get(funktion)
    if knoten is None:
        raise AssertionError(f"Funktion fehlt: {datei}::{funktion}")
    aufrufe = list(_aufrufe(knoten))
    if ("spur", "uebergang") in aufrufe:
        return True
    for modul, name in aufrufe:
        for schluessel in helfer:
            hdatei, hname = schluessel.split("::")
            passt = hname == name and ((modul is None and hdatei == datei) or modul == Path(hdatei).stem)
            if passt and schluessel not in gesehen and ruft_spur(hdatei, hname, helfer, gesehen | {schluessel}):
                return True
    return False


class Stellen(FirmaTest):
    def test_rs13_jede_story_stelle_ruft_spur_ohne_ausnahme(self):
        """k1: Jede Story-Stelle aus statuslint.json außer der Anlage ruft spur.uebergang, die Ausnahmeliste ist leer."""
        register = statuslint.laden()
        stellen = [s for s in register["stellen"] if any(w["ebene"] == "story" and w["von"] != [None] for w in s["wege"])]
        geprueft = {(s["datei"], s["funktion"]) for s in stellen}
        self.assertLessEqual(RS13_STELLEN, geprueft, "jede Stelle der Korrektur steht im Register")
        self.assertEqual(len([s for s in stellen if (s["datei"], s["funktion"]) == ("plattformen/integration.py", "einarbeiten")]), 2)
        self.assertEqual(AUSNAHMEN, {})
        ohne = sorted({(s["datei"], s["funktion"]) for s in stellen if not ruft_spur(s["datei"], s["funktion"], tuple(register["helfer"]))})
        self.assertEqual(ohne, [])
        # Die Helfer der Korrektur selbst, damit keine Stelle den Weg über einen zweiten Aufruf doppelt schreibt
        for helfer, direkt in (("plattformen/backlog.py::rueckgabe_buchen", True), ("plattformen/prueflauf.py::_zurueckgeben", True),
                               ("plattformen/integration.py::zurueckgeben", False), ("plattformen/integration.py::_nicht_eingearbeitet", False)):
            with self.subTest(helfer=helfer):
                datei, name = helfer.split("::")
                self.assertEqual(("spur", "uebergang") in list(_aufrufe(_funktionen(datei)[name])), direkt)
                self.assertTrue(ruft_spur(datei, name, tuple(register["helfer"])))


class Spur(FirmaTest):
    def uebergaenge(self, story):
        return [e for e in self.kette() if e["art"] == "story.uebergang" and e["daten"].get("id") == story]

    def zeile(self, story):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())

    def rueckgaben(self, story):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM rueckgaben WHERE eintrag = ? ORDER BY rowid", (story,))]

    def bis_aussen(self):
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        return story

    def neue_zeile(self, story, vorher, von, nach, code):
        """Genau eine neue Zeile story.uebergang mit Code nach RS-12, nicht leerer Trace-ID und antwort_auf = spur_seq davor; spur_seq zeigt auf sie."""
        neu = self.uebergaenge(story)[len(vorher):]
        self.assertEqual(len(neu), 1, neu)
        d = neu[0]["daten"]
        self.assertEqual((d["von"], d["nach"], d["code"]), (von, nach, code))
        self.assertIn(d["code"], spur.ereignisse(von, nach), "Code = Ereignis aus uebergaenge.json")
        self.assertTrue(d["trace_id"].strip())
        self.assertTrue(vorher, "die Story hat eine vorige Übergangszeile")
        self.assertEqual(d["antwort_auf"], str(vorher[-1]["seq"]))
        self.assertEqual(d["trace_id"], vorher[-1]["daten"]["trace_id"], "die Spur bleibt")
        self.assertNotIn("art", d, "die Art der Rückgabe ist nicht der Code")
        self.assertEqual(self.zeile(story)["spur_seq"], neu[0]["seq"])
        return neu[0]

    def test_rs13_rueckgabe_schreibt_spur_code_antwort_auf(self):
        """k1, Rückgabe: zurueckgeben und die registrierten Helfer schreiben genau eine Zeile, geben den Claim frei; rueckgaben.art bleibt die Art."""
        def helfer_buchen(db, e):
            backlog.rueckgabe_buchen(db, e, "einwand", art="einwand", grund="Fachreview r", von="a1-teamcoach", ursache="bau")

        wege = (
            ("zurueckgeben", None, "sonstiges"),
            ("backlog.rueckgabe_buchen", helfer_buchen, "einwand"),
            ("prueflauf._zurueckgeben", lambda db, e: prueflauf._zurueckgeben(db, e, "Prüflauf rot", codes=["exit"]), "prueflauf"),
            ("integration.zurueckgeben", lambda db, e: integration.zurueckgeben(db, e, "Hauptzweig weiter", codes=["hauptzweig"]), "hauptzweig"),
            ("integration._nicht_eingearbeitet", lambda db, e: integration._nicht_eingearbeitet(db, e, [], integration.GRUND_OBJEKTE), "hauptzweig"),
        )
        for name, aufruf, art in wege:
            with self.subTest(weg=name):
                story = self.story_berichtet()
                vorher = self.uebergaenge(story)
                self.assertIsNotNone(self.zeile(story)["claim_agent"])
                if aufruf is None:
                    with self.als("a1-teamcoach"):
                        self.ok(backlog.zurueckgeben(story, "Nacharbeit"))
                else:
                    with kern.transaktion() as db:
                        aufruf(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())
                self.neue_zeile(story, vorher, "in_arbeit", "zurueck", "zurueckgeben")
                jetzt = self.zeile(story)
                self.assertEqual((jetzt["status"], jetzt["claim_agent"], jetzt["claim_ablauf"]), ("zurueck", None, None), "der Claim ist frei")
                self.assertEqual(self.rueckgaben(story)[-1]["art"], art)

    def test_rs13_abnahme_schreibt_spur_code_antwort_auf(self):
        """k1, Abnahme: _abnehmen (Code abnehmen) und extern_abnehmen_mensch (Begleitzeile, Code extern_abnehmen); das Feature bekommt keine Zeile."""
        story = self.bis_aussen()
        vorher = self.uebergaenge(story)
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.neue_zeile(story, vorher, "geprueft_aussen", "abgenommen", "abnehmen")
        feature = self.zeile(story)["parent"]
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(feature, messungen=self.feature_messungen(feature)))
        self.assertEqual(self.uebergaenge(feature), [], "nur Ebene story")

        extern = self.story_bereit()
        vorher = self.uebergaenge(extern)
        with self.als(None):
            self.ok(backlog.extern_abnehmen_mensch("gruender", extern, "0123abcd4567", "außerhalb gebaut"))
        self.neue_zeile(extern, vorher, "bereit", "abgenommen", "extern_abnehmen")

    def test_rs13_leere_trace_id_verweigert_rueckgabe_unveraendert(self):
        """k2: spur.uebergang mit trace_id='' auf dem Weg von zurueckgeben bzw. _abnehmen verweigert trace_id_fehlt. Status, Claim und Runde bleiben, keine
        Zeile in rueckgaben, keine Übergangszeile."""
        echt = spur.uebergang

        def leer(db, story, von, nach, code, trace_id=None):
            return echt(db, story, von, nach, code, trace_id="")

        felder = ("status", "claim_agent", "claim_instanz", "claim_ablauf", "runde", "spur", "spur_seq")
        rueckgabe = self.story_berichtet()
        abnahme = self.bis_aussen()
        for story, agent, aufruf in ((rueckgabe, "a1-teamcoach", lambda s: backlog.zurueckgeben(s, "Nacharbeit")),
                                     (abnahme, "a1-po", lambda s: backlog.abnehmen(s, messungen=self.abnahme_messungen(s)))):
            with self.subTest(story=story):
                stand = {f: self.zeile(story)[f] for f in felder}
                zeilen, rueck = self.uebergaenge(story), self.rueckgaben(story)
                with self.als(agent), mock.patch.object(spur, "uebergang", leer):
                    antwort = self.nein(aufruf(story))
                self.assertEqual(antwort["grund"], spur.TRACE_FEHLT)
                self.assertEqual({f: self.zeile(story)[f] for f in felder}, stand)
                self.assertEqual(self.rueckgaben(story), rueck)
                self.assertEqual(self.uebergaenge(story), zeilen)
                self.assertFalse([e for e in self.kette() if e["art"] in ("backlog.zurueckgeben", "backlog.abnehmen") and e["daten"].get("id") == story])
        # Gegenprobe: ohne die leere Trace-ID gehen beide Wege durch
        with self.als("a1-teamcoach"):
            self.ok(backlog.zurueckgeben(rueckgabe, "Nacharbeit"))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(abnahme, messungen=self.abnahme_messungen(abnahme)))

    def test_rs13_firma_trace_kette_ohne_luecke(self):
        """k3: Fixture-Story ohne Nachricht, Weg ziehen → bericht_abgeben → zurueckgeben → ziehen → bericht_abgeben → team_pruefung → aussen_pruefung →
        _abnehmen. `./firma trace S-n` zeigt 8 Übergangszeilen in Reihenfolge, alle mit Spur TR-<Story-ID>, jede außer der ersten antwortet auf die davor.
        Die Story ist Bestand (bereit gesetzt ohne Übergangszeile), sonst stünde die Zeile von bereit_setzen davor."""
        with mock.patch.object(spur, "uebergang"):  # Bestand: bereit ohne Übergangszeile, spur und spur_seq leer
            story = self.story_bereit()
        self.assertEqual(self.uebergaenge(story), [])
        self.assertEqual((self.zeile(story)["spur"], self.zeile(story)["spur_seq"]), ("", 0))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE vorgang = ?", (story,)).fetchone()[0], 0, "ohne Nachricht")
        for agent in ("a1-autor-1", "a1-autor-2"):
            with self.als(agent):
                fence = self.ok(backlog.ziehen(story))["fence"]
                self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["beleg.txt"]))
            if agent == "a1-autor-1":
                with self.als("a1-teamcoach"):
                    self.ok(backlog.zurueckgeben(story, "Nacharbeit"))
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))

        erwartet = [("bereit", "gezogen", "ziehen"), ("gezogen", "in_arbeit", "bericht_abgeben"), ("in_arbeit", "zurueck", "zurueckgeben"),
                    ("zurueck", "gezogen", "ziehen"), ("gezogen", "in_arbeit", "bericht_abgeben"), ("in_arbeit", "geprueft_team", "team_pruefung"),
                    ("geprueft_team", "geprueft_aussen", "aussen_pruefung"), ("geprueft_aussen", "abgenommen", "abnehmen")]
        for kennung in (story, "TR-" + story):
            with self.subTest(kennung=kennung):
                aus = io.StringIO()
                with contextlib.redirect_stdout(aus):
                    self.assertEqual(cli.trace(argparse.Namespace(kennung=kennung)), 0)
                zeilen = [TRACE_ZEILE.match(z).groups() for z in aus.getvalue().splitlines() if TRACE_ZEILE.match(z)]
                self.assertEqual(len(zeilen), 8, aus.getvalue())
                self.assertIn("8 Übergänge.", aus.getvalue())
                self.assertEqual([(z[2], z[3], z[4]) for z in zeilen], erwartet)
                self.assertEqual({(z[1], z[5]) for z in zeilen}, {(story, "TR-" + story)})
                self.assertEqual(zeilen[0][6], "-", "die erste Zeile antwortet auf nichts (Bestand)")
                self.assertEqual([z[6] for z in zeilen[1:]], [z[0] for z in zeilen[:-1]], "ohne Lücke")
                seqs = [int(z[0]) for z in zeilen]
                self.assertEqual(seqs, sorted(seqs))
