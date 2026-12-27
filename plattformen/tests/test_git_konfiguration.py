"""Härtung zu Eintrag 054: Bevor die Plattform git mit Gruenders Rechten in einem Produkt aufruft, liest sie dessen Git-Konfiguration (ohne sie auszuführen) und
verweigert fail-closed bei Schlüsseln, über die git einen Befehl startet oder fremde Konfiguration nachlädt (`prueflauf.GIT_UNSICHER`), und bei Alternates.
Je Klasse ein Fall: präparierte Konfiguration im Test-Produkt, Verweigerung, die Marke des Befehls fehlt. Eine Gegenprobe ohne Prüfung zeigt, dass die Marke
entstünde. Die Abnahme scheitert mit klarem Grund, nichts wird vorgespult, Stab und Gruender bekommen eine Nachricht, der Takt läuft weiter."""
import ast
import os
import subprocess
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, lose_objekte
from test_prueflauf import GIT_ENV, GIT_ICH, PRODUKT, PrueflaufTest

import backlog
import integration
import kern
import prueflauf
import sicherung
import takt

# Je Klasse aus GIT_UNSICHER ein Beispiel als Zeilen einer Konfiguration. `{befehl}` ist ein Skript, das die Marke anlegt, `{ordner}` ein Ordner, `{datei}`
# eine Konfiguration, die selbst `core.fsmonitor` setzt.
BEISPIELE = {
    "include.*": '[include]\n\tpath = {datei}\n',
    "includeif.*": '[includeIf "gitdir:{gitdir}"]\n\tpath = {datei}\n',
    "core.fsmonitor": '[core]\n\tfsmonitor = {befehl}\n',
    "core.alternaterefscommand": '[core]\n\talternateRefsCommand = {befehl}\n',
    "core.hookspath": '[core]\n\thooksPath = {ordner}\n',
    "core.sshcommand": '[core]\n\tsshCommand = {befehl}\n',
    "core.pager": '[core]\n\tpager = {befehl}\n',
    "core.editor": '[core]\n\teditor = {befehl}\n',
    "core.askpass": '[core]\n\taskPass = {befehl}\n',
    "core.gitproxy": '[core]\n\tgitProxy = {befehl}\n',
    "core.worktree": '[core]\n\tworktree = {ordner}\n',
    "sequence.editor": '[sequence]\n\teditor = {befehl}\n',
    "pager.*": '[pager]\n\tstatus = {befehl}\n',
    "interactive.difffilter": '[interactive]\n\tdiffFilter = {befehl}\n',
    "filter.*": '[filter "Probe"]\n\tsmudge = {befehl}\n',
    "diff.*.textconv": '[diff "probe"]\n\ttextconv = {befehl}\n',
    "diff.*.command": '[diff "probe"]\n\tcommand = {befehl}\n',
    "diff.external": '[diff]\n\texternal = {befehl}\n',
    "diff.submodule": '[diff]\n\tsubmodule = diff\n',
    "merge.*.driver": '[merge "probe"]\n\tdriver = {befehl}\n',
    "difftool.*.cmd|path": '[difftool "probe"]\n\tcmd = {befehl}\n',
    "mergetool.*.cmd|path": '[mergetool "probe"]\n\tpath = {befehl}\n',
    "credential.*": '[credential]\n\thelper = !{befehl}\n',
    "gpg.program": '[gpg]\n\tprogram = {befehl}\n',
    "gpg.*.program": '[gpg "ssh"]\n\tprogram = {befehl}\n',
    "gpg.ssh.defaultkeycommand": '[gpg "ssh"]\n\tdefaultKeyCommand = {befehl}\n',
    "uploadpack.*": '[uploadpack]\n\tpackObjectsHook = {befehl}\n',
    "protocol.*": '[protocol "ext"]\n\tallow = always\n',
    "remote.*.uploadpack|receivepack|vcs": '[remote "origin"]\n\tuploadpack = {befehl}\n',
    "remote.*.promisor|partialclonefilter": '[remote "origin"]\n\turl = probe::x\n\tpromisor = true\n',
    "extensions.partialclone": '[extensions]\n\tpartialClone = origin\n',
    "url.*": '[url "ext::{befehl}"]\n\tinsteadOf = probe:\n',
    "hook.*": '[hook "probe"]\n\tcommand = {befehl}\n\tevent = pre-commit\n',
    "trailer.*.command|cmd": '[trailer "probe"]\n\tcommand = {befehl}\n',
    "submodule.recurse": '[submodule]\n\trecurse = true\n',
    "gc.recentobjectshook": '[gc]\n\trecentObjectsHook = {befehl}\n',
    "core.attributesfile": '[core]\n\tattributesFile = {datei}\n',  # blinde Prüfung 0.13.0, R1-3
    "attr.tree": '[attr]\n\ttree = HEAD\n',  # S-779
}
# Prüfung zu 054, Befund 1: Ein leerer Unterabschnitt (`[filter ""]`) steht in `git config --list` als `filter..smudge`, und git nimmt den Treiber trotzdem
# (etwa mit `* filter=` in `.gitattributes`). Je Klasse mit Unterabschnitt ein Beispiel mit leerem Unterabschnitt.
LEER = {
    "includeif.*": '[includeIf ""]\n\tpath = {datei}\n',
    "filter.*": '[filter ""]\n\tsmudge = {befehl}\n',
    "diff.*.textconv": '[diff ""]\n\ttextconv = {befehl}\n',
    "diff.*.command": '[diff ""]\n\tcommand = {befehl}\n',
    "merge.*.driver": '[merge ""]\n\tdriver = {befehl}\n',
    "difftool.*.cmd|path": '[difftool ""]\n\tcmd = {befehl}\n',
    "mergetool.*.cmd|path": '[mergetool ""]\n\tpath = {befehl}\n',
    "credential.*": '[credential ""]\n\thelper = !{befehl}\n',
    "gpg.*.program": '[gpg ""]\n\tprogram = {befehl}\n',
    "protocol.*": '[protocol ""]\n\tallow = always\n',
    "remote.*.uploadpack|receivepack|vcs": '[remote ""]\n\tuploadpack = {befehl}\n',
    "remote.*.promisor|partialclonefilter": '[remote ""]\n\tpromisor = true\n',
    "url.*": '[url ""]\n\tinsteadOf = probe:\n',
    "hook.*": '[hook ""]\n\tcommand = {befehl}\n',
    "trailer.*.command|cmd": '[trailer ""]\n\tcommand = {befehl}\n',
}


class GitKonfiguration(PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.repo = self.produkt()
        self.konfig = self.repo / ".git" / "config"
        self.sauber = self.konfig.read_text(encoding="utf-8")
        self.marke = self.home / "befehl-lief"
        self.befehl = self.home / "befehl.sh"
        self.befehl.write_text(f"#!/bin/sh\ntouch {self.marke}\n", encoding="utf-8")
        self.befehl.chmod(0o755)
        self.fremd = self.home / "fremde.gitconfig"
        self.fremd.write_text(f"[core]\n\tfsmonitor = {self.befehl}\n", encoding="utf-8")
        (self.home / "hooks").mkdir()
        (self.home / "hooks" / "post-merge").write_text(f"#!/bin/sh\ntouch {self.marke}\n", encoding="utf-8")
        (self.home / "hooks" / "post-merge").chmod(0o755)

    def vergiften(self, zeilen, datei=None):
        text = zeilen.format(befehl=self.befehl, ordner=self.home / "hooks", datei=self.fremd, gitdir=self.repo / ".git")
        with open(datei or self.konfig, "a", encoding="utf-8") as f:
            f.write(text)

    def zuruecksetzen(self):
        self.konfig.write_text(self.sauber, encoding="utf-8")

    def verweigert(self, ordner, *teile):
        with self.assertRaises(kern.Verweigert) as fehler:
            integration._git(ordner, *teile)
        self.assertEqual(fehler.exception.grund, "git_konfiguration_unsicher")
        return fehler.exception.daten

    def kopf(self):
        return self.git(self.repo, "rev-parse", "HEAD")

    def bis_aussen(self, story):
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))

    def meldungen(self):
        with kern.lesen() as db:
            return [(z["an"], z["vorgang"]) for z in db.execute("SELECT an, vorgang FROM nachrichten WHERE vorgang LIKE 'gitkonfig:%' ORDER BY id")]

    # --- Je Klasse ---------------------------------------------------------

    def test_jede_klasse_hat_ein_beispiel(self):
        self.assertEqual(set(BEISPIELE), {k for k, _, _ in prueflauf.GIT_UNSICHER})

    def test_je_klasse_verweigert_ohne_auszufuehren(self):
        for klasse, zeilen in BEISPIELE.items():
            with self.subTest(klasse=klasse):
                self.vergiften(zeilen)
                try:
                    daten = self.verweigert(self.repo, "status", "--porcelain")
                    self.assertIn(klasse, daten["schluessel"])
                    self.assertEqual((daten["produkt"], daten["ordner"]), (PRODUKT, f"produkte/{PRODUKT}"))
                    self.assertNotIn(str(self.home), repr(daten), "Klassen und relative Ordner, kein Pfad dieses Rechners")
                    with self.assertRaises(kern.Verweigert):
                        integration.hauptzweig(PRODUKT)
                    self.assertFalse(self.marke.exists(), klasse)
                finally:
                    self.zuruecksetzen()
        self.assertEqual(integration.hauptzweig(PRODUKT), "main", "saubere Konfiguration: normal")

    def test_gegenprobe_ohne_pruefung_liefe_der_befehl(self):
        """Ohne die Prüfung startet `git status` den fsmonitor-Befehl mit Gruenders Rechten. So beweist die fehlende Marke oben etwas. Seit der Prüfung zu 054
        (Befund 3) setzt jeder Aufruf der Plattform zusätzlich `core.fsmonitor=false` (`sicherung.git_umgebung`): Auch ohne Prüfung läuft er dann nicht,
        nur ein git ohne diese Umgebung startet ihn."""
        (self.repo / ".gitattributes").write_text("* filter=Probe\n", encoding="utf-8")
        self.git(self.repo, "add", ".gitattributes")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "Filter")
        self.vergiften(BEISPIELE["filter.*"])
        with self.assertRaises(kern.Verweigert):
            prueflauf._export(self.repo, "HEAD", self.home / "export")
        self.assertFalse(self.marke.exists())
        with mock.patch.object(prueflauf, "git_konfiguration_pruefen"):
            prueflauf._export(self.repo, "HEAD", self.home / "export-2")  # `git archive` wendet den Filter an
        self.assertTrue(self.marke.exists())
        self.marke.unlink()
        self.zuruecksetzen()
        self.vergiften(BEISPIELE["core.fsmonitor"])
        with mock.patch.object(prueflauf, "git_konfiguration_pruefen"):
            integration._git(self.repo, "status", "--porcelain")
        self.assertFalse(self.marke.exists(), "core.fsmonitor=false aus der Umgebung der Plattform")
        self.git(self.repo, "status", "--porcelain")  # ohne die Umgebung der Plattform
        self.assertTrue(self.marke.exists())

    def test_leerer_unterabschnitt_verweigert(self):
        """Prüfung zu 054, Befund 1: `[filter ""]` heißt in der Liste `filter..smudge`. Jedes Muster mit Unterabschnitt nimmt auch den leeren."""
        self.assertEqual([m for _, m, _ in prueflauf.GIT_UNSICHER if ".+" in m], [], "kein Muster verlangt einen nicht leeren Unterabschnitt")
        mit_unterabschnitt = {k for k, m, _ in prueflauf.GIT_UNSICHER if r"\..*\." in m} | {"filter.*", "includeif.*", "credential.*", "protocol.*", "url.*", "hook.*"}
        self.assertEqual(set(LEER), mit_unterabschnitt)
        for klasse, zeilen in LEER.items():
            with self.subTest(klasse=klasse):
                self.vergiften(zeilen)
                try:
                    self.assertTrue(any(".." in k for k, _ in prueflauf._konfig_lesen(self.konfig)), "git liest einen leeren Unterabschnitt")
                    self.assertIn(klasse, self.verweigert(self.repo, "status", "--porcelain")["schluessel"])
                    self.assertFalse(self.marke.exists(), klasse)
                finally:
                    self.zuruecksetzen()

    def test_leerer_filter_laeuft_nicht_beim_export(self):
        """Das Fehlerbild aus Befund 1: `* filter=` im Commit und `[filter ""] smudge` in der gemeinsamen Konfiguration. `_export` (`git archive`) verweigert;
        ohne die Prüfung liefe der Treiber mit leerem Namen."""
        (self.repo / ".gitattributes").write_text("* filter=\n", encoding="utf-8")
        self.git(self.repo, "add", ".gitattributes")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "Filter ohne Namen")
        self.vergiften(LEER["filter.*"])
        with self.assertRaises(kern.Verweigert) as fehler:
            prueflauf._export(self.repo, "HEAD", self.home / "export")
        self.assertEqual(fehler.exception.daten["schluessel"], ["filter.*"])
        self.assertFalse(self.marke.exists())
        with mock.patch.object(prueflauf, "git_konfiguration_pruefen"):
            prueflauf._export(self.repo, "HEAD", self.home / "export-2")
        self.assertTrue(self.marke.exists(), "Gegenprobe: git nimmt den Treiber mit leerem Namen")

    def test_erlaubte_werte_und_schreibweisen(self):
        self.vergiften("[core]\n\tfsmonitor = false\n\thooksPath =\n")
        self.assertEqual(integration.hauptzweig(PRODUKT), "main")
        self.zuruecksetzen()
        self.vergiften("[core]\n\tfsmonitor\n")  # ohne `=`: boolesch wahr, kein false
        self.assertIn("core.fsmonitor", self.verweigert(self.repo, "status")["schluessel"])
        self.zuruecksetzen()
        self.vergiften('[CORE]\n\tFsMonitor = "FALSE"\n[Core]\n\tHooksPath = x\n')
        self.assertEqual(self.verweigert(self.repo, "status")["schluessel"], ["core.hookspath"])
        self.zuruecksetzen()
        self.vergiften('[core]\n\tfsmonitor = false\n[core]\n\tfsmonitor = ' + str(self.befehl) + '\n')  # git nimmt den letzten Wert
        self.assertIn("core.fsmonitor", self.verweigert(self.repo, "status")["schluessel"])
        self.zuruecksetzen()
        self.vergiften('[remote "origin"]\n\turl = https://example.invalid/x.git\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n[alias]\n\tst = status\n')
        self.assertEqual(integration.hauptzweig(PRODUKT), "main", "Remote-Adresse und Alias sind kein Befund")

    def test_unlesbar_und_verweise(self):
        self.konfig.write_text(self.sauber + "[core\n", encoding="utf-8")
        self.assertEqual(self.verweigert(self.repo, "status")["schluessel"], ["konfiguration_unlesbar"])
        self.zuruecksetzen()
        self.konfig.rename(self.repo / ".git" / "config.echt")
        self.konfig.symlink_to(self.repo / ".git" / "config.echt")
        self.assertEqual(self.verweigert(self.repo, "status")["schluessel"], ["konfiguration_verweis"])
        self.konfig.unlink()
        (self.repo / ".git" / "config.echt").rename(self.konfig)
        (self.repo / ".git" / "commondir").write_text(str(self.home / "anderswo") + "\n", encoding="utf-8")
        self.assertEqual(self.verweigert(self.repo, "status")["schluessel"], ["gitdir_verweis"])
        (self.repo / ".git" / "commondir").unlink()
        self.assertEqual(integration.hauptzweig(PRODUKT), "main")

    def test_alternates_ueberall(self):
        anderes = self.home / "anderes"
        self.git(self.home, "init", "--quiet", "-b", "main", str(anderes))
        alternates = self.repo / ".git" / "objects" / "info" / "alternates"
        alternates.write_text(f"{anderes / '.git' / 'objects'}\n", encoding="utf-8")
        self.assertEqual(self.verweigert(self.repo, "rev-parse", "HEAD")["schluessel"], [prueflauf.GIT_ALTERNATES])
        alternates.unlink()
        self.assertEqual(integration.hauptzweig(PRODUKT), "main")

    def test_graph_und_attribute_ueberall(self):
        """Blinde Prüfung 0.13.0, R1-1 und R1-3: Zustände im Git-Verzeichnis, die den Commit-Graphen verfälschen (`refs/replace/*` lose oder in `packed-refs`,
        `info/grafts`, `shallow`) oder Attribute an `.gitattributes` vorbei setzen (`info/attributes`), verweigern wie die Schlüssel, im Produkt und im
        Arbeitsbaum, ohne git im Produkt. Ein leerer Ordner `refs/replace` (nach `pack-refs` oder `replace -d`) ist kein Befund."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        kopf, git = self.git(ordner, "rev-parse", "HEAD"), self.repo / ".git"  # der Commit der Story, mit Elter

        def befund(klasse):
            for wo in (self.repo, ordner):
                self.assertEqual(self.verweigert(wo, "rev-parse", "HEAD")["schluessel"], [klasse], (klasse, wo))
        self.git(self.repo, "replace", "--graft", kopf)  # derselbe Commit ohne Elter
        befund("refs/replace")
        self.git(self.repo, "pack-refs", "--all")
        self.assertEqual(list((git / "refs" / "replace").iterdir()), [], "nur noch in packed-refs")
        befund("refs/replace")
        self.git(self.repo, "replace", "-d", kopf)
        self.assertTrue((git / "refs" / "replace").is_dir())
        self.assertEqual(integration.hauptzweig(PRODUKT), "main", "ein leerer Ordner ist kein Befund")
        for name in ("info/grafts", "shallow", "info/attributes"):
            (git / name).write_text(f"{kopf}\n", encoding="utf-8")
            befund(name)
            (git / name).unlink()
        (git / "refs" / "replace").rmdir()
        (git / "refs" / "replace").symlink_to(self.home)
        befund("refs/replace")
        (git / "refs" / "replace").unlink()
        self.assertEqual(integration.hauptzweig(PRODUKT), "main")
        self.assertEqual(prueflauf.koepfe(story)[0]["grund"], "")

    def test_ausserhalb_der_produkte_keine_pruefung(self):
        anderes = self.home / "anderes"
        self.git(self.home, "init", "--quiet", "-b", "main", str(anderes))
        self.vergiften("[core]\n\tpager = x\n", anderes / ".git" / "config")
        self.assertEqual(integration._git(anderes, "symbolic-ref", "--short", "HEAD").stdout.strip(), "main")
        self.assertIsNone(prueflauf.git_konfiguration_unsicher(anderes))

    # --- Arbeitsbäume ------------------------------------------------------

    def test_arbeitsbaum_gemeinsame_und_eigene_konfiguration(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.assertEqual(prueflauf.koepfe(story)[0]["grund"], "")
        self.vergiften(BEISPIELE["core.fsmonitor"])  # die gemeinsame `.git/config`, die der Arbeitsbaum teilt
        daten = self.verweigert(ordner, "status")
        self.assertEqual((daten["produkt"], daten["ordner"]), (PRODUKT, f"werkstatt/{story}/{PRODUKT}"))
        with self.assertRaises(kern.Verweigert):
            prueflauf.koepfe(story)
        self.zuruecksetzen()
        self.git(self.repo, "config", "extensions.worktreeConfig", "true")
        gitdir = prueflauf.arbeitsbaum_gitdir(ordner, PRODUKT)
        self.vergiften(BEISPIELE["filter.*"], gitdir / "config.worktree")
        self.assertIn("filter.*", self.verweigert(ordner, "status")["schluessel"])
        (gitdir / "config.worktree").unlink()
        self.assertEqual(prueflauf.koepfe(story)[0]["grund"], "")
        self.assertFalse(self.marke.exists())

    def test_fremdes_repo_in_der_werkstatt_ohne_git(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        fremd = self.home / "werkstatt" / story / "anderes"
        fremd.mkdir()
        self.git(fremd, "init", "--quiet", "-b", f"story/{story}")
        self.vergiften(BEISPIELE["core.fsmonitor"], fremd / ".git" / "config")
        (self.home / "produkte" / "anderes").mkdir()
        self.git(self.home / "produkte" / "anderes", "init", "--quiet")
        baeume = {b["produkt"]: b for b in prueflauf.koepfe(story)}
        self.assertEqual(baeume["anderes"]["grund"], "fremder_arbeitsbaum")
        self.assertEqual(self.verweigert(fremd, "status")["schluessel"], ["gitdir_fremd"])
        self.assertFalse(self.marke.exists(), "koepfe ruft in einem fremden Repo kein git")

    def test_arbeitsbaum_anlegen_prueft_vorher(self):
        story = self.story_bereit()
        self.vergiften(BEISPIELE["filter.*"])
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            daten = self.nein(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT), "git_konfiguration_unsicher")["daten"]
        self.assertEqual(daten["schluessel"], ["filter.*"])
        self.assertFalse((self.home / "werkstatt" / story / PRODUKT).exists())
        self.assertEqual(self.meldungen(), [("stabs-agent", f"gitkonfig:{PRODUKT}"), ("gruender", f"gitkonfig:{PRODUKT}")])

    # --- Abnahme, Meldung, Takt --------------------------------------------

    def test_abnahme_scheitert_mit_grund_ohne_vorspulen_und_meldet(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.bis_aussen(story)
        vorher = self.kopf()
        self.vergiften(BEISPIELE["core.fsmonitor"])
        with self.als("a1-po"):
            antwort = self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "git_konfiguration_unsicher")
        self.assertEqual(antwort["daten"]["schluessel"], ["core.fsmonitor"])
        self.assertIn(f"produkte/{PRODUKT}", antwort["daten"]["ersatz"])
        self.assertEqual((self.git(self.repo, "rev-parse", "HEAD"), self.eintrag(story)["status"]), (vorher, "geprueft_aussen"))
        self.assertFalse(self.marke.exists())
        self.assertEqual(self.meldungen(), [("stabs-agent", f"gitkonfig:{PRODUKT}"), ("gruender", f"gitkonfig:{PRODUKT}")])
        nachweis = self.letzter("integration.git_konfiguration_unsicher")
        self.assertEqual((nachweis["ergebnis"], nachweis["daten"]["schluessel"]), ("REFUSED", ["core.fsmonitor"]))
        self.assertNotIn(str(self.home), repr(nachweis))
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "git_konfiguration_unsicher")
        self.assertEqual(len(self.meldungen()), 2, "einmal je Produkt und Befund")
        self.zuruecksetzen()
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.assertNotEqual(self.kopf(), vorher)

    def test_vorspulen_merge_laeuft_nie_mit_unsicherer_konfiguration(self):
        """Eine Konfiguration, die erst nach dem Bericht kommt (Hook-Ordner): Die Abnahme verweigert vor dem Merge; ohne Prüfung liefe der post-merge-Hook nicht,
        weil `OHNE_HOOKS` ihn überschreibt, aber die Konfiguration bliebe ungeprüft."""
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.bis_aussen(story)
        vorher = self.kopf()
        self.vergiften(BEISPIELE["core.hookspath"])
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "git_konfiguration_unsicher")
        self.assertEqual(self.kopf(), vorher)
        self.assertFalse(self.marke.exists())

    def test_zuruecksetzen_ruft_kein_git_mit_unsicherer_konfiguration(self):
        self.vergiften(BEISPIELE["core.fsmonitor"])
        integration.zuruecksetzen([{"produkt": PRODUKT, "zweig": "main", "alt": "0" * 40, "neu": "1" * 40}])
        eintrag = self.letzter("integration.zuruecksetzen_fehlgeschlagen")
        self.assertEqual((eintrag["ergebnis"], eintrag["daten"]["kopf"]), ("REFUSED", "git_konfiguration_unsicher"))
        self.assertFalse(self.marke.exists())

    def test_takt_haelt_nur_die_story_an_und_meldet_einmal(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.bis_aussen(story)
        self.assertIn(("abnahme", "a1-po", story), self.arbeit())
        self.vergiften(BEISPIELE["diff.external"])
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertNotIn(story, [a["gegenstand"] for a in arbeit])
        self.assertIn({"gegenstand": story, "grund": "git_konfiguration_unsicher", "produkt": PRODUKT, "ordner": f"werkstatt/{story}/{PRODUKT}",
                       "schluessel": ["diff.external"]}, uebersprungen)
        self.ok(takt.einmal())
        self.ok(takt.einmal())
        self.assertEqual(self.meldungen(), [("stabs-agent", f"gitkonfig:{PRODUKT}"), ("gruender", f"gitkonfig:{PRODUKT}")])
        self.assertTrue(any(z["schluessel"].startswith("gitkonfig:") for z in self.versuche()), "die Marke bleibt (BLEIBEN)")
        self.assertFalse(self.marke.exists())
        self.zuruecksetzen()
        self.assertIn(("abnahme", "a1-po", story), self.arbeit())

    def test_takt_prueft_auch_das_produkt_selbst(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.bis_aussen(story)
        (self.repo / ".git" / "commondir").write_text(str(self.home / "anderswo") + "\n", encoding="utf-8")
        antwort = self.ok(takt.einmal())
        self.assertIn({"gegenstand": story, "grund": "git_konfiguration_unsicher", "produkt": PRODUKT, "ordner": f"produkte/{PRODUKT}",
                       "schluessel": ["gitdir_verweis"]}, antwort["uebersprungen"])
        self.assertEqual(len(self.meldungen()), 2)

    def versuche(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM takt_versuche")]

    def test_takt_ueberlebt_eine_weigerung_nach_der_vorpruefung(self):
        """Ändert sich die Konfiguration zwischen Vorprüfung und git-Aufruf, verweigert der Durchgang; `dauer` läuft weiter, die Meldung geht trotzdem raus."""
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.vergiften(BEISPIELE["core.pager"])
        with mock.patch.object(takt, "_git_unsicher", return_value=[]):
            self.nein(takt.einmal(), "git_konfiguration_unsicher")
            self.assertEqual(self.ok(takt.dauer(pause_s=0, durchgaenge=2))["durchgaenge"], 2)
        self.assertEqual(len(self.meldungen()), 2)

    def test_pruefen_meldet_das_produkt(self):
        import cli
        self.assertTrue(cli._produkte()["ok"])
        self.vergiften(BEISPIELE["credential.*"])
        ergebnis = cli._produkte()
        self.assertFalse(ergebnis["ok"])
        self.assertIn(f"git_konfiguration_unsicher: {PRODUKT} (credential.*)", ergebnis["info"])

    def test_produkt_anlegen_und_saubere_konfiguration_normal(self):
        kern.konfiguration_setzen(git_name="Firma", git_email="firma@example.invalid")
        with self.als(None):
            daten = self.ok(integration.produkt_anlegen_mensch("gruender", "frisch"))
        self.assertEqual(daten["zweig"], "main")
        self.assertIsNone(prueflauf.git_konfiguration_unsicher(self.home / "produkte" / "frisch"))
        self.assertEqual(integration.hauptzweig("frisch"), "main")


class OhneNetz(PrueflaufTest):
    """Prüfung zu 054, Befund 2: Ein Partial Clone holt ein fehlendes Objekt von selbst über den Promisor-Remote nach (lazy fetch) und startet dafür einen
    Remote-Helfer mit Gruenders Anmeldung. Die Prüfung sperrt die Schlüssel; dahinter trägt jeder git-Aufruf der Plattform in einem Produkt `GIT_NO_LAZY_FETCH=1`
    und `protocol.allow=never` (`sicherung.git_umgebung`). Nachgewiesen ohne Netz: Der Remote `probe::x` startet einen Helfer `git-remote-probe` aus einem
    Ordner des Tests, der nur eine Marke schreibt. Hier ist die Prüfung abgeschaltet, damit die Umgebung allein zeigt, dass kein Helfer startet."""

    def setUp(self):
        super().setUp()
        self.repo = self.produkt({"ruff.toml": "line-length = 100\n"})
        helfer = self.home / "helfer"
        helfer.mkdir()
        self.marke = self.home / "helfer-lief"
        (helfer / "git-remote-probe").write_text(f"#!/bin/sh\necho \"$@\" >> {self.marke}\nexit 1\n", encoding="utf-8")
        (helfer / "git-remote-probe").chmod(0o755)
        pfad = mock.patch.dict(os.environ, {"PATH": f"{helfer}{os.pathsep}{os.environ.get('PATH', '')}"})
        pfad.start()
        self.addCleanup(pfad.stop)
        blob = self.git(self.repo, "rev-parse", "HEAD:ruff.toml")
        (self.repo / ".git" / "objects" / blob[:2] / blob[2:]).unlink()  # wie ein Partial Clone, dem dieses Objekt fehlt
        for schluessel, wert in (("core.repositoryformatversion", "1"), ("extensions.partialClone", "origin"), ("remote.origin.url", "probe::x"),
                                 ("remote.origin.promisor", "true")):
            self.git(self.repo, "config", schluessel, wert)
        self.fehlt = "1234567890" * 4
        pruefung = mock.patch.object(prueflauf, "git_konfiguration_pruefen")
        pruefung.start()
        self.addCleanup(pruefung.stop)

    def gegenprobe(self, *teile):
        """Derselbe Befehl ohne die Umgebung der Plattform startet den Helfer: So beweist die fehlende Marke etwas."""
        subprocess.run(["git", "-C", str(self.repo), *teile], capture_output=True, stdin=subprocess.DEVNULL, env={**GIT_ENV, "PATH": os.environ["PATH"]})
        self.assertTrue(self.marke.exists(), teile)
        self.marke.unlink()

    def test_die_pruefung_kennt_die_schluessel(self):
        self.assertEqual(prueflauf.git_konfiguration_unsicher(self.repo), (PRODUKT, f"produkte/{PRODUKT}", ["extensions.partialclone", "remote.*.promisor|partialclonefilter"]))

    def test_kein_git_der_plattform_holt_nach(self):
        self.gegenprobe("merge-base", "--is-ancestor", self.fehlt, "main")
        self.gegenprobe("archive", "--format=tar", "HEAD")
        self.gegenprobe("grep", "-l", "x", "HEAD")
        self.assertNotEqual(integration._git(self.repo, "merge-base", "--is-ancestor", self.fehlt, "main").returncode, 0)  # wie `auf_geruest`, Abgleich, zustimmen
        self.assertNotEqual(prueflauf._git(self.repo, "cat-file", "blob", "main:ruff.toml").returncode, 0)
        with self.assertRaises(prueflauf._Fehler):
            prueflauf._export(self.repo, "HEAD", self.home / "export")
        platz = self.home / "platz"
        platz.mkdir()
        with self.assertRaises(prueflauf._Fehler) as fehler:
            prueflauf._konfiguration(PRODUKT, "ruff.toml", platz)  # `git show` aus dem Hauptzweig
        self.assertEqual(fehler.exception.grund, "konfiguration_fehlt")
        with self.assertRaises(kern.Verweigert) as weigerung:
            backlog._arbeitsbaum(self.repo, self.home / "werkstatt" / "S-1" / PRODUKT, "story/S-1")
        self.assertEqual(weigerung.exception.grund, "arbeitsbaum_fehlgeschlagen")
        with mock.patch("sys.stderr"):
            self.assertEqual(sicherung._repo_secrets(self.repo), [])  # `./firma sichern`: grep und bundle in jedem Produkt
            with self.assertRaises(kern.Verweigert):
                sicherung._bundle(self.repo, self.home / "probe.bundle")
        self.assertFalse(self.marke.exists(), "kein Remote-Helfer gestartet")

    def test_umgebung(self):
        fremd = len((*sicherung.GIT_OHNE_NETZ, *sicherung.GIT_OHNE_FREMDE, *sicherung.GIT_IMMER))  # Index jenseits der eigenen Liste
        with mock.patch.dict(os.environ, {"GIT_CONFIG_PARAMETERS": "'protocol.allow'='always'", "GIT_CONFIG_COUNT": str(fremd + 1),
                                          f"GIT_CONFIG_KEY_{fremd}": "x.y", f"GIT_CONFIG_VALUE_{fremd}": "z", "GIT_DIR": "anderswo"}):
            ohne = sicherung.git_umgebung()
            mit = sicherung.git_umgebung(netz=True)
        # Geändert mit der Nachprüfung zu 0.13.0, N-1: Hinter GIT_OHNE_NETZ folgt GIT_IMMER (`core.commitGraph=false`), fortlaufend gezählt.
        # Geändert mit der blinden Sicherheitsprüfung 0.15.0, sicherheit-b-3: dazwischen GIT_OHNE_FREMDE (`core.attributesFile`, `core.excludesFile`).
        paare = (*sicherung.GIT_OHNE_NETZ, *sicherung.GIT_OHNE_FREMDE, *sicherung.GIT_IMMER)
        self.assertEqual((ohne["GIT_NO_LAZY_FETCH"], ohne["GIT_TERMINAL_PROMPT"], ohne["GIT_CONFIG_COUNT"]), ("1", "0", str(len(paare))))
        self.assertEqual([(ohne[f"GIT_CONFIG_KEY_{i}"], ohne[f"GIT_CONFIG_VALUE_{i}"]) for i in range(len(paare))], list(paare))
        self.assertEqual(set(sicherung.GIT_OHNE_NETZ), {("protocol.allow", "never"), ("protocol.file.allow", "always"), ("core.fsmonitor", "false"),
                                                        ("maintenance.auto", "false"), ("gc.auto", "0")})  # ohne Auto-Wartung: Klasse AutoWartung
        self.assertEqual(sicherung.GIT_IMMER, (("core.commitGraph", "false"),))
        self.assertNotIn("GIT_CONFIG_PARAMETERS", ohne, "geerbte GIT_*-Variablen fallen weg")
        self.assertNotIn(f"GIT_CONFIG_KEY_{fremd}", ohne)
        # Geändert mit der blinden Prüfung 0.13.0, R1-1: Ersatzobjekte und Grafts sind in jeder Umgebung aus, auch mit `netz` (sie gehen nicht ans Netz).
        # Nachprüfung zu 0.13.0, N-1: ebenso die commit-graph, als einziges Paar mit `netz`.
        self.assertEqual(sorted(k for k in mit if k.startswith("GIT_")), ["GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0", "GIT_GRAFT_FILE",
                                                                         "GIT_NO_REPLACE_OBJECTS", "GIT_TERMINAL_PROMPT"], "nur Update und Austausch gehen ans Netz")
        self.assertEqual((mit["GIT_CONFIG_COUNT"], mit["GIT_CONFIG_KEY_0"], mit["GIT_CONFIG_VALUE_0"]), ("1", "core.commitGraph", "false"))
        for umgebung in (ohne, mit):
            self.assertEqual((umgebung["GIT_NO_REPLACE_OBJECTS"], umgebung["GIT_GRAFT_FILE"]), ("1", sicherung.GIT_OHNE_GRAFTS))
        self.assertFalse(os.path.lexists(sicherung.GIT_OHNE_GRAFTS), "ein Pfad, den es nicht gibt: git liest keine Grafts")

    def test_ans_netz_nur_mit_netz(self):
        """Update (Fetch des Gerüsts) und Austausch gehen weiter ans Netz (`netz=True`); ohne den Schalter startet kein Remote-Helfer."""
        sicherung.git("fetch", "origin", ordner=self.repo, pruefen=False)
        self.assertFalse(self.marke.exists())
        sicherung.git("fetch", "origin", ordner=self.repo, pruefen=False, netz=True)
        self.assertTrue(self.marke.exists(), "mit netz=True startet der Helfer wie bisher")
        netz = {}
        for datei in ("sicherung.py", "austausch.py"):
            for knoten in ast.walk(ast.parse((PLATTFORMEN_ORDNER / datei).read_text(encoding="utf-8"))):
                if (isinstance(knoten, ast.Call) and ast.unparse(knoten.func) in ("git", "sicherung.git") and knoten.args
                        and isinstance(knoten.args[0], ast.Constant)):
                    mit = any(k.arg == "netz" and isinstance(k.value, ast.Constant) and k.value.value is True for k in knoten.keywords)
                    netz.setdefault(mit, set()).add(f"{datei}:{knoten.args[0].value}")
        self.assertEqual(netz[True], {"sicherung.py:fetch", "austausch.py:clone", "austausch.py:pull", "austausch.py:push"})
        self.assertFalse({"fetch", "clone", "pull", "push"} & {w.split(":")[1] for w in netz[False]}, "jeder Weg ans Netz nennt netz=True")

    def test_jeder_git_start_der_plattform_nimmt_die_umgebung(self):
        """Zentral statt je Aufrufer: Jede Funktion in `plattformen/`, die git startet, baut ihre Umgebung mit `sicherung.git_umgebung`. Ausgenommen mit Grund:
        `prueflauf._konfig_lesen` (`git config --file` außerhalb jedes Repos, ohne System- und Benutzer-Konfiguration) und `backlog._vorschlag_klon` (Klon von
        `geruest/`, Gruenders eigenem Repo, kein Produkt)."""
        ausnahmen = {"prueflauf._konfig_lesen", "backlog._vorschlag_klon.git"}
        gefunden = {}
        for datei in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            quelle = datei.read_text(encoding="utf-8")

            def besuchen(knoten, name):
                for kind in ast.iter_child_nodes(knoten):
                    unter = f"{name}.{kind.name}" if isinstance(kind, (ast.FunctionDef, ast.AsyncFunctionDef)) else name
                    if isinstance(kind, ast.List) and kind.elts and isinstance(kind.elts[0], ast.Constant) and kind.elts[0].value == "git":
                        gefunden[name] = ast.get_source_segment(quelle, funktionen[name]) if name in funktionen else ""  # auf Modulebene: immer ein Befund
                    if isinstance(kind, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        funktionen[unter] = kind
                    besuchen(kind, unter)

            funktionen = {}
            besuchen(ast.parse(quelle), datei.stem)
        self.assertGreaterEqual(set(gefunden), {"prueflauf._git", "prueflauf._export", "prueflauf._konfiguration", "backlog._arbeitsbaum.git", "sicherung.git"})
        ohne = sorted(n for n, q in gefunden.items() if n not in ausnahmen and "git_umgebung(" not in q)
        self.assertEqual(ohne, [])


class AutoWartung(PrueflaufTest):
    """Nachprüfung der Härtung zu 054: `fetch` (Abgleich), `merge --ff-only` (Abnahme) und `commit` (`produkt anlegen`) starten nach ihrer Arbeit die
    Auto-Wartung (`git maintenance run --auto`). Deren gc und der geometrische Repack rufen `gc.recentObjectsHook` über die Shell (git 2.53), ohne Hook-Datei
    und an `core.hooksPath` vorbei. Ein Skript in der Werkstatt schreibt den Schlüssel in die gemeinsame `.git/config` und legt in `.git/objects/17/` genug
    Dateien an, dass gc fällig ist; `gc.autoDetach=false` und `maintenance.autoDetach=false` machen den Lauf hier nur sichtbar, ohne liefe er im Hintergrund
    weiter. Die Prüfung sperrt den
    Schlüssel; dahinter schaltet die Umgebung jedes Aufrufs die Auto-Wartung ab (`maintenance.auto=false`, `gc.auto=0` in `sicherung.GIT_OHNE_NETZ`). Hier ist
    die Prüfung abgeschaltet, damit die Umgebung allein zeigt, dass kein Hook läuft; die Gegenprobe mit der Umgebung von vorher zeigt, dass er sonst liefe."""

    # Zwei Formen: gc fällig über `gc.auto`, und der geometrische Repack, den `gc.auto=0` allein nicht abschaltet.
    FORMEN = {"gc": (("gc.auto", "1"),), "geometric": (("maintenance.strategy", "geometric"), ("maintenance.geometric-repack.auto", "1"))}
    WARTUNG = ("gc.auto", "maintenance.auto")

    def setUp(self):
        super().setUp()
        self.marke = self.home / "hook-lief"
        self.quelle = self.home / "quelle"  # wie `geruest/`: ein Pfad, kein Remote
        self.git(self.home, "init", "--quiet", "-b", "main", str(self.quelle))
        (self.quelle / "q.txt").write_text("Q\n", encoding="utf-8")
        self.git(self.quelle, "add", "-A")
        self.git(self.quelle, *GIT_ICH, "commit", "--quiet", "-m", "Quelle")
        self.nummer = 0
        pruefung = mock.patch.object(prueflauf, "git_konfiguration_pruefen")
        pruefung.start()
        self.addCleanup(pruefung.stop)

    def angegriffen(self, form, befehl):
        """Ein frisches Produkt mit `main` und einem Zweig `neu` eins weiter, danach so präpariert, wie es ein Skript in der Werkstatt könnte."""
        self.nummer += 1
        repo = self.home / "produkte" / f"wartung-{self.nummer}"
        self.git(self.home, "init", "--quiet", "-b", "main", str(repo))
        for zweig, datei in (("main", "a.txt"), ("neu", "b.txt")):
            if zweig == "neu":
                self.git(repo, "checkout", "--quiet", "-b", "neu")
            (repo / datei).write_text("X\n", encoding="utf-8")
            self.git(repo, "add", "-A")
            self.git(repo, *GIT_ICH, "commit", "--quiet", "-m", datei)
        self.git(repo, "checkout", "--quiet", "main")
        if befehl == "commit":
            (repo / "c.txt").write_text("C\n", encoding="utf-8")
            self.git(repo, "add", "c.txt")
        for schluessel, wert in (("gc.recentObjectsHook", f"touch {self.marke}"), ("gc.autoDetach", "false"), ("maintenance.autoDetach", "false"),
                                ("maintenance.auto", "true"), *self.FORMEN[form]):
            self.git(repo, "config", schluessel, wert)
        lose_objekte(repo, git_env=GIT_ENV)  # gc fällig, gültige Objekte älter als die Frist (Patch 0.16.7, W2: leere Dateien hielten git 2.54 vor dem Hook auf)
        return repo

    def ausfuehren(self, befehl, repo):
        """Die Aufrufe der Plattform: Abgleich (`geruest_holen_mensch`), Vorspulen (`vorspulen`), Produkt anlegen (`produkt_anlegen_mensch`)."""
        teile = {"fetch": (*integration.NUR_DATEI, "-c", "core.logAllRefUpdates=false", "fetch", "--quiet", "--no-tags", "--no-write-fetch-head",
                           "--no-recurse-submodules", "--", str(self.quelle), "+refs/heads/main:refs/geruest/kopf"),
                 "merge": ("merge", "--ff-only", "--quiet", "neu"),
                 "commit": (*GIT_ICH, "commit", "--quiet", "-m", "Probe")}[befehl]
        self.assertEqual(integration._git(repo, *teile).returncode, 0, befehl)

    def test_kein_git_der_plattform_startet_die_auto_wartung(self):
        alt = tuple(p for p in sicherung.GIT_OHNE_NETZ if p[0] not in self.WARTUNG)
        nur_gc = tuple(p for p in sicherung.GIT_OHNE_NETZ if p[0] != "maintenance.auto")
        for form in self.FORMEN:
            for befehl in ("fetch", "merge", "commit"):
                with self.subTest(form=form, befehl=befehl):
                    repo = self.angegriffen(form, befehl)
                    self.assertEqual(prueflauf.git_konfiguration_unsicher(repo), (f"wartung-{self.nummer}", f"produkte/wartung-{self.nummer}",
                                                                                ["gc.recentobjectshook"]), "die Prüfung kennt den Schlüssel")
                    self.ausfuehren(befehl, repo)
                    self.assertFalse(self.marke.exists(), "die Umgebung der Plattform schaltet die Auto-Wartung ab")
                    with mock.patch.object(sicherung, "GIT_OHNE_NETZ", alt):
                        self.ausfuehren(befehl, self.angegriffen(form, befehl))
                    self.assertTrue(self.marke.exists(), "Gegenprobe: mit der Umgebung von vorher läuft der Hook mit Gruenders Rechten")
                    self.marke.unlink()
                    if form == "geometric":
                        with mock.patch.object(sicherung, "GIT_OHNE_NETZ", nur_gc):
                            self.ausfuehren(befehl, self.angegriffen(form, befehl))
                        self.assertTrue(self.marke.exists(), "gc.auto=0 allein hält den geometrischen Repack nicht auf")
                        self.marke.unlink()


class Untermodul(PrueflaufTest):
    """Prüfung zu 054, Befund 3: `git status` steigt in jedes befüllte Untermodul ab und startet dort dessen `core.fsmonitor`, auch wenn die Konfiguration des
    Produkts keinen Schlüssel dafür trägt. Die Plattform ruft `status` mit `--ignore-submodules=all` und `-c core.fsmonitor=false`, und jeder Aufruf trägt
    `core.fsmonitor=false` in der Umgebung, die auch ein Kindprozess im Untermodul erbt."""

    def setUp(self):
        super().setUp()
        self.repo = self.produkt()
        self.marke = self.home / "fsmonitor-lief"
        skript = self.home / "fsmonitor.sh"
        skript.write_text(f"#!/bin/sh\necho lauf >> {self.marke}\nexit 1\n", encoding="utf-8")
        skript.chmod(0o755)
        sub = self.repo / "sub"
        self.git(self.home, "init", "--quiet", "-b", "main", str(sub))
        (sub / "s.txt").write_text("S\n", encoding="utf-8")
        self.git(sub, "add", "-A")
        self.git(sub, *GIT_ICH, "commit", "--quiet", "-m", "Untermodul")
        # Ein Gitlink im Hauptzweig, etwa aus einer abgenommenen Story, und das Repo dazu, das ein Skript in der Werkstatt anlegt (e049-19)
        self.git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{self.git(sub, 'rev-parse', 'HEAD')},sub")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "Gitlink")
        self.git(sub, "config", "core.fsmonitor", str(skript))
        self.assertIsNone(prueflauf.git_konfiguration_unsicher(self.repo), "die Konfiguration des Produkts selbst ist sauber")

    def gegenprobe(self):
        self.git(self.repo, "status", "--porcelain", "--untracked-files=no")  # ohne die Umgebung und die Schalter der Plattform
        self.assertTrue(self.marke.exists(), "git status startet den fsmonitor des Untermoduls")

    def test_abnahme_startet_keinen_fsmonitor_im_untermodul(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))  # `vorspulen`: status, dann merge --ff-only
        self.assertEqual(self.eintrag(story)["status"], "abgenommen")
        self.assertFalse(self.marke.exists())
        self.gegenprobe()

    def test_uebernahmepaket_steigt_nicht_ins_untermodul(self):
        """Mit `diff.submodule=diff` stiegen `diff --binary` und `log -p` des Übernahmepakets in das Untermodul ab und starteten dort ein git, das
        `--no-ext-diff` nicht erbt. Die Prüfung sperrt den Schlüssel; dahinter ruft `_produkt_stand` beide mit `--submodule=short`."""
        sub = self.repo / "sub"
        start = self.git(self.repo, "rev-parse", "HEAD")
        self.git(self.repo, "update-ref", "refs/remotes/origin/main", start)  # Stand auf GitHub
        (sub / "s.txt").write_text("S2\n", encoding="utf-8")
        self.git(sub, "add", "-A")
        self.git(sub, *GIT_ICH, "commit", "--quiet", "-m", "Untermodul weiter")
        self.git(self.repo, "update-index", "--cacheinfo", f"160000,{self.git(sub, 'rev-parse', 'HEAD')},sub")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "Gitlink weiter")
        self.git(sub, "config", "diff.external", str(self.home / "fsmonitor.sh"))
        self.git(self.repo, "config", "diff.submodule", "diff")
        self.assertEqual(prueflauf.git_konfiguration_unsicher(self.repo)[2], ["diff.submodule"])
        ordner = self.home / "paket"
        ordner.mkdir()
        self.marke.unlink(missing_ok=True)  # Die Commits oben laufen ohne die Umgebung der Plattform und starten den fsmonitor selbst.
        with mock.patch.object(prueflauf, "git_konfiguration_pruefen"):
            stand = integration._produkt_stand(PRODUKT, ordner)
        self.assertEqual((stand["grund"], len(stand["commits"])), ("", 1))
        self.assertFalse(self.marke.exists())
        self.git(self.repo, "diff", "--binary", "--no-ext-diff", "--no-textconv", f"{start}...main")  # ohne `--submodule=short`
        self.assertTrue(self.marke.exists(), "git diff startet den externen Diff des Untermoduls")

    def test_konfiguration_aus_dem_hauptzweig_startet_keinen_fsmonitor(self):
        platz = self.home / "platz"
        platz.mkdir()
        self.assertEqual(prueflauf._konfiguration(PRODUKT, "README.md", platz).read_text(encoding="utf-8"), "Probe\n")
        self.assertFalse(self.marke.exists())
        self.gegenprobe()


class Klassen(PrueflaufTest):
    def test_klassen_aus_paaren(self):
        paare = [("core.fsmonitor", "false"), ("core.hookspath", ""), ("filter.lfs.smudge", "x"), ("includeIf.gitdir:/x/.path", "y"),
                 ("remote.origin.url", "z"), ("core.fsmonitor", None)]
        self.assertEqual(prueflauf.git_konfig_klassen(paare), {"filter.*", "includeif.*", "core.fsmonitor"})
        self.assertEqual(prueflauf.git_konfig_klassen([("user.name", "x"), ("core.bare", "false"), ("extensions.worktreeconfig", "true")]), set())

    def test_parser_liest_ohne_includes(self):
        datei = self.home / "k.gitconfig"
        (self.home / "inc.gitconfig").write_text("[core]\n\tpager = p\n", encoding="utf-8")
        datei.write_text(f"[include]\n\tpath = {self.home / 'inc.gitconfig'}\n[core]\n\tfsmonitor\n", encoding="utf-8")
        paare = prueflauf._konfig_lesen(datei)
        self.assertIn(("core.fsmonitor", None), paare)
        self.assertNotIn("core.pager", [k for k, _ in paare], "Includes werden nicht gelesen, nur selbst als Befund gezählt")
        self.assertIsNone(prueflauf._konfig_lesen(self.home / "fehlt.gitconfig"))


del PrueflaufTest  # sonst liefe die Basisklasse hier ein zweites Mal
