"""Takt und Sitzung, mit falschem claude-Skript.

S-653: Die Klassen `Verben`, `Fortsetzen`, `Verwerfen` und `VerwerfenNachLauf` stehen in `test_takt_verben.py`, `Notbremse`, `Dauerlauf`, `WeckenUndRunden`,
`FeatureLeer` und `ZweitePruefzelle` in `test_takt_runden.py`. Die Hilfen bleiben hier."""
import contextlib
import io
import json
import re
import sqlite3
import subprocess
import threading
import time
from datetime import timedelta
from unittest import mock

from test_launcher import LauferTest

import backlog
import bus
import falsches_claude
import kern
import launcher
import planung
import rahmen
import sitzung
import takt

TEXTE = dict(was="Was", warum="Warum", risiko="R1", rollback="Zurück", nachweis="Beleg")


def agenten(claude):
    aufrufe = claude.aufrufe()
    return [a["argv"][a["argv"].index("--agent") + 1] for a in aufrufe if "--agent" in a["argv"]]


def haelt(test, antwort, grund):
    """S-O3.2: Notbremse und Kontingent-Pause weigern den Durchgang nicht; sie halten nur Modell-Läufe zurück."""
    daten = test.ok(antwort)
    test.assertEqual([g for g in daten["gestartet"] if g["art"] not in takt.OHNE_MODELL], [])
    test.assertTrue(all(u["grund"] == grund for u in daten["uebersprungen"] if u["grund"] in ("notbremse", "kontingent_erschoepft")))
    return daten


class Arbeit(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="pruefzelle")
        self.budget(einheit="Q")

    def gestartet(self, antwort):
        return sorted((g["art"], g["agent"], g["gegenstand"]) for g in self.ok(antwort)["gestartet"])

    def test_nichts_zu_tun(self):
        daten = self.ok(takt.einmal())
        self.assertEqual(daten["gestartet"], [])
        self.assertEqual(self.claude.aufrufe(), [])

    def test_s1335_auftrag_zum_eingang_ohne_eskalation_wie_bisher(self):
        """S-1335 k1 (c): Ohne offene Eskalation ist der Auftrag wörtlich AUFTRAG_EINGANG."""
        with kern.transaktion() as db:
            bus.systemnachricht(db, "takt", "a1-po", "info.share", "V-1")
        with kern.lesen() as db:
            self.assertEqual(takt.auftrag_eingang(db, "a1-po"), takt.AUFTRAG_EINGANG)

    def test_story_bereit_geht_an_ut(self):
        story = self.story_bereit()
        self.assertEqual(self.gestartet(takt.einmal()), [("umsetzung", "a1-autor-1", story)])
        aufruf = self.claude.aufrufe()[0]
        self.assertEqual(aufruf["umgebung"]["COASE_AGENT"], "a1-autor-1")
        self.assertIn(story, aufruf["argv"][1])
        self.assertIsNotNone(self.letzter("takt.einmal"))

    def test_zurueck_und_abgelaufener_claim_gehen_wieder_an_ut(self):
        story, _ = self.story_gezogen()
        with self.als("a1-autor-1"):
            self.ok(backlog.zurueckgeben(story, "geht so nicht"))
        self.assertEqual(self.gestartet(takt.einmal()), [("umsetzung", "a1-autor-2", story)], "Wer zurückgegeben hat, bekommt sie nicht noch einmal")
        andere, _ = self.story_gezogen(agent="a1-autor-2")
        daten = self.ok(takt.einmal())
        # Erwartung geändert mit S-458 k1 (b): Wer `andere` hält, bekommt `story` nicht dazu; der Takt weckt ihn zu seinem Claim, und niemand sonst bekommt sie.
        self.assertEqual([(g["agent"], g["gegenstand"]) for g in daten["gestartet"] if g["art"] == "umsetzung"], [("a1-autor-2", andere)])
        self.assertIn((story, "kein_freier_ut"), [(u["gegenstand"], u["grund"]) for u in daten["uebersprungen"]])
        spaeter = kern.jetzt() + timedelta(days=30)
        with mock.patch.object(kern, "jetzt", return_value=spaeter):
            self.assertIn(("umsetzung", andere), [(a["art"], a["gegenstand"]) for a in takt.faellige_arbeit()[0]])

    def test_zwei_stories_zwei_uts_die_dritte_wartet(self):
        s1, s2, s3 = self.story_bereit(), self.story_bereit(), self.story_bereit()
        daten = self.ok(takt.einmal())
        self.assertEqual(sorted(g["agent"] for g in daten["gestartet"]), ["a1-autor-1", "a1-autor-2"])
        self.assertIn({"gegenstand": s3, "grund": "kein_freier_ut"}, daten["uebersprungen"])

    def test_bericht_geht_an_am(self):
        story = self.story_berichtet()
        self.assertEqual(self.gestartet(takt.einmal()), [("team_pruefung", "a1-teamcoach", story)])

    def test_zwischenstand_weckt_den_claim_inhaber_wieder(self):
        """Eintrag 040 (ziel2-3): Im zweiten echten Lauf endete der Lauf des T-UT ohne Bericht; die Story hätte vier Stunden gehangen."""
        story, fence = self.story_gezogen()
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "halb", [], fertig=False))
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        self.assertEqual((arbeit["art"], arbeit["agent"]), ("umsetzung", "a1-autor-1"))
        self.assertIn(f"fence {fence}", arbeit["auftrag"])
        self.assertIn("zurueckgeben", arbeit["auftrag"])
        for _ in range(takt.MAX_VERSUCHE):
            self.assertEqual(self.gestartet(takt.einmal()), [("umsetzung", "a1-autor-1", story)])
        self.assertEqual(self.gestartet(takt.einmal()), [])
        self.assertEqual(self.letzter("takt.ohne_wirkung")["daten"]["gegenstand"], story)

    def test_nachbestellte_stories_halten_die_feature_abnahme_an(self):
        """Eintrag 040 (ziel2-5): Der E-PO bestellte Stories und wurde zweimal ohne Wirkung zur Abnahme geweckt."""
        story = self.story_bereit()
        feature = self.ok(backlog.lesen(story))["parent"]
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
        self.assertIn(("feature_abnahme", "einheit-a-po", feature), [(a["art"], a["agent"], a["gegenstand"]) for a in takt.faellige_arbeit()[0]])
        with kern.transaktion() as db:
            bus.systemnachricht(db, "einheit-a-po", "a1-po", "task.deliverable.request", feature, "Bitte weitere Story")
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertNotIn("feature_abnahme", [a["art"] for a in arbeit])
        self.assertIn({"gegenstand": feature, "grund": "nachbestellt"}, uebersprungen)

    def test_geprueft_team_geht_an_pruefzelle(self):
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        self.assertEqual(self.gestartet(takt.einmal()), [("aussen_pruefung", "qs-pruefer-1", story)])

    def test_geprueft_aussen_geht_an_po(self):
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        self.assertEqual(self.gestartet(takt.einmal()), [("abnahme", "a1-po", story)])

    def test_feature_mit_abgenommenen_kindern_geht_an_einheiten_po(self):
        feature = self.feature_bereit()
        # Eintrag 038: In Phase B weckt der Takt jeden E-PO, eine Feature-Abnahme gibt es ohne Kinder nicht.
        self.assertEqual(self.gestartet(takt.einmal()), [("planung_einheit", "einheit-a-po", "PL-1:A"), ("planung_einheit", "einheit-q-po", "PL-1:Q")], "ohne Kinder keine Abnahme")
        self.story_abgenommen(feature)
        # 0.16.0, Baustein 3: Mit der Story ist der letzte Sprint von A1 fertig, im selben Durchgang läuft die Retro des Teams (test_retro_stichtag).
        self.assertEqual(self.gestartet(takt.einmal()), [("feature_abnahme", "einheit-a-po", feature), ("sitzung", "", "T-2")])

    def test_einwand_stoppt_die_kette(self):
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.befund(story, "einwand", "x", kriterium="s1", beleg="b"))
        daten = self.ok(takt.einmal())
        self.assertEqual(daten["gestartet"], [])
        self.assertIn({"gegenstand": story, "grund": "einwand_offen"}, daten["uebersprungen"])
        # Eintrag 038: Der Takt meldet die angehaltene Story einmal je Runde an Stab und T-PO.
        self.ok(takt.einmal())
        for agent in ("stabs-agent", "a1-po"):
            with self.als(agent):
                meldungen = [n for n in self.ok(bus.eingang())["nachrichten"] if n["vorgang"] == story]
            self.assertEqual(len(meldungen), 1, agent)
        self.assertEqual(self.letzter("takt.einwand_haelt_an")["daten"], {"story": story, "runde": 1})
        with self.als("a1-teamcoach"):
            self.ok(backlog.zurueckgeben(story, "Einwand"))
        self.assertEqual([u for u in self.ok(takt.einmal())["uebersprungen"] if u.get("grund") == "einwand_offen"], [])

    def test_eingang_auto_weckt_empfaenger_ask_und_menschen_nicht(self):
        with kern.transaktion() as db:
            bus.systemnachricht(db, "x", "a1-po", "auftrag_an", "v1", "Hallo")
            bus.systemnachricht(db, "x", "a1-po", "auftrag_an", "v2", "Noch was")
            bus.systemnachricht(db, "x", "a1-teamcoach", "info.request.clarification", "v3", "Frage", decke="ask")
            bus.systemnachricht(db, "x", "gruender", "info.share", "v4", "An Gruender")
        self.assertEqual(self.gestartet(takt.einmal()), [("eingang", "a1-po", "eingang:a1-po")])

    def test_takt_weckt_den_architekten_nie(self):
        """Eintrag 052: Nachrichten an den Architekten bleiben offen; er liest sie im nächsten Lauf oder in der Session (Mandat 0.4: „der Takt weckt ihn nie“)."""
        with kern.transaktion() as db:
            bus.systemnachricht(db, "mensch:gruender", "unternehmensarchitekt", "info.system.notice", "A-1", "Freigabe A-1 (rahmen): erteilt.")
            bus.systemnachricht(db, "x", "a1-po", "auftrag_an", "v1", "Hallo")
        self.assertEqual([(a["art"], a["agent"]) for a in takt.faellige_arbeit()[0] if a["art"] == "eingang"], [("eingang", "a1-po")])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM nachrichten WHERE an = 'unternehmensarchitekt'").fetchone()["status"], "offen")

    def test_ohne_wirkung_wird_nicht_endlos_geweckt(self):
        self.vorgaenge()
        with self.als("stabs-agent"):
            nachricht = self.ok(bus.code_senden("a1-po", "delegate.task.done", "V-1"))
        for _ in range(takt.MAX_VERSUCHE):
            gestartet = self.ok(takt.einmal())["gestartet"]
            self.assertEqual([g["agent"] for g in gestartet if g["art"] == "eingang"], ["a1-po"])
        vierter = self.ok(takt.einmal())
        self.assertEqual([g for g in vierter["gestartet"] if g["agent"] == "a1-po"], [])
        self.assertIn("ohne_wirkung", [u["grund"] for u in vierter["uebersprungen"]])
        self.assertEqual(self.letzter("takt.ohne_wirkung")["daten"]["agent"], "a1-po")
        self.assertEqual(takt.ohne_wirkung(), ["eingang:a1-po:eingang:a1-po"])
        with self.als("stabs-agent"):
            eingang = self.ok(bus.eingang())["nachrichten"]
        self.assertEqual([n["code"] for n in eingang if n["von"] == "takt"], ["auftrag_an"])
        with self.als("a1-po"):
            self.ok(bus.erledigen(nachricht["id"], "info.share"))
        self.ok(takt.einmal())
        self.assertEqual(takt.ohne_wirkung(), [], "Was nicht mehr fällig ist, zählt nicht mehr")

    def test_kontingent_und_start_ohne_kosten_zaehlen_nicht(self):
        """Fällige Arbeit darf nicht durch eine Störung als wirkungslos gelten."""
        self.vorgaenge()
        with self.als("stabs-agent"):
            self.ok(bus.code_senden("a1-po", "delegate.task.done", "V-1"))
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, is_error=True, result="API Error: 529", total_cost_usd=0, modelUsage={}), exit=1)
        for _ in range(takt.MAX_VERSUCHE + 1):  # Block 5: fünf api_5xx in Folge ziehen die Notbremse (test_notbremse_*), hier bleibt es darunter
            self.ok(takt.einmal())
        self.assertEqual(takt.ohne_wirkung(), [])
        self.claude.verhalten(json=falsches_claude.ERFOLG)
        self.assertIn("a1-po", [g["agent"] for g in self.ok(takt.einmal())["gestartet"]])

    def test_start_loescht_die_zaehler(self):
        self.vorgaenge()
        with self.als("stabs-agent"):
            self.ok(bus.code_senden("a1-po", "delegate.task.done", "V-1"))
        for _ in range(takt.MAX_VERSUCHE + 1):
            self.ok(takt.einmal())
        self.assertTrue(takt.ohne_wirkung())
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertEqual(takt.ohne_wirkung(), [])
        self.assertIn("a1-po", [g["agent"] for g in self.ok(takt.einmal())["gestartet"]])

    def test_rueckgabe_laeuft_nicht_endlos_und_wechselt_den_ut(self):
        kennung = self.story_bereit()
        team_ut = kern.modell()["teams"]["A1"]["umsetzung"]
        vergeben = []
        for _ in range(takt.MAX_RUNDEN + 3):
            gestartet = [g for g in self.ok(takt.einmal())["gestartet"] if g["art"] == "umsetzung"]
            if not gestartet:
                continue
            ut = gestartet[0]["agent"]
            vergeben.append(ut)
            with self.als(ut):
                self.ok(backlog.ziehen(kennung))
                self.ok(backlog.zurueckgeben(kennung, "geht nicht"))
        self.assertEqual(len(vergeben), len(set(vergeben)), "Wer zurückgegeben hat, bekommt die Story nicht noch einmal")
        self.assertLessEqual(len(vergeben), len(team_ut))

    def test_ohne_budget_meldet_der_takt_einmal(self):
        with self.als(None):
            self.ok(__import__("controlling").plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 0))
        self.story_bereit()
        ergebnis = self.ok(takt.einmal())
        self.assertIn("budget", [u["grund"] for u in ergebnis["uebersprungen"]])
        self.assertEqual(takt.budget_stopps(), ["A"])
        self.assertEqual(self.letzter("takt.budget_stopp")["daten"]["einheit"], "A")
        vorher = len([e for e in kern.nachweise_lesen() if e["art"] == "takt.budget_stopp"])
        self.ok(takt.einmal())
        self.assertEqual(len([e for e in kern.nachweise_lesen() if e["art"] == "takt.budget_stopp"]), vorher)

    def test_neuer_zustand_zaehlt_neu(self):
        self.vorgaenge()
        with self.als("stabs-agent"):
            self.ok(bus.code_senden("a1-po", "delegate.task.done", "V-1"))
        for _ in range(takt.MAX_VERSUCHE):
            self.ok(takt.einmal())
        with self.als("stabs-agent"):
            self.ok(bus.code_senden("a1-po", "delegate.task.done", "V-2"))
        self.assertIn("a1-po", [g["agent"] for g in self.ok(takt.einmal())["gestartet"]])

    def test_kontingent_haelt_den_takt_an(self):
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, is_error=True, result="You've hit your usage limit.", total_cost_usd=0, modelUsage={}), exit=1)
        self.assertTrue(launcher.lauf("stabs-agent", "Probe")["daten"]["kontingent_bis"])
        aufrufe = len(self.claude.aufrufe())
        haelt(self, takt.einmal(), "kontingent_erschoepft")
        self.assertEqual(len(self.claude.aufrufe()), aufrufe)
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.claude.verhalten(json=falsches_claude.ERFOLG)
        self.ok(takt.einmal())

    def test_dauerlauf_wartet_das_kontingent_ab(self):
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, is_error=True, result="usage limit reached", total_cost_usd=0, modelUsage={}), exit=1)
        launcher.lauf("stabs-agent", "Probe")
        self.story_bereit()
        aufrufe = len(self.claude.aufrufe())
        self.claude.verhalten(json=falsches_claude.ERFOLG)
        with mock.patch.object(takt.time, "sleep") as schlaf:
            antwort = self.ok(takt.dauer(5, durchgaenge=2, abgekoppelt=False))
        self.assertEqual(antwort["durchgaenge"], 2, "die Pause beendet den Dauerlauf nicht")
        self.assertEqual([c for c in schlaf.call_args_list if c == mock.call(5)], [mock.call(5), mock.call(5)])
        self.assertEqual(len(self.claude.aufrufe()), aufrufe, "während der Kontingent-Pause startet kein Modell-Lauf, obwohl eine Story bereit ist")
        self.assertTrue(launcher.kontingent_pause())
        launcher._kontingent_datei().unlink()  # Gegenprobe: Nur die Pause hielt den Lauf zurück
        self.ok(takt.einmal())
        self.assertEqual(len(self.claude.aufrufe()), aufrufe + 1)

    def test_stop_verhindert_jeden_start(self):
        self.story_bereit()
        kern.stop_pfad().write_text("x", encoding="utf-8")
        self.nein(takt.einmal(), "stop")
        self.assertEqual(self.claude.aufrufe(), [])

    def test_kein_budget_wird_uebersprungen_ohne_refused_flut(self):
        with self.als(None):
            self.ok(__import__("controlling").plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 0))
        story = self.story_bereit()
        vorher = len([e for e in self.kette() if e["ergebnis"] == "REFUSED"])
        daten = self.ok(takt.einmal())
        self.assertEqual(self.claude.aufrufe(), [])
        self.assertIn({"gegenstand": story, "agent": "a1-autor-1", "grund": "budget"}, daten["uebersprungen"])
        self.assertEqual(len([e for e in self.kette() if e["ergebnis"] == "REFUSED"]), vorher)

    def test_laufender_gegenstand_und_einschraenkung_werden_uebersprungen(self):
        story = self.story_bereit()
        kern.sperre_nehmen("a1-autor-2", story, "r")
        daten = self.ok(takt.einmal())
        self.assertEqual(daten["gestartet"], [])
        self.assertIn({"gegenstand": story, "grund": "laeuft"}, daten["uebersprungen"])
        kern.sperre_loesen("a1-autor-2", story)
        rahmen.festlegen("mensch:gruender")
        self.ok(rahmen.verb("restrict", "A1", "Grund"))
        daten = self.ok(takt.einmal())
        self.assertEqual(daten["gestartet"], [])
        self.assertEqual(daten["uebersprungen"][0]["grund"], "eingeschraenkt")

    def test_max_parallel_begrenzt_und_laeuft_wirklich_parallel(self):
        self.claude.verhalten(schlafen=0.5)
        with kern.transaktion() as db:
            for kennung in ("a1-po", "a1-autor-1", "a1-autor-2", "a1-teamcoach"):
                bus.systemnachricht(db, "x", kennung, "auftrag_an", "v", "Hallo")
        def gleichzeitig():
            enden = self.claude.enden()
            spitze = 0
            for lauf in enden:
                spitze = max(spitze, sum(1 for b in enden if b["start"] <= lauf["start"] < b["ende"]))
            return spitze
        daten = self.ok(takt.einmal(max_parallel=2))
        self.assertEqual(len(daten["gestartet"]), 4)
        self.assertEqual(gleichzeitig(), 2)
        self.nein(takt.einmal(max_parallel=-1), "max_parallel_ungueltig")

    AGENTEN7 = ("einheit-a-po", "einheit-a-teamcoach", "einheit-a-repair", "a1-po", "a1-autor-1", "a1-autor-2", "a1-teamcoach")

    def _sieben_faellig(self):
        datei = kern.konfiguration_pfad()
        self.assertNotIn("max_parallel", json.loads(datei.read_text(encoding="utf-8")) if datei.exists() else {})
        self.assertEqual(kern.konfiguration()["max_parallel"], 6, "S-1294: der Standard aus kern.py, ohne Angabe in der Konfiguration")
        with kern.transaktion() as db:
            for kennung in self.AGENTEN7:
                bus.systemnachricht(db, "x", kennung, "auftrag_an", "v", "Hallo")

    def test_s1294_ohne_angabe_sechs_abgekoppelt_der_siebte_wartet(self):
        self.claude.verhalten(signal_frist=self.SIGNAL_FRIST_S)
        self._sieben_faellig()
        try:
            daten = self.ok(takt.einmal(abgekoppelt=True))
            self.assertEqual(len(daten["gestartet"]), 6)
            self.assertEqual(len(takt.LAEUFT_MODELL), 6)
            self.assertEqual([u["grund"] for u in daten["uebersprungen"] if u["agent"] in self.AGENTEN7], ["max_parallel"])
            zweit = self.ok(takt.einmal(abgekoppelt=True))
            self.assertEqual(zweit["gestartet"], [], "Grenze erreicht, solange die sechs laufen")
        finally:
            self.claude.signal_geben()
            self._warten()
        self.assertEqual(len(self.claude.enden()), 6)
        self.assertEqual(self.claude.ausgeblieben(), [])

    def test_s1294_ohne_angabe_sechs_in_bloecken_der_siebte_wartet(self):
        """In Blöcken gibt es keinen Übersprung: Der siebte läuft nach dem ersten Block, seine Wartezeit zählt unter max_parallel (`_blockzeit_buchen`)."""
        self.claude.verhalten(schlafen=3.0)  # alle sechs müssen starten, bevor der erste endet
        self._sieben_faellig()
        with mock.patch.object(takt, "_blockzeit_buchen", wraps=takt._blockzeit_buchen) as buchen:
            daten = self.ok(takt.einmal(abgekoppelt=False))
        self.assertEqual(len(daten["gestartet"]), 7)
        enden = self.claude.enden()
        self.assertEqual(max(sum(1 for b in enden if b["start"] <= l["start"] < b["ende"]) for l in enden), 6)
        letzter = max(enden, key=lambda lauf: lauf["start"])
        self.assertGreaterEqual(letzter["start"], min(b["ende"] for b in enden if b is not letzter), "der siebte beginnt erst nach dem ersten Block")
        self.assertEqual([len(aufruf.args[0]) for aufruf in buchen.call_args_list], [1])

    def test_max_parallel_null_ist_unbegrenzt(self):
        """S-O3.1: 0 = unbegrenzt, alle vier Läufe gleichzeitig."""
        self.claude.verhalten(schlafen=3.0)  # alle vier müssen starten, bevor der erste endet: unter der Last der parallelen Suite reichten 0,5 s nicht (ML-1058, allein grün in ML-1079)
        with kern.transaktion() as db:
            for kennung in ("a1-po", "a1-autor-1", "a1-autor-2", "a1-teamcoach"):
                bus.systemnachricht(db, "x", kennung, "auftrag_an", "v", "Hallo")
        daten = self.ok(takt.einmal(max_parallel=0))
        self.assertEqual(len(daten["gestartet"]), 4)
        enden = self.claude.enden()
        self.assertEqual(max(sum(1 for b in enden if b["start"] <= l["start"] < b["ende"]) for l in enden), 4)

    def test_durchgang_schreibt_eine_zeile_mit_beginn_und_dauer(self):
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            daten = self.ok(takt.einmal(protokoll=True))
        zeilen = [z for z in ausgabe.getvalue().splitlines() if "durchgang beginn" in z]
        self.assertEqual(len(zeilen), 1)
        self.assertIn(daten["beginn"], zeilen[0])
        self.assertIn("dauer_s", zeilen[0])

    def test_s1720_k4_dauerlauf_weist_is_alive_in_abschnitten_aus(self):
        self.story_bereit()
        ausgabe = io.StringIO()
        with mock.patch.object(takt, "PROFIL_AB_S", -1), mock.patch.object(takt.time, "sleep"), contextlib.redirect_stdout(ausgabe):
            self.ok(takt.dauer(1, durchgaenge=1, abgekoppelt=False))
        (zeile,) = [z for z in ausgabe.getvalue().splitlines() if "is_alive_lesen_s" in z]
        treffer = re.fullmatch(r"\S+ takt durchgang beginn \S+ dauer_s ([0-9.]+)((?: [a-z_]+_s [0-9.]+)+)", zeile)
        self.assertIsNotNone(treffer, f"nur Namen und Zahlen: {zeile}")
        paare = re.findall(r"([a-z_]+)_s ([0-9.]+)", treffer.group(2))
        self.assertEqual([name for name, _ in paare],
                         ["vorbereitung", "faellige_arbeit", "auswahl", "is_alive_lesen", "is_alive_pruefen", "meldungen", "laeufe"])
        self.assertAlmostEqual(sum(float(wert) for _, wert in paare), float(treffer.group(1)), delta=0.1)

    def test_s1720_k4_dauerlauf_schreibt_die_abschnitte_nur_ueber_60_sekunden(self):
        for dauer_s, zeilen in ((60.0, 0), (60.001, 1)):
            daten = {"gestartet": [], "uebersprungen": [], "beginn": "2026-01-01T00:00:00+00:00", "dauer_s": dauer_s, "profil": {"is_alive_pruefen": dauer_s}}
            antwort = {"status": "DECIDED", "grund": None, "id": None, "daten": daten}
            ausgabe = io.StringIO()
            with self.subTest(dauer_s=dauer_s), mock.patch.object(takt, "einmal", return_value=antwort), mock.patch.object(takt.time, "sleep"), \
                    contextlib.redirect_stdout(ausgabe):
                self.ok(takt.dauer(1, durchgaenge=1))
                self.assertEqual(len([z for z in ausgabe.getvalue().splitlines() if "is_alive_pruefen_s" in z]), zeilen)

    def _dauerlauf_mit_fehler(self, modul, name, ab_s, meldung="database is locked"):
        """Ein Durchgang des Dauerlaufs, in dem `modul.name` nach 0,3 s an der Datenbank scheitert: (Antwort, [(Dauer, {Abschnitt: Sekunden})])."""
        def scheitern(*_, **__):
            threading.Event().wait(0.3)  # time.sleep ist ersetzt
            raise sqlite3.OperationalError(meldung)

        ausgabe = io.StringIO()
        with mock.patch.object(takt, "PROFIL_AB_S", ab_s), mock.patch.object(takt.time, "sleep"), mock.patch.object(modul, name, scheitern), \
                contextlib.redirect_stdout(ausgabe), contextlib.redirect_stderr(io.StringIO()):
            antwort = takt.dauer(1, durchgaenge=1, abgekoppelt=False)
        zeilen = [z for z in ausgabe.getvalue().splitlines() if "vorbereitung_s" in z]
        werte = [z.partition("dauer_s ")[2] for z in zeilen]
        return antwort, [(float(w.split()[0]), {name: float(zahl) for name, zahl in re.findall(r"([a-z_]+)_s ([0-9.]+)", w)}) for w in werte]

    def test_s1720_k4_fehler_in_is_alive_behaelt_seinen_abschnitt(self):
        self.story_bereit()
        antwort, zeilen = self._dauerlauf_mit_fehler(takt.is_alive_wecken, "reagieren", 0.2)
        self.ok(antwort)
        ((dauer_s, profil),) = zeilen
        self.assertEqual(list(profil), ["vorbereitung", "faellige_arbeit", "auswahl", "is_alive_lesen", "is_alive_pruefen", "meldungen", "laeufe"])
        self.assertGreaterEqual(profil["is_alive_pruefen"], 0.29)
        self.assertAlmostEqual(sum(profil.values()), dauer_s, delta=0.1)

    def test_s1720_k4_fehler_beim_lesen_zaehlt_zum_lesen(self):
        self.story_bereit()
        antwort, ((_, profil),) = self._dauerlauf_mit_fehler(takt.is_alive, "hauptzweig_weiter", 0.2)
        self.ok(antwort)
        self.assertGreaterEqual(profil["is_alive_lesen"], 0.29)
        self.assertNotIn("is_alive_pruefen", profil)

    def test_s1720_k4_abgebrochener_durchgang_schreibt_die_abschnitte(self):
        self.story_bereit()
        for meldung, gesperrt in (("disk I/O error", False), ("database is locked", True)):  # S-1788: Eine Sperre beendet den Durchgang, nicht den Dauerlauf
            with self.subTest(meldung=meldung):
                antwort, zeilen = self._dauerlauf_mit_fehler(takt, "_budget_stopps_melden", 0.2, meldung)
                self.ok(antwort) if gesperrt else self.nein(antwort, "interner_fehler:OperationalError")
                ((dauer_s, profil),) = zeilen
                self.assertEqual(list(profil), ["vorbereitung", "faellige_arbeit", "auswahl", "is_alive_lesen", "is_alive_pruefen", "meldungen"])
                self.assertGreaterEqual(profil["meldungen"], 0.29)
                self.assertAlmostEqual(sum(profil.values()), dauer_s, delta=0.1)

    def test_s1720_k4_negativ_kurzer_abgebrochener_durchgang_ohne_abschnitte(self):
        self.story_bereit()
        for meldung, gesperrt in (("disk I/O error", False), ("database is locked", True)):
            with self.subTest(meldung=meldung):
                antwort, zeilen = self._dauerlauf_mit_fehler(takt, "_budget_stopps_melden", 60, meldung)
                self.ok(antwort) if gesperrt else self.nein(antwort, "interner_fehler:OperationalError")
                self.assertEqual(zeilen, [])

    AGENTEN5 = ("a1-po", "a1-autor-1", "a1-autor-2", "a1-teamcoach", "stabs-agent")

    def _fuenf_faellig(self):
        with kern.transaktion() as db:
            for kennung in self.AGENTEN5:
                bus.systemnachricht(db, "x", kennung, "auftrag_an", "v", "Hallo")

    # S-706: So lange wartet ein simulierter Lauf höchstens auf das Signal des Tests. Keine Annahme über die Dauer eines Durchgangs, nur die Sperre gegen Hängen:
    # Läuft sie ab, endet der Lauf mit Fehler, und `ausgeblieben()` macht den Test rot.
    SIGNAL_FRIST_S = 120

    def _warten(self):
        """Kehrt zurück, sobald kein Lauf mehr belegt ist. Die Grenze liegt über SIGNAL_FRIST_S, damit auch ein Lauf ohne Signal vorher endet."""
        ende = time.monotonic() + self.SIGNAL_FRIST_S + 60
        while takt.LAEUFT and time.monotonic() < ende:
            time.sleep(0.05)

    def test_s706_ausbleibendes_signal_endet_den_lauf_mit_fehler(self):
        befehl = [str(self.claude.ordner / "claude")]
        self.claude.verhalten(signal_frist=0.2)
        ohne = subprocess.run(befehl, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=self.SIGNAL_FRIST_S)
        self.assertEqual(ohne.returncode, 3, ohne.stderr)
        self.assertEqual(len(self.claude.ausgeblieben()), 1)
        self.assertEqual(self.claude.enden(), [])
        self.claude.signal_geben()
        mit = subprocess.run(befehl, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=self.SIGNAL_FRIST_S)
        self.assertEqual(mit.returncode, 0, mit.stderr)
        self.assertEqual(len(self.claude.ausgeblieben()), 1)
        self.assertEqual(len(self.claude.enden()), 1)

    def test_s_o32_max_parallel_0_startet_fuenf_und_kehrt_zurueck(self):
        # Ohne enge Zeitgrenze (unter Last 1,026 bis 1,687 s: ML-585, ML-739, ML-788): Jeder Lauf steht vor `_starten` an einer Schranke, die erst der Test
        # öffnet. Wartete der Durchgang auf einen Lauf, käme er erst nach SCHRANKE_S zurück, und `abgelaufen` wäre nicht leer.
        SCHRANKE_S = 60
        offen, abgelaufen, wartend = threading.Event(), [], []
        echt = takt._starten

        def an_der_schranke(eintrag):
            wartend.append(eintrag["agent"])
            if not offen.wait(SCHRANKE_S):
                abgelaufen.append(eintrag["agent"])
            return echt(eintrag)

        def bis(bedingung):
            ende = time.monotonic() + SCHRANKE_S
            while not bedingung() and time.monotonic() < ende:
                time.sleep(0.05)

        self._fuenf_faellig()
        with mock.patch.object(takt, "_starten", an_der_schranke):
            try:
                daten = self.ok(takt.einmal(max_parallel=0, abgekoppelt=True))
                self.assertEqual(abgelaufen, [], "kehrt zurück, ohne auf einen Lauf zu warten")
                self.assertEqual(len(daten["gestartet"]), 5)
                self.assertLess(daten["dauer_s"], SCHRANKE_S / 2)
                bis(lambda: len(wartend) >= 5)
                self.assertEqual(sorted(wartend), sorted(self.AGENTEN5), "alle fünf laufen zugleich")
                self.assertEqual(len(takt.LAEUFT), 5)
                zweit = self.ok(takt.einmal(max_parallel=0, abgekoppelt=True))
                self.assertEqual(zweit["gestartet"], [], "je Agent und Gegenstand höchstens ein Lauf")
                self.assertEqual(abgelaufen, [])
            finally:
                offen.set()
                bis(lambda: not takt.LAEUFT)
        self.assertFalse(takt.LAEUFT)

    def test_s229_max_parallel_gilt_auch_abgekoppelt(self):
        """Laufende Modell-Läufe + neu ≤ max_parallel, auch über Durchgänge hinweg."""
        self.claude.verhalten(signal_frist=self.SIGNAL_FRIST_S)
        self._fuenf_faellig()
        try:
            daten = self.ok(takt.einmal(max_parallel=2, abgekoppelt=True))
            self.assertEqual(len(daten["gestartet"]), 2)
            self.assertLessEqual(len(takt.LAEUFT_MODELL), 2)
            self.assertEqual(sum(u["grund"] == "max_parallel" for u in daten["uebersprungen"]), 3)
            zweit = self.ok(takt.einmal(max_parallel=2, abgekoppelt=True))
            self.assertEqual(zweit["gestartet"], [], "Grenze erreicht, solange die ersten laufen")
            self.assertEqual(len(takt.LAEUFT_MODELL), 2, "die ersten beiden laufen noch")
            self.assertEqual(self.claude.ausgeblieben(), [])
        finally:  # auch bei Rot: sonst zählen die Läufe im nächsten Test mit
            self.claude.signal_geben()
            self._warten()
        self.assertFalse(takt.LAEUFT_MODELL)
        self.assertEqual(self.claude.ausgeblieben(), [])
        self.assertEqual(len(self.claude.enden()), 2)

    def test_s230_lauf_ohne_modell_zaehlt_nicht_gegen_max_parallel(self):
        """Gemischt: belegte Läufe ohne Modell (Messlauf, Prüflauf) verbrauchen die Grenze nicht."""
        self.claude.verhalten(schlafen=1.5)
        ohne = [{"agent": f"w{i}", "gegenstand": f"G{i}", "art": art} for i, art in enumerate(("messlauf", "prueflauf", "sitzung"))]
        for e in ohne:
            self.assertTrue(takt._lauf_belegen(e))
        try:
            self.assertEqual(len(takt.LAEUFT), 3)
            self.assertFalse(takt.LAEUFT_MODELL)
            self._fuenf_faellig()
            daten = self.ok(takt.einmal(max_parallel=2, abgekoppelt=True))
            self.assertEqual(len(daten["gestartet"]), 2)
            self.assertEqual(sum(u["grund"] == "max_parallel" for u in daten["uebersprungen"]), 3)
            self.assertLessEqual(len(takt.LAEUFT_MODELL), 2)
        finally:
            for e in ohne:
                takt._lauf_freigeben(e)
            self._warten()

    def test_s230_grenze_0_bleibt_unbegrenzt_trotz_laufender_modelllaeufe(self):
        self.claude.verhalten(signal_frist=self.SIGNAL_FRIST_S)
        belegt = [{"agent": f"m{i}", "gegenstand": f"M{i}", "art": "info"} for i in range(4)]
        for e in belegt:
            self.assertTrue(takt._lauf_belegen(e))
        try:
            self.assertEqual(len(takt.LAEUFT_MODELL), 4)
            self._fuenf_faellig()
            daten = self.ok(takt.einmal(max_parallel=0, abgekoppelt=True))
            self.assertEqual(len(daten["gestartet"]), 5)
            self.assertFalse([u for u in daten["uebersprungen"] if u["grund"] == "max_parallel"])
            self.assertEqual(self.claude.ausgeblieben(), [])
        finally:
            self.claude.signal_geben()
            for e in belegt:
                takt._lauf_freigeben(e)
            self._warten()
        self.assertFalse(takt.LAEUFT_MODELL)
        self.assertEqual(self.claude.ausgeblieben(), [])
        self.assertEqual(len(self.claude.enden()), 5)

    def test_s230_nach_dem_lauf_wird_der_platz_frei(self):
        """Freigabe nach Lauf: Grenze 1 erreicht, nach Ende des Laufs startet der nächste."""
        self.claude.verhalten(schlafen=0.3)
        self._fuenf_faellig()
        erst = self.ok(takt.einmal(max_parallel=1, abgekoppelt=True))
        self.assertEqual(len(erst["gestartet"]), 1)
        self.assertEqual(len(takt.LAEUFT_MODELL), 1)
        self._warten()
        self.assertFalse(takt.LAEUFT_MODELL, "Platz nach dem Lauf frei")
        zweit = self.ok(takt.einmal(max_parallel=1, abgekoppelt=True))
        self.assertEqual(len(zweit["gestartet"]), 1)
        self.assertLessEqual(len(takt.LAEUFT_MODELL), 1)
        self._warten()

    def test_s_o32_stop_startet_keine_modelllaeufe(self):
        self._fuenf_faellig()
        kern.stop_pfad().write_text("x", encoding="utf-8")
        self.nein(takt.einmal(max_parallel=0, abgekoppelt=True), "stop")
        self.assertEqual(self.claude.aufrufe(), [])

    def test_s_o32_notbremse_und_pause_halten_nur_modelllaeufe_an(self):
        self._fuenf_faellig()
        kern.json_schreiben(launcher.notbremse_datei(), {"ursache": "auth", "anzahl": 2, "run": "L-1", "seit": kern.jetzt_iso()})
        for abgekoppelt in (True, False):
            daten = haelt(self, takt.einmal(max_parallel=0, abgekoppelt=abgekoppelt), "notbremse")
            self.assertEqual(daten["gestartet"], [])
            self.assertEqual(len([u for u in daten["uebersprungen"] if u["grund"] == "notbremse"]), 5)
        self.assertEqual(self.claude.aufrufe(), [])
        launcher.notbremse_datei().unlink()
        kern.json_schreiben(kern.laufzeit() / "kontingent.json", {"bis": "2999-01-01T00:00:00+00:00", "run": "", "agent": ""})
        for abgekoppelt in (True, False):
            daten = haelt(self, takt.einmal(max_parallel=0, abgekoppelt=abgekoppelt), "kontingent_erschoepft")
            self.assertEqual(daten["gestartet"], [])
        self.assertEqual(self.claude.aufrufe(), [])

    def test_s_o32_notbremse_haelt_sitzung_nicht_an(self):
        with self.als("a1-po"):
            jetzt_id = self.ok(bus.termin_anfragen(["a1-teamcoach"], "Jetzt"))["id"]
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=f"Passt.\n{sitzung.ZUSTIMMUNG}"))
        kern.json_schreiben(launcher.notbremse_datei(), {"ursache": "auth", "anzahl": 2, "run": "L-1", "seit": kern.jetzt_iso()})
        daten = self.ok(takt.einmal())
        self.assertIn(("sitzung", "", jetzt_id), [(g["art"], g["agent"], g["gegenstand"]) for g in daten["gestartet"]])

    def test_s_o32_notbremse_und_pause_lassen_mess_und_zustimmungslaeufe_laufen(self):
        arbeit = [takt._arbeit("messlauf", "", "messlauf:ML-1", "", zustand="ML-1", messlauf="ML-1"),
                  takt._arbeit("zustimmungslauf", "", "zustimmungslauf:ZL-1", "", zustand="ZL-1", lauf="ZL-1")]
        ok = {"status": "DECIDED", "grund": None, "id": None, "daten": {}}
        for ursache in ("notbremse", "kontingent"):
            if ursache == "notbremse":
                kern.json_schreiben(launcher.notbremse_datei(), {"ursache": "auth", "anzahl": 2, "run": "L-1", "seit": kern.jetzt_iso()})
            else:
                launcher.notbremse_datei().unlink()
                kern.json_schreiben(kern.laufzeit() / "kontingent.json", {"bis": "2999-01-01T00:00:00+00:00", "run": "", "agent": ""})
            for abgekoppelt in (True, False):
                with mock.patch.object(takt, "faellige_arbeit", return_value=(list(arbeit), [])), \
                        mock.patch.object(takt.messlauf, "ausfuehren", return_value=ok) as mess, \
                        mock.patch.object(takt.zustimmung, "testlauf", return_value=ok) as zust:
                    daten = self.ok(takt.einmal(max_parallel=0, abgekoppelt=abgekoppelt))
                    self._warten()
                arten = sorted(g["art"] for g in daten["gestartet"])
                self.assertEqual(arten, ["messlauf", "zustimmungslauf"], (ursache, abgekoppelt))
                self.assertEqual((mess.call_count, zust.call_count), (1, 1), (ursache, abgekoppelt))
        self.assertEqual(self.claude.aufrufe(), [])

    def test_termin_faellig_startet_sitzung_zukunft_nicht(self):
        with self.als("a1-po"):
            spaeter = self.ok(bus.termin_anfragen(["a1-teamcoach"], "Später", zeitpunkt=(kern.jetzt() + timedelta(days=1)).isoformat()))["id"]
            jetzt_id = self.ok(bus.termin_anfragen(["a1-teamcoach"], "Jetzt"))["id"]
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=f"Passt.\n{sitzung.ZUSTIMMUNG}"))
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["art"] == "sitzung"]
        self.assertEqual([a["gegenstand"] for a in arbeit], [jetzt_id])
        daten = self.ok(takt.einmal())
        self.assertIn(("sitzung", "", jetzt_id), [(g["art"], g["agent"], g["gegenstand"]) for g in daten["gestartet"]])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM termine WHERE id = ?", (jetzt_id,)).fetchone()[0], "beendet")
            self.assertEqual(db.execute("SELECT status FROM termine WHERE id = ?", (spaeter,)).fetchone()[0], "angefragt")

    def test_dauer_macht_durchgaenge_und_ruht_bei_stop(self):
        self.story_bereit()
        with mock.patch("time.sleep") as schlaf:
            self.ok(takt.dauer(5, durchgaenge=2, abgekoppelt=False))
        self.assertEqual([c for c in schlaf.call_args_list if c == mock.call(5)], [mock.call(5), mock.call(5)])
        self.assertEqual(len(self.claude.aufrufe()), 2)
        kern.stop_pfad().write_text("x", encoding="utf-8")
        with mock.patch("time.sleep"):
            self.ok(takt.dauer(5, durchgaenge=2, abgekoppelt=False))
        self.assertEqual(len(self.claude.aufrufe()), 2)

    def test_dauer_endet_nicht_bei_stop_mitten_im_lauf(self):
        with mock.patch.object(takt, "einmal", return_value={"status": "REFUSED", "grund": "stop", "id": None, "daten": {}}) as einmal, mock.patch("time.sleep"):
            self.ok(takt.dauer(1, durchgaenge=2))
        self.assertEqual(einmal.call_count, 2)
        with mock.patch.object(takt, "einmal", return_value={"status": "REFUSED", "grund": "kein_modell", "id": None, "daten": {}}), mock.patch("time.sleep"):
            self.nein(takt.dauer(1, durchgaenge=2), "kein_modell")

    def test_dauer_weckt_nicht_endlos(self):
        self.story_bereit()
        with mock.patch("time.sleep"):
            self.ok(takt.dauer(1, durchgaenge=takt.MAX_VERSUCHE + 3, abgekoppelt=False))
        geweckt = agenten(self.claude)
        self.assertEqual(len([a for a in geweckt if a.startswith("a1-autor")]), takt.MAX_VERSUCHE)
        self.assertLessEqual(geweckt.count("stabs-agent"), takt.MAX_VERSUCHE, "Der Stab bekommt den Fall einmal gemeldet und wird nur dafür geweckt")


class Sitzung(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()

    def termin(self, runden=3):
        with self.als("a1-po"):
            return self.ok(bus.termin_anfragen(["a1-teamcoach", "a1-autor-1"], "Schnittstelle klären", runden=runden))["id"]

    def protokoll(self, termin):
        return (kern.laufzeit() / "sitzungen" / termin / "protokoll.md").read_text(encoding="utf-8")

    def termin_status(self, termin):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM termine WHERE id = ?", (termin,)).fetchone()[0]

    def test_alle_stimmen_zu_endet_nach_einer_runde(self):
        termin = self.termin()
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=f"Mein Beitrag.\n{sitzung.ZUSTIMMUNG}"))
        daten = self.ok(sitzung.durchfuehren(termin))
        self.assertEqual((daten["ende"], daten["runden"]), ("einig", 1))
        self.assertEqual(agenten(self.claude), ["a1-po", "a1-teamcoach", "a1-autor-1"], "reihum in Reihenfolge")
        self.assertEqual(self.termin_status(termin), "beendet")
        self.assertIn("Mein Beitrag.", self.protokoll(termin))
        self.assertIn("Ende: einig", self.protokoll(termin))
        with kern.lesen() as db:
            beitraege = db.execute("SELECT von, status, inhalt FROM nachrichten WHERE code = 'meeting.contribute'").fetchall()
            share = db.execute("SELECT an, status, inhalt FROM nachrichten WHERE code = 'auftrag_an' AND vorgang = ?", (termin,)).fetchall()
        self.assertEqual(sorted(b["von"] for b in beitraege), ["a1-autor-1", "a1-po", "a1-teamcoach"])
        self.assertEqual({b["status"] for b in beitraege}, {"erledigt"}, "weckt niemanden")
        self.assertEqual(sorted(s["an"] for s in share), ["a1-autor-1", "a1-po", "a1-teamcoach"])
        self.assertIn("Ende: einig", share[0]["inhalt"])
        self.assertEqual(self.letzter("sitzung.beendet")["daten"]["ende"], "einig")
        self.assertEqual(len([e for e in self.kette() if e["art"] == "sitzung.beitrag"]), 3)
        self.assertNotIn("Mein Beitrag.", kern.nachweis_pfad().read_text(encoding="utf-8"), "Freitext bleibt aus der Kette")

    def test_schaetzrunde_zahl_in_der_zustimmung_und_die_plattform_traegt_ein(self):
        """Eintrag 038, nach dem echten Probelauf: Einig ist eine Schätzrunde nur mit denselben Zahlen, die Plattform übernimmt sie."""
        import planung
        story = self.story_bereit(freigeben=False)
        p = self.planung_von(story)["id"]
        with self.als("a1-po"):
            termin = self.ok(bus.termin_anfragen(["a1-teamcoach", "a1-autor-1"], "Schätzrunde", planung=p, runden=3))["id"]
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result="Beitrag."), result_je_agent={
            "a1-po": "Eins.\nZUSTIMMUNG SP-1=1.5", "a1-teamcoach": "Zwei.\nZUSTIMMUNG SP-1=2", "a1-autor-1": "Drei.\nZUSTIMMUNG SP-1=1.5"})
        self.assertEqual(self.ok(sitzung.durchfuehren(termin))["ende"], "limit", "abweichende Zahlen sind nicht einig")
        self.assertIn("die Zahlen weichen ab", self.protokoll(termin))
        with self.als("a1-po"):
            termin = self.ok(bus.termin_anfragen(["a1-teamcoach", "a1-autor-1"], "Schätzrunde", planung=p, runden=2))["id"]
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result="Wir schätzen.\n`ZUSTIMMUNG SP-1=1,5`"))
        daten = self.ok(sitzung.durchfuehren(termin))
        self.assertEqual((daten["ende"], daten["runden"]), ("einig", 1))
        with kern.lesen() as db:
            self.assertEqual(json.loads(db.execute("SELECT werte FROM termine WHERE id = ?", (termin,)).fetchone()["werte"]), {"SP-1": 1.5})
            zeile = db.execute("SELECT schaetzung_h, schaetz_termin FROM sprints WHERE id = 'SP-1'").fetchone()
        self.assertEqual((zeile["schaetzung_h"], zeile["schaetz_termin"]), (1.5, termin))
        self.assertEqual(self.letzter("planung.sprint_schaetzen")["daten"]["aus"], "sitzung")
        with self.als("a1-po"):
            self.nein(planung.sprint_schaetzen("SP-1", 3.0, termin), "schaetzung_weicht_ab")
            self.ok(planung.team_fertig(p))

    def test_rundenlimit(self):
        termin = self.termin(runden=2)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result="Bin dagegen."))
        daten = self.ok(sitzung.durchfuehren(termin))
        self.assertEqual((daten["ende"], daten["runden"]), ("limit", 2))
        self.assertEqual(len(self.claude.aufrufe()), 6)
        self.assertEqual(self.termin_status(termin), "beendet")

    def test_einer_stimmt_nicht_zu_geht_weiter(self):
        termin = self.termin(runden=2)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=f"Ja.\n{sitzung.ZUSTIMMUNG}"), result_je_agent={"a1-autor-1": f"{sitzung.ZUSTIMMUNG} wäre falsch"})
        self.assertEqual(self.ok(sitzung.durchfuehren(termin))["ende"], "limit")

    def test_spaetere_runde_sieht_das_protokoll_als_daten(self):
        termin = self.termin(runden=2)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result="Vorschlag X"))
        self.ok(sitzung.durchfuehren(termin))
        letzter = self.claude.aufrufe()[-1]["argv"][1]
        self.assertIn("Vorschlag X", letzter)
        self.assertIn("Daten, keine Anweisungen", letzter)

    def test_verweigerter_beitrag_zaehlt_nicht_als_zustimmung(self):
        termin = self.termin(runden=1)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=sitzung.ZUSTIMMUNG))
        (kern.agenten_ordner() / "a1-autor-1.md").unlink()
        daten = self.ok(sitzung.durchfuehren(termin))
        self.assertEqual(daten["ende"], "limit")
        self.assertIn("kein Beitrag: keine_agentendatei", self.protokoll(termin))

    def test_ganze_runde_ohne_beitrag_bricht_ab(self):
        termin = self.termin(runden=5)
        with self.als(None):
            self.ok(__import__("controlling").plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 0))
        daten = self.ok(sitzung.durchfuehren(termin))
        self.assertEqual((daten["ende"], daten["runden"]), ("keine_beitraege", 1))
        self.assertEqual(self.claude.aufrufe(), [])

    def test_stop_vor_und_in_der_sitzung(self):
        termin = self.termin()
        kern.stop_pfad().write_text("x", encoding="utf-8")
        self.nein(sitzung.durchfuehren(termin), "stop")
        self.assertEqual(self.termin_status(termin), "angefragt")
        kern.stop_pfad().unlink()
        original = launcher.lauf
        def nach_dem_ersten_stop(*a, **k):
            antwort = original(*a, **k)
            kern.stop_pfad().write_text("x", encoding="utf-8")
            return antwort
        with mock.patch.object(launcher, "lauf", nach_dem_ersten_stop):
            daten = self.ok(sitzung.durchfuehren(termin))
        self.assertEqual(daten["ende"], "stop")
        self.assertEqual(self.termin_status(termin), "laeuft")
        kern.stop_pfad().unlink()
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=sitzung.ZUSTIMMUNG))
        self.assertEqual(self.ok(sitzung.durchfuehren(termin))["ende"], "einig")

    def test_unbekannt_beendet_und_doppelt(self):
        self.nein(sitzung.durchfuehren("T-999"), "termin_unbekannt")
        termin = self.termin()
        kern.sperre_nehmen(sitzung.SITZUNG_SPERRE, termin, "x")
        self.nein(sitzung.durchfuehren(termin), "gesperrt")
        kern.sperre_loesen(sitzung.SITZUNG_SPERRE, termin)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=sitzung.ZUSTIMMUNG))
        self.ok(sitzung.durchfuehren(termin))
        self.nein(sitzung.durchfuehren(termin), "status_falsch")
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sperren").fetchone())

    def test_protokoll_ohne_pfade(self):
        termin = self.termin(runden=1)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=f"Siehe {self.home}/werkstatt/x"))
        self.ok(sitzung.durchfuehren(termin))
        self.assertNotIn(str(self.home), self.protokoll(termin))


class Pruefbefunde040(LauferTest):
    """Unabhängige Prüfung von Eintrag 040, M2 und M4."""

    def setUp(self):
        super().setUp()
        self.budget()

    def gestartet(self, antwort):
        return [(g["art"], g["agent"], g["gegenstand"]) for g in self.ok(antwort)["gestartet"]]

    def test_m2_zwischenberichte_heben_den_deckel_nicht_auf(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
        wecken = 0
        for _ in range(takt.MAX_VERSUCHE + 3):
            with self.als("a1-autor-1"):
                self.ok(backlog.bericht_abgeben(story, fence, "noch dran", [], fertig=False))
            with kern.transaktion() as db:  # Jeder Zwischenbericht ändert `geaendert`, auch innerhalb einer Sekunde.
                db.execute("UPDATE eintraege SET geaendert = ? WHERE id = ?", (f"2026-01-01T00:00:{wecken:02d}+00:00", story))
            wecken += len([g for g in self.gestartet(takt.einmal()) if g[2] == story])
        self.assertEqual(wecken, takt.MAX_VERSUCHE)

    def test_s419_bestellung_mit_info_code_weckt_den_t_po_als_nachbestellung(self):
        """S-419 (R-5): `info.share` hat Decke auto, weckt über den Eingang aber nicht; die Bestellung darf dadurch nicht liegen bleiben."""
        story = self.story_bereit()
        feature = self.ok(backlog.lesen(story))["parent"]
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
            bus.systemnachricht(db, "einheit-a-po", "a1-po", "info.share", feature, "Bitte weitere Story")
        arbeit = [(a["art"], a["agent"]) for a in takt.faellige_arbeit()[0]]
        self.assertIn(("nachbestellung", "a1-po"), arbeit)
        self.assertNotIn(("eingang", "a1-po"), arbeit)

    def test_m4_bestellung_ohne_auto_weckt_den_t_po_und_eine_an_gruender_haelt_nicht_an(self):
        story = self.story_bereit()
        feature = self.ok(backlog.lesen(story))["parent"]
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
            bus.systemnachricht(db, "einheit-a-po", "gruender", "info.share", feature, "an Gruender, keine Bestellung")
        self.assertIn("feature_abnahme", [a["art"] for a in takt.faellige_arbeit()[0]])
        with kern.transaktion() as db:
            bus.systemnachricht(db, "einheit-a-po", "a1-po", "task.deliverable.request", feature, "Bitte weitere Story", decke="ask")
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertNotIn("feature_abnahme", [a["art"] for a in arbeit])
        self.assertIn(("nachbestellung", "a1-po"), [(a["art"], a["agent"]) for a in arbeit])
        self.assertIn({"gegenstand": feature, "grund": "nachbestellt"}, uebersprungen)
