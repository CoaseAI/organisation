"""S-911 (F-256, Q-1): Die Nachweiskette gegen Umschreiben sichern.

Teile a bis d laut kette-gutachten.md (Postfach der Grundstruktur, pl-36), dazu die 5 Korrektur-Weigerungen aus testluecken-vorschlaege.md.
Echte Plattformfunktionen in einer Temp-Firma, nichts gemockt, nichts nach laufzeit/ der echten Firma.
Trägt S-911:k1 (F-256:k1): alle Fälle laufen in org-plattform-pytest, keiner wird übersprungen.
Fehlende Daten (Anker, Kopf-Hash, Archiv) ergeben immer rot, nie erfüllt.
"""
import io
import json
import tarfile
import unittest

from hilfe import FirmaTest

import cli
import kern
import nachweis


def _zeilen():
    return [z for z in kern.nachweis_pfad().read_text(encoding="utf-8").split("\n") if z]


def _neu_hashen(eintraege, ab):
    """Ändert nichts am Inhalt, rechnet aber Verkettung und Hash ab Index `ab` bis zum Ende neu, wie es ein Fälscher täte."""
    for i in range(ab, len(eintraege)):
        eintraege[i]["vorher"] = eintraege[i - 1]["hash"] if i else kern.GENESIS
        eintraege[i].pop("hash", None)
        eintraege[i]["hash"] = kern._hash_von(eintraege[i])
    return eintraege


def _schreiben(eintraege):
    kern.nachweis_pfad().write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in eintraege), encoding="utf-8")


def _kopf():
    with kern.lesen() as db:
        zeile = db.execute("SELECT seq, hash FROM nachweis_kopf WHERE id = 1").fetchone()
    return (zeile["seq"], zeile["hash"])


class KetteBasis(FirmaTest):
    def drei(self):
        for n in range(3):
            kern.nachweis("probe.eintrag", {"id": f"X-{n}"})
        self.assertTrue(kern.kette_pruefen()["ok"])
        return [json.loads(z) for z in _zeilen()]


class KopfHash(KetteBasis):
    def test_a_letzte_zeile_geaendert_und_neu_gehasht(self):
        """Teil a: war vor dem Fix rot (ok war True), weil nur die Zahl des Kopfes verglichen wurde."""
        eintraege = self.drei()
        eintraege[-1]["daten"] = {"id": "GEFAELSCHT"}
        _schreiben(_neu_hashen(eintraege, len(eintraege) - 1))
        kette = kern.kette_pruefen()
        self.assertFalse(kette["ok"], kette)
        self.assertEqual(kette["fehler"], "kopf-hash passt nicht")

    def test_b_mittlere_zeile_geaendert_folgehashes_neu(self):
        """Teil b: eine Zeile in der Mitte, alle Hashes und `vorher` bis zum Ende neu gerechnet."""
        eintraege = self.drei()
        eintraege[1]["daten"] = {"id": "GEFAELSCHT"}
        _schreiben(_neu_hashen(eintraege, 1))
        kette = kern.kette_pruefen()
        self.assertFalse(kette["ok"], kette)
        self.assertEqual(kette["fehler"], "kopf-hash passt nicht")

    def test_unveraenderte_kette_bleibt_ok(self):
        self.drei()
        kette = kern.kette_pruefen()
        self.assertEqual((kette["ok"], kette["eintraege"], kette["fehler"]), (True, 3, ""))

    def test_c_abgeschnittene_kette_heilt_nicht_still(self):
        """Teil c: Nach dem Abschneiden der letzten Zeile verweigert der nächste Nachweis, der Kopf bleibt."""
        eintraege = self.drei()
        kopf_vorher = _kopf()
        _schreiben(eintraege[:-1])
        self.assertFalse(kern.kette_pruefen()["ok"])
        with self.assertRaises(kern.Verweigert) as fehler:
            kern.nachweis("probe.nach_abschneiden")
        self.assertEqual(fehler.exception.grund, "kette_kopf_passt_nicht")
        self.assertEqual(_kopf(), kopf_vorher)
        self.assertEqual(len(_zeilen()), 2, "nichts wurde angehängt")

    def test_c_letzte_zeile_umgeschrieben_verweigert_den_schreibweg(self):
        eintraege = self.drei()
        kopf_vorher = _kopf()
        eintraege[-1]["daten"] = {"id": "GEFAELSCHT"}
        _schreiben(_neu_hashen(eintraege, len(eintraege) - 1))
        with self.assertRaises(kern.Verweigert) as fehler:
            kern.nachweis("probe.nach_umschreiben")
        self.assertEqual(fehler.exception.grund, "kette_kopf_passt_nicht")
        self.assertEqual(_kopf(), kopf_vorher)


class SicherungsAnker(KetteBasis):
    def archiv(self, name, zeile):
        ablage = self.home / "sicherung"
        ablage.mkdir(exist_ok=True)
        roh = json.dumps({"format": 1, "hash_kopf": zeile["hash"], "eintraege": zeile["seq"], "pruefsummen": {}}).encode("utf-8")
        with tarfile.open(ablage / name, "w:gz") as tar:
            info = tarfile.TarInfo("manifest.json")
            info.size = len(roh)
            tar.addfile(info, io.BytesIO(roh))

    def test_d_umgeschriebene_zeile_vor_dem_sicherungsstand_macht_pruefen_rot(self):
        """Teil d: Sicherung bei Zeile 2, zwei weitere Nachweise, dann Zeile 1 samt Rest und DB-Kopf neu gehasht: Kopf und Kette passen zueinander,
        nur das Archiv verrät es."""
        eintraege = self.drei()
        self.archiv("firma-20261218T100000Z.tar.gz", eintraege[1])
        for n in range(2):
            kern.nachweis("probe.danach", {"id": f"Y-{n}"})
        self.assertTrue(nachweis.altbestand_zaehlen()["kopf"]["ok"], "vor der Fälschung passt das Archiv")
        alle = [json.loads(z) for z in _zeilen()]
        alle[0]["daten"] = {"id": "GEFAELSCHT"}
        _schreiben(_neu_hashen(alle, 0))
        with kern.transaktion() as db:
            db.execute("UPDATE nachweis_kopf SET seq = ?, hash = ? WHERE id = 1", (alle[-1]["seq"], alle[-1]["hash"]))
        self.assertTrue(kern.kette_pruefen()["ok"], "Kette und Kopf sind in sich stimmig; nur der Anker außerhalb der Datei widerspricht")
        z = nachweis.altbestand_zaehlen()
        self.assertFalse(z["ok"])
        self.assertEqual(z["kopf"]["sicherungen_abweichend"], ["firma-20261218T100000Z.tar.gz"])
        antwort = cli._pruefen(False, True)
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "pruefung_fehlgeschlagen"))


class KorrekturWeigerungen(KetteBasis):
    """Die 5 Weigerungen, je mit genauem Code; die Kette wächst nicht und es entsteht keine Korrektur."""

    def pruefe(self, aufruf, grund):
        self.drei()
        laenge, kopf = len(_zeilen()), _kopf()
        with self.als(None):
            kern.mensch_pruefen("gruender")
            with self.assertRaises(kern.Verweigert) as fehler:
                aufruf()
        self.assertEqual(fehler.exception.grund, grund)
        self.assertEqual(len(_zeilen()), laenge)
        self.assertEqual(_kopf(), kopf)
        self.assertTrue(kern.kette_pruefen()["ok"])
        self.assertEqual([e for e in kern.nachweise_lesen() if e["art"] == nachweis.KORREKTUR_ART], [])

    def test_zu_lang(self):
        liste = [{"seq": n, "klasse": "x"} for n in range(1, nachweis.KORREKTUR_MAX + 2)]
        self.pruefe(lambda: nachweis.korrektur_anhaengen(liste, "Zuordnung"), "korrektur_zu_lang")

    def test_punkt_ungueltig_seq_kein_int(self):
        self.pruefe(lambda: nachweis.korrektur_anhaengen([{"seq": "1", "klasse": "x"}], "Zuordnung"), "korrektur_punkt_ungueltig")

    def test_punkt_ungueltig_seq_null_und_bool(self):
        self.pruefe(lambda: nachweis.korrektur_anhaengen([{"seq": 0, "klasse": "x"}], "Zuordnung"), "korrektur_punkt_ungueltig")
        self.pruefe(lambda: nachweis.korrektur_anhaengen([{"seq": True, "klasse": "x"}], "Zuordnung"), "korrektur_punkt_ungueltig")

    def test_punkt_ungueltig_fremdes_feld(self):
        self.pruefe(lambda: nachweis.korrektur_anhaengen([{"seq": 1, "klasse": "x", "text": "frei"}], "Zuordnung"), "korrektur_punkt_ungueltig")

    def test_datei_zu_gross(self):
        datei = self.home / "gross.csv"
        datei.write_bytes(b"seq,klasse\n" + b"1,x\n" * (nachweis.KORREKTUR_DATEI_MAX // 4 + 1))
        self.pruefe(lambda: nachweis.korrektur_aus_csv(str(datei)), "korrektur_datei_zu_gross")

    def test_grund_zu_lang(self):
        self.pruefe(lambda: nachweis.korrektur_anhaengen([{"seq": 1, "klasse": "x"}], "g" * (nachweis.KORREKTUR_GRUND_MAX + 1)), "grund_zu_lang")


if __name__ == "__main__":
    unittest.main()
