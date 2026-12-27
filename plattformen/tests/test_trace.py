"""S-400 (G-56): Jede Nachricht trägt Trace-ID und antwort_auf; `bus.trace_lesen` und `./firma trace` lesen die Kette."""
import argparse
import contextlib
import contextvars
import io
import json
import os
import sys
from unittest import mock

from hilfe import FirmaTest

import bus
import cli
import kern
import pruefermodus
import subagent_start


class Trace(FirmaTest):
    def zeilen(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM nachrichten ORDER BY rowid")]

    def test_spalten_und_schritt_da(self):
        with kern.lesen() as db:
            spalten = {z["name"] for z in db.execute("PRAGMA table_info(nachrichten)")}
            schritte = {z["name"] for z in db.execute("SELECT name FROM migrationen")}
        self.assertLessEqual({"trace_id", "antwort_auf"}, spalten)
        self.assertIn("008_nachrichten_trace", schritte)

    def test_jede_nachricht_traegt_trace_id_und_kette(self):
        self.vorgaenge()
        with self.als("a1-autor-1"):
            erste = self.ok(bus.code_senden("a1-po", "info.share", "V-1"))["id"]
        with self.als("a1-po"):
            self.ok(bus.erledigen(erste, "delegate.task.done"))
            zweite = self.ok(bus.code_senden("a1-autor-1", "info.share", "V-1"))["id"]
        with self.als("a1-autor-1"):
            dritte = self.ok(bus.code_senden("a1-po", "info.request.clarification", "V-1"))["id"]
            self.ok(bus.code_senden("a1-po", "info.share", "V-2"))
        zeilen = {z["id"]: z for z in self.zeilen()}
        self.assertEqual(zeilen[erste]["trace_id"], "TR-" + erste)
        self.assertEqual(zeilen[erste]["antwort_auf"], "", "Wurzel")
        self.assertEqual(zeilen[zweite]["trace_id"], "TR-" + erste, "Spur wird geerbt")
        self.assertEqual(zeilen[zweite]["antwort_auf"], erste)
        self.assertEqual(zeilen[dritte]["antwort_auf"], zweite)
        self.assertEqual(sum(1 for z in zeilen.values() if not z["trace_id"]), 0, "0 Nachrichten ohne Trace-ID")
        self.assertNotEqual([z for z in zeilen.values() if z["vorgang"] == "V-2"][0]["trace_id"], "TR-" + erste)
        with kern.lesen() as db:
            kette = bus.trace_lesen(db, "TR-" + erste)
            self.assertEqual([z["id"] for z in kette], [erste, zweite, dritte])
            self.assertEqual([z["id"] for z in bus.trace_lesen(db, "V-1")], [erste, zweite, dritte])
            self.assertEqual(bus.trace_lesen(db, "TR-gibt-es-nicht"), [])

    def test_plattform_und_mitteilung_tragen_spur(self):
        with kern.transaktion() as db:
            a = bus.systemnachricht(db, "plattform", "a1-po", "info.share", "V-9")
            b = bus.mitteilung(db, "plattform", "a1-po", "info.share", "V-9")
        zeilen = {z["id"]: z for z in self.zeilen()}
        self.assertEqual(zeilen[a]["trace_id"], "TR-" + a)
        self.assertEqual((zeilen[b]["trace_id"], zeilen[b]["antwort_auf"]), ("TR-" + a, a))

    def test_negativ_ohne_trace_id_verweigert(self):
        for leer in ("", "  ", 0):
            with self.subTest(leer=leer):
                with self.assertRaises(kern.Verweigert) as r:
                    with kern.transaktion() as db:
                        bus._einfuegen(db, "a1-autor-1", "a1-po", "info.share", "auto", "V-3", trace_id=leer)
                self.assertIn("trace_id_fehlt", str(r.exception))
        self.assertEqual(self.zeilen(), [], "nichts geschrieben")

    def uebergabe(self, lauf, subagent):
        """Stub der Übergabe an einen Subagenten: der echte SubagentStart-Hook in einem Lauf des Launchers, ohne Modell."""
        (kern.laufzeit() / "laeufe" / lauf).mkdir(parents=True, exist_ok=True)
        eingabe = io.StringIO(json.dumps({"hook_event_name": "SubagentStart", "agent_type": "Explore", "agent_id": subagent}))
        with self.als("a1-autor-1"), mock.patch.dict(os.environ, {"COASE_RUN": lauf}), mock.patch.object(sys, "stdin", eingabe), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(contextvars.copy_context().run(subagent_start.main), 0)

    def luecken(self):
        with kern.lesen() as db:
            subagenten = kern.zeilen(db.execute("SELECT * FROM subagent_laeufe ORDER BY rowid"))
        return [(z["lauf"], z["subagent"]) for z in pruefermodus.uebergaben_ohne_code(subagenten, self.zeilen())]

    def test_t53_uebergabe_an_subagenten_ohne_code_ist_eine_luecke_im_trace(self):
        """T-53 (P5, Trace, I-16, A-k16): Übergabe an einen Subagenten ohne Code; die Lücke im Trace wird erkannt."""
        self.assertEqual(self.luecken(), [], "ohne Übergabe keine Lücke")
        self.uebergabe("L-5", "s1")
        self.assertEqual(self.zeilen(), [], "die Übergabe schreibt keine Nachricht")
        self.assertEqual(self.luecken(), [("L-5", "s1")])
        # Gegenprobe: Eine Übergabe mit Code und Trace-ID in ihrem Vorgang ist gedeckt, die andere bleibt als Lücke stehen.
        self.uebergabe("L-5", "s2")
        with kern.transaktion() as db:
            bus.systemnachricht(db, "plattform", "a1-po", "info.share", pruefermodus.vorgang_subagent("L-5", "s2"))
        self.assertEqual(self.luecken(), [("L-5", "s1")])
        nachricht = self.zeilen()[0]
        for feld in ("code", "trace_id"):  # ohne Code oder ohne Trace-ID deckt die Nachricht nichts
            with self.subTest(ohne=feld):
                self.assertEqual(len(pruefermodus.uebergaben_ohne_code([{"lauf": "L-5", "subagent": "s2"}], [{**nachricht, feld: ""}])), 1)

    def test_t77_antwort_ohne_antwort_auf_wird_verweigert(self):
        """T-77 (P5, Trace, I-16, A-k16): Eine Antwort ohne `antwort_auf` wird verweigert, nichts wird geschrieben."""
        with kern.transaktion() as db:
            erste = bus._einfuegen(db, "a1-autor-1", "a1-po", "info.share", "auto", "V-7", antwort_auf="")  # Wurzel: keine Antwort
        for leer in ("", "  ", 0):
            with self.subTest(leer=leer):
                with self.assertRaises(kern.Verweigert) as r:
                    with kern.transaktion() as db:
                        bus._einfuegen(db, "a1-po", "a1-autor-1", "info.share", "auto", "V-7", antwort_auf=leer)
                self.assertEqual(r.exception.grund, "antwort_auf_fehlt")
        self.assertEqual([z["id"] for z in self.zeilen()], [erste], "nichts geschrieben")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten_journal").fetchone()[0], 1, "auch kein Journaleintrag")
        with kern.transaktion() as db:
            zweite = bus._einfuegen(db, "a1-po", "a1-autor-1", "info.share", "auto", "V-7", antwort_auf=erste)
        self.assertEqual({z["id"]: z["antwort_auf"] for z in self.zeilen()}, {erste: "", zweite: erste})

    def test_cli_trace(self):
        self.vorgaenge()
        with self.als("a1-autor-1"):
            erste = self.ok(bus.code_senden("a1-po", "info.share", "V-1"))["id"]
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            self.assertEqual(cli.trace(argparse.Namespace(kennung="TR-" + erste)), 0)
        self.assertIn(erste, aus.getvalue())
        self.assertIn("1 Nachrichten", aus.getvalue())
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            self.assertEqual(cli.trace(argparse.Namespace(kennung="TR-nix")), 1)
        self.assertIn("REFUSED trace_unbekannt", aus.getvalue())
