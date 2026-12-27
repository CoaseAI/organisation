"""O175 (OPL-175, BEFUND-O168s): Ausgleichszeile REVERTED in der Nachweiskette.

`kern._eintrag_schreiben` hängt die Zeile an (fsync), bevor UPDATE `nachweis_kopf` und COMMIT laufen. Scheitert danach die Transaktion, stand bis O175 eine
DECIDED-Zeile in der Kette, deren Wirkung zurückgerollt war, und der Kopf fehlte. Seit O175 hängt der Kern zentral eine Ausgleichszeile an (`kern.AUSGLEICH`),
die per seq und Hash auf die Zeile ohne Commit zeigt; der Kettenprüfer kennt sie, und die zurückgenommene Zeile zählt nicht als wirksame Entscheidung.
Echte Wege: `nachweis.entscheidung_buchen` (Verb mit `@kern.werkzeug`), `kern.transaktion`, `kern.nachweis`, `kern.kette_pruefen`."""
import contextlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import textwrap
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import kern
import nachweis

ARGS = dict(titel="T", optionen=["a", "b"], entscheidung="a", begruendung="weil", erwartung="besser", stichtag="2026-12-01", quellen=["Q1"], bezug="S-401")
BUCHEN = "nachweis.entscheidung_buchen"
REVERTED = "REVERTED"  # wörtlich, damit die Tests am alten Stand an ihrer Zusicherung scheitern und nicht am fehlenden Namen


class _Verbindung:
    """Verbindung, deren nächstes COMMIT scheitert, sobald `zustand['scharf']` gesetzt ist (wie SQLITE_BUSY oder ein I/O-Fehler beim COMMIT).
    `zustand['wirkt']`: das COMMIT läuft erst und scheitert danach (die Wirkung steht, die Antwort sagt Fehler)."""

    def __init__(self, db, zustand):
        self._db, self._zustand = db, zustand

    def execute(self, sql, *argumente):
        if sql == "COMMIT" and self._zustand.get("scharf"):
            self._zustand["scharf"] = False
            self._zustand["gescheitert"] = self._zustand.get("gescheitert", 0) + 1
            if self._zustand.get("wirkt"):
                self._db.execute(sql, *argumente)
            raise sqlite3.OperationalError("disk I/O error")
        return self._db.execute(sql, *argumente)

    def __getattr__(self, name):
        return getattr(self._db, name)


class O175Test(FirmaTest):
    START = True  # eine committete Zeile vorab: Die Kette hat einen Kopf (Normalfall jeder Firma)

    def setUp(self):
        super().setUp()
        if self.START:
            kern.nachweis("test.o175.start")

    def buchen(self):
        return nachweis.entscheidung_buchen("unternehmen", **ARGS)

    @contextmanager
    def commit_scheitert(self, art=BUCHEN, wirkt=False):
        """Das COMMIT der Transaktion, die eine Zeile dieser Art angehängt hat, scheitert (echtes COMMIT, nicht der Nachweis)."""
        zustand = {"wirkt": wirkt}
        echt_verbinden, echt_schreiben = kern.verbinden, kern._eintrag_schreiben

        def schreiben(db, eintrag):
            echt_schreiben(db, eintrag)
            if eintrag["art"] == art and eintrag["ergebnis"] == "DECIDED":
                zustand["scharf"] = True

        with mock.patch.object(kern, "verbinden", lambda: _Verbindung(echt_verbinden(), zustand)), mock.patch.object(kern, "_eintrag_schreiben", schreiben):
            yield zustand

    @contextmanager
    def fehler_nach_dem_anhaengen(self, art=BUCHEN):
        """Nach `_eintrag_schreiben` (Zeile und Kopf in der Transaktion) wirft die Datenbank, einmal, wie im Befund (sqlite3.OperationalError)."""
        echt, zustand = kern._eintrag_schreiben, {"geworfen": 0}

        def schreiben(db, eintrag):
            echt(db, eintrag)
            if eintrag["art"] == art and not zustand["geworfen"]:
                zustand["geworfen"] += 1
                raise sqlite3.OperationalError("database is locked")
        with mock.patch.object(kern, "_eintrag_schreiben", schreiben):
            yield zustand

    def entscheidungen(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM entscheidungen").fetchone()[0]

    def kopf(self):
        with kern.lesen() as db:
            zeile = db.execute("SELECT seq, hash FROM nachweis_kopf WHERE id = 1").fetchone()
        return (zeile["seq"], zeile["hash"]) if zeile else None

    def nach(self, eintrag):
        """Die Zeilen der Kette hinter `eintrag`."""
        return [e for e in self.kette() if e["seq"] > eintrag["seq"]]

    def gescheitert_buchen(self, weg):
        """Bucht unter dem Fehler `weg` und liefert (Antwort, die DECIDED-Zeile ohne Commit, die Zeilen danach)."""
        vorher = len(self.kette())
        with weg():
            antwort = self.buchen()
        neu = self.kette()[vorher:]
        zeile = next(e for e in neu if e["art"] == BUCHEN and e["ergebnis"] == "DECIDED")
        return antwort, zeile, [e for e in neu if e["seq"] > zeile["seq"]]


class O175K1K2Ausgleich(O175Test):
    """k1, k2: Scheitert nach dem Anhängen UPDATE oder COMMIT, folgt eine Ausgleichszeile REVERTED mit Verweis; das Verb meldet REFUSED, die Wirkung ist
    zurückgerollt. Am alten Stand stand hinter der DECIDED-Zeile nur die REFUSED-Zeile, darum ist jeder Test hier dort rot."""

    def pruefen(self, antwort, zeile, danach):
        self.nein(antwort, "interner_fehler:OperationalError")
        self.assertEqual(self.entscheidungen(), 0, "die Wirkung ist zurückgerollt")
        self.assertEqual([(e["art"], e["ergebnis"]) for e in danach], [("kern.ausgleich", REVERTED), (BUCHEN, "REFUSED")])
        ausgleich = danach[0]
        self.assertEqual(ausgleich["vorher"], zeile["hash"], "die Ausgleichszeile folgt in der Kette unmittelbar")
        self.assertEqual(ausgleich["daten"]["zurueckgenommen"], [{"seq": zeile["seq"], "hash": zeile["hash"], "art": BUCHEN, "ergebnis": "DECIDED"}])
        self.assertEqual(ausgleich["daten"]["kopf"], zeile["seq"] - 1)
        self.assertEqual((ausgleich["agent"], ausgleich["art_akteur"], ausgleich["fuer"]), ("kern", "plattform", "stabs-agent"))
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s175_k2_commit_scheitert_kette_mit_zeile_und_reverted(self):
        antwort, zeile, danach = self.gescheitert_buchen(self.commit_scheitert)
        self.pruefen(antwort, zeile, danach)

    def test_s175_k2_operational_error_nach_eintrag_schreiben(self):
        antwort, zeile, danach = self.gescheitert_buchen(self.fehler_nach_dem_anhaengen)
        self.pruefen(antwort, zeile, danach)
        self.ok(self.buchen())  # Gegenprobe: ohne Fehler bucht dasselbe Verb, ohne weitere Ausgleichszeile
        self.assertEqual(self.entscheidungen(), 1)
        self.assertEqual([e["ergebnis"] for e in self.kette()].count(REVERTED), 1)

    def test_s175_k1_append_only_die_zeilen_davor_bleiben(self):
        self.ok(self.buchen())
        vorher = kern.nachweis_pfad().read_bytes()
        antwort, zeile, danach = self.gescheitert_buchen(self.fehler_nach_dem_anhaengen)
        jetzt = kern.nachweis_pfad().read_bytes()
        self.assertTrue(jetzt.startswith(vorher), "nur angehängt")
        self.assertIn(zeile, self.kette(), "die zurückgenommene Zeile bleibt stehen")
        self.assertEqual(danach[0]["ergebnis"], REVERTED)

    def test_s175_k1_zentral_jede_transaktion_mit_ruecknahme(self):
        """Nicht je Verb: Jede Transaktion aus `kern.transaktion`, die nach dem Nachweis zurückgerollt wird (Ausnahme oder Weigerung), bekommt den Ausgleich."""
        for fehler in (RuntimeError("danach"), kern.Verweigert("spaet_verweigert")):
            with self.subTest(fehler=type(fehler).__name__):
                with self.assertRaises(type(fehler)), kern.transaktion() as db:
                    kern.neue_id(db, "TESTO")
                    zeile = kern.nachweis("test.o175", {"x": 1}, db=db)
                    raise fehler
                danach = self.nach(zeile)
                self.assertEqual([(e["art"], e["ergebnis"]) for e in danach], [("kern.ausgleich", REVERTED)])
                self.assertEqual(danach[0]["daten"]["zurueckgenommen"][0]["seq"], zeile["seq"])
                with kern.lesen() as db:
                    self.assertIsNone(db.execute("SELECT wert FROM zaehler WHERE name = 'TESTO'").fetchone(), "die Wirkung ist zurückgerollt")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s175_k1_mehrere_zeilen_einer_transaktion_eine_ausgleichszeile(self):
        with self.assertRaises(RuntimeError), kern.transaktion() as db:
            erste = kern.nachweis("test.o175.a", db=db)
            zweite = kern.nachweis("test.o175.b", db=db)
            raise RuntimeError("danach")
        danach = self.nach(zweite)
        self.assertEqual(len(danach), 1)
        self.assertEqual([(z["seq"], z["hash"]) for z in danach[0]["daten"]["zurueckgenommen"]],
                         [(erste["seq"], erste["hash"]), (zweite["seq"], zweite["hash"])])

    def test_s175_k1_commit_wirkte_doch_kein_ausgleich(self):
        """Läuft das COMMIT und meldet erst danach einen Fehler, steht der Kopf auf der Zeile: Sie ist wirksam, nichts wird ausgeglichen."""
        antwort, zeile, danach = self.gescheitert_buchen(lambda: self.commit_scheitert(wirkt=True))
        self.nein(antwort, "interner_fehler:OperationalError")
        self.assertEqual(self.entscheidungen(), 1)
        self.assertEqual([e["ergebnis"] for e in danach], ["REFUSED"])
        self.assertIn(zeile, kern.wirksame_nachweise())

    def test_s175_k1_abgebrochener_prozess_wird_ausgeglichen(self):
        """Ein Prozess hängt an und endet ohne COMMIT (hart beendet). Der nächste Nachweis gleicht unter der Sperre zuerst aus."""
        skript = textwrap.dedent(f"""
            import os, sys
            sys.path.insert(0, {str(PLATTFORMEN_ORDNER)!r})
            import kern
            db = kern.verbinden()
            db.execute("BEGIN IMMEDIATE")
            kern.nachweis("test.o175.abbruch", {{"x": 1}}, db=db)
            os._exit(0)
        """)
        self.assertEqual(subprocess.run([sys.executable, "-c", skript], env=dict(os.environ), timeout=120).returncode, 0)
        abbruch = self.kette()[-1]
        self.assertEqual(abbruch["art"], "test.o175.abbruch")
        self.assertEqual(kern.kette_pruefen()["fehler"], "kette länger als kopf: zeile ohne commit und ohne ausgleich")
        neu = kern.nachweis("test.o175.danach")
        self.assertEqual([(e["art"], e["ergebnis"]) for e in self.nach(abbruch)], [("kern.ausgleich", REVERTED), ("test.o175.danach", "DECIDED")])
        self.assertEqual(self.nach(abbruch)[0]["daten"]["zurueckgenommen"][0]["hash"], abbruch["hash"])
        self.assertEqual(self.kopf(), (neu["seq"], neu["hash"]))
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s175_k1_negativ_reverted_schreibt_nur_der_kern(self):
        """Weigerung `ausgleich_nur_kern`: Kein Aufrufer schreibt eine Zeile mit Ergebnis REVERTED; nichts wird angehängt."""
        vorher = self.kette()
        with self.assertRaises(kern.Verweigert) as weigerung:
            kern.nachweis("test.o175", {"zurueckgenommen": [{"seq": 1, "hash": "0" * 64}]}, ergebnis=REVERTED)
        self.assertEqual(weigerung.exception.grund, "ausgleich_nur_kern")
        self.assertEqual(self.kette(), vorher)
        kern.nachweis("test.o175", {"x": 1})  # Gegenprobe: jedes andere Ergebnis geht
        self.assertEqual(len(self.kette()), len(vorher) + 1)


class O175K3Pruefer(O175Test):
    """k3: Der Kettenprüfer nimmt die Ausgleichszeile als gültig, die zurückgenommene Zeile ist keine wirksame Entscheidung."""

    def test_s175_k3_kette_intakt_und_zeile_nicht_wirksam(self):
        antwort, zeile, danach = self.gescheitert_buchen(self.fehler_nach_dem_anhaengen)
        self.nein(antwort)
        self.assertEqual(kern.kette_pruefen(), {"ok": True, "eintraege": self.kette()[-1]["seq"], "kopf": self.kette()[-1]["hash"], "fehler": ""})
        self.assertTrue(self.ok(nachweis.kette_pruefen())["ok"], "auch das Werkzeug kette_pruefen")
        self.assertIn((zeile["seq"], zeile["hash"]), kern.zurueckgenommen())
        wirksam = kern.wirksame_nachweise()
        self.assertNotIn(zeile, wirksam)
        self.assertNotIn(REVERTED, [e["ergebnis"] for e in wirksam])
        kennung = zeile["daten"]["id"]
        self.assertEqual(kern.nachweis_zeile(BUCHEN, kennung), {}, "die zurückgenommene Zeile zählt nicht")
        self.assertEqual(nachweis.auskunft_luecken(danach[0]), [], "die Ausgleichszeile beantwortet wer, für wen, was, wann, wie")
        neu = self.ok(self.buchen())["id"]  # Gegenprobe: die Nummer ist mit der Wirkung zurückgerollt, die neue Buchung zählt
        self.assertEqual(neu, kennung)
        self.assertEqual(kern.nachweis_zeile(BUCHEN, kennung)["seq"], self.letzter(BUCHEN)["seq"])

    def test_s175_k3_negativ_ausgleich_ohne_bezug(self):
        """Eine Ausgleichszeile, die keine frühere Zeile mit genau diesem Hash nennt, macht die Kette ungültig."""
        erste = kern.nachweis("test.o175")
        for daten in ({"zurueckgenommen": [{"seq": erste["seq"], "hash": "0" * 64}]}, {"zurueckgenommen": [{"seq": erste["seq"] + 5, "hash": erste["hash"]}]},
                      {"zurueckgenommen": []}, {}):
            with self.subTest(daten=daten):
                pfad = kern.nachweis_pfad()
                vorher = pfad.read_bytes()
                with kern.transaktion() as db:
                    gefaelscht = kern._eintrag_bauen(kern._letzter_eintrag(), kern.kontext(), "kern.ausgleich", daten, REVERTED, "kern")
                    kern._eintrag_schreiben(db, gefaelscht)
                ergebnis = kern.kette_pruefen()
                self.assertFalse(ergebnis["ok"])
                self.assertIn("ausgleich ohne bezug", ergebnis["fehler"])
                pfad.write_bytes(vorher)
                with kern.transaktion() as db:
                    kern._kopf_setzen(db, erste)
        self.assertTrue(kern.kette_pruefen()["ok"], "Gegenprobe: ohne die gefälschte Zeile heil")

    def test_s175_k3_zurueckgenommener_sitzungsstart_belegt_keine_sitzung(self):
        mensch = {**kern.plattform_kontext("launcher"), "agent": "mensch:gruender", "art_akteur": "mensch", "herkunft": "terminal", "beleg": "tty",
                  "mensch": "mensch:gruender"}
        with kern.im_kontext(mensch):
            with self.assertRaises(RuntimeError), kern.transaktion() as db:
                kern.nachweis("launcher.interaktiv", {"sitzung": "sitz-o175", "agent": "stabs-agent"}, akteur="mensch:gruender", db=db)
                raise RuntimeError("Start scheitert")
        self.assertEqual(self.kette()[-1]["ergebnis"], REVERTED)
        self.assertFalse(kern._sitzung_gebucht("sitz-o175", "stabs-agent"))
        with kern.im_kontext(mensch):  # Gegenprobe: committet belegt dieselbe Zeile die Sitzung
            kern.nachweis("launcher.interaktiv", {"sitzung": "sitz-o175", "agent": "stabs-agent"}, akteur="mensch:gruender")
        self.assertTrue(kern._sitzung_gebucht("sitz-o175", "stabs-agent"))


class O175K4Kopf(O175Test):
    """k4: Nach dem Ausgleich steht der Kopf auf der letzten Zeile der Kette."""

    def test_s175_k4_kopf_gleich_der_ausgleichszeile(self):
        with self.assertRaises(RuntimeError), kern.transaktion() as db:
            kern.nachweis("test.o175", db=db)
            raise RuntimeError("danach")
        letzte = self.kette()[-1]
        self.assertEqual(letzte["ergebnis"], REVERTED)
        self.assertEqual(self.kopf(), (letzte["seq"], letzte["hash"]))
        ergebnis = kern.kette_pruefen()
        self.assertEqual((ergebnis["eintraege"], ergebnis["kopf"]), self.kopf())

    def test_s175_k4_kopf_nach_verb_und_naechster_zeile(self):
        self.gescheitert_buchen(self.commit_scheitert)
        letzte = self.kette()[-1]
        self.assertEqual(self.kopf(), (letzte["seq"], letzte["hash"]))
        self.assertEqual([e["ergebnis"] for e in self.kette()[-2:]], [REVERTED, "REFUSED"])
        neu = kern.nachweis("test.o175.danach")
        self.assertEqual(self.kopf(), (neu["seq"], neu["hash"]))


class O175K4ErsteZeile(O175Test):
    """k4 ohne Kopf: Scheitert schon die erste Transaktion der Kette, gleicht der Kern bis zu ihrer ersten Zeile aus, der Kopf steht danach auf der
    Ausgleichszeile."""
    START = False

    def test_s175_k4_erste_transaktion_der_kette_scheitert(self):
        self.assertIsNone(self.kopf())
        with self.assertRaises(RuntimeError), kern.transaktion() as db:
            erste = kern.nachweis("test.o175", db=db)
            raise RuntimeError("danach")
        ausgleich = self.nach(erste)
        self.assertEqual([(e["ergebnis"], e["daten"]["kopf"]) for e in ausgleich], [(REVERTED, erste["seq"] - 1)])
        self.assertEqual(self.kopf(), (ausgleich[0]["seq"], ausgleich[0]["hash"]))
        self.assertTrue(kern.kette_pruefen()["ok"])


class O175K5FailClosed(O175Test):
    """k5: Scheitert auch die Ausgleichszeile, bleibt die Lücke sichtbar (Kettenprüfer), und keine spätere Zeile schließt sie still."""

    @contextmanager
    def ausgleich_scheitert(self):
        echt = kern._zeile_anhaengen

        def anhaengen(eintrag):
            if eintrag["ergebnis"] == REVERTED:
                raise OSError("Platte voll")
            return echt(eintrag)
        with mock.patch.object(kern, "_zeile_anhaengen", anhaengen):
            yield

    def test_s175_k5_ausgleich_scheitert_luecke_gemeldet_und_nichts_heilt_still(self):
        # Gegenprobe vorab: Während ein Schreiber die Sperre hält, ist eine Zeile ohne Kopf normal und kein Befund.
        with kern.transaktion() as db:
            kern.nachweis("test.o175.offen", db=db)
            self.assertTrue(kern.kette_pruefen()["ok"], "kein falscher Alarm bei einem laufenden Schreiber")
        with self.ausgleich_scheitert():
            antwort, zeile, danach = self.gescheitert_buchen(self.fehler_nach_dem_anhaengen)
            self.nein(antwort, "interner_fehler:OperationalError")
            self.assertEqual(self.entscheidungen(), 0, "die Wirkung ist zurückgerollt")
            self.assertEqual(danach, [], "weder Ausgleich noch REFUSED-Zeile: hinter der Lücke wird nichts geschrieben")
            ergebnis = kern.kette_pruefen()
            self.assertFalse(ergebnis["ok"])
            self.assertEqual(ergebnis["fehler"], kern.LUECKE_FEHLER)
            with self.assertRaises(OSError):
                kern.nachweis("test.o175.danach")
            self.assertEqual(self.kette()[-1], zeile, "fail-closed: keine Zeile hinter der Lücke")
            self.assertFalse(kern.kette_pruefen()["ok"])
        neu = kern.nachweis("test.o175.danach")  # die Platte ist wieder frei: der nächste Nachweis gleicht zuerst aus
        self.assertEqual([(e["art"], e["ergebnis"]) for e in self.nach(zeile)], [("kern.ausgleich", REVERTED), ("test.o175.danach", "DECIDED")])
        self.assertIn((zeile["seq"], zeile["hash"]), kern.zurueckgenommen())
        self.assertEqual(self.kopf(), (neu["seq"], neu["hash"]))
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s175_k5_ausgleich_ohne_commit_wird_mit_ausgeglichen(self):
        """Wird die Ausgleichszeile angehängt, aber ihr COMMIT scheitert, nimmt die nächste sie mit: Verweis auf die ursprüngliche Zeile, nicht auf den Ausgleich."""
        echt = kern._kopf_setzen
        zustand = {"einmal": True}

        def kopf_setzen(db, eintrag):
            if eintrag["ergebnis"] == REVERTED and zustand["einmal"]:
                zustand["einmal"] = False
                raise sqlite3.OperationalError("disk I/O error")
            return echt(db, eintrag)
        with mock.patch.object(kern, "_kopf_setzen", kopf_setzen), self.assertRaises(RuntimeError), kern.transaktion() as db:
            zeile = kern.nachweis("test.o175", db=db)
            raise RuntimeError("danach")
        self.assertEqual([e["ergebnis"] for e in self.nach(zeile)], [REVERTED])
        self.assertEqual(kern.kette_pruefen()["fehler"], kern.LUECKE_FEHLER)
        kern.nachweis("test.o175.danach")
        ausgleiche = [e for e in self.nach(zeile) if e["ergebnis"] == REVERTED]
        self.assertEqual(len(ausgleiche), 2)
        self.assertEqual([z["seq"] for z in ausgleiche[1]["daten"]["zurueckgenommen"]], [zeile["seq"]])
        self.assertTrue(kern.kette_pruefen()["ok"])


class O175Doku(unittest.TestCase):
    """k6: CHANGELOG O175 ganz oben, Abschnitte in OFFEN (jede Zeile mit „Wer handelt:“) und SCHNITTSTELLEN; O165g-1 erledigt (k7)."""

    def test_s175_k6_schnittstellen(self):
        """CHANGELOG und OFFEN prüft internes Dokument."""
        schnitt = (PLATTFORMEN_ORDNER / "SCHNITTSTELLEN.md").read_text(encoding="utf-8")
        abschnitt = schnitt.split("## O175 ", 1)[1].split("\n## ", 1)[0]
        for teil in ("`kern.AUSGLEICH`", "`kern.AUSGLEICH_ART`", "`kern.zurueckgenommen(eintraege=None)`", "`kern.wirksame_nachweise(eintraege=None)`",
                     "`ausgleich_nur_kern`", "`kern.LUECKE_FEHLER`", "`weckt`"):
            with self.subTest(schnittstellen=teil):
                self.assertIn(teil, abschnitt)


# --- O175r: Schranke für den automatischen Ausgleich ------------------------------------------------------------------------------------------------------

ABBRUCH_ROH = """
    import os, sys
    sys.path.insert(0, {ort!r})
    import kern
    db = kern.verbinden()
    db.execute("BEGIN IMMEDIATE")
    kern.nachweis({art!r}, {{"x": 1}}, db=db)
    os._exit(0)
"""
ABBRUCH_TRANSAKTION = """
    import os, sys
    sys.path.insert(0, {ort!r})
    import kern
    with kern.transaktion() as db:
        kern.nachweis({art!r}, {{"x": 1}}, db=db)
        os._exit(0)
"""


class O175rTest(O175Test):
    def abbrechen(self, art, vorlage=ABBRUCH_ROH):
        """Ein eigener Prozess hängt eine Zeile an und endet hart ohne COMMIT. Liefert die Zeile."""
        skript = textwrap.dedent(vorlage.format(ort=str(PLATTFORMEN_ORDNER), art=art))
        self.assertEqual(subprocess.run([sys.executable, "-c", skript], env=dict(os.environ), timeout=120).returncode, 0)
        zeile = self.kette()[-1]
        self.assertEqual(zeile["art"], art)
        return zeile

    def reverted(self):
        return [e for e in self.kette() if e["ergebnis"] == REVERTED]

    def luecke(self, von, bis):
        """Der nächste Nachweis verweigert `kette_luecke` mit der Spanne und schreibt nichts, auch nicht über ein Verb (keine REFUSED-Zeile)."""
        kette, kopf, reverted = kern.nachweis_pfad().read_bytes(), self.kopf(), self.reverted()
        with self.assertRaises(kern.Verweigert) as weigerung:
            kern.nachweis("test.o175r.danach")
        self.assertEqual(weigerung.exception.grund, "kette_luecke")
        self.assertEqual((weigerung.exception.daten["von"], weigerung.exception.daten["bis"]), (von, bis))
        with contextlib.redirect_stderr(io.StringIO()):
            antwort = self.buchen()
        self.assertEqual(self.nein(antwort, "kette_luecke")["daten"]["von"], von)
        self.assertEqual(kern.nachweis_pfad().read_bytes(), kette, "keine Zeile, auch keine REFUSED-Zeile")
        self.assertEqual(self.kopf(), kopf)
        self.assertEqual(self.reverted(), reverted, "kein neues REVERTED")
        self.assertEqual(kern.kette_pruefen()["fehler"], kern.LUECKE_FEHLER)
        return weigerung.exception


class O175rSchranke(O175rTest):
    """k2: Der Kern gleicht nur die Zeilen genau eines ausstehenden Schreibvorgangs aus; sonst `kette_luecke` mit der seq-Spanne, nichts geschrieben. Am alten
    Stand glich der nächste Nachweis jede Lücke als REVERTED aus, darum ist jeder Test hier dort rot."""

    def test_s175r_k3b_db_von_hand_auf_alten_stand_kette_luecke(self):
        """(b) Die Sicherungsdatei direkt über die DB kopiert, ohne `sicherung wiederherstellen`: kein REVERTED, `kette_luecke`, Kette und DB unverändert."""
        alt = kern.home() / "handsicherung.sqlite"
        with kern.lesen() as db:
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            ziel = sqlite3.connect(alt)
            try:
                db.backup(ziel)
                ziel.execute("PRAGMA journal_mode=DELETE")
            finally:
                ziel.close()
        kopf_alt = self.kopf()
        self.ok(self.buchen())
        self.ok(self.buchen())
        self.assertEqual(self.entscheidungen(), 2)
        letzte = self.kette()[-1]["seq"]
        with kern.lesen() as db:
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        kern.db_pfad().write_bytes(alt.read_bytes())
        for rest in ("-wal", "-shm"):
            Path(str(kern.db_pfad()) + rest).unlink(missing_ok=True)
        self.assertEqual(self.kopf(), kopf_alt)
        db_vorher = self.inhalt(alt)
        weigerung = self.luecke(kopf_alt[0] + 1, letzte)
        self.assertGreater(weigerung.daten["schreibvorgaenge"], 1)
        self.assertEqual(self.reverted(), [], "nicht REVERTED")
        self.assertEqual(self.entscheidungen(), 0, "die DB bleibt auf dem alten Stand")
        self.assertEqual(self.inhalt(kern.db_pfad()), db_vorher, "DB unverändert")

    @staticmethod
    def inhalt(pfad):
        db = sqlite3.connect(pfad)
        try:
            return list(db.iterdump())
        finally:
            db.close()

    def test_s175r_k2_negativ_zwei_prozesse_ohne_kennung(self):
        """Zwei hart beendete Prozesse ohne Transaktionskennung (eigenes BEGIN) hinterlassen je eine Zeile: zwei Schreibvorgänge, kein Ausgleich."""
        erste = self.abbrechen("test.o175r.eins")
        zweite = self.abbrechen("test.o175r.zwei")
        self.assertNotIn("transaktion", erste["wie"])
        self.assertNotEqual(erste["wie"]["pid"], zweite["wie"]["pid"])
        self.assertEqual(self.luecke(erste["seq"], zweite["seq"]).daten["schreibvorgaenge"], 2)

    def test_s175r_k2_negativ_mehr_zeilen_als_die_obergrenze(self):
        """Ein Schreibvorgang mit mehr Zeilen als `kern.AUSGLEICH_HOECHSTENS` wird nicht ausgeglichen; mit genau der Obergrenze schon (Gegenprobe)."""
        with mock.patch.object(kern, "AUSGLEICH_HOECHSTENS", 2), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(RuntimeError), kern.transaktion() as db:
                a = kern.nachweis("test.o175r.a", db=db)
                kern.nachweis("test.o175r.b", db=db)
                raise RuntimeError("danach")
            self.assertEqual([e["ergebnis"] for e in self.nach(a)][-1], REVERTED, "Gegenprobe: zwei Zeilen gehen")
            with self.assertRaises(RuntimeError), kern.transaktion() as db:
                c = kern.nachweis("test.o175r.c", db=db)
                kern.nachweis("test.o175r.d", db=db)
                e = kern.nachweis("test.o175r.e", db=db)
                raise RuntimeError("danach")
            self.assertEqual(self.luecke(c["seq"], e["seq"]).daten["zeilen"], 3)

    def test_s175r_k2_kennung_je_transaktion_append_only(self):
        """Jede Zeile einer Transaktion trägt dieselbe `wie.transaktion`, die nächste Transaktion eine andere; die Zeilen davor bleiben byte-gleich."""
        vorher = kern.nachweis_pfad().read_bytes()
        with kern.transaktion() as db:
            a = kern.nachweis("test.o175r.a", db=db)
            b = kern.nachweis("test.o175r.b", db=db)
        c = kern.nachweis("test.o175r.c")
        self.assertTrue(kern.nachweis_pfad().read_bytes().startswith(vorher))
        self.assertRegex(a["wie"]["transaktion"], r"^[0-9a-f]{16}$")
        self.assertEqual(a["wie"]["transaktion"], b["wie"]["transaktion"])
        self.assertNotEqual(a["wie"]["transaktion"], c["wie"]["transaktion"])
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s175r_k3c_hart_beendet_eine_zeile_wird_ausgeglichen(self):
        """(c), U1: Ein hart beendeter Prozess mit genau einer hängenden Zeile (ein Schreibvorgang, mit Kennung) wird weiter ausgeglichen."""
        abbruch = self.abbrechen("test.o175r.abbruch", ABBRUCH_TRANSAKTION)
        self.assertRegex(abbruch["wie"]["transaktion"], r"^[0-9a-f]{16}$")
        neu = kern.nachweis("test.o175r.danach")
        self.assertEqual([(e["art"], e["ergebnis"]) for e in self.nach(abbruch)], [("kern.ausgleich", REVERTED), ("test.o175r.danach", "DECIDED")])
        self.assertEqual(self.nach(abbruch)[0]["daten"]["zurueckgenommen"][0]["hash"], abbruch["hash"])
        self.assertEqual(self.nach(abbruch)[0]["wie"]["transaktion"], neu["wie"]["transaktion"], "der Ausgleich gehört zum Schreibvorgang danach")
        self.assertEqual(self.kopf(), (neu["seq"], neu["hash"]))
        self.assertTrue(kern.kette_pruefen()["ok"])


class O175rLesen(O175Test):
    """k4: `nachweis.eintrag_lesen` markiert eine zurückgenommene Zeile; am alten Stand lieferte es sie ohne Kennzeichen als DECIDED."""

    def test_s175r_k4_eintrag_lesen_markiert_reverted(self):
        antwort, zeile, danach = self.gescheitert_buchen(self.fehler_nach_dem_anhaengen)
        self.nein(antwort)
        gelesen = self.ok(nachweis.eintrag_lesen(seq=zeile["seq"]))["eintraege"][0]
        self.assertEqual(gelesen["zurueckgenommen"], {"ergebnis": REVERTED, "ausgleich": danach[0]["seq"]})
        self.assertEqual({k: v for k, v in gelesen.items() if k != "zurueckgenommen"}, zeile, "die Zeile selbst bleibt, wie sie in der Kette steht")
        je_art = self.ok(nachweis.eintrag_lesen(art=BUCHEN))["eintraege"]
        self.assertIn("zurueckgenommen", next(e for e in je_art if e["seq"] == zeile["seq"]))
        self.assertNotIn("zurueckgenommen", next(e for e in je_art if e["ergebnis"] == "REFUSED"), "Gegenprobe: eine wirksame Zeile trägt nichts")
        self.assertNotIn("zurueckgenommen", self.ok(nachweis.eintrag_lesen(letzte=1))["eintraege"][0])


class O175rDoku(unittest.TestCase):
    """k6: CHANGELOG O175r ganz oben, Abschnitt O175r in OFFEN (jede Zeile mit „Wer handelt:“, O175-7 nachgezogen) und SCHNITTSTELLEN."""

    def test_s175r_k6_schnittstellen(self):
        """CHANGELOG und OFFEN prüft internes Dokument."""
        schnitt = (PLATTFORMEN_ORDNER / "SCHNITTSTELLEN.md").read_text(encoding="utf-8")
        abschnitt = schnitt.split("## O175r ", 1)[1].split("\n## ", 1)[0]
        for teil in ("`kette_luecke`", "`kern.LUECKE`", "`kern.AUSGLEICH_HOECHSTENS`", "`wie.transaktion`", "Reparatur", "`nachweis.eintrag_lesen`"):
            with self.subTest(schnittstellen=teil):
                self.assertIn(teil, abschnitt)


# --- O175s: hängende Ausgleichszeilen sperren die Kette nicht ---------------------------------------------------------------------------------------------

class O175sTest(O175rTest):
    @contextmanager
    def ausgleich_scheitert(self, mal):
        """`kern._kopf_setzen` scheitert für die nächsten `mal` Ausgleichszeilen (wie DB busy oder I/O beim Setzen des Kopfs), danach nicht mehr."""
        echt, zustand = kern._kopf_setzen, {"rest": mal, "gescheitert": 0}

        def kopf_setzen(db, eintrag):
            if eintrag["ergebnis"] == REVERTED and zustand["rest"] > 0:
                zustand["rest"] -= 1
                zustand["gescheitert"] += 1
                raise sqlite3.OperationalError("disk I/O error")
            return echt(db, eintrag)
        with mock.patch.object(kern, "_kopf_setzen", kopf_setzen), contextlib.redirect_stderr(io.StringIO()):
            yield zustand

    def haengen(self, mal, zeilen=1):
        """Ein Schreibvorgang mit `zeilen` Zeilen ohne Commit, danach `mal` gescheiterte Ausgleiche: der erste aus der Rücknahme der Transaktion, die
        weiteren aus `kern._ausgleich_nachholen`. Liefert (die Zeilen des Schreibvorgangs, die hängenden Ausgleichszeilen)."""
        with self.ausgleich_scheitert(mal) as zustand:
            with self.assertRaises(RuntimeError), kern.transaktion() as db:
                echte = [kern.nachweis(f"test.o175s.t{i}", {"x": i}, db=db) for i in range(zeilen)]
                raise RuntimeError("danach")
            for _ in range(mal - 1):
                kern._ausgleich_nachholen()
            self.assertEqual(zustand["gescheitert"], mal)
        haengend = self.nach(echte[-1])
        self.assertEqual([e["ergebnis"] for e in haengend], [REVERTED] * mal, "jeder Versuch hinterlässt eine Ausgleichszeile ohne Commit")
        self.assertEqual(self.kopf()[0], echte[0]["seq"] - 1, "der Kopf steht vor der Lücke")
        return echte, haengend

    def geheilt(self, echte, haengend):
        """Der nächste Nachweis gleicht den Schreibvorgang samt den hängenden Ausgleichszeilen aus und schreibt DECIDED; die Kette ist danach intakt."""
        neu = kern.nachweis("test.o175s.danach")
        nach = self.nach(echte[-1])
        self.assertEqual([(e["art"], e["ergebnis"]) for e in nach],
                         [("kern.ausgleich", REVERTED)] * (len(haengend) + 1) + [("test.o175s.danach", "DECIDED")])
        ausgleich = nach[len(haengend)]
        self.assertEqual(ausgleich["daten"]["zurueckgenommen"], [{"seq": e["seq"], "hash": e["hash"], "art": e["art"], "ergebnis": "DECIDED"} for e in echte])
        self.assertEqual([(z["seq"], z["hash"], z["ergebnis"]) for z in ausgleich["daten"]["ausgleiche"]],
                         [(a["seq"], a["hash"], REVERTED) for a in haengend], "Verweis auf jede hängende Ausgleichszeile")
        self.assertEqual(ausgleich["daten"]["kopf"], echte[0]["seq"] - 1)
        self.assertEqual(self.kopf(), (neu["seq"], neu["hash"]), "nachweis_kopf = Kettenende")
        self.assertTrue(kern.kette_pruefen()["ok"])
        wirksam = kern.wirksame_nachweise()
        for e in echte:
            self.assertNotIn(e, wirksam)
        self.assertNotIn(REVERTED, [e["ergebnis"] for e in wirksam])
        self.assertIn(neu, wirksam)
        weg = kern.zurueckgenommen()
        for z in [*echte, *haengend]:
            self.assertIn((z["seq"], z["hash"]), weg)
        return ausgleich

    def fremde_ausgleichszeile(self, ziel, hash_=None):
        """Hängt ohne Commit eine Ausgleichszeile an, die auf `ziel` verweist (mit `hash_` statt dessen Hash)."""
        gefaelscht = kern._eintrag_bauen(kern._letzter_eintrag(), kern.kontext(), "kern.ausgleich",
                                         {"zurueckgenommen": [{"seq": ziel["seq"], "hash": hash_ or ziel["hash"], "art": ziel["art"], "ergebnis": ziel["ergebnis"]}],
                                          "kopf": ziel["seq"]}, REVERTED, "kern")
        kern._zeile_anhaengen(gefaelscht)
        return gefaelscht


class O175sHaengend(O175sTest):
    """k1–k3: Hängende Ausgleichszeilen zählen nicht als Schreibvorgang. Am alten Stand zählte jede als eigener, nach zwei gescheiterten Ausgleichen endete
    jeder Nachweis in `kette_luecke`, darum ist jeder Positivtest hier dort rot."""

    def test_s175s_k3a_ausgleich_scheitert_zweimal_naechster_nachweis_gleicht_aus(self):
        """(a) T1 ohne Commit, A1 und A2 scheitern; danach gleicht der nächste Nachweis T1 plus A1/A2 aus und schreibt DECIDED."""
        echte, haengend = self.haengen(2)
        self.assertEqual(kern.kette_pruefen()["fehler"], kern.LUECKE_FEHLER)
        self.geheilt(echte, haengend)

    def test_s175s_k3a_befund_commit_und_zwei_ausgleiche_scheitern_verb_bucht_danach(self):
        """(a) Weg des Befunds: COMMIT des Verbs scheitert, A1 aus `_ausgleich_nachholen` und A2 vor der REFUSED-Zeile scheitern; ist die Ursache behoben,
        gleicht der Kern beim nächsten Versuch selbst aus (kein `kette_luecke`), das Verb bucht danach."""
        with self.ausgleich_scheitert(2) as zustand:
            antwort, zeile, danach = self.gescheitert_buchen(self.commit_scheitert)
        self.nein(antwort, "interner_fehler:OperationalError")
        self.assertEqual(zustand["gescheitert"], 2)
        self.assertEqual([e["ergebnis"] for e in danach], [REVERTED] * 3)
        letzte = danach[-1]
        self.assertEqual([z["seq"] for z in letzte["daten"]["zurueckgenommen"]], [zeile["seq"]])
        self.assertEqual([z["seq"] for z in letzte["daten"]["ausgleiche"]], [danach[0]["seq"], danach[1]["seq"]])
        self.assertEqual(self.kopf(), (letzte["seq"], letzte["hash"]))
        self.assertTrue(kern.kette_pruefen()["ok"])
        self.ok(self.buchen())
        self.assertEqual(self.entscheidungen(), 1)
        self.assertNotIn(zeile, kern.wirksame_nachweise())
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s175s_k3b_drei_und_vier_gescheiterte_ausgleiche(self):
        """(b) dreimal und viermal gescheitert: jeweils ausgeglichen."""
        for mal in (3, 4):
            with self.subTest(mal=mal):
                echte, haengend = self.haengen(mal)
                self.geheilt(echte, haengend)

    def test_s175s_k2_bis_zur_grenze_ausgeglichen(self):
        """(b), k2: 16 hängende Ausgleichszeilen (die frühere Grenze) werden ausgeglichen. Geänderte Erwartung O175u (k2, Entscheidung Architekt): Die Grenze
        `AUSGLEICH_HAENGEND_HOECHSTENS` entfällt, alle hängenden Ausgleichszeilen liegen in der einen Komponente."""
        self.assertFalse(hasattr(kern, "AUSGLEICH_HAENGEND_HOECHSTENS"), "O175u: keine eigene Grenze für hängende Ausgleichszeilen")
        echte, haengend = self.haengen(16)
        self.geheilt(echte, haengend)

    def test_s175s_k2_negativ_ueber_der_grenze_kette_luecke(self):
        """(b), k2: eine hängende Ausgleichszeile mehr als die frühere Grenze 16. Geänderte Erwartung O175u (k2, Entscheidung Architekt): kein
        `kette_luecke` mehr, der nächste Nachweis gleicht aus; die Zeilen liegen alle in der einen Komponente des Schreibvorgangs."""
        echte, haengend = self.haengen(16 + 1)
        self.geheilt(echte, haengend)

    def test_s175s_k2_obergrenze_zaehlt_nur_zeilen_des_schreibvorgangs(self):
        """k2: `kern.AUSGLEICH_HOECHSTENS` begrenzt nur die Zeilen des echten Schreibvorgangs; die hängenden Ausgleichszeilen zählen dort nicht mit."""
        with mock.patch.object(kern, "AUSGLEICH_HOECHSTENS", 2):
            echte, haengend = self.haengen(2, zeilen=2)
            self.geheilt(echte, haengend)

    def test_s175s_k1_negativ_ausgleich_verweist_auf_committete_zeile(self):
        """(c) Eine Ausgleichszeile ohne Commit, die auf eine committete Zeile vor dem Kopf verweist, ist fremd: `kette_luecke`, nichts geschrieben."""
        erste = kern.nachweis("test.o175s.erste")
        gefaelscht = self.fremde_ausgleichszeile(erste)
        self.assertEqual(self.kopf(), (erste["seq"], erste["hash"]))
        weigerung = self.luecke(gefaelscht["seq"], gefaelscht["seq"])
        self.assertEqual((weigerung.daten["schreibvorgaenge"], weigerung.daten["ausgleiche"]), (0, 1))

    def test_s175s_k1_negativ_fremder_ausgleich_neben_haengenden(self):
        """(c) Neben einem Schreibvorgang mit hängenden Ausgleichszeilen eine Ausgleichszeile, die auf eine committete Zeile verweist: `kette_luecke`."""
        erste = kern.nachweis("test.o175s.erste")
        echte, haengend = self.haengen(2)
        gefaelscht = self.fremde_ausgleichszeile(erste)
        weigerung = self.luecke(echte[0]["seq"], gefaelscht["seq"])
        self.assertEqual((weigerung.daten["schreibvorgaenge"], weigerung.daten["ausgleiche"]), (1, len(haengend) + 1),
                         "der Schreibvorgang ist einer, die fremde Ausgleichszeile allein sperrt")

    def test_s175s_k1_negativ_verweis_mit_falschem_hash(self):
        """(c) Eine Ausgleichszeile in der Lücke, deren Verweis die seq einer Zeile der Lücke, aber nicht deren Hash nennt, ist fremd: `kette_luecke`."""
        abbruch = self.abbrechen("test.o175s.abbruch", ABBRUCH_TRANSAKTION)
        self.fremde_ausgleichszeile(abbruch, "0" * 64)
        kette, kopf = kern.nachweis_pfad().read_bytes(), self.kopf()
        with self.assertRaises(kern.Verweigert) as weigerung:
            kern.nachweis("test.o175s.danach")
        self.assertEqual(weigerung.exception.grund, "kette_luecke")
        self.assertEqual(weigerung.exception.daten["von"], abbruch["seq"])
        self.assertEqual(kern.nachweis_pfad().read_bytes(), kette, "nichts geschrieben")
        self.assertEqual(self.kopf(), kopf)


class O175sDoku(unittest.TestCase):
    """k4, k5: CHANGELOG O175s ganz oben, OFFEN Abschnitt O175s (O175-4 und O175-7 nachgezogen, Restfall als eigener Eintrag), SCHNITTSTELLEN O175s."""

    @staticmethod
    def abschnitt(datei, kopf):
        return (PLATTFORMEN_ORDNER / datei).read_text(encoding="utf-8").split(f"## {kopf} ", 1)[1].split("\n## ", 1)[0]

    def test_s175s_k5_schnittstellen(self):
        """CHANGELOG und OFFEN prüft internes Dokument."""
        schnitt = self.abschnitt("SCHNITTSTELLEN.md", "O175s")
        for teil in ("`kern.AUSGLEICH_HAENGEND`", "`kern.AUSGLEICH_HAENGEND_HOECHSTENS`", "`kette_luecke`", "`ausgleiche`", "`kern.kette_pruefen`"):
            with self.subTest(schnittstellen=teil):
                self.assertIn(teil, schnitt)

    def test_s175s_k4_schnittstellen_nennt_den_restfall(self):
        schnitt = self.abschnitt("SCHNITTSTELLEN.md", "O175s")
        self.assertIn("genau ein committeter Schreibvorgang", schnitt)


# --- O175t: Ausgleich erkennbar ---------------------------------------------------------------------------------------------------------------------------

class O175tGrund(O175sTest):
    """k1: Jede automatisch geschriebene Ausgleichszeile trägt `daten.grund` = `ausgleich_automatisch` und die Kennung des ausgeglichenen Schreibvorgangs
    (`daten.transaktion`, ohne Kennung `daten.pid`); `zurueckgenommen`, `kopf` und `ausgleiche` bleiben, wie sie waren. Am alten Stand fehlten `grund`,
    `transaktion` und `pid` in `daten`, darum ist jeder Test hier dort rot."""
    GRUND = "ausgleich_automatisch"  # wörtlich, damit die Tests am alten Stand an der Zusicherung scheitern und nicht am fehlenden Namen

    def erkennbar(self, ausgleich, zeilen, transaktion=None, pid=None):
        """Grund und Kennung stehen in `daten`, die bestehenden Felder unverändert; die Kette bleibt intakt."""
        daten = ausgleich["daten"]
        self.assertEqual(ausgleich["ergebnis"], REVERTED)
        self.assertEqual(daten["grund"], self.GRUND)
        self.assertEqual(kern.AUSGLEICH_GRUND, self.GRUND)
        if transaktion is not None:
            self.assertEqual(daten["transaktion"], transaktion)
            self.assertNotIn("pid", daten)
        if pid is not None:
            self.assertEqual(daten["pid"], pid)
            self.assertNotIn("transaktion", daten)
        self.assertEqual(daten["zurueckgenommen"], [{"seq": e["seq"], "hash": e["hash"], "art": e["art"], "ergebnis": e["ergebnis"]} for e in zeilen])
        self.assertEqual(daten["kopf"], zeilen[0]["seq"] - 1)
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s175t_k1_nachholen_nach_ruecknahme_grund_und_transaktion(self):
        """`_ausgleich_nachholen` nach der Rücknahme einer Transaktion: Kennung ist die `wie.transaktion` der zurückgenommenen Zeilen, nicht die eigene."""
        with self.assertRaises(RuntimeError), kern.transaktion() as db:
            a = kern.nachweis("test.o175t.a", db=db)
            b = kern.nachweis("test.o175t.b", db=db)
            raise RuntimeError("danach")
        ausgleich = self.nach(b)[0]
        self.erkennbar(ausgleich, [a, b], transaktion=a["wie"]["transaktion"])
        self.assertNotEqual(ausgleich["daten"]["transaktion"], ausgleich["wie"]["transaktion"], "der ausgeglichene Schreibvorgang, nicht der Ausgleich")
        self.assertNotIn("ausgleiche", ausgleich["daten"], "ohne hängende Ausgleichszeilen kein Feld ausgleiche wie bisher")

    def test_s175t_k1_verb_commit_scheitert_grund_und_transaktion(self):
        """Weg des Verbs: COMMIT scheitert, der Ausgleich davor ist erkennbar; die REFUSED-Zeile danach trägt keinen Ausgleichsgrund."""
        antwort, zeile, danach = self.gescheitert_buchen(self.commit_scheitert)
        self.nein(antwort, "interner_fehler:OperationalError")
        self.erkennbar(danach[0], [zeile], transaktion=zeile["wie"]["transaktion"])
        self.assertNotEqual(danach[1]["daten"].get("grund"), self.GRUND)

    def test_s175t_k1_vorgeschaltet_hart_beendet_transaktion(self):
        """Vorgeschalteter Ausgleich im nächsten Nachweis: Kennung ist die `wie.transaktion` des hart beendeten Prozesses."""
        abbruch = self.abbrechen("test.o175t.abbruch", ABBRUCH_TRANSAKTION)
        neu = kern.nachweis("test.o175t.danach")
        ausgleich = self.nach(abbruch)[0]
        self.erkennbar(ausgleich, [abbruch], transaktion=abbruch["wie"]["transaktion"])
        self.assertNotEqual(ausgleich["daten"]["transaktion"], neu["wie"]["transaktion"])
        self.assertNotIn("grund", neu["daten"], "Gegenprobe: die Zeile danach ist kein Ausgleich")

    def test_s175t_k1_ohne_kennung_die_pid(self):
        """Ohne `wie.transaktion` (eigenes BEGIN) nennt der Ausgleich die `wie.pid` des Schreibvorgangs."""
        abbruch = self.abbrechen("test.o175t.roh")
        self.assertNotIn("transaktion", abbruch["wie"])
        kern.nachweis("test.o175t.danach")
        self.erkennbar(self.nach(abbruch)[0], [abbruch], pid=abbruch["wie"]["pid"])

    def test_s175t_k1_haengende_ausgleiche_alle_erkennbar(self):
        """Hängende Ausgleichszeilen (O175s): jede trägt Grund und die Kennung des einen echten Schreibvorgangs, auch die heilende; `ausgleiche` bleibt."""
        echte, haengend = self.haengen(2)
        for zeile in haengend:
            self.assertEqual((zeile["daten"]["grund"], zeile["daten"]["transaktion"]), (self.GRUND, echte[0]["wie"]["transaktion"]))
        ausgleich = self.geheilt(echte, haengend)
        self.erkennbar(ausgleich, echte, transaktion=echte[0]["wie"]["transaktion"])


class O175tDoku(unittest.TestCase):
    """k4: CHANGELOG O175t ganz oben, OFFEN Abschnitt O175t (jede Zeile mit „Wer handelt:“), SCHNITTSTELLEN O175t."""

    def test_s175t_k4_schnittstellen(self):
        """CHANGELOG und OFFEN prüft internes Dokument."""
        schnitt = O175sDoku.abschnitt("SCHNITTSTELLEN.md", "O175t")
        for teil in ("`kern.AUSGLEICH_GRUND`", "`grund`", "`transaktion`", "`pid`", "`nach_sicherung`", "`einspielen._abstand_zur_kette`"):
            with self.subTest(schnittstellen=teil):
                self.assertIn(teil, schnitt)


if __name__ == "__main__":
    unittest.main()
