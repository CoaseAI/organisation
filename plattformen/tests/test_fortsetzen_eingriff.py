#!/usr/bin/env python3
"""S-1383 (F-322, OPL-387): Eine vom E-PO ergänzte fehlende Datei in `aendert` ist eine plattformbelegte Ursache für `fortsetzen`.

(a) Ergänzung nach der letzten Rückgabe und Fortsetzung: Ursache `aendert`, das Sparring setzt an der Rundengrenze ohne --an fort.
(b) Ergänzung vor der Rückgabe, andere Datei, andere Felder, schon verbraucht: `fortsetzen_ohne_aenderung`.
(c) Welche Datei fehlte, sagt nur die REFUSED-Zeile der Kette mit Story und Dateien, nie der Freitext.
(d) Rundengrenze, FORTSETZEN_MAX und an_ungueltig wirken unverändert."""
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_prueflauf import GIT_ICH, PRODUKT, PrueflaufTest  # noqa: E402

import backlog  # noqa: E402
import kern  # noqa: E402

AUTOR, EPO = "a1-autor-1", "einheit-a-po"


class Basis(PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.versatz = 0
        echt = kern.jetzt
        uhr = mock.patch.object(kern, "jetzt", lambda: echt() + timedelta(seconds=self.versatz))
        uhr.start()
        self.addCleanup(uhr.stop)
        for schalter in (backlog.FORTSETZEN_SCHALTER, backlog.EINGRIFF_SPERRE_SCHALTER):
            with self.als(None):
                self.ok(backlog.k9_einschalten_mensch("gruender", schalter, "Probe in der Fixture"))

    def spaeter(self):
        """Die Zeitstempel haben Sekunden: Was danach geschieht, liegt sicher später."""
        self.versatz += 2

    def story(self):
        self.produkt()
        story = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET aendert = 'README.md', erzeugt = 'keine', braucht = 'keine' WHERE id = ?", (story,))
        return story

    def zurueck(self, story, grund="geht nicht"):
        self.spaeter()
        with self.als(AUTOR):
            self.ok(backlog.zurueckgeben(story, grund, ursache="bau"))

    def runden(self, story, n):
        for _ in range(n):
            self.spaeter()
            with self.als(AUTOR):
                self.ok(backlog.ziehen(story))
            self.zurueck(story)

    def verweigerter_bericht(self, story):
        """Der T-UT ändert a.txt, das `aendert` nicht nennt; der fertige Bericht verweigert eingriff_nicht_angekuendigt."""
        self.spaeter()
        with self.als(AUTOR):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        (ordner / "a.txt").write_text("A\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", f"Story {story}")
        with self.als(AUTOR):
            self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]), "eingriff_nicht_angekuendigt")

    def angehalten(self):
        story = self.story()
        self.verweigerter_bericht(story)
        self.zurueck(story)
        self.runden(story, backlog.MAX_RUNDEN - 1)
        return story

    def aendern(self, story, wer=EPO, **werte):
        self.spaeter()
        with self.als(wer):
            self.ok(backlog.eintrag_aendern(story, **werte))

    def ursache(self, story):
        with kern.lesen() as db:
            return backlog.ursache_seit_fortsetzung(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())

    def fortsetzen(self, story, an=""):
        self.spaeter()
        with self.als(None):
            return backlog.fortsetzen_mensch("sparring", story, "weiter", an)


class MitBeleg(Basis):
    def test_ergaenzte_datei_traegt_die_fortsetzung(self):
        story = self.angehalten()
        self.nein(self.fortsetzen(story), "fortsetzen_ohne_aenderung")
        self.aendern(story, aendert="README.md, a.txt")
        self.assertEqual(self.ursache(story), "aendert")
        daten = self.ok(self.fortsetzen(story))
        self.assertEqual(daten["halt"], ["runden"])
        self.assertNotIn("an", daten)

    def test_kette_nennt_story_und_dateien(self):
        story = self.story()
        self.verweigerter_bericht(story)
        (zeile,) = [z for z in self.kette() if z["art"] == "backlog.bericht_abgeben" and z["ergebnis"] == "REFUSED"]
        self.assertEqual((zeile["daten"]["grund"], zeile["daten"]["story"], zeile["daten"]["dateien"]),
                         ("eingriff_nicht_angekuendigt", story, [f"{PRODUKT}/a.txt"]))


class OhneBeleg(Basis):
    def verweigert(self, story):
        self.assertEqual(self.ursache(story), "")
        self.nein(self.fortsetzen(story), "fortsetzen_ohne_aenderung")

    def test_ergaenzung_vor_der_rueckgabe(self):
        story = self.story()
        self.verweigerter_bericht(story)
        self.zurueck(story)
        self.aendern(story, aendert="README.md, a.txt")
        self.runden(story, backlog.MAX_RUNDEN - 1)
        self.verweigert(story)

    def test_vor_der_rueckgabe_gedeckt_und_danach_neu_eingetragen(self):
        story = self.story()
        self.verweigerter_bericht(story)
        self.zurueck(story)
        self.aendern(story, aendert="README.md, a.txt")
        self.runden(story, backlog.MAX_RUNDEN - 1)
        self.aendern(story, aendert="README.md")
        self.aendern(story, aendert="README.md, a.txt")
        self.verweigert(story)

    def test_andere_datei(self):
        story = self.angehalten()
        self.aendern(story, aendert="README.md, b.txt")
        self.verweigert(story)

    def test_andere_felder(self):
        story = self.angehalten()
        self.spaeter()
        with kern.transaktion() as db:  # Daten wie eine Änderung des E-PO an einem anderen Feld; die Datei steht dort, `aendert` bleibt
            db.execute("UPDATE eintraege SET erzeugt = 'a.txt' WHERE id = ?", (story,))
            db.execute("INSERT INTO eintrag_aenderungen (id, eintrag, feld, vorher, nachher, von, ts) VALUES (?, ?, 'erzeugt', 'keine', 'a.txt', ?, ?)",
                       (kern.neue_id(db, "EA"), story, EPO, kern.jetzt_iso()))
        self.verweigert(story)

    def test_verbraucht(self):
        story = self.angehalten()
        self.aendern(story, aendert="README.md, a.txt")
        self.ok(self.fortsetzen(story))
        self.runden(story, 1)
        self.verweigert(story)

    def test_freitext_allein_zaehlt_nicht(self):
        story = self.story()
        self.spaeter()
        with self.als(AUTOR):
            self.ok(backlog.ziehen(story))
        self.zurueck(story, f"eingriff_nicht_angekuendigt: {PRODUKT}/a.txt fehlt in aendert")
        self.runden(story, backlog.MAX_RUNDEN - 1)
        self.aendern(story, aendert="README.md, a.txt")
        self.verweigert(story)

    def test_widerruf_s1383(self):
        """Widerrufstest zum Eintrag in `internes Dokument`."""
        story = self.angehalten()
        self.aendern(story, aendert="README.md, a.txt")
        with mock.patch.object(backlog, "_ergaenzte_fehlende_datei", return_value=False):
            self.verweigert(story)


class UebrigeSperren(Basis):
    def test_an_ungueltig_bleibt(self):
        story = self.angehalten()
        self.aendern(story, aendert="README.md, a.txt")
        self.nein(self.fortsetzen(story, an=AUTOR), "an_ungueltig")

    def test_rundengrenze_bleibt(self):
        story = self.story()
        self.verweigerter_bericht(story)
        self.zurueck(story)
        self.aendern(story, aendert="README.md, a.txt")
        self.nein(self.fortsetzen(story), "nicht_angehalten")

    def test_fortsetzen_max_bleibt(self):
        self.assertEqual(backlog.FORTSETZEN_MAX, 2)


if __name__ == "__main__":
    unittest.main()
