"""O175u: Abnahmetests des Mac-Architekten für die beiden medium-Befunde der blinden Prüfung von O175s (BEFUNDE-O175s.json). Unveränderlich für die Umsetzung.

Befund 1: Ein Prozess endet hart mit T1 ohne Commit. Danach gleicht eine Transaktion W T1 vorab aus (A in W), schreibt selbst eine Zeile V und wird
zurückgerollt. Fachlich ein Vorgang (A belegt, dass T1 ohne Commit war); ist die Ursache weg, muss der nächste Nachweis ausgleichen, nicht `kette_luecke`.
Befund 2: COMMIT-Variante: Das COMMIT des Verbs scheitert (T1), dann das COMMIT der nächsten zwei Transaktionen, die eine Ausgleichszeile schreiben
(A1 aus `_ausgleich_nachholen`, A2 mit der REFUSED-Zeile), danach geht alles. Das Verb bucht danach, die Kette ist intakt.
Invariante in beiden: keine committete wirksame Zeile wird REVERTED; `kette_pruefen` ok; Kopf = Kettenende."""
import contextlib
import io
import sqlite3
from contextlib import contextmanager
from unittest import mock

import hilfe  # noqa: F401  setzt den Pfad zu plattformen
import kern
from test_o175_ausgleich import ABBRUCH_TRANSAKTION, BUCHEN, REVERTED, O175rTest, _Verbindung


class O175uBefunde(O175rTest):
    def committet_unveraendert(self, vorher):
        """Alle vorher committeten Zeilen (bis zum Kopf) bleiben wirksam und werden nicht zurückgenommen."""
        weg = kern.zurueckgenommen()
        for e in vorher:
            self.assertNotIn((e["seq"], e["hash"]), weg, f"committete Zeile {e['seq']} {e['art']} darf nie REVERTED werden")

    def committet(self):
        kopf = self.kopf()
        return [e for e in self.kette() if kopf and e["seq"] <= kopf[0]]

    def test_o175u_befund1_vorab_ausgleich_und_eigene_zeile_zurueckgerollt(self):
        vorher = self.committet()
        t1 = self.abbrechen("test.o175u.t1", ABBRUCH_TRANSAKTION)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(RuntimeError), kern.transaktion() as db:
            kern.nachweis("test.o175u.v", {"x": 2}, db=db)
            raise RuntimeError("danach")
        neu = kern.nachweis("test.o175u.danach")  # darf nicht kette_luecke verweigern
        self.assertEqual(neu["ergebnis"], "DECIDED")
        self.assertIn((t1["seq"], t1["hash"]), kern.zurueckgenommen())
        self.assertEqual(self.kopf(), (neu["seq"], neu["hash"]))
        self.assertTrue(kern.kette_pruefen()["ok"])
        self.committet_unveraendert(vorher)

    @contextmanager
    def commits_scheitern(self, mal):
        """Das COMMIT der Verb-Transaktion (DECIDED von BUCHEN) und danach der nächsten `mal` Transaktionen, die eine Ausgleichszeile schreiben, scheitert."""
        zustand = {"rest": mal, "verb": True}
        echt_verbinden, echt_kopf = kern.verbinden, kern._kopf_setzen

        def kopf_setzen(db, eintrag):
            """Jede Zeile (auch eine Ausgleichszeile) setzt in ihrer Transaktion den Kopf; dort wird das COMMIT dieser Transaktion scharf gestellt."""
            echt_kopf(db, eintrag)
            if eintrag["art"] == BUCHEN and eintrag["ergebnis"] == "DECIDED" and zustand["verb"]:
                zustand["verb"], zustand["scharf"] = False, True
            elif eintrag["ergebnis"] == REVERTED and zustand["rest"] > 0:
                zustand["rest"] -= 1
                zustand["scharf"] = True

        with mock.patch.object(kern, "verbinden", lambda: _Verbindung(echt_verbinden(), zustand)), \
                mock.patch.object(kern, "_kopf_setzen", kopf_setzen), contextlib.redirect_stderr(io.StringIO()):
            yield zustand

    def test_o175u_befund2_commit_variante_zwei_ausgleiche_scheitern(self):
        vorher = self.committet()
        with self.commits_scheitern(2) as zustand:
            with contextlib.suppress(Exception):
                self.buchen()
            with contextlib.suppress(Exception):
                kern._ausgleich_nachholen()
        self.assertEqual(zustand["rest"], 0, "beide Ausgleichs-Transaktionen sind am COMMIT gescheitert (Szenario des Befunds)")
        antwort = self.buchen()  # Ursache behoben
        self.ok(antwort)
        self.assertEqual(self.entscheidungen(), 1)
        self.assertTrue(kern.kette_pruefen()["ok"])
        self.assertEqual(self.kopf()[0], self.kette()[-1]["seq"])
        self.committet_unveraendert(vorher)
