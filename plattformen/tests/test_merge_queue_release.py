"""S-653 (Messzeit senken, Teil c): aus `test_merge_queue.py` unverändert hierher verschoben, damit keine Testdatei die Dauer der Suite bestimmt:
Release-Vorrang und offene Vorgängerinnen (S-705). Basisklasse und Hilfen bleiben in `test_merge_queue.py`.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie `test_merge_queue.py`.
"""
from datetime import timedelta
from unittest import mock

import test_einarbeiten  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
from test_merge_queue import FRIST, ReleaseTest
from test_prueflauf import PRODUKT

import backlog
import etappenlauf
import fristuhr
import integration
import kern
import mergequeue
import messlauf
import werkstatt


class ReleaseVorrang(ReleaseTest):
    def merge_stopp(self):
        """Ein messender Etappenlauf nach Rot: hält jede Story des Produkts an."""
        return mock.patch.object(etappenlauf, "stopps", return_value=[{"id": "EL-1", "produkt": PRODUKT, "zustand": "messen", "vorher_rot": "EL-0"}])

    def test_unter_merge_stopp_steht_die_release_frist_still(self):
        r = self.story_bereit(pruefung="unittest")
        self.kennzeichnen(r)
        self.berichten(r, {"r.txt": "R\n"})
        vorher = self.beginn(r)[0]
        with self.merge_stopp():
            self.fortschreiben()
            self.assertEqual(self.halter(), {})
            self.spaeter(2 * FRIST)
            self.fortschreiben()
            self.assertEqual(self.beginn(r)[0]["verfallen"], 0)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: r})
        self.assertEqual((self.beginn(r)[0]["beginn"], self.beginn(r)[0]["verfallen"]), (vorher["beginn"], 0), "der Beginn und damit die Reihenfolge bleiben")
        self.assertGreater(self.beginn(r)[0]["bis"], vorher["bis"])
        self.spaeter(FRIST + 10)
        self.fortschreiben()
        self.assertEqual(self.beginn(r)[0]["verfallen"], 1, "danach läuft die Frist weiter")

    def stop(self, aktion):
        """S-599: eine Pause der Art stop beginnen oder beenden, wie der Launcher."""
        with kern.transaktion() as db:
            aktion(db, "stop", "", "launcher")

    def test_unter_stop_ruhen_release_frist_und_reservierung(self):
        """S-599 (D-18): STOP länger als die Frist; danach läuft der Rest der Frist weiter."""
        r = self.story_bereit(pruefung="unittest")
        self.kennzeichnen(r)
        self.berichten(r, {"r.txt": "R\n"})
        self.assertEqual(self.halter(), {PRODUKT: r})
        vorher = self.beginn(r)[0]
        self.spaeter(FRIST - 100)
        self.stop(fristuhr.pause_beginnen)
        self.spaeter(2 * FRIST)
        self.stop(fristuhr.pause_beenden)
        self.fortschreiben()
        self.assertEqual((self.halter(), self.beginn(r)[0]["verfallen"]), ({PRODUKT: r}, 0))
        self.assertEqual((self.beginn(r)[0]["beginn"], self.beginn(r)[0]["bis"]), (vorher["beginn"], vorher["bis"]), "gespeichert bleibt die Frist ohne Ruhe")
        self.spaeter(110)
        self.fortschreiben()
        self.assertEqual(self.beginn(r)[0]["verfallen"], 1, "die Ruhe verlängert, sie erneuert nicht")

    def test_unter_stop_ruht_auch_die_reservierung_ohne_release(self):
        a, b, _, _ = self.beide_berichtet()
        self.stop(fristuhr.pause_beginnen)
        self.spaeter(2 * FRIST)
        self.stop(fristuhr.pause_beenden)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.spaeter(FRIST + 10)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_stop_im_merge_stopp_zaehlt_einmal(self):
        r = self.story_bereit(pruefung="unittest")
        self.kennzeichnen(r)
        self.berichten(r, {"r.txt": "R\n"})
        with self.merge_stopp():
            self.fortschreiben()
            self.stop(fristuhr.pause_beginnen)
            self.spaeter(2 * FRIST)
            self.stop(fristuhr.pause_beenden)
            self.fortschreiben()
        self.fortschreiben()
        self.assertEqual((self.halter(), self.beginn(r)[0]["verfallen"]), ({PRODUKT: r}, 0))
        self.spaeter(FRIST + 10)
        self.fortschreiben()
        self.assertEqual(self.beginn(r)[0]["verfallen"], 1)

    def test_unter_merge_stopp_beginnt_keine_release_frist(self):
        r = self.story_bereit(pruefung="unittest")
        self.kennzeichnen(r)
        with self.merge_stopp():
            self.berichten(r, {"r.txt": "R\n"})
            self.fortschreiben()
            self.assertEqual((self.beginn(r), self.halter()), ([], {}))
        self.fortschreiben()
        self.assertEqual((len(self.beginn(r)), self.halter()), (1, {PRODUKT: r}))

    def test_release_ueberholt_wartende_story(self):
        a, b, r = self.drei_stories()
        self.berichten(a, {"a.txt": "A\n"})
        self.spaeter(5)
        self.berichten(b, {"b.txt": "B\n"}, agent="a1-autor-2")
        self.spaeter(5)
        self.kennzeichnen(r)
        self.berichten(r, {"r.txt": "R\n"})
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.sql("UPDATE eintraege SET status = 'zurueck', bericht_fertig = 0 WHERE id = ?", a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: r}, "die später berichtete Release-Story überholt b")

    def test_release_reserviert_mit_fertigem_bericht_alle_produkte_oder_keinen(self):
        a, r = self.zwei_stories()
        self.berichten(a, {"a.txt": "A\n"})
        self.kennzeichnen(r)
        self.berichten(r, {"r.txt": "R\n"}, agent="a1-autor-2")
        self.sql("DELETE FROM merge_reservierungen")
        self.sql("DELETE FROM merge_release")
        self.weitere_produkte((r, "zweites"))
        self.sql("INSERT INTO merge_reservierungen (produkt, story, runde, bis, ts) VALUES ('zweites', ?, 1, ?, 't')",
                 a, (self.uhr + timedelta(seconds=FRIST)).isoformat(timespec="seconds"))
        self.weitere_produkte((a, "zweites"))
        self.sql("DELETE FROM berichtsstaende WHERE story = ? AND produkt = ?", a, PRODUKT)  # a hält nur `zweites`
        self.fortschreiben()
        self.assertEqual(self.halter(), {"zweites": a}, "auch das freie Produkt bekommt die Release-Story nicht allein")
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: r, "zweites": r})

    def test_release_reserviert_mit_erstem_pflichtmesslauf_am_zusammengefuehrten_kopf(self):
        for zustand, auswahl in (("angefordert", ""), ("laeuft", '["tests/test_x.py"]'), ("gruen", "")):
            with self.subTest(zustand=zustand, auswahl=auswahl):
                self.sql("DELETE FROM merge_release")
                self.sql("DELETE FROM merge_reservierungen")
                if not hasattr(self, "release"):
                    self.release = self.story_bereit(pruefung="unittest")
                    self.kennzeichnen(self.release)
                    _, ordner = self.gezogen_mit_commit(self.release)
                    self.commit = self.kopf(ordner)
                self.sql("DELETE FROM messlaeufe")
                self.fortschreiben()
                self.assertEqual(self.halter(), {}, "ohne Lauf und ohne Bericht keine Reservierung")
                kennung = self.messlauf_legen(self.release, self.commit, zustand)
                self.sql("UPDATE messlaeufe SET auswahl = ? WHERE id = ?", auswahl, kennung)
                self.fortschreiben()
                self.assertEqual(self.halter(), {PRODUKT: self.release})
                self.assertEqual(len(self.beginn(self.release)), 1)

    def test_negativ_messlauf_ohne_hauptzweig_oder_rot_reserviert_nicht(self):
        story = self.story_bereit(pruefung="unittest")
        self.kennzeichnen(story)
        _, ordner = self.gezogen_mit_commit(story)
        rot = self.messen(story, self.kopf(ordner), "rot")
        self.assertEqual((self.halter(), self.beginn(story)), ({}, []), "rot")
        self.sql("DELETE FROM messlaeufe WHERE id = ?", rot)
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.messen(story, self.kopf(ordner))
        self.assertEqual((self.halter(), self.beginn(story)), ({}, []), "Kopf ohne Hauptzweig")

    def test_release_messung_vor_bericht_hauptzweig_bleibt(self):
        """Szenario S-626: eingearbeitet, vor dem Bericht gemessen; keine fremde Abnahme macht die Messung ungültig."""
        release, andere = self.zwei_stories()
        self.kennzeichnen(release)
        fence, ordner = self.gezogen_mit_commit(release)
        main = self.main_weiter({"weiter.txt": "weiter\n"})
        with self.als("a1-autor-1"):
            self.ok(werkstatt.einarbeiten_anfordern(release, fence, PRODUKT, "main"))
            lauf = self.ok(messlauf.messlauf_anfordern(release, "unittest"))["id"]
        self.assertEqual(self.halter(), {PRODUKT: release}, "schon die Anforderung reserviert")
        self.sql("UPDATE messlaeufe SET zustand = 'gruen' WHERE id = ?", lauf)
        self.berichten(andere, {"b.txt": "B\n"}, agent="a1-autor-2")
        self.bis_pruefungen(andere)
        self.nein(self.abnehmen(andere), "hauptzweig_reserviert")
        self.assertEqual(self.kopf(self.repo), main)
        self.melden(release, fence)
        self.assertEqual(self.geplant(release), ["prueflauf"], "kein erneutes Einarbeiten")
        self.bis_abnahme(release)
        self.assertEqual(self.anzahl("prueflaeufe", release), 1)

    def test_release_verdraengt_bestehende_reservierung_nicht_und_folgt_als_erste(self):
        a, b, r = self.drei_stories()
        self.berichten(a, {"a.txt": "A\n"})
        self.berichten(b, {"b.txt": "B\n"}, agent="a1-autor-2")
        self.release_vor_bericht(r)
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.bis_abnahme(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: r})
        self.assertEqual(self.anzahl("prueflaeufe", a), 1)

    def test_release_stories_untereinander_fifo(self):
        erste, zweite = self.zwei_stories()
        self.kennzeichnen(erste)
        self.kennzeichnen(zweite)
        self.berichten(zweite, {"b.txt": "B\n"}, agent="a1-autor-2")  # die später angelegte beginnt zuerst
        self.spaeter(5)
        self.berichten(erste, {"a.txt": "A\n"})
        self.assertEqual(self.halter(), {PRODUKT: zweite})
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", zweite)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: erste})

    def test_zwei_release_stories_ueberlappende_produkte_ohne_verklemmung(self):
        a, b, _, _ = self.beide_berichtet()
        self.sql("DELETE FROM merge_reservierungen")
        self.weitere_produkte((a, "zweites"), (b, "zweites"), (b, "drittes"))
        self.kennzeichnen(b)
        self.spaeter(5)
        self.kennzeichnen(a)
        self.assertEqual(self.halter(), {PRODUKT: b, "zweites": b, "drittes": b}, "FIFO nach dem Beginn, nicht nach dem Bericht")
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", b)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a, "zweites": a})

    def test_reservierung_endet_bei_rot_verworfen_und_claimverlust_vor_bericht(self):
        story = self.story_bereit(pruefung="unittest")
        _, ordner, lauf = self.release_vor_bericht(story)
        frist = self.beginn(story)[0]["bis"]
        self.sql("UPDATE messlaeufe SET zustand = 'fehler', grund = 'abgeloest' WHERE id = ?", lauf)
        self.committen_in(ordner, "neu.txt")
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: story}, "abgelöst und neuer Commit beenden sie nicht")
        rot = self.messen(story, self.kopf(ordner), "rot")
        self.assertEqual(self.halter(), {}, "roter Pflicht-Messlauf")
        self.sql("DELETE FROM messlaeufe WHERE id = ?", rot)
        self.fortschreiben()
        self.assertEqual(self.halter(), {}, "danach braucht es wieder einen Auslöser")
        self.spaeter(5)
        self.messen(story, self.kopf(ordner))
        self.assertEqual((self.halter(), self.beginn(story)[0]["bis"]), ({PRODUKT: story}, frist), "die Frist wird nicht erneuert")
        claim = self.eintrag(story)["claim_ablauf"]
        self.sql("UPDATE eintraege SET claim_ablauf = ? WHERE id = ?", self.uhr.isoformat(timespec="seconds"), story)
        self.fortschreiben()
        self.assertEqual(self.halter(), {}, "abgelaufener Claim")
        self.sql("UPDATE eintraege SET claim_ablauf = ? WHERE id = ?", claim, story)
        self.sql("DELETE FROM messlaeufe WHERE story = ?", story)
        self.messen(story, self.kopf(ordner))
        self.assertEqual(self.halter(), {PRODUKT: story})
        self.sql("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", story)
        self.fortschreiben()
        self.assertEqual(self.halter(), {}, "verworfen")

    def committen_in(self, ordner, name):
        (ordner / name).write_text("neu\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *test_einarbeiten.GIT_ICH, "commit", "--quiet", "-m", "weiter")

    def test_frist_ab_erstem_beginn_nicht_erneuert_und_hinten_einreihen(self):
        release, andere = self.zwei_stories()
        fence, _, _ = self.release_vor_bericht(release)
        self.spaeter(1000)
        self.sql("UPDATE eintraege SET claim_ablauf = ? WHERE id = ?", (self.uhr + timedelta(days=1)).isoformat(timespec="seconds"), release)
        self.melden(release, fence)
        self.berichten(andere, {"b.txt": "B\n"}, agent="a1-autor-2")
        self.spaeter(FRIST - 1001)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: release})
        self.spaeter(1)  # FRIST nach dem ersten Beginn, nicht nach dem Bericht
        self.fortschreiben()
        self.assertEqual((self.halter(), self.beginn(release)[0]["verfallen"]), ({PRODUKT: andere}, 1))
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: andere}, "nicht erneut vor der Wartenden")
        # BF-304: auch nach einer Rückgabe (neue Runde) keine neue Frist und nicht vor der Wartenden
        erst = self.beginn(release)[0]
        self.zurueckgeben_als_po(release)
        fence, ordner = self.neu_ziehen(release)
        self.messen(release, self.kopf(ordner))
        self.melden(release, fence)
        self.assertEqual(self.halter(), {PRODUKT: andere})
        self.assertEqual([(z["beginn"], z["bis"], z["verfallen"]) for z in self.beginn(release)], [(erst["beginn"], erst["bis"], 1)])

    def neu_ziehen(self, story):
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        return fence, ordner

    def zurueckgeben_als_po(self, story):
        with self.als("a1-po"):
            self.ok(backlog.zurueckgeben(story, "Bau", ursache="bau"))
        self.fortschreiben()

    def test_neue_runde_behaelt_beginn_und_frist_und_braucht_einen_ausloeser(self):
        release = self.story_bereit(pruefung="unittest")
        self.release_vor_bericht(release)
        erst = self.beginn(release)[0]
        self.spaeter(1000)
        self.zurueckgeben_als_po(release)
        _, ordner = self.neu_ziehen(release)
        self.sql("DELETE FROM messlaeufe WHERE story = ?", release)
        self.fortschreiben()
        self.assertEqual(self.halter(), {}, "die Rückgabe hat sie beendet; ohne neuen Auslöser keine Reservierung")
        self.messen(release, self.kopf(ordner))
        self.assertEqual(self.halter(), {PRODUKT: release})
        self.assertEqual([(z["beginn"], z["bis"], z["runde"]) for z in self.beginn(release)], [(erst["beginn"], erst["bis"], erst["runde"] + 1)])

    def test_negativ_frist_ablauf_waehrend_rueckgabe_nicht_erneuert(self):
        """BF-304: Läuft die Frist ab, während die Story zurück ist, hat sie in der neuen Runde weder eine neue Frist noch Vorrang."""
        release = self.story_bereit(pruefung="unittest")
        self.release_vor_bericht(release)
        erst = self.beginn(release)[0]
        self.zurueckgeben_als_po(release)
        self.spaeter(FRIST)
        _, ordner = self.neu_ziehen(release)
        self.messen(release, self.kopf(ordner))
        self.assertEqual(self.halter(), {}, "keine neue Release-Reservierung vor dem Bericht")
        self.assertEqual([(z["beginn"], z["bis"], z["verfallen"]) for z in self.beginn(release)], [(erst["beginn"], erst["bis"], 1)])

    def test_negativ_story_ohne_kennzeichen_oder_nur_mit_freitext_ueberholt_nicht(self):
        a, b, c = self.drei_stories()
        self.sql("UPDATE eintraege SET was = 'Release-E7: dringendes Release', wozu = 'Release' WHERE id = ?", c)
        self.berichten(a, {"a.txt": "A\n"})
        self.spaeter(5)
        self.berichten(b, {"b.txt": "B\n"}, agent="a1-autor-2")
        self.spaeter(5)
        self.berichten(c, {"c.txt": "C\n"})
        self.sql("UPDATE eintraege SET status = 'zurueck', bericht_fertig = 0 WHERE id = ?", a)
        self.fortschreiben()
        self.assertEqual((self.halter(), self.beginn(c)), ({PRODUKT: b}, []))

    def test_negativ_kennzeichen_nicht_durch_t_ut(self):
        story = self.story_bereit()
        feature = self.eintrag(story)["parent"]
        for ziel in (story, feature):
            with self.subTest(ziel=ziel), self.als("a1-autor-1"):
                self.nein(backlog.release_kennzeichnen(ziel, True), "release_nur_po")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM release_kennzeichen").fetchone()[0], 0)
        self.kennzeichnen(story)
        with self.als("a1-autor-1"):
            self.nein(backlog.release_kennzeichnen(story, False), "release_nur_po")
        with kern.lesen() as db:
            self.assertTrue(mergequeue.ist_release(db, self.eintrag(story)))
        self.kennzeichnen(story, False)  # Gegenprobe: der T-PO darf
        with self.als("einheit-a-po"):
            self.ok(backlog.release_kennzeichnen(feature, True))
        with kern.lesen() as db:
            self.assertTrue(mergequeue.ist_release(db, self.eintrag(story)), "das Kennzeichen des Features gilt für die Story")

    def test_negativ_abnahme_anderer_story_waehrend_release_reservierung_verweigert(self):
        release, andere = self.zwei_stories()
        self.release_vor_bericht(release)
        self.berichten(andere, {"b.txt": "B\n"}, agent="a1-autor-2")
        self.bis_pruefungen(andere)
        vorher, main, rueckgaben = self.eintrag(andere), self.kopf(self.repo), self.anzahl("rueckgaben", andere, "eintrag")
        self.nein(self.abnehmen(andere), "hauptzweig_reserviert")
        nachher = self.eintrag(andere)
        self.assertEqual([nachher[k] for k in ("status", "runde", "auto_rueckgaben")], [vorher[k] for k in ("status", "runde", "auto_rueckgaben")])
        self.assertEqual((self.anzahl("rueckgaben", andere, "eintrag"), self.kopf(self.repo)), (rueckgaben, main))
        self.assertNotIn("einarbeiten", self.geplant(andere))

    def test_negativ_nicht_zusammengefuehrter_commit_nicht_vorgespult(self):
        story = self.story_bereit(pruefung="unittest")
        self.kennzeichnen(story)
        self.berichten(story, {"a.txt": "A\n"})
        self.bis_pruefungen(story)
        main = self.main_weiter({"weiter.txt": "weiter\n"})
        self.nein(self.abnehmen(story), "hauptzweig_weiter")
        self.assertEqual((self.kopf(self.repo), self.eintrag(story)["status"]), (main, "geprueft_aussen"))

    def test_release_ende_und_frist_wie_s637(self):
        """Ende wie bei S-637 nach dem Bericht: Fristablauf (danach hinten einreihen), rote Schlussmessung, Rückgabe und Abnahme."""
        a, b, c = self.drei_stories()
        for story in (a, b, c):
            self.kennzeichnen(story)
        self.berichten(a, {"a.txt": "A\n"})
        self.spaeter(5)
        baum_b = self.berichten(b, {"b.txt": "B\n"}, agent="a1-autor-2")
        self.spaeter(5)
        self.berichten(c, {"c.txt": "C\n"})
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.spaeter(FRIST - 10)  # die Frist von a ist um, die von b und c noch nicht
        self.fortschreiben()
        self.assertEqual((self.halter(), self.beginn(a)[0]["verfallen"]), ({PRODUKT: b}, 1), "Fristablauf")
        rot = self.messen(b, self.kopf(baum_b), "rot")
        self.assertEqual(self.halter(), {PRODUKT: c}, "rot nach dem Bericht")
        self.sql("UPDATE eintraege SET status = 'zurueck', bericht_fertig = 0 WHERE id = ?", c)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a}, "Rückgabe; a zählt nach dem Fristablauf wie jede andere und ist wieder dran")
        self.sql("DELETE FROM messlaeufe WHERE id = ?", rot)
        self.bis_abnahme(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})
        self.ok(self.schritt(b))
        self.bis_abnahme(b)
        self.fortschreiben()
        self.assertEqual(self.halter(), {}, "Abnahme")

    def test_gruender_patch_bei_release_reservierung_unberuehrt(self):
        """Notfallpatch vor dem Bericht (die Plattform arbeitet ein, bei Konflikt der T-UT) und nach dem Bericht (der Takt arbeitet einmal ein)."""
        story = self.story_bereit(pruefung="unittest")
        fence, ordner, lauf = self.release_vor_bericht(story)
        patch = self.main_weiter({"patch.txt": "Patch\n"})  # vor dem Bericht
        self.fortschreiben()
        self.assertEqual((self.halter(), self.kopf(self.repo)), ({PRODUKT: story}, patch))
        self.sql("UPDATE messlaeufe SET zustand = 'fehler', grund = 'abgeloest' WHERE id = ?", lauf)
        self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet", "die Plattform arbeitet ein")
        self.git(ordner, "merge-base", "--is-ancestor", patch, "HEAD")
        self.assertEqual((self.halter(), self.eintrag(story)["runde"]), ({PRODUKT: story}, 1))
        self.assertNotIn("einarbeiten", self.geplant(story))
        konflikt = self.main_weiter({"a.txt": "anders\n"})  # Konflikt vor dem Bericht: Das ist Sache des T-UT
        self.fortschreiben()
        self.assertNotIn("einarbeiten", self.geplant(story))
        self.assertEqual((self.halter(), self.kopf(self.repo)), ({PRODUKT: story}, konflikt))
        self.git(ordner, *test_einarbeiten.GIT_ICH, "merge", "--quiet", "--no-edit", "-X", "ours", konflikt)  # der T-UT löst den Konflikt
        self.melden(story, fence)
        vorher = len(self.zeilen(story))
        danach = self.main_weiter({"patch2.txt": "Patch\n"})  # nach dem fertigen Bericht
        self.fortschreiben()
        self.assertEqual((self.halter(), self.kopf(self.repo)), ({PRODUKT: story}, danach))
        self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet", "der Takt arbeitet ein")
        self.git(ordner, "merge-base", "--is-ancestor", danach, "HEAD")
        self.assertEqual((self.halter(), len(self.zeilen(story)) - vorher, self.eintrag(story)["runde"]), ({PRODUKT: story}, 1, 1))
        self.assertNotIn("einarbeiten", self.geplant(story))
        eingearbeitet = self.kopf(ordner)  # die Abnahme räumt den Arbeitsbaum
        self.bis_abnahme(story)
        self.assertEqual((self.kopf(self.repo), self.eintrag(story)["status"]), (eingearbeitet, "abgenommen"))

    def test_eine_schlussmessung_release_und_zwei_stories(self):
        a, b, r = self.drei_stories()
        self.berichten(a, {"a.txt": "A\n"})
        self.spaeter(5)
        self.berichten(b, {"b.txt": "B\n"}, agent="a1-autor-2")
        self.spaeter(5)
        self.kennzeichnen(r)
        self.berichten(r, {"r.txt": "R\n"})
        self.bis_abnahme(a)
        for story in (r, b):
            self.fortschreiben()
            self.assertEqual(self.halter(), {PRODUKT: story})
            self.ok(self.schritt(story))
            self.bis_abnahme(story)
        self.assertEqual([self.anzahl("prueflaeufe", s) for s in (a, r, b)], [1, 1, 1])


class OffeneVorgaengerin(ReleaseTest):
    """S-705 (d): Eine Vorgängerin, die weder abgenommen noch verworfen ist, sperrt Abnahme und Vorspulen."""

    def mit_offener_vorgaengerin(self):
        story, vorher = self.zwei_stories()
        baum = self.berichten(story, {"a.txt": "A\n"})
        self.bis_pruefungen(story)
        self.sql("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', 't')", story, vorher)
        return story, vorher, self.kopf(baum)

    def test_negativ_offene_vorgaengerin_nicht_abgenommen(self):
        story, _, _ = self.mit_offener_vorgaengerin()
        main = self.kopf(self.repo)
        self.nein(self.abnehmen(story), "vorgaenger_offen")
        self.assertEqual((self.eintrag(story)["status"], self.kopf(self.repo)), ("geprueft_aussen", main))

    def test_negativ_offene_vorgaengerin_nicht_vorgespult(self):
        story, _, commit = self.mit_offener_vorgaengerin()
        main = self.kopf(self.repo)
        befunde = integration.objekte_vorab([PRODUKT])  # nie in einer offenen Transaktion
        with self.assertRaises(kern.Verweigert) as fehler:
            with kern.transaktion() as db:
                integration.vorspulen(story, {PRODUKT: commit}, befunde, db=db)
        self.assertEqual((fehler.exception.grund, self.kopf(self.repo)), ("vorgaenger_offen", main))

    def test_verworfene_vorgaengerin_gibt_abnahme_frei(self):
        story, vorher, commit = self.mit_offener_vorgaengerin()
        self.sql("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", vorher)
        self.ok(self.abnehmen(story))
        self.assertEqual(self.kopf(self.repo), commit)
