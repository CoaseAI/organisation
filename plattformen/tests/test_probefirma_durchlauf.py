"""S-480 und S-481 (SV-25, k1-Stubs, k1-Zaehlung, k1-Negativ, k1-Beginn Teil; Z-38 A-k1): Durchlauf der Probefirma über die echten Verben, alle Rollen als Stubs. Gezählt wird über den produktiven
Weg (`./firma kette Z-n`, `kette.durchlauf`), der das Modul `pruefermodus` ruft. Das Ende „bereit zur Zielabnahme“ gehört nicht hierher (S-482)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import probefirma as pf
from durchlauf_geruest import ROLLEN, SCHRITTE, DurchlaufTest

import backlog
import bus
import freigabe
import kern
import launcher
import planung
import pruefermodus
import statuszeile
import takt


class K1Stubs(DurchlaufTest):
    def test_k1_stubs_jede_rolle_antwortet_fest(self):
        self.assertEqual(set(pf.fixture()["antworten"]), set(ROLLEN))
        for rolle, antworten in pf.fixture()["antworten"].items():
            for schritt, wert in antworten.items():
                with self.subTest(rolle=rolle, schritt=schritt):
                    self.assertTrue(wert)
                    self.assertEqual([self.stub[rolle].antwort(schritt), pf.StubRolle(rolle).antwort(schritt)], [wert, wert])

    def test_k1_stubs_negativ_unbekannte_rolle_und_fehlende_antwort_verweigert(self):
        with self.assertRaises(kern.Verweigert) as fehler:
            pf.StubRolle("Gründer")
        self.assertEqual(fehler.exception.grund, "stub_rolle_unbekannt")
        with self.assertRaises(kern.Verweigert) as fehler:
            self.stub["T-UT"].antwort("abnahme")
        self.assertEqual(fehler.exception.grund, "stub_antwort_fehlt")

    def test_k1_stubs_durchlauf_holt_jede_antwort(self):
        """Keine Antwort der Fixture steht nur da: Der Durchlauf holt jede genau einmal, samt dem Urteil des Fachreviewers."""
        self.freigeben()
        self.durchlaufen()
        self.assertEqual(self.status(self.feature), "abgenommen")
        self.assertEqual({r: s.verwendet for r, s in self.stub.items()}, {r: list(a) for r, a in pf.fixture()["antworten"].items()})
        self.assertEqual(len(self.fachreviewer.reviews), 1)
        with kern.lesen() as db:
            text = db.execute("SELECT nachweis FROM freigaben WHERE id = ?", (self.freigabe,)).fetchone()["nachweis"]
            bericht = db.execute("SELECT zusammenfassung FROM berichte WHERE eintrag = ?", (self.story,)).fetchone()["zusammenfassung"]
        self.assertEqual((text, bericht), (pf.fixture()["antworten"]["Stab"]["planantrag"], pf.fixture()["antworten"]["T-UT"]["bericht"]))

    def anders(self, rolle, schritt, antwort):
        daten = pf.fixture()
        daten["antworten"][rolle][schritt] = antwort
        self.stub[rolle] = pf.StubRolle(rolle, daten)

    def test_k1_stubs_negativ_andere_antwort_von_t_am_gibt_zurueck(self):
        self.freigeben()
        self.anders("T-AM", "team_pruefung", "Mangel")
        self.durchlaufen(2)
        self.assertEqual(self.status(self.story), "zurueck")

    def test_k1_stubs_negativ_andere_antwort_der_pruefzelle_gibt_zurueck(self):
        self.freigeben()
        self.anders("Prüfzelle", "aussen_pruefung", "Mangel")
        self.durchlaufen(3)
        self.assertEqual(self.status(self.story), "zurueck")

    def test_k1_stubs_negativ_einwand_des_fachreviewers_gibt_zurueck(self):
        self.freigeben()
        self.fachreviewer = pf.StubFachreviewer("einwand")
        self.durchlaufen(2)
        self.assertEqual(self.status(self.story), "zurueck")

    def test_k1_stubs_die_plattform_nennt_jeden_schritt(self):
        """Gemessen wird die Plattformsteuerung: Vor jedem Schritt ist genau diese Arbeit bei genau dieser Rolle fällig."""
        self.freigeben()
        for art, agent in SCHRITTE:
            gegenstand = self.feature if art == "feature_abnahme" else self.story
            faellig = [(a["art"], a["agent"]) for a in takt.faellige_arbeit()[0] if a["gegenstand"] == gegenstand]
            self.assertEqual(faellig, [(art, agent)])
            getattr(self, art)(agent)

    def test_k1_stubs_echter_takt_weckt_die_stubs_ohne_modell(self):
        """Der Durchlauf über `takt.einmal`: Nur der Start eines Laufs ist ersetzt, jede Auswahl und jede Kettenzeile kommt vom Takt. Startete die Plattform an
        `launcher.lauf` vorbei ein Modell, stünde es beim falschen claude."""
        self.freigeben()
        gerufen = []

        def stub_lauf(agent, auftrag, art="", **_):
            if (art, agent) not in SCHRITTE:  # etwa Retro und Eingang: ohne Antwort in der Fixture, also verweigert
                return {"status": "REFUSED", "id": None, "grund": "stub_antwort_fehlt", "daten": {}}
            gerufen.append((art, agent))
            getattr(self, art)(agent)
            return {"status": "DECIDED", "id": "", "grund": None, "daten": {"is_error": False, "kosten_usd": 0, "result": ""}}

        with mock.patch.object(launcher, "lauf", stub_lauf):
            for _ in range(len(SCHRITTE)):
                self.ok(takt.einmal(max_parallel=1))
        self.assertEqual(gerufen, list(SCHRITTE))
        self.assertEqual((self.status(self.feature), self.claude.aufrufe()), ("abgenommen", []))
        d = self.zaehlung()
        self.assertEqual((d["handlungen_mensch"], d["nachrichten_ohne_spur"], d["laeufe"], d["sitzungen"], d["kosten_usd"], d["ok"]), (0, 0, [], 0, 0, True))
        self.assertEqual(len([e for e in self.kette() if e["seq"] > d["seq"] and e["art"] == "takt.einmal"]), len(SCHRITTE))

    def test_k1_stubs_negativ_modellprobe_zaehlt_jeden_aufruf(self):
        """Die Modellprobe schreibt kein `launcher.lauf_angenommen`; sie zählt über die Buchung, mit ihren Kosten."""
        self.freigeben()
        probe = self.ok(launcher.modellprobe())["modelle"]
        d = self.zaehlung()
        self.assertEqual((len(d["laeufe"]), d["sitzungen"], d["ok"]), (len(probe), 0, False))
        self.assertEqual(len(self.claude.aufrufe()), len(probe))
        self.assertGreater(d["kosten_usd"], 0)
        self.assertAlmostEqual(d["kosten_usd"], sum(p["kosten_usd"] for p in probe))

    def test_k1_stubs_negativ_interaktive_sitzung_zaehlt_auch_ungebucht(self):
        self.freigeben()
        self.claude.verhalten(ausgabe="")
        with self.als(None):
            self.assertFalse(self.ok(launcher.interaktiv("stabs-agent", "gruender"))["gebucht"])
        d = self.zaehlung()
        self.assertEqual((d["sitzungen"], d["laeufe"], d["ok"]), (1, [], False))
        self.assertIn("Interaktive Sitzungen 1,", self.ausgabe())

    def test_k1_stubs_negativ_gebuchte_sitzung_zaehlt_mit_kosten(self):
        self.freigeben()
        sitzung = "0b8f4c3e-1d2a-4b5c-9e6f-7a8b9c0d1e2f"
        statuszeile.ablegen({"session_id": sitzung, "model": {"id": "claude-opus-5-6"}, "cost": {"total_cost_usd": 1.25, "total_duration_ms": 60000}})
        gebucht = launcher.interaktiv_buchen("stabs-agent", sitzung, kern.jetzt_iso())
        self.assertTrue(gebucht["gebucht"])
        d = self.zaehlung()
        self.assertEqual((d["laeufe"], d["ok"]), ([gebucht["run"]], False))
        self.assertAlmostEqual(d["kosten_usd"], 1.25)

    def test_k1_stubs_lauf_angenommen_davor_gebucht_danach_zaehlt_nicht(self):
        def z(seq, art, run, ergebnis="DECIDED"):
            return {"seq": seq, "art": art, "ergebnis": ergebnis, "daten": {"run": run}}
        kette_ = [z(1, "launcher.lauf_angenommen", "L-1"), z(3, "buchung.lauf_buchen", "L-1"), z(4, "launcher.lauf_angenommen", "L-2"),
                  z(5, "buchung.lauf_buchen", "L-2"), z(6, "buchung.lauf_buchen", "L-3"), z(7, "buchung.lauf_buchen", "L-4", "REFUSED")]
        self.assertEqual(pruefermodus.modellaufrufe(kette_, 2), ["L-2", "L-3"])

    def test_k1_stubs_durchlauf_null_modellaufrufe_null_usd(self):
        self.freigeben()
        self.durchlaufen()
        self.assertEqual(self.claude.aufrufe(), [])
        d = self.zaehlung()
        self.assertEqual((d["laeufe"], d["kosten_usd"], self.buchungen()), ([], 0, []))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM laeufe").fetchone()[0], 0)

    def test_k1_stubs_negativ_ein_modellaufruf_zaehlt_genau_eins(self):
        """Das falsche claude steht für das Modell: Ein Lauf über den Launcher ist ein Aufruf mit Kosten."""
        self.freigeben()
        lauf = self.ok(launcher.lauf("a1-autor-1", "Schreibe HALLO.md"))["run"]
        d = self.zaehlung()
        self.assertEqual(len(self.claude.aufrufe()), 1)
        self.assertEqual((d["laeufe"], d["ok"], d["handlungen_mensch"]), ([lauf], False, 0))
        self.assertAlmostEqual(d["kosten_usd"], 0.002)
        self.assertIn("Modellaufrufe 1, Kosten 0.0020 USD", self.ausgabe())

    def test_k1_stubs_lauf_vor_der_planfreigabe_zaehlt_nicht(self):
        p = self.planen()
        self.ok(launcher.lauf("a1-autor-1", "Vorher"))
        self.planung_freigeben(p)
        self.assertEqual((self.zaehlung()["laeufe"], self.zaehlung()["kosten_usd"]), ([], 0))

    def test_k1_stubs_fachreviewer_hat_keine_identitaet(self):
        """Kein Agent, kein Akteur, keine Kettenzeile: Sein Review ändert den Bestand der Firma nicht."""
        self.freigeben()
        vorher = len(self.kette())
        review = self.fachreviewer.review(self.story, "security-org")
        self.assertIsNone(self.fachreviewer.identitaet)
        self.assertIsNone(review["akteur"])
        self.assertEqual(len(self.kette()), vorher)
        self.assertEqual([a for a in kern.modell()["agents"] if "stub" in a or "fachreviewer" in a], [])
        self.durchlaufen()
        self.assertEqual([e["seq"] for e in self.kette() if "stub" in e["agent"] or "stub" in e.get("fuer", "")], [])


class K1Zaehlung(DurchlaufTest):
    def test_k1_zaehlung_durchlauf_mit_stubs_zaehlt_null(self):
        self.freigeben()
        self.durchlaufen()
        d = self.zaehlung()
        self.assertEqual({k: d[k] for k in ("handlungen_mensch", "nachrichten_ohne_spur", "ok")}, {"handlungen_mensch": 0, "nachrichten_ohne_spur": 0, "ok": True},
                         pruefermodus.handlungen_mensch([e for e in self.kette() if e["seq"] > d["seq"]]))
        self.assertGreater(len(self.kette()), d["seq"], "nach der Planfreigabe ist etwas geschehen")
        self.assertGreater(len(pruefermodus.handlungen_mensch(self.kette())), 0, "bis zur Planfreigabe handeln Menschen")

    def test_k1_zaehlung_produktiver_code_ruft_pruefermodus(self):
        """Aufrufstelle: `kette.durchlauf` (`./firma kette Z-n`). Ihr Ergebnis ist das des Moduls, nicht ein eigenes."""
        self.freigeben()
        with mock.patch.object(pruefermodus, "durchlauf", wraps=pruefermodus.durchlauf) as ruf, \
                mock.patch.object(pruefermodus, "zaehlen", return_value={"handlungen_mensch": 7, "nachrichten_ohne_spur": 5, "ok": False}) as zaehlen:
            text = self.ausgabe()
        self.assertEqual((ruf.call_count, zaehlen.call_count), (1, 1))
        self.assertIn(f"Durchlauf ab Planfreigabe {self.freigabe} von {self.p}", text)
        self.assertIn("Handlungen mit Akteur Mensch 7, Nachrichten ohne Trace-ID oder Code 5", text)

    def test_k1_zaehlung_ausgabe_schreibt_nichts(self):
        self.freigeben()
        vorher = len(self.kette())
        self.ausgabe()
        self.assertEqual(len(self.kette()), vorher)

    def test_k1_zaehlung_negativ_nachricht_ohne_trace_oder_code_zaehlt_genau_eins(self):
        self.freigeben()
        self.assertEqual(self.zaehlung()["nachrichten_ohne_spur"], 0)
        with kern.transaktion() as db:  # nach der Planfreigabe, also sicher im gezählten Zeitraum
            bus.systemnachricht(db, "plattform", "a1-po", "info.share", "V-1")
            kennung = db.execute("SELECT id FROM nachrichten WHERE vorgang = 'V-1'").fetchone()["id"]
        self.assertEqual(self.zaehlung()["nachrichten_ohne_spur"], 0)
        for feld in ("trace_id", "code", "vorgang"):
            with self.subTest(feld=feld):
                with kern.transaktion() as db:
                    echt = db.execute(f"SELECT {feld} FROM nachrichten WHERE id = ?", (kennung,)).fetchone()[0]
                    db.execute(f"UPDATE nachrichten SET {feld} = '' WHERE id = ?", (kennung,))
                d = self.zaehlung()
                self.assertEqual((d["nachrichten_ohne_spur"], d["ok"]), (1, False))
                with kern.transaktion() as db:
                    db.execute(f"UPDATE nachrichten SET {feld} = ? WHERE id = ?", (echt, kennung))

    def test_k1_zaehlung_bestand_vor_schritt_008_ist_keine_luecke(self):
        """Eine Nachricht von vor Schritt 008 trägt keine Trace-ID (`kern._schritt_nachrichten_trace`). Sie steht getrennt; fehlt ihr der Code, zählt sie."""
        self.freigeben()
        with kern.transaktion() as db:
            bus.systemnachricht(db, "plattform", "a1-po", "info.share", "V-1")
            db.execute("UPDATE nachrichten SET trace_id = '' WHERE vorgang = 'V-1'")
        self.assertEqual((self.zaehlung()["nachrichten_ohne_spur"], self.zaehlung()["nachrichten_bestand"]), (1, 0))
        with kern.transaktion() as db:  # das Einspielen des Schritts 008 liegt nach der Nachricht
            db.execute("UPDATE migrationen SET ts = '2999-01-01T00:00:00+00:00' WHERE name = '008_nachrichten_trace'")
        d = self.zaehlung()
        self.assertEqual((d["nachrichten_ohne_spur"], d["nachrichten_bestand"], d["ok"]), (0, 1, True))
        self.assertIn("Nachrichten im Bestand ohne Trace-ID (nicht gezählt) 1.", self.ausgabe())
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET code = '' WHERE vorgang = 'V-1'")
        self.assertEqual((self.zaehlung()["nachrichten_ohne_spur"], self.zaehlung()["nachrichten_bestand"]), (1, 0))

    def test_k1_zaehlung_trace_id_zaehlt_nur_wenn_die_zeile_das_feld_hat(self):
        ohne = {"id": "N-1", "vorgang": "V-1", "code": "info.status"}
        self.assertFalse(pruefermodus.ohne_spur(ohne))
        self.assertFalse(pruefermodus.ohne_spur({**ohne, "trace_id": "TR-1"}))
        for wert in ("", "  ", None):
            self.assertTrue(pruefermodus.ohne_spur({**ohne, "trace_id": wert}))


class K1Negativ(DurchlaufTest):
    def setUp(self):
        super().setUp()
        self.freigeben()
        self.assertEqual(self.zaehlung()["handlungen_mensch"], 0)

    def genau_eins(self):
        d = self.zaehlung()
        self.assertEqual((d["handlungen_mensch"], d["ok"]), (1, False))
        self.assertIn("Handlungen mit Akteur Mensch 1,", self.ausgabe())

    def mensch_handelt(self, name):
        with self.als(None):
            kern.mensch_pruefen(name)
            eintrag = kern.nachweis("probe.handlung", {"id": self.story})
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"]), (f"mensch:{name}", "mensch"))

    def test_k1_negativ_architekt_zaehlt_genau_eins(self):
        with self.als("unternehmensarchitekt"):
            self.assertEqual(kern.nachweis("probe.handlung", {"id": self.story})["agent"], "unternehmensarchitekt")
        self.genau_eins()

    def test_k1_negativ_architekt_fuer_gruender_zaehlt_genau_eins(self):
        """Der Weg `--als architekt`: Akteur ist der Architekt, `fuer` nennt den Menschen. Eine Handlung zählt einmal, nicht für beide."""
        k = {**kern.plattform_kontext("cli"), "agent": "unternehmensarchitekt", "art_akteur": "agent", "fuer": "mensch:gruender"}
        with self.als(None), kern.im_kontext(k):
            eintrag = kern.nachweis("probe.handlung", {"id": self.story})
        self.assertEqual((eintrag["agent"], eintrag["fuer"]), ("unternehmensarchitekt", "mensch:gruender"))
        self.genau_eins()

    def test_k1_negativ_gruender_zaehlt_genau_eins(self):
        self.mensch_handelt("gruender")
        self.genau_eins()

    def test_k1_negativ_sparring_zaehlt_genau_eins(self):
        self.mensch_handelt("sparring")
        self.genau_eins()

    def test_k1_negativ_deckt_jeden_menschen_aus_kern(self):
        """Kommt ein Mensch in `kern.MENSCHEN` dazu, zählt auch er, ohne dass jemand die Tests nachzieht."""
        for anzahl, name in enumerate(kern.MENSCHEN, 1):
            self.mensch_handelt(name)
            self.assertEqual(self.zaehlung()["handlungen_mensch"], anzahl, name)

    def test_k1_negativ_handlung_mitten_im_durchlauf_zaehlt_genau_eins(self):
        """Auch ein Durchlauf, der sonst sauber ist, bleibt nicht ok, und der Rest zählt nicht mit."""
        self.mensch_handelt("gruender")
        self.durchlaufen()
        self.genau_eins()

    def test_k1_negativ_agent_und_plattform_zaehlen_nicht(self):
        with self.als("a1-po"):
            kern.nachweis("probe.handlung", {"id": self.story})
        with self.als("stabs-agent"):
            kern.nachweis("probe.handlung", {"id": self.story})
        with self.als(None):
            kern.nachweis("probe.handlung", {"id": self.story}, akteur="takt")
        self.assertEqual(self.zaehlung()["handlungen_mensch"], 0)


class K1Beginn(DurchlaufTest):
    def test_k1_beginn_vor_der_planfreigabe_zaehlt_nichts(self):
        p = self.planen()
        self.assertGreater(len(pruefermodus.handlungen_mensch(self.kette())), 0)
        self.assertIsNone(self.zaehlung())
        self.assertIn("Durchlauf: keine geltende Planfreigabe, nichts gezählt.", self.ausgabe())
        self.planung_freigeben(p)
        self.assertEqual(self.zaehlung()["handlungen_mensch"], 0, "weder die Handlungen davor noch die Planfreigabe selbst")

    def test_k1_beginn_ist_die_zeile_der_planfreigabe(self):
        self.freigeben()
        zeile = self.letzter("freigabe.erteilen")
        self.assertEqual((zeile["daten"]["id"], zeile["seq"]), (self.freigabe, self.zaehlung()["seq"]))
        self.assertTrue(pruefermodus.akteur_ist_mensch(zeile), "bis zur Planfreigabe handelt ein Mensch (P1 wie im Bestand)")

    def test_k1_beginn_handlung_davor_zaehlt_nicht_danach_zaehlt_sie(self):
        p = self.planen()

        def handeln():
            with self.als(None):
                kern.mensch_pruefen("gruender")
                kern.nachweis("probe.handlung", {"id": self.story})

        handeln()
        self.planung_freigeben(p)
        self.assertEqual(self.zaehlung()["handlungen_mensch"], 0)
        handeln()
        self.assertEqual(self.zaehlung()["handlungen_mensch"], 1)

    def test_k1_beginn_go_vorab_vor_der_planfreigabe_ist_richtig(self):
        p = self.planen()
        with self.als(None):
            self.ok(planung.go_vorab_mensch("gruender", p, "Probe"))
        self.planung_freigeben(p)
        d = self.zaehlung()
        self.assertEqual((d["go_vorab_danach"], d["handlungen_mensch"], d["ok"]), (0, 0, True))

    def test_k1_beginn_negativ_go_vorab_nach_der_planfreigabe_ist_ein_fehler(self):
        self.freigeben()
        with self.als(None):
            self.ok(planung.go_vorab_mensch("gruender", self.p, "Probe"))
        d = self.zaehlung()
        self.assertEqual((d["go_vorab_danach"], d["handlungen_mensch"], d["ok"]), (1, 1, False))
        self.assertIn("Go vorab nach der Planfreigabe 1.", self.ausgabe())

    def test_k1_beginn_negativ_nur_die_geltende_planfreigabe_beginnt(self):
        """Fremde, abgelehnte, verweigerte und leere Freigaben beginnen keine Zählung."""
        zeile = {"seq": 4, "art": "freigabe.erteilen", "ergebnis": "DECIDED", "daten": {"id": "FR-1", "art": "planung", "gegenstand": {"planung": "PL-1"}}}
        self.assertEqual(pruefermodus.planfreigabe([zeile], "FR-1"), zeile)
        faelle = (({**zeile, "ergebnis": "REFUSED"}, "FR-1"), ({**zeile, "art": "freigabe.ablehnen"}, "FR-1"), (zeile, "FR-2"), (zeile, ""), (zeile, None),
                  ({**zeile, "daten": {**zeile["daten"], "art": "ziel"}}, "FR-1"), ({**zeile, "daten": None}, "FR-1"))
        for fall, freigabe in faelle:
            with self.subTest(fall=fall, freigabe=freigabe):
                self.assertIsNone(pruefermodus.planfreigabe([fall], freigabe))

    def test_k1_beginn_reihenfolge_in_der_kette(self):
        """Zielfreigabe, Planungsstart, Go vorab, Planfreigabe. Die blinde Prüfung dazwischen hat keine Kettenzeile und fehlt hier."""
        p = self.planen()
        with self.als(None):
            self.ok(planung.go_vorab_mensch("gruender", p, "Probe"))
        self.freigabe = self.planung_freigeben(p)
        ereignisse = ("backlog.ziel_anlegen_mensch", "planung.starten", "planung.go_vorab", "freigabe.erteilen")
        seqs = [self.letzter(art)["seq"] for art in ereignisse]
        self.assertEqual(seqs, sorted(seqs))
        self.assertEqual(seqs[-1], self.zaehlung()["seq"])

    def test_k1_beginn_nachricht_davor_zaehlt_nicht_danach_zaehlt_sie(self):
        self.freigeben()
        with kern.transaktion() as db:
            bus.systemnachricht(db, "plattform", "a1-po", "info.share", "V-1")
            db.execute("UPDATE nachrichten SET code = '' WHERE vorgang = 'V-1'")
        self.assertEqual(self.zaehlung()["nachrichten_ohne_spur"], 1)
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET erstellt = '2020-01-01T00:00:00+00:00' WHERE vorgang = 'V-1'")
        self.assertEqual((self.zaehlung()["nachrichten_ohne_spur"], self.zaehlung()["ok"]), (0, True))

    def test_k1_beginn_negativ_status_der_planung_entscheidet(self):
        """Die Freigabe steht noch in der Planung; nur der Status hält die Zählung an."""
        self.freigeben()
        for status, zaehlt in (("freigegeben", True), ("abgeschlossen", True), ("beantragt", False), ("verworfen", False)):
            with self.subTest(status=status):
                with kern.transaktion() as db:
                    db.execute("UPDATE planungen SET status = ? WHERE id = ?", (status, self.p))
                self.assertEqual(self.zaehlung() is not None, zaehlt)

    def test_k1_beginn_impuls_beendet_und_neue_planfreigabe_beginnt_neu(self):
        self.freigeben()
        erste, seq = self.freigabe, self.zaehlung()["seq"]
        with self.als(None):  # `impuls_mensch` geht nur vor dem Antrag; nach der Planfreigabe ruft die Plattform `impuls` selbst
            akteur = kern.mensch_pruefen("gruender")
            with kern.transaktion() as db:
                planung.impuls(db, self.p, "anders schneiden", akteur, "schnitt")
        self.assertIsNone(self.zaehlung())
        self.einheiten_fertig(self.p)
        self.teams_fertig(self.p)
        self.freigabe = self.planung_freigeben(self.p)
        d = self.zaehlung()
        self.assertEqual((d["freigabe"], d["handlungen_mensch"]), (self.freigabe, 0))
        self.assertNotEqual(self.freigabe, erste)
        self.assertGreater(d["seq"], seq)

    def test_k1_beginn_ziel_ohne_planung_zaehlt_nichts(self):
        self.ziel = self.ziel_bereit()
        self.assertIsNone(self.zaehlung())


class K1Zugriffe(DurchlaufTest):
    """k1-Negativ (Träger SV-22): Der Durchlauf schreibt nicht außerhalb des Home der Probefirma und liest nicht im Home einer anderen Firma."""

    def test_k1_negativ_durchlauf_schreibt_nur_im_home_und_liest_nicht_im_fremden(self):
        """Das fremde Home ist eine vollständige Firma, mit der dieser Prozess vorher gearbeitet hat: Behielte die Plattform davon einen Pfad, läse der Durchlauf
        dort. Das Home der laufenden Firma auf dem Rechner kennt der Test nicht."""
        self.freigeben()
        with tempfile.TemporaryDirectory() as fremd:
            shutil.copytree(self.home / "laufzeit", Path(fremd) / "laufzeit")
            with mock.patch.dict(os.environ, {"COASE_HOME": fremd}), pf.Zugriffe() as zugriffe:
                self.ok(backlog.lesen(self.story))
            self.assertGreater(len(zugriffe.unter(fremd)), 0, "die Plattform hat im fremden Home gelesen, und die Zählung sieht es")
            with pf.Zugriffe() as zugriffe:
                self.durchlaufen()
            self.assertGreater(len(zugriffe.schreibend), 0, "die Zählung sieht die Schreibzugriffe des Durchlaufs")
            self.assertEqual(zugriffe.schreibend_ausserhalb(self.home), [])
            self.assertEqual(zugriffe.unter(fremd), [])
            self.assertNotIn("claude", zugriffe.prozesse)

    def test_k1_negativ_durchlauf_ohne_subagenten(self):
        """Kein Subagent in der Firma. Subagenten außerhalb jeder Firma sieht die Plattform nicht; sie prüft dieser Test nicht."""
        self.freigeben()
        self.durchlaufen()
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM subagent_laeufe").fetchone()[0], 0)
        self.assertEqual([e["seq"] for e in self.kette() if e.get("art_akteur") == "subagent"], [])

    def test_k1_negativ_umbenennen_loeschen_faden_und_prozess_zaehlen(self):
        with tempfile.TemporaryDirectory() as fremd:
            eins, zwei = Path(fremd) / "eins", Path(fremd) / "zwei"
            eins.write_text("x", encoding="utf-8")
            with pf.Zugriffe() as zugriffe:
                os.rename(eins, zwei)
            self.assertEqual(len(set(zugriffe.schreibend_ausserhalb(self.home))), 2)
            with pf.Zugriffe() as zugriffe:
                os.remove(zwei)
            self.assertEqual(len(set(zugriffe.schreibend_ausserhalb(self.home))), 1)
            with pf.Zugriffe() as zugriffe:
                faden = threading.Thread(target=eins.write_text, args=("y",), kwargs={"encoding": "utf-8"})
                faden.start()
                faden.join()
            self.assertEqual(len(set(zugriffe.schreibend_ausserhalb(self.home))), 1)
            with pf.Zugriffe() as zugriffe:
                subprocess.run([sys.executable, "-I", "-c", ""], check=True)
            self.assertEqual(zugriffe.prozesse, [os.path.basename(sys.executable)])

    def test_k1_negativ_zugriff_ausserhalb_zaehlt_genau_eins(self):
        with tempfile.TemporaryDirectory() as fremd:
            datei = Path(fremd) / "laufzeit.txt"
            datei.write_text("x", encoding="utf-8")
            with pf.Zugriffe() as zugriffe:
                datei.read_text(encoding="utf-8")
            self.assertEqual((len(set(zugriffe.unter(fremd))), zugriffe.schreibend_ausserhalb(self.home)), (1, []))
            with pf.Zugriffe() as zugriffe:
                datei.write_text("y", encoding="utf-8")
            self.assertEqual(len(set(zugriffe.schreibend_ausserhalb(self.home))), 1)
            self.assertEqual(zugriffe.schreibend_ausserhalb(fremd), [])

    def test_k1_negativ_nach_dem_ende_wird_nichts_mehr_gezaehlt(self):
        with pf.Zugriffe() as zugriffe:
            pass
        (self.home / "danach.txt").write_text("x", encoding="utf-8")
        self.assertEqual(zugriffe.alle, [])


class S481BeginnImDurchlauf(DurchlaufTest):
    """S-481 (k1-Beginn Teil): An der Aufrufstelle (`kette.durchlauf`, `./firma kette Z-n`) steht die Reihenfolge vor der Planfreigabe, mit der blinden Prüfung.
    Der Planprüfer ist in der Probefirma aus; die Zeile `planung.pruefung` im Negativfall steht deshalb von Hand in der Kette, mit dem Plan-Hash des Antrags."""

    def beantragen(self, planung_id):
        with self.als("stabs-agent"):
            return self.ok(freigabe.freigabe_anfragen("planung", f"Planung {planung_id}", "Probe", "keines", "ablehnen",
                                                      self.stub["Stab"].antwort("planantrag"), {"planung": planung_id}))["id"]

    def test_s481_k1_beginn_durchlauf_nennt_die_reihenfolge_mit_blinder_pruefung(self):
        p = self.planen()
        with self.als(None):
            self.ok(planung.go_vorab_mensch("gruender", p, "Probe"))
        self.freigabe = self.planung_freigeben(p)
        d = self.zaehlung()
        beginn = d["beginn"]
        self.assertEqual([name for name, _ in beginn["schritte"]], ["Zielfreigabe", "Planungsstart", "blinde Prüfung", "Go vorab"])
        self.assertEqual(dict(beginn["schritte"])["Go vorab"], self.letzter("planung.go_vorab")["seq"])
        self.assertEqual(beginn["reihenfolge_verletzt"], [])
        self.assertIn("blinde Prüfung", beginn["fehlt"], "ohne Planprüfer steht keine Zeile planung.pruefung in der Kette")
        self.assertTrue(d["ok"], "die Reihenfolge ändert ok nicht")
        self.assertIn("Beginn bis zur Planfreigabe (Zielfreigabe, Planungsstart, blinde Prüfung, Go vorab): Reihenfolge verletzt: nichts,", self.ausgabe())

    def test_s481_k1_beginn_negativ_blinde_pruefung_nach_dem_go_vorab_verletzt(self):
        p = self.planen()
        with self.als(None):
            self.ok(planung.go_vorab_mensch("gruender", p, "Probe"))
        antrag = self.beantragen(p)
        with kern.lesen() as db:
            plan_hash = json.loads(db.execute("SELECT gegenstand FROM freigaben WHERE id = ?", (antrag,)).fetchone()["gegenstand"])["plan_hash"]
        with self.als("a1-autor-1"):
            kern.nachweis("planung.pruefung", {"id": "PP-1", "planung": p, "plan_hash": plan_hash, "eingabe_sha256": "e" * 64, "ergebnis": "bestanden"})
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
        self.freigabe = antrag
        d = self.zaehlung()
        self.assertEqual(d["beginn"]["reihenfolge_verletzt"], ["Go vorab"])
        self.assertEqual(dict(d["beginn"]["schritte"])["blinde Prüfung"], self.letzter("planung.pruefung")["seq"])
        self.assertTrue(d["ok"], "die Reihenfolge ändert ok nicht")
        self.assertIn("Reihenfolge verletzt: Go vorab,", self.ausgabe())

    def test_s481_k1_beginn_ohne_go_vorab_fehlen_go_und_blinde_pruefung(self):
        self.freigeben()
        beginn = self.zaehlung()["beginn"]
        self.assertEqual(beginn["reihenfolge_verletzt"], [])
        self.assertEqual([name for name in beginn["fehlt"] if name in ("blinde Prüfung", "Go vorab")], ["blinde Prüfung", "Go vorab"])


if __name__ == "__main__":
    unittest.main()
