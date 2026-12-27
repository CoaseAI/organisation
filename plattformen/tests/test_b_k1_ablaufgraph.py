"""Z-39 B-k1: Ablaufgraph. Je Story eine Klasse, jede mit Negativfall: S-495 (Knoten und Kanten), S-496 (Felder am Außenschritt), S-502 (H-23, H-46),
S-503 (Prüfskript-Messlauf als Knoten), S-497 (Review als Knoten und Tor der Feature-Abnahme), S-498 (Messzeitpunkt als Feld am Kriterium), S-501 (Probeaufruf),
S-499 (Wartezeit aus max_parallel als Knotenzeit), S-500 (Restpfade in fester Reihenfolge; Regression T-55)."""
import ast
import contextlib
import copy
import importlib
import io
import json
import os
import random
import sqlite3
from datetime import timedelta, timezone
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER
from test_aussen import AussenTest
import test_b_k4_planlinter as linter
import test_b_k5_messregeln as messregeln
import aufrufe as befehle  # S-685: vorher aus der Testdatei, die heute test_kern_identitaet heißt

import ablaufgraph
import aussen
import backlog
import bus
import cli
import ergebnisse
import eskalation
import freigabe
import fristuhr
import guard
import kern
import menschwarten
import planlinter
import planung
import profile
import takt
import uebergaenge_warten
import zielblick
import zielpruefung
import zielrunden

ARCHITEKT = "unternehmensarchitekt"
LINTER_LADEN, LINTER_REGELN = planlinter.laden, dict(planlinter.REGELN)  # vor jeder Ersetzung


class GraphTest(AussenTest):
    def graph(self, story):
        with kern.lesen() as db:
            return ablaufgraph.graph(db, planung.planung_von(db, story)["id"])

    def setzen(self, von, nach):
        with kern.transaktion() as db:
            ablaufgraph.kante_setzen(db, von, nach, "test")

    def verweigert(self, grund, funktion, *args):
        with self.assertRaises(kern.Verweigert) as fehler:
            funktion(*args)
        self.assertEqual(str(fehler.exception.grund), grund)
        return fehler.exception


# --- S-495 --------------------------------------------------------------------------

class Graph(GraphTest):
    def voll(self):
        """Planung mit zwei Stories, Außenschritt, Termin zu Story und Planung und Freigabe."""
        feature = self.feature_bereit()
        s1 = self.story_entwurf(feature)
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(s1, "s1", "Test grün", "urteil"))
            self.traeger_setzen(s1)
            self.ok(backlog.bereit_setzen(s1))
        s2 = self.story_bereit(feature)
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_setzen(s2, s1))
        with self.als("a1-po"):
            termin = self.ok(bus.termin_anfragen(["a1-teamcoach"], "Abstimmung", story=s1))["id"]
        schritt = self.ok(self.anlegen("a1-po", s1))["id"]
        return feature, s1, s2, termin, schritt

    def test_knoten_und_gerichtete_kanten_ohne_kreis_und_ohne_knoten_ohne_kante(self):
        feature, s1, s2, termin, schritt = self.voll()
        g = self.graph(s1)
        self.assertLessEqual({"planung", "ziel", "feature", "story", "aussenschritt", "kriterium", "termin", "freigabe"}, {k["art"] for k in g["knoten"].values()})
        kanten = set(g["kanten"])
        for kante in ((f"aussenschritt:{schritt}", f"story:{s1}"), (f"termin:{termin}", f"story:{s1}"), (f"story:{s1}", f"story:{s2}"),
                      (f"story:{s2}", f"feature:{feature}"), (f"kriterium:{s1}:s1", f"story:{s1}"), (f"kriterium:{s1}:s1", f"kriterium:{feature}:f1")):
            self.assertIn(kante, kanten)
        plan = f"planung:{self.planung_von(s1)['id']}"
        self.assertTrue(any(v.startswith("freigabe:") and n == plan for v, n in kanten))
        self.assertEqual(len(ablaufgraph.ohne_kante(g)), 0)
        self.assertEqual(ablaufgraph.kreis(g), [])
        self.assertEqual(ablaufgraph.ungerichtet(g), [])
        self.assertTrue(ablaufgraph.pruefen(g))
        self.assertEqual(g, self.graph(s1), "gleiche Datenbank, gleicher Graph")

    def test_kreis_knoten_ohne_kante_gegenkante_und_fremde_kante_verweigert(self):
        g = self.graph(self.story_bereit())
        a, b, c = sorted(g["knoten"])[:3]
        self.assertTrue(ablaufgraph.pruefen(g))
        leer = {"knoten": {a: {}, b: {}, c: {}}, "kanten": []}
        self.assertEqual(self.verweigert("kreis", ablaufgraph.pruefen, {**leer, "kanten": [(a, b), (b, c), (c, a)]}).daten["knoten"], [a, b, c])
        self.assertEqual(self.verweigert("knoten_ohne_kante", ablaufgraph.pruefen, {**leer, "kanten": [(a, b)]}).daten["knoten"], [c])
        self.verweigert("kante_ungerichtet", ablaufgraph.pruefen, {**leer, "kanten": [(a, b), (b, a), (b, c)]})
        self.verweigert("kante_ungerichtet", ablaufgraph.pruefen, {**leer, "kanten": [(a, b), (b, c), (c, c)]})
        self.verweigert("kante_unbekannt", ablaufgraph.pruefen, {**leer, "kanten": [(a, b), (b, c), (c, "story:S-99")]})
        with kern.lesen() as db:
            self.verweigert("planung_unbekannt", ablaufgraph.graph, db, "PL-99")

    def test_ausdrueckliche_kante_haelt_die_story_bis_der_termin_da_ist(self):
        story = self.story_bereit()
        gestern, morgen = ((kern.jetzt() + timedelta(days=n)).date().isoformat() for n in (-1, 1))
        self.setzen(f"termin:{gestern}", f"story:{story}")
        self.setzen(f"termin:{morgen}", f"story:{story}")
        g = self.graph(story)
        self.assertEqual((g["knoten"][f"termin:{gestern}"]["erfuellt"], g["knoten"][f"termin:{morgen}"]["erfuellt"]), (True, False))
        self.assertTrue(ablaufgraph.pruefen(g))
        with self.als("a1-autor-1"):
            self.assertEqual(self.nein(backlog.ziehen(story), "vorgaenger_offen")["daten"]["vorgaengerinnen"], [f"termin:{morgen}"])
        with kern.transaktion() as db:
            ablaufgraph.kante_entfernen(db, f"termin:{morgen}", f"story:{story}", "test")
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))

    def test_kante_auf_fremdes_freigegebenes_und_geloeschtes(self):
        story = self.story_bereit()
        schritt = self.ok(self.anlegen("stabs-agent", self.planung_ziel(story)))["id"]
        self.setzen(f"aussenschritt:{schritt}", f"story:{story}")
        with kern.lesen() as db:
            self.assertEqual(ablaufgraph.eingang_offen(db, story), [f"aussenschritt:{schritt}"])
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", schritt, "nicht nötig"))
        with kern.lesen() as db:
            self.assertEqual(ablaufgraph.eingang_offen(db, story), [f"aussenschritt:{schritt}"], "abgelehnt ist nicht erfüllt")
        with kern.transaktion() as db:
            db.execute("UPDATE ablauf_kanten SET von = 'aussenschritt:AS-99'")
        with kern.lesen() as db:
            self.assertEqual(ablaufgraph.eingang_offen(db, story), ["aussenschritt:AS-99"], "unbekannt ist nie erfüllt")

    def planung_ziel(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT parent FROM eintraege WHERE id = (SELECT parent FROM eintraege WHERE id = ?)", (story,)).fetchone()["parent"]

    def test_kante_setzen_verweigert(self):
        feature = self.feature_bereit()
        s1 = self.story_entwurf(feature)
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(s1, "s1", "Test grün", "urteil"))
            self.traeger_setzen(s1)
            self.ok(backlog.bereit_setzen(s1))
        s2 = self.story_bereit(feature)
        for von in ("story:S-99", "freigabe:FR-99", "termin:2027-02-30", "termin:T-99", "aussenschritt:AS-99", "unsinn", "kriterium:" + s1 + ":gibtesnicht"):
            self.verweigert("knoten_unbekannt", self.setzen, von, f"story:{s1}")
        self.verweigert("nur_stories", self.setzen, f"story:{s1}", f"feature:{feature}")
        self.verweigert("sich_selbst", self.setzen, f"story:{s1}", f"story:{s1}")
        self.verweigert("kreis", self.setzen, f"feature:{feature}", f"story:{s1}")
        self.setzen(f"story:{s1}", f"story:{s2}")
        self.assertEqual(self.letzter("ablaufgraph.kante_setzen")["daten"], {"von": f"story:{s1}", "nach": f"story:{s2}"})
        self.verweigert("duplikat", self.setzen, f"story:{s1}", f"story:{s2}")
        self.verweigert("kreis", self.setzen, f"story:{s2}", f"story:{s1}")
        with self.als("a1-po"):  # der Kreis liefe über die ausdrückliche Kante, `_erreicht` sieht ihn nicht
            self.nein(planung.story_vorgaenger_setzen(s1, s2), "kreis")
        with kern.transaktion() as db:
            self.verweigert("unbekannt", ablaufgraph.kante_entfernen, db, f"story:{s2}", f"story:{s1}", "test")

    def test_kante_auf_eigenen_messlauf_und_eigenes_kriterium_verweigert(self):
        feature = self.feature_bereit()
        s1 = self.story_entwurf(feature)
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(s1, "s1", "Test grün", "test", "unittest"))
            self.traeger_setzen(s1)
            self.ok(backlog.bereit_setzen(s1))
        s2 = self.story_bereit(feature)
        for knoten in (f"messlauf:{s1}:s1", f"kriterium:{s1}:s1", f"kriterium:{feature}:f1", f"review:{feature}"):
            self.verweigert("kreis", self.setzen, knoten, f"story:{s1}")
        self.setzen(f"messlauf:{s1}:s1", f"story:{s2}")
        with self.als("a1-po"):  # Wechselsperre: s2 wartet auf den Messlauf von s1, s1 wartete auf s2
            self.nein(planung.story_vorgaenger_setzen(s1, s2), "kreis")
        self.verweigert("kreis", self.setzen, f"story:{s2}", f"story:{s1}")
        self.verweigert("kreis", self.setzen, f"kriterium:{s2}:s1", f"story:{s1}")

    def test_planung_zu_jeder_art_von_knoten(self):
        feature, s1, s2, termin, schritt = self.voll()
        plan = self.planung_von(s1)["id"]
        with kern.lesen() as db:
            for knoten in (f"story:{s1}", f"feature:{feature}", f"review:{feature}", f"kriterium:{s1}:s1", f"messlauf:{s1}:s1", f"aussenschritt:{schritt}",
                           f"termin:{termin}", f"planung:{plan}"):
                self.assertEqual(ablaufgraph._planung_des(db, knoten), plan, knoten)
            for knoten in ("termin:2027-01-15", "story:S-99", "aussenschritt:AS-99", "freigabe:A-99", "planung:PL-99", "unsinn"):
                self.assertEqual(ablaufgraph._planung_des(db, knoten), "", knoten)

    def test_kreis_nennt_nur_knoten_auf_einem_kreis(self):
        g = {"knoten": dict.fromkeys("abcdxy"), "kanten": [("a", "b"), ("b", "a"), ("b", "x"), ("x", "c"), ("c", "d"), ("d", "c"), ("d", "y")]}
        self.assertEqual(ablaufgraph.kreis(g), ["a", "b", "c", "d"], "x liegt zwischen zwei Kreisen")

    def test_kein_werkzeug_setzt_kanten(self):
        for modul in (planung, aussen, backlog, bus):
            self.assertEqual([w.__name__ for w in modul.WERKZEUGE if "kante" in w.__name__], [])


# --- S-496 --------------------------------------------------------------------------

class Felder(GraphTest):
    FELDER = ("bediener", "faellig", "ablauf", "rueckzug", "ergebnis_typ")

    def werte(self, **mehr):
        return {"bediener": "gruender", "faellig": (kern.jetzt() + timedelta(days=2)).isoformat(), "ablauf": "eskalieren", "rueckzug": "anleger",
                "ergebnis_typ": "zahl", "wirkung": "keine", **mehr}

    def roh(self, bezug, art="messung", zweck="Zeiten messen", **felder):
        """Ohne die Füllung von `FirmaTest`, also der Weg jedes Agenten."""
        with self.als("stabs-agent"):
            return aussen.aussenschritt_anlegen.__wrapped__(art, bezug, zweck, "Zahl in Sekunden", **felder)

    def test_ohne_eines_der_felder_verweigert(self):
        ziel = self.ziel_bereit()
        for feld in self.FELDER:
            for leer in (None, "", "  "):
                with self.subTest(feld=feld, leer=leer):
                    werte = self.werte()
                    werte.pop(feld) if leer is None else werte.update({feld: leer})
                    self.nein(self.roh(ziel, **werte), f"pflichtfeld_leer:{feld}")
                    self.assertEqual(self.letzter("aussen.aussenschritt_anlegen")["daten"]["grund"], f"pflichtfeld_leer:{feld}")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM aussenschritte").fetchone()[0], 0)

    def test_falscher_wert_verweigert(self):
        ziel = self.ziel_bereit()
        gestern = (kern.jetzt() - timedelta(days=1)).isoformat()
        for feld, werte in (("bediener", ("max", "unternehmensarchitekt")), ("faellig", ("bald", gestern, "2026-13-01")), ("ablauf", ("nichts", "Wecken")),
                            ("rueckzug", ("alle", "gruender")), ("ergebnis_typ", ("text", "Zahl"))):
            for wert in werte:
                with self.subTest(feld=feld, wert=wert):
                    self.nein(self.roh(ziel, **self.werte(**{feld: wert})), f"{feld}_ungueltig")
        for typ in ("zahl", "datei", "urteil"):
            self.assertEqual(self.nein(self.roh(ziel, art="go", **self.werte(ergebnis_typ=typ)), "ergebnis_typ_ungueltig")["daten"]["erlaubt"], ["befund"])

    def test_der_schritt_und_sein_knoten_tragen_die_felder(self):
        story = self.story_bereit()
        werte = self.werte()
        schritt = self.ok(self.roh(story, **werte))["id"]
        with self.als("a1-po"):
            zeige = self.ok(aussen.aussenschritt_zeigen(schritt))
        knoten = self.graph(story)["knoten"][f"aussenschritt:{schritt}"]
        nachweis = self.letzter("aussen.aussenschritt_anlegen")["daten"]
        for feld in ("ablauf", "rueckzug", "ergebnis_typ"):
            self.assertEqual((zeige["angaben"][feld], knoten[feld], nachweis[feld]), (werte[feld],) * 3)
        self.assertEqual((zeige["angaben"]["faellig"], knoten["faellig"], knoten["bediener"]), (werte["faellig"], werte["faellig"], "gruender"))

    def test_faellig_steht_in_utc(self):
        ziel = self.ziel_bereit()
        zeit = (kern.jetzt() + timedelta(days=2)).replace(microsecond=0)
        for n, stunden in enumerate((2, -8)):
            schritt = self.ok(self.roh(ziel, zweck=f"Zone {n}", **self.werte(faellig=zeit.astimezone(timezone(timedelta(hours=stunden))).isoformat())))["id"]
            with kern.lesen() as db:
                self.assertEqual(aussen.angaben(db, schritt)["faellig"], zeit.isoformat())
            self.assertEqual(self.letzter("aussen.aussenschritt_anlegen")["daten"]["faellig"], zeit.isoformat())
        self.nein(self.roh(ziel, **self.werte(faellig="9999-12-31T23:59:59-01:00")), "faellig_ungueltig")

    def test_schritt_der_plattform_ist_erst_ab_messbarkeit_ueberfaellig(self):
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        with kern.transaktion() as db:
            schritt = aussen.anlegen_intern(db, "messung", feature, "z", "e", kriterium=f"{feature}:f1", faellig="PL-1/E1")["id"]
        spaet = kern.jetzt() + timedelta(days=30)
        marke = kern.jetzt() + timedelta(days=10)

        def liste(jetzt):
            with kern.lesen() as db:
                return [(z["id"], z["ueberfaellig_min"]) for z in aussen.abgelaufen(db, jetzt) if z["id"] == schritt]
        self.assertEqual(liste(spaet), [], "noch nicht messbar")
        with kern.transaktion() as db:
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 0)", (f"aussen_messbar:{schritt}", marke.isoformat()))
        self.assertEqual(liste(spaet), [], "wieder nicht messbar")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
        frist = timedelta(minutes=uebergaenge_warten.frist("aussenschritt", "anfrage")[0])
        self.assertEqual(liste(marke + frist - timedelta(minutes=1)), [])
        self.assertEqual(liste(marke + frist + timedelta(minutes=5)), [(schritt, 5)])

    def abschliessen(self, schritt, **mehr):
        with self.als(ARCHITEKT):
            return aussen.aussenschritt_abschliessen(schritt, **{"notiz": "gemessen", **mehr})

    def test_ergebnis_hat_den_typ(self):
        ziel = self.ziel_bereit()
        zahl, urteil, datei, befund = (self.ok(self.roh(ziel, art="werkzeug", zweck=t, **self.werte(ergebnis_typ=t)))["id"] for t in ("zahl", "urteil", "datei", "befund"))
        for mehr in ({}, {"wert": "schnell"}, {"wert": "nan"}, {"wert": "1e5"}, {"wert": ""}):
            self.nein(self.abschliessen(zahl, **mehr), "ergebnis_typ_verletzt")
        self.nein(self.abschliessen(zahl, wert="3", status="erfuellt"), "ergebnis_ohne_kriterium")
        self.ok(self.abschliessen(zahl, wert="3.5"))
        for mehr in ({}, {"status": "gut"}):
            self.nein(self.abschliessen(urteil, **mehr), "ergebnis_typ_verletzt")
        self.ok(self.abschliessen(urteil, status="nicht_erfuellt"))
        self.nein(self.abschliessen(datei), "ergebnis_typ_verletzt")
        self.nein(self.abschliessen(befund, wert="3"), "ergebnis_ohne_kriterium")
        self.ok(self.abschliessen(befund))
        with kern.lesen() as db:
            stand = [(a["ergebnis_status"], a["ergebnis_wert"]) for a in (aussen.angaben(db, s) for s in (zahl, urteil, datei, befund))]
        self.assertEqual(stand, [("", "3.5"), ("nicht_erfuellt", ""), ("", ""), ("", "")])

    def test_schritt_der_plattform_traegt_alle_felder_und_bestand_bleibt(self):
        feature = self.feature_bereit()
        with kern.transaktion() as db:
            schritt = aussen.anlegen_intern(db, "messung", feature, "z", "e", kriterium=f"{feature}:f1", faellig="PL-1/E1")["id"]
            felder = aussen.angaben(db, schritt)
            self.assertTrue(all(felder[f] for f in ("faellig", "ablauf", "rueckzug", "ergebnis_typ")), felder)
        alt = self.ok(self.anlegen("stabs-agent", feature))["id"]
        with kern.transaktion() as db:
            db.execute("DELETE FROM aussenschritt_angaben WHERE aussenschritt = ?", (alt,))
        with kern.lesen() as db:
            self.assertEqual(aussen.angaben(db, alt), {})
        self.ok(self.abschliessen(alt))


# --- S-502 --------------------------------------------------------------------------

class H23(GraphTest):
    """Konfliktkanten ohne Kreis (PS-8) und T-16: Ein Kreis wird beim Setzen verweigert."""
    KNOTEN = ["1", "2", "3", "4"]
    KANTEN = [("4", "2"), ("3", "1")]
    KONFLIKTE = [("1", "4"), ("2", "3")]

    def test_h23_richtung_nach_kennung_allein_schliesst_den_kreis(self):
        """Das Gegenbeispiel des Prüfberichts: 1→4→2→3→1."""
        nach_kennung = [*self.KANTEN, ("1", "4"), ("2", "3")]
        self.verweigert("kreis", ablaufgraph.wellen, self.KNOTEN, nach_kennung)
        self.verweigert("kreis", ablaufgraph.konflikt_kanten, self.KNOTEN, nach_kennung, self.KONFLIKTE)

    def test_h23_die_regel_schliesst_keinen_kreis_und_ordnet_jedes_paar(self):
        neu = ablaufgraph.konflikt_kanten(self.KNOTEN, self.KANTEN, self.KONFLIKTE)
        self.assertEqual(neu, [("4", "1"), ("3", "2")], "Welle der Ausgangsliste geht vor Kennung")
        alle = [*self.KANTEN, *neu]
        self.assertEqual(ablaufgraph.kreis({"knoten": dict.fromkeys(self.KNOTEN), "kanten": alle}), [])
        for a, b in self.KONFLIKTE:
            self.assertNotEqual(ablaufgraph.erreicht(alle, a, b), ablaufgraph.erreicht(alle, b, a))
        for andere in (self.KONFLIKTE[::-1], [(b, a) for a, b in self.KONFLIKTE], [*self.KONFLIKTE, *self.KONFLIKTE]):
            self.assertEqual(ablaufgraph.konflikt_kanten(self.KNOTEN[::-1], self.KANTEN[::-1], andere), neu, "unabhängig von der Reihenfolge der Eingabe")

    def test_h23_vorhandener_weg_gleiche_welle_und_fehler(self):
        self.assertEqual(ablaufgraph.konflikt_kanten(["S-2", "S-10"], [], [("S-10", "S-2")]), [("S-2", "S-10")], "S-2 vor S-10")
        self.assertEqual(ablaufgraph.konflikt_kanten(["a", "b", "c"], [("a", "b"), ("b", "c")], [("c", "a")]), [], "der Weg besteht schon")
        self.assertEqual(ablaufgraph.konflikt_kanten(["a", "b", "c"], [], [("b", "c"), ("a", "c"), ("a", "b")]), [("a", "b"), ("a", "c"), ("b", "c")])
        self.verweigert("knoten_unbekannt", ablaufgraph.konflikt_kanten, ["a"], [], [("a", "b")])
        self.verweigert("sich_selbst", ablaufgraph.konflikt_kanten, ["a"], [], [("a", "a")])
        for kante in (("a", "x"), ("x", "a")):
            self.assertEqual(self.verweigert("knoten_unbekannt", ablaufgraph.konflikt_kanten, ["a"], [kante], []).daten["knoten"], ["x"])

    def test_t16_kreis_ueber_vorgaengerin_und_graph(self):
        feature = self.feature_bereit()
        self.phase_teams(feature)
        s1, s2, s3 = (self.story_entwurf(feature) for _ in range(3))
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_setzen(s2, s1))
            self.ok(planung.story_vorgaenger_setzen(s3, s2))
            self.nein(planung.story_vorgaenger_setzen(s1, s3), "kreis")
        self.verweigert("kreis", self.setzen, f"story:{s3}", f"story:{s1}")
        self.assertTrue(ablaufgraph.pruefen(self.graph(s1)))


class H23InDerVorlage(GraphTest):
    """H-23 auf dem echten Weg: `planung_lesen` schlägt die Kanten vor, wo das Tor des Plan-Linters gilt. Schwere und Grenzwert sind Testwerte."""

    def setUp(self):
        super().setUp()
        daten = linter.testdaten("L1")
        for patch in (mock.patch.object(planlinter, "laden", return_value=daten), linter.nur("L1"), linter.ohne_befundregeln()):
            patch.start()
            self.addCleanup(patch.stop)
        self.feature = self.feature_bereit()
        self.p = self.phase_teams(self.feature)
        self.s = [self.story_entwurf(self.feature) for _ in range(4)]

    def aendert(self, *werte):
        with kern.transaktion() as db:
            for sid, wert in zip(self.s, werte):
                db.execute("UPDATE eintraege SET aendert = ? WHERE id = ?", (wert, sid))

    def lesen(self):
        with self.als("a1-po"):
            return self.ok(planung.planung_lesen(self.p))

    def vorschlag(self):
        return [(z["von"], z["nach"], z["pfade"]) for z in self.lesen()["planlinter"]["konflikt_kanten"]]

    def kante(self, von, nach):
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_setzen(nach, von))

    def test_gegenbeispiel_aus_h23_ohne_kreis_und_nichts_wird_gesetzt(self):
        eins, zwei, drei, vier = self.s
        self.kante(vier, zwei)
        self.kante(drei, eins)
        self.aendert("a/x.py", "b/y.py", "b/y.py", "a/x.py")
        self.assertEqual(self.vorschlag(), [(vier, eins, ["a/x.py"]), (drei, zwei, ["b/y.py"])])
        with kern.lesen() as db:
            self.assertEqual(sorted(tuple(z) for z in db.execute("SELECT vorgaengerin, story FROM story_vorgaenger")), sorted([(vier, zwei), (drei, eins)]))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ablauf_kanten").fetchone()[0], 0)

    def test_ordner_ueberlappt_die_datei_darin(self):
        self.aendert("a/", "a/x.py", "b/y.py", "c/z.py")
        self.assertEqual([(v, n) for v, n, _ in self.vorschlag()], [(self.s[0], self.s[1])])

    def test_negativ_getrennte_pfade_und_vorhandener_weg(self):
        self.aendert("a/1.py", "a/2.py", "a/3.py", "keine")
        self.assertEqual(self.vorschlag(), [])
        self.aendert("a/1.py", "a/1.py")
        self.kante(*self.s[:2])
        self.assertEqual(self.vorschlag(), [])

    def test_negativ_ohne_tor_steht_nichts_in_der_vorlage(self):
        with mock.patch.object(planlinter, "laden", return_value=linter.testdaten("L1", tor="aus")):
            self.assertNotIn("planlinter", self.lesen())

    def test_negativ_kreis_bricht_das_lesen_nicht_ab(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', 't')", (self.s[0], self.s[0]))
        self.assertEqual(self.lesen()["planlinter"], {"nicht_anwendbar": [], "konflikt_kanten": [], "konflikt_fehler": "kreis"})

    def test_negativ_jeder_andere_fehler_bricht_das_lesen_nicht_ab(self):
        with mock.patch.object(ablaufgraph, "konflikt_vorschlag", side_effect=RuntimeError("x")):
            self.assertEqual(self.lesen()["planlinter"], {"nicht_anwendbar": [], "konflikt_kanten": [], "konflikt_fehler": "RuntimeError"})
        with mock.patch.object(planlinter, "_ohne_quelle", side_effect=RuntimeError("x")):
            self.assertEqual(self.lesen()["planlinter"], {"fehler": "RuntimeError"})

    def etappe(self, story, wert):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET etappe_sprint = ? WHERE id = ?", (wert, story))

    def test_fruehere_etappe_vor_kennung_und_die_kante_laesst_sich_setzen(self):
        eins, zwei, *_ = self.s
        self.aendert("a/x.py", "a/x.py", "keine", "keine")
        self.assertEqual(self.vorschlag(), [(eins, zwei, ["a/x.py"])])
        self.etappe(eins, "2")
        self.assertEqual(self.vorschlag(), [(zwei, eins, ["a/x.py"])])
        with mock.patch.object(planlinter, "laden", LINTER_LADEN):  # `setUp` lädt nur L1
            daten = linter.testdaten("L1", "G-5")
        with (mock.patch.object(planlinter, "laden", return_value=daten),
              mock.patch.object(planlinter, "REGELN", {r: LINTER_REGELN[r] for r in ("L1", "G-5")}), self.als("a1-po")):
            antwort = self.nein(planung.story_vorgaenger_setzen(zwei, eins), "spaetere_etappe")  # `planlinter.folge_pruefen`
        self.assertEqual((antwort["daten"]["regel"], antwort["daten"]["kanten"]), ("G-5", [[zwei, eins]]))
        self.kante(zwei, eins)
        self.assertEqual(self.vorschlag(), [])

    def test_fruehere_etappe_vor_welle(self):
        eins, zwei, drei, _ = self.s
        self.kante(drei, zwei)
        self.aendert("a/x.py", "a/x.py", "keine", "keine")
        self.assertEqual([(v, n) for v, n, _ in self.vorschlag()], [(eins, zwei)], "ohne Etappe zuerst die Welle")
        self.etappe(eins, "2")
        self.assertEqual([(v, n) for v, n, _ in self.vorschlag()], [(zwei, eins)])

    def test_hoechstens_liste_max_und_die_kuerzung_steht_da(self):
        self.aendert(*["a/x.py"] * 4)
        self.assertEqual(len(self.vorschlag()), 6)
        self.assertNotIn("konflikt_gekuerzt", self.lesen()["planlinter"])
        with mock.patch.object(zielblick, "LISTE_MAX", 2):
            stand = self.lesen()["planlinter"]
            self.assertEqual([(z["von"], z["nach"]) for z in stand["konflikt_kanten"]], [(self.s[0], self.s[1]), (self.s[0], self.s[2])])
            self.assertIs(stand["konflikt_gekuerzt"], True)

    def test_weg_ueber_ein_kriterium_zaehlt(self):
        eins, zwei, *_ = self.s
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(zwei, "s1", "Test grün", "urteil"))
        self.aendert("a/x.py", "a/x.py", "keine", "keine")
        self.assertEqual([(v, n) for v, n, _ in self.vorschlag()], [(eins, zwei)])
        self.setzen(f"kriterium:{zwei}:s1", f"story:{eins}")
        self.assertEqual(self.vorschlag(), [])

    def test_weg_ueber_eine_fremde_story_zaehlt(self):
        eins, zwei, *_ = self.s
        vor = {eins: {"S-fremd"}, "S-fremd": {zwei}}
        self.aendert("a/x.py", "a/x.py", "keine", "keine")
        with mock.patch.object(planung, "_wartet_auf", lambda db, kennung: set(vor.get(kennung, ()))), kern.lesen() as db:
            self.assertEqual(ablaufgraph.konflikt_vorschlag(db, self.p, kern.modell()), {"konflikt_kanten": []})

    def test_pfad_mit_und_ohne_produkt_ueberlappt(self):
        m = copy.deepcopy(kern.modell())
        m["teams"]["A1"]["produkte"] = ["produkt-x", "produkt-y"]

        def paare():
            with kern.lesen() as db:
                return [(z["von"], z["nach"], z["pfade"]) for z in ablaufgraph.konflikt_vorschlag(db, self.p, m)["konflikt_kanten"]]
        eins, zwei, *_ = self.s
        self.aendert("produkt-x/a/x.py", "a/x.py", "keine", "keine")
        self.assertEqual(paare(), [(eins, zwei, ["produkt-x/a/x.py"])])
        self.aendert("a/x.py", "produkt-x/a/x.py")
        self.assertEqual(paare(), [(eins, zwei, ["a/x.py"])])
        self.aendert("produkt-x/a/x.py", "produkt-y/a/x.py")
        self.assertEqual(paare(), [], "zwei Produkte, zwei Bäume")


class H46(GraphTest):
    def schritt(self, bezug, art="werkzeug", zweck="Podcast", agent="stabs-agent", rueckzug="anleger", tage=2):
        with self.als(agent):
            return self.ok(aussen.aussenschritt_anlegen(art, bezug, zweck, "Datei", wirkung="keine", rueckzug=rueckzug, ablauf="eskalieren",
                                                        faellig=(kern.jetzt() + timedelta(days=tage)).isoformat()))["id"]

    def ziehen(self, schritt, agent="stabs-agent", grund="nicht mehr nötig"):
        with self.als(agent):
            return aussen.aussenschritt_zurueckziehen(schritt, grund)

    def an(self, wert=True):
        kern.json_schreiben(kern.konfiguration_pfad(), {**kern.konfiguration(), "aussen_rueckzug": wert})

    def test_h46_fristuhr(self):
        jetzt = kern.jetzt()
        with kern.lesen() as db:
            self.assertEqual(fristuhr.verstrichen_min(db, (jetzt - timedelta(minutes=90, seconds=30)).isoformat(), jetzt), 90)
            self.assertEqual(fristuhr.verstrichen_min(db, (jetzt + timedelta(minutes=5)).isoformat(), jetzt), 0)
            self.assertEqual(fristuhr.verstrichen_min(db, kern.jetzt_iso()), 0)
            self.verweigert("zeit_ungueltig", fristuhr.verstrichen_min, db, "gestern")

    def test_h46_abgelaufen_mit_reaktion_und_ohne_nachricht(self):
        story = self.story_bereit()
        spaet, frueh = self.schritt(story, tage=3), self.schritt(story, zweck="zweiter", tage=1)
        with kern.lesen() as db:
            self.assertEqual(aussen.abgelaufen(db), [])
            nachrichten = db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0]
            spaeter = kern.jetzt() + timedelta(days=4)
            liste = aussen.abgelaufen(db, spaeter)
            self.assertEqual([(z["id"], z["bezug"], z["ablauf"]) for z in liste], [(frueh, story, "eskalieren"), (spaet, story, "eskalieren")])
            self.assertEqual([z["ueberfaellig_min"] // 1440 for z in liste], [3, 1])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0], nachrichten, "einziger Sender bleibt der Takt")
            self.assertEqual(aussen.offen_an(db, story), spaet, "er sperrt weiter")
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", frueh, "nein"))
        with kern.lesen() as db:
            self.assertEqual([z["id"] for z in aussen.abgelaufen(db, spaeter)], [spaet])
        with self.als("a1-po"):
            self.assertIsNone(self.ok(aussen.aussenschritt_zeigen(spaet))["abgelaufen"])
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritt_angaben SET faellig = ? WHERE aussenschritt = ?", ((kern.jetzt() - timedelta(hours=2)).isoformat(), spaet))
        with self.als("a1-po"):
            self.assertEqual(self.ok(aussen.aussenschritt_zeigen(spaet))["abgelaufen"]["ueberfaellig_min"], 120)

    def test_h46_rueckzug_ausgeschaltet_bis_zum_schalter(self):
        schritt = self.schritt(self.ziel_bereit())
        self.nein(self.ziehen(schritt), "rueckzug_aus")
        for wert in (False, "true", 1, None):
            self.an(wert)
            self.nein(self.ziehen(schritt), "rueckzug_aus")
        self.assertEqual(self.zeile(schritt)["status"], "anfrage")

    def test_h46_rueckzug_des_anlegers_gibt_die_story_frei(self):
        self.an()
        story = self.story_bereit()
        schritt = self.schritt(story, agent="a1-po")
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(story), "aussenschritt_offen")
        self.ok(self.ziehen(schritt, "a1-po"))
        self.assertEqual((self.zeile(schritt)["status"], self.zeile(schritt)["grund"]), ("abgelehnt", "nicht mehr nötig"))
        self.assertNotIn("nicht mehr nötig", str(self.letzter("aussen.aussenschritt_zurueckziehen")["daten"]))
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))
        self.nein(self.ziehen(schritt, "a1-po"), "status_falsch")

    def test_h46_rueckzug_steht_in_der_uebergangstabelle(self):
        for von in uebergaenge_warten.tabelle("aussenschritt")["zustaende"]:
            zeilen = [u for u in uebergaenge_warten.tabelle("aussenschritt")["uebergaenge"] if u["von"] == von and "aussenschritt_zurueckziehen" in u.get("auch_durch", [])]
            self.assertEqual([u["nach"] for u in zeilen], ["abgelehnt"] if von == "anfrage" else [], von)

    def test_h46_rueckzug_verweigert(self):
        self.an()
        ziel = self.ziel_bereit()
        eigen, keiner = self.schritt(ziel), self.schritt(ziel, zweck="fest", rueckzug="keiner")
        review = self.schritt(ziel, art="review", zweck="Review")
        go, plattform = self.schritt(ziel, zweck="Go"), self.schritt(ziel, zweck="Plattform")
        with kern.transaktion() as db:  # sonst alles erlaubt: rueckzug anleger, Status anfrage, eigener Schritt
            db.execute("UPDATE aussenschritte SET art = 'go' WHERE id = ?", (go,))
        self.assertEqual(self.nein(self.ziehen(go), "rueckzug_ausgeschlossen")["daten"]["art"], "go")
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET von = 'planung' WHERE id = ?", (plattform,))
        self.nein(self.ziehen(plattform), "nur_anleger")
        with kern.lesen() as db:  # auch die Bedingung selbst, ohne den Schutz durch nur_anleger
            self.verweigert("rueckzug_ausgeschlossen", aussen._rueckzug_pruefen, db, {"id": "planung"}, aussen._laden(db, plattform))
        self.nein(self.ziehen(eigen, "einheit-a-po"), "nur_anleger")
        self.nein(self.ziehen(eigen, ARCHITEKT), "nur_anleger")
        self.nein(self.ziehen(eigen, grund=" "), "pflichtfeld_leer:grund")
        self.nein(self.ziehen("AS-99"), "aussenschritt_unbekannt")
        self.nein(self.ziehen(keiner), "rueckzug_ausgeschlossen")
        self.nein(self.ziehen(review), "rueckzug_ausgeschlossen")
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET kriterium = ? WHERE id = ?", (f"{ziel}:k1", eigen))
        self.nein(self.ziehen(eigen), "rueckzug_ausgeschlossen")
        self.ok(self.mensch(aussen.beginnen_mensch, "gruender", eigen))
        self.nein(self.ziehen(eigen), "status_falsch")
        with kern.transaktion() as db:
            db.execute("DELETE FROM aussenschritt_angaben WHERE aussenschritt = ?", (keiner,))
        self.nein(self.ziehen(keiner), "rueckzug_ausgeschlossen")


class H46Ablauf(GraphTest):
    """Nachbesserung S-502 (Befunde 1 und 4): Nach der Fälligkeit reagiert der Takt nach dem Feld `ablauf` des Schritts (`takt._aussen_ablauf`), genau einmal
    je Schritt. eskalieren: an den Stab über `eskalation.melden` am Bezug; wecken: Kenntnis an den Bediener. Ausgeschaltet, bis Gruender `aussen_ablauf` setzt."""

    def schritt(self, bezug, ablauf="eskalieren", zweck="Podcast", tage=1):
        with self.als("stabs-agent"):
            return self.ok(aussen.aussenschritt_anlegen("werkzeug", bezug, zweck, "Datei", wirkung="keine", ablauf=ablauf,
                                                        faellig=(kern.jetzt() + timedelta(days=tage)).isoformat()))["id"]

    def an(self, wert=True):
        kern.json_schreiben(kern.konfiguration_pfad(), {**kern.konfiguration(), aussen.ABLAUF_SCHLUESSEL: wert})

    def ablauf(self, tage=2):
        return takt._aussen_ablauf(kern.modell(), kern.jetzt() + timedelta(days=tage))

    def nachrichten(self, schritt):
        with kern.lesen() as db:
            return [(z["an"], z["code"]) for z in db.execute("SELECT an, code FROM nachrichten WHERE vorgang = ? AND von = 'takt' ORDER BY rowid",
                                                             (f"aussen_frist:{schritt}",))]

    def eskalation(self, bezug):
        with kern.lesen() as db:
            zeile = eskalation.offen(db, bezug)
            return zeile["grund"] if zeile else None

    def test_s502_befund_ablauf_eskalieren_geht_einmal_an_den_stab_und_der_schritt_sperrt_weiter(self):
        self.an()
        story = self.story_bereit()
        schritt = self.schritt(story)
        self.assertEqual(self.ablauf(), [{"id": schritt, "ablauf": "eskalieren", "an": "stabs-agent"}])
        self.assertEqual(self.nachrichten(schritt), [("stabs-agent", "escalation.raise")])
        self.assertEqual(self.eskalation(story), "aussen_ablauf", "Gegenstand ist der Bezug (D-2)")
        daten = self.letzter("takt.aussen_gemeldet")["daten"]
        self.assertEqual((daten["id"], daten["stufe"], daten["an"]), (schritt, "ablauf", "stabs-agent"))
        self.assertEqual(self.ablauf(tage=5), [], "genau einmal je Schritt")
        self.assertEqual(len(self.nachrichten(schritt)), 1)
        with kern.lesen() as db:
            self.assertEqual(aussen.offen_an(db, story), schritt, "ein Außenschritt läuft nie ab")

    def test_s502_befund_ablauf_wecken_geht_als_kenntnis_an_den_bediener(self):
        self.an()
        story = self.story_bereit()
        schritt = self.schritt(story, ablauf="wecken")
        self.assertEqual(self.ablauf(), [{"id": schritt, "ablauf": "wecken", "an": "gruender"}])
        self.assertEqual(self.nachrichten(schritt), [("gruender", "info.system.notice")])
        self.assertIsNone(self.eskalation(story), "wecken eskaliert nicht")

    def test_s502_befund_ablauf_negativ_aus_vor_der_faelligkeit_und_entschieden(self):
        story = self.story_bereit()
        schritt = self.schritt(story)
        self.assertEqual(self.ablauf(), [], "ausgeliefert aus")
        for wert in (False, "true", 1, None):
            self.an(wert)
            self.assertEqual(self.ablauf(), [], wert)
        self.an()
        self.assertEqual(takt._aussen_ablauf(kern.modell(), kern.jetzt() + timedelta(hours=23)), [], "vor der Fälligkeit nichts")
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", schritt, "nein"))
        self.assertEqual(self.ablauf(), [], "ein entschiedener Schritt ist nicht abgelaufen")
        self.assertEqual(self.nachrichten(schritt), [])
        self.assertIsNone(self.eskalation(story))

    def test_s502_befund_ablauf_eskalation_endet_mit_dem_anlass(self):
        self.an()
        story = self.story_bereit()
        schritt = self.schritt(story)
        self.ablauf()
        eskalation.anlass_beenden()
        self.assertEqual(self.eskalation(story), "aussen_ablauf", "solange der Schritt offen ist, hält der Anlass")
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", schritt, "nein"))
        eskalation.anlass_beenden()
        self.assertIsNone(self.eskalation(story), "entschieden: der Anlass ist vorbei")

    def test_s502_befund_ablauf_laeuft_in_jedem_durchgang_des_takts(self):
        with mock.patch.object(takt, "faellige_arbeit", return_value=([], [])), mock.patch.object(takt, "_aussen_ablauf", return_value=[]) as ablauf:
            self.ok(takt.einmal(max_parallel=1, abgekoppelt=False))
        ablauf.assert_called_once()

    # --- Nachbesserung S-502, zweite Prüfung (Befund 2): die Ausnahmezweige der Empfängerregel ---------------------------------

    def sql(self, text, werte=()):
        with kern.transaktion() as db:
            db.execute(text, werte)

    def marke(self, schritt):
        with kern.lesen() as db:
            return db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (f"aussen_erinnert:{schritt}:ablauf",)).fetchone() is not None

    def test_s502_befund_2_architekt_als_bediener_nie_an_den_stab(self):
        """E-31: Hat der Architekt den Schritt begonnen (`aussen.bediener_wirksam`), geht eskalieren nie an den Stab, sondern als zweite Meldung (Kenntnis) an
        ihn; wecken ebenso als Kenntnis an ihn. Gegenprobe in `..._eskalieren_geht_einmal_an_den_stab_...`: mit Gruender als Bediener an den Stab."""
        self.an()
        story = self.story_bereit()
        eskaliert, weckt = self.schritt(story), self.schritt(story, ablauf="wecken", zweck="Zweiter")
        self.sql("UPDATE aussenschritte SET status = 'in_arbeit', bedient_von = ?, begonnen = ? WHERE id IN (?, ?)", (ARCHITEKT, kern.jetzt_iso(), eskaliert, weckt))
        self.assertEqual(sorted(self.ablauf(), key=lambda g: g["id"]),
                         sorted([{"id": eskaliert, "ablauf": "eskalieren", "an": ARCHITEKT}, {"id": weckt, "ablauf": "wecken", "an": ARCHITEKT}], key=lambda g: g["id"]))
        self.assertEqual(self.nachrichten(eskaliert), [(ARCHITEKT, "info.system.notice")])
        self.assertEqual(self.nachrichten(weckt), [(ARCHITEKT, "info.system.notice")])
        self.assertIsNone(self.eskalation(story), "beim Architekten nie an den Stab")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = ? AND vorgang IN (?, ?)", (kern.STAB_AGENT, f"aussen_frist:{eskaliert}",
                                                                                                              f"aussen_frist:{weckt}")).fetchone()[0], 0)

    def test_s502_befund_2_bezug_in_wartet_mensch_zweite_meldung_an_den_bediener(self):
        """S-733 (D-6): Steht der Bezug in wartet_mensch, geht eskalieren nicht an den Stab, sondern als zweite Meldung an den Bediener Gruender. Gegenprobe im
        selben Test: Ein zweiter Schritt an einer Story außerhalb von wartet_mensch eskaliert an den Stab."""
        self.an()
        story, andere = self.story_bereit(), self.story_bereit()
        schritt, gegenprobe = self.schritt(story), self.schritt(andere)
        self.sql("UPDATE eintraege SET status = ? WHERE id = ?", (menschwarten.STATUS, story))
        self.assertEqual(sorted(self.ablauf(), key=lambda g: g["id"]),
                         sorted([{"id": schritt, "ablauf": "eskalieren", "an": "gruender"}, {"id": gegenprobe, "ablauf": "eskalieren", "an": kern.STAB_AGENT}],
                                key=lambda g: g["id"]))
        self.assertEqual(self.nachrichten(schritt), [("gruender", "info.system.notice")])
        self.assertIsNone(self.eskalation(story), "wartet_mensch: keine Eskalation an den Stab")
        self.assertEqual((self.nachrichten(gegenprobe), self.eskalation(andere)), ([(kern.STAB_AGENT, "escalation.raise")], "aussen_ablauf"))

    def test_s502_befund_2_verworfener_bezug_ohne_reaktion_und_ohne_marke(self):
        """Ein Schritt mit verworfenem Bezug bleibt ohne Reaktion (das meldet `_aussen_verworfen_melden`), auch ohne Marke: Wird der Bezug wieder offen, kommt
        die Reaktion. So zeigt die Gegenprobe, dass genau der verworfene Bezug den Schritt hält."""
        self.an()
        story = self.story_bereit()
        schritt = self.schritt(story)
        self.sql("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (story,))
        with kern.lesen() as db:
            self.assertEqual([z["id"] for z in aussen.abgelaufen(db, kern.jetzt() + timedelta(days=2))], [schritt], "abgelaufen ist er")
        self.assertEqual(self.ablauf(), [])
        self.assertEqual((self.nachrichten(schritt), self.eskalation(story), self.marke(schritt)), ([], None, False))
        self.sql("UPDATE eintraege SET status = 'bereit' WHERE id = ?", (story,))
        self.assertEqual(self.ablauf(), [{"id": schritt, "ablauf": "eskalieren", "an": kern.STAB_AGENT}], "Gegenprobe: offen reagiert er")

    def test_s502_befund_2_ruhender_schritt_ohne_reaktion_und_ohne_marke(self):
        """Ein Schritt in Nacharbeit (`aussen.ruht`) bleibt ohne Reaktion und ohne Marke. `ruht` selbst prüfen die Tests von S-527; hier liefert es für genau
        diesen Schritt True. Gegenprobe: ohne Ruhe reagiert er."""
        self.an()
        story = self.story_bereit()
        schritt = self.schritt(story)
        with mock.patch.object(aussen, "ruht", side_effect=lambda db, zeile: zeile["id"] == schritt) as ruht:
            self.assertEqual(self.ablauf(), [])
        self.assertEqual([aufruf.args[1]["id"] for aufruf in ruht.call_args_list], [schritt])
        self.assertEqual((self.nachrichten(schritt), self.eskalation(story), self.marke(schritt)), ([], None, False))
        self.assertEqual(self.ablauf(), [{"id": schritt, "ablauf": "eskalieren", "an": kern.STAB_AGENT}], "Gegenprobe: ohne Ruhe reagiert er")


class H46Schalter(GraphTest):
    """Nachbesserung S-502, zweite Prüfung (Befund 1; PRUEF-REGELN Punkt 2): Kein Agentenweg schaltet `aussen_ablauf` oder `aussen_rueckzug` ein. Beide
    stehen nur in laufzeit/konfiguration.json; die schreibt kein Werkzeug, kein Befehl der CLI mit einem frei wählbaren Schlüssel und kein Takt, und der
    Guard sperrt Agenten das Schreiben dorthin. Gesetzt wird nur im Terminal des Gründers."""

    SCHALTER = (aussen.ABLAUF_SCHLUESSEL, aussen.RUECKZUG_SCHLUESSEL)

    def quellen(self):
        return sorted(p for p in PLATTFORMEN_ORDNER.glob("*.py"))

    @staticmethod
    def name(knoten):
        return knoten.attr if isinstance(knoten, ast.Attribute) else knoten.id if isinstance(knoten, ast.Name) else ""

    def test_s502_befund_1_ausgeliefert_aus_und_kein_standard(self):
        for schluessel in self.SCHALTER:
            self.assertNotIn(schluessel, kern.KONFIG_STANDARD, schluessel)
        self.assertFalse(kern.konfiguration_pfad().exists() and any(k in json.loads(kern.konfiguration_pfad().read_text(encoding="utf-8")) for k in self.SCHALTER))
        self.assertFalse(aussen.ablauf_an())

    def test_s502_befund_1_kein_aufruf_setzt_einen_schalter(self):
        """Jeder Aufruf von `konfiguration_setzen` in plattformen/ nennt seine Schlüssel wörtlich (kein `**`), und keiner ist ein Schalter; laufzeit/
        konfiguration.json schreibt mit `json_schreiben` außer `kern.konfiguration_setzen` niemand. So erreicht kein Werkzeug, kein Befehl, kein
        Dauerauftrag, keine Vollmacht und kein Takt die Datei mit einem frei wählbaren Schlüssel."""
        aufrufe, schreiber = [], []
        for pfad in self.quellen():
            baum = ast.parse(pfad.read_text(encoding="utf-8"))
            for funktion in [k for k in ast.walk(baum) if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef))]:
                for knoten in ast.walk(funktion):
                    if not isinstance(knoten, ast.Call):
                        continue
                    if self.name(knoten.func) == "konfiguration_setzen":
                        aufrufe.append((pfad.name, funktion.name, [w.arg for w in knoten.keywords], bool(knoten.args)))
                    if self.name(knoten.func) == "json_schreiben" and any(self.name(n.func) == "konfiguration_pfad" for a in knoten.args
                                                                          for n in ast.walk(a) if isinstance(n, ast.Call)):
                        schreiber.append((pfad.name, funktion.name))
        for datei, funktion, woerter, positional in aufrufe:
            with self.subTest(datei=datei, funktion=funktion):
                self.assertFalse(positional, "nur Schlüsselwörter")
                self.assertNotIn(None, woerter, "kein **: der Schlüssel stünde nicht im Code")
                self.assertFalse(set(woerter) & set(self.SCHALTER), woerter)
        self.assertEqual(sorted(set(schreiber)), [("kern.py", "konfiguration_setzen")])

    def test_s502_befund_1_kein_werkzeug_und_kein_befehl_nimmt_einen_schalter(self):
        """Kein MCP-Werkzeug hat einen Parameter, dessen Name oder Schema einen Schalter nennt (die Beschreibung von `aussenschritt_zurueckziehen` nennt
        `aussen_rueckzug` nur als Hinweis), und die CLI nennt keinen."""
        gezaehlt = 0
        for name in profile.PLATTFORMEN:
            for f in importlib.import_module(name).WERKZEUGE:
                schema = {k: v for k, v in f.werkzeug.items() if k != "description"}
                self.assertIn("inputSchema", schema, f"{name}.{f.werkzeug['name']}")
                gezaehlt += 1
                for schluessel in self.SCHALTER:
                    self.assertNotIn(schluessel, json.dumps(schema, ensure_ascii=False), f"{name}.{f.werkzeug['name']}")
        self.assertGreater(gezaehlt, 0)
        cli_text = (PLATTFORMEN_ORDNER / "cli.py").read_text(encoding="utf-8")
        for schluessel in (*self.SCHALTER, "ABLAUF_SCHLUESSEL", "RUECKZUG_SCHLUESSEL"):
            self.assertNotIn(schluessel, cli_text, "kein Befehl setzt oder liest den Schalter")

    def test_s502_befund_1_guard_sperrt_agenten_die_konfiguration(self):
        """Der Guard verweigert einem Agenten Write, Edit und eine Bash-Umleitung auf laufzeit/konfiguration.json."""
        for ordner in ("geruest", "werkstatt/w", "laufzeit/pruefung/anker"):
            (self.home / ordner).mkdir(parents=True, exist_ok=True)
        ziel = str(self.home / "laufzeit" / "konfiguration.json")
        inhalt = json.dumps({schluessel: True for schluessel in self.SCHALTER})
        versuche = {"Write": {"file_path": ziel, "content": inhalt}, "Edit": {"file_path": ziel, "old_string": "{", "new_string": inhalt[:-1] + ","},
                    "Bash": {"command": f"echo '{inhalt}' > laufzeit/konfiguration.json"}}
        for agent in ("a1-po", "stabs-agent", "a1-autor-1"):
            for werkzeug, eingabe in versuche.items():
                with self.subTest(agent=agent, werkzeug=werkzeug), self.als(agent):
                    code, _, fehler = guard.ausfuehren(json.dumps({"tool_name": werkzeug, "tool_input": eingabe, "cwd": str(self.home)}))
                    self.assertEqual(code, 2, fehler)
                    self.assertTrue(fehler.startswith("REFUSED"), fehler)
                    gruende = ("laufzeit", f"werkzeug_nicht_im_profil_{werkzeug}")  # ein Agent ohne das Werkzeug scheitert schon am Profil
                    self.assertTrue(any(g in fehler for g in gruende), f"gesperrt wegen des Ziels oder des Profils: {fehler}")
        self.assertFalse(aussen.ablauf_an())

    def test_s502_befund_1_takt_und_werkzeuge_lassen_den_schalter_aus(self):
        """Ein abgelaufener Schritt, der Rückzugsversuch und ein Durchgang des Takts als Agenten: Beide Schalter bleiben aus, nichts entsteht."""
        story = self.story_bereit()
        with self.als("stabs-agent"):
            schritt = self.ok(aussen.aussenschritt_anlegen("werkzeug", story, "Podcast", "Datei", bediener="gruender", wirkung="keine", ablauf="eskalieren",
                                                           rueckzug="anleger", ergebnis_typ="datei", faellig=(kern.jetzt() + timedelta(days=1)).isoformat()))["id"]
            self.nein(aussen.aussenschritt_zurueckziehen(schritt, "nicht mehr nötig"), "rueckzug_aus")
        vorher = kern.konfiguration_pfad().read_bytes() if kern.konfiguration_pfad().exists() else None
        spaeter = kern.jetzt() + timedelta(days=3)
        with mock.patch.object(kern, "jetzt", return_value=spaeter), mock.patch.object(takt, "faellige_arbeit", return_value=([], [])):
            self.ok(takt.einmal(max_parallel=1, abgekoppelt=False))
            self.assertEqual(takt._aussen_ablauf(kern.modell(), spaeter), [])
        self.assertEqual(kern.konfiguration_pfad().read_bytes() if kern.konfiguration_pfad().exists() else None, vorher, "der Takt schreibt die Datei nicht")
        self.assertFalse(aussen.ablauf_an())
        self.assertIsNot(kern.konfiguration().get(aussen.RUECKZUG_SCHLUESSEL), True)
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (f"aussen_erinnert:{schritt}:ablauf",)).fetchone())
        self.assertEqual(self.zeile(schritt)["status"], "anfrage")


# --- S-503 --------------------------------------------------------------------------

class PruefskriptMesslauf(GraphTest):
    COMMIT = "c" * 40

    def lauf(self, story, zustand="gruen", commit=COMMIT, pruefung="unittest", runde=1, auswahl="", produkt="web"):
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "ML")
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, auswahl) "
                       "VALUES (?, ?, ?, ?, 'A1', ?, ?, ?, 'a1-autor-1', ?, ?)", (kennung, produkt, story, runde, commit, pruefung, zustand, kern.jetzt_iso(), auswahl))
        return kennung

    def berichtet(self, story, commit=COMMIT, produkt="web"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) SELECT id, runde, ?, ?, 'BE-1', ? FROM eintraege WHERE id = ?",
                       (produkt, commit, kern.jetzt_iso(), story))

    def runde(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()["runde"]

    def stand(self, story):
        k = self.graph(story)["knoten"][f"messlauf:{story}:s1"]
        return k["status"], k["erfuellt"]

    def test_messlauf_ist_ein_knoten_vor_seinem_kriterium(self):
        story = self.story_bereit(pruefung="unittest")
        g = self.graph(story)
        knoten = g["knoten"][f"messlauf:{story}:s1"]
        self.assertEqual((knoten["art"], knoten["pruefung"], knoten["status"], knoten["erfuellt"]), ("messlauf", "unittest", "offen", False))
        self.assertIn((f"messlauf:{story}:s1", f"kriterium:{story}:s1"), g["kanten"])
        self.assertTrue(ablaufgraph.pruefen(g))
        self.setzen(f"messlauf:{story}:s1", f"story:{self.story_bereit(self.ok(backlog.lesen(story))['parent'])}")

    def test_erfuellt_nur_gruen_am_berichteten_commit(self):
        story = self.story_bereit(pruefung="unittest")
        runde = self.runde(story)
        self.lauf(story, runde=runde)
        self.assertEqual(self.stand(story), ("offen", False), "ohne Bericht zählt kein Lauf")
        self.berichtet(story)
        kennung = self.lauf(story, runde=runde)
        self.assertEqual(self.stand(story), ("gruen", True))
        self.assertEqual(self.graph(story)["knoten"][f"messlauf:{story}:s1"]["laeufe"], [kennung])
        for zustand in ("rot", "fehler", "laeuft", "angefordert"):
            self.lauf(story, zustand, runde=runde)
            self.assertEqual(self.stand(story), (zustand, False), "der jüngste Lauf gilt")

    def test_anderer_commit_auswahl_pruefung_runde_und_produkt_zaehlen_nicht(self):
        story = self.story_bereit(pruefung="unittest")
        runde = self.runde(story)
        self.berichtet(story)
        for mehr in ({"commit": "d" * 40}, {"auswahl": '["tests/test_x.py"]'}, {"pruefung": "ruff"}, {"runde": runde + 1}, {"produkt": "anders"}):
            self.lauf(story, **{"runde": runde, **mehr})
            self.assertEqual(self.stand(story), ("offen", False), mehr)

    def test_unbekannte_pruefung_ist_nie_erfuellt(self):
        story = self.story_bereit(pruefung="unittest")
        self.berichtet(story)
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET pruefung = 'gibtesnicht' WHERE eintrag = ?", (story,))
        self.lauf(story, pruefung="gibtesnicht", runde=self.runde(story))
        self.assertEqual(self.stand(story), ("pruefung_unbekannt", False))

    def test_kriterium_ohne_pruefung_hat_keinen_knoten(self):
        story = self.story_bereit()
        g = self.graph(story)
        self.assertNotIn(f"messlauf:{story}:s1", g["knoten"])
        self.assertIn(f"kriterium:{story}:s1", g["knoten"])
        for kennung in (f"messlauf:{story}:s1", f"messlauf:{story}:s9", "messlauf:S-99:s1", "messlauf:unsinn"):
            self.verweigert("knoten_unbekannt", self.setzen, kennung, f"story:{story}")


class PruefskriptKriterium(messregeln.PruefskriptTest):
    """S-503: Den Lauf legt der Takt an (`zaehlung.messlaeufe_zaehlen`, S-528, S-530), kein Test trägt ihn ein."""

    def stand(self):
        with kern.lesen() as db:
            g = ablaufgraph.graph(db, planung.planung_von(db, self.story)["id"])
        self.assertIn((f"messlauf:{self.story}:s1", f"kriterium:{self.story}:s1"), g["kanten"])
        k = g["knoten"][f"messlauf:{self.story}:s1"]
        return k["status"], k["erfuellt"], k["laeufe"]

    def test_pruefskript_messlauf_ist_ein_knoten_und_folgt_dem_lauf(self):
        self.assertEqual(self.stand(), ("offen", False, []))
        self.schritt()
        self.assertEqual(self.stand(), ("angefordert", False, ["ML-1"]))
        self.beenden("ML-1")
        self.assertEqual(self.stand(), ("gruen", True, ["ML-1"]))

    def test_pruefskript_negativ_vorschrift_nicht_erfuellt(self):
        self.schritt()
        self.beenden("ML-1", "rot", "exit 1", messregeln.zahlen(fehlschlaege=2))
        self.assertEqual(self.stand(), ("rot", False, ["ML-1"]))

    def test_pruefskript_negativ_ohne_zahlen_uebernommen_anderer_commit_und_ohne_zweck(self):
        self.schritt()
        self.beenden("ML-1", befund={})
        self.assertFalse(self.stand()[1])
        self.beenden("ML-1", "fehler", "lauf_abgebrochen", {})
        self.assertEqual(self.stand()[:2], ("fehler", False))
        self.beenden("ML-1")
        self.setzen("ML-1", ursprung="ML-0")
        self.assertEqual(self.stand(), ("offen", False, []))
        self.setzen("ML-1", ursprung="")
        with kern.transaktion() as db:
            db.execute("UPDATE messlauf_zwecke SET version = 9")
        self.assertEqual(self.stand(), ("offen", False, []))
        with kern.transaktion() as db:
            db.execute("UPDATE messlauf_zwecke SET version = 1")
        self.assertTrue(self.stand()[1])
        self.berichten_am("d" * 40)
        self.assertEqual(self.stand(), ("offen", False, []))

    def test_pruefskript_negativ_unlesbare_vorschrift_ist_nie_erfuellt(self):
        self.schritt()
        self.beenden("ML-1")
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messung = ? WHERE eintrag = ?", ('{"regel": "messlauf_gezaehlt"}', self.story))
        self.assertEqual(self.stand()[:2], ("vorschrift_ungueltig", False))


# --- S-497 --------------------------------------------------------------------------

class ReviewTor(GraphTest):
    """T-72. `abnehmen` hier ohne die Füllung von `FirmaTest`: Das Tor ist an."""

    def setUp(self):
        super().setUp()
        self.feature = self.feature_bereit()
        self.story = self.story_abgenommen(self.feature)
        self.abgenommen_um(kern.jetzt() - timedelta(minutes=1))  # die gleiche Sekunde gälte als veraltet

    def abgenommen_um(self, zeit):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET geaendert = ? WHERE id = ?", (zeit.isoformat(timespec="seconds"), self.story))

    def abnehmen(self, feature=None):
        feature = feature or self.feature
        messungen = self.feature_messungen(feature)
        with self.als("einheit-a-po"):
            return backlog.abnehmen.__wrapped__(feature, messungen=messungen)

    def review(self, bezug=None, art="review", typ="urteil", zweck="Review des Features", **abschluss):
        with self.als("einheit-a-po"):
            schritt = self.ok(aussen.aussenschritt_anlegen(art, bezug or self.feature, zweck, "Urteil mit Befund", wirkung="keine", ergebnis_typ=typ))["id"]
        if abschluss:
            with self.als(ARCHITEKT):
                self.ok(aussen.aussenschritt_abschliessen(schritt, notiz="geprüft", **abschluss))
        return schritt

    def knoten(self):
        return self.graph(self.story)["knoten"][f"review:{self.feature}"]

    def test_t72_ohne_review_verweigert_auch_ueber_den_server(self):
        self.assertEqual(self.planung_von(self.feature)["feature_review"], "pflicht")
        antwort = self.nein(self.abnehmen(), "review_fehlt")
        self.assertIn("aussenschritt_anlegen", antwort["daten"]["ersatz"])
        self.assertEqual(self.letzter("backlog.abnehmen")["daten"]["grund"], "review_fehlt")
        werkzeug = next(w for w in backlog.WERKZEUGE if w.__name__ == "abnehmen")
        with self.als("einheit-a-po"):
            self.nein(werkzeug(self.feature, messungen=self.feature_messungen(self.feature)), "review_fehlt")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM eintraege WHERE id = ?", (self.feature,)).fetchone()["status"], "bereit")

    def test_review_ist_ein_knoten_zwischen_story_und_feature(self):
        g = self.graph(self.story)
        knoten = f"review:{self.feature}"
        self.assertEqual((g["knoten"][knoten]["art"], g["knoten"][knoten]["status"], g["knoten"][knoten]["erfuellt"]), ("review", "fehlt", False))
        self.assertLessEqual({(f"story:{self.story}", knoten), (knoten, f"feature:{self.feature}")}, set(g["kanten"]))
        schritt = self.review()
        g = self.graph(self.story)
        self.assertIn((f"aussenschritt:{schritt}", knoten), g["kanten"])
        self.assertTrue(ablaufgraph.pruefen(g))
        self.verweigert("knoten_unbekannt", self.setzen, f"review:{self.story}", f"story:{self.story}")
        self.verweigert("knoten_unbekannt", self.setzen, "review:F-99", f"story:{self.story}")

    def test_mit_review_des_architekten_wird_abgenommen(self):
        schritt = self.review()
        self.nein(self.abnehmen(), "aussenschritt_offen")
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_abschliessen(schritt, notiz="geprüft", status="erfuellt"))
        kette = self.letzter("aussen.abschliessen")["daten"]
        self.assertEqual((kette["id"], kette["ergebnis_typ"], kette["ergebnis_status"]), (schritt, "urteil", "erfuellt"))
        self.assertEqual((self.knoten()["erfuellt"], self.knoten()["beleg"]), (True, schritt))
        self.ok(self.abnehmen())
        self.assertEqual(self.letzter("backlog.abnehmen")["daten"]["review"], schritt)

    def test_review_mit_anderem_urteil_verweigert_bis_zum_naechsten(self):
        for status in ("nicht_erfuellt", "offen"):
            schritt = self.review(zweck=f"Review {status}", status=status)
            self.assertEqual(self.letzter("aussen.abschliessen")["daten"]["ergebnis_status"], status)
            self.assertEqual(self.nein(self.abnehmen(), "review_nicht_erfuellt")["daten"]["beleg"], schritt)
        self.review(zweck="Review nach der Nacharbeit", status="erfuellt")
        self.ok(self.abnehmen())

    def test_was_kein_review_des_architekten_ist_zaehlt_nicht(self):
        self.review(typ="befund", zweck="ohne Urteil", status="")
        self.review(art="probe", zweck="andere Art", status="erfuellt")
        gruender = self.review(zweck="von Gruender bedient")
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", gruender, notiz="gesehen", status="erfuellt"))
        abgelehnt = self.review(zweck="abgelehnt")
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_ablehnen(abgelehnt, "passt nicht"))
        self.review(bezug=self.ziel(), zweck="am Ziel", status="erfuellt")
        self.assertEqual(self.knoten()["status"], "fehlt")
        self.nein(self.abnehmen(), "review_fehlt")

    def ziel(self):
        with kern.lesen() as db:
            return db.execute("SELECT parent FROM eintraege WHERE id = ?", (self.feature,)).fetchone()["parent"]

    def test_review_vor_der_letzten_story_ist_veraltet(self):
        schritt = self.review(status="erfuellt")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET geaendert = ? WHERE id = ?", ((kern.jetzt() + timedelta(minutes=5)).isoformat(), self.story))
        self.assertEqual(self.nein(self.abnehmen(), "review_veraltet")["daten"]["beleg"], schritt)
        self.assertEqual(self.knoten()["status"], "veraltet")

    def test_review_in_der_gleichen_sekunde_ist_veraltet(self):
        schritt = self.review(status="erfuellt")
        zeit = kern.zeit_lesen(self.zeile(schritt)["entschieden"])
        self.abgenommen_um(zeit)
        self.nein(self.abnehmen(), "review_veraltet")
        self.abgenommen_um(zeit - timedelta(seconds=1))
        self.ok(self.abnehmen())

    def kriterium(self, messbar="Muss: Review des Architekten: erfuellt genau dann, wenn …", misst="Architekt"):
        with kern.transaktion() as db:
            vorlage = dict(db.execute("SELECT * FROM kriterien WHERE eintrag = ? ORDER BY rowid LIMIT 1", (self.feature,)).fetchone())
            vorlage.update(schluessel="r18", version=1, messbar=messbar, pruefart="urteil", misst=misst, ort="aussenschritt")
            db.execute(f"INSERT INTO kriterien ({','.join(vorlage)}) VALUES ({','.join('?' * len(vorlage))})", tuple(vorlage.values()))

    def ergebnis(self, status="erfuellt", von=ARCHITEKT):
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, self.feature, "r18", status, "messung", "Notiz", von)
            return backlog.review_stand(db, self.feature)[0]

    def test_kriterium_im_festen_wortlaut_ist_beleg(self):
        self.kriterium()
        with kern.lesen() as db:
            self.assertEqual(backlog.review_stand(db, self.feature), ("fehlt", ""))
        self.assertEqual(self.ergebnis(von="einheit-a-po"), "fehlt", "nur der Architekt")
        self.assertEqual(self.ergebnis("nicht_erfuellt"), "nicht_erfuellt")
        self.assertEqual(self.ergebnis(), "erfuellt")
        self.assertIn((f"kriterium:{self.feature}:r18", f"review:{self.feature}"), self.graph(self.story)["kanten"])

    def test_kriterium_mit_anderem_wortlaut_oder_messer_ist_kein_beleg(self):
        for messbar, misst in (("Architekt findet es gut", "Architekt"), ("Das Review des Architekten liegt vor", "Architekt"), ("Review des Architekten: …", "Gruender")):
            with kern.transaktion() as db:
                db.execute("DELETE FROM kriterien WHERE schluessel = 'r18'")
                db.execute("DELETE FROM kriterium_ergebnisse WHERE schluessel = 'r18'")
            self.kriterium(messbar, misst)
            self.assertEqual(self.ergebnis(), "fehlt", (messbar, misst))

    def schalter(self, wert):
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET feature_review = ?", (wert,))

    def test_bestand_laeuft_ohne_das_tor_unbekannter_wert_gilt_als_pflicht(self):
        for wert in ("", "aus", "Alt", "hinweis"):
            self.schalter(wert)
            self.nein(self.abnehmen(), "review_fehlt")
        self.schalter("alt")
        self.ok(self.abnehmen())
        self.assertEqual(self.letzter("backlog.abnehmen")["daten"]["feature_review"], "alt")

    def test_migration_stellt_nur_den_bestand_um_und_ist_idempotent(self):
        with kern.transaktion() as db:
            db.execute("ALTER TABLE planungen DROP COLUMN feature_review")
            for _ in range(2):
                kern._schritt_feature_review(db, set())
            self.assertEqual({z["feature_review"] for z in db.execute("SELECT feature_review FROM planungen")}, {"alt"})
            db.execute("UPDATE planungen SET feature_review = 'pflicht'")
            kern._schritt_feature_review(db, set())
            self.assertEqual({z["feature_review"] for z in db.execute("SELECT feature_review FROM planungen")}, {"pflicht"})


# --- S-498 --------------------------------------------------------------------------

class Messzeitpunkt(GraphTest):
    """Der Messzeitpunkt ist ein Feld am Kriterium: gesetzt, geprüft, im Graphen, im Plan-Hash und im Antrag. Nur im Text wird er verweigert."""

    def setzen_als_po(self, story, schluessel="s9", messbar="Messung liegt vor", **mehr):
        with self.als("a1-po"):
            return backlog.kriterium_setzen(story, schluessel, messbar, "urteil", **mehr)

    def feld(self, story, schluessel="s9"):
        with kern.lesen() as db:
            return next(k for k in backlog._kriterien_aktuell(db, story) if k["schluessel"] == schluessel)["messzeitpunkt"]

    def schalter(self, wert):
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET messzeitpunkt = ?", (wert,))

    def antrag(self, story, messbar, **mehr):
        with self.als("a1-po"):
            return backlog.kriterium_aendern_beantragen(story, "s9", messbar, "urteil", "Zeitpunkt der Messung", **mehr)

    def story_gesperrt(self, **mehr):
        story = self.story_bereit(freigeben=False)
        self.ok(self.setzen_als_po(story, **mehr))
        plan = self.planung_von(story)["id"]
        self.teams_fertig(plan)
        self.planung_freigeben(plan)
        return story

    def test_jede_form_steht_im_feld_am_knoten_und_in_der_kette(self):
        story = self.story_entwurf()
        for wert in ("etappe:1", "etappe:12", "ziel_ende", "termin:2027-01-15"):
            self.assertEqual(self.ok(self.setzen_als_po(story, messzeitpunkt=f" {wert} "))["messzeitpunkt"], wert)
            self.assertEqual(self.feld(story), wert)
            self.assertEqual(self.letzter("backlog.kriterium_setzen")["daten"]["messzeitpunkt"], wert)
            self.assertEqual(self.graph(story)["knoten"][f"kriterium:{story}:s9"]["messzeitpunkt"], wert)

    def test_andere_formen_werden_verweigert(self):
        story = self.story_entwurf()
        for wert in ("bald", "etappe:0", "etappe:01", "etappe", "etappe:1 ziel_ende", "Ziel_Ende", "termin:2027-02-30", "termin:15.01.2027", "termin:2027-1-5", 7, None):
            self.nein(self.setzen_als_po(story, messzeitpunkt=wert), "messzeitpunkt_ungueltig")
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM kriterien WHERE schluessel = 's9'").fetchone(), "eine Weigerung schreibt nichts")

    def test_nur_im_text_wird_verweigert(self):
        story = self.story_entwurf()
        for text in ("Messung zu etappe:2", "etappe:2", "Gemessen wird (ziel_ende)", "Messung am termin:2027-01-15."):
            self.nein(self.setzen_als_po(story, messbar=text), "messzeitpunkt_nur_im_text")
        self.ok(self.setzen_als_po(story, messbar="Messung zu etappe:2", messzeitpunkt="etappe:2"))
        for text in ("etappe:0 gibt es nicht", "ziel_ende_datei geschrieben", "der Messzeitpunkt steht im Feld", "x:etappe:2 ist kein Zeitpunkt"):
            self.ok(self.setzen_als_po(story, messbar=text))
            self.assertEqual(self.feld(story), "", "eine neue Fassung nennt ihn neu")

    def test_text_und_feld_duerfen_sich_nicht_widersprechen(self):
        story = self.story_entwurf()
        for text, wert in (("Messung zu etappe:2", "etappe:1"), ("Messung zu etappe:2", "etappe:21"), ("Messung zu ziel_ende", "termin:2027-01-15")):
            self.nein(self.setzen_als_po(story, messbar=text, messzeitpunkt=wert), "messzeitpunkt_widerspricht_text")
        self.ok(self.setzen_als_po(story, messbar="Frist termin:2027-01-15", messzeitpunkt="etappe:1"))  # ein Termin im Text darf eine Frist sein

    def test_auch_beim_anlegen_der_story_zaehlt_der_text(self):
        feature = self.feature_bereit()
        self.story_entwurf(feature)
        with self.als("a1-po"):
            self.nein(backlog.eintrag_anlegen("story", "Story", "Nutzer", "Nutzen", "Lücke", "hoch", parent=feature, k1="Messung zu etappe:2", k1_pruefart="urteil"),
                      "messzeitpunkt_nur_im_text")

    def test_ziel_des_menschen_traegt_das_feld(self):
        def anlegen(**mehr):
            return backlog.ziel_anlegen_mensch("gruender", "Ziel", "Nutzer", "Nutzen", "Lücke", "hoch", [{"schluessel": "k1", "messbar": "Muss: gemessen", "pruefart": "urteil", **mehr}])
        with self.als(None):
            ziel = self.ok(anlegen(messzeitpunkt="etappe:2"))["id"]
            self.nein(anlegen(messbar="Muss: gemessen zu etappe:2"), "messzeitpunkt_nur_im_text")
        self.assertEqual(self.feld(ziel, "k1"), "etappe:2")

    def test_geaenderter_zeitpunkt_ist_eine_abweichung_und_ein_anderer_teil_der_zielrunde(self):
        with self.als("stabs-agent"):
            ziel = self.ok(backlog.eintrag_anlegen("ziel", "Ziel", "Nutzer", "Nutzen", "Lücke", "hoch"))["id"]

        def stand(**mehr):
            with self.als("stabs-agent"):
                self.ok(backlog.kriterium_setzen(ziel, "k1", "Muss: gemessen", "urteil", **mehr))
            with kern.lesen() as db:
                return zielpruefung.ziel_stand(db, ziel)
        ohne, eins, zwei, wieder = stand(), stand(messzeitpunkt="etappe:1"), stand(messzeitpunkt="etappe:2"), stand(messzeitpunkt="etappe:1")
        self.assertNotIn("messzeitpunkt", ohne["kriterien"][0])
        self.assertEqual(zielrunden.abweichung(ohne, eins), [{"stelle": "k1.messzeitpunkt", "vorher": None, "nachher": "etappe:1"}])
        self.assertEqual(zielrunden.abweichung(eins, zwei), [{"stelle": "k1.messzeitpunkt", "vorher": "etappe:1", "nachher": "etappe:2"}])
        self.assertEqual(zielrunden.abweichung(eins, wieder), [], "eine neue Fassung ohne Änderung ist keine Abweichung")
        self.assertEqual(zielrunden.teile(eins), zielrunden.teile(wieder))
        self.assertEqual(len({zielrunden.teile(s)["k1"] for s in (ohne, eins, zwei)}), 3)
        alt = {f: ohne["kriterien"][0][f] for f in zielpruefung.KRITERIUM_FELDER if f != "version"}
        self.assertEqual(zielrunden.teile(ohne)["k1"], zielpruefung.sha256(alt), "ohne Feld bleibt der Hash der von vorher")

    def test_zurueckgegebener_teil_folgt_dem_zeitpunkt(self):
        with self.als("stabs-agent"):
            ziel = self.ok(backlog.eintrag_anlegen("ziel", "Ziel", "Nutzer", "Nutzen", "Lücke", "hoch"))["id"]

        def setzen(wert):
            with self.als("stabs-agent"):
                self.ok(backlog.kriterium_setzen(ziel, "k1", "Muss: gemessen", "urteil", messzeitpunkt=wert))
            with kern.lesen() as db:
                return zielrunden.teile(zielpruefung.ziel_stand(db, ziel))

        def runde(nummer, teile, antwort):
            texte = [zielrunden._json({"teile": teile}), zielrunden._json(antwort)]
            summen = [zielpruefung.sha256({"teile": teile}), zielpruefung.sha256(antwort)]
            with kern.transaktion() as db:
                db.execute("INSERT INTO ziel_runden (ziel, nummer, runde, prueflauf, vorlage, vorlage_sha256, antwort, antwort_sha256, vorgelegt) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?, '')", (ziel, nummer, nummer, f"ZP-9{nummer}", texte[0], summen[0], texte[1], summen[1]))

        def zurueck():
            with kern.lesen() as db:
                return zielrunden.teile_zurueck(db, ziel)
        runde(1, setzen("etappe:1"), {"urteil": "zurueck", "teile_zurueck": ["k1"]})
        self.assertEqual(zurueck(), ["k1"])
        zwei = setzen("etappe:2")
        self.assertEqual(zurueck(), [], "der berichtigte Zeitpunkt ist ein anderer Teil")
        runde(2, zwei, {"urteil": "passend"})
        setzen("etappe:1")
        self.assertEqual(zurueck(), ["k1"], "passend war nur der andere Zeitpunkt")

    def test_laufende_planung_bleibt_unberuehrt(self):
        story = self.story_entwurf()
        self.schalter("alt")
        self.ok(self.setzen_als_po(story, messbar="Messung zu etappe:2"))
        self.ok(self.setzen_als_po(story, messbar="Messung zu etappe:2", messzeitpunkt="etappe:1"))
        self.nein(self.setzen_als_po(story, messzeitpunkt="bald"), "messzeitpunkt_ungueltig")
        for wert in ("", "aus", "Alt"):
            self.schalter(wert)
            self.nein(self.setzen_als_po(story, messbar="Messung zu etappe:2"), "messzeitpunkt_nur_im_text")

    def test_im_plan_hash_nur_wenn_gesetzt(self):
        story = self.story_bereit(freigeben=False)
        self.ok(self.setzen_als_po(story))
        plan = self.planung_von(story)["id"]

        def zeile_und_hash():
            with kern.lesen() as db:
                inhalt = planung.planinhalt(db, plan)
                return next(k for k in inhalt["kriterien"] if k["eintrag"] == story and k["schluessel"] == "s9"), planung.plan_hash(db, plan)
        ohne, hash_ohne = zeile_und_hash()
        self.assertNotIn("messzeitpunkt", ohne)
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messzeitpunkt = 'etappe:1' WHERE eintrag = ? AND schluessel = 's9'", (story,))
        mit, hash_mit = zeile_und_hash()
        self.assertEqual(mit, {**ohne, "messzeitpunkt": "etappe:1"})
        self.assertNotEqual(hash_ohne, hash_mit)

    def test_antrag_behaelt_den_zeitpunkt_und_laesst_ihn_nie_still_fallen(self):
        story = self.story_gesperrt(messzeitpunkt="etappe:1")
        gleich = self.ok(self.antrag(story, "Messung liegt vor, auch unter Last", messzeitpunkt="etappe:1"))
        self.assertEqual((gleich["art"], gleich["gruende"]), ("schaerfen", []))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT messzeitpunkt FROM kriterium_antraege WHERE id = ?", (gleich["id"],)).fetchone()[0], "etappe:1")
        self.ok(self.zurueckziehen(gleich["id"]))
        for wert in ("", "ziel_ende"):
            neu = self.ok(self.antrag(story, "Messung liegt vor, auch unter Last", messzeitpunkt=wert))
            self.assertEqual((neu["art"], neu["gruende"]), ("ersetzen", ["messzeitpunkt_geaendert"]))
            self.ok(self.zurueckziehen(neu["id"]))
        self.nein(self.antrag(story, "Messung liegt vor, auch unter Last", messzeitpunkt="bald"), "messzeitpunkt_ungueltig")
        self.nein(self.antrag(story, "Messung liegt vor, auch zu etappe:1"), "messzeitpunkt_nur_im_text")

    def zurueckziehen(self, antrag):
        with self.als("a1-po"):
            return backlog.kriterium_ablehnen(antrag, "zurückgezogen")

    def test_angenommener_antrag_traegt_das_feld_in_die_neue_fassung(self):
        story = self.story_gesperrt()
        neu = self.ok(self.antrag(story, "Messung liegt vor, auch unter Last", messzeitpunkt="etappe:1"))
        self.assertEqual((neu["art"], neu["gruende"]), ("schaerfen", []), "neu dazu ist schärfen")
        with kern.transaktion() as db:
            antrag = db.execute("SELECT * FROM kriterium_antraege WHERE id = ?", (neu["id"],)).fetchone()
            backlog._antrag_anwenden(db, antrag, kern.modell())
        self.assertEqual(self.feld(story), "etappe:1")

    def test_migration_stellt_nur_den_bestand_um_und_ist_idempotent(self):
        story = self.story_entwurf()
        with kern.transaktion() as db:
            db.execute("ALTER TABLE planungen DROP COLUMN messzeitpunkt")
            for tabelle in ("kriterien", "kriterium_antraege"):
                db.execute(f"ALTER TABLE {tabelle} DROP COLUMN messzeitpunkt")
            for _ in range(2):
                kern._schritt_messzeitpunkt(db, set())
            self.assertEqual({z[0] for z in db.execute("SELECT messzeitpunkt FROM planungen")}, {"alt"})
            self.assertEqual({z[0] for z in db.execute("SELECT messzeitpunkt FROM kriterien")}, {""})
            db.execute("UPDATE planungen SET messzeitpunkt = 'pflicht'")
            kern._schritt_messzeitpunkt(db, set())
            self.assertEqual({z[0] for z in db.execute("SELECT messzeitpunkt FROM planungen")}, {"pflicht"})
        self.ok(self.setzen_als_po(story, messzeitpunkt="etappe:1"))


# --- S-501 --------------------------------------------------------------------------

class Probeaufruf(GraphTest):
    """RN-9: Eine Probe darf nichts schreiben. Verweigert wird vor der ersten Zeile des Verbs; lesende Verben antworten wie sonst."""

    TABELLEN = ("eintraege", "kriterien", "nachrichten", "aussenschritte", "freigaben", "termine", "zaehler", "ablauf_kanten")

    def stand(self):
        with kern.lesen() as db:
            return {t: [tuple(z) for z in db.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in self.TABELLEN}

    def test_jedes_schreibende_werkzeug_wird_verweigert(self):
        self.story_bereit()
        vorher, gesehen = self.stand(), 0
        with self.als("a1-po"), kern.probe():
            for werkzeug in {w.werkzeug["name"]: w for modul in (backlog, bus, freigabe) for w in modul.WERKZEUGE}.values():
                if not werkzeug.werkzeug["liest"]:
                    gesehen += 1
                    antwort = self.nein(werkzeug(), "probe_schreibt")  # auch ohne Argumente: die Weigerung steht vor der ersten Zeile
                    self.assertEqual(antwort["daten"]["verb"], werkzeug.werkzeug["name"])
        self.assertGreater(gesehen, 20)
        self.assertEqual(self.stand(), vorher)

    def test_gueltiger_aufruf_eines_schreibenden_verbs_schreibt_nichts(self):
        story = self.story_entwurf()

        def aufruf():
            with self.als("a1-po"):
                return backlog.kriterium_setzen(story, "s1", "Test grün", "urteil")
        vorher = self.stand()
        with kern.probe():
            self.nein(aufruf(), "probe_schreibt")
        self.assertEqual(self.stand(), vorher)
        zeile = self.letzter("backlog.kriterium_setzen")
        self.assertEqual((zeile["ergebnis"], zeile["daten"]["grund"]), ("REFUSED", "probe_schreibt"), "die Weigerung steht in der Kette")
        self.ok(aufruf())  # dieselben Angaben ohne Probe

    def test_lesendes_verb_antwortet(self):
        story = self.story_bereit()
        with self.als("a1-po"), kern.probe():
            self.assertEqual(self.ok(backlog.lesen(story))["id"], story)

    def test_kein_weg_an_der_transaktion_vorbei(self):
        with self.als("a1-po"):
            kern.nachweis("test.anfang", {})  # der erste Eintrag einer frischen Firma schreibt die Grenze der Fassung 2, kein Vorgang der Probe
        with kern.probe():
            with self.assertRaises(kern.Verweigert) as fehler:
                with kern.transaktion():
                    self.fail("in einer Probe beginnt keine Transaktion")
            self.assertEqual(fehler.exception.grund, "probe_schreibt")
            with kern.lesen() as db, self.assertRaises(sqlite3.OperationalError):
                db.execute("INSERT INTO ablauf_kanten (von, nach, gesetzt_von, ts) VALUES ('a', 'b', 'test', '')")
            with self.assertRaises(kern.Verweigert):
                kern.nachweis("test.probe", {})
        with kern.transaktion() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM ablauf_kanten").fetchone())

    def test_variable_der_umgebung_gilt_mit_jedem_wert(self):
        story = self.story_entwurf()
        for wert in ("1", "0", "nein"):
            with self.als("a1-po"), mock.patch.dict(os.environ, {kern.PROBE_VARIABLE: wert}):
                self.nein(backlog.kriterium_setzen(story, "s1", "Test grün", "urteil"), "probe_schreibt")
        with self.als("a1-po"), mock.patch.dict(os.environ, {kern.PROBE_VARIABLE: ""}):
            self.ok(backlog.kriterium_setzen(story, "s1", "Test grün", "urteil"))

    def cli(self, *argumente):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(list(argumente))
        return code, ausgabe.getvalue()

    def test_alte_datenbank_wird_in_einer_probe_nicht_umgestellt(self):
        story = self.story_bereit()
        schritt = next(name for name, _ in kern.MIGRATIONEN if name.endswith("_restpfad"))
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET restpfad = 'pflicht'")
            db.execute("DELETE FROM migrationen WHERE name = ?", (schritt,))
            db.execute("ALTER TABLE planungen DROP COLUMN restpfad")

        def roh():
            db = sqlite3.connect(kern.db_pfad())
            try:
                return (db.execute("SELECT 1 FROM migrationen WHERE name = ?", (schritt,)).fetchone(),
                        [z[1] for z in db.execute("PRAGMA table_info(planungen)")], db.execute("SELECT seq FROM nachweis_kopf").fetchall())
            finally:
                db.close()
        vorher, kette = roh(), kern.nachweis_pfad().read_bytes()
        with self.als("a1-po"), kern.probe():
            self.nein(backlog.lesen(story), "probe_schreibt")
            self.nein(backlog.kriterium_setzen(story, "s1", "Test grün", "urteil"), "probe_schreibt")
            with self.assertRaises(kern.Verweigert) as fehler:
                kern.nachweis("test.probe", {"grund": "x"}, "REFUSED")
            self.assertEqual(fehler.exception.grund, "probe_schreibt")
        with mock.patch.dict(os.environ, {kern.PROBE_VARIABLE: "1"}):
            for befehl in (("status",), ("takt",)):
                code, text = self.cli(*befehl)
                self.assertEqual((code, text.splitlines()[0]), (1, "REFUSED probe_schreibt"), befehl)
        self.assertEqual((roh(), kern.nachweis_pfad().read_bytes()), (vorher, kette))
        with self.als("a1-po"):
            self.ok(backlog.lesen(story))  # ohne Probe wird umgestellt
        self.assertIsNotNone(roh()[0])

    def test_fehlende_datenbank_wird_in_einer_probe_nicht_angelegt(self):
        ort = kern.db_pfad().with_name("fehlt.sqlite")
        with mock.patch.object(kern, "db_pfad", return_value=ort), kern.probe():
            self.verweigert("probe_schreibt", kern.verbinden)
        self.assertFalse(ort.exists())

    def test_befehle_der_cli(self):
        with self.als("a1-po"):
            kern.nachweis("test.anfang", {})  # der erste Eintrag einer frischen Firma schreibt die Grenze der Fassung 2, kein Vorgang der Probe
        vorher = self.stand()
        with mock.patch.dict(os.environ, {kern.PROBE_VARIABLE: "1"}), mock.patch.object(cli.takt, "einmal", side_effect=AssertionError("gestartet")), \
                mock.patch.object(cli.sicherung, "sichern", side_effect=AssertionError("gesichert")), \
                mock.patch.object(cli, "_pruefen", side_effect=AssertionError("geprüft")):
            for befehl in (("takt",), ("sichern",), ("freigabe", "erteilen", "A-1", "--mensch", "gruender"), ("pruefen", "--modelle"), ("pruefen",), ("dashboard",)):
                code, text = self.cli(*befehl)
                self.assertEqual((code, text.splitlines()[0]), (1, "REFUSED probe_schreibt"), befehl)
            code, text = self.cli("status")
            self.assertNotIn("probe_schreibt", text)
            self.assertEqual(code, 0, text)
        self.assertEqual(self.stand(), vorher)

    def test_jede_handlung_der_cli_ausser_den_lesenden_wird_verweigert(self):
        """Über `cli.main`, jede Handlung des Parsers, auch die der Menschen. `aufrufe.py` hält AUFRUFE vollständig (geprüft in `test_kern_identitaet`)."""
        with self.als("a1-po"):
            kern.nachweis("test.anfang", {})  # der erste Eintrag einer frischen Firma schreibt die Grenze der Fassung 2, kein Vorgang der Probe
        lesend = cli.LESEND - cli.MIT_EIGENEM_EINTRAG
        self.assertLessEqual({"ziel.anlegen", "planung.starten", "team.anlegen", "vollmacht.setzen", "einspielen", "freigabe.erteilen", "takt", "pruefvermerk.buchen"},
                             set(befehle.AUFRUFE) - lesend)
        self.assertEqual(befehle._handlungen(), set(befehle.AUFRUFE))
        vorher = self.stand()
        with mock.patch.dict(os.environ, {kern.PROBE_VARIABLE: "1"}):
            for handlung in sorted(set(befehle.AUFRUFE) - lesend):
                with self.subTest(handlung=handlung):
                    code, text = self.cli(*handlung.split("."), *befehle.AUFRUFE[handlung])
                    self.assertEqual((code, text.splitlines()[0]), (1, "REFUSED probe_schreibt"))
                    zeile = self.letzter("kern.probe_pruefen")
                    self.assertEqual((zeile["ergebnis"], zeile["daten"]["grund"]), ("REFUSED", "probe_schreibt"), "vor der ersten Zeile des Befehls")
        self.assertEqual(self.stand(), vorher)
        with kern.probe():
            for handlung in lesend:
                self.ok(kern.probe_pruefen(handlung, True))
        self.ok(kern.probe_pruefen("takt", False))  # ohne Probe ändert sich nichts


# --- S-499 --------------------------------------------------------------------------

class Knotenzeit(GraphTest):
    """G-8: Der Übersprung `max_parallel` ist gebuchte Wartezeit und steht am Knoten der Story."""

    def setUp(self):
        super().setUp()
        self.story = self.story_bereit()
        self.gestartet = []

    def knotenzeit(self):
        return self.graph(self.story)["knoten"][f"story:{self.story}"]["knotenzeit"]

    def durchgang(self, zeit, *gruende, gegenstand=None):
        with mock.patch.object(kern, "jetzt", return_value=zeit), mock.patch.object(kern, "jetzt_iso", return_value=zeit.isoformat(timespec="seconds")):
            planung.wartezeiten_buchen([{"gegenstand": gegenstand or self.story, "grund": g} for g in gruende])

    def zeilen(self, grund="max_parallel"):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT gegenstand, von_durchgang, bis_durchgang FROM wartezeiten WHERE grund = ? ORDER BY rowid", (grund,))]

    def test_ohne_warten_ist_die_knotenzeit_null(self):
        self.assertEqual(self.knotenzeit(), {"max_parallel_s": 0, "durchgaenge": 0})

    def test_knotenzeit_ueber_durchgaenge(self):
        t0 = kern.jetzt()
        self.durchgang(t0, "max_parallel")
        self.assertEqual(self.knotenzeit(), {"max_parallel_s": 0, "durchgaenge": 1})
        self.durchgang(t0 + timedelta(seconds=60), "max_parallel")
        self.durchgang(t0 + timedelta(seconds=120), "max_parallel")
        self.assertEqual(self.knotenzeit(), {"max_parallel_s": 120, "durchgaenge": 3})
        self.durchgang(t0 + timedelta(seconds=180))  # ein Durchgang ohne Warten: das nächste Warten ist ein neues
        self.durchgang(t0 + timedelta(seconds=600), "max_parallel")
        self.durchgang(t0 + timedelta(seconds=630), "max_parallel")
        self.assertEqual(self.knotenzeit(), {"max_parallel_s": 150, "durchgaenge": 5})
        self.assertEqual(self.graph(self.story), self.graph(self.story), "gleiche Datenbank, gleicher Graph")

    def test_andere_gruende_und_andere_stories_zaehlen_nicht(self):
        t0 = kern.jetzt()
        for n in (0, 60):
            self.durchgang(t0 + timedelta(seconds=n), "kein_freier_ut", "laeuft_schon", "vorgaenger_offen")
            self.durchgang(t0 + timedelta(seconds=n), "max_parallel", gegenstand="S-99")
        self.assertEqual(self.knotenzeit(), {"max_parallel_s": 0, "durchgaenge": 0})

    def test_nur_stories_haben_eine_knotenzeit(self):
        knoten = self.graph(self.story)["knoten"]
        self.assertEqual({k["art"] for k in knoten.values() if "knotenzeit" in k}, {"story"})

    def arbeit(self, gegenstand, agent):
        return {"art": "umsetzung", "agent": agent, "gegenstand": gegenstand, "story": gegenstand, "auftrag": "", "zustand": ""}

    def takt(self, arbeit, abgekoppelt, belegt=(), bremse=None):
        """Ein Durchgang des Takts mit dieser fälligen Arbeit; gestartet wird nichts."""
        def starten(eintrag):
            self.gestartet.append(eintrag["gegenstand"])
            return {"art": eintrag["art"], "agent": eintrag["agent"], "gegenstand": eintrag["gegenstand"], "status": "DECIDED", "grund": None, "run": None,
                    "is_error": None, "ursache": ""}
        with mock.patch.object(takt, "faellige_arbeit", return_value=(list(arbeit), [])), mock.patch.object(takt, "_hindernis", return_value=None), \
                mock.patch.object(takt, "_wirkung_pruefen", return_value=None), mock.patch.object(takt, "_bremse_pruefen", return_value=None), \
                mock.patch.object(takt, "_starten", side_effect=starten), mock.patch.object(takt, "_abgekoppelt_ausfuehren"), \
                mock.patch.object(takt, "_notbremse_zaehlen", return_value=bremse), mock.patch.object(takt.vergabe, "neue_vergabe", return_value=False), \
                mock.patch.object(takt, "_lauf_belegen", return_value=True), \
                mock.patch.object(takt, "LAEUFT", set(belegt)), mock.patch.object(takt, "LAEUFT_MODELL", set(belegt)):
            return self.ok(takt.einmal(max_parallel=1, abgekoppelt=abgekoppelt))

    def test_takt_bucht_max_parallel_abgekoppelt(self):
        daten = self.takt([self.arbeit(self.story, "a1-autor-1")], True, belegt=[("a1-autor-2", "S-77")])
        self.assertEqual([(u["gegenstand"], u["grund"]) for u in daten["uebersprungen"] if u["grund"] == "max_parallel"], [(self.story, "max_parallel")])
        nummer = self.zeilen()[0][1]
        self.assertEqual(self.zeilen(), [(self.story, nummer, nummer)])
        self.takt([self.arbeit(self.story, "a1-autor-1")], True, belegt=[("a1-autor-2", "S-77")])
        self.assertEqual(self.zeilen(), [(self.story, nummer, nummer + 1)], "je Durchgang eine Nummer, die Wartezeit läuft weiter")
        self.assertEqual(self.knotenzeit()["durchgaenge"], 2)

    def test_takt_bucht_nichts_wenn_ein_platz_frei_ist(self):
        self.takt([self.arbeit(self.story, "a1-autor-1")], True)
        self.assertEqual(self.zeilen(), [])

    def test_takt_bucht_laeuft_schon(self):
        schluessel = ("a1-autor-1", self.story)
        self.takt([self.arbeit(self.story, "a1-autor-1")], True, belegt=[schluessel])
        self.assertEqual([z[0] for z in self.zeilen("laeuft_schon")], [self.story])
        self.assertEqual(self.knotenzeit(), {"max_parallel_s": 0, "durchgaenge": 0})

    def test_takt_bucht_den_wartenden_block_ohne_abkoppeln(self):
        zweite = self.story_bereit(self.feature_von(self.story))
        self.takt([self.arbeit(zweite, "a1-autor-2"), self.arbeit(self.story, "a1-autor-1")], False)
        self.assertEqual(self.zeilen(), [(self.story, 0, 0)], "nur der zweite Block hat gewartet")
        self.durchgang(kern.jetzt(), "max_parallel")
        self.assertEqual(len(self.zeilen()), 2, "eine abgeschlossene Wartezeit setzt kein Durchgang fort")

    def wiederholung(self, agent="a1-autor-1"):
        return {**self.arbeit(self.story, agent), "art": "retry", "gegenstand": "retry:V-1"}

    def test_wartezeit_einer_wiederholung_steht_an_der_story(self):
        for _ in range(2):
            self.takt([self.wiederholung()], True, belegt=[("a1-autor-2", "S-77")])
        self.assertEqual(self.knotenzeit()["durchgaenge"], 2)
        self.assertEqual(len(self.zeilen()), 1, "eine Wartezeit, nicht zwei")

    def test_wartezeit_einer_wiederholung_im_wartenden_block(self):
        zweite = self.story_bereit(self.feature_von(self.story))
        self.takt([self.arbeit(zweite, "a1-autor-2"), self.wiederholung()], False)
        self.assertEqual(self.zeilen(), [(self.story, 0, 0)])

    def test_abbruch_der_bloecke_bucht_das_warten_und_den_grund(self):
        stories = [self.story, *(self.story_bereit(self.feature_von(self.story)) for _ in range(2))]
        arbeit = [self.arbeit(s, f"a1-autor-{n}") for n, s in enumerate(stories, 1)]
        self.takt(arbeit, False, bremse={"ursache": "auth"})
        self.assertEqual(sorted(z[0] for z in self.zeilen()), sorted(stories[1:]), "beide haben auf den ersten Block gewartet")
        self.assertEqual(sorted(z[0] for z in self.zeilen("notbremse")), sorted(stories[1:]), "der Übersprung steht in diesem Durchgang")

    def test_kontingent_nach_dem_ersten_block(self):
        zweite = self.story_bereit(self.feature_von(self.story))
        bis = (kern.jetzt() + timedelta(hours=1)).isoformat()
        with mock.patch.object(takt.launcher, "kontingent_pause", side_effect=lambda: bis if self.gestartet else None):
            self.takt([self.arbeit(zweite, "a1-autor-2"), self.arbeit(self.story, "a1-autor-1")], False)
        self.assertEqual(self.zeilen(), [(self.story, 0, 0)])
        self.assertEqual([z[0] for z in self.zeilen("kontingent_erschoepft")], [self.story])

    def test_sperre_nach_dem_ersten_block_verloren(self):
        zweite = self.story_bereit(self.feature_von(self.story))
        with mock.patch.object(takt._TaktSperre, "haelt", side_effect=lambda: not self.gestartet):
            self.takt([self.arbeit(zweite, "a1-autor-2"), self.arbeit(self.story, "a1-autor-1")], False)
        self.assertEqual(self.zeilen(), [(self.story, 0, 0)])

    def test_abbruch_im_einarbeiten_verliert_die_fruehen_gruende_nicht(self):
        frueh = [{"gegenstand": self.story, "agent": "a1-autor-1", "grund": "vorgaenger_offen"}]
        einarbeiten = {**self.arbeit("S-77", "a1-autor-2"), "art": "einarbeiten"}

        def nummer():
            with kern.lesen() as db:
                zeile = db.execute("SELECT nummer FROM takt_durchgang").fetchone()
                return zeile[0] if zeile else 0
        vorher = nummer()
        with mock.patch.object(takt, "faellige_arbeit", return_value=([einarbeiten], frueh)), mock.patch.object(takt, "_hindernis", return_value=None), \
                mock.patch.object(takt, "_wirkung_pruefen", return_value=None), mock.patch.object(takt, "_bremse_pruefen", return_value=None), \
                mock.patch.object(takt, "_starten", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            takt.einmal(max_parallel=1, abgekoppelt=False)
        self.assertEqual(nummer(), vorher + 1)
        self.assertEqual([z[0] for z in self.zeilen("vorgaenger_offen")], [self.story])

    def feature_von(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT parent FROM eintraege WHERE id = ?", (story,)).fetchone()[0]


# --- S-500 --------------------------------------------------------------------------

class Restpfade(GraphTest):
    """TS-3: längster Restpfad, dann Etappe, dann Kennung; T-55: zweimal gerechnet, dieselbe Liste."""

    def stories(self, anzahl, *kanten):
        """`anzahl` bereite Stories einer freigegebenen Planung; kanten: (vorher, nachher) als Platz in der Liste."""
        feature = self.feature_bereit()
        liste = [self.story_bereit(feature, freigeben=False) for _ in range(anzahl)]
        with self.als("a1-po"):
            for vorher, nachher in kanten:
                self.ok(planung.story_vorgaenger_setzen(liste[nachher], liste[vorher]))
        plan = self.planung_von(feature)["id"]
        self.teams_fertig(plan)
        self.planung_freigeben(plan)
        return plan, liste

    def zeilen(self, liste):
        with kern.lesen() as db:
            return {s: dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (s,)).fetchone()) for s in liste}

    def pfade(self, *plaene):
        with kern.lesen() as db:
            return ablaufgraph.restpfade(db, *plaene)

    def umsetzung(self):
        return [a["gegenstand"] for a in takt.faellige_arbeit()[0] if a["art"] == "umsetzung"]

    def schalter(self, wert):
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET restpfad = ?", (wert,))

    def test_laenge_des_restpfads(self):
        plan, (a, b, c, d) = self.stories(4, (1, 2), (2, 3))
        self.assertEqual(self.pfade(plan), {a: 1, b: 3, c: 2, d: 1})
        self.story_abgenommen_setzen(d)
        self.assertEqual(self.pfade(plan), {a: 1, b: 2, c: 1}, "eine Story am Ende zählt nicht mehr")
        self.assertEqual(self.pfade(), {})

    def story_abgenommen_setzen(self, story):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))

    def test_feature_abhaengigkeit_und_ausdrueckliche_kante_verlaengern(self):
        plan, (a, b) = self.stories(2)
        self.setzen(f"kriterium:{b}:s1", f"story:{a}")
        self.assertEqual(self.pfade(plan), {a: 1, b: 2})
        with kern.transaktion() as db:
            db.execute("DELETE FROM ablauf_kanten")
        self.setzen("termin:2099-01-15", f"story:{a}")
        self.assertEqual(self.pfade(plan), {a: 1, b: 1}, "ein Termin ist keine Arbeit")
        feature = self.feature_von(a)
        with kern.transaktion() as db:
            # ein zweites Feature mit einer Story, das auf das erste wartet
            vorlage = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (feature,)).fetchone(), id="F-90")
            hinten = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (b,)).fetchone(), id="S-90", parent="F-90")
            for zeile in (vorlage, hinten):
                db.execute(f"INSERT INTO eintraege ({','.join(zeile)}) VALUES ({','.join('?' * len(zeile))})", tuple(zeile.values()))
            spalten = {z["name"]: z for z in db.execute("PRAGMA table_info(abhaengigkeiten)")}
            werte = {n: "" for n, z in spalten.items() if z["notnull"] and z["dflt_value"] is None}
            werte |= {"id": "AB-90", "von_feature": "F-90", "auf_feature": feature, "status": "angenommen"}
            db.execute(f"INSERT INTO abhaengigkeiten ({','.join(werte)}) VALUES ({','.join('?' * len(werte))})", tuple(werte.values()))
        self.assertEqual(self.pfade(plan), {a: 2, b: 2, "S-90": 1})

    def feature_von(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT parent FROM eintraege WHERE id = ?", (story,)).fetchone()[0]

    def test_vor_review_messlauf_und_aussenschritt_des_features_liegt_arbeit(self):
        plan, (a, b) = self.stories(2, (0, 1))
        feature = self.feature_von(a)
        with kern.transaktion() as db:
            # eine Story in einem zweiten Feature, die auf das erste wartet
            for tabelle, kennung, neu in (("eintraege", feature, {"id": "F-90"}), ("eintraege", a, {"id": "S-90", "parent": "F-90"})):
                zeile = dict(db.execute(f"SELECT * FROM {tabelle} WHERE id = ?", (kennung,)).fetchone(), **neu)
                db.execute(f"INSERT INTO {tabelle} ({','.join(zeile)}) VALUES ({','.join('?' * len(zeile))})", tuple(zeile.values()))
            spalten = {z["name"]: z for z in db.execute("PRAGMA table_info(aussenschritte)")}
            werte = {n: "" for n, z in spalten.items() if z["notnull"] and z["dflt_value"] is None}
            werte |= {"id": "AS-90", "art": "messung", "bezug": feature, "von": "a1-po", "status": "offen", "bediener": "architekt"}
            db.execute(f"INSERT INTO aussenschritte ({','.join(werte)}) VALUES ({','.join('?' * len(werte))})", tuple(werte.values()))
            db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts, pruefung) "
                       "SELECT eintrag, 'f9', 1, messbar, 'test', gesetzt_von, ts, 'org-modell' FROM kriterien WHERE eintrag = ? LIMIT 1", (feature,))
        for von in (f"review:{feature}", f"messlauf:{feature}:f9", f"kriterium:{feature}:f1", "aussenschritt:AS-90", f"feature:{feature}"):
            with self.subTest(von=von):
                with kern.transaktion() as db:
                    db.execute("DELETE FROM ablauf_kanten")
                    db.execute("INSERT INTO ablauf_kanten (von, nach, gesetzt_von, ts) VALUES (?, 'story:S-90', 'test', '')", (von,))
                self.assertEqual(self.pfade(plan), {a: 3, b: 2, "S-90": 1})
        self.story_abgenommen_setzen(a)
        self.assertEqual(self.pfade(plan), {b: 2, "S-90": 1}, "was am Ende ist, zählt nicht")

    def test_reihenfolge_restpfad_dann_etappe_dann_kennung(self):
        def s(kennung, etappe):
            return {"id": kennung, "etappe": etappe, "etappe_sprint": ""}
        stories = [s("S-10", "1"), s("S-2", "1"), s("S-1", "2"), s("S-30", "3")]
        pfade = {"S-10": 1, "S-2": 1, "S-1": 1, "S-30": 4}
        soll = ["S-30", "S-2", "S-10", "S-1"]
        zufall = random.Random(500)
        for _ in range(20):
            zufall.shuffle(stories)
            self.assertEqual([z["id"] for z in ablaufgraph.reihenfolge(stories, pfade)], soll)

    def test_wege_haengen_nicht_von_der_reihenfolge_der_eingabe_ab(self):
        gewicht = {f"S-{n}": 1 for n in range(1, 13)}
        kanten = [(f"S-{a}", f"S-{b}") for a in range(1, 13) for b in range(a + 1, 13) if (a * b) % 5 == 1 or b == a + 3]
        soll, zufall = ablaufgraph.laengste_wege(gewicht, kanten), random.Random(501)
        for _ in range(20):
            zufall.shuffle(kanten)
            knoten = list(gewicht.items())
            zufall.shuffle(knoten)
            self.assertEqual(ablaufgraph.laengste_wege(dict(knoten), kanten), soll)
        self.assertEqual(ablaufgraph.laengste_wege({"a": 1, "b": 0, "c": 1}, [("a", "b"), ("b", "c"), ("a", "c")]), {"a": 2, "b": 1, "c": 1})

    def test_kreis_und_fremder_knoten_verweigert(self):
        self.assertEqual(self.verweigert("kreis", ablaufgraph.laengste_wege, {"a": 1, "b": 1, "c": 1}, [("a", "b"), ("b", "a"), ("b", "c")]).daten["knoten"], ["a", "b"])
        self.verweigert("kreis", ablaufgraph.laengste_wege, {"a": 1}, [("a", "a")])
        self.assertEqual(self.verweigert("knoten_unbekannt", ablaufgraph.laengste_wege, {"a": 1}, [("a", "x")]).daten["knoten"], ["x"])

    def test_takt_zieht_den_laengsten_restpfad_zuerst(self):
        plan, (a, b, c, d) = self.stories(4, (2, 3))
        self.assertEqual(self.umsetzung(), [c, a], "zwei T-UT: erst die Wurzel des längsten Wegs, dann nach Kennung")
        self.schalter("alt")
        self.assertEqual(self.umsetzung(), [a, b], "eine laufende Planung behält die Reihenfolge der Anlage")
        for wert in ("", "aus", "Alt"):
            self.schalter(wert)
            self.assertEqual(self.umsetzung(), [c, a])

    def test_t55_zwei_laeufe_mit_gleicher_eingabe_sind_gleich(self):
        plan, liste = self.stories(5, (1, 4), (3, 4), (0, 2))
        jetzt = kern.jetzt()
        with mock.patch.object(kern, "jetzt", return_value=jetzt):
            self.assertEqual(takt.faellige_arbeit(), takt.faellige_arbeit())
        with kern.lesen() as db:
            eintraege = db.execute("SELECT * FROM eintraege ORDER BY erstellt, id").fetchall()
            erste = [e["id"] for e in takt._nach_restpfad(db, eintraege, jetzt)]
            self.assertEqual(erste, [e["id"] for e in takt._nach_restpfad(db, eintraege, jetzt)])
        self.assertEqual(sorted(erste), sorted(e["id"] for e in eintraege), "keine Zeile fehlt, keine doppelt")

    def test_nur_ziehbare_stories_tauschen_die_plaetze(self):
        plan, (a, b, c, d) = self.stories(4, (2, 3))
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(a))
        with kern.lesen() as db:
            eintraege = db.execute("SELECT * FROM eintraege ORDER BY erstellt, id").fetchall()
            vorher, nachher = ([e["id"] for e in liste] for liste in (eintraege, takt._nach_restpfad(db, eintraege, kern.jetzt())))
        self.assertEqual([i for i, (x, y) in enumerate(zip(vorher, nachher)) if x != y], [vorher.index(b), vorher.index(c)])
        self.assertEqual([k for k in nachher if k in (a, b, c, d)], [a, c, b, d])

    def test_kreis_haelt_den_takt_nicht_an(self):
        plan, (a, b) = self.stories(2)
        with kern.transaktion() as db:
            for von, nach in ((a, b), (b, a)):
                db.execute("INSERT INTO ablauf_kanten (von, nach, gesetzt_von, ts) VALUES (?, ?, 'test', '')", (f"story:{von}", f"story:{nach}"))
        with kern.lesen() as db:
            self.verweigert("kreis", ablaufgraph.restpfade, db, plan)
            eintraege = db.execute("SELECT * FROM eintraege ORDER BY erstellt, id").fetchall()
            self.assertIs(takt._nach_restpfad(db, eintraege, kern.jetzt()), eintraege)
        self.assertEqual(self.umsetzung(), [])
        self.assertIn({"gegenstand": plan, "grund": "restpfad_kreis"}, takt.faellige_arbeit()[1])

    def test_kreis_in_einer_planung_laesst_die_andere_in_ihrer_reihenfolge(self):
        plan, (a, b, c, d) = self.stories(4, (2, 3))
        plaene, echt, gerechnet = ["PL-90", plan], ablaufgraph.restpfade, []

        def restpfade(db, *kennungen):
            gerechnet.append(kennungen)
            if "PL-90" in kennungen:
                raise kern.Verweigert("kreis", knoten=["S-90", "S-91"])
            return echt(db, *kennungen)
        von = planung.planung_von
        with kern.lesen() as db:
            eintraege, uebersprungen = db.execute("SELECT * FROM eintraege ORDER BY erstellt, id").fetchall(), []
            soll = [e["id"] for e in takt._nach_restpfad(db, eintraege, kern.jetzt())]
        with kern.transaktion() as db:
            zeile = dict(db.execute("SELECT * FROM planungen WHERE id = ?", (plan,)).fetchone(), id="PL-90")
            db.execute(f"INSERT INTO planungen ({','.join(zeile)}) VALUES ({','.join('?' * len(zeile))})", tuple(zeile.values()))
        with kern.lesen() as db, mock.patch.object(ablaufgraph, "restpfade", side_effect=restpfade), \
                mock.patch.object(planung, "planung_von", side_effect=lambda db, k: {"id": "PL-90"} if k in ("S-90", "S-91") else von(db, k)):
            ist = [e["id"] for e in takt._nach_restpfad(db, eintraege, kern.jetzt(), uebersprungen)]
        self.assertEqual(ist, soll)
        self.assertNotEqual(ist, [e["id"] for e in eintraege])
        self.assertEqual([set(k) for k in gerechnet], [set(plaene), {plan}])
        self.assertEqual(uebersprungen, [{"gegenstand": "PL-90", "grund": "restpfad_kreis"}])

    def test_migration_stellt_nur_den_bestand_um_und_ist_idempotent(self):
        self.feature_bereit()
        with kern.transaktion() as db:
            db.execute("ALTER TABLE planungen DROP COLUMN restpfad")
            for _ in range(2):
                kern._schritt_restpfad(db, set())
            self.assertEqual({z[0] for z in db.execute("SELECT restpfad FROM planungen")}, {"alt"})
            db.execute("UPDATE planungen SET restpfad = 'pflicht'")
            kern._schritt_restpfad(db, set())
            self.assertEqual({z[0] for z in db.execute("SELECT restpfad FROM planungen")}, {"pflicht"})
