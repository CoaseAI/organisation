"""S-453 (Z-38 A-k12, E-25), Pflichttest k12-Tagesprotokoll: je UTC-Tag die Handlungen mit Lastmessung, Richtsätze als Daten, Kostensumme gleich Summe über
die Läufe des Tags."""
import copy
import json
import math
from datetime import datetime, timedelta, timezone
from unittest import mock

from hilfe import FirmaTest

import kern
import tagesblatt
import tagesprotokoll

GRUENDUNG = datetime(2026, 11, 10, 10, 0, tzinfo=timezone.utc)
TAG = "2026-11-10"


def um(zeit):
    return mock.patch.object(kern, "jetzt", return_value=zeit)


class K12Tagesprotokoll(FirmaTest):
    def setUp(self):
        super().setUp()
        with um(GRUENDUNG):
            self.ziel = self.ziel_bereit()
            self.story = self.story_bereit(self.feature_bereit(self.ziel))
            self.lauf_buchen("run-a", agent="a1-autor-1", story=self.story, kosten=0.1, ende=f"{TAG}T11:00:00+00:00")
            self.lauf_buchen("run-b", agent="a1-autor-1", kosten=0.2, ende=f"{TAG}T23:59:59+00:00")
            self.lauf_buchen("run-stab", agent="stabs-agent", kosten=0.4, ende=f"{TAG}T12:00:00+00:00")
            # Versatz +01:00: nach UTC noch am Tag. Der zweite liegt nach UTC am Folgetag.
            self.lauf_buchen("run-versatz", agent="a1-autor-1", kosten=0.8, ende="2026-11-11T00:30:00+01:00")
            self.lauf_buchen("run-morgen", agent="a1-autor-1", kosten=1.6, ende="2026-11-11T00:00:00+00:00")
        with kern.transaktion() as db:
            # Zwei Stunden, davon eine am Tag.
            db.execute("INSERT INTO wartezeiten VALUES (?, 'kein_freier_ut', 1, 2, ?, ?)", (self.story, f"{TAG}T23:00:00+00:00", "2026-11-11T01:00:00+00:00"))

    def tagesstand(self, tag=TAG):
        with kern.lesen() as db:
            daten = tagesprotokoll.protokoll(db, tag)
            return daten, tagesprotokoll.abweichungen(db, daten)

    def test_last_je_einheit_und_stab(self):
        daten, _ = self.tagesstand()
        with kern.lesen() as db:
            einheit = db.execute("SELECT einheit FROM laeufe WHERE run = 'run-a'").fetchone()["einheit"]
        self.assertEqual(daten["last"][einheit]["laeufe"], 3)
        self.assertAlmostEqual(daten["last"][einheit]["kosten_usd"], 1.1)
        self.assertEqual(daten["last"][einheit]["wartezeit_h"], 1.0)
        self.assertEqual(daten["last"]["stab"], {"laeufe": 1, "kosten_usd": 0.4, "wartezeit_h": 0.0})
        self.assertNotIn("stabs", daten["last"])
        for kennung in kern.modell()["units"]:
            self.assertIn("stab" if kennung == "stabs" else kennung, daten["last"], "auch ohne Last")
        self.assertEqual(self.tagesstand("2026-11-11")[0]["summe"], {"laeufe": 1, "kosten_usd": 1.6, "wartezeit_h": 1.0})

    def test_kostensumme_gleich_summe_ueber_die_laeufe_des_tags(self):
        daten, fehler = self.tagesstand()
        self.assertEqual(fehler, [])
        self.assertEqual(daten["summe"]["laeufe"], 4)
        self.assertAlmostEqual(daten["summe"]["kosten_usd"], 0.1 + 0.2 + 0.4 + 0.8)
        self.assertAlmostEqual(math.fsum(p["kosten_usd"] for p in daten["last"].values()), daten["summe"]["kosten_usd"])

    def test_negativ_abweichung_der_kosten_und_laeufe(self):
        daten, _ = self.tagesstand()
        falsch = copy.deepcopy(daten)
        falsch["summe"]["kosten_usd"] += 0.01
        with kern.lesen() as db:
            self.assertEqual(tagesprotokoll.abweichungen(db, falsch), ["summe: Kosten 1.510000 USD statt 1.500000 USD"])
        falsch = copy.deepcopy(daten)
        falsch["last"]["stab"]["kosten_usd"] = 0.0
        with kern.lesen() as db:
            self.assertEqual(tagesprotokoll.abweichungen(db, falsch), ["bereiche: Kosten 1.100000 USD statt 1.500000 USD"])
        with um(GRUENDUNG):
            self.lauf_buchen("run-spaet", kosten=0.5, ende=f"{TAG}T13:00:00+00:00")
        with kern.lesen() as db:
            fehler = tagesprotokoll.abweichungen(db, daten)
        self.assertEqual(len(fehler), 4, "Läufe und Kosten, je in Summe und Bereichen")
        self.assertIn("ABWEICHUNG: summe: Läufe 4 statt 5", tagesprotokoll.text(daten, fehler))

    def test_handlungen_des_tags_mit_akteur_und_herkunft(self):
        daten, _ = self.tagesstand()
        kette = [z for z in kern.nachweise_lesen() if z["ts"][:10] == TAG]
        self.assertEqual([h["seq"] for h in daten["handlungen"]], [z["seq"] for z in kette])
        self.assertTrue(kette)
        for h, z in zip(daten["handlungen"], kette):
            self.assertEqual((h["art"], h["agent"], h["herkunft"], h["ergebnis"]), (z["art"], z["agent"], z["herkunft"], z["ergebnis"]))
            self.assertNotIn("daten", h, "keine weiteren Daten, kein Freitext")
        self.assertIn(("buchung.lauf_buchen", "run-a"), {(h["art"], h["bezug"]) for h in daten["handlungen"]})
        self.assertEqual(self.tagesstand("2026-11-09")[0]["handlungen"], [])

    def test_negativ_unlesbare_zeile_wird_gezaehlt(self):
        with open(kern.nachweis_pfad(), "a", encoding="utf-8") as datei:
            datei.write(f'{{"ts": "{TAG}\n')
        self.assertEqual(self.tagesstand()[0]["unlesbar"], 1)

    def test_richtsaetze_als_daten_gelesen(self):
        roh = json.loads(tagesprotokoll.DATEI.read_text(encoding="utf-8"))
        self.assertEqual(tagesprotokoll.richtsaetze(), roh["richtsaetze"])
        self.assertEqual(set(roh["richtsaetze"]), {"je_story", "je_aussenschritt"})
        geaendert = self.home / "saetze.json"
        geaendert.write_text(json.dumps({"richtsaetze": {"je_story": {"usd": 2.5, "platzhalter": False}, "je_aussenschritt": {"usd": 0, "platzhalter": True}}}),
                             encoding="utf-8")
        with mock.patch.object(tagesprotokoll, "DATEI", geaendert):
            daten, _ = self.tagesstand()
        self.assertEqual(daten["richtsaetze"]["je_story"], {"usd": 2.5, "platzhalter": False})
        ausgabe = tagesprotokoll.text(daten)
        self.assertIn("- je_story: 2.50 USD", ausgabe)
        self.assertIn("- je_aussenschritt: Platzhalter, Wert offen", ausgabe)

    def test_negativ_richtsaetze_ungueltig(self):
        gut = {"usd": 1, "platzhalter": False}
        faelle = [{}, {"je_story": gut}, {"je_story": gut, "je_aussenschritt": gut, "je_x": gut}]
        faelle += [{"je_story": gut, "je_aussenschritt": satz} for satz in (
            {"usd": -1, "platzhalter": False}, {"usd": 0, "platzhalter": False}, {"usd": True, "platzhalter": False}, {"usd": "1", "platzhalter": False},
            {"usd": float("nan"), "platzhalter": False}, {"usd": 1}, {"usd": 1, "platzhalter": "nein"})]
        datei = self.home / "saetze.json"
        for fall in faelle:
            datei.write_text(json.dumps({"richtsaetze": fall}), encoding="utf-8")
            with self.subTest(fall=fall), self.assertRaises(ValueError):
                tagesprotokoll.richtsaetze(datei)

    def test_datei_je_abgeschlossenem_tag_ueber_das_tagesblatt(self):
        with um(GRUENDUNG + timedelta(hours=1)):
            tagesblatt.pflegen()
        self.assertFalse(tagesprotokoll.pfad_des_tags(TAG).exists(), "der laufende Tag noch nicht")
        with um(GRUENDUNG + timedelta(days=1)):
            tagesblatt.pflegen()
        inhalt = tagesprotokoll.pfad_des_tags(TAG).read_text(encoding="utf-8")
        self.assertIn("| stab | 1 | 0.4000 | 0.000 |", inhalt)
        self.assertIn("| Summe | 4 | 1.5000 | 1.000 |", inhalt)
        self.assertNotIn("ABWEICHUNG", inhalt)
        self.assertFalse(tagesprotokoll.pfad_des_tags("2026-11-09").exists(), "nie vor dem ersten Eintrag der Kette")
        tagesprotokoll.pfad_des_tags(TAG).write_text("steht", encoding="utf-8")
        with um(GRUENDUNG + timedelta(days=1)):
            self.assertIsNone(tagesprotokoll.pflegen())
        self.assertEqual(tagesprotokoll.pfad_des_tags(TAG).read_text(encoding="utf-8"), "steht", "einmal je Tag")

    def test_negativ_pflegen_meldet_eine_abweichung(self):
        with um(GRUENDUNG + timedelta(days=1)), mock.patch.object(tagesprotokoll, "abweichungen", return_value=["summe: falsch"]):
            with self.assertRaisesRegex(RuntimeError, "tagesprotokoll_abweichung: 2026-11-10 summe: falsch"):
                tagesprotokoll.pflegen()
        self.assertIn("ABWEICHUNG: summe: falsch", tagesprotokoll.pfad_des_tags(TAG).read_text(encoding="utf-8"))
