"""S-1743 (N3, OPL-540): Als fremd prüft die Zustimmung nur Stories, deren Stand nicht schon im laufenden Gerüst steckt. Basisklasse und Hilfen aus
`test_zustimmung.py`.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie `test_zustimmung.py`.
"""
import inspect
import os
import shutil
from unittest import mock

from test_zustimmung import GIT_ICH, ZustimmungTest

import zustimmung

FREMD = {"team": "A1", "abnehmer": "a1-po", "ersteller": "a1-po", "ut": "a1-autor-1"}


class NurNeueStaende(ZustimmungTest):
    def fremde_story(self):
        """Eine Story von A1 an einem Mandat: als neue fremde Story unzulässig (gesperrte Pfade)."""
        return self.version({"mandates/a1.md": "# von A1\n"}, version=None, **FREMD)

    def geruest_zieht_nach(self, commit):
        """Das laufende Gerüst steht danach auf `commit` aus dem Produkt, wie nach einem Update."""
        self.git(self.geruest, "fetch", "--quiet", str(self.repo), "main")
        self.git(self.geruest, "reset", "--quiet", "--hard", commit)

    def kopf(self):
        """Die Version selbst: eine Story von O1 auf dem Stand davor."""
        return self.version({"plattformen/README.md": "# O1\n"}, frisch=False)

    def zugestimmt(self, commit):
        self.assertEqual(self.ok(self.zustimmen(commit))["ergebnis"], "zugestimmt")

    def gesperrt(self, commit, story="S-1"):
        daten = self.nein(self.zustimmen(commit), "version_mit_fremder_story")["daten"]
        self.assertEqual(daten["stories"], [story])

    # k1

    def test_fremde_story_im_laufenden_geruest_sperrt_nicht(self):
        self.geruest_zieht_nach(self.fremde_story())
        self.zugestimmt(self.kopf())

    def test_dieselbe_fremde_story_neu_sperrt(self):
        self.fremde_story()
        self.gesperrt(self.kopf())

    def test_neue_fremde_story_nach_dem_laufenden_stand_sperrt(self):
        self.geruest_zieht_nach(self.fremde_story())
        self.version({"mandates/a1.md": "# noch einmal A1\n"}, version=None, frisch=False, **FREMD)
        self.gesperrt(self.kopf(), story="S-2")

    # k2

    def test_stand_nicht_bestimmbar_prueft_alles(self):
        """Gegenfall: test_fremde_story_im_laufenden_geruest_sperrt_nicht."""
        self.geruest_zieht_nach(self.fremde_story())
        commit = self.kopf()
        shutil.rmtree(self.geruest / ".git")
        self.gesperrt(commit)

    def test_stand_nicht_im_verlauf_der_version_prueft_alles(self):
        """Das Gerüst enthält die fremde Story, hat aber einen Commit, den die Version nicht kennt."""
        self.geruest_zieht_nach(self.fremde_story())
        commit = self.kopf()
        self.git(self.geruest, *GIT_ICH, "commit", "--quiet", "--allow-empty", "-m", "nur im Gerüst")
        self.git(self.repo, "fetch", "--quiet", str(self.geruest), "HEAD:refs/geruest/kopf")  # das Produkt kennt den Commit, der Verlauf der Version nicht
        self.gesperrt(commit)
        self.git(self.geruest, "reset", "--quiet", "--hard", "HEAD~1")  # Gegenfall
        self.zugestimmt(commit)

    def test_stand_nie_aus_angaben_des_aufrufers(self):
        """Kein Parameter nennt den Stand, und GIT_DIR des Aufrufers lenkt das Lesen nicht auf das Produkt um, dessen HEAD die fremde Story enthält."""
        self.assertEqual(list(inspect.signature(zustimmung.zustimmen).parameters), ["version", "begruendung", "auftrag"])
        fremd = self.fremde_story()
        commit = self.kopf()
        with mock.patch.dict(os.environ, {"GIT_DIR": str(self.repo / ".git")}):
            self.gesperrt(commit)
        self.geruest_zieht_nach(fremd)  # Gegenfall: Nur das Gerüst selbst ändert den Stand.
        self.zugestimmt(commit)

    # k3

    def test_eigene_aenderung_im_laufenden_geruest_bleibt_verweigert(self):
        self.geruest_zieht_nach(self.version({"mandates/a1.md": "# a\n"}, version=None, ut="unternehmensarchitekt"))
        self.nein(self.zustimmen(self.kopf()), "eigene_aenderung")

    def test_eigene_aenderung_in_fremder_story_im_laufenden_geruest_bleibt_verweigert(self):
        self.geruest_zieht_nach(self.version({"mandates/a1.md": "# a\n"}, version=None, **{**FREMD, "ut": "unternehmensarchitekt"}))
        self.nein(self.zustimmen(self.kopf()), "eigene_aenderung")

    def test_fremder_autor_im_laufenden_geruest_kommt_durch(self):
        self.geruest_zieht_nach(self.version({"mandates/a1.md": "# a\n"}, version=None))
        self.zugestimmt(self.kopf())
