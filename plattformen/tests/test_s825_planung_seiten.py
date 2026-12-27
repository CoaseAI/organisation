"""S-825 (F-232:k1): planung_lesen liefert höchstens 40.000 Zeichen je Aufruf, seitenweise, je Sprint oder je Etappe."""
import json
from unittest import mock

from hilfe import FirmaTest

import kern
import planung


def gross(sprints=6, stories=12, text=1500):
    """Eine Vorlage, die weit über 40.000 Zeichen liegt."""
    return {
        "planung": {"id": "PL-33", "etappen": 3, "status": "freigegeben"},
        "features": [{"id": f"F-{n}", "etappe": 1 + n % 3, "was": "ä" * 200} for n in range(9)],
        "rechnung": {"etappen": [{"etappe": e, "etappe_h": 1.0} for e in (1, 2, 3)], "hinweis": "x"},
        "abdeckung": {"text": "z" * 50000},
        "sprints": [{"id": f"SP-{i}", "etappe": 1 + i % 3, "stories": [{"id": f"S-{i}-{j}", "was": "ö" * text} for j in range(stories)]}
                    for i in range(sprints)],
    }


class Seiten(FirmaTest):
    def lesen(self, ganz, **kw):
        with self.als("a1-po"), mock.patch.object(planung, "vorlage", lambda db, k: ganz):
            return self.ok(planung.planung_lesen("PL-33", **kw))

    def test_kleine_vorlage_unveraendert(self):
        klein = {"planung": {"id": "PL-1", "etappen": 1}, "sprints": []}
        self.assertEqual(self.lesen(klein), klein)

    def test_grosse_vorlage_alle_seiten_lesbar_und_vollstaendig(self):
        ganz = gross()
        self.assertGreater(len(json.dumps(ganz)), 40000)
        seite, groesste, ids, anzahl = 1, 0, [], None
        while seite:
            teil = self.lesen(ganz, seite=seite)
            groesste = max(groesste, len(json.dumps(teil, ensure_ascii=False)))
            anzahl = teil["seiten"]
            ids += [t["pfad"] for t in teil["teile"]]
            seite = teil["naechste_seite"]
        self.assertLessEqual(groesste, 40000)
        self.assertGreater(anzahl, 1)
        self.assertEqual(sum(1 for p in ids if p.startswith("sprints[") and ".stories[" in p), 6 * 12)
        self.assertTrue(any(p.startswith("abdeckung") for p in ids))

    def test_ohne_seite_kommt_seite_eins(self):
        teil = self.lesen(gross())
        self.assertEqual((teil["seite"], teil["naechste_seite"]), (1, 2))
        self.assertLessEqual(len(json.dumps(teil)), 40000)

    def test_je_sprint_und_je_etappe(self):
        ganz = gross()
        teil = self.lesen(ganz, sprint="SP-2")
        self.assertEqual(teil["teile"][0]["pfad"].split("[")[0].split(".")[0], "sprint")
        self.assertLessEqual(len(json.dumps(teil)), 40000)
        e = self.lesen(ganz, etappe=2)
        pfade = [t["pfad"] for t in e["teile"]]
        self.assertTrue(all(p.split("[")[0].split(".")[0] in ("etappe", "features", "sprints", "rechnung") for p in pfade))
        self.assertLessEqual(len(json.dumps(e)), 40000)

    def test_ungueltige_angaben(self):
        ganz = gross()
        for kw, grund in (({"sprint": "SP-99"}, "sprint_unbekannt"), ({"etappe": 9}, "etappe_unbekannt"),
                          ({"seite": 99}, "seite_ausserhalb"), ({"seite": -1}, "seite_ungueltig")):
            with self.als("a1-po"), mock.patch.object(planung, "vorlage", lambda db, k: ganz):
                self.nein(planung.planung_lesen("PL-33", **kw), grund)
