"""S-418 (G-12 Teil, H-42 Teil, Z-38 A-k17): die Weck-Tabelle. Je Zeile ein Test: Mit der ausgelieferten Zeile weckt der Takt, nach einer Änderung nur an den
Daten (laufzeit/modell.json) weckt er anders, ohne Codeänderung. Dazu die Negativfälle (fail-closed) und der Abgleich mit model/platforms.yaml, Code und Linter.

Zwei Wege: Wo die Firma im Test den Anlass leicht herstellt (Umsetzung, die Prüfstufen, Wache, Eingang), entsteht die Arbeit echt. Bei den übrigen Regeln gibt
der Test die Arbeit über `takt._verben_als_arbeit` in den echten `faellige_arbeit`; dass der Takt genau diese Arten erzeugt, prüft `Abgleich`."""
import ast
import json
import re
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, WECKEN, FirmaTest, schreibe_json
from test_launcher import LauferTest  # O165g: Takt-Durchgänge mit dem falschen Claude (S165gEinWeckruf)

import backlog
import bus
import kern
import takt
import weckregeln

try:
    import yaml
except ImportError:  # pragma: no cover - die Prüfumgebung hat PyYAML
    yaml = None

REPO = PLATTFORMEN_ORDNER.parent
PLATFORMS = REPO / "model" / "platforms.yaml"
LINTER = REPO / "operator" / "uebergabe" / "linter" / "lint_model.py"


class Basis(FirmaTest):
    def tabelle(self, aendern):
        """Ändert nur die Daten der Tabelle im Modell der Firma."""
        pfad = self.home / "laufzeit" / "modell.json"
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        aendern(modell["platforms"]["wecken"])
        schreibe_json(pfad, modell)

    def zeile(self, regel, **werte):
        self.tabelle(lambda t: next(z for z in t if z["id"] == regel).update(werte))

    def ohne_zeile(self, regel):
        self.tabelle(lambda t: t.remove(next(z for z in t if z["id"] == regel)))

    def faellig(self, art):
        return [a for a in takt.faellige_arbeit()[0] if a["art"] == art and not a.get("steht")]

    def geweckt(self, art):
        return [a["agent"] for a in self.faellig(art)]

    def gruende(self, regel):
        return [u["grund"] for u in takt.faellige_arbeit()[1] if u.get("regel") == regel]

    def schaltet_ab(self, art, regel, vorher):
        """Die ausgelieferte Zeile weckt `vorher`; mit weckt false niemanden, mit dem Grund unter uebersprungen; ohne Zeile ebenso."""
        self.assertEqual(self.geweckt(art), vorher)
        self.assertEqual(self.gruende(regel), [])
        self.zeile(regel, weckt=False)
        self.assertEqual(self.geweckt(art), [])
        self.assertEqual(self.gruende(regel), ["weckregel_aus"])
        self.ohne_zeile(regel)
        self.assertEqual(self.geweckt(art), [])
        self.assertEqual(self.gruende(regel), ["weckregel_ohne_zeile"])

    def eingespeist(self, regel, art, agent, **rest):
        with mock.patch.object(takt, "_verben_als_arbeit", lambda *a, **k: [takt._arbeit(art, agent, "G-1", "Auftrag", **rest)]):
            self.schaltet_ab(art, regel, [agent])


class JeZeileEingespeist(Basis):
    def test_zeile_sitzung(self):
        self.eingespeist("sitzung", "sitzung", "")

    def test_zeile_planung_einheit(self):
        self.eingespeist("planung_einheit", "planung_einheit", "einheit-a-po")

    def test_zeile_planung_korrektur(self):
        self.eingespeist("planung_korrektur", "planung_korrektur", "einheit-a-po")

    def test_zeile_planung_team(self):
        self.eingespeist("planung_team", "planung_team", "a1-po")

    def test_zeile_planung_nachplanen(self):
        self.eingespeist("planung_nachplanen", "planung_nachplanen", "a1-po")

    def test_zeile_planung_vorlage(self):
        self.eingespeist("planung_vorlage", "planung_vorlage", "stabs-agent")

    def test_zeile_nachbestellung(self):
        self.eingespeist("nachbestellung", "nachbestellung", "a1-po")

    def test_zeile_feature_abnahme(self):
        self.eingespeist("feature_abnahme", "feature_abnahme", "einheit-a-po")

    def test_zeile_fachreview(self):
        self.eingespeist("fachreview", "fachreview", "a1-autor-2")

    def test_zeile_stichtag(self):
        self.eingespeist("stichtag", "stichtag", "a1-po")

    def test_zeile_go_pruefung(self):
        self.eingespeist("go_pruefung", "go_pruefung", "stabs-agent", modell=takt.GO_PRUEFUNG_MODELL)

    def test_zeile_systemblick(self):
        self.eingespeist("systemblick", "systemblick", "einheit-a-teamcoach")

    def test_zeile_zielblick(self):
        self.eingespeist("zielblick", "zielblick", "einheit-a-po")

    def test_zeile_retry(self):
        self.eingespeist("retry", "retry", "a1-autor-1", lauf_art="umsetzung")

    def test_zeile_planpruefer_bericht(self):
        """S-485, Nachbesserung Befund 1: der Weckweg des Planprüfers. Ob es Arbeit gibt, entscheidet der Schalter in `planpruefung.wecken`."""
        self.eingespeist("planpruefer_bericht", "planpruefer_bericht", "a1-autor-1")

    def test_zeile_p2_beitrag(self):
        """S-864: der Weckweg der Beitragenden von P2. Ob es Arbeit gibt, entscheiden Schalter und P2 in `p2_werkzeuge.wecken`."""
        self.eingespeist("p2_beitrag", "p2_beitrag", "a1-po")

    def test_zeile_adhoc(self):
        self.zeile("adhoc", weckt=False)
        with mock.patch.object(takt, "_verben_als_arbeit", lambda *a, **k: [takt._arbeit("adhoc", "a1-po", "G-1", "Auftrag")]):
            self.assertEqual((self.geweckt("adhoc"), self.gruende("adhoc")), ([], ["weckregel_aus"]), "S-592: weckt false weckt nicht")
        self.zeile("adhoc", weckt=True)
        self.eingespeist("adhoc", "adhoc", "a1-po")


class JeZeileStory(Basis):
    def test_zeile_umsetzung(self):
        self.story_bereit()
        self.schaltet_ab("umsetzung", "umsetzung", ["a1-autor-1"])

    def test_zeile_umsetzung_weiter(self):
        self.story_gezogen()
        self.zeile("umsetzung", weckt=False)  # Die Vergabe ist eine andere Zeile
        self.schaltet_ab("umsetzung", "umsetzung_weiter", ["a1-autor-1"])

    def test_zeile_team_pruefung(self):
        self.story_berichtet()
        self.assertEqual(self.geweckt("team_pruefung"), ["a1-teamcoach"])
        self.zeile("team_pruefung", wer="t_po")
        self.assertEqual(self.geweckt("team_pruefung"), ["a1-po"])
        self.zeile("team_pruefung", wer="t_am")
        self.schaltet_ab("team_pruefung", "team_pruefung", ["a1-teamcoach"])

    def test_zeile_aussen_pruefung(self):
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        self.schaltet_ab("aussen_pruefung", "aussen_pruefung", ["qs-pruefer-1"])

    def test_zeile_abnahme(self):
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        self.assertEqual(self.geweckt("abnahme"), ["a1-po"])
        self.zeile("abnahme", wer="t_am")
        self.assertEqual(self.geweckt("abnahme"), ["a1-teamcoach"])
        self.zeile("abnahme", wer="t_po")
        self.schaltet_ab("abnahme", "abnahme", ["a1-po"])


class JeZeileWache(Basis):
    def leeres_feature(self, durchgaenge):
        story = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (story,))
        for _ in range(durchgaenge + 1):  # Der erste Durchgang legt die Wache an (0), jeder weitere zählt eins
            takt._feature_wache_fuehren(kern.modell())

    def stufe(self, regel):
        return [a["agent"] for a in self.faellig("feature_leer") if a["lauf_art"] == regel]

    def pruefe_stufe(self, regel, durchgaenge, agent):
        self.leeres_feature(durchgaenge)
        self.assertEqual(self.stufe(regel), [agent])
        self.zeile(regel, ab_durchgang=durchgaenge + 1)
        self.assertEqual(self.stufe(regel), [], "spätere Schwelle: noch nicht fällig")
        self.zeile(regel, ab_durchgang=durchgaenge)
        self.assertEqual(self.stufe(regel), [agent])
        self.zeile(regel, weckt=False)
        self.assertEqual(self.stufe(regel), [])
        self.assertEqual(self.gruende(regel), ["weckregel_aus"])
        for ungueltig in (0, "1", True, None):
            with self.subTest(ab_durchgang=ungueltig):
                self.zeile(regel, weckt=True, ab_durchgang=ungueltig)
                self.assertEqual(self.stufe(regel), [])
                self.assertEqual(self.gruende(regel), ["weckregel_ungueltig"])

    def test_zeile_feature_leer_tpo(self):
        self.pruefe_stufe("feature_leer_tpo", 1, "a1-po")

    def test_zeile_feature_leer_epo(self):
        self.pruefe_stufe("feature_leer_epo", 3, "einheit-a-po")


class JeZeileEingang(Basis):
    def nachricht(self, an, decke):
        with kern.transaktion() as db:
            return bus.systemnachricht(db, "freigabe", an, bus.AUFTRAG, f"V-{an}-{decke}", decke=decke)  # `info.*` weckt nie (S-419)

    def pruefe_eingang(self, regel, an, andere_regel):
        auto, ask = self.nachricht(an, "auto"), self.nachricht(an, "ask")
        zustaende = lambda: [a["zustand"] for a in self.faellig("eingang") if a["agent"] == an]
        self.assertEqual(zustaende(), [auto])
        self.zeile(andere_regel, weckt=False, decken=["ask"])  # Die andere Zeile gilt für diesen Empfänger nicht
        self.assertEqual(zustaende(), [auto])
        self.zeile(regel, decken=["ask"])
        self.assertEqual(zustaende(), [ask])
        self.zeile(regel, decken=["auto", "ask"])
        self.assertEqual(zustaende(), [",".join(sorted((auto, ask)))])
        self.zeile(regel, weckt=False)
        self.assertEqual(zustaende(), [])
        self.assertEqual(self.gruende(regel), ["weckregel_aus"])
        for ungueltig in ([], ["decke"], "auto", None):
            with self.subTest(decken=ungueltig):
                self.zeile(regel, weckt=True, decken=ungueltig)
                self.assertEqual(zustaende(), [])
                self.assertEqual(self.gruende(regel), ["weckregel_ungueltig"])
        self.ohne_zeile(regel)
        self.assertEqual(zustaende(), [])
        self.assertEqual(self.gruende(regel), ["weckregel_ohne_zeile"])

    def test_zeile_eingang(self):
        self.pruefe_eingang("eingang", "a1-po", "eingang_stab")

    def test_zeile_eingang_stab(self):
        self.pruefe_eingang("eingang_stab", "stabs-agent", "eingang")


class Negativ(Basis):
    def test_unbekannter_empfaenger_weckt_niemanden(self):
        self.story_bereit()
        self.zeile("umsetzung", wer="t_po")
        self.assertEqual(self.geweckt("umsetzung"), [])
        self.assertEqual(self.gruende("umsetzung"), ["weckregel_wer_unbekannt"])

    def test_weckt_muss_wahr_oder_falsch_sein(self):
        self.story_bereit()
        self.zeile("umsetzung", weckt="ja")
        self.assertEqual(self.geweckt("umsetzung"), [])
        self.assertEqual(self.gruende("umsetzung"), ["weckregel_ungueltig"])

    def test_doppelte_zeile_zaehlt_nicht(self):
        self.story_bereit()
        self.tabelle(lambda t: t.append(dict(next(z for z in t if z["id"] == "umsetzung"))))
        self.assertEqual(self.geweckt("umsetzung"), [])
        self.assertEqual(self.gruende("umsetzung"), ["weckregel_ohne_zeile"])

    def test_ohne_tabelle_weckt_der_takt_niemanden(self):
        self.story_bereit()
        with kern.transaktion() as db:
            bus.systemnachricht(db, "freigabe", "a1-po", bus.AUFTRAG, "V-1")
        self.tabelle(lambda t: t.clear())
        arbeit, aus = takt.faellige_arbeit()
        self.assertEqual([a for a in arbeit if a["art"] not in weckregeln.OHNE_WECKEN], [])
        self.assertEqual({u["grund"] for u in aus if "regel" in u}, {"weckregel_ohne_zeile"})

    def test_keine_zeile_weckt_fuer_kenntnis(self):
        """S-419: `decken` wählt unter den weckenden Nachrichten; `info.*` weckt auch mit beiden Decken nicht."""
        with kern.transaktion() as db:
            for decke in weckregeln.DECKEN:
                bus.systemnachricht(db, "freigabe", "a1-po", "info.share", f"V-{decke}", decke=decke)
        self.zeile("eingang", decken=list(weckregeln.DECKEN))
        self.assertEqual(self.geweckt("eingang"), [])

    def test_abgeschalteter_eingang_deckt_keine_nachbestellung(self):
        story = self.story_bereit()
        feature = self.ok(backlog.lesen(story))["parent"]
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
            bus.systemnachricht(db, "einheit-a-po", "a1-po", "task.deliverable.request", feature, "Bitte weitere Story")
        self.assertEqual(self.geweckt("eingang"), ["a1-po"])
        self.assertEqual(self.geweckt("nachbestellung"), [], "der Eingang zeigt die Bestellung")
        self.zeile("eingang", weckt=False)
        self.assertEqual(self.geweckt("eingang"), [])
        self.assertEqual(self.geweckt("nachbestellung"), ["a1-po"])
        self.zeile("eingang", weckt=True, decken=["ask"])
        self.assertEqual(self.geweckt("nachbestellung"), ["a1-po"])
        self.ohne_zeile("eingang")
        self.assertEqual(self.geweckt("nachbestellung"), ["a1-po"])

    def test_neue_art_ohne_zeile_weckt_nicht(self):
        with mock.patch.object(takt, "_verben_als_arbeit", lambda *a, **k: [takt._arbeit("erfunden", "a1-po", "G-1", "x")]):
            self.assertEqual(self.geweckt("erfunden"), [])
            self.assertEqual(self.gruende("erfunden"), ["weckregel_ohne_zeile"])

    def test_arbeit_ohne_modell_und_haltmeldung_brauchen_keine_zeile(self):
        arbeit = [takt._arbeit(art, "", "G-1", "") for art in weckregeln.OHNE_WECKEN] + [takt._arbeit("umsetzung", "", "S-1", "", steht=True)]
        self.assertEqual(weckregeln.anwenden({"platforms": {}}, arbeit), (arbeit, []))


class S165cAusnahme(Basis):
    """O165c (k4; Befunde O165b low k1b, O165r low): Die Ausnahme „Auftrags-Code von oben weckt den Eingang“ steht im Modell (Feld `auftrag_von_oben` der
    Zeile `eingang`: Decken und Wege der Hierarchie) und wird von dort gelesen. Fehlt das Feld oder ist es ungültig, weckt nur die Weck-Tabelle (fail-closed).
    Am Stand O165b rot: Dort stand die Ausnahme hart im Code (`bus.AUFTRAG_DECKEN`, `auftrag_von_oben`, `auftrag_im_team`), ein Feld im Modell änderte
    nichts, und `weckregeln.auftrag_von_oben` gab es nicht."""

    CODE = "task.deliverable.request"  # Auftrags-Code mit Decke ask: weckt nur über die Ausnahme

    def setUp(self):
        super().setUp()
        self.vorgaenge()

    def feld(self, wert=None, entfernen=False):
        def aendern(tabelle):
            zeile = next(z for z in tabelle if z["id"] == "eingang")
            if entfernen:
                zeile.pop(weckregeln.AUFTRAG_FELD, None)
            else:
                zeile[weckregeln.AUFTRAG_FELD] = wert
        self.tabelle(aendern)

    def eingang_von(self, agent):
        return [k for a in self.faellig("eingang") if a["agent"] == agent for k in a["zustand"].split(",")]

    def senden(self, von, an, code=CODE, vorgang="V-1"):
        with self.als(von):
            return self.ok(bus.code_senden(an, code, vorgang))

    def test_s165c_k4_ausnahme_steht_im_modell(self):
        self.assertEqual(weckregeln.auftrag_von_oben(kern.modell()), (("auto", "ask"), (weckregeln.WEG_VON_OBEN, weckregeln.WEG_IM_TEAM)))
        if yaml is not None and PLATFORMS.exists():
            echt = {z["id"]: z for z in yaml.safe_load(PLATFORMS.read_text(encoding="utf-8"))["wecken"]}
            self.assertEqual(echt["eingang"][weckregeln.AUFTRAG_FELD], {"decken": ["auto", "ask"], "wege": ["e_po_an_t_po", "t_po_an_t_ut"]})
            self.assertNotIn(weckregeln.AUFTRAG_FELD, echt["eingang_stab"], "an den Stab geht kein Auftrag von oben")
        oben, im_team = self.senden("einheit-a-po", "a1-po"), self.senden("a1-po", "a1-autor-1")
        self.assertEqual((oben["weckt"], im_team["weckt"]), (True, True))
        self.assertEqual((self.eingang_von("a1-po"), self.eingang_von("a1-autor-1")), ([oben["id"]], [im_team["id"]]))

    def test_s165c_k4_negativ_zeile_fehlt_weckt_nicht(self):
        """Negativ: Ohne das Feld weckt der Auftrags-Code mit Decke ask weder den T-PO noch den T-UT, und die Antwort sagt `weckt: false`; die Tabelle weckt
        weiter für Decke auto. Mit dem Feld zurück weckt dieselbe Nachricht."""
        self.feld(entfernen=True)
        self.assertIsNone(weckregeln.auftrag_von_oben(kern.modell()))
        oben, im_team = self.senden("einheit-a-po", "a1-po"), self.senden("a1-po", "a1-autor-1")
        auto = self.senden("einheit-a-po", "a1-po", "task.reminder.followup", "V-2")
        self.assertEqual((oben["weckt"], im_team["weckt"], auto["weckt"]), (False, False, True))
        self.assertEqual((self.eingang_von("a1-po"), self.eingang_von("a1-autor-1")), ([auto["id"]], []))
        with kern.lesen() as db:
            self.assertEqual(bus.von_oben_wecken(db, "a1-po", ("auto",), kern.modell()), ([], []))
        self.assertIsNone(bus.weckt_von_oben("einheit-a-po", "a1-po", self.CODE, kern.modell()))
        self.assertIsNone(bus.weckt_im_team("a1-po", "a1-autor-1", self.CODE, kern.modell()))
        self.feld({"decken": ["auto", "ask"], "wege": ["e_po_an_t_po", "t_po_an_t_ut"]})
        self.assertEqual(sorted(self.eingang_von("a1-po")), sorted((oben["id"], auto["id"])))
        self.assertEqual(self.eingang_von("a1-autor-1"), [im_team["id"]])

    def test_s165c_k4_negativ_ungueltiges_feld_weckt_nicht(self):
        """Negativ, fail-closed: Ein ungültiges Feld ist wie keines; die Weckregel eingang selbst bleibt gültig und weckt Decke auto."""
        oben = self.senden("einheit-a-po", "a1-po")
        auto = self.senden("einheit-a-po", "a1-po", "task.reminder.followup", "V-2")
        for wert in (None, {}, [], {"decken": ["ask"]}, {"decken": [], "wege": ["e_po_an_t_po"]}, {"decken": ["decke"], "wege": ["e_po_an_t_po"]},
                     {"decken": ["ask"], "wege": []}, {"decken": ["ask"], "wege": ["jeder_an_jeden"]}, {"decken": "ask", "wege": ["e_po_an_t_po"]},
                     {"decken": ["ask"], "wege": ["e_po_an_t_po"], "codes": ["info.share"]}):
            with self.subTest(wert=wert):
                self.feld(wert)
                self.assertIsNone(weckregeln.auftrag_von_oben(kern.modell()))
                self.assertEqual(self.eingang_von("a1-po"), [auto["id"]])
                self.assertEqual(self.gruende("eingang"), [])

    def test_s165c_k4_decken_und_wege_aus_dem_feld(self):
        """Das Feld entscheidet, nicht der Code: nur Decke auto genannt, dann weckt Decke ask nicht; nur der Weg t_po_an_t_ut, dann weckt der E-PO den T-PO
        nicht, der T-PO seinen T-UT schon."""
        oben, im_team = self.senden("einheit-a-po", "a1-po"), self.senden("a1-po", "a1-autor-1")
        self.feld({"decken": ["auto"], "wege": ["e_po_an_t_po", "t_po_an_t_ut"]})
        self.assertEqual((self.eingang_von("a1-po"), self.eingang_von("a1-autor-1")), ([], []))
        self.feld({"decken": ["auto", "ask"], "wege": ["t_po_an_t_ut"]})
        self.assertEqual((self.eingang_von("a1-po"), self.eingang_von("a1-autor-1")), ([], [im_team["id"]]))
        noch_einer = self.senden("einheit-a-po", "a1-po", vorgang="V-3")
        self.assertFalse(noch_einer["weckt"])
        self.feld({"decken": ["ask"], "wege": ["e_po_an_t_po"]})
        self.assertEqual((sorted(self.eingang_von("a1-po")), self.eingang_von("a1-autor-1")), (sorted((oben["id"], noch_einer["id"])), []))


def _konstante(name):
    knoten = next(k for k in ast.parse(LINTER.read_text(encoding="utf-8")).body if isinstance(k, ast.Assign) and getattr(k.targets[0], "id", "") == name)
    return ast.literal_eval(knoten.value)


class Abgleich(unittest.TestCase):
    def test_jede_regel_hat_einen_test_je_zeile(self):
        tests = {n.removeprefix("test_zeile_") for klasse in (JeZeileEingespeist, JeZeileStory, JeZeileWache, JeZeileEingang)
                 for n in vars(klasse) if n.startswith("test_zeile_")}
        self.assertEqual(tests, set(weckregeln.REGELN))

    def test_testmodell_hat_jede_regel_mit_dem_ausgelieferten_empfaenger(self):
        self.assertEqual({z["id"]: z["wer"] for z in WECKEN}, {r: w[0] for r, w in weckregeln.REGELN.items()})

    def test_linter_gleich_code(self):
        self.assertEqual(_konstante("WECK_REGELN"), weckregeln.REGELN)
        self.assertEqual(_konstante("WECK_DECKEN"), weckregeln.DECKEN)
        self.assertEqual(_konstante("WECK_OHNE"), weckregeln.OHNE_WECKEN)
        self.assertEqual(_konstante("WECK_BREMSE"), weckregeln.BREMSE_REGELN)

    def test_jede_weckende_art_im_code_hat_eine_regel(self):
        """Die Arten der Arbeit mit Modell (LR27, aus dem Quelltext abgeglichen in test_modell_je_art) und die vom Takt erzeugten ohne Modell."""
        from test_modell_je_art import arten_im_code
        ohne_zeile = {"auftrag", "sitzung_beitrag", "retro"}  # von Hand (./firma lauf) bzw. Beiträge innerhalb der Sitzung, die die Regel sitzung weckt
        soll = (arten_im_code() - ohne_zeile - set(weckregeln.OHNE_WECKEN)) | {"umsetzung_weiter", "retry"}
        self.assertEqual(soll, set(weckregeln.REGELN))


@unittest.skipIf(yaml is None or not PLATFORMS.exists(), "PyYAML oder model/ fehlt")
class TabelleImRepo(unittest.TestCase):
    def test_testmodell_gleich_der_quelle(self):
        echt = yaml.safe_load(PLATFORMS.read_text(encoding="utf-8"))["wecken"]
        je_id = lambda zeilen: {z["id"]: {k: v for k, v in z.items() if k != "wann"} for z in zeilen}
        self.assertEqual(len(echt), len(WECKEN))
        self.assertEqual(je_id(echt), je_id(WECKEN))
        self.assertTrue(all(z.get("wann") for z in echt))


class S165dVerweise(unittest.TestCase):
    """O165d (k3, Befund 6 der blinden Prüfung von O165c): Ein Doku-Verweis nennt nur Testklassen, die es gibt. Geprüft werden die Verweise „Checked by“ der
    Form `tests/test_<x>.py (Klasse, …)` in `weckregeln.py` und `bus.py` und die Testklassen (`tests/test_<x>.py::Klasse`, `::Klasse`) im Abschnitt O165d
    von OFFEN.md, SCHNITTSTELLEN.md und im Eintrag O165d des CHANGELOG. Am Stand O165c rot: `weckregeln.py` nannte `tests/test_auftrag_an.py
    (S165cAusnahmeImModell)`, die Klasse heißt `S165cNegativImModell`."""

    TESTS = PLATTFORMEN_ORDNER / "tests"
    QUELLEN = ("weckregeln.py", "bus.py")
    CHECKED_BY = re.compile(r"tests/(test_\w+\.py) \(([^)]*)\)")
    KLASSE = re.compile(r"[A-Z]\w*")

    def klassen(self, datei):
        pfad = self.TESTS / datei
        self.assertTrue(pfad.is_file(), datei)
        return {knoten.name for knoten in ast.walk(ast.parse(pfad.read_text(encoding="utf-8"))) if isinstance(knoten, ast.ClassDef)}

    def checked_by(self, text):
        """[(Datei, Klasse)] aus den Verweisen „Checked by“; Namen in Kleinschreibung (Methoden, Auslassungen) und das Wort „Klasse“ zählen nicht als Klasse."""
        return [(datei, name) for datei, namen in self.CHECKED_BY.findall(text) for name in re.split(r"[,\s#]+", namen)
                if self.KLASSE.fullmatch(name) and name not in ("Klasse", "Klassen")]

    def markdown(self, text):
        """[(Datei, Klasse)] aus `tests/test_<x>.py::Klasse` und dem folgenden `::Klasse` (gleiche Datei)."""
        funde, datei = [], None
        for teil in re.findall(r"`([^`]+)`", text):
            voll = re.fullmatch(r"tests/(test_\w+\.py)::([A-Z]\w*)(?:::\w+)?", teil)
            kurz = re.fullmatch(r"::([A-Z]\w*)(?:::\w+)?", teil)
            if voll:
                datei = voll.group(1)
                funde.append((datei, voll.group(2)))
            elif kurz and datei:
                funde.append((datei, kurz.group(1)))
        return funde

    def fehlend(self, funde):
        return [(datei, name) for datei, name in funde if name not in self.klassen(datei)]

    def test_s165d_k3_checked_by_nennt_nur_vorhandene_testklassen(self):
        funde = []
        for quelle in self.QUELLEN:
            funde += self.checked_by((PLATTFORMEN_ORDNER / quelle).read_text(encoding="utf-8"))
        self.assertIn(("test_auftrag_an.py", "S165cNegativImModell"), funde)
        self.assertIn(("test_weckregeln.py", "S165cAusnahme"), funde)
        self.assertEqual(self.fehlend(funde), [])

    def test_s165d_k3_negativ_der_alte_verweis_ist_weg(self):
        """Negativ: Der Verweis auf die nie angelegte Klasse steht nicht mehr da, und die Prüfung fände ihn (Gegenprobe am Text des alten Stands)."""
        self.assertNotIn("S165cAusnahmeImModell", (PLATTFORMEN_ORDNER / "weckregeln.py").read_text(encoding="utf-8"))
        alt = "# tests/test_weckregeln.py (S165cAusnahme), tests/test_auftrag_an.py (S165cAusnahmeImModell)."
        self.assertEqual(self.fehlend(self.checked_by(alt)), [("test_auftrag_an.py", "S165cAusnahmeImModell")])

    def test_s165d_k3_schnittstellen_o165d_nennt_nur_vorhandene_testklassen(self):
        """OFFEN und CHANGELOG prüft internes Dokument."""
        schnittstellen = (PLATTFORMEN_ORDNER / "SCHNITTSTELLEN.md").read_text(encoding="utf-8")
        anfang = schnittstellen.index("\n## O165d ")
        funde = self.markdown(schnittstellen[anfang:schnittstellen.index("\n## ", anfang + 1)])
        self.assertEqual(self.fehlend(funde), [])


class S165eReihenfolge(unittest.TestCase):
    """O165e (k3, Befund low der blinden Prüfung von O165d): In test_weckregeln.py steht jede Testklasse vor `if __name__ == "__main__": unittest.main()`.
    Direkt aufgerufen (`python test_weckregeln.py`) startet `unittest.main()` sonst, bevor die Klassen dahinter definiert sind, und lässt sie still aus. Am
    Stand O165d rot: S165dVerweise stand hinter dem Block. Geprüft werden auch die übrigen in O165e berührten Testdateien mit einem solchen Block."""

    DATEIEN = ("test_weckregeln.py", "test_weckbremse.py", "test_bus.py", "test_auftrag_an.py", "test_takt.py")

    @staticmethod
    def ist_main(knoten):
        return (isinstance(knoten, ast.If) and isinstance(knoten.test, ast.Compare) and isinstance(knoten.test.left, ast.Name)
                and knoten.test.left.id == "__name__")

    def nach_main(self, quelltext):
        """Namen der Klassen und Funktionen auf oberster Ebene hinter dem ersten Block `if __name__ == …`; [] ohne Block."""
        koerper = ast.parse(quelltext).body
        stelle = next((i for i, k in enumerate(koerper) if self.ist_main(k)), None)
        if stelle is None:
            return []
        return [k.name for k in koerper[stelle + 1:] if isinstance(k, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))]

    def test_s165e_k3_jede_testklasse_vor_unittest_main(self):
        pfad = PLATTFORMEN_ORDNER / "tests" / "test_weckregeln.py"
        quelltext = pfad.read_text(encoding="utf-8")
        self.assertTrue(any(self.ist_main(k) for k in ast.parse(quelltext).body), "der Block steht in der Datei")
        self.assertEqual(self.nach_main(quelltext), [])
        self.assertTrue(self.ist_main(ast.parse(quelltext).body[-1]), "der Block ist die letzte Anweisung")
        for datei in self.DATEIEN:
            with self.subTest(datei=datei):
                self.assertEqual(self.nach_main((PLATTFORMEN_ORDNER / "tests" / datei).read_text(encoding="utf-8")), [])

    def test_s165e_k3_negativ_die_pruefung_findet_eine_klasse_dahinter(self):
        """Negativ, Gegenprobe am Muster des alten Stands: Eine Klasse hinter dem Block meldet die Prüfung mit ihrem Namen."""
        alt = 'import unittest\n\nclass A(unittest.TestCase):\n    pass\n\nif __name__ == "__main__":\n    unittest.main()\n\nclass S165dVerweise:\n    pass\n'
        self.assertEqual(self.nach_main(alt), ["S165dVerweise"])


class S165gEinWeckruf(LauferTest):
    """O165g (Befund Architekt Main 16.12.): Eine Rückfrage des E-PO an den T-PO mit Decke ask zur laufenden Planung (Auftrags-Code task.deliverable.request)
    weckt den T-PO genau einmal, über die Weckregel `planung_team` (RS-19b), nicht zusätzlich über die Ausnahme „Auftrags-Code von oben weckt den Eingang“
    (k2). Die Ausnahme bleibt für jede Nachricht wirksam, für die keine andere Arbeit desselben Agenten weckt (k3). Am Stand vor O165g weckte der Eingang
    die Rückfrage zusätzlich; darum ist jeder Test hier dort rot. Echte Wege: `bus.code_senden`, `bus.inhalt_senden`, `takt.faellige_arbeit`, `takt.einmal`."""

    ASK = "task.deliverable.request"  # Decke ask im Testmodell
    AUTO = "task.reminder.followup"  # Decke auto im Testmodell

    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="Q")
        self.budget(einheit="pruefzelle")
        self.feature = self.feature_bereit(etappen=2)
        self.p = self.phase_teams(self.feature)

    def senden(self, an="a1-po", von="einheit-a-po", code=ASK, vorgang=None, text="Bitte plane die Schnittstelle in Sprint 1 ein."):
        with self.als(von):
            kennung = self.ok(bus.code_senden(an, code, vorgang or self.p))["id"]
            self.ok(bus.inhalt_senden(kennung, text))
        return kennung

    def arbeit(self, agent):
        return [a for a in takt.faellige_arbeit()[0] if a["agent"] == agent and not a.get("steht")]

    def eingang(self, agent):
        return [a["zustand"] for a in self.arbeit(agent) if a["art"] == "eingang"]

    def laeufe(self, agent):
        return [a for a in self.claude.aufrufe() if a["umgebung"].get("COASE_AGENT") == agent]

    # --- k2 ----------------------------------------------------------------------

    def test_s165g_k2_rueckfrage_zur_planung_ein_weckruf_ueber_planung_team(self):
        """k2: Mit der Rückfrage hat der T-PO genau eine Arbeit, `planung_team`, die die Rückfrage im Zustand und unter DECKT nennt; keinen Eingang. Ein
        Durchgang startet für ihn genau einen Lauf, dessen Auftrag die Rückfrage nennt."""
        kennung = self.senden()
        arbeit = self.arbeit("a1-po")
        self.assertEqual([a["art"] for a in arbeit], ["planung_team"])
        self.assertEqual(arbeit[0][takt.DECKT], (kennung,))
        self.assertTrue(arbeit[0]["zustand"].endswith(f"|rueckfragen:{kennung}"))
        self.assertEqual(self.eingang("a1-po"), [], "kein Weckruf über den Eingang")

        vorher = len(self.laeufe("a1-po"))
        gestartet = [(g["art"], g["agent"]) for g in self.ok(takt.einmal())["gestartet"] if g["agent"] == "a1-po"]
        self.assertEqual(gestartet, [("planung_team", "a1-po")])
        laeufe = self.laeufe("a1-po")
        self.assertEqual(len(laeufe) - vorher, 1, "genau ein Lauf des T-PO")
        self.assertIn(kennung, laeufe[-1]["argv"][1])

    def test_s165g_k2_rueckfrage_bleibt_im_naechsten_durchgang_ohne_eingang(self):
        """k2: Auch nach dem ersten Lauf und neben weiteren Nachrichten an den T-PO steht die Rückfrage zur Planung nie im Eingang, nur unter DECKT von
        `planung_team`. Gegenprobe im selben Durchgang: ein Auftrag zum Feature (Decke ask) und ein Code mit Decke auto zur Planung wecken den Eingang."""
        erste = self.senden()
        self.assertEqual([(g["art"], g["agent"]) for g in self.ok(takt.einmal())["gestartet"] if g["agent"] == "a1-po"], [("planung_team", "a1-po")])
        zum_feature = self.senden(vorgang=self.feature, text="Zum Feature, nicht zur Planung.")
        with self.als("einheit-a-po"):
            auto = self.ok(bus.code_senden("a1-po", self.AUTO, self.p))["id"]
        planung_team = [a for a in self.arbeit("a1-po") if a["art"] == "planung_team"]
        self.assertEqual([a[takt.DECKT] for a in planung_team], [(erste,)])
        self.assertEqual(self.eingang("a1-po"), [",".join(sorted((zum_feature, auto)))])
        self.assertNotIn(erste, self.eingang("a1-po")[0].split(","))

    def test_s165g_k2_negativ_abgeschaltete_planung_team_deckt_die_rueckfrage_trotzdem(self):
        """k2 (Negativ, wie die Nachbestellung O165b k3): Die Arbeit `planung_team` deckt die Rückfrage vor der Weck-Tabelle. Ist die Regel abgeschaltet, weckt
        niemand den T-PO für die Rückfrage, auch nicht der Eingang über die Ausnahme; der Grund steht unter uebersprungen."""
        pfad = self.home / "laufzeit" / "modell.json"
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        next(z for z in modell["platforms"]["wecken"] if z["id"] == "planung_team")["weckt"] = False
        schreibe_json(pfad, modell)
        self.senden()
        self.assertEqual(self.arbeit("a1-po"), [])
        self.assertIn({"gegenstand": f"{self.p}:A1", "grund": "weckregel_aus", "regel": "planung_team"}, takt.faellige_arbeit()[1])

    # --- k3 ----------------------------------------------------------------------

    def test_s165g_k3_ask_von_oben_ohne_eigene_regel_weckt_den_eingang(self):
        """k3: Ein Auftrags-Code mit Decke ask vom E-PO an den T-PO zu einem anderen Vorgang (das Feature) löst keine andere Weckregel aus und weckt den
        Eingang über die Ausnahme wie seit O165r/O165c; im selben Durchgang nur er, nicht die Rückfrage zur Planung."""
        rueckfrage = self.senden()
        fremd = self.senden(vorgang=self.feature)
        self.assertEqual(self.eingang("a1-po"), [fremd])
        self.assertEqual([a[takt.DECKT] for a in self.arbeit("a1-po") if a["art"] == "planung_team"], [(rueckfrage,)])

    def test_s165g_k3_auto_von_oben_weckt_den_eingang(self):
        """k3: Ein Auftrags-Code mit Decke auto vom E-PO an den T-PO, auch zur Planung, ist keine Rückfrage (RS-19b: nur Decke ask) und weckt den Eingang."""
        rueckfrage = self.senden()
        auto = self.senden(code=self.AUTO)
        self.assertEqual(self.eingang("a1-po"), [auto])
        self.assertNotIn(auto, [k for a in self.arbeit("a1-po") for k in a.get(takt.DECKT, ())])
        self.assertIn(rueckfrage, [k for a in self.arbeit("a1-po") for k in a.get(takt.DECKT, ())])

    def test_s165g_k3_t_po_an_t_ut_weckt_den_eingang(self):
        """k3: Der Weg t_po_an_t_ut bleibt: Ein Auftrags-Code mit Decke ask vom T-PO an einen T-UT seines Teams weckt dessen Eingang, auch zur Planung (für
        den T-UT weckt keine andere Regel). Der T-PO selbst hat für die Rückfrage seines E-PO keinen Eingang."""
        ut = kern.modell()["teams"]["A1"]["umsetzung"][0]
        rueckfrage = self.senden()
        an_ut = self.senden(an=ut, von="a1-po")
        self.assertEqual(self.eingang(ut), [an_ut])
        self.assertEqual(self.eingang("a1-po"), [])
        self.assertIn(rueckfrage, [k for a in self.arbeit("a1-po") for k in a.get(takt.DECKT, ())])


class S175Weckt(LauferTest):
    """O175 (k7, O165g-1): Das Feld `weckt` der Antwort von `bus.code_senden` behauptet nie mehr, als passiert. Deckt eine Arbeit die Nachricht
    (`takt.DECKT`, hier `planung_team` für die Rückfrage zur Planung) und ist ihre Regel abgeschaltet, ist `weckt` false; das Verhalten aus O165g bleibt (kein
    Ersatzweg über den Eingang, wie `S165gEinWeckruf.test_s165g_k2_negativ_abgeschaltete_planung_team_deckt_die_rueckfrage_trotzdem`). Am alten Stand
    meldete `weckt` dort true, darum ist jeder Test hier dort rot."""

    ASK = S165gEinWeckruf.ASK

    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="Q")
        self.budget(einheit="pruefzelle")
        self.feature = self.feature_bereit(etappen=2)
        self.p = self.phase_teams(self.feature)

    def abschalten(self, regel):
        pfad = self.home / "laufzeit" / "modell.json"
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        next(z for z in modell["platforms"]["wecken"] if z["id"] == regel)["weckt"] = False
        schreibe_json(pfad, modell)

    def senden(self, vorgang):
        with self.als("einheit-a-po"):
            return self.ok(bus.code_senden("a1-po", self.ASK, vorgang))

    def arbeit(self, agent):
        return [a for a in takt.faellige_arbeit()[0] if a["agent"] == agent and not a.get("steht")]

    def test_s175_k7_abgeschaltete_planung_team_weckt_false(self):
        self.abschalten("planung_team")
        antwort = self.senden(self.p)
        self.assertIs(antwort["weckt"], False, "niemand weckt den T-PO für die Rückfrage")
        self.assertEqual(self.arbeit("a1-po"), [], "O165g bleibt: kein Ersatzweg über den Eingang")
        with kern.lesen() as db:
            self.assertEqual(bus.weck_hindernis(db, antwort["id"], kern.modell()), "weckregel_aus")
        fremd = self.senden(self.feature)  # Gegenprobe: zum Feature deckt keine Arbeit, die Ausnahme weckt den Eingang, und `weckt` sagt es
        self.assertIs(fremd["weckt"], True)
        self.assertEqual([a["zustand"] for a in self.arbeit("a1-po") if a["art"] == "eingang"], [fremd["id"]])

    def test_s175_k7_weckt_folgt_der_deckenden_regel(self):
        """Eingeschaltet weckt `planung_team` die Rückfrage (weckt true); wird die Regel danach abgeschaltet, sagt `bus.wird_geweckt` für dieselbe Nachricht false."""
        antwort = self.senden(self.p)
        self.assertIs(antwort["weckt"], True)
        self.assertEqual([a["art"] for a in self.arbeit("a1-po")], ["planung_team"])
        self.abschalten("planung_team")
        with kern.lesen() as db:
            self.assertFalse(bus.wird_geweckt(db, antwort["id"], kern.modell()))
        self.assertEqual(self.arbeit("a1-po"), [])


if __name__ == "__main__":
    unittest.main()
