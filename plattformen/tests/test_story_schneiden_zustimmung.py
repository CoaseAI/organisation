"""S-1670: `story_schneiden` als Werkzeug des T-PO für eine vom Konsequenzautomaten gesperrte Story, mit Zustimmung des E-PO, hinter dem Schalter
`story_neuschnitt_zustimmung` (ausgeliefert aus). Der Weg ist echt: Automat, Sperre, Entscheidung, Plan-Linter mit der Regel L2.

Checked by: S-1670:k1, k2, k3."""
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import test_c_k3_automat as automat
from hilfe import schreibe_json
from test_mcp import Sitzung

import aussen
import backlog
import kern
import nachweis
import planlinter
import planung
import plattformschalter
import profile

PLATTFORMEN = Path(plattformschalter.__file__).resolve().parent
NAME = plattformschalter.NEUSCHNITT
TABELLEN = ("eintraege", "story_vorgaenger", "kriterium_traeger", "eintrag_aenderungen", "verwerfungen", "entscheidungen", "nachrichten",
            "kriterium_antraege", "aussenschritte")


class NeuschnittTest(automat.AutomatTest, automat.TorFall):
    def setUp(self):
        super().setUp()
        self.einschalten()
        self.mit("L2")
        self.alt = self.story_bereit()
        feature = self.eintrag(self.alt)["parent"]
        self.teile = [self.story_bereit(feature), self.story_bereit(feature)]

    def traeger_von(self, story):
        return {z[0] for z in self.zeilen("SELECT traeger FROM kriterium_traeger WHERE eintrag = ?", story)}

    def schalten(self, wert):
        """Wie der Gründer: der Schalter steht im kompilierten Modell, `None` nimmt ihn weg."""
        pfad = self.home / "laufzeit" / "modell.json"
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        modell["platforms"].pop(NAME, None)
        if wert is not None:
            modell["platforms"][NAME] = wert
        schreibe_json(pfad, modell)

    def sperren(self):
        self.nach_impuls(self.alt)
        self.runden(self.alt, 1)
        self.assertEqual(self.sperre(self.alt), "gesperrt_konsequenz")

    def aufruf(self, zustimmung="", agent="a1-po", teile=None, story=None):
        with self.als(agent):
            return planung.story_neu_schneiden(story or self.alt, teile or self.teile, "neuer Ansatz", zustimmung)

    def stempel(self):
        return self.nein(self.aufruf(), "zustimmung_fehlt")["daten"]["schnitt"]

    def zustimmen(self, stempel, agent="einheit-a-po", nennt=None, text=None):
        stichtag = (datetime.now(timezone.utc) + timedelta(days=7)).date().isoformat()
        story, *teile = nennt or [self.alt, *self.teile]
        with self.als(agent):
            return self.ok(nachweis.entscheidung_buchen(
                "einheit", f"Neuschnitt {self.alt}", ["zustimmen", "verwerfen"], text or f"Zustimmung Neuschnitt {story}, Teile {', '.join(sorted(teile))}, Stempel {stempel}",
                "Die Story ist festgefahren", "Die Teile werden fertig", stichtag, ["Story"], "Neuschnitt"))["id"]

    def bild(self):
        with kern.lesen() as db:
            return {t: [tuple(z) for z in db.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in TABELLEN}

    def verweigert_ohne_spur(self, grund, *args, **kwargs):
        vorher = self.bild()
        antwort = self.nein(self.aufruf(*args, **kwargs), grund)
        self.assertEqual(self.bild(), vorher)
        return antwort


class Schalter(NeuschnittTest):
    def angeboten(self):
        return "story_schneiden" in [w.werkzeug["name"] for w in profile.werkzeuge_zugelassen("backlog", backlog.WERKZEUGE)]

    def server(self):
        s = Sitzung("backlog", {**os.environ, "COASE_AGENT": "a1-po"})
        self.addCleanup(s.schliessen)
        namen = {w["name"] for w in s.anfrage("tools/list")["result"]["tools"]}
        antwort = s.anfrage("tools/call", {"name": "story_schneiden", "arguments": {"story_id": "S-0", "teile": ["S-9"], "grund": "g"}})
        s.schliessen()
        return "story_schneiden" in namen, antwort

    def auftrag(self):
        with kern.lesen() as db:
            return planung._auftrag_team(db, planung.planung_von(db, self.alt)["id"], "A1")

    def test_ausgeliefert_aus(self):
        self.assertNotIn(NAME, plattformschalter.laden(PLATTFORMEN))
        self.assertNotIn(NAME, json.loads((PLATTFORMEN / plattformschalter.NAME).read_text(encoding="utf-8")))
        self.assertFalse(planung.neuschnitt_an())

    def test_wort_eingetragen_schalter_aus(self):
        """Bauhinweis des Architekten: Auftrag nennt es nicht, der Server bietet es nicht an, ein Aufruf wird verweigert."""
        self.sperren()
        self.assertIn("story_schneiden", profile.werkzeug_positivliste()["backlog"])
        for wert in (None, {"ein": False}, {"ein": "true"}, True, {"ein": True, "x": 1}):
            with self.subTest(wert=wert):
                self.schalten(wert)
                self.assertFalse(self.angeboten())
                self.assertNotIn("story_schneiden", self.auftrag())
                self.verweigert_ohne_spur("story_neuschnitt_aus")
        an, antwort = self.server()
        self.assertEqual((an, antwort["error"]["code"]), (False, -32602))

    def test_gegenprobe_schalter_an(self):
        self.schalten({"ein": True})
        self.assertTrue(self.angeboten())
        self.assertIn("`story_schneiden`", self.auftrag())
        an, antwort = self.server()
        self.assertTrue(an)
        self.assertNotIn("error", antwort)

    def test_unlesbar_gilt_aus(self):
        with mock.patch.object(kern, "modell", side_effect=OSError):
            self.assertFalse(planung.neuschnitt_an())

    def test_nur_die_datei_des_gruenders_schaltet_ein(self):
        """Kein Agent, keine Vollmacht, kein Zeitablauf: weder platforms.yaml noch laufzeit/konfiguration.json; kein Modul schreibt den Schlüssel."""
        self.assertNotIn(NAME, plattformschalter.mischen({NAME: {"ein": True}}, PLATTFORMEN))
        with tempfile.TemporaryDirectory() as ordner:
            (Path(ordner) / plattformschalter.NAME).write_text(json.dumps({NAME: {"ein": True}}), encoding="utf-8")
            self.assertEqual(plattformschalter.mischen({}, ordner)[NAME], {"ein": True}, "Gegenprobe")
        self.einschalten(**{NAME: {"ein": True}})
        self.assertFalse(planung.neuschnitt_an())
        nennen = sorted(p.name for p in PLATTFORMEN.glob("*.py") if NAME in p.read_text(encoding="utf-8"))
        self.assertEqual(nennen, ["konsequenzautomat.py", "plattformschalter.py"], "nur Beschreibung und Konstante")

    def test_aus_bleibt_die_funktion_wie_nach_s1645(self):
        self.sperren()
        with self.als("a1-po"):
            self.ok(planung.story_schneiden(self.alt, self.teile, "neuer Ansatz"))
        self.assertEqual(self.eintrag(self.alt)["status"], "zurueck")


class GuterFall(NeuschnittTest):
    def test_alte_story_endet_kanten_und_kette_bleiben(self):
        self.schalten({"ein": True})
        vor, nach = (self.story_bereit(self.eintrag(self.alt)["parent"]) for _ in range(2))
        with kern.transaktion() as db:
            for story, vorgaengerin in ((self.alt, vor), (nach, self.alt)):
                db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', ?)", (story, vorgaengerin, kern.jetzt_iso()))
        self.sperren_mit_vorgaengerin(vor)
        zustimmung = self.zustimmen(self.stempel())
        musse = self.traeger_von(self.alt)
        self.assertTrue(musse, "die alte Story trägt ein Muss")
        with mock.patch.object(kern, "nachweis", wraps=kern.nachweis) as kette:
            antwort = self.ok(self.aufruf(zustimmung))
        self.assertEqual(self.eintrag(self.alt)["status"], "verworfen")
        for teil in self.teile:
            self.assertLessEqual(musse, self.traeger_von(teil))
        kanten = {tuple(z) for z in self.zeilen("SELECT story, vorgaengerin FROM story_vorgaenger")}
        for teil in self.teile:
            self.assertLessEqual({(teil, vor), (nach, teil)}, kanten)
        daten = next(a.args[1] for a in kette.call_args_list if a.args[0] == "planung.story_schneiden")
        self.assertEqual((daten["zustimmung"], daten["gesperrt"], daten["verwerfung"]), (zustimmung, "gesperrt_konsequenz", antwort["verwerfung"]))
        self.assertEqual(daten["zugestimmt_von"], "einheit-a-po")
        ende = next(a.args[1] for a in kette.call_args_list if a.args[0] == "backlog.verwerfen_bestaetigen")
        self.assertEqual((ende["zugestimmt_von"], ende["beantragt_von"]), ("einheit-a-po", "a1-po"))

    def sperren_mit_vorgaengerin(self, vor):
        self.setze(vor, status="abgenommen")
        self.sperren()

    def test_muss_ohne_traeger_bleibt_verweigert(self):
        self.schalten({"ein": True})
        self.sperren()
        with kern.transaktion() as db:  # keines der Teile trägt mehr
            db.execute("DELETE FROM kriterium_traeger WHERE eintrag IN (?, ?)", tuple(self.teile))
        zustimmung = self.zustimmen(self.stempel())
        self.verweigert_ohne_spur("traeger_fehlt", zustimmung)


class Negativ(NeuschnittTest):
    def setUp(self):
        super().setUp()
        self.schalten({"ein": True})

    def test_ohne_zustimmung(self):
        self.sperren()
        self.verweigert_ohne_spur("zustimmung_fehlt")
        self.verweigert_ohne_spur("zustimmung_unbekannt", "D-999999")

    def test_zustimmung_einer_anderen_einheit(self):
        self.sperren()
        fremd = self.zustimmen(self.stempel(), agent="einheit-q-po")
        self.verweigert_ohne_spur("zustimmung_nicht_vom_e_po", fremd)

    def test_zustimmung_zu_einem_anderen_schnitt(self):
        self.sperren()
        stempel = self.stempel()
        self.verweigert_ohne_spur("zustimmung_anderer_schnitt", self.zustimmen(stempel, nennt=[self.alt, self.teile[0]]))
        zustimmung = self.zustimmen(stempel)
        self.verweigert_ohne_spur("zustimmung_anderer_schnitt", zustimmung, teile=[self.teile[0]])

    def test_teil_nach_der_zustimmung_geaendert(self):
        self.sperren()
        zustimmung = self.zustimmen(self.stempel())
        self.setze(self.teile[1], was="etwas anderes")
        self.verweigert_ohne_spur("zustimmung_anderer_schnitt", zustimmung)

    def test_teil_geaendert_und_zurueckgestellt(self):
        """X, Y, X: Der E-PO stimmt zu, während das Teil auf Y steht, auch mit dem Stempel von X; zurück auf X gilt nichts davon."""
        self.sperren()
        teil = self.teile[1]
        x = self.eintrag(teil)["was"]
        stempel_x = self.stempel()
        with self.als("a1-po"):
            self.ok(backlog.eintrag_aendern(teil, was="etwas anderes"))
        zustimmungen = [self.zustimmen(stempel_x), self.zustimmen(self.stempel())]
        with self.als("a1-po"):
            self.ok(backlog.eintrag_aendern(teil, was=x))
        self.assertEqual(self.eintrag(teil)["was"], x)
        for zustimmung in zustimmungen:
            with self.subTest(zustimmung=zustimmung):
                self.verweigert_ohne_spur("zustimmung_anderer_schnitt", zustimmung)

    def test_sprint_nach_der_zustimmung_geaendert(self):
        self.sperren()
        for feld in ("sprint", "etappe_sprint"):
            with self.subTest(feld=feld):
                alt = self.eintrag(self.teile[0])[feld]
                zustimmung = self.zustimmen(self.stempel())
                self.setze(self.teile[0], **{feld: "99"})
                self.verweigert_ohne_spur("zustimmung_anderer_schnitt", zustimmung)
                self.setze(self.teile[0], **{feld: alt})

    def test_ruecknahme_in_abweichender_form(self):
        self.sperren()
        stempel = self.stempel()
        for text in (f"Ruecknahme Neuschnitt {self.alt}, Stempel {stempel}", f"Ich ziehe meine Zustimmung zurück ({stempel.lower()})."):
            with self.subTest(text=text):
                zustimmung = self.zustimmen(stempel)
                ruecknahme = self.zustimmen(stempel, text=text)
                self.assertEqual(self.verweigert_ohne_spur("zustimmung_zurueckgenommen", zustimmung)["daten"]["ruecknahme"], ruecknahme)

    def test_ablehnung_mit_allen_kennungen(self):
        self.sperren()
        stempel = self.stempel()
        kennungen = ", ".join([self.alt, *self.teile, stempel])
        form = f"Zustimmung Neuschnitt {self.alt}, Teile {', '.join(sorted(self.teile))}, Stempel {stempel}"
        for text in (f"Abgelehnt: {kennungen}", f"Abgelehnt. {form}", f"{form} wird nicht erteilt"):
            with self.subTest(text=text):
                self.verweigert_ohne_spur("zustimmung_form_abweichend", self.zustimmen(stempel, text=text))

    def test_zustimmung_zurueckgenommen(self):
        self.sperren()
        stempel = self.stempel()
        zustimmung = self.zustimmen(stempel)
        ruecknahme = self.zustimmen(stempel, text=f"Rücknahme Neuschnitt {self.alt}, Stempel {stempel}")
        self.assertEqual(self.verweigert_ohne_spur("zustimmung_zurueckgenommen", zustimmung)["daten"]["ruecknahme"], ruecknahme)

    def test_zustimmung_nach_der_ruecknahme_gilt(self):
        """Gegenfall: Zählt nur, was später ist als die genannte Zustimmung, und nur vom E-PO der Einheit."""
        self.sperren()
        stempel = self.stempel()
        text = f"Rücknahme Neuschnitt {self.alt}, Stempel {stempel}"
        self.zustimmen(stempel, text=text)
        zustimmung = self.zustimmen(stempel)
        self.zustimmen(stempel, agent="einheit-q-po", text=text)
        self.ok(self.aufruf(zustimmung))

    def test_offener_kriterienantrag(self):
        self.sperren()
        zustimmung = self.zustimmen(self.stempel())
        with kern.transaktion() as db:
            db.execute("INSERT INTO kriterium_antraege (id, eintrag, schluessel, version_alt, messbar, pruefart, grund, art, von, status, ts) "
                       "VALUES ('KA-1', ?, 'k1', 1, 'neu', 'urteil', 'g', 'ersetzen', 'a1-po', 'offen', ?)", (self.alt, kern.jetzt_iso()))
        self.verweigert_ohne_spur("kriterium_antrag_offen", zustimmung)

    def schritt(self, art):
        with self.als("a1-po"):
            return self.ok(aussen.aussenschritt_anlegen(art, self.alt, "Werkzeug bedienen", "Ergebnisdatei", "", wirkung="keine"))["id"]

    def test_offener_aussenschritt(self):
        self.sperren()
        zustimmung = self.zustimmen(self.stempel())
        kennung = self.schritt("werkzeug")
        self.assertEqual(self.verweigert_ohne_spur("aussenschritt_offen", zustimmung)["daten"]["aussenschritte"], [kennung])

    def test_go_nicht_widerrufen(self):
        self.sperren()
        zustimmung = self.zustimmen(self.stempel())
        kennung = self.schritt("werkzeug")
        with kern.transaktion() as db:  # ein abgeschlossener go-Schritt, dessen Go noch gilt
            db.execute("UPDATE aussenschritte SET art = 'go', status = 'abgeschlossen', go_sha256 = 'x' WHERE id = ?", (kennung,))
        self.assertEqual(self.verweigert_ohne_spur("aussenschritt_offen", zustimmung)["daten"]["aussenschritte"], [kennung])

    def test_nicht_gesperrte_story(self):
        self.verweigert_ohne_spur("story_nicht_gesperrt")

    def test_fremdes_team(self):
        self.sperren()
        self.verweigert_ohne_spur("nur_t_po_des_teams", agent="q1-po")

    def test_linter_rot(self):
        self.sperren()
        zustimmung = self.zustimmen(self.stempel())
        einwand = {"regel": "L2", "version": 1, "schwere": "test", "code": "eingang_ohne_kante", "kennung": self.teile[0], "text": "t"}
        with mock.patch.object(planlinter, "pruefen", return_value=[]), mock.patch.object(planlinter, "einwaende", return_value=[einwand]):
            self.verweigert_ohne_spur("linter_rot", zustimmung)
        self.assertEqual(self.sperre(self.alt), "gesperrt_konsequenz")
