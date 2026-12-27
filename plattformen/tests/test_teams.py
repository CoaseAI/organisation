"""Eintrag 049: Teams im Laufbetrieb. Richtung Gruender (2026-11-09): „gerne das neue Team in der Einheit für den Webauftritt einstellen“.

Ein Team mit eigenem T-PO und T-AM entsteht ohne Gerüst: das Einheiten-Tandem oder der Architekt mit `team_anlegen`, Gruender und das Sparring im eigenen
Terminal mit `./firma team anlegen`. Es liegt unter `laufzeit/overlay/teams/`, `kern.modell()` mischt es ein. Hier heißt es A2, in der Firma etwa M2."""
import contextlib
import io
import json
from unittest import mock

from hilfe import FirmaTest, kleines_modell, schreibe_json

import austausch
import backlog
import cli
import controlling
import dashboard
import fachreview
import hr
import kern
import planung
import profile

BESETZUNG = [
    {"rolle": "Gestaltung", "faehigkeiten": ["gestaltung", "marke"], "committet": True},
    {"rolle": "Texte", "faehigkeiten": ["texte_en"], "committet": True},
    {"rolle": "Fakten", "faehigkeiten": ["aussagen_pruefen"], "committet": False},
]
MANDAT = "Ihr baut den Webauftritt. Jede Aussage braucht einen Beleg."
FREMDER_PFAD = "/Users" + "/jemand/notiz.md"  # zusammengesetzt, damit die Quelle selbst keinen Pfad trägt


def team(id="A2", einheit="A", besetzung=None, **rest):
    return hr.team_anlegen(id, einheit, rest.pop("zweck", "Webauftritt der Firma"), rest.pop("mandat_text", MANDAT), BESETZUNG if besetzung is None else besetzung, **rest)


def einstellen(id, rolle, faehigkeiten, werkzeuge, team="A2", einheit="A"):
    return hr.agent_anlegen(id, einheit, "Du schreibst.", {"rolle": rolle, "verortung": f"{einheit}/{team}/K4"}, werkzeuge, "Texte schreiben", team=team, faehigkeiten=faehigkeiten)


class TeamTest(FirmaTest):
    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 50))
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "Q", "weiterentwicklung", 50))

    def overlay(self, name):
        return self.home / "laufzeit" / "overlay" / name

    def dateien_von(self, kennung):
        return [self.overlay(f"{kennung}.json"), self.home / ".claude" / "agents" / f"{kennung}.md", self.home / "laufzeit" / "mcp" / f"{kennung}.json"]


class Modell(TeamTest):
    def test_overlay_team_landet_im_modell(self):
        kern.json_schreiben(self.overlay("teams/A2.json"), {"id": "A2", "unit": "A", "po_agent": "a2-po", "teamcoach_agent": "a2-teamcoach", "umsetzung": [],
                                                          "besetzung": BESETZUNG, "status": "aktiv", "quelle": "laufzeit"})
        for kennung, kette in (("a2-po", "K2"), ("a2-teamcoach", "K5A"), ("a2-texte-1", "K4")):
            kern.json_schreiben(self.overlay(f"{kennung}.json"), {"id": kennung, "team": "A2", "unit": "A", "chain_link": kette, "status": "aktiv"})
        m = kern.modell()
        self.assertEqual(m["teams"]["A2"]["quelle"], "laufzeit")
        self.assertEqual(m["units"]["A"]["teams"], ["A1", "A2"])
        self.assertEqual(m["teams"]["A2"]["umsetzung"], ["a2-texte-1"], "T-PO und T-AM nicht unter den Umsetzern")
        self.assertEqual(kern.team_von("a2-po", m), "A2")
        self.assertTrue(kern.ist_team_po("a2-po", "A2", m))
        self.assertEqual(m["laufzeit_konflikte"], [])

    def test_bei_gleicher_kennung_gewinnt_das_modell(self):
        kern.json_schreiben(self.overlay("teams/A1.json"), {"id": "A1", "unit": "A", "po_agent": "fremd", "teamcoach_agent": "fremd", "umsetzung": [], "quelle": "laufzeit"})
        m = kern.modell()
        self.assertEqual(m["teams"]["A1"]["po_agent"], "a1-po")
        self.assertIn("team_doppelt:A1", m["laufzeit_konflikte"])
        self.assertEqual(m["units"]["A"]["teams"], ["A1"])


class Anlegen(TeamTest):
    def test_tandem_gruendet_ein_team(self):
        with self.als("einheit-a-po"):
            daten = self.ok(team())
        self.assertEqual((daten["id"], daten["po"], daten["am"], daten["offen"]), ("A2", "a2-po", "a2-teamcoach", ["Gestaltung", "Texte", "Fakten"]))
        datei = json.loads(self.overlay("teams/A2.json").read_text(encoding="utf-8"))
        self.assertEqual((datei["unit"], datei["po_agent"], datei["teamcoach_agent"], datei["quelle"], datei["erbauer"], datei["status"]),
                         ("A", "a2-po", "a2-teamcoach", "laufzeit", "einheit-a-po", "aktiv"))
        self.assertEqual(datei["besetzung"], BESETZUNG)
        for kennung, blueprint, kette, werkzeuge in (("a2-po", "team-po@0.1", "K2", "fuehrung"), ("a2-teamcoach", "team-teamcoach@0.1", "K5A", "pruefung_team")):
            with self.subTest(agent=kennung):
                overlay = json.loads(self.overlay(f"{kennung}.json").read_text(encoding="utf-8"))
                self.assertEqual((overlay["blueprint"], overlay["chain_link"], overlay["team"], overlay["mandat_text"]), (blueprint, kette, "A2", MANDAT))
                self.assertFalse({"rechte", "werkzeuge", "modell"} & set(overlay), "Rolle und Rechte nur aus dem Blueprint des Repos")
                text = (self.home / ".claude" / "agents" / f"{kennung}.md").read_text(encoding="utf-8")
                self.assertIn(f"name: {kennung}\n", text)
                self.assertIn(MANDAT, text)
                mcp = json.loads((self.home / "laufzeit" / "mcp" / f"{kennung}.json").read_text(encoding="utf-8"))
                self.assertEqual(sorted(mcp["mcpServers"]), sorted(profile.plattformen(werkzeuge)))
                m = kern.modell()
                self.assertEqual(kern.profil_von(m["agents"][kennung], m), werkzeuge)
                self.assertEqual(text, profile.agentendatei(m["agents"][kennung], kern.blueprint_von(m["agents"][kennung], m), m), "Erzeugen schreibt dieselbe Datei")
        m = kern.modell()
        self.assertTrue(kern.ist_team_po("a2-po", "A2", m))
        self.assertTrue(kern.ist_team_am("a2-teamcoach", "A2", m))
        self.assertEqual(m["teams"]["A2"]["umsetzung"], [])
        with kern.lesen() as db:
            posten = [(z["agent"], z["einheit"], z["topf"], z["von"]) for z in db.execute("SELECT * FROM struktur_posten ORDER BY rowid")]
        self.assertEqual(posten, [("a2-po", "A", "weiterentwicklung", "einheit-a-po"), ("a2-teamcoach", "A", "weiterentwicklung", "einheit-a-po")])
        self.assertEqual(self.letzter("hr.team_anlegen")["daten"], {"id": "A2", "einheit": "A", "po": "a2-po", "am": "a2-teamcoach", "rollen": ["Gestaltung", "Texte", "Fakten"]})

    def test_architekt_und_faehigkeit_des_t_am(self):
        with self.als_sitzung("unternehmensarchitekt"):  # B3: in der Session mit Gruender wie in 049; im Lauf nur mit Auftrag (ArchitektImLauf)
            self.ok(team(id="Q7", einheit="Q", am_faehigkeiten=["aussagen_pruefen"]))
        m = kern.modell()
        self.assertTrue(fachreview.kann("q7-teamcoach", "aussagen_pruefen", m))
        self.assertEqual(m["agents"]["q7-teamcoach"]["unit"], "Q")
        self.assertIn("Q7", m["units"]["Q"]["teams"])

    def test_verweigert_ohne_reste(self):
        for agent in ("a1-po", "a1-teamcoach", "a1-autor-1", "stabs-agent", "qs-pruefer-1"):
            with self.als(agent):
                self.nein(team(), "nur_tandem_oder_architekt")
        with self.als("einheit-q-po"):
            self.nein(team(), "ausserhalb_einheit")
        with self.als("unternehmensarchitekt"):
            self.nein(team(id="X2", einheit="X"), "einheit_unbekannt")
        zu_viele = [{"rolle": f"R{n}", "faehigkeiten": ["f"], "committet": True} for n in range(8)]
        with self.als("einheit-a-po"):
            for kennung in ("A", "Q2", "A123", "a2", "A2x", "../A2"):
                self.nein(team(id=kennung), "team_id_ungueltig")
            self.nein(team(id="A1"), "team_vergeben")
            self.nein(team(zweck=" "), "pflichtfeld_leer:zweck")
            self.nein(team(mandat_text=""), "pflichtfeld_leer:mandat_text")
            self.nein(team(besetzung=[]), "besetzung_fehlt")
            for kaputt in ([{"rolle": "X"}], [{"rolle": " ", "faehigkeiten": ["f"], "committet": True}], [{"rolle": "X", "faehigkeiten": [], "committet": True}],
                           [{"rolle": "X", "faehigkeiten": ["f"], "committet": "ja"}], ["X"]):
                with self.subTest(besetzung=kaputt):
                    self.nein(team(besetzung=kaputt), "besetzung_ungueltig")
            self.nein(team(besetzung=[BESETZUNG[0], dict(BESETZUNG[1], rolle="Gestaltung")]), "rolle_doppelt")
            self.nein(team(besetzung=zu_viele), "besetzung_zu_gross")
            self.nein(team(besetzung=[dict(BESETZUNG[0], faehigkeiten=["a b"])]), "faehigkeit_ungueltig")
            self.nein(team(am_faehigkeiten=["../x"]), "faehigkeit_ungueltig")
            self.ok(einstellen("a2-po", "Autor", [], "umsetzung_text", team="A1"))
            self.nein(team(), "id_vergeben")
        self.assertFalse(self.overlay("teams/A2.json").exists())
        self.assertFalse((self.home / ".claude" / "agents" / "a2-teamcoach.md").exists())
        self.assertEqual([e["ergebnis"] for e in self.kette() if e["art"] == "hr.team_anlegen"], ["REFUSED"] * 27, "jede Weigerung steht in der Kette, keine Wirkung")

    def test_budget_und_grenze(self):
        self.lauf_buchen("r1", agent="a1-autor-1", topf="weiterentwicklung", kosten=100)
        with self.als("einheit-a-po"):
            self.nein(team(), "budget")
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 500))
        with mock.patch.object(hr, "TEAMS_LAUFZEIT_MAX", 1), self.als("einheit-a-po"):
            self.ok(team())
            self.nein(team(id="A3"), "teams_grenze")
        self.assertFalse(self.overlay("teams/A3.json").exists())

    def test_fehler_beim_schreiben_laesst_nichts_zurueck(self):
        """Dateien rollen nicht mit der Datenbank zurück (SCHNITTSTELLEN.md, Grenzen). Der Helfer entfernt, was er eben geschrieben hat."""
        echt = profile.agentendatei
        aufrufe = []

        def kaputt(*argumente):
            aufrufe.append(1)
            if len(aufrufe) == 2:
                raise OSError("Platte voll")
            return echt(*argumente)

        with mock.patch.object(profile, "agentendatei", side_effect=kaputt), self.als("einheit-a-po"):
            self.nein(team(), "interner_fehler:OSError")
        for kennung in ("a2-po", "a2-teamcoach"):
            for datei in self.dateien_von(kennung):
                self.assertFalse(datei.exists(), datei.name)
        self.assertFalse(self.overlay("teams/A2.json").exists())
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM struktur_posten").fetchone()[0], 0)
        self.assertNotIn("A2", kern.modell()["teams"])


class Besetzung(TeamTest):
    def setUp(self):
        super().setUp()
        with self.als("einheit-a-po"):
            self.ok(team())

    def test_einstellen_nur_in_offene_rollen(self):
        with self.als("einheit-a-po"):
            self.nein(hr.agent_anlegen("a2-x", "A", "M", {"verortung": "A/A2/K4"}, "umsetzung_code", "Z", team="A2"), "rolle_fehlt")
            self.nein(einstellen("a2-x", "Vertrieb", ["texte_en"], "umsetzung_code"), "rolle_nicht_im_team")
            self.nein(einstellen("a2-x", "Texte", ["seo"], "umsetzung_code"), "faehigkeiten_fehlen")
            self.nein(einstellen("a2-x", "Texte", ["texte_en"], "umsetzung_text"), "profil_passt_nicht_zur_rolle")
            self.ok(einstellen("a2-texte-1", "Texte", ["texte_en", "seo"], "umsetzung_code"))
            self.nein(einstellen("a2-texte-2", "Texte", ["texte_en"], "umsetzung_code"), "rolle_besetzt")
            self.ok(einstellen("a2-fakten-1", "Fakten", ["aussagen_pruefen"], "umsetzung_text"))
            self.ok(hr.agent_archivieren("a2-texte-1", "anders besetzt"))
            self.ok(einstellen("a2-texte-2", "Texte", ["texte_en"], "umsetzung_code"))
        m = kern.modell()
        self.assertEqual(m["teams"]["A2"]["umsetzung"], ["a2-fakten-1", "a2-texte-2"])
        for datei in self.dateien_von("a2-texte-2"):
            self.assertTrue(datei.exists(), f"{datei.name}: Ohne MCP-Datei meldete erzeugen --pruefen mcp_fehlt")

    def test_feature_erst_mit_besetztem_team(self):
        ziel = self.ziel_bereit()
        self.planung_offen()
        with self.als("einheit-a-po"):
            self.nein(backlog.eintrag_anlegen("feature", "Seiten", "Kunden", "Nutzen", "Lücke", "hoch", parent=ziel, etappe="1", teams=["A2"]), "team_unvollstaendig")
            self.ok(einstellen("a2-texte-1", "Texte", ["texte_en"], "umsetzung_code"))
            self.ok(backlog.eintrag_anlegen("feature", "Seiten", "Kunden", "Nutzen", "Lücke", "hoch", parent=ziel, etappe="1", teams=["A2"]))
        m = kern.modell()
        self.assertTrue(planung._team_besetzt(m["teams"]["A2"], m))

    def test_plan_dashboard_bericht_und_liste(self):
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 50))
        with self.als("einheit-a-po"):
            self.ok(controlling.plan_setzen("team", "A2", "betrieb", 10))
            self.ok(einstellen("a2-texte-1", "Texte", ["texte_en"], "umsetzung_code"))
        self.assertIn("A2 (Laufbetrieb)", dashboard.einheit("A"))
        self.ok(austausch.bericht())
        kennzahlen = (kern.laufzeit() / "bericht" / "kennzahlen.md").read_text(encoding="utf-8")
        self.assertIn("A2", kennzahlen)
        self.assertNotIn("Webauftritt", kennzahlen, "Nur Kennungen gehen an die Grundstruktur, kein Zweck und kein Mandat")
        with self.als("a1-po"):
            daten = self.ok(hr.teams_liste(einheit="A"))
        teams = {t["id"]: t for t in daten["teams"]}
        self.assertEqual((teams["A1"]["quelle"], teams["A2"]["quelle"]), ("modell", "laufzeit"))
        self.assertEqual(teams["A2"]["ist"], {"Texte": "a2-texte-1"})
        self.assertEqual(teams["A2"]["offen"], ["Gestaltung", "Fakten"])
        self.assertEqual([r["rolle"] for r in teams["A2"]["besetzung"]], ["Gestaltung", "Texte", "Fakten"])
        with self.als("fremd"):
            self.nein(hr.teams_liste(), "unbekannte_identitaet")


class Mensch(FirmaTest):
    """Gruender und das Sparring im eigenen Terminal: ohne Topf, ohne Grenze, Posten auf mensch:<name>."""

    def rufe(self, *argumente, mensch=True):
        ausgabe = io.StringIO()
        with (self.als(None) if mensch else contextlib.nullcontext()), contextlib.redirect_stdout(ausgabe):
            code = cli.main(list(argumente))
        return code, ausgabe.getvalue()

    def test_team_anlegen_und_einstellen(self):
        code, text = self.rufe("team", "anlegen", "A2", "--einheit", "A", "--zweck", "Webauftritt", "--mandat", f"Mandat, Notiz unter {FREMDER_PFAD}",
                               "--rolle", "Texte|texte_en|commit", "--rolle", "Fakten|aussagen_pruefen|text", "--am-faehigkeit", "aussagen_pruefen", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        datei = json.loads((self.home / "laufzeit" / "overlay" / "teams" / "A2.json").read_text(encoding="utf-8"))
        self.assertEqual(datei["erbauer"], "mensch:gruender")
        self.assertNotIn(FREMDER_PFAD, datei["mandat_text"])
        self.assertEqual(datei["besetzung"], [{"rolle": "Texte", "faehigkeiten": ["texte_en"], "committet": True},
                                              {"rolle": "Fakten", "faehigkeiten": ["aussagen_pruefen"], "committet": False}])
        self.assertEqual(self.letzter("hr.team_anlegen")["agent"], "mensch:gruender")
        code, text = self.rufe("team", "einstellen", "a2-texte-1", "--team", "A2", "--rolle", "Texte", "--zweck", "Texte schreiben", "--mandat", "Du schreibst englische Texte.",
                               "--faehigkeit", "texte_en", "--erfahrung", "6", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        overlay = json.loads((self.home / "laufzeit" / "overlay" / "a2-texte-1.json").read_text(encoding="utf-8"))
        self.assertEqual((overlay["werkzeuge"], overlay["unit"], overlay["erbauer"], overlay["rechte"]), ("umsetzung_code", "A", "mensch:gruender", []), "Ohne --werkzeuge das Profil der Rolle")
        self.assertEqual(overlay["profil"], {"rolle": "Texte", "verortung": "A/A2/K4", "erfahrung_jahre": 6})
        self.assertEqual(self.letzter("hr.agent_anlegen")["agent"], "mensch:gruender")
        with kern.lesen() as db:
            self.assertEqual({z["von"] for z in db.execute("SELECT von FROM struktur_posten")}, {"mensch:gruender"})
        self.assertEqual(self.rufe("team", "einstellen", "a2-texte-2", "--team", "A2", "--rolle", "Texte", "--zweck", "Z", "--mandat", "M", "--faehigkeit", "texte_en",
                                   "--mensch", "gruender")[0], 1)
        code, text = self.rufe("team", "einstellen", "a1-neu", "--team", "A1", "--rolle", "Autor", "--zweck", "Z", "--mandat", "M", "--werkzeuge", "umsetzung_text", "--mensch", "sparring")
        self.assertEqual(code, 0, text)

    def test_team_anlegen_ohne_mandat_und_rolle_nutzt_standardvorlage(self):
        """S-1240 (F-318 k1): Ohne --mandat und --rolle gründet der Befehl über die Standardvorlage, kein REFUSED."""
        code, text = self.rufe("team", "anlegen", "A2", "--einheit", "A", "--zweck", "Webauftritt", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertNotIn("REFUSED", text)
        datei = json.loads((self.home / "laufzeit" / "overlay" / "teams" / "A2.json").read_text(encoding="utf-8"))
        self.assertEqual(datei["mandat_text"], hr.STANDARD_MANDAT)
        self.assertEqual([r["rolle"] for r in datei["besetzung"]], [r["rolle"] for r in hr.STANDARD_BESETZUNG])
        m = kern.modell()
        self.assertEqual((m["agents"]["a2-po"]["chain_link"], m["agents"]["a2-teamcoach"]["chain_link"]), ("K2", "K5A"))
        self.assertTrue(set(hr.STANDARD_AM_FAEHIGKEITEN) <= set(m["agents"]["a2-teamcoach"]["faehigkeiten"]))

    def test_nur_mensch(self):
        self.nein(hr.team_anlegen_mensch("gruender", "A2", "A", "Z", "M", BESETZUNG), "nur_mensch_im_eigenen_terminal")
        self.nein(hr.agent_anlegen_mensch("gruender", "a2-x", "A1", "Autor", "Z", "M", werkzeuge="umsetzung_text"), "nur_mensch_im_eigenen_terminal")
        code, text = self.rufe("team", "anlegen", "A2", "--einheit", "A", "--zweck", "Z", "--mandat", "M", "--rolle", "Texte|texte_en|commit", "--mensch", "gruender", mensch=False)
        self.assertEqual(code, 1)
        self.assertIn("REFUSED nur_mensch_im_eigenen_terminal", text)
        with self.als(None):
            self.nein(hr.team_anlegen_mensch("jemand", "A2", "A", "Z", "M", BESETZUNG), "kein_mensch")
            self.nein(hr.agent_anlegen_mensch("gruender", "x-1", "X9", "Autor", "Z", "M", werkzeuge="umsetzung_text"), "team_unbekannt")
            self.nein(hr.agent_anlegen_mensch("gruender", "x-1", "A1", "Autor", "Z", "M"), "profil_nicht_anlegbar")
            self.nein(hr.agent_anlegen_mensch("gruender", "x-1", "A1", "Autor", "Z", "M", werkzeuge="fuehrung"), "profil_nicht_anlegbar")
        self.assertEqual(self.rufe("team", "anlegen", "A2", "--einheit", "A", "--zweck", "Z", "--mandat", "M", "--rolle", "Texte|texte_en|vielleicht")[0], 1)
        self.assertFalse((self.home / "laufzeit" / "overlay" / "teams" / "A2.json").exists())


# --- Prüfung zu 049 -----------------------------------------------------------

TEXTE = [{"rolle": "Texte", "faehigkeiten": ["texte_en"], "committet": True}]
REGEL = {"id": "aussagen", "produkt": "web", "faehigkeit": "aussagen_pruefen", "pfade": ["seiten/*"], "quelle": "Register der Firma"}


class Ergaenzen(TeamTest):
    """Befunde 2 und 7: Besetzung und T-AM standen nach dem Gründen fest. Fehlte einer Regel die Fähigkeit im Team, wartete jede Story auf ein Fachreview,
    und die Meldung des Takts nannte Wege, die verweigerten. `./firma team ergaenzen` gibt einem Team aus dem Laufbetrieb Rollen und Fähigkeiten des T-AM."""

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(hr.team_anlegen_mensch("gruender", "A2", "A", "Web", "Mandat", TEXTE))
            self.ok(hr.agent_anlegen_mensch("gruender", "a2-texte-1", "A2", "Texte", "Z", "M", ["texte_en"]))

    def test_meldung_fuehrt_zum_weg_der_traegt(self):
        m = kern.modell()
        text = fachreview.meldung_ohne_pruefer("A2", "aussagen_pruefen", REGEL, "S-1", m)
        self.assertIn("./firma team ergaenzen A2 --rolle \"<Rolle>|aussagen_pruefen|text\"", text)
        self.assertIn("./firma team ergaenzen A2 --am-faehigkeit aussagen_pruefen", text)
        self.assertNotIn("agent_anlegen", text, "Ohne offene Rolle mit der Fähigkeit verweigert agent_anlegen")
        with self.als(None):
            daten = self.ok(hr.team_ergaenzen_mensch("gruender", "A2", [{"rolle": "Fakten", "faehigkeiten": ["aussagen_pruefen"], "committet": False}]))
        self.assertEqual((daten["rollen"], daten["offen"]), (["Fakten"], ["Fakten"]))
        text = fachreview.meldung_ohne_pruefer("A2", "aussagen_pruefen", REGEL, "S-1", kern.modell())
        self.assertIn("--rolle \"Fakten\" --faehigkeit aussagen_pruefen", text)
        with self.als(None):
            self.ok(hr.agent_anlegen_mensch("gruender", "a2-fakten-1", "A2", "Fakten", "Z", "M", ["aussagen_pruefen"]))
        self.assertEqual(fachreview.faehige("A2", "aussagen_pruefen", kern.modell()), ["a2-fakten-1"])
        self.assertEqual(self.letzter("hr.team_ergaenzen")["daten"], {"id": "A2", "rollen": ["Fakten"], "am_faehigkeiten": [], "produkte": []})
        self.assertIn("--werkzeuge umsetzung_code", fachreview.meldung_ohne_pruefer("A1", "aussagen_pruefen", REGEL, "S-1", kern.modell()),
                      "Teams ohne Besetzung: ohne --werkzeuge verweigert ./firma team einstellen")

    def test_faehigkeit_beim_t_am_und_cli(self):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(["team", "ergaenzen", "A2", "--am-faehigkeit", "aussagen_pruefen", "--mensch", "sparring"])
        self.assertEqual(code, 0, ausgabe.getvalue())
        m = kern.modell()
        self.assertEqual(fachreview.faehige("A2", "aussagen_pruefen", m), ["a2-teamcoach"])
        self.assertEqual(self.letzter("hr.team_ergaenzen")["agent"], "mensch:sparring")
        text = (self.home / ".claude" / "agents" / "a2-teamcoach.md").read_text(encoding="utf-8")
        self.assertEqual(text, profile.agentendatei(m["agents"]["a2-teamcoach"], kern.blueprint_von(m["agents"]["a2-teamcoach"], m), m))

    def test_verweigerungen_und_rueckbau(self):
        fakten = [{"rolle": "Fakten", "faehigkeiten": ["aussagen_pruefen"], "committet": False}]
        self.nein(hr.team_ergaenzen_mensch("gruender", "A2", fakten), "nur_mensch_im_eigenen_terminal")
        vorher = (self.overlay("teams/A2.json").read_text(encoding="utf-8"), self.overlay("a2-teamcoach.json").read_text(encoding="utf-8"))
        with self.als(None):
            self.nein(hr.team_ergaenzen_mensch("jemand", "A2", fakten), "kein_mensch")
            self.nein(hr.team_ergaenzen_mensch("gruender", "A9", fakten), "team_unbekannt")
            self.nein(hr.team_ergaenzen_mensch("gruender", "A1", fakten), "team_aus_dem_modell")
            self.nein(hr.team_ergaenzen_mensch("gruender", "A2"), "nichts_zu_aendern")
            self.nein(hr.team_ergaenzen_mensch("gruender", "A2", TEXTE), "rolle_doppelt")
            self.nein(hr.team_ergaenzen_mensch("gruender", "A2", [dict(fakten[0], rolle=f"R{n}") for n in range(7)]), "besetzung_zu_gross")
            self.nein(hr.team_ergaenzen_mensch("gruender", "A2", am_faehigkeiten=["a b"]), "faehigkeit_ungueltig")
            self.nein(hr.team_ergaenzen_mensch("gruender", "A2", produkte=["gibt-es-nicht"]), "produkt_unbekannt")
            with mock.patch.object(kern, "nachweis", side_effect=OSError("Platte voll")):
                self.nein(hr.team_ergaenzen_mensch("gruender", "A2", fakten, ["aussagen_pruefen"]), "interner_fehler:OSError")
        self.assertEqual((self.overlay("teams/A2.json").read_text(encoding="utf-8"), self.overlay("a2-teamcoach.json").read_text(encoding="utf-8")), vorher)


class Konkurrenz(TeamTest):
    """Befund 3: Prüfungen vor `BEGIN IMMEDIATE`. Zwei Läufe, die gleichzeitig prüfen, sähen beide eine freie Kennung. Hier gründet der zweite Lauf, während der
    erste schon geprüft hat und auf die Transaktion wartet."""

    def mit_konkurrenz(self, wer, aufruf):
        echt, erster = kern.transaktion, []

        @contextlib.contextmanager
        def transaktion():
            if not erster:
                erster.append(1)
                with self.als(wer):
                    self.ok(aufruf())
            with echt() as db:
                yield db

        return mock.patch.object(kern, "transaktion", transaktion)

    def test_zwei_gruendungen_derselben_kennung(self):
        with self.mit_konkurrenz("einheit-a-teamcoach", lambda: team(zweck="Web zwei")), self.als("einheit-a-po"):
            self.nein(team(), "team_vergeben")
        datei = json.loads(self.overlay("teams/A2.json").read_text(encoding="utf-8"))
        self.assertEqual((datei["zweck"], datei["erbauer"]), ("Web zwei", "einheit-a-teamcoach"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM struktur_posten").fetchone()[0], 2)
        self.assertEqual([e["ergebnis"] for e in self.kette() if e["art"] == "hr.team_anlegen"], ["DECIDED", "REFUSED"])
        for kennung in ("a2-po", "a2-teamcoach"):
            for pfad in self.dateien_von(kennung):
                self.assertTrue(pfad.exists(), pfad.name)

    def test_grenze_je_einheit_gilt_auch_im_rennen(self):
        with mock.patch.object(hr, "TEAMS_LAUFZEIT_MAX", 1):
            with self.mit_konkurrenz("einheit-a-teamcoach", lambda: team(id="A3")), self.als("einheit-a-po"):
                self.nein(team(), "teams_grenze")
        self.assertFalse(self.overlay("teams/A2.json").exists())

    def test_eine_rolle_ein_agent_auch_im_rennen(self):
        with self.als("einheit-a-po"):
            self.ok(team())
        with self.mit_konkurrenz("einheit-a-teamcoach", lambda: einstellen("a2-texte-1", "Texte", ["texte_en"], "umsetzung_code")), self.als("einheit-a-po"):
            self.nein(einstellen("a2-texte-2", "Texte", ["texte_en"], "umsetzung_code"), "rolle_besetzt")
        with self.mit_konkurrenz("einheit-a-teamcoach", lambda: einstellen("a2-fakten-1", "Fakten", ["aussagen_pruefen"], "umsetzung_text")), self.als("einheit-a-po"):
            self.nein(einstellen("a2-fakten-1", "Gestaltung", ["gestaltung", "marke"], "umsetzung_code"), "id_vergeben")
        self.assertEqual(hr.besetzung_ist("A2", kern.modell()), {"Texte": "a2-texte-1", "Fakten": "a2-fakten-1"})


class Rollen(TeamTest):
    """Befunde 11, 15 und 17: Rolle ohne Rand, und auf dem Weg für Menschen die offenen Rollen statt `profil_nicht_anlegbar`."""

    def test_rolle_mit_leerzeichen_besetzt_die_rolle(self):
        with self.als("einheit-a-po"):
            self.ok(team())
            self.ok(einstellen("a2-t1", "Texte ", ["texte_en"], "umsetzung_code"))
            self.nein(einstellen("a2-t2", "Texte", ["texte_en"], "umsetzung_code"), "rolle_besetzt")
        self.assertEqual(json.loads(self.overlay("a2-t1.json").read_text(encoding="utf-8"))["profil"]["rolle"], "Texte")
        self.assertEqual(hr.besetzung_ist("A2", kern.modell()), {"Texte": "a2-t1"})

    def test_mensch_mit_falscher_oder_ohne_rolle(self):
        with self.als(None):
            self.ok(hr.team_anlegen_mensch("gruender", "A2", "A", "Web", "Mandat", TEXTE))
            antwort = self.nein(hr.agent_anlegen_mensch("gruender", "a2-x", "A2", "Text", "Z", "M", ["texte_en"]), "rolle_nicht_im_team")
            self.assertEqual(antwort["daten"]["erlaubt"], ["Texte"])
            antwort = self.nein(hr.agent_anlegen_mensch("gruender", "a2-x", "A2", "", "Z", "M", ["texte_en"]), "rolle_fehlt")
            self.assertEqual(antwort["daten"]["erlaubt"], ["Texte"])


class ProdukteDesTeams(TeamTest):
    """Befund 10: Ein Produkt des Teams muss es geben. Ein Tippfehler sperrte jeden Arbeitsbaum des Teams, ohne dass `./firma pruefen` es sah."""

    def test_unbekanntes_produkt_verweigert_und_pruefen_meldet_es(self):
        with self.als(None):
            self.nein(hr.team_anlegen_mensch("gruender", "A2", "A", "Web", "Mandat", TEXTE, None, ["webauftrit"]), "produkt_unbekannt")
        self.assertFalse(self.overlay("teams/A2.json").exists())
        kern.json_schreiben(kern.overlay_produkte_ordner() / "web.json", {"produkt": "web", "ort": "firma", "pruefungen": [], "fachreviews": []})
        with self.als(None):
            self.ok(hr.team_anlegen_mensch("gruender", "A2", "A", "Web", "Mandat", TEXTE, None, ["web"]))
            self.ok(hr.team_ergaenzen_mensch("gruender", "A2", produkte=["web"]))
        self.assertEqual(json.loads(self.overlay("teams/A2.json").read_text(encoding="utf-8"))["produkte"], ["web"])
        (kern.overlay_produkte_ordner() / "web.json").unlink()
        self.assertIn("A2: produkt:web", cli._modell_pruefen()["info"])


    def test_produkt_aus_geruest_nur_fuer_eigene_einheit(self):
        """Eintrag 052 (B-K10): Ein Tandem nennt ein Produkt aus dem Gerüst nur, wenn ein Team seiner Einheit es schon nennt; sonst umginge es A-K1.
        Der Weg eines Menschen bleibt frei."""
        m = kleines_modell()
        m["platforms"]["produkt_pruefungen"] = [{"produkt": "organisation", "herkunft": "geruest", "pruefungen": [], "quelle": "Test"}]
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = ["organisation"]
        schreibe_json(kern.modell_pfad(), m)
        with self.als("einheit-q-po"):
            antwort = self.nein(team("Q3", "Q", produkte=["organisation"]), "produkt_aus_geruest_fremd")
            self.assertEqual(antwort["daten"]["produkte"], ["organisation"])
        with self.als("unternehmensarchitekt"):
            self.nein(team("Q3", "Q", produkte=["organisation"]), "produkt_aus_geruest_fremd")
        self.assertFalse(self.overlay("teams/Q3.json").exists())
        with self.als("einheit-a-po"):
            self.ok(team(produkte=["organisation"]))
        self.assertEqual(json.loads(self.overlay("teams/A2.json").read_text(encoding="utf-8"))["produkte"], ["organisation"])
        with self.als(None):
            self.ok(hr.team_anlegen_mensch("gruender", "Q3", "Q", "Organisation", "Mandat", TEXTE, None, ["organisation"]))


class ArchitektImLauf(TeamTest):
    """Blinde Prüfung 0.11.0 (B3; Richtung Gruender: „Solange er neue Strukturen nach meinen Auftrag gründet“): Im Lauf (COASE_RUN aus FirmaTest.setUp) gründet
    der Architekt über hr nur Teams aus `strukturen` seines Auftrags und stellt nur dort ein. Den Auftrag liefert die Zeile in `architekt_auftraege` zum Lauf
    und deren Freigabe der Art architekt. Die Session mit Gruender bleibt wie in Eintrag 049."""

    def auftrag(self, strukturen=None, weg="stab", run="run-test"):
        """Wie der Launcher: eine von Gruender erteilte Freigabe der Art architekt und die Zeile in `architekt_auftraege` zum Lauf."""
        referenz = ""
        if weg == "stab":
            import freigabe
            gegenstand = {"auftrag": "Team gründen", **({"strukturen": strukturen} if strukturen is not None else {})}
            with self.als("stabs-agent"):
                referenz = self.ok(freigabe.freigabe_anfragen("architekt", "Auftrag", "Richtung Gruender", "keines", "ablehnen", "Mandat 0.4", gegenstand))["id"]
            with self.als(None):
                self.ok(freigabe.erteilen(referenz, "gruender"))
        with kern.transaktion() as db:
            db.execute("INSERT INTO architekt_auftraege (run, weg, referenz, auftraggeber, auftrag_sha256, ts) VALUES (?, ?, ?, ?, ?, ?)",
                       (run, weg, referenz, "stabs-agent" if weg == "stab" else "mensch:gruender", "0" * 64, kern.jetzt_iso()))

    def nein_ohne_auftrag(self, team_id="Q7"):
        with self.als("unternehmensarchitekt"):
            self.assertEqual(self.nein(team(team_id, "Q"), "struktur_ohne_auftrag")["daten"]["team"], team_id)
            self.nein(einstellen("q1-neu", "Texte", [], "umsetzung_text", team="Q1", einheit="Q"), "struktur_ohne_auftrag")
        self.assertFalse(self.overlay(f"teams/{team_id}.json").exists())
        self.assertFalse(self.overlay("q1-neu.json").exists())

    def test_ohne_zeile_zum_lauf_verweigert(self):
        self.nein_ohne_auftrag()

    def test_weg_gruender_ohne_strukturen_verweigert(self):
        self.auftrag(weg="gruender")
        self.nein_ohne_auftrag()

    def test_auftrag_ohne_strukturen_verweigert(self):
        self.auftrag()
        self.nein_ohne_auftrag()

    def test_passende_kennung_erlaubt_fremde_verweigert(self):
        self.auftrag(["Q7"])
        with self.als("unternehmensarchitekt"):
            self.ok(team("Q7", "Q"))
            self.ok(einstellen("q7-texte", "Texte", ["texte_en"], "umsetzung_code", team="Q7", einheit="Q"))
            self.nein(team("Q8", "Q"), "struktur_ohne_auftrag")
            self.nein(einstellen("q1-neu", "Texte", [], "umsetzung_text", team="Q1", einheit="Q"), "struktur_ohne_auftrag")
        self.assertEqual(kern.modell()["teams"]["Q7"]["umsetzung"], ["q7-texte"])
        self.assertFalse(self.overlay("teams/Q8.json").exists())

    def test_auftrag_eines_anderen_laufs_zaehlt_nicht(self):
        self.auftrag(["Q7"], run="run-anders")
        self.nein_ohne_auftrag()

    def test_session_und_tandem_wie_in_049(self):
        with self.als_sitzung("unternehmensarchitekt"):
            self.ok(team("Q7", "Q"))
        with self.als("einheit-q-po"):  # Das Tandem bleibt in seiner Einheit, auch im Lauf ohne Auftrag
            self.ok(team("Q8", "Q"))


class ModellKonflikte(TeamTest):
    """Befunde 5 und 16: Bringt ein Update ein Team oder einen Agenten mit der Kennung aus dem Laufbetrieb, gewinnt das Modell. T-PO und T-AM des gewichenen Teams
    wurden zu Umsetzern des Modellteams, und ein Agent gleicher Kennung trug zwei Mandate."""

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(hr.team_anlegen_mensch("gruender", "A2", "A", "Web", "Mandat Laufbetrieb", TEXTE))
            self.ok(hr.agent_anlegen_mensch("gruender", "a2-texte-1", "A2", "Texte", "Z", "M", ["texte_en"]))

    def modell_mit_a2(self, po="a2-po-modell", am="a2-am-modell"):
        from hilfe import kleines_modell, schreibe_json
        m = kleines_modell()
        m["teams"].append({"id": "A2", "unit": "A", "po_agent": po, "teamcoach_agent": am, "umsetzung": []})
        m["units"][0]["teams"].append("A2")
        for kennung, blueprint, kette in ((po, "team-po", "K2"), (am, "team-teamcoach", "K5A")):
            m["agents"].append({"id": kennung, "blueprint": f"{blueprint}@0.1", "team": "A2", "unit": "A", "chain_link": kette, "status": "draft",
                                "mandate": "mandates/team-muster.md@0.1"})
        schreibe_json(kern.modell_pfad(), m)

    def test_t_po_und_t_am_werden_nie_umsetzer(self):
        self.modell_mit_a2()
        m = kern.modell()
        self.assertIn("team_doppelt:A2", m["laufzeit_konflikte"])
        self.assertEqual(m["teams"]["A2"]["po_agent"], "a2-po-modell")
        self.assertEqual(m["teams"]["A2"]["umsetzung"], ["a2-texte-1"])
        self.assertFalse(kern.ist_ut("a2-po", "A2", m))

    def test_agent_gleicher_kennung_aus_dem_modell_gewinnt(self):
        self.modell_mit_a2(po="a2-po", am="a2-teamcoach")
        m = kern.modell()
        self.assertEqual(sorted(k for k in m["laufzeit_konflikte"] if k.startswith("agent_doppelt")), ["agent_doppelt:a2-po", "agent_doppelt:a2-teamcoach"])
        self.assertNotIn("mandat_text", m["agents"]["a2-po"], "Nur das Mandat des Repos, kein zweites aus dem Laufbetrieb")
        self.assertEqual(m["agents"]["a2-po"]["mandate"], "mandates/team-muster.md@0.1")
        self.assertIn("agent_doppelt:a2-po", cli._modell_pruefen()["info"])
        with self.als("einheit-a-po"):
            self.ok(hr.agent_archivieren("a1-autor-2", "Probe: Ein Archiv-Vermerk über einen Agenten des Modells mischt weiter"))
        self.assertEqual(kern.modell()["agents"]["a1-autor-2"]["status"], "archiviert")


class Abdeckung(TeamTest):
    """Befund 12: Zusagen ohne Test. Jeder Test hier ist rot gegen eine Mutation, die die Plattform-Suite vorher überlebte (M1 bis M5, M13, M14, M16)."""

    def test_archivieren_entfernt_die_mcp_datei(self):  # M1
        with self.als("einheit-a-po"):
            self.ok(team())
            self.ok(einstellen("a2-texte-1", "Texte", ["texte_en"], "umsetzung_code"))
            self.ok(hr.agent_archivieren("a2-texte-1", "anders besetzt"))
        self.assertFalse((self.home / "laufzeit" / "mcp" / "a2-texte-1.json").exists())
        self.assertFalse((self.home / ".claude" / "agents" / "a2-texte-1.md").exists())

    def test_einstellen_nimmt_bei_fehler_zurueck(self):  # M2
        with self.als("einheit-a-po"):
            self.ok(team())
            with mock.patch.object(kern, "nachweis", side_effect=OSError("Platte voll")):
                self.nein(einstellen("a2-texte-1", "Texte", ["texte_en"], "umsetzung_code"), "interner_fehler:OSError")
        for pfad in self.dateien_von("a2-texte-1"):
            self.assertFalse(pfad.exists(), pfad.name)

    def test_pruefen_meldet_einheit_umsetzung_und_fuehrung(self):  # M3, M4, M5
        with self.als("einheit-a-po"):
            self.ok(team())
        info = lambda: cli._modell_pruefen()["info"]  # noqa: E731
        datei = self.overlay("teams/A2.json")
        roh = json.loads(datei.read_text(encoding="utf-8"))
        kern.json_schreiben(datei, {**roh, "unit": "X"})
        self.assertIn("A2: einheit", info())
        kern.json_schreiben(datei, roh)
        for n in range(hr.UT_GRENZE + 1):
            kern.json_schreiben(self.overlay(f"a2-x{n}.json"), {"id": f"a2-x{n}", "team": "A2", "unit": "A", "chain_link": "K4", "status": "aktiv", "werkzeuge": "umsetzung_text"})
        self.assertIn("A2: umsetzung", info())
        for n in range(hr.UT_GRENZE + 1):
            self.overlay(f"a2-x{n}.json").unlink()
        po = json.loads(self.overlay("a2-po.json").read_text(encoding="utf-8"))
        for feld, wert in (("chain_link", "K4"), ("blueprint", "spec-autor@0.1"), ("status", "archiviert")):
            with self.subTest(feld=feld):
                kern.json_schreiben(self.overlay("a2-po.json"), {**po, feld: wert})
                self.assertIn("A2: po", info())
        kern.json_schreiben(self.overlay("a2-po.json"), po)
        self.assertNotIn("A2: po", info())

    def test_plattformen_des_erbauers_und_blueprint(self):  # M13, M14
        echt = profile.plattformen
        with mock.patch.object(profile, "plattformen", side_effect=lambda name: [] if name == "fuehrung" else echt(name)), self.als("einheit-a-po"):
            self.nein(team(), "mehr_plattformen_als_erbauer")
        from hilfe import kleines_modell, schreibe_json
        m = kleines_modell()
        m["blueprints"] = [b for b in m["blueprints"] if b["id"] != "team-teamcoach"]
        schreibe_json(kern.modell_pfad(), m)
        with self.als(None):
            self.nein(hr.team_anlegen_mensch("gruender", "A2", "A", "Web", "Mandat", TEXTE), "blueprint_fehlt")

    def test_faehigkeiten_des_t_am_vereinigt_mit_dem_blueprint(self):  # M16
        from hilfe import kleines_modell, schreibe_json
        m = kleines_modell()
        next(b for b in m["blueprints"] if b["id"] == "team-teamcoach")["faehigkeiten"] = ["security_review"]
        schreibe_json(kern.modell_pfad(), m)
        with self.als("einheit-a-po"):
            self.ok(team(am_faehigkeiten=["aussagen_pruefen"]))
        self.assertEqual(json.loads(self.overlay("a2-teamcoach.json").read_text(encoding="utf-8"))["faehigkeiten"], ["security_review", "aussagen_pruefen"])
        self.assertTrue(fachreview.kann("a2-teamcoach", "security_review", kern.modell()))


class HinweisImProfil(TeamTest):
    def test_hinweis_nennt_den_architekten(self):  # Befund 4: `_erbauer_einheit` lässt auch den Architekten zu, in jeder Einheit
        self.assertIn("Teams anlegen nur als Tandem (eigene Einheit) oder Architekt.", profile.PLATTFORM_WANN["hr"])
