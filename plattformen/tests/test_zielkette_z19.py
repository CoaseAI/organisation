"""0.16.6, OPL-51: Abnahmetest des Patches, Replay im Muster Z-19 (entscheidungen.md, „Abnahmetest des Patches“).

Der Fall: Ein Ziel hat vier Muss-Kriterien, Features und Stories decken nur zwei davon, alle Stories sind abgenommen. Bei Z-19 war die Planung erteilt,
jedes Feature abgenommen und das Ziel trotzdem nicht erreicht. Hier läuft dieselbe Lage über die echten Verben:
- (a) Der Planantrag und die Erteilung verweigern `abdeckung_fehlt` mit genau den Lücken k3 und k4.
- (c) Die Feature-Abnahme verweigert ohne Messstand des getragenen Zielkriteriums (`zielkriterium_ohne_messstand`).
- (b) Am Ende der Etappe geht der Zielblick mit genau den Lücken k3 und k4 an den E-PO.
- (d) Die Zielabnahme verweigert `muss_nicht_erfuellt` (Tor aus dem eigenen Commit zu Befund 11; wer ihn streicht, streicht `test_d_*` mit).

Damit die Planung trotz der Lücken erteilt wird, läuft sie wie Z-19 als Altbestand im Modus hinweis (E-4: Planungen, die beim Einspielen in Vorlage
oder Antrag stehen). Die Gegenprobe in (a) setzt dieselbe Vorlage auf pflicht, den Modus jeder Planung, die nach 0.16.6 beginnt.
Checked by: diese Datei; die Einzelheiten prüft tests/test_zielkette.py.
"""
from test_launcher import LauferTest

import backlog
import freigabe
import kern
import takt
import zielblick

TEXT = dict(was="Ziel wie Z-19", fuer_wen="Kunden", wozu="Umsatz", konsequenz="kein Umsatz", qualitaet="hoch")
KRITERIEN = [{"schluessel": "k1", "messbar": "Umsatz > 0", "pruefart": "zahl"},
             {"schluessel": "k2", "messbar": "Muss: zehn zahlende Kunden", "pruefart": "zahl"},
             {"schluessel": "k3", "messbar": "Kunden kommen wieder", "pruefart": "urteil"},
             {"schluessel": "k4", "messbar": "Muss: Preis steht auf der Seite", "pruefart": "urteil"}]


class Z19(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()

    def modus(self, p, modus):
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET abdeckung = ? WHERE id = ?", (modus, p))

    def vorlage(self):
        """Ziel z mit k1 bis k4 (alle Muss), Planung mit zwei Etappen im Modus hinweis. Feature fa (Etappe 1) trägt k1, fb (Etappe 2) trägt k2, je eine
        Story trägt das Feature-Kriterium. k3 und k4 trägt niemand. Die Planung steht in der Vorlage."""
        with self.als(None):
            z = self.ok(backlog.ziel_anlegen_mensch("gruender", kriterien=KRITERIEN, **TEXT))["id"]
        p = self.planung_offen(2)
        self.modus(p, "hinweis")
        with self.als("einheit-a-po"):
            fa, fb = (self.ok(backlog.eintrag_anlegen("feature", "Feature", "Nutzer", "Nutzen", "Lücke", "hoch", parent=z, etappe=e, teams=["A1"]))["id"]
                      for e in ("1", "2"))
            for f, k in ((fa, "k1"), (fb, "k2")):
                self.ok(backlog.kriterium_setzen(f, "f1", "Teil des Umsatzes gemessen", "zahl"))
                self.ok(backlog.kriterium_traegt(f, "f1", f"{z}:{k}"))
                self.ok(backlog.bereit_setzen(f))
        self.einheiten_fertig(p)
        sa, sb = self.story_eingeplant(p, fa, 1), self.story_eingeplant(p, fb, 2)
        self.teams_fertig(p)
        self.assertEqual(self.planung_von(z)["status"], "vorlage")
        return z, p, fa, fb, sa, sb

    def erteilt(self):
        z, p, fa, fb, sa, sb = self.vorlage()
        self.planung_freigeben(p)
        self.assertEqual(self.planung_von(z)["status"], "freigegeben")
        return z, p, fa, fb, sa, sb

    def antrag(self, p):
        with self.als("stabs-agent"):
            return freigabe.freigabe_anfragen("planung", f"Planung {p}", "Probe", "keines", "ablehnen", "Vorlage", {"planung": p})

    def abnehmen(self, feature, messungen=None):
        with self.als("einheit-a-po"):
            return backlog.abnehmen(feature, messungen=messungen)

    def luecken(self, z):
        return [f"zielkriterium_ohne_traeger:{z}:k3", f"zielkriterium_ohne_traeger:{z}:k4"]

    def test_a_antrag_und_erteilung_verweigern_abdeckung_fehlt(self):
        z, p, fa, fb, sa, sb = self.vorlage()
        self.modus(p, "pflicht")  # Gegenprobe: dieselbe Vorlage im Modus jeder neuen Planung
        daten = self.nein(self.antrag(p), "abdeckung_fehlt")["daten"]
        self.assertEqual(daten["luecken"], self.luecken(z))
        self.modus(p, "hinweis")  # Altbestand: Der Stab beantragt ohne Sperre, wie bei Z-19
        antrag = self.ok(self.antrag(p))["id"]
        self.modus(p, "pflicht")
        with self.als(None):
            daten = self.nein(freigabe.erteilen(antrag, "gruender"), "abdeckung_fehlt")["daten"]
        self.assertEqual(daten["luecken"], self.luecken(z))
        self.assertEqual(self.planung_von(z)["status"], "beantragt", "Die Transaktion rollt zurück")

    def test_c_und_b_feature_abnahme_ohne_messstand_und_zielblick_am_etappenende(self):
        z, p, fa, fb, sa, sb = self.erteilt()
        self.story_durch(sa)
        daten = self.nein(self.abnehmen(fa), "zielkriterium_ohne_messstand")["daten"]  # (c)
        self.assertEqual((daten["paare"], daten["messen"]), ([f"{fa}:f1->{z}:k1"], ["f1"]))
        self.assertEqual(self.planung_von(z)["aktive_etappe"], 1, "Ohne Abnahme endet die Etappe nicht")
        self.ok(self.abnehmen(fa, {"f1": {"status": "erfuellt", "wert": "3", "beleg": "Auswertung des Umsatzes, B-7"}}))
        # (b) Ende der Etappe 1: Der Zielblick merkt den E-PO vor, mit genau den Lücken k3 und k4.
        self.assertEqual(self.planung_von(z)["aktive_etappe"], 2)
        with kern.lesen() as db:
            marken = {r["schluessel"]: r["zustand"] for r in db.execute("SELECT schluessel, zustand FROM takt_versuche WHERE schluessel LIKE ?",
                                                                        (zielblick.MARKE + "%",))}
            bericht = zielblick.bericht(db, p, "A")
        self.assertEqual(marken, {zielblick.marke(p, 1, "A"): "faellig"})
        self.assertEqual(bericht["luecken"], self.luecken(z))
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["art"] == "zielblick"]
        self.assertEqual([(a["agent"], a["zielblick"]) for a in arbeit], [("einheit-a-po", (p, 1, "A"))])
        for luecke in self.luecken(z):
            self.assertIn(luecke, arbeit[0]["auftrag"])
        for gedeckt in ("k1", "k2"):
            self.assertNotIn(f"zielkriterium_ohne_traeger:{z}:{gedeckt}", arbeit[0]["auftrag"])
        # Wie bei Z-19: alle Stories abgenommen, die Planung ist zu Ende. Der Zielblick der letzten Etappe nennt dieselben Lücken.
        self.story_durch(sb)
        self.ok(self.abnehmen(fb, {"f1": {"status": "erfuellt", "wert": "7", "beleg": "Auswertung des Umsatzes, B-8"}}))
        self.assertEqual(self.planung_von(z)["status"], "abgeschlossen")
        with kern.lesen() as db:
            zustand = db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = ?", (zielblick.marke(p, 2, "A"),)).fetchone()["zustand"]
            self.assertEqual((zustand, zielblick.bericht(db, p, "A")["luecken"]), ("faellig", self.luecken(z)))

    def test_d_zielabnahme_verweigert_muss_nicht_erfuellt(self):
        z, p, fa, fb, sa, sb = self.erteilt()
        for story, feature in ((sa, fa), (sb, fb)):
            self.story_durch(story)
            self.ok(self.abnehmen(feature, {"f1": {"status": "erfuellt", "wert": "3", "beleg": "Auswertung des Umsatzes, B-7"}}))
        self.assertEqual(self.planung_von(z)["status"], "abgeschlossen", "Alle Stories und Features sind abgenommen, wie bei Z-19")
        with self.als(None):
            daten = self.nein(backlog.ziel_abnehmen_mensch("gruender", z), "muss_nicht_erfuellt")["daten"]
        self.assertEqual(daten["kriterien"], [{"kriterium": f"{z}:{k}", "status": "offen"} for k in ("k1", "k2", "k3", "k4")])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM eintraege WHERE id = ?", (z,)).fetchone()["status"], "bereit")
