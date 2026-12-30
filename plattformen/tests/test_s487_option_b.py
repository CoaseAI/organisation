"""S-487 (Z-38 A-k7, Feature F-178, k1; Träger R-11, R-11b, GA-Z01, GC-Z01): Planfreigabe Option b.

Option b heißt Planfreigabe durch den Architekten nach blinder Prüfung mit gestaffeltem Start (R-11b). Grundlage ist ein eigener Schalter des Gründers
(`planfreigabe_b_schalter`, Migration `100_planfreigabe_b_schalter`), ausgeliefert aus; schalten nur `./firma planpruefer option-b-einschalten|option-b-ausschalten`
im eigenen Terminal. Der Weg ist `--als architekt --option-b` (`dauerauftrag.als_architekt_option_b`), die Bedingungen prüft `freigabe.erteilen` über
`planpruefung.option_b_pruefen`: Schalter an, Planprüfer gilt für die Planung (nie der Bestand), Staffel wirkt, dann `planpruefung.bedingungen_pruefen` unverändert
(GC-Z01: Pflicht-Prüfbericht). Entscheidung E1 des Gründers: Unter Vollmacht verlangt eine Planfreigabe, für die der Planprüfer gilt, dieselben Bedingungen.
Alle Beträge, Sätze und Staffelwerte sind Testwerte; eingeschaltet wird nur in der Fixture."""
import contextlib
import contextvars
import io
import json
import os
import unittest
from unittest import mock

import test_planfreigabe as pf
from test_handlung_weg import architekt
from test_vollmacht import block

import cli
import dauerauftrag
import freigabe
import kern
import planpruefung
import planung

ECHT_EINGESCHALTET = planpruefung.eingeschaltet  # vor jedem Ersatz der Fixture gelesen
RUECKNAHME = "./firma vollmacht widerrufen --mensch gruender"
GRUND = "Mandatsfreigabe R-11b"


def befehl(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts. Liefert die Ausgabe."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        contextvars.copy_context().run(cli.main, list(argumente))
    return ausgabe.getvalue()


class Aufbau(pf.MitAntrag):
    """Beantragt, B bekannt, Prüfer mit Identität, Planprüfer für die Planung eingeschaltet (Fixture der Vorgänger). Option b bleibt aus, bis ein Test sie
    über den Weg des Gründers einschaltet."""

    @contextlib.contextmanager
    def sitzung(self):
        """Die Session des Architekten: Claude Code außerhalb der Firma."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def im_weg(self, weg):
        """Nur der Weg des Architekten, wie an der CLI nach dem Einstieg."""
        with self.sitzung():
            return contextvars.copy_context().run(lambda: (kern.einstieg("cli"), weg())[1])

    def weg(self, aufruf, funktion):
        """`funktion` im Kontext, den der Weg `aufruf` liefert."""
        def lauf():
            kern.einstieg("cli")
            antwort = aufruf()
            self.assertEqual(antwort["status"], "DECIDED", antwort)
            kern.kontext_wechseln(antwort["daten"]["kontext"])
            return funktion()
        with self.sitzung():
            return contextvars.copy_context().run(lauf)

    def option_b(self, antrag=None):
        antrag = antrag or self.antrag
        return self.weg(lambda: dauerauftrag.als_architekt_option_b("freigabe.erteilen"), lambda: freigabe.erteilen(antrag, "gruender"))

    def einschalten(self):
        with self.als(None):
            return self.ok(planpruefung.option_b_einschalten_mensch("gruender", GRUND))["id"]

    def schalter(self):
        with kern.lesen() as db:
            return planpruefung.option_b_schalter(db)

    def staffel(self):
        kern.konfiguration_setzen(staffel_stories=2, staffel_fenster_min=60)

    def bereit(self):
        """Option b an, Staffel gesetzt, Bericht bestanden: Alle Bedingungen sind erfüllt. Liefert (Schalter, Prüfung)."""
        schalter = self.einschalten()
        self.staffel()
        return schalter, self.ok(self.bericht())["id"]

    def planstatus(self):
        return self.planung_von(self.story)["status"]

    def nicht_b(self, code):
        """Option b verweigert mit `code`, die Planung bleibt beantragt."""
        self.nein(self.option_b(), code)
        self.assertEqual(self.planstatus(), "beantragt")


class S487Schalter(Aufbau):
    def test_s487_aus_bleibt_aus(self):
        """Im ausgelieferten Stand (keine Schalterzeile) verweigert `--als architekt --option-b` mit `option_b_aus`; auch ein Kontext, der Option b nur behauptet,
        kommt in `freigabe.erteilen` nicht weiter. Dauerauftrag und Chat bleiben bei `nur_gruender_terminal` (E16-01)."""
        self.assertIsNone(self.schalter())
        with self.sitzung():
            text = befehl("freigabe", "erteilen", self.antrag, "--mensch", "gruender", "--als", "architekt", "--option-b")
        self.assertTrue(text.startswith("REFUSED option_b_aus"), text)
        self.nein(self.im_weg(lambda: dauerauftrag.als_architekt_option_b("freigabe.erteilen")), "option_b_aus")
        with kern.im_kontext({**architekt("chat"), "herkunft": "option_b:OB-1", "auftrag": {"art": planpruefung.OPTION_B, "schalter": "OB-1"}}):
            self.nein(freigabe.erteilen(self.antrag, "gruender"), "option_b_aus")
        for art in ("chat", "dauerauftrag"):
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                self.nein(freigabe.erteilen(self.antrag, "gruender"), "nur_gruender_terminal")
        self.assertEqual(self.planstatus(), "beantragt")

    def test_s487_kein_agentenweg_setzt_den_schalter(self):
        """Weder der Weg des Architekten (Chat, Dauerauftrag, Vollmacht) noch die Stab-Sitzung, ein Agent der Firma, das Sparring oder ein Wert in der Konfiguration
        schalten Option b ein oder aus."""
        for aufruf in (planpruefung.option_b_einschalten_mensch, planpruefung.option_b_ausschalten_mensch):
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with self.subTest(aufruf=aufruf.__name__, art=art), kern.im_kontext(architekt(art)):
                    self.nein(aufruf("gruender", GRUND), "nur_gruender_terminal")
            with self.als("stabs-agent"):
                self.nein(aufruf("gruender", GRUND), "nur_gruender_terminal")
            with self.als_sitzung("stabs-agent"), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-1"}):
                self.nein(aufruf("gruender", GRUND), "nur_gruender_terminal")
            with self.als(None):
                self.nein(aufruf("sparring", GRUND), "nur_gruender_terminal")
        with self.sitzung():
            text = befehl("planpruefer", "option-b-einschalten", "--grund", GRUND, "--als", "architekt", "--chat-klausel", "Schalte Option b ein.",
                          "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1")
        self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        kern.konfiguration_setzen(option_b="an", planfreigabe_b="an", planfreigabe_b_schalter="an")
        self.assertIsNone(self.schalter())
        self.assertEqual([e for e in self.kette() if e["art"] == "planpruefer.option_b_einschalten" and e["ergebnis"] == "DECIDED"], [])

    def test_s487_gruender_schaltet_ein_und_aus(self):
        """Nur der Gründer im eigenen Terminal schaltet, mit Grund. Der Grund steht nicht in der Kette. Ein Stand, der nicht genau `an` ist, gilt als aus."""
        self.assertIsNone(self.schalter())
        with self.als(None):
            text = befehl("planpruefer", "option-b-einschalten", "--grund", GRUND, "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        kennung = self.schalter()
        self.assertIsNotNone(kennung)
        eintrag = self.letzter("planpruefer.option_b_einschalten")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["stand"]), ("DECIDED", "mensch:gruender", kennung, "an"))
        self.assertNotIn(GRUND, json.dumps(eintrag["daten"], ensure_ascii=False))
        with self.als(None):
            self.ok(planpruefung.option_b_ausschalten_mensch("gruender", "Befund"))
        self.assertIsNone(self.schalter())
        self.assertEqual(self.letzter("planpruefer.option_b_ausschalten")["agent"], "mensch:gruender")
        for grund in ("", "  ", None):
            with self.subTest(grund=grund), self.als(None):
                self.nein(planpruefung.option_b_einschalten_mensch("gruender", grund), "pflichtfeld_leer:grund")
        for stand in ("AN", "an ", "ein", ""):
            with self.subTest(stand=stand):
                self.sql("INSERT INTO planfreigabe_b_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, 'g', 'gruender', ?)", f"OB-9{len(stand)}{stand.strip()}",
                         stand, kern.jetzt_iso())
                self.assertIsNone(self.schalter())


    def test_s487_befund_cli_schaltet_option_b_aus(self):
        """Nachbesserung, Befund 1 (Widerrufstest im Register): `./firma planpruefer option-b-ausschalten` schaltet Option b aus und nur sie. Der Planprüfer
        selbst bleibt unberührt (keine neue Zeile in `planpruefer_schalter`, kein Kettentyp außer `planpruefer.option_b_ausschalten`). Fehlte der Zweig in
        `cli.planpruefer_befehl`, fiele der Aufruf auf `planpruefung.ausschalten_mensch` zurück: Option b bliebe an."""
        with self.als(None):
            self.assertTrue(befehl("planpruefer", "option-b-einschalten", "--grund", GRUND, "--mensch", "gruender").startswith("DECIDED"))
        an = self.schalter()
        self.assertIsNotNone(an)
        with kern.lesen() as db:
            vorher = [tuple(z) for z in db.execute("SELECT id, stand FROM planpruefer_schalter ORDER BY rowid").fetchall()]
        arten_vorher = len(self.kette())
        with self.als(None):
            text = befehl("planpruefer", "option-b-ausschalten", "--grund", "Befund", "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertIsNone(self.schalter())
        with kern.lesen() as db:
            self.assertEqual([tuple(z) for z in db.execute("SELECT id, stand FROM planpruefer_schalter ORDER BY rowid").fetchall()], vorher)
            zeile = db.execute("SELECT id, stand, mensch FROM planfreigabe_b_schalter ORDER BY rowid DESC LIMIT 1").fetchone()
        self.assertNotEqual(zeile["id"], an)
        self.assertEqual((zeile["stand"], zeile["mensch"]), ("aus", "gruender"))
        neu = [e["art"] for e in self.kette()[arten_vorher:] if e["ergebnis"] == "DECIDED"]
        self.assertEqual(neu, ["planpruefer.option_b_ausschalten"])
        eintrag = self.letzter("planpruefer.option_b_ausschalten")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["stand"]), ("mensch:gruender", zeile["id"], "aus"))


class S487Bedingungen(Aufbau):
    def test_s487_befund_planpruefer_aus_vor_staffel(self):
        """Nachbesserung, Befund 2 (A3, Reihenfolge): Schalter an, Planprüfer aus oder Planung aus dem Bestand, Staffel fehlt: `planpruefer_ausgeschaltet`, nicht
        `option_b_ohne_staffel`. Nur die eigene gilt-Prüfung in `option_b_pruefen` liefert das; `bedingungen_pruefen` käme erst nach der Staffel."""
        self.einschalten()
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.nicht_b("planpruefer_ausgeschaltet")
        self.sql("UPDATE planungen SET planpruefung = 'alt' WHERE id = ?", self.p)
        self.nicht_b("planpruefer_ausgeschaltet")

    def test_s487_planpruefer_aus_oder_probelauf_fehlt(self):
        """Schalter an, Bericht bestanden, aber der Planprüfer ist aus oder ohne gebuchten Probelauf (S-1676): `planpruefer_ausgeschaltet`."""
        self.bereit()
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.nicht_b("planpruefer_ausgeschaltet")
        self.sql("INSERT INTO planpruefer_schalter (id, stand, grund, mensch, ts) VALUES ('PS-1', 'an', 'g', 'gruender', ?)", kern.jetzt_iso())
        with mock.patch.object(planpruefung, "eingeschaltet", ECHT_EINGESCHALTET):
            self.nicht_b("planpruefer_ausgeschaltet")

    def test_s487_ohne_staffel(self):
        """R-11b „mit gestaffeltem Start“: ohne wirksame Staffel `option_b_ohne_staffel`, auch wenn nur ein Wert gesetzt ist."""
        self.einschalten()
        self.ok(self.bericht())
        self.nicht_b("option_b_ohne_staffel")
        kern.konfiguration_setzen(staffel_stories=2)
        self.nicht_b("option_b_ohne_staffel")

    def test_s487_ohne_pruefung(self):
        self.einschalten()
        self.staffel()
        self.nicht_b("pruefung_fehlt")

    def test_s487_pruefung_nicht_bestanden(self):
        self.einschalten()
        self.staffel()
        self.ok(self.bericht("nicht_bestanden", [pf.befund()]))
        self.nicht_b("pruefung_nicht_bestanden")

    def test_s487_pruefung_anderer_plan(self):
        self.bereit()
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.nicht_b("pruefung_anderer_plan")

    def test_s487_pruefer_nicht_unabhaengig(self):
        self.bereit()
        for wer in ("unternehmensarchitekt", "stabs-agent", "einheit-a-po", "a1-po"):
            with self.subTest(wer=wer):
                self.sql("UPDATE planpruefungen SET wer = ?", wer)
                self.nicht_b("pruefer_nicht_unabhaengig")

    def test_s487_ziel_nicht_freigegeben(self):
        self.bereit()
        self.sql("UPDATE eintraege SET status = 'entwurf' WHERE id = ?", self.ziel)
        self.nicht_b("ziel_nicht_freigegeben")

    def test_s487_budget_ueber_b(self):
        self.bereit()
        self.b(self.ZIELBUDGET_EUR - 1)
        self.nicht_b("budget_ueber_b")

    def test_s487_ohne_budget(self):
        self.bereit()
        self.sql("DELETE FROM ziel_budgets WHERE planung = ?", self.p)
        self.nicht_b("budget_fehlt")

    def test_s487_planbudget_unter_richtwert(self):
        self.bereit()
        self.saetze(10000.0, 1.0)
        self.nicht_b("planbudget_unter_richtwert")

    def test_s487_pruefung_eingabe_abweichend(self):
        self.bereit()
        self.sql("UPDATE planpruefungen SET eingabe_sha256 = ?", "b" * 64)
        self.nicht_b("pruefung_eingabe_abweichend")

    def test_s487_option_b_nur_planfreigabe(self):
        """Eine Freigabe einer anderen Art und eine andere Handlung als `freigabe.erteilen` gehen auf diesem Weg nicht."""
        self.einschalten()
        with self.als("stabs-agent"):
            andere = self.ok(freigabe.freigabe_anfragen("aktion", "Was", "Warum", "R1", "Zurück", "Beleg"))["id"]
        self.nein(self.option_b(andere), "option_b_nur_planfreigabe")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM freigaben WHERE id = ?", (andere,)).fetchone()["status"], "offen")
        self.nein(self.im_weg(lambda: dauerauftrag.als_architekt_option_b("freigabe.ablehnen")), "option_b_nur_planfreigabe")

    def test_s487_grundlage_doppelt(self):
        """`--option-b` zusammen mit Dauerauftrag, Chat oder Vollmacht: `grundlage_doppelt`."""
        self.einschalten()
        for mehr in ({"dauerauftrag": "DA-1"}, {"chat_klausel": "Gib frei."}, {"chat_zeit": kern.jetzt_iso()}, {"chat_sitzung": "s-1"}, {"vollmacht": True}):
            with self.subTest(mehr=mehr):
                self.nein(self.im_weg(lambda: dauerauftrag.als_architekt_option_b("freigabe.erteilen", **mehr)), "grundlage_doppelt")
        with self.sitzung():
            text = befehl("freigabe", "erteilen", self.antrag, "--mensch", "gruender", "--als", "architekt", "--option-b", "--vollmacht", "--grund", "Warum")
        self.assertTrue(text.startswith("REFUSED grundlage_doppelt"), text)
        self.assertEqual(self.planstatus(), "beantragt")


class S487Positiv(Aufbau):
    def test_s487_zwei_einheiten_erteilt_mit_nachweis(self):
        """Eingeschaltet in der Fixture: Eine Planung mit zwei Einheiten wird auf dem Weg Option b erteilt. Der Nachweis trägt Grundlage, Schalter, Prüfung und
        Plan-Hash, Akteur ist der Architekt für den Gründer."""
        schalter, pruefung = self.bereit()
        with kern.lesen() as db:
            self.assertEqual(sorted(planung.einheiten_der_planung(db, self.p, kern.modell())), ["A", "Q"])
        plan_hash = self.bedingungen()["plan_hash"]
        self.ok(self.option_b())
        self.assertEqual(self.planstatus(), "freigegeben")
        eintrag = self.letzter("freigabe.erteilen")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["fuer"], eintrag["herkunft"], eintrag["auftrag"]),
                         ("DECIDED", "unternehmensarchitekt", "mensch:gruender", f"option_b:{schalter}", {"art": "option_b", "schalter": schalter}))
        daten = eintrag["daten"]
        self.assertEqual((daten["id"], daten["grundlage"], daten["schalter"], daten["pruefung"], daten["plan_hash"]),
                         (self.antrag, "option_b", schalter, pruefung, plan_hash))

    def test_s487_planung_aus_dem_bestand_bleibt_unberuehrt(self):
        """Eine Planung aus dem Bestand (Spalte planpruefung alt) erreicht Option b nicht; der Gründer erteilt sie wie bisher."""
        self.bereit()
        self.sql("UPDATE planungen SET planpruefung = 'alt' WHERE id = ?", self.p)
        self.nicht_b("planpruefer_ausgeschaltet")
        self.ok(self.erteilen(self.antrag))
        self.assertEqual(self.planstatus(), "freigegeben")
        eintrag = self.letzter("freigabe.erteilen")
        self.assertEqual(eintrag["agent"], "mensch:gruender")
        self.assertNotIn("grundlage", eintrag["daten"])


class S487Vollmacht(Aufbau):
    """Entscheidung E1 des Gründers: Gilt der Planprüfer, verlangt auch die Planfreigabe unter Vollmacht die Bedingungen. `vollmacht_architekt` im Release und
    `vollmacht.WIRKSAM` bleiben unverändert; der Block hier steht nur im Modell der Testfirma."""

    def setUp(self):
        super().setUp()
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"] = {**(modell.get("platforms") or {}), "vollmacht_architekt": block()}
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")

    def unter_vollmacht(self):
        return self.weg(lambda: dauerauftrag.als_architekt("freigabe.erteilen", vollmacht=True, grund="Warum", ruecknahme=RUECKNAHME),
                        lambda: freigabe.erteilen(self.antrag, "gruender"))

    def test_s487_e1_vollmacht_verlangt_bestandene_pruefung(self):
        """Planprüfer an, kein Bericht: unter Vollmacht `pruefung_fehlt`. Planprüfer aus: wie bisher erteilt."""
        self.nein(self.unter_vollmacht(), "pruefung_fehlt")
        self.assertEqual(self.planstatus(), "beantragt")
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.ok(self.unter_vollmacht())
        self.assertEqual(self.planstatus(), "freigegeben")
        self.assertNotIn("pruefung", self.letzter("freigabe.erteilen")["daten"])


if __name__ == "__main__":
    unittest.main()
