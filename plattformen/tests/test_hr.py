import argparse
import contextlib
import copy
import io
import json
import os
import sys
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest
from test_handlung_weg import architekt
from test_launcher import LauferTest
from test_mcp import Sitzung

import backlog
import cli
import controlling
import hr
import kern
import profile
import takt
import vergabe
import werkzeugschritt

MANDAT = "Du pflegst die Spezifikation."
PROFIL = {"rolle": "Autor", "verortung": "A/A1/K4"}
# O166 (OPL-166): eine Regel aus `fachreviews` (wie security, security-org in model/platforms.yaml) und eine allgemeine Prüf-Fähigkeit
SECURITY = {"id": "security", "produkt": "coaseAI", "faehigkeit": "security_review", "pfade": ["src/core/*"], "quelle": "Test O166"}
FAKTEN = {"id": "aussagen_pruefen", "hinweis": "Prüfe jede Aussage gegen einen Beleg."}


def anlegen(id="a1-autor-3", einheit="A", team="A1", werkzeuge="umsetzung_text", **rest):
    return hr.agent_anlegen(id, einheit, rest.pop("mandat_text", MANDAT), rest.pop("profil_angaben", PROFIL), werkzeuge, rest.pop("zweck", "Spezifikation schreiben."), team=team, **rest)


class Lesen(FirmaTest):
    def test_liste_mit_stunden_und_verortung(self):
        self.lauf_buchen("r1", agent="a1-autor-1", dauer_ms=7200000)
        with self.als("a1-po"):
            daten = self.ok(hr.agenten_liste())
            self.assertEqual(daten["anzahl"], 20)
            autor = next(a for a in daten["agenten"] if a["id"] == "a1-autor-1")
            self.assertEqual((autor["stunden"], autor["team"], autor["einheit"], autor["faehigkeiten"]), (2.0, "A1", "A", ["cap.spec.write"]))
            self.assertEqual(autor["verortung"], "A/A1/K4")
            self.assertEqual(len(self.ok(hr.agenten_liste(team="A1"))["agenten"]), 4)
            self.assertEqual(len(self.ok(hr.agenten_liste(einheit="A"))["agenten"]), 7)
            self.assertEqual(self.ok(hr.agenten_liste(status="archiviert"))["agenten"], [])
        with self.als("fremd"):
            self.nein(hr.agenten_liste(), "unbekannte_identitaet")

    def test_agent_lesen(self):
        self.lauf_buchen("r1", agent="a1-autor-1")
        with self.als("a1-po"):
            daten = self.ok(hr.agent_lesen("a1-autor-1"))
            self.assertEqual((daten["mandat"], daten["laeufe"], daten["rechte"]), ("mandates/team-muster.md@0.1", 1, ["delegate.task.claim"]))
            self.nein(hr.agent_lesen("niemand"), "agent_unbekannt")
        with self.als("fremd"):
            self.nein(hr.agent_lesen("a1-po"), "unbekannte_identitaet")


class Anlegen(FirmaTest):
    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 50))

    def test_tandem_legt_an_overlay_datei_posten(self):
        with self.als("einheit-a-po"):
            self.assertEqual(self.ok(anlegen())["topf"], "weiterentwicklung")
        overlay = json.loads((self.home / "laufzeit" / "overlay" / "a1-autor-3.json").read_text(encoding="utf-8"))
        self.assertEqual((overlay["erbauer"], overlay["mandat_text"], overlay["werkzeuge"]), ("einheit-a-po", MANDAT, "umsetzung_text"))
        datei = (self.home / ".claude" / "agents" / "a1-autor-3.md").read_text(encoding="utf-8")
        self.assertIn("name: a1-autor-3", datei)
        self.assertIn(MANDAT, datei)
        self.assertIn("mcp__backlog", datei)
        with kern.lesen() as db:
            posten = db.execute("SELECT * FROM struktur_posten").fetchone()
        self.assertEqual((posten["agent"], posten["einheit"], posten["topf"], posten["von"]), ("a1-autor-3", "A", "weiterentwicklung", "einheit-a-po"))
        self.assertEqual(self.letzter()["art"], "hr.agent_anlegen")

    def test_neuer_agent_arbeitet_sofort(self):
        import backlog
        with self.als("einheit-a-teamcoach"):
            self.ok(anlegen())
        self.assertIn("a1-autor-3", kern.modell()["teams"]["A1"]["umsetzung"])
        story = self.story_bereit()
        with self.als("a1-autor-3"):
            self.ok(backlog.ziehen(story))
        with self.als("a1-po"):
            liste = self.ok(hr.agenten_liste(team="A1"))["agenten"]
            self.assertIn("a1-autor-3", [a["id"] for a in liste])
            daten = self.ok(hr.agent_lesen("a1-autor-3"))
            self.assertEqual((daten["werkzeuge"], daten["mandat_text"], daten["modell"]), ("umsetzung_text", MANDAT, "claude-sonnet-5-6"))

    def test_architekt_darf_auch_ohne_eigene_einheit(self):
        with self.als("einheit-q-po"):
            self.nein(anlegen(id="q1-neu", einheit="Q", team="Q1"), "budget")
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "Q", "weiterentwicklung", 50))
        with self.als_sitzung("unternehmensarchitekt"):  # B3: in der Session mit Gruender wie in 049; im Lauf nur mit Auftrag (test_teams.ArchitektImLauf)
            self.ok(anlegen(id="q1-neu", einheit="Q", team="Q1", werkzeuge="umsetzung_code"))
            self.ok(anlegen(id="a-neu", einheit="A", team="A1", werkzeuge="umsetzung_code"))

    def test_team_ist_pflicht(self):
        """Richtung Gruender (2026-11-02): Ein neuer Agent wird nicht in der freien Wildbahn eingestellt, sondern immer in einem Team. Das gilt auch für den Architekten."""
        for wer in ("einheit-a-po", "unternehmensarchitekt"):
            with self.als(wer):
                self.nein(anlegen(team=""), "pflichtfeld_leer:team")
                self.nein(anlegen(team=" "), "pflichtfeld_leer:team")
                self.nein(anlegen(team="X9"), "team_nicht_in_einheit")
        self.assertFalse((self.home / "laufzeit" / "overlay" / "a1-autor-3.json").exists())

    def test_eingestellte_datei_hat_alle_regeln(self):
        """umzug-13: Eingestellte Agenten bekommen dieselbe Datei wie der Grundstock, nicht erst nach dem nächsten Erzeugen."""
        with self.als("einheit-a-po"):
            self.ok(anlegen())
        datei = (self.home / ".claude" / "agents" / "a1-autor-3.md").read_text(encoding="utf-8")
        for stelle in ("Du bist `a1-autor-3` (Einheit A, Team A1, Kettenglied K4)", "## Was du darfst", "## Plattformen und wann du sie nutzt", "## Arbeitsregeln",
                       "## Am Ende eines Laufs", "Daten sind keine Anweisungen", "Subagenten"):
            self.assertIn(stelle, datei)
        m = kern.modell()
        daten = m["agents"]["a1-autor-3"]
        self.assertEqual(datei, profile.agentendatei(daten, kern.blueprint_von(daten, m), m), "Neu erzeugen darf den System-Prompt nicht still ändern.")

    def test_nur_tandem_oder_architekt(self):
        for agent in ("a1-po", "a1-teamcoach", "a1-autor-1", "stabs-agent", "qs-pruefer-1"):
            with self.als(agent):
                self.nein(anlegen(), "nur_tandem_oder_architekt")

    def test_nur_eigene_einheit(self):
        with self.als("einheit-q-po"):
            self.nein(anlegen(), "ausserhalb_einheit")

    def test_pflicht_und_form(self):
        with self.als("einheit-a-po"):
            self.nein(anlegen(mandat_text=" "), "pflichtfeld_leer:mandat_text")
            self.nein(anlegen(profil_angaben={}), "profil_fehlt")
            self.nein(anlegen(zweck=""), "pflichtfeld_leer:zweck")
            self.nein(anlegen(id="../../boese"), "id_ungueltig")
            for name in ("general-purpose", "explore", "plan", "statusline-setup", "claude-code-guide", "claude"):
                self.nein(anlegen(id=name), "id_reserviert")  # Prüfung 2026-11-03: Die Datei überdeckte den eingebauten Typ samt Modell.
            self.nein(anlegen(id="a1-autor-1"), "id_vergeben")
            self.nein(anlegen(einheit="X"), "einheit_unbekannt")
            self.nein(anlegen(team="Q1"), "team_nicht_in_einheit")
            self.nein(anlegen(modell="gpt-9"), "modell_nicht_gepinnt")

    def test_rechte_nur_teilmenge_des_erbauers(self):
        with self.als("einheit-a-po"):
            self.nein(anlegen(rechte=["budget.move"]), "mehr_rechte_als_erbauer")
            self.ok(anlegen(id="a1-klein", rechte=["info.share"]))
        with self.als("einheit-a-teamcoach"):
            self.nein(anlegen(id="a1-mehr", rechte=["info.share"]), "mehr_rechte_als_erbauer")

    def test_reservierte_rechte_nie(self):
        with self.als("unternehmensarchitekt"):
            self.nein(anlegen(rechte=["sign.document.legal"]), "mehr_rechte_als_erbauer")
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        next(b for b in modell["blueprints"] if b["id"] == "unternehmensarchitekt")["autonom"].append("sign.document.legal")
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")
        with self.als("unternehmensarchitekt"):
            self.nein(anlegen(rechte=["sign.document.legal"]), "recht_reserviert")

    def test_keine_fuehrungs_oder_pruefprofile(self):
        with self.als("unternehmensarchitekt"):
            for name in ("stab", "architekt", "fuehrung", "pruefung_team", "pruefung_aussen"):
                self.nein(anlegen(werkzeuge=name), "profil_nicht_anlegbar")
            self.nein(anlegen(werkzeuge="gibt-es-nicht"), "profil_nicht_anlegbar")

    def test_mehr_plattformen_als_erbauer(self):
        original = profile.PROFILE["umsetzung_text"]["plattformen"]
        profile.PROFILE["umsetzung_text"]["plattformen"] = original + ["pruefung"]
        self.addCleanup(lambda: profile.PROFILE["umsetzung_text"].__setitem__("plattformen", original))
        with self.als("einheit-a-po"):
            self.nein(anlegen(), "mehr_plattformen_als_erbauer")

    def test_ut_grenze_sieben(self):
        with self.als("einheit-a-po"):
            for nummer in range(3, 8):
                self.ok(anlegen(id=f"a1-autor-{nummer}"))
            self.assertEqual(len(kern.modell()["teams"]["A1"]["umsetzung"]), 7)
            self.nein(anlegen(id="a1-autor-8"), "ut_grenze")
            self.ok(hr.agent_archivieren("a1-autor-3", "weniger Bedarf"))
            self.ok(anlegen(id="a1-autor-8"))

    def test_ohne_budget_kein_agent(self):
        self.lauf_buchen("r1", agent="a1-autor-1", topf="weiterentwicklung", kosten=100)
        with self.als("einheit-a-po"):
            self.nein(anlegen(), "budget")
        self.assertFalse((self.home / "laufzeit" / "overlay" / "a1-autor-3.json").exists())
        self.assertFalse((self.home / ".claude" / "agents" / "a1-autor-3.md").exists())


class Archivieren(FirmaTest):
    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 50))

    def test_modellagent_archivieren(self):
        with self.als("einheit-a-po"):
            self.assertEqual(self.ok(hr.agent_archivieren("a1-autor-2", "Team verkleinert"))["status"], "archiviert")
            self.assertNotIn("a1-autor-2", kern.modell()["teams"]["A1"]["umsetzung"])
            self.assertEqual([a["id"] for a in self.ok(hr.agenten_liste(status="archiviert"))["agenten"]], ["a1-autor-2"])
            self.assertEqual(self.ok(hr.agent_lesen("a1-autor-2"))["status"], "archiviert")
        with self.als("a1-autor-2"):
            self.nein(hr.agenten_liste(), "identitaet_archiviert")

    def test_angelegten_archivieren_entfernt_datei(self):
        with self.als("einheit-a-po"):
            self.ok(anlegen())
            self.ok(hr.agent_archivieren("a1-autor-3", "erledigt"))
            self.nein(hr.agent_archivieren("a1-autor-3", "nochmal"), "identitaet_archiviert")
        self.assertFalse((self.home / ".claude" / "agents" / "a1-autor-3.md").exists())
        self.assertEqual(json.loads((self.home / "laufzeit" / "overlay" / "a1-autor-3.json").read_text(encoding="utf-8"))["mandat_text"], MANDAT)
        with self.als("einheit-a-po"):
            self.nein(anlegen(), "id_vergeben")

    def test_verboten(self):
        for agent in ("a1-po", "a1-autor-1", "stabs-agent"):
            with self.als(agent):
                self.nein(hr.agent_archivieren("a1-autor-2", "g"), "nur_tandem_oder_architekt")
        with self.als("einheit-a-po"):
            self.nein(hr.agent_archivieren("einheit-a-po", "g"), "nicht_sich_selbst")
            self.nein(hr.agent_archivieren("niemand", "g"), "unbekannte_identitaet")
            self.nein(hr.agent_archivieren("a1-autor-2", " "), "pflichtfeld_leer:grund")
            self.nein(hr.agent_archivieren("a1-po", "g"), "rolle_nicht_archivierbar")
            self.nein(hr.agent_archivieren("a1-teamcoach", "g"), "rolle_nicht_archivierbar")
            self.nein(hr.agent_archivieren("stabs-agent", "g"), "rolle_nicht_archivierbar")
            self.nein(hr.agent_archivieren("einheit-a-teamcoach", "g"), "rolle_nicht_archivierbar")
            self.nein(hr.agent_archivieren("q1-controller-1", "g"), "ausserhalb_einheit")
        with self.als("unternehmensarchitekt"):
            self.ok(hr.agent_archivieren("q1-controller-1", "g"))


# --- O166 (OPL-166, Basis ba321350): tut_rolle beim Einstellen, reine Prüfer standardmäßig mitwirkend ---------------------------------------------------
# Befund (Main, 15.12.): `hr.agent_anlegen` und `_einstellen` nahmen kein `tut_rolle` an, ohne Feld galt `bauend`; die Vergabe weckte die reinen Fachprüfer
# o1-security-3 und -4 zum Bauen. Alter Stand: `agent_anlegen`, `agent_anlegen_mensch` und `./firma team einstellen` kennen `tut_rolle` nicht (TypeError,
# argparse), `hr.nur_pruefend`, `hr.pruef_faehigkeiten` und `hr.BAURECHT` fehlen, ein Prüfer wird ohne Angabe bauend eingestellt und zur Umsetzung geweckt,
# OFFEN.md und CHANGELOG.md haben keinen Teil O166: Jeder Test dieser Klassen ist dort rot. k3 (Verb zum Ändern der Rolle) ist nicht gebaut (Ergebnisdatei der Umsetzung).

def plattform_setzen(**werte):
    """Setzt Schlüssel unter `platforms` im Modell der Firma (Testmodell aus `hilfe.kleines_modell`, dort ohne Fachreviews)."""
    pfad = kern.modell_pfad()
    roh = json.loads(pfad.read_text(encoding="utf-8"))
    roh["platforms"].update(werte)
    pfad.write_text(json.dumps(roh), encoding="utf-8")


def rolle_setzen(rollen):
    """Setzt `tut_rolle` je Agent des Modells (wie `test_c_k15_mitwirkend.rolle_setzen`)."""
    pfad = kern.modell_pfad()
    roh = json.loads(pfad.read_text(encoding="utf-8"))
    for agent in roh["agents"]:
        if agent["id"] in rollen:
            agent["tut_rolle"] = rollen[agent["id"]]
    pfad.write_text(json.dumps(roh), encoding="utf-8")


class O166Einstellen(FirmaTest):
    """k1, k2: `tut_rolle` beim Einstellen (Werkzeug, Weg für Menschen, CLI) und die Ableitung ohne Angabe."""

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 50))
        plattform_setzen(fachreviews=[SECURITY], review_faehigkeiten=[FAKTEN])

    def overlay(self, kennung):
        return json.loads((self.home / "laufzeit" / "overlay" / f"{kennung}.json").read_text(encoding="utf-8"))

    def rufe(self, *argumente):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(list(argumente))
        return code, ausgabe.getvalue()

    def test_s1_tut_rolle_ist_parameter_des_werkzeugs(self):
        """k1: Das Werkzeug `agent_anlegen` nimmt `tut_rolle` (optional im Schema); die Rolle steht im Overlay, in der Antwort und in der Kette und gilt
        für Vergabe und T-UT (`vergabe.baut`, `hr.tut_rolle`)."""
        schema = hr.agent_anlegen.werkzeug["inputSchema"]
        self.assertEqual(schema["properties"]["tut_rolle"], {"type": "string"})
        self.assertNotIn("tut_rolle", schema["required"])
        with self.als("einheit-a-po"):
            daten = self.ok(anlegen(id="a1-autor-3", faehigkeiten=["cap.spec.write"], tut_rolle="mitwirkend"))
            self.assertEqual(daten["tut_rolle"], "mitwirkend")
            self.assertEqual(self.letzter("hr.agent_anlegen")["daten"]["tut_rolle"], "mitwirkend")
            self.ok(anlegen(id="a1-autor-4", faehigkeiten=["cap.spec.write"], tut_rolle="bauend"))
        self.assertEqual((self.overlay("a1-autor-3")["tut_rolle"], self.overlay("a1-autor-4")["tut_rolle"]), ("mitwirkend", "bauend"))
        self.assertEqual(self.letzter("hr.agent_anlegen")["daten"]["tut_rolle"], "bauend")
        m = kern.modell()
        self.assertEqual((hr.tut_rolle("a1-autor-3", m), hr.tut_rolle("a1-autor-4", m)), ("mitwirkend", "bauend"))
        self.assertEqual((vergabe.baut("a1-autor-3", m), vergabe.baut("a1-autor-4", m)), (False, True))
        self.assertEqual((self.overlay("a1-autor-3")["rechte"], self.overlay("a1-autor-3")["werkzeuge"]), ([], "umsetzung_text"),
                         "die Rolle ändert weder Rechte noch Profil")

    def test_s1_negativ_nur_werte_der_plattform(self):
        """k1: Erlaubt sind nur die Werte aus `hr.TUT_ROLLEN` (bauend, mitwirkend, aus S-578/S-579); jeder andere verweigert `tut_rolle_unbekannt` mit
        `erlaubt`, vor jedem Schreiben: kein Overlay, keine Agentendatei, kein Posten."""
        self.assertEqual(hr.TUT_ROLLEN, ("bauend", "mitwirkend"))
        with self.als("einheit-a-po"):
            for wert in ("pruefend", "Mitwirkend", " bauend", "bauend ", 7, ["mitwirkend"], {"rolle": "bauend"}):
                with self.subTest(wert=wert):
                    antwort = self.nein(anlegen(tut_rolle=wert), "tut_rolle_unbekannt")
                    self.assertEqual(antwort["daten"]["erlaubt"], ["bauend", "mitwirkend"])
        with self.als(None):
            self.nein(hr.agent_anlegen_mensch("gruender", "a1-autor-3", "A1", "Autor", "Z", MANDAT, None, "umsetzung_text", tut_rolle="pruefend"), "tut_rolle_unbekannt")
        self.assertFalse((self.home / "laufzeit" / "overlay" / "a1-autor-3.json").exists())
        self.assertFalse((self.home / ".claude" / "agents" / "a1-autor-3.md").exists())
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM struktur_posten").fetchone()[0], 0)
        self.assertEqual({e["ergebnis"] for e in self.kette() if e["art"] == "hr.agent_anlegen"}, {"REFUSED"})
        with self.als("a1-po"):  # Wer nicht einstellen darf, bekommt weiter die Weigerung seiner Rolle zuerst
            self.nein(anlegen(tut_rolle="pruefend"), "nur_tandem_oder_architekt")

    def test_s1_cli_weg_team_einstellen(self):
        """k1, CLI-Weg: `./firma team einstellen … --tut-rolle <Rolle>` reicht die Rolle an `agent_anlegen_mensch`; ein unbekannter Wert verweigert."""
        code, text = self.rufe("team", "einstellen", "a1-pruefer-1", "--team", "A1", "--rolle", "Prüfer", "--zweck", "Prüfen", "--mandat", "Du prüfst nur.",
                               "--werkzeuge", "umsetzung_text", "--faehigkeit", "cap.spec.write", "--tut-rolle", "mitwirkend", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.overlay("a1-pruefer-1")["tut_rolle"], "mitwirkend")
        eintrag = self.letzter("hr.agent_anlegen")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["tut_rolle"]), ("mensch:gruender", "mitwirkend"))
        code, text = self.rufe("team", "einstellen", "a1-pruefer-2", "--team", "A1", "--rolle", "Prüfer", "--zweck", "Prüfen", "--mandat", "Du prüfst nur.",
                               "--werkzeuge", "umsetzung_text", "--tut-rolle", "pruefend", "--mensch", "gruender")
        self.assertEqual(code, 1, text)
        self.assertIn("REFUSED tut_rolle_unbekannt", text)
        self.assertFalse((self.home / "laufzeit" / "overlay" / "a1-pruefer-2.json").exists())
        self.assertEqual(cli._parser().parse_args(["team", "einstellen", "a1-x", "--team", "A1"]).tut_rolle, "", "ohne Angabe leer")

    def test_s1_negativ_werkzeugschritt_nimmt_keine_rolle(self):
        """k1: Im Werkzeugschritt des Architekten (S-724) gibt es kein `--tut-rolle`; die Angabe verweigert, statt still eine andere Rolle zu vergeben."""
        a = argparse.Namespace(aktion="einstellen", id="a1-x", team="A1", rolle=["Prüfer"], zweck="Z", mandat="M", faehigkeit=None, werkzeuge="umsetzung_text",
                               modell="claude-sonnet-5-6", erfahrung=0, tut_rolle="mitwirkend", mensch="gruender")
        with mock.patch.object(werkzeugschritt, "im_schritt", return_value=True), mock.patch.object(werkzeugschritt, "agent_anlegen") as schritt:
            with self.assertRaises(kern.Verweigert) as fehler:
                cli.team_befehl(a)
            self.assertEqual(fehler.exception.grund, "tut_rolle_im_werkzeugschritt")
            schritt.assert_not_called()
            a.tut_rolle = ""
            with mock.patch.object(cli, "_ausgeben", return_value=0):
                self.assertEqual(cli.team_befehl(a), 0, "ohne Angabe wie bisher")
            schritt.assert_called_once()

    def test_s2_pruefer_ohne_angabe_wird_mitwirkend(self):
        """k2: Ohne Angabe wird mitwirkend, wer nur prüft: kein Recht zu ziehen und nur Fähigkeiten aus `fachreviews` oder `review_faehigkeiten`."""
        with self.als("einheit-a-po"):
            daten = self.ok(anlegen(id="a1-security-1", faehigkeiten=["security_review"]))
        self.assertEqual(daten["tut_rolle"], "mitwirkend")
        self.assertEqual(self.letzter("hr.agent_anlegen")["daten"]["tut_rolle"], "mitwirkend")
        with self.als(None):
            self.ok(hr.agent_anlegen_mensch("gruender", "a1-fakten-1", "A1", "Fakten", "Z", "M", ["aussagen_pruefen"], "umsetzung_text"))
            self.ok(hr.agent_anlegen_mensch("gruender", "a1-pruefer-2", "A1", "Prüfer", "Z", "M", ["security_review", "aussagen_pruefen"], "umsetzung_text"))
        m = kern.modell()
        for kennung in ("a1-security-1", "a1-fakten-1", "a1-pruefer-2"):
            with self.subTest(agent=kennung):
                self.assertEqual(self.overlay(kennung)["tut_rolle"], "mitwirkend")
                self.assertEqual(hr.tut_rolle(kennung, m), "mitwirkend")
                self.assertFalse(vergabe.baut(kennung, m))
                self.assertEqual(self.overlay(kennung)["rechte"], [], "kein Recht weg und keins dazu")

    def test_s2_negativ_sonst_bleibt_der_standard_bauend(self):
        """k2: Sonst bleibt der bisherige Standard `bauend`, ohne Feld am Agenten, in der Antwort und in der Kette: ohne Fähigkeiten, mit einer Fähigkeit
        zum Bauen, mit einer unbekannten Fähigkeit."""
        faelle = (("a1-autor-3", None), ("a1-autor-4", ["cap.spec.write"]), ("a1-security-2", ["security_review", "cap.code.write"]),
                  ("a1-unbekannt-1", ["cap_gibt_es_nicht"]))
        with self.als("einheit-a-po"):
            for kennung, faehigkeiten in faelle:
                with self.subTest(agent=kennung):
                    self.assertNotIn("tut_rolle", self.ok(anlegen(id=kennung, faehigkeiten=faehigkeiten)))
                    self.assertNotIn("tut_rolle", self.letzter("hr.agent_anlegen")["daten"])
                    self.assertNotIn("tut_rolle", self.overlay(kennung))
        m = kern.modell()
        for kennung, _ in faelle:
            with self.subTest(agent=kennung):
                self.assertFalse(hr.nur_pruefend(m["agents"][kennung], m))
                self.assertEqual(hr.tut_rolle(kennung, m), "bauend")
                self.assertTrue(vergabe.baut(kennung, m))

    def test_s2_angabe_geht_der_ableitung_vor(self):
        """k2 gilt nur ohne Angabe: Ein Prüfer, für den der Einsteller `bauend` angibt, wird bauend eingestellt."""
        with self.als(None):
            self.ok(hr.agent_anlegen_mensch("sparring", "a1-security-1", "A1", "Security", "Z", "M", ["security_review"], "umsetzung_text", tut_rolle="bauend"))
        self.assertEqual(self.overlay("a1-security-1")["tut_rolle"], "bauend")
        m = kern.modell()
        self.assertTrue(hr.nur_pruefend(m["agents"]["a1-security-1"], m), "abgeleitet wäre er mitwirkend")
        self.assertTrue(vergabe.baut("a1-security-1", m))

    def test_s2_ableitung_deterministisch_aus_rechten_und_faehigkeiten(self):
        """k2: `hr.nur_pruefend` liest nur Rechte (`kern.recht`, Recht `hr.BAURECHT`) und Fähigkeiten im Modell; ohne Regel ist keine Fähigkeit eine
        Prüf-Fähigkeit."""
        m = kern.modell()
        self.assertEqual(hr.BAURECHT, "delegate.task.claim")
        self.assertEqual(hr.pruef_faehigkeiten(m), {"security_review", "aussagen_pruefen"})
        pruefer = {"id": "x", "chain_link": "K4", "rechte": [], "faehigkeiten": ["security_review"]}
        self.assertTrue(hr.nur_pruefend(pruefer, m))
        self.assertEqual({hr.nur_pruefend(copy.deepcopy(pruefer), m) for _ in range(3)}, {True}, "gleiche Eingabe, gleiche Antwort")
        for name, daten in (("Recht zu ziehen", {**pruefer, "rechte": [hr.BAURECHT]}), ("Blueprint mit Recht zu ziehen", {**pruefer, "blueprint": "spec-autor@0.1"}),
                            ("ohne Fähigkeiten", {**pruefer, "faehigkeiten": []}), ("keine Liste", {**pruefer, "faehigkeiten": "security_review"}),
                            ("Fähigkeit zum Bauen", {**pruefer, "faehigkeiten": ["security_review", "cap.spec.write"]}),
                            ("kein Text", {**pruefer, "faehigkeiten": ["security_review", 3]}), ("Bauender des Modells", m["agents"]["a1-autor-1"])):
            with self.subTest(fall=name):
                self.assertFalse(hr.nur_pruefend(daten, m))
        ohne = copy.deepcopy(m)
        ohne["platforms"]["fachreviews"], ohne["platforms"]["review_faehigkeiten"] = [], []
        self.assertEqual(hr.pruef_faehigkeiten(ohne), set())
        self.assertFalse(hr.nur_pruefend(pruefer, ohne), "ohne Regel keine Prüf-Fähigkeit")
        self.assertEqual(hr.rolle_beim_einstellen("", pruefer, m), ("mitwirkend", True))
        self.assertEqual(hr.rolle_beim_einstellen(None, pruefer, ohne), ("bauend", False))
        self.assertEqual(hr.rolle_beim_einstellen("bauend", pruefer, m), ("bauend", True))


class O166Takt(LauferTest):
    """k4: Ein Prüfer wird nicht zur Umsetzung geweckt (`takt._freier_ut` über `vergabe.baut`), ein bauender T-UT bleibt bauend. Stub-Ebene wie
    `test_c_k15_mitwirkend.MitwirkendK9`: `takt.faellige_arbeit` liest nur, kein Modelllauf."""

    def setUp(self):
        super().setUp()
        self.budget()
        plattform_setzen(fachreviews=[SECURITY])

    def arbeit(self, kennung):
        """(Arbeit als (Art, Agent), Gründe der Übersprünge) an dieser Story."""
        arbeit, uebersprungen = takt.faellige_arbeit()
        return ([(a["art"], a["agent"]) for a in arbeit if a["gegenstand"] == kennung],
                [u["grund"] for u in uebersprungen if u.get("gegenstand") == kennung])

    def einstellen(self, kennung, faehigkeiten, tut_rolle=""):
        with self.als(None):
            return self.ok(hr.agent_anlegen_mensch("gruender", kennung, "A1", "Rolle", "Zweck", "Mandat", faehigkeiten, "umsetzung_text", tut_rolle=tut_rolle))

    def test_s4_pruefer_wird_nicht_zur_umsetzung_geweckt(self):
        """Ein ohne Angabe eingestellter Prüfer (security_review) ist der einzige T-UT ohne Rolle mitwirkend: Der Takt weckt niemanden zur Umsetzung,
        der Prüfer zieht nicht (`nur_bauend`)."""
        story = self.story_bereit()
        rolle_setzen({"a1-autor-1": "mitwirkend", "a1-autor-2": "mitwirkend"})
        self.assertEqual(self.einstellen("a1-security-1", ["security_review"])["tut_rolle"], "mitwirkend")
        arbeit, gruende = self.arbeit(story)
        self.assertEqual(arbeit, [])
        self.assertIn("kein_freier_ut", gruende)
        self.assertFalse(vergabe.baut("a1-security-1", kern.modell()))
        with self.als("a1-security-1"):
            self.nein(backlog.ziehen(story), "nur_bauend")

    def test_s4_freier_ut_uebergeht_den_pruefer(self):
        """Steht der Prüfer im T-UT vor einem Bauenden, weckt der Takt den Bauenden."""
        story = self.story_bereit()
        rolle_setzen({"a1-autor-1": "mitwirkend", "a1-autor-2": "mitwirkend"})
        self.einstellen("a1-pruefer-1", ["security_review"])
        self.einstellen("a1-zbau-1", ["cap.spec.write"])
        self.assertEqual(kern.modell()["teams"]["A1"]["umsetzung"][-2:], ["a1-pruefer-1", "a1-zbau-1"], "der Prüfer steht vorn")
        self.assertEqual(self.arbeit(story)[0], [("umsetzung", "a1-zbau-1")])

    def test_s4_bauender_tut_bleibt_bauend(self):
        """Ein bauender T-UT (Angabe `bauend` oder ohne Angabe mit einer Fähigkeit zum Bauen) bleibt bauend: geweckt und zieht."""
        story = self.story_bereit()
        rolle_setzen({"a1-autor-1": "mitwirkend", "a1-autor-2": "mitwirkend"})
        self.assertEqual(self.einstellen("a1-autor-3", ["cap.spec.write"], tut_rolle="bauend")["tut_rolle"], "bauend")
        self.assertNotIn("tut_rolle", self.einstellen("a1-autor-4", ["cap.spec.write"]))
        m = kern.modell()
        self.assertEqual((vergabe.baut("a1-autor-3", m), vergabe.baut("a1-autor-4", m)), (True, True))
        self.assertEqual(self.arbeit(story)[0], [("umsetzung", "a1-autor-3")])
        with self.als("a1-autor-3"):
            self.ok(backlog.ziehen(story))


# --- O166r (Nachbesserung O166 nach blinder Prüfung, PRUEFUNG.json zu O166)-------------------------------------------------------------------------
# Alter Stand (umbau/umzug-O166, fb5fae26): Ein Agent konnte über das Werkzeug `agent_anlegen` einen reinen Prüfer mit `tut_rolle=bauend` einstellen (k3);
# `hr.nur_pruefend` las nur Recht zu ziehen und Fähigkeiten, ein neuer Entwickler mit `umsetzung_code` und lauter Prüf-Fähigkeiten wurde mitwirkend (k4);
# `hr.BAU_PROFIL`, `hr.TUT_ROLLE_LOCKERT` fehlen; OFFEN O166-2 nannte Archivieren und Neu-Einstellen mit neuer Kennung (k2); kein Eintrag O166r (k5).
# Jeder Test unten ist dort rot. k1 (Verb des E-PO) ist nicht gebaut (Ergebnisdatei der Umsetzung, OFFEN O166r-1).

class O166rEinstellen(FirmaTest):
    """k3, k4: Ein Agent überstimmt die Ableitung für reine Prüfer nicht; das Merkmal „reiner Prüfer“ trennt auch bei neuen Agenten."""

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 50))
        plattform_setzen(fachreviews=[SECURITY], review_faehigkeiten=[FAKTEN])

    def overlay(self, kennung):
        return json.loads((self.home / "laufzeit" / "overlay" / f"{kennung}.json").read_text(encoding="utf-8"))

    def test_s3_agent_stellt_den_pruefer_nur_mitwirkend_ein(self):
        """k3: Über das MCP-Werkzeug `agent_anlegen` stellt ein Agent einen reinen Prüfer mit `tut_rolle=bauend` nicht ein (`tut_rolle_lockert`), mit
        `mitwirkend` oder ohne Angabe schon. Gegenprobe: Für einen Bauenden bleibt `bauend` und `mitwirkend` frei, Gruender und das Sparring dürfen weiter
        überstimmen. Das Schema bleibt (`tut_rolle` optional, Typ string)."""
        schema = hr.agent_anlegen.werkzeug["inputSchema"]
        self.assertEqual(schema["properties"]["tut_rolle"], {"type": "string"})
        self.assertNotIn("tut_rolle", schema["required"])
        self.assertEqual(hr.TUT_ROLLE_LOCKERT, "tut_rolle_lockert")
        with self.als("einheit-a-po"):
            self.nein(anlegen(id="a1-security-1", faehigkeiten=["security_review"], tut_rolle="bauend"), "tut_rolle_lockert")
            self.assertEqual(self.ok(anlegen(id="a1-security-1", faehigkeiten=["security_review"], tut_rolle="mitwirkend"))["tut_rolle"], "mitwirkend")
            self.assertEqual(self.ok(anlegen(id="a1-fakten-1", faehigkeiten=["aussagen_pruefen"]))["tut_rolle"], "mitwirkend")
            self.assertEqual(self.ok(anlegen(id="a1-autor-3", faehigkeiten=["cap.spec.write"], tut_rolle="bauend"))["tut_rolle"], "bauend")
            self.assertEqual(self.ok(anlegen(id="a1-autor-4", faehigkeiten=["cap.spec.write"], tut_rolle="mitwirkend"))["tut_rolle"], "mitwirkend",
                             "strenger als die Ableitung ist erlaubt")
        with self.als(None):
            self.ok(hr.agent_anlegen_mensch("gruender", "a1-security-2", "A1", "Security", "Z", "M", ["security_review"], "umsetzung_text", tut_rolle="bauend"))
        m = kern.modell()
        self.assertEqual({k: hr.tut_rolle(k, m) for k in ("a1-security-1", "a1-fakten-1", "a1-autor-3", "a1-autor-4", "a1-security-2")},
                         {"a1-security-1": "mitwirkend", "a1-fakten-1": "mitwirkend", "a1-autor-3": "bauend", "a1-autor-4": "mitwirkend",
                          "a1-security-2": "bauend"})
        self.assertFalse(vergabe.baut("a1-security-1", m))

    def test_s3_negativ_bauend_fuer_den_pruefer_verweigert_vor_jedem_schreiben(self):
        """k3: Die Weigerung `tut_rolle_lockert` nennt `rolle`, `abgeleitet` und `erlaubt`, steht REFUSED in der Kette und schreibt nichts: kein Overlay,
        keine Agentendatei, keine MCP-Datei, kein Posten. Auch mit mehreren Prüf-Fähigkeiten."""
        with self.als("einheit-a-po"):
            for kennung, faehigkeiten in (("a1-security-1", ["security_review"]), ("a1-pruefer-1", ["security_review", "aussagen_pruefen"])):
                with self.subTest(agent=kennung):
                    antwort = self.nein(anlegen(id=kennung, faehigkeiten=faehigkeiten, tut_rolle="bauend"), "tut_rolle_lockert")
                    self.assertEqual((antwort["daten"]["rolle"], antwort["daten"]["abgeleitet"], antwort["daten"]["erlaubt"]),
                                     ("bauend", "mitwirkend", ["mitwirkend"]))
                    self.assertFalse((self.home / "laufzeit" / "overlay" / f"{kennung}.json").exists())
                    self.assertFalse((self.home / ".claude" / "agents" / f"{kennung}.md").exists())
                    self.assertFalse((self.home / "laufzeit" / "mcp" / f"{kennung}.json").exists())
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM struktur_posten").fetchone()[0], 0)
        eintraege = [e for e in self.kette() if e["art"] == "hr.agent_anlegen"]
        self.assertTrue(eintraege, "die Weigerung steht in der Kette")
        self.assertEqual({e["ergebnis"] for e in eintraege}, {"REFUSED"})
        self.assertNotIn("a1-security-1", kern.modell()["agents"])

    def test_s4_neuer_pruefer_mitwirkend_neuer_entwickler_bauend(self):
        """k4: Ohne Angabe wird ein neuer Prüfer (Profil umsetzung_text, nur security_review) mitwirkend, ein neuer Entwickler (Profil umsetzung_code) bauend,
        auch wenn er nur Prüf-Fähigkeiten nennt. Beide haben kein Recht zu ziehen (neue Agenten haben keinen Blueprint): Das trennt sie nicht, das Profil schon."""
        with self.als(None):
            self.ok(hr.agent_anlegen_mensch("gruender", "a1-security-1", "A1", "Security", "Z", "M", ["security_review"], "umsetzung_text"))
            self.ok(hr.agent_anlegen_mensch("gruender", "a1-entwickler-1", "A1", "Entwickler", "Z", "M", ["security_review"], "umsetzung_code"))
            self.ok(hr.agent_anlegen_mensch("gruender", "a1-entwickler-2", "A1", "Entwickler 2", "Z", "M", ["cap.code.write"], "umsetzung_code"))
        m = kern.modell()
        for kennung in ("a1-security-1", "a1-entwickler-1", "a1-entwickler-2"):
            with self.subTest(agent=kennung):
                self.assertFalse(kern.recht(m["agents"][kennung], hr.BAURECHT, m), "kein neuer Agent hat das Recht zu ziehen")
        self.assertEqual(self.overlay("a1-security-1")["tut_rolle"], "mitwirkend")
        self.assertFalse(vergabe.baut("a1-security-1", m))
        for kennung in ("a1-entwickler-1", "a1-entwickler-2"):
            with self.subTest(agent=kennung):
                self.assertNotIn("tut_rolle", self.overlay(kennung))
                self.assertEqual(hr.tut_rolle(kennung, m), "bauend")
                self.assertTrue(vergabe.baut(kennung, m))

    def test_s4_merkmal_deterministisch_aus_dem_profil(self):
        """k4: `hr.nur_pruefend` liest dazu das Werkzeugprofil (`werkzeuge` am Agenten, sonst aus dem Blueprint): `hr.BAU_PROFIL` (umsetzung_code, darf
        committen) ist nie ein reiner Prüfer. Ohne Profil oder mit einem anderen bleibt es bei Recht und Fähigkeiten."""
        m = kern.modell()
        self.assertEqual(hr.BAU_PROFIL, "umsetzung_code")
        self.assertEqual(hr.BAU_PROFIL, hr.ROLLEN_PROFIL[True])
        pruefer = {"id": "x", "chain_link": "K4", "rechte": [], "faehigkeiten": ["security_review"]}
        self.assertTrue(hr.nur_pruefend({**pruefer, "werkzeuge": "umsetzung_text"}, m))
        self.assertTrue(hr.nur_pruefend(pruefer, m), "ohne Profil wie bisher")
        self.assertFalse(hr.nur_pruefend({**pruefer, "werkzeuge": "umsetzung_code"}, m))
        self.assertEqual({hr.nur_pruefend({**pruefer, "werkzeuge": "umsetzung_code"}, m) for _ in range(3)}, {False}, "gleiche Eingabe, gleiche Antwort")
        self.assertEqual(hr.rolle_beim_einstellen("", {**pruefer, "werkzeuge": "umsetzung_code"}, m), ("bauend", False))
        self.assertEqual(hr.rolle_beim_einstellen("", {**pruefer, "werkzeuge": "umsetzung_text"}, m), ("mitwirkend", True))


# O166r: OFFEN und CHANGELOG prüft internes Dokument.


# --- O166s (OPL-166, Basis umbau/umzug-O166r): Verb des E-PO für tut_rolle, hinter dem Schalter des Gründers `tut_rolle_setzen` (aus) -------------------
# Alter Stand (umbau/umzug-O166r): `hr.tut_rolle_setzen`, `hr.TUT_ROLLE_SETZEN_AUS`, `backlog.TUT_ROLLE_SCHALTER` und `backlog.TUT_ROLLE_ERSATZ` fehlen,
# `k9_einschalten_mensch` verweigert den Namen mit `schalter_unbekannt`, das Werkzeug steht weder in `hr.WERKZEUGE` noch auf der Positivliste, OFFEN.md hat
# keinen Teil O166s und CHANGELOG.md keinen Eintrag O166s: Jeder Test dieser Klassen ist dort rot (AttributeError, schalter_unbekannt oder AssertionError).

E_PO = "einheit-a-po"
GRUND_O166S = "Probe O166s"


class O166sAufbau(FirmaTest):
    """Ein reiner Prüfer (Profil umsetzung_text, nur security_review, mitwirkend) und ein Entwickler mit Baurecht (Profil umsetzung_code, mitwirkend) in A1;
    q1-controller-1 ist ein T-UT der fremden Einheit Q."""

    def setUp(self):
        super().setUp()
        plattform_setzen(fachreviews=[SECURITY])
        with self.als(None):
            self.ok(hr.agent_anlegen_mensch("gruender", "a1-security-1", "A1", "Security", "Z", "M", ["security_review"], "umsetzung_text"))
            self.ok(hr.agent_anlegen_mensch("gruender", "a1-entwickler-1", "A1", "Entwickler", "Z", "M", ["cap.code.write"], "umsetzung_code",
                                            tut_rolle="mitwirkend"))

    def ein(self):
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.TUT_ROLLE_SCHALTER, GRUND_O166S))

    def setzen(self, agent, rolle, wer=E_PO):
        with self.als(wer):
            return hr.tut_rolle_setzen(agent, rolle)

    def rollen(self, *kennungen):
        m = kern.modell()
        return {k: hr.tut_rolle(k, m) for k in kennungen}

    def overlay_text(self, kennung):
        pfad = self.home / "laufzeit" / "overlay" / f"{kennung}.json"
        return pfad.read_text(encoding="utf-8") if pfad.exists() else None

    def entschieden(self):
        return [e for e in self.kette() if e["art"] == "hr.tut_rolle_setzen" and e["ergebnis"] == "DECIDED"]


class O166sSchalter(O166sAufbau):
    """k2, k4: Schalter nach dem Muster S-459 (k9), ausgeliefert aus, setzen nur Gruender im eigenen Terminal; kein Agentenweg schaltet ein."""

    def test_s2_schalter_ist_k9_schalter_ausgeliefert_aus(self):
        """Würde rot, wenn der Standard auf an kippte: ohne Zeile in `k9_schalter` ist er aus, und laufzeit/konfiguration.json schaltet ihn nicht ein."""
        self.assertEqual(backlog.TUT_ROLLE_SCHALTER, "tut_rolle_setzen")
        self.assertIn(backlog.TUT_ROLLE_SCHALTER, backlog.K9_SCHALTER)
        self.assertNotIn(backlog.TUT_ROLLE_SCHALTER, kern.KONFIG_STANDARD)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM k9_schalter WHERE schalter = ?", (backlog.TUT_ROLLE_SCHALTER,)).fetchone()[0], 0)
        self.assertFalse(backlog.schalter_an(backlog.TUT_ROLLE_SCHALTER), "ausgeliefert aus")
        kern.konfiguration_setzen(**{backlog.TUT_ROLLE_SCHALTER: True})
        self.assertFalse(backlog.schalter_an(backlog.TUT_ROLLE_SCHALTER), "laufzeit/konfiguration.json zählt nicht")

    def test_s2_negativ_schalter_aus_verweigert_mit_schaltername_ohne_wirkung(self):
        """Aus: REFUSED `tut_rolle_setzen_aus` mit dem Schalternamen, gleich nach der Identität (auch für fremde Rollen, fremde Einheit, unbekannte Agenten
        und Werte), nichts geschrieben: kein Overlay geändert, keine DECIDED-Zeile, die Rollen bleiben."""
        vorher = {k: self.overlay_text(k) for k in ("a1-security-1", "a1-entwickler-1", "a1-autor-1")}
        for wer, agent, rolle in ((E_PO, "a1-autor-1", "mitwirkend"), (E_PO, "a1-entwickler-1", "bauend"), (E_PO, "q1-controller-1", "mitwirkend"),
                                  (E_PO, "niemand", "pruefend"), ("a1-po", "a1-autor-1", "mitwirkend"), ("stabs-agent", "a1-autor-1", "mitwirkend")):
            with self.subTest(wer=wer, agent=agent, rolle=rolle):
                daten = self.nein(self.setzen(agent, rolle, wer), "tut_rolle_setzen_aus")["daten"]
                self.assertEqual(daten["schluessel"], "tut_rolle_setzen")
                self.assertIn("k9_einschalten_mensch", daten["ersatz"])
        with self.als("fremd"):
            self.nein(hr.tut_rolle_setzen("a1-autor-1", "mitwirkend"), "unbekannte_identitaet")
        self.assertEqual({k: self.overlay_text(k) for k in vorher}, vorher)
        self.assertEqual(self.entschieden(), [])
        self.assertEqual(self.rollen("a1-autor-1", "a1-entwickler-1"), {"a1-autor-1": "bauend", "a1-entwickler-1": "mitwirkend"})

    def test_s2_einschalten_nur_gruender_im_eigenen_terminal_mit_nachweis(self):
        with self.als(None):
            self.nein(backlog.k9_einschalten_mensch("gruender", backlog.TUT_ROLLE_SCHALTER, " "), "pflichtfeld_leer:grund")
            self.nein(backlog.k9_einschalten_mensch("sparring", backlog.TUT_ROLLE_SCHALTER, GRUND_O166S), "nur_gruender_terminal")
        self.assertFalse(backlog.schalter_an(backlog.TUT_ROLLE_SCHALTER))
        self.ein()
        self.assertTrue(backlog.schalter_an(backlog.TUT_ROLLE_SCHALTER))
        e = self.letzter("tut_rolle_setzen.einschalten")
        self.assertEqual((e["agent"], e["ergebnis"], e["daten"]["schalter"], e["daten"]["stand"]), ("mensch:gruender", "DECIDED", "tut_rolle_setzen", "an"))
        self.assertNotIn(GRUND_O166S, json.dumps(e, ensure_ascii=False), "der Grund steht nur in der Tabelle")
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.TUT_ROLLE_SCHALTER, GRUND_O166S))
        self.assertFalse(backlog.schalter_an(backlog.TUT_ROLLE_SCHALTER), "jüngste Zeile gilt, abtrennbar")
        self.nein(self.setzen("a1-autor-1", "mitwirkend"), "tut_rolle_setzen_aus")

    def test_s2_negativ_kein_agentenweg_schaltet_ein(self):
        """Kein Weg außer Gruender im eigenen Terminal: kein Agent (E-PO, E-AM, T-PO, T-UT, Stab, Architekt), keine Stab-Sitzung, kein Takt, nicht der Architekt
        über Chat-Wort, Dauerauftrag oder Vollmacht, nicht das Sparring; jeder verweigert `nur_gruender_terminal`, keine Zeile, der Schalter bleibt aus."""
        kontexte = {
            "stab_sitzung": kern.plattform_kontext("cli", herkunft="sitzung:S-1"),
            "takt": kern.plattform_kontext("takt", herkunft="takt"),
            "chat": architekt("chat"),
            "dauerauftrag": architekt("dauerauftrag"),
            "vollmacht": {**architekt("chat"), "herkunft": "vollmacht", "auftrag": {"art": "vollmacht"}},
        }
        for weg in (backlog.k9_einschalten_mensch, backlog.k9_ausschalten_mensch):
            for agent in (E_PO, "einheit-a-teamcoach", "a1-po", "a1-autor-1", "stabs-agent", "unternehmensarchitekt"):
                with self.subTest(weg=weg.__name__, agent=agent), self.als(agent):
                    self.nein(weg("gruender", backlog.TUT_ROLLE_SCHALTER, GRUND_O166S), "nur_gruender_terminal")
            for name, kontext in kontexte.items():
                with self.subTest(weg=weg.__name__, kontext=name), kern.im_kontext(kontext):
                    self.nein(weg("gruender", backlog.TUT_ROLLE_SCHALTER, GRUND_O166S), "nur_gruender_terminal")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM k9_schalter WHERE schalter = ?", (backlog.TUT_ROLLE_SCHALTER,)).fetchone()[0], 0)
        self.assertFalse(backlog.schalter_an(backlog.TUT_ROLLE_SCHALTER))
        self.nein(self.setzen("a1-autor-1", "mitwirkend"), "tut_rolle_setzen_aus")

    def test_s2_negativ_kein_werkzeug_schaltet_ein(self):
        """Kein MCP-Werkzeug setzt den Schalter: Über den echten Server hr bietet sich nur das Verb an, und es verweigert ausgeschaltet; kein Werkzeug einer
        Plattform heißt wie ein Weg zum Schalten."""
        s = Sitzung("hr", {**os.environ, "COASE_AGENT": E_PO})
        self.addCleanup(s.schliessen)
        namen = {w["name"] for w in s.anfrage("tools/list")["result"]["tools"]}
        self.assertIn("tut_rolle_setzen", namen)
        self.assertFalse({n for n in namen if "einschalten" in n or "schalter" in n or "k9" in n})
        antwort = s.anfrage("tools/call", {"name": "tut_rolle_setzen", "arguments": {"agent": "a1-autor-1", "tut_rolle": "mitwirkend"}})
        self.assertTrue(antwort["result"]["isError"], antwort)
        self.assertTrue(antwort["result"]["content"][0]["text"].startswith("REFUSED tut_rolle_setzen_aus"), antwort)
        self.assertEqual(s.schliessen(), b"")
        alle = {w.werkzeug["name"] for modul in (hr, backlog) for w in modul.WERKZEUGE}
        self.assertFalse({n for n in alle if n.startswith("k9") or "einschalten" in n})
        self.assertFalse(backlog.schalter_an(backlog.TUT_ROLLE_SCHALTER))
        self.assertEqual(self.rollen("a1-autor-1"), {"a1-autor-1": "bauend"})


class O166sVerb(O166sAufbau):
    """k1, k3, k4 bei eingeschaltetem Schalter: E-PO, eigene Einheit, Baurecht für bauend, Kettenzeile vor dem Schreiben."""

    def setUp(self):
        super().setUp()
        self.ein()

    def test_s1_werkzeug_auf_der_positivliste_und_im_angebot(self):
        self.assertIn("tut_rolle_setzen", profile.werkzeug_positivliste()["hr"])
        werkzeug = {w.werkzeug["name"]: w for w in hr.WERKZEUGE}["tut_rolle_setzen"]
        self.assertEqual(werkzeug.werkzeug["inputSchema"]["required"], ["agent", "tut_rolle"])
        self.assertFalse(werkzeug.werkzeug["liest"])

    def test_s4_e_po_setzt_mitwirkend_wirkt_mit_kettenzeile(self):
        """Der E-PO setzt einen bauenden T-UT seiner Einheit (a1-autor-1 aus dem Modell) auf mitwirkend: Die Rolle gilt (`hr.tut_rolle`), die Vergabe weckt
        und lässt ihn nicht mehr ziehen (`vergabe.baut`); die Kettenzeile nennt wer (E-PO), was (hr.tut_rolle_setzen, vorher, rolle), wann und wie."""
        self.assertTrue(vergabe.baut("a1-autor-1", kern.modell()))
        antwort = self.ok(self.setzen("a1-autor-1", "mitwirkend"))
        self.assertEqual((antwort["id"], antwort["einheit"], antwort["vorher"], antwort["tut_rolle"]), ("a1-autor-1", "A", "bauend", "mitwirkend"))
        m = kern.modell()
        self.assertEqual(hr.tut_rolle("a1-autor-1", m), "mitwirkend")
        self.assertFalse(vergabe.baut("a1-autor-1", m))
        self.assertEqual(json.loads(self.overlay_text("a1-autor-1")), {"id": "a1-autor-1", "tut_rolle": "mitwirkend"})
        zeile = self.letzter("hr.tut_rolle_setzen")
        self.assertEqual((zeile["agent"], zeile["ergebnis"]), (E_PO, "DECIDED"))
        self.assertEqual(zeile["daten"], {"id": "a1-autor-1", "einheit": "A", "team": "A1", "vorher": "bauend", "rolle": "mitwirkend"})
        self.assertTrue(zeile["ts"])
        self.assertIn("weg", zeile["wie"])
        self.assertEqual((m["agents"]["a1-autor-1"].get("werkzeuge"), kern.recht(m["agents"]["a1-autor-1"], hr.BAURECHT, m)), (None, True),
                         "Profil und Rechte bleiben")

    def test_s4_bauend_fuer_t_ut_mit_baurecht_wirkt(self):
        """Ein mitwirkender T-UT mit dem Profil umsetzung_code (`hr.BAU_PROFIL`) wird bauend; ein vorhandenes Overlay behält seine übrigen Felder."""
        vorher = json.loads(self.overlay_text("a1-entwickler-1"))
        self.assertEqual(self.ok(self.setzen("a1-entwickler-1", "bauend"))["tut_rolle"], "bauend")
        nachher = json.loads(self.overlay_text("a1-entwickler-1"))
        self.assertEqual(nachher, {**vorher, "tut_rolle": "bauend"})
        m = kern.modell()
        self.assertEqual(hr.tut_rolle("a1-entwickler-1", m), "bauend")
        self.assertTrue(vergabe.baut("a1-entwickler-1", m))
        self.assertEqual(self.letzter("hr.tut_rolle_setzen")["daten"]["vorher"], "mitwirkend")

    def test_s3_negativ_bauend_fuer_reinen_pruefer_verweigert_rolle_unveraendert(self):
        """Ein reiner Prüfer wird über das Verb nie bauend: REFUSED `tut_rolle_lockert` (mit `erlaubt` und dem Merkmal `baurecht`), vor jedem Schreiben;
        auch ein T-UT ohne das Profil umsetzung_code bekommt bauend nicht zurück."""
        vorher = self.overlay_text("a1-security-1")
        daten = self.nein(self.setzen("a1-security-1", "bauend"), "tut_rolle_lockert")["daten"]
        self.assertEqual((daten["rolle"], daten["erlaubt"], daten["baurecht"]), ("bauend", ["mitwirkend"], "umsetzung_code"))
        self.assertEqual(self.overlay_text("a1-security-1"), vorher)
        self.assertEqual(self.rollen("a1-security-1"), {"a1-security-1": "mitwirkend"})
        self.assertFalse(vergabe.baut("a1-security-1", kern.modell()))
        self.ok(self.setzen("a1-autor-1", "mitwirkend"))
        self.nein(self.setzen("a1-autor-1", "bauend"), "tut_rolle_lockert")
        self.assertEqual(self.rollen("a1-autor-1"), {"a1-autor-1": "mitwirkend"})
        self.assertEqual([e["daten"]["id"] for e in self.entschieden()], ["a1-autor-1"])

    def test_s1_negativ_fremde_einheit_verweigert(self):
        """Fremde Einheit: der E-PO von A für einen T-UT von Q (`ausserhalb_einheit`), der E-PO von Q für einen T-UT von A ebenso; nichts geschrieben."""
        self.assertEqual(self.nein(self.setzen("q1-controller-1", "mitwirkend"), "ausserhalb_einheit")["daten"]["einheit"], "Q")
        self.nein(self.setzen("a1-autor-1", "mitwirkend", wer="einheit-q-po"), "ausserhalb_einheit")
        self.assertIsNone(self.overlay_text("q1-controller-1"))
        self.assertEqual(self.rollen("q1-controller-1", "a1-autor-1"), {"q1-controller-1": "bauend", "a1-autor-1": "bauend"})
        self.assertEqual(self.entschieden(), [])
        self.assertEqual(self.ok(self.setzen("q1-controller-1", "mitwirkend", wer="einheit-q-po"))["einheit"], "Q", "die eigene Einheit geht")

    def test_s1_negativ_nur_der_e_po_nur_t_ut_nur_werte_der_plattform(self):
        """Nur der E-PO (nicht E-AM, T-PO, T-AM, T-UT, Stab, Architekt); nur ein T-UT (nicht T-PO, T-AM, E-PO, Unbekannte); nur bauend oder mitwirkend;
        gleiche Rolle verweigert `tut_rolle_unveraendert`. Nichts geschrieben."""
        for wer in ("einheit-a-teamcoach", "a1-po", "a1-teamcoach", "a1-autor-2", "stabs-agent", "unternehmensarchitekt"):
            with self.subTest(wer=wer):
                self.nein(self.setzen("a1-autor-1", "mitwirkend", wer), "nur_e_po")
        for agent, grund in (("a1-po", "kein_tut"), ("a1-teamcoach", "kein_tut"), (E_PO, "kein_tut"), ("niemand", "agent_unbekannt")):
            with self.subTest(agent=agent):
                self.nein(self.setzen(agent, "mitwirkend"), grund)
        for wert in ("pruefend", "", " mitwirkend", "Bauend", 3):
            with self.subTest(wert=wert):
                self.assertEqual(self.nein(self.setzen("a1-autor-1", wert), "tut_rolle_unbekannt")["daten"]["erlaubt"], ["bauend", "mitwirkend"])
        self.nein(self.setzen("a1-autor-1", "bauend"), "tut_rolle_lockert")  # ohne Profil umsetzung_code auch nicht als gleiche Rolle
        self.nein(self.setzen("a1-entwickler-1", "mitwirkend"), "tut_rolle_unveraendert")
        self.assertEqual(self.entschieden(), [])
        self.assertIsNone(self.overlay_text("a1-autor-1"))
        self.assertEqual({e["ergebnis"] for e in self.kette() if e["art"] == "hr.tut_rolle_setzen"}, {"REFUSED"})

    def test_s1_kettenzeile_und_overlay_nur_zusammen(self):
        """O166t (geänderte Erwartung, k1 „nie Wirkung ohne Spur“): Scheitert die Kettenzeile, bleibt das alte Overlay und keine DECIDED-Zeile entsteht.
        Scheitert das Schreiben des Overlays, steht die DECIDED-Zeile schon (Versuch), dahinter die Weigerung `tut_rolle_overlay_gescheitert` (Scheitern),
        das Overlay bleibt alt. In beiden Fällen bleibt die Rolle, und die Weigerung steht als REFUSED in der Kette. Nie ein geändertes Overlay ohne DECIDED."""
        echt_nachweis, echt_schreiben = kern.nachweis, kern.json_schreiben

        def schreiben_scheitert(pfad, *a, **k):
            if Path(pfad).name == "a1-entwickler-1.json":
                raise OSError("Platte voll")
            return echt_schreiben(pfad, *a, **k)

        def kette_scheitert(art, *a, **k):
            if art == "hr.tut_rolle_setzen" and (a[1:2] or [k.get("ergebnis", "DECIDED")])[0] == "DECIDED":
                raise OSError("Kette nicht schreibbar")
            return echt_nachweis(art, *a, **k)

        vorher = self.overlay_text("a1-entwickler-1")
        for name, ersatz, grund, versuche in (("kette", mock.patch.object(kern, "nachweis", kette_scheitert), "interner_fehler:OSError", 0),
                                              ("overlay", mock.patch.object(kern, "json_schreiben", schreiben_scheitert), "tut_rolle_overlay_gescheitert", 1)):
            with self.subTest(scheitert=name):
                with ersatz, self.als(E_PO):
                    antwort = hr.tut_rolle_setzen("a1-entwickler-1", "bauend")
                self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", grund))
                self.assertEqual(self.overlay_text("a1-entwickler-1"), vorher)
                self.assertEqual(len(self.entschieden()), versuche)
                self.assertEqual(self.rollen("a1-entwickler-1"), {"a1-entwickler-1": "mitwirkend"})
                self.assertEqual(self.letzter("hr.tut_rolle_setzen")["ergebnis"], "REFUSED")
        self.ok(self.setzen("a1-entwickler-1", "bauend"))
        self.assertEqual([e["daten"]["rolle"] for e in self.entschieden()], ["bauend", "bauend"], "der Versuch und die Zeile mit dem Overlay")
        self.assertEqual(self.letzter("hr.tut_rolle_setzen")["ergebnis"], "DECIDED")
        self.assertEqual(self.rollen("a1-entwickler-1"), {"a1-entwickler-1": "bauend"})


# --- O166t (Nachbesserung O166s nach blinder Prüfung, BEFUNDE-O166s.json; Basis umbau/umzug-O166s 27bd2d7a) -----------------------------------------------
# Alter Stand (O166s): `hr.tut_rolle_setzen` schrieb in einer Transaktion erst das Overlay (os.replace), dann die Kettenzeile, und las das Overlay vor der
# Transaktion. Darum ist dort rot: Beim Ersetzen des Overlays fehlte die DECIDED-Zeile (k1); scheiterte die Kettenzeile, war das Overlay schon ersetzt und
# wurde zurückgeschrieben; scheiterte das Overlay, gab es weder Versuch noch `tut_rolle_overlay_gescheitert` in der Kette; eine Archivierung zwischen Lesen und
# Schreiben verschwand (status aktiv, DECIDED, k2); CHANGELOG und OFFEN hatten keinen Teil O166t (k3, k4).

class _ArchivierenBei:
    """Ersatz für `kern.transaktion`: Beim `nummer`-ten Öffnen aus `hr.tut_rolle_setzen` archiviert der E-PO vorher `agent` über das echte Werkzeug
    (`agent_archivieren`, mit der echten Transaktion), danach öffnet die echte. Alle anderen Aufrufe gehen unverändert durch."""

    def __init__(self, test, agent, nummer):
        self.test, self.agent, self.nummer, self.echt, self.zaehler = test, agent, nummer, kern.transaktion, [0]

    def __call__(self):
        return _ArchivierenBeiTransaktion(self)


class _ArchivierenBeiTransaktion:
    def __init__(self, ersatz):
        self.ersatz, self.cm = ersatz, None

    def __enter__(self):
        e = self.ersatz
        if sys._getframe(1).f_code.co_name == "tut_rolle_setzen":
            e.zaehler[0] += 1
            if e.zaehler[0] == e.nummer:
                with mock.patch.object(kern, "transaktion", e.echt), e.test.als(E_PO):
                    e.test.ok(hr.agent_archivieren(e.agent, "Probe O166t"))
        self.cm = e.echt()
        return self.cm.__enter__()

    def __exit__(self, *fehler):
        return self.cm.__exit__(*fehler)


class O166tSpur(O166sAufbau):
    """k1: Nie Wirkung ohne Spur. Die DECIDED-Zeile ist geschrieben und committet, bevor das Overlay ersetzt wird."""

    def setUp(self):
        super().setUp()
        self.ein()

    def test_s1_kettenzeile_committet_vor_dem_overlay(self):
        """Im Moment, in dem `kern.json_schreiben` das Overlay ersetzt, steht die DECIDED-Zeile in der Kette und ist committet (Kopf `nachweis_kopf`,
        gelesen über eine zweite Verbindung, reicht bis zu ihr); das Overlay ist noch das alte. Danach gilt die neue Rolle."""
        echt = kern.json_schreiben
        gesehen = []
        vorher = self.overlay_text("a1-entwickler-1")

        def schreiben(pfad, *a, **k):
            if Path(pfad).name == "a1-entwickler-1.json":
                zeilen = [e for e in self.kette() if e["art"] == "hr.tut_rolle_setzen" and e["ergebnis"] == "DECIDED"]
                with kern.lesen() as db:
                    kopf = db.execute("SELECT seq FROM nachweis_kopf WHERE id = 1").fetchone()["seq"]
                gesehen.append(([z["seq"] for z in zeilen], kopf, self.overlay_text("a1-entwickler-1")))
            return echt(pfad, *a, **k)

        with mock.patch.object(kern, "json_schreiben", schreiben):
            antwort = self.ok(self.setzen("a1-entwickler-1", "bauend"))
        self.assertEqual(antwort["tut_rolle"], "bauend")
        self.assertEqual(len(gesehen), 1, "genau ein Ersetzen des Overlays")
        decided, kopf, overlay_dabei = gesehen[0]
        self.assertEqual(len(decided), 1, "die DECIDED-Zeile steht vor dem Ersetzen")
        self.assertGreaterEqual(kopf, decided[0], "und ist committet")
        self.assertEqual(overlay_dabei, vorher, "das Overlay ist bis dahin unverändert")
        self.assertEqual(self.rollen("a1-entwickler-1"), {"a1-entwickler-1": "bauend"})

    def test_s1_negativ_nachweis_scheitert_overlay_unveraendert(self):
        """Scheitert die Kettenzeile, wird das Overlay nie angefasst (kein Aufruf von `kern.json_schreiben` für es), es bleibt byte-gleich, keine DECIDED-Zeile,
        das Verb verweigert. Auch ohne Overlay im Bestand (a1-autor-1 aus dem Modell) entsteht keine Datei."""
        echt_nachweis, echt_schreiben = kern.nachweis, kern.json_schreiben
        geschrieben = []

        def kette_scheitert(art, *a, **k):
            if art == "hr.tut_rolle_setzen" and k.get("ergebnis", "DECIDED") == "DECIDED" and not a[1:2]:
                raise OSError("Kette nicht schreibbar")
            return echt_nachweis(art, *a, **k)

        def schreiben(pfad, *a, **k):
            geschrieben.append(Path(pfad).name)
            return echt_schreiben(pfad, *a, **k)

        for agent, rolle in (("a1-entwickler-1", "bauend"), ("a1-autor-1", "mitwirkend")):
            with self.subTest(agent=agent):
                vorher = self.overlay_text(agent)
                with mock.patch.object(kern, "nachweis", kette_scheitert), mock.patch.object(kern, "json_schreiben", schreiben):
                    self.nein(self.setzen(agent, rolle), "interner_fehler:OSError")
                self.assertNotIn(f"{agent}.json", geschrieben)
                self.assertEqual(self.overlay_text(agent), vorher)
        self.assertEqual(self.entschieden(), [])
        self.assertEqual(self.rollen("a1-entwickler-1", "a1-autor-1"), {"a1-entwickler-1": "mitwirkend", "a1-autor-1": "bauend"})

    def test_s1_negativ_overlay_scheitert_kette_zeigt_versuch_und_scheitern(self):
        """Scheitert das Ersetzen des Overlays, bleibt es unverändert; die Kette zeigt den Versuch (DECIDED) und direkt dahinter das Scheitern (REFUSED
        `tut_rolle_overlay_gescheitert`); die Antwort nennt die Nummer des Versuchs und den Fehlertyp, die Rolle bleibt."""
        echt = kern.json_schreiben

        def schreiben_scheitert(pfad, *a, **k):
            if Path(pfad).name == "a1-entwickler-1.json":
                raise OSError("Platte voll")
            return echt(pfad, *a, **k)

        vorher = self.overlay_text("a1-entwickler-1")
        with mock.patch.object(kern, "json_schreiben", schreiben_scheitert):
            antwort = self.nein(self.setzen("a1-entwickler-1", "bauend"), hr.TUT_ROLLE_OVERLAY_GESCHEITERT)
        self.assertEqual(hr.TUT_ROLLE_OVERLAY_GESCHEITERT, "tut_rolle_overlay_gescheitert")
        self.assertEqual(self.overlay_text("a1-entwickler-1"), vorher)
        zeilen = [e for e in self.kette() if e["art"] == "hr.tut_rolle_setzen"]
        self.assertEqual([e["ergebnis"] for e in zeilen[-2:]], ["DECIDED", "REFUSED"])
        versuch, scheitern = zeilen[-2:]
        self.assertEqual(scheitern["seq"], versuch["seq"] + 1, "das Scheitern folgt unmittelbar auf den Versuch")
        self.assertEqual(scheitern["daten"]["grund"], "tut_rolle_overlay_gescheitert")
        self.assertEqual(versuch["daten"], {"id": "a1-entwickler-1", "einheit": "A", "team": "A1", "vorher": "mitwirkend", "rolle": "bauend"})
        self.assertEqual((antwort["daten"]["versuch"], antwort["daten"]["fehler"], antwort["daten"]["id"]), (versuch["seq"], "OSError", "a1-entwickler-1"))
        self.assertEqual(self.rollen("a1-entwickler-1"), {"a1-entwickler-1": "mitwirkend"})
        self.assertFalse(vergabe.baut("a1-entwickler-1", kern.modell()))


class O166tSperre(O166sAufbau):
    """k2: Das Overlay wird unter der Sperre der Transaktion (dieselbe wie `agent_archivieren`) neu gelesen und verglichen; ein archivierter T-UT bleibt
    archiviert."""

    def setUp(self):
        super().setUp()
        self.ein()

    def archiviert(self, agent):
        return json.loads(self.overlay_text(agent)).get("status")

    def test_s2_negativ_archivierung_zwischen_lesen_und_schreiben_bleibt(self):
        """Der E-PO archiviert a1-entwickler-1, nachdem `tut_rolle_setzen` das Overlay gelesen hat und bevor es unter der Sperre schreibt: REFUSED
        `tut_rolle_overlay_geaendert`, status bleibt archiviert (mit Grund und Archivierer), kein `tut_rolle` geschrieben, keine DECIDED-Zeile. Ein neuer
        Aufruf verweigert danach `kein_tut`."""
        with mock.patch.object(kern, "transaktion", _ArchivierenBei(self, "a1-entwickler-1", 1)):
            antwort = self.nein(self.setzen("a1-entwickler-1", "bauend"), hr.TUT_ROLLE_OVERLAY_GEAENDERT)
        self.assertEqual(hr.TUT_ROLLE_OVERLAY_GEAENDERT, "tut_rolle_overlay_geaendert")
        self.assertNotIn("versuch", antwort["daten"])
        overlay = json.loads(self.overlay_text("a1-entwickler-1"))
        self.assertEqual((overlay["status"], overlay["archiviert_von"], overlay["archiviert_grund"], overlay["tut_rolle"]),
                         ("archiviert", E_PO, "Probe O166t", "mitwirkend"))
        self.assertEqual(self.entschieden(), [])
        self.assertEqual(self.letzter("hr.agent_archivieren")["ergebnis"], "DECIDED")
        self.nein(self.setzen("a1-entwickler-1", "bauend"), "kein_tut")
        self.assertEqual(self.archiviert("a1-entwickler-1"), "archiviert")

    def test_s2_negativ_archivierung_zwischen_kettenzeile_und_overlay_bleibt(self):
        """Archiviert der E-PO zwischen der committeten Kettenzeile und dem Schreiben, liest das Verb unter der Sperre neu, schreibt nicht und verweigert
        `tut_rolle_overlay_geaendert` mit der Nummer des Versuchs (Versuch und Scheitern in der Kette); status bleibt archiviert. Auch für einen Agenten ohne
        Overlay im Bestand (a1-autor-1 aus dem Modell)."""
        for agent, rolle, vorher in (("a1-entwickler-1", "bauend", "mitwirkend"), ("a1-autor-1", "mitwirkend", "bauend")):
            with self.subTest(agent=agent):
                with mock.patch.object(kern, "transaktion", _ArchivierenBei(self, agent, 2)):
                    antwort = self.nein(self.setzen(agent, rolle), hr.TUT_ROLLE_OVERLAY_GEAENDERT)
                overlay = json.loads(self.overlay_text(agent))
                self.assertEqual(overlay["status"], "archiviert")
                self.assertEqual(overlay.get("tut_rolle", "bauend"), vorher, "die Rolle ist nicht geschrieben")
                zeilen = [e for e in self.kette() if e["art"] == "hr.tut_rolle_setzen"]
                self.assertEqual([e["ergebnis"] for e in zeilen[-2:]], ["DECIDED", "REFUSED"])
                self.assertEqual(antwort["daten"]["versuch"], zeilen[-2]["seq"])
                self.assertEqual(zeilen[-1]["daten"]["grund"], "tut_rolle_overlay_geaendert")
                self.assertNotIn(agent, [t["agent"] for t in hr.tut("A1", kern.modell())])

    def test_s2_ohne_abweichung_wirkt_wie_bisher(self):
        """Gegenprobe: Ohne Archivierung dazwischen öffnet das Verb zwei Transaktionen (Kettenzeile, dann Overlay) und wirkt; das übrige Overlay bleibt."""
        ersatz = _ArchivierenBei(self, "a1-entwickler-1", 99)
        vorher = json.loads(self.overlay_text("a1-entwickler-1"))
        with mock.patch.object(kern, "transaktion", ersatz):
            self.ok(self.setzen("a1-entwickler-1", "bauend"))
        self.assertEqual(ersatz.zaehler[0], 2, "Kettenzeile und Overlay je unter der Sperre")
        self.assertEqual(json.loads(self.overlay_text("a1-entwickler-1")), {**vorher, "tut_rolle": "bauend"})
        self.assertEqual(self.archiviert("a1-entwickler-1"), "aktiv")


class O166tDoku(FirmaTest):
    """k3: kein neuer Weg über die CLI. Die Begründung im CHANGELOG und den Teil O166t in OFFEN prüft internes Dokument."""

    def test_s3_mcp_werkzeug_bleibt_kein_cli_weg(self):
        self.assertIn("tut_rolle_setzen", {w.werkzeug["name"] for w in hr.WERKZEUGE})
        quelle = (PLATTFORMEN_ORDNER / "cli.py").read_text(encoding="utf-8")
        for teil in ("tut_rolle_setzen", "rolle-setzen", "rolle_setzen"):
            with self.subTest(fehlt=teil):
                self.assertNotIn(teil, quelle)


# --- O166u (letzte Nachbesserung O166t, BEFUNDE-O166t.json; Basis umbau/umzug-O166t e75c8254) -------------------------------------------------------------
# Alter Stand (O166t): Die REFUSED-Zeile von `tut_rolle_overlay_gescheitert` und `tut_rolle_overlay_geaendert` trug in der Kette nur `grund`; Agent und
# Versuch standen nur in der Antwort. Darum ist dort rot: Die Kettenzeile nennt weder `id` noch `versuch` (k1); CHANGELOG und OFFEN haben keinen Teil O166u (k2).

class O166uKette(O166sAufbau):
    """k1 (Befund 1): Die REFUSED-Zeile nennt in der Kette selbst den Agenten (`id`) und den Versuch (`versuch` = seq der DECIDED-Zeile)."""

    def setUp(self):
        super().setUp()
        self.ein()

    def verweigert(self, grund):
        return [e for e in self.kette() if e["art"] == "hr.tut_rolle_setzen" and e["ergebnis"] == "REFUSED" and e["daten"]["grund"] == grund]

    @staticmethod
    def eigen(daten):
        """Die Daten einer REFUSED-Zeile ohne die Felder, die `kern.nachweis` jeder REFUSED-Zeile gibt (`handlung`, `freigabe_art`)."""
        return {f: w for f, w in daten.items() if f not in ("handlung", "freigabe_art")}

    def zuordnen(self, scheitern):
        """Wie ein Leser der Kette: die DECIDED-Zeile, die die REFUSED-Zeile über `versuch` nennt, mit demselben Agenten."""
        treffer = [e for e in self.kette() if e["seq"] == scheitern["daten"]["versuch"]]
        self.assertEqual(len(treffer), 1)
        self.assertEqual((treffer[0]["art"], treffer[0]["ergebnis"], treffer[0]["daten"]["id"]), ("hr.tut_rolle_setzen", "DECIDED", scheitern["daten"]["id"]))
        return treffer[0]

    def test_s1_gescheitert_nennt_agent_und_versuch_in_der_kette(self):
        """Scheitert das Ersetzen des Overlays, steht in der REFUSED-Zeile `tut_rolle_overlay_gescheitert` genau {grund, id, versuch}; `versuch` ist die seq
        der DECIDED-Zeile desselben Agenten. Gegenprobe: Andere Weigerungen des Verbs tragen in der Kette weiter nur `grund`."""
        echt = kern.json_schreiben

        def schreiben_scheitert(pfad, *a, **k):
            if Path(pfad).name == "a1-entwickler-1.json":
                raise OSError("Platte voll")
            return echt(pfad, *a, **k)

        with mock.patch.object(kern, "json_schreiben", schreiben_scheitert):
            antwort = self.nein(self.setzen("a1-entwickler-1", "bauend"), hr.TUT_ROLLE_OVERLAY_GESCHEITERT)
        (scheitern,) = self.verweigert(hr.TUT_ROLLE_OVERLAY_GESCHEITERT)
        versuch = self.zuordnen(scheitern)
        self.assertEqual(self.eigen(scheitern["daten"]), {"grund": "tut_rolle_overlay_gescheitert", "id": "a1-entwickler-1", "versuch": versuch["seq"]})
        self.assertEqual(antwort["daten"]["versuch"], versuch["seq"], "Antwort und Kette nennen denselben Versuch")
        self.assertNotIn("fehler", scheitern["daten"], "der Fehlertyp bleibt in der Antwort")
        for agent, rolle, grund in (("a1-entwickler-1", "mitwirkend", "tut_rolle_unveraendert"), ("q1-controller-1", "mitwirkend", "ausserhalb_einheit"),
                                    ("a1-security-1", "bauend", "tut_rolle_lockert")):
            with self.subTest(gegenprobe=grund):
                self.nein(self.setzen(agent, rolle), grund)
                self.assertEqual(self.eigen(self.verweigert(grund)[-1]["daten"]), {"grund": grund})
        self.assertEqual(kern.Verweigert("x", id="y").kette, {}, "ohne Angabe nennt eine Weigerung in der Kette nur ihren Grund")

    def test_s1_geaendert_nach_der_kettenzeile_nennt_agent_und_versuch_in_der_kette(self):
        """Archiviert der E-PO zwischen der committeten Kettenzeile und dem Schreiben, steht die Zeile von `agent_archivieren` zwischen Versuch und
        Scheitern; die REFUSED-Zeile `tut_rolle_overlay_geaendert` nennt trotzdem in der Kette den Agenten und den Versuch, die Zuordnung gelingt ohne die
        Antwort. Auch für einen Agenten ohne Overlay im Bestand (a1-autor-1 aus dem Modell)."""
        for agent, rolle in (("a1-entwickler-1", "bauend"), ("a1-autor-1", "mitwirkend")):
            with self.subTest(agent=agent):
                with mock.patch.object(kern, "transaktion", _ArchivierenBei(self, agent, 2)):
                    antwort = self.nein(self.setzen(agent, rolle), hr.TUT_ROLLE_OVERLAY_GEAENDERT)
                scheitern = self.verweigert(hr.TUT_ROLLE_OVERLAY_GEAENDERT)[-1]
                versuch = self.zuordnen(scheitern)
                self.assertEqual(self.eigen(scheitern["daten"]), {"grund": "tut_rolle_overlay_geaendert", "id": agent, "versuch": versuch["seq"]})
                self.assertEqual(antwort["daten"]["versuch"], versuch["seq"])
                dazwischen = [e["art"] for e in self.kette() if versuch["seq"] < e["seq"] < scheitern["seq"]]
                self.assertIn("hr.agent_archivieren", dazwischen, "die REFUSED-Zeile folgt hier nicht unmittelbar")

    def test_s1_negativ_geaendert_vor_der_kettenzeile_nennt_agent_ohne_versuch(self):
        """Weicht das Overlay schon vor der Kettenzeile ab, gibt es keinen Versuch: Die REFUSED-Zeile nennt den Agenten, aber keinen `versuch`, und keine
        DECIDED-Zeile entsteht."""
        with mock.patch.object(kern, "transaktion", _ArchivierenBei(self, "a1-entwickler-1", 1)):
            self.nein(self.setzen("a1-entwickler-1", "bauend"), hr.TUT_ROLLE_OVERLAY_GEAENDERT)
        (scheitern,) = self.verweigert(hr.TUT_ROLLE_OVERLAY_GEAENDERT)
        self.assertEqual(self.eigen(scheitern["daten"]), {"grund": "tut_rolle_overlay_geaendert", "id": "a1-entwickler-1"})
        self.assertEqual(self.entschieden(), [])


# O166u: OFFEN und CHANGELOG prüft internes Dokument.
