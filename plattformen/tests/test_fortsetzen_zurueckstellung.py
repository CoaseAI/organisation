#!/usr/bin/env python3
"""S-1659 (H-37 H2, F-322, OPL-478): Das Aufheben einer Zurückstellung ist eine plattformbelegte Ursache für `fortsetzen`.

(a) Nach der letzten Rückgabe aufgehoben (`resolve.evidence` oder Ende am Fakt durch den Takt): Ursache `zurueckstellung`, das Sparring setzt ohne --an fort.
(b) Noch offen, vor der letzten Fortsetzung oder Rückgabe aufgehoben, nur im Freitext behauptet, wegen Verwerfen geschlossen: `fortsetzen_ohne_aenderung`."""
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_prueflauf import PrueflaufTest  # noqa: E402

import backlog  # noqa: E402
import kern  # noqa: E402
import rahmen  # noqa: E402
import takt  # noqa: E402

AUTOR, STAB = "a1-autor-1", "stabs-agent"


class Basis(PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.versatz = 0
        echt = kern.jetzt
        uhr = mock.patch.object(kern, "jetzt", lambda: echt() + timedelta(seconds=self.versatz))
        uhr.start()
        self.addCleanup(uhr.stop)
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.FORTSETZEN_SCHALTER, "Probe in der Fixture"))
        rahmen.festlegen("mensch:gruender")

    def spaeter(self, sekunden=2):
        """Die Zeitstempel haben Sekunden: Was danach geschieht, liegt sicher später."""
        self.versatz += sekunden

    def zurueck(self, story, grund="geht nicht"):
        self.spaeter()
        with self.als(AUTOR):
            self.ok(backlog.zurueckgeben(story, grund, ursache="bau"))

    def runden(self, story, n, grund="geht nicht"):
        for _ in range(n):
            self.spaeter()
            with self.als(AUTOR):
                self.ok(backlog.ziehen(story))
            self.zurueck(story, grund)

    def angehalten(self, grund="geht nicht"):
        self.produkt()
        story = self.story_bereit()
        self.runden(story, backlog.MAX_RUNDEN, grund)
        return story

    def zurueckstellen(self, story, minuten=2880):
        self.spaeter()
        with self.als(STAB):
            return self.ok(rahmen.verb("defer", story, "warten", kette="K-1", bedingung=kern.in_minuten(minuten)))["id"]

    def aufheben(self, verb):
        """Der Stab schließt das defer mit `resolve.evidence` und einem späteren sauberen Lauf."""
        self.spaeter()
        lauf = f"lauf-{verb}"
        with kern.transaktion() as db:
            db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, "
                       "kosten_usd, is_error, permission_denials) VALUES (?, ?, 'I-1', 'm', '0', '', '', '', '', '', '', ?, ?, 0, 0, 0, 0, '[]')",
                       (lauf, STAB, kern.jetzt_iso(), kern.jetzt_iso()))
        with self.als(STAB):
            self.ok(rahmen.verb("resolve.evidence", verb, "erledigt", nachweis_lauf=lauf))

    def ursache(self, story):
        with kern.lesen() as db:
            return backlog.ursache_seit_fortsetzung(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())

    def fortsetzen(self, story, an=""):
        self.spaeter()
        with self.als(None):
            return backlog.fortsetzen_mensch("sparring", story, "weiter", an)


class MitBeleg(Basis):
    def test_aufgehoben_durch_den_stab_traegt_die_fortsetzung(self):
        story = self.angehalten()
        self.nein(self.fortsetzen(story), "fortsetzen_ohne_aenderung")
        self.aufheben(self.zurueckstellen(story))
        self.assertEqual(self.ursache(story), "zurueckstellung")
        daten = self.ok(self.fortsetzen(story))
        self.assertEqual(daten["halt"], ["runden"])
        self.assertNotIn("an", daten)

    def test_ende_am_fakt_durch_den_takt_traegt_die_fortsetzung(self):
        story = self.angehalten()
        self.zurueckstellen(story, minuten=10)
        self.spaeter(3600)
        with kern.im_kontext(kern.plattform_kontext("takt", herkunft="takt:test")):
            takt._verben_abschliessen(kern.modell())
        self.assertEqual(self.ursache(story), "zurueckstellung")
        self.ok(self.fortsetzen(story))


class OhneBeleg(Basis):
    def verweigert(self, story):
        self.assertEqual(self.ursache(story), "")
        self.nein(self.fortsetzen(story), "fortsetzen_ohne_aenderung")

    def test_noch_offen(self):
        story = self.angehalten()
        self.zurueckstellen(story)
        self.assertEqual(self.ursache(story), "")
        self.nein(self.fortsetzen(story), "zurueckgestellt")

    def test_eine_von_zweien_noch_offen(self):
        story = self.angehalten()
        erste = self.zurueckstellen(story)
        self.zurueckstellen(story)
        self.aufheben(erste)
        self.assertEqual(self.ursache(story), "")

    def test_aufgehoben_vor_der_letzten_fortsetzung(self):
        story = self.angehalten()
        self.aufheben(self.zurueckstellen(story))
        self.ok(self.fortsetzen(story))
        self.assertEqual(self.ursache(story), "", "auch ohne neue Rückgabe zählt nur, was nach der Fortsetzung aufgehoben ist")
        self.runden(story, 1)
        self.verweigert(story)

    def test_stab_oeffnet_sich_das_fortsetzen_nicht_selbst(self):
        """Selbst gesetzt, gleich ob selbst oder vom Takt beendet: in der Stab-Sitzung keine Ursache, für einen anderen schon."""
        story = self.angehalten()
        for ende in ("selbst", "takt"):
            verb = self.zurueckstellen(story, minuten=10)
            if ende == "selbst":
                self.aufheben(verb)
            else:
                self.spaeter(3600)
                with kern.im_kontext(kern.plattform_kontext("takt", herkunft="takt:test")):
                    takt._verben_abschliessen(kern.modell())
            self.spaeter()
            with self.subTest(ende=ende), kern.im_kontext(kern.plattform_kontext("cli", herkunft="sitzung:S-1")), kern.lesen() as db:
                eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
                self.assertEqual(backlog.ursache_seit_fortsetzung(db, eintrag), "")
                with self.assertRaises(kern.Verweigert) as fehler:
                    backlog.aenderung_pruefen(db, eintrag, "")
                self.assertEqual(fehler.exception.grund, "fortsetzen_ohne_aenderung")
            self.assertEqual(self.ursache(story), "zurueckstellung", "für einen anderen ist es eine Ursache")
        self.ok(self.fortsetzen(story))

    def test_aufgehoben_vor_der_letzten_rueckgabe(self):
        self.produkt()
        story = self.story_bereit()
        self.aufheben(self.zurueckstellen(story))
        self.runden(story, backlog.MAX_RUNDEN)
        self.verweigert(story)

    def test_nur_im_freitext_behauptet(self):
        story = self.angehalten("Die Zurückstellung durch den Stab ist aufgehoben (V-1, resolve.evidence)")
        self.verweigert(story)

    def test_wegen_verwerfen_geschlossen_zaehlt_nicht(self):
        story = self.angehalten()
        verb = self.zurueckstellen(story)
        self.spaeter()
        # wie der Takt an einem verworfenen Eintrag: geschlossen, ohne `geweckt`
        with kern.im_kontext(kern.plattform_kontext("takt", herkunft="takt:test")), kern.transaktion() as db:
            db.execute("UPDATE verben SET status = 'geschlossen' WHERE id = ?", (verb,))
            kern.nachweis("takt.verb_geschlossen", {"id": verb, "verb": "defer", "anlass": "verworfen"}, akteur="takt", db=db)
        self.verweigert(story)


if __name__ == "__main__":
    unittest.main()
