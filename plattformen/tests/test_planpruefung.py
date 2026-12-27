"""S-483 (Z-38 A-k7; G-9, G-16, Z36-k7, k7-Richtwert): Prüfregeln des Planprüfers, solange er ausgeschaltet ist ohne Wirkung. Alle Werte sind Testwerte."""
import copy
import hashlib
import json
import unittest
from unittest import mock

from hilfe import FirmaTest

import backlog
import freigabe
import kern
import planpruefer
import planlinter
import planpruefung
import planung

PRUEFER = "a1-autor-1"


class Checkliste(unittest.TestCase):
    def test_checkliste_hat_regel_ids_und_festen_auftrag(self):
        daten = planpruefer.checkliste()
        ids = [r["id"] for r in daten["regeln"]]
        self.assertEqual((ids[0], ids[37], ids[38], ids[-1], len(ids)), ("R-1", "R-38", "RN-1", "RN-12", 50))
        self.assertIn("`urteil`", daten["auftrag"])

    def test_negativ_geaenderte_checkliste_verweigert(self):
        daten = planpruefer.checkliste()
        for aendern in (lambda d: d["regeln"].pop(), lambda d: d["regeln"].append({"id": "R-99", "text": "x", "schwere": ""}),
                        lambda d: d["regeln"][0].update(schwere="egal"), lambda d: d.update(auftrag=" "), lambda d: d["regeln"][0].update(text="")):
            falsch = copy.deepcopy(daten)
            aendern(falsch)
            with self.assertRaises(kern.Verweigert) as fang:
                planpruefer.checkliste(falsch)
            self.assertEqual(fang.exception.grund, "planpruefer_checkliste_ungueltig")

    def test_eingabe_hash_folgt_auftrag_und_paket(self):
        paket = {"planung": "PL-1", "plan_hash": "a" * 64, "planinhalt": {"stories": []}}
        stand = planpruefer.eingabe_sha256(paket)
        anders = copy.deepcopy(planpruefer.checkliste())
        anders["auftrag"] += " Mehr."
        self.assertNotEqual(planpruefer.eingabe_sha256(paket, anders), stand)
        self.assertNotEqual(planpruefer.eingabe_sha256({**paket, "plan_hash": "b" * 64}), stand)
        with self.assertRaises(kern.Verweigert):
            planpruefer.eingabe_sha256({**paket, "hinweis_des_stabs": "x"})


class Aufbau(FirmaTest):
    EIN = True

    def setUp(self):
        super().setUp()
        self.feature = self.feature_bereit()
        self.story = self.story_bereit(self.feature, freigeben=False, pruefung="unittest")
        self.alt = self.story_bereit(self.feature, freigeben=False)
        self.p = self.planung_von(self.story)["id"]
        self.teams_fertig(self.p)
        if self.EIN:
            schalter = mock.patch.object(planpruefung, "eingeschaltet", lambda db: True)
            schalter.start()
            self.addCleanup(schalter.stop)
            self.saetze(1.0, 1.0)
            self.b(self.ZIELBUDGET_EUR)

    def b(self, betrag):
        with kern.lesen() as db:
            ziel = planung._ziele(db, self.p)[0]
        self.sql("INSERT OR REPLACE INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) "
                 "VALUES ('A-900', 'ziel', ?, 'w', 'w', 'r', 'r', 'n', 'stabs-agent', 'erteilt', ?)",
                 json.dumps({"eintrag": ziel}), kern.jetzt_iso())
        self.sql("DELETE FROM zielfreigabe_b WHERE freigabe = 'A-900'")
        if betrag is not None:
            self.sql("INSERT INTO zielfreigabe_b (freigabe, b_eur, ts) VALUES ('A-900', ?, ?)", betrag, kern.jetzt_iso())

    def saetze(self, story, schritt):
        kern.konfiguration_setzen(satz_story_usd=story, satz_aussenschritt_usd=schritt, eur_je_usd=1.0)

    def sql(self, befehl, *werte):
        with kern.transaktion() as db:
            db.execute(befehl, werte)

    def beantragen(self, **mehr):
        with self.als("stabs-agent"):
            return freigabe.freigabe_anfragen("planung", "P", "w", "r", "rb", "n", {"planung": self.p, **mehr})

    def erteilen(self, antrag, mensch="gruender"):
        with self.als(None):
            return freigabe.erteilen(antrag, mensch)

    def status(self, eintrag):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (eintrag,)).fetchone()["status"]

    def verwerfliste(self):
        return [{"eintrag": self.alt, "grund": "abgelöst"}]


class Richtwert(Aufbau):
    def test_planbudget_unter_richtwert(self):
        self.saetze(10000.0, 1.0)
        antwort = self.nein(self.beantragen(), "planbudget_unter_richtwert")
        self.assertEqual(antwort["daten"]["richtwert_eur"], 20000.0)
        self.assertEqual(self.planung_von(self.story)["status"], "vorlage")

    def test_planbudget_gleich_richtwert_genuegt(self):
        self.saetze(self.ZIELBUDGET_EUR / 2, 1.0)
        self.ok(self.beantragen())

    def test_ohne_b_wird_der_antrag_verweigert(self):
        self.b(None)
        self.nein(self.beantragen(), "b_fehlt")
        self.assertEqual(self.planung_von(self.story)["status"], "vorlage")

    def test_fehlender_satz_wird_verweigert_und_nie_ersetzt(self):
        for wert in (None, 0, -1, True, "4"):
            with self.subTest(wert=wert):
                self.saetze(wert, 1.0)
                self.nein(self.beantragen(), "richtsatz_fehlt")
        self.assertFalse(set(planpruefung.SAETZE) & set(kern.KONFIG_STANDARD))

    def test_bestand_laeuft_ohne_die_regeln(self):
        self.saetze(10000.0, 1.0)
        self.sql("UPDATE planungen SET planpruefung = 'alt' WHERE id = ?", self.p)
        self.ok(self.beantragen())


class Ausgeschaltet(Aufbau):
    EIN = False

    def test_ohne_saetze_laeuft_der_antrag_wie_bisher(self):
        self.ok(self.erteilen(self.ok(self.beantragen())["id"]))

    def test_antrag_mit_liste_und_bericht_verweigert(self):
        self.nein(self.beantragen(verwerfliste=self.verwerfliste()), "planpruefer_ausgeschaltet")
        self.ok(self.beantragen())
        with self.als(PRUEFER):
            self.nein(planpruefung.pruefung_abgeben(self.p, "a" * 64, {}), "planpruefer_ausgeschaltet")


class Verwerfliste(Aufbau):
    def test_wirkt_mit_der_freigabe_und_steht_im_plan_hash(self):
        with kern.lesen() as db:
            ohne = planung.plan_hash(db, self.p)["sha256"]
        antrag = self.ok(self.beantragen(verwerfliste=self.verwerfliste()))["id"]
        with kern.lesen() as db:
            paket = planung.eingabepaket(db, self.p)
            stand = planung._plan_hash_der_vorlage(db, self.p)
        self.assertNotEqual(paket["plan_hash"], ohne)
        self.assertTrue(stand["wie_beantragt"])
        self.assertIn({"art": "verwerfen", **self.verwerfliste()[0]}, paket["planinhalt"]["geplante_knoten"])
        self.assertEqual(self.status(self.alt), "bereit")
        self.ok(self.erteilen(antrag))
        self.assertEqual((self.status(self.alt), self.status(self.story)), ("verworfen", "bereit"))
        with kern.lesen() as db:
            self.assertEqual(planung.plan_hash(db, self.p)["sha256"], paket["plan_hash"])

    def test_nur_der_gruender_erteilt(self):
        antrag = self.ok(self.beantragen(verwerfliste=self.verwerfliste()))["id"]
        self.nein(self.erteilen(antrag, "sparring"), "nur_gruender_terminal")
        self.assertEqual(self.status(self.alt), "bereit")

    def test_nach_dem_ausschalten_wird_nicht_still_freigegeben(self):
        antrag = self.ok(self.beantragen(verwerfliste=self.verwerfliste()))["id"]
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.nein(self.erteilen(antrag), "planpruefer_ausgeschaltet")

    def test_ungueltige_liste_verweigert(self):
        z = {"eintrag": self.alt, "grund": "g"}
        for liste in ("text", [{"eintrag": self.alt}], [z, z], [{**z, "eintrag": "S-999"}], [{**z, "eintrag": "Z-1"}], [z, {**z, "eintrag": self.feature}]):
            with self.subTest(liste=liste):
                self.nein(self.beantragen(verwerfliste=liste), "verwerfliste_ungueltig")
        self.nein(self.beantragen(verwerfliste=[{**z, "grund": " "}]), "pflichtfeld_leer:grund")

    def test_leeres_pflichtfeld_des_zu_verwerfenden_haelt_nicht_auf(self):
        self.sql("UPDATE eintraege SET braucht = '' WHERE id = ?", self.alt)
        self.nein(self.beantragen(), "vorlage_pflichtfeld_leer")
        self.ok(self.beantragen(verwerfliste=self.verwerfliste()))

    def test_unbekannte_faehigkeit_des_zu_verwerfenden_haelt_nicht_auf(self):
        self.sql("UPDATE eintraege SET faehigkeiten = 'gibt-es-nicht' WHERE id = ?", self.alt)
        self.nein(self.beantragen(), "faehigkeit_unbekannt")
        self.ok(self.erteilen(self.ok(self.beantragen(verwerfliste=self.verwerfliste()))["id"]))
        self.assertEqual(self.status(self.alt), "verworfen")

    def test_negativ_unbekannte_faehigkeit_einer_anderen_story_haelt_auf(self):
        self.sql("UPDATE eintraege SET faehigkeiten = 'gibt-es-nicht' WHERE id = ?", self.story)
        self.nein(self.beantragen(verwerfliste=self.verwerfliste()), "faehigkeit_unbekannt")

    def test_negativ_luecke_an_laufender_arbeit_haelt_die_erteilung_auf(self):
        self.sql("UPDATE eintraege SET faehigkeiten = 'gibt-es-nicht' WHERE id = ?", self.alt)
        antrag = self.ok(self.beantragen(verwerfliste=self.verwerfliste()))["id"]
        hindernis = {"eintrag": self.alt, "agent": "a1-autor-1", "run": "L-1", "bis": ""}
        with mock.patch.object(backlog, "_laeuft", lambda *a, **k: hindernis):
            self.nein(self.erteilen(antrag), "faehigkeit_unbekannt")
        self.assertEqual(self.planung_von(self.story)["status"], "beantragt")

    def test_planlinter_liest_ohne_die_verwerfliste_und_mit_den_zurueckstellungen_des_antrags(self):
        with kern.lesen() as db:
            alles, plan = planlinter.plan_lesen(db, self.p), planlinter.plan_lesen(db, self.p, ohne={self.alt}, vorgemerkt=["Z-9:k1"])
        self.assertIn(self.alt, [s["id"] for s in alles["stories"]])
        self.assertNotIn(self.alt, [s["id"] for s in plan["stories"]])
        self.assertFalse([k for k in plan["graph"]["knoten"] if self.alt in k.split(":")])
        self.assertEqual((alles["zurueckgestellt"], plan["zurueckgestellt"]), ([], ["Z-9:k1"]))
        gesehen = []
        with mock.patch.object(planlinter, "tor", lambda db, kennung, m=None, ohne=(), vorgemerkt=(): gesehen.append((set(ohne), list(vorgemerkt)))):
            self.ok(self.erteilen(self.ok(self.beantragen(verwerfliste=self.verwerfliste()))["id"]))
        self.assertEqual(gesehen, [({self.alt}, [])] * 2)

    def test_leeres_pflichtfeld_einer_anderen_story_haelt_auf(self):
        self.sql("UPDATE eintraege SET braucht = '' WHERE id = ?", self.story)
        self.nein(self.beantragen(verwerfliste=self.verwerfliste()), "vorlage_pflichtfeld_leer")

    def test_teil_nur_aus_der_verwerfliste_gilt_als_leer(self):
        with kern.lesen() as db, self.assertRaises(kern.Verweigert) as fang:
            planung._planinhalt_pruefen(db, self.p, {self.story, self.alt})
        self.assertEqual(fang.exception.grund, "planinhalt_fehlt:stories")

    def messungen(self):
        with kern.lesen() as db:
            return {z["kriterium"] for z in db.execute("SELECT kriterium FROM aussenschritte WHERE art = 'messung'")}

    def test_keine_messung_zu_verworfener_story(self):
        self.sql("UPDATE kriterien SET messbar = 'Zahl, misst Gruender' WHERE eintrag IN (?, ?)", self.story, self.alt)
        self.ok(self.erteilen(self.ok(self.beantragen(verwerfliste=self.verwerfliste()))["id"]))
        self.assertIn(f"{self.story}:s1", self.messungen())
        self.assertNotIn(f"{self.alt}:s1", self.messungen())

    def test_keine_messung_zu_nur_vorgemerktem(self):
        self.sql("UPDATE kriterien SET messbar = 'Zahl, misst Gruender' WHERE eintrag IN (?, ?)", self.story, self.alt)
        antrag = self.ok(self.beantragen(verwerfliste=self.verwerfliste()))["id"]
        with mock.patch.object(planpruefung, "verwerfliste_wirken", lambda db, vorbereitet, m: None):
            self.ok(self.erteilen(antrag))
        self.assertIn(f"{self.story}:s1", self.messungen())
        self.assertNotIn(f"{self.alt}:s1", self.messungen())

    def test_richtwert_ohne_messung_der_verwerfliste(self):
        self.sql("UPDATE kriterien SET messbar = 'Zahl, misst Gruender' WHERE eintrag = ?", self.alt)

        def richtwert(**mehr):
            with kern.lesen() as db:
                return planpruefung.richtwert_eur(db, self.p, planung.planinhalt(db, self.p, gegenstand={"planung": self.p, **mehr}))

        self.assertEqual((richtwert(), richtwert(verwerfliste=self.verwerfliste())), (3.0, 1.0))
        self.sql("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", self.alt)
        self.assertEqual(richtwert(), 1.0)

    def test_leeres_pflichtfeld_an_laufender_arbeit_haelt_die_erteilung_auf(self):
        self.sql("UPDATE eintraege SET braucht = '' WHERE id = ?", self.alt)
        antrag = self.ok(self.beantragen(verwerfliste=self.verwerfliste()))["id"]
        hindernis = {"eintrag": self.alt, "agent": "a1-autor-1", "run": "L-1", "bis": ""}
        with mock.patch.object(backlog, "_laeuft", lambda *a, **k: hindernis):
            self.assertEqual(self.nein(self.erteilen(antrag), "vorlage_pflichtfeld_leer")["daten"]["luecken"], [f"{self.alt}:braucht"])
        self.assertEqual(self.planung_von(self.story)["status"], "beantragt")
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.status(self.alt), "verworfen")

    def test_verwerfliste_reisst_keine_luecke(self):
        self.nein(self.beantragen(verwerfliste=[{"eintrag": self.feature, "grund": "weg"}]), "abdeckung_fehlt")


class Pruefvermerk(Aufbau):
    def setUp(self):
        super().setUp()
        self.ok(self.beantragen())
        with kern.lesen() as db:
            self.paket = planung.eingabepaket(db, self.p)
        self.eingabe = planpruefer.eingabe_sha256(self.paket)
        self.ergebnis = {"planung": self.p, "plan_hash": self.paket["plan_hash"], "urteil": "bestanden", "befunde": []}

    def abgeben(self, wer=PRUEFER, eingabe=None, **anders):
        with self.als(wer):
            return planpruefung.pruefung_abgeben(self.p, self.eingabe if eingabe is None else eingabe, {**self.ergebnis, **anders})

    def identitaet(self, wer=PRUEFER, widerrufen=""):
        self.sql("INSERT OR REPLACE INTO planpruefer_identitaeten (agent, erteilt, widerrufen) VALUES (?, ?, ?)", wer, kern.jetzt_iso(), widerrufen)

    def test_planung_pruefung_sha256_identitaet_ergebnis(self):
        self.identitaet()
        self.ok(self.abgeben())
        daten = self.letzter("planung.pruefung")["daten"]
        with kern.lesen() as db:
            zeile = planpruefung.letzte_pruefung(db, self.p)
        self.assertEqual(daten["bericht_sha256"], hashlib.sha256(zeile["bericht"].encode("utf-8")).hexdigest())
        self.assertEqual((daten["eingabe_sha256"], daten["plan_hash"], daten["ergebnis"], daten["wer"]),
                         (self.eingabe, self.paket["plan_hash"], "bestanden", PRUEFER))
        self.nein(self.abgeben(), "pruefung_bereits_da")

    def test_ohne_erteilte_identitaet_verweigert(self):
        self.nein(self.abgeben(), "nur_planpruefer")
        self.identitaet(widerrufen=kern.jetzt_iso())
        self.nein(self.abgeben(), "nur_planpruefer")

    def test_pruefer_gleich_stab_oder_planer_verweigert_auch_mit_identitaet(self):
        for wer in ("stabs-agent", "einheit-a-po", "a1-po"):
            with self.subTest(wer=wer):
                self.identitaet(wer)
                self.nein(self.abgeben(wer), "pruefer_nicht_unabhaengig")
        with kern.lesen() as db, self.assertRaises(kern.Verweigert) as fang:
            planpruefung.unabhaengig_pruefen(db, self.p, "unternehmensarchitekt", kern.modell())
        self.assertEqual(fang.exception.grund, "pruefer_nicht_unabhaengig")

    def test_pruefung_eingabe_abweichend_verweigert(self):
        self.identitaet()
        for eingabe in ("", "b" * 64, self.paket["plan_hash"]):
            self.nein(self.abgeben(eingabe=eingabe), "pruefung_eingabe_abweichend")
        self.nein(self.abgeben(plan_hash="b" * 64), "planpruefer_ergebnis_ungueltig")


    def aktuell(self):
        with kern.lesen() as db:
            self.paket = planung.eingabepaket(db, self.p)
        self.eingabe = planpruefer.eingabe_sha256(self.paket)
        self.ergebnis = {**self.ergebnis, "plan_hash": self.paket["plan_hash"]}

    def gilt(self):
        with kern.lesen() as db:
            return planpruefung.bedingungen_pruefen(db, self.p)["pruefung"]

    def test_zurueck_zum_geprueften_plan_gilt_der_alte_bericht(self):
        self.identitaet()
        erster = self.ok(self.abgeben())["id"]
        with kern.lesen() as db:
            vorher = db.execute("SELECT braucht FROM eintraege WHERE id = ?", (self.story,)).fetchone()[0]
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.aktuell()
        zweiter = self.ok(self.abgeben())["id"]
        self.assertEqual(self.gilt(), zweiter)
        self.sql("UPDATE eintraege SET braucht = ? WHERE id = ?", vorher, self.story)
        self.assertEqual(self.gilt(), erster)

    def test_geaenderte_checkliste_erlaubt_eine_neue_pruefung(self):
        self.identitaet()
        self.ok(self.abgeben())
        anders = copy.deepcopy(planpruefer.checkliste())
        anders["auftrag"] += " Mehr."
        with mock.patch.object(planpruefer, "checkliste", lambda daten=None: anders):
            with self.assertRaises(kern.Verweigert) as fang:
                self.gilt()
            self.assertEqual(fang.exception.grund, "pruefung_eingabe_abweichend")
            self.aktuell()
            neu = self.ok(self.abgeben())["id"]
            self.assertEqual(self.gilt(), neu)

    def test_nach_widerruf_prueft_eine_neue_identitaet_denselben_plan(self):
        self.identitaet()
        self.ok(self.abgeben())
        self.identitaet("a1-autor-2")
        self.nein(self.abgeben("a1-autor-2"), "pruefung_bereits_da")
        self.identitaet(widerrufen=kern.jetzt_iso())
        neu = self.ok(self.abgeben("a1-autor-2"))["id"]
        self.assertEqual(self.gilt(), neu)

    def test_von_zwei_gueltigen_berichten_gilt_der_nicht_bestandene(self):
        self.identitaet()
        self.ok(self.abgeben())
        self.identitaet("a1-autor-2")
        self.sql("INSERT INTO planpruefungen SELECT 'PP-900', planung, plan_hash, eingabe_sha256, bericht, bericht_sha256, 'nicht_bestanden', 'a1-autor-2', ts "
                 "FROM planpruefungen")
        with self.assertRaises(kern.Verweigert) as fang:
            self.gilt()
        self.assertEqual(fang.exception.grund, "pruefung_nicht_bestanden")


class Migration(FirmaTest):
    def test_bestand_bekommt_alt_und_ein_zweiter_lauf_stellt_nichts_um(self):
        p = self.planung_von(self.feature_bereit())["id"]
        schritt = next(s for n, s in kern.MIGRATIONEN if n.endswith("_planpruefung"))

        def stand(db):
            return db.execute("SELECT planpruefung FROM planungen WHERE id = ?", (p,)).fetchone()[0]

        with kern.transaktion() as db:
            self.assertEqual(stand(db), "pflicht")
            db.execute("ALTER TABLE planungen DROP COLUMN planpruefung")
            schritt(db, set())
            self.assertEqual(stand(db), "alt")
            db.execute("UPDATE planungen SET planpruefung = 'unbekannt' WHERE id = ?", (p,))
            schritt(db, set())
            self.assertEqual(stand(db), "unbekannt")
            self.assertTrue(planung.regel_gilt(db, p, "planpruefung"))


if __name__ == "__main__":
    unittest.main()
