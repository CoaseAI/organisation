"""S-663 (E7-e1, F-190): Tageszusammenfassung `info.gruender.tag` an den Gründer (`tagesblatt.gruender_tag_melden`, letzter Schritt von `tagesblatt.pflegen`,
den `takt.dauer` je Durchgang ruft). Einmal je Kalendertag in Europe/Berlin ab 06:00, Zeitraum seit der letzten `info.gruender.tag`, höchstens 7 Tage.

Je Teilaussage von k1, alle Tests mit gesetzter Uhr: (a) `S663Inhalt`, (b) `S663Zeitpunkt`, (c) `S663OhneEntscheidung`, (d) `S663OhneWirkung`,
(e) `S663Klasse`. Dazu `S663Code`: der Code im Katalog, und nur die Plattform sendet ihn (`nur_plattform`, Negativtest).

Die Entscheidungen der Testdaten schreibt `vollmacht.entscheidung_melden` im Format von S-665 (Felder `klasse`, `wert_alt`, `wert_neu`, `waehrung`); eine
Nachricht aus dem Altbestand ist dieselbe Nachricht ohne die Zeile `klasse`. Die offenen Punkte stehen wie in tests/test_beim_architekten.py."""
import contextlib
import contextvars
import io
from datetime import datetime, timedelta, timezone
from unittest import mock

import yaml

from hilfe import PLATTFORMEN_ORDNER

import bus
import kern
import nachweis
import tagesblatt
import takt
import vollmacht
import test_beim_architekten as beim  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal

# Donnerstag, 3. Dezember 2026, Winterzeit: Berlin ist UTC+1.
JETZT = datetime(2026, 12, 3, 8, 30, tzinfo=timezone.utc)  # 09:30 in Berlin
VORHER = JETZT - timedelta(hours=1)
RUECKNAHME = "nicht rücknehmbar"
FASSUNG = "f" * 64


def um(zeit):
    return mock.patch.object(kern, "jetzt", return_value=zeit)


class Basis(beim.Basis):
    def setUp(self):
        super().setUp()
        self.nummer = 0

    def entscheidung(self, handlung, klasse="routine", budget=None, ohne_klasse=False, zeit=VORHER):
        """Eine Nachricht `info.gruender.entscheidung` der Plattform an den Gründer zur Zeit `zeit`. `budget`: (wert_alt, wert_neu, waehrung).
        `ohne_klasse`: wie vor S-665, ohne die Zeile `klasse`. Liefert (Kennung, Gegenstand)."""
        self.nummer += 1
        gegenstand = f"{handlung} Probe {self.nummer}"
        felder = {"handlung": handlung, "gegenstand": gegenstand, "ziel": "S-1", "wozu": "Probe der Tageszusammenfassung",
                  "danach": "Die Handlung ist ausgeführt, niemand wartet auf dich.", "ruecknahme": RUECKNAHME, "klasse": klasse}
        if budget is not None:
            felder.update(zip(vollmacht.BUDGET_FELDER, budget))
        vorgang = f"vollmacht:{handlung}:probe-{self.nummer}"
        with um(zeit), kern.im_kontext(kern.plattform_kontext("takt")), kern.transaktion() as db:
            if ohne_klasse:
                text = "\n".join(z for z in vollmacht.nachricht_text(felder).split("\n") if not z.startswith("klasse: "))
                return bus.plattform_senden(db, "plattform", "gruender", bus.ENTSCHEIDUNG, vorgang, text), gegenstand
            return vollmacht.entscheidung_melden(db, FASSUNG, vorgang, felder), gegenstand

    def lauf(self, zeit=JETZT):
        """Der Schritt des Takts in einer eigenen Kopie des Kontexts, wie in `tagesblatt.pflegen`."""
        with um(zeit):
            return contextvars.copy_context().run(tagesblatt.gruender_tag_melden)

    def dauerlauf(self, zeit):
        """Ein Durchgang von `takt.dauer` unter STOP: Er ruft `tagesblatt.pflegen` vor der STOP-Prüfung, startet aber keine Arbeit."""
        kern.stop_pfad().write_text("x", encoding="utf-8")
        with um(zeit), mock.patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            self.ok(takt.dauer(0, durchgaenge=1))

    def tage(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM nachrichten WHERE code = ? ORDER BY rowid", (bus.TAGESZUSAMMENFASSUNG,))]

    def zeilen(self, index=-1):
        return self.tage()[index]["inhalt"].split("\n")

    def weit(self, kennung, handlung, gegenstand):
        return f"Weitreichend: {kennung} · Handlung: {handlung} · Gegenstand: {gegenstand} · Rücknahme: {RUECKNAHME}"


class S663Inhalt(Basis):
    """k1 (a): 2 weitreichende und 5 Routineentscheidungen, darunter eine Budgeterhöhung von 40 auf 50 EUR."""

    def test_s663_a_einzelzeilen_routine_budget_und_offene_punkte_in_dieser_reihenfolge(self):
        self.entscheidung("freigabe.erteilen")
        w1, g1 = self.entscheidung("plan", "weitreichend", budget=(40, 50, "EUR"))
        self.entscheidung("story.fortsetzen")
        self.entscheidung("freigabe.erteilen")
        w2, g2 = self.entscheidung("einspielen", "weitreichend")
        self.entscheidung("aussen.abschliessen")
        self.entscheidung("freigabe.erteilen")
        with um(JETZT):
            aeltester = self.antrag("kriterium", tage=3)  # bei dir, 72 h
            self.antrag("kriterium", tage=1)  # bei dir, 24 h
            messung = self.schritt("messung", tage=2)  # beim Architekten, 48 h
            self.schritt("messung")  # beim Architekten, 0 h
            self.dauerauftrag_erteilen()
        self.assertIsNone(self.lauf())
        self.assertEqual(len(self.tage()), 1, "genau eine Nachricht info.gruender.tag")
        self.assertEqual(self.zeilen(), [
            self.weit(w2, "einspielen", g2),  # die jüngste zuerst
            self.weit(w1, "plan", g1),
            "Routine: 5",
            "Budgetwirkung: +10.00 EUR",
            "Offen beim Gründer: 2, beim Architekten: 2",
            f"Ältester Punkt beim Gründer: {aeltester}, 72 h",
            f"Ältester Punkt beim Architekten: {messung}, 48 h",
        ])
        self.assertNotIn("Ohne Klasse", "\n".join(self.zeilen()), "Ohne Klasse nur, wenn die Zahl größer 0 ist")
        [tag] = self.tage()
        self.assertEqual((tag["von"], tag["an"], tag["vorgang"]), ("plattform", "gruender", f"{tagesblatt.TAG_VORGANG}2026-12-03"))

    def test_s663_a_budgetwirkung_je_waehrung_mit_vorzeichen(self):
        """Summe aus wert_neu minus wert_alt je Währung: Eine Senkung zieht ab, eine Summe von null steht als +0.00, jede Währung für sich."""
        self.entscheidung("plan", "weitreichend", budget=(40, 50, "EUR"))
        self.entscheidung("plan", budget=(50, 40, "EUR"))
        self.entscheidung("wochenbudget.setzen", "weitreichend", budget=(10, 15.5, "USD"))
        self.entscheidung("freigabe.erteilen")
        self.lauf()
        zeilen = self.zeilen()
        self.assertEqual(zeilen[2:4], ["Routine: 2", "Budgetwirkung: +0.00 EUR, +5.50 USD"])
        self.assertEqual(zeilen[4], "Offen beim Gründer: 0, beim Architekten: 0")
        self.assertEqual(len(zeilen), 5, "ohne offene Punkte keine Zeile zum ältesten")


class S663Zeitpunkt(Basis):
    """k1 (b): einmal je Kalendertag in Europe/Berlin, beim ersten Lauf ab 06:00."""

    def test_s663_b_vor_sechs_keine_nach_dem_ausfall_genau_eine_am_selben_tag_keine_zweite(self):
        self.entscheidung("freigabe.erteilen", zeit=datetime(2026, 12, 3, 3, 0, tzinfo=timezone.utc))
        self.lauf(datetime(2026, 12, 3, 4, 59, tzinfo=timezone.utc))  # 05:59 in Berlin
        self.assertEqual(self.tage(), [], "um 05:59 keine Nachricht")
        self.lauf(JETZT)  # 09:30: der erste Lauf nach dem Ausfall um 06:00
        self.assertEqual([t["vorgang"] for t in self.tage()], ["gruender_tag:2026-12-03"])
        self.lauf(JETZT + timedelta(minutes=5))
        self.lauf(datetime(2026, 12, 3, 22, 59, tzinfo=timezone.utc))  # 23:59 in Berlin, derselbe Kalendertag
        self.assertEqual(len(self.tage()), 1, "am selben Kalendertag keine zweite")
        self.lauf(datetime(2026, 12, 3, 23, 30, tzinfo=timezone.utc))  # in Berlin schon der 4., aber vor 06:00
        self.assertEqual(len(self.tage()), 1)
        self.lauf(datetime(2026, 12, 4, 5, 0, tzinfo=timezone.utc))  # 06:00 in Berlin am 4.
        self.assertEqual([t["vorgang"] for t in self.tage()], ["gruender_tag:2026-12-03", "gruender_tag:2026-12-04"])

    def test_s663_b_sommerzeit_berlin_nicht_utc(self):
        """Im Sommer ist Berlin UTC+2: 03:59 UTC ist 05:59 in Berlin, 04:00 UTC ist 06:00."""
        self.lauf(datetime(2026, 7, 1, 3, 59, tzinfo=timezone.utc))
        self.assertEqual(self.tage(), [])
        self.lauf(datetime(2026, 7, 1, 4, 0, tzinfo=timezone.utc))
        self.assertEqual([t["vorgang"] for t in self.tage()], ["gruender_tag:2026-07-01"])

    def test_s663_b_takt_dauer_schreibt_beim_ersten_durchgang_nach_sechs(self):
        """Der echte Weg: `takt.dauer` ruft den Schritt über `tagesblatt.pflegen`, auch unter STOP."""
        self.entscheidung("freigabe.erteilen", zeit=datetime(2026, 12, 3, 3, 0, tzinfo=timezone.utc))
        self.dauerlauf(datetime(2026, 12, 3, 4, 59, tzinfo=timezone.utc))
        self.assertEqual(self.tage(), [])
        self.dauerlauf(JETZT)
        self.assertEqual(len(self.tage()), 1)
        self.assertEqual(self.zeilen()[0], "Routine: 1")
        self.dauerlauf(JETZT + timedelta(hours=1))
        self.assertEqual(len(self.tage()), 1, "ein zweiter Durchgang am selben Tag schreibt keine zweite")
        self.assertIn("gruender_tag_melden", tagesblatt.pflegen.__code__.co_names, "ein Schritt von `tagesblatt.pflegen`")


class S663OhneEntscheidung(Basis):
    """k1 (c): ohne Entscheidung im Zeitraum „Keine Entscheidungen“ und die offenen Punkte."""

    def test_s663_c_keine_entscheidungen_und_offene_punkte(self):
        with um(JETZT):
            antrag = self.antrag("kriterium", tage=2)
        self.lauf()
        self.assertEqual(self.zeilen(), ["Keine Entscheidungen", "Offen beim Gründer: 1, beim Architekten: 0", f"Ältester Punkt beim Gründer: {antrag}, 48 h"])

    def test_s663_c_zeitraum_seit_der_letzten_nachricht(self):
        """Was die Nachricht vom Vortag schon zählte, zählt am nächsten Tag nicht noch einmal; danach Neues schon."""
        self.entscheidung("freigabe.erteilen", zeit=JETZT - timedelta(days=1, hours=1))
        self.lauf(JETZT - timedelta(days=1))
        self.assertEqual(self.zeilen()[0], "Routine: 1")
        self.lauf(JETZT)
        self.assertEqual(self.zeilen(), ["Keine Entscheidungen", "Offen beim Gründer: 0, beim Architekten: 0"])
        self.entscheidung("freigabe.erteilen", zeit=JETZT + timedelta(days=1) - timedelta(hours=1))
        self.lauf(JETZT + timedelta(days=1))
        self.assertEqual(self.zeilen()[0], "Routine: 1")
        self.assertEqual(len(self.tage()), 3)

    def test_s663_c_hoechstens_sieben_tage(self):
        """Ohne frühere Nachricht reicht der Zeitraum höchstens 7 Tage zurück."""
        self.entscheidung("freigabe.erteilen", zeit=JETZT - timedelta(days=8))
        self.entscheidung("freigabe.erteilen", zeit=JETZT - timedelta(days=6))
        self.lauf()
        self.assertEqual(self.zeilen()[0], "Routine: 1", "nur die von vor 6 Tagen")


class S663OhneWirkung(Basis):
    """k1 (d): kein Weckeintrag, keine Frist, die Einzelnachrichten bleiben unverändert."""

    def zahl(self, tabelle):
        with kern.lesen() as db:
            return db.execute(f"SELECT COUNT(*) FROM {tabelle}").fetchone()[0]

    def einzelne(self):
        with kern.lesen() as db:
            return ([dict(z) for z in db.execute("SELECT * FROM nachrichten WHERE code = ? ORDER BY rowid", (bus.ENTSCHEIDUNG,))],
                    [dict(z) for z in db.execute("SELECT * FROM nachrichten_journal WHERE code = ? ORDER BY lfd", (bus.ENTSCHEIDUNG,))])

    def test_s663_d_kein_weckeintrag_keine_frist_einzelnachrichten_unveraendert(self):
        self.entscheidung("einspielen", "weitreichend")
        self.entscheidung("freigabe.erteilen")
        vorher = self.einzelne()
        self.assertEqual(len(vorher[0]), 2)
        zahlen = {t: self.zahl(t) for t in ("takt_versuche", "eskalationen", "freigaben")}
        self.lauf()
        [tag] = self.tage()
        self.assertTrue(bus.nur_kenntnis(tag["code"]))
        self.assertEqual((tag["frist"], tag["decke"], tag["status"]), ("", "auto", "offen"))
        with kern.lesen() as db:
            self.assertEqual(bus.weckende(db, [tag["id"]]), [], "die Nachricht weckt niemanden")
        self.assertEqual({t: self.zahl(t) for t in zahlen}, zahlen, "keine Marke des Takts, keine Eskalation, keine Frage um Zustimmung")
        self.assertEqual(self.einzelne(), vorher, "die Einzelnachrichten sind unverändert vorhanden")
        [eintrag] = [e for e in self.kette() if e["art"] == "bus.plattform_senden" and e["daten"].get("code") == bus.TAGESZUSAMMENFASSUNG]
        self.assertEqual((eintrag["daten"]["an"], eintrag["daten"]["vorgang"]), ("gruender", tag["vorgang"]))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        self.assertTrue(kern.kette_pruefen()["ok"])


class S663Klasse(Basis):
    """k1 (e): Einzelzeile nach dem Feld `klasse` der Nachricht, nie nach der Liste; ohne Feld „Ohne Klasse“."""

    def test_s663_e_weitreichend_ausserhalb_des_standards_einzeln_ohne_klasse_gezaehlt(self):
        platforms = yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        standard = {handlung for handlung, _ in vollmacht.weitreichend_pruefen(platforms[vollmacht.WEITREICHEND_SCHLUESSEL])}
        self.assertNotIn("kriterium.ergebnis", standard, "die Handlung steht nicht im Standard der Liste")
        self.assertIn("einspielen", standard)
        weit, gegenstand = self.entscheidung("kriterium.ergebnis", "weitreichend")
        alt, _ = self.entscheidung("einspielen", ohne_klasse=True)  # Altbestand: auch eine Handlung aus dem Standard wird ohne Feld keine Einzelzeile
        with kern.lesen() as db:
            inhalt = db.execute("SELECT inhalt FROM nachrichten WHERE id = ?", (alt,)).fetchone()["inhalt"]
        self.assertNotIn("klasse:", inhalt)
        with mock.patch.object(vollmacht, "weitreichend", side_effect=AssertionError("die Liste wird nicht gelesen")):
            self.lauf()
        self.assertEqual(self.zeilen(), [self.weit(weit, "kriterium.ergebnis", gegenstand), "Routine: 0", "Ohne Klasse: 1", "Budgetwirkung: keine",
                                         "Offen beim Gründer: 0, beim Architekten: 0"])
        self.assertNotIn(alt, "\n".join(self.zeilen()))


class S663BefundMerker(Basis):
    """Nachbesserung, Befund 1: Merker-Prüfung und Zeitraumgrenze filtern gleich, nur Nachrichten der Plattform an den Gründer sind der Merker."""

    def test_s663_befund_fremde_zeile_mit_dem_code_haelt_die_zusammenfassung_nicht_auf(self):
        """Eine Zeile `info.gruender.tag` mit dem Vorgang des Tages, aber nicht von `plattform` an den Gründer (hier ein anderer Absender der Plattform;
        ebenso ein künftiger Weg oder Import): Sie ist kein Merker. Der Lauf schreibt die Zusammenfassung trotzdem, und der Zeitraum reicht über die
        fremde Zeile hinweg."""
        self.entscheidung("freigabe.erteilen")
        vorgang = f"{tagesblatt.TAG_VORGANG}2026-12-03"
        with um(VORHER), kern.im_kontext(kern.plattform_kontext("takt")), kern.transaktion() as db:
            bus.plattform_senden(db, "takt", "gruender", bus.TAGESZUSAMMENFASSUNG, vorgang, "fremd")  # ein anderer Absender als `plattform`
        self.lauf()
        eigene = [t for t in self.tage() if (t["von"], t["an"]) == ("plattform", "gruender")]
        self.assertEqual([t["vorgang"] for t in eigene], [vorgang], "die fremde Zeile ist kein Merker")
        self.assertEqual(eigene[0]["inhalt"].split("\n")[0], "Routine: 1", "die fremde Zeile ist auch keine Zeitraumgrenze")
        self.lauf(JETZT + timedelta(minutes=5))
        self.assertEqual(len([t for t in self.tage() if t["von"] == "plattform"]), 1, "die eigene Nachricht bleibt der Merker")


class S663Code(Basis):
    """Der Code `info.gruender.tag` im Katalog und im Testmodell; nur die Plattform sendet ihn."""

    def test_s663_code_im_katalog(self):
        katalog = {e["id"]: e for e in yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / "codes.yaml").read_text(encoding="utf-8"))["codes"]}
        eintrag = katalog[bus.TAGESZUSAMMENFASSUNG]
        self.assertEqual((eintrag["decke"], eintrag["beziehung"]), ("auto", "system"))
        self.assertIn("sendet nur die Plattform", eintrag["bedeutung"])
        self.assertEqual(kern.modell()["codes"][bus.TAGESZUSAMMENFASSUNG]["decke"], "auto")

    def test_s663_negativ_agent_sendet_den_code_nicht(self):
        with self.als("q1-controller-1"):
            self.nein(bus.code_senden("gruender", bus.TAGESZUSAMMENFASSUNG, "V-1"), "nur_plattform")
        self.assertEqual(self.tage(), [])

    def test_s663_negativ_kein_auftrag_mit_dem_code(self):
        with kern.transaktion() as db, self.assertRaises(kern.Verweigert) as fehler:
            bus.auftrag_an(db, "gruender", "a1-po", "Anhang", code=bus.TAGESZUSAMMENFASSUNG)
        self.assertEqual(fehler.exception.grund, "code_weckt_nicht")
        self.assertEqual(self.tage(), [])
