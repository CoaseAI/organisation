"""S-564 bis S-568 (Z-40 k1): P2 mehrstufig mit Barriere und Rollenbeiträgen, Prüfmodell, Einig und Schätzwert als Beitrag, Halt nur für die Betroffenen."""
import contextlib
import contextvars
import copy
import importlib
import inspect
import io
import json
import os
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest

from test_handlung_weg import architekt

import backlog
import bus
import cli
import freigabe
import kern
import launcher
import p2
import p2_halt
import p2_pruefmodell
import p2_runden
import planung
import profile
import server
import sitzung
import takt


class P2Test(FirmaTest):
    EIN = True
    PRUEFMODELL = "qs-pruefer-1"

    def setUp(self):
        super().setUp()
        if self.EIN:
            self.schalten("an")
        with kern.transaktion() as db:  # S-565: Das Prüfmodell erteilt nur der Gründer
            db.execute("INSERT INTO p2_pruefer (agent, erteilt) VALUES (?, ?)", (self.PRUEFMODELL, kern.jetzt_iso()))

    def paket(self, p, ebene="einheit", bezug="A"):
        with kern.lesen() as db:
            return p2_pruefmodell.paket(db, p, ebene, bezug, kern.modell())

    def bericht(self, paket, befunde=()):
        ids = [e["id"] for e in paket["eintraege"]]
        return {"paket_sha256": paket["paket_sha256"], "schritte": paket["schritte"], "text": "Alle Abhängigkeiten geprüft.", "geprueft": {art: ids for art in p2_pruefmodell.ARTEN}, "befunde": list(befunde)}

    def pruefen(self, p, ebene="einheit", bezug="A", befunde=()):
        with self.als(self.PRUEFMODELL):
            return p2_pruefmodell.pruefung_abgeben(p, ebene, bezug, self.bericht(self.paket(p, ebene, bezug), befunde))

    def geprueft(self, p, ebene, bezug):
        """Bestandene Prüfung der Abhängigkeiten zum heutigen Paket, wenn sie noch fehlt."""
        for _ in range(2):  # nach der Barriere zwei: Refinement 1 und Refinement 2
            with kern.lesen() as db:
                if p2_pruefmodell.bestanden(db, p, ebene, bezug, kern.modell()):
                    return
            self.ok(self.pruefen(p, ebene, bezug))

    def schalten(self, stand):
        """Der Schalter gehört dem Gründer, kein Code schreibt ihn: Der Test legt die Zeile selbst an."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO p2_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, 'Test', 'gruender', ?)", (kern.neue_id(db, "PS"), stand, kern.jetzt_iso()))

    def zeile(self, tabelle, kennung):
        with kern.lesen() as db:
            return db.execute(f"SELECT * FROM {tabelle} WHERE id = ?", (kennung,)).fetchone()

    def pflicht(self, eintrag):
        with kern.lesen() as db:
            return p2.pflichtrollen(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (eintrag,)).fetchone(), kern.modell())

    def beitraege(self, p, eintrag, ohne=()):
        """Jeder Beitragende gibt seinen Beitrag ab, außer den genannten Rollen."""
        zeile = self.zeile("eintraege", eintrag)
        self.geprueft(p, *(("einheit", zeile["einheit"]) if zeile["ebene"] == "feature" else ("team", zeile["team"])))
        for rolle, agent in self.pflicht(eintrag):
            if rolle not in ohne:
                with self.als(agent):
                    self.assertEqual(self.ok(p2.beitrag_abgeben(p, eintrag, "Beitrag"))["rolle"], rolle)

    def q_ohne_beitrag(self, p):
        with kern.lesen() as db:
            ziele = planung._ziele(db, p)
        with self.als("einheit-q-po"):
            for ziel in ziele:
                self.ok(planung.nicht_betroffen(p, ziel, "kein Beitrag"))

    def einheiten_durch(self, p, feature):
        self.beitraege(p, feature)
        self.q_ohne_beitrag(p)
        self.geprueft(p, "einheit", "A")
        for po in ("einheit-a-po", "einheit-q-po"):
            with self.als(po):
                self.ok(planung.einheit_fertig(p))
        self.assertEqual(self.zeile("planungen", p)["status"], "teams")

    def zwei_features(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        ziel = self.zeile("eintraege", feature)["parent"]
        with self.als("einheit-q-po"):
            q = self.ok(backlog.eintrag_anlegen("feature", "Feature", "Nutzer", "Nutzen", "Lücke", "hoch", parent=ziel, etappe="1", teams=["Q1"]))["id"]
            self.ok(backlog.kriterium_setzen(q, "f1", "Test grün", "urteil"))
            self.traeger_setzen(q)
            self.ok(backlog.bereit_setzen(q))
        return p, feature, q

    def in_teams(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        self.einheiten_durch(p, feature)
        return p, feature

    def story_ohne_beitraege(self, p, feature):
        """Bereite, eingeplante Story, der Sprint geschätzt; es fehlen nur die Rollenbeiträge."""
        story = self.story_entwurf(feature)
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(story, "s1", "Test grün", "urteil"))
        self.traeger_setzen(story)
        with self.als("a1-po"):
            self.ok(backlog.bereit_setzen(story))
        termin = self.sitzung_einig(p)
        with kern.lesen() as db:
            offen = [s["id"] for s in planung._sprints(db, p, "A1") if s["schaetzung_h"] is None]
        with self.als("a1-po"):
            for sprint in offen:
                self.ok(planung.sprint_schaetzen(sprint, 2.0, termin))
        return story

    def in_vorlage(self):
        p, feature = self.in_teams()
        story = self.story_ohne_beitraege(p, feature)
        self.beitraege(p, story)
        self.geprueft(p, "team", "A1")
        with self.als("a1-po"):
            self.assertEqual(self.ok(planung.team_fertig(p))["status"], "vorlage")
        return p, feature, story

    def beantragen(self, p):
        with self.als("stabs-agent"):
            return freigabe.freigabe_anfragen("planung", f"Planung {p}", "Probe", "keines", "ablehnen", "Vorlage", {"planung": p})

    def freigaben(self, p, status=None):
        with kern.lesen() as db:
            return sum(1 for z in db.execute("SELECT gegenstand, status FROM freigaben WHERE art = 'planung'")
                       if json.loads(z["gegenstand"]).get("planung") == p and status in (None, z["status"]))


class Beitraege(P2Test):
    def test_t60_team_fertig_ohne_beitrag_von_t_am_oder_t_ut(self):
        p, feature = self.in_teams()
        story = self.story_ohne_beitraege(p, feature)
        self.beitraege(p, story, ohne=("T-UT",))
        with self.als("a1-po"):
            antwort = self.nein(planung.team_fertig(p), "team_nicht_fertig")
        self.assertEqual(antwort["daten"]["luecken"], [f"rollenbeitrag_fehlt:{story}:T-UT"])
        with self.als("a1-autor-1"):
            self.ok(p2.beitrag_abgeben(p, story, "nur einer der beiden T-UT"))
        with self.als("a1-po"):
            self.nein(planung.team_fertig(p), "team_nicht_fertig")
        with self.als("a1-autor-2"):
            self.ok(p2.beitrag_abgeben(p, story, "der zweite"))
        self.geprueft(p, "team", "A1")
        with self.als("a1-po"):
            self.assertEqual(self.ok(planung.team_fertig(p))["status"], "vorlage")

    def test_t60_ohne_t_am(self):
        p, feature = self.in_teams()
        story = self.story_ohne_beitraege(p, feature)
        self.beitraege(p, story, ohne=("T-AM",))
        with self.als("a1-po"):
            antwort = self.nein(planung.team_fertig(p), "team_nicht_fertig")
        self.assertEqual(antwort["daten"]["luecken"], [f"rollenbeitrag_fehlt:{story}:T-AM"])

    def test_t50_zustimmungszeile_mitten_im_text(self):
        mitten = "Ich sage\nZUSTIMMUNG\naber erst nach der Klärung."
        self.assertFalse(sitzung.stimmt_zu(mitten))
        self.assertTrue(sitzung.stimmt_zu("Gut.\nZUSTIMMUNG"))
        self.assertIsNone(sitzung.schaetzung("ZUSTIMMUNG SP-1=2\nnoch offen", ["SP-1"]))
        self.assertEqual(sitzung.schaetzung("Gut.\nZUSTIMMUNG SP-1=2", ["SP-1"]), {"SP-1": 2.0})

    def test_einheit_fertig_je_fehlende_rolle(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        self.q_ohne_beitrag(p)
        for rolle in ("E-AM", "E-UT"):
            with self.subTest(rolle=rolle):
                with kern.transaktion() as db:
                    db.execute("DELETE FROM planung_beitraege")
                self.beitraege(p, feature, ohne=(rolle,))
                with self.als("einheit-a-po"):
                    antwort = self.nein(planung.einheit_fertig(p), "einheit_nicht_fertig")
                self.assertEqual(antwort["daten"]["luecken"], [f"rollenbeitrag_fehlt:{feature}:{rolle}"])

    def test_wer_nicht_beitragen_darf(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        for agent in ("einheit-a-po", "a1-autor-1", "einheit-q-teamcoach", "stabs-agent", "qs-pruefer-1"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(p2.beitrag_abgeben(p, feature, "Beitrag"), "kein_beitragender")
        with self.als("einheit-a-teamcoach"):
            self.nein(p2.beitrag_abgeben(p, feature, " "), "pflichtfeld_leer")
            self.nein(p2.beitrag_abgeben(p, feature, "x" * (p2.TEXT_MAX + 1)), "text_zu_lang")
            self.nein(p2.beitrag_abgeben(p, "F-999", "Beitrag"), "eintrag_nicht_in_planung")

    def test_unbesetzte_rolle_fehlt_und_kein_agent_zaehlt_doppelt(self):
        feature = self.feature_bereit()
        m = copy.deepcopy(kern.modell())
        m["units"]["A"]["tandem"]["teamcoach_agent"] = "a1-teamcoach"
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (feature,)).fetchone()
            rollen = p2.pflichtrollen(db, zeile, m)
            self.assertIn(("E-AM", "a1-teamcoach"), rollen)
            self.assertIn(("E-UT", None), rollen)
            m["units"]["A"]["tandem"]["teamcoach_agent"] = ""
            self.assertIn(("E-AM", None), p2.pflichtrollen(db, zeile, m))
            self.assertIn(f"rollenbeitrag_fehlt:{feature}:E-AM", p2.beitraege_fehlen(db, "PL-1", [zeile], m))

    def test_beitrag_gilt_nur_fuer_den_stand(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        self.beitraege(p, feature)
        self.q_ohne_beitrag(p)
        with self.als("einheit-q-po"):
            self.ok(planung.einheit_fertig(p))
        with self.als("einheit-a-po"):
            self.ok(backlog.kriterium_setzen(feature, "f1", "Test grün, neue Fassung", "urteil"))
            self.traeger_setzen(feature)
            antwort = self.nein(planung.einheit_fertig(p), "einheit_nicht_fertig")
        self.assertIn(f"rollenbeitrag_fehlt:{feature}:E-AM", antwort["daten"]["luecken"])
        with kern.lesen() as db:
            self.assertEqual(p2.offen_in_schritt1(db, p, "einheit", "A", kern.modell()), [], "die Barriere bleibt offen")
        self.beitraege(p, feature)
        self.geprueft(p, "einheit", "A")
        with self.als("einheit-a-po"):
            self.assertEqual(self.ok(planung.einheit_fertig(p))["status"], "teams")


class Barriere(P2Test):
    def test_barriere_offener_beitrag(self):
        """Ein offener Beitrag hält Refinement und fertig an, auch für die Einheit, die selbst fertig ist."""
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        self.q_ohne_beitrag(p)
        self.beitraege(p, feature, ohne=("E-AM",))
        with self.als("einheit-q-po"):
            antwort = self.nein(planung.einheit_fertig(p), "phase_nicht_frei")
        self.assertEqual(antwort["daten"]["offen"], ["A"])
        with kern.lesen() as db:
            self.assertTrue(planung._marke(db, p, "p2_einheit", "Q"), "die Weigerung nimmt die Marke nicht zurück")
            self.assertFalse(planung._marke(db, p, "p2_einheit", "A"))
            self.assertFalse(planung._marke(db, p, "einheit", "Q"))
        geweckt = [a[1] for a in self.arbeit()]
        self.assertEqual(geweckt, ["einheit-a-po"], "Q wartet an der Barriere und wird nicht geweckt")
        self.beitraege(p, feature)
        self.assertEqual(self.letzter("planung.schritt1")["daten"]["bezug"], ["A"])
        with self.als("einheit-q-po"):
            self.ok(planung.einheit_fertig(p))

    def arbeit(self):
        with kern.lesen() as db:
            return [a for a in planung.faellige_arbeit(db, kern.modell()) if a[0] == "planung_einheit"]

    def test_refinement_erst_nach_der_barriere(self):
        p, feature, q = self.zwei_features()
        self.beitraege(p, feature)
        with self.als("einheit-a-po"):
            self.nein(planung.abhaengigkeit_anfragen(feature, q, "braucht"), "phase_nicht_frei")
        self.beitraege(p, q)
        with self.als("einheit-a-po"):
            anfrage = self.ok(planung.abhaengigkeit_anfragen(feature, q, "braucht"))["id"]
        with self.als("einheit-q-po"):
            self.ok(planung.abhaengigkeit_annehmen(anfrage))
        self.geprueft(p, "einheit", "Q")
        with self.als("einheit-q-po"):
            self.ok(planung.einheit_fertig(p))

    def test_refinement_2_erst_ohne_offene_anfrage(self):
        p, feature, q = self.zwei_features()
        self.beitraege(p, feature)
        self.beitraege(p, q)
        self.geprueft(p, "einheit", "A")
        with kern.transaktion() as db:
            plan = planung._planung(db, p)
            p2.fertig_pruefen(db, plan, "einheit", "A", kern.modell())
            db.execute("INSERT INTO abhaengigkeiten (id, planung, von_feature, auf_feature, grund, status, angefragt_von, erstellt) "
                       "VALUES ('AB-9', ?, ?, 'F-9', 'braucht', 'offen', 'einheit-q-po', ?)", (p, q, kern.jetzt_iso()))
            with self.assertRaises(kern.Verweigert) as fehler:
                p2.fertig_pruefen(db, plan, "einheit", "A", kern.modell())
            self.assertEqual((fehler.exception.grund, fehler.exception.daten["anfragen"]), ("phase_nicht_frei", ["AB-9"]))

    def test_vorgaengerin_der_story_erst_nach_der_barriere(self):
        p, feature = self.in_teams()
        eins, zwei = self.story_ohne_beitraege(p, feature), self.story_ohne_beitraege(p, feature)
        self.beitraege(p, eins)
        with self.als("a1-po"):
            self.nein(planung.story_vorgaenger_setzen(zwei, eins), "phase_nicht_frei")
        self.beitraege(p, zwei)
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_setzen(zwei, eins))
        self.geprueft(p, "team", "A1")
        with self.als("a1-po"):
            self.ok(planung.team_fertig(p))

    def test_frist_erinnert_und_eskaliert_und_die_barriere_bleibt_zu(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        m, beginn = kern.modell(), kern.jetzt()
        with kern.transaktion() as db:
            self.assertEqual(p2.fristen(db, m, beginn), [])
            self.assertEqual(p2.fristen(db, m, beginn + timedelta(minutes=29)), [])
            self.assertEqual(p2.fristen(db, m, beginn + timedelta(minutes=31)), [(p, "einheit", "", "erinnert")])
            self.assertEqual(p2.fristen(db, m, beginn + timedelta(minutes=44)), [])
            self.assertEqual(p2.fristen(db, m, beginn + timedelta(minutes=46)), [(p, "einheit", "", "eskaliert")])
            self.assertEqual(p2.fristen(db, m, beginn + timedelta(minutes=999)), [], "je Barriere einmal")
            gesendet = [(z["an"], z["code"]) for z in db.execute("SELECT an, code FROM nachrichten WHERE vorgang = ? AND von = 'planung' ORDER BY rowid", (p,))]
        self.assertEqual(gesendet, [("einheit-a-po", "auftrag_an"), ("einheit-q-po", "auftrag_an"), (kern.STAB_AGENT, "escalation.raise")])
        self.beitraege(p, feature)
        with self.als("einheit-a-po"):
            self.nein(planung.einheit_fertig(p), "phase_nicht_frei")

    def test_frist_der_teams_eskaliert_an_den_e_po(self):
        p, _ = self.in_teams()
        m, beginn = kern.modell(), kern.jetzt()
        with kern.transaktion() as db:
            p2.fristen(db, m, beginn)
            self.assertEqual(p2.fristen(db, m, beginn + timedelta(minutes=45)), [(p, "team", "A", "erinnert"), (p, "team", "A", "eskaliert")])
            an = db.execute("SELECT an FROM nachrichten WHERE code = 'escalation.raise' AND vorgang = ?", (p,)).fetchone()["an"]
        self.assertEqual(an, "einheit-a-po")

    def test_takt_schreibt_die_startmarke(self):
        self.feature_bereit()
        self.assertEqual(p2.fristen_takt(kern.modell()), [])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM p2_barrieren").fetchone()[0], 1)
        self.assertIs(takt.p2, p2)

    def test_impuls_beginnt_von_vorn(self):
        p, _ = self.in_teams()
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", p, "anders schneiden", "schnitt"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM planung_beitraege").fetchone()[0], 0)
            self.assertEqual(sorted(p2.offen_in_schritt1(db, p, "einheit", "A", kern.modell())), ["A", "Q"])


class Freigaben(P2Test):
    def test_null_freigaben_ohne_alle_beitraege(self):
        p, feature, story = self.in_vorlage()
        with kern.lesen() as db:
            alle = [tuple(z) for z in db.execute("SELECT * FROM planung_beitraege ORDER BY rowid")]
        self.assertEqual(len(alle), 6)

        def setzen(zeilen):
            with kern.transaktion() as db:
                db.execute("DELETE FROM planung_beitraege")
                db.executemany("INSERT INTO planung_beitraege VALUES (?, ?, ?, ?, ?, ?, ?)", zeilen)

        for fehlt in [[z] for z in alle] + [alle]:
            with self.subTest(fehlt=[(z[1], z[2], z[3]) for z in fehlt]):
                setzen([z for z in alle if z not in fehlt])
                # (a) regulärer Weg, (b) direkter Antrag
                with kern.transaktion() as db:
                    db.execute("UPDATE planungen SET status = 'teams' WHERE id = ?", (p,))
                with self.als("a1-po"):
                    self.nein(planung.team_fertig(p), "team_nicht_fertig")
                with kern.transaktion() as db:
                    db.execute("UPDATE planungen SET status = 'vorlage' WHERE id = ?", (p,))
                self.assertEqual(self.freigaben(p), 0, "regulärer Weg")
                self.nein(self.beantragen(p), "rollenbeitrag_fehlt")
                self.assertEqual(self.freigaben(p), 0, "direkter Antrag")
        setzen(alle)
        antrag = self.ok(self.beantragen(p))["id"]
        # (c) direkter Aufruf der Erteilung
        for fehlt in [[z] for z in alle] + [alle]:
            with self.subTest(erteilung=[(z[1], z[2], z[3]) for z in fehlt]):
                setzen([z for z in alle if z not in fehlt])
                with self.als(None):
                    self.nein(freigabe.erteilen(antrag, "gruender"), "rollenbeitrag_fehlt")
                self.assertEqual((self.freigaben(p, "erteilt"), self.zeile("planungen", p)["status"]), (0, "beantragt"))
        setzen(alle)
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
        self.assertEqual((self.freigaben(p, "erteilt"), self.zeile("planungen", p)["status"]), (1, "freigegeben"))


    def test_null_freigaben_auf_dem_feature_weg(self):
        """Regulärer Weg ab Phase B, je mit genau einem und mit allen fehlenden Beiträgen zum Feature."""
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        self.q_ohne_beitrag(p)
        alle = self.pflicht(feature)
        self.assertEqual(sorted({rolle for rolle, _ in alle}), ["E-AM", "E-UT"])
        self.geprueft(p, "einheit", "A")
        for fehlt in [[paar] for paar in alle] + [alle]:
            with self.subTest(fehlt=fehlt):
                with kern.transaktion() as db:
                    db.execute("DELETE FROM planung_beitraege WHERE planung = ?", (p,))
                for rolle, agent in alle:
                    if (rolle, agent) not in fehlt:
                        with self.als(agent):
                            self.ok(p2.beitrag_abgeben(p, feature, "Beitrag"))
                with self.als("einheit-a-po"):
                    self.nein(planung.einheit_fertig(p), "einheit_nicht_fertig")
                self.nein(self.beantragen(p))
                self.assertEqual((self.freigaben(p), self.zeile("planungen", p)["status"]), (0, "einheiten"))
                with kern.transaktion() as db:
                    for status in ("teams", "vorlage"):
                        db.execute("UPDATE planungen SET status = ? WHERE id = ?", (status, p))
                        with self.assertRaises(kern.Verweigert) as fehler:
                            p2.freigabe_pruefen(db, p)
                        self.assertEqual(fehler.exception.grund, "rollenbeitrag_fehlt")
                    db.execute("UPDATE planungen SET status = 'einheiten' WHERE id = ?", (p,))
                self.assertEqual(self.freigaben(p), 0)


class Runden(P2Test):
    def scheitern(self, p, feature, nummer):
        befund = {"regel": "G-51:recht", "art": "recht", "kennung": feature, "schwere": "hoch", "text": "fehlt", "quelle": "umfeld"}
        with kern.transaktion() as db:  # Eine neue Fassung je Runde, sonst wäre es dasselbe Paket.
            db.execute("UPDATE eintraege SET was = ? WHERE id = ?", (f"Fassung {nummer}", feature))
        return self.pruefen(p, befunde=[befund])

    def gesendet(self, p):
        with kern.lesen() as db:
            return [(z["an"], z["code"]) for z in db.execute("SELECT an, code FROM nachrichten WHERE vorgang = ? AND von = 'planung' ORDER BY rowid", (p,))]

    def test_runden_nach_dem_konsequenzmodell(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        with self.als("stabs-agent"):
            self.nein(p2_runden.impuls_geben(p, "einheit", "A", "zu früh"), "impuls_nicht_faellig")
        for nummer in (1, 2):
            self.assertEqual(self.ok(self.scheitern(p, feature, nummer))["urteil"], "nicht_bestanden")
        self.assertEqual(self.gesendet(p), [(kern.STAB_AGENT, bus.AUFTRAG)])
        self.nein(self.scheitern(p, feature, 3), "runde_ohne_impuls")
        with kern.lesen() as db:
            plan = planung._planung(db, p)
            self.assertTrue(p2.wartet(db, plan, "einheit", "A", kern.modell()), "ohne Impuls weckt der Takt den E-PO nicht")
            vorher = p2.takt_stand(db, plan, "einheit", "A", kern.modell())
        with self.als("einheit-a-po"):
            self.nein(p2_runden.impuls_geben(p, "einheit", "A", "selbst"), "nur_eskalationsstelle")
        with self.als("stabs-agent"):
            self.nein(p2_runden.impuls_geben(p, "team", "A1", "falsche Phase"), "bezug_unbekannt")
            self.assertEqual(self.ok(p2_runden.impuls_geben(p, "einheit", "A", "Impuls von außen"))["runde"], 3)
            self.nein(p2_runden.impuls_geben(p, "einheit", "A", "noch einer"), "impuls_nicht_faellig")
        with kern.lesen() as db:
            self.assertFalse(p2.wartet(db, plan, "einheit", "A", kern.modell()))
            self.assertNotEqual(p2.takt_stand(db, plan, "einheit", "A", kern.modell()), vorher)
        self.ok(self.scheitern(p, feature, 3))
        self.nein(self.scheitern(p, feature, 4), "runde_ohne_impuls")
        with self.als("stabs-agent"):
            self.assertEqual(self.ok(p2_runden.impuls_geben(p, "einheit", "A", "andere Systematik"))["runde"], 4)
        self.ok(self.scheitern(p, feature, 4))
        self.assertEqual(self.gesendet(p)[-1], ("gruender", "escalation.raise"))
        self.nein(self.scheitern(p, feature, 5), "runden_erschoepft")
        with self.als("stabs-agent"):
            self.nein(p2_runden.impuls_geben(p, "einheit", "A", "noch einer"), "impuls_nicht_faellig")
        with kern.lesen() as db:
            self.assertEqual((p2_runden.gescheitert(db, p, "einheit", "A", "pruefung"), p2_runden.gescheitert(db, p, "einheit", "A", "refinement")), (4, 0))
            self.assertEqual(p2_runden.sperre(db, p, "einheit", "Q"), "", "je Gegenstand ein eigener Zähler")
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", p, "anders schneiden", "schnitt"))
        with kern.lesen() as db:
            self.assertEqual(p2_runden.sperre(db, p, "einheit", "A"), "")

    def test_je_anlass_eine_runde_und_je_ebene_ihr_geber(self):
        p, _ = self.in_teams()
        m = kern.modell()
        with kern.transaktion() as db:
            plan = planung._planung(db, p)
            for anlass in ("x", "x", "y"):
                p2_runden.scheitert(db, plan, "team", "A1", anlass, m)
            p2_runden.scheitert(db, plan, "einheit", "A", "z", m)
            self.assertEqual((p2_runden.gescheitert(db, p, "team", "A1", "pruefung"), p2_runden.gescheitert(db, p, "einheit", "A", "refinement")), (2, 0))
            with self.assertRaises(kern.Verweigert) as fehler:
                p2_runden.pruefen(db, plan, "team", "A1")
            self.assertEqual(fehler.exception.grund, "runde_ohne_impuls")
        self.assertEqual(self.gesendet(p)[-1], ("einheit-a-po", bus.AUFTRAG))
        with self.als("stabs-agent"):
            self.nein(p2_runden.impuls_geben(p, "team", "A1", "falscher Geber"), "nur_eskalationsstelle")
        with self.als("einheit-a-po"):
            self.ok(p2_runden.impuls_geben(p, "team", "A1", "Impuls"))
        with kern.transaktion() as db:
            p2_runden.scheitert(db, plan, "team", "A1", "v", m)
            p2_runden.scheitert(db, plan, "team", "A1", "w", m)
        self.assertEqual(self.gesendet(p)[-1], ("einheit-a-po", "escalation.raise"))


class Ausgeschaltet(P2Test):
    EIN = False

    def test_ohne_schalter_laeuft_die_planung_wie_bisher(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)
        self.assertEqual(p["p2"], "alt")
        with self.als("einheit-a-teamcoach"):
            self.nein(p2.beitrag_abgeben(p["id"], feature, "Beitrag"), "p2_ausgeschaltet")
        self.story_bereit(feature)
        self.assertEqual(self.planung_von(feature)["status"], "freigegeben")
        self.assertEqual(p2.fristen_takt(kern.modell()), [])

    def test_einschalten_laesst_eine_laufende_planung_in_ruhe(self):
        feature = self.feature_bereit()
        self.schalten("an")
        self.story_bereit(feature)
        self.assertEqual(self.planung_von(feature)["status"], "freigegeben")

    def test_ausschalten_lockert_keine_begonnene_planung(self):
        self.schalten("an")
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        self.schalten("aus")
        self.q_ohne_beitrag(p)
        with self.als("einheit-a-po"):
            self.nein(planung.einheit_fertig(p), "einheit_nicht_fertig")

    def test_impuls_hebt_den_bestand_auf_pflicht(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", p, "noch aus", "schnitt"))
        self.assertEqual(self.planung_von(feature)["p2"], "alt", "ohne Schalter bleibt es dabei")
        with self.als("stabs-agent"):
            self.nein(p2_runden.impuls_geben(p, "einheit", "A", "Impuls"), "p2_ausgeschaltet")
        self.schalten("an")
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", p, "jetzt an", "schnitt"))
        self.assertEqual(self.planung_von(feature)["p2"], "pflicht")
        with kern.lesen() as db:
            self.assertTrue(p2.gilt(db, p))

    def test_unbekannter_wert_zaehlt_als_pflicht(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        self.schalten("an")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET p2 = 'irgendwas' WHERE id = ?", (p,))
            self.assertTrue(p2.gilt(db, p))

    def test_bestand_bekommt_alt(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        with kern.transaktion() as db:
            db.execute("ALTER TABLE planungen DROP COLUMN p2")
            kern._schritt_stufenplanung(db, set())
            self.assertEqual(db.execute("SELECT p2 FROM planungen WHERE id = ?", (p,)).fetchone()["p2"], "alt")
            db.execute("UPDATE planungen SET p2 = 'pflicht' WHERE id = ?", (p,))
            kern._schritt_stufenplanung(db, set())
            self.assertEqual(db.execute("SELECT p2 FROM planungen WHERE id = ?", (p,)).fetchone()["p2"], "pflicht")

    def test_daten_fail_closed(self):
        gut = p2.stufen()
        self.assertIsNone(gut["folge_nach_frist"], "Gründer setzt")
        for aenderung in ({"rollen": {"feature": ["E-AM"], "story": ["T-AM", "T-UT"]}}, {"frist_min": 0}, {"frist_min": True}, {"eskalation_prozent": 99},
                          {"eskalation_an": {"einheit": "Stab"}}, {"eskalation_an": {"einheit": "Architekt", "team": "E-PO"}}, {"folge_nach_frist": "weiter"}, {"version": 2}):
            with self.subTest(aenderung=aenderung), self.assertRaises(kern.Verweigert) as fehler:
                p2.stufen({**gut, **aenderung})
            self.assertEqual(fehler.exception.grund, "p2_stufen_ungueltig")

    def test_den_schalter_schreibt_nur_der_weg_des_gruenders(self):
        stellen = [datei.name for datei in sorted(p2.DATEI.parent.glob("*.py")) for _ in range(datei.read_text(encoding="utf-8").count("INTO p2_schalter"))]
        self.assertEqual(stellen, ["p2.py"])
        rumpf = inspect.getsource(p2._schalten)
        self.assertIn("INTO p2_schalter", rumpf)
        self.assertLess(rumpf.index("nur_gruender_terminal"), rumpf.index("INTO p2_schalter"))

    def test_beitrag_ist_kein_werkzeug(self):
        self.assertNotIn("beitrag_abgeben", [w.__name__ for w in backlog.WERKZEUGE])
        self.assertFalse(hasattr(p2, "WERKZEUGE"))


class Pruefmodell(P2Test):
    def befund(self, kennung, **anders):
        return {"regel": "G-51:recht", "art": "recht", "kennung": kennung, "schwere": "hoch", "text": "braucht ein Recht, das keine Rolle hat", "quelle": "umfeld", **anders}

    def mit_vermutungen(self):
        """Feature der Einheit A mit je einer Vermutung zu Einheit, Plattform und Recht."""
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        with self.als("einheit-a-po"):
            ids = {art: self.ok(p2_pruefmodell.vermutung_melden(feature, art, bezug, "vermutlich"))["id"]
                   for art, bezug in (("einheit", "Q"), ("plattform", "backlog"), ("recht", "plan.budget.submit"))}
        return p, feature, ids

    def test_pruefmodell_abhaengigkeiten(self):
        """Das Prüfmodell bekommt Einheiten, Plattformen und Rechte und muss zu jeder Art antworten; ein Befund hält Schritt 1 und jede Freigabe an."""
        p, feature, ids = self.mit_vermutungen()
        paket = self.paket(p)
        self.assertEqual(paket["umfeld"]["einheit"], ["A", "Q"])
        self.assertIn("backlog", paket["umfeld"]["plattform"])
        self.assertIn("plan.budget.submit", paket["umfeld"]["recht"])
        self.assertEqual({v["art"] for v in paket["vermutungen"]}, {"einheit", "plattform", "recht"})
        for art in p2_pruefmodell.ARTEN:
            with self.subTest(ohne=art):
                bericht = self.bericht(paket)
                del bericht["geprueft"][art]
                with self.als(self.PRUEFMODELL):
                    antwort = self.nein(p2_pruefmodell.pruefung_abgeben(p, "einheit", "A", bericht), "pruefmodell_unvollstaendig")
                self.assertEqual(antwort["daten"]["arten"], [art])
        self.assertEqual(self.ok(self.pruefen(p, befunde=[self.befund(feature)]))["urteil"], "nicht_bestanden")
        for rolle, agent in self.pflicht(feature):
            with self.als(agent):
                self.ok(p2.beitrag_abgeben(p, feature, "Beitrag"))
        with self.als("einheit-a-po"):
            self.nein(planung.einheit_fertig(p), "phase_nicht_frei")
        with kern.lesen() as db:
            self.assertEqual(p2._pruefmodell_offen(db, p)[0], "pruefmodell_offen:einheit:A")
        with kern.transaktion() as db, self.assertRaises(kern.Verweigert) as fehler:
            p2.freigabe_pruefen(db, p)
        self.assertEqual(fehler.exception.grund, "pruefmodell_offen")

    def test_vermutung_sperrt_den_abschluss_bis_zugesagt_oder_verworfen(self):
        p, feature, ids = self.mit_vermutungen()
        ziel = self.zeile("eintraege", feature)["parent"]
        with self.als("einheit-a-po"):
            self.nein(p2_pruefmodell.vermutung_klaeren(ids["recht"], False, "doch nicht"), "phase_nicht_frei")
        with self.als("einheit-q-po"):
            q = self.ok(backlog.eintrag_anlegen("feature", "Feature", "Nutzer", "Nutzen", "Lücke", "hoch", parent=ziel, etappe="1", teams=["Q1"]))["id"]
            self.ok(backlog.kriterium_setzen(q, "f1", "Test grün", "urteil"))
            self.traeger_setzen(q)
            self.ok(backlog.bereit_setzen(q))
        self.beitraege(p, feature)
        self.beitraege(p, q)
        with self.als("einheit-a-po"):
            self.assertEqual(self.nein(planung.einheit_fertig(p), "vermutung_offen")["daten"]["luecken"], [f"vermutung_offen:{v}" for v in ids.values()])
            self.ok(p2_pruefmodell.vermutung_klaeren(ids["recht"], False, "die Rolle hat es"))
            self.ok(p2_pruefmodell.vermutung_klaeren(ids["plattform"], True, "zugesagt"))
            self.nein(p2_pruefmodell.vermutung_klaeren(ids["plattform"], True, "noch einmal"), "status_falsch")
            self.nein(p2_pruefmodell.vermutung_klaeren(ids["einheit"], True, "zugesagt"), "kante_fehlt")
            anfrage = self.ok(planung.abhaengigkeit_anfragen(feature, q, "braucht"))["id"]
        with self.als("einheit-q-po"):
            self.ok(planung.abhaengigkeit_annehmen(anfrage))
        with self.als("einheit-a-po"):
            self.ok(p2_pruefmodell.vermutung_klaeren(ids["einheit"], True, "Kante angenommen"))
            self.assertEqual(self.schritt(p), "P2.7")
            self.nein(planung.einheit_fertig(p), "pruefmodell_offen")
        self.geprueft(p, "einheit", "A")
        with self.als("einheit-a-po"):
            self.ok(planung.einheit_fertig(p))

    def schritt(self, p, ebene="einheit", bezug="A"):
        return self.paket(p, ebene, bezug)["schritte"][0]

    def test_je_schritt_ein_bericht(self):
        """Kein Bericht bescheinigt einen Schritt, der noch nicht begonnen hat; fertig braucht die Validierung nach Refinement 1 und nach Refinement 2."""
        p, feature, q = self.zwei_features()
        self.beitraege(p, feature)
        self.assertEqual(self.schritt(p), "P2.7")
        self.nein(self.pruefen(p), "phase_nicht_frei")
        self.beitraege(p, q)
        with self.als("einheit-a-po"):
            vermutung = self.ok(p2_pruefmodell.vermutung_melden(feature, "plattform", "backlog", "vermutlich"))["id"]
        self.nein(self.pruefen(p), "vermutung_offen")
        with self.als("einheit-a-po"):
            self.ok(p2_pruefmodell.vermutung_klaeren(vermutung, True, "gibt es"))
            anfrage = self.ok(planung.abhaengigkeit_anfragen(feature, q, "braucht"))["id"]
        self.nein(self.pruefen(p), "phase_nicht_frei")
        with self.als("einheit-q-po"):
            self.ok(planung.abhaengigkeit_annehmen(anfrage))
        self.ok(self.pruefen(p))
        self.assertEqual(self.schritt(p), "P2.9")
        with self.als("einheit-a-po"):
            self.nein(planung.einheit_fertig(p), "pruefmodell_offen")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET qualitaet = 'sehr hoch' WHERE id = ?", (feature,))
        self.assertEqual(self.schritt(p), "P2.9", "Refinement 2 ändert Einträge, nicht die Kanten")
        self.ok(self.pruefen(p))
        with kern.transaktion() as db:
            self.assertTrue(p2_pruefmodell.bestanden(db, p, "einheit", "A", kern.modell()))
            db.execute("DELETE FROM abhaengigkeiten")
            self.assertFalse(p2_pruefmodell.bestanden(db, p, "einheit", "A", kern.modell()))
            self.assertEqual(p2_pruefmodell.paket(db, p, "einheit", "A", kern.modell())["schritte"], ["P2.7"], "andere Kanten, neue Prüfung")

    def abgestimmt(self):
        """A und Q haben je ein Feature, sind durch Schritt 1, und A hat fertig gemeldet."""
        p, feature, q = self.zwei_features()
        self.beitraege(p, feature)
        self.beitraege(p, q)
        self.geprueft(p, "einheit", "A")
        with self.als("einheit-a-po"):
            self.ok(planung.einheit_fertig(p))
        return p, feature, q

    def marke(self, p, ebene, bezug):
        with kern.lesen() as db:
            return planung._marke(db, p, ebene, bezug)

    def test_neue_kante_nimmt_beiden_seiten_die_fertig_marke(self):
        p, feature, q = self.abgestimmt()
        self.assertTrue(self.marke(p, "einheit", "A"))
        with self.als("einheit-a-po"):
            anfrage = self.ok(planung.abhaengigkeit_anfragen(feature, q, "braucht"))["id"]
        self.assertFalse(self.marke(p, "einheit", "A"), "der Bericht von A kennt die Kante nicht")
        with self.als("einheit-q-po"):
            self.ok(planung.abhaengigkeit_annehmen(anfrage))
        self.geprueft(p, "einheit", "Q")
        with self.als("einheit-q-po"):
            self.assertEqual(self.ok(planung.einheit_fertig(p))["status"], "einheiten")
        with kern.lesen() as db:
            self.assertIn("einheit-a-po", [a[1] for a in planung.faellige_arbeit(db, kern.modell()) if a[0] == "planung_einheit"], "A wird wieder geweckt")
        with self.als("einheit-a-po"):
            self.nein(planung.einheit_fertig(p), "pruefmodell_offen")
        self.geprueft(p, "einheit", "A")
        with self.als("einheit-a-po"):
            self.assertEqual(self.ok(planung.einheit_fertig(p))["status"], "teams")

    def test_kein_uebergang_mit_veralteter_marke(self):
        p, feature, q = self.abgestimmt()
        self.geprueft(p, "einheit", "Q")
        with kern.transaktion() as db:  # an den Verben vorbei: Der Bericht von A besteht nicht mehr, die Marke sitzt noch
            db.execute("UPDATE p2_pruefungen SET urteil = 'nicht_bestanden' WHERE planung = ? AND bezug = 'A'", (p,))
        with self.als("einheit-q-po"):
            self.assertEqual(self.ok(planung.einheit_fertig(p))["status"], "einheiten")
        self.assertEqual((self.marke(p, "einheit", "A"), self.marke(p, "einheit", "Q")), (False, True))

    def test_neue_story_kante_nimmt_dem_anderen_team_die_marke(self):
        p, feature = self.in_teams()
        eins, zwei = self.story_ohne_beitraege(p, feature), self.story_ohne_beitraege(p, feature)
        with kern.transaktion() as db, mock.patch.object(planung, "_teams_der_planung", lambda db, kennung: ["A1", "Q1"]):
            db.execute("UPDATE eintraege SET team = 'Q1' WHERE id = ?", (zwei,))
            for team in ("A1", "Q1"):
                db.execute("INSERT INTO planung_fertig VALUES (?, 'team', ?, 'x', 't')", (p, team))
            with mock.patch.object(p2, "luecken", lambda *a, **k: []), mock.patch.object(p2_pruefmodell, "offen", lambda db, k, e, bezug, m: ["x"] if bezug == "Q1" else []):
                self.assertEqual(p2.marken_pruefen(db, p, kern.modell()), ["Q1"])
            self.assertEqual([planung._marke(db, p, "team", t) for t in ("A1", "Q1")], [True, False])
            for team, andere in (("A1", "Q1"), ("Q1", "A1")):
                vorher = p2_pruefmodell.paket(db, p, "team", team, kern.modell())["paket_sha256"]
                db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'x', 't')", (zwei, eins))
                self.assertNotEqual(p2_pruefmodell.paket(db, p, "team", team, kern.modell())["paket_sha256"], vorher, f"die Kante zu {andere} zählt auch für {team}")
                db.execute("DELETE FROM story_vorgaenger")

    def test_paket_enthaelt_die_felder_der_abhaengigkeit(self):
        p, feature, q = self.zwei_features()
        paket = self.paket(p)
        self.assertEqual([(e["id"], e["einheit"], e["teams"], e["etappe"]) for e in paket["eintraege"]], [(feature, "A", ["A1"], "1")])
        self.assertTrue(paket["eintraege"][0]["konsequenz"] and paket["eintraege"][0]["qualitaet"] and paket["eintraege"][0]["kriterien"])
        self.assertEqual([(f["id"], f["einheit"], f["teams"]) for f in paket["features"]], sorted([(feature, "A", ["A1"]), (q, "Q", ["Q1"])]))
        self.beitraege(p, feature)
        self.beitraege(p, q)
        with self.als("einheit-a-po"):
            anfrage = self.ok(planung.abhaengigkeit_anfragen(feature, q, "braucht"))["id"]
        with self.als("einheit-q-po"):
            self.ok(planung.abhaengigkeit_annehmen(anfrage))
        self.assertEqual(self.paket(p)["feature_kanten"], [{"von": feature, "auf": q, "status": "angenommen"}])
        self.geprueft(p, "einheit", "A")
        self.geprueft(p, "einheit", "Q")
        for po in ("einheit-a-po", "einheit-q-po"):
            with self.als(po):
                self.ok(planung.einheit_fertig(p))
        story = self.story_entwurf(feature)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET aendert = 'a.py', braucht = 'b.md', erzeugt = 'c.md' WHERE id = ?", (story,))
        paket = self.paket(p, "team", "A1")
        self.assertEqual([(e["id"], e["team"], e["parent"], e["aendert"], e["braucht"], e["erzeugt"]) for e in paket["eintraege"]],
                         [(story, "A1", feature, "a.py", "b.md", "c.md")])
        self.assertEqual(paket["feature_kanten"], [{"von": feature, "auf": q, "status": "angenommen"}], "mit Feature-Graph")

    def test_fremdes_recht_entwertet_keinen_bericht(self):
        p, feature, ids = self.mit_vermutungen()
        self.ok(self.pruefen(p))
        m = copy.deepcopy(kern.modell())
        blueprint = m["blueprints"]["abnahmepruefer"]
        blueprint["autonom"] = [*blueprint["autonom"], "ganz.neues.recht"]
        with kern.lesen() as db:
            self.assertIn("ganz.neues.recht", p2_pruefmodell.paket(db, p, "einheit", "A", m)["umfeld"]["recht"])
            self.assertTrue(p2_pruefmodell.bestanden(db, p, "einheit", "A", m))
            with mock.patch.object(p2_pruefmodell, "umfeld", lambda m: {"einheit": ["A", "Q"], "plattform": ["backlog"], "recht": []}):
                self.assertFalse(p2_pruefmodell.bestanden(db, p, "einheit", "A", m), "das Recht der eigenen Vermutung ist weg")

    def test_nachreichen_in_der_vorlage(self):
        """Kommt in der Vorlage ein Umsetzer dazu oder ändert sich die Festlegung der Prüfmodelle, hängt die Planung nicht: Beitrag und Bericht lassen sich nachreichen."""
        p, feature, story = self.in_vorlage()
        with kern.transaktion() as db:
            db.execute("DELETE FROM planung_beitraege WHERE planung = ? AND eintrag = ? AND agent = 'a1-autor-2'", (p, story))
            db.execute("DELETE FROM p2_pruefungen WHERE planung = ? AND ebene = 'team'", (p,))
        self.nein(self.beantragen(p), "rollenbeitrag_fehlt")
        with self.als("a1-autor-2"):
            self.ok(p2.beitrag_abgeben(p, story, "nachgereicht"))
        self.nein(self.beantragen(p), "pruefmodell_offen")
        self.geprueft(p, "team", "A1")
        self.ok(self.beantragen(p))

    def test_zusage_nur_mit_beleg(self):
        p, feature, q = self.zwei_features()
        m = kern.modell()
        rechte = p2_pruefmodell.umfeld(m)["recht"]
        with kern.transaktion() as db:
            plan = planung._planung(db, p)
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (feature,)).fetchone()
            pruefe = lambda art, bezug: p2_pruefmodell.zusage_fehlt(db, plan, zeile, art, bezug, m)
            self.assertEqual(pruefe("plattform", "backlog"), "")
            self.assertEqual(pruefe("plattform", "gibt-es-nicht"), "zusage_ohne_beleg")
            beteiligt = [kern.blueprint_von(m["agents"][a], m) for a in ("einheit-a-po", *(a for _, a in p2.pflichtrollen(db, zeile, m)))]
            hat = {r for r in rechte if any(r in [*(b.get("autonom") or []), *(b.get("freigabe") or [])] and r not in (b.get("tabu") or []) for b in beteiligt)}
            for recht in rechte:
                self.assertEqual(pruefe("recht", recht), "" if recht in hat else "zusage_ohne_beleg", recht)
            self.assertEqual(pruefe("recht", "gibt.es.nicht"), "zusage_ohne_beleg")
            self.assertEqual(pruefe("artefakt", "docs/x.md"), "zusage_ohne_beleg")
            self.assertEqual(pruefe("einheit", "Q"), "kante_fehlt")
            db.execute("INSERT INTO abhaengigkeiten (id, planung, von_feature, auf_feature, grund, status, angefragt_von, erstellt) "
                       "VALUES ('AB-9', ?, ?, ?, 'braucht', 'angenommen', 'einheit-a-po', 't')", (p, feature, q))
            self.assertEqual((pruefe("einheit", "Q"), pruefe("artefakt", "docs/x.md")), ("", ""))
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (q,))
            self.assertEqual((pruefe("einheit", "Q"), pruefe("artefakt", "docs/x.md")), ("kante_fehlt", "zusage_ohne_beleg"), "die Kante zeigt auf ein verworfenes Feature")

    def test_vermutung_weigerungen(self):
        feature = self.feature_bereit()
        melden = p2_pruefmodell.vermutung_melden
        with self.als("einheit-a-po"):
            self.nein(melden(feature, "wetter", "x", "g"), "art_unbekannt")
            for art in ("einheit", "plattform", "recht"):
                self.nein(melden(feature, art, "gibt-es-nicht", "g"), "bezug_unbekannt")
            self.nein(melden("F-999", "einheit", "Q", "g"), "eintrag_nicht_in_planung")
            self.ok(melden(feature, "artefakt", "docs/irgendwas.md", "g"))
            self.nein(melden(feature, "artefakt", "docs/irgendwas.md", "g"), "duplikat")
            self.nein(p2_pruefmodell.vermutung_klaeren("VM-999", True, "g"), "vermutung_unbekannt")
            self.nein(p2_pruefmodell.vermutung_klaeren("VM-1", "ja", "g"), "zugesagt_ungueltig")
        for agent in ("einheit-q-po", "a1-po", "einheit-a-teamcoach"):
            with self.als(agent):
                self.nein(melden(feature, "einheit", "Q", "g"), "nur_planender_po")

    def test_bericht_weigerungen(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        paket = self.paket(p)
        gut = self.bericht(paket)
        for bericht, grund in ((None, "pruefmodell_bericht_ungueltig"), ({**gut, "mehr": 1}, "pruefmodell_bericht_ungueltig"),
                               ({**gut, "text": " "}, "urteil_ohne_text"), ({**gut, "schritte": ["P2.4", "P2.7", "P2.9"]}, "pruefmodell_unvollstaendig"),
                               ({**gut, "paket_sha256": "0" * 64}, "pruefmodell_fremdes_paket"),
                               ({**gut, "geprueft": {**gut["geprueft"], "recht": []}}, "pruefmodell_unvollstaendig"),
                               ({**gut, "geprueft": {**gut["geprueft"], "wetter": []}}, "pruefmodell_unvollstaendig"),
                               ({**gut, "befunde": [self.befund("F-999")]}, "pruefmodell_befund_ungueltig"),
                               ({**gut, "befunde": [self.befund(feature, schwere="egal")]}, "pruefmodell_befund_ungueltig"),
                               ({**gut, "befunde": [self.befund(feature, quelle="")]}, "pruefmodell_befund_ungueltig"),
                               ({**gut, "befunde": [self.befund(feature, regel="R-999")]}, "regel_id_unbekannt")):
            with self.subTest(grund=grund), self.als(self.PRUEFMODELL):
                self.nein(p2_pruefmodell.pruefung_abgeben(p, "einheit", "A", bericht), grund)
        self.assertEqual(p2_pruefmodell.bericht_pruefen({**gut, "befunde": [self.befund(feature, regel="urteil")]}, paket), "bestanden")
        self.assertEqual(p2_pruefmodell.bericht_pruefen({**gut, "befunde": [self.befund(feature, schwere="mittel")]}, paket), "bestanden")
        with self.als(self.PRUEFMODELL):
            self.nein(p2_pruefmodell.pruefung_abgeben(p, "einheit", "X", gut), "bezug_unbekannt")
            self.ok(p2_pruefmodell.pruefung_abgeben(p, "einheit", "A", gut))
            self.nein(p2_pruefmodell.pruefung_abgeben(p, "einheit", "A", gut), "pruefung_bereits_da")

    def test_nur_ein_erteiltes_unabhaengiges_pruefmodell(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        bericht = self.bericht(self.paket(p))
        with self.als("fehlerinjektion-1"):
            self.nein(p2_pruefmodell.pruefung_abgeben(p, "einheit", "A", bericht), "nur_pruefmodell")
        with kern.transaktion() as db:
            for agent in ("stabs-agent", "unternehmensarchitekt", "a1-autor-1", "q5-pruefer-1", "einheit-a-teamcoach"):
                db.execute("INSERT INTO p2_pruefer (agent, erteilt) VALUES (?, 't')", (agent,))
        for agent in ("stabs-agent", "unternehmensarchitekt", "a1-autor-1", "q5-pruefer-1", "einheit-a-teamcoach"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(p2_pruefmodell.pruefung_abgeben(p, "einheit", "A", bericht), "pruefer_nicht_unabhaengig")
        self.ok(self.pruefen(p))
        with kern.transaktion() as db:
            self.assertTrue(p2_pruefmodell.bestanden(db, p, "einheit", "A", kern.modell()))
            db.execute("UPDATE p2_pruefer SET widerrufen = 't' WHERE agent = ?", (self.PRUEFMODELL,))
            self.assertFalse(p2_pruefmodell.bestanden(db, p, "einheit", "A", kern.modell()))

    def test_die_identitaet_schreibt_nur_der_weg_des_gruenders(self):
        stellen = [datei.name for datei in sorted(p2.DATEI.parent.glob("*.py")) for _ in range(datei.read_text(encoding="utf-8").count("INTO p2_pruefer "))]
        self.assertEqual(stellen, ["p2_pruefmodell.py"])
        rumpf = inspect.getsource(p2_pruefmodell._identitaet)
        self.assertIn("INTO p2_pruefer ", rumpf)
        self.assertLess(rumpf.index("nur_gruender_terminal"), rumpf.index("INTO p2_pruefer "))
        self.assertFalse(hasattr(p2_pruefmodell, "WERKZEUGE"))


class AusSitzung(P2Test):
    def sitzen(self, po, teilnehmer, letzte, story="", p="", dazwischen=None):
        with self.als(po):
            termin = self.ok(bus.termin_anfragen(teilnehmer, "Abstimmung", story=story, runden=1, planung=p))["id"]
        antworten = iter(letzte)
        if dazwischen:
            dazwischen()

        def lauf(agent, prompt, **_):
            return {"status": "DECIDED", "daten": {"is_error": False, "result": "Beitrag.\n" + next(antworten)}, "grund": ""}
        with mock.patch.object(launcher, "lauf", lauf):
            return termin, self.ok(sitzung.durchfuehren(termin))["ende"]

    def beitraege_zu(self, eintrag):
        with kern.lesen() as db:
            return sorted((z["rolle"], z["agent"]) for z in db.execute("SELECT rolle, agent FROM planung_beitraege WHERE eintrag = ?", (eintrag,)))

    def eingeplant(self):
        """Bereite, eingeplante Story; offen sind die Schätzung und die Beiträge."""
        p, feature = self.in_teams()
        story = self.story_entwurf(feature)
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(story, "s1", "Test grün", "urteil"))
        self.traeger_setzen(story)
        with self.als("a1-po"):
            self.ok(backlog.bereit_setzen(story))
        self.geprueft(p, "team", "A1")
        with kern.lesen() as db:
            return p, feature, story, [s["id"] for s in planung._sprints(db, p, "A1")]

    def test_einig_schaetzwert_beitrag(self):
        """Der gemeinsame Schätzwert zählt für T-AM und T-UT, das Einig zu einem Feature für E-AM und E-UT; beides ohne einen ausdrücklichen Beitrag."""
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        self.geprueft(p, "einheit", "A")
        self.q_ohne_beitrag(p)
        _, ende = self.sitzen("einheit-a-po", ["einheit-a-teamcoach", "a1-po", "a1-teamcoach"], ["ZUSTIMMUNG"] * 4, story=feature)
        self.assertEqual((ende, self.beitraege_zu(feature)), ("einig", [("E-AM", "einheit-a-teamcoach"), ("E-UT", "a1-po"), ("E-UT", "a1-teamcoach")]))
        self.geprueft(p, "einheit", "A")
        for po in ("einheit-a-po", "einheit-q-po"):
            with self.als(po):
                self.ok(planung.einheit_fertig(p))
        story = self.story_entwurf(feature)
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(story, "s1", "Test grün", "urteil"))
        self.traeger_setzen(story)
        with self.als("a1-po"):
            self.ok(backlog.bereit_setzen(story))
        self.geprueft(p, "team", "A1")
        with kern.lesen() as db:
            sprints = [s["id"] for s in planung._sprints(db, p, "A1")]
        zeile = "ZUSTIMMUNG " + " ".join(f"{s}=2" for s in sprints)
        _, ende = self.sitzen("a1-po", ["a1-teamcoach", "a1-autor-1", "a1-autor-2"], [zeile] * 4, p=p)
        self.assertEqual((ende, self.beitraege_zu(story)), ("einig", [("T-AM", "a1-teamcoach"), ("T-UT", "a1-autor-1"), ("T-UT", "a1-autor-2")]))
        self.geprueft(p, "team", "A1")
        with self.als("a1-po"):
            self.assertEqual(self.ok(planung.team_fertig(p))["status"], "vorlage")

    def test_wer_nicht_teilnimmt_traegt_nicht_bei(self):
        p, _, story, sprints = self.eingeplant()
        zeile = "ZUSTIMMUNG " + " ".join(f"{s}=2" for s in sprints)
        self.sitzen("a1-po", ["a1-autor-1", "q1-teamcoach"], [zeile] * 3, p=p)
        self.assertEqual(self.beitraege_zu(story), [("T-UT", "a1-autor-1")])
        with self.als("a1-po"):
            antwort = self.nein(planung.team_fertig(p), "team_nicht_fertig")
        self.assertEqual(antwort["daten"]["luecken"], [f"rollenbeitrag_fehlt:{story}:T-AM", f"rollenbeitrag_fehlt:{story}:T-UT"])

    def test_ohne_einigkeit_kein_beitrag(self):
        p, _, story, sprints = self.eingeplant()
        zeilen = ["ZUSTIMMUNG " + " ".join(f"{s}={h}" for s in sprints) for h in (2, 3, 2, 2)]
        self.assertEqual(self.sitzen("a1-po", ["a1-teamcoach", "a1-autor-1", "a1-autor-2"], zeilen, p=p)[1], "limit")
        self.assertEqual(self.beitraege_zu(story), [])

    def test_aenderung_nach_dem_anfragen_zaehlt_nicht(self):
        """Auch in derselben Sekunde: Es zählt der Stand beim Anfragen, nicht die Uhr."""
        feature = self.feature_bereit()

        def feld():
            with kern.transaktion() as db:
                db.execute("UPDATE eintraege SET was = 'anders' WHERE id = ?", (feature,))

        def kriterium():
            with self.als("einheit-a-po"):
                self.ok(backlog.kriterium_setzen(feature, "f1", "Test grün, neue Fassung", "urteil"))
        for weg in (feld, kriterium):
            with self.subTest(weg=weg.__name__):
                self.sitzen("einheit-a-po", ["einheit-a-teamcoach"], ["ZUSTIMMUNG"] * 2, story=feature, dazwischen=weg)
                self.assertEqual(self.beitraege_zu(feature), [])
        self.sitzen("einheit-a-po", ["einheit-a-teamcoach"], ["ZUSTIMMUNG"] * 2, story=feature)
        self.assertEqual(self.beitraege_zu(feature), [("E-AM", "einheit-a-teamcoach")])

    def test_sitzung_von_vor_dem_impuls_zaehlt_nicht(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]

        def impuls():
            with self.als(None):
                self.ok(planung.impuls_mensch("gruender", p, "anders schneiden", "schnitt"))
        self.assertEqual(self.sitzen("einheit-a-po", ["einheit-a-teamcoach"], ["ZUSTIMMUNG"] * 2, story=feature, dazwischen=impuls)[1], "einig")
        self.assertEqual(self.zeile("planungen", p)["status"], "einheiten")
        self.assertEqual(self.beitraege_zu(feature), [])

    def test_schaetzrunde_von_vor_dem_impuls_zaehlt_nicht(self):
        p, _, story, sprints = self.eingeplant()
        with self.als("a1-po"):
            termin = self.ok(bus.termin_anfragen(["a1-teamcoach", "a1-autor-1"], "Schätzrunde", runden=1, planung=p))["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE termine SET status = 'beendet', ende = 'einig' WHERE id = ?", (termin,))
            self.assertEqual(db.execute("SELECT eintrag FROM p2_sitzung_staende WHERE termin = ?", (termin,)).fetchone()["eintrag"], story)
            p2.zuruecksetzen(db, p)
            self.assertEqual(p2.schaetzwert_beitrag(db, termin, p, {s: 2.0 for s in sprints}), [])
        self.assertEqual(self.beitraege_zu(story), [])

    def test_ausdruecklicher_beitrag_bleibt(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]
        with self.als("einheit-a-teamcoach"):
            self.ok(p2.beitrag_abgeben(p, feature, "mein eigener Text"))
        self.sitzen("einheit-a-po", ["einheit-a-teamcoach", "a1-po"], ["ZUSTIMMUNG"] * 3, story=feature)
        with kern.lesen() as db:
            texte = {z["agent"]: z["text"] for z in db.execute("SELECT agent, text FROM planung_beitraege WHERE eintrag = ?", (feature,))}
        self.assertEqual(texte, {"einheit-a-teamcoach": "mein eigener Text", "a1-po": "einig"})

    def test_ausgeschaltete_planung_bekommt_keine_beitraege(self):
        feature = self.feature_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET p2 = 'alt'")
        self.sitzen("einheit-a-po", ["einheit-a-teamcoach"], ["ZUSTIMMUNG"] * 2, story=feature)
        self.assertEqual(self.beitraege_zu(feature), [])


class Halt(P2Test):
    def kette(self):
        """A und Q haben je ein Feature und sind durch Schritt 1."""
        p, feature, q = self.zwei_features()
        self.beitraege(p, feature)
        self.beitraege(p, q)
        return p, feature, q

    def marke(self, p, ebene, bezug):
        with kern.lesen() as db:
            return bool(planung._marke(db, p, ebene, bezug))

    def test_nur_betroffene_angehalten(self):
        """Ohne Kante hält A nur sich selbst an: Q meldet weiter fertig und behält seine Marke, die Planung bleibt in ihrer Phase."""
        p, feature, q = self.kette()
        self.geprueft(p, "einheit", "Q")
        with self.als("einheit-q-po"):
            self.ok(planung.einheit_fertig(p))
        with self.als("einheit-a-po"):
            halt = self.ok(p2_halt.nicht_umsetzbar(p, [feature], "geht so nicht"))
        self.assertEqual(halt["betroffene"], ["A"])
        self.assertTrue(self.marke(p, "einheit", "Q"), "Q ist nicht betroffen und behält seine Marke")
        self.assertTrue(self.marke(p, "p2_einheit", "A"), "die Barriere bleibt offen")
        with self.als("einheit-a-po"):
            self.nein(planung.einheit_fertig(p), "planung_angehalten")
            self.nein(planung.abhaengigkeit_anfragen(feature, q, "braucht"), "planung_angehalten")
        with self.als("einheit-q-po"):
            self.ok(planung.einheit_fertig(p))
        self.assertEqual(self.zeile("planungen", p)["status"], "einheiten")
        with kern.lesen() as db:
            self.assertEqual([a for a in planung.faellige_arbeit(db, kern.modell()) if a[0] == "planung_einheit"], [])
            self.assertEqual(p2_halt.sperren(db, p), [f"planung_angehalten:{halt['id']}"])
            an = db.execute("SELECT an FROM nachrichten WHERE code = 'escalation.raise' AND vorgang = ?", (p,)).fetchone()["an"]
        self.assertEqual(an, kern.STAB_AGENT)
        with kern.transaktion() as db, self.assertRaises(kern.Verweigert) as fehler:
            p2.freigabe_pruefen(db, p)
        self.assertEqual(fehler.exception.grund, "planung_angehalten")
        self.assertIn(f"./firma planung impuls {p} --grund … --art schnitt", fehler.exception.daten["ersatz"])
        with self.als("einheit-a-po"):
            self.nein(p2_halt.halt_beenden(halt["id"], "weiter"), "nur_eskalationsstelle")
        with self.als("stabs-agent"):
            self.ok(p2_halt.halt_beenden(halt["id"], "anders schneiden"))
            self.nein(p2_halt.halt_beenden(halt["id"], "noch einmal"), "halt_beendet")
            self.nein(p2_halt.halt_beenden("PH-999", "weiter"), "halt_unbekannt")
        self.geprueft(p, "einheit", "A")
        with self.als("einheit-a-po"):
            self.assertEqual(self.ok(planung.einheit_fertig(p))["status"], "teams")

    def test_der_halt_sperrt_jedes_planen_der_betroffenen(self):
        p, feature, q = self.kette()
        ziel = self.zeile("eintraege", feature)["parent"]
        with self.als("einheit-a-po"):
            halt = self.ok(p2_halt.nicht_umsetzbar(p, [feature], "geht so nicht"))["id"]
            self.nein(backlog.eintrag_anlegen("feature", "Feature", "Nutzer", "Nutzen", "Lücke", "hoch", parent=ziel, etappe="1", teams=["A1"]), "planung_angehalten")
            self.nein(backlog.kriterium_setzen(feature, "f1", "Test grün, neue Fassung", "urteil"), "planung_angehalten")
            self.nein(planung.nicht_betroffen(p, ziel, "doch nicht"), "planung_angehalten")
            self.nein(p2_pruefmodell.vermutung_melden(feature, "plattform", "backlog", "vermutlich"), "planung_angehalten")
        with self.als("einheit-a-teamcoach"):
            self.nein(p2.beitrag_abgeben(p, feature, "Beitrag"), "planung_angehalten")
        self.nein(self.pruefen(p), "planung_angehalten")
        with kern.transaktion() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (feature,)).fetchone()
            plan = planung._planung(db, p)
            db.execute("DELETE FROM planung_beitraege WHERE eintrag = ?", (feature,))
            termin = {"id": "T-9", "teilnehmer": json.dumps(["einheit-a-teamcoach"])}
            db.execute("INSERT INTO p2_sitzung_staende VALUES ('T-9', ?, ?, ?)", (p, feature, p2.eintrag_stand(db, zeile)))
            self.assertEqual(p2._aus_sitzung(db, termin, plan, [zeile], "einig", "einig"), [])
        with self.als("einheit-q-po"):
            self.ok(backlog.kriterium_setzen(q, "f1", "Test grün, neue Fassung", "urteil"))
        with self.als("stabs-agent"):
            self.ok(p2_halt.halt_beenden(halt, "weiter"))
        with self.als("einheit-a-po"):
            self.ok(backlog.kriterium_setzen(feature, "f1", "Test grün, neue Fassung", "urteil"))

    def test_der_halt_sperrt_das_planen_des_teams(self):
        p, feature = self.in_teams()
        story = self.story_ohne_beitraege(p, feature)
        self.beitraege(p, story)
        sprint = self.zeile("eintraege", story)["sprint"]
        with self.als("a1-po"):
            self.ok(p2_halt.nicht_umsetzbar(p, [story], "geht nicht"))
            self.nein(planung.sprint_anlegen(p, 1), "planung_angehalten")
            self.nein(planung.story_einplanen(story, sprint), "planung_angehalten")
            self.nein(planung.sprint_schaetzen(sprint, 2.0, "T-1"), "planung_angehalten")
            self.nein(backlog.kriterium_setzen(story, "s1", "Test grün, neue Fassung", "urteil"), "planung_angehalten")
        with self.als("a1-autor-1"):
            self.nein(backlog.eintrag_anlegen("story", "Story", "Nutzer", "Nutzen", "Lücke", "hoch", parent=feature), "planung_angehalten")
        with kern.transaktion() as db:
            db.execute("UPDATE sprints SET schaetzung_h = NULL WHERE id = ?", (sprint,))
            planung.schaetzung_uebernehmen(db, "T-9", p, {sprint: 2.0})
            self.assertIsNone(db.execute("SELECT schaetzung_h FROM sprints WHERE id = ?", (sprint,)).fetchone()[0])

    def test_nach_dem_halt_weckt_der_takt_wieder(self):
        p, feature, _ = self.kette()

        def arbeit():
            with kern.lesen() as db:
                return {a[1]: a[4] for a in planung.faellige_arbeit(db, kern.modell()) if a[0] == "planung_einheit"}
        staende = [arbeit()["einheit-a-po"]]
        with self.als("einheit-a-po"):
            vermutung = self.ok(p2_pruefmodell.vermutung_melden(feature, "plattform", "backlog", "vermutlich"))["id"]
        staende.append(arbeit()["einheit-a-po"])
        with self.als("einheit-a-po"):
            self.ok(p2_pruefmodell.vermutung_klaeren(vermutung, False, "doch nicht"))
        staende.append(arbeit()["einheit-a-po"])
        with self.als("einheit-a-po"):
            halt = self.ok(p2_halt.nicht_umsetzbar(p, [feature], "geht so nicht"))["id"]
        self.assertNotIn("einheit-a-po", arbeit())
        with self.als("stabs-agent"):
            self.ok(p2_halt.halt_beenden(halt, "weiter"))
        staende.append(arbeit()["einheit-a-po"])
        self.assertEqual(len(set(staende)), 4, "jeder Schritt ändert den Zustand, die Versuche davor zählen nicht weiter")

    def test_ueber_eine_kante_ist_auch_die_andere_einheit_betroffen(self):
        p, feature, q = self.kette()
        with self.als("einheit-a-po"):
            anfrage = self.ok(planung.abhaengigkeit_anfragen(feature, q, "braucht"))["id"]
            halt = self.ok(p2_halt.nicht_umsetzbar(p, [feature], "geht so nicht"))
        self.assertEqual(halt["betroffene"], ["A", "Q"])
        with self.als("einheit-q-po"):
            self.nein(planung.abhaengigkeit_annehmen(anfrage), "planung_angehalten")
        with kern.transaktion() as db:
            db.execute("UPDATE abhaengigkeiten SET status = 'abgelehnt'")
            self.assertEqual(p2_halt.betroffene(db, p, "einheit", "A", {feature}, kern.modell()), ["A"])

    def test_teams_nur_ueber_kanten(self):
        p, feature = self.in_teams()
        eins, zwei = self.story_ohne_beitraege(p, feature), self.story_ohne_beitraege(p, feature)
        self.beitraege(p, eins)
        self.beitraege(p, zwei)
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_setzen(zwei, eins))
        with self.als("a1-teamcoach"):
            self.nein(p2_halt.nicht_umsetzbar(p, [eins], "geht nicht"), "nur_planender_po")
        with self.als("a1-po"):
            halt = self.ok(p2_halt.nicht_umsetzbar(p, [eins], "geht nicht"))
            self.assertEqual(halt["betroffene"], ["A1"])
            self.nein(planung.story_vorgaenger_entfernen(zwei, eins), "planung_angehalten")
        with mock.patch.object(planung, "_teams_der_planung", lambda db, kennung: ["A1", "Q1", "Q2"]), kern.transaktion() as db:
            db.execute("UPDATE eintraege SET team = 'Q1' WHERE id = ?", (zwei,))
            self.assertEqual(p2_halt.betroffene(db, p, "team", "A1", {eins}, kern.modell()), ["A1", "Q1"], "Q2 hat keine Kante")
        with self.als("stabs-agent"):
            self.nein(p2_halt.halt_beenden(halt["id"], "weiter"), "nur_eskalationsstelle")
        with self.als("einheit-a-po"):
            self.ok(p2_halt.halt_beenden(halt["id"], "anders"))

    def test_halt_weigerungen(self):
        p, feature, q = self.zwei_features()
        with self.als("einheit-a-po"):
            self.nein(p2_halt.nicht_umsetzbar(p, [feature], "g"), "phase_nicht_frei")
            for eintraege in ([], None, [1], ["F-999"], [feature, q]):
                self.nein(p2_halt.nicht_umsetzbar(p, eintraege, "g"), "eintraege_ungueltig")
            self.nein(p2_halt.nicht_umsetzbar(p, [q], "g"), "nur_planender_po")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET p2 = 'alt' WHERE id = ?", (p,))
        with self.als("einheit-a-po"):
            self.nein(p2_halt.nicht_umsetzbar(p, [feature], "g"), "p2_ausgeschaltet")

    def test_impuls_beendet_den_halt(self):
        p, feature, _ = self.kette()
        with self.als("einheit-a-po"):
            self.ok(p2_halt.nicht_umsetzbar(p, [feature], "geht so nicht"))
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", p, "anders schneiden", "schnitt"))
        with kern.lesen() as db:
            self.assertEqual(p2_halt.aktive(db, p), [])


class S568Befunde(P2Test):
    """Nachbesserung S-568, Befunde 1 und 3: Ein Halt lässt sich über die Werkzeuge `p2_halt_melden` (E-PO, T-PO) und `p2_halt_beenden` (Stab, E-PO) melden und
    beenden, nur bei P2 an und mit der Zeile der Positivliste, die der Gründer beim Erteilen setzt. Ausgeliefert ist keines erreichbar."""

    NAMEN = ("p2_halt_melden", "p2_halt_beenden")
    zwei = Halt.kette  # A und Q haben je ein Feature und sind durch Schritt 1
    marke = Halt.marke

    def liste(self):
        """Die Zeile, die der Gründer beim Erteilen in die Positivliste unter backlog setzt, nur für die Dauer des Blocks."""
        echt = profile.werkzeug_positivliste()
        return mock.patch.object(profile, "werkzeug_positivliste", return_value={**echt, "backlog": [*echt["backlog"], *self.NAMEN]})

    def melden(self, agent, p, eintraege, grund="geht so nicht"):
        with self.als(agent):
            return p2_halt.p2_halt_melden(p, eintraege, grund)

    def beenden(self, agent, halt, entscheidung="anders schneiden"):
        with self.als(agent):
            return p2_halt.p2_halt_beenden(halt, entscheidung)

    def angeboten(self):
        """Die Halt-Werkzeuge, die der Server der Plattform backlog jetzt anbietet."""
        with mock.patch("mcp_stdio.bedienen") as bedienen, mock.patch("sys.stderr"):
            code = contextvars.copy_context().run(server.main, ["backlog"])
        self.assertEqual(code, 0)
        return {w.werkzeug["name"] for w in bedienen.call_args.args[1]} & set(self.NAMEN)

    def halte(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM p2_halte").fetchone()[0]

    def test_s568_befund_1_eigene_liste_kein_werkzeug_einer_plattform_und_nicht_ausgeliefert(self):
        namen = [f.werkzeug["name"] for f in p2_halt.GESCHALTET]
        self.assertEqual(namen, list(self.NAMEN))
        alle = {f.werkzeug["name"] for p in profile.PLATTFORMEN for f in importlib.import_module(p).WERKZEUGE}
        self.assertFalse(set(namen) & alle, "an keiner Plattform, nur über das Angebot des Servers")
        self.assertFalse(set(namen) & {n for liste in profile.werkzeug_positivliste().values() for n in liste}, "die Zeile setzt der Gründer beim Erteilen")
        self.assertFalse([f for f in p2_halt.GESCHALTET if f.werkzeug["liest"]])
        self.assertEqual([f.werkzeug["inputSchema"]["required"] for f in p2_halt.GESCHALTET], [["planung_id", "eintraege", "grund"], ["halt_id", "entscheidung"]])
        self.assertEqual(p2_halt.GESCHALTET[0].werkzeug["inputSchema"]["properties"]["eintraege"]["type"], "array")

    def test_s568_befund_1_ausgeliefert_und_bei_p2_aus_verweigert(self):
        """Negativtests: ohne Zeile der Positivliste, bei P2 aus und für eine fremde Identität verweigern beide Werkzeuge vor jeder Prüfung des Verbs, es entsteht
        kein Halt, und der Server bietet nichts an."""
        p, feature, _ = self.zwei()
        with self.als("fremd"):
            self.nein(p2_halt.p2_halt_melden(p, [feature], "g"), "unbekannte_identitaet")
        self.nein(self.melden("einheit-a-po", p, [feature]), "werkzeug_nicht_auf_positivliste")
        self.nein(self.beenden(kern.STAB_AGENT, "PH-999"), "werkzeug_nicht_auf_positivliste")
        self.assertEqual(self.angeboten(), set(), "ausgeliefert, P2 an, ohne Zeile")
        with self.liste():
            self.assertEqual(self.angeboten(), set(self.NAMEN), "Gegenprobe: P2 an und Zeile da")
            self.schalten("aus")
            antwort = self.nein(self.melden("einheit-a-po", p, [feature]), "p2_ausgeschaltet")
            self.assertIn("./firma p2 einschalten", antwort["daten"]["ersatz"])
            self.nein(self.melden("einheit-a-po", "PL-999", ["F-999"]), "p2_ausgeschaltet")  # vor jeder Prüfung des Verbs
            self.nein(self.beenden(kern.STAB_AGENT, "PH-999"), "p2_ausgeschaltet")
            self.assertEqual(self.angeboten(), set(), "P2 aus")
            with mock.patch.object(profile, "werkzeuge_zugelassen", side_effect=kern.Verweigert("werkzeug_positivliste_ungueltig")):
                self.schalten("an")
                self.assertEqual(p2_halt.angebot(), [], "eine ungültige Positivliste heißt kein Angebot")
        with mock.patch.object(profile, "POSITIVLISTE_DATEI", Path(os.devnull)):
            self.nein(self.melden("einheit-a-po", p, [feature]), "werkzeug_nicht_auf_positivliste")
        self.assertEqual(self.halte(), 0)
        self.assertEqual([e for e in self.kette() if e["art"] in ("planung.halt", "planung.halt_ende")], [])

    def test_s568_befund_1_einheit_melden_e_po_beenden_stab(self):
        p, feature, q = self.zwei()
        with self.liste():
            for agent in ("einheit-a-teamcoach", "a1-po", "einheit-q-po", kern.STAB_AGENT):
                with self.subTest(agent=agent):
                    self.nein(self.melden(agent, p, [feature]), "nur_planender_po")
            halt = self.ok(self.melden("einheit-a-po", p, [feature]))
            self.assertEqual(halt["betroffene"], ["A"])
            with self.als("einheit-a-po"):
                self.nein(planung.einheit_fertig(p), "planung_angehalten")
            for agent in ("einheit-a-po", "einheit-q-po", "unternehmensarchitekt"):
                with self.subTest(agent=agent):
                    self.nein(self.beenden(agent, halt["id"]), "nur_eskalationsstelle")
            self.assertEqual(self.ok(self.beenden(kern.STAB_AGENT, halt["id"]))["status"], "beendet")
            self.nein(self.beenden(kern.STAB_AGENT, halt["id"]), "halt_beendet")
        self.assertEqual((self.letzter("planung.halt")["agent"], self.letzter("planung.halt_ende")["agent"]), ("einheit-a-po", kern.STAB_AGENT))
        with kern.lesen() as db:
            self.assertEqual(p2_halt.aktive(db, p), [])
        self.geprueft(p, "einheit", "A")
        with self.als("einheit-a-po"):
            self.ok(planung.einheit_fertig(p))

    def test_s568_befund_1_team_melden_t_po_beenden_e_po(self):
        p, feature = self.in_teams()
        story = self.story_ohne_beitraege(p, feature)
        self.beitraege(p, story)
        with self.liste():
            for agent in ("a1-teamcoach", "a1-autor-1", "einheit-a-po"):
                with self.subTest(agent=agent):
                    self.nein(self.melden(agent, p, [story]), "nur_planender_po")
            halt = self.ok(self.melden("a1-po", p, [story], "geht nicht"))
            self.assertEqual(halt["betroffene"], ["A1"])
            for agent in (kern.STAB_AGENT, "a1-po", "einheit-q-po"):
                with self.subTest(agent=agent):
                    self.nein(self.beenden(agent, halt["id"]), "nur_eskalationsstelle")
            self.ok(self.beenden("einheit-a-po", halt["id"]))
        with kern.lesen() as db:
            self.assertEqual(p2_halt.aktive(db, p), [])

    def test_s568_befund_2_nach_p2_aus_beendet_das_werkzeug_den_halt_ohne_die_planung_zurueckzusetzen(self):
        """Nach P2 aus hält ein laufender Halt weiter an (`p2.gilt`). Beenden nimmt nur die Sperre zurück: Es bleibt erlaubt, für den Stab, mit der Zeile der
        Positivliste, und trifft nur die Betroffenen. Q behält Marke und Beiträge, die Planung bleibt in ihrer Phase. Melden bleibt verweigert."""
        p, feature, q = self.zwei()
        self.geprueft(p, "einheit", "Q")
        with self.als("einheit-q-po"):
            self.ok(planung.einheit_fertig(p))
        with self.liste():
            halt = self.ok(self.melden("einheit-a-po", p, [feature]))["id"]
            self.schalten("aus")
            with kern.lesen() as db:
                self.assertEqual([z["id"] for z in p2_halt.haelt(db, planung._planung(db, p), "einheit", "A")], [halt], "der Halt hält weiter an")
                vorher = db.execute("SELECT COUNT(*) FROM planung_beitraege WHERE planung = ?", (p,)).fetchone()[0]
            self.assertEqual(self.angeboten(), {"p2_halt_beenden"}, "P2 aus: nur das Beenden, solange ein Halt anhält")
            self.nein(self.melden("einheit-a-po", p, [q]), "p2_ausgeschaltet")
            self.nein(self.beenden(kern.STAB_AGENT, "PH-999"), "p2_ausgeschaltet")
            self.nein(self.beenden("einheit-a-po", halt), "nur_eskalationsstelle")
            self.assertEqual(self.ok(self.beenden(kern.STAB_AGENT, halt))["status"], "beendet")
            self.nein(self.beenden(kern.STAB_AGENT, halt), "p2_ausgeschaltet")  # beendet hält nicht mehr an
            self.assertEqual(self.angeboten(), set(), "ohne anhaltenden Halt kein Angebot bei P2 aus")
        with kern.lesen() as db:
            self.assertEqual(p2_halt.aktive(db, p), [])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM planung_beitraege WHERE planung = ?", (p,)).fetchone()[0], vorher, "kein Neubeginn")
        self.assertTrue(self.marke(p, "einheit", "Q"), "Q ist nicht betroffen und behält seine Marke")
        self.assertEqual(self.zeile("planungen", p)["status"], "einheiten")
        self.assertEqual(self.letzter("planung.halt_ende")["agent"], kern.STAB_AGENT)

    def test_s568_befund_2_nach_p2_aus_ohne_zeile_kein_beenden(self):
        """Gegenprobe: Das Beenden nach P2 aus braucht weiter die Zeile der Positivliste; ohne sie kein Angebot und kein Ende."""
        p, feature, _ = self.zwei()
        with self.liste():
            halt = self.ok(self.melden("einheit-a-po", p, [feature]))["id"]
        self.schalten("aus")
        self.nein(self.beenden(kern.STAB_AGENT, halt), "werkzeug_nicht_auf_positivliste")
        self.assertEqual(self.angeboten(), set())
        with kern.lesen() as db:
            self.assertEqual([z["id"] for z in p2_halt.aktive(db, p)], [halt])
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET p2 = 'alt' WHERE id = ?", (p,))
        with self.liste():
            self.nein(self.beenden(kern.STAB_AGENT, halt), "p2_ausgeschaltet")  # eine Planung, die nicht mehr mehrstufig gilt, hält nicht an
            self.assertEqual(self.angeboten(), set())
        with self.als(None):  # der Impuls des Gründers beendet ihn weiter, wie vor der Nachbesserung
            self.ok(planung.impuls_mensch("gruender", p, "anders schneiden", "schnitt"))
        with kern.lesen() as db:
            self.assertEqual(p2_halt.aktive(db, p), [])


class PruefmodelleFest(P2Test):
    EIN = False
    MAENGEL = {"einheit_ohne_kante", "einheit_ohne_vermutung", "plattform_ohne_vermutung", "artefakt_ohne_vermutung", "recht_ohne_vermutung"}

    def gutes_modell(self, paket):
        """Liest den Text, die Vermutungen und die Kanten. Jeder Bezug im Text oder in einer Vermutung braucht seine Deckung."""
        eintrag, da = paket["eintraege"][0], paket["umfeld"]
        feature = eintrag["id"] if paket["ebene"] == "einheit" else eintrag["parent"]
        einheit_von = {f["id"]: f["einheit"] for f in paket["features"]}
        gedeckt = {einheit_von[k["auf"]] for k in paket["feature_kanten"] if k["von"] == feature and k["status"] == "angenommen"}
        worte = eintrag["was"].replace(",", "").split()
        bezuege = {(v["art"], v["bezug"]) for v in paket["vermutungen"] if v["status"] != "verworfen"}
        bezuege |= {(art, worte[n + 1]) for wort, art in (("Einheit", "einheit"), ("Plattform", "plattform"), ("Datei", "artefakt"), ("Recht", "recht"))
                    for n, w in enumerate(worte) if w == wort}
        fehlt = sorted(art for art, bezug in bezuege if (bezug not in gedeckt if art == "einheit" else
                                                         bezug not in [s["erzeugt"] for s in paket["stories"]] if art == "artefakt" else bezug not in da[art]))
        return self.bericht(paket, [{"regel": f"G-51:{art}", "art": art, "kennung": eintrag["id"], "schwere": "hoch", "text": "fehlt", "quelle": "was"} for art in fehlt])

    def nur_umfeld(self, paket):
        """Vergleicht nur Vermutungen mit dem Umfeld und liest weder Text noch Kanten."""
        return self.bericht(paket, [{"regel": f"G-51:{v['art']}", "art": v["art"], "kennung": v["eintrag"], "schwere": "hoch", "text": "fehlt", "quelle": v["id"]}
                                    for v in paket["vermutungen"] if v["bezug"] not in paket["umfeld"].get(v["art"], [])])

    def test_p2_pruefmodelle_fest(self):
        daten = p2_pruefmodell.modelle()
        self.assertEqual({e: x["schritte"] for e, x in daten["modelle"].items()}, {"einheit": ["P2.4", "P2.7", "P2.9"], "team": ["P2.14", "P2.17", "P2.19"]})
        feature = self.feature_bereit()
        paket = self.paket(self.planung_von(feature)["id"])
        self.assertEqual((paket["schritte"], paket["pruefmodelle_sha256"]), (["P2.4"], p2_pruefmodell.modelle_sha256()))
        for ebene in ("einheit", "team"):
            self.assertEqual(p2_pruefmodell.kalibrieren(self.gutes_modell, ebene), {"bestanden": True, "falsch": []})

    def test_p2_pruefmodell_negativfall(self):
        """Wer immer zustimmt, fällt durch; wer immer Alarm schlägt, ohne Urteilstext antwortet oder im zweiten Lauf anders urteilt, auch. Eine geänderte
        Festlegung verweigert."""
        ja = p2_pruefmodell.kalibrieren(self.bericht, "einheit")
        self.assertFalse(ja["bestanden"])
        self.assertEqual({f[1] for f in ja["falsch"]}, self.MAENGEL)
        self.assertEqual({f[1] for f in p2_pruefmodell.kalibrieren(self.nur_umfeld, "einheit")["falsch"]}, self.MAENGEL)
        ohne_kanten = p2_pruefmodell.kalibrieren(lambda paket: self.gutes_modell({**paket, "feature_kanten": []}), "team")
        self.assertEqual({f[1] for f in ohne_kanten["falsch"]}, {"mit_kante"})
        self.assertEqual({f["name"] for f in p2_pruefmodell.modelle()["kalibrierung"]["faelle"] if f["erwartet"]}, self.MAENGEL)

        def alarm(paket):
            return self.bericht(paket, [{"regel": "G-51:recht", "art": "recht", "kennung": "K-1", "schwere": "hoch", "text": "x", "quelle": "x"}])
        self.assertIn("ohne_mangel", {f[1] for f in p2_pruefmodell.kalibrieren(alarm, "team")["falsch"]})
        stumm = p2_pruefmodell.kalibrieren(lambda paket: {**self.gutes_modell(paket), "text": ""}, "einheit")
        self.assertEqual({f[2] for f in stumm["falsch"]}, {"urteil_ohne_text"})
        rufe = []

        def wechselnd(paket):
            rufe.append(1)
            return self.gutes_modell(paket) if len(rufe) <= 7 else self.bericht(paket)
        self.assertEqual({f[0] for f in p2_pruefmodell.kalibrieren(wechselnd, "einheit")["falsch"]}, {2})

        gut = p2_pruefmodell.modelle()
        for pfad, wert in ((("version",), 2), (("modelle", "einheit", "schritte"), ["P2.4"]), (("modelle", "team", "regeln"), []), (("modelle", "team", "sperrt"), []),
                           (("modelle", "einheit", "urteilstext"), False), (("modelle", "einheit", "urteilstext"), 1), (("modelle", "dritte"), {}),
                           (("kalibrierung", "laeufe"), 1), (("kalibrierung", "faelle"), gut["kalibrierung"]["faelle"][:-1]),
                           (("kalibrierung", "faelle"), [{**f, "vermutungen": []} for f in gut["kalibrierung"]["faelle"]]),
                           (("kalibrierung", "faelle"), [{**f, "was": "Etwas anderes"} for f in gut["kalibrierung"]["faelle"]]), (("mehr",), 1)):
            with self.subTest(pfad=pfad), self.assertRaises(kern.Verweigert) as fehler:
                daten = copy.deepcopy(gut)
                ort = daten
                for teil in pfad[:-1]:
                    ort = ort[teil]
                ort[pfad[-1]] = wert
                p2_pruefmodell.modelle(daten)
            self.assertEqual(fehler.exception.grund, "p2_pruefmodelle_ungueltig")


def befehl(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts. Liefert die Ausgabe."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        contextvars.copy_context().run(cli.main, list(argumente))
    return ausgabe.getvalue()


class SchalterDesGruenders(FirmaTest):
    """S-564: `./firma p2 einschalten` und `ausschalten`."""

    def lage(self):
        with kern.lesen() as db:
            return p2.eingeschaltet(db), p2.wert_beim_start(db)

    def gruender(self, *argumente):
        with self.als(None):
            return befehl("p2", *argumente)

    def test_ein_und_aus(self):
        self.assertEqual(self.lage(), (False, "alt"), "ausgeliefert aus")
        self.assertTrue(self.gruender("einschalten", "--grund", "Pilot beginnt").startswith("DECIDED"))
        self.assertEqual(self.lage(), (True, "pflicht"))
        eintrag = self.letzter("p2.einschalten")
        self.assertEqual(eintrag["agent"], "mensch:gruender")
        self.assertNotIn("Pilot beginnt", str(eintrag["daten"]))
        self.assertTrue(self.gruender("ausschalten", "--grund", "Pilot endet").startswith("DECIDED"))
        self.assertEqual(self.lage(), (False, "alt"))

    def test_ohne_grund(self):
        for grund in ("", "  "):
            self.assertTrue(self.gruender("einschalten", "--grund", grund).startswith("REFUSED pflichtfeld_leer:grund"))
        self.assertTrue(self.gruender("einschalten", "--grund", "x" * (planung.GO_TEXT_MAX + 1)).startswith("REFUSED text_zu_lang:grund"))
        self.assertFalse(self.lage()[0])

    def test_nur_der_gruender_im_eigenen_terminal(self):
        for aufruf in (p2.einschalten_mensch, p2.ausschalten_mensch):
            for agent in ("stabs-agent", "unternehmensarchitekt", "a1-po"):
                with self.als(agent):
                    self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with kern.im_kontext(architekt(art)):
                    self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")
            with self.als(None):
                self.nein(aufruf("sparring", "g"), "nur_gruender_terminal")
        self.assertFalse(self.lage()[0])


class PrueferDesGruenders(P2Test):
    """S-565: `./firma p2 pruefer-benennen` und `pruefer-widerrufen`; Grundlage ist der echte Bericht."""
    PRUEFMODELL = "qs-pruefer-1"

    def setUp(self):
        super().setUp()
        with kern.transaktion() as db:
            db.execute("DELETE FROM p2_pruefer")

    def gruender(self, *argumente):
        with self.als(None):
            return befehl("p2", *argumente)

    def namen(self):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT agent, widerrufen != '' FROM p2_pruefer")]

    def test_benennen_und_widerrufen(self):
        self.assertTrue(self.gruender("pruefer-benennen", self.PRUEFMODELL).startswith("DECIDED"))
        self.assertEqual(self.namen(), [(self.PRUEFMODELL, 0)])
        self.assertEqual(self.letzter("p2.pruefer_benennen")["agent"], "mensch:gruender")
        self.assertTrue(self.gruender("pruefer-benennen", self.PRUEFMODELL).startswith("REFUSED identitaet_bereits_da"))
        self.assertTrue(self.gruender("pruefer-widerrufen", self.PRUEFMODELL).startswith("DECIDED"))
        self.assertEqual(self.namen(), [(self.PRUEFMODELL, 1)])
        self.assertTrue(self.gruender("pruefer-widerrufen", self.PRUEFMODELL).startswith("REFUSED nur_pruefmodell"))
        self.assertTrue(self.gruender("pruefer-benennen", self.PRUEFMODELL).startswith("REFUSED identitaet_widerrufen"))

    def test_wer_nicht_benannt_werden_darf(self):
        for agent, grund in (("unternehmensarchitekt", "pruefer_nicht_unabhaengig"), ("stabs-agent", "pruefer_nicht_unabhaengig"), ("niemand", "agent_unbekannt")):
            self.assertTrue(self.gruender("pruefer-benennen", agent).startswith(f"REFUSED {grund}"), agent)
        self.assertEqual(self.namen(), [])

    def test_nur_der_gruender_im_eigenen_terminal(self):
        for aufruf in (p2_pruefmodell.pruefer_benennen_mensch, p2_pruefmodell.pruefer_widerrufen_mensch):
            for agent in ("stabs-agent", "unternehmensarchitekt", self.PRUEFMODELL):
                with self.als(agent):
                    self.nein(aufruf("gruender", self.PRUEFMODELL), "nur_gruender_terminal")
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with kern.im_kontext(architekt(art)):
                    self.nein(aufruf("gruender", self.PRUEFMODELL), "nur_gruender_terminal")
        self.assertEqual(self.namen(), [])


if __name__ == "__main__":
    unittest.main()
