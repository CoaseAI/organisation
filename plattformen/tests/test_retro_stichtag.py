"""0.16.0, Baustein 3: Team-Retro (T1), Lehren mit Artefakt (T2), Stichtage (T3), Arten retro und stichtag (T4, Abgleich in test_modell_je_art).

Geprüft: Retro einmal je (Team, Planung), auch nach `./firma start`; keine Retro für Paare, die vor der Grundlinie fertig waren; die Sitzung läuft mit der Art retro
und weckt mit dem Protokoll niemanden. Jede Weigerung von `lehre_buchen` und `entscheidung_pruefen`. Stichtag: Nachricht mit Decke ask, Arbeit `stichtag`
genau einmal, höchstens drei je Durchgang, je Agent eine offene Nachricht, nicht an den Architekten, Marken bleiben bei `./firma start`."""
import json
from datetime import timedelta

import falsches_claude
from test_launcher import LauferTest

import backlog
import bus
import controlling
import kern
import launcher
import nachweis
import retro
import sitzung
import takt

VERGANGEN, ZUKUNFT = "2026-01-01", "2099-01-01"
LEHRE_FRIST = (kern.jetzt() + timedelta(days=25)).date().isoformat()  # Entscheidung 154: in der Zukunft, höchstens 30 Tage


def termin_zeile(kennung):
    with kern.lesen() as db:
        return dict(db.execute("SELECT * FROM termine WHERE id = ?", (kennung,)).fetchone())


def marke(schluessel):
    with kern.lesen() as db:
        zeile = db.execute("SELECT * FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone()
    return dict(zeile) if zeile else None


class RetroTest(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()

    def retro_fertig(self):
        """Grundlinie setzen, dann die eine Story des Teams A1 abnehmen: Der Sprint ist fertig."""
        self.assertEqual(retro.anlegen(kern.modell()), [])
        story = self.story_abgenommen()
        return story, self.planung_von(story)["id"]


class Retro(RetroTest):
    def test_einmal_je_team_und_planung_auch_nach_start(self):
        _, planung_id = self.retro_fertig()
        neu = retro.anlegen(kern.modell())
        self.assertEqual(len(neu), 1)
        termin = termin_zeile(neu[0])
        self.assertEqual((termin["thema"], termin["von"], termin["runden"], termin["planung"], termin["status"]),
                         (f"Retro A1 {planung_id}", "takt", 2, "", "angefragt"))
        self.assertEqual(json.loads(termin["teilnehmer"]), ["a1-po", "a1-teamcoach", "a1-autor-1", "a1-autor-2"])
        self.assertEqual(marke(f"retro_termin:A1:{planung_id}")["zustand"], neu[0])
        self.assertEqual(self.letzter("retro.anlegen")["daten"]["id"], neu[0])
        self.assertEqual(retro.anlegen(kern.modell()), [], "einmal")
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))  # `./firma start` löscht Marken des Takts, diese nicht
        self.assertEqual(retro.anlegen(kern.modell()), [], "auch nach einem Start")
        takt._alte_versuche_entfernen([])
        self.assertIsNotNone(marke(f"retro_termin:A1:{planung_id}"), "BLEIBEN")

    def test_vor_der_grundlinie_fertig_keine_retro(self):
        story = self.story_abgenommen()
        planung_id = self.planung_von(story)["id"]
        self.assertEqual(retro.anlegen(kern.modell()), [], "erster Durchgang mit 0.16.0: keine Flut")
        self.assertEqual(marke(f"retro_termin:A1:{planung_id}")["zustand"], retro.VOR)
        self.assertIsNotNone(marke(retro.BEGINN))
        self.assertEqual(self.letzter("retro.beginn")["daten"]["ohne_retro"], [f"A1:{planung_id}"])
        self.assertEqual(retro.anlegen(kern.modell()), [])
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM termine WHERE von = 'takt'").fetchone())

    def test_offene_oder_nur_verworfene_story_keine_retro(self):
        self.assertEqual(retro.anlegen(kern.modell()), [])
        story = self.story_bereit()
        self.assertEqual(retro.anlegen(kern.modell()), [], "offene Story hält den Sprint")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (story,))
        self.assertEqual(retro.anlegen(kern.modell()), [], "nichts abgenommen")

    def test_takt_fuehrt_retro_mit_art_retro_ohne_wecken(self):
        self.retro_fertig()
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=f"Gelernt.\n{sitzung.ZUSTIMMUNG}"))
        daten = self.ok(takt.einmal())
        termin = next(g["gegenstand"] for g in daten["gestartet"] if g["art"] == "sitzung")
        self.assertTrue(retro.ist_retro(termin_zeile(termin)))
        self.assertEqual(termin_zeile(termin)["ende"], "einig")
        with kern.lesen() as db:
            arten = {z["agent"]: z["art"] for z in db.execute("SELECT agent, art FROM laeufe WHERE agent IN ('a1-po', 'a1-teamcoach', 'a1-autor-1', 'a1-autor-2')")}
            beitraege = db.execute("SELECT an FROM nachrichten WHERE code = 'meeting.contribute' AND vorgang = ?", (termin,)).fetchall()
            protokoll = db.execute("SELECT status, erledigt_code FROM nachrichten WHERE code = 'info.share' AND vorgang = ?", (termin,)).fetchall()
        self.assertEqual(arten, {"a1-po": "retro", "a1-teamcoach": "retro", "a1-autor-1": "retro", "a1-autor-2": "retro"})
        self.assertNotIn("takt", {b["an"] for b in beitraege}, "Beiträge gehen an einen Teilnehmer")
        self.assertEqual({(p["status"], p["erledigt_code"]) for p in protokoll}, {("erledigt", bus.MITWISSEN)}, "das Protokoll weckt niemanden")
        auftrag = next(a["argv"][1] for a in self.claude.aufrufe() if "a1-autor-1" in a["argv"])
        self.assertIn("lehre_buchen", auftrag)
        self.assertIn("Artefakt", auftrag.replace("artefakt", "Artefakt"))

    def test_gleiches_thema_von_einem_agenten_ist_keine_retro(self):
        with self.als("a1-po"):
            kennung = self.ok(bus.termin_anfragen(["a1-teamcoach"], "Retro A1 PL-1", runden=1))["id"]
        self.assertFalse(retro.ist_retro(termin_zeile(kennung)))
        with self.als("a1-po"):
            self.nein(retro.lehre_buchen("A1", "PL-1", "Lehre", "tests/x.py", "a1-po", LEHRE_FRIST), "retro_unbekannt")


class Lehre(RetroTest):
    def setUp(self):
        super().setUp()
        _, self.planung = self.retro_fertig()
        self.termin = retro.anlegen(kern.modell())[0]

    def buchen(self, agent="a1-autor-1", lehre="Kriterien vor dem Ziehen schärfen", artefakt="playbooks/team.md", akteur="a1-po", frist=LEHRE_FRIST, **rest):
        with self.als(agent):
            return retro.lehre_buchen(rest.get("team", "A1"), rest.get("planung", self.planung), lehre, artefakt, akteur, frist)

    def test_buchen_mit_artefakt(self):
        daten = self.ok(self.buchen())
        with kern.lesen() as db:
            zeile = dict(db.execute("SELECT * FROM massnahmen WHERE id = ?", (daten["id"],)).fetchone())
        self.assertEqual((zeile["ebene"], zeile["bezug"], zeile["akteur"], zeile["von"], zeile["status"]), ("team", "A1", "a1-po", "a1-autor-1", "offen"))
        self.assertEqual(zeile["was"], f"Retro {self.termin}: Kriterien vor dem Ziehen schärfen")
        self.assertEqual(zeile["notiz"], "Artefakt: playbooks/team.md")
        self.assertEqual(self.letzter("retro.lehre_buchen")["daten"]["sitzung"], self.termin)
        with self.als("a1-po"):  # Nachhalten behält das Artefakt
            self.ok(controlling.massnahme_nachhalten(daten["id"], "erledigt", "umgesetzt in Commit abc"))
            self.ok(controlling.massnahme_nachhalten(daten["id"], "erledigt", ""))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT notiz FROM massnahmen WHERE id = ?", (daten["id"],)).fetchone()[0], "Artefakt: playbooks/team.md")

    def test_weigerungen(self):
        self.nein(self.buchen(artefakt=""), "artefakt_fehlt")
        self.nein(self.buchen(artefakt="   "), "artefakt_fehlt")
        self.nein(self.buchen(agent="q1-po"), "nicht_teilnehmer")
        self.nein(self.buchen(agent="a1-po", planung="PL-99"), "retro_unbekannt")
        self.nein(self.buchen(akteur="gibt-es-nicht"), "unbekannte_identitaet")
        self.nein(self.buchen(frist="bald"), "frist_ungueltig")
        self.nein(self.buchen(lehre=""), "pflichtfeld_leer:lehre")
        for agent in ("a1-autor-1", "a1-teamcoach", "a1-po"):
            self.ok(self.buchen(agent=agent))
        self.nein(self.buchen(agent="a1-autor-2"), "zu_viele_lehren")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM massnahmen").fetchone()[0], 3)

    def test_altbestand_lehre_bleibt_angelegte_massnahme_zaehlt_nicht(self):
        """Retro je Planung: Lehren ohne Bezug zählen weiter, eine über `massnahme_anlegen` angelegte Maßnahme mit demselben Textanfang nicht."""
        echt = self.ok(self.buchen())["id"]
        with self.als("a1-po"):
            falsch = self.ok(controlling.massnahme_anlegen("team", "A1", f"Retro {self.termin}: erfunden", "a1-po", "2026-12-31"))["id"]
        with kern.lesen() as db:
            abschnitt = retro.schlussabschnitt(db, self.termin)
        self.assertIn(f"\nlehren: 1\n- {echt} · ", abschnitt)
        self.assertNotIn(falsch, abschnitt)


class Stichtag(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="stabs")

    def buchen(self, agent, stichtag=VERGANGEN, ebene="agent"):
        with self.als(agent):
            return self.ok(nachweis.entscheidung_buchen(ebene, "Titel", ["a", "b"], "a", "weil", "Kosten sinken", stichtag, ["Quelle"], "Bezug"))["id"]

    def offene(self, agent=None):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM nachrichten WHERE vorgang LIKE 'stichtag:%' AND status = 'offen' AND (? IS NULL OR an = ?) ORDER BY id",
                                                (agent, agent))]

    def test_weckt_einmal_ueber_die_arbeit_stichtag(self):
        kennung = self.buchen("a1-po")
        daten = self.ok(takt.einmal())
        self.assertIn(("stichtag", "a1-po", kennung), [(g["art"], g["agent"], g["gegenstand"]) for g in daten["gestartet"]])
        self.assertNotIn("eingang", [g["art"] for g in daten["gestartet"] if g["agent"] == "a1-po"], "Decke ask weckt nicht über den Eingang")
        nachricht = self.offene("a1-po")[0]
        self.assertEqual((nachricht["code"], nachricht["decke"], nachricht["von"], nachricht["vorgang"]), ("info.system.notice", "ask", "takt", f"stichtag:{kennung}"))
        self.assertEqual(self.letzter("nachweis.stichtag")["daten"]["id"], kennung)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT art FROM laeufe WHERE agent = 'a1-po'").fetchone()[0], "stichtag")
        self.assertEqual(marke(f"stichtag_marke:{kennung}")["anzahl"], 1)
        self.assertEqual([a for a in takt.faellige_arbeit()[0] if a["art"] == "stichtag"], [], "einmal")
        self.assertEqual([g for g in self.ok(takt.einmal())["gestartet"] if g["art"] == "stichtag"], [])
        self.assertEqual(len(self.offene("a1-po")), 1, "die Nachricht bleibt im Eingang, bis er prüft")

    def test_hoechstens_drei_laeufe_je_durchgang_nach_einem_hindernis(self):
        """Ohne Budget bleiben die Nachrichten offen und aufgestaut; ist das Budget da, starten trotzdem nur drei je Durchgang."""
        for agent in ("q1-po", "q1-teamcoach", "q2-po", "q2-teamcoach", "q1-controller-1"):
            self.buchen(agent)
        for _ in range(2):
            daten = self.ok(takt.einmal())
            self.assertEqual([g for g in daten["gestartet"] if g["art"] == "stichtag"], [])
            self.assertIn("budget", {u["grund"] for u in daten["uebersprungen"] if u.get("agent", "").startswith("q")})
        self.assertEqual(len(self.offene()), 5)
        self.budget(einheit="Q", betrag=50)
        daten = self.ok(takt.einmal())
        self.assertEqual(len([g for g in daten["gestartet"] if g["art"] == "stichtag"]), 3)
        self.assertEqual(len([u for u in daten["uebersprungen"] if u["grund"] == "stichtag_grenze"]), 2)
        self.assertEqual(len([g for g in self.ok(takt.einmal())["gestartet"] if g["art"] == "stichtag"]), 2)

    def test_zukunft_weckt_nicht(self):
        self.buchen("a1-po", ZUKUNFT)
        self.assertEqual(nachweis.stichtage_wecken(kern.modell()), [])

    def test_hoechstens_drei_agenten_je_durchgang_und_alle_faelligen_je_agent(self):
        erste = self.buchen("a1-po", "2026-01-01")
        zweite = self.buchen("a1-po", "2026-01-02")
        andere = [self.buchen(a, "2026-02-01") for a in ("a1-teamcoach", "q1-po", "q2-po", "stabs-agent")]
        self.buchen("unternehmensarchitekt", "2025-01-01", ebene="unternehmen")  # wird nie geweckt und belegt keinen Platz
        m = kern.modell()
        runde1 = nachweis.stichtage_wecken(m)
        self.assertEqual([r["entscheidung"] for r in runde1], [erste, zweite, andere[0], andere[1]], "älteste zuerst, drei Agenten mit allen fälligen")
        runde2 = nachweis.stichtage_wecken(m)
        self.assertEqual([r["entscheidung"] for r in runde2], andere[2:], "a1-po hat noch offene")
        self.assertEqual(nachweis.stichtage_wecken(m), [])
        dritte = self.buchen("a1-po", "2026-01-03")
        with self.als("a1-po"):
            self.ok(nachweis.entscheidung_pruefen(erste, True, "Kosten sind gesunken, siehe ./firma soll-ist"))
        self.assertEqual(nachweis.stichtage_wecken(m), [], "die zweite ist noch offen")
        with self.als("a1-po"):
            self.ok(nachweis.entscheidung_pruefen(zweite, True, "Beleg"))
        self.assertEqual([r["entscheidung"] for r in nachweis.stichtage_wecken(m)], [dritte])
        self.assertEqual(self.offene("unternehmensarchitekt"), [])

    def test_pruefen_und_weigerungen(self):
        kennung = self.buchen("a1-po")
        nachweis.stichtage_wecken(kern.modell())
        with self.als("a1-teamcoach"):
            self.nein(nachweis.entscheidung_pruefen(kennung, True, "Beleg"), "nicht_zustaendig")
        with self.als("a1-po"):
            self.nein(nachweis.entscheidung_pruefen("D-99", True, "Beleg"), "entscheidung_unbekannt")
            self.nein(nachweis.entscheidung_pruefen(kennung, "ja", "Beleg"), "eingetreten_ungueltig")
            self.nein(nachweis.entscheidung_pruefen(kennung, True, ""), "pflichtfeld_leer:notiz")
            self.nein(nachweis.entscheidung_pruefen(kennung, True, "x" * (nachweis.NOTIZ_MAX + 1)), "notiz_zu_lang")
            daten = self.ok(nachweis.entscheidung_pruefen(kennung, False, "Kosten gestiegen"))
            self.nein(nachweis.entscheidung_pruefen(kennung, True, "doch"), "bereits_geprueft")
        self.assertEqual(len(daten["nachrichten_geschlossen"]), 1)
        self.assertEqual(self.offene("a1-po"), [])
        eintrag = [e for e in self.kette() if e["art"] == "nachweis.entscheidung_pruefen" and e["ergebnis"] == "DECIDED"][-1]
        self.assertEqual((eintrag["agent"], eintrag["daten"]["eingetreten"], eintrag["daten"]["notiz"]), ("a1-po", False, "Kosten gestiegen"))
        self.assertEqual(marke(f"stichtag_marke:{kennung}")["zustand"], nachweis.STICHTAG_GEPRUEFT)

    def test_vorher_geprueft_weckt_nicht_und_marken_bleiben_bei_start(self):
        geprueft = self.buchen("a1-po")
        with self.als("a1-po"):
            self.ok(nachweis.entscheidung_pruefen(geprueft, True, "schon eingetreten"))
        geweckt = self.buchen("a1-teamcoach")
        self.assertEqual([r["entscheidung"] for r in nachweis.stichtage_wecken(kern.modell())], [geweckt])
        with self.als("a1-teamcoach"):
            self.ok(bus.erledigen(self.offene("a1-teamcoach")[0]["id"], "info.share"))
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        takt._alte_versuche_entfernen([])
        self.assertEqual(nachweis.stichtage_wecken(kern.modell()), [], "weder geprüft noch geweckt kommt wieder")

    def test_archivierter_agent_bekommt_nichts(self):
        self.buchen("a1-autor-1")
        m = kern.modell()
        m["agents"]["a1-autor-1"]["status"] = "archiviert"
        self.assertEqual(nachweis.stichtage_wecken(m), [])


if __name__ == "__main__":
    import unittest
    unittest.main()
