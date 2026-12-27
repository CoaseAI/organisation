"""S-710 (Variante B): k2-handlungen.yaml aus den Antragszeilen von S-623 und je wirksamer Zeile ein Rollentest test_rolle[<zeile>-<handlung>-planpruefer].

Die Rollentests sind über die wirksamen Zeilen von model/k2/klasse-a.json parametrisiert (Klasse `Rollentests`, beim Laden dieser Datei erzeugt). Ohne
wirksame Zeile gibt es keinen. Dieselben Rollentests laufen gegen Fixtures. Werte, Codes und Zeilenzahl stehen nicht im Testcode der Rollentests: Werte
kommen aus der geprüften klasse-a.json, Codes aus k2-handlungen.yaml. Fixtures tragen reine Testwerte (Präfix test).
"""
import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import k2

GS = "Gründer setzt"
STUFEN = ("L0", "L1", "L2", "L3", "L4")
VERTRETUNGEN = ("S0", "S1", "S2")


def k2_json(name):
    return json.loads((k2.K2_ORDNER / name).read_text(encoding="utf-8"))


def antrag():
    return k2_json(k2.ZEILENANTRAG)


def datei():
    return k2_json(k2.HANDLUNGEN)


def tabelle_schreiben(ordner, zeilen):
    """Fixture der wirksamen Datei mit passendem Hash und Antrag (wie in test_k2_klasse_a). Reine Testwerte."""
    daten = {"klasse": "A", "spalten": k2.SPALTEN, "stufe_werte": k2.STUFE_WERTE, "vertretung_werte": ["S0", "S1", "S2"],
             "p1_vertretung": "nie", "zeilen": zeilen}
    pfad = Path(ordner) / k2.DATEI
    pfad.write_text(json.dumps(daten), encoding="utf-8")
    neu = k2.sha256_bytes(pfad.read_bytes())
    (Path(ordner) / k2.HASHDATEI).write_text(neu + "\n", encoding="utf-8")
    (Path(ordner) / k2.ANTRAGSDATEI).write_text(json.dumps({"antraege": [{"hash": neu, "antrag": "F-test"}]}), encoding="utf-8")


def handlungen_schreiben(ordner, daten):
    (Path(ordner) / k2.HANDLUNGEN).write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")


def handlung(code, text, codestand="freigegeben"):
    if codestand == "Code offen":
        return {"handlung": text, "codestand": "Code offen", "weigerungscode": None}
    if codestand == "Vorschlag":
        return {"handlung": text, "codestand": "Vorschlag", "weigerungscode": f"test.{code}.{text}", "herkunft": "Zeilenvorschlag S-424"}
    return {"handlung": text, "codestand": "freigegeben", "weigerungscode": f"test.{code}.{text}", "freigabe": "A-9001"}


def eintrag(code, texte, stufe=None, vertretung=None, codestand="freigegeben"):
    """Zeile der Handlungsdatei; `texte` None heißt keine eigene Handlung."""
    return {"code": code, "stufe": stufe, "vertretung": vertretung, "kennzeichnung": {}, "keine_eigene_handlung": texte is None,
            "handlungen": [] if texte is None else [handlung(code, t, codestand) for t in texte]}


def fassung(zeilen):
    """Fixture einer vom Gründer freigegebenen Fassung (Testwerte)."""
    return {"klasse": "A", "art": "k2-handlungen", "stand": "freigegeben", "zeilen": zeilen}


class Rollentests(unittest.TestCase):
    """k1 c: test_rolle[<zeile>-<handlung>-planpruefer] je Handlung jeder wirksamen Zeile von model/k2/klasse-a.json, erzeugt beim Laden dieser Datei."""

    def _laufen(self, test):
        try:
            test()
        except k2.K2Fehler as fehler:
            self.fail(str(fehler))


def parametrisieren(klasse, tests):
    for name, test in tests:
        setattr(klasse, name, lambda self, _test=test: self._laufen(_test))
    return [name for name, _ in tests]


def fixture_klasse():
    return type("RollentestsFixture", (unittest.TestCase,), {"_laufen": Rollentests._laufen})


def ausfuehren(klasse):
    ergebnis = unittest.TestResult()
    unittest.TestLoader().loadTestsFromTestCase(klasse).run(ergebnis)
    return ergebnis


try:
    IM_PRODUKT, FEHLER_IM_PRODUKT = parametrisieren(Rollentests, k2.rollentests_aus_ordner()), None
except Exception as fehler:  # z. B. am alten Stand ohne k2.rollentests_aus_ordner: test_s710_c_rollentests_parametrisiert zeigt es
    IM_PRODUKT, FEHLER_IM_PRODUKT = [], fehler


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ordner = Path(tmp.name)

    def nein(self, grund, funktion, *args, **kwargs):
        with self.assertRaises(k2.K2Fehler) as m:
            funktion(*args, **kwargs)
        self.assertEqual(m.exception.grund, grund, str(m.exception))
        return str(m.exception)

    def struktur_nein(self, grund, zeile):
        return self.nein(grund, k2.handlungen_struktur_pruefen, fassung([zeile]))

    def im_antragsstand(self):
        for n in (k2.DATEI, k2.HASHDATEI, k2.ANTRAGSDATEI, k2.ZEILENANTRAG, k2.HANDLUNGEN):
            shutil.copy(k2.K2_ORDNER / n, self.ordner)

    def freigegebene_fassung_zum_antrag(self):
        """Wirksame Zeilen zu jeder Antragszeile und eine freigegebene Fassung, deren Codes und Werte vom Antrag abweichen (Testwerte)."""
        zeilen, eintraege = [], []
        for z in antrag()["zeilen"]:
            p1 = k2.ist_p1(z["code"])
            zeilen.append({"code": z["code"], "stufe": "L2", "vertretung": "S0" if p1 else "S1"})
            texte = None if z["keine_eigene_handlung"] else [h["handlung"] for h in z["handlungen"]]
            eintraege.append(eintrag(z["code"], texte, stufe="L3", vertretung="S0" if p1 else "S2"))
        return zeilen, fassung(eintraege)


class S710A(Fixture):
    """k1 a: Datei im Produkt, gleich dem Antrag, solange keine Zeile wirksam ist; danach führt die freigegebene Fassung jede wirksame Zeile."""

    def test_s710_a_datei_liegt_im_produkt_und_entspricht_dem_antrag(self):
        self.assertTrue((k2.K2_ORDNER / k2.HANDLUNGEN).is_file())
        self.assertNotEqual(k2.HANDLUNGEN, k2.DATEI)
        ergebnis = k2.handlungen_pruefen()
        self.assertEqual(ergebnis["stand"], "wirksam" if k2.laden()[1]["zeilen"] else "antrag")

    def test_s710_a_gleiche_zeilen_handlungen_und_felder_wie_der_antrag(self):
        d, a = datei(), antrag()
        codes = [z["code"] for z in d["zeilen"]]
        wirksame = [z["code"] for z in k2.laden()[1]["zeilen"]]
        if wirksame:  # danach ist die vom Gründer freigegebene Fassung die Datei: nur jede wirksame Zeile steht darin
            self.assertEqual([c for c in wirksame if c not in codes], [])
            return
        self.assertEqual(sorted(codes), sorted(z["code"] for z in a["zeilen"]))
        self.assertEqual(len(set(codes)), len(codes))
        ist = {z["code"]: z for z in d["zeilen"]}
        for z in a["zeilen"]:
            with self.subTest(zeile=z["code"]):
                e = ist[z["code"]]
                self.assertEqual((e["stufe"], e["vertretung"], e["keine_eigene_handlung"]), (z["stufe"], z["vertretung"], z["keine_eigene_handlung"]))
                felder = ("weigerungscode", "codestand", "herkunft")
                self.assertEqual({h["handlung"]: tuple(h.get(f) for f in felder) for h in e["handlungen"]},
                                 {h["handlung"]: tuple(h.get(f) for f in felder) for h in z["handlungen"]})
                self.assertEqual(e["kennzeichnung"], z["kennzeichnung"])

    def test_s710_a_feld_mit_gruender_setzt_ist_leer(self):
        for z in datei()["zeilen"]:
            for feld, kenn in z["kennzeichnung"].items():
                with self.subTest(zeile=z["code"], feld=feld):
                    self.assertEqual(kenn, GS)
                    self.assertIsNone(z[feld])
        for feld, wert in (("stufe", "L1"), ("vertretung", "S1")):
            with self.subTest(negativ=feld):
                z = dict(eintrag("test.gs", ["Handlung"], codestand="Code offen"), kennzeichnung={feld: GS}, **{feld: wert})
                self.struktur_nein("k2_handlungen_gruender_setzt_nicht_leer", z)

    def test_s710_a_ohne_wirksame_zeile_wird_mit_dem_antrag_verglichen(self):
        self.im_antragsstand()
        self.assertEqual(k2.handlungen_pruefen(self.ordner)["stand"], "antrag")
        d = datei()
        mit = next(z for z in d["zeilen"] if z["handlungen"])
        mit["handlungen"][0] = handlung(mit["code"], mit["handlungen"][0]["handlung"], "Vorschlag")
        handlungen_schreiben(self.ordner, d)
        self.nein("k2_handlungen_abweichung", k2.handlungen_pruefen, self.ordner)

    def test_s710_a_negativ_zeile_zu_viel(self):
        d = datei()
        d["zeilen"].append(eintrag("test.zusatz", ["Handlung"], codestand="Code offen"))
        self.assertIn("test.zusatz", self.nein("k2_handlungen_zeile_zu_viel", k2.handlungen_abgleichen, d, antrag()))

    def test_s710_a_negativ_zeile_zu_wenig(self):
        for i, z in enumerate(datei()["zeilen"]):
            with self.subTest(zeile=z["code"]):
                d = datei()
                del d["zeilen"][i]
                self.assertIn(z["code"], self.nein("k2_handlungen_zeile_fehlt", k2.handlungen_abgleichen, d, antrag()))

    def test_s710_a_negativ_abweichung_stufe_und_vertretung(self):
        a = antrag()
        z = next(z for z in a["zeilen"] if not k2.ist_p1(z["code"]))
        for feld, werte in (("stufe", STUFEN), ("vertretung", VERTRETUNGEN)):
            with self.subTest(feld=feld):
                d = datei()
                e = next(e for e in d["zeilen"] if e["code"] == z["code"])
                e[feld] = next(w for w in werte if w != z[feld])
                e["kennzeichnung"].pop(feld, None)
                self.assertIn(feld, self.nein("k2_handlungen_abweichung", k2.handlungen_abgleichen, d, a))

    def test_s710_a_negativ_abweichung_code_codestand_herkunft(self):
        a, d = antrag(), datei()
        z = next(z for z in a["zeilen"] if z["handlungen"])
        e = next(e for e in d["zeilen"] if e["code"] == z["code"])
        text = z["handlungen"][0]["handlung"]
        z["handlungen"][0] = handlung(z["code"], text, "Vorschlag")
        e["handlungen"][0] = handlung(z["code"], text, "Vorschlag")
        k2.handlungen_abgleichen(d, a)  # gleicher Code, Codestand und gleiche Herkunft
        for feld, wert in (("weigerungscode", "test.anderer-code"), ("herkunft", "Zeilenvorschlag S-438"), ("codestand", "Code offen")):
            with self.subTest(feld=feld):
                d2 = copy.deepcopy(d)
                h = next(e for e in d2["zeilen"] if e["code"] == z["code"])["handlungen"][0]
                if wert == "Code offen":
                    h.clear()
                    h.update(handlung(z["code"], text, "Code offen"))
                else:
                    h[feld] = wert
                self.assertIn(feld, self.nein("k2_handlungen_abweichung", k2.handlungen_abgleichen, d2, a))

    def test_s710_a_negativ_handlung_zu_viel_oder_zu_wenig(self):
        a = antrag()
        z = next(z for z in a["zeilen"] if z["handlungen"])
        d = datei()
        next(e for e in d["zeilen"] if e["code"] == z["code"])["handlungen"].append(handlung(z["code"], "test.zusatz", "Code offen"))
        self.nein("k2_handlungen_abweichung", k2.handlungen_abgleichen, d, a)
        d = datei()
        next(e for e in d["zeilen"] if e["code"] == z["code"])["handlungen"].pop(0)
        if not next(e for e in d["zeilen"] if e["code"] == z["code"])["handlungen"]:
            self.nein("k2_handlungen_handlung_fehlt", k2.handlungen_abgleichen, d, a)
        else:
            self.nein("k2_handlungen_abweichung", k2.handlungen_abgleichen, d, a)

    def test_s710_a_keine_feste_zeilenzahl(self):
        a, d = antrag(), datei()
        zusatz = eintrag("test.zusatz", ["Handlung"], codestand="Code offen")
        a["zeilen"].append(copy.deepcopy(zusatz))
        d["zeilen"].append(zusatz)
        k2.handlungen_abgleichen(d, a)
        a["zeilen"], d["zeilen"] = a["zeilen"][1:], d["zeilen"][1:]
        k2.handlungen_abgleichen(d, a)
        a["zeilen"], d["zeilen"] = [], []
        k2.handlungen_abgleichen(d, a)

    def test_s710_a_freigegebene_fassung_mit_anderen_codes_und_werten_ist_gruen(self):
        zeilen, fass = self.freigegebene_fassung_zum_antrag()
        tabelle_schreiben(self.ordner, zeilen)
        handlungen_schreiben(self.ordner, fass)
        self.assertEqual(k2.handlungen_pruefen(self.ordner)["stand"], "wirksam")
        tests = k2.rollentests_aus_ordner(self.ordner)
        self.assertEqual({n for n, _ in tests}, {n for n, _ in k2.rollentests(zeilen, fass)})
        for name, test in tests:
            with self.subTest(name):
                test()
        self.nein("k2_handlungen_abweichung", k2.handlungen_abgleichen, fass, antrag())  # sie weicht vom Antrag ab und ist trotzdem grün

    def test_s710_a_negativ_wirksame_zeile_fehlt_in_der_datei(self):
        zeilen, fass = self.freigegebene_fassung_zum_antrag()
        tabelle_schreiben(self.ordner, zeilen)
        for i in (0, len(fass["zeilen"]) - 1):
            with self.subTest(fehlt=fass["zeilen"][i]["code"]):
                code = fass["zeilen"][i]["code"]
                handlungen_schreiben(self.ordner, dict(fass, zeilen=fass["zeilen"][:i] + fass["zeilen"][i + 1:]))
                self.assertIn(code, self.nein("k2_handlungen_zeile_fehlt", k2.handlungen_pruefen, self.ordner))
                rot = [(n, t) for n, t in k2.rollentests_aus_ordner(self.ordner) if n == k2.testname(code, k2.FEHLT_ZUSATZ)]
                self.assertEqual(len(rot), 1)
                self.assertIn(code, self.nein("k2_handlungen_zeile_fehlt", rot[0][1]))

    def test_s710_a_negativ_datei_fehlt_oder_unlesbar(self):
        tabelle_schreiben(self.ordner, [])
        shutil.copy(k2.K2_ORDNER / k2.ZEILENANTRAG, self.ordner)
        self.nein("k2_handlungen_fehlt", k2.handlungen_pruefen, self.ordner)
        tabelle_schreiben(self.ordner, [{"code": "test.zeile", "stufe": "L1", "vertretung": "S1"}])
        self.nein("k2_handlungen_fehlt", k2.handlungen_pruefen, self.ordner)
        tests = k2.rollentests_aus_ordner(self.ordner)
        self.assertEqual([n for n, _ in tests], [k2.testname("test.zeile", k2.UNGUELTIG_ZUSATZ)])
        self.nein("k2_handlungen_fehlt", tests[0][1])
        (self.ordner / k2.HANDLUNGEN).write_text("klasse: A\nzeilen: [\n", encoding="utf-8")
        self.nein("k2_handlungen_unlesbar", k2.handlungen_pruefen, self.ordner)
        self.nein("k2_handlungen_unlesbar", k2.rollentests_aus_ordner(self.ordner)[0][1])


class S710B(Fixture):
    """k1 b: genau ein Codestand je Handlung, Codes nur aus dem Antrag oder aus der Freigabe, kein Sammelcode, Zeilen ohne eigene Handlung gekennzeichnet."""

    def test_s710_b_codes_nur_aus_dem_antrag_kein_freigegeben_im_produkt(self):
        ergebnis = k2.handlungen_pruefen()
        alle = [(z["code"], h["handlung"]) for z in ergebnis["handlungen"]["zeilen"] for h in z["handlungen"]]
        if not k2.laden()[1]["zeilen"]:
            self.assertEqual(sorted(ergebnis["code_offen"] + ergebnis["vorschlag"]), sorted(alle), "die Story setzt keinen Codestand freigegeben")
        for z in ergebnis["handlungen"]["zeilen"]:
            for h in z["handlungen"]:
                with self.subTest(zeile=z["code"], handlung=h["handlung"]):
                    self.assertIn(h["codestand"], ("Code offen", "Vorschlag", "freigegeben"))

    def test_s710_b_negativ_code_ohne_herkunft_oder_freigabe(self):
        for stand in ("Vorschlag", "freigegeben"):
            with self.subTest(codestand=stand):
                h = {"handlung": "Handlung", "codestand": stand, "weigerungscode": "test.code"}
                self.struktur_nein("k2_handlungen_code_ohne_herkunft", dict(eintrag("test.z", []), handlungen=[h]))

    def test_s710_b_negativ_leerer_code_ohne_code_offen(self):
        for h in ({"handlung": "Handlung", "weigerungscode": None}, {"handlung": "Handlung", "codestand": "", "weigerungscode": None},
                  {"handlung": "Handlung", "codestand": None}, {"handlung": "Handlung", "codestand": "Vorschlag", "weigerungscode": None,
                                                               "herkunft": "Zeilenvorschlag S-424"},
                  {"handlung": "Handlung", "codestand": "freigegeben", "weigerungscode": " ", "freigabe": "A-9001"},
                  {"handlung": "Handlung", "codestand": "Vorschlag", "weigerungscode": "", "herkunft": "Zeilenvorschlag S-424"}):
            with self.subTest(handlung=h):
                self.struktur_nein("k2_handlungen_code_leer_ohne_code_offen", dict(eintrag("test.z", []), handlungen=[h]))

    def test_s710_b_negativ_freigegeben_ohne_freigabe(self):
        for freigabe in (None, "", "ja", "KA-125", "A-0", " A-1", "A-1 "):
            with self.subTest(freigabe=freigabe):
                h = {"handlung": "Handlung", "codestand": "freigegeben", "weigerungscode": "test.code", "herkunft": "Zeilenvorschlag S-424"}
                if freigabe is not None:
                    h["freigabe"] = freigabe
                self.struktur_nein("k2_handlungen_freigegeben_ohne_freigabe", dict(eintrag("test.z", []), handlungen=[h]))

    def test_s710_b_negativ_code_offen_mit_code(self):
        for mehr in ({"weigerungscode": "test.code"}, {"herkunft": "Zeilenvorschlag S-424"}, {"freigabe": "A-9001"},
                     {"kennzeichnung": k2.Z36_KENNZEICHNUNG}):
            with self.subTest(mehr=mehr):
                h = {"handlung": "Handlung", "codestand": "Code offen", "weigerungscode": None, **mehr}
                self.struktur_nein("k2_handlungen_code_offen_mit_code", dict(eintrag("test.z", []), handlungen=[h]))

    def test_s710_b_negativ_codestand_unbekannt_oder_widerspruechlich(self):
        for stand in ("wirksam", "Freigegeben", "vorschlag"):
            with self.subTest(codestand=stand):
                h = {"handlung": "Handlung", "codestand": stand, "weigerungscode": "test.code", "herkunft": "Zeilenvorschlag S-424"}
                self.struktur_nein("k2_handlungen_codestand_unbekannt", dict(eintrag("test.z", []), handlungen=[h]))
        h = dict(handlung("test.z", "Handlung", "Vorschlag"), freigabe="A-9001")
        self.struktur_nein("k2_handlungen_codestand_widerspruch", dict(eintrag("test.z", []), handlungen=[h]))

    def test_s710_b_kein_wirksamer_code_aus_dem_entwurf_vom_22_11(self):
        z36 = f"{k2.Z36_ENTWURF}, Z. 270"
        for h in ({"handlung": "Handlung", "codestand": "freigegeben", "weigerungscode": "test.code", "freigabe": "A-9001", "herkunft": z36},
                  {"handlung": "Handlung", "codestand": "freigegeben", "weigerungscode": "test.code", "freigabe": "A-9001", "herkunft": "Z-36"},
                  {"handlung": "Handlung", "codestand": "freigegeben", "weigerungscode": "test.code", "freigabe": "A-9001",
                   "kennzeichnung": k2.Z36_KENNZEICHNUNG}):
            with self.subTest(handlung=h):
                self.struktur_nein("k2_handlungen_z36_wirksam", dict(eintrag("test.z", []), handlungen=[h]))
        vorschlag = {"handlung": "Handlung", "codestand": "Vorschlag", "weigerungscode": "test.code", "herkunft": z36}
        self.struktur_nein("k2_antrag_z36_ohne_kennzeichnung", dict(eintrag("test.z", []), handlungen=[vorschlag]))
        k2.handlungen_struktur_pruefen(fassung([dict(eintrag("test.z", []), handlungen=[dict(vorschlag, kennzeichnung=k2.Z36_KENNZEICHNUNG)])]))
        self.struktur_nein("k2_antrag_herkunft_unbekannt", dict(eintrag("test.z", []), handlungen=[dict(vorschlag, herkunft="geschätzt")]))

    def test_s710_b_code_offen_vorschlag_und_freigegeben_werden_angenommen(self):
        k2.handlungen_struktur_pruefen(fassung([eintrag("test.offen", ["Handlung"], codestand="Code offen"),
                                                eintrag("test.vorschlag", ["Handlung"], codestand="Vorschlag"),
                                                eintrag("test.frei", ["Handlung"]),
                                                dict(eintrag("test.frei-ohne-herkunft", ["Handlung"]))]))

    def test_s710_b_je_handlung_einzeln_ohne_sammelcode(self):
        for z in datei()["zeilen"]:
            with self.subTest(zeile=z["code"]):
                self.assertNotIn("weigerungscode", z)
                self.assertNotIn("codestand", z)
        for feld in ("weigerungscode", "codestand"):
            with self.subTest(sammel=feld):
                self.struktur_nein("k2_handlungen_sammelcode", dict(eintrag("test.z", ["Handlung"]), **{feld: "test.code"}))
        z = eintrag("test.z", ["Handlung"])
        z["handlungen"].append(dict(z["handlungen"][0]))
        self.struktur_nein("k2_handlungen_struktur", z)

    def test_s710_b_zeile_mit_mehreren_handlungen_je_ein_test(self):
        texte = ["Handlung eins", "Handlung zwei", "Handlung drei"]
        zeile = {"code": "test.mehr", "stufe": "L1", "vertretung": "S1"}
        tests = k2.rollentests([zeile], fassung([eintrag("test.mehr", texte)]))
        self.assertEqual([n for n, _ in tests], [k2.testname("test.mehr", t) for t in texte])
        self.assertEqual([t() for _, t in tests], [f"test.test.mehr.{t}" for t in texte], "jede Handlung mit ihrem eigenen Code")

    def test_s710_b_zeile_ohne_eigene_handlung_ist_gekennzeichnet(self):
        ohne = [z["code"] for z in antrag()["zeilen"] if z["keine_eigene_handlung"]]
        for z in datei()["zeilen"]:
            if z["code"] in ohne:
                with self.subTest(zeile=z["code"]):
                    self.assertEqual((z["keine_eigene_handlung"], z["handlungen"]), (True, []))
                    self.assertFalse(set(k2.VERB_FELDER) & set(z))
                    k2.rollentest_ohne_handlung({"code": z["code"]}, z)

    def test_s710_b_negativ_rollentest_ohne_handlung(self):
        zeile = {"code": "test.ohne", "stufe": "L1", "vertretung": "S1"}
        e = eintrag("test.ohne", None)
        k2.rollentest_ohne_handlung(zeile, e)
        self.nein("k2_rollentest_nicht_gekennzeichnet", k2.rollentest_ohne_handlung, zeile, dict(e, keine_eigene_handlung=False))
        self.nein("k2_rollentest_nicht_gekennzeichnet", k2.rollentest_ohne_handlung, zeile, dict(e, code="test.andere"))
        for mehr in ({"verb": "test.verb"}, {"verben": ["test.verb"]}, {"weigerungscode": "test.code"}, {"codestand": "Code offen"},
                     {"handlungen": [handlung("test.ohne", "Handlung")]}):
            with self.subTest(mehr=mehr):
                self.assertIn("test.ohne", self.nein("k2_rollentest_verb_auf_zeile", k2.rollentest_ohne_handlung, zeile, dict(e, **mehr)))

    def test_s710_b_negativ_verb_auf_zeile_ohne_handlung_in_der_datei(self):
        for mehr in ({"verb": "test.verb"}, {"codestand": "Code offen"}, {"weigerungscode": "test.code"}):
            with self.subTest(mehr=mehr):
                self.struktur_nein("k2_handlungen_verb_auf_zeile_ohne_handlung", dict(eintrag("test.ohne", None), **mehr))

    def test_s710_b_negativ_handlung_und_zugleich_keine_eigene(self):
        self.struktur_nein("k2_handlungen_handlung_widerspruch", dict(eintrag("test.z", ["Handlung"]), keine_eigene_handlung=True))

    def test_s710_b_negativ_weder_handlung_noch_kennzeichnung(self):
        self.struktur_nein("k2_handlungen_handlung_fehlt", eintrag("test.z", []))


class S710C(Fixture):
    """k1 c: Rollentests über alle wirksamen Zeilen parametrisiert; leeres Feld verweigert; wirksam nur mit Codestand freigegeben."""

    def test_s710_c_rollentests_parametrisiert(self):
        self.assertIsNone(FEHLER_IM_PRODUKT)
        self.assertEqual(IM_PRODUKT, [n for n, _ in k2.rollentests_aus_ordner()])
        self.assertEqual(len(set(IM_PRODUKT)), len(IM_PRODUKT))
        for name in IM_PRODUKT:
            self.assertTrue(callable(getattr(Rollentests, name)))
        for z in k2.laden()[1]["zeilen"]:
            with self.subTest(zeile=z["code"]):
                self.assertTrue(any(n.startswith(f"test_rolle[{z['code']}-") for n in IM_PRODUKT), "jede wirksame Zeile hat mindestens einen")
        zeilen = [{"code": "test.eins", "stufe": "L0", "vertretung": "S0"}, {"code": "test.zwei", "stufe": "L4", "vertretung": "S2"},
                  {"code": "test.drei", "stufe": "L2", "vertretung": "S1"}]
        tabelle_schreiben(self.ordner, zeilen)
        handlungen_schreiben(self.ordner, fassung([eintrag("test.eins", ["a", "b"]), eintrag("test.zwei", None)]))
        namen = [n for n, _ in k2.rollentests_aus_ordner(self.ordner)]
        self.assertEqual(namen, [k2.testname("test.eins", "a"), k2.testname("test.eins", "b"), k2.testname("test.zwei", k2.OHNE_HANDLUNG_ZUSATZ),
                                 k2.testname("test.drei", k2.FEHLT_ZUSATZ)])

    def test_s710_c_testname(self):
        self.assertEqual(k2.testname("test.zeile", "test.handlung"), "test_rolle[test.zeile-test.handlung-planpruefer]")
        self.assertEqual(k2.ROLLE, "planpruefer")
        self.assertEqual(k2.testname("test.zeile", k2.OHNE_HANDLUNG_ZUSATZ), "test_rolle[test.zeile-keine-eigene-handlung-planpruefer]")

    def test_s710_c_leeres_feld_gilt_als_verweigert(self):
        h = handlung("test.leer", "Handlung")
        for zeile, grund in (({"code": "test.leer", "stufe": None, "vertretung": "S1"}, "k2_ohne_stufe"),
                             ({"code": "test.leer", "stufe": "", "vertretung": "S1"}, "k2_ohne_stufe"),
                             ({"code": "test.leer", "stufe": "L1", "vertretung": None}, "k2_ohne_vertretung"),
                             ({"code": "test.leer", "stufe": "L1", "vertretung": ""}, "k2_ohne_vertretung"),
                             ({"code": "test.leer", "stufe": None, "vertretung": None}, "k2_ohne_stufe")):
            with self.subTest(zeile=zeile):
                self.assertEqual(k2.rolle_entscheiden(zeile, h, k2.ROLLE), (k2.VERWEIGERT, grund))
                for wirksam in (False, True):
                    self.assertEqual(k2.rollentest_handlung(zeile, h, wirksam=wirksam), grund)

    def test_s710_c_code_offen_und_vorschlag_vorher_zulaessig_danach_verweigert(self):
        zeile = {"code": "test.zeile", "stufe": "L1", "vertretung": "S1"}
        for stand in ("Code offen", "Vorschlag"):
            with self.subTest(codestand=stand):
                h = handlung("test.zeile", "test.handlung", stand)
                k2.rollentest_handlung(zeile, h, wirksam=False)
                text = self.nein("k2_rollentest_code_nicht_freigegeben", k2.rollentest_handlung, zeile, h, wirksam=True)
                self.assertIn("test.zeile", text)
                self.assertIn("test.handlung", text)
                tabelle_schreiben(self.ordner, [zeile])
                handlungen_schreiben(self.ordner, fassung([eintrag("test.zeile", ["test.handlung"], codestand=stand)]))
                klasse = fixture_klasse()
                parametrisieren(klasse, k2.rollentests_aus_ordner(self.ordner))
                ergebnis = ausfuehren(klasse)
                self.assertEqual((ergebnis.testsRun, len(ergebnis.failures), ergebnis.errors), (1, 1, []))
                self.assertIn(k2.testname("test.zeile", "test.handlung"), str(ergebnis.failures[0][0]))
                self.assertIn("k2_rollentest_code_nicht_freigegeben", ergebnis.failures[0][1])

    def test_s710_c_freigegeben_danach_gruen(self):
        zeile = {"code": "test.zeile", "stufe": "L1", "vertretung": "S1"}
        h = handlung("test.zeile", "test.handlung")
        self.assertEqual(k2.rollentest_handlung(zeile, h, wirksam=True), h["weigerungscode"])
        tabelle_schreiben(self.ordner, [zeile])
        handlungen_schreiben(self.ordner, fassung([eintrag("test.zeile", ["test.handlung"])]))
        klasse = fixture_klasse()
        parametrisieren(klasse, k2.rollentests_aus_ordner(self.ordner))
        ergebnis = ausfuehren(klasse)
        self.assertEqual((ergebnis.testsRun, ergebnis.failures, ergebnis.errors), (1, [], []))

    def test_s710_c_vorher_setzt_kein_test_einen_code_voraus(self):
        zeile = {"code": "test.zeile", "stufe": "L2", "vertretung": "S2"}

        def anderer_code(z, h, rolle):
            return k2.VERWEIGERT, "test.irgendein-code"
        for stand in ("Code offen", "Vorschlag"):
            with self.subTest(codestand=stand):
                k2.rollentest_handlung(zeile, handlung("test.zeile", "test.handlung", stand), wirksam=False, entscheiden=anderer_code)

    def test_s710_c_negativ_wirksam_mit_abweichendem_code(self):
        zeile = {"code": "test.zeile", "stufe": "L2", "vertretung": "S2"}

        def anderer_code(z, h, rolle):
            return k2.VERWEIGERT, "test.anderer-code"
        self.nein("k2_rollentest_code_abweichung", k2.rollentest_handlung, zeile, handlung("test.zeile", "test.handlung"), entscheiden=anderer_code)

    def test_s710_c_negativ_rolle_unbekannt(self):
        self.nein("k2_rolle_unbekannt", k2.rollentests, [], fassung([]), "stab")
        self.nein("k2_rolle_unbekannt", k2.rolle_entscheiden, {"code": "test.z", "stufe": "L1", "vertretung": "S1"}, {}, "stab")


class S710D(Fixture):
    """k1 d: dieselben Rollentests gegen Fixtures."""

    def gruen(self, erwartet=None):
        klasse = fixture_klasse()
        namen = parametrisieren(klasse, k2.rollentests_aus_ordner(self.ordner))
        ergebnis = ausfuehren(klasse)
        self.assertEqual((ergebnis.testsRun, ergebnis.failures, ergebnis.errors, ergebnis.skipped), (len(namen), [], [], []))
        if erwartet is not None:
            self.assertEqual(namen, erwartet)
        return namen

    def test_s710_d_leere_tabelle(self):
        tabelle_schreiben(self.ordner, [])
        self.assertEqual(k2.rollentests_aus_ordner(self.ordner), [])
        handlungen_schreiben(self.ordner, fassung([eintrag("test.zeile", ["Handlung"])]))
        self.assertEqual(self.gruen(), [])

    def test_s710_d_jede_stufe_und_jede_vertretung(self):
        zeilen = [{"code": f"test.{s}.{v}", "stufe": s, "vertretung": v} for s in STUFEN for v in VERTRETUNGEN]
        tabelle_schreiben(self.ordner, zeilen)
        handlungen_schreiben(self.ordner, fassung([eintrag(z["code"], ["Handlung"]) for z in zeilen]))
        self.assertEqual(self.gruen(), [k2.testname(z["code"], "Handlung") for z in zeilen])
        for z in zeilen:
            self.assertEqual(k2.rollentest(z, self.ordner / k2.HANDLUNGEN), [k2.testname(z["code"], "Handlung")])

    def test_s710_d_p1_zeile_mit_s0(self):
        code = "k2-Z" + k2.P1_ZEILEN[0]
        self.assertTrue(k2.ist_p1(code))
        tabelle_schreiben(self.ordner, [{"code": code, "stufe": "L1", "vertretung": "S0"}])
        handlungen_schreiben(self.ordner, fassung([eintrag(code, ["Handlung"], stufe="L1", vertretung="S0")]))
        self.gruen([k2.testname(code, "Handlung")])
        self.assertEqual(k2.rolle_entscheiden({"code": code, "stufe": "L1", "vertretung": "S1"}, {}, k2.ROLLE), (k2.VERWEIGERT, "k2_p1_vertretung"))
        tabelle_schreiben(self.ordner, [{"code": code, "stufe": "L1", "vertretung": "S1"}])
        self.nein("k2_p1_vertretung", k2.rollentests_aus_ordner, self.ordner)

    def test_s710_d_leere_stufe_und_leere_vertretung_verweigert(self):
        for zeile, grund in (({"code": "test.leer", "stufe": None, "vertretung": "S1"}, "k2_ohne_stufe"),
                             ({"code": "test.leer", "stufe": "L1", "vertretung": None}, "k2_ohne_vertretung")):
            with self.subTest(grund=grund):
                tabelle_schreiben(self.ordner, [zeile])
                handlungen_schreiben(self.ordner, fassung([eintrag("test.leer", ["Handlung"])]))
                self.nein(grund, k2.rollentests_aus_ordner, self.ordner)  # die Tabelle selbst wird verweigert
                tests = k2.rollentests([zeile], k2.handlungen_laden(self.ordner))
                self.assertEqual([t() for _, t in tests], [grund])  # der Rollentest belegt: verweigert

    def test_s710_d_wertewechsel_derselben_zeile_bleibt_gruen(self):
        handlungen_schreiben(self.ordner, fassung([eintrag("test.wechsel", ["Handlung eins", "Handlung zwei"])]))
        vorher = (self.ordner / k2.HANDLUNGEN).read_bytes()
        namen = []
        for stufe, vertretung in (("L1", "S1"), ("L4", "S2"), ("L0", "S0")):
            with self.subTest(stufe=stufe, vertretung=vertretung):
                tabelle_schreiben(self.ordner, [{"code": "test.wechsel", "stufe": stufe, "vertretung": vertretung}])
                namen.append(self.gruen())
        self.assertEqual((self.ordner / k2.HANDLUNGEN).read_bytes(), vorher)
        self.assertEqual(namen[0], namen[1])
        self.assertEqual(namen[1], namen[2])

    def test_s710_d_zeile_mit_zwei_handlungen_ein_roter_handlungstest(self):
        zeile = {"code": "test.zwei", "stufe": "L2", "vertretung": "S1"}
        tabelle_schreiben(self.ordner, [zeile])
        e = eintrag("test.zwei", ["Handlung gruen"])
        e["handlungen"].append(handlung("test.zwei", "Handlung rot", "Vorschlag"))
        handlungen_schreiben(self.ordner, fassung([e]))
        klasse = fixture_klasse()
        parametrisieren(klasse, k2.rollentests_aus_ordner(self.ordner))
        ergebnis = ausfuehren(klasse)
        self.assertEqual((ergebnis.testsRun, len(ergebnis.failures), ergebnis.errors), (2, 1, []))
        self.assertIn(k2.testname("test.zwei", "Handlung rot"), str(ergebnis.failures[0][0]))
        text = self.nein("k2_rollentest_rot", k2.rollentest, zeile, self.ordner / k2.HANDLUNGEN)
        self.assertIn(k2.testname("test.zwei", "Handlung rot"), text)
        self.assertNotIn(k2.testname("test.zwei", "Handlung gruen"), text)

    def test_s710_d_zeile_ohne_eigene_handlung(self):
        zeile = {"code": "test.ohne", "stufe": "L3", "vertretung": "S2"}
        tabelle_schreiben(self.ordner, [zeile])
        handlungen_schreiben(self.ordner, fassung([eintrag("test.ohne", None)]))
        self.gruen([k2.testname("test.ohne", k2.OHNE_HANDLUNG_ZUSATZ)])
        self.assertEqual(k2.rollentest(zeile, self.ordner / k2.HANDLUNGEN), [k2.testname("test.ohne", k2.OHNE_HANDLUNG_ZUSATZ)])

    def test_s710_d_negativ_fixture_mit_leerem_feld_als_erlaubt(self):
        def leer_erlaubt(zeile, h, rolle):
            if any(zeile.get(f) in (None, "") for f in ("stufe", "vertretung")):
                return "erlaubt", None
            return k2.rolle_entscheiden(zeile, h, rolle)

        def leer_anderer_grund(zeile, h, rolle):
            return k2.VERWEIGERT, h.get("weigerungscode")
        zeilen = [{"code": "test.leer-stufe", "stufe": None, "vertretung": "S1"}, {"code": "test.leer-vertretung", "stufe": "L1", "vertretung": None}]
        handlungen = fassung([eintrag(z["code"], ["Handlung"]) for z in zeilen])
        for entscheiden, grund in ((leer_erlaubt, "k2_rollentest_erlaubt"), (leer_anderer_grund, "k2_rollentest_leer_nicht_verweigert")):
            klasse = fixture_klasse()
            parametrisieren(klasse, k2.rollentests(zeilen, handlungen, entscheiden=entscheiden))
            ergebnis = ausfuehren(klasse)
            with self.subTest(grund=grund):
                self.assertEqual((ergebnis.testsRun, len(ergebnis.failures), ergebnis.errors), (2, 2, []))
                for _, text in ergebnis.failures:
                    self.assertIn(grund, text)
        klasse = fixture_klasse()
        parametrisieren(klasse, k2.rollentests(zeilen, handlungen))
        self.assertEqual(ausfuehren(klasse).failures, [], "mit dem Verhalten der Plattform ist das leere Feld verweigert")


class S710E(Fixture):
    """k1 e: wirksame Zeilen, Werte und k2_hash unverändert; die Prüfungen aus S-440 k1 bleiben und sind nach dem Setzen der Zeilen grün."""

    def test_s710_e_wirksame_datei_und_k2_hash_unveraendert(self):
        namen = (k2.DATEI, k2.HASHDATEI, k2.ANTRAGSDATEI, k2.HANDLUNGEN)
        vorher = {n: (k2.K2_ORDNER / n).read_bytes() for n in namen}
        k2.handlungen_pruefen()
        for _, test in k2.rollentests_aus_ordner():
            try:
                test()
            except k2.K2Fehler:
                pass
        self.assertEqual({n: (k2.K2_ORDNER / n).read_bytes() for n in namen}, vorher)
        self.assertEqual(k2.hash_rechnen(), k2.soll_hash())
        k2.pruefen()

    def test_s710_e_pruefen_liest_die_handlungsdatei_nicht(self):
        for n in (k2.DATEI, k2.HASHDATEI, k2.ANTRAGSDATEI):
            shutil.copy(k2.K2_ORDNER / n, self.ordner)
        ohne = k2.pruefen(self.ordner)
        shutil.copy(k2.K2_ORDNER / k2.HANDLUNGEN, self.ordner)
        self.assertEqual(k2.pruefen(self.ordner), ohne)
        (self.ordner / k2.HANDLUNGEN).write_text("kein json", encoding="utf-8")
        self.assertEqual(k2.pruefen(self.ordner), ohne)

    def test_s710_e_s440_rollentest_nach_dem_setzen_der_zeilen_gruen(self):
        import test_k2_klasse_a as s440
        zeilen = [{"code": "test.e.eins", "stufe": "L1", "vertretung": "S1"}, {"code": "test.e.zwei", "stufe": "L0", "vertretung": "S0"}]
        tabelle_schreiben(self.ordner, zeilen)
        e = eintrag("test.e.eins", ["Handlung eins", "Handlung zwei"])
        for handlungen, rot in ((fassung([e, eintrag("test.e.zwei", None)]), None),
                                (fassung([dict(e, handlungen=[handlung("test.e.eins", "Handlung eins", "Code offen")]), eintrag("test.e.zwei", None)]),
                                 "test.e.eins")):
            handlungen_schreiben(self.ordner, handlungen)
            ergebnis = unittest.TestResult()
            with mock.patch.object(k2, "K2_ORDNER", self.ordner):
                je_zeile = s440.rollentests_je_zeile()
                self.assertEqual(je_zeile, {z["code"]: k2.rollentest for z in zeilen})
                with mock.patch.dict(s440.ROLLENTESTS, je_zeile, clear=True):
                    s440.K2Rollentests("test_je_zeile_der_k2_datei_laeuft_ein_rollentest").run(ergebnis)
            with self.subTest(rot=rot):
                if rot is None:
                    self.assertEqual((ergebnis.testsRun, ergebnis.failures, ergebnis.errors), (1, [], []))
                else:
                    self.assertEqual((ergebnis.testsRun, len(ergebnis.failures), ergebnis.errors), (1, 1, []))
                    self.assertIn(f"k2_rollentest_rot: {rot}", ergebnis.failures[0][1])
                    self.assertIn("k2_rollentest_code_nicht_freigegeben", ergebnis.failures[0][1])


class S710Befund(Fixture):
    """Nachbesserung zu S-710: Befunde der unabhängigen Prüfung vom 04.12."""

    def test_s710_befund_2_freigegeben_mit_unbenannter_herkunft_verweigert(self):
        """Befund 2 (k1 b, nichts wird geraten): Ein freigegebener Code mit einer Herkunft, die nicht benannt ist, wird verweigert, auch in der Datei."""
        for herkunft in ("geschätzt", "Antwort des Architekten", "S-424"):
            with self.subTest(herkunft=herkunft):
                h = {"handlung": "Merge", "codestand": "freigegeben", "weigerungscode": "geraten.code", "herkunft": herkunft, "freigabe": "A-99999"}
                self.struktur_nein("k2_antrag_herkunft_unbekannt", dict(eintrag("test.z", []), handlungen=[h]))
                zeile = {"code": "test.z", "stufe": "L4", "vertretung": "S2"}
                tabelle_schreiben(self.ordner, [zeile])
                handlungen_schreiben(self.ordner, fassung([dict(eintrag("test.z", []), handlungen=[h])]))
                tests = k2.rollentests_aus_ordner(self.ordner)
                self.assertEqual([n for n, _ in tests], [k2.testname("test.z", k2.UNGUELTIG_ZUSATZ)])
                self.nein("k2_antrag_herkunft_unbekannt", tests[0][1])
        h = {"handlung": "Merge", "codestand": "freigegeben", "weigerungscode": "test.code", "herkunft": " ", "freigabe": "A-9001"}
        self.struktur_nein("k2_antrag_herkunft_fehlt", dict(eintrag("test.z", []), handlungen=[h]))
        for herkunft in (None, "Zeilenvorschlag S-424", "Antwort 2 des Architekten vom 26.11."):  # ohne Herkunft oder mit benannter bleibt angenommen
            with self.subTest(angenommen=herkunft):
                h = {"handlung": "Merge", "codestand": "freigegeben", "weigerungscode": "test.code", "freigabe": "A-9001"}
                if herkunft is not None:
                    h["herkunft"] = herkunft
                k2.handlungen_struktur_pruefen(fassung([dict(eintrag("test.z", []), handlungen=[h])]))


if __name__ == "__main__":
    unittest.main()
