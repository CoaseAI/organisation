"""S-653 (Messzeit senken, Teil c): aus `test_takt.py` unverändert hierher verschoben, damit keine Testdatei die Dauer der Suite bestimmt:
Verben, Fortsetzen und Verwerfen. Basisklasse und Hilfen bleiben in `test_takt.py`.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie `test_takt.py`.
"""
import contextlib
import io
import json
from datetime import timedelta
from unittest import mock

from test_launcher import LauferTest
from test_takt import TEXTE

from nachweis import entscheidung_buchen

from test_backlog import fortsetzungen_verbrauchen  # noqa: E402
import backlog
import dashboard
import falsches_claude
import freigabe
import hr
import kern
import launcher
import prueflauf
import rahmen
import takt


class Verben(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()
        rahmen.festlegen("mensch:gruender")

    def verb_status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM verben WHERE id = ?", (kennung,)).fetchone()[0]

    def test_retry_wiederholt_den_letzten_lauf_und_schliesst(self):
        story = self.story_bereit()
        self.ok(launcher.lauf("a1-autor-1", "Erster Auftrag", story=story))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
        verb = self.ok(rahmen.verb("retry", story, "nochmal", kette="K-1"))["id"]
        daten = self.ok(takt.einmal())
        self.assertIn("retry", [g["art"] for g in daten["gestartet"]])
        self.assertTrue(any("Erster Auftrag" in a["argv"][1] for a in self.claude.aufrufe()[1:]))
        self.assertEqual(self.verb_status(verb), "geschlossen")
        self.assertIsNotNone(self.letzter("takt.verb_geschlossen"))
        self.assertNotIn("retry", [g["art"] for g in self.ok(takt.einmal())["gestartet"]])

    def test_retry_nicht_fuer_architekt(self):
        """Eintrag 052: War der letzte Lauf zum Gegenstand einer des Architekten, wiederholt der Takt ihn nicht (das Verb verweigert es schon vorher)."""
        verb = self.ok(rahmen.verb("retry", "S-9", "nochmal", kette="K-1"))["id"]
        with kern.transaktion() as db:
            db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, kosten_usd, is_error, permission_denials) "
                       "VALUES (?, 'unternehmensarchitekt', 'I-1', 'claude-opus-5-6', '0.3.0', ?, '', '', 'steuerung', 'architekt', '', 't', 't', 0, 0, 0, 0, '[]')", ("L-9", "S-9"))
        self.assertNotIn("retry", [a["art"] for a in takt.faellige_arbeit()[0]])
        self.assertEqual(self.verb_status(verb), "offen")

    def test_retry_ohne_lauf_wird_mit_vermerk_geschlossen(self):
        verb = self.ok(rahmen.verb("retry", "G-1", "nochmal", kette="K-1"))["id"]
        self.ok(takt.einmal())
        self.assertEqual(self.verb_status(verb), "geschlossen")
        self.assertEqual(self.letzter("takt.verb_geschlossen")["daten"]["fehler"], "kein_lauf")

    def test_retry_schliesst_nur_bei_erfolg(self):
        """Block 5 (ablauf-23, Teil): Ein gescheiterter Lauf schließt das retry nicht, der nächste erfolgreiche schon."""
        story = self.story_bereit()
        self.ok(launcher.lauf("a1-autor-1", "Erster Auftrag", story=story))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
        verb = self.ok(rahmen.verb("retry", story, "nochmal", kette="K-1"))["id"]
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, is_error=True, subtype="error_max_turns", result=""), exit=1)
        self.assertIn("retry", [g["art"] for g in self.ok(takt.einmal())["gestartet"]])
        self.assertEqual(self.verb_status(verb), "offen")
        self.claude.verhalten(json=falsches_claude.ERFOLG)
        self.assertIn("retry", [g["art"] for g in self.ok(takt.einmal())["gestartet"]])
        self.assertEqual(self.verb_status(verb), "geschlossen")

    def test_reroute_wird_nachricht_an_po_des_ziels(self):
        ziel = self.ziel_bereit()
        verb = self.ok(rahmen.verb("reroute", "S-7", "passt nicht", an="Q1", ziel_id=ziel))["id"]
        self.budget(einheit="Q")
        self.ok(takt.einmal())
        self.assertEqual(self.verb_status(verb), "geschlossen")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT an, code FROM nachrichten WHERE vorgang = ?", (verb,)).fetchone()[0], "q1-po")  # S-593: S-7 gibt es nicht

    def test_reroute_und_defer_schreiben_keinen_freitext_als_vorgang(self):
        """S-593 (H-43): Der Gegenstand ist nur dann der Vorgang, wenn es ihn als Kennung gibt."""
        ziel = self.ziel_bereit()
        text = "Frage zur Story, neu formuliert"
        umleitung = self.ok(rahmen.verb("reroute", text, "passt nicht", an="Q1", ziel_id=ziel))["id"]
        warten = self.defer_im_bestand(text, {"bedingung": "wenn der Kunde antwortet"})
        self.budget(einheit="Q")
        self.ok(takt.einmal())
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM nachrichten WHERE vorgang = ?", (text,)).fetchone())
            self.assertEqual({z["vorgang"] for z in db.execute("SELECT vorgang FROM nachrichten WHERE von = 'takt' AND vorgang LIKE 'V-%'")}, {umleitung, warten})

    def test_defer_haelt_gegenstand_zurueck_bis_zum_zeitpunkt(self):
        story = self.story_bereit()
        spaeter = kern.jetzt() + timedelta(days=2)
        verb = self.ok(rahmen.verb("defer", story, "warten", kette="K-1", bedingung=spaeter.isoformat()))["id"]
        daten = self.ok(takt.einmal())
        self.assertEqual(daten["gestartet"], [])
        self.assertIn({"gegenstand": story, "grund": "zurueckgestellt"}, daten["uebersprungen"])
        self.assertEqual(self.verb_status(verb), "offen")
        with mock.patch.object(kern, "jetzt", return_value=spaeter + timedelta(minutes=1)):
            daten = self.ok(takt.einmal())
        self.assertEqual(self.verb_status(verb), "geschlossen")
        self.assertEqual([g["gegenstand"] for g in daten["gestartet"]], [story])

    # --- Eintrag 046: Das Warten endet am Fakt. ---

    def defer_im_bestand(self, story, daten):
        """Ein defer, wie es vor Eintrag 046 entstehen konnte: direkt in der Tabelle, denn `verb` nimmt es nicht mehr an."""
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "V")
            db.execute("INSERT INTO verben VALUES (?, 'defer', ?, 'K-1', '', 'A', 'warten', ?, 'stabs-agent', '1', 'offen', ?)",
                       (kennung, story, json.dumps(daten, ensure_ascii=False), kern.jetzt_iso()))
        return kennung

    def meldungen(self, story):
        """Nachrichten des Takts an den Stab zur Story. Die Entscheidung über eine Freigabe meldet freigabe.py dem Antragsteller eigens, zum Vorgang A-n."""
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM nachrichten WHERE von = 'takt' AND an = 'stabs-agent' AND vorgang = ? ORDER BY id", (story,))]

    def defer_auf_freigabe(self, story, frist=""):
        kennung = self.ok(freigabe.freigabe_anfragen("aktion", **TEXTE))["id"]
        verb = self.ok(rahmen.verb("defer", story, "warten auf Gruender", kette="K-1", bedingung=f"freigabe:{kennung}", frist=frist))["id"]
        return kennung, verb

    def test_defer_ohne_frist_aus_dem_bestand_schliesst_und_meldet(self):
        """Übergang: Text ohne Frist hielt die Story ohne Ende fest (z8-14). Der Takt schließt es beim ersten Durchgang und meldet es dem Stab."""
        story = self.story_bereit()
        verb = self.defer_im_bestand(story, {"bedingung": "wenn der Kunde antwortet"})
        daten = self.ok(takt.einmal())
        self.assertEqual(self.verb_status(verb), "geschlossen")
        nachweis = self.letzter("takt.verb_geschlossen")["daten"]
        self.assertEqual((nachweis["id"], nachweis["anlass"]), (verb, "bedingung_ohne_frist"))
        meldungen = self.meldungen(story)
        self.assertEqual(len(meldungen), 1)
        self.assertEqual((meldungen[0]["code"], meldungen[0]["decke"]), ("auftrag_an", "auto"))
        self.assertIn("„wenn der Kunde antwortet“", meldungen[0]["inhalt"])
        self.assertIn("Stab:", meldungen[0]["inhalt"])
        self.assertEqual(nachweis["nachricht"], meldungen[0]["id"])
        self.assertIn(story, [g["gegenstand"] for g in daten["gestartet"]])
        self.ok(takt.einmal())
        self.assertEqual(len(self.meldungen(story)), 1, "Ein geschlossenes defer meldet nicht noch einmal")

    def test_defer_zeitpunkt_erreicht_schliesst_ohne_meldung(self):
        """Ein reiner Zeitpunkt gilt wie bisher, auch einer in der Vergangenheit. Der Takt führt die Story selbst weiter, der Stab muss nichts tun."""
        story = self.story_bereit()
        gestern = (kern.jetzt() - timedelta(days=1)).isoformat()
        verb = self.ok(rahmen.verb("defer", story, "warten", kette="K-1", bedingung=gestern))["id"]
        daten = self.ok(takt.einmal())
        self.assertEqual(self.verb_status(verb), "geschlossen")
        self.assertEqual(self.letzter("takt.verb_geschlossen")["daten"], {"id": verb, "verb": "defer", "geweckt": True})
        self.assertEqual(self.meldungen(story), [])
        self.assertIn(story, [g["gegenstand"] for g in daten["gestartet"]])

    def test_defer_freigabe_offen_haelt_fest(self):
        story = self.story_bereit()
        _, verb = self.defer_auf_freigabe(story)
        for _ in range(2):
            daten = self.ok(takt.einmal())
            self.assertIn({"gegenstand": story, "grund": "zurueckgestellt"}, daten["uebersprungen"])
            self.assertNotIn(story, [g["gegenstand"] for g in daten["gestartet"]])
        self.assertEqual(self.verb_status(verb), "offen")
        self.assertEqual(self.meldungen(story), [])

    def test_defer_freigabe_erteilt_schliesst_und_story_laeuft(self):
        """Der Vorfall aus Z-8: Die Entscheidung über die Freigabe ist der Fakt. Kein Lauf von Hand, keine Nachricht des Takts an den Stab."""
        story = self.story_bereit()
        kennung, verb = self.defer_auf_freigabe(story)
        self.ok(takt.einmal())
        with self.als(None):
            self.ok(freigabe.erteilen(kennung, "gruender"))
        daten = self.ok(takt.einmal())
        self.assertEqual(self.verb_status(verb), "geschlossen")
        nachweis = self.letzter("takt.verb_geschlossen")["daten"]
        self.assertEqual({k: nachweis.get(k) for k in ("anlass", "freigabe", "entscheidung", "mensch", "nachricht")},
                         {"anlass": "freigabe", "freigabe": kennung, "entscheidung": "erteilt", "mensch": "gruender", "nachricht": None})
        self.assertIn(story, [g["gegenstand"] for g in daten["gestartet"]])
        self.assertEqual(self.meldungen(story), [])

    def test_defer_freigabe_abgelehnt_schliesst_und_meldet_dem_stab(self):
        story = self.story_bereit()
        kennung, verb = self.defer_auf_freigabe(story)
        with self.als(None):
            self.ok(freigabe.ablehnen(kennung, "gruender", "nein"))
        daten = self.ok(takt.einmal())
        self.assertEqual(self.verb_status(verb), "geschlossen")
        meldungen = self.meldungen(story)
        self.assertEqual(len(meldungen), 1)
        self.assertEqual(meldungen[0]["code"], "auftrag_an")
        self.assertIn(f"Freigabe {kennung} wurde abgelehnt (gruender)", meldungen[0]["inhalt"])
        self.assertIn("Stab:", meldungen[0]["inhalt"])
        nachweis = self.letzter("takt.verb_geschlossen")["daten"]
        self.assertEqual((nachweis["anlass"], nachweis["entscheidung"], nachweis["nachricht"]), ("freigabe", "abgelehnt", meldungen[0]["id"]))
        self.assertIn(story, [g["gegenstand"] for g in daten["gestartet"]])
        self.ok(takt.einmal())
        self.assertEqual(len(self.meldungen(story)), 1, "Ein zweiter Takt schickt keine zweite Nachricht")

    def test_defer_text_schliesst_an_der_frist_und_meldet_dem_stab(self):
        story = self.story_bereit()
        frist = kern.jetzt() + timedelta(days=2)
        verb = self.ok(rahmen.verb("defer", story, "warten", kette="K-1", bedingung="wenn der Kunde antwortet", frist=frist.isoformat()))["id"]
        daten = self.ok(takt.einmal())
        self.assertIn({"gegenstand": story, "grund": "zurueckgestellt"}, daten["uebersprungen"])
        self.assertEqual(self.verb_status(verb), "offen")
        self.assertEqual(self.meldungen(story), [])
        with mock.patch.object(kern, "jetzt", return_value=frist + timedelta(minutes=1)):
            daten = self.ok(takt.einmal())
        self.assertEqual(self.verb_status(verb), "geschlossen")
        nachweis = self.letzter("takt.verb_geschlossen")["daten"]
        self.assertEqual((nachweis["anlass"], nachweis["frist"]), ("frist", frist.isoformat()))
        meldungen = self.meldungen(story)
        self.assertEqual(len(meldungen), 1)
        self.assertIn("Ob sie eingetreten ist, prüft der Takt nicht.", meldungen[0]["inhalt"])
        self.assertEqual(nachweis["nachricht"], meldungen[0]["id"])
        self.assertIn(story, [g["gegenstand"] for g in daten["gestartet"]])

    def test_defer_freigabe_mit_frist_schliesst_an_der_frist(self):
        story = self.story_bereit()
        frist = kern.jetzt() + timedelta(days=2)
        kennung, verb = self.defer_auf_freigabe(story, frist=frist.isoformat())
        self.ok(takt.einmal())
        self.assertEqual(self.verb_status(verb), "offen")
        with mock.patch.object(kern, "jetzt", return_value=frist + timedelta(minutes=1)):
            self.ok(takt.einmal())
        self.assertEqual(self.verb_status(verb), "geschlossen")
        self.assertEqual(self.letzter("takt.verb_geschlossen")["daten"]["anlass"], "frist")
        self.assertEqual(len(self.meldungen(story)), 1)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM freigaben WHERE id = ?", (kennung,)).fetchone()[0], "offen", "Die Freigabe selbst bleibt offen")

    def test_defer_freigabe_fehlt_im_bestand(self):
        story = self.story_bereit()
        verb = self.defer_im_bestand(story, {"bedingung": "freigabe:A-99"})
        daten = self.ok(takt.einmal())
        self.assertEqual(self.verb_status(verb), "geschlossen")
        nachweis = self.letzter("takt.verb_geschlossen")["daten"]
        self.assertEqual((nachweis["fehler"], nachweis["freigabe"]), ("freigabe_unbekannt", "A-99"))
        meldungen = self.meldungen(story)
        self.assertEqual(len(meldungen), 1)
        self.assertIn("„A-99“", meldungen[0]["inhalt"])
        self.assertEqual(nachweis["nachricht"], meldungen[0]["id"])
        self.assertIn(story, [g["gegenstand"] for g in daten["gestartet"]])


class Fortsetzen(LauferTest):
    """Eintrag 046 (z8-11 mit z8-10): Halt A (Rundengrenze), B (ohne Wirkung) und C (alle fähigen T-UT gaben zurück), der T-PO setzt fort, danach Gruender."""

    def setUp(self):
        super().setUp()
        self.budget()

    def runden(self, story, n, agent="a1-autor-1"):
        """n Rückgaben von Hand. `ziehen` prüft keine Rückgabe-Marke, nur die Rundengrenze."""
        for _ in range(n):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))

    def entscheidung(self, story, agent="a1-po", titel=None):
        with self.als(agent):
            return self.ok(entscheidung_buchen("team", titel or f"{story} fortsetzen", ["fortsetzen", "anders schneiden"], "fortsetzen", "Begründung", "eine Runde", "2026-12-31", ["lesen"], story))["id"]

    def fortsetzen(self, story, titel=None):
        kennung = self.entscheidung(story, titel=titel)
        with self.als("a1-po"):
            return self.ok(backlog.fortsetzen(story, kennung))

    def gruender_fortsetzen(self, story):
        """VZ-7: Halt A, Deckel und ohne Wirkung setzt nur Gruender oder das Sparring fort."""
        with self.als(None):
            return self.ok(backlog.fortsetzen_mensch("gruender", story, "weiter"))

    def umsetzung(self, antwort):
        return [(g["agent"], g["gegenstand"]) for g in self.ok(antwort)["gestartet"] if g["art"] == "umsetzung"]

    def meldungen(self, an, story):
        with kern.lesen() as db:
            return [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE von = 'takt' AND an = ? AND vorgang = ? ORDER BY rowid", (an, story))]

    def marke(self, schluessel):
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone()
        return dict(zeile) if zeile else None

    def setze(self, story, **werte):
        with kern.transaktion() as db:
            db.execute(f"UPDATE eintraege SET {', '.join(f'{k} = ?' for k in werte)} WHERE id = ?", (*werte.values(), story))

    def eintrag(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()

    def auftraege(self, agent):
        return [a["argv"][1] for a in self.claude.aufrufe() if "--agent" in a["argv"] and a["argv"][a["argv"].index("--agent") + 1] == agent]

    def shell_ut(self):
        """Ein T-UT mit Shell in A1, über den echten Weg eingestellt. Er bekommt Stories zuerst (Eintrag 040, M1)."""
        self.budget(50, topf="weiterentwicklung")
        with self.als_sitzung("unternehmensarchitekt"):  # B3: Im Lauf stellt der Architekt nur in Teams seines Auftrags ein
            self.ok(hr.agent_anlegen("a1-code-1", "A", "Du setzt Code um.", {"rolle": "Entwicklung", "verortung": "A/A1/K4"}, "umsetzung_code", "Code umsetzen.", team="A1"))
        return "a1-code-1"

    def test_rundengrenze_haelt_an_und_fortsetzen_gibt_genau_eine_runde(self):
        story = self.story_bereit()
        self.runden(story, takt.MAX_RUNDEN)
        fortsetzungen_verbrauchen(story)
        with self.als("a1-autor-2"):
            self.nein(backlog.ziehen(story), "angehalten")
        self.assertEqual(self.umsetzung(takt.einmal()), [])
        texte = self.meldungen("a1-po", story)  # VZ-7: aufgebraucht, der T-PO setzt nicht mehr fort; S-459 (E3): die Meldung geht nicht mehr an Gruender, sondern als Eskalation an T-PO
        self.assertEqual(len(texte), 1)
        for teil in ("5 gezählte Runden", "Grenze 4", "setzt nicht mehr fort", f"./firma story fortsetzen {story}"):
            self.assertIn(teil, texte[0])
        self.assertNotIn("`entscheidung_buchen`", texte[0])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = 'gruender' AND vorgang = ?", (story,)).fetchone()[0], 0)
            self.assertEqual([tuple(z) for z in db.execute("SELECT an, code FROM nachrichten WHERE von = 'plattform' AND vorgang = ?", (story,))],
                             [("a1-po", "escalation.raise")])
        self.assertIn(f"umsetzung::{story}", takt.ohne_wirkung())
        kennung = self.entscheidung(story)
        with self.als("a1-po"):
            self.nein(backlog.fortsetzen(story, kennung), "grenze_fortsetzen")
        daten = self.gruender_fortsetzen(story)
        self.assertEqual((daten["grenze"], daten["halt"], daten["zaehlt"]), (5, ["runden", "ohne_wirkung"], False), "Der Takt hat den Halt gemeldet, also trägt die Marke den Zustand")
        self.assertIsNone(self.marke(f"umsetzung::{story}"))
        self.assertNotIn(f"umsetzung::{story}", takt.ohne_wirkung())
        nachweis = self.letzter("backlog.fortsetzen_mensch")
        self.assertEqual((nachweis["agent"], nachweis["daten"]["grenze_alt"], nachweis["daten"]["grenze"]), ("mensch:gruender", 4, 5))
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-2", story)], "a1-autor-1 hat zurückgegeben, seine Marke bleibt")
        self.runden(story, 1, "a1-autor-2")
        self.assertEqual(self.umsetzung(takt.einmal()), [], "genau eine weitere Runde")
        texte = self.meldungen("a1-po", story)
        self.assertEqual(len(texte), 2)
        self.assertIn("6 gezählte Runden", texte[1])
        marke = self.marke(f"umsetzung::{story}")
        self.assertEqual(marke["gemeldet"], 1)
        # 0.13.0, Block 1: `_melden` schreibt den Zustand des gemeldeten Falls, nicht mehr den der Vergabe aus `_zaehlen`; so meldet ein neuer Zustand neu.
        self.assertEqual(marke["zustand"], backlog.zustand(self.eintrag(story)), "Die Marke trägt den gemeldeten Zustand")
        daten = self.gruender_fortsetzen(story)
        self.assertEqual(daten["halt"], ["runden", "ohne_wirkung", "alle_gaben_zurueck"], "wie beim ersten Halt A: gemeldet mit aktuellem Zustand")
        self.assertIsNone(self.marke(f"umsetzung::{story}"), "fortsetzen löscht sie trotzdem")
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)])

    def test_ohne_fortsetzung_geht_der_halt_an_gruender_und_er_setzt_fort(self):
        """S-459 (E3, k9-Eskalation): Der Halt geht nicht mehr als Nachricht an Gruender, sondern als Eskalation an die erste Stufe der Staffel (T-PO); Gruender setzt
        weiter selbst fort."""
        story = self.story_bereit()
        self.runden(story, takt.MAX_RUNDEN)
        fortsetzungen_verbrauchen(story)
        self.assertEqual(self.umsetzung(takt.einmal()), [])
        self.assertEqual(self.meldungen("gruender", story), [])
        texte = self.meldungen("a1-po", story)
        self.assertEqual(len(texte), 1)
        self.assertEqual(backlog.FORTSETZEN_MAX, 2, "VZ-7: fester Wert, keine Option")
        self.assertIn(f"höchstens {backlog.FORTSETZEN_MAX}, VZ-7", texte[0])
        self.assertIn(f"./firma story fortsetzen {story} --grund", texte[0])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = 'gruender'").fetchone()[0], 0, "0 Nachrichten an den Gründer")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = 'a1-po' AND code = 'escalation.raise' AND vorgang = ?",
                                        (story,)).fetchone()[0], 1)
        kennung = self.entscheidung(story)
        with self.als("a1-po"):
            antwort = self.nein(backlog.fortsetzen(story, kennung), "grenze_fortsetzen")
        self.assertIn("./firma story fortsetzen", antwort["daten"]["ersatz"])
        with kern.transaktion() as db:  # a1-po hat seine Meldungen gelesen.
            db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE an = 'a1-po'")
        with self.als(None):
            daten = self.ok(backlog.fortsetzen_mensch("gruender", story, "Nimm den kleineren Schnitt"))
        self.assertEqual((daten["grenze"], daten["zaehlt"]), (5, False))
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM fortsetzungen WHERE id = ?", (daten["id"],)).fetchone()
            nachricht = db.execute("SELECT * FROM nachrichten WHERE id = ?", (daten["nachricht"],)).fetchone()
            self.assertEqual(backlog.fortsetzungen_rest(db, story), 0, "Gruender setzt den Zähler des T-PO nicht zurück")
        self.assertEqual((zeile["entscheidung"], zeile["zaehlt"], zeile["von"], zeile["grund"]), (None, 0, "mensch:gruender", "Nimm den kleineren Schnitt"))
        self.assertEqual((nachricht["an"], nachricht["von"], nachricht["decke"], nachricht["code"]), ("a1-po", "mensch:gruender", "ask", "info.system.notice"))
        self.assertEqual(self.letzter("backlog.fortsetzen_mensch")["agent"], "mensch:gruender")
        self.assertNotIn("Nimm den kleineren Schnitt", kern.nachweis_pfad().read_text(encoding="utf-8"), "Freitext bleibt aus der Kette")
        arbeit = takt.faellige_arbeit()[0]
        self.assertNotIn(("eingang", "a1-po"), [(a["art"], a["agent"]) for a in arbeit], "Decke ask weckt den T-PO nicht")
        self.assertIn(("umsetzung", story), [(a["art"], a["gegenstand"]) for a in arbeit])

    def test_halt_ohne_wirkung(self):
        """Halt B: Der T-UT wird MAX_VERSUCHE-mal geweckt und zieht nicht. Die Meldung erreicht schon bisher den T-PO; neu ist der Weg heraus."""
        story = self.story_bereit()
        fortsetzungen_verbrauchen(story)
        for _ in range(takt.MAX_VERSUCHE):
            self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)])
        self.assertEqual(self.umsetzung(takt.einmal()), [])
        texte = self.meldungen("a1-po", story)
        self.assertEqual(len(texte), 1)
        self.assertIn(f"{takt.MAX_VERSUCHE}-mal ohne Wirkung", texte[0])
        self.assertIn("setzt nicht mehr fort", texte[0])
        self.assertNotIn("gezählte Runden", texte[0])
        kennung = self.entscheidung(story)
        with self.als("a1-po"):
            self.nein(backlog.fortsetzen(story, kennung), "grenze_fortsetzen")
        daten = self.gruender_fortsetzen(story)
        self.assertEqual((daten["grenze"], daten["halt"], daten["zaehlt"]), (backlog.MAX_RUNDEN, ["ohne_wirkung"], False))
        with kern.lesen() as db:
            self.assertEqual(backlog.fortsetzungen_rest(db, story), 0)
        daten = self.ok(takt.einmal())
        self.assertIn("weckbremse", [u["grund"] for u in daten["uebersprungen"] if u["gegenstand"] == story], "S-461: Fortsetzen ist weder Commit noch Bericht")
        spaeter = kern.jetzt() + timedelta(minutes=31)
        with mock.patch.object(kern, "jetzt", lambda: spaeter):
            self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)], "Ohne Rückgabe-Marke bekommt sie wieder der erste T-UT")

    def test_veraltete_zeile_ist_kein_halt_b(self):
        story = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, 'bereit|1|2026-01-01T00:00:00+00:00', 4, 1)", (f"umsetzung::{story}",))
        kennung = self.entscheidung(story)
        with self.als("a1-po"):
            self.nein(backlog.fortsetzen(story, kennung), "nicht_angehalten")
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)], "Sie sperrt auch den Takt nicht")

    def test_wettlauf_takt_liest_vor_dem_fortsetzen(self):
        """Der Takt liest den Halt, Gruender setzt fort, dann schreibt `_melden` die Marke mit dem alten Zustand. Weil `geaendert` neu ist, sperrt sie nicht."""
        story = self.story_bereit()
        self.runden(story, takt.MAX_RUNDEN)
        self.setze(story, geaendert="2026-01-01T00:00:00+00:00")  # Die letzte Rückgabe liegt zurück, wie in der Firma.
        echt = takt.faellige_arbeit

        def dazwischen(*args, **kwargs):
            ergebnis = echt(*args, **kwargs)
            with self.als(None):
                self.ok(backlog.fortsetzen_mensch("gruender", story, "weiter"))
            return ergebnis

        with mock.patch.object(takt, "faellige_arbeit", side_effect=dazwischen):
            self.assertEqual(self.umsetzung(takt.einmal()), [])
        marke = self.marke(f"umsetzung::{story}")
        self.assertEqual((marke["gemeldet"], marke["zustand"]), (1, "zurueck|5|2026-01-01T00:00:00+00:00"))
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-2", story)])

    def test_automatische_rueckgabe_verbraucht_die_fortsetzung_nicht(self):
        story = self.story_bereit()
        self.runden(story, takt.MAX_RUNDEN)
        self.gruender_fortsetzen(story)
        with self.als("a1-autor-2"):
            self.ok(backlog.ziehen(story))
        with kern.transaktion() as db:
            prueflauf._zurueckgeben(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone(), "Prüflauf rot", codes=["exit"])
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["runde"], eintrag["auto_rueckgaben"]), (6, 1))
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-2", story)], "Gezählt bleibt 5, die Grenze 5")

    def test_story_mehrere_runden_ueber_der_grenze_bekommt_genau_eine(self):
        story = self.story_bereit()
        self.setze(story, status="zurueck", runde=7)  # Läufe von Hand vor 0.8.0 zogen sie über die Grenze (S-17).
        self.assertEqual(self.gruender_fortsetzen(story)["grenze"], 7)
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)])
        self.runden(story, 1)
        self.assertEqual(self.umsetzung(takt.einmal()), [])

    def test_alle_gaben_zurueck_meldet_einmal_und_fortsetzen_gibt_die_story_wieder_aus(self):
        story = self.story_bereit()
        self.runden(story, 1, "a1-autor-1")
        self.runden(story, 1, "a1-autor-2")
        daten = self.ok(takt.einmal())
        self.assertIn({"gegenstand": story, "grund": "alle_gaben_zurueck", "team": "A1", "runde": 3}, daten["uebersprungen"])
        self.assertNotIn("kein_freier_ut", [u["grund"] for u in daten["uebersprungen"] if u["gegenstand"] == story])
        for an in ("stabs-agent", "a1-po"):
            texte = self.meldungen(an, story)
            self.assertEqual(len(texte), 1, an)
            self.assertIn("(a1-autor-1, a1-autor-2)", texte[0])
            self.assertIn("`fortsetzen`", texte[0])
            self.assertIn("`code_senden`", texte[0])
        self.assertEqual(self.letzter("takt.alle_gaben_zurueck")["daten"], {"story": story, "runde": 3, "team": "A1", "zurueck": ["a1-autor-1", "a1-autor-2"]})
        self.assertEqual(self.umsetzung(takt.einmal()), [])
        self.assertEqual(len(self.meldungen("a1-po", story)), 1, "einmal je Story und Runde")
        self.assertIsNotNone(self.marke(f"umsetzer:{story}:3"), "Die Marke übersteht _alte_versuche_entfernen")
        daten = self.fortsetzen(story)
        self.assertEqual((daten["halt"], daten["zaehlt"], daten["grenze"]), (["alle_gaben_zurueck"], False, backlog.MAX_RUNDEN))
        self.assertEqual(daten["marken"], [f"umsetzung::{story}", f"rueckgabe:{story}:a1-autor-1", f"rueckgabe:{story}:a1-autor-2"])
        with kern.lesen() as db:
            self.assertEqual(backlog.fortsetzungen_rest(db, story), backlog.FORTSETZEN_MAX, "Halt C zählt nicht gegen die Grenze")
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)])

    def test_code_story_geht_nicht_an_text_ut_wenn_alle_shell_ut_zurueckgaben(self):
        code = self.shell_ut()
        story = self.story_bereit(pruefung="unittest")
        self.assertEqual(self.umsetzung(takt.einmal()), [(code, story)], "Shell zuerst")
        self.runden(story, 1, code)
        antwort = takt.einmal()
        self.assertEqual(self.umsetzung(antwort), [], "a1-autor-1 hat keine Shell und kann nicht committen")
        self.assertIn("alle_gaben_zurueck", [u["grund"] for u in antwort["daten"]["uebersprungen"] if u["gegenstand"] == story])
        self.assertIn(f"({code})", self.meldungen("a1-po", story)[0])
        self.assertEqual(self.fortsetzen(story)["halt"], ["alle_gaben_zurueck"])
        self.assertEqual(self.umsetzung(takt.einmal()), [(code, story)])

    def test_text_story_faellt_weiter_auf_text_ut_zurueck(self):
        code = self.shell_ut()
        story = self.story_bereit()
        self.assertEqual(self.umsetzung(takt.einmal()), [(code, story)])
        self.runden(story, 1, code)
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)], "Ohne mechanisches Kriterium und Arbeitsbaum bleibt es wie bisher")

    def test_arbeitsbaum_macht_die_story_zur_code_story(self):
        """Prüfung zu 046: Ohne Kriterium test, linter oder schema zählt der Arbeitsbaum `werkstatt/<S>/<produkt>/.git` (`backlog.braucht_commit`, zweiter Teil).
        Hat der einzige T-UT mit Shell zurückgegeben, ist das Halt C; der Text-UT bekommt sie nicht."""
        code = self.shell_ut()
        story = self.story_bereit()
        self.assertEqual(self.umsetzung(takt.einmal()), [(code, story)])
        (kern.home() / "werkstatt" / story / "produkt" / ".git").mkdir(parents=True)
        self.runden(story, 1, code)
        with kern.lesen() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            self.assertTrue(backlog.braucht_commit(db, eintrag))
            self.assertEqual(backlog.faehige_ut(db, eintrag, kern.modell()), [code])
        antwort = takt.einmal()
        self.assertEqual(self.umsetzung(antwort), [], "a1-autor-1 hat keine Shell und kann nicht committen")
        self.assertIn("alle_gaben_zurueck", [u["grund"] for u in antwort["daten"]["uebersprungen"] if u["gegenstand"] == story])

    def test_team_ohne_aktiven_t_ut_ist_kein_halt_c(self):
        """Prüfung zu 046: Ohne aktiven T-UT ist niemand fähig. Das ist `kein_freier_ut`, nicht „alle gaben zurück“; sonst meldete der Takt je Runde einen leeren
        Halt C an Stab und T-PO, und `fortsetzen` buchte eine Fortsetzung ohne Wirkung."""
        story = self.story_bereit()
        for ut in ("a1-autor-1", "a1-autor-2"):
            kern.json_schreiben(kern.overlay_ordner() / f"{ut}.json", {"id": ut, "status": "archiviert"})
        daten = self.ok(takt.einmal())
        self.assertEqual([u["grund"] for u in daten["uebersprungen"] if u["gegenstand"] == story], ["kein_freier_ut"])
        self.assertEqual((self.meldungen("a1-po", story), self.meldungen("stabs-agent", story)), ([], []))
        kennung = self.entscheidung(story)
        with self.als("a1-po"):
            self.nein(backlog.fortsetzen(story, kennung), "nicht_angehalten")

    def test_rueckgabe_marke_bleibt_wenn_ein_frischer_ut_da_ist(self):
        story = self.story_bereit()
        self.runden(story, 1)
        self.setze(story, runde=takt.MAX_RUNDEN + 1)  # Die übrigen Runden gingen über Rückgaben des T-AM.
        daten = self.gruender_fortsetzen(story)
        self.assertEqual((daten["halt"], daten["marken"]), (["runden"], [f"umsetzung::{story}"]))
        self.assertIsNotNone(self.marke(f"rueckgabe:{story}:a1-autor-1"))
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-2", story)])

    def test_lesen_und_auftrag_nennen_die_fortsetzung_ohne_freitext(self):
        story = self.story_bereit()
        self.runden(story, 1, "a1-autor-1")
        self.runden(story, 1, "a1-autor-2")  # Halt C: alle fähigen T-UT gaben zurück, das setzt der T-PO fort (VZ-7)
        titel = f"{story}: Ansatz B aus dem letzten Bericht"
        kennung = self.entscheidung(story, titel=titel)
        with self.als("a1-po"):
            fs = self.ok(backlog.fortsetzen(story, kennung))["id"]
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)])
        auftrag = self.auftraege("a1-autor-1")[-1]
        self.assertIn(f"({fs}, Entscheidung {kennung} des T-PO)", auftrag)
        self.assertIn("`lesen` mit abschnitt fortsetzungen", auftrag)  # O187 (k5): der Verlauf kommt nur mit `abschnitt`
        self.assertNotIn("Ansatz B", auftrag)
        self.runden(story, 1, "a1-autor-1")
        self.runden(story, 1, "a1-autor-2")
        with self.als(None):
            fs_gruender = self.ok(backlog.fortsetzen_mensch("gruender", story, "Nimm den Ansatz aus R-1"))["id"]
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)])
        auftrag = self.auftraege("a1-autor-1")[-1]
        self.assertIn(f"({fs_gruender}, Hinweis von Gruender)", auftrag)
        self.assertNotIn("Nimm den Ansatz", auftrag)
        fortsetzungen = self.ok(backlog.lesen_voll(story))["fortsetzungen"]
        self.assertEqual([(f["id"], f["entscheidung"], f["entscheidung_titel"], f["von"], f["grund"], f["zaehlt"]) for f in fortsetzungen],
                         [(fs, kennung, titel, "a1-po", titel, 0), (fs_gruender, None, None, "mensch:gruender", "Nimm den Ansatz aus R-1", 0)])
        self.assertEqual(fortsetzungen[0]["halt"], ["alle_gaben_zurueck"])
        self.assertEqual(fortsetzungen[1]["halt"], ["runden", "alle_gaben_zurueck"])

    def test_start_hebt_die_rundengrenze_nicht_auf_und_laesst_die_fortsetzungen(self):
        story = self.story_bereit()
        self.runden(story, takt.MAX_RUNDEN)
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertEqual(self.umsetzung(takt.einmal()), [], "`./firma start` löscht nur die Zähler des Takts")
        self.gruender_fortsetzen(story)
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM fortsetzungen WHERE story = ?", (story,)).fetchone()[0], 1)
            self.assertEqual((backlog.runden_grenze(db, story), backlog.fortsetzungen_rest(db, story)), (5, backlog.FORTSETZEN_MAX),
                             "Die Fortsetzung durch Gruender verbraucht keine des T-PO")


class Verwerfen(LauferTest):
    """Eintrag 048: An verworfenen Einträgen weckt der Takt nichts mehr. Offene Verben daran schließt er im nächsten Durchgang mit anlass verworfen, ohne Nachricht.
    Eine Feature-Abnahme gibt es, wenn jedes Kind abgenommen oder verworfen ist und mindestens eines abgenommen."""

    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="pruefzelle")
        rahmen.festlegen("mensch:gruender")

    def verwerfen(self, kennung):
        with self.als(None):
            return self.ok(backlog.verwerfen_mensch("gruender", kennung, "überholt"))

    def setze(self, kennung, **werte):
        with kern.transaktion() as db:
            db.execute(f"UPDATE eintraege SET {', '.join(f'{k} = ?' for k in werte)} WHERE id = ?", (*werte.values(), kennung))

    def gegenstaende(self):
        arbeit, uebersprungen = takt.faellige_arbeit()
        return {a["gegenstand"] for a in arbeit} | {a["story"] for a in arbeit} | {u["gegenstand"] for u in uebersprungen}

    def verb_status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM verben WHERE id = ?", (kennung,)).fetchone()[0]

    def test_keine_arbeit_und_kein_uebersprung_an_verworfener_story(self):
        story = self.story_bereit()
        self.assertIn(story, self.gegenstaende())
        vorbei = (kern.jetzt() - timedelta(minutes=1)).isoformat(timespec="seconds")
        lebt = (kern.jetzt() + timedelta(hours=1)).isoformat(timespec="seconds")
        for stand in (dict(status="bereit"), dict(status="zurueck", runde=2), dict(status="in_arbeit", bericht_fertig=1), dict(status="geprueft_team", bericht_fertig=1),
                      dict(status="geprueft_aussen", bericht_fertig=1), dict(status="gezogen", bericht_fertig=0, claim_agent="a1-autor-1", claim_ablauf=vorbei),
                      dict(status="in_arbeit", bericht_fertig=0, claim_agent="a1-autor-1", claim_ablauf=lebt)):
            with self.subTest(**stand):
                self.setze(story, **stand)
                self.setze(story, status="verworfen")  # wie nach dem Verwerfen, die übrigen Felder bleiben als Verlauf
                self.assertNotIn(story, self.gegenstaende())
        self.setze(story, status="bereit", bericht_fertig=0, claim_agent=None, claim_ablauf=None)
        spaeter = (kern.jetzt() + timedelta(days=2)).isoformat()
        self.ok(rahmen.verb("defer", story, "warten", kette="K-1", bedingung=spaeter))
        kern.sperre_nehmen("a1-autor-1", story, "run-x")
        self.assertIn(story, self.gegenstaende(), "zurückgestellt und laufend erscheint als Übersprung")
        self.setze(story, status="verworfen")
        self.assertNotIn(story, self.gegenstaende(), "auch nicht als zurueckgestellt oder laeuft")

    def test_feature_abnahme_braucht_ein_abgenommenes_kind(self):
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        daten = self.verwerfen(story)
        self.assertEqual(daten["eltern_ohne_abgenommene"], [feature])
        # 0.13.0, Block 2 (bewusst geändert, Lücke e): Vor dem ersten Durchgang weckt niemand; danach bewacht der Takt das leere Feature und weckt
        # nach einem Durchgang den T-PO (test_takt.FeatureLeer). Die Feature-Abnahme bleibt ohne abgenommenes Kind aus.
        self.assertNotIn(feature, self.gegenstaende(), "Alle Kinder verworfen: keine Feature-Abnahme")

    def test_feature_mit_abgenommenem_und_verworfenem_kind_geht_an_den_e_po(self):
        feature = self.feature_bereit()
        self.story_abgenommen(feature)
        weitere = self.story_bereit(feature)
        self.assertNotIn(("feature_abnahme", "einheit-a-po", feature), [(a["art"], a["agent"], a["gegenstand"]) for a in takt.faellige_arbeit()[0]])
        self.verwerfen(weitere)
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["art"] == "feature_abnahme"]
        self.assertEqual([(a["agent"], a["gegenstand"]) for a in arbeit], [("einheit-a-po", feature)])
        self.assertIn(f"verworfen: {weitere}", arbeit[0]["auftrag"])
        self.assertNotIn("überholt", arbeit[0]["auftrag"])

    def test_defer_an_verworfener_story_schliesst_der_takt_ohne_nachricht(self):
        story = self.story_bereit()
        andere = self.story_bereit(self.ok(backlog.lesen(story))["parent"])
        spaeter = (kern.jetzt() + timedelta(days=2)).isoformat()
        verb = self.ok(rahmen.verb("defer", story, "warten", kette="K-1", bedingung=spaeter))["id"]
        bleibt = self.ok(rahmen.verb("defer", andere, "warten", kette="K-2", bedingung=spaeter))["id"]
        daten = self.verwerfen(story)
        self.assertEqual(daten["verben_offen"], [verb])
        self.assertEqual(self.verb_status(verb), "offen", "verwerfen nennt das Verb nur, der Takt schließt es")
        with kern.lesen() as db:
            vorher = db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0]
        antwort = self.ok(takt.einmal())
        self.assertEqual(self.verb_status(verb), "geschlossen")
        self.assertEqual(self.letzter("takt.verb_geschlossen")["daten"], {"id": verb, "verb": "defer", "anlass": "verworfen", "eintrag": story})
        self.assertIn(verb, antwort["verben_geschlossen"])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0], vorher, "keine Nachricht")
        self.assertEqual(self.verb_status(bleibt), "offen")

    def test_retry_an_verworfener_story_startet_nicht(self):
        story = self.story_bereit()
        self.ok(launcher.lauf("a1-autor-1", "Erster Auftrag", story=story))
        verb = self.ok(rahmen.verb("retry", story, "nochmal", kette="K-1"))["id"]
        self.verwerfen(story)
        self.assertNotIn("retry", [a["art"] for a in takt.faellige_arbeit()[0]])
        aufrufe = len(self.claude.aufrufe())
        antwort = self.ok(takt.einmal())
        self.assertEqual(antwort["gestartet"], [])
        self.assertEqual(len(self.claude.aufrufe()), aufrufe)
        self.assertEqual(self.verb_status(verb), "geschlossen")
        self.assertEqual(self.letzter("takt.verb_geschlossen")["daten"], {"id": verb, "verb": "retry", "anlass": "verworfen", "eintrag": story})

    def test_marken_der_story_fallen(self):
        import dashboard
        story = self.story_bereit()
        with kern.transaktion() as db:  # 0.13.0, Block 1: Meldemarken der laufenden Runde (1), sonst zeigt ohne_wirkung sie ohnehin nicht
            for schluessel in (f"umsetzer:{story}:1", f"einwand:{story}:1", f"rueckgabe:{story}:a1-autor-1", f"umsetzung::{story}", "budget:A"):
                db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, '', 3, 1)", (schluessel,))
        self.assertIn(f"umsetzer:{story}:1", takt.ohne_wirkung())
        daten = self.verwerfen(story)
        self.assertEqual(daten["marken"], sorted([f"einwand:{story}:1", f"rueckgabe:{story}:a1-autor-1", f"umsetzer:{story}:1", f"umsetzung::{story}"]))
        self.assertFalse([s for s in takt.ohne_wirkung() if story in s.split(":")])
        self.assertEqual(takt.budget_stopps(), ["A"], "Marken ohne Story bleiben")
        with kern.transaktion() as db:
            db.execute("DELETE FROM takt_versuche WHERE schluessel = 'budget:A'")
        self.assertNotIn("Arbeit steht", dashboard._ampel(dashboard.stand()))

    def test_retry_mit_lauf_kennung_an_verworfener_story(self):
        """Prüfung zu 048: Ein retry kann die Kennung des Laufs nennen statt der Story. Dann zählt die Story dieses Laufs."""
        story = self.story_bereit()
        run = self.ok(launcher.lauf("a1-autor-1", "Erster Auftrag", story=story))["id"]
        verb = self.ok(rahmen.verb("retry", run, "nochmal", kette="K-1"))["id"]
        self.assertIn(("retry", f"retry:{verb}"), [(a["art"], a["gegenstand"]) for a in takt.faellige_arbeit()[0]], "vor dem Verwerfen fällig")
        self.verwerfen(story)
        self.assertNotIn("retry", [a["art"] for a in takt.faellige_arbeit()[0]])
        aufrufe = len(self.claude.aufrufe())
        antwort = self.ok(takt.einmal())
        self.assertEqual(antwort["gestartet"], [])
        self.assertEqual(len(self.claude.aufrufe()), aufrufe)
        self.assertEqual(self.verb_status(verb), "geschlossen")
        self.assertEqual(self.letzter("takt.verb_geschlossen")["daten"], {"id": verb, "verb": "retry", "anlass": "verworfen", "eintrag": story})

    def test_marke_zielbudget_raeumt_der_takt(self):
        """Prüfung zu 048: `zielbudget:<Z>` trägt die Kennung des Ziels. Verwerfen lässt sie stehen (`backlog.MARKEN_DES_TAKTS`), der Takt räumt sie im nächsten Durchgang."""
        ziel = self.ziel_bereit()
        with kern.transaktion() as db:
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, '', 0, 1)", (f"zielbudget:{ziel}",))
        daten = self.verwerfen(ziel)
        self.assertEqual(daten["marken"], [])
        self.assertEqual(takt.zielbudget_stopps(), [ziel])
        self.ok(takt.einmal())
        self.assertEqual(takt.zielbudget_stopps(), [])


class VerwerfenNachLauf(LauferTest):
    """0.13.0, Block 8 (VW-8): Vorgemerktes Verwerfen führt der Takt nach `launcher.aufraeumen` aus, sobald an den Betroffenen keine Sperre mehr liegt; der
    lebende Claim des vorgemerkten Agenten hindert nicht. Bis dahin weckt er an ihnen niemanden. Scheitert es, bricht die Vormerkung ab, Gruender bekommt eine Nachricht."""

    GRUND = "Überholt durch den neuen Schnitt"

    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="pruefzelle")
        rahmen.festlegen("mensch:gruender")

    def verwerfen(self, kennung, **flags):
        with self.als(None):
            return backlog.verwerfen_mensch("gruender", kennung, self.GRUND, **flags)

    def status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (kennung,)).fetchone()["status"]

    def vormerkung(self, kennung="VV-1"):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM verwerfungen_vorgemerkt WHERE id = ?", (kennung,)).fetchone())

    def arten(self, art):
        return [e for e in self.kette() if e["art"] == art]

    def test_vormerkung_nach_laufende_ausgefuehrt(self):
        story, _ = self.story_gezogen()
        kern.sperre_nehmen("a1-autor-1", story, "L-7")
        self.assertEqual(self.ok(self.verwerfen(story, nach_lauf=True))["id"], "VV-1")
        antwort = self.ok(takt.einmal())  # Der Lauf läuft noch: Die Vormerkung wartet still.
        self.assertEqual(antwort["vormerkungen"], [{"id": "VV-1", "eintrag": story, "status": "wartet", "laeuft": story, "agent": "a1-autor-1", "run": "L-7"}])
        self.assertEqual((self.status(story), self.vormerkung()["status"]), ("gezogen", "offen"))
        self.assertEqual((self.arten("backlog.verwerfen_mensch"), self.arten("takt.verwerfen_abgebrochen")), ([], []))
        kern.sperre_loesen("a1-autor-1", story)  # Der Lauf endet, der Claim von a1-autor-1 lebt weiter (Bericht nicht fertig).
        self.lauf_buchen("L-7", story=story)
        self.assertGreater(kern.zeit_lesen(self.ok(backlog.lesen(story))["claim_ablauf"]), kern.jetzt())
        antwort = self.ok(takt.einmal())
        self.assertEqual(antwort["vormerkungen"], [{"id": "VV-1", "eintrag": story, "status": "ausgefuehrt", "verwerfung": "VW-1"}])
        self.assertEqual(antwort["gestartet"], [], "der Claim-Inhaber wird nicht mehr geweckt")
        self.assertEqual(self.status(story), "verworfen")
        zeile = self.vormerkung()
        self.assertEqual((zeile["status"], zeile["verwerfung"], zeile["abbruch"]), ("ausgefuehrt", "VW-1", ""))
        self.assertTrue(zeile["erledigt"])
        nachweis = self.letzter("backlog.verwerfen_mensch")
        # 0.14.0 (Baustein 2, L17 des Inventars): Der Takt führt Gruenders Vormerkung aus. Akteur ist der Takt, Gruender steht in `fuer`; bis 0.13.0 stand `mensch:gruender`
        # als Akteur an einer Zeile, die kein Mensch am Terminal geschrieben hat.
        self.assertEqual((nachweis["agent"], nachweis["fuer"], nachweis["ergebnis"], nachweis["daten"]["vormerkung"], nachweis["daten"]["betroffen"]),
                         ("takt", "mensch:gruender", "DECIDED", "VV-1", [story]))
        self.assertEqual(self.letzter("takt.einmal")["daten"]["vormerkungen"], ["VV-1"])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT mensch, grund FROM verwerfungen WHERE id = 'VW-1'").fetchone()["grund"], self.GRUND)
        self.assertNotIn(self.GRUND, json.dumps(self.kette(), ensure_ascii=False))
        self.assertNotIn("vormerkungen", self.ok(takt.einmal()), "nichts mehr offen")

    def test_vormerkung_weckt_niemanden(self):
        feature = self.feature_bereit()
        s1 = self.story_bereit(feature)
        s2 = self.story_bereit(feature)
        self.story_gezogen(story=s1)  # Claim von a1-autor-1 ohne Lauf: Der Takt weckte ihn sonst (Lauf ohne fertigen Bericht)
        self.story_gezogen(agent="a1-autor-2", story=s2)
        run = self.ok(launcher.lauf("a1-autor-1", "Erster Auftrag", story=s1))["id"]
        self.ok(rahmen.verb("retry", s1, "nochmal", kette="K-1"))
        arbeit = [(a["art"], a["agent"], a["gegenstand"]) for a in takt.faellige_arbeit()[0]]
        self.assertIn(("umsetzung", "a1-autor-1", s1), arbeit)
        self.assertIn("retry", [a[0] for a in arbeit])
        kern.sperre_nehmen("a1-autor-2", s2, "L-8")
        daten = self.ok(self.verwerfen(feature, nach_lauf=True))
        self.assertEqual((daten["laeuft"], daten["agent"], daten["run"]), (s2, "a1-autor-2", "L-8"))
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertFalse([a for a in arbeit if {a["gegenstand"], a.get("story")} & {feature, s1, s2}], arbeit)
        self.assertEqual(sorted((u["gegenstand"], u.get("vormerkung")) for u in uebersprungen if u["grund"] == "verwerfen_vorgemerkt"),
                         sorted((k, "VV-1") for k in (feature, s1, s2)))
        aufrufe = len(self.claude.aufrufe())
        antwort = self.ok(takt.einmal())
        self.assertEqual((antwort["gestartet"], antwort["vormerkungen"][0]["status"]), ([], "wartet"))
        kern.sperre_loesen("a1-autor-2", s2)  # Der Claim von a1-autor-2 hindert jetzt nicht mehr, der fremde von a1-autor-1 an s1 schon.
        antwort = self.ok(takt.einmal())
        self.assertEqual((antwort["gestartet"], antwort["vormerkungen"][0]), ([], {"id": "VV-1", "eintrag": feature, "status": "wartet", "laeuft": s1,
                                                                                  "agent": "a1-autor-1", "run": ""}))
        self.assertEqual(len(self.claude.aufrufe()), aufrufe, "niemand geweckt")
        with self.als("a1-autor-1"):
            self.ok(backlog.zurueckgeben(s1, "Der Schnitt ist überholt"))
        antwort = self.ok(takt.einmal())
        self.assertEqual(antwort["vormerkungen"][0]["status"], "ausgefuehrt")
        self.assertEqual({self.status(k) for k in (feature, s1, s2)}, {"verworfen"})
        # Danach weckt der Takt nur den Stab (Abschluss der Planung, Block 7) und den E-AM für den Systemblick (0.16.0, Baustein 2), weder den
        # Claim-Inhaber noch das retry des Laufs an s1.
        self.assertEqual([(g["art"], g["agent"]) for g in antwort["gestartet"]], [("eingang", "stabs-agent"), ("systemblick", "einheit-a-teamcoach")])
        self.assertEqual(self.letzter("takt.verb_geschlossen")["daten"], {"id": "V-1", "verb": "retry", "anlass": "verworfen", "eintrag": s1})
        self.assertTrue(run)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM wartezeiten WHERE grund = 'verwerfen_vorgemerkt'").fetchone()[0], 0, "keine Wartezeit")

    def test_vormerkung_abgebrochen_wenn_abgenommen(self):
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        kern.sperre_nehmen("a1-po", story, "L-9")  # Der T-PO nimmt gerade ab.
        self.ok(self.verwerfen(story, nach_lauf=True))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        kern.sperre_loesen("a1-po", story)
        antwort = self.ok(takt.einmal())
        ergebnis = antwort["vormerkungen"][0]
        self.assertEqual((ergebnis["status"], ergebnis["abbruch"]), ("abgebrochen", "status_falsch"))
        self.assertEqual(self.status(story), "abgenommen")
        zeile = self.vormerkung()
        self.assertEqual((zeile["status"], zeile["abbruch"], zeile["verwerfung"]), ("abgebrochen", "status_falsch", ""))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM verwerfungen").fetchone()[0], 0)
            nachrichten = kern.zeilen(db.execute("SELECT * FROM nachrichten WHERE von = 'takt' AND vorgang = ?", (story,)))
        self.assertEqual([(n["an"], n["code"]) for n in nachrichten], [("gruender", "info.system.notice")])
        self.assertEqual(ergebnis["nachrichten"], [nachrichten[0]["id"]])
        self.assertIn("VV-1", nachrichten[0]["inhalt"])
        self.assertIn("status_falsch (status abgenommen)", nachrichten[0]["inhalt"])
        self.assertNotIn(self.GRUND, nachrichten[0]["inhalt"])
        nachweis = self.letzter("takt.verwerfen_abgebrochen")
        self.assertEqual((nachweis["ergebnis"], nachweis["daten"]), ("REFUSED", {"id": "VV-1", "eintrag": story, "abbruch": "status_falsch",
                                                                                  "nachrichten": ergebnis["nachrichten"],
                                                                                  "handlung": "takt.verwerfen_abgebrochen", "freigabe_art": ""}))
        self.assertNotIn("vormerkungen", self.ok(takt.einmal()), "abgebrochen ist erledigt")

    def test_vormerkung_abgebrochen_bei_neuer_fortsetzung_und_unerwartetem_fehler(self):
        """Eine Fortsetzung nach der Vormerkung hat der Mensch nicht übersteuert: abgebrochen mit fortsetzung_frisch. Ein unerwarteter Fehler bricht nur
        diese Vormerkung ab, der Takt läuft weiter."""
        story = self.story_bereit()
        kern.sperre_nehmen("a1-autor-1", story, "L-7")
        self.ok(self.verwerfen(story, nach_lauf=True))
        kern.sperre_loesen("a1-autor-1", story)
        spaeter = (kern.jetzt() + timedelta(minutes=1)).isoformat(timespec="seconds")
        with kern.transaktion() as db:
            db.execute("INSERT INTO fortsetzungen (id, story, runde, grenze, entscheidung, von, grund, halt, marken, zaehlt, ts) "
                       "VALUES ('FS-1', ?, 1, 5, NULL, 'a1-po', 'weiter', '[]', '[]', 1, ?)", (story, spaeter))
        ergebnis = self.ok(takt.einmal())["vormerkungen"][0]
        self.assertEqual((ergebnis["status"], ergebnis["abbruch"], self.status(story)), ("abgebrochen", "fortsetzung_frisch", "bereit"))
        with kern.lesen() as db:
            inhalt = db.execute("SELECT inhalt FROM nachrichten WHERE id = ?", (ergebnis["nachrichten"][0],)).fetchone()["inhalt"]
        self.assertIn("fortsetzungen FS-1", inhalt)
        self.assertIn("--trotz-fortsetzung", inhalt)
        andere = self.story_bereit()
        kern.sperre_nehmen("a1-autor-1", andere, "L-8")
        self.ok(self.verwerfen(andere, nach_lauf=True))
        kern.sperre_loesen("a1-autor-1", andere)
        with mock.patch.object(backlog, "_verwerfen", side_effect=RuntimeError("kaputt")), contextlib.redirect_stderr(io.StringIO()):
            antwort = self.ok(takt.einmal())
        self.assertEqual((antwort["vormerkungen"][0]["status"], antwort["vormerkungen"][0]["abbruch"]), ("abgebrochen", "interner_fehler:RuntimeError"))
        self.assertEqual(self.status(andere), "bereit")

    def test_uebersteuerte_fortsetzung_gilt_bei_der_ausfuehrung(self):
        """VW-7 und VW-8 zusammen: Gruender merkt mit `--trotz-fortsetzung` vor. Der Lauf endet mit Fehler (etwa nach `./firma stop`), die Fortsetzung bleibt also
        frisch; die Ausführung verwirft trotzdem, denn sie kam vor der Vormerkung (`fortsetzungen_seit`)."""
        story = self.story_bereit()
        vorher = (kern.jetzt() - timedelta(minutes=10)).isoformat(timespec="seconds")
        with kern.transaktion() as db:
            db.execute("INSERT INTO fortsetzungen (id, story, runde, grenze, entscheidung, von, grund, halt, marken, zaehlt, ts) "
                       "VALUES ('FS-1', ?, 1, 5, NULL, 'a1-po', 'weiter', '[]', '[]', 1, ?)", (story, vorher))
        kern.sperre_nehmen("a1-autor-1", story, "L-7")
        self.nein(self.verwerfen(story, nach_lauf=True), "fortsetzung_frisch")
        self.assertEqual(self.ok(self.verwerfen(story, nach_lauf=True, trotz_fortsetzung=True))["trotz_fortsetzung"], ["FS-1"])
        kern.sperre_loesen("a1-autor-1", story)
        self.lauf_buchen("L-7", story=story, is_error=True)
        with kern.lesen() as db:
            self.assertEqual([f["id"] for f in backlog.fortsetzungen_frisch(db, [story])], ["FS-1"], "nach einem Lauf mit Fehler noch frisch")
        antwort = self.ok(takt.einmal())
        self.assertEqual(antwort["vormerkungen"], [{"id": "VV-1", "eintrag": story, "status": "ausgefuehrt", "verwerfung": "VW-1"}])
        self.assertEqual(self.status(story), "verworfen")
        self.assertEqual(self.letzter("backlog.verwerfen_mensch")["daten"]["vormerkung"], "VV-1")

    def test_vormerkung_wartet_bei_neuem_lauf(self):
        story, _ = self.story_gezogen()
        kern.sperre_nehmen("a1-autor-1", story, "L-7")
        self.ok(self.verwerfen(story, nach_lauf=True))
        kern.sperre_loesen("a1-autor-1", story)
        for agent, run in (("a1-autor-1", "L-8"), ("a1-teamcoach", "L-9")):  # auch der vorgemerkte Agent: Seine Sperre hindert, nur sein Claim nicht
            with self.subTest(agent=agent):
                kern.sperre_nehmen(agent, story, run)
                antwort = self.ok(takt.einmal())
                self.assertEqual(antwort["vormerkungen"], [{"id": "VV-1", "eintrag": story, "status": "wartet", "laeuft": story, "agent": agent, "run": run}])
                self.assertEqual(self.status(story), "gezogen")
                kern.sperre_loesen(agent, story)
        self.assertEqual((self.arten("takt.verwerfen_abgebrochen"), [e for e in self.kette() if e["ergebnis"] == "REFUSED" and e["art"].startswith("backlog.")]),
                         ([], []), "Warten schreibt nichts in die Kette")
        self.assertEqual(self.ok(takt.einmal())["vormerkungen"][0]["status"], "ausgefuehrt")
        self.assertEqual(self.status(story), "verworfen")

    def test_direktes_verwerfen_ueberholt_die_vormerkung(self):
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        kern.sperre_nehmen("a1-autor-1", story, "L-7")
        self.ok(self.verwerfen(story, nach_lauf=True))
        kern.sperre_loesen("a1-autor-1", story)
        daten = self.ok(self.verwerfen(feature))
        self.assertEqual(daten["vormerkungen_ueberholt"], ["VV-1"])
        zeile = self.vormerkung()
        self.assertEqual((zeile["status"], zeile["abbruch"], zeile["verwerfung"]), ("abgebrochen", "bereits_verworfen", "VW-1"))
        self.assertNotIn("vormerkungen", self.ok(takt.einmal()))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE von = 'takt'").fetchone()[0], 0, "keine Nachricht an Gruender")

    def test_vw8_lauf_aktiv_verwerfen_nach_laufende(self):
        """Wiederholung VW-8: Der Takt weckt den Claim-Inhaber, während sein Lauf arbeitet, verwirft Gruender. Ohne Flag `laeuft` mit dem Lauf und dem Ersatz
        `--nach-lauf`; mit `--nach-lauf` vorgemerkt, und der nächste Durchgang nach dem Laufende verwirft, ohne ihn erneut zu wecken."""
        story, _ = self.story_gezogen()
        original = launcher._ausfuehren
        waehrend = {}

        def im_lauf(befehl, umgebung, lauf, timeout):
            with self.als(None):
                waehrend["sperren"] = self.sperren()
                waehrend["ohne"] = backlog.verwerfen_mensch("gruender", story, self.GRUND)
                waehrend["nach"] = backlog.verwerfen_mensch("gruender", story, self.GRUND, nach_lauf=True)
            return original(befehl, umgebung, lauf, timeout)

        with mock.patch.object(launcher, "_ausfuehren", im_lauf):
            gestartet = self.ok(takt.einmal())["gestartet"]
        self.assertEqual([(g["art"], g["agent"], g["gegenstand"]) for g in gestartet], [("umsetzung", "a1-autor-1", story)])
        run = gestartet[0]["run"]
        self.assertIn({"agent": "a1-autor-1", "gegenstand": story, "run": run}, [{k: s[k] for k in ("agent", "gegenstand", "run")} for s in waehrend["sperren"]])
        ohne = self.nein(waehrend["ohne"], "laeuft")["daten"]
        self.assertEqual(ohne["lauf"], {"run": run, "agent": "a1-autor-1"})
        self.assertTrue(ohne["ersatz"].startswith(f'./firma verwerfen {story} --grund "…" --nach-lauf --mensch gruender:'), ohne["ersatz"])
        nach = self.ok(waehrend["nach"])
        self.assertEqual((nach["id"], nach["run"], nach["agent"]), ("VV-1", run, "a1-autor-1"))
        self.assertEqual(self.status(story), "gezogen")
        aufrufe = len(self.claude.aufrufe())
        antwort = self.ok(takt.einmal())
        self.assertEqual(antwort["vormerkungen"], [{"id": "VV-1", "eintrag": story, "status": "ausgefuehrt", "verwerfung": "VW-1"}])
        self.assertEqual((self.status(story), antwort["gestartet"], len(self.claude.aufrufe())), ("verworfen", [], aufrufe))
