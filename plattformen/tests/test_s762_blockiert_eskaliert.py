"""S-762 (RS-11; Nachbesserung A-k21, AS-362, BF-397; H-17, Z-38): Wartezustand blockiert der Storytabelle (1440 min, eskalieren). Nach Ablauf der Frist
sendet der Aufrufer im Betrieb (`takt._wartefrist_auswerten`, je Durchgang des Takts) genau eine Eskalation an die nächste Stelle: `uebergaenge.json` setzt
`story.wartezustaende.blockiert.empfaenger` auf T-PO, `takt._wartefrist_senden` löst die Rolle über `eskalation.empfaenger` zum po_agent des Teams auf und
ruft `eskalation.melden` (escalation.raise, Grund wartefrist, Vorgang `wartefrist:<S-n>:blockiert`). Vor Ablauf nichts; für blockiert kein
`empfaenger_fehlt` mehr, außer das Team hat keinen T-PO. Weitere Stufen nur über `eskalation.weiterstufen` (is_alive.json), keine eigene Staffel.

Die Uhr ist `kern.jetzt`, gestellt im Test (`test_staffel.Uhr`). Der Schalter `wartefrist_auswerten` ist ausgeliefert aus; diese Tests schalten ihn nur in
der Fixture ein (laufzeit/modell.json). Jeder Test ist am Stand vor S-762 rot: Dort steht blockiert auf `offen`, und nach Ablauf steht REFUSED
`empfaenger_fehlt` in der Kette, keine Nachricht und keine Eskalation entsteht.

Dateiname in test_[k-z]*.py (Suite org-plattform-2)."""
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER  # noqa: F401  (setzt sys.path)
from test_wartefrist import ESKALATION, Grundlage

import eskalation
import kern
import takt
import uebergaenge

ZUSTAND = "blockiert"
VORGANG = f"wartefrist:S-1:{ZUSTAND}"


class Blockiert(Grundlage):
    """k1 (neu gefasst) mit eingeschaltetem Schalter (nur in der Fixture)."""

    def setUp(self):
        super().setUp()
        self.schalten({"ein": True})
        self.t_po = kern.modell()["teams"]["A1"]["po_agent"]

    def erwartet(self):
        return [("takt", self.t_po, ESKALATION, VORGANG)]

    def test_s762_vor_ablauf_nichts(self):
        """1439 Minuten in blockiert: in zwei Durchgängen keine Nachricht, keine Marke, kein Nachweis, keine Eskalation. Eine Minute später genau die
        Eskalation an den T-PO (am alten Stand: REFUSED empfaenger_fehlt statt der Nachricht)."""
        self.assertEqual(uebergaenge.laden()["story"]["wartezustaende"][ZUSTAND]["empfaenger"], "T-PO")
        self.eintrag("S-1", status=ZUSTAND, alt=1439)
        for _ in range(2):
            self.durchgang()
        self.assertEqual((self.post(), self.marken(), self.gemeldet(), self.verweigert(), self.eskalationen()), ([], [], [], [], []))
        self.um(1)
        self.durchgang()
        self.assertEqual(self.post(), self.erwartet())

    def test_s762_nach_ablauf_genau_eine_eskalation_an_t_po(self):
        """Nach 1440 Minuten genau eine escalation.raise an den po_agent des Teams (a1-po), auch im zweiten und dritten Durchgang nur diese eine; Grund der
        Eskalation wartefrist; kein REFUSED empfaenger_fehlt."""
        self.assertEqual(self.t_po, "a1-po")
        self.eintrag("S-1", status=ZUSTAND, alt=1440)
        for _ in range(3):
            self.durchgang()
        self.assertEqual(self.post(), self.erwartet())
        self.assertEqual(self.gemeldet(), [("S-1", ZUSTAND, "eskalieren", self.t_po)])
        self.assertEqual(self.verweigert(), [], "für blockiert kein empfaenger_fehlt mehr")
        self.assertEqual(self.eskalationen(), [("S-1", takt.WARTEFRIST_GRUND)])
        self.assertEqual(takt.WARTEFRIST_GRUND, eskalation.WARTEFRIST)
        self.assertEqual(self.marken(), [VORGANG])
        with kern.lesen() as db:
            empfaenger = [z["an"] for z in db.execute("SELECT p.an FROM eskalation_empfaenger p JOIN eskalationen e ON e.id = p.eskalation "
                                                      "WHERE e.gegenstand = 'S-1'")]
        self.assertEqual(empfaenger, [self.t_po], "keine eigene Staffel: nur die erste Stelle, kein E-PO, kein Stab")

    def test_s762_ohne_auswertung_nichts(self):
        """Ist der Aufruf im Takt entfernt (`_wartefrist_auswerten` ersetzt), entsteht nach Ablauf nichts. Mit ihm entsteht die Eskalation an den T-PO."""
        self.eintrag("S-1", status=ZUSTAND, alt=1440)
        with mock.patch.object(takt, "_wartefrist_auswerten", return_value=[]) as entfernt:
            self.durchgang()
        entfernt.assert_called_once()
        self.assertEqual((self.post(), self.marken(), self.gemeldet(), self.verweigert(), self.eskalationen()), ([], [], [], [], []))
        self.durchgang()
        self.assertEqual(self.post(), self.erwartet())

    def test_s762_team_ohne_t_po_refused_einmal(self):
        """Negativtest: Das Team der Story hat keinen T-PO (`eskalation.empfaenger` verweigert empfaenger_unbekannt). Nach Ablauf einmal REFUSED
        empfaenger_fehlt in der Kette, ohne Nachricht und ohne Eskalation, auch im zweiten Durchgang nur einmal. Gegenprobe: S-2 im Team A1 eskaliert an
        den T-PO (am alten Stand: auch S-2 REFUSED)."""
        self.eintrag("S-1", status=ZUSTAND, alt=1440)
        self.sql("UPDATE eintraege SET team = 'X9' WHERE id = 'S-1'")
        with kern.lesen() as db, self.assertRaises(kern.Verweigert) as fehler:
            eskalation.empfaenger(db, "T-PO", "S-1", kern.modell())
        self.assertIn("empfaenger_unbekannt", str(fehler.exception) + repr(fehler.exception.args))
        for _ in range(2):
            self.assertEqual(self.auswerten(), [])
        self.assertEqual((self.post(), self.gemeldet(), self.eskalationen()), ([], [], []))
        self.assertEqual(self.verweigert(), [("S-1", "empfaenger_fehlt")])
        self.eintrag("S-2", status=ZUSTAND, alt=1440)
        self.assertEqual([(g["id"], g["an"]) for g in self.auswerten()], [("S-2", self.t_po)])
        self.assertEqual(self.verweigert(), [("S-1", "empfaenger_fehlt")])

    def test_s762_verlassen_von_blockiert_beendet_anlass(self):
        """Die Eskalation (Grund wartefrist, in ANLASS_GRUENDE) hält, solange die Story blockiert ist, und endet über `eskalation.anlass_beenden`, sobald sie
        den Zustand verlassen hat; die Marke fällt im nächsten Durchgang. Am alten Stand gibt es keine Eskalation."""
        self.assertIn(takt.WARTEFRIST_GRUND, eskalation.ANLASS_GRUENDE)
        self.eintrag("S-1", status=ZUSTAND, alt=1440)
        self.auswerten()
        eskalation.anlass_beenden()
        self.assertEqual(self.eskalationen(), [("S-1", takt.WARTEFRIST_GRUND)], "solange sie blockiert ist, hält der Anlass")
        self.sql("UPDATE eintraege SET status = 'bereit' WHERE id = 'S-1'")
        eskalation.anlass_beenden()
        self.assertEqual(self.eskalationen(), [])
        with kern.lesen() as db:
            beendet = [(z["grund"], z["ausgang"]) for z in db.execute("SELECT grund, ausgang FROM eskalationen WHERE gegenstand = 'S-1' AND ende != ''")]
        self.assertEqual(beendet, [(takt.WARTEFRIST_GRUND, "anlass_beendet")])
        self.durchgang()
        self.assertEqual(self.marken(), [])


if __name__ == "__main__":
    unittest.main()
