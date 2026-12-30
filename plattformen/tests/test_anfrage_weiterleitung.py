"""S-1498 (F-328 k2): Klasse der Triage am Anfrageticket und Weiterleitung der Beratung an Q8, ohne den Text der Anfrage.

Checked by: S-1498:k1."""
import contextvars
import json
import unittest

import test_anfrage_eingang as eingang  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen

import anfrage_eingang
import anfrage_schalter
import anfrage_weiterleitung as weiterleitung
import bus
import guard
import kern

FREITEXT = "Pruefmarke7Q9"  # steht nur im Text der Anfrage
RUMPF = f"Wie setze ich eure Arbeitsweise bei mir ein? Unsere Kennung dazu ist {FREITEXT} und wir planen mit drei Gruppen."
SATZ = "Frage, wie sich die Arbeitsweise auf ein eigenes Vorhaben anwenden lässt."


class Weiterleitung(eingang.Eingang):
    def setUp(self):
        super().setUp()
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        agenten = {a["id"]: a for a in modell["agents"]}  # das kleine Modell führt Teams und Agenten als Listen
        for team, po, umsetzung in (("Q7", "q7-po", "q7-triage-1"), ("Q8", "q8-po", "q8-antwort-1")):
            modell["teams"].append({"id": team, "unit": "Q", "po_agent": po, "teamcoach_agent": None, "umsetzung": [umsetzung]})
            for kennung, vorlage in ((po, "q1-po"), (umsetzung, "a1-autor-1")):
                modell["agents"].append({**agenten[vorlage], "id": kennung, "team": team, "unit": "Q"})
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")
        self.domain()

    def je_kanal(self, rumpf=RUMPF):
        """Ein Ticket je Kanal mit `rumpf` als Freitext."""
        return [anfrage_eingang.annehmen(kanal, nachricht)["ticket"] for kanal, nachricht in (
            ("github_issues", eingang.issue(rumpf)), ("email", {"roh": eingang.mail(rumpf)}), ("formular", eingang.signiert(eingang.formular(rumpf))))]

    def klassifizieren(self, kennung, klasse, zusammenfassung="", agent="q7-triage-1"):
        with self.als(agent):
            return weiterleitung.anfrage_klassifizieren(kennung, klasse, zusammenfassung)

    def q8(self, kennung="", agent="q8-antwort-1"):
        with self.als(agent):
            return weiterleitung.anfrage_beratung_lesen(kennung)

    def guard_als(self, agent, werkzeug, **wert):
        with self.als(agent):
            roh = {"tool_name": werkzeug, "tool_input": wert, "cwd": str(self.home), "tool_use_id": "toolu_1"}
            code, _, fehler = contextvars.copy_context().run(guard.ausfuehren, json.dumps(roh))
        return "" if code == 0 else fehler


class Zuweisung(Weiterleitung):
    def test_beratung_aus_allen_kanaelen_geht_an_q8_ohne_den_text(self):
        tickets_ = self.je_kanal()
        for kennung in tickets_:
            with self.als("q7-triage-1"):
                self.assertIn(FREITEXT, self.ok(weiterleitung.anfrage_text_lesen(kennung))["text"])
            self.assertEqual(self.ok(self.klassifizieren(kennung, "beratung", SATZ))["zugewiesen"], "Q8")
            self.assertEqual(self.zeile(kennung)["status"], "triagiert")
        for agent in ("q8-antwort-1", "q8-po"):
            liste = self.ok(self.q8(agent=agent))["tickets"]
            self.assertEqual([t["ticket"] for t in liste], tickets_)
            self.assertEqual(self.ok(self.q8(tickets_[0], agent)), {"ticket": tickets_[0], "klassifikation": "beratung", "zusammenfassung": SATZ})
        with self.als("q8-po"):
            post = self.ok(bus.eingang())
        with kern.lesen() as db:
            ablage = [dict(z) for tabelle in ("nachrichten", "anfrage_klassen", "ticket_verlauf") for z in db.execute(f"SELECT * FROM {tabelle}")]
        sicht = json.dumps([liste, post, ablage, self.kette()], ensure_ascii=False, default=str).lower()
        self.assertNotIn(FREITEXT.lower(), sicht)
        for kennung in tickets_:
            self.assertIn(kennung, json.dumps(post))

    def test_keine_andere_klasse_geht_an_q8(self):
        andere = [k for k in weiterleitung.KLASSEN if k != "beratung"]
        self.assertEqual(len(andere), 6)
        for nummer, klasse in enumerate(andere, start=100):
            with self.subTest(klasse=klasse):
                kennung = anfrage_eingang.annehmen("github_issues", eingang.issue(RUMPF, nummer=nummer))["ticket"]
                self.assertEqual(self.ok(self.klassifizieren(kennung, klasse))["zugewiesen"], "")
                self.nein(self.q8(kennung), "anfrage_nicht_zugewiesen")
        self.assertEqual(self.ok(self.q8())["tickets"], [])
        with self.als("q8-po"):
            self.assertNotIn("TK-", json.dumps(self.ok(bus.eingang())))

    def test_je_ticket_genau_eine_klasse(self):
        kennung = self.je_kanal()[0]
        self.nein(self.klassifizieren(kennung, "werbung"), "anfrage_klasse_unbekannt")
        self.ok(self.klassifizieren(kennung, "frage"))
        self.nein(self.klassifizieren(kennung, "beratung", SATZ), "anfrage_schon_klassifiziert")
        self.assertEqual(self.ok(self.q8())["tickets"], [])

    def test_vertrauliches_ticket_liest_die_triage_nicht_mehr(self):
        kennung = self.je_kanal()[0]
        self.nein(self.klassifizieren(kennung, "sicherheit", SATZ), "anfrage_zusammenfassung_nur_beratung")
        self.ok(self.klassifizieren(kennung, "sicherheit"))
        with self.als("q7-triage-1"):
            self.nein(weiterleitung.anfrage_text_lesen(kennung), "anfrage_vertraulich")

    def test_zurueckgehaltenes_ticket_wird_nicht_weitergeleitet(self):
        kennung = anfrage_eingang.annehmen("github_issues", eingang.issue(eingang.ANWEISUNG))["ticket"]
        self.nein(self.klassifizieren(kennung, "beratung", SATZ), "anfrage_zurueckgehalten")
        self.assertEqual(self.ok(self.q8())["tickets"], [])

    def test_unbekanntes_ticket(self):
        self.nein(self.klassifizieren("TK-999", "frage"), "ticket_unbekannt")
        with self.als("q7-triage-1"):
            self.nein(weiterleitung.anfrage_text_lesen("TK-999"), "ticket_unbekannt")


class Freitext(Weiterleitung):
    def test_q8_liest_den_freitext_nicht(self):
        kennung = self.je_kanal()[0]
        self.ok(self.klassifizieren(kennung, "beratung", SATZ))
        for agent in ("q8-antwort-1", "q8-po"):
            with self.subTest(agent=agent):
                with self.als(agent):
                    self.nein(weiterleitung.anfrage_text_lesen(kennung), "anfrage_freitext_gesperrt")
                    self.nein(weiterleitung.anfrage_klassifizieren(kennung, "frage"), "anfrage_freitext_gesperrt")
                datei = kern.laufzeit() / "anfrage_texte" / f"{kennung}.json"
                self.assertTrue(datei.exists())
                self.assertIn("anfrage_freitext_verdeckt", self.guard_als(agent, "Read", file_path=str(datei)))
                self.assertTrue(self.guard_als(agent, "Bash", command=f"cat laufzeit/anfrage_texte/{kennung}.json"))  # ohne Bash sperrt schon das Profil
                self.assertTrue(self.guard_als(agent, "Grep", pattern=FREITEXT, path=str(kern.laufzeit())))
        # Auch eine Rolle mit Bash kommt nicht an die Datei.
        self.assertIn("anfrage_freitext_verdeckt", self.guard_als("stabs-agent", "Bash", command=f"cat laufzeit/anfrage_texte/{kennung}.json"))

    def test_andere_rollen_lesen_weder_text_noch_beratung(self):
        kennung = self.je_kanal()[0]
        for agent in ("a1-autor-1", "stabs-agent", "q7-po"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(weiterleitung.anfrage_text_lesen(kennung), "anfrage_nur_triage")
                self.nein(weiterleitung.anfrage_beratung_lesen(), "anfrage_nur_beratung")
        self.nein(self.klassifizieren(kennung, "frage", agent="a1-autor-1"), "anfrage_nur_triage")

    def test_zusammenfassung_schreibt_nichts_aus_dem_text_ab(self):
        kennung = self.je_kanal()[0]
        for wert, grund in ((f"Kennung {FREITEXT}", "anfrage_zusammenfassung_abgeschrieben"),
                            (FREITEXT.upper(), "anfrage_zusammenfassung_abgeschrieben"),
                            ("Er fragt: wie setze ich eure Arbeitsweise bei mir ein", "anfrage_zusammenfassung_abgeschrieben"),
                            ("Siehe https://example.invalid/x", "anfrage_zusammenfassung_befund"),
                            ("Antwort an person@example.invalid", "anfrage_zusammenfassung_befund"),
                            (eingang.ANWEISUNG, "anfrage_zusammenfassung_befund"),
                            ("   ", "pflichtfeld_leer:zusammenfassung"),
                            ("wort " * 200, "text_zu_lang:zusammenfassung")):
            with self.subTest(wert=wert[:40]):
                antwort = self.nein(self.klassifizieren(kennung, "beratung", wert), grund)
                self.assertNotIn(FREITEXT.lower(), json.dumps(antwort).lower())
        self.assertEqual(self.ok(self.q8())["tickets"], [])
        self.assertEqual(self.zeile(kennung)["status"], "neu")


class Schalter(Weiterleitung):
    def ausschalten(self):
        with self.als(None):
            self.ok(anfrage_schalter.ausschalten_mensch("gruender", "eingang", "Probe"))

    def einschalten(self):
        with self.als(None):
            self.ok(anfrage_schalter.einschalten_mensch("gruender", "eingang", "Probe"))

    def bestand_und_aus(self):
        """Ein Ticket mit Text, eines in der Beratung, dann der Eingang aus."""
        offen, beratung = self.je_kanal()[:2]
        self.ok(self.klassifizieren(beratung, "beratung", SATZ))
        self.ausschalten()
        return offen, beratung

    def ohne_inhalt(self, antwort):
        roh = json.dumps(antwort, ensure_ascii=False)
        self.assertNotIn(FREITEXT, roh)
        self.assertNotIn(SATZ, roh)

    def test_aus_q7_liest_keinen_text(self):
        for kennung in self.bestand_und_aus():
            with self.subTest(kennung=kennung), self.als("q7-triage-1"):
                self.ohne_inhalt(self.nein(weiterleitung.anfrage_text_lesen(kennung), "anfrage_eingang_aus"))

    def test_aus_q8_liest_keine_liste(self):
        self.bestand_und_aus()
        for agent in ("q8-antwort-1", "q8-po"):
            with self.subTest(agent=agent):
                self.ohne_inhalt(self.nein(self.q8(agent=agent), "anfrage_eingang_aus"))

    def test_aus_q8_liest_kein_einzelnes_ticket(self):
        offen, beratung = self.bestand_und_aus()
        for agent in ("q8-antwort-1", "q8-po"):
            for kennung in (beratung, offen):
                with self.subTest(agent=agent, kennung=kennung):
                    self.ohne_inhalt(self.nein(self.q8(kennung, agent), "anfrage_eingang_aus"))

    def test_aus_q8_bekommt_beim_text_weiter_die_rollenweigerung(self):
        offen, _ = self.bestand_und_aus()
        for agent in ("q8-antwort-1", "q8-po"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(weiterleitung.anfrage_text_lesen(offen), "anfrage_freitext_gesperrt")

    def test_aus_andere_rollen_bekommen_weiter_die_rollenweigerung(self):
        offen, _ = self.bestand_und_aus()
        for agent in ("a1-autor-1", "stabs-agent", "q7-po"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(weiterleitung.anfrage_text_lesen(offen), "anfrage_nur_triage")
                self.nein(weiterleitung.anfrage_beratung_lesen(), "anfrage_nur_beratung")

    def test_wieder_an_lesen_q7_und_q8_wie_bisher(self):
        offen, beratung = self.bestand_und_aus()
        self.einschalten()
        with self.als("q7-triage-1"):
            self.assertIn(FREITEXT, self.ok(weiterleitung.anfrage_text_lesen(offen))["text"])
        self.assertEqual([t["ticket"] for t in self.ok(self.q8())["tickets"]], [beratung])
        self.assertEqual(self.ok(self.q8(beratung))["zusammenfassung"], SATZ)

    def test_wieder_an_bleiben_vertraulich_und_nicht_zugewiesen(self):
        offen, _ = self.bestand_und_aus()
        self.einschalten()
        self.nein(self.q8(offen), "anfrage_nicht_zugewiesen")
        self.ok(self.klassifizieren(offen, "sicherheit"))
        with self.als("q7-triage-1"):
            self.nein(weiterleitung.anfrage_text_lesen(offen), "anfrage_vertraulich")

    def test_bei_ausgeschaltetem_eingang_wird_nichts_angenommen(self):
        kennung = self.je_kanal()[0]
        self.ausschalten()
        self.nein(self.klassifizieren(kennung, "beratung", SATZ), "anfrage_eingang_aus")
        with self.assertRaises(kern.Verweigert) as fehler:
            anfrage_eingang.annehmen("email", {"roh": eingang.mail(RUMPF)})
        self.assertEqual(fehler.exception.grund, "anfrage_eingang_aus")
        self.assertEqual(self.zeile(kennung)["status"], "neu")
        self.einschalten()  # S-1693: Auch das Lesen ist bei ausgeschaltetem Eingang zu
        self.assertEqual(self.ok(self.q8())["tickets"], [])


if __name__ == "__main__":
    unittest.main()
