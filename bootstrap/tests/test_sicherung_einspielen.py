"""spawn.py --aus-sicherung: Rundlauf und Verbote. Das Archiv baut die Testhilfe nach der Form aus der Bauanleitung."""
import collections
import hashlib
import importlib.util
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile

from bootstrap_hilfe import EMAIL, NAME, REPO, SPAWN, BootstrapTest, _git

NEUE_ADRESSE = "umzug@example.invalid"


class Einspielen(BootstrapTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.quelle = cls.bank.neues_ziel("erste")
        fertig = cls.bank.spawn(cls.quelle)
        assert fertig.returncode == 0, fertig.stderr
        rahmen = cls.quelle / "laufzeit" / "rahmen.json"
        daten = json.loads(rahmen.read_text(encoding="utf-8"))
        daten["status"] = "festgelegt"
        rahmen.write_text(json.dumps(daten), encoding="utf-8")
        (cls.quelle / "laufzeit" / "overlay" / "a1-neu-1.json").write_text(json.dumps({
            "id": "a1-neu-1", "team": "A1", "unit": "A", "chain_link": "K4", "status": "aktiv", "zweck": "schreibt Tests", "mandat_text": "Testmandat",
            "profil": {"rolle": "Tester"}, "werkzeuge": "umsetzung_text", "modell": "claude-sonnet-5-6",
        }), encoding="utf-8")
        (cls.quelle / "postfach" / "an-grundstruktur" / "frage.md").write_text("Frage\n", encoding="utf-8")
        # Z-44 P0-2 (S-891): Ein Brief ohne Kettenzeile macht `pruefen` rot; die Firma trägt die Zeile, die `brief_an_grundstruktur` schreibt.
        fertig = cls.bank.plattform_aufruf(cls.quelle, "import kern\nkern.nachweis('nachweis.brief_an_grundstruktur', {'id': 'BR-1', 'datei': 'frage.md'})\nprint('ok')\n")
        assert fertig.stdout.split() == ["ok"], fertig.stdout + fertig.stderr
        # Eintrag 049: ein Produkt, das nur in der Firma lebt (ohne origin), und ein Team aus dem Laufbetrieb, über die Wege für Menschen.
        fertig = cls.bank.plattform_aufruf(cls.quelle, (
            "import hr, integration\n"
            "print(integration.produkt_anlegen_mensch('gruender', 'webauftritt')['status'])\n"
            "print(hr.team_anlegen_mensch('gruender', 'M9','M', 'Webauftritt', 'Mandat', [{'rolle': 'Texte', 'faehigkeiten': ['texte_en'], 'committet': True}], None, ['webauftritt'])['status'])\n"
            "print(hr.agent_anlegen_mensch('gruender', 'm9-texte-1', 'M9','Texte', 'Texte schreiben', 'Mandat', ['texte_en'])['status'])\n"))
        assert fertig.stdout.split() == ["DECIDED"] * 3, fertig.stdout + fertig.stderr
        _git("-C", str(cls.quelle / "produkte" / "coaseAI"), "branch", "story/S-1", env=cls.bank.umgebung)
        _git("-C", str(cls.quelle / "produkte" / "coaseAI"), "tag", "probe-1", env=cls.bank.umgebung)
        cls.gut = cls.bank.archiv(cls.quelle)
        cls.commit = _git("-C", str(cls.quelle / "geruest"), "rev-parse", "HEAD", env=cls.bank.umgebung)
        cls.ziel = cls.bank.neues_ziel("zweite")
        cls.ergebnis = cls._einspielen(cls.ziel, cls.gut)

    @classmethod
    def _einspielen(cls, ziel, archiv, *weitere, email=NEUE_ADRESSE):
        return cls.bank.spawn(ziel, "--aus-sicherung", str(archiv), *weitere, "--git-email", email, geruest=False, produkt=False)

    def test_gelingt_ohne_agenten_zu_starten(self):
        self.assertEqual(self.ergebnis.returncode, 0, self.ergebnis.stdout + self.ergebnis.stderr)
        self.assertFalse(self.bank.claude_spur.exists())
        self.assertEqual(list((self.ziel / "laufzeit" / "laeufe").iterdir()), [])

    def test_stand_ist_wieder_da(self):
        self.assertEqual(json.loads((self.ziel / "laufzeit" / "rahmen.json").read_text(encoding="utf-8"))["status"], "festgelegt")
        self.assertEqual((self.ziel / "postfach" / "an-grundstruktur" / "frage.md").read_text(encoding="utf-8"), "Frage\n")
        self.assertTrue((self.ziel / ".claude" / "agents" / "a1-neu-1.md").exists(), "Overlay wird neu erzeugt")
        self.assertTrue((self.ziel / "produkte" / "coaseAI" / "README.md").exists())
        self.assertEqual(_git("-C", str(self.ziel / "geruest"), "rev-parse", "HEAD", env=self.bank.umgebung), self.commit)

    def test_alle_zweige_und_tags_kommen_zurueck(self):
        """Agenten arbeiten auf Zweigen. Ein Klon aus dem Bundle checkt nur HEAD aus, der Rest hinge am entfernten Remote."""
        repo = str(self.ziel / "produkte" / "coaseAI")
        self.assertEqual(_git("-C", repo, "branch", "--list", "story/S-1", "--format=%(refname:short)", env=self.bank.umgebung), "story/S-1")
        self.assertEqual(_git("-C", repo, "tag", "--list", "probe-1", env=self.bank.umgebung), "probe-1")
        self.assertEqual(_git("-C", repo, "remote", env=self.bank.umgebung), "")
        self.assertEqual(_git("-C", repo, "branch", "-r", env=self.bank.umgebung), "")

    def test_alles_neu_erzeugt_mit_pfaden_des_ziels(self):
        for datei in (".mcp.json", ".claude/settings.json", "laufzeit/mcp/stabs-agent.json"):
            text = (self.ziel / datei).read_text(encoding="utf-8")
            self.assertIn(str(self.ziel), text, datei)

    def test_kein_pfad_des_ersten_ordners_bleibt(self):
        muster = str(self.quelle).encode()
        for pfad in self.ziel.rglob("*"):
            if pfad.is_file() and ".git" not in pfad.parts:
                self.assertNotIn(muster, pfad.read_bytes(), str(pfad))
        for repo in (self.ziel / "geruest", self.ziel / "produkte" / "coaseAI"):
            self.assertNotIn(muster, (repo / ".git" / "config").read_bytes(), str(repo))
            self.assertNotIn(b"firma-einspielen", (repo / ".git" / "config").read_bytes(), str(repo))

    def test_identitaet_kommt_aus_den_argumenten_nicht_aus_dem_archiv(self):
        werte = json.loads((self.ziel / "laufzeit" / "konfiguration.json").read_text(encoding="utf-8"))
        self.assertEqual(werte["git_email"], NEUE_ADRESSE)
        for repo in (self.ziel / "geruest", self.ziel / "produkte" / "coaseAI"):
            self.assertEqual(_git("-C", str(repo), "config", "--local", "user.email", env=self.bank.umgebung), NEUE_ADRESSE)
        self.assertNotIn(EMAIL.encode(), (self.ziel / "laufzeit" / "konfiguration.json").read_bytes())

    def test_team_und_produkt_der_firma_kommen_zurueck(self):
        """Eintrag 049: Register, Team und ein Produkt ohne origin überstehen Sicherung und Einspielen; die Firma prüft danach grün."""
        overlay = self.ziel / "laufzeit" / "overlay"
        self.assertEqual(json.loads((overlay / "teams" / "M9.json").read_text(encoding="utf-8"))["po_agent"], "m9-po")
        self.assertEqual(json.loads((overlay / "produkte" / "webauftritt.json").read_text(encoding="utf-8"))["ort"], "firma")
        repo = str(self.ziel / "produkte" / "webauftritt")
        self.assertEqual(_git("-C", repo, "symbolic-ref", "--short", "HEAD", env=self.bank.umgebung), "main")
        self.assertEqual(_git("-C", repo, "config", "--local", "user.email", env=self.bank.umgebung), NEUE_ADRESSE)
        self.assertEqual(_git("-C", repo, "remote", env=self.bank.umgebung), "")
        for kennung in ("m9-po", "m9-teamcoach", "m9-texte-1"):
            self.assertTrue((self.ziel / ".claude" / "agents" / f"{kennung}.md").exists(), kennung)
            self.assertTrue((self.ziel / "laufzeit" / "mcp" / f"{kennung}.json").exists(), kennung)
        fertig = self.bank.erzeuger(self.ziel, "--pruefen")
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        # Die Firma trägt die Attrappe der CLI (bootstrap_hilfe), geprüft wird mit der echten gegen diese Firma.
        fertig = subprocess.run([sys.executable, str(REPO / "plattformen" / "cli.py"), "pruefen"], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                env={**self.bank.umgebung, "COASE_HOME": str(self.ziel)}, timeout=180)
        self.assertEqual(fertig.returncode, 0, fertig.stdout[-2000:] + fertig.stderr[-2000:])
        self.assertIn("nur in der Firma: webauftritt", fertig.stdout)

    def test_kette_laeuft_weiter_und_ist_heil(self):
        vorher = len((self.quelle / "laufzeit" / "nachweis.jsonl").read_text(encoding="utf-8").splitlines())
        kette = json.loads(self.bank.erzeuger(self.ziel, "--kette").stdout)
        self.assertTrue(kette["ok"], kette)
        self.assertGreater(kette["eintraege"], vorher)
        arten = [json.loads(z)["daten"].get("anlass") for z in (self.ziel / "laufzeit" / "nachweis.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertIn("sicherung", arten)

    def test_remote_kann_angegeben_werden(self):
        ziel = self.bank.neues_ziel()
        fertig = self.bank.spawn(ziel, "--aus-sicherung", str(self.gut), "--geruest", "https://example.invalid/org.git", geruest=False, produkt=False)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertEqual(_git("-C", str(ziel / "geruest"), "remote", "get-url", "origin", env=self.bank.umgebung), "https://example.invalid/org.git")

    def test_ohne_bundle_aus_der_quelle(self):
        archiv = self.bank.archiv(self.quelle, vor_summen=lambda s: (s / "geruest.bundle").unlink())
        ziel = self.bank.neues_ziel()
        fertig = self.bank.spawn(ziel, "--aus-sicherung", str(archiv), "--geruest", str(self.bank.geruest), geruest=False, produkt=False)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertEqual(_git("-C", str(ziel / "geruest"), "rev-parse", "HEAD", env=self.bank.umgebung), self.commit)

    # --- Verbote: Jedes lässt keine lauffähige Firma zurück ---------------

    def _verweigert_ohne_firma(self, archiv, grund, *weitere):
        ziel = self.bank.neues_ziel()
        fertig = self._einspielen(ziel, archiv, *weitere)
        self.verweigert(fertig, grund)
        for rest in ("firma", ".mcp.json", ".claude"):
            self.assertFalse((ziel / rest).exists(), rest)

    def test_ohne_geruest_und_ohne_quelle(self):
        self._verweigert_ohne_firma(self.bank.archiv(self.quelle, vor_summen=lambda s: (s / "geruest.bundle").unlink()), "kein_geruest_angabe_geruest")

    def test_voller_zielordner(self):
        ziel = self.bank.neues_ziel()
        ziel.mkdir()
        (ziel / "x").write_text("x")
        self.verweigert(self._einspielen(ziel, self.gut), "ziel_nicht_leer")

    def test_archiv_fehlt(self):
        self._verweigert_ohne_firma(self.bank.wurzel / "gibt-es-nicht.tar.gz", "archiv_fehlt")

    def test_archiv_kaputt(self):
        kaputt = self.bank.wurzel / "kaputt.tar.gz"
        kaputt.write_bytes(b"kein archiv")
        self._verweigert_ohne_firma(kaputt, "archiv_unlesbar")

    def test_gefaelschte_datei_faellt_an_der_pruefsumme_auf(self):
        def faelschen(stufe, manifest):
            kette = stufe / "laufzeit" / "nachweis.jsonl"
            kette.write_text(kette.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        self._verweigert_ohne_firma(self.bank.archiv(self.quelle, nach_summen=faelschen), "pruefsumme_falsch")

    def test_datei_ausserhalb_der_liste(self):
        def einlegen(stufe, manifest):
            (stufe / "laufzeit" / "untergeschoben.txt").write_text("x")
        self._verweigert_ohne_firma(self.bank.archiv(self.quelle, nach_summen=einlegen), "pruefsummen_passen_nicht")

    def test_gebrochene_kette_auch_mit_passender_pruefsumme(self):
        def brechen(stufe):
            kette = stufe / "laufzeit" / "nachweis.jsonl"
            kette.write_text(kette.read_text(encoding="utf-8").replace("bootstrap.erzeugen", "bootstrap.gefaelscht"), encoding="utf-8")
        self._verweigert_ohne_firma(self.bank.archiv(self.quelle, vor_summen=brechen), "kette_gebrochen")

    def test_kopf_weicht_vom_manifest_ab(self):
        def kopf(stufe, manifest):
            manifest["hash_kopf"] = "0" * 64
        self._verweigert_ohne_firma(self.bank.archiv(self.quelle, nach_summen=kopf), "kopf_abweichend")

    def test_manifest_unvollstaendig(self):
        def kuerzen(stufe, manifest):
            del manifest["hash_kopf"]
        self._verweigert_ohne_firma(self.bank.archiv(self.quelle, nach_summen=kuerzen), "manifest_unvollstaendig")

    def test_einige_eintraege_weniger_als_im_manifest(self):
        def zahl(stufe, manifest):
            manifest["eintraege"] += 1
        self._verweigert_ohne_firma(self.bank.archiv(self.quelle, nach_summen=zahl), "kopf_abweichend")

    def test_leeres_produkt_kommt_als_leeres_repo_zurueck(self):
        def leer(stufe, manifest):
            manifest["leere_repos"] = ["neuling"]
        ziel = self.bank.neues_ziel()
        fertig = self._einspielen(ziel, self.bank.archiv(self.quelle, nach_summen=leer))
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertEqual(_git("-C", str(ziel / "produkte" / "neuling"), "config", "--local", "user.email", env=self.bank.umgebung), NEUE_ADRESSE)

    def test_leeres_produkt_darf_nicht_ausbrechen(self):
        def leer(stufe, manifest):
            manifest["leere_repos"] = ["../raus"]
        self._verweigert_ohne_firma(self.bank.archiv(self.quelle, nach_summen=leer), "produkt_ungueltig")

    def test_commit_fehlt_im_bundle(self):
        def commit(stufe, manifest):
            manifest["commit"] = "0" * 40
        self._verweigert_ohne_firma(self.bank.archiv(self.quelle, nach_summen=commit), "commit_fehlt")

    def test_archiv_ohne_manifest(self):
        archiv = self.bank.wurzel / "ohne-manifest.tar.gz"
        with tarfile.open(archiv, "w:gz") as tar:
            tar.add(self.quelle / "postfach", arcname="postfach")
        self._verweigert_ohne_firma(archiv, "manifest_fehlt")

    def _boeses_mitglied(self, name):
        return self.bank.archiv(self.quelle, extra={name: b"boese"})

    def test_archiv_darf_keinen_hook_mitbringen(self):
        self._verweigert_ohne_firma(self._boeses_mitglied(".claude/settings.json"), "archiv_unerwartet")

    def test_archiv_darf_keinen_befehl_mitbringen(self):
        self._verweigert_ohne_firma(self._boeses_mitglied("firma"), "archiv_unerwartet")

    def test_archiv_darf_nicht_ausbrechen(self):
        self._verweigert_ohne_firma(self._boeses_mitglied("laufzeit/../../ausbruch.txt"), "archiv_pfad_ungueltig")

    def test_archiv_darf_keinen_absoluten_pfad(self):
        self._verweigert_ohne_firma(self._boeses_mitglied("/tmp/ausbruch.txt"), "archiv_pfad_ungueltig")

    def test_archiv_ohne_secrets(self):
        self._verweigert_ohne_firma(self._boeses_mitglied("laufzeit/.env"), "archiv_secret")
        self._verweigert_ohne_firma(self._boeses_mitglied("laufzeit/schluessel.pem"), "archiv_secret")

    def test_archiv_ohne_verknuepfungen(self):
        stufe = self.bank.wurzel / "link-stufe"
        stufe.mkdir()
        (stufe / "laufzeit").mkdir()
        (stufe / "laufzeit" / "link").symlink_to("/etc/passwd")
        archiv = self.bank.wurzel / "link.tar.gz"
        with tarfile.open(archiv, "w:gz") as tar:
            tar.add(stufe / "laufzeit", arcname="laufzeit")
        self.addCleanup(shutil.rmtree, stufe)
        self._verweigert_ohne_firma(archiv, "archiv_pfad_ungueltig")


class EchteSicherung(BootstrapTest):
    """Rundlauf mit dem echten plattformen/sicherung.py statt des Archivs der Testhilfe. S-682: Die erste Firma entsteht einmal je Klasse (`spawn`), jeder
    Test bekommt sie frisch aus der Vorlage; das Einspielen (`--aus-sicherung`) bleibt je Test, es ist der Prüfgegenstand."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vorlage = cls.firma_vorlage("echt-erste")

    def _sichern(self, firma):
        code = "import json, sicherung\nprint(json.dumps(sicherung.sichern()))\n"
        fertig = self.bank.plattform_aufruf(firma, code)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        antwort = json.loads(fertig.stdout.splitlines()[-1])
        self.assertEqual(antwort["status"], "DECIDED", antwort)
        return firma / antwort["daten"]["archiv"]

    def test_rundlauf_und_keine_pfade(self):
        erste = self.vorlage.frisch()
        (erste / "postfach" / "an-grundstruktur" / "frage.md").write_text("Frage\n", encoding="utf-8")
        archiv = self._sichern(erste)
        zweite = self.bank.neues_ziel("echt-zweite")
        fertig = self.bank.spawn(zweite, "--aus-sicherung", str(archiv), geruest=False, produkt=False)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        self.assertFalse(self.bank.claude_spur.exists())
        self.assertEqual((zweite / "postfach" / "an-grundstruktur" / "frage.md").read_text(encoding="utf-8"), "Frage\n")
        self.assertEqual(json.loads((zweite / "laufzeit" / "konfiguration.json").read_text(encoding="utf-8"))["git_email"], EMAIL)
        self.assertTrue((zweite / "laufzeit" / "mcp" / "stabs-agent.json").exists())
        muster = str(erste).encode()
        for pfad in zweite.rglob("*"):
            if pfad.is_file() and ".git" not in pfad.parts:
                self.assertNotIn(muster, pfad.read_bytes(), str(pfad))
        self.assertTrue(json.loads(self.bank.erzeuger(zweite, "--kette").stdout)["ok"])

    def test_verfaelschtes_echtes_archiv_wird_verweigert(self):
        erste = self.vorlage.frisch()
        archiv = self._sichern(erste)
        gefaelscht = self.bank.wurzel / "gefaelscht.tar.gz"
        gefunden = False
        with tarfile.open(archiv, "r:gz") as quelle, tarfile.open(gefaelscht, "w:gz") as ziel:
            for mitglied in quelle.getmembers():
                inhalt = quelle.extractfile(mitglied).read()
                if mitglied.name == "laufzeit/nachweis.jsonl":
                    inhalt += b"\n"
                    mitglied.size = len(inhalt)  # addfile kopiert nur so viele Bytes
                    gefunden = True
                ziel.addfile(mitglied, io.BytesIO(inhalt))
        self.assertTrue(gefunden, "Die Kette muss im echten Archiv liegen")
        zweite = self.bank.neues_ziel("echt-zweite")
        self.verweigert(self.bank.spawn(zweite, "--aus-sicherung", str(gefaelscht), geruest=False, produkt=False), "pruefsumme_falsch")
        self.assertFalse((zweite / "firma").exists())


class GeruestRefNachDemEinspielen(BootstrapTest):
    """Eintrag 054, Teil C: Das Bundle des Produkts `organisation` trägt `refs/geruest/kopf` (`--all`), `spawn._aus_bundle` holt aber nur Zweige und Tags. Nach
    dem Einspielen fehlt der Ref also; ein erneuter Abgleich holt ihn, ohne `schon_geholt`, obwohl der Nachweis für denselben Commit in der Kette steht."""

    def holen(self, firma):
        code = "import json, integration\nprint(json.dumps(integration.geruest_holen_mensch('gruender', 'organisation')))\n"
        fertig = self.bank.plattform_aufruf(firma, code)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        return json.loads(fertig.stdout.splitlines()[-1])

    def ref(self, firma):
        return subprocess.run(["git", "-C", str(firma / "produkte" / "organisation"), "rev-parse", "--verify", "-q", "refs/geruest/kopf"],
                              capture_output=True, text=True, env=self.bank.umgebung).stdout.strip()

    def test_ref_fehlt_und_abgleich_holt_ihn_neu(self):
        quelle = self.bank.neues_ziel("abgleich-erste")
        fertig = self.bank.spawn(quelle)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        fertig = self.bank.plattform_aufruf(quelle, "import integration\nprint(integration.produkt_anlegen_mensch('gruender', 'organisation', aus_geruest=True)['status'])\n")
        self.assertEqual(fertig.stdout.split(), ["DECIDED"], fertig.stdout + fertig.stderr)
        _git("-C", str(quelle / "geruest"), "-c", "user.name=Quelle", "-c", "user.email=quelle@example.invalid", "commit", "--quiet", "--allow-empty", "-m", "Update",
             env=self.bank.umgebung)
        kopf = _git("-C", str(quelle / "geruest"), "rev-parse", "HEAD", env=self.bank.umgebung)
        antwort = self.holen(quelle)
        self.assertEqual((antwort["status"], antwort["daten"]["commit"]), ("DECIDED", kopf))
        self.assertEqual(self.ref(quelle), kopf)
        self.assertEqual(self.holen(quelle)["grund"], "schon_geholt")
        ziel = self.bank.neues_ziel("abgleich-zweite")
        fertig = self.bank.spawn(ziel, "--aus-sicherung", str(self.bank.archiv(quelle)), geruest=False, produkt=False)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        self.assertEqual(_git("-C", str(ziel / "geruest"), "rev-parse", "HEAD", env=self.bank.umgebung), kopf)
        self.assertEqual(self.ref(ziel), "", "der Ref kommt beim Einspielen nicht mit")
        antwort = self.holen(ziel)
        self.assertEqual((antwort["status"], antwort["daten"]["commit"]), ("DECIDED", kopf), antwort)
        self.assertEqual(self.ref(ziel), kopf)


ALTE_ZEILE = (
    "with kern.transaktion() as db:\n"
    "    letzter = kern._letzter_eintrag()\n"
    "    zeile = {'seq': letzter['seq'] + 1, 'ts': kern.jetzt_iso(), 'agent': 'takt', 'run': '', 'instanz': '', 'art': 'takt.einmal', 'ergebnis': 'DECIDED',\n"
    "             'daten': {'gestartet': 0}, 'vorher': letzter['hash']}\n"
    "    zeile['hash'] = kern._hash_von(zeile)\n"
    "    kern._eintrag_schreiben(db, zeile)\n"
    "print(zeile['seq'])\n")


class FassungEinsNachGrenze(BootstrapTest):
    """Nachprüfung 0.14.0, R2-1, Weg `spawn --aus-sicherung`: Eine Zeile der Fassung 1 ab der Grenze (Prozess mit altem Code) kommt mit dem Archiv zurück.
    `spawn` endet mit `cli.py pruefen`; die Werkbank hat dort die Attrappe, deshalb ruft der Test wie `Einspielen` dieselbe Prüfung mit der echten CLI.
    Ohne Quittung ist sie rot, die Quittung geht auch in der eingespielten Firma, und eine Quittung im Archiv gilt nach dem Einspielen weiter."""

    def pruefen(self, firma):
        return subprocess.run([sys.executable, str(REPO / "plattformen" / "cli.py"), "pruefen"], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              env={**self.bank.umgebung, "COASE_HOME": str(firma)}, timeout=180)

    def einspielen(self, archiv):
        ziel = self.bank.neues_ziel("eingespielt")
        fertig = self.bank.spawn(ziel, "--aus-sicherung", str(archiv), "--git-email", NEUE_ADRESSE, geruest=False, produkt=False)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        return ziel

    def test_rot_ohne_quittung_gruen_mit_quittung(self):
        quelle = self.bank.neues_ziel("quelle")
        fertig = self.bank.spawn(quelle)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertEqual(self.pruefen(quelle).returncode, 0)
        fertig = self.bank.plattform_aufruf(quelle, ALTE_ZEILE)
        seq = int(fertig.stdout.split()[-1])
        zweite = self.einspielen(self.bank.archiv(quelle))
        rot = self.pruefen(zweite)
        self.assertEqual(rot.returncode, 1, rot.stdout[-2000:] + rot.stderr[-2000:])
        self.assertIn(f"1 unbekannt: {seq} takt.einmal", rot.stdout)
        liste = self.bank.wurzel / "quittung.csv"
        liste.write_text(f"seq,klasse\n{seq},fassung1_nach_grenze\n", encoding="utf-8")
        fertig = self.bank.plattform_aufruf(zweite, f"import nachweis\nprint(nachweis.korrektur_mensch('gruender', {str(liste)!r}, 'alter Takt-Dienst lief beim Update noch')['status'])\n")
        self.assertEqual(fertig.stdout.split(), ["DECIDED"], fertig.stdout + fertig.stderr)
        gruen = self.pruefen(zweite)
        self.assertEqual(gruen.returncode, 0, gruen.stdout[-2000:] + gruen.stderr[-2000:])
        self.assertIn(f"1 der Fassung 1 quittiert ({seq})", gruen.stdout)
        dritte = self.einspielen(self.bank.archiv(zweite))
        wieder = self.pruefen(dritte)
        self.assertEqual(wieder.returncode, 0, wieder.stdout[-2000:] + wieder.stderr[-2000:])
        self.assertIn(f"1 der Fassung 1 quittiert ({seq})", wieder.stdout)


def _sha256(pfad):
    return hashlib.sha256(pfad.read_bytes()).hexdigest()


def abbild(ordner):
    """U15a: {relativer Pfad: sha256 des Inhalts bzw. "->" + Ziel der Verknüpfung} über alles unter `ordner`, auch unter .git, ohne Verknüpfungen zu folgen."""
    ergebnis = {}
    for wurzel, ordner_namen, dateien in os.walk(ordner, followlinks=False):
        for name in ordner_namen + dateien:
            pfad = os.path.join(wurzel, name)
            relativ = os.path.relpath(pfad, ordner)
            if os.path.islink(pfad):
                ergebnis[relativ] = "->" + os.readlink(pfad)
            elif name in dateien:
                with open(pfad, "rb") as datei:
                    ergebnis[relativ] = hashlib.sha256(datei.read()).hexdigest()
    return ergebnis


def _zeilen(daten):
    """Zählregel der Kette wie `kern.kette_pruefen`: nur an \\n trennen, nie `splitlines`."""
    return [z for z in daten.split(b"\n") if z]


class Umzug(BootstrapTest):
    """U15a (Umzug WSL): Kette und Tabellen kommen gleich an, eine Probe schreibt nie in eine bestehende Firma, auch nicht ohne Zielangabe."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vorlage = cls.firma_vorlage("umzug-erste")

    def _sichern(self, firma):
        """Wie `EchteSicherung._sichern`, liefert dazu die Antwort."""
        code = "import json, sicherung\nprint(json.dumps(sicherung.sichern()))\n"
        fertig = self.bank.plattform_aufruf(firma, code)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        antwort = json.loads(fertig.stdout.splitlines()[-1])
        self.assertEqual(antwort["status"], "DECIDED", antwort)
        return firma / antwort["daten"]["archiv"], antwort["daten"]

    @staticmethod
    def _tabellen(pfad):
        db = sqlite3.connect(pfad)
        try:
            namen = sorted(z[0] for z in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"))
            return {t: collections.Counter(tuple(z) for z in db.execute(f'SELECT * FROM "{t}"')) for t in namen}
        finally:
            db.close()

    def test_u15a_kettenhash_und_zeilen_gleich(self):
        erste = self.vorlage.frisch()
        (erste / "postfach" / "an-grundstruktur" / "frage.md").write_text("Frage\n", encoding="utf-8")
        archiv, antwort = self._sichern(erste)
        with tempfile.TemporaryDirectory() as ablage:
            with tarfile.open(archiv) as tar:
                tar.extractall(ablage, filter="data")
            with open(os.path.join(ablage, "manifest.json"), encoding="utf-8") as datei:
                manifest = json.load(datei)
            with open(os.path.join(ablage, "laufzeit", "nachweis.jsonl"), "rb") as datei:
                kette_archiv = datei.read()
            tabellen_archiv = self._tabellen(os.path.join(ablage, "laufzeit", "firma.sqlite"))
            seq_archiv = self._kopf_seq(os.path.join(ablage, "laufzeit", "firma.sqlite"))
        zeilen = _zeilen(kette_archiv)
        # (a) Kette vorher
        self.assertTrue((erste / "laufzeit" / "nachweis.jsonl").read_bytes().startswith(kette_archiv))
        self.assertEqual(len(zeilen), manifest["eintraege"])
        self.assertEqual(json.loads(zeilen[-1])["hash"], manifest["hash_kopf"])
        self.assertEqual(manifest["hash_kopf"], antwort["hash_kopf"])
        # (b) Kette nachher
        zweite = self.bank.neues_ziel("umzug-zweite")
        fertig = self.bank.spawn(zweite, "--aus-sicherung", str(archiv), geruest=False, produkt=False)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        kette_ziel = (zweite / "laufzeit" / "nachweis.jsonl").read_bytes()
        self.assertTrue(kette_ziel.startswith(kette_archiv))
        self.assertGreater(len(_zeilen(kette_ziel)), len(zeilen))
        self.assertTrue(json.loads(self.bank.erzeuger(zweite, "--kette").stdout)["ok"])
        # (c) Tabellen
        tabellen_ziel = self._tabellen(zweite / "laufzeit" / "firma.sqlite")
        self.assertEqual(set(tabellen_ziel), set(tabellen_archiv))
        for tabelle in sorted(tabellen_archiv):
            if tabelle != "nachweis_kopf":
                with self.subTest(tabelle=tabelle):
                    self.assertEqual(tabellen_ziel[tabelle], tabellen_archiv[tabelle])
        self.assertEqual(len(tabellen_archiv["nachweis_kopf"]), 1)
        self.assertEqual(seq_archiv, manifest["eintraege"])
        self.assertGreater(self._kopf_seq(zweite / "laufzeit" / "firma.sqlite"), seq_archiv)

    @staticmethod
    def _kopf_seq(pfad):
        db = sqlite3.connect(pfad)
        try:
            return db.execute("SELECT seq FROM nachweis_kopf WHERE id = 1").fetchone()[0]
        finally:
            db.close()

    def test_u15a_probe_schreibt_nicht_ins_echte_ziel(self):
        erste = self.vorlage.frisch()
        archiv, _ = self._sichern(erste)
        vorher, sha, global_git = abbild(erste), _sha256(archiv), self.bank.global_git.read_bytes()
        # (a) Probe in die bestehende Firma
        self.verweigert(self.bank.spawn(erste, "--aus-sicherung", str(archiv), geruest=False, produkt=False), "ziel_nicht_leer")
        self.assertEqual(abbild(erste), vorher)
        self.assertEqual(_sha256(archiv), sha)
        self.assertEqual(self.bank.global_git.read_bytes(), global_git)
        # (b) Probe in einen eigenen Ordner
        fertig = self.bank.spawn(self.bank.neues_ziel("umzug-probe"), "--aus-sicherung", str(archiv), geruest=False, produkt=False)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        self.assertEqual(abbild(erste), vorher)
        self.assertEqual(_sha256(archiv), sha)
        self.assertEqual(self.bank.global_git.read_bytes(), global_git)

    def test_u15a_probe_ohne_ziel_trifft_die_echte_firma_nicht(self):
        erste = self.vorlage.frisch()
        archiv, _ = self._sichern(erste)
        heim = self.bank.wurzel / "umzug-heim"
        echte = heim / "Projekte" / "CoaseAI" / "firma"
        shutil.copytree(erste, echte, symlinks=True)
        vorher, sha, global_git = abbild(heim), _sha256(archiv), self.bank.global_git.read_bytes()
        fertig = subprocess.run([sys.executable, str(SPAWN), "--ohne-venv", "--git-name", NAME, "--git-email", EMAIL, "--aus-sicherung", str(archiv)],
                                capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**self.bank.umgebung, "HOME": str(heim)}, timeout=180)
        self.verweigert(fertig, "ziel_nicht_leer")
        self.assertIn("Dort liegt schon etwas", fertig.stderr)  # die Weigerung kommt von _ziel_pruefen am Standardziel
        self.assertEqual(abbild(heim), vorher)
        self.assertEqual(_sha256(archiv), sha)
        self.assertEqual(self.bank.global_git.read_bytes(), global_git)


class UmzugGegenprobe(BootstrapTest):
    """U15G (Gegenproben zu U15F k3 und k4): Die Prüfungen von `Umzug` (U15a k7 bis k9) werden rot, wenn die zugesicherte Eigenschaft fehlt. Der Code ist
    unverändert; die Gegenprobe verletzt die Eigenschaft im Test selbst und zeigt, dass dieselben Hilfen (`_zeilen`, `Umzug._tabellen`, `abbild`, `_sha256`,
    globale Git-Konfiguration) die Abweichung sehen. So bleibt sie im Baum nachprüfbar, ohne Code vorübergehend zu ändern."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vorlage = cls.firma_vorlage("gegenprobe-erste")

    def _sichern(self, firma):
        return Umzug._sichern(self, firma)

    def test_s3_gegenprobe_kette_und_tabellen_sehen_jede_abweichung(self):
        """U15F k3 (zu U15a k7): Die Vergleiche von Kette und Tabellen sind nicht leer und werden bei jeder Abweichung rot."""
        erste = self.vorlage.frisch()
        archiv, _ = self._sichern(erste)
        zweite = self.bank.neues_ziel("gegenprobe-zweite")
        fertig = self.bank.spawn(zweite, "--aus-sicherung", str(archiv), geruest=False, produkt=False)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        with tempfile.TemporaryDirectory() as ablage:
            with tarfile.open(archiv) as tar:
                tar.extractall(ablage, filter="data")
            with open(os.path.join(ablage, "laufzeit", "nachweis.jsonl"), "rb") as datei:
                kette_archiv = datei.read()
            tabellen_archiv = Umzug._tabellen(os.path.join(ablage, "laufzeit", "firma.sqlite"))
        kette_ziel = (zweite / "laufzeit" / "nachweis.jsonl").read_bytes()
        zeilen = _zeilen(kette_archiv)
        # Nicht leer: Kette mit Einträgen, mindestens eine Tabelle außer nachweis_kopf mit Zeilen. Sonst wäre die Gleichheit in k7 ohne Aussage.
        self.assertGreater(len(zeilen), 1)
        gefuellt = sorted(t for t, z in tabellen_archiv.items() if t != "nachweis_kopf" and z)
        self.assertTrue(gefuellt, sorted(tabellen_archiv))
        # Ausgangslage wie in k7: grün.
        self.assertTrue(kette_ziel.startswith(kette_archiv))
        # (a) Kette: ein geändertes Byte in der ersten Zeile, eine fehlende Zeile oder eine vertauschte Reihenfolge ist kein Anfang mehr.
        erste_zeile = kette_ziel.split(b"\n", 1)[0]
        geaendert = erste_zeile.replace(b'"seq"', b'"Seq"', 1)
        self.assertNotEqual(geaendert, erste_zeile)
        self.assertFalse(kette_ziel.replace(erste_zeile, geaendert, 1).startswith(kette_archiv))
        self.assertFalse(b"\n".join(_zeilen(kette_ziel)[1:]).startswith(kette_archiv))
        vertauscht = _zeilen(kette_ziel)
        vertauscht[0], vertauscht[1] = vertauscht[1], vertauscht[0]
        self.assertFalse(b"\n".join(vertauscht).startswith(kette_archiv))
        # (b) Tabellen: an einer Kopie der Datenbank des Ziels; eine fehlende Zeile und eine zusätzliche Tabelle fallen auf.
        tabelle = gefuellt[0]
        with tempfile.TemporaryDirectory() as ablage:
            kopie = os.path.join(ablage, "firma.sqlite")
            shutil.copyfile(zweite / "laufzeit" / "firma.sqlite", kopie)
            self.assertEqual(Umzug._tabellen(kopie)[tabelle], tabellen_archiv[tabelle])  # Ausgangslage wie in k7: grün
            db = sqlite3.connect(kopie)
            try:
                db.execute(f'DELETE FROM "{tabelle}" WHERE rowid = (SELECT MIN(rowid) FROM "{tabelle}")')
                db.execute("CREATE TABLE gegenprobe (x)")
                db.commit()
            finally:
                db.close()
            nachher = Umzug._tabellen(kopie)
        self.assertNotEqual(nachher[tabelle], tabellen_archiv[tabelle])
        self.assertEqual(sum(nachher[tabelle].values()), sum(tabellen_archiv[tabelle].values()) - 1)
        self.assertNotEqual(set(nachher), set(tabellen_archiv))
        # (c) Multimenge: Eine doppelte Zeile ist eine Abweichung, auch wenn die Menge der Zeilen gleich bleibt.
        zeile = next(iter(tabellen_archiv[tabelle]))
        doppelt = collections.Counter(tabellen_archiv[tabelle])
        doppelt[zeile] += 1
        self.assertEqual(set(doppelt), set(tabellen_archiv[tabelle]))
        self.assertNotEqual(doppelt, tabellen_archiv[tabelle])

    def test_s4_gegenprobe_abbild_sieht_schreiben_in_die_firma(self):
        """U15F k4 (zu U15a k8): Schreibt ein Aufruf in die Firma (auch unter .git), in das Archiv oder in die globale Git-Konfiguration, wird k8 rot."""
        erste = self.vorlage.frisch()
        archiv, _ = self._sichern(erste)
        vorher, sha, global_git = abbild(erste), _sha256(archiv), self.bank.global_git.read_bytes()
        kopie = self.bank.wurzel / "gegenprobe-archiv.tar.gz"  # das Archiv liegt in der Firma, frisch() nimmt es weg
        shutil.copyfile(archiv, kopie)
        # (a) Ein echter Aufruf der Plattform, der in die Firma schreibt: noch eine Sicherung.
        self._sichern(erste)
        self.assertNotEqual(abbild(erste), vorher)
        # (b) Eine Änderung nur unter .git und eine geänderte Verknüpfung.
        erste = self.vorlage.frisch()
        vorher = abbild(erste)
        self.assertEqual(abbild(erste), vorher)  # ohne Schreiben gleich
        konfig = erste / "geruest" / ".git" / "config"
        konfig.write_bytes(konfig.read_bytes() + b"# gegenprobe\n")
        self.assertNotEqual(abbild(erste), vorher)
        erste = self.vorlage.frisch()
        (erste / "gegenprobe-link").symlink_to("a")
        mit_link = abbild(erste)
        self.assertNotEqual(mit_link, vorher)
        (erste / "gegenprobe-link").unlink()
        (erste / "gegenprobe-link").symlink_to("b")
        self.assertNotEqual(abbild(erste), mit_link)
        # (c) Das Archiv (Kopie von oben) und die globale Git-Konfiguration.
        self.assertEqual(_sha256(kopie), sha)
        with open(kopie, "ab") as datei:
            datei.write(b"x")
        self.assertNotEqual(_sha256(kopie), sha)
        self.addCleanup(self.bank.global_git.write_bytes, global_git)
        _git("config", "--global", "gegenprobe.wert", "1", env=self.bank.umgebung)
        self.assertNotEqual(self.bank.global_git.read_bytes(), global_git)

    def test_s4_gegenprobe_ohne_firma_am_standardziel_schreibt_spawn_unter_home(self):
        """U15F k4 (zu U15a k9): Ohne Firma am Standardziel gibt es keine Weigerung; spawn ohne Ziel schreibt dann unter HOME, und der Vergleich aus k9 sieht
        es. Die Zusage von k9 hängt also an `_ziel_pruefen` am Standardziel, nicht an einer Eigenschaft der Werkbank."""
        erste = self.vorlage.frisch()
        archiv, _ = self._sichern(erste)
        heim = self.bank.wurzel / "gegenprobe-heim"
        heim.mkdir()
        vorher, global_git = abbild(heim), self.bank.global_git.read_bytes()
        fertig = subprocess.run([sys.executable, str(SPAWN), "--ohne-venv", "--git-name", NAME, "--git-email", EMAIL, "--aus-sicherung", str(archiv)],
                                capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**self.bank.umgebung, "HOME": str(heim)}, timeout=180)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        self.assertNotIn("REFUSED ziel_nicht_leer", fertig.stderr)
        self.assertTrue((heim / "Projekte" / "CoaseAI" / "firma" / "laufzeit" / "nachweis.jsonl").is_file())
        self.assertNotEqual(abbild(heim), vorher)
        self.assertEqual(self.bank.global_git.read_bytes(), global_git)


def _laden_spawn():
    spec = importlib.util.spec_from_file_location("spawn_u15b", SPAWN)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class U15bEinspielen(BootstrapTest):
    """U15b: Gegenstück zu `./firma sicherung umzug` beim Einspielen auf dem neuen Rechner (`spawn.py --aus-sicherung … --umzug-archiv …`,
    `spawn.umzug_einspielen`). Die erste Firma, ihr Umzugsarchiv und die normale Sicherung danach entstehen einmal je Klasse mit dem echten
    plattformen/sicherung.py; jeder Test spielt in einen eigenen Ordner ein."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.spawn_modul = _laden_spawn()
        cls.erste = cls.bank.neues_ziel("u15b-erste")
        fertig = cls.bank.spawn(cls.erste)
        assert fertig.returncode == 0, fertig.stdout + fertig.stderr
        lz = cls.erste / "laufzeit"
        (lz / "detail" / "aufrufe").mkdir(parents=True, exist_ok=True)
        (lz / "detail" / "2026-12-01.jsonl").write_bytes(b'{"run": "L-1", "phase": "pre"}\n')
        (lz / "detail" / "aufrufe" / "toolu_1.json").write_bytes(b'{"run": "L-1"}')
        (lz / "laeufe" / "L-1").mkdir(parents=True, exist_ok=True)
        (lz / "laeufe" / "L-1" / "auftrag.md").write_text("Auftrag\n", encoding="utf-8")
        (lz / "laeufe" / "L-1" / "ergebnis.json").write_bytes(b'{"ok": true}')
        (lz / "laeufe" / "L-2").mkdir(parents=True, exist_ok=True)
        cls.umzug = cls._aufruf("umzug_sichern()")
        cls.abbild_detail, cls.abbild_laeufe = abbild(lz / "detail"), abbild(lz / "laeufe")
        cls.gut = cls._aufruf("sichern()")
        cls.kette = (lz / "nachweis.jsonl").read_bytes()

    @classmethod
    def _aufruf(cls, funktion):
        fertig = cls.bank.plattform_aufruf(cls.erste, f"import json, sicherung\nprint(json.dumps(sicherung.{funktion}))\n")
        assert fertig.returncode == 0, fertig.stdout + fertig.stderr
        antwort = json.loads(fertig.stdout.splitlines()[-1])
        assert antwort["status"] == "DECIDED", antwort
        kopie = cls.bank.wurzel / f"u15b-{antwort['daten']['archiv'].rsplit('/', 1)[-1]}"
        shutil.copyfile(cls.erste / antwort["daten"]["archiv"], kopie)
        return kopie

    def leeres_ziel(self, mit_kette=True):
        """Ein Ordner wie nach dem Entpacken der normalen Sicherung: nur laufzeit/nachweis.jsonl, ohne detail und laeufe."""
        ziel = self.bank.neues_ziel("u15b-ziel")
        (ziel / "laufzeit").mkdir(parents=True)
        if mit_kette:
            (ziel / "laufzeit" / "nachweis.jsonl").write_bytes(self.kette)
        return ziel

    def einspielen(self, archiv, ziel):
        return self.spawn_modul.umzug_einspielen(archiv, ziel)

    def weigert(self, grund, archiv, ziel=None):
        ziel = ziel or self.leeres_ziel()
        with self.assertRaises(self.spawn_modul.Verweigert) as fang:
            self.einspielen(archiv, ziel)
        self.assertEqual(str(fang.exception), grund)
        for teil in ("detail", "laeufe"):
            self.assertFalse((ziel / "laufzeit" / teil).exists(), teil)
        return ziel

    def umpacken(self, aendern, name="umgepackt.tar.gz"):
        """Entpackt das echte Umzugsarchiv, ruft `aendern(stufe, manifest)` und packt es neu (Manifest wie geändert)."""
        ziel = self.bank.wurzel / f"{self.bank.neues_ziel('u15b').name}-{name}"
        with tempfile.TemporaryDirectory(prefix="stufe-", dir=self.bank.wurzel) as temp:
            stufe = os.path.join(temp, "s")
            with tarfile.open(self.umzug) as tar:
                tar.extractall(stufe, filter="data")
            with open(os.path.join(stufe, "manifest.json"), encoding="utf-8") as datei:
                manifest = json.load(datei)
            aendern(stufe, manifest)
            with open(os.path.join(stufe, "manifest.json"), "w", encoding="utf-8") as datei:
                json.dump(manifest, datei)
            with tarfile.open(ziel, "w:gz") as tar:
                for teil in sorted(os.listdir(stufe)):
                    tar.add(os.path.join(stufe, teil), arcname=teil)
        return ziel

    def mit_mitglied(self, name, inhalt=b"x", art=tarfile.REGTYPE):
        ziel = self.bank.wurzel / f"{self.bank.neues_ziel('u15b').name}-mitglied.tar.gz"
        with tarfile.open(self.umzug) as quelle, tarfile.open(ziel, "w:gz") as tar:
            for mitglied in quelle.getmembers():
                tar.addfile(mitglied, quelle.extractfile(mitglied) if mitglied.isfile() else None)
            kopf = tarfile.TarInfo(name)
            kopf.type = art
            if art == tarfile.SYMTYPE:
                kopf.linkname = "/etc/passwd"
            else:
                kopf.size = len(inhalt)
            tar.addfile(kopf, io.BytesIO(inhalt) if art == tarfile.REGTYPE else None)
        return ziel

    def test_s2_einspielen_auf_leerem_ziel_bytegleich(self):
        """k2: spawn mit normaler Sicherung und Umzugsarchiv stellt beide Ordner bytegleich her. Am alten Stand rot: `--umzug-archiv` kennt spawn nicht."""
        zweite = self.bank.neues_ziel("u15b-zweite")
        fertig = self.bank.spawn(zweite, "--aus-sicherung", str(self.gut), "--umzug-archiv", str(self.umzug), geruest=False, produkt=False)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        self.assertEqual(abbild(zweite / "laufzeit" / "detail"), self.abbild_detail)
        self.assertEqual(abbild(zweite / "laufzeit" / "laeufe"), self.abbild_laeufe)
        self.assertIn("2026-12-01.jsonl", self.abbild_detail)
        self.assertTrue((zweite / "laufzeit" / "laeufe" / "L-2").is_dir())
        self.assertTrue(json.loads(self.bank.erzeuger(zweite, "--kette").stdout)["ok"])
        self.assertFalse(self.bank.claude_spur.exists())

    def test_s2_funktion_bytegleich(self):
        """k2 an der Funktion: ein leeres Ziel mit der Kette der Sicherung. Am alten Stand rot: `umzug_einspielen` fehlt."""
        ziel = self.leeres_ziel()
        antwort = self.einspielen(self.umzug, ziel)
        self.assertEqual(antwort["dateien"], len(self.abbild_detail) + len(self.abbild_laeufe))
        self.assertGreaterEqual(antwort["ordner"], 5)
        self.assertEqual(abbild(ziel / "laufzeit" / "detail"), self.abbild_detail)
        self.assertEqual(abbild(ziel / "laufzeit" / "laeufe"), self.abbild_laeufe)

    def test_s2_negativ_manipulierte_datei_bricht_ab(self):
        """k2 (Gegenprobe): eine geänderte Datei bei unverändertem Manifest bricht ab, im Aufruf von spawn wie an der Funktion; nichts landet in detail/laeufe.
        Am alten Stand rot: `--umzug-archiv` und `umzug_einspielen` fehlen."""
        def faelschen(stufe, manifest):
            with open(os.path.join(stufe, "laufzeit", "laeufe", "L-1", "ergebnis.json"), "wb") as datei:
                datei.write(b'{"ok": false}')
        gefaelscht = self.umpacken(faelschen)
        self.weigert("umzug_pruefsumme_falsch", gefaelscht)
        zweite = self.bank.neues_ziel("u15b-gefaelscht")
        fertig = self.bank.spawn(zweite, "--aus-sicherung", str(self.gut), "--umzug-archiv", str(gefaelscht), geruest=False, produkt=False)
        self.verweigert(fertig, "umzug_pruefsumme_falsch")
        self.assertFalse((zweite / "laufzeit" / "laeufe" / "L-1").exists())
        self.assertFalse((zweite / "laufzeit" / "detail").exists())
        self.assertFalse((zweite / "firma").exists())

    def test_s2_negativ_nachgezogenes_manifest_steht_nicht_in_der_kette(self):
        """Eigener Prüfsummen-Nachweis: Wer Datei und Manifest zusammen ändert, trifft den sha256 des Archivs in der Kette nicht. Ohne Kette ebenso.
        Am alten Stand rot: `umzug_einspielen` fehlt."""
        def nachziehen(stufe, manifest):
            pfad = os.path.join(stufe, "laufzeit", "laeufe", "L-1", "ergebnis.json")
            with open(pfad, "wb") as datei:
                datei.write(b'{"ok": false}')
            manifest["dateien"]["laufzeit/laeufe/L-1/ergebnis.json"] = {"groesse": 13, "sha256": hashlib.sha256(b'{"ok": false}').hexdigest()}
        self.weigert("umzug_nicht_in_kette", self.umpacken(nachziehen))
        self.weigert("umzug_nicht_in_kette", self.umzug, self.leeres_ziel(mit_kette=False))

    def test_s2_negativ_manifest_und_inhalt(self):
        """Weigerungen am Manifest und an der Liste. Am alten Stand rot: `umzug_einspielen` fehlt."""
        def ohne(stufe, manifest):
            os.unlink(os.path.join(stufe, "manifest.json"))
        def art(stufe, manifest):
            manifest["art"] = "sicherung"
        def ausbruch(stufe, manifest):
            manifest["ordner"].append("laufzeit/../geruest")
        def fremd(stufe, manifest):
            manifest["dateien"]["laufzeit/rahmen.json"] = manifest["dateien"].pop("laufzeit/laeufe/L-1/ergebnis.json")
        def zusaetzlich(stufe, manifest):
            with open(os.path.join(stufe, "laufzeit", "detail", "dazu.jsonl"), "wb") as datei:
                datei.write(b"{}")
        def fehlt(stufe, manifest):
            os.unlink(os.path.join(stufe, "laufzeit", "detail", "2026-12-01.jsonl"))
        def groesse(stufe, manifest):
            manifest["dateien"]["laufzeit/laeufe/L-1/ergebnis.json"]["groesse"] += 1
        for aendern, grund in ((art, "umzug_manifest_ungueltig"), (ausbruch, "umzug_manifest_ungueltig"), (fremd, "umzug_manifest_ungueltig"),
                               (zusaetzlich, "umzug_pruefsummen_passen_nicht"), (fehlt, "umzug_pruefsummen_passen_nicht"), (groesse, "umzug_pruefsumme_falsch")):
            with self.subTest(grund=grund, fall=aendern.__name__):
                self.weigert(grund, self.umpacken(aendern))
        ohne_manifest = self.bank.wurzel / "u15b-ohne-manifest.tar.gz"
        with tempfile.TemporaryDirectory(prefix="stufe-", dir=self.bank.wurzel) as temp:
            with tarfile.open(self.umzug) as tar:
                tar.extractall(temp, filter="data")
            with tarfile.open(ohne_manifest, "w:gz") as tar:
                tar.add(os.path.join(temp, "laufzeit"), arcname="laufzeit")
        self.weigert("manifest_fehlt", ohne_manifest)

    def test_s2_negativ_eintraege_des_archivs(self):
        """Nur Manifest, laufzeit/ und die beiden Ordner; keine Verknüpfung, kein Ausbruch, kein Secret; die normale Sicherung ist kein Umzugsarchiv.
        Am alten Stand rot: `umzug_einspielen` fehlt."""
        for archiv, grund in ((self.mit_mitglied("laufzeit/rahmen.json"), "umzug_archiv_unerwartet"),
                              (self.mit_mitglied(".claude/settings.json"), "umzug_archiv_unerwartet"),
                              (self.mit_mitglied("laufzeit/detail/../../firma"), "archiv_pfad_ungueltig"),
                              (self.mit_mitglied("/tmp/ausbruch"), "archiv_pfad_ungueltig"),
                              (self.mit_mitglied("laufzeit/laeufe/link", art=tarfile.SYMTYPE), "archiv_pfad_ungueltig"),
                              (self.mit_mitglied("laufzeit/detail/.env"), "archiv_secret"),
                              (self.gut, "umzug_archiv_unerwartet")):
            with self.subTest(grund=grund, archiv=archiv.name):
                self.weigert(grund, archiv)
        self.weigert("umzug_archiv_fehlt", self.bank.wurzel / "gibt-es-nicht.tar.gz")
        kaputt = self.bank.wurzel / "u15b-kaputt.tar.gz"
        kaputt.write_bytes(b"kein archiv")
        self.weigert("umzug_archiv_unlesbar", kaputt)

    def test_s3_vorhandene_datei_wird_nicht_ueberschrieben(self):
        """k3: Gibt es eine Datei schon, bricht das Einspielen vor dem ersten Schreiben ab; sie bleibt, wie sie ist, nichts kommt dazu. Gegenprobe: ohne sie
        gelingt es. Am alten Stand rot: `umzug_einspielen` fehlt."""
        ziel = self.leeres_ziel()
        vorhanden = ziel / "laufzeit" / "laeufe" / "L-1" / "ergebnis.json"
        vorhanden.parent.mkdir(parents=True)
        vorhanden.write_bytes(b"alt")
        with self.assertRaises(self.spawn_modul.Verweigert) as fang:
            self.einspielen(self.umzug, ziel)
        self.assertEqual(str(fang.exception), "umzug_ziel_vorhanden")
        self.assertEqual(vorhanden.read_bytes(), b"alt")
        self.assertEqual(abbild(ziel / "laufzeit" / "laeufe"), {"L-1/ergebnis.json": hashlib.sha256(b"alt").hexdigest()})
        self.assertFalse((ziel / "laufzeit" / "detail").exists())
        vorhanden.unlink()
        self.einspielen(self.umzug, ziel)
        self.assertEqual(abbild(ziel / "laufzeit" / "laeufe"), self.abbild_laeufe)

    def test_s3_negativ_zweites_einspielen_und_verknuepfung(self):
        """k3: Ein zweites Einspielen in dasselbe Ziel überschreibt nichts; eine Verknüpfung auf dem Weg wird nicht verfolgt. Am alten Stand rot:
        `umzug_einspielen` fehlt."""
        ziel = self.leeres_ziel()
        self.einspielen(self.umzug, ziel)
        tag = ziel / "laufzeit" / "detail" / "2026-12-01.jsonl"
        tag.write_bytes(b"neuer Stand")
        with self.assertRaises(self.spawn_modul.Verweigert) as fang:
            self.einspielen(self.umzug, ziel)
        self.assertEqual(str(fang.exception), "umzug_ziel_vorhanden")
        self.assertEqual(tag.read_bytes(), b"neuer Stand")
        ziel = self.leeres_ziel()
        anderswo = self.bank.wurzel / "u15b-anderswo"
        anderswo.mkdir()
        (ziel / "laufzeit" / "detail").symlink_to(anderswo)
        with self.assertRaises(self.spawn_modul.Verweigert) as fang:
            self.einspielen(self.umzug, ziel)
        self.assertEqual(str(fang.exception), "umzug_ziel_verknuepfung")
        self.assertEqual(list(anderswo.iterdir()), [])
        self.assertFalse((ziel / "laufzeit" / "laeufe").exists())

    def test_s2_negativ_spawn_aufruf(self):
        """`--umzug-archiv` nur mit `--aus-sicherung`; ein fehlendes Umzugsarchiv verweigert vor jeder Wirkung. Am alten Stand rot: spawn kennt die Option
        nicht (Exit 2 mit Aufruffehler, ohne die Weigerung)."""
        ziel = self.bank.neues_ziel("u15b-aufruf")
        self.verweigert(self.bank.spawn(ziel, "--umzug-archiv", str(self.umzug)), "umzug_nur_mit_sicherung")
        self.assertFalse(ziel.exists())
        self.verweigert(self.bank.spawn(ziel, "--aus-sicherung", str(self.gut), "--umzug-archiv", str(self.bank.wurzel / "fehlt.tar.gz"),
                                        geruest=False, produkt=False), "umzug_archiv_fehlt")
        self.assertFalse(ziel.exists())


class U15cEinspielen(BootstrapTest):
    """U15c (blinde Prüfung von U15b, Befund low): `./firma sicherung umzug` liefert Umzugsarchiv und normale Sicherung aus einem Safe State; das Einspielen
    nimmt ein Umzugsarchiv nur, wenn hinter seinem Nachweis in der Kette nichts als eine normale Sicherung steht (`umzug_nicht_im_safe_state`). Sonst hätte
    ein Tag im Umzugsarchiv eine Lücke gegenüber der eingespielten Kette."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.spawn_modul = _laden_spawn()
        cls.erste = cls.bank.neues_ziel("u15c-erste")
        fertig = cls.bank.spawn(cls.erste)
        assert fertig.returncode == 0, fertig.stdout + fertig.stderr
        lz = cls.erste / "laufzeit"
        (lz / "detail").mkdir(parents=True, exist_ok=True)
        (lz / "detail" / "2026-12-01.jsonl").write_bytes(b'{"run": "L-1", "phase": "pre"}\n')
        (lz / "laeufe" / "L-1").mkdir(parents=True, exist_ok=True)
        (lz / "laeufe" / "L-1" / "auftrag.md").write_text("Auftrag\n", encoding="utf-8")
        antwort = cls._aufruf("import json, sicherung\nprint(json.dumps(sicherung.umzug_sichern()))\n")
        assert antwort["status"] == "DECIDED", antwort
        cls.antwort = antwort["daten"]
        cls.umzug = cls._kopie(cls.antwort["archiv"])
        cls.paar = cls._kopie(cls.antwort["sicherung"]["archiv"])
        cls.abbild_detail, cls.abbild_laeufe = abbild(lz / "detail"), abbild(lz / "laeufe")
        cls.kette = (lz / "nachweis.jsonl").read_bytes()

    @classmethod
    def _aufruf(cls, code):
        fertig = cls.bank.plattform_aufruf(cls.erste, code)
        assert fertig.returncode == 0, fertig.stdout + fertig.stderr
        return json.loads(fertig.stdout.splitlines()[-1])

    @classmethod
    def _kopie(cls, archiv):
        kopie = cls.bank.wurzel / f"u15c-{archiv.rsplit('/', 1)[-1]}"
        shutil.copyfile(cls.erste / archiv, kopie)
        return kopie

    def ziel_mit_kette(self, kette):
        ziel = self.bank.neues_ziel("u15c-ziel")
        (ziel / "laufzeit").mkdir(parents=True)
        (ziel / "laufzeit" / "nachweis.jsonl").write_bytes(kette)
        return ziel

    def test_s2_paar_aus_einem_safe_state_einspielen_bytegleich(self):
        """Das Paar aus einem Aufruf spielt ein: Die Kette der Sicherung endet mit dem Nachweis des Umzugs, detail/ und laeufe/ kommen bytegleich. Am alten
        Stand rot: Die Antwort von `umzug_sichern` hatte kein Feld `sicherung`, das Archiv lag unter `sicherung/` statt `sicherung/umzug/`."""
        self.assertTrue(self.antwort["archiv"].startswith("sicherung/umzug/umzug-"))
        with tarfile.open(self.paar) as tar:
            letzter = json.loads(tar.extractfile("laufzeit/nachweis.jsonl").read().decode("utf-8").splitlines()[-1])
        self.assertEqual((letzter["art"], letzter["daten"]["sha256"]), ("sicherung.umzug_sichern", _sha256(self.umzug)))
        zweite = self.bank.neues_ziel("u15c-zweite")
        fertig = self.bank.spawn(zweite, "--aus-sicherung", str(self.paar), "--umzug-archiv", str(self.umzug), geruest=False, produkt=False)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        self.assertEqual(abbild(zweite / "laufzeit" / "detail"), self.abbild_detail)
        self.assertEqual(abbild(zweite / "laufzeit" / "laeufe"), self.abbild_laeufe)
        self.assertIn("2026-12-01.jsonl", self.abbild_detail)

    def test_s2_negativ_eintrag_hinter_dem_umzug(self):
        """Jeder andere Eintrag hinter dem Nachweis des Umzugs verweigert, vor dem ersten Schreiben: ein Takt, ein Lauf, ein `detail.tag` (der Tag mit
        der Lücke), ein zweiter Umzug, eine unlesbare Zeile. Gegenprobe: nur Sicherungen dahinter gehen. Am alten Stand rot: `_umzug_in_kette` sah nur, ob
        der Nachweis irgendwo steht."""
        for name, zeile in (("takt", {"art": "takt.durchgang", "ergebnis": "DECIDED", "daten": {}}),
                            ("lauf", {"art": "launcher.start", "ergebnis": "DECIDED", "daten": {"run": "L-9"}}),
                            ("detail_tag", {"art": "detail.tag", "ergebnis": "DECIDED", "daten": {"tag": "2026-12-01", "saetze": 2, "sha256": "0" * 64}}),
                            ("zweiter_umzug", {"art": "sicherung.umzug_sichern", "ergebnis": "DECIDED", "daten": {"sha256": "0" * 64}}),
                            ("unlesbar", None)):
            with self.subTest(fall=name):
                roh = b"kein json\n" if zeile is None else json.dumps(zeile).encode("utf-8") + b"\n"
                ziel = self.ziel_mit_kette(self.kette + roh)
                with self.assertRaises(self.spawn_modul.Verweigert) as fang:
                    self.spawn_modul.umzug_einspielen(self.umzug, ziel)
                self.assertEqual(str(fang.exception), "umzug_nicht_im_safe_state")
                for teil in ("detail", "laeufe"):
                    self.assertFalse((ziel / "laufzeit" / teil).exists(), teil)
        sichern = json.dumps({"art": "sicherung.sichern", "ergebnis": "DECIDED", "daten": {"archiv": "firma-x.tar.gz"}}).encode("utf-8") + b"\n"
        ziel = self.ziel_mit_kette(self.kette + sichern + sichern)
        self.assertEqual(self.spawn_modul.umzug_einspielen(self.umzug, ziel)["dateien"], len(self.abbild_detail) + len(self.abbild_laeufe))

    def test_s2_negativ_spaetere_sicherung_nach_dem_umzug(self):
        """Der Weg aus U15b mit Lücke: nach dem Umzugsarchiv arbeitet die Firma weiter (hier ein Eintrag des Takts), erst dann `./firma sichern`. spawn
        verweigert dieses Paar, nichts landet in detail/ oder laeufe/. Am alten Stand rot: spawn spielte es ein."""
        antwort = self._aufruf("import json, kern, sicherung\nkern.nachweis('takt.durchgang', {'probe': 'u15c'}, akteur='takt')\n"
                               "print(json.dumps(sicherung.sichern()))\n")
        assert antwort["status"] == "DECIDED", antwort
        spaet = self._kopie(antwort["daten"]["archiv"])
        zweite = self.bank.neues_ziel("u15c-spaet")
        fertig = self.bank.spawn(zweite, "--aus-sicherung", str(spaet), "--umzug-archiv", str(self.umzug), geruest=False, produkt=False)
        self.verweigert(fertig, "umzug_nicht_im_safe_state")
        self.assertFalse((zweite / "laufzeit" / "detail").exists())
        self.assertFalse((zweite / "laufzeit" / "laeufe" / "L-1").exists())
