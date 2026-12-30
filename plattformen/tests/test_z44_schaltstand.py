"""Z-44 (S-869): Schaltstand im Gerüst. Die ausgelieferten Dateien tragen die Werte aus dem Werte-Termin des Gründers vom 19.12.2026 (AS-484, Protokoll
sha256 bf5c2db4…); offen bleibt, was der Gründer ausdrücklich offen ließ. Nichts unter laufzeit/: die zwei schwierigen Schalter stehen nicht in den Vorlagen.
Die Fälle zu den Grenzwerten stehen in internes Dokument.
Ausnahme seit S-1750: Die Zielphase steht auf aus (Entscheidung des Gründers vom 27.12.2026)."""
import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLATTFORMEN = REPO / "plattformen"


def laden(pfad):
    return json.loads(Path(pfad).read_text(encoding="utf-8"))


class Schalter(unittest.TestCase):
    def test_planlinter_tor_aus_mit_startwerten(self):
        """Gruenders Entscheidung vom 20.12. (AS-598, N-11851, DA-3): Tor aus für jetzt; die Regelschalter bleiben an."""
        daten = laden(PLATTFORMEN / "planlinter.json")
        self.assertEqual(daten["tor"], "aus")
        self.assertEqual(daten["schalter"], {r: "an" for r in ("R-20", "P-1", "P-2", "P-3", "P-6", "B-k13")})
        self.assertEqual(daten["l8"]["grenze_usd"], {"T-UT": 20.0})
        self.assertEqual({z["schwere"] for z in daten["regeln"]}, {"hoch"})

    def test_planlinter_tor_aus_pl41_nicht_aktiv(self):
        """S-1075 k2: Mit der ausgelieferten Datei gilt das Tor für PL-41 nicht, neue Planungen starten alt."""
        import sys
        if str(PLATTFORMEN) not in sys.path:
            sys.path.insert(0, str(PLATTFORMEN))
        import planlinter
        self.assertEqual(planlinter.schalter(), "aus")
        pl41 = {"id": "PL-41", "planlinter": "pflicht"}
        self.assertFalse(planlinter.aktiv(None, pl41))
        self.assertEqual(planlinter.neue_planung(), "alt")

    def test_messplan_zielphase_teilfreigabe_an(self):
        self.assertEqual(laden(PLATTFORMEN / "messplan.json")["tor"], "an")
        # S-1629: Das öffentliche Paket liefert P1 aus; den Stand im Arbeitsrepo (an oder aus, S-1678; heute aus, S-1750) prüft internes Dokument.
        self.assertIn(laden(PLATTFORMEN / "zielphase.json")["schalter"], ("an", "aus"))
        self.assertEqual(laden(PLATTFORMEN / "teilfreigabe.json")["schalter"], "an")

    def test_plattformprobe_an_mit_abstand(self):
        daten = laden(PLATTFORMEN / "plattformprobe.json")
        self.assertEqual((daten["eingeschaltet"], daten["abstand_min"]), (True, 60))

    def test_richtsatz_je_story_gesetzt_je_aussenschritt_offen(self):
        satz = laden(PLATTFORMEN / "tagesprotokoll.json")["richtsaetze"]
        self.assertEqual(satz["je_story"], {"usd": 4.41, "platzhalter": False})
        self.assertEqual(satz["je_aussenschritt"], {"usd": 0, "platzhalter": True})

    def test_ausdruecklich_offenes_bleibt_offen(self):
        erkennung = laden(PLATTFORMEN / "tickets_erkennung.json")["eingeschaltet"]
        self.assertEqual(erkennung, {"erkennung": False, "rechte": False})
        tickets = laden(PLATTFORMEN / "tickets.json")
        self.assertEqual(tickets["fristen"], {"standard": None, "normal": None, "groesser": None})
        self.assertEqual(tickets["bearbeiter"], "")
        self.assertEqual(tickets["eigene_schliesst"], "")
        self.assertIsNone(tickets["schliessen_nach_frist"])

    def test_eskalation_antwortcodes_gesetzt_onhold_leer(self):
        abschluss = laden(PLATTFORMEN / "is_alive.json")["eskalation_abschluss"]
        self.assertEqual(abschluss["antwortcodes"], ["escalation.close", "delegate.task.return", "delegate.task.done"])
        self.assertEqual(abschluss["onhold_code"], "")


class Modell(unittest.TestCase):
    def zeilen(self):
        return (REPO / "model" / "platforms.yaml").read_text(encoding="utf-8").splitlines()

    def test_werte_in_platforms_yaml(self):
        zeilen = self.zeilen()
        for zeile in ("ziel_ausgang_frist_min: 1440", "feature_ausgang_frist_min: 1440", "lastnachweis_schwelle_last1: 30"):
            self.assertEqual(zeilen.count(zeile), 1, zeile)
        self.assertIn("  reservierung_frist_s: 14400", zeilen)

    def test_adhoc_weckt(self):
        zeile = next(z for z in self.zeilen() if "{id: adhoc, wer: empfaenger" in z)
        self.assertIn("weckt: true", zeile)


class Laufzeit(unittest.TestCase):
    def test_zwei_schwierige_schalter_nicht_in_den_vorlagen(self):
        vorlage = laden(REPO / "bootstrap" / "vorlagen" / "konfiguration.json")
        for schluessel in ("fortsetzen_nur_automat", "staffel_onhold"):
            self.assertNotIn(schluessel, vorlage)


if __name__ == "__main__":
    unittest.main()
