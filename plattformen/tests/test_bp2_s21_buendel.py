"""BP2-S2.1 (Z-46 Punkt 7, S-1223): Bündelübernahme als Plattform-Werkzeug, `einspielen.buendel_uebernehmen_mensch`. Negativtests mit erwartetem REFUSED-Code
und der Weg, der geht; der Hauptzweig bewegt sich nie."""
import os
import subprocess
from unittest import mock

from test_sicherung import GIT_UMGEBUNG, SicherungTest, repo_anlegen

import einspielen
import kern
import zustimmung


def git(repo, *teile):
    return subprocess.run(["git", "-C", str(repo), *teile], capture_output=True, text=True, check=True, env={**os.environ, **GIT_UMGEBUNG}).stdout.strip()


class Buendel(SicherungTest):
    def setUp(self):
        super().setUp()
        self.repo = self.home / "produkte" / zustimmung.ORG_PRODUKT
        repo_anlegen(self.repo, "code.py", "print(1)\n")
        self.basis = git(self.repo, "rev-parse", "HEAD")
        self.bundle, self.kopf = self.vorarbeit()

    def vorarbeit(self):
        git(self.repo, "checkout", "-q", "-b", "vorarbeit")
        (self.repo / "neu.py").write_text("print(2)\n", encoding="utf-8")
        git(self.repo, "add", "neu.py")
        git(self.repo, "commit", "-q", "-m", "vorarbeit")
        kopf = git(self.repo, "rev-parse", "HEAD")
        datei = self.home / "vorarbeit.bundle"
        git(self.repo, "bundle", "create", "-q", str(datei), "vorarbeit", f"^{self.basis}")
        git(self.repo, "checkout", "-q", "-")
        git(self.repo, "branch", "-q", "-D", "vorarbeit")
        return datei, kopf

    def uebernehmen(self, datei, kopf, produkt="", mensch="gruender"):
        with self.als(None):
            return einspielen.buendel_uebernehmen_mensch(mensch, str(datei), kopf, produkt)

    def zweige(self):
        return git(self.repo, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads/")

    def test_geht_und_der_hauptzweig_bleibt(self):
        vorher = self.zweige()
        daten = self.ok(self.uebernehmen(self.bundle, self.kopf))
        self.assertEqual(daten["ref"], f"refs/buendel/{self.kopf}")
        self.assertEqual(git(self.repo, "rev-parse", f"refs/buendel/{self.kopf}"), self.kopf)
        self.assertEqual(self.zweige(), vorher)
        self.assertFalse((self.repo / ".git" / "FETCH_HEAD").exists())

    def test_kein_agent_und_kein_terminal(self):
        antwort = einspielen.buendel_uebernehmen_mensch("gruender", str(self.bundle), self.kopf)  # ohne `als`: kein Terminal des Gründers
        self.assertEqual(antwort["status"], "REFUSED")
        self.assertEqual(git(self.repo, "for-each-ref", "refs/buendel/"), "")

    def test_weg_des_architekten_verweigert(self):
        with self.als(None), mock.patch.object(kern, "architekt_auftrag", return_value={"art": "chat"}):
            antwort = einspielen.buendel_uebernehmen_mensch("gruender", str(self.bundle), self.kopf)
        self.nein(antwort, "nur_gruender_terminal")
        self.assertEqual(git(self.repo, "for-each-ref", "refs/buendel/"), "")

    def test_widerruf_ref_loeschen(self):
        vorher = self.zweige()
        ref = self.ok(self.uebernehmen(self.bundle, self.kopf))["ref"]
        git(self.repo, "update-ref", "-d", ref)
        self.assertEqual(git(self.repo, "for-each-ref", "refs/buendel/"), "")
        self.assertEqual(self.zweige(), vorher)
        self.ok(self.uebernehmen(self.bundle, self.kopf))

    def test_kopf_ungueltig(self):
        for kopf in ("", "abc", "--all", self.kopf[:12], self.kopf.upper()):
            with self.subTest(kopf=kopf):
                self.nein(self.uebernehmen(self.bundle, kopf), "buendel_kopf_ungueltig")

    def test_datei_fehlt_oder_ist_keine_datei(self):
        self.nein(self.uebernehmen(self.home / "gibt-es-nicht.bundle", self.kopf), "buendel_fehlt")
        self.nein(self.uebernehmen(self.home, self.kopf), "buendel_fehlt")
        self.nein(self.uebernehmen("--version", self.kopf), "buendel_fehlt")
        link = self.home / "link.bundle"
        link.symlink_to(self.bundle)
        self.nein(self.uebernehmen(link, self.kopf), "buendel_fehlt")

    def test_produkt_unbekannt(self):
        self.nein(self.uebernehmen(self.bundle, self.kopf, "gibt-es-nicht"), "produkt_unbekannt")
        self.nein(self.uebernehmen(self.bundle, self.kopf, "../geruest"), "produkt_unbekannt")

    def test_kein_bundle(self):
        kaputt = self.home / "kaputt.bundle"
        kaputt.write_bytes(b"kein bundle\n")
        self.nein(self.uebernehmen(kaputt, self.kopf), "buendel_ungueltig")

    def test_basis_fehlt_im_produkt(self):
        fremd = self.home / "fremd"
        repo_anlegen(fremd, "x.py", "x\n")
        (fremd / "y.py").write_text("y\n", encoding="utf-8")
        git(fremd, "add", "y.py")
        git(fremd, "commit", "-q", "-m", "zwei")
        datei = self.home / "fremd.bundle"
        git(fremd, "bundle", "create", "-q", str(datei), "HEAD", "^HEAD~1")
        self.nein(self.uebernehmen(datei, git(fremd, "rev-parse", "HEAD")), "buendel_ungueltig")
        self.assertEqual(git(self.repo, "for-each-ref", "refs/buendel/"), "")

    def test_kopf_abweichend(self):
        self.nein(self.uebernehmen(self.bundle, self.basis), "buendel_kopf_abweichend")
        self.assertEqual(git(self.repo, "for-each-ref", "refs/buendel/"), "")

    def test_zweimal_verweigert(self):
        self.ok(self.uebernehmen(self.bundle, self.kopf))
        self.nein(self.uebernehmen(self.bundle, self.kopf), "buendel_schon_uebernommen")

    def test_nachweis(self):
        self.ok(self.uebernehmen(self.bundle, self.kopf))
        zeilen = [z for z in (kern.laufzeit() / "nachweis.jsonl").read_text(encoding="utf-8").splitlines() if "einspielen.buendel_uebernommen" in z]
        self.assertEqual(len(zeilen), 1)
        self.assertIn(self.kopf, zeilen[0])
