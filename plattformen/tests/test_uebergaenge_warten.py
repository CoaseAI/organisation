"""Übergangstabellen 2: je Tabellenzeile ein Test, Negativtests, Fristen je Wartezustand."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import uebergaenge_warten as u  # noqa: E402

TABELLEN = ("aussenschritt", "freigabe", "termin")


class ZeilenTest(unittest.TestCase):
    def test_je_zeile_erlaubt(self):
        for name in TABELLEN:
            for zeile in u.tabelle(name)["uebergaenge"]:
                with self.subTest(tabelle=name, **{k: zeile[k] for k in ("von", "nach")}):
                    self.assertTrue(u.pruefen(name, zeile["von"], zeile["nach"]))

    def test_zeilen_nutzen_bekannte_zustaende_und_sind_eindeutig(self):
        for name in TABELLEN:
            t = u.tabelle(name)
            paare = [(z["von"], z["nach"]) for z in t["uebergaenge"]]
            self.assertEqual(len(paare), len(set(paare)), name)
            for von, nach in paare:
                self.assertIn(von, t["zustaende"])
                self.assertIn(nach, t["zustaende"])
            self.assertIn(t["start"], t["zustaende"])


class NegativTest(unittest.TestCase):
    def test_nicht_erlaubter_uebergang_verweigert(self):
        for name, von, nach in (("aussenschritt", "abgeschlossen", "anfrage"), ("aussenschritt", "in_arbeit", "anfrage"),
                                ("freigabe", "offen", "offen"), ("termin", "beendet", "laeuft"), ("termin", "laeuft", "angefragt")):
            with self.subTest(name=name, von=von, nach=nach):
                self.assertFalse(u.erlaubt(name, von, nach))
                with self.assertRaises(u.UebergangVerweigert):
                    u.pruefen(name, von, nach)

    def test_endzustaende_ohne_ausgang_bei_aussenschritt_und_termin(self):
        for name in ("aussenschritt", "termin"):
            t = u.tabelle(name)
            for zustand, z in t["zustaende"].items():
                if not z["warten"]:
                    self.assertEqual([x for x in t["uebergaenge"] if x["von"] == zustand], [], (name, zustand))


class FristTest(unittest.TestCase):
    def test_jeder_wartezustand_hat_frist_und_reaktion(self):
        for name in TABELLEN:
            for zustand, z in u.tabelle(name)["zustaende"].items():
                with self.subTest(tabelle=name, zustand=zustand):
                    if z["warten"]:
                        self.assertIsInstance(z["frist_min"], int)
                        self.assertGreater(z["frist_min"], 0)
                        self.assertIn(z["bei_ablauf"], u.REAKTIONEN)
                        self.assertEqual(u.frist(name, zustand), (z["frist_min"], z["bei_ablauf"]))
                    else:
                        self.assertNotIn("frist_min", z)
                        self.assertIsNone(u.frist(name, zustand))

    def test_regel_vorhanden(self):
        self.assertIn("Frist", u.laden()["regel_wartezustand"])


if __name__ == "__main__":
    unittest.main()
