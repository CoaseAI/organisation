"""S-467 (Z-38 A-k13, Feature F-171; Träger SV-21, G-34, Z36-k13): Ein Hindernis einer Story wird als Daten erfasst.

Pflichttests: k13-nurinfra (`NurInfra`), k13-Hindernis (`Hindernis`), k13-entsperren (`Entsperren`), T-28 (`Hindernis.test_s467_t28_…`). Dazu je ein Negativtest:
infra ohne Hindernis, werkzeug-Schritt ohne Story-Bezug, permission_denials mit Ersatzweg (je infra_unbelegt); Entsperren durch den Bauenden; Entsperren ohne
abgeschlossenes Hindernis und ohne Grund; hindernis_entfallen ohne Beleg. Rechte-Teil (Entscheidung des Gründers 03.12.): Der Schalter des Verbs ist
ausgeliefert aus (`Schalter`), eingeschaltet wird nur in der Fixture über den Weg des Gründers. Läufe und Außenschritte sind Zeilen der Fixture, ausgeführt wird
nichts."""
import ast
import contextlib
import contextvars
import copy
import inspect
import io
import json
import os
import re
from datetime import timedelta
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER
from test_ausfuehrbarkeit import Basis

import aussen
import backlog
import cli
import dauerauftrag
import detail
import eskalation
import is_alive
import kern
import launcher
import takt

# S-468 (Z-38 A-k13 Ausgang, Feature F-171; Träger H-37, k13-*, Q-Begriff-Hindernis): die Reaktion der Plattform auf ein Hindernis. Pflichtknoten:
# `RueckgabeImWarten::test_t29_eigener_aussenschritt_rueckgabe_zaehlt` (T-29, Stub-Ebene M-15), `Ausgang::test_hindernis_abgeschlossen_bereit_und_weckruf`,
# `Eskalation::test_24h_blockiert_eskaliert_nach_staffel` (k13-24h), `Regression::test_s275_s369` (k13-Regression). Der Takt-Schritt läuft hier direkt
# (`takt._hindernisse_fuehren`, Uhr als Argument), ohne Lauf; dass `takt._einmal` ihn vor `faellige_arbeit` ruft, prüft ein statischer Test.

ARCHITEKT = "unternehmensarchitekt"
LAUF = "run-test"  # COASE_RUN der Fixture: der Lauf, aus dem der T-UT zurückgibt


def architekt_kontext(auftrag):
    """Der Kontext des Architekten auf seinem Weg (`dauerauftrag.als_architekt`), mit der Grundlage `auftrag`."""
    return {"agent": ARCHITEKT, "art_akteur": "agent", "fuer": "mensch:gruender", "herkunft": f"{auftrag.get('art')}:{auftrag.get('id', '')}",
            "beleg": "umgebung", "prozess": "cli", "lauf": "", "sitzung": "", "mensch": "", "auftrag": auftrag, "architekt_weg": backlog.ENTSPERREN_HANDLUNG}


class Gezogen(Basis):
    """Die Story der Fixture ist freigegeben und von a1-autor-1 gezogen, wie im Knoten `test_a04_infra_keine_rotation`."""

    def setUp(self):
        super().setUp()
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        self.story_gezogen("a1-autor-1", self.sid)

    def zurueck(self, art="infra", agent="a1-autor-1"):
        with self.als(agent):
            return backlog.zurueckgeben(self.sid, "Zugang fehlt", art=art, ursache="infrastruktur")

    def werkzeug_an_der_story(self):
        """Ein offener werkzeug-Schritt mit der Story als Bezug, angelegt über das echte Verb."""
        with self.als("a1-autor-1"):
            return self.ok(aussen.aussenschritt_anlegen("werkzeug", self.sid, "Zugang herstellen", "Zugang", wirkung="keine"))["id"]

    def schritt_zeile(self, bezug, status="anfrage", kennung="AS-901", art="werkzeug"):
        """Ein Außenschritt als Zeile der Fixture, an einem beliebigen Bezug."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt, wirkung) "
                       "VALUES (?, ?, ?, 'Zugang', 'Zugang', 'gruender', '', '[]', '', ?, 'stabs-agent', ?, 'keine')", (kennung, art, bezug, status, kern.jetzt_iso()))
        return kennung

    def lauf(self, verweigert, run=LAUF, start=None):
        """Ein gebuchter Lauf der Story mit den zugeordneten Fähigkeiten in `verweigerte_faehigkeiten` (wie nach `ausfuehrbarkeit.befund_melden`)."""
        zeit = start or kern.jetzt_iso()
        with kern.transaktion() as db:
            db.execute("INSERT OR REPLACE INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, "
                       "turns, kosten_usd, is_error, permission_denials, verweigerte_faehigkeiten) "
                       "VALUES (?, 'a1-autor-1', '1', 'claude-sonnet-5-6', '0.3.0', ?, '', '', 'betrieb', 'A', 'A1', ?, ?, 0, 0, 0, 0, '[]', ?)",
                       (run, self.sid, zeit, zeit, json.dumps(verweigert)))

    def hindernisse(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM hindernisse WHERE story = ? ORDER BY rowid", (self.sid,))]

    def aufruf(self, run, befehl, kennung, pre="erlaubt", post="beendet"):
        """Die Detailsätze eines Bash-Aufrufs im Lauf `run`, wie Guard (`pre`) und PostToolUse-Hook (`post`) sie schreiben. `post=None`: kein Satz danach."""
        kontext = {"agent": "a1-autor-1", "lauf": run, "sitzung": "", "teil": ""}
        detail.satz_schreiben("Bash", "pre", pre, eingabe={"command": befehl}, tool_use_id=kennung, kontext=kontext)
        if post is not None:
            detail.satz_schreiben("Bash", "post", post, tool_use_id=kennung, ausgabe="", kontext=kontext)

    def rueckgaben(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM rueckgaben WHERE eintrag = ?", (self.sid,)).fetchone()[0]

    def unbelegt(self):
        """Gibt mit Art infra zurück und prüft die gewöhnliche Rückgabe: zurueck, neue Runde, kein Hindernis; Antwort und Kette tragen infra_unbelegt."""
        runde = self.zeile()["runde"]
        daten = self.ok(self.zurueck())
        self.assertEqual((daten["status"], daten["runde"], daten["infra"]), ("zurueck", runde + 1, backlog.INFRA_UNBELEGT))
        self.assertEqual((self.zeile()["status"], self.zeile()["runde"]), ("zurueck", runde + 1))
        self.assertEqual(self.letzter("backlog.zurueckgeben")["daten"]["infra"], backlog.INFRA_UNBELEGT)
        self.assertEqual(self.hindernisse(), [])
        return daten


class NurInfra(Gezogen):
    """k13-nurinfra: Nur die Rückgabe-Art infra blockiert; dann keine Runde, keine Rotation, Status blockiert mit Pflichtfeld Hindernis."""

    def test_s467_k13_nurinfra_belegte_infra_blockiert_ohne_runde_und_rotation(self):
        schritt = self.werkzeug_an_der_story()
        runde, rueckgaben = self.zeile()["runde"], self.rueckgaben()
        daten = self.ok(self.zurueck())
        self.assertEqual((daten["status"], daten["runde"], daten["gezaehlt"]), ("blockiert", runde, False))
        self.assertEqual((daten["hindernis"]["art"], daten["hindernis"]["kennung"]), ("werkzeug", schritt))
        zeile = self.zeile()
        self.assertEqual((zeile["status"], zeile["runde"], zeile["claim_agent"]), ("blockiert", runde, None))
        self.assertEqual(self.rueckgaben(), rueckgaben, "rueckgabe_buchen bucht keine Runde")
        self.assertEqual([(h["art"], h["kennung"], h["von"], h["entsperrt"]) for h in self.hindernisse()], [("werkzeug", schritt, "a1-autor-1", "")])
        eintrag = self.letzter("backlog.zurueckgeben")
        self.assertEqual((eintrag["daten"]["status"], eintrag["daten"]["hindernis"]), ("blockiert", {"art": "werkzeug", "kennung": schritt}))
        with kern.lesen() as db:
            self.assertEqual(backlog.gaben_zurueck(db, self.sid), set(), "keine Marke der Rotation")
        for agent in ("a1-autor-2", "a1-autor-1"):  # keine Weitergabe an einen anderen T-UT, und auch nicht zurück an den Bauenden
            with self.subTest(agent=agent), self.als(agent):
                self.nein(backlog.ziehen(self.sid))
        self.assertEqual(self.zeile()["status"], "blockiert")

    def test_s467_k13_nurinfra_andere_art_blockiert_nicht(self):
        self.werkzeug_an_der_story()
        runde = self.zeile()["runde"]
        daten = self.ok(self.zurueck(art="sonstiges"))
        self.assertEqual((daten["status"], daten["runde"]), ("zurueck", runde + 1))
        self.assertNotIn("infra", daten)
        self.assertEqual(self.zeile()["status"], "zurueck")
        self.assertEqual(self.hindernisse(), [])


class Hindernis(Gezogen):
    """k13-Hindernis: die abschließende Liste. T-28: infra ohne Beleg zählt als gewöhnliche Runde."""

    def test_s467_k13_hindernis_werkzeug_in_voraussetzungen(self):
        feature = self.zeile()["parent"]
        schritt = self.schritt_zeile(feature, status="in_arbeit")
        self.felder(voraussetzungen=f"konfiguration:probe, {schritt}")
        runde = self.zeile()["runde"]
        self.assertEqual(self.ok(self.zurueck())["status"], "blockiert")
        self.assertEqual((self.zeile()["status"], self.zeile()["runde"]), ("blockiert", runde))
        self.assertEqual([(h["art"], h["kennung"]) for h in self.hindernisse()], [("werkzeug", schritt)])

    def test_s467_k13_hindernis_permission_denials_ohne_ersatzweg(self):
        self.felder(faehigkeiten="datei_kopieren")
        self.lauf(["datei_kopieren"])
        runde = self.zeile()["runde"]
        daten = self.ok(self.zurueck())
        self.assertEqual((daten["status"], daten["runde"]), ("blockiert", runde))
        self.assertEqual([(h["art"], h["kennung"], h["lauf"], h["faehigkeit"]) for h in self.hindernisse()],
                         [("permission_denials", f"{LAUF}:datei_kopieren", LAUF, "datei_kopieren")])

    def test_s467_k13_hindernis_abschliessend_belegt_nur_die_plattform(self):
        """Ein Text im Grund und ein abgeschlossener Schritt sind kein Hindernis; ein offener Schritt der Art probe auch nicht."""
        self.schritt_zeile(self.sid, status="abgeschlossen", kennung="AS-902")
        self.schritt_zeile(self.sid, status="anfrage", kennung="AS-903", art="probe")
        with kern.lesen() as db:
            self.assertIsNone(backlog.hindernis_belegt(db, self.zeile(), LAUF))
        self.unbelegt()

    def test_s467_negativ_infra_ohne_hindernis(self):
        self.unbelegt()

    def test_s467_negativ_werkzeug_schritt_ohne_story_bezug(self):
        self.schritt_zeile(self.zeile()["parent"])  # am Feature, nicht in voraussetzungen
        self.schritt_zeile("S-999", kennung="AS-904")
        self.unbelegt()

    def test_s467_negativ_permission_denials_mit_ersatzweg(self):
        self.felder(faehigkeiten="datei_loeschen")
        self.lauf(["datei_loeschen"])
        self.unbelegt()

    def test_s467_negativ_permission_denials_nicht_genannt_oder_anderer_lauf(self):
        self.lauf(["datei_kopieren"])  # die Story nennt die Fähigkeit nicht
        with kern.lesen() as db:
            self.assertIsNone(backlog.hindernis_belegt(db, self.zeile(), LAUF))
        self.felder(faehigkeiten="datei_kopieren")
        self.lauf([], run=LAUF)
        self.lauf(["datei_kopieren"], run="L-anders")  # ein anderer Lauf ist nicht der zurückgebende
        self.unbelegt()

    def test_s467_t28_infra_ohne_beleg_zaehlt_als_runde(self):
        """T-28 (Stub-Ebene: die Rückgabe des T-UT ist ein direkter Aufruf ohne Modell)."""
        daten = self.unbelegt()
        self.assertIs(daten["gezaehlt"], True)
        with kern.lesen() as db:
            self.assertEqual(backlog.gaben_zurueck(db, self.sid), {"a1-autor-1"}, "gewöhnliche Rotation: Der Takt gibt sie ihm nicht noch einmal")

    def test_s467_pflichtfeld_hindernis(self):
        for hindernis in ({}, None, {"art": "werkzeug", "kennung": "  "}, {"art": "ticket", "kennung": "TK-1"}, {"kennung": "AS-1"}):
            with self.subTest(hindernis=hindernis), kern.transaktion() as db:
                with self.assertRaises(kern.Verweigert) as weigerung:
                    backlog.blockieren(db, self.zeile(), hindernis, "a1-autor-1")
                self.assertEqual(weigerung.exception.grund, "pflichtfeld_leer:hindernis")
        self.assertEqual((self.zeile()["status"], self.hindernisse()), ("gezogen", []))
        with self.assertRaises(Exception), kern.transaktion() as db:  # auch die Tabelle nimmt keine leere Kennung
            db.execute("INSERT INTO hindernisse (id, story, art, kennung, von, ts) VALUES ('HN-900', ?, 'werkzeug', ' ', 'x', 'y')", (self.sid,))


class Blockiert(Gezogen):
    """Eine blockierte Story mit offenem werkzeug-Schritt `self.schritt_id`."""

    def setUp(self):
        super().setUp()
        self.schritt_id = self.werkzeug_an_der_story()
        self.assertEqual(self.ok(self.zurueck())["status"], "blockiert")

    def einschalten(self):
        """Nur in der Fixture: der Gründer im eigenen Terminal."""
        with self.als(None):
            return self.ok(backlog.entsperren_einschalten_mensch("gruender", "Probe in der Fixture"))

    def ausschalten(self):
        with self.als(None):
            return self.ok(backlog.entsperren_ausschalten_mensch("gruender", "zurück"))

    def erteilen(self, umfang=("story.entsperren",)):
        with self.als(None):
            return self.ok(dauerauftrag.erteilen_mensch("gruender", list(umfang)))["id"]

    def entsperren(self, grund="Zugang steht", beleg="", agent=ARCHITEKT):
        with self.als(agent):
            return backlog.story_entsperren(self.sid, grund, beleg)

    def an(self):
        with kern.lesen() as db:
            return backlog.entsperren_an(db)

    def bleibt_blockiert(self):
        self.assertEqual(self.zeile()["status"], "blockiert")
        self.assertEqual([h["entsperrt"] for h in self.hindernisse()], [""])


class Entsperren(Blockiert):
    """k13-entsperren (G-34, E1 des Gründers): nur der Architekt mit Dauerauftrag, nur bei abgeschlossenem Hindernis oder mit hindernis_entfallen und Beleg."""

    def setUp(self):
        """S-844: Die Uhr steht für die Dauer des Tests still (am Ende des Tests zurück). Der Dauerauftrag beginnt mit `kern.jetzt_iso()` auf die Sekunde
        gekürzt und gilt, wenn `beginn <= kern.jetzt()`; an einer Sekundengrenze oder bei einer Uhr, die ein anderer Test der Vollsuite verschoben hat, wurde aus
        `hindernis_nicht_abgeschlossen` ein `dauerauftrag_fehlt`. Mit fester Uhr hängt das Ergebnis nicht mehr von der Reihenfolge und der Last ab."""
        super().setUp()
        feste_zeit = kern.jetzt()
        uhr = mock.patch.object(kern, "jetzt", lambda: feste_zeit)
        uhr.start()
        self.addCleanup(uhr.stop)

    def test_s467_k13_entsperren_nach_abgeschlossenem_hindernis(self):
        self.einschalten()
        kennung = self.erteilen()
        self.abschliessen(self.schritt_id)
        daten = self.ok(self.entsperren())
        self.assertEqual((daten["status"], daten["ausgang"], daten["grundlage"], daten["hindernis"]),
                         ("bereit", "abgeschlossen", f"dauerauftrag:{kennung}", self.schritt_id))
        self.assertEqual(self.zeile()["status"], "bereit")
        (hindernis,) = self.hindernisse()
        self.assertEqual((hindernis["entsperrt_von"], hindernis["grundlage"], hindernis["grund"]), (ARCHITEKT, f"dauerauftrag:{kennung}", "Zugang steht"))
        self.assertTrue(hindernis["entsperrt"])
        eintrag = self.letzter("backlog.story_entsperren")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["daten"]["ausgang"], eintrag["daten"]["grundlage"]),
                         ("DECIDED", ARCHITEKT, "abgeschlossen", f"dauerauftrag:{kennung}"))
        self.assertNotIn("Zugang steht", str(eintrag), "der Grund steht nur in der Tabelle")
        self.nein(self.entsperren(), "status_falsch")

    def test_s467_k13_entsperren_mit_hindernis_entfallen_und_beleg(self):
        self.einschalten()
        self.erteilen()
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET status = 'abgelehnt' WHERE id = ?", (self.schritt_id,))
        daten = self.ok(self.entsperren(grund=backlog.HINDERNIS_ENTFALLEN, beleg=self.schritt_id))
        self.assertEqual((daten["status"], daten["ausgang"]), ("bereit", backlog.HINDERNIS_ENTFALLEN))
        self.assertEqual(self.hindernisse()[0]["beleg"], self.schritt_id)
        self.assertEqual(self.letzter("backlog.story_entsperren")["daten"]["beleg"], self.schritt_id)

    def test_s467_k13_entsperren_permission_denials_nach_spaeterem_lauf(self):
        """(b) ist abgeschlossen, wenn ein späterer Lauf der Story die Fähigkeit versucht und gewährt bekam (Auslegung aus k13 und k10). Nachbesserung
        (Befund 2): Ein späterer Lauf ohne Verweigerung, der die Fähigkeit nie versucht hat, genügt nicht."""
        self.einschalten()
        self.erteilen()
        with kern.transaktion() as db:
            db.execute("UPDATE hindernisse SET art = 'permission_denials', kennung = ?, lauf = ?, faehigkeit = 'datei_kopieren'", (f"{LAUF}:datei_kopieren", LAUF))
        self.nein(self.entsperren(), "hindernis_nicht_abgeschlossen")
        self.lauf(["datei_kopieren"], run="L-2", start="2099-01-01T00:00:00+00:00")
        self.nein(self.entsperren(), "hindernis_nicht_abgeschlossen")
        self.lauf([], run="L-3", start="2099-01-02T00:00:00+00:00")
        self.nein(self.entsperren(), "hindernis_nicht_abgeschlossen")
        self.aufruf("L-3", "cp a b", "toolu_L3_cp")
        self.assertEqual(self.ok(self.entsperren())["ausgang"], "abgeschlossen")

    def test_s467_k13_entsperren_auf_dem_weg_des_architekten_mit_dauerauftrag(self):
        self.einschalten()
        ohne = self.erteilen(("verwerfen",))
        mit = self.erteilen()
        self.abschliessen(self.schritt_id)
        with kern.im_kontext(architekt_kontext({"art": "dauerauftrag", "id": ohne})):
            self.nein(backlog.story_entsperren(self.sid, "Zugang steht"), "dauerauftrag_fehlt")
        self.bleibt_blockiert()
        with kern.im_kontext(architekt_kontext({"art": "dauerauftrag", "id": mit})):
            self.assertEqual(self.ok(backlog.story_entsperren(self.sid, "Zugang steht"))["grundlage"], f"dauerauftrag:{mit}")

    def test_s467_widerruf_des_dauerauftrags_verweigert_entsperren(self):
        self.einschalten()
        self.abschliessen(self.schritt_id)
        self.nein(self.entsperren(), "dauerauftrag_fehlt")
        kennung = self.erteilen()
        with self.als(None):
            self.ok(dauerauftrag.widerrufen_mensch("gruender", kennung, "zurück"))
        self.nein(self.entsperren(), "dauerauftrag_fehlt")
        self.bleibt_blockiert()

    def test_s467_negativ_entsperren_durch_den_bauenden(self):
        self.einschalten()
        self.erteilen()
        self.abschliessen(self.schritt_id)
        for agent in ("a1-autor-1", "a1-po", "stabs-agent"):
            with self.subTest(agent=agent):
                self.nein(self.entsperren(agent=agent), "nur_architekt")
        self.bleibt_blockiert()

    def test_s467_negativ_entsperren_ohne_abgeschlossenes_hindernis_und_ohne_grund(self):
        self.einschalten()
        self.erteilen()
        for grund in ("", "   "):
            with self.subTest(grund=grund):
                self.nein(self.entsperren(grund=grund), "pflichtfeld_leer:grund")
        self.nein(self.entsperren(grund="Zugang steht wohl"), "hindernis_nicht_abgeschlossen")
        self.bleibt_blockiert()

    def test_s467_negativ_hindernis_entfallen_ohne_beleg(self):
        self.einschalten()
        self.erteilen()
        for beleg in ("", self.schritt_id, "AS-999", "frei erfunden"):  # der Schritt ist noch offen, nicht abgelehnt
            with self.subTest(beleg=beleg):
                self.nein(self.entsperren(grund=backlog.HINDERNIS_ENTFALLEN, beleg=beleg), "beleg_fehlt")
        self.bleibt_blockiert()

    def test_s467_befund_2_lauf_ohne_bezug_zum_hindernis_schliesst_es_nicht_ab(self):
        """Szenario des Befunds: Hindernis permission_denials an datei_kopieren; danach buchen spätere Läufe an derselben Story ohne diese Verweigerung,
        ohne die Fähigkeit gewährt bekommen zu haben. Keiner schließt das Hindernis ab. Erst ein gewährter und gelaufener `cp` tut es."""
        self.einschalten()
        self.erteilen()
        with kern.transaktion() as db:
            db.execute("UPDATE hindernisse SET art = 'permission_denials', kennung = ?, lauf = ?, faehigkeit = 'datei_kopieren'", (f"{LAUF}:datei_kopieren", LAUF))
        faelle = (
            ("L-2", None),                                         # AM-/Review-Lauf ohne jeden Aufruf
            ("L-3", ("rm a", "toolu_L3_rm", "erlaubt", "beendet")),  # eine andere Fähigkeit gewährt
            ("L-4", ("cp a b", "toolu_L4_cp", "erlaubt", None)),     # versucht, aber nie gelaufen (keine PostToolUse-Zeile)
            ("L-5", ("cp a b", "toolu_L5_cp", "gesperrt:x", "beendet")),  # vom Guard gesperrt
        )
        for nr, (run, aufruf) in enumerate(faelle, start=1):
            with self.subTest(run=run):
                self.lauf([], run=run, start=f"2099-01-0{nr}T00:00:00+00:00")
                if aufruf:
                    befehl, kennung, pre, post = aufruf
                    self.aufruf(run, befehl, kennung, pre=pre, post=post)
                self.nein(self.entsperren(), "hindernis_nicht_abgeschlossen")
        self.aufruf("L-fremd", "cp a b", "toolu_fremd_cp")  # gewährt, aber in einem Lauf, der nicht zur Story gebucht ist
        self.aufruf(LAUF, "cp a b", "toolu_selbst_cp")  # und nicht im Lauf des Hindernisses selbst
        self.nein(self.entsperren(), "hindernis_nicht_abgeschlossen")
        self.bleibt_blockiert()
        self.aufruf("L-4", "cp c d", "toolu_L4_cp2")
        self.assertEqual(self.ok(self.entsperren())["ausgang"], "abgeschlossen")


class Schalter(Blockiert):
    """Rechte-Teil: aus bleibt aus, und kein Agentenweg setzt den Schalter."""

    def test_s467_schalter_aus_bleibt_aus(self):
        self.assertFalse(self.an())
        kennung = self.erteilen()
        self.abschliessen(self.schritt_id)
        kern.konfiguration_setzen(story_entsperren=True, entsperren_schalter="an")  # kein Weg über die Konfiguration
        self.nein(self.entsperren(), "schalter_aus")
        for auftrag in ({"art": "dauerauftrag", "id": kennung}, {"art": "chat"}):
            with self.subTest(auftrag=auftrag), kern.im_kontext(architekt_kontext(auftrag)):
                self.nein(backlog.story_entsperren(self.sid, backlog.HINDERNIS_ENTFALLEN, self.schritt_id), "schalter_aus")
        with kern.im_kontext(architekt_kontext({"art": "vollmacht"})), self.assertRaises(kern.Verweigert) as weigerung:
            backlog.story_entsperren.__wrapped__(self.sid, "Zugang steht")  # ohne die Hülle: keine Kettenzeile unter der Vollmacht
        self.assertEqual(weigerung.exception.grund, "schalter_aus")
        self.assertFalse(self.an())
        self.bleibt_blockiert()

    def test_s467_kein_agentenweg_setzt_den_schalter(self):
        for agent in (ARCHITEKT, "stabs-agent", "a1-po", "a1-autor-1"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(backlog.entsperren_einschalten_mensch("gruender", "x"), "nur_gruender_terminal")
        for auftrag in ({"art": "dauerauftrag", "id": "DA-1"}, {"art": "chat"}):
            with self.subTest(auftrag=auftrag), kern.im_kontext(architekt_kontext(auftrag)):
                self.nein(backlog.entsperren_einschalten_mensch("gruender", "x"), "nur_gruender_terminal")
        with kern.im_kontext(architekt_kontext({"art": "vollmacht"})), self.assertRaises(kern.Verweigert) as weigerung:
            backlog.entsperren_einschalten_mensch.__wrapped__("gruender", "x")
        self.assertEqual(weigerung.exception.grund, "nur_gruender_terminal")
        with self.als(None):
            self.nein(backlog.entsperren_einschalten_mensch("sparring", "x"), "nur_gruender_terminal")
        self.assertFalse(self.an())
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entsperren_schalter").fetchone()[0], 0)

    def test_s467_den_schalter_schreibt_nur_der_weg_des_gruenders(self):
        """Statisch: Im Code der Plattform schreibt genau eine Stelle in `entsperren_schalter`, und die ruft `handlung_weg.nur_gruender_terminal`."""
        stellen = []
        schreibt = re.compile(r"\b(?:INTO|UPDATE|DELETE\s+FROM)\s+entsperren_schalter\b", re.IGNORECASE)
        for pfad in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            baum = ast.parse(pfad.read_text(encoding="utf-8"))
            for knoten in baum.body:
                name = knoten.name if isinstance(knoten, (ast.FunctionDef, ast.AsyncFunctionDef)) else "<modul>"
                for k in ast.walk(knoten):
                    if isinstance(k, ast.Constant) and isinstance(k.value, str) and schreibt.search(k.value):
                        stellen.append((pfad.name, name))
        self.assertEqual(stellen, [("backlog.py", "_entsperren_schalten")])
        quelle = ast.unparse(next(k for k in ast.parse((PLATTFORMEN_ORDNER / "backlog.py").read_text(encoding="utf-8")).body
                                  if isinstance(k, ast.FunctionDef) and k.name == "_entsperren_schalten"))
        self.assertIn("handlung_weg.nur_gruender_terminal(mensch, art)", quelle)

    def test_s467_einschalten_nur_der_gruender_im_terminal(self):
        self.assertEqual(self.einschalten()["stand"], backlog.ENTSPERREN_AN)
        self.assertTrue(self.an())
        eintrag = self.letzter("story_entsperren.einschalten")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"]), ("DECIDED", "mensch:gruender"))
        self.assertNotIn("Probe in der Fixture", str(eintrag))

    def test_s467_ausschalten_nimmt_das_entsperren_zurueck(self):
        self.einschalten()
        self.erteilen()
        self.abschliessen(self.schritt_id)
        self.ausschalten()
        self.assertFalse(self.an())
        self.nein(self.entsperren(), "schalter_aus")
        self.bleibt_blockiert()

    def test_s467_unlesbarer_stand_ist_aus(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO entsperren_schalter (id, stand, grund, mensch, ts) VALUES ('SEN-900', 'AN', 'g', 'gruender', 'x')")
        self.assertFalse(self.an())
        with kern.transaktion() as db:
            db.execute("DROP TABLE entsperren_schalter")
            self.assertFalse(backlog.entsperren_an(db))


# --- S-467, Nachbesserung: Befunde der unabhängigen Prüfung -------------------------------------------------------------------------------------------

LAUFEND = "L-42"  # ein Lauf der Firma, den der Launcher noch nicht gebucht hat
CP = [{"tool_name": "Bash", "tool_input": {"command": "cp a b"}}]  # permission_denials, die die k10-Tabelle datei_kopieren zuordnet


class LaufendeRueckgabe(Gezogen):
    """Befund 1: (b) im echten Lauf. Die Zeile in `laeufe` und `verweigerte_faehigkeiten` entstehen erst nach dem Lauf (Launcher: Buchung, dann
    `_k10_befund`). Die Fixture legt deshalb keine Zeile vorab an, sondern nur die Marke des laufenden Laufs (`prozess.json`), wie der Launcher vor dem Start."""

    def setUp(self):
        super().setUp()
        self.felder(faehigkeiten="datei_kopieren")
        ordner = kern.laufzeit() / "laeufe" / LAUFEND
        ordner.mkdir(parents=True)
        kern.json_schreiben(ordner / "prozess.json", {"run": LAUFEND, "agent": "a1-autor-1", "story": self.sid})

    def im_lauf(self, art="infra", agent="a1-autor-1"):
        with mock.patch.dict(os.environ, {"COASE_RUN": LAUFEND}), self.als(agent):
            return backlog.zurueckgeben(self.sid, "Write in die Ablage verweigert", art=art, ursache="infrastruktur")

    def nach_dem_lauf(self, denials):
        """Was der Launcher nach dem Lauf tut, in seiner Reihenfolge: buchen, die Verweigerungen der rohen Ausgabe zuordnen, die Vormerkungen entscheiden."""
        self.lauf_buchen(LAUFEND, story=self.sid)
        with kern.im_kontext(kern.plattform_kontext("launcher")):
            launcher._k10_befund(LAUFEND, self.sid, json.dumps({"permission_denials": denials}))
            launcher._infra_nachtrag(LAUFEND)

    def vorgemerkt(self):
        runde = self.zeile()["runde"]
        daten = self.ok(self.im_lauf())
        self.assertEqual((daten["status"], daten["runde"], daten["gezaehlt"], daten["infra"]), ("gezogen", runde, False, backlog.INFRA_VORGEMERKT))
        zeile = self.zeile()
        self.assertEqual((zeile["status"], zeile["runde"], zeile["claim_agent"]), ("gezogen", runde, "a1-autor-1"), "bis zur Buchung bleibt alles")
        self.assertEqual((self.rueckgaben(), self.hindernisse()), (0, []))
        self.assertEqual(self.letzter("backlog.zurueckgeben")["daten"]["status"], backlog.INFRA_VORGEMERKT)
        return runde

    def test_s467_befund_1_permission_denials_des_laufenden_laufs_blockieren_nach_der_buchung(self):
        """Szenario des Befunds: Der Lauf bekommt eine Fähigkeit ohne Ersatzweg verweigert, die die Story nennt, und gibt im selben Lauf infra zurück. Vorher:
        keine Zeile des Laufs, also infra_unbelegt mit Runde und Rotation. Jetzt: vorgemerkt, nach der Buchung blockiert ohne Runde."""
        runde = self.vorgemerkt()
        with kern.lesen() as db:
            self.assertIsNone(backlog.hindernis_belegt(db, self.zeile(), LAUFEND), "im laufenden Lauf belegt (b) nichts")
        self.nach_dem_lauf(CP)
        zeile = self.zeile()
        self.assertEqual((zeile["status"], zeile["runde"], zeile["claim_agent"]), ("blockiert", runde, None))
        self.assertEqual([(h["art"], h["kennung"], h["lauf"], h["faehigkeit"], h["von"]) for h in self.hindernisse()],
                         [("permission_denials", f"{LAUFEND}:datei_kopieren", LAUFEND, "datei_kopieren", "a1-autor-1")])
        self.assertEqual(self.rueckgaben(), 0, "keine Runde")
        with kern.lesen() as db:
            self.assertEqual(backlog.gaben_zurueck(db, self.sid), set(), "keine Rotation")
        eintrag = self.letzter("backlog.infra_nachtrag")
        self.assertEqual((eintrag["daten"]["ausgang"], eintrag["daten"]["lauf"], eintrag["daten"]["hindernis"]["kennung"]),
                         ("blockiert", LAUFEND, f"{LAUFEND}:datei_kopieren"))
        with self.als("a1-autor-2"):
            self.nein(backlog.ziehen(self.sid))

    def test_s467_befund_1_ohne_verweigerung_gewoehnliche_rueckgabe_nach_dem_lauf(self):
        runde = self.vorgemerkt()
        self.nach_dem_lauf([])
        self.assertEqual((self.zeile()["status"], self.zeile()["runde"], self.hindernisse()), ("zurueck", runde + 1, []))
        self.assertEqual(self.rueckgaben(), 1)
        with kern.lesen() as db:
            self.assertEqual(backlog.gaben_zurueck(db, self.sid), {"a1-autor-1"}, "gewöhnliche Rotation")
        self.assertEqual((self.letzter("backlog.infra_nachtrag")["daten"]["ausgang"], self.letzter("backlog.infra_nachtrag")["daten"]["infra"]),
                         (backlog.INFRA_UNBELEGT, backlog.INFRA_UNBELEGT))

    def test_s467_befund_1_vormerkung_verfaellt_wenn_sich_die_story_aendert(self):
        runde = self.vorgemerkt()
        with self.als("a1-po"):
            self.ok(backlog.zurueckgeben(self.sid, "anders entschieden", art="sonstiges", ursache="umfang"))
        self.nach_dem_lauf(CP)
        self.assertEqual((self.zeile()["status"], self.zeile()["runde"], self.hindernisse()), ("zurueck", runde + 1, []), "nur die Rückgabe des T-PO zählt")
        self.assertEqual(self.letzter("backlog.infra_nachtrag")["daten"]["ausgang"], backlog.VORMERKUNG_VERFALLEN)

    def test_s467_befund_1_negativ_ohne_buchung_kein_nachtrag_und_keine_zweite_vormerkung(self):
        self.vorgemerkt()
        self.nein(self.im_lauf(), "rueckgabe_vorgemerkt")
        with kern.im_kontext(kern.plattform_kontext("launcher")):
            self.assertEqual(self.ok(backlog.infra_nachtragen(LAUFEND))["nachtraege"], [], "ohne gebuchten Lauf entscheidet nichts")
        self.assertEqual((self.zeile()["status"], self.hindernisse()), ("gezogen", []))

    def test_s467_befund_1_negativ_ohne_faehigkeit_ohne_ersatzweg_sofort_infra_unbelegt(self):
        """Kann (b) nie belegen (die Story nennt nur Fähigkeiten mit Ersatzweg), wird nichts vorgemerkt: gewöhnliche Rückgabe wie bisher."""
        self.felder(faehigkeiten="datei_loeschen")
        runde = self.zeile()["runde"]
        daten = self.ok(self.im_lauf())
        self.assertEqual((daten["status"], daten["runde"], daten["infra"]), ("zurueck", runde + 1, backlog.INFRA_UNBELEGT))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM infra_vormerkungen").fetchone()[0], 0)

    def test_s467_befund_1_fehler_im_nachtrag_steht_als_weigerung_und_aendert_nichts(self):
        """Ein Fehler in `backlog.infra_nachtragen` ändert weder Buchung noch Story; der Launcher hält ihn als Weigerung `launcher.infra_nachtrag` fest, nur mit
        dem Typ des Fehlers (keine Meldung, die Pfade oder Befehle tragen könnte)."""
        runde = self.vorgemerkt()
        self.lauf_buchen(LAUFEND, story=self.sid)
        with mock.patch.object(backlog, "infra_nachtragen", side_effect=RuntimeError("/geheimer/pfad cp a b")), \
                kern.im_kontext(kern.plattform_kontext("launcher")):
            self.assertIsNone(launcher._infra_nachtrag(LAUFEND))
        eintrag = self.letzter("launcher.infra_nachtrag")
        self.assertEqual((eintrag["ergebnis"], eintrag["daten"]["run"], eintrag["daten"]["grund"]), ("REFUSED", LAUFEND, "interner_fehler:RuntimeError"))
        self.assertNotIn("geheimer", str(eintrag))
        zeile = self.zeile()
        self.assertEqual((zeile["status"], zeile["runde"], zeile["claim_agent"]), ("gezogen", runde, "a1-autor-1"), "der Fehler entscheidet nichts")
        self.assertEqual((self.rueckgaben(), self.hindernisse()), (0, []))

    def test_s467_befund_1_der_launcher_traegt_nach_buchung_und_k10_befund_nach(self):
        """Statisch: `launcher.lauf` ruft den Nachtrag nach `_k10_befund`, `aufraeumen` nach der Buchung eines verwaisten Laufs."""
        quelle = inspect.getsource(launcher.lauf)
        self.assertLess(quelle.index("_k10_befund(run, story, stdout)"), quelle.index("_infra_nachtrag(run)"))
        aufraeumen = inspect.getsource(launcher.aufraeumen)
        self.assertLess(aufraeumen.index("buchung.lauf_buchen("), aufraeumen.index('_infra_nachtrag(lauf["run"])'))


class EntfallenBeleg(Blockiert):
    """Befund 2 (G-34): Der Beleg für hindernis_entfallen gehört zu genau diesem Hindernis, ein anderer abgelehnter Schritt an der Story genügt nicht."""

    def setUp(self):
        super().setUp()
        self.einschalten()
        self.erteilen()

    def schritt(self, kennung, art, erwartet, entschieden="2099-01-01T00:00:00+00:00", status="abgelehnt"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt, wirkung, "
                       "entschieden) VALUES (?, ?, ?, 'Zugang', ?, 'gruender', '', '[]', '', ?, 'stabs-agent', ?, 'keine', ?)",
                       (kennung, art, self.sid, erwartet, status, kern.jetzt_iso(), entschieden))
        return kennung

    def test_s467_befund_2_fremder_abgelehnter_schritt_an_der_story_ist_kein_beleg(self):
        """Szenario des Befunds: blockiert durch den offenen werkzeug-Schritt, früher wurde an der Story ein review-Schritt abgelehnt."""
        for kennung, art in (("AS-903", "review"), ("AS-904", "werkzeug")):
            with self.subTest(art=art):
                self.schritt(kennung, art, "Urteil")
                self.nein(self.entsperren(grund=backlog.HINDERNIS_ENTFALLEN, beleg=kennung), "beleg_fehlt")
                self.bleibt_blockiert()
        with kern.lesen() as db:
            self.assertIn(db.execute("SELECT status FROM aussenschritte WHERE id = ?", (self.schritt_id,)).fetchone()["status"], aussen.OFFEN,
                          "das Hindernis selbst ist weiter offen")

    def test_s467_befund_2_permission_denials_nur_der_passende_vorbereitungsschritt(self):
        with kern.transaktion() as db:
            db.execute("UPDATE hindernisse SET art = 'permission_denials', kennung = ?, lauf = ?, faehigkeit = 'datei_kopieren'", (f"{LAUF}:datei_kopieren", LAUF))
        falsch = (("AS-905", "review", f"{self.sid}:datei_kopieren Zugang", "2099-01-01T00:00:00+00:00"),  # Art
                  ("AS-906", "werkzeug", f"{self.sid}:pruefsumme Zugang", "2099-01-01T00:00:00+00:00"),  # andere Fähigkeit
                  ("AS-907", "werkzeug", f"{self.sid}:datei_kopieren_x", "2099-01-01T00:00:00+00:00"),  # nur der Anfang passt
                  ("AS-908", "werkzeug", "Zugang datei_kopieren", "2099-01-01T00:00:00+00:00"),  # Freitext
                  ("AS-909", "werkzeug", f"{self.sid}:datei_kopieren Zugang", "2000-01-01T00:00:00+00:00"),  # vor dem Hindernis abgelehnt
                  ("AS-910", "werkzeug", f"{self.sid}:datei_kopieren Zugang", ""))  # ohne Zeitpunkt
        for kennung, art, erwartet, entschieden in falsch:
            with self.subTest(beleg=kennung):
                self.schritt(kennung, art, erwartet, entschieden)
                self.nein(self.entsperren(grund=backlog.HINDERNIS_ENTFALLEN, beleg=kennung), "beleg_fehlt")
                self.bleibt_blockiert()
        self.schritt("AS-911", "probe", f"{self.sid}:datei_kopieren", status="abgeschlossen")
        self.nein(self.entsperren(grund=backlog.HINDERNIS_ENTFALLEN, beleg="AS-911"), "beleg_fehlt")
        self.schritt("AS-912", "werkzeug", f"{self.sid}:datei_kopieren Zugang zur Kopie")
        daten = self.ok(self.entsperren(grund=backlog.HINDERNIS_ENTFALLEN, beleg="AS-912"))
        self.assertEqual((daten["status"], daten["ausgang"]), ("bereit", backlog.HINDERNIS_ENTFALLEN))


class Befehle(Blockiert):
    """Befund 3: `./firma story-entsperren einschalten|ausschalten --grund … --mensch gruender` (nur der Gründer im eigenen Terminal) und
    `./firma story entsperren <story> --grund …` (nur der Architekt mit `--als architekt` und Dauerauftrag)."""

    def firma(self, *argumente):
        """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts. Liefert (Exit, Ausgabe)."""
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    @contextlib.contextmanager
    def architekt_sitzung(self):
        """Die Session des Architekten außerhalb der Firma: keine Variable der Firma, aber CLAUDECODE; kein Terminal."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def gruender(self, aktion, grund="Probe im Terminal"):
        with self.als(None):
            return self.firma("story-entsperren", aktion, "--grund", grund, "--mensch", "gruender")

    def ergebnis(self, antwort, erwartet):
        code, text = antwort
        self.assertEqual(code, 0 if erwartet == "DECIDED" else 1, text)
        self.assertTrue(text.startswith(erwartet), text)

    def test_s467_befund_3_schalter_und_verb_ueber_die_cli(self):
        self.assertIn("story-entsperren.einschalten", backlog.handlung_weg.CLI_NUR_GRUENDER)
        self.ergebnis(self.gruender("einschalten"), "DECIDED")
        self.assertTrue(self.an())
        self.assertEqual(self.letzter("story_entsperren.einschalten")["agent"], "mensch:gruender")
        kennung = self.erteilen()
        self.abschliessen(self.schritt_id)
        with self.architekt_sitzung():
            self.ergebnis(self.firma("story", "entsperren", self.sid, "--grund", "Zugang steht", "--als", "architekt", "--dauerauftrag", kennung), "DECIDED")
        self.assertEqual(self.zeile()["status"], "bereit")
        eintrag = self.letzter("backlog.story_entsperren")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["grundlage"], eintrag["herkunft"]), (ARCHITEKT, f"dauerauftrag:{kennung}", f"dauerauftrag:{kennung}"))
        self.ergebnis(self.gruender("ausschalten"), "DECIDED")
        self.assertFalse(self.an())

    def test_s467_befund_3_negativ_aus_bleibt_aus_und_kein_agentenweg_ueber_die_cli(self):
        kennung = self.erteilen()
        self.abschliessen(self.schritt_id)
        with self.architekt_sitzung():
            self.ergebnis(self.firma("story", "entsperren", self.sid, "--grund", "Zugang steht", "--als", "architekt", "--dauerauftrag", kennung),
                          "REFUSED schalter_aus")
            self.ergebnis(self.firma("story", "entsperren", self.sid, "--grund", "Zugang steht"), "REFUSED als_architekt_noetig")
            self.ergebnis(self.firma("story-entsperren", "einschalten", "--grund", "x", "--als", "architekt", "--dauerauftrag", kennung),
                          "REFUSED ausserhalb_dauerauftrag")
            self.ergebnis(self.firma("story-entsperren", "einschalten", "--grund", "x", "--als", "architekt", "--chat-klausel", "Schalt das Entsperren ein.",
                                     "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "session_01AbcDEF"), "REFUSED nur_gruender_terminal")
            self.ergebnis(self.firma("story-entsperren", "einschalten", "--grund", "x"), "REFUSED nur_gruender_terminal")
        for agent in (ARCHITEKT, "stabs-agent", "a1-autor-1"):
            with self.subTest(agent=agent), self.als(agent):
                self.ergebnis(self.firma("story-entsperren", "einschalten", "--grund", "x", "--mensch", "gruender"), "REFUSED nur_gruender_terminal")
                self.ergebnis(self.firma("story", "entsperren", self.sid, "--grund", "Zugang steht"), "REFUSED schalter_aus")
        with self.als(None):
            self.ergebnis(self.firma("story-entsperren", "einschalten", "--grund", "x", "--mensch", "sparring"), "REFUSED nur_gruender_terminal")
            self.ergebnis(self.firma("story-entsperren", "einschalten", "--grund", "", "--mensch", "gruender"), "REFUSED pflichtfeld_leer:grund")
        self.assertFalse(self.an())
        self.bleibt_blockiert()


# --- S-468 -----------------------------------------------------------------------------------------------------------------------------------------

def takt_durchgang(jetzt=None):
    """Der Schritt des Takts für Hindernisse, als Plattformprozess `takt`, mit der Uhr der Fixture."""
    with kern.im_kontext(kern.plattform_kontext("takt")):
        return takt._hindernisse_fuehren(kern.modell(), jetzt)


class RueckgabeImWarten(Gezogen):
    """H-37 (E1 des Gründers 03.12.): Eine Rückgabe im Wartezustand zählt als Runde, gleich worauf die Story wartet. Einzige Ausnahme ist die belegte
    infra-Rückgabe (S-467). Die Rotation bleibt: wer im Warten zurückgibt, bekommt keine Marke rueckgabe:."""

    def gezaehlt(self):
        return backlog.gezaehlte_runden(self.zeile())

    def rueckgabe_zaehlt(self, wartet):
        vorher, runde = self.gezaehlt(), self.zeile()["runde"]
        daten = self.ok(self.zurueck(art="sonstiges"))
        self.assertEqual((daten["status"], daten["runde"], daten["gezaehlt"], daten["wartet"]), ("zurueck", runde + 1, True, wartet))
        self.assertEqual(self.gezaehlt(), vorher + 1)
        self.assertEqual(self.zeile()["warte_rueckgaben"], 0, "die Spalte wächst nicht mehr")
        self.assertEqual(self.letzter("backlog.zurueckgeben")["daten"]["ereignis"], "rueckgabe_warten")
        with kern.lesen() as db:
            self.assertEqual(backlog.gaben_zurueck(db, self.sid), set(), "keine Marke der Rotation: wer zurückgibt, darf sie wieder bekommen")
        self.assertEqual(self.hindernisse(), [])

    def test_t29_eigener_aussenschritt_rueckgabe_zaehlt(self):
        """T-29 (Stub-Ebene, M-15: die Rückgabe des T-UT ist ein direkter Aufruf ohne Modell): Der T-UT legt selbst einen Außenschritt an und gibt zurück;
        die gezählte Runde steigt um eins."""
        schritt = self.werkzeug_an_der_story()
        self.rueckgabe_zaehlt({"aussenschritt": schritt})

    def test_s468_rueckgabe_beim_warten_auf_die_vorgaengerin_zaehlt(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, 'S-999', 'plattform', ?)", (self.sid, kern.jetzt_iso()))
        self.rueckgabe_zaehlt({"vorgaengerinnen": ["S-999"]})

    def test_s468_rueckgabe_beim_warten_auf_eine_feature_abhaengigkeit_zaehlt(self):
        feature = self.zeile()["parent"]
        with kern.transaktion() as db:
            ziel = db.execute("SELECT parent FROM eintraege WHERE id = ?", (feature,)).fetchone()["parent"]
            neu = kern.neue_id(db, "F")
            db.execute("INSERT INTO eintraege (id, ebene, parent, was, fuer_wen, wozu, konsequenz, qualitaet, status, einheit, etappe, ersteller, erstellt, geaendert) "
                       "VALUES (?, 'feature', ?, 'w', 'f', 'w', 'k', 'q', 'bereit', 'A', '1', 'x', ?, ?)", (neu, ziel, kern.jetzt_iso(), kern.jetzt_iso()))
            db.execute("INSERT INTO abhaengigkeiten (id, planung, von_feature, auf_feature, grund, status, angefragt_von, erstellt) "
                       "VALUES ('AB-T9', ?, ?, ?, 'x', 'angenommen', 'einheit-a-po', ?)", (self.p, feature, neu, kern.jetzt_iso()))
        self.rueckgabe_zaehlt({"abhaengigkeiten": [neu]})

    def test_s468_einwand_im_warten_zaehlt(self):
        """Der Fachreview-Einwand bucht über `rueckgabe_buchen` wie die Rückgabe: in der Wartezeit `einwand_warten`, jetzt als Runde mit neuem Deckel."""
        schritt = self.werkzeug_an_der_story()
        vorher = self.gezaehlt()
        with kern.transaktion() as db:
            ereignis, lage = backlog.rueckgabe_buchen(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (self.sid,)).fetchone(), "einwand", ursache="bau")
        self.assertEqual((ereignis, lage), ("einwand_warten", {"aussenschritt": schritt}))
        self.assertEqual((self.gezaehlt(), self.zeile()["warte_rueckgaben"]), (vorher + 1, 0))
        self.assertTrue(self.zeile()["deckel_seit"], "eine gezählte Runde beginnt einen neuen Deckel")

    def test_s468_befund_3_einwand_im_warten_beginnt_neuen_deckel(self):
        """Befund 3: trennscharf. Ein älterer Deckel steht schon; nach dem gezählten Einwand im Warten beginnt der Deckel jetzt, nicht beim alten Wert."""
        self.werkzeug_an_der_story()
        alt = "2000-01-01T00:00:00+00:00"
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET deckel_seit = ? WHERE id = ?", (alt, self.sid))
        vorher = kern.jetzt_iso()
        with kern.transaktion() as db:
            ereignis, _ = backlog.rueckgabe_buchen(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (self.sid,)).fetchone(), "einwand", ursache="bau")
        self.assertEqual(ereignis, "einwand_warten")
        deckel = self.zeile()["deckel_seit"]
        self.assertNotEqual(deckel, alt, "der alte Deckel bleibt nicht stehen")
        self.assertGreaterEqual(kern.zeit_lesen(deckel), kern.zeit_lesen(vorher))

    def test_s468_einzige_ausnahme_ist_die_belegte_infra_rueckgabe(self):
        """Kein Ereignis in der Wartezeit ist mehr ausgenommen; die Codetabelle des Automaten folgt. In derselben Lage blockiert die belegte infra-Rückgabe
        ohne Runde (S-467)."""
        self.assertEqual({k: r["runde"] for k, r in backlog.EREIGNISSE.items() if k.endswith("_warten")}, {"rueckgabe_warten": True, "einwand_warten": True})
        import konsequenzautomat
        import konsequenzen
        codes = konsequenzen.laden()["codes"]
        self.assertEqual((codes["ereignisse"]["rueckgabe_warten"], codes["ereignisse"]["einwand_warten"]), (True, True))
        self.assertEqual(konsequenzautomat.codefehler(codes, kern.modell()), [])
        self.werkzeug_an_der_story()
        vorher, runde = self.gezaehlt(), self.zeile()["runde"]
        daten = self.ok(self.zurueck())
        self.assertEqual((daten["status"], daten["runde"], daten["gezaehlt"]), ("blockiert", runde, False))
        self.assertEqual(self.gezaehlt(), vorher)

    def test_s468_bestand_in_warte_rueckgaben_zaehlt_weiter_nicht(self):
        """Was `warte_rueckgaben` aus der Zeit vor S-468 hält, bleibt außerhalb der Rundengrenze (keine Migration, keine nachträgliche Zählung)."""
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET runde = 3, warte_rueckgaben = 2 WHERE id = ?", (self.sid,))
        self.assertEqual(backlog.WARTE_BESTAND, "warte_rueckgaben")
        self.assertIn(backlog.WARTE_BESTAND, backlog.NICHT_GEZAEHLT)
        self.assertEqual(self.gezaehlt(), 1)
        self.werkzeug_an_der_story()
        self.ok(self.zurueck(art="sonstiges"))
        self.assertEqual((self.zeile()["runde"], self.zeile()["warte_rueckgaben"], self.gezaehlt()), (4, 2, 2))


class Ausgang(Blockiert):
    """k13 Ausgang (A-k13, SV-21): Ist das Hindernis abgeschlossen, setzt der Takt die Story im nächsten Durchgang auf bereit und weckt den eingetragenen
    Bauenden. Q-Begriff-Hindernis: nur ein von der Plattform belegter Grund."""

    def umsetzung(self):
        arbeit, _ = takt.faellige_arbeit()
        return [(a["art"], a["agent"]) for a in arbeit if a["gegenstand"] == self.sid]

    def test_hindernis_abgeschlossen_bereit_und_weckruf(self):
        # S-459, Nachbesserung (zweite Prüfung, Befund 2): `bauend` wirkt nur bei eingeschaltetem story_besetzen; nur so kommt der Wert in die Firma. Die
        # Fixture schaltet ihn ein, wie es der Gründer im eigenen Terminal täte. Die Erwartungen bleiben unverändert.
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.BESETZEN_SCHALTER, "Probe in der Fixture"))
        self.besetzen("a1-autor-2")  # nicht der T-UT, der zurückgab: geweckt wird der eingetragene Bauende
        runde = self.zeile()["runde"]
        self.assertEqual(self.umsetzung(), [], "blockiert weckt der Takt niemanden")
        self.assertEqual(takt_durchgang(), [], "das Hindernis ist noch offen")
        self.abschliessen(self.schritt_id)
        self.assertEqual(self.zeile()["status"], "blockiert", "bis zum nächsten Durchgang")
        (hindernis,) = self.hindernisse()
        self.assertEqual(takt_durchgang(), [{"story": self.sid, "reaktion": "bereit", "hindernis": hindernis["id"], "bauend": "a1-autor-2"}])
        zeile = self.zeile()
        self.assertEqual((zeile["status"], zeile["runde"], zeile["claim_agent"]), ("bereit", runde, None))
        (hindernis,) = self.hindernisse()
        self.assertEqual((hindernis["entsperrt_von"], hindernis["grundlage"], hindernis["beleg"]), ("takt", backlog.AUSGANG_GRUNDLAGE, self.schritt_id))
        self.assertTrue(hindernis["entsperrt"])
        eintrag = self.letzter("takt.hindernis_abgeschlossen")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["kennung"], eintrag["daten"]["bauend"], eintrag["daten"]["status"]),
                         ("takt", self.sid, self.schritt_id, "a1-autor-2", "bereit"))
        self.assertEqual(self.umsetzung(), [("umsetzung", "a1-autor-2")], "der Weckruf geht an den eingetragenen Bauenden")
        self.assertEqual(takt_durchgang(), [], "ein zweiter Durchgang ändert nichts")

    def test_s468_ohne_bauend_bereit_ohne_ziel(self):
        """Annahme (Hinweis ohne verbindliche Quelle): Ohne eingetragenen Bauenden wird die Story bereit, der Nachweis nennt niemanden; der Takt rät kein Ziel."""
        self.abschliessen(self.schritt_id)
        (reaktion,) = takt_durchgang()
        self.assertEqual((reaktion["reaktion"], reaktion["bauend"]), ("bereit", ""))
        self.assertEqual(self.zeile()["status"], "bereit")
        self.assertEqual(self.letzter("takt.hindernis_abgeschlossen")["daten"]["bauend"], "")

    def test_s468_negativ_offenes_hindernis_bleibt_blockiert(self):
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET status = 'in_arbeit' WHERE id = ?", (self.schritt_id,))
        self.assertEqual(takt_durchgang(), [])
        self.bleibt_blockiert()
        self.assertEqual(self.umsetzung(), [])

    def test_s468_negativ_abgelehnt_ist_kein_abschluss(self):
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET status = 'abgelehnt' WHERE id = ?", (self.schritt_id,))
        self.assertEqual(takt_durchgang(), [])
        self.bleibt_blockiert()
        self.assertEqual([e for e in self.kette() if e["art"] == "takt.hindernis_abgeschlossen"], [])

    def test_s468_negativ_permission_denials_ohne_abschluss_ereignis(self):
        """Für ein Hindernis aus permission_denials kennt die Plattform kein Abschluss-Ereignis: auch nach einem späteren Lauf ohne Verweigerung kein Ausgang
        über den Takt (dort bleiben story entsperren und die Eskalation)."""
        with kern.transaktion() as db:
            db.execute("UPDATE hindernisse SET art = 'permission_denials', kennung = ?, lauf = ?, faehigkeit = 'datei_kopieren'", (f"{LAUF}:datei_kopieren", LAUF))
        self.lauf([], run="L-3", start="2099-01-02T00:00:00+00:00")
        self.assertEqual(takt_durchgang(), [])
        self.bleibt_blockiert()

    def test_s468_negativ_ohne_belegtes_hindernis_kein_ausgang(self):
        """Q-Begriff-Hindernis: Ein Grund, den die Plattform nicht belegt (hier: kein offenes Hindernis mehr), trägt keinen Ausgang über den Takt."""
        with kern.transaktion() as db:
            db.execute("UPDATE hindernisse SET entsperrt = 'alt' WHERE story = ?", (self.sid,))
        self.abschliessen(self.schritt_id)
        with kern.lesen() as db:
            self.assertEqual(backlog.hindernisse_blockiert(db), [])
        self.assertEqual(takt_durchgang(), [])
        self.assertEqual(self.zeile()["status"], "blockiert")

    def test_s468_im_takt_vor_der_faelligen_arbeit(self):
        """Statisch: `takt._einmal` ruft den Schritt je Durchgang, vor `faellige_arbeit`; so weckt die bereite Story im selben Durchgang."""
        quelle = inspect.getsource(takt._einmal)
        self.assertIn('_nebenher("hindernis", _hindernisse_im_takt, m)', quelle)
        self.assertLess(quelle.index("_hindernisse_im_takt"), quelle.index("faellige_arbeit(m"))


class Eskalation(Blockiert):
    """k13-24h: Bleibt eine Story so lange blockiert, wie die erste Stufe der Staffel aus S-458 nennt (Daten, heute 24 h), geht genau eine Eskalation an diese
    Stufe; Weiterstufen ist nicht Teil von S-468. Die Uhr ist ein Argument."""

    def beginn(self):
        return kern.zeit_lesen(self.hindernisse()[0]["ts"])

    def eskalationen(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM eskalationen WHERE gegenstand = ? ORDER BY rowid", (self.sid,))]

    def nachrichten(self, an):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM nachrichten WHERE vorgang = ? AND an = ? ORDER BY rowid", (self.sid, an))]

    def test_24h_blockiert_eskaliert_nach_staffel(self):
        stufe = eskalation.stufen()[0]
        frist = stufe["mensch_min"]
        self.assertEqual((stufe["ziel"], takt._hindernis_frist_min()), ("T-PO", frist))
        self.assertEqual(takt_durchgang(self.beginn() + timedelta(minutes=frist - 1)), [])
        self.assertEqual(self.eskalationen(), [])
        (reaktion,) = takt_durchgang(self.beginn() + timedelta(minutes=frist))
        self.assertEqual(reaktion["reaktion"], "eskaliert")
        (zeile,) = self.eskalationen()
        self.assertEqual((zeile["id"], zeile["stufe"], zeile["empfaenger"], zeile["ende"]), (reaktion["eskalation"], 1, "a1-po", ""))
        self.assertEqual([n["code"] for n in self.nachrichten("a1-po") if n["code"] == stufe["code"]], [stufe["code"]])
        self.assertEqual(self.nachrichten(ARCHITEKT), [], "nie an den Architekten")
        self.assertEqual(self.letzter("takt.hindernis_eskaliert")["daten"]["eskalation"], zeile["id"])
        for spaeter in (frist + 1, 2 * frist, 3 * frist):
            self.assertEqual(takt_durchgang(self.beginn() + timedelta(minutes=spaeter)), [], spaeter)
        self.assertEqual(len(self.eskalationen()), 1, "genau eine")
        self.assertEqual(len([n for n in self.nachrichten("a1-po") if n["code"] == stufe["code"]]), 1)
        self.bleibt_blockiert()

    def test_s468_frist_kommt_aus_den_daten(self):
        daten = copy.deepcopy(is_alive.laden())
        daten["eskalation"][0]["fristen"]["mensch_min"] = 60
        with mock.patch.object(is_alive, "laden", return_value=daten):
            self.assertEqual(takt._hindernis_frist_min(), 60)
            self.assertEqual(takt_durchgang(self.beginn() + timedelta(minutes=59)), [])
            self.assertEqual([r["reaktion"] for r in takt_durchgang(self.beginn() + timedelta(minutes=60))], ["eskaliert"])
        self.assertEqual(len(self.eskalationen()), 1)

    def test_s468_negativ_ungueltige_staffel_eskaliert_nicht(self):
        """Ohne gültige Staffel unterbleibt die Eskalation ohne Ersatz; ein Architekt als Ziel ist ungültig (S-460)."""
        leer = copy.deepcopy(is_alive.laden())
        leer["eskalation"] = []
        architekt = copy.deepcopy(is_alive.laden())
        architekt["eskalation"][0]["ziel"] = ARCHITEKT
        ohne_frist = copy.deepcopy(is_alive.laden())
        del ohne_frist["eskalation"][0]["fristen"]["mensch_min"]
        for daten in (leer, architekt, ohne_frist):
            with self.subTest(eskalation=str(daten["eskalation"])[:60]), mock.patch.object(is_alive, "laden", return_value=daten):
                self.assertIsNone(takt._hindernis_frist_min())
                self.assertEqual(takt_durchgang(self.beginn() + timedelta(days=30)), [])
        self.assertEqual((self.eskalationen(), self.nachrichten(ARCHITEKT)), ([], []))
        self.bleibt_blockiert()

    def test_s468_negativ_abgeschlossenes_hindernis_eskaliert_nicht(self):
        self.abschliessen(self.schritt_id)
        (reaktion,) = takt_durchgang(self.beginn() + timedelta(days=2))
        self.assertEqual(reaktion["reaktion"], "bereit")
        self.assertEqual(self.eskalationen(), [])

    def fremde_eskalation(self):
        """Eine Eskalation aus einem anderen Grund nach Blockierbeginn, schon beendet (S-574: `aufnehmen`, dann `beenden`)."""
        with kern.transaktion() as db:
            kennung, _ = eskalation.aufnehmen(db, self.sid, "retro_frist", "a1-po")
            self.assertTrue(eskalation.beenden(db, self.sid, "anlass_beendet"))
        (zeile,) = self.eskalationen()
        self.assertGreaterEqual(zeile["seit"], self.hindernisse()[0]["ts"], "sie begann nach dem Hindernis")
        return kennung

    def test_s468_befund_2_fremde_beendete_eskalation_haelt_die_24h_eskalation_nicht_auf(self):
        """Szenario des Befunds: Nach Blockierbeginn eskaliert die Story aus einem anderen Grund, die Eskalation ist beendet; nach der Frist geht trotzdem genau
        eine Eskalation an die erste Stufe. Vorher lieferte der Durchgang []."""
        fremd = self.fremde_eskalation()
        frist = takt._hindernis_frist_min()
        (reaktion,) = takt_durchgang(self.beginn() + timedelta(minutes=frist))
        self.assertEqual(reaktion["reaktion"], "eskaliert")
        self.assertNotEqual(reaktion["eskalation"], fremd)
        offen = [z for z in self.eskalationen() if not z["ende"]]
        self.assertEqual([(z["id"], z["stufe"], z["empfaenger"]) for z in offen], [(reaktion["eskalation"], 1, "a1-po")])
        self.assertEqual(self.letzter("takt.hindernis_eskaliert")["daten"]["eskalation"], reaktion["eskalation"])

    def test_s468_befund_2_negativ_weiter_genau_eine_je_hindernis(self):
        """Auch nach dem Ende der eigenen Eskalation geht zu demselben Hindernis keine zweite."""
        frist = takt._hindernis_frist_min()
        (reaktion,) = takt_durchgang(self.beginn() + timedelta(minutes=frist))
        with kern.transaktion() as db:
            db.execute("UPDATE eskalationen SET ende = ?, ausgang = 'geloest' WHERE id = ?", (kern.jetzt_iso(), reaktion["eskalation"]))
        for spaeter in (frist + 1, 2 * frist, 3 * frist):
            self.assertEqual(takt_durchgang(self.beginn() + timedelta(minutes=spaeter)), [], spaeter)
        self.assertEqual([z["id"] for z in self.eskalationen()], [reaktion["eskalation"]], "genau eine")
        self.bleibt_blockiert()

    def test_s468_befund_zwei_genau_eine_je_hindernis_im_echten_takt(self):
        """Zweite Nachbesserung, Befunde 1–3: über den echten Durchgang `takt.einmal`, nicht über den Helfer. Die Story ist seit der Frist blockiert; der erste
        Durchgang eskaliert an die erste Stufe, und die Marke HINDERNIS_ESKALIERT überlebt `_alte_versuche_entfernen`. Nach dem Abschluss der Eskalation bleibt
        die Story blockiert; weitere Durchgänge legen zu demselben Hindernis keine zweite an. Vorher löschte der Durchgang die Marke, und es ging ES-2."""
        frist = takt._hindernis_frist_min()
        (hindernis,) = self.hindernisse()
        with kern.transaktion() as db:  # die Uhr der Fixture: das Hindernis besteht seit mehr als der Frist
            db.execute("UPDATE hindernisse SET ts = ? WHERE id = ?", ((self.beginn() - timedelta(minutes=frist + 5)).isoformat(timespec="seconds"), hindernis["id"]))
        marke = takt.HINDERNIS_ESKALIERT + hindernis["id"]
        with self.als(None):
            self.ok(takt.einmal())
        (erste,) = self.eskalationen()
        self.assertEqual((erste["stufe"], erste["empfaenger"], erste["ende"]), (1, "a1-po", ""))
        with kern.lesen() as db:
            zeile = db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = ?", (marke,)).fetchone()
        self.assertIsNotNone(zeile, "die Marke überlebt den Durchgang")
        self.assertEqual(zeile["zustand"], erste["id"])
        with kern.transaktion() as db:  # die erste Eskalation ist abgeschlossen (etwa über einen Antwortcode des T-PO), das Hindernis bleibt offen
            db.execute("UPDATE eskalationen SET ende = ?, ausgang = 'geloest' WHERE id = ?", (kern.jetzt_iso(), erste["id"]))
        for _ in range(2):
            with self.als(None):
                self.ok(takt.einmal())
        self.assertEqual([z["id"] for z in self.eskalationen()], [erste["id"]], "genau eine je Hindernis, auch im echten Takt")
        self.assertEqual(len([e for e in self.kette() if e["art"] == "takt.hindernis_eskaliert"]), 1)
        self.bleibt_blockiert()


# Testdaten aus `rueckgaben` in firma.sqlite (z35neu-ziel.md:881), alle Art infra: (Rückgabe, Story, Runde, Kriterium). Inhaltlicher Grund: S-275 schreibendes
# git (Tag, Integrationszweig) und python3 verweigert, S-369 `tar` verweigert. Die Kriterien gehören zu den echten Stories, die Fixture-Story kennt sie nicht.
RUECKGABEN_S275_S369 = (("RK-273", "S-275", 2, ""), ("RK-274", "S-275", 3, ""), ("RK-275", "S-275", 4, ""), ("RK-278", "S-275", 5, "k1_reproduzierbar_muss"),
                        ("RK-291", "S-369", 2, ""), ("RK-293", "S-369", 3, ""), ("RK-294", "S-369", 4, "k1_impl2_nachgezogen_muss"), ("RK-296", "S-369", 6, ""))
GRUENDE_S275_S369 = {"S-275": "schreibendes git (Tag, Integrationszweig) und python3 verweigert", "S-369": "tar verweigert"}


class Regression(Gezogen):
    """k13-Regression: die Abläufe von S-275 und S-369 mit belegten infra-Rückgaben (je ein offener werkzeug-Schritt an der Story, Form von S-467). Damals
    stieg die Runde mit jeder Rückgabe (Spalte Runde der Testdaten); jetzt bleibt sie gleich, und kein anderer T-UT wird geweckt."""

    def an_andere(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = 'a1-autor-2'").fetchone()[0]

    def geweckt(self):
        return {a["agent"] for a in takt.faellige_arbeit()[0] if a["gegenstand"] == self.sid}

    def test_s275_s369(self):
        self.besetzen("a1-autor-1")
        runde, gezaehlt, andere = self.zeile()["runde"], backlog.gezaehlte_runden(self.zeile()), self.an_andere()
        for nummer, (rueckgabe, vorfall, alte_runde, _) in enumerate(RUECKGABEN_S275_S369):
            with self.subTest(rueckgabe=rueckgabe, vorfall=vorfall, alte_runde=alte_runde):
                if nummer:
                    with self.als("a1-autor-1"):
                        self.ok(backlog.ziehen(self.sid))
                with self.als("a1-autor-1"):
                    schritt = self.ok(aussen.aussenschritt_anlegen("werkzeug", self.sid, f"{rueckgabe}: Zugang herstellen", f"{rueckgabe}: Zugang steht",
                                                                   wirkung="keine"))["id"]
                    daten = self.ok(backlog.zurueckgeben(self.sid, f"{rueckgabe}: {GRUENDE_S275_S369[vorfall]}", art="infra", ursache="infrastruktur"))
                self.assertEqual((daten["status"], daten["runde"], daten["gezaehlt"]), ("blockiert", runde, False))
                self.assertEqual((self.zeile()["runde"], backlog.gezaehlte_runden(self.zeile())), (runde, gezaehlt), "Runde gleich")
                self.assertEqual(self.geweckt(), set(), "blockiert: 0 T-UT geweckt")
                self.abschliessen(schritt)
                self.assertEqual([r["reaktion"] for r in takt_durchgang()], ["bereit"])
                self.assertEqual(self.geweckt(), {"a1-autor-1"}, "nur der eingetragene Bauende, 0 andere T-UT")
        self.assertEqual(self.an_andere(), andere, "keine Nachricht an einen anderen T-UT")
        self.assertEqual(self.rueckgaben(), 0, "keine Zeile in rueckgaben: es ist keine Rückgabe gebucht")
        self.assertEqual(len(self.hindernisse()), len(RUECKGABEN_S275_S369))

