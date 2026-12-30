"""S-733 (Z-38 A-k21, D-6; F-127, AS-362): wartet_mensch ist in den Übergangstabellen von Story, Ziel und Planung ein eigener Zustand neben onhold, kein Ende,
mit Eingang und Ausgang (Entscheidung des Gründers 03.12., E1). Im Wartezustand startet die Plattform keinen Stufenlauf an T-PO, E-PO oder Stab (Is-alive,
`eskalation.eskalieren`, `eskalation.weiterstufen`, Stufen der Außenschritte, Zielvorgang) und erinnert stattdessen den Gründer (`takt._mensch_erinnern`).

Kein Code setzt den Zustand; die Tests setzen ihn direkt in der Testdatenbank. Die Frist der zweiten Erinnerung ist ein Wert des Gründers, ausgeliefert leer;
die Positivtests setzen sie nur in der Fixture. Jeder Test ist am Stand vor S-733 rot: Dort fehlt wartet_mensch in allen drei Tabellen, `menschwarten.wartet` und
`takt._mensch_erinnern` gibt es nicht, und die Stufen laufen an den Rollen.

Dateiname in test_[a-j]*.py (Suite org-plattform)."""
import copy
import json
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest
from test_is_alive_eskalation import Grundlage as IsAliveGrundlage
from test_menschwarten import Grundlage as AussenGrundlage
from test_staffel import Uhr

import bus
import eskalation
import is_alive
import kern
import menschwarten
import praedikate
import statuslint
import takt
import uebergaenge
import zielphase

WM = "wartet_mensch"
DREI = ("story", "ziel", "planung")
CODE = "delegate.task.done"  # Antwortcode der Fixture, wie in test_c_k14_eskalation
STAB_ESKALATION = (kern.STAB_AGENT, "escalation.raise", "ask")
# E1 (Entscheidung des Gründers 03.12.): je Ebene alle Zeilen mit wartet_mensch als (von, nach, ereignis).
WEGE = {
    "story": {("gezogen", WM, "mensch_warten"), ("in_arbeit", WM, "mensch_warten"), (WM, "bereit", "mensch_entschieden"), (WM, "verworfen", "verwerfen")},
    "ziel": {("bereit", WM, "mensch_warten"), (WM, "bereit", "mensch_entschieden"), (WM, "verworfen", "verwerfen")},
    "planung": {("freigegeben", WM, "mensch_warten"), (WM, "freigegeben", "mensch_entschieden")},
}


def vor(minuten):
    return (kern.jetzt() - timedelta(minutes=minuten)).isoformat(timespec="seconds")


def wartet_mensch_fehler(daten, praedikat_daten):
    """Fehler je Tabelle als (Ebene, Fehler). Leer heißt: wartet_mensch ist Zustand, kein Ende, hat Eingang und Ausgang."""
    fehler = []
    for ebene in DREI:
        tabelle = daten[ebene]
        if WM not in tabelle["zustaende"]:
            fehler.append((ebene, "fehlt"))
        if WM in tabelle["ende"] or praedikate.gilt(tabelle["ende_praedikat"], {"status": WM}, praedikat_daten):
            fehler.append((ebene, "endzustand"))
        if not any(z["nach"] == WM and z["von"] not in (None, WM) for z in tabelle["uebergaenge"]):
            fehler.append((ebene, "ohne_eingang"))
        if not any(z["von"] == WM and z["nach"] != WM for z in tabelle["uebergaenge"]):
            fehler.append((ebene, "ohne_ausgang"))
    return fehler


class Tabellen(unittest.TestCase):
    """k1, Teil Tabellen: eigener Zustand neben onhold, kein Ende, mindestens ein Eingang und ein Ausgang."""

    def fehler(self, aendern=None, praedikat_daten=None):
        daten = copy.deepcopy(uebergaenge.laden())
        if aendern:
            aendern(daten)
        return wartet_mensch_fehler(daten, praedikat_daten or praedikate.laden())

    def test_s733_wartet_mensch_ist_eigener_zustand_aller_drei_tabellen(self):
        self.assertEqual(self.fehler(), [])
        for ebene in DREI:
            tabelle = uebergaenge.laden()[ebene]
            with self.subTest(ebene=ebene):
                self.assertIn("onhold", tabelle["ende"], "onhold bleibt Endzustand daneben")
                self.assertNotIn(WM, tabelle["ende"])
                self.assertFalse(praedikate.gilt(tabelle["ende_praedikat"], {"status": WM}))

    def test_s733_eingang_und_rueckkehr_wie_entschieden(self):
        for ebene in DREI:
            with self.subTest(ebene=ebene):
                wege = {(z["von"], z["nach"], z["ereignis"]) for z in uebergaenge.zeilen(ebene) if WM in (z["von"], z["nach"])}
                self.assertEqual(wege, WEGE[ebene])
                for von, nach, ereignis in wege:
                    uebergaenge.pruefen(ebene, von, nach)
                    if ereignis != "verwerfen":
                        quelle = next(z["quelle"] for z in uebergaenge.zeilen(ebene) if (z["von"], z["nach"]) == (von, nach))
                        self.assertIn(f"menschwarten.py {ereignis} (S-1758)", quelle)

    def test_s733_negativ_kein_uebergang_zwischen_onhold_und_wartet_mensch(self):
        for ebene in DREI:
            self.assertIn(WM, uebergaenge.zustaende(ebene))
            for von, nach in (("onhold", WM), (WM, "onhold"), (WM, "abgenommen"), (WM, "abgeschlossen")):
                if nach not in uebergaenge.zustaende(ebene):
                    continue
                with self.subTest(ebene=ebene, von=von, nach=nach), self.assertRaises(kern.Verweigert) as r:
                    uebergaenge.pruefen(ebene, von, nach)
                self.assertEqual(r.exception.grund, "uebergang_nicht_erlaubt")

    def test_s733_negativ_fehlt_in_einer_tabelle(self):
        for ebene in DREI:
            def weg(daten):
                daten[ebene]["zustaende"].remove(WM)
                daten[ebene]["uebergaenge"] = [z for z in daten[ebene]["uebergaenge"] if WM not in (z["von"], z["nach"])]
            with self.subTest(ebene=ebene):
                self.assertEqual(self.fehler(weg), [(ebene, "fehlt"), (ebene, "ohne_eingang"), (ebene, "ohne_ausgang")])

    def test_s733_negativ_ist_endzustand(self):
        for ebene in DREI:
            with self.subTest(ebene=ebene, fall="ende"):
                self.assertEqual(self.fehler(lambda d: d[ebene]["ende"].append(WM)), [(ebene, "endzustand")])
            with self.subTest(ebene=ebene, fall="praedikat"):
                kaputt = praedikate.laden()
                kaputt["praedikate"][f"{ebene}_am_ende"]["ausdruck"]["in"].append(WM)
                self.assertEqual(self.fehler(praedikat_daten=kaputt), [(ebene, "endzustand")])

    def test_s733_negativ_ohne_ausgang(self):
        for ebene in DREI:
            def ohne(daten):
                daten[ebene]["uebergaenge"] = [z for z in daten[ebene]["uebergaenge"] if z["von"] != WM]
            with self.subTest(ebene=ebene):
                self.assertEqual(self.fehler(ohne), [(ebene, "ohne_ausgang")])

    def test_s733_negativ_ohne_eingang(self):
        for ebene in DREI:
            def ohne(daten):
                daten[ebene]["uebergaenge"] = [z for z in daten[ebene]["uebergaenge"] if z["nach"] != WM]
            with self.subTest(ebene=ebene):
                self.assertEqual(self.fehler(ohne), [(ebene, "ohne_eingang")])

    def test_s733_frist_der_zweiten_erinnerung_leer_ausgeliefert(self):
        """Wert des Gründers: ausgeliefert ohne Frist der zweiten Erinnerung, also keine zweite. Eskalieren gilt nie, auch mit Frist.
        Erwartung geändert mit S-734 (H-17, E1): Die Zeile trägt jetzt die angenommene Frist mit eskalieren (Story 1440, Ziel und Planung 700); bei_ablauf
        wertet erst S-735 aus. Für die Erinnerung bleibt es dabei: `_mensch_frist` ist leer, eine zweite Erinnerung gibt es nicht.
        Erwartung ergänzt mit RS-10 (S-735-E1, Korrektur Teil a): Die Zeile trägt dazu genau `empfaenger: gruender` (wie `menschwarten.liste`)."""
        frist = {"story": 1440, "ziel": 700, "planung": 700}
        for ebene in DREI:
            with self.subTest(ebene=ebene):
                self.assertEqual(uebergaenge.laden()[ebene]["wartezustaende"][WM], {"frist_min": frist[ebene], "bei_ablauf": "eskalieren", "annahme": True,
                                                                                     "empfaenger": "gruender"})
                self.assertIsNone(takt._mensch_frist(ebene))
        daten = copy.deepcopy(uebergaenge.laden())
        for regel, erwartet in (({"frist_min": 30, "bei_ablauf": "wecken"}, 30), ({"frist_min": 30, "bei_ablauf": "eskalieren"}, None),
                                ({"frist_min": 0, "bei_ablauf": "wecken"}, None), ({"frist_min": True, "bei_ablauf": "wecken"}, None),
                                ({"frist_min": "30", "bei_ablauf": "wecken"}, None), ("30", None)):
            with self.subTest(regel=regel):
                daten["story"]["wartezustaende"][WM] = regel
                self.assertEqual(takt._mensch_frist("story", daten), erwartet)


class Statuslint(unittest.TestCase):
    """k1, Teil Lint: 0 Befunde; wartet_mensch setzt allein menschwarten.mensch_warten (S-1758), verwerfen führt heraus."""

    def test_s733_statuslint_ohne_befund_und_wartet_mensch_nur_ueber_einen_weg(self):
        register = statuslint.laden()
        self.assertIn(WM, register["nie_geschrieben"])
        self.assertEqual(register["nie_geschrieben_ausser"][WM], ["plattformen/menschwarten.py::mensch_warten"])
        self.assertEqual({s["funktion"] for s in register["stellen"] for w in s["wege"] if w["nach"] == WM}, {"mensch_warten"})
        verwerfen = next(s for s in register["stellen"] if s["funktion"] == "_verwerfen")
        self.assertEqual({w["ebene"] for w in verwerfen["wege"] if WM in w["von"]}, {"story", "ziel"})
        self.assertEqual(statuslint.pruefen(), [])

    def test_s733_negativ_schreibweg_nach_wartet_mensch_macht_den_lint_rot(self):
        register = copy.deepcopy(statuslint.laden())
        next(s for s in register["stellen"] if s["funktion"] == "bereit_setzen")["wege"][0]["nach"] = WM
        befunde = statuslint.statuswechsel(register=register)
        self.assertIn(("nie_geschrieben_wird_geschrieben", WM), {(b["art"], b.get("zustand")) for b in befunde})

    def test_s733_negativ_verwerfen_ohne_zeile_ist_ausserhalb_der_tabelle(self):
        for ebene in ("story", "ziel"):
            with self.subTest(ebene=ebene):
                daten = copy.deepcopy(uebergaenge.laden())
                daten[ebene]["uebergaenge"] = [z for z in daten[ebene]["uebergaenge"] if (z["von"], z["nach"]) != (WM, "verworfen")]
                with mock.patch.object(uebergaenge, "laden", return_value=daten):
                    befunde = statuslint.statuswechsel()
                self.assertEqual({(b["art"], b["ebene"], b["von"], b["nach"]) for b in befunde}, {("ausserhalb_tabelle", ebene, WM, "verworfen")})


class Wartet(FirmaTest):
    """`menschwarten.wartet` liest nur den Status, nie die Liste der Wartenden."""

    def test_s733_wartet_liest_nur_den_status(self):
        with kern.transaktion() as db:
            for kennung, ebene, status in (("S-1", "story", WM), ("Z-1", "ziel", "bereit")):
                db.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, ersteller, erstellt, geaendert) "
                           "VALUES (?, ?, 'f', 'w', 'z', 'k', 'q', ?, 'a1-po', ?, ?)", (kennung, ebene, status, vor(0), vor(0)))
            db.execute("INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES ('PL-1', ?, 2, 'mensch:gruender', 't', 't')", (WM,))
        alle = [{"bezug": k, "kennung": k} for k in ("S-1", "Z-1", "PL-1")]
        with kern.lesen() as db, mock.patch.object(menschwarten, "liste", return_value=alle):
            self.assertEqual({k: menschwarten.wartet(db, k) for k in ("S-1", "Z-1", "PL-1", "S-99", "", None)},
                             {"S-1": True, "Z-1": False, "PL-1": True, "S-99": False, "": False, None: False})


class Schreibwege(FirmaTest):
    """S-1758 (F-363): wartet_mensch hat Eingang und Rückkehr im Code, onhold an Ziel und Planung einen Eingang."""

    def anlegen(self, kennung, ebene, status):
        with kern.transaktion() as db:
            if ebene == "planung":
                db.execute("INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES (?, ?, 2, 'mensch:gruender', 't', 't')",
                           (kennung, status))
            else:
                db.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, ersteller, claim_agent, erstellt, geaendert) "
                           "VALUES (?, ?, 'f', 'w', 'z', 'k', 'q', ?, 'a1-po', 'a1-spec-autor-1', ?, ?)", (kennung, ebene, status, vor(0), vor(0)))

    def zeile(self, kennung):
        tabelle = "planungen" if kennung.startswith("PL-") else "eintraege"
        with kern.lesen() as db:
            return dict(db.execute(f"SELECT * FROM {tabelle} WHERE id = ?", (kennung,)).fetchone())

    def wechseln(self, funktion, *args):
        with self.als(None), kern.transaktion() as db:
            funktion(db, *args)

    def abgelehnt(self, grund, funktion, *args):
        with self.assertRaises(kern.Verweigert) as r:
            self.wechseln(funktion, *args)
        self.assertEqual(r.exception.grund, grund)

    def test_s1758_wartet_mensch_hin_und_zurueck(self):
        for kennung, ebene, vorher, nachher in (("S-1", "story", "in_arbeit", "bereit"), ("Z-1", "ziel", "bereit", "bereit"),
                                                ("PL-1", "planung", "freigegeben", "freigegeben")):
            with self.subTest(ebene=ebene):
                self.anlegen(kennung, ebene, vorher)
                self.wechseln(menschwarten.mensch_warten, kennung)
                self.assertEqual(self.zeile(kennung)["status"], WM)
                if ebene == "story":
                    self.assertIsNone(self.zeile(kennung)["claim_agent"])
                self.wechseln(menschwarten.mensch_entschieden, kennung, "gruender")
                self.assertEqual(self.zeile(kennung)["status"], nachher)

    def test_s1758_negativ_wartet_mensch_nur_aus_der_tabelle_und_nur_zurueck_als_mensch(self):
        self.anlegen("S-1", "story", "bereit")
        self.anlegen("S-2", "story", "blockiert")
        self.anlegen("S-3", "story", WM)
        self.abgelehnt("uebergang_nicht_erlaubt", menschwarten.mensch_warten, "S-1")
        self.abgelehnt("wartet_nicht", menschwarten.mensch_entschieden, "S-2", "gruender")
        self.abgelehnt("kein_mensch", menschwarten.mensch_entschieden, "S-3", "a1-po")
        self.abgelehnt("gegenstand_unbekannt", menschwarten.mensch_warten, "S-99")
        with self.als("a1-po"), self.assertRaises(kern.Verweigert) as r, kern.transaktion() as db:
            menschwarten.mensch_entschieden(db, "S-3", "gruender")
        self.assertEqual(r.exception.grund, "nur_mensch_im_eigenen_terminal")
        self.assertEqual([self.zeile(k)["status"] for k in ("S-1", "S-2", "S-3")], ["bereit", "blockiert", WM])

    def test_s1758_onhold_eingang_fuer_ziel_und_planung(self):
        for kennung, ebene, vorher in (("Z-1", "ziel", "bereit"), ("PL-1", "planung", "freigegeben")):
            with self.subTest(ebene=ebene):
                self.anlegen(kennung, ebene, vorher)
                self.wechseln(menschwarten.onhold_setzen, kennung, "gruender")
                self.assertEqual(self.zeile(kennung)["status"], "onhold")

    def test_s1758_negativ_onhold_nur_mensch_nur_ziel_und_planung(self):
        self.anlegen("S-1", "story", "bereit")
        self.anlegen("Z-1", "ziel", "bereit")
        self.anlegen("Z-2", "ziel", "entwurf")
        self.abgelehnt("nur_ziel_und_planung", menschwarten.onhold_setzen, "S-1", "gruender")
        self.abgelehnt("uebergang_nicht_erlaubt", menschwarten.onhold_setzen, "Z-2", "gruender")
        with self.als("a1-po"), self.assertRaises(kern.Verweigert) as r, kern.transaktion() as db:
            menschwarten.onhold_setzen(db, "Z-1", "gruender")
        self.assertEqual(r.exception.grund, "nur_mensch_im_eigenen_terminal")
        self.assertEqual([self.zeile(k)["status"] for k in ("S-1", "Z-1", "Z-2")], ["bereit", "bereit", "entwurf"])


class IsAlive(IsAliveGrundlage):
    """k1, Teil Stufenlauf: Is-alive prüft wartet_mensch nicht, also beginnt keine erste Stufe."""

    def test_s733_is_alive_startet_keine_stufe(self):
        self.assertIn(WM, is_alive.laden()["nicht_geprueft"])
        self.assertNotIn(WM, is_alive.laden()["erwartet"])
        self.story(WM, kennung="S-1")
        self.story("in_arbeit", kennung="S-2")
        with kern.lesen() as db:
            self.assertIsNone(is_alive.pruefen(db, db.execute("SELECT * FROM eintraege WHERE id = 'S-1'").fetchone()))
        self.assertEqual(self.reagieren(), [{"story": "S-2", "reaktion": "geweckt", "anlass": "steht"}], "Is-alive läuft, nur nicht an S-1")
        self.abstand_vergeht(kennung="S-2")
        self.assertEqual([r["story"] for r in self.reagieren()], ["S-2"])
        self.assertEqual([n for n in self.nachrichten() if n["vorgang"] == "S-1"], [])


class Staffel(Uhr, IsAliveGrundlage):
    """k1, Teil Stufenlauf: `eskalieren` verweigert, `weiterstufen` lässt den wartenden Gegenstand stehen."""

    def setUp(self):
        super().setUp()
        self.uhr_stellen()
        self.story()

    def daten(self, **werte):
        daten = copy.deepcopy(is_alive.laden()) | werte
        datei = Path(self.home) / "is_alive_s733.json"
        datei.write_text(json.dumps(daten), encoding="utf-8")
        ersatz = mock.patch.object(is_alive, "DATEI", datei)
        ersatz.start()
        self.addCleanup(ersatz.stop)

    def eskalieren(self, gegenstand="S-1"):
        with kern.transaktion() as db:
            return eskalation.eskalieren(db, gegenstand, "steht", kern.modell())

    def alle(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM eskalationen ORDER BY rowid")]

    def weiter(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            eskalation.weiterstufen()
        (zeile,) = self.alle()
        return zeile["stufe"], zeile["runde"], zeile["empfaenger"]

    def status(self, wert, kennung="S-1"):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (wert, kennung))

    def verweigert(self, gegenstand="S-1"):
        with self.assertRaises(kern.Verweigert) as r:
            self.eskalieren(gegenstand)
        return r.exception

    def test_s733_eskalieren_verweigert_gegenstand_wartet_mensch(self):
        self.status(WM)
        self.assertEqual(self.verweigert().grund, "gegenstand_wartet_mensch")
        self.assertEqual((self.alle(), self.eskalationen()), ([], []))
        self.status("in_arbeit")
        self.eskalieren()
        self.assertEqual([n["an"] for n in self.eskalationen()], ["a1-po"], "ohne wartet_mensch läuft die erste Stufe")

    def test_s733_negativ_planung_in_wartet_mensch(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES ('PL-1', ?, 2, 'mensch:gruender', 't', 't')", (WM,))
        self.assertEqual(self.verweigert("PL-1").grund, "gegenstand_wartet_mensch")
        self.assertEqual(self.alle(), [])

    def test_s733_weiterstufen_laesst_wartenden_gegenstand_stehen(self):
        self.daten(eskalation_abschluss={"antwortcodes": [CODE]})
        with mock.patch("menschwarten.liste", return_value=[{"bezug": "S-1", "kennung": "AS-9"}]):
            self.eskalieren()
        self.status(WM)
        self.um(1440)
        with kern.lesen() as db:
            self.assertEqual(len(eskalation.abgelaufen(db)), 1, "die Frist ist abgelaufen")
        self.assertEqual(self.weiter(), (1, 1, "a1-po"))
        self.assertEqual(self.weiter(), (1, 1, "a1-po"))
        self.assertEqual(([n["an"] for n in self.eskalationen()], self.letzter("eskalation.weiterstufen")), (["a1-po"], None))
        self.status("in_arbeit")
        self.assertEqual(self.weiter(), (1, 1, "a1-po"), "Befund 1: nach der Rückkehr hat die laufende Stufe ihre Frist von vorn")
        self.um(1440)
        self.assertEqual(self.weiter(), (2, 2, "einheit-a-po"), "ohne wartet_mensch die nächste Stufe")

    def test_s733_befund_frist_ruht_in_wartet_mensch_und_beginnt_nach_rueckkehr_neu(self):
        """Befund 1 (D-6): Die Zeit in wartet_mensch zählt nicht gegen die Stufe. Am Stand vor der Nachbesserung ging die Eskalation nach der Rückkehr sofort
        an einheit-a-po (Stufe 2), weil die Frist ab `seit` der Runde weiterlief."""
        self.daten(eskalation_abschluss={"antwortcodes": [CODE]})
        with mock.patch("menschwarten.liste", return_value=[{"bezug": "S-1", "kennung": "AS-9"}]):
            self.eskalieren()
        self.um(1000)  # ein Teil der Frist ist vor dem Warten verstrichen
        self.status(WM)
        for _ in range(3):  # drei Tage im Wartezustand, der Takt läuft
            self.um(1440)
            self.assertEqual(self.weiter(), (1, 1, "a1-po"))
        self.status("in_arbeit")
        with kern.lesen() as db:
            self.assertEqual(eskalation.abgelaufen(db), [], "nach der Rückkehr ist die Frist nicht abgelaufen")
        self.assertEqual(self.weiter(), (1, 1, "a1-po"))
        self.um(1439)
        self.assertEqual(self.weiter(), (1, 1, "a1-po"), "die volle Frist der Stufe gilt ab der Rückkehr")
        self.um(1)
        self.assertEqual(self.weiter(), (2, 2, "einheit-a-po"))
        self.assertEqual([n["an"] for n in self.eskalationen()], ["a1-po", "einheit-a-po"])

    def test_s733_befund_negativ_ohne_wartet_mensch_laeuft_die_frist_unveraendert(self):
        """Gegenprobe: Ohne wartet_mensch ändert die Nachbesserung nichts an Runde und Frist, und es öffnet keine Transaktion."""
        self.daten(eskalation_abschluss={"antwortcodes": [CODE]})
        with mock.patch("menschwarten.liste", return_value=[{"bezug": "S-1", "kennung": "AS-9"}]):
            self.eskalieren()
        (vorher,) = self.alle()
        self.um(1439)
        with mock.patch.object(kern, "transaktion", side_effect=AssertionError("keine Transaktion")):
            eskalation._runden_ruhen()
        self.assertEqual(self.weiter(), (1, 1, "a1-po"))
        (nachher,) = self.alle()
        self.assertEqual((nachher["seit"], nachher["frist_bis"]), (vorher["seit"], vorher["frist_bis"]))
        self.um(1)
        self.assertEqual(self.weiter(), (2, 2, "einheit-a-po"))


class Aussenschritt(AussenGrundlage):
    """k1, Teil Stufenlauf: Steht der Bezug eines Außenschritts in wartet_mensch, entfällt die Stufe 48 h an E-PO oder Stab, und die Stufe frist geht als
    zweite Meldung an den Bediener statt an den Stab."""

    def test_s733_keine_stufe_an_e_po_oder_stab(self):
        story, kennung = self.schritt()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (WM, story))
        for minuten in (0, 1440, 2880, 2881):
            self.durchgang(minuten)
        post = self.post(kennung)
        self.assertEqual({an for an, _, _ in post}, {"gruender"})
        self.assertNotIn(STAB_ESKALATION, post)
        frist = [e["daten"] for e in self.kette() if e["art"] == "takt.aussen_gemeldet" and e["daten"].get("stufe") == "frist"]
        self.assertEqual([(d["id"], d["an"]) for d in frist], [(kennung, "gruender")], "die Stufe frist als zweite Meldung an den Bediener")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'gezogen' WHERE id = ?", (story,))
        self.durchgang(2882)
        self.assertNotEqual({an for an, _, _ in self.post(kennung)}, {"gruender"}, "ohne wartet_mensch kommt die Stufe 48 h")


class Zielvorgang(FirmaTest):
    """k1, Teil Stufenlauf: `zielphase.frist_pruefen` stuft nicht weiter, solange das Ziel in wartet_mensch steht."""

    def test_s733_zielvorgang_stuft_nicht_weiter(self):
        ziel = self.ziel_bereit()
        vorgang = {"id": "ZV-1", "stand": "offen", "ziel": ziel, "stufe": 0, "seit": vor(600), "ersteller": kern.STAB_AGENT}
        for status, gerufen in ((WM, False), ("bereit", True)):
            with self.subTest(status=status):
                with kern.transaktion() as db:
                    db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (status, ziel))
                with mock.patch.object(zielphase, "_vorgang", return_value=vorgang), \
                        mock.patch.object(zielphase, "_stufen", return_value=[]) as stufen, kern.transaktion() as db:
                    self.assertEqual(zielphase.frist_pruefen(db, "ZV-1", kern.modell()), "")
                self.assertEqual(stufen.called, gerufen)


class Grundlage(FirmaTest):
    def eintrag(self, kennung, ebene="story", status=WM):
        with kern.transaktion() as db:
            db.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, team, ersteller, erstellt, geaendert) "
                       "VALUES (?, ?, 'f', 'w', 'z', 'k', 'q', ?, 'A1', 'a1-po', ?, ?)", (kennung, ebene, status, vor(0), vor(0)))

    def planung(self, kennung="PL-1", status=WM):
        with kern.transaktion() as db:
            db.execute("INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES (?, ?, 2, 'mensch:gruender', ?, ?)",
                       (kennung, status, vor(0), vor(0)))

    def status(self, kennung, wert):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (wert, kennung))

    def post(self):
        with kern.lesen() as db:
            return [(z["von"], z["an"], z["code"], z["vorgang"]) for z in db.execute("SELECT von, an, code, vorgang FROM nachrichten ORDER BY rowid")]

    def marken(self):
        with kern.lesen() as db:
            return sorted(z[0] for z in db.execute("SELECT schluessel FROM takt_versuche") if z[0].startswith(takt.MENSCH_MARKE))

    def erinnert(self):
        return [(e["daten"]["id"], e["daten"]["stufe"], e["daten"]["an"]) for e in self.kette() if e["art"] == "takt.mensch_erinnert"]

    def mit_frist(self, frist, bei_ablauf="wecken"):
        daten = copy.deepcopy(uebergaenge.laden())
        for ebene in uebergaenge.EBENEN:
            daten[ebene]["wartezustaende"][WM].update(frist_min=frist, bei_ablauf=bei_ablauf)
        return mock.patch.object(uebergaenge, "laden", return_value=daten)


class Erinnerung(Uhr, Grundlage):
    """k1, Teil Erinnerung: Im Wartezustand erinnert die Plattform den Gründer, einmal sofort, nach der Frist des Gründers genau einmal noch, nie eine Rolle."""

    def setUp(self):
        super().setUp()
        self.uhr_stellen()

    def test_s733_erinnerung_an_den_gruender_je_ebene(self):
        self.eintrag("S-1")
        self.eintrag("S-2", status="in_arbeit")
        self.eintrag("Z-1", "ziel")
        self.planung()
        for _ in range(2):
            takt._mensch_erinnern()
        code = bus.meldung_code("gruender")
        self.assertEqual(self.post(), [("takt", "gruender", code, "S-1"), ("takt", "gruender", code, "Z-1"), ("takt", "gruender", code, "PL-1")])
        self.assertEqual(self.erinnert(), [("S-1", "sofort", "gruender"), ("Z-1", "sofort", "gruender"), ("PL-1", "sofort", "gruender")])
        self.assertEqual(self.marken(), [f"{takt.MENSCH_MARKE}{k}:sofort" for k in ("PL-1", "S-1", "Z-1")])

    def test_s733_negativ_ohne_frist_keine_zweite_erinnerung(self):
        self.eintrag("S-1")
        takt._mensch_erinnern()
        self.um(60 * 24 * 30)
        takt._mensch_erinnern()
        self.assertEqual([s for _, s, _ in self.erinnert()], ["sofort"])

    def test_s733_zweite_erinnerung_nach_der_frist_der_fixture(self):
        self.eintrag("S-1")
        with self.mit_frist(30):
            takt._mensch_erinnern()
            self.um(29)
            takt._mensch_erinnern()
            self.assertEqual([s for _, s, _ in self.erinnert()], ["sofort"])
            self.um(1)
            takt._mensch_erinnern()
            self.um(10000)
            takt._mensch_erinnern()
        self.assertEqual(self.erinnert(), [("S-1", "sofort", "gruender"), ("S-1", "frist", "gruender")])
        self.assertEqual({an for _, an, _, _ in self.post()}, {"gruender"})

    def test_s733_negativ_eskalieren_geht_nie_an_den_stab(self):
        self.eintrag("S-1")
        with self.mit_frist(30, "eskalieren"):
            takt._mensch_erinnern()
            self.um(100)
            takt._mensch_erinnern()
        self.assertEqual(self.post(), [("takt", "gruender", bus.meldung_code("gruender"), "S-1")])

    def test_s733_marken_fallen_mit_dem_zustand(self):
        self.eintrag("S-1")
        takt._mensch_erinnern()
        self.status("S-1", "bereit")
        takt._mensch_erinnern()
        self.assertEqual((self.marken(), len(self.post())), ([], 1))
        self.status("S-1", WM)
        takt._mensch_erinnern()
        self.assertEqual([s for _, s, _ in self.erinnert()], ["sofort", "sofort"], "kommt er wieder, beginnt es von vorn")

    def test_s733_negativ_ohne_wartenden_keine_transaktion(self):
        self.eintrag("S-1", status="in_arbeit")
        with mock.patch.object(kern, "transaktion", side_effect=AssertionError("keine Transaktion")):
            takt._mensch_erinnern()
        self.assertEqual(self.post(), [])


class ImTakt(Grundlage):
    def test_s733_der_takt_erinnert_den_gruender(self):
        self.eintrag("S-1")
        self.ok(takt.einmal(max_parallel=1))
        self.assertIn(("takt", "gruender", bus.meldung_code("gruender"), "S-1"), self.post())
        self.assertEqual([s for _, s, _ in self.erinnert()], ["sofort"])
        self.assertEqual([a for _, a, _, v in self.post() if v == "S-1"], ["gruender"], "kein Weckruf und keine Stufe an eine Rolle")


if __name__ == "__main__":
    unittest.main()
