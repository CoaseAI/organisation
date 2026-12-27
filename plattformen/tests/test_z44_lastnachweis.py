"""Z-44 (S-865): Schwelle des Lastnachweises als Daten, Prüfung gegen last.db (nur lesend), fail-closed."""
import hashlib
from unittest import mock

from hilfe import FirmaTest

import kern
import lastschreiber


def _modell(wert="fehlt"):
    platforms = {} if wert == "fehlt" else {"lastnachweis_schwelle_last1": wert}
    return mock.patch.object(kern, "modell", return_value={"platforms": platforms})


class Lastnachweis(FirmaTest):
    def test_schwelle_ohne_wert_ist_none_und_kein_ls_gilt(self):
        erste = lastschreiber.einmal(last1=1000.0)
        with _modell():
            self.assertIsNone(lastschreiber.schwelle())
            self.assertFalse(lastschreiber.ls_gilt(erste))

    def test_ausgeliefertes_modell_hat_den_wert_des_gruenders(self):
        # S-869: Werte-Termin 19.12.2026 (AS-484), V-34: 30
        from pathlib import Path
        text = (Path(__file__).resolve().parents[2] / "model" / "platforms.yaml").read_text(encoding="utf-8")
        zeilen = [z for z in text.splitlines() if z.startswith("lastnachweis_schwelle_last1")]
        self.assertEqual(zeilen, ["lastnachweis_schwelle_last1: 30"])

    def test_ungueltige_werte_zaehlen_als_nicht_gesetzt(self):
        for wert in (None, True, 0, -1, "4", float("inf"), float("nan")):
            with _modell(wert):
                self.assertIsNone(lastschreiber.schwelle(), wert)

    def test_extreme_werte_werfen_nicht(self):
        with _modell(10 ** 400):
            self.assertIsNone(lastschreiber.schwelle())
        lastschreiber.einmal(last1=9.0)
        for grenze in (None, True, "4", [1]):
            self.assertFalse(lastschreiber.ls_gilt("LS-1", grenze), grenze)
        self.assertFalse(lastschreiber.ls_gilt("LS-" + "9" * 40, 1.0))

    def test_prueflauf_nimmt_nur_gueltigen_nachweis(self):
        import prueflauf
        kennung = lastschreiber.einmal(last1=9.0)
        with _modell():
            self.assertFalse(prueflauf.suite_infra_grund("zeitlimit", kennung))
        with _modell(4):
            self.assertTrue(prueflauf.suite_infra_grund("zeitlimit", kennung))
            for nein in (True, "LS-999999", "LS-1x", None):
                self.assertFalse(prueflauf.suite_infra_grund("zeitlimit", nein), nein)
        with _modell(20):
            self.assertFalse(prueflauf.suite_infra_grund("zeitlimit", kennung))

    def test_schwelle_gesetzt(self):
        with _modell(4):
            self.assertEqual(lastschreiber.schwelle(), 4.0)

    def test_ueber_unter_gleich_und_unbekannt(self):
        unter, gleich, ueber = (lastschreiber.einmal(last1=x) for x in (3.0, 4.0, 5.0))
        with _modell(4):
            self.assertFalse(lastschreiber.ls_gilt(unter))
            self.assertFalse(lastschreiber.ls_gilt(gleich))
            self.assertTrue(lastschreiber.ls_gilt(ueber))
            for falsch in ("LS-99", "LS-0", "LS-", "LS-1x", "ls-3", "3", None, 3, "LS-٣"):
                self.assertFalse(lastschreiber.ls_gilt(falsch), falsch)

    def test_ohne_last_db_kein_nachweis_und_nichts_angelegt(self):
        with _modell(1):
            self.assertFalse(lastschreiber.ls_gilt("LS-1"))
        self.assertFalse((kern.laufzeit() / "last" / "last.db").exists())

    def test_last_db_wird_nur_gelesen(self):
        kennung = lastschreiber.einmal(last1=9.0)
        pfad = kern.laufzeit() / "last" / "last.db"
        vorher = hashlib.sha256(pfad.read_bytes()).hexdigest()
        with _modell(1):
            self.assertTrue(lastschreiber.ls_gilt(kennung))
            self.assertFalse(lastschreiber.ls_gilt("LS-2"))
        self.assertEqual(hashlib.sha256(pfad.read_bytes()).hexdigest(), vorher)
        self.assertEqual(len(lastschreiber.eintraege()), 1)
