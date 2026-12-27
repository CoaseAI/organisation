"""Patch 0.16.7, W5: `./firma architekt lage`. Eine Firma aus tests/hilfe.py; der Fall AS-65/S-186 (Story wartet auf einen Außenschritt für Gruender)
erscheint unter 2 mit dem Außenschritt als Grund. Nur lesend: keine Zeile in der Kette, keine Datei geändert."""
import contextlib
import io
import json
import os
from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest

import architekt_lage
import aussen
import backlog
import cli
import kern
import launcher


class ArchitektLage(FirmaTest):
    def setUp(self):
        super().setUp()
        self.story, _ = self.story_gezogen()
        with self.als("a1-autor-1"):
            self.schritt = self.ok(aussen.aussenschritt_anlegen("messung", self.story, "Messung mit Netz", "Zahl im Ergebnis", wirkung="keine"))["id"]

    def lage(self, *mehr):
        aus = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(aus):
            code = cli.main(["architekt", "lage", *mehr])
        return code, aus.getvalue()

    def test_story_wartet_auf_aussenschritt_fuer_gruender(self):
        vorher = len(self.kette())
        code, text = self.lage()
        self.assertEqual(code, 0, text)
        abschnitte = [z for z in text.splitlines() if z[:2] in ("1.", "2.", "3.", "4.", "5.", "6.")]
        self.assertEqual([z[:2] for z in abschnitte], ["1.", "2.", "3.", "4.", "5.", "6."], "feste Reihenfolge")
        teil1 = text.split("2. Blockaden")[0]
        teil2 = text.split("2. Blockaden")[1].split("3. Läufe")[0]
        self.assertIn(f"Außenschritt {self.schritt} [messung] zu {self.story}, anfrage, seit ", teil1)
        zeile = next(z for z in teil2.splitlines() if z.strip().startswith(self.story))
        self.assertIn(f"wartet auf Außenschritt {self.schritt} (messung, für gruender, anfrage, seit ", zeile)
        self.assertIn("Takt läuft: nein", text)
        self.assertEqual(len(self.kette()), vorher, "nur lesend: kein Eintrag in der Kette")

    def test_json_mit_signalen(self):
        code, text = self.lage("--json")
        self.assertEqual(code, 0, text)
        d = json.loads(text)
        b = next(x for x in d["blockaden"] if x["story"] == self.story)
        self.assertEqual((b["gruende"], [a["id"] for a in b["aussenschritte"]]), (["wartet_auf_aussenschritt"], [self.schritt]))
        self.assertEqual(d["signale"]["aussenschritte_gruender"], [self.schritt])
        self.assertEqual(d["signale"]["takt_laeuft"], False)
        self.assertEqual(set(d["signale"]), {"freigaben_offen", "aussenschritte_gruender", "ohne_wirkung", "ohne_lauf_ueber_60_min", "messlaeufe_1h",
                                            "prueflaeufe_rot_1h", "lage", "budget_schwellen", "takt_laeuft", "laeufe_verwaist", "wochenbudget_erreicht",
                                            "eingang_architekt_offen", "eingang_architekt_neueste"})  # RS-61a: zwei Signale des Eingangs
        self.assertEqual([p["id"] for p in d["planungen"]], [self.planung_von(self.story)["id"]])
        self.assertTrue(d["version"])

    def test_aktiver_lauf_ist_keine_blockade_und_claim_abgelaufen(self):
        with self.als(None):
            daten = architekt_lage.daten()
        self.assertIn(self.story, [b["story"] for b in daten["blockaden"]])
        lauf = {"run": "run-x", "agent": "a1-autor-1", "story": self.story, "start": kern.jetzt_iso(), "launcher_pid": os.getpid(),
                "launcher_start_genau": launcher.prozess_start(os.getpid())}
        with self.als(None), mock.patch.object(architekt_lage.launcher, "aktive_laeufe", return_value=[lauf]):
            daten = architekt_lage.daten()
        self.assertNotIn(self.story, [b["story"] for b in daten["blockaden"] + daten["ohne_grund"]])
        self.assertEqual([a["run"] for a in daten["laeufe"]], ["run-x"])
        alt = (kern.jetzt() - timedelta(minutes=5)).isoformat(timespec="seconds")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET claim_ablauf = ? WHERE id = ?", (alt, self.story))
        with self.als(None):
            b = next(x for x in architekt_lage.daten()["blockaden"] if x["story"] == self.story)
        self.assertEqual(b["gruende"], ["wartet_auf_aussenschritt", "claim_abgelaufen"])

    def test_runden_halt(self):
        with kern.transaktion() as db:
            grenze = backlog.runden_grenze(db, self.story)
            db.execute("UPDATE eintraege SET status = 'zurueck', runde = ? WHERE id = ?", (grenze + 1, self.story))
        with self.als(None):
            b = next(x for x in architekt_lage.daten()["blockaden"] if x["story"] == self.story)
        self.assertIn("runden_halt", b["gruende"])
        self.assertIn("runden", b["halt"])

    def test_verwaister_lauf_verdeckt_die_blockade_nicht(self):
        """Befund 4 der Prüfung: prozess.json eines abgestürzten Launchers (PID lebt nicht) nimmt die Story nicht aus Abschnitt 2."""
        lauf = {"run": "run-tot", "agent": "a1-autor-1", "story": self.story, "start": kern.jetzt_iso(), "launcher_pid": 2 ** 22 + 7,
                "launcher_start_genau": "weg"}
        with mock.patch.object(architekt_lage.launcher, "aktive_laeufe", return_value=[lauf]):
            with self.als(None):
                daten = architekt_lage.daten()
            code, text = self.lage()
        b = next(x for x in daten["blockaden"] if x["story"] == self.story)
        self.assertEqual((b["gruende"], b["verwaist"]), (["wartet_auf_aussenschritt", "lauf_verwaist"], ["run-tot"]))
        self.assertEqual((daten["laeufe"], [a["run"] for a in daten["laeufe_verwaist"]], daten["signale"]["laeufe_verwaist"]), ([], ["run-tot"], ["run-tot"]))
        self.assertIn("Lauf verwaist (run-tot;", text)
        self.assertIn("Verwaiste Läufe (Launcher lebt nicht): run-tot", text)
        self.assertIn("Aktive Läufe: keine", text)

    def test_ohne_lauf_seit_letztem_start_auch_ohne_ende(self):
        """Befund 14 der Prüfung: Ein Lauf ohne Ende zählt mit seinem Start, nicht mit der letzten Änderung der Story. `laeufe.ende` ist NOT NULL, ohne Ende
        steht ''; die Abfrage nimmt COALESCE trotzdem, damit ein NULL nie auf `geaendert` zurückfällt."""
        start = (kern.jetzt() - timedelta(minutes=7)).isoformat(timespec="seconds")
        alt = (kern.jetzt() - timedelta(days=3)).isoformat(timespec="seconds")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET geaendert = ? WHERE id = ?", (alt, self.story))
        self.lauf_buchen("r-ohne-ende", story=self.story, kosten=0.1)
        with kern.transaktion() as db:
            db.execute("UPDATE laeufe SET start = ?, ende = '' WHERE run = ?", (start, "r-ohne-ende"))
        with self.als(None):
            b = next(x for x in architekt_lage.daten()["blockaden"] if x["story"] == self.story)
        self.assertIn(b["ohne_lauf_min"], (7, 8))

    def test_meldemarke_ist_nicht_ohne_wirkung(self):
        """Befund 15 der Prüfung: Eine Meldemarke (einwand:…) ist ein eigener Grund, nicht „ohne Wirkung“."""
        arbeit, marken = f"umsetzung:a1-autor-1:{self.story}", f"einwand:{self.story}:1"
        with mock.patch.object(architekt_lage.backlog, "gemeldet_aktuell", return_value={arbeit, marken, "budget:A"}):
            with self.als(None):
                daten = architekt_lage.daten()
        b = next(x for x in daten["blockaden"] if x["story"] == self.story)
        self.assertEqual((b["gruende"], b["gemeldet"], b["marken"]), (["wartet_auf_aussenschritt", "ohne_wirkung", "gemeldet"], [arbeit], [marken]))
        self.assertEqual(daten["signale"]["ohne_wirkung"], [self.story])
        with mock.patch.object(architekt_lage.backlog, "gemeldet_aktuell", return_value={marken}):
            with self.als(None):
                daten = architekt_lage.daten()
        self.assertEqual(daten["signale"]["ohne_wirkung"], [])
