"""Prüfermodus: Er zählt Handlungen mit Akteur Mensch und Nachrichten ohne Trace-ID oder Code; ein Negativfall zählt genau 1."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import kern
import pruefermodus


def _zeile(agent, art_akteur="agent"):
    return {"agent": agent, "art_akteur": art_akteur, "art": "x.y", "ergebnis": "DECIDED"}


def _nachricht(trace="T-1", code="info.status"):
    """Zeile in der Form der Tabelle `nachrichten` (bus.py): Spur ist `vorgang`."""
    return {"id": "N-1", "von": "o1-po", "an": "o1-po", "code": code, "decke": "auto", "vorgang": trace, "frist": "",
            "fingerprint": "f", "status": "offen", "inhalt": None, "extern": 0, "erstellt": "2026-11-25T00:00:00+00:00"}


class K1Pruefermodus(unittest.TestCase):
    def test_k1_pruefermodus_sauberer_durchlauf_zaehlt_null(self):
        eintraege = [_zeile("o1-po"), _zeile("plattform", "plattform"), _zeile("stub-fachreviewer")]
        ergebnis = pruefermodus.zaehlen(eintraege, [_nachricht(), _nachricht("T-2", "info.ende")])
        self.assertEqual(ergebnis, {"handlungen_mensch": 0, "nachrichten_ohne_spur": 0, "ok": True})

    def test_k1_pruefermodus_leere_eingabe_zaehlt_null(self):
        self.assertEqual(pruefermodus.zaehlen([], [])["handlungen_mensch"], 0)

    def test_k1_pruefermodus_negativ_architekt_zaehlt_genau_eins(self):
        ergebnis = pruefermodus.zaehlen([_zeile("o1-po"), _zeile("unternehmensarchitekt")], [])
        self.assertEqual(ergebnis["handlungen_mensch"], 1)
        self.assertFalse(ergebnis["ok"])

    def test_k1_pruefermodus_negativ_jeder_mensch_aus_kern_zaehlt_genau_eins(self):
        for name in kern.MENSCHEN:
            for agent, art in ((name, "agent"), (f"mensch:{name}", "mensch")):
                with self.subTest(agent=agent):
                    self.assertEqual(pruefermodus.zaehlen([_zeile("o1-po"), _zeile(agent, art)], [])["handlungen_mensch"], 1)

    def test_k1_pruefermodus_art_akteur_mensch_zaehlt(self):
        self.assertEqual(len(pruefermodus.handlungen_mensch([_zeile("irgendwer", "mensch")])), 1)

    def test_k1_pruefermodus_fuer_mensch_zaehlt_nicht(self):
        zeile = {**_zeile("o1-po"), "fuer": "mensch:gruender"}
        self.assertEqual(pruefermodus.zaehlen([zeile], [])["handlungen_mensch"], 0)

    def test_k1_pruefermodus_negativ_nachricht_ohne_trace_zaehlt_genau_eins(self):
        self.assertEqual(pruefermodus.zaehlen([], [_nachricht(), _nachricht(trace="")])["nachrichten_ohne_spur"], 1)
        self.assertEqual(pruefermodus.zaehlen([], [_nachricht(trace=None)])["nachrichten_ohne_spur"], 1)

    def test_k1_pruefermodus_negativ_nachricht_ohne_code_zaehlt_genau_eins(self):
        self.assertEqual(pruefermodus.zaehlen([], [_nachricht(code="  ")])["nachrichten_ohne_spur"], 1)
        self.assertEqual(pruefermodus.zaehlen([], [{"id": "N-2", "vorgang": "T-9"}])["nachrichten_ohne_spur"], 1)

    def test_k1_pruefermodus_nachricht_ohne_beides_zaehlt_einmal(self):
        self.assertEqual(pruefermodus.zaehlen([], [{"id": "N-3"}])["nachrichten_ohne_spur"], 1)

    def test_k1_pruefermodus_aendert_die_eingabe_nicht(self):
        eintraege, nachrichten = [_zeile("gruender", "mensch")], [{"id": "N-4"}]
        vorher = (repr(eintraege), repr(nachrichten))
        pruefermodus.zaehlen(eintraege, nachrichten)
        self.assertEqual((repr(eintraege), repr(nachrichten)), vorher)


# S-481 (k1-Beginn Teil): die feste Reihenfolge vor der Planfreigabe, mit der blinden Prüfung, über Kettenzeilen von Hand.
PLAN, ZIEL, HASH = "PL-1", "Z-1", "a" * 64


def _k(seq, zeilenart, entscheid="DECIDED", **daten):
    """Kettenzeile von Hand. Die Zeilenart heißt hier nicht `art`, weil die Daten selbst ein Feld `art` tragen (etwa die Art der Freigabe)."""
    return {"seq": seq, "art": zeilenart, "ergebnis": entscheid, "agent": "plattform", "art_akteur": "plattform", "daten": daten}


def _zielfreigabe(seq):
    return _k(seq, "freigabe.erteilen", id="A-1", art="ziel", gegenstand={"eintrag": ZIEL})


def _start(seq):
    return _k(seq, "planung.starten", planung=PLAN, ziele=[ZIEL])


def _blind(seq, ergebnis="bestanden", plan_hash=HASH, zeile="DECIDED"):
    return _k(seq, "planung.pruefung", zeile, id=f"PP-{seq}", planung=PLAN, plan_hash=plan_hash, eingabe_sha256="e" * 64, ergebnis=ergebnis)


def _go(seq):
    return _k(seq, "planung.go_vorab", planung=PLAN)


def _planfreigabe(seq):
    return _k(seq, "freigabe.erteilen", id="A-9", art="planung", gegenstand={"planung": PLAN, "plan_hash": HASH})


class S481BeginnReihenfolge(unittest.TestCase):
    def beginn(self, *zeilen):
        kette = sorted(zeilen, key=lambda z: z["seq"])
        freigabe = next(z for z in kette if z["art"] == "freigabe.erteilen" and z["daten"].get("art") == "planung")
        return pruefermodus.beginn_reihenfolge(kette, ZIEL, freigabe)

    def test_s481_k1_beginn_reihenfolge_mit_blinder_pruefung(self):
        b = self.beginn(_zielfreigabe(1), _start(2), _blind(3), _go(4), _planfreigabe(5))
        self.assertEqual(b["schritte"], [["Zielfreigabe", 1], ["Planungsstart", 2], ["blinde Prüfung", 3], ["Go vorab", 4]])
        self.assertEqual((b["reihenfolge_verletzt"], b["fehlt"]), ([], []))

    def test_s481_k1_beginn_negativ_go_vorab_vor_der_blinden_pruefung_verletzt(self):
        b = self.beginn(_zielfreigabe(1), _start(2), _go(3), _blind(4), _planfreigabe(5))
        self.assertEqual((b["reihenfolge_verletzt"], b["fehlt"]), (["Go vorab"], []))

    def test_s481_k1_beginn_negativ_blinde_pruefung_vor_dem_planungsstart_verletzt(self):
        b = self.beginn(_zielfreigabe(1), _blind(2), _start(3), _go(4), _planfreigabe(5))
        self.assertEqual((b["reihenfolge_verletzt"], b["fehlt"]), (["blinde Prüfung"], []))

    def test_s481_k1_beginn_negativ_nur_bestanden_zum_plan_hash_und_entschieden_gilt(self):
        """Nicht bestanden, zu einem anderen Plan-Hash oder verweigert: Die blinde Prüfung fehlt, und ohne sie verletzt das Go vorab nichts."""
        for blind in (_blind(3, ergebnis="nicht_bestanden"), _blind(3, plan_hash="b" * 64), _blind(3, zeile="REFUSED")):
            with self.subTest(blind=blind):
                b = self.beginn(_zielfreigabe(1), _start(2), blind, _go(4), _planfreigabe(5))
                self.assertEqual((b["reihenfolge_verletzt"], b["fehlt"]), ([], ["blinde Prüfung"]))

    def test_s481_k1_beginn_negativ_zeilen_nach_der_planfreigabe_zaehlen_nicht(self):
        b = self.beginn(_zielfreigabe(1), _start(2), _planfreigabe(3), _blind(4), _go(5))
        self.assertEqual((b["reihenfolge_verletzt"], b["fehlt"]), ([], ["blinde Prüfung", "Go vorab"]))

    def test_s481_k1_beginn_planung_ohne_go_vorab_fehlt_nur_es(self):
        b = self.beginn(_zielfreigabe(1), _start(2), _blind(3), _planfreigabe(4))
        self.assertEqual((b["reihenfolge_verletzt"], b["fehlt"]), ([], ["Go vorab"]))

    def test_s481_k1_beginn_aendert_die_eingabe_nicht(self):
        kette = [_zielfreigabe(1), _start(2), _blind(3), _go(4), _planfreigabe(5)]
        vorher = repr(kette)
        pruefermodus.beginn_reihenfolge(kette, ZIEL, kette[-1])
        self.assertEqual(repr(kette), vorher)


if __name__ == "__main__":
    unittest.main()
