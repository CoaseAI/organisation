"""0.13.0, Block 9 (Richtung Gruender 14.11., Eintrag 059): Go als Außenschritt der Art go, gebunden an die Prüfsumme des Pakets, widerrufbar; Ablage mit go.json.
„Art go mit Prüfsumme“ und „Go vorab: je Planung, nach Prüfung“. Prüfung zu 0.13.0 (R4-1, R4-2, R4-3, R4-5): Go vorab nach Gruenders Wahl vom 2026-11-13 („Du
setzt das Go vorab mit der Planfreigabe. Je Rubrik prüft der Architekt den Inhalt und beginnt dann den Go-Schritt, gebunden an die Prüfsumme. Bei einem Befund
fragt er dich. Widerrufbar.“). Die Klasse GoVorab ist dafür neu geschrieben: Den Vermerk je Planung gibt es nicht mehr, kein go-Schritt gilt beim Anlegen.
0.14.0, Rollenschnitt (Eintrag 064): Die Go-Prüfung macht der Stab, nicht mehr der Architekt. Die Erwartungen in GoVorab und Texte sind darauf umgestellt,
jede mit Grund im Kommentar; neue Fälle (Takt, Selbstprüfung, organisation, Messung) stehen in `test_rollenschnitt_go_pruefung`."""
import contextlib
import hashlib
import io
import json
import os
import re
from pathlib import Path

from hilfe import PLATTFORMEN_ORDNER
from test_aussen import AussenTest
from test_guard import GuardTest

import aussen
import cli
import freigabe
import kern
import planung
import sicherung

ARCHITEKT = "unternehmensarchitekt"
STAB = "stabs-agent"  # 0.14.0: Prüfer unter dem Go vorab
REPO = PLATTFORMEN_ORDNER.parent


class GoTest(AussenTest):
    def setUp(self):
        super().setUp()
        self.story = self.story_bereit()
        self.p = self.planung_von(self.story)["id"]

    def go_paket(self, inhalt="<h1>Seite</h1>\n"):
        """Paket mit Unterordner und Binärdatei unter werkstatt/<story>/web/seite."""
        quelle = self.paket(self.story, "seite", inhalt)
        (self.home / quelle / "bilder").mkdir(exist_ok=True)
        (self.home / quelle / "bilder" / "logo.bin").write_bytes(bytes(range(256)) * 3)
        return quelle

    def go_anlegen(self, agent="a1-po", zweck="Go für die Startseite", erwartet="Ja oder Nein mit Befund", paket=None, bezug=None):
        quelle = self.go_paket() if paket is None else paket
        return self.anlegen(agent, bezug or self.story, zweck=zweck, art="go", erwartet=erwartet, paket=quelle)

    def go(self, kennung):
        return self.ok(self.mensch(aussen.beginnen_mensch, "gruender", kennung))

    def ablage(self):
        ordner = self.fremder_ordner()
        kern.konfiguration_setzen(**{aussen.ABLAGE_SCHLUESSEL: str(ordner)})
        return ordner

    def gilt(self, kennung):
        with kern.lesen() as db:
            return aussen.go_gilt(db, self.zeile(kennung))

    def vermerk(self, kennung, ergebnis="ok", notiz="Seiten, Belege und Personen geprüft", agent=STAB):
        """Prüfung zu 0.13.0: der Vermerk je go-Schritt unter dem Go vorab (ok beginnt, einwand ist ein Befund). 0.14.0 (Rollenschnitt): Standard der Stab,
        vorher der Architekt; die go-Schritte legt hier der T-PO an, also prüft der Stab keinen eigenen."""
        with self.als(agent):
            return aussen.go_pruefung_vermerken(kennung, ergebnis, notiz)

    def go_vorab(self, grund="Seiten der Planung vorab freigegeben"):
        return self.mensch(planung.go_vorab_mensch, "gruender", self.p, grund)


class Anlegen(GoTest):
    def test_go_braucht_paket_und_po(self):
        self.nein(self.go_anlegen(paket=""), "go_ohne_paket")
        story, _ = self.story_gezogen("a1-autor-1", self.story)
        self.nein(self.go_anlegen(agent="a1-autor-1"), "go_nur_po")  # ein T-UT auch mit Claim nicht
        self.nichts_abgelegt()
        daten = self.ok(self.go_anlegen())
        self.assertEqual((daten["status"], daten["paket_dateien"], daten["hinweis"]), ("anfrage", 2, aussen.NACH_DEM_ANLEGEN_GO))
        self.assertNotIn("go", daten)
        zeile = self.zeile(daten["id"])
        self.assertEqual((zeile["go_sha256"], zeile["go_von"], zeile["go_widerrufen"]), ("", "", ""))
        self.assertEqual(self.gilt(daten["id"]), (False, "go_fehlt"))
        for agent in ("einheit-a-po", "stabs-agent"):  # E-PO und Stab dürfen auch
            self.ok(self.go_anlegen(agent=agent, zweck=f"Go von {agent}", paket=self.paket(self.story, agent, f"<h1>{agent}</h1>\n")))


class Beginnen(GoTest):
    def test_go_gibt_nur_gruender(self):
        kennung = self.ok(self.go_anlegen())["id"]
        with self.als(ARCHITEKT):  # der Architekt bedient go weiterhin nicht
            for antwort in (aussen.aussenschritt_beginnen(kennung), aussen.aussenschritt_abschliessen(kennung, notiz="x"), aussen.aussenschritt_ablehnen(kennung, "x")):
                self.nein(antwort, "nicht_architekt_art")
            self.nein(aussen.beginnen_mensch("gruender", kennung), "nur_mensch_im_eigenen_terminal")
            self.nein(aussen.ablegen_mensch("gruender", kennung), "nur_mensch_im_eigenen_terminal")
        self.nein(self.mensch(aussen.beginnen_mensch, "sparring", kennung), "nur_gruender")
        self.assertEqual(self.zeile(kennung)["status"], "anfrage")
        daten = self.go(kennung)
        zeile = self.zeile(kennung)
        self.assertEqual((daten["status"], daten["go"]["von"], daten["go"]["sha256"], daten["go"]["planung"]), ("in_arbeit", "gruender", zeile["paket_sha256"], self.p))
        self.assertEqual((zeile["go_sha256"], zeile["go_von"], zeile["go_planung"], zeile["bedient_von"]), (zeile["paket_sha256"], "gruender", self.p, "gruender"))
        self.assertTrue(zeile["go_zeit"])
        nachweis = self.letzter("aussen.beginnen")
        self.assertEqual((nachweis["agent"], nachweis["daten"]["go_sha256"], nachweis["daten"]["go_planung"]), ("mensch:gruender", zeile["paket_sha256"], self.p))
        self.assertEqual(self.gilt(kennung), (True, ""))

    def test_andere_arten_unveraendert(self):
        """Beginnen einer anderen Art trägt kein Go und keine neuen Felder im Nachweis."""
        kennung = self.ok(self.anlegen("a1-po", self.story, art="review", paket=self.go_paket()))["id"]
        daten = self.ok(self.mensch(aussen.beginnen_mensch, "gruender", kennung))
        self.assertNotIn("go", daten)
        self.assertEqual(set(self.letzter("aussen.beginnen")["daten"]), {"id", "bezug"})
        self.assertEqual(self.zeile(kennung)["go_sha256"], "")
        self.assertEqual(self.gilt(kennung), (False, "art_falsch"))


class Pruefsumme(GoTest):
    def test_quelle_geaendert_verweigert_das_go(self):
        quelle = self.go_paket()
        kennung = self.ok(self.go_anlegen(paket=quelle))["id"]
        (self.home / quelle / "README.md").write_text("anderer Stand\n", encoding="utf-8")
        daten = self.nein(self.mensch(aussen.beginnen_mensch, "gruender", kennung), "paket_geaendert")["daten"]
        self.assertEqual(daten["teil"], "quelle")
        self.assertEqual((self.zeile(kennung)["status"], self.zeile(kennung)["go_sha256"]), ("anfrage", ""))
        (self.home / quelle / "README.md").write_text("<h1>Seite</h1>\n", encoding="utf-8")
        self.go(kennung)  # derselbe Stand wie beim Anlegen: Das Go geht wieder

    def test_quelle_entfernt_verweigert(self):
        quelle = self.go_paket()
        kennung = self.ok(self.go_anlegen(paket=quelle))["id"]
        (self.home / quelle / "bilder" / "logo.bin").unlink()
        daten = self.nein(self.mensch(aussen.beginnen_mensch, "gruender", kennung), "paket_geaendert")["daten"]
        self.assertEqual(daten["teil"], "quelle")
        import shutil
        shutil.rmtree(self.home / quelle)
        self.assertEqual(self.nein(self.mensch(aussen.beginnen_mensch, "gruender", kennung), "paket_geaendert")["daten"]["ursache"], "paket_fehlt")

    def test_festgehaltene_kopie_geaendert_verweigert(self):
        kennung = self.ok(self.go_anlegen())["id"]
        kopie = aussen.ordner(kennung) / "paket" / "README.md"
        kopie.write_text("untergeschoben\n", encoding="utf-8")
        self.assertEqual(self.nein(self.mensch(aussen.beginnen_mensch, "gruender", kennung), "paket_geaendert")["daten"]["teil"], "ablage")
        self.assertEqual(self.zeile(kennung)["status"], "anfrage")

    def test_paket_nach_dem_go_geaendert_gilt_nicht_mehr(self):
        """„Ändert sich das Paket nach dem Go, gilt es nicht mehr (Prüfung beim Ablegen).“"""
        quelle = self.go_paket()
        kennung = self.ok(self.go_anlegen(paket=quelle))["id"]
        self.go(kennung)
        ablage = self.ablage()
        (self.home / quelle / "neu.html").write_text("dazu\n", encoding="utf-8")
        self.assertEqual(self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "paket_geaendert")["daten"]["teil"], "quelle")
        (self.home / quelle / "neu.html").unlink()
        (aussen.ordner(kennung) / "paket" / "README.md").write_text("untergeschoben\n", encoding="utf-8")
        self.assertEqual(self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "paket_geaendert")["daten"]["teil"], "ablage")
        self.assertEqual(list(ablage.iterdir()), [], "nichts abgelegt, kein Rest")

    def test_bestand_ohne_paket(self):
        """Ein go-Schritt ohne Paket (Zwischenstand von 0.13.0 vor Block 9): Ein Go gibt es nicht, Gruender schließt mit Befund ab oder lehnt ab."""
        kennung = self.ok(self.go_anlegen())["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET paket = '', paket_dateien = '[]', paket_sha256 = '' WHERE id = ?", (kennung,))
        self.nein(self.mensch(aussen.beginnen_mensch, "gruender", kennung), "go_ohne_paket")
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, notiz="Befund: Text fehlt"))
        self.assertEqual(self.gilt(kennung), (False, "go_fehlt"))


class Widerruf(GoTest):
    def test_widerruf_wirkt(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.nein(self.mensch(aussen.widerrufen_mensch, "gruender", kennung, "zu früh"), "go_fehlt")
        self.go(kennung)
        self.ablage()
        self.nein(self.mensch(aussen.widerrufen_mensch, "sparring", kennung, "nein"), "nur_gruender")
        self.nein(self.mensch(aussen.widerrufen_mensch, "gruender", kennung, ""), "pflichtfeld_leer:grund")
        with self.als("a1-po"):
            self.nein(aussen.widerrufen_mensch("gruender", kennung, "x"), "nur_mensch_im_eigenen_terminal")
        daten = self.ok(self.mensch(aussen.widerrufen_mensch, "gruender", kennung, "Merkwort-Widerruf-9: Text noch falsch"))
        self.assertEqual((daten["status"], daten["go"]), ("in_arbeit", "widerrufen"))
        self.assertIn("abschliessen", daten["weiter"])
        zeile = self.zeile(kennung)
        self.assertEqual((zeile["go_widerruf_von"], zeile["go_widerruf_grund"], zeile["status"]), ("gruender", "Merkwort-Widerruf-9: Text noch falsch", "in_arbeit"))
        self.assertEqual(self.gilt(kennung), (False, "go_widerrufen"))
        self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "go_widerrufen")
        self.nein(self.mensch(aussen.widerrufen_mensch, "gruender", kennung, "noch einmal"), "go_bereits_widerrufen")
        nachweis = self.letzter("aussen.go_widerrufen")
        self.assertEqual((nachweis["agent"], nachweis["daten"]["go_von"]), ("mensch:gruender", "gruender"))
        self.assertNotIn("Merkwort-Widerruf-9", json.dumps(self.kette(), ensure_ascii=False))
        self.assertEqual([n["an"] for n in self.nachrichten(kennung)], ["a1-po"])
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, notiz="Befund: Text auf der Startseite falsch"))  # Befund ohne gültiges Go
        self.assertEqual(self.gilt(kennung), (False, "go_widerrufen"))

    def test_widerruf_nur_an_go(self):
        kennung = self.ok(self.anlegen("a1-po", self.story, art="review"))["id"]
        self.nein(self.mensch(aussen.widerrufen_mensch, "gruender", kennung, "x"), "art_falsch")

    def test_abgelehnt_beendet_das_go(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        self.ok(self.mensch(aussen.ablehnen_mensch, "sparring", kennung, "doch nicht"))
        self.assertEqual(self.gilt(kennung), (False, "status_falsch"))


class Ablegen(GoTest):
    def test_ohne_ablageort_verweigert(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "ablage_fehlt")
        for wert, grund in (("relativ/ordner", "ablage_ungueltig"), (str(self.fremder_ordner() / "fehlt"), "ablage_ungueltig"),
                            (str(self.home / "werkstatt"), "ablage_in_der_firma"), (str(self.home), "ablage_in_der_firma")):
            with self.subTest(grund=grund, wert=wert):
                (self.home / "werkstatt").mkdir(exist_ok=True)
                kern.konfiguration_setzen(**{aussen.ABLAGE_SCHLUESSEL: wert})
                antwort = self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), grund)
                self.assertNotIn(str(self.home), json.dumps(antwort, ensure_ascii=False))
        with self.als(None):
            symlink = self.fremder_ordner() / "zeigt_in_die_firma"
            os.symlink(self.home / "werkstatt", symlink)
            kern.konfiguration_setzen(**{aussen.ABLAGE_SCHLUESSEL: str(symlink)})
            self.nein(aussen.ablegen_mensch("gruender", kennung), "ablage_in_der_firma")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM go_ablagen").fetchone()[0], 0)

    def test_ablegen_kopiert_bytegenau_mit_go_json(self):
        quelle = self.go_paket()
        kennung = self.ok(self.go_anlegen(paket=quelle))["id"]
        ablage = self.ablage()
        self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "go_fehlt")  # vor dem Go nichts
        self.go(kennung)
        self.nein(self.mensch(aussen.ablegen_mensch, "sparring", kennung), "nur_gruender")
        daten = self.ok(self.mensch(aussen.ablegen_mensch, "gruender", kennung))
        zeile = self.zeile(kennung)
        self.assertEqual((daten["id"], daten["ort"], daten["dateien"], daten["paket_sha256"]), ("GA-1", f"ablage_go/{kennung}", 2, zeile["go_sha256"]))
        ziel = ablage / kennung
        self.assertEqual(sorted(p.name for p in ablage.iterdir()), [kennung], "kein Rest eines Zwischenordners")
        for name in ("README.md", "bilder/logo.bin"):
            self.assertEqual((ziel / "paket" / name).read_bytes(), (self.home / quelle / name).read_bytes())
        go = json.loads((ziel / "go.json").read_text(encoding="utf-8"))
        self.assertEqual((go["as"], go["paket_sha256"], go["go_von"], go["go_zeit"], go["planung"]), (kennung, zeile["go_sha256"], "gruender", zeile["go_zeit"], self.p))
        # Der Arbeitsplatz kann prüfen: je Datei sha256, und paket_sha256 über die Liste (Schlüssel sortiert, ohne Leerzeichen)
        for eintrag in go["dateien"]:
            self.assertEqual(hashlib.sha256((ziel / "paket" / eintrag["datei"]).read_bytes()).hexdigest(), eintrag["sha256"])
        liste = json.dumps(go["dateien"], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self.assertEqual(hashlib.sha256(liste).hexdigest(), go["paket_sha256"])
        self.assertIn("sha256", go["pruefen"])
        with kern.lesen() as db:
            reihe = dict(db.execute("SELECT * FROM go_ablagen WHERE id = 'GA-1'").fetchone())
        self.assertEqual((reihe["aussenschritt"], reihe["ort"], reihe["paket_sha256"], reihe["go_von"], reihe["mensch"]), (kennung, kennung, zeile["go_sha256"], "gruender", "gruender"))
        nachweis = self.letzter("aussen.ablegen")
        self.assertEqual((nachweis["agent"], nachweis["daten"]["aussenschritt"], nachweis["daten"]["dateien"]), ("mensch:gruender", kennung, 2))
        self.assertNotIn(str(ablage), kern.nachweis_pfad().read_text(encoding="utf-8"))
        self.assertNotIn(str(ablage.resolve()), kern.nachweis_pfad().read_text(encoding="utf-8"))
        self.assertEqual(self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "ablage_vorhanden")["daten"]["ort"], f"ablage_go/{kennung}")
        gezeigt = self.ok(self.mensch(aussen.zeigen_mensch, kennung))
        self.assertEqual(([a["id"] for a in gezeigt["ablagen"]], gezeigt["go_gilt"]), (["GA-1"], True))
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, notiz="übertragen, Abgleich ohne Befund"))
        self.assertEqual(self.gilt(kennung), (True, ""), "nach dem Abschluss gilt das Go weiter")

    def test_ablegen_nur_go(self):
        kennung = self.ok(self.anlegen("a1-po", self.story, art="probe", paket=self.go_paket()))["id"]
        self.ablage()
        self.ok(self.mensch(aussen.beginnen_mensch, "gruender", kennung))
        self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "art_falsch")

    def test_ablageort_geht_nicht_in_die_sicherung(self):
        self.assertIn(aussen.ABLAGE_SCHLUESSEL, sicherung.KONFIG_OHNE)
        self.ablage()
        ziel = self.fremder_ordner()
        sicherung._laufzeit_kopieren(ziel)
        self.assertNotIn(aussen.ABLAGE_SCHLUESSEL, json.loads((ziel / "konfiguration.json").read_text(encoding="utf-8")))


class GoVorab(GoTest):
    """Prüfung zu 0.13.0 (R4-1 High, R4-2, R4-5): Gruenders Wahl vom 2026-11-13. Gruender setzt das Go vorab je Planung ohne Vorbedingung; es gibt nichts frei. Je
    go-Schritt prüft der Stab (0.14.0, vorher der Architekt) den Inhalt genau dieses Pakets und beginnt ihn dann (`go_pruefung_vermerken` ok), gebunden an die neu gerechnete Prüfsumme;
    bei einem Befund (einwand) beginnt er nicht, Gruender bekommt eine Nachricht, und der Schritt bleibt für Gruender. Widerrufbar. Ersetzt die Tests zum Vermerk je
    Planung (vorher: Vermerk Pflicht vor dem Go vorab, jeder go-Schritt galt beim Anlegen)."""

    def test_go_vorab_ohne_vorbedingung_nur_gruender(self):
        self.nein(self.mensch(planung.go_vorab_mensch, "sparring", self.p, "x"), "nur_gruender")
        self.nein(self.mensch(planung.go_vorab_mensch, "gruender", self.p, ""), "pflichtfeld_leer:grund")
        self.nein(self.mensch(planung.go_vorab_mensch, "gruender", "PL-99", "x"), "planung_unbekannt")
        with self.als(ARCHITEKT):
            self.nein(planung.go_vorab_mensch("gruender", self.p, "x"), "nur_mensch_im_eigenen_terminal")
        wartet = self.ok(self.go_anlegen(zweck="Go für die Seite von vorher"))["id"]  # vor dem Go vorab angelegt: Auch ihn darf der Stab danach prüfen
        daten = self.ok(self.go_vorab("Merkwort-Vorab-1: Seiten dieser Planung"))  # ohne Vermerk vorher (vorher: go_pruefung_fehlt)
        self.assertEqual((daten["go_vorab"], daten["offen"]), ("erteilt", [wartet]))
        self.assertIn("Der Stab prüft", daten["hinweis"])  # 0.14.0: vorher „Architekt“; der Stab prüft, der Takt weckt ihn
        self.assertIn("der Takt weckt ihn", daten["hinweis"])
        zeile = self.planung_von(self.story)
        self.assertEqual((zeile["go_vorab"], zeile["go_vorab_von"], zeile["go_vorab_pruefung"]), ("erteilt", "gruender", ""))
        self.nein(self.go_vorab(), "go_vorab_bereits")
        self.assertEqual(self.letzter("planung.go_vorab")["agent"], "mensch:gruender")
        self.assertNotIn("Merkwort-Vorab-1", json.dumps(self.kette(), ensure_ascii=False))
        with kern.lesen() as db:
            self.assertTrue(planung.go_vorab_gilt(db, self.p))
        self.assertEqual((self.zeile(wartet)["status"], self.gilt(wartet)), ("anfrage", (False, "go_fehlt")), "Das Go vorab gibt nichts frei")
        self.ok(self.vermerk(wartet))
        self.assertEqual(self.gilt(wartet), (True, ""))
        self.assertNotIn("go_pruefung_vermerken", {f.werkzeug["name"] for f in planung.WERKZEUGE}, "kein Vermerk je Planung mehr")

    def test_kein_go_beim_anlegen(self):
        """Vorher galt jeder go-Schritt der Planung beim Anlegen (status in_arbeit). Jetzt bleibt er eine Anfrage, und der Stab und Gruender erfahren es.
        0.14.0 (Rollenschnitt): Die Bitte geht an den Stab statt an den Architekten, mit Decke ask (der Takt weckt ihn aus dem Zustand, nicht über den Eingang)."""
        self.ok(self.go_vorab())
        daten = self.ok(self.go_anlegen())
        kennung = daten["id"]
        self.assertEqual((daten["status"], daten["go_vorab"], daten["hinweis"]), ("anfrage", {"planung": self.p, "pruefung": "stab"}, aussen.NACH_DEM_ANLEGEN_VORAB))
        self.assertNotIn("go", daten)
        zeile = self.zeile(kennung)
        self.assertEqual((zeile["status"], zeile["go_sha256"], zeile["go_von"], zeile["go_pruefung"]), ("anfrage", "", "", ""))
        self.assertEqual(self.gilt(kennung), (False, "go_fehlt"))
        self.assertEqual([(n["an"], n["decke"]) for n in self.nachrichten(kennung)], [(STAB, "ask"), ("gruender", "auto")])  # 0.14.0: vorher [ARCHITEKT, "gruender"]
        self.ablage()
        self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "go_fehlt")
        text = cli._aussen_text(self.ok(self.mensch(aussen.zeigen_mensch, kennung)))
        self.assertIn("wartet auf die Inhaltsprüfung des Stabs", text)  # 0.14.0: vorher „Prüfung des Architekten“ mit „--weg gruender“ (Gruender startete ihn)
        self.assertIn("der Takt weckt ihn dafür", text)
        self.assertNotIn("--weg gruender", text)

    def test_stab_beginnt_nach_pruefung(self):
        """0.14.0 (Rollenschnitt): vorher test_architekt_beginnt_nach_pruefung; der Stab vermerkt und beginnt, bedient_von, Vermerk und Nachweis tragen ihn."""
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        daten = self.ok(self.vermerk(kennung, notiz="Merkwort-Pruef-5: Belege und Personen geprüft"))
        zeile = self.zeile(kennung)
        self.assertEqual((daten["status"], daten["go_pruefung"], daten["go"]), ("in_arbeit", "GP-1", {"von": "go_vorab", "sha256": zeile["paket_sha256"], "planung": self.p}))
        self.assertEqual((zeile["status"], zeile["go_von"], zeile["go_sha256"], zeile["go_planung"], zeile["go_pruefung"], zeile["bedient_von"], zeile["mensch"]),
                         ("in_arbeit", "go_vorab", zeile["paket_sha256"], self.p, "GP-1", STAB, None))
        self.assertEqual(self.gilt(kennung), (True, ""))
        with kern.lesen() as db:
            vermerk = dict(db.execute("SELECT * FROM go_pruefungen WHERE id = 'GP-1'").fetchone())
        self.assertEqual((vermerk["planung"], vermerk["ergebnis"], vermerk["von"]), (self.p, "ok", STAB))
        nachweis = self.letzter("aussen.beginnen")
        self.assertEqual((nachweis["agent"], nachweis["daten"]["go_von"], nachweis["daten"]["go_pruefung"]), (STAB, "go_vorab", "GP-1"))
        self.assertNotIn("Merkwort-Pruef-5", json.dumps(self.kette(), ensure_ascii=False), "Notiz nur in der Tabelle")
        self.assertEqual([n["an"] for n in self.nachrichten(kennung)][-1], "gruender")
        with self.als(ARCHITEKT):  # abschließen, ablehnen, ablegen und widerrufen bleiben bei Gruender
            self.nein(aussen.aussenschritt_abschliessen(kennung, notiz="x"), "nicht_architekt_art")
            self.nein(aussen.aussenschritt_ablehnen(kennung, "x"), "nicht_architekt_art")
            self.nein(aussen.ablegen_mensch("gruender", kennung), "nur_mensch_im_eigenen_terminal")
        with self.als(STAB):  # 0.14.0: der Stab, vorher der Architekt, vermerkt an diesem Schritt nichts mehr; abschließen und ablegen kann er nicht
            self.nein(aussen.go_pruefung_vermerken(kennung, "ok", "noch einmal"), "status_falsch")
            self.nein(aussen.aussenschritt_abschliessen(kennung, notiz="x"), "nur_architekt")
            self.nein(aussen.ablegen_mensch("gruender", kennung), "nur_mensch_im_eigenen_terminal")
        ablage = self.ablage()
        self.ok(self.mensch(aussen.ablegen_mensch, "gruender", kennung))
        self.assertEqual(json.loads((ablage / kennung / "go.json").read_text(encoding="utf-8"))["go_von"], "go_vorab")
        gezeigt = self.ok(self.mensch(aussen.zeigen_mensch, kennung))
        self.assertEqual((gezeigt["go_pruefung_vermerk"]["id"], gezeigt["go_pruefung_vermerk"]["ergebnis"]), ("GP-1", "ok"))
        self.assertIn(f"Go-Prüfung GP-1 von {STAB} (ok", cli._aussen_text(gezeigt))  # 0.14.0: vorher „Prüfung des Architekten GP-1“, jetzt mit `von`

    def test_ohne_go_vorab_nie(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.nein(self.vermerk(kennung), "go_vorab_fehlt")
        for agent in (ARCHITEKT, "a1-po", "einheit-a-po", "qs-pruefer-1"):  # 0.14.0: vorher stabs-agent statt ARCHITEKT und nur_architekt
            self.nein(self.vermerk(kennung, agent=agent), "nur_stab")
        self.ok(self.go_vorab())
        self.nein(self.vermerk(kennung, ergebnis="vielleicht"), "ergebnis_ungueltig")
        self.nein(self.vermerk(kennung, notiz=" "), "pflichtfeld_leer:notiz")
        self.nein(self.vermerk("AS-99"), "aussenschritt_unbekannt")
        andere = self.ok(self.anlegen("a1-po", self.story, art="review", zweck="Review von außen", paket=self.go_paket()))["id"]
        self.nein(self.vermerk(andere), "art_falsch")
        with self.als(ARCHITEKT):
            self.nein(aussen.aussenschritt_beginnen(kennung), "nicht_architekt_art")  # der Architekt gibt kein Go
        with self.als(STAB):
            self.nein(aussen.aussenschritt_beginnen(kennung), "nur_architekt")  # der Weg des Stabs ist nur der Vermerk
        self.assertEqual((self.zeile(kennung)["status"], self.zeile(kennung)["go_pruefung"]), ("anfrage", ""))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM go_pruefungen").fetchone()[0], 0)

    def test_befund_bleibt_bei_gruender(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        daten = self.ok(self.vermerk(kennung, ergebnis="einwand", notiz="Merkwort-Befund-6: Seite 2 nennt den Gründer mit Namen"))
        self.assertEqual((daten["status"], daten["ergebnis"], daten["go_pruefung"]), ("anfrage", "einwand", "GP-1"))
        zeile = self.zeile(kennung)
        self.assertEqual((zeile["status"], zeile["go_sha256"], zeile["go_pruefung"], zeile["bedient_von"]), ("anfrage", "", "GP-1", ""))
        self.assertEqual(self.gilt(kennung), (False, "go_fehlt"))
        an_gruender = [n for n in self.nachrichten(kennung) if n["an"] == "gruender"][-1]
        self.assertEqual(an_gruender["von"], STAB)  # 0.14.0: vorher ARCHITEKT
        self.assertEqual(self.letzter("aussen.go_befund")["daten"]["go_pruefung"], "GP-1")
        self.assertNotIn("Merkwort-Befund-6", json.dumps(self.kette(), ensure_ascii=False))
        for ergebnis in ("ok", "einwand"):  # danach vermerkt er an diesem Schritt nichts mehr: „Bei einem Befund fragt er dich.“
            self.assertEqual(self.nein(self.vermerk(kennung, ergebnis=ergebnis), "go_pruefung_vorhanden")["daten"]["pruefung"], "GP-1")
        gezeigt = self.ok(self.mensch(aussen.zeigen_mensch, kennung))
        self.assertEqual(gezeigt["go_pruefung_vermerk"]["notiz"], "Merkwort-Befund-6: Seite 2 nennt den Gründer mit Namen")
        self.assertEqual(self.go(kennung)["go"]["von"], "gruender")  # Gruender entscheidet selbst
        self.assertEqual(self.gilt(kennung), (True, ""))

    def test_pruefsumme_beim_beginnen(self):
        self.ok(self.go_vorab())
        quelle = self.go_paket()
        kennung = self.ok(self.go_anlegen(paket=quelle))["id"]
        (self.home / quelle / "README.md").write_text("anderer Stand\n", encoding="utf-8")
        self.assertEqual(self.nein(self.vermerk(kennung), "paket_geaendert")["daten"]["teil"], "quelle")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM go_pruefungen").fetchone()[0], 0, "zurückgerollt, kein Vermerk")
        self.assertEqual((self.zeile(kennung)["status"], self.zeile(kennung)["go_pruefung"]), ("anfrage", ""))
        (self.home / quelle / "README.md").write_text("<h1>Seite</h1>\n", encoding="utf-8")
        self.ok(self.vermerk(kennung))
        self.assertEqual(self.zeile(kennung)["go_sha256"], self.zeile(kennung)["paket_sha256"])
        (self.home / quelle / "neu.html").write_text("dazu\n", encoding="utf-8")  # danach geändert: Ablegen verweigert
        self.ablage()
        self.assertEqual(self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "paket_geaendert")["daten"]["teil"], "quelle")

    def test_go_vorab_widerruf(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        wartet = self.ok(self.go_anlegen(zweck="Go für die Kontaktseite", agent="einheit-a-po", paket=self.paket(self.story, "kontakt")))["id"]
        self.ok(self.vermerk(kennung))
        self.nein(self.mensch(planung.go_vorab_widerrufen_mensch, "sparring", self.p), "nur_gruender")
        daten = self.ok(self.mensch(planung.go_vorab_widerrufen_mensch, "gruender", self.p, "Merkwort-Vorab-4"))
        self.assertEqual((daten["go_vorab"], daten["aussenschritte"]), ("widerrufen", [kennung]))
        self.assertNotIn("Merkwort-Vorab-4", json.dumps(self.kette(), ensure_ascii=False))
        self.assertEqual(self.gilt(kennung), (False, "go_widerrufen"))
        self.assertEqual(self.zeile(kennung)["go_widerruf_grund"], f"Go vorab {self.p} widerrufen: Merkwort-Vorab-4")
        self.ablage()
        self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "go_widerrufen")
        self.nein(self.vermerk(wartet), "go_vorab_fehlt")  # der wartende Schritt bleibt bei Gruender
        self.nein(self.mensch(planung.go_vorab_widerrufen_mensch, "gruender", self.p), "go_vorab_fehlt")
        self.ok(self.go_vorab())  # erneut gesetzt: Das widerrufene Go lebt nicht wieder auf, der wartende Schritt geht
        self.assertEqual(self.gilt(kennung), (False, "go_widerrufen"))
        self.ok(self.vermerk(wartet))
        self.assertEqual(self.gilt(wartet), (True, ""))
        with kern.transaktion() as db:  # Ein Vermerk von jemand anderem trägt kein Go vorab (go_gilt prüft den Stab; 0.14.0: vorher den Architekten, umgedreht)
            db.execute("UPDATE go_pruefungen SET von = ? WHERE id = ?", (ARCHITEKT, self.zeile(wartet)["go_pruefung"]))
        self.assertEqual(self.gilt(wartet), (False, "go_vorab_gilt_nicht"), "kein Bestand aus 0.13.0, also keine Übergangsregel für Vermerke des Architekten")

    def test_grenzen_des_go_vorab(self):
        """„Das Go vorab ändert nie Merge, Budget oder Ziele.“ Dann bittet der Schritt nur Gruender; der Stab (0.14.0) verweigert ausserhalb_go_vorab. Gefaltet (R4-8)."""
        self.ok(self.go_vorab())
        with self.als("stabs-agent"):
            budget = self.ok(freigabe.freigabe_anfragen("budget", "Topf betrieb für A", "Probe", "keines", "ablehnen", "Vorlage",
                                                        {"ebene": "einheit", "id": "A", "topf": "betrieb", "betrag": 10}))["id"]
        for zweck, erwartet, erwartung in (("Go nach dem Merge der Seite", "Ja oder Nein", {"feld": "zweck", "wort": "merge"}),
                                           ("Go für die Preisseite", "Ziel\u00adbudget passt", {"feld": "erwartet", "wort": "budget"}),
                                           (f"Go für die Seite zu {budget}", "Ja oder Nein", {"freigabe": budget, "freigabe_art": "budget"})):
            with self.subTest(zweck=zweck):
                antwort = self.ok(self.go_anlegen(zweck=zweck, erwartet=erwartet))
                self.assertEqual((antwort["status"], antwort["go_vorab"]), ("anfrage", {"planung": self.p, "grund": "ausserhalb_go_vorab", **erwartung}))
                self.assertEqual([n["an"] for n in self.nachrichten(antwort["id"])], [], "keine Bitte an den Stab")
                daten = self.nein(self.vermerk(antwort["id"]), "ausserhalb_go_vorab")["daten"]
                self.assertEqual({k: daten[k] for k in erwartung}, erwartung)
                self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", antwort["id"], "Probe"))

    def test_abgeschlossene_planung(self):
        """In einer abgeschlossenen oder verworfenen Planung beginnt der Stab keinen go-Schritt, und Gruender setzt kein Go vorab. Ein schon gegebenes Go
        gilt weiter (die Planung kann nach dem Go enden, b2-4); widerrufen geht."""
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.ok(self.vermerk(kennung))
        neu = self.ok(self.go_anlegen(zweck="Go nach der Planung", paket=self.paket(self.story, "spaet")))["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'abgeschlossen' WHERE id = ?", (self.p,))
        self.assertEqual(self.gilt(kennung), (True, ""))
        self.nein(self.vermerk(neu), "go_vorab_fehlt")
        self.ok(self.mensch(planung.go_vorab_widerrufen_mensch, "gruender", self.p))
        self.nein(self.go_vorab(), "status_falsch")
        self.assertEqual(self.gilt(kennung), (False, "go_widerrufen"))


class Texte(GoTest):
    def test_x6_enthaelt_beide_wege(self):
        """X6 bleibt unumstößlich und nennt genau die zwei Wege (Richtung Gruender 14.11.). Ohne PyYAML als Text gelesen; der Wert steht in Anführungszeichen.
        Prüfung zu 0.13.0: Der zweite Weg ist das Go vorab mit der Prüfung genau dieses Pakets; der Code prüft es für go-Schritte. 0.14.0 (Rollenschnitt): Prüfer
        ist der Stab, nie an einem selbst angelegten Schritt, Wortlaut von Gruender. Er enthält „; “; darum trennt `profile._unumstoesslich` die Regeln jetzt mit
        `profile.UNUMSTOESSLICH_TRENNER`, und keine Regel darf diesen enthalten (vorher: X6 ohne „; “)."""
        import profile
        text = (REPO / "model" / "policies" / "unumstoesslich.yaml").read_text(encoding="utf-8")
        block = re.search(r"- id: X6\n(.*?)\n  - id: X7", text, re.DOTALL).group(1)
        regel = re.search(r'^    regel: "(.*)"$', block, re.MULTILINE).group(1)
        self.assertTrue(regel.startswith("Keine Veröffentlichung auf einer Webseite ohne Freigabe"))
        for teil in ("Außenschritt der Art go", "Prüfsumme", "Go vorab", "der Stab hat genau dieses Paket inhaltlich geprüft", "nur", "genau dieses Paket", "Befund",
                     "nie einen Schritt, den er selbst angelegt hat; bei einem Befund entscheidet Gruender"):
            self.assertIn(teil, regel)
        self.assertNotIn("Architekt", regel)
        for andere in re.findall(r'^    regel: "?(.*?)"?$', text, re.MULTILINE):
            self.assertNotIn(profile.UNUMSTOESSLICH_TRENNER, andere)
        self.assertIn("status: gilt", block)
        kommentar = text[:text.index("  - id: X6")].rsplit("  - id: X5", 1)[1]
        self.assertIn("für go-Schritte", kommentar)

    def test_profile_nennen_den_weg(self):
        import profile
        fuehrung = " ".join(profile.PROFILE["fuehrung"]["regeln"])
        self.assertIn("art go", fuehrung)
        self.assertIn("paket", fuehrung)
        stab, architekt = " ".join(profile.PROFILE["stab"]["regeln"]), " ".join(profile.PROFILE["architekt"]["regeln"])  # 0.14.0: vorher beim Architekten
        for teil in ("go_pruefung_vermerken", "go_selbst_angelegt", "go_nicht_aus_organisation"):
            self.assertIn(teil, stab)
        self.assertNotIn("go_pruefung_vermerken", architekt)
        self.assertIn("Ansprechpartner der Einheit O, beim Produkt organisation auch inhaltlich", architekt)
        self.assertIn("go_pruefung_vermerken", {f.werkzeug["name"] for f in aussen.WERKZEUGE})  # Prüfung zu 0.13.0: je go-Schritt, nicht mehr je Planung


class Cli(GoTest):
    def befehl(self, *argumente):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(list(argumente))
        return code, ausgabe.getvalue()

    def test_wege_ueber_die_cli(self):
        kennung = self.ok(self.go_anlegen())["id"]
        code, text = self.befehl("aussen", "zeigen", kennung)
        self.assertEqual(code, 0)
        self.assertIn("Go: noch keins", text)
        self.assertIn("dein Go", text)
        self.assertEqual(self.befehl("aussen", "beginnen", kennung, "--mensch", "gruender")[0], 0)
        self.assertEqual(self.befehl("aussen", "ablegen", kennung, "--mensch", "gruender")[1].splitlines()[0], "REFUSED ablage_fehlt")
        ablage = self.ablage()
        code, text = self.befehl("aussen", "ablegen", kennung, "--mensch", "gruender")
        self.assertEqual((code, text.splitlines()[0]), (0, "DECIDED GA-1"))
        code, text = self.befehl("aussen", "zeigen", kennung)
        self.assertIn("gilt", text)
        self.assertIn(f"ablage_go/{kennung}/", text)
        self.assertNotIn(str(ablage), text)
        self.assertEqual(self.befehl("aussen", "widerrufen", kennung, "--grund", "zurück", "--mensch", "gruender")[0], 0)
        self.assertIn("gilt nicht (go_widerrufen)", self.befehl("aussen", "zeigen", kennung)[1])
        self.assertEqual(self.befehl("planung", "go-vorab", self.p, "--mensch", "gruender")[1].splitlines()[0], "REFUSED pflichtfeld_leer:grund")
        self.assertEqual(self.befehl("planung", "go-vorab", self.p, "--grund", "Seiten vorab", "--mensch", "gruender")[0], 0)  # Prüfung zu 0.13.0: ohne Vermerk
        self.assertEqual(self.befehl("planung", "go-vorab-widerrufen", self.p, "--mensch", "gruender")[0], 0)


class Guard(GuardTest):
    def test_go_wege_bleiben_fuer_agenten_gesperrt(self):
        """Regressionstest, keine Änderung am Guard: `./firma aussen` und `./firma planung` sind Wege für Menschen, auch für den Architekten."""
        for kennung in ("stabs-agent", "einheit-a-po", ARCHITEKT):
            with self.als(kennung):
                self.alle_gesperrt(["./firma aussen ablegen AS-1 --mensch gruender", "./firma aussen widerrufen AS-1 --grund x --mensch gruender",
                                    "./firma planung go-vorab PL-1 --grund x --mensch gruender", "./firma planung go-vorab-widerrufen PL-1 --mensch gruender",
                                    "python3 -m cli aussen ablegen AS-1"], "firma_nur_mensch")
