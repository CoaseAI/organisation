"""S-788 (U5): Beobachtungen der Suite org-plattform (test_[a-j]*), die sonst nur Dateien der Mac-Liste machen.

Im Mess-Container laufen diese Dateien nicht. Die Abdeckungsprüfung (`abdeckung_suite.py`) bleibt unverändert; hier macht ein Test je fehlender Beobachtung
genau diese. Alles läuft ohne launchctl, Sandbox und echtes claude.
"""
import contextlib
import io
from unittest import mock

from hilfe import FirmaTest
from test_launcher import LauferTest
from test_zustimmung import ZustimmungTest

import cli
import dashboard
import einspielen
import freigabe
import hr
import integration
import kern
import launcher
import messlauf
import sicherung
import zustimmung


class Zustimmen(ZustimmungTest):
    def test_s788_im_rahmen_mit_nachweis(self):
        self.ok(self.zustimmen(self.version({"mandates/a1.md": "# neu\n"})))
        self.assertEqual(self.letzter("zustimmung.zustimmen")["daten"]["ergebnis"], "zugestimmt")

    def test_s788_ausserhalb_mit_nachweis_und_antrag(self):
        self.nein(self.zustimmen(self.version({"mandates/stabs-agent.md": "# neu\n"})), "ausserhalb_rahmen")
        eintraege = [e for e in self.kette() if e["art"] == "zustimmung.zustimmen" and e["daten"].get("ergebnis") == "ausserhalb"]
        self.assertEqual(len(eintraege), 1)
        self.assertTrue(eintraege[0]["daten"]["freigabe"])


class Menschenwege(FirmaTest):
    def test_s788_uebersicht_der_zustimmungen(self):
        with self.als(None):
            self.ok(zustimmung.uebersicht_mensch())
            self.nein(zustimmung.uebersicht_mensch(grenze=0), "grenze_ungueltig")

    def test_s788_liste_der_messlaeufe(self):
        with self.als(None):
            self.ok(messlauf.liste_mensch())
            self.nein(messlauf.liste_mensch(story="x"), "story_ungueltig")

    def test_s788_freigabedialog(self):
        kennung = self.ok(freigabe.freigabe_anfragen("kosten", "Kurs ändern", "w", "r", "r", "n", gegenstand={"eur_je_usd": 0.9}))["id"]
        self.nein(cli._freigabe_dialog("gruender"), "nur_mensch_im_eigenen_terminal")
        with self.als(None), mock.patch("sys.stdin.isatty", return_value=True), mock.patch("builtins.input", return_value=""), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.ok(cli._freigabe_dialog("gruender"))["entschieden"], [])
        self.assertEqual(self.ok(freigabe.freigabe_status(kennung))["status"], "offen")

    def test_s788_dashboard_ohne_modell(self):
        kern.modell_pfad().unlink()
        self.nein(dashboard.erzeugen(), "kein_modell")

    def test_s788_archiv_fehlt_und_update_nur_mensch(self):
        self.nein(sicherung.archiv_pruefen(str(self.home / "fehlt.tar.gz")), "archiv_fehlt")
        self.nein(sicherung.update(), "nur_mensch_im_eigenen_terminal")


class Einspielen(FirmaTest):
    """Die Nachweisstellen von `einspielen`, ohne den Ablauf mit launchctl (der bleibt in test_einspielen auf dem Mac)."""

    def test_s788_vormerkung_setzen_und_fallen(self):
        with self.als(None):
            eintrag = einspielen._vormerkung_setzen("a" * 40, "gruender", "mensch:gruender")
            self.assertEqual(self.letzter("einspielen.vormerken")["daten"]["ref"], "a" * 40)
            self.assertTrue(einspielen._vormerkung_fallen(eintrag["kennung"], "abbruch", "mensch:gruender"))
        self.assertIsNone(einspielen.vormerkung_lesen())
        self.assertEqual(self.letzter("einspielen.vormerkung_gefallen")["daten"]["grund"], "abbruch")

    def test_s788_notfallpatch_nachweis_nur_auf_dem_commit(self):
        commit = "b" * 40
        angaben = {f: "x" for f in einspielen.NOTFALL_FELDER}
        with mock.patch.object(integration, "_git", return_value=mock.Mock(stdout=commit + "\n")):
            einspielen._notfall_nachweisen("c" * 40, angaben, "mensch:gruender")
            self.assertIsNone(self.letzter(einspielen.NOTFALL_ART))
            einspielen._notfall_nachweisen(commit, angaben, "mensch:gruender")
        self.assertEqual(self.letzter(einspielen.NOTFALL_ART)["daten"]["commit"], commit)


class Launcher(LauferTest):
    def test_s788_lauf_ohne_budget_und_interaktiv_nur_mensch(self):
        self.nein(launcher.lauf("a1-autor-1", "x", topf="weiterentwicklung"), "budget")
        self.nein(launcher.interaktiv("stabs-agent"), "nur_mensch_im_eigenen_terminal")
        self.assertEqual(self.claude.aufrufe(), [])

    def test_s788_modellprobe_bucht_mit_nachweis(self):
        self.assertTrue(self.ok(launcher.modellprobe())["ok"])
        self.assertIsNotNone(self.letzter("launcher.modellprobe"))

    def test_s788_team_anlegen_mit_nachweis(self):
        with self.als(None):
            self.ok(hr.team_anlegen_mensch("gruender", "A2", "A", "Webauftritt", "Mandat", [{"rolle": "Texte", "faehigkeiten": ["texte_en"], "committet": True}]))
        self.assertIsNotNone(self.letzter("hr.team_anlegen"))
