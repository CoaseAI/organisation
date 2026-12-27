# Herkunft: test_korrektur_0150_betrieb.py (S-685: nach Version benannte Datei aufgelöst, Klassen und Methoden unverändert übernommen).
# Geprüfte Module: takt und dashboard (BeiDirTakt, NebenherMarken), dashboard (OhneStufe), tagesblatt (TagesblattStillstand), freigabe (FreigabeKommentar),
# operator/skills/coase-architect/scripts/token_bericht.py (TokenBerichtProjekt).
"""Prüfung zu 0.15.0, Linse Betrieb: betrieb-ad-2 (Systemmeldungen des Takts in „Bei dir“), betrieb-ad-3 (Kriterien ohne Stufe), betrieb-ad-4 (genauer
Projektordner in token_bericht.py), betrieb-ad-5 (Tagesblatt nach langem Stillstand), betrieb-ad-7 (Marken nebenher: fallen), betrieb-ad-8 (Kommentar)."""
import contextlib
import importlib.util
import io
import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import aussen
import backlog
import bus
import dashboard
import freigabe
import kern
import tagesblatt
import takt

SKRIPT = PLATTFORMEN_ORDNER.parent / "operator" / "skills" / "coase-architect" / "scripts" / "token_bericht.py"
GRUENDUNG = datetime(2026, 11, 10, 10, 0, tzinfo=timezone.utc)


def um(zeit):
    return mock.patch.object(kern, "jetzt", return_value=zeit)


def tag(n):
    return (GRUENDUNG.date() + timedelta(days=n)).isoformat()


class BeiDirTakt(FirmaTest):
    """betrieb-ad-2: offene info.system.notice des Takts an Gruender mit Handlung stehen in „Bei dir“, erkannt an den Marken des Takts."""

    def punkte(self):
        with kern.lesen() as db:
            return dashboard.bei_dir(db, mit_text=True)

    def stab_steht(self, gegenstand):
        """Der echte Weg: `takt._wirkung_pruefen` mit einer stehenden Arbeit des Stabs meldet über `_melden` an Gruender."""
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (gegenstand,)).fetchone()
        eintrag = {"art": "planung", "agent": aussen.STAB_ID, "gegenstand": gegenstand, "zustand": backlog.zustand(zeile), "steht": True, "anzahl": 3}
        self.assertEqual(takt._wirkung_pruefen(eintrag), "ohne_wirkung")
        return f"planung:{aussen.STAB_ID}:{gegenstand}"

    def gruender_takt(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT id, vorgang, status FROM nachrichten WHERE an = 'gruender' AND von = 'takt' ORDER BY rowid"))

    def test_praefixe_wie_im_takt(self):
        self.assertEqual(dashboard.TAKT_STAB, aussen.STAB_ID)
        self.assertIn(dashboard.GO_MODELL_MARKE, takt.GO_MARKEN)
        for art in ("stab_steht", "go_selbst"):
            self.assertIn(art, dashboard.DANACH)

    def test_stab_ohne_wirkung_ein_punkt(self):
        ziel = self.ziel_bereit()
        marke = self.stab_steht(ziel)
        meldung = [n for n in self.gruender_takt() if n["vorgang"] == ziel]
        self.assertEqual(len(meldung), 1, "takt._melden schreibt an Gruender, weil der Stab steht")
        punkte = [p for p in self.punkte() if p["art"] == "stab_steht"]
        self.assertEqual([(p["kennung"], p["ziel"], p["blockiert"]) for p in punkte], [(meldung[0]["id"], ziel, True)])
        self.assertIn(f"`./firma eingang --erledigen {meldung[0]['id']}`", punkte[0]["schritt"])
        self.assertEqual(punkte[0]["danach"], dashboard.DANACH["stab_steht"])
        # Erledigt Gruender die Meldung, fällt der Punkt; ebenso, wenn der Takt die Marke räumt
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE id = ?", (meldung[0]["id"],))
        self.assertEqual([p for p in self.punkte() if p["art"] == "stab_steht"], [])
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'offen' WHERE id = ?", (meldung[0]["id"],))
            db.execute("DELETE FROM takt_versuche WHERE schluessel = ?", (marke,))
        self.assertEqual([p for p in self.punkte() if p["art"] == "stab_steht"], [], "ohne Marke kein Fall mehr")

    def test_anderer_agent_und_reine_information_nicht(self):
        ziel = self.ziel_bereit()
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (ziel,)).fetchone()
        # Ein anderer Agent steht: Die Meldung geht an den Stab, über `auch_an` auch an Gruender; das ist kein stab_steht
        eintrag = {"art": "planung", "agent": "a1-po", "gegenstand": ziel, "zustand": backlog.zustand(zeile), "steht": True, "anzahl": 3, "auch_an": ("gruender",)}
        self.assertEqual(takt._wirkung_pruefen(eintrag), "ohne_wirkung")
        with kern.transaktion() as db:
            for vorgang in (f"{tagesblatt.MARKE}{tag(0)}", "aussen_protokoll:2026-11-14", "irgendwas", ziel):
                bus.systemnachricht(db, "takt", "gruender", "info.system.notice", vorgang, "nur zur Kenntnis")
        self.assertEqual(len([n for n in self.gruender_takt() if n["status"] == "offen"]), 5)
        self.assertEqual([p for p in self.punkte() if p["art"] in ("stab_steht", "go_selbst")], [])

    def test_go_selbst(self):
        with contextlib.redirect_stdout(io.StringIO()):
            takt._go_pruefung_melden([{"gegenstand": "AS-1", "grund": "modell_nicht_gepinnt"},
                                      {"gegenstand": "AS-2", "grund": "paket_geaendert", "planung": "PL-1", "bezug": "S-1", "von": "a1-po",
                                       "aenderung": {"teil": "quelle", "grund": "anders"}}])
        punkte = [p for p in self.punkte() if p["art"].startswith("go_")]
        self.assertEqual([p["art"] for p in punkte], ["go_selbst"], "go_geaendert nicht: der go-Schritt steht schon als aussenschritt:go")
        self.assertIn("`./firma aussen beginnen <AS-n> --mensch gruender`", punkte[0]["schritt"])
        self.assertTrue(punkte[0]["blockiert"])
        self.assertEqual(punkte[0]["ziel"], "")
        # Der Takt räumt die Marken, sobald der Fall nicht mehr vorkommt: dann fallen die Punkte, auch wenn die Meldung offen ist
        with contextlib.redirect_stdout(io.StringIO()):
            takt._go_pruefung_melden([])
        self.assertEqual([p for p in self.punkte() if p["art"].startswith("go_")], [])

    def test_ohne_text_nur_kennungen(self):
        ziel = self.ziel_bereit()
        self.stab_steht(ziel)
        with kern.lesen() as db:
            punkte = [p for p in dashboard.bei_dir(db) if p["art"] == "stab_steht"]
        self.assertEqual(len(punkte), 1)
        self.assertNotIn("wozu", punkte[0], "ohne mit_text kein Inhalt der Meldung (Bericht an die Grundstruktur)")


class OhneStufe(FirmaTest):
    """betrieb-ad-3: Kriterien ohne Stufe zählen sichtbar, die Wahl feuert nur ohne sie."""

    def stufe(self, eintrag, schluessel, stufe):
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET stufe = ? WHERE eintrag = ? AND schluessel = ?", (stufe, eintrag, schluessel))

    def zahlen(self, ziel):
        with kern.lesen() as db:
            return dashboard.ziel_fortschritt(db, ziel)

    def test_ohne_stufe_haelt_die_wahl_an(self):
        ziel = self.ziel_bereit()
        self.stufe(ziel, "k1", "muss")
        feature = self.feature_bereit(ziel)
        story = self.story_abgenommen(feature)
        self.stufe(story, "s1", "muss")
        self.stufe(feature, "f1", "")  # Bestand ohne Stufe
        f = self.zahlen(ziel)
        self.assertEqual((f["umsetzung_prozent"], f["muss"]), (100, {"erfuellt": 1, "gesamt": 2}))
        self.assertEqual((f["ohne_stufe"]["gesamt"], f["ohne_stufe"]["eintraege"]), (1, [feature]))
        self.assertTrue(f["wahl"], "Muss 1 von 2: die Wahl feuert, auch mit einem Kriterium ohne Stufe")
        zeile = dashboard.fortschritt_zeile(f)
        self.assertIn("· Kann 0 von 0 · ohne Stufe 1 · ", zeile)
        self.assertIn(f"{dashboard.OHNE_STUFE_WER} ({feature})", zeile)
        viele = {**f, "ohne_stufe": {"erfuellt": 0, "gesamt": 5, "eintraege": ["S-1", "S-2", "S-3", "S-4", "S-5"]}}
        self.assertIn("(S-1, S-2, S-3 und 2 weitere)", dashboard.fortschritt_zeile(viele))
        self.assertIn(dashboard.FORTSCHRITT_WER, zeile)
        # fail-closed: Muss voll, aber ein Kriterium ohne Stufe offen → die Wahl feuert trotzdem
        self.stufe(ziel, "k1", "soll")
        f2 = self.zahlen(ziel)
        self.assertEqual((f2["muss"], f2["ohne_stufe"]["erfuellt"] < f2["ohne_stufe"]["gesamt"], f2["wahl"]), ({"erfuellt": 1, "gesamt": 1}, True, True))
        self.stufe(ziel, "k1", "muss")
        for wer in ("T-PO", "E-PO", "Stab"):
            self.assertIn(wer, dashboard.OHNE_STUFE_WER)
        text = dashboard._fortschritt_text([f])
        self.assertIn("| ohne Stufe |", text)
        self.stufe(feature, "f1", "soll")
        f = self.zahlen(ziel)
        self.assertEqual((f["ohne_stufe"]["gesamt"], f["wahl"]), (0, True))
        self.assertIn("· ohne Stufe 0 · " + dashboard.FORTSCHRITT_WER, dashboard.fortschritt_zeile(f))

    def test_nur_ohne_stufe_zeigt_kein_muss_mit_zaehler(self):
        ziel = self.ziel_bereit()  # k1 ohne Stufe (kein Textanfang)
        f = self.zahlen(ziel)
        zeile = dashboard.fortschritt_zeile(f)
        self.assertIn("kein Muss", zeile)
        self.assertIn("ohne Stufe 1", zeile)
        self.assertIn(dashboard.OHNE_STUFE_WER, zeile)

    def test_altes_ergebnis_ohne_feld(self):
        f = {"ziel": "Z-1", "stories": 0, "abgenommen": 0, "umsetzung_prozent": None, "muss": {"erfuellt": 0, "gesamt": 0}, "soll": {"erfuellt": 0, "gesamt": 0},
             "kann": {"erfuellt": 0, "gesamt": 0}, "muss_ziel": {"erfuellt": 0, "gesamt": 0}, "muss_prozent": None, "wahl": False}
        self.assertTrue(dashboard.fortschritt_zeile(f).endswith("· ohne Stufe 0"))

    def test_tagesblatt_zeigt_den_zaehler(self):
        with um(GRUENDUNG):
            ziel = self.ziel_bereit()
        with um(GRUENDUNG + timedelta(days=1)):
            self.assertTrue(tagesblatt.pflegen())
        with kern.lesen() as db:
            inhalt = db.execute("SELECT inhalt FROM nachrichten WHERE vorgang LIKE 'tagesblatt:%'").fetchone()["inhalt"]
        self.assertIn(f"- Ziel {ziel} ·", inhalt)
        self.assertIn("ohne Stufe 1 · " + dashboard.OHNE_STUFE_WER, inhalt)


class TokenBerichtProjekt(FirmaTest):
    """betrieb-ad-4: nur der genau genannte Ordner, nie der Ordner der Firma mit gleichem Anfang."""

    def modul(self):
        spec = importlib.util.spec_from_file_location("token_bericht_korrektur", SKRIPT)
        modul = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modul)
        return modul

    def test_genauer_ordnername(self):
        nutzung = {"input_tokens": 10, "output_tokens": 1, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
        with tempfile.TemporaryDirectory() as temp:
            for name, kennung in (("-probe-x", "m1"), ("-probe-x-firma", "m2")):
                (Path(temp) / name).mkdir()
                (Path(temp) / name / "s.jsonl").write_text(json.dumps({"type": "assistant", "timestamp": f"{tag(0)}T08:00:00Z", "sessionId": name,
                                                                       "message": {"id": kennung, "usage": nutzung}}) + "\n", encoding="utf-8")
            modul = self.modul()
            self.assertEqual((modul.zaehlen(temp, "-probe-x", tag(0))["input"], modul.zaehlen(temp, "-probe-x", tag(0))["sitzungen"]), (10, 1))
            self.assertEqual(modul.zaehlen(temp, "-probe", tag(0))["input"], 0, "kein Teiltext")
            with contextlib.redirect_stdout(io.StringIO()) as ausgabe:
                self.assertEqual(modul.main(["--projekt=-probe-x", "--protokolle", temp, "--tag", tag(0), "--trocken"]), 0)
        self.assertEqual(json.loads(ausgabe.getvalue())["input"], 10)
        self.assertIn("--projekt=<Ordnername>", modul.__doc__)


class TagesblattStillstand(FirmaTest):
    """betrieb-ad-5: nach mehr als NACHHOLEN_TAGE Tagen Stillstand nur der Vortag, nicht sieben Blätter."""

    def setUp(self):
        super().setUp()
        with um(GRUENDUNG):
            self.ziel_bereit()

    def test_langer_stillstand_nur_der_vortag(self):
        with um(GRUENDUNG + timedelta(days=1)):
            self.assertEqual(tagesblatt.pflegen(), f"Tagesblatt {tag(0)}")
        with um(GRUENDUNG + timedelta(days=12)):
            with kern.lesen() as db:
                offen, ohne = tagesblatt.faellige_tage(db)
            self.assertEqual(offen, [tag(11)])
            self.assertEqual(ohne, [tag(n) for n in range(5, 11)])
            self.assertTrue(tagesblatt.pflegen().startswith(f"Tagesblatt {tag(11)}"), "ein Blatt, nicht sieben")
        with kern.lesen() as db:
            vorgaenge = [z["vorgang"] for z in db.execute("SELECT vorgang FROM nachrichten WHERE vorgang LIKE 'tagesblatt:%' ORDER BY rowid")]
            marken = {z["schluessel"] for z in db.execute("SELECT schluessel FROM takt_versuche WHERE schluessel LIKE 'tagesblatt:%'")}
        self.assertEqual(vorgaenge, [f"tagesblatt:{tag(0)}", f"tagesblatt:{tag(11)}"])
        self.assertEqual(marken, {f"tagesblatt:{tag(n)}" for n in range(5, 12)}, "die alte Marke fiel, die Tage im Fenster stehen")

    def test_kurzer_stillstand_holt_nach(self):
        with um(GRUENDUNG + timedelta(days=1)):
            tagesblatt.pflegen()
        with um(GRUENDUNG + timedelta(days=4)), kern.lesen() as db:
            self.assertEqual(tagesblatt.faellige_tage(db), ([tag(1), tag(2), tag(3)], []))


class NebenherMarken(FirmaTest):
    """betrieb-ad-7: Fehlermarken nebenher:<Schritt>:<Tag> fallen nach NEBENHER_TAGE Tagen, je Durchgang."""

    def marken(self):
        with kern.lesen() as db:
            return sorted(z["schluessel"] for z in db.execute("SELECT schluessel FROM takt_versuche WHERE schluessel LIKE 'nebenher:%'"))

    def test_alte_marken_fallen(self):
        def kaputt():
            raise RuntimeError("x")

        for n in (0, 3):
            with um(GRUENDUNG + timedelta(days=n)), contextlib.redirect_stdout(io.StringIO()):
                self.assertIsNone(takt._nebenher("tagesblatt", kaputt))
        self.assertEqual(self.marken(), [f"nebenher:tagesblatt:{tag(0)}", f"nebenher:tagesblatt:{tag(3)}"])
        self.assertTrue(takt.NEBENHER_MARKE in takt.BLEIBEN and takt.NEBENHER_MARKE in backlog.OHNE_ANZEIGE)
        with um(GRUENDUNG + timedelta(days=takt.NEBENHER_TAGE)):
            takt._alte_versuche_entfernen([])
        self.assertEqual(len(self.marken()), 2, "genau NEBENHER_TAGE Tage alt bleibt")
        with um(GRUENDUNG + timedelta(days=takt.NEBENHER_TAGE + 1)):
            takt._alte_versuche_entfernen([])
        self.assertEqual(self.marken(), [f"nebenher:tagesblatt:{tag(3)}"])

    def test_durchgang_raeumt(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, '', 1, 1)", (f"nebenher:zaehlung:{tag(0)}",))
        with um(GRUENDUNG + timedelta(days=30)):
            self.ok(takt.einmal())
        self.assertEqual(self.marken(), [])


class FreigabeKommentar(FirmaTest):
    """betrieb-ad-8: Der Kommentar zur Kennung steht an STRUKTUR."""

    def test_kommentar_an_struktur(self):
        zeilen = (PLATTFORMEN_ORDNER / "freigabe.py").read_text(encoding="utf-8").splitlines()
        struktur = next(z for z in zeilen if z.startswith("STRUKTUR = "))
        erteilt = next(z for z in zeilen if z.startswith("ERTEILT_OHNE_WECKEN = "))
        self.assertIn("Kennung einer Einheit (O) oder eines Teams (O2)", struktur)
        self.assertNotIn("Kennung einer Einheit", erteilt)
        self.assertEqual(freigabe.ERTEILT_OHNE_WECKEN, ("planung", "budget"))
