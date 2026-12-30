"""S-1647 (Konsequenz B4): Eine vom Konsequenzautomaten gesperrte Story wartet nicht. Die Sperre weckt im selben Takt; arbeitet niemand an der Klärung,
eskaliert die Plattform nach `stillstand_min` schon bei der ersten negativen Prüfung an den E-PO, danach an den Stab, nie an den T-PO. Die Klassen und Tests
folgen den Punkten (a) bis (e) des Kriteriums k1. Echte Zeilen in Datenbank und Kette; der Konsequenzautomat ist in der Testfirma eingeschaltet. Die Zeit
vergeht, indem Zeitstempel zurückdatiert werden; lebende Läufe stellt der Test über `launcher.aktive_laeufe`."""
import json
import unittest
from datetime import timedelta
from unittest import mock

import test_c_k3_automat as k3  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen

import controlling
import eskalation
import is_alive
import is_alive_wecken
import kern
import konsequenzautomat
import launcher
import takt

GRUENDE = ("gesperrt_impuls", "gesperrt_konsequenz")
E_PO, E_AM, STAB, T_PO = "einheit-a-po", "einheit-a-teamcoach", "stabs-agent", "a1-po"


def vor(minuten):
    return (kern.jetzt() - timedelta(minutes=minuten)).isoformat(timespec="seconds")


class Gesperrt(k3.AutomatTest):
    def vorbereitet(self, grund):
        """Eine Story, deren Rückgaben die Sperre `grund` ergeben; der Schritt ist noch nicht gebucht."""
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 2)
        if grund == "gesperrt_konsequenz":  # I3 ist erst nach dem erfüllten Impuls frei
            self.setze(self.adhoc(story), status="abgenommen")
            self.runden(story, 1)
        self.assertEqual(self.sperre(story), grund)
        return story

    def gesperrt(self, grund):
        story = self.vorbereitet(grund)
        self.durchgang()
        return story

    def still_seit(self, story, minuten):
        """Seit `minuten` Minuten tut sich an der Story, ihrer Sperre und ihren Adhoc-Aufgaben nichts."""
        with kern.transaktion() as db:
            db.execute("UPDATE konsequenz_schritte SET ts = ? WHERE story = ?", (vor(minuten), story))
            db.execute("UPDATE rueckgaben SET ts = ? WHERE eintrag = ?", (vor(minuten), story))
            db.execute("UPDATE eintraege SET geaendert = ? WHERE id = ? OR id IN (SELECT id FROM adhoc WHERE blockiert = ?)", (vor(minuten), story, story))
            db.execute("UPDATE nachrichten SET erstellt = ? WHERE vorgang = ?", (vor(minuten), story))

    def befund(self, story):
        with kern.lesen() as db:
            return is_alive.pruefen(db, self.eintrag(story))

    def pruefung(self, story):
        """Ein Durchgang von Is-alive nach dem Prüfabstand."""
        schluessel = is_alive_wecken.STEHT + story
        with kern.transaktion() as db:
            zeile = db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone()
            if zeile:
                db.execute("UPDATE takt_versuche SET zustand = ? WHERE schluessel = ?",
                           (json.dumps(json.loads(zeile["zustand"]) | {"letzte": vor(11)}), schluessel))
        return is_alive_wecken.reagieren(kern.modell(), takt._naechster_akteur, [], [{"gegenstand": story}], [])

    def eskaliert_an(self, story):
        return [z[0] for z in self.zeilen("SELECT an FROM nachrichten WHERE vorgang = ? AND code = 'escalation.raise' ORDER BY rowid", story)]

    def lauf(self, agent, story="", gegenstand="", ausloeser="auftrag_an"):
        return {"run": "L-9000", "agent": agent, "story": story, "gegenstand": gegenstand or story or "auftrag:0000", "start": kern.jetzt_iso(),
                "launcher_pid": 1, "ausloeser_code": ausloeser}

    def mit_laeufen(self, *laeufe):
        patches = (mock.patch.object(launcher, "aktive_laeufe", lambda: list(laeufe)), mock.patch.object(launcher, "_launcher_lebt", lambda lauf: True))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return patches

    def eskaliert_nach_zehn_minuten(self, story):
        self.still_seit(story, 11)
        self.assertEqual(self.befund(story)["zustand"], "steht")
        self.assertEqual(self.pruefung(story), [{"story": story, "reaktion": "eskaliert", "ziel": "E-PO"}])
        self.assertEqual(self.eskaliert_an(story), [E_PO])


class A_KeinWartegrund(unittest.TestCase):
    def test_a_keine_gruende_und_keine_neue_schwelle(self):
        daten = is_alive.laden()
        self.assertEqual(daten["schwellen"]["stillstand_min"], 10)
        self.assertEqual(set(GRUENDE), set(konsequenzautomat.GESPERRT.values()))
        for grund in GRUENDE:
            self.assertNotIn(grund, daten["gruende"])
        self.assertEqual(daten["sperre"], {"eskalation_ab": "E-PO", "sofort": True})
        stillstaende = konsequenzautomat.stillstaende()
        for grund in GRUENDE:
            self.assertNotIn(("wartet", grund), stillstaende)


class B_SelberTakt(Gesperrt):
    def takt_starts(self):
        gestartet = []
        with self.als(None):  # ohne Budget der Einheit startet der Takt keinen Modell-Lauf
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 10))

        def starten(e):
            gestartet.append(e)
            return {"art": e["art"], "agent": e["agent"], "gegenstand": e["gegenstand"], "status": "DECIDED", "grund": None, "run": None, "is_error": False,
                    "ursache": ""}

        with mock.patch.object(takt, "_starten", starten):
            self.ok(takt.einmal(abgekoppelt=False, max_parallel=0))
        return gestartet

    def auftrag_an(self, story, an):
        return [z[0] for z in self.zeilen("SELECT id FROM nachrichten WHERE vorgang = ? AND von = 'plattform' AND code = 'auftrag_an' AND an = ? ORDER BY rowid",
                                          story, an)]

    def geweckt(self, gestartet, agent, nachricht):
        return any(e["art"] == "eingang" and e["agent"] == agent and nachricht in e["zustand"].split(",") for e in gestartet)

    def test_b_impuls_weckt_tandem_und_termin_im_selben_takt(self):
        story = self.vorbereitet("gesperrt_impuls")
        gestartet = self.takt_starts()
        for agent in (E_PO, E_AM):
            (nachricht,) = self.auftrag_an(story, agent)
            self.assertTrue(self.geweckt(gestartet, agent, nachricht), agent)
        (termin,), = self.zeilen("SELECT id FROM termine WHERE story = ?", story)
        self.assertIn(("sitzung", termin), [(e["art"], e["gegenstand"]) for e in gestartet])
        self.assertEqual(len(self.zeilen("SELECT * FROM konsequenz_schritte WHERE story = ?", story)), 1)

    def test_b_konsequenz_weckt_den_e_po_im_selben_takt_ohne_termin(self):
        story = self.vorbereitet("gesperrt_konsequenz")
        vorher = self.auftrag_an(story, E_PO)
        termine = self.zeilen("SELECT id FROM termine WHERE story = ?", story)
        gestartet = self.takt_starts()
        (nachricht,) = [n for n in self.auftrag_an(story, E_PO) if n not in vorher]
        self.assertTrue(self.geweckt(gestartet, E_PO, nachricht))
        self.assertEqual(self.zeilen("SELECT id FROM termine WHERE story = ?", story), termine)

    def eben_gelaufen(self, agent, gesehen):
        """Der Agent hatte gerade einen Eingangslauf mit diesen Nachrichten; Meldungen der Plattform bündelt der Takt dann."""
        takt._gelaufen(takt._arbeit("eingang", agent, f"eingang:{agent}", "Auftrag", zustand=gesehen), {"status": "DECIDED", "daten": {"kosten_usd": 1}})

    def test_b_eben_gelaufener_eingang_verzoegert_die_neue_sperre_nicht(self):
        story = self.vorbereitet("gesperrt_impuls")
        for agent in (E_PO, E_AM):
            self.eben_gelaufen(agent, "N-0")
        gestartet = self.takt_starts()
        for agent in (E_PO, E_AM):
            (nachricht,) = self.auftrag_an(story, agent)
            self.assertTrue(self.geweckt(gestartet, agent, nachricht), agent)

    def test_b_negativ_gesehener_auftrag_bleibt_gebuendelt(self):
        story = self.gesperrt("gesperrt_impuls")
        (nachricht,) = self.auftrag_an(story, E_PO)
        arbeit = takt._arbeit("eingang", E_PO, f"eingang:{E_PO}", "Auftrag", zustand=nachricht)
        self.eben_gelaufen(E_PO, "N-0")
        self.assertFalse(takt._eingang_gebuendelt(arbeit))
        self.eben_gelaufen(E_PO, nachricht)
        with kern.lesen() as db:
            self.assertFalse(takt._neue_sperre_im_eingang(db, arbeit))


class C_LebenderLauf(Gesperrt):
    def adhoc_offen(self, story):
        return self.adhoc(story)

    def arbeitet(self, story, lauf):
        self.still_seit(story, 60)
        lauf["start"] = kern.jetzt_iso()
        self.mit_laeufen(lauf)
        befund = self.befund(story)
        self.assertEqual((befund["zustand"], befund["klaerung"]), ("laeuft", ["L-9000"]))
        self.assertEqual(self.pruefung(story), [])
        self.assertEqual(self.eskaliert_an(story), [])

    def test_c_lauf_des_tandems_zum_impuls(self):
        story = self.gesperrt("gesperrt_impuls")
        self.arbeitet(story, self.lauf(E_PO))

    def test_c_lauf_an_der_adhoc_aufgabe(self):
        story = self.gesperrt("gesperrt_impuls")
        kennung = self.adhoc_offen(story)
        self.arbeitet(story, self.lauf(T_PO, story=kennung))

    def test_c_lauf_im_termin_zur_story(self):
        story = self.gesperrt("gesperrt_impuls")
        (termin,), = self.zeilen("SELECT id FROM termine WHERE story = ?", story)
        self.arbeitet(story, self.lauf(T_PO, gegenstand=f"sitzung:{termin}"))

    def test_c_negativ_fremde_laeufe_zaehlen_nicht(self):
        story = self.gesperrt("gesperrt_impuls")
        self.still_seit(story, 60)
        for lauf in (self.lauf(E_PO, ausloeser="takt.planung_einheit"), self.lauf(E_PO, ausloeser="hand.gruender"), self.lauf(T_PO), self.lauf(STAB),
                     self.lauf(E_PO, story="S-999"), self.lauf(E_PO, gegenstand="sitzung:T-999")):
            with self.subTest(lauf=lauf), mock.patch.object(launcher, "aktive_laeufe", lambda: [lauf]), \
                    mock.patch.object(launcher, "_launcher_lebt", lambda x: True):
                befund = self.befund(story)
                self.assertEqual((befund["zustand"], befund["klaerung"]), ("steht", []))

    def test_c_stirbt_der_lauf_zaehlt_die_zeit_neu(self):
        story = self.gesperrt("gesperrt_impuls")
        self.still_seit(story, 60)
        lauf = self.lauf(E_PO)
        with mock.patch.object(launcher, "aktive_laeufe", lambda: [lauf]), mock.patch.object(launcher, "_launcher_lebt", lambda x: True):
            self.assertEqual(self.pruefung(story), [])
        self.assertEqual(self.befund(story)["zustand"], "wartet", "eben erst gestorben")
        self.assertEqual(self.pruefung(story), [])
        self.assertEqual(self.eskaliert_an(story), [])
        with kern.transaktion() as db:
            db.execute("UPDATE takt_versuche SET zustand = ? WHERE schluessel = ?", (json.dumps({"bis": vor(11)}), is_alive.KLAERUNG + story))
        self.assertEqual(self.pruefung(story), [{"story": story, "reaktion": "eskaliert", "ziel": "E-PO"}])


class D_Eskalation(Gesperrt):
    def vor_zehn_minuten(self, grund):
        story = self.gesperrt(grund)
        self.still_seit(story, 9)
        self.assertEqual(self.befund(story)["zustand"], "wartet")
        self.assertEqual(self.pruefung(story), [])
        self.assertEqual(self.eskaliert_an(story), [])

    def erst_e_po_dann_stab(self, grund):
        story = self.gesperrt(grund)
        self.eskaliert_nach_zehn_minuten(story)
        for _ in range(is_alive.laden()["reaktionen"]["negativ_bis_eskalation"]):
            self.pruefung(story)
        with kern.im_kontext(kern.plattform_kontext(k3.TAKT)):
            eskalation.weiterstufen()
        self.assertEqual(self.eskaliert_an(story), [E_PO, STAB])

    def test_d_impuls_vor_zehn_minuten_nicht(self):
        self.vor_zehn_minuten("gesperrt_impuls")

    def test_d_konsequenz_vor_zehn_minuten_nicht(self):
        self.vor_zehn_minuten("gesperrt_konsequenz")

    def test_d_impuls_erst_e_po_dann_stab(self):
        self.erst_e_po_dann_stab("gesperrt_impuls")

    def test_d_konsequenz_erst_e_po_dann_stab(self):
        self.erst_e_po_dann_stab("gesperrt_konsequenz")

    def test_d_beginn_der_sperre_zaehlt(self):
        story = self.gesperrt("gesperrt_impuls")
        self.still_seit(story, 60)
        with kern.transaktion() as db:
            db.execute("UPDATE konsequenz_schritte SET ts = ? WHERE story = ?", (vor(1), story))
        self.assertEqual(self.befund(story)["zustand"], "wartet")

    def test_d_negativ_ohne_schalter_bleibt_es_bei_zwei_pruefungen(self):
        story = self.gesperrt("gesperrt_impuls")
        self.still_seit(story, 11)
        kern.konfiguration_pfad().unlink()
        with kern.transaktion() as db:  # ohne Sperre rechtfertigte der Termin des Impulses das Warten
            db.execute("DELETE FROM termine WHERE story = ?", (story,))
        self.assertFalse(self.befund(story)["gesperrt"])
        self.pruefung(story)
        self.assertEqual(self.eskaliert_an(story), [])
        self.pruefung(story)
        self.assertEqual(self.eskaliert_an(story), [T_PO])

    def test_d_unzustellbar_prueft_die_stufe_der_sperre(self):
        """Der Takt prüft vor Is-alive die Stufe, an die wirklich gesendet wird, schon bei der ersten Prüfung: E-PO, nicht T-PO."""
        story = self.gesperrt("gesperrt_impuls")
        self.still_seit(story, 11)
        gefragt = []

        def niemand(db, rolle, gegenstand, m):
            gefragt.append(rolle)
            raise kern.Verweigert("empfaenger_unbekannt", gegenstand=gegenstand)

        with mock.patch.object(eskalation, "empfaenger", niemand), kern.im_kontext(kern.plattform_kontext(k3.TAKT)):
            faelle = takt._is_alive_vorbereiten(kern.modell(), [], {})
        self.assertEqual((gefragt, [f["stufe"] for f in faelle]), (["E-PO"], ["E-PO"]))

    def test_d_negativ_fehlt_die_stufe_in_den_daten_wird_verweigert(self):
        daten = is_alive.laden()
        daten["eskalation"] = [z for z in daten["eskalation"] if z["ziel"] != "E-PO"]
        with self.assertRaises(kern.Verweigert) as r:
            is_alive_wecken.eskalationsziel(daten, "E-PO")
        self.assertEqual(r.exception.grund, "eskalationsziel_fehlt")


class E_Liegengeblieben(Gesperrt):
    def test_e_offene_adhoc_aufgabe_die_niemand_zieht(self):
        story = self.gesperrt("gesperrt_impuls")
        self.adhoc(story)
        self.eskaliert_nach_zehn_minuten(story)

    def test_e_offener_termin_ohne_lebenden_lauf(self):
        story = self.gesperrt("gesperrt_impuls")
        self.assertEqual(self.zeilen("SELECT status FROM termine WHERE story = ?", story), [("angefragt",)])
        self.eskaliert_nach_zehn_minuten(story)
