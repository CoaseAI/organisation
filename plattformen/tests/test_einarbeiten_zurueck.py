"""S-653 (Messzeit senken, Teil c): aus `test_einarbeiten.py` unverändert hierher verschoben, damit keine Testdatei die Dauer der Suite bestimmt:
eingearbeitet oder zurückgegeben. Basisklasse und Hilfen bleiben in `test_einarbeiten.py`.

Der Dateiname liegt in test_[a-j]*.py (Suite org-plattform), wie `test_einarbeiten.py`.
"""
import json
import threading
from unittest import mock

from hilfe import FirmaTest, schreibe_json
from test_einarbeiten import EinarbeitenTest, FIRMA
from test_fachreview import modell as fachreview_modell
from test_prueflauf import GIT_ICH, PRODUKT

import backlog
import fachreview
import integration
import kern
import prueflauf
import takt


class Eingearbeitet(EinarbeitenTest):
    def test_im_durchgang_des_takts(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        alt = self.kopf(ordner)
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.assertIn(("einarbeiten", "", story), self.arbeit())
        echt, threads = takt._starten, []

        def starten(eintrag):
            threads.append((eintrag["art"], threading.current_thread() is threading.main_thread()))
            return echt(eintrag)
        with mock.patch.object(takt, "_starten", side_effect=starten):
            gestartet = self.ok(takt.einmal())["gestartet"]
        self.assertEqual([(g["art"], g["status"], g["is_error"]) for g in gestartet], [("einarbeiten", "DECIDED", None)])
        self.assertEqual(threads, [("einarbeiten", True)], "allein im Hauptthread, vor den Blöcken mit Läufen (blinde Prüfung, M1)")
        self.assertEqual((self.eintrag(story)["status"], self.git(ordner, "rev-parse", "HEAD^1")), ("in_arbeit", alt))

    def test_getrennt_und_ohne_konflikt_eingearbeitet_runde_bleibt(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        alt = self.kopf(ordner)
        main = self.main_weiter({"weiter.txt": "weiter\n"})
        vorher = self.eintrag(story)
        daten = self.ok(self.schritt(story))
        neu = self.kopf(ordner)
        eintrag = self.eintrag(story)
        self.assertEqual((daten["status"], daten["anzahl"], daten["produkte"]), ("eingearbeitet", 1, [{"produkt": PRODUKT, "von": alt, "nach": neu, "main": main}]))
        self.assertEqual((eintrag["status"], eintrag["runde"], eintrag["auto_rueckgaben"], eintrag["bericht_fertig"]), ("in_arbeit", vorher["runde"], 0, 1))
        self.assertNotEqual(eintrag["geaendert"], "", "geaendert ist neu: ein neuer Zustand für die Zähler des Takts")
        self.assertEqual(self.git(ordner, "log", "-1", "--format=%P"), f"{alt} {main}")
        self.assertEqual(self.git(ordner, "symbolic-ref", "--short", "HEAD"), f"story/{story}")
        self.assertTrue((ordner / "weiter.txt").exists())
        self.assertEqual(self.git(ordner, "status", "--porcelain"), "")
        self.assertEqual(self.berichtet(eintrag), {PRODUKT: neu})
        zeile = self.zeilen(story)[0]
        self.assertEqual((zeile["id"], zeile["runde"], zeile["produkt"], zeile["von_commit"], zeile["nach_commit"], zeile["main_sha"]),
                         ("EI-1", vorher["runde"], PRODUKT, alt, neu, main))
        nachweis = self.letzter("integration.einarbeiten")
        self.assertEqual((nachweis["agent"], nachweis["ergebnis"], nachweis["daten"]["identitaet"]), ("takt", "DECIDED", FIRMA[0]))
        self.assertNotIn(str(self.home), str(nachweis))
        self.assertIn(("team_pruefung", "a1-teamcoach", story), self.arbeit(), "Ohne mechanische Kriterien weiter zur Teamprüfung")
        self.bis_aussen(story)
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.assertEqual(self.kopf(self.repo), neu, "Die Abnahme spult main per Fast-Forward auf den Merge-Commit der Firma")

    def test_nach_der_aussenpruefung_laeuft_der_prueflauf_neu_und_das_tor_haelt(self):
        story, ordner = self.story_mit_bericht({"probe.txt": "Probe\n"})
        self.pruefen(story)
        self.bis_aussen(story)
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.ok(self.schritt(story))
        neu = self.kopf(ordner)
        self.assertEqual(self.eintrag(story)["status"], "geprueft_aussen")
        self.assertEqual([a[0] for a in self.arbeit() if a[2] == story], ["prueflauf"], "auch nach der Außenprüfung läuft der Prüflauf neu")
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "prueflauf_veraltet")
        self.assertNotEqual(self.kopf(self.repo), neu)
        daten = self.pruefen(story)
        self.assertEqual((daten["ergebnis"], daten["laeufe"][0]["commit_hash"]), ("gruen", neu))
        self.assertEqual(self.eintrag(story)["status"], "geprueft_aussen", "grün bleibt der Status")
        self.assertIn(("abnahme", "a1-po", story), self.arbeit())
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.assertEqual(self.kopf(self.repo), neu)

    def test_nach_der_teampruefung_verlangt_die_aussenpruefung_gruen_am_neuen_commit(self):
        story, _ = self.story_mit_bericht({"probe.txt": "Probe\n"})
        self.pruefen(story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.ok(self.schritt(story))
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(story), "prueflauf_veraltet")
        self.pruefen(story)
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))

    def test_rot_nach_dem_einarbeiten_geht_zurueck_wie_heute(self):
        story, _ = self.story_mit_bericht({"probe.txt": "Probe\n"})
        self.pruefen(story)
        self.bis_aussen(story)
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.ok(self.schritt(story))
        daten = self.pruefen(story, "rot")
        eintrag = self.eintrag(story)
        self.assertEqual((daten["zurueckgegeben"], eintrag["status"], eintrag["runde"], eintrag["auto_rueckgaben"]), (True, "zurueck", 2, 1))

    def test_merge_commit_mit_firmen_identitaet_ohne_hooks_und_signatur(self):
        """Die Identität kommt aus `git_identitaet`, nie aus Repo oder Mensch: auch `author.*` und `committer.*` im Repo übersteuern sie nicht. Hooks am
        Standardort laufen nicht (`OHNE_HOOKS`, Plumbing ohne Hooks), `commit.gpgSign` im Repo signiert nicht (sonst scheiterte der Commit ohne Schlüssel).
        Blinde Prüfung zu Block 6, H1: `branch.<zweig>.mergeoptions` aus der gemeinsamen Konfiguration wirkt nicht (`-F<datei>` trüge sonst eine fremde Datei
        in die Nachricht, `-s<name>` startete `git-merge-<name>`)."""
        kern.konfiguration_setzen(git_name="Gruender Beispiel", git_email="gruender@example.invalid")
        for schluessel, wert in (("user.name", "Gruender Beispiel"), ("user.email", "gruender@example.invalid"), ("author.email", "gruender@example.invalid"),
                                 ("committer.name", "Gruender Beispiel"), ("commit.gpgSign", "true")):
            self.git(self.repo, "config", schluessel, wert)
        marke = self.home / "hook-lief"
        hooks = self.repo / ".git" / "hooks"
        for name in ("pre-merge-commit", "prepare-commit-msg", "commit-msg", "post-commit", "post-merge", "post-checkout", "reference-transaction", "post-rewrite"):
            (hooks / name).write_text(f"#!/bin/sh\necho {name} >> '{marke}'\n", encoding="utf-8")
            (hooks / name).chmod(0o755)
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        marke.unlink(missing_ok=True)  # `worktree add` nimmt Hooks bewusst aus dem Repo (OFFEN.md e049-19), das ist nicht Block 6
        (ordner / "a.txt").write_text("A\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "A")
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        geheim = self.home / "geheim.txt"
        geheim.write_text("GEHEIM-1234\n", encoding="utf-8")
        self.git(self.repo, "config", f"branch.story/{story}.mergeoptions", f"-F{geheim} -sboese --log")
        main = self.main_weiter({"weiter.txt": "weiter\n"})
        self.ok(self.schritt(story))
        self.assertEqual(self.git(ordner, "log", "-1", "--format=%an|%ae|%cn|%ce|%G?"), f"{FIRMA[0]}|{FIRMA[1]}|{FIRMA[0]}|{FIRMA[1]}|N")
        self.assertEqual(self.git(ordner, "log", "-1", "--format=%B"), f"Hauptzweig main ({main[:12]}) eingearbeitet: Takt der Firma, ohne Modell (Eintrag 060)")
        self.assertFalse(marke.exists(), marke.read_text(encoding="utf-8") if marke.exists() else "")

    def test_mehrere_einarbeitungen_bilden_die_kette_fuer_das_fachreview(self):
        fachreview_modell()
        story = self.story_bereit()
        ordner = self.berichten(story, {"src/sicher/a.py": "A = 1\n"})
        erster = self.kopf(ordner)
        with self.als("a1-autor-2"):
            self.ok(fachreview.fachreview_abgeben(story, "security", "ok"))
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.ok(self.schritt(story))
        zweiter = self.kopf(ordner)
        self.main_weiter({"noch.txt": "noch\n"})
        self.ok(self.schritt(story))
        dritter = self.kopf(ordner)
        with kern.lesen() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            self.assertEqual(integration.kette(db, eintrag, PRODUKT, dritter), [dritter, zweiter, erster])
            self.assertEqual(integration.kette(db, eintrag, "anderes", dritter), [dritter])
            pflichten = fachreview.pflichten(prueflauf.koepfe(story), kern.modell(), {})
            self.assertEqual([(r["id"], c) for r, _, c in pflichten], [("security", dritter)], "der Diff der Story bleibt: dieselbe Regel, neuer Commit")
            self.assertEqual(fachreview.offen(db, eintrag, pflichten), [], "das Review am ersten Commit gilt über zwei Einarbeitungen")
        self.assertIn(("team_pruefung", "a1-teamcoach", story), self.arbeit())
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))

    def test_rot_oder_fehlend_haelt_aussenpruefung_und_abnahme_und_steht_meldet(self):
        """Die Tore nach dem Einarbeiten: `prueflauf_fehlt` vor dem Lauf, `prueflauf_rot` nach einem roten, der an ROT_MAX steht statt zurückzugeben; der
        Takt meldet dann wie in Arbeit (Arbeit `prueflauf`, steht)."""
        story, _ = self.story_mit_bericht({"probe.txt": "Probe\n"})
        self.pruefen(story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.ok(self.schritt(story))
        with kern.transaktion() as db:  # wie ein Prüflauf, den es am neuen Commit noch nicht gibt: nur die Zeilen der Runde fehlen
            db.execute("DELETE FROM prueflaeufe WHERE story = ?", (story,))
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(story), "prueflauf_fehlt")
        self.setze(story, rote_folge=prueflauf.ROT_MAX - 1)
        daten = self.pruefen(story, "rot")
        self.assertEqual((daten["zurueckgegeben"], daten["steht"], self.eintrag(story)["status"]), (False, True, "geprueft_team"))
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(story), "prueflauf_rot")
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story]
        self.assertEqual([(a["art"], a.get("steht")) for a in arbeit], [("prueflauf", True)])
        self.setze(story, status="geprueft_aussen")
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "prueflauf_rot")

    def test_neuer_commit_nach_dem_einarbeiten_braucht_wieder_ein_review_und_geht_zurueck(self):
        """Die Kette gilt nur für Commits aus Einarbeitungen: Ein eigener Commit danach ist ein neuer Stand (H1 aus Eintrag 040 bleibt)."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.ok(self.schritt(story))
        (ordner / "b.txt").write_text("B\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", "danach")
        self.assertIn(("integration", "", story), self.arbeit())
        with kern.lesen() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            self.assertEqual(integration.kette(db, eintrag, PRODUKT, self.kopf(ordner)), [self.kopf(ordner)])


class ZurueckOhneGit(FirmaTest):
    """S-680: aus `Zurueck`, die Rümpfe unverändert. Alle drei prüfen nur Pfadregeln."""

    def test_sperrliste_ordner_selbst_und_weitere_dateien(self):
        """Blinde Prüfung 0.13.0, R1-5: Ein Muster `X/*` sperrt auch `X` selbst (als Datei oder Verweis angelegt, zeigte es sonst ungesperrt woandershin);
        dazu Regeln der Agenten in Unterordnern, `CLAUDE.local.md`, weitere CI, Hooks und Dateien, die beim Betreten des Ordners etwas ausführen."""
        for pfad in (".claude", ".github", "policies", "model/policies", "sub/.claude", "sub/.claude/settings.json", "CLAUDE.local.md", "doku/claude.local.md",
                     ".envrc", "web/.envrc", ".lfsconfig", ".circleci/config.yml", ".circleci", "Jenkinsfile", "azure-pipelines.yml", ".travis.yml",
                     "bitbucket-pipelines.yml", ".husky/pre-commit", "web/.husky/pre-commit", "lefthook.yml", ".devcontainer/devcontainer.json",
                     ".devcontainer.json", ".vscode/tasks.json"):
            self.assertIsNotNone(integration._gesperrt(pfad), pfad)
        for pfad in ("doku/claude.md.txt", "src/github.py", "doku/policies.md", "docs/lefthook.md", "src/envrc.py", "tools/agent/settings.json"):
            self.assertIsNone(integration._gesperrt(pfad), pfad)

    def test_sperrliste_muster(self):
        for pfad in (".github/workflows/ci.yml", ".GitHub/CODEOWNERS", "requirements.txt", "dienste/requirements-dev.txt", "web/package-lock.json",
                     "web/package.json", "poetry.lock", "uv.lock", "Cargo.lock", "go.sum", "pyproject.toml", "model/policies/unumstoesslich.yaml",
                     "Model/Policies/x.yaml", "policies/security-policy.md", "model/pruefumgebung-3.14.txt", ".claude/settings.json", ".pre-commit-config.yaml",
                     "sub/.gitlab-ci.yml"):
            self.assertIsNotNone(integration._gesperrt(pfad), pfad)
        for pfad in ("src/a.py", "README.md", "doku/policies.md", "tests/test_lock.py", "model/organisation.yaml", "plattformen/lockfile.py", "docs/requirements.md"):
            self.assertIsNone(integration._gesperrt(pfad), pfad)

    def test_beruehrt(self):
        self.assertEqual(integration._beruehrt(["X/y.txt", "a"], ["x", "b"]), ["X/y.txt", "x"])
        self.assertEqual(integration._beruehrt(["node_modules/"], ["node_modules/p/i.js"]), ["node_modules/", "node_modules/p/i.js"])
        self.assertEqual(integration._beruehrt(["Ä.txt"], ["ä.txt"]), ["Ä.txt", "ä.txt"])
        self.assertEqual(integration._beruehrt(["a.txt", "doku/b"], ["c.txt", "doku2/b"]), [])


class Zurueck(EinarbeitenTest):
    def zurueck(self, story, grund):
        vorher = self.eintrag(story)
        zeilen = self.zeilen(story)
        daten = self.ok(self.schritt(story))
        eintrag = self.eintrag(story)
        self.assertEqual((daten["status"], daten["grund"], eintrag["status"], eintrag["runde"], eintrag["auto_rueckgaben"]),
                         ("zurueck", grund, "zurueck", vorher["runde"] + 1, vorher["auto_rueckgaben"] + 1))
        self.assertEqual(self.letzter("integration.nicht_eingearbeitet")["daten"]["grund"], grund)
        self.assertIn("`einarbeiten_anfordern` (quelle main)", self.letzter("prueflauf.zurueckgeben")["daten"]["grund"])  # 0.15.0, Baustein b (B9)
        self.assertEqual(self.zeilen(story), zeilen)
        return self.letzter("prueflauf.zurueckgeben")["daten"]["grund"]

    def test_ueberlappende_dateien_gehen_zurueck(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n", "doku/B.md": "B\n"})
        alt = self.kopf(ordner)
        self.main_weiter({"a.txt": "anders\n"})
        text = self.zurueck(story, "dateien_ueberlappen")
        self.assertIn("beide Seiten ändern dieselben Dateien (auch nur in Groß- und Kleinschreibung oder als Ordner der anderen Seite) (`a.txt`)", text)
        self.assertEqual(self.kopf(ordner), alt)

    def test_gross_und_kleinschreibung_zaehlt_als_dieselbe_datei(self):
        story = self.story_bereit()
        self.berichten(story, {"doku/B.md": "B\n"})
        self.main_weiter({"Doku/b.md": "b\n"})
        self.zurueck(story, "dateien_ueberlappen")

    def test_konflikt_geht_zurueck_und_der_baum_bleibt(self):
        """Getrennte Namen, aber eine Datei der einen Seite ist ein Ordner der anderen: Das meldet erst merge-tree (b)."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"x/a.txt": "A\n"})
        alt, dateien = self.kopf(ordner), self.git(ordner, "ls-files")
        self.main_weiter({"x": "eine Datei\n"})
        text = self.zurueck(story, "konflikt")
        self.assertIn("git meldet einen Konflikt", text)
        self.assertEqual((self.kopf(ordner), self.git(ordner, "ls-files"), self.git(ordner, "status", "--porcelain")), (alt, dateien, ""))
        self.assertFalse((self.home / "werkstatt" / story / PRODUKT / "x").is_file())

    def test_sperrliste_geht_zurueck(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.main_weiter({".github/workflows/ci.yml": "on: push\n"})
        self.assertIn("`.github/workflows/ci.yml`", self.zurueck(story, "sperrliste"))

    def test_gitmodules_auf_einer_seite_geht_zurueck(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.main_weiter({".gitmodules": "[submodule \"x\"]\n\tpath = x\n\turl = ./x\n"})
        self.zurueck(story, "git_steuerdatei")

    def test_gitattributes_im_hauptzweig_geht_zurueck(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.main_weiter({".gitattributes": "*.txt merge=union\n"})
        self.zurueck(story, "git_steuerdatei")

    def test_untermodul_ohne_gitmodules_geht_zurueck(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{self.kopf(self.repo)},sub")
        self.git(self.repo, *GIT_ICH, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "gitlink")
        self.assertIn("`sub`", self.zurueck(story, "untermodul"))

    def test_ohne_gemeinsame_basis(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        baum = self.git(self.repo, "rev-parse", "HEAD^{tree}")
        fremd = self.git(self.repo, *GIT_ICH, "commit-tree", baum, "-m", "ohne Basis")
        pruefung = integration.einarbeitbar(prueflauf.koepfe(story)[0], fremd)
        self.assertEqual((pruefung["ok"], pruefung["grund"]), (False, "keine_merge_basis"))
        self.assertEqual(self.kopf(ordner), self.git(ordner, "rev-parse", f"refs/heads/story/{story}"))

    def test_ordner_gegen_datei_in_anderer_schreibung(self):
        """Blinde Prüfung zu Block 6, M2: eine Datei `y.txt` im Ordner `X` gegen eine Datei `x`. merge-tree sieht verschiedene Namen; ein Checkout auf macOS legte sie übereinander."""
        story = self.story_bereit()
        self.berichten(story, {"X/y.txt": "y\n"})
        self.main_weiter({"x": "Datei\n"})
        self.zurueck(story, "dateien_ueberlappen")

    def test_ignorierte_datei_die_der_hauptzweig_versioniert(self):
        """Blinde Prüfung zu Block 6, M3: `read-tree -u` überschriebe eine ignorierte Datei, und das Zurücknehmen löschte sie."""
        self.main_weiter({".gitignore": "*.local\n"})
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        (ordner / "notizen.local").write_text("eigene Notiz\n", encoding="utf-8")
        self.assertEqual(self.git(ordner, "status", "--porcelain"), "")
        (self.repo / "notizen.local").write_text("vom Hauptzweig\n", encoding="utf-8")
        self.git(self.repo, "add", "-f", "notizen.local")
        self.git(self.repo, *GIT_ICH, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "versioniert")
        self.assertIn("`notizen.local`", self.zurueck(story, "ignorierte_datei"))
        self.assertEqual((ordner / "notizen.local").read_text(encoding="utf-8"), "eigene Notiz\n")

    def test_gitattributes_in_der_story_geht_zurueck(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n", "unter/.gitattributes": "*.txt text\n"})
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.zurueck(story, "git_steuerdatei")

    def test_unversionierte_datei_im_arbeitsbaum_geht_zurueck(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"}, offen={"notiz.txt": "liegen gelassen\n"})
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.zurueck(story, "arbeitsbaum_nicht_sauber")
        self.assertTrue((ordner / "notiz.txt").exists())

    def test_offener_vorgang_im_arbeitsbaum(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.main_weiter({"weiter.txt": "weiter\n"})
        baum = prueflauf.koepfe(story)[0]
        gitdir = prueflauf.arbeitsbaum_gitdir(ordner, PRODUKT)
        (gitdir / "CHERRY_PICK_HEAD").write_text(self.kopf(ordner) + "\n", encoding="utf-8")
        self.assertEqual(integration.einarbeitbar(baum)["grund"], "vorgang_offen")
        (gitdir / "CHERRY_PICK_HEAD").unlink()
        pruefung = integration.einarbeitbar(baum)
        self.assertEqual((pruefung["ok"], pruefung["grund"], pruefung["main"]), (True, "", self.kopf(self.repo)))

    def test_deckel_zehn_je_runde(self):
        self.assertEqual(integration.EINARBEITEN_MAX, 10)  # S-1028: von 5 auf 10
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        for nummer in range(integration.EINARBEITEN_MAX):
            self.main_weiter({f"w{nummer}.txt": "w\n"})
            self.assertEqual(self.ok(self.schritt(story))["anzahl"], nummer + 1)
        self.assertEqual(self.eintrag(story)["runde"], 1)
        alt = self.kopf(ordner)
        zeilen = self.zeilen(story)
        self.assertEqual((len({z["id"] for z in zeilen}), len(zeilen)), (10, 10))
        self.main_weiter({"zuviel.txt": "w\n"})
        self.assertIn("schon 10-mal eingearbeitet", self.zurueck(story, "deckel"))
        self.assertEqual(self.kopf(ordner), alt)

    def test_identitaet_eines_menschen_oder_ungueltig_geht_zurueck(self):
        self.assertEqual(integration.firmen_identitaet(), FIRMA, "Vorgabe ohne Eintrag in konfiguration.json")
        for wert, ursache in (({"name": "coaseAI Firma", "email": "gruender@example.invalid"}, "identitaet_des_menschen"),
                              ({"name": "Gruender Beispiel", "email": "firma@noreply.coaseai.invalid"}, "identitaet_des_menschen"),
                              ({"name": "", "email": "x@y.invalid"}, "form"), ("kaputt", "form"), ({"name": "a\nb", "email": "x@y.invalid"}, "form"),
                              ({"name": "Firma", "email": "kein-at.invalid"}, "form")):
            kern.konfiguration_setzen(git_identitaet=wert, git_email="gruender@example.invalid", git_name="Gruender Beispiel")
            with self.assertRaises(kern.Verweigert) as fall:
                integration.firmen_identitaet()
            self.assertEqual((fall.exception.grund, fall.exception.daten["ursache"]), ("git_identitaet_ungueltig", ursache), wert)
        kern.konfiguration_setzen(git_identitaet={"name": "Firma Zwei", "email": "zwei@noreply.coaseai.invalid"})
        self.assertEqual(integration.firmen_identitaet(), ("Firma Zwei", "zwei@noreply.coaseai.invalid"))
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.main_weiter({"weiter.txt": "weiter\n"})
        kern.konfiguration_setzen(git_identitaet={"name": "coaseAI Firma", "email": "Gruender@Example.invalid"}, git_email="gruender@example.invalid")
        self.assertIn("Identität der Firma", self.zurueck(story, "git_identitaet_ungueltig"))

    def test_claude_als_verweis_im_hauptzweig_geht_zurueck(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        (self.repo / "tools" / "agent").mkdir(parents=True)
        (self.repo / "tools" / "agent" / "settings.json").write_text("{}\n", encoding="utf-8")
        (self.repo / ".claude").symlink_to("tools/agent")
        self.main_weiter({})
        self.assertIn("`.claude`", self.zurueck(story, "sperrliste"))


LOG, KATALOG = "plattformen/CHANGELOG.md", "plattformen/TESTKATALOG.md"
LOG_BASIS = "# Changelog\n- alt\n"
KATALOG_BASIS = "# Katalog\n\n| T |\n|---|\n| alt |\n"


class UnionOhneGit(FirmaTest):
    """S-779: die Rechnung für die Union-Dateien auf Bytes, ohne git."""

    def test_liste_ist_fest(self):
        self.assertEqual(integration.UNION_DATEIEN, (LOG, KATALOG))

    def test_beide_haengen_nur_am_ende_an(self):
        basis = b"# C\n- alt\n"
        eins = integration.union_anhaengen(basis, basis + b"- story\n", basis + b"- main\n")
        self.assertEqual(eins, basis + b"- main\n- story\n")
        haupt = basis + b"- main\n"
        self.assertEqual(integration.union_anhaengen(haupt, eins, haupt + b"- zwei\n"), haupt + b"- zwei\n- story\n", "auch beim zweiten Mal")
        self.assertEqual(integration.union_anhaengen(basis, basis + b"- gleich\n", basis + b"- gleich\n"), basis + b"- gleich\n", "gleiche Blöcke einmal")
        self.assertEqual(integration.union_anhaengen(basis, basis + b"- a\r\n", basis), basis + b"- a\r\n", "Bytes bleiben, wie sie sind")

    def test_alles_andere_ist_kein_anhaengen(self):
        basis = b"# C\n- eins\n- zwei\n"
        dazu = basis + b"- main\n"
        for name, story in (("oben_eingefuegt", b"# C\n- neu\n- eins\n- zwei\n"), ("mitte", b"# C\n- eins\n- neu\n- zwei\n"),
                            ("geaendert", b"# C\n- EINS\n- zwei\n"), ("geloescht", b"# C\n- zwei\n- neu\n"), ("verschoben", b"# C\n- zwei\n- eins\n"),
                            ("ohne_zeilenende", basis + b"- ohne"), ("nullbyte", basis + b"\0\n"), ("leer", b"")):
            with self.subTest(name):
                self.assertIsNone(integration.union_anhaengen(basis, story, dazu))
                self.assertIsNone(integration.union_anhaengen(basis, dazu, story))

    def test_yaml_steht_auf_der_sperrliste(self):
        for pfad in ("model/platforms.yaml", "Model/Platforms.yaml"):
            self.assertIsNotNone(integration._gesperrt(pfad), pfad)
        self.assertIsNone(integration._gesperrt("model/testkarte.yaml"), "S-1028 (Eintrag 121): die Testkarte rechnet der Takt selbst")


class Union(EinarbeitenTest):
    """S-779 (Eintrag 094): Überschneiden sich beide Seiten nur in UNION_DATEIEN und hängen dort nur Zeilen an, arbeitet der Takt ein; sonst Rückgabe."""

    def vorbereitet(self, story_dateien, main_dateien, basis=None):
        self.main_weiter(basis or {LOG: LOG_BASIS, KATALOG: KATALOG_BASIS})
        story = self.story_bereit()
        ordner = self.berichten(story, story_dateien)
        main = self.main_weiter(main_dateien)
        return story, ordner, self.kopf(ordner), main

    def beide(self, story_dateien=None, main_dateien=None):
        return self.vorbereitet({LOG: LOG_BASIS + "- story\n", KATALOG: KATALOG_BASIS + "| story |\n", **(story_dateien or {})},
                                {LOG: LOG_BASIS + "- main\n", KATALOG: KATALOG_BASIS + "| main |\n", **(main_dateien or {})})

    def lesen(self, ordner, pfad):
        return (ordner / pfad).read_text(encoding="utf-8")

    def zurueck_ohne_aenderung(self, story, ordner, alt, grund):
        self.assertEqual(self.ok(self.schritt(story))["grund"], grund)
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain"), self.zeilen(story)), (alt, "", []))

    def test_beide_haengen_an_der_takt_arbeitet_ein(self):
        story, ordner, alt, main = self.beide()
        runde = self.eintrag(story)["runde"]
        self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        self.assertEqual(self.lesen(ordner, LOG), LOG_BASIS + "- main\n- story\n")
        self.assertEqual(self.lesen(ordner, KATALOG), KATALOG_BASIS + "| main |\n| story |\n")
        self.assertEqual(self.git(ordner, "log", "-1", "--format=%P"), f"{alt} {main}")
        self.assertEqual((self.git(ordner, "status", "--porcelain"), self.eintrag(story)["runde"]), ("", runde))
        self.assertIn("Eintrag 094", self.git(ordner, "log", "-1", "--format=%s"))
        self.bis_aussen(story)
        kopf = self.kopf(ordner)
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.assertEqual(self.kopf(self.repo), kopf)

    def test_oben_ergaenzt_geht_zurueck(self):
        """S-779 k1(b), S-1336: Ergänzen beide oben unter der Überschrift und fehlt der Nachweis für den Hauptzweig, gibt der Takt zurück."""
        story, ordner, alt, _ = self.vorbereitet({LOG: "# Changelog\n- story\n- alt\n"}, {LOG: "# Changelog\n- main\n- alt\n"})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen")

    def test_geaenderte_zeile_geht_zurueck(self):
        story, ordner, alt, _ = self.vorbereitet({LOG: "# Changelog\n- anders\n"}, {LOG: "# Changelog\n- main\n- alt\n"})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen")

    def test_geloeschte_zeile_im_hauptzweig_geht_zurueck(self):
        story, ordner, alt, _ = self.vorbereitet({LOG: LOG_BASIS + "- story\n"}, {LOG: "# Changelog\n"})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen")

    def test_andere_gemeinsame_datei_geht_zurueck(self):
        story, ordner, alt, _ = self.beide({"a.txt": "A\n"}, {"a.txt": "anders\n"})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen")

    def test_datei_ausserhalb_der_liste_geht_zurueck(self):
        pfad = "plattformen/SCHNITTSTELLEN.md"
        story, ordner, alt, _ = self.vorbereitet({pfad: "# S\n- story\n"}, {pfad: "# S\n- main\n"}, basis={pfad: "# S\n"})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen")

    def test_auf_beiden_seiten_neu_geht_zurueck(self):
        story, ordner, alt, _ = self.vorbereitet({LOG: "- story\n"}, {LOG: "- main\n"}, basis={"x.txt": "x\n"})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen")

    def test_yaml_ueberschneidung_geht_zurueck(self):
        for pfad in ("model/platforms.yaml", "model/abschnitte/messimage.yaml", "model/abschnitte/messrechner.yaml",
                     "model/abschnitte/macos_tests.yaml"):  # S-780
            with self.subTest(pfad):
                story, ordner, alt, _ = self.vorbereitet({pfad: "a: 1\nb: 2\n"}, {pfad: "a: 1\nc: 3\n"}, basis={pfad: "a: 1\n"})
                self.zurueck_ohne_aenderung(story, ordner, alt, "sperrliste")
                with kern.transaktion() as db:  # S-1397: die kurze Reservierung der zurückgegebenen Story hielte den nächsten Fall auf
                    db.execute("DELETE FROM merge_reservierungen")

    def test_eingeschmuggelte_zeile_ist_merge_baum_falsch(self):
        """Die Nachprüfung rechnet die Union selbst: Trägt der Baum eine Zeile, die aus keiner Seite folgt, gibt es keinen Checkout."""
        story, ordner, alt, _ = self.beide()
        echt = integration.einarbeitbar

        def geschmuggelt(baum, haupt=None):
            ergebnis = echt(baum, haupt)
            blob = integration._blob_schreiben(ordner, b"# Changelog\n- alt\n- main\n- story\n- fremd\n")
            return {**ergebnis, "baum": integration._baum_mit(ordner, ergebnis["baum"], {LOG: ("100644", blob)})}
        with mock.patch.object(integration, "einarbeitbar", side_effect=geschmuggelt):
            self.zurueck_ohne_aenderung(story, ordner, alt, "merge_baum_falsch")

    def test_attr_tree_auf_union_ein_code_konflikt_wird_abgewiesen(self):
        """`attr.tree` im Produkt zeigt auf einen Baum mit `* merge=union`. Gegenprobe: git ohne die Härtung führte den Code-Konflikt still zusammen. Die
        Plattform verweigert den Schlüssel, und ohne die Weigerung überschreibt ihn die Umgebung: merge-tree meldet den Konflikt."""
        story, ordner, alt, main = self.vorbereitet({"code.py": "x = 'story'\n"}, {"code.py": "x = 'main'\n"}, basis={"code.py": "x = 0\n"})
        blob = integration._blob_schreiben(ordner, b"* merge=union\n")
        attribute = integration._git(ordner, "mktree", input=f"100644 blob {blob}\t.gitattributes\n")
        self.assertEqual(attribute.returncode, 0, attribute.stderr)
        self.git(self.repo, "config", "attr.tree", attribute.stdout.strip())
        self.git(self.repo, "merge-tree", "--write-tree", alt, main)  # Gegenprobe: Ende 0, also wirkt attr.tree
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertNotIn(story, [a["gegenstand"] for a in arbeit])
        self.assertEqual([u["schluessel"] for u in uebersprungen if u["gegenstand"] == story], [["attr.tree"]])
        with mock.patch.object(prueflauf, "git_konfiguration_unsicher", return_value=None):
            self.assertEqual(integration._git(ordner, "merge-tree", "--write-tree", alt, main).returncode, 1)
            self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen")

    def test_nach_dem_einarbeiten_bleibt_die_nachmessung_pflicht(self):
        story, ordner, _, _ = self.beide_geprueft()
        self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        with kern.lesen() as db:
            laeufe = [tuple(z) for z in db.execute("SELECT pruefung, commit_hash, zustand FROM messlaeufe WHERE story = ?", (story,))]
        self.assertEqual(laeufe, [("unittest", self.kopf(ordner), "angefordert")])
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "messlauf_offen")

    def beide_geprueft(self):
        self.main_weiter({LOG: LOG_BASIS})
        story = self.story_bereit()
        ordner = self.berichten(story, {LOG: LOG_BASIS + "- story\n"})
        self.bis_aussen(story)
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"]["produkt_pruefungen"] = [*(m["platforms"].get("produkt_pruefungen") or []),
                                                {"produkt": PRODUKT, "pruefungen": [], "vor_zustimmung": ["unittest"], "quelle": "Test"}]
        schreibe_json(kern.modell_pfad(), m)
        main = self.main_weiter({LOG: LOG_BASIS + "- main\n"})
        return story, ordner, self.kopf(ordner), main

    def test_automatische_rueckgabe_zaehlt_nicht_als_runde_eine_manuelle_schon(self):
        story, _, _, _ = self.vorbereitet({LOG: "# Changelog\n- anders\n"}, {LOG: "# Changelog\n- main\n- alt\n"})

        def gezaehlt():
            e = self.eintrag(story)
            return e["runde"] - e["auto_rueckgaben"] - e["warte_rueckgaben"]
        vorher = gezaehlt()
        self.ok(self.schritt(story))
        with kern.lesen() as db:
            zeilen = [tuple(z) for z in db.execute("SELECT art, von, automatisch FROM rueckgaben WHERE eintrag = ?", (story,))]
        self.assertEqual((zeilen, gezaehlt()), ([("hauptzweig", "takt", 1)], vorher))
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))
            # S-1276 (BF-546): main fehlt noch im Story-Zweig, also zählt auch die manuelle Rückgabe der Art hauptzweig vor dem Bericht nicht.
            antwort = self.ok(backlog.zurueckgeben(story, "main ist weiter", art="hauptzweig", ursache="infrastruktur"))
            self.assertEqual((antwort["gezaehlt"], gezaehlt()), (False, vorher))
            self.ok(backlog.ziehen(story))
            antwort = self.ok(backlog.zurueckgeben(story, "anderer Grund", art="sonstiges", ursache="bau"))
        self.assertEqual((antwort["gezaehlt"], gezaehlt()), (True, vorher + 1))


# --- S-1028 (Eintrag 121, lockert 094): Manifest und Testkarte selbst rechnen ---------------------------------------------------------------------------
MANIFEST, KARTE = "paket/manifest.txt", "model/testkarte.yaml"
MANIFEST_BASIS = "# Liste\nplattformen/a.py\nplattformen/tests/test_a.py\ndocs/x.md\n"
KARTE_BASIS = ("# Kopf\nbereiche:\n  - id: a\n    module: [plattformen/a.py]\n    tests:\n      - plattformen/tests/test_a.py\n"
               "  - id: b\n    module: [plattformen/b.py]\n    tests:\n      - plattformen/tests/test_b.py\n      # Kommentar\n"
               "querschnitt:\n  tests: []\n")


def karte(a=(), b=(), bereich_b=True, kopf="# Kopf\n"):
    """Die Testkarte der Tests mit zusätzlichen Testzeilen je Bereich."""
    zeilen = lambda namen: "".join(f"      - plattformen/tests/test_{n}.py\n" for n in namen)  # noqa: E731
    text = kopf + "bereiche:\n  - id: a\n    module: [plattformen/a.py]\n    tests:\n      - plattformen/tests/test_a.py\n" + zeilen(a)
    if bereich_b:
        text += "  - id: b\n    module: [plattformen/b.py]\n    tests:\n      - plattformen/tests/test_b.py\n" + zeilen(b) + "      # Kommentar\n"
    return text + "querschnitt:\n  tests: []\n"


class SammeldateienOhneGit(FirmaTest):
    """Die Rechnung auf Bytes: strenger Zeilenleser, kein git."""

    def rechnen(self, story, haupt, basis=KARTE_BASIS):
        return integration._testkarte_rechnen(basis.encode(), story.encode(), haupt.encode())

    def test_liste_und_sperrliste(self):
        self.assertEqual((integration.ZEILEN_DATEIEN, integration.UNION_DATEIEN), ((MANIFEST, KARTE), (LOG, KATALOG)))
        self.assertIsNone(integration._gesperrt(KARTE))
        self.assertIsNotNone(integration._gesperrt("model/platforms.yaml"))

    def test_testkarte_story_und_main_je_bereich_am_ende(self):
        ergebnis = self.rechnen(karte(a=["s"]), karte(a=["m"], b=["n"]))
        self.assertEqual(ergebnis.decode(), karte(a=["m", "s"], b=["n"]))

    def test_testkarte_nur_story_gleich_der_story(self):
        self.assertEqual(self.rechnen(karte(a=["s"], b=["t"]), karte()).decode(), karte(a=["s"], b=["t"]))

    def test_testkarte_dieselbe_zeile_im_hauptzweig_steht_einmal(self):
        self.assertEqual(self.rechnen(karte(a=["s"]), karte(a=["s", "m"])).decode(), karte(a=["s", "m"]))

    def test_testkarte_testdatei_in_zwei_bereichen(self):
        self.assertEqual(self.rechnen(karte(a=["x"], b=["x"]), karte(a=["m"])).decode(), karte(a=["m", "x"], b=["x"]))

    def test_testkarte_alles_andere_ist_nein(self):
        grundlage = karte()
        for name, story in (("geaendert", grundlage.replace("test_a.py", "test_aa.py")), ("geloescht", grundlage.replace("      - plattformen/tests/test_b.py\n", "")),
                            ("kopf", karte(a=["s"], kopf="# anderer Kopf\n")), ("rest", karte(a=["s"]).replace("tests: []", "tests: [x]")),
                            ("modul", karte(a=["s"]).replace("[plattformen/a.py]", "[plattformen/c.py]")), ("anderer_pfad", karte().replace(
                                "test_a.py\n", "test_a.py\n      - plattformen/x.py\n")), ("befehl", karte().replace("test_a.py\n", "test_a.py\n      - plattformen/tests/test_a.py::K::t\n")),
                            ("neuer_bereich", karte(a=["s"]) + "  - id: c\n"), ("bereich_weg", karte(a=["s"], bereich_b=False)),
                            ("nullbyte", karte(a=["s"]).replace("test_s.py", "test_s\0.py")), ("ohne_zeilenende", karte(a=["s"]).rstrip("\n")),
                            ("doppelt", karte(a=["a"])), ("leer", ""), ("umbenannt", karte(a=["s"]).replace("id: a", "id: z"))):
            with self.subTest(name):
                self.assertIsNone(self.rechnen(story, grundlage))

    def test_testkarte_bereich_fehlt_auf_main(self):
        self.assertIsNone(self.rechnen(karte(b=["s"]), karte(bereich_b=False)), "die Story ergänzt Bereich b, den es auf main nicht mehr gibt")
        self.assertEqual(self.rechnen(karte(a=["s"]), karte(bereich_b=False)).decode(), karte(a=["s"], bereich_b=False))

    def test_testkarte_ohne_schlusszeilenende_auf_allen_seiten(self):
        """AS-545: Die echte Testkarte endet ohne Zeilenende; fehlt es auf allen drei Seiten, wird gerechnet und die Endung bleibt."""
        ohne = lambda text: text.rstrip("\n")
        ergebnis = self.rechnen(ohne(karte(a=["s"])), ohne(karte(a=["m"])), ohne(KARTE_BASIS))
        self.assertEqual(ergebnis.decode(), ohne(karte(a=["m", "s"])))
        self.assertIsNone(self.rechnen(ohne(karte(a=["s"])), karte(a=["m"]), ohne(KARTE_BASIS)), "nur auf zwei Seiten")

    def test_testkarte_kommentar_spalte_null_nach_letztem_bereich(self):
        """AS-546: Kommentare in Spalte 0 nach dem letzten Bereich beginnen den Rest; sie stehen auf allen Seiten und bleiben erhalten."""
        rest = "\n# Fester Querschnittssatz\n# S-685 Hinweis\nspaeter: 1\n"
        mit = lambda text: text.rstrip("\n") + "\n" + rest
        ergebnis = self.rechnen(mit(karte(a=["s"])), mit(karte(a=["m"])), mit(KARTE_BASIS))
        self.assertEqual(ergebnis.decode(), mit(karte(a=["m", "s"])))

    def test_testkarte_main_kaputt_ist_nein(self):
        self.assertIsNone(self.rechnen(karte(a=["s"]), karte(a=["m"]).rstrip("\n")))
        self.assertIsNone(self.rechnen(karte(a=["s"]), karte(a=["m"]) + "\0"))
        self.assertIsNone(self.rechnen(karte(a=["s"]), karte().replace("id: b", "id: a")))

    def test_manifest_nur_plattformzeilen_je_einmal(self):
        basis = MANIFEST_BASIS.encode()
        ergebnis = integration._manifest_rechnen(basis, basis + b"plattformen/s.py\nplattformen/tests/test_s.py\n", basis + b"plattformen/m.py\n")
        self.assertEqual(ergebnis, basis + b"plattformen/m.py\nplattformen/s.py\nplattformen/tests/test_s.py\n")
        gleich = integration._manifest_rechnen(basis, basis + b"plattformen/s.py\n", basis + b"plattformen/s.py\nplattformen/m.py\n")
        self.assertEqual(gleich, basis + b"plattformen/s.py\nplattformen/m.py\n")
        mitte = MANIFEST_BASIS.replace("docs/x.md\n", "plattformen/s.py\ndocs/x.md\n").encode()
        self.assertEqual(integration._manifest_rechnen(basis, mitte, basis), basis + b"plattformen/s.py\n", "auch mitten in der Liste; das Ergebnis hängt an")

    def test_manifest_alles_andere_ist_nein(self):
        basis = MANIFEST_BASIS.encode()
        haupt = basis + b"plattformen/m.py\n"
        for name, story in (("andere_zeile", basis + b"docs/neu.md\n"), ("unterordner", basis + b"plattformen/u/x.py\n"), ("geaendert", basis.replace(b"docs/x.md", b"docs/y.md")),
                            ("geloescht", basis.replace(b"docs/x.md\n", b"") + b"plattformen/s.py\n"), ("doppelt", basis + b"plattformen/s.py\nplattformen/s.py\n"),
                            ("vorhanden", basis + b"plattformen/a.py\n"), ("ohne_zeilenende", basis + b"plattformen/s.py"), ("nullbyte", basis + b"plattformen/s.py\0\n"),
                            ("kommentar", basis + b"# neu\n"), ("verschoben", b"# Liste\nplattformen/tests/test_a.py\nplattformen/a.py\ndocs/x.md\n")):
            with self.subTest(name):
                self.assertIsNone(integration._manifest_rechnen(basis, story, haupt))
        self.assertIsNone(integration._manifest_rechnen(basis, basis + b"plattformen/s.py\n", basis.replace(b"docs/x.md\n", b"")), "main löscht eine Zeile")

    def test_nur_die_beiden_dateien_und_die_union_liste(self):
        self.assertIsNone(integration._union(".", "a" * 40, "b" * 40, "c" * 40, ["model/platforms.yaml"]))


class Sammeldateien(EinarbeitenTest):
    """S-1028: Überschneiden sich beide Seiten in Manifest oder Testkarte, rechnet der Takt sie selbst, wenn der Hauptzweig über `zustimmen` kam."""

    def zugestimmt(self, schritte, nur_nachweis=(), mit_zustimmung=False, art="integration.vorspulen"):
        """Stellt die Bewegungen des Hauptzweigs (alt, neu) als Nachweis nach (S-1041: eine Zustimmung nur mit `mit_zustimmung`); gibt den Patch für
        `kern.nachweise_lesen` zurück."""
        echt = kern.nachweise_lesen
        feld = "hauptzweig" if art == "backlog.abnehmen" else "produkte"
        eintraege = [{"art": art, "ergebnis": "DECIDED", "daten": {feld: [{"produkt": PRODUKT, "zweig": "main", "alt": alt, "neu": neu}]}}
                     for alt, neu in [*schritte, *nur_nachweis]]
        with kern.transaktion() as db:
            for nummer, (_, neu) in enumerate(schritte if mit_zustimmung else []):
                db.execute("INSERT INTO zustimmungen (id, produkt, version, commit_hash, org_version, basis_commit, basis_version, story, pfade, regeln, ergebnis, "
                           "begruendung, agent, run, ts) VALUES (?, ?, ?, ?, '0.0.1', ?, '0.0.0', 'S-0', '[]', '[]', 'zugestimmt', 'Probe', 'a', '', '2026-12-19T00:00:00')",
                           (f"ZU-{nummer}-{neu[:6]}", PRODUKT, f"v{nummer}", neu, "0" * 40))
        return mock.patch.object(kern, "nachweise_lesen", lambda: echt() + eintraege)

    def lauf(self, basis, story_dateien, main_dateien, zustimmen=True):
        """Basis auf main, Story darauf, dann ein Commit auf main; (story, ordner, alt, main, patch)."""
        self.main_weiter(basis)
        story = self.story_bereit()
        ordner = self.berichten(story, story_dateien)
        vorher = self.kopf(self.repo)
        main = self.main_weiter(main_dateien)
        patch = self.zugestimmt([(vorher, main)] if zustimmen else [])
        return story, ordner, self.kopf(ordner), main, patch

    def lesen(self, ordner, pfad):
        return (ordner / pfad).read_text(encoding="utf-8")

    def zurueck_ohne_aenderung(self, story, ordner, alt, grund, patch):
        with patch:
            self.assertEqual(self.ok(self.schritt(story))["grund"], grund)
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain"), self.zeilen(story)), (alt, "", []))

    def test_nur_main_aendert_die_testkarte_der_takt_arbeitet_ein(self):
        story, ordner, alt, main, _ = self.lauf({KARTE: KARTE_BASIS}, {"a.txt": "A\n"}, {KARTE: karte(a=["m"])}, zustimmen=False)
        self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        self.assertEqual((self.lesen(ordner, KARTE), self.git(ordner, "log", "-1", "--format=%P")), (karte(a=["m"]), f"{alt} {main}"))

    def test_beide_seiten_nur_testzeilen_selbst_gerechnet(self):
        story, ordner, alt, main, patch = self.lauf({KARTE: KARTE_BASIS}, {KARTE: karte(a=["s"])}, {KARTE: karte(a=["m"], b=["n"])})
        with patch:
            daten = self.ok(self.schritt(story))
        self.assertEqual(daten["status"], "eingearbeitet")
        self.assertEqual(self.lesen(ordner, KARTE), karte(a=["m", "s"], b=["n"]))
        self.assertEqual((self.git(ordner, "log", "-1", "--format=%P"), self.git(ordner, "status", "--porcelain")), (f"{alt} {main}", ""))

    def test_testdatei_in_zwei_bereichen_bleibt_gruen(self):
        story, ordner, _, _, patch = self.lauf({KARTE: KARTE_BASIS}, {KARTE: karte(a=["x"], b=["x"])}, {KARTE: karte(a=["m"])})
        with patch:
            self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        self.assertEqual(self.lesen(ordner, KARTE), karte(a=["m", "x"], b=["x"]))

    def test_geaenderte_testzeile_geht_zurueck(self):
        story, ordner, alt, _, patch = self.lauf({KARTE: KARTE_BASIS}, {KARTE: KARTE_BASIS.replace("test_a.py", "test_aa.py")}, {KARTE: karte(a=["m"])})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen", patch)

    def test_bereich_fehlt_auf_main_geht_zurueck(self):
        story, ordner, alt, _, patch = self.lauf({KARTE: KARTE_BASIS}, {KARTE: karte(b=["s"])}, {KARTE: karte(bereich_b=False, a=["m"])})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen", patch)

    def test_nullbyte_in_der_story_geht_zurueck(self):
        story, ordner, alt, _, patch = self.lauf({KARTE: KARTE_BASIS}, {KARTE: karte(a=["s"]).replace("test_s.py", "test_s\0.py")}, {KARTE: karte(a=["m"])})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen", patch)

    def test_ohne_zeilenende_geht_zurueck(self):
        story, ordner, alt, _, patch = self.lauf({KARTE: KARTE_BASIS}, {KARTE: karte(a=["s"]).rstrip("\n")}, {KARTE: karte(a=["m"])})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen", patch)

    def test_gestrichene_zeile_geht_zurueck(self):
        story, ordner, alt, _, patch = self.lauf({KARTE: KARTE_BASIS}, {KARTE: KARTE_BASIS.replace("      - plattformen/tests/test_b.py\n", "")}, {KARTE: karte(a=["m"])})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen", patch)

    def test_testkarte_und_platforms_yaml_auf_main_ist_sperrliste(self):
        story, ordner, alt, _, patch = self.lauf({KARTE: KARTE_BASIS, "model/platforms.yaml": "a: 1\n"}, {KARTE: karte(a=["s"])},
                                                 {KARTE: karte(a=["m"]), "model/platforms.yaml": "a: 2\n"})
        self.zurueck_ohne_aenderung(story, ordner, alt, "sperrliste", patch)

    def test_manifest_nur_plattformzeilen_wird_gerechnet(self):
        story, ordner, alt, main, patch = self.lauf({MANIFEST: MANIFEST_BASIS}, {MANIFEST: MANIFEST_BASIS + "plattformen/s.py\n"},
                                                    {MANIFEST: MANIFEST_BASIS + "plattformen/m.py\n"})
        with patch:
            self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        self.assertEqual(self.lesen(ordner, MANIFEST), MANIFEST_BASIS + "plattformen/m.py\nplattformen/s.py\n")
        self.assertEqual(self.git(ordner, "log", "-1", "--format=%P"), f"{alt} {main}")

    def test_manifest_andere_zeile_geht_zurueck(self):
        story, ordner, alt, _, patch = self.lauf({MANIFEST: MANIFEST_BASIS}, {MANIFEST: MANIFEST_BASIS + "docs/neu.md\n"}, {MANIFEST: MANIFEST_BASIS + "plattformen/m.py\n"})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen", patch)

    def test_main_commit_ohne_nachweis_geht_zurueck(self):
        story, ordner, alt, _, patch = self.lauf({KARTE: KARTE_BASIS, MANIFEST: MANIFEST_BASIS}, {KARTE: karte(a=["s"]), MANIFEST: MANIFEST_BASIS + "plattformen/s.py\n"},
                                                 {KARTE: karte(a=["m"]), MANIFEST: MANIFEST_BASIS + "plattformen/m.py\n"}, zustimmen=False)
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen", patch)

    def test_ein_commit_am_nachweis_vorbei_geht_zurueck(self):
        story, ordner, alt, main, _ = self.lauf({KARTE: KARTE_BASIS}, {KARTE: karte(a=["s"])}, {KARTE: karte(a=["m"])}, zustimmen=False)
        basis = self.git(ordner, "merge-base", alt, main)
        self.main_weiter({"direkt.txt": "d\n"})  # kein Nachweis
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen", self.zugestimmt([(basis, main)]))

    def test_luecke_in_der_folge_der_nachweise_geht_zurueck(self):
        story, ordner, alt, main, _ = self.lauf({KARTE: KARTE_BASIS}, {KARTE: karte(a=["s"])}, {KARTE: karte(a=["m"])}, zustimmen=False)
        basis = self.git(ordner, "merge-base", alt, main)
        zweiter = self.main_weiter({"zwei.txt": "z\n"})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen", self.zugestimmt([(basis, main), (basis, zweiter)]))

    def test_letzter_commit_ohne_nachweis_geht_zurueck(self):
        story, ordner, alt, main, _ = self.lauf({KARTE: KARTE_BASIS}, {KARTE: karte(a=["s"])}, {KARTE: karte(a=["m"])}, zustimmen=False)
        basis = self.git(ordner, "merge-base", alt, main)
        zweiter = self.main_weiter({"zwei.txt": "z\n"})
        patch = self.zugestimmt([(basis, main)])  # Nachweis nur für den ersten, nicht für `zweiter`
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen", patch)

    def test_zwei_story_abnahmen_mit_nachweis_ohne_zustimmung_takt_arbeitet_ein(self):
        """S-1041: zwei Abnahmen (backlog.abnehmen) ohne Zeile in zustimmungen; beide Seiten fügen nur Testkarten- und Manifestzeilen an."""
        self.main_weiter({KARTE: KARTE_BASIS, MANIFEST: MANIFEST_BASIS})
        story = self.story_bereit()
        ordner = self.berichten(story, {KARTE: karte(a=["s"]), MANIFEST: MANIFEST_BASIS + "plattformen/s.py\n"})
        basis = self.kopf(self.repo)
        eins = self.main_weiter({KARTE: karte(a=["m"]), MANIFEST: MANIFEST_BASIS + "plattformen/m.py\n"})
        zwei = self.main_weiter({KARTE: karte(a=["m", "n"]), MANIFEST: MANIFEST_BASIS + "plattformen/m.py\nplattformen/n.py\n"})
        with self.zugestimmt([(basis, eins), (eins, zwei)], art="backlog.abnehmen"):
            self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        self.assertEqual(self.lesen(ordner, KARTE), karte(a=["m", "n", "s"]))
        self.assertEqual(self.lesen(ordner, MANIFEST), MANIFEST_BASIS + "plattformen/m.py\nplattformen/n.py\nplattformen/s.py\n")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM zustimmungen WHERE produkt = ?", (PRODUKT,)).fetchone()[0], 0)

    def test_zwei_commits_beide_mit_nachweis_wird_gerechnet(self):
        self.main_weiter({KARTE: KARTE_BASIS})
        story = self.story_bereit()
        ordner = self.berichten(story, {KARTE: karte(a=["s"])})
        basis = self.kopf(self.repo)
        eins = self.main_weiter({KARTE: karte(a=["m"])})
        zwei = self.main_weiter({"w.txt": "w\n"})
        with self.zugestimmt([(basis, eins), (eins, zwei)]):
            self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        self.assertEqual(self.lesen(ordner, KARTE), karte(a=["m", "s"]))

    def test_rueckgabetext_nennt_den_commit_des_hauptzweigs(self):
        story, ordner, alt, main, patch = self.lauf({"a.txt": "A\n"}, {"b.txt": "B\n", "a.txt": "A2\n"}, {"a.txt": "anders\n"})
        with patch:
            self.ok(self.schritt(story))
        text = self.letzter("prueflauf.zurueckgeben")["daten"]["grund"]
        self.assertIn(f"Hauptzweig {main[:12]}, dein Kopf enthält ihn nicht", text)
        self.assertEqual(self.kopf(ordner), alt)


# --- S-1336 (ADR 146): Changelogs mit Einfügungen an beliebiger Stelle, Entscheidungen und Widerrufe im Manifest --------------------------------------
WURZEL_LOG = "CHANGELOG.md"
WURZEL_BASIS = "# Paket\n\n## Unveröffentlicht\n- alt\n\n## v1\n- eins\n"
ADR_ZEILE, WIDERRUF_ZEILE = "decisions/2026-12-23-146-x.md\n", "operator/werkzeuge/k11-widerruf.d/S-1336.yaml\n"


def oben(name, basis=WURZEL_BASIS):
    return basis.replace("- alt\n", f"- {name}\n- alt\n")


class EinfuegenOhneGit(FirmaTest):
    def rechnen(self, story, haupt, basis=WURZEL_BASIS):
        ergebnis = integration.einfuegungen_rechnen(basis.encode(), story.encode(), haupt.encode())
        return None if ergebnis is None else ergebnis.decode()

    def test_listen_sind_fest(self):
        self.assertEqual(integration.EINFUEGE_DATEIEN, (WURZEL_LOG, LOG))
        for pfad in ("plattformen/SCHNITTSTELLEN.md", "plattformen/integration.py"):
            self.assertNotIn(pfad, integration.UNION_DATEIEN + integration.ZEILEN_DATEIEN + integration.EINFUEGE_DATEIEN)

    def test_einfuegen_an_derselben_stelle_mitten_in_der_datei(self):
        self.assertEqual(self.rechnen(oben("story"), oben("main")), WURZEL_BASIS.replace("- alt\n", "- story\n- main\n- alt\n"))
        self.assertEqual(self.rechnen(oben("gleich"), oben("gleich")), oben("gleich"), "gleiche Blöcke einmal")

    def test_einfuegen_an_verschiedenen_stellen(self):
        haupt = WURZEL_BASIS + "- zwei\n"
        self.assertEqual(self.rechnen(oben("story"), haupt), oben("story") + "- zwei\n")

    def test_release_kopf_im_hauptzweig_laesst_den_eintrag_der_story_oben(self):
        haupt = WURZEL_BASIS.replace("- alt\n", "\n## v2\n- alt\n")
        self.assertEqual(self.rechnen(oben("story"), haupt), WURZEL_BASIS.replace("- alt\n", "- story\n\n## v2\n- alt\n"))

    def test_geaendert_geloescht_verschoben_ist_nein(self):
        for name, seite in (("geaendert", WURZEL_BASIS.replace("- alt", "- ALT")), ("geloescht", oben("neu").replace("- eins\n", "")),
                            ("verschoben", WURZEL_BASIS.replace("- alt\n", "").replace("- eins\n", "- eins\n- alt\n")),
                            ("ohne_zeilenende", oben("neu").rstrip("\n")), ("nullbyte", oben("neu\0")), ("leer", "")):
            with self.subTest(name):
                self.assertIsNone(self.rechnen(seite, oben("main")))
                self.assertIsNone(self.rechnen(oben("story"), seite))

    def test_manifest_entscheidung_und_widerruf(self):
        basis = MANIFEST_BASIS.encode()
        story = MANIFEST_BASIS.replace("docs/x.md\n", ADR_ZEILE + WIDERRUF_ZEILE + "docs/x.md\n").encode()
        self.assertEqual(integration._manifest_rechnen(basis, story, basis + b"plattformen/m.py\n"),
                         basis + b"plattformen/m.py\n" + (ADR_ZEILE + WIDERRUF_ZEILE).encode())

    def test_manifest_muster_sind_eng(self):
        basis = MANIFEST_BASIS.encode()
        for zeile in ("decisions/system/x.md", "decisions/a..b.md", "decisions/..x.md", "decisions/x.txt", "decisions/.md", "Decisions/x.md",
                      "operator/werkzeuge/k11-widerruf.d/O202.yaml", "operator/werkzeuge/k11-widerruf.d/u/S-1.yaml",
                      "operator/werkzeuge/k11-widerruf.d/S-1..yaml", "operator/werkzeuge/k11-widerruf.d/S-.yaml", "operator/werkzeuge/S-1.yaml"):
            with self.subTest(zeile):
                self.assertIsNone(integration._manifest_rechnen(basis, basis + zeile.encode() + b"\n", basis + b"plattformen/m.py\n"))


class EinfuegenTakt(EinarbeitenTest):
    zugestimmt, lauf, lesen, zurueck_ohne_aenderung = (Sammeldateien.zugestimmt, Sammeldateien.lauf, Sammeldateien.lesen,
                                                       Sammeldateien.zurueck_ohne_aenderung)
    BASIS = {WURZEL_LOG: WURZEL_BASIS, LOG: "- alt\n", MANIFEST: MANIFEST_BASIS}

    def seite(self, name, zeilen):
        return {WURZEL_LOG: oben(name), LOG: f"- {name}\n- alt\n", MANIFEST: MANIFEST_BASIS.replace("docs/x.md\n", zeilen + "docs/x.md\n")}

    def test_changelogs_und_manifest_mitten_in_der_datei(self):
        story, ordner, alt, main, patch = self.lauf(self.BASIS, self.seite("story", ADR_ZEILE + WIDERRUF_ZEILE),
                                                    self.seite("main", "decisions/m.md\n"))
        with patch:
            self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        self.assertEqual(self.lesen(ordner, WURZEL_LOG), WURZEL_BASIS.replace("- alt\n", "- story\n- main\n- alt\n"))
        self.assertEqual(self.lesen(ordner, LOG), "- story\n- main\n- alt\n")
        self.assertEqual(self.lesen(ordner, MANIFEST),
                         MANIFEST_BASIS.replace("docs/x.md\n", "decisions/m.md\ndocs/x.md\n") + ADR_ZEILE + WIDERRUF_ZEILE)
        self.assertEqual((self.git(ordner, "log", "-1", "--format=%P"), self.git(ordner, "status", "--porcelain")), (f"{alt} {main}", ""))

    def test_volle_schlussmessung_am_merge_commit(self):
        self.main_weiter({WURZEL_LOG: WURZEL_BASIS})
        story = self.story_bereit()
        ordner = self.berichten(story, {WURZEL_LOG: oben("story")})
        self.bis_aussen(story)
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"]["produkt_pruefungen"] = [*(m["platforms"].get("produkt_pruefungen") or []),
                                                {"produkt": PRODUKT, "pruefungen": [], "vor_zustimmung": ["unittest"], "quelle": "Test"}]
        schreibe_json(kern.modell_pfad(), m)
        vorher = self.kopf(self.repo)
        main = self.main_weiter({WURZEL_LOG: oben("main")})
        with self.zugestimmt([(vorher, main)]):
            self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        with kern.lesen() as db:
            laeufe = [tuple(z) for z in db.execute("SELECT pruefung, commit_hash, zustand FROM messlaeufe WHERE story = ?", (story,))]
        self.assertEqual(laeufe, [("unittest", self.kopf(ordner), "angefordert")])

    def zurueck(self, story_dateien, main_dateien, grund="dateien_ueberlappen", basis=None, zustimmen=True):
        story, ordner, alt, _, patch = self.lauf(basis or self.BASIS, story_dateien, main_dateien, zustimmen=zustimmen)
        self.zurueck_ohne_aenderung(story, ordner, alt, grund, patch)

    def test_unterordner_geht_zurueck(self):
        self.zurueck(self.seite("story", "decisions/system/x.md\n"), self.seite("main", "decisions/m.md\n"))

    def test_doppelter_punkt_geht_zurueck(self):
        self.zurueck(self.seite("story", "decisions/a..b.md\n"), self.seite("main", "decisions/m.md\n"))

    def test_geaenderte_zeile_geht_zurueck(self):
        self.zurueck({WURZEL_LOG: WURZEL_BASIS.replace("- alt", "- ALT")}, {WURZEL_LOG: oben("main")})

    def test_geloeschte_zeile_geht_zurueck(self):
        self.zurueck({WURZEL_LOG: oben("story")}, {WURZEL_LOG: WURZEL_BASIS.replace("- alt\n", "")})

    def test_datei_der_sperrliste_geht_zurueck(self):
        pfad = "model/platforms.yaml"
        self.zurueck({WURZEL_LOG: oben("story")}, {WURZEL_LOG: oben("main"), pfad: "a: 2\n"}, "sperrliste", basis={**self.BASIS, pfad: "a: 1\n"})

    def test_ohne_nachweis_geht_zurueck(self):
        self.zurueck({WURZEL_LOG: oben("story")}, {WURZEL_LOG: oben("main")}, zustimmen=False)

    def test_luecke_in_der_folge_der_nachweise_geht_zurueck(self):
        story, ordner, alt, main, _ = self.lauf(self.BASIS, {WURZEL_LOG: oben("story")}, {WURZEL_LOG: oben("main")}, zustimmen=False)
        basis = self.git(ordner, "merge-base", alt, main)
        zweiter = self.main_weiter({"zwei.txt": "z\n"})
        self.zurueck_ohne_aenderung(story, ordner, alt, "dateien_ueberlappen", self.zugestimmt([(basis, main), (basis, zweiter)]))

    def test_code_ist_keine_sammeldatei(self):
        """S-1396: SCHNITTSTELLEN.md rechnet der Takt seit ADR 160 (`test_sammeldateien_takt.py`); Code bleibt beim T-UT."""
        pfad = "plattformen/x.py"
        self.zurueck({pfad: "# S\n- story\n- alt\n"}, {pfad: "# S\n- main\n- alt\n"}, basis={pfad: "# S\n- alt\n"})

    def test_vor_dem_bericht_rechnet_der_takt_nur_mit_nachweis(self):
        story, ordner, alt, main, patch = self.lauf(self.BASIS, {WURZEL_LOG: oben("story")}, {WURZEL_LOG: oben("main")})
        baum = {"produkt": PRODUKT, "ordner": ordner, "commit": alt}
        self.assertEqual(integration.einarbeitbar(baum, ueberlappung=True)["grund"], "konflikt", "ohne Nachweis entscheidet merge-tree")
        with patch:
            ergebnis = integration.einarbeitbar(baum, ueberlappung=True)
        self.assertEqual((ergebnis["ok"], ergebnis["union"]), (True, [WURZEL_LOG]))
