"""S-1789: Nach einem roten Messlauf läuft in der Schreibtransaktion weder git noch das Lesen des Modells; die Merge-Queue wird trotzdem fortgeschrieben."""
import pathlib
import sqlite3
import subprocess
import time
from unittest import mock

import test_einarbeiten
from test_merge_queue import PRODUKT, ReleaseTest

import backlog
import kern
import mergequeue
import messlauf
import prueflauf

ROT = {"ergebnis": "rot", "grund": "exit 1", "ausgabe": "FAIL", "dauer_ms": 1, "befund": {}}


class RotOhneSperre(ReleaseTest):
    def vorbereitet(self, story=None):
        """Release-Story mit Reservierung vor dem Bericht und einem angeforderten Pflicht-Messlauf am Kopf."""
        story = story or self.story_bereit(pruefung="unittest")
        _, ordner, _ = self.release_vor_bericht(story)
        self.assertEqual(self.halter(), {PRODUKT: story})
        return story, self.messlauf_legen(story, self.kopf(ordner), "angefordert")

    def rot_verarbeiten(self, lauf, langsam=0.0, stoeren=None):
        """Führt den Lauf mit rotem Ergebnis aus. Ab dem Ergebnis wird gemerkt: git und Lesen des Modells in offener Schreibtransaktion, und ob bei jedem git
        ein zweiter Schreiber durchkommt. `stoeren` läuft nach jedem git der Rechnung (außerhalb der Transaktion)."""
        echt_run, echt_read = subprocess.run, pathlib.Path.read_text
        self.git_drin, self.modell_drin, self.gesperrt, self.aufrufe = [], [], [], 0
        stand = {"gemessen": False, "stoert": False}

        def pruefen(*args, **kwargs):
            stand["gemessen"] = True
            return dict(ROT)

        def run(args, *a, **kw):
            if not stand["gemessen"] or stand["stoert"] or not (args and args[0] == "git"):
                return echt_run(args, *a, **kw)
            self.aufrufe += 1
            if kern._SCHREIBEND:
                self.git_drin.append(args[1:8])
            zweiter = sqlite3.connect(kern.db_pfad(), timeout=0, isolation_level=None)
            try:
                zweiter.execute("BEGIN IMMEDIATE")
                zweiter.execute("ROLLBACK")
            except sqlite3.OperationalError:
                self.gesperrt.append(args[1:8])
            finally:
                zweiter.close()
            time.sleep(langsam)
            ergebnis = echt_run(args, *a, **kw)
            if stoeren and not kern._SCHREIBEND:
                stand["stoert"] = True
                try:
                    stoeren()
                finally:
                    stand["stoert"] = False
            return ergebnis

        def read_text(pfad, *a, **kw):
            if stand["gemessen"] and kern._SCHREIBEND and pfad == kern.modell_pfad():
                self.modell_drin.append(str(pfad))
            return echt_read(pfad, *a, **kw)

        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=pruefen), mock.patch.object(subprocess, "run", run), \
                mock.patch.object(pathlib.Path, "read_text", read_text):
            return self.ok(messlauf.ausfuehren(lauf))

    def enden(self):
        return [n["daten"]["grund"] for n in self.kette() if n["art"] == "mergequeue.ende"]

    def zustand(self, lauf):
        with kern.lesen() as db:
            return db.execute("SELECT zustand FROM messlaeufe WHERE id = ?", (lauf,)).fetchone()["zustand"]

    # --- k1 -------------------------------------------------------------------

    def test_rot_rechnet_ohne_git_und_modell_in_der_transaktion_und_schreibt_die_queue_fort(self):
        story, lauf = self.vorbereitet()
        self.rot_verarbeiten(lauf, langsam=0.01)
        self.assertGreater(self.aufrufe, 0)
        self.assertEqual((self.git_drin, self.modell_drin, self.gesperrt), ([], [], []))
        self.assertEqual(self.zustand(lauf), "rot")
        self.assertEqual(self.halter(), {})
        self.assertEqual(self.enden(), ["rote_schlussmessung"])

    def test_gegenfall_git_und_modell_in_der_transaktion_werden_gemerkt(self):
        story, lauf = self.vorbereitet()

        def wie_frueher(kennung, gegenstand, m):
            with kern.transaktion() as db:
                mergequeue.fortschreiben(db, kern.modell())

        with mock.patch.object(messlauf, "_queue_nach_rot", wie_frueher):
            self.rot_verarbeiten(lauf)
        self.assertTrue(self.git_drin)
        self.assertTrue(self.modell_drin)
        self.assertTrue(self.gesperrt)

    def test_stand_einmal_geaendert_wird_neu_gerechnet_und_dann_gebucht(self):
        story, lauf = self.vorbereitet()
        geaendert = []

        def einmal():
            if not geaendert:
                geaendert.append(self.main_weiter({"weiter.txt": "weiter\n"}))

        with mock.patch.object(mergequeue, "fortschreiben", wraps=mergequeue.fortschreiben) as gerechnet:
            self.rot_verarbeiten(lauf, stoeren=einmal)
        self.assertEqual(len(geaendert), 1)
        self.assertGreater(gerechnet.call_count, 2, "nach der Änderung neu gerechnet: mehr als Rechnung und Buchung")
        self.assertEqual((self.git_drin, self.enden(), self.halter()), ([], ["rote_schlussmessung"], {}))

    def test_stand_dauernd_geaendert_bucht_nichts_und_der_takt_holt_nach(self):
        story, lauf = self.vorbereitet()
        nummer = []

        def immer():
            nummer.append(1)
            self.main_weiter({"weiter.txt": f"{len(nummer)}\n"})

        self.rot_verarbeiten(lauf, stoeren=immer)
        self.assertEqual(self.zustand(lauf), "rot", "das Ergebnis des Laufs steht trotzdem")
        self.assertEqual((self.enden(), self.halter()), ([], {PRODUKT: story}))
        self.fortschreiben()
        self.assertEqual((self.enden(), self.halter()), (["rote_schlussmessung"], {}))

    def test_geaenderter_kopf_einer_anderen_wartenden_story_bucht_nichts(self):
        story, andere = self.zwei_stories()
        self.kennzeichnen(andere)
        with self.als("a1-autor-2"):
            fence = self.ok(backlog.ziehen(andere))["fence"]
            baum = self.home / self.ok(backlog.arbeitsbaum_anlegen(andere, fence, PRODUKT))["ordner"]
        story, lauf = self.vorbereitet(story)
        nummer = []

        def immer():
            nummer.append(1)
            self.git(baum, *test_einarbeiten.GIT_ICH, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "--allow-empty", "-m", f"n{len(nummer)}")

        self.rot_verarbeiten(lauf, stoeren=immer)
        self.assertTrue(nummer)
        self.assertEqual((self.enden(), self.halter()), ([], {PRODUKT: story}))
