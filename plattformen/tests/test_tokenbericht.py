"""0.15.0, Baustein d (Spec D6, Variante B): Lieferdatei des Architekten und das Skript `token_bericht.py`. Nur synthetische Protokolle, nie echte."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import austausch
import dashboard
import kern
import tokenbericht

SKRIPT = PLATTFORMEN_ORDNER.parent / "operator" / "skills" / "coase-architect" / "scripts" / "token_bericht.py"
TAG = "2026-11-14"


def lieferung(**anders):
    return {"tag": TAG, "quelle": "Probe", "sitzungen": 1, "input": 5, "output": 6, "cache_read": 7, "cache_creation": 8, "usd_aequivalent": None,
            "erzeugt_von": "token_bericht.py", "erzeugt": "2026-11-15T01:00:00+00:00", **anders}


class Lieferdatei(FirmaTest):
    def ablegen(self, daten, name=f"{TAG}.json"):
        ordner = tokenbericht.liefer_ordner()
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / name).write_text(daten if isinstance(daten, str) else json.dumps(daten), encoding="utf-8")
        return ordner / name

    def test_fehlt_ist_nicht_geliefert_nie_null(self):
        self.assertEqual(tokenbericht.architekt_lieferung(TAG), {"status": "nicht_geliefert", "grund": "fehlt"})
        text = tokenbericht.architekt_text(TAG)
        self.assertEqual(text, "nicht geliefert (fehlt)")
        self.assertNotIn("0", text)

    def test_gueltig_ist_geliefert_nicht_geprueft(self):
        self.ablegen(lieferung())
        antwort = tokenbericht.architekt_lieferung(TAG)
        self.assertEqual((antwort["status"], len(antwort["sha256"])), ("geliefert", 64))
        self.assertEqual(tokenbericht.architekt_text(TAG), "geliefert, nicht geprüft: 1 Sitzungen, Input 5, Output 6, Cache lesen 7, Cache schreiben 8, USD unbekannt")

    def test_ungueltige_formen(self):
        for daten, grund in ((lieferung(extra=1), "ungueltig"), (lieferung(tag="2026-11-13"), "ungueltig"), (lieferung(input=-1), "ungueltig"),
                             (lieferung(input=True), "ungueltig"), (lieferung(sitzungen="2"), "ungueltig"), ("{kaputt", "ungueltig"), ("[]", "ungueltig"),
                             ("x" * (tokenbericht.LIEFER_MAX_BYTES + 1), "zu_gross")):
            with self.subTest(grund=grund, daten=str(daten)[:40]):
                self.ablegen(daten)
                self.assertEqual(tokenbericht.architekt_lieferung(TAG), {"status": "nicht_geliefert", "grund": grund})
        self.assertEqual(tokenbericht.architekt_lieferung("../x")["grund"], "ungueltig")

    def test_verknuepfung_zaehlt_nicht(self):
        with tempfile.TemporaryDirectory() as fremd:
            echt = Path(fremd) / "echt.json"
            echt.write_text(json.dumps(lieferung()), encoding="utf-8")
            ordner = tokenbericht.liefer_ordner()
            ordner.mkdir(parents=True)
            (ordner / f"{TAG}.json").symlink_to(echt)
            self.assertEqual(tokenbericht.architekt_lieferung(TAG)["grund"], "verknuepfung")
            (ordner / f"{TAG}.json").unlink()
            ordner.rmdir()
            ordner.symlink_to(Path(fremd), target_is_directory=True)
            (Path(fremd) / f"{TAG}.json").write_text(json.dumps(lieferung()), encoding="utf-8")
            self.assertEqual(tokenbericht.architekt_lieferung(TAG)["grund"], "verknuepfung")

    def test_nur_lokal(self):
        """Spec D6: Die Zeile des Architekten nur lokal: `./firma token`, `./firma lage`, nie in `stand()` und nie im Bericht an die Grundstruktur."""
        jetzt = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)
        self.ablegen(lieferung(sitzungen=7341))
        with mock.patch.object(kern, "jetzt", return_value=jetzt):
            text = tokenbericht.bericht(2)["text"]
            lokal = dashboard.unternehmen(lokal=True)
            nicht_lokal = dashboard.unternehmen()
            stand = json.dumps(dashboard.stand(), default=str)
            self.ok(austausch.bericht())
        self.assertIn(f"| {TAG} | geliefert, nicht geprüft: 7341 Sitzungen", text)
        self.assertIn("| 2026-11-15 | nicht geliefert (fehlt) |", text)
        self.assertIn("7341 Sitzungen", lokal)
        bericht = "".join(p.read_text(encoding="utf-8") for p in (kern.laufzeit() / "bericht").glob("*.md"))
        for wo in (nicht_lokal, stand, bericht):
            self.assertNotIn("7341", wo)
            self.assertNotIn(tokenbericht.GELIEFERT, wo)


class Skript(FirmaTest):
    def protokolle(self, wurzel):
        """Zwei Sitzungen im Projekt des Architekten (eine Antwort doppelt protokolliert), ein fremdes Projekt, ein anderer Tag."""
        architekt = wurzel / "-probe-architekt"
        fremd = wurzel / "-probe-firma"
        architekt.mkdir(parents=True)
        fremd.mkdir()
        nutzung = {"input_tokens": 10, "output_tokens": 20, "cache_read_input_tokens": 300, "cache_creation_input_tokens": 4}
        zeilen = [
            {"type": "assistant", "timestamp": f"{TAG}T08:00:00.000Z", "sessionId": "s1", "message": {"id": "m1", "usage": nutzung}, "costUSD": 0.25},
            {"type": "assistant", "timestamp": f"{TAG}T08:00:01.000Z", "sessionId": "s1", "message": {"id": "m1", "usage": nutzung}, "costUSD": 0.25},  # dieselbe Antwort, Kosten nicht doppelt
            {"type": "user", "timestamp": f"{TAG}T08:01:00.000Z", "sessionId": "s1", "message": {"content": "GEHEIMER-INHALT"}},
            {"type": "assistant", "timestamp": "2026-11-13T23:59:59.000Z", "sessionId": "s1", "message": {"id": "m0", "usage": nutzung}},
        ]
        (architekt / "s1.jsonl").write_text("\n".join(json.dumps(z) for z in zeilen) + "\nkaputt\n", encoding="utf-8")
        (architekt / "s2.jsonl").write_text(json.dumps({"type": "assistant", "timestamp": f"{TAG}T09:00:00Z", "sessionId": "s2",
                                                        "message": {"id": "m2", "usage": nutzung}, "costUSD": 0.5}) + "\n", encoding="utf-8")
        (fremd / "f.jsonl").write_text(json.dumps({"type": "assistant", "timestamp": f"{TAG}T10:00:00Z", "sessionId": "f",
                                                   "message": {"id": "mf", "usage": nutzung}}) + "\n", encoding="utf-8")

    def rufe(self, *argumente):
        return subprocess.run([sys.executable, "-I", str(SKRIPT), *argumente], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              env={k: v for k, v in os.environ.items() if k != "COASE_HOME"})

    def test_zaehlt_je_antwort_und_die_firma_liest_es(self):
        with tempfile.TemporaryDirectory() as temp:
            self.protokolle(Path(temp))
            antwort = self.rufe("--firma", str(self.home), "--projekt=-probe-architekt", "--protokolle", temp, "--tag", TAG)
        self.assertEqual((antwort.returncode, antwort.stdout.strip()), (0, f"DECIDED laufzeit/eingang/architekt-token/{TAG}.json"), antwort.stderr)
        datei = tokenbericht.liefer_ordner() / f"{TAG}.json"
        daten = json.loads(datei.read_text(encoding="utf-8"))
        self.assertEqual({k: daten[k] for k in ("sitzungen", "input", "output", "cache_read", "cache_creation", "usd_aequivalent")},
                         {"sitzungen": 2, "input": 20, "output": 40, "cache_read": 600, "cache_creation": 8, "usd_aequivalent": 0.75})
        self.assertNotIn("GEHEIMER-INHALT", datei.read_text(encoding="utf-8"))
        self.assertNotIn(str(self.home), datei.read_text(encoding="utf-8"))
        self.assertEqual(tokenbericht.architekt_lieferung(TAG)["status"], "geliefert")

    def test_trocken_und_falsche_aufrufe(self):
        with tempfile.TemporaryDirectory() as temp:
            self.protokolle(Path(temp))
            trocken = self.rufe("--projekt=-probe-architekt", "--protokolle", temp, "--tag", TAG, "--trocken")
            self.assertEqual((trocken.returncode, json.loads(trocken.stdout)["sitzungen"]), (0, 2))
            self.assertFalse(tokenbericht.liefer_ordner().exists(), "trocken schreibt nichts")
            self.assertEqual(self.rufe("--protokolle", temp).returncode, 2, "ohne --projekt")
            for argumente, grund in ((("--projekt", "a", "--protokolle", temp, "--tag", "gestern"), "REFUSED tag_ungueltig"),
                                     (("--projekt", "a", "--protokolle", temp, "--tag", "2026-1-5"), "REFUSED tag_ungueltig"),
                                     (("--projekt", "a", "--protokolle", str(Path(temp) / "fehlt")), "REFUSED protokolle_fehlen"),
                                     (("--projekt", "a", "--protokolle", temp, "--firma", temp), "REFUSED firma_fehlt")):
                with self.subTest(grund=grund):
                    antwort = self.rufe(*argumente)
                    self.assertEqual((antwort.returncode, antwort.stdout.strip()), (2, grund))

    def test_standard_der_protokolle_ist_das_home_zur_laufzeit(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("token_bericht_skript", SKRIPT)
        modul = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modul)
        with tempfile.TemporaryDirectory() as temp:
            self.protokolle(Path(temp) / ".claude" / "projects")
            with mock.patch.object(Path, "home", return_value=Path(temp)), contextlib.redirect_stdout(io.StringIO()) as ausgabe:
                self.assertEqual(modul.main(["--projekt=-probe-architekt", "--tag", TAG, "--trocken"]), 0)
        self.assertEqual(json.loads(ausgabe.getvalue())["input"], 20)
