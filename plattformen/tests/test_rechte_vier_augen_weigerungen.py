"""S-930 (F-270, Q-4 aus pl-36): Rechte- und Vier-Augen-Weigerungen belegen.

Jeder Code dieser Liste hat mindestens einen Test, der die echte Funktion der Plattform ruft und prüft, dass die Weigerung weder eine Kettenzeile (DECIDED)
noch einen Zustandswechsel hinterlässt:

dauerauftrag_fehlt (widerrufen, abgelaufen, Beginn in der Zukunft, Kennung falsch), nicht_der_antragsteller, fortschreibung_veraltet,
feature_nicht_fuer_dein_team, anderes_team, go_bereits_widerrufen, art_falsch, go_fehlt, go_gilt_nicht, code_nicht_fuer_plattform, decke_ungueltig,
id_und_mensch_noetig. Dazu Lauf und Wecken: Ein Lauf des Architekten wird nie beendet, der Architekt und archivierte Agenten werden nie geweckt.

Die Fixtures stammen aus den Testdateien der jeweiligen Verben; die dort geerbten Tests werden hier abgeschaltet (`_ohne_geerbte`), damit nur die Fälle
dieser Datei laufen."""
import contextlib
import copy
import io
from unittest import mock

from hilfe import FirmaTest, PLATTFORMEN_ORDNER
from test_handlung_weg import architekt
import test_b_k2_verwerfen as tv
import test_go as tg
import test_go_vorab as tgv
import test_infra_rueckgabe as infra

import aussen
import backlog
import bus
import cli
import dauerauftrag
import is_alive
import is_alive_wecken
import kern
import launcher
import planung

ARCHITEKT = "unternehmensarchitekt"
BEFUND = "Befund: Beleg der Seite fehlt"
CODES = ("dauerauftrag_fehlt", "nicht_der_antragsteller", "fortschreibung_veraltet", "feature_nicht_fuer_dein_team", "anderes_team", "go_bereits_widerrufen",
         "art_falsch", "go_fehlt", "go_gilt_nicht", "code_nicht_fuer_plattform", "decke_ungueltig", "id_und_mensch_noetig")


class Ohne:
    """Messung vor und nach einer Weigerung: DECIDED-Zeilen der Kette und Zeilen der genannten Tabellen."""

    def entschieden(self):
        return [e for e in kern.nachweise_lesen() if e["ergebnis"] == "DECIDED"]

    def messen(self, *tabellen):
        with kern.lesen() as db:
            zeilen = {t: kern.zeilen(db.execute(f"SELECT * FROM {t} ORDER BY rowid")) for t in tabellen}
        return len(self.entschieden()), zeilen


class DauerauftragSperre(Ohne, infra.Blockiert):
    """dauerauftrag_fehlt am Verb story_entsperren: Der Dauerauftrag ist widerrufen, abgelaufen, noch nicht begonnen oder die Kennung stimmt nicht."""

    def setUp(self):
        super().setUp()
        feste_zeit = kern.jetzt()
        uhr = mock.patch.object(kern, "jetzt", lambda: feste_zeit)
        uhr.start()
        self.addCleanup(uhr.stop)
        self.einschalten()

    def sperre(self, aufruf):
        vorher = self.messen("eintraege", "hindernisse", "dauerauftraege")
        self.nein(aufruf(), "dauerauftrag_fehlt")
        self.bleibt_blockiert()
        self.assertEqual(self.messen("eintraege", "hindernisse", "dauerauftraege"), vorher)

    def erteilen_zeitraum(self, **zeit):
        with self.als(None):
            return self.ok(dauerauftrag.erteilen_mensch("gruender", ["story.entsperren"], **zeit))["id"]

    def test_widerrufen(self):
        self.abschliessen(self.schritt_id)
        kennung = self.erteilen()
        with self.als(None):
            self.ok(dauerauftrag.widerrufen_mensch("gruender", kennung, "zurück"))
        self.sperre(self.entsperren)

    def test_abgelaufen(self):
        self.abschliessen(self.schritt_id)
        self.erteilen_zeitraum(beginn="2020-01-01T00:00:00+00:00", ende="2020-01-02T00:00:00+00:00")
        self.sperre(self.entsperren)

    def test_beginn_in_der_zukunft(self):
        self.abschliessen(self.schritt_id)
        self.erteilen_zeitraum(beginn="2099-01-01T00:00:00+00:00")
        self.sperre(self.entsperren)

    def test_kennung_falsch(self):
        self.abschliessen(self.schritt_id)
        self.erteilen()  # ein gültiger Dauerauftrag existiert, der genannte ist es nicht
        for falsch in ("DA-999", "kaputt", "", "DA-1; DROP"):
            with self.subTest(kennung=falsch):
                def aufruf(falsch=falsch):
                    with kern.im_kontext(infra.architekt_kontext({"art": "dauerauftrag", "id": falsch})):
                        return backlog.story_entsperren(self.sid, "Zugang steht")
                self.sperre(aufruf)


class GoWiderrufSperre(Ohne, tgv.S711Hilfe, tg.GoTest):
    """art_falsch, go_fehlt, go_bereits_widerrufen und go_gilt_nicht am Widerruf des Architekten (aussen.widerrufen_architekt)."""

    def setUp(self):
        super().setUp()
        self.schalten(planung.GO_WIDERRUF_ARCHITEKT)

    def weigert(self, kennung, grund):
        def lage():
            return dict(self.zeile(kennung)), len(self.nachrichten(kennung)), len(self.entschieden())
        vorher = lage()
        with kern.im_kontext(architekt("chat")):
            antwort = aussen.widerrufen_architekt(kennung, BEFUND)
        self.nein(antwort, grund)
        self.assertEqual(lage(), vorher)
        return antwort

    def test_art_falsch(self):
        kennung = self.ok(self.anlegen("a1-po", self.story, art="review"))["id"]
        self.weigert(kennung, "art_falsch")

    def test_go_fehlt(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.assertEqual(self.zeile(kennung)["go_sha256"], "")
        self.weigert(kennung, "go_fehlt")

    def test_go_bereits_widerrufen(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        self.ablage()
        self.ok(self.mensch(aussen.widerrufen_mensch, "gruender", kennung, "zu früh"))
        self.weigert(kennung, "go_bereits_widerrufen")

    def test_go_gilt_nicht(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        self.ok(self.mensch(aussen.ablehnen_mensch, "sparring", kennung, "doch nicht"))
        self.assertEqual(self.gilt(kennung), (False, "status_falsch"))
        self.weigert(kennung, "go_gilt_nicht")
        self.assertFalse(self.zeile(kennung)["go_widerrufen"])


class FortschreibungSperre(Ohne, tgv.S711Fortschreibung):
    """fortschreibung_veraltet: Die Zeile der Fortschreibung nennt einen Plan-Hash, der nicht der von jetzt ist."""

    def test_veraltet(self):
        self.k6_ein()
        self.k6_durch()
        (pfs,) = self.fortschreibungen()
        for nr, neu in enumerate(("e" * 64, pfs["plan_hash_alt"])):
            with self.subTest(plan_hash_neu=neu[:8]):
                kopie = {**pfs, "id": f"PFS-91{nr}", "plan_hash_neu": neu}
                with kern.transaktion() as db:
                    db.execute(f"INSERT INTO planfreigabe_fortschreibungen ({', '.join(kopie)}) VALUES ({', '.join('?' * len(kopie))})", tuple(kopie.values()))
                vorher = (self.bindungen(), self.messen("go_vorab_bindungen"))
                with self.assertRaises(kern.Verweigert) as fall:
                    self.von_hand({"fortschreibung": kopie["id"], "plan_hash_vorher": pfs["plan_hash_alt"]})
                self.assertEqual(fall.exception.grund, "fortschreibung_veraltet")
                self.assertEqual((self.bindungen(), self.messen("go_vorab_bindungen")), vorher)


class VerwerfenSperre(Ohne, tv.Verwerfen):
    """nicht_der_antragsteller: Wer den Antrag gestellt hat, bestätigt ihn nicht."""

    def test_nicht_der_antragsteller(self):
        antrag = self.ok(self.beantragen())["id"]
        with kern.transaktion() as db:  # der E-PO der Einheit ist hier selbst Antragsteller
            db.execute("UPDATE verwerf_antraege SET von = 'einheit-a-po' WHERE id = ?", (antrag,))
        vorher = (self.stand(), len(self.entschieden()))
        self.nein(self.bestaetigen(antrag), "nicht_der_antragsteller")
        self.assertEqual((self.stand(), len(self.entschieden())), vorher)
        self.assertEqual((self.status(self.a), self.tabelle("verwerf_antraege")[-1]["status"]), ("bereit", "offen"))


class TeamSperre(Ohne, FirmaTest):
    """feature_nicht_fuer_dein_team (Story anlegen) und anderes_team (Story einplanen): Features und Sprints der Einheit Q mit den Teams Q1 und Q2."""

    def q_feature(self, teams):
        ziel = self.ziel_bereit()
        if self.planung_von(ziel) is None:
            self.planung_offen(2)
        with self.als("einheit-q-po"):
            fid = self.ok(backlog.eintrag_anlegen("feature", "Feature", "Nutzer", "Nutzen", "Lücke", "hoch", parent=ziel, etappe="1", teams=teams))["id"]
            self.ok(backlog.kriterium_setzen(fid, "f1", "Test grün", "urteil"))
            self.traeger_setzen(fid)
            self.ok(backlog.bereit_setzen(fid))
        return fid

    def neue_story(self, agent, feature):
        with self.als(agent):
            return backlog.eintrag_anlegen("story", "Story", "Nutzer", "Nutzen", "Lücke", "hoch", parent=feature)

    def test_feature_nicht_fuer_dein_team(self):
        feature = self.q_feature(["Q1"])
        self.einheiten_fertig(self.planung_von(feature)["id"])  # Phase C: Stories entstehen erst, wenn alle Einheiten fertig sind
        vorher = self.messen("eintraege")
        self.nein(self.neue_story("q2-referent-1", feature), "feature_nicht_fuer_dein_team")
        self.assertEqual(self.messen("eintraege"), vorher)
        self.ok(self.neue_story("q1-controller-1", feature))  # Gegenprobe: das eigene Team darf

    def test_anderes_team(self):
        feature = self.q_feature(["Q1", "Q2"])
        p = self.planung_von(feature)["id"]
        self.einheiten_fertig(p)
        story = self.ok(self.neue_story("q1-controller-1", feature))["id"]
        with self.als("q2-po"):
            sprint = self.ok(planung.sprint_anlegen(p, 1))["id"]
        vorher = self.messen("eintraege", "sprints")
        with self.als("q2-po"):
            self.nein(planung.story_einplanen(story, sprint), "anderes_team")
        self.assertEqual(self.messen("eintraege", "sprints"), vorher)


class BusSperre(Ohne, FirmaTest):
    """code_nicht_fuer_plattform und decke_ungueltig an plattform_senden und code_senden."""

    def test_code_nicht_fuer_plattform(self):
        for code in ("meeting.contribute", "task.deliverable.request", "service.issue.report"):  # Beziehung team, functional/line, service: nie „system“
            with self.subTest(code=code):
                vorher = self.messen("nachrichten")
                with self.assertRaises(kern.Verweigert) as fall, kern.transaktion() as db:
                    bus.plattform_senden(db, "plattform", "a1-po", code, "V-1", "Text")
                self.assertEqual(fall.exception.grund, "code_nicht_fuer_plattform")
                self.assertEqual(self.messen("nachrichten"), vorher)

    def modell_mit_kaputter_decke(self):
        kopie = copy.deepcopy(kern.modell())
        kopie["codes"]["info.share"]["decke"] = "egal"
        return mock.patch.object(kern, "modell", lambda: kopie)

    def test_decke_ungueltig_an_plattform_senden(self):
        vorher = self.messen("nachrichten")
        with self.modell_mit_kaputter_decke(), self.assertRaises(kern.Verweigert) as fall, kern.transaktion() as db:
            bus.plattform_senden(db, "plattform", "a1-po", "info.share", "V-1", "Text")
        self.assertEqual(fall.exception.grund, "decke_ungueltig")
        self.assertEqual(self.messen("nachrichten"), vorher)

    def test_decke_ungueltig_an_code_senden(self):
        vorher = self.messen("nachrichten")
        with self.modell_mit_kaputter_decke(), self.als("a1-po"):
            antwort = bus.code_senden("a1-autor-1", "info.share", "V-1")
        self.nein(antwort, "decke_ungueltig")
        self.assertEqual(self.messen("nachrichten"), vorher)


class CliSperre(Ohne, FirmaTest):
    """id_und_mensch_noetig: Eine Freigabe erteilt oder lehnt die CLI nur mit Kennung und Mensch."""

    def rufe(self, *argumente):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(list(argumente))
        return code, ausgabe.getvalue()

    def test_id_und_mensch_noetig(self):
        faelle = (("freigabe", "erteilen"), ("freigabe", "erteilen", "A-1"), ("freigabe", "erteilen", "--mensch", "gruender"),
                  ("freigabe", "ablehnen", "A-1"))
        for argumente in faelle:
            with self.subTest(argumente=argumente):
                vorher = self.messen("freigaben")
                code, text = self.rufe(*argumente)
                self.assertEqual((code, text.strip()), (2, "REFUSED id_und_mensch_noetig"))
                self.assertEqual(self.messen("freigaben"), vorher)


class LaufSperre(Ohne, FirmaTest):
    """Ein Lauf des Architekten wird nie beendet, der Architekt und archivierte Agenten werden nie geweckt (is_alive_wecken)."""

    STORY = {"id": "S-1", "status": "gezogen", "runde": 1}

    def wecken(self, ersatz, m=None):
        with kern.transaktion() as db:
            return is_alive_wecken._wecken(db, self.STORY, lambda: ersatz, [], [], [], "Weckruf", "test", m or kern.modell())

    def test_architekt_wird_nie_geweckt(self):
        vorher = self.messen("nachrichten")
        self.assertFalse(self.wecken(ARCHITEKT))
        self.assertEqual(self.messen("nachrichten"), vorher)

    def test_archivierter_agent_wird_nie_geweckt(self):
        m = copy.deepcopy(kern.modell())
        vorher = self.messen("nachrichten")
        m["agents"]["a1-autor-1"]["status"] = "archiviert"
        self.assertFalse(self.wecken("a1-autor-1", m))
        self.assertEqual(self.messen("nachrichten"), vorher)
        self.assertTrue(self.wecken("a1-autor-1"), "Gegenprobe: ohne Archivierung wird geweckt")
        self.assertEqual(self.messen("nachrichten")[1]["nachrichten"][-1]["an"], "a1-autor-1")

    def beenden(self, agent):
        daten = {"reaktionen": {"neustarts": 1}}
        befund = {"letzte_bewegung": "2026-01-01T00:00:00+00:00"}
        lauf = {"run": "L-1", "agent": agent}
        with (mock.patch.object(is_alive, "lebende_laeufe", lambda kennung: [lauf]), mock.patch.object(launcher, "_kind_lebt", lambda kind: True),
              mock.patch.object(launcher, "_kind_beenden") as beendet, kern.transaktion() as db):
            ergebnis = is_alive_wecken._beenden(db, self.STORY, befund, daten, kern.modell())
        return ergebnis, beendet

    def test_lauf_des_architekten_wird_nie_beendet(self):
        vorher = self.messen("takt_versuche")
        ergebnis, beendet = self.beenden(ARCHITEKT)
        self.assertIsNone(ergebnis)
        beendet.assert_not_called()
        self.assertEqual(self.messen("takt_versuche"), vorher)

    def test_gegenprobe_lauf_eines_ut_wird_beendet(self):
        ergebnis, beendet = self.beenden("a1-autor-1")
        self.assertEqual((ergebnis["reaktion"], ergebnis["laeufe"]), ("beendet", ["L-1"]))
        beendet.assert_called_once()


class Quellen(FirmaTest):
    def test_jeder_code_steht_noch_im_plattformcode(self):
        """Fällt ein Code bei einer Umstrukturierung weg, schlägt das hier an, nicht erst in einem Betriebsfall."""
        quellen = "\n".join(p.read_text(encoding="utf-8") for p in PLATTFORMEN_ORDNER.glob("*.py"))
        for code in CODES:
            with self.subTest(code=code):
                # id_und_mensch_noetig steht als Ausgabezeile der CLI („REFUSED id_und_mensch_noetig“), die anderen als Weigerungscode in Anführungszeichen
                gesucht = f"REFUSED {code}" if code == "id_und_mensch_noetig" else f'"{code}"'
                self.assertIn(gesucht, quellen)


def _ohne_geerbte(*klassen):
    """Schaltet die Tests ab, die eine Klasse nur von der Fixture-Basis erbt (nicht aufrufbar, damit weder unittest noch pytest sie sammeln)."""
    for klasse in klassen:
        for name in dir(klasse):
            if name.startswith("test") and name not in vars(klasse):
                setattr(klasse, name, None)


_ohne_geerbte(DauerauftragSperre, GoWiderrufSperre, FortschreibungSperre, VerwerfenSperre, TeamSperre, BusSperre, CliSperre, LaufSperre, Quellen)
