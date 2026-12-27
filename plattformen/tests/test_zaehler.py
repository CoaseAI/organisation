"""S-651 (H-19, A-k21): Jeder Zähler hat Einheit, Rücksetzen und Vererbung. Die Liste der Zähler steht hier von Hand, nicht aus den Daten abgeleitet."""
import copy
import re
import unittest

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import backlog
import kern
import zaehler

ZAEHLER = (
    "story_runde", "gezaehlte_runden", "auto_rueckgaben", "warte_rueckgaben", "rote_folge", "deckel_laeufe", "deckel_usd", "fortsetzungsgrenze",
    "po_fortsetzungen", "claim_fence", "takt_versuche", "notbremse", "bus_schleife", "termin_verschiebungen", "schaetzrunden", "korrektur_features",
    "takt_einarbeitungen", "zaehlung_rueckgaben", "verb_retry", "verb_defer", "verb_repair", "architekt_laeufe", "lauf_tiefe", "feature_wache",
    "takt_durchgang", "isalive_neustart", "isalive_steht", "staffel_ziehungen", "kennungen", "arbeitsplatz_kennungen", "nachweis_folge",
    "sprints_je_etappe", "lehren_je_retro", "sitzung_runden", "rueckgaben_wiederholt", "meinungen", "budget_verbrauch", "zielbudget_verbrauch",
    "wochenbudget_verbrauch", "steuerung_tagesverbrauch", "fsck_versuche", "zielrunden", "zielvorgang_stufe",
)
ANGABEN = ("einheit", "ruecksetzen", "vererbung")


def _zaehlerspalten(daten):
    return {spalte for zeile in daten["zaehler"] for spalte in zeile["spalten"]}


class Tabelle(unittest.TestCase):
    def test_tabelle_gueltig_und_vollstaendig(self):
        self.assertEqual(zaehler.tabellenfehler(), [])
        self.assertEqual(sorted(z["id"] for z in zaehler.pruefen()), sorted(ZAEHLER))

    def test_jeder_zaehler_hat_einheit_ruecksetzen_und_vererbung(self):
        for zeile in zaehler.laden()["zaehler"]:
            for angabe in ANGABEN:
                with self.subTest(zaehler=zeile["id"], angabe=angabe):
                    self.assertTrue(str(zeile.get(angabe) or "").strip())

    def test_negativ_fehlende_angabe_macht_die_tabelle_ungueltig(self):
        """Je Zähler und Angabe: entfernt, leer, nur Leerraum oder kein Text."""
        echt = zaehler.laden()
        for nummer, kennung in enumerate(z["id"] for z in echt["zaehler"]):
            for angabe in ANGABEN:
                for fall in ("entfernt", "", "  ", None, 1):
                    with self.subTest(zaehler=kennung, angabe=angabe, fall=fall):
                        daten = copy.deepcopy(echt)
                        if fall == "entfernt":
                            del daten["zaehler"][nummer][angabe]
                        else:
                            daten["zaehler"][nummer][angabe] = fall
                        self.assertEqual(zaehler.tabellenfehler(daten), [f"{kennung}: {angabe}_fehlt"])
                        with self.assertRaises(kern.Verweigert):
                            zaehler.pruefen(daten)

    def test_negativ_aufbau(self):
        echt = zaehler.laden()
        faelle = (
            (lambda d: d.update(zaehler=[]), "tabelle: zaehler_fehlen"),
            (lambda d: d.pop("keine_zaehler"), "tabelle: keine_zaehler_ungueltig"),
            (lambda d: d["zaehler"].append(copy.deepcopy(d["zaehler"][0])), "story_runde: id_doppelt"),
            (lambda d: d["zaehler"][0].update(sonst="x"), "story_runde: feld_unbekannt:sonst"),
            (lambda d: d["zaehler"][0].update(quelle=[]), "story_runde: quelle_ungueltig"),
            (lambda d: d["zaehler"][0].pop("spalten"), "story_runde: spalten_ungueltig"),
            (lambda d: d["keine_zaehler"].update(doppelt=["eintraege.runde"]), "tabelle: spalte_doppelt:eintraege.runde"),
        )
        for aendern, erwartet in faelle:
            with self.subTest(erwartet=erwartet):
                daten = copy.deepcopy(echt)
                aendern(daten)
                self.assertIn(erwartet, zaehler.tabellenfehler(daten))

    def test_quellen_stehen_im_code(self):
        for zeile in zaehler.pruefen():
            for quelle in zeile["quelle"]:
                with self.subTest(zaehler=zeile["id"], **quelle):
                    code = (PLATTFORMEN_ORDNER / quelle["datei"]).read_text(encoding="utf-8")
                    self.assertRegex(code, rf"\b{re.escape(quelle['symbol'])}\b")

    def test_jede_rueckgabespalte_ist_ein_zaehler(self):
        spalten = {f"eintraege.{r['spalte']}" for r in backlog.EREIGNISSE.values() if r["spalte"]}
        self.assertEqual(spalten - _zaehlerspalten(zaehler.laden()), set())


class Schema(FirmaTest):
    """Ein neuer Zähler in der Datenbank fällt auf: Jede Ganzzahlspalte ist ein Zähler mit den drei Angaben oder mit Grund keiner."""

    def _ganzzahlspalten(self):
        with kern.lesen() as db:
            tabellen = [z[0] for z in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\'")]
            return {f"{t}.{s[1]}" for t in tabellen for s in db.execute(f"PRAGMA table_info({t})") if s[2].upper() == "INTEGER"}

    def test_kommentare_im_schema_ohne_semikolon(self):
        """`_schritt_tabellen` trennt SCHEMA an jedem Semikolon, auch an einem im Kommentar."""
        self.assertEqual([z for z in kern.SCHEMA.splitlines() if ";" in z.partition("--")[2]], [])

    def test_jede_ganzzahlspalte_ist_eingeordnet(self):
        with kern.transaktion():
            pass
        daten = zaehler.laden()
        eingeordnet = _zaehlerspalten(daten) | {s for spalten in daten["keine_zaehler"].values() for s in spalten}
        vorhanden = self._ganzzahlspalten()
        self.assertEqual(sorted(vorhanden - eingeordnet), [], "ohne Einordnung")
        self.assertEqual(sorted(eingeordnet - vorhanden), [], "nicht im Schema")


if __name__ == "__main__":
    unittest.main()
