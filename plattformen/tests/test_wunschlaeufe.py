"""OPL-250 (S-1072, F-305 k5): Wunschläufe. Eine Messanforderung nennt einen Wunsch-Rechner (MR1, MR2, Main oder Container) mit Frist; läuft die Frist ab,
fällt die Messung auf den festen Rückfall (Main) zurück; die Gegenmessung hat einen eigenen Zustand (`gegenmessung`). Rechner, Nachweis und Fernlauf sind
nachgestellt wie in `test_messpacht.FernAufbau`; an echter Hardware prüft dieser Test nichts."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from hilfe import FirmaTest  # setzt sys.path auf plattformen/; muss vor den übrigen Modulen stehen

import kern
import messlauf
import test_messlauf
import test_messpacht as pacht_test # als Modul, damit unittest die Tests von dort hier nicht noch einmal sammelt

EINTRAG, ANFORDERUNG = pacht_test.EINTRAG, pacht_test.Pacht.anforderung
MR1 = {**EINTRAG, "kennung": "MR1"}
MR2 = {**EINTRAG, "kennung": "MR2", "adresse": "mess@rechner2"}
MODELL = {"platforms": {**pacht_test.MODELL["platforms"], "messrechner": [MR1, MR2]}}
JETZT = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)


class Wunsch(FirmaTest):
    """Prüfung und Festhalten des Wunsches."""

    def setUp(self):
        super().setUp()
        kern.konfiguration_setzen(messlauf_fernvergabe=True)
        self.zeile = ANFORDERUNG(self, "ML-901", zustand="angefordert")

    def stand(self, kennung="ML-901", jetzt=JETZT):
        with kern.lesen() as db:
            return messlauf.wunsch_stand(db, kennung, jetzt)

    def setzen(self, wunsch="MR1", frist_s=60, jetzt=JETZT, kennung="ML-901"):
        with kern.transaktion() as db:
            return messlauf.wunsch_setzen(db, kennung, wunsch, frist_s, jetzt=jetzt)

    def test_die_vier_orte_gelten_unabhaengig_von_der_schreibweise(self):
        for wunsch, erwartet in (("MR1", "MR1"), ("mr2", "MR2"), (" main ", "Main"), ("CONTAINER", "Container")):
            with self.subTest(wunsch=wunsch):
                self.assertEqual(messlauf.wunsch_pruefen(wunsch, 30), erwartet)

    def test_unbekannter_ort_und_ungueltige_frist_werden_verweigert(self):
        for wunsch, frist in (("MR3", 30), ("", 30), ("MR1", 0), ("MR1", -5), ("MR1", 3601), ("MR1", "60"), ("MR1", True), ("MR1", 1.5)):
            with self.subTest(wunsch=wunsch, frist=frist):
                with self.assertRaises(kern.Verweigert) as r:
                    messlauf.wunsch_pruefen(wunsch, frist)
                self.assertTrue(r.exception.grund.startswith("wunsch_"))

    def test_der_rueckfall_ist_fest_main(self):
        self.assertEqual(messlauf.WUNSCH_RUECKFALL, "Main")
        self.assertIn(messlauf.WUNSCH_RUECKFALL, messlauf.WUNSCH_ORTE)

    def test_ohne_wunsch_kein_stand_auch_ohne_tabelle(self):
        self.assertIsNone(self.stand())

    def test_wunsch_wird_mit_frist_festgehalten_und_steht_in_der_kette(self):
        antwort = self.setzen("mr2", 90)
        self.assertEqual((antwort["wunsch"], antwort["stand"], antwort["rueckfall"]), ("MR2", "offen", "Main"))
        stand = self.stand()
        self.assertEqual((stand["wunsch"], stand["ort"], stand["abgelaufen"], stand["stand"]), ("MR2", "MR2", False, "offen"))
        self.assertEqual(datetime.fromisoformat(stand["frist"]), JETZT + timedelta(seconds=90))
        self.assertEqual(self.letzter(messlauf.WUNSCH)["daten"]["wunsch"], "MR2")

    def test_vor_der_frist_gilt_der_wunsch_danach_der_rueckfall(self):
        self.setzen("MR1", 60)
        self.assertEqual(self.stand(jetzt=JETZT + timedelta(seconds=59))["ort"], "MR1")
        spaet = self.stand(jetzt=JETZT + timedelta(seconds=60))
        self.assertEqual((spaet["ort"], spaet["abgelaufen"], spaet["stand"]), ("Main", True, "offen"))

    def test_der_stand_wird_nur_einmal_gesetzt(self):
        self.setzen("MR1", 60)
        with kern.transaktion() as db:
            messlauf.wunsch_festhalten(db, "ML-901", messlauf.WUNSCH_RUECKGEFALLEN, "rechner_nicht_zu_haben")
            messlauf.wunsch_festhalten(db, "ML-901", messlauf.WUNSCH_ERFUELLT, "zu_spaet")
        stand = self.stand()
        self.assertEqual((stand["stand"], stand["ort"]), ("rueckfall", "Main"))
        self.assertEqual(self.letzter(messlauf.WUNSCH + "_rueckfall")["daten"]["grund"], "rechner_nicht_zu_haben")

    def test_wunsch_modell_nennt_genau_den_rechner_und_kuerzt_die_wartezeit(self):
        modell = messlauf.wunsch_modell(MODELL, "mr2", 5)
        self.assertEqual([(e["kennung"], e["warten_s"]) for e in modell["platforms"]["messrechner"]], [("MR2", 5)])
        self.assertIsNone(messlauf.wunsch_modell(MODELL, "MR3", 5))


class Anforderung(test_messlauf.MessTest):
    """Das Werkzeug `messlauf_anfordern` nimmt Wunsch-Rechner und Frist an und hält sie fest."""

    def anfordern_mit(self, story, **felder):
        with self.als("a1-autor-1"):
            return messlauf.messlauf_anfordern(story, "unittest", **felder)

    def test_wunsch_und_frist_stehen_an_der_angeforderten_zeile(self):
        story, _, _ = self.mit_baum()
        antwort = self.ok(self.anfordern_mit(story, wunsch_rechner="mr1", frist_s=120))
        kennung = antwort["id"]
        self.assertEqual(antwort["angefordert"][0]["wunsch"]["wunsch"], "MR1")
        zeile = next(z for z in messlauf._liste(story)["messlaeufe"] if z["id"] == kennung)
        self.assertEqual((zeile["zustand"], zeile["anzeige_zustand"], zeile["wunsch"]["wunsch"], zeile["wunsch"]["stand"]), ("angefordert", "angefordert", "MR1", "offen"))

    def test_ohne_wunsch_bleibt_alles_wie_bisher(self):
        story, _, _ = self.mit_baum()
        antwort = self.ok(self.anfordern_mit(story))
        self.assertNotIn("wunsch", antwort["angefordert"][0])

    def test_ungueltiger_wunsch_oder_fehlende_frist_legt_nichts_an(self):
        story, _, _ = self.mit_baum()
        for felder, grund in (({"wunsch_rechner": "MR9", "frist_s": 60}, "wunsch_ungueltig"), ({"wunsch_rechner": "MR1"}, "wunsch_frist_ungueltig"),
                              ({"frist_s": 60}, "wunsch_ungueltig"), ({"wunsch_rechner": "MR1", "frist_s": 99999}, "wunsch_frist_ungueltig")):
            with self.subTest(felder=felder):
                self.assertEqual(self.nein(self.anfordern_mit(story, **felder), grund)["grund"], grund)
        self.assertEqual(messlauf._liste(story)["messlaeufe"], [])

    def test_beim_vergleich_gibt_es_keinen_wunsch(self):
        story, _, _ = self.mit_baum()
        self.nein(self.anfordern_mit(story, vergleich="container", wunsch_rechner="MR1", frist_s=60), "wunsch_nicht_beim_vergleich")


class Rueckfall(FirmaTest):
    """`wunsch_pacht`: Wunsch bis zur Frist, danach Rückfall; ohne Wunsch wie bisher."""

    def setUp(self):
        super().setUp()
        kern.konfiguration_setzen(messlauf_fernvergabe=True)
        self.zeile = ANFORDERUNG(self, "ML-901", zustand="laeuft")
        self.gefragt = []
        patch = mock.patch.object(messlauf, "pacht_mit_warten", self.pacht)
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(messlauf, "fern_rechner", lambda m: list(m["platforms"]["messrechner"]))
        patch.start()
        self.addCleanup(patch.stop)
        self.rechner_frei = True

    def pacht(self, m, kennung, zeile, **_):
        eintraege = m["platforms"]["messrechner"]
        self.gefragt.append([e["kennung"] for e in eintraege])
        return eintraege[0] if self.rechner_frei else None

    def wunsch(self, wunsch, frist_s=60, jetzt=JETZT):
        with kern.transaktion() as db:
            messlauf.wunsch_setzen(db, "ML-901", wunsch, frist_s, jetzt=jetzt)

    def stand(self):
        with kern.lesen() as db:
            return messlauf.wunsch_stand(db, "ML-901", JETZT)["stand"]

    def stand_von(self, kennung):
        with kern.lesen() as db:
            return messlauf.wunsch_stand(db, kennung, JETZT)["stand"]

    def pacht_unter(self, jetzt):
        return messlauf.wunsch_pacht(MODELL, "ML-901", self.zeile, jetzt=jetzt)

    def test_ohne_wunsch_wie_bisher_alle_rechner(self):
        self.assertEqual(self.pacht_unter(JETZT)["kennung"], "MR1")
        self.assertEqual(self.gefragt, [["MR1", "MR2"]])

    def test_wunsch_mr2_fragt_nur_mr2_und_erfuellt(self):
        self.wunsch("MR2")
        self.assertEqual(self.pacht_unter(JETZT + timedelta(seconds=10))["kennung"], "MR2")
        self.assertEqual(self.gefragt, [["MR2"]])
        self.assertEqual(self.stand(), "erfuellt")

    def test_wunsch_rechner_nicht_zu_haben_faellt_auf_main_zurueck(self):
        self.wunsch("MR1")
        self.rechner_frei = False
        self.assertIsNone(self.pacht_unter(JETZT + timedelta(seconds=10)))
        self.assertEqual(self.stand(), "rueckfall")
        self.assertEqual(self.letzter(messlauf.WUNSCH + "_rueckfall")["daten"]["grund"], "rechner_nicht_zu_haben")

    def test_fristablauf_vor_dem_versuch_ist_der_rueckfall_ohne_pacht(self):
        self.wunsch("MR1", 30)
        self.assertIsNone(self.pacht_unter(JETZT + timedelta(seconds=31)))
        self.assertEqual(self.gefragt, [], "nach der Frist wird der Wunsch-Rechner nicht mehr gefragt")
        self.assertEqual(self.stand(), "rueckfall")
        self.assertEqual(self.letzter(messlauf.WUNSCH + "_rueckfall")["daten"]["grund"], "frist_abgelaufen")

    def test_unbekannter_rechner_faellt_zurueck(self):
        self.wunsch("MR1")
        mit = {"platforms": {**MODELL["platforms"], "messrechner": [MR2]}}
        self.assertIsNone(messlauf.wunsch_pacht(mit, "ML-901", self.zeile, jetzt=JETZT))
        self.assertEqual(self.stand(), "rueckfall")
        self.assertEqual(self.letzter(messlauf.WUNSCH + "_rueckfall")["daten"]["grund"], "rechner_unbekannt")
        self.assertEqual(self.gefragt, [])

    def test_wunsch_main_und_container_kennen_keine_pacht(self):
        for nummer, ort in enumerate(("Main",)):  # Container: eigene Tests unten (BF-498, braucht einen Pin)
            kennung = f"ML-91{nummer}"
            ANFORDERUNG(self, kennung, str(nummer + 1) * 40)
            with kern.transaktion() as db:
                messlauf.wunsch_setzen(db, kennung, ort, 60, jetzt=JETZT)
            with self.subTest(ort=ort):
                self.assertIsNone(messlauf.wunsch_pacht(MODELL, kennung, self.zeile, jetzt=JETZT))
                with kern.lesen() as db:
                    self.assertEqual(messlauf.wunsch_stand(db, kennung, JETZT)["stand"], "erfuellt")
        self.assertEqual(self.gefragt, [])

    def test_wunsch_container_ohne_pin_faellt_auf_main_zurueck_und_wird_nicht_erfuellt_gebucht(self):
        """BF-498: Container ist nur zu haben, wenn das Modell einen Pin führt; sonst läuft der Lauf auf Main und bucht den Rückfall."""
        ohne = {"platforms": {k: v for k, v in MODELL["platforms"].items() if k != "messimage"}}
        self.assertFalse(messlauf.container_bereit(ohne))
        ANFORDERUNG(self, "ML-920", "7" * 40)
        with kern.transaktion() as db:
            messlauf.wunsch_setzen(db, "ML-920", "Container", 60, jetzt=JETZT)
        self.assertIsNone(messlauf.wunsch_pacht(ohne, "ML-920", self.zeile, jetzt=JETZT))
        self.assertEqual(self.stand_von("ML-920"), "rueckfall")
        self.assertEqual(self.letzter(messlauf.WUNSCH + "_rueckfall")["daten"]["grund"], "container_nicht_moeglich")

    def test_wunsch_container_mit_pin_wird_erfuellt(self):
        if not messlauf.container_bereit(MODELL):
            self.skipTest("das Testmodell führt keinen Pin")
        ANFORDERUNG(self, "ML-921", "8" * 40)
        with kern.transaktion() as db:
            messlauf.wunsch_setzen(db, "ML-921", "Container", 60, jetzt=JETZT)
        self.assertIsNone(messlauf.wunsch_pacht(MODELL, "ML-921", self.zeile, jetzt=JETZT))
        self.assertEqual(self.stand_von("ML-921"), "erfuellt")


class OrtImLauf(pacht_test.FernAufbau):
    """BF-498, BF-500: `ausfuehren` setzt den Ort nach dem Wunsch. Main läuft über `commit_pruefen`, Container nur mit Pin über `container_messen`, ein
    Container-Wunsch ohne Pin fällt auf Main zurück. Container, Prüflauf und Betriebsart sind nachgestellt; der Container ist eingeschaltet."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(kern, "betriebsart", return_value="macos")
        p.start()
        self.addCleanup(p.stop)
        kern.konfiguration_setzen(messlauf_container=True)
        p = mock.patch.object(messlauf.container_lauf, "docker_auf_diesem_rechner", return_value=True)
        p.start()
        self.addCleanup(p.stop)
        self.orte = []
        container = {"ergebnis": "gruen", "grund": "", "ausgabe": pacht_test.AUSGABE, "image_digest": self.digest, "dauer_ms": 1, "befund": {}}
        main = {"ergebnis": "gruen", "grund": "", "ausgabe": pacht_test.AUSGABE, "dauer_ms": 1}
        for obj, name, ort, antwort in ((messlauf, "container_messen", "Container", container), (messlauf.prueflauf, "commit_pruefen", "Main", main)):
            p = mock.patch.object(obj, name, lambda *a, ort=ort, antwort=antwort, **k: (self.orte.append(ort), antwort)[1])
            p.start()
            self.addCleanup(p.stop)

    def wunsch(self, ort):
        with kern.transaktion() as db:
            messlauf.wunsch_setzen(db, "ML-901", ort, 60)

    def stand(self):
        with kern.lesen() as db:
            return messlauf.wunsch_stand(db, "ML-901")["stand"]

    def test_wunsch_main_laeuft_trotz_eingeschaltetem_container_auf_main(self):
        self.wunsch("Main")
        messlauf.ausfuehren("ML-901")
        self.assertEqual((self.orte, self.fernlaeufe, self.stand()), (["Main"], [], "erfuellt"))

    def test_wunsch_container_mit_pin_laeuft_im_container(self):
        self.assertTrue(messlauf.container_bereit(kern.modell()))
        self.wunsch("Container")
        messlauf.ausfuehren("ML-901")
        self.assertEqual((self.orte, self.fernlaeufe, self.stand()), (["Container"], [], "erfuellt"))

    def test_wunsch_container_ohne_pin_laeuft_auf_main_und_bucht_den_rueckfall(self):
        self.wunsch("Container")
        with mock.patch.object(messlauf, "container_bereit", return_value=False):
            messlauf.ausfuehren("ML-901")
        self.assertEqual((self.orte, self.fernlaeufe, self.stand()), (["Main"], [], "rueckfall"))
        self.assertEqual(self.letzter(messlauf.WUNSCH + "_rueckfall")["daten"]["grund"], "container_nicht_moeglich")


class Gegenmessung(FirmaTest):
    """Die Gegenmessung (S-748) hat den eigenen Zustand `gegenmessung`, solange sie offen ist."""

    def setUp(self):
        super().setUp()
        for kennung, commit in (("ML-901", "a"), ("ML-902", "b")):
            ANFORDERUNG(self, kennung, commit * 40, zustand="angefordert")
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlauf_stichproben (messlauf, rechner, epoche, gezogen, ergebnis, grund, gegen, stand) "
                       "VALUES ('ML-800', 'MR1', 'e', 1, 'gruen', '', 'ML-902', '')")

    def anzeige(self, kennung):
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM messlaeufe WHERE id = ?", (kennung,)).fetchone()
            return messlauf.anzeige_zustand(db, zeile)

    def test_offene_gegenmessung_zeigt_gegenmessung_ein_normaler_lauf_seinen_zustand(self):
        self.assertEqual(self.anzeige("ML-902"), "gegenmessung")
        self.assertEqual(self.anzeige("ML-901"), "angefordert")

    def test_beendet_zeigt_sie_den_zustand_des_laufs(self):
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'gruen' WHERE id = 'ML-902'")
        self.assertEqual(self.anzeige("ML-902"), "gruen")

    def test_der_zustand_der_zeile_bleibt_unveraendert(self):
        self.anzeige("ML-902")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT zustand FROM messlaeufe WHERE id = 'ML-902'").fetchone()[0], "angefordert")
            self.assertIn("gegenmessung", messlauf.GEGENMESSUNG_ZUSTAND)
            self.assertNotIn(messlauf.GEGENMESSUNG_ZUSTAND, messlauf.ZUSTAENDE)

    def test_die_liste_traegt_anzeige_zustand_und_wunsch(self):
        with kern.transaktion() as db:
            messlauf.wunsch_setzen(db, "ML-901", "MR2", 60, jetzt=JETZT)
        zeilen = {z["id"]: z for z in messlauf._liste()["messlaeufe"]}
        self.assertEqual(zeilen["ML-902"]["anzeige_zustand"], "gegenmessung")
        self.assertNotIn("wunsch", zeilen["ML-902"])
        self.assertEqual((zeilen["ML-901"]["anzeige_zustand"], zeilen["ML-901"]["wunsch"]["wunsch"]), ("angefordert", "MR2"))


if __name__ == "__main__":
    unittest.main()
