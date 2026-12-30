"""Z-40 k9, Retro-Kaskade (S-607 bis S-611, S-613). Die Karten nennen diese eine Datei für alle Stories."""
import hashlib
import importlib
import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import falsches_claude
from hilfe import PLATTFORMEN_ORDNER, kleines_modell, schreibe_json
from test_launcher import LauferTest

import abschlusscode
import backlog
import belege
import bus
import controlling
import dauerauftrag
import firmenwissen
import kern
import launcher
import planung
import plattformschalter
import profile
import retro
import retro_kaskade
import sitzung
import takt
import ziel_ausgang

TEXT = dict(was="Ziel", fuer_wen="Kunden", wozu="Nutzen", konsequenz="kein Umsatz", qualitaet="hoch")


class KaskadeTest(LauferTest):
    def zeile(self, sql, *werte):
        with kern.lesen() as db:
            z = db.execute(sql, werte).fetchone()
        return dict(z) if z else None

    def nachweise(self, art):
        return [e for e in self.kette() if e["art"] == art and e["ergebnis"] == "DECIDED"]


class Abschlusscode(KaskadeTest):
    def code(self, ziel):
        with kern.lesen() as db:
            eintrag = abschlusscode.lesen(db, ziel)
        return eintrag["code"] if eintrag else None

    def test_abschlusscode(self):
        """Jedes Ende eines Ziels trägt genau den Code aus Verb und Muss-Stand, in Tabelle, Kette und `lesen`."""
        daten = self.zwei_ziele_abgeschlossen()
        self.assertEqual(self.code(daten["za"]), "abgenommen.erfuellt")
        self.assertIsNone(self.code(daten["zb"]), "nicht am Ende")
        self.assertEqual([e["daten"] for e in self.nachweise("abschlusscode.setzen")], [{"id": daten["za"], "abschlusscode": "abgenommen.erfuellt"}])
        self.assertEqual(self.nachweise("abschlusscode.setzen")[0]["agent"], "mensch:gruender")
        with self.als("stabs-agent"):
            self.assertEqual(self.ok(backlog.lesen(daten["za"]))["abschlusscode"]["code"], "abgenommen.erfuellt")
            self.assertIsNone(self.ok(backlog.lesen(daten["zb"]))["abschlusscode"])
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", daten["zb"], "Muss nicht erreicht"))
        self.assertEqual(self.code(daten["zb"]), "verworfen.muss_verfehlt", "offen nach Planung mit offenem Muss")

    def test_abschlusscode_trotz(self):
        daten = self.zwei_ziele_abgeschlossen()
        with self.als(None):
            self.nein(backlog.ziel_abnehmen_mensch("gruender", daten["zb"]), "muss_nicht_erfuellt")
            self.assertIsNone(self.code(daten["zb"]), "eine Weigerung setzt keinen Code")
            self.ok(backlog.ziel_abnehmen_mensch("gruender", daten["zb"], trotz=True, grund="bewusst"))
        self.assertEqual(self.code(daten["zb"]), "abgenommen.trotz")

    def test_abschlusscode_verworfen_ohne_planung_und_aus_entwurf(self):
        bereit = self.ziel_bereit()
        with self.als("stabs-agent"):
            entwurf = self.ok(backlog.eintrag_anlegen("ziel", **TEXT))["id"]
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", bereit, "überholt"))
            self.ok(backlog.verwerfen_mensch("gruender", entwurf, "überholt"))
        self.assertEqual(self.code(bereit), "verworfen", "Grund nicht ableitbar: nur der Endzustand, der Listenteil liegt auf der OPL")
        self.assertEqual(self.code(entwurf), "verworfen.vor_start")

    def test_abschlusscode_verworfen_nach_planung_mit_erfuelltem_muss(self):
        daten = self.zwei_ziele_abgeschlossen()
        self.ziel_messen(daten["zb"])
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", daten["zb"], "überholt"))
        self.assertEqual(self.code(daten["zb"]), "verworfen")

    def test_abschlusscode_gilt_nur_zum_status(self):
        ziel = self.ziel_bereit()
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", ziel, "überholt"))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'entwurf' WHERE id = ?", (ziel,))
        self.assertIsNone(self.code(ziel))

    def test_abschlusscode_story_hat_keinen(self):
        story = self.story_bereit()
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", story, "überholt"))
        self.assertEqual(self.nachweise("abschlusscode.setzen"), [])

    def test_abschlusscode_unbekannt_verweigert(self):
        with self.assertRaises(kern.Verweigert) as fehler:
            abschlusscode.ableiten("bereit")
        self.assertEqual(fehler.exception.grund, "abschlusscode_kein_ende")
        with self.assertRaises(kern.Verweigert) as fehler:
            abschlusscode.fuer_retro("irgendwie")
        self.assertEqual(fehler.exception.grund, "abschlusscode_unbekannt")

    def test_abschlusscode_der_retro(self):
        """Die Retro endet mit einem Code in der Kette; eine andere Sitzung trägt keinen."""
        self.budget()
        self.assertEqual(retro.anlegen(kern.modell()), [])
        self.story_abgenommen()
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=f"Gelernt.\n{sitzung.ZUSTIMMUNG}"))
        self.ok(takt.einmal())
        self.assertEqual(self.letzter("sitzung.beendet")["daten"]["abschlusscode"], "retro.einig")


def bald():
    """Frist einer neuen Lehre (Entscheidung 154: in der Zukunft, höchstens 30 Tage)."""
    return (kern.jetzt() + timedelta(days=25)).date().isoformat()


class Kaskade(KaskadeTest):
    """Firma mit eingeschalteter Kaskade und gesetzter Grundlinie; `nach_schnitt` liegt kurz nach dem nächsten Wochenschnitt."""
    SCHALTER = {"ein": True}

    def setUp(self):
        super().setUp()
        self.budget(betrag=500)
        self.schalten(**self.SCHALTER)

    def schalten(self, **werte):
        modell = kleines_modell()
        modell["platforms"]["retro_kaskade"] = werte
        schreibe_json(self.home / "laufzeit" / "modell.json", modell)

    def grundlinie(self):
        self.assertEqual(self.takt_anlegen(), [])

    def takt_anlegen(self, zeit=None):
        """Die neuen Retros. Bei eingeschalteter Kaskade nur die je Ziel: Die je Etappe und Planung kommen seit S-1640 dazu (test_retro_je_ziel.py),
        hier wird nur geprüft, dass nichts anderes dabei ist."""
        with self.um(zeit or kern.jetzt()), self.als(None):
            neu = retro.anlegen(kern.modell())
            ein = retro_kaskade.ein(kern.modell())
        if not ein:
            return neu
        je_planung = [t for t in neu if not retro_kaskade.ist_kaskade(self.termin(t))]
        for kennung in je_planung:
            self.assertRegex(self.termin(kennung)["thema"], r"^Retro [A-Z][0-9]+ PL-[0-9]+(-E[0-9]+)?$")
        return [t for t in neu if t not in je_planung]

    def um(self, zeit):
        return mock.patch.object(kern, "jetzt", return_value=zeit)

    @property
    def schnitt(self):
        return retro_kaskade.wochenschnitt()[1] + timedelta(days=7)

    def marke(self, schluessel):
        zeile = self.zeile("SELECT zustand FROM takt_versuche WHERE schluessel = ?", schluessel)
        return zeile["zustand"] if zeile else None

    def termin(self, kennung):
        return self.zeile("SELECT * FROM termine WHERE id = ?", kennung)

    def beenden(self, kennung):
        with kern.transaktion() as db:
            db.execute("UPDATE termine SET status = 'beendet', ende = 'einig' WHERE id = ?", (kennung,))

    def paket(self, kennung):
        daten = kern.nachweis_zeile("retro.anlegen", kennung)["daten"]
        roh = (self.home / "laufzeit" / "retro" / daten["paket"]).read_bytes()
        self.assertEqual(hashlib.sha256(roh).hexdigest(), daten["sha256"])
        return json.loads(roh)

    def gesamtpaket(self):
        daten = self.nachweise("retro.gesamtpaket")[-1]["daten"]
        roh = (self.home / "laufzeit" / "retro" / daten["paket"]).read_bytes()
        self.assertEqual(hashlib.sha256(roh).hexdigest(), daten["sha256"])
        return json.loads(roh)

    def team_retro(self):
        """Grundlinie, zwei Ziele, za abgenommen: die Team-Retro A1 zu za direkt nach dem Wochenschnitt."""
        self.grundlinie()
        self.daten = self.zwei_ziele_abgeschlossen()
        self.lauf_buchen("run-sa", agent="a1-autor-1", story=self.daten["sa"])
        self.nach_schnitt = self.schnitt + timedelta(minutes=1)
        neu = self.takt_anlegen(self.nach_schnitt)
        self.assertEqual(len(neu), 1)
        return neu[0]

    def einheits_retro(self):
        team = self.team_retro()
        self.beenden(team)
        neu = self.takt_anlegen(self.nach_schnitt + timedelta(minutes=1))
        self.assertEqual(len(neu), 1)
        return team, neu[0]

    def barriere(self, zeit):
        with self.um(zeit), kern.lesen() as db:
            return retro_kaskade.barriere(db, self.daten["za"], "A", kern.modell())

    def massnahme(self, notiz=""):
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "M")
            db.execute("INSERT INTO massnahmen VALUES (?, 'team', 'A1', 'Maßnahme', 'a1-po', '2099-01-01', 'offen', ?, 'a1-po', ?, ?)",
                       (kennung, notiz, kern.jetzt_iso(), kern.jetzt_iso()))
        return kennung

    def notiz(self, kennung):
        return self.zeile("SELECT notiz FROM massnahmen WHERE id = ?", kennung)["notiz"]


class Kreis(Kaskade):
    def test_t51_wochenschnitt_montag_sechs_uhr(self):
        montag = datetime(2026, 11, 30, 5, 59, tzinfo=timezone.utc)
        self.assertEqual(retro_kaskade.wochenschnitt(montag), ("2026-W48", datetime(2026, 11, 23, 6, tzinfo=timezone.utc)))
        self.assertEqual(retro_kaskade.wochenschnitt(montag + timedelta(minutes=1)), ("2026-W49", datetime(2026, 11, 30, 6, tzinfo=timezone.utc)))

    def test_t51_kreis_je_ziel_und_team(self):
        termin = self.team_retro()
        za, zb = self.daten["za"], self.daten["zb"]
        zeile = self.termin(termin)
        self.assertEqual((zeile["thema"], zeile["von"], zeile["runden"], zeile["planung"], zeile["status"]), (f"Retro A1 {za}", "takt", 4, "", "angefragt"))
        namen = json.loads(zeile["teilnehmer"])
        self.assertEqual(namen[:2], ["a1-po", "a1-teamcoach"])
        self.assertIn("a1-autor-1", namen, "Lauf an einer Story des Ziels")
        self.assertEqual(self.marke(f"retro_termin:{za}:A1"), termin)
        self.assertIsNone(self.marke(f"retro_termin:{zb}:A1"), "offen nach Planung ist nicht am Ende")
        self.assertEqual(self.takt_anlegen(self.nach_schnitt), [], "einmal")
        takt._alte_versuche_entfernen([])
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertEqual(self.takt_anlegen(self.nach_schnitt), [], "auch nach einem Start")
        self.assertIsNotNone(self.zeile("SELECT 1 FROM termine WHERE thema = ?", f"Retro A1 {self.daten['p']}"), "die Retro je Planung bleibt (S-1640)")

    def test_t51_kreis_vor_dem_schnitt_nichts(self):
        self.grundlinie()
        self.zwei_ziele_abgeschlossen()
        self.assertEqual(self.takt_anlegen(self.schnitt - timedelta(minutes=1)), [])
        self.assertEqual(len(self.takt_anlegen(self.schnitt)), 1)

    def test_t51_kreis_grundlinie_ohne_termin(self):
        daten = self.zwei_ziele_abgeschlossen()
        self.grundlinie()
        self.assertEqual(self.marke(f"retro_termin:{daten['za']}:A1"), retro_kaskade.VOR)
        self.assertEqual(self.marke(f"retro_termin:{daten['za']}:A"), retro_kaskade.VOR)
        self.assertEqual(self.letzter("retro.beginn")["daten"]["ohne_retro"], [daten["za"]])
        self.assertEqual(self.takt_anlegen(self.schnitt), [])

    def test_t51_wiedereinschalten_ohne_flut(self):
        self.grundlinie()
        self.schalten()
        self.takt_anlegen()
        daten = self.zwei_ziele_abgeschlossen()
        self.assertEqual([self.termin(t)["thema"] for t in self.takt_anlegen()], [f"Retro A1 {daten['p']}"], "in der Pause je Planung")
        takt._alte_versuche_entfernen([])
        self.schalten(ein=True)
        self.assertEqual(self.takt_anlegen(self.schnitt), [])
        self.assertEqual(self.marke(f"retro_termin:{daten['za']}:A1"), retro_kaskade.VOR)
        self.assertIsNone(self.marke(retro_kaskade.AUS))

    def test_t51_vor_der_pause_beendet_bekommt_seine_retro(self):
        self.grundlinie()
        daten = self.zwei_ziele_abgeschlossen()
        self.takt_anlegen()
        self.schalten()
        self.assertEqual(self.takt_anlegen(kern.jetzt() + timedelta(minutes=1)), [], "die Retro der Planung entstand schon bei eingeschalteter Kaskade")
        self.schalten(ein=True)
        self.assertEqual([self.termin(t)["thema"] for t in self.takt_anlegen(self.schnitt)], [f"Retro A1 {daten['za']}"])

    def test_t51_umsetzer_ohne_lauf_oder_claim_nehmen_nicht_teil(self):
        self.grundlinie()
        daten = self.zwei_ziele_abgeschlossen()
        with kern.transaktion() as db:
            db.execute("DELETE FROM laeufe WHERE agent = 'a1-autor-2'")
            db.execute("UPDATE eintraege SET claim_agent = NULL WHERE claim_agent = 'a1-autor-2'")
        with kern.lesen() as db:
            self.assertNotIn("a1-autor-2", retro_kaskade.teilnehmer_team(db, daten["za"], "A1", kern.modell()))

    def test_t51_offene_retro_der_planung_laeuft_alt_zu_ende(self):
        self.schalten()
        retro.anlegen(kern.modell())
        story = self.story_abgenommen()
        planung = self.planung_von(story)["id"]
        alt = retro.anlegen(kern.modell())[0]
        self.schalten(ein=True)
        self.assertFalse(retro_kaskade.ist_kaskade(self.termin(alt)))
        self.assertIn(f"zur Planung {planung}", retro.auftrag(self.termin(alt)))
        self.assertEqual(self.termin(alt)["runden"], 2)
        with self.als("a1-po"):
            self.ok(retro.lehre_buchen("A1", planung, "Lehre", "tests/x.py", "a1-po", bald()))

    def test_t51_frist_erinnert_und_eskaliert_je_einmal(self):
        termin = self.team_retro()
        ab = kern.zeit_lesen(self.termin(termin)["erstellt"])
        for minuten in (29, 30, 31, 45, 46):
            self.takt_anlegen(ab + timedelta(minutes=minuten))
        self.assertEqual([(e["daten"]["stufe"], e["daten"]["id"]) for e in self.nachweise("retro.frist") if e["daten"]["id"] == termin],
                         [("erinnert", termin), ("eskaliert", termin)])
        eskaliert = self.zeile("SELECT an, decke FROM nachrichten WHERE vorgang = ? AND code = 'escalation.raise'", termin)
        self.assertEqual(eskaliert, {"an": "einheit-a-teamcoach", "decke": "ask"})
        self.assertEqual(self.zeile("SELECT grund, ende FROM eskalationen WHERE gegenstand = ?", termin), {"grund": "retro_frist", "ende": ""})  # S-574
        erinnert = self.zeile("SELECT status FROM nachrichten WHERE vorgang = ? AND code = 'task.reminder.followup'", termin)
        self.assertEqual(erinnert["status"], "erledigt", "weckt nicht")

    def test_negativ_ohne_empfaenger_sieht_sie_der_gruender(self):
        termin = self.team_retro()
        ab, m = kern.zeit_lesen(self.termin(termin)["erstellt"]), json.loads(json.dumps(kern.modell()))
        m["agents"]["einheit-a-teamcoach"]["status"] = "archiviert"
        with self.um(ab + timedelta(minutes=46)), kern.im_kontext(kern.plattform_kontext("takt")), kern.transaktion() as db:
            retro_kaskade._fristen(db, m)
        self.assertEqual(self.zeile("SELECT an, decke FROM nachrichten WHERE vorgang = ? AND code = 'escalation.raise'", termin), {"an": "gruender", "decke": "ask"})
        self.assertEqual(self.zeile("SELECT grund, ende FROM eskalationen WHERE gegenstand = ?", termin), {"grund": "retro_frist", "ende": ""})


class Paket(Kaskade):
    def test_t51_paket_je_ebene_mit_hash(self):
        team, einheit = self.einheits_retro()
        unten = self.paket(team)
        self.assertEqual((unten["ebene"], unten["ziel"], unten["bezug"], unten["unten"]), ("team", self.daten["za"], "A1", []))
        self.assertIn(self.daten["sa"], [z["kennung"] for z in unten["planung"]])
        self.assertNotIn(self.daten["sb"], [z["kennung"] for z in unten["planung"]], "nur das Ziel")
        self.assertEqual(unten["ergebnis"][0], {"kennung": self.daten["za"], "status": "abgenommen", "abschlusscode": "abgenommen.erfuellt"})
        self.assertIn(("run-sa", self.daten["sa"]), [(z["kennung"], z["vorgang"]) for z in unten["weg"] if "start" in z], "Lauf")
        oben = self.paket(einheit)
        self.assertEqual((oben["ebene"], oben["bezug"]), ("einheit", "A"))
        self.assertIn(self.daten["fa"], [z["kennung"] for z in oben["planung"]])
        zeile = next(z for z in oben["unten"] if z["kennung"] == team)
        self.assertEqual(zeile["sha256"], kern.nachweis_zeile("retro.anlegen", team)["daten"]["sha256"])
        self.beenden(einheit)
        self.takt_anlegen(self.nach_schnitt + timedelta(minutes=2))
        self.takt_anlegen(self.nach_schnitt + timedelta(minutes=3))
        self.assertEqual(len(self.nachweise("retro.gesamtpaket")), 1, "einmal je Woche")
        gesamt = self.gesamtpaket()
        self.assertEqual(gesamt["ebene"], "gesamt")
        self.assertLessEqual({team, einheit}, {z["kennung"] for z in gesamt["unten"]})
        with kern.lesen() as db:
            an = {z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = ?", (f"retro:{gesamt['woche']}",))}
        self.assertEqual(an, {kern.STAB_AGENT, "unternehmensarchitekt", "gruender"})
        for daten in (unten, oben, gesamt):
            self.assertEqual((daten["skill_bild"], daten["s2_muster"]), ([], []), "ohne Daten leere Listen")
            for abschnitt in retro_kaskade.ABSCHNITTE:
                self.assertTrue(all(z["kennung"] for z in daten[abschnitt]), abschnitt)

    def test_t51_paket_ohne_inhalt_der_nachrichten(self):
        self.grundlinie()
        daten = self.zwei_ziele_abgeschlossen()
        with kern.transaktion() as db:
            bus.systemnachricht(db, "takt", "a1-po", "info.system.notice", daten["sa"], "Geheimer Inhalt 4711")
        termin = self.takt_anlegen(self.schnitt)[0]
        self.assertNotIn("4711", json.dumps(self.paket(termin)))
        self.assertTrue(self.paket(termin)["weg"])

    def test_t51_fehlendes_oder_abweichendes_paket_startet_nicht(self):
        termin = self.team_retro()
        pfad = self.home / "laufzeit" / "retro" / kern.nachweis_zeile("retro.anlegen", termin)["daten"]["paket"]
        pfad.write_text(pfad.read_text(encoding="utf-8") + " ", encoding="utf-8")
        with self.als(None):
            self.nein(sitzung.durchfuehren(termin), "retro_paket_fehlt")
        self.assertEqual(self.termin(termin)["status"], "angefragt")
        for _ in range(2):
            self.takt_anlegen(self.nach_schnitt)
        self.assertEqual(len(self.nachweise("retro.paket_fehlt")), 1, "einmal gemeldet")
        with self.um(self.nach_schnitt):
            arbeit, uebersprungen = takt.faellige_arbeit()[:2]
        self.assertNotIn(termin, [a["gegenstand"] for a in arbeit])
        self.assertIn({"gegenstand": termin, "grund": "retro_paket_fehlt"}, uebersprungen)

    def test_t51_input_an_einheit(self):
        termin = self.team_retro()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET aendert = 'docs/team.md' WHERE id = ?", (self.daten["sa"],))
        with kern.lesen() as db:
            def frage(akteur, artefakt):
                return retro_kaskade.input_an_einheit(db, {"akteur": akteur, "notiz": f"Artefakt: {artefakt}"}, self.daten["za"], "A1", kern.modell())
            self.assertFalse(frage("a1-po", "docs/team.md"))
            self.assertTrue(frage("a1-po", "docs/andere.md"))
            self.assertTrue(frage("q1-po", "docs/team.md"))
        self.assertTrue(termin)


class Bloecke(Kaskade):
    def sitzung_mit(self, text):
        termin = self.team_retro()
        paket = self.paket(termin)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=text(paket)))
        with self.als(None):
            self.ok(sitzung.durchfuehren(termin))
        protokoll = (self.home / "laufzeit" / "sitzungen" / termin / "protokoll.md").read_text(encoding="utf-8")
        return self.termin(termin), protokoll

    def test_t51_vier_bloecke_und_zustimmung_beendet_nicht_vorher(self):
        zeile, protokoll = self.sitzung_mit(lambda p: " ".join(sorted(retro_kaskade._kennungen(p, retro_kaskade.ABSCHNITTE))) + f"\n{sitzung.ZUSTIMMUNG}")
        self.assertEqual((zeile["status"], zeile["ende"]), ("beendet", "einig"))
        self.assertIn("## Runde 4", protokoll)
        self.assertNotIn("nachgeholt", protokoll)
        self.assertNotIn("blocks_offen", protokoll)

    def test_t51_ohne_kennung_ein_nachholbeitrag_dann_blocks_offen(self):
        zeile, protokoll = self.sitzung_mit(lambda p: f"Alles gut.\n{sitzung.ZUSTIMMUNG}")
        self.assertEqual(zeile["status"], "beendet")
        teilnehmer = json.loads(zeile["teilnehmer"])
        erste = protokoll.split("## Runde 2")[0]
        self.assertEqual(erste.count("(nachgeholt)"), len(teilnehmer), "genau einmal je Teilnehmer")
        self.assertIn("blocks_offen: planung", erste)
        self.assertTrue(self.nachweise("retro.blocks_offen"))

    def test_t51_kennung_genau_und_leerer_abschnitt(self):
        paket = {"planung": [{"kennung": "S-1"}], "weg": [], "entscheidungen": []}
        self.assertTrue(retro_kaskade.belegt(paket, 1, "S-1 war gut"))
        self.assertFalse(retro_kaskade.belegt(paket, 1, "S-12 war gut"))
        self.assertTrue(retro_kaskade.belegt(paket, 2, "irgendwas"), "leerer Abschnitt: ein Beitrag genügt")
        self.assertFalse(retro_kaskade.belegt(paket, 2, sitzung.ZUSTIMMUNG))
        self.assertFalse(retro_kaskade.belegt(paket, 2, None))


class LehreDerKaskade(Kaskade):
    def buchen(self, agent="a1-po", team="A1", planung="", frist="", **rest):
        with self.als(agent):
            return retro.lehre_buchen(team, planung, "Lehre", "docs/team.md", "a1-po", frist or bald(), **rest)

    def test_t51_lehre_weigerungen_je_ziel(self):
        self.team_retro()
        za = self.daten["za"]
        self.nein(self.buchen(ziel=za, planung="PL-1"), "ziel_oder_planung")
        self.nein(self.buchen(planung=za), "retro_unbekannt")
        self.nein(self.buchen(ziel=za, ebene="alle"), "ebene_ungueltig")
        self.nein(self.buchen(ziel="Z-99"), "retro_unbekannt")
        self.assertIsNone(self.zeile("SELECT 1 FROM massnahmen"))

    def test_t51_lehre_der_einheit_nur_mit_recht(self):
        self.einheits_retro()
        self.nein(self.buchen(agent="einheit-a-po", team="A", ziel=self.daten["za"], ebene="einheit"), "retro_ebene_aus")

    def test_t51_frist_nur_mit_wert_des_gruenders(self):
        with self.assertRaises(kern.Verweigert) as fehler:
            retro_kaskade.frist_pruefen({"platforms": {"retro_kaskade": {"frist_wochenschnitte": 1}}}, "2099-01-01")
        self.assertEqual(fehler.exception.grund, "frist_zu_spaet")
        with self.assertRaises(kern.Verweigert) as fehler:
            retro_kaskade.frist_pruefen({"platforms": {"retro_kaskade": {"frist_wochenschnitte": "bald"}}}, "2099-01-01")
        self.assertEqual(fehler.exception.grund, "konfiguration_ungueltig")
        retro_kaskade.frist_pruefen({"platforms": {}}, "2099-01-01")


class MassnahmeBeleg(Kaskade):
    SCHALTER = {"massnahme_beleg": True}

    def setUp(self):
        super().setUp()
        tests = self.home / "geruest" / "plattformen" / "tests"
        tests.mkdir(parents=True, exist_ok=True)
        (tests / "test_beleg_probe.py").write_text("class Probe:\n    def test_wirkt(self):\n        pass\n", encoding="utf-8")
        (tests / "verweis.py").symlink_to(tests / "test_beleg_probe.py")
        linter = self.home / "geruest" / belege.LINTER
        linter.parent.mkdir(parents=True, exist_ok=True)
        if not linter.exists():
            linter.write_text("# LR77 Probe\n", encoding="utf-8")
        self.regel = "LR77" if "LR77" in linter.read_text(encoding="utf-8") else "LR28"

    def nachhalten(self, kennung, status="erledigt", notiz="", agent="a1-po", **rest):
        with self.als(agent):
            return controlling.massnahme_nachhalten(kennung, status, notiz, **rest)

    def test_t51_eigene_massnahme_ohne_beleg_verweigert(self):
        kennung = self.massnahme()
        self.nein(self.nachhalten(kennung), "massnahme_beleg_fehlt")
        self.nein(self.nachhalten(kennung, beleg="   "), "massnahme_beleg_fehlt")
        for beleg in ("erledigt", "pfad:", "pfad:gibt/es/nicht.md", "pfad:../modell.json", "pfad:/etc/hosts", "pfad:plattformen/tests/verweis.py",
                      "test:plattformen/tests/test_beleg_probe.py", "test:plattformen/tests/test_beleg_probe.py::test_fehlt", "regel:LR999",
                      "kriterium:S-99:k1", "commit:abc", "pfad:plattformen/tests/test_beleg_probe.py\nBeleg: x"):
            self.nein(self.nachhalten(kennung, beleg=beleg), "massnahme_beleg_ungueltig")
        self.assertEqual(self.zeile("SELECT status FROM massnahmen WHERE id = ?", kennung)["status"], "offen")
        self.ok(self.nachhalten(kennung, status="laeuft"))
        self.ok(self.nachhalten(kennung, status="verworfen"))

    def test_t51_massnahme_mit_beleg_erledigt(self):
        ziel = self.ziel_bereit()
        for beleg in ("pfad:plattformen/tests/test_beleg_probe.py", "test:plattformen/tests/test_beleg_probe.py::Probe::test_wirkt", f"regel:{self.regel}",
                      f"kriterium:{ziel}:k1"):
            kennung = self.massnahme("Artefakt: docs/team.md")
            self.ok(self.nachhalten(kennung, notiz="umgesetzt\nBeleg: erfunden", beleg=beleg))
            self.assertEqual(self.notiz(kennung), f"Artefakt: docs/team.md\numgesetzt\nBeleg: {beleg}")
            self.assertEqual(self.letzter("controlling.massnahme_nachhalten")["daten"], {"id": kennung, "status": "erledigt", "beleg": beleg})

    def test_t51_beleg_in_der_notiz_faellt_auch_ohne_schalter_heraus(self):
        kennung = self.massnahme()
        self.schalten()
        self.ok(self.nachhalten(kennung, notiz="umgesetzt\nBeleg: erfunden\n  Beleg:erfunden"))
        self.assertEqual(self.notiz(kennung), "umgesetzt")

    def test_t51_zustaendigkeit_geht_vor_beleg(self):
        kennung = self.massnahme()
        self.nein(self.nachhalten(kennung, agent="q1-po"), "nicht_zustaendig")
        self.nein(self.nachhalten("M-999"), "massnahme_unbekannt")
        self.nein(self.nachhalten(kennung, status="fast"), "status_ungueltig")

    def test_t51_ohne_schalter_wie_bisher(self):
        self.schalten()
        kennung = self.massnahme()
        self.ok(self.nachhalten(kennung))
        self.assertEqual(self.letzter("controlling.massnahme_nachhalten")["daten"], {"id": kennung, "status": "erledigt"})
        for wert in (False, 1, "true", None):
            self.assertFalse(retro_kaskade.belegpflicht({"platforms": {"retro_kaskade": {"massnahme_beleg": wert, "ein": wert}}}))
        self.assertTrue(retro_kaskade.belegpflicht({"platforms": {"retro_kaskade": {"ein": True}}}))


class Barriere(Kaskade):
    """T-75: Die Einheits-Retro wartet auf die Team-Retro."""

    def einheit_steht(self):
        za = self.daten["za"]
        return self.marke(f"retro_termin:{za}:A") is not None, (self.home / "laufzeit" / "retro" / f"{za}-A.json").exists()

    def test_t75_einheits_retro_wartet_auf_team_retro(self):
        termin = self.team_retro()
        self.assertEqual(self.barriere(self.nach_schnitt), {"frei": False, "code": "phase_nicht_frei", "offen": ["A1"]})
        ab = kern.zeit_lesen(self.termin(termin)["erstellt"])
        self.assertEqual(self.takt_anlegen(ab + timedelta(minutes=44)), [])
        self.assertEqual(self.einheit_steht(), (False, False))

    def test_t75_frei_nach_ende_entfallen_oder_frist(self):
        termin = self.team_retro()
        schluessel = f"retro_termin:{self.daten['za']}:A1"
        ab = kern.zeit_lesen(self.termin(termin)["erstellt"])
        self.assertTrue(self.barriere(ab + timedelta(minutes=45))["frei"], "Frist")
        with kern.transaktion() as db:
            db.execute("UPDATE takt_versuche SET zustand = 'entfallen:zu_wenige_teilnehmer' WHERE schluessel = ?", (schluessel,))
        self.assertTrue(self.barriere(ab)["frei"], "entfallen")
        with kern.transaktion() as db:
            db.execute("UPDATE takt_versuche SET zustand = ? WHERE schluessel = ?", (termin, schluessel))
        self.assertFalse(self.barriere(ab)["frei"])
        self.beenden(termin)
        self.assertTrue(self.barriere(ab)["frei"], "beendet")
        neu = self.takt_anlegen(ab)
        self.assertEqual([self.termin(t)["thema"] for t in neu], [f"Retro A {self.daten['za']}"])
        self.assertEqual(json.loads(self.termin(neu[0])["teilnehmer"]), ["einheit-a-po", "einheit-a-teamcoach"])
        self.assertEqual(self.einheit_steht(), (True, True))
        self.assertEqual(self.takt_anlegen(ab), [], "zweiter Durchgang ändert nichts")

    def test_t75_frist_legt_genau_einen_termin_an(self):
        termin = self.team_retro()
        ab = kern.zeit_lesen(self.termin(termin)["erstellt"])
        self.assertEqual(len(self.takt_anlegen(ab + timedelta(minutes=45))), 1)
        self.assertEqual(self.takt_anlegen(ab + timedelta(minutes=46)), [])

    def test_t75_ohne_erwartete_team_retro_sofort_frei(self):
        self.grundlinie()
        ziel = self.ziel_bereit()
        with kern.lesen() as db:
            self.assertEqual(retro_kaskade.barriere(db, ziel, "A", kern.modell()), {"frei": True, "code": "", "offen": []})


class LehreMitBezug(Kaskade):
    """T-76: Eine Lehre ohne Beleg aus dem Paket wird nicht gebucht."""

    def buchen(self, bezug, agent="a1-po", team="A1", artefakt="docs/team.md", **rest):
        with self.als(agent):
            return retro.lehre_buchen(team, "", "Lehre", artefakt, "a1-po", bald(), ziel=self.daten["za"], bezug=bezug, **rest)

    def test_t76_fehlender_unbekannter_und_fremder_bezug_verweigert(self):
        self.team_retro()
        for bezug in ("", "   ", "S-9999", self.daten["sb"], self.daten["zb"], f"{self.daten['sa']} {self.daten['fa']}", None):
            self.nein(self.buchen(bezug), "lehre_ohne_bezug")
        self.assertIsNone(self.zeile("SELECT 1 FROM massnahmen"))
        self.assertEqual(self.nachweise("retro.lehre_buchen"), [])

    def test_t76_abweichendes_paket_verweigert(self):
        termin = self.team_retro()
        pfad = self.home / "laufzeit" / "retro" / kern.nachweis_zeile("retro.anlegen", termin)["daten"]["paket"]
        pfad.write_text(pfad.read_text(encoding="utf-8") + " ", encoding="utf-8")
        self.nein(self.buchen(self.daten["sa"]), "lehre_ohne_bezug")
        pfad.unlink()
        self.nein(self.buchen(self.daten["sa"]), "lehre_ohne_bezug")

    def test_t76_mit_bezug_gebucht_und_gehalten(self):
        self.team_retro()
        sa = self.daten["sa"]
        kennung = self.ok(self.buchen(sa, artefakt="docs/team.md\nBezug: erfunden"))["id"]
        notiz = f"Artefakt: docs/team.md Bezug: erfunden\nBezug: {sa}"
        self.assertEqual(self.notiz(kennung), notiz)
        self.assertEqual(self.letzter("retro.lehre_buchen")["daten"]["bezug"], sa)
        with self.als("a1-po"):
            self.ok(controlling.massnahme_nachhalten(kennung, "laeuft", "läuft an\nBezug: S-9999"))
        self.assertEqual(self.notiz(kennung), notiz + "\nläuft an")

    def test_t76_bezug_ohne_buchung_wird_nicht_gesetzt(self):
        self.team_retro()
        kennung = self.massnahme()
        for notiz in (f"Artefakt: x\nBezug: {self.daten['sa']}", "Artefakt: x\n Bezug:S-1", "Artefakt: x"):
            with self.als("a1-po"):
                self.ok(controlling.massnahme_nachhalten(kennung, "laeuft", notiz))
            self.assertEqual(self.notiz(kennung), "Artefakt: x")
        alt = self.massnahme(f"Artefakt: x\nBezug: {self.daten['sa']}")
        with self.als("a1-po"):
            self.ok(controlling.massnahme_nachhalten(alt, "laeuft", "weiter"))
        self.assertEqual(self.notiz(alt), "Artefakt: x\nweiter", "nicht über lehre_buchen gesetzt")

    def test_t76_unbelegte_massnahme_ist_keine_lehre(self):
        """Eine Maßnahme mit dem Textanfang einer Lehre kommt nicht ins Paket der Einheit und verbraucht die Grenze nicht."""
        termin = self.team_retro()
        with self.als("a1-po"):
            falsch = [self.ok(controlling.massnahme_anlegen("team", "A1", f"Retro {termin}: erfunden", "a1-po", "2099-01-01"))["id"] for _ in range(retro.LEHREN_MAX)]
            self.ok(controlling.massnahme_nachhalten(falsch[0], "laeuft", f"Artefakt: x\nBezug: {self.daten['sa']}"))
        with kern.transaktion() as db:
            db.execute("UPDATE massnahmen SET notiz = ? WHERE id = ?", (f"Artefakt: x\nBezug: {self.daten['sa']}", falsch[1]))
        echt = self.ok(self.buchen(self.daten["sa"]))["id"]
        with kern.lesen() as db:
            self.assertEqual([l["id"] for l in retro_kaskade._lehren(db, termin)], [echt])
        self.beenden(termin)
        einheit = self.takt_anlegen(self.nach_schnitt + timedelta(minutes=1))[0]
        self.assertEqual([z["kennung"] for z in self.paket(einheit)["unten"]], [termin, echt])

    def test_t76_protokoll_und_firmenwissen_zaehlen_wie_das_paket(self):
        """Eine Wahrheit: Schlussabschnitt und Firmenwissen nennen genau die Lehren des Pakets, auch die der Einheit, und keine erfundene."""
        team, einheit = self.einheits_retro()
        self.schalten(ein=True, lehren_einheit=True)
        with self.als("a1-po"):
            self.ok(controlling.massnahme_anlegen("team", "A1", f"Retro {team}: erfunden", "a1-po", "2099-01-01"))
            self.ok(controlling.massnahme_anlegen("team", "A1", "Retro T-9999: ohne Sitzung", "a1-po", "2099-01-01"))
        echt = [self.ok(self.buchen(self.daten["sa"]))["id"],
                self.ok(self.buchen(self.daten["fa"], agent="einheit-a-po", team="A", ebene="einheit"))["id"]]
        with kern.lesen() as db:
            self.assertEqual([l["id"] for l in retro_kaskade.alle_lehren(db)], echt)
            for termin, lehre in zip((team, einheit), echt):
                abschnitt = retro.schlussabschnitt(db, termin)
                self.assertIn(f"\nlehren: 1\n- {lehre} · ", abschnitt)
            self.assertEqual([z["id"] for z in firmenwissen.paket(db, "Z-9999")["bereiche"]["learnings"]], echt)

    def test_abweichende_datei_steht_neben_dem_sha256_der_kette(self):
        termin = self.team_retro()
        daten = kern.nachweis_zeile("retro.anlegen", termin)["daten"]
        with kern.lesen() as db:
            self.assertIn(f"\npaket: {daten['paket']} · sha256 {daten['sha256']}\n", retro.schlussabschnitt(db, termin))
            pfad = self.home / "laufzeit" / "retro" / daten["paket"]
            pfad.write_text(pfad.read_text(encoding="utf-8") + " ", encoding="utf-8")
            self.assertIn(f"sha256 {daten['sha256']} (Datei weicht ab: ", retro.schlussabschnitt(db, termin))
            pfad.unlink()
            self.assertIn(f"sha256 {daten['sha256']} (nicht lesbar)", retro.schlussabschnitt(db, termin))

    def test_t76_grenze_der_lehren_gilt_weiter(self):
        self.team_retro()
        for _ in range(retro.LEHREN_MAX):
            self.ok(self.buchen(self.daten["sa"]))
        self.nein(self.buchen(self.daten["sa"]), "zu_viele_lehren")
        self.nein(self.buchen("S-9999"), "lehre_ohne_bezug")

    def test_t76_einheit_mit_recht(self):
        _, einheit = self.einheits_retro()
        self.schalten(ein=True, lehren_einheit=True)
        self.nein(self.buchen("", agent="einheit-a-po", team="A", ebene="einheit"), "lehre_ohne_bezug")
        kennung = self.ok(self.buchen(self.daten["fa"], agent="einheit-a-po", team="A", ebene="einheit"))["id"]
        self.assertEqual(self.zeile("SELECT ebene, bezug FROM massnahmen WHERE id = ?", kennung), {"ebene": "einheit", "bezug": "A"})
        self.assertTrue(einheit)


class FristGegenSchnitt(Kaskade):
    """T-52 und D-5 (a, b)."""

    def nachzuegler(self):
        """Die Einheits-Retro beginnt nach der Frist, die Team-Retro endet erst danach. Liefert (Team-Termin, Einheits-Termin, Zeitpunkt)."""
        team = self.team_retro()
        zeit = kern.zeit_lesen(self.termin(team)["erstellt"]) + timedelta(minutes=45)
        einheit = self.takt_anlegen(zeit)[0]
        self.assertEqual(self.nachtrag(), "wartet")
        self.beenden(team)
        return team, einheit, zeit + timedelta(minutes=1)

    def nachtrag(self):
        return self.marke(f"retro_nachtrag:{self.daten['za']}:A1")

    def buchen(self, artefakt, agent, team, **rest):
        with self.als(agent):
            return retro.lehre_buchen(team, "", "Lehre", artefakt, "a1-po", bald(), ziel=self.daten["za"], bezug=self.daten["fa"], **rest)

    def test_t52_lehre_ohne_artefakt_verweigert(self):
        self.schalten(ein=True, lehren_einheit=True)
        self.einheits_retro()
        for artefakt in ("", "   ", None):
            self.nein(self.buchen(artefakt, "a1-po", "A1"), "artefakt_fehlt")
            self.nein(self.buchen(artefakt, "einheit-a-po", "A", ebene="einheit"), "artefakt_fehlt")
        self.assertIsNone(self.zeile("SELECT 1 FROM massnahmen"))

    def test_t52_a_zu_wenige_teilnehmer_nachholen_dann_entfallen(self):
        self.grundlinie()
        self.daten = self.zwei_ziele_abgeschlossen()
        schluessel = f"retro_termin:{self.daten['za']}:A1"
        schnitt = self.schnitt
        with mock.patch.object(retro_kaskade, "teilnehmer_team", return_value=["a1-po"]):
            for minuten in (0, 44):
                self.assertEqual(self.takt_anlegen(schnitt + timedelta(minutes=minuten)), [])
                self.assertIsNone(self.marke(schluessel), "jeder Durchgang prüft neu")
            neu = self.takt_anlegen(schnitt + timedelta(minutes=45))
        self.assertEqual([self.termin(t)["thema"] for t in neu], [f"Retro A {self.daten['za']}"])
        self.assertEqual(self.marke(schluessel), "entfallen:zu_wenige_teilnehmer")
        self.assertEqual([e["daten"] for e in self.nachweise("retro.entfallen")],
                         [{"ziel": self.daten["za"], "bezug": "A1", "ebene": "team", "code": "zu_wenige_teilnehmer"}])
        self.assertIn({"kennung": f"{self.daten['za']}:A1", "bezug": "A1", "stand": "entfallen:zu_wenige_teilnehmer"}, self.paket(neu[0])["unten"])
        self.assertEqual(self.takt_anlegen(schnitt + timedelta(minutes=46)), [], "danach kein Nachholen")

    def test_t52_a_zu_wenige_teilnehmer_der_einheit_entfaellt(self):
        team = self.team_retro()
        self.beenden(team)
        zeit = self.nach_schnitt + timedelta(minutes=1)
        with mock.patch.object(retro_kaskade, "teilnehmer_einheit", return_value=["einheit-a-po"]):
            self.assertEqual(self.takt_anlegen(zeit), [])
        self.assertEqual(self.marke(f"retro_termin:{self.daten['za']}:A"), "entfallen:zu_wenige_teilnehmer")
        self.assertEqual([e["daten"] for e in self.nachweise("retro.entfallen")],
                         [{"ziel": self.daten["za"], "bezug": "A", "ebene": "einheit", "code": "zu_wenige_teilnehmer"}])

    def test_t52_a_nachgeholt_vor_der_einheit(self):
        self.grundlinie()
        daten = self.zwei_ziele_abgeschlossen()
        schnitt = self.schnitt
        with mock.patch.object(retro_kaskade, "teilnehmer_team", return_value=["a1-po"]):
            self.assertEqual(self.takt_anlegen(schnitt), [])
        neu = self.takt_anlegen(schnitt + timedelta(minutes=50))
        self.assertEqual([self.termin(t)["thema"] for t in neu], [f"Retro A1 {daten['za']}"])

    def test_t52_b_nachtrag_im_naechsten_paket_genau_einmal(self):
        team, einheit, zeit = self.nachzuegler()
        self.assertNotIn(team, [z["kennung"] for z in self.paket(einheit)["nachtraege"]])
        self.takt_anlegen(zeit)
        self.assertEqual(self.nachtrag(), "offen")
        self.beenden(einheit)
        self.takt_anlegen(zeit)
        gesamt = self.gesamtpaket()
        self.assertEqual(gesamt["nachtraege"], [{"kennung": team, "ziel": self.daten["za"], "bezug": "A1", "lehren": [],
                                                 "sha256": kern.nachweis_zeile("retro.anlegen", team)["daten"]["sha256"]}])
        self.assertEqual(self.nachtrag(), f"{gesamt['woche']}-gesamt.json")
        takt._alte_versuche_entfernen([])
        self.takt_anlegen(zeit + timedelta(days=7))
        self.assertEqual(len(self.nachweise("retro.gesamtpaket")), 2)
        self.assertEqual(self.gesamtpaket()["nachtraege"], [])

    def test_t52_b_nachtrag_im_naechsten_einheitspaket_und_im_gesamtpaket(self):
        """Entsteht vor dem Gesamtpaket ein Einheitspaket derselben Einheit (Ziel zb), führen beide den Nachtrag, jedes einmal."""
        team, einheit, zeit = self.nachzuegler()
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", self.daten["zb"], "Muss nicht erreicht"))
        team_b = self.takt_anlegen(zeit)
        self.assertEqual([self.termin(t)["thema"] for t in team_b], [f"Retro A1 {self.daten['zb']}"])
        self.assertEqual(self.nachtrag(), "offen")
        self.beenden(team_b[0])
        einheit_b = self.takt_anlegen(zeit)
        self.assertEqual([self.termin(t)["thema"] for t in einheit_b], [f"Retro A {self.daten['zb']}"])
        erwartet = [{"kennung": team, "ziel": self.daten["za"], "bezug": "A1", "lehren": [],
                     "sha256": kern.nachweis_zeile("retro.anlegen", team)["daten"]["sha256"]}]
        self.assertEqual(self.paket(einheit_b[0])["nachtraege"], erwartet)
        self.assertEqual(self.nachtrag(), einheit_b[0])
        with kern.lesen() as db:
            self.assertEqual(retro_kaskade._nachtrag_zeilen(db, kern.modell(), "A"), [], "im Einheitspaket nur einmal")
        self.beenden(einheit)
        self.beenden(einheit_b[0])
        self.takt_anlegen(zeit)
        gesamt = self.gesamtpaket()
        self.assertEqual(gesamt["nachtraege"], erwartet)
        self.assertEqual(self.nachtrag(), f"{gesamt['woche']}-gesamt.json")
        self.takt_anlegen(zeit + timedelta(days=7))
        self.assertEqual(len(self.nachweise("retro.gesamtpaket")), 2)
        self.assertEqual(self.gesamtpaket()["nachtraege"], [])

    def test_t52_b_keine_zweite_einheits_retro(self):
        _, einheit, zeit = self.nachzuegler()
        for minuten in (0, 1, 60):
            self.assertEqual(self.takt_anlegen(zeit + timedelta(minutes=minuten)), [])
        self.assertEqual(self.marke(f"retro_termin:{self.daten['za']}:A"), einheit)

    def test_t52_b_rechtzeitige_retro_ist_kein_nachtrag(self):
        self.einheits_retro()
        self.assertIsNone(self.nachtrag())

    def test_t52_aus_bleibt_aus(self):
        """S-610, Vorgabe 03.12. „aus bleibt aus“: Ohne `ein` (der Stand vor S-1644 und nach einem Rückbau) wirken D-5 a und b nicht. Auch mit zu
        wenigen Teilnehmern und über Schnitt + FRIST_MIN hinaus: kein `retro.entfallen`, keine Marke `retro_termin:<Z-n>:…` und keine `retro_nachtrag:`, kein
        Gesamtpaket; die Team-Retro je Planung läuft wie bisher, genau einmal."""
        self.schalten(massnahme_beleg=True)
        self.assertFalse(retro_kaskade.ein(kern.modell()), "aus")
        self.grundlinie()
        self.daten = self.zwei_ziele_abgeschlossen()
        schnitt = self.schnitt
        neu = []
        with mock.patch.object(retro_kaskade, "teilnehmer_team", return_value=["a1-po"]), \
                mock.patch.object(retro_kaskade, "teilnehmer_einheit", return_value=["einheit-a-po"]):
            for minuten in (0, 44, retro_kaskade.FRIST_MIN, retro_kaskade.FRIST_MIN + 1):
                neu += self.takt_anlegen(schnitt + timedelta(minutes=minuten))
        self.assertEqual([self.termin(t)["thema"] for t in neu], [f"Retro A1 {self.daten['p']}"], "je Planung wie bisher, einmal")
        termin = self.termin(neu[0])
        self.assertFalse(retro_kaskade.ist_kaskade(termin))
        self.assertEqual(termin["runden"], retro.RUNDEN)
        self.assertEqual(self.marke(f"{retro.MARKE}A1:{self.daten['p']}"), neu[0])
        self.beenden(neu[0])
        for zeit in (schnitt + timedelta(days=1), schnitt + timedelta(days=7, minutes=1)):
            self.assertEqual(self.takt_anlegen(zeit), [], "kein Nachtrag, keine Einheits-Retro")
        self.assertEqual(self.nachweise("retro.entfallen"), [])
        self.assertEqual(self.nachweise("retro.gesamtpaket"), [])
        with kern.lesen() as db:
            marken = [z["schluessel"] for z in db.execute("SELECT schluessel FROM takt_versuche ORDER BY rowid")]
            themen = [z["thema"] for z in db.execute("SELECT thema FROM termine WHERE von = ? ORDER BY rowid", (retro.VON,))]
        self.assertEqual([s for s in marken if s.startswith((f"{retro_kaskade.MARKE}Z-", retro_kaskade.NACHTRAG_MARKE, retro_kaskade.ZIEL_MARKE))], [])
        self.assertNotIn(retro_kaskade.BEGINN, marken)
        self.assertEqual(themen, [f"Retro A1 {self.daten['p']}"])

    def test_s610_befund_zu_wenige_teilnehmer_ohne_stub(self):
        """S-610, Nachbesserung 05.12. (Befund 1, zweiter Teil): D-5 a auf dem echten Weg, ohne Stub von `teilnehmer_team`. T-AM und Umsetzer des Teams A1 sind
        im Modell archiviert, aktiv bleibt nur der T-PO: `teilnehmer_team` liefert einen Namen, das Team bekommt bis Schnitt + FRIST_MIN keine Marke, dann
        entfällt es mit `zu_wenige_teilnehmer`, die Einheits-Retro beginnt, und danach ist kein Nachholen mehr möglich."""
        self.grundlinie()
        self.daten = self.zwei_ziele_abgeschlossen()
        modell = kleines_modell()
        modell["platforms"]["retro_kaskade"] = dict(self.SCHALTER)
        a1 = next(t for t in modell["teams"] if t["id"] == "A1")
        po = a1["po_agent"]
        archiviert = [a1["teamcoach_agent"], *a1["umsetzung"]]
        for agent in modell["agents"]:
            if agent["id"] in archiviert:
                agent["status"] = "archiviert"
        schreibe_json(self.home / "laufzeit" / "modell.json", modell)
        self.assertEqual(retro.teilnehmer("A1", kern.modell()), [po], "T-AM und Umsetzer archiviert")
        with kern.lesen() as db:
            self.assertEqual(retro_kaskade.teilnehmer_team(db, self.daten["za"], "A1", kern.modell()), [po], "echter Weg, nur der T-PO ist aktiv")
        schluessel = f"retro_termin:{self.daten['za']}:A1"
        schnitt = self.schnitt
        for minuten in (0, retro_kaskade.FRIST_MIN - 1):
            self.assertEqual(self.takt_anlegen(schnitt + timedelta(minutes=minuten)), [])
            self.assertIsNone(self.marke(schluessel), "vor dem Fristende keine Marke, jeder Durchgang prüft neu")
            self.assertEqual(self.nachweise("retro.entfallen"), [])
        neu = self.takt_anlegen(schnitt + timedelta(minutes=retro_kaskade.FRIST_MIN))
        self.assertEqual([self.termin(t)["thema"] for t in neu], [f"Retro A {self.daten['za']}"], "die Barriere ist frei, die Einheit beginnt")
        self.assertEqual(self.marke(schluessel), "entfallen:zu_wenige_teilnehmer")
        self.assertEqual([e["daten"] for e in self.nachweise("retro.entfallen")],
                         [{"ziel": self.daten["za"], "bezug": "A1", "ebene": "team", "code": "zu_wenige_teilnehmer"}])
        self.assertIn({"kennung": f"{self.daten['za']}:A1", "bezug": "A1", "stand": "entfallen:zu_wenige_teilnehmer"}, self.paket(neu[0])["unten"])
        self.assertEqual(self.takt_anlegen(schnitt + timedelta(minutes=retro_kaskade.FRIST_MIN + 1)), [], "danach kein Nachholen")
        self.assertIsNone(self.zeile("SELECT 1 FROM termine WHERE thema = ?", f"Retro A1 {self.daten['za']}"), "keine Team-Retro A1 zu diesem Ziel")

    def test_s610_befund_kein_agentenweg_setzt_den_schalter(self):
        """S-610, Nachbesserung Befund 1 (Vorgabe 03.12. (b), zweiter Teil): `platforms.retro_kaskade.ein` setzt nur, wer plattformschalter.json schreibt, der
        Gründer im Terminal. Weder laufzeit/konfiguration.json (`konfiguration_setzen`, als eigener Schlüssel oder unter `platforms`), noch ein Schlüssel in
        model/platforms.yaml (ein Pull Request, `mischen`: die Datei gewinnt), noch ein Werkzeug, eine Handlung eines Dauerauftrags oder ein Befehl der CLI."""
        # S-1644: Ausgeliefert ist der Schalter an; geprüft wird mit einer Datei ohne `ein`, sonst wäre ein Einschalten auf fremdem Weg nicht zu sehen.
        aus = {"massnahme_beleg": True}
        with tempfile.TemporaryDirectory() as ordner:
            (Path(ordner) / plattformschalter.NAME).write_text(json.dumps({"retro_kaskade": aus, "detail_leserechte": []}), encoding="utf-8")
            # Pull Request auf model/platforms.yaml: der gleichnamige Schlüssel fällt in `mischen`, die Datei gewinnt.
            gemischt = plattformschalter.mischen({"a": 1, retro_kaskade.SCHALTER: {"ein": True}}, ordner)
        self.assertEqual(gemischt[retro_kaskade.SCHALTER], aus)
        self.assertFalse(retro_kaskade.ein({"platforms": gemischt}))
        # laufzeit/konfiguration.json über `konfiguration_setzen`: schlägt nicht in `platforms` durch.
        self.schalten(**aus)
        kern.konfiguration_setzen(**{retro_kaskade.SCHALTER: {"ein": True}, "platforms": {retro_kaskade.SCHALTER: {"ein": True}}})
        self.assertEqual(kern.konfiguration()[retro_kaskade.SCHALTER], {"ein": True}, "Gegenprobe: der Wert steht in konfiguration.json")
        self.assertFalse(retro_kaskade.ein(kern.modell()), "konfiguration.json schaltet die Kaskade nicht ein")
        # Wirkung im Takt: auch über Schnitt + FRIST_MIN hinaus keine Marke der Kaskade.
        self.grundlinie()
        self.daten = self.zwei_ziele_abgeschlossen()
        for minuten in (1, retro_kaskade.FRIST_MIN + 1):
            self.takt_anlegen(self.schnitt + timedelta(minutes=minuten))
        with kern.lesen() as db:
            marken = [z["schluessel"] for z in db.execute("SELECT schluessel FROM takt_versuche ORDER BY rowid")]
        self.assertEqual([s for s in marken if s.startswith((f"{retro_kaskade.MARKE}Z-", retro_kaskade.NACHTRAG_MARKE, retro_kaskade.ZIEL_MARKE))], [])
        self.assertNotIn(retro_kaskade.BEGINN, marken)
        self.assertEqual(self.nachweise("retro.entfallen"), [])
        # Kein Werkzeug, keine Handlung eines Dauerauftrags und kein Befehl der CLI nennt den Schalter oder schreibt die Datei des Gründers.
        for name in profile.PLATTFORMEN:
            for f in importlib.import_module(name).WERKZEUGE:
                text = json.dumps(f.werkzeug, ensure_ascii=False)
                self.assertNotIn(plattformschalter.NAME, text, f"{name}.{f.werkzeug['name']}")
                self.assertNotIn(f'"{retro_kaskade.SCHALTER}"', text, f"{name}.{f.werkzeug['name']}")
        self.assertNotIn(retro_kaskade.SCHALTER, json.dumps(sorted(dauerauftrag.HANDLUNGEN), ensure_ascii=False))
        cli_text = (PLATTFORMEN_ORDNER / "cli.py").read_text(encoding="utf-8")
        self.assertNotIn(plattformschalter.NAME, cli_text, "kein Befehl schreibt plattformschalter.json")
        self.assertNotIn("plattformschalter", cli_text, "kein Befehl liest oder setzt die Schalter der Plattform")


class Ausgang(KaskadeTest):
    """G-30: Ein Ziel mit offenem Muss nach seiner Planung bekommt einen Ausgang mit Frist."""

    def frist(self, wert):
        modell = kleines_modell()
        modell["platforms"][ziel_ausgang.SCHLUESSEL] = wert
        schreibe_json(self.home / "laufzeit" / "modell.json", modell)

    def ausgang(self, ziel):
        with self.als("stabs-agent"):
            return self.ok(backlog.lesen(ziel))["ausgang"]

    def pruefen(self, zeit):
        with mock.patch.object(kern, "jetzt", return_value=zeit), self.als(None):
            return ziel_ausgang.pruefen(kern.modell())

    def test_ausgang_mit_frist(self):
        daten = self.zwei_ziele_abgeschlossen()
        zb = daten["zb"]
        self.frist(60)
        self.assertIsNone(self.ausgang(daten["za"]), "abgenommen")
        aus = self.ausgang(zb)
        ende = kern.zeit_lesen(self.zeile("SELECT geaendert FROM planungen WHERE id = ?", daten["p"])["geaendert"]) + timedelta(minutes=60)
        self.assertEqual(aus, {"planung": daten["p"], "muss_offen": [f"{zb}:k1"], "ausgaenge": ["nachplanen", "trotz_abnehmen", "verwerfen"],
                               "frist": ende.isoformat(timespec="seconds"), "ueberfaellig": False, "code": "frist_laeuft"})
        self.assertEqual(self.pruefen(ende - timedelta(seconds=1)), [])
        self.assertEqual(self.pruefen(ende), [zb])
        takt._alte_versuche_entfernen([])
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertEqual(self.pruefen(ende + timedelta(days=1)), [], "einmal je Ziel und Planung")
        with kern.lesen() as db:
            self.assertFalse([s for s in backlog.gemeldet_aktuell(db) if s.startswith(ziel_ausgang.MARKE)], "keine Sperre in Status und Ampel")
        self.assertEqual([e["daten"]["an"] for e in self.nachweise("ziel.ausgang_frist")], [list(ziel_ausgang.MELDEN)])
        self.assertEqual(self.zeile("SELECT status FROM eintraege WHERE id = ?", zb)["status"], "bereit", "die Frist entscheidet nichts")

    def test_ausgang_ohne_wert_keine_frist(self):
        zb = self.zwei_ziele_abgeschlossen()["zb"]
        for wert in (None, 0, -5, True, "60", 1.5):
            self.frist(wert)
            aus = self.ausgang(zb)
            self.assertEqual((aus["frist"], aus["ueberfaellig"], aus["code"]), ("", False, "frist_ohne_wert"), wert)
            self.assertEqual(self.pruefen(kern.jetzt() + timedelta(days=900)), [])
        self.assertEqual(self.nachweise("ziel.ausgang_frist"), [])

    def test_ausgang_nur_mit_offenem_muss(self):
        zb = self.zwei_ziele_abgeschlossen()["zb"]
        self.frist(60)
        self.ziel_messen(zb)
        self.assertIsNone(self.ausgang(zb))
        self.assertEqual(self.pruefen(kern.jetzt() + timedelta(days=1)), [])

    def test_ausgang_endet_mit_der_entscheidung(self):
        zb = self.zwei_ziele_abgeschlossen()["zb"]
        self.frist(60)
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", zb, "Muss nicht erreicht"))
        self.assertIsNone(self.ausgang(zb))
        self.assertEqual(self.pruefen(kern.jetzt() + timedelta(days=1)), [])



class S613FeatureAusgang(KaskadeTest):
    """S-613 (N-12 Teil 2, erster Teil): Ein Feature mit dauerhaft unerfülltem Muss bekommt einen Ausgang mit Frist, wie das Ziel in S-611."""

    def setUp(self):
        super().setUp()
        self.z = self.ziel_bereit()
        self.f = self.feature_bereit(self.z)
        self.s = self.story_abgenommen(self.f)

    def messen(self, status):
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", self.f, "f1", status, "Messung im Test"))

    def frist(self, wert):
        modell = kleines_modell()
        modell["platforms"][ziel_ausgang.FEATURE_SCHLUESSEL] = wert
        schreibe_json(self.home / "laufzeit" / "modell.json", modell)

    def ausgang(self):
        with self.als("stabs-agent"):
            return self.ok(backlog.lesen(self.f))["ausgang"]

    def pruefen(self, zeit):
        with mock.patch.object(kern, "jetzt", return_value=zeit), self.als(None):
            return ziel_ausgang.feature_pruefen(kern.modell())

    def test_s613_feature_ausgang_ohne_wert_offen_gezeigt(self):
        self.assertIsNone(self.ausgang(), "ohne nicht erfülltes Muss kein Ausgang")
        self.messen("nicht_erfuellt")
        aus = self.ausgang()
        self.assertEqual((aus["feature"], aus["muss_offen"], aus["ausgaenge"], aus["frist"], aus["ueberfaellig"], aus["code"]),
                         (self.f, [f"{self.f}:f1"], ["nachplanen", "verwerfen"], "", False, "frist_ohne_wert"))
        self.assertEqual(self.zeile("SELECT status FROM eintraege WHERE id = ?", self.f)["status"], "bereit")

    def test_s613_feature_ausgang_mit_frist_einmal_gemeldet(self):
        self.messen("nicht_erfuellt")
        self.frist(60)
        aus = self.ausgang()
        ende = kern.zeit_lesen(aus["seit"]) + timedelta(minutes=60)
        self.assertEqual((aus["frist"], aus["code"]), (ende.isoformat(timespec="seconds"), "frist_laeuft"))
        self.assertEqual(self.pruefen(ende - timedelta(seconds=1)), [])
        self.assertEqual(self.pruefen(ende), [self.f])
        self.assertEqual(self.pruefen(ende + timedelta(days=1)), [], "einmal je Feature und seit")
        self.assertEqual([e["daten"]["an"] for e in self.nachweise("feature.ausgang_frist")], [["gruender", kern.STAB_AGENT, "einheit-a-po"]])
        with kern.lesen() as db:
            self.assertFalse([s for s in backlog.gemeldet_aktuell(db) if s.startswith(ziel_ausgang.MARKE)], "keine Sperre")
        self.assertEqual(self.zeile("SELECT status FROM eintraege WHERE id = ?", self.f)["status"], "bereit", "die Frist entscheidet nichts")

    def test_s613_negativ_ungueltiger_wert_keine_frist(self):
        self.messen("nicht_erfuellt")
        for wert in (None, 0, -5, True, "60", 1.5):
            self.frist(wert)
            aus = self.ausgang()
            self.assertEqual((aus["frist"], aus["ueberfaellig"], aus["code"]), ("", False, "frist_ohne_wert"), wert)
            self.assertEqual(self.pruefen(kern.jetzt() + timedelta(days=900)), [])
        self.assertEqual(self.nachweise("feature.ausgang_frist"), [])

    def test_s613_negativ_erfuellt_beendet_den_ausgang(self):
        self.messen("nicht_erfuellt")
        self.frist(60)
        self.messen("erfuellt")
        self.assertIsNone(self.ausgang())
        self.assertEqual(self.pruefen(kern.jetzt() + timedelta(days=1)), [])


class S613Verwerfen(KaskadeTest):
    """S-613 (N-12 Teil 2, zweiter Teil): Verwerfen lässt kein gemessenes Zielkriterium ohne Träger offen."""

    def setUp(self):
        super().setUp()
        self.z = self.ziel_bereit()
        self.f = self.feature_bereit(self.z)
        self.s = self.story_bereit(self.f)
        self.assertEqual(self.planung_von(self.f)["status"], "freigegeben")

    def gemessen(self):
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET misst = 'Architekt', ort = 'aussenschritt' WHERE eintrag = ? AND schluessel = 'k1'", (self.z,))

    def verwerfen(self, eintrag):
        with self.als(None):
            return backlog.verwerfen_mensch("gruender", eintrag, "Grund im Test")

    def status(self, eintrag):
        return self.zeile("SELECT status FROM eintraege WHERE id = ?", eintrag)["status"]

    def test_verwerfen_laesst_kein_kriterium_offen(self):
        self.gemessen()
        antwort = self.nein(self.verwerfen(self.f), "zielkriterium_ohne_traeger")
        self.assertEqual(antwort["daten"]["kriterien"], [f"{self.z}:k1"])
        self.assertEqual((self.status(self.f), self.status(self.s)), ("bereit", "bereit"))
        self.assertIsNone(self.zeile("SELECT 1 FROM verwerfungen"))
        self.assertIsNone(self.zeile("SELECT 1 FROM verwerfungen_vorgemerkt"), "auch keine Vormerkung")

    def test_s613_ziel_selbst_verwerfen_bleibt_der_ausweg(self):
        self.gemessen()
        self.ok(self.verwerfen(self.z))
        self.assertEqual((self.status(self.z), self.status(self.f)), ("verworfen", "verworfen"))

    def test_s613_zurueckgestellt_oder_erfuellt_verwerfen_geht(self):
        self.gemessen()
        with kern.transaktion() as db:
            db.execute("INSERT INTO kriterium_zurueckgestellt (planung, kriterium, grund, mensch, ts) VALUES (?, ?, 'Test', 'gruender', ?)",
                       (self.planung_von(self.f)["id"], f"{self.z}:k1", kern.jetzt_iso()))
        self.ok(self.verwerfen(self.f))

    def test_s613_erfuellt_verwerfen_geht(self):
        self.gemessen()
        self.ziel_messen(self.z)
        self.ok(self.verwerfen(self.f))

    def test_s613_ohne_messweg_aussen_wie_bisher(self):
        self.ok(self.verwerfen(self.f))

    def test_s613_story_traegt_kein_zielkriterium(self):
        self.gemessen()
        self.ok(self.verwerfen(self.s))
        self.assertEqual(self.status(self.f), "bereit")


class S612Etappenfolge(KaskadeTest):
    """S-612 (N-12 Teil 1): Ein Feature wird nur in Etappenfolge abgenommen, und eine Planung schließt nicht ohne Zielmessschritte. Ziel z mit Feature f1 in
    Etappe 1 und f2 in der letzten Etappe (ETAPPEN), je eine Story über den echten Weg. Das Zielkriterium k1 misst der Architekt, gesetzt nach der Freigabe
    wie in S613Verwerfen; Etappe 1 beginnt also nicht als letzte, und ein Zielmessschritt entsteht erst zu Beginn der letzten."""
    ETAPPEN = 2

    def setUp(self):
        super().setUp()
        self.z = self.ziel_bereit()
        self.p = self.planung_offen(etappen=self.ETAPPEN)
        with self.als("einheit-a-po"):
            self.f1, self.f2 = (self.ok(backlog.eintrag_anlegen("feature", "Feature", "Nutzer", "Nutzen", "Lücke", "hoch", parent=self.z, etappe=e, teams=["A1"]))["id"]
                                for e in ("1", str(self.ETAPPEN)))
            for f in (self.f1, self.f2):
                self.ok(backlog.kriterium_setzen(f, "f1", "m", "zahl"))
                self.traeger_setzen(f)
                self.ok(backlog.bereit_setzen(f))
        self.einheiten_fertig(self.p)
        self.s1, self.s2 = self.story_eingeplant(self.p, self.f1, 1), self.story_eingeplant(self.p, self.f2, self.ETAPPEN)
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET misst = 'Architekt', ort = 'aussenschritt' WHERE eintrag = ? AND schluessel = 'k1'", (self.z,))

    def abnehmen(self, feature):
        with self.als("einheit-a-po"):
            return backlog.abnehmen(feature, messungen=self.feature_messungen(feature))

    def status(self, kennung):
        return self.zeile("SELECT status FROM eintraege WHERE id = ?", kennung)["status"]

    def zielschritte(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT id, faellig FROM aussenschritte WHERE art = 'messung' AND bezug = ? AND kriterium = ? ORDER BY rowid",
                                                (self.z, f"{self.z}:k1"))]

    def verwerfen_spaeter(self):
        """Gruender verwirft f2 samt Story: Die aktive Etappe 1 ist danach die letzte mit Arbeit, ohne als letzte begonnen zu haben."""
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", self.f2, "Die spätere Etappe entfällt"))
        self.assertEqual((self.status(self.f2), self.status(self.s2), self.planung_von(self.z)["aktive_etappe"]), ("verworfen", "verworfen", 1))
        self.assertEqual(self.zielschritte(), [])

    def test_feature_abnahme_ausser_folge(self):
        """Negativ: Die Story von f2 ist abgenommen, Etappe 1 läuft noch. Die Abnahme von f2 verweigert und ändert nichts; die Weigerung nennt den Stand der
        Etappe davor mit der Zahl aus E7-a. In Folge gehen beide Abnahmen, der Zielmessschritt entsteht zu Beginn der letzten Etappe, am Schluss kein zweiter."""
        self.story_durch(self.s2)
        self.assertEqual(self.planung_von(self.z)["aktive_etappe"], 1)
        daten = self.nein(self.abnehmen(self.f2), "feature_ausser_etappenfolge")["daten"]
        self.assertEqual((daten["id"], daten["planung"], daten["etappe"], daten["aktive_etappe"]), (self.f2, self.p, self.ETAPPEN, 1))
        self.assertTrue(daten["etappen"] and daten["etappen"][0].startswith(f"{self.p} Etappe 1 · Stories abgenommen 0 von 1 · Abschlusskriterien"), daten)
        self.assertEqual(len(daten["etappen"]), self.ETAPPEN - 1, "je Etappe von der aktiven bis vor die des Features eine Zeile")
        self.assertEqual(self.status(self.f2), "bereit")
        self.assertNotIn(self.f2, [e["daten"]["id"] for e in self.nachweise("backlog.abnehmen")])
        self.assertEqual(self.zielschritte(), [])
        self.story_durch(self.s1)
        self.ok(self.abnehmen(self.f1))
        self.assertEqual(self.planung_von(self.z)["aktive_etappe"], self.ETAPPEN)
        self.assertEqual([s["faellig"] for s in self.zielschritte()], [f"{self.p}/E{self.ETAPPEN}"])
        self.ok(self.abnehmen(self.f2))
        self.assertEqual(self.planung_von(self.z)["status"], "abgeschlossen")
        self.assertEqual(len(self.zielschritte()), 1, "am Schluss kein zweiter")
        self.assertNotIn("zielmessschritte", self.nachweise("planung.abgeschlossen")[-1]["daten"])

    def test_s612_takt_weckt_den_e_po_erst_in_folge(self):
        """Außer Etappenfolge weckt der Takt den E-PO nicht zur Abnahme (sie verweigerte); in Folge weckt er ihn je Feature, sobald es an der Reihe ist."""
        def geweckt():
            return [a["gegenstand"] for a in takt.faellige_arbeit()[0] if a["art"] == "feature_abnahme"]

        self.story_durch(self.s2)
        self.assertEqual(geweckt(), [])
        self.story_durch(self.s1)
        self.assertEqual(geweckt(), [self.f1])
        self.ok(self.abnehmen(self.f1))
        self.assertEqual(geweckt(), [self.f2])

    def test_planung_schliesst_nicht_ohne_zielschritte(self):
        """Negativ: Nach dem Verwerfen von f2 schließt die Abnahme von f1 die Planung. Kann die Plattform den fehlenden Zielmessschritt dabei nicht anlegen,
        verweigert sie; Feature und Planung bleiben, wie sie waren. Danach, mit dem Messschritt, schließt sie."""
        self.verwerfen_spaeter()
        self.story_durch(self.s1)
        with mock.patch.object(planung, "_messungen_anlegen", return_value=[]):
            daten = self.nein(self.abnehmen(self.f1), "planung_ohne_zielmessschritte")["daten"]
        self.assertEqual((daten["planung"], daten["kriterien"]), (self.p, [f"{self.z}:k1"]))
        self.assertEqual((self.status(self.f1), self.planung_von(self.z)["status"], self.planung_von(self.z)["aktive_etappe"]), ("bereit", "freigegeben", 1))
        self.assertEqual((self.nachweise("planung.abgeschlossen"), self.zielschritte()), ([], []))
        self.ok(self.abnehmen(self.f1))
        self.assertEqual(self.planung_von(self.z)["status"], "abgeschlossen")
        self.assertEqual(len(self.zielschritte()), 1)

    def test_s612_fehlender_zielmessschritt_entsteht_vor_dem_schluss(self):
        """Begann die letzte Etappe nicht als letzte, legt die Plattform den Zielmessschritt beim Schluss an, wie zu Beginn der letzten Etappe, und nennt ihn
        im Nachweis des Abschlusses."""
        self.verwerfen_spaeter()
        self.story_durch(self.s1)
        self.ok(self.abnehmen(self.f1))
        schritte = self.zielschritte()
        self.assertEqual([s["faellig"] for s in schritte], [f"{self.p}/E1"])
        self.assertEqual(self.planung_von(self.z)["status"], "abgeschlossen")
        self.assertEqual(self.nachweise("planung.abgeschlossen")[-1]["daten"]["zielmessschritte"], [schritte[0]["id"]])
        with kern.lesen() as db:
            self.assertEqual(planung.zielmessschritte_fehlen(db, planung._planung(db, self.p)), [])


class S612LeereEtappe(S612Etappenfolge):
    """S-612, Lauffähigkeit: dieselben Fälle mit einer leeren Etappe 2 dazwischen. Sie hält weder die Abnahme in Folge noch den Schluss an."""
    ETAPPEN = 3


class S612BefundVerklemmung(KaskadeTest):
    """S-612, Nachbesserung (Befund 1): Wartet eine offene Story bis zur aktiven Etappe auf die Abnahme eines Features, dessen letzte Etappe später liegt
    (Überlauf einer Story, Kante auf ein Feature einer späteren Etappe), sperrt das Tor der Etappenfolge die Abnahme nicht; sonst hielte die wartende Story
    ihre Etappe für immer. Ohne solche Story bleibt die Sperre."""

    def setUp(self):
        super().setUp()
        self.z = self.ziel_bereit()
        self.p = self.planung_offen(etappen=2)

    def feature(self, einheit_po, team, etappe):
        with self.als(einheit_po):
            fid = self.ok(backlog.eintrag_anlegen("feature", "Feature", "Nutzer", "Nutzen", "Lücke", "hoch", parent=self.z, etappe=etappe, teams=[team]))["id"]
            self.ok(backlog.kriterium_setzen(fid, "f1", "m", "zahl"))
            self.traeger_setzen(fid)
            self.ok(backlog.bereit_setzen(fid))
        return fid

    def story(self, feature, team, etappe):
        """Story im ersten Sprint des Teams in dieser Etappe, wie `story_eingeplant`, für jedes Team."""
        daten = kern.modell()["teams"][team]
        with self.als(daten["umsetzung"][0]):
            sid = self.ok(backlog.eintrag_anlegen("story", parent=feature, **TEXT))["id"]
        with self.als(daten["po_agent"]):
            self.ok(backlog.kriterium_setzen(sid, "s1", "m", "urteil"))
            self.traeger_setzen(sid)
            self.ok(backlog.bereit_setzen(sid))
            with kern.lesen() as db:
                sprints = [s["id"] for s in planung._sprints(db, self.p, team) if s["etappe"] == etappe]
            self.ok(planung.story_einplanen(sid, sprints[0] if sprints else self.ok(planung.sprint_anlegen(self.p, etappe, team=team))["id"]))
        return sid

    def durch(self, story, team):
        daten = kern.modell()["teams"][team]
        self.story_berichtet(agent=daten["umsetzung"][0], story=story)
        with self.als(daten["teamcoach_agent"]):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als(daten["po_agent"]):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))

    def abnehmen(self, feature, einheit_po="einheit-a-po"):
        with self.als(einheit_po):
            return backlog.abnehmen(feature, messungen=self.feature_messungen(feature))

    def letzte(self, feature):
        with kern.lesen() as db:
            return planung._feature_lage(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (feature,)).fetchone())[1]

    def kante(self, von, nach):
        import ablaufgraph
        with kern.transaktion() as db:
            ablaufgraph.kante_setzen(db, von, nach, "plattform")

    def geweckt(self):
        return [a["gegenstand"] for a in takt.faellige_arbeit()[0] if a["art"] == "feature_abnahme"]

    def test_s612_befund_abhaengigkeit_mit_ueberlauf_verklemmt_nicht(self):
        """Das Szenario des Befunds: fa (A, Etappe 1) hängt angenommen von fb (Q, Etappe 1) ab, die Story von fb liegt in einem Sprint von Etappe 2. Ist sie
        abgenommen, nimmt der E-PO von Q fb in Etappe 1 ab; danach läuft fa, und die Planung schließt."""
        fa, fb = self.feature("einheit-a-po", "A1", "1"), self.feature("einheit-q-po", "Q1", "1")
        with self.als("einheit-a-po"):
            anfrage = self.ok(planung.abhaengigkeit_anfragen(fa, fb, "braucht fb"))["id"]
        with self.als("einheit-q-po"):
            self.ok(planung.abhaengigkeit_annehmen(anfrage))
        self.einheiten_fertig(self.p)
        sa, sb1 = self.story(fa, "A1", 1), self.story(fb, "Q1", 1)
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        self.durch(sb1, "Q1")
        sb = self.story(fb, "Q1", 1)  # nachgeplant: Der Sprint von Q1 in Etappe 1 ist abgeschlossen, die Story läuft in Etappe 2 über
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT etappe_sprint FROM eintraege WHERE id = ?", (sb,)).fetchone()[0], "2")
        self.assertEqual((self.letzte(fb), self.planung_von(self.z)["aktive_etappe"]), (2, 1), "Überlauf: fb reicht in Etappe 2")
        self.durch(sb, "Q1")
        with kern.lesen() as db:
            self.assertEqual(planung.feature_abhaengig_offen(db, sa), [fb])
        self.assertIn(fb, self.geweckt(), "der Takt weckt den E-PO zur Abnahme")
        self.ok(self.abnehmen(fb, "einheit-q-po"))
        self.assertEqual(self.zeile("SELECT status FROM eintraege WHERE id = ?", fb)["status"], "abgenommen")
        self.durch(sa, "A1")
        self.ok(self.abnehmen(fa))
        self.assertEqual(self.planung_von(self.z)["status"], "abgeschlossen")

    def test_s612_befund_kante_auf_spaeteres_feature_verklemmt_nicht(self):
        """Eine ausdrückliche Kante feature:f2 → story:s1: s1 (Etappe 1) wartet auf f2 (Etappe 2). Nach der Story von f2 nimmt der E-PO f2 in Etappe 1 ab."""
        f1, f2 = self.feature("einheit-a-po", "A1", "1"), self.feature("einheit-a-po", "A1", "2")
        self.einheiten_fertig(self.p)
        s1, s2 = self.story(f1, "A1", 1), self.story(f2, "A1", 2)
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        self.kante(f"feature:{f2}", f"story:{s1}")
        self.durch(s2, "A1")
        self.assertEqual(self.planung_von(self.z)["aktive_etappe"], 1)
        self.ok(self.abnehmen(f2))
        self.durch(s1, "A1")
        self.ok(self.abnehmen(f1))
        self.assertEqual(self.planung_von(self.z)["status"], "abgeschlossen")

    def test_s612_befund_negativ_wartende_spaeter_haelt_die_sperre(self):
        """Negativ: Wartet nur eine Story einer späteren Etappe auf f2, verklemmt nichts; die Sperre bleibt, die Weigerung ändert nichts, der Takt weckt nicht."""
        f1, f2, f3 = (self.feature("einheit-a-po", "A1", e) for e in ("1", "2", "2"))
        self.einheiten_fertig(self.p)
        s1, s2, s3 = self.story(f1, "A1", 1), self.story(f2, "A1", 2), self.story(f3, "A1", 2)
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        self.kante(f"feature:{f2}", f"story:{s3}")
        self.durch(s2, "A1")
        self.assertEqual(self.geweckt(), [])
        daten = self.nein(self.abnehmen(f2), "feature_ausser_etappenfolge")["daten"]
        self.assertEqual((daten["etappe"], daten["aktive_etappe"]), (2, 1))
        self.assertEqual(self.zeile("SELECT status FROM eintraege WHERE id = ?", f2)["status"], "bereit")
        self.durch(s1, "A1")
        self.ok(self.abnehmen(f1))
        self.assertEqual(self.planung_von(self.z)["aktive_etappe"], 2)
        self.ok(self.abnehmen(f2))

    def test_s612_befund_negativ_wartende_am_ende_haelt_die_sperre(self):
        """Negativ: Ist die wartende Story verworfen, wartet niemand mehr; die Sperre bleibt."""
        f1, f2 = self.feature("einheit-a-po", "A1", "1"), self.feature("einheit-a-po", "A1", "2")
        self.einheiten_fertig(self.p)
        s1, s2 = self.story(f1, "A1", 1), self.story(f2, "A1", 2)
        s1b = self.story(f1, "A1", 1)
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        self.kante(f"feature:{f2}", f"story:{s1b}")
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", s1b, "entfällt"))
        self.durch(s2, "A1")
        self.nein(self.abnehmen(f2), "feature_ausser_etappenfolge")


class Plattformschalter(KaskadeTest):
    """Schalter als Daten der Plattform; fehlend oder ungültig heißt streng."""
    STRENG = {"retro_kaskade": {"massnahme_beleg": True, "frist_wochenschnitte": "ungueltig"}, "detail_leserechte": []}

    def test_ausgelieferte_datei(self):
        # S-1665: Im Quellstand der liefernden Firma (nur dort liegt internes Dokument) stehen die zwei Prüfer, in Paket und öffentlicher Fassung ist die Liste leer.
        quellstand = (Path(PLATTFORMEN_ORDNER).parent / "oeffentlich" / "zuordnung.tsv").is_file()
        leser = ["qs-pruefer-1", "qs-pruefer-2"] if quellstand else []
        an = {s: {"ein": True} for s in (plattformschalter.WARTEFRIST, plattformschalter.ROLLE_WECKEN, plattformschalter.SCHWELLE_B,  # S-1199
                                         plattformschalter.AUSSEN_ARCHITEKT)}  # S-1648, Freigabe A-972
        an[plattformschalter.ZAHL_AB] = "2027-01-08T00:00:00+00:00"  # S-1648, Freigabe A-972
        kaskade = {"massnahme_beleg": True, "ein": True, "lehren_einheit": True}  # S-1644, Freigabe A-897; ohne `frist_wochenschnitte`
        self.assertEqual(plattformschalter.laden(PLATTFORMEN_ORDNER), {"retro_kaskade": kaskade, "detail_leserechte": leser, **an})

    def test_gesetzte_werte_gelten_und_die_datei_geht_vor(self):
        werte = {"retro_kaskade": {"ein": False, "massnahme_beleg": False, "frist_wochenschnitte": 2}, "detail_leserechte": ["qs-pruefer-1"]}
        with tempfile.TemporaryDirectory() as ordner:
            (Path(ordner) / plattformschalter.NAME).write_text(json.dumps(werte), encoding="utf-8")
            self.assertEqual(plattformschalter.mischen({"a": 1, "detail_leserechte": ["x"]}, ordner), {"a": 1, **werte})

    def test_negativ_fehlend_oder_ungueltig_ist_streng(self):
        gut = '{"retro_kaskade": {"massnahme_beleg": false}, "detail_leserechte": ["qs-pruefer-1"]'
        with tempfile.TemporaryDirectory() as ordner:
            self.assertEqual(plattformschalter.mischen({}, ordner), self.STRENG)  # Datei fehlt: keine Zahl-Regel
            self.assertIs(kern.zahl_nur_messlauf("2000-01-01T00:00:00+00:00", {"platforms": plattformschalter.mischen({}, ordner)}), False)
            for text in ("{}", '{"retro_kaskade": [], "detail_leserechte": "a"}', '{"retro_kaskade": {"massnahme_beleg": "false"}, "detail_leserechte": [1]}',
                         '{"retro_kaskade": {"ein": 1}}', '{"retro_kaskade": {"fremd": true}}'):
                with self.subTest(text=text):  # Gegenfall S-1737: gültiges Objekt ohne den Zeitpunkt, die Zahl-Regel bleibt aus
                    (Path(ordner) / plattformschalter.NAME).write_text(text, encoding="utf-8")
                    self.assertEqual(plattformschalter.laden(ordner), self.STRENG)
            unlesbar = {**self.STRENG, plattformschalter.ZAHL_AB: plattformschalter.ZAHL_AB_UNLESBAR}
            an = gut + ', "wartefrist_auswerten": {"ein": true}'
            for text in ("", "[]", "1", "null", '"a"', "kaputt", an, an + ', "fremd": 1}', gut + ', "detail_leserechte": ["b"]}', "[" * 100000):
                with self.subTest(ganz_ungueltig=text[:80]):  # S-1737 (a): übrige Schalter aus, die Zahl-Regel für alle
                    (Path(ordner) / plattformschalter.NAME).write_text(text, encoding="utf-8")
                    self.assertEqual(plattformschalter.laden(ordner), unlesbar)
                    self.assertIs(kern.zahl_nur_messlauf("2000-01-01T00:00:00+00:00", {"platforms": plattformschalter.mischen({}, ordner)}), True)
            (Path(ordner) / plattformschalter.NAME).write_bytes(b"\xff\xfe")
            self.assertEqual(plattformschalter.laden(ordner), unlesbar)
            (Path(ordner) / plattformschalter.NAME).unlink()
            (Path(ordner) / plattformschalter.NAME).mkdir()  # da, aber nicht lesbar
            self.assertEqual(plattformschalter.laden(ordner), unlesbar)
            (Path(ordner) / plattformschalter.NAME).rmdir()
            (Path(ordner) / plattformschalter.NAME).write_text('{"retro_kaskade": {}, "detail_leserechte": []}', encoding="utf-8")
            self.assertEqual(plattformschalter.laden(ordner)["retro_kaskade"], {"massnahme_beleg": True})
        with self.assertRaises(kern.Verweigert) as fehler:
            retro_kaskade.frist_pruefen({"platforms": self.STRENG}, "2099-01-01")
        self.assertEqual(fehler.exception.grund, "konfiguration_ungueltig")
        self.assertTrue(retro_kaskade.belegpflicht({"platforms": self.STRENG}))


if __name__ == "__main__":
    import unittest
    unittest.main()
