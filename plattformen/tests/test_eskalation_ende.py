"""S-460 (Z-38 A-k9, F-169; Träger C-05, C-06, NZ-11, H-45 Teil, Z36-k9, k9-Negativ, Q-Begriff-bauend, FV-6): Eskalationsstaffel 3, Negativfälle, Begriffe
und Wahl des Ziels.

- k1 (1) k9-Negativ: Einwand am Go, Antrag über D und Zielabnahme gehen an den Gründer, nicht über die Staffel (`eskalation.ueber_staffel`); der eingetragene
  Fachreviewer bekommt keinen Umsetzungslauf.
- k1 (2) Z36-k9: `bauend` setzt die Plattform beim ersten Ziehen, `fachreviewer` der T-PO mit `story_besetzen`; jede andere Rolle wird verweigert. Beides hinter
  dem Schalter von S-459 (`story_besetzen`), die Tests laufen in beiden Stellungen.
- k1 (3) Q-Begriff-bauend: die Felder heißen in Code und Modell `bauend` und `fachreviewer`.
- k1 (4) H-45 Teil: Eine Story ohne Fortschritt endet über alle Stufen in onhold, ihre Eskalation ist danach abgeschlossen (`test_endzustand_onhold`). Schalter
  `staffel_onhold`, ausgeliefert aus; aus bleibt aus.
- k1 (5) NZ-11: Kein Eskalationsziel ist der Architekt; die Staffel endet beim Stab, eine Kopie an den Architekten gibt es nur beim Grund infra.

Stub-Ebene (M-15). Die Uhr ist `kern.jetzt` und wird im Test gestellt (M-4). Antwortcodes und Abschlusscode sind Werte der Fixture, ausgeliefert sind beide
leer; den Schalter setzt nur der Gründer. Dateiname in test_[a-j]*.py (Suite org-plattform)."""
import copy
import importlib
import json
import unittest
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest
from test_staffel import Uhr

import test_go
import test_is_alive_eskalation
import test_takt_wecken
import test_zielmittelregel

import backlog
import bus
import ergebnisse
import eskalation
import is_alive
import is_alive_wecken
import kern
import menschwarten
import profile
import statuslint
import takt
import uebergaenge

CODE = "delegate.task.done"  # ein Antwortcode der Fixture (wie in test_c_k14_eskalation)
STAB = kern.STAB_AGENT
ARCHITEKT = "unternehmensarchitekt"
REPO = PLATTFORMEN_ORDNER.parent
ERWARTET = ("bereit", "zurueck", "gezogen", "in_arbeit", "geprueft_team", "geprueft_aussen")
STAFFEL_SQL = "SELECT COUNT(*) FROM eskalationen WHERE nachricht != '' OR runde > 0"


class Staffel(Uhr, test_is_alive_eskalation.Grundlage):
    """Story S-1 (in_arbeit, ohne Fortschritt) mit Antwortcodes und Abschlusscode aus der Fixture. Befund 1: Die Stufen laufen über den echten Pfad, Is-alive
    zählt die negativen Prüfungen gegen die Frist `umsetzung` (`durchgang`), ohne Mock von `menschwarten.liste`. `beim_menschen` (Fristen in Minuten) nur
    dort, wo der Gegenstand auf einen Menschen wartet."""

    def setUp(self):
        super().setUp()
        self.uhr_stellen()
        self.story()
        self.daten()

    def daten(self, **abschluss):
        daten = copy.deepcopy(is_alive.laden())
        daten["eskalation_abschluss"] = {**daten["eskalation_abschluss"], "antwortcodes": [CODE], "onhold_code": CODE, **abschluss}
        datei = Path(self.home) / "is_alive_s460.json"
        datei.write_text(json.dumps(daten), encoding="utf-8")
        ersatz = mock.patch.object(is_alive, "DATEI", datei)
        ersatz.start()
        self.addCleanup(ersatz.stop)

    def einschalten(self):
        """Nur in der Fixture: der Schalter, wie ihn der Gründer setzt."""
        kern.konfiguration_setzen(staffel_onhold=True)

    def beim_menschen(self, *gegenstaende):
        return mock.patch("menschwarten.liste", return_value=[{"bezug": g, "kennung": f"AS-9{n}"} for n, g in enumerate(gegenstaende or ("S-1",))])

    def eskalieren(self, gegenstand="S-1", grund="steht"):
        with kern.transaktion() as db:
            return eskalation.eskalieren(db, gegenstand, grund, kern.modell())

    def weiter(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            eskalation.weiterstufen()

    def pruefen_is_alive(self, minuten=11):
        """Die Zeit läuft über den Prüfabstand, Is-alive prüft einmal (wie im Takt, ohne Lauf)."""
        self.um(minuten)
        is_alive_wecken.reagieren(kern.modell(), takt._naechster_akteur, [], [], [])

    def durchgang(self, minuten=11):
        """Ein Durchgang wie im Takt: Is-alive prüft, dann stuft die Staffel weiter."""
        self.pruefen_is_alive(minuten)
        self.weiter()

    def alle(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM eskalationen ORDER BY rowid")]

    def status(self, kennung="S-1"):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (kennung,)).fetchone()["status"]

    def setzen(self, status, kennung="S-1"):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (status, kennung))

    def bis_zum_stab(self):
        """Echter Pfad (Befund 1): Is-alive weckt mit der ersten negativen Prüfung und eskaliert mit der zweiten an eskalation[0] (T-PO, Frist umsetzung:2,
        ohne Zeit). Je zwei weitere negative Prüfungen geht die Staffel eine Stufe weiter, bis zum Stab. Liefert die Kennung der Eskalation."""
        self.durchgang()
        self.assertEqual(self.alle(), [])
        self.durchgang()
        (zeile,) = self.alle()
        self.assertEqual((zeile["stufe"], zeile["frist"], zeile["frist_bis"]), (1, "umsetzung:2", ""))
        for stufe in (2, 3):
            self.durchgang()
            self.assertEqual(self.alle()[0]["stufe"], stufe - 1, "eine negative Prüfung reicht nicht")
            self.durchgang()
            self.assertEqual(self.alle()[0]["stufe"], stufe)
        self.assertEqual(self.alle()[0]["empfaenger"], STAB)
        return zeile["id"]

    def bis_zum_stab_beim_menschen(self):
        """Wartet der Gegenstand auf einen Menschen (Mock), laufen die Fristen in Minuten; der Takt stuft ohne Is-alive weiter."""
        kennung = self.eskalieren()
        for stufe in (2, 3):
            self.um(1440)
            self.weiter()
            self.assertEqual(self.alle()[0]["stufe"], stufe)
        self.assertEqual(self.alle()[0]["empfaenger"], STAB)
        return kennung

    def onhold_abschluesse(self):
        return [e for e in self.kette() if e["art"] == "eskalation.abschliessen" and e["daten"].get("ausgang") == "onhold"]

    def kopien(self):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT von, vorgang, status, erledigt_code FROM nachrichten WHERE an = ? AND code = ? ORDER BY rowid",
                                                 (ARCHITEKT, eskalation.KOPIE_CODE))]


class EndzustandOnhold(Staffel):
    """k1 (4), H-45 Teil, A2: Nach der letzten Stufe setzt der Takt onhold und schließt die Eskalation ab, in einer Transaktion."""

    def test_endzustand_onhold(self):
        """Befund 1: über den echten Pfad, ausgelöst durch Is-alive, ohne Mock von `menschwarten.liste`."""
        self.einschalten()
        kennung = self.bis_zum_stab()
        self.durchgang()
        self.assertEqual((self.status(), self.alle()[0]["ende"]), ("in_arbeit", ""), "vor dem Ablauf der Frist des Stabs geschieht nichts")
        self.durchgang()
        (zeile,) = self.alle()
        self.assertEqual((self.status(), zeile["ausgang"], zeile["antwort_code"], bool(zeile["ende"])), ("onhold", "onhold", CODE, True))
        with kern.lesen() as db:
            self.assertIsNone(eskalation.offen(db, "S-1"), "abgeschlossen, nicht offen")
            offen = db.execute("SELECT COUNT(*) FROM nachrichten n JOIN eskalation_nachrichten e ON e.nachricht = n.id WHERE n.status = 'offen'").fetchone()[0]
            claim = db.execute("SELECT claim_agent FROM eintraege WHERE id = 'S-1'").fetchone()["claim_agent"]
        self.assertEqual((offen, claim), (0, None), "jede Nachricht der Staffel ist erledigt, der Claim ist frei")
        daten = self.letzter("eskalation.staffel_onhold")["daten"]
        self.assertEqual((daten["id"], daten["gegenstand"], daten["von"], daten["stufe"], daten["antwort_code"]), (kennung, "S-1", "in_arbeit", 3, CODE))
        abschluss = self.letzter("eskalation.abschliessen")["daten"]
        self.assertEqual((abschluss["id"], abschluss["ausgang"], abschluss["akteur"]), (kennung, "onhold", eskalation.PLATTFORM))
        self.um(5000)
        self.durchgang()
        self.assertEqual((len(self.alle()), len(self.onhold_abschluesse())), (1, 1), "danach geschieht nichts mehr")

    def test_s460_befund_1_ohne_fortschritt_endet_ueber_is_alive_in_onhold(self):
        """Befund 1 (k1 (4), H-45 Teil): Eine Story ohne Fortschritt und ohne wartenden Menschen endet über alle Stufen in onhold, ausgelöst durch Is-alive.
        Is-alive sendet nur einmal an eskalation[0]; jede weitere negative Prüfung zählt gegen die Frist umsetzung, weiter stuft der Takt."""
        self.einschalten()
        with kern.lesen() as db:
            self.assertEqual([e for e in menschwarten.liste(db) if "S-1" in (e["bezug"], e["kennung"])], [], "kein Mensch, auf den die Story wartet")
        kennung = self.bis_zum_stab()
        for _ in range(2):
            self.durchgang()
        (zeile,) = self.alle()
        self.assertEqual((zeile["id"], self.status(), zeile["ausgang"], bool(zeile["ende"])), (kennung, "onhold", "onhold", True))
        self.assertEqual([e["reaktion"] for e in self.eintraege()], ["geweckt", "eskaliert", *["gezaehlt"] * 6])
        self.assertEqual([(e["staffel"]["eskalationsrunde"], e["staffel"]["pruefungen"]) for e in self.eintraege()[2:]],
                         [(1, 1), (1, 2), (2, 1), (2, 2), (3, 1), (3, 2)], "je Runde zwei negative Prüfungen")
        with kern.lesen() as db:
            staffel = [tuple(z) for z in db.execute("SELECT von, an FROM nachrichten WHERE code = 'escalation.raise' AND vorgang = 'S-1' ORDER BY rowid")]
        self.assertEqual(staffel, [("plattform", "a1-po"), ("takt", "einheit-a-po"), ("takt", STAB)], "Is-alive nur an eskalation[0], weiter der Takt")

    def test_s460_ohne_umsetzungsrunde_zaehlt_is_alive_nicht(self):
        """Befund 1, Gegenprobe: Ohne offene Runde mit Frist umsetzung bleibt Is-alive nach der Eskalation stumm wie bisher (kein Eintrag, keine Marke)."""
        self.durchgang()
        self.durchgang()
        with kern.transaktion() as db:
            db.execute("UPDATE eskalationen SET frist = 'mensch:1440', frist_bis = ?", (kern.in_minuten(1440),))
        self.durchgang()
        self.assertEqual([e["reaktion"] for e in self.eintraege()], ["geweckt", "eskaliert"])
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (eskalation.UMSETZUNG_MARKE + "S-1",)).fetchone())

    def test_s460_onhold_und_abschluss_in_einer_transaktion(self):
        """Fehlt der Abschluss, geschieht auch kein Statuswechsel."""
        self.einschalten()
        self.bis_zum_stab()
        self.durchgang()
        self.pruefen_is_alive()
        with mock.patch.object(eskalation, "abschliessen", side_effect=kern.Verweigert("antwortcode_unbekannt")):
            self.weiter()
        self.assertEqual((self.status(), self.alle()[0]["ende"]), ("in_arbeit", ""))
        self.assertIsNone(self.letzter("eskalation.staffel_onhold"))
        self.weiter()  # derselbe Stand ohne Störung: beides geschieht
        self.assertEqual((self.status(), self.alle()[0]["ausgang"]), ("onhold", "onhold"))

    def test_s460_nur_aus_den_zustaenden_die_is_alive_prueft(self):
        """E2: bereit, zurueck, gezogen, in_arbeit, geprueft_team, geprueft_aussen; nicht entwurf, nicht blockiert, nicht am Ende."""
        self.einschalten()
        self.bis_zum_stab()
        self.durchgang()
        self.pruefen_is_alive()  # die zweite negative Prüfung an der Stufe Stab: abgelaufen
        for status in ("blockiert", "entwurf"):
            with self.subTest(status=status):
                self.setzen(status)
                self.um(1440)
                self.weiter()
                self.assertEqual((self.status(), self.alle()[0]["ende"]), (status, ""))
        self.setzen("geprueft_aussen")
        self.weiter()
        self.assertEqual((self.status(), self.alle()[0]["ausgang"]), ("onhold", "onhold"))
        self.assertEqual(self.letzter("eskalation.staffel_onhold")["daten"]["von"], "geprueft_aussen")

    def test_s460_planung_bekommt_kein_onhold(self):
        """Nur die Ebene Story: Für Ziel und Planung gibt es keinen Weg nach onhold (S-596)."""
        self.einschalten()
        with kern.transaktion() as db:
            db.execute("INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES ('PL-9', 'freigegeben', 2, 'mensch:gruender', 't', 't')")
            bus.plattform_senden(db, "plattform", "Stab", "escalation.raise", "PL-9", "x")
        self.um(30)
        self.weiter()
        with kern.transaktion() as db:
            self.assertIsNone(eskalation.staffel_ende(db, db.execute("SELECT * FROM eskalationen WHERE gegenstand = 'PL-9'").fetchone(), eskalation.stufen()))
            self.assertEqual(db.execute("SELECT status FROM planungen WHERE id = 'PL-9'").fetchone()["status"], "freigegeben")
        self.assertEqual([(z["gegenstand"], z["stufe"], z["ende"]) for z in self.alle()], [("PL-9", 3, "")])


class SchalterAus(Staffel):
    """A11, A4: Schalter aus, ohne oder mit ungültigem Abschlusscode: Nach der letzten Stufe geschieht nichts, kein Status, die Eskalation bleibt offen."""

    def test_s460_staffel_onhold_aus_bleibt_aus(self):
        self.bis_zum_stab()
        for _ in range(2):
            self.durchgang()
        for wert in (False, "true", 1, "ja", {"an": True}):
            with self.subTest(wert=wert):
                kern.konfiguration_setzen(staffel_onhold=wert)
                self.durchgang()
                self.assertEqual((self.status(), self.alle()[0]["ende"], self.onhold_abschluesse()), ("in_arbeit", "", []))
        self.einschalten()
        for abschluss in ({"onhold_code": ""}, {"onhold_code": "info.share"}, {"onhold_code": None}):
            with self.subTest(abschluss=abschluss):
                self.daten(**abschluss)
                self.durchgang()
                self.assertEqual((self.status(), self.alle()[0]["ende"], self.onhold_abschluesse()), ("in_arbeit", "", []))
        self.daten()  # Gegenprobe: derselbe Stand mit gültigem Code in der Fixture
        self.weiter()
        self.assertEqual(self.status(), "onhold")

    def test_s460_vorlage_an_den_gruender_haelt_onhold(self):
        """A3: Legt der Stab dem Gründer vor (`melden`, Stab-Verb), bleibt die Eskalation offen; ohne offene Vorlage folgt onhold."""
        self.einschalten()
        self.bis_zum_stab()
        self.durchgang()
        self.pruefen_is_alive()  # die zweite negative Prüfung an der Stufe Stab: abgelaufen
        with kern.transaktion() as db:
            eskalation.melden(db, STAB, "S-1", "stab_verb", "gruender", "S-1", "Vorlage an den Gründer")
        self.weiter()
        self.assertEqual((self.status(), self.alle()[0]["ende"]), ("in_arbeit", ""), "0 Statuswechsel")
        with kern.lesen() as db:
            self.assertTrue(eskalation.vorlage_offen(db, "S-1"))
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt', erledigt_code = ? WHERE an = 'gruender' AND vorgang = 'S-1'", (CODE,))
        self.weiter()
        self.assertEqual(self.status(), "onhold")

    def test_s460_befund_2_wartet_auf_menschen_kein_onhold(self):
        """Befund 2: S-1 in geprueft_aussen mit offenem Außenschritt AS-9 bei gruender. Die Eskalation läuft mit Frist mensch bis zum Stab, der Stab antwortet
        nicht: kein onhold, die Eskalation bleibt offen, solange AS-9 beim Gründer liegt. Gegenprobe: entschieden, dann onhold."""
        self.einschalten()
        self.setzen("geprueft_aussen")
        with kern.transaktion() as db:
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                       "VALUES ('AS-9', 'werkzeug', 'S-1', 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'a1-po', ?)", (kern.jetzt_iso(),))
        with kern.lesen() as db:
            self.assertTrue(eskalation.wartet_auf_menschen(db, "S-1"))
        kennung = self.bis_zum_stab_beim_menschen()
        self.assertEqual(self.alle()[0]["frist"], "mensch:1440")
        for _ in range(3):
            self.um(1440)
            self.weiter()
            self.assertEqual((self.status(), self.alle()[0]["ende"], self.onhold_abschluesse()), ("geprueft_aussen", "", []))
        with kern.lesen() as db:
            self.assertEqual(eskalation.offen(db, "S-1")["id"], kennung, "die Eskalation bleibt offen")
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET status = 'abgeschlossen', entschieden = ? WHERE id = 'AS-9'", (kern.jetzt_iso(),))
        self.weiter()
        self.assertEqual((self.status(), self.alle()[0]["ausgang"]), ("onhold", "onhold"))


class Ausgeliefert(FirmaTest):
    """A11 (a), (b): ausgeliefert aus; kein Agentenweg setzt den Schalter."""

    def test_s460_ausgeliefert_aus_und_ohne_werte_des_gruenders(self):
        self.assertFalse(eskalation.onhold_an())
        self.assertNotIn(eskalation.SCHALTER_ONHOLD, kern.KONFIG_STANDARD)
        vorlage = json.loads((REPO / "bootstrap" / "vorlagen" / "konfiguration.json").read_text(encoding="utf-8"))
        self.assertNotIn(eskalation.SCHALTER_ONHOLD, vorlage)
        daten = is_alive.laden()
        self.assertEqual((daten["eskalation_abschluss"]["onhold_code"], daten["eskalation_abschluss"]["antwortcodes"]), ("", ["escalation.close", "delegate.task.return", "delegate.task.done"]))  # S-869: V-1 gesetzt, V-2 leer
        self.assertEqual(eskalation.onhold_code(), "")
        for wert in (False, "true", 1, None, [True]):
            with self.subTest(wert=wert):
                kern.konfiguration_setzen(staffel_onhold=wert)
                self.assertFalse(eskalation.onhold_an())
        kern.konfiguration_pfad().write_text("{unlesbar", encoding="utf-8")
        self.assertFalse(eskalation.onhold_an(), "unlesbar ist aus")
        kern.json_schreiben(kern.konfiguration_pfad(), {eskalation.SCHALTER_ONHOLD: True})
        self.assertTrue(eskalation.onhold_an())

    def test_s460_kein_agentenweg_setzt_den_schalter(self):
        """Den Schalter setzt nur der Gründer in laufzeit/konfiguration.json; kein Werkzeug, kein Befehl der CLI, keine Vollmacht und kein Dauerauftrag
        nennen ihn."""
        for plattform in profile.PLATTFORMEN:
            for werkzeug in importlib.import_module(plattform).WERKZEUGE:
                with self.subTest(werkzeug=werkzeug.werkzeug["name"]):
                    self.assertNotIn(eskalation.SCHALTER_ONHOLD, werkzeug.werkzeug["name"])
                    self.assertNotIn(eskalation.SCHALTER_ONHOLD, json.dumps(werkzeug.werkzeug, ensure_ascii=False, default=str))
        for datei in ("cli.py", "vollmacht.py", "dauerauftrag.py", "handlung_weg.py", "kern.py"):
            with self.subTest(datei=datei):
                self.assertNotIn(eskalation.SCHALTER_ONHOLD, (PLATTFORMEN_ORDNER / datei).read_text(encoding="utf-8"))


class Kopie(Staffel):
    """k1 (5), NZ-11, A8: Je eine Eskalation aus k9 (Grenze der Fortsetzungen) und k13 (belegte infra-Rückgabe, Stub) enden nach der letzten Stufe beim Stab.
    Der Architekt ist bei keiner Ziel; eine Kopie an ihn entsteht nur beim Grund infra."""

    def test_s460_k9_und_k13_enden_beim_stab_kopie_nur_bei_infra(self):
        self.einschalten()
        self.story(kennung="S-2", claim="a1-autor-2")
        with self.beim_menschen("S-1", "S-2"):
            with kern.transaktion() as db:
                self.assertIsNotNone(takt._grenze_eskalieren(db, "S-1", "umsetzung an S-1: an der Grenze der Fortsetzungen, der Takt weckt dafür nicht mehr."))
                eskalation.eskalieren(db, "S-2", "infra: belegtes Hindernis HN-1 (Stub für k13)", kern.modell())
            self.assertEqual(self.kopien(), [], "auf den Stufen vor dem Stab keine Kopie")
            for _ in range(2):
                self.um(1440)
                self.weiter()
            self.assertEqual([(z["gegenstand"], z["stufe"], z["empfaenger"]) for z in self.alle()], [("S-1", 3, STAB), ("S-2", 3, STAB)])
            self.assertEqual(self.kopien(), [(eskalation.PLATTFORM, "S-2", "erledigt", bus.MITWISSEN)])
        self.um(1440)  # Befund 2: Erst wenn kein Mensch mehr wartet, endet die Staffel in onhold
        self.weiter()
        self.assertEqual([(z["gegenstand"], z["ausgang"]) for z in self.alle()], [("S-1", "onhold"), ("S-2", "onhold")])
        self.assertEqual(len(self.kopien()), 1, "der Abschluss schickt keine zweite Kopie")
        with kern.lesen() as db:
            empfaenger = [z["an"] for z in db.execute("SELECT an FROM eskalation_empfaenger")]
            an_architekt = db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = ? AND code IN ('escalation.raise', 'escalation.next_level')",
                                      (ARCHITEKT,)).fetchone()[0]
        self.assertNotIn(ARCHITEKT, empfaenger)
        self.assertEqual(an_architekt, 0)
        self.assertNotIn(ARCHITEKT, [z["empfaenger"] for z in self.alle()])
        self.assertEqual(is_alive.laden()["kopie_architekt"], ["infra"], "die Liste steht als Daten und nennt nur infra")
        self.assertEqual((eskalation.grund_code("infra: x"), eskalation.grund_code("umsetzung an S-1: x"), eskalation.grund_code(": x")), ("infra", "umsetzung", ""))

    def test_s460_befund_kopie_aus_den_daten_am_gegenstand(self):
        """Zweite Nachbesserung, Befund 2 (A8): Ob der Grund das System betrifft, sagen Rückgabe-Art infra, Ursache infrastruktur oder ein offenes Hindernis am
        Gegenstand, nicht der Anfang des Grundtexts. Die Gründe sind die echten der Erzeuger (Is-alive, `takt._hindernisse_fuehren`), keiner beginnt mit infra.
        S-1: jüngste Rückgabe Art infra; S-2: offenes Hindernis (belegte infra-Rückgabe, ohne Zeile in rueckgaben); S-3: Ursache infrastruktur; S-4: früher
        infra, die jüngste Rückgabe ist bau, also keine Kopie. Dritte Nachbesserung, Befund 1/2 (trennscharf): Die Rückgabe zählt nur, solange die Story aus ihr
        `zurueck` steht, wie nach einem echten `zurueckgeben`; S-5: infra-Rückgabe, danach wieder gezogen (in_arbeit), also keine Kopie."""
        self.setzen("zurueck")
        for kennung, claim, status in (("S-2", "a1-autor-2", "in_arbeit"), ("S-3", "a1-autor-1", "zurueck"), ("S-4", "a1-autor-2", "zurueck"),
                                       ("S-5", "a1-autor-1", "in_arbeit")):
            self.story(kennung=kennung, claim=claim, status=status)
        with kern.transaktion() as db:
            ergebnisse.rueckgabe_schreiben(db, "S-1", 1, "infra", "a1-autor-1", ursache="infrastruktur")
            db.execute("INSERT INTO hindernisse (id, story, art, kennung, von, ts) VALUES ('HN-901', 'S-2', 'werkzeug', 'AS-901', 'a1-autor-2', ?)",
                       (kern.jetzt_iso(),))
            ergebnisse.rueckgabe_schreiben(db, "S-3", 1, "sonstiges", "a1-autor-1", ursache="infrastruktur")
            ergebnisse.rueckgabe_schreiben(db, "S-4", 1, "infra", "a1-autor-2", ursache="infrastruktur")
            ergebnisse.rueckgabe_schreiben(db, "S-4", 2, "sonstiges", "a1-po", ursache="bau")
            ergebnisse.rueckgabe_schreiben(db, "S-5", 1, "infra", "a1-autor-1", ursache="infrastruktur")
        gruende = {"S-1": "Is-alive S-1: Die Story steht, Eskalation nach 2 negativen Prüfungen.",
                   "S-2": "Story S-2 ist seit 1440 Minuten blockiert (Hindernis HN-901, werkzeug AS-901). Sie läuft weiter, sobald das Hindernis abgeschlossen ist.",
                   "S-3": "Is-alive S-3: Die Story steht, Eskalation nach 2 negativen Prüfungen.",
                   "S-4": "Is-alive S-4: Die Story steht, Eskalation nach 2 negativen Prüfungen.",
                   "S-5": "Is-alive S-5: Die Story steht, Eskalation nach 2 negativen Prüfungen."}
        self.assertEqual({eskalation.grund_code(g) for g in gruende.values()}, {"Is-alive", "Story"}, "kein Grundtext beginnt mit infra")
        with self.beim_menschen(*gruende):
            for kennung, grund in gruende.items():
                self.eskalieren(kennung, grund)
            self.assertEqual(self.kopien(), [], "auf den Stufen vor dem Stab keine Kopie")
            for _ in range(2):
                self.um(1440)
                self.weiter()
        self.assertEqual([(z["gegenstand"], z["stufe"], z["empfaenger"]) for z in self.alle()], [(g, 3, STAB) for g in gruende])
        self.assertEqual(self.kopien(), [(eskalation.PLATTFORM, g, "erledigt", bus.MITWISSEN) for g in ("S-1", "S-2", "S-3")])
        with kern.lesen() as db:
            self.assertEqual([eskalation.system_code(db, g, gruende[g], ("infra",)) for g in gruende], ["infra", "infra", "infra", "", ""])
            self.assertEqual(eskalation.system_code(db, "S-1", gruende["S-1"], ()), "", "ohne Liste in den Daten keine Kopie")
            self.assertNotIn(ARCHITEKT, [z["an"] for z in db.execute("SELECT an FROM eskalation_empfaenger")])
        self.assertNotIn(ARCHITEKT, [z["empfaenger"] for z in self.alle()])

    def test_s460_befund_alte_infra_rueckgabe_gibt_keine_kopie_bei_stillstand(self):
        """Dritte Nachbesserung, Befund 1/2 (k1 (5), NZ-11), das Szenario der Prüfung über den echten Pfad: S-1 wurde wegen Infrastruktur zurückgegeben
        (art sonstiges, ursache infrastruktur, Status zurueck), der Zugang ist repariert, ein T-UT zieht S-1 erneut (in_arbeit) und kommt nicht voran. Is-alive
        eskaliert wegen Stillstand, die Staffel erreicht den Stab: keine Kopie an den Architekten, denn die alte Rückgabe ist nicht der Grund dieser Eskalation."""
        self.setzen("zurueck")
        with kern.transaktion() as db:
            ergebnisse.rueckgabe_schreiben(db, "S-1", 1, "sonstiges", "a1-autor-1", ursache="infrastruktur")
            self.assertEqual(eskalation.system_code(db, "S-1", "Is-alive S-1: Die Story steht", ("infra",)), "infra", "vor dem neuen Ziehen trägt sie den Stand")
        self.setzen("in_arbeit")  # wieder gezogen, ohne neue Rückgabe
        self.bis_zum_stab()
        self.assertEqual(self.kopien(), [], "0 Kopien an den Architekten")
        with kern.lesen() as db:
            self.assertEqual(eskalation.system_code(db, "S-1", self.alle()[0]["grund"], ("infra",)), "")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = ?", (ARCHITEKT,)).fetchone()[0], 0)

    def test_s460_befund_k9_eskalation_bekommt_keine_kopie_aus_der_rueckgabe(self):
        """Vierte Nachbesserung, Befund 1 (k1 (5), NZ-11): Die Rückgabe ist an die laufende Eskalation gebunden, nicht nur an den Zustand der Story. S-1 und
        S-2 stehen beide `zurueck` aus einer gezählten Rückgabe mit art sonstiges und ursache infrastruktur. S-1 eskaliert der Takt an der Grenze der
        Fortsetzungen (k9, `takt._grenze_eskalieren` mit dem Text von `takt._halt_meldung`), S-2 Is-alive wegen Stillstand. Beide enden beim Stab; nur S-2
        bekommt die Kopie, denn bei S-1 ist der Grund die Grenze, nicht die Infrastruktur."""
        self.setzen("zurueck")
        self.story(kennung="S-2", claim="a1-autor-2", status="zurueck")
        with kern.transaktion() as db:
            for kennung in ("S-1", "S-2"):
                ergebnisse.rueckgabe_schreiben(db, kennung, 1, "sonstiges", "a1-autor-1", ursache="infrastruktur")
        stillstand = "Is-alive S-2: Die Story steht, Eskalation nach 2 negativen Prüfungen."
        with self.beim_menschen("S-1", "S-2"):
            with kern.transaktion() as db:
                k9 = takt._halt_meldung(db, db.execute("SELECT * FROM eintraege WHERE id = 'S-1'").fetchone())["meldung"]
                self.assertIsNotNone(takt._grenze_eskalieren(db, "S-1", k9))
            self.eskalieren("S-2", stillstand)
            self.assertFalse(k9.startswith(is_alive_wecken.STEHT_GRUND.format(story="S-1")), "der Grund aus k9 ist kein Stillstand")
            for _ in range(2):
                self.um(1440)
                self.weiter()
        self.assertEqual([(z["gegenstand"], z["stufe"], z["empfaenger"]) for z in self.alle()], [("S-1", 3, STAB), ("S-2", 3, STAB)])
        self.assertEqual(self.kopien(), [(eskalation.PLATTFORM, "S-2", "erledigt", bus.MITWISSEN)], "keine Kopie zur k9-Eskalation")
        with kern.lesen() as db:
            self.assertEqual(eskalation.system_code(db, "S-1", eskalation.offen(db, "S-1")["grund"], ("infra",)), "")
            self.assertEqual(eskalation.system_code(db, "S-2", eskalation.offen(db, "S-2")["grund"], ("infra",)), "infra")
            self.assertNotIn(ARCHITEKT, [z["an"] for z in db.execute("SELECT an FROM eskalation_empfaenger")])

    def test_s460_befund_rueckgabe_nach_beginn_der_eskalation_ist_nicht_ihr_grund(self):
        """Vierte Nachbesserung, Befund 1 (Bindung über den Beginn): S-1 eskaliert Is-alive wegen Stillstand in in_arbeit; erst danach gibt der T-UT sie mit
        Ursache infrastruktur zurück (`zurueck`). Die Rückgabe ist nicht der Grund dieser Eskalation: keine Kopie. Gegenprobe S-2: dieselbe Rückgabe vor
        dem Beginn der Eskalation, dann Kopie."""
        self.story(kennung="S-2", claim="a1-autor-2", status="zurueck")
        with kern.transaktion() as db:
            ergebnisse.rueckgabe_schreiben(db, "S-2", 1, "sonstiges", "a1-autor-2", ursache="infrastruktur")
        with self.beim_menschen("S-1", "S-2"):
            for kennung in ("S-1", "S-2"):
                self.eskalieren(kennung, f"Is-alive {kennung}: Die Story steht, Eskalation nach 2 negativen Prüfungen.")
            self.um(1)
            with kern.transaktion() as db:
                ergebnisse.rueckgabe_schreiben(db, "S-1", 1, "infra", "a1-autor-1", ursache="infrastruktur")
            self.setzen("zurueck")
            for _ in range(2):
                self.um(1440)
                self.weiter()
        self.assertEqual([(z["gegenstand"], z["stufe"], z["empfaenger"]) for z in self.alle()], [("S-1", 3, STAB), ("S-2", 3, STAB)])
        self.assertEqual(self.kopien(), [(eskalation.PLATTFORM, "S-2", "erledigt", bus.MITWISSEN)])
        with kern.lesen() as db:
            self.assertEqual(eskalation.system_code(db, "S-1", eskalation.offen(db, "S-1")["grund"], ("infra",)), "")

    def test_s460_befund_kopie_auch_wenn_die_staffel_frueher_endet(self):
        """Dritte Nachbesserung, Befund 1 (Nebenpunkt): Entfällt jede Stufe nach der laufenden, weil ihr Empfänger derselbe ist (`_am_ende`), liegt die
        Eskalation dort schon beim Stab; bei einem Systemgrund bekommt der Architekt dann die Kopie, genau einmal, und ist weder Ziel noch Empfänger."""
        daten = copy.deepcopy(is_alive.laden())
        daten["eskalation"][1]["ziel"] = "Stab"  # Stufe 2 ist schon der Stab, Stufe 3 entfällt
        datei = Path(self.home) / "is_alive_s460_frueh.json"
        datei.write_text(json.dumps(daten), encoding="utf-8")
        self.story(kennung="S-2", claim="a1-autor-2")
        with mock.patch.object(is_alive, "DATEI", datei), self.beim_menschen("S-1", "S-2"):
            self.eskalieren("S-1", "infra: belegtes Hindernis HN-1 (Stub für k13)")
            self.eskalieren("S-2", "Is-alive S-2: Die Story steht, Eskalation nach 2 negativen Prüfungen.")
            self.assertEqual(self.kopien(), [], "an der ersten Stufe keine Kopie")
            self.um(1440)
            self.weiter()
            self.assertEqual([(z["gegenstand"], z["stufe"], z["empfaenger"]) for z in self.alle()], [("S-1", 2, STAB), ("S-2", 2, STAB)])
            with kern.lesen() as db:
                self.assertTrue(all(eskalation._am_ende(db, z, eskalation.stufen(), kern.modell())
                                    for z in db.execute("SELECT * FROM eskalationen").fetchall()), "Stufe 2 ist die letzte, die gilt")
            self.assertEqual(self.kopien(), [(eskalation.PLATTFORM, "S-1", "erledigt", bus.MITWISSEN)], "Kopie nur beim Systemgrund")
            self.um(1440)
            self.weiter()
        self.assertEqual(len(self.kopien()), 1, "keine zweite Kopie")
        with kern.lesen() as db:
            self.assertNotIn(ARCHITEKT, [z["an"] for z in db.execute("SELECT an FROM eskalation_empfaenger")])
        self.assertNotIn(ARCHITEKT, [z["empfaenger"] for z in self.alle()])

    def test_s460_ueber_staffel_erkennt_die_staffel(self):
        """Gegenprobe zu den Negativfällen: Eine Eskalation der Plattform an T-PO läuft über die Staffel."""
        with kern.lesen() as db:
            self.assertEqual(eskalation.ueber_staffel(db, "S-1"), [])
        kennung = self.eskalieren()
        with kern.lesen() as db:
            befunde = eskalation.ueber_staffel(db, "S-1")
        self.assertIn(f"runde:{kennung}", befunde)
        self.assertTrue(any(b.startswith("nachricht:") for b in befunde))


K9_GRUND = "umsetzung an S-1: an der Grenze der Fortsetzungen, der Takt weckt dafür nicht mehr."


class RS16GrundBleibt(Staffel):
    """RS-16 (F-169, S-460-N1, OPL-78): Der Grund einer Eskalation ist der, mit dem die Staffel begonnen hat. Eine spätere Runde, auch die von Is-alive an
    eskalation[0], ändert ihn nicht; die Kopie an den Architekten richtet sich nach ihm. Is-alive läuft über den echten Pfad (`pruefen_is_alive`, `durchgang`)."""

    def is_alive_eskaliert(self):
        """Is-alive weckt mit der ersten negativen Prüfung und eskaliert mit der zweiten an eskalation[0], an der schon offenen Eskalation."""
        self.pruefen_is_alive()
        self.pruefen_is_alive()
        self.assertEqual([e["reaktion"] for e in self.eintraege()][-1], "eskaliert", "Is-alive eskaliert an der offenen Eskalation")

    def bis_zum_stab_ueber_is_alive(self):
        """Is-alive zählt die negativen Prüfungen gegen die Frist umsetzung, der Takt stuft weiter (`durchgang`), bis die Eskalation beim Stab liegt."""
        for _ in range(8):
            if self.alle()[0]["empfaenger"] == STAB:
                break
            self.durchgang()
        self.assertEqual((self.alle()[0]["stufe"], self.alle()[0]["empfaenger"]), (3, STAB))

    def test_rs16_is_alive_ueberschreibt_den_grund_nicht(self):
        """k1: k9-Eskalation (Grenze der Fortsetzungen), danach eskaliert Is-alive an eskalation[0]. Die Runde ist gebucht, der Grund bleibt der k9-Text; der
        Text von Is-alive steht in der Nachricht der Runde."""
        with kern.transaktion() as db:
            self.assertIsNotNone(takt._grenze_eskalieren(db, "S-1", K9_GRUND))
        (zeile,) = self.alle()
        self.assertEqual((zeile["grund"], zeile["stufe"], zeile["runde"]), (K9_GRUND, 1, 1))
        self.is_alive_eskaliert()
        gesendet = self.letzter("bus.plattform_senden")["daten"]
        self.assertEqual((gesendet["eskalation"], gesendet["stufe"], gesendet["eskalationsrunde"]), (zeile["id"], 1, 2), "die Runde von Is-alive ist gebucht")
        self.assertNotIn("ohne_runde", gesendet)
        with kern.lesen() as db:
            offen = eskalation.offen(db, "S-1")
            nachricht = dict(db.execute("SELECT * FROM nachrichten WHERE id = ?", (gesendet["id"],)).fetchone())
        self.assertEqual((offen["id"], offen["runde"], offen["nachricht"]), (zeile["id"], 2, gesendet["id"]))
        self.assertEqual(offen["grund"], K9_GRUND, "der Grund bleibt der, mit dem die Staffel begonnen hat")
        steht = is_alive_wecken.STEHT_GRUND.format(story="S-1")
        self.assertTrue(any(isinstance(w, str) and w.startswith(steht) for w in nachricht.values()), "der Text von Is-alive steht in der Nachricht")

    def test_rs16_k9_mit_infra_rueckgabe_und_is_alive_keine_kopie(self):
        """k2, Fall (a): S-1 steht `zurueck` aus einer Rückgabe mit Ursache infrastruktur. k9-Eskalation, danach eskaliert Is-alive an derselben Story
        (`bus.plattform_senden` mit `STEHT_GRUND` an eskalation[0], wie `is_alive_wecken._bei_steht`: Is-alive selbst wartet an einer Story in zurueck ohne
        Planung, Grund ohne_planung), dann mit Uhr und `weiter()` bis zum Stab: keine Kopie an den Architekten, denn der Grund bleibt die Grenze."""
        self.setzen("zurueck")
        with kern.transaktion() as db:
            ergebnisse.rueckgabe_schreiben(db, "S-1", 1, "sonstiges", "a1-autor-1", ursache="infrastruktur")
        stillstand = f"{is_alive_wecken.STEHT_GRUND.format(story='S-1')}, Eskalation nach 2 negativen Prüfungen."
        with self.beim_menschen():
            with kern.transaktion() as db:
                self.assertIsNotNone(takt._grenze_eskalieren(db, "S-1", K9_GRUND))
            self.um(1)
            with kern.transaktion() as db:
                ziel = is_alive_wecken.eskalationsziel(is_alive.laden())
                bus.plattform_senden(db, is_alive_wecken.ABSENDER, ziel["ziel"], ziel["code"], "S-1", stillstand)
            gesendet = self.letzter("bus.plattform_senden")["daten"]
            self.assertEqual((gesendet["stufe"], gesendet["eskalationsrunde"]), (1, 2), "die Runde von Is-alive ist gebucht")
            for _ in range(2):
                self.um(1440)
                self.weiter()
        self.assertEqual([(z["gegenstand"], z["stufe"], z["empfaenger"]) for z in self.alle()], [("S-1", 3, STAB)])
        self.assertEqual(self.status(), "zurueck", "die Story steht weiter zurueck aus der Rückgabe")
        self.assertEqual(self.kopien(), [], "keine Kopie zur k9-Eskalation")
        with kern.lesen() as db:
            grund = eskalation.offen(db, "S-1")["grund"]
            self.assertEqual(grund, K9_GRUND)
            self.assertEqual(eskalation.system_code(db, "S-1", grund, ("infra",)), "")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = ?", (ARCHITEKT,)).fetchone()[0], 0)
        self.assertEqual(self.kopien(), [], "keine Kopie zur k9-Eskalation")
        with kern.lesen() as db:
            grund = eskalation.offen(db, "S-1")["grund"]
            self.assertEqual(grund, K9_GRUND)
            self.assertEqual(eskalation.system_code(db, "S-1", grund, ("infra",)), "")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = ?", (ARCHITEKT,)).fetchone()[0], 0)

    def test_rs16_infra_grund_behaelt_die_kopie_nach_is_alive(self):
        """k3, Gegenprobe (Fall b): Grund „infra: …“ ohne Hindernis und ohne Rückgabe am Gegenstand. Is-alive eskaliert an derselben Story, dann bis zum Stab:
        genau eine Kopie, der Architekt ist kein Empfänger."""
        infra = "infra: belegtes Hindernis HN-1 (Stub)"
        self.eskalieren(grund=infra)
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM hindernisse WHERE story = 'S-1'").fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM rueckgaben WHERE eintrag = 'S-1'").fetchone())
        self.is_alive_eskaliert()
        self.bis_zum_stab_ueber_is_alive()
        self.assertEqual(self.kopien(), [(eskalation.PLATTFORM, "S-1", "erledigt", bus.MITWISSEN)])
        with kern.lesen() as db:
            self.assertEqual(eskalation.offen(db, "S-1")["grund"], infra)
            self.assertNotIn(ARCHITEKT, [z["an"] for z in db.execute("SELECT an FROM eskalation_empfaenger")])
        self.assertNotIn(ARCHITEKT, [z["empfaenger"] for z in self.alle()])


class Ziele(FirmaTest):
    """k1 (5), NZ-11 (A-225, A-209): Kein Eskalationsziel ist der Architekt, weder als Rolle noch mit seiner Kennung."""

    def test_s460_nz11_architekt_nie_eskalationsziel(self):
        self.assertEqual([s["ziel"] for s in eskalation.stufen()], ["T-PO", "E-PO", "Stab"], "die Staffel endet beim Stab")
        for ziel in ("unternehmensarchitekt", "Architekt"):
            for nummer in range(3):
                with self.subTest(ziel=ziel, stufe=nummer + 1):
                    daten = copy.deepcopy(is_alive.laden())
                    daten["eskalation"][nummer]["ziel"] = ziel
                    with self.assertRaises(kern.Verweigert) as fehler:
                        eskalation.stufen(daten)
                    self.assertEqual((fehler.exception.grund, fehler.exception.daten["stufe"]), ("eskalationsziel_architekt", nummer + 1))


class ZielIsAlive(Staffel):
    """Zweite Nachbesserung, Befund 1 (NZ-11): Is-alive liest eskalation[0] an `stufen` vorbei (`is_alive_wecken.eskalationsziel`). Auch dort ist der
    Architekt kein Eskalationsziel: Weigerung vor dem Schreiben, keine Nachricht an ihn."""

    def test_s460_befund_is_alive_verweigert_den_architekten_als_erste_stufe(self):
        for ziel in (ARCHITEKT, "Architekt"):
            with self.subTest(ziel=ziel):
                daten = copy.deepcopy(is_alive.laden())
                daten["eskalation"][0]["ziel"] = ziel
                with self.assertRaises(kern.Verweigert) as fehler:
                    is_alive_wecken.eskalationsziel(daten)
                self.assertEqual((fehler.exception.grund, fehler.exception.daten["ziel"]), ("eskalationsziel_architekt", ziel))
        self.assertEqual(is_alive_wecken.eskalationsziel(is_alive.laden())["ziel"], "T-PO", "der ausgelieferte Stand bleibt")
        daten = copy.deepcopy(is_alive.laden())
        daten["eskalation"][0]["ziel"] = ARCHITEKT
        datei = Path(self.home) / "is_alive_architekt.json"
        datei.write_text(json.dumps(daten), encoding="utf-8")
        with mock.patch.object(is_alive, "DATEI", datei):
            self.pruefen_is_alive()  # erste negative Prüfung: wecken
            with self.assertRaises(kern.Verweigert) as fehler:
                self.pruefen_is_alive()  # zweite: die Eskalation an eskalation[0]
        self.assertEqual(fehler.exception.grund, "eskalationsziel_architekt")
        with kern.lesen() as db:
            an_architekt = db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = ?", (ARCHITEKT,)).fetchone()[0]
        self.assertEqual((an_architekt, self.alle()), (0, []), "keine Nachricht an den Architekten, keine Eskalation")
        self.assertEqual([e["reaktion"] for e in self.eintraege()], ["geweckt"], "die Weigerung schreibt nichts")


class GoEinwand(test_go.GoTest):
    """k1 (1), A7: Ein Einwand am Go geht an den Gründer, nicht über die Staffel."""

    def test_s460_k9_negativ_einwand_am_go_geht_an_den_gruender(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        with kern.lesen() as db:
            vorher = {g: eskalation.ueber_staffel(db, g) for g in (kennung, self.story)}
            alt = {z["id"] for z in db.execute("SELECT id FROM nachrichten")}
        self.assertEqual(self.ok(self.vermerk(kennung, ergebnis="einwand", notiz="Seite 2 nennt eine Person mit Namen"))["ergebnis"], "einwand")
        with kern.lesen() as db:
            nachher = {g: eskalation.ueber_staffel(db, g) for g in (kennung, self.story)}
            staffel = db.execute(STAFFEL_SQL).fetchone()[0]
            neu = [dict(z) for z in db.execute("SELECT id, von, an, code FROM nachrichten ORDER BY rowid") if z["id"] not in alt]
        self.assertEqual(nachher, vorher, "nichts über die Staffel")
        self.assertEqual(staffel, 0, "0 Eskalationen mit Stufe oder Runde")
        self.assertIn("gruender", {n["an"] for n in neu}, "der Einwand geht an den Gründer")
        self.assertEqual({n["an"] for n in neu} & {"a1-po", "einheit-a-po", STAB}, set(), "0 Nachrichten an T-PO, E-PO oder Stab")


class AntragUeberD(test_zielmittelregel.Basis):
    """k1 (1), A6: Eine feste Buchung über D (B und D aus der Fixture) ergibt den Antrag nach Zeile 5.4 beim Gründer, nicht über die Staffel."""

    def setUp(self):
        super().setUp()
        self.schalter_fixture("G-35")

    def test_s460_k9_negativ_antrag_ueber_d_geht_an_den_gruender(self):
        self.erschoepft(390)  # Verbrauch 195,00 EUR, D − V = 5,00 < Restbedarf 6,00
        with kern.lesen() as db:
            vorher = {z["id"] for z in db.execute("SELECT id FROM nachrichten")}
            staffel_vorher = eskalation.ueber_staffel(db, self.ziel)
        ergebnis = self.anwenden()
        self.assertEqual(ergebnis["ergebnis"], "anhalten_noetig")
        with kern.lesen() as db:
            neu = [dict(z) for z in db.execute("SELECT id, an, code FROM nachrichten ORDER BY rowid") if z["id"] not in vorher]
            self.assertEqual(eskalation.ueber_staffel(db, self.ziel), staffel_vorher)
            self.assertEqual(eskalation.ueber_staffel(db, ergebnis["antrag"]), [])
            self.assertEqual(db.execute(STAFFEL_SQL).fetchone()[0], 0, "0 Eskalationen mit Stufe oder Runde")
            antrag = db.execute("SELECT art, status, gegenstand FROM freigaben WHERE id = ?", (ergebnis["antrag"],)).fetchone()
        self.assertEqual({n["an"] for n in neu} - {"gruender"}, set(), "0 Nachrichten an T-PO, E-PO oder Stab")
        self.assertEqual((antrag["art"], antrag["status"], json.loads(antrag["gegenstand"])["zeile"]), ("budget", "offen", "5.4"))


class Zielabnahme(FirmaTest):
    """k1 (1), A7: Die Zielabnahme gehört dem Gründer; ein Agent wird verweigert, und nichts läuft über die Staffel."""

    def test_s460_k9_negativ_zielabnahme_nur_beim_gruender(self):
        ziel = self.ziel_bereit()
        for agent in ("stabs-agent", "einheit-a-po", "a1-po", ARCHITEKT):
            with self.subTest(agent=agent), self.als(agent):
                self.assertEqual(backlog.ziel_abnehmen_mensch("gruender", ziel)["status"], "REFUSED")
        with self.als(None):
            self.assertEqual(backlog.ziel_abnehmen_mensch("gruender", ziel)["status"], "REFUSED", "ohne abgenommenes Kind auch beim Gründer nicht")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM eintraege WHERE id = ?", (ziel,)).fetchone()["status"], "bereit")
            self.assertEqual(eskalation.ueber_staffel(db, ziel), [])
            self.assertEqual(db.execute(STAFFEL_SQL).fetchone()[0], 0)

    def test_s460_befund_zielabnahme_kommt_beim_gruender_an_ohne_staffel(self):
        """Zweite Nachbesserung, Befund 3: trennscharf. Mit abgenommenem Kind und erfülltem Kriterium nimmt der Gründer das Ziel ab (positiver Weg); danach ist
        nichts über die Staffel gelaufen. Agenten werden auch in dieser Lage verweigert. Gegenprobe: Dieselbe Prüfung erkennt eine Eskalation über die Staffel."""
        ziel = self.ziel_bereit()
        ts = kern.jetzt_iso()
        with kern.transaktion() as db:
            db.execute("INSERT INTO eintraege (id, ebene, parent, was, fuer_wen, wozu, konsequenz, qualitaet, status, einheit, etappe, ersteller, erstellt, geaendert) "
                       "VALUES ('F-901', 'feature', ?, 'w', 'f', 'w', 'k', 'q', 'abgenommen', 'A', '1', 'x', ?, ?)", (ziel, ts, ts))
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", ziel, "k1", "erfuellt", "Messung im Test"))
        with kern.lesen() as db:
            alt = {z["id"] for z in db.execute("SELECT id FROM nachrichten")}
        for agent in ("stabs-agent", "einheit-a-po", "a1-po", ARCHITEKT):
            with self.subTest(agent=agent), self.als(agent):
                self.assertEqual(backlog.ziel_abnehmen_mensch("gruender", ziel)["status"], "REFUSED")
        with self.als(None):
            self.ok(backlog.ziel_abnehmen_mensch("gruender", ziel))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM eintraege WHERE id = ?", (ziel,)).fetchone()["status"], "abgenommen", "beim Gründer angekommen")
            self.assertEqual(eskalation.ueber_staffel(db, ziel), [])
            self.assertEqual(db.execute(STAFFEL_SQL).fetchone()[0], 0, "0 Eskalationen mit Stufe oder Runde")
            neu = [dict(z) for z in db.execute("SELECT id, an, code FROM nachrichten ORDER BY rowid") if z["id"] not in alt]
        self.assertEqual([n for n in neu if n["an"] in ("a1-po", "einheit-a-po", STAB) and n["code"].startswith("escalation.")], [],
                         "0 Eskalationen an T-PO, E-PO oder Stab")
        with kern.transaktion() as db:  # Gegenprobe: eine Eskalation über die Staffel am selben Ziel fiele auf
            bus.plattform_senden(db, "plattform", "Stab", "escalation.raise", ziel, "Gegenprobe")
        with kern.lesen() as db:
            self.assertNotEqual(eskalation.ueber_staffel(db, ziel), [])
            self.assertEqual(db.execute(STAFFEL_SQL).fetchone()[0], 1)


class Fachreviewer(test_takt_wecken.Basis):
    """k1 (1): Ein Umsetzungslauf durch den eingetragenen Fachreviewer wird nicht geweckt (0 Läufe), auf `test_nur_bauend_geweckt` aufgebaut; hier mit `bauend`
    aus dem ersten Ziehen."""

    def test_s460_k9_negativ_fachreviewer_ohne_umsetzungslauf(self):
        self.k9_ein(backlog.BESETZEN_SCHALTER)  # nur in der Fixture: der Gründer im eigenen Terminal (S-459, Befund 3)
        story = self.story_bereit()
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, fachreviewer="a1-autor-1"))
        with self.als("a1-autor-2"):
            self.ok(backlog.ziehen(story))
            self.ok(backlog.zurueckgeben(story, "Teilstand", ursache="bau"))
        self.rueckgabe(story, art="prueflauf", von="takt", automatisch=True)
        self.assertEqual((self.eintrag(story)["bauend"], self.eintrag(story)["fachreviewer"]), ("a1-autor-2", "a1-autor-1"))
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-2", story)])
        with kern.lesen() as db:
            laeufe = [z["agent"] for z in db.execute("SELECT agent FROM laeufe WHERE story = ?", (story,))]
            self.assertFalse(backlog.zur_umsetzung_weckbar(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone(), "a1-autor-1", kern.modell()))
        self.assertNotIn("a1-autor-1", laeufe, "0 Umsetzungsläufe des Fachreviewers")


class Besetzung(test_takt_wecken.Basis):
    """k1 (2), Z36-k9 (Teil Etappe 4 ohne `mitwirkend`), A1: `bauend` setzt die Plattform beim ersten Ziehen, `fachreviewer` der T-PO; jede andere Rolle wird
    verweigert. Schalter von S-459 in beiden Stellungen."""

    def felder(self, story):
        zeile = self.eintrag(story)
        return zeile["bauend"], zeile["fachreviewer"]

    def test_s460_bauend_beim_ersten_ziehen_wechsel_nur_durch_den_t_po(self):
        # Schalter aus: kein Feld, auch nicht beim Ziehen, und niemand besetzt
        aus = self.story_bereit()
        with self.als("a1-autor-2"):
            self.ok(backlog.ziehen(aus))
            self.ok(backlog.zurueckgeben(aus, "geht so nicht", ursache="bau"))
        for agent in ("a1-po", ARCHITEKT):
            with self.als(agent):
                self.nein(backlog.story_besetzen(aus, fachreviewer="a1-autor-1"), "story_besetzen_aus")
        self.assertEqual(self.felder(aus), ("", ""))
        # Schalter ein (nur in der Fixture: der Gründer im eigenen Terminal, S-459, Befund 3)
        self.k9_ein(backlog.BESETZEN_SCHALTER)
        story = self.story_bereit()
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(story, fachreviewer="a1-autor-1"))
        for agent in ("einheit-a-po", "a1-teamcoach", STAB, ARCHITEKT, "a1-autor-2", "qs-pruefer-1"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(backlog.story_besetzen(story, bauend="a1-autor-2", fachreviewer="a1-autor-2"), "nur_po_des_teams")
        self.assertEqual(self.felder(story), ("", "a1-autor-1"))
        with self.als("a1-autor-2"):
            self.ok(backlog.ziehen(story))
        self.assertEqual(self.felder(story), ("a1-autor-2", "a1-autor-1"), "die Plattform setzt bauend beim ersten Ziehen")
        self.assertEqual(self.letzter("backlog.ziehen")["daten"]["bauend"], "a1-autor-2")
        with self.als("a1-autor-2"):
            self.ok(backlog.zurueckgeben(story, "Teilstand", ursache="bau"))
        for agent in (ARCHITEKT, STAB, "einheit-a-po"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(backlog.story_besetzen(story, bauend="a1-autor-1"), "nur_po_des_teams")
        self.assertEqual(self.felder(story), ("a1-autor-2", "a1-autor-1"), "ein Wechsel durch eine andere Rolle wird verweigert")
        # Befund 3: Das erste Ziehen mit Schalter trägt bauend nach, auch an einer Story, die vor dem Einschalten schon gezogen war (fence > 0)
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(aus))
        self.assertEqual(self.felder(aus), ("a1-autor-1", ""), "das erste Ziehen mit Schalter setzt bauend, auch nach früherem Ziehen")
        # Befund 3: Der Fachreviewer wird nie bauend, er zieht nicht
        dritte = self.story_bereit()
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(dritte, fachreviewer="a1-autor-2"))
        with self.als("a1-autor-2"):
            self.nein(backlog.ziehen(dritte), "fachreviewer_zieht_nicht")
        self.assertEqual(self.felder(dritte), ("", "a1-autor-2"))

    def test_s460_befund_3_fachreviewer_zieht_nicht_bauend_wird_nachgetragen(self):
        """Befund 3 (k1 (2), k9): Mit Schalter verweigert `ziehen` den eingetragenen Fachreviewer (fachreviewer_zieht_nicht); der nächste T-UT wird bauend,
        auch wenn die Story vorher schon gezogen war. Der Takt vergibt die Umsetzung nicht an den Fachreviewer. Aus bleibt aus: ohne Schalter wie bisher."""
        vorher = self.story_bereit()
        with self.als("a1-autor-2"):  # Schalter aus: gezogen ohne bauend, fence > 0
            self.ok(backlog.ziehen(vorher))
            self.ok(backlog.zurueckgeben(vorher, "Teilstand", ursache="bau"))
        self.setze(vorher, fachreviewer="a1-autor-2")
        with self.als("a1-autor-2"):
            self.ok(backlog.ziehen(vorher))  # aus bleibt aus: keine neue Weigerung, kein Feld
            self.ok(backlog.zurueckgeben(vorher, "Teilstand", ursache="bau"))
        self.assertEqual((self.felder(vorher), self.eintrag(vorher)["fence"] > 0), (("", "a1-autor-2"), True))
        self.k9_ein(backlog.BESETZEN_SCHALTER)  # nur in der Fixture: der Gründer im eigenen Terminal (S-459, Befund 3)
        with self.als("a1-autor-2"):
            self.assertEqual(self.nein(backlog.ziehen(vorher), "fachreviewer_zieht_nicht")["daten"]["fachreviewer"], "a1-autor-2")
        self.assertEqual((self.eintrag(vorher)["status"], self.felder(vorher)), ("zurueck", ("", "a1-autor-2")), "die Weigerung ändert nichts")
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(vorher))
            self.ok(backlog.zurueckgeben(vorher, "Teilstand", ursache="bau"))
        self.assertEqual(self.felder(vorher), ("a1-autor-1", "a1-autor-2"), "bauend nachgetragen beim ersten Ziehen mit Schalter")
        neu = self.story_bereit()
        with self.als("a1-po"):
            self.ok(backlog.story_besetzen(neu, fachreviewer="a1-autor-1"))
        gestartet = self.umsetzung(takt.einmal())
        self.assertNotIn(("a1-autor-1", neu), gestartet, "kein Umsetzungslauf des Fachreviewers")

    def test_s460_q_begriff_bauend(self):
        """k1 (3): Die Felder heißen in Code und Modell `bauend` und `fachreviewer`; FV-6 ist nur Klammer."""
        with kern.lesen() as db:
            spalten = {z["name"] for z in db.execute("PRAGMA table_info(eintraege)")}
        self.assertLessEqual({"bauend", "fachreviewer"}, spalten)
        self.assertEqual(set(backlog.story_besetzen.werkzeug["inputSchema"]["properties"]), {"eintrag_id", "bauend", "fachreviewer"})
        self.k9_ein(backlog.BESETZEN_SCHALTER)  # nur in der Fixture: der Gründer im eigenen Terminal (S-459, Befund 3)
        story = self.story_bereit()
        with self.als("a1-po"):
            self.assertEqual(set(self.ok(backlog.story_besetzen(story, fachreviewer="a1-autor-1"))), {"id", "bauend", "fachreviewer"})
        self.assertEqual(set(self.letzter("backlog.story_besetzen")["daten"]), {"id", "bauend", "fachreviewer"})
        with self.als("a1-autor-2"):
            self.ok(backlog.ziehen(story))
            gelesen = self.ok(backlog.lesen(story))
        self.assertEqual((gelesen["bauend"], gelesen["fachreviewer"]), ("a1-autor-2", "a1-autor-1"))
        self.assertEqual(set(self.letzter("backlog.ziehen")["daten"]), {"id", "fence", "ablauf", "bauend"})


class Tabellen(unittest.TestCase):
    """A5: Übergänge nach onhold aus den Zuständen, die Is-alive prüft; Register des Lints (S-650) mit der einen Schreibstelle."""

    def test_s460_uebergaenge_nach_onhold(self):
        zeilen = {z["von"] for z in uebergaenge.zeilen("story") if z["nach"] == "onhold" and z["ereignis"] == "staffel_onhold"}
        self.assertEqual(zeilen, set(ERWARTET))
        self.assertEqual(zeilen, set(is_alive.laden()["erwartet"]))
        self.assertEqual(eskalation.onhold_ausgaenge(), tuple(is_alive.laden()["erwartet"]))
        for von in ("entwurf", "blockiert", "abgenommen", "verworfen"):
            with self.subTest(von=von), self.assertRaises(kern.Verweigert):
                uebergaenge.pruefen("story", von, "onhold")
        konsequenz = [z for z in uebergaenge.zeilen("story") if z["ereignis"] == "konsequenz_onhold"]
        self.assertEqual([(z["von"], z["nach"]) for z in konsequenz], [("zurueck", "onhold")], "die Zeile von S-596 bleibt unverändert")

    def test_s460_onhold_schreibt_nur_das_ende_der_staffel(self):
        gefunden, _, _, _ = statuslint.stellen(statuslint.WURZEL, statuslint.laden())
        self.assertIn(("plattformen/eskalation.py", "staffel_ende", "update eintraege", "'onhold'"), gefunden)
        self.assertEqual(statuslint.statuswechsel(), [])
        for ausser in ({}, {"onhold": ["plattformen/backlog.py::bereit_setzen"]}):
            with self.subTest(ausser=ausser):
                register = copy.deepcopy(statuslint.laden())
                register["nie_geschrieben_ausser"] = ausser
                self.assertIn("nie_geschrieben_wird_geschrieben", {b["art"] for b in statuslint.statuswechsel(register=register)})


class Verwerfen(FirmaTest):
    """Statuslint (nie_geschrieben): Seit onhold geschrieben wird, verwirft niemand eine Story in onhold, und ein verworfenes Feature lässt sie stehen."""

    def test_s460_onhold_bleibt_beim_verwerfen(self):
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        andere = self.story_bereit(feature)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'onhold' WHERE id = ?", (story,))
        with self.als(None):
            self.assertEqual(self.nein(backlog.verwerfen_mensch("gruender", story, "Überholt"), "status_falsch")["daten"]["status"], "onhold")
            daten = self.ok(backlog.verwerfen_mensch("gruender", feature, "Überholt"))
        self.assertNotIn(story, daten["betroffen"])
        self.assertIn(story, daten["bleiben"])
        with kern.lesen() as db:
            stand = {z["id"]: z["status"] for z in db.execute("SELECT id, status FROM eintraege WHERE id IN (?, ?)", (story, andere))}
        self.assertEqual(stand, {story: "onhold", andere: "verworfen"})


if __name__ == "__main__":
    unittest.main()
