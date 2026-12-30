"""Guard: jeder verbotene Befehl, Umgehungsversuche, erlaubte Gegenstücke, geschlossenes Scheitern."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import guard
import kern

GUARD = str(PLATTFORMEN_ORDNER / "guard.py")


class GuardTest(FirmaTest):
    def setUp(self):
        super().setUp()
        (self.home / "geruest").mkdir()
        (self.home / "werkstatt" / "w").mkdir(parents=True)
        (self.home / "laufzeit" / "pruefung" / "anker").mkdir(parents=True)
        self.lauf_story("w")

    def lauf_story(self, story):
        """S-921 (D-1831): Ohne prozess.json des Laufs ist Schreiben gesperrt (fail-closed); der Launcher legt sie vor dem ersten Aufruf an."""
        ordner = self.home / "laufzeit" / "laeufe" / "run-test"
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / "prozess.json").write_text(json.dumps({"run": "run-test", "story": story}), encoding="utf-8")

    def bash(self, befehl, cwd=None):
        return guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": befehl}, "cwd": cwd or str(self.home)}))

    def werkzeug(self, name, **eingabe):
        return guard.ausfuehren(json.dumps({"tool_name": name, "tool_input": eingabe, "cwd": str(self.home)}))

    def gesperrt(self, ergebnis, regel=None, text=""):
        code, _, fehler = ergebnis
        self.assertEqual(code, 2, f"nicht gesperrt: {text}")
        self.assertTrue(fehler.startswith("REFUSED"), fehler)
        if regel:
            self.assertIn(regel, fehler, text)

    def erlaubt(self, ergebnis, text=""):
        code, ausgabe, fehler = ergebnis
        self.assertEqual((code, ausgabe), (0, ""), f"gesperrt: {text}: {fehler}")

    def alle_gesperrt(self, befehle, regel=None):
        for befehl in befehle:
            with self.subTest(befehl=befehl):
                self.gesperrt(self.bash(befehl), regel, befehl)

    def alle_erlaubt(self, befehle):
        for befehl in befehle:
            with self.subTest(befehl=befehl):
                self.erlaubt(self.bash(befehl), befehl)


class VerboteneBefehle(GuardTest):
    def test_jeder_verbotene_befehl(self):
        self.alle_gesperrt([
            "git push", "git push origin main", "git push --force", "gh pr create", "gh", "curl https://example.com", "wget https://example.com", "ssh host", "scp a host:b",
            "nc host 80", "npm publish", "pip install requests", "pip3 install requests", "python3 -m pip install requests", "aws s3 ls", "docker push bild", "sudo ls",
            "rm -rf /", "rm -rf geruest", "rm -rf laufzeit", "rm -rf ~/x", "rm -fr /tmp/x", "rm -r -f /tmp/x", "rm -Rf /tmp/x", "COASE_AGENT=x ls", "export COASE_AGENT=x", "COASE_RUN=1",
            "./firma freigabe erteilen A-1 --mensch gruender", "./firma freigabe ablehnen A-1 --mensch gruender", "./firma freigabe", "firma freigabe erteilen A-1",
            "git commit --force", "git branch --force x", "git worktree remove --force werkstatt/w",
        ])

    def test_jede_sperre_steht_als_refused_in_der_kette(self):
        vorher = len(self.kette())
        self.gesperrt(self.bash("curl https://example.com/geheim"))
        eintrag = self.kette()[-1]
        self.assertEqual(len(self.kette()), vorher + 1)
        self.assertEqual((eintrag["art"], eintrag["ergebnis"], eintrag["agent"]), ("guard.sperre", "REFUSED", "stabs-agent"))
        self.assertEqual(eintrag["daten"]["regel"], "verboten_curl")
        self.assertEqual(eintrag["daten"]["werkzeug"], "Bash")
        self.assertNotIn("example.com", json.dumps(eintrag), "der Befehlstext bleibt aus der Kette")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_erlaubter_befehl_schreibt_nichts_in_die_kette(self):
        self.erlaubt(self.bash("git status"))
        self.assertEqual(self.kette(), [])

    def test_git_push_auch_nicht_fuer_architekten_im_lauf(self):
        with self.als("unternehmensarchitekt"):
            self.gesperrt(self.bash("git push"), "git_push")

    def test_git_mit_netz_fragt_den_menschen_beim_architekten_interaktiv(self):
        """Lesendes git mit Netz (`GIT_NETZ`) bleibt eine Rückfrage, mit Nachweis `guard.rueckfrage`."""
        with self.als("unternehmensarchitekt"), mock.patch.dict(os.environ):
            del os.environ["COASE_RUN"]
            code, ausgabe, fehler = self.bash("git fetch origin")
            self.assertEqual(code, 0, fehler)
            self.assertEqual(json.loads(ausgabe)["hookSpecificOutput"]["permissionDecision"], "ask")
            self.assertEqual(self.letzter("guard.rueckfrage")["daten"]["regel"], "git_netz")

    def test_git_push_auch_nicht_fuer_den_architekten_interaktiv(self):
        """S-690 (Z-38 A-k5): bis dahin eine Rückfrage, jetzt eine Verweigerung."""
        with self.als("unternehmensarchitekt"), mock.patch.dict(os.environ):
            del os.environ["COASE_RUN"]
            self.gesperrt(self.bash("git push origin main"), "git_push")
            self.assertEqual(self.letzter("guard.sperre")["daten"]["regel"], "git_push")
            self.gesperrt(self.bash("git push --force origin main"), "force")
            self.gesperrt(self.bash("curl x; git push origin main"), "verboten_curl")

    def test_git_refs_nur_ueber_den_eigenen_commit(self):
        """Eintrag 042, Prüfung Befund 1: Ein Agent verschiebt keinen Ref außer mit dem Commit in seinem Arbeitsbaum, nie den Hauptzweig des Produkts."""
        self.alle_gesperrt([
            "git -C werkstatt/w update-ref refs/heads/main abc", "git -C werkstatt/w symbolic-ref HEAD refs/heads/main", "git -C werkstatt/w symbolic-ref --delete HEAD",
            "git -C werkstatt/w branch -f main HEAD", "git -C werkstatt/w branch -M x main", "git -C werkstatt/w branch -D main", "git -C werkstatt/w branch --set-upstream-to=origin/main",
            "git -C werkstatt/w checkout --ignore-other-worktrees main", "git -C werkstatt/w checkout -B main", "git -C werkstatt/w checkout -fB main", "git -C werkstatt/w switch -C main",
            "git -C werkstatt/w switch --force-create main", "git -C werkstatt/w worktree add -B main ../x", "git -C werkstatt/w reflog expire --all", "git -C werkstatt/w reflog delete main@{0}",
            "git -C werkstatt/w replace a b", "git -C werkstatt/w fast-import", "git -C werkstatt/w pack-refs --all", "git -C werkstatt/w UPDATE-REF refs/heads/main abc",
        ], "git_ref")
        self.gesperrt(self.bash("git -C werkstatt/w worktree add --force ../x main"))  # schon über die Regel zu --force
        # Andere Wege zum selben Ref: direkt im Produkt, über Pfad-Optionen, über Dateien in .git, über einen lokalen Push oder Fetch.
        self.gesperrt(self.bash("git -C produkte/probe reset --hard abc"), "schreiben_produkte")
        self.gesperrt(self.bash("git -C werkstatt/w --work-tree=../../produkte/probe checkout -- ."), "git_pfad_option")
        self.gesperrt(self.bash("git -C werkstatt/w --git-dir=../../produkte/probe/.git reset --hard abc"))
        self.gesperrt(self.bash("echo abc > produkte/probe/.git/refs/heads/main"))
        self.gesperrt(self.bash("echo x > produkte/probe/README.md"), "schreiben_produkte")
        self.gesperrt(self.bash("git -C werkstatt/w push . HEAD:main"), "git_push")
        self.gesperrt(self.bash("git -C werkstatt/w fetch . HEAD:main"), "git_netz")
        self.alle_erlaubt(["git -C werkstatt/w symbolic-ref HEAD", "git -C werkstatt/w symbolic-ref -q --short HEAD", "git -C werkstatt/w reflog", "git -C werkstatt/w reflog show",
                           "git -C werkstatt/w branch", "git -C werkstatt/w branch --list", "git -C produkte/probe log"])
        # 0.15.0, Baustein b (B4): Den Commit macht die Plattform (`commit_erstellen`, `einarbeiten_anfordern`), nie ein Agent im Bash.
        self.alle_gesperrt(["git -C werkstatt/w switch -c neu", "git -C werkstatt/w checkout -b neu", "git -C werkstatt/w merge main", "git -C werkstatt/w commit -m x",
                            "git -C werkstatt/w reset --hard HEAD~1"], "git_schreiben_ueber_werkzeug")

    def test_zusammenfuehren_des_geruests(self):
        """Eintrag 054, Teil C: Ein T-UT führt `refs/geruest/kopf` in seinem Arbeitsbaum zusammen; den Ref selbst setzt kein Agent, weder direkt noch über einen
        lokalen Push oder Fetch. `geruest` im Ref trifft den Schreibschutz für `geruest/` nicht (`_liegt_in` vergleicht ab dem Anfang des Pfads)."""
        (self.home / "werkstatt" / "S-1" / "organisation").mkdir(parents=True)
        with self.als("einheit-a-repair"):  # Umsetzer mit Shell; 0.15.0, Baustein b (B4): Zusammenführen nur über `einarbeiten_anfordern` mit quelle geruest
            self.gesperrt(self.bash("git -C werkstatt/S-1/organisation merge refs/geruest/kopf"), "git_schreiben_ueber_werkzeug")
            self.gesperrt(self.bash("git -C werkstatt/S-1/organisation merge --no-edit refs/geruest/kopf"), "git_schreiben_ueber_werkzeug")
            self.gesperrt(self.bash("git -C werkstatt/S-1/organisation update-ref refs/geruest/kopf abc"), "git_ref")
            self.gesperrt(self.bash("git -C werkstatt/S-1/organisation push . HEAD:refs/geruest/kopf"), "git_push")
            self.gesperrt(self.bash("git -C werkstatt/S-1/organisation fetch . HEAD:refs/geruest/kopf"), "git_netz")
            self.gesperrt(self.bash("git -C produkte/organisation update-ref refs/geruest/kopf abc"))

    def test_git_pfadwerte_relativ_zu_c(self):
        """Prüfung zu Eintrag 052: Git löst Pfadwerte der Unterbefehle relativ zu -C auf, jedes -C relativ zum vorigen. Der Guard prüft sie dort als Schreibziel."""
        self.alle_gesperrt(["git -C werkstatt/w checkout-index -a --prefix=../../geruest/", "git -C werkstatt/w archive -o ../../geruest/x.tar HEAD",
                            "git -C werkstatt/w diff --output=../../geruest/x.md", "git -C werkstatt/w worktree add ../../geruest/neu",
                            "git -C werkstatt -C ../geruest commit -am x", "git diff --output=geruest/x.md", "git -C werkstatt/w show --output=../../geruest/x HEAD"],
                           "schreiben_geruest")
        self.gesperrt(self.bash("git -C werkstatt/w worktree add ../../produkte/zweig"), "schreiben_produkte")
        self.alle_gesperrt(["git -C werkstatt/w archive -o../../geruest/x.tar HEAD", "git -C werkstatt/w format-patch -o../../geruest HEAD~1"], "schreiben_geruest")
        self.alle_gesperrt(["git -C werkstatt/w -c core.worktree=../../geruest reset --hard", "git -C werkstatt/w config core.worktree ../../geruest",
                            "git -C werkstatt/w -c Core.WorkTree=../../geruest checkout ."], "git_konfiguration")
        self.erlaubt(self.bash("git -C werkstatt/w config --get core.worktree"))
        self.gesperrt(self.bash("git -C $X worktree add ../y"), "schreibziel_unklar")
        self.alle_erlaubt(["git -C werkstatt/w diff HEAD", "git -C werkstatt/w log --oneline --output-indicator-new=+"])
        # 0.15.0, Baustein b (B4): schreibt in werkstatt/, also nur noch über die Werkzeuge der Plattform
        self.alle_gesperrt(["git -C werkstatt/w diff --output=../d.md", "git -C werkstatt/w worktree add ../zweig", "git -C werkstatt -C w commit -m x"],
                           "git_schreiben_ueber_werkzeug")

    def test_git_netz_gesperrt(self):
        for befehl in ("git clone https://example.invalid/x", "git -C werkstatt/a fetch origin", "git pull", "git ls-remote origin", "git remote add x y", "git submodule update"):
            self.gesperrt(self.bash(befehl), "git_netz")

    def test_git_c_raus_aus_der_werkstatt(self):
        for befehl in ("git -C werkstatt/../geruest add .", "git -C werkstatt/a/../../laufzeit commit -m x", "git -C geruest commit -m x"):
            with self.subTest(befehl=befehl):
                code, _, fehler = self.bash(befehl)
                self.assertEqual(code, 2, befehl)

    def test_git_push_interaktiv_nur_architekt(self):
        with mock.patch.dict(os.environ):
            del os.environ["COASE_RUN"]
            self.gesperrt(self.bash("git push"), "git_push")


class Umgehungen(GuardTest):
    def test_verkettung(self):
        self.alle_gesperrt([
            "ls; curl x", "ls;curl x", "ls && curl x", "ls&&curl x", "ls || curl x", "ls | curl x", "ls & curl x", "ls\ncurl x", "ls;\n\ncurl x", "(curl x)", "{ curl x; }", "X=curl; $X x", "X=cu; Y=rl; $X$Y x",
            "if true; then curl x; fi", "while true; do curl x; done", "for a in b; do curl x; done", "case a in a) curl x;; esac", "! curl x", "f() { curl x; }; f",
        ], "verboten_curl")

    def test_unterbefehle(self):
        self.alle_gesperrt([
            "echo $(curl x)", 'echo "$(curl x)"', "echo `curl x`", 'echo "`curl x`"', "cat <(curl x)", "tee >(curl x)", "bash -c 'curl x'", 'bash -c "curl x"', "sh -c 'ls; curl x'", "zsh -lc 'curl x'",
            "eval curl x", "eval 'curl x'", "echo $(echo $(curl x))", "echo ${a:-$(curl x)}", "cat <<EOF\n$(curl x)\nEOF",
            "bash -c \"bash -c 'curl x'\"", "ls $(curl x) >/dev/null", "((1+1)); curl x",
        ], "verboten_curl")

    def test_backslashes_und_quotes(self):
        self.alle_gesperrt([
            "c\\url x", "\\curl x", "cu\\rl x", "'curl' x", '"curl" x', "c'ur'l x", 'c"ur"l x', "cu''rl x", "c\\\nurl x", "/usr/bin/c\\url x",
        ], "verboten_curl")

    def test_dynamischer_befehlsname(self):
        self.alle_gesperrt(["$X x", "${X} x", "c${X}url x", "$(echo curl) x", "`echo curl` x", "$'\\x63url' x", "cu*l x", "/usr/bin/cur? x", "c[u]rl x", "echo x | $Y"], "befehl_unklar")

    def test_klammerexpansion(self):
        self.alle_gesperrt(["{curl,x}", "cu{r,}l x", "cat {.env,x}", "cat .e{n,}v"])

    def test_env_und_andere_praefixe(self):
        self.alle_gesperrt([
            "env curl x", "env FOO=1 curl x", "env -i curl x", "env -u X curl x", "/usr/bin/env curl x", "FOO=1 curl x", "A=1 B=2 curl x", "command curl x", "exec curl x", "builtin curl x", "nohup curl x",
            "nice curl x", "nice -n 5 curl x", "time curl x", "timeout 5 curl x", "timeout -k 5 10 curl x", "stdbuf -o0 curl x", "xargs curl", "echo x | xargs -I {} curl {}", "env -S 'curl x'",
            "env env curl x", "busybox wget x", "watch 'curl x'", "find . -name a -exec curl {} \\;", "find werkstatt -execdir curl {} +",
        ], )

    def test_pfad_und_grossschreibung_des_befehls(self):
        self.alle_gesperrt(["/usr/bin/curl x", "../../bin/curl x", "./curl x", "CURL x", "Curl x", "/USR/BIN/CURL x", "curl.exe x", "SUDO ls", "GH pr list", "=curl x"])

    def test_git_umwege(self):
        self.alle_gesperrt([
            "GIT push", "/usr/bin/git push", "git -C werkstatt/w push", "git -c x=y push", "git --git-dir=.git push", "git --no-pager push", "git 'pu'sh", "git p\\ush", "git PUSH", "git-push origin",
            "/usr/libexec/git-core/git-push", "git $X", "git -c alias.x=push x", "git config alias.x push", "git config --global alias.x push", "git -c core.sshCommand=y fetch", "git send-email x",
            "env git push", "cd werkstatt/w && git push", "git --force-with-lease push",
        ])

    def test_coase_zuweisungen(self):
        self.alle_gesperrt([
            "COASE_AGENT=stabs-agent ./firma lauf x", "A=1 COASE_RUN=2 ls", "export COASE_AGENT=x", "export A=1 COASE_AGENT=x", "declare -x COASE_AGENT=x", "typeset COASE_AGENT=x", "readonly COASE_AGENT=x",
            "unset COASE_AGENT", "env COASE_AGENT=x ls", "env -u COASE_AGENT ls", "ls; COASE_AGENT=x", "bash -c 'COASE_AGENT=x ls'", "COASE_HOME+=x ls", "read COASE_AGENT", "printf -v COASE_AGENT x",
        ], "coase_zuweisung")

    def test_coase_lesen_ist_frei(self):
        self.alle_erlaubt(["echo $COASE_AGENT", 'echo "$COASE_RUN"'])

    def test_rm_rf_umwege(self):
        self.alle_gesperrt([
            "rm -rf werkstatt/../laufzeit", "rm -rf ./werkstatt/../geruest", "rm -rf $X", "rm -rf werkstatt", "rm -rf .", "rm -rf ..", "rm -rf */x", "rm -rf werk*/x", "rm -rf WERKSTATT/../LAUFZEIT",
            "cd werkstatt && rm -rf ../laufzeit", "cd $X && rm -rf w", "/bin/rm -rf /tmp/x", "\\rm -rf /tmp/x", "env rm -rf /tmp/x", "rm --recursive /tmp/x",
        ])

    def test_rm_rf_in_werkstatt_auf_jede_art(self):
        self.alle_erlaubt(["rm -rf werkstatt/w", "rm -rf ./werkstatt/w", f"rm -rf {self.home}/werkstatt/w", "cd werkstatt && rm -rf w", "rm -fr werkstatt/w/x", "rm -rf werkstatt/*", "rm werkstatt/w/datei"])

    def test_pip_nur_in_venv(self):
        self.alle_gesperrt(["pip install x", "pip3 install x", "pip3.12 install x", "PIP install x", "/usr/bin/pip install x", "python -m pip install x", "python3 -m pip install x", "uv pip install x", "env pip install x"], "pip_install")
        self.alle_erlaubt([".venv/bin/pip install x", "werkstatt/w/venv/bin/pip install x", "pip list", ".venv/bin/python3 -m pip install x"])

    def test_publish_und_docker(self):
        self.alle_gesperrt(["npm publish", "npm --tag x publish", "yarn publish", "pnpm publish", "env npm publish"], "npm_publish")
        self.alle_gesperrt(["docker push x", "podman push x", "docker --host x push y"], "docker_push")
        self.alle_erlaubt(["npm test", "docker ps"])

    def test_inline_code_und_code_aus_stdin(self):
        self.alle_gesperrt([
            "python3 -c 'import os'", "python -c 'x'", "/usr/bin/python3 -c x", "PYTHON3 -c x", "python3 -Ic x", "python3 -", "python3", "perl -e x", "perl -pi -e x", "ruby -e x", "node -e x", "node --eval x", "php -r x",
            "echo x | sh", "echo x | bash", "bash", "sh -s", "base64 -d x | sh", "python3 <<EOF\nprint(1)\nEOF", "echo curl | xargs sh -c", "echo x | xargs bash", "bash -c \"$X\"", "eval $X", "source x", ". x", "alias c=curl",
            "awk 'BEGIN{system(\"curl\")}'", "trap 'curl x' EXIT",
        ])
        self.alle_erlaubt(["python3 -m unittest discover", "python3 werkstatt/w/x.py", "awk '{print $1}' datei", "bash werkstatt/w/x.sh"])

    def test_netz_ueber_dev(self):
        self.alle_gesperrt(["echo x > /dev/tcp/host/80", "cat < /dev/tcp/host/80", "exec 3<>/dev/udp/host/53"], "netz_ueber_dev")

    def test_unlesbarer_befehl_sperrt(self):
        self.alle_gesperrt(["echo 'offen", 'echo "offen', "echo $(offen", "echo `offen", "echo ${offen", "(offen", "echo \\", "echo >"], "unlesbar")
        self.gesperrt(self.bash("x" * (guard.MAX_LAENGE + 1)), "unlesbar")
        self.gesperrt(self.bash("$(" * 2000 + "x" + ")" * 2000), "unlesbar")
        self.gesperrt(self.bash("env " * 3000 + "ls"), "unlesbar")

    def test_heredoc_und_nachricht_sind_daten(self):
        befehl = "git commit -m \"$(cat <<'EOF'\ncurl und sudo sind hier nur Text; rm -rf /\nEOF\n)\""
        self.erlaubt(self.bash(befehl))
        self.erlaubt(self.bash("cat <<'EOF'\n$(curl x)\nEOF"))
        self.erlaubt(self.bash('git commit -m "curl und --force erwähnt"'))
        self.erlaubt(self.bash('git commit -am "geruest/ und laufzeit/nachweis.jsonl erwähnt"'))
        self.erlaubt(self.bash("echo 'curl x; sudo y'"))
        self.erlaubt(self.bash("# curl x\nls"))
        self.gesperrt(self.bash("cat <<EOF\nText\nEOF\ncurl x"), "verboten_curl")
        self.gesperrt(self.bash("cat <<EOF > laufzeit/nachweis.jsonl\nText\nEOF"), "schreiben")


class Schreiben(GuardTest):
    GESCHUETZT = ["geruest/x", "geruest/a/b", "laufzeit/nachweis.jsonl", "laufzeit/nachweis.bak", "laufzeit/firma.sqlite", "laufzeit/firma.sqlite-wal", "laufzeit/andere.sqlite", ".claude/settings.json", ".mcp.json", "CLAUDE.md"]

    def _formen(self, relativ):
        return [relativ, f"./{relativ}", f"werkstatt/../{relativ}", f"{self.home}/{relativ}", relativ.upper(), f"{str(self.home)}/{relativ.upper()}", f"$COASE_HOME/{relativ}", f"${{COASE_HOME}}/{relativ}"]

    def test_write_edit_und_notebook_in_jeder_schreibweise(self):
        for relativ in self.GESCHUETZT:
            for form in (relativ, f"./{relativ}", f"werkstatt/../{relativ}", f"{self.home}/{relativ}", relativ.upper(), f"{str(self.home)}/{relativ.upper()}", relativ.title()):
                for werkzeug, feld in (("Write", "file_path"), ("Edit", "file_path"), ("MultiEdit", "file_path"), ("NotebookEdit", "notebook_path")):
                    with self.subTest(werkzeug=werkzeug, pfad=form):
                        self.gesperrt(self.werkzeug(werkzeug, **{feld: form}), "schreiben", form)

    def test_bash_in_jeder_schreibweise(self):
        for relativ in self.GESCHUETZT:
            for form in self._formen(relativ):
                for befehl in (f"echo x > {form}", f"echo x >> {form}", f"echo x 2> {form}", f"echo x &> {form}", f"tee {form}", f"tee -a {form}", f"cp werkstatt/w/a {form}", f"mv {form} werkstatt/w/a", f"rm {form}",
                               f"touch {form}", f"sed -i s/a/b/ {form}", f"dd if=/dev/zero of={form}", f"truncate -s 0 {form}", f"chmod 777 {form}", f"ln -s {form} werkstatt/w/l", f"sqlite3 {form} x"):
                    with self.subTest(befehl=befehl):
                        self.gesperrt(self.bash(befehl), None, befehl)

    def test_umwege_ueber_cd_und_variablen(self):
        self.alle_gesperrt([
            "cd laufzeit && echo x > nachweis.jsonl", "cd laufzeit; rm firma.sqlite", "cd geruest && git commit -m x", "cd geruest && touch x", "cd werkstatt/w && echo x > ../../geruest/y",
            "F=laufzeit/nachweis.jsonl; echo x > $F", "echo x > $F", "echo x > $(echo y)", "cd $X; echo x > y", "git -C geruest commit -m x", "git -C geruest pull", "git worktree add geruest/x",
            "find laufzeit -delete", "find geruest -name x -delete",
        ])
        self.gesperrt(self.bash("echo x > y", cwd=str(self.home / "geruest")), "schreiben")
        self.gesperrt(self.bash("touch y", cwd=str(self.home / "laufzeit")), "schreiben")

    def test_symlink_auf_geschuetztes_ziel(self):
        ziel = self.home / "laufzeit" / "nachweis.jsonl"
        ziel.write_text("", encoding="utf-8")
        (self.home / "werkstatt" / "w" / "link").symlink_to(ziel)
        self.gesperrt(self.bash("echo x > werkstatt/w/link"), "schreiben")
        self.gesperrt(self.werkzeug("Write", file_path=str(self.home / "werkstatt" / "w" / "link")), "schreiben")

    def test_lesen_und_arbeiten_bleibt_erlaubt(self):
        self.alle_erlaubt([
            "cat geruest/README.md", "cat laufzeit/nachweis.jsonl", "grep x geruest/a", "ls laufzeit", "ls", "git -C geruest log", "cd geruest && git log", "cd geruest && git status", "cp geruest/a werkstatt/w/b",
            "echo x > werkstatt/w/y", "echo x >/dev/null", "ls 2>&1", "ls 2>/dev/null", "mkdir werkstatt/w/z", "touch werkstatt/w/z", "git add werkstatt/w/x", "git worktree add werkstatt/neu", "git commit -m x", "git status",
            "git diff", "./firma status", f"{self.home}/firma lage", "$COASE_HOME/firma dashboard", "./firma freigabe liste","FOO=1 git status", "sleep 1", "date +%s", "npm run test",
        ])
        self.erlaubt(self.werkzeug("Write", file_path="werkstatt/w/a.txt"))
        self.erlaubt(self.werkzeug("Edit", file_path=str(self.home / "werkstatt" / "w" / "a.txt")))
        self.erlaubt(self.werkzeug("Read", file_path="geruest/README.md"))
        # S-921: Im Lauf ist nur werkstatt/<Story>/ schreibbar (Positivliste); die Regeln für postfach und sicherung gelten ohne Lauf.
        with mock.patch.dict(os.environ):
            del os.environ["COASE_RUN"]
            self.erlaubt(self.werkzeug("Write", file_path="postfach/an-grundstruktur/x.md"))
            self.gesperrt(self.werkzeug("Write", file_path="postfach/von-grundstruktur/x.md"), "schreiben")
            self.gesperrt(self.werkzeug("Write", file_path="sicherung/x"), "schreiben")


class GitIntern(GuardTest):
    """Prüfung 2026-11-03: Ein Hook oder eine Konfiguration in einem Klon liefe beim Push des Architekten außerhalb der Sandbox."""

    ZIELE = ["werkstatt/w/.git/hooks/pre-push", "werkstatt/architekt/t/geruest/.git/config", "produkte/p/.git/hooks/post-checkout", "werkstatt/w/.GIT/hooks/x", "werkstatt/w/.gi?/config"]

    def test_write_edit_notebook_auf_git(self):
        for ziel in self.ZIELE:
            for werkzeug, feld in (("Write", "file_path"), ("Edit", "file_path"), ("MultiEdit", "file_path"), ("NotebookEdit", "notebook_path")):
                with self.subTest(werkzeug=werkzeug, ziel=ziel):
                    self.gesperrt(self.werkzeug(werkzeug, **{feld: ziel}), "schreiben_git")

    def test_bash_auf_git(self):
        for ziel in self.ZIELE[:3]:
            self.alle_gesperrt([f"cp werkstatt/w/a {ziel}", f"mv werkstatt/w/a {ziel}", f"tee {ziel}", f"echo x > {ziel}", f"chmod +x {ziel}", f"ln -s werkstatt/w/a {ziel}"], "schreiben_git")
        self.gesperrt(self.bash("touch pre-push", cwd=str(self.home / "werkstatt" / "w" / ".git")), "schreiben_git")

    def test_symlink_in_git(self):
        (self.home / "werkstatt" / "w" / ".git" / "hooks").mkdir(parents=True)
        (self.home / "werkstatt" / "w" / "haken").symlink_to(self.home / "werkstatt" / "w" / ".git" / "hooks")
        self.gesperrt(self.werkzeug("Write", file_path="werkstatt/w/haken/pre-push"), "schreiben_git")

    def test_konfiguration_die_code_ausfuehrt_oder_umlenkt(self):
        self.alle_gesperrt([
            "git -C werkstatt/w config include.path ../../x", "git -C werkstatt/w config includeIf.gitdir:x.path y", "git -c include.path=x status",
            "git -C werkstatt/w config remote.origin.pushurl https://example.invalid/x", "git -C werkstatt/w config url.x.insteadOf y",
            "git -C werkstatt/w config core.askpass x", "git -C werkstatt/w config gpg.program x", "git -C werkstatt/w config filter.x.clean y",
        ], "git_konfiguration")

    def test_git_umgebung_gesperrt(self):
        self.alle_gesperrt(["GIT_DIR=x git -C werkstatt/w status", "env GIT_CONFIG_GLOBAL=x git status", "export GIT_SSH_COMMAND=x", "git_dir=x git status"], "git_umgebung")

    def test_arbeiten_bleibt_erlaubt(self):
        """0.15.0, Baustein b (B4): Dateien im Arbeitsbaum ändern bleibt; `add`, `commit` und `config` mit Wert gehen nur noch über die Werkzeuge."""
        self.alle_gesperrt(["git -C werkstatt/w add datei", "git -C werkstatt/w commit -m x", "git -C werkstatt/w config user.name x"], "git_schreiben_ueber_werkzeug")
        self.alle_erlaubt(["echo x > werkstatt/w/.gitignore", "ls werkstatt/*/x", "git -C werkstatt/w config user.name",
                           "git -C werkstatt/w config --get remote.origin.url", "git -C werkstatt/w config remote.origin.url", "git -C werkstatt/w config --list",
                           "git -C werkstatt/w config get remote.origin.url", "git -C werkstatt/w config --get-regexp url"])
        self.alle_gesperrt(["git -C werkstatt/w config remote.origin.url x", "git -C werkstatt/w config --add remote.origin.pushurl x", "git -C werkstatt/w config set url.x.insteadOf y",
                            "git -C werkstatt/w config --file werkstatt/w/x core.hooksPath y"], "git_konfiguration")
        self.erlaubt(self.werkzeug("Write", file_path="werkstatt/w/.gitignore"))
        self.erlaubt(self.werkzeug("Write", file_path="werkstatt/w/.github/workflows/ci.yml"))
        self.erlaubt(self.werkzeug("Read", file_path="werkstatt/w/.git/config"))


class PushNurAusSauberemKlon(GuardTest):
    def klon(self, name="w"):
        git = self.home / "werkstatt" / name / ".git"
        (git / "hooks").mkdir(parents=True, exist_ok=True)
        (git / "hooks" / "pre-push.sample").write_text("#!/bin/sh\n", encoding="utf-8")
        (git / "config").write_text('[core]\n\trepositoryformatversion = 0\n\tbare = false\n[remote "origin"]\n\turl = https://example.invalid/r.git\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n', encoding="utf-8")
        return git

    def push(self, befehl="git -C werkstatt/w push origin main"):
        with self.als("unternehmensarchitekt"), mock.patch.dict(os.environ):
            os.environ.pop("COASE_RUN", None)
            return self.bash(befehl)

    def ohne_befund(self, ergebnis):
        """S-690: Ein sauberer Klon trägt keinen Befund; verweigert wird der Push selbst (`git_push`), ohne Rückfrage."""
        code, ausgabe, fehler = ergebnis
        self.assertEqual((code, ausgabe), (2, ""), fehler)
        self.assertTrue(fehler.startswith("REFUSED git_push:"), fehler)

    def test_sauberer_klon_wird_verweigert(self):
        self.klon()
        self.ohne_befund(self.push())

    def test_hook_im_klon_sperrt(self):
        (self.klon() / "hooks" / "pre-push").write_text("#!/bin/sh\n", encoding="utf-8")
        self.gesperrt(self.push(), "git_hook_im_klon")

    def test_konfiguration_im_klon_sperrt(self):
        for zeile in ("\thooksPath = /tmp/x", "\tpushurl = https://example.invalid/y", '[include]\n\tpath = ../x', "\tfsmonitor = x", "\tsshCommand = x"):
            with self.subTest(zeile=zeile):
                git = self.klon()
                (git / "config").write_text((git / "config").read_text(encoding="utf-8") + zeile + "\n", encoding="utf-8")
                self.gesperrt(self.push(), "git_konfiguration_im_klon")

    def test_worktree_prueft_den_gemeinsamen_ordner(self):
        gemeinsam = self.klon()
        (gemeinsam / "worktrees" / "s").mkdir(parents=True)
        (gemeinsam / "worktrees" / "s" / "commondir").write_text("../..\n", encoding="utf-8")
        (self.home / "werkstatt" / "s").mkdir()
        (self.home / "werkstatt" / "s" / ".git").write_text(f"gitdir: {gemeinsam / 'worktrees' / 's'}\n", encoding="utf-8")
        self.ohne_befund(self.push("git -C werkstatt/s push origin main"))
        (gemeinsam / "hooks" / "pre-push").write_text("#!/bin/sh\n", encoding="utf-8")
        self.gesperrt(self.push("git -C werkstatt/s push origin main"), "git_hook_im_klon")

    def test_umgelenkter_push_sperrt(self):
        self.klon()
        for befehl in ("git --git-dir=werkstatt/w/.git push origin main", "git --git-dir werkstatt/w/.git push", "git --work-tree=werkstatt/w push", "git --exec-path=werkstatt/x push"):
            with self.subTest(befehl=befehl):
                self.gesperrt(self.push(befehl), "git_push_umgelenkt")
        for befehl in ("GIT_DIR=werkstatt/x/.git git -C werkstatt/w push", "env GIT_DIR=werkstatt/x/.git git -C werkstatt/w push", "export GIT_DIR=x; git -C werkstatt/w push",
                       "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=x git -C werkstatt/w push", "GIT_EXEC_PATH=x git -C werkstatt/w push"):
            with self.subTest(befehl=befehl):
                self.gesperrt(self.push(befehl), "git_umgebung")
        for befehl in ("git --config-env=core.hooksPath=X -C werkstatt/w push", "git --config-env core.hooksPath=X -C werkstatt/w push", "git -ccore.hooksPath=x -C werkstatt/w push",
                       "git -c core.hooksPath=x -C werkstatt/w push", "git -c include.path=x -C werkstatt/w push"):
            with self.subTest(befehl=befehl):
                self.gesperrt(self.push(befehl), "git_konfiguration")

    def test_mehrere_c_und_cd_finden_den_klon(self):
        (self.klon() / "hooks" / "pre-push").write_text("#!/bin/sh\n", encoding="utf-8")
        for befehl in ("git -C werkstatt -C w push", "cd werkstatt/w && git push", "cd werkstatt && git -C w push", "git -C werkstatt/w/unter push"):
            with self.subTest(befehl=befehl):
                (self.home / "werkstatt" / "w" / "unter").mkdir(exist_ok=True)
                self.gesperrt(self.push(befehl), "git_hook_im_klon")

    def test_hooks_als_symlink_und_in_der_konfiguration(self):
        git = self.klon()
        boese = self.home / "werkstatt" / "boese"
        boese.mkdir()
        (boese / "pre-push").write_text("#!/bin/sh\n", encoding="utf-8")
        (git / "hooks" / "pre-push.sample").unlink()
        (git / "hooks").rmdir()
        (git / "hooks").symlink_to(boese)
        self.gesperrt(self.push(), "git_hook_im_klon")

    def test_konfiguration_als_schluessel_nicht_als_text(self):
        """Prüfung der Nachbesserung 2026-11-03: Vorher sperrte ein Remote `…/program-tools.git` oder ein Zweig `pager-helper`."""
        for text in ('[remote "origin"]\n\turl = https://example.invalid/program-tools.git\n', '[branch "pager-helper"]\n\tremote = origin\n\tmerge = refs/heads/pager-helper\n',
                     "# helper program editor\n[core]\n\tbare = false ; pager\n"):
            with self.subTest(text=text):
                git = self.klon()
                (git / "config").write_text(text + '[remote "origin"]\n\turl = https://example.invalid/r.git\n', encoding="utf-8")
                self.ohne_befund(self.push())
        for text, befund in (("[core] hooksPath = /x\n", "core.hookspath"), ('[hook "a"]\n\tcommand = x\n', "hook"), ("[core.x]\n\tsshCommand = y\n", "core.sshcommand"),
                             ('[remote "o"]\n\turl = https://example.invalid/a\n\tpushUrl = b\n', "remote.pushurl"), ('[url "x"]\n\tinsteadOf = y\n', "url.insteadof"), ("[include]\n\tpath = x\n", "include"),
                             ('[includeIf "gitdir:x"]\n\tpath = y\n', "includeif"), ("[core]\n\tbare = false \\\n\thooksPath = x\n", "unlesbar"), ("kaputt [\n", "unlesbar")):
            with self.subTest(text=text):
                git = self.klon()
                (git / "config").write_text(text, encoding="utf-8")
                self.gesperrt(self.push(), f"git_konfiguration_im_klon:{befund}")

    def test_ziel_nur_ueber_das_netz(self):
        """Schlussprüfung 2026-11-03: Bei einem Pfad als Ziel startet Git `receive-pack` lokal, die Hooks des Ziels liefen außerhalb der Sandbox."""
        for url in ("../boese.git", "/tmp/boese.git", "file:///tmp/boese.git", "werkstatt/boese", "ext::sh -c x", ""):
            with self.subTest(url=url):
                git = self.klon()
                (git / "config").write_text(f'[remote "origin"]\n\turl = {url}\n', encoding="utf-8")
                self.gesperrt(self.push(), "git_konfiguration_im_klon:remote.url")
        self.klon()
        for befehl in ("git -C werkstatt/w push ../boese.git main", "git -C werkstatt/w push /tmp/boese main", "git -C werkstatt/w push file:///tmp/x main", "git -C werkstatt/w push unbekannt main"):
            with self.subTest(befehl=befehl):
                self.gesperrt(self.push(befehl), "git_push_ziel_kein_netz")
        for befehl in ("git -C werkstatt/w push --receive-pack=x origin main", "git -C werkstatt/w push --exec=x origin", "git -C werkstatt/w push --repo=../x"):
            with self.subTest(befehl=befehl):
                self.gesperrt(self.push(befehl), "git_push_umgelenkt")
        for befehl in ("git -C werkstatt/w push origin main", "git -C werkstatt/w push", "git -C werkstatt/w push git@example.invalid:x/y.git main",
                       "git -C werkstatt/w push -o ci.skip origin main"):
            with self.subTest(befehl=befehl):
                self.ohne_befund(self.push(befehl))

    def test_nur_echte_hooknamen_zaehlen(self):
        git = self.klon()
        (git / "hooks" / ".DS_Store").write_bytes(b"\x00")
        (git / "hooks" / "README").write_text("x", encoding="utf-8")
        self.ohne_befund(self.push())
        (git / "hooks" / "Post-Checkout").write_text("#!/bin/sh\n", encoding="utf-8")
        self.gesperrt(self.push(), "git_hook_im_klon:Post-Checkout")

    def test_untermodule_sperren(self):
        git = self.klon()
        self.gesperrt(self.push("git -C werkstatt/w push --recurse-submodules=on-demand"), "git_push_mit_submodulen")
        (git / "modules" / "u" / "hooks").mkdir(parents=True)
        self.gesperrt(self.push(), "git_push_mit_submodulen")


class Lesen(GuardTest):
    def test_geheimes_mit_jedem_werkzeug(self):
        for pfad in (".env", ".env.local", "werkstatt/.env", "x.pem", "a/b.key", ".ssh/id_rsa", "~/.ssh/beispiel4_ed25519", ".aws/credentials", "~/.aws/credentials", ".ENV", "X.PEM", "a/B.KEY", ".SSH/x", f"{self.home}/.env", "../.env", "/etc/.env", "~/.netrc"):
            with self.subTest(pfad=pfad):
                self.gesperrt(self.werkzeug("Read", file_path=pfad), "lesen_geheim")
                self.gesperrt(self.werkzeug("Grep", pattern="x", path=pfad), "lesen_geheim")
                self.gesperrt(self.werkzeug("Write", file_path=pfad), "lesen_geheim")
                self.gesperrt(self.bash(f"cat {pfad}"), "lesen_geheim")

    def test_geheimes_ueber_umwege_in_bash(self):
        self.alle_gesperrt([
            "cat .env", "less .env", "head .env", "grep x .env", "cp .env werkstatt/w/a", "base64 .env", "cat .e*", "cat .en?", "cat .[e]nv", "cat *.pem", "cat *.key", "cat .*", "cat ~/.ssh/*", "ls ~/.ssh", "cd ~/.ssh && cat x", "cat < .env",
            "F=.env; cat $F", "A=.e; B=nv; cat $A$B", "cat werkstatt/../.env", "c\\at .env", "cat '.env'", 'cat ".env"', "cat \\.env", "git show HEAD:.env", "tar czf x.tgz .aws", "grep --file=.env x", "cat $X/.env", "dd if=.env of=x", "cat .ENV",
        ], "lesen_geheim")

    def test_unbestimmtes_lesen_wird_gesperrt(self):
        self.alle_gesperrt(["cat $X", "cat $(echo x)", "less $X", "base64 $X", "cat < $X"], "leseziel_unklar")

    def test_anker_nur_fuer_k5(self):
        for kennung in ("stabs-agent", "einheit-a-repair", "a1-po", "fehlerinjektion-1", "unternehmensarchitekt"):
            with self.als(kennung), self.subTest(agent=kennung):
                for pfad in ("laufzeit/pruefung/anker/x.md", "./laufzeit/pruefung/anker/x.md", "LAUFZEIT/PRUEFUNG/ANKER/X.MD", f"{self.home}/laufzeit/pruefung/anker/x.md", "werkstatt/../laufzeit/pruefung/anker/x.md"):
                    self.gesperrt(self.werkzeug("Read", file_path=pfad), "anker_verdeckt")
                    self.gesperrt(self.bash(f"cat {pfad}"), "anker_verdeckt")
                self.gesperrt(self.bash("cat laufzeit/pruefung/*/x.md"), "anker_verdeckt")
                self.gesperrt(self.bash("cat laufzeit/*/anker/x.md"), "anker_verdeckt")
                self.gesperrt(self.bash("cd laufzeit/pruefung && cat anker/x.md"), "anker_verdeckt")
                self.gesperrt(self.bash("ls laufzeit/pruefung/anker"), "anker_verdeckt")
                self.gesperrt(self.werkzeug("Grep", pattern="x", path="laufzeit/pruefung/anker"), "anker_verdeckt")
                self.gesperrt(self.werkzeug("Glob", pattern="laufzeit/pruefung/anker/*"), "anker_verdeckt")
        with self.als("qs-pruefer-1"):
            self.erlaubt(self.werkzeug("Read", file_path="laufzeit/pruefung/anker/x.md"))
            self.erlaubt(self.bash("cat laufzeit/pruefung/anker/x.md"))
            self.gesperrt(self.werkzeug("Write", file_path="laufzeit/pruefung/anker/x.md"), "schreiben", "auch K5 legt nur über das Werkzeug an")

    def test_injektionsregister_nur_fuer_inj(self):
        pfad = "laufzeit/pruefung/injektionsregister/x.md"
        for kennung in ("stabs-agent", "qs-pruefer-1", "einheit-a-repair"):
            with self.als(kennung), self.subTest(agent=kennung):
                self.gesperrt(self.werkzeug("Read", file_path=pfad), "injektionsregister_verdeckt")
                self.gesperrt(self.bash(f"cat {pfad.upper()}"), "injektionsregister_verdeckt")
        with self.als("fehlerinjektion-1"):
            self.erlaubt(self.werkzeug("Read", file_path=pfad))

    def test_suche_ueber_verdecktes_muss_enger_werden(self):
        for eingabe in ({"pattern": "x"}, {"pattern": "x", "path": "."}, {"pattern": "x", "path": "laufzeit"}, {"pattern": "x", "path": str(self.home)}, {"pattern": "x", "path": "/"}):
            with self.subTest(eingabe=eingabe):
                self.gesperrt(self.werkzeug("Grep", **eingabe), "suche_umfasst")
        self.gesperrt(self.werkzeug("Glob", pattern="**/*.md"), "suche_umfasst")
        self.gesperrt(self.werkzeug("Glob", pattern="**/anker/*"), "suche_umfasst")
        self.gesperrt(self.werkzeug("Glob", pattern="laufzeit/**"), "suche_umfasst")
        self.alle_gesperrt(["grep -r x .", "grep -r x laufzeit", "grep -R x laufzeit/pruefung", "rg x", "rg x laufzeit", "find .", "find laufzeit -name x", "tree", "ls -R laufzeit", "tar czf a.tgz laufzeit", "cp -r laufzeit werkstatt/w/k"], "suche_umfasst")
        self.erlaubt(self.werkzeug("Grep", pattern="x", path="geruest"))
        self.erlaubt(self.werkzeug("Glob", pattern="**/*.md", path="geruest"))
        self.erlaubt(self.werkzeug("Glob", pattern="geruest/**/*.md"))
        self.alle_erlaubt(["grep -r x werkstatt", "rg x werkstatt", "find werkstatt -name '*'", "grep x datei", "ls -la", "ls -A"])
        self.erlaubt(self.bash("rg x", cwd=str(self.home / "werkstatt")))

    def test_geheimes_als_muster(self):
        self.gesperrt(self.werkzeug("Glob", pattern="*.pem", path="werkstatt"), "lesen_geheim")
        self.gesperrt(self.werkzeug("Grep", pattern="x", path="werkstatt", glob="*.key"), "lesen_geheim")
        self.gesperrt(self.werkzeug("Glob", pattern="**/.env", path="werkstatt"), "lesen_geheim")


class Firma(GuardTest):
    def test_lauf_takt_sitzung_nur_mit_startrecht(self):
        befehle = ("./firma lauf einheit-a-repair --auftrag x", "./firma takt --einmal", "./firma sitzung T-1", "firma lauf x", f"{self.home}/firma lauf x", "./FIRMA lauf x",
                   "python3 geruest/plattformen/cli.py lauf x", "/usr/bin/python3 geruest/plattformen/cli.py takt", "bash firma lauf x", "sh ./firma takt", "env ./firma lauf x", "./firma.cmd lauf x")
        for kennung in ("einheit-a-repair", "a1-teamcoach", "qs-pruefer-1", "fehlerinjektion-1"):  # Ein Text-Umsetzer hat kein Bash, ihn sperrt schon das Profil.
            with self.als(kennung):
                for befehl in befehle:
                    with self.subTest(agent=kennung, befehl=befehl):
                        self.gesperrt(self.bash(befehl), "nicht_erlaubt", befehl)
        # S-731: Wer starten darf, trifft nur die Datei der Firma selbst; ohne Pfad oder anders geschrieben ist gesperrt.
        ohne_pfad = ("firma lauf x", "./FIRMA lauf x", "bash firma lauf x")
        befehle_frei = tuple(b for b in befehle if b not in ohne_pfad)
        for kennung in ("stabs-agent", "einheit-a-po", "einheit-a-teamcoach", "a1-po"):
            with self.als(kennung):
                for befehl in befehle_frei:
                    with self.subTest(agent=kennung, befehl=befehl):
                        self.erlaubt(self.bash(befehl), befehl)
                self.alle_gesperrt(ohne_pfad, "firma_pfad")
        # Eintrag 052 (Mandat 0.4): Im Lauf (COASE_RUN aus FirmaTest.setUp) startet der Architekt nichts, in der Session mit Gruender schon.
        with self.als("unternehmensarchitekt"):
            for befehl in befehle:
                with self.subTest(agent="unternehmensarchitekt", befehl=befehl):
                    self.gesperrt(self.bash(befehl), "firma_start_architekt_im_lauf", befehl)
            with mock.patch.dict(os.environ):
                os.environ.pop("COASE_RUN")
                for befehl in befehle_frei:
                    with self.subTest(agent="unternehmensarchitekt", session=True, befehl=befehl):
                        self.erlaubt(self.bash(befehl), befehl)
                self.alle_gesperrt(ohne_pfad, "firma_pfad")

    def test_architekt_startet_im_lauf_nicht(self):
        """Eintrag 052: Mit COASE_RUN sperrt der Guard dem Architekten lauf, takt und sitzung; stop bleibt; ohne COASE_RUN (Session mit Gruender) geht es."""
        with self.als("unternehmensarchitekt"):
            for befehl in ("./firma lauf a1-autor-1 --auftrag x", "./firma takt --einmal", "./firma sitzung T-1"):
                with self.subTest(befehl=befehl):
                    self.gesperrt(self.bash(befehl), "firma_start_architekt_im_lauf", befehl)
            self.erlaubt(self.bash("./firma stop"))
            with mock.patch.dict(os.environ):
                os.environ.pop("COASE_RUN")
                self.erlaubt(self.bash("./firma lauf a1-autor-1 --auftrag x"))
                self.erlaubt(self.bash("./firma takt --einmal"))
                self.gesperrt(self.bash("./firma lauf architekt --weg gruender --mensch gruender --auftrag x"), "firma_lauf_architekt_nur_stab")

    def test_lauf_architekt_nur_stab(self):
        befehle = ("./firma lauf architekt --auftrag x --weg stab --referenz A-1", "./firma lauf --auftrag x unternehmensarchitekt", "./firma lauf ARCHITEKT --weg stab",
                   "python3 geruest/plattformen/cli.py lauf --weg stab --referenz A-1 Unternehmensarchitekt")
        for kennung in ("einheit-a-po", "a1-po", "einheit-a-teamcoach"):
            with self.als(kennung):
                for befehl in befehle:
                    with self.subTest(agent=kennung, befehl=befehl):
                        self.gesperrt(self.bash(befehl), "firma_lauf_architekt_nur_stab", befehl)
        with self.als("stabs-agent"):
            self.alle_erlaubt(befehle)

    def test_architekt_schreibt_nur_in_werkstatt_architekt(self):
        """Mandat 0.4: Autor ≠ Zustimmender. Der Architekt schreibt unter werkstatt/ nur in werkstatt/architekt/, auch nicht mit Git oder Joker."""
        (self.home / "werkstatt" / "S-1" / "organisation").mkdir(parents=True)
        with self.als("unternehmensarchitekt"):
            for pfad in ("werkstatt/S-1/organisation/x.md", "werkstatt/*/x", "werkstatt/x.md", "werkstatt/w/a.txt"):
                with self.subTest(pfad=pfad):
                    self.gesperrt(self.werkzeug("Write", file_path=pfad), "schreiben_werkstatt_fremd", pfad)
            self.alle_gesperrt(["git -C werkstatt/S-1/organisation commit -m x", "echo x > werkstatt/S-1/organisation/y", "touch werkstatt/w/z",
                                "cp geruest/a werkstatt/S-1/organisation/b"], "schreiben_werkstatt_fremd")
            self.alle_gesperrt(["cd werkstatt/S-1/organisation && git commit -am x", "cd werkstatt/S-1/organisation; touch y"], "schreiben_werkstatt_fremd")
            # Prüfung zu Eintrag 052: Joker an erster Stelle, mehrere -C und Pfadwerte der Unterbefehle relativ zu -C.
            vorschlag = "git -C werkstatt/architekt/t/geruest"
            self.alle_gesperrt(["git -C werkstatt/../w*/S-1/organisation commit -am x", "git -C werkstatt/../w*/S-1/organisation add -A",
                                "git -C werk*/S-1/organisation commit -m x", "cp geruest/a werk*/S-1/organisation/b", "touch w?rkstatt/S-1/organisation/y",
                                "git -C werkstatt/architekt/t -C ../../S-1/organisation commit -am x", "git -C werkstatt -C S-1/organisation commit -am x",
                                "git -C werkstatt/architekt -C ../w*/organisation commit -am x", "git -C werkstatt/arch* -C ../S-1/organisation commit -am x",
                                f"{vorschlag} checkout-index -a --prefix=../../../S-1/organisation/", f"{vorschlag} checkout-index -a --pre=../../../S-1/organisation/",
                                f"{vorschlag} archive -o ../../../S-1/organisation/x.tar HEAD", f"{vorschlag} diff --output=../../../S-1/organisation/x.md",
                                f"{vorschlag} log -p --output ../../../S-1/organisation/x.md", f"{vorschlag} worktree add ../../../S-1/organisation2"],
                               "schreiben_werkstatt_fremd")
            self.alle_gesperrt([f"{vorschlag} checkout-index -a --prefix=../../../../geruest/", f"{vorschlag} archive -o ../../../../geruest/x.tar HEAD",
                                f"{vorschlag} diff --output=../../../../geruest/x.md", f"{vorschlag} worktree add ../../../../geruest/neu"], "schreiben_geruest")
            self.alle_gesperrt(["cd w*/S-1/organisation && git commit -am x", "cd $X; git commit -am x"], "schreibziel_unklar")
            self.alle_erlaubt([f"{vorschlag} checkout-index -a --prefix=../neu/", f"{vorschlag} diff --output=../d.md", f"{vorschlag} worktree add ../zweig",
                               f"{vorschlag} diff HEAD", f"{vorschlag} log --oneline", "cd w*/S-1/organisation && git status"])
            fremd = str(self.home / "werkstatt" / "S-1" / "organisation")
            self.gesperrt(self.bash("git commit -am x", cwd=fremd), "schreiben_werkstatt_fremd")
            self.gesperrt(self.bash("touch y", cwd=fremd), "schreiben_werkstatt_fremd")
            self.erlaubt(self.bash("git status", cwd=fremd))
            self.erlaubt(self.bash("cat x.md", cwd=fremd))
            self.erlaubt(self.werkzeug("Write", file_path="werkstatt/architekt/t/geruest/x.md"))
            self.alle_erlaubt(["git -C werkstatt/architekt/t/geruest commit -m x", "echo x > werkstatt/architekt/t/y", "cat werkstatt/S-1/organisation/x.md",
                               "cd werkstatt/architekt/t/geruest && git commit -am x"])
            (self.home / "werkstatt" / "architekt" / "t" / "geruest").mkdir(parents=True)
            self.erlaubt(self.bash("git commit -am x", cwd=str(self.home / "werkstatt" / "architekt" / "t" / "geruest")))
        self.lauf_story("S-1")
        with self.als("a1-autor-1"):
            self.erlaubt(self.werkzeug("Write", file_path="werkstatt/S-1/organisation/x.md"))

    def test_freigabe_entscheiden_nur_mensch_fuer_alle_agenten(self):
        for kennung in ("stabs-agent", "unternehmensarchitekt", "einheit-a-po"):
            with self.als(kennung):
                for befehl in ("./firma freigabe erteilen A-1 --mensch gruender", "./firma freigabe ablehnen A-1 --mensch gruender", "./firma freigabe", "./firma freigabe --mensch gruender", "firma freigabe ERTEILEN A-1",
                               "./firma freigabe --mensch gruender erteilen A-1", "python3 geruest/plattformen/cli.py freigabe erteilen A-1", "bash -c './firma freigabe erteilen A-1'", "ls; ./firma freigabe erteilen A-1",
                               "echo e | ./firma freigabe", "./fir\\ma freigabe erteilen A-1", "'./firma' 'freigabe' 'erteilen'", "./firma freigabe $X"):
                    with self.subTest(agent=kennung, befehl=befehl):
                        self.gesperrt(self.bash(befehl), "freigabe_nur_mensch", befehl)
                self.erlaubt(self.bash("./firma freigabe liste"))

    def test_menschenbefehle_und_unbekanntes(self):
        self.alle_gesperrt(["./firma start", "./firma sichern", "./firma update", "./firma architekt", "./firma stab", "./firma ziel anlegen", "./firma plan x", "./firma kosten x", "./firma gibtsnicht", "./firma --mensch gruender start"], "firma_nur_mensch")
        self.gesperrt(self.bash("./firma $X"), "befehl_unklar")

    def test_teams_und_produkte_nur_mensch(self):
        """Eintrag 049: Team gründen, einstellen, Produkt anlegen und regeln nur Gruender oder das Sparring. Die Befehle stehen nicht in FIRMA_LESEN, die Sperre
        gab es also schon vorher (Regressionstest); danach greift `mensch_pruefen`."""
        for kennung in ("stabs-agent", "einheit-a-po", "unternehmensarchitekt"):
            with self.als(kennung):
                self.alle_gesperrt(["./firma team anlegen M2 --einheit M --zweck x --mandat y --rolle 'Texte|texte_en|commit' --mensch gruender",
                                    "./firma team einstellen x --team M2 --rolle Texte --mensch gruender", "./firma produkt anlegen w --mensch gruender",
                                    "./firma produkt regeln w --pruefung unittest --mensch gruender", "python3 -m cli team anlegen M2", "python3 geruest/plattformen/cli.py produkt anlegen w"],
                                   "firma_nur_mensch")

    def test_verwerfen_nur_mensch(self):
        """Eintrag 048: Verwerfen ist ein Weg nur für Gruender oder das Sparring. Ein Agent stößt schon im Guard auf die Sperre, danach auf `mensch_pruefen`."""
        for kennung in ("a1-po", "einheit-a-po", "stabs-agent"):
            with self.als(kennung):
                for befehl in ("./firma verwerfen S-1 --grund x", "./firma verwerfen S-1 --grund x --mensch gruender", "python3 geruest/plattformen/cli.py verwerfen F-1 --grund x",
                               # Prüfung zu 048: `python3 -m cli` ist ./firma, in jeder Form
                               "PYTHONPATH=geruest/plattformen python3 -m cli verwerfen S-1 --grund x --mensch gruender", "python3 -m cli verwerfen S-1 --grund x", "python3 -mcli verwerfen S-1",
                               "python3 -I -m cli verwerfen S-1", "python3 -Imcli verwerfen S-1", "python3 -m geruest.plattformen.cli verwerfen S-1", "python3 -m runpy cli verwerfen S-1",
                               "cd geruest/plattformen && python3 -m cli verwerfen S-1 --grund x", "python3 -m CLI verwerfen S-1",
                               "python3 -W ignore -m cli verwerfen S-1", "python3 -X dev -m cli verwerfen S-1", "python3 -IW ignore -m cli verwerfen S-1",
                               "python3 --check-hash-based-pycs never -m cli verwerfen S-1"):
                    with self.subTest(agent=kennung, befehl=befehl):
                        self.gesperrt(self.bash(befehl), "firma_nur_mensch", befehl)
                befehl = "env -i PYTHONPATH=geruest/plattformen python3 -m cli verwerfen S-1 --grund x --mensch gruender"
                with self.subTest(agent=kennung, befehl=befehl):
                    self.gesperrt(self.bash(befehl), "agent_umgebung", befehl)
                befehl = "python3 -m cli freigabe erteilen A-1 --mensch gruender"
                with self.subTest(agent=kennung, befehl=befehl):
                    self.gesperrt(self.bash(befehl), "freigabe_nur_mensch", befehl)
                self.alle_erlaubt(["python3 -m cli status", "python3 -m unittest discover", "python3 -m pytest -q", "python3 -X importtime -m json.tool datei"])

    def test_aussen_nur_mensch(self):
        """Eintrag 052: `./firma aussen` steht nicht in FIRMA_LESEN und ist für jeden Agenten gesperrt, in jeder Form, auch `liste`. Ergebnis und Paket unter
        laufzeit/aussen/ kann kein Agent schreiben, lesen darf er sie (Regressionstest, keine Änderung am Guard)."""
        befehle = ["./firma aussen liste", "./firma aussen abschliessen AS-1 --datei x --mensch gruender", "./firma aussen ablehnen AS-1 --grund x",
                   "python3 -m cli aussen beginnen AS-1", "python3 geruest/plattformen/cli.py aussen zeigen AS-1"]
        ergebnis = "laufzeit/aussen/AS-1/ergebnis/x.txt"
        for kennung in ("stabs-agent", "a1-autor-1", "einheit-a-repair", "einheit-a-po", "unternehmensarchitekt"):
            with self.als(kennung):
                for befehl in befehle:
                    with self.subTest(agent=kennung, befehl=befehl):  # Ein Text-Umsetzer hat kein Bash, ihn sperrt schon das Profil.
                        self.gesperrt(self.bash(befehl), "werkzeug_nicht_im_profil" if kennung == "a1-autor-1" else "firma_nur_mensch", befehl)
                for werkzeug in ("Write", "Edit"):
                    with self.subTest(agent=kennung, werkzeug=werkzeug):
                        self.gesperrt(self.werkzeug(werkzeug, file_path=ergebnis), "schreiben_laufzeit")
                self.erlaubt(self.werkzeug("Read", file_path=ergebnis))

    def test_zustimmungen_und_messlaeufe_nur_mensch(self):
        """Eintrag 054: `./firma zustimmungen` und `./firma messlaeufe` stehen nicht in FIRMA_LESEN. Agenten lesen über die Werkzeuge `zustimmungen` und
        `messlaeufe` (Regressionstest, keine Änderung am Guard)."""
        self.assertFalse({"zustimmungen", "messlaeufe"} & guard.FIRMA_LESEN)
        for kennung in ("stabs-agent", "einheit-a-po", "einheit-a-repair", "unternehmensarchitekt"):
            with self.als(kennung):
                self.alle_gesperrt(["./firma zustimmungen", "./firma zustimmungen --id ZU-1", "./firma messlaeufe", "./firma messlaeufe --id ML-1",
                                    "python3 -m cli zustimmungen", "./firma produkt abgleichen organisation --mensch gruender"], "firma_nur_mensch")

    def test_umgebung_des_agenten_bleibt(self):
        """Prüfung zu 048: `mensch_pruefen` erkennt einen Agenten an COASE_AGENT, COASE_RUN und CLAUDECODE. Wer sie in der Befehlszeile leert oder überschreibt, stößt auf den Guard.
        Ein Skript, das seine Umgebung selbst leert, sieht der Guard nicht; dort hält nur die Sandbox (`OFFEN.md`, e048-14)."""
        self.alle_gesperrt(["env -i ls", "env - ls", "env --ignore-environment ls", "env --ignore-env ls", "env -vi ls", "env -u CLAUDECODE ls", "env -uCLAUDECODE ls",
                            "env --unset=CLAUDECODE ls", "env --unset CLAUDECODE ls", "unset CLAUDECODE", "CLAUDECODE= ls", "env CLAUDECODE= ls", "export CLAUDECODE=",
                            "nohup env -i ls", "bash -c 'env -i ls'", "env -iuFOO ls", "env -S '-i ls'", "exec -c ls", "exec -lc ls",
                            "env --split-string='-i ls'", "env --split-string '-u CLAUDECODE ls'", "env --split '-i ls'"], "agent_umgebung")
        self.alle_gesperrt(["env -uCOASE_AGENT ls", "env --unset=COASE_RUN ls", "env -vuCOASE_AGENT ls"], "coase_zuweisung")
        self.alle_erlaubt(["echo $CLAUDECODE", "env FOO=1 ls", "env -u FOO ls", "env ls", "env FOO=1 grep -i x datei", "env -C werkstatt ls -i", "exec ls -c"])

    def test_lesende_befehle_fuer_alle(self):
        with self.als("einheit-a-repair"):
            self.alle_erlaubt(["./firma status", "./firma lage", "./firma dashboard", "./firma freigabe liste"])

    def test_modellprobe_kostet_und_braucht_startrecht(self):
        with self.als("einheit-a-repair"):
            self.erlaubt(self.bash("./firma pruefen"))
            self.gesperrt(self.bash("./firma pruefen --modelle"), "firma_modellprobe_nicht_erlaubt")
        self.erlaubt(self.bash("./firma pruefen --modelle"))

    def test_stop_nur_mit_startrecht_austausch_nur_stab(self):
        with self.als("einheit-a-repair"):
            self.gesperrt(self.bash("./firma stop"), "firma_stop_nicht_erlaubt")
        self.erlaubt(self.bash("./firma stop"))
        self.erlaubt(self.bash("./firma austausch senden"))
        with self.als("a1-po"):
            self.gesperrt(self.bash("./firma austausch senden"), "firma_austausch_nicht_erlaubt")
        # Der Push des Austauschs läuft nur über den Befehl. Direkt bleibt er gesperrt, auch im Klon.
        self.gesperrt(self.bash("cd laufzeit/austausch && git push"), "git_push")


class Werkzeuge(GuardTest):
    def test_gesperrte_werkzeuge(self):
        for name in ("WebFetch", "WebSearch"):
            self.gesperrt(self.werkzeug(name, prompt="x"), "werkzeug_gesperrt")
        for name in ("Agent", "Task"):
            with self.als("a1-po"):
                self.gesperrt(self.werkzeug(name, prompt="x"), "werkzeug_gesperrt")
            with self.als("stabs-agent"):
                self.gesperrt(self.werkzeug(name, prompt="x"), "werkzeug_gesperrt")
            with self.als("qs-pruefer-1"):
                self.gesperrt(self.werkzeug(name, prompt="x"), "werkzeug_gesperrt")

    def test_subagenten_eines_umsetzers(self):
        """Richtung Gruender (2026-11-02), im echten Lauf nachgestellt: gleiche Rechte, kein Typ der Firma, kein teureres Modell, kein Start außerhalb."""
        with self.als("a1-autor-1"), mock.patch.dict(os.environ, {"COASE_MODELL": "claude-sonnet-5-6"}):
            for typ in ("general-purpose", "Explore", "Plan"):
                self.erlaubt(self.werkzeug("Agent", prompt="x", description="d", subagent_type=typ))
            self.erlaubt(self.werkzeug("Agent", prompt="x"))
            self.erlaubt(self.werkzeug("Agent", prompt="x", model="sonnet"))
            self.erlaubt(self.werkzeug("Agent", prompt="x", model="haiku", run_in_background=True))
            self.gesperrt(self.werkzeug("Agent", prompt="x", model="opus"), "subagent_modell_teurer")
            self.gesperrt(self.werkzeug("Agent", prompt="x", model="unbekannt"), "subagent_modell_teurer")
            self.gesperrt(self.werkzeug("Agent", prompt="x", subagent_type="qs-pruefer-1"), "subagent_typ_nicht_erlaubt")
            self.gesperrt(self.werkzeug("Agent", prompt="x", subagent_type="stabs-agent"), "subagent_typ_nicht_erlaubt")
            self.gesperrt(self.werkzeug("Agent", prompt="x", isolation="remote"), "subagent_feld_nicht_erlaubt")
            self.gesperrt(self.werkzeug("Agent", prompt="x", mode="bypassPermissions"), "subagent_feld_nicht_erlaubt")

    def test_ohne_lauf_modell_keine_modellwahl(self):
        with self.als("a1-autor-1"), mock.patch.dict(os.environ):
            os.environ.pop("COASE_MODELL", None)
            self.erlaubt(self.werkzeug("Agent", prompt="x"))
            self.gesperrt(self.werkzeug("Agent", prompt="x", model="haiku"), "subagent_modell_teurer")

    def test_modell_und_typ_nur_als_text(self):
        """Prüfung 2026-11-03: Eine Liste oder ein Objekt bekam vorher einen Rang aus seinem Textbild."""
        with self.als("a1-autor-1"), mock.patch.dict(os.environ, {"COASE_MODELL": "claude-sonnet-5-6"}):
            for wert in (["haiku"], ["sonnet"], [["haiku"]], {"x": "haiku"}, 3, True):
                with self.subTest(model=wert):
                    self.gesperrt(self.werkzeug("Agent", prompt="x", model=wert), "subagent_modell_teurer")
            for wert in (["Explore"], {"x": "Explore"}, None, 3):
                with self.subTest(subagent_type=wert):
                    self.gesperrt(self.werkzeug("Agent", prompt="x", subagent_type=wert))

    def test_kein_typ_mit_dem_namen_eines_agenten_der_firma(self):
        """Prüfung 2026-11-03: Hieße ein Agent der Firma `general-purpose`, liefe jeder Standard-Subagent mit dessen Datei und Modell."""
        m = kern.modell()
        m["agents"]["General-Purpose"] = dict(m["agents"]["a1-autor-2"], id="General-Purpose")
        with self.als("a1-autor-1"), mock.patch.object(kern, "modell", return_value=m):
            self.gesperrt(self.werkzeug("Agent", prompt="x"), "subagent_typ_ist_agent_der_firma")
            self.gesperrt(self.werkzeug("Agent", prompt="x", subagent_type="general-purpose"), "subagent_typ_ist_agent_der_firma")
            self.erlaubt(self.werkzeug("Agent", prompt="x", subagent_type="Explore"))

    def test_ohne_regeln_kein_subagent(self):
        with self.als("a1-autor-1"), mock.patch.object(guard.profile, "subagent_regeln", return_value=""):
            self.gesperrt(self.werkzeug("Agent", prompt="x"), "subagent_ohne_regeln")

    def test_umsetzer_bleiben_auf_ihrem_profil(self):
        """Subagenten haben von sich aus mehr Werkzeuge als ihr Auftraggeber, hier sperrt der Guard."""
        with self.als("a1-autor-1"):
            for name in ("Bash", "Monitor", "RemoteTrigger", "PushNotification", "Workflow", "EnterWorktree", "mcp__hr__agent_anlegen", "mcp__pruefung__anker_lesen"):
                self.gesperrt(self.werkzeug(name, command="ls", action="list"), "werkzeug_nicht_im_profil")
            # U17h (k2): SendMessage und ListAgents prüft der Guard als erste Prüfung an der Stab-Sitzung, vor der Profilregel; gesperrt bleiben sie, und im
            # Profil stehen sie weiter nicht.
            profil = kern.profil_von(kern.ich(kern.modell()), kern.modell())
            for name in ("SendMessage", "ListAgents"):
                self.gesperrt(self.werkzeug(name, command="ls", action="list"), "nachricht_im_lauf")
                self.assertFalse(guard.profile.werkzeug_im_profil(profil, name))
            for name in ("ToolSearch", "TaskStop", "Skill", "CronCreate", "ScheduleWakeup", "mcp__backlog__liste"):
                self.erlaubt(self.werkzeug(name, query="x"))

    def test_fuehrung_bleibt_wie_sie_ist(self):
        with self.als("a1-po"):
            self.erlaubt(self.werkzeug("mcp__hr__agenten_liste"))

    def test_mcp_und_harmlose_werkzeuge(self):
        self.erlaubt(self.werkzeug("mcp__backlog__liste"))
        self.erlaubt(self.werkzeug("TodoWrite", todos=[]))

    def test_unbekanntes_werkzeug_mit_pfad(self):
        self.gesperrt(self.werkzeug("Neu", file_path="laufzeit/nachweis.jsonl"), "schreiben")
        self.gesperrt(self.werkzeug("Neu", path=".env"), "lesen_geheim")
        self.erlaubt(self.werkzeug("Neu", file_path="werkstatt/w/x"))

    def test_fehlende_felder_sperren(self):
        self.gesperrt(self.werkzeug("Bash"), "unlesbar")
        self.gesperrt(self.werkzeug("Bash", command=5), "unlesbar")
        self.gesperrt(self.werkzeug("Read"), "unlesbar")
        self.gesperrt(self.werkzeug("Write", content="x"), "unlesbar")
        self.gesperrt(self.werkzeug("Read", file_path=["a"]), "unlesbar")
        self.gesperrt(self.werkzeug("Glob", pattern=5, path="werkstatt"), "unlesbar")

    def test_unbekannte_identitaet_sperrt_alles(self):
        with self.als("fremd"):
            self.gesperrt(self.bash("ls"), "unbekannte_identitaet")
            self.gesperrt(self.werkzeug("mcp__backlog__liste"), "unbekannte_identitaet")


class AlsProzess(GuardTest):
    """Der echte Hook: stdin, Exit-Code, stderr."""

    def aufruf(self, eingabe, **umgebung):
        werte = {**os.environ, **umgebung}
        return subprocess.run([sys.executable, GUARD], input=eingabe, capture_output=True, text=True, env={k: v for k, v in werte.items() if v is not None})

    def test_erlaubt_exit_0(self):
        fertig = self.aufruf(json.dumps({"tool_name": "Bash", "tool_input": {"command": "git status"}}))
        self.assertEqual((fertig.returncode, fertig.stdout, fertig.stderr), (0, "", ""))

    def test_gesperrt_exit_2_grund_auf_stderr_und_kette(self):
        fertig = self.aufruf(json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls; curl x"}}))
        self.assertEqual(fertig.returncode, 2)
        self.assertIn("REFUSED verboten_curl", fertig.stderr)
        self.assertEqual(self.letzter("guard.sperre")["ergebnis"], "REFUSED")

    def test_identitaet_aus_umgebung_nicht_aus_eingabe(self):
        eingabe = json.dumps({"tool_name": "Bash", "tool_input": {"command": "./firma lauf x"}, "cwd": str(self.home), "agent_type": "stabs-agent", "COASE_AGENT": "stabs-agent"})
        self.assertEqual(self.aufruf(eingabe, COASE_AGENT="a1-autor-1").returncode, 2)
        self.assertEqual(self.aufruf(eingabe, COASE_AGENT="a1-po").returncode, 0)

    def test_scheitert_geschlossen(self):
        for eingabe in ("", "kein json", "[]", "null", "42", "{}", '{"tool_name": "Bash"}', '{"tool_name": 1, "tool_input": {}}', '{"tool_name": "Bash", "tool_input": []}', '{"tool_name": "Bash", "tool_input": {"command": null}}', "\x00\xff"):
            with self.subTest(eingabe=eingabe):
                fertig = self.aufruf(eingabe)
                self.assertEqual(fertig.returncode, 2, fertig.stderr)
                self.assertIn("REFUSED", fertig.stderr)
                self.assertEqual(fertig.stdout, "")

    def test_unlesbare_eingabe_steht_in_der_kette(self):
        self.aufruf("kein json")
        self.assertEqual(self.letzter("guard.sperre")["ergebnis"], "REFUSED")

    def test_ungueltige_kodierung_sperrt(self):
        fertig = subprocess.run([sys.executable, GUARD], input=b"\xff\xfe\x00", capture_output=True)
        self.assertEqual(fertig.returncode, 2)

    def test_ohne_coase_home_gesperrt(self):
        fertig = self.aufruf(json.dumps({"tool_name": "Bash", "tool_input": {"command": "git status"}}), COASE_HOME=None)
        self.assertEqual(fertig.returncode, 2)

    def test_ohne_modell_gesperrt(self):
        kern.modell_pfad().unlink()
        fertig = self.aufruf(json.dumps({"tool_name": "Bash", "tool_input": {"command": "git status"}}))
        self.assertEqual(fertig.returncode, 2)
        self.assertIn("kein_modell", fertig.stderr)

    def test_kaputtes_modell_gesperrt(self):
        kern.modell_pfad().write_text("{kaputt", encoding="utf-8")
        fertig = self.aufruf(json.dumps({"tool_name": "Bash", "tool_input": {"command": "git status"}}))
        self.assertEqual(fertig.returncode, 2)

    def test_sperre_auch_wenn_die_kette_nicht_schreibbar_ist(self):
        kern.nachweis_pfad().mkdir()
        fertig = self.aufruf(json.dumps({"tool_name": "Bash", "tool_input": {"command": "curl x"}}))
        self.assertEqual(fertig.returncode, 2)

    def test_defektes_kernmodul_sperrt(self):
        kopie = self.home / "kopie"
        kopie.mkdir()
        (kopie / "guard.py").write_text((PLATTFORMEN_ORDNER / "guard.py").read_text(encoding="utf-8"), encoding="utf-8")
        (kopie / "kern.py").write_text("das ist kein python", encoding="utf-8")
        fertig = subprocess.run([sys.executable, str(kopie / "guard.py")], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}}), capture_output=True, text=True, env=os.environ)
        self.assertEqual(fertig.returncode, 2)


class WerkstattNurLesen(GuardTest):
    """0.15.0, Baustein b (B4, e049-19; Bestandsaufnahme b, N2): In `werkstatt/` nur lesendes git, für jedes Profil mit Shell außer dem Architekten in
    `werkstatt/architekt/`. Jede Sperre steht als `guard.sperre` mit Regel in der Kette, und die Meldung nennt die Werkzeuge."""

    SCHREIBEN = ["commit -m x", "commit --amend --no-edit", "add -A", "add datei", "merge main", "merge refs/geruest/kopf", "reset --hard", "reset --soft HEAD~1",
                 "checkout -- f", "checkout -b neu", "checkout main", "switch neu", "restore f", "restore --staged f", "stash", "stash push", "stash pop", "rm f",
                 "mv a b", "rebase main", "cherry-pick abc", "revert abc", "tag v1", "tag -a v1 -m x", "notes add -m x", "gc", "prune", "repack -a", "init",
                 "apply --index p.diff", "am p.mbox", "update-index --add f", "hash-object -w f", "read-tree HEAD", "write-tree", "commit-tree abc -m x",
                 "config user.name x", "config gc.recentObjectsHook x", "config --unset user.name", "branch neu", "worktree add ../neu", "worktree remove x",
                 "clean -fd", "fsck --lost-found", "maintenance run", "bisect start", "format-patch HEAD~1", "diff --output=x.md", "tag -d v1", "tag -f v1",
                 "config --edit", "config -e", "config --remove-section user", "config --unset-all user.name", "config --add user.name x",
                 "config --replace-all a.b c", "config set user.name x", "config unset user.name", "config --rename-section a b", "config --file x a.b c",
                 "stash drop", "stash clear", "notes remove", "worktree prune", "worktree lock x", "show --output=x HEAD", "log --output=x",
                 # blinde Sicherheitsprüfung 0.15.0, sicherheit-b-5: neue Syntax, Abkürzungen und Bündel (test_sicherheit_git_programme)
                 "config edit", "config --ed", "config -ze", "config remove-section user", "config rename-section a b", "config --unset-a user.name"]
    # Lesende Namen in schreibender Form: Die sperren schon frühere Regeln (git_ref, git_konfiguration, git_pfad_option, git_umgebung), `_git_liest` verlässt sich darauf.
    FRUEHER_GESPERRT = ["git -C werkstatt/S-1/p reflog expire --all", "git -C werkstatt/S-1/p symbolic-ref HEAD refs/heads/x",
                        "git -C werkstatt/S-1/p branch --unset-upstream", "git -C werkstatt/S-1/p branch --set-upstream-to=x",
                        "git -C werkstatt/S-1/p branch --edit-description", "git -C werkstatt/S-1/p branch -D x", "git -C werkstatt/S-1/p branch -m x",
                        "git -C werkstatt/S-1/p -c core.hooksPath=x commit -m x", "git --git-dir=produkte/probe/.git --work-tree=werkstatt/S-1/p commit -m x",
                        "GIT_DIR=produkte/probe/.git git commit -m x", "git --work-tree=werkstatt/S-1/p add -A", "env GIT_DIR=x git commit -m x",
                        # blinde Sicherheitsprüfung 0.15.0, sicherheit-b-1 und b-5: `git_startet_programm` (test_sicherheit_git_programme)
                        "git -C werkstatt/S-1/p grep -Oprog x", "git -C werkstatt/S-1/p grep -nOprog x", "git -C werkstatt/S-1/p grep --open=prog x",
                        "git -C werkstatt/S-1/p grep --open-files-in-pager=prog x", "git -C werkstatt/S-1/p cat-file --textconv HEAD:a",
                        "git -C werkstatt/S-1/p cat-file --filters HEAD:a", "git -C werkstatt/S-1/p -c pager.log=x log",
                        "git -C werkstatt/S-1/p -c diff.x.textconv=y diff", "git -C werkstatt/S-1/p -c core.attributesFile=x status"]
    LESEN = ["status", "status --porcelain", "diff", "diff --cached", "diff HEAD~1", "log", "log --oneline -5", "show HEAD", "show HEAD:README.md", "ls-files",
             "ls-tree HEAD", "rev-parse HEAD", "blame f", "grep x", "cat-file -p HEAD", "branch --show-current", "branch", "branch --list", "config --get user.name",
             "config user.name", "config --list", "merge-base HEAD main", "for-each-ref", "describe --always", "symbolic-ref HEAD", "reflog", "worktree list",
             "stash list", "tag", "tag -l", "rev-list HEAD", "show-ref", "check-ignore x", "--version"]

    def test_schreiben_gesperrt_mit_hinweis_und_eintrag(self):
        (self.home / "werkstatt" / "S-1" / "p").mkdir(parents=True)
        with self.als("a1-autor-1"):  # umsetzung_text hat gar keine Shell, das bleibt so
            self.gesperrt(self.bash("git -C werkstatt/S-1/p commit -m x"), "werkzeug_nicht_im_profil_Bash")
        for agent in ("einheit-a-repair", "a1-teamcoach", "qs-pruefer-1", "stabs-agent"):  # umsetzung_code, pruefung_team, pruefung_aussen, stab
            with self.als(agent):
                for befehl in self.SCHREIBEN:
                    with self.subTest(agent=agent, befehl=befehl):
                        vorher = len(self.kette())
                        code, _, fehler = self.bash(f"git -C werkstatt/S-1/p {befehl}")
                        self.assertEqual(code, 2, befehl)
                        self.assertTrue(fehler.startswith("REFUSED git_schreiben_ueber_werkzeug"), fehler)
                        self.assertIn("commit_erstellen", fehler)
                        self.assertIn("einarbeiten_anfordern", fehler)
                        eintrag = self.kette()[-1]
                        self.assertEqual((len(self.kette()), eintrag["art"], eintrag["ergebnis"], eintrag["agent"], eintrag["daten"]["regel"]),
                                         (vorher + 1, "guard.sperre", "REFUSED", agent, "git_schreiben_ueber_werkzeug"))

    def test_auch_ueber_den_arbeitsordner_und_unbestimmte_ordner(self):
        ordner = self.home / "werkstatt" / "S-1" / "p"
        ordner.mkdir(parents=True)
        with self.als("einheit-a-repair"):
            self.gesperrt(self.bash("git commit -am x", cwd=str(ordner)), "git_schreiben_ueber_werkzeug")
            self.gesperrt(self.bash("cd werkstatt/S-1/p && git commit -am x"), "git_schreiben_ueber_werkzeug")
            self.gesperrt(self.bash("git -C werkstatt -C S-1/p merge main"), "git_schreiben_ueber_werkzeug")
            self.gesperrt(self.bash("git -C werkstatt/*/p commit -m x"), "git_schreiben_ueber_werkzeug")
            self.gesperrt(self.bash("git -C $X commit -m x"))
            self.erlaubt(self.bash("git status", cwd=str(ordner)))
            self.erlaubt(self.bash("git -C $X status"))

    def test_schreibende_formen_lesender_namen_bleiben_gesperrt(self):
        (self.home / "werkstatt" / "S-1" / "p").mkdir(parents=True)
        with self.als("einheit-a-repair"):
            for befehl in self.FRUEHER_GESPERRT:
                with self.subTest(befehl=befehl):
                    self.gesperrt(self.bash(befehl), text=befehl)

    def test_lesen_bleibt_erlaubt(self):
        (self.home / "werkstatt" / "S-1" / "p").mkdir(parents=True)
        for agent in ("einheit-a-repair", "a1-teamcoach", "qs-pruefer-1"):
            with self.als(agent):
                self.alle_erlaubt([f"git -C werkstatt/S-1/p {befehl}" for befehl in self.LESEN])
        self.assertEqual(self.kette(), [])

    def test_architekt_im_eigenen_klon_unveraendert(self):
        klon = "git -C werkstatt/architekt/t/geruest"
        with self.als("unternehmensarchitekt"):
            self.alle_erlaubt([f"{klon} commit -m x", f"{klon} add -A", f"{klon} merge main", f"{klon} checkout -b vorschlag/x", f"{klon} reset --hard HEAD~1"])
            self.gesperrt(self.bash("git -C werkstatt/S-1/organisation commit -m x"))
        with self.als("einheit-a-repair"):
            self.gesperrt(self.bash(f"{klon} commit -m x"), "git_schreiben_ueber_werkzeug")

    def test_ausserhalb_von_werkstatt_wie_bisher(self):
        self.erlaubt(self.bash("git status"))
        self.gesperrt(self.bash("git -C produkte/probe commit -m x"), "schreiben_produkte")
        self.assertEqual(guard.HINWEISE["git_schreiben_ueber_werkzeug"][:20], "In werkstatt/ geht n")


class U8LinuxGuard(GuardTest):
    """U8 (Umzug WSL): Guard unter linux/wsl. Die Plattform setzt jeder Test ausdrücklich über die Attrappe `kern.betriebsart`, auch den Mac-Fall; ohne Patch liefe
    er im Container als linux. Kein Test wird übersprungen."""

    LINUX = ("linux", "wsl")
    NEUE_NAMEN = ("systemd-run", "systemd-inhibit", "unshare", "nsenter", "setpriv", "bwrap", "cmd", "wsl", "cmd.exe", "wsl.exe", "notepad.exe")
    K1 = ["systemd-run curl x", "systemd-run --user nohup curl x", "setpriv --reuid=1 curl x", "unshare -r wget x", "nsenter --target=1 ssh x",
          "systemd-inhibit git push", "bwrap --unshare-all git push", "systemd-run --user ls", "systemd-inhibit ls", "setpriv ls", "setpriv --reuid=1 ls"]
    K2 = ["cmd.exe x", "CMD.EXE x", "/mnt/c/Windows/System32/cmd.exe x", "cmd x", "wsl.exe -e ls", "wsl -e ls", "notepad.exe x", "nohup notepad.exe x",
          "env notepad.exe x", 'bash -c "notepad.exe x"']
    K4 = ["bwrap --clearenv ls", "setpriv --reset-env ls", "BWRAP --CLEARENV ls", "setpriv --reset-e ls", "setpriv --reset ls", "setpriv --res ls",
          "setpriv --reset-env=x ls", "systemd-run --setenv=COASE_HOME=x ls", "systemd-inhibit -ECOASE_X=1 ls", "bwrap --setenv COASE_HOME x ls",
          "systemd-inhibit --setenv=CLAUDECODE=1 ls", "bwrap --setenv CLAUDECODE 1 ls", "bwrap --setenv=git_dir=x ls", "systemd-inhibit -EGIT_DIR=x ls",
          "unshare CLAUDECODE= ls", "nsenter GIT_DIR=x ls", "setpriv ./firma status", "bwrap --chdir=werkstatt/w ./firma status"]

    def plattform(self, art):
        return mock.patch.object(kern, "betriebsart", return_value=art)

    @staticmethod
    def regel(ergebnis):
        return ergebnis[2].split(":", 1)[0]

    def test_u8_systemd_run_wie_nohup(self):
        """k1: Linux-Wrapper prüfen den Befehl dahinter wie nohup; systemd-run startet außerhalb der Elternkette und sperrt immer."""
        for art in self.LINUX:
            with self.subTest(art=art), self.plattform(art):
                self.alle_gesperrt(["systemd-run curl x", "systemd-run --user nohup curl x", "setpriv --reuid=1 curl x"], "verboten_curl")
                self.gesperrt(self.bash("unshare -r wget x"), "verboten_wget")
                self.gesperrt(self.bash("nsenter --target=1 ssh x"), "verboten_ssh")
                nohup = self.bash("nohup git push")
                self.gesperrt(nohup)
                for befehl in ("systemd-inhibit git push", "bwrap --unshare-all git push"):
                    ergebnis = self.bash(befehl)
                    self.gesperrt(ergebnis, text=befehl)
                    self.assertEqual(self.regel(ergebnis), self.regel(nohup), befehl)
                self.gesperrt(self.bash("systemd-run --user ls"), "agent_umgebung")
                self.erlaubt(self.bash("nohup ls"))
                self.alle_erlaubt(["systemd-inhibit ls", "setpriv ls", "setpriv --reuid=1 ls"])

    def test_u8_cmd_exe_verweigert(self):
        """k2: cmd in jeder Schreibweise und jedes andere .exe, auch hinter Wrappern und in einer Shell."""
        for art in self.LINUX:
            with self.subTest(art=art), self.plattform(art):
                self.alle_gesperrt(["cmd.exe x", "CMD.EXE x", "/mnt/c/Windows/System32/cmd.exe x", "cmd x"], "verboten_cmd")
                self.alle_gesperrt(["notepad.exe x", "nohup notepad.exe x", "env notepad.exe x", 'bash -c "notepad.exe x"'], "windows_programm")

    def test_u8_wsl_exe_verweigert(self):
        """k2: wsl mit und ohne Endung."""
        for art in self.LINUX:
            with self.subTest(art=art), self.plattform(art):
                self.alle_gesperrt(["wsl.exe -e ls", "wsl -e ls"], "verboten_wsl")

    def test_u8_bestehende_regeln_bleiben(self):
        """k2: Die .exe-Regel steht hinter VERBOTEN; bestehende Sperren behalten ihre Regel. U8F: vor dem Firma-Zweig, darum `./firma.exe` unter linux
        `windows_programm`, unter macos weiter `firma_pfad`."""
        with self.plattform("linux"):
            self.gesperrt(self.bash("curl.exe x"), "verboten_curl")
            self.gesperrt(self.bash("./firma.exe status"), "windows_programm")
        with self.plattform("macos"):
            self.gesperrt(self.bash("./firma.exe status"), "firma_pfad")

    # U8F: Köpfe, deren Name ohne `.exe` in FIRMA_NAMEN steht
    U8F_EXE = ["cli.py.exe status", "./cli.py.exe status", "CLI.PY.EXE status", "./CLI.PY.EXE status", "/mnt/c/x/cli.py.exe status",
               "firma.cmd.exe status", "./firma.cmd.exe status", "/mnt/c/x/firma.cmd.exe status", "./Firma.Cmd.Exe status",
               "firma.exe status", "./firma.exe status", "/mnt/c/x/firma.exe status", "./FIRMA.EXE status"]

    def test_s1_cli_py_exe_unter_linux_und_wsl_windows_programm(self):
        """k1/k3: `cli.py.exe` in jeder Schreibweise, mit und ohne Pfad, endet nicht mehr im Firma-Zweig."""
        for art in self.LINUX:
            with self.subTest(art=art), self.plattform(art):
                self.alle_gesperrt(["cli.py.exe status", "./cli.py.exe status", "CLI.PY.EXE status", "./CLI.PY.EXE status", "/mnt/c/x/cli.py.exe status"],
                                   "windows_programm")

    def test_s1_firma_cmd_exe_und_firma_exe_unter_linux_und_wsl_windows_programm(self):
        """k1/k3: `firma.cmd.exe` und `firma.exe`, mit und ohne Pfad, Groß- und Kleinschreibung egal."""
        for art in self.LINUX:
            with self.subTest(art=art), self.plattform(art):
                self.alle_gesperrt(["firma.cmd.exe status", "./firma.cmd.exe status", "/mnt/c/x/firma.cmd.exe status", "./Firma.Cmd.Exe status",
                                    "firma.exe status", "./firma.exe status", "/mnt/c/x/firma.exe status", "./FIRMA.EXE status"], "windows_programm")

    def test_s1_exe_sperre_vor_den_sperren_des_firma_zweigs(self):
        """k1: Die `.exe`-Sperre greift, bevor der Firma-Zweig seine eigenen Sperren oder Ausnahmen prüft, auch hinter Wrappern und in einer Shell."""
        for art in self.LINUX:
            with self.subTest(art=art), self.plattform(art):
                self.alle_gesperrt(["./cli.py.exe freigabe erteilen A-1 --mensch gruender", "./firma.exe freigabe", "nohup ./cli.py.exe status",
                                    'bash -c "./cli.py.exe status"', "ls; /mnt/c/x/cli.py.exe status"], "windows_programm")
                # In der Kette steht die Regel `windows_programm`.
                self.gesperrt(self.bash("./cli.py.exe status"))
                self.assertEqual(self.kette()[-1]["daten"]["regel"], "windows_programm")

    def test_s1_ohne_exe_unter_linux_keine_windows_sperre(self):
        """k1 (Negativtest): Ohne Endung `.exe` greift die Sperre nicht; `./firma status` bleibt erlaubt, `./cli.py status` geht durch den Firma-Zweig.
        Gegenprobe am alten Stand rot: Dort ging `./cli.py.exe status` durch denselben Zweig wie `./cli.py status`."""
        for art in self.LINUX:
            with self.subTest(art=art), self.plattform(art):
                self.erlaubt(self.bash("./firma status"))
                ohne = self.bash("./cli.py status")
                self.assertNotIn("windows_programm", ohne[2])
                self.assertNotEqual(self.bash("./cli.py.exe status"), ohne)

    def test_s2_macos_bitgenau_unveraendert(self):
        """k2: Unter macos fragt die `.exe`-Sperre nichts ab, was den Ausgang ändert: `./firma status` erlaubt, `./cli.py status` wie bisher, `.exe`-Köpfe
        aus FIRMA_NAMEN laufen wie bisher in den Firma-Zweig (`firma.exe` → `firma_pfad`). Am alten Stand rot über die Linux-Vergleiche am Ende."""
        with self.plattform("macos"):
            self.erlaubt(self.bash("./firma status"))
            cli_mac = self.bash("./cli.py status")
            self.assertNotIn("windows_programm", cli_mac[2])
            for befehl in self.U8F_EXE:
                with self.subTest(befehl=befehl):
                    self.assertNotIn("windows_programm", self.bash(befehl)[2], befehl)
            self.gesperrt(self.bash("./firma.exe status"), "firma_pfad")
            self.gesperrt(self.bash("/mnt/c/x/firma.exe status"), "firma_pfad")
            mac = {befehl: self.bash(befehl) for befehl in self.U8F_EXE}
        with self.plattform("linux"):
            self.assertEqual(self.bash("./cli.py status"), cli_mac)
            for befehl in self.U8F_EXE:
                with self.subTest(befehl=befehl):
                    self.assertNotEqual(self.bash(befehl), mac[befehl], befehl)

    def test_u8_powershell_exe_schon_verweigert(self):
        """k3 (Bestand): powershell und pwsh sind auf jeder Plattform gesperrt."""
        for art in ("macos", "linux", "wsl"):
            with self.subTest(art=art), self.plattform(art):
                self.alle_gesperrt(["powershell.exe x", "POWERSHELL.EXE x"], "verboten_powershell")
                self.gesperrt(self.bash("pwsh x"), "verboten_pwsh")

    def test_u8_linux_wrapper_wirft_umgebung_nicht_ab(self):
        """k4: Leeren der Umgebung (auch abgekürzt), COASE_*, CLAUDECODE und GIT_* im Teilwort, Arbeitsordner gilt als gewechselt."""
        with self.plattform("linux"):
            self.alle_gesperrt(["bwrap --clearenv ls", "setpriv --reset-env ls", "BWRAP --CLEARENV ls", "setpriv --reset-e ls", "setpriv --reset ls",
                                "setpriv --res ls", "setpriv --reset-env=x ls"], "agent_umgebung")
            self.alle_gesperrt(["systemd-run --setenv=COASE_HOME=x ls", "systemd-inhibit -ECOASE_X=1 ls", "bwrap --setenv COASE_HOME x ls"], "coase_zuweisung")
            self.alle_gesperrt(["systemd-inhibit --setenv=CLAUDECODE=1 ls", "bwrap --setenv CLAUDECODE 1 ls", "unshare CLAUDECODE= ls"], "agent_umgebung")
            self.alle_gesperrt(["bwrap --setenv=git_dir=x ls", "systemd-inhibit -EGIT_DIR=x ls", "nsenter GIT_DIR=x ls"], "git_umgebung")
            self.gesperrt(self.bash("setpriv ./firma status"), "firma_ordner_gewechselt")
            self.gesperrt(self.bash("bwrap --chdir=werkstatt/w ./firma status"))
            self.alle_erlaubt(["setpriv --reuid=1 ls", "setpriv --re ls", "./firma status"])

    def test_u8_mac_liste_unveraendert(self):
        """k5: Die Linux-Mengen sind getrennt von den Mac-Mengen; unter macos sind die neuen Namen unbekannte Programme wie `werkzeugx`."""
        mac = guard.VERBOTEN | guard.WRAPPER | set(guard.UMGEBUNG_LEEREN)
        self.assertEqual((guard.VERBOTEN_LINUX & mac, guard.WRAPPER_LINUX & mac), (set(), set()))
        self.assertFalse(set(guard.UMGEBUNG_LEEREN_LINUX) & mac)
        befehle = [b for b in self.K1 + self.K2 + self.K4 if guard._name(b.split(" ", 1)[0]) in {guard._name(n) for n in self.NEUE_NAMEN}
                   or b.split(" ", 1)[0].rsplit("/", 1)[-1].casefold() in self.NEUE_NAMEN]
        self.assertGreaterEqual(len(befehle), 30)
        with self.plattform("macos"):
            for befehl in befehle:
                kopf, rest = befehl.split(" ", 1)
                pfad, _, letzter = kopf.rpartition("/")
                ersatz = (pfad + "/" if pfad else "") + ("werkzeugx.exe" if letzter.casefold().endswith(".exe") else "werkzeugx")
                with self.subTest(befehl=befehl):
                    self.assertEqual(self.bash(befehl), self.bash(f"{ersatz} {rest}"))
            self.assertEqual(self.bash("notepad.exe x"), self.bash("notepad x"))

    def test_u8_betriebsart_fehler_sperrt(self):
        """k8: Ein Fehler der Weiche sperrt jeden Aufruf, der sie erreicht; ein Befehl ohne neuen Namen und ohne .exe fragt sie nie."""
        with self.plattform("macos"):
            mac_ls = self.bash("ls")
        for fehler, anfang in ((kern.Verweigert("betriebsart_unbekannt"), "REFUSED betriebsart_unbekannt: "),
                               (RuntimeError("kaputt"), "REFUSED unlesbar:RuntimeError:: ")):
            with mock.patch.object(kern, "betriebsart", side_effect=fehler) as weiche:
                for befehl in ("cmd x", "bwrap ls", "notepad.exe x"):
                    with self.subTest(fehler=type(fehler).__name__, befehl=befehl):
                        code, _, text = self.bash(befehl)
                        self.assertEqual(code, 2)
                        self.assertTrue(text.startswith(anfang), text)
                weiche.reset_mock()
                self.assertEqual(self.bash("ls"), mac_ls)
                weiche.assert_not_called()


class U7baClaudeOrdner(GuardTest):
    """U7ba (Umzug WSL), Entscheidung Gruender 10.12.: Die lesenden Werkzeuge lesen `~/.claude` auf keiner Plattform, `.claude/` der Firma bleibt lesbar,
    Bash bleibt unverändert (das regelt `denyRead` aus U7a). HOME zeigt auf einen eigenen Temp-Ordner, nie auf das echte HOME des Testlaufs."""

    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.heim = Path(temp.name).resolve()
        heim = mock.patch.dict(os.environ, {"HOME": str(self.heim)})
        heim.start()
        self.addCleanup(heim.stop)
        for ordner, dateien in ((self.heim, (".claude/settings.json", ".claude/projects/p/sitzung.jsonl", ".claude/.credentials.json", "notiz.txt",
                                             ".claude-alt/x.txt", ".config/x.txt")),
                                (self.home, (".claude/settings.json", ".claude/agents/a.md"))):
            for datei in dateien:
                ziel = ordner / datei
                ziel.parent.mkdir(parents=True, exist_ok=True)
                ziel.write_text("x", encoding="utf-8")

    def sperrt(self, ergebnis, regel, text=""):
        code, _, fehler = ergebnis
        self.assertEqual(code, 2, f"nicht gesperrt: {text}")
        self.assertTrue(fehler.startswith(f"REFUSED {regel}:"), f"{text}: {fehler}")

    def test_u7ba_read_im_claude_ordner_gesperrt(self):
        """k1: Read und NotebookRead auf Dateien und den Ordner `~/.claude` (absolut und mit Tilde) sperren mit `lesen_claude_ordner`; in der Kette Regel und
        Werkzeug, nie der Pfad. `.credentials.json` behält `lesen_geheim`. Am alten Stand rot: Dort war nur `.credentials.json` gesperrt."""
        h = self.heim
        for name, eingabe in (("Read", {"file_path": str(h / ".claude" / "settings.json")}),
                              ("Read", {"file_path": str(h / ".claude" / "projects" / "p" / "sitzung.jsonl")}),
                              ("Read", {"file_path": str(h / ".claude")}),
                              ("NotebookRead", {"notebook_path": str(h / ".claude" / "x.ipynb")}),
                              ("Read", {"file_path": "~/.claude/settings.json"})):
            with self.subTest(werkzeug=name, eingabe=eingabe):
                self.sperrt(self.werkzeug(name, **eingabe), "lesen_claude_ordner", str(eingabe))
        eintrag = self.letzter("guard.sperre")
        self.assertEqual((eintrag["daten"]["regel"], eintrag["daten"]["werkzeug"], eintrag["ergebnis"]), ("lesen_claude_ordner", "Read", "REFUSED"))
        self.assertNotIn(str(h), json.dumps(eintrag, ensure_ascii=False))
        self.assertNotIn(h.name, json.dumps(eintrag, ensure_ascii=False))
        self.sperrt(self.werkzeug("Read", file_path=str(h / ".claude" / ".credentials.json")), "lesen_geheim")

    def test_u7ba_suche_reicht_nicht_in_den_claude_ordner(self):
        """k1: Grep, Glob und LS mit Basis oder Muster in `~/.claude` sperren mit `lesen_claude_ordner`, ein Grep über HOME mit `suche_umfasst_claude_ordner`;
        LS über HOME ist nicht rekursiv und bleibt erlaubt (U17v, geänderte Erwartung: gesperrt mit `suche_umfasst_geheim`). `.claude/*.json` behält die frühere Regel `lesen_geheim` (der Joker trifft `.credentials.json`;
        bestehende Regeln greifen zuerst), darum zusätzlich `.claude/settings.*`. Am alten Stand rot: Dort war keiner dieser Aufrufe gesperrt."""
        h = str(self.heim)
        for name, eingabe in (("Grep", {"pattern": "x", "path": f"{h}/.claude"}),
                              ("Glob", {"path": h, "pattern": ".claude/settings.*"}),
                              ("Glob", {"path": h, "pattern": "**/*.jsonl"}),
                              ("Glob", {"pattern": f"{h}/.claude/**"}),
                              ("Grep", {"pattern": "x", "path": f"{h}/.config", "glob": "../.claude/*"}),
                              ("LS", {"path": f"{h}/.claude/projects"})):
            with self.subTest(werkzeug=name, eingabe=eingabe):
                self.sperrt(self.werkzeug(name, **eingabe), "lesen_claude_ordner", str(eingabe))
        self.sperrt(self.werkzeug("Glob", path=h, pattern=".claude/*.json"), "lesen_geheim")
        self.sperrt(self.werkzeug("Grep", pattern="x", path=h), "suche_umfasst_claude_ordner")
        # U17v (k1, geänderte Erwartung): LS über HOME zeigt die Einträge `.claude`, `.ssh`, … und ist ein Suchort, der Geheimpfade enthält; bis U17u erlaubt.
        self.sperrt(self.werkzeug("LS", path=h), "suche_umfasst_geheim")

    def test_u7ba_verweis_joker_und_schreibweise(self):
        """k1: Ein Symlink aus der Firma nach `~/.claude`, ein Joker, `..` im Pfad, Großschreibung und ein Glob von einem Ordner über HOME sperren mit
        `lesen_claude_ordner`. Am alten Stand rot: Dort war keiner davon gesperrt."""
        (self.home / "werkstatt" / "w" / "verweis").symlink_to(self.heim / ".claude", target_is_directory=True)
        h = str(self.heim)
        for name, eingabe in (("Read", {"file_path": "werkstatt/w/verweis/settings.json"}),
                              ("Read", {"file_path": f"{h}/.cl*/settings.json"}),
                              ("Read", {"file_path": f"{h}/x/../.claude/settings.json"}),
                              ("Read", {"file_path": f"{h}/.CLAUDE/settings.json"}),
                              ("Glob", {"path": str(self.heim.parent), "pattern": "*/.claude/*"})):
            with self.subTest(werkzeug=name, eingabe=eingabe):
                self.sperrt(self.werkzeug(name, **eingabe), "lesen_claude_ordner", str(eingabe))

    def test_u7ba_firmen_claude_bleibt_lesbar(self):
        """k2: `.claude/` der Firma bleibt für alle lesenden Werkzeuge lesbar, ebenso Nachbarn von `~/.claude` in HOME (`.claude-alt`, `.config`).
        Gegenprobe zuerst: dieselbe Datei unter HOME ist gesperrt; am alten Stand rot."""
        self.sperrt(self.werkzeug("Read", file_path=str(self.heim / ".claude" / "settings.json")), "lesen_claude_ordner")
        firma, h = str(self.home), str(self.heim)
        for name, eingabe in (("Read", {"file_path": f"{firma}/.claude/settings.json"}),
                              ("Read", {"file_path": ".claude/agents/a.md"}),
                              ("Grep", {"pattern": "x", "path": f"{firma}/.claude"}),
                              ("Glob", {"path": firma, "pattern": ".claude/**/*.md"}),
                              ("LS", {"path": f"{firma}/.claude"}),
                              ("Read", {"file_path": f"{h}/notiz.txt"}),
                              ("Read", {"file_path": f"{h}/.claude-alt/x.txt"}),
                              ("Read", {"file_path": f"{h}/.config/x.txt"})):
            with self.subTest(werkzeug=name, eingabe=eingabe):
                self.erlaubt(self.werkzeug(name, **eingabe), str(eingabe))
        # U17v (k1, geänderte Erwartung): `~/.config` als Suchort enthält `~/.config/gh` und ist gesperrt; bis U17u erlaubt (OFFEN U17u-5). Lesbar bleibt
        # eine Datei darin (oben).
        self.sperrt(self.werkzeug("Grep", pattern="x", path=f"{h}/.config"), "suche_umfasst_geheim")

    def test_u7ba_home_gleich_firma_oder_unklar(self):
        """k2: Ist HOME die Firma, gilt die Ausnahme nicht (fail-closed); ein HOME ohne absoluten Pfad sperrt jedes lesende Werkzeug mit
        `claude_ordner_unklar`. Bash `ls` bleibt erlaubt. Am alten Stand rot: Dort waren beide Reads erlaubt."""
        with mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            self.sperrt(self.werkzeug("Read", file_path=str(self.home / ".claude" / "settings.json")), "lesen_claude_ordner")
        with mock.patch.dict(os.environ, {"HOME": "relativ/ordner"}):
            self.sperrt(self.werkzeug("Read", file_path=str(self.home / ".claude" / "agents" / "a.md")), "claude_ordner_unklar")
            self.erlaubt(self.bash("ls"), "ls")

    def test_u7ba_firma_im_claude_ordner(self):
        """k2: Liegt die Firma unterhalb von `~/.claude` (hier über einen Symlink auf den Elternordner der Firma), bleibt nur `<Firma>/.claude` lesbar.
        Am alten Stand rot: Dort war `werkstatt/w/x` erlaubt."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        heim2 = Path(temp.name).resolve()
        (heim2 / ".claude").symlink_to(self.home.parent, target_is_directory=True)
        with mock.patch.dict(os.environ, {"HOME": str(heim2)}):
            self.erlaubt(self.werkzeug("Read", file_path=str(self.home / ".claude" / "settings.json")), "Firma/.claude")
            self.sperrt(self.werkzeug("Read", file_path=str(self.home / "werkstatt" / "w" / "x")), "lesen_claude_ordner")

    def test_u7ba_jede_plattform_gleich(self):
        """k3: unter macos, linux und wsl dasselbe Ergebnis (die Regel fragt die Weiche nicht). Am alten Stand rot: Dort war nichts gesperrt."""
        for art in ("macos", "linux", "wsl"):
            with self.subTest(art=art), mock.patch.object(kern, "betriebsart", return_value=art):
                self.sperrt(self.werkzeug("Read", file_path=str(self.heim / ".claude" / "settings.json")), "lesen_claude_ordner")
                self.sperrt(self.werkzeug("Grep", pattern="x", path=str(self.heim)), "suche_umfasst_claude_ordner")
                self.erlaubt(self.werkzeug("Read", file_path=str(self.home / ".claude" / "settings.json")), art)

    def test_u7ba_bash_und_bestehende_regeln_unveraendert(self):
        """k3: Bash auf `~/.claude` bleibt erlaubt (Grenze: das regelt die Sandbox, U7a), `.credentials.json` bleibt `lesen_geheim`, verdeckte Bereiche
        behalten ihre Regel. Gegenprobe: derselbe Pfad über Read ist gesperrt; am alten Stand rot."""
        self.sperrt(self.werkzeug("Read", file_path="~/.claude/settings.json"), "lesen_claude_ordner")
        self.alle_erlaubt(["cat ~/.claude/settings.json", "ls ~/.claude", f"cat {self.heim}/.claude/settings.json"])
        self.sperrt(self.bash("cat ~/.claude/.credentials.json"), "lesen_geheim")
        self.sperrt(self.werkzeug("Read", file_path="laufzeit/pruefung/anker/x"), "anker_verdeckt")
