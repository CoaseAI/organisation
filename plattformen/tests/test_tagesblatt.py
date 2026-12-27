"""0.15.0, Baustein d (Spec D2): Tagesblatt an Gruender, je UTC-Tag einmal, mit Nachholen, auch unter STOP und Notbremse."""
import contextlib
import io
from datetime import datetime, timedelta, timezone
from unittest import mock

from hilfe import FirmaTest

import backlog
import bus
import kern
import launcher
import tagesblatt
import takt

GRUENDUNG = datetime(2026, 11, 10, 10, 0, tzinfo=timezone.utc)


def um(zeit):
    return mock.patch.object(kern, "jetzt", return_value=zeit)


def tag(n):
    return (GRUENDUNG.date() + timedelta(days=n)).isoformat()


class Tagesblatt(FirmaTest):
    def setUp(self):
        super().setUp()
        with um(GRUENDUNG):
            self.ziel = self.ziel_bereit()  # der erste Eintrag der Kette: Gründungstag

    def blaetter(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT von, an, code, decke, vorgang, inhalt FROM nachrichten WHERE an = 'gruender' AND vorgang LIKE 'tagesblatt:%' "
                                          "ORDER BY rowid"))

    def marken(self):
        with kern.lesen() as db:
            return {z["schluessel"]: (z["anzahl"], z["gemeldet"]) for z in db.execute("SELECT * FROM takt_versuche WHERE schluessel LIKE 'tagesblatt:%'")}

    def test_einmal_je_tag_unter_takt(self):
        with um(GRUENDUNG + timedelta(hours=2)):
            self.story_abgenommen(self.feature_bereit(self.ziel))
            self.assertIsNone(tagesblatt.pflegen(), "der laufende Tag kommt erst am Folgetag")
        with um(GRUENDUNG + timedelta(days=1)):
            vorher = kern.kontext_oder_none()
            self.assertEqual(tagesblatt.pflegen(), f"Tagesblatt {tag(0)}")
            self.assertEqual(kern.kontext_oder_none(), vorher, "der Kontext des Takts bleibt im Blatt")
            self.assertIsNone(tagesblatt.pflegen(), "einmal je Tag")
        blaetter = self.blaetter()
        self.assertEqual([(b["von"], b["code"], b["decke"], b["vorgang"]) for b in blaetter], [("takt", "info.system.notice", "auto", f"tagesblatt:{tag(0)}")])
        inhalt = blaetter[0]["inhalt"]
        self.assertIn(f"- Am {tag(0)}: abgenommen 1 Stories, verworfen 0, zurückgegeben 0", inhalt)
        self.assertIn("- Lage jetzt: ", inhalt)
        self.assertIn(f"- Ziel {self.ziel} · Umsetzung 100 % (1 von 1 Stories)", inhalt)
        datei = kern.laufzeit() / "dashboards" / f"tagesblatt-{tag(0)}.md"
        self.assertEqual(datei.read_text(encoding="utf-8"), inhalt)
        self.assertEqual(self.marken(), {f"tagesblatt:{tag(0)}": (1, 0)}, "gemeldet 0: keine Anzeige, die Ampel bleibt")
        nachweis = self.letzter("takt.tagesblatt")
        self.assertEqual((nachweis["agent"], nachweis["art_akteur"], nachweis["daten"]["tag"]), ("takt", "plattform", tag(0)))
        self.assertTrue(nachweis["herkunft"].startswith("takt:"))
        self.assertNotIn(str(self.home), str(nachweis))

    def test_erstes_mal_nur_der_vortag_dann_nachholen(self):
        with um(GRUENDUNG + timedelta(days=5)):
            self.assertTrue(tagesblatt.pflegen().startswith(f"Tagesblatt {tag(4)};"), "dazu fehlt die Token-Lieferung des Architekten")
        self.assertEqual(self.marken(), {**{f"tagesblatt:{tag(n)}": (0, 0) for n in range(4)}, f"tagesblatt:{tag(4)}": (1, 0)})
        with um(GRUENDUNG + timedelta(days=9)):  # der Takt stand drei Tage still
            self.assertTrue(tagesblatt.pflegen().startswith(f"Tagesblatt {tag(5)}, {tag(6)}, {tag(7)}, {tag(8)}"))
        blaetter = self.blaetter()
        self.assertEqual([b["vorgang"] for b in blaetter], [f"tagesblatt:{tag(n)}" for n in (4, 5, 6, 7, 8)])
        self.assertIn(f"Nachgeholt. Den Stand von jetzt zeigt das Blatt vom {tag(8)}.", blaetter[1]["inhalt"])
        self.assertNotIn("Lage jetzt", blaetter[1]["inhalt"])
        self.assertIn("Lage jetzt", blaetter[-1]["inhalt"])
        self.assertNotIn(f"tagesblatt:{tag(0)}", self.marken(), "Marken vor dem Fenster fallen")

    def test_vor_der_gruendung_kein_blatt_und_keine_marke(self):
        with um(GRUENDUNG):
            self.assertIsNone(tagesblatt.pflegen())
        self.assertEqual((self.blaetter(), self.marken()), ([], {}))

    def test_hoechstens_fuenfzehn_zeilen(self):
        with um(GRUENDUNG + timedelta(hours=1)):
            for _ in range(5):
                self.ziel_bereit()
            with kern.transaktion() as db:
                for i in range(8):
                    bus.systemnachricht(db, "a1-po", "gruender", "escalation.raise", f"V-{i}", "x")
        with um(GRUENDUNG + timedelta(days=1)):
            self.assertTrue(tagesblatt.pflegen())
        inhalt = self.blaetter()[0]["inhalt"]
        zeilen = [z for z in inhalt.splitlines() if z.strip()]
        self.assertLessEqual(len(zeilen), tagesblatt.ZEILEN_MAX)
        self.assertIn("- Bei dir: 8 (Akteur Gruender, die ersten drei):", inhalt)
        self.assertIn("  - und 5 weitere: `./firma lage`", inhalt)
        self.assertIn("- und 3 weitere Ziele: `./firma status`", inhalt)
        self.assertIn("- Über der Schwelle: Gruender (8 Punkte bei dir", inhalt)

    def test_kuerzung_ueber_der_grenze(self):
        with um(GRUENDUNG + timedelta(days=1)), mock.patch.object(tagesblatt, "ZIELE_IM_BLATT", 40):
            stand = {**_stand_ohne_ziele(), "fortschritt": [backlog_ziel(self.ziel)] * 20}
            with kern.lesen() as db:
                text = tagesblatt.blatt(db, tag(0), 0, stand)
        zeilen = [z for z in text.splitlines() if z.strip()]
        self.assertEqual(len(zeilen), tagesblatt.ZEILEN_MAX)
        self.assertIn("- gekürzt, alles in `./firma lage`", text)

    def test_blatt_kommt_unter_stop_und_notbremse(self):
        """Spec D2 (F-d5): Ein lesender Schritt in `takt.dauer` vor der STOP-Prüfung. Sonst schwiege das Blatt, wenn die Firma ROT steht."""
        kern.stop_pfad().write_text("x", encoding="utf-8")
        with um(GRUENDUNG + timedelta(days=1)), mock.patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()) as ausgabe:
            self.ok(takt.dauer(0, durchgaenge=1))
        self.assertEqual([b["vorgang"] for b in self.blaetter()], [f"tagesblatt:{tag(0)}"])
        self.assertIn("ROT: STOP aktiv", self.blaetter()[0]["inhalt"])
        self.assertIn(f"takt tagesblatt: Tagesblatt {tag(0)}", ausgabe.getvalue())
        kern.stop_pfad().unlink()
        bremse = {"ursache": "auth", "anzahl": 2, "run": "r1", "seit": "x"}
        with um(GRUENDUNG + timedelta(days=2)), mock.patch.object(launcher, "notbremse", return_value=bremse), mock.patch.object(takt, "einmal", return_value={"status": "DECIDED", "daten": {"gestartet": [], "uebersprungen": []}}) as einmal, \
                mock.patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            self.ok(takt.dauer(0, durchgaenge=1))
        einmal.assert_called_once()  # S-O3.2: Die Notbremse hält nur Modell-Läufe an (in `_einmal`), der Durchgang läuft
        self.assertEqual([b["vorgang"] for b in self.blaetter()], [f"tagesblatt:{tag(0)}", f"tagesblatt:{tag(1)}"])
        self.assertIn("ROT: Notbremse des Takts (auth)", self.blaetter()[1]["inhalt"])

    def test_zahlen_des_tags(self):
        with um(GRUENDUNG + timedelta(hours=1)):
            story = self.story_berichtet(story=self.story_bereit(self.feature_bereit(self.ziel)))
            with self.als("a1-teamcoach"):
                self.ok(backlog.zurueckgeben(story, "nicht fertig", art="einwand"))
        with um(GRUENDUNG + timedelta(days=1)):
            tagesblatt.pflegen()
        self.assertIn("zurückgegeben 1 (davon 0 durch den Takt)", self.blaetter()[0]["inhalt"])


def backlog_ziel(ziel):
    return {"ziel": ziel, "stories": 0, "abgenommen": 0, "umsetzung_prozent": None, "muss": {"erfuellt": 0, "gesamt": 0}, "soll": {"erfuellt": 0, "gesamt": 0},
            "kann": {"erfuellt": 0, "gesamt": 0}, "muss_ziel": {"erfuellt": 0, "gesamt": 0}, "muss_prozent": None, "wahl": False}


def _stand_ohne_ziele():
    import dashboard
    s = dashboard.stand()
    s.pop("fortschritt", None)
    return s


class Wiederholt(FirmaTest):
    """Spec D5: dieselbe (Team, Art, Kriterium) mindestens 3-mal in 7 Tagen → Signal an den T-PO des Teams, einmal je Kombination."""

    def rueckgabe(self, story, zeit, art="kriterium_nicht_erfuellt", kriterium="s1"):
        import ergebnisse
        with um(zeit), kern.transaktion() as db:
            ergebnisse.rueckgabe_schreiben(db, story, 2, art, "a1-teamcoach", kriterium=kriterium, grund="GEHEIM-GRUND-7f3")

    def an_po(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT von, an, code, vorgang, inhalt FROM nachrichten WHERE vorgang LIKE 'rueckgabe_wiederholt:%' ORDER BY rowid"))

    def test_ab_drei_in_sieben_tagen_einmal_an_den_t_po(self):
        jetzt = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)
        a, b = self.story_bereit(), self.story_bereit()
        self.rueckgabe(a, jetzt - timedelta(days=8))  # außerhalb des Fensters
        self.rueckgabe(a, jetzt - timedelta(days=2))
        self.rueckgabe(b, jetzt - timedelta(days=1))
        self.rueckgabe(b, jetzt - timedelta(days=1), kriterium="s2")  # andere Kombination
        with um(jetzt):
            self.assertIsNone(tagesblatt.wiederholungen_melden(), "zwei reichen nicht")
        self.rueckgabe(b, jetzt - timedelta(hours=1))
        with um(jetzt):
            self.assertEqual(tagesblatt.wiederholungen_melden(), "Rückgabegrund wiederholt A1:kriterium_nicht_erfuellt:s1")
            self.assertIsNone(tagesblatt.wiederholungen_melden(), "einmal je Kombination")
        self.rueckgabe(b, jetzt)
        with um(jetzt + timedelta(minutes=1)):
            self.assertIsNone(tagesblatt.wiederholungen_melden(), "auch eine vierte meldet nicht neu")
        nachrichten = self.an_po()
        self.assertEqual([(n["von"], n["an"], n["code"], n["vorgang"]) for n in nachrichten],
                         [("takt", "a1-po", "info.system.notice", "rueckgabe_wiederholt:A1:kriterium_nicht_erfuellt:s1")])
        self.assertIn(f"Stories {a}, {b}", nachrichten[0]["inhalt"])
        self.assertIn("T-PO:", nachrichten[0]["inhalt"])
        self.assertNotIn("GEHEIM-GRUND-7f3", nachrichten[0]["inhalt"])
        nachweis = self.letzter("takt.rueckgabe_wiederholt")
        self.assertEqual((nachweis["agent"], nachweis["daten"]["an"], nachweis["daten"]["anzahl"]), ("takt", "a1-po", 3))

    def test_ohne_team_keine_nachricht_und_fehler_halten_das_blatt_nicht(self):
        jetzt = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)
        story = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET team = NULL WHERE id = ?", (story,))
        for stunde in (1, 2, 3):
            self.rueckgabe(story, jetzt - timedelta(hours=stunde))
        with um(jetzt):
            self.assertIsNone(tagesblatt.wiederholungen_melden())
        self.assertEqual(self.an_po(), [])
        with mock.patch.object(tagesblatt, "_pflegen", side_effect=RuntimeError("kaputt")), mock.patch.object(tagesblatt, "wiederholungen_melden",
                                                                                                          return_value="lief") as zweiter:
            with self.assertRaises(RuntimeError):
                tagesblatt.pflegen()
        zweiter.assert_called_once()


class TragfaehigkeitImBlatt(FirmaTest):
    blaetter = Tagesblatt.blaetter

    def setUp(self):
        super().setUp()
        with um(GRUENDUNG):
            self.ziel = self.ziel_bereit()

    def test_nur_ueber_der_schwelle_mit_akteur(self):
        with um(GRUENDUNG + timedelta(hours=1)), kern.transaktion() as db:
            for i in range(11):
                bus.systemnachricht(db, "takt", "stabs-agent", "info.system.notice", f"V-{i}", "x")
        with um(GRUENDUNG + timedelta(days=1)):
            self.assertTrue(tagesblatt.pflegen())
        inhalt = self.blaetter()[0]["inhalt"]
        self.assertIn("- Über der Schwelle: Stab (", inhalt)
        self.assertIn("→ Architekt (Aufgabenschnitt)", inhalt)
        self.assertNotIn("Prüfzelle (", inhalt)


class ArchitektToken(FirmaTest):
    """Spec D6, Variante B: die Lieferdatei des Architekten im Blatt, „nicht geliefert“ statt 0, Signal nach zwei fehlenden Tagen an den Architekten."""

    def setUp(self):
        super().setUp()
        with um(GRUENDUNG):
            self.ziel_bereit()

    def liefern(self, tag_text):
        import json as _json
        ordner = kern.laufzeit() / "eingang" / "architekt-token"
        ordner.mkdir(parents=True, exist_ok=True)
        daten = {"tag": tag_text, "quelle": "Probe", "sitzungen": 2, "input": 1000, "output": 2000, "cache_read": 3000, "cache_creation": 40,
                 "usd_aequivalent": 1.5, "erzeugt_von": "token_bericht.py", "erzeugt": tag_text + "T23:00:00+00:00"}
        (ordner / f"{tag_text}.json").write_text(_json.dumps(daten), encoding="utf-8")

    def an_architekt(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT von, an, vorgang, inhalt FROM nachrichten WHERE an = 'unternehmensarchitekt' ORDER BY rowid"))

    def test_blatt_zeigt_lieferung_oder_nicht_geliefert(self):
        with um(GRUENDUNG + timedelta(days=1)):
            tagesblatt.pflegen()
        with um(GRUENDUNG + timedelta(days=1)), kern.lesen() as db:
            erstes = db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ?", (f"tagesblatt:{tag(0)}",)).fetchone()[0]
        self.assertIn("USD; Architekt: nicht geliefert (fehlt) (`./firma token`)", erstes)
        self.assertEqual(self.letzter("takt.tagesblatt")["daten"]["architekt_token"], "nicht geliefert")
        self.liefern(tag(1))
        with um(GRUENDUNG + timedelta(days=2)):
            tagesblatt.pflegen()
        with kern.lesen() as db:
            zweites = db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ?", (f"tagesblatt:{tag(1)}",)).fetchone()[0]
        self.assertIn("Architekt: geliefert, nicht geprüft: 2 Sitzungen, Input 1.000, Output 2.000", zweites)
        self.assertEqual(len(self.letzter("takt.tagesblatt")["daten"]["architekt_token"]), 64, "sha256 der Lieferdatei, ohne Inhalt")

    def test_signal_nach_zwei_fehlenden_tagen_einmal_je_luecke(self):
        with um(GRUENDUNG + timedelta(days=1)):
            self.assertIsNone(tagesblatt.architekt_token_melden(), "ein Tag reicht nicht")
        with um(GRUENDUNG + timedelta(days=2)):
            self.assertEqual(tagesblatt.architekt_token_melden(), f"Token-Lieferung des Architekten fehlt seit {tag(0)}")
        with um(GRUENDUNG + timedelta(days=3)):
            self.assertIsNone(tagesblatt.architekt_token_melden(), "einmal je Lücke")
        self.liefern(tag(3))
        with um(GRUENDUNG + timedelta(days=5)):
            self.assertIsNone(tagesblatt.architekt_token_melden(), "nach einer Lieferung beginnt die Lücke neu, ein Tag reicht nicht")
        with um(GRUENDUNG + timedelta(days=6)):
            self.assertEqual(tagesblatt.architekt_token_melden(), f"Token-Lieferung des Architekten fehlt seit {tag(4)}")
        nachrichten = self.an_architekt()
        self.assertEqual([(n["von"], n["vorgang"]) for n in nachrichten], [("takt", f"architekt_token_fehlt:{tag(0)}"), ("takt", f"architekt_token_fehlt:{tag(4)}")])
        self.assertIn("Architekt:", nachrichten[0]["inhalt"])
        self.assertEqual(self.letzter("takt.architekt_token_fehlt")["daten"]["seit"], tag(4))
        with um(GRUENDUNG + timedelta(days=6)):
            arbeit, _ = takt.faellige_arbeit()
        self.assertNotIn("unternehmensarchitekt", [a["agent"] for a in arbeit], "den Architekten weckt der Takt nie")
