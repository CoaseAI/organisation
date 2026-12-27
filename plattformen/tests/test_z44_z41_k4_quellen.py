"""S-885 (Z-44 k7, F-249), S-910 (BF-472): Die Plattform liefert die Quellen für „überführt“ und „erteilt“.

Ein Beleg `adhoc:` braucht einen echten Adhoc an den Eigner der Maßnahme, und den `antrag_sha256` einer Freigabe der Art regel setzt nur die Plattform. Die Zeilen
entstehen durch die echten Werkzeuge `controlling.massnahme_nachhalten`, `adhoc.anlegen` und `freigabe.freigabe_anfragen`."""
import hashlib
import json

from hilfe import FirmaTest  # setzt sys.path auf plattformen/, muss vor den Plattform-Imports stehen

import adhoc as adhoc_modul
import controlling
import freigabe
import kern


class K4Hilfen:
    """Hilfen zu einer FirmaTest-Klasse, ohne eigene Testfälle."""

    def massnahme(self):
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "M")
            db.execute("INSERT INTO massnahmen VALUES (?, 'team', 'A1', 'Maßnahme', 'a1-po', '2099-01-01', 'offen', '', 'a1-po', ?, ?)",
                       (kennung, kern.jetzt_iso(), kern.jetzt_iso()))
        return kennung

    def adhoc(self, story, empfaenger="a1-po"):
        with self.als("stabs-agent"), kern.transaktion() as db:
            return adhoc_modul.anlegen(db, "einheit-a-po", "Zugang klären", "Zugang besteht", empfaenger, story)

    def nachhalten(self, kennung, beleg, status="laeuft", agent="a1-po"):
        with self.als(agent):
            return controlling.massnahme_nachhalten(kennung, status, "", beleg=beleg)

    def echte_zeilen(self, *arten):
        return [(400 + n, e["art"], e["daten"], {"agent": e["agent"]}) for n, e in enumerate(self.kette()) if e["art"] in arten and e["ergebnis"] == "DECIDED"]

    def zeile_status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM massnahmen WHERE id = ?", (kennung,)).fetchone()["status"]

    def antrag_datei(self, ziel="unumstoesslich.yaml"):
        pfad = self.home / f"antrag-{ziel}.json"  # je Ziel eine eigene Datei, sonst überschreibt der Gegenfall den gültigen Antrag
        pfad.write_text(json.dumps({"ziel": ziel, "inhalt": "Regel"}), encoding="utf-8")
        return pfad

    def regel_anfragen(self, **gegenstand):
        with self.als("stabs-agent"):
            return freigabe.freigabe_anfragen("regel", "Regel", "Grund", "Risiko", "Rücknahme", "Nachweis", gegenstand={"regel": "R", "gilt_fuer": "alle", **gegenstand})


class Z44Z41K4EchteQuellen(K4Hilfen, FirmaTest):
    def test_teil_a_beleg_ohne_echten_adhoc_wird_verweigert(self):
        story, kennung = self.story_bereit(), self.massnahme()
        fremd = self.adhoc(story, empfaenger="a1-teamcoach")
        for beleg in ("adhoc:AH-9999", f"adhoc:{fremd}", "AH-x", "pfad:README.md", f"adhoc:{fremd}\nBeleg: x"):
            with self.subTest(beleg):
                self.nein(self.nachhalten(kennung, beleg), "massnahme_beleg_ungueltig")
        self.assertEqual(self.zeile_status(kennung), "offen")
        self.assertEqual([e for e in self.kette() if e["art"] == "controlling.massnahme_nachhalten" and e["ergebnis"] == "DECIDED"], [])

    def test_teil_b_antrag_sha256_setzt_die_plattform(self):
        pfad = self.antrag_datei()
        self.nein(self.regel_anfragen(antrag=str(pfad), antrag_sha256="a" * 64), "antrag_sha256_nur_plattform")
        self.nein(self.regel_anfragen(antrag_sha256="a" * 64), "antrag_sha256_nur_plattform")
        self.nein(self.regel_anfragen(antrag=str(self.antrag_datei("anderes.yaml"))), "antrag_ziel_falsch")
        self.nein(self.regel_anfragen(antrag=str(self.home / "fehlt.json")), "antrag_datei_fehlt")
        antrag = self.ok(self.regel_anfragen(antrag=str(pfad)))["id"]
        with self.als("stabs-agent"):
            gegenstand = self.ok(freigabe.freigabe_status(antrag))["gegenstand"]
        self.assertEqual(gegenstand["antrag_sha256"], hashlib.sha256(pfad.read_bytes()).hexdigest())
