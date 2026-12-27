"""RS-03 (Feature FK-38, Quelle OPL-91, OPL-92; Lücke F7 / e054-10): Verwerfen bricht laufende Messläufe ab.

Die Abbruch-Naht `prueflauf.ABBRUCH.pruefen` erkennt neben „abgelöst“ auch „Story verworfen“; der Lauf endet mit dem vorhandenen Code `STORY_VERWORFEN`,
ohne neuen Zustand und ohne `messlauf.ende` (Grenzen aus Entscheidung 087). Läufe des Takts und Läufe anderer Stories laufen weiter.

Keine echten Prozesse: `prueflauf.commit_pruefen` ist ersetzt. Der Ersatz `_sandbox` macht, was `prueflauf._laufen` im Abfragetakt tut: Er fragt die Naht
(`prueflauf._abgeloest`) und endet bei True als fehler `abgeloest`, sonst grün. Vorher kann er ein Ereignis während des Laufs auslösen (Verwerfen, STOP).

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie `test_messlauf_takt.py`.
"""
from unittest import mock

from test_messlauf import GRUEN, MessTest

import kern
import messlauf
import prueflauf


def _verwerfen(story):
    with kern.transaktion() as db:
        db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (story,))


class VerwerfenBrichtMesslauf(MessTest):
    def _sandbox(self, waehrend=None):
        """Ersatz für `commit_pruefen`; `aufrufe` zählt die Starts, `abgefragt` hält das Ergebnis der Naht fest."""
        self.aufrufe, self.abgefragt = 0, []

        def laufen(*args, **kwargs):
            self.aufrufe += 1
            if waehrend is not None:
                waehrend()
            abbruch = prueflauf._abgeloest()
            self.abgefragt.append(abbruch)
            if abbruch:
                return {"ergebnis": "fehler", "grund": "abgeloest", "ausgabe": "", "dauer_ms": 11, "befund": {}}
            return GRUEN

        return mock.patch.object(prueflauf, "commit_pruefen", side_effect=laufen)

    def _zweite_story(self, story, commit, neue_id="S-990"):
        """Eine weitere Story im selben Team, als Kopie der Zeile von `story`, mit einem offenen Messlauf am selben Commit."""
        zeile = self.eintrag(story)
        zeile["id"] = neue_id
        with kern.transaktion() as db:
            db.execute(f"INSERT INTO eintraege ({', '.join(zeile)}) VALUES ({', '.join('?' * len(zeile))})", tuple(zeile.values()))
        return neue_id, self.offener_lauf(neue_id, commit)

    def test_rs03_verwerfen_beendet_laufenden_messlauf(self):
        """k1: Die Story wird verworfen, während ihr Lauf in der Sandbox läuft. Die Naht meldet den Abbruch, der Lauf endet als fehler `story_verworfen`
        (kein neuer Zustand), ohne `messlauf.ende` und ohne Nachricht; kein Ergebnis über den Commit."""
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-po", story, "unittest"))
        with self._sandbox(lambda: _verwerfen(story)):
            daten = self.ok(messlauf.ausfuehren("ML-1"))
        self.assertEqual(self.aufrufe, 1, "der Lauf hatte schon begonnen")
        self.assertEqual(self.abgefragt, [True], "die Naht erkennt die verworfene Story")
        self.assertEqual((daten["id"], daten["ergebnis"], daten["grund"], daten["dauer_ms"]), ("ML-1", "fehler", messlauf.STORY_VERWORFEN, 11))
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["grund"], zeile["dauer_ms"]), ("fehler", "story_verworfen", 11))
        self.assertIn(zeile["zustand"], messlauf.ZUSTAENDE, "kein neuer Zustand")
        self.assertTrue(zeile["begonnen"] and zeile["beendet"])
        self.assertEqual([e for e in self.kette() if e["art"] == "messlauf.ende"], [], "kein Ende eines Laufs")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE vorgang = ?", (story,)).fetchone()[0], 0, "keine Nachricht")
            self.assertIsNone(messlauf._schon(db, "organisation", commit, "unittest"), "kein Ergebnis über den Commit")
        self.nein(messlauf.ausfuehren("ML-1"), "status_falsch")

    def test_rs03_kette_traegt_story_kennung(self):
        """k1: Der Ketteneintrag `messlauf.story_verworfen` des abgebrochenen Laufs trägt Story, Lauf, Commit und den Zustand davor (laeuft)."""
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-po", story, "unittest"))
        with self._sandbox(lambda: _verwerfen(story)):
            self.ok(messlauf.ausfuehren("ML-1"))
        eintraege = [e for e in self.kette() if e["art"] == "messlauf.story_verworfen"]
        self.assertEqual(len(eintraege), 1)
        daten = eintraege[0]["daten"]
        self.assertEqual((daten["id"], daten["story"], daten["commit"], daten["pruefung"], daten["zustand_vorher"], daten["angefordert_von"]),
                         ("ML-1", story, commit, "unittest", "laeuft", "a1-po"))

    def test_rs03_laeufe_anderer_stories_bleiben(self):
        """k2 (Negativtest): Wird eine Story verworfen, läuft der Lauf einer anderen Story weiter und endet mit seinem Ergebnis; ebenso ein Lauf des Takts
        an der verworfenen Story (Entscheidung 087). Nur der Lauf der verworfenen Story selbst bricht ab (Gegenprobe)."""
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-po", story, "unittest"))
        andere, ml_andere = self._zweite_story(story, commit)
        with self._sandbox(lambda: _verwerfen(story)):
            daten = self.ok(messlauf.ausfuehren(ml_andere))
        self.assertEqual(self.abgefragt, [False], "die Naht fragt nur nach der eigenen Story")
        self.assertEqual(daten["ergebnis"], "gruen")
        self.assertEqual(self.zeile(ml_andere)["zustand"], "gruen")
        self.assertEqual(self.letzter("messlauf.ende")["daten"]["story"], andere)
        # Lauf des Takts mit der verworfenen Story als Trägerin: misst den Hauptzweig und läuft weiter
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET angefordert_von = 'takt' WHERE id = 'ML-1'")
        with self._sandbox(lambda: _verwerfen(story)):
            self.assertEqual(self.ok(messlauf.ausfuehren("ML-1"))["ergebnis"], "gruen")
        self.assertEqual(self.abgefragt, [False])
        self.assertEqual(self.zeile("ML-1")["zustand"], "gruen")
        self.assertEqual([e for e in self.kette() if e["art"] == "messlauf.story_verworfen"], [])
        # Gegenprobe: derselbe Aufbau bricht ab, wenn die eigene Story verworfen wird
        dritte, ml_dritte = self._zweite_story(andere, commit, "S-991")
        with self._sandbox(lambda: _verwerfen(dritte)):
            self.assertEqual(self.ok(messlauf.ausfuehren(ml_dritte))["grund"], messlauf.STORY_VERWORFEN)
        self.assertEqual(self.zeile(ml_andere)["zustand"], "gruen", "der beendete Lauf der anderen Story bleibt")

    def test_rs03_nach_stop_und_start_bleibt_story_verworfen(self):
        """k3: Nach STOP und `firma start` (nachgestellt: STOP-Datei anlegen und entfernen) bleibt es dabei. Eine von STOP zurückgesetzte Anforderung der
        inzwischen verworfenen Story schließt ohne Sandbox (wie `test_verworfene_story_schliesst_ohne_sandbox`); ein abgebrochener Lauf bleibt
        `story_verworfen` und startet nicht neu."""
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-po", story, "unittest"))
        self.ok(self.anfordern("a1-po", story, "org-plattform"))

        def stop():
            kern.stop_pfad().write_text("STOP\n", encoding="utf-8")
            raise kern.Verweigert("stop")

        with self._sandbox(stop):
            self.nein(messlauf.ausfuehren("ML-1"), "stop")
        self.assertEqual(self.zeile("ML-1")["zustand"], "angefordert", "STOP setzt zurück")
        kern.stop_pfad().unlink()  # firma start
        with self._sandbox(lambda: _verwerfen(story)):
            self.assertEqual(self.ok(messlauf.ausfuehren("ML-2"))["grund"], messlauf.STORY_VERWORFEN)
        self.assertEqual((self.zeile("ML-2")["zustand"], self.zeile("ML-2")["grund"]), ("fehler", "story_verworfen"))
        kern.stop_pfad().write_text("STOP\n", encoding="utf-8")
        self.nein(messlauf.ausfuehren("ML-1"), "stop")
        kern.stop_pfad().unlink()  # firma start
        with self._sandbox() as pruefen:
            self.assertEqual(self.gestartet(), [("messlauf:ML-1", "DECIDED", None)])
            self.assertEqual(self.gestartet(), [], "nichts mehr angefordert, der abgebrochene Lauf startet nicht neu")
        pruefen.assert_not_called()
        self.assertEqual([(z, self.zeile(z)["zustand"], self.zeile(z)["grund"]) for z in ("ML-1", "ML-2")],
                         [("ML-1", "fehler", "story_verworfen"), ("ML-2", "fehler", "story_verworfen")])
        self.assertEqual([e["daten"]["zustand_vorher"] for e in self.kette() if e["art"] == "messlauf.story_verworfen"], ["laeuft", "angefordert"])
        self.assertEqual([e for e in self.kette() if e["art"] == "messlauf.ende"], [])
        with kern.lesen() as db:
            self.assertIsNone(messlauf._schon(db, "organisation", commit, "unittest"))
        self.nein(messlauf.ausfuehren("ML-2"), "status_falsch")
