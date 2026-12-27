from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest

import backlog
import bus
import controlling
import freigabe
import kern
import rahmen
import vorgaben

TEXTE = dict(was="Was", warum="Warum", risiko="R1", rollback="Zurück", nachweis="Beleg")


class Anfrage(FirmaTest):
    def test_aktion_von_jedem(self):
        with self.als("a1-autor-1"):
            daten = self.ok(freigabe.freigabe_anfragen("aktion", **TEXTE))
            self.assertEqual(daten["status"], "offen")
            self.assertEqual(self.ok(freigabe.freigabe_status(daten["id"]))["von"], "a1-autor-1")
            self.assertEqual(len(self.ok(freigabe.freigaben_liste())["freigaben"]), 1)
            self.nein(freigabe.freigabe_status("A-99"), "freigabe_unbekannt")
        self.assertEqual(self.letzter("freigabe.freigabe_anfragen")["daten"]["art"], "aktion")

    def test_alle_textfelder_pflicht(self):
        for feld in TEXTE:
            self.nein(freigabe.freigabe_anfragen("aktion", **{**TEXTE, feld: " "}), f"pflichtfeld_leer:{feld}")
        self.nein(freigabe.freigabe_anfragen("laune", **TEXTE), "art_ungueltig")

    def test_antragsrecht(self):
        with self.als("a1-autor-1"):
            for art in ("ziel", "rahmen", "budget", "kosten", "regel"):
                self.nein(freigabe.freigabe_anfragen(art, **TEXTE), "anfrage_nicht_erlaubt")
        with self.als("einheit-a-teamcoach"):
            self.nein(freigabe.freigabe_anfragen("budget", gegenstand={"ebene": "einheit", "id": "A", "topf": "betrieb", "betrag": 1}, **TEXTE), "anfrage_nicht_erlaubt")
        with self.als("fremd"):
            self.nein(freigabe.freigabe_anfragen("aktion", **TEXTE), "unbekannte_identitaet")
            self.nein(freigabe.freigaben_liste(), "unbekannte_identitaet")

    def test_gegenstand_wird_vorab_geprueft(self):
        self.nein(freigabe.freigabe_anfragen("ziel", gegenstand={"eintrag": "Z-99"}, **TEXTE), "eintrag_unbekannt")
        self.nein(freigabe.freigabe_anfragen("budget", gegenstand={"ebene": "einheit", "id": "X", "topf": "betrieb", "betrag": 1}, **TEXTE), "einheit_unbekannt")
        self.nein(freigabe.freigabe_anfragen("budget", gegenstand={"ebene": "einheit", "id": "A", "topf": "betrieb", "betrag": -1}, **TEXTE), "betrag_ungueltig")
        self.nein(freigabe.freigabe_anfragen("kosten", gegenstand={"posten": "P", "art": "seltsam", "jahreswert": 1}, **TEXTE), "kostenart_ungueltig")
        self.nein(freigabe.freigabe_anfragen("kosten", gegenstand={"eur_je_usd": 0}, **TEXTE), "kurs_ungueltig")
        self.nein(freigabe.freigabe_anfragen("regel", gegenstand={"regel": "R"}, **TEXTE), "pflichtfeld_leer:gilt_fuer")
        self.nein(freigabe.freigabe_anfragen("rahmen", gegenstand={"verben": [{"id": "x"}]}, **TEXTE), "verb_ohne_grenze")
        self.nein(freigabe.freigabe_anfragen("aktion", gegenstand={"wirkung": "restrict_aufheben", "einschraenkung": "EG-9"}, **TEXTE), "einschraenkung_unbekannt")

    def test_budget_po_nur_eigene_einheit(self):
        with self.als("einheit-a-po"):
            self.ok(freigabe.freigabe_anfragen("budget", gegenstand={"ebene": "einheit", "id": "A", "topf": "betrieb", "betrag": 1}, **TEXTE))
            self.nein(freigabe.freigabe_anfragen("budget", gegenstand={"ebene": "einheit", "id": "Q", "topf": "betrieb", "betrag": 1}, **TEXTE), "ausserhalb_einheit")
            self.nein(freigabe.freigabe_anfragen("budget", gegenstand={"ebene": "unternehmen", "id": "", "topf": "betrieb", "betrag": 1}, **TEXTE), "ausserhalb_einheit")

    def test_dedupe(self):
        kennung = self.ok(freigabe.freigabe_anfragen("aktion", gegenstand={"x": 1}, **TEXTE))["id"]
        antwort = self.nein(freigabe.freigabe_anfragen("aktion", gegenstand={"x": 1}, **TEXTE), "duplikat")
        self.assertEqual(antwort["daten"]["freigabe_id"], kennung)
        self.ok(freigabe.freigabe_anfragen("aktion", gegenstand={"x": 2}, **TEXTE))

    def test_art_architekt(self):
        """Eintrag 052: Den Auftrag an den Architekten stellt nur der Stab zur Freigabe; erteilen darf nur Gruender (nur_gruender), ablehnen auch das Sparring."""
        gegenstand = {"auftrag": "Team O2 gründen", "strukturen": ["O", "O2"]}
        for agent in ("unternehmensarchitekt", "einheit-a-po", "einheit-a-teamcoach", "a1-autor-1"):
            with self.als(agent):
                self.nein(freigabe.freigabe_anfragen("architekt", gegenstand=gegenstand, **TEXTE), "anfrage_nicht_erlaubt")
        self.nein(freigabe.freigabe_anfragen("architekt", gegenstand={}, **TEXTE), "pflichtfeld_leer:auftrag")
        self.nein(freigabe.freigabe_anfragen("architekt", gegenstand={"auftrag": " "}, **TEXTE), "pflichtfeld_leer:auftrag")
        for strukturen in (["o-1"], "O2", [2], ["O123"], ["o2"]):
            with self.subTest(strukturen=strukturen):
                self.nein(freigabe.freigabe_anfragen("architekt", gegenstand={"auftrag": "x", "strukturen": strukturen}, **TEXTE), "strukturen_ungueltig")
        eins = self.ok(freigabe.freigabe_anfragen("architekt", gegenstand=gegenstand, **TEXTE))["id"]
        zwei = self.ok(freigabe.freigabe_anfragen("architekt", gegenstand={"auftrag": "Analyse"}, **TEXTE))["id"]
        with self.als(None):
            self.nein(freigabe.erteilen(eins, "sparring"), "nur_gruender")
            self.assertEqual(self.ok(freigabe.erteilen(eins, "gruender"))["status"], "erteilt")
            self.ok(freigabe.ablehnen(zwei, "sparring", "später"))
            self.nein(freigabe.erteilen(zwei, "sparring"), "nur_gruender")
            self.ok(freigabe.erteilen(zwei, "gruender"))  # N14: Gruender nach dem Sparring
        self.assertIn("architekt {auftrag, strukturen optional} (nur Stab, erteilen nur Gruender)", freigabe.freigabe_anfragen.werkzeug["description"])
        self.assertNotIn("organisation", freigabe.freigabe_anfragen.werkzeug["description"])

    def test_antrag_einfuegen_wie_vorher(self):
        """Der Helfer für `zustimmen` (Eintrag 052) ändert das Verhalten von `freigabe_anfragen` nicht: Duplikat wie bisher, ohne eigenen Nachweis."""
        kennung = self.ok(freigabe.freigabe_anfragen("aktion", gegenstand={"x": 1}, **TEXTE))["id"]
        vorher = len(self.kette())
        with kern.transaktion() as db:
            antwort = freigabe.antrag_einfuegen(db, "aktion", {"x": 2}, "Was", "Warum", "R1", "Zurück", "Beleg", "stabs-agent")
        self.assertEqual(len(self.kette()), vorher)
        self.assertEqual(self.ok(freigabe.freigabe_status(antwort))["status"], "offen")
        self.nein(freigabe.freigabe_anfragen("aktion", gegenstand={"x": 2}, **TEXTE), "duplikat")
        self.assertEqual(self.nein(freigabe.freigabe_anfragen("aktion", gegenstand={"x": 1}, **TEXTE), "duplikat")["daten"]["freigabe_id"], kennung)

    def test_schweigen_ist_keine_zustimmung(self):
        kennung = self.ok(freigabe.freigabe_anfragen("rahmen", **TEXTE))["id"]
        in_zehn_jahren = kern.jetzt() + timedelta(days=3650)
        with mock.patch.object(kern, "jetzt", lambda: in_zehn_jahren):
            self.assertEqual(self.ok(freigabe.freigabe_status(kennung))["status"], "offen")
            self.nein(rahmen.verb("inform", "G-1", "Grund"), "rahmen_nicht_festgelegt")
        self.assertNotIn("frist", self.ok(freigabe.freigabe_status(kennung)))


class Entscheiden(FirmaTest):
    def _anfrage(self):
        return self.ok(freigabe.freigabe_anfragen("aktion", **TEXTE))["id"]

    def test_nur_mensch_im_eigenen_terminal(self):
        kennung = self._anfrage()
        self.nein(freigabe.erteilen(kennung, "gruender"), "nur_mensch_im_eigenen_terminal")
        self.nein(freigabe.ablehnen(kennung, "gruender"), "nur_mensch_im_eigenen_terminal")
        with self.als(None):
            self.nein(freigabe.erteilen(kennung, "stabs-agent"), "kein_mensch")
            with mock.patch.dict("os.environ", {"CLAUDECODE": "1"}):
                self.nein(freigabe.erteilen(kennung, "gruender"), "nur_mensch_im_eigenen_terminal")
        self.nein(freigabe.erteilen(kennung, "gruender"), "nur_mensch_im_eigenen_terminal")
        verweigert = self.letzter("freigabe.erteilen")
        # 0.14.0 (Baustein 2): Bis 0.13.0 stand der Versuch eines Agenten unter dem behaupteten `mensch:gruender`. Der Akteur kommt jetzt aus dem Kontext,
        # der behauptete Mensch steht nur in `daten.behauptet`.
        self.assertEqual((verweigert["ergebnis"], verweigert["agent"], verweigert["art_akteur"], verweigert["daten"].get("behauptet")), ("REFUSED", "stabs-agent", "agent", "gruender"))
        self.assertEqual(self.ok(freigabe.freigabe_status(kennung))["status"], "offen")

    def test_kein_werkzeug_entscheidet(self):
        self.assertEqual({f.werkzeug["name"] for f in freigabe.WERKZEUGE}, {"freigabe_anfragen", "freigabe_status", "freigaben_liste"})
        self.assertFalse(hasattr(freigabe.erteilen, "werkzeug"))
        self.assertFalse(hasattr(freigabe.ablehnen, "werkzeug"))

    def test_erteilen_schreibt_kette_und_meldet(self):
        kennung = self._anfrage()
        with self.als(None):
            self.ok(freigabe.erteilen(kennung, "sparring"))
            self.assertEqual(self.letzter()["agent"], "mensch:sparring")
            self.nein(freigabe.erteilen("A-99", "gruender"), "freigabe_unbekannt")
            self.assertEqual(self.ok(freigabe.liste_mensch("erteilt"))["freigaben"][0]["mensch"], "sparring")
        self.assertEqual(self.letzter()["art"], "freigabe.erteilen")
        with self.als("stabs-agent"):
            nachricht = self.ok(bus.eingang())["nachrichten"][0]
        self.assertEqual((nachricht["von"], nachricht["vorgang"]), ("mensch:sparring", kennung))

    def test_einmal_entschieden_gilt(self):
        kennung = self._anfrage()
        with self.als(None):
            self.ok(freigabe.erteilen(kennung, "gruender"))
            self.nein(freigabe.erteilen(kennung, "gruender"), "bereits_entschieden")
            self.nein(freigabe.erteilen(kennung, "sparring"), "bereits_entschieden")
            self.nein(freigabe.ablehnen(kennung, "gruender"), "bereits_entschieden")

    def test_n14_gruender_zaehlt(self):
        erste = self._anfrage()
        zweite = self.ok(freigabe.freigabe_anfragen("aktion", gegenstand={"n": 2}, **TEXTE))["id"]
        dritte = self.ok(freigabe.freigabe_anfragen("aktion", gegenstand={"n": 3}, **TEXTE))["id"]
        with self.als(None):
            self.ok(freigabe.ablehnen(erste, "gruender"))
            self.nein(freigabe.erteilen(erste, "sparring"), "gruender_hat_entschieden")
            self.ok(freigabe.erteilen(zweite, "gruender"))
            self.nein(freigabe.ablehnen(zweite, "sparring"), "gruender_hat_entschieden")
            self.ok(freigabe.ablehnen(dritte, "sparring"))
            self.nein(freigabe.erteilen(dritte, "sparring"), "bereits_entschieden")
            self.ok(freigabe.erteilen(dritte, "gruender"))


class Wirkung(FirmaTest):
    def _erteilen(self, kennung, mensch="gruender"):
        with self.als(None):
            return self.ok(freigabe.erteilen(kennung, mensch))

    def _ablehnen(self, kennung, mensch="gruender"):
        with self.als(None):
            return self.ok(freigabe.ablehnen(kennung, mensch, "nein"))

    def _ziel_entwurf(self, kriterium=True):
        kennung = self.ok(backlog.eintrag_anlegen("ziel", "W", "F", "Z", "K", "Q"))["id"]
        if kriterium:
            self.ok(backlog.kriterium_setzen(kennung, "z1", "Umsatz > 0", "zahl"))
        return kennung

    def test_ziel_erst_nach_freigabe_gueltig(self):
        ziel = self._ziel_entwurf()
        kennung = self.ok(freigabe.freigabe_anfragen("ziel", gegenstand={"eintrag": ziel}, **TEXTE))["id"]
        with self.als("einheit-a-po"):
            self.nein(backlog.eintrag_anlegen("feature", "W", "F", "Z", "K", "Q", parent=ziel), "parent_nicht_gueltig")
        self._erteilen(kennung)
        self.assertEqual(self.ok(backlog.lesen(ziel))["status"], "bereit")
        self.planung_offen()
        with self.als("einheit-a-po"):
            self.ok(backlog.eintrag_anlegen("feature", "W", "F", "Z", "K", "Q", parent=ziel, etappe="1", teams=["A1"]))
        self.nein(backlog.kriterium_setzen(ziel, "z2", "x", "zahl"), "kriterien_gesperrt")

    def test_ziel_ohne_kriterien_nicht_anfragbar(self):
        ziel = self._ziel_entwurf(kriterium=False)
        self.nein(freigabe.freigabe_anfragen("ziel", gegenstand={"eintrag": ziel}, **TEXTE), "ohne_kriterien")
        self.nein(freigabe.freigabe_anfragen("ziel", gegenstand={"eintrag": self.feature_bereit()}, **TEXTE), "kein_ziel")

    def test_ziel_aendert_sich_nicht_waehrend_der_mensch_entscheidet(self):
        ziel = self._ziel_entwurf()
        kennung = self.ok(freigabe.freigabe_anfragen("ziel", gegenstand={"eintrag": ziel}, **TEXTE))["id"]
        self.nein(backlog.kriterium_setzen(ziel, "z1", "viel weniger", "zahl"), "ziel_liegt_zur_freigabe")
        self._ablehnen(kennung)
        self.ok(backlog.kriterium_setzen(ziel, "z1", "anders", "zahl"))

    def test_ablehnung_laesst_ziel_im_entwurf(self):
        ziel = self._ziel_entwurf()
        kennung = self.ok(freigabe.freigabe_anfragen("ziel", gegenstand={"eintrag": ziel}, **TEXTE))["id"]
        self._ablehnen(kennung)
        self.assertEqual(self.ok(backlog.lesen(ziel))["status"], "entwurf")

    def test_gruender_nimmt_ziel_des_sparrings_zurueck(self):
        ziel = self._ziel_entwurf()
        kennung = self.ok(freigabe.freigabe_anfragen("ziel", gegenstand={"eintrag": ziel}, **TEXTE))["id"]
        self._erteilen(kennung, "sparring")
        self.assertEqual(self.ok(backlog.lesen(ziel))["status"], "bereit")
        self.assertTrue(self._ablehnen(kennung)["zurueckgenommen"])
        self.assertEqual(self.ok(backlog.lesen(ziel))["status"], "entwurf")

    def test_gruender_setzt_ablehnung_des_sparrings_ausser_kraft(self):
        ziel = self._ziel_entwurf()
        kennung = self.ok(freigabe.freigabe_anfragen("ziel", gegenstand={"eintrag": ziel}, **TEXTE))["id"]
        self._ablehnen(kennung, "sparring")
        self._erteilen(kennung, "gruender")
        self.assertEqual(self.ok(backlog.lesen(ziel))["status"], "bereit")

    def test_rahmen_macht_verben_moeglich(self):
        self.nein(rahmen.verb("inform", "G-1", "Grund"), "rahmen_nicht_festgelegt")
        kennung = self.ok(freigabe.freigabe_anfragen("rahmen", **TEXTE))["id"]
        self._erteilen(kennung)
        self.ok(rahmen.verb("inform", "G-1", "Grund"))
        stand = self.ok(rahmen.rahmen_lesen())
        self.assertEqual((stand["status"], stand["festgelegt_von"]), ("festgelegt", "mensch:gruender"))

    def test_rahmen_rueckname_und_neue_verben(self):
        verben = [{"id": "inform", "wirkung": "w", "grenze": "immer"}]
        kennung = self.ok(freigabe.freigabe_anfragen("rahmen", gegenstand={"verben": verben}, **TEXTE))["id"]
        self._erteilen(kennung, "sparring")
        verben_nachher = self.ok(rahmen.rahmen_lesen())["verben"]
        self.assertEqual(len(verben_nachher), 12, "Eine Änderung nimmt die übrigen Verben nicht weg")
        self.assertEqual(next(v for v in verben_nachher if v["id"] == "inform")["grenze"], "immer")
        self._ablehnen(kennung)
        stand = self.ok(rahmen.rahmen_lesen())
        self.assertEqual((stand["status"], len(stand["verben"])), ("vorschlag", 12))
        self.nein(rahmen.verb("inform", "G-1", "Grund"), "rahmen_nicht_festgelegt")

    def test_budget(self):
        gegenstand = {"ebene": "einheit", "id": "A", "topf": "betrieb", "betrag": 100}
        kennung = self.ok(freigabe.freigabe_anfragen("budget", gegenstand=gegenstand, **TEXTE))["id"]
        self.assertEqual(controlling.rest_im_topf("A", "betrieb")["plan_eur"], None)
        self._erteilen(kennung, "sparring")
        self.assertEqual(controlling.rest_im_topf("A", "betrieb")["plan_eur"], 100)
        self._ablehnen(kennung)
        self.assertEqual(controlling.rest_im_topf("A", "betrieb")["plan_eur"], None)

    def test_budget_ruecknahme_stellt_alten_wert_her(self):
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 50))
        kennung = self.ok(freigabe.freigabe_anfragen("budget", gegenstand={"ebene": "einheit", "id": "A", "topf": "betrieb", "betrag": 100}, **TEXTE))["id"]
        self._erteilen(kennung, "sparring")
        self._ablehnen(kennung)
        self.assertEqual(controlling.rest_im_topf("A", "betrieb")["plan_eur"], 50)

    def test_zielbudget_freigabe_und_ruecknahme_je_planung(self):
        """0.13.0, Block 7b: Ein Zielbudget aus einer Freigabe gilt für die Planung des Ziels; die Rücknahme trifft dieselbe Planung."""
        ziel = self.ziel_bereit()
        p = self.planung_offen()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "ziel", ziel, "betrieb", 50))
        kennung = self.ok(freigabe.freigabe_anfragen("budget", gegenstand={"ebene": "ziel", "id": ziel, "topf": "betrieb", "betrag": 100}, **TEXTE))["id"]
        import cli  # Was Gruender im Dialog `./firma freigabe` sieht
        zeile = next(z for z in self.ok(freigabe.liste_mensch())["freigaben"] if z["id"] == kennung)
        self.assertIn(f"  Gilt für: {p} des Ziels {ziel}", cli._freigabe_zeile(zeile))
        self._erteilen(kennung, "sparring")
        with kern.lesen() as db:
            self.assertEqual(controlling.zielbudget_eur(db, ziel, p, "betrieb"), 100)
        self._ablehnen(kennung)
        with kern.lesen() as db:
            self.assertEqual((controlling.zielbudget_eur(db, ziel, p, "betrieb"), controlling.zielbudget_eur(db, ziel, "", "betrieb")), (50, None))

    def test_kosten(self):
        kennung = self.ok(freigabe.freigabe_anfragen("kosten", gegenstand={"posten": "Domains", "art": "fix", "jahreswert": 730}, **TEXTE))["id"]
        self._erteilen(kennung, "sparring")
        self.assertEqual(self.ok(controlling.umlage())["jahreskosten_eur"], 730)
        self._ablehnen(kennung)
        self.assertEqual(self.ok(controlling.umlage())["jahreskosten_eur"], 0)

    def test_kosten_ruecknahme_stellt_alten_wert_her(self):
        with self.als(None):
            self.ok(controlling.kosten_setzen_mensch("gruender", "Domains", "fix", 100))
        kennung = self.ok(freigabe.freigabe_anfragen("kosten", gegenstand={"posten": "Domains", "art": "variabel", "jahreswert": 730}, **TEXTE))["id"]
        self._erteilen(kennung, "sparring")
        self._ablehnen(kennung)
        posten = self.ok(controlling.umlage())["posten"][0]
        self.assertEqual((posten["art"], posten["jahreswert_eur"]), ("fix", 100))

    def test_kurs(self):
        kennung = self.ok(freigabe.freigabe_anfragen("kosten", gegenstand={"eur_je_usd": 0.8}, **TEXTE))["id"]
        self._erteilen(kennung, "sparring")
        self.assertEqual(kern.konfiguration()["eur_je_usd"], 0.8)
        self._ablehnen(kennung)
        self.assertEqual(kern.konfiguration()["eur_je_usd"], 0.92)

    def test_regel_wird_vorgabe(self):
        with self.als("einheit-a-po"):
            kennung = self.ok(freigabe.freigabe_anfragen("regel", gegenstand={"regel": "Kein Freitag-Deploy", "gilt_fuer": "A"}, **TEXTE))["id"]
        self.assertEqual(self.ok(vorgaben.vorgaben_suchen("Freitag-Deploy"))["treffer"], [])
        self._erteilen(kennung, "sparring")
        treffer = self.ok(vorgaben.vorgaben_suchen("Freitag-Deploy"))["treffer"]
        self.assertEqual(len(treffer), 1)
        text = self.ok(vorgaben.vorgabe_lesen(treffer[0]["id"]))["text"]
        self.assertIn("Festgelegt von: mensch:sparring", text)
        self._ablehnen(kennung)
        self.assertEqual(self.ok(vorgaben.vorgaben_suchen("Freitag-Deploy"))["treffer"], [])

    def test_restrict_nur_ueber_freigabe_aufheben(self):
        rahmen.festlegen("mensch:gruender")
        einschraenkung = self.ok(rahmen.verb("restrict", "A1", "Grund"))["einschraenkung"]
        gegenstand = {"wirkung": "restrict_aufheben", "einschraenkung": einschraenkung}
        kennung = self.ok(freigabe.freigabe_anfragen("aktion", gegenstand=gegenstand, **TEXTE))["id"]
        self.assertTrue(rahmen.eingeschraenkt("a1-autor-1"))
        self._erteilen(kennung, "sparring")
        self.assertFalse(rahmen.eingeschraenkt("a1-autor-1"))
        self._ablehnen(kennung)
        self.assertTrue(rahmen.eingeschraenkt("a1-autor-1"))

    def test_wirkung_und_kette_sind_eins(self):
        """Scheitert die Wirkung, bleibt die Anfrage offen und nichts ist geändert."""
        ziel = self._ziel_entwurf()
        kennung = self.ok(freigabe.freigabe_anfragen("ziel", gegenstand={"eintrag": ziel}, **TEXTE))["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'bereit' WHERE id = ?", (ziel,))
        with self.als(None):
            self.nein(freigabe.erteilen(kennung, "gruender"), "status_falsch")
        self.assertEqual(self.ok(freigabe.freigabe_status(kennung))["status"], "offen")
        self.assertTrue(kern.kette_pruefen()["ok"])
