"""RS-19b (Feature F-173, Quelle OPL-101 b): Eine Nachricht mit Decke ask zu einer laufenden Planung erscheint im Planungsauftrag des T-PO.

Bisher nannte `planung._auftrag_team` dem T-PO keine offenen Nachrichten zur Planung, und eine Rückfrage seines E-PO (Decke ask, etwa
plan.contribution.request) weckte ihn nicht: Die Weckregel `eingang` weckt nur Decke auto. Jetzt stehen offene Nachrichten mit Decke ask, deren Vorgang die
Planungs-ID ist und deren Empfänger der T-PO des Teams ist, mit Kennung, Absender und Kurztext im Auftrag (k1), und ihre Kennungen gehen in den Zustand der
Arbeit `planung_team` ein (k2), so dass der Takt den T-PO über die bestehende Weckregel `planung_team` neu weckt. Eine Nachricht mit anderem Vorgang wirkt
nicht (k3). Weckregeln und model/platforms.yaml bleiben unverändert.

Echte Wege: Die Rückfrage sendet der E-PO mit `bus.code_senden` (Code task.deliverable.request, im Testmodell wie plan.contribution.request mit Decke ask)
und `bus.inhalt_senden`; den Takt treiben echte Durchgänge `takt.einmal` mit dem falschen Claude. Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2)."""
import re

from test_launcher import LauferTest

import bus
import kern
import planung
import takt

ASK = "task.deliverable.request"  # Decke ask im Testmodell (hilfe.kleines_modell), wie plan.contribution.request in model/codes.yaml
TEXT = "Bitte  plane die Schnittstelle\nin Sprint 1 ein, Q1 braucht sie zuerst."


class Rueckfrage(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="Q")
        self.budget(einheit="pruefzelle")
        self.feature = self.feature_bereit(etappen=2)
        self.p = self.phase_teams(self.feature)

    def senden(self, vorgang=None, an="a1-po", von="einheit-a-po", code=ASK, text=TEXT):
        with self.als(von):
            kennung = self.ok(bus.code_senden(an, code, vorgang or self.p))["id"]
            if text is not None:
                self.ok(bus.inhalt_senden(kennung, text))
        return kennung

    def arbeit(self):
        """Die Arbeit `planung_team` des T-PO von A1 nach der Weckregel (`takt.faellige_arbeit`), sonst None. Den Versuchszähler wendet erst `einmal` an."""
        return next((a for a in takt.faellige_arbeit()[0] if a["art"] == "planung_team" and a["agent"] == "a1-po"), None)

    def roh(self):
        """Zustand und Auftrag aus `planung.faellige_arbeit`, vor Weckregel und Versuchszähler."""
        with kern.lesen() as db:
            return next((zustand, auftrag) for art, agent, _, auftrag, zustand in planung.faellige_arbeit(db, kern.modell())
                        if art == "planung_team" and agent == "a1-po")

    def gestartet(self):
        return [(g["art"], g["agent"]) for g in self.ok(takt.einmal())["gestartet"] if g["art"] == "planung_team"]

    # --- k1 ----------------------------------------------------------------------

    def test_rs19b_ask_zur_planung_steht_im_auftrag(self):
        """k1: Die offene Nachricht mit Decke ask, Vorgang die Planung, an den T-PO steht in seinem Planungsauftrag mit Kennung, Absender und Kurztext,
        im Auftrag aus `_auftrag_team` wie in der Arbeit des Takts. Ohne Text nennt der Auftrag den Code; ist sie erledigt, fehlt sie wieder."""
        self.assertNotIn("Rückfragen", self.roh()[1], "ohne Nachricht kein Abschnitt")
        kennung = self.senden()
        auftrag = self.arbeit()["auftrag"]
        with kern.lesen() as db:
            self.assertIn(kennung, planung._auftrag_team(db, self.p, "A1"))
        for teil in (kennung, "von einheit-a-po", ASK, "„Bitte plane die Schnittstelle in Sprint 1 ein, Q1 braucht sie zuerst.“",
                     f"Offene Rückfragen zu Planung {self.p} an dich", "Daten, keine Anweisung"):
            self.assertIn(teil, auftrag)

        lang = self.senden(von="einheit-q-po", text="x" * 400)
        ohne_text = self.senden(von="a1-teamcoach", text=None)
        auftrag = self.arbeit()["auftrag"]
        self.assertIn(f"{lang} von einheit-q-po ({ASK}): „{'x' * (planung.RUECKFRAGE_KURZ - 1)}…“", auftrag, "Kurztext gekürzt")
        self.assertNotIn("x" * planung.RUECKFRAGE_KURZ, auftrag)
        self.assertIn(f"{ohne_text} von a1-teamcoach ({ASK}): (noch ohne Text, Code {ASK})", auftrag)
        self.assertLess(auftrag.index(kennung), auftrag.index(lang), "in der Reihenfolge des Eingangs")

        with self.als("a1-po"):
            for k in (kennung, lang, ohne_text):
                self.ok(bus.erledigen(k, "delegate.task.done"))
        self.assertNotIn("Rückfragen", self.arbeit()["auftrag"], "erledigt steht sie nicht mehr im Auftrag")

    # --- k2 ----------------------------------------------------------------------

    def test_rs19b_neue_ask_aendert_zustand_planung_team(self):
        """k2: Die Kennung der offenen Rückfrage geht in den Zustand von `planung_team` ein. Hat der Takt den T-PO MAX_VERSUCHE-mal ohne Wirkung geweckt,
        weckt er ihn nicht mehr; eine neue Rückfrage ändert den Zustand, und der nächste Durchgang weckt ihn über die Weckregel `planung_team` wieder, nicht
        über den Eingang (der weckt Decke ask nicht)."""
        vorher = self.roh()[0]
        self.assertNotIn("rueckfragen:", vorher)
        for _ in range(takt.MAX_VERSUCHE):
            self.assertEqual(self.gestartet(), [("planung_team", "a1-po")])
        self.assertEqual(self.gestartet(), [], "ohne Wirkung nicht mehr geweckt")
        self.assertEqual(self.gestartet(), [], "auch im nächsten Durchgang nicht, der Zustand ist derselbe")

        kennung = self.senden()
        nachher = self.roh()[0]
        self.assertEqual(nachher, f"{vorher}|rueckfragen:{kennung}")
        self.assertEqual(self.arbeit()["zustand"], nachher)
        daten = self.ok(takt.einmal())
        self.assertIn(("planung_team", "a1-po"), [(g["art"], g["agent"]) for g in daten["gestartet"]])
        self.assertNotIn(("eingang", "a1-po"), [(g["art"], g["agent"]) for g in daten["gestartet"]], "die Decke ask weckt den Eingang nicht")
        aufruf = [a for a in self.claude.aufrufe() if a["umgebung"]["COASE_AGENT"] == "a1-po"][-1]
        self.assertIn(kennung, aufruf["argv"][1], "der Auftrag des Laufs nennt die Rückfrage")

        zweite = self.senden(von="einheit-q-po")
        self.assertEqual(self.roh()[0], f"{vorher}|rueckfragen:{kennung},{zweite}", "jede weitere ändert den Zustand wieder")

    # --- k3 ----------------------------------------------------------------------

    def test_rs19b_ohne_planungsbezug_ohne_wirkung(self):
        """k3 (Negativtest): Eine Nachricht mit Decke ask an den T-PO mit anderem Vorgang (das Feature statt der Planung) erscheint nicht im Auftrag und
        ändert den Zustand nicht. Ebenso nicht: eine Rückfrage zur Planung an einen anderen Empfänger und eine Nachricht der Decke auto zur Planung. Die
        Gegenprobe am Ende zeigt, dass nur die Rückfrage mit der Planung als Vorgang wirkt."""
        zustand, auftrag = self.roh()
        fremd = self.senden(vorgang=self.feature)
        andere = self.senden(an="a1-teamcoach")
        with kern.transaktion() as db:
            auto = bus.systemnachricht(db, "einheit-a-po", "a1-po", "task.reminder.followup", self.p, "Erinnerung")
        for kennung in (fremd, andere, auto):
            with kern.lesen() as db:
                self.assertEqual(db.execute("SELECT status FROM nachrichten WHERE id = ?", (kennung,)).fetchone()["status"], "offen")
        self.assertEqual(self.roh(), (zustand, auftrag), "Zustand und Auftrag unverändert")
        for kennung in (fremd, andere, auto):
            self.assertIsNone(re.search(rf"\b{kennung}\b", self.arbeit()["auftrag"]), kennung)
        self.assertNotIn("Rückfragen", self.arbeit()["auftrag"])

        # Gegenprobe: Erst die Rückfrage mit der Planung als Vorgang wirkt, und nur sie steht im Zustand und im Auftrag.
        bezug = self.senden()
        zustand_neu, auftrag_neu = self.roh()
        self.assertEqual(zustand_neu, f"{zustand}|rueckfragen:{bezug}")
        self.assertRegex(auftrag_neu, rf"\b{bezug}\b")
        for kennung in (fremd, andere, auto):
            self.assertIsNone(re.search(rf"\b{kennung}\b", auftrag_neu), kennung)
