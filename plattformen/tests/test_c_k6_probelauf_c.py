"""Z-40 k6, S-595 (ON-k13 Teil c): Probelauf Fall c. Eine Story mit zwei roten Iterationen endet im Zustand der Konsequenztabelle. Die Rollen antworten fest; gespielt
wird durch die echten Verben und den Durchgang des Takts. Der Automat ist ausgeschaltet ausgeliefert, der Test schaltet ihn in seiner Testfirma ein. Den Impuls gibt
hier niemand: Das Recht ist ausgeliefert aus (`konsequenzautomat.impuls_recht`, Schalter des Gründers).

Dateiname in test_[a-j]*.py (Suite org-plattform)."""
import hashlib
import json

import test_c_k3_automat
from test_launcher import LauferTest

import backlog
import kern
import konsequenzen
import takt

UT = ("a1-autor-1", "a1-autor-2")
TEAMSPITZE = ["einheit-a-po", "einheit-a-teamcoach"]


class FallC(test_c_k3_automat.AutomatTest):
    def fall_c(self, story):
        """Spielt den Fall mit festen Antworten. Liefert die Steuerfolge: Weckrufe, Ziehungen, Weigerungen und Zustände, ohne Kennungen und Zeiten."""
        folge = []

        def stand(schritt, *mehr):
            geweckt, gruende = self.im_takt(story)
            folge.append([schritt, self.eintrag(story)["status"], self.sperre(story), bool(geweckt), gruende, *mehr])

        def ohne_kennung(gebucht):
            return [konsequenz for kennung, konsequenz in gebucht if kennung == story]

        stand("start")
        for iteration in (1, 2):
            self.runden(story, 1)
            stand(f"i{iteration} rot")
            stand("durchgang", ohne_kennung(self.durchgang()))
        stand("durchgang", ohne_kennung(self.durchgang()))
        for agent in UT:
            stand("ziehen", agent, self.nein(self.ziehen(story, agent))["grund"])
        stand("auftraege", self.auftraege(story))
        return folge

    def test_fall_c_zwei_rote_iterationen(self):
        self.einschalten()
        story = self.story_bereit()
        folge = self.fall_c(story)
        # Der Endzustand, als Wert und gegen die Tabelle
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["status"], eintrag["claim_agent"], self.sperre(story)), ("zurueck", None, "gesperrt_impuls"))
        self.assertEqual(self.zeilen("SELECT rote_iterationen, zeile, konsequenz FROM konsequenz_schritte WHERE story = ? ORDER BY rote_iterationen", story),
                         [(1, "nach_i1", "iteration"), (2, "nach_i2", "impuls")])
        zeile = next(z for z in konsequenzen.laden()["zeilen"] if z["id"] == "nach_i2")
        self.assertEqual((zeile["zustand"], zeile["konsequenz"]), ({"tabelle": "story", "zustand": "zurueck"}, "impuls"))
        self.assertEqual(self.im_takt(story), ([], ["gesperrt_impuls"]), "keine dritte Iteration ohne Impuls")
        self.assertEqual(self.auftraege(story), TEAMSPITZE)
        self.assertEqual([f[-1] for f in folge if f[0] == "ziehen"], ["gesperrt_impuls"] * 2)
        self.assertEqual([f[-1] for f in folge if f[0] == "durchgang"], [["iteration"], ["impuls"], []], "jeder Schritt einmal")
        menschen = [e["art"] for e in self.kette() if (e["daten"] or {}).get("story") == story and e["agent"].startswith("mensch:")]
        self.assertEqual(menschen, [], "zwischen Planfreigabe und Endzustand handelt kein Mensch")

    def test_gleicher_fall_gleiche_steuerfolge(self):
        """Derselbe Fall an zwei gleichen Storys gibt dieselbe Steuerfolge (Hash)."""
        self.einschalten()
        summen = [hashlib.sha256(json.dumps(self.fall_c(self.story_bereit()), sort_keys=True).encode()).hexdigest() for _ in range(2)]
        self.assertEqual(summen[0], summen[1])

    def test_negativ_eine_rote_iteration_endet_nicht_im_impuls(self):
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 1)
        self.assertEqual(self.durchgang(), [(story, "iteration")])
        self.assertEqual((self.eintrag(story)["status"], self.sperre(story), self.im_takt(story)), ("zurueck", "", (["a1-autor-2"], [])))
        self.ok(self.ziehen(story, "a1-autor-2"))

    def test_negativ_ausgeschaltet_kein_endzustand(self):
        story = self.story_bereit()
        self.runden(story, 2)
        self.assertEqual((self.durchgang(), self.sperre(story)), ([], ""))
        self.assertEqual(self.zeilen("SELECT * FROM konsequenz_schritte"), [])


class FallCImTakt(LauferTest):
    def test_fall_c_im_ganzen_durchgang(self):
        """Derselbe Endzustand über `takt.einmal`: kein Lauf an der Story, die Konsequenz gebucht."""
        story = self.story_bereit()
        with self.als(UT[0]):
            for _ in range(2):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))
        self.budget()
        test_c_k3_automat.AutomatTest.einschalten(self)
        antwort = self.ok(takt.einmal())
        self.assertIn("gesperrt_impuls", [u["grund"] for u in antwort["uebersprungen"] if u["gegenstand"] == story])
        self.assertFalse([g for g in antwort["gestartet"] if g["gegenstand"] == story])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM eintraege WHERE id = ?", (story,)).fetchone()[0], "zurueck")
        self.assertEqual(self.letzter("konsequenz.schritt")["daten"]["konsequenz"], "impuls")
