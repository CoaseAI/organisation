"""Eintrag 039, Nachtrag: Prüfumgebung aus gepinnter Sperrdatei, gebaut nur vom Menschen, ohne Netz aus einem lokalen Wheel geprüft."""
import base64
import hashlib
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest

import kern
import pruefumgebung


def wheel(ordner, name="coaseprobe", version="1.0", inhalt="WERT = 42\n"):
    """Ein kleines, reines Python-Wheel, wie pip es installiert."""
    info = f"{name}-{version}.dist-info"
    dateien = {
        f"{name}.py": inhalt,
        f"{info}/METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n",
        f"{info}/WHEEL": "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    zeilen = []
    for pfad, text in dateien.items():
        roh = text.encode("utf-8")
        zeilen.append(f"{pfad},sha256={base64.urlsafe_b64encode(hashlib.sha256(roh).digest()).decode().rstrip('=')},{len(roh)}")
    dateien[f"{info}/RECORD"] = "\n".join(zeilen + [f"{info}/RECORD,,"]) + "\n"
    ziel = Path(ordner) / f"{name}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(ziel, "w") as archiv:
        for pfad, text in dateien.items():
            archiv.writestr(pfad, text)
    return ziel, hashlib.sha256(ziel.read_bytes()).hexdigest()


class Pruefumgebung(FirmaTest):
    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.quelle = temp.name
        self.whl, self.hash = wheel(self.quelle)
        (kern.geruest() / "model").mkdir(parents=True)

    def sperre(self, text):
        pruefumgebung.sperrdatei().write_text(text, encoding="utf-8")

    def test_sperrdatei_form(self):
        h = "a" * 64
        self.assertEqual(pruefumgebung.pakete_lesen(f"# Kopf\nruff==1.0 \\\n    --hash=sha256:{h} \\\n    --hash=sha256:{'b' * 64}\n"), ["ruff==1.0"])
        for falsch in ("ruff==1.0\n", f"ruff>=1.0 --hash=sha256:{h}\n", f"--index-url https://example.invalid\nruff==1.0 --hash=sha256:{h}\n",
                       f"ruff==1.0 --hash=sha256:{h}\nruff==1.1 --hash=sha256:{h}\n", "", f"-e .\nruff==1.0 --hash=sha256:{h}\n"):
            with self.subTest(falsch=falsch):
                self.assertIsNone(pruefumgebung.pakete_lesen(falsch))

    def test_sperrdatei_im_modell_enthaelt_cryptography_mit_abhaengigkeiten(self):
        """S-377 (VZ-3): echte Sperrdatei model/pruefumgebung.txt, ohne Import von cryptography."""
        text = (Path(__file__).resolve().parents[2] / "model" / "pruefumgebung.txt").read_text(encoding="utf-8")
        pakete = pruefumgebung.pakete_lesen(text)
        self.assertIsNotNone(pakete)
        for erwartet in ("cryptography==50.0.2", "cffi==2.1.1", "pycparser==3.12"):
            self.assertIn(erwartet, pakete)
        logisch = text.replace("\\\n", " ")
        for erwartet, anzahl in (("cryptography==50.0.2", 3), ("cffi==2.1.1", 3), ("pycparser==3.12", 1)):
            zeile = next(z for z in logisch.splitlines() if z.startswith(erwartet))
            self.assertEqual(zeile.count("--hash=sha256:"), anzahl, erwartet)

    def test_nur_mensch_und_nur_gueltige_sperrdatei(self):
        self.nein(pruefumgebung.bauen_mensch("gruender", self.quelle), "nur_mensch_im_eigenen_terminal")
        with self.als(None):
            self.nein(pruefumgebung.bauen_mensch("gruender", self.quelle), "keine_sperrdatei")
            self.sperre("coaseprobe==1.0\n")
            self.nein(pruefumgebung.bauen_mensch("gruender", self.quelle), "sperrdatei_ungueltig")
            self.sperre(f"coaseprobe==1.0 --hash=sha256:{self.hash}\n")
            self.nein(pruefumgebung.bauen_mensch("gruender", "/gibt/es/nicht"), "quelle_unbekannt")
            self.nein(pruefumgebung.bauen_mensch("jemand", self.quelle), "kein_mensch")
        self.assertEqual(pruefumgebung.zustand()["grund"], "pruefumgebung_fehlt")

    def test_bauen_ohne_netz_zustand_und_veraltet(self):
        self.sperre(f"coaseprobe==1.0 \\\n    --hash=sha256:{self.hash}\n")
        with self.als(None):
            daten = self.ok(pruefumgebung.bauen_mensch("gruender", self.quelle))
        self.assertEqual(daten["pakete"], ["coaseprobe==1.0"])
        self.assertEqual(daten["ordner"], "laufzeit/pruefumgebung")
        stand = pruefumgebung.zustand()
        self.assertTrue(stand["ok"], stand)
        wert = subprocess.run([stand["python"], "-c", "import coaseprobe; print(coaseprobe.WERT)"], capture_output=True, text=True, timeout=60).stdout.strip()
        self.assertEqual(wert, "42")
        self.assertEqual(self.letzter("pruefumgebung.bauen")["agent"], "mensch:gruender")
        self.assertNotIn(str(self.home), json.dumps(self.letzter("pruefumgebung.bauen")))
        with self.als(None):
            self.assertEqual(self.ok(pruefumgebung.zeigen_mensch())["pakete"], ["coaseprobe==1.0"])
        self.sperre(f"coaseprobe==1.0 --hash=sha256:{self.hash}\n# geändert\n")
        self.assertEqual(pruefumgebung.zustand()["grund"], "pruefumgebung_veraltet")

    def _python_version(self):
        ausgabe = subprocess.run(["python3", "-c", "import sys; print('%d.%d' % sys.version_info[:2])"], env={"PATH": pruefumgebung.PFAD},
                                 capture_output=True, text=True, timeout=60)
        return ausgabe.stdout.strip()

    def test_nicht_passende_python_version_wird_vor_dem_bau_gemeldet(self):
        """S-1462 (Mangel 4): gefunden und verlangt stehen in der Meldung, gebaut wird nichts."""
        self.sperre(f"# Prüfsummen für Linux (Python 3.99).\ncoaseprobe==1.0 --hash=sha256:{self.hash}\n")
        with self.als(None):
            antwort = pruefumgebung.bauen_mensch("gruender", self.quelle)
        self.nein(antwort, "python_falsche_version")
        self.assertIn("3.99", str(antwort))
        self.assertIn(self._python_version() + ".", str(antwort))
        self.assertFalse((kern.laufzeit() / "pruefumgebung.neu").exists())
        self.assertFalse(pruefumgebung.ordner().exists())

    def test_passende_python_version_wird_gebaut(self):
        self.sperre(f"# Prüfsummen für Linux (Python {self._python_version()}).\ncoaseprobe==1.0 --hash=sha256:{self.hash}\n")
        with self.als(None):
            self.ok(pruefumgebung.bauen_mensch("gruender", self.quelle))
        self.assertTrue(pruefumgebung.zustand()["ok"])

    def test_echte_sperrdatei_nennt_ihre_python_version(self):
        text = (Path(__file__).resolve().parents[2] / "model" / "pruefumgebung.txt").read_text(encoding="utf-8")
        self.assertEqual(pruefumgebung.verlangt_python(pruefumgebung.STANDARD, text), "3.14")

    def _liste_312(self):
        datei = kern.geruest() / "model" / "pruefumgebung-3.12.txt"
        datei.write_text(f"# zweite Liste\ncoaseprobe==1.0 --hash=sha256:{self.hash}\n", encoding="utf-8")
        return datei

    def _gruendung(self, quelle="paket"):
        kern.laufzeit().mkdir(parents=True, exist_ok=True)
        (kern.laufzeit() / "gruendung.json").write_text(json.dumps({"quelle": quelle}), encoding="utf-8")

    def test_firma_aus_dem_paket_waehlt_bei_python_312_die_312_liste(self):
        """S-1473 (k1)."""
        liste = self._liste_312()
        self._gruendung()
        with mock.patch.object(pruefumgebung, "_system_python", return_value="3.12"):
            self.assertEqual(pruefumgebung.sperrdatei(), liste)
            self.assertEqual(pruefumgebung.verlangt_python(pruefumgebung.STANDARD, ""), "3.12")
        with mock.patch.object(pruefumgebung, "_system_python", return_value="3.14"):
            self.assertEqual(pruefumgebung.sperrdatei().name, "pruefumgebung.txt")

    def test_ohne_gruendung_aus_dem_paket_bleibt_die_wahl(self):
        """S-1473 (k4): die laufende Firma hat keine `gruendung.json` mit `quelle: paket`."""
        self._liste_312()
        with mock.patch.object(pruefumgebung, "_system_python", return_value="3.12"):
            self.assertEqual(pruefumgebung.sperrdatei().name, "pruefumgebung.txt")
            self._gruendung(quelle="anderes")
            self.assertEqual(pruefumgebung.sperrdatei().name, "pruefumgebung.txt")

    def test_zustand_der_312_umgebung_verlangt_python_312(self):
        liste = self._liste_312()
        self._gruendung()
        (pruefumgebung.ordner() / "bin").mkdir(parents=True)
        programm = pruefumgebung.ordner() / "bin" / "python3"
        programm.write_text("", encoding="utf-8")
        programm.chmod(0o755)
        marke = pruefumgebung.ordner() / pruefumgebung.MARKE
        sperre = hashlib.sha256(liste.read_bytes()).hexdigest()
        with mock.patch.object(pruefumgebung, "_system_python", return_value="3.12"):
            marke.write_text(json.dumps({"sperre": sperre, "python": "3.12.3"}), encoding="utf-8")
            self.assertTrue(pruefumgebung.zustand()["ok"])
            marke.write_text(json.dumps({"sperre": sperre, "python": "3.14.0"}), encoding="utf-8")
            self.assertEqual(pruefumgebung.zustand()["grund"], "pruefumgebung_falsches_python")

    def test_echte_312_liste_hat_dieselben_versionen(self):
        """S-1473 (k1): jedes Werkzeug aus pruefumgebung.txt steht in gleicher Version in pruefumgebung-3.12.txt, auch PyYAML."""
        modell = Path(__file__).resolve().parents[2] / "model"
        standard = set(pruefumgebung.pakete_lesen((modell / "pruefumgebung.txt").read_text(encoding="utf-8")))
        fest = set(pruefumgebung.pakete_lesen((modell / "pruefumgebung-3.12.txt").read_text(encoding="utf-8")))
        self.assertIn("pyyaml==6.0.3", fest)
        self.assertEqual(standard - fest, set())

    def test_falsche_pruefsumme_laesst_die_alte_umgebung_stehen(self):
        self.sperre(f"coaseprobe==1.0 --hash=sha256:{self.hash}\n")
        with self.als(None):
            self.ok(pruefumgebung.bauen_mensch("gruender", self.quelle))
        self.sperre(f"coaseprobe==1.0 --hash=sha256:{'0' * 64}\n")
        with self.als(None):
            self.nein(pruefumgebung.bauen_mensch("gruender", self.quelle), "installation_fehlgeschlagen")
        self.assertTrue((pruefumgebung.ordner() / "bin" / "python3").exists(), "Die alte Umgebung bleibt")
        self.assertFalse((kern.laufzeit() / "pruefumgebung.neu").exists())
        self.assertEqual(pruefumgebung.zustand()["grund"], "pruefumgebung_veraltet")

    def test_sicherung_laesst_die_umgebung_aus(self):
        import sicherung
        self.assertIn("pruefumgebung", sicherung.LAUFZEIT_OHNE)

    def test_cli(self):
        import cli
        self.sperre(f"coaseprobe==1.0 --hash=sha256:{self.hash}\n")
        with self.als(None):
            self.assertEqual(cli.main(["pruefumgebung", "zeigen"]), 0)
            self.assertEqual(cli.main(["pruefumgebung", "bauen", "--quelle", self.quelle]), 0)
        self.assertTrue(pruefumgebung.zustand()["ok"])


ERSATZ_PYTEST = """import pathlib, sys
print("venv=" + ("ja" if sys.prefix != sys.base_prefix else "nein"))
HUELLE = %r
laufzeit = pathlib.Path(sys.prefix).parent
if HUELLE:
    # U5, in der Hülle des Prüflaufs: Prefix und Laufzeit der Probe liegen im beschreibbaren Platz der äußeren Hülle. Gemessen wird dasselbe Profil
    # an der Marke: ihr Ordner ist nicht beschreibbar, `marke/nein` nicht lesbar (Lesen der Datei, kette wie liste).
    marke = pathlib.Path(HUELLE)
    schreibziel = lambda: (marke / "geschrieben").write_text("x")
    lesen = (("kette", lambda: (marke / "nein").read_text()), ("liste", lambda: (marke / "nein").read_bytes()))
else:
    schreibziel = lambda: (pathlib.Path(sys.prefix) / "geschrieben").write_text("x")
    lesen = (("kette", lambda: (laufzeit / "nachweis.jsonl").read_text()), ("liste", lambda: list(laufzeit.iterdir())))
try:
    schreibziel()
    print("schreiben=offen")
except OSError:
    print("schreiben=gesperrt")
for name, versuch in lesen:
    try:
        versuch()
        print(name + "=offen")
    except OSError:
        print(name + "=gesperrt")
sys.exit(0 if pathlib.Path("probe.txt").exists() else 1)
"""


def ersatz_pytest():
    """Der Ersatz-Test; in der Hülle eines Prüflaufs (Marke) mit der Marke als Ziel der Sperren, sonst mit Prefix und Laufzeit."""
    import prueflauf
    marke = prueflauf.huelle_marke()
    return ERSATZ_PYTEST % (str(marke) if marke is not None else "")


def _sandbox_da():
    import prueflauf
    return prueflauf.sandbox_art() is not None


import unittest  # noqa: E402

from test_prueflauf import PrueflaufTest  # noqa: E402


@unittest.skipUnless(_sandbox_da(), "keine Sandbox auf diesem Rechner")
class ImPrueflauf(PrueflaufTest):
    """Eine Prüfung mit `umgebung: pruefumgebung` läuft mit dem Python der Prüfumgebung, die die Sandbox nur lesen darf."""

    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.quelle = temp.name
        _, self.hash = wheel(self.quelle, name="pytest", version="0.0.1", inhalt=ersatz_pytest())
        (kern.geruest() / "model").mkdir(parents=True, exist_ok=True)
        pruefumgebung.sperrdatei().write_text(f"pytest==0.0.1 --hash=sha256:{self.hash}\n", encoding="utf-8")
        self.modell_mit({"id": "pytest-pu", "art": "test", "befehl": ["python3", "-m", "pytest"], "zeitlimit_s": 60, "umgebung": "pruefumgebung"})
        self.produkt()

    def story(self):
        import backlog
        story = self.story_bereit(pruefung="pytest-pu")
        self.berichten(story, {"probe.txt": "Probe\n"})
        return story

    def test_ohne_umgebung_kein_gruen(self):
        import prueflauf
        story = self.story()
        daten = self.ok(prueflauf.ausfuehren(story))
        self.assertEqual(daten["ergebnis"], "fehler")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT grund FROM prueflaeufe WHERE story = ?", (story,)).fetchone()["grund"], "pruefumgebung_fehlt")

    def test_mit_umgebung_gruen_und_nur_lesbar(self):
        import prueflauf
        with self.als(None):
            self.ok(pruefumgebung.bauen_mensch("gruender", self.quelle))
        story = self.story()
        daten = self.ok(prueflauf.ausfuehren(story))
        with kern.lesen() as db:
            zeile = dict(db.execute("SELECT ergebnis, grund, ausgabe FROM prueflaeufe WHERE story = ?", (story,)).fetchone())
        self.assertEqual(daten["ergebnis"], "gruen", zeile)
        self.assertIn("venv=ja", zeile["ausgabe"])
        self.assertIn("schreiben=gesperrt", zeile["ausgabe"])
        self.assertTrue((kern.laufzeit() / "nachweis.jsonl").exists())
        self.assertIn("kette=gesperrt", zeile["ausgabe"])
        self.assertIn("liste=gesperrt", zeile["ausgabe"])
        self.assertFalse((pruefumgebung.ordner() / "geschrieben").exists())
