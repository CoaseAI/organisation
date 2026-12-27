"""S-728 (F-177, Z-38 A-k22 Rest): T-55 als Regression.

Quelle der Zuordnung: Testkatalog im Vorschlag v2.1 zu Z-37/Z-38, `vorschlag-v2.1.md:595`, vom Architekten in der Sichtung zu S-728 als belegte Quelle für
T-55 benannt. Fall nach dieser Sichtung: zwei Kopien derselben Datenbank, je einmal `takt.faellige_arbeit`, gleiche Liste in gleicher Reihenfolge.

Der Takt ist deterministisch (Kopftext von takt.py): Dieselbe Lage ergibt dieselbe fällige Arbeit und dieselben Übersprünge, in derselben Reihenfolge, gleich
in welcher Kopie die Datenbank liegt. Die Uhr steht für beide Aufrufe auf demselben Zeitpunkt (`kern.jetzt`, M-4). Pfade der Kopie stehen in der Ausgabe
als Platzhalter; verglichen wird der Text der Ausgabe und seine sha256.

Gegenproben: Eine Kopie mit einer abweichenden Zeile (Sperre an einer Story) ergibt eine andere Ausgabe; dieselben Einträge in anderer Reihenfolge ergeben einen
anderen Text. So ist der Vergleich nicht trivial grün.

Nicht hier: Teil (b) von S-728 k1 (gleichnamiges Beispielprodukt der Probefirma), nach der Sichtung des Architekten nicht gebaut."""
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

import test_launcher

import kern
import takt

QUELLE_T55 = "vorschlag-v2.1.md:595"
PLATZHALTER = "<COASE_HOME>"


def _wert(objekt):
    """Für json.dumps: Zeilen als dict, Mengen sortiert, sonst der Text. Nie eine Speicheradresse."""
    if isinstance(objekt, sqlite3.Row):
        return dict(objekt)
    if isinstance(objekt, (set, frozenset)):
        return sorted(objekt, key=str)
    return str(objekt)


def ausgabe_text(ergebnis, home):
    """Die Ausgabe von `faellige_arbeit` als Text: Reihenfolge der Listen bleibt, nur Schlüssel der dicts sind sortiert; der Pfad der Kopie wird Platzhalter."""
    return json.dumps(ergebnis, ensure_ascii=False, sort_keys=True, default=_wert).replace(str(home), PLATZHALTER)


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def inhalt(home):
    """Der ganze Inhalt der Datenbank der Kopie als SQL-Text, zum Vergleich zweier Kopien."""
    db = sqlite3.connect(home / "laufzeit" / "firma.sqlite")
    try:
        return list(db.iterdump())
    finally:
        db.close()


class T55(test_launcher.LauferTest):
    """T-55: zwei Kopien derselben Datenbank, je einmal `faellige_arbeit`, gleiche Liste und Reihenfolge."""

    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="pruefzelle")
        self.budget(einheit="Q")
        # Drei bereite Stories für zwei T-UT: Wer welche bekommt und welche wartet, hängt an der Reihenfolge (wie test_takt.Arbeit).
        self.stories = [self.story_bereit() for _ in range(3)]
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.basis = Path(temp.name).resolve()
        self.fest = kern.jetzt()

    def kopie(self, name):
        """Eine Kopie der Firma: alle Dateien außer der Datenbank, die Datenbank über die Sicherung von SQLite (auch mit offenem WAL vollständig)."""
        ziel = self.basis / name
        shutil.copytree(self.home, ziel, symlinks=True, ignore=shutil.ignore_patterns("firma.sqlite", "firma.sqlite-*"))
        quelle = sqlite3.connect(kern.db_pfad())
        try:
            neu = sqlite3.connect(ziel / "laufzeit" / "firma.sqlite")
            try:
                quelle.backup(neu)
            finally:
                neu.close()
        finally:
            quelle.close()
        return ziel

    def faellig_in(self, home):
        """Einmal `faellige_arbeit` gegen die Kopie, mit derselben Uhr."""
        with mock.patch.dict(os.environ, {"COASE_HOME": str(home)}), mock.patch.object(kern, "jetzt", return_value=self.fest):
            return takt.faellige_arbeit()

    def test_s728_t55_zwei_kopien_gleiche_liste_und_reihenfolge(self):
        a, b = self.kopie("a"), self.kopie("b")
        self.assertNotEqual(a, b)
        stand = inhalt(a)
        self.assertEqual(inhalt(b), stand, "beide Kopien tragen dieselbe Datenbank")

        ergebnis_a = self.faellig_in(a)
        self.assertEqual(inhalt(a), stand, "faellige_arbeit liest nur")
        ergebnis_b = self.faellig_in(b)
        self.assertEqual(inhalt(b), stand, "faellige_arbeit liest nur")

        text_a, text_b = ausgabe_text(ergebnis_a, a), ausgabe_text(ergebnis_b, b)
        self.assertEqual(text_a, text_b, f"T-55 ({QUELLE_T55}): sha256 {sha256(text_a)} gegen {sha256(text_b)}")
        self.assertEqual(sha256(text_a), sha256(text_b))
        arbeit_a, uebersprungen_a = ergebnis_a
        arbeit_b, uebersprungen_b = ergebnis_b
        self.assertEqual([(x["art"], x["agent"], x["gegenstand"]) for x in arbeit_a], [(x["art"], x["agent"], x["gegenstand"]) for x in arbeit_b])
        self.assertEqual([(u.get("gegenstand"), u.get("grund")) for u in uebersprungen_a], [(u.get("gegenstand"), u.get("grund")) for u in uebersprungen_b])

        # Die Lage ist nicht leer: zwei Stories gehen an die beiden T-UT, die dritte wartet auf einen freien.
        umsetzung = [x["gegenstand"] for x in arbeit_a if x["art"] == "umsetzung"]
        self.assertEqual(len(umsetzung), 2, arbeit_a)
        self.assertLessEqual(set(umsetzung), set(self.stories))
        wartet = [u["gegenstand"] for u in uebersprungen_a if u.get("grund") == "kein_freier_ut"]
        self.assertEqual(len(wartet), 1, uebersprungen_a)
        self.assertEqual(set(umsetzung) | set(wartet), set(self.stories))

    def test_s728_t55_gegenprobe_eine_abweichende_zeile_aendert_die_ausgabe(self):
        """Gegenprobe: Die zweite Kopie trägt eine Zeile mehr (eine laufende Sperre an einer vergebenen Story). Dann ist die Ausgabe eine andere."""
        a, c = self.kopie("a"), self.kopie("c")
        ergebnis_a = self.faellig_in(a)
        gesperrt = next(x["gegenstand"] for x in ergebnis_a[0] if x["art"] == "umsetzung")
        ablauf = (self.fest + timedelta(days=1)).isoformat(timespec="seconds")
        with mock.patch.dict(os.environ, {"COASE_HOME": str(c)}), kern.transaktion() as db:
            db.execute("INSERT INTO sperren (agent, gegenstand, run, ablauf) VALUES (?, ?, ?, ?)", ("a1-autor-1", gesperrt, "run-gegenprobe", ablauf))
        self.assertNotEqual(inhalt(a), inhalt(c))

        ergebnis_c = self.faellig_in(c)
        self.assertNotEqual(ausgabe_text(ergebnis_a, a), ausgabe_text(ergebnis_c, c))
        self.assertIn({"gegenstand": gesperrt, "grund": "laeuft"}, ergebnis_c[1])
        self.assertNotIn(gesperrt, [x["gegenstand"] for x in ergebnis_c[0] if x["art"] == "umsetzung"])

    def test_s728_t55_gegenprobe_andere_reihenfolge_ist_eine_andere_ausgabe(self):
        """Gegenprobe zum Vergleich selbst: Dieselben Einträge in anderer Reihenfolge ergeben einen anderen Text und eine andere sha256."""
        a = self.kopie("a")
        arbeit, uebersprungen = self.faellig_in(a)
        self.assertGreaterEqual(len(arbeit), 2, arbeit)
        getauscht = (list(reversed(arbeit)), uebersprungen)
        self.assertNotEqual(sha256(ausgabe_text((arbeit, uebersprungen), a)), sha256(ausgabe_text(getauscht, a)))
