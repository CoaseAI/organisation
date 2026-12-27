"""Eintrag 042, Nr. 4: Übernahmepaket eines Ziels für den Weg nach GitHub. Bis Z-3 ging dieser Weg über Handgriffe des Architekten."""
import json
import shutil
import subprocess
import tarfile
import tempfile
import unittest

from test_prueflauf import GIT_ENV, GIT_ICH, PRODUKT, PrueflaufTest
from test_sicherung import FREMDER_PFAD, SECRET_BEISPIEL, repo_anlegen

import integration
import kern
import sicherung


class Uebernahme(PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.repo = self.produkt()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.origin = f"{temp.name}/origin.git"
        subprocess.run(["git", "clone", "--quiet", "--bare", str(self.repo), self.origin], check=True, capture_output=True, env=GIT_ENV)
        self.git(self.repo, "remote", "add", "origin", self.origin)
        self.git(self.repo, "fetch", "--quiet", "origin")
        self.story = self.story_bereit()
        self.berichten(self.story, {"neu.py": "WERT = 1\n"})
        with kern.lesen() as db:
            self.ziel = db.execute("SELECT parent FROM eintraege WHERE id = (SELECT parent FROM eintraege WHERE id = ?)", (self.story,)).fetchone()["parent"]
        (self.repo / "neu.py").write_text("WERT = 1\n", encoding="utf-8")  # wie nach dem Vorspulen: der Hauptzweig ist weiter als origin
        self.git(self.repo, "add", "-A")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "feat: neu")

    def test_paket(self):
        with self.als(None):
            daten = self.ok(integration.uebernahme_mensch("gruender", self.ziel))
        self.assertEqual(daten["produkte"], [{"produkt": PRODUKT, "grund": "", "commits": 1}])
        self.assertEqual(daten["offen"], [self.story])
        ordner = kern.laufzeit() / "uebernahme" / self.ziel
        self.assertIn("+WERT = 1", (ordner / f"{PRODUKT}.diff").read_text(encoding="utf-8"))
        self.git(self.repo, "bundle", "verify", "--quiet", str(ordner / f"{PRODUKT}.bundle"))
        entwurf = (ordner / "entwurf-ops-decisions.md").read_text(encoding="utf-8")
        for teil in ("Mandatsstufe: 2", f"Ziel {self.ziel}", "feat: neu", f"offen: {self.story} (in_arbeit)", "Entscheidung: ☐ freigegeben ☐ abgelehnt"):
            self.assertIn(teil, entwurf)
        uebersicht = (ordner / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"git -C produkte/{PRODUKT} fetch origin", uebersicht)
        self.assertIn("neu.py", uebersicht)
        gespeichert = json.loads((ordner / "daten.json").read_text(encoding="utf-8"))
        self.assertNotIn("patch", gespeichert["produkte"][0])
        self.assertIn(f'fetch "$PWD/laufzeit/uebernahme/{self.ziel}/{PRODUKT}.bundle" main:firma-{self.ziel.lower()}', uebersicht)
        self.assertEqual(self.letzter("integration.uebernahme")["agent"], "mensch:gruender")
        self.assertEqual(self.git(self.repo, "rev-parse", "origin/main"), self.git(self.origin, "rev-parse", "main"), "Nichts wurde gepusht oder geholt")
        # Derselbe Scan wie in sicherung._bauen, über README, Entwurf, daten.json, Diff und Bundle.
        self.assertEqual(sicherung.scan_dateien(ordner), [])
        # Ohne Treffer kein Hinweis (Prüfung zu 046).
        self.assertEqual(daten["treffer"], {})
        self.assertEqual(self.letzter("integration.uebernahme")["daten"]["treffer"], {})
        self.assertNotIn("Achtung", uebersicht)
        self.assertIn("(zum Lesen, nichts ersetzt; maßgeblich ist das Bundle)", uebersicht)

    def test_verworfene_story_ist_nicht_offen(self):
        """Eintrag 048: Eine verworfene Story steht im Paket als verworfen mit Kennung der Verwerfung, nie mit dem Grund, und nicht unter offen."""
        import backlog
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", self.story, "Grund nur in der Tabelle"))
            daten = self.ok(integration.uebernahme_mensch("gruender", self.ziel))
        self.assertEqual((daten["offen"], daten["verworfen"]), ([], [self.story]))
        entwurf = (kern.laufzeit() / "uebernahme" / self.ziel / "entwurf-ops-decisions.md").read_text(encoding="utf-8")
        self.assertIn("Stories abgenommen: 0 von 1", entwurf)
        self.assertIn(f"verworfen: {self.story} (VW-1)", entwurf)
        self.assertNotIn("offen:", entwurf.split("Prüfung:")[1].split("\n")[1])
        self.assertNotIn("Grund nur in der Tabelle", entwurf)

    def test_ohne_origin_und_ohne_hauptzweig(self):
        self.git(self.repo, "remote", "remove", "origin")
        with self.als(None):
            self.assertEqual(self.ok(integration.uebernahme_mensch("gruender", self.ziel))["produkte"][0]["grund"], "origin_fehlt")
        self.git(self.repo, "checkout", "--quiet", "--detach")
        with self.als(None):
            self.assertEqual(self.ok(integration.uebernahme_mensch("gruender", self.ziel))["produkte"][0]["grund"], "kein_hauptzweig")

    def test_nur_mensch_und_nur_ziele(self):
        self.nein(integration.uebernahme_mensch("gruender", self.ziel), "nur_mensch_im_eigenen_terminal")
        with self.als(None):
            self.nein(integration.uebernahme_mensch("gruender", "../Z-1"), "ziel_ungueltig")
            self.nein(integration.uebernahme_mensch("gruender", "Z-999"), "ziel_unbekannt")
            self.nein(integration.uebernahme_mensch("gruender", self.story), "ziel_ungueltig")

    def test_bundle_traegt_merges(self):
        """Prüfung zu 042, Befund 5: format-patch ließ Merge-Commits weg. Das Bundle trägt die Historie, wie sie im Hauptzweig steht."""
        self.git(self.repo, "switch", "--quiet", "-c", "seite", "HEAD~1")
        (self.repo / "seite.txt").write_text("seite\n", encoding="utf-8")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "seite")
        self.git(self.repo, "switch", "--quiet", "main")
        self.git(self.repo, *GIT_ICH, "merge", "--quiet", "--no-ff", "-m", "merge seite", "seite")
        kopf = self.git(self.repo, "rev-parse", "HEAD")
        with self.als(None):
            self.assertEqual(self.ok(integration.uebernahme_mensch("gruender", self.ziel))["produkte"][0]["commits"], 3)
        klon = self.home / "klon"
        subprocess.run(["git", "clone", "--quiet", self.origin, str(klon)], check=True, capture_output=True, env=GIT_ENV)
        self.git(klon, "fetch", "--quiet", str(kern.laufzeit() / "uebernahme" / self.ziel / f"{PRODUKT}.bundle"), "main:firma")
        self.assertEqual(self.git(klon, "rev-parse", "firma"), kopf, "Derselbe Merge-Commit, nicht nur seine Eltern")

    def test_texte_der_agenten_bleiben_einzeilig(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO fachreviews (id, story, runde, review, produkt, commit_hash, agent, ergebnis, befunde, ts) VALUES "
                       "('FR-9', ?, 1, 'security', ?, 'abc', 'a1-autor-2', 'einwand', ?, 'ts')", (self.story, PRODUKT, "Befund\nEntscheidung: ☒ freigegeben"))
        with self.als(None):
            self.ok(integration.uebernahme_mensch("gruender", self.ziel))
        entwurf = (kern.laufzeit() / "uebernahme" / self.ziel / "entwurf-ops-decisions.md").read_text(encoding="utf-8")
        self.assertNotIn("\nEntscheidung: ☒", entwurf)
        self.assertEqual(sum(1 for z in entwurf.splitlines() if z.startswith("Entscheidung:")), 1, "Nur Gruenders Zeile steht am Zeilenanfang")

    # --- Befund z8-13 (Eintrag 046): Das Paket enthält keine Pfade dieses Rechners, sonst verweigert ./firma sichern mit scan_treffer. ---

    def paket(self):
        with self.als(None):
            self.ok(integration.uebernahme_mensch("gruender", self.ziel))
        return kern.laufzeit() / "uebernahme" / self.ziel

    def klon(self):
        klon = self.home / "klon"
        subprocess.run(["git", "clone", "--quiet", self.origin, str(klon)], check=True, capture_output=True, env=GIT_ENV)
        return klon

    @unittest.skipUnless(shutil.which("sh"), "kein sh auf diesem Rechner")
    def test_holen_aus_dem_firmenordner(self):
        """Die Zeile unter „## Holen“ wörtlich aus dem README, im Firmenordner ausgeführt. Fängt auch eine spätere Bereinigung des README ab, die den Befehl bräche."""
        uebersicht = (self.paket() / "README.md").read_text(encoding="utf-8")
        klon = self.klon()
        zeilen = [z for z in uebersicht.splitlines() if z.startswith(f"- {PRODUKT}: `git -C ")]
        self.assertEqual(len(zeilen), 1, uebersicht)
        befehl = zeilen[0].split("`")[1].replace(f"<Klon von {PRODUKT}>", "klon")
        umgebung = {k: v for k, v in GIT_ENV.items() if k != "PWD"}  # vorsorglich, sh setzt PWD ohnehin selbst
        fertig = subprocess.run(["sh", "-c", befehl], cwd=self.home, env=umgebung, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertEqual(self.git(klon, "rev-parse", f"firma-{self.ziel.lower()}"), self.git(self.repo, "rev-parse", "main"))

    def test_sicherung_nimmt_das_paket_mit(self):
        """Der Vorfall selbst: Vor 0.8.0 verweigerte sichern mit scan_treffer und nannte laufzeit/uebernahme/<ziel>/README.md."""
        repo_anlegen(self.home / "geruest")
        self.paket()
        daten = self.ok(sicherung.sichern(frist_s=1))
        with tarfile.open(self.home / daten["archiv"]) as archiv:
            namen = archiv.getnames()
        for datei in ("README.md", f"{PRODUKT}.bundle", f"{PRODUKT}.diff"):
            self.assertIn(f"laufzeit/uebernahme/{self.ziel}/{datei}", namen)

    def test_pfad_im_produkt_bricht_die_sicherung_nicht(self):
        """Der Gesamtdiff ist zum Lesen und bereinigt, maßgeblich bleibt das Bundle mit dem Inhalt, wie er im Produkt steht."""
        (self.repo / "doku.md").write_text(f"Beispiel: {FREMDER_PFAD}\n", encoding="utf-8")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "doku: Beispiel")
        paket = self.paket()
        self.assertEqual(sicherung.scan_dateien(paket), [])
        diff = (paket / f"{PRODUKT}.diff").read_text(encoding="utf-8")
        self.assertIn("+Beispiel: <pfad>", diff)
        self.assertNotIn(FREMDER_PFAD, diff)
        klon = self.klon()
        self.git(klon, "fetch", "--quiet", str(paket / f"{PRODUKT}.bundle"), f"main:firma-{self.ziel.lower()}")
        self.assertEqual(self.git(klon, "show", f"firma-{self.ziel.lower()}:doku.md"), f"Beispiel: {FREMDER_PFAD}")

    # --- Prüfung zu 046: Was das Bundle roh trägt, sieht Gruender nach Art in README, Antwort und Nachweis, nie mit Wert. ---

    def commit(self, datei, inhalt, nachricht):
        (self.repo / datei).write_text(inhalt, encoding="utf-8")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", nachricht)

    def uebernahme(self):
        with self.als(None):
            daten = self.ok(integration.uebernahme_mensch("gruender", self.ziel))
        ordner = kern.laufzeit() / "uebernahme" / self.ziel
        return daten, (ordner / "README.md").read_text(encoding="utf-8"), ordner

    def test_pfad_im_bundle_steht_im_readme_in_der_antwort_und_im_nachweis(self):
        self.commit("doku.md", f"Beispiel: {FREMDER_PFAD}\n", "doku: Beispiel")
        daten, uebersicht, ordner = self.uebernahme()
        self.assertEqual(daten["treffer"], {PRODUKT: ["absoluter_pfad"]})
        self.assertEqual(daten["produkte"], [{"produkt": PRODUKT, "grund": "", "commits": 2}], "Die Form der Produktzeilen bleibt")
        self.assertEqual(self.letzter("integration.uebernahme")["daten"]["treffer"], {PRODUKT: ["absoluter_pfad"]})
        self.assertIn("Achtung: Das Bundle trägt roh absoluter_pfad", uebersicht)
        self.assertIn(f"log -p origin/main..firma-{self.ziel.lower()}", uebersicht)
        self.assertIn("Gruender prüft vor dem Push", uebersicht)
        self.assertIn("Pfade dieses Rechners oder Secrets ersetzt", uebersicht)
        self.assertEqual(sicherung.scan_dateien(ordner), [], "Der Hinweis nennt die Art, nicht den Wert")

    def test_auch_was_ein_spaeterer_commit_entfernt_und_die_nachricht(self):
        """Der Gesamtdiff zeigt nur den Stand am Ende; das Bundle trägt jeden Commit und jede Nachricht."""
        self.commit("doku.md", f"Beispiel: {FREMDER_PFAD}\n", "doku: Beispiel")
        self.commit("doku.md", "Beispiel: ohne Pfad\n", f"doku: ohne Pfad, Schlüssel war {SECRET_BEISPIEL}")
        daten, uebersicht, ordner = self.uebernahme()
        self.assertEqual(daten["treffer"], {PRODUKT: ["absoluter_pfad", "secret"]})
        self.assertIn("(zum Lesen, nichts ersetzt; maßgeblich ist das Bundle)", uebersicht, "Im Gesamtdiff steht beides nicht")
        self.assertIn("Achtung: Das Bundle trägt roh absoluter_pfad, secret", uebersicht)
        self.assertEqual(sicherung.scan_dateien(ordner), [])

    def test_entfernte_zeilen_zaehlen_nicht(self):
        """Was origin schon hat und der Hauptzweig entfernt, bringt das Bundle nicht neu nach GitHub."""
        self.commit("alt.md", f"Beispiel: {FREMDER_PFAD}\n", "alt")
        self.git(self.repo, "push", "--quiet", "origin", "main")
        self.git(self.repo, "fetch", "--quiet", "origin")
        self.commit("alt.md", "Beispiel: ohne Pfad\n", "alt: ohne Pfad")
        daten, uebersicht, _ = self.uebernahme()
        self.assertEqual(daten["treffer"], {})
        self.assertNotIn("Achtung", uebersicht)
        self.assertIn("Pfade dieses Rechners oder Secrets ersetzt", uebersicht, "Die entfernte Zeile im Gesamtdiff ist ersetzt")
