"""S-829 (F-236:k1): Nach einem Kriterienwechsel an einer Story startet der Takt beim nächsten Durchgang den Prüflauf neu und setzt die Marke
`prueflauf::<Story>` zurück."""
import unittest
from unittest import mock

from test_prueflauf import PrueflaufTest

import kern
import prueflauf
import takt


class PrueflaufNachKriterienwechsel(PrueflaufTest):
    def pruefen(self, story, ergebnis="gruen"):
        """Prüflauf ohne echte Sandbox (wie `test_einarbeiten.EinarbeitenTest.pruefen`)."""
        with mock.patch.object(prueflauf, "sandbox_art", return_value="seatbelt"), mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True), \
                mock.patch.object(prueflauf, "_laufen", return_value=(ergebnis, "" if ergebnis == "gruen" else "exit 1", "")):
            return self.ok(prueflauf.ausfuehren(story))

    def prueflauf_arbeit(self, story):
        return [a for a in takt.faellige_arbeit()[0] if a["art"] == "prueflauf" and a["gegenstand"] == story]

    def marke(self, story):
        with kern.lesen() as db:
            zeile = db.execute("SELECT zustand, anzahl FROM takt_versuche WHERE schluessel = ?", (f"prueflauf::{story}",)).fetchone()
        return tuple(zeile) if zeile else None

    def kriterium_wechseln(self, story):
        """Neue Fassung von s1 (so legt die Plattform sie nach einem genehmigten Antrag an)."""
        with kern.transaktion() as db:
            alt = dict(db.execute("SELECT * FROM kriterien WHERE eintrag = ? AND schluessel = 's1' ORDER BY version DESC LIMIT 1", (story,)).fetchone())
            alt["version"] += 1
            alt["messbar"] += " Und mehr."
            db.execute(f"INSERT INTO kriterien ({', '.join(alt)}) VALUES ({', '.join('?' * len(alt))})", tuple(alt.values()))
        return alt["version"]

    def test_wechsel_naechster_durchgang_neuer_prueflauf_marke_zurueckgesetzt(self):
        story, _ = self.story_mit_bericht()
        self.pruefen(story)  # grün für Version 1
        self.assertEqual(self.prueflauf_arbeit(story), [], "gegenprobe: grün, nichts fällig")

        # Der alte Stand hat die Marke aufgebraucht: dreimal gezählt.
        alt = {"art": "prueflauf", "agent": "", "gegenstand": story, "zustand": "alt|zustand"}
        for _ in range(takt.MAX_VERSUCHE):
            takt._zaehlen(alt)
        self.assertEqual(self.marke(story), ("alt|zustand", takt.MAX_VERSUCHE))

        version = self.kriterium_wechseln(story)  # Wechsel
        arbeit = self.prueflauf_arbeit(story)  # nächster Durchgang
        self.assertEqual(len(arbeit), 1, "neuer Prüflauf fällig")
        self.assertIn(f"s1@{version}", arbeit[0]["zustand"])
        self.assertNotEqual(arbeit[0]["zustand"], "alt|zustand")

        takt._zaehlen(arbeit[0])  # Marke zurückgesetzt: zählt neu ab 1 mit neuem Zustand
        self.assertEqual(self.marke(story), (arbeit[0]["zustand"], 1))

        self.pruefen(story)  # der neue Prüflauf läuft gegen die neue Fassung
        with kern.lesen() as db:
            versionen = {z[0] for z in db.execute("SELECT version FROM prueflaeufe WHERE story = ?", (story,))}
        self.assertIn(version, versionen)
        self.assertEqual(self.prueflauf_arbeit(story), [])

    def test_steht_nach_rot_max_wechsel_naechster_durchgang_neuer_prueflauf_marke_zurueckgesetzt(self):
        """Befund BF-436: Die Story steht nach ROT_MAX roten Läufen; nach dem Kriterienwechsel prüft der Takt wieder, und die rote Folge beginnt neu."""
        story, _ = self.story_mit_bericht()
        self.setze(story, rote_folge=prueflauf.ROT_MAX - 1)
        self.assertTrue(self.pruefen(story, "rot")["steht"])  # ROT_MAX-ter roter Lauf: steht
        self.assertEqual(self.eintrag(story)["rote_folge"], prueflauf.ROT_MAX)
        steht = self.prueflauf_arbeit(story)
        self.assertEqual(len(steht), 1)
        self.assertTrue(steht[0].get("steht"), "gegenprobe: ohne Wechsel bleibt sie stehen")
        for _ in range(takt.MAX_VERSUCHE):
            takt._zaehlen(steht[0])
        self.assertEqual(self.marke(story), (steht[0]["zustand"], takt.MAX_VERSUCHE))
        self.assertTrue(self.prueflauf_arbeit(story)[0].get("steht"), "gegenprobe: zweiter Durchgang ohne Wechsel steht weiter")

        version = self.kriterium_wechseln(story)  # Wechsel
        arbeit = self.prueflauf_arbeit(story)  # nächster Durchgang
        self.assertEqual(len(arbeit), 1)
        self.assertFalse(arbeit[0].get("steht"), "neuer Prüflauf fällig, nicht mehr stehend")
        self.assertIn(f"s1@{version}", arbeit[0]["zustand"])
        self.assertNotEqual(arbeit[0]["zustand"], steht[0]["zustand"])

        takt._zaehlen(arbeit[0])  # Marke zurückgesetzt
        self.assertEqual(self.marke(story), (arbeit[0]["zustand"], 1))

        daten = self.pruefen(story, "rot")  # neuer Prüflauf gegen die neue Fassung, rote Folge beginnt neu
        with kern.lesen() as db:
            versionen = {z[0] for z in db.execute("SELECT version FROM prueflaeufe WHERE story = ? AND kriterium = 's1'", (story,))}
        self.assertIn(version, versionen)
        self.assertEqual(self.eintrag(story)["rote_folge"], 1)
        self.assertFalse(daten["steht"])

    def test_ohne_wechsel_bleibt_der_zustand_gleich(self):
        story, _ = self.story_mit_bericht()
        erst = self.prueflauf_arbeit(story)
        zweit = self.prueflauf_arbeit(story)
        self.assertEqual([a["zustand"] for a in erst], [a["zustand"] for a in zweit])
        self.assertEqual(len(erst), 1)


if __name__ == "__main__":
    unittest.main()
