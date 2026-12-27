"""S-442 (Z-38 A-k4; Träger SV-10, D-14, Z36-k4): die Pflichttests k4-Grenze und k4-AS160.

k4-Grenze: Grenze offener Schritte je Ziel und Art (Standard 20, in der Konfiguration, ohne die Schritte der Plattform); ein go-Schritt sperrt seine Story
nicht; `firma pruefen` meldet `ablage_go`. k4-AS160: ablegen ohne `ablage_go` → `ablage_fehlt`; danach abschliessen ohne `--grund` verweigert; `--grund` am
go-Schritt nur durch den Architekten, mit Erlöschen in der Antwort und Nachricht an den Gründer.

Basisklassen werden über ihr Modul angesprochen, damit pytest sie hier nicht ein zweites Mal sammelt."""
import json
from pathlib import Path
from unittest import mock

import yaml

import test_architektweg

import aussen
import backlog
import cli
import dauerauftrag
import kern
import takt
import vollmacht
import werkstatt


class GrenzeTest(test_architektweg.WegTest):
    def offene(self, art=None):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM aussenschritte WHERE status IN ('anfrage', 'in_arbeit') AND art = COALESCE(?, art)", (art,)).fetchone()[0]


class K4Grenze(GrenzeTest):
    def seite(self, nummer):
        """Je Schritt ein eigenes Paket: dieselbe Summe verweigert R-6 (S-601) vor der Grenze."""
        return self.paket(self.story, f"seite-{nummer}", f"<h1>Seite {nummer}</h1>\n")

    def test_sechster_eines_anlegers_angenommen_der_21_verweigert(self):
        for nummer in range(1, 21):
            self.ok(self.go_anlegen(zweck=f"Go {nummer}", paket=self.seite(nummer)))
        self.assertEqual((aussen.OFFEN_MAX_JE_ZIEL_ART, self.offene("go")), (20, 20))
        antwort = self.nein(self.go_anlegen(zweck="Go 21", paket=self.seite(21)), "zu_viele_offen")
        ziel = antwort["daten"]["ziel"]
        self.assertEqual((antwort["daten"]["hoechstens"], antwort["daten"]["art"], self.eintrag(ziel)["ebene"]), (20, "go", "ziel"))
        self.assertEqual(self.offene("go"), 20, "über der Grenze entsteht nichts")
        self.assertFalse(aussen.ordner("AS-21").exists(), "auch kein Paket")

    def test_je_ziel_gilt_ueber_alle_ebenen_und_anleger(self):
        kern.konfiguration_setzen(**{aussen.OFFEN_SCHLUESSEL: 2})
        feature = self.eintrag(self.story)["parent"]
        ziel = self.eintrag(feature)["parent"]
        self.ok(self.anlegen("a1-po", self.story, zweck="an der Story"))
        self.ok(self.anlegen("einheit-a-po", feature, zweck="am Feature"))
        for agent, bezug in (("stabs-agent", ziel), ("a1-po", self.story), ("einheit-a-po", feature)):
            with self.subTest(bezug=bezug):
                self.assertEqual(self.nein(self.anlegen(agent, bezug, zweck=f"zu viel an {bezug}"), "zu_viele_offen")["daten"]["ziel"], ziel)
        self.ok(self.anlegen("stabs-agent", ziel, zweck="andere Art", art="probe"))
        self.ok(self.anlegen("stabs-agent", self.ziel_bereit(), zweck="anderes Ziel"))

    def test_schritte_der_plattform_zaehlen_nicht(self):
        kern.konfiguration_setzen(**{aussen.OFFEN_SCHLUESSEL: 1})
        with kern.transaktion() as db:
            for nummer in range(1, 4):
                aussen.anlegen_intern(db, "messung", self.story, f"Messung {nummer}", "Wert", kriterium=f"{self.story}:x{nummer}")
        self.ok(self.anlegen("a1-po", self.story, zweck="erste eigene", art="messung"))
        self.nein(self.anlegen("a1-po", self.story, zweck="zweite eigene", art="messung"), "zu_viele_offen")

    def test_abgeschlossene_und_abgelehnte_zaehlen_nicht(self):
        kern.konfiguration_setzen(**{aussen.OFFEN_SCHLUESSEL: 1})
        erster = self.ok(self.anlegen("a1-po", self.story, zweck="erster"))["id"]
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", erster, notiz="fertig"))
        zweiter = self.ok(self.anlegen("a1-po", self.story, zweck="zweiter"))["id"]
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", zweiter, "nicht nötig"))
        self.ok(self.anlegen("a1-po", self.story, zweck="dritter"))

    def test_grenze_aus_der_konfiguration_nie_still_ersetzt(self):
        for wert in (0, -1, "20", 1.5, True):
            with self.subTest(wert=wert):
                kern.konfiguration_setzen(**{aussen.OFFEN_SCHLUESSEL: wert})
                self.nein(self.anlegen("a1-po", self.story, zweck=f"Wert {wert}"), "konfiguration_ungueltig")
        self.assertEqual(self.offene(), 0)

    def test_go_schritt_sperrt_die_story_nicht(self):
        kennung = self.ok(self.go_anlegen())["id"]
        with kern.lesen() as db:
            self.assertEqual((aussen.offen_an(db, self.story), aussen.go_haelt_baum(db, self.story)), (None, kennung))
        self.assertNotIn("aussenschritt", [u["grund"] for u in takt.faellige_arbeit(kern.modell())[1] if u["gegenstand"] == self.story])
        self.story_gezogen(story=self.story)

    def test_andere_arten_sperren_die_story_weiter(self):
        kennung = self.ok(self.anlegen("a1-po", self.story, zweck="Werkzeug"))["id"]
        self.ok(self.go_anlegen())
        with self.als("a1-autor-1"):
            self.assertEqual(self.nein(backlog.ziehen(self.story), "aussenschritt_offen")["daten"]["aussenschritt"], kennung)

    def test_go_schritt_am_feature_wartet_wie_bisher(self):
        feature = self.eintrag(self.story)["parent"]
        kennung = self.ok(self.go_anlegen(bezug=feature))["id"]
        with kern.lesen() as db:
            self.assertEqual(aussen.offen_an(db, feature), kennung)

    def test_arbeitsbaum_bleibt_solange_der_go_schritt_offen_ist(self):
        kennung = self.ok(self.go_anlegen())["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (self.story,))
        baum = [("web", self.home / "werkstatt" / self.story / "web")]
        with mock.patch.object(werkstatt, "_arbeitsbaeume", return_value=baum), \
                mock.patch.object(werkstatt, "_baum_raeumen", return_value=(True, "", 0)) as raeumen:
            self.assertEqual(werkstatt.raeumen([self.story]), {"geblieben": [{"story": self.story, "produkt": "web", "grund": "go_offen"}]})
            raeumen.assert_not_called()
            self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", kennung, "nicht mehr nötig"))
            self.assertEqual(werkstatt.raeumen([self.story]), {"geraeumt": [{"story": self.story, "produkt": "web"}]})


class K4GrenzePruefen(GrenzeTest):
    """`firma pruefen` meldet `ablage_go` als Befund (Hinweis, nicht rot), nie mit dem Pfad."""

    def befund(self, grund):
        zeile = cli._ablage()
        self.assertEqual((zeile["pruefung"], zeile["ok"]), ("ablage", True))
        self.assertIn(f"Befund: {grund}", zeile["info"])
        self.assertIn("ablage_go", zeile["info"])
        self.assertEqual(aussen.ablage_nennen()["grund"], grund)
        return zeile["info"]

    def test_ablage_fehlt(self):
        self.befund("ablage_fehlt")

    def test_ablage_ungueltig(self):
        pfad = self.fremder_ordner() / "gibt-es-nicht"
        kern.konfiguration_setzen(**{aussen.ABLAGE_SCHLUESSEL: str(pfad)})
        self.assertNotIn(str(pfad), self.befund("ablage_ungueltig"))

    def test_ablage_in_der_firma(self):
        pfad = self.home / "ablage"
        pfad.mkdir()
        kern.konfiguration_setzen(**{aussen.ABLAGE_SCHLUESSEL: str(pfad)})
        self.assertNotIn(str(pfad), self.befund("ablage_in_der_firma"))

    def test_gueltige_ablage_ohne_befund(self):
        self.ablage()
        self.assertEqual((cli._ablage()["info"], aussen.ablage_nennen()), ("ok", {"gueltig": True}))


class K4AS160(GrenzeTest):
    def go_ohne_ablage(self):
        """Der Fall AS-160: Gruenders Go steht, ablegen scheitert, weil ablage_go fehlt."""
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "ablage_fehlt")
        return kennung

    def unveraendert(self, kennung):
        self.assertEqual((self.zeile(kennung)["status"], self.gilt(kennung)), ("in_arbeit", (True, "")))

    def test_ohne_grund_verweigert(self):
        kennung = self.go_ohne_ablage()
        for dazu in ({"notiz": "übertragen"}, {"dateien": [self.datei("bericht.md")]}):
            with self.subTest(dazu=sorted(dazu)):
                self.nein(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, **dazu), "go_ohne_ablage")
        self.unveraendert(kennung)

    def test_architekt_ohne_grund_verweigert(self):
        self.erteilt()
        kennung = self.go_ohne_ablage()
        with self.architekt_sitzung():
            code, text = self.firma("aussen", "abschliessen", kennung, "--notiz", "x", *self.da())
        self.verweigert((code, text), "nicht_architekt_art")
        self.unveraendert(kennung)

    def test_aktive_vollmacht_mit_grund_am_go_schritt_ohne_ablage_verweigert(self):
        """S-443 (k1, FR-264 B2): mit dem echten Block aus model/platforms.yaml und ohne Eingriff in `vollmacht.WIRKSAM`. Die Zeile E16-14 ist nicht wirksam."""
        modell_datei = Path(__file__).resolve().parents[2] / "model" / "platforms.yaml"
        block = yaml.safe_load(modell_datei.read_text(encoding="utf-8"))["vollmacht_architekt"]
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"] = {**(modell.get("platforms") or {}), "vollmacht_architekt": block}
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")
        self.assertEqual(vollmacht.pruefen(), block["fassung"], "die Vollmacht ist aktiv")
        ablage = self.ablage()
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        self.assertEqual(list(ablage.iterdir()), [])
        self.unveraendert(kennung)

        def stand():
            with kern.lesen() as db:
                return dict(self.zeile(kennung)), db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0]

        vorher = stand()
        with self.architekt_sitzung():
            antwort = self.firma("aussen", "abschliessen", kennung, "--als", "architekt", "--vollmacht", "--grund", "Ablage fehlt")
        self.verweigert(antwort, "nur_gruender_terminal")
        self.assertEqual(stand(), vorher)
        self.unveraendert(kennung)
        self.assertEqual(list(ablage.iterdir()), [])

    def test_grund_durch_den_gruender_verweigert(self):
        kennung = self.go_ohne_ablage()
        self.nein(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, notiz="x", grund="Ablage fehlt"), "grund_nur_architekt")
        self.unveraendert(kennung)

    def test_grund_durch_den_architekten_nennt_das_erloeschen_und_meldet_dem_gruender(self):
        self.erteilt()
        kennung = self.go_ohne_ablage()
        vorher = [n for n in self.nachrichten(kennung) if n["an"] == "gruender"]
        with self.architekt_sitzung():
            code, text = self.firma("aussen", "abschliessen", kennung, "--grund", "Merkwort-Grund-7: Ablage fehlt", *self.da())
        self.entschieden((code, text))
        self.assertIn("erloschen", text)
        self.assertEqual(self.gilt(kennung), (False, "go_widerrufen"))
        zeile = self.zeile(kennung)
        self.assertEqual((zeile["status"], zeile["bedient_von"], zeile["grund"]),
                         ("abgeschlossen", "unternehmensarchitekt", "Merkwort-Grund-7: Ablage fehlt"))
        neu = [n for n in self.nachrichten(kennung) if n["an"] == "gruender"][len(vorher):]
        self.assertEqual([n["von"] for n in neu], ["unternehmensarchitekt"])
        eintrag = self.letzter("aussen.abschliessen")["daten"]
        self.assertTrue(eintrag["go_erloschen"])
        self.assertTrue(eintrag["grund_sha256"] and eintrag["nachricht_gruender"])
        self.assertNotIn("Merkwort-Grund-7", str(eintrag), "die Kette trägt nur sha256")

    def test_widerrufener_dauerauftrag_verweigert(self):
        """k11: Widerruft der Gründer den Dauerauftrag, schließt der Architekt auch mit Grund nicht mehr ab."""
        auftrag = self.erteilt()
        kennung = self.go_ohne_ablage()
        self.ok(self.mensch(dauerauftrag.widerrufen_mensch, "gruender", auftrag, "zurück"))
        with self.architekt_sitzung():
            code, text = self.firma("aussen", "abschliessen", kennung, "--grund", "Ablage fehlt", *self.da(auftrag))
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED"), text)
        self.unveraendert(kennung)

    def test_grund_ohne_erloeschen_verweigert(self):
        kennung = self.ok(self.go_anlegen())["id"]  # noch ohne Go
        self.nein(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, notiz="Befund", grund="x"), "grund_ohne_erloeschen")
        anderer = self.ok(self.anlegen("a1-po", self.story, zweck="Werkzeug"))["id"]
        self.nein(self.mensch(aussen.abschliessen_mensch, "gruender", anderer, notiz="x", grund="x"), "grund_ohne_erloeschen")

    def test_mit_ablage_ohne_grund_wie_bisher(self):
        self.ablage()
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        self.ok(self.mensch(aussen.ablegen_mensch, "gruender", kennung))
        daten = self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, notiz="übertragen"))
        self.assertNotIn("go", daten)

    def test_im_lauf_des_architekten_bleibt_go_gesperrt(self):
        kennung = self.go_ohne_ablage()
        with self.als("unternehmensarchitekt"):
            self.nein(aussen.aussenschritt_abschliessen(kennung, notiz="x"), "nicht_architekt_art")
        self.unveraendert(kennung)
