"""0.16.6, Teile 2 und 3 (Richtung Gruender 16.11.: „Wochenbudget und Dauerauftrag mit in 0.16.6 … so dass dann die Einheit O übernehmen kann“).

Teil 2: Wochenbudget je Einheit in USD, gemessen aus `laeufe.kosten_usd` je ISO-Woche (UTC, Montag 00:00). Erreicht hält der Takt die Läufe der Einheit an bis
zum Wochenwechsel und meldet es einmal je Woche an Stab und Gruender; Gruender kann für die laufende Woche erhöhen.
Teil 3: Dauerauftrag „Planfreigabe bis Betrag“: Der Architekt erteilt eine Planfreigabe unter DA-n, wenn die Planung nur die Einheit betrifft, ihr Betrag
den Höchstbetrag nicht übersteigt und das Wochenbudget nicht erreicht ist. Sonst verweigert die Plattform, auch wenn eine Zahl fehlt."""
import contextlib
import contextvars
import io
import json
import os
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest import mock

from test_launcher import LauferTest

import architekt_lage
import backlog
import cli
import falsches_claude
import controlling
import dashboard
import dauerauftrag
import freigabe
import handlung_weg
import kern
import launcher
import planung
import takt

MONTAG = datetime(2026, 11, 16, 10, 0, tzinfo=timezone.utc)  # ISO-Woche 2026-W47


class WochenTest(LauferTest):
    def lauf_buchen(self, einheit, kosten, ende, run=None):
        """Ein beendeter Lauf der Einheit, direkt in `laeufe` (der Launcher bucht genauso, die Messung liest nur diese Tabelle)."""
        ts = ende.isoformat(timespec="seconds")
        with kern.transaktion() as db:
            run = run or kern.neue_id(db, "L")
            db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, "
                       "kosten_usd, is_error, permission_denials) VALUES (?, 'a1-autor-1', 'I', 'm', '', '', '', '', 'betrieb', ?, '', ?, ?, 1, 1, ?, 0, '[]')",
                       (run, einheit, ts, ts, kosten))
        return run

    def wochenbudget(self, einheit, betrag, diese_woche=False):
        with self.als(None):
            return self.ok(controlling.wochenbudget_setzen_mensch("gruender", einheit, betrag, diese_woche))

    def stand(self, einheit="A", zeit=None):
        with kern.lesen() as db:
            return controlling.wochenbudget_stand(db, einheit, zeit)

    def an(self, empfaenger, vorgang_anfang):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT inhalt, vorgang FROM nachrichten WHERE an = ? AND vorgang LIKE ? ORDER BY rowid", (empfaenger, vorgang_anfang + "%")))


class Woche(WochenTest):
    def test_iso_woche_utc_montag_null_uhr(self):
        self.assertEqual(controlling.woche_grenzen(datetime(2026, 11, 22, 23, 59, 59, tzinfo=timezone.utc))[0], "2026-W47")
        woche, beginn, ende = controlling.woche_grenzen(datetime(2026, 11, 23, 0, 0, tzinfo=timezone.utc))
        self.assertEqual((woche, beginn.isoformat(), ende.isoformat()), ("2026-W48", "2026-11-23T00:00:00+00:00", "2026-11-30T00:00:00+00:00"))
        # Jahreswechsel: Der 3. Januar 2027 (Sonntag) gehört noch zu 2026-W53, der 4. (Montag) ist 2027-W01
        self.assertEqual(controlling.woche_grenzen(datetime(2027, 1, 3, 12, 0, tzinfo=timezone.utc))[0], "2026-W53")
        self.assertEqual(controlling.woche_grenzen(datetime(2027, 1, 4, 0, 0, tzinfo=timezone.utc))[0], "2027-W01")
        # Eine andere Zeitzone zählt in UTC: Montag 00:30 in Berlin ist Sonntag 23:30 UTC
        berlin = timezone(timedelta(hours=1))
        self.assertEqual(controlling.woche_grenzen(datetime(2026, 11, 23, 0, 30, tzinfo=berlin))[0], "2026-W47")

    def test_ist_je_einheit_und_woche_aus_den_laeufen(self):
        self.wochenbudget("A", 10)
        self.lauf_buchen("A", 2.5, datetime(2026, 11, 22, 23, 59, 59, tzinfo=timezone.utc))  # Sonntag, Woche 47
        self.lauf_buchen("A", 4.0, datetime(2026, 11, 23, 0, 0, tzinfo=timezone.utc))  # Montag 00:00, Woche 48
        self.lauf_buchen("Q", 9.0, datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc))  # andere Einheit
        self.lauf_buchen("A", 1.0, datetime(2026, 11, 16, 0, 0, tzinfo=timezone.utc))  # Montag 00:00, Woche 47
        w47 = self.stand("A", datetime(2026, 11, 20, tzinfo=timezone.utc))
        w48 = self.stand("A", datetime(2026, 11, 23, 0, 0, 1, tzinfo=timezone.utc))
        self.assertEqual((w47["woche"], w47["ist_usd"], w47["rest_usd"], w47["erreicht"]), ("2026-W47", 3.5, 6.5, False))
        self.assertEqual((w48["woche"], w48["ist_usd"], w48["rest_usd"]), ("2026-W48", 4.0, 6.0))
        self.assertIsNone(self.stand("Q"), "Ohne Wochenbudget kein Stand und keine Grenze")


class Setzen(WochenTest):
    def test_nur_gruender_und_nur_erhoehen_fuer_die_woche(self):
        with self.als(None):
            self.nein(controlling.wochenbudget_setzen_mensch("sparring", "A", 100), "nur_gruender")
            self.nein(controlling.wochenbudget_setzen_mensch("gruender", "X", 100), "einheit_unbekannt")
            self.nein(controlling.wochenbudget_setzen_mensch("gruender", "A", -1), "betrag_ungueltig")
            self.nein(controlling.wochenbudget_setzen_mensch("gruender", "A", 150, True), "wochenbudget_fehlt")
        with self.als("stabs-agent"):
            self.nein(controlling.wochenbudget_setzen_mensch("gruender", "A", 100), "nur_mensch_im_eigenen_terminal")
        with mock.patch.object(kern, "jetzt", return_value=MONTAG):
            self.assertEqual(self.wochenbudget("A", 100)["plan_usd"], 100.0)
            with self.als(None):
                self.nein(controlling.wochenbudget_setzen_mensch("gruender", "A", 100, True), "wochenbudget_nur_erhoehen")
            erhoeht = self.wochenbudget("A", 150, True)
            self.assertEqual((erhoeht["plan_usd"], erhoeht["grund_usd"], erhoeht["erhoeht"], erhoeht["woche"]), (150.0, 100.0, True, "2026-W47"))
        eintrag = self.letzter("controlling.wochenbudget_setzen")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["woche"], eintrag["daten"]["vorher_usd"]), ("mensch:gruender", "2026-W47", 100.0))
        naechste = self.stand("A", MONTAG + timedelta(days=7))  # Die Erhöhung gilt nur in ihrer Woche
        self.assertEqual((naechste["plan_usd"], naechste["erhoeht"]), (100.0, False))

    def test_cli_setzen_und_liste(self):
        with self.als(None), mock.patch.object(kern, "terminal_fehlt", return_value=[]):
            ausgabe = io.StringIO()
            with contextlib.redirect_stdout(ausgabe):
                code = contextvars.copy_context().run(cli.main, ["wochenbudget", "setzen", "A", "100", "--mensch", "gruender"])
        self.assertEqual(code, 0, ausgabe.getvalue())
        self.assertEqual([w["einheit"] for w in self.ok(controlling.wochenbudgets_liste())["wochenbudgets"]], ["A"])


class TaktUndLauncher(WochenTest):
    def setUp(self):
        super().setUp()
        self.budget(1000)  # der Topf der Einheit ist hier nie der Grund

    def test_erreicht_haelt_den_takt_an_meldet_einmal_und_gibt_nach_dem_wochenwechsel_frei(self):
        with mock.patch.object(kern, "jetzt", return_value=MONTAG):
            self.wochenbudget("A", 1)
            self.lauf_buchen("A", 1.0, MONTAG - timedelta(hours=1))
            story = self.story_bereit()
            daten = self.ok(takt.einmal())
            self.assertIn({"gegenstand": story, "agent": "a1-autor-1", "grund": "wochenbudget"}, daten["uebersprungen"])
            self.assertNotIn("A", {kern.modell()["agents"][g["agent"]].get("unit") for g in daten["gestartet"]})
            self.ok(takt.einmal())  # einmal je Woche und Betrag
        for an in ("stabs-agent", "gruender"):
            nachrichten = self.an(an, "wochenbudget:A:")
            self.assertEqual([n["vorgang"] for n in nachrichten], ["wochenbudget:A:2026-W47"], an)
            self.assertIn("Es handelt Gruender", nachrichten[0]["inhalt"])
            self.assertIn("--diese-woche", nachrichten[0]["inhalt"])
        meldung = [e for e in self.kette() if e["art"] == "takt.wochenbudget_erreicht"]
        self.assertEqual([(e["agent"], e["daten"]["einheit"], e["daten"]["woche"], e["daten"]["akteur"]) for e in meldung], [("takt", "A", "2026-W47", "gruender")])
        with mock.patch.object(kern, "jetzt", return_value=MONTAG + timedelta(days=7)):  # Wochenwechsel: frei, ohne dass jemand handelt
            daten = self.ok(takt.einmal())
        self.assertNotIn("wochenbudget", [u["grund"] for u in daten["uebersprungen"]])
        self.assertIn(story, [g.get("gegenstand") for g in daten["gestartet"]])

    def test_erhoehung_fuer_die_woche_gibt_frei_und_meldet_beim_naechsten_erreichen_neu(self):
        with mock.patch.object(kern, "jetzt", return_value=MONTAG):
            self.wochenbudget("A", 1)
            self.lauf_buchen("A", 1.0, MONTAG - timedelta(hours=1))
            self.assertEqual(takt._wochenbudget_melden(), ["A"])
            self.assertEqual(takt._wochenbudget_melden(), [])
            self.wochenbudget("A", 2, diese_woche=True)
            self.assertFalse(self.stand("A")["erreicht"])
            self.assertEqual(takt._wochenbudget_melden(), [])
            self.lauf_buchen("A", 1.5, MONTAG)
            self.assertEqual(takt._wochenbudget_melden(), ["A"])
        self.assertEqual(len(self.an("gruender", "wochenbudget:A:")), 2)

    def test_launcher_verweigert_und_deckelt_mit_dem_rest_der_woche(self):
        with mock.patch.object(kern, "jetzt", return_value=MONTAG):
            self.wochenbudget("A", 2)
            self.lauf_buchen("A", 1.6, MONTAG - timedelta(hours=1))
            self.ok(launcher.lauf("a1-autor-1", "x"))
            argv = self.claude.aufrufe()[-1]["argv"]
            self.assertAlmostEqual(float(argv[argv.index("--max-budget-usd") + 1]), 0.4, places=2)
            self.lauf_buchen("A", 0.4, MONTAG)
            antwort = launcher.lauf("a1-autor-1", "y")
            self.nein(antwort, "wochenbudget")
            self.assertEqual((antwort["daten"]["woche"], antwort["daten"]["akteur"]), ("2026-W47", "Gruender"))

    def test_echter_lauf_bucht_und_der_naechste_wartet(self):
        """Ende zu Ende über den Launcher: Der gebuchte Lauf trägt Einheit und Ende, die die Messung liest."""
        self.wochenbudget("A", 1)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=1.0, modelUsage={"claude-haiku-5-5": {"costUSD": 1.0}}))
        self.ok(launcher.lauf("a1-autor-1", "x"))
        stand = self.stand("A")
        self.assertEqual((stand["ist_usd"], stand["erreicht"]), (1.0, True))
        self.nein(launcher.lauf("a1-autor-1", "y"), "wochenbudget")
        self.assertEqual(len(self.claude.aufrufe()), 1)
        story = self.story_bereit()
        self.assertIn({"gegenstand": story, "agent": "a1-autor-1", "grund": "wochenbudget"}, self.ok(takt.einmal())["uebersprungen"])
        self.assertEqual(len(self.claude.aufrufe()), 1)
        self.ok(dashboard.erzeugen())  # Lesende Sichten vertragen den neuen Grund
        architekt_lage.ausgeben(als_json=True)

    def test_ohne_wochenbudget_keine_grenze(self):
        self.lauf_buchen("A", 500.0, kern.jetzt())
        self.story_bereit()
        daten = self.ok(takt.einmal())
        self.assertNotIn("wochenbudget", [u["grund"] for u in daten["uebersprungen"]])
        self.assertEqual(takt._wochenbudget_melden(), [])


class Sichtbar(WochenTest):
    def test_lage_des_architekten_und_dashboard(self):
        self.wochenbudget("A", 10)
        self.lauf_buchen("A", 10.0, kern.jetzt())
        d = architekt_lage.daten()
        zeile = d["budget"]["wochenbudget"][0]
        self.assertEqual((zeile["einheit"], zeile["plan_usd"], zeile["ist_usd"], zeile["rest_usd"], zeile["erreicht"], zeile["akteur"]),
                         ("A", 10.0, 10.0, 0.0, True, "Gruender"))
        self.assertEqual(d["signale"]["wochenbudget_erreicht"], ["A"])
        text = architekt_lage.text(d)
        self.assertIn("Wochenbudget (USD, ISO-Woche UTC): A ", text)
        self.assertIn("ERREICHT, es handelt Gruender", text)
        self.assertLess(text.index("6. Lage und Budget"), text.index("Wochenbudget (USD"))
        s = dashboard.stand()
        self.assertTrue(dashboard._ampel(s).startswith("GELB: Wochenbudget erreicht (A), es handelt Gruender"))
        seite = dashboard.unternehmen(s, lokal=True)
        self.assertIn("## Wochenbudget je Einheit (USD, ISO-Woche UTC)", seite)
        self.assertIn("| A | " + s["wochenbudget"][0]["woche"] + " | 10.00 | 10.00 | 0.00 | ja |", seite)
        json.loads(dashboard.export_json(s))  # gegen das Schema geprüft

    def test_ohne_wochenbudget_bleibt_alles_wie_bisher(self):
        self.assertEqual(architekt_lage.daten()["signale"]["wochenbudget_erreicht"], [])
        self.assertNotIn("Wochenbudget je Einheit", dashboard.unternehmen(dashboard.stand(), lokal=True))


# --- Teil 3: Dauerauftrag „Planfreigabe bis Betrag“ ----------------------------------------------------------------------------

ARCHITEKT = "unternehmensarchitekt"


class PlanfreigabeTest(WochenTest):
    ZIELBUDGET_EUR = None  # die Tests setzen das Zielbudget selbst

    @contextmanager
    def architekt_sitzung(self):
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def firma(self, *argumente):
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    def da_erteilen(self, einheit="A", hoechst=60.0):
        with self.als(None):
            return self.ok(dauerauftrag.erteilen_mensch("gruender", ["freigabe.erteilen"], einheit=einheit, hoechst_usd=hoechst))["id"]

    def beantragt(self, eur=55.2, einheiten="A", budget=True):
        """Eine Planung im Status beantragt, gestartet mit `einheiten`, ein Ziel mit Zielbudget `eur` (Topf betrieb), Feature und Story in A und A1. Liefert
        (Planung, Freigabe)."""
        ziel = self.ziel_bereit()
        with self.als(None):
            if budget:
                self.ok(controlling.plan_setzen_mensch("gruender", "ziel", ziel, "betrieb", eur))
            p = self.ok(planung.starten_mensch("gruender", 2, einheiten))["id"]
        feature = self.feature_bereit(ziel)
        self.story_bereit(feature, freigeben=False)
        self.teams_fertig(p)
        with self.als("stabs-agent"):
            antrag = self.ok(freigabe.freigabe_anfragen("planung", f"Planung {p}", "Probe", "keines", "ablehnen", "Vorlage", {"planung": p}))["id"]
        return p, antrag

    def erteilen(self, antrag, da="DA-1"):
        with self.architekt_sitzung():
            return self.firma("freigabe", "erteilen", antrag, "--als", "architekt", "--dauerauftrag", da)

    def verweigert(self, antwort, grund):
        code, text = antwort
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith(f"REFUSED {grund}"), text)

    def status(self, antrag):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM freigaben WHERE id = ?", (antrag,)).fetchone()["status"]


class PlanfreigabeErteilen(PlanfreigabeTest):
    def test_erteilen_nur_gruender_und_nur_vollstaendig(self):
        with self.als(None):
            self.nein(dauerauftrag.erteilen_mensch("gruender", ["freigabe.erteilen"], hoechst_usd=60.0), "planfreigabe_einheit_fehlt")
            self.nein(dauerauftrag.erteilen_mensch("gruender", ["freigabe.erteilen"], einheit="A"), "planfreigabe_hoechstbetrag_ungueltig")
            self.nein(dauerauftrag.erteilen_mensch("gruender", ["freigabe.erteilen"], einheit="A", hoechst_usd=0), "planfreigabe_hoechstbetrag_ungueltig")
            self.nein(dauerauftrag.erteilen_mensch("gruender", ["freigabe.erteilen"], einheit="X", hoechst_usd=60.0), "einheit_unbekannt")
            self.nein(dauerauftrag.erteilen_mensch("gruender", ["freigabe.erteilen", "verwerfen"], einheit="A", hoechst_usd=60.0), "planfreigabe_allein")
            self.nein(dauerauftrag.erteilen_mensch("gruender", ["verwerfen"], einheit="A", hoechst_usd=60.0), "planfreigabe_ohne_umfang")
        with self.architekt_sitzung():
            self.verweigert(self.firma("dauerauftrag", "erteilen", "--umfang", "freigabe.erteilen", "--einheit", "A", "--hoechstens-usd", "60",
                                       "--als", "architekt", "--chat-klausel", "Gib dir den Dauerauftrag.", "--chat-zeit", kern.jetzt_iso(),
                                       "--chat-sitzung", "s-1"), "nur_gruender_terminal")
        kennung = self.da_erteilen()
        eintrag = self.letzter("dauerauftrag.erteilen")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["planfreigabe"]), ("mensch:gruender", {"einheit": "A", "hoechst_usd": 60.0}))
        liste = self.ok(dauerauftrag.liste_mensch(kennung))["dauerauftraege"][0]
        self.assertEqual((liste["umfang"], liste["planfreigabe"], liste["gilt"]), (["freigabe.erteilen"], {"einheit": "A", "hoechst_usd": 60.0}, True))

    def test_alter_dauerauftrag_traegt_keine_freigabe(self):
        with self.als(None):
            self.nein(dauerauftrag.erteilen_mensch("gruender", ["freigabe.erteilen", "verwerfen"]), "planfreigabe_allein")
            self.ok(dauerauftrag.erteilen_mensch("gruender", ["verwerfen"]))
        self.wochenbudget("A", 100)
        _, antrag = self.beantragt()
        self.verweigert(self.erteilen(antrag), "ausserhalb_dauerauftrag")
        self.assertEqual(self.status(antrag), "offen")


class PlanfreigabeBedingungen(PlanfreigabeTest):
    """S-382 (VZ-1a, D-130): Die Art planung ist in Tabelle E-16 (Zeile E16-01) nur Terminal. Der Architektenweg verweigert jede Planfreigabe, auch unter
    einem Dauerauftrag „Planfreigabe bis Betrag“ und gleich, ob dessen Bedingungen erfüllt wären; die Freigabe bleibt offen, die Planung beantragt."""

    def setUp(self):
        super().setUp()
        self.da = self.da_erteilen()

    def planung_von_kennung(self, p):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM planungen WHERE id = ?", (p,)).fetchone()["status"]

    def terminal(self, antrag, p=None, da=None):
        def nachweise():
            return sum(1 for e in self.kette() if e["art"] == "freigabe.erteilen")

        vorher = nachweise()
        antwort = self.erteilen(antrag, da or self.da)
        self.verweigert(antwort, "nur_gruender_terminal")
        self.assertEqual(nachweise(), vorher + 1, "je Fall genau ein Nachweis")
        daten = json.loads(antwort[1].split("\n", 1)[1])
        self.assertEqual((daten["zeile"], daten["handlung"], daten["art"]), ("E16-01", "freigabe.erteilen", "planung"))
        self.assertEqual(self.letzter("freigabe.erteilen")["ergebnis"], "REFUSED")
        if p:
            self.assertEqual((self.status(antrag), self.planung_von_kennung(p)), ("offen", "beantragt"))

    def test_der_architektenweg_verweigert_unabhaengig_von_den_bedingungen(self):
        """Eine Weigerung in jedem Fall: ohne und bei erreichtem Wochenbudget, innerhalb und über dem Höchstbetrag, fremde Einheit und alle Einheiten.
        55,20 EUR bei 0,92 EUR je USD sind genau 60,00 USD: früher erlaubt, jetzt nur Terminal; es entsteht keine Zeile zum Melden."""
        p, antrag = self.beantragt(10)  # zuerst ohne Wochenbudget
        self.terminal(antrag, p)
        self.wochenbudget("A", 5)  # Wochenbudget erreicht
        self.lauf_buchen("A", 5.0, kern.jetzt())
        self.terminal(antrag, p)
        self.wochenbudget("A", 100)
        for betrag in (55.2, 55.3):  # genau am und über dem Höchstbetrag
            p, antrag = self.beantragt(betrag)
            self.terminal(antrag, p)
        with self.als(None):
            fremd = self.ok(dauerauftrag.erteilen_mensch("gruender", ["freigabe.erteilen"], einheit="Q", hoechst_usd=60.0))["id"]
        self.wochenbudget("Q", 100)
        p, antrag = self.beantragt(10)
        self.terminal(antrag, p, da=fremd)
        p, antrag = self.beantragt(10, einheiten="")
        self.terminal(antrag, p)
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM planfreigaben_dauerauftrag").fetchone())
        self.assertEqual(takt._planfreigaben_melden(), [])

    def test_entschiedene_planfreigabe_ergibt_die_terminalbindung(self):
        """Auch eine schon abgelehnte Planfreigabe ergibt auf dem Architektenweg die Terminalbindung (Kriterium kd), nicht bereits_entschieden."""
        self.wochenbudget("A", 100)
        _, antrag = self.beantragt(10)
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "sparring", "nein", "schnitt"))
        self.terminal(antrag)
        self.assertNotEqual(self.status(antrag), "erteilt")

    def test_gruender_im_terminal_erteilt_die_planfreigabe(self):
        """Der Ersatzweg: Gruender erteilt im eigenen Terminal."""
        self.wochenbudget("A", 100)
        p, antrag = self.beantragt(55.2)
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
        self.assertEqual((self.status(antrag), self.planung_von_kennung(p)), ("erteilt", "freigegeben"))


class PlanfreigabenMelden(WochenTest):
    """takt._planfreigaben_melden meldet Zeilen aus planfreigaben_dauerauftrag aus der Zeit vor S-382 (Bestand): je Tag eine Nachricht an Stab und Gruender,
    danach trägt jede Zeile den Tag der Meldung."""

    def test_bestand_wird_einmal_am_folgetag_gemeldet(self):
        tag = datetime.now(timezone.utc).replace(microsecond=0)
        with kern.transaktion() as db:
            db.execute("INSERT INTO planfreigaben_dauerauftrag (freigabe, dauerauftrag, planung, einheit, betrag_usd, hoechst_usd, rechnung, ts) "
                       "VALUES ('FG-alt', 'DA-alt', 'PL-alt', 'A', 60.0, 60.0, '{}', ?)", (tag.isoformat(),))
        with mock.patch.object(kern, "jetzt", return_value=tag):
            self.assertEqual(takt._planfreigaben_melden(), [], "erst am nächsten Tag")
        with mock.patch.object(kern, "jetzt", return_value=tag + timedelta(days=1)):
            self.assertEqual(takt._planfreigaben_melden(), [tag.date().isoformat()])
            self.assertEqual(takt._planfreigaben_melden(), [])
        for an in ("stabs-agent", "gruender"):
            nachrichten = self.an(an, "planfreigaben_dauerauftrag:")
            self.assertEqual(len(nachrichten), 1, an)
            for teil in ("FG-alt", "PL-alt", "60.00 USD bis 60.00 USD", "DA-alt", "Es handelt Gruender"):
                self.assertIn(teil, nachrichten[0]["inhalt"])
        self.assertEqual(self.letzter("takt.planfreigaben_gemeldet")["daten"]["freigaben"], ["FG-alt"])


class PlanfreigabePruefen(PlanfreigabeTest):
    """S-687: `dauerauftrag.planfreigabe_pruefen`, geprüft über ihren Aufruf in `freigabe.erteilen`: ein Durchgang und je Verweigerungsgrund ein Fall. Ohne den
    Aufruf wird jeder Fall rot.

    Grenze: Seit S-382 verweigert `handlung_weg.architektenweg_pruefen` die Art planung vor dem Aufruf (Zeile E16-01, geprüft in `PlanfreigabeBedingungen`).
    Diese Klasse nimmt deshalb nur im Test genau diese eine Bindung weg und prüft die Funktion dahinter. Im Produkt erreicht den Aufruf nur eine Art mit Weg
    architektenweg; `test_nur_planung` läuft auf diesem Weg, die Bindung der Art aktion bleibt die echte."""

    def setUp(self):
        super().setUp()
        self.da = self.da_erteilen()

    def erteilen(self, antrag, da="DA-1"):
        original = handlung_weg.architektenweg_pruefen

        def ohne_bindung_der_art_planung(handlung, art=""):
            if (handlung, art) != ("freigabe.erteilen", "planung"):
                original(handlung, art)

        with mock.patch.object(handlung_weg, "architektenweg_pruefen", ohne_bindung_der_art_planung):
            return super().erteilen(antrag, da)

    def test_erlaubt_bis_60_usd_mit_rechnung_in_der_kette_und_tagesmeldung(self):
        """55,20 EUR bei 0,92 EUR je USD sind genau 60,00 USD: erlaubt (≤)."""
        # Relativ zur Uhr (Notfallpatch 2026-11-17): Der Dauerauftrag aus setUp beginnt zur echten Uhrzeit; ein festes Datum davor ergab ab dem
        # 17.11. 09:00 UTC `dauerauftrag_noch_nicht`.
        tag = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(minutes=1)
        with mock.patch.object(kern, "jetzt", return_value=tag):
            self.wochenbudget("A", 100)
            p, antrag = self.beantragt(55.2)
            code, text = self.erteilen(antrag, self.da)
            self.assertEqual(code, 0, text)
            self.assertEqual(self.status(antrag), "erteilt")
            self.assertEqual(self.planung_von_kennung(p), "freigegeben")
            self.assertEqual(takt._planfreigaben_melden(), [], "erst am nächsten Tag")
        eintrag = self.letzter("freigabe.erteilen")
        self.assertIn("dauerauftrag", eintrag["daten"], "die Rechnung fehlt in der Kette")
        rechnung = eintrag["daten"]["dauerauftrag"]
        self.assertEqual((eintrag["agent"], eintrag["fuer"], eintrag["herkunft"], eintrag["auftrag"]),
                         (ARCHITEKT, "mensch:gruender", f"dauerauftrag:{self.da}", {"art": "dauerauftrag", "id": self.da}))
        self.assertEqual((rechnung["dauerauftrag"], rechnung["planung"], rechnung["einheit"], rechnung["summe_eur"], rechnung["eur_je_usd"], rechnung["betrag_usd"],
                          rechnung["hoechst_usd"], rechnung["woche"]["plan_usd"]), (self.da, p, "A", 55.2, 0.92, 60.0, 60.0, 100.0))
        with mock.patch.object(kern, "jetzt", return_value=tag + timedelta(days=1)):
            self.assertEqual(takt._planfreigaben_melden(), [tag.date().isoformat()])
            self.assertEqual(takt._planfreigaben_melden(), [])
        for an in ("stabs-agent", "gruender"):
            nachrichten = self.an(an, "planfreigaben_dauerauftrag:")
            self.assertEqual(len(nachrichten), 1, an)
            for teil in (antrag, p, "60.00 USD bis 60.00 USD", self.da, "Es handelt Gruender", "./firma verwerfen", "./firma dauerauftrag widerrufen"):
                self.assertIn(teil, nachrichten[0]["inhalt"])
        self.assertEqual(self.letzter("takt.planfreigaben_gemeldet")["daten"]["freigaben"], [antrag])
        # Die Wege der Nachricht (m0166-10): Ablehnen nimmt die Erteilung unter mensch:gruender nicht zurück (N14), ein Impuls geht nach der Freigabe nicht,
        # Verwerfen geht.
        with self.als(None):
            self.nein(freigabe.ablehnen(antrag, "gruender", "doch nicht"), "bereits_entschieden")
            self.nein(planung.impuls_mensch("gruender", p, "doch nicht"), "status_falsch")
            with kern.lesen() as db:
                ziel = planung._ziele(db, p)[0]
            self.ok(backlog.verwerfen_mensch("gruender", ziel, "doch nicht"))

    def planung_von_kennung(self, p):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM planungen WHERE id = ?", (p,)).fetchone()["status"]

    def test_verweigert_ueber_60_usd(self):
        self.wochenbudget("A", 100)
        p, antrag = self.beantragt(55.3)  # 60,11 USD
        antwort = self.erteilen(antrag, self.da)
        self.verweigert(antwort, "planfreigabe_ueber_hoechstbetrag")
        self.assertEqual((self.status(antrag), self.planung_von_kennung(p)), ("offen", "beantragt"))
        daten = json.loads(antwort[1].split("\n", 1)[1])  # die Rechnung steht in der Antwort, die Kette trägt die Weigerung mit Grund
        self.assertEqual((daten["summe_eur"], daten["betrag_usd"], daten["hoechst_usd"]), (55.3, 60.11, 60.0))
        self.assertEqual(self.letzter("freigabe.erteilen")["ergebnis"], "REFUSED")

    def test_verweigert_fremde_einheit(self):
        self.wochenbudget("A", 100)
        with self.als(None):  # ein zweiter Dauerauftrag für Q: Die Planung betrifft A
            fremd = self.ok(dauerauftrag.erteilen_mensch("gruender", ["freigabe.erteilen"], einheit="Q", hoechst_usd=60.0))["id"]
        self.wochenbudget("Q", 100)
        _, antrag = self.beantragt(10)
        self.verweigert(self.erteilen(antrag, fremd), "planfreigabe_fremde_einheit")
        self.assertEqual(self.status(antrag), "offen")

    def test_verweigert_planung_fuer_alle_einheiten(self):
        self.wochenbudget("A", 100)
        _, antrag = self.beantragt(10, einheiten="")
        antwort = self.erteilen(antrag, self.da)
        self.verweigert(antwort, "planfreigabe_fremde_einheit")
        self.assertIn({"einheiten_der_planung": "alle"}, json.loads(antwort[1].split("\n", 1)[1])["befund"])

    def test_verweigert_fehlende_zahl(self):
        _, antrag = self.beantragt(10)
        self.verweigert(self.erteilen(antrag, self.da), "planfreigabe_wochenbudget_fehlt")  # kein Wochenbudget
        self.wochenbudget("A", 100)
        kern.konfiguration_setzen(eur_je_usd=0)
        self.verweigert(self.erteilen(antrag, self.da), "planfreigabe_betrag_fehlt")  # kein Kurs
        kern.konfiguration_setzen(eur_je_usd=0.92)
        with kern.transaktion() as db:  # das Zielbudget der Planung fehlt
            db.execute("DELETE FROM ziel_budgets")
        self.verweigert(self.erteilen(antrag, self.da), "planfreigabe_betrag_fehlt")
        self.assertEqual(self.status(antrag), "offen")

    def test_verweigert_erreichtes_wochenbudget(self):
        self.wochenbudget("A", 5)
        _, antrag = self.beantragt(10)
        self.lauf_buchen("A", 5.0, kern.jetzt())
        self.verweigert(self.erteilen(antrag, self.da), "planfreigabe_wochenbudget_erreicht")
        self.assertEqual(self.status(antrag), "offen")

    def test_nur_planung(self):
        self.wochenbudget("A", 100)
        with self.als("stabs-agent"):
            aktion = self.ok(freigabe.freigabe_anfragen("aktion", "Etwas tun", "Warum", "R1", "Zurück", "Beleg", {"frei": True}))["id"]
        self.verweigert(self.erteilen(aktion, self.da), "dauerauftrag_nur_planfreigabe")
        self.assertEqual(self.status(aktion), "offen")

    def test_nur_offen(self):
        self.wochenbudget("A", 100)
        _, antrag = self.beantragt(10)
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "sparring", "nein", "schnitt"))
        self.verweigert(self.erteilen(antrag, self.da), "dauerauftrag_nur_offene_freigabe")

    def test_verweigert_widerruf_zwischen_weg_und_erteilung(self):
        """Ein Widerruf vor dem Aufruf der CLI scheitert schon in `als_architekt`. Fällt er zwischen Weg und Erteilung, hält ihn nur die Funktion auf."""
        self.wochenbudget("A", 100)
        _, antrag = self.beantragt(10)
        original = kern.mensch_pruefen  # `freigabe.erteilen` ruft sie nach der Prüfung des Wegs und vor der Transaktion

        def erst_widerrufen(mensch):
            with kern.transaktion() as db:
                db.execute("UPDATE dauerauftraege SET widerrufen = ? WHERE id = ?", (kern.jetzt_iso(), self.da))
            return original(mensch)

        with mock.patch.object(kern, "mensch_pruefen", erst_widerrufen):
            self.verweigert(self.erteilen(antrag, self.da), "ausserhalb_dauerauftrag")
        self.assertEqual(self.status(antrag), "offen")

    def test_verweigert_unbekannte_planung(self):
        """Denselben Grund meldet auch die Wirkung selbst. Belegt ist die Funktion erst, wenn die Weigerung vor der Wirkung kommt."""
        self.wochenbudget("A", 100)
        _, antrag = self.beantragt(10)
        with kern.transaktion() as db:
            db.execute("UPDATE freigaben SET gegenstand = ? WHERE id = ?", (json.dumps({"planung": "PL-999"}), antrag))
        with mock.patch.object(freigabe, "_wirken", wraps=freigabe._wirken) as wirkung:
            antwort = self.erteilen(antrag, self.da)
        self.verweigert(antwort, "planung_unbekannt")
        wirkung.assert_not_called()
        self.assertEqual(json.loads(antwort[1].split("\n", 1)[1])["planung"], "PL-999")
        self.assertEqual(self.status(antrag), "offen")

    # --- Befund 2 der blinden Prüfung: gemischte Planungen und eine fehlende Zahl neben einer vorhandenen ---

    def feature_von(self, p):
        with kern.lesen() as db:
            return planung._features(db, p)[0]["id"]

    def befund(self, antwort):
        return json.loads(antwort[1].split("\n", 1)[1])["befund"]

    def test_verweigert_feature_mit_team_einer_fremden_einheit(self):
        """Die Planung ist für A gestartet, ein Feature hat zusätzlich das Team Q1 der Einheit Q (Mutante M1, Teil Teams)."""
        self.wochenbudget("A", 100)
        p, antrag = self.beantragt(10)
        feature = self.feature_von(p)
        with kern.transaktion() as db:
            db.execute("INSERT INTO feature_teams (feature, team) VALUES (?, 'Q1')", (feature,))
        antwort = self.erteilen(antrag, self.da)
        self.verweigert(antwort, "planfreigabe_fremde_einheit")
        self.assertIn({"feature": feature, "einheit": "A", "teams": ["Q1"]}, self.befund(antwort))
        self.assertEqual(self.status(antrag), "offen")

    def test_verweigert_feature_einer_fremden_einheit(self):
        """Das Feature selbst gehört der Einheit Q (Mutante M1, Teil Einheit)."""
        self.wochenbudget("A", 100)
        p, antrag = self.beantragt(10)
        feature = self.feature_von(p)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET einheit = 'Q' WHERE id = ?", (feature,))
        antwort = self.erteilen(antrag, self.da)
        self.verweigert(antwort, "planfreigabe_fremde_einheit")
        self.assertIn({"feature": feature, "einheit": "Q"}, self.befund(antwort))

    def test_verweigert_zweites_ziel_ohne_feature(self):
        """Ein zweites Ziel der Planung ohne Feature: Es ist nicht belegt, dass es nur A betrifft (Mutante M10)."""
        self.wochenbudget("A", 100)
        p, antrag = self.beantragt(10)
        zweites = self.ziel_bereit()
        with kern.transaktion() as db:
            db.execute("INSERT INTO planung_ziele (planung, ziel) VALUES (?, ?)", (p, zweites))
        antwort = self.erteilen(antrag, self.da)
        self.verweigert(antwort, "planfreigabe_fremde_einheit")
        self.assertIn({"ziel_ohne_feature": zweites}, self.befund(antwort))

    def test_verweigert_zweites_ziel_ohne_budget_neben_einem_mit_budget(self):
        """Ein Ziel hat ein Budget, das zweite (mit eigenem Feature in A) keines: fehlende Zahl, auch wenn die Summe über 0 liegt (Mutante M8)."""
        self.wochenbudget("A", 100)
        p, antrag = self.beantragt(10)
        feature = self.feature_von(p)
        zweites = self.ziel_bereit()
        with kern.transaktion() as db:
            db.execute("INSERT INTO planung_ziele (planung, ziel) VALUES (?, ?)", (p, zweites))
            spalten = [r[1] for r in db.execute("PRAGMA table_info(eintraege)")]
            zeile = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (feature,)).fetchone())
            zeile.update(id=feature + "-zwei", parent=zweites)
            db.execute(f"INSERT INTO eintraege ({', '.join(spalten)}) VALUES ({', '.join('?' * len(spalten))})", [zeile[s] for s in spalten])
            db.execute("INSERT INTO feature_teams (feature, team) VALUES (?, 'A1')", (feature + "-zwei",))
        antwort = self.erteilen(antrag, self.da)
        self.verweigert(antwort, "planfreigabe_betrag_fehlt")
        daten = json.loads(antwort[1].split("\n", 1)[1])
        self.assertEqual((daten["ziele_ohne_budget"], daten["summe_eur"]), ([zweites], 10.0))
        self.assertEqual(self.status(antrag), "offen")

    def test_betrag_wird_auf_den_cent_aufgerundet(self):
        """Befund 4: 180,01 EUR bei 3 EUR je USD sind 60,0033 USD. Gerundet wären es 60,00 und erlaubt; aufgerundet 60,01 und verweigert."""
        self.wochenbudget("A", 100)
        kern.konfiguration_setzen(eur_je_usd=3)
        _, antrag = self.beantragt(180.01)
        antwort = self.erteilen(antrag, self.da)
        self.verweigert(antwort, "planfreigabe_ueber_hoechstbetrag")
        self.assertEqual(json.loads(antwort[1].split("\n", 1)[1])["betrag_usd"], 60.01)
        _, antrag = self.beantragt(180.0)  # genau 60,00 USD: erlaubt
        code, text = self.erteilen(antrag, self.da)
        self.assertEqual(code, 0, text)


class PlanfreigabePruefenOhneAufruf(unittest.TestCase):
    """S-687 (b): Gegenprobe. Liefert die Funktion immer None, steht in `freigabe.erteilen` dasselbe wie ohne den Aufruf (`rechnung = None`). Dann muss jeder
    Fall aus `PlanfreigabePruefen` rot werden, und zwar an einer Zusicherung (failure), nicht an einem Abbruch (error)."""

    def test_jeder_fall_wird_ohne_aufruf_rot(self):
        namen = unittest.defaultTestLoader.getTestCaseNames(PlanfreigabePruefen)
        self.assertTrue(namen)
        for name in namen:
            with self.subTest(name), mock.patch.object(dauerauftrag, "planfreigabe_pruefen", return_value=None) as stumm:
                ergebnis = unittest.TestResult()
                PlanfreigabePruefen(name).run(ergebnis)
                self.assertTrue(stumm.called, "der Fall erreicht den Aufruf nicht")
                self.assertEqual((len(ergebnis.failures), ergebnis.errors), (1, []))
