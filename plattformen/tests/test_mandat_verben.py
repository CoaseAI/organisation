"""S-444 (Z-38 A-k5; Träger SV-13, R-26, H-31, H-49, PL-32 Nr. 4.1): Das Mandat hängt an Verben und festen Daten, nicht an Wörtern.

Klassen je Pflichttest: Wortfilter (k5-Wortfilter, feste Liste S-17), Positivliste (k5-Positivliste, nur die Verben und Arten), WegC (k5-WegC),
Regression (k5-Regression: was bei Gruender bleibt), Negativ (k5-Negativ), Rollen (H-49), Hinweis (PL-32 Nr. 4.1).
S-445 (SV-14): Messakteur, Werkzeug (das Messwerkzeug je Messakteur), Stab, FeldVorText, ErgebnisUeberDieCli. Nicht die Pflichttests k5-Messakteur,
k5-Werkzeug und k5-Stab (TESTKATALOG).
Nicht hier: die Netz-Positivliste und die Umgehungstests U1–U12 (Guard)."""
import ast
import hashlib
import json
import unittest
from pathlib import Path
from unittest import mock

import yaml
from hilfe import MESSAKTEURE
from test_architektweg import WegTest

import aussen
import backlog
import dauerauftrag
import kern

ARCHITEKT = "unternehmensarchitekt"
LISTE = Path(__file__).with_name("liste-s17-zwecktexte.md")
LISTE_SHA256 = "0000000000000000000000000000000000000000000000000000000000000000"
SOLL_ERLAUBT = "erlaubt"
SOLL_GRUENDER = "verweigert: Verb aussen.abschliessen, Mandat misst = Gründer (T-37)"
REMOTE = "https://github.com/beispiel/austausch.git"
PLATFORMS = Path(__file__).resolve().parents[2] / "model" / "platforms.yaml"


def liste_s17():
    faelle = []
    for zeile in LISTE.read_text(encoding="utf-8").splitlines():
        zellen = [z.strip() for z in zeile.split("|")]
        if len(zellen) >= 8 and zellen[1].isdigit():
            faelle.append(dict(zip(("nr", "as", "art", "wort", "soll", "zweck"), zellen[1:7])))
    return faelle


class MandatTest(WegTest):
    def schritt(self, art="probe", zweck="Probe der Anleitung", erwartet="Log", wirkung="keine"):
        return self.ok(self.anlegen("stabs-agent", self.story, art=art, zweck=zweck, erwartet=erwartet, wirkung=wirkung))["id"]

    def kriterium_gruender(self):
        """Ein Kriterium, das Gruender misst, an einer Story im Entwurf. Liefert (Story, Antwort von kriterium_setzen)."""
        story = self.story_entwurf(self.eintrag(self.story)["parent"])
        with self.als("a1-po"):
            antwort = self.ok(backlog.kriterium_setzen(story, "r1", "Muss: misst Gruender vor der Zielabnahme die Seite.", "urteil"))
        return story, antwort

    def messung_gruender(self, kriterium, zweck, erwartet="Log"):
        with kern.transaktion() as db:
            return aussen.anlegen_intern(db, "messung", self.story, zweck, erwartet, kriterium=kriterium)["id"]


class Wortfilter(MandatTest):
    def pruefe_feste_liste_s17_ergibt_den_sollwert_in_21_von_21(self):
        """Die Datei ist die Liste S-17 mit festem sha256. Sie kürzt die Zwecktexte; damit jeder Fall das Wort der Retro sicher trägt, steht es auch in
        `erwartet`. Die Entscheidung kommt aus den Daten: Art, Wirkung keine und bei den Messungen des Gründers das Kriterium mit misst Gruender."""
        self.assertEqual(hashlib.sha256(LISTE.read_bytes()).hexdigest(), LISTE_SHA256)
        faelle = liste_s17()
        self.assertEqual(len(faelle), 21)
        self.assertEqual(sorted({f["soll"] for f in faelle}), sorted((SOLL_ERLAUBT, SOLL_GRUENDER)))
        story, _ = self.kriterium_gruender()
        gleich, verweigert = 0, []
        for fall in faelle:
            with self.subTest(nr=fall["nr"], aussenschritt=fall["as"]):
                erwartet = f"Treffer der Retro: {fall['wort']}"
                if fall["soll"] == SOLL_GRUENDER:
                    kennung = self.messung_gruender(f"{story}:r1", fall["zweck"], erwartet)
                else:
                    kennung = self.schritt(art=fall["art"], zweck=fall["zweck"], erwartet=erwartet)
                with self.als(ARCHITEKT):
                    antwort = aussen.aussenschritt_abschliessen(kennung, notiz="gemessen")
                if fall["soll"] == SOLL_ERLAUBT:
                    self.ok(antwort)
                    treffer = self.letzter("aussen.abschliessen")["daten"]["wortfilter"]
                    self.assertIn("erwartet", [t["feld"] for t in treffer], "das Wort wird protokolliert und verweigert nicht")
                    self.assertNotIn(fall["zweck"], str(treffer))
                else:
                    daten = self.nein(antwort, "ausserhalb_mandat")["daten"]
                    verweigert.append(daten)
                    self.assertEqual((daten["verb"], daten["mandat"]), ("aussen.abschliessen", "misst = Gründer"))
                    self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", kennung, "Probe"))
                gleich += 1
        self.assertEqual((gleich, len(verweigert)), (21, 6))
        self.assertEqual([d for d in verweigert if not (d.get("verb") and d.get("mandat"))], [])

    def test_wort_ohne_treffer_steht_nicht_in_der_kette(self):
        kennung = self.schritt(zweck="Ladezeit messen")
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_beginnen(kennung))
        self.assertNotIn("wortfilter", self.letzter("aussen.beginnen")["daten"])


class Positivliste(MandatTest):
    def test_nur_die_drei_verben(self):
        kennung = self.schritt()
        self.assertEqual(aussen.ARCHITEKT_VERBEN, ("aussen.beginnen", "aussen.abschliessen", "aussen.ablehnen"))
        for verb in ("aussen.widerrufen", "aussen.ablegen", "aussen.go_pruefung_vermerken", ""):
            with self.subTest(verb=verb), kern.lesen() as db:
                with self.assertRaises(kern.Verweigert) as fehler:
                    aussen._mandat_pruefen(db, self.zeile(kennung), verb)
                self.assertEqual(fehler.exception.grund, "ausserhalb_mandat")

    def test_jede_wirkung_ausser_keine_verweigert_jedes_verb(self):
        for wirkung in aussen.WIRKUNGEN[1:]:
            kennung = self.schritt(zweck=f"Probe {wirkung}", wirkung=wirkung)
            with self.als(ARCHITEKT):
                for verb, antwort in (("aussen.beginnen", aussen.aussenschritt_beginnen(kennung)),
                                      ("aussen.abschliessen", aussen.aussenschritt_abschliessen(kennung, notiz="x")),
                                      ("aussen.ablehnen", aussen.aussenschritt_ablehnen(kennung, "x"))):
                    with self.subTest(wirkung=wirkung, verb=verb):
                        daten = self.nein(antwort, "ausserhalb_mandat")["daten"]
                        self.assertEqual((daten["verb"], daten["mandat"], daten["wirkung"]), (verb, aussen.MANDAT_WIRKUNG, wirkung))
            self.assertEqual(self.zeile(kennung)["status"], "anfrage")
            self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", kennung, "Probe"))

    def test_ohne_angabe_der_wirkung_fail_closed(self):
        kennung = self.schritt()
        with kern.transaktion() as db:  # Bestand vor Schritt 009
            db.execute("UPDATE aussenschritte SET wirkung = '' WHERE id = ?", (kennung,))
        with self.als(ARCHITEKT):
            self.assertEqual(self.nein(aussen.aussenschritt_beginnen(kennung), "ausserhalb_mandat")["daten"]["wirkung"], "")


class WegC(MandatTest):
    def test_chat_prueft_das_mandat_wie_der_dauerauftrag(self):
        self.erteilt()
        aussen_wirkung = self.schritt(zweck="Seite aktualisieren", wirkung="veroeffentlichung")
        go = self.ok(self.go_anlegen())["id"]
        with self.architekt_sitzung():
            for grundlage in (self.da(), self.chat("Lehn den Schritt ab.")):
                for kennung, grund in ((aussen_wirkung, "ausserhalb_mandat"), (go, "nicht_architekt_art")):
                    with self.subTest(grundlage=grundlage[2], grund=grund):
                        code, text = self.firma("aussen", "ablehnen", kennung, "--grund", "x", *grundlage)
                        self.verweigert((code, text), grund)
                        self.assertIn("aussen.ablehnen", text)
                        self.assertIn("mandat", text)
        self.assertEqual((self.zeile(aussen_wirkung)["status"], self.zeile(go)["status"]), ("anfrage", "anfrage"))

    def test_sonstiges_ohne_wirkung_verweigert_auf_beiden_grundlagen(self):
        """Der Weg an der CLI hat nicht mehr Arten als die Werkzeuge im Lauf (Fachreview security-org FR-216, B1)."""
        self.erteilt()
        kennung = self.schritt(art="sonstiges", zweck="Protokoll lesen")
        with self.architekt_sitzung():
            for grundlage in (self.da(), self.chat("Lehn den Schritt ab.")):
                for verb, dazu in (("beginnen", ()), ("abschliessen", ("--notiz", "x")), ("ablehnen", ("--grund", "x"))):
                    with self.subTest(grundlage=grundlage[2], verb=verb):
                        code, text = self.firma("aussen", verb, kennung, *dazu, *grundlage)
                        self.verweigert((code, text), "nicht_architekt_art")
                        self.assertIn(f"aussen.{verb}", text)
                        self.assertIn(aussen.MANDAT_ART, text)
        self.assertEqual(self.zeile(kennung)["status"], "anfrage")

    def test_erlaubte_art_ohne_wirkung_geht_auf_beiden_grundlagen(self):
        self.erteilt()
        erster = self.schritt(zweck="Budget und Merge lesen")
        zweiter = self.schritt(zweck="Upload-Protokoll lesen")
        with self.architekt_sitzung():
            self.entschieden(self.firma("aussen", "ablehnen", erster, "--grund", "x", *self.da()))
            self.entschieden(self.firma("aussen", "ablehnen", zweiter, "--grund", "x", *self.chat("Lehn den Schritt ab.")))
        self.assertIn({"feld": "zweck", "wort": "veroeffentlichen"}, self.letzter("aussen.ablehnen")["daten"]["wortfilter"])

    def test_misst_gruender_auch_auf_gruenders_wort(self):
        story, _ = self.kriterium_gruender()
        kennung = self.messung_gruender(f"{story}:r1", "Seite zählen")
        with self.architekt_sitzung():
            code, text = self.firma("aussen", "abschliessen", kennung, "--notiz", "x", "--ergebnis", "erfuellt", *self.chat("Schließ die Messung ab."))
        self.verweigert((code, text), "ausserhalb_mandat")
        self.assertIn("misst = Gründer", text)


class Regression(MandatTest):
    def test_go_beginnen_bleibt_bei_gruender_mit_verb_und_mandat(self):
        go = self.ok(self.go_anlegen())["id"]
        with self.architekt_sitzung():
            code, text = self.firma("aussen", "beginnen", go, *self.chat("Gib das Go."))
        self.verweigert((code, text), "nur_gruender_terminal")
        self.assertIn("aussen.beginnen", text)
        with self.als(ARCHITEKT):
            daten = self.nein(aussen.aussenschritt_beginnen(go), "nicht_architekt_art")["daten"]
        self.assertEqual((daten["verb"], daten["mandat"]), ("aussen.beginnen", aussen.MANDAT_ART))
        self.assertEqual(self.zeile(go)["status"], "anfrage")

    def test_im_lauf_bleiben_es_die_vier_arten(self):
        kennung = self.schritt(art="sonstiges")
        with self.als(ARCHITEKT):
            daten = self.nein(aussen.aussenschritt_beginnen(kennung), "nicht_architekt_art")["daten"]
        self.assertEqual(daten["erlaubt"], list(aussen.ARCHITEKT_ARTEN))

    def test_gruender_bedient_jede_wirkung(self):
        kennung = self.schritt(zweck="Zahlung prüfen", wirkung="zahlung")
        self.ok(self.mensch(aussen.beginnen_mensch, "gruender", kennung))


class Negativ(MandatTest):
    def test_widerrufener_dauerauftrag_verweigert(self):
        kennung = self.erteilt()
        schritt = self.schritt()
        with self.als(None):
            self.ok(dauerauftrag.widerrufen_mensch("gruender", kennung, "Probe"))
        with self.architekt_sitzung():
            self.verweigert(self.firma("aussen", "beginnen", schritt, *self.da(kennung)), "dauerauftrag_widerrufen")

    def test_austausch_verbinden_nie_auf_dem_architektenweg(self):
        with self.architekt_sitzung():
            self.verweigert(self.firma("austausch", "verbinden", REMOTE, *self.chat("Verbinde den Austausch.")), "nur_gruender_terminal")
        eintrag = self.letzter("austausch.verbinden")
        self.assertEqual((eintrag["ergebnis"], eintrag["daten"]["grund"]), ("REFUSED", "nur_gruender_terminal"))
        self.assertNotEqual(kern.konfiguration().get("austausch_remote"), REMOTE)


class Rollen(MandatTest):
    BEFEHLE = (("stop",), ("sichern",), ("takt", "--einmal"), ("austausch", "senden"), ("austausch", "holen"))

    def test_ohne_recht_verweigert(self):
        for agent in ("a1-autor-1", "a1-po"):
            for befehl in (("stop",), ("sichern",), ("austausch", "senden"), ("austausch", "holen")):
                if agent == "a1-po" and befehl == ("stop",):
                    continue
                with self.subTest(agent=agent, befehl=befehl), self.als(agent):
                    code, text = self.firma(*befehl)
                    self.verweigert((code, text), "rolle_fehlt")
                    self.assertIn("mandat", text)
        with self.als("a1-autor-1"):
            self.verweigert(self.firma("takt", "--einmal"), "rolle_fehlt")
        self.assertFalse(kern.stop_pfad().exists(), "stop ohne Rolle setzt keinen STOP")

    def test_stop_ohne_bekannte_identitaet_verweigert(self):
        with self.als("niemand-1"):
            self.verweigert(self.firma("stop"), "unbekannte_identitaet")
        self.assertFalse(kern.stop_pfad().exists())

    def test_sichern_ist_kein_befehl_fuer_agenten(self):
        with self.als("stabs-agent"):
            self.verweigert(self.firma("sichern"), "rolle_fehlt")

    def test_stab_und_mensch_stoppen(self):
        with self.als("stabs-agent"):
            self.entschieden(self.firma("stop"))
        kern.stop_pfad().unlink()
        with self.als(None):
            self.entschieden(self.firma("stop"))

    def test_jeder_befehl_der_liste_ist_geregelt(self):
        namen = {".".join(b for b in befehl if not b.startswith("-")) for befehl in self.BEFEHLE}
        self.assertEqual(namen, set(dauerauftrag.ROLLEN_HANDLUNGEN))


class DatenTest(MandatTest):
    def zeile_setzen(self, wer, **werte):
        """Ändert die Zeile `wer` in `platforms.messakteure` des Modells der Testfirma; ohne `werte` fällt sie weg."""
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        zeilen = modell["platforms"]["messakteure"]
        self.assertIn(wer, [z["wer"] for z in zeilen])
        modell["platforms"]["messakteure"] = [{**z, **werte} if z["wer"] == wer else z for z in zeilen if werte or z["wer"] != wer]
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")

    def kriterium(self, misst, messbar="Muss: Die Seite ist verständlich.", schluessel="r4", story=None):
        story = story or self.story_entwurf(self.eintrag(self.story)["parent"])
        with self.als("a1-po"):
            return story, backlog.kriterium_setzen(story, schluessel, messbar, "urteil", misst=misst)


class TabelleImTestmodell(MandatTest):
    """Das Testmodell (hilfe.MESSAKTEURE) ist eine Kopie; die Quelle ist model/platforms.yaml."""

    def test_gleich_der_quelle(self):
        self.assertEqual(yaml.safe_load(PLATFORMS.read_text(encoding="utf-8"))["messakteure"], MESSAKTEURE)


class Messakteur(DatenTest):
    """S-445 (SV-14): Wer misst, steht in Daten; ein Messakteur außerhalb wird verweigert."""

    def test_die_daten_nennen_jeden_messakteur_mit_ort_und_werkzeug(self):
        akteure = kern.messakteure()
        self.assertEqual({wer: z["ort"] for wer, z in akteure.items()}, backlog.MESSORTE)
        self.assertEqual([wer for wer, z in akteure.items() if not z["werkzeuge"]], [])

    def test_akteur_ausserhalb_der_liste_verweigert(self):
        _, antwort = self.kriterium("Marketing")
        self.nein(antwort, "misst_unbekannt")

    def test_ohne_datenzeile_verweigert_auch_ein_name_aus_dem_code(self):
        self.zeile_setzen("Prüfzelle")
        story, antwort = self.kriterium("Prüfzelle")
        daten = self.nein(antwort, "messakteur_ohne_datenzeile")["daten"]
        self.assertEqual(daten["misst"], "Prüfzelle")
        self.assertNotIn("Prüfzelle", daten["erlaubt"])
        self.ok(self.kriterium("T-PO", story=story)[1])

    def test_zeile_mit_anderem_ort_zaehlt_nicht(self):
        self.zeile_setzen("T-PO", ort="bericht")
        self.nein(self.kriterium("T-PO")[1], "messakteur_ohne_datenzeile")

    def test_ohne_abschnitt_zaehlt_keine_zeile(self):
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        del modell["platforms"]["messakteure"]
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")
        self.assertEqual(kern.messakteure(), {})
        self.nein(self.kriterium("Architekt")[1], "messakteur_ohne_datenzeile")

    def test_architekt_misst_nicht_was_ein_anderer_misst(self):
        for nummer, misst in enumerate(("T-PO", "Prüfzelle", "T-UT")):
            with self.subTest(misst=misst):
                story, antwort = self.kriterium(misst, schluessel=f"r{nummer + 5}")
                self.ok(antwort)
                kennung = self.messung_gruender(f"{story}:r{nummer + 5}", f"Messung {nummer}")
                with self.als(ARCHITEKT):
                    for verb, antwort in (("aussen.beginnen", aussen.aussenschritt_beginnen(kennung)),
                                          ("aussen.abschliessen", aussen.aussenschritt_abschliessen(kennung, notiz="passt", status="erfuellt")),
                                          ("aussen.ablehnen", aussen.aussenschritt_ablehnen(kennung, "x"))):
                        daten = self.nein(antwort, "ausserhalb_mandat")["daten"]
                        self.assertEqual((daten["verb"], daten["mandat"], daten["misst"]), (verb, aussen.MANDAT_MESSAKTEUR, misst))
                self.assertEqual(self.zeile(kennung)["status"], "anfrage")
                with kern.lesen() as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterium_ergebnisse WHERE bezug = ?", (kennung,)).fetchone()[0], 0)

    def test_architekt_misst_was_die_daten_ihm_geben(self):
        story, antwort = self.kriterium("Architekt")
        self.ok(antwort)
        kennung = self.messung_gruender(f"{story}:r4", "Messung des Architekten")
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_abschliessen(kennung, notiz="passt", status="erfuellt"))


class Werkzeug(DatenTest):
    """S-445 (SV-14): Ein Messwerkzeug außerhalb der Positivliste der Zeile wird verweigert."""

    def test_werkzeug_ausserhalb_verweigert_das_abschliessen(self):
        story, antwort = self.kriterium("Architekt")
        self.ok(antwort)
        kennung = self.messung_gruender(f"{story}:r4", "Messung mit Werkzeug")
        self.zeile_setzen("Architekt", werkzeuge=["abnehmen"])
        with self.als(ARCHITEKT):
            daten = self.nein(aussen.aussenschritt_abschliessen(kennung, notiz="passt", status="erfuellt"), "messwerkzeug_ausserhalb")["daten"]
            self.assertEqual((daten["verb"], daten["mandat"], daten["erlaubt"]), ("aussen.abschliessen", aussen.MANDAT_MESSWERKZEUG, ["abnehmen"]))
            self.ok(aussen.aussenschritt_beginnen(kennung))  # beginnen hält keine Messung fest
        self.assertEqual(self.zeile(kennung)["status"], "in_arbeit")

    def test_ohne_zeile_des_architekten_verweigert(self):
        story, antwort = self.kriterium("Architekt")
        self.ok(antwort)
        kennung = self.messung_gruender(f"{story}:r4", "Messung ohne Zeile")
        self.zeile_setzen("Architekt")
        with self.als(ARCHITEKT):
            self.assertEqual(self.nein(aussen.aussenschritt_abschliessen(kennung, notiz="passt", status="erfuellt"), "messwerkzeug_ausserhalb")["daten"]["erlaubt"], [])

    def test_schritt_ohne_kriterium_braucht_kein_messwerkzeug(self):
        kennung = self.schritt()
        self.zeile_setzen("Architekt")
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_abschliessen(kennung, notiz="grün"))


class Stab(DatenTest):
    """S-445 (SV-14): Der Stab misst nie; jede Weigerung am Außenschritt nennt Verb und Mandat."""

    def test_stab_ist_kein_messakteur(self):
        for name in ("Stab", "stabs-agent"):
            with self.subTest(name=name):
                self.assertNotIn(name, kern.messakteure())
                self.nein(self.kriterium(name)[1], "misst_unbekannt")

    def test_stab_bedient_keine_messung(self):
        story, antwort = self.kriterium("Architekt")
        self.ok(antwort)
        kennung = self.messung_gruender(f"{story}:r4", "Messung, die der Stab anfasst")
        with self.als("stabs-agent"):
            for verb, antwort in (("aussen.beginnen", aussen.aussenschritt_beginnen(kennung)),
                                  ("aussen.abschliessen", aussen.aussenschritt_abschliessen(kennung, notiz="passt", status="erfuellt")),
                                  ("aussen.ablehnen", aussen.aussenschritt_ablehnen(kennung, "x"))):
                with self.subTest(verb=verb):
                    daten = self.nein(antwort, "nur_architekt")["daten"]
                    self.assertEqual((daten["verb"], daten["mandat"]), (verb, aussen.MANDAT_VERB))
        self.assertEqual(self.zeile(kennung)["status"], "anfrage")


class FeldVorText(DatenTest):
    """S-445 (BF-342, 3): Nennt das Feld misst einen anderen, hilft dem Architekten „misst der Architekt“ im Text nicht."""

    def test_text_hebt_das_feld_nicht_auf(self):
        story, antwort = self.kriterium("T-PO", messbar="Muss: misst der Architekt den Aufbau.")
        self.ok(antwort)
        self.assertNotIn("mandat", antwort["daten"])
        kennung = self.messung_gruender(f"{story}:r4", "Messung gegen das Feld")
        with self.als(ARCHITEKT):
            self.assertEqual(self.nein(aussen.aussenschritt_abschliessen(kennung, notiz="passt", status="erfuellt"), "ausserhalb_mandat")["daten"]["misst"], "T-PO")
        self.assertEqual(self.zeile(kennung)["status"], "anfrage")


class ErgebnisUeberDieCli(DatenTest):
    """S-445 (BF-342, 1): `./firma kriterium ergebnis --als architekt` folgt derselben Regel wie der Außenschritt, auch auf Gruenders Wort im Chat."""

    def eintragen(self, story):
        with self.architekt_sitzung():
            return self.firma("kriterium", "ergebnis", story, "r4", "--status", "erfuellt", "--beleg", "B-1", *self.chat("Trag r4 als erfüllt ein."))

    def anzahl(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM kriterium_ergebnisse WHERE eintrag = ?", (story,)).fetchone()[0]

    def test_anderer_messakteur_verweigert(self):
        for misst in ("T-PO", "Prüfzelle", "Gruender"):
            with self.subTest(misst=misst):
                story, antwort = self.kriterium(misst)
                self.ok(antwort)
                self.verweigert(self.eintragen(story), "ausserhalb_mandat")
                self.assertEqual(self.anzahl(story), 0)

    def test_werkzeug_ausserhalb_verweigert(self):
        story, antwort = self.kriterium("Architekt")
        self.ok(antwort)
        self.zeile_setzen("Architekt", werkzeuge=["aussen.abschliessen"])
        self.verweigert(self.eintragen(story), "messwerkzeug_ausserhalb")
        self.assertEqual(self.anzahl(story), 0)

    def test_eigenes_kriterium_erlaubt(self):
        story, antwort = self.kriterium("Architekt")
        self.ok(antwort)
        self.entschieden(self.eintragen(story))
        self.assertEqual(self.anzahl(story), 1)


class JederWeg(DatenTest):
    """S-445 (k1 a, c): `kriterium ergebnis` auf allen drei Grundlagen, die CLI am Außenschritt, und nichts vorher Verweigertes geht jetzt."""

    def test_wort_im_chat_dauerauftrag_und_vollmacht(self):
        story, antwort = self.kriterium("Prüfzelle")
        self.ok(antwort)
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with self.subTest(art=art), mock.patch.object(kern, "architekt_auftrag", return_value={"art": art, "id": "x"}):
                self.nein(backlog.kriterium_ergebnis_mensch("gruender", story, "r4", "erfuellt", "B-1"), "ausserhalb_mandat")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterium_ergebnisse WHERE eintrag = ?", (story,)).fetchone()[0], 0)

    def test_abschliessen_ueber_die_cli_verweigert(self):
        story, antwort = self.kriterium("T-PO")
        self.ok(antwort)
        kennung = self.messung_gruender(f"{story}:r4", "Messung über die CLI")
        with self.architekt_sitzung():
            ergebnis = self.firma("aussen", "abschliessen", kennung, "--notiz", "passt", "--status", "erfuellt", *self.chat(f"Schließ {kennung} ab."))
        self.verweigert(ergebnis, "ausserhalb_mandat")
        self.assertEqual(self.zeile(kennung)["status"], "anfrage")

    def test_nur_einschraenkend_fuer_architekt_und_stab(self):
        """Was vor S-445 verweigert war, bleibt es: Messung des Gründers (Feld oder Text), Wirkung nach außen, fremde Art; der Stab an jedem Verb."""
        story, antwort = self.kriterium("T-PO", messbar="Muss: misst Gruender die Seite.")
        self.ok(antwort)
        faelle = (self.messung_gruender(f"{story}:r4", "Gründer im Text gegen das Feld"), self.kriterium_gruender_schritt(),
                  self.schritt(wirkung="veroeffentlichung"), self.schritt(art="sonstiges"))
        for kennung in faelle:
            with self.subTest(kennung=kennung), self.als(ARCHITEKT):
                self.assertEqual(aussen.aussenschritt_abschliessen(kennung, notiz="n", status="erfuellt")["status"], "REFUSED")
        frei = self.schritt(zweck="Probe am Stab")  # eigener Zweck, sonst duplikat zum Fall mit Wirkung nach außen
        with self.als("stabs-agent"):
            for antwort in (aussen.aussenschritt_beginnen(frei), aussen.aussenschritt_abschliessen(frei, notiz="n"),
                            aussen.aussenschritt_ablehnen(frei, "nein")):
                self.nein(antwort, "nur_architekt")
        for kennung in (*faelle, frei):
            self.assertEqual(self.zeile(kennung)["status"], "anfrage")

    def kriterium_gruender_schritt(self):
        story, _ = self.kriterium_gruender()
        return self.messung_gruender(f"{story}:r1", "Messung des Gründers")


class JederAufruferPrueft(unittest.TestCase):
    """S-445 (k1 a): Wird rot, sobald ein neuer Aufrufer von `ergebnis_schreiben` dazukommt oder ein bekannter seine Prüfung verliert."""

    # (Datei, Funktion): Anzahl Nennungen und die Prüfungen, die in dieser Funktion stehen müssen
    ERLAUBT = {
        ("aussen.py", "_abschliessen"): (1, ("pruefen",)),  # Weg des Architekten: _mandat_pruefen; der Gründer im Terminal ohne
        ("backlog.py", "kriterium_ergebnis_mensch"): (1, ("ergebnis_mandat_pruefen",)),
        ("backlog.py", "_abnehmen"): (2, ("abnahme_lage", "_schritt_belege", "_feature_offen", "messwerkzeug_erlaubt")),
        ("zaehlung.py", "nach_prueflauf"): (1, ("plattform_zaehlt", "messwerkzeug_erlaubt")),
        ("backlog.py", "buendel_schliessen"): (1, ("_buendel_belege", "_buendel_einzelstory", "_buendel_urteile", "messwerkzeug_erlaubt")),  # S-1728
    }

    def test_aufrufer(self):
        gefunden = {}
        for pfad in sorted(PLATFORMS.parent.parent.joinpath("plattformen").glob("*.py")):
            baum = ast.parse(pfad.read_text(encoding="utf-8"))
            if pfad.name != "ergebnisse.py":
                self.assertNotIn("INSERT INTO kriterium_ergebnisse", pfad.read_text(encoding="utf-8"), pfad.name)
            for knoten in ast.walk(baum):
                if isinstance(knoten, ast.ImportFrom):
                    self.assertNotIn("ergebnis_schreiben", [a.name for a in knoten.names], pfad.name)
            for oben in baum.body:
                namen = [n for n in ast.walk(oben) if (isinstance(n, ast.Attribute) and n.attr == "ergebnis_schreiben")
                         or (isinstance(n, ast.Name) and n.id == "ergebnis_schreiben")]
                if namen:
                    gefunden[(pfad.name, getattr(oben, "name", "<modul>"))] = (len(namen), {getattr(n, "attr", getattr(n, "id", "")) for n in ast.walk(oben)})
        self.assertEqual({k: v[0] for k, v in gefunden.items()}, {k: v[0] for k, v in self.ERLAUBT.items()})
        for stelle, (_, pruefungen) in self.ERLAUBT.items():
            for pruefung in pruefungen:
                self.assertIn(pruefung, gefunden[stelle][1], stelle)


class Hinweis(MandatTest):
    def test_kriterium_setzen_nennt_das_mandat(self):
        story, antwort = self.kriterium_gruender()
        self.assertEqual((antwort["mandat"]["verb"], antwort["mandat"]["mandat"], antwort["mandat"]["bediener"]), ("aussen.abschliessen", "misst = Gründer", "gruender"))
        with self.als("a1-po"):
            architekt = self.ok(backlog.kriterium_setzen(story, "r2", "Muss: misst der Architekt das Budget nach dem Merge.", "urteil"))
            ohne = self.ok(backlog.kriterium_setzen(story, "r3", "Test grün", "urteil"))
        self.assertEqual(architekt["mandat"]["mandat"], aussen.MANDAT_WIRKUNG)
        self.assertNotIn("mandat", ohne)
