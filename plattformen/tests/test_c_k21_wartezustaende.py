"""S-734 (F-127:A-k21, H-17 Daten; AS-362): Jeder Wartezustand der Übergangstabellen von Story, Ziel und Planung trägt eine Frist in Minuten größer 0 und
eine Reaktion bei Ablauf (wecken oder eskalieren); Endzustände tragen keine Frist. Wartezustände: Story geprueft_team, geprueft_aussen, blockiert (neu) und
wartet_mensch (S-733); Ziel und Planung wartet_mensch. blockiert ist ein Zustand der Story-Tabelle mit Eingang und Ausgang, kein Ende. Werte ohne Quelle
tragen annahme true. bei_ablauf wertet erst S-735 aus.
S-734 Nachbesserung (Befund 1): Im Baum liegt S-467/S-468. blockiert schreibt allein backlog.blockieren (statuslint.json nie_geschrieben_ausser), den Ausgang
nach bereit baut S-467 als story_entsperren; die vorweggenommene Zeile entblocken entfällt. mensch_warten und mensch_entschieden (S-733) stehen in verblint.json
als offen und in verblint.OHNE_WEG. Klasse `Befunde`: org-modell grün (verblint und Statuslint ohne Befund).

Kein Code liest die neuen Zeilen außer `menschwarten` (wartet_mensch) und `takt._mensch_frist` (nur wecken); kein Schalter, keine Befugnis.
Jeder Test ist am Stand vor S-734 rot: Dort fehlt blockiert, wartezustaende nennt nur wartet_mensch mit frist_min null, und statuslint.json kennt blockiert nicht.

Dateiname in test_[a-j]*.py (Suite org-plattform)."""
import contextlib
import copy
import io
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER  # noqa: F401  (setzt sys.path)

import is_alive
import kern
import planung
import praedikate
import statuslint
import takt
import uebergaenge
import verblint

DREI = ("story", "ziel", "planung")
BL = "blockiert"
GENANNT = ("geprueft_team", "geprueft_aussen", BL)  # k1: die drei genannten Zustände der Storytabelle
REAKTIONEN = ("wecken", "eskalieren")
# Antworten zu S-734, Abschnitt 3 und 6 (Entscheidung des Gründers 03.12.): je Ebene jeder Wartezustand mit (frist_min, bei_ablauf, annahme).
SOLL = {
    "story": {"geprueft_team": (60, "wecken", True), "geprueft_aussen": (60, "wecken", True), BL: (1440, "eskalieren", False),
              "wartet_mensch": (1440, "eskalieren", True)},
    "ziel": {"wartet_mensch": (700, "eskalieren", True)},
    "planung": {"wartet_mensch": (700, "eskalieren", True)},
}
# RS-10 (S-735-E1, Korrektur der Prüfung vor dem Bau, Teil a): Empfänger je Wartezustand. offen: den Wert setzt der Gründer mit F7.
# S-762 (RS-11, geänderte Testerwartung; PL-33): blockiert trägt T-PO (Eskalation an den po_agent des Teams).
# RS-11 (Architekt 09.12., F7-Startwert; geänderte Testerwartung): geprueft_team und geprueft_aussen tragen T-PO statt offen.
EMPFAENGER_RS10 = {
    "story": {"geprueft_team": "T-PO", "geprueft_aussen": "T-PO", BL: "T-PO", "wartet_mensch": "gruender"},
    "ziel": {"wartet_mensch": "gruender"},
    "planung": {"wartet_mensch": "gruender"},
}
# festlegungen.md 1: Eingänge und Ausgänge von blockiert als (von, nach, ereignis). S-734 Nachbesserung: Den Ausgang nach bereit baut S-467 als
# story_entsperren; die vorweggenommene Zeile entblocken ohne Weg im Code entfällt (verblint: handlung_ohne_verb).
WEGE_BL = {("gezogen", BL, "blockieren"), ("in_arbeit", BL, "blockieren"), ("geprueft_team", BL, "blockieren"), ("geprueft_aussen", BL, "blockieren"),
           (BL, "bereit", "story_entsperren"), (BL, "verworfen", "verwerfen")}
# Der Schreibweg je Ereignis an blockiert, wie ihn die Quelle der Zeile nennt (S-467, Eintrag 048).
QUELLE_BL = {"blockieren": "blockieren (S-467)", "story_entsperren": "backlog.py story_entsperren (S-467", "verwerfen": "backlog.py _verwerfen (Eintrag 048)"}
# statuslint: die einzige Stelle, die blockiert schreibt (S-467), und die Stellen, die von blockiert nach bereit führen (S-467, S-468).
SCHREIBT_BL = "plattformen/backlog.py::blockieren"
AUS_BL = {"plattformen/backlog.py::story_entsperren", "plattformen/backlog.py::hindernis_ausgang"}


def endzustaende(tabelle, praedikat_daten):
    """Endzustände einer Tabelle: in `ende`, nach dem Prädikat des Endes oder ohne ausgehenden Übergang (uebergaenge_warten.json, regel_wartezustand)."""
    ende = set(tabelle["ende"])
    for zustand in tabelle["zustaende"]:
        if not any(z["von"] == zustand and z["nach"] != zustand for z in tabelle["uebergaenge"]):
            ende.add(zustand)
        elif praedikate.gilt(tabelle["ende_praedikat"], {"status": zustand}, praedikat_daten):
            ende.add(zustand)
    return ende


def wartezustand_fehler(daten, praedikat_daten):
    """Fehler als Menge von (Ebene, Fehler, Zustand). Leer heißt: k1 ist an diesen Daten erfüllt."""
    fehler = set()
    for ebene in DREI:
        tabelle = daten[ebene]
        warten = tabelle.get("wartezustaende")
        if not isinstance(warten, dict):
            fehler.add((ebene, "ohne_wartezustaende", None))
            continue
        ende = endzustaende(tabelle, praedikat_daten)
        for zustand, regel in warten.items():
            if zustand not in tabelle["zustaende"]:
                fehler.add((ebene, "kein_zustand", zustand))
                continue
            if zustand in ende:
                fehler.add((ebene, "endzustand_mit_frist", zustand))
            regel = regel if isinstance(regel, dict) else {}
            frist = regel.get("frist_min")
            if type(frist) is not int or frist <= 0:
                fehler.add((ebene, "frist_ungueltig", zustand))
            if regel.get("bei_ablauf") not in REAKTIONEN:
                fehler.add((ebene, "bei_ablauf_ungueltig", zustand))
            if type(regel.get("annahme")) is not bool:
                fehler.add((ebene, "annahme_fehlt", zustand))
    story = daten["story"]
    for zustand in GENANNT:
        if zustand not in story["zustaende"]:
            fehler.add(("story", "fehlt", zustand))
        if zustand not in (story.get("wartezustaende") or {}):
            fehler.add(("story", "ohne_frist", zustand))
    if not any(z["nach"] == BL and z["von"] not in (None, BL) for z in story["uebergaenge"]):
        fehler.add(("story", "ohne_eingang", BL))
    if not any(z["von"] == BL and z["nach"] != BL for z in story["uebergaenge"]):
        fehler.add(("story", "ohne_ausgang", BL))
    return fehler


class Pflichttest(unittest.TestCase):
    """k1: Frist und Reaktion je Wartezustand, keine Frist an einem Endzustand, blockiert mit Eingang und Ausgang; rot an einer geänderten Kopie der Daten."""

    def fehler(self, aendern=None, praedikat_daten=None):
        daten = copy.deepcopy(uebergaenge.laden())
        if aendern:
            aendern(daten)
        return wartezustand_fehler(daten, praedikat_daten or praedikate.laden())

    def test_s734_jeder_wartezustand_hat_frist_und_reaktion(self):
        self.assertEqual(self.fehler(), set())
        for ebene in DREI:
            tabelle = uebergaenge.laden()[ebene]
            ende = endzustaende(tabelle, praedikate.laden())
            with self.subTest(ebene=ebene):
                self.assertEqual(set(tabelle["wartezustaende"]), set(SOLL[ebene]), "genau die Wartezustände aus den Antworten, Abschnitt 3")
                self.assertFalse(ende & set(tabelle["wartezustaende"]), "kein Endzustand trägt eine Frist")
                self.assertIsInstance(tabelle["zustaende"], list)

    def test_s734_werte_und_annahmen_wie_entschieden(self):
        """Annahmen gekennzeichnet: alle Werte außer blockiert tragen annahme true. bei_ablauf wirkt noch nicht (S-735), eine zweite Erinnerung gibt es nicht.
        RS-10 (S-735-E1): Dazu trägt jede Zeile genau das Feld `empfaenger` aus der Korrektur (a) (`EMPFAENGER_RS10`); weitere Felder gibt es nicht."""
        for ebene in DREI:
            for zustand, (frist, reaktion, annahme) in SOLL[ebene].items():
                with self.subTest(ebene=ebene, zustand=zustand):
                    self.assertEqual(uebergaenge.laden()[ebene]["wartezustaende"][zustand], {"frist_min": frist, "bei_ablauf": reaktion, "annahme": annahme,
                                                                                              "empfaenger": EMPFAENGER_RS10[ebene][zustand]})
            with self.subTest(ebene=ebene, fall="erinnerung"):
                self.assertIsNone(takt._mensch_frist(ebene))

    def test_s734_keine_frist_fuer_gezogen_in_arbeit_und_offene_zustaende(self):
        warten = uebergaenge.laden()["story"]["wartezustaende"]
        for zustand in ("entwurf", "bereit", "gezogen", "in_arbeit", "zurueck", "abgenommen", "verworfen", "onhold"):
            with self.subTest(zustand=zustand):
                self.assertNotIn(zustand, warten)
        self.assertNotIn("entwurf", uebergaenge.laden()["ziel"]["wartezustaende"])
        self.assertNotIn("beantragt", uebergaenge.laden()["planung"]["wartezustaende"])
        self.assertIn(BL, uebergaenge.laden()["story"]["wartezustaende"])

    def test_s734_negativ_einer_der_drei_genannten_fehlt(self):
        for zustand in GENANNT:
            with self.subTest(zustand=zustand, fall="ohne_frist"):
                self.assertEqual(self.fehler(lambda d: d["story"]["wartezustaende"].pop(zustand)), {("story", "ohne_frist", zustand)})

        def ohne_blockiert(daten):
            daten["story"]["zustaende"].remove(BL)
            daten["story"]["wartezustaende"].pop(BL)
            daten["story"]["uebergaenge"] = [z for z in daten["story"]["uebergaenge"] if BL not in (z["von"], z["nach"])]
        self.assertEqual(self.fehler(ohne_blockiert), {("story", "fehlt", BL), ("story", "ohne_frist", BL), ("story", "ohne_eingang", BL),
                                                       ("story", "ohne_ausgang", BL)})

    def test_s734_negativ_frist_fehlt_oder_ist_nicht_groesser_null(self):
        for ebene, zustand in (("story", "geprueft_team"), ("story", BL), ("ziel", "wartet_mensch"), ("planung", "wartet_mensch")):
            for wert in ("fehlt", 0, -5, None, True, "60", 1.5):
                def aendern(daten, ebene=ebene, zustand=zustand, wert=wert):
                    regel = daten[ebene]["wartezustaende"][zustand]
                    if wert == "fehlt":
                        del regel["frist_min"]
                    else:
                        regel["frist_min"] = wert
                with self.subTest(ebene=ebene, zustand=zustand, wert=wert):
                    self.assertEqual(self.fehler(aendern), {(ebene, "frist_ungueltig", zustand)})

    def test_s734_negativ_bei_ablauf_fehlt_oder_ist_unbekannt(self):
        for ebene, zustand in (("story", "geprueft_aussen"), ("story", "wartet_mensch"), ("ziel", "wartet_mensch"), ("planung", "wartet_mensch")):
            for wert in ("fehlt", "anders", None, ""):
                def aendern(daten, ebene=ebene, zustand=zustand, wert=wert):
                    regel = daten[ebene]["wartezustaende"][zustand]
                    if wert == "fehlt":
                        del regel["bei_ablauf"]
                    else:
                        regel["bei_ablauf"] = wert
                with self.subTest(ebene=ebene, zustand=zustand, wert=wert):
                    self.assertEqual(self.fehler(aendern), {(ebene, "bei_ablauf_ungueltig", zustand)})

    def test_s734_negativ_regel_ist_kein_objekt_oder_ohne_annahme(self):
        self.assertEqual(self.fehler(lambda d: d["story"]["wartezustaende"].__setitem__("geprueft_team", 60)),
                         {("story", "frist_ungueltig", "geprueft_team"), ("story", "bei_ablauf_ungueltig", "geprueft_team"),
                          ("story", "annahme_fehlt", "geprueft_team")})
        self.assertEqual(self.fehler(lambda d: d["ziel"]["wartezustaende"]["wartet_mensch"].pop("annahme")), {("ziel", "annahme_fehlt", "wartet_mensch")})
        self.assertEqual(self.fehler(lambda d: d["planung"].pop("wartezustaende")), {("planung", "ohne_wartezustaende", None)})

    def test_s734_negativ_endzustand_traegt_frist(self):
        gueltig = {"frist_min": 60, "bei_ablauf": "wecken", "annahme": True}
        for ebene, zustand in (("story", "abgenommen"), ("story", "onhold"), ("ziel", "verworfen"), ("planung", "abgeschlossen")):
            with self.subTest(ebene=ebene, zustand=zustand):
                self.assertEqual(self.fehler(lambda d: d[ebene]["wartezustaende"].__setitem__(zustand, dict(gueltig))),
                                 {(ebene, "endzustand_mit_frist", zustand)})
        with self.subTest(fall="blockiert_im_ende"):
            self.assertEqual(self.fehler(lambda d: d["story"]["ende"].append(BL)), {("story", "endzustand_mit_frist", BL)})
        with self.subTest(fall="praedikat"):
            kaputt = praedikate.laden()
            kaputt["praedikate"]["story_am_ende"]["ausdruck"]["in"].append(BL)
            self.assertEqual(self.fehler(praedikat_daten=kaputt), {("story", "endzustand_mit_frist", BL)})

    def test_s734_negativ_frist_an_zustand_ausserhalb_der_tabelle(self):
        self.assertEqual(self.fehler(lambda d: d["ziel"]["wartezustaende"].__setitem__("blockiert", {"frist_min": 60, "bei_ablauf": "wecken", "annahme": True})),
                         {("ziel", "kein_zustand", BL)})

    def test_s734_negativ_blockiert_ohne_eingang(self):
        def ohne(daten):
            daten["story"]["uebergaenge"] = [z for z in daten["story"]["uebergaenge"] if z["nach"] != BL]
        self.assertEqual(self.fehler(ohne), {("story", "ohne_eingang", BL)})

    def test_s734_negativ_blockiert_ohne_ausgang(self):
        """Ohne Ausgang ist blockiert Endzustand (regel_wartezustand) und trägt dann eine Frist: beides fällt auf."""
        def ohne(daten):
            daten["story"]["uebergaenge"] = [z for z in daten["story"]["uebergaenge"] if z["von"] != BL]
        self.assertEqual(self.fehler(ohne), {("story", "ohne_ausgang", BL), ("story", "endzustand_mit_frist", BL)})


class Blockiert(unittest.TestCase):
    """k1, Teil blockiert: Zustand der Storytabelle mit den entschiedenen Eingängen und Ausgängen, kein Ende, nur in der Story, Is-alive prüft ihn nicht."""

    def test_s734_eingaenge_und_ausgaenge_wie_entschieden(self):
        wege = {(z["von"], z["nach"], z["ereignis"]) for z in uebergaenge.zeilen("story") if BL in (z["von"], z["nach"])}
        self.assertEqual(wege, WEGE_BL)
        for von, nach, ereignis in wege:
            with self.subTest(von=von, nach=nach):
                uebergaenge.pruefen("story", von, nach)
                (zeile,) = [z for z in uebergaenge.zeilen("story") if (z["von"], z["nach"], z["ereignis"]) == (von, nach, ereignis)]
                self.assertTrue(zeile["quelle"])
                self.assertIn(QUELLE_BL[ereignis], zeile["quelle"])
                self.assertNotIn("noch kein Weg im Code", zeile["quelle"], "S-467 hat die Wege gebaut")

    def test_s734_kein_ende_und_nur_in_der_story(self):
        story = uebergaenge.laden()["story"]
        self.assertIn(BL, story["zustaende"])
        self.assertNotIn(BL, story["ende"])
        self.assertFalse(praedikate.gilt("story_am_ende", {"status": BL}))
        self.assertNotIn(BL, planung.ENDE)
        for ebene in ("ziel", "planung"):
            with self.subTest(ebene=ebene):
                self.assertNotIn(BL, uebergaenge.zustaende(ebene))
        self.assertIn(BL, is_alive.laden()["nicht_geprueft"])
        self.assertNotIn(BL, is_alive.laden()["erwartet"])

    def test_s734_negativ_kein_weg_nach_onhold_und_nicht_direkt_abnehmbar(self):
        self.assertIn(BL, uebergaenge.zustaende("story"), "sonst prüfte der Test nur einen unbekannten Zustand")
        for nach in ("onhold", "abgenommen", "gezogen", "in_arbeit", "geprueft_team", "geprueft_aussen", "zurueck", "wartet_mensch"):
            with self.subTest(nach=nach), self.assertRaises(kern.Verweigert) as r:
                uebergaenge.pruefen("story", BL, nach)
            self.assertEqual(r.exception.grund, "uebergang_nicht_erlaubt")
        for von in ("entwurf", "bereit", "zurueck", "abgenommen", "verworfen", "onhold", "wartet_mensch", None):
            with self.subTest(von=von), self.assertRaises(kern.Verweigert) as r:
                uebergaenge.pruefen("story", von, BL)
            self.assertEqual(r.exception.grund, "uebergang_nicht_erlaubt")


class Statuslint(unittest.TestCase):
    """Qualität: Statuslint ohne Befund; blockiert schreibt allein backlog.blockieren (S-467, nie_geschrieben_ausser), jede weitere Stelle macht den Lint rot."""

    def test_s734_statuslint_ohne_befund_und_blockiert_nie_geschrieben(self):
        register = statuslint.laden()
        self.assertIn(BL, register["nie_geschrieben"])
        self.assertIn("S-467", register["nie_geschrieben"][BL])
        self.assertEqual({f"{s['datei']}::{s['funktion']}" for s in register["stellen"] for w in s["wege"] if w["nach"] == BL}, {SCHREIBT_BL})
        self.assertEqual(register["nie_geschrieben_ausser"][BL], [SCHREIBT_BL])
        self.assertEqual(statuslint.pruefen(), [])

    def test_s734_negativ_schreibweg_nach_blockiert_macht_den_lint_rot(self):
        register = copy.deepcopy(statuslint.laden())
        next(s for s in register["stellen"] if s["funktion"] == "bericht_abgeben")["wege"][0]["nach"] = BL
        befunde = statuslint.statuswechsel(register=register)
        self.assertIn(("nie_geschrieben_wird_geschrieben", BL), {(b["art"], b.get("zustand")) for b in befunde})


class Befunde(unittest.TestCase):
    """S-734 Nachbesserung, Befund 1 der unabhängigen Prüfung: org-modell grün. Jedes Ereignis der Übergangstabellen hat seine Zeile in verblint.json, und der
    Statuslint kennt den Schreibweg nach blockiert aus S-467."""

    WARTEN = ("ereignis:mensch_warten", "ereignis:mensch_entschieden")

    def test_s734_befund_verblint_ohne_befund(self):
        """Rot am alten Stand: entblocken, mensch_warten und mensch_entschieden ergeben handlung_ohne_verb, verblint.main() gibt 1."""
        self.assertEqual(verblint.pruefen(), [])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(verblint.main(), 0)

    def test_s734_befund_jedes_ereignis_an_blockiert_und_wartet_mensch_hat_seine_zeile(self):
        register = {z["handlung"]: z for z in verblint.laden()["handlungen"]}
        ereignisse = {z["ereignis"] for ebene in DREI for z in uebergaenge.zeilen(ebene) if {BL, "wartet_mensch"} & {z["von"], z["nach"]}}
        self.assertEqual(ereignisse, {"blockieren", "story_entsperren", "verwerfen", "mensch_warten", "mensch_entschieden"})
        self.assertNotIn("entblocken", {z["ereignis"] for z in uebergaenge.zeilen("story")}, "kein Ereignis ohne Weg neben story_entsperren")
        for ereignis in ereignisse:
            with self.subTest(ereignis=ereignis):
                self.assertIn(f"ereignis:{ereignis}", register)
        for handlung in self.WARTEN:
            with self.subTest(handlung=handlung):
                zeile = register[handlung]
                self.assertIn(handlung, verblint.OHNE_WEG)
                self.assertEqual((zeile["verb"], zeile["verb_art"], zeile["einstieg"], zeile["sender"]), ("", "offen", "", []))
                self.assertTrue(zeile["grund"].startswith("Kein Weg im Code"))
        self.assertEqual(verblint.OHNE_WEG, {"ereignis:konsequenz_onhold", *self.WARTEN})
        self.assertEqual(register["ereignis:blockieren"]["verb_art"], "werkzeug", "blockieren hat seinen Weg (S-467) und steht nicht in OHNE_WEG")

    def test_s734_befund_negativ_ereignis_ohne_zeile_oder_ohne_grund(self):
        """Fehlt eine der neuen Zeilen oder ihr Grund, ist das ein Befund; eine offene Zeile außerhalb von OHNE_WEG auch."""
        basis = verblint.laden()
        for handlung in (*self.WARTEN, "ereignis:blockieren", "ereignis:story_entsperren"):
            with self.subTest(handlung=handlung, fall="ohne_zeile"):
                r = copy.deepcopy(basis)
                r["handlungen"] = [z for z in r["handlungen"] if z["handlung"] != handlung]
                self.assertEqual([(b["art"], b["ort"]) for b in verblint.verben(register=r)], [("handlung_ohne_verb", handlung)])
        for handlung in self.WARTEN:
            with self.subTest(handlung=handlung, fall="ohne_grund"):
                r = copy.deepcopy(basis)
                next(z for z in r["handlungen"] if z["handlung"] == handlung)["grund"] = ""
                self.assertEqual({(b["art"], b["ort"]) for b in verblint.verben(register=r)},
                                 {("handlung_ohne_verb", handlung), ("nachricht_ohne_grund", handlung)})
        with mock.patch.object(verblint, "OHNE_WEG", frozenset({"ereignis:konsequenz_onhold"})):
            self.assertEqual({(b["art"], b["ort"]) for b in verblint.verben()}, {("handlung_ohne_verb", h) for h in self.WARTEN},
                             "eine offene Zeile außerhalb von OHNE_WEG ist ein Befund")

    def test_s734_befund_statuslint_kennt_den_schreibweg_aus_s467(self):
        """Rot am alten Stand: nie_geschrieben nannte blockiert ohne Ausnahme, backlog.blockieren schreibt ihn (nie_geschrieben_wird_geschrieben)."""
        register = statuslint.laden()
        self.assertEqual(statuslint.statuswechsel(), [])
        alt = copy.deepcopy(register)
        del alt["nie_geschrieben_ausser"][BL]
        self.assertEqual([(b["art"], b.get("zustand")) for b in statuslint.statuswechsel(register=alt)], [("nie_geschrieben_wird_geschrieben", BL)])
        aus = {f"{s['datei']}::{s['funktion']}" for s in register["stellen"] for w in s["wege"] if BL in w["von"]}
        self.assertEqual(aus, AUS_BL | {"plattformen/backlog.py::_verwerfen"})
        for von, nach in ((BL, "bereit"), (BL, "verworfen")):
            with self.subTest(von=von, nach=nach):
                self.assertTrue(uebergaenge.erlaubt("story", von, nach))


if __name__ == "__main__":
    unittest.main()
