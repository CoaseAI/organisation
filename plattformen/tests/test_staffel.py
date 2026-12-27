"""S-458 (Z-38 A-k9): Eskalationsstufen als Daten, höchstens ein Claim je T-UT (G-7, T-22) und der gestaffelte Start (k9-Staffel, SV-19).

Stub-Ebene (M-15): echte Durchgänge `takt.einmal`; statt eines Modelllaufs zieht die Attrappe die Story im Namen des T-UT. Die Uhr ist `kern.jetzt` und wird
im Test gestellt (M-4). N und F sind Werte der Fixture; den Produktionswert setzt nur der Gründer. Die Beispielwerte 10 und 30 sind kein Produktionswert."""
import copy
import json
from datetime import timedelta
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest
from test_is_alive_eskalation import Grundlage
from test_launcher import LauferTest

import aussen
import backlog
import bus
import eskalation
import is_alive
import is_alive_wecken
import kern
import planung
import takt
import vergabe

ARCHITEKT = "unternehmensarchitekt"


class Uhr:
    """Stellt `kern.jetzt`; die Zeit vergeht nur über `um`."""

    def uhr_stellen(self):
        self.zeit = kern.jetzt()
        uhr = mock.patch.object(kern, "jetzt", lambda: self.zeit)
        uhr.start()
        self.addCleanup(uhr.stop)

    def um(self, minuten):
        self.zeit += timedelta(minutes=minuten)


# --- Stufen der Eskalation ---------------------------------------------------------

class Stufen(Grundlage):
    def mit_daten(self, daten):
        datei = Path(self.home) / "is_alive_geaendert.json"
        datei.write_text(json.dumps(daten), encoding="utf-8")
        return mock.patch.object(is_alive, "DATEI", datei)

    def eskaliert(self, kennung="S-1"):
        self.story(kennung=kennung)
        self.reagieren()
        self.abstand_vergeht(kennung=kennung)
        reaktionen = self.reagieren()
        self.assertEqual([r["reaktion"] for r in reaktionen], ["eskaliert"])
        return reaktionen[0]["ziel"], [(n["an"], n["code"], n["vorgang"]) for n in self.eskalationen()]

    def test_staffel_stufen_aus_daten(self):
        self.assertEqual([(s["stufe"], s["ziel"], s["code"]) for s in eskalation.stufen()],
                         [(1, "T-PO", "escalation.raise"), (2, "E-PO", "escalation.raise"), (3, "Stab", "escalation.raise")])
        with kern.lesen() as db:
            self.assertEqual(is_alive_wecken.eskalationsziel(is_alive.laden())["ziel"], eskalation.stufen()[0]["ziel"])
        self.assertEqual(self.eskaliert(), ("T-PO", [("a1-po", "escalation.raise", "S-1")]))
        with kern.lesen() as db:
            empfaenger = [eskalation.empfaenger(db, s["ziel"], "S-1", kern.modell()) for s in eskalation.stufen()]
        self.assertEqual(empfaenger, ["a1-po", "einheit-a-po", kern.STAB_AGENT])
        self.assertNotIn(ARCHITEKT, empfaenger)

    def test_geaenderte_zeile_aendert_ziel_ohne_code(self):
        daten = is_alive.laden()
        daten["eskalation"][0]["ziel"] = "E-PO"
        with self.mit_daten(daten):
            self.assertEqual(self.eskaliert(), ("E-PO", [("einheit-a-po", "escalation.raise", "S-1")]))
        daten["eskalation"][0]["ziel"] = "Stab"
        with kern.transaktion() as db:
            db.execute("DELETE FROM eintraege")
            db.execute("DELETE FROM nachrichten")
            db.execute("DELETE FROM takt_versuche")
        with self.mit_daten(daten):
            self.assertEqual(self.eskaliert(), ("Stab", [(kern.STAB_AGENT, "escalation.raise", "S-1")]))

    def test_staffel_fristen_aus_daten(self):
        soll = {"planung_min": 30, "negative_pruefungen": 2, "mensch_min": 24 * 60}  # Vorgabe des Gründers, e-tobe-ablauf.md:411
        for stufe in eskalation.stufen():
            self.assertEqual({k: stufe[k] for k in soll}, soll, stufe["ziel"])
        daten = is_alive.laden()
        daten["eskalation"][1]["fristen"]["planung_min"] = 7
        daten["reaktionen"]["negativ_bis_eskalation"] = 3
        with self.mit_daten(daten):
            self.assertEqual([s["planung_min"] for s in eskalation.stufen()], [30, 7, 30])
            self.assertEqual([s["negative_pruefungen"] for s in eskalation.stufen()], [3, 3, 3], "dieselbe Zahl, die Is-alive liest")

    def test_negativ_zeile_ohne_rolle_code_oder_frist_wird_verweigert(self):
        basis = is_alive.laden()
        faelle = [("ziel", None, "eskalationsziel_ungueltig"), ("ziel", "", "eskalationsziel_ungueltig"), ("code", "", "eskalationsziel_ungueltig"),
                  ("fristen", {}, "eskalationsfrist_fehlt"),
                  ("fristen", {"planung_min": True, "umsetzung": "negativ_bis_eskalation", "mensch_min": 1440}, "eskalationsfrist_fehlt"),
                  ("fristen", {"planung_min": 30, "umsetzung": "gibt_es_nicht", "mensch_min": 1440}, "eskalationsfrist_fehlt")]
        for feld, wert, grund in faelle:
            with self.subTest(feld=feld, wert=wert):
                daten = copy.deepcopy(basis)
                daten["eskalation"][2][feld] = wert
                with self.assertRaises(kern.Verweigert) as fehler:
                    eskalation.stufen(daten)
                self.assertEqual(fehler.exception.grund, grund)
        with self.assertRaises(kern.Verweigert):
            eskalation.stufen(basis | {"eskalation": []})

    def test_ein_agent_als_ziel_einer_zeile_gilt_wie_bei_is_alive(self):
        daten = is_alive.laden()
        daten["eskalation"][0]["ziel"] = "a1-teamcoach"
        self.assertEqual(eskalation.stufen(daten)[0]["ziel"], "a1-teamcoach")
        with kern.lesen() as db:
            self.assertEqual(eskalation.empfaenger(db, "a1-teamcoach", "S-1", kern.modell()), "a1-teamcoach")

    def test_negativ_nicht_aufloesbar_heisst_empfaenger_unbekannt_ohne_ersatz(self):
        self.story()
        m = kern.modell()
        m["teams"]["A1"]["po_agent"] = "gibt-es-nicht"
        m["agents"]["einheit-a-po"]["status"] = "archiviert"
        with kern.lesen() as db:
            for rolle, gegenstand in (("T-PO", "S-1"), ("E-PO", "S-1"), ("T-PO", "S-99"), ("E-PO", "is-alive-waechter"), ("Architekt", "S-1")):
                with self.subTest(rolle=rolle, gegenstand=gegenstand), self.assertRaises(kern.Verweigert) as fehler:
                    eskalation.empfaenger(db, rolle, gegenstand, m)
                self.assertEqual(fehler.exception.grund, "empfaenger_unbekannt")

    def test_negativ_bus_sendet_bei_unbekanntem_gegenstand_nichts(self):
        with kern.transaktion() as db, self.assertRaises(kern.Verweigert) as fehler:
            bus.plattform_senden(db, "plattform", "T-PO", "escalation.raise", "S-99", "x")
        self.assertEqual((fehler.exception.grund, self.nachrichten()), ("empfaenger_unbekannt", []))

    def test_kennung_eines_agenten_geht_unveraendert_durch(self):
        with kern.transaktion() as db:
            bus.plattform_senden(db, "plattform", "a1-teamcoach", "escalation.raise", "S-99", "x")
        self.assertEqual([n["an"] for n in self.nachrichten()], ["a1-teamcoach"])


# --- Ein Claim je T-UT (G-7) --------------------------------------------------------

class Claim(Uhr, LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()
        self.uhr_stellen()

    def arbeit(self, kennung):
        return [(a["art"], a["agent"]) for a in takt.faellige_arbeit()[0] if a["gegenstand"] == kennung]

    def eintrag(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone())

    def test_t22_zweiter_claim_verweigert(self):
        erste, zweite = self.story_bereit(), self.story_bereit()
        self.story_gezogen(story=erste)
        with self.als("a1-autor-1"):
            antwort = self.nein(backlog.ziehen(zweite), "ut_hat_claim")
        self.assertEqual(antwort["daten"]["story"], erste)
        self.assertEqual((self.eintrag(zweite)["status"], self.eintrag(zweite)["claim_agent"]), ("bereit", None))
        with kern.lesen() as db:
            self.assertEqual([z["story"] for z in db.execute("SELECT story FROM ziehungen")], [erste], "die Weigerung zählt nicht als Ziehung")

    def test_ein_anderer_t_ut_zieht(self):
        erste, zweite = self.story_bereit(), self.story_bereit()
        self.story_gezogen(story=erste)
        self.story_gezogen(agent="a1-autor-2", story=zweite)

    def test_nach_bericht_rueckgabe_oder_ablauf_ist_der_claim_frei(self):
        erste, zweite, dritte, vierte = (self.story_bereit() for _ in range(4))
        self.story_berichtet(story=erste)
        self.story_gezogen(story=zweite)
        with self.als("a1-autor-1"):
            self.ok(backlog.zurueckgeben(zweite, "geht so nicht"))
        self.story_gezogen(story=dritte)
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(vierte), "ut_hat_claim")
        self.um(241)
        self.story_gezogen(story=vierte)

    def test_der_halter_zieht_seine_eigene_story_nach_dem_ablauf_neu(self):
        story, fence = self.story_gezogen()
        self.um(241)
        with self.als("a1-autor-1"):
            self.assertEqual(self.ok(backlog.ziehen(story))["fence"], fence + 1)

    def test_der_takt_vergibt_an_den_halter_keine_zweite_story(self):
        erste, zweite = self.story_bereit(), self.story_bereit()
        self.story_gezogen(story=zweite)  # die spätere Story hält a1-autor-1; die frühere steht in der Liste davor
        self.assertEqual(self.arbeit(erste), [("umsetzung", "a1-autor-2")])
        self.assertEqual(self.arbeit(zweite), [("umsetzung", "a1-autor-1")], "der Halter wird an seiner Story weiter geweckt")
        dritte = self.story_bereit()
        self.story_gezogen(agent="a1-autor-2", story=erste)
        self.assertEqual(self.arbeit(dritte), [])
        self.assertIn({"gegenstand": dritte, "grund": "kein_freier_ut"}, takt.faellige_arbeit()[1])

    def nach_warten(self, zweite_gezogen):
        erste, zweite = self.story_bereit(), self.story_bereit()
        with self.als("a1-autor-1"):
            ablauf = self.ok(backlog.ziehen(erste, 10))["ablauf"]
        with kern.transaktion() as db:
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                       "VALUES ('AS-1', 'werkzeug', ?, 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'a1-autor-1', ?)", (erste, kern.jetzt_iso()))
        self.um(11)
        if zweite_gezogen:
            self.story_gezogen(story=zweite)
        with kern.transaktion() as db:
            schritt = db.execute("SELECT * FROM aussenschritte WHERE id = 'AS-1'").fetchone()
            return erste, ablauf, aussen._claim_nach_warten(db, schritt)

    def test_negativ_nach_dem_warten_lebt_kein_zweiter_claim_auf(self):
        erste, ablauf, neu = self.nach_warten(zweite_gezogen=True)
        self.assertEqual((neu, self.eintrag(erste)["claim_ablauf"]), ("", ablauf))

    def test_nach_dem_warten_lebt_der_einzige_claim_wie_bisher_auf(self):
        erste, _, neu = self.nach_warten(zweite_gezogen=False)
        self.assertEqual(neu, kern.in_minuten(aussen.CLAIM_NACH_WARTEN_MIN))
        self.assertEqual(self.eintrag(erste)["claim_ablauf"], neu)


# --- Gestaffelter Start (k9-Staffel) --------------------------------------------------

class Start(Uhr, LauferTest):
    """Drei Planungen, 22 Stories, 24 T-UT im Team A1. Alles entsteht bei stehender Uhr, also in derselben Sekunde."""
    GROESSEN = (8, 7, 7)

    def setUp(self):
        super().setUp()
        for einheit in ("A", "pruefzelle", "Q"):
            self.budget(1000, einheit)
        pfad = kern.modell_pfad()
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        muster = next(a for a in modell["agents"] if a["id"] == "a1-autor-1")
        team = next(t for t in modell["teams"] if t["id"] == "A1")
        for nummer in range(3, 25):
            kennung = f"a1-autor-{nummer}"
            modell["agents"].append(muster | {"id": kennung})
            team["umsetzung"].append(kennung)
            (kern.agenten_ordner() / f"{kennung}.md").write_text("---\nname: x\n---\n", encoding="utf-8")
        pfad.write_text(json.dumps(modell), encoding="utf-8")
        self.uhr_stellen()

    def aufbauen(self):
        self.stories = []
        for anzahl in self.GROESSEN:
            feature = self.feature_bereit()
            self.stories += [self.story_bereit(feature) for _ in range(anzahl)]
        self.assertEqual(len({self.planung_von(s)["id"] for s in self.stories}), 3)

    def werte(self, **werte):
        kern.konfiguration_setzen(**werte)

    def starten(self, eintrag):
        """Statt des Modelllaufs: Der geweckte T-UT zieht seine Story."""
        with kern.lesen() as db:
            zeile = db.execute("SELECT status FROM eintraege WHERE id = ?", (eintrag["gegenstand"],)).fetchone()
        if eintrag["art"] == "umsetzung" and zeile["status"] in ("bereit", "zurueck"):
            with self.als(eintrag["agent"]):
                self.gezogen.append(backlog.ziehen(eintrag["gegenstand"])["status"])
        return {"art": eintrag["art"], "agent": eintrag["agent"], "gegenstand": eintrag["gegenstand"], "status": "DECIDED", "grund": None, "run": "L-x",
                "is_error": False, "ursache": ""}

    def durchgang(self):
        self.gezogen = []
        with mock.patch.object(takt, "_starten", side_effect=self.starten):
            self.ok(takt.einmal(max_parallel=1))  # nacheinander, die Attrappe wechselt die Identität des Prozesses
        self.assertEqual(set(self.gezogen) - {"DECIDED"}, set(), "der Takt weckt niemanden, der nicht ziehen darf")

    def ziehzeiten(self):
        with kern.lesen() as db:
            return [kern.zeit_lesen(z["ts"]) for z in db.execute("SELECT ts FROM ziehungen ORDER BY ts, nr")]

    def verlauf(self, minuten):
        """Zahl der Ziehungen nach dem Durchgang zu jeder der Minuten."""
        start, stand = self.zeit, {}
        for minute in minuten:
            self.zeit = start + timedelta(minutes=minute)
            self.durchgang()
            stand[minute] = len(self.ziehzeiten())
        return stand

    def nie_mehr_als(self, n, f):
        zeiten = self.ziehzeiten()
        for beginn in zeiten:
            self.assertLessEqual(sum(1 for z in zeiten if beginn <= z < beginn + timedelta(minutes=f)), n)

    def zuruecksetzen(self):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'bereit', claim_agent = NULL, claim_instanz = NULL, claim_ablauf = NULL WHERE ebene = 'story'")
            db.execute("DELETE FROM ziehungen")
            db.execute("DELETE FROM takt_versuche")
            db.execute("DELETE FROM nachrichten")

    def test_gestaffelter_start_fixture_werte(self):
        self.aufbauen()
        self.werte(staffel_stories=10, staffel_fenster_min=30)
        self.assertEqual(self.verlauf((0, 1, 29, 30, 31, 59, 60, 90)), {0: 10, 1: 10, 29: 10, 30: 20, 31: 20, 59: 20, 60: 22, 90: 22})
        self.nie_mehr_als(10, 30)
        with self.subTest("andere Werte, derselbe Code"):
            self.zuruecksetzen()
            self.um(1)
            self.werte(staffel_stories=5, staffel_fenster_min=20)
            self.assertEqual(self.verlauf((0, 19, 20, 40, 60, 80, 100)), {0: 5, 19: 5, 20: 10, 40: 15, 60: 20, 80: 22, 100: 22})
            self.nie_mehr_als(5, 20)

    def test_gestaffelter_start_ohne_n_f_wirkt_nicht(self):
        self.assertNotIn(vergabe.N_SCHLUESSEL, kern.KONFIG_STANDARD)
        self.assertNotIn(vergabe.F_SCHLUESSEL, kern.KONFIG_STANDARD)
        self.assertIsNone(vergabe.staffel())
        self.aufbauen()
        self.assertEqual(self.verlauf((0,)), {0: 22})
        with kern.lesen() as db:
            self.assertIsNone(vergabe.rest(db))

    def test_negativ_auch_ein_lauf_von_hand_zieht_nicht_ueber_das_fenster(self):
        erste, zweite = self.story_bereit(), self.story_bereit()
        self.werte(staffel_stories=1, staffel_fenster_min=30)
        self.story_gezogen(story=erste)
        with self.als("a1-autor-2"):
            self.nein(backlog.ziehen(zweite), "staffel_fenster_voll")
        with kern.lesen() as db:
            self.assertEqual(planung.ziehbar(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (zweite,)).fetchone()), (False, "staffel_fenster_voll"))
        self.um(30)
        self.story_gezogen(agent="a1-autor-2", story=zweite)

    def test_unter_stop_ruht_das_fenster(self):
        """S-599 (D-18): Zehn Minuten STOP verlängern das Fenster um zehn Minuten; eine Sperre der Zielmittel nicht."""
        erste = self.story_bereit()
        self.werte(staffel_stories=1, staffel_fenster_min=30)
        self.story_gezogen(story=erste)

        def rest(minuten):
            with kern.lesen() as db, mock.patch.object(kern, "jetzt", return_value=beginn + timedelta(minutes=minuten)):
                return vergabe.rest(db)

        beginn = self.zeit
        self.assertEqual((rest(29), rest(30)), (0, 1), "ohne Pause wie bisher")
        ab = beginn.replace(microsecond=0)
        with kern.transaktion() as db:
            for art, gegenstand, von, bis in (("stop", "", 5, 15), ("zielmittel", "Z-1", 16, 29)):
                db.execute("INSERT INTO pausen (art, gegenstand, von, bis) VALUES (?, ?, ?, ?)",
                           (art, gegenstand, (ab + timedelta(minutes=von)).isoformat(), (ab + timedelta(minutes=bis)).isoformat()))
        self.assertEqual((rest(30), rest(39), rest(40)), (0, 0, 1))
        with kern.transaktion() as db:
            db.execute("INSERT INTO pausen (art, gegenstand, von, bis) VALUES ('stop', '', ?, '')", ((ab + timedelta(minutes=35)).isoformat(),))
        self.assertEqual((rest(40), rest(400)), (0, 0), "ein offener STOP hält es an")

    def test_wer_auf_das_fenster_wartet_steht_nicht(self):
        """Is-alive kennt das volle Fenster als Begründung: keine Eskalation, obwohl die Story lange ohne Lauf liegt."""
        erste, zweite = self.story_bereit(), self.story_bereit()
        self.werte(staffel_stories=1, staffel_fenster_min=600)
        self.story_gezogen(story=erste)
        self.um(60)
        with kern.lesen() as db:
            befund = is_alive.pruefen(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (zweite,)).fetchone())
        self.assertEqual((befund["zustand"], befund["begruendung"]["grund"]), ("wartet", "staffel_fenster_voll"))

    def test_ein_laufender_lauf_vor_dem_ziehen_zaehlt_im_takt_mit(self):
        erste = self.story_bereit()
        self.story_bereit()
        self.werte(staffel_stories=1, staffel_fenster_min=30)
        self.assertTrue(kern.sperre_nehmen("a1-autor-1", erste, "run-laeuft", minuten=60))
        self.durchgang()
        self.assertEqual((self.gezogen, self.ziehzeiten()), ([], []))
        kern.sperre_loesen("a1-autor-1", erste, "run-laeuft")
        self.durchgang()
        self.assertEqual(self.gezogen, ["DECIDED"])

    def test_negativ_halbe_oder_ungueltige_werte_werden_verweigert(self):
        for werte in ({"staffel_stories": 10}, {"staffel_fenster_min": 30}, {"staffel_stories": 0, "staffel_fenster_min": 30},
                      {"staffel_stories": 1.5, "staffel_fenster_min": 30}, {"staffel_stories": True, "staffel_fenster_min": 30},
                      {"staffel_stories": 10, "staffel_fenster_min": -1}, {"staffel_stories": 10, "staffel_fenster_min": "30"}):
            with self.subTest(werte=werte):
                kern.json_schreiben(kern.konfiguration_pfad(), werte)
                with self.assertRaises(kern.Verweigert) as fehler:
                    vergabe.staffel()
                self.assertEqual(fehler.exception.grund, "konfiguration_ungueltig")


    def versuche(self, story):
        with kern.lesen() as db:
            zeile = db.execute("SELECT anzahl FROM takt_versuche WHERE schluessel = ?", (f"umsetzung::{story}",)).fetchone()
        return zeile["anzahl"] if zeile else 0

    def ohne_ziehen(self, eintrag):
        """Ein gezählter Lauf ohne Wirkung; die Zählung steht sonst hinter `_starten`."""
        takt._zaehlen(eintrag)
        return {"art": eintrag["art"], "agent": eintrag["agent"], "gegenstand": eintrag["gegenstand"], "status": "DECIDED", "grund": None, "run": "L-x",
                "is_error": False, "ursache": ""}

    def takt_ohne_ziehen(self):
        with mock.patch.object(takt, "_starten", side_effect=self.ohne_ziehen):
            return self.ok(takt.einmal(max_parallel=1))

    def versuche_setzen(self, story, anzahl):
        with kern.transaktion() as db:
            zustand = backlog.zustand(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())
            db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, ?, ?)",
                       (f"umsetzung::{story}", zustand, anzahl, int(anzahl >= takt.MAX_VERSUCHE)))

    def test_negativ_das_volle_fenster_setzt_den_halt_nicht_zurueck(self):
        erste, zweite, dritte = (self.story_bereit() for _ in range(3))
        self.werte(staffel_stories=1, staffel_fenster_min=30)
        self.story_gezogen(story=erste)
        self.versuche_setzen(zweite, takt.MAX_VERSUCHE - 1)
        self.versuche_setzen(dritte, takt.MAX_VERSUCHE)
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertEqual([bool(a.get("steht")) for a in arbeit if a["gegenstand"] == dritte], [True], "der Halt geht dem Fenster vor")
        self.assertIn({"gegenstand": zweite, "grund": "staffel_fenster_voll"}, uebersprungen)
        self.takt_ohne_ziehen()
        self.assertEqual((self.versuche(zweite), self.versuche(dritte)), (takt.MAX_VERSUCHE - 1, takt.MAX_VERSUCHE))
        self.um(30)
        self.takt_ohne_ziehen()
        self.assertEqual((self.versuche(zweite), self.versuche(dritte)), (takt.MAX_VERSUCHE, takt.MAX_VERSUCHE))
        arbeit = takt.faellige_arbeit()[0]
        self.assertEqual([bool(a.get("steht")) for a in arbeit if a["gegenstand"] in (zweite, dritte)], [True, True], "ohne fortsetzen keine Vergabe mehr")

    def test_negativ_ein_zaehler_mit_altem_zustand_faellt_auch_bei_vollem_fenster(self):
        erste, zweite = self.story_bereit(), self.story_bereit()
        self.werte(staffel_stories=1, staffel_fenster_min=30)
        self.story_gezogen(story=erste)
        self.versuche_setzen(zweite, 1)
        with kern.transaktion() as db:
            db.execute("UPDATE takt_versuche SET zustand = 'alt' WHERE schluessel = ?", (f"umsetzung::{zweite}",))
        self.takt_ohne_ziehen()
        self.assertEqual(self.versuche(zweite), 0)

    def test_alle_gaben_zurueck_wird_bei_vollem_fenster_genannt(self):
        erste, zweite = self.story_bereit(), self.story_bereit()
        self.werte(staffel_stories=1, staffel_fenster_min=30)
        self.story_gezogen(story=erste)
        with mock.patch.object(takt, "_gaben_zurueck", return_value=set(kern.modell()["teams"]["A1"]["umsetzung"])):
            uebersprungen = takt.faellige_arbeit()[1]
        self.assertEqual([u["grund"] for u in uebersprungen if u["gegenstand"] == zweite], ["alle_gaben_zurueck"])

    def is_alive_spuren(self):
        with kern.lesen() as db:
            nachrichten = [z["vorgang"] for z in db.execute("SELECT vorgang FROM nachrichten WHERE code = 'escalation.raise'")]
        return [e["daten"]["story"] for e in self.kette() if e["art"] == "isalive.eintrag"] + nachrichten

    def test_wer_auf_die_staffel_wartet_bekommt_keine_negative_pruefung(self):
        """Erster Durchgang, lange liegende Stories: Die zurückgehaltenen zählen nicht, obwohl das Fenster erst durch diesen Durchgang voll wird."""
        stories = [self.story_bereit() for _ in range(3)]
        self.werte(staffel_stories=1, staffel_fenster_min=600)
        self.um(60)
        self.takt_ohne_ziehen()
        self.assertTrue(set(self.is_alive_spuren()).isdisjoint(stories[1:]))
        self.assertTrue(kern.sperre_nehmen("a1-autor-1", stories[0], "run-laeuft", minuten=600))  # ein Lauf, der noch nicht gezogen hat, belegt das Fenster
        for _ in range(3):
            self.um(11)
            self.takt_ohne_ziehen()
        self.assertTrue(set(self.is_alive_spuren()).isdisjoint(stories[1:]))

    def test_abgelaufener_claim_am_vollen_fenster_wird_nicht_eskaliert(self):
        erste, zweite = self.story_bereit(), self.story_bereit()
        self.werte(staffel_stories=2, staffel_fenster_min=1000)
        self.story_gezogen(story=erste)
        self.story_gezogen(agent="a1-autor-2", story=zweite)
        self.um(260)
        for _ in range(3):
            self.takt_ohne_ziehen()
            self.um(11)
        self.assertEqual(self.is_alive_spuren(), [])

    def mit_wenigen_ut(self):
        pfad = kern.modell_pfad()
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        next(t for t in modell["teams"] if t["id"] == "A1")["umsetzung"] = ["a1-autor-1"]
        pfad.write_text(json.dumps(modell), encoding="utf-8")

    def test_wer_auf_einen_belegten_t_ut_wartet_steht_nicht(self):
        erste, zweite = self.story_bereit(), self.story_bereit()
        self.mit_wenigen_ut()
        self.story_gezogen(story=erste)
        self.um(60)
        for _ in range(3):
            self.takt_ohne_ziehen()
            self.um(11)
        self.assertNotIn(zweite, self.is_alive_spuren())

    def test_ein_retry_und_ein_abgelaufener_claim_zaehlen_als_ziehung(self):
        erste, zweite = self.story_bereit(), self.story_bereit()
        self.story_gezogen(story=zweite)
        m, retry = kern.modell(), {"art": "retry", "agent": "a1-autor-2", "gegenstand": "retry:V-1", "story": erste, "zustand": ""}
        self.werte(staffel_stories=5, staffel_fenster_min=1)
        with kern.lesen() as db:
            self.assertTrue(vergabe.neue_vergabe(db, retry, m))
            self.assertFalse(vergabe.neue_vergabe(db, retry | {"agent": "a1-teamcoach"}, m))
            self.assertFalse(vergabe.neue_vergabe(db, retry | {"story": zweite}, m), "ein offener Claim wird nicht neu gezogen")
        self.um(241)
        self.assertTrue(kern.sperre_nehmen("a1-autor-1", zweite, "run-1", minuten=60))
        self.assertTrue(kern.sperre_nehmen("a1-autor-2", "retry:V-99", "run-2", minuten=60))
        with kern.lesen() as db:
            self.assertTrue(vergabe.neue_vergabe(db, retry | {"story": zweite}, m))
            self.assertEqual((vergabe.rest(db), vergabe.rest(db, unterwegs=True)), (5, 3))

    def test_negativ_ungueltige_werte_halten_die_vergabe_an_nicht_den_durchgang(self):
        erste = self.story_bereit()
        for werte in ({"staffel_stories": 10}, {"staffel_stories": 1, "staffel_fenster_min": float("inf")}, {"staffel_stories": 1, "staffel_fenster_min": 1e300},
                      {"staffel_stories": float("inf"), "staffel_fenster_min": 30}):
            with self.subTest(werte=werte):
                kern.json_schreiben(kern.konfiguration_pfad(), werte)
                ergebnis = self.takt_ohne_ziehen()
                self.assertIn({"gegenstand": erste, "grund": "konfiguration_ungueltig"}, ergebnis["uebersprungen"])
                self.um(20)
                self.assertNotIn("umsetzung", [g["art"] for g in ergebnis["gestartet"]])
                with self.als("a1-autor-1"):
                    self.nein(backlog.ziehen(erste), "konfiguration_ungueltig")
        self.assertEqual(self.is_alive_spuren(), [], "den Wert setzt nur der Gründer: keine Eskalation je Story")
        meldungen = lambda: [e for e in self.kette() if e["art"] == "takt.staffel_ungueltig"]
        self.assertEqual(len(meldungen()), 1, "einmal, nicht je Durchgang")
        with kern.lesen() as db:
            self.assertEqual([z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = 'staffel:konfiguration'")], ["gruender"])
        kern.json_schreiben(kern.konfiguration_pfad(), {})
        self.takt_ohne_ziehen()
        kern.json_schreiben(kern.konfiguration_pfad(), {"staffel_stories": 10})
        self.takt_ohne_ziehen()
        self.assertEqual(len(meldungen()), 2, "nach gültigen Werten meldet der Takt neu")

    def retry_anlegen(self, story, agent="a1-autor-1", run="L-910"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, "
                       "kosten_usd, is_error, permission_denials, art) VALUES (?, ?, '', 'm', '', ?, '', '', 'betrieb', 'A', 'A1', '', ?, 1, 1, 0, 0, '[]', 'umsetzung')",
                       (run, agent, story, kern.jetzt_iso()))
            kennung = kern.neue_id(db, "V")
            db.execute("INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) "
                       "VALUES (?, 'retry', ?, '', '', '', 'g', '{}', 'stabs-agent', '', 'offen', ?)", (kennung, run, kern.jetzt_iso()))
        ordner = kern.laufzeit() / "laeufe" / run
        ordner.mkdir(parents=True)
        (ordner / "auftrag.md").write_text("Baue.", encoding="utf-8")
        return kennung

    def retry_lage(self, kennung):
        """(gestartet, Grund des Übersprungs, Status des Verbs) nach einem Durchgang."""
        ergebnis, gegenstand = self.takt_ohne_ziehen(), f"retry:{kennung}"
        with kern.lesen() as db:
            status = db.execute("SELECT status FROM verben WHERE id = ?", (kennung,)).fetchone()["status"]
        return (gegenstand in [g["gegenstand"] for g in ergebnis["gestartet"]],
                next((u["grund"] for u in ergebnis["uebersprungen"] if u["gegenstand"] == gegenstand), None), status)

    def test_negativ_retry_startet_nicht_solange_der_t_ut_eine_andere_story_haelt(self):
        erste, zweite = self.story_bereit(), self.story_bereit()
        self.story_gezogen(story=zweite)
        kennung = self.retry_anlegen(erste)
        self.assertEqual(self.retry_lage(kennung), (False, "ut_hat_claim", "offen"))
        with self.als("a1-autor-1"):
            self.ok(backlog.zurueckgeben(zweite, "geht so nicht"))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (zweite,))
        with mock.patch.object(takt, "_freier_ut", return_value="a1-autor-2"):
            self.assertEqual(self.retry_lage(kennung), (True, None, "offen"))

    def test_negativ_retry_wartet_auch_auf_eine_vergabe_desselben_durchgangs_oder_einen_lauf(self):
        erste, zweite = self.story_bereit(), self.story_bereit()
        kennung = self.retry_anlegen(erste)
        with mock.patch.object(takt, "_freier_ut", side_effect=lambda team, belegt, *_: "a1-autor-1" if "a1-autor-2" in belegt else "a1-autor-2"):
            self.assertEqual(self.retry_lage(kennung), (False, "ut_hat_claim", "offen"))
        self.assertTrue(kern.sperre_nehmen("a1-autor-1", zweite, "run-1", minuten=60))
        with kern.lesen() as db:
            self.assertTrue(vergabe.gebunden(db, "a1-autor-1", erste))
            self.assertFalse(vergabe.gebunden(db, "a1-autor-1", zweite), "der Lauf an der Story selbst bindet nicht")
            self.assertFalse(vergabe.gebunden(db, "a1-autor-2", erste))

    def test_negativ_retry_bei_ungueltigen_werten_nennt_den_richtigen_grund(self):
        kennung = self.retry_anlegen(self.story_bereit())
        self.werte(staffel_stories=10)
        self.assertEqual(self.retry_lage(kennung), (False, "konfiguration_ungueltig", "offen"))


class OhneEmpfaenger(Grundlage):
    """Eine Story, deren Rolle nicht auflösbar ist, hält nur sich selbst auf, nicht den Durchgang von Is-alive."""

    def durchgang(self):
        uebersprungen = []
        takt._is_alive_reagieren(kern.modell(), takt._naechster_akteur, [], uebersprungen, [])
        return uebersprungen

    def test_die_story_danach_wird_geprueft_und_eskaliert(self):
        self.story()
        self.story(kennung="S-2", claim="a1-autor-2")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET team = 'gibt-es-nicht' WHERE id = 'S-1'")
        self.assertEqual(self.durchgang(), [])
        for kennung in ("S-1", "S-2"):
            self.abstand_vergeht(kennung=kennung)
        self.assertEqual(self.durchgang(), [{"gegenstand": "S-1", "grund": "empfaenger_unbekannt", "stufe": "T-PO"}])
        self.assertEqual([(n["vorgang"], n["an"]) for n in self.eskalationen()], [("S-2", "a1-po")])
        self.assertNotEqual(is_alive_wecken.is_alive_waechter.herzschlag_lesen(), "", "der Durchgang lief bis zum Ende")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET team = 'A1' WHERE id = 'S-1'")
        self.abstand_vergeht(kennung="S-1")
        self.assertEqual(self.durchgang(), [])
        self.assertEqual([n["vorgang"] for n in self.eskalationen()], ["S-2", "S-1"], "auflösbar: Die Folge ging nicht verloren")

    def ohne_team(self, kennung="S-1"):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET team = 'gibt-es-nicht' WHERE id = ?", (kennung,))

    def weigerungen(self):
        hinweise = [(n["an"], n["vorgang"]) for n in self.nachrichten() if n["von"] == "takt"]
        return [(e["ergebnis"], e["daten"]["story"], e["daten"]["pruefung"]) for e in self.kette() if e["art"] == "isalive.unzustellbar"], hinweise

    def test_die_weigerung_steht_einmal_in_der_kette_und_beim_gruender(self):
        self.story()
        self.ohne_team()
        self.assertEqual((self.durchgang(), self.durchgang()), ([], []))
        fall = {"gegenstand": "S-1", "grund": "empfaenger_unbekannt", "stufe": "T-PO"}
        self.abstand_vergeht()
        self.assertEqual((self.durchgang(), self.durchgang()), ([fall], [fall]))
        self.abstand_vergeht()
        self.assertEqual(self.durchgang(), [fall])
        self.assertEqual(self.weigerungen(), ([("REFUSED", "S-1", 2)], [("gruender", "S-1")]))
        self.assertEqual(self.eskalationen(), [])

    def test_negativ_vor_dem_pruefabstand_steht_keine_eskalation_an(self):
        self.story()
        self.ohne_team()
        self.durchgang()
        self.assertEqual(self.durchgang(), [])
        self.assertEqual(self.weigerungen(), ([], []))

    def test_negativ_eine_story_die_nicht_steht_wird_nicht_gefuehrt(self):
        for zustand in ("laeuft", "haengt", "wartet"):
            with self.subTest(zustand=zustand):
                with kern.transaktion() as db:
                    db.execute("DELETE FROM eintraege")
                    db.execute("DELETE FROM takt_versuche")
                self.story()
                self.ohne_team()
                self.durchgang()
                self.abstand_vergeht()
                with mock.patch.object(is_alive, "einordnen", return_value=zustand):
                    self.assertEqual(self.durchgang(), [])
                self.assertEqual(self.weigerungen(), ([], []))


class Migration(FirmaTest):
    def test_tabelle_ziehungen_steht_und_ist_leer(self):
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ziehungen").fetchone()[0], 0)
            self.assertIsNotNone(db.execute("SELECT 1 FROM migrationen WHERE name LIKE '%_ziehungen'").fetchone())
