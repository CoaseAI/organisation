"""S-912 k1: Ein offener Einwand mit sicherheit=1 aus einer früheren Runde sperrt Bericht und Abnahme (S-892/BF-465)."""
import unittest

from hilfe import FirmaTest  # setzt sys.path auf plattformen/

import backlog
import kern
from test_befund_schliessen_sicherheit import SicherheitsbefundSchliessen  # noqa: F401  (S-912 k1, Schließweg: dieselbe gemessene Datei)


class SicherheitsbefundFrueherRunde(FirmaTest):
    def test_sperre_gilt_nur_fuer_offene_sicherheitseinwaende_frueherer_runden(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts) VALUES "
                       "('BF-1', 'S-1', 1, 'einwand', 'k1', 'b', 't', 1, 'a', '2026-01-01T00:00:00+00:00'),"
                       "('BF-2', 'S-1', 1, 'einwand', 'k1', 'b', 't', 0, 'a', '2026-01-01T00:00:01+00:00'),"
                       "('BF-3', 'S-1', 1, 'meinung', '', '', 't', 1, 'a', '2026-01-01T00:00:02+00:00'),"
                       "('BF-4', 'S-1', 2, 'einwand', 'k1', 'b', 't', 1, 'a', '2026-01-01T00:00:03+00:00')")
            self.assertEqual(backlog._sicherheitsbefunde_frueher_offen(db, {"id": "S-1", "runde": 2}), ["BF-1"])
            self.assertEqual(backlog._sicherheitsbefunde_frueher_offen(db, {"id": "S-1", "runde": 1}), [])
            with self.assertRaises(kern.Verweigert) as fehler:
                backlog._kein_einwand(db, {"id": "S-1", "runde": 3})
            self.assertEqual(fehler.exception.grund, "sicherheitsbefund_offen")
            db.execute("UPDATE befunde SET geschlossen = 'L-1' WHERE id IN ('BF-1', 'BF-4')")
            self.assertEqual(backlog._sicherheitsbefunde_frueher_offen(db, {"id": "S-1", "runde": 3}), [])
            backlog._kein_einwand(db, {"id": "S-1", "runde": 3})


if __name__ == "__main__":
    unittest.main()
