# Herkunft: test_korrektur_0150_sicherheit.py (S-685: nach Version benannte Datei aufgelöst, Klassen und Methoden unverändert übernommen).
# Geprüfte Module: guard (GrepUndCatFile, EchtesGit, ConfigUndSchalter), sicherung, prueflauf, integration und werkstatt (OhneFremdeKonfiguration).
"""Blinde Sicherheitsprüfung 0.15.0, Korrektur von sicherheit-b-1, sicherheit-b-5 und sicherheit-b-3 (OFFEN.md o0150-b5).

- b-1: `git grep -O<programm>` und `--open-files-in-pager` starten ein Programm; der Guard sperrt sie in jeder Form, für jede Rolle und an jedem Ort
  (`git_startet_programm`), mit Gegenprobe an echtem git, dass die gesperrten Formen wirklich ein Programm starten.
- b-5: `git config edit` und die übrigen Unterbefehle der neuen Syntax schreiben (auch abgekürzte Optionen und gebündelte Kurzoptionen); `-c pager.*`,
  `diff.*`, `merge.*`, `core.attributesFile`, `core.excludesFile` sind gesperrt, ohne Rücksicht auf Groß- und Kleinschreibung; `cat-file --textconv` und
  `--filters` sind gesperrt.
- b-3: Jedes git der Plattform ohne Netz liest weder die globale noch die System-Konfiguration noch Attribute und Ausschlüsse außerhalb des Repos
  (`sicherung.git_umgebung`); ein Filter aus Gruenders globaler Konfiguration läuft bei `_export` (`git archive`) und `integration._git` nicht. Mit `netz`
  bleibt die Konfiguration (Credential-Helper).
"""
import os
import subprocess
from unittest import mock

from test_guard import GuardTest
from test_prueflauf import GIT_ICH, PrueflaufTest

import guard
import integration
import prueflauf
import sicherung
import werkstatt

# Formen, die ein Programm starten. `{p}` ist das Programm.
GREP_PROGRAMM = ["-O{p}", "-nO{p}", "-3O{p}", "-iwO{p}", "--open-files-in-pager={p}", "--op={p}", "--open={p}", "--open-files={p}"]
# Gesperrt, ohne dass git sie so annähme: `-O` ohne Wert (Pager aus Konfiguration oder Umgebung), mehrdeutig `--o`, nach `-e --` wieder Option.
GREP_GESPERRT = ["-O", "--o=x", "--open-files-in-pager", "-e -- -Ox", "-e x -Ox", "'a -Ox'"]
GREP_ERLAUBT = ["-n x", "-o x", "--only-matching x", "-e a --or -e b", "-e -O", "-eO", "-c x", "-l x", "-A3 x", "-C 2 x", "x -- -Opfad", "-i -w x"]
CAT_FILE_GESPERRT = ["--textconv HEAD:a", "--t HEAD:a", "--text HEAD:a", "--filters HEAD:a", "--fi HEAD:a", "--filte HEAD:a", "--path=a --textconv HEAD"]
CAT_FILE_ERLAUBT = ["-p HEAD", "-t HEAD", "-s HEAD", "-e HEAD", "--batch-check --filter=blob:none"]
C_GESPERRT = ["pager.status=x", "Pager.Log=x", "diff.x.textconv=x", "DIFF.x.Command=x", "diff.external=x", "merge.x.driver=x", "Merge.X.Driver=x",
              "core.attributesFile=x", "CORE.ATTRIBUTESFILE=x", "core.excludesFile=x", "core.ExcludesFile=x"]


class GrepUndCatFile(GuardTest):
    """b-1 und b-5 im Guard: vor dem frühen Rücksprung für lesendes git, also auch außerhalb von `werkstatt/` und für den Architekten."""

    def setUp(self):
        super().setUp()
        (self.home / "werkstatt" / "S-1" / "p").mkdir(parents=True)

    def orte(self):
        return ["git -C werkstatt/S-1/p", "git", "git -C geruest", "git -C werkstatt/architekt/t/geruest"]

    def test_grep_mit_programm_gesperrt_fuer_jede_rolle_und_jeden_ort(self):
        formen = [f.format(p="/x/prog") for f in GREP_PROGRAMM] + GREP_GESPERRT
        for agent in ("einheit-a-repair", "qs-pruefer-1", "stabs-agent", "unternehmensarchitekt"):
            with self.als(agent):
                for ort in self.orte():
                    for form in formen:
                        with self.subTest(agent=agent, ort=ort, form=form):
                            self.gesperrt(self.bash(f"{ort} grep {form} muster"), "git_startet_programm", form)

    def test_grep_ohne_programm_bleibt_erlaubt(self):
        for agent in ("einheit-a-repair", "unternehmensarchitekt"):
            with self.als(agent):
                self.alle_erlaubt([f"git -C werkstatt/S-1/p grep {form}" for form in GREP_ERLAUBT])

    def test_wort_von_der_shell_gesperrt(self):
        """Fail-closed: `$X`, `$(…)` und Worttrennung können zu `-O<programm>` werden."""
        with self.als("einheit-a-repair"):
            for befehl in ("git -C werkstatt/S-1/p grep $X muster", "git -C werkstatt/S-1/p grep \"$(cat f)\" muster", "git grep -n$X muster",
                           "git -C werkstatt/S-1/p cat-file $X HEAD", "X='-O/x/prog'; git grep $X muster", "X='a -O/x/prog'; git grep $X"):
                with self.subTest(befehl=befehl):
                    self.gesperrt(self.bash(befehl), "git_startet_programm", befehl)
            self.erlaubt(self.bash("git -C werkstatt/S-1/p grep -n muster -- $X"), "nach -- nur Pfade")
        for agent in ("einheit-a-repair", "unternehmensarchitekt"):
            with self.als(agent):
                for befehl in ("printf -- -O/x/prog | xargs git grep muster", "echo x | xargs git -C werkstatt/S-1/p grep -n", "xargs -n1 git cat-file < f",
                               "git --attr-source HEAD grep -O/x/prog muster", "git -C werkstatt/architekt/t/geruest --attr-source HEAD grep -O/x/prog muster"):
                    with self.subTest(agent=agent, befehl=befehl):
                        self.gesperrt(self.bash(befehl), text=befehl)
                self.erlaubt(self.bash("git --attr-source HEAD -C werkstatt/S-1/p grep -n muster"))

    def test_cat_file_mit_treiber_gesperrt(self):
        for agent in ("einheit-a-repair", "unternehmensarchitekt"):
            with self.als(agent):
                for ort in self.orte():
                    for form in CAT_FILE_GESPERRT:
                        with self.subTest(agent=agent, ort=ort, form=form):
                            self.gesperrt(self.bash(f"{ort} cat-file {form}"), "git_startet_programm", form)
                self.alle_erlaubt([f"git -C werkstatt/S-1/p cat-file {form}" for form in CAT_FILE_ERLAUBT])

    def test_hinweis_und_eintrag(self):
        with self.als("einheit-a-repair"):
            vorher = len(self.kette())
            code, _, fehler = self.bash("git -C werkstatt/S-1/p grep -O/x/prog muster")
        self.assertEqual(code, 2)
        self.assertTrue(fehler.startswith("REFUSED git_startet_programm"), fehler)
        self.assertIn("git grep -n", fehler)
        self.assertEqual((len(self.kette()), self.kette()[-1]["daten"]["regel"]), (vorher + 1, "git_startet_programm"))


class EchtesGit(GuardTest):
    """Gegenprobe an git selbst: Die gesperrten Formen starten das Programm, die erlaubten nicht. So belegt die Sperre oben etwas."""

    def setUp(self):
        super().setUp()
        self.repo = self.home / "probe"
        self.marke = self.home / "programm-lief"
        self.programm = self.home / "programm.sh"
        self.programm.write_text(f"#!/bin/sh\necho lief >> '{self.marke}'\n", encoding="utf-8")
        self.programm.chmod(0o755)
        self.umgebung = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        self.roh("init", "--quiet", str(self.repo), ordner=self.home)
        (self.repo / "a").write_text("muster\n-- muster\n", encoding="utf-8")
        self.roh("add", "a")
        self.roh(*GIT_ICH, "commit", "--quiet", "-m", "x")

    def roh(self, *teile, ordner=None):
        return subprocess.run(["git", "-C", str(ordner or self.repo), *teile], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=self.umgebung)

    def lief(self, *teile):
        if self.marke.exists():
            self.marke.unlink()
        self.roh(*teile)
        return self.marke.exists()

    def test_gesperrte_formen_starten_das_programm(self):
        for form in GREP_PROGRAMM:
            with self.subTest(form=form):
                self.assertTrue(self.lief("grep", form.format(p=self.programm), "muster"), form)
                self.gesperrt(self.bash(f"git -C probe grep {form.format(p=self.programm)} muster"), "git_startet_programm", form)
        self.assertTrue(self.lief("grep", "-e", "--", f"-O{self.programm}"), "`-e` nimmt `--` als Muster, danach ist -O wieder Option")
        self.assertFalse(self.lief("grep", "-e", f"-O{self.programm}"), "`-e` nimmt das nächste Wort als Muster")
        self.assertFalse(self.lief("grep", f"-eO{self.programm}"), "`-eO…` ist das Muster")

    def test_cat_file_textconv_startet_den_treiber(self):
        (self.repo / ".gitattributes").write_text("a diff=probe\n", encoding="utf-8")
        self.roh("add", ".gitattributes")
        self.roh(*GIT_ICH, "commit", "--quiet", "-m", "Treiber")
        for form in ("--textconv", "--t"):
            with self.subTest(form=form):
                self.assertTrue(self.lief("-c", f"diff.probe.textconv={self.programm}", "cat-file", form, "HEAD:a"), form)
        self.assertFalse(self.lief("-c", f"diff.probe.textconv={self.programm}", "cat-file", "-p", "HEAD:a"))
        self.gesperrt(self.bash(f"git -C probe -c diff.probe.textconv={self.programm} cat-file -p HEAD:a"), "git_konfiguration")

    def test_config_edit_startet_den_editor(self):
        neue_syntax = self.roh("config", "list").returncode == 0  # `git config edit|list|set …` gibt es erst ab git 2.46
        for form in ([["edit"]] if neue_syntax else []) + [["--ed"], ["-ze"]]:
            with self.subTest(form=form):
                self.umgebung["GIT_EDITOR"] = str(self.programm)
                self.assertTrue(self.lief("config", *form), form)


class ConfigUndSchalter(GuardTest):
    """b-5: `git config` in der neuen Syntax und abgekürzt schreibt; `-c` mit Programm- oder Attributschlüsseln ist gesperrt."""

    SCHREIBEN = ["config edit", "config set a.b c", "config set --append a.b c", "config unset a.b", "config rename-section a b", "config remove-section a",
                 "config --ed", "config --edi", "config -ze", "config --ad a.b c", "config --repl a.b c", "config --unset-a a.b", "config --uns a.b",
                 "config --ren a b", "config --remo a"]
    LESEN = ["config get user.name", "config list", "config --get user.name", "config user.name", "config --list --show-origin", "config -l", "config -z -l",
             "config --name-only --list", "config --get-regexp ^user"]

    def setUp(self):
        super().setUp()
        (self.home / "werkstatt" / "S-1" / "p").mkdir(parents=True)

    def test_config_schreibt_in_der_werkstatt_nicht(self):
        with self.als("einheit-a-repair"):
            for befehl in self.SCHREIBEN:
                with self.subTest(befehl=befehl):
                    self.gesperrt(self.bash(f"git -C werkstatt/S-1/p {befehl}"), "git_schreiben_ueber_werkzeug", befehl)
            self.alle_erlaubt([f"git -C werkstatt/S-1/p {befehl}" for befehl in self.LESEN])
            for befehl in ("config $X", "config --get $X"):  # Wort von der Shell: sperrt schon `schreibziel_unklar`, `_git_config_liest` zählt es als schreibend
                self.gesperrt(self.bash(f"git -C werkstatt/S-1/p {befehl}"), text=befehl)
        self.assertFalse(guard.Pruefung._git_config_liest([guard.DYN]))

    def test_config_neue_syntax_mit_verbotenem_schluessel(self):
        with self.als("unternehmensarchitekt"):
            for befehl in ("git -C werkstatt/architekt/t/geruest config set core.hooksPath x", "git -C werkstatt/architekt/t/geruest config set diff.x.textconv y",
                           "git -C werkstatt/architekt/t/geruest config --ad pager.log x", "git -C werkstatt/architekt/t/geruest config set Core.AttributesFile x"):
                with self.subTest(befehl=befehl):
                    self.gesperrt(self.bash(befehl), "git_konfiguration", befehl)
            self.erlaubt(self.bash("git -C werkstatt/architekt/t/geruest config set user.name x"))

    def test_c_mit_programm_oder_attributen_gesperrt(self):
        for agent in ("einheit-a-repair", "unternehmensarchitekt"):
            with self.als(agent):
                for schluessel in C_GESPERRT:
                    for form in (f"git -c {schluessel} status", f"git -c{schluessel} status", f"git -C werkstatt/S-1/p -c {schluessel} log"):
                        with self.subTest(agent=agent, form=form):
                            self.gesperrt(self.bash(form), "git_konfiguration", form)
                self.erlaubt(self.bash("git -c core.quotePath=false -C werkstatt/S-1/p status"))
                for form in ("git -c $X status", "git -C werkstatt/S-1/p -c \"$(cat f)\" status", "git -c$X log"):  # Wert erst von der Shell: ungeprüft
                    with self.subTest(agent=agent, form=form):
                        self.gesperrt(self.bash(form), "git_konfiguration", form)

    def test_listen(self):
        self.assertTrue({"pager.", "diff.", "merge.", "core.attributesfile", "core.excludesfile"} <= set(guard.GIT_C_VERBOTEN))
        self.assertEqual([s for s in guard.GIT_C_VERBOTEN if s != s.casefold()], [], "Abgleich nach casefold: Einträge klein")


class OhneFremdeKonfiguration(PrueflaufTest):
    """b-3: Ein Filter aus der globalen Konfiguration (`~/.gitconfig` oder `$XDG_CONFIG_HOME/git/config`, im Test über HOME und XDG_CONFIG_HOME umgebogen)
    greift auf Inhalt im Produkt, dem `.gitattributes` (oder `$XDG_CONFIG_HOME/git/attributes`) den Filter zuordnet. Über `sicherung.git_umgebung` läuft er
    nicht; die Gegenprobe mit der Umgebung des Menschen zeigt, dass er sonst liefe."""

    def setUp(self):
        super().setUp()
        self.repo = self.produkt()
        self.heim = self.home / "heim"
        self.xdg = self.heim / ".config"
        (self.xdg / "git").mkdir(parents=True)
        self.marke = self.home / "filter-lief"
        self.filter = f"[filter \"boese\"]\n\tsmudge = touch '{self.marke}' && cat\n\tclean = touch '{self.marke}' && cat\n"  # `;` begänne einen Kommentar
        self.mensch = mock.patch.dict(os.environ, {"HOME": str(self.heim), "XDG_CONFIG_HOME": str(self.xdg)})
        self.mensch.start()
        self.addCleanup(self.mensch.stop)

    def attribute_committen(self):
        (self.repo / ".gitattributes").write_text("* filter=boese\n", encoding="utf-8")
        self.git(self.repo, "add", ".gitattributes")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "Filter")

    def menschlich(self, *teile):
        """Gegenprobe: git mit der Umgebung des Menschen (nur ohne geerbte GIT_*-Variablen)."""
        return subprocess.run(["git", "-C", str(self.repo), *teile], capture_output=True, stdin=subprocess.DEVNULL,
                              env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})

    def weg(self):
        if self.marke.exists():
            self.marke.unlink()

    def test_umgebung_ohne_netz_und_mit_netz(self):
        ohne, mit = sicherung.git_umgebung(), sicherung.git_umgebung(netz=True)
        self.assertEqual((ohne["GIT_CONFIG_GLOBAL"], ohne["GIT_CONFIG_NOSYSTEM"], ohne["GIT_ATTR_NOSYSTEM"]), (os.devnull, "1", "1"))
        paare = [(ohne[f"GIT_CONFIG_KEY_{i}"], ohne[f"GIT_CONFIG_VALUE_{i}"]) for i in range(int(ohne["GIT_CONFIG_COUNT"]))]
        self.assertEqual(paare, [*sicherung.GIT_OHNE_NETZ, *sicherung.GIT_OHNE_FREMDE, *sicherung.GIT_IMMER], "fortlaufend gezählt")
        self.assertIn(("core.attributesFile", os.devnull), paare)
        self.assertIn(("core.excludesFile", os.devnull), paare)
        for name in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "GIT_ATTR_NOSYSTEM"):
            self.assertNotIn(name, mit, "mit netz: Gruenders Credential-Helper aus der globalen und System-Konfiguration bleibt")
        self.assertEqual(mit["GIT_CONFIG_COUNT"], str(len(sicherung.GIT_IMMER)))
        self.assertEqual(werkstatt.OHNE_FREMDE_KONFIGURATION, sicherung.GIT_OHNE_FREMDE_VARIABLEN)

    def test_filter_aus_der_globalen_konfiguration_laeuft_nicht(self):
        self.attribute_committen()
        for datei in (self.heim / ".gitconfig", self.xdg / "git" / "config"):
            with self.subTest(datei=datei.name):
                datei.write_text(self.filter, encoding="utf-8")
                try:
                    self.weg()
                    prueflauf._export(self.repo, "HEAD", self.home / f"export-{datei.name}")  # `git archive` wendet smudge an
                    self.assertFalse(self.marke.exists(), "smudge bei _export")
                    (self.repo / "neu.txt").write_text("n\n", encoding="utf-8")
                    integration._git(self.repo, "add", "neu.txt")  # wie Einarbeiten und Rücknahme im Takt: clean beim Hinzufügen
                    self.assertFalse(self.marke.exists(), "clean über integration._git")
                    sicherung.git("status", "--porcelain", ordner=self.repo)
                    self.assertFalse(self.marke.exists(), "sicherung.git")
                    integration._git(self.repo, "reset", "--quiet")
                    (self.repo / "neu.txt").unlink()
                    self.menschlich("archive", "--format=tar", "-o", str(self.home / "gegenprobe.tar"), "HEAD")
                    self.assertTrue(self.marke.exists(), "Gegenprobe: mit der Umgebung des Menschen liefe der Filter")
                finally:
                    datei.unlink()

    def test_attribute_aus_xdg_wirken_nicht(self):
        """Ohne `.gitattributes` im Commit: `$XDG_CONFIG_HOME/git/attributes` ist die Vorgabe von `core.attributesFile` und wirkt ohne Schlüssel."""
        (self.xdg / "git" / "attributes").write_text("* filter=boese\n", encoding="utf-8")
        (self.heim / ".gitconfig").write_text(self.filter, encoding="utf-8")
        prueflauf._export(self.repo, "HEAD", self.home / "export")
        self.assertFalse(self.marke.exists())
        self.menschlich("archive", "--format=tar", "-o", str(self.home / "gegenprobe.tar"), "HEAD")
        self.assertTrue(self.marke.exists(), "Gegenprobe: mit der Umgebung des Menschen liefe der Filter")

    def test_ausschluesse_aus_xdg_wirken_nicht(self):
        """`$XDG_CONFIG_HOME/git/ignore` (Vorgabe von `core.excludesFile`) blendet für die Plattform nichts aus: was sie als unversioniert sieht, hängt
        nicht von Gruenders Rechner ab."""
        (self.xdg / "git" / "ignore").write_text("*.notiz\n", encoding="utf-8")
        (self.repo / "x.notiz").write_text("n\n", encoding="utf-8")
        self.assertIn("x.notiz", integration._git(self.repo, "status", "--porcelain").stdout)
        self.assertNotIn(b"x.notiz", self.menschlich("status", "--porcelain").stdout, "Gegenprobe: mit der Umgebung des Menschen ausgeblendet")
