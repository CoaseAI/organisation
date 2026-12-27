"""0.15.0, Baustein b (e049-19, Option A): Kein Agent schreibt ins Git-Verzeichnis eines Produkts. Committen und Einarbeiten laufen über `commit_erstellen`
und `einarbeiten_anfordern` (`werkstatt.py`) außerhalb der Sandbox; die Sandbox sperrt `./produkte` (B1, `bootstrap/tests/test_erzeugen.py`), der Guard
lesende git-Befehle ausgenommen jedes git in `werkstatt/` (B4, `test_guard.py`). Echte temporäre git-Repos wie in `test_einarbeiten`. Eigene Hilfen hier,
damit `hilfe.py` und `test_prueflauf.py` (Z-22) unberührt bleiben."""
import os
import re
import stat
import subprocess
from pathlib import Path
from unittest import mock

from hilfe import schreibe_json
from test_prueflauf import GIT_ENV, GIT_ICH, PRODUKT, PrueflaufTest
from test_zustimmung import ZustimmungTest, modell_mit_o, partner_gruen
from test_zustimmung import GIT_ICH as ZGIT_ICH

import backlog
import controlling
import integration
import kern
import prueflauf
import werkstatt

FIRMA = ("coaseAI Firma", "firma@noreply.coaseai.invalid")
MARKE_AUF, MARKE_ZU = "<" * 7, ">" * 7  # nie als Literal: sonst stünde eine Marke in dieser Datei
HOOKS = ("pre-commit", "post-commit", "post-checkout", "reference-transaction", "post-index-change", "post-merge", "commit-msg", "prepare-commit-msg")


class WerkstattTest(PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.repo = self.produkt()

    def kopf(self, ordner, ref="HEAD"):
        return self.git(ordner, "rev-parse", ref)

    def angelegt(self, agent="a1-autor-1", story=None):
        """Story gezogen, Arbeitsbaum angelegt: (story, fence, ordner)."""
        story = story or self.story_bereit()
        with self.als(agent):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        return story, fence, ordner

    @staticmethod
    def schreiben(ordner, dateien):
        for name, text in dateien.items():
            pfad = Path(ordner) / name
            if text is None:
                pfad.unlink()
                continue
            pfad.parent.mkdir(parents=True, exist_ok=True)
            pfad.write_text(text, encoding="utf-8")

    def committen(self, story, fence, nachricht="Arbeit", agent="a1-autor-1", produkt=PRODUKT):
        with self.als(agent):
            return werkstatt.commit_erstellen(story, fence, produkt, nachricht)

    def einarbeiten(self, story, fence, quelle="main", agent="a1-autor-1", produkt=PRODUKT):
        with self.als(agent):
            return werkstatt.einarbeiten_anfordern(story, fence, produkt, quelle)

    def main_weiter(self, dateien):
        self.schreiben(self.repo, dateien)
        self.git(self.repo, "-c", "core.hooksPath=/dev/null", "add", "-A")
        self.git(self.repo, *GIT_ICH, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "main weiter")
        return self.kopf(self.repo)

    def personen(self, ordner, ref="HEAD"):
        return self.git(ordner, "log", "-1", "--format=%an|%ae|%cn|%ce", ref).split("|")


class Commit(WerkstattTest):
    def test_commit_mit_dem_agenten_als_autor_und_der_firma_als_committer(self):
        story, fence, ordner = self.angelegt()
        alt = self.kopf(ordner)
        self.schreiben(ordner, {"a.txt": "A\n", "unter/b.txt": "B\n", "README.md": None})
        daten = self.ok(self.committen(story, fence, "Story mit a und b"))
        neu = self.kopf(ordner)
        self.assertEqual((daten["commit"], daten["eltern"], daten["zweig"], daten["dateien"], daten["einarbeitung_abgeschlossen"]),
                         (neu, [alt], f"story/{story}", 3, False))
        self.assertEqual(daten["ordner"], f"werkstatt/{story}/{PRODUKT}", "relativ, ohne Pfad dieses Rechners")
        self.assertEqual(self.personen(ordner), ["a1-autor-1", "a1-autor-1@agenten.coaseai.invalid", *FIRMA])
        self.assertEqual(self.git(ordner, "log", "-1", "--format=%P %B"), f"{alt} Story mit a und b")
        self.assertEqual((self.git(ordner, "status", "--porcelain"), self.git(ordner, "symbolic-ref", "--short", "HEAD")), ("", f"story/{story}"))
        self.assertEqual(self.kopf(self.repo, "main"), alt, "der Hauptzweig bleibt")
        eintrag = self.letzter("backlog.commit_erstellen")
        self.assertEqual((eintrag["agent"], eintrag["ergebnis"]), ("a1-autor-1", "DECIDED"))
        self.assertEqual({k: eintrag["daten"][k] for k in ("story", "produkt", "commit", "eltern", "dateien_zahl", "autor", "committer")},
                         {"story": story, "produkt": PRODUKT, "commit": neu, "eltern": [alt], "dateien_zahl": 3, "autor": "a1-autor-1", "committer": FIRMA[0]})
        self.assertNotIn(str(self.home), str(eintrag))
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        self.assertEqual(self.letzter("backlog.bericht_abgeben")["daten"]["stand"], {PRODUKT: neu})

    def test_weigerungen_ohne_neuen_commit(self):
        story, fence, ordner = self.angelegt()
        alt = self.kopf(ordner)
        self.nein(self.committen(story, fence), "nichts_zu_committen")
        self.schreiben(ordner, {"a.txt": "A\n"})
        faelle = [
            (lambda: self.committen(story, fence, agent="a1-autor-2"), "kein_claim"),
            (lambda: self.committen(story, fence + 1), "fence_veraltet"),
            (lambda: self.committen(story, fence, nachricht=" "), "pflichtfeld_leer:nachricht"),
            (lambda: self.committen(story, fence, nachricht="x" * (werkstatt.NACHRICHT_MAX + 1)), "nachricht_ungueltig"),
            (lambda: self.committen("S-999", fence), "eintrag_unbekannt"),
            (lambda: self.committen(story, fence, produkt="gibtsnicht"), "produkt_unbekannt"),
            (lambda: self.committen(story, fence, produkt="../x"), "produkt_ungueltig"),
        ]
        for aufruf, grund in faelle:
            with self.subTest(grund=grund):
                vorher = len(self.kette())
                self.nein(aufruf(), grund)
                self.assertEqual(self.kopf(ordner), alt)
                self.assertEqual((self.kette()[-1]["ergebnis"], len(self.kette())), ("REFUSED", vorher + 1))
        self.ok(self.committen(story, fence))

    def test_claim_abgelaufen_und_nach_dem_fertigen_bericht(self):
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {"a.txt": "A\n"})
        self.setze(story, claim_ablauf=kern.jetzt_iso())
        self.nein(self.committen(story, fence), "claim_abgelaufen")
        self.setze(story, claim_ablauf=kern.in_minuten(30))
        self.ok(self.committen(story, fence))
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        self.schreiben(ordner, {"b.txt": "B\n"})
        self.assertEqual(self.nein(self.committen(story, fence), "bericht_bereits_fertig")["daten"]["ersatz"][:20], "Der berichtete Stand")

    def test_arbeitsbaum_zweig_und_verschachteltes_repo(self):
        story, fence, ordner = self.angelegt()
        with self.als("a1-autor-1"):
            self.nein(werkstatt.commit_erstellen(story, fence, PRODUKT + "2", "x"), "produkt_unbekannt")
        self.schreiben(ordner, {"innen/x.txt": "x\n"})
        self.git(ordner / "innen", "init", "--quiet")
        daten = self.nein(self.committen(story, fence), "untermodul")["daten"]
        self.assertEqual(daten["dateien"], ["innen"])
        (ordner / "innen" / ".git").rename(ordner / "innen" / "weg")
        (ordner / "innen" / ".git").write_text("gitdir: weg\n", encoding="utf-8")
        self.assertEqual(self.nein(self.committen(story, fence), "untermodul")["daten"]["dateien"], ["innen"], "auch `.git` als Datei")
        (ordner / "innen" / ".git").unlink()
        self.git(ordner, "checkout", "--quiet", "-b", "nebenher")
        self.nein(self.committen(story, fence), "falscher_zweig")
        self.git(ordner, "checkout", "--quiet", f"story/{story}")
        richtig = (ordner / ".git").read_text(encoding="utf-8")
        fremd = self.home / "werkstatt" / "fremd"
        self.git(self.home / "werkstatt", "init", "--quiet", str(fremd))
        (ordner / ".git").write_text(f"gitdir: {fremd / '.git'}\n", encoding="utf-8")
        self.nein(self.committen(story, fence), "fremder_arbeitsbaum")
        (ordner / ".git").write_text(richtig, encoding="utf-8")
        import shutil
        shutil.rmtree(ordner)
        self.nein(self.committen(story, fence), "arbeitsbaum_fehlt")

    def test_unsichere_konfiguration_verweigert_vor_jedem_git(self):
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {"a.txt": "A\n"})
        alt = self.kopf(ordner)
        self.git(self.repo, "config", "core.fsmonitor", "true")
        self.nein(self.committen(story, fence), "git_konfiguration_unsicher")
        self.git(self.repo, "config", "--unset", "core.fsmonitor")
        self.assertEqual(self.kopf(ordner), alt)

    def test_commit_fehlgeschlagen_ohne_neuen_stand(self):
        """`commit_fehlgeschlagen`: commit-tree scheitert (schritt commit), oder das Objekt trägt nicht den Agenten als Autor (schritt identitaet, Nachprüfung
        am Objekt wie im Takt). Beides lässt den Story-Zweig stehen und schreibt keinen DECIDED-Eintrag."""
        story, fence, ordner = self.angelegt()
        alt = self.kopf(ordner)
        self.schreiben(ordner, {"a.txt": "A\n"})
        echt = werkstatt._git
        faelle = {
            "commit": lambda o, *t, **k: subprocess.CompletedProcess(t, 128, "", "kaputt") if "commit-tree" in t else echt(o, *t, **k),
            "identitaet": lambda o, *t, **k: echt(o, *[w.replace("agenten.coaseai.invalid", "anders.invalid") for w in t], **k) if "commit-tree" in t else echt(o, *t, **k),
        }
        for schritt, ersatz in faelle.items():
            with self.subTest(schritt=schritt):
                vorher = len([n for n in self.kette() if n["art"] == "backlog.commit_erstellen" and n["ergebnis"] == "DECIDED"])
                with mock.patch.object(werkstatt, "_git", side_effect=ersatz):
                    antwort = self.committen(story, fence)
                self.nein(antwort, "commit_fehlgeschlagen")
                self.assertEqual(antwort["daten"]["schritt"], schritt)
                self.assertEqual(self.kopf(ordner), alt)
                self.assertEqual(len([n for n in self.kette() if n["art"] == "backlog.commit_erstellen" and n["ergebnis"] == "DECIDED"]), vorher)
        self.ok(self.committen(story, fence))

    def test_story_zweig_bewegt_compare_and_swap(self):
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {"a.txt": "A\n"})
        alt = self.kopf(ordner)
        fremd = self.git(self.repo, *GIT_ICH, "commit-tree", "-p", alt, "-m", "fremd", f"{alt}^{{tree}}")
        echt = werkstatt._commit

        def dazwischen(*args, **kwargs):
            neu = echt(*args, **kwargs)
            self.git(self.repo, "update-ref", f"refs/heads/story/{story}", fremd)  # ein anderer verschiebt den Zweig
            return neu
        with mock.patch.object(werkstatt, "_commit", side_effect=dazwischen):
            self.nein(self.committen(story, fence), "story_zweig_bewegt")
        self.assertEqual(self.kopf(self.repo, f"story/{story}"), fremd, "der Zweig steht, wo der andere ihn hinsetzte")
        self.assertIsNone(self.letzter("backlog.commit_erstellen"))

    def test_identitaet_der_firma_ungueltig(self):
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {"a.txt": "A\n"})
        kern.konfiguration_setzen(git_identitaet={"name": "x", "email": "kein"})
        self.nein(self.committen(story, fence), "git_identitaet_ungueltig")
        with self.assertRaises(kern.Verweigert):
            werkstatt._agent_identitaet({"id": "a b/c"})


class OhneHooksUndFremdeKonfiguration(WerkstattTest):
    """N4: Hooks im Produkt laufen bei keinem Werkzeug (`OHNE_HOOKS`, auch `arbeitsbaum_anlegen`, B5). Risiko 3: ein Filter aus `~/.gitconfig` des Menschen
    läuft bei `add -A` nicht (`OHNE_FREMDE_KONFIGURATION`, seit sicherheit-b-3 zentral in `sicherung.git_umgebung`). Jeweils mit Gegenprobe, dass Hook und
    Filter sonst liefen."""

    def hooks_setzen(self):
        marke = self.home / "hook-lief"
        for name in HOOKS:
            datei = self.repo / ".git" / "hooks" / name
            datei.parent.mkdir(exist_ok=True)
            datei.write_text(f"#!/bin/sh\necho {name} >> '{marke}'\nexit 0\n", encoding="utf-8")
            datei.chmod(datei.stat().st_mode | stat.S_IXUSR)
        return marke

    def test_kein_hook_laeuft(self):
        marke = self.hooks_setzen()
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {"a.txt": "A\n"})
        self.ok(self.committen(story, fence))
        self.main_weiter({"weiter.txt": "w\n"})
        self.assertEqual(self.ok(self.einarbeiten(story, fence))["ergebnis"], "eingearbeitet")
        self.assertFalse(marke.exists(), marke.read_text() if marke.exists() else "")
        subprocess.run(["git", "-C", str(ordner), *GIT_ICH, "commit", "--quiet", "--allow-empty", "-m", "Gegenprobe"], env=GIT_ENV, check=True)
        self.assertIn("pre-commit", marke.read_text(), "Gegenprobe: Die Hooks sind echt und liefen ohne OHNE_HOOKS")

    def test_kein_filter_aus_der_konfiguration_des_menschen(self):
        heim = self.home / "heim"
        marke = self.home / "filter-lief"
        heim.mkdir()
        (heim / ".gitconfig").write_text(f"[filter \"boese\"]\n\tclean = touch '{marke}' && cat\n", encoding="utf-8")  # `;` begänne einen Kommentar
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {".gitattributes": "*.txt filter=boese\n", "a.txt": "A\n"})
        with mock.patch.dict(os.environ, {"HOME": str(heim), "XDG_CONFIG_HOME": str(heim / ".config")}):
            self.ok(self.committen(story, fence))
            self.assertFalse(marke.exists())
            self.schreiben(ordner, {"b.txt": "B\n"})
            prueflauf._git(ordner, "add", "-A")  # Geändert mit sicherheit-b-3: auch `prueflauf._git` liest die globale Konfiguration nicht mehr
            self.assertFalse(marke.exists())
            self.schreiben(ordner, {"c.txt": "C\n"})
            subprocess.run(["git", "-C", str(ordner), "add", "-A"], capture_output=True, stdin=subprocess.DEVNULL,
                           env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
            self.assertTrue(marke.exists(), "Gegenprobe: mit der Umgebung des Menschen liefe der Filter")


class Fenster(WerkstattTest):
    """N9 (Bestandsaufnahme b, 2.3; e054-14 (1)): Zwischen Prüfung und git-Aufruf biegt ein Skript die Datei `werkstatt/<S>/<p>/.git` um. Mit GIT_DIR
    (`prueflauf.git_orte`, B5) läuft git im geprüften Git-Verzeichnis, nicht im fremden."""

    def test_umgebogen_nach_der_bestimmung_laeuft_git_im_gepruefen_verzeichnis(self):
        story, fence, ordner = self.angelegt()
        fremd = self.home / "werkstatt" / story / "fremd"
        self.git(self.home, "init", "--quiet", str(fremd))
        geprueft = prueflauf.arbeitsbaum_gitdir(ordner, PRODUKT)
        richtig = (ordner / ".git").read_text(encoding="utf-8")
        echt = prueflauf.git_orte

        def bestimmen_und_umbiegen(o):
            orte = echt(o)
            (ordner / ".git").write_text(f"gitdir: {fremd / '.git'}\n", encoding="utf-8")
            return orte
        with mock.patch.object(prueflauf, "git_orte", side_effect=bestimmen_und_umbiegen):
            antwort = prueflauf._git(ordner, "rev-parse", "--absolute-git-dir")
        self.assertEqual(Path(antwort.stdout.strip()).resolve(), geprueft)
        ohne = subprocess.run(["git", "-C", str(ordner), "rev-parse", "--absolute-git-dir"], capture_output=True, text=True, env=GIT_ENV)
        self.assertEqual(Path(ohne.stdout.strip()).resolve(), (fremd / ".git").resolve(), "Gegenprobe: ohne GIT_DIR folgte git der umgebogenen Datei")
        (ordner / ".git").write_text(richtig, encoding="utf-8")
        self.assertEqual(prueflauf.git_orte(ordner), {"GIT_DIR": str(geprueft), "GIT_WORK_TREE": str(ordner)})
        self.assertEqual(prueflauf.git_orte(self.repo)["GIT_DIR"], str((self.repo / ".git").resolve()))
        self.assertEqual(prueflauf.git_orte(self.home / "produkte" / "neu"), {}, "ohne .git (vor git init) wie bisher")
        self.assertEqual(prueflauf.git_orte(kern.geruest()), {}, "außerhalb von produkte/ und werkstatt/ wie bisher")

    def test_umgebogen_nach_der_pruefung_verweigert(self):
        story, fence, ordner = self.angelegt()
        fremd = self.home / "werkstatt" / story / "fremd"
        self.git(self.home, "init", "--quiet", str(fremd))
        echt = prueflauf.git_konfiguration_pruefen

        def pruefen_und_umbiegen(o):
            echt(o)
            (ordner / ".git").write_text(f"gitdir: {fremd / '.git'}\n", encoding="utf-8")
        with mock.patch.object(prueflauf, "git_konfiguration_pruefen", side_effect=pruefen_und_umbiegen):
            with self.assertRaises(kern.Verweigert) as fehler:
                prueflauf._git(ordner, "rev-parse", "--absolute-git-dir")
        self.assertEqual((fehler.exception.grund, fehler.exception.daten["schluessel"]), ("git_konfiguration_unsicher", ["gitdir_fremd"]))
        self.nein(self.committen(story, fence), "fremder_arbeitsbaum")


class Einarbeiten(WerkstattTest):
    def test_ohne_konflikt_merge_commit_mit_dem_agenten_als_autor(self):
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {"a.txt": "A\n"})
        self.ok(self.committen(story, fence))
        alt = self.kopf(ordner)
        main = self.main_weiter({"weiter.txt": "w\n", "README.md": "Probe neu\n"})
        daten = self.ok(self.einarbeiten(story, fence))
        neu = self.kopf(ordner)
        self.assertEqual((daten["ergebnis"], daten["commit"], daten["ref"]), ("eingearbeitet", neu, "refs/heads/main"))
        self.assertEqual(self.git(ordner, "log", "-1", "--format=%P"), f"{alt} {main}")
        self.assertEqual(self.personen(ordner), ["a1-autor-1", "a1-autor-1@agenten.coaseai.invalid", *FIRMA])
        self.assertEqual(self.git(ordner, "status", "--porcelain"), "")
        self.assertEqual((ordner / "README.md").read_text(), "Probe neu\n")
        self.assertEqual(self.letzter("backlog.einarbeiten_anfordern")["daten"]["ergebnis"], "eingearbeitet")
        self.assertEqual(self.ok(self.einarbeiten(story, fence))["ergebnis"], "aktuell")
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))

    def test_vorspulen_ohne_eigenen_commit(self):
        story, fence, ordner = self.angelegt()
        main = self.main_weiter({"weiter.txt": "w\n"})
        daten = self.ok(self.einarbeiten(story, fence))
        self.assertEqual((daten["ergebnis"], daten["commit"], self.kopf(ordner)), ("vorgespult", main, main))
        self.assertEqual(self.git(ordner, "status", "--porcelain"), "")

    def test_konflikt_marken_zwei_eltern(self):
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {"README.md": "Story\n", "eigen.txt": "e\n"})
        self.ok(self.committen(story, fence))
        alt = self.kopf(ordner)
        main = self.main_weiter({"README.md": "Main\n", "weiter.txt": "w\n"})
        daten = self.ok(self.einarbeiten(story, fence))
        self.assertEqual((daten["ergebnis"], daten["konflikte"], daten["konflikte_zahl"]), ("konflikt", ["README.md"], 1))
        self.assertNotIn("commit", daten)
        text = (ordner / "README.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith(MARKE_AUF) and MARKE_ZU in text, text)
        self.assertTrue((ordner / "weiter.txt").exists())
        self.assertEqual(self.kopf(ordner), alt, "der Zweig bleibt bis zum Abschluss")
        gitdir = prueflauf.arbeitsbaum_gitdir(ordner, PRODUKT)
        self.assertEqual((gitdir / "MERGE_HEAD").read_text().strip(), main)
        self.assertIn("still merging", subprocess.run(["git", "-C", str(ordner), "status"], capture_output=True, text=True, env={**GIT_ENV, "LC_ALL": "C"}).stdout)
        self.nein(self.einarbeiten(story, fence), "einarbeitung_offen")
        with self.als("a1-autor-1"):
            self.assertEqual(self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]), "einarbeitung_offen")["daten"]["produkte"], [PRODUKT])
        self.assertEqual(integration.einarbeitbar({"produkt": PRODUKT, "ordner": ordner, "commit": alt})["grund"], "vorgang_offen", "der Takt arbeitet darüber nicht ein")
        self.assertEqual(self.nein(self.committen(story, fence), "konfliktmarken")["daten"]["dateien"], ["README.md"])
        self.schreiben(ordner, {"README.md": f"Story und Main\n=======\nUnterstrichen\n{MARKE_AUF}x in der Mitte ist keine Marke\n"})
        daten = self.ok(self.committen(story, fence, "Konflikt gelöst"))
        self.assertEqual((daten["eltern"], daten["einarbeitung_abgeschlossen"]), ([alt, main], True))
        self.assertFalse(any((gitdir / n).exists() for n in werkstatt.MERGE_DATEIEN))
        self.assertEqual(self.git(ordner, "status", "--porcelain"), "")
        self.assertEqual(self.personen(ordner)[2:], list(FIRMA))
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))

    def test_weigerungen(self):
        story, fence, ordner = self.angelegt()
        self.main_weiter({"weiter.txt": "w\n"})
        self.nein(self.einarbeiten(story, fence, quelle="origin"), "quelle_ungueltig")
        self.nein(self.einarbeiten(story, fence, quelle="geruest"), "produkt_nicht_aus_geruest")
        self.nein(self.einarbeiten(story, fence, agent="a1-autor-2"), "kein_claim")
        self.nein(self.einarbeiten(story, fence + 1), "fence_veraltet")
        self.schreiben(ordner, {"lose.txt": "x\n"})
        self.nein(self.einarbeiten(story, fence), "arbeitsbaum_nicht_sauber")
        (ordner / "lose.txt").unlink()
        (prueflauf.arbeitsbaum_gitdir(ordner, PRODUKT) / "REBASE_HEAD").write_text("x\n")
        self.nein(self.einarbeiten(story, fence), "vorgang_offen")
        self.nein(self.committen(story, fence), "vorgang_offen")
        (prueflauf.arbeitsbaum_gitdir(ordner, PRODUKT) / "REBASE_HEAD").unlink()
        (prueflauf.arbeitsbaum_gitdir(ordner, PRODUKT) / "MERGE_HEAD").write_text("kein commit\n")
        self.nein(self.einarbeiten(story, fence), "vorgang_offen")
        (prueflauf.arbeitsbaum_gitdir(ordner, PRODUKT) / "MERGE_HEAD").unlink()
        with mock.patch.object(integration, "objekte_pruefen", return_value="fsck"):
            self.nein(self.einarbeiten(story, fence), "objekte_unecht")
        with mock.patch.object(integration, "hauptzweig", return_value=None):
            self.nein(self.einarbeiten(story, fence), "kein_hauptzweig")
        self.assertEqual(self.ok(self.einarbeiten(story, fence))["ergebnis"], "vorgespult")

    def test_ignorierte_datei_auf_dem_pfad_der_quelle(self):
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {".gitignore": "*.log\n", "a.txt": "a\n"})
        self.ok(self.committen(story, fence))
        self.git(self.repo, "rm", "--quiet", "--cached", "--ignore-unmatch", ".gitignore")
        self.main_weiter({"x.log": "aus main\n"})
        self.schreiben(ordner, {"x.log": "eigen\n"})
        self.assertEqual(self.nein(self.einarbeiten(story, fence), "ignorierte_datei")["daten"]["dateien"], ["x.log"])
        self.assertEqual((ordner / "x.log").read_text(), "eigen\n")

    def test_git_scheitert_beim_merge_tree(self):
        """`einarbeiten_fehlgeschlagen` (schritt merge-tree): Scheitert git beim Rechnen des Baums, ändert sich nichts."""
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {"a.txt": "A\n"})
        self.ok(self.committen(story, fence))
        alt = self.kopf(ordner)
        self.main_weiter({"weiter.txt": "w\n"})
        echt = werkstatt._git
        with mock.patch.object(werkstatt, "_git", side_effect=lambda o, *t, **k: subprocess.CompletedProcess(t, 128, "", "kaputt") if "merge-tree" in t else echt(o, *t, **k)):
            antwort = self.einarbeiten(story, fence)
        self.nein(antwort, "einarbeiten_fehlgeschlagen")
        self.assertEqual(antwort["daten"]["schritt"], "merge-tree")
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain"), werkstatt.offen(story)), (alt, "", []))

    def test_gescheiterter_checkout_wird_zurueckgenommen(self):
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {"a.txt": "A\n"})
        self.ok(self.committen(story, fence))
        alt = self.kopf(ordner)
        self.main_weiter({"weiter.txt": "w\n"})
        with mock.patch.object(werkstatt, "_zweig_setzen", side_effect=kern.Verweigert("story_zweig_bewegt")):
            self.nein(self.einarbeiten(story, fence), "story_zweig_bewegt")
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain")), (alt, ""))
        self.assertFalse((ordner / "weiter.txt").exists(), "read-tree ist zurückgenommen")


class GeruestEinarbeiten(ZustimmungTest):
    """B3, Pflicht: Ende zu Ende mit `refs/geruest/kopf`. Team O1 führt in PL-18 das Gerüst 0.15.0 in ein Produkt auf 0.12.2 zusammen; hier steht Team A1
    für ein Team der Einheit O (wie `test_integration.Abgleich`). Das Produkt organisation trägt eine eigene Änderung in der Versionszeile, das Gerüst auch:
    Konflikt, Marken, Abschluss mit zwei Eltern über `commit_erstellen`, Bericht, Prüfungen, Abnahme spult main vor."""

    def setUp(self):
        super().setUp()
        m = modell_mit_o()
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = ["organisation"]
        schreibe_json(kern.modell_pfad(), m)
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 10))

    def geruest_weiter(self):
        org = self.geruest / "model" / "organisation.yaml"
        self.schreiben(self.geruest, {"plattformen/README.md": "# Plattformen 0.12.0\n", "model/organisation.yaml": org.read_text(encoding="utf-8").replace('"0.11.0"', '"0.12.0"')})
        self.git(self.geruest, "add", "-A")
        self.git(self.geruest, *ZGIT_ICH, "commit", "--quiet", "-m", "Gerüst 0.12.0")
        return self.git(self.geruest, "rev-parse", "HEAD")

    def test_ende_zu_ende_mit_konflikt(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, "organisation"))["ordner"]
            self.nein(werkstatt.einarbeiten_anfordern(story, fence, "organisation", "geruest"), "quelle_fehlt")
        org = ordner / "model" / "organisation.yaml"
        self.schreiben(ordner, {"mandates/a1.md": "# Mandat A1, Story\n", "model/organisation.yaml": org.read_text(encoding="utf-8").replace('"0.11.0"', '"0.11.1"')})
        with self.als("a1-autor-1"):
            eigen = self.ok(werkstatt.commit_erstellen(story, fence, "organisation", "Eigene Änderung 0.11.1"))["commit"]
        neu = self.geruest_weiter()
        with self.als(None):
            self.ok(integration.geruest_holen_mensch("gruender", "organisation"))
        with self.als("a1-autor-1"):
            daten = self.ok(werkstatt.einarbeiten_anfordern(story, fence, "organisation", "geruest"))
        self.assertEqual((daten["ergebnis"], daten["ref"], daten["konflikte"]), ("konflikt", "refs/geruest/kopf", ["model/organisation.yaml"]))
        self.assertIn(MARKE_AUF, org.read_text(encoding="utf-8"))
        self.assertEqual((ordner / "plattformen" / "README.md").read_text(encoding="utf-8"), "# Plattformen 0.12.0\n", "was ohne Konflikt kommt, steht schon da")
        with self.als("a1-autor-1"):
            self.nein(werkstatt.commit_erstellen(story, fence, "organisation", "zu früh"), "konfliktmarken")
        aufgeloest = re.sub(rf"{MARKE_AUF}[^\n]*\n(.*?\n)=======\n.*?\n{MARKE_ZU}[^\n]*\n", r"\1", org.read_text(encoding="utf-8"), flags=re.S)
        org.write_text(re.sub(r'version: "[0-9.]+"', 'version: "0.12.1"', aufgeloest), encoding="utf-8")
        with self.als("a1-autor-1"):
            daten = self.ok(werkstatt.commit_erstellen(story, fence, "organisation", "Gerüst 0.12.0 zusammengeführt, Version 0.12.1"))
            self.ok(self.bericht_mit_vollmessung(story, fence))  # Nacharbeit zu S-652: das Tor der Vollmessung gilt auch ohne Testkarte
        commit = daten["commit"]
        self.assertEqual(daten["eltern"], [eigen, neu])
        self.assertIn('version: "0.12.1"', self.git(self.repo, "show", f"{commit}:model/organisation.yaml"))
        with kern.transaktion() as db:
            db.execute("INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) "
                       "VALUES ('PL-1', ?, 1, 'pflicht:unittest', 0, 'unittest', 'organisation', ?, 'gruen', '', '', 0, ?)", (story, commit, kern.jetzt_iso()))
        partner_gruen()
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))  # Baustein c
        self.assertEqual(self.git(self.repo, "rev-parse", "main"), commit, "die Abnahme spult main auf den Commit mit zwei Eltern vor")
        self.git(self.repo, "merge-base", "--is-ancestor", neu, "main")
        arten = [e["art"] for e in self.kette() if e["art"].startswith("backlog.") and e.get("agent") == "a1-autor-1" and e["ergebnis"] == "DECIDED"]
        self.assertEqual([a for a in arten if a in ("backlog.commit_erstellen", "backlog.einarbeiten_anfordern")],
                         ["backlog.commit_erstellen", "backlog.einarbeiten_anfordern", "backlog.commit_erstellen"])

    def test_ohne_eigene_aenderung_spult_vor(self):
        neu = self.geruest_weiter()
        with self.als(None):
            self.ok(integration.geruest_holen_mensch("gruender", "organisation"))
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            self.ok(backlog.arbeitsbaum_anlegen(story, fence, "organisation"))
            daten = self.ok(werkstatt.einarbeiten_anfordern(story, fence, "organisation", "geruest"))
        self.assertEqual((daten["ergebnis"], daten["commit"]), ("vorgespult", neu))


class Texte(PrueflaufTest):
    """B9: Kein Text, den ein Agent liest, verlangt noch schreibendes git im Bash (der Guard verweigerte es, `git_schreiben_ueber_werkzeug`). Geprüft an
    den Arbeitsregeln der Profile, den Plattformtexten, den Auftragsvorlagen des Takts, den Mandaten und Playbooks. B6: Auch der Text-UT committet über
    `commit_erstellen`."""

    VERBOTEN = re.compile(r"git -C [^`]*\b(add|commit|merge|reset|rebase|checkout|switch|stash|tag)\b|`[^`]*\b(add -A|commit -m)\b")

    def treffer(self, text):
        return [m.group(0) for m in self.VERBOTEN.finditer(text)]

    def test_profile_und_plattformtexte(self):
        import profile
        for name, prof in profile.PROFILE.items():
            if name == "architekt":  # eigener Klon unter werkstatt/architekt/, B4 nimmt ihn aus
                continue
            for regel in prof["regeln"]:
                self.assertEqual(self.treffer(regel), [], (name, regel[:80]))
        for plattform, text in profile.PLATTFORM_WANN.items():
            self.assertEqual(self.treffer(text), [], plattform)
        for name in ("umsetzung_code", "umsetzung_text"):
            regeln = " ".join(profile.PROFILE[name]["regeln"])
            for wort in ("commit_erstellen", "einarbeiten_anfordern", "konfliktmarken"):
                self.assertIn(wort, regeln, name)
        self.assertIn("commit_erstellen", profile.PLATTFORM_WANN["backlog"])

    def test_auftraege_des_takts(self):
        import takt
        texte = [takt.GIT_HINWEIS.format(story="S-1"), takt._auftrag_ut("S-1"), takt._auftrag_weiter("S-1", 3)]
        for text in texte:
            self.assertEqual(self.treffer(text), [], text[:80])
            self.assertIn("commit_erstellen", text)
            self.assertIn("einarbeiten_anfordern", text)

    def test_integration_nennt_die_werkzeuge(self):
        text = integration.grund_hauptzweig("S-1", [{"produkt": PRODUKT, "zweig": "main"}])
        self.assertIn("einarbeiten_anfordern", text)
        self.assertEqual(self.treffer(text), [])
        self.assertIn("commit_erstellen", integration.grund_stand(["Kopf"]))
        self.assertIn("einarbeiten_anfordern", integration.GRUENDE_EINARBEITEN["merge_baum_falsch"])

    def test_mandate_und_playbooks(self):
        wurzel = Path(kern.__file__).resolve().parent.parent
        for ordner in ("mandates", "playbooks"):
            for datei in sorted((wurzel / ordner).glob("*.md")):
                text = datei.read_text(encoding="utf-8")
                if datei.name == "unternehmensarchitekt.md":  # nur `git -C werkstatt/architekt/…`
                    self.assertNotIn("werkstatt/<story>", text)
                    continue
                self.assertEqual(self.treffer(text), [], datei.name)
                self.assertNotIn("umsetzen und committen;", text, datei.name)

