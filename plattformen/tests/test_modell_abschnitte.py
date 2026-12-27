"""S-780 (Entscheidung 095): die ausgelagerten Abschnitte des Plattformmodells (plattformen/modell_abschnitte.py).

k2: Zwei Stände, die verschiedene der am häufigsten geänderten Abschnitte ändern, ändern verschiedene Dateien. k3: Das geladene Modell ist inhaltlich dasselbe wie
aus einer Datei; eine fehlende Datei und ein doppelter Schlüssel sind ein Fehler, nie ein Standardwert. k4: Jede neue Datei ist geschützt wie platforms.yaml,
und eine Überschneidung in ihr gibt zurück. Ohne PyYAML rot, nicht übersprungen."""
import fnmatch
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from hilfe import PLATTFORMEN_ORDNER

import integration
import modell_abschnitte
import tickets
import zustimmung

MODEL = PLATTFORMEN_ORDNER.parent / "model"
NEUE = [f"model/abschnitte/{s}.yaml" for s in modell_abschnitte.ABSCHNITTE]
# Die Messung zu k1 (Entscheidung 095): die vier am häufigsten geänderten Abschnitte seit 01.12.
HAEUFIG = ("produkt_pruefungen", "messimage", "messrechner", "macos_tests")


class Kopie(unittest.TestCase):
    def kopie(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        ziel = Path(ordner.name) / "model"
        (ziel / "abschnitte").mkdir(parents=True)
        shutil.copy(MODEL / "platforms.yaml", ziel / "platforms.yaml")
        for datei in (MODEL / "abschnitte").glob("*.yaml"):
            shutil.copy(datei, ziel / "abschnitte" / datei.name)
        return ziel

    def fehler(self, model, grund):
        with self.assertRaises(modell_abschnitte.ModellFehler) as gefangen:
            modell_abschnitte.laden(model)
        self.assertEqual(gefangen.exception.grund, grund)
        return gefangen.exception


def dateien_von(model):
    """{Schlüssel: Datei relativ zum Produkt} über alle Dateien des Plattformmodells."""
    orte = {}
    for datei in [model / "platforms.yaml", *sorted((model / "abschnitte").glob("*.yaml"))]:
        for schluessel in yaml.safe_load(datei.read_text(encoding="utf-8")):
            orte[schluessel] = "model/" + datei.relative_to(model).as_posix()
    return orte


class GetrennteDateien(unittest.TestCase):
    def test_haeufige_abschnitte_ueberschneiden_sich_nicht(self):
        orte = dateien_von(MODEL)
        self.assertEqual(len({orte[s] for s in HAEUFIG}), len(HAEUFIG), {s: orte[s] for s in HAEUFIG})


class Gleichheit(Kopie):
    def test_geladen_wie_aus_einer_datei(self):
        texte = [(MODEL / "platforms.yaml").read_text(encoding="utf-8")]
        texte += [(MODEL / "abschnitte" / f"{s}.yaml").read_text(encoding="utf-8") for s in modell_abschnitte.ABSCHNITTE]
        eine_datei = yaml.safe_load("\n".join(texte))
        geladen = modell_abschnitte.laden(MODEL)
        self.assertEqual(geladen, eine_datei)
        for schluessel in modell_abschnitte.ABSCHNITTE:
            self.assertTrue(geladen[schluessel], schluessel)


class FehlendeDatei(Kopie):
    def test_jede_fehlende_datei_ist_ein_fehler(self):
        for relativ in ("platforms.yaml", *(f"abschnitte/{s}.yaml" for s in modell_abschnitte.ABSCHNITTE)):
            with self.subTest(relativ):
                model = self.kopie()
                (model / relativ).unlink()
                self.fehler(model, "modell_datei_fehlt")

    def test_fremde_datei_und_fremder_schluessel_sind_ein_fehler(self):
        model = self.kopie()
        (model / "abschnitte" / "pruefungen.yaml").write_text("pruefungen: []\n", encoding="utf-8")
        self.fehler(model, "modell_abschnitt_fremd")
        model = self.kopie()
        with (model / "abschnitte" / "messimage.yaml").open("a", encoding="utf-8") as datei:
            datei.write("pruefungen: []\n")
        self.fehler(model, "modell_abschnitt_fremd")


class Punktdateien(Kopie):
    def test_ds_store_und_punktdateien_stoppen_das_laden_nicht(self):
        model = self.kopie()
        (model / "abschnitte" / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1\x00")
        (model / "abschnitte" / "._messimage.yaml").write_bytes(b"\x00\x05\x16\x07")
        self.assertEqual(modell_abschnitte.laden(model), modell_abschnitte.laden(MODEL))
        # Neben den Punktdateien bleibt eine fremde YAML-Datei ein Fehler.
        (model / "abschnitte" / "pruefungen.yaml").write_text("pruefungen: []\n", encoding="utf-8")
        self.assertEqual(self.fehler(model, "modell_abschnitt_fremd").daten["datei"], "pruefungen.yaml")


class DoppelterSchluessel(Kopie):
    def anhaengen(self, relativ, text):
        model = self.kopie()
        with (model / relativ).open("a", encoding="utf-8") as datei:
            datei.write(text)
        return self.fehler(model, "modell_schluessel_doppelt")

    def test_ueber_dateien_hinweg(self):
        self.assertEqual(self.anhaengen("platforms.yaml", "\nmessrechner: \"\"\n").daten["schluessel"], "messrechner")

    def test_in_einer_datei_auch_tiefer(self):
        self.assertEqual(self.anhaengen("abschnitte/messimage.yaml", "messimage: {}\n").daten["schluessel"], "messimage")
        self.assertEqual(self.anhaengen("abschnitte/messimage.yaml", "  kontext: anders\n").daten["schluessel"], "kontext")
        self.assertEqual(self.anhaengen("platforms.yaml", "\nfsck_zeit_s: 1\n").daten["schluessel"], "fsck_zeit_s")


class Unlesbar(Kopie):
    def test_kaputtes_yaml_ist_ein_fehler(self):
        model = self.kopie()
        (model / "abschnitte" / "messimage.yaml").write_text("messimage: {kaputt\n", encoding="utf-8")
        self.fehler(model, "modell_datei_unlesbar")


class Schutz(unittest.TestCase):
    def test_jede_neue_datei_ist_geschuetzt(self):
        platforms = yaml.safe_load((MODEL / "platforms.yaml").read_text(encoding="utf-8"))
        review = next(r for r in platforms["fachreviews"] if r["id"] == "security-org")["pfade"]
        a5 = next(muster for regel, _, muster in zustimmung.AUSSERHALB if regel == "A5")
        for pfad in NEUE:
            with self.subTest(pfad):
                self.assertTrue(integration._gesperrt(pfad), "SPERRLISTE")
                for name, muster in (("security-org", review), ("A5", a5), ("tickets", tickets.GROESSER_PFADE)):
                    self.assertTrue(any(fnmatch.fnmatchcase(pfad, m) for m in muster), name)


if __name__ == "__main__":
    unittest.main()
