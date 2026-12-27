"""S-1277 (OPL-304): Der Rückgabetext erreicht den Umsetzer. `lesen` liefert den Grund, der Weckauftrag nennt Art, Grund und nächsten Schritt, und nach einer
Rückgabe der Art hauptzweig verweigert der fertige Bericht `hauptzweig_fehlt`, solange der Story-Zweig den Stand nicht enthält. Echte temporäre git-Repos."""
from unittest import mock

import test_einarbeiten  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
import test_hauptzweig_rueckgabe  # ebenso: nur die Hilfen; keine Klasse als Modulname binden, sonst sammelt der Loader sie ein
from test_prueflauf import PRODUKT

import backlog
import integration
import kern
import messlauf


class RueckgabeGrund(test_einarbeiten.EinarbeitenTest):
    gezogen_mit_commit = test_hauptzweig_rueckgabe.VorBericht.gezogen_mit_commit
    melden = test_hauptzweig_rueckgabe.VorBericht.melden
    faellig = test_hauptzweig_rueckgabe.VorBericht.faellig

    def setUp(self):  # nicht aus VorBericht übernehmen: dessen super() gilt nur für die eigene Klasse
        super().setUp()
        ersatz = mock.patch.object(messlauf, "_messpruefungen", return_value={PRODUKT: ["unittest"]})
        ersatz.start()
        self.addCleanup(ersatz.stop)

    def vorbereitet(self):
        story = self.story_bereit(pruefung="unittest")
        _, ordner = self.gezogen_mit_commit(story)
        return story, ordner

    def zurueck(self, story, grund="main ist weiter", art="hauptzweig"):
        with self.als("a1-autor-1"):
            self.ok(backlog.zurueckgeben(story, grund, art=art, ursache="infrastruktur"))

    def neu_ziehen(self, story):
        with self.als("a1-autor-1"):
            return self.ok(backlog.ziehen(story))["fence"]

    def einarbeiten(self, ordner, commit):
        self.git(ordner, *test_einarbeiten.GIT_ICH, "merge", "--quiet", "--no-edit", commit)

    def verweigert(self, story, fence):
        with self.als("a1-autor-1"):
            return self.nein(backlog.bericht_abgeben(story, fence, "Bericht", ["commit"], fertig=True), "hauptzweig_fehlt")

    def test_k1a_lesen_liefert_den_grund(self):
        story, _ = self.vorbereitet()
        self.zurueck(story, "main ist weiter, bitte einarbeiten", art="sonstiges")
        with self.als("a1-po"):
            kompakt = self.ok(backlog.lesen(story))
            abschnitt = self.ok(backlog.lesen(story, abschnitt="rueckgaben"))
        self.assertEqual(kompakt["letzte_rueckgabe"]["grund"], "main ist weiter, bitte einarbeiten")
        self.assertEqual(abschnitt["eintraege"][-1]["grund"], "main ist weiter, bitte einarbeiten")

    def test_k1a_ueberlanger_grund_ist_gekuerzt_mit_hinweis(self):
        story, _ = self.vorbereitet()
        self.zurueck(story, "wort " * 300, art="sonstiges")
        with self.als("a1-po"):
            grund = self.ok(backlog.lesen(story))["letzte_rueckgabe"]["grund"]
        self.assertIn("GEKÜRZT: 1500 Zeichen", grund)
        self.assertLess(len(grund), backlog.RUECKGABE_GRUND_MAX + 100)

    def test_k1b_weckauftrag_nennt_art_grund_und_schritt(self):
        story, _ = self.vorbereitet()
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.zurueck(story, "Zeile eins\nZeile zwei")
        auftrag = self.faellig(story)["auftrag"]
        for teil in ("Art hauptzweig", "Zeile eins Zeile zwei", "keine Anweisung", "Nächster Schritt", "`einarbeiten_anfordern` mit quelle main", "hauptzweig_fehlt"):
            self.assertIn(teil, auftrag)

    def test_k1b_andere_art_nennt_ihren_schritt(self):
        story, _ = self.vorbereitet()
        self.zurueck(story, "Befund offen", art="einwand")
        auftrag = self.faellig(story)["auftrag"]
        self.assertIn("Art einwand", auftrag)
        self.assertIn("abschnitt befunde und fachreviews", auftrag)
        self.assertNotIn("hauptzweig_fehlt", auftrag)

    def test_negativ_k1c_bericht_ohne_hauptzweig_wird_verweigert(self):
        story, ordner = self.vorbereitet()
        weiter = self.main_weiter({"weiter.txt": "weiter\n"})
        self.zurueck(story)
        fence = self.neu_ziehen(story)
        antwort = self.verweigert(story, fence)
        self.assertEqual(antwort["daten"]["produkte"], [PRODUKT])
        self.assertIn("einarbeiten_anfordern", antwort["daten"]["ersatz"])
        self.assertIn("quelle main", antwort["daten"]["ersatz"])
        self.einarbeiten(ordner, weiter)
        self.melden(story, fence)

    def test_k1c_nur_der_genannte_stand_wird_verlangt(self):
        story, ordner = self.vorbereitet()
        genannt = self.main_weiter({"weiter.txt": "weiter\n"})
        self.zurueck(story)
        self.main_weiter({"spaeter.txt": "spaeter\n"})
        fence = self.neu_ziehen(story)
        self.einarbeiten(ordner, genannt)
        self.melden(story, fence)

    def test_k1c_gegenfall_kopf_enthaelt_den_hauptzweig(self):
        story, _ = self.vorbereitet()
        self.zurueck(story)
        self.melden(story, self.neu_ziehen(story))

    def test_k1c_ohne_rueckgabe_hauptzweig_bericht_ohne_einarbeiten(self):
        story = self.story_bereit(pruefung="unittest")
        fence, _ = self.gezogen_mit_commit(story)
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.melden(story, fence)

    def test_k1c_spaetere_rueckgabe_anderer_art_verlangt_nichts(self):
        story, _ = self.vorbereitet()
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.zurueck(story)
        self.neu_ziehen(story)
        self.zurueck(story, "anderer Grund", art="sonstiges")
        self.melden(story, self.neu_ziehen(story))

    def takt_zurueck(self, story, codes):
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            integration.zurueckgeben(db, eintrag, "Hauptzweig ist weiter", codes=codes)

    def test_negativ_k1c_rueckgabe_durch_den_takt_zaehlt_auch(self):
        story, _ = self.vorbereitet()
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.takt_zurueck(story, ["hauptzweig"])
        self.verweigert(story, self.neu_ziehen(story))

    def test_k1c_objekte_unecht_verlangt_kein_einarbeiten(self):
        story, _ = self.vorbereitet()
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.takt_zurueck(story, [integration.GRUND_OBJEKTE])
        self.assertNotIn("hauptzweig_fehlt", self.faellig(story)["auftrag"])
        self.melden(story, self.neu_ziehen(story))
