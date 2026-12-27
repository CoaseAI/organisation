"""OPL-202 (Fall S-863, AS-481): Die Merge-Reservierung hält nicht, solange die Story auf einen Menschen wartet. Echte temporäre git-Repos und injizierte Uhr
wie in `test_merge_queue.py` (Basisklasse `ReleaseTest`), Außenschritte als Zeilen wie in `test_is_alive_eskalation.py`.

k1: Wer auf einen offenen Außenschritt eines Menschen wartet, reserviert nicht und hält keinen Platz vor; sein `seit` bleibt. k2: Eine bestehende Reservierung
endet mit `wartet_auf_mensch` (nicht `frist`, nicht hinten), Nachweis mit Produkten und Außenschritt-IDs. k3: Nach dem Außenschritt reserviert die Story wieder
regulär (FIFO). k4: Release-Vorrang und Frist bleiben, ein Agenten-Schritt hält nicht an, ein laufender Merge behält die Reservierung. k5: Is-alive nennt den
Halter.
Nachbesserung 1: N1 kein Einarbeiten beim Warten, Ausnahme nur bei Warten nach der Einarbeitung; N2 Is-alive ohne plan und git; N3 nur die Quelle der
Außenschritte; N4 verworfener Außenschritt und verworfener Bezug."""
from unittest import mock

from test_merge_queue import FRIST, ReleaseTest
from test_prueflauf import PRODUKT

import aussen
import is_alive
import is_alive_wecken
import kern
import menschwarten
import mergequeue
import prueflauf
import takt


class MenschWartenTest(ReleaseTest):
    def aussen(self, story, bediener="gruender", art="werkzeug"):
        """Ein offener Außenschritt an der Story, als Zeile (wie `test_is_alive_eskalation`). Liefert die Kennung."""
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "AS")
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                       "VALUES (?, ?, ?, 'Windows-Nachweis', 'Log', ?, '', '[]', '', 'anfrage', 'a1-po', ?)", (kennung, art, story, bediener, kern.jetzt_iso()))
        return kennung

    def aussen_ende(self, kennung, status="abgeschlossen"):
        self.sql("UPDATE aussenschritte SET status = ? WHERE id = ?", status, kennung)

    def seit(self, story):
        with kern.lesen() as db:
            zeile = db.execute("SELECT seit, rowid FROM merge_warteschlange WHERE story = ?", (story,)).fetchone()
        return tuple(zeile) if zeile else None

    def enden(self, story=None):
        return [e["daten"] for e in self.kette() if e["art"] == "mergequeue.ende" and story in (None, e["daten"]["story"])]

    def reserviert_bis(self, story):
        with kern.lesen() as db:
            return {z["produkt"]: z["bis"] for z in db.execute("SELECT produkt, bis FROM merge_reservierungen WHERE story = ?", (story,))}

    def berichteter_commit(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT commit_hash FROM berichtsstaende WHERE story = ? AND produkt = ?", (story, PRODUKT)).fetchone()[0]

    def merge_laeuft(self, story, zustand="angefordert"):
        """Die Plattform hat eingearbeitet: Der berichtete Stand ist der Merge-Commit dieser Runde, die Schlussmessung daran ist offen. Danach eine Sekunde
        später (Nachbesserung N1: Nur ein Außenschritt, der nach der Einarbeitung angelegt ist, lässt die Reservierung stehen)."""
        commit = self.berichteter_commit(story)
        self.sql("INSERT INTO einarbeitungen (id, story, runde, produkt, von_commit, nach_commit, main_sha, zeit) VALUES ('EI-901', ?, 1, ?, 'alt', ?, 'main', ?)",
                 story, PRODUKT, commit, kern.jetzt_iso())
        lauf = self.messlauf_legen(story, commit, zustand)
        self.spaeter(1)
        return lauf


class Reservieren(MenschWartenTest):
    def test_s202_k1_reserviert_nicht_bei_offenem_aussenschritt(self):
        a, b, _, _ = self.beide_berichtet()
        self.sql("DELETE FROM merge_reservierungen")
        platz = self.seit(a)
        self.aussen(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b}, "a reserviert nicht und hält keinen Platz vor, b ist dran")
        self.assertEqual(self.seit(a), platz, "der Platz von a in der Warteschlange bleibt")
        self.assertEqual(self.enden(), [])

    def test_s202_k2_bestehende_reservierung_endet_mit_wartet_auf_mensch(self):
        a, b, _, _ = self.beide_berichtet()
        self.assertEqual(self.halter(), {PRODUKT: a})
        platz = self.seit(a)
        kennung = self.aussen(a)
        self.fortschreiben()
        self.assertEqual(self.enden(a), [{"story": a, "runde": 1, "grund": mergequeue.GRUND_MENSCH, "produkte": [PRODUKT], "aussenschritte": [kennung]}])
        self.assertEqual(mergequeue.GRUND_MENSCH, "wartet_auf_mensch")
        self.assertEqual(self.seit(a), platz, "kein Hintenanstellen")
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_s202_k2_auch_nach_fristablauf_wartet_auf_mensch_statt_frist(self):
        a, b, _, _ = self.beide_berichtet()
        platz = self.seit(a)
        self.spaeter(FRIST + 1)
        self.aussen(a)
        self.fortschreiben()
        self.assertEqual([e["grund"] for e in self.enden(a)], [mergequeue.GRUND_MENSCH], "nicht frist")
        self.assertEqual(self.seit(a), platz, "nicht hinten eingereiht wie nach Fristablauf")

    def test_s202_k2_naechste_story_bekommt_den_hauptzweig(self):
        a, b, _, _ = self.beide_berichtet()
        self.bis_pruefungen(b)
        self.nein(self.abnehmen(b), "hauptzweig_reserviert")  # Gegenprobe vorher: a hält
        self.aussen(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})
        m = kern.modell()
        with kern.lesen() as db:
            self.assertEqual(mergequeue.sperre(db, m, b, [PRODUKT]), {})
            self.assertEqual(mergequeue.sperre(db, m, a, [PRODUKT]), {PRODUKT: b}, "a wartet jetzt hinter b")
        self.assertEqual(self.ok(self.abnehmen(b))["hauptzweig"][0]["produkt"], PRODUKT, "b kommt in den Hauptzweig")


class NachDemAussenschritt(MenschWartenTest):
    def test_s202_k3_nach_erledigung_reserviert_die_erste_vor_spaeter_eingereihten(self):
        a, b, c = self.drei_stories()
        self.berichten(a, {"a.txt": "A\n"})
        self.spaeter(5)
        self.berichten(b, {"b.txt": "B\n"}, agent="a1-autor-2")
        self.spaeter(5)
        self.berichten(c, {"c.txt": "C\n"})
        self.assertEqual(self.halter(), {PRODUKT: a})
        kennung = self.aussen(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})
        self.aussen_ende(kennung)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b}, "eine bestehende Reservierung wird nicht verdrängt")
        self.sql("UPDATE eintraege SET status = 'zurueck', bericht_fertig = 0 WHERE id = ?", b)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a}, "a steht wieder vorne, vor der später eingereihten c")

    def test_s202_k3_abgelehnter_aussenschritt_reserviert_wieder_wenn_frei(self):
        a, b, _, _ = self.beide_berichtet()
        kennung = self.aussen(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})
        self.aussen_ende(kennung, "abgelehnt")
        self.sql("UPDATE eintraege SET status = 'zurueck', bericht_fertig = 0 WHERE id = ?", b)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.assertEqual([e["grund"] for e in self.enden(a)], [mergequeue.GRUND_MENSCH])


class Grenzen(MenschWartenTest):
    def test_s202_k4_negativ_agenten_aussenschritt_haelt_weiter(self):
        a, b, _, _ = self.beide_berichtet()
        kennung = self.aussen(a, bediener="a1-autor-2")
        with kern.lesen() as db:
            self.assertEqual([e["an"] for e in menschwarten.liste(db) if e["kennung"] == kennung], ["a1-autor-2"], "kein Mensch führt ihn aus")
        self.fortschreiben()
        self.assertEqual((self.halter(), self.enden(a)), ({PRODUKT: a}, []), "ein Agent hält nicht an")
        self.sql("UPDATE aussenschritte SET bediener = 'gruender' WHERE id = ?", kennung)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b}, "Gegenprobe: derselbe Schritt bei Gruender hält an")

    def test_s202_k4_negativ_go_schritt_haelt_nicht_an(self):
        a, b, _, _ = self.beide_berichtet()
        self.aussen(a, art="go")
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a}, "ein go-Schritt sperrt seine Story nicht (aussen.wartend)")
        self.aussen(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b}, "Gegenprobe")

    def test_s202_k4_release_vorrang_und_frist_unveraendert(self):
        a, _, r = self.drei_stories()
        self.kennzeichnen(r)
        self.berichten(r, {"r.txt": "R\n"})
        self.spaeter(5)
        self.berichten(a, {"a.txt": "A\n"}, agent="a1-autor-2")
        self.assertEqual(self.halter(), {PRODUKT: r})
        vorher = self.beginn(r)
        kennung = self.aussen(r)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a}, "auch die Release-Story hält nicht, solange sie auf einen Menschen wartet")
        self.assertEqual([e["grund"] for e in self.enden(r)], [mergequeue.GRUND_MENSCH])
        self.assertEqual(self.beginn(r), vorher, "Beginn, Frist, aktiv und verfallen in merge_release unverändert")
        self.aussen_ende(kennung)
        self.sql("UPDATE eintraege SET status = 'zurueck', bericht_fertig = 0 WHERE id = ?", a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: r})
        self.assertEqual(self.reserviert_bis(r), {PRODUKT: vorher[0]["bis"]}, "die Release-Frist wird nicht erneuert")
        self.assertEqual(self.beginn(r), vorher)

    def test_s202_k4_laufender_merge_behaelt_die_reservierung(self):
        a, b, _, _ = self.beide_berichtet()
        lauf = self.merge_laeuft(a)
        self.aussen(a)
        for zustand in mergequeue.MESSUNG_LAEUFT:
            with self.subTest(zustand=zustand):
                self.sql("UPDATE messlaeufe SET zustand = ? WHERE id = ?", zustand, lauf)
                self.fortschreiben()
                self.assertEqual((self.halter(), self.enden(a)), ({PRODUKT: a}, []))
        self.sql("UPDATE messlaeufe SET zustand = 'gruen' WHERE id = ?", lauf)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b}, "nach der Schlussmessung gilt k1 wieder")
        self.assertEqual([e["grund"] for e in self.enden(a)], [mergequeue.GRUND_MENSCH])

    def test_s202_k4_negativ_offene_messung_ohne_merge_haelt_nicht(self):
        a, b, _, _ = self.beide_berichtet()
        self.messlauf_legen(a, self.berichteter_commit(a), "angefordert")  # kein Merge-Commit der Plattform
        self.aussen(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})


class IsAlive(MenschWartenTest):
    def reagieren(self):
        return is_alive_wecken.reagieren(kern.modell(), takt._naechster_akteur, [], [], [])

    def eintraege(self, story):
        return [e["daten"] for e in self.kette() if e["art"] == is_alive_wecken.EINTRAG and e["daten"]["story"] == story]

    def eskalationstext(self, story):
        with kern.lesen() as db:
            zeilen = [dict(z) for z in db.execute("SELECT * FROM nachrichten WHERE vorgang = ? AND code = 'escalation.raise'", (story,))]
        self.assertEqual(len(zeilen), 1)
        return " ".join(str(w) for w in zeilen[0].values())

    def eskalieren(self):
        self.spaeter(2 * 3600)  # alle Fristen der Begründungen (höchstens 60 min) sind abgelaufen, die Reservierung (4 h) nicht
        self.reagieren()
        self.spaeter(11 * 60)  # über `pruefabstand_min`
        self.reagieren()

    def test_s202_k5_is_alive_nennt_den_halter(self):
        a, b, _, _ = self.beide_berichtet()
        bis = self.reserviert_bis(a)[PRODUKT]
        self.eskalieren()
        letzter = self.eintraege(b)[-1]
        self.assertEqual(letzter["reaktion"], "eskaliert")
        self.assertEqual(letzter["hauptzweig_reserviert"], [{"story": a, "runde": 1, "produkt": PRODUKT, "bis": bis}])
        text = self.eskalationstext(b)
        for teil in ("hauptzweig_reserviert", a, f"Produkt {PRODUKT}", f"bis {bis}", "Runde 1"):
            self.assertIn(teil, text)
        self.assertNotIn("wartet auf Menschen", text)
        self.assertTrue(all("hauptzweig_reserviert" not in e for e in self.eintraege(a)), "a selbst wartet auf keinen Halter")

    def test_s202_k5_is_alive_nennt_die_aussenschritte_des_halters(self):
        a, b, _, _ = self.beide_berichtet()
        bis = self.reserviert_bis(a)[PRODUKT]
        self.merge_laeuft(a)  # k4: a behält die Reservierung, obwohl es auf Gruender wartet
        kennung = self.aussen(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.eskalieren()
        letzter = self.eintraege(b)[-1]
        self.assertEqual(letzter["reaktion"], "eskaliert")
        self.assertEqual(letzter["hauptzweig_reserviert"], [{"story": a, "runde": 1, "produkt": PRODUKT, "bis": bis, "aussenschritte": [kennung]}])
        self.assertIn(f"wartet auf Menschen: {kennung}", self.eskalationstext(b))


class Einarbeiten(MenschWartenTest):
    """Nachbesserung N1: Wer schon vor dem Einarbeiten auf einen Menschen wartet, wird nicht eingearbeitet und reserviert nicht über die Schlussmessung."""

    def schlussmessungen(self, story):
        with kern.lesen() as db:
            return [z["id"] for z in db.execute("SELECT id FROM messlaeufe WHERE story = ? AND commit_hash = ?", (story, self.berichteter_commit(story)))]

    def test_s202_n1_wartende_story_wird_nicht_eingearbeitet_und_reserviert_nicht(self):
        story = self.story_bereit(pruefung="unittest")
        ordner = self.berichten(story, {"a.txt": "A\n"})
        alt = self.kopf(ordner)
        self.main_weiter({"weiter.txt": "weiter\n"})
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story]
        self.assertEqual([a["art"] for a in arbeit], ["einarbeiten"], "Gegenprobe: ohne Außenschritt plant der Takt das Einarbeiten")
        kennung = self.aussen(story)
        self.fortschreiben()
        self.assertEqual(self.halter(), {})
        self.assertEqual(self.geplant(story), [], "der Takt plant für die wartende Story nichts")
        self.assertIn({"gegenstand": story, "grund": "aussenschritt", "aussenschritt": kennung}, takt.faellige_arbeit()[1])
        antwort = self.ok(takt._einarbeiten(arbeit[0]))  # die Arbeit aus dem Durchgang vor dem Außenschritt
        self.assertEqual(antwort, {"story": story, "status": "wartet_auf_mensch", "aussenschritte": [kennung]})
        self.assertEqual((self.kopf(ordner), self.zeilen(story), self.schlussmessungen(story)), (alt, [], []), "kein Merge, keine Einarbeitung, keine Messung")
        self.assertEqual(self.halter(), {}, "und keine Reservierung über die Schlussmessung")
        self.fortschreiben()
        self.assertEqual(self.halter(), {})
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (f"einarbeiten::{story}",)).fetchone(), None, "kein Versuch")

    def test_s202_n1_aussenschritt_nach_dem_einarbeiten_bei_laufender_schlussmessung_behaelt_die_reservierung(self):
        story = self.story_bereit(pruefung="unittest")
        self.berichten(story, {"a.txt": "A\n"})
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        self.assertEqual([z["nach_commit"] for z in self.zeilen(story)], [self.berichteter_commit(story)], "der berichtete Stand ist der Merge-Commit")
        laeufe = self.schlussmessungen(story) or [self.messlauf_legen(story, self.berichteter_commit(story), "angefordert")]  # Schlussmessung offen
        self.assertEqual(self.halter(), {PRODUKT: story})
        self.spaeter(1)
        kennung = self.aussen(story)
        self.fortschreiben()
        self.assertEqual((self.halter(), self.enden(story)), ({PRODUKT: story}, []), "der Merge läuft, das Warten kam danach")
        for lauf in laeufe:
            self.sql("UPDATE messlaeufe SET zustand = 'gruen' WHERE id = ?", lauf)
        self.fortschreiben()
        self.assertEqual(self.halter(), {}, "nach der Schlussmessung gilt k1")
        self.assertEqual(self.enden(story), [{"story": story, "runde": 1, "grund": mergequeue.GRUND_MENSCH, "produkte": [PRODUKT], "aussenschritte": [kennung]}])

    def test_s202_n1_aussenschritt_vor_dem_einarbeiten_keine_reservierung(self):
        a, b, _, _ = self.beide_berichtet()
        vorher = self.aussen(a)
        self.spaeter(1)
        self.merge_laeuft(a)  # eingearbeitet und Schlussmessung offen, die Story wartete aber schon vorher
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})
        self.assertEqual([e["aussenschritte"] for e in self.enden(a)], [[vorher]])
        self.sql("DELETE FROM merge_reservierungen")
        nachher = self.aussen(a, bediener="sparring")  # dazu einer nach dem Einarbeiten: Es wartet nicht jeder erst danach
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})
        with kern.lesen() as db:
            self.assertEqual(mergequeue.menschen_warten(db)[a], [vorher, nachher])

    def test_s202_n1_negativ_gleicher_zeitpunkt_zaehlt_nicht_als_danach(self):
        a, b, _, _ = self.beide_berichtet()
        commit = self.berichteter_commit(a)
        self.sql("INSERT INTO einarbeitungen (id, story, runde, produkt, von_commit, nach_commit, main_sha, zeit) VALUES ('EI-902', ?, 1, ?, 'alt', ?, 'main', ?)",
                 a, PRODUKT, commit, kern.jetzt_iso())
        self.messlauf_legen(a, commit, "angefordert")
        self.aussen(a)  # dieselbe Sekunde
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})


class IsAliveOhneGit(MenschWartenTest):
    def test_s202_n2_hauptzweig_halter_ruft_kein_git_und_kein_plan(self):
        a, b, _, _ = self.beide_berichtet()
        bis = self.reserviert_bis(a)[PRODUKT]
        kennung = self.aussen(a)  # noch vor dem nächsten fortschreiben: der Halter wartet auf Gruender
        with mock.patch.object(prueflauf, "koepfe", side_effect=AssertionError("git")) as koepfe, \
                mock.patch.object(mergequeue, "plan", side_effect=AssertionError("plan")) as plan:
            with kern.transaktion() as db:  # wie in `is_alive_wecken._bei_steht`
                halter = is_alive.hauptzweig_halter(db, self.eintrag(b), kern.modell())
        koepfe.assert_not_called()
        plan.assert_not_called()
        self.assertEqual(halter, [{"story": a, "runde": 1, "produkt": PRODUKT, "bis": bis, "aussenschritte": [kennung]}])
        with kern.lesen() as db:
            self.assertEqual(is_alive.hauptzweig_halter(db, self.eintrag(a)), [], "a selbst hat keinen Halter")


class NurAussenschritte(MenschWartenTest):
    def test_s202_n3_kaputte_andere_quelle_bricht_plan_nicht(self):
        a, b, _, _ = self.beide_berichtet()
        kennung = self.aussen(a)

        def kaputt(db, jetzt):
            raise KeyError("warten")  # wie menschwarten.py bei `warten: false` in einer anderen Quelle

        with mock.patch.object(menschwarten, "QUELLEN", (menschwarten._aussenschritte, kaputt)):
            with kern.lesen() as db:
                with self.assertRaises(KeyError):
                    menschwarten.liste(db)  # Gegenprobe: die ganze Warteschlange scheitert
                m = kern.modell()
                self.assertEqual(mergequeue.menschen_warten(db), {a: [kennung]})
                self.assertEqual(mergequeue.sperre(db, m, b, [PRODUKT]), {})
            self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})
        self.assertEqual([e["grund"] for e in self.enden(a)], [mergequeue.GRUND_MENSCH])
        self.assertEqual([e for e in self.kette() if e["art"] == "mergequeue.menschwarten_fehler"], [])

    def test_s202_n3_negativ_kaputte_aussenschritt_quelle_wartet_nicht_mit_nachweis(self):
        a, b, _, _ = self.beide_berichtet()
        self.aussen(a)
        with mock.patch.object(menschwarten, "_aussenschritte", side_effect=KeyError("frist")):
            with kern.lesen() as db:
                self.assertEqual(mergequeue.menschen_warten(db), {})
                self.assertEqual(mergequeue.plan(db, kern.modell())["menschwarten_fehler"], "KeyError")
            self.fortschreiben()
        self.assertEqual((self.halter(), self.enden(a)), ({PRODUKT: a}, []), "lieber wartet nicht als eine Queue, die scheitert")
        fehler = [e for e in self.kette() if e["art"] == "mergequeue.menschwarten_fehler"]
        self.assertEqual([(e["ergebnis"], e["daten"]["fehler"], e["daten"]["folge"]) for e in fehler], [("REFUSED", "KeyError", "wartet_nicht")])
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b}, "Gegenprobe: mit heiler Quelle wartet a wieder")


class Verworfen(MenschWartenTest):
    def test_s202_n4_verworfener_aussenschritt_reserviert_danach_wieder(self):
        a, b, _, _ = self.beide_berichtet()
        kennung = self.aussen(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})
        self.assertEqual(aussen._ablehnen("mensch:sparring", "sparring", "sparring", kennung, "verworfen")["status"], "abgelehnt")  # Kern von ablehnen_mensch
        with kern.lesen() as db:
            self.assertEqual(mergequeue.menschen_warten(db), {})
        self.sql("UPDATE eintraege SET status = 'zurueck', bericht_fertig = 0 WHERE id = ?", b)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a}, "a reserviert wieder, sein Platz ist der alte")

    def test_s202_n4_verworfener_bezug_wartet_nicht(self):
        a, b, _, _ = self.beide_berichtet()
        self.aussen(b)
        with kern.lesen() as db:
            self.assertEqual(list(mergequeue.menschen_warten(db)), [b], "Gegenprobe")
        self.sql("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", b)
        with kern.lesen() as db:
            self.assertEqual(mergequeue.menschen_warten(db), {}, "auf einen verworfenen Bezug wartet niemand")
        self.sql("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", a)
        self.fortschreiben()
        self.assertEqual([e["grund"] for e in self.enden(a)], ["beendet"], "die Reservierung endet als beendet, nicht als wartet_auf_mensch")
