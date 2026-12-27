"""Sicherung im Safe State, Scan, Prüfung des Archivs, Update, Dashboard. Mit echten kleinen Git-Repos, ohne Netz."""
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from unittest import mock

from test_launcher import LauferTest

import dashboard
import kern
import launcher
import rahmen
import sicherung
from hilfe import FirmaTest

GIT_UMGEBUNG = {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid", "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
# Zusammengesetzt, damit die Quelle dieses Tests selbst den Scan besteht.
SECRET_BEISPIEL = "ghp_" + "a1B2c3D4e5" * 3
FREMDER_PFAD = "/Users/" + "jemand/projekt"


def repo_anlegen(ordner, datei="README.md", inhalt="Inhalt\n"):
    ordner.mkdir(parents=True, exist_ok=True)
    umgebung = {**os.environ, **GIT_UMGEBUNG}
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=ordner, check=True, env=umgebung)
    (ordner / datei).write_text(inhalt, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=ordner, check=True, env=umgebung)
    subprocess.run(["git", "commit", "-q", "-m", "erster"], cwd=ordner, check=True, env=umgebung)


class ArchivListe:
    def archive(self):
        return sorted(p.name for p in (self.home / "sicherung").glob("firma-*.tar.gz")) if (self.home / "sicherung").exists() else []


class SicherungTest(ArchivListe, LauferTest):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull})
        patcher.start()
        self.addCleanup(patcher.stop)
        repo_anlegen(self.home / "geruest")
        repo_anlegen(self.home / "produkte" / "coaseAI", "code.py", "print(1)\n")
        (self.home / "postfach" / "an-grundstruktur").mkdir(parents=True)
        (self.home / "postfach" / "an-grundstruktur" / "brief.md").write_text("Brief\n", encoding="utf-8")
        self.budget()

    def archiv_namen(self, name):
        with tarfile.open(self.home / "sicherung" / name) as tar:
            return tar.getnames()


class SichernOhneGit(ArchivListe, FirmaTest):
    """S-680: aus `Sichern`, der Rumpf unverändert. `sichern` verweigert im Safe State, also vor dem Bauen des Archivs und damit vor jedem git."""

    def test_kein_safe_state_mit_laufendem_prozess(self):
        kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-9" / "prozess.json", {
            "run": "L-9", "agent": "a1-autor-1", "instanz": "I", "modell": "m", "gegenstand": "g", "story": "", "kette": "", "topf": "betrieb", "einheit": "A", "org_version": "", "start": "",
            "launcher_pid": os.getpid(), "launcher_start": launcher.prozess_start(os.getpid()), "max_usd": 1})
        antwort = self.nein(sicherung.sichern(frist_s=0.3), "kein_safe_state")
        self.assertEqual(antwort["daten"]["laeufe"], ["L-9"])
        self.assertEqual(self.archive(), [])
        self.assertFalse(kern.stop_aktiv())
        self.assertFalse(list((self.home / "sicherung").glob(".*")) if (self.home / "sicherung").exists() else [])


class Sichern(SicherungTest):
    def test_inhalt_und_manifest(self):
        self.ok(launcher.lauf("a1-autor-1", "x"))
        kern.konfiguration_setzen(git_name="Jemand", git_email="jemand@example.invalid")
        (kern.laufzeit() / "mcp").mkdir()
        (kern.laufzeit() / "mcp" / "a.json").write_text(json.dumps({"pfad": str(self.home)}), encoding="utf-8")
        (kern.laufzeit() / "dashboards").mkdir()
        (kern.laufzeit() / "dashboards" / "x.md").write_text("erzeugt", encoding="utf-8")
        (kern.laufzeit() / "laeufe" / "L-1" / "mcp.json").write_text(json.dumps({"pfad": str(self.home)}), encoding="utf-8")
        kopf = kern.kette_pruefen()["kopf"]
        daten = self.ok(sicherung.sichern())
        self.assertEqual(self.archive(), [daten["id"]])
        self.assertEqual(daten["hash_kopf"], kopf)
        namen = self.archiv_namen(daten["id"])
        for pflicht in ("manifest.json", "laufzeit/nachweis.jsonl", "laufzeit/firma.sqlite", "laufzeit/rahmen.json", "laufzeit/konfiguration.json",
                        "postfach/an-grundstruktur/brief.md", "geruest.bundle", "produkte/coaseAI.bundle"):
            self.assertIn(pflicht, namen)
        for verboten in ("laufzeit/mcp/a.json", "laufzeit/modell.json", "laufzeit/dashboards/x.md", "laufzeit/laeufe/L-1/mcp.json", "laufzeit/firma.sqlite-wal", "laufzeit/STOP",
                         "laufzeit/laeufe/L-1/ergebnis.json", "laufzeit/laeufe/L-1/auftrag.md"):  # 0.14.0, K3: Dateien der Läufe unterliegen der Löschfrist und stehen nicht im Archiv
            self.assertNotIn(verboten, namen)
        with tempfile.TemporaryDirectory() as ablage:
            with tarfile.open(self.home / "sicherung" / daten["id"]) as tar:
                self.assertEqual({m.uname for m in tar.getmembers()}, {""})
                self.assertEqual({m.uid for m in tar.getmembers()}, {0})
                tar.extractall(ablage, filter="data")
            ablage = Path(ablage)
            manifest = json.loads((ablage / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["hash_kopf"], kopf)
            self.assertEqual(manifest["version"], "0.3.0")
            self.assertEqual(len(manifest["commit"]), 40)
            self.assertEqual(set(manifest["pruefsummen"]), set(namen) - {"manifest.json"})
            konfig = json.loads((ablage / "laufzeit" / "konfiguration.json").read_text(encoding="utf-8"))
            self.assertNotIn("git_name", konfig, "Name und Adresse wandern nicht mit")
            self.assertNotIn("git_email", konfig)
            for datei in ablage.rglob("*"):
                if datei.is_file() and datei.suffix != ".bundle":
                    roh = datei.read_bytes().decode("utf-8", "replace")
                    self.assertNotIn(str(self.home), roh, datei.name)
                    self.assertNotIn(self.home.name, roh, datei.name)
            bundle = subprocess.run(["git", "bundle", "verify", str(ablage / "geruest.bundle")], capture_output=True, text=True, cwd=self.home / "geruest")
            self.assertEqual(bundle.returncode, 0, bundle.stderr)
            with sqlite3.connect(ablage / "laufzeit" / "firma.sqlite") as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM laeufe").fetchone()[0], 1)
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        eintrag = self.letzter("sicherung.sichern")
        self.assertEqual(eintrag["daten"]["archiv"], daten["id"])
        self.assertEqual(eintrag["daten"]["hash_kopf"], kopf)

    def test_stop_danach_wieder_offen_wenn_er_vorher_offen_war(self):
        self.ok(sicherung.sichern())
        self.assertFalse(kern.stop_aktiv())
        kern.stop_pfad().write_text("x", encoding="utf-8")
        self.ok(sicherung.sichern())
        self.assertTrue(kern.stop_aktiv(), "Ein Kill-Switch von vorher bleibt stehen")

    def test_stop_bei_fehlschlag_wieder_offen(self):
        (kern.laufzeit() / "laeufe").mkdir(exist_ok=True)
        kern.text_schreiben(kern.laufzeit() / "x.md", SECRET_BEISPIEL)
        self.nein(sicherung.sichern(), "scan_treffer")
        self.assertFalse(kern.stop_aktiv())
        self.assertEqual(self.archive(), [])

    def test_kein_safe_state_mit_gueltiger_sperre(self):
        kern.sperre_nehmen("a1-autor-1", "S-1", "L-1")
        self.nein(sicherung.sichern(frist_s=0.2), "kein_safe_state")
        kern.sperre_loesen("a1-autor-1", "S-1")
        self.ok(sicherung.sichern())

    def test_verwaister_lauf_haelt_die_sicherung_nicht_auf(self):
        kern.sperre_nehmen("a1-autor-1", "g", "L-9")
        kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-9" / "prozess.json", {
            "run": "L-9", "agent": "a1-autor-1", "instanz": "I", "modell": "claude-haiku-5-5", "gegenstand": "g", "story": "", "kette": "", "topf": "betrieb", "einheit": "A", "org_version": "", "start": "",
            "launcher_pid": 999999, "launcher_start": "x", "max_usd": 1})
        self.ok(sicherung.sichern())

    def test_scan_bricht_ab_und_nennt_nur_die_stelle(self):
        faelle = [(kern.laufzeit() / "sitzungen" / "S-5" / "x.md", SECRET_BEISPIEL, "secret"), (self.home / "postfach" / "an-grundstruktur" / "y.md", FREMDER_PFAD, "absoluter_pfad"),
                  (kern.laufzeit() / "pruefung" / "z.md", str(self.home), "absoluter_pfad"), (kern.laufzeit() / "w.md", "-----BEGIN RSA " + "PRIVATE KEY-----", "secret"),
                  (kern.laufzeit() / "v.md", "sk-ant-" + "abcdefghij1234", "secret"), (kern.laufzeit() / "u.md", "AKIA" + "ABCDEFGHIJKLMNOP", "secret")]
        for datei, inhalt, art in faelle:
            with self.subTest(datei=datei.name):
                datei.parent.mkdir(parents=True, exist_ok=True)
                datei.write_text(inhalt, encoding="utf-8")
                antwort = self.nein(sicherung.sichern(), "scan_treffer")
                self.assertEqual(self.archive(), [])
                treffer = antwort["daten"]["treffer"]
                self.assertEqual(treffer[0]["arten"], [art])
                self.assertTrue(treffer[0]["datei"].endswith(datei.name))
                self.assertNotIn(inhalt, json.dumps(antwort))
                self.assertNotIn(inhalt, kern.nachweis_pfad().read_text(encoding="utf-8"))
                datei.unlink()
        self.ok(sicherung.sichern())

    def test_scan_findet_auch_im_sqlite(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO zaehler (name, wert) VALUES (?, 1)", (SECRET_BEISPIEL,))
        self.nein(sicherung.sichern(), "scan_treffer")

    def test_geloeschtes_bleibt_nicht_in_freien_seiten(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO zaehler (name, wert) VALUES (?, 1)", (SECRET_BEISPIEL,))
        with kern.transaktion() as db:
            db.execute("DELETE FROM zaehler WHERE name = ?", (SECRET_BEISPIEL,))
        self.ok(sicherung.sichern())

    def test_scan_findet_secret_im_repo(self):
        repo_anlegen(self.home / "produkte" / "anderes", "geheim.txt", SECRET_BEISPIEL)
        antwort = self.nein(sicherung.sichern(), "scan_treffer")
        self.assertEqual(antwort["daten"]["treffer"][0]["datei"], "produkte/anderes.bundle:geheim.txt")

    def test_symlink_wird_nicht_mitgesichert(self):
        (kern.laufzeit() / "link").symlink_to(self.home / "geruest" / "README.md")
        daten = self.ok(sicherung.sichern())
        self.assertNotIn("laufzeit/link", self.archiv_namen(daten["id"]))
        (self.home / "postfach" / "an-grundstruktur" / "link.md").symlink_to(self.home / "geruest" / "README.md")
        antwort = self.nein(sicherung.sichern(), "scan_treffer")
        self.assertEqual(antwort["daten"]["treffer"][0]["arten"], ["symlink"])

    def test_leeres_produkt_repo_ist_kein_fehler(self):
        leer = self.home / "produkte" / "leer"
        leer.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=leer, check=True)
        daten = self.ok(sicherung.sichern())
        self.assertEqual(daten["leere_repos"], ["leer"])
        self.assertNotIn("produkte/leer.bundle", self.archiv_namen(daten["id"]))

    def test_ohne_geruest_repo_und_mit_defekter_kette(self):
        shutil.rmtree(self.home / "geruest" / ".git")
        self.nein(sicherung.sichern(), "geruest_kein_repo")
        repo_anlegen(self.home / "geruest")
        kern.nachweis("x", {"a": 1})
        text = kern.nachweis_pfad().read_text(encoding="utf-8")
        kern.nachweis_pfad().write_text(text.replace('"a":1', '"a":2'), encoding="utf-8")
        self.nein(sicherung.sichern(), "kette_defekt")

    def test_laufzeit_im_archiv_besteht_kette_pruefen_nach_laufen(self):
        self.ok(launcher.lauf("a1-autor-1", "x"))
        self.ok(launcher.lauf("a1-autor-2", "y"))
        daten = self.ok(sicherung.sichern())
        self.ok(sicherung.archiv_pruefen(self.home / "sicherung" / daten["id"]))
        self.assertEqual(os.environ["COASE_HOME"], str(self.home))


class Aussenschritt(SicherungTest):
    def test_aussenschritt_kommt_in_die_sicherung(self):
        """Eintrag 052: Paket und Ergebnis liegen unter laufzeit/aussen/ und gehen mit in die Sicherung; beides ging vorher durch den Scan."""
        import aussen
        (self.home / "werkstatt" / "S-1" / "paket").mkdir(parents=True)
        (self.home / "werkstatt" / "S-1" / "paket" / "README.md").write_text("Quelle\n", encoding="utf-8")
        ziel = self.ziel_bereit()
        self.ok(aussen.aussenschritt_anlegen("probe", ziel, "Probe", "Log", "werkstatt/S-1/paket", wirkung="keine"))
        with tempfile.TemporaryDirectory() as fremd:
            (Path(fremd) / "probe.log").write_text("ok\n", encoding="utf-8")
            with self.als(None):
                self.ok(aussen.abschliessen_mensch("gruender", "AS-1", [str(Path(fremd) / "probe.log")]))
        daten = self.ok(sicherung.sichern())
        namen = self.archiv_namen(daten["id"])
        self.assertIn("laufzeit/aussen/AS-1/ergebnis/probe.log", namen)
        self.assertIn("laufzeit/aussen/AS-1/paket/README.md", namen)

    def test_schluessel_im_dateinamen_haelt_die_sicherung_nicht_an(self):
        """Eintrag 052: Ein Dateiname, der wie ein Schlüssel aussieht, kommt weder als Paket noch als Ergebnis in Tabelle und Kette."""
        import aussen
        name = "sk-" + "ant-" + "a" * 12 + ".txt"  # zur Laufzeit zusammengesetzt, damit diese Quelle den Scan besteht
        (self.home / "werkstatt" / "S-1" / "paket").mkdir(parents=True)
        (self.home / "werkstatt" / "S-1" / "paket" / name).write_text("Quelle\n", encoding="utf-8")
        ziel = self.ziel_bereit()
        self.nein(aussen.aussenschritt_anlegen("probe", ziel, "Probe", "Log", "werkstatt/S-1/paket", wirkung="keine"), "paket_dateiname_scan")
        self.ok(aussen.aussenschritt_anlegen("probe", ziel, "Probe ohne Paket", "Log", wirkung="keine"))
        with tempfile.TemporaryDirectory() as fremd:
            (Path(fremd) / name).write_text("ok\n", encoding="utf-8")
            with self.als(None):
                self.nein(aussen.abschliessen_mensch("gruender", "AS-1", [str(Path(fremd) / name)]), "dateiname_scan")
        self.ok(sicherung.sichern())


class ArchivPruefen(SicherungTest):
    def setUp(self):
        super().setUp()
        self.ok(launcher.lauf("a1-autor-1", "x"))
        self.name = self.ok(sicherung.sichern())["id"]
        self.pfad = self.home / "sicherung" / self.name
        self.arbeit = tempfile.TemporaryDirectory()
        self.addCleanup(self.arbeit.cleanup)
        self.ordner = Path(self.arbeit.name) / "inhalt"
        with tarfile.open(self.pfad) as tar:
            tar.extractall(self.ordner, filter="data")

    def neu_packen(self):
        neu = Path(self.arbeit.name) / "neu.tar.gz"
        with tarfile.open(neu, "w:gz") as tar:
            tar.add(self.ordner, arcname=".")
        return neu

    def manifest(self):
        return json.loads((self.ordner / "manifest.json").read_text(encoding="utf-8"))

    def test_gutes_archiv(self):
        daten = self.ok(sicherung.archiv_pruefen(self.pfad))
        self.assertEqual(daten["version"], "0.3.0")
        self.assertIsNotNone(self.letzter("sicherung.archiv_pruefen"))

    def test_veraenderte_datei(self):
        (self.ordner / "laufzeit" / "rahmen.json").write_text("{}", encoding="utf-8")
        self.nein(sicherung.archiv_pruefen(self.neu_packen()), "pruefsumme_falsch")

    def test_fehlende_und_zusaetzliche_datei(self):
        (self.ordner / "geruest.bundle").unlink()
        self.nein(sicherung.archiv_pruefen(self.neu_packen()), "archiv_unvollstaendig")
        with tarfile.open(self.pfad) as tar:
            tar.extract("geruest.bundle", self.ordner, filter="data")
        (self.ordner / "boese.py").write_text("x", encoding="utf-8")
        self.nein(sicherung.archiv_pruefen(self.neu_packen()), "archiv_unvollstaendig")

    def test_manifest_fehlt(self):
        (self.ordner / "manifest.json").unlink()
        self.nein(sicherung.archiv_pruefen(self.neu_packen()), "manifest_fehlt")

    def _manifest_nachziehen(self):
        manifest = self.manifest()
        for relativ in manifest["pruefsummen"]:
            manifest["pruefsummen"][relativ] = sicherung._sha256(self.ordner / relativ)
        return manifest

    def test_veraenderte_kette_auch_mit_passenden_pruefsummen(self):
        kette = self.ordner / "laufzeit" / "nachweis.jsonl"
        kette.write_text(kette.read_text(encoding="utf-8").replace('"agent":"a1-autor-1"', '"agent":"a1-autor-2"'), encoding="utf-8")
        (self.ordner / "manifest.json").write_text(json.dumps(self._manifest_nachziehen()), encoding="utf-8")
        self.nein(sicherung.archiv_pruefen(self.neu_packen()), "kette_defekt")

    def test_abgeschnittene_kette(self):
        kette = self.ordner / "laufzeit" / "nachweis.jsonl"
        kette.write_text("".join(kette.read_text(encoding="utf-8").splitlines(True)[:-2]), encoding="utf-8")
        (self.ordner / "manifest.json").write_text(json.dumps(self._manifest_nachziehen()), encoding="utf-8")
        self.nein(sicherung.archiv_pruefen(self.neu_packen()), "kette_defekt")

    def test_kopf_passt_nicht_zum_manifest(self):
        manifest = self.manifest()
        manifest["hash_kopf"] = "0" * 64
        (self.ordner / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.nein(sicherung.archiv_pruefen(self.neu_packen()), "kopf_passt_nicht_zum_manifest")


class ArchivOhneVorlage(FirmaTest):
    """S-680: aus `ArchivPruefen`, die Rümpfe unverändert. Beide brauchen kein gesichertes Archiv, also kein git."""

    def setUp(self):
        super().setUp()
        self.arbeit = tempfile.TemporaryDirectory()
        self.addCleanup(self.arbeit.cleanup)

    def test_gefehlt_unlesbar(self):
        self.nein(sicherung.archiv_pruefen(self.home / "gibt-es-nicht.tar.gz"), "archiv_fehlt")
        kaputt = Path(self.arbeit.name) / "kaputt.tar.gz"
        kaputt.write_bytes(b"kein archiv")
        self.nein(sicherung.archiv_pruefen(kaputt), "archiv_unlesbar")

    def test_unsichere_eintraege(self):
        for name, art in (("../boese", tarfile.REGTYPE), ("/abs/boese", tarfile.REGTYPE), ("link", tarfile.SYMTYPE)):
            with self.subTest(name=name):
                neu = Path(self.arbeit.name) / "boese.tar.gz"
                with tarfile.open(neu, "w:gz") as tar:
                    info = tarfile.TarInfo(name)
                    info.type = art
                    info.linkname = "/etc/passwd" if art == tarfile.SYMTYPE else ""
                    tar.addfile(info)
                self.nein(sicherung.archiv_pruefen(neu), "archiv_unsicherer_eintrag")


class Scan(FirmaTest):
    def test_bereinigen(self):
        text = sicherung.bereinigen(f"A {self.home}/x B {FREMDER_PFAD}/y C {SECRET_BEISPIEL} D {Path.home()}/z")
        self.assertEqual(sicherung.scan(text.encode("utf-8")), [])
        self.assertIn("<firma>/x", text)
        self.assertIn("<entfernt>", text)

    def test_url_und_relativer_pfad_sind_keine_treffer(self):
        self.assertEqual(sicherung.scan(b"https://example.com/home/x und laufzeit/nachweis.jsonl und a[entfernt]"), [])

    def test_datei_url_und_home_als_wurzel(self):
        self.assertEqual(sicherung.scan(("file:///Users/" + "jemand/x").encode("utf-8")), ["absoluter_pfad"])
        with mock.patch.object(Path, "home", return_value=Path("/")):
            self.assertEqual(sicherung.bereinigen("a/b und /c"), "a/b und /c")

    def test_eigene_pfade_nur_an_pfadgrenzen(self):
        """S-788 (U3): HOME=/tmp darf den längeren Pfad /private/tmp/… nicht zerstückeln."""
        lang = "/private" + "/tmp/ablage-probe/x"
        with mock.patch.object(Path, "home", return_value=Path("/tmp")), mock.patch.object(Path, "resolve", lambda p, strict=False: p):
            for roh, soll in ((f"A {lang} B", "A <pfad> B"), ("/tmp/x", "~/x"), ("in /tmp.", "in ~."), ('"/tmp"', '"~"'),
                              ("a\\n/tmp/x", "a\\n~/x"), ("/tmpfoo /tmp-alt /tmp.bak", "/tmpfoo /tmp-alt /tmp.bak")):
                with self.subTest(roh):
                    self.assertEqual(sicherung.bereinigen(roh), soll)

    def test_treffer(self):
        self.assertEqual(sicherung.scan(("Pfad /home/" + "jemand/x").encode("utf-8")), ["absoluter_pfad"])
        self.assertEqual(sicherung.scan(("C:\\Users\\" + "jemand").encode("utf-8")), ["absoluter_pfad"])
        self.assertEqual(sicherung.scan(("ANTHROPIC_API" + "_KEY=abc").encode("utf-8")), ["secret"])

    def test_eigene_quellen_bestehen_den_secret_scan(self):
        """Das Gerüst liegt als Bundle im Archiv. Seine Quellen dürfen die Sicherung nicht selbst aufhalten."""
        import hilfe
        for datei in list(hilfe.PLATTFORMEN_ORDNER.rglob("*.py")):
            self.assertNotIn("secret", sicherung.scan(datei.read_bytes()), datei.name)


class Update(SicherungTest):
    def erzeugen_anlegen(self, inhalt):
        (self.home / "geruest" / "bootstrap").mkdir(exist_ok=True)
        (self.home / "geruest" / "bootstrap" / "erzeugen.py").write_text(inhalt, encoding="utf-8")
        umgebung = {**os.environ, **GIT_UMGEBUNG}
        subprocess.run(["git", "add", "."], cwd=self.home / "geruest", check=True, env=umgebung)
        subprocess.run(["git", "commit", "-q", "-m", "erzeugen"], cwd=self.home / "geruest", check=True, env=umgebung)
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.home / "geruest", capture_output=True, text=True, check=True).stdout.strip()

    def test_erzeugen_fehlt(self):
        with self.als(None):
            self.nein(sicherung.update(), "erzeugen_fehlt")
        self.assertFalse(kern.stop_aktiv())

    def test_erfolg_ruft_erzeugen_mit_der_firma(self):
        commit = self.erzeugen_anlegen("import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text('ja')\n")
        with self.als(None):
            daten = self.ok(sicherung.update())
        self.assertEqual(daten["neu"], commit)
        self.assertEqual((self.home / "erzeugt.txt").read_text(), "ja")
        self.assertEqual(self.letzter("sicherung.update")["agent"], "mensch:gruender")
        self.assertFalse(kern.stop_aktiv())

    def test_fehlschlag_geht_zurueck_auf_den_alten_commit(self):
        alt = self.erzeugen_anlegen("import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text('alt')\n")
        schlecht = self.erzeugen_anlegen("raise SystemExit(3)\n")
        subprocess.run(["git", "checkout", "-q", alt], cwd=self.home / "geruest", check=True)
        with self.als(None):
            self.nein(sicherung.update(ref=schlecht), "erzeugen_fehlgeschlagen")
        kopf = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.home / "geruest", capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(kopf, alt)
        self.assertEqual((self.home / "erzeugt.txt").read_text(), "alt")

    def test_branchname_meint_den_stand_von_origin(self):
        """Firmen-Update 2026-11-04: Der gleichnamige lokale Zweig aus dem Klon stand auf dem alten Commit, `update --ref <branch>` blieb dort."""
        self.erzeugen_anlegen("import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text('alt')\n")
        umgebung = {**os.environ, **GIT_UMGEBUNG}
        geruest = self.home / "geruest"
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        quelle = Path(temp.name) / "quelle"
        subprocess.run(["git", "clone", "-q", str(geruest), str(quelle)], check=True, env=umgebung)
        subprocess.run(["git", "branch", "zweig"], cwd=geruest, check=True, env=umgebung)
        subprocess.run(["git", "checkout", "-q", "-b", "zweig"], cwd=quelle, check=True, env=umgebung)
        (quelle / "bootstrap" / "erzeugen.py").write_text("import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text('neu')\n", encoding="utf-8")
        subprocess.run(["git", "commit", "-q", "-am", "neu"], cwd=quelle, check=True, env=umgebung)
        neu = subprocess.run(["git", "rev-parse", "HEAD"], cwd=quelle, capture_output=True, text=True, check=True).stdout.strip()
        subprocess.run(["git", "remote", "add", "origin", str(quelle)], cwd=geruest, check=True, env=umgebung)
        with self.als(None):
            daten = self.ok(sicherung.update(ref="zweig"))
        self.assertEqual(daten["neu"], neu)
        self.assertEqual((self.home / "erzeugt.txt").read_text(), "neu")

    def test_konflikte_mit_dem_laufbetrieb_stehen_in_der_antwort(self):
        """Prüfung zu 049, Befund 5: Bringt das Gerüst ein Team mit der Kennung eines Teams aus dem Laufbetrieb, gewinnt das Modell. Das Update nennt das jetzt."""
        self.erzeugen_anlegen("import sys\n")
        kern.json_schreiben(kern.overlay_teams_ordner() / "A1.json", {"id": "A1", "unit": "A", "po_agent": "a1-po-lauf", "teamcoach_agent": "a1-am-lauf", "quelle": "laufzeit"})
        with self.als(None):
            daten = self.ok(sicherung.update())
        self.assertEqual(daten["konflikte"], ["team_doppelt:A1"])
        self.assertIn("./firma pruefen", daten["hinweis"])
        self.assertEqual(self.letzter("sicherung.update")["daten"]["konflikte"], ["team_doppelt:A1"])


class UpdateOhneGit(FirmaTest):
    """S-680: aus `Update`, der Rumpf unverändert."""

    def test_nur_mensch(self):
        self.nein(sicherung.update(), "nur_mensch_im_eigenen_terminal")


class UpdateMitLeeremGitOrdner(FirmaTest):
    """S-680: aus `Update`, der Rumpf unverändert. `update` prüft hier nur, ob es den Ordner `geruest/.git` gibt, und ruft kein git: Ein leerer Ordner genügt."""

    def setUp(self):
        super().setUp()
        (self.home / "geruest" / ".git").mkdir(parents=True)

    def test_ref_als_option_und_kein_safe_state(self):
        with self.als(None):
            self.nein(sicherung.update(ref="--detach"), "ref_ungueltig")
            with mock.patch.object(sicherung, "_safe_state_herstellen", side_effect=kern.Verweigert("kein_safe_state")):
                self.nein(sicherung.update(), "kein_safe_state")


class Dashboard(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()

    def test_erzeugt_dateien_mit_werten_und_ohne_inhalte(self):
        geheimer_text = "INHALT-DES-ARBEITSERGEBNISSES"
        import falsches_claude
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=geheimer_text))
        self.ok(launcher.lauf("a1-autor-1", geheimer_text))
        self.story_berichtet()
        daten = self.ok(dashboard.erzeugen())
        self.assertEqual(sorted(daten["dateien"]), ["einheit-A.md", "einheit-Q.md", "unternehmen.md"])
        text = (kern.laufzeit() / "dashboards" / "unternehmen.md").read_text(encoding="utf-8")
        self.assertIn("a1-autor-1", text)
        self.assertIn("in_arbeit", text)
        self.assertIn("Lage: GRÜN", text)
        for datei in (kern.laufzeit() / "dashboards").iterdir():
            self.assertNotIn(geheimer_text, datei.read_text(encoding="utf-8"), datei.name)
            self.assertNotIn(str(self.home), datei.read_text(encoding="utf-8"), datei.name)
        self.assertIn("a1-autor-1", (kern.laufzeit() / "dashboards" / "einheit-A.md").read_text(encoding="utf-8"))
        self.assertIsNotNone(self.letzter("dashboard.erzeugen"))

    def test_ampel(self):
        self.assertEqual(dashboard._ampel(dashboard.stand()), "GRÜN")
        kern.stop_pfad().write_text("x", encoding="utf-8")
        self.assertIn("STOP", dashboard._ampel(dashboard.stand()))
        kern.stop_pfad().unlink()
        kern.nachweis("x")
        text = kern.nachweis_pfad().read_text(encoding="utf-8")
        kern.nachweis_pfad().write_text(text.replace('"art":"x"', '"art":"y"'), encoding="utf-8")
        self.assertIn("defekt", dashboard._ampel(dashboard.stand()))

    def test_kaputte_kettenzeile_laesst_die_lage_lesbar(self):
        with kern.nachweis_pfad().open("a", encoding="utf-8") as datei:
            datei.write("kein json\n")
        self.assertIn("defekt", dashboard._ampel(dashboard.stand()))

    def test_ampel_gelb_bei_budget(self):
        import falsches_claude
        self.budget(1)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=0.95, modelUsage={"claude-haiku-5-5": {"costUSD": 0.95}}))
        self.ok(launcher.lauf("a1-autor-1", "x"))
        self.assertIn("GELB", dashboard._ampel(dashboard.stand()))

    def test_ohne_modell_verweigert(self):
        kern.modell_pfad().unlink()
        self.nein(dashboard.erzeugen(), "kein_modell")

    def test_gibt_rahmen_status_wieder(self):
        self.assertEqual(dashboard.rahmen_status(), "vorschlag")
        rahmen.festlegen("mensch:gruender")
        self.assertEqual(dashboard.rahmen_status(), "festgelegt")


class KillSwitchWaehrendSicherung(FirmaTest):
    def test_fremder_stop_bleibt_stehen(self):
        marke = sicherung._safe_state_herstellen(0)
        kern.text_schreiben(kern.stop_pfad(), "jemand hat gedrückt\n")
        sicherung._stop_loesen(marke)
        self.assertTrue(kern.stop_aktiv())

    def test_eigene_marke_wird_entfernt(self):
        sicherung._stop_loesen(sicherung._safe_state_herstellen(0))
        self.assertFalse(kern.stop_aktiv())

    def test_stop_von_vorher_bleibt(self):
        kern.text_schreiben(kern.stop_pfad(), "von vorher\n")
        self.assertIsNone(sicherung._safe_state_herstellen(0))
        self.assertTrue(kern.stop_aktiv())


# --- U15a (Umzug WSL) -----------------------------------------------------

# Zusammengesetzt wie FREMDER_PFAD, damit die Quelle keinen Pfad eines konkreten Nutzers trägt.
U15A_ROH = ("/tmp/" + "probe/x", "/root/" + ".config/y", "/mnt/c/Users/" + "jemand/z", "/mnt/d/" + "daten/w")
U15A_MAC_MUSTER = ("/Users/" + "jemand/x", "/home/" + "jemand/x", "/private/tmp/" + "x", "/var/folders/" + "x", "C:\\Users\\" + "jemand")
# sicherung.py:43 am Stand 95d53a3e, Zeichen für Zeichen.
U15A_ABS_PFAD_TEXT = r"(?<![\w.-])(/Users/|/home/|/private/(tmp|var)/|/var/folders/|[A-Za-z]:\\Users\\)[^\s\"'`<>|]*"


class UmzugPfade(FirmaTest):
    """U15a (Umzug WSL): `bereinigen` nimmt unter linux/wsl zusätzlich /tmp/, /root/, /mnt/<Laufwerk>/ heraus; `scan` und macOS bleiben gleich."""

    def ohne_eigene_pfade(self):
        return mock.patch.object(sicherung, "_eigene_pfade", return_value=[])

    def test_u15a_tmp_root_und_mnt_werden_ersetzt(self):
        for art in ("linux", "wsl"):
            with self.subTest(art=art), mock.patch.object(kern, "betriebsart", return_value=art), self.ohne_eigene_pfade():
                self.assertIs(sicherung._abs_pfad(), sicherung.ABS_PFAD_LINUX)
                for roh in U15A_ROH:
                    self.assertEqual(sicherung.bereinigen(f"A {roh} B"), "A <pfad> B", roh)
                    self.assertEqual(sicherung.scan(roh.encode("utf-8")), [], roh)
                self.assertEqual(sicherung.bereinigen("file:///tmp/" + "a B"), "file://<pfad> B")
                self.assertEqual(sicherung.bereinigen('{"x": "/tmp/' + 'a"}'), '{"x": "<pfad>"}')
                for roh in U15A_MAC_MUSTER:
                    self.assertEqual(sicherung.bereinigen(roh), "<pfad>", roh)
                    self.assertEqual(sicherung.scan(roh.encode("utf-8")), ["absoluter_pfad"], roh)
                for roh in ("/tmpfoo", "/tmp-alt", "a/tmp/x", "https://example.com/tmp/x", "/mnt/wslg/x", "laufzeit/nachweis.jsonl"):
                    self.assertEqual(sicherung.bereinigen(roh), roh)

    def test_u15a_mac_unveraendert(self):
        with mock.patch.object(kern, "betriebsart", return_value="macos"), self.ohne_eigene_pfade():
            self.assertIs(sicherung._abs_pfad(), sicherung.ABS_PFAD)
            self.assertEqual(sicherung.ABS_PFAD.pattern, U15A_ABS_PFAD_TEXT)
            for roh in U15A_ROH:
                self.assertEqual(sicherung.bereinigen(f"A {roh} B"), f"A {roh} B", roh)
                self.assertEqual(sicherung.scan(roh.encode("utf-8")), [], roh)
        if sys.platform == "darwin":
            self.assertIs(sicherung._abs_pfad(), sicherung.ABS_PFAD)

    def test_u15a_betriebsart_unbekannt_streng(self):
        unbekannt = kern.Verweigert("betriebsart_unbekannt", plattform="win32")
        with mock.patch.object(kern, "betriebsart", side_effect=unbekannt), self.ohne_eigene_pfade():
            self.assertIs(sicherung._abs_pfad(), sicherung.ABS_PFAD_LINUX)
            self.assertEqual(sicherung.bereinigen("/root/x"), "<pfad>")
            self.assertEqual(sicherung.scan(b"/tmp/x"), [])
            self.assertEqual(sicherung.scan(("/Users/" + "jemand/x").encode("utf-8")), ["absoluter_pfad"])
        with mock.patch.object(kern, "betriebsart", side_effect=RuntimeError("x")), self.ohne_eigene_pfade():
            with self.assertRaises(RuntimeError):
                sicherung._abs_pfad()

    def test_u15a_home_root_unter_linux(self):
        with mock.patch.object(kern, "betriebsart", return_value="linux"), mock.patch.object(Path, "home", return_value=Path("/root")), \
                mock.patch.object(Path, "resolve", lambda p, strict=False: p):
            self.assertEqual(sicherung.bereinigen("A /root/x B"), "A ~/x B")
            self.assertEqual(sicherung.scan(b"/root/x"), ["absoluter_pfad"])
            self.assertEqual(sicherung.bereinigen("A /tmp/y B"), "A <pfad> B")


class UmzugWeiche(FirmaTest):
    """U15F (k1): `bereinigen` fragt die Weiche (`kern.betriebsart`) nur, wenn ABS_PFAD_LINUX im Text trifft; sonst ist das Ergebnis ohne Frage dasselbe.
    Mit Treffer fragt es bei jedem Aufruf neu (kein Cache), unbekannt bleibt fail-closed, andere Fehler gehen durch."""

    OHNE_TREFFER = ("ls", "Bash", "erlaubt", "gesperrt:cmd_x", '{"command": "ls"}', "/tmpfoo", "/tmp-alt", "a/tmp/x", "https://example.com/tmp/x",
                    "/mnt/wslg/x", "laufzeit/nachweis.jsonl", "")
    MIT_TREFFER = (*U15A_ROH, *U15A_MAC_MUSTER)

    def test_s1_weiche_nur_bei_treffer(self):
        """Am alten Stand rot: Dort rief `bereinigen` `_abs_pfad()` für jeden Text, auch für `ls`; der Fehler der Weiche ging durch bzw. sie wurde gefragt."""
        for fehler in (RuntimeError("kaputt"), kern.Verweigert("betriebsart_unbekannt")):
            with self.subTest(fehler=type(fehler).__name__), mock.patch.object(kern, "betriebsart", side_effect=fehler) as weiche, \
                    mock.patch.object(sicherung, "_eigene_pfade", return_value=[]):
                for text in self.OHNE_TREFFER:
                    self.assertEqual(sicherung.bereinigen(text), text, text)
                weiche.assert_not_called()
        for art in ("macos", "linux", "wsl"):
            with self.subTest(art=art), mock.patch.object(kern, "betriebsart", return_value=art) as weiche, \
                    mock.patch.object(sicherung, "_eigene_pfade", return_value=[]):
                muster = sicherung.ABS_PFAD if art == "macos" else sicherung.ABS_PFAD_LINUX
                for text in self.OHNE_TREFFER + tuple(f"A {roh} B" for roh in self.MIT_TREFFER):
                    self.assertEqual(sicherung.bereinigen(text), muster.sub("<pfad>", text), text)  # dasselbe Ergebnis wie mit Frage
                self.assertEqual(weiche.call_count, len(self.MIT_TREFFER))  # je Text mit Treffer genau einmal, kein Cache
        # Mit Treffer bleibt `_abs_pfad()` unverändert: unbekannte Betriebsart streng, jeder andere Fehler geht durch.
        with mock.patch.object(kern, "betriebsart", side_effect=kern.Verweigert("betriebsart_unbekannt")), \
                mock.patch.object(sicherung, "_eigene_pfade", return_value=[]):
            self.assertEqual(sicherung.bereinigen("A /tmp/" + "x B"), "A <pfad> B")
        with mock.patch.object(kern, "betriebsart", side_effect=RuntimeError("kaputt")), mock.patch.object(sicherung, "_eigene_pfade", return_value=[]):
            with self.assertRaises(RuntimeError):
                sicherung.bereinigen("A /tmp/" + "x B")

    def test_s1_gegenprobe_ohne_abfrage_fragt_die_weiche(self):
        """U15G: Gegenprobe zu `test_s1_weiche_nur_bei_treffer` im Baum, ohne den Code zu ändern. Trifft die Abfrage `ABS_PFAD_LINUX.search` immer (wie am
        Stand vor U15F, wo `_abs_pfad()` für jeden Text lief), wird die Weiche auch für `ls` gefragt und ihr Fehler geht durch: Die Zusicherungen von
        `test_s1_weiche_nur_bei_treffer` (gleicher Text, `assert_not_called`) wären dann rot."""
        echt = sicherung.ABS_PFAD_LINUX

        class ImmerTreffer:
            def search(self, text):
                return True

            def sub(self, *argumente):
                return echt.sub(*argumente)

        with mock.patch.object(sicherung, "ABS_PFAD_LINUX", ImmerTreffer()), mock.patch.object(sicherung, "_eigene_pfade", return_value=[]):
            with mock.patch.object(kern, "betriebsart", side_effect=RuntimeError("kaputt")) as weiche:
                with self.assertRaises(RuntimeError):
                    sicherung.bereinigen("ls")
                weiche.assert_called_once_with()
            with mock.patch.object(kern, "betriebsart", side_effect=kern.Verweigert("betriebsart_unbekannt")) as weiche:
                for text in self.OHNE_TREFFER:
                    sicherung.bereinigen(text)
                self.assertEqual(weiche.call_count, len(self.OHNE_TREFFER))
        # Mit der echten Abfrage (ausgeliefert) bleibt es dabei: kein Aufruf.
        with mock.patch.object(kern, "betriebsart", side_effect=RuntimeError("kaputt")) as weiche, mock.patch.object(sicherung, "_eigene_pfade", return_value=[]):
            self.assertEqual(sicherung.bereinigen("ls"), "ls")
            weiche.assert_not_called()


class UmzugScan(SicherungTest):
    """U15a (Umzug WSL): Der Scan der Sicherung bleibt unter linux wie unter macOS, `austausch_remote` fällt nach Betriebsart weg."""

    def test_u15a_sichern_unter_linux_scan_wie_heute(self):
        alt = self.home / "postfach" / "an-grundstruktur" / "altzeile.md"
        fremd = self.home / "postfach" / "an-grundstruktur" / "fremd.md"
        for art in ("linux", "macos"):
            with self.subTest(art=art), mock.patch.object(kern, "betriebsart", return_value=art):
                alt.write_text("Lauf in /tmp/" + "probe/x und /mnt/c/" + "daten", encoding="utf-8")
                daten = self.ok(sicherung.sichern())
                self.assertIn(daten["id"], self.archive())
                self.assertIn("postfach/an-grundstruktur/altzeile.md", self.archiv_namen(daten["id"]))
                alt.unlink()
                fremd.write_text(FREMDER_PFAD, encoding="utf-8")
                vorher = self.archive()
                antwort = self.nein(sicherung.sichern(), "scan_treffer")
                self.assertEqual(antwort["daten"]["treffer"][0]["arten"], ["absoluter_pfad"])
                self.assertEqual(self.archive(), vorher)
                fremd.unlink()

    def _remote_im_archiv(self, wert):
        kern.json_schreiben(kern.konfiguration_pfad(), {**kern.konfiguration(), "austausch_remote": wert})
        daten = self.ok(sicherung.sichern())
        with tarfile.open(self.home / "sicherung" / daten["id"]) as tar:
            konfig = json.loads(tar.extractfile("laufzeit/konfiguration.json").read().decode("utf-8"))
        return konfig.get("austausch_remote")

    def test_u15a_austausch_remote_nach_betriebsart(self):
        datei_url, url, pfad = "file:///tmp/" + "probe/r.git", "https://example.invalid/r.git", "/tmp/" + "probe/r.git"
        for art, wert, soll in (("macos", datei_url, datei_url), ("linux", datei_url, None), ("macos", url, url), ("linux", url, url),
                                ("macos", pfad, None), ("linux", pfad, None)):
            with self.subTest(art=art, wert=wert), mock.patch.object(kern, "betriebsart", return_value=art):
                self.assertEqual(self._remote_im_archiv(wert), soll)


# --- U15b (Umzug WSL) -----------------------------------------------------

class U15bUmzug(SicherungTest):
    """U15b: `./firma sicherung umzug` (`sicherung.umzug_sichern`) bringt `laufzeit/detail/` und `laufzeit/laeufe/` in einem eigenen Archiv mit Manifest auf den
    neuen Rechner; die normale Sicherung bleibt ohne beides; `takt_plist` bleibt aus dem Konfig-Teil. Das Einspielen prüft
    bootstrap/tests/test_sicherung_einspielen.py (U15bEinspielen)."""

    def daten_anlegen(self):
        lz = kern.laufzeit()
        (lz / "detail" / "aufrufe").mkdir(parents=True, exist_ok=True)
        (lz / "detail" / "2026-12-01.jsonl").write_bytes(b'{"run": "L-1", "phase": "pre"}\n{"run": "L-1", "phase": "post"}\n')
        (lz / "detail" / "aufrufe" / "toolu_1.json").write_bytes(b'{"run": "L-1"}')
        (lz / "detail" / "halb.jsonl.tmp").write_bytes(b"halb")
        (lz / "laeufe" / "L-1").mkdir(parents=True, exist_ok=True)
        (lz / "laeufe" / "L-1" / "auftrag.md").write_text(f"Auftrag, Arbeitsbaum {self.home}/werkstatt/S-1\n", encoding="utf-8")
        (lz / "laeufe" / "L-1" / "ergebnis.json").write_bytes(b'{"ok": true}')
        (lz / "laeufe" / "L-2").mkdir(parents=True, exist_ok=True)

    def umzug(self, **argumente):
        with self.als(None):
            return sicherung.umzug_sichern(**{"frist_s": 0.5, **argumente})

    def umzugsarchive(self):
        ablage = self.home / "sicherung" / sicherung.UMZUG_ABLAGE  # U15c: Ablage der Umzugsarchive (bis U15b: sicherung/)
        return sorted(p.name for p in ablage.glob("umzug-*.tar.gz")) if ablage.exists() else []

    def auf_der_platte(self):
        """{Name: Bytes} aller Dateien unter detail/ und laeufe/ ohne .tmp, dazu die Ordner, relativ zum Ordner der Firma."""
        dateien, ordner = {}, set()
        for teil in sicherung.UMZUG_TEILE:
            wurzel = kern.laufzeit() / teil
            ordner.add(f"laufzeit/{teil}")
            for pfad in wurzel.rglob("*"):
                name = pfad.relative_to(self.home).as_posix()
                if pfad.is_dir():
                    ordner.add(name)
                elif not pfad.name.endswith(".tmp"):
                    dateien[name] = pfad.read_bytes()
        return dateien, ordner

    def test_s1_umzugsarchiv_genau_detail_und_laeufe_mit_manifest(self):
        """k1. Am alten Stand rot: `sicherung.umzug_sichern` gibt es nicht."""
        self.daten_anlegen()
        daten = self.ok(self.umzug())
        self.assertEqual(self.umzugsarchive(), [daten["id"]])
        # U15c (geänderte Erwartung, Festlegung 2): Die normale Sicherung entsteht im selben Safe State mit, genau eine; bis U15b „keine normale Sicherung nebenbei“.
        self.assertEqual(self.archive(), [daten["sicherung"]["id"]])
        dateien, ordner = self.auf_der_platte()
        with tarfile.open(self.home / daten["archiv"]) as tar:
            mitglieder = {m.name: m for m in tar.getmembers()}
            self.assertEqual({m.uname for m in mitglieder.values()}, {""})
            self.assertEqual({m.uid for m in mitglieder.values()}, {0})
            roh = tar.extractfile("manifest.json").read()
            inhalt = {n: tar.extractfile(n).read() for n, m in mitglieder.items() if m.isfile() and n != "manifest.json"}
        self.assertEqual(set(mitglieder), {"manifest.json", *dateien, *ordner})
        self.assertEqual(inhalt, dateien)
        for pflicht in ("laufzeit/detail/2026-12-01.jsonl", "laufzeit/detail/aufrufe/toolu_1.json", "laufzeit/laeufe/L-1/auftrag.md", "laufzeit/laeufe/L-1/ergebnis.json"):
            self.assertIn(pflicht, inhalt)
        self.assertTrue(mitglieder["laufzeit/laeufe/L-2"].isdir())
        for verboten in ("laufzeit/detail/halb.jsonl.tmp", "laufzeit/nachweis.jsonl", "laufzeit/firma.sqlite", "laufzeit/rahmen.json", "laufzeit/konfiguration.json"):
            self.assertNotIn(verboten, mitglieder)
        manifest = json.loads(roh)
        self.assertEqual((manifest["format"], manifest["art"]), (sicherung.FORMAT, sicherung.UMZUG_ART))
        self.assertEqual(manifest["dateien"], {n: {"groesse": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in dateien.items()})
        self.assertEqual(set(manifest["ordner"]), ordner)
        self.assertEqual(manifest["hash_kopf"], daten["hash_kopf"])
        self.assertIsInstance(manifest["eintraege"], int)
        self.assertEqual(daten["sha256"], sicherung._sha256(self.home / daten["archiv"]))
        eintrag = self.letzter("sicherung.umzug_sichern")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"]), ("DECIDED", "mensch:gruender"))
        self.assertEqual(eintrag["daten"], {"archiv": daten["id"], "sha256": daten["sha256"], "manifest_sha256": hashlib.sha256(roh).hexdigest(),
                                            "dateien": len(dateien), "bytes": sum(len(b) for b in dateien.values()),
                                            "pfad_dateien": len(daten["pfad_dateien"]), "hash_kopf": daten["hash_kopf"]})
        self.assertFalse(kern.stop_aktiv())
        self.assertEqual([p.name for p in (self.home / "sicherung").iterdir() if p.name.startswith(".")], [], "keine Baureste")

    def test_s1_absolute_pfade_bleiben_und_werden_genannt(self):
        """Festlegung 4: Bytes unverändert (sonst passten `detail.tag` und die Absichten der Löschung nicht mehr), aber nicht still: Manifest, Antwort und Kette
        nennen die Datei bzw. die Anzahl. Am alten Stand rot: `umzug_sichern` fehlt."""
        self.daten_anlegen()
        daten = self.ok(self.umzug())
        self.assertIn("laufzeit/laeufe/L-1/auftrag.md", daten["pfad_dateien"])
        self.assertNotIn("laufzeit/laeufe/L-1/ergebnis.json", daten["pfad_dateien"])
        with tarfile.open(self.home / daten["archiv"]) as tar:
            manifest = json.loads(tar.extractfile("manifest.json").read())
            self.assertEqual(tar.extractfile("laufzeit/laeufe/L-1/auftrag.md").read(), (kern.laufzeit() / "laeufe" / "L-1" / "auftrag.md").read_bytes())
        self.assertEqual(manifest["pfad_dateien"], daten["pfad_dateien"])
        self.assertEqual(self.letzter("sicherung.umzug_sichern")["daten"]["pfad_dateien"], len(daten["pfad_dateien"]))
        self.assertNotIn(str(self.home), json.dumps(daten))
        self.assertNotIn(str(self.home), json.dumps(self.letzter("sicherung.umzug_sichern")))

    def test_s1_normale_sicherung_bleibt_ohne_detail_und_laeufe(self):
        """k5, Festlegung 1: Auch neben einem Umzugsarchiv trägt `sichern` weder `detail` noch `laeufe` noch das Umzugsarchiv. Am alten Stand rot: `umzug_sichern`
        fehlt."""
        self.daten_anlegen()
        self.ok(self.umzug())
        daten = self.ok(sicherung.sichern())
        namen = self.archiv_namen(daten["id"])
        self.assertEqual([n for n in namen if n.startswith(("laufzeit/detail", "laufzeit/laeufe", "sicherung"))], [])
        self.assertIn("laufzeit/nachweis.jsonl", namen)

    def test_s1_negativ_nur_der_gruender_im_eigenen_terminal(self):
        """Am alten Stand rot: `umzug_sichern` fehlt."""
        self.daten_anlegen()
        self.nein(sicherung.umzug_sichern(frist_s=0.5), "nur_mensch_im_eigenen_terminal")
        with self.als("stabs-agent"):
            self.nein(sicherung.umzug_sichern(frist_s=0.5), "nur_mensch_im_eigenen_terminal")
        self.nein(self.umzug(mensch="sparring"), "nur_gruender")
        self.assertEqual(self.umzugsarchive(), [])
        self.assertFalse(kern.stop_aktiv())

    def test_s1_negativ_kein_safe_state(self):
        """Wie `sichern`: nur im sicheren Zustand. Am alten Stand rot: `umzug_sichern` fehlt."""
        self.daten_anlegen()
        kern.sperre_nehmen("a1-autor-1", "S-1", "L-1")
        self.nein(self.umzug(frist_s=0.2), "kein_safe_state")
        self.assertEqual(self.umzugsarchive(), [])
        self.assertFalse(kern.stop_aktiv())
        kern.sperre_loesen("a1-autor-1", "S-1")
        self.ok(self.umzug())

    def test_s1_negativ_kette_defekt(self):
        """Am alten Stand rot: `umzug_sichern` fehlt."""
        self.daten_anlegen()
        kern.nachweis("x", {"a": 1})
        text = kern.nachweis_pfad().read_text(encoding="utf-8")
        kern.nachweis_pfad().write_text(text.replace('"a":1', '"a":2'), encoding="utf-8")
        self.nein(self.umzug(), "kette_defekt")
        self.assertEqual(self.umzugsarchive(), [])

    def test_s1_negativ_scan_secret_verknuepfung_und_andere_art(self):
        """Secret im Inhalt, im Dateinamen (Manifest), eine Verknüpfung und eine Datei anderer Art: kein Archiv, die Antwort nennt nur Stelle und Art. Am alten
        Stand rot: `umzug_sichern` fehlt."""
        self.daten_anlegen()
        lz = kern.laufzeit()
        faelle = [(lz / "detail" / "2026-12-02.jsonl", lambda p: p.write_text(SECRET_BEISPIEL, encoding="utf-8"), "secret", "laufzeit/detail/2026-12-02.jsonl"),
                  (lz / "detail" / "aufrufe" / f"{SECRET_BEISPIEL}.json", lambda p: p.write_text("{}", encoding="utf-8"), "secret", "manifest.json"),
                  (lz / "laeufe" / "L-3", lambda p: p.symlink_to(self.home / "geruest"), "symlink", "laufzeit/laeufe/L-3"),
                  (lz / "laeufe" / "L-1" / "rohr", lambda p: os.mkfifo(p), "keine_datei", "laufzeit/laeufe/L-1/rohr")]
        for pfad, anlegen, art, stelle in faelle:
            with self.subTest(art=art, stelle=stelle):
                anlegen(pfad)
                antwort = self.nein(self.umzug(), "scan_treffer")
                self.assertEqual(antwort["daten"]["treffer"], [{"datei": stelle, "arten": [art]}])
                self.assertNotIn(SECRET_BEISPIEL, json.dumps(antwort))
                self.assertEqual(self.umzugsarchive(), [])
                self.assertFalse(kern.stop_aktiv())
                pfad.unlink()
        self.ok(self.umzug())

    def test_s1_befehl_sicherung_umzug(self):
        """Der Befehl `./firma sicherung umzug --mensch gruender` führt zu `umzug_sichern` mit dem Menschen. Am alten Stand rot: der Parser kennt die Aktion nicht."""
        import contextlib
        import io
        import cli
        a = cli._parser().parse_args(["sicherung", "umzug", "--mensch", "gruender"])
        antwort = {"status": "DECIDED", "id": "umzug-x.tar.gz", "grund": "", "daten": {}}
        with mock.patch.object(sicherung, "umzug_sichern", return_value=antwort) as umzug, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(a.funktion(a), 0)
        umzug.assert_called_once_with(mensch="gruender")

    def test_s4_takt_plist_nicht_im_konfig_teil(self):
        """k4 (U11a-3): Ein Archiv vom Mac bringt kein `takt_plist` auf Linux mit; die übrigen Werte bleiben. Am alten Stand rot: der Wert stand im Archiv."""
        self.assertIn("takt_plist", sicherung.KONFIG_OHNE)
        kern.json_schreiben(kern.konfiguration_pfad(), {**kern.konfiguration(), "takt_plist": "de.coaseai.firma.takt.plist", "detail_frist_tage": 45})
        daten = self.ok(sicherung.sichern())
        with tarfile.open(self.home / "sicherung" / daten["id"]) as tar:
            konfig = json.loads(tar.extractfile("laufzeit/konfiguration.json").read().decode("utf-8"))
        self.assertNotIn("takt_plist", konfig)
        self.assertEqual(konfig["detail_frist_tage"], 45)
        self.assertEqual(kern.konfiguration()["takt_plist"], "de.coaseai.firma.takt.plist", "auf diesem Rechner bleibt der Wert")


# --- U15c (Umzug WSL): Nachbesserung U15b nach blinder Prüfung ---------------

def _erzeugen_laden():
    """bootstrap/erzeugen.py im Prozess (Muster `bootstrap/tests/test_erzeugen._erzeugen_laden`), für die Sandbox der Agenten."""
    import importlib.util
    from hilfe import PLATTFORMEN_ORDNER
    spec = importlib.util.spec_from_file_location("erzeugen_u15c", PLATTFORMEN_ORDNER.parent / "bootstrap" / "erzeugen.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class U15cUmzug(SicherungTest):
    """U15c: (k1) Das Umzugsarchiv liegt unter `sicherung/umzug/`, das Guard und Sandbox jedem Agenten verdecken wie `laufzeit/detail/` (S-616, T-79).
    (k2) Die normale Sicherung entsteht im selben Safe State wie das Umzugsarchiv; ändern sich `detail/` oder `laeufe/` dazwischen, entsteht keins von beiden.
    Das Gegenstück beim Einspielen prüft bootstrap/tests/test_sicherung_einspielen.py (U15cEinspielen)."""

    daten_anlegen = U15bUmzug.daten_anlegen
    umzug = U15bUmzug.umzug
    umzugsarchive = U15bUmzug.umzugsarchive

    def lesen_als(self, agent, werkzeug, **eingabe):
        import guard
        with self.als(agent):
            return guard.ausfuehren(json.dumps({"tool_name": werkzeug, "tool_input": eingabe, "cwd": str(self.home)}))

    def gesperrt(self, ergebnis, regel, text=""):
        code, _, fehler = ergebnis
        self.assertEqual(code, 2, f"nicht gesperrt: {text}")
        self.assertIn(regel, fehler, text)

    # k1 ---------------------------------------------------------------------

    def test_s1_umzugsarchiv_liegt_in_der_verdeckten_ablage(self):
        """Am alten Stand rot: Das Archiv lag direkt unter `sicherung/`."""
        self.daten_anlegen()
        daten = self.ok(self.umzug())
        self.assertEqual(daten["archiv"], f"sicherung/umzug/{daten['id']}")
        self.assertEqual(sicherung.UMZUG_ABLAGE, "umzug")
        self.assertTrue((self.home / "sicherung" / "umzug" / daten["id"]).is_file())
        self.assertEqual(sorted(p.name for p in (self.home / "sicherung").glob("umzug-*")), [], "nichts mehr direkt unter sicherung/")
        self.assertEqual([p.name for p in (self.home / "sicherung" / "umzug").iterdir() if p.name.startswith(".")], [], "keine Baureste in der Ablage")

    def test_s1_negativ_guard_verdeckt_das_umzugsarchiv(self):
        """Guard-Regel `umzug_verdeckt` für jeden Weg eines Agenten auf das Archiv, auch mit Leserecht auf das Detailprotokoll. Am alten Stand rot: Read auf
        `sicherung/umzug-<ts>.tar.gz` war erlaubt, die Regel gab es nicht."""
        import guard
        self.daten_anlegen()
        daten = self.ok(self.umzug())
        archiv = str(self.home / daten["archiv"])
        for agent in ("stabs-agent", "a1-autor-1"):
            with self.subTest(agent=agent):
                self.gesperrt(self.lesen_als(agent, "Read", file_path=archiv), "umzug_verdeckt", "Read")
                self.gesperrt(self.lesen_als(agent, "Read", file_path=daten["archiv"]), "umzug_verdeckt", "Read relativ")
                self.gesperrt(self.lesen_als(agent, "Glob", pattern="sicherung/*/*.tar.gz"), "verdeckt", "Glob")
                self.gesperrt(self.lesen_als(agent, "Grep", pattern="x", path="sicherung"), "verdeckt", "Grep")
        for befehl in (f"cat {daten['archiv']}", f"tar -xzf {daten['archiv']} -O", "ls sicherung/umzug", "grep -r x sicherung", "cat sicherung/*/*"):
            self.gesperrt(self.lesen_als("stabs-agent", "Bash", command=befehl), "verdeckt", befehl)  # a1-autor-1 hat kein Bash
        with mock.patch.object(guard.detail, "darf_lesen", return_value=True):
            self.gesperrt(self.lesen_als("stabs-agent", "Read", file_path=archiv), "umzug_verdeckt", "mit Leserecht auf detail")
            # Gegenprobe: Das Leserecht wirkt, das Detailprotokoll selbst ist dann lesbar; nur das Umzugsarchiv nicht.
            self.assertEqual(self.lesen_als("stabs-agent", "Read", file_path=str(kern.laufzeit() / "detail" / "2026-12-01.jsonl"))[0], 0)
        self.assertEqual(self.letzter("guard.sperre")["daten"]["regel"], "umzug_verdeckt")

    def test_s1616_guard_verdeckt_auch_die_normale_sicherung_und_den_alten_ort(self):
        """S-1616 verschärft die Gegenprobe aus U15c: Die normale Sicherung und eine Datei am Ort aus U15b (`sicherung/umzug-<ts>.tar.gz`) liest kein Agent."""
        self.daten_anlegen()
        daten = self.ok(self.umzug())
        alt = self.home / "sicherung" / "umzug-20261201T000000Z.tar.gz"
        alt.write_bytes(b"am alten Ort")
        for pfad in (self.home / daten["sicherung"]["archiv"], alt):
            with self.subTest(pfad=pfad.name):
                self.gesperrt(self.lesen_als("a1-autor-1", "Read", file_path=str(pfad)), "sicherung_verdeckt", "Read")
                self.gesperrt(self.lesen_als("stabs-agent", "Bash", command=f"cat sicherung/{pfad.name}"), "sicherung_verdeckt", "Bash")
        self.gesperrt(self.lesen_als("stabs-agent", "Bash", command="ls sicherung"), "sicherung_verdeckt", "ls")

    def test_s1_sandbox_sperrt_die_ablage(self):
        """Die Sandbox der Agenten (`denyRead` der Einstellungen) sperrt `./sicherung/umzug`, in dem das Archiv liegt, wie `./laufzeit/detail`. Am alten Stand
        rot: kein Eintrag, und das Archiv lag direkt unter `sicherung/`."""
        self.daten_anlegen()
        daten = self.ok(self.umzug())
        erzeugen = _erzeugen_laden()
        for art in ("macos", "linux", "wsl"):
            with self.subTest(betriebsart=art), mock.patch.object(kern, "betriebsart", return_value=art):
                lesen = erzeugen.sandbox()["filesystem"]["denyRead"]
                self.assertIn("./laufzeit/detail", lesen)
                self.assertIn("./sicherung/umzug", lesen)
                gesperrt = [p for p in lesen if p.startswith("./") and Path(daten["archiv"]).is_relative_to(p[2:])]
                self.assertEqual(gesperrt, ["./sicherung/umzug", "./sicherung"])
                self.assertFalse(Path(daten["sicherung"]["archiv"]).is_relative_to("sicherung/umzug"), "die normale Sicherung bleibt außerhalb der Umzugsablage")
                self.assertTrue(Path(daten["sicherung"]["archiv"]).is_relative_to("sicherung"), "S-1616: gesperrt ist sie über ./sicherung")

    def test_s1_negativ_ablage_als_verknuepfung(self):
        """Ist `sicherung/umzug` (oder `sicherung`) eine Verknüpfung, läge das Archiv woanders, an einer Stelle ohne Sperre: REFUSED vor dem Safe State,
        nichts geschrieben. Am alten Stand rot: Die Weigerung gab es nicht."""
        self.daten_anlegen()
        anderswo = Path(tempfile.mkdtemp(prefix="u15c-anderswo-"))
        self.addCleanup(shutil.rmtree, anderswo, ignore_errors=True)
        (self.home / "sicherung").mkdir(exist_ok=True)
        (self.home / "sicherung" / "umzug").symlink_to(anderswo)
        self.nein(self.umzug(), "umzug_ablage_verknuepfung")
        self.assertEqual(list(anderswo.iterdir()), [])
        self.assertEqual(self.archive(), [])
        self.assertFalse(kern.stop_aktiv())
        (self.home / "sicherung" / "umzug").unlink()
        self.ok(self.umzug())

    # k2 ---------------------------------------------------------------------

    def test_s2_normale_sicherung_im_selben_safe_state(self):
        """Festlegung 2: Umzugsarchiv und normale Sicherung entstehen in einem Safe State, STOP wird dazwischen nicht gelöst. Die Kette der Sicherung endet mit
        dem Nachweis des Umzugs, danach steht ihr eigener Eintrag. Am alten Stand rot: `umzug_sichern` machte keine normale Sicherung (`daten["sicherung"]`
        fehlte), dazwischen galt kein Safe State."""
        self.daten_anlegen()
        echt_bauen, echt_herstellen = sicherung._bauen, sicherung._safe_state_herstellen
        beim_bauen = []

        def bauen(arbeit):
            beim_bauen.append({"stop": kern.stop_aktiv(), "umzug": self.umzugsarchive(), "letzter": self.kette()[-1]["art"]})
            return echt_bauen(arbeit)

        with mock.patch.object(sicherung, "_bauen", side_effect=bauen), \
                mock.patch.object(sicherung, "_safe_state_herstellen", side_effect=echt_herstellen) as herstellen:
            daten = self.ok(self.umzug())
        self.assertEqual(herstellen.call_count, 1, "genau ein Safe State")
        self.assertEqual(beim_bauen, [{"stop": True, "umzug": [daten["id"]], "letzter": "sicherung.umzug_sichern"}])
        self.assertFalse(kern.stop_aktiv(), "STOP erst danach gelöst")
        normal = daten["sicherung"]
        self.assertEqual(self.archive(), [normal["id"]])
        self.assertEqual(normal["sha256"], sicherung._sha256(self.home / normal["archiv"]))
        with tarfile.open(self.home / normal["archiv"]) as tar:
            kette = [json.loads(z) for z in tar.extractfile("laufzeit/nachweis.jsonl").read().decode("utf-8").splitlines()]
            namen = tar.getnames()
        self.assertEqual((kette[-1]["art"], kette[-1]["daten"]["sha256"]), ("sicherung.umzug_sichern", daten["sha256"]))
        self.assertEqual([n for n in namen if n.startswith(("laufzeit/detail", "laufzeit/laeufe", "sicherung"))], [], "K3 unverändert")
        arten = [e["art"] for e in self.kette()]
        self.assertEqual(arten[-2:], ["sicherung.umzug_sichern", "sicherung.sichern"])
        self.assertEqual(self.letzter("sicherung.sichern")["daten"]["archiv"], normal["id"])
        self.assertEqual(sicherung.archiv_pruefen(self.home / normal["archiv"])["status"], "DECIDED")

    def test_s2_negativ_daten_aendern_sich_vor_der_sicherung(self):
        """Ändert sich `detail/` oder `laeufe/` zwischen Umzugsarchiv und Schnappschuss der Sicherung, hätte ein Tag eine Lücke: REFUSED
        `umzug_daten_geaendert` mit Anzahl, kein Archiv bleibt, STOP ist danach gelöst. Am alten Stand rot: `umzug_sichern` endete DECIDED."""
        echt_bauen = sicherung._bauen
        lz = kern.laufzeit()

        def satz_dazu():
            with open(lz / "detail" / "2026-12-01.jsonl", "ab") as datei:
                datei.write(b'{"run": "L-9"}\n')

        faelle = (("satz_am_tag", satz_dazu, 1),
                  ("neuer_lauf", lambda: (lz / "laeufe" / "L-9").mkdir(), 1),
                  ("neue_datei", lambda: (lz / "laeufe" / "L-1" / "neu.txt").write_bytes(b"x"), 1),
                  ("datei_weg", lambda: (lz / "detail" / "aufrufe" / "toolu_1.json").unlink(), 1))
        for name, aendern, anzahl in faelle:
            with self.subTest(fall=name):
                self.daten_anlegen()
                shutil.rmtree(lz / "laeufe" / "L-9", ignore_errors=True)
                (lz / "laeufe" / "L-1" / "neu.txt").unlink(missing_ok=True)

                def bauen(arbeit):
                    aendern()
                    return echt_bauen(arbeit)

                with mock.patch.object(sicherung, "_bauen", side_effect=bauen):
                    antwort = self.nein(self.umzug(), "umzug_daten_geaendert")
                self.assertEqual(antwort["daten"]["abweichend"], anzahl)
                self.assertEqual(self.umzugsarchive(), [])
                self.assertEqual(self.archive(), [])
                self.assertFalse(kern.stop_aktiv())
        self.daten_anlegen()
        shutil.rmtree(lz / "laeufe" / "L-9", ignore_errors=True)
        (lz / "laeufe" / "L-1" / "neu.txt").unlink(missing_ok=True)
        self.ok(self.umzug())

    def test_s2_negativ_scheitert_die_sicherung_bleibt_kein_umzugsarchiv(self):
        """Scheitert die normale Sicherung (hier ein Secret im Postfach), gibt es kein Paar: Auch das Umzugsarchiv wird entfernt. Am alten Stand rot:
        `umzug_sichern` endete DECIDED mit Archiv."""
        self.daten_anlegen()
        (self.home / "postfach" / "an-grundstruktur" / "brief.md").write_text(SECRET_BEISPIEL, encoding="utf-8")
        antwort = self.nein(self.umzug(), "scan_treffer")
        self.assertNotIn(SECRET_BEISPIEL, json.dumps(antwort))
        self.assertEqual(self.umzugsarchive(), [])
        self.assertEqual(self.archive(), [])
        self.assertFalse(kern.stop_aktiv())

    def test_s2_unveraendert_vergleicht_genau(self):
        """`_umzug_unveraendert` gegen den Stand des Archivs: gleich still, sonst die Anzahl der Abweichungen (Ordner und Dateien)."""
        self.daten_anlegen()
        ordner, dateien = sicherung._umzug_stand()
        soll = {n: {"groesse": 0, "sha256": s} for n, s in dateien.items()}
        sicherung._umzug_unveraendert(ordner, soll)
        with self.assertRaises(kern.Verweigert) as fang:
            sicherung._umzug_unveraendert([*ordner, "laufzeit/laeufe/L-8"], {**soll, "laufzeit/laeufe/L-8/x": {"groesse": 1, "sha256": "0"}})
        self.assertEqual((fang.exception.grund, fang.exception.daten), ("umzug_daten_geaendert", {"abweichend": 2}))
