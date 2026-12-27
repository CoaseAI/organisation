"""S-408 (A-k23 Teil 4, T-93): Eine Handlung an einer Story ohne gültigen Claim wird verweigert (`nur_mit_claim`).
Ohne Claim heißt: nie gezogen, Claim abgelaufen oder ein anderer T-UT hält ihn. Geprüft werden die Handlungen, die einen Claim verlangen:
Außenschritt anlegen (nur_mit_claim), Arbeitsbaum, Bericht (kein_claim, nicht_dein_claim, claim_abgelaufen) und Messlauf (nur_mit_claim, in test_messlauf)."""
import os
import subprocess
from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest

import aussen
import backlog
import kern


class NurMitClaim(FirmaTest):
    def setUp(self):
        super().setUp()
        repo = kern.home() / "produkte" / "werk"
        repo.mkdir(parents=True)
        leer = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for befehl in (["init", "-q", "-b", "main"], ["config", "user.name", "Firma"], ["config", "user.email", "firma@example.invalid"],
                       ["commit", "-q", "--allow-empty", "-m", "start"]):
            subprocess.run(["git", "-C", str(repo), *befehl], check=True, env=leer)

    def eintrag(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone())

    def anlegen(self, agent, bezug):
        with self.als(agent):
            return aussen.aussenschritt_anlegen("werkzeug", bezug, "Zweck nur_mit_claim", "Ergebnis nur_mit_claim", "", wirkung="keine")

    def keine_aussenschritte(self):
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM aussenschritte").fetchone()[0], 0)

    def test_nie_gezogen(self):
        story = self.story_bereit()
        self.nein(self.anlegen("a1-autor-1", story), "nur_mit_claim")
        with self.als("a1-autor-1"):
            self.nein(backlog.arbeitsbaum_anlegen(story, 1, "werk"), "kein_claim")
            self.nein(backlog.bericht_abgeben(story, 1, "fertig", ["x"]), "status_falsch")
        self.keine_aussenschritte()

    def test_anderer_ut_haelt_den_claim(self):
        story, fence = self.story_gezogen("a1-autor-1")
        self.nein(self.anlegen("a1-autor-2", story), "nur_mit_claim")
        with self.als("a1-autor-2"):
            self.nein(backlog.arbeitsbaum_anlegen(story, fence, "werk"), "kein_claim")
            self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["x"]), "nicht_dein_claim")
        self.keine_aussenschritte()

    def test_claim_abgelaufen(self):
        story, fence = self.story_gezogen("a1-autor-1")
        ablauf = kern.zeit_lesen(self.eintrag(story)["claim_ablauf"])
        with mock.patch.object(kern, "jetzt", return_value=ablauf + timedelta(minutes=1)):
            self.nein(self.anlegen("a1-autor-1", story), "nur_mit_claim")
            with self.als("a1-autor-1"):
                self.nein(backlog.arbeitsbaum_anlegen(story, fence, "werk"), "claim_abgelaufen")
                self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["x"]), "claim_abgelaufen")
        self.keine_aussenschritte()

    def test_mit_claim_geht_es(self):
        story, _ = self.story_gezogen("a1-autor-1")
        self.ok(self.anlegen("a1-autor-1", story))
