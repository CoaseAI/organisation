"""S-473 (Z-38 A-k24 Teil 5, T-99): der Etappenlauf. Nach der letzten Story einer Etappe misst die Plattform die volle Suite am Hauptzweig; bis Grün steht die
Abnahme unter Vorbehalt und die Etappe bleibt offen; Rot heißt Merge-Stopp, Bisektion und Rückgabe. Echte temporäre git-Repos wie in `test_einarbeiten`; ersetzt
ist nur die Sandbox: Die Suite eines Commits ist rot, wenn er `fehler.txt` enthält und der Test sie scharf stellt."""
import contextlib
import json
import subprocess
import unittest
from datetime import timedelta
from unittest import mock

import test_einarbeiten  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
from hilfe import FirmaTest, schreibe_json
from test_prueflauf import PRODUKT

import backlog
import etappenlauf
import integration
import is_alive
import is_alive_wecken
import kern
import mergequeue
import messlauf
import planung
import prueflauf
import takt

SUITE = "unittest"


class EtappenlaufTest(test_einarbeiten.EinarbeitenTest):
    """Zwei Stories (a, b) in Etappe 1, eine (c) in Etappe 2, alle berichtet; danach sind die Pflicht-Suiten eingeschaltet. Gegenstand ist nicht das Tor am
    Bericht (`test_messen_gestuft`)."""
    scharf, infra = True, False
    mit_f3 = mit_d = False  # b unter einem zweiten Feature derselben Etappe; d, eine geplante Story in Etappe 2

    def aufbauen(self, dateien_a=None, dateien_b=None):
        self.f1 = self.feature_bereit()
        with kern.lesen() as db:
            ziel = db.execute("SELECT parent FROM eintraege WHERE id = ?", (self.f1,)).fetchone()["parent"]
        self.f2 = self.feature_bereit(ziel, etappe="2")
        self.f3 = self.feature_bereit(ziel) if self.mit_f3 else self.f1
        self.a = self.story_bereit(self.f1, freigeben=False)
        self.b = self.story_bereit(self.f3, freigeben=False)
        self.d = self.story_bereit(self.f2, freigeben=False) if self.mit_d else None
        self.c = self.story_bereit(self.f2)
        self.p = self.planung_von(self.f1)["id"]
        self.berichten(self.a, dateien_a or {"a.txt": "A\n"})
        self.berichten(self.b, dateien_b or {"b.txt": "B\n"}, agent="a1-autor-2")
        self.vor_zustimmung(SUITE)

    def vor_zustimmung(self, *suiten):
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        zeilen = [z for z in m["platforms"].get("produkt_pruefungen") or [] if z["produkt"] != PRODUKT]
        m["platforms"]["produkt_pruefungen"] = zeilen + ([{"produkt": PRODUKT, "pruefungen": [], "vor_zustimmung": list(suiten), "quelle": "Test"}] if suiten else [])
        schreibe_json(kern.modell_pfad(), m)

    def bericht_ohne_tor(self, story, dateien, agent="a1-autor-1"):
        self.vor_zustimmung()
        try:
            return self.berichten(story, dateien, agent=agent)
        finally:
            self.vor_zustimmung(SUITE)

    def suite(self, pruefung, produkt, commit, m, **rest):
        if self.infra:
            return {"ergebnis": "fehler", "grund": "lauf_abgebrochen", "ausgabe": "", "dauer_ms": 1, "befund": {}}
        rot = self.scharf and "fehler.txt" in self.git(self.repo, "ls-tree", "--name-only", commit).split()
        return {"ergebnis": "rot" if rot else "gruen", "grund": "exit 1" if rot else "", "ausgabe": "", "dauer_ms": 1, "befund": {}}

    def messlaeufe_ausfuehren(self):
        """Alle angeforderten Messläufe über den echten Weg des Takts, nur die Sandbox ist ersetzt. Liefert die gemessenen Commits."""
        with kern.lesen() as db:
            offen = kern.zeilen(db.execute("SELECT id, commit_hash FROM messlaeufe WHERE zustand = 'angefordert' ORDER BY rowid"))
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=self.suite):
            for lauf in offen:
                self.ok(messlauf.ausfuehren(lauf["id"]))
        return [z["commit_hash"] for z in offen]

    def schreiten(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            return etappenlauf.fortschreiben(kern.modell())

    def durchlaufen(self):
        """Takt und Messläufe im Wechsel, bis nichts mehr zu messen ist. Liefert den jüngsten Etappenlauf."""
        for _ in range(30):
            bewegt = self.schreiten()
            if not self.messlaeufe_ausfuehren() and not bewegt:
                break
        return self.lauf()

    def lauf(self, etappe=1):
        with kern.lesen() as db:
            return etappenlauf.letzter(db, self.p, etappe, PRODUKT)

    def laeufe(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM etappenlaeufe ORDER BY rowid"))

    def abnehmen(self, story):
        with self.als("a1-po"):
            return backlog.abnehmen(story, messungen=self.abnahme_messungen(story))

    def fertig(self, story):
        """Bis zur Abnahme: einarbeiten, wenn der Hauptzweig weiter ist, die neue Messung, Prüfungen, Abnahme."""
        if integration.veraltet(prueflauf.koepfe(story)):
            self.ok(self.schritt(story))
            vorher, self.scharf = self.scharf, False  # Die Messung an der Story sieht den Fehler nicht; der Etappenlauf soll ihn finden
            self.messlaeufe_ausfuehren()
            self.scharf = vorher
        self.bis_aussen(story)
        return self.ok(self.abnehmen(story))

    def nacharbeit(self, feature, weg=(), dateien=None):
        """Eine nachgeplante Story unter `feature`, bis zur Abnahme: entfernt `weg` und schreibt `dateien`."""
        story = self.story_bereit(feature)
        self.nacharbeit_berichten(story, weg, dateien)
        self.fertig(story)
        return story

    def nacharbeit_berichten(self, story, weg, dateien):
        self.vor_zustimmung()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
        self.vor_zustimmung(SUITE)
        with self.als("a1-autor-1"):
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        self.committen(ordner, weg, dateien)
        self.vor_zustimmung()
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        self.vor_zustimmung(SUITE)

    def committen(self, ordner, weg=(), dateien=None):
        for name in weg:
            self.git(ordner, "rm", "--quiet", name)
        for name, text in (dateien or {}).items():
            (ordner / name).write_text(text, encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *test_einarbeiten.GIT_ICH, "commit", "--quiet", "-m", "Nacharbeit")

    def feature_abnehmen(self, feature):
        with self.als("einheit-a-po"):
            return backlog.abnehmen(feature, messungen=self.feature_messungen(feature))

    def ziehbar(self, story):
        with kern.lesen() as db:
            return planung.ziehbar(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())

    def rueckgaben(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT eintrag, art, von FROM rueckgaben ORDER BY rowid"))


    def wartet_auf(self, story, spaeter):
        """Der Befund von Is-alive, `spaeter` Minuten nach jetzt."""
        with kern.lesen() as db:
            return is_alive.pruefen(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone(), jetzt=kern.jetzt() + timedelta(minutes=spaeter))


class Gruen(EtappenlaufTest):
    def test_startet_erst_mit_der_letzten_story_und_misst_die_volle_suite_am_kopf(self):
        self.aufbauen()
        self.fertig(self.a)
        self.schreiten()
        self.assertEqual(self.laeufe(), [], "b ist offen")
        self.fertig(self.b)
        self.schreiten()
        kopf = self.kopf(self.repo)
        self.assertEqual([(z["zustand"], z["kopf"], json.loads(z["stories"])) for z in self.laeufe()], [("messen", kopf, [self.a, self.b])])
        with kern.lesen() as db:
            zeilen = kern.zeilen(db.execute("SELECT commit_hash, pruefung, auswahl FROM messlaeufe WHERE angefordert_von = 'takt'"))
        self.assertEqual(zeilen, [{"commit_hash": kopf, "pruefung": SUITE, "auswahl": ""}])
        self.schreiten()
        self.assertEqual(len(self.laeufe()), 1, "ein zweiter Durchgang beginnt keinen zweiten Lauf")

    def test_bis_gruen_vorbehalt_sperren_und_danach_frei(self):
        self.aufbauen()
        self.fertig(self.a)
        self.assertEqual(self.ziehbar(self.c), (True, None), "die Etappe läuft noch: kein Etappenlauf, keine neue Kante")
        self.fertig(self.b)
        self.assertTrue(self.ok(self.gelesen(self.a))["abnahme_unter_vorbehalt"])
        self.assertEqual(self.ziehbar(self.c), (False, "etappenlauf_offen"))
        self.nein(self.feature_abnehmen(self.f1), "etappenlauf_offen")
        self.assertNotIn(("feature_abnahme", "einheit-a-po", self.f1), self.arbeit())
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")
        self.assertNotIn("abnahme_unter_vorbehalt", self.ok(self.gelesen(self.a)))
        self.assertEqual(self.ziehbar(self.c), (True, None))
        self.assertEqual(self.planung_von(self.f1)["aktive_etappe"], 1, "das Feature hält die Etappe noch")
        self.ok(self.feature_abnehmen(self.f1))
        self.assertEqual(self.planung_von(self.f1)["aktive_etappe"], 2)
        self.assertEqual([(n["daten"]["ergebnis"], n["agent"]) for n in self.kette() if n["art"] == "etappenlauf.ende"], [("gruen", "takt")])

    def gelesen(self, story):
        with self.als("a1-po"):
            return backlog.lesen(story)

    def test_release_story_wartet_auf_gruen(self):
        self.aufbauen()
        release = self.story_bereit(self.f1)
        with self.als("a1-po"):
            self.ok(backlog.release_kennzeichnen(release, True))
        self.fertig(self.a)
        self.fertig(self.b)
        self.assertEqual(self.ziehbar(release), (False, "etappenlauf_offen"))
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(release), "etappenlauf_offen")
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")
        self.assertEqual(self.ziehbar(release), (True, None))

    def test_is_alive_wartet_auf_den_laufenden_etappenlauf(self):
        self.aufbauen()
        self.fertig(self.a)
        self.fertig(self.b)
        befund = self.wartet_auf(self.c, 30)
        self.assertEqual((befund["zustand"], befund["begruendung"]["grund"], befund["begruendung"]["auf"]), ("wartet", "etappenlauf_offen", PRODUKT))
        self.schreiten()
        befund = self.wartet_auf(self.c, 30)
        self.assertEqual((befund["zustand"], befund["begruendung"]["auf"]), ("wartet", self.lauf()["id"]))

    def test_negativ_is_alive_haengender_etappenlauf_faellt_auf(self):
        self.aufbauen()
        self.fertig(self.a)
        self.fertig(self.b)
        self.schreiten()
        befund = self.wartet_auf(self.c, 61)
        self.assertEqual(befund["zustand"], "steht")
        self.assertIn("etappenlauf_offen", [a["grund"] for a in befund["abgelaufen"]])

    def test_is_alive_wartet_bis_zur_messung_am_naechsten_tag(self):
        self.aufbauen()
        self.fertig(self.a)
        self.fertig(self.b)
        self.infra = True
        lauf = self.durchlaufen()
        bis = kern.zeit_lesen(kern.naechster_tag(lauf["beendet"]))
        with kern.lesen() as db:
            (grund, auf, seit), = etappenlauf.wartelage_ziehen(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (self.c,)).fetchone())
        self.assertEqual((grund, auf, seit), ("etappenlauf_offen", lauf["id"], bis))

    def test_keine_nachricht_je_messlauf(self):
        self.aufbauen()
        self.fertig(self.a)
        self.fertig(self.b)
        self.durchlaufen()
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = 'takt'").fetchone()[0], 0)


class Rot(EtappenlaufTest):
    def rot(self, in_a=True):
        fehler = {"fehler.txt": "rot\n"}
        self.aufbauen(*([fehler, None] if in_a else [None, fehler]))
        self.bericht_ohne_tor(self.c, {"c.txt": "C\n"})
        self.fertig(self.a)
        self.fertig(self.b)
        return self.durchlaufen()

    def verursacherin(self, in_a):
        lauf = self.rot(in_a)
        story = self.a if in_a else self.b
        self.assertEqual((lauf["zustand"], lauf["ursache_story"]), ("rot", story))
        self.assertEqual([r for r in self.rueckgaben() if r["art"] == "prueflauf"], [{"eintrag": story, "art": "prueflauf", "von": "takt"}])
        with kern.lesen() as db:
            self.assertEqual([e["story"] for e in backlog.nacharbeit_offen(db, self.f1)], [story])

    def test_bisektion_findet_die_erste_story_und_gibt_sie_zurueck(self):
        self.verursacherin(True)

    def test_bisektion_findet_die_letzte_story_und_gibt_sie_zurueck(self):
        self.verursacherin(False)

    def test_merge_stopp_und_etappe_bleibt_offen(self):
        self.rot()
        vorher = self.kopf(self.repo)
        self.bis_aussen(self.c)
        self.nein(self.abnehmen(self.c), "etappenlauf_rot")
        self.assertEqual(self.kopf(self.repo), vorher)
        self.nein(self.feature_abnehmen(self.f1), "nacharbeit_offen")
        self.assertEqual(self.planung_von(self.f1)["aktive_etappe"], 1)
        with kern.lesen() as db:
            einheit = db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = 'einheit-a-po' AND vorgang = ?", (self.f1,)).fetchone()[0]
        self.assertGreaterEqual(einheit, 1, "der E-PO hört von der Nacharbeit")

    def einarbeitungen(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM einarbeitungen WHERE story = ?", (story,)).fetchone()[0]

    def scharf_einarbeiten_und_abnehmen(self, story):
        """Anders als `fertig`: Auch die Messung an der Story sieht einen Fehler."""
        self.ok(self.schritt(story))
        self.messlaeufe_ausfuehren()
        self.bis_aussen(story)
        self.ok(self.abnehmen(story))

    def test_unter_merge_stopp_wird_der_rote_hauptzweig_nicht_eingearbeitet(self):
        self.rot()
        self.assertTrue(integration.veraltet(prueflauf.koepfe(self.c)))
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertEqual([a["art"] for a in arbeit if a["gegenstand"] == self.c], [])
        self.assertIn((self.c, "etappenlauf_rot"), [(u["gegenstand"], u["grund"]) for u in uebersprungen])
        eintrag = self.eintrag(self.c)
        self.nein(takt._einarbeiten(takt._arbeit("einarbeiten", "", self.c, "", story=self.c, zustand=takt._zustand(eintrag))), "etappenlauf_rot")
        self.assertEqual((self.einarbeitungen(self.c), self.eintrag(self.c)["auto_rueckgaben"]), (0, 0))
        self.nacharbeit(self.f1, ["fehler.txt"])
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")
        self.scharf_einarbeiten_und_abnehmen(self.c)
        self.assertEqual((self.einarbeitungen(self.c), [r for r in self.rueckgaben() if r["eintrag"] == self.c]), (1, []))

    def test_waehrend_der_messung_eingearbeitet_geht_nicht_zurueck(self):
        self.aufbauen({"fehler.txt": "rot\n"})
        self.bericht_ohne_tor(self.c, {"c.txt": "C\n"})
        self.fertig(self.a)
        self.fertig(self.b)
        self.schreiten()
        self.assertEqual(self.lauf()["zustand"], "messen")
        self.ok(self.schritt(self.c))
        self.messlaeufe_ausfuehren()
        self.assertEqual([a for a in self.arbeit() if a[2] == self.c], [], "der Etappenlauf klärt, woher das Rot kommt")
        self.assertEqual(self.durchlaufen()["zustand"], "rot")
        self.assertEqual([a for a in self.arbeit() if a[2] == self.c], [])
        self.nacharbeit(self.f1, ["fehler.txt"])
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")
        self.scharf_einarbeiten_und_abnehmen(self.c)
        self.assertEqual([r for r in self.rueckgaben() if r["eintrag"] == self.c], [])

    def test_negativ_merge_stopp_gilt_auch_waehrend_der_bisektion(self):
        self.aufbauen({"fehler.txt": "rot\n"})
        self.bericht_ohne_tor(self.c, {"c.txt": "C\n"})
        self.fertig(self.a)
        self.fertig(self.b)
        self.schreiten()
        self.messlaeufe_ausfuehren()
        self.schreiten()
        self.assertEqual(self.lauf()["zustand"], "bisektion")
        self.bis_aussen(self.c)
        self.nein(self.abnehmen(self.c), "etappenlauf_rot")

    def test_is_alive_rot_wartet_auf_die_nacharbeit_ohne_frist(self):
        lauf = self.rot()
        befund = self.wartet_auf(self.c, 10000)
        self.assertEqual((befund["zustand"], befund["begruendung"]["grund"], befund["begruendung"]["auf"], befund["begruendung"]["frist_min"]),
                         ("wartet", "etappenlauf_rot", lauf["id"], None))

    def test_negativ_is_alive_merge_stopp_begruendet_keine_ausstehende_pruefung(self):
        self.rot()
        with mock.patch.object(integration, "veraltet", return_value=[]):
            self.assertEqual(self.wartet_auf(self.c, 10000)["zustand"], "steht")

    def test_negativ_is_alive_ruft_git_nie_in_der_transaktion(self):
        self.rot()
        with kern.transaktion() as db, mock.patch.object(prueflauf, "koepfe", side_effect=AssertionError("git in der Transaktion")):
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (self.c,)).fetchone()
            spaet = kern.jetzt() + timedelta(minutes=10000)
            befund = is_alive.pruefen(db, zeile, jetzt=spaet)
            self.assertEqual((befund["zustand"], "etappenlauf_offen" in [a["grund"] for a in befund["abgelaufen"]]), ("steht", True), "unbekannt begründet nur mit Frist")
            self.assertEqual(is_alive.pruefen(db, zeile, jetzt=spaet, weiter={self.c: True})["zustand"], "wartet")

    def test_is_alive_durchgang_fragt_git_vor_der_transaktion(self):
        self.rot()
        offen, echt = [], kern.transaktion

        @contextlib.contextmanager
        def transaktion():
            with echt() as db:
                offen.append(db)
                try:
                    yield db
                finally:
                    offen.pop()
        gerufen, git = [], prueflauf._git
        with kern.im_kontext(kern.plattform_kontext("takt")), mock.patch.object(kern, "transaktion", transaktion), \
                mock.patch.object(prueflauf, "_git", side_effect=lambda *a, **k: gerufen.append(len(offen)) or git(*a, **k)):
            takt._is_alive_reagieren(kern.modell(), takt._naechster_akteur, [], [], [])
        self.assertTrue(gerufen)
        self.assertEqual(set(gerufen), {0})

    def test_negativ_git_ohne_antwort_betrifft_nur_die_story(self):
        self.rot()
        for fehler in (subprocess.TimeoutExpired("git", 120), OSError("x"), kern.Verweigert("git_konfiguration_unsicher")):
            with self.subTest(fehler=repr(fehler)), mock.patch.object(integration, "veraltet", side_effect=fehler):
                self.assertEqual(is_alive.hauptzweig_weiter(), {})
                with kern.im_kontext(kern.plattform_kontext("takt")):
                    is_alive_wecken.reagieren(kern.modell(), takt._naechster_akteur, [], [], [])

    def test_is_alive_lauf_ohne_ergebnis_wartet_auf_die_nacharbeit_ohne_frist(self):
        lauf = self.rot()
        nach = self.story_bereit(self.f1)
        with kern.transaktion() as db:
            db.execute("UPDATE etappenlaeufe SET zustand = 'ohne_ergebnis', vorher_rot = id WHERE id = ?", (lauf["id"],))
        befund = self.wartet_auf(self.c, 10000)
        self.assertEqual((befund["zustand"], befund["begruendung"]["grund"], befund["begruendung"]["auf"], befund["begruendung"]["frist_min"]),
                         ("wartet", "etappenlauf_nacharbeit", lauf["id"], None))
        with mock.patch.object(etappenlauf, "_ausgenommen", return_value=False):
            befund = self.wartet_auf(self.c, 10000)
            self.assertEqual((befund["zustand"], "etappenlauf_offen" in [a["grund"] for a in befund["abgelaufen"]]), ("steht", True),
                             "hält der Merge-Stopp auch die andere Story, kommt niemand voran, und die Frist gilt")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'entwurf' WHERE id = ?", (nach,))
        self.assertEqual(self.wartet_auf(self.c, 10000)["zustand"], "steht", "auf einen Entwurf wartet niemand ohne Frist")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (nach,))
        self.assertEqual(self.wartet_auf(self.c, 10000)["zustand"], "steht", "ohne offene Nacharbeit ist der nächste Lauf fällig, und die Frist gilt")

    def ohne_ergebnis_mit_nacharbeit(self):
        """Der rote Lauf endete danach ohne Ergebnis, c wartet unter dem Merge-Stopp, und unter dem Feature der Verursacherin ist eine Story nachgeplant."""
        lauf = self.rot()
        nach = self.story_bereit(self.f1)
        with kern.transaktion() as db:
            db.execute("UPDATE etappenlaeufe SET zustand = 'ohne_ergebnis', vorher_rot = id WHERE id = ?", (lauf["id"],))
        self.assertEqual(self.wartet_auf(self.c, 10000)["begruendung"]["grund"], "etappenlauf_nacharbeit")
        return lauf, nach

    def steht(self):
        befund = self.wartet_auf(self.c, 10000)
        self.assertEqual((befund["zustand"], "etappenlauf_offen" in [a["grund"] for a in befund["abgelaufen"]]), ("steht", True))

    def test_negativ_zwei_stories_die_nur_aufeinander_warten(self):
        _, nach = self.ohne_ergebnis_mit_nacharbeit()
        with kern.transaktion() as db:  # c wartet auf die Nacharbeit, die Nacharbeit auf c
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', 't')", (nach, self.c))
        self.assertEqual(self.ziehbar(nach), (False, "vorgaenger_offen"))
        self.steht()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'zurueck' WHERE id = ?", (nach,))
        self.steht()

    def test_negativ_nacharbeit_im_merge_stopp_eines_anderen_produkts(self):
        lauf, nach = self.ohne_ergebnis_mit_nacharbeit()
        runde = self.eintrag(nach)["runde"]
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'geprueft_aussen', bericht_fertig = 1 WHERE id = ?", (nach,))
            for produkt in (PRODUKT, "anderes"):
                db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, ?, ?, 'R-1', 't')",
                           (nach, runde, produkt, "d" * 40))
        self.assertEqual(self.wartet_auf(self.c, 10000)["begruendung"]["grund"], "etappenlauf_nacharbeit")
        with kern.transaktion() as db:
            db.execute("INSERT INTO etappenlaeufe (id, planung, etappe, produkt, kopf, stories, zustand, begonnen, beendet) "
                       "VALUES ('EL-fremd', ?, '2', 'anderes', ?, '[]', 'bisektion', ?, ?)", (lauf["planung"], lauf["kopf"], lauf["begonnen"], lauf["beendet"]))
        self.steht()

    def test_negativ_kuerzere_liste_ist_kein_ende_des_wartens(self):
        self.rot()
        for grund, auf in (("etappenlauf_offen", "EL-1, EL-2"), ("nachmessung", "p/a, p/b"), ("etappenlauf_rot", "EL-1, EL-2")):
            with self.subTest(grund=grund), mock.patch.object(is_alive, "_wartekandidaten", return_value=[(grund, auf.split(", ")[0], kern.jetzt(), None)]), \
                    kern.transaktion() as db:
                story = db.execute("SELECT * FROM eintraege WHERE id = ?", (self.c,)).fetchone()
                is_alive_wecken._merken(db, is_alive_wecken.WARTEN + self.c, {"grund": grund, "auf": auf})
                befund = {"begruendung": None, "zustand": "steht", "lebt": False, "letzte_bewegung": kern.jetzt_iso(), "erwartet": {"ereignis": "x", "akteur": "T-PO"}}
                self.assertIsNone(is_alive_wecken._am_fakt(db, story, befund, is_alive.laden(), takt._naechster_akteur, [], [], [], kern.modell(), {}))
                self.assertIsNotNone(is_alive_wecken._lesen(db, is_alive_wecken.WARTEN + self.c), "die Marke bleibt")

    def test_wartende_story_unter_merge_stopp_reserviert_nicht(self):
        self.rot()
        import mergequeue
        with kern.lesen() as db:
            self.assertNotIn(self.c, mergequeue.plan(db, kern.modell())["halter"].values())

    def test_negativ_infrastruktur_ist_kein_rot(self):
        self.aufbauen()
        self.fertig(self.a)
        self.fertig(self.b)
        self.infra = True
        lauf = self.durchlaufen()
        self.assertEqual((lauf["zustand"], self.rueckgaben()), ("ohne_ergebnis", []))
        self.assertEqual(self.ziehbar(self.c), (False, "etappenlauf_offen"), "ohne Ergebnis ist nicht grün")
        self.assertEqual(len(self.laeufe()), prueflauf.ROT_MAX, "sofort wiederholt, aber begrenzt")
        self.infra = False
        self.durchlaufen()
        self.assertEqual(len(self.laeufe()), prueflauf.ROT_MAX, "am selben Tag kein weiterer Lauf ohne Änderung")
        with mock.patch.object(prueflauf, "infra_stand", return_value="neu=ok"):
            self.assertEqual(self.durchlaufen()["zustand"], "gruen")

    def test_infrastruktur_am_naechsten_tag_misst_die_plattform_selbst_neu(self):
        self.aufbauen()
        self.fertig(self.a)
        self.fertig(self.b)
        self.infra = True
        self.durchlaufen()
        with kern.transaktion() as db:
            db.execute("UPDATE etappenlaeufe SET beendet = '2000-01-01T00:00:00+00:00'")
        self.infra = False
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")
        self.assertEqual(self.ziehbar(self.c), (True, None))

    def test_voruebergehende_stoerung_heilt_ohne_eingriff(self):
        self.aufbauen()
        self.fertig(self.a)
        self.fertig(self.b)
        self.infra = True
        self.schreiten()
        self.messlaeufe_ausfuehren()
        self.schreiten()
        self.infra = False
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")

    def test_bisektion_ohne_ergebnis_wiederholt_unter_merge_stopp(self):
        self.aufbauen({"fehler.txt": "rot\n"})
        self.fertig(self.a)
        self.fertig(self.b)
        self.schreiten()
        self.messlaeufe_ausfuehren()
        self.schreiten()
        self.infra = True
        self.messlaeufe_ausfuehren()
        self.schreiten()
        with kern.lesen() as db:
            self.assertTrue(etappenlauf.stopps(db))
        self.infra = False
        lauf = self.durchlaufen()
        self.assertEqual((lauf["zustand"], lauf["ursache_story"]), ("rot", self.a))

    def test_negativ_schon_vor_der_etappe_rot_gibt_keine_story_zurueck(self):
        self.main_weiter({"fehler.txt": "rot\n"})
        self.aufbauen()
        self.fertig(self.a)
        self.fertig(self.b)
        lauf = self.durchlaufen()
        self.assertEqual((lauf["zustand"], lauf["ursache_story"], self.rueckgaben()), ("rot", "", []))

    def test_unter_stop_kein_lauf(self):
        self.aufbauen()
        self.fertig(self.a)
        self.fertig(self.b)
        with mock.patch.object(kern, "stop_aktiv", return_value=True):
            self.assertEqual(self.schreiten(), [])
        self.assertEqual(self.laeufe(), [])


class Auswege(EtappenlaufTest):
    """Jedes Rot hat einen Weg zu Grün, ohne Eingriff von außen."""

    def test_verursacherin_in_spaeterer_etappe(self):
        self.mit_d = True
        self.aufbauen()
        self.bericht_ohne_tor(self.c, {"fehler.txt": "rot\n"})
        with kern.transaktion() as db:
            mergequeue.einreihen(db, self.b, self.eintrag(self.b)["runde"])  # c kommt vor b an die Reihe
        self.fertig(self.a)
        self.fertig(self.c)
        self.fertig(self.b)
        lauf = self.durchlaufen()
        self.assertEqual((lauf["etappe"], lauf["zustand"], lauf["ursache_story"]), ("1", "rot", self.c))
        n = self.story_bereit(self.f2)
        self.assertEqual(self.ziehbar(n), (True, None), "die Nacharbeit, obwohl Etappe 1 noch rot ist")
        self.assertEqual(self.ziehbar(self.d), (False, "etappenlauf_offen"), "nicht die geplante Story der Etappe 2")
        self.nacharbeit_berichten(n, ["fehler.txt"], {})
        self.fertig(n)
        self.assertEqual(self.durchlaufen()["zustand"], "gruen", "der Kopf hat sich bewegt, die Stories der Etappe 1 nicht")
        self.assertEqual(self.ziehbar(self.d), (True, None))

    def test_feature_der_verursacherin_schon_abgenommen(self):
        self.mit_f3 = True
        self.aufbauen({"fehler.txt": "rot\n"})
        self.fertig(self.a)
        self.ok(self.feature_abnehmen(self.f1))
        with self.als("a1-po"):
            self.assertTrue(self.ok(backlog.lesen(self.f1))["abnahme_unter_vorbehalt"])
        self.fertig(self.b)
        lauf = self.durchlaufen()
        self.assertEqual((lauf["zustand"], lauf["ursache_story"]), ("rot", self.a))
        self.assertEqual([r["eintrag"] for r in self.rueckgaben()], [self.a])
        with kern.lesen() as db:
            self.assertEqual(backlog.nacharbeit_offen(db, self.f1), [], "kein Einwand, den niemand schließen kann")
        self.nein(self.feature_abnehmen(self.f3), "etappenlauf_offen")
        self.nacharbeit(self.f3, ["fehler.txt"])
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")
        with self.als("a1-po"):
            self.assertNotIn("abnahme_unter_vorbehalt", self.ok(backlog.lesen(self.f1)))
        self.ok(self.feature_abnehmen(self.f3))
        self.assertEqual(self.planung_von(self.f3)["aktive_etappe"], 2)

    def rot_a(self):
        self.aufbauen({"fehler.txt": "rot\n"})
        self.fertig(self.a)
        self.fertig(self.b)
        lauf = self.durchlaufen()
        self.assertEqual((lauf["zustand"], lauf["ursache_story"]), ("rot", self.a))
        return lauf

    def test_zweiter_roter_lauf_nennt_die_neue_verursacherin(self):
        self.rot_a()
        self.nacharbeit(self.f1, ["fehler.txt"])
        neu = self.nacharbeit(self.f1, (), {"fehler.txt": "wieder rot\n"})
        lauf = self.durchlaufen()
        self.assertEqual((lauf["zustand"], lauf["ursache_story"]), ("rot", neu))
        self.assertEqual([r["eintrag"] for r in self.rueckgaben()], [self.a, neu])

    def test_gruen_beendet_das_rot(self):
        self.rot_a()
        self.nacharbeit(self.f1, ["fehler.txt"])
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")
        self.nacharbeit(self.f1, (), {"n.txt": "N\n"})
        self.schreiten()
        lauf = self.lauf()
        self.assertEqual((lauf["zustand"], lauf["vorher_rot"]), ("messen", ""))
        with kern.lesen() as db:
            self.assertEqual(etappenlauf.stopps(db), [], "ein neuer Lauf nach Grün hält niemanden an")
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")

    def test_neues_rot_nach_gruen_nennt_die_neue_verursacherin(self):
        self.rot_a()
        self.nacharbeit(self.f1, ["fehler.txt"])
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")
        neu = self.nacharbeit(self.f1, (), {"fehler.txt": "wieder rot\n"})
        lauf = self.durchlaufen()
        self.assertEqual((lauf["zustand"], lauf["ursache_story"]), ("rot", neu), "nicht die behobene Story vor dem Grün")

    def test_ohne_pflicht_suiten_entfaellt_der_lauf(self):
        lauf = self.rot_a()
        self.vor_zustimmung()
        self.assertEqual(self.schreiten(), [lauf["id"]])
        self.assertEqual((self.lauf()["zustand"], self.lauf()["grund"], self.lauf()["ursache_story"]), ("entfallen", "ohne_pflicht_suiten", self.a))
        with kern.lesen() as db:
            self.assertEqual(etappenlauf.stopps(db), [])
        self.assertEqual(self.ziehbar(self.c), (True, None))
        self.vor_zustimmung(SUITE)
        self.assertEqual(self.ziehbar(self.c), (False, "etappenlauf_offen"), "mit Suiten ist die Etappe wieder fällig")
        self.scharf = False
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")

    def test_andere_pflicht_suiten_messen_neu_ohne_bewegten_hauptzweig(self):
        lauf = self.rot_a()
        self.assertEqual(self.schreiten(), [])
        self.vor_zustimmung("org-plattform")
        self.schreiten()
        neu = self.lauf()
        self.assertEqual((neu["zustand"], neu["kopf"], neu["vorher_rot"]), ("messen", lauf["kopf"], lauf["id"]))

    def test_nacharbeit_die_nicht_hilft_gibt_nicht_noch_einmal_zurueck(self):
        self.rot_a()
        self.nacharbeit(self.f1, (), {"n.txt": "hilft nicht\n"})
        lauf = self.durchlaufen()
        self.assertEqual((lauf["zustand"], lauf["ursache_story"]), ("rot", self.a))
        self.assertEqual([r["eintrag"] for r in self.rueckgaben()], [self.a])
        self.nacharbeit(self.f1, ["fehler.txt"])
        self.assertEqual(self.durchlaufen()["zustand"], "gruen")

    def test_roter_lauf_einer_anderen_planung_haelt_die_nacharbeit_nicht_auf(self):
        lauf = self.rot_a()
        with kern.transaktion() as db:  # wie der Lauf einer zweiten Planung, der denselben Fehler ohne Verursacherin misst
            db.execute("INSERT INTO etappenlaeufe (id, planung, etappe, produkt, kopf, stories, zustand, begonnen, beendet) "
                       "VALUES ('EL-fremd', ?, '2', ?, ?, '[]', 'rot', ?, ?)", (lauf["planung"], PRODUKT, lauf["kopf"], lauf["begonnen"], lauf["beendet"]))
        n = self.story_bereit(self.f1)
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (n,)).fetchone()
            self.assertEqual(etappenlauf.gestoppt(db, zeile, [PRODUKT]), {})
            self.assertTrue(etappenlauf._neu_noetig(db, {**lauf}, json.loads(lauf["stories"]), "f" * 40, lauf["infra"]), "ihr Merge bewegt den Kopf: neu messen")
            self.assertFalse(etappenlauf._neu_noetig(db, {**lauf}, json.loads(lauf["stories"]), lauf["kopf"], lauf["infra"]))


class Bestand(EtappenlaufTest):
    def test_laufende_planung_laeuft_ohne_etappenlauf_weiter(self):
        self.aufbauen()
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET etappenlauf = 'alt'")
        self.fertig(self.a)
        self.fertig(self.b)
        self.assertEqual((self.schreiten(), self.laeufe()), ([], []))
        self.assertEqual(self.ziehbar(self.c), (True, None))
        self.ok(self.feature_abnehmen(self.f1))
        self.assertEqual(self.planung_von(self.f1)["aktive_etappe"], 2)

    def test_produkt_ohne_pflicht_suiten_braucht_keinen(self):
        self.aufbauen()
        self.vor_zustimmung()
        self.fertig(self.a)
        self.fertig(self.b)
        self.assertEqual((self.schreiten(), self.laeufe()), ([], []))
        self.assertEqual(self.ziehbar(self.c), (True, None))


class Migration(FirmaTest):
    def test_bestand_bekommt_alt_und_ein_zweiter_lauf_stellt_nichts_um(self):
        name = next(n for n, _ in kern.MIGRATIONEN if n.endswith("_etappenlauf"))
        p = self.planung_von(self.feature_bereit())["id"]
        with kern.transaktion() as db:
            self.assertEqual(db.execute("SELECT etappenlauf FROM planungen WHERE id = ?", (p,)).fetchone()[0], "pflicht")
            db.execute("ALTER TABLE planungen DROP COLUMN etappenlauf")
            db.execute("DELETE FROM migrationen WHERE name = ?", (name,))
            kern._migrieren(db)
            self.assertEqual(db.execute("SELECT etappenlauf FROM planungen WHERE id = ?", (p,)).fetchone()[0], "alt")
            db.execute("UPDATE planungen SET etappenlauf = 'pflicht' WHERE id = ?", (p,))
            db.execute("DELETE FROM migrationen")
            kern._migrieren(db)
            self.assertEqual(db.execute("SELECT etappenlauf FROM planungen WHERE id = ?", (p,)).fetchone()[0], "pflicht")


class Bisektion(unittest.TestCase):
    def suchen(self, anzahl, erste_rote):
        bekannt, proben = {}, 0
        while True:
            art, i = etappenlauf.bisektion(anzahl, bekannt)
            if art != "probe":
                return art, i, proben
            self.assertNotIn(i, bekannt, "keine Probe zweimal")
            bekannt[i], proben = i < erste_rote, proben + 1

    def test_findet_jede_stelle(self):
        for anzahl in range(2, 20):
            for rote in range(1, anzahl):
                art, i, proben = self.suchen(anzahl, rote)
                self.assertEqual((art, i), ("ursache", rote))
                self.assertLessEqual(proben, 1 + anzahl.bit_length())

    def test_nach_einer_nacharbeit_nicht_monoton(self):
        folge = [True, False, False, True, False]  # Basis, a, b, n (Nacharbeit), d; der vorige rote Kopf ist b
        bekannt = {}
        while (schritt := etappenlauf.bisektion(5, bekannt, 2))[0] == "probe":
            bekannt[schritt[1]] = folge[schritt[1]]
        self.assertEqual(schritt, ("ursache", 4))
        self.assertEqual(etappenlauf.bisektion(5, {3: False}, 2), ("weiter", None))
        self.assertEqual(etappenlauf.bisektion(4, {}, 2), ("weiter", None), "nur eine Story seither, und sie ist rot")

    def test_negativ_rote_basis_hat_keine_ursache(self):
        self.assertEqual(self.suchen(5, 0)[:2], ("ohne", None))


if __name__ == "__main__":
    unittest.main()
