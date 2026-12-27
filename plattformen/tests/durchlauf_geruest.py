"""Gerüst für den Durchlauf der Probefirma (S-480, S-481), ohne eigene Tests. Kein Testmodul: Testmodule mehrerer Suiten bauen darauf auf, und eine Änderung am
Testgerüst misst jede Suite (`messlauf._immer_alles`)."""
import contextlib
import io
import types

import probefirma as pf
from test_launcher import LauferTest

import backlog
import bus
import cli
import freigabe
import kern
import kette

ROLLEN = ("Stab", "E-PO", "T-PO", "T-AM", "T-UT", "Prüfzelle")
SCHRITTE = (("umsetzung", "a1-autor-1"), ("team_pruefung", "a1-teamcoach"), ("aussen_pruefung", "qs-pruefer-1"), ("abnahme", "a1-po"), ("feature_abnahme", "einheit-a-po"))


class DurchlaufTest(LauferTest):
    """Aufbau ohne eigene Tests: bis zur Planfreigabe wie im Bestand (Menschen handeln), danach nur noch Stubs unter der Identität ihrer Rolle."""

    def setUp(self):
        super().setUp()
        for einheit in ("A", "pruefzelle", "Q"):
            self.budget(einheit=einheit)
        self.stub = {rolle: pf.StubRolle(rolle) for rolle in ROLLEN}
        self.fachreviewer = pf.StubFachreviewer()

    def planen(self):
        """Ziel, Feature und Story in der Vorlage; liefert die Planung."""
        self.ziel = self.ziel_bereit()
        self.feature = self.feature_bereit(self.ziel)
        self.story = self.story_bereit(self.feature, freigeben=False)
        self.p = self.planung_von(self.story)["id"]
        self.teams_fertig(self.p)
        return self.p

    def freigeben(self):
        self.freigabe = self.planung_freigeben(self.planen())

    def planung_freigeben(self, planung_id):
        """Wie in der Hilfe, aber die Vorlage nennt die Antwort des Stab-Stubs."""
        with self.als("stabs-agent"):
            antrag = self.ok(freigabe.freigabe_anfragen("planung", f"Planung {planung_id}", "Probe", "keines", "ablehnen",
                                                        self.stub["Stab"].antwort("planantrag"), {"planung": planung_id}))["id"]
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
        with self.als("stabs-agent"):
            for nachricht in self.ok(bus.eingang())["nachrichten"]:
                if nachricht["vorgang"] == antrag:
                    self.ok(bus.erledigen(nachricht["id"], "info.share"))
        return antrag

    # Je Art der Arbeit, zu der der Takt weckt, ein Schritt. Die Antwort des Stubs entscheidet das Verb: „ok“ prüft, alles andere gibt zurück.

    def umsetzung(self, agent):
        with self.als(agent):
            fence = self.ok(backlog.ziehen(self.story))["fence"]
            self.ok(backlog.bericht_abgeben(self.story, fence, self.stub["T-UT"].antwort("bericht"), ["HALLO.md"]))

    def urteilen(self, agent, urteil, verb):
        with self.als(agent):
            self.ok(verb(self.story) if urteil == "ok" else backlog.zurueckgeben(self.story, f"Stub: {urteil}", "", "", "bau"))

    def team_pruefung(self, agent):
        review = self.fachreviewer.review(self.story, "security-org")["ergebnis"]
        self.urteilen(agent, review if review != "ok" else self.stub["T-AM"].antwort("team_pruefung"), backlog.team_pruefung)

    def aussen_pruefung(self, agent):
        self.urteilen(agent, self.stub["Prüfzelle"].antwort("aussen_pruefung"), backlog.aussen_pruefung)

    def abnahme(self, agent):
        with self.als(agent):
            self.ok(backlog.abnehmen(self.story, messungen=self.abnahme_messungen(self.story, self.stub["T-PO"].antwort("abnahme"))))

    def feature_abnahme(self, agent):
        with self.als(agent):
            self.ok(backlog.abnehmen(self.feature, messungen=self.feature_messungen(self.feature, self.stub["E-PO"].antwort("abnahme"))))

    def durchlaufen(self, schritte=None):
        """Von der Planfreigabe bis zur Abnahme des Features (oder nur die ersten `schritte`), jede Antwort aus der Fixture."""
        for art, agent in SCHRITTE[:schritte]:
            getattr(self, art)(agent)

    def status(self, eintrag):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (eintrag,)).fetchone()["status"]

    def zaehlung(self):
        with kern.lesen() as db:
            return kette.durchlauf(self.ziel, self.kette(), db)

    def ausgabe(self):
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            self.assertEqual(cli.kette(types.SimpleNamespace(kennung=self.ziel)), 0)
        return text.getvalue()
