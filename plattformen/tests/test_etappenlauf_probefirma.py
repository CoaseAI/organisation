"""S-474 (Z-38 A-k24 Teil 5 Rest, PT Probefirma): der Etappenlauf mit Messplan auf der Probefirma. Ein Durchlauf unter der Identität des Testclients ohne
menschliche Handlung: 0 Abnahmen ohne grünen Messplan geweckt, ein neuer Test ist im nächsten Lauf enthalten, ein roter Etappenlauf ergibt eine Rückgabe an die
verursachende Story, nach der Nacharbeit misst die Plattform neu. Jeder Bericht geht durch das Tor: Vormerkung, Vollmessung, Annahme durch die Plattform.
Ersetzt ist nur die Sandbox (`suite`); die neue Testdatei `test_neu.py` unter `tests/` führt sie aus dem gemessenen Commit wirklich aus."""
import io
import types
import unittest
from unittest import mock

import probefirma
import test_etappenlauf  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen

import backlog
import integration
import kern
import prueflauf
import takt

NEU = "tests/test_neu.py"


def neuer_test(gut=True):
    return f"import unittest\n\n\nclass Neu(unittest.TestCase):\n    def test_neu(self):\n        self.assertTrue({gut})\n"


class ProbefirmaEtappenlauf(test_etappenlauf.EtappenlaufTest):
    def setUp(self):
        super().setUp()
        self.client, self.gemessen = probefirma.Testclient(), []

    def suite(self, pruefung, produkt, commit, m, **rest):
        """Wie in `EtappenlaufTest`; `scharf` gilt nur dem Etappenlauf (`EtappenlaufTest.fertig`, hier auch beim Bericht)."""
        laeufe, gut = 0, True
        if NEU in self.git(self.repo, "ls-tree", "-r", "--name-only", commit, "tests").split():
            modul = types.ModuleType("test_neu")
            exec(self.git(self.repo, "show", f"{commit}:{NEU}"), modul.__dict__)
            ergebnis = unittest.TextTestRunner(stream=io.StringIO()).run(unittest.defaultTestLoader.loadTestsFromModule(modul))
            laeufe, gut = ergebnis.testsRun, ergebnis.wasSuccessful()
        self.gemessen.append((commit, laeufe))
        if not gut:
            return {"ergebnis": "rot", "grund": "exit 1", "ausgabe": "", "dauer_ms": 1, "befund": {}}
        return super().suite(pruefung, produkt, commit, m, **rest)

    def abgeben(self, story, fence, agent="a1-autor-1"):
        """Der fertige Bericht bei eingeschalteten Pflicht-Suiten: vorgemerkt, voll gemessen, von der Plattform angenommen oder verworfen."""
        with self.als(agent):
            self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]), "messplan_offen")
        self.assertNotIn("team_pruefung", self.geweckt(story))
        vorher, self.scharf = self.scharf, False
        self.messlaeufe_ausfuehren()
        self.scharf = vorher
        return bool(self.eintrag(story)["bericht_fertig"])

    def berichten(self, story, dateien=None, offen=None, agent="a1-autor-1", angenommen=True):
        self.vor_zustimmung(test_etappenlauf.SUITE)
        with self.als(agent):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, test_etappenlauf.PRODUKT))["ordner"]
        for name in dateien or {}:
            (ordner / name).parent.mkdir(parents=True, exist_ok=True)
        self.committen(ordner, (), dateien)
        self.assertEqual(self.abgeben(story, fence, agent), angenommen)
        return ordner

    def bericht_ohne_tor(self, story, dateien, agent="a1-autor-1"):
        return self.berichten(story, dateien, agent=agent)  # hier immer mit Tor

    def nacharbeit_berichten(self, story, weg, dateien):
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, test_etappenlauf.PRODUKT))["ordner"]
        self.committen(ordner, weg, dateien)
        self.assertTrue(self.abgeben(story, fence))

    def handeln(self, name, schritt, *args):
        self.client.handeln(name)
        return schritt(*args)

    def geweckt(self, story):
        return [a[0] for a in self.arbeit() if a[2] == story]

    def bis_rot(self):
        self.handeln("aufbauen", self.aufbauen, {"fehler.txt": "rot\n"}, {NEU: neuer_test()})
        self.handeln("bericht", self.bericht_ohne_tor, self.c, {"c.txt": "C\n"})
        self.handeln("fertig", self.fertig, self.a)
        self.handeln("fertig", self.fertig, self.b)
        return self.handeln("etappenlauf", self.durchlaufen)

    def test_roter_lauf_rueckgabe_nacharbeit_gruen_ohne_menschliche_handlung(self):
        lauf = self.bis_rot()
        self.assertEqual((lauf["zustand"], lauf["ursache_story"]), ("rot", self.a))
        self.assertEqual([(r["eintrag"], r["von"]) for r in self.rueckgaben()], [(self.a, "takt")], "genau eine Rückgabe, an die Verursacherin")
        self.handeln("pruefen", self.bis_aussen, self.c)
        self.nein(self.handeln("abnehmen", self.abnehmen, self.c), "etappenlauf_rot")
        nach = self.handeln("nacharbeit", self.nacharbeit, self.f1, ["fehler.txt"])
        self.assertEqual(self.lauf()["id"], lauf["id"], "die Nacharbeit selbst hielt der Merge-Stopp nicht auf")
        self.schreiten()
        self.nein(self.handeln("abnehmen", self.abnehmen, self.c), "etappenlauf_rot")
        lauf = self.handeln("etappenlauf", self.durchlaufen)
        self.assertEqual(lauf["zustand"], "gruen")
        with self.als("einheit-a-po"):
            self.ok(backlog.nacharbeit_erledigen(self.f1, nach))
        self.ok(self.handeln("feature", self.feature_abnehmen, self.f1))
        self.assertEqual(self.planung_von(self.f1)["aktive_etappe"], 2)
        self.assertEqual([r["eintrag"] for r in self.rueckgaben()], [self.a])
        self.assertGreater(len(self.client.handlungen), 5)
        self.assertEqual(self.client.menschliche_handlungen(), 0)
        self.assertEqual({h["akteur"] for h in self.client.handlungen}, {probefirma.TESTCLIENT})

    def test_merge_stopp_endet_mit_gruen(self):
        self.bis_rot()
        self.bis_aussen(self.c)
        self.assertEqual(self.geweckt(self.c), [], "weder Abnahme noch Einarbeiten des roten Hauptzweigs")
        self.nacharbeit(self.f1, ["fehler.txt"])
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")
        self.assertEqual(self.geweckt(self.c), ["einarbeiten"], "ohne Stopp geht die wartende Story den gewohnten Weg")

    def rot(self):
        ergebnis = {"ergebnis": "rot", "grund": "exit 1", "ausgabe": "", "dauer_ms": 1, "befund": {}}
        return mock.patch.object(self, "suite", side_effect=lambda *a, **k: ergebnis)

    def weckt_nicht(self, story):
        self.assertEqual({"fachreview", "team_pruefung", "aussen_pruefung", "abnahme"} & set(self.geweckt(story)), set())

    def test_keine_abnahme_ohne_gruenen_messplan_geweckt(self):
        """Nach dem Einarbeiten misst die Plattform neu (S-471): Weder während der Messung noch nach Rot weckt der Takt Prüfung oder Abnahme; Rot gibt er ohne
        Prüfrunde zurück."""
        self.aufbauen()
        self.fertig(self.a)
        self.bis_aussen(self.b)
        self.assertEqual(self.geweckt(self.b), ["einarbeiten"])
        self.ok(self.schritt(self.b))
        self.assertEqual(self.geweckt(self.b), [])
        with self.rot():
            self.messlaeufe_ausfuehren()
        self.weckt_nicht(self.b)
        self.nein(self.abnehmen(self.b), "nachmessung_rot")
        self.assertEqual(self.eintrag(self.b)["status"], "geprueft_aussen")
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == self.b]
        self.assertEqual([a["art"] for a in arbeit], ["integration"])
        self.ok(takt._integration_zurueck(arbeit[0]))
        self.assertEqual([(r["eintrag"], r["art"], r["von"]) for r in self.rueckgaben()], [(self.b, "prueflauf", "takt")])
        self.weckt_nicht(self.b)

    def rot_nach_einarbeiten(self, stufe, pruefen, agent):
        self.assertEqual(self.eintrag(self.b)["status"], stufe)
        self.ok(self.schritt(self.b))
        with self.rot():
            self.messlaeufe_ausfuehren()
        self.weckt_nicht(self.b)
        with self.als(agent):
            self.nein(pruefen(self.b), "nachmessung_rot")
        self.assertEqual(self.eintrag(self.b)["status"], stufe)

    def test_keine_teampruefung_ohne_gruenen_messplan(self):
        self.aufbauen()
        self.fertig(self.a)
        self.rot_nach_einarbeiten("in_arbeit", backlog.team_pruefung, "a1-teamcoach")

    def test_keine_aussenpruefung_ohne_gruenen_messplan(self):
        self.aufbauen()
        self.fertig(self.a)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(self.b))
        self.rot_nach_einarbeiten("geprueft_team", backlog.aussen_pruefung, "qs-pruefer-1")

    def test_neuer_test_ist_im_naechsten_lauf_enthalten(self):
        self.aufbauen(dateien_b={NEU: neuer_test()})
        self.assertEqual(self.gemessen[-1][1], 1, "schon die Vollmessung beim Bericht führt ihn aus")
        self.fertig(self.a)
        self.fertig(self.b)
        self.durchlaufen()
        self.assertEqual(self.gemessen[-1], (self.kopf(self.repo), 1), "der Etappenlauf auch")

    def test_negativ_roter_neuer_test_blockiert_den_bericht(self):
        self.aufbauen()
        self.berichten(self.c, {NEU: neuer_test(False)}, angenommen=False)
        self.assertEqual(self.gemessen[-1][1], 1)
        self.weckt_nicht(self.c)

    def test_negativ_gruener_lauf_gibt_niemanden_zurueck_und_haelt_nichts_an(self):
        self.aufbauen()
        self.bericht_ohne_tor(self.c, {"c.txt": "C\n"})
        self.fertig(self.a)
        self.fertig(self.b)
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")
        self.assertEqual(self.rueckgaben(), [])
        self.assertTrue(integration.veraltet(prueflauf.koepfe(self.c)))
        self.fertig(self.c)
        self.assertEqual(self.eintrag(self.c)["status"], "abgenommen")

    def test_negativ_der_testclient_handelt_nie_als_mensch(self):
        with self.assertRaises(kern.Verweigert) as fang:
            self.client.handeln("abnehmen", akteur="gruender")
        self.assertEqual(fang.exception.grund, "verwechslung_mensch_konto")
        self.assertEqual(self.client.handlungen, [])
