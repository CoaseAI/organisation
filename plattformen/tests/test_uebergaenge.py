"""S-390, S-648: Übergangstabelle der Story-, Ziel- und Planungszustände. Je Zeile ein Test, ein Negativtest für nicht erlaubte Übergänge.
Für Ziele (S-648) laufen zusätzlich die echten Wege der Plattform; ein Trigger schreibt jeden Statuswechsel eines Ziels mit.
S-649: onhold ist in allen drei Tabellen Endzustand und etwas anderes als wartet_mensch.
S-733 (E3, Entscheidung des Gründers 03.12.): Eingang und Rückkehr von wartet_mensch haben noch keinen Weg im Code (OHNE_WEG_IM_CODE)."""
import copy
import re
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest  # noqa: F401  (setzt sys.path)

import backlog
import freigabe
import kern
import planung
import praedikate
import uebergaenge
import uebergaenge_warten

# S-648: Die einzige Zeile, die aus einem Endzustand herausführt. Der Code nutzt sie, der Befund ablauf-7 (OFFEN.md) ist offen.
OFFEN_AUS_DEM_ENDE = {("ziel", "abgenommen", "entwurf", "ablauf-7")}
# S-649: Für Ziel und Planung nennt noch keine Quelle, aus welchem Zustand onhold erreicht wird (OFFEN.md, onhold-eingang).
OHNE_EINGANG = {("ziel", "onhold"), ("planung", "onhold")}
# S-733 (E3): Zeilen der Zieltabelle ohne Weg im Code, Eingang und Rückkehr von wartet_mensch (OFFEN.md, onhold-wartet-mensch). Kein Code setzt den Zustand.
OHNE_WEG_IM_CODE = {("ziel", "bereit", "wartet_mensch"), ("ziel", "wartet_mensch", "bereit")}
DREI = ("story", "ziel", "planung")


class Tabelle(unittest.TestCase):
    def test_alle_ebenen_vorhanden(self):
        self.assertEqual(set(uebergaenge.EBENEN), {"story", "ziel", "planung"})
        for ebene in uebergaenge.EBENEN:
            self.assertTrue(uebergaenge.zeilen(ebene))

    def test_zeilen_wohlgeformt_und_eindeutig(self):
        for ebene in uebergaenge.EBENEN:
            zustaende = uebergaenge.zustaende(ebene)
            paare = []
            for z in uebergaenge.zeilen(ebene):
                self.assertIn(z["nach"], zustaende)
                self.assertTrue(z["von"] is None or z["von"] in zustaende)
                self.assertTrue(z["ereignis"] and z["quelle"])
                paare.append((z["von"], z["nach"], z["ereignis"]))
            self.assertEqual(len(paare), len(set(paare)))

    def test_ende_hat_keinen_ausgang_ausser_dem_offenen_befund(self):
        ausgaenge = {(ebene, z["von"], z["nach"], z.get("offen")) for ebene in uebergaenge.EBENEN for z in uebergaenge.zeilen(ebene)
                     if z["von"] in uebergaenge.laden()[ebene]["ende"]}
        self.assertEqual(ausgaenge, OFFEN_AUS_DEM_ENDE)

    def test_jeder_zustand_erreichbar(self):
        ohne = set()
        for ebene in uebergaenge.EBENEN:
            nach = {z["nach"] for z in uebergaenge.zeilen(ebene)}
            self.assertLessEqual(nach, set(uebergaenge.zustaende(ebene)))
            ohne |= {(ebene, zustand) for zustand in set(uebergaenge.zustaende(ebene)) - nach}
        self.assertEqual(ohne, OHNE_EINGANG)

    def test_negativ_nicht_erlaubter_uebergang_wird_verweigert(self):
        with self.assertRaises(kern.Verweigert) as r:
            uebergaenge.pruefen("story", "abgenommen", "bereit")
        self.assertEqual(r.exception.grund, "uebergang_nicht_erlaubt")

    def test_negativ_alle_nicht_gelisteten_paare(self):
        for ebene in uebergaenge.EBENEN:
            zustaende = uebergaenge.zustaende(ebene)
            gelistet = {(z["von"], z["nach"]) for z in uebergaenge.zeilen(ebene)}
            for von in zustaende:
                for nach in zustaende:
                    if (von, nach) in gelistet:
                        uebergaenge.pruefen(ebene, von, nach)
                    else:
                        with self.assertRaises(kern.Verweigert, msg=f"{ebene} {von}->{nach}"):
                            uebergaenge.pruefen(ebene, von, nach)

    def test_negativ_story_ohne_teamprufung_nicht_abnehmbar(self):
        for von in ("bereit", "gezogen", "in_arbeit", "geprueft_team", "zurueck"):
            with self.assertRaises(kern.Verweigert):
                uebergaenge.pruefen("story", von, "abgenommen")

    def test_unbekannte_ebene_verweigert(self):
        with self.assertRaises(kern.Verweigert) as r:
            uebergaenge.pruefen("epic", "entwurf", "bereit")
        self.assertEqual(r.exception.grund, "ebene_unbekannt")

    def test_negativ_nicht_aufgefuehrter_uebergang_eines_ziels_wird_verweigert(self):
        for von, nach in (("entwurf", "abgenommen"), ("verworfen", "bereit"), ("verworfen", "entwurf"), ("abgenommen", "bereit"), ("abgenommen", "verworfen"),
                          ("bereit", "bereit"), (None, "abgenommen"), (None, "verworfen"), ("bereit", "gezogen")):
            with self.subTest(von=von, nach=nach), self.assertRaises(kern.Verweigert) as r:
                uebergaenge.pruefen("ziel", von, nach)
            self.assertEqual(r.exception.grund, "uebergang_nicht_erlaubt")

    def test_s733_ohne_weg_im_code_ist_benannt(self):
        """Die Ausnahmen von ZielwegeImCode sind Zeilen der Tabelle, die selbst sagen, dass sie keinen Weg im Code haben."""
        for ebene, von, nach in OHNE_WEG_IM_CODE:
            with self.subTest(von=von, nach=nach):
                (zeile,) = [z for z in uebergaenge.zeilen(ebene) if (z["von"], z["nach"]) == (von, nach)]
                self.assertIn("noch kein Weg im Code", zeile["quelle"])
                self.assertIn("wartet_mensch", (von, nach))


def onhold_fehler(daten, praedikat_daten):
    """S-649: Fehler je Tabelle als (Ebene, Fehler). Leer heißt: onhold ist Endzustand und von wartet_mensch getrennt."""
    fehler = []
    for ebene in DREI:
        tabelle = daten[ebene]
        if "onhold" not in tabelle["zustaende"]:
            fehler.append((ebene, "onhold_fehlt"))
        if "onhold" not in tabelle["ende"]:
            fehler.append((ebene, "onhold_kein_ende"))
        if any(z["von"] == "onhold" for z in tabelle["uebergaenge"]):
            fehler.append((ebene, "onhold_hat_ausgang"))
        am_ende = {z: praedikate.gilt(tabelle["ende_praedikat"], {"status": z}, praedikat_daten) for z in ("onhold", "wartet_mensch")}
        if not am_ende["onhold"]:
            fehler.append((ebene, "onhold_nicht_im_ende_praedikat"))
        if "wartet_mensch" in tabelle["ende"] or am_ende["wartet_mensch"]:
            fehler.append((ebene, "faellt_mit_wartet_mensch_zusammen"))
    return fehler


class Onhold(unittest.TestCase):
    """S-649 (A-k21; D-6, G-29, P-16): onhold als Endzustand von Story, Ziel und Planung, getrennt von wartet_mensch."""

    def fehler(self, aendern=None, praedikat_daten=None):
        daten = uebergaenge.laden()
        if aendern:
            aendern(daten)
        return onhold_fehler(daten, praedikat_daten or praedikate.laden())

    def test_onhold_ist_endzustand_aller_drei_tabellen(self):
        self.assertEqual(self.fehler(), [])
        for ebene in DREI:
            for nach in uebergaenge.zustaende(ebene):
                with self.subTest(ebene=ebene, nach=nach), self.assertRaises(kern.Verweigert) as r:
                    uebergaenge.pruefen(ebene, "onhold", nach)
                self.assertEqual(r.exception.grund, "uebergang_nicht_erlaubt")

    def test_onhold_ist_nicht_wartet_mensch_und_kein_wartezustand(self):
        abgrenzung = uebergaenge.laden()["onhold"]
        self.assertEqual((abgrenzung["art"], abgrenzung["nicht"]), ("endzustand", "wartet_mensch"))
        for name, tabelle in uebergaenge_warten.laden()["tabellen"].items():
            with self.subTest(tabelle=name):
                self.assertNotIn("onhold", tabelle["zustaende"])
                self.assertFalse(praedikate.gilt(tabelle["warten_praedikat"], {"status": "onhold"}))

    def test_negativ_onhold_fehlt_in_einer_tabelle(self):
        for ebene in DREI:
            def weg(daten):
                daten[ebene]["zustaende"].remove("onhold")
                daten[ebene]["ende"].remove("onhold")
            with self.subTest(ebene=ebene):
                self.assertEqual(self.fehler(weg), [(ebene, "onhold_fehlt"), (ebene, "onhold_kein_ende")])

    def test_negativ_onhold_ist_kein_endzustand(self):
        for ebene in DREI:
            with self.subTest(ebene=ebene):
                self.assertEqual(self.fehler(lambda d: d[ebene]["ende"].remove("onhold")), [(ebene, "onhold_kein_ende")])

    def test_negativ_onhold_hat_einen_ausgang(self):
        for ebene in DREI:
            for nach in ("onhold", "verworfen"):
                zeile = {"von": "onhold", "nach": nach, "ereignis": "weiter", "quelle": "Test"}
                with self.subTest(ebene=ebene, nach=nach):
                    self.assertEqual(self.fehler(lambda d: d[ebene]["uebergaenge"].append(zeile)), [(ebene, "onhold_hat_ausgang")])

    def test_negativ_onhold_faellt_mit_wartet_mensch_zusammen(self):
        for ebene in DREI:
            def umbenannt(daten):
                for liste in (daten[ebene]["zustaende"], daten[ebene]["ende"]):
                    liste[liste.index("onhold")] = "wartet_mensch"
            with self.subTest(ebene=ebene, fall="umbenannt"):
                self.assertEqual(self.fehler(umbenannt),
                                 [(ebene, "onhold_fehlt"), (ebene, "onhold_kein_ende"), (ebene, "faellt_mit_wartet_mensch_zusammen")])
            with self.subTest(ebene=ebene, fall="beide_am_ende"):
                self.assertEqual(self.fehler(lambda d: d[ebene]["ende"].append("wartet_mensch")), [(ebene, "faellt_mit_wartet_mensch_zusammen")])
            with self.subTest(ebene=ebene, fall="praedikat"):
                kaputt = praedikate.laden()
                kaputt["praedikate"][f"{ebene}_am_ende"]["ausdruck"]["in"].append("wartet_mensch")
                self.assertEqual(self.fehler(praedikat_daten=kaputt), [(ebene, "faellt_mit_wartet_mensch_zusammen")])


def _name(ebene, z):
    roh = f"{ebene}_{z['von'] or 'anlage'}_{z['nach']}_{z['ereignis']}"
    return "test_zeile_" + re.sub(r"\W", "_", roh)


def _zeile_test(ebene, z):
    def test(self):
        self.assertTrue(uebergaenge.erlaubt(ebene, z["von"], z["nach"]))
        uebergaenge.pruefen(ebene, z["von"], z["nach"])
    test.__doc__ = f"{ebene}: {z['von']} -> {z['nach']} ({z['ereignis']})"
    return test


class Zeilen(unittest.TestCase):
    """Je Tabellenzeile ein eigener Test (unten erzeugt)."""


for _ebene in uebergaenge.EBENEN:
    for _z in uebergaenge.zeilen(_ebene):
        setattr(Zeilen, _name(_ebene, _z), _zeile_test(_ebene, _z))


class Abdeckung(unittest.TestCase):
    def test_je_zeile_ein_test(self):
        erwartet = {_name(e, z) for e in uebergaenge.EBENEN for z in uebergaenge.zeilen(e)}
        vorhanden = {n for n in dir(Zeilen) if n.startswith("test_zeile_")}
        self.assertEqual(erwartet, vorhanden)
        self.assertEqual(len(erwartet), sum(len(uebergaenge.zeilen(e)) for e in uebergaenge.EBENEN))


class ZielwegeImCode(FirmaTest):
    """S-648: Jeder Statuswechsel eines Ziels, den der Code nutzt, steht in der Tabelle, und jede Zeile der Tabelle hat einen Weg im Code."""

    TEXT = dict(was="Was", fuer_wen="Wer", wozu="Wozu", konsequenz="Folge", qualitaet="Hoch")

    def setUp(self):
        super().setUp()
        with kern.transaktion() as db:
            db.execute("CREATE TABLE ziel_wechsel (ziel TEXT, von TEXT, nach TEXT)")
            db.execute("CREATE TRIGGER ziel_anlage AFTER INSERT ON eintraege WHEN NEW.ebene = 'ziel' "
                       "BEGIN INSERT INTO ziel_wechsel VALUES (NEW.id, NULL, NEW.status); END")
            db.execute("CREATE TRIGGER ziel_status AFTER UPDATE OF status ON eintraege WHEN NEW.ebene = 'ziel' "
                       "BEGIN INSERT INTO ziel_wechsel VALUES (NEW.id, OLD.status, NEW.status); END")

    def wechsel(self):
        with kern.lesen() as db:
            return [(z["ziel"], z["von"], z["nach"]) for z in db.execute("SELECT ziel, von, nach FROM ziel_wechsel ORDER BY rowid")]

    def weg(self, ziel):
        return [(von, nach) for kennung, von, nach in self.wechsel() if kennung == ziel]

    def entwurf(self):
        with self.als("stabs-agent"):
            ziel = self.ok(backlog.eintrag_anlegen("ziel", **self.TEXT))["id"]
            self.ok(backlog.kriterium_setzen(ziel, "k1", "m", "zahl"))
        return ziel

    def freigegeben(self, mensch="sparring"):
        """(Ziel, Freigabe): Entwurf des Stabs, Zielfreigabe durch den Menschen."""
        ziel = self.entwurf()
        with self.als("stabs-agent"):
            antrag = self.ok(freigabe.freigabe_anfragen("ziel", "Z", "w", "r", "rb", "n", {"eintrag": ziel}))["id"]
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, mensch))
        return ziel, antrag

    def ruecknahme(self, antrag):
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "doch nicht"))

    def weg_ruecknahme_aus_bereit(self):
        ziel, antrag = self.freigegeben()
        self.ruecknahme(antrag)
        self.assertEqual(self.weg(ziel), [(None, "entwurf"), ("entwurf", "bereit"), ("bereit", "entwurf")])

    def weg_verwerfen(self):
        entwurf = self.entwurf()
        bereit = self.ziel_bereit()
        wartet = self.ziel_bereit()
        with kern.transaktion() as db:  # S-733: Kein Weg im Code setzt wartet_mensch. Der Test setzt ihn selbst; das ist kein Weg der Plattform und zählt nicht
            db.execute("UPDATE eintraege SET status = 'wartet_mensch' WHERE id = ?", (wartet,))
            db.execute("DELETE FROM ziel_wechsel WHERE ziel = ? AND nach = 'wartet_mensch'", (wartet,))
        for ziel in (entwurf, bereit, wartet):
            with self.als(None):
                self.ok(backlog.verwerfen_mensch("gruender", ziel, "nicht mehr"))
        self.assertEqual(self.weg(entwurf), [(None, "entwurf"), ("entwurf", "verworfen")])
        self.assertEqual(self.weg(bereit), [(None, "bereit"), ("bereit", "verworfen")])
        self.assertEqual(self.weg(wartet), [(None, "bereit"), ("wartet_mensch", "verworfen")])

    def weg_impuls_und_ruecknahme_aus_entwurf(self):
        """Der Impuls setzt das Ziel auf Entwurf. Verlässt es die Planung, nimmt Gruender die alte Freigabe des Sparrings zurück: entwurf nach entwurf."""
        ziel, antrag = self.freigegeben()
        p = self.planung_offen()
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", p, "anders schneiden"))
            self.ok(planung.entfernen_mensch("gruender", p, ziel))
        self.ruecknahme(antrag)
        self.assertEqual(self.weg(ziel), [(None, "entwurf"), ("entwurf", "bereit"), ("bereit", "entwurf"), ("entwurf", "entwurf")])

    def weg_abnahme_und_ruecknahme_aus_abgenommen(self):
        """Über den ganzen Weg der Planung; das erste Ziel kommt dafür aus der Zielfreigabe des Sparrings. Danach ablauf-7: abgenommen nach entwurf."""
        antraege = {}

        def ziel_aus_freigabe():
            ziel, antrag = self.freigegeben()
            antraege[ziel] = antrag
            return ziel

        with mock.patch.object(self, "ziel_bereit", ziel_aus_freigabe):
            ziel = self.zwei_ziele_abgeschlossen()["za"]
        self.assertEqual(self.weg(ziel)[-1], ("bereit", "abgenommen"))
        self.ruecknahme(antraege[ziel])
        self.assertEqual(self.weg(ziel), [(None, "entwurf"), ("entwurf", "bereit"), ("bereit", "abgenommen"), ("abgenommen", "entwurf")])

    def alle_wege(self):
        self.weg_ruecknahme_aus_bereit()
        self.weg_verwerfen()
        self.weg_impuls_und_ruecknahme_aus_entwurf()
        self.weg_abnahme_und_ruecknahme_aus_abgenommen()
        return {(von, nach) for _, von, nach in self.wechsel()}

    def test_genutzte_uebergaenge_sind_erlaubt_und_jede_zeile_hat_einen_weg(self):
        """Erwartung geändert mit S-733 (E3): jede Zeile außer OHNE_WEG_IM_CODE, wie OFFEN_AUS_DEM_ENDE und OHNE_EINGANG oben (OFFEN.md, onhold-wartet-mensch)."""
        genutzt = self.alle_wege()
        for von, nach in genutzt:
            with self.subTest(von=von, nach=nach):
                uebergaenge.pruefen("ziel", von, nach)
        ohne_weg = {(von, nach) for ebene, von, nach in OHNE_WEG_IM_CODE if ebene == "ziel"}
        self.assertEqual(genutzt, {(z["von"], z["nach"]) for z in uebergaenge.zeilen("ziel")} - ohne_weg)

    def test_negativ_ohne_zeile_wird_der_genutzte_uebergang_verweigert(self):
        """Fehlt bereit nach entwurf in der Tabelle, verweigert die Prüfung den Weg, den der Code wirklich geht."""
        self.weg_ruecknahme_aus_bereit()
        daten = copy.deepcopy(uebergaenge.laden())
        daten["ziel"]["uebergaenge"] = [z for z in daten["ziel"]["uebergaenge"] if (z["von"], z["nach"]) != ("bereit", "entwurf")]
        verweigert = []
        with mock.patch.object(uebergaenge, "laden", return_value=daten):
            for _, von, nach in self.wechsel():
                try:
                    uebergaenge.pruefen("ziel", von, nach)
                except kern.Verweigert as fehler:
                    verweigert.append((fehler.grund, von, nach))
        self.assertEqual(verweigert, [("uebergang_nicht_erlaubt", "bereit", "entwurf")])


if __name__ == "__main__":
    unittest.main()
