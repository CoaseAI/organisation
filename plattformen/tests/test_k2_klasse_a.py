"""k2-Datei Klasse A: Struktur, Hash-Prüfung, geänderte Zeile ohne neuen Hash wird verweigert, Zeile ohne Stufe oder mit Stufe außerhalb von stufe_werte wird verweigert (S-423)."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import k2


class K2KlasseA(unittest.TestCase):
    def test_datei_hat_hash_gleich_k2_hash(self):
        roh, _ = k2.laden()
        ist, soll = k2.sha256_bytes(roh), k2.soll_hash()
        self.assertEqual(ist, soll, f"sha256 der Datei ist {ist}, k2_hash ist {soll}")

    def test_gelieferte_struktur_ist_gueltig(self):
        _, daten = k2.laden()
        k2.struktur_pruefen(daten)

    def test_zeile_ohne_stufe_wird_verweigert(self):
        for leer in (None, ""):
            with self.subTest(stufe=leer):
                daten = {"klasse": "A", "spalten": k2.SPALTEN, "stufe_werte": k2.STUFE_WERTE,"vertretung_werte": ["S0", "S1", "S2"],
                         "zeilen": [{"code": "delegate.task.claim", "stufe": leer, "vertretung": None}]}
                with self.assertRaises(k2.K2Fehler) as m:
                    k2.struktur_pruefen(daten)
                self.assertEqual(m.exception.grund, "k2_ohne_stufe")

    def _daten(self, stufe, stufe_werte=None):
        return {"klasse": "A", "spalten": k2.SPALTEN,
                "stufe_werte": list(k2.STUFE_WERTE) if stufe_werte is None else stufe_werte,
                "vertretung_werte": ["S0", "S1", "S2"],
                "zeilen": [{"code": "delegate.task.claim", "stufe": stufe, "vertretung": "S0"}]}

    def test_datei_hat_spalte_stufe_und_wertebereich(self):
        _, daten = k2.laden()
        self.assertIn("stufe", daten["spalten"])
        self.assertEqual(daten["stufe_werte"], k2.STUFE_WERTE)

    def test_zeile_mit_stufe_aus_wertebereich_besteht(self):
        for s in k2.STUFE_WERTE:
            with self.subTest(stufe=s):
                k2.struktur_pruefen(self._daten(s))

    def test_stufe_ausserhalb_des_wertebereichs_wird_verweigert(self):
        for s in ("L5", "S1", "l0", " L0", 0, 1, ["L0"]):
            with self.subTest(stufe=s):
                with self.assertRaises(k2.K2Fehler) as m:
                    k2.struktur_pruefen(self._daten(s))
                self.assertEqual(m.exception.grund, "k2_stufe_unbekannt")

    def test_geaenderter_wertebereich_wird_verweigert(self):
        for w in ([], ["L0"], ["L0", "L1", "L2", "L3", "L4", "L5"], ["S0", "S1", "S2"]):
            with self.subTest(stufe_werte=w):
                with self.assertRaises(k2.K2Fehler) as m:
                    k2.struktur_pruefen(self._daten("L0", w))
                self.assertEqual(m.exception.grund, "k2_struktur")

    def test_geaenderte_zeile_ohne_neuen_hash_wird_verweigert(self):
        with tempfile.TemporaryDirectory() as t:
            for n in (k2.DATEI, k2.HASHDATEI):
                shutil.copy(k2.K2_ORDNER / n, t)
            _, daten = k2.laden(t)
            code = "test.neue-zeile"
            while code in {z["code"] for z in daten["zeilen"]}:
                code += "-x"
            daten["zeilen"].append({"code": code, "stufe": "L0", "vertretung": "S0"})
            (Path(t) / k2.DATEI).write_text(json.dumps(daten), encoding="utf-8")
            with self.assertRaises(k2.K2Fehler) as m:
                k2.pruefen(t)
            self.assertEqual(m.exception.grund, "k2_hash_abweichung")
            # mit neuem Hash, aber ohne Antrag (SV-02) wird sie verweigert
            neu = k2.sha256_bytes((Path(t) / k2.DATEI).read_bytes())
            (Path(t) / k2.HASHDATEI).write_text(neu + "\n", encoding="utf-8")
            with self.assertRaises(k2.K2Fehler) as m:
                k2.pruefen(t)
            self.assertEqual(m.exception.grund, "k2_antrag_fehlt")
            # mit neuem Hash und Antrag besteht sie
            (Path(t) / k2.ANTRAGSDATEI).write_text(json.dumps({"antraege": [{"hash": neu, "antrag": "F-test"}]}), encoding="utf-8")
            k2.pruefen(t)

    def test_antrag_ohne_kennung_zaehlt_nicht(self):
        with tempfile.TemporaryDirectory() as t:
            for n in (k2.DATEI, k2.HASHDATEI, k2.ANTRAGSDATEI):
                shutil.copy(k2.K2_ORDNER / n, t)
            h = k2.soll_hash(t)
            (Path(t) / k2.ANTRAGSDATEI).write_text(json.dumps({"antraege": [{"hash": h, "antrag": " "}]}), encoding="utf-8")
            with self.assertRaises(k2.K2Fehler) as m:
                k2.pruefen(t)
            self.assertEqual(m.exception.grund, "k2_antrag_fehlt")

    def test_gelieferter_stand_hat_antrag(self):
        k2.pruefen()

    def test_vertretung_des_stabs_in_p1_wird_verweigert(self):
        daten = {"klasse": "A", "spalten": k2.SPALTEN, "stufe_werte": k2.STUFE_WERTE,"vertretung_werte": ["S0", "S1", "S2"],
                 "zeilen": [{"code": "P1.2.2", "stufe": "L0", "vertretung": "S1"}]}
        with self.assertRaises(k2.K2Fehler) as m:
            k2.struktur_pruefen(daten)
        self.assertEqual(m.exception.grund, "k2_p1_vertretung")


VORSCHLAG = "klasse-a-vorschlag.json"
KA_CODES = ["KA-Budget", "KA-Repos", "KA-DA", "KA-Austausch"]
OHNE_WERT = {"stufe": "Gründer setzt", "vertretung": "Gründer setzt"}


def tabelle_schreiben(ordner, zeilen):
    """Testtabelle (Fixture) mit passendem Hash und Antrag. Die Werte sind reine Testwerte, kein Vorschlag."""
    daten = {"klasse": "A", "spalten": k2.SPALTEN, "stufe_werte": k2.STUFE_WERTE, "vertretung_werte": ["S0", "S1", "S2"],
             "p1_vertretung": "nie", "zeilen": zeilen}
    datei = Path(ordner) / k2.DATEI
    datei.write_text(json.dumps(daten), encoding="utf-8")
    neu = k2.sha256_bytes(datei.read_bytes())
    (Path(ordner) / k2.HASHDATEI).write_text(neu + "\n", encoding="utf-8")
    (Path(ordner) / k2.ANTRAGSDATEI).write_text(json.dumps({"antraege": [{"hash": neu, "antrag": "F-test"}]}),
                                               encoding="utf-8")


class VorschlagNichtWirksam(unittest.TestCase):
    """Gemeinsame Prüfung der Zeilenvorschläge, unabhängig vom Inhalt der wirksamen Datei."""

    def vorschlag_aendert_nichts(self, datei, codes):
        # Vergleich ohne und mit Vorschlagsdatei neben der wirksamen Datei
        with tempfile.TemporaryDirectory() as t:
            for n in (k2.DATEI, k2.HASHDATEI, k2.ANTRAGSDATEI):
                shutil.copy(k2.K2_ORDNER / n, t)
            ohne = k2.pruefen(t)
            shutil.copy(k2.K2_ORDNER / datei, t)
            mit = k2.pruefen(t)
        self.assertEqual(mit, ohne)
        # neben einer leeren Tabelle kommt kein Code des Vorschlags dazu
        with tempfile.TemporaryDirectory() as t:
            tabelle_schreiben(t, [])
            shutil.copy(k2.K2_ORDNER / datei, t)
            self.assertFalse({z["code"] for z in k2.pruefen(t)["zeilen"]} & set(codes))
        # im k2-Ordner selbst (alle Vorschläge liegen daneben) liefert pruefen genau den Inhalt der wirksamen Datei
        self.assertEqual(k2.pruefen(), json.loads((k2.K2_ORDNER / k2.DATEI).read_text(encoding="utf-8")))


class K2KaVorschlag:  # S-1486: liest private Vorschläge unter model/k2, läuft in internes Dokument (ebenso Stufe und Wege)
    """S-424: Die vier KA-Zeilen (KA-Budget ist die Zeile der Mittelklasse) stehen nur als Vorschlag da, ohne stufe und vertretung."""

    def _vorschlag(self):
        return json.loads((k2.K2_ORDNER / VORSCHLAG).read_text(encoding="utf-8"))

    def _zeile_pruefen(self, code, handlung):
        treffer = [z for z in self._vorschlag()["zeilen"] if z["code"] == code]
        self.assertEqual(len(treffer), 1, f"{code}: genau eine Zeile")
        z = treffer[0]
        self.assertEqual(set(z), {"code", "handlung", "quelle", "stufe", "vertretung", "offen"})
        self.assertEqual(z["handlung"], handlung)
        self.assertIn(f"Antwort 2 des Architekten vom 26.11., Nr. 3, Zeile {code};", z["quelle"])
        self.assertIsNone(z["stufe"])
        self.assertIsNone(z["vertretung"])
        self.assertEqual(z["offen"], OHNE_WERT)

    def test_zeile_ka_budget(self):
        self._zeile_pruefen("KA-Budget", "Budget über D, B ändern, Wochenbudget außerhalb DA-n, f, Deckel, kosten, Staffelwerte, "
                                         "Zieltor-Liste, Richtsätze, Positivlisten, Cashout (k2-Zeilen 5.4, 5.5, 2.7, X4)")

    def test_zeile_ka_repos(self):
        self._zeile_pruefen("KA-Repos", "Merge, Einspielen, Update, Version außerhalb des Rahmens, X1–X8")

    def test_zeile_ka_da(self):
        self._zeile_pruefen("KA-DA", "Daueraufträge (auch DA-n) erteilen und widerrufen, öffnen, `firma stab`, `firma architekt`, "
                                     "Korrekturen an der Kette")

    def test_zeile_ka_austausch(self):
        self._zeile_pruefen("KA-Austausch", "Austausch verbinden (E-8, ToBe §6.2 Zeile 6.9)")

    def test_vorschlag_hat_genau_die_vier_zeilen(self):
        self.assertEqual([z["code"] for z in self._vorschlag()["zeilen"]], KA_CODES)

    def test_vorschlag_ist_nicht_wirksam(self):
        self.vorschlag_aendert_nichts(VORSCHLAG, KA_CODES)

    def test_vorschlagszeile_in_wirksamer_datei_wird_verweigert(self):
        _, wirksam = k2.laden()
        for z in self._vorschlag()["zeilen"]:
            with self.subTest(code=z["code"]):
                # so, wie die Zeile im Vorschlag steht (mit handlung, quelle, offen)
                with self.assertRaises(k2.K2Fehler) as m:
                    k2.struktur_pruefen(dict(wirksam, zeilen=[z]))
                self.assertEqual(m.exception.grund, "k2_struktur")
                # auf die wirksamen Spalten gekürzt fehlt die Stufe
                with self.assertRaises(k2.K2Fehler) as m:
                    k2.struktur_pruefen(dict(wirksam, zeilen=[{s: z[s] for s in k2.SPALTEN}]))
                self.assertEqual(m.exception.grund, "k2_ohne_stufe")


VORSCHLAG_STUFE = "klasse-a-vorschlag-stufe.json"
STUFE_CODES = ["KA-Ziel", "KA-Planung", "KA-Ident"]


class K2StufeJeCodeVorschlag:
    """S-438: KA-Ziel, KA-Planung und KA-Ident mit den Spalten stufe und vertretung, ohne Vorgabe als Lücke "Gründer setzt"."""

    def _vorschlag(self):
        return json.loads((k2.K2_ORDNER / VORSCHLAG_STUFE).read_text(encoding="utf-8"))

    def _zeile_pruefen(self, code, handlung):
        treffer = [z for z in self._vorschlag()["zeilen"] if z["code"] == code]
        self.assertEqual(len(treffer), 1, f"{code}: genau eine Zeile")
        z = treffer[0]
        self.assertEqual(set(z), {"code", "handlung", "quelle", "stufe", "vertretung", "offen"})
        self.assertEqual(z["handlung"], handlung)
        self.assertIn(f"(traeger-inhalte.md), Zeile {code};", z["quelle"])
        self.assertIsNone(z["stufe"])
        self.assertIsNone(z["vertretung"])
        self.assertEqual(z["offen"], OHNE_WERT)

    def test_zeile_ka_ziel(self):
        self._zeile_pruefen("KA-Ziel", "Ziel freigeben (mit B), verwerfen, abnehmen (auch --trotz), "
                                       "Zielkriterium inhaltlich ändern")

    def test_zeile_ka_planung(self):
        self._zeile_pruefen("KA-Planung", "Planung starten, Ziel aus Planung nehmen, Go vorab setzen/zurücknehmen, "
                                          "Zurückstellen nach Start")

    def test_zeile_ka_ident(self):
        self._zeile_pruefen("KA-Ident", "Identitäten Browser-Arbeitsplatz und Planprüfer")

    def test_vorschlag_hat_genau_die_drei_zeilen_ohne_doppel(self):
        codes = [z["code"] for z in self._vorschlag()["zeilen"]]
        self.assertEqual(codes, STUFE_CODES)
        self.assertFalse(set(codes) & set(KA_CODES), "keine Zeile aus S-424 ein zweites Mal")

    def test_vorschlag_ist_nicht_wirksam(self):
        self.vorschlag_aendert_nichts(VORSCHLAG_STUFE, STUFE_CODES)

    def test_vorschlagszeile_ohne_stufe_ist_nicht_wirksam_zu_machen(self):
        _, wirksam = k2.laden()
        for z in self._vorschlag()["zeilen"]:
            with self.subTest(code=z["code"]):
                with self.assertRaises(k2.K2Fehler) as m:
                    k2.struktur_pruefen(dict(wirksam, zeilen=[{s: z[s] for s in k2.SPALTEN}]))
                self.assertEqual(m.exception.grund, "k2_ohne_stufe")


VORSCHLAG_WEGE = "klasse-a-vorschlag-wege.json"
WEGE_CODES = ["Z36-k2", "k2-uebrige", "k2-Z4.5", "k2-Z2.2", "k2-Z4.1", "k2-AueberChat"]
VORGABE_P1 = "Vorgabe vertretung: S0 (P1-Zeile, antwort-3-br15.md:3; geht vor abgleich „Vorschlag S1“)"
VORGABE_WAS_3 = "Vorgaben nach Z36-was-3: „höchstens S1“ und „Zieltor beim Gründer, per Terminal-Verb“"


class K2WegeVorschlag:
    """S-439: Die weiteren k2-Zeilen stehen nur als Vorschlag da; stufe und vertretung sind die Lücke "Gründer setzt"."""

    def _vorschlag(self):
        return json.loads((k2.K2_ORDNER / VORSCHLAG_WEGE).read_text(encoding="utf-8"))

    def _zeile(self, code):
        treffer = [z for z in self._vorschlag()["zeilen"] if z["code"] == code]
        self.assertEqual(len(treffer), 1, f"{code}: genau eine Zeile")
        return treffer[0]

    def _zeile_pruefen(self, code, handlung, dort_genannt):
        z = self._zeile(code)
        self.assertEqual(set(z), {"code", "handlung", "quelle", "stufe", "vertretung", "offen"})
        self.assertEqual(z["handlung"], handlung)
        self.assertIn(f"(traeger-inhalte.md), Zeile {code}; dort genannt: {dort_genannt}", z["quelle"])
        self.assertIsNone(z["stufe"])
        self.assertIsNone(z["vertretung"])
        self.assertEqual(z["offen"], OHNE_WERT)
        return z

    def test_zeile_z36_k2(self):
        self._zeile_pruefen("Z36-k2", "Klasse-A-Tore bleiben: k2-handlungen.yaml 1:1 nach Tabelle, Hash-Regel, Rollentests",
                            "Backlog Z-36 k2")

    def test_zeile_k2_uebrige(self):
        self._zeile_pruefen("k2-uebrige", "Übrige k2-Zeilen: je Zeile die Stufe nach G-50 ergänzen. "
                                          "Nach der Abgrenzung zu S-424 und S-438 bleibt keine eigene Handlung",
                            "Zuordnung T §6.2")

    def test_zeile_k2_z4_5(self):
        self._zeile_pruefen("k2-Z4.5", "Zeile 4.5 Zurückstellen nach Start nur Gründer im Terminal", "Zuordnung T §6.2")

    def test_zeile_k2_z2_2(self):
        z = self._zeile_pruefen("k2-Z2.2", "Zeile 2.2 Ziel freigeben (freigabe erteilen Art ziel)",
                                "Zuordnung T Z. 107, 1021")
        self.assertIn(VORGABE_P1, z["quelle"])
        self.assertIn(VORGABE_WAS_3, z["quelle"])

    def test_zeile_k2_z4_1(self):
        z = self._zeile_pruefen("k2-Z4.1", "Zeile 4.1/4.2 Planung starten, Ziel aus Planung nehmen",
                                "Zuordnung T Z. 95, 1021")
        self.assertIn(VORGABE_P1, z["quelle"])
        self.assertNotIn("Z36-was-3", z["quelle"])

    def test_zeile_k2_ueber_chat(self):
        self._zeile_pruefen("k2-AueberChat", "„A über Chat“: Kettentyp a_ueber_chat und Sofortnachricht",
                            "Zuordnung T Z. 1055, 1057")

    def test_vorschlag_hat_genau_die_sechs_zeilen_ohne_doppel(self):
        daten = self._vorschlag()
        self.assertEqual(daten["art"], "zeilenvorschlag")
        codes = [z["code"] for z in daten["zeilen"]]
        self.assertEqual(codes, WEGE_CODES)
        self.assertFalse(set(codes) & set(KA_CODES + STUFE_CODES), "keine Zeile aus S-424 oder S-438 ein zweites Mal")

    def test_keine_handlung_der_ka_zeilen_in_den_handlungen(self):
        # Handlungen der Zeilen aus S-424 und der Identitäten (KA-Ident, S-438), auch soweit k2-uebrige sie nennt
        fremd = ["X4", "X1–X8", "6.2", "6.3", "6.4", "6.6", "6.8", "6.9", "6.10", "2.5", "Identität", "Cashout", "Merge",
                 "Einspielen", "Dauerauftr", "Korrektur", "Austausch"]
        for z in self._vorschlag()["zeilen"]:
            for wort in fremd:
                with self.subTest(code=z["code"], wort=wort):
                    self.assertNotIn(wort, z["handlung"])

    def test_k2_liest_die_datei_nicht_als_wirksam(self):
        self.assertNotEqual(VORSCHLAG_WEGE, k2.DATEI)
        self.vorschlag_aendert_nichts(VORSCHLAG_WEGE, WEGE_CODES)

    def test_vorschlagszeile_ist_so_nicht_wirksam_zu_machen(self):
        _, wirksam = k2.laden()
        for z in self._vorschlag()["zeilen"]:
            with self.subTest(code=z["code"]):
                with self.assertRaises(k2.K2Fehler) as m:
                    k2.struktur_pruefen(dict(wirksam, zeilen=[z]))
                self.assertEqual(m.exception.grund, "k2_struktur")
                with self.assertRaises(k2.K2Fehler) as m:
                    k2.struktur_pruefen(dict(wirksam, zeilen=[{s: z[s] for s in k2.SPALTEN}]))
                self.assertEqual(m.exception.grund, "k2_ohne_stufe")


P1_CODES = ["P1.2.2"] + list(k2.P1_ZEILEN) + ["k2-Z" + n for n in k2.P1_ZEILEN]


class K2VertretungInP1(unittest.TestCase):
    """S-438: In P1 vertritt der Stab nie. Eine P1-Zeile hat vertretung S0, jeder andere Wert wird verweigert."""

    def _daten(self, code, vertretung):
        _, wirksam = k2.laden()
        return dict(wirksam, zeilen=[{"code": code, "stufe": "L0", "vertretung": vertretung}])

    def test_p1_zeilen_laut_a_k2(self):
        self.assertEqual(k2.P1_ZEILEN, ("2.2", "3.1", "3.2", "3.6", "4.1"))
        _, wirksam = k2.laden()
        self.assertEqual(wirksam["p1_vertretung"], "nie")

    def test_p1_zeile_mit_s0_besteht(self):
        for code in P1_CODES:
            with self.subTest(code=code):
                k2.struktur_pruefen(self._daten(code, "S0"))

    def test_p1_zeile_mit_anderem_wert_wird_verweigert(self):
        for code in P1_CODES:
            for wert in ("S1", "S2", None, "", "S3", "s0"):
                with self.subTest(code=code, vertretung=wert):
                    with self.assertRaises(k2.K2Fehler) as m:
                        k2.struktur_pruefen(self._daten(code, wert))
                    self.assertEqual(m.exception.grund, "k2_p1_vertretung")

    def test_vertretung_in_p1_wird_auch_mit_neuem_hash_und_antrag_verweigert(self):
        with tempfile.TemporaryDirectory() as t:
            datei = Path(t) / k2.DATEI
            datei.write_text(json.dumps(self._daten("4.1", "S1")), encoding="utf-8")
            neu = k2.sha256_bytes(datei.read_bytes())
            (Path(t) / k2.HASHDATEI).write_text(neu + "\n", encoding="utf-8")
            (Path(t) / k2.ANTRAGSDATEI).write_text(json.dumps({"antraege": [{"hash": neu, "antrag": "F-test"}]}), encoding="utf-8")
            with self.assertRaises(k2.K2Fehler) as m:
                k2.pruefen(t)
            self.assertEqual(m.exception.grund, "k2_p1_vertretung")

    def test_ausserhalb_von_p1_gilt_der_wertebereich_s0_bis_s2(self):
        for code in ("2.20", "14.1", "5.4", "KA-Ziel"):
            for wert in ("S0", "S1", "S2"):
                with self.subTest(code=code, vertretung=wert):
                    k2.struktur_pruefen(self._daten(code, wert))
        with self.assertRaises(k2.K2Fehler) as m:
            k2.struktur_pruefen(self._daten("5.4", "S3"))
        self.assertEqual(m.exception.grund, "k2_struktur")


# Prüfungen, die zusätzlich gegen eine Tabelle mit Zeilen laufen (S-440, k1 d)
INHALTSUNABHAENGIG = (K2KlasseA, K2VertretungInP1)  # S-1486: die Vorschlag-Klassen ergänzt internes Dokument
# Reine Testwerte: delegate.task.claim, eine P1-Zeile und je ein Code aus S-424, S-438 und S-439. Seit S-623 trägt jede Zeile eine vertretung.
FIXTURE_ZEILEN = [
    {"code": "delegate.task.claim", "stufe": "L0", "vertretung": "S1"},
    {"code": "P1.2.2", "stufe": "L1", "vertretung": "S0"},
    {"code": KA_CODES[0], "stufe": "L2", "vertretung": "S0"},
    {"code": STUFE_CODES[0], "stufe": "L3", "vertretung": "S2"},
    {"code": WEGE_CODES[0], "stufe": "L4", "vertretung": "S1"},
]


class K2PruefungenMitZeilen(unittest.TestCase):
    """S-440: Die Prüfungen dieser Datei hängen nicht daran, dass klasse-a.json leer ist, keine Werte trägt oder ein
    Code darin fehlt. Dieselben Prüfungen laufen gegen eine Fixture mit gültigen Zeilen, Hash und Antrag."""

    KLASSEN = INHALTSUNABHAENGIG
    VORSCHLAEGE = ()

    def test_dieselben_pruefungen_sind_mit_zeilen_gruen(self):
        with tempfile.TemporaryDirectory() as t:
            tabelle_schreiben(t, FIXTURE_ZEILEN)
            for n in self.VORSCHLAEGE:
                shutil.copy(k2.K2_ORDNER / n, t)
            lader = unittest.TestLoader()
            suite = unittest.TestSuite(lader.loadTestsFromTestCase(k) for k in self.KLASSEN)
            anzahl = suite.countTestCases()
            ergebnis = unittest.TestResult()
            with mock.patch.object(k2, "K2_ORDNER", Path(t)):
                self.assertEqual(k2.pruefen()["zeilen"], FIXTURE_ZEILEN)
                suite.run(ergebnis)
        self.assertGreater(anzahl, 0)
        self.assertEqual(ergebnis.testsRun, anzahl)
        self.assertEqual([(str(f), text) for f, text in ergebnis.failures + ergebnis.errors], [])
        self.assertEqual(ergebnis.skipped, [])

    def test_geaenderte_bestehende_zeile_ohne_neuen_hash_wird_verweigert(self):
        for feld, wert in (("stufe", "L4"), ("vertretung", "S0"), ("code", "test.anderer-code")):
            with self.subTest(feld=feld), tempfile.TemporaryDirectory() as t:
                tabelle_schreiben(t, FIXTURE_ZEILEN)
                daten = k2.pruefen(t)
                self.assertNotEqual(daten["zeilen"][0][feld], wert)
                daten["zeilen"][0][feld] = wert
                (Path(t) / k2.DATEI).write_text(json.dumps(daten), encoding="utf-8")
                with self.assertRaises(k2.K2Fehler) as m:
                    k2.pruefen(t)
                self.assertEqual(m.exception.grund, "k2_hash_abweichung")


# Annahme: k2-handlungen.yaml liegt neben der k2-Datei. Ihr Format ist im Produkt nicht festgelegt; hier wird nur geprüft,
# ob sie da ist. Gelesen wird sie von den Rollentests.
HANDLUNGEN = "k2-handlungen.yaml"
# Code der Zeile -> Rollentest: Funktion(zeile, pfad_zu_k2_handlungen), die bei Abweichung scheitert. S-710: je wirksamer Zeile `k2.rollentest`
# (alle Tests test_rolle[<zeile>-<handlung>-planpruefer] der Zeile); ohne wirksame Zeile leer. Erwartungswerte kommen aus k2-handlungen.yaml, hier stehen keine.
def rollentests_je_zeile():
    try:
        return {z["code"]: k2.rollentest for z in k2.laden()[1]["zeilen"]}
    except (OSError, ValueError, KeyError, TypeError):  # die ungültige Datei zeigen die Prüfungen oben
        return {}


ROLLENTESTS = rollentests_je_zeile()


def rollentests_ausfuehren(rollentests, ordner=None):
    """Liest die Zeilen der geprüften k2-Datei und führt je Zeile ihren Rollentest aus. Liefert die Codes der gelaufenen
    Rollentests. Scheitert mit allen Befunden, je Zeile unter Nennung des Codes."""
    ordner = Path(ordner) if ordner else k2.K2_ORDNER
    zeilen = k2.pruefen(ordner)["zeilen"]
    if not zeilen:
        return []
    handlungen = ordner / HANDLUNGEN
    befunde, gelaufen = [], []
    if not handlungen.is_file():
        befunde.append(f"k2_handlungen_fehlt: {k2.DATEI} hat Zeilen, aber {HANDLUNGEN} fehlt")
    for z in zeilen:
        test = rollentests.get(z["code"])
        if not callable(test):
            befunde.append(f"k2_rollentest_fehlt: {z['code']}")
        elif handlungen.is_file():
            try:
                test(dict(z), handlungen)
            except Exception as e:  # auch SkipTest: Ein übersprungener Rollentest belegt nichts
                befunde.append(f"k2_rollentest_rot: {z['code']}: {type(e).__name__}: {e}")
            else:
                gelaufen.append(z["code"])
    if befunde:
        raise AssertionError("\n".join(befunde))
    return gelaufen


class K2Rollentests(unittest.TestCase):
    """S-440: Je Tabellenzeile der k2-Datei ein Rollentest."""

    def test_je_zeile_der_k2_datei_laeuft_ein_rollentest(self):
        gelaufen = rollentests_ausfuehren(ROLLENTESTS)
        self.assertEqual(gelaufen, [z["code"] for z in k2.laden()[1]["zeilen"]])


class K2RollentestMechanismus(unittest.TestCase):
    """S-440: Derselbe Mechanismus gegen Testtabellen. Die Fixtures bringen Zeilen, Handlungen und Rollentests selbst mit."""

    ZEILEN = [{"code": "test.zeile-eins", "stufe": "L0", "vertretung": "S0"},
              {"code": "test.zeile-zwei", "stufe": "L1", "vertretung": "S1"}]
    # Testdaten im Format nur dieser Fixture (JSON, damit ohne YAML-Bibliothek lesbar)
    ERWARTET = {"test.zeile-eins": {"testrolle": "S0"}, "test.zeile-zwei": {"testrolle": "S1"}}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ordner = Path(tmp.name)
        self.aufrufe = []

    def _fixture(self, zeilen, erwartet=None):
        tabelle_schreiben(self.ordner, zeilen)
        if erwartet is not None:
            (self.ordner / HANDLUNGEN).write_text(json.dumps(erwartet), encoding="utf-8")

    def _rollentest(self, zeile, handlungen):
        self.aufrufe.append(zeile["code"])
        erwartet = json.loads(handlungen.read_text(encoding="utf-8"))[zeile["code"]]["testrolle"]
        self.assertEqual(zeile["vertretung"], erwartet)

    def _rollentests(self):
        return {z["code"]: self._rollentest for z in self.ZEILEN}

    def _scheitert(self, rollentests):
        with self.assertRaises(AssertionError) as m:
            rollentests_ausfuehren(rollentests, self.ordner)
        return str(m.exception)

    def test_mit_rollentest_je_zeile_gruen(self):
        self._fixture(self.ZEILEN, self.ERWARTET)
        codes = [z["code"] for z in self.ZEILEN]
        self.assertEqual(rollentests_ausfuehren(self._rollentests(), self.ordner), codes)
        self.assertEqual(self.aufrufe, codes)

    def test_zeile_ohne_rollentest_scheitert_und_nennt_den_code(self):
        self._fixture(self.ZEILEN, self.ERWARTET)
        rollentests = self._rollentests()
        del rollentests["test.zeile-zwei"]
        self.assertEqual(self._scheitert(rollentests), "k2_rollentest_fehlt: test.zeile-zwei")

    def test_der_test_der_k2_datei_scheitert_bei_zeile_ohne_rollentest(self):
        # derselbe Test wie für die wirksame Datei, hier auf die Fixture gerichtet
        self._fixture(self.ZEILEN, self.ERWARTET)
        ergebnis = unittest.TestResult()
        with mock.patch.object(k2, "K2_ORDNER", self.ordner), \
                mock.patch.dict(ROLLENTESTS, {"test.zeile-eins": self._rollentest}, clear=True):
            K2Rollentests("test_je_zeile_der_k2_datei_laeuft_ein_rollentest").run(ergebnis)
        self.assertEqual((ergebnis.testsRun, len(ergebnis.failures), ergebnis.errors), (1, 1, []))
        self.assertIn("k2_rollentest_fehlt: test.zeile-zwei", ergebnis.failures[0][1])
        self.assertNotIn("k2_rollentest_fehlt: test.zeile-eins", ergebnis.failures[0][1])

    def test_roter_oder_uebersprungener_rollentest_scheitert_und_nennt_den_code(self):
        self._fixture(self.ZEILEN, dict(self.ERWARTET, **{"test.zeile-zwei": {"testrolle": "S2"}}))
        self.assertTrue(self._scheitert(self._rollentests()).startswith("k2_rollentest_rot: test.zeile-zwei: "))

        def ueberspringt(zeile, handlungen):
            raise unittest.SkipTest("ausgelassen")
        text = self._scheitert(dict(self._rollentests(), **{"test.zeile-zwei": ueberspringt}))
        self.assertEqual(text, "k2_rollentest_rot: test.zeile-zwei: SkipTest: ausgelassen")

    def test_leere_tabelle_ohne_handlungen_ist_gruen(self):
        self._fixture([])
        self.assertEqual(rollentests_ausfuehren({}, self.ordner), [])

    def test_zeilen_ohne_handlungen_scheitern_mit_benannter_meldung(self):
        self._fixture(self.ZEILEN)
        self.assertEqual(self._scheitert(self._rollentests()),
                         f"k2_handlungen_fehlt: {k2.DATEI} hat Zeilen, aber {HANDLUNGEN} fehlt")
        self.assertEqual(self.aufrufe, [])
        # ohne Handlungen und ohne Rollentests nennt die Meldung auch jeden Code
        text = self._scheitert({})
        for z in self.ZEILEN:
            self.assertIn(f"k2_rollentest_fehlt: {z['code']}", text)

    def test_geaenderte_tabelle_ohne_neuen_hash_laesst_keinen_rollentest_laufen(self):
        self._fixture(self.ZEILEN, self.ERWARTET)
        datei = self.ordner / k2.DATEI
        datei.write_text(datei.read_text(encoding="utf-8").replace('"L1", "vertretung"', '"L2", "vertretung"'),
                         encoding="utf-8")
        with self.assertRaises(k2.K2Fehler) as m:
            rollentests_ausfuehren(self._rollentests(), self.ordner)
        self.assertEqual(m.exception.grund, "k2_hash_abweichung")
        self.assertEqual(self.aufrufe, [])


# S-623 (A-k2): Antrag an den Gründer zur k2-Datei Klasse A für den Einspieltermin 0.18.7 (Einspieltermin 2, nach Release-E5)
GS = "Gründer setzt"
K2_HASH_VOR_S623 = "46edd1c55728ecbb8880f06c841444fe4afcc13c0855d7b82514c59ee95baddf"
ANTRAG_CODES = KA_CODES + STUFE_CODES + WEGE_CODES
OHNE_HANDLUNG = ["Z36-k2", "k2-uebrige"]
P1_IM_ANTRAG = ["k2-Z2.2", "k2-Z4.1"]
# Je Handlung einer Zeile ein Eintrag, aus dem Wortlaut des Zeilenvorschlags (k1: „jede einzeln, kein Sammelcode“)
HANDLUNGEN_S623 = {
    "KA-Budget": ["Budget über D", "B ändern", "Wochenbudget außerhalb DA-n", "f", "Deckel", "kosten", "Staffelwerte", "Zieltor-Liste",
                  "Richtsätze", "Positivlisten", "Cashout"],
    "KA-Repos": ["Merge", "Einspielen", "Update", "Version außerhalb des Rahmens", "X1–X8"],
    "KA-DA": ["Daueraufträge (auch DA-n) erteilen", "Daueraufträge (auch DA-n) widerrufen", "öffnen", "`firma stab`", "`firma architekt`",
              "Korrekturen an der Kette"],
    "KA-Austausch": ["Austausch verbinden"],
    "KA-Ziel": ["Ziel freigeben (mit B)", "Ziel verwerfen", "Ziel abnehmen (auch --trotz)", "Zielkriterium inhaltlich ändern"],
    "KA-Planung": ["Planung starten", "Ziel aus Planung nehmen", "Go vorab setzen", "Go vorab zurücknehmen", "Zurückstellen nach Start"],
    "KA-Ident": ["Identität Browser-Arbeitsplatz", "Identität Planprüfer"],
    "Z36-k2": [],
    "k2-uebrige": [],
    "k2-Z4.5": ["Zurückstellen nach Start (Zeile 4.5)"],
    "k2-Z2.2": ["Ziel freigeben (freigabe erteilen Art ziel)"],
    "k2-Z4.1": ["Planung starten (Zeile 4.1)", "Ziel aus Planung nehmen (Zeile 4.2)"],
    "k2-AueberChat": ["Kettentyp a_ueber_chat", "Sofortnachricht"],
}


class S623Antrag(unittest.TestCase):
    """S-623 k1: Antrag mit Wertevorschlag nur aus benannten Vorgaben, sonst gekennzeichnete Lücken; Weigerungscode je Handlung; vorgeschlagene
    Fassung mit sha256. Die wirksame Datei und k2_hash bleiben unverändert."""

    def antrag(self):
        return json.loads((k2.K2_ORDNER / k2.ZEILENANTRAG).read_text(encoding="utf-8"))

    def wirksam(self):
        return k2.laden()[1]

    @staticmethod
    def zeile(antrag, code):
        return next(z for z in antrag["zeilen"] if z["code"] == code)

    def mit(self, code, **felder):
        antrag = self.antrag()
        self.zeile(antrag, code).update(felder)
        return antrag

    def mit_handlung(self, code, handlung):
        antrag = self.antrag()
        self.zeile(antrag, code)["handlungen"][0] = handlung
        return antrag

    def nein(self, antrag, grund, wirksam=None):
        with self.assertRaises(k2.K2Fehler) as m:
            k2.zeilenantrag_pruefen(antrag, self.wirksam() if wirksam is None else wirksam)
        self.assertEqual(m.exception.grund, grund, str(m.exception))
        return str(m.exception)

    def ja(self, antrag):
        self.assertIsNone(k2.zeilenantrag_pruefen(antrag, self.wirksam()))

    def test_s623_antrag_liegt_als_datei_vor_und_wird_angenommen(self):
        geladen = k2.zeilenantrag_laden()
        antrag = geladen["antrag"]
        self.assertEqual((antrag["klasse"], antrag["art"], antrag["stand"], antrag["fassung"]), ("A", "antrag", "Vorschlag", k2.FASSUNG))
        self.assertIn("0.18.7", antrag["termin"])
        self.assertEqual([z["code"] for z in antrag["zeilen"]], ANTRAG_CODES)
        for z in antrag["zeilen"]:
            with self.subTest(code=z["code"]):
                self.assertEqual(z["stand"], "Vorschlag")
                self.assertIn("stufe", z)
                self.assertIn("vertretung", z)
        self.ja(self.antrag())

    def pruefe_s623_grundmenge_aus_den_zeilenvorschlaegen(self):
        self.assertEqual(k2.GRUNDMENGE, {"S-424": tuple(KA_CODES), "S-438": tuple(STUFE_CODES), "S-439": tuple(WEGE_CODES)})
        self.assertEqual(k2.MITTELKLASSE, "KA-Budget")
        antrag = self.antrag()
        for datei, story in ((VORSCHLAG, "S-424"), (VORSCHLAG_STUFE, "S-438"), (VORSCHLAG_WEGE, "S-439")):
            for v in json.loads((k2.K2_ORDNER / datei).read_text(encoding="utf-8"))["zeilen"]:
                with self.subTest(story=story, code=v["code"]):
                    z = self.zeile(antrag, v["code"])
                    self.assertEqual((z["herkunft"], z["wortlaut"]), (story, v["handlung"]))

    def test_s623_negativ_fehlende_zeile_der_grundmenge(self):
        for story, codes in (("S-424", KA_CODES), ("S-438", STUFE_CODES), ("S-439", WEGE_CODES)):
            for code in codes:
                with self.subTest(story=story, code=code):
                    antrag = self.antrag()
                    antrag["zeilen"] = [z for z in antrag["zeilen"] if z["code"] != code]
                    self.assertIn(story, self.nein(antrag, "k2_antrag_zeile_fehlt"))
        antrag = self.antrag()  # ein Antrag ganz ohne Zeile aus S-438
        antrag["zeilen"] = [z for z in antrag["zeilen"] if z["code"] not in STUFE_CODES]
        self.assertIn("S-438", self.nein(antrag, "k2_antrag_zeile_fehlt"))

    def test_s623_negativ_zeile_der_wirksamen_datei_fehlt_im_antrag(self):
        wirksam = dict(self.wirksam(), zeilen=[{"code": "delegate.task.claim", "stufe": "L0", "vertretung": "S1"}])
        self.assertIn("delegate.task.claim", self.nein(self.antrag(), "k2_antrag_zeile_fehlt", wirksam))
        wirksam = dict(self.wirksam(), zeilen=[{"code": "KA-Repos", "stufe": "L0", "vertretung": "S1"}])
        self.assertIsNone(k2.zeilenantrag_pruefen(self.antrag(), wirksam))

    def test_s623_werte_nur_mit_benannter_vorgabe(self):
        self.assertIn("Antwort 2 des Architekten vom 26.11., Nr. 3, Zeile KA-Budget: Budgetcodes höchstens S1", k2.QUELLE_MITTELKLASSE)
        self.assertIn("Antwort 2 des Architekten vom 26.11., Nr. 3, Zeile KA-DA: S0", k2.QUELLE_KA_DA)
        self.assertIn("Antwort 3 des Architekten vom 26.11., Nr. 1", k2.QUELLE_P1)
        for z in self.antrag()["zeilen"]:
            code = z["code"]
            with self.subTest(code=code):
                self.assertIsNone(z["stufe"], "keine Stufe hat eine Vorgabe")
                if code == "KA-DA" or code in P1_IM_ANTRAG:
                    quelle = k2.QUELLE_KA_DA if code == "KA-DA" else k2.QUELLE_P1
                    self.assertEqual((z["vertretung"], z["quelle"], z["kennzeichnung"]), ("S0", {"vertretung": quelle}, {"stufe": GS}))
                    self.assertNotIn("obergrenze", z)
                elif code == "KA-Budget":
                    self.assertEqual((z["vertretung"], z["obergrenze"], z["quelle"], z["kennzeichnung"]),
                                     (None, {"vertretung": "S1"}, {"vertretung": k2.QUELLE_MITTELKLASSE}, OHNE_WERT))
                else:
                    self.assertEqual((z["vertretung"], z["quelle"], z["kennzeichnung"]), (None, {}, OHNE_WERT))
                    self.assertNotIn("obergrenze", z)

    def test_s623_negativ_stufe_ausserhalb_l0_bis_l4(self):
        for wert in ("L5", "S0", "l0", " L0", 0, ["L0"]):
            with self.subTest(stufe=wert):
                self.nein(self.mit("KA-Repos", stufe=wert, kennzeichnung={"vertretung": GS}), "k2_antrag_stufe_unbekannt")

    def test_s623_negativ_vertretung_ausserhalb_s0_bis_s2(self):
        for code in ("KA-Repos", "KA-Budget"):
            for wert in ("S3", "s0", "L0", 1, ["S0"]):
                with self.subTest(code=code, vertretung=wert):
                    self.nein(self.mit(code, vertretung=wert, kennzeichnung={"stufe": GS}), "k2_antrag_vertretung_unbekannt")

    def test_s623_negativ_leeres_feld_ohne_kennzeichnung(self):
        for kennzeichnung in ({}, {"vertretung": GS}, {"stufe": "", "vertretung": GS}, {"stufe": "gründer setzt", "vertretung": GS},
                              {"stufe": GS, "vertretung": "offen"}):
            with self.subTest(kennzeichnung=kennzeichnung):
                self.nein(self.mit("KA-Repos", kennzeichnung=kennzeichnung), "k2_antrag_luecke_ohne_kennzeichnung")
        self.nein(self.mit("KA-Austausch", stufe="", kennzeichnung={"vertretung": GS}), "k2_antrag_luecke_ohne_kennzeichnung")
        self.nein(self.mit("KA-Budget", kennzeichnung={"stufe": GS}), "k2_antrag_luecke_ohne_kennzeichnung")

    def test_s623_negativ_wert_ohne_benannte_vorgabe(self):
        quelle = "Antwort 2 des Architekten vom 26.11., Nr. 3, Zeile KA-Repos: Die Stufe je Code setzt der Gründer"
        for code, felder in (("KA-Repos", {"stufe": "L2", "kennzeichnung": {"vertretung": GS}, "quelle": {"stufe": quelle}}),
                             ("KA-Ziel", {"vertretung": "S1", "kennzeichnung": {"stufe": GS}}),
                             ("KA-Budget", {"vertretung": "S1", "kennzeichnung": {"stufe": GS}}),  # Obergrenze, kein gewählter Einzelwert
                             ("KA-Budget", {"vertretung": "S0", "kennzeichnung": {"stufe": GS}}),
                             ("KA-DA", {"stufe": "L0", "kennzeichnung": {}}),
                             ("k2-Z2.2", {"stufe": "L1", "kennzeichnung": {}}),
                             ("Z36-k2", {"stufe": "L4", "kennzeichnung": {"vertretung": GS}}),
                             ("KA-Repos", {"obergrenze": {"vertretung": "S1"}})):
            with self.subTest(code=code, felder=felder):
                self.nein(self.mit(code, **felder), "k2_antrag_wert_ohne_vorgabe")

    def test_s623_negativ_handlung_ohne_vorschlag_und_ohne_code_offen(self):
        for handlung in ({"handlung": "Merge", "weigerungscode": None}, {"handlung": "Merge", "codestand": "", "weigerungscode": None},
                         {"handlung": "Merge", "codestand": None, "weigerungscode": None},
                         {"handlung": "Merge", "codestand": None, "weigerungscode": "nur_gruender"}):
            with self.subTest(handlung=handlung):
                self.nein(self.mit_handlung("KA-Repos", handlung), "k2_antrag_codestand_fehlt")

    def test_s623_negativ_vorschlag_ohne_herkunft(self):
        vorschlag = {"handlung": "Merge", "codestand": "Vorschlag", "weigerungscode": "nur_gruender"}
        for herkunft, grund in ((None, "k2_antrag_herkunft_fehlt"), ("", "k2_antrag_herkunft_fehlt"), ("  ", "k2_antrag_herkunft_fehlt"),
                                ("geschätzt", "k2_antrag_herkunft_unbekannt"), ("Zeilenvorschlag S-999", "k2_antrag_herkunft_unbekannt"),
                                ("Zeilenvorschlag S-4245", "k2_antrag_herkunft_unbekannt"), ("Entwurf Z-36", "k2_antrag_herkunft_unbekannt"),
                                ("Antwort des Stabs vom 26.11.", "k2_antrag_herkunft_unbekannt")):
            with self.subTest(herkunft=herkunft):
                handlung = dict(vorschlag) if herkunft is None else dict(vorschlag, herkunft=herkunft)
                self.nein(self.mit_handlung("KA-Repos", handlung), grund)
        self.nein(self.mit_handlung("KA-Repos", dict(vorschlag, weigerungscode=None, herkunft="Zeilenvorschlag S-424")),
                  "k2_antrag_vorschlag_ohne_code")

    def test_s623_vorschlag_mit_benannter_herkunft_wird_angenommen(self):
        vorschlag = {"handlung": "Merge", "codestand": "Vorschlag", "weigerungscode": "nur_gruender"}
        for herkunft in ("Zeilenvorschlag S-424", "Zeilenvorschlag S-438, Zeile KA-Planung", "Zeilenvorschlag S-439",
                         "Antwort 2 des Architekten vom 26.11., Nr. 3", "Antwort des Architekten vom 26.11."):
            with self.subTest(herkunft=herkunft):
                self.ja(self.mit_handlung("KA-Repos", dict(vorschlag, herkunft=herkunft)))
        for nummer in (263, 270, 286, 1044, 1423):
            with self.subTest(zeile=nummer):
                self.ja(self.mit_handlung("KA-Repos", dict(vorschlag, herkunft=f"{k2.Z36_ENTWURF}, Z. {nummer}",
                                                           kennzeichnung="Vorschlag, Herkunft Z-36 abgelehnt, nicht wirksam")))

    def test_s623_negativ_code_aus_dem_entwurf_ohne_woertliche_kennzeichnung(self):
        self.assertEqual(k2.Z36_KENNZEICHNUNG, "Vorschlag, Herkunft Z-36 abgelehnt, nicht wirksam")
        vorschlag = {"handlung": "Merge", "codestand": "Vorschlag", "weigerungscode": "nur_gruender", "herkunft": f"{k2.Z36_ENTWURF}, Z. 270"}
        for kennzeichnung in (None, "", "Vorschlag", "Vorschlag, Herkunft Z-36 abgelehnt", "vorschlag, herkunft z-36 abgelehnt, nicht wirksam",
                              "Vorschlag, Herkunft Z-36 abgelehnt, nicht wirksam."):
            with self.subTest(kennzeichnung=kennzeichnung):
                handlung = dict(vorschlag) if kennzeichnung is None else dict(vorschlag, kennzeichnung=kennzeichnung)
                self.nein(self.mit_handlung("KA-Repos", handlung), "k2_antrag_z36_ohne_kennzeichnung")
        for nummer in (262, 287, 1043, 1424):
            with self.subTest(zeile=nummer):
                self.nein(self.mit_handlung("KA-Repos", dict(vorschlag, herkunft=f"{k2.Z36_ENTWURF}, Z. {nummer}",
                                                             kennzeichnung=k2.Z36_KENNZEICHNUNG)), "k2_antrag_herkunft_unbekannt")

    def test_s623_negativ_codestand_freigegeben_im_antrag(self):
        for stand in ("freigegeben", "Freigegeben", "wirksam", "vorschlag", "code offen"):
            with self.subTest(codestand=stand):
                self.nein(self.mit_handlung("KA-Repos", {"handlung": "Merge", "codestand": stand, "weigerungscode": "nur_gruender",
                                                         "herkunft": "Zeilenvorschlag S-424"}), "k2_antrag_codestand_unzulaessig")

    def test_s623_negativ_code_offen_mit_code(self):
        for mehr in ({"weigerungscode": "nur_gruender"}, {"weigerungscode": None, "herkunft": "Zeilenvorschlag S-424"},
                     {"weigerungscode": None, "kennzeichnung": k2.Z36_KENNZEICHNUNG}):
            with self.subTest(mehr=mehr):
                self.nein(self.mit_handlung("KA-Repos", {"handlung": "Merge", "codestand": "Code offen", **mehr}), "k2_antrag_code_offen_mit_code")

    def test_s623_je_handlung_einzeln_mit_genau_einem_codestand(self):
        for z in self.antrag()["zeilen"]:
            with self.subTest(code=z["code"]):
                self.assertNotIn("weigerungscode", z)
                self.assertEqual([h["handlung"] for h in z["handlungen"]], HANDLUNGEN_S623[z["code"]])
                for h in z["handlungen"]:
                    self.assertEqual((h["codestand"], h["weigerungscode"]), ("Code offen", None), "ohne benannte Herkunft kein Code")
                    self.assertNotIn("herkunft", h)
        for code in OHNE_HANDLUNG:
            with self.subTest(code=code):
                z = self.zeile(self.antrag(), code)
                self.assertEqual((z["keine_eigene_handlung"], z["handlungen"]), (True, []))
        for code in set(ANTRAG_CODES) - set(OHNE_HANDLUNG):
            with self.subTest(code=code):
                self.assertFalse(self.zeile(self.antrag(), code)["keine_eigene_handlung"])

    def test_s623_negativ_sammelcode_und_doppelte_handlung(self):
        self.nein(self.mit("KA-Budget", weigerungscode="nur_gruender"), "k2_antrag_sammelcode")
        self.nein(self.mit("k2-uebrige", weigerungscode=None), "k2_antrag_sammelcode")
        antrag = self.antrag()
        z = self.zeile(antrag, "KA-Repos")
        z["handlungen"].append(dict(z["handlungen"][0]))
        self.nein(antrag, "k2_antrag_struktur")

    def test_s623_negativ_eigene_handlung_und_zugleich_keine_eigene(self):
        offen = {"handlung": "Stufe ergänzen", "codestand": "Code offen", "weigerungscode": None}
        self.nein(self.mit("k2-uebrige", handlungen=[offen]), "k2_antrag_handlung_widerspruch")
        self.nein(self.mit("KA-Repos", keine_eigene_handlung=True), "k2_antrag_handlung_widerspruch")

    def test_s623_negativ_weder_eigene_handlung_noch_keine_eigene(self):
        self.nein(self.mit("KA-Repos", handlungen=[]), "k2_antrag_handlung_fehlt")
        self.nein(self.mit("Z36-k2", keine_eigene_handlung=False), "k2_antrag_handlung_fehlt")

    def test_s623_negativ_mittelklasse_mit_vertretung_ueber_s1(self):
        self.nein(self.mit("KA-Budget", vertretung="S2", kennzeichnung={"stufe": GS}), "k2_antrag_obergrenze")
        for felder in ({"obergrenze": {"vertretung": "S2"}}, {"obergrenze": {}}, {"quelle": {}}):
            with self.subTest(felder=felder):
                self.nein(self.mit("KA-Budget", **felder), "k2_antrag_obergrenze")
        antrag = self.antrag()
        del self.zeile(antrag, "KA-Budget")["obergrenze"]
        self.nein(antrag, "k2_antrag_obergrenze")

    def test_s623_negativ_ka_da_mit_vertretung_ungleich_s0(self):
        for wert in ("S1", "S2", None, ""):
            with self.subTest(vertretung=wert):
                self.nein(self.mit("KA-DA", vertretung=wert, kennzeichnung={"stufe": GS, "vertretung": GS}), "k2_antrag_vorgabe_abweichung")
        self.nein(self.mit("KA-DA", quelle={}), "k2_antrag_quelle_fehlt")
        self.nein(self.mit("KA-DA", kennzeichnung={"stufe": GS, "vertretung": GS}), "k2_antrag_kennzeichnung_widerspruch")

    def test_s623_negativ_p1_zeile_mit_vertretung_ungleich_s0(self):
        self.assertEqual([c for c in ANTRAG_CODES if k2.ist_p1(c)], P1_IM_ANTRAG)
        for code in P1_IM_ANTRAG:
            for wert in ("S1", "S2", None, ""):
                with self.subTest(code=code, vertretung=wert):
                    self.nein(self.mit(code, vertretung=wert, kennzeichnung={"stufe": GS, "vertretung": GS}), "k2_p1_vertretung")
            with self.subTest(code=code, quelle="fehlt"):
                self.nein(self.mit(code, quelle={}), "k2_antrag_quelle_fehlt")

    def test_s623_antrag_mit_gekennzeichneten_luecken_wird_angenommen(self):
        antrag = self.antrag()
        luecken = sum(1 for z in antrag["zeilen"] for f in ("stufe", "vertretung") if z["kennzeichnung"].get(f) == GS)
        offen = sum(1 for z in antrag["zeilen"] for h in z["handlungen"] if h["codestand"] == "Code offen")
        self.assertEqual((luecken, offen), (2 * len(ANTRAG_CODES) - 3, sum(len(v) for v in HANDLUNGEN_S623.values())))
        self.ja(antrag)
        geladen = k2.zeilenantrag_laden()
        k2.fassung_pruefen(geladen["antrag"], geladen["fassung"], self.wirksam())
        with self.assertRaises(k2.K2Fehler) as m:  # die vorgeschlagene Fassung muss die Strukturprüfung für diese Zeilen nicht bestehen
            k2.struktur_pruefen(geladen["fassung"])
        self.assertEqual(m.exception.grund, "k2_ohne_stufe")

    def test_s623_antrag_nennt_code_offen_schutz_und_ganze_fassung(self):
        hinweise = self.antrag()["hinweise"]
        for hinweis in k2.HINWEISE:
            self.assertIn(hinweis, hinweise)
        text = " ".join(k2.HINWEISE)
        for teil in ("Zeile mit Code offen kann nicht wirksam gesetzt werden", "rote Rollentest aus S-710 ist der gewollte Schutz",
                     "freigegebene Fassung ist k2-handlungen.yaml als Ganzes", "niemand trägt von Hand nach",
                     "P1-Zeile hat vertretung S0, jeder andere Wert wird verweigert", "setzt allein der Gründer im Einspieltermin 0.18.7",
                     "im selben Termin mit diesem Antrag frei"):
            self.assertIn(teil, text)
        for hinweis in k2.HINWEISE:
            with self.subTest(hinweis=hinweis[:40]):
                antrag = self.antrag()
                antrag["hinweise"] = [h for h in antrag["hinweise"] if h != hinweis]
                self.nein(antrag, "k2_antrag_hinweis_fehlt")

    def test_s623_negativ_form_des_antrags(self):
        for aenderung, grund in (({"art": "zeilenvorschlag"}, "k2_antrag_struktur"), ({"klasse": "B"}, "k2_antrag_struktur"),
                                 ({"stand": "wirksam"}, "k2_antrag_nicht_als_vorschlag"), ({"fassung": k2.DATEI}, "k2_antrag_struktur"),
                                 ({"zeilen": None}, "k2_antrag_struktur"), ({"hinweise": None}, "k2_antrag_hinweis_fehlt")):
            with self.subTest(aenderung=aenderung):
                self.nein(dict(self.antrag(), **aenderung), grund)
        for felder, grund in (({"stand": ""}, "k2_antrag_nicht_als_vorschlag"), ({"herkunft": "S-999"}, "k2_antrag_struktur"),
                              ({"kennzeichnung": None}, "k2_antrag_struktur"), ({"zusatz": 1}, "k2_antrag_struktur")):
            with self.subTest(felder=felder):
                self.nein(self.mit("KA-Repos", **felder), grund)
        antrag = self.antrag()
        del self.zeile(antrag, "KA-Repos")["wortlaut"]
        self.nein(antrag, "k2_antrag_struktur")
        antrag = self.antrag()
        antrag["zeilen"].append(dict(self.zeile(antrag, "KA-Repos")))
        self.nein(antrag, "k2_antrag_struktur")
        self.nein(self.mit_handlung("KA-Repos", {"handlung": " ", "codestand": "Code offen", "weigerungscode": None}), "k2_antrag_handlung_leer")
        self.nein(self.mit_handlung("KA-Repos", {"handlung": "Merge", "codestand": "Code offen", "weigerungscode": None, "stufe": "L1"}),
                  "k2_antrag_struktur")

    def test_s623_vorgeschlagene_fassung_mit_sha256(self):
        geladen = k2.zeilenantrag_laden()
        roh = (k2.K2_ORDNER / k2.FASSUNG).read_bytes()
        self.assertEqual(geladen["fassung_sha256"], k2.sha256_bytes(roh))
        self.assertRegex(geladen["fassung_sha256"], r"^[0-9a-f]{64}$")
        self.assertNotEqual(geladen["fassung_sha256"], k2.soll_hash(), "die Fassung ist nicht die wirksame Datei")
        self.assertEqual(geladen["fassung"]["zeilen"], [{s: z[s] for s in k2.SPALTEN} for z in geladen["antrag"]["zeilen"]])
        wirksam = self.wirksam()
        for aendern in (lambda f: f["zeilen"][2].update(vertretung="S1"), lambda f: f["zeilen"].pop(), lambda f: f.update(p1_vertretung="S1"),
                        lambda f: f["zeilen"].append({"code": "x", "stufe": "L0", "vertretung": "S0"}), lambda f: f.update(art="antrag")):
            fassung = json.loads(roh.decode("utf-8"))
            aendern(fassung)
            with self.assertRaises(k2.K2Fehler) as m:
                k2.fassung_pruefen(geladen["antrag"], fassung, wirksam)
            self.assertEqual(m.exception.grund, "k2_fassung_abweichung")
        with tempfile.TemporaryDirectory() as t:
            for n in (k2.DATEI, k2.ZEILENANTRAG, k2.FASSUNG):
                shutil.copy(k2.K2_ORDNER / n, t)
            neu = json.dumps(json.loads(roh.decode("utf-8")), ensure_ascii=False).encode("utf-8")
            (Path(t) / k2.FASSUNG).write_bytes(neu)
            # Befund 1: Der Antrag trägt den sha256 der Fassung; eine geänderte Fassung braucht den mitgeänderten Wert (sonst k2_fassung_hash_abweichung)
            antrag_neu = dict(geladen["antrag"], **{k2.FASSUNG_SHA256: k2.sha256_bytes(neu)})
            (Path(t) / k2.ZEILENANTRAG).write_text(json.dumps(antrag_neu, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(k2.zeilenantrag_laden(t)["fassung_sha256"], k2.sha256_bytes(neu), "aus den Bytes nachgerechnet")
            self.assertNotEqual(k2.sha256_bytes(neu), geladen["fassung_sha256"])
            (Path(t) / k2.FASSUNG).write_text(json.dumps(dict(json.loads(neu), zeilen=[])), encoding="utf-8")
            with self.assertRaises(k2.K2Fehler) as m:
                k2.zeilenantrag_laden(t)
            self.assertEqual(m.exception.grund, "k2_fassung_abweichung")
            (Path(t) / k2.ZEILENANTRAG).unlink()
            with self.assertRaises(k2.K2Fehler) as m:
                k2.zeilenantrag_laden(t)
            self.assertEqual(m.exception.grund, "k2_antrag_unlesbar")

    def test_s623_wirksame_datei_und_k2_hash_unveraendert(self):
        vorher = {n: (k2.K2_ORDNER / n).read_bytes() for n in (k2.DATEI, k2.HASHDATEI, k2.ANTRAGSDATEI)}
        k2.zeilenantrag_laden()
        self.assertEqual({n: (k2.K2_ORDNER / n).read_bytes() for n in vorher}, vorher)
        self.assertEqual((k2.hash_rechnen(), k2.soll_hash()), (K2_HASH_VOR_S623, K2_HASH_VOR_S623))
        self.assertEqual(k2.pruefen()["zeilen"], [])
        with tempfile.TemporaryDirectory() as t:
            for n in (k2.DATEI, k2.HASHDATEI, k2.ANTRAGSDATEI):
                shutil.copy(k2.K2_ORDNER / n, t)
            ohne = k2.pruefen(t)
            for n in (k2.ZEILENANTRAG, k2.FASSUNG):
                shutil.copy(k2.K2_ORDNER / n, t)
            self.assertEqual(k2.pruefen(t), ohne, "Antrag und Fassung sind nicht wirksam")

    def test_s623_negativ_wirksame_datei_fehlende_oder_unzulaessige_werte(self):
        for zeile, grund in (({"code": "test.x", "vertretung": "S0"}, "k2_struktur"),
                             ({"code": "test.x", "stufe": None, "vertretung": "S0"}, "k2_ohne_stufe"),
                             ({"code": "test.x", "stufe": "L5", "vertretung": "S0"}, "k2_stufe_unbekannt"),
                             ({"code": "test.x", "stufe": "L1"}, "k2_struktur"),
                             ({"code": "test.x", "stufe": "L1", "vertretung": None}, "k2_ohne_vertretung"),
                             ({"code": "test.x", "stufe": "L1", "vertretung": ""}, "k2_ohne_vertretung"),
                             ({"code": "test.x", "stufe": "L1", "vertretung": "S3"}, "k2_struktur")):
            with self.subTest(zeile=zeile), tempfile.TemporaryDirectory() as t:
                tabelle_schreiben(t, [zeile])
                with self.assertRaises(k2.K2Fehler) as m:
                    k2.pruefen(t)
                self.assertEqual(m.exception.grund, grund)
        with tempfile.TemporaryDirectory() as t:
            tabelle_schreiben(t, [{"code": "test.x", "stufe": "L1", "vertretung": "S1"}])
            self.assertEqual(k2.pruefen(t)["zeilen"], [{"code": "test.x", "stufe": "L1", "vertretung": "S1"}])
        _, wirksam = k2.laden()
        with self.assertRaises(k2.K2Fehler) as m:
            k2.struktur_pruefen(dict(wirksam, zeilen=[{"code": "KA-Repos", "stufe": "L2", "vertretung": None}]))
        self.assertEqual(m.exception.grund, "k2_ohne_vertretung")


# Nachbesserung zu S-623, Befund 1: Der Antrag trägt den sha256 der vorgeschlagenen Fassung als festen Wert (k1: „mit ihrem sha256 … liegt vor“).
# Wert mit `shasum -a 256` an model/k2/klasse-a-antrag-fassung.json gerechnet; ändert sich die Fassung, wird er mitgeändert.
FASSUNG_SHA256_S623 = "0c93a4a04d55b9ac35a654a3ec994b2603190057fd859e9efde7c52843265060"


class S623Befund(unittest.TestCase):
    """Befund 1 der Prüfung zu S-623: Ohne festen Sollwert im Antrag bemerkt niemand eine geänderte Fassung."""

    def roh_antrag(self):
        return json.loads((k2.K2_ORDNER / k2.ZEILENANTRAG).read_text(encoding="utf-8"))

    def kopie(self, ordner):
        for n in (k2.DATEI, k2.ZEILENANTRAG, k2.FASSUNG):
            shutil.copy(k2.K2_ORDNER / n, ordner)

    def test_s623_befund_antrag_nennt_sha256_der_fassung(self):
        antrag = self.roh_antrag()
        self.assertIn("fassung_sha256", antrag, "der Antrag selbst nennt den Hashwert")
        self.assertEqual(antrag["fassung_sha256"], FASSUNG_SHA256_S623)
        self.assertEqual(antrag["fassung_sha256"], k2.sha256_bytes((k2.K2_ORDNER / k2.FASSUNG).read_bytes()), "Wert passt zu den Bytes der Fassung")
        self.assertNotEqual(antrag["fassung_sha256"], k2.soll_hash(), "ein Vorschlag, nicht der k2_hash")
        self.assertEqual(k2.zeilenantrag_laden()["fassung_sha256"], antrag["fassung_sha256"])

    def test_s623_befund_geaenderte_fassung_ohne_neuen_wert_wird_verweigert(self):
        with tempfile.TemporaryDirectory() as t:
            self.kopie(t)
            roh = (Path(t) / k2.FASSUNG).read_bytes()
            neu = json.dumps(json.loads(roh.decode("utf-8")), ensure_ascii=False).encode("utf-8")  # gleicher Inhalt, andere Bytes
            self.assertNotEqual(neu, roh)
            (Path(t) / k2.FASSUNG).write_bytes(neu)
            with self.assertRaises(k2.K2Fehler) as m:
                k2.zeilenantrag_laden(t)
            self.assertEqual(m.exception.grund, "k2_fassung_hash_abweichung")
            self.assertIn(k2.sha256_bytes(neu), str(m.exception))
            self.assertIn(FASSUNG_SHA256_S623, str(m.exception))

    def test_s623_befund_falscher_wert_im_antrag_wird_verweigert(self):
        for falsch in ("0" * 64, FASSUNG_SHA256_S623[:-1] + ("0" if FASSUNG_SHA256_S623[-1] != "0" else "1"), k2.soll_hash()):
            with self.subTest(wert=falsch), tempfile.TemporaryDirectory() as t:
                self.kopie(t)
                antrag = dict(self.roh_antrag(), fassung_sha256=falsch)
                (Path(t) / k2.ZEILENANTRAG).write_text(json.dumps(antrag, ensure_ascii=False), encoding="utf-8")
                with self.assertRaises(k2.K2Fehler) as m:
                    k2.zeilenantrag_laden(t)
                self.assertEqual(m.exception.grund, "k2_fassung_hash_abweichung")

    def test_s623_befund_antrag_ohne_gueltigen_wert_wird_verweigert(self):
        wirksam = k2.laden()[1]
        ohne = self.roh_antrag()
        del ohne["fassung_sha256"]
        faelle = [ohne] + [dict(self.roh_antrag(), fassung_sha256=w)
                           for w in (None, "", FASSUNG_SHA256_S623.upper(), FASSUNG_SHA256_S623[:63], FASSUNG_SHA256_S623 + "0",
                                     " " + FASSUNG_SHA256_S623, "sha256:" + FASSUNG_SHA256_S623, 0, [FASSUNG_SHA256_S623])]
        for antrag in faelle:
            with self.subTest(wert=antrag.get("fassung_sha256", "fehlt")):
                with self.assertRaises(k2.K2Fehler) as m:
                    k2.zeilenantrag_pruefen(antrag, wirksam)
                self.assertEqual(m.exception.grund, "k2_antrag_fassung_sha256_fehlt")
        self.assertIsNone(k2.zeilenantrag_pruefen(self.roh_antrag(), wirksam))

    def test_s623_befund_hinweis_nennt_den_festen_wert(self):
        text = " ".join(k2.HINWEISE)
        self.assertNotIn("nie gelesen", text)
        self.assertIn("fassung_sha256", text)
        self.assertIn("rechnet ihn aus den Bytes der Fassung nach und verweigert bei Abweichung", text)
        self.assertIn("Ändert sich die Fassung, wird der Wert mitgeändert", text)
        hinweise = self.roh_antrag()["hinweise"]
        self.assertFalse([h for h in hinweise if "nie gelesen" in h], "die Antragsdatei sagt nicht mehr, der Wert werde nie gelesen")
        self.assertTrue([h for h in hinweise if "fassung_sha256" in h])


if __name__ == "__main__":
    unittest.main()
