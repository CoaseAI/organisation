"""S-654: Arbeitsbäume abgeschlossener Stories räumen, bei Abnahme und Verwerfen und nachgeholt mit `./firma werkstatt raeumen` und einmal am Tag im Takt.
Nur `git worktree remove` ohne `--force`; der Zweig bleibt; was nicht gesichert oder ignoriert ist, bleibt stehen und geht an den T-PO. Echte temporäre
git-Repos wie in `test_integration`."""
import contextlib
import io
from unittest import mock

from test_prueflauf import PRODUKT, PrueflaufTest

import backlog
import cli
import integration
import kern
import launcher
import takt
import werkstatt

# Jeder Status eines Eintrags, der kein Ende ist.
OFFENE_STATUS = ("entwurf", "bereit", "gezogen", "in_arbeit", "zurueck", "geprueft_team", "geprueft_aussen")


class RaeumenTest(PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.repo = self.produkt({".gitignore": "*.log\n"})

    def bis_aussen(self, offen=None):
        """Story mit committetem Arbeitsbaum, bis zur Außenprüfung; `offen` bleibt uncommittet liegen."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"}, offen)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        return story, ordner

    def abnehmen(self, story):
        messungen = self.abnahme_messungen(story)
        with self.als("a1-po"):
            return self.ok(backlog.abnehmen(story, notiz="gemessen", messungen=messungen))

    def mit_baum(self):
        """Gezogene und zurückgegebene Story mit sauberem Arbeitsbaum, ohne Claim."""
        story, fence = self.story_gezogen()
        with self.als("a1-autor-1"):
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
            self.ok(backlog.zurueckgeben(story, "Test"))
        return story, ordner

    def verwerfen(self, story):
        with self.als(None):
            return self.ok(backlog.verwerfen_mensch("gruender", story, "nicht mehr nötig"))

    def zweig_da(self, story):
        return bool(self.git(self.repo, "rev-parse", "--verify", f"refs/heads/story/{story}"))

    def registriert(self, ordner):
        return f"worktree {ordner.resolve()}" in self.git(self.repo, "worktree", "list", "--porcelain").splitlines()

    def meldungen(self, story):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM nachrichten WHERE vorgang = ? ORDER BY id", (f"arbeitsbaum:{story}:{PRODUKT}",)))

    def nachholen(self):
        with self.als(None):
            return werkstatt.alle_raeumen()


class BeiAbnahmeUndVerwerfen(RaeumenTest):
    def test_a_abnahme_entfernt_den_sauberen_arbeitsbaum_und_der_zweig_bleibt(self):
        story, ordner = self.bis_aussen()
        self.assertTrue(self.registriert(ordner))
        antwort = self.abnehmen(story)
        self.assertEqual(antwort["arbeitsbaeume"], {"geraeumt": [{"story": story, "produkt": PRODUKT}]})
        self.assertFalse(ordner.exists())
        self.assertFalse(self.registriert(ordner))
        self.assertTrue(self.zweig_da(story))
        self.assertEqual(self.meldungen(story), [])
        self.assertEqual(self.letzter("werkstatt.arbeitsbaum_geraeumt")["daten"], {"story": story, "produkt": PRODUKT})

    def test_a_verwerfen_entfernt_den_sauberen_arbeitsbaum_und_der_zweig_bleibt(self):
        story, ordner = self.mit_baum()
        antwort = self.verwerfen(story)
        self.assertEqual(antwort["arbeitsbaeume"], {"geraeumt": [{"story": story, "produkt": PRODUKT}]})
        self.assertFalse(ordner.exists())
        self.assertFalse(self.registriert(ordner))
        self.assertTrue(self.zweig_da(story))

    def test_a_vorgemerktes_verwerfen_raeumt_im_takt(self):
        story, ordner = self.mit_baum()
        with kern.transaktion() as db:
            db.execute("INSERT INTO verwerfungen_vorgemerkt (id, eintrag, grund, mensch, run, agent, status, ts) VALUES ('VV-1', ?, 'g', 'gruender', '', '', 'offen', ?)",
                       (story, kern.jetzt_iso()))
        with self.als(None):
            ergebnisse = takt._vormerkungen_ausfuehren(kern.modell())
        self.assertEqual([e["status"] for e in ergebnisse], ["ausgefuehrt"])
        self.assertFalse(ordner.exists())
        self.assertTrue(self.zweig_da(story))

    def test_b_nicht_gesicherte_datei_bleibt_wird_gemeldet_und_die_abnahme_gelingt(self):
        story, ordner = self.bis_aussen(offen={"notiz.txt": "nicht gesichert\n"})
        antwort = self.abnehmen(story)
        self.assertEqual(antwort["status"], "abgenommen")
        self.assertEqual(self.eintrag(story)["status"], "abgenommen")
        self.assertEqual(antwort["arbeitsbaeume"], {"geblieben": [{"story": story, "produkt": PRODUKT, "grund": "nicht_gesichert_oder_ignoriert"}]})
        self.assertEqual((ordner / "notiz.txt").read_text(encoding="utf-8"), "nicht gesichert\n")
        self.assertTrue(self.registriert(ordner))
        meldung = self.meldungen(story)
        self.assertEqual([(m["an"], m["code"]) for m in meldung], [("a1-po", "info.system.notice")])
        self.assertEqual(self.letzter("werkstatt.arbeitsbaum_bleibt")["daten"]["grund"], "nicht_gesichert_oder_ignoriert")

    def test_b_geaenderte_datei_bleibt_beim_verwerfen(self):
        story, ordner = self.mit_baum()
        (ordner / "README.md").write_text("geändert\n", encoding="utf-8")
        antwort = self.verwerfen(story)
        self.assertEqual(antwort["status"], "verworfen")
        self.assertEqual((ordner / "README.md").read_text(encoding="utf-8"), "geändert\n")
        self.assertEqual(len(self.meldungen(story)), 1)

    def test_b_ignorierte_datei_bleibt_obwohl_git_sie_loeschen_wuerde(self):
        story, ordner = self.mit_baum()
        (ordner / "lauf.log").write_text("ignoriert\n", encoding="utf-8")
        self.assertEqual(self.git(ordner, "status", "--porcelain"), "", "für git ist der Baum sauber")
        antwort = self.verwerfen(story)
        self.assertEqual(antwort["arbeitsbaeume"]["geblieben"][0]["grund"], "nicht_gesichert_oder_ignoriert")
        self.assertTrue((ordner / "lauf.log").is_file())

    def test_b_verborgene_aenderung_bleibt(self):
        story, ordner = self.mit_baum()
        self.git(ordner, "update-index", "--assume-unchanged", "README.md")
        (ordner / "README.md").write_text("verborgen\n", encoding="utf-8")
        self.assertEqual(self.verwerfen(story)["arbeitsbaeume"]["geblieben"][0]["grund"], "index_verborgen")
        self.assertTrue(ordner.is_dir())

    def test_b_losgeloester_head_offener_vorgang_und_verschachteltes_repo_bleiben(self):
        faelle = {"falscher_zweig": lambda o: self.git(o, "checkout", "--quiet", "--detach"),
                  "untermodul": lambda o: self.git(self.home, "init", "--quiet", str(o / "innen")),
                  "vorgang_offen": lambda o: (werkstatt.prueflauf.arbeitsbaum_gitdir(o, PRODUKT) / "MERGE_HEAD").write_text("0" * 40 + "\n")}
        for grund, stoeren in faelle.items():
            with self.subTest(grund=grund):
                story, ordner = self.mit_baum()
                stoeren(ordner)
                self.assertEqual(self.verwerfen(story)["arbeitsbaeume"]["geblieben"][0]["grund"], grund)
                self.assertTrue(ordner.is_dir())

    def test_b_gesperrter_arbeitsbaum_bleibt_ohne_force(self):
        story, ordner = self.mit_baum()
        self.git(self.repo, "worktree", "lock", str(ordner))
        self.assertEqual(self.verwerfen(story)["arbeitsbaeume"]["geblieben"][0]["grund"], "git_verweigert")
        self.assertTrue(ordner.is_dir())

    def test_fehler_beim_raeumen_verhindert_die_abnahme_nie(self):
        story, ordner = self.bis_aussen()
        with mock.patch.object(werkstatt, "_arbeitsbaeume", side_effect=RuntimeError("kaputt")):
            antwort = self.abnehmen(story)
        self.assertEqual(self.eintrag(story)["status"], "abgenommen")
        self.assertEqual(antwort["arbeitsbaeume"], {"fehler": [{"story": story, "schritt": "suchen", "fehler": "RuntimeError"}]})
        self.assertTrue(ordner.is_dir())
        self.assertEqual(self.git(self.repo, "rev-parse", "main"), self.git(self.repo, "rev-parse", f"story/{story}"), "main bleibt vorgespult")

    def test_verweigerte_abnahme_raeumt_nichts(self):
        story, ordner = self.bis_aussen()
        with self.als("a1-autor-1"):
            self.nein(backlog.abnehmen(story), "nur_po_des_teams")
        self.assertTrue(ordner.is_dir())


class Nachholen(RaeumenTest):
    def test_c_nur_abgenommene_und_verworfene_stories(self):
        story, ordner = self.mit_baum()
        for status in OFFENE_STATUS:
            with self.subTest(status=status):
                self.setze(story, status=status)
                self.assertEqual(self.nachholen(), {})
                with self.als(None):
                    self.assertEqual(werkstatt.raeumen([story]), {}, "auch der direkte Aufruf räumt keinen offenen Status")
                self.assertTrue(ordner.is_dir())
                self.assertTrue(self.registriert(ordner))
        for status in ("abgenommen", "verworfen"):
            with self.subTest(status=status):
                if not ordner.exists():
                    self.git(self.repo, "worktree", "add", "--quiet", str(ordner), f"story/{story}")
                self.setze(story, status=status)
                self.assertEqual(self.nachholen(), {"geraeumt": [{"story": story, "produkt": PRODUKT}]})
                self.assertFalse(ordner.exists())
                self.assertTrue(self.zweig_da(story))

    def test_c_offene_story_bleibt_neben_einer_abgeschlossenen_und_notizen_bleiben(self):
        fertig, fertig_ordner = self.mit_baum()
        offen, offen_ordner = self.mit_baum()
        notiz = fertig_ordner.parent / "notiz.md"
        notiz.write_text("Notiz\n", encoding="utf-8")
        self.setze(fertig, status="abgenommen")
        self.assertEqual(self.nachholen(), {"geraeumt": [{"story": fertig, "produkt": PRODUKT}]})
        self.assertFalse(fertig_ordner.exists())
        self.assertTrue(offen_ordner.is_dir())
        self.assertTrue(notiz.is_file())

    def test_eine_meldung_je_grund_auch_nach_einem_start_und_raeumen_sobald_sauber(self):
        story, ordner = self.mit_baum()
        (ordner / "offen.txt").write_text("x\n", encoding="utf-8")
        self.verwerfen(story)
        self.nachholen()
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        takt._alte_versuche_entfernen([])
        self.nachholen()
        self.assertEqual(len(self.meldungen(story)), 1)
        with kern.lesen() as db:
            self.assertEqual([k for k in backlog.gemeldet_aktuell(db) if k.startswith("arbeitsbaum")], [], "keine Sperre, keine Ampel")
        (ordner / "offen.txt").unlink()
        self.assertEqual(self.nachholen(), {"geraeumt": [{"story": story, "produkt": PRODUKT}]})

    def test_unsicheres_git_laesst_den_baum_stehen(self):
        story, ordner = self.mit_baum()
        self.setze(story, status="abgenommen")
        self.git(self.repo, "config", "core.fsmonitor", "/bin/false")
        self.assertEqual(self.nachholen()["geblieben"][0]["grund"], integration.GRUND_UNSICHER)
        self.assertTrue(ordner.is_dir())

    def test_takt_holt_einmal_am_tag_nach(self):
        story, ordner = self.mit_baum()
        self.setze(story, status="abgenommen")
        with self.als(None):
            self.assertEqual(werkstatt.taeglich_raeumen(), {"geraeumt": [{"story": story, "produkt": PRODUKT}]})
        self.git(self.repo, "worktree", "add", "--quiet", str(ordner), f"story/{story}")
        with self.als(None):
            self.assertIsNone(werkstatt.taeglich_raeumen())
        self.assertTrue(ordner.is_dir())
        with kern.transaktion() as db:
            db.execute("UPDATE takt_versuche SET zustand = '2000-01-01' WHERE schluessel = ?", (werkstatt.RAEUM_TAG_MARKE,))
        takt._alte_versuche_entfernen([])
        with self.als(None):
            self.ok(takt.einmal(max_parallel=1, abgekoppelt=False))
        self.assertFalse(ordner.exists(), "der Durchgang des Takts ruft das Nachholen auf")

    def test_befehl_firma_werkstatt_raeumen(self):
        story, ordner = self.mit_baum()
        self.setze(story, status="abgenommen")
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(["werkstatt", "raeumen"])
        self.assertEqual(code, 0, ausgabe.getvalue())
        self.assertIn("geraeumt", ausgabe.getvalue())
        self.assertFalse(ordner.exists())
