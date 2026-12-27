"""S-457 (Z-38 A-k8, Feature F-168; Träger k8-DAn, k8-Negativ, Q-Begriff-D, Q-Begriff-DAn, Q-Begriff-Topf, MP-d-DAn, k2-Z5): Zielmittelregel 3.

Pflichttests k8-DAn (die 10 Fälle aus Z-35 k8, Klasse K8DAn), k8-Negativ (Klassen K8Negativ*) und k2-Z5 (Klassen K2Z5*). Die Prüfung DA-n (Zeile 5.5n) ist nur
Struktur mit Fixture: Schalter `da_n_pruefung` und Faktor `da_n_faktor` stehen nur in der Konfiguration der Testfirma (`einschalten`), den DA-n legt nur die
Fixture an (`da_n_fixture`), die Positivfälle rufen `controlling.da_n_erhoehen` direkt im Kontext des Architekten mit Grundlage dieses DA-n. Alle Werte (B, f,
D, Basiswert, Deckel, Faktor) sind Testdaten. Dateiname test_[k-z]* → Suite org-plattform-2. Testkatalog: plattformen/TESTKATALOG.md (k8-DAn, k8-Negativ, k2-Z5)."""
import ast
import contextlib
import contextvars
import hashlib
import io
import json
import os
import re
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import yaml
from aufrufe import _handlungen
from hilfe import PLATTFORMEN_ORDNER, FirmaTest
from test_handlung_weg import architekt
from test_launcher import LauferTest
from test_zielmittelregel import Basis as ZmBasis

import cli
import controlling
import dauerauftrag
import fachtabellen
import handlung_weg
import kern
import launcher

REPO = PLATTFORMEN_ORDNER.parent
MONTAG = datetime(2026, 11, 16, 10, 0, tzinfo=timezone.utc)  # ISO-Woche 2026-W47
WOCHE = "2026-W47"
BEGINN = "2026-01-01T00:00:00+00:00"
ALLE_TAGE = ["mo", "di", "mi", "do", "fr", "sa", "so"]
GANZER_TAG = {"start_utc": "00:00", "ende_utc": "23:59", "tage": ALLE_TAGE}
SITZUNG = "session_01AbcDEF"


def befehl(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts. Liefert die Ausgabe."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        contextvars.copy_context().run(cli.main, list(argumente))
    return ausgabe.getvalue()


def einschalten(faktor=2):
    """Nur in der Fixture: Schalter und Faktor, wie sie der Gründer in laufzeit/konfiguration.json setzen wird (Einspieltermin 0.18.7)."""
    kern.konfiguration_setzen(**{"da_n_pruefung": True, "da_n_faktor": faktor})


def da_n_fixture(einheit="A", fenster=None, basiswert=10.0, gegenstand=None, beginn=BEGINN, ende=""):
    """Nur Fixture der Testfirma: ein DA-n, als hätte ihn der Gründer erteilt (einen Erteilungsweg gibt es nicht, k1). Liefert die Kennung."""
    gegenstand = gegenstand if gegenstand is not None else {"art": "wochenbudget", "einheit": einheit}
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "DA")
        db.execute("INSERT INTO dauerauftraege (id, umfang, von, beginn, ende, notiz, erteilt, akteur, herkunft) "
                   "VALUES (?, ?, 'gruender', ?, ?, 'Fixture S-457', ?, 'mensch:gruender', 'Terminal')", (kennung, json.dumps(["wochenbudget.setzen"]), beginn, ende, beginn))
        db.execute("INSERT INTO dauerauftrag_nachtbudget (id, gegenstand, fenster, basiswert) VALUES (?, ?, ?, ?)",
                   (kennung, json.dumps(gegenstand), json.dumps(fenster or GANZER_TAG), basiswert))
    return kennung


def da_kontext(kennung):
    """Der Architekt mit Grundlage `--dauerauftrag <kennung>`, wie `dauerauftrag.als_architekt` ihn setzte."""
    return {**architekt("dauerauftrag"), "herkunft": f"dauerauftrag:{kennung}", "auftrag": {"art": "dauerauftrag", "id": kennung}}


def wochen_hash(einheit, woche, betrag):
    text = json.dumps({"einheit": einheit, "woche": woche, "betrag_usd": betrag}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Hilfen:
    """Hilfen mit eigenem Präfix (wb_, da_), damit sie keine Hilfe einer Basisklasse überdecken."""

    def wb_setzen(self, betrag, einheit="A", diese_woche=False):
        with self.als(None):
            return self.ok(controlling.wochenbudget_setzen_mensch("gruender", einheit, betrag, diese_woche))

    def wb_plan(self, einheit="A"):
        with kern.lesen() as db:
            stand = controlling.wochenbudget_stand(db, einheit)
        return None if stand is None else stand["plan_usd"]

    def da_basiswert(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT basiswert FROM dauerauftrag_nachtbudget WHERE id = ?", (kennung,)).fetchone()["basiswert"]

    def da_erhoehen(self, kennung, betrag, einheit="A", gegenstand=None, kontext=None):
        ziel = gegenstand if gegenstand is not None else {"art": "wochenbudget", "einheit": einheit}
        with kern.im_kontext(kontext or da_kontext(kennung)):
            return controlling.da_n_erhoehen(kennung, ziel, betrag)

    def da_fall(self, antwort, fall):
        self.nein(antwort, "nur_gruender")
        self.assertEqual((antwort["grund"], antwort["daten"]["fall"]), ("nur_gruender", fall), antwort)
        return antwort

    def da_erhoehungen(self):
        return [e for e in self.kette() if e["art"] == "budget.da_n_erhoehung"]

    def da_an_gruender(self, vorgang):
        with kern.lesen() as db:
            return [(z["von"], z["code"]) for z in db.execute("SELECT von, code FROM nachrichten WHERE an = 'gruender' AND vorgang = ? ORDER BY rowid", (vorgang,))]


class DaNBasis(Hilfen, FirmaTest):
    """Uhr fest auf Montag 10:00 UTC (injiziert, M-4), Wochenbudget der Einheit A 10 USD vom Gründer, Prüfung und Faktor 2 nur in der Fixture."""

    def setUp(self):
        super().setUp()
        self.uhr = MONTAG
        patcher = mock.patch.object(kern, "jetzt", lambda: self.uhr)
        patcher.start()
        self.addCleanup(patcher.stop)
        einschalten()
        self.wb_setzen(10)
        self.da = da_n_fixture()


class K8DAn(DaNBasis):
    """k8-DAn: die 10 Fälle aus Z-35 k8 (z35neu:606-620). Basiswert 10 USD, Faktor 2, also höchstens 20 USD."""

    def test_s457_k8dan_01_faktor_zwei_angenommen(self):
        vorher = self.da_an_gruender(self.da)
        daten = self.ok(self.da_erhoehen(self.da, 20.0))
        self.assertEqual(self.wb_plan(), 20.0)
        self.assertEqual((daten["dauerauftrag"], daten["einheit"], daten["woche"], daten["basiswert_usd"], daten["faktor"], daten["obergrenze_usd"],
                          daten["vorher_usd"], daten["nachher_usd"]), (self.da, "A", WOCHE, 10.0, 2.0, 20.0, 10.0, 20.0))
        eintrag = self.letzter("budget.da_n_erhoehung")
        self.assertEqual((eintrag["agent"], eintrag["herkunft"], eintrag["auftrag"]),
                         ("unternehmensarchitekt", f"dauerauftrag:{self.da}", {"art": "dauerauftrag", "id": self.da}), "Grundlage DA-n")
        self.assertEqual((eintrag["daten"]["hash_vorher"], eintrag["daten"]["hash_nachher"]), (wochen_hash("A", WOCHE, 10.0), wochen_hash("A", WOCHE, 20.0)))
        self.assertEqual(self.da_an_gruender(self.da), vorher + [("plattform", "info.system.notice")], "Sofortnachricht an den Gründer")
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM wochenbudgets WHERE einheit = 'A' AND woche = ?", (WOCHE,)).fetchone()
            stehend = db.execute("SELECT betrag_usd FROM wochenbudgets WHERE einheit = 'A' AND woche = ''").fetchone()["betrag_usd"]
        self.assertEqual((zeile["betrag_usd"], zeile["akteur"], zeile["herkunft"]), (20.0, "unternehmensarchitekt", self.da))
        self.assertEqual((stehend, self.da_basiswert(self.da)), (10.0, 10.0), "der stehende Betrag und der Basiswert bleiben")

    def test_s457_k8dan_02_faktor_zwei_komma_null_eins_verweigert(self):
        antwort = self.da_fall(self.da_erhoehen(self.da, 20.1), "ueber_faktor")
        self.assertEqual((antwort["daten"]["obergrenze_usd"], antwort["daten"]["nachher_usd"]), (20.0, 20.1))
        self.assertEqual(self.wb_plan(), 10.0)
        self.assertEqual(self.da_erhoehungen(), [])

    def test_s457_k8dan_03_kumuliert_ueber_faktor_verweigert(self):
        """Es zählt der neue Wert, nicht die Summe der Zuwächse; erhöhte Werte werden nicht weiter verkettet: 15, dann 20, dann 20,10 verweigert."""
        self.ok(self.da_erhoehen(self.da, 15.0))
        self.ok(self.da_erhoehen(self.da, 20.0))
        antwort = self.da_fall(self.da_erhoehen(self.da, 20.1), "ueber_faktor")
        self.assertEqual((antwort["daten"]["vorher_usd"], antwort["daten"]["basiswert_usd"], antwort["daten"]["obergrenze_usd"]), (20.0, 10.0, 20.0))
        self.assertEqual(self.wb_plan(), 20.0)
        self.assertEqual([e["daten"]["nachher_usd"] for e in self.da_erhoehungen()], [15.0, 20.0])

    def test_s457_k8dan_04_ausserhalb_des_fensters_verweigert(self):
        spaet = da_n_fixture(fenster={"start_utc": "20:00", "ende_utc": "22:00", "tage": ALLE_TAGE})
        dienstags = da_n_fixture(fenster={"start_utc": "09:00", "ende_utc": "11:00", "tage": ["di"]})
        for kennung in (spaet, dienstags):
            with self.subTest(kennung=kennung):
                self.da_fall(self.da_erhoehen(kennung, 15.0), "ausserhalb_fenster")
        self.assertEqual(self.wb_plan(), 10.0)
        montags = da_n_fixture(fenster={"start_utc": "09:00", "ende_utc": "11:00", "tage": ["mo"]})
        self.ok(self.da_erhoehen(montags, 15.0))  # Gegenprobe: dasselbe Fenster am genannten Tag
        self.assertEqual(self.wb_plan(), 15.0)

    def test_s457_k8dan_05_fenster_ueber_mitternacht(self):
        """22:00 bis 06:00, genannt ist Montag: Montag 23:30 und Dienstag 05:30 angenommen, Dienstag 06:30 bei Ende 06:00 verweigert."""
        nacht = da_n_fixture(fenster={"start_utc": "22:00", "ende_utc": "06:00", "tage": ["mo"]})
        self.uhr = MONTAG.replace(hour=21, minute=59)
        self.da_fall(self.da_erhoehen(nacht, 12.0), "ausserhalb_fenster")
        self.uhr = MONTAG.replace(hour=23, minute=30)
        self.ok(self.da_erhoehen(nacht, 15.0))
        self.uhr = MONTAG.replace(hour=5, minute=30) + timedelta(days=1)
        self.ok(self.da_erhoehen(nacht, 18.0))
        for stunde, minute in ((6, 0), (6, 30), (23, 30)):  # 06:00 gehört nicht dazu; Dienstag ist nicht genannt
            with self.subTest(uhr=f"{stunde:02d}:{minute:02d}"):
                self.uhr = MONTAG.replace(hour=stunde, minute=minute) + timedelta(days=1)
                self.da_fall(self.da_erhoehen(nacht, 19.0), "ausserhalb_fenster")
        self.assertEqual(self.wb_plan(), 18.0)

    def test_s457_k8dan_06_anderer_gegenstand_verweigert(self):
        self.wb_setzen(10, einheit="Q")
        antwort = self.da_fall(self.da_erhoehen(self.da, 20.0, einheit="Q"), "anderer_gegenstand")
        self.assertEqual((antwort["daten"]["einheit"], antwort["daten"]["erlaubt"]), ("Q", "A"))
        self.assertEqual((self.wb_plan("Q"), self.wb_plan("A")), (10.0, 10.0))

    def test_s457_k8dan_07_zielbudget_als_gegenstand_verweigert(self):
        ziel = self.ziel_bereit()
        self.da_fall(self.da_erhoehen(self.da, 20.0, gegenstand={"art": "zielbudget", "ziel": ziel}), "zielbudget")
        auf_ziel = da_n_fixture(gegenstand={"art": "zielbudget", "ziel": ziel})
        self.da_fall(self.da_erhoehen(auf_ziel, 20.0), "zielbudget")  # auch ein Datensatz mit einem Zielbudget als Gegenstand
        self.assertEqual(self.wb_plan(), 10.0)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ziel_budgets").fetchone()[0], 0)

    def test_s457_k8dan_08_ohne_dauerauftrag_verweigert(self):
        with self.als(None):
            normal = self.ok(dauerauftrag.erteilen_mensch("gruender", ["verwerfen"]))["id"]  # ein Dauerauftrag ohne Datensatz DA-n
        for kennung in ("DA-99", normal, ""):
            with self.subTest(kennung=kennung):
                self.da_fall(self.da_erhoehen(kennung, 20.0), "ohne_da_n")
        self.assertEqual(self.wb_plan(), 10.0)
        self.assertEqual(self.da_erhoehungen(), [])

    def test_s457_k8dan_09_nach_widerruf_verweigert(self):
        """Widerruf (k11-33 Nr. 16): Der Gründer widerruft den DA-n im eigenen Terminal; dieselbe Erhöhung verweigert danach, die davor bleibt."""
        self.ok(self.da_erhoehen(self.da, 15.0))
        with self.als(None):
            self.ok(dauerauftrag.widerrufen_mensch("gruender", self.da, "Nacht vorbei"))
        self.da_fall(self.da_erhoehen(self.da, 20.0), "widerrufen")
        self.assertEqual(self.wb_plan(), 15.0)
        self.assertEqual(len(self.da_erhoehungen()), 1)

    def test_s457_k8dan_10_neuer_wert_des_gruenders_setzt_den_basiswert_neu(self):
        self.ok(self.da_erhoehen(self.da, 20.0))
        self.da_fall(self.da_erhoehen(self.da, 20.1), "ueber_faktor")
        self.wb_setzen(30)  # neuer stehender Betrag des Gründers im Terminal
        self.assertEqual(self.da_basiswert(self.da), 30.0)
        self.assertEqual(self.wb_plan(), 20.0, "die Erhöhung dieser Woche gilt weiter")
        self.assertEqual(self.ok(self.da_erhoehen(self.da, 60.0))["basiswert_usd"], 30.0)
        antwort = self.da_fall(self.da_erhoehen(self.da, 60.01), "ueber_faktor")
        self.assertEqual(antwort["daten"]["obergrenze_usd"], 60.0)
        self.assertEqual(self.wb_plan(), 60.0)


class DaNFaelle(DaNBasis):
    """Weitere Weigerungen der Prüfung DA-n, alle `nur_gruender`, unterschieden im Feld `fall`."""

    def test_s457_dan_keine_erhoehung_und_ungueltiger_betrag(self):
        for betrag in (10.0, 5.0):
            self.da_fall(self.da_erhoehen(self.da, betrag), "keine_erhoehung")
        for betrag in (True, "20", -1, 0, float("nan"), None):
            with self.subTest(betrag=betrag):
                self.da_fall(self.da_erhoehen(self.da, betrag), "betrag_ungueltig")
        self.assertEqual(self.wb_plan(), 10.0)

    def test_s457_dan_ohne_wochenbudget_oder_ausserhalb_der_geltung(self):
        self.da_fall(self.da_erhoehen(da_n_fixture(einheit="Q"), 20.0, einheit="Q"), "wochenbudget_fehlt")
        self.da_fall(self.da_erhoehen(da_n_fixture(beginn="2027-01-01T00:00:00+00:00"), 20.0), "noch_nicht")
        self.da_fall(self.da_erhoehen(da_n_fixture(ende="2026-02-01T00:00:00+00:00"), 20.0), "abgelaufen")
        self.da_fall(self.da_erhoehen(da_n_fixture(basiswert=0.0), 20.0), "basiswert_ungueltig")
        self.da_fall(self.da_erhoehen(da_n_fixture(gegenstand={"art": "wochenbudget", "einheit": "X"}), 20.0), "gegenstand_ungueltig")
        self.da_fall(self.da_erhoehen(da_n_fixture(fenster={"start_utc": "25:00", "ende_utc": "06:00", "tage": ALLE_TAGE}), 20.0), "fenster_ungueltig")
        self.assertEqual(self.da_erhoehungen(), [])

    def test_s457_dan_nur_der_architekt_unter_genau_diesem_da_n(self):
        anderer = da_n_fixture()
        for kontext in (architekt("chat"), architekt("vollmacht"), da_kontext(anderer), {**da_kontext(self.da), "agent": "stabs-agent"}):
            with self.subTest(herkunft=kontext["herkunft"], agent=kontext["agent"]):
                self.da_fall(self.da_erhoehen(self.da, 20.0, kontext=kontext), "nicht_architekt")
        for wer in (None, "stabs-agent", "unternehmensarchitekt", "einheit-a-po"):
            with self.subTest(wer=wer), self.als(wer):
                self.da_fall(controlling.da_n_erhoehen(self.da, {"art": "wochenbudget", "einheit": "A"}, 20.0), "nicht_architekt")
        self.assertEqual(self.wb_plan(), 10.0)
        self.assertEqual(self.da_erhoehungen(), [])

    def test_s457_dan_basiswert_nur_durch_den_stehenden_wert_des_gruenders(self):
        """Eine Erhöhung des Gründers für diese Woche und der Weg des Architekten setzen den Basiswert nicht neu; ein neuer stehender Wert schon."""
        self.wb_setzen(12, diese_woche=True)
        with kern.im_kontext(architekt("chat")):
            self.ok(controlling.wochenbudget_setzen_mensch("gruender", "A", 11.0))
        self.assertEqual(self.da_basiswert(self.da), 10.0)
        self.wb_setzen(13)
        self.assertEqual(self.da_basiswert(self.da), 13.0)
        self.assertEqual(self.da_basiswert(da_n_fixture(einheit="Q")), 10.0, "der Gründer setzte A, nicht Q")


class DaNSchalter(Hilfen, FirmaTest):
    """Entscheidung des Gründers 03.12. (jetzt bauen, ausgeschaltet): aus bleibt aus, und kein Agentenweg setzt Schalter oder Faktor."""

    def setUp(self):
        super().setUp()
        self.wb_setzen(10)
        self.da = da_n_fixture()

    def test_s457_dan_aus_bleibt_aus(self):
        self.assertEqual(json.loads(kern.konfiguration_pfad().read_text(encoding="utf-8")), {"rechner": "firmen-mac"})  # S-807: nur der Rechner
        for schluessel in (controlling.DA_N_SCHALTER, controlling.DA_N_FAKTOR):
            self.assertNotIn(schluessel, kern.KONFIG_STANDARD)
        self.assertEqual((controlling.da_n_eingeschaltet(), controlling.da_n_faktor()), (False, None))
        self.da_fall(self.da_erhoehen(self.da, 20.0), "aus")
        kern.konfiguration_setzen(da_n_faktor=2)  # der Faktor allein schaltet nicht ein
        self.da_fall(self.da_erhoehen(self.da, 20.0), "aus")
        self.assertEqual(self.wb_plan(), 10.0)
        self.assertEqual((self.da_erhoehungen(), self.da_an_gruender(self.da)), ([], []))

    def test_s457_dan_anderer_oder_unlesbarer_wert_ist_aus(self):
        for wert in ("true", 1, "ja", None, False, {"an": True}, [True]):
            with self.subTest(wert=wert):
                kern.konfiguration_setzen(da_n_pruefung=wert, da_n_faktor=2)
                self.assertFalse(controlling.da_n_eingeschaltet())
                self.da_fall(self.da_erhoehen(self.da, 20.0), "aus")
        pfad = kern.konfiguration_pfad()
        vorher = pfad.read_bytes()
        try:
            pfad.write_text('{"da_n_pruefung": true, kaputt', encoding="utf-8")
            self.assertEqual((controlling.da_n_eingeschaltet(), controlling.da_n_faktor()), (False, None))
        finally:
            pfad.write_bytes(vorher)
        self.assertEqual(self.wb_plan(), 10.0)

    def test_s457_dan_ohne_faktor_verweigert(self):
        kern.konfiguration_setzen(da_n_pruefung=True)
        self.da_fall(self.da_erhoehen(self.da, 20.0), "faktor_fehlt")
        for faktor in (0, -2, "2", True, None, float("inf")):
            with self.subTest(faktor=faktor):
                kern.konfiguration_setzen(da_n_faktor=faktor)
                self.da_fall(self.da_erhoehen(self.da, 20.0), "faktor_fehlt")
        self.assertEqual(self.wb_plan(), 10.0)

    def test_s457_dan_kein_agentenweg_setzt_schalter_oder_faktor(self):
        """Schalter und Faktor stehen als Text nur in controlling.py, das sie liest; keine Handlung der CLI nennt sie, `konfiguration_setzen` ist kein
        Werkzeug, und ein Agent an der CLI ändert das Wochenbudget nicht."""
        schluessel = {controlling.DA_N_SCHALTER, controlling.DA_N_FAKTOR}
        fund = []
        for pfad in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            for knoten in ast.walk(ast.parse(pfad.read_text(encoding="utf-8"))):
                if isinstance(knoten, ast.Constant) and knoten.value in schluessel and pfad.name != "controlling.py":
                    fund.append(f"{pfad.name}:{knoten.lineno}")
        self.assertEqual(fund, [])
        self.assertEqual([h for h in _handlungen() if re.search(r"da_n|nachtbudget|konfiguration", h)], [])
        self.assertNotIn("konfiguration_setzen", (REPO / "model" / "werkzeug_positivliste.json").read_text(encoding="utf-8"))
        for agent in ("stabs-agent", "unternehmensarchitekt", "a1-po"):
            with self.subTest(agent=agent), self.als(agent):
                text = befehl("wochenbudget", "setzen", "A", "20", "--mensch", "gruender")
                self.assertTrue(text.startswith("REFUSED nur_mensch_im_eigenen_terminal"), text)
        self.assertFalse(controlling.da_n_eingeschaltet())
        self.assertEqual(self.wb_plan(), 10.0)

    def test_s457_dan_an_keinem_weg_eingehaengt(self):
        """Wirksam erst mit den Werten des Gründers (0.18.7): Weder die CLI noch `dauerauftrag.als_architekt` noch ein anderes Modul ruft die Prüfung, die
        Erhöhung oder die Prüfung der Tagesdeckel; in controlling ruft nur die Erhöhung die Prüfung."""
        namen = {"da_n_erhoehen", "da_n_pruefen", "da_n_datensatz", "tagesdeckel_pruefen"}
        fremd = []
        for pfad in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            if pfad.name == "controlling.py":
                continue
            for knoten in ast.walk(ast.parse(pfad.read_text(encoding="utf-8"))):
                name = knoten.attr if isinstance(knoten, ast.Attribute) else knoten.id if isinstance(knoten, ast.Name) else None
                if name in namen:
                    fremd.append(f"{pfad.name}:{knoten.lineno}")
        self.assertEqual(fremd, [])
        baum = ast.parse((PLATTFORMEN_ORDNER / "controlling.py").read_text(encoding="utf-8"))
        aufrufe = {(k.func.id, f.name) for f in baum.body if isinstance(f, ast.FunctionDef) for k in ast.walk(f)
                   if isinstance(k, ast.Call) and isinstance(k.func, ast.Name) and k.func.id in namen}
        self.assertEqual(aufrufe, {("da_n_pruefen", "da_n_erhoehen"), ("da_n_datensatz", "da_n_pruefen")})
        self.assertNotIn("wochenbudget.setzen", dauerauftrag.HANDLUNGEN)


class DaNStruktur(Hilfen, FirmaTest):
    """Datensatzfelder (gegenstand, fenster, basiswert) mit Migration, festes Schema von Gegenstand und Fenster, Uhr injizierbar."""

    def test_s457_dan_migration_und_datensatzfelder(self):
        self.assertIn(("141_da_n", kern._schritt_tabellen), kern.MIGRATIONEN)
        with kern.lesen() as db:
            self.assertIsNotNone(db.execute("SELECT 1 FROM migrationen WHERE name = '141_da_n'").fetchone())
            self.assertEqual([z["name"] for z in db.execute("PRAGMA table_info(dauerauftrag_nachtbudget)")], ["id", "gegenstand", "fenster", "basiswert"])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM dauerauftrag_nachtbudget").fetchone()[0], 0, "ausgeliefert ohne DA-n")

    def da_nein_fall(self, fall, funktion, *argumente):
        with self.assertRaises(kern.Verweigert) as f:
            funktion(*argumente)
        self.assertEqual((f.exception.grund, f.exception.daten["fall"]), ("nur_gruender", fall))

    def test_s457_dan_fenster_festes_schema(self):
        self.assertEqual(controlling.fenster_pruefen(GANZER_TAG), GANZER_TAG)
        for fenster in (None, [], {}, {"start_utc": "22:00", "ende_utc": "06:00"}, {**GANZER_TAG, "zone": "UTC"}, {**GANZER_TAG, "start_utc": "24:00"},
                        {**GANZER_TAG, "start_utc": "7:00"}, {**GANZER_TAG, "ende_utc": "06:00:00"}, {**GANZER_TAG, "ende_utc": "00:00"},
                        {**GANZER_TAG, "tage": []}, {**GANZER_TAG, "tage": ["Mo"]}, {**GANZER_TAG, "tage": ["mo", "mo"]}, {**GANZER_TAG, "tage": "mo"},
                        {**GANZER_TAG, "start_utc": 600}):
            with self.subTest(fenster=fenster):
                self.da_nein_fall("fenster_ungueltig", controlling.fenster_pruefen, fenster)

    def test_s457_dan_fenster_mit_injizierter_uhr(self):
        nacht = {"start_utc": "22:00", "ende_utc": "06:00", "tage": ["so"]}
        sonntag = datetime(2026, 11, 22, tzinfo=timezone.utc)
        for zeit, erwartet in ((sonntag.replace(hour=22), True), (sonntag.replace(hour=21, minute=59), False),
                               (sonntag + timedelta(days=1, hours=5, minutes=59), True), (sonntag + timedelta(days=1, hours=6), False),
                               (sonntag.replace(hour=3), False), (sonntag.replace(hour=23, minute=59, second=59), True)):
            with self.subTest(zeit=zeit.isoformat()):
                self.assertIs(controlling.im_fenster(nacht, zeit), erwartet)
        berlin = timezone(timedelta(hours=1))
        self.assertTrue(controlling.im_fenster(nacht, datetime(2026, 11, 23, 6, 30, tzinfo=berlin)), "gerechnet in UTC: 05:30")

    def test_s457_dan_gegenstand_festes_schema(self):
        self.assertEqual(controlling.da_n_gegenstand({"art": "wochenbudget", "einheit": "Q"}), {"art": "wochenbudget", "einheit": "Q"})
        self.da_nein_fall("zielbudget", controlling.da_n_gegenstand, {"art": "zielbudget", "ziel": "Z-1"})
        for gegenstand in (None, "A", {"art": "wochenbudget"}, {"art": "wochenbudget", "einheit": "X"}, {"art": "plan", "einheit": "A"},
                           {"art": "wochenbudget", "einheit": "A", "woche": WOCHE}, {"art": "wochenbudget", "einheit": ["A"]}):
            with self.subTest(gegenstand=gegenstand):
                self.da_nein_fall("gegenstand_ungueltig", controlling.da_n_gegenstand, gegenstand)


class K8Negativ(Hilfen, ZmBasis):
    """k8-Negativ: Buchung über D (Regression gegen S-455) mit gültigem DA-n und eingeschalteter Prüfung in der Fixture. B = 100, f = 2, D = 200 EUR."""

    def setUp(self):
        super().setUp()
        einschalten()
        self.da = da_n_fixture()

    def test_s457_k8neg_buchung_ueber_d_verweigert(self):
        self.schalter_fixture("k8-BD")
        self.erschoepft(300)
        antwort = self.nein(self.architekt_erhoeht(200.01), "zielmittel_ueber_d")
        self.assertEqual((antwort["daten"]["d_eur"], antwort["daten"]["ersatz"]), (200.0, "ziel anhalten"))
        self.da_fall(self.da_erhoehen(self.da, 250.0, gegenstand={"art": "zielbudget", "ziel": self.ziel}), "zielbudget")  # kein Weg über D unter einem DA-n
        self.assertEqual(self.zielmittel(), 150.0)
        self.assertEqual([e for e in self.kette() if e["art"] in ("budget.erhoehung_bis_d", "budget.da_n_erhoehung")], [])


class K8NegativLauncher(LauferTest, ZmBasis):
    """k8-Negativ: Die Buchung über den Zielmitteln verweigert der Launcher (S-455), auch mit gültigem DA-n und eingeschalteter Prüfung."""

    def setUp(self):
        super().setUp()
        self.budget(10000)
        einschalten()
        self.da = da_n_fixture()

    def test_s457_k8neg_buchung_ueber_den_zielmitteln_verweigert(self):
        self.erschoepft(300)
        antwort = self.nein(launcher.lauf("a1-autor-1", "x", story=self.ziel), "budget")
        self.assertEqual((antwort["daten"]["ebene"], antwort["daten"]["ziel"], antwort["daten"]["ersatz"]), ("ziel", self.ziel, "ziel anhalten"))
        self.assertEqual(self.claude.aufrufe(), [])
        self.assertEqual(self.zielmittel(), 150.0)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM dauerauftrag_nachtbudget").fetchone()[0], 1)


class K8NegativTagesdeckel(Hilfen, FirmaTest):
    """k8-Negativ, Entscheidung des Gründers 03.12. (E1): Σ aller Tagesdeckel × 7 ≤ Σ der Wochenbudgets aller Einheiten derselben Budgetwoche; reine Prüffunktion."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(kern, "jetzt", lambda: MONTAG)
        patcher.start()
        self.addCleanup(patcher.stop)

    def deckel_pruefen(self, **mehr):
        with kern.lesen() as db:
            return controlling.tagesdeckel_pruefen(db, **mehr)

    def deckel_weigert(self, grund, **mehr):
        with self.assertRaises(kern.Verweigert) as f:
            self.deckel_pruefen(**mehr)
        self.assertEqual(f.exception.grund, grund)
        return f.exception.daten

    def test_s457_k8neg_tagesdeckel_mal_sieben_gegen_die_wochenbudgets(self):
        kern.konfiguration_setzen(steuerung_deckel_usd_tag=5)
        self.wb_setzen(20)
        self.wb_setzen(15, einheit="Q")
        rechnung = self.deckel_pruefen()
        self.assertEqual((rechnung["woche"], rechnung["tagesdeckel"], rechnung["mal_sieben_usd"], rechnung["wochenbudgets"], rechnung["summe_wochenbudgets_usd"]),
                         (WOCHE, {"steuerung_deckel_usd_tag": 5.0}, 35.0, {"A": 20.0, "Q": 15.0}, 35.0), "Gleichheit ist erlaubt")
        self.wb_setzen(14.99, einheit="Q")
        daten = self.deckel_weigert("tagesdeckel_ueber_wochenbudget")
        self.assertEqual((daten["mal_sieben_usd"], daten["summe_wochenbudgets_usd"]), (35.0, 34.99))
        self.wb_setzen(15.01, einheit="Q", diese_woche=True)  # derselben Budgetwoche: es zählt der Betrag, der in ihr gilt
        self.assertEqual(self.deckel_pruefen()["summe_wochenbudgets_usd"], 35.01)
        naechste = MONTAG + timedelta(days=7)
        self.deckel_weigert("tagesdeckel_ueber_wochenbudget", zeit=naechste)  # in der nächsten Woche gilt wieder der stehende Betrag
        self.assertEqual(self.deckel_pruefen(werte={"steuerung_deckel_usd_tag": 4.0}, zeit=naechste)["mal_sieben_usd"], 28.0)

    def test_s457_k8neg_tagesdeckel_ohne_wochenbudget_oder_ungueltig(self):
        self.assertEqual(self.deckel_weigert("tagesdeckel_ueber_wochenbudget")["summe_wochenbudgets_usd"], 0.0)
        for wert in (0, -1, "5", True, None):
            with self.subTest(wert=wert):
                self.assertEqual(self.deckel_weigert("konfiguration_ungueltig", werte={"steuerung_deckel_usd_tag": wert})["schluessel"], "steuerung_deckel_usd_tag")
        self.assertEqual(controlling.TAGESDECKEL_SCHLUESSEL, ("steuerung_deckel_usd_tag",))

    def test_s457_k8neg_tagesdeckel_haengt_an_keinem_weg(self):
        """Die Eingaben des Gründers am Terminal werden nicht neu verweigert: Mit einer Konfiguration, die die Bedingung verletzt, gelingt das Setzen."""
        kern.konfiguration_setzen(steuerung_deckel_usd_tag=100)
        self.wb_setzen(20)
        self.assertEqual(self.wb_plan(), 20.0)
        self.deckel_weigert("tagesdeckel_ueber_wochenbudget")
        self.assertEqual([e for e in self.kette() if e.get("ergebnis") == "REFUSED"], [])


class K8NegativStatisch(unittest.TestCase):
    """k8-Negativ: Für f, Tagesdeckel und B gibt es keinen Agentenweg (statisch geprüft). Kein Werkzeug schreibt die Konfiguration, kein Aufruf von
    `konfiguration_setzen` setzt einen Wert des Gründers, keine Handlung der CLI nennt ihn, und kein Code schreibt `zielfreigabe_b`."""

    SCHREIBT_B = re.compile(r"\b(?:INSERT(?:\s+OR\s+\w+)?\s+INTO|REPLACE\s+INTO|UPDATE)\s+zielfreigabe_b\b", re.IGNORECASE)
    # Erlaubte Schreiber von `zielfreigabe_b` als (Datei, Funktion): S-483, Entscheidung Architekt 06.12. (Widerspruch S-457 gegen S-483, Variante a). Die
    # Prüfung meint „kein Agentenweg zu B“: Der einzige Schreiber ist der Weg des Gründers im eigenen Terminal. Er gilt nur, wenn er …_mensch heißt, als erste
    # Anweisung `handlung_weg.nur_gruender_terminal` aufruft und von keinem Werkzeug erreichbar ist (`_b_schreiber_erlaubt`). Höchstens ein Eintrag.
    ERLAUBTE_B_SCHREIBER = (("planpruefung.py", "b_setzen_mensch"),)
    POSITIVLISTE = REPO / "model" / "werkzeug_positivliste.json"

    @staticmethod
    def _ist_werkzeug(funktion):
        return any(ast.unparse(d).startswith("kern.werkzeug") for d in funktion.decorator_list)

    def _werkzeug_namen(self, baeume, positivliste):
        """Jeder Name, über den ein Werkzeug erreichbar ist: jeder Text der Positivliste, jeder Name in einer Registrierung `WERKZEUGE` (Zuweisung, `+=`,
        `append`/`extend`), in `angebot`, im Rumpf eines `kern.werkzeug` und in den Servermodulen `server.py` und `mcp_stdio.py`."""
        namen = set()

        def texte(wert):
            if isinstance(wert, str):
                namen.add(wert)
            elif isinstance(wert, dict):
                for schluessel, unter in wert.items():
                    texte(schluessel)
                    texte(unter)
            elif isinstance(wert, list):
                for unter in wert:
                    texte(unter)

        texte(json.loads(Path(positivliste).read_text(encoding="utf-8")))

        def namen_in(knoten):
            for k in ast.walk(knoten):
                if isinstance(k, ast.Name):
                    namen.add(k.id)
                elif isinstance(k, ast.Attribute):
                    namen.add(k.attr)
                elif isinstance(k, ast.Constant) and isinstance(k.value, str):
                    namen.add(k.value)

        for datei, baum in baeume.items():
            if datei in ("server.py", "mcp_stdio.py"):
                namen_in(baum)
                continue
            for k in ast.walk(baum):
                if isinstance(k, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                    ziele = k.targets if isinstance(k, ast.Assign) else [k.target]
                    if k.value is not None and any("WERKZEUGE" in ast.unparse(z) for z in ziele):
                        namen_in(k.value)
                elif isinstance(k, ast.Call) and isinstance(k.func, ast.Attribute) and "WERKZEUGE" in ast.unparse(k.func.value):
                    for argument in k.args:
                        namen_in(argument)
                elif isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef)) and (k.name == "angebot" or self._ist_werkzeug(k)):
                    for teil in k.body:
                        namen_in(teil)
        return namen

    def _b_schreiber_erlaubt(self, datei, funktion, baum, werkzeug_namen, anzahl):
        """a) heißt …_mensch, b) erste Anweisung nach dem Docstring ruft `handlung_weg.nur_gruender_terminal` auf (Modul importiert `handlung_weg`),
        c) von keinem Werkzeug erreichbar, d) steht in ERLAUBTE_B_SCHREIBER, oberste Ebene des Moduls und genau einmal definiert."""
        if funktion is None or (datei, funktion.name) not in self.ERLAUBTE_B_SCHREIBER or funktion not in baum.body or anzahl[(datei, funktion.name)] != 1:
            return False
        if not funktion.name.endswith("_mensch"):
            return False
        rumpf = funktion.body
        if rumpf and isinstance(rumpf[0], ast.Expr) and isinstance(rumpf[0].value, ast.Constant) and isinstance(rumpf[0].value.value, str):
            rumpf = rumpf[1:]
        erste = rumpf[0] if rumpf else None
        if not (isinstance(erste, ast.Expr) and isinstance(erste.value, ast.Call) and ast.unparse(erste.value.func) == "handlung_weg.nur_gruender_terminal"):
            return False
        if not any(isinstance(k, ast.Import) and any(a.name == "handlung_weg" and a.asname is None for a in k.names) for k in baum.body):
            return False
        return not any("werkzeug" in ast.unparse(d) for d in funktion.decorator_list) and funktion.name not in werkzeug_namen

    def _b_befunde(self, quellen, baeume, positivliste):
        """`b:<Datei>`, wenn die Datei `zielfreigabe_b` außerhalb eines erlaubten Schreibers schreibt."""
        werkzeug_namen = None
        fund = []
        for datei, quelle in quellen.items():
            treffer = list(self.SCHREIBT_B.finditer(quelle))
            if not treffer:
                continue
            baum = baeume[datei]
            funktionen = [k for k in ast.walk(baum) if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef))]
            anzahl = {}
            for k in baum.body:
                if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    anzahl[(datei, k.name)] = anzahl.get((datei, k.name), 0) + 1
            if werkzeug_namen is None:
                werkzeug_namen = self._werkzeug_namen(baeume, positivliste)
            for t in treffer:
                zeile = quelle.count("\n", 0, t.start()) + 1
                umfassend = [f for f in funktionen if (f.decorator_list[0].lineno if f.decorator_list else f.lineno) <= zeile <= f.end_lineno]
                innerste = max(umfassend, key=lambda f: f.lineno, default=None)
                if not self._b_schreiber_erlaubt(datei, innerste, baum, werkzeug_namen, anzahl):
                    fund.append(f"b:{datei}")
                    break
        return fund

    def befunde(self, quellen, positivliste=None):
        """Befund 5 (Nachbesserung S-457): Ein Werkzeug ist auch dann ein Befund, wenn es die Konfiguration über eine Hilfsfunktion schreibt (Aufrufe im
        selben Modul und über `modul.funktion`, transitiv), und ein Aufruf von `konfiguration_setzen`, dessen Schlüssel sich nicht statisch lesen lässt
        (`**name`, `**{name: …}`, Positionsargument), ist ein Befund `dynamisch`."""
        geschuetzt = set(controlling.WERTE_DES_GRUENDERS)
        schreibt = re.compile(r"konfiguration_setzen|json_schreiben\(\s*(?:kern\.)?konfiguration_pfad")
        baeume = {name: ast.parse(quelle) for name, quelle in quellen.items()}
        funktionen, kanten = {}, {}
        for name, baum in baeume.items():
            modul = name.removesuffix(".py")
            for knoten in ast.walk(baum):
                if isinstance(knoten, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    funktionen.setdefault((modul, knoten.name), []).append(knoten)
        for (modul, _), knoten_liste in funktionen.items():
            for f in knoten_liste:
                ziele = set()
                for k in ast.walk(f):
                    if isinstance(k, ast.Call):
                        if isinstance(k.func, ast.Name):
                            ziele.add((modul, k.func.id))
                        elif isinstance(k.func, ast.Attribute) and isinstance(k.func.value, ast.Name):
                            ziele.add((k.func.value.id, k.func.attr))
                kanten[id(f)] = ziele
        erreicht = {id(f) for liste in funktionen.values() for f in liste if schreibt.search(ast.unparse(f))}
        neu = True
        while neu:
            neu = False
            for liste in funktionen.values():
                for f in liste:
                    if id(f) not in erreicht and any(id(g) in erreicht for z in kanten[id(f)] for g in funktionen.get(z, [])):
                        erreicht.add(id(f))
                        neu = True
        fund = []
        for name, quelle in quellen.items():
            for knoten in ast.walk(baeume[name]):
                if isinstance(knoten, ast.FunctionDef) and any(ast.unparse(d).startswith("kern.werkzeug") for d in knoten.decorator_list):
                    if id(knoten) in erreicht:
                        fund.append(f"werkzeug:{name}:{knoten.name}")
                if isinstance(knoten, ast.Call) and ast.unparse(knoten.func).split(".")[-1] == "konfiguration_setzen":
                    if knoten.args:
                        fund.append(f"dynamisch:{name}:{knoten.lineno}")
                    for argument in knoten.keywords:
                        if argument.arg:
                            namen = [argument.arg]
                        elif isinstance(argument.value, ast.Dict) and all(isinstance(k, ast.Constant) for k in argument.value.keys):
                            namen = [k.value for k in argument.value.keys]
                        else:
                            namen = []
                            fund.append(f"dynamisch:{name}:{knoten.lineno}")
                        fund += [f"setzt:{name}:{knoten.lineno}:{n}" for n in namen if n in geschuetzt]
        return fund + self._b_befunde(quellen, baeume, positivliste or self.POSITIVLISTE)

    def _varianten(self, original):
        """Quelltext-Varianten von planpruefung.py (nur im Test, der Produktcode bleibt unverändert): je eine Bedingung für den erlaubten Schreiber verletzt."""
        aufruf = '    handlung_weg.nur_gruender_terminal(mensch, "planpruefer.b_setzen")\n'
        kopf = "@kern.antwortet\ndef b_setzen_mensch("
        for teil in (aufruf, kopf):
            self.assertEqual(original.count(teil), 1, teil)
        funktion = next(k for k in ast.parse(original).body if isinstance(k, ast.FunctionDef) and k.name == "b_setzen_mensch")
        quelle = "@kern.antwortet\n" + ast.get_source_segment(original, funktion) + "\n"
        return {
            "ohne_nur_gruender_terminal": (original.replace(aufruf, ""), None, {}),
            "nur_gruender_terminal_nicht_zuerst": (original.replace(aufruf, "    akteur = None\n" + aufruf), None, {}),
            "anderer_name": (original.replace(kopf, "@kern.antwortet\ndef b_setzen("), None, {}),
            "anderer_name_mensch": (original.replace(kopf, "@kern.antwortet\ndef b_eintragen_mensch("), None, {}),
            "positivliste": (original, "b_setzen_mensch", {}),
            "werkzeuge_registrierung": (original, None, {"registrierung.py": "import planpruefung\nWERKZEUGE = [planpruefung.b_setzen_mensch]\n"}),
            "werkzeug_ruft_auf": (original, None, {"weg.py": '@kern.werkzeug("x")\ndef w(ziel):\n    return planpruefung.b_setzen_mensch("gruender", ziel, 1.0)\n'}),
            "als_werkzeug": (original.replace(kopf, '@kern.werkzeug("B setzen")\ndef b_setzen_mensch('), None, {}),
            "zweite_kopie": (original + "\n\n" + quelle, None, {}),
        }

    def test_s457_k8neg_kein_agentenweg_fuer_f_tagesdeckel_und_b(self):
        self.assertEqual(set(controlling.WERTE_DES_GRUENDERS), {"deckel_faktor_f", "steuerung_deckel_usd_tag", "da_n_pruefung", "da_n_faktor"})
        quellen = {p.name: p.read_text(encoding="utf-8") for p in sorted(PLATTFORMEN_ORDNER.glob("*.py"))}
        self.assertEqual(self.befunde(quellen), [])
        self.assertEqual([h for h in _handlungen() if re.search(r"deckel|faktor|zielfreigabe|konfiguration", h)], [])
        self.assertNotIn("konfiguration_setzen", (REPO / "model" / "werkzeug_positivliste.json").read_text(encoding="utf-8"))
        # Entscheidung Architekt 06.12. (S-483): genau ein erlaubter Schreiber von B; jede Variante, die eine seiner Bedingungen verletzt, ist ein Befund.
        self.assertEqual(len(self.ERLAUBTE_B_SCHREIBER), 1)
        self.assertTrue(self.SCHREIBT_B.search(quellen["planpruefung.py"]), "der erlaubte Schreiber muss geprüft werden, nicht fehlen")
        positivliste = json.loads(self.POSITIVLISTE.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as ordner:
            ordner = Path(ordner)

            def lauf(texte, eintrag):
                liste = json.loads(json.dumps(positivliste))
                if eintrag:
                    liste["plattformen"]["controlling"].append(eintrag)
                (ordner / "positivliste.json").write_text(json.dumps(liste), encoding="utf-8")
                for p in ordner.glob("*.py"):
                    p.unlink()
                for datei, text in texte.items():
                    (ordner / datei).write_text(text, encoding="utf-8")
                gelesen = {p.name: p.read_text(encoding="utf-8") for p in sorted(ordner.glob("*.py"))}
                return self.befunde(gelesen, ordner / "positivliste.json")

            original = quellen["planpruefung.py"]
            self.assertEqual(lauf({"planpruefung.py": original}, None), [], "Gegenprobe: die unveränderte Kopie ist kein Befund")
            for name, (text, eintrag, weitere) in self._varianten(original).items():
                with self.subTest(variante=name):
                    self.assertNotEqual((text, eintrag, weitere), (original, None, {}))
                    self.assertIn("b:planpruefung.py", lauf({"planpruefung.py": text, **weitere}, eintrag))

    def test_s457_k8neg_statische_pruefung_erkennt_einen_agentenweg(self):
        """Gegenprobe: Ein Werkzeug, das die Konfiguration schreibt, ein Setzen von f und Tagesdeckel und ein Schreiben von B sind Befunde."""
        probe = ('@kern.werkzeug("x")\ndef w():\n    kern.konfiguration_setzen(eur_je_usd=1)\n'
                 'def h():\n    kern.konfiguration_setzen(deckel_faktor_f=3)\n    kern.konfiguration_setzen(**{"steuerung_deckel_usd_tag": 9})\n'
                 'SQL = "INSERT INTO zielfreigabe_b (freigabe, b_eur, ts) VALUES (?, ?, ?)"\n')
        self.assertEqual(self.befunde({"probe.py": probe}), ["werkzeug:probe.py:w", "setzt:probe.py:5:deckel_faktor_f",
                                                             "setzt:probe.py:6:steuerung_deckel_usd_tag", "b:probe.py"])


class K2Z5(Hilfen, FirmaTest):
    """k2-Z5 je Weg mit den installierten Namen (plan, wochenbudget.setzen, kosten, Werkzeug kosten_setzen), mit gültigem DA-n und eingeschalteter Prüfung in
    der Fixture: Nichts davon öffnet einen Weg. Die Stab-Sitzung ist kein Prüfgegenstand (vorgabe, Fall 5)."""

    BEFEHLE = {"plan": ("plan", "einheit", "A", "betrieb", "100"), "wochenbudget.setzen": ("wochenbudget", "setzen", "A", "20"),
               "kosten": ("kosten", "Hosting", "fix", "120")}

    def setUp(self):
        super().setUp()
        einschalten()
        self.wb_setzen(10)
        self.da = da_n_fixture()

    @contextmanager
    def architekt_sitzung(self):
        """Die Session des Architekten: Claude Code außerhalb der Firma, ohne Variable der Firma, mit CLAUDECODE."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def unveraendert(self):
        self.assertEqual(self.wb_plan(), 10.0)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM plaene").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kosten").fetchone()[0], 0)
        self.assertEqual(self.da_basiswert(self.da), 10.0)

    def test_s457_k2z5_agent_an_der_cli_nur_mensch_im_eigenen_terminal(self):
        for agent in ("stabs-agent", "unternehmensarchitekt", "einheit-a-po", "a1-autor-1"):
            for handlung, argumente in self.BEFEHLE.items():
                with self.subTest(agent=agent, handlung=handlung), self.als(agent):
                    text = befehl(*argumente, "--mensch", "gruender")
                    self.assertTrue(text.startswith("REFUSED nur_mensch_im_eigenen_terminal"), text)
        self.unveraendert()

    def test_s457_k2z5_werkzeug_kosten_setzen_nur_menschen(self):
        for agent in ("stabs-agent", "unternehmensarchitekt", "einheit-a-po", "q1-controller-1"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(controlling.kosten_setzen("Hosting", "fix", 120), "nur_menschen")
        with kern.im_kontext(da_kontext(self.da)):
            self.nein(controlling.kosten_setzen("Hosting", "fix", 120), "nur_menschen")
        self.unveraendert()

    def test_s457_k2z5_architektenweg_nur_gruender_terminal_e16_04(self):
        """Auch mit gültigem DA-n und eingeschalteter Prüfung: `--als architekt` (Dauerauftrag, Chat, ohne Grundlage) verweigert `nur_gruender_terminal` mit
        Zeile E16-04."""
        chat = ("--chat-klausel", "Erhöhe das Wochenbudget der Einheit A.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", SITZUNG)
        for handlung, argumente in self.BEFEHLE.items():
            for grundlage in (("--dauerauftrag", self.da), chat, ()):
                with self.subTest(handlung=handlung, grundlage=grundlage[:1]), self.architekt_sitzung():
                    text = befehl(*argumente, "--als", "architekt", *grundlage)
                    self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
            with self.architekt_sitzung(), kern.im_kontext(kern.plattform_kontext("cli")):
                antwort = dauerauftrag.als_architekt(handlung, dauerauftrag=self.da)
            self.nein(antwort, "nur_gruender_terminal")
            self.assertEqual((antwort["daten"]["handlung"], antwort["daten"]["zeile"]), (handlung, "E16-04"))
        self.assertEqual(handlung_weg.ZEILEN["E16-04"], {"id": "E16-04", "bindung": handlung_weg.NUR_TERMINAL, "stab_sitzung": True, "vollmacht": True,
                                                         "cli": ("plan", "wochenbudget.setzen", "kosten"), "arten": ("budget", "kosten"), "intern": ()},
                         "E16-04 bleibt unverändert")
        self.assertIn("wochenbudget.setzen", dauerauftrag.NUR_TERMINAL)
        self.unveraendert()
        self.assertEqual(self.da_erhoehungen(), [])

    def test_s457_k2z5_sparring_bei_wochenbudget_setzen_nur_gruender(self):
        with self.als(None), mock.patch.object(kern, "terminal_fehlt", return_value=[]):
            text = befehl(*self.BEFEHLE["wochenbudget.setzen"], "--mensch", "sparring")
            self.assertTrue(text.startswith("REFUSED nur_gruender"), text)
            self.nein(controlling.wochenbudget_setzen_mensch("sparring", "A", 20.0), "nur_gruender")
        self.unveraendert()

    def test_s457_k2z5_sparring_bei_plan_und_kosten_keine_oeffnung(self):
        """Kein neues Soll (entscheidungen-e34 Nr. 3): Mit DA-n und eingeschalteter Prüfung antwortet der Weg des Sparrings wie ohne."""
        def ergebnisse():
            with self.als(None):
                return (controlling.plan_setzen_mensch("sparring", "einheit", "A", "betrieb", 100)["status"],
                        controlling.kosten_setzen_mensch("sparring", "Hosting", "fix", 120)["status"])
        mit = ergebnisse()
        kern.konfiguration_setzen(da_n_pruefung=None, da_n_faktor=None)
        self.assertEqual(ergebnisse(), mit)
        self.assertEqual(self.da_erhoehungen(), [])

    def test_s457_k2z5_am_terminal_des_gruenders_gelingt_die_handlung(self):
        with self.als(None), mock.patch.object(kern, "terminal_fehlt", return_value=[]):
            for handlung, argumente in self.BEFEHLE.items():
                with self.subTest(handlung=handlung):
                    text = befehl(*argumente, "--mensch", "gruender")
                    self.assertTrue(text.startswith("DECIDED"), text)
        self.assertEqual(self.wb_plan(), 20.0)
        self.assertEqual(self.da_basiswert(self.da), 20.0, "der neue stehende Wert des Gründers ist der Basiswert")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT betrag_eur FROM plaene WHERE ebene = 'einheit' AND bezug = 'A' AND topf = 'betrieb'").fetchone()[0], 100.0)
            self.assertEqual(db.execute("SELECT jahreswert_eur FROM kosten WHERE posten = 'Hosting'").fetchone()[0], 120.0)
        self.assertEqual(self.da_erhoehungen(), [])


class K2Z5AusnahmeBisD(Hilfen, ZmBasis):
    """k2-Z5 Fall 6 (Regression, gebaut in S-455, k8-BD): Die Ausnahme bis D bleibt grün, auch mit gültigem DA-n und eingeschalteter Prüfung."""

    def setUp(self):
        super().setUp()
        einschalten()
        self.da = da_n_fixture()
        self.schalter_fixture("k8-BD")

    def test_s457_k2z5_ausnahme_bis_d_bleibt(self):
        self.erschoepft(300)
        self.assertEqual(self.ok(self.architekt_erhoeht(200.0))["nachher_eur"], 200.0)
        self.nein(self.architekt_erhoeht(200.01), "zielmittel_ueber_d")
        self.assertEqual(self.zielmittel(), 200.0)
        self.assertEqual([e["daten"]["nachher_eur"] for e in self.kette() if e["art"] == "budget.erhoehung_bis_d"], [200.0])
        self.assertEqual(self.da_erhoehungen(), [])


class BefundeNachbesserung(Hilfen, FirmaTest):
    """Nachbesserung zu S-457 (Befunde 1 bis 5 der unabhängigen Prüfung). Fixture wie DaNBasis: Uhr Montag 10:00 UTC, Wochenbudget A 10 USD, Faktor 2."""

    def setUp(self):
        super().setUp()
        self.uhr = MONTAG
        patcher = mock.patch.object(kern, "jetzt", lambda: self.uhr)
        patcher.start()
        self.addCleanup(patcher.stop)

    def an(self):
        einschalten()
        self.wb_setzen(10)
        return da_n_fixture()

    def test_s457_befund_1_kein_agent_schreibt_schalter_oder_faktor_in_die_konfiguration(self):
        """Befund 1, trennscharf: Ein Write, Edit, MultiEdit oder Bash eines Agenten auf laufzeit/konfiguration.json scheitert am Guard mit Regel
        `schreiben`; danach bleiben Schalter und Faktor aus und die Datei byte-gleich."""
        import guard
        pfad = kern.konfiguration_pfad()
        vorher = pfad.read_bytes()
        inhalt = json.dumps({controlling.DA_N_SCHALTER: True, controlling.DA_N_FAKTOR: 2})
        formen = ["laufzeit/konfiguration.json", "./laufzeit/konfiguration.json", "werkstatt/../laufzeit/konfiguration.json", str(pfad)]
        for agent, werkzeuge in (("stabs-agent", "Write Edit MultiEdit Bash"), ("unternehmensarchitekt", "Write Edit MultiEdit Bash"), ("a1-po", "Write Edit MultiEdit Bash"),
                                 ("a1-autor-1", "Write Edit")):  # der Autor hat kein Bash und kein MultiEdit im Profil
            with self.als(agent):
                for form in formen:
                    for werkzeug, eingabe in (("Write", {"file_path": form, "content": inhalt}), ("Edit", {"file_path": form, "old_string": "{}", "new_string": inhalt}),
                                              ("MultiEdit", {"file_path": form, "edits": []}), ("Bash", {"command": f"echo '{inhalt}' > {form}"})):
                        if werkzeug not in werkzeuge.split():
                            continue
                        with self.subTest(agent=agent, werkzeug=werkzeug, pfad=form):
                            code, _, fehler = guard.ausfuehren(json.dumps({"tool_name": werkzeug, "tool_input": eingabe, "cwd": str(self.home)}))
                            self.assertEqual(code, 2, fehler)
                            self.assertTrue(fehler.startswith("REFUSED"), fehler)
                            self.assertIn("schreiben", fehler)
        self.assertEqual(pfad.read_bytes(), vorher)
        self.assertEqual((controlling.da_n_eingeschaltet(), controlling.da_n_faktor()), (False, None))

    def test_s457_befund_2_gruender_nimmt_die_erhoehung_unter_dem_da_n_in_derselben_woche_zurueck(self):
        da = self.an()
        with kern.im_kontext(da_kontext(da)):
            self.ok(controlling.da_n_erhoehen(da, {"art": "wochenbudget", "einheit": "A"}, 20.0))
        self.assertEqual(self.wb_plan(), 20.0)
        self.wb_setzen(15, diese_woche=True)  # niedriger als 20: die Zurücknahme gelingt
        self.assertEqual(self.wb_plan(), 15.0)
        eintrag = self.letzter("controlling.wochenbudget_setzen")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["woche"], eintrag["daten"]["vorher_usd"], eintrag["daten"]["betrag_usd"]),
                         ("mensch:gruender", WOCHE, 20.0, 15.0))
        with kern.lesen() as db:
            self.assertEqual(controlling.da_n_erhoehung_der_woche(db, "A", controlling.wochenbudget_stand(db, "A")), "", "die Woche trägt jetzt der Gründer")
        with self.als(None):  # danach gilt wieder: für diese Woche nur höher
            self.nein(controlling.wochenbudget_setzen_mensch("gruender", "A", 12.0, True), "wochenbudget_nur_erhoehen")
        self.assertEqual(self.da_basiswert(da), 10.0, "eine Zahl für diese Woche setzt den Basiswert nicht")

    def test_s457_befund_2_nur_der_gruender_und_nur_unter_einem_da_n(self):
        da = self.an()
        self.wb_setzen(12, diese_woche=True)  # eine Erhöhung des Gründers selbst: weiter nur höher
        with self.als(None):
            self.nein(controlling.wochenbudget_setzen_mensch("gruender", "A", 11.0, True), "wochenbudget_nur_erhoehen")
        with kern.im_kontext(da_kontext(da)):
            self.ok(controlling.da_n_erhoehen(da, {"art": "wochenbudget", "einheit": "A"}, 20.0))
        with kern.im_kontext(architekt("chat")):  # der Weg des Architekten nimmt nicht zurück
            self.nein(controlling.wochenbudget_setzen_mensch("gruender", "A", 11.0, True), "wochenbudget_nur_erhoehen")
        with self.als(None):
            self.nein(controlling.wochenbudget_setzen_mensch("sparring", "A", 11.0, True), "nur_gruender")
        self.assertEqual(self.wb_plan(), 20.0)

    def test_s457_befund_3_ganzer_tag_mit_ende_24_00(self):
        ganz = {"start_utc": "00:00", "ende_utc": "24:00", "tage": ALLE_TAGE}
        self.assertEqual(controlling.fenster_pruefen(ganz), ganz)
        montag = datetime(2026, 11, 16, tzinfo=timezone.utc)
        for zeit in (montag, montag.replace(hour=12), montag.replace(hour=23, minute=59, second=30), montag + timedelta(days=6, hours=23, minutes=59)):
            with self.subTest(zeit=zeit.isoformat()):
                self.assertIs(controlling.im_fenster(ganz, zeit), True)
        nur_montag = {**ganz, "tage": ["mo"]}
        self.assertIs(controlling.im_fenster(nur_montag, montag.replace(hour=23, minute=59, second=59)), True)
        self.assertIs(controlling.im_fenster(nur_montag, montag + timedelta(days=1)), False, "24:00 ist Dienstag 00:00, nicht mehr im Fenster")
        abends = {"start_utc": "20:00", "ende_utc": "24:00", "tage": ["mo"]}
        self.assertEqual([controlling.im_fenster(abends, montag.replace(hour=h, minute=m)) for h, m in ((19, 59), (20, 0), (23, 59))], [False, True, True])
        da = self.an()
        ganzer = da_n_fixture(fenster=ganz)
        self.uhr = MONTAG.replace(hour=23, minute=59, second=30)
        self.da_fall(self.da_erhoehen(da, 15.0), "ausserhalb_fenster")  # 00:00–23:59 bleibt ohne die letzte Minute
        self.ok(self.da_erhoehen(ganzer, 15.0))
        self.assertEqual(self.wb_plan(), 15.0)

    def test_s457_befund_3_start_gleich_ende_mit_hinweis_und_24_00_nur_als_ende(self):
        for fenster in ({"start_utc": "00:00", "ende_utc": "00:00", "tage": ALLE_TAGE}, {"start_utc": "06:00", "ende_utc": "06:00", "tage": ["mo"]}):
            with self.subTest(fenster=fenster), self.assertRaises(kern.Verweigert) as f:
                controlling.fenster_pruefen(fenster)
            self.assertEqual((f.exception.grund, f.exception.daten["fall"]), ("nur_gruender", "fenster_ungueltig"))
            self.assertIn("ende_utc 24:00", f.exception.daten["hinweis"])
        for fenster in ({"start_utc": "24:00", "ende_utc": "06:00", "tage": ALLE_TAGE}, {"start_utc": "00:00", "ende_utc": "24:01", "tage": ALLE_TAGE},
                        {"start_utc": "00:00", "ende_utc": "25:00", "tage": ALLE_TAGE}):
            with self.subTest(fenster=fenster), self.assertRaises(kern.Verweigert) as f:
                controlling.fenster_pruefen(fenster)
            self.assertEqual((f.exception.daten["fall"], "hinweis" in f.exception.daten), ("fenster_ungueltig", False))

    def test_s457_befund_4_sparring_bei_plan_und_kosten_fester_sollwert(self):
        """Befund 4, trennscharf: das bestehende Verhalten als fester Wert, kein neues Soll (entscheidungen-e34 Nr. 3). Heute setzt das Sparring am Terminal
        Plan und Kosten (DECIDED, Akteur mensch:sparring; anders als `wochenbudget.setzen`, dort `nur_gruender`), mit DA-n und eingeschalteter Prüfung wie ohne.
        Ändert jemand diesen Weg in eine Richtung, wird der Test rot."""
        self.an()
        for an in (True, False):
            if not an:
                kern.konfiguration_setzen(da_n_pruefung=None, da_n_faktor=None)
            with self.subTest(an=an), self.als(None):
                plan = controlling.plan_setzen_mensch("sparring", "einheit", "A", "betrieb", 100 + an)
                kosten = controlling.kosten_setzen_mensch("sparring", "Hosting", "fix", 120 + an)
                self.assertEqual(((plan["status"], plan.get("grund")), (kosten["status"], kosten.get("grund"))), SPARRING_PLAN_KOSTEN)
                self.assertEqual((self.letzter("controlling.plan_setzen_mensch")["agent"], self.letzter("controlling.plan_setzen_mensch")["daten"]["betrag"]),
                                 ("mensch:sparring", 100 + an))
            with self.als(None):
                self.nein(controlling.wochenbudget_setzen_mensch("sparring", "A", 20.0), "nur_gruender")
        with kern.lesen() as db:
            self.assertEqual((db.execute("SELECT betrag_eur FROM plaene WHERE ebene = 'einheit' AND bezug = 'A' AND topf = 'betrieb'").fetchone()[0],
                              db.execute("SELECT jahreswert_eur FROM kosten WHERE posten = 'Hosting'").fetchone()[0]), (100.0, 120.0))
        self.assertEqual(self.wb_plan(), 10.0)

    def test_s457_befund_5_werkzeug_ueber_hilfsfunktion_und_berechneter_schluessel(self):
        probe = ('@kern.werkzeug("x")\ndef x(s, w):\n    _hilfe(s, w)\n'
                 'def _hilfe(s, w):\n    kern.konfiguration_setzen(**{s: w})\n'
                 '@kern.werkzeug("y")\ndef y(s, w):\n    andere.setzen(s, w)\n'
                 '@kern.werkzeug("z", liest=True)\ndef z():\n    return kern.konfiguration()\n')
        andere = 'def setzen(s, w):\n    werte = {s: w}\n    kern.konfiguration_setzen(**werte)\n'
        befunde = K8NegativStatisch().befunde({"probe.py": probe, "andere.py": andere})
        self.assertEqual(befunde, ["werkzeug:probe.py:x", "werkzeug:probe.py:y", "dynamisch:probe.py:5", "dynamisch:andere.py:3"])
        tief = ('@kern.werkzeug("t")\ndef t():\n    a()\ndef a():\n    b()\ndef b():\n    json_schreiben(konfiguration_pfad(), {})\n')
        self.assertEqual(K8NegativStatisch().befunde({"tief.py": tief}), ["werkzeug:tief.py:t"])


SPARRING_PLAN_KOSTEN = (("DECIDED", None), ("DECIDED", None))  # Befund 4: der heutige Stand, festgehalten (kein neues Soll)


class QBegriffe(unittest.TestCase):
    """Q-Begriff-D, Q-Begriff-DAn, Q-Begriff-Topf: Die Begriffe heißen im Code und im Modell dasselbe."""

    def test_s457_begriffe_d_dan_und_topf_im_code_und_im_modell(self):
        self.assertEqual((controlling.ERHOEHUNG_ART, controlling.DA_N_ART), ("budget.erhoehung_bis_d", "budget.da_n_erhoehung"))
        self.assertEqual((controlling.TOEPFE, controlling.TAGESDECKEL_SCHLUESSEL), (("betrieb", "weiterentwicklung"), ("steuerung_deckel_usd_tag",)))
        self.assertEqual(controlling.FAKTOR_SCHLUESSEL, "deckel_faktor_f")
        glossar = (REPO / "operator" / "werkzeuge" / "glossar.md").read_text(encoding="utf-8").splitlines()
        eintrag = {z.split("**")[1]: z for z in glossar if z.startswith("- **")}
        self.assertIn("Im Code: `controlling.da_n_pruefen`, `controlling.da_n_erhoehen`, `controlling.DA_N_ART`.", eintrag["Dauerauftrag Nachtbudget DA-n"])
        self.assertNotIn("Ohne Gegenstück", eintrag["Dauerauftrag Nachtbudget DA-n"])
        self.assertIn("D = B × f", eintrag["Deckel D"])
        self.assertIn("`controlling.ERHOEHUNG_ART`", eintrag["Deckel D"])
        self.assertIn("Tagesdeckel je Kalendertag (UTC), Wochenbudget je Budgetwoche", eintrag["Topf-Periode"])
        self.assertIn("budget.da_n_erhoehung", fachtabellen.tabellen()["wochenbudgets"]["akteur"])
        zeilen = yaml.safe_load((REPO / "operator" / "werkzeuge" / "k11-handlungen.yaml").read_text(encoding="utf-8"))["handlungen"]
        nr16 = next(z for z in zeilen if z["nr"] == 16)
        self.assertIn("budget.da_n_erhoehung", nr16["handlung"])
        self.assertNotIn("offen", nr16)


if __name__ == "__main__":
    unittest.main()
