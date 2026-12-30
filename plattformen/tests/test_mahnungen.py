"""S-1666: Mahnungen mit Frist und Empfänger aus `mahnfristen.json` (`takt._mahnen`): vier Fälle (k1), täglich und dann eine Eskalation (k2), Messschritt des
Architekten (k3), Ende mit der Erledigung (k4). Die Zeilen entstehen direkt in der Testdatenbank, die Uhr ist gestellt."""
import copy
import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest

import eskalation
import kern
import launcher
import planung
import takt

ANFANG = datetime(2027, 1, 10, 9, 0, tzinfo=timezone.utc)
STAB, ARCHITEKT = "stabs-agent", "unternehmensarchitekt"


class Grundlage(FirmaTest):
    def setUp(self):
        super().setUp()
        self.zeit = ANFANG
        uhr = mock.patch.object(kern, "jetzt", side_effect=lambda: self.zeit)
        uhr.start()
        self.addCleanup(uhr.stop)

    def vor(self, **dauer):
        return (self.zeit - timedelta(**dauer)).isoformat(timespec="seconds")

    def weiter(self, **dauer):
        self.zeit += timedelta(**dauer)

    def sql(self, text, *werte):
        with kern.transaktion() as db:
            db.execute(text, werte)

    def eintrag(self, kennung, ebene, status="bereit", parent=None, stunden=0):
        self.sql("INSERT INTO eintraege (id, ebene, parent, fuer_wen, was, wozu, konsequenz, qualitaet, status, einheit, team, ersteller, erstellt, geaendert) "
                 "VALUES (?, ?, ?, 'f', 'w', 'z', 'k', 'q', ?, 'A', 'A1', 'a1-po', ?, ?)", kennung, ebene, parent, status, self.vor(hours=stunden),
                 self.vor(hours=stunden))

    def status(self, kennung, status):
        self.sql("UPDATE eintraege SET status = ?, geaendert = ? WHERE id = ?", status, self.vor(), kennung)

    def halt(self, ziel, stunden=0):
        self.sql("INSERT INTO pausen (art, gegenstand, von) VALUES ('angehalten', ?, ?)", ziel, self.vor(hours=stunden))

    def schritt(self, bezug="S-1", bediener="gruender", stunden=0, kennung="AS-1"):
        self.sql("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                 "VALUES (?, 'messung', ?, 'z', 'e', ?, '', '[]', '', 'anfrage', 'a1-po', ?)", kennung, bezug, bediener, self.vor(hours=stunden))

    def defer(self, gegenstand):
        self.sql("INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) "
                 "VALUES ('V-1', 'defer', ?, 'k', 'l', 'A', 'g', '{}', 'stabs-agent', 'i', 'offen', ?)", gegenstand, self.vor())

    def feature_fertig(self, stunden=0):
        self.eintrag("Z-1", "ziel", stunden=100)
        self.eintrag("F-1", "feature", parent="Z-1", stunden=100)
        self.eintrag("S-1", "story", "abgenommen", parent="F-1", stunden=stunden)
        self.eintrag("S-2", "story", "verworfen", parent="F-1", stunden=stunden + 1)

    def ziel_fertig(self, stunden=0):
        self.eintrag("Z-1", "ziel", stunden=100)
        self.eintrag("F-1", "feature", "abgenommen", parent="Z-1", stunden=stunden)

    def mahnen(self):
        return [(z["id"], z["an"]) for z in takt._mahnen(kern.modell())]

    def nachrichten(self, gegenstand, nur_offen=False):
        with kern.lesen() as db:
            return [(z["an"], z["code"]) for z in db.execute("SELECT an, code, status FROM nachrichten WHERE vorgang = ? ORDER BY rowid",
                                                             ("mahnung:" + gegenstand,)) if not nur_offen or z["status"] == "offen"]

    def eskalationen(self, gegenstand):
        return [an for an, code in self.nachrichten(gegenstand) if code == "escalation.raise"]

    def e_po(self):
        return planung.einheiten(kern.modell())["A"]

    def tage(self, anzahl):
        """`anzahl` Durchgänge an aufeinanderfolgenden Kalendertagen; liefert je Tag die Empfänger."""
        verlauf = []
        for _ in range(anzahl):
            verlauf.append([an for _, an in self.mahnen()])
            self.weiter(days=1)
        return verlauf


class VierFaelle(Grundlage):
    """k1: je Fall vor und nach der Frist und ein Gegenfall."""

    def vor_und_nach(self, gegenstand, stunden, an):
        self.weiter(hours=stunden, minutes=-1)
        self.assertEqual(self.mahnen(), [])
        self.weiter(minutes=1)
        self.assertEqual(self.mahnen(), [(gegenstand, an)])
        self.assertEqual([a for a, _ in self.nachrichten(gegenstand)], [an])

    def test_ziel_angehalten(self):
        self.eintrag("Z-1", "ziel")
        self.halt("Z-1")
        self.vor_und_nach("Z-1", 72, STAB)

    def test_ziel_nicht_angehalten(self):
        self.eintrag("Z-1", "ziel")
        self.weiter(hours=200)
        self.assertEqual(self.mahnen(), [])

    def test_feature_abnahme(self):
        self.feature_fertig()
        self.vor_und_nach("F-1", 24, self.e_po())

    def test_feature_mit_offener_story_oder_ohne_abgenommene(self):
        self.eintrag("F-1", "feature")
        self.eintrag("S-1", "story", "abgenommen", parent="F-1")
        self.eintrag("S-2", "story", "in_arbeit", parent="F-1")
        self.eintrag("F-2", "feature")
        self.eintrag("S-3", "story", "verworfen", parent="F-2")
        self.weiter(hours=200)
        self.assertEqual(self.mahnen(), [])

    def test_feature_mit_hindernis_geht_an_den_der_es_loest(self):
        self.feature_fertig(stunden=30)
        self.sql("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                 "VALUES ('AS-9', 'probe', 'F-1', 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'a1-po', ?)", self.vor())
        self.assertEqual(self.mahnen(), [("F-1", "gruender")])
        with kern.lesen() as db:
            text = db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = 'mahnung:F-1'").fetchone()[0]
        self.assertIn("aussenschritt_offen", text)

    def test_feature_mit_erfuelltem_review_hat_kein_hindernis(self):
        self.feature_fertig(stunden=30)
        with mock.patch.object(takt.backlog, "_review_tor", return_value=None) as review:
            self.assertEqual(self.mahnen(), [("F-1", self.e_po())])
        review.assert_called_once()
        self.assertNotIn("verweigert", self.mahntext("F-1"))

    def mahntext(self, gegenstand):
        with kern.lesen() as db:
            return db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ? ORDER BY rowid DESC", ("mahnung:" + gegenstand,)).fetchone()["inhalt"]

    def test_feature_ausser_der_reihe_geht_an_den_stab(self):
        self.feature_fertig(stunden=30)
        with mock.patch.object(takt.backlog, "_review_tor"), \
                mock.patch.object(takt.backlog, "_etappenfolge_tor", side_effect=kern.Verweigert("feature_ausser_etappenfolge")):
            self.assertEqual(self.mahnen(), [("F-1", STAB)])
        self.assertIn("feature_ausser_etappenfolge", self.mahntext("F-1"))

    def test_offener_kriterien_antrag_geht_an_e_po_oder_gruender(self):
        self.feature_fertig(stunden=30)
        for freigabe, an, code in (("", self.e_po(), "kriterium_antrag_offen"), ("A-1", "gruender", "kriterium_antrag_bei_gruender")):
            with self.subTest(code=code), mock.patch.object(takt.backlog, "antraege_offen", return_value=[{"freigabe": freigabe}]):
                self.assertEqual(self.mahnen(), [("F-1", an)])
                self.assertIn(code, self.mahntext("F-1"))
            self.weiter(days=1)

    def test_messschritt(self):
        self.eintrag("S-1", "story", "in_arbeit")
        self.schritt()
        self.vor_und_nach("AS-1", 24, "gruender")

    def test_messschritt_mit_ergebnis(self):
        self.eintrag("S-1", "story", "in_arbeit")
        self.schritt()
        self.sql("UPDATE aussenschritte SET status = 'abgeschlossen' WHERE id = 'AS-1'")
        self.weiter(hours=200)
        self.assertEqual(self.mahnen(), [])

    def test_ziel_abnahme(self):
        self.ziel_fertig()
        self.vor_und_nach("Z-1", 24, ARCHITEKT)
        self.weiter(days=1)
        self.assertEqual(self.tage(3), [[ARCHITEKT], [ARCHITEKT], [STAB]])

    def test_ziel_mit_offenem_feature(self):
        self.ziel_fertig()
        self.eintrag("F-2", "feature", parent="Z-1")
        self.weiter(hours=200)
        self.assertEqual(self.mahnen(), [])

    def test_frisch_angelegtes_ziel_ohne_feature(self):
        self.eintrag("Z-1", "ziel")
        self.weiter(hours=200)
        self.assertEqual(self.mahnen(), [])

    def test_geaenderte_daten_aendern_frist_und_empfaenger(self):
        daten = copy.deepcopy(takt.mahnfristen())
        for fall in daten["faelle"].values():
            fall.update(frist_h=5, an="gruender")
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "mahnfristen.json"
            pfad.write_text(json.dumps(daten), encoding="utf-8")
            self.eintrag("Z-1", "ziel")
            self.halt("Z-1")
            self.feature_ohne_ziel()
            self.eintrag("Z-2", "ziel")
            self.eintrag("F-2", "feature", "abgenommen", parent="Z-2")
            self.eintrag("S-9", "story", "in_arbeit")
            self.schritt(bezug="S-9", bediener=STAB)
            self.weiter(hours=5)
            with mock.patch.object(takt, "MAHNFRISTEN", pfad):
                self.assertEqual(sorted(self.mahnen()), [("AS-1", "gruender"), ("F-1", "gruender"), ("Z-1", "gruender"), ("Z-2", "gruender")])

    def feature_ohne_ziel(self):
        self.eintrag("F-1", "feature")
        self.eintrag("S-1", "story", "abgenommen", parent="F-1")

    def test_ungueltige_daten_werden_verweigert(self):
        daten = copy.deepcopy(takt.mahnfristen())
        daten["faelle"]["messschritt"]["frist_h"] = 0
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "mahnfristen.json"
            pfad.write_text(json.dumps(daten), encoding="utf-8")
            with self.assertRaises(ValueError):
                takt.mahnfristen(pfad)


class Taeglich(Grundlage):
    """k2"""

    def angehalten(self):
        self.eintrag("Z-1", "ziel")
        self.halt("Z-1", stunden=72)

    def test_eine_je_kalendertag_auch_nach_neustart(self):
        self.angehalten()
        self.assertEqual(len(self.mahnen()), 1)
        self.weiter(hours=3)
        takt._alte_versuche_entfernen([], [])
        self.assertEqual(self.mahnen(), [])
        self.assertEqual(len(self.nachrichten("Z-1")), 1)

    def starten(self):
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))  # `./firma start` löscht Marken des Takts, diese nicht

    def test_start_der_firma_mahnt_und_eskaliert_nicht_noch_einmal(self):
        self.angehalten()
        self.assertEqual(len(self.mahnen()), 1)
        self.starten()
        self.assertEqual(self.mahnen(), [])
        self.weiter(days=1)
        self.assertEqual(self.tage(3), [[STAB], [STAB], ["gruender"]])
        self.starten()
        self.assertEqual(self.tage(5), [[STAB]] * 5)
        self.assertEqual(self.eskalationen("Z-1"), ["gruender"])

    def test_start_der_firma_haelt_die_frist_ab_messbar(self):
        self.sql("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES ('aussen_messbar:AS-1', ?, 0, 0)", self.vor(hours=23))
        self.starten()
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = 'aussen_messbar:AS-1'").fetchone()["zustand"], self.vor(hours=23))

    def test_naechster_kalendertag_in_berlin_mahnt_wieder(self):
        self.zeit = datetime(2027, 1, 10, 22, 30, tzinfo=timezone.utc)  # 23:30 in Berlin
        self.angehalten()
        self.assertEqual(len(self.mahnen()), 1)
        self.weiter(minutes=29)
        self.assertEqual(self.mahnen(), [])
        self.weiter(minutes=2)  # 00:01 in Berlin, in UTC noch derselbe Tag
        self.assertEqual(len(self.mahnen()), 1)
        self.assertEqual(len(self.nachrichten("Z-1", nur_offen=True)), 1)

    def test_nach_drei_tagesmahnungen_genau_eine_eskalation(self):
        self.angehalten()
        self.assertEqual(self.tage(6), [[STAB], [STAB], [STAB], ["gruender"], [STAB], [STAB]])
        self.assertEqual(self.eskalationen("Z-1"), ["gruender"])
        eskalation.anlass_beenden()
        with kern.lesen() as db:
            self.assertIsNotNone(eskalation.offen(db, "Z-1"))

    def anderer_schritt(self, bediener, kennung="AS-9", art="probe"):
        self.sql("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                 "VALUES (?, ?, 'F-1', 'z', 'e', ?, '', '[]', '', 'anfrage', 'a1-po', ?)", kennung, art, bediener, self.vor())

    def test_neuer_empfaenger_vor_der_eskalation_zaehlt_neu(self):
        self.feature_fertig(stunden=30)
        self.assertEqual(self.tage(2), [[self.e_po()]] * 2)
        self.anderer_schritt("gruender")
        self.assertEqual(self.tage(4), [["gruender"], ["gruender"], ["gruender"], [STAB]])
        with kern.lesen() as db:
            text = db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = 'mahnung:F-1' AND code = 'escalation.raise'").fetchone()["inhalt"]
        self.assertIn("Nach 3 Tagesmahnungen an gruender", text)
        self.sql("UPDATE aussenschritte SET status = 'abgeschlossen'")  # nach der Eskalation bleibt es bei der einen
        self.assertEqual(self.tage(5), [[self.e_po()]] * 5)

    def test_neues_hindernis_beim_selben_empfaenger_zaehlt_neu(self):
        self.feature_fertig(stunden=30)
        self.anderer_schritt("gruender")
        self.assertEqual(self.tage(3), [["gruender"]] * 3)
        self.sql("UPDATE aussenschritte SET status = 'abgeschlossen'")
        self.anderer_schritt("gruender", kennung="AS-10")
        self.assertEqual(self.tage(4), [["gruender"], ["gruender"], ["gruender"], [STAB]])

    def test_messschritt_am_feature_wird_nur_einmal_gemahnt(self):
        self.feature_fertig(stunden=30)
        self.schritt(bezug="F-1", stunden=30)
        self.assertEqual(self.tage(4), [["gruender"], ["gruender"], ["gruender"], [STAB]])
        self.assertEqual(self.nachrichten("F-1"), [])
        self.sql("UPDATE aussenschritte SET status = 'abgeschlossen'")
        self.assertEqual(self.mahnen(), [("F-1", self.e_po())])

    def test_erinnerung_am_schritt_zaehlt_fuer_das_feature(self):
        self.feature_fertig(stunden=30)
        self.anderer_schritt("gruender")
        m = kern.modell()
        for _ in range(16):  # drei Kalendertage alle vier Stunden, vor der Eskalation
            takt._aussen_erinnern(m)
            self.mahnen()
            with kern.lesen() as db:
                heute = [z["vorgang"] for z in db.execute("SELECT vorgang, erstellt FROM nachrichten WHERE von = 'takt' AND an = 'gruender'")
                         if takt._mahn_tag(kern.zeit_lesen(z["erstellt"])) == takt._mahn_tag(self.zeit)]
            self.assertEqual(len(heute), 1, (self.zeit, heute))
            self.weiter(hours=4)

    def test_ein_neuer_vorfall_beginnt_neu(self):
        self.angehalten()
        self.tage(4)
        self.sql("UPDATE pausen SET bis = ?", self.vor())
        self.assertEqual(self.mahnen(), [])
        self.weiter(days=1)
        self.halt("Z-1", stunden=72)
        self.assertEqual(self.tage(4), [[STAB], [STAB], [STAB], ["gruender"]])
        self.assertEqual(self.eskalationen("Z-1"), ["gruender", "gruender"])

    def test_vorhandene_erinnerung_desselben_tages_wird_nicht_verdoppelt(self):
        self.eintrag("S-1", "story", "in_arbeit")
        self.schritt()
        m = kern.modell()
        for _ in range(5 * 6):  # fünf Tage, alle vier Stunden ein Durchgang wie im Takt
            takt._aussen_erinnern(m)
            vorher = self.heute()
            self.mahnen()
            if vorher:
                self.assertEqual(self.heute(), vorher, self.zeit)
            else:
                self.assertLessEqual(len(self.heute()), 1, self.zeit)
            self.weiter(hours=4)
        self.assertTrue(self.nachrichten("AS-1"))

    def heute(self):
        with kern.lesen() as db:
            return [z["id"] for z in db.execute("SELECT id, erstellt FROM nachrichten WHERE von = 'takt' AND vorgang IN ('AS-1', 'aussen_frist:AS-1', 'mahnung:AS-1')")
                    if takt._mahn_tag(kern.zeit_lesen(z["erstellt"])) == takt._mahn_tag(self.zeit)]


class Architekt(Grundlage):
    """k3"""

    def test_nur_an_den_architekten_eskalation_an_den_stab_nie_an_den_gruender(self):
        self.eintrag("S-1", "story", "in_arbeit")
        self.schritt(bediener=ARCHITEKT, stunden=24)
        self.assertEqual(self.tage(6), [[ARCHITEKT]] * 3 + [[STAB]] + [[ARCHITEKT]] * 2)
        self.assertEqual(self.eskalationen("AS-1"), [STAB])
        daten = copy.deepcopy(takt.mahnfristen())
        daten["faelle"]["messschritt"].update(an="gruender", eskalation="gruender")
        with mock.patch.object(takt, "mahnfristen", return_value=daten):
            self.assertEqual(self.tage(1), [[ARCHITEKT]])  # auch geänderte Daten schicken nichts an den Gründer
        self.assertEqual({an for an, _ in self.nachrichten("AS-1")}, {ARCHITEKT, STAB})
        # Gegenfall: Beim Messschritt des Gründers geht die Mahnung an den Gründer.
        self.schritt(bediener="gruender", stunden=24, kennung="AS-2")
        self.assertIn(("AS-2", "gruender"), self.mahnen())


class Erledigung(Grundlage):
    """k4"""

    def test_erledigung_schliesst_mahnungen_und_eskalation(self):
        self.ziel_fertig(stunden=24)
        self.tage(4)
        self.assertTrue(self.nachrichten("Z-1", nur_offen=True))
        self.status("Z-1", "abgenommen")
        self.assertEqual(self.mahnen(), [])
        self.assertEqual(self.nachrichten("Z-1", nur_offen=True), [])
        with kern.lesen() as db:
            self.assertIsNone(eskalation.offen(db, "Z-1"))

    def test_eskalation_als_auftrag_bleibt_bis_zur_erledigung_offen(self):
        """Liegt beim Stab schon eine Eskalation zum selben Bezug, kommt die Mahnung als Auftrag dazu; auch den schließt die nächste Tagesmahnung nicht."""
        self.eintrag("S-1", "story", "in_arbeit")
        self.schritt(bediener=ARCHITEKT, stunden=24)
        with kern.transaktion() as db:
            eskalation.melden(db, "takt", "S-1", "aussen_frist", STAB, "aussen_frist:AS-1", "t")
        self.weiter(days=1)
        self.tage(6)
        offen = self.nachrichten("AS-1", nur_offen=True)
        self.assertIn((STAB, "auftrag_an"), offen)
        self.assertEqual(self.eskalationen("AS-1"), [])
        self.sql("UPDATE aussenschritte SET status = 'abgeschlossen'")
        self.mahnen()
        self.assertEqual(self.nachrichten("AS-1", nur_offen=True), [])

    def test_zwei_messschritte_am_selben_bezug_eine_eskalation_bis_beide_erledigt_sind(self):
        self.eintrag("S-1", "story", "in_arbeit")
        self.schritt(bediener=ARCHITEKT, stunden=24)
        self.schritt(bediener=ARCHITEKT, stunden=24, kennung="AS-2")
        self.tage(5)
        with kern.lesen() as db:
            self.assertEqual([z["gegenstand"] for z in db.execute("SELECT gegenstand FROM eskalationen")], ["S-1"])
        self.assertEqual(self.eskalationen("AS-1") + self.eskalationen("AS-2"), [STAB])
        for kennung, offen in (("AS-1", True), ("AS-2", False)):
            self.sql("UPDATE aussenschritte SET status = 'abgeschlossen' WHERE id = ?", kennung)
            self.mahnen()
            eskalation.anlass_beenden()
            with kern.lesen() as db:
                self.assertEqual(eskalation.offen(db, "S-1") is not None, offen, kennung)

    def test_offene_sache_bleibt_offen(self):
        self.ziel_fertig(stunden=24)
        self.tage(4)
        self.assertEqual(len(self.nachrichten("Z-1", nur_offen=True)), 2)  # jüngste Mahnung und Eskalation

    def test_verworfen(self):
        self.feature_fertig(stunden=30)
        self.status("F-1", "verworfen")
        self.assertEqual(self.mahnen(), [])

    def test_messschritt_an_verworfenem_eintrag(self):
        self.eintrag("S-1", "story", "verworfen")
        self.schritt(stunden=30)
        self.assertEqual(self.mahnen(), [])

    def test_zurueckgestellt_dann_wieder(self):
        self.feature_fertig(stunden=30)
        self.defer("F-1")
        self.assertEqual(self.mahnen(), [])
        self.sql("UPDATE verben SET status = 'geschlossen'")
        self.assertEqual(len(self.mahnen()), 1)

    def test_angehaltenes_ziel_wird_gemahnt_was_darunter_ruht_nicht(self):
        self.feature_fertig(stunden=80)
        self.halt("Z-1", stunden=80)
        self.assertEqual(self.mahnen(), [("Z-1", STAB)])

    def test_zurueckgestelltes_angehaltenes_ziel(self):
        self.eintrag("Z-1", "ziel")
        self.halt("Z-1", stunden=80)
        self.defer("Z-1")
        self.assertEqual(self.mahnen(), [])

    def test_ruhend_onhold(self):
        self.eintrag("Z-1", "ziel", "onhold")
        self.eintrag("F-1", "feature", parent="Z-1")
        self.eintrag("S-1", "story", "abgenommen", parent="F-1", stunden=30)
        self.assertEqual(self.mahnen(), [])
        self.status("Z-1", "bereit")
        self.assertEqual(self.mahnen(), [("F-1", self.e_po())])
