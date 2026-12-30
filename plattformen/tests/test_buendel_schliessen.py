"""S-1728: Der T-PO einer Einzelstory schließt sie über ein abgenommenes Bündel (`backlog.buendel_schliessen`), ohne neuen Messlauf.

Grundlage je Test: ein echtes Repo produkte/organisation. Die Einzelstory ist mit Commit `einzel` berichtet und in Arbeit, das Bündel ist mit Commit
`paket` (Nachfahr von `einzel`, im Hauptzweig) abgenommen und hat alle Belege. Jede Weigerung entsteht durch genau eine Abweichung davon.
Dateiname in test_[a-j]*.py (Suite org-plattform)."""
import json
import subprocess
import unittest
from unittest import mock

from hilfe import FirmaTest

import aussen
import backlog
import kern
import mergequeue
import messlauf
import planung
import prueflauf
import tagesblatt
import takt
import uebergaenge
import zaehlung

PRODUKT = "organisation"
PAKET = "S-900"
SUITEN = ("org-plattform", "org-linux", "org-linux-voll")
ALT = "2020-01-01T00:00:00+00:00"


class Grundlage(FirmaTest):
    def setUp(self):
        super().setUp()
        self.repo = self.home / "produkte" / PRODUKT
        self.repo.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        self.commit("anfang")
        self.einzel = self.commit("einzel")
        self.paket = self.commit("paket")
        patch = mock.patch.object(prueflauf, "vor_zustimmung", return_value={PRODUKT: ["org-plattform"]})
        patch.start()
        self.addCleanup(patch.stop)
        self.story = self.story_bereit()
        self.sql("UPDATE kriterien SET pruefart = 'test', ts = ? WHERE eintrag = ?", ALT, self.story)
        self.sql("UPDATE eintraege SET status = 'in_arbeit', claim_agent = NULL, claim_ablauf = NULL WHERE id = ?", self.story)
        self.bericht(self.story, self.einzel, "a1-autor-1")
        with kern.transaktion() as db:
            zeile = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (self.story,)).fetchone())
            zeile.update(id=PAKET, status="abgenommen")
            db.execute(f"INSERT INTO eintraege ({', '.join(zeile)}) VALUES ({', '.join('?' * len(zeile))})", tuple(zeile.values()))
        self.bericht(PAKET, self.paket, "a1-autor-2")
        for nr, suite in enumerate(SUITEN, 1):
            self.sql("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, befund) "
                     "VALUES (?, ?, ?, 1, 'A1', ?, ?, 'gruen', 'a1-po', ?, ?)", f"ML-{nr}", PRODUKT, PAKET, self.paket, suite, ALT, json.dumps({"uebersprungen": 0}))
        for nr, stufe in enumerate(("team", "aussen"), 1):
            self.sql("INSERT INTO pruefungen VALUES (?, ?, 1, ?, 'q1-po', '', ?)", f"P-90{nr}", PAKET, stufe, ALT)
        self.review()
        self.einschalten()

    def git(self, *teile):
        return subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *teile],
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name):
        (self.repo / name).write_text(name, encoding="utf-8")
        self.git("add", name)
        self.git("commit", "-q", "-m", name)
        return self.git("rev-parse", "HEAD")

    def sql(self, befehl, *werte):
        with kern.transaktion() as db:
            return [dict(z) for z in db.execute(befehl, werte).fetchall()]

    def bericht(self, story, commit, agent):
        self.sql("INSERT INTO berichte VALUES (?, ?, 1, ?, '1', 1, 'fertig', '[]', 1, ?)", f"B-{story}", story, agent, "2021-01-01T00:00:00+00:00")
        self.sql("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, 1, ?, ?, ?, ?)", story, PRODUKT, commit, f"B-{story}", ALT)

    def angaben(self, **abweichung):
        return [{"schluessel": "s1", "version": 1, "fundstelle": "plattformen/x.py:1", "urteil": "erfuellt", **abweichung}]

    def review(self, stories=None, befunde=None, agent="q5-pruefer-1"):
        if befunde is None:
            befunde = json.dumps({"enthaltene_stories": stories if stories is not None else [{"story": self.story, "kriterien": self.angaben()}]})
        self.sql("DELETE FROM fachreviews WHERE story = ?", PAKET)
        self.sql("INSERT INTO fachreviews (id, story, runde, review, produkt, commit_hash, agent, ergebnis, befunde, ts, auftrag) "
                 "VALUES ('FR-900', ?, 1, 'security-org', ?, ?, ?, 'ok', ?, ?, '')", PAKET, PRODUKT, self.paket, agent, befunde, ALT)

    def einschalten(self):
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.BUENDEL_SCHALTER, "Probe"))

    def schliessen(self, wer="a1-po", story=None, buendel=PAKET, **mehr):
        with self.als(wer):
            return backlog.buendel_schliessen(story or self.story, buendel, **mehr)

    def status(self, story=None):
        return self.sql("SELECT status FROM eintraege WHERE id = ?", story or self.story)[0]["status"]

    def kopie(self, kennung, vorlage=None, **werte):
        """Ein weiterer Eintrag nach der Vorlage (sonst die Einzelstory), mit ihren Kriterien."""
        (zeile,) = self.sql("SELECT * FROM eintraege WHERE id = ?", vorlage or self.story)
        zeile.update(id=kennung, **werte)
        self.sql(f"INSERT INTO eintraege ({', '.join(zeile)}) VALUES ({', '.join('?' * len(zeile))})", *zeile.values())
        for k in self.sql("SELECT * FROM kriterien WHERE eintrag = ?", vorlage or self.story):
            k["eintrag"] = kennung
            self.sql(f"INSERT INTO kriterien ({', '.join(k)}) VALUES ({', '.join('?' * len(k))})", *k.values())
        return kennung

    def ergebnis(self, status, von, quelle="messung"):
        with kern.transaktion() as db:
            return backlog.ergebnisse.ergebnis_schreiben(db, self.story, "s1", status, quelle, "gemessen", von)["id"]

    def verweigert(self, grund, **mehr):
        vorher = self.status()
        antwort = self.nein(self.schliessen(**mehr), grund)
        self.assertEqual(self.status(), vorher, "eine Weigerung ändert nichts")
        self.assertEqual(self.sql("SELECT id FROM kriterium_ergebnisse WHERE eintrag = ? AND bezug = ?", self.story, PAKET), [])
        return antwort


class Schliessen(Grundlage):
    def test_schliesst_mit_ergebnis_je_kriterium_und_ohne_platz_in_der_warteschlange(self):
        self.sql("INSERT INTO merge_warteschlange (story, runde, seit) VALUES (?, 1, ?)", self.story, ALT)
        laeufe = len(self.sql("SELECT id FROM messlaeufe"))
        daten = self.ok(self.schliessen())
        self.assertEqual((daten["status"], self.status()), ("abgenommen", "abgenommen"))
        (ergebnis,) = self.sql("SELECT * FROM kriterium_ergebnisse WHERE eintrag = ?", self.story)
        self.assertEqual((ergebnis["schluessel"], ergebnis["status"], ergebnis["bezug"], ergebnis["commit_hash"], ergebnis["von"]),
                         ("s1", "erfuellt", PAKET, self.paket, "a1-po"))
        self.assertIn("plattformen/x.py:1", ergebnis["beleg"])
        self.assertEqual(self.sql("SELECT * FROM merge_warteschlange WHERE story = ?", self.story), [])
        self.assertEqual(len(self.sql("SELECT id FROM messlaeufe")), laeufe, "kein neuer Messlauf")
        self.assertEqual(self.letzter("backlog.buendel_schliessen")["daten"]["buendel"], PAKET)

    def test_ausgeliefert_aus(self):
        self.assertIn(backlog.BUENDEL_SCHALTER, backlog.K9_SCHALTER)
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.BUENDEL_SCHALTER, "Probe"))
        self.verweigert("buendel_schliessen_aus")

    def test_uebergang_gilt_nur_mit_dem_ereignis(self):
        for von in backlog.BUENDEL_VON:
            with self.subTest(von=von):
                self.assertTrue(uebergaenge.erlaubt("story", von, "abgenommen", backlog.BUENDEL_EREIGNIS))
        self.assertFalse(uebergaenge.erlaubt("story", "in_arbeit", "abgenommen"))


    def test_wartet_mensch_loest_nur_der_gruender(self):
        self.assertNotIn("wartet_mensch", backlog.BUENDEL_VON)
        self.assertFalse(uebergaenge.erlaubt("story", "wartet_mensch", "abgenommen", backlog.BUENDEL_EREIGNIS))
        self.sql("UPDATE eintraege SET status = 'wartet_mensch' WHERE id = ?", self.story)
        self.verweigert("status_falsch")


class Recht(Grundlage):
    def test_andere_rollen(self):
        for wer in ("a1-autor-1", "a1-teamcoach", "einheit-a-po", "stabs-agent"):
            with self.subTest(wer=wer):
                self.verweigert("nur_po_des_teams", wer=wer)

    def test_t_po_eines_anderen_teams(self):
        self.verweigert("nur_po_des_teams", wer="q1-po")

    def test_wer_berichtet_hat_nimmt_nicht_ab(self):
        self.sql("UPDATE berichte SET agent = 'a1-po' WHERE eintrag = ?", self.story)
        self.verweigert("ersteller_nimmt_nicht_ab")

    def test_wer_zum_buendel_berichtet_hat_nimmt_nicht_ab(self):
        self.sql("UPDATE berichte SET agent = 'a1-po' WHERE eintrag = ?", PAKET)
        self.verweigert("ersteller_nimmt_nicht_ab")

    def test_die_story_selbst_ist_kein_buendel(self):
        self.verweigert("buendel_ist_die_story", buendel=self.story)


class BelegeAmBuendel(Grundlage):
    def test_nicht_abgenommen(self):
        self.sql("UPDATE eintraege SET status = 'geprueft_aussen' WHERE id = ?", PAKET)
        self.verweigert("buendel_nicht_abgenommen")

    def test_commit_nicht_im_hauptzweig(self):
        self.git("reset", "-q", "--hard", self.einzel)
        self.verweigert("buendel_nicht_im_hauptzweig")

    def test_jede_pflicht_suite_fehlt_einzeln(self):
        for suite in SUITEN:
            with self.subTest(suite=suite):
                self.sql("UPDATE messlaeufe SET zustand = 'rot' WHERE pruefung = ?", suite)
                self.assertIn(f'"{suite}"', json.dumps(self.verweigert("buendel_messung_fehlt")))
                self.sql("UPDATE messlaeufe SET zustand = 'gruen' WHERE pruefung = ?", suite)

    def test_messung_nur_mit_auswahl(self):
        self.sql("UPDATE messlaeufe SET auswahl = 'x' WHERE pruefung = 'org-linux'")
        self.verweigert("buendel_messung_fehlt")

    def test_messung_an_anderem_commit(self):
        self.sql("UPDATE messlaeufe SET commit_hash = ? WHERE pruefung = 'org-linux-voll'", self.einzel)
        self.verweigert("buendel_messung_fehlt")

    def test_messung_mit_uebersprung(self):
        self.sql("UPDATE messlaeufe SET befund = ? WHERE pruefung = 'org-plattform'", json.dumps({"uebersprungen": 1}))
        self.verweigert("buendel_messung_uebersprungen")

    def test_messung_ohne_zahl_der_uebersprungenen(self):
        self.sql("UPDATE messlaeufe SET befund = ? WHERE pruefung = 'org-plattform'", json.dumps({"prozesse": 4}))
        self.verweigert("buendel_messung_uebersprungen")

    def test_uebersprungen_nur_mit_beleg_aus_der_meldung(self):
        gruen = {"ergebnis": "gruen", "uebersprungen": 0, "ausgabe": "Ran 2 tests in 0.1s\n\nOK\nprozesse: 1\n"}
        self.assertEqual(messlauf.uebersprungen_belegt(gruen), {"uebersprungen": 0})
        for abweichung in ({"uebersprungen": None}, {"uebersprungen": False}, {"uebersprungen": 1}, {"ergebnis": "rot"}, {"ausgabe": ""}, {"ausgabe": "OK"},
                           {"ausgabe": "Ran 2 tests in 0.1s\n\nOK (skipped=1)\n"}, {"ausgabe": "Ran 0 tests in 0.1s\n\nOK\n"}):
            with self.subTest(abweichung=abweichung):
                self.assertEqual(messlauf.uebersprungen_belegt({**gruen, **abweichung}), {})
        self.assertEqual(messlauf.uebersprungen_belegt({"ergebnis": "gruen", "ausgabe": gruen["ausgabe"]}), {}, "ohne Feld kein Beleg")

    def test_teampruefung_fehlt(self):
        self.sql("DELETE FROM pruefungen WHERE eintrag = ? AND stufe = 'team'", PAKET)
        self.verweigert("buendel_teampruefung_fehlt")

    def test_aussenpruefung_fehlt(self):
        self.sql("DELETE FROM pruefungen WHERE eintrag = ? AND stufe = 'aussen'", PAKET)
        self.verweigert("buendel_aussenpruefung_fehlt")


class Einzelstory(Grundlage):
    def test_commit_nicht_im_buendel(self):
        self.git("checkout", "-q", "-b", "neben", self.einzel + "~1")
        neben = self.commit("neben")
        self.git("checkout", "-q", "main")
        self.sql("UPDATE berichtsstaende SET commit_hash = ? WHERE story = ?", neben, self.story)
        self.verweigert("commit_nicht_im_buendel")

    def test_buendel_nennt_die_story_nicht(self):
        self.review(stories=[])
        self.verweigert("buendel_nennt_story_nicht")

    def test_blosse_erwaehnung_reicht_nicht(self):
        self.review(befunde=f"Enthalten ist auch {self.story}, alles erfüllt.")
        self.sql("UPDATE eintraege SET eingang = ?, was = ? WHERE id = ?", self.story, f"Bündel mit {self.story}", PAKET)
        self.verweigert("buendel_nennt_story_nicht")

    def test_neuer_commit(self):
        self.git("branch", f"story/{self.story}", self.paket)
        self.verweigert("neuer_commit")

    def zweites_produkt(self):
        repo = self.home / "produkte" / "nebenan"
        subprocess.run(["git", "clone", "-q", str(self.repo), str(repo)], check=True, capture_output=True)
        return repo

    def test_neuer_commit_in_einem_nicht_berichteten_produkt(self):
        self.repo, original = self.zweites_produkt(), self.repo
        self.git("branch", f"story/{self.story}")
        self.git("checkout", "-q", f"story/{self.story}")
        self.commit("nebenbei")
        self.git("checkout", "-q", "main")
        self.repo = original
        self.assertIn('"nebenan"', json.dumps(self.verweigert("neuer_commit")))

    def test_zweig_ohne_eigenen_commit_in_einem_anderen_produkt_haelt_nicht_an(self):
        self.repo, original = self.zweites_produkt(), self.repo
        self.git("branch", f"story/{self.story}")
        self.repo = original
        self.ok(self.schliessen())

    def test_arbeitsbaum_in_einem_nicht_berichteten_produkt(self):
        self.repo, original = self.zweites_produkt(), self.repo
        self.git("worktree", "add", "-q", "-b", f"story/{self.story}", str(self.home / "werkstatt" / self.story / "nebenan"))
        self.repo = original
        self.assertIn("nebenan:nicht_berichtet", json.dumps(self.verweigert("stand_geaendert")))

    def test_neue_runde(self):
        self.sql("UPDATE eintraege SET runde = 2 WHERE id = ?", self.story)
        self.verweigert("bericht_alte_runde")

    def test_ohne_bericht(self):
        self.sql("DELETE FROM berichte WHERE eintrag = ?", self.story)
        self.verweigert("bericht_fehlt")

    def test_status(self):
        self.sql("UPDATE eintraege SET status = 'bereit' WHERE id = ?", self.story)
        self.verweigert("status_falsch")

    def test_kriterium_nach_dem_bericht_geaendert(self):
        self.sql("UPDATE kriterien SET ts = '2022-01-01T00:00:00+00:00' WHERE eintrag = ?", self.story)
        self.verweigert("kriterium_fassung_geaendert")

    def test_review_nennt_andere_fassung(self):
        self.review(stories=[{"story": self.story, "kriterien": self.angaben(version=7)}])
        self.verweigert("kriterium_fassung_geaendert")

    def test_lebender_claim(self):
        self.sql("UPDATE eintraege SET claim_agent = 'a1-autor-1', claim_ablauf = '2999-01-01T00:00:00+00:00' WHERE id = ?", self.story)
        self.verweigert("claim_lebt")

    def test_laufender_lauf(self):
        self.sql("INSERT INTO sperren VALUES ('a1-autor-1', ?, 'run-x', '2999-01-01T00:00:00+00:00')", self.story)
        self.verweigert("laeuft")

    def test_offener_messlauf(self):
        self.sql("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                 "VALUES ('ML-9', ?, ?, 1, 'A1', ?, 'org-plattform', 'angefordert', 'a1-po', ?)", PRODUKT, self.story, self.einzel, ALT)
        self.verweigert("messlauf_offen")

    def test_offener_einwand(self):
        self.sql("INSERT INTO befunde VALUES ('BF-900', ?, 1, 'einwand', 's1', 'b', 't', 0, 'q1-po', ?, NULL)", self.story, ALT)
        self.verweigert("einwand_offen")

    def test_offener_kriterienantrag(self):
        self.sql("INSERT INTO kriterium_antraege (id, eintrag, schluessel, version_alt, messbar, pruefart, grund, art, von, status, ts) "
                 "VALUES ('KA-900', ?, 's1', 1, 'm', 'test', 'g', 'ersetzen', 'a1-po', 'offen', ?)", self.story, ALT)
        self.verweigert("kriterium_antrag_offen")

    def test_offener_verwerfantrag(self):
        self.sql("INSERT INTO verwerf_antraege (id, eintrag, grund, ersatz, von, status, ts) VALUES ('VA-900', ?, 'g', ?, 'a1-po', 'offen', ?)",
                 self.story, PAKET, ALT)
        self.verweigert("verwerf_antrag_offen")

    def test_offener_sicherheitsbefund_aus_frueherer_runde(self):
        self.sql("INSERT INTO befunde VALUES ('BF-901', ?, 0, 'einwand', 's1', 'b', 't', 1, 'q1-po', ?, NULL)", self.story, ALT)
        self.verweigert("sicherheitsbefund_offen")

    def test_offener_aussenschritt(self):
        with kern.transaktion() as db:
            schritt = aussen.anlegen_intern(db, "messung", self.story, "Messung an der Story", "Ergebnis mit Beleg", von="planung", kriterium=f"{self.story}:s1")
        self.assertIn(schritt["id"], json.dumps(self.verweigert("aussenschritt_offen")))

    def test_offene_vorgaengerin(self):
        self.kopie("S-901", status="bereit")
        self.sql("INSERT INTO story_vorgaenger VALUES (?, 'S-901', 'a1-po', ?)", self.story, ALT)
        self.assertIn('"S-901"', json.dumps(self.verweigert("vorgaenger_offen")))
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = 'S-901'")
        self.ok(self.schliessen())

    def test_offene_abhaengigkeit_des_features(self):
        (zeile,) = self.sql("SELECT parent, planung FROM eintraege WHERE id = ?", self.story)
        self.kopie("F-901", vorlage=zeile["parent"], status="bereit")
        self.sql("INSERT INTO abhaengigkeiten (id, planung, von_feature, auf_feature, grund, status, angefragt_von, erstellt) "
                 "VALUES ('AB-901', ?, ?, 'F-901', 'g', 'angenommen', 'einheit-a-po', ?)", zeile["planung"], zeile["parent"], ALT)
        with kern.lesen() as db:
            grund = planung.kante_haelt(db, backlog._eintrag(db, self.story))[0]
        self.assertEqual(grund, "abhaengigkeit_offen")
        self.verweigert(grund)


class Fachreview(Grundlage):
    def test_pruefer_ist_autor_einer_enthaltenen_story(self):
        self.review(agent="a1-autor-1")
        self.verweigert("fachreview_von_autor")

    def test_pruefer_ist_autor_einer_anderen_enthaltenen_story(self):
        self.kopie("S-902")
        self.bericht("S-902", self.einzel, "q5-pruefer-1")
        self.assertIn('"S-902"', json.dumps(self.verweigert("fachreview_von_autor")), "auch wenn das Review sie nicht nennt")
        self.review(stories=[{"story": s, "kriterien": self.angaben()} for s in (self.story, "S-902")])
        self.assertIn('"S-902"', json.dumps(self.verweigert("fachreview_von_autor")))

    def test_pruefer_ist_autor_einer_schon_geschlossenen_story_des_buendels(self):
        self.kopie("S-902")
        self.bericht("S-902", self.einzel, "a1-autor-2")
        self.review(stories=[{"story": s, "kriterien": self.angaben()} for s in (self.story, "S-902")])
        self.ok(self.schliessen(story="S-902"))
        self.sql("UPDATE berichte SET agent = 'q5-pruefer-1' WHERE eintrag = 'S-902'")
        self.review()
        self.verweigert("fachreview_von_autor")

    def test_autor_einer_story_ausserhalb_des_buendels_darf_pruefen(self):
        self.kopie("S-902")
        self.bericht("S-902", self.commit("danach"), "q5-pruefer-1")
        self.ok(self.schliessen())

    def test_pruefer_hat_eine_enthaltene_story_nur_gezogen(self):
        self.kopie("S-902")
        self.sql("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES ('S-902', 1, ?, ?, 'B-x', ?)", PRODUKT, self.einzel, ALT)
        for story in (self.story, "S-902"):
            with self.subTest(story=story):
                self.sql("DELETE FROM ziehungen WHERE agent = 'q5-pruefer-1'")
                self.sql("INSERT INTO ziehungen (story, agent, ts) VALUES (?, 'q5-pruefer-1', ?)", story, ALT)
                self.verweigert("fachreview_von_autor")

    def test_muss_nicht_einzeln_beurteilt(self):
        self.review(stories=[{"story": self.story, "kriterien": []}])
        self.verweigert("muss_nicht_beurteilt")

    def test_ohne_fundstelle(self):
        self.review(stories=[{"story": self.story, "kriterien": self.angaben(fundstelle=" ")}])
        self.verweigert("urteil_unvollstaendig")

    def test_muss_nicht_erfuellt_laesst_nur_diese_story_offen(self):
        self.kopie("S-902")
        self.bericht("S-902", self.einzel, "a1-autor-1")
        self.review(stories=[{"story": self.story, "kriterien": self.angaben(urteil="nicht_erfuellt")}, {"story": "S-902", "kriterien": self.angaben()}])
        self.verweigert("kriterium_nicht_erfuellt")
        self.ok(self.schliessen(story="S-902"))
        self.assertEqual((self.status("S-902"), self.status()), ("abgenommen", "in_arbeit"))

    def test_frueheres_review_mit_nicht_erfuellt_sperrt(self):
        self.review(stories=[{"story": self.story, "kriterien": self.angaben(urteil="nicht_erfuellt")}])
        self.sql("INSERT INTO fachreviews (id, story, runde, review, produkt, commit_hash, agent, ergebnis, befunde, ts, auftrag) "
                 "VALUES ('FR-901', ?, 1, 'architektur', ?, ?, 'q5-pruefer-1', 'ok', ?, ?, '')", PAKET, PRODUKT, self.paket,
                 json.dumps({"enthaltene_stories": [{"story": self.story, "kriterien": self.angaben()}]}), ALT)
        self.verweigert("kriterium_nicht_erfuellt")

    def test_vorhandenes_nicht_erfuellt_sperrt(self):
        """Auch mit einer Messung des T-PO oder einem Urteil des Fachreviews: Er hebt ein negatives Ergebnis nicht auf."""
        self.ergebnis("nicht_erfuellt", "mensch:gruender")
        eigene = {"messungen": {"s1": {"status": "erfuellt", "beleg": "selbst nachgesehen"}}}
        for misst, mehr in (("T-PO", eigene), ("T-UT", {}), ("T-AM", {}), ("Prüfzelle", {}), ("", {})):
            with self.subTest(misst=misst):
                self.sql("UPDATE kriterien SET misst = ?, pruefart = ? WHERE eintrag = ?", misst, "urteil" if misst else "test", self.story)
                self.verweigert("kriterium_nicht_erfuellt", **mehr)

    def test_messung_des_t_po_ersetzt_nie_die_von_architekt_oder_gruender(self):
        """`kern.misst_aussen` liest Feld und Text; so auch hier."""
        eigene = {"s1": {"status": "erfuellt", "beleg": "selbst nachgesehen"}}
        for misst, text, wer in (("Gruender", "Test grün", "Gruender"), ("Architekt", "Test grün", "Architekt"), ("T-PO", "Test grün, misst Gruender", "Gruender"),
                                 ("T-UT", "Test grün, misst Gruender", "Gruender"), ("", "Test grün, misst der Architekt", "Architekt")):
            for messungen in (eigene, None):
                with self.subTest(misst=misst, text=text, messungen=bool(messungen)):
                    self.sql("UPDATE kriterien SET misst = ?, messbar = ?, pruefart = 'urteil' WHERE eintrag = ?", misst, text, self.story)
                    self.assertIn(f'"{wer}"', json.dumps(self.verweigert("eigenes_ergebnis_fehlt", messungen=messungen), ensure_ascii=False))

    def test_eigenes_ergebnis_bleibt_nachvollziehbar(self):
        self.sql("UPDATE kriterien SET misst = 'Gruender' WHERE eintrag = ?", self.story)
        eigenes = self.ergebnis("erfuellt", "mensch:gruender")
        self.nein(self.schliessen(messungen={"s1": {"status": "erfuellt", "beleg": "x"}}), "messung_nicht_offen")
        self.ok(self.schliessen())
        self.assertIn(eigenes, self.sql("SELECT beleg FROM kriterium_ergebnisse WHERE eintrag = ? AND bezug = ?", self.story, PAKET)[0]["beleg"])

    def test_ergebnis_aus_anderer_quelle_ist_nicht_das_eigene(self):
        self.sql("UPDATE kriterien SET misst = 'Gruender' WHERE eintrag = ?", self.story)
        self.ergebnis("erfuellt", "a1-po", quelle="abnahme")
        self.verweigert("eigenes_ergebnis_fehlt")

    def test_soll_und_kann_ohne_eigenes_ergebnis(self):
        for stufe in ("soll", "kann"):
            for misst in ("T-PO", "Architekt", "Gruender"):
                for urteil in ("erfuellt", "offen"):
                    with self.subTest(stufe=stufe, misst=misst, urteil=urteil):
                        self.sql("UPDATE kriterien SET misst = ?, stufe = ? WHERE eintrag = ?", misst, stufe, self.story)
                        self.review(stories=[{"story": self.story, "kriterien": self.angaben(urteil=urteil)}])
                        self.verweigert("eigenes_ergebnis_fehlt")

    def test_messung_ungueltig(self):
        self.sql("UPDATE kriterien SET misst = 'T-PO' WHERE eintrag = ?", self.story)
        for messung in ("ja", {"status": "offen", "beleg": "x"}, {"status": "nicht_erfuellt", "beleg": "x"}, {"status": "erfuellt", "beleg": " "}):
            with self.subTest(messung=messung):
                self.verweigert("messung_ungueltig", messungen={"s1": messung})

    def test_messung_nicht_offen(self):
        for name in ("s1", "gibt-es-nicht"):  # s1 misst hier der Test, nicht der T-PO
            with self.subTest(name=name):
                self.verweigert("messung_nicht_offen", messungen={name: {"status": "erfuellt", "beleg": "x"}})

    def test_ohne_eigenes_ergebnis_von_architekt_oder_gruender(self):
        for misst in ("Architekt", "Gruender"):
            with self.subTest(misst=misst):
                self.sql("UPDATE kriterien SET misst = ? WHERE eintrag = ?", misst, self.story)
                self.verweigert("eigenes_ergebnis_fehlt")

    def test_t_po_misst_ohne_und_mit_eigenem_ergebnis(self):
        self.sql("UPDATE kriterien SET misst = 'T-PO' WHERE eintrag = ?", self.story)
        self.verweigert("eigenes_ergebnis_fehlt")
        self.ok(self.schliessen(messungen={"s1": {"status": "erfuellt", "beleg": "selbst nachgesehen"}}))
        self.assertEqual(self.sql("SELECT beleg FROM kriterium_ergebnisse WHERE eintrag = ?", self.story)[0]["beleg"].split(": ", 1)[1], "selbst nachgesehen")


class Weg(Grundlage):
    """Zwischen der Abnahme des Bündels und dem Schließen: Der Takt weckt den T-PO und bewegt die Einzelstory nicht mehr; danach zählt sie als abgenommen."""

    def setUp(self):
        super().setUp()
        self.sql("UPDATE eintraege SET bericht_fertig = 1 WHERE id = ?", self.story)

    def schritte(self):
        arbeit, uebersprungen = takt.faellige_arbeit()
        return ([(a["art"], a["agent"]) for a in arbeit if a.get("story") == self.story],
                [(u["grund"], u.get("wartet")) for u in uebersprungen if u.get("gegenstand") == self.story])

    def aus(self):
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.BUENDEL_SCHALTER, "Probe"))

    def test_takt_weckt_den_t_po_und_arbeitet_nicht_ein(self):
        self.assertEqual(self.schritte()[0], [("abnahme", "a1-po")])
        self.assertEqual(self.status(), "in_arbeit")
        self.ok(self.schliessen())
        self.assertEqual(self.schritte()[0], [])

    def test_gegenfall_schalter_aus_gewoehnlicher_weg(self):
        self.aus()
        self.assertNotIn(("abnahme", "a1-po"), self.schritte()[0])

    def test_gegenfall_nicht_erfuellt_oder_neuer_commit(self):
        self.review([{"story": self.story, "kriterien": self.angaben(urteil="nicht_erfuellt")}])
        self.assertNotIn(("abnahme", "a1-po"), self.schritte()[0])
        self.review()
        self.git("branch", f"story/{self.story}", self.einzel)
        self.git("checkout", "-q", f"story/{self.story}")
        self.commit("neu")
        self.git("checkout", "-q", "main")
        self.assertNotIn(("abnahme", "a1-po"), self.schritte()[0])

    def test_wartet_ein_messlauf_ist_die_story_nur_uebersprungen(self):
        self.sql("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                 "VALUES ('ML-77', ?, ?, 1, 'A1', ?, 'org-plattform', 'angefordert', 'a1-po', ?)", PRODUKT, self.story, self.einzel, ALT)
        self.assertEqual(self.schritte(), ([], [("buendel_schliessen_wartet", "messlauf_offen")]))

    def reserviert(self):
        self.sql("INSERT OR REPLACE INTO merge_warteschlange (story, runde, seit) VALUES (?, 1, ?)", self.story, ALT)
        with kern.transaktion() as db:
            mergequeue.fortschreiben(db, kern.modell())
            return [z["story"] for z in db.execute("SELECT story FROM merge_reservierungen")]

    def test_reserviert_den_hauptzweig_nicht(self):
        self.assertEqual(self.reserviert(), [])
        self.aus()
        self.assertEqual(self.reserviert(), [self.story])

    def test_doppelte_nennung_verdeckt_kein_nicht_erfuellt(self):
        schlecht, gut = self.angaben(urteil="nicht_erfuellt"), self.angaben()
        for stories in ([{"story": self.story, "kriterien": schlecht + gut}],
                        [{"story": self.story, "kriterien": schlecht}, {"story": self.story, "kriterien": gut}]):
            with self.subTest(stories=stories):
                self.review(stories)
                self.verweigert("buendel_nennung_doppelt")
                self.assertNotIn(("abnahme", "a1-po"), self.schritte()[0])

    def test_doppelte_nennung_einer_anderen_story_haelt_nicht_auf(self):
        fremd = {"story": "S-998", "kriterien": self.angaben()}
        self.review([fremd, fremd, {"story": self.story, "kriterien": self.angaben()}])
        self.assertEqual(self.schritte()[0], [("abnahme", "a1-po")])
        self.ok(self.schliessen())

    def zweites_kriterium(self, misst, urteil="erfuellt"):
        """s1 misst der T-PO, s2 die genannte Rolle; das Fachreview beurteilt beide."""
        self.sql("UPDATE kriterien SET misst = 'T-PO' WHERE eintrag = ?", self.story)
        (k,) = self.sql("SELECT * FROM kriterien WHERE eintrag = ?", self.story)
        k.update(schluessel="s2", misst=misst)
        self.sql(f"INSERT INTO kriterien ({', '.join(k)}) VALUES ({', '.join('?' * len(k))})", *k.values())
        self.review([{"story": self.story, "kriterien": self.angaben() + self.angaben(schluessel="s2", urteil=urteil)}])

    def test_misst_der_t_po_wird_er_geweckt(self):
        self.zweites_kriterium("")
        self.assertEqual(self.schritte()[0], [("abnahme", "a1-po")])
        self.ok(self.schliessen(messungen={"s1": {"status": "erfuellt", "wert": "", "beleg": "gemessen"}}))

    def test_ein_spaeteres_nicht_erfuellt_geht_vor(self):
        self.zweites_kriterium("", urteil="nicht_erfuellt")
        self.verweigert("kriterium_nicht_erfuellt")
        self.assertNotIn(("abnahme", "a1-po"), self.schritte()[0])

    def test_fehlt_die_messung_des_architekten_gilt_der_gewoehnliche_weg(self):
        self.zweites_kriterium("Architekt")
        self.assertEqual(self.verweigert("eigenes_ergebnis_fehlt")["daten"]["misst"], "Architekt")
        arbeit, uebersprungen = self.schritte()
        self.assertNotIn(("abnahme", "a1-po"), arbeit)
        self.assertNotIn("buendel_schliessen_wartet", [g for g, _ in uebersprungen])

    def test_offener_antrag_wartet_statt_einzuarbeiten(self):
        for grund in ("kriterium_antrag_offen", "verwerf_antrag_offen"):
            with self.subTest(grund=grund), mock.patch.object(backlog, "_kein_antrag_offen", side_effect=kern.Verweigert(grund)):
                self.assertEqual(self.schritte(), ([], [("buendel_schliessen_wartet", grund)]))

    def test_t_po_als_autor_wird_nicht_geweckt(self):
        self.sql("UPDATE berichte SET agent = 'a1-po' WHERE eintrag = ?", PAKET)
        self.assertNotIn(("abnahme", "a1-po"), self.schritte()[0])

    def test_zaehlt_als_abnahme(self):
        self.ok(self.schliessen())
        kette = kern.nachweise_lesen()
        eintrag = next(e for e in kette if e["art"] == "backlog.buendel_schliessen" and e["ergebnis"] == "DECIDED")
        tag = eintrag["ts"][:10]
        self.assertEqual(tagesblatt._abnahmen_je_tag([tag]), {tag: 1})
        (feature,) = self.sql("SELECT parent FROM eintraege WHERE id = ?", self.story)
        self.sql("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", PAKET)
        with kern.lesen() as db:
            self.assertEqual(zaehlung.messereignisse(db, feature["parent"], kette), [("stories_abgenommen", "")])

    def test_einwand_davor_und_danach(self):
        def zeile(art, kennung, seq):
            return {"ergebnis": "DECIDED", "art": art, "seq": seq, "daten": {"id": kennung}}
        for folge, erwartet in (((1, 2), True), ((2, 1), False)):
            kette = [zeile("backlog.befund", "BF-1", folge[0]), zeile("backlog.buendel_schliessen", self.story, folge[1])]
            with self.subTest(folge=folge), mock.patch.object(kern, "nachweise_lesen", return_value=kette):
                self.assertEqual(backlog._abgenommen_nach(self.story, ["BF-1"]), erwartet)


if __name__ == "__main__":
    unittest.main()
