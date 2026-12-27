"""S-1036 (Z-41 k5, F-249): Kettenereignis `aussen.live_abgleich` und CLI-Verb `aussen live-abgleichen` (Teilmaß K14, Lesart A, vorgabe.md §K14).

`aussen.live_abgleichen` liest <ablage_go>/<AS-n>/live/ selbst zurück und rechnet die sha256 je Datei neu; gleich ist DECIDED, jede Abweichung (geänderte, fehlende,
zusätzliche Datei, Symlink) REFUSED `live_abweichung`. Die Zählung in internes Dokument (k14) prüft internes Dokument."""
import os
import shutil

import test_go

import aussen
import cli


class LiveAbgleich(test_go.GoTest):
    def abgeschlossen(self, abschliessen=True):
        """go-Schritt mit Go, abgelegt (und abgeschlossen); liefert (Kennung, Ordner <ablage>/<AS-n>)."""
        ablage = self.ablage()
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        self.ok(self.mensch(aussen.ablegen_mensch, "gruender", kennung))
        if abschliessen:
            self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, notiz="übertragen"))
        return kennung, ablage / kennung

    def live_kopieren(self, ort):
        shutil.copytree(ort / "paket", ort / "live")
        return ort / "live"

    def abgleichen(self, kennung):
        with self.als("a1-po"):
            return aussen.live_abgleichen(kennung)

    def ereignisse(self):
        return [e for e in self.kette() if e["art"] == "aussen.live_abgleich"]

    def test_gleich_ist_decided_und_steht_in_der_kette(self):
        kennung, ort = self.abgeschlossen()
        self.live_kopieren(ort)
        daten = self.ok(self.abgleichen(kennung))
        self.assertEqual((daten["id"], daten["abweichungen"], daten["dateien"]), (kennung, 0, 2))
        eintrag = self.ereignisse()[-1]
        self.assertEqual((eintrag["ergebnis"], eintrag["daten"]["id"], eintrag["daten"]["abweichungen"], eintrag["daten"]["quelle"]), ("DECIDED", kennung, 0, "plattform"))
        self.assertEqual(eintrag["daten"]["paket_sha256"], self.zeile(kennung)["go_sha256"])
        self.assertTrue(all(d["live_sha256"] == d["paket_sha256"] for d in eintrag["daten"]["dateien"]))
        self.assertNotIn(str(ort), str(eintrag))

    def test_geaenderte_datei_ist_abweichung(self):
        kennung, ort = self.abgeschlossen()
        live = self.live_kopieren(ort)
        (live / "bilder" / "logo.bin").write_bytes(b"anders")
        antwort = self.nein(self.abgleichen(kennung), "live_abweichung")
        self.assertEqual(antwort["daten"]["abweichungen"], 1)
        eintrag = self.ereignisse()[-1]
        self.assertEqual((eintrag["ergebnis"], eintrag["daten"]["abweichungen"]), ("REFUSED", 1))

    def test_fehlende_datei_ist_abweichung(self):
        kennung, ort = self.abgeschlossen()
        live = self.live_kopieren(ort)
        (live / "bilder" / "logo.bin").unlink()
        self.nein(self.abgleichen(kennung), "live_abweichung")
        fehlend = [d for d in self.ereignisse()[-1]["daten"]["dateien"] if d["live_sha256"] == "fehlt"]
        self.assertEqual([d["datei"] for d in fehlend], ["bilder/logo.bin"])

    def test_zusaetzliche_datei_ist_abweichung(self):
        kennung, ort = self.abgeschlossen()
        live = self.live_kopieren(ort)
        (live / "extra.html").write_text("<p>neu</p>\n", encoding="utf-8")
        self.nein(self.abgleichen(kennung), "live_abweichung")
        zusatz = [d for d in self.ereignisse()[-1]["daten"]["dateien"] if d["paket_sha256"] == ""]
        self.assertEqual([d["datei"] for d in zusatz], ["extra.html"])

    def test_symlink_ist_abweichung(self):
        kennung, ort = self.abgeschlossen()
        live = self.live_kopieren(ort)
        ziel = live / "bilder" / "logo.bin"
        inhalt = ziel.read_bytes()
        ziel.unlink()
        (ort / "aussen.bin").write_bytes(inhalt)  # derselbe Inhalt, aber als Verweis: zählt nicht
        os.symlink(ort / "aussen.bin", ziel)
        self.nein(self.abgleichen(kennung), "live_abweichung")
        self.assertEqual([d["live_sha256"] for d in self.ereignisse()[-1]["daten"]["dateien"] if d["datei"] == "bilder/logo.bin"], ["symlink"])

    def test_verlinkter_live_ordner_ist_abweichung(self):
        kennung, ort = self.abgeschlossen()
        shutil.copytree(ort / "paket", ort.parent / "woanders")
        os.symlink(ort.parent / "woanders", ort / "live")
        self.nein(self.abgleichen(kennung), "live_abweichung")

    def test_ohne_live_ordner_ist_abweichung(self):
        kennung, _ = self.abgeschlossen()
        antwort = self.nein(self.abgleichen(kennung), "live_abweichung")
        self.assertEqual(antwort["daten"]["abweichungen"], 2)

    def test_live_wird_nie_geschrieben(self):
        kennung, ort = self.abgeschlossen()
        live = self.live_kopieren(ort)
        vorher = sorted((p.relative_to(live).as_posix(), p.stat().st_mtime_ns) for p in live.rglob("*"))
        self.ok(self.abgleichen(kennung))
        self.assertEqual(sorted((p.relative_to(live).as_posix(), p.stat().st_mtime_ns) for p in live.rglob("*")), vorher)

    def test_letztes_ereignis_gilt_nach_behobener_abweichung(self):
        kennung, ort = self.abgeschlossen()
        live = self.live_kopieren(ort)
        (live / "bilder" / "logo.bin").write_bytes(b"anders")
        self.nein(self.abgleichen(kennung), "live_abweichung")
        shutil.copyfile(ort / "paket" / "bilder" / "logo.bin", live / "bilder" / "logo.bin")
        self.ok(self.abgleichen(kennung))
        self.assertEqual([e["ergebnis"] for e in self.ereignisse()], ["REFUSED", "DECIDED"])

    def test_nur_abgeschlossener_go_schritt_mit_ablage(self):
        kennung, ort = self.abgeschlossen(abschliessen=False)
        self.live_kopieren(ort)
        self.nein(self.abgleichen(kennung), "status_falsch")
        andere = self.ok(self.anlegen("a1-po", self.story, art="probe"))["id"]
        self.nein(self.abgleichen(andere), "art_falsch")
        self.nein(self.abgleichen("AS-999"), "aussenschritt_unbekannt")
        self.assertEqual(self.ereignisse(), [])

    def test_cli_verb_ist_angemeldet(self):
        with open(cli.__file__, encoding="utf-8") as datei:
            quelle = datei.read()
        self.assertIn('"live-abgleichen"', quelle)
        self.assertIn("aussen.live_abgleichen(a.id)", quelle)
        self.assertIn("aussen.live-abgleichen", cli.OHNE_MENSCH)
