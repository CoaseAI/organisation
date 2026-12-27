"""RS-10 (S-735-E1, OPL-103 a, BF-397; Neuschnitt T-101, Korrektur der Prüfung vor dem Bau): Empfänger je Wartezustand als Daten, ohne das Verhalten zu
ändern. `uebergaenge.json` trägt je Wartezustand das Feld `empfaenger` (gruender, T-PO, E-PO, Stab oder offen), `uebergaenge_warten.json` je Zustand mit warten
true `empfaenger: wartender` und oben `naechste_stelle` (Gruender: Stab, Architekt: zweite_meldung, Sparring: offen, seit S-765 Stab; gültig bei eskalieren). Der Takt liest beides
(`takt._wartefrist_weitere`, `takt._wartefrist_senden`), der Statuslint meldet einen Wartezustand mit Frist ohne gültiges Feld
(`wartezustand_ohne_empfaenger`) und zeigt offene als Hinweis, ohne rot zu werden.

Der Schalter `wartefrist_auswerten` ist ausgeliefert aus; die Tests der Klasse `Takt` schalten ihn nur in der Fixture ein (laufzeit/modell.json).
Jeder Test ist am Stand vor RS-10 rot: Dort fehlen das Feld `empfaenger`, `naechste_stelle`, `statuslint.empfaenger_befunde` und
`statuslint.empfaenger_offen`; `_wartefrist_weitere` setzt `an` immer leer, und `_wartefrist_senden` schickt Gruender fest an den Stab.

Dateiname in test_[k-z]*.py (Suite org-plattform-2)."""
import contextlib
import copy
import io
import json
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER  # noqa: F401  (setzt sys.path)
from test_wartefrist import ARCHITEKT, ESKALATION, NOTIZ, STAB, Grundlage

import statuslint
import uebergaenge
import uebergaenge_warten

BEFUND = "wartezustand_ohne_empfaenger"
# Werte aus der Korrektur (a) und (b): je Wartezustand mit Frist der Empfänger. S-762 (RS-11, geänderte Testerwartung): blockiert trägt T-PO.
# RS-11 (Architekt 09.12., F7-Startwert; geänderte Testerwartung): geprueft_team und geprueft_aussen tragen T-PO statt offen.
SOLL_UEBERGAENGE = {("story", "geprueft_team"): "T-PO", ("story", "geprueft_aussen"): "T-PO", ("story", "blockiert"): "T-PO",
                    ("story", "wartet_mensch"): "gruender", ("ziel", "wartet_mensch"): "gruender", ("planung", "wartet_mensch"): "gruender"}
SOLL_WARTEN = {("aussenschritt", "anfrage"): "wartender", ("aussenschritt", "in_arbeit"): "wartender", ("freigabe", "offen"): "wartender",
               ("termin", "angefragt"): "wartender", ("termin", "laeuft"): "wartender"}
SOLL_STELLE = {"gruender": "Stab", "architekt": "zweite_meldung", "sparring": "Stab"}  # S-765 (geänderte Testerwartung): Wert des Gründers zu F7 gesetzt, Gruender 11.12.2026
OFFEN = set()  # RS-11 (geänderte Testerwartung): kein Wartezustand mehr mit empfaenger offen, also kein Hinweis empfaenger_offen


def main_lauf():
    """`statuslint.main()` mit aufgefangener Ausgabe: (Exit-Code, Zeilen)."""
    puffer = io.StringIO()
    with contextlib.redirect_stdout(puffer):
        code = statuslint.main()
    return code, puffer.getvalue().splitlines()


class Daten(unittest.TestCase):
    """k1 und k2: das Feld je Wartezustand mit Frist, und der Lint meldet sein Fehlen."""

    def test_rs10_jeder_wartezustand_mit_frist_hat_empfaenger(self):
        """k1: Gezählt direkt über beide Dateien (nicht über den Lint): 0 Wartezustände mit Frist ohne gültiges `empfaenger`; die Werte sind die aus (a)
        und (b), dazu `naechste_stelle`. Der Lint sieht dieselben elf Zustände und meldet nichts."""
        daten, warten = uebergaenge.laden(), uebergaenge_warten.laden()
        gesehen, ohne = {}, []
        for ebene in uebergaenge.EBENEN:
            for zustand, regel in daten[ebene]["wartezustaende"].items():
                self.assertIn("frist_min", regel)
                gesehen[(ebene, zustand)] = regel.get("empfaenger")
                if regel.get("empfaenger") not in uebergaenge.EMPFAENGER:
                    ohne.append(("uebergaenge.json", ebene, zustand))
        self.assertEqual(gesehen, SOLL_UEBERGAENGE)
        gesehen = {}
        for name, tabelle in warten["tabellen"].items():
            for zustand, regel in tabelle["zustaende"].items():
                if regel["warten"]:
                    gesehen[(name, zustand)] = regel.get("empfaenger")
                    if regel.get("empfaenger") not in uebergaenge_warten.EMPFAENGER:
                        ohne.append(("uebergaenge_warten.json", name, zustand))
                else:
                    self.assertNotIn("empfaenger", regel, "ein Zustand ohne Warten hat keinen Empfänger")
        self.assertEqual(gesehen, SOLL_WARTEN)
        self.assertEqual(ohne, [], "0 Wartezustände mit Frist ohne gültiges empfaenger")
        self.assertEqual(warten["naechste_stelle"], SOLL_STELLE)
        # S-763 (geänderte Testerwartung): `sparring` ist ein gültiger Wert (wartet_mensch, der nur auf das Sparring wartet); ausgeliefert trägt ihn kein Zustand.
        self.assertEqual(uebergaenge.EMPFAENGER, ("gruender", "T-PO", "E-PO", "Stab", "offen", "sparring"))
        self.assertEqual(len(statuslint._wartezustaende()), len(SOLL_UEBERGAENGE) + len(SOLL_WARTEN))
        self.assertEqual(statuslint.empfaenger_befunde(), [])

    def test_rs10_lint_meldet_wartezustand_ohne_empfaenger(self):
        """k2 (Negativtest): Eine Kopie der Daten ohne das Feld (je eine Zeile in beiden Dateien) ergibt den Befund, und statuslint endet mit 1. Ein
        ungültiger Wert ist ebenso ein Befund, ein Endzustand ohne Frist nie. Der Name ist nicht `empfaenger_fehlt` (verblint)."""
        daten, warten = copy.deepcopy(uebergaenge.laden()), copy.deepcopy(uebergaenge_warten.laden())
        del daten["story"]["wartezustaende"]["blockiert"]["empfaenger"]
        del warten["tabellen"]["termin"]["zustaende"]["laeuft"]["empfaenger"]
        befunde = statuslint.empfaenger_befunde(daten, warten)
        self.assertEqual([(b["art"], b["ort"], b["wert"]) for b in befunde],
                         [(BEFUND, "uebergaenge.json:story.blockiert", None), (BEFUND, "uebergaenge_warten.json:termin.laeuft", None)])
        self.assertNotEqual(BEFUND, "empfaenger_fehlt")
        for wert in ("niemand", "", None, "wartender", ["gruender"], "Gruender"):
            with self.subTest(datei="uebergaenge.json", wert=wert):
                kopie = copy.deepcopy(uebergaenge.laden())
                kopie["ziel"]["wartezustaende"]["wartet_mensch"]["empfaenger"] = wert
                self.assertEqual([b["ort"] for b in statuslint.empfaenger_befunde(kopie)], ["uebergaenge.json:ziel.wartet_mensch"])
        for wert in ("offen", "gruender", "Stab", "", None):
            with self.subTest(datei="uebergaenge_warten.json", wert=wert):
                kopie = copy.deepcopy(uebergaenge_warten.laden())
                kopie["tabellen"]["freigabe"]["zustaende"]["offen"]["empfaenger"] = wert
                self.assertEqual([b["ort"] for b in statuslint.empfaenger_befunde(warten=kopie)], ["uebergaenge_warten.json:freigabe.offen"])
        kopie = copy.deepcopy(uebergaenge_warten.laden())
        self.assertNotIn("empfaenger", kopie["tabellen"]["freigabe"]["zustaende"]["erteilt"])
        self.assertEqual(statuslint.empfaenger_befunde(warten=kopie), [], "ein Endzustand ohne Frist braucht keinen Empfänger")
        with mock.patch.object(uebergaenge, "laden", return_value=daten), mock.patch.object(uebergaenge_warten, "laden", return_value=warten):
            self.assertEqual([b["ort"] for b in statuslint.pruefen() if b["art"] == BEFUND],
                             ["uebergaenge.json:story.blockiert", "uebergaenge_warten.json:termin.laeuft"])
            code, zeilen = main_lauf()
        self.assertEqual(code, 1)
        self.assertEqual(sum(1 for z in zeilen if BEFUND in z), 2)
        self.assertEqual(zeilen[-1], "statuslint: 2 Befunde")


class Takt(Grundlage):
    """k3 und k4 über den Takt, mit eingeschaltetem Schalter (nur in der Fixture)."""

    def setUp(self):
        super().setUp()
        self.schalten({"ein": True})

    def test_rs10_offen_sendet_nichts_lint_hinweis_exit_0(self):
        """k3: RS-11 (geänderte Testerwartung): geprueft_team und geprueft_aussen stehen auf T-PO; diese Fixture setzt `wartefrist_rolle_wecken` nicht (aus).
        Nach Ablauf je genau einmal REFUSED empfaenger_fehlt, keine Nachricht. S-762 (geänderte Testerwartung): blockiert steht auf T-PO und eskaliert einmal
        an den T-PO des Teams (a1-po), kein empfaenger_fehlt.
        Gegenprobe aus den Daten: Mit empfaenger gruender geht dieselbe Frist (wecken) als Kenntnis an Gruender. Ausgeliefert zeigt der Lint keinen Hinweis mehr
        (RS-11) und endet mit 0; ein Zustand mit offen in einer Kopie der Daten erscheint weiter als Hinweis."""
        self.eintrag("S-1", status="geprueft_team", alt=60)
        self.eintrag("S-2", status="geprueft_aussen", alt=60)
        self.eintrag("S-3", status="blockiert", alt=1440)
        self.assertEqual([(g["id"], g["an"]) for g in self.auswerten()], [("S-3", "a1-po")])
        self.assertEqual(self.auswerten(), [])
        self.assertEqual((self.post(), self.gemeldet(), self.eskalationen()),
                         ([("takt", "a1-po", ESKALATION, "wartefrist:S-3:blockiert")], [("S-3", "blockiert", "eskalieren", "a1-po")],
                          [("S-3", "wartefrist")]))
        self.assertEqual(sorted(self.verweigert()), [("S-1", "empfaenger_fehlt"), ("S-2", "empfaenger_fehlt")])
        daten = copy.deepcopy(uebergaenge.laden())
        daten["story"]["wartezustaende"]["geprueft_team"]["empfaenger"] = "gruender"
        self.eintrag("S-4", status="geprueft_team", alt=60)
        with mock.patch.object(uebergaenge, "laden", return_value=daten):
            self.assertEqual([(g["id"], g["an"]) for g in self.auswerten()], [("S-4", "gruender")])
        self.assertEqual(self.post()[1:], [("takt", "gruender", NOTIZ, "wartefrist:S-4:geprueft_team")], "das Feld bestimmt den Empfänger")
        self.assertEqual({h["ort"] for h in statuslint.empfaenger_offen()}, OFFEN)
        self.assertEqual(statuslint.empfaenger_befunde(), [], "offen ist ein gültiger Wert, kein Befund")
        code, zeilen = main_lauf()
        hinweise = [json.loads(z) for z in zeilen if z.startswith("{") and '"hinweis"' in z]
        self.assertEqual(code, 0)
        self.assertEqual({h["ort"] for h in hinweise}, OFFEN)
        self.assertEqual({h["hinweis"] for h in hinweise}, set(), "RS-11: ausgeliefert kein Hinweis empfaenger_offen mehr")
        self.assertEqual(zeilen[-1], "statuslint: 0 Befunde")
        kopie = copy.deepcopy(uebergaenge.laden())
        kopie["story"]["wartezustaende"]["geprueft_team"]["empfaenger"] = "offen"
        self.assertEqual([(h["hinweis"], h["ort"]) for h in statuslint.empfaenger_offen(kopie)],
                         [("empfaenger_offen", "uebergaenge.json:story.geprueft_team")], "offen bleibt ein Hinweis")

    def test_rs10_naechste_stelle_aus_daten(self):
        """k4: Die nächste Stelle kommt aus den Daten. Mit naechste_stelle.gruender offen endet die Eskalation der Freigabe (offen, 700, eskalieren) einmal in
        REFUSED empfaenger_fehlt statt beim Stab; ebenso mit naechste_stelle.architekt offen ein Außenschritt in_arbeit beim Architekten. Gegenprobe mit
        den ausgelieferten Daten: an den Stab bzw. zweite Meldung an den Architekten."""
        daten = copy.deepcopy(uebergaenge_warten.laden())
        daten["naechste_stelle"]["gruender"] = "offen"
        daten["naechste_stelle"]["architekt"] = "offen"
        self.freigabe("A-1", alt=700)
        self.aussenschritt("AS-1", alt=700, status="in_arbeit", bediener=ARCHITEKT)
        with mock.patch.object(uebergaenge_warten, "laden", return_value=daten):
            for _ in range(2):
                self.assertEqual(self.auswerten(), [])
        self.assertEqual((self.post(), self.eskalationen()), ([], []))
        self.assertEqual(sorted(self.verweigert()), [("A-1", "empfaenger_fehlt"), ("AS-1", "empfaenger_fehlt")])
        del daten["naechste_stelle"]
        self.freigabe("A-2", alt=700)
        with mock.patch.object(uebergaenge_warten, "laden", return_value=daten):
            self.assertEqual(self.auswerten(), [], "ohne Tabelle keine Stelle")
        self.assertEqual(self.verweigert()[-1], ("A-2", "empfaenger_fehlt"))
        self.freigabe("A-3", alt=700)
        self.aussenschritt("AS-2", alt=700, status="in_arbeit", bediener=ARCHITEKT)
        self.auswerten()
        self.assertEqual(sorted(self.post()), [("takt", STAB, ESKALATION, "wartefrist:A-3:offen"), ("takt", ARCHITEKT, NOTIZ, "wartefrist:AS-2:in_arbeit")])


if __name__ == "__main__":
    unittest.main()
