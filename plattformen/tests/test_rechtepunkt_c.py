"""OPL-214 (S-1170, ADR 2026-12-21-123): Kriterienänderungen an Features und Zielen (Zeile E16-03, Spezifikation Rechtepunkte, Abschnitt C).

Je Regel ein positiver und ein negativer Fall:
(1) Feature-Kriterium: Erteilen unter Vollmacht nur nach Zustimmung des E-PO (REFUSED `epo_zustimmung_fehlt`, mit Zustimmung DECIDED);
(2) Ziel-Kriterium: Erteilen nur mit Chat-Klausel, die die Antragskennung nennt (DECIDED), ohne Kennung oder unter bloßer Vollmacht REFUSED `nur_gruender_terminal`;
(3) der E-PO stimmt einem Feature-Kriterium seiner Einheit zu (DECIDED statt `liegt_bei_gruender`);
(4) die Antwort beim Anlegen eines Kriterienantrags nennt `erteilbar_durch`.
Die Ausnahmen und der Beleg der Vollmacht (`vollmacht.freigabe_pruefen`) prüfen test_vollmacht*.py; hier steht sie neutral."""
from unittest import mock

import test_s691_kriterien_k6 as k6
from test_handlung_weg import architekt

import backlog
import freigabe
import handlung_weg
import kern
import vollmacht

SITZUNG = "session_opl214"


def chat(klausel):
    return {**architekt("chat"), "auftrag": {"art": "chat", "sitzung": SITZUNG, "zeit": kern.jetzt_iso(), "klausel": klausel, "sha256": "a" * 64}}


VOLLMACHT = {**architekt("vollmacht"), "auftrag": {"art": "vollmacht", "fassung": "f" * 64, "grund": "Probe OPL-214"}}


class Rechtepunkt(k6.Aufbau):
    def feature_antrag(self):
        with self.als("einheit-a-po"):
            return self.ok(backlog.kriterium_aendern_beantragen(self.feature, self.f1, k6.SCHAERFEN, "urteil", "schärfer"))

    def ziel_antrag(self):
        with self.als("stabs-agent"):
            return self.ok(backlog.kriterium_aendern_beantragen(self.ziel, "k1", "Umsatz > 0, je Monat", "zahl", "schärfer"))

    def erteilen_als(self, kontext, kennung):
        with mock.patch.object(vollmacht, "freigabe_pruefen"), kern.im_kontext(kontext):
            return freigabe.erteilen(kennung, "gruender")

    def freigabe_status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM freigaben WHERE id = ?", (kennung,)).fetchone()["status"]

    def unveraendert(self, kennung, eintrag, schluessel):
        self.assertEqual((self.freigabe_status(kennung), self.version(eintrag, schluessel)), ("offen", 1))

    # (1) Feature-Kriterium unter Vollmacht
    def test_1_negativ_feature_unter_vollmacht_ohne_zustimmung(self):
        oben = self.feature_antrag()
        antwort = self.nein(self.erteilen_als(VOLLMACHT, oben["freigabe"]), "epo_zustimmung_fehlt")
        self.assertEqual((antwort["daten"]["antrag"], antwort["daten"]["ebene"]), (oben["id"], "feature"))
        self.unveraendert(oben["freigabe"], self.feature, self.f1)

    def test_1_positiv_feature_unter_vollmacht_mit_zustimmung(self):
        oben = self.feature_antrag()
        self.ok(self.zustimmen(oben["id"]))
        self.ok(self.erteilen_als(VOLLMACHT, oben["freigabe"]))
        self.assertEqual((self.freigabe_status(oben["freigabe"]), self.version(self.feature, self.f1)), ("erteilt", 2))
        self.assertEqual(self.letzter("freigabe.erteilen")["daten"]["art"], "kriterium")

    def test_1_feature_mit_chat_klausel_bleibt_bei_gruender(self):
        oben = self.feature_antrag()
        self.ok(self.zustimmen(oben["id"]))
        self.nein(self.erteilen_als(chat(f"Erteile {oben['id']}."), oben["freigabe"]), "nur_gruender_terminal")
        self.unveraendert(oben["freigabe"], self.feature, self.f1)

    def test_1_feature_im_terminal_wie_bisher(self):
        oben = self.feature_antrag()
        with self.als(None):
            self.ok(freigabe.erteilen(oben["freigabe"], "gruender"))
        self.assertEqual(self.version(self.feature, self.f1), 2)

    # (2) Ziel-Kriterium nur mit Chat-Klausel mit Antragskennung
    def test_2_positiv_ziel_mit_chat_klausel_mit_antragskennung(self):
        oben = self.ziel_antrag()
        self.ok(self.erteilen_als(chat(f"Ja, erteile {oben['id']} für das Ziel."), oben["freigabe"]))
        self.assertEqual((self.freigabe_status(oben["freigabe"]), self.version(self.ziel, "k1")), ("erteilt", 2))

    def test_2_negativ_ziel_chat_klausel_ohne_kennung(self):
        oben = self.ziel_antrag()
        antwort = self.nein(self.erteilen_als(chat("Ja, erteile das Kriterium."), oben["freigabe"]), "nur_gruender_terminal")
        self.assertEqual((antwort["daten"]["ebene"], antwort["daten"]["weg"]), ("ziel", "chat"))
        self.unveraendert(oben["freigabe"], self.ziel, "k1")

    def test_2_negativ_ziel_klausel_mit_anderer_kennung(self):
        oben = self.ziel_antrag()
        andere = oben["id"] + "9"  # eine längere Kennung enthält die Kennung nicht „wörtlich“
        self.nein(self.erteilen_als(chat(f"Erteile {andere}."), oben["freigabe"]), "nur_gruender_terminal")
        self.unveraendert(oben["freigabe"], self.ziel, "k1")

    def test_2_negativ_ziel_unter_bloszer_vollmacht(self):
        oben = self.ziel_antrag()
        self.nein(self.erteilen_als(VOLLMACHT, oben["freigabe"]), "nur_gruender_terminal")
        self.unveraendert(oben["freigabe"], self.ziel, "k1")

    def test_2_negativ_ziel_mit_dauerauftrag(self):
        oben = self.ziel_antrag()
        auftrag = {**architekt("dauerauftrag"), "auftrag": {"art": "dauerauftrag", "id": "DA-1", "klausel": oben["id"]}}
        self.nein(self.erteilen_als(auftrag, oben["freigabe"]), "ausserhalb_dauerauftrag")  # der Dauerauftrag deckt freigabe.erteilen nie; er scheitert vor der Ebenenprüfung
        self.unveraendert(oben["freigabe"], self.ziel, "k1")

    def test_2_ziel_im_terminal_wie_bisher(self):
        oben = self.ziel_antrag()
        with self.als(None):
            self.ok(freigabe.erteilen(oben["freigabe"], "gruender"))
        self.assertEqual(self.version(self.ziel, "k1"), 2)

    # (3) Zustimmung des E-PO
    def test_3_positiv_epo_stimmt_feature_kriterium_zu(self):
        oben = self.feature_antrag()
        antwort = self.ok(self.zustimmen(oben["id"]))
        self.assertEqual((antwort["rolle"], antwort["status"], antwort["wartet_auf"], antwort["freigabe"]), ("e_po", "offen", ["erteilung"], oben["freigabe"]))
        self.assertEqual(self.letzter("backlog.kriterium_zustimmen")["daten"]["rolle"], "e_po")
        self.nein(self.zustimmen(oben["id"]), "bereits_zugestimmt")
        self.assertEqual(self.version(self.feature, self.f1), 1, "die Zustimmung allein fügt nichts ein")

    def test_3_negativ_andere_rollen_und_ziel(self):
        oben = self.feature_antrag()
        self.nein(self.zustimmen(oben["id"], "einheit-q-po"), "nur_e_po_oder_pruefzelle")  # E-PO einer fremden Einheit
        self.nein(self.zustimmen(oben["id"], "qs-pruefer-1"), "liegt_bei_gruender")
        ziel = self.ziel_antrag()
        self.nein(self.zustimmen(ziel["id"], "stabs-agent"), "nur_e_po_oder_pruefzelle")
        self.nein(self.zustimmen(ziel["id"], "qs-pruefer-1"), "liegt_bei_gruender")

    # (4) erteilbar_durch
    def test_4_antwort_nennt_erteilbar_durch(self):
        self.assertEqual(self.feature_antrag()["erteilbar_durch"], ["gruender", "architekt_vollmacht_nach_epo_zustimmung"])
        self.assertEqual(self.ziel_antrag()["erteilbar_durch"], ["gruender", "architekt_chat_klausel_mit_antragskennung"])
        self.assertEqual(self.beantragt()["erteilbar_durch"], ["e_po", "pruefzelle"])
        self.assertNotIn("erteilbar_durch", [k for e in self.kette() if e["art"] == "backlog.kriterium_aendern_beantragen" for k in e["daten"]])

    def test_zeile_e16_03_bleibt(self):
        zeile = handlung_weg.ZEILEN["E16-03"]
        self.assertEqual((zeile["bindung"], zeile["arten"]), (handlung_weg.ARCHITEKTENWEG, ("kriterium", "aktion")))

    def test_antragskennung_wortlich(self):
        self.assertTrue(backlog._antragskennung_in("Erteile KA-1.", "KA-1"))
        self.assertFalse(backlog._antragskennung_in("Erteile KA-12.", "KA-1"))
        self.assertFalse(backlog._antragskennung_in("Erteile XKA-1.", "KA-1"))
        self.assertFalse(backlog._antragskennung_in("", "KA-1"))
        self.assertFalse(backlog._antragskennung_in("KA-1", ""))
