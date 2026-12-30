"""S-459 (Z-38 A-k9; A-16, R-3/R-4, B-01, B-14, k9-Eskalation, k9-Fortsetzen, k9-nurBauend): Wecken nur des Bauenden, Fortsetzen nur mit Zielagent oder
plattformbelegter Ursache, Eskalation an die Staffel aus S-458. Stub-Ebene (M-15): echte Durchgänge `takt.einmal` mit dem falschen Claude, die Rückgaben
und Außenschritte stehen als Daten.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie `test_takt.py` und `test_takt_verben.py`.
"""
import copy
import json
from datetime import timedelta
from pathlib import Path
from unittest import mock

from hilfe import kleines_modell, schreibe_json
from test_launcher import LauferTest
from test_prueflauf import PRODUKT, PrueflaufTest

from test_backlog import fortsetzungen_verbrauchen  # noqa: E402
import backlog
import eskalation
import fachreview
import is_alive
import kern
import takt


class Basis(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()

    def setze(self, story, **werte):
        with kern.transaktion() as db:
            db.execute(f"UPDATE eintraege SET {', '.join(f'{k} = ?' for k in werte)} WHERE id = ?", (*werte.values(), story))

    def eintrag(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()

    def umsetzung(self, antwort):
        return [(g["agent"], g["gegenstand"]) for g in self.ok(antwort)["gestartet"] if g["art"] == "umsetzung"]

    def rueckgabe(self, story, art="sonstiges", von="a1-autor-1", grund="geht nicht", automatisch=False, ursache="bau", ts=None):
        with kern.transaktion() as db:
            db.execute("INSERT INTO rueckgaben (id, eintrag, runde, art, kriterium, automatisch, grund, von, ts, ursache) "
                       "VALUES (?, ?, 1, ?, '', ?, ?, ?, ?, ?)",
                       (kern.neue_id(db, "RK"), story, art, int(automatisch), grund, von, ts or kern.jetzt_iso(), ursache))

    def fortsetzung(self, story, von="mensch:sparring", an="", ts=None):
        with kern.transaktion() as db:
            db.execute("INSERT INTO fortsetzungen (id, story, runde, grenze, entscheidung, von, grund, halt, marken, zaehlt, ts, an) "
                       "VALUES (?, ?, 1, 5, NULL, ?, 'g', '[]', '[]', 0, ?, ?)",
                       (kern.neue_id(db, "FS"), story, von, ts or kern.jetzt_iso(), an))

    def aussenschritt(self, bezug, status="abgeschlossen", von="a1-autor-2", erstellt=None, entschieden=None):
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "AS")
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt, "
                       "entschieden) VALUES (?, 'review', ?, 'z', 'e', 'gruender', '', '[]', '', ?, ?, ?, ?)",
                       (kennung, bezug, status, von, erstellt or kern.jetzt_iso(), entschieden or kern.jetzt_iso()))
        return kennung

    def pruefen(self, story, an=""):
        eintrag = self.eintrag(story)
        with kern.lesen() as db:
            return backlog.aenderung_pruefen(db, eintrag, an)

    def k9_ein(self, schalter=backlog.FORTSETZEN_SCHALTER):
        """Nur in der Fixture: der Gründer schaltet im eigenen Terminal ein (Nachbesserung, Befund 3)."""
        with self.als(None):
            return self.ok(backlog.k9_einschalten_mensch("gruender", schalter, "Probe in der Fixture"))


class NurBauend(Basis):
    """k9-nurBauend (A-16, B-01, Regression S-366): Zur Umsetzung weckt der Takt nur den eingetragenen `bauend`; Teilrückgabe und prueflauf-Rückgabe schließen
    ihn nicht aus; der Fachreviewer bekommt 0 Umsetzungsläufe."""

    def test_nur_bauend_geweckt(self):
        # Nachbesserung (zweite Prüfung, Befund 2): `bauend` und `fachreviewer` wirken nur bei eingeschaltetem story_besetzen; die Zeilen der Fixture stehen
        # für einen Stand, in dem der Gründer ihn eingeschaltet hat. Die Erwartungen bleiben unverändert.
        self.k9_ein(backlog.BESETZEN_SCHALTER)
        story = self.story_bereit()
        self.setze(story, bauend="a1-autor-2", fachreviewer="a1-autor-1")
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-2", story)], "nur der Bauende, nie der Fachreviewer")
        # Teilrückgabe des Bauenden und prueflauf-Rückgabe des Takts schließen ihn nicht aus.
        with self.als("a1-autor-2"):
            self.ok(backlog.ziehen(story))
            self.ok(backlog.zurueckgeben(story, "Teilstand", ursache="bau"))
        self.rueckgabe(story, art="prueflauf", von="takt", automatisch=True)
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-2", story)], "nach eigener Rückgabe und Prüflauf bekommt sie wieder der Bauende")
        with kern.lesen() as db:
            laeufe = [a[0] for a in db.execute("SELECT agent FROM laeufe WHERE story = ?", (story,))]
        self.assertNotIn("a1-autor-1", laeufe, "der Fachreviewer hat keinen Umsetzungslauf")

    def test_ohne_bauend_wie_bisher(self):
        story = self.story_bereit()
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)], "ohne Eintrag die bisherige Vergabe")


class Fortsetzen(Basis):
    """k9-Fortsetzen (R-3/R-4, H-35): `aenderung_pruefen` liest „Zielagent --an oder plattformbelegte Ursache (i)–(iii)“ mit oder."""

    def test_fortsetzen_fs91_93_95(self):
        """Fortsetzen ohne Zielagent und ohne plattformbelegte Ursache: verweigert mit fortsetzen_ohne_aenderung (FS-91/93/95)."""
        story = self.story_bereit()
        self.rueckgabe(story, von="a1-autor-1")
        with self.assertRaises(kern.Verweigert) as f:
            self.pruefen(story)
        self.assertEqual(f.exception.grund, "fortsetzen_ohne_aenderung")

    def test_fortsetzen_artwechsel_ohne_beleg(self):
        """Rückgabe-Art ohne Beleg von sonstiges auf einwand gewechselt, beide vom Agenten: kein Beleg, fortsetzen_ohne_aenderung."""
        story = self.story_bereit()
        self.rueckgabe(story, art="sonstiges", von="a1-autor-1")
        self.rueckgabe(story, art="einwand", von="a1-autor-1")
        with self.assertRaises(kern.Verweigert) as f:
            self.pruefen(story)
        self.assertEqual(f.exception.grund, "fortsetzen_ohne_aenderung")

    def test_fortsetzen_fall_i_ii(self):
        """Angenommen: (i) prueflauf-Rückgabe des Takts, (ii) abgeschlossener, in der Rückgabe genannter Außenschritt eines anderen Agenten, und ein Zielagent --an."""
        eins = self.story_bereit()
        self.rueckgabe(eins, art="prueflauf", von="takt", automatisch=True)
        self.assertEqual(self.pruefen(eins), "prueflauf")

        zwei = self.story_bereit()
        schritt = self.aussenschritt(zwei, von="a1-autor-2", erstellt="2026-01-01T00:00:00+00:00", entschieden="2026-01-01T00:00:10+00:00")
        self.rueckgabe(zwei, art="sonstiges", von="a1-autor-1", grund=f"wartet auf {schritt}", ts="2026-01-01T00:00:05+00:00")
        self.assertEqual(self.pruefen(zwei), "aussenschritt")

        drei = self.story_bereit()
        self.rueckgabe(drei, von="a1-autor-1")
        self.assertEqual(self.pruefen(drei, an="a1-autor-2"), "an", "ein anderer bauender T-UT als die letzte Rückgabe genügt")

    def test_fortsetzen_frischer_schritt(self):
        """Frisch angelegter, abgeschlossener Schritt ohne Nennung in der Rückgabe: fortsetzen_ohne_aenderung."""
        story = self.story_bereit()
        self.rueckgabe(story, von="a1-autor-1", grund="ohne Bezug", ts="2026-01-01T00:00:05+00:00")
        self.aussenschritt(story, von="a1-autor-2", erstellt="2026-01-01T00:00:08+00:00", entschieden="2026-01-01T00:00:10+00:00")
        with self.assertRaises(kern.Verweigert) as f:
            self.pruefen(story)
        self.assertEqual(f.exception.grund, "fortsetzen_ohne_aenderung")

    def test_fortsetzen_eigener_schritt(self):
        """Schritt, den der Agent der letzten Rückgabe selbst angelegt hat: fortsetzen_ohne_aenderung."""
        story = self.story_bereit()
        schritt = self.aussenschritt(story, von="a1-autor-1", erstellt="2026-01-01T00:00:00+00:00", entschieden="2026-01-01T00:00:10+00:00")
        self.rueckgabe(story, von="a1-autor-1", grund=f"siehe {schritt}", ts="2026-01-01T00:00:05+00:00")
        with self.assertRaises(kern.Verweigert) as f:
            self.pruefen(story)
        self.assertEqual(f.exception.grund, "fortsetzen_ohne_aenderung")

    def test_t27_fortsetzen_ohne_aenderung(self):
        """T-27 (Katalog v2.1): Das Sparring setzt bei eingeschaltetem Schalter ohne Zielagent und ohne Ursache fort: fortsetzen_ohne_aenderung.
        Nicht gleich T-27 zu FORTSETZEN_MAX (seit S-1375 ist der Wert 2), der bleibt als Regression (test_backlog.Fortsetzen)."""
        self.k9_ein()
        story = self.story_bereit()
        self.runden(story, takt.MAX_RUNDEN)
        with self.als(None):
            self.nein(backlog.fortsetzen_mensch("sparring", story, "weiter"), "fortsetzen_ohne_aenderung")

    def letzte_fortsetzung(self):
        return [e["daten"] for e in self.kette() if e["art"] == "backlog.fortsetzen_mensch" and e["ergebnis"] == "DECIDED"][-1]

    def test_s1331_an_traegt_bauend_um_und_weckt_den_halter_wieder(self):
        """(a), (d): Nach `fortsetzen --an` steht der Zielagent in `bauend`; hält er den Claim, weckt der Takt ihn nach dem Lauf wieder. Alt und neu stehen
        im Nachweis. Messwert: Die Story bleibt nicht mit einem Claim-Halter außerhalb von `bauend` liegen."""
        self.k9_ein(backlog.BESETZEN_SCHALTER)
        self.k9_ein()
        story = self.story_bereit()
        self.setze(story, bauend="a1-autor-1")
        self.runden(story, takt.MAX_RUNDEN, "a1-autor-1")
        with self.als(None):
            daten = self.ok(backlog.fortsetzen_mensch("sparring", story, "weiter", an="a1-autor-2"))
        self.assertEqual(daten["an"], "a1-autor-2")
        self.assertEqual(self.eintrag(story)["bauend"], "a1-autor-2")
        nachweis = self.letzte_fortsetzung()
        self.assertEqual((nachweis["bauend_alt"], nachweis["bauend"]), ("a1-autor-1", "a1-autor-2"))
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-2", story)], "der Takt vergibt genau diese Runde an den Zielagenten")
        with self.als("a1-autor-2"):
            self.ok(backlog.ziehen(story))
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-2", story)], "der Halter des Claims wird wieder geweckt")

    def test_s1331_ohne_an_bleibt_bauend(self):
        """(b): Ohne `--an` bleibt `bauend`, und der Nachweis nennt keine Änderung."""
        self.k9_ein()
        story = self.story_bereit()
        self.setze(story, bauend="a1-autor-1")
        self.runden(story, takt.MAX_RUNDEN)
        self.rueckgabe(story, art="prueflauf", von="takt", automatisch=True)
        with self.als(None):
            self.ok(backlog.fortsetzen_mensch("sparring", story, "weiter"))
        self.assertEqual(self.eintrag(story)["bauend"], "a1-autor-1")
        self.assertNotIn("bauend", self.letzte_fortsetzung())

    def test_s1331_an_ungueltig_und_aus_schreiben_nichts(self):
        """(b), (c): Ein unzulässiger Zielagent und der eingetragene Fachreviewer (auch bei ausgeschaltetem story_besetzen) verweigern an_ungueltig, ohne
        Schalter fortsetzen_k9 verweigert `--an` fortsetzen_an_aus; in keinem Fall ist etwas geschrieben."""
        story = self.story_bereit()
        self.setze(story, bauend="a1-autor-1", fachreviewer="a1-autor-2")
        self.runden(story, takt.MAX_RUNDEN)
        vorher = dict(self.eintrag(story))
        with self.als(None):
            self.nein(backlog.fortsetzen_mensch("sparring", story, "weiter", an="a1-autor-2"), "fortsetzen_an_aus")
        self.k9_ein()
        self.assertFalse(backlog.schalter_an(backlog.BESETZEN_SCHALTER))
        for an in ("a1-po", "gibt-es-nicht", "a1-autor-2", "a1-autor-1"):  # zuletzt: der Agent der letzten Rückgabe
            with self.subTest(an=an), self.als(None):
                self.nein(backlog.fortsetzen_mensch("gruender", story, "weiter", an=an), "an_ungueltig")
        self.assertEqual(dict(self.eintrag(story)), vorher)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM fortsetzungen WHERE story = ?", (story,)).fetchone()[0], 0)

    def runden(self, story, n, agent="a1-autor-1"):
        for _ in range(n):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))


class Schalter(Basis):
    """S-459 (Rechte-Teil, Entscheidung des Gründers 03.12.): fortsetzen_k9 ist ausgeliefert aus; --an verweigert, und kein Agentenweg setzt den Schalter."""

    def runden(self, story, n, agent="a1-autor-1"):
        for _ in range(n):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))

    def test_s459_fortsetzen_aus_bleibt_aus(self):
        story = self.story_bereit()
        self.runden(story, takt.MAX_RUNDEN)
        with self.als(None):  # ohne Schalter verweigert --an, das normale Fortsetzen bleibt wie vor S-459
            self.nein(backlog.fortsetzen_mensch("sparring", story, "weiter", an="a1-autor-2"), "fortsetzen_an_aus")
            self.assertEqual(self.ok(backlog.fortsetzen_mensch("sparring", story, "weiter"))["grenze"], 5)

    def test_kein_agentenweg_setzt_den_schalter(self):
        """Den Schalter setzt nur der Gründer in laufzeit/konfiguration.json; kein Werkzeug, keine CLI-Handlung, keine Vollmacht trägt ihn."""
        import profile
        for plattform in profile.PLATTFORMEN:
            modul = __import__(plattform)
            for werkzeug in modul.WERKZEUGE:
                self.assertNotIn(backlog.FORTSETZEN_SCHALTER, werkzeug.werkzeug["name"])
        self.assertFalse(backlog.schalter_an(backlog.FORTSETZEN_SCHALTER))
        self.assertFalse(backlog.schalter_an(backlog.BESETZEN_SCHALTER))


class Eskalation(Basis):
    """k9-Eskalation (A-k9, A-15): Erreicht eine Story die Grenze der Fortsetzungen, eskaliert der Takt an das Ziel der Staffel aus S-458, 0 Nachrichten an den
    Gründer. Eine geänderte Datenzeile ändert das Ziel ohne Codeänderung."""

    def mit_daten(self, daten):
        datei = Path(self.home) / "is_alive_geaendert.json"
        datei.write_text(json.dumps(daten), encoding="utf-8")
        return mock.patch.object(is_alive, "DATEI", datei)

    def runden(self, story, n, agent="a1-autor-1"):
        for _ in range(n):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))

    def eskalationen(self, story):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT an, code FROM nachrichten WHERE code = 'escalation.raise' AND vorgang = ? ORDER BY rowid", (story,))]

    def an_gruender(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = 'gruender' AND vorgang = ?", (story,)).fetchone()[0]

    def test_eskalation_nach_staffel(self):
        story = self.story_bereit()
        self.runden(story, takt.MAX_RUNDEN)
        fortsetzungen_verbrauchen(story)
        self.assertEqual(self.umsetzung(takt.einmal()), [])
        self.assertEqual(self.eskalationen(story), [("a1-po", "escalation.raise")], "erste Stufe der Staffel: T-PO")
        self.assertEqual(self.an_gruender(story), 0, "0 Nachrichten an den Gründer")
        with kern.lesen() as db:
            self.assertIsNotNone(eskalation.offen(db, story))

    def test_geaenderte_datenzeile_aendert_das_ziel(self):
        daten = is_alive.laden()
        daten["eskalation"][0]["ziel"] = "E-PO"
        story = self.story_bereit()
        self.runden(story, takt.MAX_RUNDEN)
        fortsetzungen_verbrauchen(story)
        with self.mit_daten(daten):
            self.assertEqual(self.umsetzung(takt.einmal()), [])
        self.assertEqual(self.eskalationen(story), [("einheit-a-po", "escalation.raise")], "eine geänderte Zeile ändert das Ziel ohne Codeänderung")
        self.assertEqual(self.an_gruender(story), 0)


# --- S-459, Nachbesserung: Befunde der blinden Prüfung -------------------------------------------------------------------------------------------------------

FORTSETZEN_046 = ("test_ziehen_ueber_der_rundengrenze_verweigert", "test_verbote", "test_nur_alle_gaben_zurueck_zaehlt_nicht_gegen_die_grenze",
                  "test_t27_fortsetzen_max_null_t_po_setzt_nicht_fort", "test_weg_fuer_menschen", "test_abgelaufener_claim_ist_fuer_fortsetzen_ziehbar",
                  "test_zurueckgestellt_nennt_bedingung_und_frist")


def architekt_kontext(auftrag):
    """Der Kontext des Architekten auf seinem Weg (`dauerauftrag.als_architekt`), mit der Grundlage `auftrag`; wie in test_infra_rueckgabe."""
    return {"agent": "unternehmensarchitekt", "art_akteur": "agent", "fuer": "mensch:gruender", "herkunft": f"{auftrag.get('art')}:{auftrag.get('id', '')}",
            "beleg": "umgebung", "prozess": "cli", "lauf": "", "sitzung": "", "mensch": "", "auftrag": auftrag, "architekt_weg": "story.fortsetzen"}


class Nachbesserung(Basis):
    """Je Befund ein Test, der am Stand vor der Nachbesserung rot ist."""

    def runden(self, story, n, agent="a1-autor-1"):
        for _ in range(n):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))

    def test_s459_befund_1_fortsetzen_in_test_backlog_nicht_ueberschattet(self):
        """Befund 1: Keine Klasse in test_backlog.py überschattet eine gleichnamige; `Fortsetzen` (Eintrag 046) hat wieder alle sieben Tests, und der
        Pflichtknoten Fortsetzen::test_t27_… ist die volle Fassung (Gruender fährt fort, Halt C bleibt dem T-PO)."""
        import ast
        import inspect
        import test_backlog
        quelle = (Path(__file__).resolve().parent / "test_backlog.py").read_text(encoding="utf-8")
        namen = [k.name for k in ast.parse(quelle).body if isinstance(k, ast.ClassDef)]
        self.assertEqual(sorted({n for n in namen if namen.count(n) > 1}), [], "doppelte Klassennamen überschatten Tests")
        for name in FORTSETZEN_046:
            self.assertTrue(callable(getattr(test_backlog.Fortsetzen, name, None)), name)
        t27 = inspect.getsource(test_backlog.Fortsetzen.test_t27_fortsetzen_max_null_t_po_setzt_nicht_fort)
        for teil in ("fortsetzen_mensch", "alle_gaben_zurueck", "grenze_fortsetzen"):
            self.assertIn(teil, t27)

    def test_s459_befund_2_an_nie_der_agent_der_letzten_rueckgabe_auch_fuer_gruender(self):
        """Befund 2 (E1): Auch Gruender im eigenen Terminal setzt nicht mit `--an` auf den Agenten der letzten Rückgabe fort (an_ungueltig, nichts geschrieben),
        und der Takt vergibt einer solchen Fortsetzung keine Runde."""
        self.k9_ein()
        story = self.story_bereit()
        self.runden(story, takt.MAX_RUNDEN, "a1-autor-1")
        with self.als(None):
            daten = self.nein(backlog.fortsetzen_mensch("gruender", story, "weiter", an="a1-autor-1"), "an_ungueltig")["daten"]
        self.assertEqual(daten["erwartet"], "nicht der Agent der letzten Rückgabe")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM fortsetzungen WHERE story = ?", (story,)).fetchone()[0], 0, "verweigert schreibt nichts")
        eintrag = self.eintrag(story)
        with kern.transaktion() as db:  # eine Fortsetzung auf den Agenten der letzten Rückgabe, etwa aus dem Bestand vor der Nachbesserung
            db.execute("INSERT INTO fortsetzungen (id, story, runde, grenze, entscheidung, von, grund, halt, marken, zaehlt, ts, an) "
                       "VALUES ('FS-900', ?, ?, 5, NULL, 'mensch:gruender', 'g', '[]', '[]', 0, ?, 'a1-autor-1')", (story, eintrag["runde"], kern.jetzt_iso()))
        with kern.lesen() as db:
            self.assertEqual(backlog.fortsetzung_an(db, eintrag, kern.modell()), "", "der Takt vergibt die Runde nicht an ihn")
        with kern.transaktion() as db:
            db.execute("DELETE FROM fortsetzungen WHERE id = 'FS-900'")
        with self.als(None):
            self.assertEqual(self.ok(backlog.fortsetzen_mensch("gruender", story, "weiter", an="a1-autor-2"))["an"], "a1-autor-2")
        with kern.lesen() as db:
            self.assertEqual(backlog.fortsetzung_an(db, self.eintrag(story), kern.modell()), "a1-autor-2")

    def test_s459_befund_3_konfiguration_schaltet_nicht_ein(self):
        """Befund 3: Wer laufzeit/konfiguration.json schreibt (auch `kern.konfiguration_setzen`), schaltet keinen der beiden Schalter ein."""
        kern.konfiguration_setzen(**{backlog.BESETZEN_SCHALTER: True, backlog.FORTSETZEN_SCHALTER: True})
        for schalter in backlog.K9_SCHALTER:
            self.assertFalse(backlog.schalter_an(schalter), schalter)
        story = self.story_bereit()
        with self.als("a1-po"):
            self.nein(backlog.story_besetzen(story, bauend="a1-autor-2"), "story_besetzen_aus")
        self.runden(story, takt.MAX_RUNDEN)
        with self.als(None):
            self.nein(backlog.fortsetzen_mensch("sparring", story, "weiter", an="a1-autor-2"), "fortsetzen_an_aus")

    def test_s459_befund_3_kein_agentenweg_setzt_den_schalter(self):
        """Befund 3: Kein Agent, kein Weg des Architekten (Dauerauftrag, Chat, Vollmacht) und nicht das Sparring schaltet ein; die Tabelle bleibt leer."""
        for schalter in backlog.K9_SCHALTER:
            for agent in ("unternehmensarchitekt", "stabs-agent", "a1-po", "a1-autor-1"):
                with self.subTest(schalter=schalter, agent=agent), self.als(agent):
                    self.nein(backlog.k9_einschalten_mensch("gruender", schalter, "x"), "nur_gruender_terminal")
            for auftrag in ({"art": "dauerauftrag", "id": "DA-1"}, {"art": "chat"}):
                with self.subTest(schalter=schalter, auftrag=auftrag), kern.im_kontext(architekt_kontext(auftrag)):
                    self.nein(backlog.k9_einschalten_mensch("gruender", schalter, "x"), "nur_gruender_terminal")
            with kern.im_kontext(architekt_kontext({"art": "vollmacht"})), self.assertRaises(kern.Verweigert) as weigerung:
                backlog.k9_einschalten_mensch.__wrapped__("gruender", schalter, "x")
            self.assertEqual(weigerung.exception.grund, "nur_gruender_terminal")
            with self.als(None):
                self.nein(backlog.k9_einschalten_mensch("sparring", schalter, "x"), "nur_gruender_terminal")
            self.assertFalse(backlog.schalter_an(schalter))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM k9_schalter").fetchone()[0], 0)

    def test_s459_befund_3_den_schalter_schreibt_nur_der_weg_des_gruenders(self):
        """Befund 3, statisch: Genau eine Stelle der Plattform schreibt `k9_schalter`, sie ruft `handlung_weg.nur_gruender_terminal`; kein Werkzeug führt
        zu ihr, und kein Code liest die Schalter aus der Konfiguration."""
        import ast
        import re
        from hilfe import PLATTFORMEN_ORDNER
        schreibt = re.compile(r"\b(?:INTO|UPDATE|DELETE\s+FROM)\s+k9_schalter\b", re.IGNORECASE)
        stellen = []
        for pfad in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            for knoten in ast.parse(pfad.read_text(encoding="utf-8")).body:
                name = knoten.name if isinstance(knoten, (ast.FunctionDef, ast.AsyncFunctionDef)) else "<modul>"
                stellen += [(pfad.name, name) for k in ast.walk(knoten) if isinstance(k, ast.Constant) and isinstance(k.value, str) and schreibt.search(k.value)]
        self.assertEqual(stellen, [("backlog.py", "_k9_schalten")])
        quelle = ast.unparse(next(k for k in ast.parse((PLATTFORMEN_ORDNER / "backlog.py").read_text(encoding="utf-8")).body
                                  if isinstance(k, ast.FunctionDef) and k.name == "_k9_schalten"))
        self.assertIn("handlung_weg.nur_gruender_terminal(mensch, art)", quelle)
        schalter_fn = next(k for k in ast.parse((PLATTFORMEN_ORDNER / "backlog.py").read_text(encoding="utf-8")).body
                           if isinstance(k, ast.FunctionDef) and k.name == "schalter_an")
        rumpf = "\n".join(ast.unparse(k) for k in schalter_fn.body[1:])  # ohne Docstring
        self.assertNotIn("konfiguration", rumpf, "die Konfiguration schaltet nicht")
        werkzeuge = {w.werkzeug["name"] for w in backlog.WERKZEUGE}
        self.assertFalse(werkzeuge & {"k9_einschalten_mensch", "k9_ausschalten_mensch", "_k9_schalten"})

    def test_s459_befund_3_einschalten_mit_nachweis_und_zurueck(self):
        """Befund 3: Der Gründer schaltet im eigenen Terminal ein und aus; jeder Wechsel steht in der Kette (ohne den Wortlaut des Grundes). Ein unbekannter
        Schalter, ein leerer Grund, ein anderer Stand und eine fehlende Tabelle schalten nicht ein."""
        for schalter in backlog.K9_SCHALTER:
            self.assertEqual(self.k9_ein(schalter)["stand"], backlog.K9_AN)
            self.assertTrue(backlog.schalter_an(schalter))
            eintrag = self.letzter(f"{schalter}.einschalten")
            self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["daten"]["schalter"]), ("DECIDED", "mensch:gruender", schalter))
            self.assertNotIn("Probe in der Fixture", str(eintrag))
            with self.als(None):
                self.ok(backlog.k9_ausschalten_mensch("gruender", schalter, "zurück"))
            self.assertFalse(backlog.schalter_an(schalter))
            self.assertEqual(self.letzter(f"{schalter}.ausschalten")["ergebnis"], "DECIDED")
        with self.als(None):
            self.nein(backlog.k9_einschalten_mensch("gruender", "unbekannt", "x"), "schalter_unbekannt")
            self.nein(backlog.k9_einschalten_mensch("gruender", backlog.FORTSETZEN_SCHALTER, " "), "pflichtfeld_leer:grund")
        self.assertFalse(backlog.schalter_an("unbekannt"))
        with kern.transaktion() as db:
            db.execute("INSERT INTO k9_schalter (id, schalter, stand, grund, mensch, ts) VALUES ('SK9-900', ?, 'AN', 'g', 'gruender', 'x')",
                       (backlog.FORTSETZEN_SCHALTER,))
        self.assertFalse(backlog.schalter_an(backlog.FORTSETZEN_SCHALTER), "nur genau an")
        with kern.transaktion() as db:
            db.execute("DROP TABLE k9_schalter")
            self.assertFalse(backlog.schalter_an(backlog.FORTSETZEN_SCHALTER, db), "unlesbar ist aus")


class NachbesserungZwei(Basis):
    """Zweite blinde Prüfung (Sammelnachbesserung): je echtem Befund ein Test. Befund 1 deckt Lücken ab (rot gegen die beschriebene Mutation), Befund 2 ist
    rot am Stand vor dieser Nachbesserung."""

    def runden(self, story, n, agent="a1-autor-1"):
        for _ in range(n):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))

    def fortsetzungen(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM fortsetzungen WHERE story = ?", (story,)).fetchone()[0]

    def test_s459_befund_architekt_unter_da1_gebunden_gruender_nicht(self):
        """Befund 1 (E2): Bei eingeschaltetem Schalter bindet `fortsetzen_ohne_aenderung` den Architekten auf seinem Weg (`--als architekt`, DA-1 und Chat),
        Gruender im eigenen Terminal nicht. Rot, sobald `gebunden` den Architekten auslässt (`mensch == 'sparring'` allein) oder Gruender mitbindet."""
        self.k9_ein()
        story = self.story_bereit()
        self.runden(story, takt.MAX_RUNDEN)
        for auftrag in ({"art": "dauerauftrag", "id": "DA-1"}, {"art": "chat"}):
            with self.subTest(auftrag=auftrag), kern.im_kontext(architekt_kontext(auftrag)):
                self.nein(backlog.fortsetzen_mensch("gruender", story, "weiter"), "fortsetzen_ohne_aenderung")
        self.assertEqual(self.fortsetzungen(story), 0, "verweigert schreibt nichts")
        with self.als(None):  # E2: der Gründer im eigenen Terminal, ohne Zielagent und ohne Ursache
            daten = self.ok(backlog.fortsetzen_mensch("gruender", story, "weiter"))
        self.assertNotIn("an", daten)
        self.assertEqual(self.fortsetzungen(story), 1)

    def test_s459_befund_prueflauf_eines_agenten_ist_keine_ursache(self):
        """Befund 1, Negativfall zu (i): Eine Rückgabe der Art prueflauf, die ein T-UT selbst gewählt hat (automatisch 0, von a1-autor-1), ist keine
        plattformbelegte Ursache; das Sparring wird verweigert. Erst die prueflauf-Rückgabe des Takts trägt die Fortsetzung."""
        self.k9_ein()
        story = self.story_bereit()
        self.runden(story, takt.MAX_RUNDEN - 1)
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))
            self.ok(backlog.zurueckgeben(story, "Prüflauf rot", art="prueflauf", ursache="bau"))
        with kern.lesen() as db:
            letzte = db.execute("SELECT art, automatisch, von FROM rueckgaben WHERE eintrag = ? ORDER BY rowid DESC LIMIT 1", (story,)).fetchone()
            self.assertEqual(tuple(letzte), ("prueflauf", 0, "a1-autor-1"))
            self.assertEqual(backlog.ursache_seit_fortsetzung(db, self.eintrag(story)), "")
        with self.als(None):
            self.nein(backlog.fortsetzen_mensch("sparring", story, "weiter"), "fortsetzen_ohne_aenderung")
        self.assertEqual(self.fortsetzungen(story), 0)
        self.rueckgabe(story, art="prueflauf", von="takt", automatisch=True)
        with self.als(None):
            self.ok(backlog.fortsetzen_mensch("sparring", story, "weiter"))

    def test_s459_befund_besetzen_aus_wirkt_nicht_mehr(self):
        """Befund 2: Schaltet der Gründer story_besetzen wieder aus, wirken die gesetzten Werte nicht mehr: Der Takt vergibt wie vor S-459 (auch an den früher
        eingetragenen Fachreviewer), die Spalten bleiben, wie sie sind."""
        self.k9_ein(backlog.BESETZEN_SCHALTER)
        story = self.story_bereit()
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-2", fachreviewer="a1-autor-1"))
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.BESETZEN_SCHALTER, "zurück"))
        eintrag, m = self.eintrag(story), kern.modell()
        self.assertEqual((eintrag["bauend"], eintrag["fachreviewer"]), ("a1-autor-2", "a1-autor-1"), "die Spalten bleiben")
        with kern.lesen() as db:
            self.assertEqual(backlog.bauend_aktiv(eintrag, m, db), "")
            self.assertEqual(backlog.fachreviewer_eingetragen(eintrag, db), "")
            self.assertTrue(backlog.zur_umsetzung_weckbar(eintrag, "a1-autor-1", m, db))
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)], "aus: die bisherige Vergabe")

    def test_s459_befund_halt_c_greift_nach_dem_ausschalten(self):
        """Befund 2: Mit Schalter schließt der eingetragene Bauende Halt C aus; nach dem Ausschalten greift Halt C (alle_gaben_zurueck) wieder, im Takt und in
        `backlog.halt`."""
        self.k9_ein(backlog.BESETZEN_SCHALTER)
        story = self.story_bereit()
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-2"))
        self.runden(story, 1, "a1-autor-2")
        self.runden(story, 1, "a1-autor-1")

        def halt_c():
            uebersprungen = takt.faellige_arbeit()[1]
            return any(u.get("gegenstand") == story and u.get("grund") == "alle_gaben_zurueck" for u in uebersprungen)
        self.assertFalse(halt_c(), "an: Rückgaben des Bauenden schließen ihn nicht aus")
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.BESETZEN_SCHALTER, "zurück"))
        self.assertTrue(halt_c(), "aus: Halt C wie vor S-459")
        with kern.lesen() as db:
            self.assertIn("alle_gaben_zurueck", backlog.halt(db, self.eintrag(story), kern.modell()))

    def test_s459_befund_an_wirkt_nach_dem_ausschalten_nicht(self):
        """Befund 2: Das `an` der Fortsetzung der laufenden Runde wirkt nur bei eingeschaltetem fortsetzen_k9; nach dem Ausschalten vergibt der Takt die
        Runde nicht mehr an den Zielagenten."""
        self.k9_ein()
        story = self.story_bereit()
        self.runden(story, takt.MAX_RUNDEN)
        with self.als(None):
            self.ok(backlog.fortsetzen_mensch("sparring", story, "weiter", an="a1-autor-2"))
        with kern.lesen() as db:
            self.assertEqual(backlog.fortsetzung_an(db, self.eintrag(story), kern.modell()), "a1-autor-2")
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.FORTSETZEN_SCHALTER, "zurück"))
        with kern.lesen() as db:
            self.assertEqual(backlog.fortsetzung_an(db, self.eintrag(story), kern.modell()), "", "aus: wie vor S-459")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT an FROM fortsetzungen WHERE story = ?", (story,)).fetchone()["an"], "a1-autor-2", "die Zeile bleibt")


class NachbesserungDrei(Basis):
    """Dritte Prüfung (Kriterienprüfung 05.12.), Befund 1/2: k1 (1) „Umsetzungsläufe durch den eingetragenen Fachreviewer = 0“ gilt auch über `fortsetzen --an`."""

    def runden(self, story, n, agent="a1-autor-1"):
        for _ in range(n):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))

    def test_s459_befund_an_nie_der_eingetragene_fachreviewer(self):
        """Beide Schalter an, bauend a1-autor-2, Fachreviewer a1-autor-1: `fortsetzen --an a1-autor-1` verweigert an_ungueltig (nichts geschrieben), auch für
        Gruender im eigenen Terminal; eine solche Fortsetzung aus dem Bestand vergibt der Takt nicht an den Fachreviewer, sondern an den Bauenden."""
        self.k9_ein(backlog.BESETZEN_SCHALTER)
        self.k9_ein(backlog.FORTSETZEN_SCHALTER)
        story = self.story_bereit()
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-2", fachreviewer="a1-autor-1"))
        self.runden(story, takt.MAX_RUNDEN, "a1-autor-2")
        for mensch in ("sparring", "gruender"):
            with self.subTest(mensch=mensch), self.als(None):
                daten = self.nein(backlog.fortsetzen_mensch(mensch, story, "weiter", an="a1-autor-1"), "an_ungueltig")["daten"]
                self.assertEqual(daten["erwartet"], "nicht der eingetragene Fachreviewer")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM fortsetzungen WHERE story = ?", (story,)).fetchone()[0], 0, "verweigert schreibt nichts")
        eintrag = self.eintrag(story)
        with kern.transaktion() as db:  # eine Fortsetzung auf den Fachreviewer, etwa aus dem Bestand vor der Nachbesserung
            db.execute("INSERT INTO fortsetzungen (id, story, runde, grenze, entscheidung, von, grund, halt, marken, zaehlt, ts, an) "
                       "VALUES ('FS-901', ?, ?, 5, NULL, 'mensch:gruender', 'g', '[]', '[]', 0, ?, 'a1-autor-1')", (story, eintrag["runde"], kern.jetzt_iso()))
        with kern.lesen() as db:
            self.assertEqual(backlog.fortsetzung_an(db, eintrag, kern.modell()), "", "der Takt vergibt die Runde nicht an den Fachreviewer")
            self.assertEqual(takt._umsetzer(db, eintrag, set(), kern.modell()), "a1-autor-2", "sondern an den Bauenden")
        self.assertNotIn("a1-autor-1", [agent for agent, _ in self.umsetzung(takt.einmal())], "0 Umsetzungsläufe durch den Fachreviewer")
        with self.als(None):  # ohne eingeschaltetes story_besetzen wirkt der Eintrag nicht, a1-autor-1 ist dann ein zulässiger Zielagent
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.BESETZEN_SCHALTER, "zurück"))
        with kern.lesen() as db:
            self.assertEqual(backlog.fortsetzung_an(db, self.eintrag(story), kern.modell()), "a1-autor-1")


# --- S-462 (Z-38 A-k9; G-14, H-48, k9-fachreviewer, k9-Fachreview-Wecken) ---------------------------------------------------------------------------------
# Das Verb und die Rollenprüfung bringt S-459 (test_backlog.Besetzen); S-462 prüft den Fachreviewer darin und weckt ihn über `fachreview.pruefer`.
REGEL = {"id": "security", "produkt": PRODUKT, "faehigkeit": "security_review", "pfade": ["src/sicher/*"], "quelle": "Testregel S-462"}
PFLICHTPFAD = "src/sicher/a.py"


class FachBasis(PrueflaufTest):
    """Team A1 mit einem dritten T-UT a1-autor-3. security_review haben a1-autor-2 und a1-autor-3, a1-autor-1 nicht. Die bisherige Wahl ohne Eintrag
    nimmt das erste fähige Mitglied, also a1-autor-2; eingetragen wird a1-autor-3. Den Schalter von S-459 schaltet nur die Fixture ein (`ein`)."""

    def setUp(self):
        super().setUp()
        self.modell()

    def modell(self, faehig=("a1-autor-2", "a1-autor-3")):
        m = kleines_modell()
        m["platforms"]["fachreviews"] = [dict(REGEL)]
        vorlage = next(a for a in m["agents"] if a["id"] == "a1-autor-2")
        m["agents"].append({**copy.deepcopy(vorlage), "id": "a1-autor-3"})
        next(t for t in m["teams"] if t["id"] == "A1")["umsetzung"].append("a1-autor-3")
        for agent in m["agents"]:
            if agent["id"] in faehig:
                agent["faehigkeiten"] = ["security_review"]
        schreibe_json(kern.modell_pfad(), m)
        (kern.agenten_ordner() / "a1-autor-3.md").write_text("---\nname: x\n---\n", encoding="utf-8")

    def ein(self):
        """Nur in der Fixture: der Gründer im eigenen Terminal (S-459, Nachbesserung Befund 3)."""
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.BESETZEN_SCHALTER, "Probe in der Fixture"))

    def felder(self, story):
        with kern.lesen() as db:
            z = db.execute("SELECT bauend, fachreviewer FROM eintraege WHERE id = ?", (story,)).fetchone()
        return z["bauend"], z["fachreviewer"]

    def story_mit_bedarf(self):
        """Eine Story, deren `aendert` die Pfadregel trifft: Der Bedarf (S-463) verlangt einen Fachreviewer mit security_review."""
        story = self.story_bereit()
        self.setze(story, aendert=PFLICHTPFAD)
        return story

    def besetzt(self, story):
        """Die Ketteneinträge der wirksamen Besetzungen dieser Story. Jede Weigerung steht unter derselben Art mit `ergebnis` REFUSED und nur `grund` in den
        Daten in der Kette (`kern._ausfuehren`); sie ist keine Besetzung und zählt hier nicht."""
        return [e["daten"] for e in self.kette()
                if e["art"] == "backlog.story_besetzen" and e.get("ergebnis") == "DECIDED" and e["daten"].get("id") == story]


class StoryBesetzen(FachBasis):
    """k9-fachreviewer: Besetzen und Wechsel nur durch den T-PO, mit Ketteneintrag; der Fachreviewer hat die nötige Fähigkeit und ist nicht `bauend`."""

    ANDERE = ("einheit-a-po", "a1-autor-1", "a1-autor-3", "a1-teamcoach", "qs-pruefer-1", "stabs-agent", "unternehmensarchitekt", "q1-po")

    def test_fachreviewer_nur_durch_tpo(self):
        self.ein()
        story = self.story_mit_bedarf()
        for agent in self.ANDERE:
            with self.als(agent):
                self.nein(backlog.story_besetzen(story, bauend="a1-autor-1", fachreviewer="a1-autor-2"), "nur_po_des_teams")
        self.assertEqual((self.felder(story), self.besetzt(story)), (("", ""), []), "verweigert schreibt weder Feld noch Besetzung in die Kette")
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-1", fachreviewer="a1-autor-2"))
        for agent in ("unternehmensarchitekt", "a1-autor-1", "einheit-a-po"):  # Wechsel: ebenso nur der T-PO, auch nicht der Architekt
            with self.als(agent):
                self.nein(backlog.story_besetzen(story, fachreviewer="a1-autor-3"), "nur_po_des_teams")
        with self.als("a1-po"):
            # Auch der T-PO wechselt nicht so, dass Bauender und Fachreviewer gleich wären (G-14, H-48).
            self.nein(backlog.story_besetzen(story, bauend="a1-autor-2"), "fachreviewer_gleich_bauend")
            self.ok(backlog.story_besetzen(story, fachreviewer="a1-autor-3"))
        self.assertEqual(self.felder(story), ("a1-autor-1", "a1-autor-3"))
        self.assertEqual(self.besetzt(story), [{"id": story, "bauend": "a1-autor-1", "fachreviewer": "a1-autor-2"},
                                               {"id": story, "bauend": "a1-autor-1", "fachreviewer": "a1-autor-3"}], "Besetzen und Wechsel je mit Ketteneintrag")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_fachreviewer_ohne_faehigkeit_oder_gleich_bauend_verweigert(self):
        self.ein()
        story = self.story_mit_bedarf()
        with self.als("a1-po"):
            daten = self.nein(backlog.story_besetzen(story, bauend="a1-autor-2", fachreviewer="a1-autor-1"), "fachreviewer_ohne_faehigkeit")["daten"]
            self.assertEqual(daten["faehigkeiten"], ["security_review"])
            self.nein(backlog.story_besetzen(story, bauend="a1-autor-2", fachreviewer="a1-autor-2"), "fachreviewer_gleich_bauend")
        self.assertEqual((self.felder(story), self.besetzt(story)), (("", ""), []))
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-2", fachreviewer="a1-autor-3"))
            self.nein(backlog.story_besetzen(story, fachreviewer="a1-autor-1"), "fachreviewer_ohne_faehigkeit")  # Wechsel zu einem ohne Fähigkeit
            self.nein(backlog.story_besetzen(story, fachreviewer="a1-autor-2"), "fachreviewer_gleich_bauend")  # Wechsel auf den Bauenden
            self.nein(backlog.story_besetzen(story, bauend="a1-autor-3"), "fachreviewer_gleich_bauend")  # Wechsel des Bauenden auf den Fachreviewer
        self.assertEqual(self.felder(story), ("a1-autor-2", "a1-autor-3"), "jede Weigerung lässt die Felder, wie sie waren")
        ohne_bedarf = self.story_bereit()  # `aendert` ist „keine“: keine Fähigkeit nötig, getrennt bleiben beide trotzdem
        with self.als("a1-po"):
            self.nein(backlog.story_besetzen(ohne_bedarf, bauend="a1-autor-1", fachreviewer="a1-autor-1"), "fachreviewer_gleich_bauend")
            self.ok(backlog.story_besetzen(ohne_bedarf, bauend="a1-autor-2", fachreviewer="a1-autor-1"))
        self.assertEqual(self.felder(ohne_bedarf), ("a1-autor-2", "a1-autor-1"))


class FachreviewWecken(FachBasis):
    """k9-Fachreview-Wecken: Der Takt weckt den eingetragenen Fachreviewer spätestens im 2. Durchgang nach „Fachreview offen“, nur zur Fachreview."""

    def setUp(self):
        super().setUp()
        self.produkt()

    def test_fachreviewer_spaetestens_im_zweiten_durchgang(self):
        self.ein()
        story = self.story_mit_bedarf()
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-1", fachreviewer="a1-autor-3"))
        self.berichten(story, {PFLICHTPFAD: "A = 1\n"})  # in_arbeit mit fertigem Bericht, ohne Prüflauf: Fachreview offen
        gestartet = []
        for _ in range(2):
            gestartet += [(g["art"], g["agent"], g["gegenstand"]) for g in self.ok(takt.einmal())["gestartet"]]
            if ("fachreview", "a1-autor-3", story) in gestartet:
                break
        self.assertIn(("fachreview", "a1-autor-3", story), gestartet, "spätestens im 2. takt.durchgang")
        self.assertEqual({art for art, agent, _ in gestartet if agent == "a1-autor-3"}, {"fachreview"}, "nur zur Fachreview")
        self.assertNotIn("a1-autor-2", [agent for art, agent, _ in gestartet if art == "fachreview"], "nicht die bisherige Wahl")

    def test_s462_wecken_nur_wer_abgeben_darf(self):
        """B3/B4: Der Eingetragene wird nur geweckt, wenn `fachreview_abgeben` ihn ließe; sonst die bisherige Wahl, ohne sie `kein_fachreviewer`."""
        self.ein()
        story = self.story_mit_bedarf()
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-1", fachreviewer="a1-autor-3"))
        self.berichten(story, {PFLICHTPFAD: "A = 1\n"})
        self.assertIn(("fachreview", "a1-autor-3", story), self.arbeit())
        self.modell(faehig=("a1-autor-2",))  # der Eingetragene hat die Fähigkeit der offenen Regel nicht mehr
        arbeit = self.arbeit()
        self.assertIn(("fachreview", "a1-autor-2", story), arbeit)
        self.assertNotIn(("fachreview", "a1-autor-3", story), arbeit)
        self.modell(faehig=())
        uebersprungen = takt.faellige_arbeit()[1]
        self.assertIn({"gegenstand": story, "grund": "kein_fachreviewer", "team": "A1", "review": "security", "runde": 1}, uebersprungen)

    def test_s1415_wer_gezogen_hat_wird_nicht_geweckt_auch_nicht_eingetragen(self):
        """S-1415 (k1 a, b): a1-autor-3 hat gezogen und ohne Bericht zurückgegeben, ist danach als Fachreviewer eingetragen. Der Takt weckt ihn nie."""
        self.ein()
        story = self.story_mit_bedarf()
        with self.als("a1-autor-3"):
            self.ok(backlog.ziehen(story))
            self.ok(backlog.zurueckgeben(story, "abgegeben", ursache="bau"))
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-1", fachreviewer="a1-autor-3"))
        self.berichten(story, {PFLICHTPFAD: "A = 1\n"})
        arbeit = self.arbeit()
        self.assertIn(("fachreview", "a1-autor-2", story), arbeit, "die bisherige Wahl")
        self.assertNotIn(("fachreview", "a1-autor-3", story), arbeit)
        with self.als("a1-autor-3"):
            self.nein(fachreview.fachreview_abgeben(story, "security", "ok"), "ersteller_prueft_nicht")
        self.modell(faehig=("a1-autor-3",))
        uebersprungen = takt.faellige_arbeit()[1]
        self.assertEqual([u["grund"] for u in uebersprungen if u["gegenstand"] == story], ["kein_fachreviewer"])

    def test_s462_aus_bleibt_aus(self):
        """B6: Ausgeliefert ist der Schalter von S-459 aus. `story_besetzen` verweigert jeder Rolle, das Feld bleibt leer, der Takt wählt wie bisher; kein
        Agentenweg setzt den Schalter. Erst eingeschaltet in der Fixture weckt der Takt den Eingetragenen."""
        story = self.story_mit_bedarf()
        for agent in ("a1-po", "unternehmensarchitekt", "stabs-agent", "einheit-a-po"):
            with self.als(agent):
                self.nein(backlog.story_besetzen(story, bauend="a1-autor-1", fachreviewer="a1-autor-3"), "story_besetzen_aus")
        self.assertNotIn(backlog.BESETZEN_SCHALTER, kern.konfiguration(), "kein Aufruf eines Agenten setzt den Schalter")
        self.assertFalse(backlog.schalter_an(backlog.BESETZEN_SCHALTER))
        self.assertEqual((self.felder(story), self.besetzt(story)), (("", ""), []))
        self.berichten(story, {PFLICHTPFAD: "A = 1\n"})
        arbeit = self.arbeit()
        self.assertIn(("fachreview", "a1-autor-2", story), arbeit, "aus: die bisherige Wahl über fachreview.pruefer")
        self.assertNotIn(("fachreview", "a1-autor-3", story), arbeit)
        self.ein()  # nur in der Fixture
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, fachreviewer="a1-autor-3"))
        self.assertIn(("fachreview", "a1-autor-3", story), self.arbeit())


class NachbesserungZweiFach(FachBasis):
    """S-459, zweite Prüfung, Befund 2: Auch die Wahl des Fachreviewers (`fachreview.pruefer`) liest den Eintrag nur bei eingeschaltetem story_besetzen."""

    def setUp(self):
        super().setUp()
        self.produkt()

    def test_s459_befund_fachreviewer_nach_dem_ausschalten_nicht_mehr_gewaehlt(self):
        self.ein()
        story = self.story_mit_bedarf()
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-1", fachreviewer="a1-autor-3"))
        self.berichten(story, {PFLICHTPFAD: "A = 1\n"})
        self.assertIn(("fachreview", "a1-autor-3", story), self.arbeit())
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.BESETZEN_SCHALTER, "zurück"))
        arbeit = self.arbeit()
        self.assertIn(("fachreview", "a1-autor-2", story), arbeit, "aus: die bisherige Wahl")
        self.assertNotIn(("fachreview", "a1-autor-3", story), arbeit)
        self.assertEqual(self.felder(story), ("a1-autor-1", "a1-autor-3"), "die Spalten bleiben")


class S462Nachbesserung(FachBasis):
    """Nachbesserung zu S-462: je Befund ein Test, der am Stand vor der Nachbesserung rot ist."""

    def test_s462_befund_1_gespeicherter_fachreviewer_ohne_faehigkeit_beim_wechsel_von_bauend(self):
        """Befund 1: Ein ohne Bedarf eingetragener Fachreviewer ohne Fähigkeit bleibt nicht stehen, wenn später nur `bauend` wechselt und `aendert` die
        Pfadregel trifft: fachreviewer_ohne_faehigkeit, Felder und Kette unverändert."""
        self.ein()
        story = self.story_bereit()
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-2", fachreviewer="a1-autor-1"))
        self.setze(story, aendert=PFLICHTPFAD)
        with self.als("a1-po"):
            daten = self.nein(backlog.story_besetzen(story, bauend="a1-autor-3"), "fachreviewer_ohne_faehigkeit")["daten"]
        self.assertEqual((daten["fachreviewer"], daten["faehigkeiten"]), ("a1-autor-1", ["security_review"]))
        self.assertEqual(self.felder(story), ("a1-autor-2", "a1-autor-1"), "die Weigerung lässt die Felder, wie sie waren")
        self.assertEqual(self.besetzt(story), [{"id": story, "bauend": "a1-autor-2", "fachreviewer": "a1-autor-1"}], "keine zweite Besetzung in der Kette")
        with self.als("a1-po"):  # mit einem fähigen Fachreviewer gelingt derselbe Wechsel
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-3", fachreviewer="a1-autor-2"))
        self.assertEqual(self.felder(story), ("a1-autor-3", "a1-autor-2"))


class S462NachbesserungWecken(FachBasis):
    """Nachbesserung zu S-462, Befund 2 (mit dem Produkt wie in FachreviewWecken)."""

    def setUp(self):
        super().setUp()
        self.produkt()

    def test_s462_befund_2_ausgeschaltet_wirkt_der_eintrag_nicht_mehr(self):
        """Befund 2: Schaltet der Gründer `story_besetzen` wieder aus, weckt der Takt wie ohne Eintrag die bisherige Wahl (a1-autor-2), nicht den
        Eingetragenen (a1-autor-3); das Feld bleibt stehen."""
        self.ein()
        story = self.story_mit_bedarf()
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, bauend="a1-autor-1", fachreviewer="a1-autor-3"))
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.BESETZEN_SCHALTER, "zurück"))
        self.assertFalse(backlog.schalter_an(backlog.BESETZEN_SCHALTER))
        self.berichten(story, {PFLICHTPFAD: "A = 1\n"})
        arbeit = self.arbeit()
        self.assertIn(("fachreview", "a1-autor-2", story), arbeit, "aus: die bisherige Wahl")
        self.assertNotIn(("fachreview", "a1-autor-3", story), arbeit)
        self.assertEqual(self.felder(story), ("a1-autor-1", "a1-autor-3"))
        self.ein()  # wieder an: der Eintrag wirkt wieder
        self.assertIn(("fachreview", "a1-autor-3", story), self.arbeit())


if __name__ == "__main__":
    import unittest
    unittest.main()
    import unittest
    unittest.main()
