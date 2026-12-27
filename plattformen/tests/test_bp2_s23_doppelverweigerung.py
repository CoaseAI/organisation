"""BP2-S2.3 (S-1255, Z-46 Punkt 9): Dieselbe Weigerung zweimal an einer Story, die der Agent nicht selbst auflösen kann, eskaliert; Warte-Codes und Erfolg zählen anders."""
import unittest

from hilfe import FirmaTest

import backlog
import kern

AGENT = "a1-autor-1"


@kern.antwortet
def recht_a(eintrag_id: str):
    raise kern.Verweigert("nur_architekt")


@kern.antwortet
def recht_b(eintrag_id: str):
    raise kern.Verweigert("nur_po_des_teams")


@kern.antwortet
def schalter(eintrag_id: str, ok: bool = False):
    if not ok:
        raise kern.Verweigert("nur_architekt")
    return {}


@kern.antwortet
def warten_offen(eintrag_id: str):
    raise kern.Verweigert("messplan_offen")


@kern.antwortet
def warten_lauf(eintrag_id: str):
    raise kern.Verweigert("messlauf_offen")


@kern.antwortet
def warten_rot(eintrag_id: str):
    raise kern.Verweigert("messplan_rot")


@kern.antwortet
def unbekannt(eintrag_id: str):
    raise kern.Verweigert("erfundener_code_xyz")


@kern.antwortet
def ohne_story(text: str):
    raise kern.Verweigert("nur_architekt")


def _marke(schluessel):
    with kern.lesen() as db:
        return db.execute("SELECT zustand, anzahl, gemeldet FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone()


def _meldungen(story):
    with kern.lesen() as db:
        return db.execute("SELECT COUNT(*) FROM nachrichten WHERE vorgang = ? AND von = 'backlog'", (story,)).fetchone()[0]


class DoppelVerweigerung(FirmaTest):
    def test_erste_weigerung_eskaliert_nicht(self):
        with self.als(AGENT):
            antwort = recht_a("S-1")
            self.nein(antwort, "nur_architekt")
            self.assertNotIn("eskaliert", antwort["daten"])
            self.assertIsNone(_marke(f"rueckgabe:S-1:{AGENT}"))
            self.assertEqual(_marke(kern.verweigerung_marke("S-1", AGENT))["gemeldet"], 0)
            self.assertEqual(_meldungen("S-1"), 0)

    def test_zweite_gleiche_weigerung_eskaliert_meldet_einmal_und_sperrt(self):
        with self.als(AGENT):
            self.nein(recht_a("S-1"), "nur_architekt")
            antwort = recht_a("S-1")
            self.nein(antwort, "nur_architekt")
            self.assertTrue(antwort["daten"]["eskaliert"])
            self.assertEqual(antwort["daten"]["verweigert"], 2)
            self.assertEqual(_marke(kern.verweigerung_marke("S-1", AGENT))["gemeldet"], 1)
            self.assertIsNone(_marke(f"rueckgabe:S-1:{AGENT}"))  # keine Rotationssperre, die Rückgabe trägt die Marke verweigert
            self.assertEqual(_meldungen("S-1"), 1)
            self.assertEqual(recht_a("S-1")["daten"]["verweigert"], 3)
            self.assertEqual(_meldungen("S-1"), 1)  # je Fall nur einmal

    def test_anderer_grund_oder_andere_story_zaehlt_neu(self):
        with self.als(AGENT):
            self.nein(recht_a("S-1"), "nur_architekt")
            self.assertNotIn("eskaliert", recht_b("S-1")["daten"])
            self.assertNotIn("eskaliert", recht_a("S-2")["daten"])
            self.assertIsNone(_marke(f"rueckgabe:S-1:{AGENT}"))

    def test_warte_codes_zaehlen_nie(self):
        with self.als(AGENT):
            for funktion, code in ((warten_offen, "messplan_offen"), (warten_lauf, "messlauf_offen"), (warten_rot, "messplan_rot")):
                for _ in range(3):
                    antwort = self.nein(funktion("S-1"), code)
                    self.assertNotIn("eskaliert", antwort["daten"])
            self.assertIsNone(_marke(kern.verweigerung_marke("S-1", AGENT)))
            self.assertIsNone(_marke(f"rueckgabe:S-1:{AGENT}"))
            self.assertEqual(_meldungen("S-1"), 0)

    def test_unbekannter_code_zaehlt_nie(self):
        with self.als(AGENT):
            unbekannt("S-1")
            antwort = self.nein(unbekannt("S-1"), "erfundener_code_xyz")
            self.assertNotIn("eskaliert", antwort["daten"])
            self.assertIsNone(_marke(kern.verweigerung_marke("S-1", AGENT)))

    def test_erfolg_derselben_handlung_setzt_zurueck(self):
        with self.als(AGENT):
            self.nein(schalter("S-1"), "nur_architekt")
            self.ok(schalter("S-1", ok=True))
            self.assertIsNone(_marke(kern.verweigerung_marke("S-1", AGENT)))
            antwort = self.nein(schalter("S-1"), "nur_architekt")
            self.assertNotIn("eskaliert", antwort["daten"])

    def test_ohne_story_zaehlt_nie(self):
        with self.als(AGENT):
            ohne_story("x")
            antwort = self.nein(ohne_story("x"), "nur_architekt")
            self.assertNotIn("eskaliert", antwort["daten"])

    def test_rueckgabe_traegt_marke_verweigert(self):
        story, _fence = self.story_gezogen(AGENT)
        with self.als(AGENT):
            self.nein(recht_a(story), "nur_architekt")
            self.nein(recht_a(story), "nur_architekt")
            daten = self.ok(backlog.zurueckgeben(story, "kann ich nicht lösen", ursache="umfang"))
            self.assertEqual(daten["verweigert"], 2)

    def test_rueckgabe_ohne_weigerung_ohne_marke(self):
        story, _fence = self.story_gezogen(AGENT)
        with self.als(AGENT):
            daten = self.ok(backlog.zurueckgeben(story, "sonstiges", ursache="umfang"))
            self.assertNotIn("verweigert", daten)


if __name__ == "__main__":
    unittest.main()
