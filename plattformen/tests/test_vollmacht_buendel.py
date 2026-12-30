"""S-1745 (N5a, E16-21): Der Architekt übernimmt ein Bündel für das Produkt organisation unter seiner Vollmacht, nur bei eingeschaltetem k9-Schalter
`buendel_uebernehmen_architekt`. Ausgeliefert ist er aus. Kriterien k1 bis k5, je mit Gegenfall. Die Klasse der Nachricht wird nirgends festgeschrieben."""
import contextlib
import contextvars
import hashlib
import io
import os
import subprocess
import uuid
from unittest import mock

from test_sicherung import GIT_UMGEBUNG, repo_anlegen

import backlog
import cli
import einspielen
import handlung_weg
import kern
import vollmacht
import zustimmung
import test_vollmacht_zeilen as zeilen  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal

SCHALTER = "buendel_uebernehmen_architekt"
EREIGNIS = "einspielen.buendel_uebernommen"
VOLLMACHT = ("--als", "architekt", "--vollmacht")
GRUND = ("--grund", "Fertiges Bündel wartet")
RUECKNAHME = ("--ruecknahme", "git update-ref -d refs/buendel/kopf")
ANDERE_WEGE = (("--als", "architekt", "--dauerauftrag", "DA-1"),
               ("--als", "architekt", "--chat-klausel", "Übernimm das Bündel", "--chat-zeit", "2026-12-29T10:00:00+00:00", "--chat-sitzung", "c-1"))


def git(repo, *teile):
    return subprocess.run(["git", "-C", str(repo), *teile], capture_output=True, text=True, check=True, env={**os.environ, **GIT_UMGEBUNG}).stdout.strip()


class Basis(zeilen.Basis):
    def setUp(self):
        super().setUp()
        self.repo = self.home / "produkte" / zustimmung.ORG_PRODUKT
        repo_anlegen(self.repo, "code.py", "print(1)\n")
        self.basis = git(self.repo, "rev-parse", "HEAD")
        baum = self.home / "werkstatt" / "S-9" / zustimmung.ORG_PRODUKT
        git(self.repo, "worktree", "add", "-q", "-b", "story/S-9", str(baum))
        git(self.repo, "checkout", "-q", "-b", "vorarbeit")
        (self.repo / "neu.py").write_text("print(2)\n", encoding="utf-8")
        git(self.repo, "add", "neu.py")
        git(self.repo, "commit", "-q", "-m", "vorarbeit")
        self.kopf = git(self.repo, "rev-parse", "HEAD")
        self.bundle = self.home / "vorarbeit.bundle"
        git(self.repo, "bundle", "create", "-q", str(self.bundle), "vorarbeit", f"^{self.basis}")
        git(self.repo, "checkout", "-q", "-")
        git(self.repo, "branch", "-q", "-D", "vorarbeit")

    def schalten(self, an=True):
        with self.als(None):
            funktion = backlog.k9_einschalten_mensch if an else backlog.k9_ausschalten_mensch
            return self.ok(funktion("gruender", SCHALTER, "Fixture: Wort des Gründers"))

    def rufen(self, *zusatz, produkt="", kopf=""):
        ausgabe = io.StringIO()
        argumente = ["buendel", "uebernehmen", str(self.bundle), kopf or self.kopf, *(("--produkt", produkt) if produkt else ()), *zusatz]
        with self.sitzung(), contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, argumente)
        return code, ausgabe.getvalue()

    def refs(self):
        return git(self.repo, "for-each-ref", "refs/buendel/")

    def stand(self):
        return (git(self.repo, "for-each-ref", "refs/heads/"), git(self.repo, "rev-parse", "HEAD"), git(self.repo, "status", "--porcelain"),
                git(self.repo, "worktree", "list", "--porcelain"))

    def abgelehnt(self, grund, *zusatz, **auswahl):
        nachrichten = len(self.meldungen())
        code, text = self.rufen(*zusatz, **auswahl)
        self.assertEqual(code, 1, text)
        self.assertIn(grund, text)
        self.assertEqual(self.refs(), "")
        self.assertEqual(len(self.meldungen()), nachrichten)  # k5-Gegenfall: keine Vollmacht-Nachricht

    def hauptzweig_weiter(self):
        (self.repo / "weiter.py").write_text("print(3)\n", encoding="utf-8")
        git(self.repo, "add", "weiter.py")
        git(self.repo, "commit", "-q", "-m", "weiter")


class K1(Basis):
    def test_uebernimmt_genau_einen_ref(self):
        self.schalten()
        vorher = self.stand()
        code, text = self.rufen(*VOLLMACHT, *GRUND, *RUECKNAHME)
        self.assertEqual(code, 0, text)
        self.assertEqual(git(self.repo, "for-each-ref", "--format=%(refname) %(objectname)", "refs/buendel/"), f"refs/buendel/{self.kopf} {self.kopf}")
        self.assertEqual(self.stand(), vorher)

    def test_grund_fehlt(self):
        self.schalten()
        self.abgelehnt("pflichtfeld_leer:grund", *VOLLMACHT, *RUECKNAHME)

    def test_ruecknahme_fehlt(self):
        self.schalten()
        self.abgelehnt("pflichtfeld_leer:ruecknahme", *VOLLMACHT, *GRUND)

    def test_vollmacht_widerrufen(self):
        self.schalten()
        self.gruender(vollmacht.widerrufen_mensch)
        self.abgelehnt("nur_gruender_terminal", *VOLLMACHT, *GRUND, *RUECKNAHME)

    def test_scheitert_die_nachricht_bleibt_kein_ref(self):
        self.schalten()
        with mock.patch.object(vollmacht, "entscheidung_melden", side_effect=kern.Verweigert("probe_nachricht")):
            self.abgelehnt("probe_nachricht", *VOLLMACHT, *GRUND, *RUECKNAHME)


class K2(Basis):
    def schalterzeilen(self):
        return self.wert("SELECT COUNT(*) FROM k9_schalter WHERE schalter = ?", SCHALTER)

    def test_ausgeliefert_aus(self):
        self.assertIn(SCHALTER, backlog.K9_SCHALTER)
        self.assertEqual(self.schalterzeilen(), 0)
        self.assertFalse(backlog.schalter_an(SCHALTER))
        self.abgelehnt("nur_gruender_terminal", *VOLLMACHT, *GRUND, *RUECKNAHME)

    def test_wieder_ausgeschaltet(self):
        self.schalten()
        self.schalten(an=False)
        self.abgelehnt("nur_gruender_terminal", *VOLLMACHT, *GRUND, *RUECKNAHME)

    def test_kein_weg_des_architekten_und_kein_lauf_stellt_ihn(self):
        befehl = ["k9", "schalten", SCHALTER, "an", "--grund", "Probe"]
        for zusatz in ((*VOLLMACHT, *RUECKNAHME), *ANDERE_WEGE):
            with self.subTest(weg=zusatz[2]):
                ausgabe = io.StringIO()
                with self.sitzung(), contextlib.redirect_stdout(ausgabe):
                    code = contextvars.copy_context().run(cli.main, [*befehl, *zusatz])
                self.assertEqual(code, 1, ausgabe.getvalue())
                self.assertEqual(self.schalterzeilen(), 0)
        for umgebung in ({"COASE_AGENT": "unternehmensarchitekt"}, {"COASE_AGENT": "stabs-agent", "COASE_RUN": "L-1"}):
            with self.subTest(umgebung=umgebung), self.als(None), mock.patch.dict(os.environ, umgebung):
                self.assertEqual(backlog.k9_einschalten_mensch("gruender", SCHALTER, "Probe")["status"], "REFUSED")
                self.assertEqual(self.schalterzeilen(), 0)

    def test_stab_sitzung_stellt_ihn_nicht(self):
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid):
            self.assertEqual(backlog.k9_einschalten_mensch("gruender", SCHALTER, "Probe")["status"], "REFUSED")
        self.assertEqual(self.schalterzeilen(), 0)


class K3(Basis):
    def setUp(self):
        super().setUp()
        self.schalten()

    def test_dauerauftrag_und_wort_im_chat(self):
        for zusatz in ANDERE_WEGE:
            with self.subTest(weg=zusatz[2]):
                self.abgelehnt("nur_gruender_terminal", *zusatz)

    def test_stab_sitzung(self):
        self.assertNotIn("E16-21", handlung_weg.STAB_SITZUNG_JA)
        for agent in ("stabs-agent", "unternehmensarchitekt"):
            with self.subTest(agent=agent):
                sid = self._sitzung(agent)
                with self.drin(agent, sid, f"Ja, übernimm {uuid.uuid4()}"):
                    antwort = einspielen.buendel_uebernehmen_mensch("gruender", str(self.bundle), self.kopf)
                self.assertEqual(antwort["status"], "REFUSED", antwort)
                self.assertEqual(self.refs(), "")

    def test_lauf_der_firma(self):
        for variable, wert in (("COASE_AGENT", "unternehmensarchitekt"), ("COASE_RUN", "L-1")):
            with self.subTest(variable=variable):
                ausgabe = io.StringIO()
                with self.sitzung(), mock.patch.dict(os.environ, {variable: wert}), contextlib.redirect_stdout(ausgabe):
                    code = contextvars.copy_context().run(cli.main, ["buendel", "uebernehmen", str(self.bundle), self.kopf, *VOLLMACHT, *GRUND, *RUECKNAHME])
                self.assertEqual(code, 1, ausgabe.getvalue())
                self.assertEqual(self.refs(), "")


class K4(Basis):
    def setUp(self):
        super().setUp()
        self.schalten()

    def test_nur_das_produkt_organisation(self):
        self.abgelehnt("buendel_nur_organisation", *VOLLMACHT, *GRUND, *RUECKNAHME, produkt="webauftritt")

    def test_kopf_ohne_aktuellen_hauptzweig(self):
        self.hauptzweig_weiter()
        self.abgelehnt("buendel_ohne_hauptzweig", *VOLLMACHT, *GRUND, *RUECKNAHME)

    def test_gruender_uebernimmt_auch_ohne_aktuellen_hauptzweig(self):
        self.hauptzweig_weiter()
        with self.als(None):
            self.ok(einspielen.buendel_uebernehmen_mensch("gruender", str(self.bundle), self.kopf))
        self.assertIn(self.kopf, self.refs())


class K5(Basis):
    def test_eine_nachricht_und_nachweis(self):
        self.schalten()
        nachrichten, eintraege = len(self.meldungen()), len(kern.nachweise_lesen())
        code, text = self.rufen(*VOLLMACHT, *GRUND, *RUECKNAHME)
        self.assertEqual(code, 0, text)
        self.assertEqual(len(self.meldungen()), nachrichten + 1)
        (eintrag,) = [e for e in kern.nachweise_lesen()[eintraege:] if e["art"] == EREIGNIS]
        self.assertEqual((eintrag["agent"], eintrag["ergebnis"], eintrag["auftrag"]["art"]), ("unternehmensarchitekt", "DECIDED", "vollmacht"))
        self.assertEqual(eintrag["daten"]["sha256"], hashlib.sha256(self.bundle.read_bytes()).hexdigest())
