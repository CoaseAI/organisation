"""RS-14 (F-164, S-728 (b), RN-11 Teil M-12; Z-38 A-k22): Das gleichnamige Beispielprodukt löst keine Pflichtprüfung des echten Produkts aus.

Merkmal (Entscheidung des Architekten 09.12.): der Schalter des Gründers `beispielprodukt_ohne_pflicht` in `plattformen/plattformschalter.json`, gültig nur
genau `{"ein": true, "produkte": ["<name>", …]}`. Ausgeliefert fehlt er, also gibt es kein Beispielprodukt. `organisation` bleibt immer unter Pflicht
(Entscheidung 7). Ausgewertet wird das Merkmal nur in `prueflauf.pflicht`; `prueflauf.produkt_pruefungen` bleibt unverändert (Entscheidung 5).

Jeder Test ist am Stand vor RS-14 rot: Dort fehlen `plattformschalter.BEISPIELPRODUKT`, `PRODUKTNAME` und `ORG_PRODUKT`, `laden` kennt den Schlüssel nicht
(eine Datei mit ihm gilt als ungültig) und `pflicht` liefert für jedes Produkt mit Zeile in `produkt_pruefungen` die Pflichtprüfungen."""
import json
import tempfile
from pathlib import Path

from hilfe import PLATTFORMEN_ORDNER
from test_produkt_ci import PFLICHT, modell
from test_prueflauf import PRODUKT, PrueflaufTest

import kern
import plattformschalter
import prueflauf
import zustimmung

ANDERES = "anderes"
SCHALTER = "beispielprodukt_ohne_pflicht"


def schalter_datei(ordner, wert):
    """plattformschalter.json im Ordner mit genau diesem Wert des Schalters (oder ohne Schlüssel, wenn `wert` None ist)."""
    daten = {} if wert is None else {SCHALTER: wert}
    (Path(ordner) / plattformschalter.NAME).write_text(json.dumps(daten), encoding="utf-8")


def erwartet(produkt=PRODUKT, pid="pflicht-unittest", art="test"):
    """Die Pflichtprüfung wie ohne RS-14 (Eintrag 042)."""
    return [{"schluessel": prueflauf.PFLICHT + pid, "version": 0, "pruefart": art, "pruefung": pid, "produkt": produkt}]


class RS14Beispielprodukt(PrueflaufTest):
    def modell_mit(self, wert):
        """Modell wie in `test_produkt_ci.modell` mit Pflicht für PRODUKT und ANDERES, der Schalter über `mischen` aus einem temporären Ordner."""
        m = modell(PFLICHT)
        m["platforms"]["produkt_pruefungen"].append({"produkt": ANDERES, "pruefungen": ["pflicht-unittest"], "quelle": "Test"})
        with tempfile.TemporaryDirectory() as ordner:
            schalter_datei(ordner, wert)
            m["platforms"] = plattformschalter.mischen(m["platforms"], ordner)
        return m

    def test_rs14_konstanten_gleich(self):
        """k1: Muster und gesperrter Name in `plattformschalter` sind gleich `prueflauf.NAME` und `zustimmung.ORG_PRODUKT`; das Modul importiert beide nicht."""
        self.assertEqual(plattformschalter.BEISPIELPRODUKT, SCHALTER)
        self.assertEqual(prueflauf.BEISPIELPRODUKT_SCHALTER, SCHALTER)
        self.assertEqual(plattformschalter.PRODUKTNAME.pattern, prueflauf.NAME.pattern)
        self.assertEqual(plattformschalter.ORG_PRODUKT, zustimmung.ORG_PRODUKT)
        quelle = (PLATTFORMEN_ORDNER / "plattformschalter.py").read_text(encoding="utf-8")
        for verboten in ("import prueflauf", "import zustimmung", "from prueflauf", "from zustimmung"):
            with self.subTest(verboten=verboten):
                self.assertNotIn(verboten, quelle)

    def test_rs14_merkmal_nur_aus_der_datei_und_nur_gueltig(self):
        """k1: `laden` liefert den Schlüssel nur bei gültiger Form; `mischen` nimmt einen gleichnamigen Schlüssel aus platforms.yaml nie."""
        faelle = {
            "gueltig": {"ein": True, "produkte": [PRODUKT]},
            "fehlend": None,
            "ein_false": {"ein": False, "produkte": [PRODUKT]},
            "liste_leer": {"ein": True, "produkte": []},
            "eintrag_kein_string": {"ein": True, "produkte": [PRODUKT, 7]},
            "ungueltiger_name": {"ein": True, "produkte": ["../probe"]},
            "zusaetzlicher_schluessel": {"ein": True, "produkte": [PRODUKT], "weiter": True},
            "mit_organisation": {"ein": True, "produkte": [PRODUKT, "organisation"]},
        }
        for name, wert in faelle.items():
            with self.subTest(fall=name), tempfile.TemporaryDirectory() as ordner:
                schalter_datei(ordner, wert)
                geladen = plattformschalter.laden(ordner)
                if name == "gueltig":
                    self.assertEqual(geladen[SCHALTER], {"ein": True, "produkte": [PRODUKT]})
                    self.assertEqual(len(geladen[SCHALTER]["produkte"]), 1, "Kennzahl: Zahl der Namen")
                else:
                    self.assertNotIn(SCHALTER, geladen)
                    self.assertNotIn(SCHALTER, plattformschalter.mischen({}, ordner))
                self.assertIn("retro_kaskade", geladen, "die übrigen Schalter bleiben gültig")
        with self.subTest(fall="nur_in_platforms_yaml"), tempfile.TemporaryDirectory() as ordner:
            schalter_datei(ordner, None)
            gemischt = plattformschalter.mischen({"a": 1, SCHALTER: {"ein": True, "produkte": [PRODUKT]}}, ordner)
            self.assertNotIn(SCHALTER, gemischt)
            self.assertEqual(gemischt["a"], 1)
        with self.subTest(fall="gueltig_ueber_mischen"), tempfile.TemporaryDirectory() as ordner:
            schalter_datei(ordner, {"ein": True, "produkte": [PRODUKT]})
            gemischt = plattformschalter.mischen({SCHALTER: {"ein": True, "produkte": ["anderer"]}}, ordner)
            self.assertEqual(gemischt[SCHALTER], {"ein": True, "produkte": [PRODUKT]}, "die Datei geht vor")

    def test_rs14_gleichnamiges_beispielprodukt_null_pflichtpruefungen(self):
        """k2: Schalter an mit PRODUKT: 0 Pflichtprüfungen, kein Paar `pflicht:…` in `_paare`, `produkt_pruefungen` unverändert."""
        vorher = prueflauf.produkt_pruefungen(self.modell_mit(None))
        m = self.modell_mit({"ein": True, "produkte": [PRODUKT]})
        self.assertEqual(m["platforms"][SCHALTER], {"ein": True, "produkte": [PRODUKT]})
        self.assertEqual(prueflauf.pflicht([{"produkt": PRODUKT}], m), [])
        with kern.lesen() as db:
            paare = prueflauf._paare(db, {"id": "S-999"}, [{"produkt": PRODUKT}], m)
        self.assertEqual([k["schluessel"] for k, _ in paare if k["schluessel"].startswith(prueflauf.PFLICHT)], [])
        self.assertEqual(prueflauf.produkt_pruefungen(m), vorher)
        self.assertEqual(prueflauf.produkt_pruefungen(m)[PRODUKT], ["pflicht-unittest"])

    def test_rs14_echtes_produkt_behaelt_pflicht(self):
        """k3, Gegenprobe: Mit demselben Schalter behält ANDERES die Pflicht; PRODUKT ebenso, wenn die Liste nur `beispiel` nennt; ein von Hand gesetztes
        `platforms` mit `organisation` oder `ein: 1` lockert nichts (zweite Prüfung in `pflicht`)."""
        m = self.modell_mit({"ein": True, "produkte": [PRODUKT]})
        self.assertEqual(prueflauf.pflicht([{"produkt": PRODUKT}], m), [], "der Schalter wirkt")
        self.assertEqual(prueflauf.pflicht([{"produkt": ANDERES}], m), erwartet(ANDERES))
        self.assertEqual(prueflauf.pflicht([{"produkt": PRODUKT}, {"produkt": ANDERES}], m), erwartet(ANDERES))
        with kern.lesen() as db:
            paare = prueflauf._paare(db, {"id": "S-999"}, [{"produkt": PRODUKT}, {"produkt": ANDERES}], m)
        self.assertEqual([(k["schluessel"], b["produkt"]) for k, b in paare], [("pflicht:pflicht-unittest", ANDERES)])

        m = self.modell_mit({"ein": True, "produkte": ["beispiel"]})
        self.assertEqual(m["platforms"][SCHALTER], {"ein": True, "produkte": ["beispiel"]})
        self.assertEqual(prueflauf.pflicht([{"produkt": PRODUKT}], m), erwartet())

        for wert in ({"ein": True, "produkte": ["organisation"]}, {"ein": 1, "produkte": [PRODUKT]}, {"ein": True, "produkte": ["organisation", PRODUKT]},
                     {"ein": True, "produkte": PRODUKT}, {"ein": True, "produkte": [PRODUKT, None]}):
            with self.subTest(von_hand=wert):
                m = self.modell_mit(None)
                m["platforms"]["produkt_pruefungen"].append({"produkt": "organisation", "pruefungen": ["pflicht-unittest"], "quelle": "Test"})
                m["platforms"][SCHALTER] = wert
                self.assertEqual(prueflauf.pflicht([{"produkt": "organisation"}], m), erwartet("organisation"))
                self.assertEqual(prueflauf.pflicht([{"produkt": PRODUKT}], m), erwartet())

    def test_rs14_schalter_aus_alles_wie_bisher(self):
        """k4: Ausgeliefert fehlt der Schlüssel, `pflicht` wie ohne RS-14; ebenso mit `ein: false` und mit `organisation` in der Liste. Gegenprobe: die gültige
        Form wirkt."""
        self.assertNotIn(SCHALTER, plattformschalter.laden(PLATTFORMEN_ORDNER))
        self.assertNotIn(SCHALTER, json.loads((PLATTFORMEN_ORDNER / plattformschalter.NAME).read_text(encoding="utf-8")))
        m = modell(PFLICHT)
        m["platforms"] = plattformschalter.mischen(m["platforms"], PLATTFORMEN_ORDNER)
        self.assertNotIn(SCHALTER, m["platforms"])
        self.assertEqual(prueflauf.pflicht([{"produkt": PRODUKT}], m), erwartet())
        for wert in ({"ein": False, "produkte": [PRODUKT]}, {"ein": True, "produkte": ["organisation", PRODUKT]}):
            with self.subTest(wert=wert):
                m = self.modell_mit(wert)
                self.assertNotIn(SCHALTER, m["platforms"])
                self.assertEqual(prueflauf.pflicht([{"produkt": PRODUKT}], m), erwartet())
        self.assertEqual(prueflauf.pflicht([{"produkt": PRODUKT}], self.modell_mit({"ein": True, "produkte": [PRODUKT]})), [], "Gegenprobe")
