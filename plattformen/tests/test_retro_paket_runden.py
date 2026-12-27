"""S-1641: Das Retro-Paket eines großen Ziels ist in den Zügen eines Beitrags (`sitzung.MAX_TURNS_BEITRAG`) erreichbar."""
import json
import re

import test_c_k9_retro as k9  # zuerst: `hilfe` setzt den Pfad zu den Plattformen

import kern
import retro_kaskade
import sitzung

NACHRICHTEN, RUECKGABEN = 8000, 40
ANDERE = ("planung", "ergebnis", "entscheidungen", "massnahmen", "unten", "nachtraege")


class GrossesPaket(k9.Kaskade):
    def retro_mit_grossem_weg(self):
        self.grundlinie()
        self.daten = self.zwei_ziele_abgeschlossen()
        story = self.daten["sa"]
        with kern.transaktion() as db:
            db.executemany("INSERT INTO nachrichten (id, von, an, code, decke, vorgang, frist, fingerprint, status, erstellt) "
                           "VALUES (?, 'a1-po', 'a1-autor-1', 'info.system.notice', 'inform', ?, '', ?, 'erledigt', ?)",
                           [(f"N-9{i:05d}", story, f"f{i}", f"2026-11-01T00:{i // 600:02d}:{i // 10 % 60:02d}+00:00") for i in range(NACHRICHTEN)])
            db.executemany("INSERT INTO rueckgaben (id, eintrag, runde, art, von, ts) VALUES (?, ?, 1, 'sonstiges', 'a1-po', '2026-01-01T00:00:00+00:00')",
                           [(f"RG-9{i:05d}", story) for i in range(RUECKGABEN)])
        termin = self.takt_anlegen(self.schnitt)[0]
        with kern.lesen() as db:
            ganz = retro_kaskade.kaskadenpaket(db, self.daten["za"], "A1", "team", kern.modell())
        pfad = self.home / "laufzeit" / "retro" / kern.nachweis_zeile("retro.anlegen", termin)["daten"]["paket"]
        return termin, ganz, pfad

    def test_nur_weg_wird_gekuerzt_mit_marke(self):
        termin, ganz, pfad = self.retro_mit_grossem_weg()
        self.assertGreaterEqual(len(retro_kaskade._text(ganz).encode("utf-8")), 1_100_000, "Ausgangspaket mindestens 1,1 MB")
        paket = self.paket(termin)  # prüft auch die Prüfsumme
        self.assertLessEqual(pfad.stat().st_size, retro_kaskade.PAKET_MAX_BYTES)
        for abschnitt in ANDERE:
            self.assertEqual(paket[abschnitt], ganz[abschnitt], abschnitt)
        marke = paket["gekuerzt"]["weg"]
        self.assertEqual((marke["von"], marke["weggelassen"]), (len(ganz["weg"]), len(ganz["weg"]) - len(paket["weg"])))
        self.assertGreater(marke["weggelassen"], 0)
        behalten = {z["kennung"] for z in paket["weg"]}
        self.assertLessEqual({f"RG-9{i:05d}" for i in range(RUECKGABEN)}, behalten, "Rückgaben bleiben zuerst")
        self.assertIn(f"N-9{NACHRICHTEN - 1:05d}", behalten, "die jüngste Nachricht bleibt")
        self.assertNotIn("N-900000", behalten, "die älteste fällt")

    def test_jeder_abschnitt_ist_je_block_erreichbar(self):
        termin, _, pfad = self.retro_mit_grossem_weg()
        paket = self.paket(termin)
        zeilen = pfad.read_text(encoding="utf-8").splitlines()
        for runde, (block, abschnitte) in enumerate(retro_kaskade.BLOECKE, 1):
            with self.subTest(block=block):
                auftrag = sitzung._prompt(self.termin(termin), runde, "")
                self.assertIn("Der Abschnitt weg ist gekürzt", auftrag)
                aufrufe = [(int(o), int(n)) for o, n in re.findall(r"offset=(\d+) limit=(\d+)", auftrag)]
                self.assertTrue(aufrufe)
                self.assertLess(len(aufrufe), sitzung.MAX_TURNS_BEITRAG, "auch einzeln gelesen bleibt ein Zug für den Beitrag")
                gelesen = []
                for offset, limit in aufrufe:
                    teil = zeilen[offset - 1:offset - 1 + limit]
                    self.assertLessEqual(sum(len(z.encode("utf-8")) + 8 for z in teil), retro_kaskade.LESE_BYTES)
                    gelesen += teil
                eintraege = [json.loads(z.strip().rstrip(",")) for z in gelesen if z.startswith("  {")]
                kennungen = {e["kennung"] for e in eintraege}
                for abschnitt in abschnitte:
                    self.assertLessEqual({z["kennung"] for z in paket[abschnitt]}, kennungen, abschnitt)
                    if paket[abschnitt]:
                        self.assertRegex(auftrag, rf"\b{abschnitt} \d+-\d+")

    def test_kleines_paket_bleibt_ganz(self):
        termin = self.team_retro()
        self.assertNotIn("gekuerzt", self.paket(termin))
        auftrag = sitzung._prompt(self.termin(termin), 2, "")
        self.assertNotIn("gekürzt", auftrag)
        self.assertRegex(auftrag, r"offset=\d+ limit=\d+")

    def test_grosse_andere_abschnitte_entfallen_nicht(self):
        planung = [{"kennung": f"S-{i}", "status": "abgenommen" * 5} for i in range(3000)]
        weg = [{"kennung": f"N-{i}", "ts": f"{i:06d}"} for i in range(3000)]
        paket = retro_kaskade._weg_kuerzen({"planung": planung, "weg": weg})
        self.assertEqual(paket["planung"], planung)
        self.assertTrue(paket["weg"])
        self.assertLessEqual(len(retro_kaskade._text({"weg": paket["weg"]}).encode("utf-8")), retro_kaskade.WEG_MIN_BYTES + 100)
        self.assertEqual(paket["gekuerzt"]["weg"]["weggelassen"], len(weg) - len(paket["weg"]))
