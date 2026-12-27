"""Z-39 B-k2, Impuls und Neuschnitt in der laufenden Planung. S-509 (N-5 Teil 3): Schnitt-Impuls nach dem ersten Ziehen, ohne Rückfall auf Entwurf."""
from unittest import mock

from hilfe import FirmaTest

import backlog
import freigabe
import kern
import planung

TEXT = dict(was="Was", fuer_wen="Wer", wozu="Wozu", konsequenz="Folge", qualitaet="Hoch")


class Basis(FirmaTest):
    ZIEHEN = True
    ERTEILT = "sparring"

    def setUp(self):
        super().setUp()
        self.story = self.story_bereit(freigeben=False)
        self.p = self.planung_von(self.story)["id"]
        self.feature = self.eintrag(self.story)["parent"]
        self.teams_fertig(self.p)
        with self.als("stabs-agent"):
            self.antrag = self.ok(freigabe.freigabe_anfragen("planung", "x", "w", "r", "b", "n", {"planung": self.p}))["id"]
        with self.als(None):  # Das Sparring erteilt (Standard): Nur dann käme eine Ablehnung bis zum Impuls (N14).
            self.ok(freigabe.erteilen(self.antrag, self.ERTEILT))
        if self.ZIEHEN:
            with self.als("a1-autor-1"):
                self.fence = self.ok(backlog.ziehen(self.story))["fence"]

    def eintrag(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone())

    def tabelle(self, name):
        with kern.lesen() as db:
            return kern.zeilen(db.execute(f"SELECT * FROM {name} ORDER BY rowid"))

    def arbeit(self):
        with kern.lesen() as db:
            return {(a[0], a[2]): a for a in planung.faellige_arbeit(db, kern.modell())}

    def impuls(self, art="schnitt", grund="Story zu groß", p=None):
        with self.als(None):
            return planung.impuls_mensch("gruender", p or self.p, grund, art)

    def einzige_gezogene_verwerfen(self):
        """Danach ist keine gezogene Story übrig; eine zweite, nie gezogene hält die Etappe offen."""
        self.story_bereit(self.feature)
        with self.als("a1-autor-1"):
            self.ok(backlog.zurueckgeben(self.story, "frei"))
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", self.story, "überholt"))
        with kern.lesen() as db:
            self.assertEqual((planung._gezogen(db, self.p), planung._je_gezogen(db, self.p), planung._planung(db, self.p)["status"]), (False, True, "freigegeben"))

    def unveraendert(self):
        return [self.tabelle(t) for t in ("eintraege", "planungen", "planung_fertig", "etappen_zeiten", "sprints", "zielfreigabe_b", "planung_impulse")]


class ImpulsNachDemZiehen(Basis):
    def test_schnitt_nach_dem_ziehen_ohne_rueckfall_auf_entwurf(self):
        vorher = self.unveraendert()
        daten = self.ok(self.impuls())
        self.assertEqual((daten["id"], daten["status"]), (self.p, "freigegeben"))
        nachher = self.unveraendert()
        self.assertEqual(nachher[:-1], vorher[:-1], "Planung, Ziele, Features, Stories, Marken und Zeiten bleiben")
        zeile = nachher[-1][-1]
        self.assertEqual((zeile["id"], zeile["art"], zeile["grund"], zeile["antrag"]), (daten["impuls"], "schnitt", "Story zu groß", None))
        self.assertTrue(self.letzter("planung.impuls")["daten"]["nach_start"])
        with self.als("a1-autor-1"):  # Die gezogene Story läuft weiter: Claim und Fence gelten.
            self.ok(backlog.bericht_abgeben(self.story, self.fence, "fertig", ["beleg.txt"]))

    def test_impuls_nach_dem_ersten_ziehen_verweigert(self):
        """Pflicht-Negativtest „Impuls nach dem ersten Ziehen“: Die Art ziele (auch ohne Angabe) und das Ablehnen der Planfreigabe bleiben zu."""
        vorher = self.unveraendert()
        self.nein(self.impuls("ziele"), "status_falsch")
        self.nein(self.impuls(None), "status_falsch")
        self.nein(self.impuls("anders"), "status_falsch")
        self.nein(self.impuls(grund=" "), "pflichtfeld_leer:grund")
        for art in ("ziele", "schnitt"):
            with self.als(None):
                self.nein(freigabe.ablehnen(self.antrag, "gruender", "doch nicht", art), "planung_laeuft_schon")
            with self.assertRaises(kern.Verweigert) as fehler, self.als(None), kern.transaktion() as db:
                planung.impuls(db, self.p, "Grund", "mensch:gruender", art)
            self.assertEqual(fehler.exception.grund, "planung_laeuft_schon")
        with self.assertRaises(kern.Verweigert) as fehler, self.als(None), kern.transaktion() as db:
            planung.impuls(db, self.p, "Grund", "mensch:gruender", "ziele", True)
        self.assertEqual(fehler.exception.grund, "planung_laeuft_schon")
        self.assertEqual(self.unveraendert(), vorher)

    def test_nur_der_mensch_und_nicht_auf_dem_weg_des_architekten(self):
        vorher = self.unveraendert()
        for agent in ("a1-po", "einheit-a-po", "stabs-agent"):
            with self.als(agent):
                self.nein(planung.impuls_mensch("gruender", self.p, "Grund", "schnitt"), "nur_mensch_im_eigenen_terminal")
        with mock.patch.object(kern, "architekt_auftrag", return_value={"art": "dauerauftrag", "id": "DA-1"}):
            self.nein(self.impuls(), "status_falsch")
        self.assertEqual(self.unveraendert(), vorher)

    def test_takt_weckt_bis_zur_antwort_und_umgesetzt_braucht_eine_aenderung(self):
        self.assertNotIn(("planung_nachplanen", f"{self.p}:A1"), self.arbeit())
        impuls = self.ok(self.impuls(grund="Zerlegen"))["impuls"]
        arbeit = self.arbeit()
        team, einheit = arbeit[("planung_nachplanen", f"{self.p}:A1")], arbeit[("planung_einheit", f"{self.p}:A")]
        self.assertEqual((team[1], einheit[1]), ("a1-po", "einheit-a-po"))
        for auftrag in (team[3], einheit[3]):
            self.assertIn(impuls, auftrag)
            self.assertIn("„Zerlegen“", auftrag)
            self.assertNotIn("_fertig", auftrag)
        with self.als("a1-autor-1"):
            self.nein(planung.impuls_beantworten(impuls, "umgesetzt", "Text"), "nur_e_po")
            # Fortschritt der Umsetzung ist keine Änderung am Plan.
            self.ok(backlog.bericht_abgeben(self.story, self.fence, "fertig", ["beleg.txt"]))
        with self.als("a1-po"):
            self.nein(planung.impuls_beantworten(impuls, "umgesetzt", "ohne Änderung"), "impuls_ohne_aenderung")
        with self.als("q1-po"):
            self.nein(planung.impuls_beantworten(impuls, "abgelehnt", "nicht meine Planung", "Q1"), "team_nicht_in_planung")
        with self.als("a1-autor-1"):
            neu = self.ok(backlog.eintrag_anlegen("story", parent=self.feature, **TEXT))["id"]
        self.assertIn(neu, self.arbeit()[("planung_nachplanen", f"{self.p}:A1")][3])
        with self.als("a1-po"):
            self.assertEqual(self.ok(planung.impuls_beantworten(impuls, "umgesetzt", f"Neu: {neu}"))["bezug"], "A1")
        with self.als("einheit-a-po"):
            self.nein(planung.impuls_beantworten(impuls, "umgesetzt", "ohne Änderung"), "impuls_ohne_aenderung")
            self.ok(planung.impuls_beantworten(impuls, "nicht_betroffen", "Die Features bleiben"))
        arbeit = self.arbeit()
        self.assertNotIn(("planung_einheit", f"{self.p}:A"), arbeit)
        self.assertNotIn(impuls, arbeit[("planung_nachplanen", f"{self.p}:A1")][3], "nur noch die nachgeplante Story")
        self.assertEqual({z["status"] for z in self.tabelle("planungen")}, {"freigegeben"})

    def test_nachplanung_bis_zum_ziehen(self):
        self.ok(self.impuls())
        neu = self.story_bereit(self.feature)
        self.assertEqual(self.planung_von(neu)["status"], "freigegeben")
        with self.als("a1-autor-2"):
            self.ok(backlog.ziehen(neu))


    def test_umgesetzt_braucht_auch_nach_dem_rueckweg_eine_aenderung(self):
        """Der Impuls nach dem Start bleibt offen, dann nimmt Gruender die Erteilung zurück: Sein Stand wird weiter gerechnet wie gespeichert."""
        alt = self.ok(self.impuls())["impuls"]
        self.einzige_gezogene_verwerfen()
        with self.als(None):
            neu = self.ok(freigabe.ablehnen(self.antrag, "gruender", "doch nicht", "schnitt"))["impuls"]
        self.assertEqual(self.planung_von(self.feature)["status"], "einheiten")
        with self.als("einheit-a-po"):
            for kennung in (alt, neu):
                self.nein(planung.impuls_beantworten(kennung, "umgesetzt", "ohne Änderung"), "impuls_ohne_aenderung")
            self.ok(planung.impuls_beantworten(alt, "abgelehnt", "Die Features bleiben"))
        with self.als("einheit-a-po"):
            self.ok(backlog.eintrag_anlegen("feature", "Neu", "Nutzer", "Nutzen", "Lücke", "hoch", parent=self.eintrag(self.feature)["parent"], etappe="1", teams=["A1"]))
            for kennung in (alt, neu):
                self.ok(planung.impuls_beantworten(kennung, "umgesetzt", "Neues Feature"))

    def test_vorgemerktes_weckt_auch_der_impuls_nicht(self):
        self.ok(self.impuls())
        paare = {("planung_nachplanen", f"{self.p}:A1"), ("planung_einheit", f"{self.p}:A")}
        self.assertLessEqual(paare, set(self.arbeit()))
        with kern.transaktion() as db:
            db.execute("INSERT INTO verwerfungen_vorgemerkt (id, eintrag, grund, mensch, run, agent, status, ts) VALUES ('VV-90', ?, 'g', 'gruender', '', 'a1-autor-1', "
                       "'offen', ?)", (self.feature, kern.jetzt_iso()))
        self.assertFalse(paare & set(self.arbeit()))
        with kern.transaktion() as db:
            db.execute("UPDATE verwerfungen_vorgemerkt SET status = 'abgebrochen' WHERE id = 'VV-90'")
        self.assertLessEqual(paare, set(self.arbeit()))


class ImpulsNachErteilungDurchGruender(Basis):
    ERTEILT = "gruender"

    def test_schnitt_geht_auch_wenn_die_einzige_gezogene_verworfen_ist(self):
        """G-10: Das Ablehnen bleibt Gruenders eigener Erteilung verschlossen; der Schnitt-Impuls ist dann der einzige Weg und bleibt offen."""
        self.einzige_gezogene_verwerfen()
        vorher = self.unveraendert()
        with self.als(None):
            self.nein(freigabe.ablehnen(self.antrag, "gruender", "doch nicht", "schnitt"), "bereits_entschieden")
            self.nein(freigabe.ablehnen(self.antrag, "sparring", "doch nicht", "schnitt"), "gruender_hat_entschieden")
        self.nein(self.impuls("ziele"), "status_falsch")
        self.assertEqual(self.unveraendert(), vorher)
        daten = self.ok(self.impuls())
        self.assertEqual(daten["status"], "freigegeben")
        self.assertEqual(self.unveraendert()[:-1], vorher[:-1])
        self.assertTrue(self.letzter("planung.impuls")["daten"]["nach_start"])


class ImpulsVorDemZiehen(Basis):
    ZIEHEN = False

    def test_ohne_gezogene_story_bleibt_der_weg_wie_bisher(self):
        """Freigegeben, aber nichts gezogen: Der Mensch lehnt die Planfreigabe ab; ein Impuls bleibt status_falsch."""
        vorher = self.unveraendert()
        self.nein(self.impuls(), "status_falsch")
        self.assertEqual(self.unveraendert(), vorher)


if __name__ == "__main__":
    import unittest
    unittest.main()
