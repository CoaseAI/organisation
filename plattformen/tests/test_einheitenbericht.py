"""F-63, Story S-165: Einheitenbericht als Verdichtung der Teams (Summe nachgerechnet) und `./firma kette <Z-n oder S-n>` (lesend, ≥ 3 Ereignisse)."""
from unittest import mock

from test_cli import CliTest

import dashboard
import kern
import kette


def _buchung(db, nr, run, team, usd, einheit="O", story="S-900", ziel="Z-900"):
    db.execute("INSERT INTO buchungen VALUES (?, ?, 'a', ?, ?, ?, ?, '', 'betrieb', 'm', 0, 0, 0, 0, ?, ?)",
               (f"B-{nr}", run, team, einheit, story, ziel, usd, kern.jetzt_iso()))


class Einheitensumme(CliTest):
    def test_summe_ist_teams_plus_zeile_ohne_team(self):
        with kern.transaktion() as db:
            _buchung(db, 1, "L-1", "O1", 0.25)
            _buchung(db, 2, "L-2", "O1", 0.5)
            _buchung(db, 3, "L-3", "O2", 1.0)
            _buchung(db, 4, "L-4", "", 0.125)  # Tandem, ohne Team
            _buchung(db, 5, "L-5", "Q1", 9.0, einheit="Q")  # andere Einheit zählt nicht
        text = dashboard.einheit("O")
        self.assertIn("Summe der Einheit (Verdichtung der Teams)", text)
        self.assertIn("ohne Team (Tandem) 0.1250 + O1 0.7500 + O2 1.0000 = 1.8750 USD", text)
        self.assertIn("Abweichung 0.000000 USD", text)
        self.assertIn("Schwelle", text)
        self.assertIn("eingehalten", text)
        self.assertIn(f"Akteur: {dashboard.EINHEIT_WER}", text)

    def test_akteur_auch_wenn_schwelle_eingehalten(self):
        s = dashboard.einheit_summe([{"team": "A", "usd": 1.0, "laeufe": 1}], 1.0, 1)
        self.assertTrue(s["stimmt"])
        text = dashboard._einheit_summe_text(s)
        self.assertIn("eingehalten", text)
        self.assertIn(dashboard.EINHEIT_WER, text)

    def test_rechnung_direkt(self):
        s = dashboard.einheit_summe([{"team": "A", "usd": 1.5, "laeufe": 2}, {"team": "", "usd": 0.5, "laeufe": 1}], 2.0, 3)
        self.assertEqual(s["usd"], 2.0)
        self.assertEqual(s["laeufe"], 3)
        self.assertTrue(s["stimmt"])
        self.assertIn(dashboard.OHNE_TEAM, s["rechnung"])

    def test_abweichung_wird_gezeigt_mit_akteur(self):
        s = dashboard.einheit_summe([{"team": "A", "usd": 1.0, "laeufe": 1}], 1.5, 1)
        self.assertFalse(s["stimmt"])
        text = dashboard._einheit_summe_text(s)
        self.assertIn("ÜBERSCHRITTEN", text)
        self.assertIn(dashboard.EINHEIT_WER, text)


def _e(seq, art, daten=None, lauf=""):
    return {"v": 2, "seq": seq, "ts": f"2026-11-16T10:0{seq}:00+00:00", "art": art, "ergebnis": "DECIDED", "agent": "o1-modell-mandate-1", "art_akteur": "agent",
            "fuer": "", "herkunft": "lauf", "beleg": "lauf", "daten": daten or {}, "wie": {"prozess": "mcp", "werkzeug": art, "aufruf": f"c{seq}", **({"lauf": lauf} if lauf else {})}}


class KetteSicht(CliTest):
    def setUp(self):
        super().setUp()
        with kern.transaktion() as db:
            db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, kosten_usd, "
                       "is_error, permission_denials, art, modell_grund) VALUES ('L-77', 'o1-modell-mandate-1', 'i', 'm', 'v', 'S-165', '', 'Z-24', 'betrieb', 'O', 'O1', "
                       "'', '', 0, 0, 0.0, 0, '[]', '', '')")
        self.kette = [
            _e(1, "backlog.ziehen", {"id": "S-165"}),
            _e(2, "backlog.fremd", {"id": "S-999"}),
            _e(3, "launcher.lauf", {}, lauf="L-77"),
            _e(4, "backlog.bericht", {"eintrag": "S-165", "fertig": True}),
        ]

    def test_story_mit_drei_und_mehr_ereignissen_in_zeitlicher_folge(self):
        with kern.lesen() as db:
            text = kette.bericht("S-165", self.kette, db)
        zeilen = [z for z in text.splitlines() if z[:1].isdigit()]
        self.assertEqual([z.split(" | ")[0] for z in zeilen], ["1", "3", "4"])  # Daten und Lauf, nicht S-999
        self.assertIn("3 Einträge", text)
        for teil in ("wer o1-modell-mandate-1", "was backlog.ziehen DECIDED S-165", "wie prozess mcp", "2026-11-16T10:01"):
            self.assertIn(teil, text)
        self.assertIn("Zuordnung:", text)  # die Regel steht in der Ausgabe
        self.assertIn("laeufe.story", text)

    def test_ziel_nimmt_lauf_ueber_laeufe_ziel(self):
        with kern.lesen() as db:
            text = kette.bericht("Z-24", self.kette, db)
        zeilen = [z for z in text.splitlines() if z[:1].isdigit()]
        self.assertEqual([z.split(" | ")[0] for z in zeilen], ["3"])  # nur der Lauf L-77 (laeufe.ziel); keine Story im Ziel

    def test_ungueltige_kennung(self):
        with kern.lesen() as db:
            with self.assertRaises(kern.Verweigert) as ctx:
                kette.bericht("X-1", self.kette, db)
        self.assertEqual(ctx.exception.grund, "kennung_ungueltig")

    def test_cli_lesend_ohne_schreiben(self):
        with mock.patch.object(kern, "nachweise_lesen", return_value=self.kette):
            code, text = self.rufe("kette", "S-165")
        self.assertEqual(code, 0, text)
        self.assertIn("backlog.bericht", text)
        code, text = self.rufe("kette", "nix")
        self.assertEqual(code, 1)
        self.assertIn("REFUSED kennung_ungueltig", text)
