"""S-461 (G-11, H-36, GC-Z05; Z-38 A-k9): die Weckbremse. Auf Stub-Ebene (M-15): echte Durchgänge `takt.einmal` mit dem falschen Claude, die Uhr ist
`kern.jetzt` und wird im Test gestellt (M-4).

- T-25: Der Halt nach MAX_VERSUCHE je Arbeit und Zustand bleibt, wie er war (Regression), auch nach Ablauf des Fensters der Bremse.
- T-26: Läuft der Lauf beim nächsten Durchgang noch (`laeuft`), bleibt die Zählerzeile in `takt_versuche`, wie sie ist (H-36).
- Die Bremse: höchstens N Weckrufe je T Minuten je Story und Agent ohne neuen Commit oder Bericht; N und T sind Daten der Weck-Tabelle."""
import json
import re
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from hilfe import schreibe_json
from test_prueflauf import PRODUKT, PrueflaufTest

import backlog
import bus
import kern
import launcher
import takt
import weckregeln
import werkstatt

AGENT = "a1-autor-1"


class Bremse(PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.versatz = timedelta()
        echt = lambda: datetime.now(timezone.utc)
        uhr = mock.patch.object(kern, "jetzt", lambda: echt() + self.versatz)
        uhr.start()
        self.addCleanup(uhr.stop)
        self.zaehler = 0

    def vor(self, minuten):
        self.versatz += timedelta(minutes=minuten)

    def zeile(self, regel, **werte):
        pfad = kern.modell_pfad()
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        next(z for z in modell["platforms"]["wecken"] if z["id"] == regel).update(werte)
        schreibe_json(pfad, modell)

    def neuer_zustand(self, story):
        """Ein anderer Zustand ohne Commit und Bericht: Der Zähler des Halts beginnt neu, nur die Bremse sieht die Weckrufe weiter."""
        self.zaehler += 1
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET geaendert = ? WHERE id = ?", (f"2000-01-01T00:00:{self.zaehler:02d}+00:00", story))

    def durchgang(self, story):
        """(Agenten, die an der Story geweckt wurden, Gründe, mit denen sie übersprungen wurde)."""
        daten = self.ok(takt.einmal())
        return ([g["agent"] for g in daten["gestartet"] if g["gegenstand"] == story],
                [u["grund"] for u in daten["uebersprungen"] if u["gegenstand"] == story])

    def wecken(self, story, mal):
        for nummer in range(mal):
            self.neuer_zustand(story)
            self.assertEqual(self.durchgang(story), ([AGENT], []), f"Weckruf {nummer + 1}")

    def gebremst(self, story):
        self.neuer_zustand(story)
        self.assertEqual(self.durchgang(story), ([], ["weckbremse"]))

    def zeilen(self, anfang):
        with kern.lesen() as db:
            return {z["schluessel"]: (z["zustand"], z["anzahl"], z["gemeldet"])
                    for z in db.execute("SELECT * FROM takt_versuche").fetchall() if z["schluessel"].startswith(anfang)}

    def meldungen(self):
        return [z for z in self.kette() if z["art"] == "takt.weckbremse"]

    def empfaenger(self, story):
        with kern.lesen() as db:
            return sorted(z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE von = 'takt' AND vorgang = ?", (story,)).fetchall())


class Negativ(Bremse):
    def test_der_vierte_weckruf_im_fenster_unterbleibt_und_wird_genau_einmal_gemeldet(self):
        story = self.story_bereit()
        self.wecken(story, 3)
        self.assertEqual(self.meldungen(), [])
        for _ in range(3):
            self.gebremst(story)
        self.assertEqual(len(self.meldungen()), 1)
        self.assertEqual(self.empfaenger(story), ["a1-po", "stabs-agent"])
        self.assertEqual(self.zeilen("weckbremse:")[f"weckbremse:{story}:{AGENT}"][1:], (3, 1))
        with kern.lesen() as db:
            self.assertNotIn(f"weckbremse:{story}:{AGENT}", backlog.gemeldet_aktuell(db), "eine Pause auf Zeit ist kein Fall ohne Wirkung")

    def test_je_story_und_agent(self):
        story = self.story_bereit()
        self.wecken(story, 3)
        m = kern.modell()
        arbeit = lambda agent, kennung: takt._arbeit("umsetzung", agent, kennung, "x", story=kennung, zustand="bereit|1|x")
        with kern.lesen() as db:
            self.assertIsNotNone(weckregeln.gebremst(db, m, arbeit(AGENT, story)))
            self.assertIsNone(weckregeln.gebremst(db, m, arbeit("a1-autor-2", story)))
            self.assertIsNone(weckregeln.gebremst(db, m, arbeit(AGENT, "S-999")))

    def test_die_arten_zaehlen_zusammen_und_vorgemerkte_zaehlen_mit(self):
        story = self.story_bereit()
        m = kern.modell()
        weiter = takt._arbeit("umsetzung", AGENT, story, "x", story=story, zustand="weiter|gezogen|1|1")
        for _ in range(2):
            weckregeln.vormerken(m, takt._arbeit("retry", AGENT, "retry:VB-1", "x", story=story))
        with kern.lesen() as db:
            self.assertIsNone(weckregeln.gebremst(db, m, weiter))
            self.assertEqual(weckregeln.gebremst(db, m, weiter, vorgemerkt=1)["rufe"], 3)

    def test_ohne_lauf_zaehlt_kein_weckruf(self):
        story = self.story_bereit()
        verweigert = {"status": "REFUSED", "grund": "laeuft", "id": None, "daten": {}}
        with mock.patch.object(launcher, "lauf", return_value=verweigert):
            for _ in range(5):
                self.neuer_zustand(story)
                self.assertEqual(self.durchgang(story), ([AGENT], []))
        self.assertEqual([z[1] for z in self.zeilen("weckbremse:").values()], [0])
        self.wecken(story, 3)
        self.gebremst(story)

    def test_ungueltige_bremse_weckt_niemanden(self):
        story = self.story_bereit()
        for wert in (None, {}, {"hoechstens": 3}, {"hoechstens": 0, "fenster_minuten": 30}, {"hoechstens": 3, "fenster_minuten": "30"},
                     {"hoechstens": True, "fenster_minuten": 30}):
            with self.subTest(bremse=wert):
                self.zeile("umsetzung", bremse=wert)
                self.assertEqual(self.durchgang(story), ([], ["weckregel_ungueltig"]))


class WiederErlaubt(Bremse):
    def test_nach_neuem_bericht(self):
        story = self.story_bereit()
        self.wecken(story, 3)
        self.gebremst(story)
        with self.als(AGENT):
            fence = self.ok(backlog.ziehen(story))["fence"]
            self.ok(backlog.bericht_abgeben(story, fence, "Zwischenstand", fertig=False))
        self.assertEqual(self.zeilen("weckbremse:"), {})
        self.assertEqual(self.durchgang(story), ([AGENT], []))

    def test_nach_neuem_commit(self):
        self.produkt()
        story = self.story_bereit(pruefung="unittest")
        self.wecken(story, 3)
        self.gebremst(story)
        with self.als(AGENT):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        self.assertNotEqual(self.zeilen("weckbremse:"), {}, "Ziehen und Arbeitsbaum sind weder Commit noch Bericht")
        (ordner / "a.txt").write_text("A\n", encoding="utf-8")
        with self.als(AGENT):
            self.ok(werkstatt.commit_erstellen(story, fence, PRODUKT, "Änderung"))
        self.assertEqual(self.zeilen("weckbremse:"), {})
        self.assertEqual(self.durchgang(story), ([AGENT], []))

    def test_nach_ablauf_von_t(self):
        story = self.story_bereit()
        self.wecken(story, 3)
        self.vor(29)
        self.gebremst(story)
        self.vor(1)
        self.wecken(story, 3)
        self.gebremst(story)
        self.assertEqual(len(self.meldungen()), 1, "derselbe Fall ohne Commit oder Bericht wird nicht neu gemeldet")

    def test_nach_ablauf_von_t_bei_greifendem_halt_weiter_kein_wecken(self):
        story = self.story_bereit()
        for _ in range(takt.MAX_VERSUCHE):
            self.assertEqual(self.durchgang(story), ([AGENT], []))
        self.vor(31)
        self.assertEqual(self.durchgang(story), ([], ["ohne_wirkung"]))
        self.assertEqual(self.meldungen(), [])


class T25(Bremse):
    def test_t25_halt_nach_max_versuche_je_arbeit_und_zustand_unveraendert(self):
        self.assertEqual(takt.MAX_VERSUCHE, 3)
        story = self.story_bereit()
        self.zeile("umsetzung", bremse={"hoechstens": 100, "fenster_minuten": 30})  # die Bremse greift hier nie
        for _ in range(3):
            self.assertEqual(self.durchgang(story), ([AGENT], []))
        self.assertEqual(self.zeilen("umsetzung::")[f"umsetzung::{story}"][1:], (3, 0))
        for _ in range(2):
            self.assertEqual(self.durchgang(story), ([], ["ohne_wirkung"]))
        # wie bisher: die Haltmeldung der Umsetzung (`steht`) schreibt MAX_RUNDEN in die gemeldete Zeile
        self.assertEqual(self.zeilen("umsetzung::")[f"umsetzung::{story}"][1:], (takt.MAX_RUNDEN, 1))
        self.neuer_zustand(story)
        self.assertEqual(self.durchgang(story), ([AGENT], []), "ein neuer Zustand zählt neu")


class T26(Bremse):
    def test_t26_laufender_lauf_laesst_die_zeile_des_weckzaehlers(self):
        """H-36: Beim nächsten Durchgang läuft der Lauf noch. Die Zeile fällt nicht und beginnt nicht neu, der Halt greift danach nach dem dritten Weckruf."""
        story = self.story_bereit()
        for _ in range(2):
            self.assertEqual(self.durchgang(story), ([AGENT], []))
        vorher = (self.zeilen("umsetzung::"), self.zeilen("weckbremse:"))
        self.assertEqual(vorher[0][f"umsetzung::{story}"][1], 2)
        self.assertTrue(kern.sperre_nehmen(AGENT, story, "run-laeuft", minuten=60))
        for _ in range(3):
            self.assertEqual(self.durchgang(story), ([], ["laeuft"]))
            self.assertEqual((self.zeilen("umsetzung::"), self.zeilen("weckbremse:")), vorher)
        kern.sperre_loesen(AGENT, story, "run-laeuft")
        self.assertEqual(self.durchgang(story), ([AGENT], []))
        self.assertEqual(self.durchgang(story), ([], ["ohne_wirkung"]))

    def test_t26_ohne_laufenden_lauf_faellt_die_zeile_nicht_mehr_faelliger_arbeit(self):
        story = self.story_bereit()
        self.assertEqual(self.durchgang(story), ([AGENT], []))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (story,))
        self.durchgang(story)
        self.assertEqual(self.zeilen("umsetzung::"), {})


class Daten(Bremse):
    def test_geaenderte_zeile_aendert_n_und_t_ohne_codeaenderung(self):
        story = self.story_bereit()
        self.zeile("umsetzung", bremse={"hoechstens": 1, "fenster_minuten": 5})
        self.wecken(story, 1)
        self.gebremst(story)
        self.vor(4)
        self.gebremst(story)
        self.vor(1)
        self.wecken(story, 1)
        self.zeile("umsetzung", bremse={"hoechstens": 2, "fenster_minuten": 5})
        self.wecken(story, 1)
        self.gebremst(story)


class S165AuftragUndBremse(Bremse):
    """O165r (k1, k5): Der Auftrag von oben (Auftrags-Code `task.deliverable.request` vom E-PO an den T-PO seiner Einheit) weckt den T-PO über seinen Eingang
    und umgeht die Weckbremse nie: Er hebt die Bremse des T-UT an der Story nicht auf, und hält die Bremse den T-PO selbst an der Story, weckt er ihn nicht.
    Geändert gegenüber O165 (Grund in Ergebnisdatei der Umsetzung): `code_senden` mit `auftrag_an` ist kein Weg mehr (Befund high); der Test war nicht trennscharf, weil
    der neue Weg nur den T-PO weckt und die Bremse des T-UT ihn nie betraf (Befund low). Am Stand O165 rot: `task.deliverable.request` weckte dort
    niemanden, und eine Bremse am T-PO sah der Eingang nicht."""

    CODE = "task.deliverable.request"

    def eingang_von(self, agent):
        return [a["zustand"] for a in takt.faellige_arbeit()[0] if a["art"] == "eingang" and a["agent"] == agent]

    def geweckt_fuer(self, nachricht, agent="a1-po"):
        return any(nachricht in re.split(r"[^A-Za-z0-9-]+", z) for z in self.eingang_von(agent))

    def t_po_bremsen(self, story):
        """Drei Weckrufe des T-PO an der Story (Regel abnahme, Bremse 3 je 30 Minuten), ohne Commit und Bericht."""
        m = kern.modell()
        for _ in range(3):
            weckregeln.vormerken(m, takt._arbeit("abnahme", "a1-po", story, "x", story=story))
        with kern.lesen() as db:
            self.assertTrue(weckregeln.an_der_story_gebremst(db, m, story, "a1-po"))
            self.assertFalse(weckregeln.an_der_story_gebremst(db, m, story, AGENT))

    def test_s165_k5_weckbremse_greift_weiter(self):
        story = self.story_bereit()
        self.wecken(story, 3)
        self.gebremst(story)
        with self.als("einheit-a-po"):
            daten = self.ok(bus.code_senden("a1-po", self.CODE, story))
        self.assertTrue(daten["weckt"])
        self.assertTrue(self.geweckt_fuer(daten["id"]), self.eingang_von("a1-po"))
        self.neuer_zustand(story)
        lauf = self.ok(takt.einmal())
        self.assertNotIn(AGENT, [g["agent"] for g in lauf["gestartet"]])
        self.assertIn("weckbremse", [u["grund"] for u in lauf["uebersprungen"] if u["gegenstand"] == story])
        self.assertEqual(self.zeilen("weckbremse:")[f"weckbremse:{story}:{AGENT}"][1], 3, "der Auftrag zählt und löscht keinen Weckruf")

    def test_s165r_k5_bremse_am_t_po_haelt_den_auftrag_von_oben(self):
        """Trennscharf für den neuen Weg: Hält die Bremse den T-PO an der Story, weckt ihn der Auftrag von oben zu dieser Story nicht (Übersprung `weckbremse`
        mit Agent und Nachricht), auch nicht in einem Durchgang; die Zeile der Bremse bleibt. Nach einem Bericht (`bremse_loesen`) weckt derselbe Auftrag.
        Umginge der neue Weg die Bremse, wäre die erste Zusicherung rot."""
        story = self.story_bereit()
        self.t_po_bremsen(story)
        with self.als("einheit-a-po"):
            daten = self.ok(bus.code_senden("a1-po", self.CODE, story))
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertFalse(self.geweckt_fuer(daten["id"]), [a["zustand"] for a in arbeit if a["art"] == "eingang" and a["agent"] == "a1-po"])
        self.assertIn({"gegenstand": story, "grund": "weckbremse", "agent": "a1-po", "nachricht": daten["id"]}, uebersprungen)
        lauf = self.ok(takt.einmal())
        self.assertNotIn(("a1-po", "eingang:a1-po"), [(g["agent"], g["gegenstand"]) for g in lauf["gestartet"]])
        self.assertEqual(self.zeilen("weckbremse:")[f"weckbremse:{story}:a1-po"][1], 3, "der Auftrag zählt keinen Weckruf und löscht keinen")
        with kern.transaktion() as db:
            weckregeln.bremse_loesen(db, story)
        self.assertTrue(self.geweckt_fuer(daten["id"]), self.eingang_von("a1-po"))

    def test_s165r_k5_bremse_an_anderer_story_haelt_nicht(self):
        """Gegenprobe: Die Bremse gilt je Story und Agent; ein Auftrag von oben zu einer anderen Story oder ohne Story weckt den T-PO."""
        story = self.story_bereit()
        self.t_po_bremsen(story)
        self.vorgaenge()
        with self.als("einheit-a-po"):
            daten = self.ok(bus.code_senden("a1-po", self.CODE, "V-1"))
        self.assertTrue(self.geweckt_fuer(daten["id"]), self.eingang_von("a1-po"))


class S165cBremseJeDecke(Bremse):
    """O165c (k4): Die Weckbremse gilt für jede Decke, die die Ausnahme im Modell nennt (ausgeliefert auto und ask), nicht nur für die, die erst die Ausnahme
    weckt. Hält die Bremse den T-PO an der Story, weckt ihn auch ein Auftrags-Code mit Decke auto vom E-PO nicht (Übersprung `weckbremse`), und die Antwort
    sagt `weckt: false`. Am Stand O165b rot: Dort weckte die Nachricht mit Decke auto über die Tabelle an der Bremse vorbei, und `code_senden` meldete
    `weckt: true` für die gebremste Nachricht mit Decke ask."""

    CODE = S165AuftragUndBremse.CODE
    eingang_von = S165AuftragUndBremse.eingang_von  # dieselben Helfer, ohne die Tests der Klasse ein zweites Mal zu erben
    geweckt_fuer = S165AuftragUndBremse.geweckt_fuer
    t_po_bremsen = S165AuftragUndBremse.t_po_bremsen

    def zeile_eingang(self, wert):
        pfad = kern.modell_pfad()
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        next(z for z in modell["platforms"]["wecken"] if z["id"] == "eingang")[weckregeln.AUFTRAG_FELD] = wert
        schreibe_json(pfad, modell)

    def test_s165c_k4_bremse_haelt_jede_genannte_decke(self):
        story = self.story_bereit()
        self.t_po_bremsen(story)
        with self.als("einheit-a-po"):
            auto = self.ok(bus.code_senden("a1-po", "task.reminder.followup", story))
            ask = self.ok(bus.code_senden("a1-po", self.CODE, story))
        self.assertEqual((auto["weckt"], ask["weckt"]), (False, False), "die Antwort sagt, was der Takt tut")
        arbeit, uebersprungen = takt.faellige_arbeit()
        for daten in (auto, ask):
            with self.subTest(id=daten["id"]):
                self.assertFalse(self.geweckt_fuer(daten["id"]), self.eingang_von("a1-po"))
                self.assertIn({"gegenstand": story, "grund": "weckbremse", "agent": "a1-po", "nachricht": daten["id"]}, uebersprungen)
        with kern.transaktion() as db:
            weckregeln.bremse_loesen(db, story)
        self.assertTrue(self.geweckt_fuer(auto["id"]) and self.geweckt_fuer(ask["id"]), self.eingang_von("a1-po"))

    def test_s165c_k4_gegenprobe_nicht_genannte_decke_weckt_die_tabelle(self):
        """Gegenprobe: Nennt die Ausnahme nur Decke ask, ist die Nachricht mit Decke auto keine der Ausnahme; sie weckt über die Tabelle wie jede andere, die
        mit Decke ask bleibt an der Bremse."""
        story = self.story_bereit()
        self.t_po_bremsen(story)
        self.zeile_eingang({"decken": ["ask"], "wege": ["e_po_an_t_po", "t_po_an_t_ut"]})
        with self.als("einheit-a-po"):
            auto = self.ok(bus.code_senden("a1-po", "task.reminder.followup", story))
            ask = self.ok(bus.code_senden("a1-po", self.CODE, story))
        self.assertEqual((auto["weckt"], ask["weckt"]), (True, False))
        self.assertTrue(self.geweckt_fuer(auto["id"]))
        self.assertFalse(self.geweckt_fuer(ask["id"]))


class S165eWartetGebremst(Bremse):
    """O165e (k2, Befund M2 der blinden Prüfung von O165d): Hält die Weckbremse den T-PO an der Story, sagt `wartet.weg` einer zurückgehaltenen Folgemeldung
    „Weckt derzeit nicht (Grund: weckbremse)“ und nicht mehr „Wecken wird sie in keinem Fall“: Löst ein Bericht oder Commit die Bremse, weckt dieselbe
    Nachricht bei der Zustellung. Am Stand O165d rot: Dort stand „in keinem Fall“, und der Text nannte keinen Grund."""

    CODE = "task.reminder.followup"  # Auftrags-Code mit Decke auto: Nachricht der Ausnahme, die Bremse hält sie
    eingang_von = S165AuftragUndBremse.eingang_von
    geweckt_fuer = S165AuftragUndBremse.geweckt_fuer
    t_po_bremsen = S165AuftragUndBremse.t_po_bremsen

    def test_s165e_k2_weckbremse_derzeit_mit_grund(self):
        story = self.story_bereit()
        self.t_po_bremsen(story)
        with self.als("einheit-a-po"):
            erste = self.ok(bus.code_senden("a1-po", self.CODE, story))["id"]
            self.ok(bus.inhalt_senden(erste, "Bitte die Story abnehmen."))
            folge = self.ok(bus.code_senden("a1-po", self.CODE, story))
        self.assertFalse(folge["weckt"])
        self.assertEqual(folge["wartet"], {"grund": bus.DUPLIKAT, "nachricht_id": erste,
                                           "weg": bus.WARTET_WEG_OHNE_WECKEN.format(id=erste, grund="weckbremse")})
        weg = folge["wartet"]["weg"]
        self.assertIn("Weckt derzeit nicht (Grund: weckbremse); ob sie bei der Zustellung weckt, entscheidet der Takt dann.", weg)
        self.assertNotIn("in keinem Fall", weg)
        with kern.transaktion() as db:
            weckregeln.bremse_loesen(db, story)
        with self.als("a1-po"):
            self.ok(bus.erledigen(erste, "delegate.task.done"))
        self.assertTrue(self.geweckt_fuer(folge["id"]), self.eingang_von("a1-po"))

    def test_s165e_k2_negativ_ohne_bremse_kein_grund(self):
        """Negativ: Ohne Bremse weckte dieselbe Folgemeldung ohne das Warten; der Text ist WARTET_WEG und nennt keinen Grund."""
        story = self.story_bereit()
        with self.als("einheit-a-po"):
            erste = self.ok(bus.code_senden("a1-po", self.CODE, story))["id"]
            self.ok(bus.inhalt_senden(erste, "Bitte die Story abnehmen."))
            folge = self.ok(bus.code_senden("a1-po", self.CODE, story))
        self.assertEqual(folge["wartet"]["weg"], bus.WARTET_WEG.format(id=erste))
        self.assertNotIn("Grund:", folge["wartet"]["weg"])
        self.assertIn("Ohne das Zurückhalten weckte sie derzeit", folge["wartet"]["weg"])


if __name__ == "__main__":
    unittest.main()
