"""S-1033 (Z-41 k5, F-249): Teilmaß K10 (Einwände der Go-Prüfung ohne Regel-ID) nach vorgabe.md (Postfach der Grundstruktur, z41-zaehlregeln) §K10 (Korrektur).

Teil 1: die Quelle `go_pruefungen.regeln`, geschrieben über `aussen.go_pruefung_vermerken` (Argument `regeln`, Katalog `GO_REGELN`). Teil 2, die Zählung, steht in
internes Dokument."""
import json
import re
from pathlib import Path

from test_go import GoTest, STAB  # zuerst: setzt über hilfe den Pfad der Plattformen

import aussen
import kern
import paketlinter

WEBAUFTRITT = Path(__file__).resolve().parents[2] / "playbooks" / "webauftritt.md"


class Z44Z41K5K10Quelle(GoTest):
    def vorab(self):
        self.ok(self.go_vorab())

    def vermerk_regeln(self, kennung, ergebnis, regeln, agent=STAB):
        with self.als(agent):
            return aussen.go_pruefung_vermerken(kennung, ergebnis, "Befund geprüft", regeln)

    def gespeichert(self, kennung="GP-1"):
        with kern.lesen() as db:
            return db.execute("SELECT ergebnis, regeln FROM go_pruefungen WHERE id = ?", (kennung,)).fetchone()

    def test_katalog_ist_pk_und_wa_b_bis_e_und_i(self):
        self.assertEqual(set(aussen.GO_REGELN), {*paketlinter.REGELN, "WA-b", "WA-c", "WA-d", "WA-e", "WA-i"})
        self.assertEqual(set(paketlinter.REGELN), {f"PK-{n}" for n in range(1, 7)})
        for regel in ("WA-a", "WA-f", "WA-g", "WA-h"):
            self.assertNotIn(regel, aussen.GO_REGELN)

    def test_jede_wa_id_gehoert_an_einen_punkt_in_webauftritt_md(self):
        abschnitt = WEBAUFTRITT.read_text(encoding="utf-8").split("## 4. Regeln", 1)[1].split("\n## ", 1)[0]
        punkte = set(re.findall(r"^- \*\*([a-z])\)", abschnitt, re.MULTILINE))
        for regel in aussen.GO_REGELN:
            if regel.startswith("WA-"):
                self.assertIn(regel[3:], punkte, regel)

    def test_einwand_mit_regeln_wird_sortiert_ohne_doppelte_gespeichert_und_im_nachweis_genannt(self):
        self.vorab()
        kennung = self.ok(self.go_anlegen())["id"]
        daten = self.ok(self.vermerk_regeln(kennung, "einwand", ["WA-e", "PK-2", "PK-2"]))
        self.assertNotIn("hinweis_regeln", daten)
        self.assertEqual(json.loads(self.gespeichert()["regeln"]), ["PK-2", "WA-e"])
        self.assertEqual(self.letzter("aussen.go_befund")["daten"]["regeln"], ["PK-2", "WA-e"])
        self.assertEqual(self.ok(self.mensch(aussen.zeigen_mensch, kennung))["go_pruefung_vermerk"]["regeln"], '["PK-2", "WA-e"]')

    def test_einwand_ohne_regel_wird_nicht_verweigert_nur_mit_hinweis(self):
        self.vorab()
        erster = self.ok(self.go_anlegen())["id"]
        daten = self.ok(self.vermerk_regeln(erster, "einwand", []))
        self.assertIn("hinweis_regeln", daten)
        self.assertEqual(self.gespeichert()["regeln"], "")
        zweiter = self.ok(self.go_anlegen(zweck="Go zwei", paket=self.paket(self.story, "zwei", "<h1>zwei</h1>\n")))["id"]
        self.assertIn("hinweis_regeln", self.ok(self.vermerk(zweiter, "einwand")))  # das Argument ganz weggelassen
        self.assertEqual(self.letzter("aussen.go_befund")["daten"]["regeln"], [])

    def test_unbekannte_regel_und_regeln_bei_ok_werden_verweigert(self):
        self.vorab()
        kennung = self.ok(self.go_anlegen())["id"]
        antwort = self.nein(self.vermerk_regeln(kennung, "einwand", ["PK-2", "WA-a"]), "regel_unbekannt")
        self.assertEqual(antwort["daten"]["regel"], "WA-a")
        self.assertEqual(list(antwort["daten"]["erlaubt"]), list(aussen.GO_REGELN))
        self.nein(self.vermerk_regeln(kennung, "einwand", "PK-2"), "regeln_ungueltig")
        self.nein(self.vermerk_regeln(kennung, "ok", ["PK-2"]), "regeln_bei_ok")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM go_pruefungen").fetchone()[0], 0)
        daten = self.ok(self.vermerk_regeln(kennung, "ok", []))  # ok mit leerer Liste geht
        self.assertEqual(daten["status"], "in_arbeit")
        self.assertEqual((self.gespeichert()["ergebnis"], self.gespeichert()["regeln"]), ("ok", ""))
        self.assertEqual(self.letzter("aussen.beginnen")["daten"]["regeln"], [])

    def test_migration_ist_idempotent_und_der_bestand_bleibt_leer(self):
        with kern.transaktion() as db:
            spalten = [z["name"] for z in db.execute("PRAGMA table_info(go_pruefungen)")]
            self.assertEqual(spalten[-1], "regeln")
            neu = set()
            kern._schritt_go_regeln(db, neu)
            self.assertEqual(neu, set())
            db.execute("INSERT INTO go_pruefungen (id, planung, ergebnis, notiz, von, ts) VALUES ('GP-90', 'PL-1', 'einwand', 'x', 'a', ?)", (kern.jetzt_iso(),))
            self.assertEqual(db.execute("SELECT regeln FROM go_pruefungen WHERE id = 'GP-90'").fetchone()[0], "")
        self.assertIn("271_go_regeln", [n for n, _ in kern.MIGRATIONEN])
