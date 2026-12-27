"""0.16.1, Dashboard Scheibe 2a (F-62, OPL-25): Gruppen der Arbeit je ISO-Woche und Zugang und Abgang offener Punkte, mit festen Daten."""
import unittest
from datetime import datetime, timezone

from hilfe import FirmaTest, PLATTFORMEN_ORDNER

import dashboard
import kern

try:
    import yaml
except ImportError:  # pragma: no cover - die Prüfumgebung hat PyYAML
    yaml = None

PLATFORMS = PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml"
# Montag der ISO-Woche 2026-W46 ist der 9.11.2026
JETZT = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)  # Sonntag, W46


def lauf(db, run, art, ende, usd, story="", start=""):
    db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, kosten_usd, "
               "is_error, permission_denials, art) VALUES (?, 'a', '1', 'm', '', ?, '', '', 'betrieb', 'O', 'O1', ?, ?, 0, 0, ?, 0, '[]', ?)",
               (run, story, start, ende, usd, art))


@unittest.skipIf(yaml is None, "PyYAML fehlt")
class Gruppen(unittest.TestCase):
    def test_jede_art_hat_genau_eine_gruppe(self):
        arbeit = yaml.safe_load(PLATFORMS.read_text(encoding="utf-8"))["arbeit"]
        self.assertEqual(dashboard.arten_ohne_gruppe(arbeit), [], "eine Art ohne Gruppe macht den Test rot")
        self.assertEqual(set(dashboard.GRUPPE_JE_ART) - {a["id"] for a in arbeit}, set(), "keine Gruppe für eine Art, die es nicht gibt")
        self.assertLessEqual(set(dashboard.GRUPPE_JE_ART.values()), set(dashboard.GRUPPEN))

    def test_art_ohne_gruppe_wird_erkannt(self):
        self.assertEqual(dashboard.arten_ohne_gruppe([{"id": "umsetzung"}, {"id": "neue_art"}]), ["neue_art"])


class Wochen(FirmaTest):
    def test_wochenliste_iso(self):
        self.assertEqual(dashboard.wochen_liste(JETZT, 3), ["2026-W44", "2026-W45", "2026-W46"])
        self.assertEqual(dashboard.woche_von("2026-12-31T10:00:00+00:00"), "2026-W53")
        self.assertIsNone(dashboard.woche_von(""))

    def test_verhaeltnis_mit_korrektur_und_unbekannt(self):
        with kern.transaktion() as db:
            lauf(db, "r1", "umsetzung", "2026-11-10T08:00:00+00:00", 1.0, "S-1", "2026-11-10T07:00:00+00:00")  # Runde 1
            db.execute("INSERT INTO rueckgaben (id, eintrag, runde, art, kriterium, automatisch, grund, von, ts) VALUES ('RG-1', 'S-1', 1, 'einwand', '', 0, '', 'x', "
                       "'2026-11-11T08:00:00+00:00')")
            lauf(db, "r2", "umsetzung", "2026-11-12T09:00:00+00:00", 2.0, "S-1", "2026-11-12T08:00:00+00:00")  # nach der Rückgabe: Korrektur
            lauf(db, "r3", "aussen_pruefung", "2026-11-12T10:00:00+00:00", 3.0)
            lauf(db, "r4", "", "2026-11-12T11:00:00+00:00", 0.5)  # ohne Art
            lauf(db, "r5", "planung_team", "2026-11-03T11:00:00+00:00", 4.0)  # W45
            lauf(db, "r6", "eingang", "2026-11-13T11:00:00+00:00", 0.25)
            v = dashboard.verhaeltnis_je_woche(db, ["2026-W45", "2026-W46"])
        w = v["2026-W46"]
        self.assertEqual((w["Umsetzung"]["laeufe"], w["Umsetzung"]["usd"]), (1, 1.0))
        self.assertEqual((w["Korrektur"]["laeufe"], w["Korrektur"]["usd"]), (1, 2.0))
        self.assertEqual((w["Prüfung"]["laeufe"], w["Prüfung"]["usd"]), (1, 3.0))
        self.assertEqual((w["unbekannt"]["laeufe"], w["unbekannt"]["usd"]), (1, 0.5))
        self.assertEqual((w["Eingang"]["laeufe"], w["Planung"]["laeufe"]), (1, 0))
        self.assertEqual((v["2026-W45"]["Planung"]["laeufe"], v["2026-W45"]["Planung"]["usd"]), (1, 4.0))
        signal = dashboard.verhaeltnis_signal(v)
        self.assertTrue(signal["ueber"], "Umsetzung 1.0 von 6.75 liegt unter der Schwelle")
        self.assertTrue(signal["schwelle"] and signal["akteur"])

    def test_zaehlung_massnahmen_und_eskalationen(self):
        with kern.transaktion() as db:
            def massnahme(i, erstellt, status, geaendert):
                db.execute("INSERT INTO massnahmen VALUES (?, 'ziel', 'Z-1', 'w', 'a', '2026-12-01', ?, '', 'x', ?, ?)", (f"M-{i}", status, erstellt, geaendert))

            massnahme(1, "2026-11-03T08:00:00+00:00", "erledigt", "2026-11-10T08:00:00+00:00")  # Zugang W45, Abgang W46
            massnahme(2, "2026-11-10T08:00:00+00:00", "offen", "2026-11-10T08:00:00+00:00")  # Zugang W46
            massnahme(3, "2026-11-11T08:00:00+00:00", "offen", "2026-11-11T08:00:00+00:00")  # Zugang W46
            massnahme(4, "2026-11-11T09:00:00+00:00", "verworfen", "2026-11-12T09:00:00+00:00")  # Zugang W46, kein Abgang
            for i, (erstellt, erledigt) in enumerate((("2026-11-04T08:00:00+00:00", "2026-11-05T08:00:00+00:00"), ("2026-11-12T08:00:00+00:00", None),
                                                      ("2026-11-12T09:00:00+00:00", "2026-11-13T09:00:00+00:00"))):
                db.execute("INSERT INTO nachrichten (id, von, an, code, decke, vorgang, frist, fingerprint, status, erstellt, erledigt_ts) "
                           "VALUES (?, 'x', 'gruender', 'escalation.raise', 'ask', 'V', '', ?, 'offen', ?, ?)", (f"N-{i}", f"f{i}", erstellt, erledigt))
            db.execute("INSERT INTO nachrichten (id, von, an, code, decke, vorgang, frist, fingerprint, status, erstellt) "
                       "VALUES ('N-9', 'x', 'gruender', 'info.system.notice', 'ask', 'V', '', 'f9', 'offen', '2026-11-12T09:00:00+00:00')")  # keine Eskalation
            p = dashboard.punkte_je_woche(db, ["2026-W45", "2026-W46"])
        self.assertEqual(p["2026-W45"], {"massnahmen_zugang": 1, "massnahmen_abgang": 0, "eskalationen_zugang": 1, "eskalationen_abgang": 1})
        self.assertEqual(p["2026-W46"], {"massnahmen_zugang": 3, "massnahmen_abgang": 1, "eskalationen_zugang": 2, "eskalationen_abgang": 1})
        signale = dashboard.punkte_signale(p)
        self.assertEqual([s["ueber"] for s in signale], [True, False], "Maßnahmen: W45 +1, W46 +2 über; Eskalationen: W45 0")
        self.assertEqual([s["akteur"] for s in signale], ["E-PO der Einheit", "Gruender"])
        self.assertTrue(all(s["schwelle"] for s in signale))

    def test_abschnitt_nennt_schwelle_und_akteur_je_kennzahl(self):
        with kern.lesen() as db:
            text = dashboard.wochen_text(db, JETZT)
        self.assertIn("## Aufwand je ISO-Woche", text)
        self.assertIn("2026-W46", text)
        zeilen = text.split("## Kennzahlen mit Schwelle und Akteur")[1].strip().splitlines()[2:]
        self.assertEqual(len(zeilen), 3)
        for zeile in zeilen:
            zellen = [z.strip() for z in zeile.strip("|").split("|")]
            self.assertTrue(zellen[1] and zellen[3], f"Schwelle und Akteur fehlen: {zeile}")


if __name__ == "__main__":
    unittest.main()
