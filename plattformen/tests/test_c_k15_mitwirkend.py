"""Z-40 k15: `mitwirkend` gilt in den Teilen aus Z-36. S-604 (Z36-k9, k9-nurBauend): Zur Umsetzung weckt der Takt nur den bauenden T-UT. Ein mitwirkender
(Rolle aus S-579, Feld `tut_rolle` am Agenten) bekommt keinen Weckruf zur Umsetzung (`takt._freier_ut`, auch nicht als Halter eines Claims, auch nicht über Is-alive: `takt._naechster_akteur`) und keinen Claim
(`backlog.ziehen` verweigert `nur_bauend`); Halt C zählt nur die bauenden (`backlog.faehige_ut`). Entschieden wird an einer Stelle, `vergabe.baut`. Die Rolle
bleibt Datum: Rechte und Profil des Agenten ändern sich nicht. Die übrigen Teile von k15 (k13-Hindernis, k2-Zeilen 1.5 bis 1.8, k4) bauen andere Stories.

S-605 (k2-Z1.5-1.8, k4-uebertragen; Entscheidung des Gründers 03.12., E1: rein negative Lesart, ohne neue Befugnis und ohne Schalter): An den Go-Toren der
Z-36-k2-Zeilen 1.5 (go-Schritt ohne Go vorab beginnen), 1.7 (Go vorab setzen) und 1.8 (Go für einen vom Stab angelegten Schritt bzw. Entscheid nach Einwand)
bekommt ein mitwirkender T-UT nichts: Er wird mit dem Code verweigert, den das bestehende Gate liefert, der Außenschritt bleibt auf anfrage, und es entsteht kein
Go vorab. Am Browser-Arbeitsplatz (k4) kann er weder ablegen noch abschließen, und ein Verb `uebertragen` gibt es nicht (der Live-Abgleich gehört zu R-34).
Kein Plattformmodul geändert: Die Tests sichern den Stand ab.

Stub-Ebene: `takt.faellige_arbeit` liest nur, kein Modelllauf. Dateiname in test_[a-j]*.py (Suite org-plattform).
Basisklassen fremder Testdateien werden über ihr Modul angesprochen (`test_go.GoTest`), damit pytest sie hier nicht ein zweites Mal sammelt."""
import argparse
import json
from datetime import timedelta
from pathlib import Path
from unittest import mock

import test_go
import test_is_alive_wecken
from hilfe import PLATTFORMEN_ORDNER
from test_ausfuehrbarkeit import Basis
from test_infra_rueckgabe import takt_durchgang
from test_launcher import LauferTest

import aussen
import backlog
import cli
import handlung_weg
import is_alive_wecken
import kern
import planung
import takt
import tickets
import vergabe

MITWIRKEND = "a1-autor-1"  # T-UT im Team A1, in den S-605-Tests mit `tut_rolle: mitwirkend`
BAUEND = "a1-autor-2"  # T-UT im Team A1 ohne Feld, also bauend
POSITIVLISTE = PLATTFORMEN_ORDNER.parent / "model" / "werkzeug_positivliste.json"


def unterbefehle(parser):
    """Die Gruppe der Unterbefehle eines Parsers (argparse `_SubParsersAction`)."""
    return next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))


def cli_befehle(parser, pfad=()):
    """Alle Befehle der CLI auf jeder Ebene, als Pfad mit Punkt (`aussen`, `aussen.arbeitsplatz-abschliessen`): Unterparser und die Auswahl jedes Positionsarguments
    (so stehen die Verben der Oberbefehle, etwa `aktion`)."""
    for aktion in parser._actions:
        if isinstance(aktion, argparse._SubParsersAction):
            for name, unter in aktion.choices.items():
                yield ".".join((*pfad, name))
                yield from cli_befehle(unter, (*pfad, name))
        elif not aktion.option_strings and aktion.choices:
            yield from (".".join((*pfad, str(wahl))) for wahl in aktion.choices)


def rolle_setzen(rollen):
    """Setzt `tut_rolle` je Agent im Modell der Firma (wie `MitwirkendK9.rolle`)."""
    pfad = kern.modell_pfad()
    roh = json.loads(pfad.read_text(encoding="utf-8"))
    for agent in roh["agents"]:
        if agent["id"] in rollen:
            agent["tut_rolle"] = rollen[agent["id"]]
    pfad.write_text(json.dumps(roh), encoding="utf-8")


class MitwirkendK9(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()

    def rolle(self, rollen):
        """Setzt `tut_rolle` je Agent im Modell der Firma."""
        pfad = kern.modell_pfad()
        roh = json.loads(pfad.read_text(encoding="utf-8"))
        for agent in roh["agents"]:
            if agent["id"] in rollen:
                agent["tut_rolle"] = rollen[agent["id"]]
        pfad.write_text(json.dumps(roh), encoding="utf-8")

    def arbeit(self, kennung):
        """(Arbeit als (Art, Agent), Gründe der Übersprünge) an dieser Story."""
        arbeit, uebersprungen = takt.faellige_arbeit()
        return ([(a["art"], a["agent"]) for a in arbeit if a["gegenstand"] == kennung],
                [u["grund"] for u in uebersprungen if u.get("gegenstand") == kennung])

    def eintrag(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone())

    def ziehungen(self):
        with kern.lesen() as db:
            return [(z["story"], z["agent"]) for z in db.execute("SELECT story, agent FROM ziehungen ORDER BY nr")]

    def test_mitwirkend_k9(self):
        """k1 (Z36-k9, k9-nurBauend): Zur Umsetzung weckt der Takt nur den bauenden T-UT; der mitwirkende bekommt weder Weckruf noch Claim. Die Rolle hat keine
        Rechtewirkung: Recht und Profil bleiben."""
        story = self.story_bereit()
        self.assertEqual(self.arbeit(story)[0], [("umsetzung", "a1-autor-1")], "ohne Feld sind beide bauend, der erste wird geweckt")
        m = kern.modell()
        vorher = (kern.profil_von(m["agents"]["a1-autor-1"], m), kern.recht(m["agents"]["a1-autor-1"], "delegate.task.claim", m))
        self.rolle({"a1-autor-1": "mitwirkend"})
        m = kern.modell()
        self.assertFalse(vergabe.baut("a1-autor-1", m))
        self.assertTrue(vergabe.baut("a1-autor-2", m))
        self.assertEqual(self.arbeit(story)[0], [("umsetzung", "a1-autor-2")], "geweckt wird nur der bauende")
        with self.als("a1-autor-1"):
            antwort = self.nein(backlog.ziehen(story), "nur_bauend")
        self.assertEqual(antwort["daten"]["rolle"], "mitwirkend")
        self.assertEqual((self.eintrag(story)["status"], self.eintrag(story)["claim_agent"], self.ziehungen()), ("bereit", None, []),
                         "die Weigerung zählt nicht als Ziehung")
        with self.als("a1-autor-2"):
            self.ok(backlog.ziehen(story))
        self.assertEqual((self.eintrag(story)["claim_agent"], self.ziehungen()), ("a1-autor-2", [(story, "a1-autor-2")]))
        self.assertEqual((kern.profil_von(m["agents"]["a1-autor-1"], m), kern.recht(m["agents"]["a1-autor-1"], "delegate.task.claim", m)), vorher)
        self.assertTrue(vorher[1], "das Recht zu ziehen bleibt am Agenten, die Rolle sperrt nur den Claim zur Umsetzung")

    def test_s604_bauend_wie_bisher(self):
        """Ohne Feld und mit `tut_rolle: bauend` ist der T-UT bauend: Er wird geweckt und zieht."""
        story = self.story_bereit()
        self.assertTrue(vergabe.baut("a1-autor-1", kern.modell()), "ohne Feld")
        self.rolle({"a1-autor-1": "bauend", "a1-autor-2": "bauend"})
        self.assertTrue(all(vergabe.baut(a, kern.modell()) for a in ("a1-autor-1", "a1-autor-2")))
        self.assertEqual(self.arbeit(story)[0], [("umsetzung", "a1-autor-1")])
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))
        self.assertEqual(self.eintrag(story)["claim_agent"], "a1-autor-1")

    def test_s604_negativ_nur_mitwirkende_kein_weckruf(self):
        """Hat das Team nur mitwirkende T-UT, weckt der Takt niemanden zur Umsetzung (`kein_freier_ut`), und fähig zur Umsetzung ist keiner."""
        story = self.story_bereit()
        self.rolle({"a1-autor-1": "mitwirkend", "a1-autor-2": "mitwirkend"})
        arbeit, gruende = self.arbeit(story)
        self.assertEqual(arbeit, [])
        self.assertIn("kein_freier_ut", gruende)
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            self.assertEqual(backlog.faehige_ut(db, zeile, kern.modell()), [])
        for agent in ("a1-autor-1", "a1-autor-2"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(backlog.ziehen(story), "nur_bauend")
        self.assertEqual(self.ziehungen(), [])

    def test_s604_negativ_halt_c_zaehlt_nur_bauende(self):
        """Hat der einzige bauende T-UT zurückgegeben, steht Halt C (`alle_gaben_zurueck`); der mitwirkende bekommt die Story nicht."""
        story = self.story_bereit()
        self.rolle({"a1-autor-1": "mitwirkend"})
        with kern.transaktion() as db:
            db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, '', 1, 0)", (f"rueckgabe:{story}:a1-autor-2",))
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            self.assertEqual(backlog.faehige_ut(db, zeile, kern.modell()), ["a1-autor-2"])
        arbeit, gruende = self.arbeit(story)
        self.assertEqual(arbeit, [])
        self.assertIn("alle_gaben_zurueck", gruende)

    def test_s604_negativ_mitwirkender_halter_wird_nicht_geweckt(self):
        """Hält ein T-UT den Claim und ist inzwischen mitwirkend, weckt der Takt ihn nicht mehr zur Umsetzung."""
        story, _ = self.story_gezogen()
        self.assertEqual(self.arbeit(story)[0], [("umsetzung", "a1-autor-1")], "der bauende Halter wird weiter geweckt")
        self.rolle({"a1-autor-1": "mitwirkend"})
        self.assertEqual(self.arbeit(story)[0], [])

    def test_s604_negativ_ungueltiger_wert_baut_nicht(self):
        """Im Zweifel nicht: Ein anderer Wert als `bauend` gibt weder Weckruf noch Claim. Ein unbekannter Agent baut nicht."""
        story = self.story_bereit()
        for wert in ("Mitwirkend", " mitwirkend", "Bauend", "", "pruefend"):
            with self.subTest(wert=wert):
                self.rolle({"a1-autor-1": wert})
                self.assertFalse(vergabe.baut("a1-autor-1", kern.modell()))
                self.assertEqual(self.arbeit(story)[0], [("umsetzung", "a1-autor-2")])
                with self.als("a1-autor-1"):
                    self.nein(backlog.ziehen(story), "nur_bauend")
        self.assertEqual(self.ziehungen(), [])
        for agent in ("niemand", "", None, 7):
            with self.subTest(agent=agent):
                self.assertFalse(vergabe.baut(agent, kern.modell()))

    # --- Nachbesserung S-604: der Is-alive-Weg -----------------------------------------

    def gezogene_story(self, kennung, halter):
        """Story in `in_arbeit` mit laufendem Claim, seit 60 Minuten ohne Bewegung und ohne Lauf: Der Lauf endete ohne Bericht, Is-alive ordnet sie als `steht` ein."""
        vor = (kern.jetzt() - timedelta(minutes=60)).isoformat(timespec="seconds")
        ablauf = (kern.jetzt() + timedelta(hours=2)).isoformat(timespec="seconds")
        with kern.transaktion() as db:
            db.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, team, claim_agent, claim_ablauf, ersteller, erstellt, "
                       "geaendert) VALUES (?, 'story', 'f', 'w', 'z', 'k', 'q', 'in_arbeit', 'A1', ?, ?, 'a1-po', ?, ?)", (kennung, halter, ablauf, vor, vor))
        return kennung

    def test_s604_befund_naechster_akteur_nennt_mitwirkenden_halter_nicht(self):
        """Befund 1: `takt._naechster_akteur` gab für T-UT den Halter ungeprüft zurück. Den bauenden nennt es weiter, den mitwirkenden nicht."""
        story = self.gezogene_story("S-1", "a1-autor-1")
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            self.assertEqual(takt._naechster_akteur(db, zeile, "T-UT"), "a1-autor-1", "der bauende Halter")
        self.rolle({"a1-autor-1": "mitwirkend"})
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            self.assertIsNone(takt._naechster_akteur(db, zeile, "T-UT"), "der mitwirkende Halter ist kein T-UT zum Wecken")

    def test_s604_befund_is_alive_weckt_mitwirkenden_halter_nicht(self):
        """Befund 1, Szenario: Der Halter ist mitwirkend, der Claim läuft noch, der Lauf endete ohne Bericht. Der Takt legt dafür weder Arbeit noch Übersprung an;
        Is-alive ordnet die Story als `steht` ein und schickte bisher über `_wecken` einen Auftrag an den Mitwirkenden. Der bauende Halter daneben wird geweckt."""
        self.gezogene_story("S-1", "a1-autor-1")
        self.gezogene_story("S-2", "a1-autor-2")
        self.rolle({"a1-autor-1": "mitwirkend"})
        self.assertEqual(self.arbeit("S-1"), ([], []), "der Takt erzeugt für S-1 weder Arbeit noch Übersprung")
        reaktionen = is_alive_wecken.reagieren(kern.modell(), takt._naechster_akteur, [], [], [])
        self.assertEqual(reaktionen, [{"story": "S-2", "reaktion": "geweckt", "anlass": "steht"}])
        with kern.lesen() as db:
            nachrichten = [(z["von"], z["an"], z["vorgang"]) for z in db.execute("SELECT von, an, vorgang FROM nachrichten ORDER BY rowid")]
        self.assertEqual(nachrichten, [("plattform", "a1-autor-2", "S-2")], "kein Weckruf an den mitwirkenden Halter")

    def test_s604_befund_is_alive_neustart_weckt_mitwirkenden_halter_nicht(self):
        """Befund 2 (Nachbesserung): Der Lauf des Halters hängt, die Rolle ist inzwischen mitwirkend. Is-alive beendet den Lauf (haengt); der Neustart weckte
        danach über `_neu_starten` den Agenten des beendeten Laufs, ohne `vergabe.baut` zu prüfen. Jetzt bekommt der Mitwirkende keinen Weckruf. Gegenprobe:
        Wird derselbe Halter wieder bauend, startet die Plattform den Lauf wie bisher einmal neu (an ihn, Weg eingang)."""
        self.gezogene_story("S-1", "a1-autor-1")
        kind = test_is_alive_wecken.Wecken.haengender_lauf(self)
        self.rolle({"a1-autor-1": "mitwirkend"})
        self.assertEqual(self.arbeit("S-1"), ([], []), "der Takt startet an S-1 keinen Lauf")
        reagieren = lambda: is_alive_wecken.reagieren(kern.modell(), takt._naechster_akteur, [], [], [])  # noqa: E731
        self.assertEqual(reagieren(), [{"story": "S-1", "reaktion": "beendet", "laeufe": ["run-haengt"]}])
        test_is_alive_wecken.Wecken.lauf_weg(self, kind)
        self.assertEqual(reagieren(), [], "kein Neustart an den mitwirkenden Halter")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0], 0, "kein Weckruf an den mitwirkenden Halter")
        self.rolle({"a1-autor-1": "bauend"})
        self.assertIn({"story": "S-1", "reaktion": "neu_gestartet", "laeufe": ["run-haengt"]}, reagieren())
        with kern.lesen() as db:
            nachrichten = [(z["von"], z["an"], z["vorgang"]) for z in db.execute("SELECT von, an, vorgang FROM nachrichten ORDER BY rowid")]
        self.assertEqual(nachrichten, [("plattform", "a1-autor-1", "S-1")], "der bauende Halter wird wie bisher neu gestartet")


# --- S-605 (k2-Z1.5-1.8, k4-uebertragen): Go-Tore und Browser-Arbeitsplatz -------------

class MitwirkendTore(test_go.GoTest):
    """S-605: Ein mitwirkender T-UT bekommt an den Go-Toren 1.5, 1.7 und 1.8 und am Browser-Arbeitsplatz nichts. Die Rolle hat keine Rechtewirkung, weder
    hinzu noch weg: Der bauende T-UT wird an denselben Toren mit denselben Codes verweigert."""

    def mitwirkend(self):
        rolle_setzen({MITWIRKEND: "mitwirkend"})
        m = kern.modell()
        self.assertFalse(vergabe.baut(MITWIRKEND, m))
        self.assertTrue(vergabe.baut(BAUEND, m))

    def rechte(self, agent):
        m = kern.modell()
        return kern.profil_von(m["agents"][agent], m), kern.recht(m["agents"][agent], "delegate.task.claim", m)

    def tore(self, agent, kennung):
        """Die drei Wege, auf denen ein go-Schritt beginnt: Gruenders Go im Terminal (1.5, 1.8 nach Einwand), das Werkzeug des Architekten und der Vermerk des Stabs
        unter dem Go vorab (1.8). Liefert [(Weg, Antwort, Code des bestehenden Gates)]."""
        with self.als(agent):
            return [("beginnen_mensch", aussen.beginnen_mensch("gruender", kennung), "nur_mensch_im_eigenen_terminal"),
                    ("aussenschritt_beginnen", aussen.aussenschritt_beginnen(kennung), "nur_architekt"),
                    ("go_pruefung_vermerken", aussen.go_pruefung_vermerken(kennung, "ok", "Inhalt geprüft"), "nur_stab")]

    def tore_verweigert(self, agent, kennung):
        """Jeder Weg verweigert mit seinem Code; der Schritt bleibt Zeichen für Zeichen, wie er war: anfrage, ohne Go."""
        vorher = self.zeile(kennung)
        self.assertEqual((vorher["status"], vorher["go_sha256"], vorher["go_von"]), ("anfrage", "", ""))
        codes = []
        for weg, antwort, code in self.tore(agent, kennung):
            with self.subTest(agent=agent, schritt=kennung, weg=weg):
                codes.append((weg, self.nein(antwort, code)["grund"]))
        self.assertEqual(self.zeile(kennung), vorher)
        self.assertEqual(self.gilt(kennung), (False, "go_fehlt"))
        return codes

    def go_vorab_stand(self):
        zeile = self.planung_von(self.story)
        with kern.lesen() as db:
            return zeile["go_vorab"], zeile["go_vorab_von"], planung.go_vorab_gilt(db, self.p)

    def go_vorab_verweigert(self, agent):
        """Zeile 1.7: Das Go vorab setzt nur Gruender im eigenen Terminal."""
        vorher = self.go_vorab_stand()
        with self.als(agent):
            self.nein(planung.go_vorab_mensch("gruender", self.p, "Seiten der Planung vorab freigegeben"), "nur_mensch_im_eigenen_terminal")
        self.assertEqual(self.go_vorab_stand(), vorher)

    def zeile_1_8_schritte(self):
        """Go vorab durch Gruender, dazu ein go-Schritt, den der Stab angelegt hat, und einer mit vermerktem Einwand des Stabs. Liefert (vom Stab, nach Einwand)."""
        self.ok(self.go_vorab())
        vom_stab = self.ok(self.go_anlegen(agent=test_go.STAB, zweck="Go für die Seite des Stabs", paket=self.paket(self.story, "stab", "<h1>Stab</h1>\n")))["id"]
        befund = self.ok(self.go_anlegen(zweck="Go für die Seite mit Befund", paket=self.paket(self.story, "befund", "<h1>Befund</h1>\n")))["id"]
        self.ok(self.vermerk(befund, ergebnis="einwand", notiz="Seite nennt eine Person ohne Zustimmung"))
        # Das bestehende Gate der Zeile 1.8 für den Stab: Diese beiden Schritte gibt nur Gruender frei.
        self.nein(self.vermerk(vom_stab), "go_selbst_angelegt")
        self.nein(self.vermerk(befund), "go_pruefung_vorhanden")
        return vom_stab, befund

    def go_pruefungen(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM go_pruefungen").fetchone()[0]

    def test_mitwirkend_k2_zeilen_1_5_bis_1_8(self):
        """S-605 k1, Teil k2-Z1.5-1.8: Je Zeile 1.5, 1.7 und 1.8 wird ein mitwirkender T-UT mit dem Code des bestehenden Gates verweigert. Der Außenschritt
        bleibt auf anfrage, es entsteht kein Go und kein Go vorab. Die Tore bleiben nur Gründer im Terminal: Gruender kommt danach durch."""
        self.mitwirkend()
        ohne_vorab = self.ok(self.go_anlegen())["id"]
        # 1.5: go-Schritt ohne Go vorab beginnen
        self.assertFalse(self.go_vorab_stand()[2])
        self.tore_verweigert(MITWIRKEND, ohne_vorab)
        # 1.7: Go vorab setzen
        self.go_vorab_verweigert(MITWIRKEND)
        go_vorab, _, gilt = self.go_vorab_stand()
        self.assertEqual((go_vorab == "erteilt", gilt), (False, False), "kein planung.go_vorab")
        # 1.8: Go für einen vom Stab angelegten Schritt und Entscheid nach Einwand
        vom_stab, befund = self.zeile_1_8_schritte()
        for kennung in (vom_stab, befund, ohne_vorab):  # auch unter dem Go vorab bekommt der mitwirkende T-UT kein Tor
            self.tore_verweigert(MITWIRKEND, kennung)
        self.assertEqual(self.go_pruefungen(), 1, "nur der Einwand des Stabs, kein Vermerk des T-UT")
        self.assertEqual(self.zeile(befund)["go_pruefung"], "GP-1")
        # Die Tore gehören weiter Gruender im Terminal
        for kennung in (vom_stab, befund):
            self.assertEqual(self.go(kennung)["go"]["von"], "gruender")
            self.assertEqual(self.gilt(kennung), (True, ""))

    def test_mitwirkend_k4_uebertragen(self):
        """S-605 k1, Teil k4-uebertragen: Ein mitwirkender T-UT kann am Browser-Arbeitsplatz weder ablegen noch abschließen, es gibt kein Verb uebertragen,
        und das Recht des Agenten bleibt gleich."""
        vorher_recht = self.rechte(MITWIRKEND)
        self.mitwirkend()
        self.assertEqual(self.rechte(MITWIRKEND), vorher_recht, "die Rolle ändert weder Profil noch Recht")
        self.ablage()
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        summe = self.zeile(kennung)["go_sha256"]
        vorher = self.arbeitsplatz_stand(kennung)
        with self.als(MITWIRKEND):
            self.nein(aussen.ablegen_mensch("gruender", kennung), "nur_mensch_im_eigenen_terminal")
            self.nein(aussen.abschliessen_arbeitsplatz(kennung, summe, "ab" * 64), "arbeitsplatz_nicht_im_lauf")
            self.nein(aussen.abschliessen_mensch("gruender", kennung, notiz="übertragen"), "nur_mensch_im_eigenen_terminal")
            self.nein(aussen.arbeitsplatz_erteilen_mensch("gruender", "ab" * 32), "nur_mensch_im_eigenen_terminal")
        self.assertEqual(self.arbeitsplatz_stand(kennung), vorher, "nichts abgelegt, nichts abgeschlossen, kein Schlüssel")
        self.ok(self.mensch(aussen.ablegen_mensch, "gruender", kennung))  # Gruender legt ab: Die Weigerung hing an der Rolle des Menschen, nicht am Schritt
        with self.als(MITWIRKEND):
            self.nein(aussen.abschliessen_arbeitsplatz(kennung, summe, "ab" * 64), "arbeitsplatz_nicht_im_lauf")
        self.assertEqual(self.zeile(kennung)["status"], "in_arbeit")
        self.assertEqual(self.uebertragen_verben(), [], "kein Verb uebertragen")
        self.assertEqual(self.rechte(MITWIRKEND), vorher_recht)
        self.assertTrue(vorher_recht[1], "das Recht zu ziehen bleibt am Agenten")

    def arbeitsplatz_stand(self, kennung):
        with kern.lesen() as db:
            return (self.zeile(kennung), db.execute("SELECT COUNT(*) FROM go_ablagen").fetchone()[0],
                    db.execute("SELECT COUNT(*) FROM aussenschritte").fetchone()[0], aussen._register())

    def uebertragen_verben(self):
        """Jede Stelle, an der ein Verb uebertragen stünde: alle Befehle der CLI `./firma` auf jeder Ebene (Oberbefehle und Unterbefehle, als Pfad mit Punkt,
        etwa `aussen.arbeitsplatz-abschliessen`), die Handlungen der Tabelle E-16 in `handlung_weg` (CLI, intern, Aufrufstellen), Werkzeuge der Außenschritte,
        Positivliste aller Plattformen, Funktionen des Moduls aussen."""
        cli_verben = list(cli_befehle(cli._parser()))
        for verb in ("aussen", "aussen.arbeitsplatz-abschliessen", "planung.go-vorab", "dauerauftrag.erteilen"):
            self.assertIn(verb, cli_verben, "die Suche trifft Ober- und Unterbefehle der ganzen CLI")
        weg_verben = [*(n for z in handlung_weg.E16 for n in (*z["cli"], *z["intern"])), *handlung_weg.AUFRUFSTELLEN]
        self.assertIn("aussen.ablegen", weg_verben, "die Suche trifft die Handlungen in handlung_weg")
        namen = [*cli_verben, *weg_verben, *(f.__name__ for f in aussen.WERKZEUGE),
                 *(n for liste in json.loads(POSITIVLISTE.read_text(encoding="utf-8"))["plattformen"].values() for n in liste),
                 *(n for n in vars(aussen) if callable(vars(aussen)[n]))]
        return sorted({n for n in namen if "uebertrag" in n.casefold() or "übertrag" in n.casefold()})

    def test_s605_bauend_an_denselben_toren_ebenso_verweigert(self):
        """Die Rolle gibt kein Tor und nimmt keins: Der bauende und der mitwirkende T-UT werden an 1.5, 1.7 und 1.8 mit denselben Codes verweigert."""
        self.mitwirkend()
        ohne_vorab = self.ok(self.go_anlegen())["id"]
        self.assertEqual(self.tore_verweigert(MITWIRKEND, ohne_vorab), self.tore_verweigert(BAUEND, ohne_vorab))
        for agent in (MITWIRKEND, BAUEND):
            with self.subTest(agent=agent):
                self.go_vorab_verweigert(agent)
        vom_stab, befund = self.zeile_1_8_schritte()
        for kennung in (vom_stab, befund):
            self.assertEqual(self.tore_verweigert(MITWIRKEND, kennung), self.tore_verweigert(BAUEND, kennung))
        self.assertEqual(self.go_pruefungen(), 1)

    def test_s605_negativ_mitwirkend_mit_claim_bekommt_kein_tor(self):
        """Auch ein mitwirkender T-UT, der einen Claim aus der Zeit als bauender hält, bekommt an keinem Go-Tor etwas (der Claim gibt kein Go-Recht)."""
        story, _ = self.story_gezogen(MITWIRKEND, self.story)
        self.mitwirkend()
        self.assertEqual(self.eintrag(story)["claim_agent"], MITWIRKEND)
        kennung = self.ok(self.go_anlegen())["id"]
        self.tore_verweigert(MITWIRKEND, kennung)
        self.go_vorab_verweigert(MITWIRKEND)
        self.assertNotEqual(self.go_vorab_stand()[0], "erteilt")

    def test_s605_negativ_suche_nach_uebertragen_findet_ein_solches_verb(self):
        """Die Suche in `uebertragen_verben` ist nicht leer gebaut: Ein Werkzeug oder Unterbefehl dieses Namens würde gefunden."""
        def aussenschritt_uebertragen(aussenschritt_id: str):
            return aussenschritt_id
        with mock.patch.object(aussen, "WERKZEUGE", [*aussen.WERKZEUGE, aussenschritt_uebertragen]):
            self.assertEqual(self.uebertragen_verben(), ["aussenschritt_uebertragen"])

    def cli_mit(self, *pfad):
        """`cli._parser` mit einem zusätzlichen Befehl: ein Glied ist ein neuer Oberbefehl, zwei Glieder ein neues Verb (`aktion`) des genannten Oberbefehls."""
        original = cli._parser

        def parser():
            p = original()
            if len(pfad) == 1:
                unterbefehle(p).add_parser(pfad[0])
            else:
                aktion = next(a for a in unterbefehle(p).choices[pfad[0]]._actions if a.dest == "aktion")
                aktion.choices = [*aktion.choices, pfad[1]]
            return p
        return mock.patch.object(cli, "_parser", parser)

    def test_s605_befund_suche_findet_oberbefehl_uebertragen(self):
        """Befund 1: Ein Oberbefehl `./firma uebertragen` wird gefunden (bisher las die Suche nur die Unterbefehle von `aussen`)."""
        with self.cli_mit("uebertragen"):
            self.assertEqual(self.uebertragen_verben(), ["uebertragen"])

    def test_s605_befund_suche_findet_unterbefehl_ausserhalb_von_aussen(self):
        """Befund 1: Ein Unterbefehl uebertragen unter einem anderen Oberbefehl als `aussen` wird gefunden."""
        with self.cli_mit("planung", "uebertragen"):
            self.assertEqual(self.uebertragen_verben(), ["planung.uebertragen"])

    def test_s605_befund_suche_findet_handlung_uebertragen_in_handlung_weg(self):
        """Befund 1: Eine Handlung uebertragen in der Tabelle E-16 (Spalte cli oder intern) oder als Aufrufstelle in `handlung_weg` wird gefunden."""
        zeile = handlung_weg._zeile("E16-99", handlung_weg.NUR_TERMINAL, False, cli=("arbeitsplatz.uebertragen",), intern=("aussen.uebertragen.go",),
                                    vollmacht=False)
        with mock.patch.object(handlung_weg, "E16", (*handlung_weg.E16, zeile)):
            self.assertEqual(self.uebertragen_verben(), ["arbeitsplatz.uebertragen", "aussen.uebertragen.go"])
        with mock.patch.dict(handlung_weg.AUFRUFSTELLEN, {"aussen:uebertragen_mensch": None}):
            self.assertEqual(self.uebertragen_verben(), ["aussen:uebertragen_mensch"])


# --- S-606 (Z-40 k15, Träger k13-Hindernis Teil C-E3; nach G-57 und k13-Hindernis Teil C-E1) ------------------------------------------------------------

class MitwirkendK13Hindernis(Basis):
    """S-606: `mitwirkend` gilt am Hindernis, Lesart (b) ohne neues Recht (E1 des Gründers 03.12.). Am Hindernis wirkt nur der Bauende: Ein offenes Ticket
    (`tickets.hindernis`, S-577) zieht und weckt keinen Mitwirkenden, und nach seinem Ende bekommt die Story nur ein bauender T-UT; die Rolle ändert das
    Hindernis nicht. Ein mitwirkender T-UT gibt keine Rückgabe der Art infra (`backlog.zurueckgeben` verweigert `nur_bauend`, auch als Halter des Claims, vor
    jedem Schreiben) und legt kein Ticket an (es gibt keinen Weg). Nach dem Ende eines Hindernisses aus S-467 weckt der Takt keinen Mitwirkenden, auch nicht als
    eingetragenen `bauend` (S-468). Stub-Ebene: `takt.faellige_arbeit` liest nur, die Rückgaben sind direkte Aufrufe ohne Modell."""

    def setUp(self):
        super().setUp()
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)

    rolle = MitwirkendK9.rolle

    def arbeit(self):
        """(Arbeit als (Art, Agent), Gründe der Übersprünge) an der Story."""
        arbeit, uebersprungen = takt.faellige_arbeit()
        return ([(a["art"], a["agent"]) for a in arbeit if a["gegenstand"] == self.sid],
                [u["grund"] for u in uebersprungen if u.get("gegenstand") == self.sid])

    def ticket(self, status="offen"):
        """Ein Ticket der Story als Zeile der Fixture (angelegt wird es sonst nur von der Plattform, `tickets.anlegen_intern`)."""
        jetzt = kern.jetzt_iso()
        with kern.transaktion() as db:
            db.execute("INSERT INTO tickets (id, schluessel, planung, story, team, luecke, art, klasse, bearbeiter, frist, faellig, kriterium, erwartet, nach, vor, "
                       "code, status, anfragend, erstellt) VALUES ('TK-906', ?, ?, ?, 'A1', 'netz', 'recht', 'normal', 'q2-referent-1', 10, ?, '', 'Zugang', '', "
                       "'', 'k13', ?, 'a1-po', ?)", (f"{self.sid}:netz", self.p, self.sid, jetzt, status, jetzt))
        return "TK-906"

    def ticket_schliessen(self, kennung):
        with kern.transaktion() as db:
            db.execute("UPDATE tickets SET status = 'geschlossen', geschlossen = ?, ausgang = 'erledigt' WHERE id = ?", (kern.jetzt_iso(), kennung))

    def hindernis(self):
        with kern.lesen() as db:
            return tickets.hindernis(db, self.sid)

    def werkzeug_schritt(self, agent):
        with self.als(agent):
            return self.ok(aussen.aussenschritt_anlegen("werkzeug", self.sid, "Zugang herstellen", "Zugang", wirkung="keine"))["id"]

    def infra(self, agent):
        with self.als(agent):
            return backlog.zurueckgeben(self.sid, "Zugang fehlt", art="infra", ursache="infrastruktur")

    def stand(self):
        """Was ein Mitwirkender nicht ändern darf: Status, Claim, Runde, Hindernisse, Rückgaben und Marken der Rotation der Story."""
        zeile = self.zeile()
        with kern.lesen() as db:
            hindernisse = db.execute("SELECT COUNT(*) FROM hindernisse WHERE story = ?", (self.sid,)).fetchone()[0]
            rueckgaben = db.execute("SELECT COUNT(*) FROM rueckgaben WHERE eintrag = ?", (self.sid,)).fetchone()[0]
            marken = db.execute("SELECT COUNT(*) FROM takt_versuche WHERE schluessel LIKE ?", (f"rueckgabe:{self.sid}:%",)).fetchone()[0]
        return (zeile["status"], zeile["claim_agent"], zeile["claim_ablauf"], zeile["runde"], zeile["geaendert"], hindernisse, rueckgaben, marken)

    def test_mitwirkend_k13_hindernis(self):
        """k1 (k13-Hindernis Teil C-E3): `mitwirkend` gilt am Hindernis. (1) Offenes Ticket: kein Mitwirkender wird gezogen oder geweckt, die Rolle ändert das
        Hindernis nicht. (2) Ticket geschlossen: nur ein bauender T-UT zieht und wird geweckt. (3) Ein mitwirkender Halter meldet kein Hindernis (infra), der
        bauende schon. (4) Nach dem Ende des Hindernisses weckt der Takt nur einen bauenden, nie den mitwirkenden, auch nicht als eingetragenen `bauend`."""
        kennung = self.ticket()
        ohne_rolle = self.hindernis()
        self.assertEqual(ohne_rolle, {"art": "ticket", "bezug": kennung})
        self.rolle({"a1-autor-1": "mitwirkend"})
        self.assertEqual(self.hindernis(), ohne_rolle, "die Rolle ändert das Hindernis nicht")
        geweckt, _ = self.arbeit()
        self.assertNotIn("a1-autor-1", {a for _, a in geweckt}, "offenes Ticket: kein Mitwirkender geweckt")
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(self.sid), "nur_bauend")
        self.assertEqual((self.zeile()["status"], self.zeile()["claim_agent"]), ("bereit", None))

        self.ticket_schliessen(kennung)
        self.assertEqual(self.hindernis(), {})
        self.assertEqual(self.arbeit()[0], [("umsetzung", "a1-autor-2")], "nach dem Ticket: geweckt wird nur der bauende")
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(self.sid), "nur_bauend")
        with self.als("a1-autor-2"):
            self.ok(backlog.ziehen(self.sid))
        self.assertEqual(self.zeile()["claim_agent"], "a1-autor-2")

        schritt = self.werkzeug_schritt("a1-autor-2")
        self.rolle({"a1-autor-1": "mitwirkend", "a1-autor-2": "mitwirkend"})
        vorher = self.stand()
        antwort = self.nein(self.infra("a1-autor-2"), "nur_bauend")
        self.assertEqual(antwort["daten"]["rolle"], "mitwirkend")
        self.assertEqual(self.stand(), vorher, "der mitwirkende Halter meldet kein Hindernis")
        self.rolle({"a1-autor-2": "bauend"})
        self.assertEqual(self.ok(self.infra("a1-autor-2"))["status"], "blockiert", "der bauende meldet es")

        self.besetzen("a1-autor-1")  # eingetragen, aber mitwirkend
        self.abschliessen(schritt)
        (reaktion,) = takt_durchgang()
        self.assertEqual((reaktion["reaktion"], reaktion["bauend"]), ("bereit", ""), "der Mitwirkende ist nicht der Bauende")
        self.assertEqual(self.arbeit()[0], [("umsetzung", "a1-autor-2")], "nach dem Hindernis: geweckt wird nur der bauende")
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(self.sid), "nur_bauend")
        self.assertEqual(self.zeile()["status"], "bereit")

    def test_s606_negativ_mitwirkender_halter_keine_infra_rueckgabe(self):
        """Hält ein T-UT den Claim und ist inzwischen mitwirkend, verweigert die Rückgabe der Art infra `nur_bauend`, auch mit belegtem Hindernis. Status,
        Claim, Runde und Rotation bleiben, es entsteht weder Hindernis noch Rückgabe noch Nachweis. Ohne art infra gibt er zurück wie bisher."""
        self.story_gezogen("a1-autor-1", self.sid)
        self.werkzeug_schritt("a1-autor-1")
        self.rolle({"a1-autor-1": "mitwirkend"})
        vorher, kette = self.stand(), len(self.kette())
        antwort = self.nein(self.infra("a1-autor-1"), "nur_bauend")
        self.assertEqual((antwort["daten"]["rolle"], antwort["daten"]["art"]), ("mitwirkend", "infra"))
        self.assertIn("ersatz", antwort["daten"])
        self.assertEqual(self.stand(), vorher)
        self.assertEqual([e["ergebnis"] for e in self.kette()[kette:] if e["art"] == "backlog.zurueckgeben"], ["REFUSED"], "nur die Weigerung steht in der Kette")
        with self.als("a1-autor-1"):
            daten = self.ok(backlog.zurueckgeben(self.sid, "Ich wirke nur mit", art="sonstiges", ursache="umfang"))
        self.assertEqual(daten["status"], "zurueck", "die gewöhnliche Rückgabe bleibt")

    def test_s606_negativ_ungueltige_rolle_keine_infra_rueckgabe(self):
        """Im Zweifel nicht: Ein anderer Wert als `bauend` meldet kein Hindernis (wie `vergabe.baut`)."""
        self.story_gezogen("a1-autor-1", self.sid)
        self.werkzeug_schritt("a1-autor-1")
        for wert in ("Mitwirkend", "", "pruefend"):
            with self.subTest(wert=wert):
                self.rolle({"a1-autor-1": wert})
                vorher = self.stand()
                self.nein(self.infra("a1-autor-1"), "nur_bauend")
                self.assertEqual(self.stand(), vorher)

    def test_s606_negativ_mitwirkender_ohne_claim_keine_infra_rueckgabe(self):
        """Ein mitwirkender T-UT ohne Claim gibt keine Rückgabe, auch nicht der Art infra (Weigerung wie bei jedem Nicht-Halter)."""
        self.story_gezogen("a1-autor-2", self.sid)
        self.werkzeug_schritt("a1-autor-2")
        self.rolle({"a1-autor-1": "mitwirkend"})
        vorher = self.stand()
        self.nein(self.infra("a1-autor-1"), "rueckgabe_nicht_erlaubt")
        self.assertEqual(self.stand(), vorher)

    def test_s606_bauender_halter_meldet_wie_bisher(self):
        """Gegenprobe: Der bauende Halter (ohne Feld oder `bauend`) blockiert mit belegtem Hindernis wie in S-467; T-PO und T-AM bleiben unberührt."""
        self.story_gezogen("a1-autor-1", self.sid)
        schritt = self.werkzeug_schritt("a1-autor-1")
        self.rolle({"a1-autor-2": "mitwirkend"})
        daten = self.ok(self.infra("a1-autor-1"))
        self.assertEqual((daten["status"], daten["hindernis"]["kennung"]), ("blockiert", schritt))

    def test_s606_negativ_kein_weg_zum_ticket(self):
        """Ein mitwirkender T-UT legt kein Ticket an: Kein Werkzeug der Positivliste legt eines an, die Ticketverben (S-569) nehmen nur ein bestehendes, und
        das Anlegen (`anlegen_intern`, `anlegen_erkannt`) ist kein Werkzeug. Nach seinen Aufrufen gibt es kein Ticket an der Story."""
        positivliste = json.loads((Path(kern.__file__).resolve().parents[1] / "model" / "werkzeug_positivliste.json").read_text(encoding="utf-8"))
        alle = {w for liste in positivliste["plattformen"].values() for w in liste}
        verben = {f.__name__ for f in tickets.WERKZEUGE}
        self.assertEqual({w for w in alle if "ticket" in w}, verben)
        self.assertFalse({"ticket_anlegen", "anlegen_intern", "anlegen_erkannt"} & alle)
        self.assertFalse(any("anlegen" in name for name in verben))
        self.story_gezogen("a1-autor-1", self.sid)
        self.werkzeug_schritt("a1-autor-1")
        self.rolle({"a1-autor-1": "mitwirkend"})
        self.nein(self.infra("a1-autor-1"), "nur_bauend")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tickets WHERE story = ?", (self.sid,)).fetchone()[0], 0)
        self.assertEqual(self.hindernis(), {})

    def test_s606_negativ_mitwirkender_aendert_den_zustand_nicht(self):
        """Ist an der Story nur ein Mitwirkender beteiligt (das Team hat nur mitwirkende T-UT), bleiben Status, Claim und Runde, mit offenem Ticket und nach
        seinem Ende: Er zieht nicht, wird nicht geweckt und gibt nicht zurück."""
        kennung = self.ticket()
        self.rolle({"a1-autor-1": "mitwirkend", "a1-autor-2": "mitwirkend"})
        vorher = self.stand()
        for offen in (True, False):
            with self.subTest(ticket_offen=offen):
                if not offen:
                    self.ticket_schliessen(kennung)
                arbeit, gruende = self.arbeit()
                self.assertEqual(arbeit, [])
                self.assertIn("kein_freier_ut", gruende)
                for agent in ("a1-autor-1", "a1-autor-2"):
                    with self.als(agent):
                        self.nein(backlog.ziehen(self.sid), "nur_bauend")
                        self.nein(backlog.zurueckgeben(self.sid, "x", art="infra", ursache="infrastruktur"), "rueckgabe_nicht_erlaubt")
                self.assertEqual(self.stand(), vorher)
        self.rolle({"a1-autor-1": "bauend"})
        self.story_gezogen("a1-autor-1", self.sid)
        self.werkzeug_schritt("a1-autor-1")
        self.rolle({"a1-autor-1": "mitwirkend"})
        vorher = self.stand()
        self.assertEqual(vorher[:2], ("gezogen", "a1-autor-1"))
        with self.als("a1-autor-1"):
            self.nein(backlog.zurueckgeben(self.sid, "x", art="infra", ursache="infrastruktur"), "nur_bauend")
        self.assertEqual(self.stand(), vorher, "auch als Halter des Claims ändert der Mitwirkende den Zustand nicht")

    # --- Nachbesserung S-606 ---------------------------------------------------------------------------------------------------------------------------

    def aussenschritte(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT id, art, status, von FROM aussenschritte WHERE bezug = ? ORDER BY rowid", (self.sid,))]

    def test_s606_befund_mitwirkender_halter_legt_keinen_werkzeug_schritt_an(self):
        """Befund 1: Ein offener werkzeug-Schritt an der Story ist der Beleg eines Hindernisses (`backlog.hindernis_belegt`, Fall a) und lässt die Story warten.
        Den legt ein mitwirkender Halter des Claims nicht an (`nur_bauend`, vor jedem Schreiben): Es entsteht kein Schritt, die Story wartet nicht, und eine
        infra-Rückgabe des T-PO danach findet kein Hindernis (infra_unbelegt statt blockiert). Der bauende Halter legt ihn an wie bisher."""
        self.story_gezogen("a1-autor-1", self.sid)
        self.rolle({"a1-autor-1": "mitwirkend"})
        vorher, schritte = self.stand(), self.aussenschritte()
        with self.als("a1-autor-1"):
            antwort = self.nein(aussen.aussenschritt_anlegen("werkzeug", self.sid, "Zugang herstellen", "Zugang", wirkung="keine"), "nur_bauend")
        self.assertEqual((antwort["daten"]["rolle"], antwort["daten"]["art"]), ("mitwirkend", "werkzeug"))
        self.assertIn("ersatz", antwort["daten"])
        self.assertEqual(self.aussenschritte(), schritte, "kein Beleg eines Hindernisses")
        self.assertEqual(self.stand(), vorher)
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (self.sid,)).fetchone()
            self.assertEqual(backlog.wartet(db, zeile), {}, "die Story wartet nicht")
            self.assertIsNone(backlog.hindernis_belegt(db, zeile, ""))
        with self.als("a1-po"):
            daten = self.ok(backlog.zurueckgeben(self.sid, "Zugang fehlt", art="infra", ursache="infrastruktur"))
        self.assertEqual((daten["status"], daten["infra"]), ("zurueck", backlog.INFRA_UNBELEGT), "ohne Beleg blockiert der T-PO nicht")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM hindernisse WHERE story = ?", (self.sid,)).fetchone()[0], 0)

    def test_s606_bauender_halter_legt_werkzeug_schritt_an(self):
        """Gegenprobe zu Befund 1: Der bauende Halter (`tut_rolle: bauend`, daneben ein mitwirkender) legt den werkzeug-Schritt an, und die infra-Rückgabe des T-PO
        blockiert die Story damit wie in S-467."""
        self.story_gezogen("a1-autor-1", self.sid)
        self.rolle({"a1-autor-1": "bauend", "a1-autor-2": "mitwirkend"})
        schritt = self.werkzeug_schritt("a1-autor-1")
        with self.als("a1-po"):
            daten = self.ok(backlog.zurueckgeben(self.sid, "Zugang fehlt", art="infra", ursache="infrastruktur"))
        self.assertEqual((daten["status"], daten["hindernis"]["kennung"]), ("blockiert", schritt))

    def test_s606_befund_ungueltige_rolle_legt_keinen_werkzeug_schritt_an(self):
        """Befund 1, im Zweifel nicht: Ein anderer Wert als `bauend` legt keinen werkzeug-Schritt an (wie `vergabe.baut`)."""
        self.story_gezogen("a1-autor-1", self.sid)
        for wert in ("Mitwirkend", "", "pruefend"):
            with self.subTest(wert=wert):
                self.rolle({"a1-autor-1": wert})
                with self.als("a1-autor-1"):
                    self.nein(aussen.aussenschritt_anlegen("werkzeug", self.sid, "Zugang herstellen", "Zugang", wirkung="keine"), "nur_bauend")
                self.assertEqual(self.aussenschritte(), [])

    def test_s606_befund_werkzeugschema_nennt_nur_bauend(self):
        """Befund 2: Das Schema, das Agenten sehen, kündigt die Weigerungen an: `zurueckgeben` bei art infra und `aussenschritt_anlegen` bei art werkzeug nur
        für den bauenden T-UT, mit dem Code nur_bauend."""
        for funktion in (backlog.zurueckgeben, aussen.aussenschritt_anlegen):
            with self.subTest(werkzeug=funktion.werkzeug["name"]):
                text = funktion.werkzeug["description"]
                self.assertIn("nur_bauend", text)
                self.assertIn("S-606", text)
        self.assertIn("art infra gibt ein T-UT nur als bauender", backlog.zurueckgeben.werkzeug["description"])
        self.assertIn("art werkzeug nur als bauender", aussen.aussenschritt_anlegen.werkzeug["description"])
