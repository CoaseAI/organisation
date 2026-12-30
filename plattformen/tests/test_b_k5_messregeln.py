"""S-528 und Folgestories (Z-38 B, Messregeln): Zahl mit Prüfskript setzt nur der Messlauf (R-17, T-74). Der Lauf selbst ist ersetzt (Zeile in `messlaeufe`
von Hand beendet); die Sandbox prüft `test_messlauf.py`. Testkatalog: plattformen/TESTKATALOG.md."""
import contextlib
import hashlib
import importlib.util
import inspect
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_messlauf
import test_stab_sitzung  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
from hilfe import PLATTFORMEN_ORDNER, FirmaTest
from test_messlauf import MessTest

import aussen
import backlog
import ergebnisse
import handlung_weg
import is_alive
import kern
import menschwarten
import messlauf
import planung
import plattformschalter
import profile
import prueflauf
import takt
import zaehlung
import zielblick

DATEI = "tests/unit/test_modul.py"
QUELLE = f"coaseai-pytest@{DATEI}:fehlschlaege"
COMMIT = "c" * 40
ZAEHLEN = json.dumps({"regel": "tests_gezaehlt", "quelle": "unittest:fehlschlaege", "soll": {"op": "==", "wert": 0}})


def form(quelle=QUELLE, op="==", wert=0):
    return json.dumps({"regel": "messlauf_gezaehlt", "quelle": quelle, "soll": {"op": op, "wert": wert}})


def zahlen(**mehr):
    """Befund eines Messlaufs zu einem Kriterium (S-535): die Zahlen der JUnit-XML unter `junit`, alles andere daneben."""
    neben = {k: mehr.pop(k) for k in ("neu_mitgelaufen", "pruefung_aus_commit", "befehl_abweichend") if k in mehr}
    return {"junit": {"tests": 3, "fehlschlaege": 0, "fehler": 0, "uebersprungen": 0, "sha256": "0" * 64, **mehr}, **neben}


class PruefskriptTest(MessTest):
    """Aufbau ohne eigene Tests: Story mit s1 (zahl mit Prüfskript), berichtet am Commit COMMIT."""

    def setUp(self):
        super().setUp()
        self.coaseai_repo()
        self.story = self.story_entwurf()
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(self.story, "s1", "kein Fehlschlag", "zahl", messung=form()))
        self.vorbereiten()

    def vorbereiten(self):
        self.berichten_am(COMMIT)

    def berichten_am(self, commit):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'in_arbeit', bericht_fertig = 1 WHERE id = ?", (self.story,))
            runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (self.story,)).fetchone()[0]
            db.execute("INSERT OR REPLACE INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, 'coaseAI', ?, 'R-1', 't')",
                       (self.story, runde, commit))

    def schritt(self):
        with self.als(None):
            return zaehlung.messlaeufe_zaehlen()

    def beenden(self, kennung, zustand="gruen", grund="", befund=None):
        self.setzen(kennung, zustand=zustand, grund=grund, befund=json.dumps(zahlen() if befund is None else befund), beendet="t")

    def gemessen(self):
        return [(z["schluessel"], z["status"], z["wert"], z["quelle"], z["beleg"], z["commit_hash"]) for z in self.zeilen("kriterium_ergebnisse")
                if z["eintrag"] == self.story]

    def lage(self):
        with kern.lesen() as db:
            return backlog.abnahme_lage(db, dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (self.story,)).fetchone()))


class ZahlAusDemMesslauf(PruefskriptTest):
    """S-528 (R-17, T-74, I-8)."""

    def test_s528_messlauf_fuehrt_aus_und_setzt_das_ergebnis(self):
        self.schritt()
        lauf = self.zeilen("messlaeufe")
        self.assertEqual([(z["pruefung"], json.loads(z["auswahl"]), z["commit_hash"], z["zustand"]) for z in lauf],
                         [("coaseai-pytest", [DATEI], COMMIT, "angefordert")])
        self.schritt()
        self.assertEqual(len(self.zeilen("messlaeufe")), 1, "offener Lauf: kein zweiter")
        self.beenden("ML-1")
        self.schritt()
        erwartet = [("s1", "erfuellt", "0", "zaehlung", "ML-1", COMMIT)]
        self.assertEqual(self.gemessen(), erwartet)
        self.assertEqual(list(self.letzter("zaehlung.nach_prueflauf")["daten"]["ergebnisse"]), ["s1"])
        self.schritt()
        self.assertEqual(self.gemessen(), erwartet, "idempotent")

    def test_s528_rot_setzt_nicht_erfuellt_und_gibt_zurueck(self):
        self.schritt()
        self.beenden("ML-1", "rot", "exit 1", zahlen(fehlschlaege=2))
        self.schritt()
        self.assertEqual(self.gemessen(), [("s1", "nicht_erfuellt", "2", "zaehlung", "ML-1", COMMIT)])
        self.assertEqual([(z["art"], z["kriterium"]) for z in self.zeilen("rueckgaben")], [("zaehlung", "s1")])

    def test_s528_negativ_lauf_ohne_zahlen_gibt_kein_ergebnis(self):
        self.schritt()
        for zustand, grund, befund in (("gruen", "", {}), ("gruen", "", zahlen(tests=0)), ("rot", "exit 5", zahlen(tests=0)), ("rot", "exit 2", zahlen()),
                                       ("gruen", "", zahlen(neu_mitgelaufen=1)), ("gruen", "", zahlen(fehlschlaege=None))):
            with self.subTest(zustand=zustand, grund=grund, befund=befund):
                self.beenden("ML-1", zustand, grund, befund)
                self.schritt()
                self.assertEqual((self.gemessen(), len(self.zeilen("messlaeufe"))), ([], 1))

    def test_s528_negativ_uebernommener_lauf_zaehlt_nicht(self):
        self.schritt()
        self.beenden("ML-1")
        self.setzen("ML-1", ursprung="ML-0")
        self.schritt()
        self.assertEqual(self.gemessen(), [])

    def test_s528_infrastruktur_wird_begrenzt_wiederholt(self):
        for n in range(1, zaehlung.MESSLAUF_VERSUCHE + 1):
            self.schritt()
            self.beenden(f"ML-{n}", "fehler", "lauf_abgebrochen", {})
        self.schritt()
        self.assertEqual((len(self.zeilen("messlaeufe")), self.gemessen()), (zaehlung.MESSLAUF_VERSUCHE, []))

    def test_s528_neuer_versuch_nach_behobener_infrastruktur(self):
        for n in range(1, zaehlung.MESSLAUF_VERSUCHE + 1):
            self.schritt()
            self.beenden(f"ML-{n}", "fehler", "lauf_abgebrochen", {})
        self.schritt()
        with kern.transaktion() as db, self.als("a1-po"):
            eigener = messlauf._anlegen(db, dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (self.story,)).fetchone()), "a1-po", "coaseAI", COMMIT,
                                        "coaseai-pytest", [DATEI])["id"]
        self.beenden(eigener, "fehler", "lauf_abgebrochen", {})
        self.schritt()
        self.assertEqual(len(self.zeilen("messlaeufe")), zaehlung.MESSLAUF_VERSUCHE + 1, "ein Lauf ohne Urteil belegt nichts")
        self.beenden(eigener, "gruen", "", {})
        self.schritt()
        self.assertEqual(len(self.zeilen("messlaeufe")), zaehlung.MESSLAUF_VERSUCHE + 2)

    def gemeldet(self):
        return [z for z in self.zeilen("nachrichten") if z["von"] == "takt" and z["an"] == "a1-po" and z["vorgang"] == self.story
                and "setzt kein Ergebnis" in (z["inhalt"] or "")]

    def test_s528_kein_ergebnis_wird_einmal_gemeldet(self):
        self.schritt()
        self.assertEqual(self.gemeldet(), [], "der Lauf ist offen")
        self.beenden("ML-1", "rot", "exit 2", zahlen())
        self.schritt()
        self.schritt()
        gemeldet = self.gemeldet()
        self.assertEqual(len(gemeldet), 1)
        self.assertIn("ohne_ergebnis", gemeldet[0]["inhalt"])
        self.assertIn("ML-1 rot exit 2", gemeldet[0]["inhalt"])

    def test_s528_negativ_auftrag_nennt_kein_abnehmen_ohne_ergebnis(self):
        text = takt._auftrag_po(self.story)
        self.assertNotIn("Kein Kriterium ist von dir zu messen", text)
        self.assertIn("nur die Plattform misst: s1", text)
        self.schritt()
        self.beenden("ML-1")
        self.schritt()
        text = takt._auftrag_po(self.story)
        self.assertIn("Kein Kriterium ist von dir zu messen", text)
        self.assertNotIn("nur die Plattform misst", text)

    def test_s528_offener_messlauf_weckt_niemanden(self):
        self.schritt()
        for status in ("in_arbeit", "geprueft_team", "geprueft_aussen"):
            with kern.transaktion() as db:
                db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (status, self.story))
            for zustand in ("angefordert", "laeuft", "gruen"):
                self.setzen("ML-1", zustand=zustand)
                with self.subTest(status=status, zustand=zustand), mock.patch.object(prueflauf, "im_takt", return_value=("gruen", [])), \
                        mock.patch.object(prueflauf, "koepfe", return_value=[]), mock.patch.object(takt, "_nach_dem_bericht", return_value=None), \
                        mock.patch.object(takt, "_pruefstand_veraltet", return_value=None), mock.patch.object(takt, "_git_unsicher", return_value=[]):
                    arbeit, uebersprungen = takt.faellige_arbeit()
                    geweckt = [a["art"] for a in arbeit if a.get("story") == self.story and a["art"] in ("team_pruefung", "aussen_pruefung", "abnahme")]
                    grund = {"gegenstand": self.story, "grund": "messlauf", "messlauf": "ML-1"}
                    if zustand == "gruen":
                        self.assertNotIn(grund, uebersprungen)
                        self.assertEqual(len(geweckt), 1)
                    else:
                        self.assertEqual(geweckt, [])
                        self.assertIn(grund, uebersprungen)

    def test_s528_neue_fassung_bei_offenem_lauf(self):
        """Gleiche Prüfung und Auswahl, anderes Soll: Der Zweck der neuen Fassung kommt an denselben Lauf, nur sie bekommt das Ergebnis."""
        self.schritt()
        with kern.transaktion() as db:
            alt = dict(db.execute("SELECT * FROM kriterien WHERE eintrag = ? AND schluessel = 's1'", (self.story,)).fetchone())
            backlog._kriterium_einfuegen(db, self.story, "s1", alt["messbar"], "zahl", "a1-po", "story", messung=form(op="<=", wert=1))
        self.schritt()
        self.assertEqual([(z["messlauf"], z["version"]) for z in self.zeilen("messlauf_zwecke")], [("ML-1", 1), ("ML-1", 2)])
        self.schritt()
        self.assertEqual(len(self.zeilen("messlaeufe")), 1)
        self.beenden("ML-1")
        self.schritt()
        self.assertEqual([(z["version"], z["soll"]) for z in self.zeilen("kriterium_ergebnisse") if z["eintrag"] == self.story], [(2, "<= 1")])

    def test_s528_fehler_an_einer_story_haelt_keine_andere_an(self):
        echt = zaehlung._formen

        def formen(db, story):
            if story == "S-900":
                raise ValueError("Probe")
            return echt(db, story)
        with kern.transaktion() as db:
            spalten = [z["name"] for z in db.execute("PRAGMA table_info(eintraege)")]
            zeile = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (self.story,)).fetchone())
            zeile["id"] = "S-900"
            db.execute(f"INSERT INTO eintraege ({', '.join(spalten)}) VALUES ({', '.join('?' * len(spalten))})", [zeile[s] for s in spalten])
            db.execute("UPDATE eintraege SET rowid = -1 WHERE id = 'S-900'")  # kommt zuerst dran
        with mock.patch.object(zaehlung, "_formen", side_effect=formen), self.assertRaisesRegex(RuntimeError, "S-900: ValueError"):
            self.schritt()
        self.assertEqual([z["id"] for z in self.zeilen("messlaeufe")], ["ML-1"])
        self.beenden("ML-1")
        with mock.patch.object(zaehlung, "_formen", side_effect=formen), self.assertRaises(RuntimeError):
            self.schritt()
        self.assertEqual([(s, st) for s, st, *_ in self.gemessen()], [("s1", "erfuellt")])

    def test_s528_lauf_zu_einem_kriterium_ersetzt_keine_anforderung(self):
        self.schritt()
        self.beenden("ML-1")
        plan = [("coaseAI", COMMIT, "coaseai-pytest", [DATEI])]
        with kern.lesen() as db:
            self.assertIsNone(messlauf._schon(db, "coaseAI", COMMIT, "coaseai-pytest", json.dumps([DATEI])))
            self.assertEqual(messlauf.messplan_stand(db, plan)["fehlt"], plan)

    def test_s528_meldung_nennt_nur_wege_die_wirken(self):
        self.schritt()
        self.beenden("ML-1", "rot", "exit 2", zahlen())
        self.schritt()
        text = self.gemeldet()[0]["inhalt"]
        self.assertIn("`messlauf_anfordern` hilft nicht", text)
        self.assertIn("`zurueckgeben`, danach `kriterium_aendern_beantragen`", text)

    def test_s528_neuer_commit_wird_neu_gemessen(self):
        self.schritt()
        self.beenden("ML-1")
        self.schritt()
        self.berichten_am("d" * 40)
        self.assertEqual(self.lage()["messlauf"], ["s1"], "das Ergebnis am alten Commit zählt nicht")
        self.schritt()
        self.assertEqual([z["commit_hash"] for z in self.zeilen("messlaeufe")], [COMMIT, "d" * 40])

    def test_s528_negativ_zahl_von_hand_wird_verweigert(self):
        self.assertEqual((self.lage()["offen"], self.lage()["messlauf"]), ([], ["s1"]))
        with self.assertRaises(kern.Verweigert) as fehler:
            backlog._ergebnisse_tor(self.lage())
        self.assertEqual(fehler.exception.grund, "zahl_nur_messlauf")
        for quelle in ("abnahme", "messung", "aussenschritt"):
            with self.subTest(quelle=quelle), kern.transaktion() as db:
                with self.assertRaises(kern.Verweigert) as fehler:
                    ergebnisse.ergebnis_schreiben(db, self.story, "s1", "erfuellt", quelle, "von Hand", "a1-po", wert="0")
                self.assertEqual(fehler.exception.grund, "zahl_nur_messlauf")
        self.assertEqual(self.gemessen(), [])

    def test_s528_im_takt(self):
        self.assertIs(takt.zaehlung, zaehlung)
        self.ok(takt.einmal())
        self.assertEqual([z["pruefung"] for z in self.zeilen("messlaeufe")], ["coaseai-pytest"])


class ZahlOhnePruefskript(MessTest):
    """S-528 (T-74): Zahl ohne Prüfskript als Messergebnis, Regel ab `platforms.zahl_nur_messlauf_ab`, sonst aus."""

    def setUp(self):
        super().setUp()
        self.coaseai_repo()
        self.story = self.story_entwurf()

    def ab(self, wert):
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"]["zahl_nur_messlauf_ab"] = wert
        kern.modell_pfad().write_text(json.dumps(m), encoding="utf-8")

    def zahl_setzen(self, schluessel, **mehr):
        with self.als("a1-po"):
            return backlog.kriterium_setzen(self.story, schluessel, "Zahl", "zahl", **mehr)

    def ergebnis_buchen(self, schluessel, quelle="abnahme", status="erfuellt"):
        with kern.transaktion() as db:
            return ergebnisse.ergebnis_schreiben(db, self.story, schluessel, status, quelle, "von Hand", "a1-po", wert="0")

    def lage(self):
        with kern.lesen() as db:
            lage = backlog.abnahme_lage(db, dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (self.story,)).fetchone()))
        return [k["schluessel"] for k in lage["offen"]], lage["messlauf"]

    def test_s528_ohne_wert_ist_die_regel_aus(self):
        self.ok(self.zahl_setzen("s1"))
        self.assertEqual(self.lage(), (["s1"], []))
        self.ergebnis_buchen("s1")

    def test_s528_negativ_neue_zahl_ohne_pruefskript(self):
        self.ab("2000-01-01T00:00:00+00:00")
        self.nein(self.zahl_setzen("s1"), "zahl_ohne_pruefskript")
        self.nein(self.zahl_setzen("s1", messung=form(), misst="Gruender"), "messung_nur_plattform")
        dateien = json.dumps({"regel": "dateien_vorhanden", "quelle": "coaseAI:README.md", "soll": {"op": "==", "wert": 1}})
        self.nein(self.zahl_setzen("s1", messung=dateien), "zahl_ohne_pruefskript")
        self.ok(self.zahl_setzen("s1", messung=form()))

    def test_s528_negativ_hand_eingabe_wird_verweigert(self):
        self.ok(self.zahl_setzen("s1"))
        self.ok(self.zahl_setzen("s2", messung=json.dumps({"regel": "dateien_vorhanden", "quelle": "coaseAI:README.md", "soll": {"op": "==", "wert": 1}})))
        for wert in ("2000-01-01T00:00:00+00:00", "unlesbar", True):
            self.ab(wert)
            self.assertEqual(self.lage(), ([], ["s1", "s2"]))
            for schluessel in ("s1", "s2"):
                for quelle in ("abnahme", "messung", "aussenschritt"):
                    with self.subTest(wert=wert, schluessel=schluessel, quelle=quelle), self.assertRaises(kern.Verweigert) as fehler:
                        self.ergebnis_buchen(schluessel, quelle)
                    self.assertEqual(fehler.exception.grund, "zahl_nur_messlauf")
        self.ergebnis_buchen("s2", "zaehlung")

    def test_s528_bestand_bleibt_ausgenommen(self):
        self.ok(self.zahl_setzen("s1"))
        self.ab("2999-01-01T00:00:00+00:00")
        self.assertEqual(self.lage(), (["s1"], []))
        self.ergebnis_buchen("s1")


class SchalterZahlNurMesslauf(unittest.TestCase):
    """S-1648 k1 (b) bis (e): `zahl_nur_messlauf_ab` kommt aus plattformschalter.json, ausgeliefert mit dem freigegebenen Zeitpunkt (A-972)."""

    SCHLUESSEL = "zahl_nur_messlauf_ab"
    AB = "2027-01-08T00:00:00+00:00"

    def laden(self, inhalt, platforms=None):
        with tempfile.TemporaryDirectory() as ordner:
            (Path(ordner) / plattformschalter.NAME).write_text(json.dumps(inhalt), encoding="utf-8")
            return plattformschalter.laden(ordner), plattformschalter.mischen(platforms or {}, ordner)

    def ausgeliefert(self):
        return json.loads((PLATTFORMEN_ORDNER / plattformschalter.NAME).read_text(encoding="utf-8"))

    def test_s1648_b_ausgeliefert_genau_dieser_zeitpunkt(self):
        self.assertEqual(self.ausgeliefert()[self.SCHLUESSEL], self.AB)
        m = {"platforms": plattformschalter.mischen({}, PLATTFORMEN_ORDNER)}
        self.assertEqual(m["platforms"][self.SCHLUESSEL], self.AB)
        self.assertIs(kern.zahl_nur_messlauf("2027-01-07T23:59:59+00:00", m), False)
        self.assertIs(kern.zahl_nur_messlauf(self.AB, m), True)

    def test_s1648_c_bekannter_schluessel_die_uebrigen_bleiben_gueltig(self):
        self.assertIn(self.SCHLUESSEL, plattformschalter.SCHLUESSEL)
        ohne = {k: v for k, v in self.ausgeliefert().items() if k != self.SCHLUESSEL}
        erwartet = self.laden(ohne)[0]
        for wert in (self.AB, "unfug", None):
            with self.subTest(wert=wert):
                geladen = self.laden({**ohne, self.SCHLUESSEL: wert})[0]
                geladen.pop(self.SCHLUESSEL)
                self.assertEqual(geladen, erwartet)

    def test_s1648_d_negativ_ungueltiger_wert_gilt_fuer_alle(self):
        for wert in (None, "", "   ", "unfug", "2027-13-01", True, False, 0, 1, 1.5, [], {}, [self.AB], {"ein": False}):
            with self.subTest(wert=wert):
                m = {"platforms": self.laden({self.SCHLUESSEL: wert})[1]}
                self.assertIs(kern.zahl_nur_messlauf("2000-01-01T00:00:00+00:00", m), True)

    def test_s1648_e_negativ_schluessel_aus_dem_modell_zaehlt_nicht(self):
        fremd = "2000-01-01T00:00:00+00:00"
        self.assertNotIn(self.SCHLUESSEL, self.laden({}, {self.SCHLUESSEL: fremd})[1])
        self.assertEqual(self.laden({self.SCHLUESSEL: self.AB}, {self.SCHLUESSEL: fremd})[1][self.SCHLUESSEL], self.AB)

    def test_s1648_kein_agentenweg_setzt_den_wert(self):
        for name in profile.PLATTFORMEN:
            for f in importlib.import_module(name).WERKZEUGE:
                self.assertNotIn(self.SCHLUESSEL, inspect.signature(f).parameters, f"{name}.{f.werkzeug['name']}")
        self.assertNotIn(self.SCHLUESSEL, (PLATTFORMEN_ORDNER / "cli.py").read_text(encoding="utf-8"))


class FormMitPruefskript(MessTest):
    """S-528: Was die Vorschrift nennen darf."""

    def test_s528_negativ_quelle_und_messender(self):
        self.coaseai_repo()
        story = self.story_entwurf()
        with self.als("a1-po"):
            for quelle, grund in (("coaseai-pytest:fehlschlaege", "messung_quelle_ungueltig"), (f"unittest@{DATEI}:fehlschlaege", "messung_quelle_ungueltig"),
                                  (f"coaseai-pytest@{DATEI}:coverage", "messung_quelle_ungueltig"), ("coaseai-pytest@-k:tests", "auswahl_option"),
                                  (f"coaseai-pytest@{DATEI},{DATEI}:tests", "messung_quelle_ungueltig"), ("coaseai-pytest@src/x.py:tests", "auswahl_ausserhalb")):
                with self.subTest(quelle=quelle):
                    self.nein(backlog.kriterium_setzen(story, "s1", "Zahl", "zahl", messung=form(quelle)), grund)
            self.nein(backlog.kriterium_setzen(story, "s1", "Zahl", "zahl", messung=form(), misst="Gruender"), "messung_nur_plattform")
            self.nein(backlog.kriterium_setzen(story, "s1", "Urteil", "urteil", messung=form()), "messung_nur_zahl")
            self.ok(backlog.kriterium_setzen(story, "s1", "Zahl", "zahl", messung=form(f"coaseai-pytest@{DATEI}::test_x:tests", ">=", 1)))


class PaketAusschluesse(PruefskriptTest):
    """S-530 (RN-5, AS-129): Zweck eines Außenschritts gegen die Bedingungen des Kriteriums."""

    def vorbereiten(self):
        ordner = self.home / "werkstatt" / self.story / "web" / "paket"
        ordner.mkdir(parents=True)
        for name in ("bericht.md", "Geheim.txt"):
            (ordner / name).write_text("Inhalt\n", encoding="utf-8")
        self.paket = f"werkstatt/{self.story}/web/paket"
        kern.konfiguration_setzen(paket_ausschluesse_ab="2020-01-01T00:00:00+00:00")

    def text(self, messbar):
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = ? WHERE eintrag = ?", (messbar, self.story))

    def anlegen(self, paket=None):
        with self.als("a1-po"):
            return aussen.aussenschritt_anlegen("review", self.story, "Prüfung von außen", "Befund", self.paket if paket is None else paket, wirkung="keine")

    def beginnen(self, kennung):
        with self.als(None):
            return aussen.beginnen_mensch("gruender", kennung)

    def test_s530_paket_ohne_ausgeschlossene_datei_traegt_das_feld(self):
        self.text("Muss: x. Paket ohne: [daten/, *.csv] Messung: y.")
        kennung = self.ok(self.anlegen())["id"]
        self.assertEqual(self.letzter("aussen.aussenschritt_anlegen")["daten"]["paket_ausschluesse"], {f"{self.story}:s1": ["*.csv", "daten/"]})
        self.ok(self.beginnen(kennung))

    def test_s530_negativ_ausgeschlossene_datei_beim_anlegen(self):
        for muster in ("geheim.txt", "paket/", "web/paket/*.txt", "*"):
            with self.subTest(muster=muster):
                self.text(f"Muss: x. Paket ohne: [a.txt, {muster}]")
                self.nein(self.anlegen(), "paket_ausgeschlossen")
                self.assertEqual(self.zeilen("aussenschritte"), [])
        self.ok(self.anlegen(paket=""))

    def test_s530_negativ_ordner_ohne_schraegstrich(self):
        for muster in ("paket", "web/paket", "PAK*", "./paket/"):
            with self.subTest(muster=muster):
                self.text(f"Muss: x. Paket ohne: [{muster}]")
                self.nein(self.anlegen(), "paket_ausgeschlossen")
        self.assertTrue(zaehlung._ausgeschlossen("werkstatt/S-1/web/paket/daten/x.csv", "daten"))
        self.assertFalse(zaehlung._ausgeschlossen("werkstatt/S-1/web/paket/daten", "daten/"), "eine Datei dieses Namens ist kein Ordner")
        self.assertFalse(zaehlung._ausgeschlossen("werkstatt/S-1/web/paket/datenblatt.md", "daten"))

    def test_s530_negativ_feature_mit_dem_paket_der_story(self):
        self.text("Muss: x. Paket ohne: [Geheim.txt]")
        with kern.lesen() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (self.story,)).fetchone()["parent"]
            with self.assertRaises(kern.Verweigert) as fehler:
                zaehlung.paket_pruefen(db, feature, "", self.paket, ["bericht.md", "Geheim.txt"])
        self.assertEqual((fehler.exception.grund, fehler.exception.daten["kriterium"]), ("paket_ausgeschlossen", f"{self.story}:s1"))

    def test_s530_ohne_stichtag_oder_aeltere_fassung_ohne_wirkung(self):
        for text in ("Muss: x. Paket ohne: [Geheim.txt]", "Das Paket ohne: Fließtext"):
            self.text(text)
            for ab in ("", "2999-01-01T00:00:00+00:00"):
                with self.subTest(text=text, ab=ab):
                    kern.konfiguration_setzen(paket_ausschluesse_ab=ab)
                    with kern.lesen() as db:
                        self.assertEqual(zaehlung.paket_pruefen(db, self.story, "", self.paket, ["Geheim.txt"]), {})
        kern.konfiguration_setzen(paket_ausschluesse_ab="")
        self.ok(self.beginnen(self.ok(self.anlegen())["id"]))

    def test_s530_negativ_stichtag_ungueltig(self):
        for ab in ("morgen", 1, True):
            with self.subTest(ab=ab):
                kern.konfiguration_setzen(paket_ausschluesse_ab=ab)
                self.nein(self.anlegen(), "konfiguration_ungueltig")

    def test_s530_negativ_vor_dem_beginnen(self):
        kennung = self.ok(self.anlegen())["id"]
        self.text("Muss: x. Paket ohne: [Geheim.txt]")
        self.nein(self.beginnen(kennung), "paket_ausgeschlossen")
        self.assertEqual([z["status"] for z in self.zeilen("aussenschritte")], ["anfrage"])

    def test_s530_negativ_unlesbare_angabe(self):
        for text in ("Paket ohne: a.txt", "Paket ohne: []", "Paket ohne: [a,,b]", "Paket ohne: [../a]", "Paket ohne: [/a]", "Paket ohne: [.]", "Paket ohne: [a//b]", "Paket ohne: [a/./b]"):
            with self.subTest(text=text):
                self.text(text)
                self.nein(self.anlegen(), "paket_ausschluss_unlesbar")

    def test_s530_ohne_angabe_wie_bisher(self):
        self.ok(self.anlegen())
        self.assertNotIn("paket_ausschluesse", self.letzter("aussen.aussenschritt_anlegen")["daten"])


class ZweckUndMessender(PruefskriptTest):
    """S-530 (RN-3, RN-5): Zweck gegen Kriterium, und wer misst steht im Messlauf."""

    def zweck_aendern(self, **werte):
        with kern.transaktion() as db:
            db.execute(f"UPDATE messlauf_zwecke SET {', '.join(f'{k} = ?' for k in werte)}", tuple(werte.values()))

    def test_s530_wer_misst_steht_im_messlauf(self):
        self.schritt()
        erwartet = [{"eintrag": self.story, "schluessel": "s1", "version": 1, "misst": "Plattform", "angestossen_von": "takt"}]
        with self.als("a1-po"):
            self.assertEqual(self.ok(messlauf.messlaeufe(story=self.story))["messlaeufe"][0]["zwecke"], erwartet)
            self.assertEqual(self.ok(messlauf.messlaeufe(messlauf_id="ML-1"))["messlauf"]["zwecke"], erwartet)
        self.assertEqual(self.letzter("messlauf.angefordert")["daten"]["zweck"], {"schluessel": "s1", "version": 1, "misst": "Plattform"})

    def test_s530_negativ_abweichender_zweck_gibt_kein_ergebnis(self):
        self.schritt()
        self.beenden("ML-1")
        gut = self.zeilen("messlauf_zwecke")[0]["vorschrift"]
        for werte in ({"vorschrift": form(wert=5)}, {"misst": "T-UT"}, {"version": 7}, {"schluessel": "s9"}):
            with self.subTest(werte=werte):
                self.zweck_aendern(**werte)
                with kern.lesen() as db:
                    k = zaehlung._formen(db, self.story)[0]
                    self.assertIsNone(zaehlung._messlauf_zaehlen(db, self.story, k, {"coaseAI": COMMIT}, kern.modell())[0])
                self.zweck_aendern(vorschrift=gut, misst="Plattform", version=1, schluessel="s1")
        self.setzen("ML-1", pruefung="coaseai-pytest-3.14")
        with kern.lesen() as db:
            k = zaehlung._formen(db, self.story)[0]
            self.assertEqual(zaehlung._messlauf_zaehlen(db, self.story, k, {"coaseAI": COMMIT}, kern.modell()), (None, "zweck_gegen_kriterium"))
        self.schritt()
        self.assertEqual(self.gemessen(), [])

    def test_s530_negativ_lauf_eines_agenten_setzt_kein_ergebnis(self):
        with kern.transaktion() as db:
            eintrag = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (self.story,)).fetchone())
            with self.als("a1-po"):
                messlauf._anlegen(db, eintrag, "a1-po", "coaseAI", COMMIT, "coaseai-pytest", [DATEI])
        self.beenden("ML-1")
        self.schritt()
        self.assertEqual((self.gemessen(), [z["messlauf"] for z in self.zeilen("messlauf_zwecke")]), ([], ["ML-2"]))

    def test_s530_negativ_zweck_nicht_nach_dem_lauf(self):
        self.schritt()
        self.beenden("ML-1")
        with kern.transaktion() as db, self.assertRaises(kern.Verweigert) as fehler:
            messlauf.zweck_festhalten(db, "ML-1", self.story, {"schluessel": "s2", "version": 1, "messung": form(), "misst": "Plattform"})
        self.assertEqual(fehler.exception.grund, "zweck_zu_spaet")


class ZweiKriterien(PruefskriptTest):
    def vorbereiten(self):
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(self.story, "s2", "Tests da", "zahl", messung=form(f"coaseai-pytest@{DATEI}:tests", ">=", 3)))
        super().vorbereiten()

    def test_s530_eine_messung_fuer_zwei_kriterien(self):
        self.schritt()
        self.assertEqual((len(self.zeilen("messlaeufe")), [z["schluessel"] for z in self.zeilen("messlauf_zwecke")]), (1, ["s1", "s2"]))
        self.beenden("ML-1")
        self.schritt()
        self.assertEqual([(s, st, w) for s, st, w, *_ in self.gemessen()], [("s1", "erfuellt", "0"), ("s2", "erfuellt", "3")])


JUNIT = (b'<testsuites><testsuite><testcase classname="tests.unit.test_modul" name="test_x"/>'
         b'<testcase classname="tests.unit.test_modul" name="test_y"><skipped/></testcase></testsuite></testsuites>')


class JunitZahlen(unittest.TestCase):
    """S-535 (G-38): Das Ergebnis kommt aus der JUnit-XML, und das Auswertungsskript ist gegen feste Testdaten geprüft."""

    def test_s535_zahlen_aus_der_junit(self):
        z = zaehlung.junit_zahlen(JUNIT)
        self.assertEqual([z[k] for k in zaehlung.ZAHLEN], [2, 0, 0, 1])
        self.assertEqual(z["sha256"], hashlib.sha256(JUNIT).hexdigest())
        rot = zaehlung.junit_zahlen(JUNIT.replace(b"<skipped/>", b"<failure/>"))
        self.assertEqual([rot[k] for k in zaehlung.ZAHLEN], [2, 1, 0, 0])

    def test_s535_negativ_unlesbare_junit(self):
        for daten, grund in ((b"", "junit_fehlt"), (b"2 passed", "junit_unlesbar"), (b"\xff\xfe", "junit_unlesbar"),
                             (b'<!DOCTYPE x [<!ENTITY a "b">]>' + JUNIT, "junit_unlesbar"), (JUNIT.replace(b"test_y", b"test_x"), "junit_doppelt")):
            with self.subTest(daten=daten[:20]):
                self.assertEqual(zaehlung.junit_zahlen(daten), {"grund": grund})

    def test_s535_negativ_falsches_auswertungsskript_gibt_keine_zahlen(self):
        echt = zaehlung._auswertung_bytes()
        nie_rot = echt.replace(b'status = "rot"', b'status = "bestanden"')
        self.assertNotEqual(nie_rot, echt)
        for skript in (nie_rot, b"", b"raise SystemError()"):
            with self.subTest(skript=skript[:20]), mock.patch.object(zaehlung, "_auswertung_bytes", return_value=skript):
                self.assertEqual(zaehlung.junit_zahlen(JUNIT), {"grund": "auswertung_probe_falsch"})
        with mock.patch.object(zaehlung, "_auswertung_bytes", side_effect=FileNotFoundError):
            self.assertEqual(zaehlung.junit_zahlen(JUNIT), {"grund": "auswertung_fehlt"})


class JunitImMesslauf(PruefskriptTest):
    """S-535: Der Takt übergibt `junit`, und nur diese Zahlen setzen das Ergebnis."""

    def messen(self, junit, ergebnis="gruen", grund="", befund=None):
        self.schritt()
        lauf = {"ergebnis": ergebnis, "grund": grund, "ausgabe": "", "dauer_ms": 1, "befund": befund or {}, "junit": junit}
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=lauf) as pruefen, \
                mock.patch.object(messlauf, "modell_des_commits", side_effect=lambda produkt, commit, m: m), self.als(None):
            messlauf.ausfuehren("ML-1")
        self.assertTrue(pruefen.call_args.kwargs["junit"])
        self.assertNotIn("neue_faelle", pruefen.call_args.kwargs, "S-528: genau die Vorschrift, keine ergänzten Testdateien")
        self.schritt()

    def test_s535_ergebnis_aus_der_junit(self):
        self.messen(JUNIT)
        self.assertEqual(self.gemessen(), [("s1", "erfuellt", "0", "zaehlung", "ML-1", COMMIT)])

    def test_s535_negativ_ausgabe_allein_setzt_nichts(self):
        self.messen(b"", befund={"tests": 3, "fehlschlaege": 0, "fehler": 0, "uebersprungen": 0})
        self.assertEqual(self.gemessen(), [])

    def test_s535_plattformfehler_ist_kein_urteil_und_wird_begrenzt_wiederholt(self):
        self.messen(b"")
        self.assertEqual([(z["zustand"], z["grund"]) for z in self.zeilen("messlaeufe")], [("fehler", "junit_fehlt"), ("angefordert", "")])
        self.assertIn("junit_fehlt", messlauf.OHNE_ERGEBNIS)
        self.setzen("ML-2", zustand="fehler", grund="junit_nicht_abgelegt")
        self.schritt()
        self.setzen("ML-3", zustand="fehler", grund="auswertung_fehlt")
        self.schritt()
        self.assertEqual((len(self.zeilen("messlaeufe")), self.gemessen()), (zaehlung.MESSLAUF_VERSUCHE, []))

    def test_s535_widerspruch_der_auswertung_ist_kein_urteil(self):
        with mock.patch.object(zaehlung, "junit_zahlen", return_value={"grund": "junit_auswertung_abweichend"}):
            self.messen(JUNIT)
        self.assertEqual([(z["zustand"], z["grund"]) for z in self.zeilen("messlaeufe")], [("fehler", "junit_auswertung_abweichend"), ("angefordert", "")])

    def test_s535_negativ_roter_abbruch_bleibt_ein_urteil(self):
        self.messen(b"", "rot", "exit 2")
        self.assertEqual([(z["zustand"], z["grund"]) for z in self.zeilen("messlaeufe")], [("rot", "exit 2")])

    def test_s535_negativ_junit_gegen_lauf(self):
        self.messen(JUNIT, "rot", "exit 1")
        self.assertEqual(self.gemessen(), [])


class JunitArgument(MessTest):
    """S-535: `--junitxml` steht nur am Messlauf zu einem Kriterium und liegt im Platz des Laufs, nicht im Baum."""

    laufen = test_messlauf.Teilmessung.laufen

    def setUp(self):
        super().setUp()
        repo, _, _ = self.coaseai_repo()
        self.commit = self.committen(repo, {"README.md": "coaseAI\n", DATEI: "def test_x():\n    assert True\n"}, "Start")

    def messen(self, junit, schreiben, auswahl=(DATEI,)):
        argv = []

        def stub(art, befehl, baum, platz, zeitlimit, lesbar=()):
            argv.extend(befehl)
            (platz.parent / f"{platz.name}.ausgabe").write_text("2 passed in 0.1s\n", encoding="utf-8")
            if schreiben and "--junitxml" in befehl:
                ziel = Path(befehl[befehl.index("--junitxml") + 1])
                self.assertEqual(ziel, platz / prueflauf.JUNIT_DATEI)
                ziel.write_bytes(JUNIT)
            return "gruen", "", "2 passed in 0.1s"
        a, b, c, d, _ = self.laufen("", "gruen", [])
        with a, b, c, d, mock.patch.object(prueflauf, "_laufen", side_effect=stub):
            lauf = prueflauf.commit_pruefen("coaseai-pytest", "coaseAI", self.commit, kern.modell(), list(auswahl), **({"junit": True} if junit else {}))
        return argv, lauf

    def test_s535_argument_und_inhalt(self):
        argv, lauf = self.messen(True, True)
        self.assertEqual((argv[-2], lauf["junit"]), ("--junitxml", JUNIT))

    def test_s528_geaenderte_testdatei_ergaenzt_die_auswahl_nicht(self):
        with mock.patch.object(prueflauf, "neu_in_umsetzung", return_value=[DATEI, "tests/unit/test_neu.py"]):
            argv, lauf = self.messen(True, True, [f"{DATEI}::test_x"])
        self.assertIn(f"{DATEI}::test_x", argv)
        self.assertFalse({DATEI, "tests/unit/test_neu.py"} & set(argv))
        self.assertNotIn("neu_mitgelaufen", lauf["befund"])

    def test_s535_negativ_ohne_schalter_oder_datei(self):
        argv, lauf = self.messen(False, True)
        self.assertNotIn("--junitxml", argv)
        self.assertNotIn("junit", lauf)
        self.assertEqual(self.messen(True, False)[1]["junit"], b"")


def messregeln():
    pfad = Path(__file__).resolve().parents[2] / "operator" / "werkzeuge" / "messregeln.py"
    spec = importlib.util.spec_from_file_location("messregeln_s532", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class JunitAmMesslauf(PruefskriptTest):
    """S-532 (M-1-Rest, MP-d): Die JUnit-XML ist an Messlauf und Commit gebunden."""

    LISTE = "tests/unit/test_modul.py::test_x\n"

    def vorbereiten(self):
        self.repo = self.home / "produkte" / "coaseAI"
        self.commit = self.committen(self.repo, {DATEI: "def test_x():\n    pass\n"}, "Start")
        self.berichten_am(self.commit)
        self.messung = self.home / "messung.jsonl"
        self.mr = messregeln()

    def messen(self, daten=JUNIT):
        self.schritt()
        lauf = {"ergebnis": "gruen", "grund": "", "ausgabe": "", "dauer_ms": 1, "befund": {}, "junit": daten}
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=lauf), \
                mock.patch.object(messlauf, "modell_des_commits", side_effect=lambda produkt, commit, m: m), self.als(None):
            messlauf.ausfuehren("ML-1")

    def festhalten(self, junit=JUNIT, kennung="ML-1", datenbank=None):
        return self.mr.festhalten_aus_messlauf(self.messung, self.repo, "k1", junit, self.LISTE, datenbank or kern.db_pfad(), kennung)

    def verweigert(self, grund, **mehr):
        with self.assertRaises(self.mr.MessregelFehler) as fehler:
            self.festhalten(**mehr)
        self.assertEqual(str(fehler.exception), grund)
        self.assertFalse(self.messung.exists() and self.messung.read_text().strip())

    def test_s532_junit_am_messlauf_und_in_der_kette(self):
        self.messen()
        sha = hashlib.sha256(JUNIT).hexdigest()
        self.assertEqual([tuple(z.values()) for z in self.zeilen("messlauf_junit")], [("ML-1", self.commit, sha)])
        self.assertEqual((kern.laufzeit() / "messlauf_junit" / "ML-1.xml").read_bytes(), JUNIT)
        self.assertEqual(self.letzter("messlauf.ende")["daten"]["junit_sha256"], sha)
        zeile = self.festhalten()
        self.assertEqual((zeile["commit"], zeile["sha256_junit"], zeile["ergebnis"]), (self.commit, sha, "erfuellt"))

    def test_s532_kommandozeile_und_herkunft_der_zeile(self):
        self.messen()
        gemeinsam = self.gemeinsam()
        with mock.patch("sys.stdout"), mock.patch("sys.stderr"):
            self.assertEqual(self.mr.main(["festhalten", *gemeinsam]), 1)
            self.assertFalse(self.messung.exists() and self.messung.read_text().strip(), "festhalten ohne Messlauf schreibt nichts")
            weg = ["festhalten-aus-messlauf", *gemeinsam, "--datenbank", str(kern.db_pfad()), "--messlauf"]
            self.assertEqual(self.mr.main([*weg, "ML-9"]), 1)
            self.assertEqual(self.mr.main([*weg, "ML-1"]), 0)
            self.assertEqual(self.mr.main(["festhalten-aus-messlauf", *gemeinsam, "--messlauf", "ML-1"]), 0, "ohne --datenbank: die der Firma")
        self.assertEqual([z.get("messlauf") for z in self.mr.lesen(self.messung) if z["art"] == "messung"], ["ML-1", "ML-1"])
        self.assertEqual(self.mr.gueltige(self.messung, self.repo, True)["k1"]["messlauf"], "ML-1")
        self.assertEqual(self.mr.endstand_pruefen(self.messung, self.repo, ["k1"], True), [])

    def gemeinsam(self):
        """Die Argumente, die `festhalten` und `festhalten-aus-messlauf` teilen, mit JUnit-XML und Liste unter COASE_HOME."""
        junit, liste = self.home / "j.xml", self.home / "liste.txt"
        junit.write_bytes(JUNIT)
        liste.write_text(self.LISTE, encoding="utf-8")
        return ["--messungen", str(self.messung), "--repo", str(self.repo), "--kriterium", "k1", "--junit", str(junit), "--liste", str(liste)]

    def test_s532_negativ_befehl_festhalten_verweigert(self):
        self.messen()
        fehler = io.StringIO()
        with mock.patch("sys.stdout"), mock.patch("sys.stderr", fehler):
            self.assertEqual(self.mr.main(["festhalten", *self.gemeinsam()]), 1)
        self.assertEqual(fehler.getvalue(), "REFUSED festhalten_ohne_messlauf\n")
        self.assertFalse(self.messung.exists())

    def test_s532_negativ_kopie_der_firmendatenbank(self):
        self.messen()
        kopie = self.home / "kopie" / "firma.sqlite"
        kopie.parent.mkdir()
        with contextlib.closing(sqlite3.connect(kern.db_pfad())) as quelle, contextlib.closing(sqlite3.connect(kopie)) as ziel:
            quelle.backup(ziel)
            ziel.execute("PRAGMA journal_mode=DELETE")
        self.assertEqual(self.mr.messlauf_beleg(kopie, "ML-1"), self.mr.messlauf_beleg(kern.db_pfad(), "ML-1"), "die Kopie trägt dieselben Zeilen")
        self.verweigert("datenbank_nicht_der_firma", datenbank=kopie)
        with mock.patch.object(self.mr, "messlauf_beleg") as lesen:
            self.verweigert("datenbank_nicht_der_firma", datenbank=kopie)
        lesen.assert_not_called()
        fehler = io.StringIO()
        with mock.patch("sys.stdout"), mock.patch("sys.stderr", fehler):
            self.assertEqual(self.mr.main(["festhalten-aus-messlauf", *self.gemeinsam(), "--datenbank", str(kopie), "--messlauf", "ML-1"]), 1)
        self.assertEqual(fehler.getvalue(), "REFUSED datenbank_nicht_der_firma\n")
        self.assertFalse(self.messung.exists() and self.messung.read_text().strip())

    def test_s532_negativ_ohne_coase_home(self):
        self.messen()
        firma = kern.db_pfad()
        gemeinsam = self.gemeinsam()
        for wert in (None, ""):
            with self.subTest(wert=wert), mock.patch.dict(os.environ):
                if wert is None:
                    del os.environ["COASE_HOME"]
                else:
                    os.environ["COASE_HOME"] = wert
                self.verweigert("coase_home_fehlt", datenbank=firma)
                fehler = io.StringIO()
                with mock.patch("sys.stdout"), mock.patch("sys.stderr", fehler):
                    self.assertEqual(self.mr.main(["festhalten-aus-messlauf", *gemeinsam, "--messlauf", "ML-1"]), 1)
                self.assertEqual(fehler.getvalue(), "REFUSED coase_home_fehlt\n")
        self.assertFalse(self.messung.exists() and self.messung.read_text().strip())

    def test_s532_negativ_firmendatenbank_fehlt(self):
        """`datenbank_unlesbar` am Firmenweg: COASE_HOME zeigt auf einen Ordner ohne laufzeit/firma.sqlite. Direkt aufgerufen, weil der Helfer
        `festhalten` für None `kern.db_pfad()` einsetzt."""
        self.messen()
        leer = self.home / "leer"
        leer.mkdir()
        with mock.patch.dict(os.environ, {"COASE_HOME": str(leer)}), self.assertRaises(self.mr.MessregelFehler) as fehler:
            self.mr.festhalten_aus_messlauf(self.messung, self.repo, "k1", JUNIT, self.LISTE, None, "ML-1")
        self.assertEqual(str(fehler.exception), "datenbank_unlesbar")
        self.assertFalse((leer / "laufzeit" / "firma.sqlite").exists(), "nur lesend: keine Datei angelegt")
        self.assertFalse(self.messung.exists() and self.messung.read_text().strip())

    def test_s532_k1_ohne_messlauf_haelt_k14_auch_mit_nur_messlauf(self):
        self.messen()
        self.mr.festhalten_aus_messlauf(self.messung, self.repo, "k14", JUNIT, self.LISTE, kern.db_pfad(), "ML-1")
        self.assertEqual(self.mr.endstand_pruefen(self.messung, self.repo, ["k14"], True), [])
        self.mr.festhalten(self.messung, self.repo, "k1", JUNIT, "tests/unit/test_modul.py::test_fehlt\n")
        for nur_messlauf in (False, True):
            self.assertEqual(self.mr.endstand_pruefen(self.messung, self.repo, ["k14"], nur_messlauf), ["nicht_erfuellt:k14"])
        weg = ["endstand", "--messungen", str(self.messung), "--repo", str(self.repo), "--kriterien", "k14", "--nur-messlauf"]
        with mock.patch("sys.stdout") as ausgabe:
            self.assertEqual(self.mr.main(weg), 1)
        self.assertIn("nicht_erfuellt:k14", "".join(c.args[0] for c in ausgabe.write.call_args_list))

    def test_s532_negativ_unstimmige_herkunft(self):
        self.messen()
        zeile = self.festhalten()
        for wert in ("", "M-1", 1, None):
            with self.subTest(wert=wert):
                self.messung.write_text(json.dumps({**zeile, "messlauf": wert}) + "\n", encoding="utf-8")
                with self.assertRaises(self.mr.MessregelFehler):
                    self.mr.lesen(self.messung)

    def test_s532_negativ_junit_ohne_messlauf(self):
        self.verweigert("messlauf_ohne_junit:ML-1")
        self.messen()
        self.verweigert("junit_nicht_aus_messlauf", junit=JUNIT.replace(b"<skipped/>", b""))
        self.verweigert("messlauf_ohne_junit:ML-9", kennung="ML-9")
        self.verweigert("datenbank_nicht_der_firma", datenbank=self.home / "fehlt.sqlite")
        self.setzen("ML-1", ursprung="ML-0")
        self.verweigert("messlauf_ohne_junit:ML-1")

    def test_s532_negativ_junit_an_anderem_commit(self):
        self.messen()
        self.committen(self.repo, {"README.md": "neu\n"})
        self.verweigert("junit_commit_abweichend")

    def test_s532_negativ_nicht_abgelegt_heisst_kein_ergebnis(self):
        # S-814: Auch ohne echte Datei legt die Plattform eine Ersatzdatei an; "kein Ergebnis" gilt, wenn gar keine Datei entsteht.
        with mock.patch.object(messlauf, "junit_ablegen", return_value=False), mock.patch.object(messlauf, "ersatz_junit_ablegen", return_value=""):
            self.messen()
        self.schritt()
        self.assertEqual((self.zeilen("messlauf_junit"), self.gemessen()), ([], []))


class Fremdpruefung(PruefskriptTest):
    """S-535: Der Messlauf der Plattform nimmt nur das fremdgeprüfte Skript, sobald der Gründer die Prüfsumme setzt."""

    messen = JunitImMesslauf.messen

    def setzen_wert(self, **mehr):
        sha = hashlib.sha256(zaehlung._auswertung_bytes()).hexdigest()
        kern.konfiguration_setzen(**{zaehlung.FREMDPRUEFUNG: {"sha256": sha, "ersteller": "team-a", "geprueft_von": "team-b", **mehr}})

    def test_s535_fremdgeprueftes_skript_setzt_das_ergebnis(self):
        self.setzen_wert()
        self.messen(JUNIT)
        self.assertEqual([z[1] for z in self.gemessen()], ["erfuellt"])

    def test_s535_negativ_nicht_fremdgeprueft(self):
        for mehr, grund in (({"sha256": "0" * 64}, "auswertung_ungeprueft"), ({"geprueft_von": "team-a"}, "fremdpruefung_ungueltig"),
                            ({"geprueft_von": " "}, "fremdpruefung_ungueltig"), ({"mehr": "x"}, "fremdpruefung_ungueltig")):
            with self.subTest(mehr=mehr):
                self.setzen_wert(**mehr)
                self.assertEqual(zaehlung.junit_zahlen(JUNIT), {"grund": grund})
        self.messen(JUNIT)
        self.assertEqual(self.gemessen(), [])
        self.assertEqual([(z["zustand"], z["grund"]) for z in self.zeilen("messlaeufe")], [("fehler", "fremdpruefung_ungueltig"), ("angefordert", "")])


class MessregelnAmStand(PruefskriptTest):
    """S-477 (M-6, M-7) und S-532 (Schalter streng, nur die Datenbank dieser Firma): über die Funktion hinter `./firma messregeln pruefen`."""

    LISTE = JunitAmMesslauf.LISTE
    vorbereiten, messen, festhalten = JunitAmMesslauf.vorbereiten, JunitAmMesslauf.messen, JunitAmMesslauf.festhalten

    def zeit(self, minute):
        return f"2026-12-01T10:{minute:02d}:00+00:00"

    def ziel_mit(self, *schluessel):
        """Das Ziel der Story mit genau diesen Kriterien, ihre Story ist abgenommen, Minute 10."""
        with kern.transaktion() as db:
            ziel = db.execute("WITH RECURSIVE o(id, parent, ebene) AS (SELECT id, parent, ebene FROM eintraege WHERE id = ? UNION ALL "
                              "SELECT e.id, e.parent, e.ebene FROM eintraege e JOIN o ON e.id = o.parent) SELECT id FROM o WHERE ebene = 'ziel'", (self.story,)).fetchone()["id"]
            db.execute("DELETE FROM kriterien WHERE eintrag = ?", (ziel,))
            for k in schluessel:
                db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts) VALUES (?, ?, 1, 'x', 'urteil', 'x', 't')", (ziel, k))
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (self.story,))
        return ziel

    def schritte(self, ziel, *zeilen):
        with kern.transaktion() as db:
            for nr, (k, von, bis, status) in enumerate(zeilen, 1):
                db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt, wirkung, "
                           "kriterium, entschieden) VALUES (?, 'messung', ?, 'z', 'e', 'gruender', '', '[]', '', ?, 'planung', ?, 'keine', ?, ?)",
                           (f"AS-9{nr}", ziel, status, self.zeit(von), f"{ziel}:{k}", self.zeit(bis)))

    def pruefen(self, ziel, wellen, abgenommen=10, agent=None, **mehr):
        kette = [{"art": "backlog.abnehmen", "ergebnis": "DECIDED", "ts": self.zeit(abgenommen), "daten": {"id": self.story}}]
        with mock.patch.object(kern, "nachweise_lesen", return_value=kette), self.als(agent):
            return zaehlung.messregeln_pruefen_mensch("gruender", ziel, wellen, **mehr)

    def test_s477_m6_aus_dem_stand_der_plattform(self):
        ziel = self.ziel_mit("k1", "k2")
        self.schritte(ziel, ("k2", 11, 12, "abgelehnt"), ("k2", 13, 14, "abgeschlossen"), ("k1", 15, 16, "abgeschlossen"))
        self.assertEqual(self.ok(self.pruefen(ziel, "k2;k1"))["m6"], {"ergebnis": "erfuellt", "grund": []})

    def test_s477_negativ_m6_begonnen_und_abgelehnt(self):
        ziel = self.ziel_mit("k1")
        self.schritte(ziel, ("k1", 11, 12, "abgelehnt"), ("k1", 13, 14, "abgeschlossen"))
        self.assertEqual(self.ok(self.pruefen(ziel, "k1"))["ergebnis"], "erfuellt", "nie begonnen: keine Messung")
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET begonnen = ? WHERE id = 'AS-91'", (self.zeit(11),))
        daten = self.ok(self.pruefen(ziel, "k1"))
        self.assertEqual((daten["m6"]["grund"], daten["ergebnis"]), (["mehrfach_gemessen:k1"], "nicht_erfuellt"))

    def test_s477_negativ_m6(self):
        ziel = self.ziel_mit("k1", "k2")
        self.schritte(ziel, ("k2", 13, 15, "abgeschlossen"), ("k1", 14, 16, "abgeschlossen"))
        for wellen, abgenommen, grund in (("k2;k1", 10, ["welle_zu_frueh:k1"]), ("k1,k2", 10, []), ("k1,k2", 14, ["vor_abnahme_der_stories:k1", "vor_abnahme_der_stories:k2"]),
                                          ("k2", 10, ["welle_fehlt:k1"])):
            with self.subTest(wellen=wellen, abgenommen=abgenommen):
                daten = self.ok(self.pruefen(ziel, wellen, abgenommen))
                self.assertEqual(daten["m6"]["grund"], grund)
                self.assertEqual(daten["ergebnis"], "nicht_erfuellt" if grund else "erfuellt")

    def test_s477_m7_k14_nur_mit_k1(self):
        ziel = self.ziel_mit("k1", "k14")
        self.schritte(ziel, ("k1", 11, 12, "abgeschlossen"), ("k14", 13, 14, "abgeschlossen"))
        with kern.transaktion() as db:
            for nr, (k, status) in enumerate((("k1", "nicht_erfuellt"), ("k14", "erfuellt"))):
                db.execute("INSERT INTO kriterium_ergebnisse (id, eintrag, schluessel, version, status, quelle, beleg, von, ts) VALUES (?, ?, ?, 1, ?, 'messung', 'b', 'x', 't')",
                           (f"KE-9{nr}", ziel, k, status))
        daten = self.ok(self.pruefen(ziel, "k1;k14"))
        self.assertEqual((daten["m7"], daten["ergebnis"]), ({"k14": "nicht_erfuellt", "eingetragen": "erfuellt", "grund": ["k1_fehlt"]}, "nicht_erfuellt"))
        with kern.transaktion() as db:
            db.execute("UPDATE kriterium_ergebnisse SET status = 'erfuellt' WHERE eintrag = ?", (ziel,))
        self.assertEqual(self.ok(self.pruefen(ziel, "k1;k14"))["ergebnis"], "erfuellt")

    def test_s477_negativ_m7_k1_ohne_gueltiges_ergebnis(self):
        ziel = self.ziel_mit("k1", "k14")
        self.schritte(ziel, ("k1", 11, 12, "abgeschlossen"), ("k14", 13, 14, "abgeschlossen"))

        def eintragen(nr, k):
            with kern.transaktion() as db:
                db.execute("INSERT INTO kriterium_ergebnisse (id, eintrag, schluessel, version, status, quelle, beleg, von, ts) "
                           "VALUES (?, ?, ?, 1, 'erfuellt', 'messung', 'b', 'x', 't')", (f"KE-9{nr}", ziel, k))

        def grund():
            daten = self.ok(self.pruefen(ziel, "k1;k14"))
            self.assertEqual(daten["ergebnis"], "nicht_erfuellt")
            return daten["m7"]["grund"]

        eintragen(0, "k14")
        self.assertEqual(grund(), ["ergebnis_ungueltig:k1"], "k1 offen")
        eintragen(1, "k1")
        self.assertEqual(self.ok(self.pruefen(ziel, "k1;k14"))["ergebnis"], "erfuellt")
        with kern.transaktion() as db:
            ergebnisse.veraltet_setzen(db, "KE-91", "F-9", "")
        self.assertEqual(grund(), ["ergebnis_ungueltig:k1"], "k1 veraltet")

    def test_s535_negativ_ungeprueftes_skript_laeuft_auch_hier_nicht(self):
        ziel = self.ziel_mit("k1")
        kern.konfiguration_setzen(**{zaehlung.FREMDPRUEFUNG: {"sha256": "0" * 64, "ersteller": "team-a", "geprueft_von": "team-b"}})
        with mock.patch("importlib.util.spec_from_file_location") as laden:
            self.nein(self.pruefen(ziel, "k1"), "auswertung_ungeprueft")
        laden.assert_not_called()

    def test_s532_endstand_nur_mit_beleg_dieser_firma(self):
        self.messen()
        ziel = self.ziel_mit("k1")
        self.schritte(ziel, ("k1", 11, 12, "abgeschlossen"))
        mehr = {"messungen": str(self.messung), "repo": str(self.repo)}
        with mock.patch("sys.stdout"):
            self.mr.festhalten(self.messung, self.repo, "k1", JUNIT, self.LISTE)
        self.assertEqual(self.ok(self.pruefen(ziel, "k1", **mehr))["endstand"], ["messung_fehlt:k1"], "ohne Messlauf zählt die Zeile nicht")
        self.festhalten()
        self.assertEqual(self.ok(self.pruefen(ziel, "k1", **mehr))["endstand"], [])
        with kern.transaktion() as db:
            db.execute("UPDATE messlauf_junit SET sha256 = ?", ("0" * 64,))
        self.assertEqual(self.ok(self.pruefen(ziel, "k1", **mehr))["endstand"], ["beleg_abweichend:k1"], "eine fremde Datenbank ergäbe dieselbe Zeile")

    def test_s477_negativ_nur_der_gruender_im_terminal(self):
        ziel = self.ziel_mit("k1")
        for agent in ("stabs-agent", "unternehmensarchitekt", "a1-po"):
            with self.subTest(agent=agent):
                self.assertEqual(self.pruefen(ziel, "k1", agent=agent)["status"], "REFUSED")
        with mock.patch.object(kern, "architekt_auftrag", return_value={"art": "chat"}):
            with self.als(None):
                self.nein(zaehlung.messregeln_pruefen_mensch("gruender", ziel, "k1"), "nur_gruender_terminal")

    def test_s477_negativ_eingaben(self):
        ziel = self.ziel_mit("k1")
        for wellen, mehr, grund in (("", {}, "pflichtfeld_leer:wellen"), ("k1;;k2", {}, "wellen_ungueltig"), ("k1", {"repo": "x"}, "messungen_und_repo"),
                                    ("k1", {"messungen": "x", "repo": str(self.home / "fehlt")}, "messungen_unlesbar")):
            with self.subTest(wellen=wellen, mehr=mehr):
                self.nein(self.pruefen(ziel, wellen, **mehr), grund)
        self.nein(self.pruefen(self.story, "k1"), "ziel_unbekannt")


class MessbefehlImPlanHash(PruefskriptTest):
    """S-531 (RN-12): sha256 von Messbefehl und Skript stehen im Plan-Hash."""

    def vorbereiten(self):
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(self.story, "s2", "Urteil", "urteil"))
        self.p = self.planung_von(self.story)["id"]

    def stand(self):
        with self.als("a1-po"):
            stand = self.ok(planung.planung_lesen(self.p))["plan_hash"]
        return stand["sha256"], {k["schluessel"]: k["sha256"] for k in stand["messbefehle"] if k["eintrag"] == self.story}

    def modell_aendern(self, kennung, **felder):
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        next(e for e in m["platforms"]["pruefungen"] if e["id"] == kennung).update(felder)
        kern.modell_pfad().write_text(json.dumps(m), encoding="utf-8")

    def nur_s1_anders(self, vorher):
        nachher = self.stand()
        self.assertNotEqual(nachher[0], vorher[0])
        self.assertEqual([k for k in vorher[1] if nachher[1][k] != vorher[1][k]], ["s1"])

    def test_s531_geaenderter_messbefehl_aendert_den_plan_hash(self):
        vorher = self.stand()
        self.assertEqual(self.stand(), vorher)
        self.modell_aendern("coaseai-pytest", befehl=["python3", "-m", "pytest", "tests/unit", "-x"])
        self.nur_s1_anders(vorher)

    def test_s531_geaenderte_vorschrift_aendert_den_plan_hash(self):
        vorher = self.stand()
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(self.story, "s1", "kein Fehlschlag", "zahl", messung=form(f"coaseai-pytest@{DATEI}::test_x:fehlschlaege")))
        self.nur_s1_anders(vorher)

    def test_s531_geaendertes_skript_aendert_den_plan_hash(self):
        vorher = self.stand()
        for skript in ({"pfad": planung.AUSWERTUNGSSKRIPT, "sha256": "0" * 64}, {}):
            with self.subTest(skript=skript), mock.patch.object(planung, "_auswertungsskript", return_value=skript):
                self.nur_s1_anders(vorher)
        self.assertEqual(self.stand(), vorher)

    def test_s531_negativ_fremde_pruefung_und_zeitlimit_aendern_nichts(self):
        vorher = self.stand()
        self.modell_aendern("coaseai-pytest-3.14", befehl=["python3", "-m", "pytest", "tests/contract"])
        self.modell_aendern("coaseai-pytest", zeitlimit_s=599)
        self.assertEqual(self.stand(), vorher)

    def test_s531_negativ_kriterium_ohne_pruefskript_traegt_kein_skript(self):
        bestand = {"messbar": "m", "pruefart": "zahl", "pruefung": "", "messung": "", "misst": "", "ort": ""}
        self.assertEqual(planung._messbefehl(bestand, {}), bestand, "Hash des Bestands unverändert")


class BefehlGegenPlan(PruefskriptTest):
    def test_s531_negativ_befehl_aus_dem_commit_setzt_kein_ergebnis(self):
        self.schritt()
        self.beenden("ML-1", befund=zahlen(pruefung_aus_commit=True, befehl_abweichend=True))
        self.schritt()
        self.assertEqual(self.gemessen(), [])

    def meldungen(self):
        return [z["inhalt"] for z in self.zeilen("nachrichten") if z["von"] == "takt" and z["an"] == "a1-po" and "setzt kein Ergebnis" in (z["inhalt"] or "")]

    def test_s531_meldung_bei_anderem_befehl_nur_am_commit_nennt_den_neuen_commit(self):
        self.planantrag()
        self.schritt()
        self.beenden("ML-1", befund=zahlen(pruefung_aus_commit=True, befehl_abweichend=True))
        self.schritt()
        text, = self.meldungen()
        self.assertIn("an einem neuen Commit mit der laufenden Definition", text)
        self.assertIn("Ändert die Story diese Prüfdefinition selbst", text)
        self.assertIn("eine neue Fassung mit derselben Prüfung bleibt ohne Ergebnis", text)
        self.assertIn("die Änderung der Prüfdefinition aus der Story nehmen oder mit `kriterium_aendern_beantragen` eine Fassung mit einer anderen Prüfung", text)
        self.assertNotIn("festgehalten", text)
        self.berichten_am("d" * 40)
        self.schritt()
        self.beenden("ML-2")
        self.schritt()
        self.assertEqual([(s, st, c) for s, st, _, _, _, c in self.gemessen()], [("s1", "erfuellt", "d" * 40)])

    def test_s531_neue_fassung_mit_derselben_pruefung_bleibt_ohne_ergebnis(self):
        """Der Grund liegt am Commit, nicht an der Fassung: Was die Meldung als unwirksam nennt, wirkt auch nicht."""
        self.planantrag()
        self.schritt()
        abweichend = zahlen(pruefung_aus_commit=True, befehl_abweichend=True)
        self.beenden("ML-1", befund=abweichend)
        self.schritt()
        self.assertEqual(self.gemessen(), [])
        with self.als("a1-po"):
            antrag = self.ok(backlog.kriterium_aendern_beantragen(self.story, "s1", "kein Fehlschlag, je Lauf", "zahl", "Der Bezug fehlte", messung=form()))
        for agent in ("einheit-a-po", "qs-pruefer-1"):
            with self.als(agent):
                daten = self.ok(backlog.kriterium_zustimmen(antrag["id"]))
        self.assertEqual((daten["status"], daten["version"]), ("angenommen", 2))
        self.berichten_am("d" * 40)
        self.schritt()
        self.assertEqual([(z["messlauf"], z["version"]) for z in self.zeilen("messlauf_zwecke")], [("ML-1", 1), ("ML-2", 2)])
        self.beenden("ML-2", befund=abweichend)
        self.schritt()
        self.assertEqual((self.gemessen(), [z["id"] for z in self.zeilen("messlaeufe")]), ([], ["ML-1", "ML-2"]))
        with kern.lesen() as db:
            for kennung in ("ML-1", "ML-2"):
                lauf = db.execute("SELECT * FROM messlaeufe WHERE id = ?", (kennung,)).fetchone()
                self.assertEqual(zaehlung._messlauf_zahl(lauf, "fehlschlaege"), (None, "befehl_gegen_plan"))
        text = self.meldungen()[-1]
        self.assertIn("Fassung 2", text)
        self.assertIn("eine neue Fassung mit derselben Prüfung bleibt ohne Ergebnis", text)
        self.beenden("ML-2")  # Gegenprobe: Nur die Abweichung am Commit hielt das Ergebnis der neuen Fassung auf
        self.schritt()
        self.assertEqual([(s, st, c) for s, st, _, _, _, c in self.gemessen()], [("s1", "erfuellt", "d" * 40)])

    def test_s531_meldung_bei_befehl_gegen_den_planantrag_nennt_den_kriterienantrag(self):
        self.planantrag()
        self.modell_aendern(befehl=["python3", "-m", "pytest", "tests/unit", "-x"])
        self.schritt()
        text, = self.meldungen()
        self.assertIn("andere als festgehalten", text)
        self.assertIn("`zurueckgeben`, danach `kriterium_aendern_beantragen`", text)

    def messen(self, **felder):
        self.schritt()
        laufend = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        next(e for e in laufend["platforms"]["pruefungen"] if e["id"] == "coaseai-pytest").update(felder)
        lauf = {"ergebnis": "gruen", "grund": "", "ausgabe": "", "dauer_ms": 1, "befund": {}, "junit": JUNIT}
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=lauf), \
                mock.patch.object(messlauf, "modell_des_commits", side_effect=lambda produkt, commit, m: {**m, "platforms": laufend["platforms"]}), self.als(None):
            messlauf.ausfuehren("ML-1")
        self.schritt()

    def test_s531_anderes_zeitlimit_im_commit_setzt_das_ergebnis(self):
        self.messen(zeitlimit_s=599)
        self.assertTrue(json.loads(self.zeilen("messlaeufe")[0]["befund"])["pruefung_aus_commit"])
        self.assertEqual([(s, st) for s, st, *_ in self.gemessen()], [("s1", "erfuellt")])

    def test_s531_negativ_anderer_befehl_im_commit(self):
        self.messen(befehl=["python3", "-m", "pytest", "tests/unit", "-x"])
        self.assertEqual(self.gemessen(), [])

    def planantrag(self):
        """Hält den Messbefehl wie der Planantrag fest, ohne den Weg der Planung."""
        p = self.planung_von(self.story)["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET freigabe = 'A-900' WHERE id = ?", (p,))
            planung.messbefehle_festhalten(db, p, "A-900")

    def modell_aendern(self, **felder):
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        next(e for e in m["platforms"]["pruefungen"] if e["id"] == "coaseai-pytest").update(felder)
        kern.modell_pfad().write_text(json.dumps(m), encoding="utf-8")

    def test_s531_befehl_wie_im_planantrag(self):
        self.planantrag()
        self.assertEqual([(z["schluessel"], z["version"]) for z in self.zeilen("plan_messbefehle")], [("s1", 1)])
        self.modell_aendern(zeitlimit_s=599)
        self.schritt()
        self.beenden("ML-1")
        self.schritt()
        self.assertEqual([(s, st) for s, st, *_ in self.gemessen()], [("s1", "erfuellt")])

    def test_s531_neue_fassung_ist_an_den_befehl_beim_annehmen_gebunden(self):
        self.planantrag()
        with self.als("a1-po"):
            antrag = self.ok(backlog.kriterium_aendern_beantragen(self.story, "s1", "kein Fehlschlag, je Lauf", "zahl", "Der Bezug fehlte", messung=form()))
        self.assertEqual(antrag["art"], "schaerfen")
        for agent in ("einheit-a-po", "qs-pruefer-1"):  # die zweite Zustimmung wendet an (`backlog._antrag_anwenden`)
            with self.als(agent):
                daten = self.ok(backlog.kriterium_zustimmen(antrag["id"]))
        self.assertEqual((daten["status"], daten["version"]), ("angenommen", 2))
        self.assertIn(("s1", 2), [(z["schluessel"], z["version"]) for z in self.zeilen("plan_messbefehle")])
        with kern.lesen() as db:
            k = zaehlung._formen(db, self.story)[0]
            self.assertFalse(planung.messbefehl_weicht_ab(db, self.story, k, kern.modell()))
        self.modell_aendern(befehl=["python3", "-m", "pytest", "tests/unit", "-x"])
        self.schritt()
        self.assertEqual((k["version"], self.zeilen("messlaeufe")), (2, []), "der später geänderte Befehl misst auch die neue Fassung nicht")

    def test_s531_negativ_befehl_nach_dem_planantrag_geaendert(self):
        self.planantrag()
        self.schritt()
        self.modell_aendern(befehl=["python3", "-m", "pytest", "tests/unit", "-x"])
        self.beenden("ML-1")
        self.schritt()
        self.assertEqual(self.gemessen(), [])
        self.berichten_am("d" * 40)
        self.schritt()
        self.assertEqual(len(self.zeilen("messlaeufe")), 1, "mit fremdem Befehl wird nicht mehr gemessen")


class AbnahmeTest(FirmaTest):
    """Aufbau ohne eigene Tests: Story mit genannten Kriterien bis zur Abnahme."""

    def setzen(self, story, schluessel, messbar, pruefart, **rest):
        with self.als("a1-po"):
            return backlog.kriterium_setzen(story, schluessel, messbar, pruefart, **rest)

    def kriterium(self, eintrag, schluessel):
        with kern.lesen() as db:
            return next(k for k in backlog._kriterien_aktuell(db, eintrag) if k["schluessel"] == schluessel)

    def gesperrt(self, kriterien):
        """Story mit diesen Kriterien [(schluessel, messbar, pruefart, rest)], bereit in einer freigegebenen Planung: Kriterien gesperrt."""
        story = self.story_entwurf()
        for schluessel, messbar, pruefart, rest in kriterien:
            self.ok(self.setzen(story, schluessel, messbar, pruefart, **rest))
        with self.als("a1-po"):
            self.ok(backlog.bereit_setzen(story))
        planung_id = self.planung_von(story)["id"]
        self.teams_fertig(planung_id)
        self.planung_freigeben(planung_id)
        return story

    def bis_aussen(self, story):
        self.story_berichtet(story=story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))

    def abnehmen(self, story, **rest):
        with self.als("a1-po"):
            return backlog.abnehmen(story, **rest)

    def schritte(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT id, art, bezug, kriterium, status FROM aussenschritte ORDER BY rowid")]

    def ergebnisse(self, story):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM kriterium_ergebnisse WHERE eintrag = ? ORDER BY rowid", (story,))]


class ZaehlergebnisGilt(AbnahmeTest):
    """S-534 (H-39, T-36): „erfüllt“ bei der Abnahme trotz Zählregel; das Ergebnis der Plattform gilt (I-8)."""

    def vorbereiten(self, **rest):
        story = self.gesperrt([("s1", "Fehler gezählt", "zahl", {"messung": ZAEHLEN, **rest})])
        self.bis_aussen(story)
        with kern.transaktion() as db:
            runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()[0]
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, 'probe', 'c1', 'B-1', 't')", (story, runde))
        return story

    def schreiben(self, story, status, quelle, wert, von, commit="c1"):
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, story, "s1", status, quelle, "PR-1", von, wert=wert, produkt="probe", commit_hash=commit)

    def stand(self, story):
        with kern.lesen() as db:
            k = backlog.ergebnisse_mit_sperre(db, story)["s1"]
        return k["status"], k["quelle"], k["wert"]

    def test_s534_t36_negativ_erfuellt_trotz_gezaehltem_nicht_erfuellt(self):
        story = self.vorbereiten()
        self.schreiben(story, "nicht_erfuellt", "zaehlung", "2", "takt")
        daten = self.nein(self.abnehmen(story, messungen={"s1": {"status": "erfuellt", "wert": "0", "beleg": "B-1"}}), "zaehlung_nicht_erfuellt")["daten"]
        self.assertEqual([k["schluessel"] for k in daten["kriterien"]], ["s1"])
        self.assertEqual([(e["status"], e["quelle"]) for e in self.ergebnisse(story)], [("nicht_erfuellt", "zaehlung")])
        self.assertEqual(self.eintrag_status(story), "geprueft_aussen")

    def eintrag_status(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (story,)).fetchone()[0]

    def test_s534_t36_negativ_messung_zu_gezaehltem_kriterium(self):
        for misst in ({}, {"misst": "T-PO"}):
            with self.subTest(misst=misst):
                story = self.vorbereiten(**misst)
                self.schreiben(story, "erfuellt", "zaehlung", "0", "takt")
                self.nein(self.abnehmen(story, notiz="gemessen", messungen={"s1": {"status": "erfuellt", "wert": "1", "beleg": "B-1"}}), "messung_nicht_offen")
                self.assertEqual([e["quelle"] for e in self.ergebnisse(story)], ["zaehlung"])

    def test_s534_negativ_juengere_handzeile_ersetzt_die_zaehlung_nicht(self):
        story = self.vorbereiten()
        self.schreiben(story, "nicht_erfuellt", "zaehlung", "2", "takt")
        self.schreiben(story, "erfuellt", "messung", "0", "gruender")
        self.assertEqual(self.stand(story), ("nicht_erfuellt", "zaehlung", "2"))
        with kern.lesen() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (story,)).fetchone()[0]
            with self.assertRaises(kern.Verweigert) as fehler:
                backlog._feature_ergebnisse_tor(db, feature)
        self.assertEqual(fehler.exception.daten["kriterien"], [f"{story}:s1"])

    def test_s534_t36_negativ_erfuellt_der_abnahme_ersetzt_die_zaehlung_nicht(self):
        """Hängt an der Änderung: Die Zeile der Abnahme ist jünger, der Stand bleibt das Ergebnis der Plattform."""
        for misst in ({}, {"misst": "T-PO"}):
            with self.subTest(misst=misst):
                story = self.vorbereiten(**misst)
                self.schreiben(story, "nicht_erfuellt", "zaehlung", "2", "takt")
                self.schreiben(story, "erfuellt", "abnahme", "0", "a1-po")
                self.assertEqual(self.stand(story), ("nicht_erfuellt", "zaehlung", "2"))

    def test_s534_neue_zaehlung_loest_ab(self):
        story = self.vorbereiten()
        self.schreiben(story, "nicht_erfuellt", "zaehlung", "2", "takt")
        self.schreiben(story, "erfuellt", "zaehlung", "0", "takt")
        self.assertEqual(self.stand(story), ("erfuellt", "zaehlung", "0"))

    def test_s534_zaehlung_an_anderem_stand_gilt_nicht(self):
        story = self.vorbereiten()
        self.schreiben(story, "nicht_erfuellt", "zaehlung", "2", "takt", commit="c0")
        self.schreiben(story, "erfuellt", "messung", "0", "gruender")
        self.assertEqual(self.stand(story), ("erfuellt", "messung", "0"))


class MessregelnTest(AbnahmeTest):
    """Aufbau ohne eigene Tests: Der Schalter der Messregeln (R-7, R-8) ist an."""

    def setUp(self):
        super().setUp()
        self.schalten({"ein": True})

    def schalten(self, wert):
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"].pop("messregeln", None)
        if wert is not None:
            m["platforms"]["messregeln"] = wert
        kern.modell_pfad().write_text(json.dumps(m), encoding="utf-8")

    def status(self, eintrag):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (eintrag,)).fetchone()[0]


class MessschrittNurMitKriterium(MessregelnTest):
    """S-527 (R-7): Ein Messschritt entsteht nur mit Kriterium."""

    def anlegen(self, bezug, zweck="Messen", art="messung", **rest):
        with self.als("stabs-agent"):
            return aussen.aussenschritt_anlegen(art, bezug, zweck, "Wert", wirkung="keine", **rest)

    def test_s527_schalter(self):
        for wert, erwartet in ((None, False), ({"ein": False}, False), ({"ein": True}, True), ({}, True), ("aus", True), ({"ein": "nein"}, True)):
            with self.subTest(wert=wert):
                self.schalten(wert)
                self.assertIs(kern.messregeln_ein(), erwartet)

    def test_s527_negativ_messung_ohne_kriterium(self):
        story = self.story_entwurf()
        self.nein(self.anlegen(story), "kriterium_fehlt")
        self.assertEqual(self.schritte(), [])
        self.ok(self.anlegen(story, art="probe"))

    def test_s527_bestand_und_schalter_aus(self):
        story = self.story_entwurf()
        p = self.planung_von(story)["id"]
        self.assertEqual(self.planung_von(story)["messregeln"], "pflicht")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET messregeln = 'alt' WHERE id = ?", (p,))
        self.ok(self.anlegen(story))
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET messregeln = 'pflicht' WHERE id = ?", (p,))
        self.nein(self.anlegen(story, zweck="anders"), "kriterium_fehlt")
        self.schalten(None)
        self.ok(self.anlegen(story, zweck="anders"))

    def test_s527_planung_bei_schalter_aus_bleibt_bestand(self):
        self.schalten({"ein": False})
        story = self.story_entwurf()
        self.assertEqual(self.planung_von(story)["messregeln"], "alt")
        self.schalten({"ein": True})
        self.ok(self.anlegen(story))

    def test_s527_messung_mit_kriterium(self):
        story = self.story_entwurf()
        self.ok(self.setzen(story, "s2", "Soll: Ton passt", "urteil", misst="Architekt"))
        kennung = self.ok(self.anlegen(story, kriterium=f"{story}:s2"))["id"]
        self.assertEqual([(s["id"], s["kriterium"]) for s in self.schritte()], [(kennung, f"{story}:s2")])
        self.assertEqual(self.letzter("aussen.aussenschritt_anlegen")["daten"]["kriterium"], f"{story}:s2")

    def test_s527_negativ_kriterium_passt_nicht(self):
        story = self.story_entwurf()
        self.ok(self.setzen(story, "s1", "Text klar", "urteil"))
        self.ok(self.setzen(story, "s2", "Soll: Ton passt", "urteil", misst="Architekt"))
        feature = self.ok(backlog.lesen(story))["parent"]
        with kern.transaktion() as db:
            ziel = db.execute("SELECT parent FROM eintraege WHERE id = ?", (feature,)).fetchone()[0]
        for art, kriterium, grund in (("probe", f"{story}:s2", "kriterium_nur_messung"), ("messung", f"{story}:s9", "kriterium_unbekannt"),
                                      ("messung", "s2", "kriterium_unbekannt"), ("messung", f"{ziel}:k1", "kriterium_ausserhalb_bezug"),
                                      ("messung", f"{story}:s1", "kriterium_misst_anderer")):
            with self.subTest(kriterium=kriterium, art=art):
                self.nein(self.anlegen(story, art=art, kriterium=kriterium), grund)
        self.ok(self.anlegen(feature, kriterium=f"{story}:s2"))
        self.nein(self.anlegen(story, zweck="noch einmal", kriterium=f"{story}:s2"), "duplikat")

    def test_s527_negativ_muss_des_architekten_legt_nur_die_plattform_an(self):
        story = self.story_entwurf()
        self.ok(self.setzen(story, "s1", "Muss: Text klar", "urteil", misst="Architekt"))
        feature = self.ok(backlog.lesen(story))["parent"]
        for bezug in (story, feature):
            with self.subTest(bezug=bezug):
                self.nein(self.anlegen(bezug, kriterium=f"{story}:s1"), "messschritt_der_plattform")
        self.assertEqual(self.schritte(), [])

    def test_s527_nicht_messbare_zaehlen_nicht_gegen_die_grenze(self):
        story = self.story_entwurf()
        for schluessel in ("s2", "s3", "s4"):
            self.ok(self.setzen(story, schluessel, "Soll: Ton passt", "urteil", misst="Architekt"))
        feature = self.ok(backlog.lesen(story))["parent"]
        kern.json_schreiben(kern.konfiguration_pfad(), {**kern.konfiguration(), aussen.OFFEN_SCHLUESSEL: 1})
        self.ok(self.anlegen(feature, kriterium=f"{story}:s2"))  # am Feature mit offener Story: nicht messbar
        self.ok(self.anlegen(story, zweck="an der Story", kriterium=f"{story}:s3"))
        self.nein(self.anlegen(feature, zweck="dritter", kriterium=f"{story}:s4"), "zu_viele_offen")

    def test_s527_negativ_grenze_bei_schalter_aus_wie_bisher(self):
        self.schalten(None)
        story = self.story_entwurf()
        feature = self.ok(backlog.lesen(story))["parent"]
        kern.json_schreiben(kern.konfiguration_pfad(), {**kern.konfiguration(), aussen.OFFEN_SCHLUESSEL: 1})
        self.ok(self.anlegen(feature))
        self.nein(self.anlegen(feature, zweck="zweiter"), "zu_viele_offen")

    def test_s527_entdopplung_ueber_planungen(self):
        story = self.story_entwurf()
        self.ok(self.setzen(story, "s2", "Soll: Ton passt", "urteil", misst="Architekt"))
        kriterium = f"{story}:s2"

        def gemessen(version=1):
            with kern.lesen() as db:
                return planung._schon_gemessen(db, kriterium, version)

        def ergebnis(status):
            with kern.transaktion() as db:
                ergebnisse.ergebnis_schreiben(db, story, "s2", status, "messung", "B-1", "unternehmensarchitekt")

        self.assertFalse(gemessen(), "ohne Ergebnis wird gemessen")
        ergebnis("erfuellt")
        self.assertTrue(gemessen())
        self.assertFalse(gemessen(2), "geändertes Kriterium")
        with kern.transaktion() as db:
            db.execute("INSERT INTO kriterium_traeger (eintrag, schluessel, version, traeger, traeger_version, von, ts) VALUES ('S-neu', 's1', 1, ?, 1, 'a1-po', ?)",
                       (kriterium, "2999-01-01T00:00:00+00:00"))
        self.assertFalse(gemessen(), "neuer Träger")
        with kern.transaktion() as db:
            db.execute("DELETE FROM kriterium_traeger WHERE eintrag = 'S-neu'")
        ergebnis("nicht_erfuellt")
        self.assertFalse(gemessen(), "nur erfuellt entdoppelt")

    def test_s527_befund_3_entdopplung_am_aufrufer_in_zweiter_planung(self):
        """Nachbesserung S-527, Befund 3: Die Entdopplung wirkt am echten Aufrufer `planung._messungen_anlegen`. Eine zweite Planung (wie nach
        `ziel nachplanen`) legt zum schon gemessenen und erfüllten Kriterium keinen neuen Messschritt an, zum ungemessenen schon (Gegenprobe)."""
        story = self.gesperrt([("s1", "Soll: Ton passt", "urteil", {"misst": "Architekt"}),
                               ("s2", "Soll: Text klar", "urteil", {"misst": "Architekt"})])
        feature = self.ok(backlog.lesen(story))["parent"]
        alt = self.planung_von(story)["id"]
        self.assertEqual(sorted((s["bezug"], s["kriterium"]) for s in self.schritte()), [(feature, f"{story}:s1"), (feature, f"{story}:s2")])
        with self.als(None):  # die Schritte der ersten Planung sind beendet, sonst nähme `anlegen_intern` den offenen wieder
            for s in self.schritte():
                self.ok(aussen.ablehnen_mensch("gruender", s["id"], "Planung beendet"))
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, story, "s1", "erfuellt", "messung", "gelesen", "unternehmensarchitekt")
            zeile = dict(db.execute("SELECT * FROM planungen WHERE id = ?", (alt,)).fetchone())
            zeile["id"] = "PL-99"
            db.execute(f"INSERT INTO planungen ({', '.join(zeile)}) VALUES ({', '.join('?' for _ in zeile)})", tuple(zeile.values()))
            db.execute("UPDATE planung_ziele SET planung = 'PL-99' WHERE planung = ?", (alt,))
        self.assertEqual(self.planung_von(story)["id"], "PL-99")
        self.assertEqual(self.planung_von(story)["messregeln"], "pflicht")
        with kern.transaktion() as db:
            neu = planung._messungen_anlegen(db, dict(db.execute("SELECT * FROM planungen WHERE id = 'PL-99'").fetchone()), 1)
        neue = [s for s in self.schritte() if s["id"] in neu]
        self.assertEqual([(s["bezug"], s["kriterium"]) for s in neue], [(feature, f"{story}:s2")], "nur das ungemessene Kriterium bekommt einen neuen Schritt")


class MussDesArchitekten(MessregelnTest):
    """S-527 (R-8): Ein Muss, das der Architekt misst, sperrt die Abnahme seiner Story bis zum Ergebnis."""

    def muss(self, messbar="Muss: Die Seite ist verständlich"):
        return self.gesperrt([("s1", messbar, "urteil", {"misst": "Architekt"})])

    def offene(self, story):
        return [s for s in self.schritte() if s["bezug"] == story and s["status"] in ("anfrage", "in_arbeit")]

    def abschliessen(self, kennung, status):
        with self.als("unternehmensarchitekt"):
            return aussen.aussenschritt_abschliessen(kennung, notiz="gelesen", status=status)

    def test_s527_sperrt_bis_zum_ergebnis(self):
        for messbar in ("Muss: Die Seite ist verständlich", "Die Seite ist verständlich"):  # ohne Stufe zählt wie Muss
            with self.subTest(messbar=messbar):
                story = self.muss(messbar)
                self.assertEqual([s for s in self.schritte() if s["kriterium"] == f"{story}:s1"], [], "weder am Feature noch vor der Außenprüfung")
                self.bis_aussen(story)
                (schritt,) = self.offene(story)
                self.assertEqual((schritt["art"], schritt["kriterium"]), ("messung", f"{story}:s1"))
                self.assertEqual(self.nein(self.abnehmen(story), "aussenschritt_offen")["daten"]["aussenschritt"], schritt["id"])
                self.ok(self.abschliessen(schritt["id"], "erfuellt"))
                self.ok(self.abnehmen(story))
                self.assertEqual(self.status(story), "abgenommen")

    def test_s527_negativ_abgelehnter_schritt_hebt_die_sperre_nicht_auf(self):
        story = self.muss()
        self.bis_aussen(story)
        (schritt,) = self.offene(story)
        with self.als(None):
            self.ok(aussen.ablehnen_mensch("gruender", schritt["id"], "kein Zugang"))
        self.assertEqual(self.nein(self.abnehmen(story), "messung_architekt_offen")["daten"]["kriterien"], ["s1"])
        self.nein(self.abnehmen(story, messungen={"s1": {"status": "erfuellt", "beleg": "B-1"}}), "messung_architekt_offen")
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, story, "s1", "offen", "messung", "noch nicht", "unternehmensarchitekt")
        self.nein(self.abnehmen(story), "messung_architekt_offen")
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, story, "s1", "erfuellt", "messung", "gelesen", "unternehmensarchitekt")
        self.ok(self.abnehmen(story))

    def test_s527_nicht_erfuellt_nacharbeit_und_neue_messung(self):
        story = self.muss()
        self.bis_aussen(story)
        (erster,) = self.offene(story)
        self.ok(self.abschliessen(erster["id"], "nicht_erfuellt"))
        self.nein(self.abnehmen(story), "kriterium_nicht_erfuellt")
        with self.als("a1-po"):
            self.ok(backlog.zurueckgeben(story, "unverständlich", art="kriterium_nicht_erfuellt", kriterium="s1"))
        self.bis_aussen(story)
        (zweiter,) = self.offene(story)
        self.assertNotEqual(zweiter["id"], erster["id"])
        self.ok(self.abschliessen(zweiter["id"], "erfuellt"))
        self.ok(self.abnehmen(story))

    def test_s527_offener_schritt_ruht_waehrend_der_nacharbeit(self):
        story = self.muss()
        self.bis_aussen(story)
        (schritt,) = self.offene(story)
        with self.als("a1-po"):
            rueckgabe = self.ok(backlog.zurueckgeben(story, "Nacharbeit"))
        self.assertIs(rueckgabe["gezaehlt"], True, "der Messschritt lockert die Rundengrenze nicht")
        self.assertNotIn("wartet", rueckgabe)
        self.nein(self.abschliessen(schritt["id"], "erfuellt"), "noch_nicht_messbar")
        self.bis_aussen(story)  # zieht trotz offenem Schritt
        self.assertEqual([s["id"] for s in self.offene(story)], [schritt["id"]])
        self.nein(self.abnehmen(story), "aussenschritt_offen")

    def test_s527_negativ_zurueckgenommenes_ergebnis_sperrt_wieder(self):
        story = self.muss()
        self.bis_aussen(story)
        (schritt,) = self.offene(story)
        self.ok(self.abschliessen(schritt["id"], "erfuellt"))
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, story, "s1", "offen", "messung", "zurückgenommen", "unternehmensarchitekt")
        self.assertEqual(self.nein(self.abnehmen(story), "messung_architekt_offen")["daten"]["kriterien"], ["s1"])
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, story, "s1", "erfuellt", "messung", "gelesen", "unternehmensarchitekt")
        self.ok(self.abnehmen(story))

    def test_s527_ruhender_schritt_ist_nirgends_ein_warten(self):
        story = self.muss()
        self.bis_aussen(story)
        (schritt,) = self.offene(story)
        marke = f"aussen_messbar:{schritt['id']}"

        def marken():
            with kern.lesen() as db:
                return [z[0] for z in db.execute("SELECT schluessel FROM takt_versuche WHERE schluessel LIKE ?", (f"aussen%:{schritt['id']}%",))]

        def wartet():
            with kern.lesen() as db:
                return schritt["id"] in [e["kennung"] for e in menschwarten.liste(db)]

        takt._aussen_erinnern(kern.modell())
        takt._aussen_erinnern(kern.modell())
        self.assertIn(marke, marken())
        self.assertTrue(wartet())
        with self.als("a1-po"):
            self.ok(backlog.zurueckgeben(story, "Nacharbeit"))
        self.assertFalse(wartet(), "auch solange die alte Marke noch steht")
        takt._aussen_erinnern(kern.modell())
        self.assertEqual(marken(), [], "die Uhr beginnt neu")
        self.story_gezogen(story=story)
        with self.als("a1-autor-1"):
            probe = self.ok(aussen.aussenschritt_anlegen("probe", story, "Probe von außen", "Log", wirkung="keine"))["id"]
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            genannt = [k[1] for k in is_alive._wartekandidaten(db, eintrag, True, kern.jetzt(), {}) if k[0] == "aussenschritt"]
            self.assertEqual(genannt, [probe])
            self.assertNotEqual(aussen._claim_nach_warten(db, aussen._laden(db, probe)), "", "der ruhende Schritt verhindert die Verlängerung nicht")
            self.assertEqual(aussen._claim_nach_warten(db, aussen._laden(db, schritt["id"])), "", "auf ihn hat die Story nicht gewartet")

    def test_s527_vorhandener_schritt_am_feature_wird_nicht_verdoppelt(self):
        self.schalten(None)
        story = self.muss()
        plan = self.planung_von(story)["id"]
        self.schalten({"ein": True})
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET messregeln = 'pflicht' WHERE id = ?", (plan,))
        (schritt,) = self.schritte()
        self.assertNotEqual(schritt["bezug"], story)
        self.nein(self.abschliessen(schritt["id"], "erfuellt"), "noch_nicht_messbar")
        self.bis_aussen(story)
        self.assertEqual([s["id"] for s in self.schritte()], [schritt["id"]])
        self.nein(self.abnehmen(story), "messung_architekt_offen")
        self.ok(self.abschliessen(schritt["id"], "erfuellt"))
        self.ok(self.abnehmen(story))

    def test_s527_vorhandener_schritt_des_stabs_gilt_wie_der_der_plattform(self):
        self.schalten(None)
        story = self.story_entwurf()
        self.ok(self.setzen(story, "s1", "Muss: Text klar", "urteil", misst="Architekt"))
        with self.als("stabs-agent"):
            kennung = self.ok(aussen.aussenschritt_anlegen("messung", story, "Messen", "Wert", wirkung="keine", kriterium=f"{story}:s1"))["id"]
        self.schalten({"ein": True})
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET messregeln = 'pflicht'")
        with kern.lesen() as db:
            zeile = aussen._laden(db, kennung)
            self.assertIsNone(aussen.offen_an(db, story), "er ruht vor der Außenprüfung")
            self.assertEqual(aussen.messbar(db, zeile), (False, [story]))
            self.assertEqual(aussen.bediener_wirksam(db, zeile), "unternehmensarchitekt")
        self.nein(self.abschliessen(kennung, "erfuellt"), "noch_nicht_messbar")

    def test_s527_soll_und_gruender_bleiben_am_feature(self):
        for messbar, misst in (("Soll: Die Seite ist verständlich", "Architekt"), ("Muss: Ladezeit, misst Gruender", "")):
            with self.subTest(messbar=messbar):
                story = self.gesperrt([("s1", messbar, "urteil", {"misst": misst} if misst else {})])
                feature = self.ok(backlog.lesen(story))["parent"]
                self.assertEqual([s["bezug"] for s in self.schritte() if s["kriterium"] == f"{story}:s1"], [feature])
                self.bis_aussen(story)
                self.ok(self.abnehmen(story))

    def test_s527_bestand_bleibt(self):
        self.schalten(None)
        story = self.muss()
        self.schalten({"ein": True})
        feature = self.ok(backlog.lesen(story))["parent"]
        self.assertEqual([s["bezug"] for s in self.schritte()], [feature])
        self.bis_aussen(story)
        self.ok(self.abnehmen(story))


class MessregelnAusgeliefert(AbnahmeTest):
    """Nachbesserung S-527, Befunde 1 und 2: Der Schalter der Messregeln kommt aus dem ausgelieferten model/platforms.yaml (wie `bootstrap/erzeugen.py`
    über `plattformschalter.mischen`), nicht aus dem Test. Ohne den Schlüssel dort wären R-7 und R-8 im ausgelieferten Stand aus."""

    def setUp(self):
        super().setUp()
        import yaml  # PyYAML steht in der Prüfumgebung (model/pruefumgebung.txt); der Produktcode kommt ohne aus
        roh = yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        ausgeliefert = plattformschalter.mischen(roh, PLATTFORMEN_ORDNER)
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"].pop("messregeln", None)
        if "messregeln" in ausgeliefert:
            m["platforms"]["messregeln"] = ausgeliefert["messregeln"]
        kern.modell_pfad().write_text(json.dumps(m), encoding="utf-8")

    def test_s527_befund_1_ausgeliefert_messschritt_nur_mit_kriterium(self):
        self.assertIs(kern.messregeln_ein(), True)
        story = self.story_entwurf()
        self.assertEqual(self.planung_von(story)["messregeln"], "pflicht", "eine danach gestartete Planung gilt mit den Messregeln")
        with self.als("stabs-agent"):
            self.nein(aussen.aussenschritt_anlegen("messung", story, "Messen", "Wert", wirkung="keine"), "kriterium_fehlt")
        self.assertEqual(self.schritte(), [])

    def test_s527_befund_2_ausgeliefert_muss_des_architekten_sperrt_die_abnahme(self):
        story = self.gesperrt([("s1", "Muss: Die Seite ist verständlich", "urteil", {"misst": "Architekt"})])
        feature = self.ok(backlog.lesen(story))["parent"]
        self.assertEqual([s for s in self.schritte() if s["bezug"] == feature], [], "der Messschritt hängt nicht mehr am Feature")
        self.bis_aussen(story)
        (schritt,) = [s for s in self.schritte() if s["bezug"] == story and s["status"] in ("anfrage", "in_arbeit")]
        self.assertEqual(self.nein(self.abnehmen(story), "aussenschritt_offen")["daten"]["aussenschritt"], schritt["id"])
        with self.als("unternehmensarchitekt"):
            self.ok(aussen.aussenschritt_abschliessen(schritt["id"], notiz="gelesen", status="erfuellt"))
        self.ok(self.abnehmen(story))


def version_setzen(wert):
    m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
    m["organisation"]["version"] = wert
    kern.modell_pfad().write_text(json.dumps(m), encoding="utf-8")


class EpoMisstAmFeature(AbnahmeTest):
    """S-529 (R-21): misst E-PO, nur an Feature-Kriterien."""

    def feature_entwurf(self):
        ziel = self.ziel_bereit()
        self.planung_offen(2)
        with self.als("einheit-a-po"):
            return self.ok(backlog.eintrag_anlegen("feature", "Feature", "Nutzer", "Nutzen", "Lücke", "hoch", parent=ziel, etappe="1", teams=["A1"]))["id"]

    def test_s529_misst_e_po_am_feature(self):
        feature = self.feature_entwurf()
        with self.als("einheit-a-po"):
            self.ok(backlog.kriterium_setzen(feature, "f1", "Ablauf verständlich", "urteil", misst="E-PO"))
        k = self.kriterium(feature, "f1")
        self.assertEqual((k["misst"], k["ort"]), ("E-PO", "abnahmenotiz"))
        with kern.lesen() as db:
            offen = backlog._feature_offen(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (feature,)).fetchone())
        self.assertEqual([z["schluessel"] for z in offen], ["f1"])

    def test_s529_negativ_misst_e_po(self):
        feature = self.feature_entwurf()
        with self.als("einheit-a-po"):
            self.nein(backlog.kriterium_setzen(feature, "f1", "Ablauf verständlich", "urteil", misst="E-PO", ort="bericht"), "ort_unpassend")
            self.nein(backlog.kriterium_setzen(feature, "f1", "Tests grün", "test", "unittest", misst="E-PO"), "ort_unpassend")
        story = self.story_entwurf()
        self.nein(self.setzen(story, "s1", "Text klar", "urteil", misst="E-PO"), "misst_unbekannt")

    def test_s529_negativ_ohne_datenzeile(self):
        feature = self.feature_entwurf()
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"]["messakteure"] = [z for z in m["platforms"]["messakteure"] if z["wer"] != "T-PO"]
        kern.modell_pfad().write_text(json.dumps(m), encoding="utf-8")
        with self.als("einheit-a-po"):
            self.nein(backlog.kriterium_setzen(feature, "f1", "Ablauf verständlich", "urteil", misst="E-PO"), "messakteur_ohne_datenzeile")


class KetteTest(FirmaTest):
    """Aufbau ohne eigene Tests: Ziel und Feature mit genannten Kriterien, ohne die Träger der Abkürzungen in hilfe.py."""

    TEXT = {"was": "Was", "fuer_wen": "Nutzer", "wozu": "Nutzen", "konsequenz": "Lücke", "qualitaet": "hoch"}

    def ziel(self, kriterien):
        with self.als(None):
            return self.ok(backlog.ziel_anlegen_mensch("gruender", kriterien=kriterien, **self.TEXT))["id"]

    def feature(self, parent, schluessel, messbar, pruefart):
        with self.als("einheit-a-po"):
            fid = self.ok(backlog.eintrag_anlegen("feature", parent=parent, etappe="1", teams=["A1"], **self.TEXT))["id"]
            self.ok(backlog.kriterium_setzen(fid, schluessel, messbar, pruefart))
            self.ok(backlog.bereit_setzen(fid))
        return fid

    def traegt(self, agent, eintrag, schluessel, traeger):
        with self.als(agent):
            return backlog.kriterium_traegt(eintrag, schluessel, traeger)


class KorrekturFeature(KetteTest):
    """S-529 (R-21): Ein Korrektur-Feature prüft nur eigene Kriterien; das Zielergebnis wird veraltet und neu gemessen. M-17 endet ab 0.19.0."""

    def bereit(self, korrektur=True, version="0.19.0"):
        z = self.ziel_bereit()
        self.planung_offen(2)
        f = self.feature(z, "f1", "Umsatz je Kunde gemessen", "zahl")
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        self.story_abgenommen(f)
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, z, "k1", "nicht_erfuellt", "messung", "AS-9", "unternehmensarchitekt")
            if korrektur:
                db.execute("UPDATE eintraege SET korrektur_von = 'AS-9' WHERE id = ?", (f,))
        version_setzen(version)
        return z, f

    def abnehmen(self, f, status="erfuellt"):
        with self.als("einheit-a-po"):
            return backlog.abnehmen(f, messungen={"f1": {"status": status, "wert": "12", "beleg": "B-7"}})

    def lesen(self, sql, *werte):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute(sql, werte)]

    def test_s529_korrektur_feature_prueft_nur_eigene_kriterien(self):
        z, f = self.bereit()
        self.ok(self.abnehmen(f))
        with kern.lesen() as db:
            stand = ergebnisse.ergebnisse_aktuell(db, z)["k1"]
        self.assertEqual(stand["status"], "nicht_erfuellt", "die Plattform setzt kein Ergebnis")
        self.assertEqual(stand["veraltet"]["feature"], f)
        (zweck,), = self.lesen("SELECT zweck FROM aussenschritte WHERE kriterium = ?", f"{z}:k1")
        self.assertIn(f"veraltet durch Korrektur-Feature {f}", zweck)
        schritte = self.lesen("SELECT id, art, bezug, kriterium, status FROM aussenschritte WHERE kriterium = ?", f"{z}:k1")
        self.assertEqual([s[1:] for s in schritte], [("messung", z, f"{z}:k1", "anfrage")])
        self.assertEqual(self.letzter("backlog.abnehmen")["daten"]["neu_messen"], [schritte[0][0]])
        with self.als(None):
            self.nein(backlog.ziel_abnehmen_mensch("gruender", z), "aussenschritt_offen")

    def test_s529_vorhandener_schritt_am_ziel_gilt(self):
        z, f = self.bereit()
        with kern.transaktion() as db:
            alt = aussen.anlegen_intern(db, "messung", z, "Messung am Ziel", "Wert", kriterium=f"{z}:k1")["id"]
        self.ok(self.abnehmen(f))
        self.assertEqual(self.lesen("SELECT id FROM aussenschritte WHERE kriterium = ?", f"{z}:k1"), [(alt,)])
        daten = self.letzter("backlog.abnehmen")["daten"]
        self.assertNotIn("neu_messen", daten)
        (ergebnis,), = self.lesen("SELECT id FROM kriterium_ergebnisse WHERE eintrag = ?", z)
        self.assertEqual(daten["veraltet"], [{"kriterium": f"{z}:k1", "ergebnis": ergebnis, "aussenschritt": alt, "neu": False}])
        self.assertEqual(self.lesen("SELECT ergebnis, feature, schritt FROM ergebnisse_veraltet"), [(ergebnis, f, alt)])

    def test_s529_veraltetes_ergebnis_sperrt_kein_anderes_feature(self):
        z, f = self.bereit()
        self.ok(self.abnehmen(f))
        with kern.lesen() as db:
            (paar,) = zielblick.traeger_paare(db, f)
            self.assertEqual(paar["ziel_status"], "offen")
            with mock.patch.object(backlog, "_korrektur_eigene", return_value=False), self.assertRaises(kern.Verweigert) as fehler:
                backlog._feature_ziel_tor(db, f, {"f1": {"status": "nicht_erfuellt"}})
            self.assertEqual(fehler.exception.grund, "kriterium_nicht_erfuellt")
            with mock.patch.object(backlog, "_korrektur_eigene", return_value=False):
                backlog._feature_ziel_tor(db, f, {"f1": {"status": "erfuellt"}})

    def test_s529_negativ_neues_ergebnis_ist_nicht_veraltet(self):
        z, f = self.bereit()
        self.ok(self.abnehmen(f))
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, z, "k1", "nicht_erfuellt", "messung", "neu gemessen", "unternehmensarchitekt")
            self.assertNotIn("veraltet", ergebnisse.ergebnisse_aktuell(db, z)["k1"])
            self.assertEqual(zielblick.traeger_paare(db, f)[0]["ziel_status"], "nicht_erfuellt")

    def test_s529_negativ_m17_gilt_bis_zur_version(self):
        for version in ("0.18.99", "0.18.11", "0.19", "", "unbekannt"):
            with self.subTest(version=version):
                version_setzen(version)
                self.assertFalse(kern.m17_beendet())
        for version in ("0.19.0", "0.19.0-1", "0.20.1", "1.0.0"):
            with self.subTest(version=version):
                version_setzen(version)
                self.assertTrue(kern.m17_beendet())

    def test_s529_negativ_vor_0190_sperrt_das_zielkriterium(self):
        z, f = self.bereit(version="0.18.11")
        self.nein(self.abnehmen(f), "kriterium_nicht_erfuellt")
        self.assertEqual(self.lesen("SELECT id FROM aussenschritte"), [])

    def test_s529_negativ_anderes_feature_bleibt_gesperrt(self):
        z, f = self.bereit(korrektur=False)
        self.nein(self.abnehmen(f), "kriterium_nicht_erfuellt")
        self.assertEqual(self.lesen("SELECT status FROM kriterium_ergebnisse WHERE eintrag = ?", z), [("nicht_erfuellt",)])

    def test_s529_negativ_eigenes_kriterium_nicht_erfuellt(self):
        z, f = self.bereit()
        self.nein(self.abnehmen(f, "nicht_erfuellt"), "kriterium_nicht_erfuellt")
        with self.als("einheit-a-po"):
            self.nein(backlog.abnehmen(f), "zielkriterium_ohne_messstand")
        self.assertEqual(self.lesen("SELECT status FROM kriterium_ergebnisse WHERE eintrag = ?", z), [("nicht_erfuellt",)])


class MangelVerschieben(AbnahmeTest):
    """S-529 (RN-3): `mangel_verschieben` mit Zustimmung des E-PO. Seit Eintrag 098 hinter dem Schalter `mangel_verschieben`; hier schaltet ihn der Gründer ein
    (`MangelWerkzeuge` prüft den ausgelieferten Stand)."""

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.MANGEL_SCHALTER, "Probe S-529"))
        self.feature = self.feature_bereit()
        self.von, self.nach = self.story_bereit(self.feature, freigeben=False), self.story_bereit(self.feature, freigeben=False)

    def verschieben(self, mangel="M5-01", agent="a1-po", **rest):
        werte = {"story_id": self.von, "ziel_story": self.nach, "kriterium": "s1", "muss": f"{self.feature}:f1", "frist": "2099-01-01", **rest}
        with self.als(agent):
            return backlog.mangel_verschieben(mangel, **werte)

    def zustimmen(self, kennung, agent="einheit-a-po"):
        with self.als(agent):
            return backlog.mangel_zustimmen(kennung)

    def zeilen(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM mangel_verschiebungen ORDER BY rowid"))

    def test_s529_mangel_verschieben(self):
        for mangel in ("M5-01", "M5-02", "M5-03"):
            with self.subTest(mangel=mangel):
                kennung = self.ok(self.verschieben(mangel))["id"]
                self.assertEqual([z["zugestimmt_von"] for z in self.zeilen() if z["id"] == kennung], [""])
                self.ok(self.zustimmen(kennung))
                self.assertEqual([z["zugestimmt_von"] for z in self.zeilen() if z["id"] == kennung], ["einheit-a-po"])
        self.assertEqual(self.letzter("backlog.mangel_zustimmen")["daten"]["mangel"], "M5-03")

    def test_s529_negativ_antrag(self):
        fremd = self.story_entwurf()
        with kern.lesen() as db:
            fremdes_feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (fremd,)).fetchone()[0]
        for rest, grund in (({"ziel_story": fremd}, "anderes_ziel"), ({"ziel_story": self.von}, "nur_stories"), ({"kriterium": "s9"}, "kriterium_traegt_nicht"),
                            ({"muss": f"{fremdes_feature}:f1"}, "kriterium_traegt_nicht"), ({"muss": "f1"}, "muss_unbekannt"),
                            ({"frist": "2020-01-01"}, "frist_ungueltig"), ({"frist": "bald"}, "frist_ungueltig"), ({"frist": " "}, "pflichtfeld_leer:frist"),
                            ({"mangel": "M5 01"}, "mangel_ungueltig"), ({"agent": "a1-autor-1"}, "nur_po_des_teams")):
            with self.subTest(rest=rest):
                self.nein(self.verschieben(**rest), grund)
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET stufe = 'soll' WHERE eintrag = ?", (self.feature,))
        self.nein(self.verschieben(), "muss_unbekannt")
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET stufe = 'muss' WHERE eintrag = ?", (self.feature,))
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (self.nach,))
        self.nein(self.verschieben(), "ziel_story_am_ende")
        self.assertEqual(self.zeilen(), [])

    def test_s529_negativ_zustimmung(self):
        kennung = self.ok(self.verschieben())["id"]
        self.nein(self.verschieben(), "duplikat")
        for agent in ("a1-po", "einheit-q-po"):
            with self.subTest(agent=agent):
                self.nein(self.zustimmen(kennung, agent), "nur_e_po")
        self.nein(self.zustimmen("MV-99"), "verschiebung_unbekannt")
        self.assertEqual([z["zugestimmt_von"] for z in self.zeilen()], [""])
        self.ok(self.zustimmen(kennung))
        self.nein(self.zustimmen(kennung), "bereits_zugestimmt")

    def test_s529_negativ_zielkriterien_geaendert(self):
        kennung = self.ok(self.verschieben())["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = 'Umsatz > 1' WHERE eintrag = ?", (self.zeilen()[0]["ziel"],))
        self.nein(self.zustimmen(kennung), "zielkriterien_geaendert")
        self.assertEqual([z["zugestimmt_von"] for z in self.zeilen()], [""])
        neu = self.ok(self.verschieben())["id"]
        self.nein(self.zustimmen(kennung), "verschiebung_ersetzt")
        self.ok(self.zustimmen(neu))

    def test_s529_abgelaufene_frist_neu_verschieben(self):
        kennung = self.ok(self.verschieben())["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE mangel_verschiebungen SET frist = '2020-01-01' WHERE id = ?", (kennung,))
        self.nein(self.zustimmen(kennung), "frist_ungueltig")
        self.ok(self.zustimmen(self.ok(self.verschieben())["id"]))

    def test_s529_negativ_mangel_nur_einmal_verschoben(self):
        dritte = self.story_bereit(self.feature, freigeben=False)
        erster = self.ok(self.verschieben())["id"]
        zweiter = self.ok(self.verschieben(ziel_story=dritte))["id"]
        self.nein(self.zustimmen(erster), "verschiebung_ersetzt")
        self.ok(self.zustimmen(zweiter))
        for rest in ({}, {"ziel_story": dritte}, {"frist": "2098-01-01"}):
            with self.subTest(rest=rest):
                self.assertEqual(self.nein(self.verschieben(**rest), "bereits_verschoben")["daten"]["id"], zweiter)
        self.assertEqual([z["zugestimmt_von"] for z in self.zeilen()], ["", "einheit-a-po"])


class MangelWerkzeuge(FirmaTest):
    """S-529 (Eintrag 098): `mangel_verschieben` und `mangel_zustimmen` stehen auf der Positivliste und im Angebot des Servers backlog, wirken aber nur mit dem
    Schalter `mangel_verschieben` (`backlog.MANGEL_SCHALTER`, Tabelle `k9_schalter`, nur der Gründer im eigenen Terminal); ausgeliefert ist er aus."""

    NAMEN = ("mangel_verschieben", "mangel_zustimmen")
    ARGUMENTE = {"mangel_verschieben": {"mangel": "M5-01", "story_id": "S-1", "ziel_story": "S-2", "kriterium": "s1", "muss": "F-1:f1", "frist": "2099-01-01"},
                 "mangel_zustimmen": {"verschiebung_id": "MV-1"}}

    def anzahl(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM mangel_verschiebungen").fetchone()[0]

    def test_s529_positivliste_und_angebot_nennen_die_mangel_werkzeuge(self):
        from test_e1ab_befund_werkzeuge import VERWERFEN
        liste = profile.werkzeug_positivliste()["backlog"]
        for name in self.NAMEN:
            with self.subTest(werkzeug=name):
                self.assertIn(name, liste)
        self.assertEqual(liste, sorted(liste))
        namen = [w.werkzeug["name"] for w in backlog.WERKZEUGE]
        stelle = namen.index(VERWERFEN[-1])
        self.assertEqual(namen[stelle + 1:stelle + 3], list(self.NAMEN))
        zuordnung = json.loads((Path(__file__).resolve().parent / "abdeckung_zuordnung.json").read_text(encoding="utf-8"))
        for name in self.NAMEN:
            with self.subTest(abdeckung=name):
                self.assertIn(f"backlog.{name}", zuordnung["werkzeuge"]["org-plattform"])
        self.assertIn(backlog.MANGEL_SCHALTER, backlog.K9_SCHALTER)

    def test_s529_server_bietet_sie_an_und_verweigert_ausgeschaltet(self):
        """Über den echten stdio-Server: tools/list enthält beide; mit vollständigen Argumenten verweigert jeder Aufruf `mangel_verschieben_aus`, ohne Zeile."""
        from test_mcp import Sitzung
        self.assertFalse(backlog.schalter_an(backlog.MANGEL_SCHALTER), "ausgeliefert: keine Zeile in k9_schalter, also aus")
        s = Sitzung("backlog", {**os.environ, "COASE_AGENT": "stabs-agent"})
        self.addCleanup(s.schliessen)
        namen = {w["name"] for w in s.anfrage("tools/list")["result"]["tools"]}
        self.assertLessEqual(set(self.NAMEN), namen)
        for name in self.NAMEN:
            with self.subTest(werkzeug=name):
                antwort = s.anfrage("tools/call", {"name": name, "arguments": self.ARGUMENTE[name]})
                self.assertNotIn("error", antwort)
                self.assertTrue(antwort["result"]["isError"], antwort)
                text = antwort["result"]["content"][0]["text"]
                self.assertTrue(text.startswith("REFUSED mangel_verschieben_aus"), text)
        self.assertEqual(s.schliessen(), b"")
        self.assertEqual(self.anzahl(), 0)

    def test_s529_negativ_schalter_aus_ohne_wirkung(self):
        """Aus (ausgeliefert, und wieder aus nach dem Einschalten) verweigern beide vor jeder anderen Prüfung; eine fremde Identität bleibt
        unbekannte_identitaet."""
        for stand in ("ausgeliefert", "ein", "wieder_aus"):
            if stand != "ausgeliefert":
                with self.als(None):
                    schalten = backlog.k9_einschalten_mensch if stand == "ein" else backlog.k9_ausschalten_mensch
                    self.ok(schalten("gruender", backlog.MANGEL_SCHALTER, "Probe S-529"))
            for agent, name in (("a1-po", "mangel_verschieben"), ("einheit-a-po", "mangel_zustimmen")):
                with self.subTest(stand=stand, werkzeug=name), self.als(agent):
                    antwort = getattr(backlog, name)(**self.ARGUMENTE[name])
                    if stand == "ein":
                        self.assertEqual(antwort["status"], "REFUSED", "eingeschaltet greifen die übrigen Prüfungen (unbekannte Kennungen)")
                        self.assertNotIn("mangel_verschieben_aus", json.dumps(antwort, ensure_ascii=False))
                    else:
                        self.assertEqual(self.nein(antwort, "mangel_verschieben_aus")["daten"]["schluessel"], backlog.MANGEL_SCHALTER)
        with self.als("fremd"):
            self.nein(backlog.mangel_zustimmen("MV-1"), "unbekannte_identitaet")
        self.assertEqual(self.anzahl(), 0)


class MangelSchalterKeinAgent(FirmaTest):
    """Nachbesserung 0.19.11 (blinde Prüfung, Befund 1; Regel 2: je Schalter ein Test, dass kein Agentenweg ihn einschaltet; Vorbild
    test_rs02b_geruest_pflicht.K4SchalterAus): Den Schalter `mangel_verschieben` setzt nur der Gründer im eigenen Terminal. Weder der Weg des Architekten
    (`--als architekt` im Chat, Dauerauftrag, Vollmacht), noch eine Agentenidentität (COASE_AGENT), das Sparring, ein Aufruf ohne Terminal oder
    laufzeit/konfiguration.json schalten ihn ein; danach verweigern beide Werkzeuge weiter `mangel_verschieben_aus`. Rot am Stand vor S-529: Dort gibt es
    `backlog.MANGEL_SCHALTER` nicht."""

    def gk9_zeilen(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM k9_schalter WHERE schalter = ?", (backlog.MANGEL_SCHALTER,)).fetchone()[0]

    def bleibt_aus(self):
        self.assertFalse(backlog.schalter_an(backlog.MANGEL_SCHALTER))
        self.assertEqual(self.gk9_zeilen(), 0, "keine Zeile in k9_schalter")
        for agent, name in (("a1-po", "mangel_verschieben"), ("einheit-a-po", "mangel_zustimmen")):
            with self.subTest(werkzeug=name), self.als(agent):
                self.nein(getattr(backlog, name)(**MangelWerkzeuge.ARGUMENTE[name]), "mangel_verschieben_aus")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM mangel_verschiebungen").fetchone()[0], 0)
        self.assertIsNone(self.letzter(f"{backlog.MANGEL_SCHALTER}.einschalten"))

    def einschalten(self, mensch="gruender"):
        return backlog.k9_einschalten_mensch(mensch, backlog.MANGEL_SCHALTER, "Probe S-529")

    def test_s529_kein_agentenweg_schaltet_mangel_ein(self):
        for agent in ("a1-po", "einheit-a-po", "stabs-agent", "unternehmensarchitekt"):
            with self.subTest(weg="agent", agent=agent), self.als(agent):
                self.assertEqual(self.nein(self.einschalten(), "nur_gruender_terminal")["daten"]["weg"], "agent")
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with self.subTest(weg="architektenweg", art=art), self.als(None), \
                    mock.patch.object(kern, "architekt_auftrag", return_value={"art": art, "id": "DA-1"}):
                self.assertEqual(self.nein(self.einschalten(), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
        with self.subTest(weg="nur_gruender"), self.als(None):
            self.assertEqual(self.nein(self.einschalten("sparring"), "nur_gruender_terminal")["daten"]["weg"], "nur_gruender")
        with self.subTest(weg="kein_terminal"), self.als(None), mock.patch.object(kern, "terminal_fehlt", return_value=True):
            self.assertEqual(self.nein(self.einschalten(), "nur_gruender_terminal")["daten"]["weg"], "kein_terminal")
        self.bleibt_aus()

    def test_s529_konfiguration_schaltet_mangel_nicht_ein(self):
        kern.konfiguration_setzen(**{backlog.MANGEL_SCHALTER: True})
        self.assertIs(kern.konfiguration().get(backlog.MANGEL_SCHALTER), True, "die Zeile steht in laufzeit/konfiguration.json")
        self.bleibt_aus()

    def test_s529_kein_werkzeug_kein_befehl_schaltet_mangel_ein(self):
        """Kein Werkzeug eines Servers schaltet k9-Schalter, der einzige Schreibweg ist `_k9_schalten` mit `nur_gruender_terminal` (AUFRUFSTELLEN: None)."""
        import importlib
        for name in profile.PLATTFORMEN:
            for f in importlib.import_module(name).WERKZEUGE:
                with self.subTest(werkzeug=f.werkzeug["name"]):
                    self.assertNotIn("k9", f.werkzeug["name"])
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["backlog:_k9_schalten"])
        self.assertIn(backlog.MANGEL_SCHALTER, backlog.K9_SCHALTER)
        self.bleibt_aus()


class MangelSchalterStabSitzung(test_stab_sitzung.SitzungTest):
    """Befund 1, Weg Stab-Sitzung: auch in der Sitzung des Gründers mit Stab oder Architekt (`./firma stab`, `./firma architekt`) schaltet niemand ein."""

    def test_s529_stab_sitzung_schaltet_mangel_nicht_ein(self):
        for agent in test_stab_sitzung.AGENTEN:
            with self.subTest(agent=agent):
                sid = self._sitzung(agent)
                with self.drin(agent, sid):
                    antwort = backlog.k9_einschalten_mensch("gruender", backlog.MANGEL_SCHALTER, "Probe S-529")
                self.assertEqual(self.nein(antwort, "nur_gruender_terminal")["daten"]["weg"], "sitzung")
        self.assertFalse(backlog.schalter_an(backlog.MANGEL_SCHALTER))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM k9_schalter WHERE schalter = ?", (backlog.MANGEL_SCHALTER,)).fetchone()[0], 0)


class MangelWirkung(AbnahmeTest):
    """S-529 (Eintrag 098): Wirkung einer zugestimmten Verschiebung (`backlog.mangel_offen`) und der Rückweg."""

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.MANGEL_SCHALTER, "Probe S-529"))
        self.feature = self.feature_bereit()
        self.von, self.nach = self.story_bereit(self.feature, freigeben=False), self.story_bereit(self.feature, freigeben=False)

    verschieben, zustimmen = MangelVerschieben.verschieben, MangelVerschieben.zustimmen

    def offen(self, feature=None):
        with kern.lesen() as db:
            return [(z["id"], z["ziel_story"], z["ueberfaellig"]) for z in backlog.mangel_offen(db, feature or self.feature)]

    def setze(self, sql, *werte):
        with kern.transaktion() as db:
            db.execute(sql, werte)

    def test_s529_zugestimmter_mangel_haelt_bis_zur_abnahme_der_ziel_story(self):
        kennung = self.ok(self.verschieben())["id"]
        self.assertEqual(self.offen(), [], "ohne Zustimmung wirkt der Antrag nicht")
        self.ok(self.zustimmen(kennung))
        self.assertEqual(self.offen(), [(kennung, self.nach, False)])
        self.assertEqual(self.offen("F-999"), [], "ein anderes Feature hält er nicht")
        self.setze("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", self.nach)
        self.assertEqual(self.offen(), [], "erledigt mit der Abnahme der Ziel-Story")

    def test_s529_frist_vorbei_steht_im_stand(self):
        kennung = self.ok(self.verschieben())["id"]
        self.ok(self.zustimmen(kennung))
        for frist in ("2020-01-01", "unlesbar"):
            with self.subTest(frist=frist):
                self.setze("UPDATE mangel_verschiebungen SET frist = ? WHERE id = ?", frist, kennung)
                self.assertEqual(self.offen(), [(kennung, self.nach, True)], "die Sperre bleibt, die Frist ist vorbei (fail-closed)")

    def test_s529_rueckweg_verworfene_ziel_story(self):
        dritte = self.story_bereit(self.feature, freigeben=False)
        erster = self.ok(self.verschieben())["id"]
        self.ok(self.zustimmen(erster))
        self.nein(self.verschieben(ziel_story=dritte), "bereits_verschoben")
        self.setze("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", self.nach)
        self.assertEqual(self.offen(), [(erster, self.nach, False)], "verworfen hebt die Sperre nicht auf")
        zweiter = self.ok(self.verschieben(ziel_story=dritte))["id"]
        self.assertEqual(self.offen(), [(erster, self.nach, False)], "bis zur neuen Zustimmung hält die alte")
        self.ok(self.zustimmen(zweiter))
        self.assertEqual(self.offen(), [(zweiter, dritte, False)])

    def test_s529_rueckweg_frist_vorbei(self):
        dritte = self.story_bereit(self.feature, freigeben=False)
        erster = self.ok(self.verschieben())["id"]
        self.ok(self.zustimmen(erster))
        self.setze("UPDATE mangel_verschiebungen SET frist = '2020-01-01' WHERE id = ?", erster)
        zweiter = self.ok(self.verschieben(ziel_story=dritte, frist="2098-01-01"))["id"]
        self.ok(self.zustimmen(zweiter))
        self.assertEqual(self.offen(), [(zweiter, dritte, False)])

    def test_s529_negativ_erledigter_mangel_wird_nicht_neu_verschoben(self):
        dritte = self.story_bereit(self.feature, freigeben=False)
        erster = self.ok(self.verschieben())["id"]
        self.ok(self.zustimmen(erster))
        self.setze("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", self.nach)
        self.setze("UPDATE mangel_verschiebungen SET frist = '2020-01-01' WHERE id = ?", erster)
        self.assertEqual(self.nein(self.verschieben(ziel_story=dritte), "bereits_verschoben")["daten"]["id"], erster)
        self.assertEqual(self.offen(), [])

    def test_s529_negativ_zustimmung_oeffnet_erledigten_mangel_nicht(self):
        """Nachbesserung 0.19.11 (Befund 3): Nach vorbei gegangener Frist ist ein neuer Antrag erlaubt; ist die alte Ziel-Story danach doch abgenommen, ist der
        Mangel erledigt, und `mangel_zustimmen` verweigert `bereits_verschoben`, ohne Zustimmung und ohne neue Sperre. Am alten Stand gelingt sie."""
        dritte = self.story_bereit(self.feature, freigeben=False)
        erster = self.ok(self.verschieben())["id"]
        self.ok(self.zustimmen(erster))
        self.setze("UPDATE mangel_verschiebungen SET frist = '2020-01-01' WHERE id = ?", erster)
        zweiter = self.ok(self.verschieben(ziel_story=dritte, frist="2098-01-01"))["id"]
        self.setze("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", self.nach)
        daten = self.nein(self.zustimmen(zweiter), "bereits_verschoben")["daten"]
        self.assertEqual((daten["id"], daten["ziel_story"]), (erster, self.nach))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT zugestimmt_von FROM mangel_verschiebungen WHERE id = ?", (zweiter,)).fetchone()[0], "")
        self.assertEqual(self.offen(), [])
        self.assertEqual([e["ergebnis"] for e in self.kette() if e["art"] == "backlog.mangel_zustimmen" and e["daten"].get("id") == zweiter], [],
                         "keine Zustimmung in der Kette")

    def test_s529_schalter_aus_beendet_sperre_bei_verworfener_ziel_story(self):
        """Nachbesserung 0.19.11 (Befund 2): Ausgeschaltet verweigert `mangel_verschieben`; dann hält eine Verschiebung mit verworfener Ziel-Story nicht mehr,
        eine mit offener Ziel-Story (auch nach der Frist) weiter. Eingeschaltet hält die verworfene wieder, bis sie neu verschoben ist. Am alten Stand hielte
        sie auch ausgeschaltet, ohne Ausweg."""
        erster = self.ok(self.verschieben())["id"]
        self.ok(self.zustimmen(erster))
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.MANGEL_SCHALTER, "Rollback S-529"))
        self.setze("UPDATE mangel_verschiebungen SET frist = '2020-01-01' WHERE id = ?", erster)
        self.assertEqual(self.offen(), [(erster, self.nach, True)], "offene Ziel-Story: hält weiter, auch nach der Frist")
        self.nein(self.verschieben(), "mangel_verschieben_aus")
        self.setze("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", self.nach)
        self.assertEqual(self.offen(), [], "verworfen und Schalter aus: kein Rückweg, keine Sperre")
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.MANGEL_SCHALTER, "wieder an"))
        self.assertEqual(self.offen(), [(erster, self.nach, True)], "wieder an: die Sperre hält, der Rückweg steht offen")


class MangelFeatureAbnahme(KetteTest):
    """S-529 (Eintrag 098): Die Abnahme des Features verweigert `mangel_offen`, solange ein zugestimmter Mangel offen ist (Aufbau wie `KorrekturFeature`)."""

    bereit, abnehmen, lesen = KorrekturFeature.bereit, KorrekturFeature.abnehmen, KorrekturFeature.lesen

    def setUp(self):
        """Nachbesserung 0.19.11: Eine zugestimmte Verschiebung entsteht nur mit eingeschaltetem Schalter; die Tests hier prüfen die Sperre in diesem Stand.
        Den Stand mit Schalter aus prüft `test_s529_schalter_aus_verworfene_ziel_story_haelt_nicht`."""
        super().setUp()
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.MANGEL_SCHALTER, "Probe S-529"))

    def aufbau(self):
        """Ziel, abnehmbares Feature, seine abgenommene Story und eine verworfene zweite Story S-900 darunter."""
        z, f = self.bereit()
        with kern.transaktion() as db:
            story = db.execute("SELECT id FROM eintraege WHERE parent = ? AND ebene = 'story'", (f,)).fetchone()["id"]
            spalten = [s["name"] for s in db.execute("PRAGMA table_info(eintraege)")]
            zeile = {**dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()), "id": "S-900", "status": "verworfen"}
            db.execute(f"INSERT INTO eintraege ({', '.join(spalten)}) VALUES ({', '.join('?' * len(spalten))})", [zeile[s] for s in spalten])
        return z, f, story

    def mangel(self, z, story, ziel_story, muss, zugestimmt="einheit-a-po", kennung="MV-1"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO mangel_verschiebungen (id, mangel, story, ziel_story, schluessel, muss, frist, ziel, kriterien_sha256, von, ts, zugestimmt_von, "
                       "zugestimmt_ts) VALUES (?, 'M5-01', ?, ?, 's1', ?, '2099-01-01', ?, '', 'a1-po', ?, ?, ?)",
                       (kennung, story, ziel_story, muss, z, kern.jetzt_iso(), zugestimmt, kern.jetzt_iso() if zugestimmt else ""))

    def status(self, eintrag):
        return self.lesen("SELECT status FROM eintraege WHERE id = ?", eintrag)[0][0]

    def haelt(self, muss):
        z, f, story = self.aufbau()
        self.mangel(z, story, "S-900", muss.format(f=f))
        daten = self.nein(self.abnehmen(f), "mangel_offen")["daten"]
        self.assertEqual([(v["id"], v["ziel_story"], v["ueberfaellig"]) for v in daten["verschiebungen"]], [("MV-1", "S-900", False)])
        self.assertEqual(self.status(f), "bereit")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = 'S-900'")
        self.ok(self.abnehmen(f))
        self.assertEqual(self.status(f), "abgenommen")

    def test_s529_mangel_am_muss_des_features_haelt_die_abnahme(self):
        self.haelt("{f}:f1")

    def test_s529_mangel_mit_ziel_story_unter_dem_feature_haelt_die_abnahme(self):
        """Das Muss liegt anderswo; die Ziel-Story ist verworfen und liegt unter diesem Feature: Ohne die Sperre wäre der Mangel nach der Abnahme verloren."""
        self.haelt("F-999:f1")

    def test_s529_negativ_was_nicht_haelt(self):
        z, f, story = self.aufbau()
        self.mangel(z, story, "S-900", f"{f}:f1", zugestimmt="", kennung="MV-1")  # nicht zugestimmt
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET parent = ? WHERE id = 'S-900'", (z,))
        self.mangel(z, story, "S-900", "F-999:f1", kennung="MV-2")  # fremdes Muss, Ziel-Story nicht unter dem Feature
        with kern.lesen() as db:
            self.assertEqual(backlog.mangel_offen(db, f), [])
        self.ok(self.abnehmen(f))

    def test_s529_schalter_aus_verworfene_ziel_story_haelt_nicht(self):
        """Nachbesserung 0.19.11 (Befund 2): Ist der Schalter aus, gibt es keinen Rückweg (`mangel_verschieben_aus`); eine Verschiebung mit verworfener
        Ziel-Story hält das Feature dann nicht mehr. Eine mit offener Ziel-Story hält weiter, und die Weigerung nennt den Weg über Gruender statt
        `mangel_verschieben`. Am alten Stand verweigert auch die erste Abnahme `mangel_offen`."""
        z, f, story = self.aufbau()
        self.mangel(z, story, "S-900", f"{f}:f1")
        self.assertIn("`mangel_verschieben`", self.nein(self.abnehmen(f), "mangel_offen")["daten"]["ersatz"], "Schalter an: verworfen hält, Rückweg offen")
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", backlog.MANGEL_SCHALTER, "Rollback S-529"))
        with kern.transaktion() as db:
            self.assertEqual(backlog.mangel_offen(db, f), [], "verworfen und Schalter aus: ohne Rückweg keine Sperre")
            db.execute("UPDATE eintraege SET status = 'bereit' WHERE id = 'S-900'")
        with kern.lesen() as db, self.assertRaises(kern.Verweigert) as fehler:  # direkt am Tor: mit offener Ziel-Story hielte schon _kinder_abgenommen
            backlog._mangel_tor(db, f)
        self.assertEqual(fehler.exception.grund, "mangel_offen")
        daten = fehler.exception.daten
        self.assertEqual([v["id"] for v in daten["verschiebungen"]], ["MV-1"], "offene Ziel-Story: die Sperre bleibt (fail-closed)")
        self.assertNotIn("mangel_verschieben`", daten["ersatz"])
        self.assertIn("./firma verwerfen S-900", daten["ersatz"])
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = 'S-900'")
        self.ok(self.abnehmen(f))
        self.assertEqual(self.status(f), "abgenommen")


class SollSchrittUndZielabnahme(KetteTest):
    """S-533 (PL-32, Abschnitt 4.5): Ein offener Soll-Schritt hält die Zielabnahme nicht; jeder andere offene Schritt am Ziel hält."""

    def ziel_mit_schritt(self, stufe, art="messung", schluessel="k2"):
        """Ziel mit k1 (Muss, erfüllt) und k2 der Stufe `stufe`, dessen Kinder abgenommen sind, mit einem offenen Schritt der Plattform. (Ziel, AS-n)"""
        z = self.ziel([{"schluessel": "k1", "messbar": "Umsatz > 0", "pruefart": "zahl", "stufe": "muss"},
                       {"schluessel": "k2", "messbar": "Ton passt", "pruefart": "urteil", "stufe": stufe}])
        f = self.feature_bereit(z)
        self.story_abgenommen(f)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (f,))
            for k in ("k1", "k2") if stufe != "soll" else ("k1",):
                ergebnisse.ergebnis_schreiben(db, z, k, "erfuellt", "messung", "B-1", "gruender", wert="1")
            schritt = aussen.anlegen_intern(db, art, z, "Messung am Ziel", "Wert", kriterium=f"{z}:{schluessel}")["id"]
        return z, schritt

    def abnehmen(self, z):
        with self.als(None):
            return backlog.ziel_abnehmen_mensch("gruender", z)

    def test_s533_offener_soll_schritt_haelt_nicht(self):
        z, schritt = self.ziel_mit_schritt("soll")
        self.assertEqual(self.ok(self.abnehmen(z))["soll_offen"], [schritt])
        self.assertEqual(self.letzter("backlog.ziel_abnehmen_mensch")["daten"]["soll_offen"], [schritt])

    def test_s533_meldung_verlangt_den_soll_schritt_nicht(self):
        for stufe, verlangt in (("soll", False), ("muss", True)):
            with self.subTest(stufe=stufe):
                z, schritt = self.ziel_mit_schritt(stufe)
                with kern.transaktion() as db:
                    planung._abschluss_melden(db, db.execute("SELECT planung FROM planung_ziele WHERE ziel = ?", (z,)).fetchone()[0])
                    text = db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ? AND an = 'gruender' ORDER BY rowid DESC LIMIT 1", (z,)).fetchone()[0]
                self.assertIn(schritt, text)
                self.assertIs(f"Erst {schritt} entscheiden" in text, verlangt)
                self.assertIs("ohne Halt für die Abnahme" in text, not verlangt)

    def test_s533_negativ_jeder_andere_schritt_haelt(self):
        for stufe, art, schluessel in (("muss", "messung", "k2"), ("kann", "messung", "k2"), ("", "messung", "k2"), ("soll", "messung", "k9"),
                                       ("soll", "messung", "k1"), ("soll", "review", "k2"), ("soll", "probe", "k2")):
            with self.subTest(stufe=stufe, art=art, schluessel=schluessel):
                z, schritt = self.ziel_mit_schritt(stufe, art, schluessel)
                self.assertEqual(self.nein(self.abnehmen(z), "aussenschritt_offen")["daten"]["aussenschritt"], schritt)

    def test_s533_negativ_schritt_ohne_kriterium_haelt(self):
        z, schritt = self.ziel_mit_schritt("soll")
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET kriterium = '' WHERE id = ?", (schritt,))
        self.nein(self.abnehmen(z), "aussenschritt_offen")

    def test_s533_negativ_neue_fassung_muss_haelt(self):
        z, schritt = self.ziel_mit_schritt("soll")
        with kern.transaktion() as db:
            db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts, stufe) "
                       "VALUES (?, 'k2', 2, 'Ton passt', 'urteil', 'gruender', ?, 'muss')", (z, kern.jetzt_iso()))
        self.nein(self.abnehmen(z), "aussenschritt_offen")

    def test_s533_negativ_muss_neben_soll_haelt(self):
        z, _ = self.ziel_mit_schritt("soll")
        with kern.transaktion() as db:
            muss = aussen.anlegen_intern(db, "messung", z, "Messung am Ziel", "Wert", kriterium=f"{z}:k1")["id"]
        self.assertEqual(self.nein(self.abnehmen(z), "aussenschritt_offen")["daten"]["aussenschritt"], muss)
