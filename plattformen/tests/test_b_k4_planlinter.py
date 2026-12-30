"""S-518 (Z-39 B-k4: ON-k4, R-14): Plan-Linter L1 bis L10 als Tor der Planfreigabe. Je Regel-ID ein roter und ein grüner Fall, dazu T-66 über den echten Antrag.
Der Plan der Einzelfälle steht von Hand hier; Schwere und Grenzwert sind Testwerte, keine Werte der Firma."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest

import backlog
import cli
import freigabe
import is_alive
import kern
import nachweis
import planlinter
import planlinter_texte
import planpruefer
import planpruefung
import planung
import test_planfreigabe
import test_s485_rechte
import uebergaenge

SCHWERE = "testschwere"
ECHTER_GRAPH = planlinter._graph  # TorFall ersetzt ihn durch einen leeren


def testdaten(*regeln, tor="an"):
    """Gültige Daten mit Testwerten; mit `regeln` nur diese Zeilen (dazu `nur` für die Prüffunktionen)."""
    daten = copy.deepcopy(planlinter.laden())
    daten.update(tor=tor, schweren=[SCHWERE, "andere"])
    daten["schalter"] = {r: "aus" for r in daten["schalter"]}  # S-869: ausgeliefert sind sie an, die Regelfälle gehen vom Zustand aus aus
    daten["regeln"] = [{**z, "schwere": SCHWERE} for z in daten["regeln"] if not regeln or z["regel"] in regeln]
    daten["l8"]["grenze_usd"] = {"T-UT": 4.0}
    return daten


def nur(*regeln):
    return mock.patch.object(planlinter, "REGELN", {r: planlinter.REGELN[r] for r in regeln})


def ohne_befundregeln():
    return mock.patch.object(planlinter, "BEFUNDREGELN", {})


def story(kennung="S-1", **anders):
    return {"id": kennung, "parent": "F-1", "team": "A1", "teams": ["A1"], "was": "Story", "wozu": "Nutzen", "aendert": "plattformen/a.py", "braucht": "keine",
            "kanten": [], "wartet_auf": [], "fachreviewer": ["security"], "kosten_usd": 3.0, "eigene_kriterien": ["k1"], **anders}


def kriterien_dazu(sid, anzahl, ab=2):
    """S-526: `anzahl` eigene Kriterien s<ab>, s<ab+1>, … an der Story, an den Verben vorbei (in Phase C hielte schon `story_zu_gross` das Team an)."""
    with kern.transaktion() as db:
        for n in range(ab, ab + anzahl):
            db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts) VALUES (?, ?, 1, 'Test grün', 'urteil', 'a1-po', 't')",
                       (sid, f"s{n}"))


SECHS = [f"k{n}" for n in range(1, planung.STORY_KRITERIEN_MAX + 2)]  # eine mehr als die vorhandene Grenze


def kriterium(eintrag="S-1", **anders):
    return {"eintrag": eintrag, "schluessel": "k1", "version": 1, "messbar": "Test grün", "pruefart": "test", "pruefung": "unittest", "misst": "", "stufe": "muss",
            "messung": "", "gesetzt_von": "a1-po", "ebene": "story", "ersteller": "a1-autor-1", "misst_aussen": "", "messakteure": ["a1-teamcoach"],
            "messzeitpunkt": "etappe:1", "ausnahme": "", "ausnahme_gilt": False, **anders}


def plan(stories=None, kriterien=None, **anders):
    return {"planung": "PL-1", "etappen": 2, "features": [{"id": "F-1", "kanten": []}], "stories": stories or [story()],
            "etappe": {"F-1": 1, "S-1": 1, "S-2": 1}, "zu_ziel": {"Z-1": "Z-1", "F-1": "Z-1", "S-1": "Z-1", "S-2": "Z-1"},
            "kriterien": kriterien or [kriterium()], "fachregeln": {"security": ["plattformen/*"]}, "termine": [], "faehigkeit_luecken": [],
            "zurueckgestellt": [], "traegt": {}, "graph": {"knoten": ["kriterium:S-1:k1", "story:S-1"], "kanten": [("kriterium:S-1:k1", "story:S-1")]}, **anders}


class Regelfall(unittest.TestCase):
    def rot(self, regel, code, p, daten=None):
        """Genau diese Regel meldet, mit Regel-ID, Version, Schwere der Zeile und Code."""
        daten = daten or testdaten()
        for zeile in daten["regeln"]:
            zeile["schwere"] = "andere" if zeile["regel"] == regel else SCHWERE
        funde = [e for e in planlinter.einwaende(p, daten) if e["regel"] == regel]
        self.assertIn(code, [e["code"] for e in funde])
        for e in funde:
            self.assertEqual((e["version"], e["schwere"]), (1, "andere"), e)
            self.assertEqual(set(e), {"regel", "version", "schwere", "code", "kennung", "text"})
        return funde

    def gruen(self, regel, p):
        self.assertEqual([e for e in planlinter.einwaende(p, testdaten()) if e["regel"] == regel], [])


class Regeln(Regelfall):
    def test_fehlerfreier_plan_hat_keinen_einwand(self):
        self.assertEqual(planlinter.einwaende(plan(), testdaten()), [])

    def test_l1_kreis(self):
        funde = self.rot("L1", "kreis", plan([story("S-1", wartet_auf=["S-2"]), story("S-2", wartet_auf=["S-1"])]))
        self.assertEqual([e["kennung"] for e in funde], ["S-1", "S-2"])
        self.gruen("L1", plan([story("S-1", wartet_auf=["S-2"]), story("S-2")]))

    def test_l1_kreis_ueber_andere_knoten_des_graphen(self):
        for art in ("aussenschritt:AS-1", "kriterium:S-1:k1", "termin:T-1", "freigabe:FR-1"):
            with self.subTest(art=art):
                kreis = {"knoten": sorted([art, "story:S-1"]), "kanten": [(art, "story:S-1"), ("story:S-1", art)]}
                self.assertEqual([e["kennung"] for e in self.rot("L1", "kreis", plan(graph=kreis))], sorted([art, "story:S-1"]))
                self.gruen("L1", plan(graph={**kreis, "kanten": kreis["kanten"][:1]}))

    def test_l1_ohne_graph_ist_ein_einwand(self):
        self.rot("L1", "graph_fehlt", plan(graph=None))

    def test_l2_eingang_mit_kante(self):
        self.rot("L2", "eingang_ohne_kante", plan([story(braucht="S-2")]))
        self.rot("L2", "eingang_leer", plan([story(was="baut auf S-2 auf")]))
        self.rot("L2", "eingang_ohne_kante", plan([story(eingang="AS-114", braucht="keine")]))
        self.gruen("L2", plan([story(braucht="S-2", kanten=["S-2"], was="Story S-1 zu F-1 und Z-1")]))

    def test_l3_messzeitpunkt(self):
        for wert, code in ((None, "messzeitpunkt_fehlt"), ("bald", "messzeitpunkt_fehlt"), ("etappe:0", "messzeitpunkt_fehlt"), ("etappe:3", "etappe_unbekannt")):
            with self.subTest(wert=wert):
                self.rot("L3", code, plan(kriterien=[kriterium(messzeitpunkt=wert)]))
        self.rot("L3", "messzeitpunkt_vor_bau", plan(etappe={"S-1": 2}))
        for wert in ("etappe:2", "ziel_ende", "termin:2026-12-01"):
            self.gruen("L3", plan(kriterien=[kriterium(messzeitpunkt=wert)], etappe={"S-1": 2}))

    def test_l3_termin_ist_ein_datum(self):
        for wert in ("termin:2026-99-99", "termin:2027-02-29", "termin:2026-12-1"):
            self.rot("L3", "messzeitpunkt_fehlt", plan(kriterien=[kriterium(messzeitpunkt=wert)]))

    def l3(self, eintrag, wert="etappe:1", **anders):
        """Ein Kriterium an `eintrag`, gemessen nach `wert`; F-1 in Etappe 1, S-1 in Etappe 1, S-2 über ihren Sprint in Etappe 3."""
        return plan([story("S-1"), story("S-2")], [kriterium(eintrag, messzeitpunkt=wert)], **{
            "features": [{"id": "F-1", "parent": "E-1", "kanten": []}], "etappen": 3, "etappe": {"F-1": 1, "S-1": 1, "S-2": 3},
            "graph": {"knoten": [f"kriterium:{eintrag}:k1"], "kanten": []}, **anders})

    def test_l3_ziel_epic_und_feature_warten_auf_die_letzte_story(self):
        for eintrag in ("Z-1", "E-1", "F-1"):
            with self.subTest(eintrag=eintrag):
                self.rot("L3", "messzeitpunkt_vor_bau", self.l3(eintrag))
                self.gruen("L3", self.l3(eintrag, "etappe:3"))

    def test_l3_mit_traegern_zaehlen_nur_die_tragenden_stories(self):
        self.gruen("L3", self.l3("Z-1", traegt={"Z-1:k1": ["F-1:f1"], "F-1:f1": ["S-1:s1"]}))
        self.rot("L3", "messzeitpunkt_vor_bau", self.l3("Z-1", traegt={"Z-1:k1": ["F-1:f1"], "F-1:f1": ["S-1:s1", "S-2:s1"]}))

    def test_l3_messung_wartet_auf_einen_knoten_nach_dem_traeger(self):
        k, s, a = "kriterium:S-1:k1", "story:S-1", "aussenschritt:AS-114"
        graph = {"knoten": [a, k, s], "kanten": [(k, s), (a, k), (s, a)]}
        self.rot("L3", "messung_nach_traeger", plan(graph=graph))
        self.gruen("L3", plan(graph={**graph, "kanten": [(k, s), (a, k)]}))

    def test_l3_ohne_graph_oder_ohne_knoten_ist_ein_einwand(self):
        self.rot("L3", "graph_fehlt", plan(graph=None))
        self.rot("L3", "messung_ohne_knoten", plan(graph={"knoten": [], "kanten": []}))

    def test_l3_ohne_feld_ist_ein_einwand(self):
        ohne = kriterium()
        del ohne["messzeitpunkt"]
        self.rot("L3", "messzeitpunkt_fehlt", plan(kriterien=[ohne]))

    def test_l4_faehigkeiten(self):
        self.rot("L4", "faehigkeit_fehlt", plan(faehigkeit_luecken=[("S-1", "netz")]))
        self.rot("L4", "abgleich_fehlt", plan(faehigkeit_luecken=None))
        self.gruen("L4", plan())

    def test_l5_zaehlregel(self):
        for fall in (dict(pruefart="zahl"), dict(pruefart="zahl", stufe="kann"), dict(pruefart="urteil"), dict(pruefart="urteil", stufe="")):
            with self.subTest(fall=fall):
                self.rot("L5", "zaehlregel_fehlt", plan(kriterien=[kriterium(**fall)]))
        self.gruen("L5", plan(kriterien=[kriterium(pruefart="zahl", messung="{}"), kriterium(pruefart="urteil", stufe="soll")]))

    def test_l6_externe_kriterien(self):
        k = kriterium(messbar="wie Z-2 zeigt")
        self.rot("L6", "extern_ohne_kante", plan(kriterien=[k]))
        self.rot("L6", "extern_ohne_kante", plan([story(voraussetzungen="AS-9")]))
        self.rot("L6", "frist_ohne_termin", plan(kriterien=[kriterium(messbar="bis termin:2026-12-24")]))
        self.gruen("L6", plan(kriterien=[k], zurueckgestellt=["S-1:k1"]))
        self.gruen("L6", plan([story(wartet_auf=["S-9"])], [kriterium(messbar="nach S-9, zu F-1 in Z-1")]))
        self.gruen("L6", plan(kriterien=[kriterium(messbar="bis termin:2026-12-24")], termine=["termin:2026-12-24"],
                              graph={"knoten": [], "kanten": [("termin:2026-12-24", "kriterium:S-1:k1")]}))
        self.gruen("L6", plan(kriterien=[kriterium(messbar="bis termin:2026-12-24")], termine=["termin:2026-12-24"],
                              graph={"knoten": [], "kanten": [("termin:2026-12-24", "story:S-1")]}))
        for fremd in ("kriterium:S-2:k1", "kriterium:S-1:k2", "story:S-2"):
            with self.subTest(fremd=fremd):
                self.rot("L6", "frist_ohne_termin", plan(kriterien=[kriterium(messbar="bis termin:2026-12-24")], termine=["termin:2026-12-24"],
                                                         graph={"knoten": [], "kanten": [("termin:2026-12-24", fremd)]}))
        self.rot("L6", "frist_ohne_termin", plan(kriterien=[kriterium(messbar="bis termin:2026-12-24")], termine=["termin:2026-12-24"], graph=None))

    def test_l7_pruefart_und_fachreviewer(self):
        fach = dict(pruefart="fachreview", pruefung="security")
        self.rot("L7", "pruefart_unpassend", plan(kriterien=[kriterium(messbar="Das Fachreview ist bestanden")]))
        self.rot("L7", "fachregel_fehlt", plan(kriterien=[kriterium(**{**fach, "pruefung": "unbekannt"})]))
        self.rot("L7", "fachreviewer_fehlt", plan([story(fachreviewer=[])], [kriterium(**fach)]))
        self.rot("L7", "pfad_ohne_regel", plan([story(aendert="go/paket.md")], [kriterium(**fach)]))
        self.gruen("L7", plan(kriterien=[kriterium(**fach, messbar="Fachreview ok")]))

    def test_l8_schaetzung_mit_teilungsvorschlag(self):
        self.rot("L8", "schaetzung_fehlt", plan([story(kosten_usd=None)]))
        for wert in (0, -1, True, float("nan"), "3"):
            self.rot("L8", "schaetzung_fehlt", plan([story(kosten_usd=wert)]))
        zwei = [kriterium(), kriterium(schluessel="k2"), kriterium(schluessel="k3")]
        fund = self.rot("L8", "zu_gross", plan([story(kosten_usd=4.5)], zwei))[0]
        self.assertEqual((fund["kennung"], fund["text"]), ("S-1", "Teilungsvorschlag: 2 Stories, Kriterien k1, k3; k2"))
        self.gruen("L8", plan([story(kosten_usd=4.0)]))

    def test_l8_ohne_grenzwert_ist_ein_einwand(self):
        daten = testdaten()
        daten["l8"]["grenze_usd"] = {}
        self.rot("L8", "grenze_fehlt", plan(), daten)

    def test_l9_gruender_misst_nicht(self):
        for ebene in ("story", "ziel"):
            self.rot("L9", "misst_gruender", plan(kriterien=[kriterium(ebene=ebene, misst_aussen="Gruender")]))
        self.gruen("L9", plan(kriterien=[kriterium(misst_aussen="Architekt")]))

    def test_l10_messakteur_ist_nicht_der_ersteller(self):
        self.rot("L10", "misst_ersteller", plan(kriterien=[kriterium(messakteure=["a1-autor-1", "a1-autor-2"])]))
        self.rot("L10", "misst_ersteller", plan(kriterien=[kriterium("F-1", ebene="feature", ersteller="einheit-a-po", messakteure=["einheit-a-po"])]))
        self.rot("L10", "messakteur_unbekannt", plan(kriterien=[kriterium(messakteure=None)]))
        self.gruen("L10", plan())


class Rueckwaertskanten(Regelfall):
    """S-519 (G-5) und S-520 (G-32, doppelt zu G-5): dieselbe Prüfung, je Regel-ID ein eigener Einwand."""

    def rueckwaerts(self):
        return plan([story("S-1", kanten=["S-2"], wartet_auf=["S-2"]), story("S-2")], etappe={"F-1": 1, "S-1": 1, "S-2": 2})

    def vorwaerts(self):
        return plan([story("S-1"), story("S-2", kanten=["S-1"], wartet_auf=["S-1"])], etappe={"F-1": 1, "S-1": 1, "S-2": 2})

    def test_g5_story_wartet_auf_spaetere_etappe(self):
        self.assertEqual([e["kennung"] for e in self.rot("G-5", "spaetere_etappe", self.rueckwaerts())], ["S-1"])
        self.gruen("G-5", self.vorwaerts())

    def test_g5_gleiche_etappe_und_vorgaengerin_am_ende(self):
        self.gruen("G-5", plan([story("S-1", kanten=["S-2"]), story("S-2")]))
        self.gruen("G-5", plan([story("S-1", kanten=["S-9"])]))

    def test_g32_rueckwaertskante(self):
        self.assertEqual([e["kennung"] for e in self.rot("G-32", "spaetere_etappe", self.rueckwaerts())], ["S-1"])
        self.gruen("G-32", self.vorwaerts())

    def test_g32_rueckwaertskante_zwischen_features(self):
        p = plan(features=[{"id": "F-1", "kanten": ["F-2"]}, {"id": "F-2", "kanten": []}], etappe={"F-1": 1, "F-2": 2, "S-1": 1})
        self.assertEqual([e["kennung"] for e in self.rot("G-32", "spaetere_etappe", p)], ["F-1"])


    def test_g5_und_g32_weitergeplante_story_des_abhaengigen_features(self):
        """F-1 hängt von F-2 ab, beide Etappe 1; S-2 (F-2) ist über ihren Sprint in Etappe 2."""
        def p(etappe):
            return plan([story("S-1", wartet_auf=["S-2"]), story("S-2", parent="F-2")], features=[{"id": "F-1", "kanten": ["F-2"]}, {"id": "F-2", "kanten": []}],
                        etappe={"F-1": 1, "F-2": 1, "S-1": 1, "S-2": etappe})
        for regel in ("G-5", "G-32"):
            self.assertEqual([e["kennung"] for e in self.rot(regel, "spaetere_etappe", p(2))], ["S-1"])
            self.gruen(regel, p(1))


class Ausnahmefeld(Regelfall):
    """S-521 (G-40): Soll- und Kann-Ausnahmen als Feld im Plan."""

    def test_g40_ausnahme_nur_im_text(self):
        for stufe in ("soll", "kann"):
            self.rot("G-40", "ausnahme_nur_im_text", plan(kriterien=[kriterium(stufe=stufe, messbar="schnell, Ausnahme nach D-7")]))
        self.rot("G-40", "ausnahme_nur_im_text", plan(kriterien=[kriterium(stufe="soll", messbar="Ausnahme nach D-7", ausnahme="D-8", ausnahme_gilt=True)]))

    def test_g40_ausnahme_an_muss_und_ohne_stufe(self):
        for stufe in ("muss", ""):
            self.rot("G-40", "ausnahme_an_muss", plan(kriterien=[kriterium(stufe=stufe, ausnahme="D-7", ausnahme_gilt=True)]))

    def test_g40_ausnahme_ohne_gueltige_entscheidung(self):
        self.rot("G-40", "ausnahme_ohne_entscheidung", plan(kriterien=[kriterium(stufe="kann", ausnahme="D-7")]))

    def test_g40_gueltige_ausnahme_und_keine(self):
        self.gruen("G-40", plan(kriterien=[kriterium(stufe="soll", messbar="Ausnahme nach D-7", ausnahme="D-7", ausnahme_gilt=True)]))
        self.gruen("G-40", plan(kriterien=[kriterium(stufe="soll"), kriterium(messbar="siehe D-7")]))


class Nachplanung(Regelfall):
    """S-524 (H-20): nachgeplante Arbeit, Übergänge und Fristfolge der Planung."""

    def test_h20_nachgeplant_in_vergangener_etappe(self):
        p = plan([story("S-1"), story("S-2", nachgeplant=1)], aktive_etappe=2, etappe={"F-1": 1, "S-1": 1, "S-2": 1})
        self.assertEqual([e["kennung"] for e in self.rot("H-20", "nachgeplant_vorbei", p)], ["S-2"])
        self.gruen("H-20", plan([story("S-2", nachgeplant=1)], aktive_etappe=2, etappe={"F-1": 1, "S-2": 2}))
        self.gruen("H-20", plan())

    def tabelle(self, aendern):
        daten = uebergaenge.laden()
        aendern(daten["planung"])
        with mock.patch.object(uebergaenge, "laden", return_value=daten):
            return [e["text"] for e in self.rot("H-20", "uebergang_ungueltig", plan())]

    def test_h20_uebergaenge_der_planung(self):
        self.assertEqual(planlinter._planung_uebergaenge(), [])
        self.assertIn("aus beantragt führt kein Weg zu einem Ende",
                      self.tabelle(lambda t: t.update(uebergaenge=[z for z in t["uebergaenge"] if z["von"] != "beantragt"])))
        self.assertIn("freigegeben ist nicht erreichbar",
                      self.tabelle(lambda t: t.update(uebergaenge=[z for z in t["uebergaenge"] if z["von"] == "freigegeben" or z["nach"] != "freigegeben"])))
        self.assertIn("fremd ist kein Zustand der Planung", self.tabelle(lambda t: t["uebergaenge"].append({"von": "teams", "nach": "fremd"})))
        self.assertIn("aus dem Endzustand verworfen führt ein Übergang", self.tabelle(lambda t: t["uebergaenge"].append({"von": "verworfen", "nach": "teams"})))
        self.assertEqual(self.tabelle(lambda t: t.pop("ende")), ["die Tabelle ist unlesbar (KeyError)"])

    def fristen(self, aendern):
        daten = is_alive.laden()
        aendern(daten["eskalation"])
        with mock.patch.object(is_alive, "laden", return_value=daten):
            return [e["text"] for e in self.rot("H-20", "fristfolge_ungueltig", plan())]

    def test_h20_fristfolge_der_planung(self):
        self.assertEqual(planlinter._planung_fristen(), [])
        self.assertEqual(self.fristen(lambda e: e.reverse()), ["die Folge ist nicht T-PO, E-PO, Stab"])
        self.assertEqual(self.fristen(lambda e: e.pop(1)), ["die Folge ist nicht T-PO, E-PO, Stab"])
        self.assertEqual(self.fristen(lambda e: e.append(dict(e[0]))), ["T-PO steht doppelt"])
        self.assertEqual(self.fristen(lambda e: e[1]["fristen"].pop("planung_min")), ["die Stufen sind ungültig (eskalationsfrist_fehlt)"])
        self.assertEqual(self.fristen(lambda e: e.clear()), ["die Stufen sind ungültig (eskalationsziel_fehlt)"])

    def test_h20_termin_nie_vor_dem_der_vorgaengerin(self):
        def p(erst, dann):
            return plan([story("S-1"), story("S-2", kanten=["S-1"])], [kriterium("S-1", messzeitpunkt=erst), kriterium("S-2", messzeitpunkt=dann)])
        self.assertEqual([e["kennung"] for e in self.rot("H-20", "frist_vor_vorgaengerin", p("termin:2027-02-01", "termin:2027-01-01"))], ["S-2"])
        self.gruen("H-20", p("termin:2027-01-01", "termin:2027-01-01"))
        self.gruen("H-20", p("termin:2027-02-01", "etappe:1"))


class Befunde(unittest.TestCase):
    """S-522 (H-5, G-23): Schwere, Sperrwirkung, Impuls-Art und Adressat kommen aus der Checkliste; das Modell liefert Regel-ID, Kennung, Zitat und die
    Schwere, die dort steht."""
    PAKET = {"planung": "PL-1", "plan_hash": "a" * 64, "planinhalt": {"stories": [{"id": "S-1", "was": "Ein Satz im Plan"}],
                                                                       "kriterien": [{"eintrag": "S-1", "schluessel": "k1", "messbar": "Test grün"}]}}

    def daten(self, **anders):
        daten = testdaten()
        for zeile in daten["regeln"]:
            zeile["schwere"] = "andere" if zeile["regel"] == "H-5" else SCHWERE
        daten["checkliste"] = [{"regel": "R-1", "version": 1, "schwere": SCHWERE, "sperrt": True, "impuls_art": "schnitt", "adressat": "Test", "quelle": "Test", **anders}]
        return daten

    def befund(self, **anders):
        return {"regel": "R-1", "kennung": "S-1:k1", "text": "Mangel", "schwere": SCHWERE, "zitat": "Satz im Plan", **anders}

    def verweigert(self, ursache, befund):
        with self.assertRaises(kern.Verweigert) as fang:
            planlinter.befunde_tor([befund], self.PAKET, self.daten())
        self.assertEqual(fang.exception.grund, "planlinter_verstoss")
        self.assertEqual((fang.exception.daten["regel"], fang.exception.daten["schwere"]), ("H-5", "andere"))
        self.assertEqual([e["code"] for e in fang.exception.daten["einwaende"]], [ursache])

    def test_h5_gleiche_schwere_geht_durch_und_die_folge_kommt_aus_der_checkliste(self):
        for kennung in ("S-1", "S-1:k1"):
            self.assertEqual(planlinter.befunde_tor([self.befund(kennung=kennung, sperrt=False, adressat="fremd")], self.PAKET, self.daten()),
                             [{"regel": "R-1", "kennung": kennung, "schwere": SCHWERE, "sperrt": True, "impuls_art": "schnitt", "adressat": "Test"}])

    def test_h5_je_ursache_ein_negativfall(self):
        ohne = self.befund()
        del ohne["schwere"]
        for ursache, befund in (("schwere_abweichend", self.befund(schwere="andere")), ("schwere_fehlt", ohne), ("schwere_fehlt", self.befund(schwere=" ")),
                                ("regel_unbekannt", self.befund(regel="R-2")), ("kennung_nicht_im_paket", self.befund(kennung="S-2")),
                                ("kennung_nicht_im_paket", self.befund(kennung="PL-1")), ("zitat_nicht_im_paket", self.befund(zitat="steht nicht da")),
                                ("zitat_nicht_im_paket", self.befund(zitat="")), ("befund_ungueltig", "Text")):
            with self.subTest(ursache=ursache):
                self.verweigert(ursache, befund)

    def test_h5_befund_ohne_regel_id_ist_ein_hinweis_und_sperrt_nie(self):
        self.assertEqual(planlinter.befunde_tor([{"regel": "", "kennung": "S-99", "text": "Hinweis"}, {"text": "Hinweis"}], self.PAKET, self.daten()), [])

    def test_h5_kennung_ist_kein_beliebiger_text_des_pakets(self):
        paket = {**self.PAKET, "planinhalt": {"stories": [{"id": "S-1", "was": "Ein Satz im Plan", "team": "A1"}], "kriterien": [
            {"eintrag": "S-1", "schluessel": "k1", "messbar": "Test grün", "pruefart": "urteil", "stufe": "muss"}]}}
        for kennung in ("urteil", "muss", "A1", "k1", "Ein Satz im Plan", "Test grün"):
            with self.subTest(kennung=kennung):
                self.assertEqual([e["code"] for e in planlinter.befunde_einwaende([self.befund(kennung=kennung)], paket, self.daten())], ["kennung_nicht_im_paket"])

    def test_h5_zitat_gehoert_zur_kennung_und_ist_mehr_als_ein_zeichen(self):
        paket = {**self.PAKET, "planinhalt": {"stories": [{"id": "S-1", "was": "Ein Satz im Plan"}, {"id": "S-2", "was": "Ganz anderer Text"}], "kriterien": [
            {"eintrag": "S-1", "schluessel": "k1", "messbar": "Test grün"}]}}

        def codes(**anders):
            return [e["code"] for e in planlinter.befunde_einwaende([self.befund(**anders)], paket, self.daten())]
        for kennung, zitat in (("S-1", "a"), ("S-1", "Satz"), ("S-1", "S-1"), ("S-1", "atz im Pla"), ("S-1", "anderer Text"), ("S-2", "Satz im Plan"), ("S-2", "Test grün")):
            with self.subTest(kennung=kennung, zitat=zitat):
                self.assertEqual(codes(kennung=kennung, zitat=zitat), ["zitat_nicht_im_paket"])
        for kennung, zitat in (("S-1", "Satz im"), ("S-1", "Test grün"), ("S-1:k1", "Test grün"), ("S-1:k1", "Ein Satz im Plan"), ("S-2", "Ganz anderer Text")):
            with self.subTest(kennung=kennung, zitat=zitat):
                self.assertEqual(codes(kennung=kennung, zitat=zitat), [])

    def ergebnis(self, *befunde):
        return {"planung": "PL-1", "plan_hash": "a" * 64, "urteil": "nicht_bestanden", "befunde": list(befunde)}

    def test_h5_gilt_im_ergebnis_des_planpruefers(self):
        with mock.patch.object(planlinter, "laden", return_value=self.daten()):
            for befund in (self.befund(), self.befund(regel="urteil", kennung="S-99", zitat="")):
                self.assertEqual(planpruefer.ergebnis_pruefen(self.ergebnis(befund), self.PAKET, h5=True), self.ergebnis(befund))
            ohne = self.befund()
            del ohne["schwere"]
            for befund, ursache in ((self.befund(schwere="andere"), "schwere_abweichend"), (ohne, "schwere_fehlt"), (self.befund(kennung="S-2"), "kennung_nicht_im_paket"),
                                    (self.befund(zitat=""), "zitat_nicht_im_paket"), (self.befund(regel="R-2"), "regel_unbekannt")):
                with self.subTest(ursache=ursache), self.assertRaises(kern.Verweigert) as fang:
                    planpruefer.ergebnis_pruefen(self.ergebnis(befund), self.PAKET, h5=True)
                self.assertEqual((fang.exception.grund, fang.exception.daten["regel"]), ("planlinter_verstoss", "H-5"))
                self.assertEqual([e["code"] for e in fang.exception.daten["einwaende"]], [ursache])

    def test_h5_im_ergebnis_nur_mit_tor_und_nicht_fuer_den_bestand(self):
        ohne = self.befund(schwere=None)
        del ohne["schwere"]
        with mock.patch.object(planlinter, "laden", return_value={**testdaten(), "tor": "aus"}):  # S-869: ausgeliefert ist das Tor an
            self.assertEqual(planpruefer.ergebnis_pruefen(self.ergebnis(ohne), self.PAKET, h5=True), self.ergebnis(ohne))
        with mock.patch.object(planlinter, "laden", return_value=self.daten()):
            self.assertEqual(planpruefer.ergebnis_pruefen(self.ergebnis(ohne), self.PAKET, h5=False), self.ergebnis(ohne))
        with mock.patch.object(planlinter, "laden", return_value=testdaten()), self.assertRaises(kern.Verweigert) as fang:  # Tor an, Checkliste leer
            planpruefer.ergebnis_pruefen(self.ergebnis(), self.PAKET, h5=True)
        self.assertEqual(fang.exception.grund, "planlinter_ungueltig")

    def test_h5_aus_laesst_einen_befund_ohne_zitat_zu_und_an_nicht(self):
        """Das Pflichtfeld zitat gilt wie H-5 je Planung; ob H-5 gilt, sagt der Aufrufer immer ausdrücklich."""
        ohne = self.befund()
        del ohne["zitat"]
        del ohne["schwere"]
        with mock.patch.object(planlinter, "laden", return_value=self.daten()):
            self.assertEqual(planpruefer.ergebnis_pruefen(self.ergebnis(ohne), self.PAKET, h5=False), self.ergebnis(ohne))
            with self.assertRaises(kern.Verweigert) as fang:
                planpruefer.ergebnis_pruefen(self.ergebnis(ohne), self.PAKET, h5=True)
        self.assertEqual((fang.exception.grund, fang.exception.daten["fehler"]), ("planpruefer_ergebnis_ungueltig", ["befund 0: feld_fehlt:zitat"]))
        with self.assertRaises(TypeError):
            planpruefer.ergebnis_pruefen(self.ergebnis(), self.PAKET)

    def test_h5_kennung_ohne_text_hat_ein_leeres_zitat(self):
        paket = {**self.PAKET, "planinhalt": {**self.PAKET["planinhalt"], "go_schritte": [{"id": "AS-1", "bezug": "F-1", "paket_sha256": "b" * 64}], "geplante_knoten": [
            {"art": "sprint", "id": "SP-1", "team": "A1", "etappe": 1, "nummer": 1, "schaetzung_h": 2.0}]}}

        def codes(**anders):
            return [e["code"] for e in planlinter.befunde_einwaende([self.befund(**anders)], paket, self.daten())]
        for kennung in ("SP-1", "AS-1"):
            self.assertEqual(codes(kennung=kennung, zitat=""), [])
            for zitat in ("A1", "Satz im Plan", None):
                self.assertEqual(codes(kennung=kennung, zitat=zitat), ["zitat_nicht_im_paket"])
        self.assertEqual(codes(kennung="S-1", zitat=""), ["zitat_nicht_im_paket"])

    def test_ausgelieferte_checkliste_ist_leer_und_verweigert(self):
        self.assertEqual(planlinter.laden()["checkliste"], [])
        with self.assertRaises(kern.Verweigert) as fang:
            planlinter.befunde_tor([], self.PAKET, testdaten())
        self.assertEqual((fang.exception.grund, fang.exception.daten["fehler"]), ("planlinter_ungueltig", ["checkliste: leer"]))

    def test_leerer_oder_fremder_wert_macht_die_checkliste_ungueltig(self):
        for anders in (dict(schwere=""), dict(schwere="fremd"), dict(sperrt=""), dict(sperrt=1), dict(impuls_art=""), dict(impuls_art="alles"),
                       dict(adressat=""), dict(quelle=" "), dict(version=0), dict(zusatz=1)):
            with self.subTest(anders=anders), self.assertRaises(kern.Verweigert) as fang:
                planlinter.befunde_tor([self.befund()], self.PAKET, self.daten(**anders))
            self.assertEqual(fang.exception.grund, "planlinter_ungueltig")

    def test_doppelte_regel_in_der_checkliste(self):
        daten = self.daten()
        daten["checkliste"].append(dict(daten["checkliste"][0]))
        with self.assertRaises(kern.Verweigert) as fang:
            planlinter.checkliste_pruefen(daten)
        self.assertEqual(fang.exception.daten["fehler"], ["checkliste: doppelt"])


class FachreviewAmZiel(Regelfall):
    """S-525 (R-19): Fachreview als Prüfart am Ziel."""

    def ziel(self, pruefung="security", stories=None, vererbt=("S-1",), **anders):
        fach = dict(pruefart="fachreview", pruefung=pruefung)
        return plan(stories, [kriterium("Z-1", ebene="ziel", messbar="Fachreview ok", **fach), *(kriterium(s, **fach) for s in vererbt)], **anders)

    def test_r19_fachreview_am_ziel_ist_zulaessig(self):
        self.gruen("R-19", self.ziel())
        self.gruen("L7", self.ziel())
        self.gruen("R-19", self.ziel(stories=[story("S-1"), story("S-2", aendert="docs/b.md")], vererbt=("S-1", "S-2")))
        self.gruen("R-19", plan())

    def test_r19_gemischte_pfade_bestehen_auch_l7(self):
        zwei = [story("S-1"), story("S-2", aendert="docs/b.md")]
        p = self.ziel(stories=zwei, vererbt=("S-1", "S-2"))
        self.gruen("R-19", p)
        self.gruen("L7", p)

    def test_r19_l7_bleibt_streng_ohne_dasselbe_fachreview_am_ziel(self):
        fach = dict(pruefart="fachreview", pruefung="security")
        zwei = [story("S-1"), story("S-2", aendert="docs/b.md")]
        p = self.ziel("anders", stories=zwei, vererbt=(), fachregeln={"security": ["plattformen/*"], "anders": ["docs/*"]})
        p["kriterien"].append(kriterium("S-2", **fach))
        self.assertEqual([e["kennung"] for e in self.rot("L7", "pfad_ohne_regel", p)], ["S-2:k1"])
        p = self.ziel(stories=[story("S-1"), story("S-2", aendert="docs/b.md", fachreviewer=[])], vererbt=("S-1", "S-2"))
        self.assertEqual([(e["code"], e["kennung"]) for e in self.rot("L7", "fachreviewer_fehlt", p)], [("fachreviewer_fehlt", "S-2:k1")])

    def test_r19_negativ_ohne_regel(self):
        self.assertEqual([e["kennung"] for e in self.rot("R-19", "fachregel_fehlt", self.ziel("unbekannt"))], ["Z-1:k1"])

    def test_r19_negativ_unmoegliches_review(self):
        self.rot("R-19", "fachreview_unmoeglich", self.ziel(stories=[story(aendert="go/paket.md")]))
        self.rot("R-19", "fachreview_unmoeglich", self.ziel(stories=[story(fachreviewer=[])]))
        verteilt = [story("S-1", fachreviewer=[]), story("S-2", aendert="go/paket.md")]  # Pfad und Fähigkeit nie an derselben Story
        self.rot("R-19", "fachreview_unmoeglich", self.ziel(stories=verteilt, vererbt=("S-1", "S-2")))

    def test_r19_negativ_nicht_vererbt(self):
        funde = self.rot("R-19", "fachreview_nicht_vererbt", self.ziel(stories=[story("S-1"), story("S-2")]))
        self.assertEqual([e["kennung"] for e in funde], ["S-2"])

    def test_r19_negativ_ohne_story_unter_dem_ziel(self):
        fremd = {"Z-1": "Z-1", "F-1": "Z-2", "S-1": "Z-2"}
        self.rot("R-19", "fachreview_ohne_story", self.ziel(zu_ziel=fremd))
        self.gruen("R-19", self.ziel(zu_ziel=fremd, zurueckgestellt=["Z-1:k1"]))


class Messakteur(Regelfall):
    """S-523 (H-16, L10): Wer den Eintrag erstellt oder das Kriterium gesetzt hat, misst es nicht."""

    def test_l10_wer_das_kriterium_setzt_misst_nicht(self):
        self.rot("L10", "misst_setzer", plan(kriterien=[kriterium(messakteure=["a1-po"])]))
        self.gruen("L10", plan(kriterien=[kriterium(messakteure=["qs-pruefer-1"])]))
        self.gruen("L10", plan(kriterien=[kriterium(messakteure=[])]))  # die Plattform misst

    def test_l10_keine_ausnahme_fuer_den_e_po(self):
        self.rot("L10", "misst_setzer", plan(kriterien=[kriterium("F-1", ebene="feature", gesetzt_von="einheit-a-po", messakteure=["einheit-a-po"])]))


def eingeschaltet(*regeln):
    """Testdaten mit diesen Regeln aus `planlinter.SCHALTBAR` an."""
    daten = testdaten()
    daten["schalter"].update({r: "an" for r in regeln})
    return daten


class Schaltbar(Regelfall):
    """S-526 (R-20) und der eigene Schalter je Regel."""

    def funde(self, regel, p, daten=None):
        return [(e["kennung"], e["code"]) for e in planlinter.einwaende(p, daten or eingeschaltet(regel)) if e["regel"] == regel]

    def test_r20_story_zu_gross_negativ(self):
        fund = self.rot("R-20", "zu_gross", plan([story(eigene_kriterien=SECHS)]), eingeschaltet("R-20"))[0]
        self.assertEqual((fund["kennung"], fund["text"]), ("S-1", "6 eigene Kriterien, höchstens 5; Teilungsvorschlag: 2 Stories, Kriterien k1, k3, k5; k2, k4, k6"))
        ohne_feld = {k: v for k, v in story().items() if k != "eigene_kriterien"}
        self.rot("R-20", "kriterien_unbekannt", plan([ohne_feld]), eingeschaltet("R-20"))
        ohne = eingeschaltet("R-20")
        ohne["l8"]["grenze_usd"] = {}
        self.rot("R-20", "zu_gross", plan([story(eigene_kriterien=SECHS)]), ohne)

    def test_r20_story_im_laufbudget(self):
        self.assertEqual(self.funde("R-20", plan([story(eigene_kriterien=SECHS[:-1], kosten_usd=40.0)])), [])

    def test_ausgeschaltet_prueft_die_regel_nicht_und_braucht_keine_schwere(self):
        daten = testdaten()
        for zeile in daten["regeln"]:
            if zeile["regel"] in planlinter.SCHALTBAR:
                zeile["schwere"] = ""
        self.assertEqual(planlinter.strukturfehler(daten), [])
        self.assertEqual(self.funde("R-20", plan([story(kosten_usd=4.5, eigene_kriterien=SECHS)]), daten), [])
        self.rot("L8", "zu_gross", plan([story(kosten_usd=4.5)]))

    def test_eingeschaltet_ohne_schwere_ist_ungueltig(self):
        for regel in planlinter.SCHALTBAR:
            daten = eingeschaltet(regel)
            next(z for z in daten["regeln"] if z["regel"] == regel)["schwere"] = ""
            self.assertIn(f"{regel}: schwere_fehlt", planlinter.strukturfehler(daten))

    def test_ausgeliefert_ist_jede_schaltbare_regel_an(self):
        self.assertEqual(planlinter.laden()["schalter"], {r: "an" for r in planlinter.SCHALTBAR})
        self.assertLessEqual(set(planlinter.SCHALTBAR), set(planlinter.REGELN))

    def test_schalter_fehlt_oder_unbekannt_ist_ungueltig(self):
        for wert in ({}, None, {r: "ja" for r in planlinter.SCHALTBAR}, {**testdaten()["schalter"], "L1": "aus"}):
            with self.subTest(wert=wert):
                self.assertEqual(planlinter.strukturfehler({**testdaten(), "schalter": wert}), ["schalter: form_ungueltig"])

    def test_nur_beim_start_eingeschaltete_regeln_gelten(self):
        gross = plan([story(eigene_kriterien=SECHS)])
        self.assertEqual(self.funde("R-20", {**gross, "regeln_an": []}), [])
        self.assertEqual(self.funde("R-20", {**gross, "regeln_an": ["R-20"]}), [("S-1", "zu_gross")])

    def test_s526_befund_r20_haengt_an_den_kriterien_nicht_an_kosten_usd(self):
        """Befund 1 und 2: R-20 rechnet aus der vorhandenen Grenze, nicht aus kosten_usd und grenze_usd; L8 bleibt die Regel der Schätzung in USD."""
        beide = eingeschaltet("R-20")
        im_budget_zu_gross = plan([story(kosten_usd=1.0, eigene_kriterien=SECHS)])
        self.assertEqual(self.funde("R-20", im_budget_zu_gross, beide), [("S-1", "zu_gross")])
        self.assertEqual(self.funde("L8", im_budget_zu_gross, beide), [])
        ueber_budget_klein = plan([story(kosten_usd=40.0)])
        self.assertEqual(self.funde("R-20", ueber_budget_klein, beide), [])
        self.assertEqual(self.funde("L8", ueber_budget_klein, beide), [("S-1", "zu_gross")])
        ohne_grenze = eingeschaltet("R-20")
        ohne_grenze["l8"]["grenze_usd"] = {}
        self.assertEqual(self.funde("R-20", plan(), ohne_grenze), [], "ohne Grenzwert in USD meldet R-20 kein grenze_fehlt")

    def test_s526_befund_r20_und_l8_melden_nicht_dasselbe_doppelt(self):
        """Befund 1: Eingeschaltet kam jeder Einwand von L8 ein zweites Mal als R-20."""
        p = plan([story(kosten_usd=4.5, eigene_kriterien=SECHS)])
        funde = [(e["code"], e["kennung"], e["text"]) for e in planlinter.einwaende(p, eingeschaltet("R-20")) if e["regel"] in ("L8", "R-20")]
        self.assertEqual(len(funde), 2)
        self.assertEqual(len(set(funde)), 2, funde)
        self.assertEqual([(e["regel"], e["text"].split(";")[0]) for e in planlinter.einwaende(p, eingeschaltet("R-20")) if e["regel"] == "R-20"],
                         [("R-20", "6 eigene Kriterien, höchstens 5")])

    def test_wert_der_planung(self):
        alle = list(planlinter.SCHALTBAR)
        for wert, regeln in (("alt", []), ("R-20", ["R-20"]), ("pflicht", alle), ("", alle), (None, alle), ("R-20,R-99", alle)):
            self.assertEqual(planlinter.regeln_der_planung(wert), regeln, wert)
        for daten, wert in ((testdaten(), "alt"), (eingeschaltet("R-20"), "R-20"), ({}, "pflicht"), ([], "pflicht")):
            with mock.patch.object(planlinter, "laden", return_value=daten):
                self.assertEqual(planlinter.neue_planung_regeln(), wert)


REGISTER = """# Inhalte

| Träger | Stories | Quelle | Definition |
|---|---|---|---|
| R-20 | S-526 | a.md:1 | / R-20 / Story zu groß / |
| ON-k11 Teil 1 | S-601 | a.md:2 | Paket-Linter |
| M-1-Rest | S-532 | a.md:3 | Rest |
| G-1 | S-1 | a.md:4 | |
| k10-Vorb | S-576 | a.md:5 | Vorbereitung
  - Folgezeile |
| G-5 | S-519 | a.md:6 | Rückwärts |
| A-04 | S-465 | a.md:7 | Rückgabe-Codes |
| A-k23 Teil 1 | S-1 | a.md:8 | Teil |
| FV-1 | S-1 | a.md:9 | Vorrang |
| FV-1-Rollen | S-1 | a.md:10 | Rollen |
| E-12 | S-413 | a.md:11 | Tabelle |
| MP-b | S-1 | a.md:12 | Muster |
| Release-E7 | S-1 | a.md:13 | Release |
| B-01 | S-1 | a.md:14 | |
| Z-39 | S-517 | a.md:15 | Ziel |
| b | S-610 | a.md:16 | Buchstabe |

Ohne definierende Stelle in den Quellen: N-5 Teil 1
"""


class TraegerTexte(Regelfall):
    """Regeln über die Texte (`planlinter_texte`) gegen ein Trägerregister von Hand."""

    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.ordner = Path(ordner.name)
        self.datei("REGISTER", "traegerregister.md", REGISTER)

    def datei(self, name, pfad, text):
        """`planlinter_texte.<name>` zeigt bis zum Ende des Tests auf diese Datei."""
        ziel = self.ordner / pfad
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text(text, encoding="utf-8")
        patch = mock.patch.object(planlinter_texte, name, ziel)
        patch.start()
        self.addCleanup(patch.stop)

    def funde(self, regel, p):
        return [(e["kennung"], e["code"]) for e in planlinter.einwaende(p, eingeschaltet(regel)) if e["regel"] == regel]


class P1(TraegerTexte):
    """S-629 (Planprüfung P-1)."""

    def test_p1_traeger_aufloesen(self):
        p = plan([story(was="Regel R-20 (Träger R-20, ON-k11 Teil 1; M-1-Rest, k10-Vorb)")], [kriterium(messbar="G-5-Regel nach k10-faehigkeiten.yaml, k1, T-PO, B-k4")])
        self.assertEqual(self.funde("P-1", p), [])

    def test_p1_traeger_ohne_inhalt_negativ(self):
        p = plan([story(was="Träger H-5 und ON-k11")], [kriterium(messbar="nach G-1 und N-5 Teil 1"), kriterium("F-1", ebene="feature", messbar="Z36-k3"),
                                                        kriterium("Z-1", ebene="ziel", messbar="H-99")])
        p["features"][0]["was"] = "SV-07"
        funde = self.rot("P-1", "traeger_ohne_inhalt", p, eingeschaltet("P-1"))
        self.assertEqual([(e["kennung"], e["text"].split()[0]) for e in funde],
                         [("F-1", "SV-07"), ("S-1", "H-5"), ("S-1", "ON-k11"), ("S-1:k1", "G-1"), ("S-1:k1", "N-5"), ("F-1:k1", "Z36-k3")])
        self.assertEqual({e["code"] for e in funde}, {"traeger_ohne_inhalt"})

    def test_p1_jede_kennungsform_wird_erkannt(self):
        formen = ["H-9", "H-k10-Regel", "G-9", "D-9", "T-9", "KA-Go", "SV-3.3", "R-9", "R-11b", "RN-9", "ON-k9", "k2-Z1.5-1.8", "M-9", "N-9", "Q-Begriff-Topf", "Z36-was-1"]
        for form in formen:
            with self.subTest(form=form):
                self.assertEqual([k for _, _, k in planlinter_texte.kennungen(f"nach {form}.")], [form])
                self.assertEqual(self.funde("P-1", plan([story(was=f"({form})")])), [("S-1", "traeger_ohne_inhalt")])

    def test_p1_register_unlesbar_oder_leer_wird_verweigert(self):
        for text in (None, "# leer\n"):
            (self.ordner / "traegerregister.md").unlink() if text is None else (self.ordner / "traegerregister.md").write_text(text, encoding="utf-8")
            with self.subTest(text=text), self.assertRaises(kern.Verweigert) as fang:
                planlinter.einwaende(plan(), eingeschaltet("P-1"))
            self.assertEqual(fang.exception.grund, "planlinter_ungueltig")


KATALOG = """# Testkatalog

| T | Szenario | Soll | Testknoten |
|---|----------|------|------------|
| T-1 | Kreis | Weigerung | tests/test_x.py::Klasse::test_da |
| T-2 | Kreis | Weigerung | plattformen/tests/test_x.py::Klasse::test_fehlt |
| T-3 |  | Weigerung | tests/test_x.py::Klasse::test_da |
| T-4 | Kreis | | tests/test_x.py::Klasse::test_da |
| T-5 | Kreis | Weigerung | fehlt |
| T-6, T-7 | Kreis | Weigerung | ::Klasse, ::test_da, ::Klasse::test_d* |

| T | Test | Erwartung |
|---|------|-----------|
| T-8 | tests/test_x.py::Klasse::test_da | ohne Spalte Szenario |

| T | Fall | Erwartung | Stand |
|---|------|-----------|-------|
| T-9 | Kreis | Weigerung | Stub: plattformen/tests/test_x.py::Klasse::test_da (S-1) |
"""


class P2(TraegerTexte):
    """S-630 (Planprüfung P-2)."""

    def setUp(self):
        super().setUp()
        self.datei("KATALOG", "plattformen/TESTKATALOG.md", KATALOG)
        (self.ordner / "plattformen/tests").mkdir()
        (self.ordner / "plattformen/tests/test_x.py").write_text("class Klasse:\n    def test_da(self):\n        pass\n", encoding="utf-8")

    def p(self, was, andere=None):
        return plan([story(was=was)], alle_stories={"S-1": [was], **(andere or {})})

    def test_p2_testkatalog(self):
        for t in ("T-1", "T-2", "T-6", "T-7", "T-9"):
            with self.subTest(t=t):
                self.assertEqual(self.funde("P-2", self.p(f"Träger {t}", {"S-2": [f"nutzt {t}"]})), [])
        for was in ("Regression T-1", "Regressionen T-1 und T-6, T-9"):
            with self.subTest(was=was):
                self.assertEqual(self.funde("P-2", self.p(was, {"S-2": ["Träger T-1"]} if was == "Regression T-1" else None)), [])

    def test_p2_testkatalog_negativ(self):
        for t in ("T-3", "T-4", "T-5", "T-8", "T-99"):
            with self.subTest(t=t):
                self.assertEqual(self.funde("P-2", self.p(f"Träger {t}")), [("S-1", "test_ohne_eintrag")])
        for p in (self.p("nutzt T-1"), self.p("T-1", {"S-2": ["T-1"]}), self.p("Regression T-2"), self.p("Regression T-2", {"S-2": ["T-2"]})):
            self.assertEqual(self.funde("P-2", p), [("S-1", "test_ohne_bauende_story")])
        self.rot("P-2", "test_ohne_eintrag", self.p("T-99"), eingeschaltet("P-2"))
        self.rot("P-2", "test_ohne_bauende_story", self.p("nutzt T-1"), eingeschaltet("P-2"))

    def test_p2_kriterien_und_features_zaehlen_mit(self):
        p = plan(kriterien=[kriterium(messbar="T-98")], alle_stories={"S-1": ["T-98"]})
        p["features"][0]["was"] = "T-99"
        self.assertEqual(self.funde("P-2", p), [("S-1:k1", "test_ohne_eintrag"), ("F-1", "test_ohne_eintrag"), ("F-1", "test_ohne_bauende_story")])

    def test_p2_mehrwortige_traeger_in_der_aufzaehlung(self):
        self.assertEqual(self.funde("P-2", self.p("nutzt ON-k11 Teil 1, T-1")), [("S-1", "test_ohne_bauende_story")])
        self.assertEqual(self.funde("P-2", self.p("nutzt A-k23 Teil 1 und T-1", {"S-2": ["Träger T-1"]})), [])
        self.assertEqual(self.funde("P-2", self.p("Regression ON-k11 Teil 1, T-1")), [])
        self.assertEqual(self.funde("P-2", self.p("Träger ON-k11 Teil 1, T-1")), [])

    def test_p2_register_unlesbar_wird_verweigert(self):
        (self.ordner / "traegerregister.md").unlink()
        with self.assertRaises(kern.Verweigert) as fang:
            planlinter.einwaende(self.p("T-1"), eingeschaltet("P-2"))
        self.assertEqual(fang.exception.grund, "planlinter_ungueltig")

    def test_p2_katalog_unlesbar_wird_verweigert(self):
        (self.ordner / "plattformen/TESTKATALOG.md").unlink()
        with self.assertRaises(kern.Verweigert) as fang:
            planlinter.einwaende(self.p("T-1"), eingeschaltet("P-2"))
        self.assertEqual(fang.exception.grund, "planlinter_ungueltig")

    def test_nennungen(self):
        self.assertEqual(planlinter_texte.nennungen("Träger R-1, G-2; nutzt R-3, G-4 und H-5. R-6 benutzt R-7; Regressionen T-1 und T-2; T-3 nutzt nicht T-4"),
                         [("R-1", "bau"), ("G-2", "bau"), ("R-3", "nutzt"), ("G-4", "nutzt"), ("H-5", "nutzt"), ("R-6", "bau"), ("R-7", "bau"),
                          ("T-1", "regression"), ("T-2", "regression"), ("T-3", "bau"), ("T-4", "bau")])


class P3(TraegerTexte):
    """S-631 (Planprüfung P-3)."""

    def p(self, was, andere=None):
        return plan([story(was=was)], alle_stories={"S-1": [was], **(andere or {})})

    def test_p3_zuordnung(self):
        for was, andere in (("Träger R-20", {}), ("Träger R-20", {"S-2": ["nutzt R-20"], "S-9": ["nutzt G-5 und R-20"]}), ("nutzt R-20", {"S-9": ["Träger R-20"]}),
                            ("Träger ON-k11 Teil 1", {"S-2": ["Träger ON-k11 Teil 2"]}), ("ohne Träger", {}), ("R-20, noch einmal R-20 und nutzt R-20", {})):
            with self.subTest(was=was, andere=andere):
                self.assertEqual(self.funde("P-3", self.p(was, andere)), [])

    def test_p3_zuordnung_negativ(self):
        doppelt, ohne = self.p("Träger R-20", {"S-2": ["auch R-20"]}), self.p("nutzt R-20", {"S-2": ["nutzt R-20"]})
        self.assertEqual(self.funde("P-3", doppelt), [("S-1", "traeger_doppelt")])
        self.assertEqual(self.funde("P-3", ohne), [("S-1", "traeger_ohne_story")])
        self.assertIn("S-1, S-2", self.rot("P-3", "traeger_doppelt", doppelt, eingeschaltet("P-3"))[0]["text"])
        self.rot("P-3", "traeger_ohne_story", ohne, eingeschaltet("P-3"))

    def test_p3_traeger_nur_am_feature_hat_keine_story(self):
        p = self.p("Story")
        p["features"][0]["was"] = "Träger G-5"
        self.assertEqual(self.funde("P-3", p), [("F-1", "traeger_ohne_story")])

    def test_p3_jeder_traeger_des_registers(self):
        for t in ("A-04", "A-k23 Teil 1", "FV-1", "FV-1-Rollen", "E-12", "MP-b", "Release-E7", "B-01"):
            with self.subTest(t=t):
                self.assertEqual(self.funde("P-3", self.p(f"Träger {t}")), [])
                self.assertEqual(self.funde("P-3", self.p(f"Träger {t}", {"S-2": [f"Träger {t}"]})), [("S-1", "traeger_doppelt")])
                self.assertEqual(self.funde("P-3", self.p(f"nutzt {t}")), [("S-1", "traeger_ohne_story")])
        self.assertEqual(self.funde("P-3", self.p("Z-39, a und b, FV-10, MP-b.json, XA-04", {"S-2": ["Z-39, b"]})), [])
        self.assertEqual(self.funde("P-1", self.p("Träger B-01")), [])  # keine Form der Vorgabe zu P-1

    def test_p3_gemischte_aufzaehlung_bleibt_nutzt(self):
        for was in ("nutzt A-04, R-20", "nutzt B-k4, R-20", "nutzt G-5, B-k4 und X-01 Teil 2, R-20", "nutzt die Träger S-518 / R-20", "nutzt G-5 Teil, R-20"):
            with self.subTest(was=was):
                self.assertIn(("R-20", "nutzt"), planlinter_texte.nennungen(was, planlinter_texte.register()))
                self.assertIn(("S-1", "traeger_ohne_story"), self.funde("P-3", self.p(was)))
        for was in ("nutzt B-k4; Träger R-20", "nutzt B-k4. R-20", "nutzt den Automaten, R-20", "nutzt B-k4 für R-20"):
            with self.subTest(was=was):
                self.assertIn(("R-20", "bau"), planlinter_texte.nennungen(was, planlinter_texte.register()))

    def test_p3_t_nummern_gehoeren_p2(self):
        self.assertEqual(self.funde("P-3", self.p("T-1", {"S-2": ["T-1"]})), [])


class P6(Regelfall):
    """S-634 (Planprüfung P-6)."""
    VERSTOESSE = [
        ("Funde mehrerer Prüfstufen gehen in derselben Runde zurück.", "Funde mehrerer Prüfstufen in derselben Runde"),
        ("Die Funde zweier Pruefstufen stehen in einer Runde", "Funde mehrerer Prüfstufen in derselben Runde"),
        ("Vor dem Einspielen läuft ein paralleler Messlauf.", "paralleler Messlauf vor dem Einspielen"),
        ("Zwei Messläufe laufen parallel vor dem Einspielen", "paralleler Messlauf vor dem Einspielen"),
        ("Gemessen am Commit 1447ce3.", "fester Commit 1447ce3"),
        ("Stand 3d4ce3cb662ed392806e3fdabb1206de1e6338ff gilt", "fester Commit 3d4ce3cb662ed392806e3fdabb1206de1e6338ff"),
        ("am Commit 1234567", "fester Commit 1234567"),
        ("Commit: 1234567", "fester Commit 1234567"),
        ("Commit „1234567“", "fester Commit 1234567"),
        ("Commit-Hash `abcdefa`", "fester Commit abcdefa"),
        ("Stand 1447CE3 gilt", "fester Commit 1447CE3"),
        ("Messläufe laufen vor dem Einspielen parallel", "paralleler Messlauf vor dem Einspielen"),
        ("Vor dem Einspielen laufen die Messläufe der Suiten org-plattform und org-modell parallel", "paralleler Messlauf vor dem Einspielen"),
        ("Parallel laufen vor dem Einspielen drei Messläufe", "paralleler Messlauf vor dem Einspielen"),
        ("Vor dem Einspielen parallele org-plattform-Messläufe", "paralleler Messlauf vor dem Einspielen"),
        ("Kein Messlauf wartet vor dem Einspielen, die Messläufe laufen parallel", "paralleler Messlauf vor dem Einspielen"),
        ("Ein paralleler Messlauf\nvor dem Einspielen", "paralleler Messlauf vor dem Einspielen"),
        ("Funde mehrerer Prüfstufen\nin derselben Runde", "Funde mehrerer Prüfstufen in derselben Runde"),
        ("Es gilt die feste Liste des Architekten. Siehe auch liste.md", "feste Liste ohne Datei"),
        ("nach der festen Ausnahmeliste", "feste Liste ohne Datei"),
        ("Pflichttests k10-* sind grün", "offene Platzhalterliste k10-*"),
        ("alle k13-*.", "offene Platzhalterliste k13-*"),
    ]

    def funde(self, p):
        return [(e["kennung"], e["text"]) for e in planlinter.einwaende(p, eingeschaltet("P-6")) if e["regel"] == "P-6"]

    def test_p6_ablaufregeln(self):
        for text in ("Keine Funde mehrerer Prüfstufen in derselben Runde", "Funde mehrerer Prüfstufen in getrennten Runden", "kein paralleler Messlauf vor dem Einspielen",
                     "Nach dem Einspielen laufen parallele Messläufe", "am berichteten Commit", "Die feste Liste steht in plattformen/liste-s16.md", "keine feste Liste",
                     "sha256 54e1b5f7992035b2e06c854eefa069cfd0fb21d1c3941f528c1f5f85fb7a4638", "nach plattformen/test-*.py und test_g5_*", "k10-Vorb", "am 20261201",
                     "Es gilt die feste Liste\nin plattformen/liste.md", "- Funde mehrerer Prüfstufen\n- in derselben Runde", "Ein paralleler Messlauf\n\nvor dem Einspielen",
                     "Messläufe laufen vor dem Einspielen nicht parallel", "Messläufe laufen vor dem Einspielen nacheinander statt parallel",
                     "Vor dem Einspielen läuft parallel kein Messlauf", "Keine Messläufe laufen vor dem Einspielen parallel"):
            with self.subTest(text=text):
                self.assertEqual(self.funde(plan([story(was=text)], [kriterium(messbar=text)])), [])

    def test_p6_ablauf_widerspruch_negativ(self):
        for text, wort in self.VERSTOESSE:
            with self.subTest(text=text):
                self.assertEqual(self.funde(plan([story(was=text)])), [("S-1", wort)])
                self.assertEqual(self.funde(plan(kriterien=[kriterium(messbar=text)])), [("S-1:k1", wort)])
                self.rot("P-6", "ablauf_widerspruch", plan([story(was=text)]), eingeschaltet("P-6"))

    def test_p6_jedes_textfeld_und_das_feature(self):
        for feld in ("was", "wozu", "konsequenz", "qualitaet"):
            self.assertEqual(self.funde(plan([story(**{feld: "k10-*"})])), [("S-1", "offene Platzhalterliste k10-*")])
        p = plan(kriterien=[kriterium(messung="k10-*"), kriterium("Z-1", ebene="ziel", messbar="k10-*")])
        p["features"][0]["was"] = "k13-*"
        self.assertEqual(self.funde(p), [("F-1", "offene Platzhalterliste k13-*"), ("S-1:k1", "offene Platzhalterliste k10-*")])


class GruenderFelder(Regelfall):
    """S-632 (Planprüfung P-4): Werte der Klasse A setzt der Gründer."""
    FELDER = {"stufe": "das Feld stufe", "vertretung": "das Feld vertretung", "k2-Datei": "den k2-Hash", "Budgetwerte": "das Zielbudget",
              "unumstoesslich.yaml": "unumstoesslich.yaml", "Daueraufträge": "die Daueraufträge"}
    WERTE = {"stufe": "Stufe L2", "vertretung": "Vertretung S1", "k2-Datei": "k2_hash.txt gleich " + "a" * 64, "Budgetwerte": "Zielbudget 500",
             "unumstoesslich.yaml": "unumstoesslich.yaml hat 12 Regeln", "Daueraufträge": "Dauerauftrag bis 60 EUR"}

    def k(self, text, werte_von="gruender", **anders):
        return plan(kriterien=[kriterium(messbar=text, werte_von=werte_von, **anders)])

    def test_p4_gruenderfelder(self):
        self.assertEqual([name for name, _, _ in planlinter.GRUENDER_FELDER], list(self.FELDER))
        for name, nennung in self.FELDER.items():
            for text in (f"Struktur für {nennung} steht", f"Vorschlag für {nennung} mit der Lücke „Gründer setzt“", f"Vorschlag fuer {nennung}: Gruender setzt"):
                with self.subTest(feld=name, text=text):
                    self.assertEqual(planlinter.gruender_felder(text), [(name, False)])
                    self.gruen("P-4", self.k(text))
        for text in ("Test grün", "Muss: Stufe des Messplans steht", "Die Vertretung des T-AM meldet sich"):
            self.gruen("P-4", self.k(text, werte_von=""))
        self.gruen("P-4", self.k("Struktur zum Zielbudget nach Z-39 und DA-1 steht"))  # eine Kennung ist kein Wert

    def test_p4_gruenderwert_negativ(self):
        for name, nennung in self.FELDER.items():
            with self.subTest(feld=name):
                funde = self.rot("P-4", "gruenderwert_im_kriterium", self.k(f"Struktur für {nennung} steht", werte_von=""))
                self.assertEqual(len(funde), 1)
                self.rot("P-4", "gruenderwert_im_kriterium", self.k(f"Alles zu {nennung} ist gesetzt"))
                self.rot("P-4", "gruenderwert_im_kriterium", self.k(f"Vorschlag für {nennung} liegt vor"))
                self.rot("P-4", "gruenderwert_im_kriterium", self.k(f"Struktur: {self.WERTE[name]}"))
                self.rot("P-4", "gruenderwert_im_kriterium", self.k(f"Vorschlag, Gründer setzt: {self.WERTE[name]}"))
        self.rot("P-4", "gruenderwert_im_kriterium", self.k("Das Zielbudget ist gesetzt", werte_von="architekt"))
        ohne = plan(kriterien=[kriterium(messbar="Struktur zum Zielbudget")])
        self.assertNotIn("werte_von", ohne["kriterien"][0])
        self.rot("P-4", "gruenderwert_im_kriterium", ohne)

    def test_p4_stufe_und_vertretung_in_freier_stellung(self):
        for text in ("Stufe der Einheit O ist auf L2 gesetzt", "Die Stufe ist L2", "Stufe der Einheit O ist festgelegt", "Die Stufen stehen", "L2 ist die Stufe",
                     "Die Stufe des Messplans ist L2"):
            with self.subTest(text=text):
                self.assertEqual([name for name, _ in planlinter.gruender_felder(text)], ["stufe"])
                self.rot("P-4", "gruenderwert_im_kriterium", self.k(text, werte_von=""))
                self.rot("P-4", "gruenderwert_im_kriterium", self.k(text))
        for text in ("Vertretung auf S1 gesetzt", "Die Vertretung steht", "Die Vertretung des T-AM ist S1"):
            with self.subTest(text=text):
                self.assertEqual([name for name, _ in planlinter.gruender_felder(text)], ["vertretung"])
                self.rot("P-4", "gruenderwert_im_kriterium", self.k(text))

    def test_p4_struktur_irgendwo_im_text_genuegt_nicht(self):
        for text in ("Die Struktur steht und die Daueraufträge sind gesetzt", "Die Struktur steht, das Zielbudget auch", "Die Struktur steht. Das Zielbudget steht.",
                     "Struktur für das Zielbudget steht und die Daueraufträge stehen", "Das Zielbudget steht, Struktur für den Plan auch",
                     "Struktur für das Zielbudget steht und alles ist festgelegt"):
            with self.subTest(text=text):
                self.rot("P-4", "gruenderwert_im_kriterium", self.k(text))
        self.gruen("P-4", self.k("Struktur für das Zielbudget steht, Struktur für die Daueraufträge auch"))

    def test_p4_wert_auf_jeder_seite_und_als_wort(self):
        for text in ("Struktur: 500 als Zielbudget", "Struktur mit 500 für das Zielbudget", "Struktur für das Zielbudget: fünfhundert", "Struktur für die k2-Datei mit 7 Zeilen",
                     "Struktur für das Zielbudget, EUR-500", "Struktur für das Feld stufe: zwei"):
            with self.subTest(text=text):
                self.assertTrue(planlinter.gruender_felder(text)[0][1])
                self.rot("P-4", "gruenderwert_im_kriterium", self.k(text))

    def test_p4_jeder_teilsatz_bindet_sein_feld(self):
        for text in ("Struktur für den Plan steht und Daueraufträge stehen", "Struktur für den Plan steht sowie Daueraufträge sind hinterlegt",
                     "Struktur im Plan ist da und beide Daueraufträge laufen", "Struktur für den Plan – Daueraufträge sind erteilt",
                     "Struktur für den Plan steht und DA-1 steht", "Struktur für den Plan: Daueraufträge stehen"):
            with self.subTest(text=text):
                self.rot("P-4", "gruenderwert_im_kriterium", self.k(text))

    def test_p4_wert_im_folgesatz_und_ein_euro(self):
        for text in ("Struktur für das Zielbudget steht. Es beträgt 500.", "Struktur für das Zielbudget: ein Euro"):
            with self.subTest(text=text):
                self.assertTrue(planlinter.gruender_felder(text)[0][1])
                self.rot("P-4", "gruenderwert_im_kriterium", self.k(text))
        self.gruen("P-4", self.k("Struktur für das Zielbudget steht. Test mit 5 Fällen grün."))

    def test_p4_auch_die_messvorschrift(self):
        self.rot("P-4", "gruenderwert_im_kriterium", self.k("Struktur steht", werte_von="", messung='{"regel": "budget"}'))


class Voraussetzungen(Regelfall):
    """S-633 (Planprüfung P-5): `braucht` gegen das Gerüst und `erzeugt` der Vorgängerinnen. Das Gerüst steht hier in einem eigenen Ordner."""
    NEU = {"verb": "backlog.gibt_es_noch_nicht", "code": "code_noch_nicht_da", "pfad": "plattformen/neu.py", "testknoten": "plattformen/tests/test_neu.py::test_x"}

    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        wurzel = Path(ordner.name)
        for pfad, text in (("plattformen/alt.py", 'GRUND = "code_schon_da"\n# code_im_kommentar\n'), ("model/verben.yaml", "codes:\n  - task.alt.da\n  # - code_aus_yaml\n"),
                           ("plattformen/tests/test_alt.py", "class Alt:\n    def test_a(self):\n        pass\n")):
            (wurzel / pfad).parent.mkdir(parents=True, exist_ok=True)
            (wurzel / pfad).write_text(text, encoding="utf-8")
        patch = mock.patch.object(planlinter, "GERUEST", wurzel)
        patch.start()
        self.addCleanup(patch.stop)

    def p(self, braucht, erzeugt="keine", kanten=("S-1",), etappen=(1, 1), **anders):
        """S-2 braucht etwas, S-1 liefert; `etappen` von S-1 und S-2."""
        return plan([story("S-1"), story("S-2", braucht=braucht)], etappe={"F-1": 1, "S-1": etappen[0], "S-2": etappen[1]}, lieferungen={
            "S-1": {"erzeugt": erzeugt, "etappe": etappen[0], "release": False, "kanten": []},
            "S-2": {"erzeugt": "keine", "etappe": etappen[1], "release": False, "kanten": list(kanten)}, **anders})

    def test_p5_voraussetzungen(self):
        for da in ("keine", "backlog.kriterium_setzen", "code_schon_da", "task.alt.da", "plattformen/alt.py", "plattformen/tests/", "plattformen/*.py",
                   "plattformen/tests/test_alt.py::Alt::test_a", "plattformen/tests/test_alt.py::Alt::test_a[x]", "test_a", "code_schon_da; plattformen/alt.py"):
            with self.subTest(da=da):
                self.gruen("P-5", self.p(da, kanten=()))
        for wert in self.NEU.values():
            with self.subTest(wert=wert):
                self.gruen("P-5", self.p(wert, erzeugt=f"keines; {wert}"))
        self.gruen("P-5", self.p("plattformen/neu.py", erzeugt="plattformen/"))
        self.gruen("P-5", self.p("S-1"))  # eine Kennung prüft L2

    def test_p5_voraussetzung_fehlt_negativ(self):
        for wert in self.NEU.values():
            with self.subTest(wert=wert):
                self.assertEqual([e["kennung"] for e in self.rot("P-5", "voraussetzung_fehlt", self.p(wert))], ["S-2"])
                self.rot("P-5", "voraussetzung_fehlt", self.p(wert, erzeugt=wert, kanten=()))  # liefert, aber ohne Kante
        for wert in ("code_im_kommentar", "code_aus_yaml", "/etc/hosts", "../plattformen/alt.py", "~/x.py", "plattformen/tests/test_alt.py::Alt::test_b",
                     "der neue Dienst", "plattformen/alt.py und mehr"):
            with self.subTest(wert=wert):
                self.rot("P-5", "voraussetzung_fehlt", self.p(wert))
        self.rot("P-5", "voraussetzung_fehlt", self.p("der neue Dienst", erzeugt="der neue Dienst"))  # unklar ist nie geliefert

    def test_p5_unbekannte_oder_spaetere_etappe_ist_eine_luecke(self):
        wert = self.NEU["code"]
        self.gruen("P-5", self.p(wert, wert, etappen=(2, 2)))
        for etappen in ((0, 0), (1, 0), (0, 1), (2, 1)):
            with self.subTest(etappen=etappen):
                self.rot("P-5", "voraussetzung_fehlt", self.p(wert, wert, etappen=etappen))

    def test_p5_einspielen_zwischen_den_etappen(self):
        wert = self.NEU["code"]
        release = {"S-9": {"erzeugt": "keine", "etappe": 1, "release": True, "kanten": ["S-1"]}}
        self.rot("P-5", "voraussetzung_fehlt", self.p(wert, wert, etappen=(1, 2)))  # direkte Kante, aber kein Einspielen
        self.gruen("P-5", self.p(wert, wert, kanten=("S-9",), etappen=(1, 2), **release))
        self.gruen("P-5", self.p(wert, wert, kanten=("S-1", "S-9"), etappen=(1, 2), **release))
        self.rot("P-5", "voraussetzung_fehlt", self.p(wert, wert, kanten=("S-1",), etappen=(1, 2), **release))  # die Release-Story liegt nicht vor S-2
        for anders in ({"kanten": []}, {"etappe": 2}, {"release": False}):
            with self.subTest(anders=anders):
                self.rot("P-5", "voraussetzung_fehlt", self.p(wert, wert, kanten=("S-1", "S-9"), etappen=(1, 2), **{"S-9": {**release["S-9"], **anders}}))


class Daten(unittest.TestCase):
    def ungueltig(self, daten, *fehler):
        with self.assertRaises(kern.Verweigert) as fang:
            planlinter.daten_pruefen(daten)
        self.assertEqual(fang.exception.grund, "planlinter_ungueltig")
        for f in fehler:
            self.assertIn(f, fang.exception.daten["fehler"])

    def test_ausgelieferte_daten_sind_an_mit_startwerten(self):
        daten = planlinter.laden()
        self.assertEqual((daten["tor"], daten["schweren"], daten["l8"]["grenze_usd"]), ("aus", ["hoch", "mittel"], {"T-UT": 20.0}))  # tor aus: Gruenders Entscheidung 20.12. (AS-598, N-11851, DA-3)
        self.assertEqual({z["schwere"] for z in daten["regeln"]}, {"hoch"})
        self.assertLessEqual({f"L{n}" for n in range(1, 11)}, {z["regel"] for z in daten["regeln"]})
        self.assertEqual(planlinter.strukturfehler(daten), [])

    def test_gueltige_testdaten(self):
        self.assertEqual(planlinter.strukturfehler(testdaten()), [])

    def test_jeder_verstoss_wird_verweigert(self):
        faelle = [
            (lambda d: d.pop("l8"), "struktur: abschnitte_ungueltig"),
            (lambda d: d.update(version=True), "version: unbekannt"),
            (lambda d: d.update(tor="vielleicht"), "tor: unbekannt"),
            (lambda d: d.update(schweren=[]), "schweren: nicht_gesetzt"),
            (lambda d: d.update(regeln=[{}]), "regeln: form_ungueltig"),
            (lambda d: d["regeln"].pop(0), "L1: zeile_fehlt"),
            (lambda d: d["regeln"].append(dict(d["regeln"][0])), "L1: doppelt"),
            (lambda d: d["regeln"].append({**d["regeln"][0], "regel": "L99"}), "L99: ohne_prueffunktion"),
            (lambda d: d["regeln"][1].update(schwere=""), "L2: schwere_fehlt"),
            (lambda d: d["regeln"][1].update(schwere="fremd"), "L2: schwere_fehlt"),
            (lambda d: d["regeln"][1].update(version=0), "L2: version_ungueltig"),
            (lambda d: d["regeln"][1].update(quelle=" "), "L2: quelle_fehlt"),
            (lambda d: d["l8"].update(grenze_usd={"T-UT": 0}), "l8: form_ungueltig"),
        ]
        for aendern, fehler in faelle:
            daten = testdaten()
            aendern(daten)
            with self.subTest(fehler=fehler):
                self.ungueltig(daten, fehler)

    def test_unlesbare_datei(self):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "planlinter.json"
            for inhalt in ("{", json.dumps({"tor": "ja"}), json.dumps({"tor": ["aus"]}), json.dumps([])):
                pfad.write_text(inhalt, encoding="utf-8")
                with self.subTest(inhalt=inhalt), mock.patch.object(planlinter, "DATEI", pfad):
                    self.ungueltig(None)
                    with self.assertRaises(kern.Verweigert):
                        planlinter.schalter()
                    self.assertEqual(planlinter.neue_planung(), "pflicht")


class RS48Startwerte(unittest.TestCase):
    """RS-48 (F-188, F7): Schweren und L8-Grenze stehen als Startwerte des Architekten in der ausgelieferten Datei; Tor und Schalter bleiben aus."""

    def test_rs48_jede_regel_hat_eine_schwere(self):
        daten = planlinter.laden()
        self.assertEqual(daten["schweren"], ["hoch", "mittel"])
        ohne = [z["regel"] for z in daten["regeln"] if not isinstance(z["schwere"], str) or z["schwere"] not in daten["schweren"]]
        self.assertEqual(len(ohne), 0, ohne)
        self.assertEqual({z["regel"]: z["schwere"] for z in daten["regeln"]}, {z["regel"]: "hoch" for z in daten["regeln"]})
        namen = [z["regel"] for z in daten["regeln"]]
        for regel in (*planlinter.REGELN, *planlinter.BEFUNDREGELN):
            with self.subTest(regel=regel):
                self.assertEqual(namen.count(regel), 1)
        l8 = daten["l8"]
        self.assertEqual(l8["grenze_usd"], {"T-UT": 20.0})
        self.assertEqual(l8["grenze_usd"][l8["rolle"]], 20.0)
        self.assertEqual(l8["grenze_usd"][l8["rolle"]], backlog.DECKEL_USD)  # der Story-Deckel der Plattform ist die Quelle des Startwerts
        self.assertIn("RS-48", l8["quelle"])
        self.assertIn("änderbar durch Gruender", l8["quelle"])

    def test_rs48_ausgeliefert_gueltig_und_bereit_zum_einschalten(self):
        echt = planlinter.laden()
        fehler = planlinter.strukturfehler(echt)
        for verboten in ("schweren: nicht_gesetzt", "l8: form_ungueltig"):
            self.assertNotIn(verboten, fehler)
        self.assertEqual([f for f in fehler if f.endswith(": schwere_fehlt")], [])
        self.assertEqual(planlinter.neue_planung(), "alt")  # AS-598 (N-11851, DA-3): ausgeliefert ist das Tor aus, Gruenders Entscheidung 20.12.2026
        eingeschaltet = {**copy.deepcopy(echt), "tor": "an"}  # nur im Test
        with mock.patch.object(planlinter, "laden", return_value=eingeschaltet):
            self.assertEqual(planlinter.daten_pruefen(), eingeschaltet)
            self.assertEqual(planlinter.schalter(), "an")
            self.assertEqual(planlinter.neue_planung(), "pflicht")
        self.assertEqual(planlinter.neue_planung(), "alt")

    def test_rs48_tor_aus_und_schalter_sind_an(self):
        daten = planlinter.laden()
        self.assertEqual(daten["tor"], "aus")  # AS-598 (N-11851, DA-3), Gruenders Entscheidung 20.12.2026
        self.assertEqual(daten["schalter"], {r: "an" for r in planlinter.SCHALTBAR})
        self.assertEqual(daten["checkliste"], [])
        self.assertEqual(planlinter.neue_planung_regeln(), ",".join(planlinter.SCHALTBAR))
        self.assertEqual(planlinter.strukturfehler(daten), [])  # aus und mit den Startwerten gültig


class TorFall(FirmaTest):
    def mit(self, *regeln, tor="an"):
        """Daten und Prüffunktionen nur dieser Regeln, bis zum Ende des Tests."""
        for patch in (mock.patch.object(planlinter, "laden", return_value=testdaten(*regeln, tor=tor)), nur(*regeln), ohne_befundregeln(),
                      mock.patch.object(planlinter, "_graph", return_value={"knoten": [], "kanten": []})):  # der Graph ist nicht der Gegenstand
            patch.start()
            self.addCleanup(patch.stop)

    def antrag(self, p):
        with self.als("stabs-agent"):
            return freigabe.freigabe_anfragen("planung", "Planung", "Probe", "keines", "ablehnen", "Vorlage", {"planung": p})

    def vorlage(self):
        sid = self.story_bereit(freigeben=False)
        p = self.planung_von(sid)["id"]
        self.teams_fertig(p)
        return sid, p

    def kreis(self, sid):
        """Ein Weg an den Verben vorbei: Über sie entsteht kein Kreis."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', 't')", (sid, sid))


class Tor(TorFall):
    def test_t66_antrag_mit_kreis_wird_mit_regel_id_und_schwere_verweigert(self):
        self.mit("L1")
        sid, p = self.vorlage()
        self.assertEqual(self.planung_von(sid)["planlinter"], "pflicht")
        self.kreis(sid)
        daten = self.nein(self.antrag(p), "planlinter_verstoss")["daten"]
        self.assertEqual((daten["regel"], daten["schwere"]), ("L1", SCHWERE))
        self.assertEqual([(e["regel"], e["code"], e["kennung"]) for e in daten["einwaende"]], [("L1", "kreis", sid)])
        self.assertEqual(self.planung_von(sid)["status"], "vorlage")

    def test_antrag_und_freigabe_ohne_verstoss(self):
        self.mit("L1")
        sid, p = self.vorlage()
        self.planung_freigeben(p)
        self.assertEqual(self.planung_von(sid)["status"], "freigegeben")

    def test_wirkung_der_freigabe_verweigert(self):
        self.mit("L1")
        sid, p = self.vorlage()
        antrag = self.ok(self.antrag(p))["id"]
        self.kreis(sid)
        with self.als(None):
            antwort = self.nein(freigabe.erteilen(antrag, "gruender"), "planlinter_verstoss")
        self.assertEqual((antwort["daten"]["regel"], antwort["daten"]["schwere"]), ("L1", SCHWERE))
        self.assertEqual(self.planung_von(sid)["status"], "beantragt")

    def test_letztes_team_fertig_verweigert_und_die_planung_bleibt_in_teams(self):
        self.mit("L1")
        sid = self.story_bereit(freigeben=False)
        p = self.planung_von(sid)["id"]
        self.teams_schaetzen(p)
        self.kreis(sid)
        with self.als("a1-po"):
            antwort = self.nein(planung.team_fertig(p), "planlinter_verstoss")
        self.assertEqual(antwort["daten"]["regel"], "L1")
        self.assertEqual(self.planung_von(sid)["status"], "teams")

    def teams_schaetzen(self, p):
        termin = self.sitzung_einig(p)
        with kern.lesen() as db:
            sprints = [s["id"] for s in planung._sprints(db, p, "A1")]
        with self.als("a1-po"):
            for sprint in sprints:
                self.ok(planung.sprint_schaetzen(sprint, 1.0, termin))

    def test_ausgeschaltet_bekommt_die_neue_planung_alt_und_das_einschalten_trifft_sie_nicht(self):
        sid, p = self.vorlage()
        self.assertEqual(self.planung_von(sid)["planlinter"], "alt")
        self.kreis(sid)
        self.mit("L1")
        self.ok(self.antrag(p))

    def test_schalter_aus_nimmt_auch_eine_planung_mit_pflicht_aus(self):
        self.mit("L1")
        sid, p = self.vorlage()
        self.kreis(sid)
        with mock.patch.object(planlinter, "laden", return_value=testdaten("L1", tor="aus")):
            self.ok(self.antrag(p))

    def test_unbekannter_wert_gilt_als_pflicht(self):
        sid, p = self.vorlage()
        self.mit("L1")
        self.kreis(sid)
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET planlinter = 'irgendwas' WHERE id = ?", (p,))
            self.assertTrue(planung.regel_gilt(db, p, "planlinter"))
        self.nein(self.antrag(p), "planlinter_verstoss")

    def test_tor_an_ohne_schwere_verweigert_fail_closed(self):
        self.mit("L1")
        _, p = self.vorlage()
        daten = testdaten("L1")
        daten["regeln"][0]["schwere"] = ""
        with mock.patch.object(planlinter, "laden", return_value=daten):
            self.nein(self.antrag(p), "planlinter_ungueltig")

    def test_ohne_ablaufgraph_verweigert_das_tor(self):
        self.mit("L1")
        _, p = self.vorlage()
        with mock.patch.object(planlinter, "_graph", return_value=None):
            daten = self.nein(self.antrag(p), "planlinter_verstoss")["daten"]
        self.assertEqual([(e["regel"], e["code"], e["kennung"]) for e in daten["einwaende"]], [("L1", "graph_fehlt", p)])

    def test_graph_kommt_aus_dem_modul_ablaufgraph(self):
        modul = mock.Mock(graph=mock.Mock(return_value={"knoten": {"story:S-1": {}}, "kanten": [["story:S-1", "story:S-1"]]}))
        with mock.patch.object(planlinter.importlib.util, "find_spec", return_value=object()), mock.patch.dict("sys.modules", ablaufgraph=modul):
            self.assertEqual(planlinter._graph(None, "PL-1"), {"knoten": ["story:S-1"], "kanten": [("story:S-1", "story:S-1")]})
        with mock.patch.object(planlinter.importlib.util, "find_spec", return_value=None):
            self.assertIsNone(planlinter._graph(None, "PL-1"))

    def test_plan_aus_der_datenbank_und_fehlende_felder_sind_einwaende(self):
        sid, p = self.vorlage()
        with kern.lesen() as db:
            gelesen = planlinter.plan_lesen(db, p)
        self.assertEqual([s["id"] for s in gelesen["stories"]], [sid])
        funde = planlinter.einwaende(gelesen, testdaten())
        self.assertLessEqual({("L3", "messzeitpunkt_fehlt"), ("L10", "misst_setzer")}, {(e["regel"], e["code"]) for e in funde})
        self.assertEqual([e for e in funde if e["regel"] in ("L4", "L8")], [], "L4 ist angeschlossen, L8 ohne Datenquelle nicht anwendbar")
        self.assertEqual([(z["regel"], z["anzahl"], z["kennungen"]) for z in planlinter.nicht_anwendbar(gelesen, testdaten())], [("L8", 1, [sid])])

    def test_migration_bestand_bekommt_alt_und_ein_zweiter_lauf_stellt_nichts_um(self):
        p = self.planung_von(self.feature_bereit())["id"]
        with kern.transaktion() as db:
            def stand():
                return db.execute("SELECT planlinter FROM planungen WHERE id = ?", (p,)).fetchone()[0]
            db.execute("ALTER TABLE planungen DROP COLUMN planlinter")
            db.execute("DELETE FROM migrationen WHERE name LIKE '%_planlinter'")
            kern._migrieren(db)
            self.assertEqual(stand(), "alt")
            db.execute("UPDATE planungen SET planlinter = 'pflicht' WHERE id = ?", (p,))
            db.execute("DELETE FROM migrationen")
            kern._migrieren(db)
            self.assertEqual(stand(), "pflicht")


class Angeschlossen(TorFall):
    """S-518, S-523, S-526: L4, L6, L8, R-20 und L10 auf dem echten Weg, aus der Datenbank und über den Antrag."""

    def feld(self, sid, **werte):
        with kern.transaktion() as db:
            for feld, wert in werte.items():
                db.execute(f"UPDATE eintraege SET {feld} = ? WHERE id = ?", (wert, sid))

    def verweigert(self, p):
        """Über den Antrag; die Prüfung von S-464 davor ist hier nicht der Gegenstand."""
        with mock.patch.object(planung.ausfuehrbarkeit, "pruefen"):
            return [(e["regel"], e["code"], e["kennung"]) for e in self.nein(self.antrag(p), "planlinter_verstoss")["daten"]["einwaende"]]

    def test_l4_liest_den_abgleich(self):
        self.mit("L4")
        sid, p = self.vorlage()
        self.feld(sid, aendert="/etc/hosts")
        self.assertEqual(self.verweigert(p), [("L4", "faehigkeit_fehlt", sid)])
        self.feld(sid, aendert="docs/a.md", faehigkeiten="fliegen")
        self.assertIn(("L4", "faehigkeit_fehlt", sid), self.verweigert(p))

    def test_l4_ohne_luecke_geht_der_antrag_durch(self):
        self.mit("L4")
        _, p = self.vorlage()
        self.ok(self.antrag(p))

    def test_l4_negativ_abgleich_nicht_moeglich_ist_nie_gruen(self):
        self.mit("L4")
        _, p = self.vorlage()
        for fehler in (kern.Verweigert("k10_tabelle_ungueltig"), RuntimeError("x")):
            with self.subTest(fehler=fehler), mock.patch.object(planung.ausfuehrbarkeit, "abgleich", side_effect=fehler):
                self.assertEqual(self.verweigert(p), [("L4", "abgleich_fehlt", p)])

    def test_l4_angelegter_ausweg_traegt_nur_bis_zur_planfreigabe(self):
        self.mit("L4")
        sid, p = self.vorlage()
        luecke = {"story": sid, "faehigkeit": "netz", "art": "recht", "ausweg": "x", "bezug": "AS-1"}
        with mock.patch.object(planung.ausfuehrbarkeit, "abgleich", return_value=[luecke]), kern.transaktion() as db:
            self.assertEqual(planlinter.pruefen(db, p), [])
            db.execute("UPDATE planungen SET status = 'beantragt' WHERE id = ?", (p,))
            self.assertEqual([(e["regel"], e["kennung"]) for e in planlinter.pruefen(db, p)], [("L4", sid)])

    def test_l6_termin_der_messung_ist_ein_knoten(self):
        self.mit("L6")
        sid, p = self.vorlage()
        with kern.transaktion() as db, mock.patch.object(planlinter, "_graph", ECHTER_GRAPH):
            db.execute("UPDATE kriterien SET messbar = 'bis termin:2099-01-15' WHERE eintrag = ?", (sid,))
            funde = planlinter.pruefen(db, p)
            self.assertIn((f"{sid}:s1", "frist_ohne_termin"), [(e["kennung"], e["code"]) for e in funde])
            db.execute("UPDATE kriterien SET messzeitpunkt = 'termin:2099-01-15' WHERE eintrag = ?", (sid,))
            self.assertEqual(planlinter.plan_lesen(db, p)["termine"], ["termin:2099-01-15"])
            self.assertNotIn("frist_ohne_termin", [e["code"] for e in planlinter.pruefen(db, p)])
            self.assertEqual(planlinter.plan_lesen(db, p, ohne=[sid])["termine"], [], "der Termin eines verworfenen Kriteriums zählt nicht")

    def test_l6_negativ_termin_eines_anderen_kriteriums_deckt_nicht(self):
        self.mit("L6")
        sid, p = self.vorlage()
        with kern.transaktion() as db, mock.patch.object(planlinter, "_graph", ECHTER_GRAPH):
            db.execute("UPDATE kriterien SET messbar = 'bis termin:2099-01-15' WHERE eintrag = ?", (sid,))
            db.execute("UPDATE kriterien SET messzeitpunkt = 'termin:2099-01-15' WHERE eintrag = (SELECT parent FROM eintraege WHERE id = ?)", (sid,))
            self.assertEqual(planlinter.plan_lesen(db, p)["termine"], ["termin:2099-01-15"])
            self.assertIn((f"{sid}:s1", "frist_ohne_termin"), [(e["kennung"], e["code"]) for e in planlinter.pruefen(db, p)])

    def nachgeplant(self):
        """(erste Story, nachgeplante im Entwurf) einer freigegebenen Planung."""
        erste = self.story_bereit()
        with kern.lesen() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (erste,)).fetchone()[0]
        sid = self.story_entwurf(feature)
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(sid, "s1", "Test grün", "urteil"))
        self.traeger_setzen(sid)
        return erste, sid

    def bereit(self, sid):
        with self.als("a1-po"):
            return backlog.bereit_setzen(sid)

    def test_l4_negativ_nachgeplant_jede_luecke_haelt_und_nennt_den_weg_nach_der_freigabe(self):
        self.mit("L4")
        _, sid = self.nachgeplant()
        stand = {}

        def abgleich(db, planung_id, s, m):
            return [{"story": sid, "faehigkeit": "netz", "art": "recht", "ausweg": "Vorbereitungsschritt", **stand}] if s["id"] == sid else []

        def einwaende():
            with kern.lesen() as db:
                return planlinter.nachgeplant_einwaende(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone())
        with mock.patch.object(planung.ausfuehrbarkeit, "abgleich", abgleich):
            for bezug in ("", "rolle:a1-autor-2", "AS-1"):
                with self.subTest(bezug=bezug):
                    stand["bezug"] = bezug
                    daten = self.nein(self.bereit(sid), "planlinter_verstoss")["daten"]
                    self.assertEqual([(e["regel"], e["code"], e["kennung"]) for e in daten["einwaende"]], [("L4", "faehigkeit_fehlt", sid)])
                    self.assertIn(planlinter.NACH_FREIGABE, daten["einwaende"][0]["text"])
                    self.assertNotIn("Vorbereitungsschritt", daten["einwaende"][0]["text"])
        self.assertEqual(einwaende(), [])
        self.ok(self.bereit(sid))
        with mock.patch.object(planung.ausfuehrbarkeit, "abgleich", abgleich), kern.lesen() as db:  # die Lücke entsteht erst an der bereiten Story
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone()
            self.assertEqual(planung.ziehbar(db, zeile), (False, "planlinter_verstoss"))
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(sid))  # sie endet mit der Lücke

    def test_l8_nach_der_planfreigabe_gezaehlt_und_gezeigt_mit_feld_verweigert(self):
        self.mit("L8")
        erste, sid = self.nachgeplant()
        p = self.planung_von(sid)["id"]
        zeile = {"regel": "L8", "version": 1, "code": "datenquelle_fehlt", "feld": "kosten_usd", "anzahl": 2, "kennungen": [erste, sid]}
        self.assertEqual(self.vorlage_lesen(p)["planlinter"], {"nicht_anwendbar": [zeile]})
        with kern.transaktion() as db:
            db.execute("ALTER TABLE eintraege ADD COLUMN kosten_usd REAL")
        daten = self.nein(self.bereit(sid), "planlinter_verstoss")["daten"]
        self.assertEqual([(e["regel"], e["code"], e["kennung"]) for e in daten["einwaende"]], [("L8", "schaetzung_fehlt", sid)])
        self.assertNotIn("planlinter", self.vorlage_lesen(p))

    def test_l8_ein_kreis_loescht_die_zaehlung_nicht(self):
        self.mit("L8")
        sid, p = self.vorlage()
        self.kreis(sid)
        stand = self.vorlage_lesen(p)["planlinter"]
        self.assertEqual(([z["kennungen"] for z in stand["nicht_anwendbar"]], stand["konflikt_fehler"]), ([[sid]], "kreis"))

    def vorlage_lesen(self, p):
        with self.als("a1-po"):
            return self.ok(planung.planung_lesen(p))

    def test_l8_ohne_datenquelle_geht_durch_und_steht_gezaehlt_in_der_vorlage(self):
        self.mit("L8")
        sid, p = self.vorlage()
        zeile = {"regel": "L8", "version": 1, "code": "datenquelle_fehlt", "feld": "kosten_usd", "anzahl": 1, "kennungen": [sid]}
        self.assertEqual(self.vorlage_lesen(p)["planlinter"]["nicht_anwendbar"], [zeile])
        self.ok(self.antrag(p))
        with self.als(None):
            self.assertEqual(self.ok(planung.zeigen_mensch(p))["planlinter"]["nicht_anwendbar"], [zeile])

    def test_l8_negativ_ohne_grenzwert_und_mit_feld_wird_verweigert(self):
        self.mit("L8")
        sid, p = self.vorlage()
        ohne = testdaten("L8")
        ohne["l8"]["grenze_usd"] = {}
        with mock.patch.object(planlinter, "laden", return_value=ohne):
            self.assertEqual(self.verweigert(p), [("L8", "grenze_fehlt", sid)])
            self.assertEqual(self.vorlage_lesen(p)["planlinter"]["nicht_anwendbar"], [])
        with kern.transaktion() as db:
            db.execute("ALTER TABLE eintraege ADD COLUMN kosten_usd REAL")
        self.assertEqual(self.verweigert(p), [("L8", "schaetzung_fehlt", sid)])
        self.feld(sid, kosten_usd=4.5)
        self.assertEqual(self.verweigert(p), [("L8", "zu_gross", sid)])
        self.assertEqual(self.vorlage_lesen(p)["planlinter"]["nicht_anwendbar"], [])

    def test_vorlage_ohne_tor_unveraendert_und_bei_ungueltigen_daten_lesbar(self):
        _, p = self.vorlage()
        self.assertNotIn("planlinter", self.vorlage_lesen(p))
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET planlinter = 'pflicht' WHERE id = ?", (p,))
        with mock.patch.object(planlinter, "laden", return_value={"tor": "an"}):
            self.assertEqual(self.vorlage_lesen(p)["planlinter"], {"fehler": "planlinter_ungueltig"})

    def r20_an(self):
        daten = testdaten("R-20")
        daten["schalter"]["R-20"] = "an"
        return daten

    def test_r20_hat_ihre_datenquelle_und_ist_nie_nicht_anwendbar(self):
        self.mit("R-20")
        with mock.patch.object(planlinter, "laden", return_value=self.r20_an()):
            sid, p = self.vorlage()
            self.assertEqual(self.vorlage_lesen(p)["planlinter"]["nicht_anwendbar"], [], "R-20 rechnet aus den Kriterien, nicht aus kosten_usd")
            self.ok(self.antrag(p))

    def test_r20_negativ_ausgeschaltet_zaehlt_nichts_und_eingeschaltet_wird_verweigert(self):
        self.mit("R-20")
        with mock.patch.object(planlinter, "laden", return_value=self.r20_an()):
            sid, p = self.vorlage()
        kriterien_dazu(sid, planung.STORY_KRITERIEN_MAX)
        with kern.lesen() as db:
            self.assertEqual(planlinter.pruefen(db, p), [], "aus: nichts")
        with mock.patch.object(planlinter, "laden", return_value=self.r20_an()):
            self.assertEqual(self.verweigert(p), [("R-20", "zu_gross", sid)])
            self.assertEqual(self.vorlage_lesen(p)["planlinter"]["nicht_anwendbar"], [])

    def test_s526_befund_r20_verweigert_den_echten_planantrag_mit_zu_grosser_story(self):
        """Befund 2: Tor an, R-20 an, Schwere und l8.grenze_usd gesetzt; die Story trägt mehr eigene Kriterien als STORY_KRITERIEN_MAX. Vorher: nur
        nicht_anwendbar/datenquelle_fehlt, und der Antrag ging durch."""
        self.mit("R-20")
        with mock.patch.object(planlinter, "laden", return_value=self.r20_an()):
            sid, p = self.vorlage()
            kriterien_dazu(sid, planung.STORY_KRITERIEN_MAX)
            with kern.lesen() as db:
                self.assertNotIn("kosten_usd", {z["name"] for z in db.execute("PRAGMA table_info(eintraege)")}, "ohne Migration")
                self.assertEqual(len(planlinter.plan_lesen(db, p)["stories"][0]["eigene_kriterien"]), planung.STORY_KRITERIEN_MAX + 1)
            with mock.patch.object(planung.ausfuehrbarkeit, "pruefen"):
                daten = self.nein(self.antrag(p), "planlinter_verstoss")["daten"]
            self.assertEqual((daten["regel"], daten["schwere"]), ("R-20", SCHWERE))
            self.assertEqual([(e["regel"], e["code"], e["kennung"]) for e in daten["einwaende"]], [("R-20", "zu_gross", sid)])
            self.assertIn("Teilungsvorschlag: 2 Stories", daten["einwaende"][0]["text"])
            self.assertEqual(self.vorlage_lesen(p)["planlinter"]["nicht_anwendbar"], [])
        self.assertEqual(self.planung_von(sid)["status"], "vorlage")

    def test_s526_befund_weigerung_nennt_r20_und_nicht_l8(self):
        """Befund 1: Mit L8 und R-20 an nannte die Weigerung L8, und jeder Einwand kam doppelt. Ohne kosten_usd ist L8 nur nicht anwendbar."""
        self.mit("L8", "R-20")
        daten = testdaten("L8", "R-20")
        daten["schalter"]["R-20"] = "an"
        with mock.patch.object(planlinter, "laden", return_value=daten):
            sid, p = self.vorlage()
            kriterien_dazu(sid, planung.STORY_KRITERIEN_MAX)
            with mock.patch.object(planung.ausfuehrbarkeit, "pruefen"):
                antwort = self.nein(self.antrag(p), "planlinter_verstoss")["daten"]
            self.assertEqual(antwort["regel"], "R-20")
            self.assertEqual([(e["regel"], e["code"], e["kennung"]) for e in antwort["einwaende"]], [("R-20", "zu_gross", sid)])
            self.assertEqual([z["regel"] for z in self.vorlage_lesen(p)["planlinter"]["nicht_anwendbar"]], ["L8"])

    def test_s526_befund_r20_haelt_eine_nachgeplante_zu_grosse_story(self):
        """Befund 2: Nach der Planfreigabe gibt es die Lücke story_zu_gross nicht mehr; dort hält allein R-20 eine zu große nachgeplante Story an."""
        self.mit("R-20")
        with mock.patch.object(planlinter, "laden", return_value=self.r20_an()):
            _, sid = self.nachgeplant()
            with self.als("a1-po"):
                for n in range(2, planung.STORY_KRITERIEN_MAX + 2):
                    self.ok(backlog.kriterium_setzen(sid, f"s{n}", "Test grün", "urteil"))
            daten = self.nein(self.bereit(sid), "planlinter_verstoss")["daten"]
        self.assertEqual((daten["regel"], daten["schwere"]), ("R-20", SCHWERE))
        self.assertEqual([(e["regel"], e["code"], e["kennung"]) for e in daten["einwaende"]], [("R-20", "zu_gross", sid)])

    def test_l10_verweigert_den_antrag(self):
        self.mit("L10")
        with mock.patch.object(planlinter, "aktiv", return_value=False):  # sonst hielte schon das letzte team_fertig
            sid, p = self.vorlage()
        self.assertIn(("L10", "misst_setzer", f"{sid}:s1"), self.verweigert(p))
        self.assertEqual(self.planung_von(sid)["status"], "vorlage")

    def test_l10_fremder_messakteur_geht_durch_den_antrag(self):
        self.mit("L10")
        with mock.patch.object(planlinter, "messakteure", return_value=["qs-pruefer-1"]):
            _, p = self.vorlage()
            self.ok(self.antrag(p))


class SchaltbarImPlan(TorFall):
    """S-526: Das Einschalten einer Regel trifft keine laufende Planung."""

    def stand(self, p):
        with kern.lesen() as db:
            return db.execute("SELECT planlinter_regeln FROM planungen WHERE id = ?", (p,)).fetchone()[0]

    def tor(self, p, daten):
        with mock.patch.object(planlinter, "laden", return_value=daten), kern.lesen() as db:
            planlinter.tor(db, p)

    def daten(self):
        daten = testdaten("R-20")
        daten["schalter"]["R-20"] = "an"
        daten["l8"]["grenze_usd"] = {}  # R-20 braucht keinen Grenzwert in USD; sie misst an STORY_KRITERIEN_MAX
        return daten

    def test_spaeter_eingeschaltet_bleibt_die_laufende_planung_lauffaehig(self):
        self.mit("R-20")
        sid = self.story_bereit(freigeben=False)
        p = self.planung_von(sid)["id"]
        kriterien_dazu(sid, planung.STORY_KRITERIEN_MAX)
        self.assertEqual(self.stand(p), "alt")
        self.tor(p, self.daten())

    def test_beim_start_eingeschaltet_gilt_die_regel_und_aus_nimmt_sie_zurueck(self):
        self.mit("R-20")
        with mock.patch.object(planlinter, "laden", return_value=self.daten()):
            sid = self.story_bereit(freigeben=False)
            p = self.planung_von(sid)["id"]
        kriterien_dazu(sid, planung.STORY_KRITERIEN_MAX)
        self.assertEqual(self.stand(p), "R-20")
        with self.assertRaises(kern.Verweigert) as fang:
            self.tor(p, self.daten())
        self.assertEqual((fang.exception.grund, fang.exception.daten["regel"], fang.exception.daten["schwere"]), ("planlinter_verstoss", "R-20", SCHWERE))
        self.tor(p, testdaten("R-20"))

    def test_migration_planlinter_regeln_bestand_bekommt_alt(self):
        p = self.planung_von(self.feature_bereit())["id"]
        with kern.transaktion() as db:
            db.execute("ALTER TABLE planungen DROP COLUMN planlinter_regeln")
            db.execute("DELETE FROM migrationen WHERE name LIKE '%_planlinter_regeln'")
            kern._migrieren(db)
            self.assertEqual(db.execute("SELECT planlinter_regeln FROM planungen WHERE id = ?", (p,)).fetchone()[0], "alt")


class AlleStories(TorFall):
    """S-630: die Stories, unter denen P-2 und P-3 die bauende suchen."""

    def test_alle_stories_ohne_verworfene_mit_der_letzten_fassung(self):
        sid = self.story_bereit(freigeben=False)
        with kern.transaktion() as db:
            p = planung.planung_von(db, sid)["id"]
            db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts) VALUES (?, 's1', 99, 'neu T-1', 'urteil', 'a1-po', 't')", (sid,))
            texte = planlinter.plan_lesen(db, p)["alle_stories"][sid]
            self.assertEqual((texte[0], texte.count("neu T-1")), (db.execute("SELECT was FROM eintraege WHERE id = ?", (sid,)).fetchone()[0], 1))
            self.assertEqual(len(texte), 1 + len(backlog._kriterien_aktuell(db, sid)))
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (sid,))
            self.assertIn(sid, planlinter.plan_lesen(db, p)["alle_stories"])
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (sid,))
            self.assertNotIn(sid, planlinter.plan_lesen(db, p)["alle_stories"])


class Etappenfolge(TorFall):
    """S-519 (G-5) an den Verben: nur, wo das Tor gilt."""

    def zwei_etappen(self):
        ziel = self.ziel_bereit()
        frueh, spaet = self.feature_bereit(ziel, etappe="1", etappen=2), self.feature_bereit(ziel, etappe="2")
        self.phase_teams(frueh)
        return self.story_entwurf(frueh), self.story_entwurf(spaet)

    def kanten(self, sid):
        with kern.lesen() as db:
            return planung._kanten(db, sid)

    def test_vorgaenger_setzen_verweigert_mit_regel_id_und_schwere(self):
        self.mit("G-5")
        s1, s2 = self.zwei_etappen()
        with self.als("a1-po"):
            daten = self.nein(planung.story_vorgaenger_setzen(s1, s2), "spaetere_etappe")["daten"]
            self.assertEqual((daten["regel"], daten["schwere"], daten["kanten"]), ("G-5", SCHWERE, [[s1, s2]]))
            self.assertEqual(self.kanten(s1), [])
            self.ok(planung.story_vorgaenger_setzen(s2, s1))

    def test_einplanen_verweigert_wenn_eine_kante_dadurch_rueckwaerts_liefe(self):
        self.mit("G-5")
        s1, s2 = self.zwei_etappen()
        with kern.transaktion() as db:
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', 't')", (s1, s2))
            sprint = db.execute("SELECT sprint FROM eintraege WHERE id = ?", (s2,)).fetchone()[0]
        with self.als("a1-po"):
            self.nein(planung.story_einplanen(s2, sprint), "spaetere_etappe")
        with kern.lesen() as db:  # eine Vorgängerin löst der T-PO selbst, niemand bekommt eine Nachricht
            self.assertIsNone(db.execute("SELECT 1 FROM nachrichten WHERE vorgang LIKE 'spaetere_etappe:%'").fetchone())

    def test_abhaengigkeit_auf_eine_weitergeplante_story_verweigert_in_beiden_richtungen(self):
        self.mit("G-5")
        ziel = self.ziel_bereit()
        f1, f2 = self.feature_bereit(ziel, etappe="1", etappen=2), self.feature_bereit(ziel, etappe="1")
        self.phase_teams(f1)
        s1, s2 = self.story_entwurf(f1), self.story_entwurf(f2)
        with kern.transaktion() as db:
            p = planung.planung_von(db, s1)["id"]
            db.execute("INSERT INTO abhaengigkeiten (id, planung, von_feature, auf_feature, grund, status, angefragt_von, erstellt) "
                       "VALUES ('AB-T1', ?, ?, ?, 'x', 'angenommen', 'einheit-a-po', ?)", (p, f1, f2, kern.jetzt_iso()))
            planlinter.folge_pruefen(db, p, s1)
            db.execute("UPDATE eintraege SET etappe_sprint = '2' WHERE id = ?", (s2,))
            for story_id in (s1, s2):
                with self.subTest(story=story_id), self.assertRaises(kern.Verweigert) as fang:
                    planlinter.folge_pruefen(db, p, story_id)
                self.assertEqual((fang.exception.grund, fang.exception.daten["kanten"]), ("spaetere_etappe", [[s1, s2]]))
            with self.assertRaises(kern.Verweigert) as fang:
                planlinter.tor(db, p)
            self.assertEqual([(e["regel"], e["kennung"]) for e in fang.exception.daten["einwaende"]], [("G-5", s1)])
            sprint = db.execute("SELECT sprint FROM eintraege WHERE id = ?", (s1,)).fetchone()[0]
        with self.als("a1-po"):
            self.nein(planung.story_einplanen(s1, sprint), "spaetere_etappe")

    def volle_etappe(self):
        """F1 wartet auf F2, beide Etappe 1; s1 aus F1 ist eingeplant, t aus F2 nicht, und Etappe 1 ist für A1 voll."""
        ziel = self.ziel_bereit()
        f1, f2 = self.feature_bereit(ziel, etappe="1", etappen=2), self.feature_bereit(ziel, etappe="1")
        p = self.phase_teams(f1)
        s1 = self.story_entwurf(f1)
        with self.als("a1-autor-1"):
            t = self.ok(backlog.eintrag_anlegen("story", "Story", "Nutzer", "Nutzen", "Lücke", "hoch", parent=f2))["id"]
        with kern.transaktion() as db:
            db.execute("INSERT INTO abhaengigkeiten (id, planung, von_feature, auf_feature, grund, status, angefragt_von, erstellt) "
                       "VALUES ('AB-T1', ?, ?, ?, 'x', 'angenommen', 'einheit-a-po', ?)", (p, f1, f2, kern.jetzt_iso()))
            sprint = db.execute("SELECT sprint FROM eintraege WHERE id = ?", (s1,)).fetchone()[0]
        with self.als("a1-po"):
            while True:
                with kern.lesen() as db:
                    if planung.etappe_voll(db, planung._planung(db, p), "A1", 1):
                        break
                self.ok(planung.sprint_anlegen(p, 1))
            spaet = None
            with kern.transaktion() as db:
                spaet, _ = planung._sprint_einfuegen(db, p, "A1", 2, 0, "a1-po")
        return p, s1, t, sprint, spaet

    def meldungen(self, p, story):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT an, decke, inhalt FROM nachrichten WHERE vorgang = ? ORDER BY rowid", (f"spaetere_etappe:{p}:{story}",)))

    def test_weiterplanen_gegen_eine_feature_abhaengigkeit_meldet_e_po_und_gruender(self):
        self.mit("G-5")
        p, s1, t, sprint, spaet = self.volle_etappe()
        with self.als("a1-po"):
            daten = self.nein(planung.story_einplanen(t, spaet), "spaetere_etappe")["daten"]
            self.assertEqual((daten["regel"], daten["kanten"]), ("G-5", [[s1, t]]))
            self.assertIn("escalate.gruender", daten["ersatz"])
            self.nein(planung.story_einplanen(t, spaet), "spaetere_etappe")
        meldungen = self.meldungen(p, t)
        self.assertEqual([(n["an"], n["decke"]) for n in meldungen], [("einheit-a-po", "ask"), ("gruender", "ask")], "einmal je Planung und Story")
        self.assertIn(f"./firma verwerfen {t}", meldungen[0]["inhalt"])
        self.assertEqual(self.letzter("planung.spaetere_etappe")["ergebnis"], "REFUSED")
        with kern.lesen() as db:
            self.assertFalse(db.execute("SELECT sprint FROM eintraege WHERE id = ?", (t,)).fetchone()[0])

    def test_nach_dem_verwerfen_der_wartenden_story_geht_das_weiterplanen(self):
        """Der genannte Ausweg führt heraus."""
        self.mit("G-5")
        p, s1, t, sprint, spaet = self.volle_etappe()
        with self.als("a1-po"):
            self.nein(planung.story_einplanen(t, spaet), "spaetere_etappe")
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", s1, "überholt"))
        with self.als("a1-po"):
            self.assertEqual(self.ok(planung.story_einplanen(t, spaet))["etappe"], 2)

    def test_ohne_tor_geht_das_weiterplanen_wie_bisher(self):
        p, s1, t, sprint, spaet = self.volle_etappe()
        with self.als("a1-po"):
            self.assertEqual(self.ok(planung.story_einplanen(t, spaet))["etappe"], 2)
        self.assertEqual(self.meldungen(p, t), [])

    def test_ohne_tor_bleibt_es_bei_der_bisherigen_regel(self):
        s1, s2 = self.zwei_etappen()
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_setzen(s1, s2))

    def test_tor_verweigert_die_rueckwaertskante_unter_beiden_regeln(self):
        self.mit("G-5", "G-32")
        s1, s2 = self.zwei_etappen()
        with kern.transaktion() as db:
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', 't')", (s1, s2))
            p = planung.planung_von(db, s1)["id"]
            with self.assertRaises(kern.Verweigert) as fang:
                planlinter.tor(db, p)
        self.assertEqual(fang.exception.grund, "planlinter_verstoss")
        self.assertEqual([(e["regel"], e["kennung"], e["schwere"]) for e in fang.exception.daten["einwaende"]], [("G-5", s1, SCHWERE), ("G-32", s1, SCHWERE)])


class NachgeplanteArbeit(TorFall):
    """S-524 (H-20) an den Verben: T-13 und T-21."""

    def marke(self, p, team="A1"):
        with kern.lesen() as db:
            return planung._marke(db, p, "team", team)

    def kriterium_am_feature(self):
        """Phase C, das Team A1 hat fertig gemeldet (ein anderes Team steht noch aus), dann setzt der E-PO ein Kriterium am Feature."""
        sid = self.story_bereit(freigeben=False)
        p = self.planung_von(sid)["id"]
        with kern.transaktion() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (sid,)).fetchone()[0]
            db.execute("INSERT OR REPLACE INTO planung_fertig VALUES (?, 'team', 'A1', 'a1-po', 't')", (p,))
            db.execute("INSERT OR REPLACE INTO planung_fertig VALUES (?, 'team', 'A2', 'a2-po', 't')", (p,))
        with self.als("einheit-a-po"):
            self.ok(backlog.kriterium_setzen(feature, "f9", "Soll: schnell", "urteil"))
        return p

    def test_t13_kriterium_des_e_po_nach_team_fertig_laesst_die_marke_fallen(self):
        self.mit("H-20")
        p = self.kriterium_am_feature()
        self.assertFalse(self.marke(p))
        self.assertTrue(self.marke(p, "A2"))  # baut nicht am Feature

    def test_t13_negativ_ohne_tor_und_im_bestand_bleibt_die_marke(self):
        self.assertTrue(self.marke(self.kriterium_am_feature()))

    def test_t13_verworfenes_feature_laesst_die_marke_stehen(self):
        self.mit("H-20")
        sid = self.story_bereit(freigeben=False)
        p = self.planung_von(sid)["id"]
        with kern.transaktion() as db:
            feature = db.execute("SELECT * FROM eintraege WHERE id = (SELECT parent FROM eintraege WHERE id = ?)", (sid,)).fetchone()
            db.execute("INSERT OR REPLACE INTO planung_fertig VALUES (?, 'team', 'A1', 'a1-po', 't')", (p,))
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (feature["id"],))
            planung.geaendert(db, feature)  # wie beim Verwerfen: die Zeile mit dem alten Status
            self.assertTrue(planung._marke(db, p, "team", "A1"))

    def nachgeplant(self, messbar):
        """Eine Story im Entwurf in einer freigegebenen Planung, mit einem Kriterium."""
        erste = self.story_bereit()
        with kern.lesen() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (erste,)).fetchone()[0]
        sid = self.story_entwurf(feature)
        self.setzen(sid, messbar)
        self.traeger_setzen(sid)
        return sid

    def setzen(self, sid, messbar):
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(sid, "s1", messbar, "urteil"))

    def bereit(self, sid):
        with self.als("a1-po"):
            return backlog.bereit_setzen(sid)

    def ziehen(self, sid):
        with self.als("a1-autor-1"):
            return backlog.ziehen(sid)

    def test_t21_nachgeplante_story_besteht_die_planpruefung_vor_dem_ziehen(self):
        self.mit("H-20", "L7")
        sid = self.nachgeplant("Das Fachreview ist bestanden")
        daten = self.nein(self.bereit(sid), "planlinter_verstoss")["daten"]
        self.assertEqual([(e["regel"], e["code"], e["kennung"], e["schwere"]) for e in daten["einwaende"]], [("L7", "pruefart_unpassend", f"{sid}:s1", SCHWERE)])
        self.setzen(sid, "Test grün")
        self.ok(self.bereit(sid))
        self.ok(self.ziehen(sid))

    def test_t21_negativ_an_den_verben_vorbei_wird_sie_nicht_gezogen(self):
        self.mit("H-20", "L7")
        sid = self.nachgeplant("Test grün")
        self.ok(self.bereit(sid))
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = 'Das Fachreview ist bestanden' WHERE eintrag = ?", (sid,))
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone()
            self.assertEqual(planung.ziehbar(db, zeile), (False, "planlinter_verstoss"))
        self.nein(self.ziehen(sid), "planlinter_verstoss")

    def test_t21_fail_closed_bei_ungueltigen_daten(self):
        self.mit("H-20")
        sid = self.nachgeplant("Test grün")
        self.ok(self.bereit(sid))
        daten = testdaten("H-20")
        daten["regeln"][0]["schwere"] = ""
        with mock.patch.object(planlinter, "laden", return_value=daten):
            self.nein(self.ziehen(sid), "planlinter_ungueltig")

    def test_t21_fremder_einwand_haelt_die_story_nicht_auf(self):
        self.mit("H-20", "L7")
        sid = self.nachgeplant("Test grün")
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = 'Das Fachreview ist bestanden' WHERE eintrag != ? AND eintrag LIKE 'S-%'", (sid,))
        self.ok(self.bereit(sid))
        self.ok(self.ziehen(sid))

    def test_t21_einwand_den_sie_an_einer_anderen_story_verursacht_haelt_sie_auf(self):
        self.mit("H-20", "G-5")
        sid = self.nachgeplant("Test grün")
        self.ok(self.bereit(sid))
        with kern.transaktion() as db:
            alte = db.execute("SELECT id FROM eintraege WHERE ebene = 'story' AND id != ?", (sid,)).fetchone()[0]
            db.execute("UPDATE eintraege SET etappe_sprint = '2' WHERE id = ?", (sid,))
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', 't')", (alte, sid))
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone()
            self.assertEqual([(e["regel"], e["kennung"]) for e in planlinter.nachgeplant_einwaende(db, zeile)], [("G-5", alte)])
            self.assertEqual(planung.ziehbar(db, zeile), (False, "planlinter_verstoss"))
            db.execute("DELETE FROM story_vorgaenger WHERE story = ?", (alte,))
            self.assertEqual(planlinter.nachgeplant_einwaende(db, zeile), [])

    def test_t21_einwand_am_kriterium_darueber_und_termin_der_wartenden(self):
        def neu(p, *regeln):
            return [(e["code"], e["kennung"]) for e in planlinter.einwaende(p, testdaten()) if e["regel"] in regeln
                    and e not in planlinter.einwaende(planlinter._ohne_story(p, "S-2"), testdaten())]
        graph = {"knoten": ["kriterium:F-1:k1", "kriterium:S-1:k1", "kriterium:S-2:k1", "story:S-1", "story:S-2"], "kanten": [("kriterium:S-2:k1", "story:S-2")]}
        zwei = [story("S-1"), story("S-2", nachgeplant=1)]
        for traegt in ({}, {"F-1:k1": ["S-2:k1"]}):
            p = plan(zwei, [kriterium("F-1", ebene="feature"), kriterium("S-1")], etappe={"F-1": 1, "S-1": 1, "S-2": 2}, lieferungen={}, graph=graph, traegt=traegt)
            self.assertEqual(neu(p, "L3"), [("messzeitpunkt_vor_bau", "F-1:k1")])
        wartet = [story("S-1", kanten=["S-2"]), story("S-2", nachgeplant=1)]
        termine = [kriterium("S-1", messzeitpunkt="termin:2027-01-01"), kriterium("S-2", messzeitpunkt="termin:2027-02-01")]
        self.assertEqual(neu(plan(wartet, termine, lieferungen={}, graph=graph), "H-20"), [("frist_vor_vorgaengerin", "S-1")])
        self.assertEqual(neu(plan(wartet, [kriterium("S-1", messakteure=None)], lieferungen={}, graph=graph), "L10"), [])  # bestand schon

    def test_t21_zwei_nachgeplante_decken_einander_nicht(self):
        """Beide bringen denselben Einwand an einem Dritten; keine wird dadurch frei."""
        def pruefe(p):
            return [e for e in planlinter.einwaende(p, testdaten()) if e["regel"] == "L3"]
        graph = {"knoten": [f"{a}:{s}{k}" for s in ("S-1", "S-2", "S-3") for a, k in (("story", ""), ("kriterium", ":k1"))] + ["kriterium:F-1:k1"],
                 "kanten": [("kriterium:S-2:k1", "story:S-2"), ("kriterium:S-3:k1", "story:S-3")]}
        p = plan([story("S-1"), story("S-2", nachgeplant=1), story("S-3", nachgeplant=1)], [kriterium("F-1", ebene="feature"), kriterium("S-1")],
                 etappe={"F-1": 1, "S-1": 1, "S-2": 2, "S-3": 2}, lieferungen={}, graph=graph, traegt={})
        for sid, andere in (("S-2", "S-3"), ("S-3", "S-2")):
            with self.subTest(story=sid):
                self.assertIn("F-1:k1", [e["kennung"] for e in planlinter.verursacht(p, sid, [andere], pruefe)])
        self.assertEqual(planlinter.verursacht(p, "S-1", ["S-2", "S-3"], lambda p: []), [])

    def test_t21_fachreview_am_ziel_nach_der_abnahme_der_anderen(self):
        """Nur mit belegtem Review einer abgenommenen Story ist kein neuer Einwand, dass die nachgeplante den Pfad nicht ändert."""
        def pruefe(p):
            code = "fachreview_unmoeglich" if any(s["id"] == "S-2" for s in p["stories"]) else "fachreview_ohne_story"
            return [{"regel": "R-19", "code": code, "kennung": "Z-1:k1"}]
        p = plan([story("S-2", nachgeplant=1)], [kriterium("S-2")])
        self.assertEqual(planlinter.verursacht(p, "S-2", [], pruefe, {"Z-1:k1"}), [])
        for belegt in (frozenset(), {"Z-1:k2"}):
            self.assertEqual(planlinter.verursacht(p, "S-2", [], pruefe, belegt), pruefe(p))
        self.assertEqual(planlinter.verursacht(p, "S-2", [], lambda p: pruefe(p) if p["stories"] else []), pruefe(p))

    def fachreview_am_ziel(self):
        """(erste Story, nachgeplante): am Ziel das Fachreview security, die nachgeplante trägt es und ändert keinen Pfad der Regel."""
        self.mit("R-19")
        sid = self.nachgeplant("Test grün")
        with kern.transaktion() as db:
            erste = db.execute("SELECT id FROM eintraege WHERE ebene = 'story' AND id != ?", (sid,)).fetchone()[0]
            db.execute("UPDATE kriterien SET pruefart = 'fachreview', pruefung = 'security' WHERE eintrag LIKE 'Z-%' OR eintrag = ?", (sid,))
            db.execute("UPDATE eintraege SET aendert = 'docs/a.md' WHERE id = ?", (sid,))
        return erste, sid

    def r19_codes(self, sid):
        regel = {"id": "security", "produkt": "produkt-a", "faehigkeit": "x", "pfade": ["plattformen/*"]}
        with mock.patch("fachreview.regeln", return_value={"security": regel}), mock.patch("fachreview.faehige", return_value=["a1-teamcoach"]), kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone()
            return {e["code"] for e in planlinter.nachgeplant_einwaende(db, zeile)}

    def review(self, story, status, ergebnis="ok", commit="a" * 40):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (status, story))
            for tabelle in ("berichtsstaende", "fachreviews"):
                db.execute(f"DELETE FROM {tabelle} WHERE story = ?", (story,))
            runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()[0]
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, 'produkt-a', ?, 'R-1', 't')", (story, runde, "a" * 40))
            if ergebnis:
                db.execute("INSERT INTO fachreviews (id, story, runde, review, produkt, commit_hash, agent, ergebnis, befunde, ts) "
                           "VALUES ('FR-1', ?, ?, 'security', 'produkt-a', ?, 'a1-teamcoach', ?, '', 't')", (story, runde, commit, ergebnis))

    def test_t21_fachreview_abgenommen_mit_review_haelt_nicht(self):
        erste, sid = self.fachreview_am_ziel()
        self.review(erste, "abgenommen")
        self.assertEqual(self.r19_codes(sid), set())

    def test_t21_fachreview_verworfen_haelt_auf(self):
        erste, sid = self.fachreview_am_ziel()
        self.review(erste, "verworfen")
        self.assertEqual(self.r19_codes(sid), {"fachreview_unmoeglich"})

    def test_t21_fachreview_nie_eine_story_haelt_auf(self):
        erste, sid = self.fachreview_am_ziel()
        with kern.transaktion() as db:
            db.execute("DELETE FROM kriterien WHERE eintrag = ?", (erste,))
            db.execute("DELETE FROM eintraege WHERE id = ?", (erste,))
        self.assertEqual(self.r19_codes(sid), {"fachreview_unmoeglich"})

    def test_t21_fachreview_abgenommen_ohne_gueltiges_review_haelt_auf(self):
        erste, sid = self.fachreview_am_ziel()
        for mehr in ({"ergebnis": ""}, {"ergebnis": "einwand"}, {"commit": "b" * 40}):
            with self.subTest(**mehr):
                self.review(erste, "abgenommen", **mehr)
                self.assertEqual(self.r19_codes(sid), {"fachreview_unmoeglich"})

    def test_t21_ohne_tor_bleibt_es_wie_bisher(self):
        sid = self.nachgeplant("Das Fachreview ist bestanden")
        self.ok(self.bereit(sid))
        self.ok(self.ziehen(sid))

    def test_t21_eine_geplante_story_prueft_nur_die_planfreigabe(self):
        self.mit("H-20", "L7")
        sid = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = 'Das Fachreview ist bestanden' WHERE eintrag = ?", (sid,))
        self.ok(self.ziehen(sid))


class AusnahmeImPlan(TorFall):
    """S-521 (G-40): das Feld `ausnahme` an `kriterium_setzen`, im Planinhalt und im Tor; dazu die Regression T-33."""

    def entscheidung(self, sid, ebene="einheit", agent="einheit-a-po"):
        with self.als(agent):
            return self.ok(nachweis.entscheidung_buchen(ebene, f"Ausnahme {sid}", ["ja", "nein"], "ausnehmen", "Begründung", "weniger Aufwand", "2099-01-01", ["lesen"], sid))["id"]

    def setzen(self, sid, ausnahme, messbar="Soll: schnell", agent="a1-po"):
        with self.als(agent):
            return backlog.kriterium_setzen(sid, "s9", messbar, "urteil", ausnahme=ausnahme)

    def zeile(self, sid):
        with kern.lesen() as db:
            return next((k for k in backlog._kriterien_aktuell(db, sid) if k["schluessel"] == "s9"), None)

    def test_feld_mit_gebuchter_entscheidung_steht_im_planinhalt(self):
        sid = self.story_bereit(freigeben=False)
        d = self.entscheidung(sid)
        self.assertEqual(self.ok(self.setzen(sid, d))["ausnahme"], d)
        self.assertEqual(self.zeile(sid)["ausnahme"], d)
        with kern.lesen() as db:
            p = planung.planung_von(db, sid)["id"]
            kriterien = {(k["eintrag"], k["schluessel"]): k for k in planung.planinhalt(db, p)["kriterien"]}
        self.assertEqual(kriterien[(sid, "s9")]["ausnahme"], d)
        self.assertNotIn("ausnahme", kriterien[(sid, "s1")])

    def test_eine_neue_fassung_ohne_feld_hat_keine_ausnahme(self):
        sid = self.story_bereit(freigeben=False)
        self.ok(self.setzen(sid, self.entscheidung(sid)))
        self.ok(self.setzen(sid, "", "Soll: schneller"))
        self.assertEqual(self.zeile(sid)["ausnahme"], "")

    def beantragen(self, sid, messbar, ausnahme=""):
        with self.als("a1-po"):
            return backlog.kriterium_aendern_beantragen(sid, "s9", messbar, "urteil", "Messung fehlte", ausnahme=ausnahme)

    def gesperrt(self, ausnahme=True):
        """Bereite Story einer freigegebenen Planung, s9 ist ein Soll; mit `ausnahme` trägt es das Feld."""
        sid = self.story_bereit(freigeben=False)
        d = self.entscheidung(sid)
        self.ok(self.setzen(sid, d if ausnahme else ""))
        p = self.planung_von(sid)["id"]
        self.teams_fertig(p)
        self.planung_freigeben(p)
        return sid, d

    def ersetzen(self, antrag):
        with self.als("einheit-a-po"):
            kennung = self.ok(backlog.kriterium_zustimmen(antrag))["freigabe"]
        with kern.lesen() as db:
            gegenstand = json.loads(db.execute("SELECT gegenstand FROM freigaben WHERE id = ?", (kennung,)).fetchone()[0])
        with self.als(None):
            self.ok(freigabe.erteilen(kennung, "gruender"))
        return gegenstand

    def test_antrag_nennt_die_ausnahme_neu_und_sie_bleibt(self):
        sid, d = self.gesperrt()
        antrag = self.ok(self.beantragen(sid, "Soll: schnell, auch unter Last", d))
        self.assertEqual((antrag["art"], antrag["gruende"]), ("schaerfen", []))
        for agent in ("einheit-a-po", "qs-pruefer-1"):
            with self.als(agent):
                self.ok(backlog.kriterium_zustimmen(antrag["id"]))
        self.assertEqual((self.zeile(sid)["messbar"], self.zeile(sid)["ausnahme"]), ("Soll: schnell, auch unter Last", d))

    def test_antrag_ohne_ausnahme_laesst_sie_nicht_still_fallen(self):
        sid, d = self.gesperrt()
        antrag = self.ok(self.beantragen(sid, "Soll: schnell, auch unter Last"))
        self.assertEqual((antrag["art"], antrag["gruende"]), ("ersetzen", ["ausnahme_geaendert"]))
        gegenstand = self.ersetzen(antrag["id"])
        self.assertEqual((gegenstand["alt"]["ausnahme"], "ausnahme" in gegenstand["neu"]), (d, False))
        self.assertEqual(self.zeile(sid)["ausnahme"], "")

    def test_antrag_setzt_eine_neue_ausnahme_nur_als_ersetzen(self):
        sid, d = self.gesperrt(ausnahme=False)
        antrag = self.ok(self.beantragen(sid, "Soll: schnell", d))
        self.assertEqual((antrag["art"], antrag["gruende"]), ("ersetzen", ["ausnahme_geaendert"]))
        self.assertEqual(self.ersetzen(antrag["id"])["neu"]["ausnahme"], d)
        self.assertEqual(self.zeile(sid)["ausnahme"], d)

    def test_antrag_mit_ungueltiger_ausnahme_wird_verweigert(self):
        sid, d = self.gesperrt()
        self.nein(self.beantragen(sid, "Soll: schnell, auch unter Last", "D-9999"), "entscheidung_unbekannt")
        self.nein(self.beantragen(sid, "Soll: schnell", d), "kriterium_unveraendert")
        self.nein(self.beantragen(sid, "Muss: schnell", d), "ausnahme_nur_soll_kann")

    def test_feld_wird_verweigert(self):
        sid = self.story_bereit(freigeben=False)
        d = self.entscheidung(sid)
        self.nein(self.setzen(sid, d, "Muss: schnell"), "ausnahme_nur_soll_kann")
        self.nein(self.setzen(sid, d, "schnell"), "ausnahme_nur_soll_kann")
        self.nein(self.setzen(sid, "D-9999"), "entscheidung_unbekannt")
        self.nein(self.setzen(sid, self.entscheidung(sid, "team", "a1-po")), "entscheidung_ebene_zu_tief")
        self.nein(self.setzen(sid, self.entscheidung("S-9999")), "entscheidung_fremd")
        self.nein(self.setzen(sid, d, agent="a1-autor-1"), "kriterien_nur_po")
        self.assertIsNone(self.zeile(sid))

    def test_antrag_mit_ausnahme_nur_im_text_wird_verweigert(self):
        self.mit("G-40")
        sid, p = self.vorlage()
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = 'Soll: schnell, Ausnahme nach D-1', stufe = 'soll' WHERE eintrag = ? AND schluessel = 's1'", (sid,))
        daten = self.nein(self.antrag(p), "planlinter_verstoss")["daten"]
        self.assertEqual([(e["regel"], e["code"], e["kennung"], e["schwere"]) for e in daten["einwaende"]], [("G-40", "ausnahme_nur_im_text", f"{sid}:s1", SCHWERE)])

    def test_antrag_mit_gueltigem_feld_geht_durch(self):
        self.mit("G-40")
        sid = self.story_bereit(freigeben=False)
        self.ok(self.setzen(sid, self.entscheidung(sid)))
        p = self.planung_von(sid)["id"]
        self.teams_fertig(p)
        self.ok(self.antrag(p))

    def test_t33_berichtsautor_prueft_nicht_als_t_am(self):
        sid = self.story_berichtet()
        with kern.transaktion() as db:
            db.execute("UPDATE berichte SET agent = 'a1-teamcoach' WHERE eintrag = ?", (sid,))
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(sid), "ersteller_prueft_nicht")


class WerteVonImPlan(TorFall):
    """S-632 (Planprüfung P-4): das Feld `werte_von` an den Verben, im Planinhalt und im Tor."""
    zeile = AusnahmeImPlan.zeile
    ersetzen = AusnahmeImPlan.ersetzen

    def setzen(self, sid, werte_von, messbar="Soll: Struktur zum Zielbudget", agent="a1-po"):
        with self.als(agent):
            return backlog.kriterium_setzen(sid, "s9", messbar, "urteil", werte_von=werte_von)

    def planinhalt(self, sid):
        with kern.lesen() as db:
            p = planung.planung_von(db, sid)["id"]
            return {(k["eintrag"], k["schluessel"]): k for k in planung.planinhalt(db, p)["kriterien"]}

    def test_p4_feld_am_verb_und_im_planinhalt(self):
        sid = self.story_bereit(freigeben=False)
        self.assertEqual(self.ok(self.setzen(sid, "gruender"))["werte_von"], "gruender")
        self.assertEqual(self.zeile(sid)["werte_von"], "gruender")
        self.assertEqual(self.planinhalt(sid)[(sid, "s9")]["werte_von"], "gruender")
        self.assertNotIn("werte_von", self.planinhalt(sid)[(sid, "s1")])  # ohne Feld bleibt der Plan-Hash, wie er ist
        self.ok(self.setzen(sid, "", "Soll: Struktur"))
        self.assertEqual(self.zeile(sid)["werte_von"], "")

    def test_p4_feld_wird_verweigert(self):
        sid = self.story_bereit(freigeben=False)
        for wert in ("sparring", "Gruender", " ", None, 1):  # kein Vorname als Wert: der Bau ersetzt ihn durch das gültige `gruender`
            with self.subTest(wert=wert):
                self.nein(self.setzen(sid, wert), "werte_von_ungueltig")
        self.nein(self.setzen(sid, "gruender", agent="a1-autor-1"), "kriterien_nur_po")
        self.assertIsNone(self.zeile(sid))

    def test_p4_antrag_aendert_das_feld_nie_still(self):
        sid = self.story_bereit(freigeben=False)
        self.ok(self.setzen(sid, "gruender"))
        p = self.planung_von(sid)["id"]
        self.teams_fertig(p)
        self.planung_freigeben(p)

        def beantragen(werte_von):
            with self.als("a1-po"):
                return backlog.kriterium_aendern_beantragen(sid, "s9", "Soll: Struktur zum Zielbudget, auch je Topf", "urteil", "genauer", werte_von=werte_von)

        self.nein(beantragen("sparring"), "werte_von_ungueltig")
        antrag = self.ok(beantragen(""))
        self.assertEqual((antrag["art"], antrag["gruende"]), ("ersetzen", ["werte_von_geaendert"]))
        gegenstand = self.ersetzen(antrag["id"])
        self.assertEqual((gegenstand["alt"]["werte_von"], "werte_von" in gegenstand["neu"]), ("gruender", False))
        self.assertEqual(self.zeile(sid)["werte_von"], "")

    def test_p4_feld_im_stand_des_ziels_nur_gesetzt(self):
        """S-632, S-498: im Stand der Zielprüfung wie der Messzeitpunkt; ohne Feld bleibt jeder frühere Hash gleich."""
        import zielpruefung
        zeile = {f: "" for f in (*zielpruefung.KRITERIUM_FELDER, "messzeitpunkt", "werte_von")}
        self.assertEqual(zielpruefung.kriterium_felder(zeile), zielpruefung.KRITERIUM_FELDER)
        self.assertEqual(zielpruefung.kriterium_felder({**zeile, "werte_von": "gruender"}), (*zielpruefung.KRITERIUM_FELDER, "werte_von"))

    def test_p4_antrag_mit_gleichem_feld_behaelt_es(self):
        sid = self.story_bereit(freigeben=False)
        self.ok(self.setzen(sid, "gruender"))
        p = self.planung_von(sid)["id"]
        self.teams_fertig(p)
        self.planung_freigeben(p)
        with self.als("a1-po"):
            antrag = self.ok(backlog.kriterium_aendern_beantragen(sid, "s9", "Soll: Struktur zum Zielbudget, auch je Topf", "urteil", "genauer", werte_von="gruender"))
        self.assertEqual((antrag["art"], antrag["gruende"]), ("schaerfen", []))
        for agent in ("einheit-a-po", "qs-pruefer-1"):
            with self.als(agent):
                self.ok(backlog.kriterium_zustimmen(antrag["id"]))
        self.assertEqual(self.zeile(sid)["werte_von"], "gruender")

    def test_p4_antrag_verweigert_mit_regel_id_und_schwere(self):
        self.mit("P-4")
        sid, p = self.vorlage()
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = 'Das Zielbudget ist gesetzt' WHERE eintrag = ? AND schluessel = 's1'", (sid,))
        daten = self.nein(self.antrag(p), "planlinter_verstoss")["daten"]
        self.assertEqual({(e["regel"], e["code"], e["kennung"], e["schwere"]) for e in daten["einwaende"]},
                         {("P-4", "gruenderwert_im_kriterium", f"{sid}:s1", SCHWERE)})

    def test_p4_weg_des_menschen_an_ziel_und_epic(self):
        ohne, mit = cli._kriterien(["k1|Umsatz|urteil", "k2|Struktur zum Zielbudget|urteil|gruender"])
        self.assertEqual((set(ohne), mit["werte_von"]), ({"schluessel", "messbar", "pruefart"}, "gruender"))
        for text in ("k1|Umsatz", "k1|Umsatz|urteil|", "k1|Umsatz|urteil|sparring","k1|a|b|urteil", "k1|Umsatz|urteil|gruender|x"):
            with self.subTest(text=text), self.assertRaises(kern.Verweigert) as fang:
                cli._kriterien([text])
            self.assertEqual(fang.exception.grund, "kriterium_form")
        felder = ("Nutzer", "Nutzen", "Lücke", "hoch", [ohne, mit])
        with self.als(None):
            ziel = self.ok(backlog.ziel_anlegen_mensch("gruender", "Ziel", *felder))["id"]
            epic = self.ok(backlog.epic_anlegen_mensch("gruender", ziel, "Epic", *felder))["id"]
            self.nein(backlog.ziel_anlegen_mensch("gruender", "Ziel", *felder[:-1], [{**mit, "werte_von": "sparring"}]), "werte_von_ungueltig")
        with kern.lesen() as db:
            for eintrag in (ziel, epic):
                self.assertEqual([k["werte_von"] for k in backlog._kriterien_aktuell(db, eintrag)], ["", "gruender"])

    def test_p4_migration_ist_idempotent(self):
        sid = self.story_bereit(freigeben=False)
        with kern.transaktion() as db:
            for tabelle in ("kriterien", "kriterium_antraege"):
                db.execute(f"ALTER TABLE {tabelle} DROP COLUMN werte_von")
            kern._schritt_kriterium_werte_von(db, set())
            db.execute("UPDATE kriterien SET werte_von = 'gruender' WHERE eintrag = ? AND schluessel = 's1'", (sid,))
            kern._schritt_kriterium_werte_von(db, set())
            werte = {z["schluessel"]: z["werte_von"] for z in db.execute("SELECT schluessel, werte_von FROM kriterien WHERE eintrag = ?", (sid,))}
        self.assertEqual(werte["s1"], "gruender")
        self.assertEqual({w for s, w in werte.items() if s != "s1"}, set())


class VoraussetzungenImPlan(TorFall):
    """S-633 (Planprüfung P-5) am echten Plan."""

    def test_p5_antrag_verweigert_und_geht_mit_lieferung_der_vorgaengerin(self):
        self.mit("P-5")
        sid, p = self.vorlage()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET braucht = 'code_gibt_es_' || 'nie' WHERE id = ?", (sid,))
        daten = self.nein(self.antrag(p), "planlinter_verstoss")["daten"]
        self.assertEqual([(e["regel"], e["code"], e["kennung"], e["schwere"]) for e in daten["einwaende"]], [("P-5", "voraussetzung_fehlt", sid, SCHWERE)])
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET braucht = 'plattformen/planlinter.py; planlinter_verstoss; backlog.kriterium_setzen' WHERE id = ?", (sid,))
        self.ok(self.antrag(p))

    def test_p5_abgenommene_release_story_behaelt_die_kante_ueber_die_feature_abhaengigkeit(self):
        ziel = self.ziel_bereit()
        f1, f2 = self.feature_bereit(ziel, etappe="1", etappen=2), self.feature_bereit(ziel, etappe="1")
        self.phase_teams(f1)
        liefernde, release, wartende = self.story_entwurf(f1), self.story_entwurf(f2), self.story_entwurf(f2)
        with kern.transaktion() as db:
            p = planung.planung_von(db, wartende)["id"]
            db.execute("INSERT INTO abhaengigkeiten (id, planung, von_feature, auf_feature, grund, status, angefragt_von, erstellt) "
                       "VALUES ('AB-T1', ?, ?, ?, 'x', 'angenommen', 'einheit-a-po', ?)", (p, f2, f1, kern.jetzt_iso()))
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', 't')", (wartende, release))
            db.execute("INSERT INTO release_kennzeichen (eintrag, von, ts) VALUES (?, 'a1-po', 't')", (release,))
            db.execute("UPDATE eintraege SET erzeugt = 'code_von_der_ersten' WHERE id = ?", (liefernde,))
            db.execute("UPDATE eintraege SET braucht = 'code_von_der_ersten', etappe_sprint = '2' WHERE id = ?", (wartende,))
            for status in ("bereit", "abgenommen"):
                with self.subTest(status=status):
                    db.execute("UPDATE eintraege SET status = ? WHERE id IN (?, ?)", (status, liefernde, release))
                    gelesen = planlinter.plan_lesen(db, p)
                    self.assertEqual(gelesen["lieferungen"][release]["kanten"], [liefernde])
                    self.assertEqual([f for f in planlinter._p5(gelesen, {}) if f[0] == wartende], [])

    def test_p5_lieferungen_aus_der_datenbank(self):
        feature = self.feature_bereit()
        s1, s2 = self.story_entwurf(feature), self.story_entwurf(feature)
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_setzen(s2, s1))
        with kern.transaktion() as db:
            p = planung.planung_von(db, s1)["id"]
            db.execute("UPDATE eintraege SET erzeugt = 'code_von_der_ersten', status = 'abgenommen' WHERE id = ?", (s1,))
            db.execute("UPDATE eintraege SET braucht = 'code_von_der_ersten' WHERE id = ?", (s2,))
            db.execute("INSERT INTO release_kennzeichen (eintrag, von, ts) VALUES (?, 'a1-po', 't')", (s1,))
            gelesen = planlinter.plan_lesen(db, p)
            self.assertEqual((gelesen["lieferungen"][s1]["release"], gelesen["lieferungen"][s2]["kanten"]), (True, [s1]))
            self.assertEqual(planlinter._p5(gelesen, {}), [])
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (s1,))
            self.assertEqual([f[:2] for f in planlinter._p5(planlinter.plan_lesen(db, p), {})], [(s2, "voraussetzung_fehlt")])


class FachreviewAmZielImTor(TorFall):
    """S-525 (R-19) am echten Plan: das Verb nimmt die Prüfart am Ziel an, das Tor prüft sie."""

    def ziel_mit_fachreview(self):
        sid, p = self.vorlage()
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET pruefart = 'fachreview', pruefung = 'security' WHERE eintrag LIKE 'Z-%' OR eintrag = ?", (sid,))
            db.execute("UPDATE eintraege SET aendert = 'plattformen/a.py' WHERE id = ?", (sid,))
        return sid, p

    def funde(self, p, faehig):
        with mock.patch("fachreview.regeln", return_value={"security": {"faehigkeit": "x", "pfade": ["plattformen/*"]}}), \
                mock.patch("fachreview.faehige", return_value=faehig), kern.lesen() as db:
            return [e["code"] for e in planlinter.pruefen(db, p)]

    def test_r19_tor_am_echten_plan(self):
        self.mit("R-19")
        _, p = self.ziel_mit_fachreview()
        self.assertEqual(self.funde(p, ["a1-teamcoach"]), [])
        self.assertEqual(set(self.funde(p, [])), {"fachreview_unmoeglich"})

    def test_r19_und_l7_am_echten_plan_mit_gemischten_pfaden(self):
        self.mit("R-19", "L7")
        sid = self.story_bereit(freigeben=False)
        with kern.lesen() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (sid,)).fetchone()[0]
        zweite = self.story_bereit(feature, freigeben=False)
        p = self.planung_von(sid)["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET pruefart = 'fachreview', pruefung = 'security' WHERE eintrag LIKE 'Z-%' OR eintrag IN (?, ?)", (sid, zweite))
            db.execute("UPDATE eintraege SET aendert = 'plattformen/a.py' WHERE id = ?", (sid,))
            db.execute("UPDATE eintraege SET aendert = 'docs/b.md' WHERE id = ?", (zweite,))
        self.assertEqual(self.funde(p, ["a1-teamcoach"]), [])
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET aendert = 'docs/a.md' WHERE id = ?", (sid,))
        self.assertEqual(self.funde(p, ["a1-teamcoach"]), ["fachreview_unmoeglich"])

    def test_r19_antrag_verweigert_mit_regel_id_und_schwere(self):
        self.mit("R-19")
        _, p = self.vorlage()
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET pruefart = 'fachreview', pruefung = 'unbekannt' WHERE eintrag LIKE 'Z-%'")
            with self.assertRaises(kern.Verweigert) as fang:
                planlinter.tor(db, p)
        self.assertEqual((fang.exception.grund, fang.exception.daten["regel"], fang.exception.daten["schwere"]), ("planlinter_verstoss", "R-19", SCHWERE))


class MessakteurImPlan(TorFall):
    """S-523 am echten Plan, dazu die Regressionen T-12 und T-18."""

    def messakteure(self, sid, **felder):
        zeile = {"misst": "", "messbar": "m", "pruefart": "urteil", "pruefung": "", **felder}
        m = kern.modell()
        with kern.lesen() as db:
            eintrag = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone())
            eintrag["teams"] = [eintrag["team"]] if eintrag["ebene"] == "story" else planung._feature_teams(db, sid)
        return planlinter.messakteure(zeile, eintrag, m)

    def test_messakteure_je_rolle(self):
        feature = self.feature_bereit()
        sid = self.story_entwurf(feature)
        for misst, wer in (("", ["a1-po"]), ("T-PO", ["a1-po"]), ("T-AM", ["a1-teamcoach"]), ("T-UT", ["a1-autor-1", "a1-autor-2"]), ("Prüfzelle", ["qs-pruefer-1"]),
                           ("Architekt", ["unternehmensarchitekt"]), ("Gruender", ["mensch:gruender"]), ("E-PO", ["einheit-a-po"]), ("Plattform", []), ("Fremd", None)):
            with self.subTest(misst=misst):
                self.assertEqual(self.messakteure(sid, misst=misst), wer)
        self.assertEqual(self.messakteure(feature), ["einheit-a-po"])
        self.assertEqual(self.messakteure(sid, pruefart="test"), [])
        self.assertIsNone(self.messakteure(sid, pruefart="fachreview", pruefung="unbekannt"))

    def test_niemand_bestimmbar_ist_nie_die_plattform(self):
        sid = self.story_entwurf(self.feature_bereit())
        m = kern.modell()
        fach = {"misst": "", "messbar": "m", "pruefart": "fachreview", "pruefung": "security"}
        eintrag = {"id": sid, "ebene": "story", "einheit": "", "teams": ["A1"]}
        with mock.patch("fachreview.regeln", return_value={"security": {"faehigkeit": "x"}}), mock.patch("fachreview.faehige", return_value=[]):
            self.assertIsNone(planlinter.messakteure(fach, eintrag, m))  # niemand im Team
        for pruefer, misst in (("ist_pruefzelle", "Prüfzelle"), ("ist_architekt", "Architekt")):
            with self.subTest(misst=misst), mock.patch.object(kern, pruefer, return_value=False):
                self.assertIsNone(planlinter.messakteure({**fach, "pruefart": "urteil", "misst": misst}, eintrag, m))

    def test_fachreview_oberhalb_der_story_ist_vererbt(self):
        """B-k4: Fachreview als Prüfart am Ziel. Ohne Fähige sperrt es dort nicht, an der Story darunter schon; gesetzt von einem Fähigen sperrt es auch dort."""
        m = kern.modell()
        fach = {"misst": "", "messbar": "m", "pruefart": "fachreview", "pruefung": "security"}
        with mock.patch("fachreview.regeln", return_value={"security": {"faehigkeit": "x"}}), mock.patch("fachreview.faehige", return_value=[]) as faehige:
            for ebene in ("feature", "epic", "ziel"):
                self.assertEqual(planlinter.messakteure(fach, {"id": "X", "ebene": ebene, "teams_darunter": {"A1"}}, m), [])
                self.assertIsNone(planlinter.messakteure({**fach, "pruefung": "unbekannt"}, {"id": "X", "ebene": ebene}, m))
            self.assertIsNone(planlinter.messakteure(fach, {"id": "S-1", "ebene": "story", "teams": ["A1"]}, m))
            faehige.return_value = ["a1-teamcoach"]
            self.assertEqual(planlinter.messakteure(fach, {"id": "Z-1", "ebene": "ziel", "teams_darunter": {"A1"}}, m), ["a1-teamcoach"])

    def test_zielabnahme_ist_die_einzige_ausnahme_am_ziel(self):
        m = kern.modell()
        for ebene in ("epic", "ziel"):
            for pruefart in ("urteil", "zahl"):
                zeile = {"misst": "", "messbar": "m", "pruefart": pruefart, "pruefung": ""}
                self.assertEqual(planlinter.messakteure(zeile, {"id": "Z-1", "ebene": ebene}, m), [])
                self.assertIsNone(planlinter.messakteure({**zeile, "misst": "T-UT"}, {"id": "Z-1", "ebene": ebene, "teams_darunter": {"A1"}}, m))

    def test_plan_mit_zielkriterium_ohne_messakteur_geht_durch(self):
        self.mit("L10")
        sid = self.story_bereit(freigeben=False)
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET misst = 'Prüfzelle', ort = 'aussen_notiz' WHERE eintrag NOT LIKE 'Z-%'")
            p = planung.planung_von(db, sid)["id"]
            self.assertEqual(planlinter.pruefen(db, p), [])
            db.execute("UPDATE kriterien SET pruefart = 'fachreview', pruefung = 'security' WHERE eintrag LIKE 'Z-%'")
            with mock.patch("fachreview.regeln", return_value={"security": {"faehigkeit": "x", "pfade": ["*"]}}), mock.patch("fachreview.faehige", return_value=["a1-autor-1"]):
                ziel = [k for k in planlinter.plan_lesen(db, p)["kriterien"] if k["ebene"] == "ziel"]
                self.assertEqual([k["messakteure"] for k in ziel], [["a1-autor-1"]])
                self.assertEqual(planlinter.pruefen(db, p), [])

    def test_antrag_verweigert_wenn_der_setzer_selbst_misst(self):
        self.mit("L10")
        sid = self.story_bereit(freigeben=False)
        with kern.lesen() as db:
            p = planung.planung_von(db, sid)["id"]
            funde = planlinter.pruefen(db, p)
        self.assertIn((f"{sid}:s1", "misst_setzer"), [(e["kennung"], e["code"]) for e in funde])
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'vorlage' WHERE id = ?", (p,))
            # Was sonst im Planantrag fehlt, ist hier nicht der Gegenstand.
            with self.assertRaises(kern.Verweigert) as fang:
                planlinter.tor(db, p)
        self.assertEqual((fang.exception.grund, fang.exception.daten["regel"], fang.exception.daten["schwere"]), ("planlinter_verstoss", "L10", SCHWERE))

    def test_plan_mit_fremdem_messakteur_geht_durch(self):
        self.mit("L10")
        sid = self.story_bereit(freigeben=False)
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET misst = 'Prüfzelle', ort = 'aussen_notiz'")
            p = planung.planung_von(db, sid)["id"]
            self.assertEqual(planlinter.pruefen(db, p), [])

    def test_t12_team_fertig_ohne_sprint_oder_schaetzung_wird_verweigert(self):
        sid = self.story_bereit(freigeben=False)
        p = self.planung_von(sid)["id"]
        with self.als("a1-po"):
            luecken = self.nein(planung.team_fertig(p), "team_nicht_fertig")["daten"]["luecken"]
        self.assertTrue(any(l.startswith("sprint_ungeschaetzt:") for l in luecken), luecken)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET sprint = '' WHERE id = ?", (sid,))
        with self.als("a1-po"):
            self.assertIn(f"story_ohne_sprint:{sid}", self.nein(planung.team_fertig(p), "team_nicht_fertig")["daten"]["luecken"])

    def test_t18_ablehnung_ohne_impuls_art_hat_keinen_standard(self):
        self.mit("L1")
        sid, p = self.vorlage()
        antrag = self.ok(self.antrag(p))["id"]
        with self.als(None):
            self.nein(freigabe.ablehnen(antrag, "gruender", "neu schneiden"), "impuls_art_fehlt")
            self.assertEqual(self.planung_von(sid)["status"], "beantragt")
            self.ok(freigabe.ablehnen(antrag, "gruender", "neu schneiden", "schnitt"))
        self.assertEqual(self.planung_von(sid)["status"], "einheiten")

    def test_t18_ein_leerer_wert_ist_nie_der_standard(self):
        sid, p = self.vorlage()
        antrag = self.ok(self.antrag(p))["id"]
        with self.als(None):
            self.nein(freigabe.ablehnen(antrag, "gruender", "Ziele genauer", ""), "impuls_art_ungueltig")
        self.assertEqual(self.planung_von(sid)["status"], "beantragt")

    def test_t18_ohne_tor_bleibt_der_standard(self):
        sid, p = self.vorlage()
        antrag = self.ok(self.antrag(p))["id"]
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "Ziele genauer"))
        self.assertEqual(self.planung_von(sid)["status"], "impuls")


H5_SCHWERE = "testschwere"  # Schwere der Zeile H-5 in den Testdaten; keine Schwere des Planprüfers, damit die Meldung sie eindeutig nennt


def h5_daten(*checkliste, tor="an"):
    """Gültige Daten des Plan-Linters mit Testwerten: Tor `tor`, die Zeile H-5 mit `H5_SCHWERE`, alle anderen mit hoch, dazu diese Zeilen der Checkliste."""
    daten = copy.deepcopy(planlinter.laden())
    daten.update(tor=tor, schweren=["hoch", "mittel", H5_SCHWERE], checkliste=[dict(z) for z in checkliste])
    daten["regeln"] = [{**z, "schwere": H5_SCHWERE if z["regel"] == "H-5" else "hoch"} for z in daten["regeln"]]
    return daten


def h5_zeile(regel="PF-7", schwere="mittel", sperrt=False):
    return {"regel": regel, "version": 1, "schwere": schwere, "sperrt": sperrt, "impuls_art": "schnitt", "adressat": "Test", "quelle": "Test"}


class ZweiChecklisten(unittest.TestCase):
    """S-522, Nacharbeit „Zwei Checklisten … sind zu einer zu führen“: Mit H-5 widerspricht die Checkliste des Plan-Linters der des Planprüfers nicht.
    Fail-closed, ohne Werte einzutragen. Alle Schweren sind Testwerte."""
    PAKET = Befunde.PAKET

    def liste(self, **schweren):
        """Die ausgelieferte Checkliste des Planprüfers, mit `schweren` je Regel-ID gesetzt."""
        liste = copy.deepcopy(planpruefer.checkliste())
        for regel in liste["regeln"]:
            regel["schwere"] = schweren.get(regel["id"].replace("-", "_"), regel["schwere"])
        return liste

    def abweichend(self, daten, liste=None):
        with self.assertRaises(kern.Verweigert) as fang:
            planpruefer.checkliste_abgleichen(daten, liste or self.liste())
        self.assertEqual((fang.exception.grund, fang.exception.daten["fehler"]), ("planlinter_ungueltig", ["checkliste: abweichend_von_planpruefer"]))
        return fang.exception.daten["regeln"]

    def bericht(self, daten, h5=True, befunde=()):
        ergebnis = {"planung": "PL-1", "plan_hash": "a" * 64, "urteil": "bestanden", "befunde": list(befunde)}
        with mock.patch.object(planlinter, "laden", side_effect=lambda: copy.deepcopy(daten)):
            return planpruefer.bericht_pruefen(ergebnis, self.PAKET, h5=h5)

    def test_s522_negativ_regel_id_fehlt_beim_planpruefer(self):
        self.assertEqual(self.abweichend(h5_daten(h5_zeile("R-99"), h5_zeile("PF-7"))), ["R-99"])

    def test_s522_negativ_schwere_weicht_von_der_gesetzten_ab(self):
        self.assertEqual(self.abweichend(h5_daten(h5_zeile("PF-7", "mittel")), self.liste(PF_7="hoch")), ["PF-7"])

    def test_s522_negativ_schwere_ist_keine_des_planpruefers(self):
        self.assertEqual(self.abweichend(h5_daten(h5_zeile("PF-7", H5_SCHWERE))), ["PF-7"])

    def test_s522_einig_heisst_leer_oder_gleich(self):
        daten = h5_daten(h5_zeile("PF-7", "mittel"), h5_zeile("PF-1", "hoch"))
        for liste in (self.liste(), self.liste(PF_7="", PF_1=""), self.liste(PF_7="", PF_1="hoch")):
            self.assertEqual(set(planpruefer.checkliste_abgleichen(daten, liste)), {"PF-1", "PF-7"})
        self.assertEqual(self.abweichend(daten, self.liste(PF_1="mittel")), ["PF-1"])

    def test_s522_negativ_der_bericht_wird_mit_h5_verweigert(self):
        """Auch ohne einen Befund: Die abweichende Checkliste allein hält den Bericht auf."""
        with self.assertRaises(kern.Verweigert) as fang:
            self.bericht(h5_daten(h5_zeile("PF-7"), h5_zeile("R-99")))
        self.assertEqual((fang.exception.grund, fang.exception.daten["fehler"], fang.exception.daten["regeln"]),
                         ("planlinter_ungueltig", ["checkliste: abweichend_von_planpruefer"], ["R-99"]))
        self.assertEqual(self.bericht(h5_daten(h5_zeile("PF-7"))), "bestanden")

    def test_s522_ohne_h5_gilt_der_abgleich_nicht(self):
        """Tor aus oder `h5` falsch (Bestand): Der Bericht bleibt, wie er war; der Abgleich lockert nichts und verschärft dort nichts."""
        falsch = h5_daten(h5_zeile("R-99"))
        self.assertEqual(self.bericht(falsch, h5=False), "bestanden")
        self.assertEqual(self.bericht(h5_daten(h5_zeile("R-99"), tor="aus")), "bestanden")

    def test_s522_ausgeliefert_ist_die_checkliste_leer_und_verweigert(self):
        """Nicht geraten: Die Werte setzt der Gründer; die leere Liste des Plan-Linters hält jeden Bericht mit H-5 auf, auch wenn die Fragen des Planprüfers
        seit S-1675 ihre Schwere tragen."""
        self.assertEqual((planlinter.laden()["checkliste"], {r["schwere"] for r in planpruefer.checkliste()["regeln"]}), ([], {"hoch", "mittel"}))
        with self.assertRaises(kern.Verweigert) as fang:
            planpruefer.checkliste_abgleichen(h5_daten())
        self.assertEqual((fang.exception.grund, fang.exception.daten["fehler"]), ("planlinter_ungueltig", ["checkliste: leer"]))


class H5AufDemWerkzeugweg(test_s485_rechte.S485Test):
    """S-522 (k1) nach S-485: H-5 auf dem echten Weg des Planprüfers, dem Werkzeug `backlog.pruefung_abgeben`. Kein zweites Werkzeug, kein zweiter Schalter:
    Den Schalter `planpruefung.werkzeug_an` setzt hier nur `ein()` aus der Fixture, über den Weg des Gründers im Terminal. Planprüfer, Tor und Checkliste
    ersetzen nur die Fixture und `planlinter.laden`."""

    def linter(self, *checkliste, tor="an"):
        daten = h5_daten(*(checkliste or (h5_zeile(),)), tor=tor)
        return mock.patch.object(planlinter, "laden", side_effect=lambda: copy.deepcopy(daten))

    def pflicht(self):
        self.sql("UPDATE planungen SET planlinter = 'pflicht' WHERE id = ?", self.p)

    def zitierter(self, **mehr):
        """Ein Befund zu PF-7 mit Kennung und Zitat aus dem Eingabepaket."""
        with kern.lesen() as db:
            was = db.execute("SELECT was FROM eintraege WHERE id = ?", (self.story,)).fetchone()[0]
        return test_planfreigabe.befund(**{"regel": "PF-7", "kennung": self.story, "zitat": was, **mehr})

    def keine_wirkung(self):
        self.assertEqual(self.berichte(), 0)
        self.assertEqual([e for e in self.kette() if e["art"] == "planung.pruefung"], [])

    def test_s522_aus_bleibt_aus(self):
        """Ausgeliefert: Schalter des Werkzeugs aus, Tor aus, Planprüfer aus. Ein Befund mit falscher Schwere erreicht nichts; auch Tor und Planprüfer an
        öffnen den Weg nicht, solange der Schalter aus ist."""
        befund = self.zitierter(schwere="hoch")
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            with kern.lesen() as db:
                self.assertEqual((planlinter.schalter(), planpruefung.eingeschaltet(db), planlinter.aktiv(db, self.p)), ("aus", False, False))
            self.nein(self.abgeben(urteil="nicht_bestanden", befunde=[befund]), planpruefung.WERKZEUG_AUS)
        self.pflicht()
        with self.linter():
            self.nein(self.abgeben(urteil="nicht_bestanden", befunde=[befund]), planpruefung.WERKZEUG_AUS)
        self.assertEqual((self.an(), self.zeilen_schalter()), (False, 0), "der Test setzt den Schalter nicht")
        self.keine_wirkung()

    def test_s522_negativ_abweichende_schwere_meldet_h5_mit_schwere(self):
        """k1 im Wortlaut auf dem echten Weg: Regel-ID H-5 und die Schwere ihrer Zeile, mit dem Negativfall „Schwere weicht ab“."""
        self.ein()
        self.pflicht()
        with self.linter():
            daten = self.nein(self.abgeben(urteil="nicht_bestanden", befunde=[self.zitierter(schwere="hoch")]), "planlinter_verstoss")["daten"]
        self.assertEqual((daten["regel"], daten["schwere"]), ("H-5", H5_SCHWERE))
        self.assertEqual([(e["regel"], e["schwere"], e["code"], e["kennung"]) for e in daten["einwaende"]], [("H-5", H5_SCHWERE, "schwere_abweichend", self.story)])
        self.keine_wirkung()

    def test_s522_gegenfall_gleiche_schwere_mit_zitat_geht_durch(self):
        self.ein()
        self.pflicht()
        with self.linter():
            self.lesen_alles()  # S-1673
            antwort = self.ok(self.abgeben(befunde=[self.zitierter(schwere="mittel")]))
        self.assertEqual(antwort, {"id": antwort["id"], "urteil": "bestanden"})
        verb = self.letzter("planung.pruefung")
        self.assertEqual((verb["agent"], verb["daten"]["id"], verb["daten"]["ergebnis"], self.berichte()), (test_s485_rechte.PRUEFER, antwort["id"], "bestanden", 1))

    def test_s522_negativ_zwei_checklisten_auf_dem_werkzeugweg(self):
        """Der Befund selbst hält H-5; die Zeile R-99 fehlt beim Planprüfer, also verweigert der Weg fail-closed."""
        self.ein()
        self.pflicht()
        with self.linter(h5_zeile(), h5_zeile("R-99")):
            daten = self.nein(self.abgeben(befunde=[self.zitierter(schwere="mittel")]), "planlinter_ungueltig")["daten"]
        self.assertEqual((daten["fehler"], daten["regeln"]), (["checkliste: abweichend_von_planpruefer"], ["R-99"]))
        self.keine_wirkung()


class ZweiChecklistenNachDemBericht(test_planfreigabe.MitAntrag):
    """S-522, Nachbesserung Befund 1: Der Abgleich der zwei Checklisten gilt auch an den Bedingungen der Planfreigabe, fail-closed, nicht nur am Eingang.
    Die Checkliste des Plan-Linters geht nicht in `eingabe_sha256` ein; eine Abweichung nach dem Bericht fiele sonst nur dort auf. Alle Werte sind Testwerte."""

    def linter(self, *checkliste, tor="an"):
        daten = h5_daten(*checkliste, tor=tor)
        return mock.patch.object(planlinter, "laden", side_effect=lambda: copy.deepcopy(daten))

    def zitierter(self):
        with kern.lesen() as db:
            was = db.execute("SELECT was FROM eintraege WHERE id = ?", (self.story,)).fetchone()[0]
        return test_planfreigabe.befund(schwere="mittel", kennung=self.story, zitat=was)

    def test_s522_befund_abweichung_nach_dem_bericht_haelt_die_bedingungen_auf(self):
        self.sql("UPDATE planungen SET planlinter = 'pflicht' WHERE id = ?", self.p)
        with self.linter(h5_zeile()):
            kennung = self.ok(self.bericht("bestanden", [self.zitierter()]))["id"]
            self.assertEqual(self.bedingungen()["pruefung"], kennung)
        # Regel-ID fehlt beim Planprüfer; Schwere ist keine des Planprüfers. Der Befund des Berichts hält H-5 in beiden Fällen.
        for checkliste, regeln in (((h5_zeile(), h5_zeile("R-99")), ["R-99"]), ((h5_zeile(), h5_zeile("PF-1", H5_SCHWERE)), ["PF-1"])):
            with self.subTest(regeln=regeln), self.linter(*checkliste):
                with self.assertRaises(kern.Verweigert) as fang:
                    self.bedingungen()
                self.assertEqual((fang.exception.grund, fang.exception.daten["fehler"], fang.exception.daten["regeln"]),
                                 ("planlinter_ungueltig", ["checkliste: abweichend_von_planpruefer"], regeln))
        # Gegenfälle: einig, oder ohne H-5 (Tor aus) gilt der Abgleich nicht, wie in `bericht_pruefen`.
        with self.linter(h5_zeile(), h5_zeile("PF-1", "hoch")):
            self.assertEqual(self.bedingungen()["pruefung"], kennung)
        with self.linter(h5_zeile("R-99"), tor="aus"):
            self.assertEqual(self.bedingungen()["pruefung"], kennung)


if __name__ == "__main__":
    unittest.main()
