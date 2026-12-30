"""S-378 (VZ-4, Weg b): org-plattform ist in zwei Suiten geteilt, jede mit Reserve unter ihrem Limit; die Pfadliste security-org ist erweitert."""
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER

import fachreview
import integration
import prueflauf

MODELL = PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml"
SUITEN = ("org-plattform", "org-plattform-2")
# Laufzeit je Suite am berichteten Commit (Messlauf, Sekunden); das Limit muss mindestens das Dreifache sein und höchstens 3600 s.
GEMESSEN_S = {"org-plattform": 0, "org-plattform-2": 0}
SECURITY_ORG = [
    "plattformen/prueflauf.py", "plattformen/guard.py", "plattformen/profile.py", "plattformen/tests/test_prueflauf.py", "plattformen/tests/hilfe.py",
    "plattformen/tests/test_pruefumgebung.py", "plattformen/werkstatt.py", "bootstrap/erzeugen.py", "plattformen/kern.py", "plattformen/dauerauftrag.py",
    "plattformen/freigabe.py", "plattformen/cli.py", "plattformen/zustimmung.py", "plattformen/einspielen.py", "plattformen/sicherung.py", "plattformen/hr.py",
    "plattformen/bus.py", "plattformen/launcher.py", "plattformen/aussen.py",
    "plattformen/parallel_suite.py",  # S-426 (FR-181, Hinweis 1): startet Läufe in der Sandbox
    "model/platforms.yaml", "model/abschnitte/*", "plattformen/modell_abschnitte.py",  # S-780: aus platforms.yaml verlegt, das Review bleibt
    "model/codes.yaml",
    "plattformen/plattformschalter.json",  # S-608, S-616: die Schalter standen vorher in model/platforms.yaml, das Review bleibt
    "plattformen/integration.py", "plattformen/festpruefung.py", "plattformen/mergequeue.py", "plattformen/handlung_weg.py",  # S-1469 (BR-363)
    "plattformen/anfrage_*.py", "plattformen/antwort_tor.py", "plattformen/tickets.py", "plattformen/zielfilter.py",  # S-1554
    "plattformen/partner_*.py",  # S-1630: Austausch mit einem Partner (Schalter und Nachweis)
    "plattformen/dienstleister.py",  # S-1731
]


def laden():
    import yaml  # Ohne PyYAML ist der Test rot, nicht übersprungen (A-k24 Teil 1, feste Testbasis; test_testkarte.Testbasis).
    return yaml.safe_load(MODELL.read_text(encoding="utf-8"))


class Suiten(unittest.TestCase):
    def test_zwei_suiten_gueltig_und_vollstaendig(self):
        """Zwei gültige Suiten, beide laufen vor der Zustimmung. Dass jede Testdatei in genau einer liegt, prüft
        test_testkarte.Testbasis.test_jede_testdatei_in_genau_einer_suite."""
        daten = laden()
        pruefungen = prueflauf.pruefungen({"platforms": daten})
        for name in SUITEN:
            self.assertIn(name, pruefungen)
            self.assertTrue(prueflauf.nur_vor_zustimmung(pruefungen[name]))
        org = next(z for z in daten["produkt_pruefungen"] if z["produkt"] == "organisation")
        self.assertEqual(org["vor_zustimmung"], ["org-modell", *SUITEN, "org-bootstrap"])

    def test_limits(self):
        pruefungen = prueflauf.pruefungen({"platforms": laden()})
        for name in SUITEN:
            limit = pruefungen[name]["zeitlimit_s"]
            self.assertLessEqual(limit, 3600, name)
            self.assertGreaterEqual(limit, 3 * GEMESSEN_S[name], name)


class Pfadliste(unittest.TestCase):
    def test_pfadliste_wortlich(self):
        regel = fachreview.regeln({"platforms": laden()})["security-org"]
        self.assertEqual(regel["pfade"], SECURITY_ORG)

    def test_testnaht_dauerauftrag_verlangt_security_org(self):
        """Mit dem neuen platforms.yaml verlangt eine Änderung an plattformen/dauerauftrag.py die Regel security-org."""
        daten = laden()
        baum = {"produkt": "organisation", "commit": "a" * 40}
        with mock.patch.object(integration, "geaenderte_dateien", return_value=["plattformen/dauerauftrag.py"]):
            self.assertIn(("security-org", "organisation"), [(r["id"], p) for r, p, _ in fachreview.pflichten([baum], {"platforms": daten})])
        with mock.patch.object(integration, "geaenderte_dateien", return_value=["plattformen/takt.py"]):
            self.assertEqual(fachreview.pflichten([baum], {"platforms": daten}), [])


if __name__ == "__main__":
    unittest.main()
