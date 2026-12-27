"""Z-44 P0-4 (S-894): `./firma` steht allein in der Zeile. Tabellentest der Zerlegung im Guard, unabhängig von der Zerlegung durch Claude Code. Gesperrt ist jede Zeile, in der neben `./firma` ein zweiter Befehl steht (Regel firma_nicht_allein). `./firma status` allein bleibt frei. Der Test misst nur die Zerlegung, kein Dateisystem. Er braucht kein Git und legt keine Dateien an.Die Regel gilt für die Zeile als Ganzes, nicht je Zerlegungsteil. Nachweis: Prüflauf org-plattform-pytest@plattformen/tests/test_z44_p0_4_firma_allein.py."""
import json

from hilfe import FirmaTest

import guard


class FirmaAllein(FirmaTest):
    def setUp(self):
        super().setUp()
        (self.home / "geruest").mkdir()
        (self.home / "werkstatt" / "w").mkdir(parents=True)
        (self.home / "laufzeit" / "pruefung" / "anker").mkdir(parents=True)

    def bash(self, befehl):
        return guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": befehl}, "cwd": str(self.home)}))

    def test_allein_ist_frei(self):
        for befehl in ("./firma status", "./firma lage", "./firma dashboard", "./firma freigabe liste", "./firma status\n", f"{self.home}/firma status",
                       "$COASE_HOME/firma status"):
            with self.subTest(befehl=befehl):
                code, ausgabe, fehler = self.bash(befehl)
                self.assertEqual((code, ausgabe), (0, ""), f"gesperrt: {befehl}: {fehler}")

    def test_neben_anderem_gesperrt(self):
        tabelle = (
            "./firma status; ls", "ls; ./firma status", "./firma status && ls", "ls && ./firma status", "./firma status || ls", "ls || ./firma status",
            "./firma status | cat", "ls | ./firma status", "./firma status &", "./firma status & ls", "./firma status\nls", "ls\n./firma status",
            "./firma status > x", "./firma status >> x", "./firma status 2> x", "./firma status &> x", "./firma status < x", "./firma status <<< x",
            "./firma status <<EOF\nx\nEOF", "./firma status $(ls)", "./firma status `ls`", "./firma status; ./firma lage", "(./firma status; ls)",
            "bash -c './firma status; ls'", "bash -c './firma status' ; ls", "env ./firma status; ls", "python3 -m cli status; ls",
            "FOO=1 ./firma status && ls", "cd . && ./firma status",
        )
        for befehl in tabelle:
            with self.subTest(befehl=befehl):
                code, _, fehler = self.bash(befehl)
                self.assertEqual(code, 2, f"nicht gesperrt: {befehl}")
                self.assertTrue(fehler.startswith("REFUSED"), fehler)

    def test_zerleger_und_bash_verschieden(self):
        """BF-463/BF-478: Fälle, in denen Guard und Bash verschieden zerlegen. Die Positivliste der Zeile sperrt sie alle."""
        ziel = "echo x > postfach/an-grundstruktur/a.md"
        tabelle = (
            './firma status ${x:-"}"}; ' + ziel + ' #"', "./firma status ${x:-'}'}; " + ziel + " #'", "./firma status $'a'; ls", "./firma status >| x",
            "./firma status <> x", "./firma status >(ls)", "{ ./firma status; }", "if ./firma status; then ls; fi", "~/firma status", "./firma status #; ls",
            "./firma status \\\nls", "./firma status ${x:-$(ls)}", "./firma status $x", "./firma status ~", "./firma status *", "./firma status {a,b}",
            "./firma status\r\nls", "./firma status !ls", './firma status "$(ls)"', './firma status "`ls`"', "./firma status \\; ls", "./firma status ;ls",
        )
        for befehl in tabelle:
            with self.subTest(befehl=befehl):
                code, _, fehler = self.bash(befehl)
                self.assertEqual(code, 2, f"nicht gesperrt: {befehl}")
                self.assertTrue(fehler.startswith("REFUSED"), fehler)

    def test_erlaubte_zeile_entspricht_der_positivliste(self):
        frei = ("./firma status", "  ./firma freigabe liste  ", "$COASE_HOME/firma status", "${COASE_HOME}/firma lage", "./firma status --x=a:b,c@d")
        for befehl in frei:
            with self.subTest(befehl=befehl):
                self.assertIsNotNone(guard.FIRMA_ZEILE.fullmatch(befehl), befehl)
        for befehl in ("./firma status; ls", "./firma status ${x:-\"}\"}", "./firma status | cat", "./firma status\nls", "./firma status #x", "./firma status $x"):
            with self.subTest(befehl=befehl):
                self.assertIsNone(guard.FIRMA_ZEILE.fullmatch(befehl), befehl)

    def test_ohne_firma_unberuehrt(self):
        for befehl in ("ls; ls", "ls && ls", "echo x | cat", "ls > /dev/null", "git status"):
            with self.subTest(befehl=befehl):
                code, ausgabe, fehler = self.bash(befehl)
                self.assertEqual((code, ausgabe), (0, ""), f"gesperrt: {befehl}: {fehler}")
