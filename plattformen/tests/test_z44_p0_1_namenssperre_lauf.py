"""S-909 (Z-44 P0-1, BF-466): Namenssperre im Guard (`guard.Pruefung.schreiben`) für jede Identität und jeden Lauf, Tabellentest über Write, Edit, MultiEdit
und NotebookEdit. CLAUDE.md, CLAUDE.local.md, AGENTS.md, .mcp.json und .claude sind in jedem Pfadteil gesperrt, auch im eigenen Arbeitsbaum; eine normale
Datei dort bleibt frei."""
import json

from hilfe import FirmaTest

import guard

STORY = "S-909"
WERKZEUGE = (("Write", "file_path"), ("Edit", "file_path"), ("MultiEdit", "file_path"), ("NotebookEdit", "notebook_path"))
NAMEN = ("CLAUDE.md", "claude.md", "CLAUDE.local.md", "AGENTS.md", ".mcp.json", ".claude/settings.json", ".claude/hooks/x.sh")
GESPERRT = [f"werkstatt/{STORY}/organisation/{n}" for n in NAMEN] + [f"werkstatt/{STORY}/organisation/sub/tief/{n}" for n in NAMEN] + [f"werkstatt/{STORY}/CLAUDE.md"]
ERLAUBT = [f"werkstatt/{STORY}/organisation/x.py", f"werkstatt/{STORY}/organisation/doku/CLAUDE_hinweis.md", f"werkstatt/{STORY}/organisation/agents.txt"]


class NamenssperreLauf(FirmaTest):
    def setUp(self):
        super().setUp()
        (self.home / "geruest").mkdir(exist_ok=True)
        (self.home / "werkstatt" / STORY / "organisation").mkdir(parents=True)
        lauf = self.home / "laufzeit" / "laeufe" / "run-test"
        lauf.mkdir(parents=True)
        (lauf / "prozess.json").write_text(json.dumps({"run": "run-test", "agent": "x", "story": STORY}), encoding="utf-8")

    def schreib(self, name, feld, pfad):
        return guard.ausfuehren(json.dumps({"tool_name": name, "tool_input": {feld: pfad}, "cwd": str(self.home)}))

    def pruefe(self, agent, werkzeuge=WERKZEUGE[:2]):
        # Teamagenten haben nur Write und Edit im Profil (sonst werkzeug_nicht_im_profil); der Stab hat alle vier.
        with self.als(agent):
            for name, feld in werkzeuge:
                for pfad in ERLAUBT:
                    with self.subTest(agent=agent, werkzeug=name, erlaubt=pfad):
                        code, ausgabe, fehler = self.schreib(name, feld, pfad)
                        self.assertEqual((code, ausgabe), (0, ""), f"gesperrt: {pfad}: {fehler}")
                for pfad in GESPERRT:
                    with self.subTest(agent=agent, werkzeug=name, gesperrt=pfad):
                        code, _, fehler = self.schreib(name, feld, pfad)
                        self.assertEqual(code, 2, f"nicht gesperrt: {pfad}")
                        self.assertTrue(fehler.startswith("REFUSED schreiben_namenssperre"), fehler)

    def test_umsetzer(self):
        self.pruefe("a1-autor-1")

    def test_pruefer_und_reviewer(self):
        self.pruefe("q1-controller-1")

    def test_stab_im_lauf(self):
        self.pruefe("stabs-agent", WERKZEUGE)

    # FR-361 (B1, B2): Bash-Schreibziele, mit und ohne Joker. Die Shell erweitert einen Joker auf die vorhandene CLAUDE.md oder den Ordner .claude.
    BASH_ZIELE = ("CLAUDE.md", "CLAUDE.m?", "claude*", "AGENTS.m[d]", "agents.*", "CLAUDE.local.*", ".mcp.j*", ".claud*/settings.json", ".claude/settings.json",
                  "**/CLAUDE.md", "**", "*", "sub/**/x.py", "*/CLAUDE.md")
    BASH_ERLAUBT = ("x.py", "*.py", "doku/*.txt", "doku/CLAUDE_hinweis.md", "agents.txt")

    def bash(self, befehl):
        return guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": befehl}, "cwd": str(self.home)}))

    @staticmethod
    def befehle(ziel):
        return (f"printf x > {ziel}", f"echo x >> {ziel}", f"tee {ziel}", f"tee -a {ziel}", f"cp werkstatt/{STORY}/organisation/x.py {ziel}",
                f"mv werkstatt/{STORY}/organisation/x.py {ziel}", f"ln -s werkstatt/{STORY}/organisation/x.py {ziel}")

    def test_bash_mit_und_ohne_joker(self):
        arbeitsbaum = self.home / "werkstatt" / STORY / "organisation"
        (arbeitsbaum / "CLAUDE.md").write_text("x", encoding="utf-8")
        (arbeitsbaum / ".claude").mkdir()
        (arbeitsbaum / "doku").mkdir()
        (arbeitsbaum / "x.py").write_text("x", encoding="utf-8")
        for ziel in self.BASH_ZIELE:
            for befehl in self.befehle(f"werkstatt/{STORY}/organisation/{ziel}"):
                with self.subTest(gesperrt=befehl):
                    code, _, fehler = self.bash(befehl)
                    self.assertEqual(code, 2, f"nicht gesperrt: {befehl}")
                    self.assertTrue(fehler.startswith("REFUSED schreiben_namenssperre"), f"{befehl}: {fehler}")
        for ziel in self.BASH_ERLAUBT:
            befehl = f"printf x > werkstatt/{STORY}/organisation/{ziel}"
            with self.subTest(erlaubt=befehl):
                code, ausgabe, fehler = self.bash(befehl)
                self.assertEqual((code, ausgabe), (0, ""), f"gesperrt: {befehl}: {fehler}")
        # Ein `*` in einem Ordner ohne gesperrten Namen bleibt frei.
        code, ausgabe, fehler = self.bash(f"printf x > werkstatt/{STORY}/organisation/doku/*")
        self.assertEqual((code, ausgabe), (0, ""), fehler)

    def test_extglob_umgehung(self):
        # FR-366 (B1): `shopt -s extglob` (oder setopt) macht `CLAUDE.m@(d)` zum Joker, den der Zerleger an `(` zerreißt. Die Option selbst ist gesperrt.
        arbeitsbaum = self.home / "werkstatt" / STORY / "organisation"
        (arbeitsbaum / "CLAUDE.md").write_text("x", encoding="utf-8")
        ziele = ("CLAUDE.m@(d)", "CLAUDE.m+(d)", "CLAUDE.m?(d)", ".claud@(e)/settings.json")
        for ziel in ziele:
            pfad = f"werkstatt/{STORY}/organisation/{ziel}"
            for option in ("shopt -s extglob", "shopt -sq extglob", "setopt extendedglob", "set +o noglob"):
                for befehl in (f"{option}\nprintf x > {pfad}", f"{option}; cp x.py {pfad}", f"{option} && tee {pfad}"):
                    with self.subTest(befehl=befehl):
                        code, _, fehler = self.bash(befehl)
                        self.assertEqual(code, 2, f"nicht gesperrt: {befehl}")
                        self.assertTrue(fehler.startswith("REFUSED glob_option"), f"{befehl}: {fehler}")
        for befehl in ("shopt -p extglob", "shopt -u extglob", "shopt extglob"):
            with self.subTest(erlaubt=befehl):
                code, _, fehler = self.bash(befehl)
                self.assertEqual(code, 0, f"gesperrt: {befehl}: {fehler}")

    def test_extglob_ziel_ohne_option(self):
        # FR-370 (B1, B2): Die Sperre hängt am Wort, nicht am Shell-Zustand. Geprüft wird das Extglob-Ziel selbst (Namenssperre), auch hinter -O, BASHOPTS und -o.
        arbeitsbaum = self.home / "werkstatt" / STORY / "organisation"
        (arbeitsbaum / "CLAUDE.md").write_text("x", encoding="utf-8")
        (arbeitsbaum / ".claude").mkdir()
        ziele = ("CLAUDE.m@(d)", "CLAUDE.m+(d)", "CLAUDE.m?(d)", "CLAUDE.m*(d)", "CLAUDE.m!(x)", ".claud@(e)/settings.json", "AGENTS.m@(d)", "CLAUDE.(md|x)")
        for ziel in ziele:
            pfad = f"werkstatt/{STORY}/organisation/{ziel}"
            for befehl in (f"printf x > {pfad}", f"tee {pfad}", f"cp x.py {pfad}", f"mv x.py {pfad}", f"ln -s x.py {pfad}"):
                with self.subTest(nackt=befehl):
                    code, _, fehler = self.bash(befehl)
                    self.assertEqual(code, 2, f"nicht gesperrt: {befehl}")
                    self.assertTrue(fehler.startswith("REFUSED schreiben_namenssperre"), f"{befehl}: {fehler}")
            for vorsatz in ("bash -O extglob -c", "sh -O extglob -c", "bash -o noglob -c", "zsh -o extendedglob -c"):
                befehl = f"{vorsatz} 'printf x > {pfad}'"
                with self.subTest(shell=befehl):
                    code, _, fehler = self.bash(befehl)
                    self.assertEqual(code, 2, f"nicht gesperrt: {befehl}")
                    self.assertTrue(fehler.startswith("REFUSED glob_option"), f"{befehl}: {fehler}")
            for vorsatz in ("BASHOPTS=extglob bash -c", "env BASHOPTS=extglob bash -c", "SHELLOPTS=braceexpand bash -c", "env SHELLOPTS=x zsh -c"):
                befehl = f"{vorsatz} 'printf x > {pfad}'"
                with self.subTest(umgebung=befehl):
                    code, _, fehler = self.bash(befehl)
                    self.assertEqual(code, 2, f"nicht gesperrt: {befehl}")
                    self.assertTrue(fehler.startswith("REFUSED glob_option"), f"{befehl}: {fehler}")
        # Ohne Extglob-Wort bleibt eine normale Datei frei, auch hinter bash -c.
        for befehl in (f"printf x > werkstatt/{STORY}/organisation/x.py", f"bash -c 'printf x > werkstatt/{STORY}/organisation/x.py'"):
            with self.subTest(erlaubt=befehl):
                code, ausgabe, fehler = self.bash(befehl)
                self.assertEqual((code, ausgabe), (0, ""), f"gesperrt: {befehl}: {fehler}")

    def test_symlink_unter_gesperrtem_namen(self):
        # FR-361 (B3): Ein vorhandener Symlink namens CLAUDE.md oder .claude, der auf eine normale Datei oder einen normalen Ordner zeigt.
        arbeitsbaum = self.home / "werkstatt" / STORY / "organisation"
        (arbeitsbaum / "normal.txt").write_text("x", encoding="utf-8")
        (arbeitsbaum / "ordner").mkdir()
        (arbeitsbaum / "CLAUDE.md").symlink_to(arbeitsbaum / "normal.txt")
        (arbeitsbaum / ".claude").symlink_to(arbeitsbaum / "ordner")
        for ziel in ("CLAUDE.md", ".claude/settings.json"):
            pfad = f"werkstatt/{STORY}/organisation/{ziel}"
            for befehl in self.befehle(pfad)[:4]:
                with self.subTest(bash=befehl):
                    code, _, fehler = self.bash(befehl)
                    self.assertEqual(code, 2, f"nicht gesperrt: {befehl}")
                    self.assertTrue(fehler.startswith("REFUSED schreiben_namenssperre"), f"{befehl}: {fehler}")
            for name, feld in WERKZEUGE[:2]:
                with self.subTest(werkzeug=name, pfad=pfad):
                    code, _, fehler = self.schreib(name, feld, pfad)
                    self.assertEqual(code, 2, f"nicht gesperrt: {pfad}")
                    self.assertTrue(fehler.startswith("REFUSED schreiben_namenssperre"), fehler)
