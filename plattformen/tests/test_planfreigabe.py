"""S-484 (Z-38 A-k7; G-23, k7-Zurueck, k7-Ablehnen, k7-Auftraege): Urteil des Planprüfers, Listen im Planantrag, Ablehnen mit Pflichtart und die 14 Negativfälle.
Die Bedingungen der Planfreigabe misst `planpruefung.bedingungen_pruefen`, eine nur lesende Funktion; alle Beträge sind Testwerte."""
import contextlib
import contextvars
import copy
import hashlib
import io
import json
import unittest
from unittest import mock

import test_planpruefung as basis
from hilfe import FirmaTest
from test_handlung_weg import architekt

import backlog
import bus
import cli
import freigabe
import kern
import planlinter
import planpruefer
import planpruefung
import planung
import zielblick

PRUEFER = basis.PRUEFER


def befehl(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts. Liefert die Ausgabe."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        contextvars.copy_context().run(cli.main, list(argumente))
    return ausgabe.getvalue()


def befund(regel=None, schwere="hoch", **mehr):
    """Ohne Regel die Frage, deren Schwere passt: PF-2 ist hoch, PF-7 mittel."""
    regel = regel or ("PF-2" if schwere == "hoch" else "PF-7")
    return {"regel": regel, "kennung": "M-1", "text": "zu groß", "schwere": schwere, **mehr}


class Aufbau(basis.Aufbau):
    def setUp(self):
        super().setUp()
        with kern.lesen() as db:
            self.ziel = planung._ziele(db, self.p)[0]
            self.f1 = db.execute("SELECT schluessel FROM kriterien WHERE eintrag = ?", (self.feature,)).fetchone()[0]

    def traeger(self):
        return sorted([f"{self.feature}:{self.f1}", f"{self.story}:s1", f"{self.alt}:s1"])

    def zurueck(self, **anders):
        return [{"kriterium": f"{self.ziel}:k1", "grund": "Folgeplanung", "traeger": self.traeger(), **anders}]

    def zurueckgestellt(self):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT kriterium, grund, mensch FROM kriterium_zurueckgestellt WHERE planung = ?", (self.p,))]

    def verweigert(self, code, aufruf):
        with self.assertRaises(kern.Verweigert) as fang:
            aufruf()
        self.assertEqual(fang.exception.grund, code)


class MitAntrag(Aufbau):
    """Beantragt, B bekannt, Prüfer mit Identität, Bericht noch nicht da."""

    def setUp(self):
        super().setUp()
        self.b(self.ZIELBUDGET_EUR)
        self.antrag = self.ok(self.beantragen())["id"]
        self.sql("INSERT INTO planpruefer_identitaeten (agent, erteilt) VALUES (?, ?)", PRUEFER, kern.jetzt_iso())

    def bericht(self, urteil="bestanden", befunde=()):
        with kern.lesen() as db:
            paket = planung.eingabepaket(db, self.p)
        with self.als(PRUEFER):
            return planpruefung.pruefung_abgeben(self.p, planpruefer.eingabe_sha256(paket),
                                                 {"planung": self.p, "plan_hash": paket["plan_hash"], "urteil": urteil, "befunde": list(befunde)})

    def bedingungen(self):
        with kern.lesen() as db:
            return planpruefung.bedingungen_pruefen(db, self.p)

    def nicht(self, code):
        self.verweigert(code, self.bedingungen)


class Bedingungen(MitAntrag):
    def test_freigabe_mit_pruefung_gleicher_hash(self):
        kennung = self.ok(self.bericht())["id"]
        stand = self.kette()
        self.assertEqual(self.bedingungen()["pruefung"], kennung)
        self.assertEqual(self.kette(), stand)
        self.assertEqual(self.planung_von(self.story)["status"], "beantragt")

    def test_ohne_pruefung(self):
        self.nicht("pruefung_fehlt")

    def test_pruefung_nicht_bestanden(self):
        self.ok(self.bericht("nicht_bestanden", [befund()]))
        self.nicht("pruefung_nicht_bestanden")

    def linter(self, sperrt, tor="an"):
        """Gültige Daten des Plan-Linters mit einer Zeile der Checkliste; alle Werte sind Testwerte."""
        daten = copy.deepcopy(planlinter.laden())
        daten.update(tor=tor, schweren=["hoch", "mittel"], regeln=[{**z, "schwere": "hoch"} for z in daten["regeln"]],
                     checkliste=[{"regel": "PF-7", "version": 1, "schwere": "mittel", "sperrt": sperrt, "impuls_art": "schnitt", "adressat": "Test", "quelle": "Test"}])
        return mock.patch.object(planlinter, "laden", side_effect=lambda: copy.deepcopy(daten))

    def zitierter(self, **mehr):
        """Ein Befund mit Kennung und Zitat aus dem Eingabepaket (H-5), Schwere unter hoch."""
        with kern.lesen() as db:
            was = db.execute("SELECT was FROM eintraege WHERE id = ?", (self.story,)).fetchone()[0]
        return befund(**{"regel": "PF-7", "schwere": "mittel", "kennung": self.story, "zitat": was, **mehr})

    def test_sperre_der_checkliste_macht_nicht_bestanden(self):
        """S-522: `sperrt` aus der Checkliste des Plan-Linters verschärft das Urteil; ausgeschaltet, ohne Sperre und ohne H-5 bleibt es. Ersetzt sind nur die
        Daten des Plan-Linters: Schalter, H-5, Checkliste und Bericht laufen durch den echten Code."""
        for tor, spalte, sperrt, soll in (("an", "pflicht", True, "nicht_bestanden"), ("an", "pflicht", False, "bestanden"), ("aus", "pflicht", True, "bestanden"),
                                          ("an", "alt", True, "bestanden")):
            with self.subTest(tor=tor, spalte=spalte, sperrt=sperrt):
                self.sql("DELETE FROM planpruefungen")
                self.sql("UPDATE planungen SET planlinter = ? WHERE id = ?", spalte, self.p)
                with self.linter(sperrt, tor):
                    antwort = self.ok(self.bericht("bestanden", [self.zitierter()]))
                gesperrt = {"gesperrt": ["PF-7"]} if soll == "nicht_bestanden" else {}
                self.assertEqual(antwort, {"id": antwort["id"], "urteil": soll, **gesperrt})
                with kern.lesen() as db:
                    zeile, vorlage = planpruefung.letzte_pruefung(db, self.p), planpruefung.bericht(db, self.p)["pruefung"]
                kette = self.letzter("planung.pruefung")["daten"]
                self.assertEqual((zeile["urteil"], kette["ergebnis"], vorlage["ergebnis"]), (soll,) * 3)
                for daten in (json.loads(zeile["bericht"]), kette, vorlage):
                    self.assertEqual({f: w for f, w in daten.items() if f == "gesperrt"}, gesperrt)
                if gesperrt:
                    self.nicht("pruefung_nicht_bestanden")

    def test_negativ_sperre_nach_dem_bericht_gilt(self):
        """S-522: Sperrt die Checkliste erst nach dem Bericht, sind die Bedingungen nicht mehr erfüllt."""
        self.sql("UPDATE planungen SET planlinter = 'pflicht' WHERE id = ?", self.p)
        with self.linter(False):
            self.ok(self.bericht("bestanden", [self.zitierter()]))
            self.bedingungen()
            with kern.lesen() as db:
                self.assertNotIn("gesperrt_seither", planpruefung.bericht(db, self.p)["pruefung"])
                self.assertEqual(planpruefung.impuls_grund(db, self.p, "Grund"), "Grund")
        with self.linter(True):
            self.nicht("pruefung_nicht_bestanden")
            with kern.lesen() as db:
                vorlage = planpruefung.bericht(db, self.p)["pruefung"]
                self.assertEqual((vorlage["ergebnis"], vorlage["gesperrt_seither"]), ("bestanden", ["PF-7"]))
                self.assertIn("seit dem Bericht gesperrt: PF-7", planpruefung.impuls_grund(db, self.p, "Grund"))

    def test_negativ_alter_bericht_ohne_zitat_nennt_den_bericht(self):
        """S-522: Ein Bericht aus der Zeit vor dem Plan-Linter trägt kein Zitat. Der Grund ist der Bericht, nicht der Plan; bestanden ist er damit nicht."""
        self.sql("UPDATE planungen SET planlinter = 'pflicht' WHERE id = ?", self.p)
        with self.linter(False, "aus"):
            kennung = self.ok(self.bericht("bestanden", [befund(schwere="mittel", kennung=self.story)]))["id"]
            self.bedingungen()
        with self.linter(False), self.assertRaises(kern.Verweigert) as fang:
            self.bedingungen()
        self.assertEqual((fang.exception.grund, fang.exception.daten["pruefung"]), ("pruefung_ohne_h5", kennung))

    def test_negativ_sperre_ohne_gueltigen_befund_verweigert(self):
        """H-5 und die Checkliste gelten auf dem echten Weg: Ein Zitat, das nicht im Paket steht, und eine andere Schwere als die der Zeile kommen nicht durch."""
        self.sql("UPDATE planungen SET planlinter = 'pflicht' WHERE id = ?", self.p)
        for mehr in ({"zitat": "steht nirgends im Plan"}, {"schwere": "hoch"}, {"regel": "PF-10"}):
            with self.subTest(mehr=mehr), self.linter(True):
                self.nein(self.bericht("nicht_bestanden" if "schwere" in mehr else "bestanden", [self.zitierter(**mehr)]), "planlinter_verstoss")

    def test_pruefung_anderer_planinhalt(self):
        self.ok(self.bericht())
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.nicht("pruefung_anderer_plan")

    def test_pruefer_gleich_architekt_stab_planer(self):
        self.ok(self.bericht())
        for wer in ("unternehmensarchitekt", "stabs-agent", "einheit-a-po", "a1-po"):
            with self.subTest(wer=wer):
                self.sql("UPDATE planpruefungen SET wer = ?", wer)
                self.nicht("pruefer_nicht_unabhaengig")

    def test_ohne_freigegebenes_ziel(self):
        self.ok(self.bericht())
        self.sql("UPDATE eintraege SET status = 'entwurf' WHERE id = ?", self.ziel)
        self.nicht("ziel_nicht_freigegeben")

    def test_budget_ueber_b(self):
        self.ok(self.bericht())
        self.b(self.ZIELBUDGET_EUR - 1)
        self.nicht("budget_ueber_b")

    def test_ohne_b_verweigert(self):
        self.ok(self.bericht())
        self.b(None)
        self.nicht("b_fehlt")

    def test_pruefung_eingabe_abweichend(self):
        self.ok(self.bericht())
        for wert in ("", "b" * 64):
            self.sql("UPDATE planpruefungen SET eingabe_sha256 = ?", wert)
            self.nicht("pruefung_eingabe_abweichend")

    def test_widerrufene_identitaet_verweigert(self):
        self.ok(self.bericht())
        self.sql("UPDATE planpruefer_identitaeten SET widerrufen = ?", kern.jetzt_iso())
        self.nicht("nur_planpruefer")

    def test_ausgeschaltet_verweigert(self):
        self.ok(self.bericht())
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.nicht("planpruefer_ausgeschaltet")

    def test_auskunft_ueber_den_befehl(self):
        with self.als(None):
            self.assertTrue(befehl("planpruefer", "bedingungen", self.p).startswith("REFUSED pruefung_fehlt"))
            self.nein(planpruefung.bedingungen_mensch("sparring", self.p), "nur_gruender_terminal")
        kennung = self.ok(self.bericht())["id"]
        with self.als(None):
            text = befehl("planpruefer", "bedingungen", self.p)
        self.assertTrue(text.startswith("DECIDED") and kennung in text, text)
        self.assertEqual(self.planung_von(self.story)["status"], "beantragt", "erteilt nichts")
        with self.als("stabs-agent"):
            self.nein(planpruefung.bedingungen_mensch("gruender", self.p), "nur_gruender_terminal")

    def test_gruender_erteilt_ohne_pruefung_wie_bisher(self):
        self.ok(self.erteilen(self.antrag))


class Urteil(MitAntrag):
    def test_nur_hoch_mit_regel_id_sperrt(self):
        self.assertEqual(self.ok(self.bericht("bestanden", [befund("urteil"), befund(schwere="mittel")]))["urteil"], "bestanden")

    def test_hoch_mit_regel_id_ist_nicht_bestanden(self):
        self.nein(self.bericht("bestanden", [befund()]), "urteil_abweichend")
        self.assertEqual(self.ok(self.bericht("nicht_bestanden", [befund()]))["urteil"], "nicht_bestanden")

    def test_verstoss_im_bericht_verweigert(self):
        ohne = befund()
        del ohne["schwere"]
        for falsch, code in ((ohne, "schwere_fehlt"), (befund(schwere=""), "schwere_fehlt"), (befund(schwere="egal"), "schwere_unbekannt"),
                             (befund("R-99"), "regel_id_unbekannt"), (befund("R-20"), "regel_id_unbekannt"),
                             (befund(zusatz=1), "planpruefer_ergebnis_ungueltig")):
            with self.subTest(code=code):
                self.nein(self.bericht("nicht_bestanden", [falsch]), code)

    def test_schwere_der_checkliste_gilt(self):
        daten = planpruefer.checkliste()
        next(r for r in daten["regeln"] if r["id"] == "PF-7")["schwere"] = "hoch"
        with mock.patch.object(planpruefer, "checkliste", lambda d=None: daten):
            self.nein(self.bericht("bestanden", [befund(schwere="mittel")]), "schwere_abweichend")


class S1675Fragen(MitAntrag):
    """S-1675: die Zusätze zu den 16 Fragen auf dem echten Weg des Berichts."""

    linter, zitierter = Bedingungen.linter, Bedingungen.zitierter

    def befunde_der_vorlage(self):
        with self.als("a1-po"):
            return self.ok(planung.planung_lesen(self.p))["pruefung"]["befunde"]

    def hinweise(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT id, an, status, inhalt FROM nachrichten WHERE von = 'planung' AND inhalt LIKE 'Bündelvorschlag%' ORDER BY an")]

    def stand(self):
        with kern.lesen() as db:
            return (planung.plan_hash(db, self.p)["sha256"], planung.impulse_mit_antworten(db, self.p), self.planung_von(self.story)["status"],
                    db.execute("SELECT COUNT(*) FROM freigaben").fetchone()[0])

    def test_zitat_aus_zwei_getrennten_stellen_wird_verweigert(self):
        self.sql("UPDATE planungen SET planlinter = 'pflicht' WHERE id = ?", self.p)
        with self.linter(False):
            eine = self.zitierter()
            zwei = {**eine, "zitat": f"{eine['zitat']} und eine zweite Stelle"}
            self.nein(self.bericht("bestanden", [zwei]), "planlinter_verstoss")
            self.ok(self.bericht("bestanden", [eine]))

    def test_s1739_zitat_aus_zwei_echten_stellen_wird_verweigert(self):
        """S-1739 (c): Beide Stellen stehen im Paket (zwei Felder, dann zwei Stellen eines Felds), zusammengesetzt ist es kein Zitat. Gegenfall: jede allein."""
        self.sql("UPDATE planungen SET planlinter = 'pflicht' WHERE id = ?", self.p)
        self.sql("UPDATE eintraege SET was = 'Bericht sammeln und dann Zahlen pruefen', braucht = 'Zugang zum Rechenwerk' WHERE id = ?", self.story)
        erste, zweite, dritte = "Bericht sammeln", "Zugang zum Rechenwerk", "Zahlen pruefen"
        with self.linter(False):
            for paar in ((erste, zweite), (erste, dritte)):
                for trenner in (" ", " … ", "\n"):
                    with self.subTest(paar=paar, trenner=trenner):
                        self.nein(self.bericht("bestanden", [self.zitierter(zitat=trenner.join(paar))]), "planlinter_verstoss")
            for stelle in (erste, zweite, dritte):
                with self.subTest(stelle=stelle):
                    self.sql("DELETE FROM planpruefungen")
                    self.ok(self.bericht("bestanden", [self.zitierter(zitat=stelle)]))

    def test_s1739_zitat_auch_bei_ausgeschaltetem_tor_nur_zusammenhaengend(self):
        """S-1739 (c) im Auslieferungsstand, Tor aus: aus zwei echten Stellen zusammengesetzt oder erfunden verweigert, jede Stelle allein und leer geht durch."""
        self.sql("UPDATE eintraege SET was = 'Bericht sammeln und dann\nZahlen pruefen', braucht = 'Zugang zum Rechenwerk' WHERE id = ?", self.story)
        self.assertEqual(planlinter.schalter(), "aus")
        for falsch in ("Bericht sammeln Zugang zum Rechenwerk", "Bericht sammeln … Zahlen pruefen", "Bericht sammeln Zahlen pruefen", "ericht sammeln",
                       "steht nirgends im Plan"):
            with self.subTest(falsch=falsch):
                antwort = self.bericht("bestanden", [self.zitierter(zitat=falsch)])
                self.nein(antwort, "planpruefer_ergebnis_ungueltig")
                self.assertIn("befund 0: zitat_nicht_im_paket", str(antwort))
        for richtig in ("Bericht sammeln", "Zugang zum Rechenwerk", "und dann Zahlen pruefen", ""):
            with self.subTest(richtig=richtig):
                self.sql("DELETE FROM planpruefungen")
                self.ok(self.bericht("bestanden", [self.zitierter(zitat=richtig)]))

    def test_s1739_buendelhinweis_wird_sichtbar_gekuerzt(self):
        """S-1739 (b): 500 Zeichen je Vorschlag, 2.000 für die Nachricht, der Verweis auf PP-n bleibt ganz."""
        lang = [befund("PF-16", "mittel", text=f"{n}" + "x" * 3000) for n in range(6)]
        kennung = self.ok(self.bericht("bestanden", lang))["id"]
        inhalt = self.hinweise()[0]["inhalt"]
        self.assertEqual(len(inhalt), planpruefung.HINWEIS_GESAMT)
        self.assertEqual(planpruefung.HINWEIS_GESAMT, 2000)
        self.assertIn(f"(Bericht {kennung})", inhalt)
        self.assertTrue(inhalt.endswith("[gekürzt]"), inhalt[-40:])
        erster = inhalt.partition("(Zitat): ")[2].partition(" | ")[0]
        self.assertEqual((len(erster), planpruefung.HINWEIS_JE_VORSCHLAG), (500, 500))
        self.assertTrue(erster.endswith("[gekürzt]“"), erster[-40:])

    def test_s1739_kurzer_buendelhinweis_bleibt_ungekuerzt(self):
        self.ok(self.bericht("bestanden", [befund("PF-16", "mittel", text="S-1 und S-2 gemeinsam testen")]))
        inhalt = self.hinweise()[0]["inhalt"]
        self.assertTrue(inhalt.endswith("M-1: „S-1 und S-2 gemeinsam testen“"), inhalt)
        self.assertNotIn("gekürzt", inhalt)

    def test_nicht_pruefbar_zaehlt_nie_als_bestanden(self):
        offen = befund(schwere="mittel", nicht_pruefbar=True)
        self.nein(self.bericht("bestanden", [offen]), "urteil_abweichend")
        self.assertEqual(self.ok(self.bericht("nicht_bestanden", [offen]))["urteil"], "nicht_bestanden")
        self.assertEqual(self.befunde_der_vorlage(), [offen])
        self.nicht("pruefung_nicht_bestanden")

    def test_nicht_pruefbar_braucht_eine_frage_und_einen_wahrheitswert(self):
        self.nein(self.bericht("nicht_bestanden", [befund("urteil", "mittel", nicht_pruefbar=True)]), "nicht_pruefbar_ohne_frage")
        self.nein(self.bericht("nicht_bestanden", [befund(nicht_pruefbar="ja")]), "planpruefer_ergebnis_ungueltig")
        self.assertEqual(self.ok(self.bericht("bestanden", [befund(schwere="mittel", nicht_pruefbar=False)]))["urteil"], "bestanden")

    def test_frage_16_haelt_die_planfreigabe_nicht_auf(self):
        self.nein(self.bericht("nicht_bestanden", [befund("PF-16")]), "schwere_abweichend")
        self.assertEqual(self.ok(self.bericht("bestanden", [befund("PF-16", "mittel")]))["urteil"], "bestanden")
        self.bedingungen()
        self.ok(self.erteilen(self.antrag))

    def test_frage_16_nicht_pruefbar_sperrt_ohne_hinweis(self):
        antwort = self.ok(self.bericht("nicht_bestanden", [befund("PF-16", "mittel", nicht_pruefbar=True)]))
        self.assertEqual(antwort["urteil"], "nicht_bestanden")
        self.assertEqual(self.hinweise(), [])

    def test_buendelvorschlag_geht_ohne_wecken_an_stab_und_architekt(self):
        stand = self.stand()
        vorschlag = befund("PF-16", "mittel", text="S-1 und S-2 gemeinsam testen")
        self.ok(self.bericht("bestanden", [vorschlag]))
        hinweise = self.hinweise()
        self.assertEqual([(h["an"], h["status"]) for h in hinweise], [("stabs-agent", "offen"), ("unternehmensarchitekt", "offen")])
        self.assertIn("S-1 und S-2 gemeinsam testen", hinweise[0]["inhalt"])
        with kern.lesen() as db:
            self.assertEqual(bus.weckende(db, [h["id"] for h in hinweise]), [])
        self.assertEqual(self.stand(), stand, "kein Impuls, keine Freigabe, keine Änderung am Plan")

    def test_ohne_vorschlag_und_bei_verweigertem_bericht_kein_hinweis(self):
        self.nein(self.bericht("nicht_bestanden", [befund("PF-16", "mittel")]), "urteil_abweichend")
        self.ok(self.bericht("bestanden", [befund(schwere="mittel")]))
        self.assertEqual(self.hinweise(), [])

    def test_frage_12_bleibt_neben_dem_buendelvorschlag(self):
        befunde = [befund("PF-12", "mittel"), befund("PF-16", "mittel")]
        self.ok(self.bericht("bestanden", befunde))
        self.assertEqual(self.befunde_der_vorlage(), befunde)

    def test_bericht_mit_alter_regel_id_bleibt_lesbar(self):
        self.ok(self.bericht("bestanden", [befund(schwere="mittel")]))
        alt = [{"regel": "R-20", "kennung": "M-1", "text": "zu groß", "schwere": "hoch"}]
        self.sql("UPDATE planpruefungen SET bericht = ?, urteil = 'nicht_bestanden', eingabe_sha256 = ?", json.dumps({"befunde": alt}), "b" * 64)
        self.assertEqual(self.befunde_der_vorlage(), alt)


class Antrag(Aufbau):
    def test_planantrag_ohne_budget(self):
        self.sql("DELETE FROM ziel_budgets WHERE planung = ?", self.p)
        self.nein(self.beantragen(), "budget_fehlt")

    def test_planbudget_unter_richtwert(self):
        self.saetze(10000.0, 1.0)
        self.nein(self.beantragen(), "planbudget_unter_richtwert")

    def test_b_im_gegenstand_der_zielfreigabe_zaehlt_nicht(self):
        self.b(None)
        self.sql("UPDATE freigaben SET gegenstand = ? WHERE id = 'A-900'", json.dumps({"eintrag": self.ziel, "b_eur": 1e9}))
        self.nein(self.beantragen(), "b_fehlt")

    def test_budget_ueber_b_schon_im_antrag(self):
        self.b(self.ZIELBUDGET_EUR - 1)
        self.nein(self.beantragen(), "budget_ueber_b")


class Zurueckstellen(Aufbau):
    def test_traeger_abweichend(self):
        for falsch in ([], self.traeger()[:-1], self.traeger() + ["S-999:s1"], "text", [1]):
            with self.subTest(traeger=falsch):
                self.nein(self.beantragen(zurueckstellungen=self.zurueck(traeger=falsch)), "traeger_abweichend")

    def test_ungueltige_zeile_verweigert(self):
        for anders, code in (({"grund": ""}, "pflichtfeld_leer:grund"), ({"kriterium": f"{self.ziel}:k9"}, "kriterium_unbekannt"),
                             ({"kriterium": f"{self.feature}:{self.f1}"}, "kriterium_nicht_in_planung"), ({"mehr": 1}, "zurueckstellungen_ungueltig")):
            with self.subTest(code=code):
                self.nein(self.beantragen(zurueckstellungen=self.zurueck(**anders)), code)
        self.nein(self.beantragen(zurueckstellungen=self.zurueck() * 2), "bereits_zurueckgestellt")

    def test_zurueckstellung_im_planinhalt_im_hash(self):
        with kern.lesen() as db:
            vorher = planung.plan_hash(db, self.p)["sha256"]
        self.ok(self.beantragen(zurueckstellungen=self.zurueck()))
        with kern.lesen() as db:
            paket = planung.eingabepaket(db, self.p)
        self.assertNotEqual(paket["plan_hash"], vorher)
        self.assertEqual(paket["planinhalt"]["zurueckstellungsliste"], [{"kriterium": f"{self.ziel}:k1", "grund": "Folgeplanung"}])
        self.assertEqual(self.zurueckgestellt(), [])

    def test_zurueckstellung_wirksam_mit_freigabe_gruender(self):
        antrag = self.ok(self.beantragen(zurueckstellungen=self.zurueck()))["id"]
        with kern.lesen() as db:
            vorher = planung.plan_hash(db, self.p)["sha256"]
        self.nein(self.erteilen(antrag, "sparring"), "nur_gruender_terminal")
        self.assertEqual(self.zurueckgestellt(), [])
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.zurueckgestellt(), [(f"{self.ziel}:k1", "Folgeplanung", "gruender")])
        with kern.lesen() as db:
            self.assertEqual(planung.plan_hash(db, self.p)["sha256"], vorher)
        self.assertNotIn("Folgeplanung", json.dumps(self.letzter("planung.zurueckstellen")["daten"]))

    def test_gruender_stellt_nach_dem_antrag_selbst_zurueck(self):
        antrag = self.ok(self.beantragen(zurueckstellungen=self.zurueck()))["id"]
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", self.p, f"{self.ziel}:k1", "eigener Grund"))
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.zurueckgestellt(), [(f"{self.ziel}:k1", "eigener Grund", "gruender")])

    def ruecknahme(self):
        """Ruft das interne `planung.impuls` direkt: Hier geht es um die Rücknahme aller Zurückstellungen mit einem Impuls. Nach der Erteilung durch den
        Gründer erreicht diesen Impuls kein öffentlicher Weg (`freigabe.ablehnen` verweigert `bereits_entschieden`, `impuls_mensch` `status_falsch`). Die
        Rücknahme einer einzelnen Zurückstellung nach der Erteilung hat seit der Nachbesserung S-484 den öffentlichen Weg
        `./firma planung zurueckstellung-zuruecknehmen` (`ZurueckMitTrotzUndRuecknahme`)."""
        with self.als(None):
            akteur = kern.mensch_pruefen("gruender")
            with kern.transaktion() as db:
                planung.impuls(db, self.p, "g", akteur, "schnitt")

    def test_ruecknahme_der_planfreigabe_nimmt_die_zurueckstellung_zurueck(self):
        antrag = self.ok(self.beantragen(zurueckstellungen=self.zurueck()))["id"]
        self.ok(self.erteilen(antrag))
        self.ruecknahme()
        self.assertEqual(self.zurueckgestellt(), [])
        self.assertEqual(self.letzter("planung.zurueckstellung_zurueckgenommen")["daten"]["kriterien"], [f"{self.ziel}:k1"])
        self.sql("UPDATE planungen SET status = 'vorlage' WHERE id = ?", self.p)
        self.sql("UPDATE planung_impulse SET antrag = 'A-0'")
        self.ok(self.beantragen(zurueckstellungen=self.zurueck()))

    def test_ruecknahme_laesst_die_eigene_zurueckstellung_stehen(self):
        antrag = self.ok(self.beantragen(zurueckstellungen=self.zurueck()))["id"]
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", self.p, f"{self.ziel}:k1", "eigener Grund"))
        self.ok(self.erteilen(antrag))
        self.ruecknahme()
        self.assertEqual(self.zurueckgestellt(), [(f"{self.ziel}:k1", "eigener Grund", "gruender")])

    def test_zurueckstellung_vor_start_ausserhalb_planinhalt(self):
        with kern.im_kontext(architekt("chat")):
            self.nein(planung.zurueckstellen_mensch("gruender", self.p, f"{self.ziel}:k1", "g"), "zurueckstellen_nur_im_planantrag")
        with self.als("stabs-agent"):
            self.nein(planung.zurueckstellen_mensch("gruender", self.p, f"{self.ziel}:k1", "g"), "zurueckstellen_nur_im_planantrag")

    def test_gruender_stellt_im_eigenen_terminal_weiter_zurueck(self):
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", self.p, f"{self.ziel}:k1", "g"))

    def test_zurueckstellung_architekt_nach_start(self):
        self.ok(self.erteilen(self.ok(self.beantragen())["id"]))
        self.sql("UPDATE eintraege SET fence = 1 WHERE id = ?", self.story)
        with kern.im_kontext(architekt("chat")):
            self.nein(planung.zurueckstellen_mensch("gruender", self.p, f"{self.ziel}:k1", "g"), "nur_gruender_terminal")

    def test_zielabnahme_zurueckgestelltes_muss_ohne_trotz(self):
        self.ok(self.erteilen(self.ok(self.beantragen(zurueckstellungen=self.zurueck()))["id"]))
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id IN (?, ?, ?)", self.feature, self.story, self.alt)
        self.sql("UPDATE planungen SET status = 'abgeschlossen' WHERE id = ?", self.p)
        with self.als(None):
            self.nein(backlog.ziel_abnehmen_mensch("gruender", self.ziel), "muss_nicht_erfuellt")


class ZurueckMitTrotzUndRuecknahme(Aufbau):
    """Nachbesserung S-484 für 0.19.11 (Befunde 2 und 3 der blinden Prüfung, Eintrag 108): k7-Zurueck „Abnahme mit zurückgestelltem Muss nur --trotz“ auch
    mit --trotz belegt, und der öffentliche Weg, eine Zurückstellung nach der Erteilung zurückzunehmen (`./firma planung zurueckstellung-zuruecknehmen`), nur
    der Gründer im eigenen Terminal."""
    GRUND = "Folgeplanung entfällt"

    def ein(self):
        """Nachbesserung Runde 1 (Eintrag 110): Die Rücknahme wirkt nur mit dem Schalter des Gründers; ausgeliefert ist er aus."""
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.RUECKNAHME_SCHALTER, "Probe S-484"))

    def erteilt(self, eigene=False, schalter=True):
        antrag = self.ok(self.beantragen(zurueckstellungen=self.zurueck()))["id"]
        if eigene:
            with self.als(None):
                self.ok(planung.zurueckstellen_mensch("gruender", self.p, f"{self.ziel}:k1", "eigener Grund"))
        self.ok(self.erteilen(antrag))
        if schalter:
            self.ein()
        return antrag

    def zuruecknehmen(self, mensch="gruender", kriterium=None, grund=GRUND, planung_id=None):
        return planung.zurueckstellung_zuruecknehmen_mensch(mensch, planung_id or self.p, kriterium or f"{self.ziel}:k1", grund)

    def ziel_am_ende(self):
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id IN (?, ?, ?)", self.feature, self.story, self.alt)
        self.sql("UPDATE planungen SET status = 'abgeschlossen' WHERE id = ?", self.p)

    def test_s484_zielabnahme_zurueckgestelltes_muss_mit_trotz(self):
        """k7-Zurueck, zweite Hälfte: Mit --trotz und Grund nimmt der Gründer das Ziel trotz des zurückgestellten, nicht erfüllten Muss ab; ohne Grund, als
        Sparring und ohne --trotz nicht."""
        self.erteilt()
        self.ziel_am_ende()
        with self.als(None):
            self.nein(backlog.ziel_abnehmen_mensch("gruender", self.ziel), "muss_nicht_erfuellt")
            self.nein(backlog.ziel_abnehmen_mensch("gruender", self.ziel, trotz=True, grund=""), "pflichtfeld_leer:grund")
            self.nein(backlog.ziel_abnehmen_mensch("sparring", self.ziel, trotz=True, grund="g"), "nur_gruender")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM eintraege WHERE id = ?", (self.ziel,)).fetchone()[0], "bereit")
        with self.als(None):
            self.ok(backlog.ziel_abnehmen_mensch("gruender", self.ziel, trotz=True, grund="Folgeplanung trägt k1"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM eintraege WHERE id = ?", (self.ziel,)).fetchone()[0], "abgenommen")
        self.assertEqual(self.zurueckgestellt(), [(f"{self.ziel}:k1", "Folgeplanung", "gruender")])

    def test_s484_ruecknahme_nach_der_erteilung_ueber_den_befehl(self):
        """Der Gründer nimmt im eigenen Terminal zurück, was erst die Planfreigabe zurückgestellt hat. Die Planfreigabe und ihr Status bleiben, die Kette trägt
        Kriterium, Weg und sha256 des Grundes, nicht seinen Wortlaut. Ein zweites Mal geht nicht."""
        self.erteilt()
        status = self.planung_von(self.story)["status"]
        with self.als(None):
            text = befehl("planung", "zurueckstellung-zuruecknehmen", self.p, f"{self.ziel}:k1", "--grund", self.GRUND, "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertEqual(self.zurueckgestellt(), [])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM zurueckstellung_planfreigabe WHERE planung = ?", (self.p,)).fetchone()[0], 0)
            self.assertNotIn(f"{self.ziel}:k1", zielblick.zurueckgestellt(db, self.p))
        eintrag = self.letzter("planung.zurueckstellung_zurueckgenommen")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["kriterien"], eintrag["daten"]["weg"]), ("mensch:gruender", [f"{self.ziel}:k1"], "gruender_terminal"))
        self.assertEqual(eintrag["daten"]["grund_sha256"], hashlib.sha256(self.GRUND.encode("utf-8")).hexdigest())
        self.assertNotIn(self.GRUND, json.dumps(eintrag["daten"], ensure_ascii=False))
        self.assertEqual(self.planung_von(self.story)["status"], status, "die Planfreigabe bleibt")
        with self.als(None):
            self.nein(self.zuruecknehmen(), "zurueckstellung_nicht_aus_planfreigabe")

    def test_s484_ruecknahme_macht_das_muss_wieder_zur_pflicht(self):
        """Nach der Rücknahme gilt das Kriterium in der Abdeckung der Planung nicht mehr als zurückgestellt: Ohne Träger ist es wieder offen. Die Abnahme
        verlangt es weiter oder --trotz."""
        self.erteilt()
        self.sql("DELETE FROM kriterium_traeger WHERE traeger = ?", f"{self.ziel}:k1")
        with kern.lesen() as db:
            vorher = {z["kriterium"]: z.get("grund") for z in zielblick.abdeckung(db, self.p)["matrix"]}
        self.assertEqual(vorher[f"{self.ziel}:k1"], "zurueckgestellt")
        with self.als(None):
            self.ok(self.zuruecknehmen())
        with kern.lesen() as db:
            nachher = {z["kriterium"]: z.get("grund") for z in zielblick.abdeckung(db, self.p)["matrix"]}
        self.assertFalse(nachher[f"{self.ziel}:k1"], "ohne Träger und ohne Zurückstellung offen")
        self.ziel_am_ende()
        with self.als(None):
            self.nein(backlog.ziel_abnehmen_mensch("gruender", self.ziel), "muss_nicht_erfuellt")

    def test_s484_ruecknahme_laesst_die_eigene_zurueckstellung_stehen(self):
        self.erteilt(eigene=True)
        with self.als(None):
            self.nein(self.zuruecknehmen(), "zurueckstellung_nicht_aus_planfreigabe")
        self.assertEqual(self.zurueckgestellt(), [(f"{self.ziel}:k1", "eigener Grund", "gruender")])

    def test_s484_negativ_ruecknahme_vor_der_erteilung(self):
        self.ok(self.beantragen(zurueckstellungen=self.zurueck()))
        self.ein()
        with self.als(None):
            self.nein(self.zuruecknehmen(), "zurueckstellung_nicht_aus_planfreigabe")
        self.assertIsNone(self.letzter("planung.zurueckstellung_zurueckgenommen"))

    def test_s484_negativ_ruecknahme_nur_der_gruender_im_eigenen_terminal(self):
        """Nicht das Sparring (auch nicht über den Befehl), kein Agent, nicht der Architekt (auch nicht auf Gruenders Wort im Chat, mit Dauerauftrag oder unter
        Vollmacht), nicht in einer Stab-Sitzung. Der Schalter ist dabei an: Er gibt keinem dieser Wege die Rücknahme."""
        self.erteilt()
        self.assertTrue(backlog.schalter_an(backlog.RUECKNAHME_SCHALTER))
        with self.als(None):
            self.assertEqual(self.nein(self.zuruecknehmen("sparring"), "nur_gruender_terminal")["daten"]["weg"], "nur_gruender")
            with mock.patch.dict("os.environ", {"COASE_SITZUNG": "SZ-1"}):
                self.assertEqual(self.nein(self.zuruecknehmen(), "nur_gruender_terminal")["daten"]["weg"], "sitzung")
        for wer in ("stabs-agent", "unternehmensarchitekt", "einheit-a-po", PRUEFER):
            with self.subTest(wer=wer), self.als(wer):
                self.nein(self.zuruecknehmen(), "nur_gruender_terminal")
        for art in ("chat", "dauerauftrag", "vollmacht"):  # Befund 3 der Runde 1: jede Art des Architektenwegs, nicht nur der Chat
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                self.assertEqual(kern.architekt_auftrag()["art"], art)
                self.assertEqual(self.nein(self.zuruecknehmen(), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
        with self.als(None):
            text = befehl("planung", "zurueckstellung-zuruecknehmen", self.p, f"{self.ziel}:k1", "--grund", "g", "--mensch", "sparring")
        self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertEqual(self.zurueckgestellt(), [(f"{self.ziel}:k1", "Folgeplanung", "gruender")])
        self.assertIsNone(self.letzter("planung.zurueckstellung_zurueckgenommen"))

    def test_s484_negativ_ruecknahme_ungueltige_angaben(self):
        self.erteilt()
        with self.als(None):
            self.nein(self.zuruecknehmen(grund=" "), "pflichtfeld_leer:grund")
            self.nein(self.zuruecknehmen(grund="x" * (planung.GO_TEXT_MAX + 1)), "text_zu_lang:grund")
            self.nein(self.zuruecknehmen(kriterium="k1"), "kriterium_ungueltig")
            self.nein(self.zuruecknehmen(kriterium=f"{self.ziel}:k9"), "zurueckstellung_nicht_aus_planfreigabe")
            self.nein(self.zuruecknehmen(planung_id="PL-999"), "planung_unbekannt")
        self.sql("UPDATE planungen SET status = 'verworfen' WHERE id = ?", self.p)
        with self.als(None):
            self.nein(self.zuruecknehmen(), "status_falsch")
        self.assertEqual(self.zurueckgestellt(), [(f"{self.ziel}:k1", "Folgeplanung", "gruender")])

    def test_s484_kein_werkzeug_fuehrt_zur_ruecknahme(self):
        """Den Weg hat nur das Terminal: Kein Werkzeug einer Plattform und keine Positivliste nennt ihn; er steht in `handlung_weg.CLI_NUR_GRUENDER` und ist
        als Aufrufstelle ohne Zeile in E-16 eingeordnet (nie die Stab-Sitzung)."""
        import handlung_weg
        import profile
        namen = {name for liste in profile.werkzeug_positivliste().values() for name in liste}
        self.assertFalse([n for n in namen if "zuruecknehmen" in n])
        self.assertFalse([w for w in backlog.WERKZEUGE if "zuruecknehmen" in w.werkzeug["name"]])
        self.assertIn("planung.zurueckstellung-zuruecknehmen", handlung_weg.CLI_NUR_GRUENDER)
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["planung:zurueckstellung_zuruecknehmen_mensch"])

    def test_s484_ruecknahme_ausgeliefert_aus_ohne_wirkung(self):
        """Runde 1, Befund 1 (Eintrag 110): Ausgeliefert ist der Schalter aus. Der Gründer im eigenen Terminal bekommt `zurueckstellung_zuruecknehmen_aus`
        vor jeder anderen Prüfung (auch mit leerem Grund, unbekannter Planung oder ungültigem Kriterium), über das Verb und den Befehl; die Zurückstellung
        bleibt, die Kette trägt keine Rücknahme. Wer nicht der Gründer im eigenen Terminal ist, bekommt auch bei Schalter aus `nur_gruender_terminal`."""
        self.erteilt(schalter=False)
        self.assertIn(backlog.RUECKNAHME_SCHALTER, backlog.K9_SCHALTER)
        self.assertEqual(backlog.RUECKNAHME_SCHALTER, "zurueckstellung_zuruecknehmen")
        self.assertFalse(backlog.schalter_an(backlog.RUECKNAHME_SCHALTER), "ausgeliefert: keine Zeile in k9_schalter, also aus")
        with self.als(None):
            for anders in ({}, {"grund": ""}, {"planung_id": "PL-999"}, {"kriterium": "k1"}):
                with self.subTest(anders=anders):
                    daten = self.nein(self.zuruecknehmen(**anders), "zurueckstellung_zuruecknehmen_aus")["daten"]
                    self.assertEqual(daten["schluessel"], backlog.RUECKNAHME_SCHALTER)
            text = befehl("planung", "zurueckstellung-zuruecknehmen", self.p, f"{self.ziel}:k1", "--grund", self.GRUND, "--mensch", "gruender")
            self.assertTrue(text.startswith("REFUSED zurueckstellung_zuruecknehmen_aus"), text)
            self.nein(self.zuruecknehmen("sparring"), "nur_gruender_terminal")
        with kern.im_kontext(architekt("chat")):
            self.nein(self.zuruecknehmen(), "nur_gruender_terminal")
        with self.als("stabs-agent"):
            self.nein(self.zuruecknehmen(), "nur_gruender_terminal")
        self.assertEqual(self.zurueckgestellt(), [(f"{self.ziel}:k1", "Folgeplanung", "gruender")])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM zurueckstellung_planfreigabe WHERE planung = ?", (self.p,)).fetchone()[0], 1)
        self.assertIsNone(self.letzter("planung.zurueckstellung_zurueckgenommen"))

    def test_s484_ruecknahme_ausschalten_nimmt_den_weg_zurueck(self):
        """Widerruf: Der Gründer schaltet im eigenen Terminal aus; danach verweigert die Rücknahme sofort wieder, die Kette trägt beide Wechsel ohne den
        Wortlaut des Grundes."""
        self.erteilt()
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.RUECKNAHME_SCHALTER, "Befund im Betrieb"))
            self.nein(self.zuruecknehmen(), "zurueckstellung_zuruecknehmen_aus")
        self.assertFalse(backlog.schalter_an(backlog.RUECKNAHME_SCHALTER))
        self.assertEqual(self.zurueckgestellt(), [(f"{self.ziel}:k1", "Folgeplanung", "gruender")])
        ein = self.letzter(f"{backlog.RUECKNAHME_SCHALTER}.einschalten")
        aus = self.letzter(f"{backlog.RUECKNAHME_SCHALTER}.ausschalten")
        self.assertEqual((ein["agent"], aus["agent"], ein["daten"]["stand"], aus["daten"]["stand"]), ("mensch:gruender", "mensch:gruender", "an", "aus"))
        self.assertNotIn("Befund im Betrieb", json.dumps(aus["daten"], ensure_ascii=False))

    def test_s484_negativ_kein_agent_und_kein_architektenweg_schaltet_die_ruecknahme_ein(self):
        """Den Schalter setzt nur der Gründer im eigenen Terminal: kein Agent, nicht der Architekt (Chat, Dauerauftrag, Vollmacht), nicht das Sparring."""
        self.erteilt(schalter=False)
        for agent in ("stabs-agent", "unternehmensarchitekt", "einheit-a-po", PRUEFER):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(backlog.k9_einschalten_mensch("gruender", backlog.RUECKNAHME_SCHALTER, "x"), "nur_gruender_terminal")
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                self.nein(backlog.k9_einschalten_mensch("gruender", backlog.RUECKNAHME_SCHALTER, "x"), "nur_gruender_terminal")
        with self.als(None):
            self.nein(backlog.k9_einschalten_mensch("sparring", backlog.RUECKNAHME_SCHALTER, "x"), "nur_gruender_terminal")
        self.assertFalse(backlog.schalter_an(backlog.RUECKNAHME_SCHALTER))
        with self.als(None):
            self.nein(self.zuruecknehmen(), "zurueckstellung_zuruecknehmen_aus")
        self.assertEqual(self.zurueckgestellt(), [(f"{self.ziel}:k1", "Folgeplanung", "gruender")])


class PhaseB(FirmaTest):
    """Ein Muss-Zielkriterium ohne Träger, von der ersten Phase an: Nur die Vormerkung bringt die Planung bis zur Vorlage."""
    sql, saetze, b, erteilen, beantragen = (basis.Aufbau.sql, basis.Aufbau.saetze, basis.Aufbau.b, basis.Aufbau.erteilen, basis.Aufbau.beantragen)

    def setUp(self):
        super().setUp()
        self.feature = self.feature_bereit()
        self.p = self.planung_von(self.feature)["id"]
        self.sql("DELETE FROM kriterium_traeger WHERE eintrag = ?", self.feature)
        for ziel, name, wert in ((planpruefung, "eingeschaltet", lambda db: True), (self, "traeger_nachtragen", lambda *a, **k: None)):
            ersatz = mock.patch.object(ziel, name, wert)
            ersatz.start()
            self.addCleanup(ersatz.stop)
        self.saetze(1.0, 1.0)
        self.b(self.ZIELBUDGET_EUR)
        with kern.lesen() as db:
            self.kriterium = f"{planung._ziele(db, self.p)[0]}:k1"

    def vormerken(self, wer="einheit-a-po", kriterium=None, grund="Folgeplanung"):
        with self.als(wer):
            return planpruefung.zurueckstellung_vormerken(self.p, kriterium or self.kriterium, grund)

    def fertig(self):
        with self.als("einheit-a-po"):
            return planung.einheit_fertig(self.p)

    def bis_zur_vorlage(self):
        self.ok(self.vormerken())
        self.einheiten_fertig(self.p)
        self.assertEqual(self.planung_von(self.feature)["status"], "teams")
        self.story_bereit(self.feature, freigeben=False, pruefung="unittest")
        self.teams_fertig(self.p)
        self.assertEqual(self.planung_von(self.feature)["status"], "vorlage")

    def test_ohne_vormerkung_bleibt_phase_b_gesperrt(self):
        self.nein(self.fertig(), "einheit_nicht_fertig")

    def test_vormerkung_fuehrt_bis_zur_erteilung(self):
        self.bis_zur_vorlage()
        with self.als("a1-po"):
            vorgemerkt = self.ok(planung.planung_lesen(self.p))["zurueckstellungen_vorgemerkt"]
        self.assertEqual(vorgemerkt, [{"kriterium": self.kriterium, "grund": "Folgeplanung", "traeger": []}])
        antrag = self.ok(self.beantragen(zurueckstellungen=vorgemerkt))["id"]
        self.ok(self.erteilen(antrag))
        with kern.lesen() as db:
            self.assertEqual([tuple(z) for z in db.execute("SELECT kriterium, mensch FROM kriterium_zurueckgestellt")], [(self.kriterium, "gruender")])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM zurueckstellung_vorgemerkt").fetchone()[0], 0)

    def team_fertig_mit_linter(self):
        """Das letzte `team_fertig` mit eingeschaltetem Plan-Linter; seine Regeln ersetzt ein Einwand wie L6, solange das Kriterium im Plan nicht als zurückgestellt gilt."""
        gelesen = []

        def pruefen(db, kennung, m=None, ohne=(), vorgemerkt=()):
            offen = self.kriterium not in planlinter.plan_lesen(db, kennung, m, ohne, vorgemerkt)["zurueckgestellt"]
            gelesen.append(sorted(vorgemerkt))
            return [{"regel": "L6", "version": 1, "schwere": "hoch", "code": "x", "kennung": self.kriterium, "text": "x"}] if offen else []
        with mock.patch.object(planlinter, "aktiv", return_value=True), mock.patch.object(planlinter, "pruefen", side_effect=pruefen):
            self.teams_fertig(self.p)
        return gelesen

    def test_vorgemerktes_haelt_das_letzte_team_fertig_nicht_auf(self):
        self.ok(self.vormerken())
        self.einheiten_fertig(self.p)
        self.story_bereit(self.feature, freigeben=False, pruefung="unittest")
        self.assertEqual(self.team_fertig_mit_linter(), [[self.kriterium]])
        self.assertEqual(self.planung_von(self.feature)["status"], "vorlage")

    def test_negativ_vorgemerktes_und_doch_getragenes_zaehlt_im_linter_nicht(self):
        self.ok(self.vormerken())
        self.einheiten_fertig(self.p)
        self.story_bereit(self.feature, freigeben=False, pruefung="unittest")  # s1 trägt das Feature-Kriterium schon
        self.tragen()
        with self.assertRaisesRegex(AssertionError, "planlinter_verstoss"):
            self.team_fertig_mit_linter()
        self.assertEqual(self.planung_von(self.feature)["status"], "teams")

    def test_liste_der_vorlage_enthaelt_auch_die_eingetragenen(self):
        """Eine eingetragene und eine vorgemerkte: Der Antrag mit der unveränderten Liste der Vorlage geht durch."""
        self.sql("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts) "
                 "SELECT eintrag, 'k9', version, messbar, pruefart, gesetzt_von, ts FROM kriterien WHERE eintrag = ? AND schluessel = 'k1'", self.kriterium.partition(":")[0])
        zweites = self.kriterium.replace(":k1", ":k9")
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", self.p, zweites, "eigener Grund"))
        self.bis_zur_vorlage()
        liste = self.lage()["zurueckstellungen_vorgemerkt"]
        self.assertEqual([(z["kriterium"], z["grund"]) for z in liste], [(self.kriterium, "Folgeplanung"), (zweites, "eigener Grund")])
        with kern.lesen() as db:
            auftrag = planung._auftrag_vorlage(db, self.p)
        self.assertIn(f"In Phase B sind {self.kriterium} zum Zurückstellen vorgemerkt", auftrag)
        self.ok(self.erteilen(self.ok(self.beantragen(zurueckstellungen=liste))["id"]))

    def test_vorgemerkt_deckt_nur_diesen_antrag(self):
        self.bis_zur_vorlage()
        self.nein(self.beantragen(), "abdeckung_fehlt")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterium_zurueckgestellt").fetchone()[0], 0)

    def lage(self):
        with self.als("a1-po"):
            return self.ok(planung.planung_lesen(self.p))

    def tragen(self):
        self.sql("INSERT INTO kriterium_traeger (eintrag, schluessel, version, traeger, traeger_version, von, ts) VALUES (?, 'f1', 1, ?, 1, 'einheit-a-po', ?)",
                 self.feature, self.kriterium, kern.jetzt_iso())

    def test_getragenes_laesst_sich_nicht_vormerken(self):
        self.tragen()
        antwort = self.nein(self.vormerken(), "kriterium_gedeckt")
        self.assertEqual(antwort["daten"]["deckung"], "traeger")

    def test_spaeter_getragenes_bleibt_pflicht_der_teams(self):
        self.ok(self.vormerken())
        self.tragen()
        self.einheiten_fertig(self.p)
        lage = self.lage()
        self.assertNotIn("zurueckstellungen_vorgemerkt", lage)
        self.assertEqual((lage["abdeckung"]["zurueckgestellt"], lage["abdeckung"]["zurueckgestellt_transitiv"]), ([], []))
        self.assertEqual(lage["abdeckung"]["sperren"], [f"featurekriterium_ohne_traeger:{self.feature}:f1"])

    def test_auftrag_und_weigerung_nennen_die_liste(self):
        self.bis_zur_vorlage()
        with kern.lesen() as db:
            auftrag = planung._auftrag_vorlage(db, self.p)
        self.assertIn("`zurueckstellungen_vorgemerkt`", auftrag)
        self.assertNotIn("Folgeplanung", auftrag)
        antwort = self.nein(self.beantragen(), "abdeckung_fehlt")
        self.assertEqual(antwort["daten"]["vorgemerkt"], [self.kriterium])

    def test_auftrag_warnt_weiter_vor_anderen_sperren(self):
        self.bis_zur_vorlage()
        self.sql("DELETE FROM kriterium_traeger")
        with kern.lesen() as db:
            self.assertIn(f"featurekriterium_ohne_traeger:{self.feature}:f1", planung._auftrag_vorlage(db, self.p))

    def test_vorlage_des_antrags_zeigt_seinen_stand(self):
        self.bis_zur_vorlage()
        liste = self.lage()["zurueckstellungen_vorgemerkt"]
        antrag = self.ok(self.beantragen(zurueckstellungen=liste))["id"]
        self.assertEqual(self.lage()["abdeckung"]["sperren"], [])
        self.assertNotIn("zurueckstellungen_vorgemerkt", self.lage())
        self.sql("UPDATE freigaben SET gegenstand = ? WHERE id = ?", json.dumps({"planung": self.p}), antrag)
        self.assertEqual(self.lage()["abdeckung"]["sperren"], [f"zielkriterium_ohne_traeger:{self.kriterium}"])

    def test_vom_gruender_zurueckgestelltes_faellt_aus_der_liste(self):
        self.bis_zur_vorlage()
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", self.p, self.kriterium, "eigener Grund"))
        self.assertNotIn("zurueckstellungen_vorgemerkt", self.lage())
        self.ok(self.beantragen())

    def test_kriterium_eines_entfernten_ziels_faellt_aus_der_liste(self):
        self.bis_zur_vorlage()
        self.sql("DELETE FROM planung_ziele")
        with kern.lesen() as db:
            self.assertEqual(planpruefung.vormerkungen_der_vorlage(db, self.p), {})

    def test_nach_dem_ausschalten_zaehlt_keine_vormerkung(self):
        self.ok(self.vormerken())
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.nein(self.fertig(), "einheit_nicht_fertig")

    def test_impuls_loescht_die_vormerkung(self):
        self.ok(self.vormerken())
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", self.p, "anders", "schnitt"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM zurueckstellung_vorgemerkt").fetchone()[0], 0)

    def test_vormerken_verweigert(self):
        for wer in ("stabs-agent", "a1-po", "a1-autor-1"):
            with self.subTest(wer=wer):
                self.nein(self.vormerken(wer), "nur_e_po")
        self.nein(self.vormerken(grund=" "), "pflichtfeld_leer:grund")
        self.nein(self.vormerken(kriterium=self.kriterium + "9"), "kriterium_unbekannt")
        self.nein(self.vormerken(kriterium=f"{self.feature}:f1"), "kriterium_nicht_in_planung")
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.nein(self.vormerken(), "planpruefer_ausgeschaltet")
        self.ok(self.vormerken())
        self.assertNotIn("Folgeplanung", json.dumps(self.letzter("planung.zurueckstellung_vorgemerkt")["daten"]))
        self.nein(self.vormerken(), "bereits_zurueckgestellt")
        self.sql("UPDATE planungen SET status = 'vorlage' WHERE id = ?", self.p)
        self.nein(self.vormerken(), "planung_nicht_in_phase_einheiten")


class Ablehnen(Aufbau):
    def ablehnen(self, *impuls):
        with self.als(None):
            return freigabe.ablehnen(self.antrag, "gruender", "g", *impuls)

    def setUp(self):
        super().setUp()
        self.antrag = self.ok(self.beantragen())["id"]

    def test_ablehnen_ohne_impuls_art(self):
        self.nein(self.ablehnen(), "impuls_art_fehlt")
        self.nein(self.ablehnen("quer"), "impuls_art_ungueltig")

    def test_ablehnen_nur_mit_impuls_art(self):
        self.ok(self.ablehnen("schnitt"))
        self.assertEqual(self.planung_von(self.story)["status"], "einheiten")

    def test_ausgeschaltet_bleibt_ziele_der_standard(self):
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.ok(self.ablehnen())
        self.assertEqual(self.planung_von(self.story)["status"], "impuls")

    def test_e5_wiederherstellung_zielfreigabe_verweigert(self):
        self.b(None)
        self.sql("UPDATE freigaben SET status = 'abgelehnt', mensch = 'gruender' WHERE id = 'A-900'")
        with kern.im_kontext(architekt("chat")):
            self.nein(freigabe.erteilen("A-900", "gruender"), "nur_gruender_terminal")


class Auftraege(Aufbau):
    LISTE = [{"kennung": "AU-1", "zweck": "Werkzeug einrichten", "kosten_eur": 10}]

    def test_auftrag_im_planinhalt(self):
        self.b(self.ZIELBUDGET_EUR)
        antrag = self.ok(self.beantragen(auftraege=self.LISTE))["id"]
        with kern.lesen() as db:
            self.assertIn({"art": "auftrag", **self.LISTE[0]}, planung.planinhalt(db, self.p)["geplante_knoten"])
            self.verweigert("auftrag_ausserhalb_planinhalt", lambda: planpruefung.auftrag_gedeckt(db, self.p, "AU-1"))
        self.ok(self.erteilen(antrag))
        with kern.lesen() as db:
            planpruefung.auftrag_gedeckt(db, self.p, "AU-1")
        with self.als(None):
            self.assertTrue(befehl("planpruefer", "auftrag", self.p, "AU-1").startswith("DECIDED"))
            self.assertTrue(befehl("planpruefer", "auftrag", self.p, "AU-2").startswith("REFUSED auftrag_ausserhalb_planinhalt"))
        with self.als("a1-po"):
            self.nein(planpruefung.auftrag_mensch("gruender", self.p, "AU-1"), "nur_gruender_terminal")

    def test_auftrag_ausserhalb_planinhalt_verweigert(self):
        self.b(self.ZIELBUDGET_EUR)
        self.ok(self.erteilen(self.ok(self.beantragen(auftraege=self.LISTE))["id"]))
        with kern.lesen() as db:
            self.verweigert("auftrag_ausserhalb_planinhalt", lambda: planpruefung.auftrag_gedeckt(db, self.p, "AU-2"))

    def test_kosten_ueber_b_verweigert(self):
        self.b(None)
        self.nein(self.beantragen(auftraege=self.LISTE), "kosten_ueber_b")  # B unbekannt
        self.b(self.ZIELBUDGET_EUR)
        for kosten in (self.ZIELBUDGET_EUR + 1, None, 0, "10", float("inf")):
            with self.subTest(kosten=kosten):
                self.nein(self.beantragen(auftraege=[{**self.LISTE[0], "kosten_eur": kosten}]), "kosten_ueber_b")
        self.nein(self.beantragen(auftraege=self.LISTE * 2), "auftraege_ungueltig")
        self.nein(self.beantragen(auftraege=[{"kennung": "AU-1", "zweck": "z"}]), "auftraege_ungueltig")


if __name__ == "__main__":
    unittest.main()
