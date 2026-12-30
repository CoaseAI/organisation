"""S-1729: Aus dem Detailprotokoll nur die Fundstelle, nie den Wortlaut. Die Regel steht im Mandat der Prüfzelle und in den erzeugten Anweisungen
beider Prüfer. Der Wortlaut steht hier eigenständig, nicht aus `profile` übernommen: Eine geänderte Konstante macht den Test rot."""
import json
import unittest

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import kern
import profile
import test_modell_echt

REGEL = "Aus dem Detailprotokoll nennt die Prüfzelle in Befunden, Notizen, Rückgaben und Nachrichten nur die Fundstelle, nie den Wortlaut."
MANDAT = "mandates/pruefzelle.md"
PRUEFER = ("qs-pruefer-1", "qs-pruefer-2")


def fehlende_stellen(texte):
    """Die Namen der Texte ohne die Regel."""
    return sorted(name for name, text in texte.items() if REGEL not in text)


class Fundstelle(FirmaTest):
    def setUp(self):
        super().setUp()
        kern.modell_pfad().write_text(json.dumps(test_modell_echt.kompilieren(), ensure_ascii=False, default=str), encoding="utf-8")
        self.m = kern.modell()

    def texte(self):
        texte = {MANDAT: (PLATTFORMEN_ORDNER.parent / MANDAT).read_text(encoding="utf-8")}
        for kennung in PRUEFER:
            agent = kern.agent(kennung, self.m)
            blueprint = kern.blueprint_von(agent, self.m)
            texte[kennung] = profile.agentendatei(agent, blueprint, self.m)
            texte[f"{kennung} (Subagent)"] = profile.subagent_regeln(agent, blueprint, self.m)
        return texte

    def test_k1_regel_an_jeder_stelle(self):
        self.assertEqual(fehlende_stellen(self.texte()), [])

    def test_k1_gegenfall_jede_fehlende_stelle_faellt_auf(self):
        texte = self.texte()
        for name in texte:
            with self.subTest(stelle=name):
                ohne = dict(texte, **{name: texte[name].replace(REGEL, "")})
                self.assertEqual(fehlende_stellen(ohne), [name])

    def test_andere_agenten_bekommen_die_regel_nicht(self):
        for kennung, daten in self.m["agents"].items():
            if str(daten.get("mandate") or "").partition("@")[0] == MANDAT:
                continue
            with self.subTest(agent=kennung):
                agent = kern.agent(kennung, self.m)
                self.assertNotIn(REGEL, profile.agentendatei(agent, kern.blueprint_von(agent, self.m), self.m))


if __name__ == "__main__":
    unittest.main()
