"""S-472 (Z-38 A-k23 Teil 6, OPL-39; E-31, D-2): Meldung sofort an den Bediener, Frist aus den Daten, Wartezustand der Story als Daten, Signal im Lagebild, und
das Ende des Außenschritts weckt die Story selbst. Das Wecken am Ende (`ende_weckt`) tat der Takt schon vorher (`takt._aussen_frisch`, 0.13.0, Block 1); hier
ist es für k1 belegt, samt Abschluss durch den Architekten. Auf den Architekten wartet ein Schritt auf drei Wegen (`aussen.bediener_wirksam`): Er hat ihn
begonnen, er misst das Kriterium einer Messung der Plattform, oder die Zeile nennt ihn als Bediener (heute nur als Daten, ohne Schreibweg)."""
import copy
import importlib
import inspect
import json
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, schreibe_json
from test_go import GoTest

import architekt_lage
import aussen
import backlog
import is_alive
import is_alive_wecken
import kern
import menschwarten
import plattformschalter
import profile
import takt
import uebergaenge_warten

STAB = "stabs-agent"
ARCHITEKT = "unternehmensarchitekt"


class Grundlage(FirmaTest):
    def schritt(self, bediener="gruender", art="probe"):
        """Ein Außenschritt an einer gezogenen Story. Den Bediener Architekt kennt `aussenschritt_anlegen` nicht; die Zeile trägt ihn nur als Daten."""
        story, _ = self.story_gezogen()
        with self.als("a1-autor-1"):
            kennung = self.ok(aussen.aussenschritt_anlegen(art, story, "Probe von außen", "Log", wirkung="keine"))["id"]
        self.start = kern.jetzt()
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET bediener = ?, erstellt = ? WHERE id = ?", (bediener, self.start.isoformat(timespec="seconds"), kennung))
        return story, kennung

    def durchgang(self, minuten):
        with mock.patch.object(kern, "jetzt", return_value=self.start + timedelta(minutes=minuten)):
            takt._aussen_erinnern(kern.modell())

    def post(self, kennung):
        with kern.lesen() as db:
            return [(z["an"], z["code"], z["decke"]) for z in db.execute(
                "SELECT an, code, decke FROM nachrichten WHERE vorgang IN (?, ?) ORDER BY rowid", (kennung, f"aussen_frist:{kennung}"))]

    def mit_daten(self, **bediener):
        daten = copy.deepcopy(uebergaenge_warten.laden())
        daten["frist_je_bediener"].update(bediener)
        return mock.patch.object(uebergaenge_warten, "laden", return_value=daten)

    def lage(self, minuten=0):
        with self.als(None), mock.patch.object(kern, "jetzt", return_value=self.start + timedelta(minutes=minuten)):
            return architekt_lage.daten()

    def alle_wege(self, minuten):
        """S-472, Nachbesserung: jeder Weg, auf dem der Takt zu Wartendem meldet oder eskaliert: Außenschritte, Wartefristen, Is-alive."""
        with mock.patch.object(kern, "jetzt", return_value=self.start + timedelta(minutes=minuten)):
            m = kern.modell()
            takt._aussen_erinnern(m)
            takt._wartefrist_auswerten(m)
            is_alive_wecken.reagieren(m, takt._naechster_akteur, [], [], [])

    def an_stab(self):
        """Alle Nachrichten an den Stab, gleich von wem und zu welchem Vorgang."""
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = ?", (STAB,)).fetchone()[0]


SOFORT_GRUENDER = ("gruender", "info.system.notice", "auto")
STAB_ESKALATION = (STAB, "escalation.raise", "ask")


class Gruender(Grundlage):
    def test_sofort_eine_meldung(self):
        _, kennung = self.schritt()
        for _ in range(2):
            self.durchgang(0)
        self.assertEqual(self.post(kennung), [SOFORT_GRUENDER], "im ersten Durchgang, genau einmal")
        self.assertEqual({k: self.letzter("takt.aussen_gemeldet")["daten"][k] for k in ("id", "stufe", "an")}, {"id": kennung, "stufe": "sofort", "an": "gruender"})

    def test_frist_eskaliert_einmal_an_den_stab(self):
        _, kennung = self.schritt()
        frist = uebergaenge_warten.bediener_frist("gruender")
        self.assertEqual(frist, (1440, "eskalieren"))
        self.durchgang(0)  # die Frist zählt ab der ersten Meldung
        self.durchgang(frist[0] - 1)
        self.assertNotIn(STAB_ESKALATION, self.post(kennung))
        for _ in range(2):
            self.durchgang(frist[0])
        self.assertEqual(self.post(kennung).count(STAB_ESKALATION), 1)

    def test_frist_kommt_aus_den_daten(self):
        _, kennung = self.schritt()
        with self.mit_daten(gruender={"frist_min": 5, "bei_ablauf": "eskalieren"}):
            self.durchgang(0)
            self.durchgang(4)
            self.assertNotIn(STAB_ESKALATION, self.post(kennung))
            self.durchgang(5)
        self.assertEqual(self.post(kennung), [SOFORT_GRUENDER, STAB_ESKALATION])

    def test_negativ_nach_beginn_keine_frist(self):
        _, kennung = self.schritt()
        with self.als(None):
            self.ok(aussen.beginnen_mensch("gruender", kennung))
        self.durchgang(1440)
        self.assertNotIn(STAB, [an for an, _, _ in self.post(kennung)])

    def test_negativ_ungueltige_datenzeile_eskaliert_nicht_und_steht_in_der_kette(self):
        _, kennung = self.schritt()
        for zeile in ({"frist_min": 0, "bei_ablauf": "eskalieren"}, {"frist_min": 5, "bei_ablauf": "anders"}, {"frist_min": True, "bei_ablauf": "wecken"},
                      1440, "1440", None, []):
            with self.subTest(zeile=zeile), self.mit_daten(gruender=zeile):
                with self.assertRaises(uebergaenge_warten.UebergangVerweigert):
                    uebergaenge_warten.bediener_frist("gruender")
                self.durchgang(1440)
                with kern.lesen() as db:
                    self.assertEqual([e["frist_min"] for e in menschwarten.liste(db)], [700], "die Anzeige nimmt den Standard der Tabelle")
        self.assertNotIn(STAB, [an for an, _, _ in self.post(kennung)])
        self.assertEqual([e["ergebnis"] for e in self.kette() if e["art"] == "takt.aussen_gemeldet" and e["daten"].get("grund") == "frist_ungueltig"], ["REFUSED"])

    def test_negativ_fehlende_tabelle_verweigert_und_haelt_den_takt_nicht_an(self):
        _, kennung = self.schritt()
        daten = copy.deepcopy(uebergaenge_warten.laden())
        del daten["frist_je_bediener"]
        with mock.patch.object(uebergaenge_warten, "laden", return_value=daten):
            with self.assertRaises(uebergaenge_warten.UebergangVerweigert):
                uebergaenge_warten.bediener_frist("gruender")
            self.durchgang(0)
            self.durchgang(1440)
        self.assertNotIn(STAB, [an for an, _, _ in self.post(kennung)])
        self.assertEqual([e["ergebnis"] for e in self.kette() if e["daten"].get("grund") == "frist_ungueltig"], ["REFUSED"])

    def test_negativ_bediener_ohne_zeile_hat_keine_frist(self):
        self.assertIsNone(uebergaenge_warten.bediener_frist("sparring"))

    def test_altbestand_eskaliert_nicht_mit_der_ersten_meldung(self):
        _, kennung = self.schritt()
        self.durchgang(10000)
        self.assertNotIn(STAB_ESKALATION, self.post(kennung), "der Bediener hört eben erst davon")
        self.durchgang(11439)
        self.assertNotIn(STAB_ESKALATION, self.post(kennung))
        self.durchgang(11440)
        self.assertEqual(self.post(kennung).count(STAB_ESKALATION), 1)

    def test_negativ_verworfener_bezug(self):
        story, kennung = self.schritt()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (story,))
        self.durchgang(1440)
        self.assertNotIn(STAB_ESKALATION, self.post(kennung))
        with kern.lesen() as db:
            self.assertEqual(menschwarten.liste(db), [])


class ArchitektEchterWeg(Grundlage):
    """S-472 ohne SQL an der Zeile: Der Messakteur steht am Kriterium, den Schritt legt der Stab über die Schnittstelle an, der Architekt schließt ihn ab."""

    def schritt_zu(self, misst):
        story = self.story_entwurf()
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(story, "s2", "Soll: Die Seite ist verständlich", "urteil", misst=misst))
        with self.als(STAB):
            kennung = self.ok(aussen.aussenschritt_anlegen("messung", story, "Messen", "Wert", wirkung="keine", kriterium=f"{story}:s2"))["id"]
        self.start = kern.jetzt()
        return story, kennung

    def frisch(self):
        with kern.lesen() as db:
            return takt._aussen_frisch(db)

    def test_meldet_sich_beim_architekten_und_weckt_die_story_am_ende(self):
        story, kennung = self.schritt_zu("Architekt")
        an_architekt = (ARCHITEKT, "info.system.notice", "auto")
        with kern.lesen() as db:
            zeile = aussen._laden(db, kennung)
            self.assertEqual((zeile["bediener"], aussen.bediener_wirksam(db, zeile)), ("gruender", ARCHITEKT))
        for minuten, erwartet in ((0, 1), (0, 1), (59, 1), (60, 2), (61, 2)):
            self.durchgang(minuten)
            self.assertEqual(self.post(kennung), [an_architekt] * erwartet, minuten)
        self.assertEqual([(w["kennung"], w["an"]) for w in self.lage(90)["wartet_auf_aussenschritt"]], [(kennung, "architekt")])
        self.assertNotIn(story, self.frisch(), "offen weckt nichts")
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_abschliessen(kennung, notiz="gelesen", status="erfuellt"))
        self.assertEqual(self.frisch().get(story), [kennung])

    def test_negativ_auch_nach_tagen_nichts_an_stab_oder_gruender(self):
        _, kennung = self.schritt_zu("Architekt")
        for minuten in (0, 60, 1440, 2880, 10000):
            self.durchgang(minuten)
        self.assertEqual({an for an, _, _ in self.post(kennung)}, {ARCHITEKT})

    def test_gegenprobe_misst_der_gruender_geht_es_an_ihn(self):
        _, kennung = self.schritt_zu("Gruender")
        self.durchgang(0)
        self.assertEqual(self.post(kennung), [SOFORT_GRUENDER])

    def test_s472_befund_erreichbarer_weg_nie_an_den_stab_ueber_alle_vorgaenge(self):
        """Befund 1 und 3 (Ergänzung): ohne SQL an der Zeile, gezählt ohne Filter nach Vorgang, über alle Wege des Takts."""
        _, kennung = self.schritt_zu("Architekt")
        vorher = self.an_stab()
        for minuten in (0, 60, 1440, 1450, 2880, 10000):
            self.alle_wege(minuten)
        self.assertEqual(self.an_stab(), vorher)
        self.assertEqual({an for an, _, _ in self.post(kennung)}, {ARCHITEKT})


class Architekt(Grundlage):
    def test_sofort_und_zweite_meldung_an_ihn_selbst(self):
        _, kennung = self.schritt(ARCHITEKT)
        self.assertEqual(uebergaenge_warten.bediener_frist("architekt"), (60, "wecken"))
        self.durchgang(0)
        self.assertEqual(self.post(kennung), [(ARCHITEKT, "info.system.notice", "auto")])
        self.durchgang(59)
        self.assertEqual(len(self.post(kennung)), 1)
        for _ in range(2):
            self.durchgang(60)
        self.assertEqual(self.post(kennung), [(ARCHITEKT, "info.system.notice", "auto")] * 2)

    def test_altbestand_zweite_meldung_nicht_mit_der_ersten(self):
        _, kennung = self.schritt(ARCHITEKT)
        self.durchgang(500)
        self.assertEqual(len(self.post(kennung)), 1)
        self.durchgang(560)
        self.assertEqual(len(self.post(kennung)), 2)

    def test_begonnen_und_liegen_gelassen_erinnert_nur_ihn(self):
        story, kennung = self.schritt()  # die Zeile nennt Gruender, begonnen hat der Architekt
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_beginnen(kennung))
        for minuten in (0, 1439, 1500, 2940, 10000):
            self.durchgang(minuten)
        self.assertEqual(self.post(kennung), [(ARCHITEKT, "info.system.notice", "auto")], "einmal nach 24 h, nichts an Stab, E-PO oder Gruender")
        with kern.lesen() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            befund = is_alive.pruefen(db, eintrag, jetzt=self.start + timedelta(days=3))
            zeile = menschwarten.signale(db, self.start + timedelta(days=3))[0]
        self.assertEqual((befund["zustand"], befund["begruendung"]["frist_min"]), ("wartet", None))
        self.assertEqual((zeile["bezug"], zeile["an"], zeile["frist_min"], zeile["frist_ueberschritten"]), (story, "architekt", 700, True))

    def messung(self, misst):
        """Messung der Plattform an einem Feature ohne offene Stories (messbar), zu einem Kriterium mit dem Messakteur `misst`."""
        self.start = kern.jetzt()
        zeit = self.start.isoformat(timespec="seconds")
        with kern.transaktion() as db:
            db.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, team, ersteller, erstellt, geaendert) "
                       "VALUES ('F-90', 'feature', 'f', 'w', 'z', 'k', 'q', 'in_arbeit', 'A1', 'a1-po', ?, ?)", (zeit, zeit))
            db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts, misst) "
                       "VALUES ('F-90', 'k1', 1, 'Wert', 'messung', 'a1-po', ?, ?)", (zeit, misst))
            return aussen.anlegen_intern(db, "messung", "F-90", "messen", "Wert", kriterium="F-90:k1")["id"]

    def test_messung_die_der_architekt_misst_geht_an_ihn(self):
        kennung = self.messung("Architekt")
        for minuten in (0, 0, 59, 60, 10000):
            self.durchgang(minuten)
        self.assertEqual(self.post(kennung), [(ARCHITEKT, "info.system.notice", "auto")] * 2 + [(ARCHITEKT, "info.system.notice", "auto")],
                         "sofort, nach 60 min und die Erinnerung nach 24 h; nie an Stab, E-PO oder Gruender")
        self.assertEqual([(w["bezug"], w["kennung"], w["an"]) for w in self.lage(90)["wartet_auf_aussenschritt"]], [("F-90", kennung, "architekt")])
        with kern.lesen() as db:
            self.assertEqual(menschwarten.stories_warten(db), [], "an einem Feature, keine Story wartet")

    def test_gegenprobe_messung_die_gruender_misst(self):
        kennung = self.messung("Gruender")
        self.durchgang(0)
        self.durchgang(0)
        self.assertEqual(self.post(kennung), [SOFORT_GRUENDER])

    def test_s472_befund_messung_des_architekten_nie_an_den_stab_ueber_alle_vorgaenge(self):
        """Befund 3 (Ergänzung): der erreichbare Messpfad, gezählt ohne Filter nach Vorgang, über alle Wege des Takts."""
        kennung = self.messung("Architekt")
        vorher = self.an_stab()
        for minuten in (0, 60, 1440, 1450, 2880, 10000):
            self.alle_wege(minuten)
        self.assertEqual(self.an_stab(), vorher)
        self.assertEqual({an for an, _, _ in self.post(kennung)}, {ARCHITEKT})

    def misst(self, wer, version):
        with kern.transaktion() as db:
            db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts, misst) "
                       "VALUES ('F-90', 'k1', ?, 'Wert', 'messung', 'a1-po', ?, ?)", (version, kern.jetzt_iso(), wer))

    def frist_post(self, kennung):
        """Nur Meldung und Frist, ohne die Erinnerungen nach 24 und 48 Stunden."""
        with kern.lesen() as db:
            return [(z["an"], z["code"], z["decke"]) for z in db.execute("SELECT an, code, decke FROM nachrichten WHERE vorgang = ? ORDER BY rowid",
                                                                         (f"aussen_frist:{kennung}",))]

    def test_wechsel_vom_architekten_zu_gruender_beginnt_neu(self):
        kennung = self.messung("Architekt")
        an_architekt = (ARCHITEKT, "info.system.notice", "auto")
        self.durchgang(0)
        self.durchgang(60)  # die Stufe frist ist beim Architekten verbraucht
        self.misst("Gruender", 2)
        for minuten in (1500, 1500, 2939):
            self.durchgang(minuten)
        self.assertEqual(self.frist_post(kennung), [an_architekt, an_architekt, SOFORT_GRUENDER], "sofort an Gruender, seine Frist zählt ab seiner Meldung")
        for _ in range(2):
            self.durchgang(2940)
        self.assertEqual(self.frist_post(kennung), [an_architekt, an_architekt, SOFORT_GRUENDER, STAB_ESKALATION])

    def test_wechsel_von_gruender_zum_architekten_beginnt_neu(self):
        kennung = self.messung("Gruender")
        an_architekt = (ARCHITEKT, "info.system.notice", "auto")
        self.durchgang(0)
        self.misst("Architekt", 2)
        self.durchgang(100)
        self.durchgang(159)
        self.assertEqual(self.frist_post(kennung), [SOFORT_GRUENDER, an_architekt], "eine erste, keine zweite Meldung")
        for _ in range(2):
            self.durchgang(160)
        self.assertEqual(self.frist_post(kennung), [SOFORT_GRUENDER, an_architekt, an_architekt])

    def test_negativ_nie_eine_meldung_oder_ein_weckruf_an_den_stab(self):
        story, kennung = self.schritt(ARCHITEKT)
        for minuten in (0, 60, 1440, 2880, 10000):
            self.durchgang(minuten)
        with kern.lesen() as db:
            an_stab = db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = ? AND von = 'takt'", (STAB,)).fetchone()[0]
        self.assertEqual(an_stab, 0)
        self.assertEqual({an for an, _, _ in self.post(kennung)}, {ARCHITEKT}, "auch nicht an den E-PO oder den Gründer")
        self.assertEqual({code for _, code, _ in self.post(kennung)}, {"info.system.notice"}, "kein Auftrag, also kein Weckruf")

    def test_negativ_auch_geaenderte_daten_eskalieren_nie_an_den_stab(self):
        _, kennung = self.schritt(ARCHITEKT)
        with self.mit_daten(architekt={"frist_min": 5, "bei_ablauf": "eskalieren"}):
            self.durchgang(5)
        self.assertEqual({an for an, _, _ in self.post(kennung)}, {ARCHITEKT})

    def test_negativ_is_alive_eskaliert_die_wartende_story_nicht(self):
        story, _ = self.schritt(ARCHITEKT)
        spaeter = self.start + timedelta(days=3)
        with kern.lesen() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            befund = is_alive.pruefen(db, eintrag, jetzt=spaeter)
        self.assertEqual((befund["zustand"], befund["begruendung"]["grund"], befund["begruendung"]["frist_min"]), ("wartet", "aussenschritt", None))
        with mock.patch.object(kern, "jetzt", return_value=spaeter):
            self.assertEqual([r for r in is_alive_wecken.reagieren(kern.modell(), takt._naechster_akteur, [], [], []) if r["story"] == story], [])

    def befund(self, story, lebt=False):
        laeufe = [{"run": "run-1", "story": story, "start": self.start.isoformat(timespec="seconds")}] if lebt else []
        with kern.lesen() as db, mock.patch.object(is_alive, "lebende_laeufe", return_value=laeufe):
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            return is_alive.pruefen(db, eintrag, jetzt=self.start + timedelta(days=3))

    def zweiter(self, story):
        """Ein zweiter Außenschritt an derselben Story, auf Gruender."""
        with self.als("a1-autor-1"):
            return self.ok(aussen.aussenschritt_anlegen("probe", story, "zweite Probe", "Log", wirkung="keine"))["id"]

    def test_negativ_deckt_keinen_ueberfaelligen_schritt_an_gruender(self):
        story, kennung = self.schritt(ARCHITEKT)
        andere = self.zweiter(story)
        befund = self.befund(story)
        self.assertEqual((befund["zustand"], befund["begruendung"]), ("steht", None))
        self.assertEqual([a["auf"] for a in befund["abgelaufen"] if a["grund"] == "aussenschritt"], [kennung, andere])

    def test_ein_go_schritt_haelt_die_story_nicht_und_zaehlt_nicht(self):
        story, kennung = self.schritt(ARCHITEKT)
        andere = self.zweiter(story)
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET art = 'go' WHERE id = ?", (andere,))
        befund = self.befund(story)
        self.assertEqual((befund["zustand"], befund["begruendung"]["auf"]), ("wartet", kennung))

    def test_negativ_deckt_keinen_haengenden_lauf(self):
        story, _ = self.schritt(ARCHITEKT)
        self.assertEqual(self.befund(story, lebt=True)["zustand"], "haengt")
        self.assertEqual(self.befund(story)["zustand"], "wartet")

    def test_gegenprobe_beim_gruender_gilt_die_frist_von_is_alive(self):
        story, _ = self.schritt()
        with kern.lesen() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            befund = is_alive.pruefen(db, eintrag, jetzt=self.start + timedelta(days=3))
        self.assertEqual([a["frist_min"] for a in befund["abgelaufen"] if a["grund"] == "aussenschritt"], [700])


class IsAliveFristGruender(Grundlage):
    """S-472, Nachbesserung Befund 4: Hat der Takt den Schritt dem Gründer gemeldet, zählt Is-alive die Frist je Bediener ab dieser Meldung wie
    `takt._aussen_frist`, nicht den Standard der Tabelle (700 min). Sonst stünde die Story nach 700 min und ginge an den T-PO, vor der Frist von 24 h."""

    def befund(self, story, minuten):
        with kern.lesen() as db, mock.patch.object(is_alive, "lebende_laeufe", return_value=[]):
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            return is_alive.pruefen(db, eintrag, jetzt=self.start + timedelta(minutes=minuten))

    @staticmethod
    def grund(befund):
        g = befund["begruendung"] or {}
        return befund["zustand"], g.get("grund"), g.get("auf"), g.get("frist_min")

    @staticmethod
    def abgelaufen(befund):
        return [(a["auf"], a["frist_min"]) for a in befund["abgelaufen"] if a["grund"] == "aussenschritt"]

    def test_s472_befund_is_alive_wartet_beim_gruender_bis_zur_frist_aus_den_daten(self):
        story, kennung = self.schritt()
        self.durchgang(0)  # die Meldung an Gruender
        for minuten in (720, 1439):
            self.assertEqual(self.grund(self.befund(story, minuten)), ("wartet", "aussenschritt", kennung, 1440), minuten)
        befund = self.befund(story, 1441)
        self.assertEqual((befund["zustand"], self.abgelaufen(befund)), ("steht", [(kennung, 1440)]))

    def test_s472_befund_is_alive_eskaliert_den_gruenderschritt_nicht_vor_der_frist(self):
        story, _ = self.schritt()
        self.durchgang(0)
        for minuten in (720, 735, 750):  # drei Prüfungen im Prüfabstand: vorher weckte die erste, die zweite eskalierte an den T-PO
            with mock.patch.object(kern, "jetzt", return_value=self.start + timedelta(minutes=minuten)):
                is_alive_wecken.reagieren(kern.modell(), takt._naechster_akteur, [], [], [])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE vorgang = ? AND code = 'escalation.raise'", (story,)).fetchone()[0], 0)
        self.assertEqual([e for e in self.kette() if e["art"] == "isalive.eintrag" and e["daten"].get("story") == story], [], "keine negative Prüfung")

    def test_s472_befund_is_alive_frist_kommt_aus_den_daten(self):
        story, kennung = self.schritt()
        with self.mit_daten(gruender={"frist_min": 5, "bei_ablauf": "eskalieren"}):
            self.durchgang(0)
            self.assertEqual(self.grund(self.befund(story, 4)), ("wartet", "aussenschritt", kennung, 5))
            self.assertEqual(self.abgelaufen(self.befund(story, 6)), [(kennung, 5)])

    def test_s472_befund_is_alive_altbestand_zaehlt_ab_der_meldung(self):
        story, kennung = self.schritt()
        self.durchgang(10000)  # erst jetzt hört Gruender davon
        self.assertEqual(self.grund(self.befund(story, 10720)), ("wartet", "aussenschritt", kennung, 1440))
        self.assertEqual(self.befund(story, 11441)["zustand"], "steht")

    def test_s472_befund_negativ_ohne_meldung_und_bei_ungueltiger_zeile_gilt_der_standard(self):
        story, kennung = self.schritt()
        self.assertEqual(self.abgelaufen(self.befund(story, 720)), [(kennung, 700)], "ohne Meldung hat die Frist je Bediener nicht begonnen")
        self.durchgang(0)
        with self.mit_daten(gruender={"frist_min": 0, "bei_ablauf": "eskalieren"}):
            self.assertEqual(self.abgelaufen(self.befund(story, 720)), [(kennung, 700)], "ungültige Zeile: wie die Anzeige")


class Wartezustand(Grundlage):
    def wartezustand(self, bediener):
        story, kennung = self.schritt(bediener)
        with kern.lesen() as db:
            zeilen = menschwarten.stories_warten(db, self.start + timedelta(minutes=90))
        self.assertEqual([(z["story"], z["kennung"]) for z in zeilen], [(story, kennung)])
        return {k: zeilen[0][k] for k in ("an", "alter_min", "frist_min", "grund", "frist_ueberschritten")}

    def test_begruendung_als_daten_gruender(self):
        self.assertEqual(self.wartezustand("gruender"), {"an": "gruender", "alter_min": 90, "frist_min": 1440, "grund": "wartet auf Außenschritt",
                                                     "frist_ueberschritten": False})

    def test_begruendung_als_daten_architekt(self):
        self.assertEqual(self.wartezustand(ARCHITEKT), {"an": "architekt", "alter_min": 90, "frist_min": 60, "grund": "wartet auf Außenschritt",
                                                        "frist_ueberschritten": True})

    def test_signal_im_lagebild(self):
        story, kennung = self.schritt(ARCHITEKT)
        daten = self.lage(90)
        self.assertEqual([(w["bezug"], w["kennung"], w["frist_ueberschritten"]) for w in daten["wartet_auf_aussenschritt"]], [(story, kennung, True)])
        self.assertIn(f"Signal: {story} wartet auf Außenschritt {kennung}, für architekt, seit 1 h 30 min, Frist 60 min überschritten", architekt_lage.text(daten))
        self.assertNotIn("überschritten", architekt_lage.text(self.lage(30)))

    def test_filter_und_reihenfolge(self):
        story, neu = self.schritt()
        with self.als("a1-autor-1"):
            alt = self.ok(aussen.aussenschritt_anlegen("probe", story, "zweite Probe", "Log", wirkung="keine"))["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET bediener = ?, erstellt = ? WHERE id = ?",
                       (ARCHITEKT, (self.start - timedelta(days=2)).isoformat(timespec="seconds"), alt))
        with kern.lesen() as db:
            self.assertEqual([e["kennung"] for e in menschwarten.liste(db, self.start)], [alt, neu])
            self.assertEqual([e["kennung"] for e in menschwarten.liste(db, self.start, an=ARCHITEKT)], [alt])
            self.assertEqual([e["kennung"] for e in menschwarten.liste(db, self.start, an="gruender")], [neu])

    def test_in_arbeit_zaehlt_ab_dem_beginn(self):
        _, kennung = self.schritt()
        with self.als(None):
            self.ok(aussen.beginnen_mensch("gruender", kennung))
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET begonnen = ? WHERE id = ?", ((self.start + timedelta(minutes=800)).isoformat(timespec="seconds"), kennung))
        with kern.lesen() as db:
            stand = [menschwarten.stories_warten(db, self.start + timedelta(minutes=m))[0] for m in (810, 1501)]
        self.assertEqual([(z["frist_min"], z["frist_ueberschritten"]) for z in stand], [(700, False), (700, True)])
        self.assertEqual(stand[0]["alter_min"], 10)

    def ende_weckt(self, bediener):
        story, kennung = self.schritt(bediener)
        arbeit, uebersprungen = takt.faellige_arbeit(kern.modell())
        self.assertNotIn(story, [a["story"] for a in arbeit])
        self.assertIn({"gegenstand": story, "grund": "aussenschritt", "aussenschritt": kennung}, uebersprungen)
        if bediener == ARCHITEKT:
            with self.als(ARCHITEKT):
                self.ok(aussen.aussenschritt_abschliessen(kennung, notiz="fertig"))
        else:
            with self.als(None):
                self.ok(aussen.abschliessen_mensch("gruender", kennung, notiz="fertig"))
        arbeit, _ = takt.faellige_arbeit(kern.modell())
        self.assertEqual([a.get("aussen") for a in arbeit if a["story"] == story], [[kennung]], "der Takt weckt die Story selbst")
        with kern.lesen() as db:
            self.assertEqual(menschwarten.stories_warten(db), [])

    def test_das_ende_weckt_die_story_gruender(self):
        self.ende_weckt("gruender")

    def test_das_ende_weckt_die_story_architekt(self):
        self.ende_weckt(ARCHITEKT)

    def test_negativ_offener_schritt_weckt_nicht(self):
        story, _ = self.schritt()
        for minuten in (0, 1440, 2880):
            self.durchgang(minuten)
        self.assertNotIn(story, [a["story"] for a in takt.faellige_arbeit(kern.modell())[0]])


class BedienerArchitekt(Grundlage):
    """S-472, Nachbesserung Befund 1 (Hinweis des Architekten): Ein Schritt der Art werkzeug, review oder probe, den eine Rolle für den Architekten anlegt,
    wartet auf ihn, ohne SQL an der Zeile. Das Recht, ihn als Bediener zu nennen, ist ein Schalter des Gründers in plattformschalter.json
    (`aussen_bediener_architekt`), seit S-1648 ausgeliefert ein; das Testmodell hat ihn nicht, eingeschaltet wird er hier in der Fixture (laufzeit/modell.json). Am Stand vor der Nachbesserung
    verweigert `aussenschritt_anlegen` jeden Bediener außer gruender (`bediener_ungueltig`), und es gibt weder Schalter noch `bediener_architekt_art`."""

    def schalten(self, wert):
        pfad = self.home / "laufzeit" / "modell.json"
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        modell["platforms"][aussen.BEDIENER_ARCHITEKT_SCHALTER] = wert
        schreibe_json(pfad, modell)

    def anlegen(self, art="probe", zweck="Probe von außen", wirkung="keine", bediener=ARCHITEKT, story=None, **rest):
        story = story or self.story_gezogen()[0]
        with self.als("a1-po"):
            antwort = aussen.aussenschritt_anlegen(art, story, zweck, "Log", bediener=bediener, wirkung=wirkung, **rest)
        self.start = kern.jetzt()
        return story, antwort

    def anzahl(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM aussenschritte").fetchone()[0]

    def test_s472_befund_architekt_als_bediener_ueber_die_schnittstelle_nie_an_den_stab(self):
        """Ohne SQL an der Zeile: Meldung sofort und nach 60 min an den Architekten, über alle Wege des Takts nichts an den Stab und nichts an Gruender, Signal im
        Lagebild, und sein Abschluss weckt die Story."""
        self.schalten({"ein": True})
        story, antwort = self.anlegen()
        kennung = self.ok(antwort)["id"]
        with kern.lesen() as db:
            zeile = aussen._laden(db, kennung)
            self.assertEqual((zeile["bediener"], aussen.bediener_wirksam(db, zeile)), (ARCHITEKT, ARCHITEKT))
        self.assertEqual(self.letzter("aussen.aussenschritt_anlegen")["daten"]["bediener"], ARCHITEKT)
        vorher = self.an_stab()
        for minuten in (0, 59, 60, 700, 1440, 1450, 2880, 10000):
            self.alle_wege(minuten)
        self.assertEqual(self.an_stab(), vorher, "0 Weckrufe und 0 Meldungen an den Stab")
        self.assertEqual({an for an, _, _ in self.post(kennung)}, {ARCHITEKT}, "auch nichts an Gruender oder den E-PO")
        with kern.lesen() as db:
            frist = [z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = ?", (f"aussen_frist:{kennung}",))]
        self.assertEqual(frist, [ARCHITEKT, ARCHITEKT], "sofort und die zweite Meldung nach seiner Frist")
        self.assertEqual([(w["bezug"], w["kennung"], w["an"]) for w in self.lage(90)["wartet_auf_aussenschritt"]], [(story, kennung, "architekt")])
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_abschliessen(kennung, notiz="gelesen"))
        arbeit, _ = takt.faellige_arbeit(kern.modell())
        self.assertEqual([a.get("aussen") for a in arbeit if a["story"] == story], [[kennung]], "das Ende weckt die Story selbst")

    def test_s472_befund_werkzeug_und_review_ebenso(self):
        self.schalten({"ein": True})
        story = self.story_gezogen()[0]
        for art in ("werkzeug", "review"):
            with self.subTest(art=art):
                _, antwort = self.anlegen(art, story=story)
                kennung = self.ok(antwort)["id"]
                self.durchgang(0)
                self.assertEqual(self.post(kennung), [(ARCHITEKT, "info.system.notice", "auto")])
                with kern.lesen() as db:
                    self.assertEqual(aussen.bediener_wirksam(db, aussen._laden(db, kennung)), ARCHITEKT)

    def test_s472_befund_negativ_ausserhalb_seines_mandats_kein_schritt(self):
        """Nur, was der Architekt bedienen darf: nie messung (folgt dem Kriterium), sonstiges oder go, nie mit Wirkung nach außen, nie an einer Freigabe der
        Art budget, nie an einem Vorbereitungsschritt zur Planung. Es entsteht kein Schritt."""
        self.schalten({"ein": True})
        story = self.story_gezogen()[0]
        with kern.transaktion() as db:
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) "
                       "VALUES ('A-77', 'budget', '{}', 'w', 'w', 'r', 'r', 'n', 'a1-po', 'offen', ?)", (kern.jetzt_iso(),))
        vorher = self.anzahl()
        for art in ("messung", "sonstiges", "go"):
            with self.subTest(art=art):
                antwort = self.nein(self.anlegen(art, story=story)[1], "bediener_architekt_art")
                self.assertEqual(antwort["daten"]["erlaubt"], ["werkzeug", "review", "probe"])
        for wirkung in ("veroeffentlichung", "kundenkontakt", "zahlung", "merge"):
            with self.subTest(wirkung=wirkung):
                self.assertEqual(self.nein(self.anlegen(wirkung=wirkung, story=story)[1], "ausserhalb_mandat")["daten"]["wirkung"], wirkung)
        antwort = self.nein(self.anlegen(zweck="Probe zu A-77", story=story)[1], "ausserhalb_mandat")
        self.assertEqual(antwort["daten"]["freigabe"], "A-77")
        self.nein(self.anlegen(story=story, vorbereitung_planung="PL-1", kosten_eur="0")[1], "bediener_architekt_vorbereitung")
        self.assertEqual(self.anzahl(), vorher)

    def test_s472_befund_negativ_ausgeschaltet_bleibt_es_beim_gruender(self):
        """Ohne den Schlüssel (Testmodell; in plattformschalter.json seit S-1648 ausgeliefert ein), mit unlesbarem Wert und für jede andere Kennung: `bediener_ungueltig` wie vorher, kein Schritt. Gegenprobe: gruender geht immer."""
        story = self.story_gezogen()[0]
        vorher = self.anzahl()
        self.assertEqual(self.nein(self.anlegen(story=story)[1], "bediener_ungueltig")["daten"]["erlaubt"], ["gruender"])
        for wert in ({"ein": False}, {"ein": "true"}, {"ein": 1}, {"ein": True, "mehr": 1}, {}, [], True, "ein", None):
            with self.subTest(wert=wert):
                self.schalten(wert)
                self.assertFalse(aussen.bediener_architekt_ein(kern.modell()))
                self.nein(self.anlegen(story=story)[1], "bediener_ungueltig")
        self.schalten({"ein": True})
        for anderer in ("stabs-agent", "sparring", "a1-po", ""):
            with self.subTest(anderer=anderer):
                self.nein(self.anlegen(story=story, bediener=anderer)[1], "pflichtfeld_leer" if not anderer else "bediener_ungueltig")
        self.assertEqual(self.anzahl(), vorher)
        self.ok(self.anlegen(story=story, bediener="gruender")[1])

    def test_s1648_ausgeliefert_genau_ein_und_ein_ungueltiger_wert_ist_aus(self):
        """S-1648 k1 (a): Die Datei liefert genau {"ein": true}; jeder andere Wert darin ist aus und lässt die übrigen Schalter gültig."""
        schluessel = plattformschalter.AUSSEN_ARCHITEKT
        roh = json.loads((PLATTFORMEN_ORDNER / plattformschalter.NAME).read_text(encoding="utf-8"))
        self.assertEqual(roh[schluessel], {"ein": True})
        self.assertEqual(plattformschalter.laden(PLATTFORMEN_ORDNER)[schluessel], {"ein": True})
        self.assertTrue(aussen.bediener_architekt_ein({"platforms": plattformschalter.mischen({}, PLATTFORMEN_ORDNER)}))
        with tempfile.TemporaryDirectory() as ordner:
            for wert in ({"ein": False}, {"ein": "true"}, {"ein": 1}, {"ein": True, "mehr": 1}, {}, [], True, "ein", None):
                with self.subTest(wert=wert):
                    (Path(ordner) / plattformschalter.NAME).write_text(json.dumps({**roh, schluessel: wert}), encoding="utf-8")
                    geladen = plattformschalter.laden(ordner)
                    self.assertNotIn(schluessel, geladen)
                    self.assertEqual(geladen["wartefrist_auswerten"], {"ein": True})

    def test_s472_befund_negativ_kein_agentenweg_schaltet_ein(self):
        """Den Schlüssel setzt nur plattformschalter.json (seit S-1648 ausgeliefert ein). Ohne ihn dort setzen ihn weder konfiguration.json noch ein Schlüssel
        in model/platforms.yaml (ein Pull Request): `mischen` lässt ihn fallen. Kein Werkzeug hat einen Parameter dafür, kein Befehl der CLI nennt ihn."""
        schluessel = aussen.BEDIENER_ARCHITEKT_SCHALTER
        self.assertEqual(schluessel, plattformschalter.AUSSEN_ARCHITEKT)
        with tempfile.TemporaryDirectory() as ordner:
            gemischt = plattformschalter.mischen({"a": 1, schluessel: {"ein": True}}, ordner)
            self.assertNotIn(schluessel, gemischt)
            self.assertFalse(aussen.bediener_architekt_ein({"platforms": gemischt}))
        with tempfile.TemporaryDirectory() as ordner:
            (Path(ordner) / plattformschalter.NAME).write_text(json.dumps({schluessel: {"ein": True}}), encoding="utf-8")
            self.assertTrue(aussen.bediener_architekt_ein({"platforms": plattformschalter.mischen({}, ordner)}), "Gegenprobe: nur aus der Datei des Gründers")
        schreibe_json(self.home / "laufzeit" / "konfiguration.json", {schluessel: {"ein": True}})
        self.assertFalse(aussen.bediener_architekt_ein(kern.modell()))
        self.nein(self.anlegen()[1], "bediener_ungueltig")
        for name in profile.PLATTFORMEN:
            for f in importlib.import_module(name).WERKZEUGE:
                self.assertFalse([p for p in inspect.signature(f).parameters if "schalter" in p or "architekt_ein" in p or p == schluessel],
                                 f"{name}.{f.werkzeug['name']}")
        self.assertNotIn(schluessel, (PLATTFORMEN_ORDNER / "cli.py").read_text(encoding="utf-8"))


class Go(GoTest):
    """Die Eskalation sagt dem Stab, was der go-Schritt hält und was er tun kann."""

    def eskalation(self, kennung, vorher=None):
        start = kern.jetzt()
        for minuten in (0, 1440):
            with mock.patch.object(kern, "jetzt", return_value=start + timedelta(minutes=minuten)):
                takt._aussen_erinnern(kern.modell())
            if minuten == 0 and vorher:
                vorher()
        with kern.lesen() as db:
            texte = [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ? AND an = ?", (f"aussen_frist:{kennung}", STAB))]
        self.assertEqual(len(texte), 1)
        return texte[0]

    def test_ohne_go_vorab_haelt_er_die_story_nicht(self):
        kennung = self.ok(self.go_anlegen())["id"]
        text = self.eskalation(kennung)
        self.assertIn(f"{self.story} selbst hält er nicht an. Du bedienst ihn nicht", text)
        self.assertNotIn("wartet darauf", text)

    def test_unter_go_vorab_liegt_er_beim_stab(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        text = self.eskalation(kennung)
        self.assertIn("auf deine Inhaltsprüfung", text)
        for falsch in ("Du bedienst ihn nicht", "wartet darauf"):
            self.assertNotIn(falsch, text)

    def sofort(self, kennung):
        takt._aussen_erinnern(kern.modell())
        with kern.lesen() as db:
            (zeile,) = db.execute("SELECT an, inhalt FROM nachrichten WHERE vorgang = ?", (f"aussen_frist:{kennung}",)).fetchall()
        self.assertEqual(zeile["an"], "gruender")
        return zeile["inhalt"]

    def test_sofort_unter_go_vorab_nur_zur_kenntnis(self):
        self.ok(self.go_vorab())
        text = self.sofort(self.ok(self.go_anlegen())["id"])
        self.assertIn("auf die Inhaltsprüfung des Stabs", text)
        self.assertNotIn("wartet auf dich", text)

    def test_sofort_ohne_go_vorab_wartet_auf_gruender(self):
        self.assertIn("wartet auf dich", self.sofort(self.ok(self.go_anlegen())["id"]))

    def test_vom_stab_begonnen_wartet_er_auf_gruender(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.ok(self.vermerk(kennung))
        self.assertEqual((self.zeile(kennung)["status"], self.zeile(kennung)["bedient_von"]), ("in_arbeit", STAB))
        with kern.lesen() as db:
            self.assertEqual(aussen.bediener_wirksam(db, self.zeile(kennung)), "gruender")
            self.assertEqual([e["kennung"] for e in menschwarten.liste(db, an="gruender") if e["art"] == "aussenschritt"], [kennung])
        with mock.patch.object(kern, "jetzt", return_value=kern.jetzt() + timedelta(hours=25)):
            takt._aussen_erinnern(kern.modell())
        nachweis = self.letzter("takt.aussen_erinnert")["daten"]
        self.assertEqual((nachweis["id"], nachweis["an"], nachweis["stunden"]), (kennung, "gruender", 24))
        with kern.lesen() as db:
            an_stab = db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = ? AND von = 'takt'", (STAB,)).fetchone()[0]
        self.assertEqual(an_stab, 0)

    def test_mit_geaendertem_paket_braucht_er_einen_neuen(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        text = self.eskalation(kennung, vorher=lambda: self.go_paket("<h1>Anders</h1>\n"))
        self.assertIn("neuen go-Schritt", text)
        self.assertNotIn("auf deine Inhaltsprüfung", text)
