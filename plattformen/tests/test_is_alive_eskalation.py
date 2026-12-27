"""S-405 (N-4 Teil Is-alive; A-k20): Eskalation bei Steht, Pflicht zum Is-alive-Eintrag und der Wächter über den Herzschlag.
Echte Zeilen in der Datenbank und in der Nachweiskette. Die Zeit zwischen zwei Prüfungen entsteht, indem die Marke zurückdatiert wird.
S-644: T-67 und T-68 auf Stub-Ebene (Testkatalog: plattformen/TESTKATALOG.md)."""
import json
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest

import test_merge_queue_menschwarten as mq_test  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
import is_alive
import is_alive_waechter
import is_alive_wecken
import kern
import launcher
import rahmen
import takt


def vor(minuten):
    return (kern.jetzt() - timedelta(minutes=minuten)).isoformat(timespec="seconds")


class Grundlage(FirmaTest):
    def story(self, status="in_arbeit", kennung="S-1", claim="a1-autor-1", alt=60):
        with kern.transaktion() as db:
            db.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, team, claim_agent, ersteller, erstellt, geaendert) "
                       "VALUES (?, 'story', 'f', 'w', 'z', 'k', 'q', ?, 'A1', ?, 'a1-po', ?, ?)", (kennung, status, claim, vor(alt), vor(alt)))

    def reagieren(self, start=(), uebersprungen=(), arbeit=None, **rest):
        return is_alive_wecken.reagieren(kern.modell(), takt._naechster_akteur, list(start), list(uebersprungen),
                                         list(start if arbeit is None else arbeit), **rest)

    def nachrichten(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT von, an, code, decke, vorgang, status FROM nachrichten ORDER BY rowid")]

    def eskalationen(self):
        return [n for n in self.nachrichten() if n["code"] == "escalation.raise"]

    def eintraege(self):
        return [e["daten"] for e in self.kette() if e["art"] == "isalive.eintrag"]

    def abstand_vergeht(self, minuten=11, kennung="S-1"):
        schluessel = is_alive_wecken.STEHT + kennung
        with kern.transaktion() as db:
            marke = json.loads(db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone()["zustand"])
            marke["letzte"] = vor(minuten)
            db.execute("UPDATE takt_versuche SET zustand = ? WHERE schluessel = ?", (json.dumps(marke), schluessel))


class Zurueckgestellt(Grundlage):
    """S-1318 (OPL-331): Ein offenes `defer` an der Story ist ein Wartegrund. Kriterium k1 (a), (c), (d)."""

    def zurueckstellen(self):
        rahmen.festlegen("mensch:gruender")
        return self.ok(rahmen.verb("defer", "S-1", "warten", kette="K-1", bedingung=kern.in_minuten(2880)))["id"]

    def verb_status(self, verb):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM verben WHERE id = ?", (verb,)).fetchone()["status"]

    def eskaliert_wie_bisher(self):
        """Am Ende des defer weckt die Plattform am Fakt, die zweite negative Prüfung eskaliert."""
        self.assertIn({"story": "S-1", "reaktion": "geweckt", "fakt": "zurueckgestellt"}, self.reagieren())
        self.assertEqual(self.eskalationen(), [])
        self.abstand_vergeht()
        self.assertIn({"story": "S-1", "reaktion": "eskaliert", "ziel": "T-PO"}, self.reagieren())
        self.assertEqual(len(self.eskalationen()), 1)

    def test_offenes_defer_eskaliert_nicht(self):
        self.story()
        self.reagieren()  # eine negative Prüfung vor dem defer: die nächste eskalierte
        self.abstand_vergeht()
        self.zurueckstellen()
        for _ in range(3):
            self.assertEqual(self.reagieren(), [])
        self.assertEqual(self.eskalationen(), [])
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (is_alive_wecken.STEHT + "S-1",)).fetchone())

    def test_abgelaufenes_defer_eskaliert_wie_bisher(self):
        self.story()
        verb = self.zurueckstellen()
        self.assertEqual(self.reagieren(), [])
        with kern.transaktion() as db:  # der Zeitpunkt ist erreicht; `verb` nimmt keinen vergangenen an
            db.execute("UPDATE verben SET daten = ? WHERE id = ?", (json.dumps({"bedingung": vor(1)}), verb))
        self.assertEqual(self.reagieren(), [], "erreicht, aber vom Takt noch nicht geschlossen: es gilt weiter, wie im Takt")
        self.assertEqual(takt._verben_abschliessen(kern.modell()), [verb])
        self.assertEqual(self.verb_status(verb), "geschlossen")
        self.eskaliert_wie_bisher()

    def test_zurueckgenommenes_defer_eskaliert_wie_bisher(self):
        self.story()
        verb = self.zurueckstellen()
        self.assertEqual(self.reagieren(), [])
        self.lauf_buchen("sauber", ende="2099-01-01T00:00:00+00:00")
        self.ok(rahmen.verb("resolve.evidence", verb, "zurückgenommen", nachweis_lauf="sauber"))
        self.assertEqual(self.verb_status(verb), "geschlossen")
        self.eskaliert_wie_bisher()


class Eskalation(Grundlage):
    def test_nach_zwei_negativen_pruefungen_eskaliert_die_plattform_an_die_erste_stufe(self):
        """Erwartung geändert mit S-458 k1 (a): erste Stufe ist der T-PO statt des Stabs."""
        self.story()
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "geweckt", "anlass": "steht"}])
        self.assertEqual(self.eskalationen(), [])
        self.abstand_vergeht()
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "eskaliert", "ziel": "T-PO"}])
        self.assertEqual(self.eskalationen(), [{"von": "plattform", "an": "a1-po", "code": "escalation.raise", "decke": "ask",
                                                "vorgang": "S-1", "status": "offen"}])

    def test_negativ_zweite_pruefung_vor_dem_pruefabstand_zaehlt_nicht(self):
        self.story()
        self.reagieren()
        self.assertEqual(self.reagieren(), [])
        self.abstand_vergeht(minuten=9)
        self.assertEqual(self.reagieren(), [])
        self.assertEqual(self.eskalationen(), [])
        self.assertEqual([e["pruefung"] for e in self.eintraege()], [1])

    def test_jede_gezaehlte_pruefung_hat_einen_is_alive_eintrag(self):
        self.story()
        self.reagieren()
        self.abstand_vergeht()
        self.reagieren()
        erster, zweiter = self.eintraege()
        self.assertEqual((erster["story"], erster["pruefung"], erster["zustand"], erster["reaktion"]), ("S-1", 1, "steht", "geweckt"))
        self.assertEqual((zweiter["pruefung"], zweiter["reaktion"], zweiter["ziel"]), (2, "eskaliert", "T-PO"))  # S-458 k1 (a), vorher der Stab
        self.assertTrue(zweiter["nachricht"].startswith("N-"))
        self.assertEqual(zweiter["erwartet"], {"ereignis": "bericht_abgeben", "akteur": "T-UT"})

    def test_negativ_ohne_eintrag_keine_nachricht(self):
        self.story()
        self.reagieren()
        self.abstand_vergeht()
        vorher = self.nachrichten()
        original = kern.nachweis

        def ohne_eintrag(art, *argumente, **rest):
            if art == is_alive_wecken.EINTRAG:
                raise RuntimeError("Eintrag scheitert")
            return original(art, *argumente, **rest)

        with mock.patch.object(kern, "nachweis", ohne_eintrag), self.assertRaises(RuntimeError):
            self.reagieren()
        self.assertEqual(self.nachrichten(), vorher, "Marke, Nachricht und Eintrag gelten nur zusammen")

    def test_eskaliert_einmal_je_status_und_runde(self):
        self.story()
        for _ in range(2):
            self.reagieren()
            self.abstand_vergeht()
        self.assertEqual(self.reagieren(), [])
        self.assertEqual(len(self.eskalationen()), 1)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET runde = runde + 1 WHERE id = 'S-1'")
        self.reagieren()
        self.assertEqual(len(self.eskalationen()), 1, "im neuen Stand zählt die Folge von vorn")
        self.abstand_vergeht()
        self.reagieren()
        self.assertEqual(len(self.eskalationen()), 2)

    def test_geaenderte_datenzeile_aendert_das_ziel_ohne_codeaenderung(self):
        daten = is_alive.laden()
        daten["eskalation"] = [{"ziel": "a1-po", "code": "escalation.raise"}]
        datei = Path(self.home) / "is_alive_geaendert.json"
        datei.write_text(json.dumps(daten), encoding="utf-8")
        self.story()
        with mock.patch.object(is_alive, "DATEI", datei):
            self.reagieren()
            self.abstand_vergeht()
            self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "eskaliert", "ziel": "a1-po"}])
        self.assertEqual([n["an"] for n in self.eskalationen()], ["a1-po"])

    def test_die_datenzeilen_sind_die_stufen_t_po_e_po_stab(self):
        """Erwartung geändert mit S-458 k1 (a): Die eine Zeile aus Etappe 1 (Ziel Stab) ist durch drei Stufen ersetzt. Die Fristen prüft test_staffel."""
        self.assertEqual([(z["ziel"], z["code"]) for z in is_alive.laden()["eskalation"]],
                         [("T-PO", "escalation.raise"), ("E-PO", "escalation.raise"), ("Stab", "escalation.raise")])

    def test_negativ_ohne_datenzeile_wird_verweigert_statt_geschwiegen(self):
        self.story()
        daten = is_alive.laden()
        daten["eskalation"] = []
        self.reagieren(daten=daten)
        self.abstand_vergeht()
        with self.assertRaises(kern.Verweigert):
            self.reagieren(daten=daten)

    def test_zurueckgehaltene_story_wird_nicht_geweckt_aber_eskaliert(self):
        self.story()
        zurueck = [{"gegenstand": "S-1", "grund": "einwand_offen"}]
        self.assertEqual(self.reagieren(uebersprungen=zurueck), [])
        self.assertEqual(self.nachrichten(), [])
        self.abstand_vergeht()
        self.assertEqual([r["reaktion"] for r in self.reagieren(uebersprungen=zurueck)], ["eskaliert"])
        self.assertEqual([e["reaktion"] for e in self.eintraege()], ["nicht_geweckt", "eskaliert"])

    def test_negativ_frische_uebergabe_ist_keine_negative_pruefung(self):
        self.story(alt=2)
        self.assertEqual(self.reagieren(), [])
        self.assertEqual(self.eintraege(), [])

    def test_negativ_warten_auf_einen_fakt_beginnt_die_folge_neu(self):
        self.story()
        self.reagieren()
        with kern.transaktion() as db:
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                       "VALUES ('AS-1', 'werkzeug', 'S-1', 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'a1-po', ?)", (vor(1),))
        self.assertEqual(self.reagieren(), [])
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (is_alive_wecken.STEHT + "S-1",)).fetchone())
        self.assertEqual(self.eskalationen(), [])

    def test_negativ_angehalten_zaehlt_keine_pruefung(self):
        self.story()
        self.assertEqual(self.reagieren(angehalten=True), [])
        self.assertEqual((self.eintraege(), self.nachrichten()), ([], []))


class MitLauf(Grundlage):
    """Eingebaute Lage mit einem Lauf wie beim Launcher: echter Kindprozess in eigener Gruppe, `prozess.json` und Sperre auf die Story. Kein Modelllauf."""

    def prozess(self):
        kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True)
        self.addCleanup(kind.wait)
        self.addCleanup(kind.kill)
        return kind

    def lauf(self, kind, launcher_pid, seit, run="run-1", agent="a1-autor-1"):
        eintrag = {"run": run, "agent": agent, "story": "S-1", "start": vor(seit), "launcher_pid": launcher_pid, "kind_pid": kind.pid}
        for wer in ("launcher", "kind"):
            eintrag[f"{wer}_start"], eintrag[f"{wer}_start_genau"] = launcher.startzeit(eintrag[f"{wer}_pid"])
        kern.json_schreiben(kern.laufzeit() / "laeufe" / run / "prozess.json", eintrag)
        self.assertTrue(kern.sperre_nehmen(agent, "S-1", run))

    def ende_wie_launcher(self, kind, run="run-1", agent="a1-autor-1"):
        """Wie `launcher.lauf` am Ende: Der Prozess ist weg, `prozess.json` entfernt, die Sperre gelöst."""
        kind.kill()
        kind.wait(timeout=10)
        (kern.laufzeit() / "laeufe" / run / "prozess.json").unlink()
        kern.sperre_loesen(agent, "S-1")

    def befund(self):
        with kern.lesen() as db:
            return is_alive.pruefen(db, db.execute("SELECT * FROM eintraege WHERE id = 'S-1'").fetchone())

    def empfaenger(self):
        return [(n["an"], n["code"]) for n in self.nachrichten()]


class T67StoryOhneCommitUndHerzschlag(MitLauf):
    """T-67 (A-k20), Stub-Ebene: Story 10 min ohne Commit und Herzschlag. Herzschlag der Story ist hier die Bewegung ihres Laufs (Signale `lebt` und
    `bewegt`), nicht der Herzschlag von Is-alive, den der Wächter prüft. Erwartung wie im TESTKATALOG: geweckt wird der T-UT, eskaliert wird an das Ziel
    der Datenzeile. Geändert mit S-458 k1 (a): Die erste Datenzeile ist jetzt der T-PO; vor der Eskalation bekommt er weiterhin keine Meldung."""

    def po(self):
        return kern.modell()["teams"]["A1"]["po_agent"]

    def test_t67_ohne_lauf_weckt_den_t_ut_und_eskaliert_an_das_ziel_der_datenzeile(self):
        ziel = is_alive.laden()["eskalation"][0]
        self.story(alt=11)
        befund = self.befund()
        self.assertEqual((befund["zustand"], befund["lebt"], befund["bewegt"], befund["begruendung"]), ("steht", False, False, None))
        self.assertEqual(befund["erwartet"], {"ereignis": "bericht_abgeben", "akteur": "T-UT"})
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "geweckt", "anlass": "steht"}])
        self.assertEqual(self.empfaenger(), [("a1-autor-1", "auftrag_an")], "vor der Eskalation keine Meldung an den T-PO")
        self.abstand_vergeht()
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "eskaliert", "ziel": ziel["ziel"]}])
        self.assertEqual(self.empfaenger(), [("a1-autor-1", "auftrag_an"), (self.po(), ziel["code"])])

    def test_t67_stummer_lauf_wird_beendet_dann_t_ut_geweckt_und_eskaliert(self):
        ziel = is_alive.laden()["eskalation"][0]
        self.story(alt=11)
        kind = self.prozess()
        self.lauf(kind, os.getpid(), seit=11)
        self.assertEqual(self.befund()["zustand"], "haengt")
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "beendet", "laeufe": ["run-1"]}])
        self.assertLess(kind.wait(timeout=10), 0, "durch ein Signal beendet")
        self.assertEqual(self.nachrichten(), [])
        self.ende_wie_launcher(kind)
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "neu_gestartet", "laeufe": ["run-1"]}])
        self.assertEqual(self.empfaenger(), [("a1-autor-1", "auftrag_an")])
        self.abstand_vergeht()
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "eskaliert", "ziel": ziel["ziel"]}])
        self.assertEqual(self.empfaenger(), [("a1-autor-1", "auftrag_an"), (self.po(), ziel["code"])])

    def test_t67_negativ_vor_ablauf_der_10_minuten_keine_meldung(self):
        self.story(alt=9)
        self.assertEqual(self.befund()["zustand"], "wartet")
        self.assertEqual(self.reagieren(), [])
        kind = self.prozess()
        self.lauf(kind, os.getpid(), seit=9)
        self.assertEqual(self.befund()["zustand"], "laeuft")
        self.assertEqual(self.reagieren(), [])
        self.assertIsNone(kind.poll())
        self.assertEqual((self.nachrichten(), self.eintraege()), ([], []))


class T68LaufEndetOhneBerichtUndRueckgabe(MitLauf):
    """T-68 (A-k20), Stub-Ebene: Ein Lauf endet ohne Bericht und ohne Rückgabe. Status, Claim und Runde bleiben stehen, auch ein noch gültiger Claim
    ist kein Lebenszeichen."""

    def story_mit_gueltigem_claim(self):
        self.story()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET claim_ablauf = ? WHERE id = 'S-1'", (kern.in_minuten(60),))

    def stand(self):
        with kern.lesen() as db:
            zeile = db.execute("SELECT status, claim_agent, bericht_fertig, runde FROM eintraege WHERE id = 'S-1'").fetchone()
            berichte = db.execute("SELECT COUNT(*) FROM berichte WHERE eintrag = 'S-1'").fetchone()[0]
        return tuple(zeile), berichte

    def stillstand_erkannt(self, vorher):
        befund = self.befund()
        self.assertEqual((befund["zustand"], befund["lebt"], befund["begruendung"]), ("steht", False, None))
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "geweckt", "anlass": "steht"}])
        self.abstand_vergeht()
        ziel = is_alive.laden()["eskalation"][0]
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "eskaliert", "ziel": ziel["ziel"]}])
        self.assertEqual(self.empfaenger(), [("a1-autor-1", "auftrag_an"), ("a1-po", ziel["code"])])  # S-458 k1 (a): die Rolle T-PO, am Team aufgelöst
        self.assertEqual([(e["pruefung"], e["zustand"], e["reaktion"]) for e in self.eintraege()], [(1, "steht", "geweckt"), (2, "steht", "eskaliert")])
        self.assertEqual(self.stand(), vorher, "kein Bericht, keine Rückgabe")

    def test_t68_ende_des_laufs_ohne_bericht_und_rueckgabe_wird_als_stillstand_erkannt(self):
        self.story_mit_gueltigem_claim()
        kind = self.prozess()
        self.lauf(kind, os.getpid(), seit=1)
        vorher = self.stand()
        self.assertEqual(vorher, (("in_arbeit", "a1-autor-1", 0, 1), 0))
        self.assertEqual(self.befund()["zustand"], "laeuft")
        self.assertEqual(self.reagieren(), [])
        self.ende_wie_launcher(kind)
        self.stillstand_erkannt(vorher)

    def test_t68_abgerissener_lauf_mit_liegengebliebener_prozessdatei_und_sperre(self):
        """Kind und Launcher sind tot, `prozess.json` und Sperre blieben liegen: Das zählt weder als Leben noch als Plattformarbeit."""
        self.story_mit_gueltigem_claim()
        kind, starter = self.prozess(), self.prozess()
        self.lauf(kind, starter.pid, seit=1)
        vorher = self.stand()
        self.assertEqual(self.befund()["zustand"], "laeuft")
        for tot in (kind, starter):
            tot.kill()
            tot.wait(timeout=10)
        self.assertTrue((kern.laufzeit() / "laeufe" / "run-1" / "prozess.json").exists())
        self.stillstand_erkannt(vorher)


class Waechter(Grundlage):
    def herzschlag(self, alt):
        kern.json_schreiben(is_alive_waechter.herzschlag_datei(), {"herzschlag": vor(alt)})

    def pruefen(self):
        return self.ok(is_alive_waechter.pruefen())

    def test_alter_herzschlag_wird_gemeldet_einmal(self):
        self.herzschlag(20)
        ergebnis = self.pruefen()
        self.assertEqual((ergebnis["stand"], ergebnis["gemeldet"], ergebnis["an"]), ("veraltet", True, "gruender"))
        self.assertEqual(self.nachrichten(), [{"von": "plattform", "an": "gruender", "code": "escalation.raise", "decke": "ask",
                                               "vorgang": "is-alive-waechter", "status": "offen"}])
        self.assertFalse(self.pruefen()["gemeldet"])
        self.assertEqual(len(self.nachrichten()), 1)
        self.assertEqual(len([e for e in self.kette() if e["art"] == "isalive.waechter_meldung"]), 1)

    def test_negativ_frischer_herzschlag_wird_nicht_gemeldet(self):
        self.herzschlag(14)
        self.assertEqual(self.pruefen()["stand"], "frisch")
        self.assertEqual(self.nachrichten(), [])

    def test_fehlender_herzschlag_wird_gemeldet(self):
        self.assertTrue(self.pruefen()["gemeldet"])

    def test_nach_frischem_herzschlag_meldet_er_den_naechsten_ausfall(self):
        self.herzschlag(20)
        self.pruefen()
        self.herzschlag(0)
        self.pruefen()
        self.herzschlag(25)
        self.assertTrue(self.pruefen()["gemeldet"])
        self.assertEqual(len(self.nachrichten()), 2)

    def test_schwelle_steht_als_daten(self):
        self.herzschlag(20)
        daten = is_alive.laden()
        daten["schwellen"]["herzschlag_max_min"] = 30
        self.assertEqual(self.ok(is_alive_waechter.pruefen(daten))["stand"], "frisch")

    def test_negativ_waehrend_stop_keine_meldung(self):
        self.herzschlag(20)
        with mock.patch.object(kern, "stop_aktiv", return_value=True):
            self.assertEqual(self.pruefen()["stand"], "stop")
        self.assertEqual(self.nachrichten(), [])

    def test_is_alive_schreibt_den_herzschlag_nur_nach_vollstaendigem_durchgang(self):
        self.story()
        with mock.patch.object(is_alive, "pruefen", side_effect=RuntimeError("Abbruch")), self.assertRaises(RuntimeError):
            self.reagieren()
        self.assertEqual(is_alive_waechter.herzschlag_lesen(), "")
        self.reagieren()
        self.assertEqual(self.pruefen()["stand"], "frisch")

    def test_der_takt_raeumt_die_marke_des_waechters_nicht(self):
        self.herzschlag(20)
        self.pruefen()
        takt._alte_versuche_entfernen([])
        self.assertFalse(self.pruefen()["gemeldet"])

    def test_der_takt_ruft_den_waechter_nicht(self):
        """S-684: Verhalten statt Quelltext. Ein echter Durchgang des Takts bei veraltetem Herzschlag ruft den Wächter nie; er läuft in eigenem Prozess."""
        self.story()
        with kern.transaktion() as db:  # der Takt liest den Ablauf jedes Claims
            db.execute("UPDATE eintraege SET claim_ablauf = ? WHERE id = 'S-1'", (kern.in_minuten(60),))
        self.herzschlag(20)
        veraltet = is_alive_waechter.herzschlag_lesen()
        def starten(eintrag):  # kein Modell-Lauf in diesem Test
            return {"art": eintrag["art"], "agent": eintrag.get("agent", ""), "gegenstand": eintrag.get("gegenstand", ""), "status": "DECIDED", "grund": None, "run": "L-x",
                    "is_error": False, "ursache": ""}

        with mock.patch.object(is_alive_waechter, "pruefen") as waechter, mock.patch.object(takt, "_starten", side_effect=starten):
            self.ok(takt.einmal())
        self.assertNotEqual(is_alive_waechter.herzschlag_lesen(), veraltet, "der Durchgang lief bis zum Is-alive-Schritt und schrieb den Herzschlag neu")
        waechter.assert_not_called()

    def test_s684_befund_1_der_takt_ruft_den_waechter_auch_nicht_ueber_eine_direkte_bindung(self):
        """S-684 Nachbesserung, Befund 1 (Teil k1 b): Der Ersatz für die Quelltextsuche erkannte nur Aufrufe über das Modulattribut
        `is_alive_waechter.pruefen`. Bände der Takt den Wächter direkt (`from is_alive_waechter import pruefen`), liefe der Aufruf an der Attrappe vorbei.
        Gemessen wird deshalb im Rumpf des Wächters (`_alter_min` aus den Modul-Globals, jeder Aufruf von `pruefen` geht dort durch), unabhängig davon,
        über welchen Namen er gerufen wird. Die Gegenprobe zeigt die Trennschärfe: Eine direkte Bindung trifft die Attrappe am Modulattribut nicht,
        wohl aber diese Messung."""
        self.story()
        with kern.transaktion() as db:  # der Takt liest den Ablauf jedes Claims
            db.execute("UPDATE eintraege SET claim_ablauf = ? WHERE id = 'S-1'", (kern.in_minuten(60),))
        self.herzschlag(20)
        veraltet = is_alive_waechter.herzschlag_lesen()
        direkt = is_alive_waechter.pruefen  # so sähe eine Bindung per `from is_alive_waechter import pruefen` aus

        def starten(eintrag):  # kein Modell-Lauf in diesem Test
            return {"art": eintrag["art"], "agent": eintrag.get("agent", ""), "gegenstand": eintrag.get("gegenstand", ""), "status": "DECIDED", "grund": None, "run": "L-x",
                    "is_error": False, "ursache": ""}

        with mock.patch.object(is_alive_waechter, "_alter_min", wraps=is_alive_waechter._alter_min) as rumpf, \
                mock.patch.object(is_alive_waechter, "pruefen") as attrappe, mock.patch.object(takt, "_starten", side_effect=starten):
            self.ok(takt.einmal())
            self.assertNotEqual(is_alive_waechter.herzschlag_lesen(), veraltet, "der Durchgang lief bis zum Is-alive-Schritt")
            rumpf.assert_not_called()
            self.assertEqual([e for e in self.kette() if e["art"] == "isalive.waechter_meldung"], [])
            # Gegenprobe: ein Aufruf über die direkte Bindung
            direkt()
            attrappe.assert_not_called()
            self.assertEqual(rumpf.call_count, 1, "die Messung im Rumpf erkennt auch den direkt gebundenen Aufruf")

    def test_plist_vorlage_startet_den_waechter_neben_dem_takt(self):
        import plistlib
        datei = Path(takt.__file__).resolve().parents[1] / "bootstrap" / "vorlagen" / "de.coaseai.firma.waechter.plist"
        text = datei.read_text(encoding="utf-8")
        for fremd in ("/Users/", "/private/", "/home/"):
            self.assertNotIn(fremd, text)
        plist = plistlib.loads(text.replace("{{FIRMA}}", "/F").replace("{{HOME}}", "/H").encode("utf-8"))
        self.assertEqual((plist["Label"], plist["ProgramArguments"], plist["StartInterval"]), ("de.coaseai.firma.waechter", ["/F/firma", "waechter"], 300))


class HauptzweigWarten(mq_test.MenschWartenTest):
    """S-1337 (ADR 145): a hält den Hauptzweig, b ist berichtet und wartet darauf."""

    def durchgaenge(self, halter=None):
        """Zwei Durchgänge im Prüfabstand, nach allen Fristen der Begründungen (höchstens 60 min) und vor dem Ende der Reservierung. Mit `halter` bewegt er
        sich vor jedem Durchgang."""
        for sekunden in (2 * 3600, 11 * 60):
            self.spaeter(sekunden)
            if halter:
                self.sql("UPDATE eintraege SET geaendert = ? WHERE id = ?", kern.jetzt_iso(), halter)
            is_alive_wecken.reagieren(kern.modell(), takt._naechster_akteur, [], [], [])

    def gemeldet(self, story):
        eintraege = [e["daten"] for e in self.kette() if e["art"] == is_alive_wecken.EINTRAG and e["daten"]["story"] == story]
        with kern.lesen() as db:
            anzahl = db.execute("SELECT COUNT(*) FROM nachrichten WHERE vorgang = ? AND code = 'escalation.raise'", (story,)).fetchone()[0]
        return eintraege, anzahl

    def befund(self, story):
        with kern.lesen() as db:
            return is_alive.pruefen(db, self.eintrag(story))

    def test_s1337_a_warten_ist_kein_stillstand_und_nennt_den_halter(self):
        a, b, _, _ = self.beide_berichtet()
        self.durchgaenge(halter=a)
        self.assertEqual(self.gemeldet(b), ([], 0), "weder Prüfung noch Eskalation, auch nicht gegen die Frist umsetzung")
        befund = self.befund(b)
        self.assertEqual((befund["zustand"], befund["begruendung"]["grund"], befund["begruendung"]["auf"]), ("wartet", "hauptzweig_reserviert", a))

    def test_s1337_b_haengender_halter_alarm_bleibt(self):
        a, b, _, _ = self.beide_berichtet()
        self.durchgaenge()
        self.assertEqual(self.befund(a)["zustand"], "steht", "Gegenprobe: der Halter hängt selbst")
        eintraege, anzahl = self.gemeldet(b)
        self.assertEqual((eintraege[-1]["reaktion"], anzahl), ("eskaliert", 1))
        self.assertEqual(eintraege[-1]["hauptzweig_reserviert"][0]["story"], a)

    def test_s1337_b_abgelaufene_reservierung_alarm_bleibt(self):
        a, b, _, _ = self.beide_berichtet()
        self.sql("UPDATE merge_reservierungen SET bis = ? WHERE story = ?", kern.jetzt_iso(), a)
        self.durchgaenge(halter=a)
        self.assertEqual(self.gemeldet(b)[1], 1)

    def test_s1337_b_halter_im_kreis_traegt_nicht(self):
        a, b, _, _ = self.beide_berichtet()
        with kern.lesen() as db:
            argumente = (db, self.eintrag(b), kern.modell(), kern.jetzt(), is_alive.laden(), {}, {}, [])
            self.assertTrue(is_alive._halter_traegt(*argumente, frozenset()), "Gegenprobe: a trägt")
            self.assertFalse(is_alive._halter_traegt(*argumente, frozenset({a})))
