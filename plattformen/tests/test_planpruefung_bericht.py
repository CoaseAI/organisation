"""S-485 (Z-38 A-k7; G-31, k7-Bericht, k7-Impuls-Rueckgabe): Auslöser im Takt, Bericht in der Vorlage, Bericht am Impuls."""
import copy
import datetime
import hashlib
import unittest
from unittest import mock

import test_planfreigabe as basis
from test_handlung_weg import architekt

import backlog
import freigabe
import handlung_weg
import kern
import planpruefer
import planpruefung
import planung
import takt


class S1739Texte(unittest.TestCase):
    FELD = "nicht_pruefbar: true, nicht nur einen Freitext"

    def test_wecktext_und_werkzeugtexte_nennen_das_feld(self):
        texte = {"wecktext": planpruefung._auftrag_text("PL-1", "a" * 64),
                 **{v.__name__: v.werkzeug["description"] for v in (backlog.planpruefung_lesen, backlog.pruefung_abgeben, backlog.pruefung_kriterium_abgeben)}}
        for name, text in texte.items():
            with self.subTest(text=name):
                self.assertIn(self.FELD, text)
        self.assertNotIn(self.FELD, backlog.probelauf_material.werkzeug["description"], "Gegenfall: ein Werkzeug ohne Bericht")

    def test_fingerabdruck_wird_berechnet_wie_bisher(self):
        """S-1739 (e): Checkliste, Prüfauftrag samt Wecktext und Modell, je für sich. Gegenfall: ein anderer Wecktext ändert nur den Prüfauftrag."""
        liste, vorlage = planpruefer.checkliste(), planpruefung._auftrag_text("{kennung}", "{plan_hash}")
        soll = {"checkliste": planpruefer._sha([liste["version"], liste["regeln"]]), "pruefauftrag": planpruefer._sha([liste["auftrag"], vorlage]),
                "modell": "m"}
        self.assertEqual(planpruefung._fingerabdruck("m"), soll)
        anders = planpruefer.fingerabdruck("anderer Weckauftrag", "m")
        self.assertEqual([f for f in soll if soll[f] != anders[f]], ["pruefauftrag"])
        self.assertEqual(planpruefer._sha(["ä", 1]), hashlib.sha256('["ä",1]'.encode()).hexdigest(), "die Rechnung selbst, ohne `_sha` gebildet")


class Ausloeser(basis.MitAntrag):
    def ausloesen(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            return planpruefung.ausloesen()

    def auftraege(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM planpruef_auftraege").fetchone()[0]

    def test_je_plan_hash_einmal(self):
        self.assertEqual(self.ausloesen(), {"neu": [self.p]})
        self.assertEqual(self.ausloesen(), {})
        daten = self.letzter("planung.pruefauftrag")["daten"]
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.assertEqual(self.ausloesen(), {"neu": [self.p]})
        self.assertNotEqual(self.letzter("planung.pruefauftrag")["daten"]["plan_hash"], daten["plan_hash"])
        self.assertEqual(self.auftraege(), 2)

    def test_kein_auftrag_mit_pruefung(self):
        self.ok(self.bericht())
        self.assertEqual((self.ausloesen(), self.auftraege()), ({}, 0))

    def test_kein_auftrag_ohne_identitaet_ausgeschaltet_oder_bestand(self):
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.ausloesen()
        self.sql("UPDATE planungen SET planpruefung = 'alt'")
        self.ausloesen()
        self.sql("UPDATE planungen SET planpruefung = 'pflicht'")
        self.sql("UPDATE planpruefer_identitaeten SET widerrufen = ?", kern.jetzt_iso())
        self.ausloesen()
        self.assertEqual(self.auftraege(), 0)

    def test_kein_auftrag_in_der_vorlage(self):
        self.sql("UPDATE planungen SET status = 'vorlage' WHERE id = ?", self.p)
        self.assertEqual((self.ausloesen(), self.auftraege()), ({}, 0))

    def test_weigerung_einer_planung_beendet_den_takt_nicht(self):
        with mock.patch.object(planung, "eingabepaket", side_effect=kern.Verweigert("planinhalt_unvollstaendig")):
            self.assertEqual(takt._nebenher("planpruefung", planpruefung.ausloesen), {"fehler": {self.p: "planinhalt_unvollstaendig"}})

    def test_frist_nur_mit_wert_des_gruenders(self):
        self.ausloesen()
        spaeter = kern.jetzt() + datetime.timedelta(minutes=30)
        with kern.lesen() as db, mock.patch.object(kern, "jetzt", lambda: spaeter):
            self.assertEqual(planpruefung.ueberfaellig(db, self.p), [])
            kern.konfiguration_setzen(planpruefer_frist_min=60)
            self.assertEqual(planpruefung.ueberfaellig(db, self.p), [])
            kern.konfiguration_setzen(planpruefer_frist_min=20)
            self.assertEqual([z["planung"] for z in planpruefung.ueberfaellig(db, self.p)], [self.p])
        self.assertNotIn("planpruefer_frist_min", kern.KONFIG_STANDARD)


    def vorlage(self):
        with self.als("a1-po"):
            return self.ok(planung.planung_lesen(self.p))

    def test_takt_haelt_die_verstrichene_frist_einmal_fest(self):
        self.ausloesen()
        self.sql("UPDATE planpruef_auftraege SET ts = '2020-01-01T00:00:00Z'")
        self.assertEqual(self.ausloesen(), {})  # ohne Wert des Gründers
        kern.konfiguration_setzen(planpruefer_frist_min=20)
        self.assertEqual(self.ausloesen(), {"ueberfaellig": [self.p]})
        self.assertEqual(self.letzter("planung.pruefauftrag_ueberfaellig")["daten"]["planung"], self.p)
        self.assertIn("pruefung_ueberfaellig", self.vorlage())
        self.assertEqual(self.ausloesen(), {})
        self.ok(self.bericht())
        self.assertNotIn("pruefung_ueberfaellig", self.vorlage())

    def test_mit_bericht_verstreicht_keine_frist(self):
        self.ausloesen()
        self.ok(self.bericht())
        self.sql("UPDATE planpruef_auftraege SET ts = '2020-01-01T00:00:00Z'")
        kern.konfiguration_setzen(planpruefer_frist_min=20)
        self.assertEqual(self.ausloesen(), {})

    def test_geaenderte_checkliste_bekommt_einen_neuen_auftrag(self):
        self.ok(self.bericht())
        anders = copy.deepcopy(planpruefer.checkliste())
        anders["auftrag"] += " Mehr."
        with mock.patch.object(planpruefer, "checkliste", lambda daten=None: anders):
            self.assertEqual(self.ausloesen(), {"neu": [self.p]})
            self.assertEqual(self.ausloesen(), {})

    def test_nach_widerruf_bekommt_der_plan_einen_auftrag_fuer_den_neuen(self):
        self.ok(self.bericht())
        self.sql("UPDATE planpruefer_identitaeten SET widerrufen = ?", kern.jetzt_iso())
        self.sql("INSERT INTO planpruefer_identitaeten (agent, erteilt) VALUES ('a1-autor-2', ?)", kern.jetzt_iso())
        self.assertEqual(self.ausloesen(), {"neu": [self.p]})


    def widerrufen(self):
        self.sql("UPDATE planpruefer_identitaeten SET widerrufen = ?", kern.jetzt_iso())
        self.sql("INSERT INTO planpruefer_identitaeten (agent, erteilt) VALUES ('a1-autor-2', ?)", kern.jetzt_iso())

    def test_nach_auftrag_bericht_und_widerruf_beginnt_ein_neuer_auftrag(self):
        kern.konfiguration_setzen(planpruefer_frist_min=20)
        self.ausloesen()
        self.sql("UPDATE planpruef_auftraege SET ts = '2020-01-01T00:00:00Z'")
        self.assertEqual(self.ausloesen(), {"ueberfaellig": [self.p]})
        self.ok(self.bericht())
        self.widerrufen()
        self.assertNotIn("pruefung_ueberfaellig", self.vorlage())
        self.assertEqual(self.ausloesen(), {"neu": [self.p]})  # mit neuer Frist
        self.assertEqual((self.ausloesen(), self.auftraege()), ({}, 1))
        self.sql("UPDATE planpruef_auftraege SET ts = '2020-01-01T00:00:00Z'")
        self.assertEqual(self.ausloesen(), {"ueberfaellig": [self.p]})

    def test_neuer_antrag_mit_gleichem_plan_beginnt_eine_neue_frist(self):
        kern.konfiguration_setzen(planpruefer_frist_min=20)
        self.ausloesen()
        self.sql("UPDATE planpruef_auftraege SET ts = '2020-01-01T00:00:00Z', ueberfaellig = '2020-01-02T00:00:00Z'")
        self.sql("UPDATE planungen SET freigabe = 'A-999' WHERE id = ?", self.p)
        self.assertNotIn("pruefung_ueberfaellig", self.vorlage())
        self.assertEqual((self.ausloesen(), self.auftraege()), ({"neu": [self.p]}, 1))

    def test_ueberfaellig_steht_nur_zum_jetzigen_stand_und_eingeschaltet_in_der_vorlage(self):
        self.ausloesen()
        self.sql("UPDATE planpruef_auftraege SET ueberfaellig = ?", kern.jetzt_iso())
        self.assertIn("pruefung_ueberfaellig", self.vorlage())
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.assertNotIn("pruefung_ueberfaellig", self.vorlage())
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.assertNotIn("pruefung_ueberfaellig", self.vorlage())


class Bericht(basis.MitAntrag):
    def vorlage(self):
        with self.als("a1-po"):
            return self.ok(planung.planung_lesen(self.p))

    def test_agent_liest_den_bericht(self):
        self.assertNotIn("pruefung", self.vorlage())
        self.ok(self.bericht("nicht_bestanden", [basis.befund()]))
        gelesen = self.vorlage()["pruefung"]
        self.assertEqual((gelesen["ergebnis"], gelesen["befunde"]), ("nicht_bestanden", [basis.befund()]))
        self.assertNotIn("impuls", gelesen)

    def test_vorlage_kennzeichnet_den_ungueltigen_bericht(self):
        self.ok(self.bericht())
        self.assertIs(self.vorlage()["pruefung"]["gueltig"], True)
        anders = copy.deepcopy(planpruefer.checkliste())
        anders["auftrag"] += " Mehr."
        with mock.patch.object(planpruefer, "checkliste", lambda daten=None: anders):
            self.assertIs(self.vorlage()["pruefung"]["gueltig"], False)
        self.sql("UPDATE planpruefer_identitaeten SET widerrufen = ?", kern.jetzt_iso())
        self.assertIs(self.vorlage()["pruefung"]["gueltig"], False)

    def test_bericht_lehnt_nichts_selbst_ab(self):
        self.ok(self.bericht("nicht_bestanden", [basis.befund()]))
        self.assertEqual(self.planung_von(self.story)["status"], "beantragt")
        self.assertIsNone(self.letzter("planung.impuls"))


class Rueckgabe(basis.MitAntrag):
    def grund(self):
        with self.als(None):
            self.ok(freigabe.ablehnen(self.antrag, "gruender", "zu groß", "schnitt"))
        with kern.lesen() as db:
            return planung.impulse_mit_antworten(db, self.p)[-1]["grund"]

    def test_impuls_traegt_bericht_und_regel(self):
        kennung = self.ok(self.bericht("nicht_bestanden", [basis.befund()]))["id"]
        self.assertEqual(self.grund(), f"zu groß (Planprüfung {kennung}, nicht_bestanden: PF-2)")

    def test_ohne_passenden_bericht_bleibt_der_grund(self):
        self.ok(self.bericht("nicht_bestanden", [basis.befund()]))
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.assertEqual(self.grund(), "zu groß")

    def test_widerrufener_bericht_haengt_nicht_am_grund(self):
        self.ok(self.bericht("nicht_bestanden", [basis.befund()]))
        self.sql("UPDATE planpruefer_identitaeten SET widerrufen = ?", kern.jetzt_iso())
        self.assertEqual(self.grund(), "zu groß")

    def test_leerer_grund_bleibt_verweigert(self):
        self.ok(self.bericht("nicht_bestanden", [basis.befund()]))
        for grund in ("", " "):
            with self.subTest(grund=grund), self.als(None):
                self.nein(freigabe.ablehnen(self.antrag, "gruender", grund, "schnitt"), "pflichtfeld_leer:grund")
        self.assertEqual(self.planung_von(self.story)["status"], "beantragt")

    def test_architekt_nur_schnitt(self):
        with kern.im_kontext(architekt("chat")):
            self.verweigert("impuls_nur_schnitt", lambda: planpruefung.impuls_art_pruefen("ziele"))
            planpruefung.impuls_art_pruefen("schnitt")
        with self.als(None):
            planpruefung.impuls_art_pruefen("ziele")

    def test_architekt_lehnt_nur_mit_schnitt_ab(self):
        # Die Bindung der Zeile E16-01 (nur Terminal oder wirksame Vollmacht) prüft test_handlung_weg; hier geht es um die Grenze dahinter.
        with kern.im_kontext(architekt("chat")), mock.patch.object(handlung_weg, "architektenweg_pruefen", lambda *a: None):
            self.nein(freigabe.ablehnen(self.antrag, "gruender", "g", "ziele"), "impuls_nur_schnitt")
            self.nein(freigabe.ablehnen(self.antrag, "gruender", "g"), "impuls_art_fehlt")
        self.assertEqual(self.planung_von(self.story)["status"], "beantragt")


class Impuls(basis.Aufbau):
    """`planung impuls` in der Vorlage: dieselbe Grenze wie beim Ablehnen."""

    def test_architekt_nur_schnitt_und_nie_ohne_art(self):
        with kern.im_kontext(architekt("chat")):
            self.nein(planung.impuls_mensch("gruender", self.p, "g", "ziele"), "impuls_nur_schnitt")
            self.nein(planung.impuls_mensch("gruender", self.p, "g"), "impuls_art_fehlt")
        self.assertEqual(self.planung_von(self.story)["status"], "vorlage")

    def test_gruender_nennt_die_art(self):
        with self.als(None):
            self.nein(planung.impuls_mensch("gruender", self.p, "g"), "impuls_art_fehlt")
            self.ok(planung.impuls_mensch("gruender", self.p, "g", "ziele"))
        self.assertEqual(self.planung_von(self.story)["status"], "impuls")

    def test_ausgeschaltet_bleibt_ziele_der_standard(self):
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False), self.als(None):
            self.ok(planung.impuls_mensch("gruender", self.p, "g"))
        self.assertEqual(self.planung_von(self.story)["status"], "impuls")


if __name__ == "__main__":
    unittest.main()
