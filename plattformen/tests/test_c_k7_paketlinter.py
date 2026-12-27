"""S-601, S-602 (Z-40 k7; ON-k11 Teil 1, R-23, R-6, G-62): Paket-Linter, Zustandsautomat des Antrags zu unumstoesslich.yaml und Prüfurteil als Code.
S-603 (k1, R-34, MP-c-R34, NZ-1): Negativtest `test_roter_linter_verweigert` und der Weg des Architekten hinter seinem Schalter (ArchitektSchalter).
Alle Listen sind Fixtures; das Produkt organisation liefert keine Inhalte."""
import ast
import contextlib
import contextvars
import io
import json
import os
import subprocess
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest
from test_aussen import GIT_ICH
from test_go import ARCHITEKT, GoTest
from test_handlung_weg import architekt

import aussen
import cli
import handlung_weg
import kern
import paketlinter

try:
    import yaml
except ImportError:
    yaml = None

ZWECK = "Go für die Startseite"
URL = "https://example.invalid/start"
LISTE = {"version": 1, "anleitung": {"datei": "anleitung.txt", "datei_marke": "Datei:", "url_marke": "Ziel:"}, "marken": ["preis"],
         "fakten": {"datei": "fakten.csv", "spalte_marke": "marke", "spalte_ersetzung": "ersetzung", "marke_anfang": "[[", "marke_ende": "]]"},
         "url_je_zweck": {ZWECK: [URL]}, "inhaltsgrenzen": ["streng geheim"], "namen": ["Testname Muster"], "web_grenzen": ["<iframe"],
         "svg_formen": "formen.json", "binaer_endungen": [".png"]}
FORMEN = {"elemente": ["svg", "path"]}
SVG = '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>'
GRUEN = {"anleitung.txt": f"Datei: seite.html\nDatei: bild.svg\nZiel: {URL}\n", "seite.html": f"<h1>Seite</h1><p>[[preis]]</p>{SVG}",
         "fakten.csv": "marke,ersetzung\npreis,12\n", "bild.svg": SVG}
LISTEN = {"liste": LISTE, "formen": FORMEN, "sha256": "a" * 64, "grund": ""}
KNOTEN = [f"plattformen/tests/test_rollen.py::Rollen::test_rolle[1.5-{rolle}]" for rolle in ("architekt", "stab")]


def paket(**aendern):
    """Das grüne Paket mit Änderungen (None entfernt); `__` im Namen steht für den Punkt."""
    dateien = {**GRUEN, **{n.replace("__", "."): t for n, t in aendern.items()}}
    return sorted((n, t if isinstance(t, bytes) else t.encode("utf-8")) for n, t in dateien.items() if t is not None)


class Regeln(FirmaTest):
    def regeln(self, zweck=ZWECK, listen=LISTEN, **aendern):
        ergebnis = paketlinter.pruefen(paket(**aendern), zweck, listen)
        self.assertEqual(ergebnis["gruen"], not ergebnis["einwaende"])
        self.assertTrue(all(set(e) == {"regel", "schwere", "datei", "grund"} and e["schwere"] == "hoch" for e in ergebnis["einwaende"]))
        return paketlinter.regel_ids(ergebnis)

    def gruende(self, listen=LISTEN, **aendern):
        return {(e["regel"], e["grund"]) for e in paketlinter.pruefen(paket(**aendern), ZWECK, listen)["einwaende"]}

    def test_gruenes_paket(self):
        self.assertTrue(paketlinter.liste_gueltig(LISTE))
        self.assertTrue(paketlinter.formen_gueltig(FORMEN))
        self.assertEqual(self.regeln(), [])
        self.assertEqual(self.regeln(foto__png=b"\x89PNG\x00\xff"), [])

    def test_pk1_dateien_der_anleitung(self):
        self.assertEqual(self.gruende(anleitung__txt=f"Datei: fehlt.html\nZiel: {URL}\n"), {("PK-1", "datei_fehlt")})
        self.assertEqual(self.gruende(anleitung__txt=f"Ziel: {URL}\n"), {("PK-1", "anleitung_ohne_datei")})
        self.assertIn(("PK-1", "anleitung_fehlt"), self.gruende(anleitung__txt=None))

    def test_pk2_marken_fakten_ersetzung(self):
        for grund, aendern in (("fakten_fehlt", {"fakten__csv": None}), ("ersetzung_fehlt", {"fakten__csv": "marke,ersetzung\npreis,\n"}),
                               ("marke_unbekannt", {"fakten__csv": "marke,ersetzung\npreis,1\nneu,2\n"}),
                               ("marke_doppelt", {"fakten__csv": "marke,ersetzung\npreis,1\npreis,2\n"}),
                               ("fakten_ungueltig", {"fakten__csv": "falsch,ersetzung\npreis,1\n"}),
                               ("marke_ohne_ersetzung", {"seite__html": "[[preis]] [[fremd]]"}),
                               ("marke_unvollstaendig", {"seite__html": "[[preis]] [[offen"}),
                               ("marke_ungenutzt", {"seite__html": "ohne"})):
            with self.subTest(grund=grund):
                self.assertIn(("PK-2", grund), self.gruende(**aendern))

    def test_pk3_ziel_url_zum_zweck(self):
        self.assertEqual(self.regeln(zweck="anderer Zweck"), ["PK-3"])
        self.assertEqual(self.gruende(anleitung__txt=f"Datei: seite.html\nZiel: {URL}\nZiel: {URL}/x\n"), {("PK-3", "url_passt_nicht")})
        self.assertEqual(self.gruende(anleitung__txt="Datei: seite.html\n"), {("PK-3", "url_fehlt")})

    def test_pk4_inhaltsgrenzen_und_namen(self):
        seite = "<p>[[preis]]</p>"
        for text in ("Streng  Geheim", "streng&nbsp;geheim", "streng ge<b>heim</b>", "streng ge​heim"):
            with self.subTest(text=ascii(text)):
                self.assertEqual(self.gruende(seite__html=seite + text), {("PK-4", "inhaltsgrenze")})
        self.assertEqual(self.gruende(seite__html=seite + "testname muster"), {("PK-4", "name_gefunden")})
        self.assertEqual(self.gruende(foto__jpg=b"\xff\x00"), {("PK-4", "nicht_lesbar")})
        text = json.dumps(paketlinter.pruefen(paket(seite__html=seite + "testname muster"), ZWECK, LISTEN))
        self.assertNotIn("muster", text.casefold(), "nie Fundtext")

    def test_pk4_elementgrenzen(self):
        for text in ("Testname<br>Muster", "<p>Testname</p><p>Muster</p>", "<td>Testname</td>\n<td>Muster</td>", "Test<b>name</b><br/>Muster",
                     "Testname<!-- x -->Muster", "Test<b>name</b> Muster"):
            with self.subTest(text=text):
                self.assertEqual(self.gruende(seite__html="<p>[[preis]]</p>" + text), {("PK-4", "name_gefunden")})
                self.assertIn(("PK-4", "name_gefunden"), self.gruende(seite__xhtml=f"<html>{text.replace('<br>', '<br/>')}</html>"))
                self.assertIn(("PK-4", "name_gefunden"), self.gruende(text__md=text))
        self.assertIn(("PK-4", "name_gefunden"), self.gruende(bild__svg='<svg xmlns="http://www.w3.org/2000/svg"><path>Testname</path><path>Muster</path></svg>'))
        self.assertEqual(self.gruende(seite__html="<p>[[preis]]</p>Testname, Muster und Testnamemuster"), set(), "ohne Grenze kein Leerraum")

    def test_pk4_xml_nicht_auswertbar(self):
        for text in ("<a>", '<!DOCTYPE a [<!ENTITY n "Muster">]><a>Testname &n;</a>'):
            for name in ("daten__xml", "seite__xhtml"):
                with self.subTest(text=text, name=name):
                    self.assertEqual(self.gruende(**{name: text}), {("PK-4", "nicht_auswertbar"), ("PK-5", "nicht_auswertbar")})
        self.assertEqual(self.gruende(daten__xml="<a>gut</a>"), set())

    def test_pk4_pk5_pk6_nach_der_ersetzung(self):
        def faelle(wert, seite):
            return self.gruende(fakten__csv=f"marke,ersetzung\npreis,{wert}\n", seite__html=seite)
        self.assertEqual(faelle("Muster", "Testname [[preis]]"), {("PK-4", "name_gefunden")})
        self.assertEqual(faelle(" Muster", "Testname[[preis]]"), {("PK-4", "name_gefunden")})
        self.assertEqual(faelle("geheim", "streng <b>[[preis]]</b>"), {("PK-4", "inhaltsgrenze")})
        self.assertEqual(faelle("iframe", "<[[preis]] src='x'>"), {("PK-5", "web_grenze")})
        self.assertEqual(faelle("circle", "<svg><[[preis]]/></svg>"), {("PK-6", "form_nicht_erlaubt")})
        self.assertIn(("PK-6", "svg_nicht_auswertbar"), faelle("svg", "<[[preis]]><circle/>"))
        self.assertEqual(faelle("12", "Testname [[preis]]"), set())
        text = json.dumps(paketlinter.pruefen(paket(fakten__csv="marke,ersetzung\npreis,Muster\n", seite__html="Testname [[preis]]"), ZWECK, LISTEN))
        self.assertNotIn("muster", text.casefold(), "nie Fundtext")

    def test_pk2_ersetzung_ergibt_keine_marke(self):
        self.assertIn(("PK-2", "ersetzung_mit_marke"), self.gruende(fakten__csv="marke,ersetzung\npreis,[[x]]\n"))
        self.assertIn(("PK-2", "marke_unvollstaendig"), self.gruende(fakten__csv="marke,ersetzung\npreis,[\n", seite__html="[[preis]][offen"))

    def test_pk2_gepflegte_marke_ohne_faktenzeile_ist_kein_einwand(self):
        self.assertEqual(self.gruende(listen={**LISTEN, "liste": {**LISTE, "marken": ["preis", "andere"]}}), set())

    def test_ohne_web_inhalt_bleibt_jede_regel_in_kraft(self):
        """Offen ist, wie eine nicht zutreffende Regel ausgewiesen wird; bis dahin gibt es keine Ausnahme."""
        listen = {**LISTEN, "liste": {**LISTE, "marken": []}}
        self.assertEqual(self.gruende(listen=listen, anleitung__txt=f"Datei: bericht.txt\nZiel: {URL}\n", bericht__txt="Text", seite__html=None, bild__svg=None,
                                      fakten__csv=None), {("PK-2", "fakten_fehlt")})

    def test_pk4_text_mit_binaerer_endung_wird_gelesen(self):
        self.assertEqual(self.gruende(foto__png="testname muster"), {("PK-4", "name_gefunden")})

    def test_pk5_grenzen_des_werkzeugs(self):
        self.assertEqual(self.gruende(seite__html="[[preis]]<iframe src='x'></iframe>"), {("PK-5", "web_grenze")})

    def test_pk6_svg_formen(self):
        for text in ("<svg><circle/></svg>",):
            self.assertEqual(self.gruende(bild__svg=text), {("PK-6", "form_nicht_erlaubt")})
            self.assertEqual(self.gruende(seite__html="[[preis]]" + text), {("PK-6", "form_nicht_erlaubt")})
        for text in ("<!DOCTYPE svg><svg/>", '<!DOCTYPE svg [<!ENTITY a "b">]><svg>&a;</svg>', "<svg>", "kein XML", b"\xff\xfe<svg/>", ""):
            with self.subTest(text=text):
                self.assertIn(("PK-6", "svg_nicht_auswertbar"), self.gruende(bild__svg=text))
        for text in ("<svg><path/>", "<script>'<svg/>'</script>", "<img src='data:image/svg+xml;base64,AA'>"):
            with self.subTest(text=text):
                self.assertIn(("PK-6", "svg_nicht_auswertbar"), self.gruende(seite__html="[[preis]]" + text))
        self.assertIn(("PK-6", "svg_nicht_auswertbar"), self.gruende(stil__css="<svg/>"))
        praefix = '<x:svg xmlns:x="http://www.w3.org/2000/svg"><x:script/></x:svg>'
        for name in ("daten__xml", "seite__xhtml", "text__txt"):
            self.assertEqual(self.gruende(**{name: praefix}), {("PK-6", "svg_nicht_auswertbar")}, name)
        self.assertEqual(self.gruende(seite__html="[[preis]]" + praefix), {("PK-6", "svg_nicht_auswertbar")})
        self.assertEqual(self.gruende(daten__xml='<g xmlns="http://www.w3.org/2000/svg"/>'), {("PK-6", "svg_nicht_auswertbar")})

    def test_liste_fehlt_ist_jede_regel_rot(self):
        for grund in ("liste_fehlt", "liste_ungueltig"):
            self.assertEqual(self.regeln(listen={"liste": None, "formen": None, "sha256": "", "grund": grund}), sorted(paketlinter.REGELN))
        self.assertEqual(paketlinter.regel_ids(paketlinter.pruefen([], ZWECK, LISTEN)), sorted(paketlinter.REGELN))

    def test_negativ_liste_ohne_feld_leer_oder_fremd(self):
        for feld in LISTE:
            self.assertFalse(paketlinter.liste_gueltig({k: v for k, v in LISTE.items() if k != feld}), feld)
        for aendern in ({"fremd": 1}, {"version": 2}, {"version": True}, {"namen": []}, {"namen": ["​"]}, {"inhaltsgrenzen": "x"}, {"web_grenzen": []},
                        {"url_je_zweck": {}}, {"svg_formen": "../formen.json"}, {"binaer_endungen": [".svg"]}, {"binaer_endungen": [".html"]}):
            self.assertFalse(paketlinter.liste_gueltig({**LISTE, **aendern}), aendern)
        self.assertFalse(paketlinter.formen_gueltig({"elemente": []}))


class LinterHelfer(GoTest):
    """Nur Hilfen, kein Test. Der Schalter ist der ausgelieferte, bis ein Test `schalter` ruft."""

    go_fuellen = False  # R-6 ohne die Füllung aus hilfe

    def schalter(self, linter="", go_regeln=""):
        pfad = self.home / "schalter.json"
        pfad.write_text(json.dumps({"version": 1, "gilt_ab": {"linter": linter, "go_regeln": go_regeln}}), encoding="utf-8")
        patcher = mock.patch.object(paketlinter, "SCHALTER_DATEI", pfad)
        patcher.start()
        self.addCleanup(patcher.stop)

    def git(self, *teile):
        umgebung = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
        fertig = subprocess.run(["git", "-C", str(self.home / "produkte" / "web"), *teile], capture_output=True, env=umgebung, stdin=subprocess.DEVNULL)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)

    def hauptzweig(self, liste=LISTE, formen=FORMEN):
        repo = self.home / "produkte" / "web"
        neu = not repo.exists()
        repo.mkdir(parents=True, exist_ok=True)
        (repo / "paketregeln.json").write_text(json.dumps(liste), encoding="utf-8")
        (repo / "formen.json").write_text(json.dumps(formen), encoding="utf-8")
        if neu:
            self.git("init", "--quiet", "-b", "main")
        self.git("add", "-A")
        self.git(*GIT_ICH, "commit", "--quiet", "-m", "Listen")

    def web_paket(self, name="seite", **aendern):
        ordner = self.home / "werkstatt" / self.story / "web" / name
        ordner.mkdir(parents=True, exist_ok=True)
        for datei, daten in paket(**aendern):
            (ordner / datei).write_bytes(daten)
        return f"werkstatt/{self.story}/web/{name}"

    def seit(self, minuten=-60):
        return (kern.jetzt() + timedelta(minutes=minuten)).isoformat(timespec="seconds")


class LinterGo(LinterHelfer):
    def test_t73_go_mit_rotem_paketlinter_verweigert(self):
        self.hauptzweig()
        self.schalter(linter=self.seit())
        rot = self.web_paket("rot", seite__html="[[preis]] testname muster")
        for agent in ("a1-po", "einheit-a-po", "stabs-agent"):
            daten = self.nein(self.go_anlegen(agent=agent, paket=rot, zweck=ZWECK), "go_paket_nicht_gruen")["daten"]
            self.assertEqual((daten["linter_version"], daten["regel_ids"]), (paketlinter.VERSION, ["PK-4"]))
        self.nichts_abgelegt()
        kennung = self.ok(self.go_anlegen(paket=self.web_paket(), zweck=ZWECK))["id"]
        nachweis = self.letzter("aussen.aussenschritt_anlegen")["daten"]
        self.assertEqual((nachweis["id"], nachweis["paketlinter"]["version"], nachweis["paketlinter"]["gruen"]), (kennung, paketlinter.VERSION, True))
        self.assertRegex(nachweis["paketlinter"]["liste_sha256"], r"^[0-9a-f]{64}$")

    def test_ohne_listen_rot_und_nur_aus_dem_hauptzweig(self):
        self.schalter(linter=self.seit())
        quelle = self.web_paket()
        (self.home / quelle / "paketregeln.json").write_text(json.dumps(LISTE), encoding="utf-8")
        daten = self.nein(self.go_anlegen(paket=quelle, zweck=ZWECK), "go_paket_nicht_gruen")["daten"]
        self.assertEqual((daten["regel_ids"], {e["grund"] for e in daten["einwaende"]}), (sorted(paketlinter.REGELN), {"liste_fehlt"}))
        self.hauptzweig(liste={**LISTE, "namen": []})
        # Im Arbeitsbaum des Produkts steht eine gültige Liste, committet ist eine ungültige: Es zählt der Commit.
        (self.home / "produkte" / "web" / "paketregeln.json").write_text(json.dumps(LISTE), encoding="utf-8")
        self.assertEqual(paketlinter.listen_lesen("web")["grund"], "liste_ungueltig")
        self.hauptzweig()
        self.assertEqual(paketlinter.listen_lesen("web")["grund"], "")
        self.assertEqual(paketlinter.listen_lesen("gibtesnicht")["grund"], "liste_fehlt")

    def test_vermerk_ok_verweigert_einwand_bleibt_moeglich(self):
        self.hauptzweig()
        self.schalter(linter=self.seit())
        kennung = self.ok(self.go_anlegen(paket=self.web_paket(), zweck=ZWECK))["id"]
        self.ok(self.go_vorab())
        self.hauptzweig(formen={"elemente": ["svg"]})  # die Liste ändert sich: neu gerechnet
        self.nein(self.vermerk(kennung), "go_paket_nicht_gruen")
        self.assertEqual(self.zeile(kennung)["status"], "anfrage")
        self.ok(self.vermerk(kennung, "einwand", "Form nicht erlaubt"))

    def test_vermerk_ok_bei_gruen(self):
        self.hauptzweig()
        self.schalter(linter=self.seit())
        kennung = self.ok(self.go_anlegen(paket=self.web_paket(), zweck=ZWECK))["id"]
        self.ok(self.go_vorab())
        self.ok(self.vermerk(kennung))

    def test_gruenders_go_bleibt_frei_und_offene_schritte_bleiben(self):
        self.schalter(linter=self.seit(60))
        kennung = self.ok(self.go_anlegen())["id"]  # vor dem Stichtag, ohne Listen
        self.ok(self.go_vorab())
        self.ok(self.vermerk(kennung))
        zweiter = self.ok(self.go_anlegen(zweck="Go zwei", paket=self.paket(self.story, "zwei", "anders\n")))["id"]
        self.schalter(linter=self.seit())
        self.nein(self.vermerk(zweiter), "go_paket_nicht_gruen")
        self.go(zweiter)  # X6: Gruenders Go hängt nicht am Linter

    def test_auslieferungsstand_r6_an_linter_aus(self):
        self.assertFalse(paketlinter.gilt("linter", kern.jetzt_iso()))
        self.assertTrue(paketlinter.gilt("go_regeln", kern.jetzt_iso()))
        quelle = self.go_paket()
        self.nein(self.go_anlegen(paket=quelle, zweck="A"), "ablage_fehlt")
        self.nichts_abgelegt()
        self.ablage()
        erster = self.ok(self.go_anlegen(paket=quelle, zweck="A"))["id"]  # Linter aus: ohne Listen
        self.assertEqual(self.nein(self.go_anlegen(paket=quelle, zweck="B"), "duplikat")["daten"]["aussenschritt"], erster)

    def test_schalter_fail_closed(self):
        self.schalter(linter="an")
        self.nein(self.go_anlegen(), "paketlinter_ungueltig")
        (self.home / "schalter.json").write_text('{"gilt_ab": {"linter": ""}}', encoding="utf-8")
        self.nein(self.go_anlegen(), "paketlinter_ungueltig")
        (self.home / "schalter.json").unlink()
        self.nein(self.go_anlegen(), "paketlinter_ungueltig")
        self.ok(self.anlegen("a1-po", self.story))  # andere Arten berührt der Schalter nicht

    def test_stichtag(self):
        self.schalter(linter="2026-12-01T00:00:00+00:00")
        self.assertTrue(paketlinter.gilt("linter", "2026-12-01T00:00:00+00:00"))
        self.assertFalse(paketlinter.gilt("linter", "2026-11-30T23:59:59+00:00"))

    def test_r6_ablage_schon_beim_anlegen(self):
        self.schalter(go_regeln=self.seit())
        for wert, grund in ((None, "ablage_fehlt"), ("relativ", "ablage_ungueltig"), (str(self.home), "ablage_in_der_firma")):
            kern.konfiguration_setzen(**{aussen.ABLAGE_SCHLUESSEL: wert})
            self.nein(self.go_anlegen(), grund)
        self.nichts_abgelegt()
        self.ablage()
        self.ok(self.go_anlegen())

    def test_r6_duplikat_ueber_paketsumme(self):
        self.ablage()
        self.schalter(go_regeln=self.seit())
        quelle = self.go_paket()
        erster = self.ok(self.go_anlegen(paket=quelle, zweck="A"))["id"]

        def doppelt(zweck, agent="einheit-a-po"):
            daten = self.nein(self.go_anlegen(agent=agent, paket=quelle, zweck=zweck), "duplikat")["daten"]
            self.assertEqual((daten["aussenschritt"], daten["anlass"]), (erster, "paket_sha256"))

        doppelt("B")
        self.go(erster)
        doppelt("C")
        self.ok(self.mensch(aussen.ablegen_mensch, "gruender", erster))
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", erster, notiz="übertragen"))
        self.assertTrue(self.gilt(erster)[0])
        doppelt("D")  # auch gegen ein abgeschlossenes, gültiges Go
        self.ok(self.go_anlegen(paket=self.paket(self.story, "anders", "andere Summe\n"), zweck="E"))
        self.ok(self.mensch(aussen.widerrufen_mensch, "gruender", erster, "Neuer Stand"))
        self.ok(self.go_anlegen(paket=quelle, zweck="F"))  # Fälle AS-244/245: nach Widerruf erlaubt

    def test_r6_abgelehnter_schritt_sperrt_nicht(self):
        self.ablage()
        self.schalter(go_regeln=self.seit())
        quelle = self.go_paket()
        erster = self.ok(self.go_anlegen(paket=quelle, zweck="A"))["id"]
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", erster, "Nicht gebraucht"))
        self.ok(self.go_anlegen(paket=quelle, zweck="B"))

    def test_ausgeschaltet_bleibt_der_bestand(self):
        self.schalter()
        quelle = self.go_paket()
        self.ok(self.go_anlegen(paket=quelle, zweck="A"))
        self.ok(self.go_anlegen(paket=quelle, zweck="B"))
        self.assertNotIn("paketlinter", self.letzter("aussen.aussenschritt_anlegen")["daten"])


class AutomatHelfer:
    INHALT = "regeln: Fixture\n"

    def automat_bereiten(self):
        self.daten = {**paketlinter.zustaende_laden(), "vorlage_sha256": paketlinter._sha(self.INHALT.encode("utf-8")), "rollentests": KNOTEN}
        datei = self.home / "zustaende.json"
        datei.write_text(json.dumps(self.daten), encoding="utf-8")
        patcher = mock.patch.object(paketlinter, "ZUSTAENDE_DATEI", datei)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.antrag = self.schreiben()

    def datei_aendern(self, **werte):
        (self.home / "zustaende.json").write_text(json.dumps({**self.daten, **werte}), encoding="utf-8")

    def schreiben(self, name="antrag.json", **werte):
        pfad = self.home / name
        pfad.write_text(json.dumps({"ziel": self.daten["ziel"], "inhalt": self.INHALT, **werte}), encoding="utf-8")
        return pfad

    def gehen(self, nach, pfad=None, junit=b""):
        with kern.transaktion() as db:
            return paketlinter.uebergang(db, pfad or self.antrag, nach, junit)

    def verweigert(self, grund, nach, pfad=None, junit=b""):
        with self.assertRaises(kern.Verweigert) as m:
            self.gehen(nach, pfad, junit)
        self.assertEqual(m.exception.grund, grund)
        return m.exception.daten

    def zustand(self, pfad=None):
        return paketlinter.zustand(paketlinter._sha((pfad or self.antrag).read_bytes()))

    def junit(self, faelle):
        klasse = "plattformen.tests.test_rollen.Rollen"  # wie pytest --junitxml
        innen = "".join(f'<testcase classname="{klasse}" name="{k.split("::")[-1]}">{kind}</testcase>' for k, kind in faelle)
        return f"<testsuites><testsuite>{innen}</testsuite></testsuites>".encode("utf-8")


class Automat(AutomatHelfer, FirmaTest):
    def setUp(self):
        super().setUp()
        self.automat_bereiten()

    def test_zustand_antrag_gestellt(self):
        self.assertIsNone(self.zustand())
        self.verweigert("antrag_datei_fehlt", "antrag_gestellt", self.home / "fehlt.json")
        self.verweigert("uebergang_nicht_erlaubt", "maschinenpruefung_gruen")
        self.verweigert("uebergang_nicht_erlaubt", "rollentests_gruen")
        self.gehen("antrag_gestellt")
        self.assertEqual(self.zustand(), "antrag_gestellt")
        self.verweigert("uebergang_nicht_erlaubt", "antrag_gestellt")
        zeile = self.letzter("paketlinter.zustand")["daten"]
        self.assertEqual((zeile["von"], zeile["nach"], zeile["linter_version"], zeile["regel_ids"]),
                         (None, "antrag_gestellt", paketlinter.VERSION, sorted(paketlinter.REGELN_ANTRAG)))
        self.assertNotIn("Fixture", json.dumps(self.kette(), ensure_ascii=False))

    def test_zustand_maschinenpruefung_gruen(self):
        self.gehen("antrag_gestellt")
        self.gehen("maschinenpruefung_gruen")
        self.assertEqual(self.zustand(), "maschinenpruefung_gruen")
        self.assertIsNone(self.zustand(self.schreiben("anderer.json", inhalt="anders")), "andere Prüfsumme, neuer Antrag")

    def test_maschinenpruefung_rot_je_regel(self):
        for regel, werte in (("AN-1", {"ziel": "model/policies/invarianten.yaml"}), ("AN-2", {"fremd": 1}), ("AN-2", {"inhalt": ""}), ("AN-3", {"inhalt": "anders"})):
            with self.subTest(regel=regel, werte=werte):
                pfad = self.schreiben("rot.json", **werte)
                self.gehen("antrag_gestellt", pfad)
                self.assertEqual(self.verweigert("paketlinter_rot", "maschinenpruefung_gruen", pfad)["regel_ids"], [regel])
                self.assertEqual(self.zustand(pfad), "antrag_gestellt")
        kaputt = self.home / "kaputt.json"
        kaputt.write_bytes(b'{"ziel": "a", "ziel": "b", "inhalt": "c"}')
        self.assertEqual([e["regel"] for e in paketlinter.antrag_pruefen(kaputt.read_bytes())], ["AN-2"])

    def test_ohne_vorlage_bleibt_jeder_antrag_rot(self):
        self.datei_aendern(vorlage_sha256="")
        self.gehen("antrag_gestellt")
        self.assertEqual(self.verweigert("paketlinter_rot", "maschinenpruefung_gruen")["regel_ids"], ["AN-3"])

    def test_roter_linter_verweigert(self):
        """S-603 (k1, R-34, MP-c-R34, NZ-1): Ein roter Linter verweigert den Antrag zu unumstoesslich.yaml. Je roter Antrag (falsches Ziel, unlesbar,
        abweichender Inhalt, leere Vorlage) verweigert `maschinenpruefung_gruen` mit `paketlinter_rot` und der Regel; der Zustand bleibt, und es entsteht keine
        weitere Kettenzeile `paketlinter.zustand`. Die Summen rechnet der Test wie `automat_bereiten`, keine steht fest."""
        def zeilen():
            return len([e for e in self.kette() if e["art"] == "paketlinter.zustand"])

        self.gehen("antrag_gestellt")
        self.assertEqual(self.zustand(), "antrag_gestellt")
        unlesbar = self.home / "unlesbar.json"
        unlesbar.write_bytes(b"kein json")
        for regel, pfad in (("AN-1", self.schreiben("rot-ziel.json", ziel="model/policies/invarianten.yaml")), ("AN-2", unlesbar),
                            ("AN-3", self.schreiben("rot-inhalt.json", inhalt="anders"))):
            with self.subTest(regel=regel):
                self.assertIsNone(self.zustand(pfad), "ein neuer Antrag beginnt ohne Zustand")
                self.gehen("antrag_gestellt", pfad)
                vorher = zeilen()
                self.assertEqual(self.verweigert("paketlinter_rot", "maschinenpruefung_gruen", pfad)["regel_ids"], [regel])
                self.assertEqual((self.zustand(pfad), zeilen()), ("antrag_gestellt", vorher))
        self.datei_aendern(vorlage_sha256="")
        vorher = zeilen()
        daten = self.verweigert("paketlinter_rot", "maschinenpruefung_gruen")
        self.assertEqual((daten["regel_ids"], [e["grund"] for e in daten["einwaende"]]), (["AN-3"], ["vorlage_fehlt"]))
        self.assertEqual((self.zustand(), zeilen()), ("antrag_gestellt", vorher))
        self.datei_aendern()  # Gegenprobe: Mit der Vorlage der Fixture ist derselbe Antrag grün
        self.gehen("maschinenpruefung_gruen")
        self.assertEqual((self.zustand(), zeilen()), ("maschinenpruefung_gruen", vorher + 1))

    def test_zustand_rollentests_gruen(self):
        self.gehen("antrag_gestellt")
        gut = self.junit([(k, "") for k in KNOTEN])
        self.verweigert("uebergang_nicht_erlaubt", "rollentests_gruen", junit=gut)
        self.gehen("maschinenpruefung_gruen")
        for name, junit in (("rot", self.junit([(KNOTEN[0], ""), (KNOTEN[1], "<failure/>")])), ("fehlt", self.junit([(KNOTEN[0], "")])),
                            ("uebersprungen", self.junit([(KNOTEN[0], ""), (KNOTEN[1], "<skipped/>")])),
                            ("xfail", self.junit([(KNOTEN[0], ""), (KNOTEN[1], '<skipped type="pytest.xfail"/>')])),
                            ("xpass", self.junit([(KNOTEN[0], ""), (KNOTEN[1], '<properties><property name="xpass" value="ja"/></properties>')])),
                            ("doppelt", self.junit([(k, "") for k in [*KNOTEN, KNOTEN[0]]])), ("leer", b""), ("doctype", b"<!DOCTYPE x>" + gut)):
            with self.subTest(name):
                self.verweigert("rollentests_rot", "rollentests_gruen", junit=junit)
        self.datei_aendern(rollentests=[])
        self.assertEqual(self.verweigert("rollentests_rot", "rollentests_gruen", junit=gut)["gruende"], ["erwartung_leer"])
        self.datei_aendern()
        self.gehen("rollentests_gruen", junit=gut)
        self.assertEqual(self.zustand(), "rollentests_gruen")
        for nach in (*self.daten["zustaende"], "erteilt"):
            self.verweigert("uebergang_nicht_erlaubt", nach, junit=gut)

    def test_andere_vorlage_oder_knotenliste_gruen_zaehlt_nicht_mehr(self):
        gut = self.junit([(k, "") for k in KNOTEN])
        for nach in self.daten["zustaende"]:
            self.gehen(nach, junit=gut)
        zeile = self.letzter("paketlinter.zustand")["daten"]
        self.assertEqual(zeile["vorlage_sha256"], self.daten["vorlage_sha256"])
        self.assertRegex(zeile["rollentests_sha256"], r"^[0-9a-f]{64}$")
        self.datei_aendern(rollentests=KNOTEN[:1])
        self.assertEqual(self.zustand(), "maschinenpruefung_gruen")
        self.gehen("rollentests_gruen", junit=gut)
        self.datei_aendern(vorlage_sha256="b" * 64)
        self.assertEqual(self.zustand(), "antrag_gestellt")
        self.assertEqual(self.verweigert("paketlinter_rot", "maschinenpruefung_gruen")["regel_ids"], ["AN-3"])
        self.datei_aendern()
        self.assertEqual(self.zustand(), "rollentests_gruen")

    def test_rollentests_knoten_wie_die_auswertung(self):
        junit = b'<testsuite><testcase classname="a.test_x.K" name="t"/></testsuite>'
        self.assertEqual(paketlinter.rollentests_rot(junit, ["a/test_x.py::K::t"]), [])
        self.assertEqual(paketlinter.rollentests_rot(junit, ["a/test_x.py::t"]), ["fehlt:a/test_x.py::t"])
        for knoten in ("a.test_x.K::t", "a/test_x.py"):
            self.assertEqual(paketlinter.rollentests_rot(junit, [knoten]), ["knoten_ungueltig"])

    def test_negativ_kettenzeile_ohne_anschluss(self):
        summe = paketlinter._sha(self.antrag.read_bytes())
        kern.nachweis("paketlinter.zustand", {"antrag_sha256": summe, "von": "maschinenpruefung_gruen", "nach": "rollentests_gruen",
                                              "linter_version": paketlinter.VERSION})
        with self.assertRaises(kern.Verweigert) as m:
            paketlinter.zustand(summe)
        self.assertEqual(m.exception.grund, "paketlinter_ungueltig")


class Auslieferung(FirmaTest):
    def test_genau_drei_zustaende_ohne_erteilt_und_ohne_werte(self):
        daten = paketlinter.zustaende_laden()
        self.assertEqual(daten["zustaende"], ["antrag_gestellt", "maschinenpruefung_gruen", "rollentests_gruen"])
        self.assertEqual([(u["von"], u["nach"]) for u in daten["uebergaenge"]], list(zip([None, *daten["zustaende"]], daten["zustaende"])))
        self.assertEqual((daten["vorlage_sha256"], daten["rollentests"]), ("", []))

    def test_kein_werkzeug_ruft_den_automaten(self):
        """S-601: genau ein Aufrufer, `cli.paketantrag`. Kein Werkzeug, kein anderer Name für das Modul. S-603 (Entscheidung des Gründers 03.12., E2; vom
        Gründer zu bestätigen wie s601-5): dazu genau `uebergang_architekt` im selben Aufrufer, hinter dem Schalter, ausgeliefert aus."""
        self.assertFalse(hasattr(paketlinter, "WERKZEUGE"))
        stellen = []
        for datei in sorted(Path(PLATTFORMEN_ORDNER).glob("*.py")):
            if datei.stem == "paketlinter":
                continue
            text = datei.read_text(encoding="utf-8")
            self.assertEqual(text.count("paketlinter.uebergang"), {"cli.py": 2}.get(datei.name, 0), datei.name)
            self.assertEqual("paketlinter:uebergang" in text, datei.name == "handlung_weg.py", datei.name)
            baum = ast.parse(text)
            for knoten in ast.walk(baum):
                if isinstance(knoten, ast.ImportFrom):
                    self.assertNotEqual(knoten.module, "paketlinter", datei.name)
                if isinstance(knoten, ast.Import):
                    self.assertEqual([a.asname for a in knoten.names if a.name == "paketlinter" and a.asname], [], datei.name)
            stellen += [(datei.name, f.name, k.attr) for f in ast.walk(baum) if isinstance(f, ast.FunctionDef) for k in ast.walk(f)
                        if isinstance(k, ast.Attribute) and isinstance(k.value, ast.Name) and k.value.id == "paketlinter" and k.attr.startswith("uebergang")]
        self.assertEqual(sorted(stellen), [("cli.py", "paketantrag", "uebergang_architekt"), ("cli.py", "paketantrag", "uebergang_mensch")])


class Pruefurteil(FirmaTest):
    """Liest codes.yaml mit PyYAML der Prüfumgebung; fehlt es, ist der Test rot, nicht übersprungen."""
    CODE = "review.test.verdict"

    def setUp(self):
        super().setUp()
        self.assertIsNotNone(yaml, "PyYAML fehlt")

    def eintraege(self):
        text = (PLATTFORMEN_ORDNER.parent / "model" / "codes.yaml").read_text(encoding="utf-8")
        return [e for e in yaml.safe_load(text)["codes"] if e["id"] == self.CODE]

    def katalogzeilen(self):
        text = (PLATTFORMEN_ORDNER.parent / "unternehmensmodell" / "05-code-katalog.md").read_text(encoding="utf-8")
        return [[s.strip() for s in z.strip().strip("|").split("|")] for z in text.splitlines() if z.startswith(f"| `{self.CODE}` |")]

    def test_pruefurteil_code(self):
        """S-602 (G-62): genau einmal in codes.yaml und im Katalog, gleicher Wortlaut, gleiche Decke und Beziehung. Belegt sind nur Name und Prüfurteil;
        was keine Quelle nennt, trägt in beiden Dateien die Kennzeichnung Vorschlag. Die Werte selbst schreibt der Test nicht fest, außer der Katalogregel,
        dass ein neuer Code nicht automatisch startet."""
        (eintrag,), (zeile,) = self.eintraege(), self.katalogzeilen()
        self.assertEqual((zeile[2], zeile[3]), (eintrag["beziehung"], eintrag["decke"]))
        self.assertNotEqual(eintrag["decke"], "auto")
        self.assertTrue(zeile[1].startswith(eintrag["bedeutung"]), zeile[1])
        for teil in ("Prüfurteil", "*Vorschlag*, S-602"):
            self.assertIn(teil, eintrag["bedeutung"])
        self.assertIn("Spalte Nachweis ebenso *Vorschlag*", zeile[1])

    def test_senden_nur_mit_katalogcode(self):
        import bus
        from test_modell_echt import kompilieren
        story = self.story_entwurf()  # S-593: Der Vorgang ist die Kennung einer Story, die es gibt
        kern.modell_pfad().write_text(json.dumps(kompilieren(), ensure_ascii=False, default=str), encoding="utf-8")
        with self.als("a1-teamcoach"):
            self.nein(bus.code_senden("a1-po", self.CODE + ".bestanden", story), "code_unbekannt")
            self.ok(bus.code_senden("a1-po", self.CODE, story))


class Befehl(AutomatHelfer, FirmaTest):
    """S-601: der Aufrufer des Übergangs, nur der Gründer im eigenen Terminal."""

    def setUp(self):
        super().setUp()
        self.automat_bereiten()

    def befehl(self, nach, *mehr):
        """Der Weg über die CLI."""
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            contextvars.copy_context().run(cli.main, ["paketantrag", str(self.antrag), "--nach", nach, *mehr])
        return ausgabe.getvalue()

    def test_der_gruender_fuehrt_den_antrag_durch_alle_zustaende(self):
        ergebnis = self.home / "junit.xml"
        ergebnis.write_bytes(self.junit([(k, "") for k in KNOTEN]))
        self.befehl("antrag_gestellt")
        self.befehl("maschinenpruefung_gruen")
        self.assertIn("rollentests_rot", self.befehl("rollentests_gruen"))
        self.assertIn("rollentests_rot", self.befehl("rollentests_gruen", "--junit", str(self.home / "fehlt.xml")))
        self.assertEqual(self.zustand(), "maschinenpruefung_gruen")
        self.befehl("rollentests_gruen", "--junit", str(ergebnis))
        self.assertEqual(self.zustand(), "rollentests_gruen")

    def test_negativ_ohne_werte_des_gruenders_bleibt_er_rot(self):
        self.datei_aendern(vorlage_sha256="")
        self.befehl("antrag_gestellt")
        self.assertIn("paketlinter_rot", self.befehl("maschinenpruefung_gruen"))

    def test_negativ_nur_der_gruender_im_eigenen_terminal(self):
        for agent in ("stabs-agent", ARCHITEKT, "a1-po"):
            with self.als(agent):
                self.nein(paketlinter.uebergang_mensch("gruender", self.antrag, "antrag_gestellt"), "nur_mensch_im_eigenen_terminal")
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with kern.im_kontext(architekt(art)):
                self.nein(paketlinter.uebergang_mensch("gruender", self.antrag, "antrag_gestellt"), "nur_gruender_terminal")
        with self.als(None):
            self.nein(paketlinter.uebergang_mensch("sparring", self.antrag, "antrag_gestellt"), "nur_gruender_terminal")
        self.assertIsNone(self.zustand())

    def test_negativ_zuerst_der_gruender_im_eigenen_terminal(self):
        """`uebergang_mensch` verlangt `nur_gruender_terminal`, bevor sie etwas liest oder schreibt, auf jedem Weg."""
        for weg in ("gruender", "architekt"):
            folge = []

            def tor(*_):
                folge.append("tor")
                raise kern.Verweigert("nur_gruender_terminal")

            kontext = kern.im_kontext(architekt("vollmacht")) if weg == "architekt" else self.als(None)
            with (self.subTest(weg=weg), kontext, mock.patch.object(handlung_weg, "nur_gruender_terminal", tor),
                  mock.patch.object(paketlinter, "_antrag_lesen", side_effect=lambda *_: folge.append("lesen") or b""),
                  mock.patch.object(paketlinter, "uebergang", side_effect=lambda *_, **__: folge.append("uebergang"))):
                self.nein(paketlinter.uebergang_mensch("gruender", self.antrag, "antrag_gestellt", "junit.xml"), "nur_gruender_terminal")
            self.assertEqual(folge, ["tor"])
        self.assertIsNone(self.zustand())


class KeinGoDurchArchitekt(AutomatHelfer, LinterHelfer):
    def test_architekt_gibt_kein_go_auch_wenn_alles_gruen_ist(self):
        """Paket grün bei eingeschaltetem Linter, Antrag über echte Kettenzeilen in allen drei Zuständen: Der Architekt beginnt den go-Schritt trotzdem nicht."""
        self.hauptzweig()
        self.ablage()
        self.schalter(linter=self.seit(), go_regeln=self.seit())
        kennung = self.ok(self.go_anlegen(paket=self.web_paket(), zweck=ZWECK))["id"]
        self.assertTrue(self.letzter("aussen.aussenschritt_anlegen")["daten"]["paketlinter"]["gruen"])
        self.automat_bereiten()
        gut = self.junit([(k, "") for k in KNOTEN])
        for nach in self.daten["zustaende"]:
            self.gehen(nach, junit=gut)
            self.assertEqual(self.zustand(), nach)
            with self.als(ARCHITEKT):
                self.nein(aussen.aussenschritt_beginnen(kennung), "nicht_architekt_art")
                self.nein(aussen.go_pruefung_vermerken(kennung, "ok", "x"), "nur_stab")
        self.assertEqual((self.zeile(kennung)["status"], self.zeile(kennung)["go_von"]), ("anfrage", ""))
        self.go(kennung)  # das Go bleibt beim Gründer


class ArchitektSchalter(AutomatHelfer, FirmaTest):
    """S-603 (Z-40 k7, R-34, NZ-1; Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet): der Weg des Architekten am Antrag (`uebergang_architekt`) und
    sein Schalter. Positivtests schalten nur in der Fixture ein, über den echten Weg des Gründers."""

    GRUND = "Probe des Architektenwegs in der Fixture"

    def setUp(self):
        super().setUp()
        self.automat_bereiten()
        self.ergebnis = self.home / "junit.xml"
        self.ergebnis.write_bytes(self.junit([(k, "") for k in KNOTEN]))

    def schalten(self, stand="an"):
        with self.als(None):
            return self.ok(paketlinter.schalter_mensch("gruender", stand, self.GRUND))

    def architekt_geht(self, nach, pfad=None, agent=ARCHITEKT):
        with self.als(agent):
            return paketlinter.uebergang_architekt(str(pfad or self.antrag), nach, str(self.ergebnis))

    def zustandszeilen(self):
        return [e for e in self.kette() if e["art"] == "paketlinter.zustand"]

    @contextlib.contextmanager
    def architekt_sitzung(self):
        """Wie test_architektweg.WegTest: Claude Code außerhalb der Firma, ohne Agentenvariablen der Firma, mit CLAUDECODE, ohne Terminal."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def firma(self, *argumente):
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    @staticmethod
    def chat(klausel="Führ den Antrag zu den Regeln weiter."):
        return ["--als", "architekt", "--chat-klausel", klausel, "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "session_01AbcDEF"]

    def test_s603_auslieferung_aus_architekt_verweigert_jeden_schritt(self):
        """Aus bleibt aus: Im Auslieferungsstand verweigert der Architekt jeden Übergang, alle drei Zustände, auch mit grünem JUnit, mit Grund und ohne
        Kettenzeile `paketlinter.zustand`."""
        self.assertFalse(paketlinter.architekt_schalter_an())
        for nach in (*self.daten["zustaende"], "erteilt"):
            with self.subTest(nach=nach):
                antwort = self.nein(self.architekt_geht(nach), "antrag_architekt_aus")
                self.assertIn("ersatz", antwort["daten"])
        self.assertIsNone(self.zustand())
        self.assertEqual(self.zustandszeilen(), [])
        self.assertEqual([e for e in self.kette() if e["art"] == paketlinter.SCHALTER_ART], [])

    def test_s603_aus_verweigert_vor_jedem_lesen(self):
        """`uebergang_architekt` verweigert `antrag_architekt_aus`, bevor sie Antrag, Zustände oder JUnit liest oder schreibt."""
        folge = []
        with (mock.patch.object(paketlinter, "_antrag_lesen", side_effect=lambda *_: folge.append("lesen") or b""),
              mock.patch.object(paketlinter, "zustaende_laden", side_effect=lambda: folge.append("zustaende") or self.daten),
              mock.patch.object(paketlinter, "uebergang", side_effect=lambda *_, **__: folge.append("uebergang"))):
            self.nein(self.architekt_geht("antrag_gestellt"), "antrag_architekt_aus")
        self.assertEqual(folge, [])

    def test_s603_kein_agentenweg_setzt_den_schalter(self):
        """Weder der Architekt (Chat, Dauerauftrag, Vollmacht, Lauf, CLI mit und ohne --als), noch Stab, T-PO oder Sparring, noch eine Konfiguration oder eine
        Kettenzeile, die kein Mensch schrieb, schaltet den Weg ein."""
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                self.nein(paketlinter.schalter_mensch("gruender", "an", self.GRUND), "nur_gruender_terminal")
        for agent in ("stabs-agent", ARCHITEKT, "a1-po", "einheit-a-po"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(paketlinter.schalter_mensch("gruender", "an", self.GRUND), "nur_mensch_im_eigenen_terminal")
        with self.als(None):
            self.nein(paketlinter.schalter_mensch("sparring", "an", self.GRUND), "nur_gruender_terminal")
        befehl = ("paketantrag", "schalter", "an", "--grund", self.GRUND)
        with self.architekt_sitzung():
            for mehr, grund in (((), "nur_mensch_im_eigenen_terminal"), (tuple(self.chat("Schalte den Weg ein.")), "nur_gruender_terminal"),
                                (("--als", "architekt", "--dauerauftrag", "DA-1"), "dauerauftrag_unbekannt"),  # Befund 1: genauer Grund; die Weigerung
                                (("--als", "architekt", "--vollmacht", "--ruecknahme", "nicht rücknehmbar"), "vollmacht_inaktiv")):  # am Schalter selbst: befund_1
                with self.subTest(mehr=mehr):
                    code, text = self.firma(*befehl, *mehr)
                    self.assertEqual(code, 1, text)
                    self.assertTrue(text.startswith(f"REFUSED {grund}"), text)
        kern.konfiguration_setzen(paketlinter_schalter="an", paketlinter_architekt=True)
        kern.nachweis(paketlinter.SCHALTER_ART, {"stand": "an"})  # unter dem Stab: keine Zeile des Gründers
        self.assertFalse(paketlinter.architekt_schalter_an())
        self.nein(self.architekt_geht("antrag_gestellt"), "antrag_architekt_aus")
        self.assertEqual(self.zustandszeilen(), [])

    def test_s603_eingeschaltet_fuehrt_der_architekt_durch_alle_drei_zustaende(self):
        """Nur in der Fixture eingeschaltet: Der Architekt führt den Antrag durch die drei Zustände, die Zeilen stehen unter ihm. `erteilt` gibt es auch für ihn
        nicht (nicht erteilt)."""
        self.assertEqual(self.schalten(), {"stand": "an"})
        self.assertTrue(paketlinter.architekt_schalter_an())
        zeile = self.letzter(paketlinter.SCHALTER_ART)
        self.assertEqual((zeile["agent"], zeile["daten"]["stand"]), ("mensch:gruender", "an"))
        self.assertNotIn(self.GRUND, json.dumps(self.kette(), ensure_ascii=False))
        for nach in self.daten["zustaende"]:
            self.assertEqual(self.ok(self.architekt_geht(nach))["zustand"], nach)
            self.assertEqual(self.zustand(), nach)
        self.assertEqual([(e["agent"], e["daten"]["nach"]) for e in self.zustandszeilen()], [(ARCHITEKT, n) for n in self.daten["zustaende"]])
        self.nein(self.architekt_geht("erteilt"), "uebergang_nicht_erlaubt")
        self.assertEqual(self.zustand(), "rollentests_gruen")

    def test_s603_architekt_roter_linter_verweigert(self):
        """Dieselben Prüfungen wie `uebergang`: Auch auf dem Weg des Architekten verweigert ein roter Linter mit Regel-IDs, ohne Zeile; rote Rollentests ebenso."""
        self.schalten()
        for regel, pfad in (("AN-1", self.schreiben("rot-ziel.json", ziel="model/policies/invarianten.yaml")),
                            ("AN-3", self.schreiben("rot-inhalt.json", inhalt="anders"))):
            with self.subTest(regel=regel):
                self.ok(self.architekt_geht("antrag_gestellt", pfad))
                vorher = len(self.zustandszeilen())
                self.assertEqual(self.nein(self.architekt_geht("maschinenpruefung_gruen", pfad), "paketlinter_rot")["daten"]["regel_ids"], [regel])
                self.assertEqual((self.zustand(pfad), len(self.zustandszeilen())), ("antrag_gestellt", vorher))
        self.ok(self.architekt_geht("antrag_gestellt"))
        self.ok(self.architekt_geht("maschinenpruefung_gruen"))
        self.ergebnis.write_bytes(self.junit([(KNOTEN[0], ""), (KNOTEN[1], "<failure/>")]))
        self.nein(self.architekt_geht("rollentests_gruen"), "rollentests_rot")
        self.assertEqual(self.zustand(), "maschinenpruefung_gruen")

    def test_s603_nur_der_architekt(self):
        """Eingeschaltet bleiben Stab, T-PO, E-PO, andere Agenten und der Mensch an der CLI verweigert (`nur_architekt`)."""
        self.schalten()
        for agent in ("stabs-agent", "a1-po", "einheit-a-po", "a1-autor-1", "qs-pruefer-1"):
            with self.subTest(agent=agent):
                self.nein(self.architekt_geht("antrag_gestellt", agent=agent), "nur_architekt")
        with self.als(None):
            self.nein(paketlinter.uebergang_architekt(str(self.antrag), "antrag_gestellt"), "nur_architekt")
        self.assertIsNone(self.zustand())
        self.assertEqual(self.zustandszeilen(), [])

    def test_s603_ausschalten_verweigert_wieder(self):
        """Nach dem Ausschalten durch den Gründer verweigert der Weg wieder; ein unlesbarer Stand nach einem An ist aus, nie an."""
        self.schalten()
        self.ok(self.architekt_geht("antrag_gestellt"))
        self.assertEqual(self.schalten("aus"), {"stand": "aus"})
        self.assertFalse(paketlinter.architekt_schalter_an())
        self.nein(self.architekt_geht("maschinenpruefung_gruen"), "antrag_architekt_aus")
        self.assertEqual(self.zustand(), "antrag_gestellt")
        self.schalten()
        self.assertTrue(paketlinter.architekt_schalter_an())
        with self.als(None):
            akteur = kern.mensch_pruefen("gruender")
            kern.nachweis(paketlinter.SCHALTER_ART, {"stand": "vielleicht"}, akteur=akteur)
        self.assertFalse(paketlinter.architekt_schalter_an())
        self.nein(self.architekt_geht("maschinenpruefung_gruen"), "antrag_architekt_aus")
        self.assertEqual(self.zustand(), "antrag_gestellt")

    def test_s603_schalter_verlangt_stand_und_grund(self):
        with self.als(None):
            self.nein(paketlinter.schalter_mensch("gruender", "", self.GRUND), "schalter_stand_unbekannt")
            self.nein(paketlinter.schalter_mensch("gruender", "ein", self.GRUND), "schalter_stand_unbekannt")
            self.nein(paketlinter.schalter_mensch("gruender", "an", " "), "pflichtfeld_leer:grund")
        self.assertFalse(paketlinter.architekt_schalter_an())

    def test_s603_cli_schalter_und_weg_des_architekten(self):
        """Der Aufrufer in `cli.paketantrag`: Der Gründer schaltet im eigenen Terminal, der Architekt geht auf seinem Weg (`--als architekt`) nur eingeschaltet."""
        schritt = ("paketantrag", str(self.antrag), "--nach", "antrag_gestellt")
        with self.architekt_sitzung():
            code, text = self.firma(*schritt, *self.chat())
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED antrag_architekt_aus"), text)
        with self.als(None):
            code, text = self.firma("paketantrag", "schalter", "an", "--grund", self.GRUND)
            self.assertEqual(code, 0, text)
            code, text = self.firma("paketantrag", str(self.antrag), "an")
            self.assertTrue(text.startswith("REFUSED aufruf_ungueltig"), text)
        self.assertTrue(paketlinter.architekt_schalter_an())
        with self.architekt_sitzung():
            code, text = self.firma(*schritt, *self.chat())
        self.assertEqual(code, 0, text)
        self.assertEqual(self.zustand(), "antrag_gestellt")
        self.assertEqual(self.zustandszeilen()[-1]["agent"], ARCHITEKT)
        with self.als(None):
            self.assertEqual(self.firma("paketantrag", "schalter", "aus", "--grund", self.GRUND)[0], 0)
        with self.architekt_sitzung():
            code, text = self.firma("paketantrag", str(self.antrag), "--nach", "maschinenpruefung_gruen", *self.chat())
        self.assertTrue(text.startswith("REFUSED antrag_architekt_aus"), text)
        self.assertEqual(self.zustand(), "antrag_gestellt")

    def test_s603_befund_1_cli_mit_gueltiger_grundlage_verweigert_der_schalter_selbst(self):
        """Nachbesserung S-603, Befund 1: Auf dem CLI-Weg mit --dauerauftrag und mit --vollmacht nimmt der Test keine beliebige Weigerung an. Die Grundlage gilt
        hier (der Weg `dauerauftrag.als_architekt` liefert den Kontext des Architekten mit dieser Grundlage), und erst `schalter_mensch` verweigert
        `nur_gruender_terminal`. Ohne die Prüfung des Architektenwegs in `schalter_mensch` wäre der Schalter danach an."""
        befehl = ("paketantrag", "schalter", "an", "--grund", self.GRUND)
        for art, mehr in (("dauerauftrag", ("--als", "architekt", "--dauerauftrag", "DA-1")),
                          ("vollmacht", ("--als", "architekt", "--vollmacht", "--ruecknahme", "nicht rücknehmbar"))):
            weg = {"status": "DECIDED", "grund": "", "daten": {"kontext": architekt(art)}}
            with (self.subTest(art=art), self.architekt_sitzung(), mock.patch.object(cli.dauerauftrag, "als_architekt", return_value=weg) as gerufen,
                  mock.patch.object(cli.vollmacht, "zweite_stimme_merken")):
                code, text = self.firma(*befehl, *mehr)
                self.assertEqual(gerufen.call_count, 1, "der Weg des Architekten lief")
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertFalse(paketlinter.architekt_schalter_an())
        self.assertEqual([e for e in self.kette() if e["art"] == paketlinter.SCHALTER_ART and e["ergebnis"] == "DECIDED"], [])

    def test_s603_befund_2_ohne_nach_ist_es_ein_aufruffehler(self):
        """Nachbesserung S-603, Befund 2: Ein Antragsschritt ohne --nach ist wie unter S-601 ein Aufruffehler: Exit 2, REFUSED nach_noetig, keine Zeile in der
        Kette, kein Zustand. Für den Gründer wie für den Architekten (eingeschaltet)."""
        vorher = len(self.kette())
        with self.als(None):
            code, text = self.firma("paketantrag", str(self.antrag), "--mensch", "gruender")
        self.assertEqual((code, text.strip()), (2, "REFUSED nach_noetig"))
        self.assertEqual(len(self.kette()), vorher)
        self.schalten()
        vorher = len(self.kette())
        with self.architekt_sitzung():
            code, text = self.firma("paketantrag", str(self.antrag), *self.chat())
        self.assertEqual((code, text.strip()), (2, "REFUSED nach_noetig"))
        self.assertEqual(len(self.kette()), vorher)
        self.assertIsNone(self.zustand())
        self.assertEqual(self.zustandszeilen(), [])

    def test_s603_befund_3_schalter_gilt_unter_der_schreibsperre(self):
        """Nachbesserung S-603, Befund 3: Schaltet der Gründer aus, nachdem `uebergang_architekt` den Schalter zum ersten Mal gelesen hat (hier beim Lesen der
        JUnit-Datei, vor der Schreibtransaktion), schreibt der Architekt keinen Schritt: Die Prüfung gilt unter der Sperre. Keine Zeile `paketlinter.zustand`
        hinter der Aus-Zeile."""
        self.schalten()
        echt = paketlinter._antrag_lesen

        def lesen_und_ausschalten(pfad):
            if pfad == str(self.ergebnis):
                self.schalten("aus")  # der Gründer committet genau im Fenster
            return echt(pfad)

        with mock.patch.object(paketlinter, "_antrag_lesen", side_effect=lesen_und_ausschalten):
            self.nein(self.architekt_geht("antrag_gestellt"), "antrag_architekt_aus")
        self.assertFalse(paketlinter.architekt_schalter_an())
        self.assertIsNone(self.zustand())
        self.assertEqual(self.zustandszeilen(), [])


class ArchitektSchalterKeinGo(AutomatHelfer, LinterHelfer):
    def test_s603_kein_go_durch_architekt_auch_eingeschaltet(self):
        """NZ-1, X6 unverändert: Auch mit eingeschaltetem Weg und dem Antrag in jedem Zustand, vom Architekten selbst geführt, beginnt er den go-Schritt nicht und
        vermerkt keine Go-Prüfung. Das Go bleibt beim Gründer."""
        self.hauptzweig()
        self.ablage()
        self.schalter(linter=self.seit(), go_regeln=self.seit())
        kennung = self.ok(self.go_anlegen(paket=self.web_paket(), zweck=ZWECK))["id"]
        self.automat_bereiten()
        ergebnis = self.home / "junit.xml"
        ergebnis.write_bytes(self.junit([(k, "") for k in KNOTEN]))
        with self.als(None):
            self.ok(paketlinter.schalter_mensch("gruender", "an", "Probe in der Fixture"))
        for nach in self.daten["zustaende"]:
            with self.als(ARCHITEKT):
                self.ok(paketlinter.uebergang_architekt(str(self.antrag), nach, str(ergebnis)))
                self.nein(aussen.aussenschritt_beginnen(kennung), "nicht_architekt_art")
                self.nein(aussen.go_pruefung_vermerken(kennung, "ok", "x"), "nur_stab")
            self.assertEqual(self.zustand(), nach)
        self.assertEqual((self.zeile(kennung)["status"], self.zeile(kennung)["go_von"]), ("anfrage", ""))
        self.go(kennung)  # das Go bleibt beim Gründer
