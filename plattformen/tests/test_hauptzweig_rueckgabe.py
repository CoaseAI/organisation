"""S-1071/S-1234 (F-304 k6, S1.1, ADR 129): Rückgabe wegen des Hauptzweigs zählt nicht als Runde (OPL-235), und die Plattform arbeitet main vor dem fertigen Bericht
selbst ein, bei jeder Story mit Claim und auch bei Dateien, die beide Seiten ändern, solange `merge-tree` keinen Konflikt meldet. Echte temporäre git-Repos
wie in `test_merge_queue`; die Negativtests prüfen die REFUSED-Codes und dass nichts übrig bleibt."""
from unittest import mock

import test_einarbeiten  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
from test_prueflauf import PRODUKT

import backlog
import etappenlauf
import integration
import kern
import messlauf
import takt

ZEILEN = "".join(f"zeile {n}\n" for n in range(1, 11))


class VorBericht(test_einarbeiten.EinarbeitenTest):
    """Hilfen wie `test_merge_queue.QueueTest`, aber ohne dieses Modul zu importieren: Es gehört zu org-plattform-2, dieses Modul zu org-plattform."""

    def setUp(self):
        super().setUp()
        for ersatz in (mock.patch.object(messlauf, "_messpruefungen", return_value={PRODUKT: ["unittest"]}),):
            ersatz.start()
            self.addCleanup(ersatz.stop)

    def gezogen_mit_commit(self, story):
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        (ordner / "a.txt").write_text("A\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *test_einarbeiten.GIT_ICH, "commit", "--quiet", "-m", "Story")
        return fence, ordner

    def melden(self, story, fence, fertig=True):
        with self.als("a1-autor-1"):
            return self.ok(backlog.bericht_abgeben(story, fence, "Bericht", ["commit"], fertig=fertig))

    def geplant(self, story):
        return [art for art, _, gegenstand in self.arbeit() if gegenstand == story]

    def gemeinsame_datei(self):
        """`gemeinsam.txt` steht schon auf main, wenn die Story zieht; sie ändert dort Zeile 1 und committet."""
        self.main_weiter({"gemeinsam.txt": ZEILEN})
        story = self.story_bereit(pruefung="unittest")
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        (ordner / "gemeinsam.txt").write_text(ZEILEN.replace("zeile 1\n", "story 1\n"), encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *test_einarbeiten.GIT_ICH, "commit", "--quiet", "-m", "Story")
        return story, fence, ordner

    def runde_und_rueckgaben(self, story):
        with kern.lesen() as db:
            return (self.eintrag(story)["runde"], db.execute("SELECT COUNT(*) FROM rueckgaben WHERE eintrag = ?", (story,)).fetchone()[0])

    def test_story_ohne_release_wird_vor_dem_bericht_eingearbeitet_ohne_runde(self):
        story = self.story_bereit(pruefung="unittest")
        _, ordner = self.gezogen_mit_commit(story)
        weiter = self.main_weiter({"weiter.txt": "weiter\n"})
        self.assertIn("einarbeiten", self.geplant(story))
        self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        self.git(ordner, "merge-base", "--is-ancestor", weiter, "HEAD")
        self.assertEqual(self.runde_und_rueckgaben(story), (1, 0))
        self.assertNotIn("einarbeiten", self.geplant(story))

    def test_gemeinsame_datei_ohne_konflikt_wird_eingearbeitet(self):
        story, _, ordner = self.gemeinsame_datei()
        weiter = self.main_weiter({"gemeinsam.txt": ZEILEN.replace("zeile 10\n", "main 10\n")})
        self.assertIn("einarbeiten", self.geplant(story))
        self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        self.git(ordner, "merge-base", "--is-ancestor", weiter, "HEAD")
        text = (ordner / "gemeinsam.txt").read_text(encoding="utf-8")
        self.assertEqual((text.startswith("story 1\n"), text.endswith("main 10\n")), (True, True), "beide Änderungen stehen im Merge")
        self.assertEqual(self.runde_und_rueckgaben(story), (1, 0))

    def test_negativ_konflikt_in_gemeinsamer_datei_bleibt_beim_t_ut(self):
        story, _, ordner = self.gemeinsame_datei()
        alt = self.kopf(ordner)
        self.main_weiter({"gemeinsam.txt": ZEILEN.replace("zeile 1\n", "main 1\n")})
        self.assertNotIn("einarbeiten", self.geplant(story))
        baum = next(b for b in integration.prueflauf.koepfe(story) if b["produkt"] == PRODUKT)
        self.assertEqual(integration.einarbeitbar(baum, ueberlappung=True)["grund"], "konflikt")
        self.assertEqual((self.kopf(ordner), self.runde_und_rueckgaben(story)), (alt, (1, 0)))

    def test_negativ_nach_dem_bericht_bleibt_ueberlappung_gesperrt(self):
        story, fence, ordner = self.gemeinsame_datei()
        self.melden(story, fence)
        self.main_weiter({"gemeinsam.txt": ZEILEN.replace("zeile 10\n", "main 10\n")})
        baum = next(b for b in integration.prueflauf.koepfe(story) if b["produkt"] == PRODUKT)
        gesperrt = integration.einarbeitbar(baum)
        self.assertEqual((gesperrt["ok"], gesperrt["grund"], gesperrt["dateien"]), (False, "dateien_ueberlappen", ["gemeinsam.txt"]))
        self.assertTrue(integration.einarbeitbar(baum, ueberlappung=True)["ok"], "nur vor dem Bericht ist der Schalter gesetzt")

    def test_negativ_sperrliste_gilt_auch_vor_dem_bericht(self):
        story = self.story_bereit(pruefung="unittest")
        _, ordner = self.gezogen_mit_commit(story)
        alt = self.kopf(ordner)
        self.main_weiter({".github/workflows/x.yml": "on: push\n"})
        self.assertNotIn("einarbeiten", self.geplant(story))
        baum = next(b for b in integration.prueflauf.koepfe(story) if b["produkt"] == PRODUKT)
        self.assertEqual(integration.einarbeitbar(baum, ueberlappung=True)["grund"], "sperrliste")
        self.assertEqual(self.kopf(ordner), alt)

    def test_negativ_geprueft_team_ohne_bericht_fertig_wird_nicht_vor_dem_bericht_eingearbeitet(self):
        """Status `geprueft_team` mit bericht_fertig 0 liegt nicht in VOR_BERICHT: Weder plant der Takt `einarbeiten`, noch gibt `_release_vor_bericht` etwas zurück."""
        story = self.story_bereit(pruefung="unittest")
        _, ordner = self.gezogen_mit_commit(story)
        alt = self.kopf(ordner)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'geprueft_team', bericht_fertig = 0 WHERE id = ?", (story,))
        self.main_weiter({"weiter.txt": "weiter\n"})
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["status"], eintrag["bericht_fertig"]), ("geprueft_team", 0))
        with kern.lesen() as db:
            self.assertIsNone(takt._release_vor_bericht(db, eintrag, story, ""))
        self.assertNotIn("einarbeiten", self.geplant(story))
        with kern.lesen() as db:
            with self.assertRaises(kern.Verweigert) as fall:
                integration.einarbeiten(db, eintrag, [])
        self.assertEqual(fall.exception.grund, "status_falsch")
        self.assertEqual((self.kopf(ordner), self.runde_und_rueckgaben(story)), (alt, (1, 0)))

    def faellig(self, story):
        return next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)

    def baum(self, story):
        return next(b for b in integration.prueflauf.koepfe(story) if b["produkt"] == PRODUKT)

    def test_negativ_merge_stopp_gilt_auch_vor_dem_bericht(self):
        """FR-411, Befund 1: Unter S-473 plant der Takt nichts und weckt den T-UT; der Schritt verweigert `etappenlauf_rot`."""
        story = self.story_bereit(pruefung="unittest")
        _, ordner = self.gezogen_mit_commit(story)
        alt = self.kopf(ordner)
        self.main_weiter({"weiter.txt": "weiter\n"})
        arbeit = self.faellig(story)
        self.assertEqual(arbeit["art"], "einarbeiten")
        with mock.patch.object(etappenlauf, "stopps", return_value=[{"id": "EL-1", "produkt": PRODUKT, "zustand": "rot"}]), \
                mock.patch.object(etappenlauf, "_ausgenommen", return_value=False):
            self.assertEqual(self.geplant(story), ["umsetzung"])
            self.nein(takt._starten(arbeit), "etappenlauf_rot")
        self.assertEqual((self.kopf(ordner), self.runde_und_rueckgaben(story)), (alt, (1, 0)))
        self.assertEqual(self.geplant(story), ["einarbeiten"], "Warten auf Grün merkt sich nichts")

    def test_negativ_rote_feste_pruefungen_wecken_den_t_ut(self):
        """FR-411, Befund 2 (a)."""
        story = self.story_bereit(pruefung="unittest")
        _, ordner = self.gezogen_mit_commit(story)
        alt = self.kopf(ordner)
        self.main_weiter({"weiter.txt": "weiter\n"})
        with mock.patch.object(integration, "_feste_pruefungen", return_value=[{"produkt": PRODUKT, "grund": "festpruefung_rot", "befunde": []}]):
            self.assertEqual(self.geplant(story), ["umsetzung"])
        self.assertEqual(self.kopf(ordner), alt)

    def test_negativ_ohne_eigene_rechnung_bleibt_die_ueberlappung_beim_t_ut(self):
        """FR-411, Befund 2 (b): Beide Seiten legen dieselbe Datei gleich an; `merge-tree` kennt keinen Konflikt, `_dreiwege` rechnet den Pfad nicht."""
        story = self.story_bereit(pruefung="unittest")
        _, ordner = self.gezogen_mit_commit(story)  # legt a.txt mit "A\n" an
        alt = self.kopf(ordner)
        self.main_weiter({"a.txt": "A\n"})
        gesperrt = integration.einarbeitbar(self.baum(story), ueberlappung=True)
        self.assertEqual((gesperrt["ok"], gesperrt["grund"], gesperrt["dateien"]), (False, "dateien_ueberlappen", ["a.txt"]))
        self.assertEqual(self.geplant(story), ["umsetzung"])
        self.assertEqual(self.kopf(ordner), alt)

    def test_negativ_verfaelschter_merge_baum_ist_merge_baum_falsch_und_weckt_den_t_ut(self):
        """FR-411, Befunde 2 und 3: Die Nachprüfung `_dreiwege` verweigert, nichts bleibt stehen, und am selben Stand plant der Takt den Schritt nicht neu."""
        story, _, ordner = self.gemeinsame_datei()
        alt = self.kopf(ordner)
        self.main_weiter({"gemeinsam.txt": ZEILEN.replace("zeile 10\n", "main 10\n")})
        arbeit = self.faellig(story)
        echt = integration.einarbeitbar

        def verfaelscht(baum, main=None, ueberlappung=False):
            ergebnis = echt(baum, main, ueberlappung)
            blob = integration._blob_schreiben(ergebnis["ordner"], b"eingeschmuggelt\n")
            ergebnis["baum"] = integration._baum_mit(ergebnis["ordner"], ergebnis["baum"], {"gemeinsam.txt": (integration.DATEI, blob)})
            return ergebnis

        with mock.patch.object(integration, "einarbeitbar", side_effect=verfaelscht):
            self.nein(takt._starten(arbeit), "merge_baum_falsch")
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain")), (alt, ""))
        self.assertEqual(self.runde_und_rueckgaben(story), (1, 0))
        self.assertEqual(self.geplant(story), ["umsetzung"])
        self.assertEqual(self.geplant(story), ["umsetzung"], "die Marke bleibt über die Durchgänge")
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.assertEqual(self.geplant(story), ["einarbeiten"], "neuer Hauptzweig, neuer Versuch")

    def zurueck(self, story, agent="a1-autor-1"):
        with self.als(agent):
            return self.ok(backlog.zurueckgeben(story, "main ist weiter", art="hauptzweig", ursache="infrastruktur"))

    def stand_runden(self, story):
        eintrag = self.eintrag(story)
        return eintrag["runde"], eintrag["auto_rueckgaben"], backlog.gezaehlte_runden(eintrag)

    def test_vor_dem_bericht_zaehlt_die_hauptzweig_rueckgabe_nicht(self):
        """BF-546: main fehlt nachweislich, gleich ob der Claim-Inhaber oder der T-PO zurückgibt; Deckel und Folge roter Läufe bleiben."""
        story = self.story_bereit(pruefung="unittest")
        self.gezogen_mit_commit(story)
        self.main_weiter({"weiter.txt": "weiter\n"})
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET rote_folge = 2 WHERE id = ?", (story,))
        vorher = self.eintrag(story)
        for nummer, agent in enumerate(("a1-autor-1", "a1-po"), 1):
            with self.subTest(agent=agent):
                if nummer > 1:
                    with self.als("a1-autor-1"):
                        self.ok(backlog.ziehen(story))
                daten = self.zurueck(story, agent)
                self.assertEqual((daten["gezaehlt"], daten["status"]), (False, "zurueck"))
                self.assertEqual(self.stand_runden(story), (1 + nummer, nummer, 1))
        nachher = self.eintrag(story)
        self.assertEqual((nachher["deckel_seit"], nachher["rote_folge"]), (vorher["deckel_seit"], 2))

    def test_negativ_hauptzweig_schon_enthalten_zaehlt_als_runde(self):
        story = self.story_bereit(pruefung="unittest")
        self.gezogen_mit_commit(story)
        self.assertTrue(self.zurueck(story)["gezaehlt"])
        self.assertEqual(self.stand_runden(story), (2, 0, 2))

    def test_negativ_ohne_arbeitsbaum_ist_nichts_belegt_und_die_rueckgabe_zaehlt(self):
        story = self.story_bereit(pruefung="unittest")
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.assertTrue(self.zurueck(story)["gezaehlt"])
        self.assertEqual(self.stand_runden(story), (2, 0, 2))

    def test_negativ_deckel_erreicht_haelt_auch_nach_zaehlfreier_rueckgabe(self):
        story = self.story_bereit(pruefung="unittest")
        self.gezogen_mit_commit(story)
        self.main_weiter({"weiter.txt": "weiter\n"})
        for nummer in range(backlog.DECKEL_LAEUFE):
            self.lauf_buchen(f"r-{nummer}", story=story, kosten=0.01)
        self.assertFalse(self.zurueck(story)["gezaehlt"])
        with self.als("a1-autor-1"):
            antwort = self.nein(backlog.ziehen(story), "angehalten")
        self.assertEqual(antwort["daten"]["deckel"]["laeufe"], backlog.DECKEL_LAEUFE)

    def test_negativ_nach_dem_bericht_gibt_der_t_ut_nicht_wegen_main_zurueck(self):
        story = self.story_bereit(pruefung="unittest")
        fence, _ = self.gezogen_mit_commit(story)
        self.melden(story, fence)
        self.main_weiter({"weiter.txt": "weiter\n"})
        for agent in ("a1-autor-1", "a1-teamcoach"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(backlog.zurueckgeben(story, "main ist weiter", art="hauptzweig", ursache="infrastruktur"), "hauptzweig_arbeitet_plattform_ein")
        self.assertEqual(self.runde_und_rueckgaben(story), (1, 0))
