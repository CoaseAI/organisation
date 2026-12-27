"""S-661, E7-b2: `firma lage` zeigt Rückgaben je ISO-Woche und Ursache und je Etappe den Schnitt der Runden je abgenommener Story.
S-718, E7-a: `firma lage` und die Datenquelle des Dashboards zeigen je Etappe einer laufenden Planung „Abschlusskriterien x von y“ (Klassen S718…)."""
import contextlib
import io
import json
import unittest
from datetime import datetime, timezone
from unittest import mock

from hilfe import FirmaTest

import cli
import dashboard
import ergebnisse
import kern

# Mittwoch, ISO-Woche 2026-W46 (9. bis 15.11.2026)
JETZT = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)
VORWOCHE = datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)  # W45
SPALTEN = ["infrastruktur", "kriterium", "bau", "umfang", "ohne"]


def tabelle(text, ueberschrift):
    """Die Tabelle unter der Überschrift als Liste von {Spalte: Zelle}."""
    abschnitt = text.split(f"## {ueberschrift}", 1)[1].split("\n## ", 1)[0]
    zeilen = [[z.strip() for z in zeile.strip("|").split("|")] for zeile in abschnitt.splitlines() if zeile.startswith("|")]
    return [dict(zip(zeilen[0], z)) for z in zeilen[2:]]


class Lage(FirmaTest):
    def lage(self):
        aus = io.StringIO()
        with mock.patch.object(kern, "jetzt", return_value=JETZT), contextlib.redirect_stdout(aus):
            self.assertEqual(cli.lage(None), 0)
        return aus.getvalue()

    def wochen(self):
        return {z.pop("Woche"): z for z in tabelle(self.lage(), "Rückgaben je ISO-Woche und Ursache")}

    def rueckgabe(self, ts, ursache):
        with mock.patch.object(kern, "jetzt", return_value=ts), kern.transaktion() as db:
            ergebnisse.rueckgabe_schreiben(db, "S-1", 2, "sonstiges", "takt", ursache=ursache)


class JeWoche(Lage):
    def test_a_je_ursache_eins_und_vorwoche_nur_bau(self):
        for ursache in ("infrastruktur", "kriterium", "bau", "umfang"):
            self.rueckgabe(JETZT, ursache)
        self.rueckgabe(VORWOCHE, "bau")
        wochen = self.wochen()
        self.assertEqual(list(wochen["2026-W46"]), SPALTEN)
        self.assertEqual(wochen["2026-W46"], {"infrastruktur": "1", "kriterium": "1", "bau": "1", "umfang": "1", "ohne": "0"})
        self.assertEqual(wochen["2026-W45"], {"infrastruktur": "0", "kriterium": "0", "bau": "1", "umfang": "0", "ohne": "0"})

    def test_b_altbestand_nur_in_der_spalte_ohne(self):
        with kern.transaktion() as db:  # wie vor E7-b1 geschrieben: ohne Spalte ursache
            db.execute("INSERT INTO rueckgaben (id, eintrag, runde, art, kriterium, automatisch, grund, von, ts) "
                       "VALUES ('RK-alt', 'S-1', 2, 'sonstiges', '', 0, '', 'x', ?)", (JETZT.isoformat(),))
        wochen = self.wochen()
        self.assertEqual(wochen["2026-W46"], {"infrastruktur": "0", "kriterium": "0", "bau": "0", "umfang": "0", "ohne": "1"})
        for woche, zellen in wochen.items():
            if woche != "2026-W46":
                self.assertEqual(set(zellen.values()), {"0"}, woche)

    def test_woche_gilt_in_utc(self):
        self.assertEqual(dashboard.woche_von("2026-11-16T00:30:00+02:00"), "2026-W46")  # in UTC noch Sonntag
        self.assertEqual(dashboard.woche_von("2026-11-15T23:30:00-02:00"), "2026-W47")


class JeEtappe(Lage):
    def story(self, db, kennung, etappe, status, fertige, sprint=None, zwischenstaende=0):
        db.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, etappe, status, ersteller, erstellt, geaendert, sprint) "
                   "VALUES (?, 'story', 'x', 'x', 'x', 'x', 'x', ?, ?, 'x', ?, ?, ?)", (kennung, etappe, status, JETZT.isoformat(), JETZT.isoformat(), sprint))
        for i, fertig in enumerate([1] * fertige + [0] * zwischenstaende):
            db.execute("INSERT INTO berichte (id, eintrag, runde, agent, instanz, fence, zusammenfassung, belege, fertig, ts) "
                       "VALUES (?, ?, ?, 'a', '', 1, '', '[]', ?, ?)", (f"R-{kennung}-{i}", kennung, i + 1, fertig, JETZT.isoformat()))

    def etappen(self):
        return {(z["Planung"], z["Etappe"]): z for z in tabelle(self.lage(), "Runden je abgenommener Story je Etappe")}

    def test_c_schnitt_nur_ueber_abgenommene_und_strich_ohne(self):
        with kern.transaktion() as db:
            self.story(db, "S-901", "1", "abgenommen", 1, zwischenstaende=2)  # Zwischenstände sind keine Runde
            self.story(db, "S-902", "1", "abgenommen", 3)
            self.story(db, "S-903", "1", "in_arbeit", 5)
            self.story(db, "S-904", "2", "in_arbeit", 2)
        etappen = self.etappen()
        self.assertEqual(etappen[("-", "1")]["Runden im Schnitt"], "2.0")
        self.assertEqual(etappen[("-", "1")]["abgenommene Stories"], "2")
        self.assertEqual(etappen[("-", "2")]["Runden im Schnitt"], "–")

    def test_etappe_je_planung_und_verworfene_zaehlen_nicht(self):
        with kern.transaktion() as db:
            for sprint, kennung in (("SP-1", "PL-2"), ("SP-2", "PL-10")):
                db.execute("INSERT INTO sprints (id, planung, team, etappe, nummer, von, erstellt) VALUES (?, ?, 'A1', 1, 1, 'x', ?)", (sprint, kennung, JETZT.isoformat()))
            self.story(db, "S-901", "1", "abgenommen", 1, "SP-1")
            self.story(db, "S-902", "1", "abgenommen", 4, "SP-2")
            self.story(db, "S-903", "1", "verworfen", 7, "SP-1")
        self.assertEqual([(k, z["Runden im Schnitt"]) for k, z in self.etappen().items()], [(("PL-2", "1"), "1.0"), (("PL-10", "1"), "4.0")])

    def test_nicht_im_bericht_nach_aussen(self):
        text = dashboard.unternehmen()
        self.assertNotIn("Rückgaben je ISO-Woche und Ursache", text)
        self.assertNotIn("Runden je abgenommener Story je Etappe", text)


# --- S-718 (E7-a): Etappenfortschritt an Abschlusskriterien --------------------------------------------------------------------------------------------
ETAPPEN_KOPF = "## Etappen laufender Planungen (E7-a)"
TEXTE = ("Release abgenommen, nicht geschlossen", "geschlossen")
TS = JETZT.isoformat()


class S718Basis(Lage):
    """Eine laufende Planung PL-1 mit Ziel Z-1; Features und Stories legt jeder Test selbst an (Zeilen wie in JeEtappe, ohne Werkzeug)."""

    ETAPPEN = 2

    def setUp(self):
        super().setUp()
        with kern.transaktion() as db:
            db.execute("INSERT INTO planungen (id, status, etappen, aktive_etappe, gestartet_von, erstellt, geaendert) VALUES ('PL-1', 'freigegeben', ?, 1, 'gruender', ?, ?)",
                       (self.ETAPPEN, TS, TS))
            self.eintrag(db, "Z-1", "ziel", None, "", "bereit")
            db.execute("INSERT INTO planung_ziele (ziel, planung) VALUES ('Z-1', 'PL-1')")

    def eintrag(self, db, kennung, ebene, parent, etappe, status, was="x"):
        db.execute("INSERT INTO eintraege (id, ebene, parent, fuer_wen, was, wozu, konsequenz, qualitaet, etappe, status, ersteller, erstellt, geaendert) "
                   "VALUES (?, ?, ?, 'x', ?, 'x', 'x', 'x', ?, ?, 'x', ?, ?)", (kennung, ebene, parent, was, etappe, status, TS, TS))

    def feature(self, kennung, etappe, muss=(), soll=()):
        """Feature unter Z-1; je Eintrag in `muss` und `soll` ein Kriterium dieser Stufe mit diesem Ergebnis (None: ohne Ergebnis)."""
        with kern.transaktion() as db:
            self.eintrag(db, kennung, "feature", "Z-1", etappe, "bereit")
            for stufe, liste in (("muss", muss), ("soll", soll)):
                for i, ergebnis in enumerate(liste, 1):
                    schluessel = f"{stufe}{i}"
                    db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts, stufe) "
                               "VALUES (?, ?, 1, 'x', 'urteil', 'x', ?, ?)", (kennung, schluessel, TS, stufe))
                    if ergebnis:
                        ergebnisse.ergebnis_schreiben(db, kennung, schluessel, ergebnis, "messung", "Messbericht Zeile 1", "unternehmensarchitekt")

    def story(self, kennung, feature, etappe, status="in_arbeit", release=False, was="x"):
        with kern.transaktion() as db:
            self.eintrag(db, kennung, "story", feature, etappe, status, was)
        if release:
            self.kennzeichnen(kennung)

    def kennzeichnen(self, eintrag):
        """S-705: das Kennzeichen steht nur in `release_kennzeichen`."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO release_kennzeichen (eintrag, von, ts) VALUES (?, 'einheit-a-po', ?)", (eintrag, TS))

    def status(self, kennung, status):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (status, kennung))

    def zeilen(self):
        """{„PL-1 Etappe n“: [Teile der Etappenzeile nach dem Kopf]} aus `firma lage`."""
        text = self.lage()
        self.assertIn(ETAPPEN_KOPF, text)
        abschnitt = text.split(ETAPPEN_KOPF, 1)[1].split("\n## ", 1)[0]
        teile = [z[2:].split(" · ") for z in abschnitt.splitlines() if z.startswith("- ")]
        return {t[0]: t[1:] for t in teile}

    def quelle(self):
        """{(Planung, Etappe): Zeile} aus der Datenquelle des Dashboards (`dashboard.export_json`)."""
        daten = json.loads(dashboard.export_json())
        self.assertIn("etappen", daten)
        return {(z["planung"], z["etappe"]): z for z in daten["etappen"]}


class S718Zahlen(S718Basis):
    def aufbau(self):
        """k1 (a): Etappe 1 mit 3 Muss (erfuellt, nicht_erfuellt, ohne Ergebnis) und 1 Soll erfuellt, Etappe 2 mit einem Abschluss-Feature ohne Kriterien."""
        self.feature("F-1", "1", muss=("erfuellt", "nicht_erfuellt", None), soll=("erfuellt",))
        self.story("S-1", "F-1", "1", release=True)
        self.feature("F-2", "2")
        self.story("S-2", "F-2", "2", release=True)

    def test_s718_a_lage_zeigt_1_von_3_und_0_von_0(self):
        self.aufbau()
        zeilen = self.zeilen()
        self.assertEqual(zeilen["PL-1 Etappe 1"], ["Stories abgenommen 0 von 1", "Abschlusskriterien 1 von 3"])
        self.assertEqual(zeilen["PL-1 Etappe 2"], ["Stories abgenommen 0 von 1", "Abschlusskriterien 0 von 0"])

    def test_s718_b_datenquelle_liefert_abschluss_erfuellt_und_gesamt(self):
        self.aufbau()
        quelle = self.quelle()
        self.assertEqual({k: (z["abschluss_erfuellt"], z["abschluss_gesamt"]) for k, z in quelle.items()}, {("PL-1", 1): (1, 3), ("PL-1", 2): (0, 0)})
        self.assertEqual((quelle[("PL-1", 1)]["abschluss_features"], quelle[("PL-1", 2)]["abschluss_features"]), (["F-1"], ["F-2"]))
        self.assertEqual(dashboard.schema_fehler(json.loads(dashboard.export_json()), json.loads(dashboard.SCHEMA_PFAD.read_text(encoding="utf-8"))), [])

    def test_s718_b_juengstes_ergebnis_zaehlt_wie_muss(self):
        """Dieselbe Rechnung wie Muss je Ziel: das jüngste Ergebnis der aktuellen Fassung gilt."""
        self.aufbau()
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, "F-1", "muss1", "nicht_erfuellt", "messung", "Messbericht Zeile 2", "unternehmensarchitekt")
        self.assertEqual(self.quelle()[("PL-1", 1)]["abschluss_erfuellt"], 0)
        with kern.lesen() as db:
            muss = dashboard.ziel_fortschritt(db, "Z-1")["muss"]
        self.assertEqual(muss, {"erfuellt": 0, "gesamt": 3}, "die Zahl Muss rechnet dasselbe")

    def test_s718_c_ohne_release_story_strich_und_leere_felder(self):
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET etappen = 3 WHERE id = 'PL-1'")
        self.feature("F-1", "1", muss=("erfuellt",))
        self.story("S-1", "F-1", "1", release=True)
        self.feature("F-2", "2", muss=("erfuellt", "erfuellt"))
        self.story("S-2", "F-2", "2", status="abgenommen", was="Release-E2")  # das Wort im Text ist kein Kennzeichen
        zeilen = self.zeilen()
        self.assertEqual(zeilen["PL-1 Etappe 2"], ["Stories abgenommen 1 von 1", "Abschlusskriterien –"])
        self.assertEqual(zeilen["PL-1 Etappe 3"], ["Stories abgenommen 0 von 0", "Abschlusskriterien –"], "auch eine Etappe ohne Story")
        quelle = self.quelle()
        for etappe in (2, 3):
            z = quelle[("PL-1", etappe)]
            self.assertEqual((z["abschluss_erfuellt"], z["abschluss_gesamt"], z["zustand"], z["abschluss_features"]), (None, None, None, []))
        self.assertEqual((quelle[("PL-1", 1)]["abschluss_erfuellt"], quelle[("PL-1", 1)]["abschluss_gesamt"]), (1, 1))


class S718Zustand(S718Basis):
    def eine_etappe(self, muss, status):
        self.feature("F-1", "1", muss=muss)
        self.story("S-1", "F-1", "1", status=status, release=True)
        return self.zeilen()["PL-1 Etappe 1"], self.quelle()[("PL-1", 1)]

    def test_s718_d_abgenommen_1_von_3_nicht_geschlossen(self):
        zeile, quelle = self.eine_etappe(("erfuellt", "nicht_erfuellt", None), "abgenommen")
        self.assertEqual(zeile, ["Stories abgenommen 1 von 1", "Abschlusskriterien 1 von 3", "Release abgenommen, nicht geschlossen"])
        self.assertEqual(quelle["zustand"], "release_abgenommen_nicht_geschlossen")

    def test_s718_d_gegenfall_abgenommen_3_von_3_geschlossen(self):
        zeile, quelle = self.eine_etappe(("erfuellt", "erfuellt", "erfuellt"), "abgenommen")
        self.assertEqual(zeile, ["Stories abgenommen 1 von 1", "Abschlusskriterien 3 von 3", "geschlossen"])
        self.assertEqual(quelle["zustand"], "geschlossen")

    def test_s718_d_gegenfall_nicht_abgenommen_1_von_3_ohne_text(self):
        zeile, quelle = self.eine_etappe(("erfuellt", "nicht_erfuellt", None), "geprueft_aussen")
        self.assertEqual(zeile, ["Stories abgenommen 0 von 1", "Abschlusskriterien 1 von 3"])
        for text in TEXTE:
            self.assertNotIn(text, zeile)
        self.assertNotIn("geschlossen", " · ".join(zeile))
        self.assertIsNone(quelle["zustand"])


class S718Klarstellung(S718Basis):
    """Klarstellung zu k1: Kennzeichen aus den Daten, am Feature für seine Stories; Features einmal; verworfene Stories zählen nicht; abgenommen erst mit
    jeder gekennzeichneten Story der Etappe."""

    def test_s718_kennzeichen_nur_am_feature(self):
        self.feature("F-1", "1", muss=("erfuellt", None))
        self.story("S-1", "F-1", "1", status="abgenommen")
        self.story("S-2", "F-1", "1")
        self.kennzeichnen("F-1")
        z = self.quelle()[("PL-1", 1)]
        self.assertEqual((z["abschluss_features"], z["abschluss_erfuellt"], z["abschluss_gesamt"], z["zustand"]), (["F-1"], 1, 2, None),
                         "beide Stories tragen das Kennzeichen des Features; S-2 ist nicht abgenommen")
        self.assertEqual(self.zeilen()["PL-1 Etappe 1"], ["Stories abgenommen 1 von 2", "Abschlusskriterien 1 von 2"])
        self.status("S-2", "abgenommen")
        self.assertEqual(self.zeilen()["PL-1 Etappe 1"], ["Stories abgenommen 2 von 2", "Abschlusskriterien 1 von 2", "Release abgenommen, nicht geschlossen"])

    def test_s718_zwei_features_eines_mit_zwei_gekennzeichneten_stories(self):
        self.feature("F-1", "1", muss=("erfuellt", "nicht_erfuellt"))
        self.story("S-1", "F-1", "1", status="abgenommen", release=True)
        self.story("S-2", "F-1", "1", status="abgenommen", release=True)
        self.feature("F-3", "1", muss=("erfuellt",), soll=("nicht_erfuellt",))
        self.story("S-3", "F-3", "1", release=True)
        z = self.quelle()[("PL-1", 1)]
        self.assertEqual((z["abschluss_features"], z["abschluss_erfuellt"], z["abschluss_gesamt"]), (["F-1", "F-3"], 2, 3), "F-1 zählt einmal")
        self.assertIsNone(z["zustand"], "S-3 ist nicht abgenommen, also die Release-Story der Etappe nicht")
        self.assertEqual(self.zeilen()["PL-1 Etappe 1"], ["Stories abgenommen 2 von 3", "Abschlusskriterien 2 von 3"])
        self.status("S-3", "abgenommen")
        self.assertEqual(self.quelle()[("PL-1", 1)]["zustand"], "release_abgenommen_nicht_geschlossen")

    def test_s718_verworfene_story_zaehlt_nicht(self):
        self.feature("F-1", "1", muss=("erfuellt",))
        self.story("S-1", "F-1", "1", status="abgenommen", release=True)
        self.feature("F-4", "1", muss=(None, None))
        self.story("S-4", "F-4", "1", status="verworfen", release=True)
        self.feature("F-5", "2", muss=(None,))
        self.story("S-5", "F-5", "2", status="verworfen", release=True)
        zeilen = self.zeilen()
        self.assertEqual(zeilen["PL-1 Etappe 1"], ["Stories abgenommen 1 von 1", "Abschlusskriterien 1 von 1", "geschlossen"])
        self.assertEqual(zeilen["PL-1 Etappe 2"], ["Stories abgenommen 0 von 0", "Abschlusskriterien –"])
        self.assertEqual(self.quelle()[("PL-1", 1)]["abschluss_features"], ["F-1"])

    def test_s718_nur_laufende_planungen(self):
        self.feature("F-1", "1", muss=("erfuellt",))
        self.story("S-1", "F-1", "1", release=True)
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'abgeschlossen' WHERE id = 'PL-1'")
        self.assertEqual(self.quelle(), {})
        self.assertIn(f"{ETAPPEN_KOPF}\n\n", self.lage())
        self.assertIn("keine laufende Planung", self.lage().split(ETAPPEN_KOPF, 1)[1].split("\n## ", 1)[0])


if __name__ == "__main__":
    unittest.main()
