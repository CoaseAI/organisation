"""S-1481 (ADR 173): Ist der fertige Bericht des laufenden Laufs vorgemerkt, verweigert der Guard ScheduleWakeup; sonst entscheidet er wie bisher
(Eintrag 036). Die Vormerkung belegen nur Daten der Plattform."""
import json
import os
import unittest
from contextlib import contextmanager
from unittest import mock

from hilfe import FirmaTest

import backlog
import guard
import kern
import messlauf

AUTOR = "a1-autor-1"
SATZ = "Bericht ist vorgemerkt, beende den Lauf"
LAUF, INSTANZ = "run-test", "I-1481"


class VorgemerktWarten(FirmaTest):
    def setUp(self):
        super().setUp()
        self.story = self.story_bereit()
        with self.lauf():
            self.fence = self.ok(backlog.ziehen(self.story))["fence"]
        self.prozess(self.story)

    @contextmanager
    def lauf(self, agent=AUTOR, instanz=INSTANZ):
        with self.als(agent), mock.patch.dict(os.environ, {"COASE_RUN": LAUF, "COASE_INSTANZ": instanz}):
            yield

    def prozess(self, story):
        ordner = self.home / "laufzeit" / "laeufe" / LAUF
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / "prozess.json").write_text(json.dumps({"run": LAUF, "story": story}), encoding="utf-8")

    def vormerken(self):
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (self.story,)).fetchone()
            messlauf.bericht_vormerken(db, eintrag, AUTOR, self.fence, "fertig", ["commit"], [], [])

    def wecker(self, **eingabe):
        eingabe = eingabe or {"delaySeconds": 600, "prompt": "weiter", "reason": "warten", "noop": True}
        return guard.ausfuehren(json.dumps({"tool_name": "ScheduleWakeup", "tool_input": eingabe, "cwd": str(self.home)}))

    def assert_gesperrt(self, ergebnis):
        code, _, fehler = ergebnis
        self.assertEqual(code, 2, fehler)
        self.assertTrue(fehler.startswith("REFUSED bericht_vorgemerkt"), fehler)
        self.assertIn(SATZ, fehler)

    def assert_erlaubt(self, ergebnis):
        self.assertEqual(ergebnis, (0, "", ""))

    def test_vorgemerkt_sperrt_den_wecker(self):
        self.vormerken()
        with self.lauf():
            self.assert_gesperrt(self.wecker())
            self.assert_gesperrt(self.wecker(stop=True))
        eintrag = self.kette()[-1]
        self.assertEqual((eintrag["art"], eintrag["ergebnis"], eintrag["daten"]["regel"]), ("guard.sperre", "REFUSED", "bericht_vorgemerkt"))

    def test_nicht_vorgemerkt_bleibt_erlaubt(self):
        with self.lauf():
            self.assert_erlaubt(self.wecker())

    def test_freitext_des_agenten_belegt_nichts(self):
        with self.lauf():
            self.assert_erlaubt(self.wecker(delaySeconds=600, prompt=SATZ, reason="bericht vorgemerkt", noop=True))
        self.vormerken()
        with self.lauf():
            self.assert_gesperrt(self.wecker(delaySeconds=600, prompt="nicht vorgemerkt", reason="x", noop=True))

    def test_nur_der_wecker_ist_betroffen(self):
        self.vormerken()
        with self.lauf():
            for name in ("Skill", "CronList", "mcp__backlog__liste"):
                with self.subTest(werkzeug=name):
                    self.assert_erlaubt(guard.ausfuehren(json.dumps({"tool_name": name, "tool_input": {}, "cwd": str(self.home)})))

    def test_story_des_laufs_auch_bei_claim_einer_frueheren_instanz(self):
        self.vormerken()
        with self.lauf(instanz="I-spaeter"):
            self.assert_gesperrt(self.wecker())

    def test_claim_der_instanz_auch_ohne_story_im_lauf(self):
        self.vormerken()
        self.prozess("")
        with self.lauf():
            self.assert_gesperrt(self.wecker())
        with self.lauf(instanz="I-fremd"):
            self.assert_erlaubt(self.wecker())
        with self.lauf(instanz=""):
            self.assert_erlaubt(self.wecker())

    def test_fremde_vormerkung_sperrt_nicht(self):
        self.vormerken()
        with self.lauf(agent="a1-autor-2"):
            self.assert_erlaubt(self.wecker())

    def test_vormerkung_die_nicht_mehr_zum_claim_passt_sperrt_nicht(self):
        self.vormerken()
        for feld, wert in (("fence", self.fence + 1), ("runde", 99), ("status", "zurueck"), ("bericht_fertig", 1), ("claim_agent", "a1-autor-2")):
            alt = self.sql_wert(f"SELECT {feld} FROM eintraege WHERE id = ?", self.story)
            self.sql(f"UPDATE eintraege SET {feld} = ? WHERE id = ?", wert, self.story)
            with self.subTest(feld=feld), self.lauf():
                self.assert_erlaubt(self.wecker())
            self.sql(f"UPDATE eintraege SET {feld} = ? WHERE id = ?", alt, self.story)
        with self.lauf():
            self.assert_gesperrt(self.wecker())

    def test_verworfene_vormerkung_gibt_den_wecker_frei(self):
        self.vormerken()
        with kern.transaktion() as db:
            self.assertTrue(messlauf.vormerkung_loeschen(db, self.story, "test"))
        with self.lauf():
            self.assert_erlaubt(self.wecker())

    def test_ohne_beleg_wie_bisher(self):
        """Ein Lesefehler belegt keine Vormerkung: Es bleibt bei Eintrag 036."""
        self.vormerken()
        with self.lauf(), mock.patch.object(messlauf, "_vormerkung_passt", side_effect=RuntimeError("kaputt")):
            self.assert_erlaubt(self.wecker())

    def test_ohne_lauf_wie_bisher(self):
        self.vormerken()
        with self.als_sitzung(AUTOR):
            self.assert_erlaubt(self.wecker())

    def sql(self, anweisung, *werte):
        with kern.transaktion() as db:
            db.execute(anweisung, werte)

    def sql_wert(self, anweisung, *werte):
        with kern.lesen() as db:
            return db.execute(anweisung, werte).fetchone()[0]


if __name__ == "__main__":
    unittest.main()
