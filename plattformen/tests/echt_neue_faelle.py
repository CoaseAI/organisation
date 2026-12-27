"""Nachtrag zu Patch 0.16.5 (blinde Prüfung, M4): neue Testfälle mit echtem pytest in der echten Sandbox, ohne Stub.

Absichtlich nicht `test_*.py`: Die Suite `org-plattform` (discover, Muster `test_*.py`) läuft in der Prüfumgebung der Organisation, und dort zählt ein
übersprungener Test als rot (`prueflauf.unittest_summe`, `tests_uebersprungen`). Dieser Test braucht ein Python mit pytest und läuft nur ausdrücklich, aus
`plattformen/tests`:

    <python mit pytest und PyYAML> -m unittest echt_neue_faelle

Ohne pytest im laufenden Python oder ohne Sandbox wird er übersprungen (OFFEN.md m0165-7).
"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

import test_prueflauf as tp

import kern
import prueflauf


def _python_mit_pytest():
    """Das laufende Python, wenn es pytest hat (die Suiten laufen sonst ohne); nur dann gibt es den echten Weg in der Sandbox."""
    try:
        import pytest  # noqa: F401
    except ImportError:
        return None
    return sys.executable


@tp.mit_sandbox
@unittest.skipUnless(_python_mit_pytest(), "kein pytest im laufenden Python: der echte Weg läuft nur mit einem Python mit pytest (OFFEN.md m0165-7)")
class NeueFaelleEcht(tp.PrueflaufTest):
    """Nachtrag (blinde Prüfung, M4): neue Testfälle mit echtem pytest in der echten Sandbox, ohne Stub für `_laufen`: Export von Story-Commit und merge-base,
    Sammeln mit `--collect-only`, Lauf, Nachmessung und Lesen der `*.ausgabe`. Die Prüfumgebung ist das laufende Python (nur lesend, wie eine gepinnte)."""

    def test_echter_messlauf_mit_neuen_faellen(self):
        repo = self.produkt({"tests/unit/test_alt.py": "def test_alt():\n    pass\n\ndef test_weg():\n    pass\n"})
        basis = self.git(repo, "rev-parse", "HEAD")
        dateien = {"tests/unit/test_alt.py": "def test_alt():\n    pass\n",
                   "tests/unit/test_neu.py": "import pytest\n\ndef test_ok():\n    pass\n\n@pytest.mark.skip(reason='ohne Netz')\ndef test_s():\n    pass\n",
                   "tests/unit/test_kaputt.py": "import nichtda\n\ndef test_k():\n    pass\n",
                   "tests/contract/test_vertrag.py": "def test_v():\n    pass\n"}
        for name, text in dateien.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(text, encoding="utf-8")
        self.git(repo, "add", "-A")
        self.git(repo, *tp.GIT_ICH, "commit", "--quiet", "-m", "Story")
        commit = self.git(repo, "rev-parse", "HEAD")
        self.git(repo, "branch", "story")
        self.git(repo, "reset", "--quiet", "--hard", basis)
        umgebung = Path(sys.prefix).resolve()
        self.modell_mit({"id": "py", "art": "test", "befehl": ["python3", "-m", "pytest", "tests/unit", "-q", "-p", "no:cacheprovider"],
                         "zeitlimit_s": 300, "umgebung": prueflauf.pruefumgebung.STANDARD})
        m = kern.modell()
        with mock.patch.object(prueflauf.pruefumgebung, "zustand", return_value={"ok": True, "grund": "", "python": sys.executable}), \
                mock.patch.object(prueflauf.pruefumgebung, "ordner", return_value=umgebung):
            lauf = prueflauf.commit_pruefen("py", tp.PRODUKT, commit, m, neue_faelle=True)
        befund = lauf["befund"]
        self.assertNotIn("neu_hinweis", befund, lauf["ausgabe"])
        self.assertEqual((lauf["ergebnis"], lauf["grund"]), ("rot", "exit 2"), lauf["ausgabe"])  # test_kaputt.py bricht den Suitenlauf ab
        self.assertEqual(befund["neu_basis"], basis)
        self.assertEqual(befund["neu"], 3, befund)
        self.assertEqual(befund["neu_nachmessung"], "gemessen", "der Suitenlauf hat Übersprungene, also die Nachmessung")
        self.assertEqual((befund["neu_aufgenommen"], befund["neu_gruende"]), (1, {"nicht_sammelbar": 1, "nicht_gesammelt": 1, "uebersprungen": 1}))
        self.assertEqual(befund["neu_befund"], [{"knoten": "tests/unit/test_kaputt.py", "grund": "nicht_sammelbar"},
                                                {"knoten": "tests/contract/test_vertrag.py::test_v", "grund": "nicht_gesammelt"},
                                                {"knoten": "tests/unit/test_neu.py::test_s", "grund": "uebersprungen"}])
        self.assertEqual((befund["neu_entfernt"], befund["neu_entfernt_knoten"]), (1, ["tests/unit/test_alt.py::test_weg"]))
        self.assertEqual((befund["neu_nicht_gemessen"], befund["neu_auswahl"]), ([], []))
        self.assertNotIn(str(self.home), json.dumps(befund))
