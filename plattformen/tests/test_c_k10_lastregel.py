"""Z-40 k10, S-614 (ON-k12 Teil C-E4, R-37, MP-c-R37): Lastregel nach E-25. Die Plattform rechnet aus der gemessenen Last der Tagesprotokolle einen Sollwert für
den Tagesdeckel R-37 und legt ihn als Vorschlag vor; ohne Lastdaten verweigert sie; den Wert setzt sie nie selbst (steuerung_deckel_usd_tag bleibt unberührt).
Testwerte der Formel stehen nur hier (Probefirma), nie im ausgelieferten lastregel.json.

Dateiname in test_[a-j]*.py (Suite org-plattform)."""
import json
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import kern
import lastregel

GRUENDUNG = datetime(2026, 11, 10, 10, 0, tzinfo=timezone.utc)
TAG = "2026-11-10"
# Testwerte der Formel: nur hier, nicht im ausgelieferten lastregel.json (das ist ausgeschaltet).
TEST_PARAMETER = {"aktiv": True, "faktor": 10.0, "grundwert_usd": 2.0}


def um(zeit):
    return mock.patch.object(kern, "jetzt", return_value=zeit)


class MitLast(FirmaTest):
    def setUp(self):
        super().setUp()
        with um(GRUENDUNG):
            self.lauf_buchen("run-a", agent="a1-autor-1", kosten=0.3, ende=f"{TAG}T11:00:00+00:00")
            self.lauf_buchen("run-b", agent="a1-autor-1", kosten=0.5, ende=f"{TAG}T12:00:00+00:00")

    def tageslast(self):
        with kern.lesen() as db:
            return lastregel.last_aus_protokollen(db, [TAG])

    def test_sollwert_aus_gemessener_last(self):
        """Wert aus Lastdaten der Probefirma per Assertion: Tageslast 0.8 USD, Vorschlag = 2.0 + 10.0 * 0.8 = 10.0 USD."""
        last = self.tageslast()
        self.assertEqual(len(last), 1)
        self.assertAlmostEqual(last[0], 0.8)
        ergebnis = lastregel.sollwert(self.tageslast(), TEST_PARAMETER)
        self.assertAlmostEqual(ergebnis["tageslast_usd"], 0.8)
        self.assertAlmostEqual(ergebnis["sollwert_usd"], 10.0)
        self.assertEqual((ergebnis["faktor"], ergebnis["grundwert_usd"], ergebnis["tage"]), (10.0, 2.0, 1))
        # und über die Tagesprotokolle derselbe Wert
        self.assertAlmostEqual(lastregel.vorschlag([TAG], TEST_PARAMETER)["sollwert_usd"], 10.0)

    def test_lastregel_e25(self):
        """E-25: Die Plattform liefert nur einen Vorschlag für den Tagesdeckel R-37; ausgeliefert ist die Regel ausgeschaltet, der Gründer setzt die Parameter
        (und den Deckel) am Ende mit der Abnahme von Z-40."""
        p = lastregel.parameter()
        self.assertIs(p["aktiv"], False)
        self.assertIsNone(p["faktor"])
        self.assertIsNone(p["grundwert_usd"])
        # Mit Lastdaten, aber den ausgelieferten (ausgeschalteten) Parametern: kein Vorschlag, Weigerung.
        with self.assertRaises(kern.Verweigert) as fall:
            lastregel.sollwert(self.tageslast(), p)
        self.assertEqual(fall.exception.grund, "lastregel_aus")
        with self.assertRaises(kern.Verweigert) as ueber_protokoll:
            lastregel.vorschlag([TAG])
        self.assertEqual(ueber_protokoll.exception.grund, "lastregel_aus")
        # Mit Testparametern: der Vorschlag nennt den Schlüssel des Tagesdeckels und setzt nichts.
        ergebnis = lastregel.sollwert(self.tageslast(), TEST_PARAMETER)
        self.assertEqual(ergebnis["schluessel"], "steuerung_deckel_usd_tag")
        self.assertIs(ergebnis["setzt"], False)

    def test_vorschlag_setzt_keinen_wert(self):
        """Der Vorschlag ändert den Tagesdeckel nie: steuerung_deckel_usd_tag bleibt gleich und steht nicht in der Konfigurationsdatei."""
        vorher = kern.konfiguration()["steuerung_deckel_usd_tag"]
        ergebnis = lastregel.vorschlag([TAG], TEST_PARAMETER)
        self.assertGreater(ergebnis["sollwert_usd"], 0)
        self.assertIs(ergebnis["setzt"], False)
        self.assertEqual(kern.konfiguration()["steuerung_deckel_usd_tag"], vorher)
        gespeichert = json.loads(kern.konfiguration_pfad().read_text(encoding="utf-8")) if kern.konfiguration_pfad().exists() else {}
        self.assertNotIn("steuerung_deckel_usd_tag", gespeichert)

    def test_s614_vorschlag_aus_den_tagesprotokollen(self):
        """Der Vorschlag liest die Last aus den Tagesprotokollen (summe.kosten_usd je Tag mit Läufen)."""
        with kern.lesen() as db:
            self.assertEqual([round(x, 4) for x in lastregel.last_aus_protokollen(db, [TAG, "2026-11-09"])], [0.8])
        self.assertAlmostEqual(lastregel.vorschlag([TAG, "2026-11-09"], TEST_PARAMETER)["sollwert_usd"], 10.0)

    def test_s614_tageslast_ist_die_hoechste_tagessumme(self):
        """Die gemessene Tageslast ist die höchste Tagessumme der gemessenen Tage."""
        with um(datetime(2026, 11, 11, 10, 0, tzinfo=timezone.utc)):
            self.lauf_buchen("run-c", agent="a1-autor-1", kosten=1.0, ende="2026-11-11T09:00:00+00:00")
        with kern.lesen() as db:
            last = lastregel.last_aus_protokollen(db, ["2026-11-11", TAG])
        self.assertEqual(len(last), 2)
        self.assertEqual([round(x, 4) for x in sorted(last)], [0.8, 1.0])
        # Vorschlag nutzt das Maximum: 2.0 + 10.0 * 1.0 = 12.0
        self.assertAlmostEqual(lastregel.sollwert(last, TEST_PARAMETER)["sollwert_usd"], 12.0)

    def test_s614_setzt_keinen_wert_im_quelltext(self):
        """Statische Gegenprobe: Das Modul ruft nie konfiguration_setzen und schreibt den Tagesdeckel-Schlüssel nie."""
        quelltext = (PLATTFORMEN_ORDNER / "lastregel.py").read_text(encoding="utf-8")
        self.assertNotIn("konfiguration_setzen", quelltext)
        self.assertNotIn("transaktion", quelltext)


class OhneLast(FirmaTest):
    def test_ohne_lastdaten_verweigert(self):
        """Ohne Lastdaten verweigert die Lastregel, auch mit gesetzten Parametern."""
        with self.assertRaises(kern.Verweigert) as leer:
            lastregel.sollwert([], TEST_PARAMETER)
        self.assertEqual(leer.exception.grund, "lastregel_ohne_lastdaten")
        # Eine Firma ohne Läufe hat keine Lastdaten.
        with kern.lesen() as db:
            self.assertEqual(lastregel.last_aus_protokollen(db, [TAG, "2026-11-09"]), [])
        with self.assertRaises(kern.Verweigert) as ueber_protokoll:
            lastregel.vorschlag([TAG], TEST_PARAMETER)
        self.assertEqual(ueber_protokoll.exception.grund, "lastregel_ohne_lastdaten")

    def test_s614_parameter_form_wird_geprueft(self):
        """Negativ: eine Parameterdatei mit falscher Form wirft ValueError, nie einen erfundenen Wert."""
        for fall in ({}, {"aktiv": "ja"}, {"aktiv": True, "faktor": -1, "grundwert_usd": 1},
                     {"aktiv": True, "faktor": True, "grundwert_usd": 1}, {"aktiv": True, "faktor": "1", "grundwert_usd": 1},
                     {"aktiv": True, "faktor": float("nan"), "grundwert_usd": 1}):
            with self.subTest(fall=fall):
                datei = self.home / "lastregel.json"
                datei.write_text(json.dumps(fall), encoding="utf-8")
                with self.assertRaises(ValueError):
                    lastregel.parameter(datei)

    def test_s614_ausgeliefert_ausgeschaltet(self):
        """Die ausgelieferte Datei ist gültig und ausgeschaltet (aktiv false, Werte null)."""
        p = lastregel.parameter(Path(lastregel.DATEI))
        self.assertEqual(p["aktiv"], False)
        self.assertEqual((p["faktor"], p["grundwert_usd"]), (None, None))
