"""S-464 (Z-38 A-k10, G-25, G-26, R-1): Ausführbarkeit der Stories vor team_fertig, Planantrag und Planfreigabe."""
import copy
import csv
import decimal
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import falsches_claude
from hilfe import PLATTFORMEN_ORDNER, FirmaTest, kleines_modell, schreibe_json
from test_launcher import LauferTest

import ausfuehrbarkeit
import aussen
import backlog
import dauerauftrag
import freigabe
import kern
import launcher
import planpruefung
import planung
import plattformschalter
import profile
import storyfelder

try:
    import pytest
except ImportError:  # die unittest-Suiten laufen ohne pytest; ihnen genügt die Klasse Faelle
    pytest = None

ORDNER = Path(__file__).resolve().parent
ZIELTEXT = ORDNER / "daten_k10" / "zieltext-tabelle.md"  # z35neu-ziel.md:711-723, 13 Zeilen
ECHT = {name: getattr(aussen, name) for name in ("ablage_nennen", "arbeitsplatz_nennen")}  # die Fixtures ersetzen sie, `echte_infrastruktur` nicht
ARCHITEKT = "unternehmensarchitekt"


def platforms_befehle():
    """{Prüfung: argv} aus model/platforms.yaml; die Flow-Liste endet an der letzten ']' der Zeile vor einem Kommentar, ein Muster darf ']' tragen."""
    text = (ORDNER.parent.parent / "model" / "platforms.yaml").read_text(encoding="utf-8")
    ergebnis, name = {}, None
    for zeile in text.splitlines():
        treffer = re.match(r"^\s+-?\s*id:\s*(\S+)", zeile)
        if treffer:
            name = treffer.group(1)
        treffer = re.match(r"^\s+befehl:\s*(\[.*\])", zeile)
        if treffer and name:
            roh = treffer.group(1)[1:-1]
            ergebnis[name] = [w.strip('"') for w in next(csv.reader([roh], skipinitialspace=True))]
    return ergebnis


class Basis(FirmaTest):
    """Eine Story im Entwurf mit Kriterium in Phase C; Prüfbefehle und Infrastruktur sind eingesetzt, ausgeführt wird nichts."""

    def setUp(self):
        super().setUp()
        self.befehle = []
        for ziel, name, wert in ((ausfuehrbarkeit, "pruefbefehle", lambda db, s, m: [("p", b) for b in self.befehle]),
                                 (aussen, "ablage_nennen", lambda: {"gueltig": self.ablage}),
                                 (aussen, "arbeitsplatz_nennen", lambda: {"gueltig": self.arbeitsplatz})):
            flicken = mock.patch.object(ziel, name, wert)
            flicken.start()
            self.addCleanup(flicken.stop)
        self.ablage = self.arbeitsplatz = True
        self.sid = self.story_bereit(freigeben=False)
        self.p = self.planung_von(self.sid)["id"]

    def felder(self, **werte):
        with kern.transaktion() as db:
            for feld, wert in werte.items():
                db.execute(f"UPDATE eintraege SET {feld} = ? WHERE id = ?", (wert, self.sid))

    def befehl(self, argv, faehigkeit, **mehr):
        """Ein Treffer verlangt eine Voraussetzung; ohne Angabe steht eine da, die erfüllt ist."""
        self.befehle = [argv]
        kern.konfiguration_setzen(probe="gesetzt")
        self.felder(**{"faehigkeiten": faehigkeit, "voraussetzungen": "konfiguration:probe", **mehr})

    def besetzen(self, agent):
        """Die Fixture setzt das Feld `bauend` um. Feld und Verb `story besetzen` bringt S-459; fehlt die Spalte noch, legt die Fixture sie an."""
        with kern.transaktion() as db:
            if "bauend" not in {z["name"] for z in db.execute("PRAGMA table_info(eintraege)")}:
                db.execute("ALTER TABLE eintraege ADD COLUMN bauend TEXT")
        self.felder(bauend=agent)

    def echte_infrastruktur(self):
        for name, funktion in ECHT.items():
            flicken = mock.patch.object(aussen, name, funktion)
            flicken.start()
            self.addCleanup(flicken.stop)

    def arbeitsplatz_erteilen(self):
        with self.als(None):
            return self.ok(aussen.arbeitsplatz_erteilen_mensch("gruender", "ab" * 32))["id"]

    def luecken(self):
        return {l["faehigkeit"] for l in self.abgleich()}

    def zeile(self):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (self.sid,)).fetchone())

    def fehler(self):
        with kern.lesen() as db:
            return ausfuehrbarkeit.felder_fehler(db, self.zeile(), kern.modell())

    def abgleich(self):
        with kern.lesen() as db:
            return ausfuehrbarkeit.abgleich(db, self.p, self.zeile(), kern.modell())

    def tor(self, zeitpunkt):
        """Grund der Weigerung am Zeitpunkt, '' ohne Weigerung."""
        try:
            with kern.lesen() as db:
                ausfuehrbarkeit.pruefen(db, self.p, zeitpunkt, kern.modell())
        except kern.Verweigert as weigerung:
            return weigerung.grund
        return ""

    def tore(self):
        return [self.tor(z) for z in ausfuehrbarkeit.ZEITPUNKTE]

    def schritt(self, kennung="konfiguration:probe", agent="stabs-agent", kosten="0", schwelle=10, zweck="Probe", **mehr):
        with mock.patch.object(ausfuehrbarkeit, "schwelle_b", return_value=schwelle), self.als(agent):
            return aussen.aussenschritt_anlegen(**{"art": "werkzeug", "bezug": self.sid, "zweck": zweck, "erwartet": f"{self.sid}:{kennung} Beleg",
                                                   "wirkung": "keine", "vorbereitung_planung": self.p, "kosten_eur": kosten, **mehr})

    def abschliessen(self, kennung):
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET status = 'abgeschlossen', notiz = 'Ergebnis der Probe' WHERE id = ?", (kennung,))

    def rechte_antrag(self, status):
        with kern.transaktion() as db:
            db.execute("INSERT OR REPLACE INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) "
                       "VALUES ('A-900', 'probe_recht', '{}', 'w', 'w', 'r', 'r', 'n', 'stabs-agent', ?, ?)", (status, kern.jetzt_iso()))

    def beantragen(self):
        with self.als("stabs-agent"):
            return freigabe.freigabe_anfragen("planung", f"Planung {self.p}", "Probe", "keines", "ablehnen", "Vorlage", {"planung": self.p})

    def erteilen(self, antrag):
        with self.als(None):
            return freigabe.erteilen(antrag, "gruender")


class Pflichtfelder(Basis):
    def test_k10_faehigkeiten_pflicht(self):
        self.assertEqual(self.fehler(), [])
        for wert in ("", ";", ",", " ; , \n", "fliegen", "keine, netz", "datei_kopieren;fliegen"):
            with self.subTest(wert=wert):
                self.felder(faehigkeiten=wert)
                self.assertEqual([c for c, _ in self.fehler()], ["faehigkeit_unbekannt"])
                self.assertEqual(self.tore(), ["faehigkeit_unbekannt"] * 3)

    def test_k10_voraussetzungen_leer_nur_ohne_treffer(self):
        self.felder(voraussetzungen="")
        self.assertEqual(self.tore(), ["", "", ""])
        self.befehle = [["rm", "a"]]
        self.felder(faehigkeiten="datei_loeschen")
        for wert in ("", "keine", ";", ","):  # „keine“ gilt nur für faehigkeiten; Weigerung nach vorgabe-e34-inhalte-kriterien.md:487
            with self.subTest(wert=wert):
                self.felder(voraussetzungen=wert)
                self.assertEqual([(c, d["voraussetzungen_leer"]) for c, d in self.fehler()], [("faehigkeit_unbekannt", True)])
                self.assertEqual(self.tore(), ["faehigkeit_unbekannt"] * 3)
        self.felder(voraussetzungen="freier Text")
        self.assertEqual(self.tore(), ["voraussetzung_ungueltig"] * 3)

    def test_k10_keine_nur_ohne_argv(self):
        self.befehl(["cp", "a", "b"], "keine")
        self.assertEqual(self.fehler(), [("faehigkeit_unbekannt", {"story": self.sid, "leer": False, "unbekannt": [], "nicht_genannt": ["datei_kopieren"],
                                                                   "voraussetzungen_leer": False})])

    def test_bestand_laeuft_ohne_die_regel(self):
        self.felder(faehigkeiten="", voraussetzungen="")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET ausfuehrbarkeit = 'alt'")
        self.assertEqual(self.tore(), ["", "", ""])
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET ausfuehrbarkeit = 'unbekannt'")
        self.assertEqual(self.tore(), ["faehigkeit_unbekannt"] * 3)

    def test_migration_stempelt_den_bestand(self):
        with kern.transaktion() as db:
            db.execute("ALTER TABLE planungen DROP COLUMN ausfuehrbarkeit")
            neu = set()
            kern._schritt_ausfuehrbarkeit(db, neu)
            kern._schritt_ausfuehrbarkeit(db, neu)
            self.assertEqual({z[0] for z in db.execute("SELECT ausfuehrbarkeit FROM planungen")}, {"alt"})
        self.assertEqual(neu, {("planungen", "ausfuehrbarkeit")})


class Tabelle(unittest.TestCase):
    def test_zeilen_gleich_zieltext(self):
        zieltext = [[feld.strip() for feld in z.strip().strip("|").split("|")] for z in ZIELTEXT.read_text(encoding="utf-8").splitlines()[2:]]
        yaml = [[z[s] for s in ausfuehrbarkeit.SPALTEN] for z in ausfuehrbarkeit.tabelle()]
        self.assertEqual(len(zieltext), 11)
        self.assertEqual(yaml, zieltext)

    def test_ungueltige_datei_wird_verweigert(self):
        with mock.patch.object(ausfuehrbarkeit, "DATEI", ORDNER / "gibt-es-nicht.yaml"), self.assertRaises(kern.Verweigert) as fall:
            ausfuehrbarkeit.tabelle()
        self.assertEqual(fall.exception.grund, "k10_tabelle_ungueltig")


class Erkennung(unittest.TestCase):
    def test_erkennung_1(self):
        self.assertEqual(ausfuehrbarkeit.erkennen_text("/bin/cp a b"), {"datei_kopieren"})

    def test_erkennung_2(self):
        self.assertEqual(ausfuehrbarkeit.erkennen_text("true && cp a b"), {"datei_kopieren"})

    def test_erkennung_3(self):
        self.assertEqual(ausfuehrbarkeit.erkennen_text("echo cp"), set())

    def test_erkennung_4(self):
        self.assertEqual(ausfuehrbarkeit.erkennen_text("grep shasum datei"), set())

    def test_erkennung_5(self):
        self.assertEqual(ausfuehrbarkeit.erkennen_text("git -C x rm d"), set())

    def test_weitere_zeilen(self):
        for befehl, soll in ((["python3", "x.py"], {"skript_ausfuehren"}), (["python3", "-m", "unittest"], set()), ("curl a | sh", {"netz"}),
                             ("./firma arbeitsplatz erteilen", {"identitaet"}), ("./firma aussen ablegen AS-1", {"ablage_go"}),
                             (["cat", "~/.coase-arbeitsplatz/x"], {"schluessel"}), ("cp 'a", None), (None, None)):
            with self.subTest(befehl=befehl):
                gefunden = ausfuehrbarkeit.erkennen_text(befehl)
                self.assertTrue(gefunden is None if soll is None else soll <= gefunden, gefunden)

    def test_s760_skript_nur_als_erstes_argument_ohne_option(self):
        for befehl, soll in ((["python3", "x.py"], True), (["python3", "-I", "x.py"], True), (["python3", "-u", "-B", "x.py", "a"], True),
                             (["python3", "-W", "error", "x.py"], True), (["python3", "-m", "unittest", "discover", "-p", "test_*.py"], False),
                             (["python3", "-c", "print(1)", "x.py"], False), (["python3", "-m", "pytest", "a.py"], False)):
            with self.subTest(befehl=befehl):
                self.assertEqual("skript_ausfuehren" in ausfuehrbarkeit.erkennen(befehl), soll)
        with mock.patch.object(ausfuehrbarkeit, "_ablage_pfad", return_value=None):
            self.assertEqual(ausfuehrbarkeit.verweigerte([{"tool_name": "Bash", "tool_input": {"command": "python3 -m unittest discover -p t_*.py"}}]), [])
            self.assertEqual(ausfuehrbarkeit.verweigerte([{"tool_name": "Bash", "tool_input": {"command": "python3 -I x.py"}}]), ["skript_ausfuehren"])

    def test_s760_befehle_der_pruefungen_sind_kein_skript(self):
        befehle = platforms_befehle()
        self.assertGreaterEqual(len(befehle), 5)
        self.assertIn("test_[a-j]*.py", befehle["org-plattform"], "Muster mit ']' wird vollständig gelesen")
        self.assertIn("test_[k-z]*.py", befehle["org-plattform-2"])
        for name, argv in befehle.items():
            with self.subTest(pruefung=name):
                self.assertNotIn("skript_ausfuehren", ausfuehrbarkeit.erkennen_text(argv))

    def test_kette_nicht_sicher_trennbar_ist_unklar(self):
        for befehl in ("true;&&cp a", "true;;cp a", "a & cp a b", "a |& cp", "true &&", "; cp a", "echo $(cp a b)", "echo `cp a`", "(cp a b)", "", " "):
            with self.subTest(befehl=befehl):
                self.assertIsNone(ausfuehrbarkeit.erkennen_text(befehl))

    def test_trenner_und_zitate(self):
        for befehl, soll in (("true\ncp a b", {"datei_kopieren"}), ("true;cp a b;", {"datei_kopieren"}), ("true;\ncp a b", {"datei_kopieren"}),
                             ("a||cp a b", {"datei_kopieren"}), ("a|cp a b", {"datei_kopieren"}), ('grep ";" cp', set()), ("grep '&&' cp", set()),
                             ("grep '$(cp)' a", set()), ("echo " + chr(92) + "; cp", set())):
            with self.subTest(befehl=befehl):
                self.assertEqual(ausfuehrbarkeit.erkennen_text(befehl), soll)

    def test_terminal_mensch_nur_mit_sperre(self):
        for befehl in ("./firma freigabe liste", "./firma freigabe liste --mensch gruender", "./firma freigabe --mensch gruender liste", "./firma freigabe --mensch=gruender liste",
                       "./firma architekt lage", "./firma planung zeigen PL-1"):
            self.assertEqual(ausfuehrbarkeit.erkennen_text(befehl), set(), befehl)
        for befehl in ("./firma freigabe", "./firma freigabe ablehnen A-1", "./firma stab", "./firma plan einheit A", "./firma planung starten",
                       "./firma stab --mensch gruender", "./firma freigabe --mensch gruender", "./firma freigabe --status liste", "./firma freigabe --mensch gruender erteilen A-1",
                       "./firma planung --mensch gruender starten", "./firma architekt --mensch gruender"):
            self.assertEqual(ausfuehrbarkeit.erkennen_text(befehl), {"terminal_mensch"}, befehl)

    def test_terminal_mensch_auch_ohne_zeile_in_e16(self):
        """Befehle nur für den Gründer im eigenen Terminal; `planpruefer` braucht daneben die Identität."""
        for handlung in ausfuehrbarkeit.handlung_weg.CLI_NUR_GRUENDER:
            befehl = "./firma " + handlung.replace(".", " ")
            mehr = {"identitaet"} if handlung.startswith("planpruefer.") else set()
            self.assertEqual(ausfuehrbarkeit.erkennen_text(befehl), {"terminal_mensch", *mehr}, befehl)
        self.assertEqual(ausfuehrbarkeit.erkennen_text("./firma paketlint"), set())
        for befehl in ("./firma retro protokoll T-1", "./firma detail L-1"):
            self.assertEqual(ausfuehrbarkeit.erkennen_text(befehl), {"terminal_mensch"}, befehl)

    def test_jeder_lesebefehl_nur_fuer_den_gruender_steht_in_der_liste(self):
        """Jeder Aufruf von `lesen_nur_terminal` im Code; `detail` hat keine Aktion und steht ohne sie."""
        ordner = Path(ausfuehrbarkeit.__file__).parent
        gefunden = {h for p in ordner.glob("*.py") for h in re.findall(r'lesen_nur_terminal\(mensch, "([^"]+)"', p.read_text(encoding="utf-8"))}
        self.assertGreaterEqual(gefunden, {"messregeln.pruefen", "retro.protokoll", "detail.lesen"})
        liste = set(ausfuehrbarkeit.handlung_weg.CLI_NUR_GRUENDER)
        self.assertEqual({h for h in gefunden if h not in liste and h.partition(".")[0] not in liste}, set())


class Zeitpunkte(Basis):
    def luecke(self):
        self.felder(faehigkeiten="datei_kopieren")

    def test_abgleich_team_fertig(self):
        self.luecke()
        with self.assertRaises(AssertionError) as fall:
            self.teams_fertig(self.p)
        self.assertIn("voraussetzung_offen", str(fall.exception))

    def test_s760_story_mit_test_auf_org_modell_kommt_durch_team_fertig(self):
        """k3: der echte Befehl von org-modell ergibt keine Lücke; `team_fertig` kommt ohne Vorbereitungsschritt durch."""
        argv = platforms_befehle()["org-modell"]
        self.befehl(argv, "keine", voraussetzungen="keine")
        self.assertEqual(self.abgleich(), [])
        self.assertEqual(self.fehler(), [])
        self.assertEqual(self.tor("team_fertig"), "")
        self.teams_fertig(self.p)
        self.befehl(["python3", "x.py"], "keine", voraussetzungen="keine")  # Gegenprobe: ein echter Skriptaufruf bleibt Lücke
        self.assertEqual(self.tor("team_fertig"), "faehigkeit_unbekannt")

    def test_abgleich_planantrag(self):
        self.teams_fertig(self.p)
        self.luecke()
        antwort = self.nein(self.beantragen(), "voraussetzung_offen")
        with kern.lesen() as db:
            self.assertEqual(planung._planung(db, self.p)["status"], "vorlage")
        self.assertIn("datei_kopieren", json.dumps(antwort, ensure_ascii=False))
        for feld in ("story", "faehigkeit", "art", "ausweg"):
            self.assertIn(f'"{feld}"', json.dumps(antwort))

    def test_abgleich_planfreigabe(self):
        self.teams_fertig(self.p)
        antrag = self.ok(self.beantragen())["id"]
        with mock.patch.object(ausfuehrbarkeit, "abgleich", lambda db, p, s, m: [ausfuehrbarkeit._luecke(s, "netz", "recht", ausfuehrbarkeit.AUSWEG_RECHT)]):
            self.nein(self.erteilen(antrag), "voraussetzung_offen")
        with kern.lesen() as db:
            self.assertEqual(planung._planung(db, self.p)["status"], "beantragt")
        self.ok(self.erteilen(antrag))

    def test_nicht_zerlegbarer_befehl_ist_luecke(self):
        self.befehle = ["cp 'a"]
        self.assertEqual([l["art"] for l in self.abgleich()], ["pruefbefehl"])

    def test_form_von_aendert_sperrt_nicht(self):
        for wert in ("einige Dateien und Tests", "Makefile", "LICENSE"):
            self.felder(aendert=wert)
            self.assertEqual(self.tore(), ["", "", ""], wert)

    def test_pfad_ohne_recht_sperrt(self):
        self.felder(aendert="/etc/hosts")
        self.assertEqual(self.luecken(), {"pfad:/etc/hosts"})
        self.assertEqual(self.tore(), ["voraussetzung_offen"] * 3)


class FachreviewGo(Basis):
    def mit_regel(self, produkt, pfade, produkte):
        m = copy.deepcopy(kern.modell())
        m["platforms"]["fachreviews"] = [{"id": "gofach", "produkt": produkt, "faehigkeit": "go_review", "pfade": pfade, "quelle": "Probe"}]
        m["teams"]["A1"]["produkte"] = produkte
        with kern.lesen() as db:
            return ausfuehrbarkeit._fachreview_go(db, self.zeile(), m)

    def test_regel_eines_fremden_produkts_gilt_nicht(self):
        self.felder(aendert="go/text.md")
        self.assertFalse(self.mit_regel("fremd", ["go/*"], ["web"]))
        self.assertTrue(self.mit_regel("web", ["go/*"], ["web"]))

    def test_pfad_mit_produkt_davor(self):
        for pfad in ("web/go/text.md", "./web//go/text.md", "./go/text.md", "go/", "go"):
            self.felder(aendert=pfad)
            self.assertTrue(self.mit_regel("web", ["go/*"], ["web"]), pfad)
        self.felder(aendert="web/text.md")
        self.assertFalse(self.mit_regel("web", ["*"], ["web"]))


class Infra(Basis):
    def test_infra_luecke_je_art(self):
        for kennung in ("ablage_go:ziel", "identitaet:arbeitsplatz", "schluessel:arbeitsplatz", "konfiguration:probe"):
            with self.subTest(kennung=kennung):
                self.felder(voraussetzungen=kennung)
                self.ablage = self.arbeitsplatz = False
                kern.konfiguration_setzen(probe="")
                self.assertEqual([(l["story"], l["faehigkeit"], l["art"]) for l in self.abgleich()], [(self.sid, kennung, kennung.partition(":")[0])])
                self.ablage = self.arbeitsplatz = True
                kern.konfiguration_setzen(probe="gesetzt")
                self.assertEqual(self.abgleich(), [])
        with self.subTest(kennung="werkzeug-Schritt"):
            self.felder(voraussetzungen="AS-901")
            self.assertEqual([(l["story"], l["faehigkeit"], l["art"]) for l in self.abgleich()], [(self.sid, "AS-901", "werkzeug")])
            kennung = self.ok(self.schritt("konfiguration:probe"))["id"]  # der Wert ist oben gesetzt
            self.abschliessen(kennung)
            self.felder(voraussetzungen=kennung)
            self.assertEqual(self.abgleich(), [])
        self.echte_infrastruktur()
        with self.subTest(kennung="ablage_go innerhalb der Firma"):
            (self.home / "ablage").mkdir()
            kern.konfiguration_setzen(ablage_go=str(self.home / "ablage"))
            self.felder(voraussetzungen="ablage_go:ziel")
            self.assertEqual(aussen.ablage_nennen()["grund"], "ablage_in_der_firma")
            self.assertEqual(self.luecken(), {"ablage_go:ziel"})
        with self.subTest(kennung="Identität fehlt, erteilt, widerrufen"):
            self.felder(voraussetzungen="identitaet:arbeitsplatz; schluessel:arbeitsplatz")
            beide = {"identitaet:arbeitsplatz", "schluessel:arbeitsplatz"}
            self.assertEqual(self.luecken(), beide)
            kennung = self.arbeitsplatz_erteilen()
            self.assertEqual(self.luecken(), set())
            with self.als(None):
                self.ok(aussen.arbeitsplatz_widerrufen_mensch("gruender", kennung))
            self.assertEqual(self.luecken(), beide)

    def test_planpruefer_fehlt_immer(self):
        self.felder(voraussetzungen="identitaet:planpruefer")
        self.assertEqual([l["ausweg"] for l in self.abgleich()], [ausfuehrbarkeit.AUSWEG_IDENTITAET])

    def test_planpruefer_benannt_und_widerrufen(self):
        self.felder(voraussetzungen="identitaet:planpruefer")
        with self.als(None):
            self.ok(planpruefung.benennen_mensch("gruender", "a1-autor-2"))
        self.assertEqual(self.luecken(), set())
        with self.als(None):
            self.ok(planpruefung.widerrufen_mensch("gruender", "a1-autor-2"))
        self.assertEqual(self.luecken(), {"identitaet:planpruefer"})

    def test_negativ_planpruefer_archiviert_oder_an_der_planung_beteiligt(self):
        self.felder(voraussetzungen="identitaet:planpruefer")
        with self.als(None):
            self.ok(planpruefung.benennen_mensch("gruender", "a1-po"))
        self.assertEqual(self.luecken(), {"identitaet:planpruefer"}, "der T-PO ist Planer dieser Planung")
        with self.als(None):
            self.ok(planpruefung.benennen_mensch("gruender", "a1-autor-2"))
        self.assertEqual(self.luecken(), set())
        m = copy.deepcopy(kern.modell())
        m["agents"]["a1-autor-2"]["status"] = "archiviert"
        with mock.patch.object(kern, "modell", return_value=m):
            self.assertFalse(planpruefung.identitaet_da(self.sid))


class Vorbereitung(Basis):
    def test_anlegen_stab_oder_epo(self):
        for nr, agent in enumerate(("stabs-agent", "einheit-a-po")):
            kennung = self.ok(self.schritt(agent=agent, zweck=f"Probe {nr}"))["id"]
            with kern.lesen() as db:
                zeile = db.execute("SELECT planung, kosten_eur FROM aussenschritt_vorbereitung WHERE aussenschritt = ?", (kennung,)).fetchone()
            self.assertEqual(tuple(zeile), (self.p, "0"))
            self.assertEqual(self.letzter("aussen.aussenschritt_anlegen")["daten"]["vorbereitung_planung"], self.p)

    def test_anlegen_andere_rolle_verweigert(self):
        self.nein(self.schritt(agent="a1-po"), "anlegen_nicht_erlaubt")
        self.nein(self.schritt(agent="a1-autor-1"))
        self.nein(self.schritt(agent="unternehmensarchitekt"), "anlegen_nicht_erlaubt")

    def test_kosten_ueber_b_verweigert(self):
        self.nein(self.schritt(kosten="10.01"), "kosten_ueber_b")
        self.ok(self.schritt(kosten="10"))

    def test_kosten_pflicht_und_ohne_schwelle_verweigert(self):
        for kosten in ("", "-1", "nan", "inf", "x"):
            self.nein(self.schritt(kosten=kosten), "kosten_ungueltig")
        self.nein(self.schritt(schwelle=None), "schwelle_b_fehlt")
        self.assertIsNone(ausfuehrbarkeit.schwelle_b(), "den Wert setzt der Gründer")

    def test_form(self):
        self.nein(self.schritt(art="recherche"), "art_ungueltig")
        self.nein(self.schritt(erwartet="ohne Bezug"), "erwartet_ungueltig")
        for ziel in ("konfiguration:probe,", "netz,", "frei", "AS-1", "A-1", "keine", "terminal_mensch", "fachreview_go", "pfad:src/a.py", "pruefung:p"):
            with self.subTest(ziel=ziel):
                self.nein(self.schritt(ziel), "erwartet_ungueltig")
        self.nein(self.schritt(vorbereitung_planung="PL-99"), "vorbereitung_planung_ungueltig")
        self.nein(self.schritt(vorbereitung_planung=""), "kosten_nur_vorbereitung")

    def test_bedienen_nur_mit_dauerauftrag(self):
        kennung = self.ok(self.schritt())["id"]
        with kern.lesen() as db:
            zeile = dict(db.execute("SELECT * FROM aussenschritte WHERE id = ?", (kennung,)).fetchone())
            ohne = dict(zeile, id="AS-0")
            with self.assertRaises(kern.Verweigert) as fall:
                ausfuehrbarkeit.kette(db, zeile, "unternehmensarchitekt", "aussen.beginnen")
        self.assertEqual(fall.exception.grund, "dauerauftrag_fehlt")
        with self.als(None):
            auftrag = self.ok(dauerauftrag.erteilen_mensch("gruender", ["aussen.beginnen"]))["id"]
        with kern.lesen() as db:
            self.assertEqual(ausfuehrbarkeit.kette(db, zeile, "unternehmensarchitekt", "aussen.beginnen"),
                             {"planung": self.p, "grundlage": f"dauerauftrag:{auftrag}"})
            with self.assertRaises(kern.Verweigert):
                ausfuehrbarkeit.kette(db, zeile, "unternehmensarchitekt", "aussen.abschliessen")
            self.assertEqual(ausfuehrbarkeit.kette(db, ohne, "unternehmensarchitekt", "aussen.beginnen"), {})

    def test_bedienen_schreibt_planung_und_grundlage_in_die_kette(self):
        kennung = self.ok(self.schritt())["id"]

        def beginnen():
            with self.als(None):
                return aussen._beginnen(ARCHITEKT, ARCHITEKT, None, kennung)

        def abschliessen():
            with self.als(None):
                return aussen._abschliessen(ARCHITEKT, ARCHITEKT, None, kennung, [], "Beleg", aussen._lesen_mensch)

        with self.assertRaises(kern.Verweigert) as fall:
            beginnen()
        self.assertEqual(fall.exception.grund, "dauerauftrag_fehlt")
        with self.als(None):
            nur_beginnen = self.ok(dauerauftrag.erteilen_mensch("gruender", ["aussen.beginnen"]))["id"]
        beginnen()
        with self.assertRaises(kern.Verweigert) as fall:
            abschliessen()
        self.assertEqual(fall.exception.grund, "dauerauftrag_fehlt")
        with self.als(None):
            beides = self.ok(dauerauftrag.erteilen_mensch("gruender", ["aussen.beginnen", "aussen.abschliessen"]))["id"]
        abschliessen()
        for art, grundlage in (("aussen.beginnen", nur_beginnen), ("aussen.abschliessen", beides)):
            daten = self.letzter(art)["daten"]
            self.assertEqual((daten["planung"], daten["grundlage"]), (self.p, f"dauerauftrag:{grundlage}"), art)


class Geloest(Basis):
    def test_abschluss_ohne_neuen_abgleich_gilt_nicht(self):
        self.felder(voraussetzungen="konfiguration:probe")
        kennung = self.ok(self.schritt("konfiguration:probe"))["id"]
        self.assertEqual(self.tore(), ["", "", "voraussetzung_offen"])
        self.abschliessen(kennung)
        self.assertEqual(self.tor("planfreigabe"), "voraussetzung_offen", "der Abschluss allein löst die Lücke nicht")
        kern.konfiguration_setzen(probe="gesetzt")
        self.assertEqual(self.tore(), ["", "", ""])

    def test_schritt_als_voraussetzung_wird_neu_abgeglichen(self):
        kennung = self.ok(self.schritt("konfiguration:probe"))["id"]
        self.felder(voraussetzungen=kennung)
        self.abschliessen(kennung)
        self.assertEqual(self.tore(), ["", "", "voraussetzung_offen"])
        kern.konfiguration_setzen(probe="gesetzt")
        self.assertEqual(self.tore(), ["", "", ""])

    def test_schritt_fuer_eine_faehigkeit_wird_neu_abgeglichen(self):
        kennung = self.ok(self.schritt("datei_kopieren"))["id"]
        self.abschliessen(kennung)
        self.befehl(["cp", "a", "b"], "datei_kopieren", voraussetzungen=kennung)
        self.assertEqual(self.tor("planfreigabe"), "voraussetzung_offen")
        with mock.patch.object(ausfuehrbarkeit, "darf_ausfuehren", return_value=True):
            self.assertEqual(self.tor("planfreigabe"), "")

    def test_schritt_ohne_ergebnis_oder_einer_anderen_story_gilt_nicht(self):
        kern.konfiguration_setzen(probe="gesetzt")
        kennung = self.ok(self.schritt("konfiguration:probe"))["id"]
        self.felder(voraussetzungen=kennung)
        self.abschliessen(kennung)
        self.assertEqual(self.abgleich(), [])
        for feld, wert in (("notiz", ""), ("bezug", "S-900"), ("erwartet", "S-900:konfiguration:probe Beleg"),
                           ("erwartet", f"{self.sid}:frei Beleg"), ("erwartet", f"{self.sid}:konfiguration:probe, Beleg")):
            with self.subTest(feld=feld):
                with kern.transaktion() as db:
                    alt = db.execute(f"SELECT {feld} FROM aussenschritte WHERE id = ?", (kennung,)).fetchone()[0]
                    db.execute(f"UPDATE aussenschritte SET {feld} = ? WHERE id = ?", (wert, kennung))
                self.assertEqual([l["faehigkeit"] for l in self.abgleich()], [kennung])
                with kern.transaktion() as db:
                    db.execute(f"UPDATE aussenschritte SET {feld} = ? WHERE id = ?", (alt, kennung))


class Auswege(Basis):
    def test_rechte_erteilt_abgleich_mit_luecke(self):
        self.befehle = [["cp", "a", "b"]]
        self.felder(faehigkeiten="datei_kopieren", voraussetzungen="A-900")
        with mock.patch.object(ausfuehrbarkeit, "RECHTE_ANTRAG_ARTEN", ("probe_recht",)):
            self.rechte_antrag("erteilt")
            self.assertEqual(self.tore(), ["", "", "voraussetzung_offen"])

    def test_umbesetzt_abgleich_mit_luecke(self):
        self.befehl(["cp", "a", "b"], "datei_kopieren")
        with mock.patch.object(ausfuehrbarkeit, "darf_ausfuehren", lambda agent, text, m: agent == "a1-autor-2"):
            self.assertEqual([(l["ausweg"], l["bezug"]) for l in self.abgleich()], [(ausfuehrbarkeit.AUSWEG_ROLLE, "rolle:a1-autor-2")])
            for agent in ("a1-autor-1", "q1-controller-1", "gibt-es-nicht"):  # umbesetzt, aber der neue Abgleich zeigt die Lücke noch
                with self.subTest(agent=agent):
                    self.besetzen(agent)
                    self.assertEqual(self.tore(), ["", "", "voraussetzung_offen"])
            self.besetzen("a1-autor-2")
            self.assertEqual(self.tore(), ["", "", ""])
        self.assertEqual(self.tore(), ["voraussetzung_offen"] * 3, "ohne fähige Rolle ist keine ein Ausweg")

    def test_rolle_fuer_einen_pfad(self):
        self.felder(aendert="src/a.py")
        with mock.patch.object(storyfelder, "darf_schreiben", lambda agent, *rest: agent == "a1-autor-2"):
            self.assertEqual([(l["faehigkeit"], l["bezug"]) for l in self.abgleich()], [("pfad:src/a.py", "rolle:a1-autor-2")])
            self.besetzen("a1-autor-2")
            self.assertEqual(self.abgleich(), [])

    def test_sperre_und_fachreview_haben_keinen_ausweg(self):
        kern.konfiguration_setzen(probe="gesetzt")
        for faehigkeit in ausfuehrbarkeit.OHNE_AUSWEG:
            with self.subTest(faehigkeit=faehigkeit):
                self.felder(faehigkeiten=faehigkeit, voraussetzungen="konfiguration:probe")
                kennung = self.ok(self.schritt("netz", zweck=faehigkeit))["id"]
                with kern.transaktion() as db:  # selbst ein Schritt an der Prüfung vorbei zählt nicht
                    db.execute("UPDATE aussenschritte SET erwartet = ? WHERE id = ?", (f"{self.sid}:{faehigkeit} Beleg", kennung))
                self.assertEqual([(l["faehigkeit"], l["ausweg"], l["bezug"]) for l in self.abgleich()], [(faehigkeit, ausfuehrbarkeit.AUSWEG_KEINER, "")])
                self.assertEqual(self.tore(), ["voraussetzung_offen"] * 3)

    def test_schritt_fuer_pfad_wird_neu_abgeglichen(self):
        self.felder(aendert="/etc/hosts")
        kennung = self.ok(self.schritt("pfad:/etc/hosts"))["id"]
        self.felder(voraussetzungen=kennung)
        self.abschliessen(kennung)
        self.assertEqual(self.luecken(), {"pfad:/etc/hosts", kennung})
        with mock.patch.object(storyfelder, "darf_schreiben", return_value=True):
            self.assertEqual(self.abgleich(), [])

    def test_ohne_festlegung_ist_kein_antrag_ein_ausweg(self):
        self.felder(voraussetzungen="A-900")
        self.rechte_antrag("erteilt")
        self.assertEqual(ausfuehrbarkeit.RECHTE_ANTRAG_ARTEN, ())
        self.assertEqual(self.tore(), ["voraussetzung_offen"] * 3)


class Negativ(Basis):
    def test_pruefung_aendert_nichts(self):
        self.befehle = [["cp", "a", "b"], ["shasum", "a"]]
        self.arbeitsplatz_erteilen()
        kern.konfiguration_setzen(probe="gesetzt")
        self.felder(faehigkeiten="datei_kopieren, pruefsumme", aendert="go/a.md", voraussetzungen="AS-99")

        def stand():  # Profil, Identität, Konfigurationswerte
            dateien = {d: (kern.laufzeit() / d).read_bytes() for d in ("modell.json", "rahmen.json", "konfiguration.json", aussen.ARBEITSPLATZ_DATEI)}
            return dateien, copy.deepcopy(profile.PROFILE), list(profile.VERBOTEN), copy.deepcopy(kern.modell()), kern.konfiguration()

        stand_vorher = stand()
        with kern.lesen() as db:
            vorher = [list(map(tuple, db.execute(f"SELECT * FROM {t}"))) for t in ("eintraege", "planungen", "aussenschritte", "freigaben", "nachrichten")]
        kette = len(self.kette())
        self.assertEqual(self.tore(), ["voraussetzung_offen"] * 3)
        with kern.lesen() as db:
            nachher = [list(map(tuple, db.execute(f"SELECT * FROM {t}"))) for t in ("eintraege", "planungen", "aussenschritte", "freigaben", "nachrichten")]
        self.assertEqual((vorher, kette), (nachher, len(self.kette())))
        self.assertEqual(stand(), stand_vorher)


class KeineVerklemmung(Basis):
    """Was an team_fertig sperrt, fällt schon an `bereit_setzen` auf und lässt sich in Phase C noch ändern; der Takt nennt es."""

    def entwurf(self, **felder):
        with self.als("a1-autor-1"):
            feature = self.zeile()["parent"]
            sid = self.ok(backlog.eintrag_anlegen("story", "Zweite", "Nutzer", "Nutzen", "Lücke", "hoch", parent=feature, **felder))["id"]
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(sid, "s1", "Test grün", "urteil"))
        return sid

    def bereit(self, sid):
        with self.als("a1-po"):
            return backlog.bereit_setzen(sid)

    def aendern(self, sid, **werte):
        with self.als("a1-po"):
            return backlog.eintrag_aendern(sid, **werte)

    def auftrag(self):
        with kern.lesen() as db:
            return next((a[3], a[4]) for a in planung.faellige_arbeit(db, kern.modell()) if a[0] == "planung_team" and a[2] == f"{self.p}:A1")

    def test_bereit_setzen_verweigert_ohne_angaben(self):
        sid = self.entwurf(faehigkeiten="")
        self.nein(self.bereit(sid), "faehigkeit_unbekannt")
        self.ok(self.aendern(sid, faehigkeiten="keine", voraussetzungen="freier Text"))
        self.nein(self.bereit(sid), "voraussetzung_ungueltig")
        self.ok(self.aendern(sid, voraussetzungen="keine"))
        self.ok(self.bereit(sid))

    def test_bereit_setzen_verweigert_was_nie_einen_ausweg_hat(self):
        sid = self.entwurf(faehigkeiten="terminal_mensch")
        self.nein(self.bereit(sid), "voraussetzung_offen")

    def test_bereit_setzen_im_bestand(self):
        sid = self.entwurf(faehigkeiten="")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET ausfuehrbarkeit = 'alt'")
        self.ok(self.bereit(sid))

    def test_bereite_story_in_phase_c_nachtragen(self):
        self.befehle = [["rm", "a"]]  # ein Kriterium bringt die Fähigkeit erst nach bereit_setzen
        self.assertEqual(self.tor("team_fertig"), "faehigkeit_unbekannt")
        self.ok(self.aendern(self.sid, faehigkeiten="datei_loeschen", voraussetzungen="konfiguration:probe"))
        kern.konfiguration_setzen(probe="gesetzt")
        self.assertEqual(self.tor("team_fertig"), "")
        self.nein(self.aendern(self.sid, faehigkeiten="keine", was="neu"), "nur_im_entwurf")
        self.nein(self.aendern(self.sid, braucht="neu"), "nur_im_entwurf")
        self.nein(self.aendern(self.sid), "nur_im_entwurf")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'vorlage'")
        self.nein(self.aendern(self.sid, faehigkeiten="keine"), "nur_im_entwurf")
        self.nein(self.aendern(self.sid, voraussetzungen="keine"), "nur_im_entwurf")

    def test_takt_nennt_die_luecken(self):
        ohne, zustand = self.auftrag()
        self.assertNotIn("faehigkeit_unbekannt:", ohne)
        self.felder(faehigkeiten="")
        self.assertIn(f"faehigkeit_unbekannt:{self.sid}", self.auftrag()[0])
        self.assertNotIn("Es fehlt nichts mehr", self.auftrag()[0])
        self.felder(faehigkeiten="keine", voraussetzungen="konfiguration:probe")
        auftrag, offen = self.auftrag()
        self.assertIn(f"voraussetzung_offen:{self.sid}:konfiguration:probe", auftrag)
        self.assertNotEqual(offen, zustand)
        self.ok(self.schritt())
        auftrag, danach = self.auftrag()
        self.assertNotIn(f"voraussetzung_offen:{self.sid}", auftrag)
        self.assertNotEqual(danach, offen, "legt der E-PO den Ausweg an, weckt der Takt den T-PO wieder")

    def test_takt_bleibt_an_einem_fehler_nicht_stehen(self):
        with mock.patch.object(ausfuehrbarkeit, "felder_fehler", side_effect=ValueError("x")):
            self.assertIn("ausfuehrbarkeit_nicht_pruefbar:ValueError", self.auftrag()[0])


class RS24SchwelleB(Basis):
    """RS-24 (F-170; OPL-101 a, L-8503; Architekt 09.12., F7-Startwert): Mit dem Schalter `vorbereitung_schwelle_b` (nur in der Fixture, laufzeit/modell.json)
    gilt die Schwelle B aus der ausgelieferten plattformen/schwelle_b.json (Startwert 0 EUR). `schwelle_b` wird nie gemockt, auch nicht über `Basis.schritt`:
    Angelegt wird über `anlegen`. Am Stand vor RS-24 liefert `schwelle_b()` immer None, `schwelle_b_ein`, `SCHWELLE_B_DATEI`, `as_bezug` und
    `zuruecksetzen_pruefen` fehlen, der Schalter steht nicht in `plattformschalter.NUR_AUS_DER_DATEI`, und „keine“ ist immer erlaubt."""

    SCHALTER = "vorbereitung_schwelle_b"

    def schalten(self, wert=None):
        """Der Schalter im Modell des Tests wie in `test_wartefrist.Grundlage`; ohne Wert fehlt er (aus)."""
        modell = kleines_modell()
        if wert is not None:
            modell["platforms"][self.SCHALTER] = wert
        schreibe_json(self.home / "laufzeit" / "modell.json", modell)

    def anlegen(self, kennung="konfiguration:probe", agent="stabs-agent", kosten="0", zweck="Probe", **mehr):
        """Wie `Basis.schritt`, aber ohne Mock auf `schwelle_b`."""
        with self.als(agent):
            return aussen.aussenschritt_anlegen(**{"art": "werkzeug", "bezug": self.sid, "zweck": zweck, "erwartet": f"{self.sid}:{kennung} Beleg",
                                                   "wirkung": "keine", "vorbereitung_planung": self.p, "kosten_eur": kosten, **mehr})

    def zeile_von(self, sid):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone())

    def aenderungen(self, sid):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM eintrag_aenderungen WHERE eintrag = ?", (sid,)).fetchone()[0]

    def setzen(self, sid, **werte):
        with kern.transaktion() as db:
            for feld, wert in werte.items():
                db.execute(f"UPDATE eintraege SET {feld} = ? WHERE id = ?", (wert, sid))

    def entwurf(self):
        """Eine zweite Story im Entwurf, wie `KeineVerklemmung.entwurf`."""
        with self.als("a1-autor-1"):
            sid = self.ok(backlog.eintrag_anlegen("story", "Zweite", "Nutzer", "Nutzen", "Lücke", "hoch", parent=self.zeile()["parent"]))["id"]
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(sid, "s1", "Test grün", "urteil"))
        return sid

    def aendern(self, sid, **werte):
        with self.als("a1-po"):
            return backlog.eintrag_aendern(sid, **werte)

    def schritt_zeile(self, kennung, sid, art="werkzeug", status="anfrage"):
        """Ein Außenschritt mit Bezug auf die Story, direkt in der Tabelle wie in `test_wartefrist.Grundlage.aussenschritt`."""
        with kern.transaktion() as db:
            db.execute("DELETE FROM aussenschritte WHERE id = ?", (kennung,))
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                       "VALUES (?, ?, ?, 'z', 'e', 'gruender', '', '[]', '', ?, 'a1-po', ?)", (kennung, art, sid, status, kern.jetzt_iso()))

    def test_rs24_geloester_schritt_kommt_durch_team_fertig(self):
        """k1: Schalter an, B aus der Datei (0). Der Stab legt einen Schritt ohne Kosten an, die Story nennt ihn: team_fertig ohne voraussetzung_offen; nach
        Abschluss und neuem Abgleich alle drei Tore frei. 0.01 EUR liegt über B. Am alten Stand: `schwelle_b_fehlt`."""
        self.schalten({"ein": True})
        self.assertEqual(ausfuehrbarkeit.schwelle_b(), decimal.Decimal("0"))
        self.nein(self.anlegen(kosten="0.01"), "kosten_ueber_b")
        kennung = self.ok(self.anlegen(kosten="0"))["id"]
        self.felder(voraussetzungen=kennung)
        self.assertEqual(self.tor("team_fertig"), "")
        self.assertEqual(self.tore(), ["", "", "voraussetzung_offen"], "kein voraussetzung_offen vor der Planfreigabe")
        self.abschliessen(kennung)
        kern.konfiguration_setzen(probe="gesetzt")
        self.assertEqual(self.tore(), ["", "", ""])

    def test_rs24_schalter_aus_aendert_nichts(self):
        """k2: Ohne Schlüssel oder mit einem Wert außer genau {"ein": true} liefert `schwelle_b()` None, und das Anlegen endet mit `schwelle_b_fehlt`, auch
        mit 0 EUR. Gegenprobe: mit {"ein": true} geht es."""
        for wert in (None, {"ein": "true"}, {"ein": 1}, {"ein": True, "x": 1}, {"ein": False}, True):
            with self.subTest(wert=wert):
                self.schalten(wert)
                self.assertFalse(ausfuehrbarkeit.schwelle_b_ein(kern.modell()))
                self.assertIsNone(ausfuehrbarkeit.schwelle_b())
                self.assertIsNone(ausfuehrbarkeit.schwelle_b(kern.modell()))
                self.nein(self.anlegen(), "schwelle_b_fehlt")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM aussenschritt_vorbereitung").fetchone()[0], 0)
        self.schalten({"ein": True})
        self.ok(self.anlegen())

    def test_rs24_zuruecksetzen_auf_keine_verweigert(self):
        """k3: Schalter an. Mit bestehendem AS-Bezug (Kennung AS-n in voraussetzungen oder offener Außenschritt mit Bezug, außer messung und go) verweigert
        `eintrag_aendern` „keine“ in voraussetzungen und faehigkeiten mit `voraussetzung_zurueckgesetzt`; die Zeile bleibt. Im Entwurf und an der bereiten
        Story in Phase C. Gegenproben: ohne Bezug, abgeschlossen, abgelehnt, messung, go, Schalter aus. Am alten Stand ist „keine“ immer erlaubt."""
        self.schalten({"ein": True})
        entwurf = self.entwurf()
        self.assertEqual((self.zeile_von(entwurf)["status"], self.zeile()["status"]), ("entwurf", "bereit"))
        kennung = self.ok(self.anlegen())["id"]  # ein echter Vorbereitungsschritt an der bereiten Story
        with kern.transaktion() as db:  # abgeschlossen: Form (a) allein, über die Kennung in voraussetzungen
            db.execute("UPDATE aussenschritte SET status = 'abgeschlossen' WHERE id = ?", (kennung,))
        for sid in (entwurf, self.sid):
            with self.subTest(sid=sid, form="voraussetzungen"):
                self.setzen(sid, faehigkeiten="datei_loeschen", voraussetzungen=kennung)
                vorher, anzahl = self.zeile_von(sid), self.aenderungen(sid)
                for werte in ({"voraussetzungen": "keine"}, {"faehigkeiten": "keine"}, {"voraussetzungen": "keine", "faehigkeiten": "keine"}):
                    antwort = self.nein(self.aendern(sid, **werte), "voraussetzung_zurueckgesetzt")
                    self.assertEqual(antwort["grund"], "voraussetzung_zurueckgesetzt")
                    daten = antwort["daten"]
                    self.assertEqual((daten["story"], daten["feld"], daten["felder"], daten["aussenschritte"]),
                                     (sid, next(iter(werte)), [f for f in ausfuehrbarkeit.ZURUECKSETZBAR if f in werte], [kennung]))
                self.assertEqual((self.zeile_von(sid), self.aenderungen(sid)), (vorher, anzahl), "die Zeile bleibt unverändert")
                self.ok(self.aendern(sid, voraussetzungen="konfiguration:probe"))  # ein anderer Wert als „keine“ bleibt erlaubt
                for wert in ("freier Text", "konfiguration:probe"):  # ohne AS-Bezug
                    self.setzen(sid, faehigkeiten="datei_loeschen", voraussetzungen=wert)
                    self.ok(self.aendern(sid, voraussetzungen="keine", faehigkeiten="keine"))
            with self.subTest(sid=sid, form="aussenschritte"):
                for status in ("anfrage", "in_arbeit"):
                    self.schritt_zeile("AS-990", sid, status=status)
                    self.setzen(sid, faehigkeiten="datei_loeschen", voraussetzungen="konfiguration:probe")
                    vorher = self.zeile_von(sid)
                    for feld in ausfuehrbarkeit.ZURUECKSETZBAR:
                        antwort = self.nein(self.aendern(sid, **{feld: "keine"}), "voraussetzung_zurueckgesetzt")
                        self.assertEqual((antwort["daten"]["story"], antwort["daten"]["feld"], antwort["daten"]["aussenschritte"]), (sid, feld, ["AS-990"]))
                    self.assertEqual(self.zeile_von(sid), vorher)
                for art, status in (("werkzeug", "abgeschlossen"), ("werkzeug", "abgelehnt"), ("probe", "abgeschlossen"), ("messung", "anfrage"),
                                    ("messung", "in_arbeit"), ("go", "anfrage"), ("go", "in_arbeit")):
                    self.schritt_zeile("AS-990", sid, art=art, status=status)
                    self.setzen(sid, faehigkeiten="datei_loeschen", voraussetzungen="konfiguration:probe")
                    self.ok(self.aendern(sid, voraussetzungen="keine", faehigkeiten="keine"))
                with kern.transaktion() as db:
                    db.execute("DELETE FROM aussenschritte WHERE id = 'AS-990'")
        self.assertIn("messung", aussen.ARTEN)
        self.assertIn("go", aussen.ARTEN)
        self.schalten(None)  # Schalter aus: wie bisher erlaubt
        for sid in (entwurf, self.sid):
            self.schritt_zeile("AS-991", sid)
            self.setzen(sid, faehigkeiten="datei_loeschen", voraussetzungen=kennung)
            self.ok(self.aendern(sid, voraussetzungen="keine", faehigkeiten="keine"))

    def test_rs24_schalter_nur_aus_der_datei(self):
        """k4: `plattformschalter.laden` liefert `vorbereitung_schwelle_b` nur bei genau {"ein": true}; ein ungültiger Wert ist aus und lässt die übrigen
        Schlüssel gelten; ein gleichnamiger Schlüssel aus platforms.yaml fällt in `mischen` weg. Seit S-1199 ausgeliefert ein."""
        self.assertEqual((plattformschalter.SCHWELLE_B, ausfuehrbarkeit.SCHWELLE_B_SCHALTER), (self.SCHALTER, self.SCHALTER))
        self.assertIn(self.SCHALTER, plattformschalter.NUR_AUS_DER_DATEI)
        self.assertIn(self.SCHALTER, plattformschalter.SCHLUESSEL)
        basis = {"retro_kaskade": {"massnahme_beleg": False}, "detail_leserechte": []}

        def laden(inhalt, platforms=None):
            with tempfile.TemporaryDirectory() as ordner:
                (Path(ordner) / plattformschalter.NAME).write_text(json.dumps(inhalt), encoding="utf-8")
                return plattformschalter.laden(ordner), plattformschalter.mischen(platforms or {"a": 1}, ordner)

        geladen, gemischt = laden({**basis, self.SCHALTER: {"ein": True}})
        self.assertEqual(geladen, {**basis, self.SCHALTER: {"ein": True}})
        self.assertTrue(ausfuehrbarkeit.schwelle_b_ein({"platforms": gemischt}))
        for wert in ({"ein": "true"}, {"ein": True, "x": 1}, {"ein": False}, {"ein": 1}, {}, [], True, None, [{"ein": True}]):
            with self.subTest(wert=wert):
                geladen, gemischt = laden({**basis, self.SCHALTER: wert})
                self.assertEqual(geladen, basis, "ungültig ist aus, die übrigen Schlüssel gelten weiter")
                self.assertFalse(ausfuehrbarkeit.schwelle_b_ein({"platforms": gemischt}))
        geladen, gemischt = laden(basis, {"a": 1, self.SCHALTER: {"ein": True}})
        self.assertNotIn(self.SCHALTER, gemischt, "ein Schlüssel aus platforms.yaml fällt weg")
        self.assertFalse(ausfuehrbarkeit.schwelle_b_ein({"platforms": gemischt}))
        self.assertEqual(plattformschalter.laden(PLATTFORMEN_ORDNER)[self.SCHALTER], {"ein": True}, "ausgeliefert ein (S-1199)")
        self.assertEqual(json.loads((PLATTFORMEN_ORDNER / plattformschalter.NAME).read_text(encoding="utf-8"))[self.SCHALTER], {"ein": True})
        self.assertEqual(plattformschalter.mischen({"a": 1, self.SCHALTER: {"ein": False}}, PLATTFORMEN_ORDNER)[self.SCHALTER], {"ein": True},
                         "die Datei gewinnt")

    def test_rs24_wert_fail_closed(self):
        """k5: Ausgeliefert ist `eur` genau "0". Fehlt die Datei, ist sie unlesbar, fehlt `eur`, oder ist der Wert negativ, nicht endlich oder kein Text einer
        Zahl, liefert `schwelle_b()` auch mit Schalter None (`schwelle_b_fehlt`). Die Fälle stehen in einer Datei im Test-Home; die ausgelieferte bleibt."""
        self.assertEqual(ausfuehrbarkeit.SCHWELLE_B_DATEI, PLATTFORMEN_ORDNER / "schwelle_b.json")
        ausgeliefert = ausfuehrbarkeit.SCHWELLE_B_DATEI.read_bytes()
        self.assertEqual(json.loads(ausgeliefert)["eur"], "0")
        self.assertEqual(set(json.loads(ausgeliefert)), {"hinweis", "eur"})
        self.schalten({"ein": True})
        self.assertEqual(ausfuehrbarkeit.schwelle_b(), decimal.Decimal("0"))
        datei = self.home / "schwelle_b.json"
        with mock.patch.object(ausfuehrbarkeit, "SCHWELLE_B_DATEI", datei):
            self.assertIsNone(ausfuehrbarkeit.schwelle_b(), "fehlt")
            self.nein(self.anlegen(), "schwelle_b_fehlt")
            faelle = ["{", "", "[]", "\"0\"", json.dumps({"hinweis": "h"})]
            faelle += [json.dumps({"hinweis": "h", "eur": w}) for w in ("-1", "-0.01", "nan", "NaN", "sNaN", "inf", "-Infinity", "x", "", "1,5", "0 EUR")]
            faelle += [json.dumps({"hinweis": "h", "eur": w}) for w in (0, 0.0, 5, None, True, [], {})]
            for inhalt in faelle:
                with self.subTest(inhalt=inhalt):
                    datei.write_text(inhalt, encoding="utf-8")
                    self.assertIsNone(ausfuehrbarkeit.schwelle_b())
                    self.nein(self.anlegen(), "schwelle_b_fehlt")
            datei.write_bytes(b"\xff\xfe")
            self.assertIsNone(ausfuehrbarkeit.schwelle_b(), "unlesbar")
            datei.write_text(json.dumps({"hinweis": "h", "eur": "5"}), encoding="utf-8")
            self.assertEqual(ausfuehrbarkeit.schwelle_b(), decimal.Decimal("5"), "Gegenprobe")
            self.ok(self.anlegen(kosten="5"))
        self.assertEqual(ausfuehrbarkeit.SCHWELLE_B_DATEI.read_bytes(), ausgeliefert, "die ausgelieferte Datei ändert kein Test")


class Befehle(FirmaTest):
    def test_pruefbefehl_aus_dem_modell(self):
        sid = self.story_bereit(freigeben=False, pruefung="unittest")
        with kern.lesen() as db:
            zeile = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone())
            self.assertEqual(ausfuehrbarkeit.pruefbefehle(db, zeile, kern.modell()), [("unittest", ["python3", "-m", "unittest", "discover", "-s", "tests"])])
            m = {**kern.modell(), "platforms": {}}
            self.assertEqual(ausfuehrbarkeit.pruefbefehle(db, zeile, m), [("unittest", None)])


class AUS1Auswahl(unittest.TestCase):
    """S-887 (OPL-206): eine Auswahl `<pruefung>@<datei>` wird für das Nachschlagen abgetrennt."""

    def _befehle(self, name, ohne_auswahl_ok=True):
        m = {"platforms": {"pruefungen": [{"id": "org-plattform-pytest", "befehl": ["python3", "-m", "pytest"]}]}}
        with mock.patch.object(backlog, "_kriterien_aktuell", lambda db, sid: [{}]), \
                mock.patch.object(planung, "_pruefung_des_kriteriums", lambda k: name):
            return ausfuehrbarkeit.pruefbefehle(None, {"id": "S-0"}, m)

    def test_auswahl_auf_bekannte_grundpruefung_ist_keine_luecke(self):
        name = "org-plattform-pytest@tests/unit/test_x.py"
        self.assertEqual(self._befehle(name), [(name, ["python3", "-m", "pytest"])])

    def test_unbekannte_grundpruefung_mit_auswahl_bleibt_unklar(self):
        name = "unbekannt@tests/unit/test_x.py"
        self.assertEqual(self._befehle(name), [(name, None)])

    def test_ohne_auswahl_unveraendert(self):
        self.assertEqual(self._befehle("org-plattform-pytest"), [("org-plattform-pytest", ["python3", "-m", "pytest"])])
        self.assertEqual(self._befehle("unbekannt"), [("unbekannt", None)])


class Faelle(Basis):
    """S-465: die Fälle F1 bis F11 als Methoden. F10 (andere Rolle) besetzt mit dem echten Verb `backlog.story_besetzen` (S-459)
    um, nach dem Einschalten durch den Gründer; `test_f10_besetzen_aus` prüft den ausgeschalteten Fall (RS-25c)."""

    def test_f1(self):
        for argv, faehigkeit in ((["cp", "a", "b"], "datei_kopieren"), (["shasum", "a"], "pruefsumme")):
            self.befehl(argv, faehigkeit)
            self.assertEqual(self.luecken(), {faehigkeit})
            self.assertEqual(self.tore(), ["voraussetzung_offen"] * 3)

    def test_f2(self):
        self.befehl(["rm", "a"], "datei_loeschen")
        self.assertEqual(self.tore(), ["", "", ""])

    def test_f3(self):
        self.befehl(["./firma", "freigabe", "erteilen", "A-1"], "terminal_mensch")
        self.assertEqual(self.luecken(), {"terminal_mensch"})
        self.assertEqual(self.tor("planantrag"), "voraussetzung_offen")

    def test_f4(self):
        kern.konfiguration_setzen(probe="gesetzt")
        self.felder(aendert="go/text.md", faehigkeiten="fachreview_go", voraussetzungen="konfiguration:probe")
        m = kern.modell()
        m = {**m, "platforms": {**m["platforms"], "fachreviews": [{"id": "gofach", "produkt": "probe", "faehigkeit": "go_review", "pfade": ["go/*"],
                                                                  "quelle": "Probe"}]}}
        with kern.lesen() as db, self.assertRaises(kern.Verweigert) as fall:
            ausfuehrbarkeit.pruefen(db, self.p, "planantrag", m)
        self.assertEqual(fall.exception.grund, "voraussetzung_offen")
        self.assertIn("fachreview_go", [l["faehigkeit"] for l in fall.exception.daten["luecken"]])

    def test_f5(self):
        self.befehl(["shasum", "a"], "keine")
        self.assertEqual(self.tore(), ["faehigkeit_unbekannt"] * 3)

    def test_f6(self):
        self.ablage = False
        self.felder(aendert="go/text.md")
        self.assertEqual(self.luecken(), {"ablage_go"})
        self.assertEqual(self.tor("planantrag"), "voraussetzung_offen")

    def drei_schritte(self):
        kennungen = [self.ok(self.schritt(f"konfiguration:probe-{n}", zweck=f"Probe {n}"))["id"] for n in (1, 2, 3)]
        self.felder(voraussetzungen="; ".join(kennungen))
        return kennungen

    def test_f7(self):
        self.felder(voraussetzungen="AS-901; AS-902; AS-903")
        self.assertEqual([l["bezug"] for l in self.abgleich()], ["", "", ""])
        self.assertEqual(self.tor("planantrag"), "voraussetzung_offen")

    def test_f8(self):
        self.drei_schritte()
        self.teams_fertig(self.p)
        antrag = self.ok(self.beantragen())["id"]
        self.nein(self.erteilen(antrag), "voraussetzung_offen")

    def test_f9(self):
        for kennung in self.drei_schritte():
            self.abschliessen(kennung)
        kern.konfiguration_setzen(**{f"probe-{n}": "gesetzt" for n in (1, 2, 3)})  # der geprüfte Zustand liegt vor (G-25)
        self.teams_fertig(self.p)
        self.ok(self.erteilen(self.ok(self.beantragen())["id"]))

    def test_f10(self):
        self.befehl(["cp", "a", "b"], "datei_kopieren")
        with mock.patch.object(ausfuehrbarkeit, "darf_ausfuehren", lambda agent, text, m: agent == "a1-autor-2"):
            self.teams_fertig(self.p)
            antrag = self.ok(self.beantragen())["id"]
            self.nein(self.erteilen(antrag), "voraussetzung_offen")
            with self.als(None):  # RS-25c: das echte Verb (S-459), der Gründer schaltet es im eigenen Terminal ein
                self.ok(backlog.k9_einschalten_mensch("gruender", backlog.BESETZEN_SCHALTER, "Probe F10"))
            with self.als("a1-po"):
                self.ok(backlog.story_besetzen(self.sid, bauend="a1-autor-2"))
            self.assertEqual(self.letzter("backlog.story_besetzen")["daten"]["bauend"], "a1-autor-2")
            self.ok(self.erteilen(antrag))

    def test_f10_besetzen_aus(self):
        """RS-25c k2: ausgeschaltet verweigert das echte Verb, `bauend` bleibt, und erteilen bleibt bei voraussetzung_offen."""
        self.befehl(["cp", "a", "b"], "datei_kopieren")
        with mock.patch.object(ausfuehrbarkeit, "darf_ausfuehren", lambda agent, text, m: agent == "a1-autor-2"):
            self.teams_fertig(self.p)
            antrag = self.ok(self.beantragen())["id"]
            self.assertFalse(backlog.schalter_an(backlog.BESETZEN_SCHALTER))
            vorher = self.zeile()["bauend"]
            with self.als("a1-po"):
                self.nein(backlog.story_besetzen(self.sid, bauend="a1-autor-2"), "story_besetzen_aus")
            self.assertEqual(self.zeile()["bauend"], vorher)
            self.assertEqual(self.letzter("backlog.story_besetzen")["ergebnis"], "REFUSED")
            self.nein(self.erteilen(antrag), "voraussetzung_offen")

    def test_f11(self):
        self.befehl(["cp", "a", "b"], "datei_kopieren", voraussetzungen="A-900")
        with mock.patch.object(ausfuehrbarkeit, "RECHTE_ANTRAG_ARTEN", ("probe_recht",)):
            self.rechte_antrag("offen")
            self.assertEqual(self.tore(), ["", "", "voraussetzung_offen"])
            self.rechte_antrag("erteilt")
            with mock.patch.object(ausfuehrbarkeit, "darf_ausfuehren", return_value=True):
                self.assertEqual(self.tore(), ["", "", ""])


class NachFreigabe(Basis):
    DENIALS = [{"tool_name": "Bash", "tool_input": {"command": "cp geheim.txt ziel.txt"}}, {"tool_name": "Bash", "tool_input": {"command": "ls"}}, "?"]

    def setUp(self):
        super().setUp()
        with mock.patch.object(ausfuehrbarkeit, "pruefen"):
            self.teams_fertig(self.p)
            self.planung_freigeben(self.p)
        self.felder(faehigkeiten="datei_kopieren, datei_loeschen")

    def melden(self, lauf="L-900"):
        return self.ok(ausfuehrbarkeit.befund_melden(lauf, self.sid, ausfuehrbarkeit.verweigerte(self.DENIALS)))

    def nachrichten(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT an, inhalt FROM nachrichten WHERE inhalt LIKE 'k10_luecke_nach_freigabe%'")]

    def test_befund_an_den_architekten(self):
        self.assertEqual(self.melden()["befunde"], ["datei_kopieren"])
        self.melden()  # derselbe Lauf noch einmal: keine zweite Nachricht
        self.assertEqual([n["an"] for n in self.nachrichten()], ["unternehmensarchitekt"])
        self.assertEqual(self.letzter("planung.k10_luecke_nach_freigabe")["daten"],
                         {"story": self.sid, "lauf": "L-900", "faehigkeit": "datei_kopieren", "planung": self.p})
        self.assertNotIn("geheim.txt", json.dumps(self.nachrichten()) + kern.nachweis_pfad().read_text(encoding="utf-8"))

    def test_kein_befund(self):
        self.assertEqual(ausfuehrbarkeit.verweigerte([{"tool_name": "Bash", "tool_input": {"command": "echo cp"}}, {"tool_name": "Write"}]), [])
        self.assertEqual(ausfuehrbarkeit.verweigerte([{"tool_name": "WebFetch", "tool_input": {}}]), ["netz"])
        self.ok(ausfuehrbarkeit.befund_melden("L-901", self.sid, ["datei_loeschen", "netz"]))  # Ersatzweg; nicht genannt
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'beantragt'")
        self.melden("L-902")
        self.assertEqual(self.nachrichten(), [])

    def test_zuordnung_von_ablage_und_schluessel(self):
        with mock.patch.dict("os.environ", {"HOME": str(self.home / "nutzer")}):
            kern.konfiguration_setzen(ablage_go="~/ablage")
            for pfad in ("~/ablage/AS-1/x", str(self.home / "nutzer" / "ablage" / "x"), "nutzer/ablage/x"):
                for werkzeug in ("Write", "Edit"):
                    self.assertEqual(ausfuehrbarkeit.verweigerte([{"tool_name": werkzeug, "tool_input": {"file_path": pfad}}]), ["ablage_go"], pfad)
            self.assertEqual(ausfuehrbarkeit.verweigerte([{"tool_name": "Write", "tool_input": {"file_path": "~/anderswo/x"}}]), [])
        self.assertEqual(ausfuehrbarkeit.verweigerte([{"tool_name": "Read", "tool_input": {"file_path": "~/.coase-arbeitsplatz/x"}}]), ["schluessel"])


class ImLauf(LauferTest):
    """Der Weg über den Launcher: rohe Ausgabe, Buchung, Spalte `laeufe.verweigerte_faehigkeiten` und Befund."""

    def setUp(self):
        super().setUp()
        self.budget()
        self.sid = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET faehigkeiten = 'ablage_go, schluessel, datei_kopieren' WHERE id = ?", (self.sid,))
        self.ablage = "/private/" + "tmp/ablage-probe"  # einen solchen Pfad nimmt `sicherung.bereinigen` aus der Ausgabe
        kern.konfiguration_setzen(ablage_go=self.ablage)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, permission_denials=[
            {"tool_name": "Write", "tool_input": {"file_path": self.ablage + "/AS-1/x", "content": "INHALT"}},
            {"tool_name": "Read", "tool_input": {"file_path": "/Users/" + "probe/.coase-arbeitsplatz/x"}},
            {"tool_name": "Bash", "tool_input": {"command": "cp geheim.txt ziel.txt"}}]))

    def zeile(self, run):
        with kern.lesen() as db:
            return db.execute("SELECT * FROM laeufe WHERE run = ?", (run,)).fetchone()

    def befunde(self):
        with kern.lesen() as db:
            return [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE an = ? AND inhalt LIKE 'k10_luecke_nach_freigabe%'", (ARCHITEKT,))]

    def test_befund_aus_dem_lauf(self):
        daten = self.ok(launcher.lauf("a1-autor-1", "Tu etwas", story=self.sid))
        self.assertEqual(json.loads(self.zeile(daten["run"])["verweigerte_faehigkeiten"]), ["ablage_go", "datei_kopieren", "schluessel"])
        self.assertEqual(json.loads(self.zeile(daten["run"])["permission_denials"]), ["Write", "Read", "Bash"])
        self.assertEqual(len(self.befunde()), 3)
        text = kern.nachweis_pfad().read_text(encoding="utf-8") + json.dumps(self.befunde())
        for teil in ("geheim.txt", "INHALT", "ablage-probe"):
            self.assertNotIn(teil, text)
        self.assertNotIn("ablage-probe", (kern.laufzeit() / "laeufe" / daten["run"] / "ergebnis.json").read_text(encoding="utf-8"))

    def test_fehler_beim_zuordnen_aendert_die_buchung_nicht(self):
        with mock.patch.object(ausfuehrbarkeit, "_ablage_pfad", side_effect=ValueError("unlesbar")):
            daten = self.ok(launcher.lauf("a1-autor-1", "Tu etwas", story=self.sid))
        self.assertTrue(daten["gebucht"])
        self.assertEqual((self.zeile(daten["run"])["kosten_usd"], self.befunde()), (falsches_claude.ERFOLG["total_cost_usd"], []))
        eintrag = self.letzter("launcher.k10_befund")
        self.assertEqual((eintrag["ergebnis"], eintrag["daten"]["run"], eintrag["daten"]["grund"]), ("REFUSED", daten["run"], "interner_fehler:ValueError"))
        self.assertNotIn("unlesbar", json.dumps(eintrag))

    def test_unlesbare_ausgabe_ist_kein_fehler_der_zuordnung(self):
        with mock.patch.object(ausfuehrbarkeit, "verweigerte") as zuordnen:
            for ausgabe in ("", "kein JSON", "{"):
                with self.subTest(ausgabe=ausgabe):
                    launcher._k10_befund("L-900", self.sid, ausgabe)
        zuordnen.assert_not_called()
        self.assertIsNone(self.letzter("launcher.k10_befund"))


class InfraRueckgabe(Basis):
    """A-04, X-01. Die Mechanik (Hindernis, blockiert) haben S-467 und S-734 gebaut, beide erledigt: Der Knoten `test_a04_infra_keine_rotation` ist grün,
    ohne Überspringen und ohne Stub (plattformen/CHANGELOG.md, Eintrag S-467). Die Methode heißt nicht `test_…`, in den unittest-Suiten läuft sie nicht."""

    def a04_infra_keine_rotation(self):
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        self.story_gezogen("a1-autor-1", self.sid)
        with self.als("a1-autor-1"):
            self.ok(aussen.aussenschritt_anlegen("werkzeug", self.sid, "Zugang herstellen", "Zugang", wirkung="keine"))
        runde = self.zeile()["runde"]
        with self.als("a1-autor-1"):
            self.ok(backlog.zurueckgeben(self.sid, "Zugang fehlt", art="infra", ursache="infrastruktur"))
        self.assertEqual((self.zeile()["status"], self.zeile()["runde"]), ("blockiert", runde))
        with self.als("a1-autor-2"):  # keine Weitergabe an einen anderen T-UT
            self.nein(backlog.ziehen(self.sid))


def _rot_verweise(text):
    """Sätze, die den Knoten mit S-467 und S-734 als rot bezeichnen (RS-25a); `rotation` zählt nicht."""
    saetze = re.split(r"(?<=[.!?])\s+", " ".join(text.split()))
    return [s for s in saetze if re.search(r"\brot\b", s, re.IGNORECASE) and "S-467" in s and "S-734" in s]


class RotVerweis(unittest.TestCase):
    """RS-25a (F-164): S-467 und S-734 sind gebaut, der Knoten test_a04_infra_keine_rotation ist grün; Docstring und Doku sagen das."""

    def test_rs25a_infrarueckgabe_ohne_rot_verweis(self):
        doc = InfraRueckgabe.__doc__
        self.assertEqual(_rot_verweise(doc), [])
        self.assertIsNone(re.search(r"\brot\b[^.]*\bbis\b[^.]*S-467[^.]*S-734", " ".join(doc.split()), re.IGNORECASE))
        for teil in ("S-467", "S-734", "grün"):
            self.assertIn(teil, doc)


def _laufen(klasse, methode):
    ergebnis = unittest.TestResult()
    klasse(methode).run(ergebnis)
    assert ergebnis.testsRun == 1 and ergebnis.wasSuccessful(), ergebnis.errors + ergebnis.failures


if pytest is not None:
    @pytest.mark.parametrize("fall", [f"F{n}" for n in range(1, 12)])
    def test_fall(fall):
        _laufen(Faelle, "test_" + fall.lower())

    def test_k10_luecke_nach_freigabe():
        _laufen(NachFreigabe, "test_befund_an_den_architekten")

    def test_a04_infra_keine_rotation():
        _laufen(InfraRueckgabe, "a04_infra_keine_rotation")
