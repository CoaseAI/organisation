"""S-1032 (Z41-k5, K2): laeufe.ausloeser_code. Quelle ist vorgabe.md §K2 (Korrektur (a) bis (h)).
Geschrieben nur in buchung.lauf_buchen; kein Weg bucht leer; info.* allein startet keinen Lauf; eine Nachbestellung auf info.* trägt den echten Code."""
import re
from pathlib import Path

from hilfe import FirmaTest
from test_launcher import LauferTest

import buchung
import bus
import kern
import launcher
import takt

PLATTFORMEN = Path(__file__).resolve().parent.parent
ERGEBNIS = {"is_error": False, "duration_ms": 1, "num_turns": 1, "total_cost_usd": 0.01, "permission_denials": []}


def code_des_laufs(run):
    with kern.lesen() as db:
        return db.execute("SELECT ausloeser_code FROM laeufe WHERE run = ?", (run,)).fetchone()["ausloeser_code"]


class Buchung(FirmaTest):
    def test_spalte_existiert_mit_leerem_standard(self):
        with kern.lesen() as db:
            spalten = {z["name"]: z for z in db.execute("PRAGMA table_info(laeufe)")}
        self.assertIn("ausloeser_code", spalten)
        self.assertEqual(spalten["ausloeser_code"]["notnull"], 1)
        self.assertEqual(spalten["ausloeser_code"]["dflt_value"], "''")

    def test_leerer_code_wird_verweigert(self):
        for leer in ("", "   ", None):
            self.nein(buchung.lauf_buchen("r-leer", "a1-autor-1", "1", "m", ERGEBNIS, ausloeser_code=leer), "pflichtfeld_leer:ausloeser_code")
        self.nein(buchung.lauf_buchen("r-ohne", "a1-autor-1", "1", "m", ERGEBNIS), "pflichtfeld_leer:ausloeser_code")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM laeufe").fetchone()[0], 0)

    def test_code_wird_geschrieben(self):
        self.ok(buchung.lauf_buchen("r-1", "a1-autor-1", "1", "m", ERGEBNIS, ausloeser_code="auftrag_an"))
        self.assertEqual(code_des_laufs("r-1"), "auftrag_an")

    def test_jede_aufrufstelle_gibt_einen_code_mit(self):
        """Alle Aufrufe von buchung.lauf_buchen in der Plattform (außer Tests) nennen ausloeser_code: aufraeumen, lauf (zweimal), Sitzung, Modellprobe,
        Sandboxmessung (S-1461)."""
        quelle = (PLATTFORMEN / "launcher.py").read_text(encoding="utf-8")
        aufrufe = [m.start() for m in re.finditer(r"buchung\.lauf_buchen\(", quelle)]
        self.assertEqual(len(aufrufe), 6)
        for start in aufrufe:
            self.assertIn("ausloeser_code=", quelle[start:start + 700])
        for datei in PLATTFORMEN.glob("*.py"):
            if datei.name not in ("launcher.py", "buchung.py"):
                self.assertNotIn("buchung.lauf_buchen(", datei.read_text(encoding="utf-8"), datei.name)


class Takt(FirmaTest):
    def nachricht(self, code):
        self.vorgaenge()
        with self.als("a1-autor-1"):
            return self.ok(bus.code_senden("a1-po", code, "V-1"))["id"]

    def test_eingang_mit_auftrag_an_traegt_auftrag_an(self):
        with kern.transaktion() as db:
            kennung = bus.auftrag_an(db, "mensch:gruender", "a1-po", "Bitte prüfen.")["id"]
        self.assertEqual(takt._ausloeser_code({"art": "eingang", "zustand": kennung}), "auftrag_an")

    def test_nachbestellung_auf_info_traegt_den_echten_code(self):
        kennung = self.nachricht("info.share")
        self.assertEqual(takt._ausloeser_code({"art": "nachbestellung", "zustand": kennung}), "info.share")

    def test_arbeit_ohne_nachricht_traegt_takt_art(self):
        self.assertEqual(takt._ausloeser_code({"art": "stichtag", "zustand": "S-1"}), "takt.stichtag")
        self.assertEqual(takt._ausloeser_code({"art": "retry", "zustand": ""}), "takt.retry")
        self.assertEqual(takt._ausloeser_code({"art": "eingang", "zustand": "N-gibt-es-nicht"}), "takt.eingang")

    def test_info_allein_startet_keinen_lauf(self):
        kennung = self.nachricht("info.share")
        with kern.lesen() as db:
            self.assertEqual(bus.weckende(db, [kennung]), [])
        with kern.transaktion() as db:
            self.assertEqual(takt._ohne_kenntnis(db, [{"art": "eingang", "zustand": kennung}]), [])


class Launcher(LauferTest):
    def test_lauf_nimmt_den_code_des_aufrufers(self):
        self.budget()
        daten = self.ok(launcher.lauf("a1-autor-1", "Tu etwas", ausloeser="task.assign"))
        self.assertEqual(code_des_laufs(daten["run"]), "task.assign")
        self.assertEqual(self.letzter("launcher.lauf")["daten"]["ausloeser_code"], "task.assign")

    def test_lauf_ohne_code_faellt_auf_hand_zurueck_nie_auf_leer(self):
        self.budget()
        daten = self.ok(launcher.lauf("a1-autor-1", "Tu etwas"))
        self.assertEqual(code_des_laufs(daten["run"]), "hand.ohne_weg")
