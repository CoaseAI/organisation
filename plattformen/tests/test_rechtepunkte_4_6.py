"""S-1060 (Z-46, Rechtepunkte 4 bis 6): je Punkt Negativtests mit erwartetem REFUSED-Code (ADR 125).

4. OPL-37/OPL-47 Weg 1: `rm` und `cp` eines T-UT mit Code nur nach werkstatt/<Story des Laufs>/ (`guard._im_arbeitsbaum`).
5. A-292: `aussen abschliessen --grund` am go-Schritt ohne Ablage gibt nur der Architekt (`grund_nur_architekt`).
6. VZ-7: `FORTSETZEN_MAX = 2` (seit S-1375), sind die Fortsetzungen verbraucht, verweigert der T-PO an der Rundengrenze (`grenze_fortsetzen`)."""
import json
import os
from unittest import mock

from hilfe import FirmaTest

import aussen
from test_backlog import fortsetzungen_verbrauchen  # noqa: E402
import backlog
import guard
import profile
import test_aussen_grenze

STORY = "S-1060"
UT = "einheit-a-repair"  # Blueprint mit Profil umsetzung_code


class ArbeitsbaumSperre(FirmaTest):
    def setUp(self):
        super().setUp()
        (self.home / "geruest").mkdir(exist_ok=True)
        (self.home / "werkstatt" / STORY / "organisation").mkdir(parents=True)
        (self.home / "werkstatt" / "S-1" / "organisation").mkdir(parents=True)
        lauf = self.home / "laufzeit" / "laeufe" / "run-test"
        lauf.mkdir(parents=True)
        (lauf / "prozess.json").write_text(json.dumps({"run": "run-test", "agent": UT, "story": STORY}), encoding="utf-8")

    def bash(self, befehl):
        with self.als(UT):
            return guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": befehl}, "cwd": str(self.home)}))

    def gesperrt(self, regel, *befehle):
        for befehl in befehle:
            with self.subTest(befehl=befehl):
                code, _, fehler = self.bash(befehl)
                self.assertEqual(code, 2, f"nicht gesperrt: {befehl}")
                self.assertTrue(fehler.startswith(f"REFUSED {regel}"), fehler)

    def frei(self, *befehle):
        for befehl in befehle:
            with self.subTest(befehl=befehl):
                code, _, fehler = self.bash(befehl)
                self.assertEqual(code, 0, fehler)

    def test_im_eigenen_arbeitsbaum_frei(self):
        eigen = f"werkstatt/{STORY}/organisation"
        self.frei(f"rm {eigen}/a.txt", f"rm -f -- {eigen}/a.txt {eigen}/b.txt", f"cp {eigen}/a.txt {eigen}/b.txt",
                  f"cp -p README.md {eigen}/b.txt", f"shasum -a 256 {eigen}/a.txt")

    def test_opl37_loeschen_ausserhalb_gesperrt(self):
        self.gesperrt("schreiben_ausserhalb_arbeitsbaum", "rm README.md", "rm werkstatt/S-1/organisation/a", f"rm werkstatt/{STORY}",
                      f"rm werkstatt/{STORY}/organisation/a werkstatt/S-1/organisation/a", "rm -- /tmp/x", f"rm werkstatt/{STORY}/organisation/*")
        self.gesperrt("schreibziel_unklar", f"rm werkstatt/{STORY}/../S-1/a")

    def test_opl47_kopieren_ausserhalb_gesperrt(self):
        eigen = f"werkstatt/{STORY}/organisation/a"
        self.gesperrt("schreiben_ausserhalb_arbeitsbaum", f"cp {eigen} werkstatt/S-1/organisation/a", f"cp {eigen} /tmp/x", f"cp {eigen} README.md")

    def test_opl47_symlink_im_zielordner(self):
        eigen = self.home / "werkstatt" / STORY / "organisation"
        (eigen / "a.txt").symlink_to(self.home / "werkstatt" / "S-1" / "organisation" / "a.txt")
        self.gesperrt("schreiben_ausserhalb_arbeitsbaum", f"cp a.txt werkstatt/{STORY}/organisation",
                      f"cp a.txt werkstatt/{STORY}/organisation/", f"cp a.txt werkstatt/{STORY}/organisation/a.txt")

    def test_opl47_optionen_die_das_ziel_umlenken_oder_verlinken(self):
        eigen = f"werkstatt/{STORY}/organisation"
        self.gesperrt("arbeitsbaum_option", f"cp -t /tmp {eigen}/a {eigen}/b", f"cp --target-directory=/tmp {eigen}/a {eigen}/b",
                      f"cp -l README.md {eigen}/b", f"cp -s README.md {eigen}/b", f"cp -r geruest {eigen}/g", f"rm --one-file-system {eigen}/a")

    def test_opl47_anweisungsdateien_und_joker(self):
        eigen = f"werkstatt/{STORY}/organisation"
        self.gesperrt("schreiben_namenssperre", f"cp CLAUDE.md {eigen}/")
        self.gesperrt("schreibziel_unklar", f"cp geruest/* {eigen}/", f"cp {eigen}/a")

    # FR-453: je Zeile mit cwd im Arbeitsbaum (Pfade ab dort) und im Firmenordner (Pfade ab dort).

    def beide_orte(self, regel, vorlage, *extra):
        """`{e}` in der Vorlage ist der Pfad zum eigenen Arbeitsbaum: leer mit cwd darin, sonst ab dem Firmenordner. Ohne `regel` bleibt die Zeile frei."""
        eigen = f"werkstatt/{STORY}/organisation"
        for cwd, e in ((self.home / eigen, ""), (self.home, eigen + "/")):
            for befehl in (vorlage, *extra):
                zeile = befehl.replace("{e}", e)
                with self.subTest(befehl=zeile, cwd=str(cwd)), self.als(UT):
                    code, _, fehler = guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": zeile}, "cwd": str(cwd)}))
                    self.assertEqual(code, 2 if regel else 0, fehler or f"nicht gesperrt: {zeile}")
                    if regel:
                        self.assertTrue(fehler.startswith(f"REFUSED {regel}"), fehler)

    def baum(self):
        """Arbeitsbaum mit dem Ordner `-x`, der Verweisdatei `.git` und einer fremden Story mit `.git`."""
        eigen = self.home / "werkstatt" / STORY / "organisation"
        (eigen / "-x").mkdir()
        (eigen / "ordner").mkdir()
        for datei in (eigen / "a.txt", eigen / ".git", self.home / "werkstatt" / "S-1" / "organisation" / ".git"):
            datei.write_text("x", encoding="utf-8")
        return eigen

    def test_fr453_b1_operand_mit_strich(self):
        self.baum()
        self.beide_orte("arbeitsbaum_option", "cp -- {e}a.txt -x/CLAUDE.md", "cp -- {e}a.txt -x/../CLAUDE.md", "cp -- {e}a.txt -x/../.claude/settings.json",
                        "cp -- {e}a.txt -x/../.git", "rm -- -x/../CLAUDE.md", "cp -- -x/a {e}b.txt", "rm -- -x")

    def test_fr453_b1_punkt_punkt(self):
        self.baum()
        self.beide_orte("schreibziel_unklar", "cp {e}a.txt {e}ordner/../CLAUDE.md", "cp {e}ordner/../a.txt {e}b.txt", "rm {e}ordner/../a.txt",
                        "rm -- {e}ordner/../.git", "cp {e}a.txt {e}ordner/..")

    def test_fr453_b1_ziel_und_operand_bestehen_schreiben(self):
        self.baum()
        self.beide_orte("schreiben_git", "rm {e}.git", "rm -f -- {e}.git", "cp {e}a.txt {e}.git")
        self.beide_orte("schreiben_namenssperre", "rm {e}CLAUDE.md", "rm {e}.claude/settings.json", "cp {e}a.txt {e}AGENTS.md")

    def test_fr453_b2_ziel_ordner_mit_quelle_git(self):
        self.baum()
        quelle = str(self.home / "werkstatt" / "S-1" / "organisation" / ".git")
        eigen = self.home / "werkstatt" / STORY / "organisation"
        self.gesperrt("schreiben_git", f"cp werkstatt/S-1/organisation/.git werkstatt/{STORY}/organisation",
                      f"cp werkstatt/S-1/organisation/.git werkstatt/{STORY}/organisation/",
                      f"cp werkstatt/{STORY}/organisation/a.txt werkstatt/S-1/organisation/.git werkstatt/{STORY}/organisation/")
        with self.als(UT):
            for ziel in (".", "./", str(eigen), f"{eigen}/"):
                with self.subTest(ziel=ziel):
                    code, _, fehler = guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": f"cp {quelle} {ziel}"}, "cwd": str(eigen)}))
                    self.assertEqual(code, 2, f"nicht gesperrt: {ziel}")
                    self.assertTrue(fehler.startswith("REFUSED schreiben_git"), fehler)

    def test_fr453_b3_rekursiv_mit_gesperrten_namen(self):
        eigen = self.baum()
        for ordner, name in (("g", ".git"), ("c", "CLAUDE.md"), ("l", "claude.local.md"), ("a", "AGENTS.md"), ("m", ".mcp.json"), ("d", ".claude")):
            (eigen / ordner / "tief" / "er").mkdir(parents=True)
            (eigen / ordner / "tief" / "er" / name).write_text("x", encoding="utf-8")
        self.beide_orte("schreiben_git", "rm -r {e}g", "rm -rf {e}g/", "rm -R {e}g/tief", "rm {e}g -r")
        for ordner in ("c", "l", "a", "m", "d"):
            self.beide_orte("schreiben_namenssperre", f"rm -r {{e}}{ordner}", f"rm -fR -- {{e}}{ordner}/")
        self.gesperrt("schreiben_git", f"rm -r werkstatt/{STORY}/organisation", f"rm -rf werkstatt/{STORY}/organisation/")
        (eigen / "verweis").symlink_to(eigen / "c")
        self.beide_orte("schreiben_namenssperre", "rm -r {e}verweis/")

    def test_fr453_b3_nicht_lesbarer_ordner(self):
        eigen = self.baum()
        (eigen / "u" / "zu").mkdir(parents=True)
        echt = os.scandir

        def scandir(pfad="."):
            if str(pfad).rstrip("/").endswith("u/zu"):
                raise PermissionError(13, "nicht lesbar", str(pfad))
            return echt(pfad)

        with mock.patch("os.scandir", scandir):
            self.beide_orte("schreibziel_unklar", "rm -r {e}u")

    def test_fr453_gegenfaelle_bleiben_frei(self):
        eigen = self.baum()
        (eigen / "normal" / "tief").mkdir(parents=True)
        (eigen / "normal" / "tief" / "b.txt").write_text("x", encoding="utf-8")
        (eigen / "normal" / "verweis").symlink_to(self.home / "werkstatt" / "S-1")  # Symlinks folgt die Prüfung nicht
        self.beide_orte(None, "rm {e}a.txt", "rm -r {e}normal", "rm -rf {e}normal/", "cp {e}a.txt {e}b.txt", "cp {e}a.txt {e}ordner",
                        "cp {e}a.txt {e}ordner/", "rm {e}a..b")

    # k3: Die Zeilen sind nur Testdaten für den Guard, keine wird ausgeführt. README.md liegt außerhalb des Arbeitsbaums.

    def test_k3_angehaengte_operanden(self):
        e = f"werkstatt/{STORY}/organisation"
        self.gesperrt("arbeitsbaum_zeile", "echo README.md | xargs rm", "echo README.md | xargs -n1 rm -f", "echo README.md | parallel rm",
                      f"echo README.md | xargs cp {e}/a {e}/b", f"echo README.md | xargs -n1 cp {e}/a", f"echo README.md | parallel cp {e}/a {e}/b")

    def test_k3_ordnerwechsel_der_in_der_shell_nicht_wirkt(self):
        e = f"werkstatt/{STORY}/organisation"
        for befehl in ("rm README.md", "cp a.txt README.md"):
            self.gesperrt("arbeitsbaum_zeile", f"cd {e} | {befehl}", f"pushd {e} | {befehl}", f"(cd {e}); {befehl}", f"false && cd {e}; {befehl}",
                          f"cd {e} & {befehl}")

    def test_k3_zuweisung_die_in_der_shell_nicht_wirkt(self):
        e = f"werkstatt/{STORY}/organisation"
        self.gesperrt("arbeitsbaum_zeile", f"X=README.md; false && X={e}/a; rm $X", f"X=README.md; false && X={e}/a; cp {e}/b $X")

    def test_k3_vorgeschaltete_befehle(self):
        e = f"werkstatt/{STORY}/organisation"
        for befehl in (f"rm {e}/a.txt", f"cp {e}/a.txt {e}/b.txt"):
            self.gesperrt("arbeitsbaum_zeile", f"env {befehl}", f"env env {befehl}", f"timeout 5 {befehl}", f"command {befehl}", f"nohup {befehl}",
                          f'bash -c "{befehl}"', f"env bash -c '{befehl}'", f"/bin/{befehl}")
        self.gesperrt("arbeitsbaum_zeile", f"find {e} -name a -exec rm {{}} +", f"find {e} -name a -exec cp {{}} {e}/b \\;")

    def test_k3_mehr_als_ein_einfacher_befehl(self):
        e = f"werkstatt/{STORY}/organisation"
        for befehl in (f"rm {e}/a.txt", f"cp {e}/a.txt {e}/b.txt"):
            self.gesperrt("arbeitsbaum_zeile", f"{befehl}\n{befehl}", f"{befehl};", f"{befehl} && true", f"{befehl} || true", f"{befehl} &",
                          f"true | {befehl}", f"({befehl})", f"{{ {befehl}; }}", f"! {befehl}", f"{befehl} > /dev/null", f"X=1 {befehl}",
                          f"if true; then {befehl}; fi")
        self.gesperrt("arbeitsbaum_zeile", f"cd {e} && rm a.txt", f"cd {e} && cp a.txt b.txt", f"rm {e}/$(echo a)", f"rm $HOME/a",
                      f"for f in {e}/a; do rm $f; done")

    def test_k3_einfacher_befehl_bleibt_frei(self):
        e = f"werkstatt/{STORY}/organisation"
        self.frei(f"rm '{e}/a b.txt'", f'cp "{e}/a.txt" {e}/ü.txt', f"rm {e}/a.txt\n")
        with self.als(UT):  # der Ordner aus einem früheren Aufruf (`cwd` des Hooks) gilt weiter
            for befehl in ("rm a.txt", "cp a.txt b.txt"):
                code, _, fehler = guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": befehl}, "cwd": str(self.home / e)}))
                self.assertEqual(code, 0, fehler)

    # S-1342 (ADR 152): ein Wort mit führendem `=` in einer rm- oder cp-Zeile, mit cwd im Arbeitsbaum (dort ließe es jede andere Prüfung durch).

    def im_baum(self, regel, *befehle):
        eigen = self.home / "werkstatt" / STORY / "organisation"
        for befehl in befehle:
            with self.subTest(befehl=befehl), self.als(UT):
                code, _, fehler = guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": befehl}, "cwd": str(eigen)}))
                self.assertEqual(code, 2 if regel else 0, fehler or f"nicht gesperrt: {befehl}")
                if regel:
                    self.assertTrue(fehler.startswith(f"REFUSED {regel}"), fehler)

    def test_s1342_cp_quelle_mit_gleich(self):
        self.im_baum("arbeitsbaum_option", "cp =a.txt b.txt", "cp '=a.txt' b.txt", 'cp "=a.txt" b.txt', "cp -- =a.txt b.txt", "cp c.txt =a.txt b.txt",
                     "cp ''=a.txt b.txt", "cp = b.txt")

    def test_s1342_cp_ziel_mit_gleich(self):
        self.im_baum("arbeitsbaum_option", "cp a.txt =b.txt", "cp a.txt '=b.txt'", 'cp a.txt "=b.txt"', "cp -p -- a.txt =b.txt", 'cp a.txt ""=b.txt')

    def test_s1342_rm_operand_mit_gleich(self):
        self.im_baum("arbeitsbaum_option", "rm =a.txt", "rm '=a.txt'", 'rm "=a.txt"', "rm -f -- =a.txt", "rm a.txt =b.txt", "rm -r =ordner",
                     "rm '='a.txt")

    def test_s1342_gleich_mitten_im_namen_bleibt_frei(self):
        self.im_baum(None, "cp a=b.txt c.txt", "cp a.txt c=d.txt", "cp 'a=b.txt' \"c=d.txt\"", "cp a.txt b=", "rm a=b.txt", "rm -f -- 'a==b'", "rm a=")

    def test_opl47_profil_erlaubt_nur_cp_rm_pruefsumme(self):
        muster = profile.bash_muster("umsetzung_code")
        self.assertTrue({"Bash(cp:*)", "Bash(rm:*)", "Bash(shasum -a 256:*)"} <= set(muster))
        self.assertFalse([m for m in muster if m.startswith(("Bash(python3:", "Bash(python3 -I", "Bash(mv:"))], "Skripte bleiben gesperrt (ADR 125)")


class A292Grund(test_aussen_grenze.GrenzeTest):
    go_ohne_ablage = test_aussen_grenze.K4AS160.go_ohne_ablage

    def test_grund_nur_durch_den_architekten(self):
        kennung = self.go_ohne_ablage()
        self.nein(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, notiz="x", grund="Ablage fehlt"), "grund_nur_architekt")


class Vz7Fortsetzen(FirmaTest):
    def test_t_po_setzt_an_der_rundengrenze_nicht_fort(self):
        from nachweis import entscheidung_buchen
        story = self.story_bereit()
        for _ in range(backlog.MAX_RUNDEN):
            with self.als("a1-autor-1"):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))
        fortsetzungen_verbrauchen(story)
        with self.als("a1-po"):
            beschluss = self.ok(entscheidung_buchen("team", f"{story} fortsetzen", ["fortsetzen", "anders"], "fortsetzen", "Grund", "eine Runde",
                                                    "2026-12-31", ["lesen"], story))["id"]
            self.nein(backlog.fortsetzen(story, beschluss), "grenze_fortsetzen")
