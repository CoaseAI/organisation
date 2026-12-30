"""S-1664: Der E-PO ersetzt in der eigenen Einheit eine festgefahrene Adhoc durch eine neue, hinter einem eigenen Schalter, ausgeliefert aus.

Checked by: S-1664:k1, k2, k3."""
import contextlib
import contextvars
import io
import json
import os
import threading
import unittest
from datetime import timedelta
from unittest import mock

from hilfe import schreibe_json
from test_c_k4_adhoc import E_AM, E_PO, Helfer
from test_handlung_weg import architekt
from test_launcher import LauferTest

import adhoc
import backlog
import cli
import handlung_weg
import kern
import planung
import plattformschalter
import profile
import takt

SPUREN = ("eintraege", "adhoc", "adhoc_typen", "story_vorgaenger", "adhoc_ersetzungen")
ERSATZ = {"was": "Zugang über das zweite Konto klären", "erwartet": "Zugang besteht", "erwartet_typ": "befund", "empfaenger": E_AM}


class Basis(Helfer, LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()
        self.story = self.story_bereit()
        with self.als("stabs-agent"), kern.transaktion() as db:
            self.alt, = adhoc.zum_konsequenzimpuls(db, E_PO, "SI-1", self.story,
                                                   [{"was": "Zugang klären", "erwartet": "Zugang besteht", "erwartet_typ": "befund", "empfaenger": "a1-po"}])

    def schalter_ein(self):
        with self.als(None):
            self.ok(adhoc.ersetzen_einschalten_mensch("gruender", "Fixture"))

    def ersetzen(self, akteur=E_PO, kennung=None, grund="Eigner reagiert nicht", **felder):
        with self.als(akteur):
            return backlog.adhoc_ersetzen(kennung or self.alt, grund, **{**ERSATZ, **felder})

    def stand(self):
        with kern.lesen() as db:
            return {t: [tuple(z) for z in db.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in SPUREN}

    def verweigert_ohne_spur(self, weigerung, **aufruf):
        vorher = self.stand()
        self.nein(self.ersetzen(**aufruf), weigerung)
        self.assertEqual(self.stand(), vorher)

    def archivieren(self, agent):
        pfad = self.home / "laufzeit" / "modell.json"
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        next(a for a in modell["agents"] if a["id"] == agent)["status"] = "archiviert"
        schreibe_json(pfad, modell)

    def neuschnitt_ein(self):
        pfad = self.home / "laufzeit" / "modell.json"
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        modell["platforms"][plattformschalter.NEUSCHNITT] = {"ein": True}
        schreibe_json(pfad, modell)

    @contextlib.contextmanager
    def ohne_agentendatei(self):
        """Der Lauf an a1-po kommt nicht zustande (`keine_agentendatei`): Der Eigner wird nicht geweckt."""
        datei = kern.agenten_ordner() / "a1-po.md"
        inhalt = datei.read_text(encoding="utf-8")
        datei.unlink()
        try:
            yield
        finally:
            datei.write_text(inhalt, encoding="utf-8")

    def durchgang(self, **werte):
        """Ein ganzer Durchgang des Takts; liefert seine Daten und darin die Versuche am Adhoc."""
        daten = self.ok(takt.einmal(**werte))
        return daten, [g for g in daten["gestartet"] if g["gegenstand"] == self.alt]

    def wecken(self, startet=False):
        """Ein Durchgang mit genau einem Weckversuch am Adhoc. startet=False: Der Lauf kommt nicht zustande."""
        with contextlib.nullcontext() if startet else self.ohne_agentendatei():
            _, (versuch,) = self.durchgang()
        return versuch

    def arbeit(self):
        return next(a for a in takt.faellige_arbeit()[0] if a["art"] == "adhoc" and a["gegenstand"] == self.alt)

    def gelegenheiten(self):
        return self.zeile("SELECT COUNT(*) FROM adhoc_gelegenheiten")[0]


class Schalter(Basis):
    def test_ausgeliefert_aus_und_aufruf_verweigert_ohne_spur(self):
        self.archivieren("a1-po")
        with kern.lesen() as db:
            self.assertFalse(adhoc.ersetzen_an(db))
        self.verweigert_ohne_spur("adhoc_ersetzen_aus")

    def test_eigener_schalter_getrennt_vom_schliessen_und_neuschnitt(self):
        with self.als(None):
            self.ok(adhoc.einschalten_mensch("gruender", "nur Schließen"))
        with kern.lesen() as db:
            self.assertEqual((adhoc.schliessen_an(db), adhoc.ersetzen_an(db)), (True, False))
        self.schalter_ein()
        with self.als(None):
            self.ok(adhoc.ausschalten_mensch("gruender", "Schließen wieder aus"))
        with kern.lesen() as db:
            self.assertEqual((adhoc.schliessen_an(db), adhoc.ersetzen_an(db)), (False, True))
        self.assertFalse(planung.neuschnitt_an(), "Ersetzen schaltet den Neuschnitt nicht ein")
        with self.als(None):
            self.ok(adhoc.ersetzen_ausschalten_mensch("gruender", "Ersetzen wieder aus"))
        self.neuschnitt_ein()
        self.assertTrue(planung.neuschnitt_an())
        with kern.lesen() as db:
            self.assertFalse(adhoc.ersetzen_an(db), "der Neuschnitt schaltet das Ersetzen nicht ein")

    def test_werkzeug_nur_mit_liste_und_schalter_angeboten(self):
        ohne = {**profile.werkzeug_positivliste(), "backlog": []}  # nicht die echte Liste: Die Zeile trägt der Gründer ein, der Test gilt vorher und nachher
        with mock.patch.object(profile, "werkzeug_positivliste", return_value=ohne):
            self.assertEqual(backlog._wenn_gelistet(backlog.adhoc_ersetzen), [])
        liste = {**ohne, "backlog": ["adhoc_ersetzen"]}

        def angeboten():
            return [w.werkzeug["name"] for w in profile.werkzeuge_zugelassen("backlog", [backlog.adhoc_ersetzen])]

        with mock.patch.object(profile, "werkzeug_positivliste", return_value=liste):
            self.assertEqual(backlog._wenn_gelistet(backlog.adhoc_ersetzen), [backlog.adhoc_ersetzen])
            self.assertEqual(angeboten(), [])
            self.schalter_ein()
            self.assertEqual(angeboten(), ["adhoc_ersetzen"])
            with self.als(None):
                self.ok(adhoc.ersetzen_ausschalten_mensch("gruender", "wieder aus"))
            self.assertEqual(angeboten(), [])

    def test_kein_agent_keine_vollmacht_schaltet_ein(self):
        for agent in (kern.STAB_AGENT, "unternehmensarchitekt", E_PO, E_AM, "a1-po"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(adhoc.ersetzen_einschalten_mensch("gruender", "g"), "nur_gruender_terminal")
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                self.nein(adhoc.ersetzen_einschalten_mensch("gruender", "g"), "nur_gruender_terminal")
        for agent in (kern.STAB_AGENT, "unternehmensarchitekt"):
            ausgabe = io.StringIO()
            with self.als(agent), contextlib.redirect_stdout(ausgabe):
                contextvars.copy_context().run(cli.main, ["adhoc", "ersetzen-einschalten", "--grund", "g"])
            self.assertTrue(ausgabe.getvalue().startswith("REFUSED nur_gruender_terminal"), ausgabe.getvalue())
        for handlung in ("adhoc.ersetzen-einschalten", "adhoc.ersetzen-ausschalten"):
            self.assertIsNone(handlung_weg.zeile_fuer(handlung), "keine Zeile von E-16, also keine der Vollmacht")
            self.assertIn(handlung, handlung_weg.CLI_NUR_GRUENDER)
        self.assertEqual(self.zeile("SELECT COUNT(*) FROM adhoc_ersetzen_schalter")[0], 0)

    def test_kein_zeitablauf_schaltet_ein(self):
        spaeter = kern.jetzt() + timedelta(days=400)
        with mock.patch.object(kern, "jetzt", return_value=spaeter):
            takt.faellige_arbeit()
            with kern.lesen() as db:
                self.assertFalse(adhoc.ersetzen_an(db))


class GuterFall(Basis):
    def setUp(self):
        super().setUp()
        self.schalter_ein()

    def pruefen(self, antwort, feststellung):
        neu = self.ok(antwort)["id"]
        self.assertEqual(antwort["daten"]["feststellung"], feststellung)
        self.assertEqual(self.zeile("SELECT status FROM eintraege WHERE id = ?", self.alt)[0], "verworfen")
        self.assertEqual(tuple(self.zeile("SELECT e.status, a.empfaenger, a.blockiert, a.impuls FROM eintraege e JOIN adhoc a ON a.id = e.id WHERE e.id = ?", neu)),
                         ("bereit", E_AM, self.story, "SI-1"))
        self.assertIsNotNone(self.zeile("SELECT 1 FROM story_vorgaenger WHERE story = ? AND vorgaengerin = ?", self.story, neu))
        self.assertEqual(self.zeile("SELECT grund FROM adhoc_ersetzungen WHERE alt = ? AND neu = ?", self.alt, neu)[0], "Eigner reagiert nicht")
        daten = self.letzter("adhoc.ersetzen")["daten"]
        self.assertEqual((daten["alt"], daten["neu"], daten["feststellung"]), (self.alt, neu, feststellung))
        self.assertNotIn("Eigner reagiert nicht", json.dumps(daten))
        with kern.lesen() as db:
            self.assertFalse(adhoc.impuls_erfuellt(db, "SI-1"))
        self.schliessen(neu, akteur=E_AM)
        with kern.lesen() as db:
            self.assertTrue(adhoc.impuls_erfuellt(db, "SI-1"))

    def test_eigner_archiviert(self):
        self.wecken(startet=True)  # ein früherer Lauf ändert nichts: Ein archivierter Eigner reicht
        self.archivieren("a1-po")
        self.pruefen(self.ersetzen(), "eigner_archiviert")

    def test_eigner_nie_geweckt(self):
        self.assertEqual(self.wecken()["status"], "REFUSED")
        self.assertEqual(self.gelegenheiten(), 1)
        self.pruefen(self.ersetzen(), "eigner_nie_geweckt")


class Negativ(Basis):
    def setUp(self):
        super().setUp()
        self.schalter_ein()

    def test_frisch_angelegt_ohne_takt_ist_nicht_festgefahren(self):
        self.verweigert_ohne_spur("nicht_festgefahren")

    def test_eigner_wurde_geweckt(self):
        self.wecken()
        self.wecken(startet=True)
        self.verweigert_ohne_spur("eigner_wurde_geweckt")

    def test_laufender_lauf_des_eigners(self):
        self.wecken()
        self.assertTrue(kern.sperre_nehmen("a1-po", "S-999", "run-laeuft", minuten=60))
        self.verweigert_ohne_spur("eigner_wurde_geweckt")

    def versuch(self, grund):
        """Ein Versuch mit diesem Grund in einem Durchgang, der danach abschließt."""
        belege = adhoc.Gelegenheiten()
        belege.melden(self.alt, "a1-po", grund)
        belege.abschliessen()

    def stoppen(self):
        kern.stop_pfad().parent.mkdir(parents=True, exist_ok=True)
        kern.stop_pfad().write_text("", encoding="utf-8")

    def test_kein_beleg_unter_stop_bei_laufendem_lauf_und_ohne_weckversuch(self):
        self.stoppen()
        self.versuch("keine_agentendatei")
        kern.stop_pfad().unlink()
        self.assertTrue(kern.sperre_nehmen("a1-po", "S-999", "run-laeuft", minuten=60))
        self.versuch("keine_agentendatei")
        kern.sperre_loesen("a1-po", "S-999", "run-laeuft")
        self.assertEqual(self.gelegenheiten(), 0)
        self.verweigert_ohne_spur("nicht_festgefahren")

    def test_nur_gruende_am_eigner_sind_beleg(self):
        for grund in ("budget", "claude_nicht_gefunden", "agentensandbox_fehlt", "stop", "notbremse", "kontingent_erschoepft", "eingeschraenkt", "gesperrt",
                      "ein_unbekannter_grund", "", None):
            with self.subTest(grund=grund):
                self.versuch(grund)
                self.assertEqual(self.gelegenheiten(), 0)
        self.verweigert_ohne_spur("nicht_festgefahren")
        self.assertEqual(set(adhoc.MIT_GELEGENHEIT), {"keine_agentendatei", "profil_unbekannt"})
        for grund in adhoc.MIT_GELEGENHEIT:
            with self.subTest(grund=grund):
                with kern.transaktion() as db:
                    db.execute("DELETE FROM adhoc_gelegenheiten")
                self.versuch(grund)
                self.assertEqual(self.gelegenheiten(), 1, "Gegenprobe")

    def test_versuch_im_noch_laufenden_takt_zaehlt_nicht(self):
        echt, gesehen = takt._starten, []

        def beobachten(eintrag):
            ergebnis = echt(eintrag)
            if eintrag["gegenstand"] == self.alt:
                gesehen.append((ergebnis["grund"], self.gelegenheiten()))
            return ergebnis
        with mock.patch.object(takt, "_starten", beobachten):
            self.wecken()
        self.assertEqual(gesehen, [("keine_agentendatei", 0)], "im laufenden Durchgang noch kein Beleg")
        self.assertEqual(self.gelegenheiten(), 1)

    def test_abgebrochener_durchgang_zaehlt_nicht(self):
        with self.ohne_agentendatei(), mock.patch.object(takt, "_notbremse_zaehlen", side_effect=RuntimeError("Abbruch nach dem Versuch")) as bricht, \
                contextlib.redirect_stderr(io.StringIO()):
            self.nein(takt.einmal(), "interner_fehler:RuntimeError")
        self.assertIn(("REFUSED", "keine_agentendatei"), [(v["status"], v["grund"]) for v in bricht.call_args.args[0] if v["gegenstand"] == self.alt],
                      "der Versuch lief vor dem Abbruch")
        self.assertEqual(self.gelegenheiten(), 0)
        self.verweigert_ohne_spur("nicht_festgefahren")

    def test_verlorene_taktsperre_zaehlt_nicht(self):
        echt = takt._starten

        def danach_verloren(eintrag):
            ergebnis = echt(eintrag)
            if eintrag["gegenstand"] == self.alt:
                gesehen.append(ergebnis["grund"])
                with kern.transaktion() as db:
                    db.execute("UPDATE sperren SET run = 'takt:ein-anderer' WHERE agent = ?", (takt.TAKT_SPERRE,))
            return ergebnis
        gesehen = []
        with self.ohne_agentendatei(), mock.patch.object(takt, "_starten", danach_verloren), contextlib.redirect_stderr(io.StringIO()):
            takt.einmal()
        self.assertEqual(gesehen, ["keine_agentendatei"], "der Versuch lief, bevor die Sperre verloren ging")
        self.assertEqual(self.gelegenheiten(), 0)
        self.verweigert_ohne_spur("nicht_festgefahren")

    def test_stop_vor_dem_abschluss_zaehlt_nicht(self):
        belege = adhoc.Gelegenheiten()
        belege.melden(self.alt, "a1-po", "keine_agentendatei")
        self.stoppen()
        belege.abschliessen()
        kern.stop_pfad().unlink()
        self.assertEqual(self.gelegenheiten(), 0)

    def test_abgekoppelter_versuch_nach_dem_ende_des_durchgangs(self):
        echt, frei = takt._starten, threading.Event()

        def spaeter(eintrag):
            self.assertTrue(frei.wait(60))
            return echt(eintrag)
        with self.ohne_agentendatei(), mock.patch.object(takt, "_starten", spaeter):
            self.durchgang(abgekoppelt=True)
            self.assertEqual(self.gelegenheiten(), 0, "der Versuch steht noch aus")
            frei.set()
            for faden in threading.enumerate():
                if faden.name.startswith("takt-lauf-"):
                    faden.join(60)
        self.assertEqual(self.gelegenheiten(), 1, "nicht still verloren")

    def test_abgekoppelter_versuch_eines_abgebrochenen_durchgangs(self):
        belege = adhoc.Gelegenheiten()
        belege.abbrechen()
        belege.melden(self.alt, "a1-po", "keine_agentendatei")
        belege.abschliessen()
        self.assertEqual(self.gelegenheiten(), 0)

    def test_ersetzte_adhoc_weckt_niemanden_mehr(self):
        self.wecken()
        arbeit = self.arbeit()
        self.ok(self.ersetzen())
        with mock.patch.object(takt.launcher, "lauf") as lauf:
            ergebnis = takt._starten(arbeit)
        self.assertEqual((ergebnis["status"], ergebnis["grund"], ergebnis["is_error"]), ("REFUSED", "status_falsch", None))
        lauf.assert_not_called()

    def test_ersetzt_kurz_vor_der_sperre_des_laufs(self):
        self.wecken()
        echt, neu = kern.sperre_nehmen, []

        def dazwischen(agent, *werte, **felder):
            if agent == "a1-po" and not neu:
                neu.append(self.ok(self.ersetzen())["id"])
            return echt(agent, *werte, **felder)
        laeufe = self.zeile("SELECT COUNT(*) FROM laeufe")[0]
        with mock.patch.object(kern, "sperre_nehmen", dazwischen), mock.patch.object(takt.launcher, "_ausfuehren") as start:
            ergebnis = takt._starten(self.arbeit())
        self.assertEqual(len(neu), 1, "ersetzt, nachdem der Takt gefragt hatte")
        self.assertEqual((ergebnis["status"], ergebnis["grund"], ergebnis["is_error"]), ("REFUSED", "status_falsch", None))
        start.assert_not_called()
        self.assertEqual(self.zeile("SELECT COUNT(*) FROM laeufe")[0], laeufe)
        self.assertIsNone(self.zeile("SELECT 1 FROM sperren WHERE agent = 'a1-po'"), "die Sperre ist wieder frei")

    def test_fehler_beim_nachfragen_laesst_keine_sperre_stehen(self):
        self.wecken()
        with mock.patch.object(adhoc, "noch_bereit", side_effect=[True, RuntimeError("Datenbank")]), mock.patch.object(takt.launcher, "_ausfuehren") as start, \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(takt._starten(self.arbeit())["status"], "REFUSED")
        start.assert_not_called()
        self.assertIsNone(self.zeile("SELECT 1 FROM sperren WHERE agent = 'a1-po'"))

    def test_unter_weckbremse_entsteht_kein_beleg(self):
        with mock.patch.object(takt, "_bremse_pruefen", return_value="weckbremse"):
            antwort, versuche = self.durchgang()
        self.assertEqual(versuche, [])
        self.assertIn({"gegenstand": self.alt, "agent": "a1-po", "grund": "weckbremse"}, antwort["uebersprungen"])
        self.assertEqual(self.gelegenheiten(), 0)
        self.verweigert_ohne_spur("nicht_festgefahren")

    def test_ohne_grund(self):
        self.archivieren("a1-po")
        for grund in ("", "  "):
            self.verweigert_ohne_spur("pflichtfeld_leer:grund", grund=grund)

    def test_fremde_einheit_und_anderer_akteur(self):
        self.archivieren("a1-po")
        self.verweigert_ohne_spur("fremde_einheit", akteur="einheit-q-po")
        for akteur in (E_AM, kern.STAB_AGENT, "unternehmensarchitekt", "a1-autor-1"):
            with self.subTest(akteur=akteur):
                self.verweigert_ohne_spur("nur_e_po", akteur=akteur)

    def test_ersatz_fehlt_oder_ist_ungueltig(self):
        self.archivieren("a1-po")
        self.verweigert_ohne_spur("ersatz_fehlt", was="", erwartet="", erwartet_typ="", empfaenger="")
        for feld in ERSATZ:
            with self.subTest(feld=feld):
                self.verweigert_ohne_spur(f"pflichtfeld_leer:{feld}", **{feld: ""})
        self.verweigert_ohne_spur("empfaenger_unbekannt", empfaenger="niemand")
        self.verweigert_ohne_spur("eigner_unveraendert", empfaenger="a1-po")  # der archivierte Eigner selbst
        self.verweigert_ohne_spur("erwartet_typ_unbekannt", erwartet_typ="gefuehl")
        self.verweigert_ohne_spur("erwartet_platzhalter", erwartet="tbd")

    def test_derselbe_eigner_ist_kein_ersatz(self):
        self.wecken()
        self.verweigert_ohne_spur("eigner_unveraendert", empfaenger="a1-po")

    def test_unbekannt_und_schon_beendet(self):
        self.archivieren("a1-po")
        self.verweigert_ohne_spur("adhoc_unbekannt", kennung="AH-999")
        self.ok(self.ersetzen())
        self.verweigert_ohne_spur("status_falsch")


if __name__ == "__main__":
    unittest.main()
