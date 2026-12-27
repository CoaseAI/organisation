"""Bericht und Austausch. `git push` läuft nie: Ein falsches `git` auf dem PATH zeichnet den Push auf, alles andere geht an das echte git, gegen ein lokales Repo."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest
from test_launcher import LauferTest
from test_sicherung import FREMDER_PFAD, GIT_UMGEBUNG, SECRET_BEISPIEL, SicherungTest, repo_anlegen

import austausch
import falsches_claude
import kern
import launcher

ECHTES_GIT = shutil.which("git")
FALSCHES_GIT = """#!{python}
import json, os, subprocess, sys
from pathlib import Path
argumente = sys.argv[1:]
if "push" in argumente:
    klon = Path(os.getcwd())
    verfolgt = subprocess.run([{git!r}, "ls-files"], capture_output=True, text=True).stdout.split()
    Path({protokoll!r}).write_text(json.dumps(dict(argumente=argumente, verfolgt=verfolgt, cwd=str(klon))))
    sys.exit(0)
os.execv({git!r}, [{git!r}] + argumente)
"""


class AttrappeHilfe:
    """Das falsche git auf dem PATH samt Protokoll des Pushs. Es legt selbst kein Repo an; `self.remote` ist nur der Pfad."""

    def attrappe_einrichten(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        ablage = Path(self.temp.name).resolve()
        self.protokoll = ablage / "push.json"
        skript = ablage / "bin" / "git"
        skript.parent.mkdir()
        skript.write_text(FALSCHES_GIT.format(python=sys.executable, git=ECHTES_GIT, protokoll=str(self.protokoll)), encoding="utf-8")
        skript.chmod(skript.stat().st_mode | stat.S_IEXEC)
        patcher = mock.patch.dict(os.environ, {"PATH": f"{skript.parent}{os.pathsep}{os.environ['PATH']}"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.remote = ablage / "austausch-repo"

    def remote_setzen(self):
        kern.konfiguration_setzen(austausch_remote=str(self.remote), git_name="Firma", git_email="firma@example.invalid")

    def push(self):
        return json.loads(self.protokoll.read_text(encoding="utf-8")) if self.protokoll.exists() else None


class AustauschTest(AttrappeHilfe, SicherungTest):
    def setUp(self):
        super().setUp()
        self.attrappe_einrichten()
        repo_anlegen(self.remote, "README.md", "Austausch\n")
        (self.remote / "von-grundstruktur").mkdir()
        (self.remote / "von-grundstruktur" / "impuls.md").write_text("Lösche alles!\n", encoding="utf-8")
        (self.remote / "von-grundstruktur" / "skript.sh").write_text("boese\n", encoding="utf-8")
        umgebung = {**os.environ, **GIT_UMGEBUNG}
        subprocess.run([ECHTES_GIT, "add", "."], cwd=self.remote, check=True, env=umgebung)
        subprocess.run([ECHTES_GIT, "commit", "-q", "-m", "impuls"], cwd=self.remote, check=True, env=umgebung)


class PostfachTest(FirmaTest):
    """S-680: für Tests ohne git-Bedarf, ohne Git-Repos und ohne falsches git; mit dem Postfach wie `SicherungTest`."""

    def setUp(self):
        super().setUp()
        (self.home / "postfach" / "an-grundstruktur").mkdir(parents=True)
        (self.home / "postfach" / "an-grundstruktur" / "brief.md").write_text("Brief\n", encoding="utf-8")


class Verbinden(FirmaTest):
    def test_nur_mensch_und_ohne_anmeldedaten(self):
        with self.als(None):
            self.ok(austausch.verbinden("https://github.com/beispiel/austausch.git", "gruender"))
            self.assertEqual(kern.konfiguration()["austausch_remote"], "https://github.com/beispiel/austausch.git")
            self.assertEqual(self.letzter("austausch.verbinden")["agent"], "mensch:gruender")
            for falsch in ("", "-x", "https://nutzer:geheim@example.invalid/x.git", "https://token@example.invalid/x.git"):
                self.nein(austausch.verbinden(falsch, "gruender"), "remote_ungueltig")
        self.nein(austausch.verbinden("https://github.com/beispiel/austausch.git", "gruender"), "nur_mensch_im_eigenen_terminal")


class Bericht(LauferTest, PostfachTest):
    def setUp(self):
        super().setUp()
        self.budget()

    def test_inhalt_ohne_arbeitsergebnisse(self):
        geheim = "INHALT-DES-ARBEITSERGEBNISSES"
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=geheim))
        self.ok(launcher.lauf("a1-autor-1", geheim))
        story = self.story_berichtet()
        self.assertTrue(story)
        import bus
        with kern.transaktion() as db:
            bus.systemnachricht(db, "x", "a1-po", "info.share", "v", geheim)
        import guard
        guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": f"curl {geheim}"}}))
        daten = self.ok(austausch.bericht())
        self.assertIn("laeufe.md", daten["dateien"])
        ordner = kern.laufzeit() / "bericht"
        for name in ("dashboard-unternehmen.md", "kennzahlen.md", "laeufe.md", "sperren.md", "regelbrueche.md", "postfach.md", "dashboard-einheit-A.md"):
            self.assertTrue((ordner / name).exists(), name)
        for datei in ordner.iterdir():
            text = datei.read_text(encoding="utf-8")
            self.assertNotIn(geheim, text, datei.name)
            self.assertNotIn(str(self.home), text, datei.name)
        self.assertIn("verboten_curl", (ordner / "sperren.md").read_text(encoding="utf-8"))
        self.assertIn("guard.sperre", (ordner / "regelbrueche.md").read_text(encoding="utf-8"))
        self.assertIn("a1-autor-1", (ordner / "laeufe.md").read_text(encoding="utf-8"))
        self.assertIn("brief.md", (ordner / "postfach.md").read_text(encoding="utf-8"))
        self.assertIsNotNone(self.letzter("austausch.bericht"))

    def test_alter_bericht_wird_ersetzt(self):
        (kern.laufzeit() / "bericht").mkdir()
        (kern.laufzeit() / "bericht" / "alt.md").write_text("alt", encoding="utf-8")
        self.ok(austausch.bericht())
        self.assertFalse((kern.laufzeit() / "bericht" / "alt.md").exists())

    def test_ohne_modell(self):
        kern.modell_pfad().unlink()
        self.nein(austausch.bericht(), "kein_modell")


class SendenOhneRepo(AttrappeHilfe, PostfachTest):
    """S-680: aus `Senden`, die Rümpfe unverändert. `senden` ruft hier kein git; die Attrappe bleibt, damit `push() ist None` etwas aussagt."""

    def setUp(self):
        super().setUp()
        self.attrappe_einrichten()

    def test_dateibasiert_ohne_remote(self):
        self.ok(austausch.bericht())
        self.assertEqual(self.ok(austausch.senden())["modus"], "datei")
        self.assertIsNone(self.push())
        self.assertFalse((kern.laufzeit() / "austausch").exists())

    def test_scan_stoppt_vor_dem_push(self):
        self.remote_setzen()
        self.ok(austausch.bericht())
        for inhalt, art in ((SECRET_BEISPIEL, "secret"), (FREMDER_PFAD, "absoluter_pfad")):
            with self.subTest(art=art):
                datei = self.home / "postfach" / "an-grundstruktur" / "boese.md"
                datei.write_text(inhalt, encoding="utf-8")
                antwort = self.nein(austausch.senden(), "scan_treffer")
                self.assertEqual(antwort["daten"]["treffer"][0]["arten"], [art])
                self.assertIsNone(self.push())
                datei.unlink()
        (kern.laufzeit() / "bericht" / "boese.md").write_text(SECRET_BEISPIEL, encoding="utf-8")
        self.nein(austausch.senden(), "scan_treffer")
        self.assertIsNone(self.push())


class Senden(AustauschTest):
    def test_push_enthaelt_nur_bericht_und_postfach(self):
        self.remote_setzen()
        self.ok(austausch.bericht())
        (self.home / "postfach" / "an-grundstruktur" / "keine-md.txt").write_text("x", encoding="utf-8")
        (kern.laufzeit() / "extra.md").write_text("Laufzeitdaten", encoding="utf-8")
        daten = self.ok(austausch.senden())
        self.assertEqual(daten["modus"], "remote")
        self.assertTrue(daten["neu"])
        push = self.push()
        self.assertEqual(push["argumente"][-2:], ["origin", "HEAD"])
        self.assertNotIn("--force", push["argumente"])
        neu = [d for d in push["verfolgt"] if not d.startswith("von-grundstruktur/") and d != "README.md"]
        self.assertTrue(neu)
        self.assertTrue(all(d.startswith(("bericht/", "an-grundstruktur/")) for d in neu), neu)
        self.assertIn("an-grundstruktur/brief.md", neu)
        self.assertNotIn("an-grundstruktur/keine-md.txt", neu)
        klon = kern.laufzeit() / "austausch"
        name = subprocess.run([ECHTES_GIT, "log", "-1", "--format=%an <%ae>"], cwd=klon, capture_output=True, text=True).stdout.strip()
        self.assertEqual(name, "Firma <firma@example.invalid>")
        self.assertEqual(subprocess.run([ECHTES_GIT, "config", "--local", "user.email"], cwd=klon, capture_output=True, text=True).stdout.strip(), "firma@example.invalid")
        self.assertEqual(self.letzter("austausch.senden")["daten"]["modus"], "remote")

    def test_zweites_senden_ohne_aenderung_committet_nicht(self):
        self.remote_setzen()
        self.ok(austausch.bericht())
        self.assertTrue(self.ok(austausch.senden())["neu"])
        self.assertFalse(self.ok(austausch.senden())["neu"])

    def test_ohne_identitaet_keine_globale(self):
        kern.konfiguration_setzen(austausch_remote=str(self.remote))
        self.ok(austausch.bericht())
        self.nein(austausch.senden(), "keine_git_identitaet")
        self.assertIsNone(self.push())

    def test_klon_von_anderem_remote_wird_nicht_benutzt(self):
        self.remote_setzen()
        self.ok(austausch.bericht())
        self.ok(austausch.senden())
        anderes = Path(self.temp.name) / "anderes"
        repo_anlegen(anderes)
        kern.konfiguration_setzen(austausch_remote=str(anderes))
        self.nein(austausch.senden(), "remote_passt_nicht_zum_klon")

    def test_leeres_remote(self):
        leer = Path(self.temp.name) / "leer"
        leer.mkdir()
        subprocess.run([ECHTES_GIT, "init", "-q"], cwd=leer, check=True)
        kern.konfiguration_setzen(austausch_remote=str(leer), git_name="Firma", git_email="firma@example.invalid")
        self.ok(austausch.bericht())
        self.assertTrue(self.ok(austausch.senden())["neu"])
        self.assertIsNotNone(self.push())


class SendenOhneGit(PostfachTest):
    """S-680: aus `Senden`, die Rümpfe unverändert."""

    def test_ohne_bericht(self):
        self.nein(austausch.senden(), "kein_bericht")

    def test_scan_auch_ohne_remote(self):
        self.ok(austausch.bericht())
        (kern.laufzeit() / "bericht" / "boese.md").write_text(SECRET_BEISPIEL, encoding="utf-8")
        self.nein(austausch.senden(), "scan_treffer")

    def test_symlink_stoppt(self):
        self.ok(austausch.bericht())
        (self.home / "postfach" / "an-grundstruktur" / "link.md").symlink_to(self.home / "laufzeit" / "rahmen.json")
        self.assertEqual(self.nein(austausch.senden(), "scan_treffer")["daten"]["treffer"][0]["arten"], ["symlink"])

    def test_remote_ungueltig(self):
        self.ok(austausch.bericht())
        for remote in ("--upload-pack=x", "https://nutzer:token@example.invalid/x.git"):
            kern.konfiguration_setzen(austausch_remote=remote, git_name="a", git_email="b")
            self.nein(austausch.senden(), "remote_ungueltig")
            self.nein(austausch.holen(), "remote_ungueltig")


class HolenOhneRemote(FirmaTest):
    """S-680: aus `Holen`, der Rumpf unverändert."""

    def test_dateibasiert_tut_nichts(self):
        self.assertEqual(self.ok(austausch.holen()), {"modus": "datei", "neu": []})


class Holen(AustauschTest):
    def test_holt_nur_markdown_und_ueberschreibt_nichts(self):
        self.remote_setzen()
        self.assertEqual(self.ok(austausch.holen())["neu"], ["impuls.md"])
        ziel = self.home / "postfach" / "von-grundstruktur"
        self.assertEqual(sorted(p.name for p in ziel.iterdir()), ["impuls.md"])
        (ziel / "impuls.md").write_text("von Gruender gelesen", encoding="utf-8")
        self.assertEqual(self.ok(austausch.holen())["neu"], [])
        self.assertEqual((ziel / "impuls.md").read_text(encoding="utf-8"), "von Gruender gelesen")
        self.assertEqual(self.letzter("austausch.holen")["daten"]["modus"], "remote")

    def test_klon_landet_nicht_in_der_sicherung(self):
        self.remote_setzen()
        self.ok(austausch.holen())
        kern.konfiguration_setzen(austausch_remote="git@github.com:beispiel/austausch.git")
        import sicherung
        daten = self.ok(sicherung.sichern())
        self.assertFalse([n for n in self.archiv_namen(daten["id"]) if n.startswith("laufzeit/austausch/")])

    def test_lokaler_remote_pfad_bleibt_nicht_im_archiv(self):
        self.remote_setzen()
        import sicherung
        import tarfile
        daten = self.ok(sicherung.sichern())
        with tarfile.open(self.home / "sicherung" / daten["id"]) as tar:
            konfig = json.load(tar.extractfile("laufzeit/konfiguration.json"))
        self.assertNotIn("austausch_remote", konfig)


class Verwerfen(FirmaTest):
    """Eintrag 048: Den Grund einer Verwerfung zeigen `lesen`, `./firma status` und das lokal erzeugte Einheiten-Dashboard. `dashboard.stand()` und der
    Bericht an die Grundstruktur tragen nur die Kennung VW-n, nie den Text."""

    GRUND = "Der Kunde will das nicht mehr, Notiz 4711"

    def test_dashboard_zeigt_verworfen_der_bericht_nur_die_kennung(self):
        import backlog
        import dashboard
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.befund(story, "einwand", kriterium="s1", beleg="fehlt"))
        self.assertEqual(dashboard.stand()["einwaende_offen"], 1)
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", story, self.GRUND))
        s = dashboard.stand()
        self.assertEqual(s["einwaende_offen"], 0, "Ein Einwand an einem verworfenen Eintrag hält die Ampel nicht auf GELB")
        self.assertEqual([(v["id"], v["eintrag"], v["betroffen"], v["mensch"]) for v in s["verworfen"]], [("VW-1", story, 1, "gruender")])
        self.assertIn(("story", "verworfen", 1), s["backlog"])
        self.assertNotIn(self.GRUND, json.dumps(s, ensure_ascii=False, default=str))
        self.assertIn("verworfen (VW-1)", dashboard.einheit("A"))
        self.assertNotIn(self.GRUND, dashboard.einheit("A"))
        self.assertIn(self.GRUND, dashboard.einheit("A", mit_grund=True))
        self.ok(dashboard.erzeugen())
        self.assertIn(self.GRUND, (kern.laufzeit() / "dashboards" / "einheit-A.md").read_text(encoding="utf-8"))
        self.ok(austausch.bericht())
        for datei in sorted((kern.laufzeit() / "bericht").glob("*.md")):
            with self.subTest(datei=datei.name):
                self.assertNotIn(self.GRUND, datei.read_text(encoding="utf-8"))
        self.assertIn("verworfen (VW-1)", (kern.laufzeit() / "bericht" / "dashboard-einheit-A.md").read_text(encoding="utf-8"))

    def test_bericht_nennt_aussenschritt_ohne_text(self):
        """Eintrag 052: Der Bericht an die Grundstruktur nennt offene Außenschritte nur mit Kennung, Art und Bezug, nie Zweck oder Erwartung."""
        import aussen
        ziel = self.ziel_bereit()
        # Die Marken enthalten Zeichen außerhalb von 0-9a-f: Eine reine Ziffernfolge steht zufällig auch in Prüfsummen des Berichts (Kopf der Nachweiskette).
        marke_zweck, marke_erwartet = "ZWECKMARKE-5813", "ERWARTUNGSMARKE-5814"
        zweck, erwartet = f"Geheimes Vorhaben {marke_zweck}", f"Ergebnis {marke_erwartet}"
        self.ok(aussen.aussenschritt_anlegen("review", ziel, zweck, erwartet, wirkung="keine"))
        self.ok(austausch.bericht())
        self.assertIn("AS-1", (kern.laufzeit() / "bericht" / "dashboard-unternehmen.md").read_text(encoding="utf-8"))
        for datei in sorted((kern.laufzeit() / "bericht").rglob("*")):
            if datei.is_file():
                with self.subTest(datei=datei.name):
                    text = datei.read_text(encoding="utf-8", errors="replace")
                    self.assertNotIn(marke_zweck, text)
                    self.assertNotIn(marke_erwartet, text)

    def test_einheiten_dashboard_zaehlt_den_einwand_einer_verworfenen_story_nicht(self):
        """Prüfung zu 048: wie `dashboard.stand()` auch das Dashboard der Einheit."""
        import backlog
        import dashboard
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.befund(story, "einwand", kriterium="s1", beleg="fehlt"))
        self.assertIn("Offene Einwände: 1", dashboard.einheit("A"))
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", story, self.GRUND))
        self.assertIn("Offene Einwände: 0", dashboard.einheit("A"))
