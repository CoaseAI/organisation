import json
from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest

import backlog
import bus
import freigabe
import kern
import rahmen

TEXTE = dict(was="Was", warum="Warum", risiko="R1", rollback="Zurück", nachweis="Beleg")


class Ohne(FirmaTest):
    def test_rahmen_im_vorschlag_verweigert_alles(self):
        self.nein(rahmen.verb("inform", "G-1", "Grund"), "rahmen_nicht_festgelegt")
        self.assertEqual(self.letzter()["ergebnis"], "REFUSED")

    def test_kein_rahmen(self):
        kern.rahmen_pfad().unlink()
        self.nein(rahmen.verb("inform", "G-1", "Grund"), "kein_rahmen")
        self.nein(rahmen.rahmen_lesen(), "kein_rahmen")


class MitRahmen(FirmaTest):
    def setUp(self):
        super().setUp()
        rahmen.festlegen("mensch:gruender")

    def test_rahmen_lesen(self):
        with self.als("a1-autor-1"):
            daten = self.ok(rahmen.rahmen_lesen())
        self.assertEqual(daten["status"], "festgelegt")
        with self.als("fremd"):
            self.nein(rahmen.rahmen_lesen(), "unbekannte_identitaet")

    def test_nur_stab_oder_tandem(self):
        for agent in ("a1-po", "a1-teamcoach", "a1-autor-1", "qs-pruefer-1", "unternehmensarchitekt"):
            with self.als(agent):
                self.nein(rahmen.verb("inform", "G-1", "Grund"), "nur_stab_oder_tandem")
        with self.als("fremd"):
            self.nein(rahmen.verb("inform", "G-1", "Grund"), "unbekannte_identitaet")

    def test_antwort_decided_id(self):
        antwort = rahmen.verb("inform", "G-1", "Grund")
        self.assertEqual(antwort["status"], "DECIDED")
        self.assertTrue(kern.antwort_text(antwort).startswith(f"DECIDED {antwort['id']}"))
        self.assertEqual(self.letzter()["art"], "rahmen.verb")

    def test_unbekanntes_verb_und_pflicht(self):
        antwort = self.nein(rahmen.verb("zaubern", "G-1", "Grund"), "verb_unbekannt")
        self.assertEqual(antwort["daten"]["ersatz"], "escalate.architect")
        self.nein(rahmen.verb("inform", " ", "Grund"), "pflichtfeld_leer:gegenstand")
        self.nein(rahmen.verb("inform", "G-1", " "), "pflichtfeld_leer:grund")

    def test_tandem_nur_leitstand_verben(self):
        with self.als("einheit-a-po"):
            for verb in ("reprioritize", "defer", "repair.request", "escalate.architect", "inform"):
                self.nein(rahmen.verb(verb, "A1", "Grund"), "verb_nicht_im_leitstand")
            self.ok(rahmen.verb("restrict", "A1", "Grund"))

    def test_tandem_nur_eigene_einheit(self):
        with self.als("einheit-a-teamcoach"):
            self.nein(rahmen.verb("restrict", "Q1", "Grund"), "ausserhalb_einheit")
            self.nein(rahmen.verb("escalate.gruender", "G-1", "Grund"), "ausserhalb_einheit")
            self.ok(rahmen.verb("escalate.gruender", "G-1", "Grund", einheit="A"))
            self.nein(rahmen.verb("escalate.gruender", "G-2", "Grund", einheit="Q"), "ausserhalb_einheit")

    def test_retry_nicht_fuer_architekt(self):
        """Eintrag 052: Den Architekten startet der Stab nur mit Gruenders Auftrag (./firma lauf architekt --weg stab), nie über retry."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, kosten_usd, is_error, permission_denials) "
                       "VALUES (?, 'unternehmensarchitekt', 'I-1', 'claude-opus-5-6', '0.3.0', ?, '', '', 'steuerung', 'architekt', '', 't', 't', 0, 0, 0, 0, '[]')", ("L-7", "S-7"))
        for gegenstand in ("L-7", "S-7"):
            antwort = self.nein(rahmen.verb("retry", gegenstand, "Grund", kette="K-1"), "retry_nicht_fuer_architekt")
            self.assertIn("--weg stab", antwort["daten"]["ersatz"])

    def test_retry_grenze_aus_rahmentext(self):
        for _ in range(3):
            self.ok(rahmen.verb("retry", "S-9", "Grund", kette="K-1"))
        self.nein(rahmen.verb("retry", "S-9", "Grund", kette="K-1"), "grenze_retry")
        self.ok(rahmen.verb("retry", "S-9", "Grund", kette="K-2"))
        self.nein(rahmen.verb("retry", "S-9", "Grund"), "pflichtfeld_leer:kette")

    def test_grenze_folgt_geaendertem_rahmen(self):
        stand = json.loads(kern.rahmen_pfad().read_text(encoding="utf-8"))
        next(v for v in stand["verben"] if v["id"] == "retry")["grenze"] = "höchstens 1 je Auftragskette"
        kern.rahmen_pfad().write_text(json.dumps(stand), encoding="utf-8")
        self.ok(rahmen.verb("retry", "S-9", "Grund", kette="K-1"))
        self.nein(rahmen.verb("retry", "S-9", "Grund", kette="K-1"), "grenze_retry")

    def test_unlesbare_grenze_verweigert(self):
        stand = json.loads(kern.rahmen_pfad().read_text(encoding="utf-8"))
        next(v for v in stand["verben"] if v["id"] == "retry")["grenze"] = "nur ganz selten"
        kern.rahmen_pfad().write_text(json.dumps(stand), encoding="utf-8")
        self.nein(rahmen.verb("retry", "S-9", "Grund", kette="K-1"), "grenze_nicht_lesbar")

    def test_retry_nicht_nach_sicherheitseinwand(self):
        story = self.story_berichtet()
        self.ok(rahmen.verb("retry", story, "Grund", kette="K-1"))
        with self.als("a1-teamcoach"):
            self.ok(backlog.befund(story, "einwand", kriterium="s1", beleg="Leck", sicherheit=True))
        self.nein(rahmen.verb("retry", story, "Grund", kette="K-1"), "nach_einwand_wegen_sicherheit")
        self.nein(rahmen.verb("retry", "S-99", "Grund", kette="K-1", sicherheit=True), "nach_einwand_wegen_sicherheit")

    def test_reroute(self):
        ziel = self.ziel_bereit()
        daten = self.ok(rahmen.verb("reroute", "S-1", "Grund", an="Q1", ziel_id=ziel))
        self.assertEqual(daten["an"], "Q1")
        self.nein(rahmen.verb("reroute", "S-1", "Grund", an="kunde@example.org", ziel_id=ziel), "nie_nach_aussen")
        self.nein(rahmen.verb("reroute", "S-1", "Grund", an="Q1"), "ausserhalb_der_unternehmensziele")
        with self.als("einheit-a-po"):
            self.nein(rahmen.verb("reroute", "A1", "Grund", an="Q1", ziel_id=ziel), "ausserhalb_einheit")
            self.ok(rahmen.verb("reroute", "A1", "Grund", an="A1", ziel_id=ziel))

    def test_reroute_ziel_im_entwurf_gilt_nicht(self):
        kennung = self.ok(backlog.eintrag_anlegen("ziel", "W", "F", "Z", "K", "Q"))["id"]
        self.nein(rahmen.verb("reroute", "S-1", "Grund", an="Q1", ziel_id=kennung), "ausserhalb_der_unternehmensziele")

    def test_reprioritize(self):
        self.vorgaenge()
        with self.als("a1-autor-1"):
            erste = self.ok(bus.code_senden("a1-po", "info.share", "V-1"))["id"]
            zweite = self.ok(bus.code_senden("a1-po", "info.share", "V-2"))["id"]
        self.ok(rahmen.verb("reprioritize", zweite, "Grund", richtung="vor", auftragsart="normal"))
        with self.als("a1-po"):
            self.assertEqual([n["id"] for n in self.ok(bus.eingang())["nachrichten"]], [zweite, erste])
        self.nein(rahmen.verb("reprioritize", erste, "Grund", richtung="hinten", auftragsart="fix"), "sicherheit_und_fix_nie_nach_hinten")
        self.nein(rahmen.verb("reprioritize", erste, "Grund", richtung="hinten", auftragsart="sicherheit"), "sicherheit_und_fix_nie_nach_hinten")
        self.ok(rahmen.verb("reprioritize", erste, "Grund", richtung="hinten", auftragsart="normal"))
        self.nein(rahmen.verb("reprioritize", erste, "Grund", richtung="seitwaerts", auftragsart="normal"), "richtung_ungueltig")
        self.nein(rahmen.verb("reprioritize", erste, "Grund", richtung="vor"), "auftragsart_ungueltig")
        self.nein(rahmen.verb("reprioritize", "N-99", "Grund", richtung="vor", auftragsart="normal"), "nachricht_unbekannt")

    def test_reprioritize_vorfall_nie_nach_hinten(self):
        with kern.transaktion() as db:
            kennung = bus.systemnachricht(db, "a1-po", "gruender", "incident.report.first", "V-1", decke="decke")
        self.nein(rahmen.verb("reprioritize", kennung, "Grund", richtung="hinten", auftragsart="normal"), "sicherheit_und_fix_nie_nach_hinten")

    def test_defer(self):
        morgen = (kern.jetzt() + timedelta(days=1)).isoformat()
        self.nein(rahmen.verb("defer", "S-1", "Grund", kette="K-1"), "pflichtfeld_leer:bedingung")
        self.nein(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung="Fakt liegt vor"), "text_braucht_frist")  # Eintrag 046; vor der Schleife, die Grenze kommt vor der Form.
        for _ in range(6):
            self.ok(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung="Fakt liegt vor", frist=morgen))
        self.nein(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung="Fakt liegt vor"), "grenze_defer")

    def test_defer_text_braucht_frist(self):
        """Eintrag 046: Text als Bedingung nur mit Frist, und die Frist höchstens so weit, wie der Rahmentext sagt (Fixture: 30 Tage)."""
        antwort = self.nein(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung="wenn der Kunde antwortet"), "text_braucht_frist")
        self.assertEqual(antwort["daten"]["erlaubt"], ["Zeitpunkt (ISO)", "freigabe:<A-n>", "Text mit frist"])
        self.nein(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung="wenn der Kunde antwortet", frist="bald"), "frist_ungueltig")
        gestern = (kern.jetzt() - timedelta(days=1)).isoformat()
        self.nein(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung="wenn der Kunde antwortet", frist=gestern), "frist_vergangen")
        weit = (kern.jetzt() + timedelta(days=31)).isoformat()
        antwort = self.nein(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung="wenn der Kunde antwortet", frist=weit), "frist_zu_weit")
        self.assertEqual(antwort["daten"]["hoechstens_tage"], 30)
        knapp = (kern.jetzt() + timedelta(days=29)).isoformat()
        self.ok(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung="wenn der Kunde antwortet", frist=knapp))
        morgen = (kern.jetzt() + timedelta(days=1)).isoformat()
        daten = self.ok(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung="wenn der Kunde antwortet", frist=morgen))
        self.assertEqual((daten["bedingung"], daten["frist"]), ("wenn der Kunde antwortet", morgen))
        self.assertNotIn("freigabe", daten)
        with kern.lesen() as db:
            gespeichert = json.loads(db.execute("SELECT daten FROM verben WHERE id = ?", (daten["id"],)).fetchone()[0])
        self.assertEqual(gespeichert, {"bedingung": "wenn der Kunde antwortet", "frist": morgen})
        self.assertEqual(self.letzter("rahmen.verb")["daten"]["daten"]["frist"], morgen)

    def test_defer_freigabe_bedingung(self):
        """Eintrag 046: `freigabe:<A-n>` braucht keine Frist, aber die Freigabe muss es geben und sie muss offen sein."""
        kennung = self.ok(freigabe.freigabe_anfragen("aktion", **TEXTE))["id"]
        daten = self.ok(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung=f"freigabe:{kennung}"))
        self.assertEqual(daten["freigabe"], kennung)
        self.assertNotIn("frist", daten)
        self.assertEqual(self.ok(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung=f" freigabe: {kennung} "))["freigabe"], kennung)
        weit = (kern.jetzt() + timedelta(days=31)).isoformat()
        self.nein(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung=f"freigabe:{kennung}", frist=weit), "frist_zu_weit")
        morgen = (kern.jetzt() + timedelta(days=1)).isoformat()
        self.assertEqual(self.ok(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung=f"freigabe:{kennung}", frist=morgen))["frist"], morgen)
        antwort = self.nein(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung="freigabe:A-99"), "freigabe_unbekannt")
        self.assertEqual(antwort["daten"]["freigabe"], "A-99")
        self.nein(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung="freigabe:"), "freigabe_unbekannt")
        with self.als(None):
            self.ok(freigabe.erteilen(kennung, "gruender"))
        antwort = self.nein(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung=f"freigabe:{kennung}"), "freigabe_entschieden")
        self.assertEqual((antwort["daten"]["freigabe"], antwort["daten"]["status"]), (kennung, "erteilt"))

    def test_defer_zeitpunkt_ohne_obergrenze(self):
        """Eintrag 046 (Entscheidung des Architekten): Ein reiner Zeitpunkt gilt wie bisher und wird nicht gedeckelt, auch nicht vom Rahmentext."""
        for tage in (31, 400):
            spaeter = (kern.jetzt() + timedelta(days=tage)).isoformat()
            daten = self.ok(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung=spaeter))
            self.assertEqual(daten, {"id": daten["id"], "verb": "defer", "bedingung": spaeter})

    def test_defer_ohne_fristgrenze_im_rahmen(self):
        """Laufende Firmen behalten den alten Grenzentext bis zu einer Rahmen-Freigabe: dann keine Obergrenze, die Pflicht zur Frist kommt aber aus dem Code."""
        rahmen.festlegen("mensch:gruender", verben=[{"id": "defer", "wirkung": "Auftrag zurückstellen", "grenze": "höchstens 6 je Kette; Weckbedingung Pflicht"}])
        weit = (kern.jetzt() + timedelta(days=400)).isoformat()
        self.assertEqual(self.ok(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung="wenn der Kunde antwortet", frist=weit))["frist"], weit)
        self.nein(rahmen.verb("defer", "S-1", "Grund", kette="K-1", bedingung="wenn der Kunde antwortet"), "text_braucht_frist")

    def eintraege(self, *zeilen):
        """Einträge (id, ebene, parent) direkt anlegen: Für die Kette zählen nur Kennung und parent."""
        with kern.transaktion() as db:
            for kennung, ebene, parent in zeilen:
                db.execute("INSERT INTO eintraege (id, ebene, parent, fuer_wen, was, wozu, konsequenz, qualitaet, status, ersteller, erstellt, geaendert) "
                           "VALUES (?, ?, ?, 'F', 'W', 'Z', 'K', 'Q', 'bereit', 'o1-po', 't', 't')", (kennung, ebene, parent))

    def zwei_ketten(self):
        self.eintraege(("Z-91", "ziel", None), ("F-91", "feature", "Z-91"), ("S-91", "story", "F-91"), ("S-92", "story", "F-91"), ("S-93", "story", "F-91"),
                       ("Z-92", "ziel", None), ("F-92", "feature", "Z-92"), ("S-94", "story", "F-92"))

    def zurueckstellen(self, gegenstand, kette="K-1"):
        return rahmen.verb("defer", gegenstand, "Grund", kette=kette, bedingung=(kern.jetzt() + timedelta(days=1)).isoformat())

    def abgewiesen(self, gegenstand, kette="K-1", abgeleitet="S-91"):
        antwort = self.nein(self.zurueckstellen(gegenstand, kette), "grenze_defer")
        self.assertEqual((antwort["daten"]["hoechstens"], antwort["daten"]["kette"]), (6, abgeleitet))

    def test_defer_fremde_kette_angabe_verbraucht_nicht(self):
        """S-1697 k1 (a): auch nicht im selben Feature oder Ziel und mit derselben kette-Angabe."""
        self.zwei_ketten()
        for _ in range(6):
            self.ok(self.zurueckstellen("S-91"))
        self.abgewiesen("S-91")
        for gegenstand in ("S-92", "F-91", "Z-91", "S-94"):
            self.ok(self.zurueckstellen(gegenstand))

    def test_defer_gleicher_gegenstand_zaehlt_auch_alte_eintraege(self):
        """S-1697 k1 (b): Bestand mit freien Kettennamen zählt, auch geschlossene Verben."""
        self.zwei_ketten()
        with kern.transaktion() as db:
            for n in range(6):
                db.execute("INSERT INTO verben VALUES (?, 'defer', 'S-91', ?, '', 'A', 'alt', '{}', 'stabs-agent', '1', 'geschlossen', 't')",
                           (f"V-{900 + n}", f"frei-{n}"))
        self.abgewiesen("S-91", "frei-0")

    def test_defer_andere_kette_angabe_umgeht_nicht(self):
        """S-1697 k1 (c)."""
        self.zwei_ketten()
        for n in range(6):
            self.ok(self.zurueckstellen("S-91", f"K-{n}"))
        self.abgewiesen("S-91", "K-neu")
        self.abgewiesen(" S-91 ", "K-neu")

    def fuehrende_kennungen(self, story):
        """Verb, Adhoc, Nachricht und Lauf, die zu `story` führen; die Nachricht über das Verb."""
        verb = self.ok(rahmen.verb("inform", story, "Grund"))["id"]
        with kern.transaktion() as db:
            db.execute("INSERT INTO adhoc (id, erwartet, empfaenger, blockiert) VALUES ('AH-91', 'E', 'o1-po', ?)", (story,))
            db.execute("INSERT INTO nachrichten (id, von, an, code, decke, vorgang, frist, fingerprint, status, erstellt) "
                       "VALUES ('N-9901', 'o1-po', 'stabs-agent', 'info.share', 'auto', ?, '', 'f', 'offen', 't')", (verb,))
            db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, "
                       "kosten_usd, is_error, permission_denials) VALUES ('L-9901', 'o1-po', 'I-1', 'm', 'v', ?, '', '', '', '', '', 't', 't', 0, 0, 0, 0, '[]')",
                       (story,))
        return (verb, "AH-91", "N-9901", "L-9901")

    def test_defer_je_story_zaehlen_ihre_kennungen_zusammen(self):
        """S-1697 k1 (d): Kennungen derselben Story zählen zusammen, zwei Stories desselben Ziels getrennt."""
        self.zwei_ketten()
        kennungen = self.fuehrende_kennungen("S-91")
        for gegenstand in ("S-91", "S-91", *kennungen):
            self.ok(self.zurueckstellen(gegenstand))
        for gegenstand in ("S-91", *kennungen):
            self.abgewiesen(gegenstand, "K-neu")
        for _ in range(6):
            self.ok(self.zurueckstellen("S-92"))
        self.abgewiesen("S-92", abgeleitet="S-92")

    def test_defer_ohne_story_zaehlt_je_auftrag(self):
        """S-1697 k1: Feature, Ziel, Planung, Einheit, Team und Agent sind je ein eigener Auftrag, auch über ein Verb erreicht."""
        self.zwei_ketten()
        with kern.transaktion() as db:
            db.execute("INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES ('PL-91', 'einheiten', 1, 'gruender', 't', 't')")
        for nummer, auftrag in enumerate(("F-91", "Z-91", "PL-91", "A", "A1", "a1-po")):
            verb = f"V-{800 + nummer}"
            with kern.transaktion() as db:
                db.execute("INSERT INTO verben VALUES (?, 'inform', ?, '', '', 'A', 'alt', '{}', 'stabs-agent', '1', 'geschlossen', 't')", (verb, auftrag))
            for _ in range(5):
                self.ok(self.zurueckstellen(auftrag))
            self.ok(self.zurueckstellen(verb))
            self.abgewiesen(auftrag, "K-neu", abgeleitet=auftrag)

    def test_defer_topf_je_urheber(self):
        """S-1697 k1 (e): Erfundene Kennungen und Freitext teilen je Urheber einen Topf; ein anderer Urheber hat seinen ganzen Topf, Stories bleiben frei."""
        self.zwei_ketten()
        ins_leere = ("S-901", "S-902", "ein Auftrag", "noch ein Auftrag", "L-99999", "BF-999")
        for gegenstand in ins_leere:
            self.ok(self.zurueckstellen(gegenstand))
        self.abgewiesen("s-91", "K-neu", abgeleitet="ohne_sache:stabs-agent")
        self.ok(self.zurueckstellen("S-91"))
        # Heute darf nur der Stab defer. Den zweiten Urheber lässt der Test als Stab gelten, sonst wäre der Topf je Urheber nicht prüfbar.
        with mock.patch.object(kern, "ist_stab", lambda kennung: kennung in ("stabs-agent", "a1-po")), self.als("a1-po"):
            for gegenstand in ins_leere:
                self.ok(self.zurueckstellen(gegenstand))
            self.abgewiesen("ganz neu", abgeleitet="ohne_sache:a1-po")

    def test_bedingung_lesen(self):
        form, wert = rahmen.bedingung_lesen("2026-12-01")
        self.assertEqual((form, wert.isoformat()), ("zeitpunkt", "2026-12-01T00:00:00+00:00"))
        form, wert = rahmen.bedingung_lesen(" 2026-12-01T10:00:00+02:00 ")
        self.assertEqual((form, wert.isoformat()), ("zeitpunkt", "2026-12-01T10:00:00+02:00"))
        self.assertEqual(rahmen.bedingung_lesen("freigabe:A-23"), ("freigabe", "A-23"))
        self.assertEqual(rahmen.bedingung_lesen("  freigabe: A-23 "), ("freigabe", "A-23"))
        self.assertEqual(rahmen.bedingung_lesen("freigabe:"), ("freigabe", ""))
        self.assertEqual(rahmen.bedingung_lesen(" wenn der Kunde antwortet "), ("text", "wenn der Kunde antwortet"))
        self.assertEqual(rahmen.bedingung_lesen("Freigabe A-23 erteilt"), ("text", "Freigabe A-23 erteilt"))
        self.assertEqual(rahmen.bedingung_lesen(None), ("text", ""))

    def test_accept_until(self):
        daten = self.ok(rahmen.verb("accept.until", "G-1", "Grund", tage=30))
        self.assertIn("bis", daten)
        self.nein(rahmen.verb("accept.until", "G-1", "Grund", tage=0), "tage_ausserhalb")
        self.nein(rahmen.verb("accept.until", "G-1", "Grund", tage=31), "tage_ausserhalb")
        self.nein(rahmen.verb("accept.until", "G-1", "Grund", tage=5, sicherheit=True), "nie_sicherheit")
        self.nein(rahmen.verb("accept.until", "G-1", "Grund", tage=5, stufe="L1"), "nie_l1_oder_l2")
        self.nein(rahmen.verb("accept.until", "G-1", "Grund", tage=5, stufe="L2"), "nie_l1_oder_l2")
        self.nein(rahmen.verb("accept.until", "G-1", "Grund", tage=5, risiko="R3"), "nie_r3")

    def test_resolve_evidence_schliesst_einwand(self):
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            befund = self.ok(backlog.befund(story, "einwand", kriterium="s1", beleg="rot"))["id"]
        self.lauf_buchen("frueh", ende="2020-01-01T00:00:00+00:00")
        self.nein(rahmen.verb("resolve.evidence", befund, "Grund", nachweis_lauf="frueh"), "lauf_nicht_spaeter")
        self.lauf_buchen("kaputt", is_error=True, ende="2099-01-01T00:00:00+00:00")
        self.nein(rahmen.verb("resolve.evidence", befund, "Grund", nachweis_lauf="kaputt"), "lauf_nicht_sauber")
        self.nein(rahmen.verb("resolve.evidence", befund, "Grund", nachweis_lauf="gibt-es-nicht"), "lauf_unbekannt")
        self.nein(rahmen.verb("resolve.evidence", befund, "Grund"), "pflichtfeld_leer:nachweis_lauf")
        self.nein(rahmen.verb("resolve.evidence", "BF-99", "Grund", nachweis_lauf="frueh"), "item_unbekannt")
        self.lauf_buchen("sauber", ende="2099-01-01T00:00:00+00:00")
        self.nein(rahmen.verb("resolve.evidence", befund, "Grund", nachweis_lauf="sauber", stufe="L2"), "nie_l1_oder_l2")
        self.ok(rahmen.verb("resolve.evidence", befund, "Grund", nachweis_lauf="sauber"))
        with self.als("a1-teamcoach"):
            self.assertEqual(self.ok(backlog.lesen(story))["einwaende_offen"], 0)
            self.ok(backlog.team_pruefung(story))
        self.nein(rahmen.verb("resolve.evidence", befund, "Grund", nachweis_lauf="sauber"), "item_bereits_geschlossen")

    def test_resolve_evidence_nie_sicherheit(self):
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            befund = self.ok(backlog.befund(story, "einwand", kriterium="s1", beleg="Leck", sicherheit=True))["id"]
        self.lauf_buchen("sauber", ende="2099-01-01T00:00:00+00:00")
        self.nein(rahmen.verb("resolve.evidence", befund, "Grund", nachweis_lauf="sauber"), "nie_sicherheit")

    def test_resolve_evidence_schliesst_verb_item(self):
        item = self.ok(rahmen.verb("accept.until", "G-1", "Grund", tage=5))["id"]
        self.lauf_buchen("sauber", ende="2099-01-01T00:00:00+00:00")
        self.ok(rahmen.verb("resolve.evidence", item, "Grund", nachweis_lauf="sauber"))
        self.assertEqual(self.ok(rahmen.verben_liste(verb="accept.until", status="geschlossen"))["verben"][0]["id"], item)

    def test_fix_request(self):
        daten = self.ok(rahmen.verb("fix.request", "G-1", "Lehre", akteur="a1-po", frist="2026-12-01"))
        self.assertEqual(daten["akteur"], "a1-po")
        self.nein(rahmen.verb("fix.request", "G-1", "Lehre"), "pflichtfeld_leer:akteur")
        self.nein(rahmen.verb("fix.request", "G-1", "Lehre", akteur="niemand"), "unbekannte_identitaet")
        self.nein(rahmen.verb("fix.request", "G-1", "Lehre", akteur="a1-po", frist="bald"), "frist_ungueltig")

    def test_restrict_wirkt_und_nur_mensch_hebt_auf(self):
        daten = self.ok(rahmen.verb("restrict", "A1", "Grund"))
        self.assertEqual(daten["art"], "team")
        self.assertTrue(rahmen.eingeschraenkt("a1-autor-1"))
        self.assertFalse(rahmen.eingeschraenkt("q1-controller-1"))
        lauf = self.ok(rahmen.verb("restrict", "run-77", "Grund"))
        self.assertEqual(lauf["art"], "lauf")
        self.assertTrue(rahmen.eingeschraenkt("q1-controller-1", "run-77"))
        self.assertEqual({f.werkzeug["name"] for f in rahmen.WERKZEUGE}, {"verb", "rahmen_lesen", "verben_liste"})

    def test_repair_request(self):
        story = self.story_bereit()  # S-593: Vorgang der Nachricht ist der Gegenstand nur, wenn es ihn gibt
        daten = self.ok(rahmen.verb("repair.request", story, "Grund", einheit="A", lauf="L-1"))
        self.assertEqual(daten["an"], "einheit-a-repair")
        with self.als("einheit-a-repair"):
            self.assertEqual(self.ok(bus.eingang())["nachrichten"][0]["vorgang"], story)
        self.ok(rahmen.verb("repair.request", story, "Grund", einheit="A", lauf="L-1"))
        self.nein(rahmen.verb("repair.request", story, "Grund", einheit="A", lauf="L-1"), "grenze_repair")
        self.nein(rahmen.verb("repair.request", "S-999", "Grund", lauf="L-2"), "pflichtfeld_leer:einheit")
        self.nein(rahmen.verb("repair.request", story, "Grund", einheit="Q", lauf="L-2"), "kein_reparatur_agent")

    def test_escalate_gruender(self):
        verb = self.ok(rahmen.verb("escalate.gruender", "G-1", "Konflikt zwischen Einheiten"))["id"]
        with self.als(None):
            nachricht = self.ok(bus.eingang_mensch("gruender"))["nachrichten"][0]
        self.assertEqual((nachricht["code"], nachricht["vorgang"]), ("escalation.raise", verb))  # S-593: G-1 ist keine Kennung der Plattform

    def test_escalate_architect(self):
        self.ok(rahmen.verb("escalate.architect", "G-1", "Grund", anlass="verb_fehlt"))
        with self.als("unternehmensarchitekt"):
            self.assertEqual(len(self.ok(bus.eingang())["nachrichten"]), 1)
        self.nein(rahmen.verb("escalate.architect", "G-1", "Grund"), "anlass_ungueltig")
        self.nein(rahmen.verb("escalate.architect", "G-1", "Grund", anlass="langeweile"), "anlass_ungueltig")

    def test_verben_liste(self):
        kennung = self.ok(rahmen.verb("inform", "G-1", "Grund"))["id"]
        with self.als("a1-po"):
            self.assertEqual(self.ok(rahmen.verben_liste())["verben"][0]["id"], kennung)
            self.assertEqual(self.ok(rahmen.verben_liste(verb="retry"))["verben"], [])
        with self.als("fremd"):
            self.nein(rahmen.verben_liste(), "unbekannte_identitaet")

    def test_verben_pruefen(self):
        rahmen.verben_pruefen([{"id": "inform", "wirkung": "w", "grenze": "g"}])
        with self.assertRaises(kern.Verweigert):
            rahmen.verben_pruefen([{"id": "inform", "wirkung": "w"}])
        with self.assertRaises(kern.Verweigert):
            rahmen.verben_pruefen([{"id": "sign.document.legal", "wirkung": "w", "grenze": "g"}])
        with self.assertRaises(kern.Verweigert):
            rahmen.verben_pruefen([])


class VerbenAendern(FirmaTest):
    def test_nur_genannte_verben_aendern_sich_und_nur_lesbare(self):
        vorher = rahmen._rahmen()["verben"]
        retry = {"id": "retry", "wirkung": "w", "grenze": "höchstens 5 je Kette"}
        rahmen.verben_pruefen([retry])
        rahmen.festlegen("mensch:gruender", [retry])
        nachher = rahmen._rahmen()["verben"]
        self.assertEqual([v["id"] for v in nachher], [v["id"] for v in vorher], "Die übrigen Verben bleiben, auch escalate.gruender")
        self.assertEqual(next(v for v in nachher if v["id"] == "retry")["grenze"], "höchstens 5 je Kette")
        for falsch, grund in (({"id": "zaubern", "wirkung": "w", "grenze": "g"}, "verb_unbekannt"), ({"id": "retry", "wirkung": "w", "grenze": "maximal drei"}, "grenze_nicht_lesbar")):
            with self.assertRaises(kern.Verweigert) as fehler:
                rahmen.verben_pruefen([falsch])
            self.assertEqual(fehler.exception.grund, grund)
