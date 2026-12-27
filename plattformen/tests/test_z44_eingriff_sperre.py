"""S-876 (Z-44): k9-Schalter `eingriff_sperre`. Ausgeliefert aus, nur im Terminal des Gründers schaltbar. An verweigert `bericht_abgeben` (fertig) bei
aendert/nicht_angekuendigt (`eingriff_nicht_angekuendigt`), nicht bei unklar. Aus bleibt der Abgleich ein Hinweis."""
from test_prueflauf import GIT_ICH, PRODUKT, PrueflaufTest

import backlog
import eingriff
import kern


class SperreRein(PrueflaufTest):
    """`eingriff.sperre_pruefen` ohne Arbeitsbaum, nur auf Befunden."""

    def pruefen(self, befunde):
        with kern.lesen() as db:
            eingriff.sperre_pruefen(db, befunde)

    def test_schalter_ist_registriert_und_ausgeliefert_aus(self):
        self.assertIn(backlog.EINGRIFF_SPERRE_SCHALTER, backlog.K9_SCHALTER)
        self.assertEqual(backlog.EINGRIFF_SPERRE_SCHALTER, "eingriff_sperre")
        self.assertFalse(backlog.schalter_an(backlog.EINGRIFF_SPERRE_SCHALTER))

    def test_aus_sperrt_nie(self):
        self.pruefen([{"feld": "aendert", "grund": "nicht_angekuendigt", "wert": "p/a.txt"}])

    def test_an_verweigert_nur_nicht_angekuendigt(self):
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.EINGRIFF_SPERRE_SCHALTER, "Probe S-876"))
        with self.assertRaises(kern.Verweigert) as r:
            self.pruefen([{"feld": "aendert", "grund": "nicht_angekuendigt", "wert": "p/a.txt"}])
        self.assertEqual(r.exception.grund, "eingriff_nicht_angekuendigt")
        for befund in ({"feld": "aendert", "grund": "unklar", "wert": "etwas"}, {"feld": "aendert", "grund": "nicht_geaendert", "wert": "x"},
                       {"feld": "braucht", "grund": "braucht_fehlt", "wert": "y"}, {"feld": "alle", "grund": "unlesbar", "wert": "p"}):
            with self.subTest(befund=befund):
                self.pruefen([befund])
        self.pruefen(None)
        self.pruefen([])


class SperreAmBericht(PrueflaufTest):
    def bericht(self, schalter_an):
        self.produkt()
        sid = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET aendert = 'README.md', erzeugt = 'keine', braucht = 'keine' WHERE id = ?", (sid,))
        if schalter_an:
            with self.als(None):
                self.ok(backlog.k9_einschalten_mensch("gruender", backlog.EINGRIFF_SPERRE_SCHALTER, "Probe S-876"))
        return sid

    def test_aus_bericht_geht_mit_befund(self):
        sid = self.bericht(False)
        self.berichten(sid, {"a.txt": "A\n"})
        befunde = self.ok(backlog.lesen_voll(sid))["eingriff_abgleich"][0]["befunde"]
        self.assertIn(("aendert", "nicht_angekuendigt"), [(b["feld"], b["grund"]) for b in befunde])

    def test_an_bericht_wird_verweigert(self):
        sid = self.bericht(True)
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(sid))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(sid, fence, PRODUKT))["ordner"]
        (ordner / "a.txt").write_text("A\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", f"Story {sid}")
        with self.als("a1-autor-1"):
            antwort = backlog.bericht_abgeben(sid, fence, "fertig", ["commit"])
        self.assertIn("eingriff_nicht_angekuendigt", str(antwort))
        self.assertEqual(self.ok(backlog.lesen_voll(sid))["eingriff_abgleich"], [])
