# Herkunft: test_pruefung_0130.py (S-685: nach Version benannte Datei aufgelöst, Klassen und Methoden unverändert übernommen).
# Geprüfte Module: aussen (PaketAmBezug, VeroeffentlichungUndFaltung, VerwerfenBeendetGo, MessungErstWennMessbar, GoNebenbefunde), backlog (SchaerfenOhneAufweichen,
# PruefzelleNurVeto), planung (KorrekturImEntwurf, NachplanenUnterVormerkung), takt (TaktMeldungen), freigabe (GoNebenbefunde).
"""Prüfung zu 0.13.0: Nachstellungen der Befunde der blinden Prüfung (R4 Regeln und Rechte, R2 Zusammenspiel im Takt, R3 Migration). Je Befund ein Test, der am
Stand vor der Behebung rot war. Go vorab nach Gruenders Wahl steht in `test_go.GoVorab`; hier die Bindung des Pakets an den Bezug, die Grenzen des Architekten,
Schärfen und Veto der Prüfzelle, das Korrektur-Feature im Entwurf, Verwerfen und Go und Erinnerungen an Messungen."""
import json
from datetime import timedelta
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, kleines_modell, schreibe_json
from test_go import ARCHITEKT, GoTest
from test_kriterien import KriteriumTest
from test_planung import TEXT, Block2Hilfe

import test_planung  # nur die Aufbauten von Korrektur und Messungen; als Name hier liefen ihre Tests doppelt

import aussen
import backlog
import cli
import freigabe
import kern
import planung
import profile
import takt

REPO = PLATTFORMEN_ORDNER.parent


def erinnern(stunden, start):
    with mock.patch.object(kern, "jetzt", return_value=start + timedelta(hours=stunden)):
        takt._aussen_erinnern(kern.modell())


def an(vorgang, empfaenger):
    with kern.lesen() as db:
        return [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ? AND an = ? ORDER BY rowid", (vorgang, empfaenger))]


class PaketAmBezug(GoTest):
    """R4-3 (Medium): Das Paket eines go-Schritts stammt nur aus dem Arbeitsbaum einer Story des Bezugs oder aus einem Produkt seiner Teams; nie aus
    werkstatt/architekt, aus der Story eines anderen oder aus einem Produkt aus dem Gerüst, das das Team nicht nennt."""

    def ordner(self, *teile):
        """Je Ort ein eigener Inhalt: dieselbe Paketsumme verweigert R-6 (S-601)."""
        pfad = self.home.joinpath(*teile)
        pfad.mkdir(parents=True, exist_ok=True)
        (pfad / "seite.html").write_text(f"<h1>{'/'.join(teile)}</h1>\n", encoding="utf-8")
        return "/".join(teile)

    def test_fremde_quellen_verweigert(self):
        fremde = self.story_bereit()  # eine andere Story (anderes Feature)
        m = kleines_modell()  # organisation als Produkt aus dem Gerüst, wie im Modell des Repos (herkunft geruest)
        m["platforms"].setdefault("produkt_pruefungen", []).append({"produkt": "organisation", "herkunft": "geruest", "pruefungen": []})
        schreibe_json(kern.modell_pfad(), m)
        for paket in (self.ordner("werkstatt", fremde, "web", "seite"), self.ordner("werkstatt", "architekt", "vorschlag", "seiten"),
                      self.ordner("werkstatt", self.story), self.ordner("produkte", "organisation", "seiten"), self.ordner("produkte", "Organisation", "s"),
                      self.ordner("werkstatt", self.story, "organisation", "seiten")):
            with self.subTest(paket=paket):
                antwort = self.nein(self.go_anlegen(paket=paket, zweck=f"Go {paket}"), "paket_ausserhalb_bezug")
                self.assertNotIn(str(self.home), json.dumps(antwort, ensure_ascii=False))
        self.nichts_abgelegt()

    def test_eigene_quellen_gehen(self):
        self.ok(self.go_anlegen())  # werkstatt/<Story>/web/seite
        feature = self.ok(backlog.lesen(self.story))["parent"]
        self.ok(self.go_anlegen(agent="einheit-a-po", bezug=feature, zweck="Go am Feature", paket=self.paket(self.story, "am-feature")))
        # Unter produkte/ nur ein Produkt, das das Team nennt: ohne Liste wäre jedes Produkt der Firma eines Teams, auch das eines anderen
        self.nein(self.go_anlegen(zweck="Go aus dem Produkt", paket=self.ordner("produkte", "web", "seiten")), "paket_ausserhalb_bezug")
        m = kleines_modell()  # nennt das Team Produkte, nur diese
        next(team for team in m["teams"] if team["id"] == "A1")["produkte"] = ["shop"]
        schreibe_json(kern.modell_pfad(), m)
        self.nein(self.go_anlegen(zweck="Go aus fremdem Produkt", paket=self.ordner("produkte", "web", "andere")), "paket_ausserhalb_bezug")
        self.ok(self.go_anlegen(zweck="Go aus dem Shop", paket=self.ordner("produkte", "shop", "seiten")))
        self.ok(self.go_anlegen(zweck="Go aus dem Shop im Baum", paket=self.ordner("werkstatt", self.story, "shop", "seiten")))
        self.nein(self.go_anlegen(zweck="Go aus web im Baum", paket=self.ordner("werkstatt", self.story, "web", "andere")), "paket_ausserhalb_bezug")

    def test_andere_arten_unveraendert(self):
        self.ok(self.anlegen("a1-po", self.story, art="review", zweck="Review", paket=self.ordner("werkstatt", "architekt", "probe")))


class VeroeffentlichungUndFaltung(GoTest):
    """R4-4 (Medium): Der Architekt bedient keinen Außenschritt, dessen Zweck oder Erwartung eine Veröffentlichung nennt; andere Arten mit Paket sind kein Go.
    R4-8 (Low): Die Wortgrenzen gelten im gefalteten Text, unsichtbare Zeichen und Vollbreite helfen nicht, Fremdbuchstaben zählen als Treffer."""

    def schritt(self, zweck, erwartet="Log", art="messung"):
        return self.ok(self.anlegen("stabs-agent", self.story, zweck=zweck, art=art, erwartet=erwartet))["id"]

    def test_veroeffentlichung_im_text_wird_nur_protokolliert(self):
        """S-444 (A-k5, R-26): Bis dahin verweigerte das Wort. Jetzt verweigert die Wirkung nach außen (tests/test_mandat_verben.py), das Wort steht nur in der Kette."""
        for nummer, (zweck, erwartet, feld) in enumerate((("Seite in Jimdo veröffentlichen", "Log", "zweck"), ("Seiten hochladen", "Log", "zweck"),
                                                          ("Bilder prüfen", "Upload fertig", "erwartet"), ("Startseite live schalten", "Log", "zweck"),
                                                          ("Beitrag publizieren", "Log", "zweck"), ("Probe", "page published", "erwartet"),
                                                          ("Seiten hochgeladen prüfen", "Log", "zweck"), ("Veroeffentlichung messen", "Log", "zweck"))):
            with self.subTest(zweck=zweck):
                kennung = self.schritt(f"{zweck} {nummer}", erwartet)
                with self.als(ARCHITEKT):
                    self.ok(aussen.aussenschritt_beginnen(kennung))
                    self.assertIn({"feld": feld, "wort": "veroeffentlichen"}, self.letzter("aussen.beginnen")["daten"]["wortfilter"])
                    self.ok(aussen.aussenschritt_ablehnen(kennung, "x"))
        kennung = self.schritt("Ladezeit der Startseite messen")  # Gegenprobe
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_beginnen(kennung))

    def test_wortgrenzen_gefaltet(self):
        for nummer, (zweck, wort) in enumerate((("G​o der Seite prüfen", "go"), ("Mer­ge der Seite prüfen", "merge"), ("ＧＯ der Seite", "go"),
                                                ("Gо der Seite", "zeichen"), ("Ziel&shy;budget messen", "budget"))):
            with self.subTest(zweck=zweck):
                kennung = self.schritt(f"{zweck} {nummer}")
                with self.als(ARCHITEKT):
                    self.ok(aussen.aussenschritt_beginnen(kennung))  # S-444: nur noch Protokoll
                    self.assertIn({"feld": "zweck", "wort": wort}, self.letzter("aussen.beginnen")["daten"]["wortfilter"])
                    self.ok(aussen.aussenschritt_ablehnen(kennung, "Probe"))

    def test_andere_art_mit_paket_ist_kein_go(self):
        daten = self.ok(self.anlegen("a1-po", self.story, art="sonstiges", zweck="Seiten aktualisieren", paket=self.go_paket()))
        self.assertEqual(daten["kein_go"], aussen.KEIN_GO)
        self.assertEqual(self.ok(self.mensch(aussen.beginnen_mensch, "gruender", daten["id"]))["kein_go"], aussen.KEIN_GO)
        text = cli._aussen_text(self.ok(self.mensch(aussen.zeigen_mensch, daten["id"])))
        self.assertIn("Kein Go nach X6", text)
        ohne = self.ok(self.anlegen("a1-po", self.story, art="probe", zweck="Docker-Probe"))
        self.assertNotIn("kein_go", ohne)


class SchaerfenOhneAufweichen(KriteriumTest):
    """R4-6 (Medium): „schaerfen“ nur, wenn der Zusatz zum alten Text keine Disjunktion, Ausnahme oder Ersatz nennt (gefaltet); sonst ersetzen bei Gruender.
    Nachstellung aus dem Bericht: „Alle Tests grün“ → „Alle Tests grün oder höchstens zwei rot nach Absprache“."""

    def test_zusatz_mit_ausnahme_ist_ersetzen(self):
        story = self.story_bereit()  # s1: „Test grün“
        for messbar in ("Test grün oder höchstens zwei rot nach Absprache", "Test grün, außer nachts", "Test grün, AUSSER nachts", "Test grün bzw. gelb",
                        "Test grün, alternativ gelb", "Test grün, mit Ausnahme der Last", "Test grün, es sei denn, der Server fehlt",
                        "Test grün statt rot", "Test grün, stattdessen gelb", "Test grün, ersatzweise gelb", "Test grün or yellow", "Test grün unless offline",
                        "Test grün except Windows", "Test grün, o​der gelb", "Test grün, оder gelb", "Oder: Test grün"):
            with self.subTest(messbar=messbar):
                daten = self.ok(self.antrag(story, messbar=messbar))
                self.assertEqual((daten["art"], daten["gruende"]), ("ersetzen", ["zusatz_weicht_auf"]))
                self.zurueckziehen(daten["id"])
        for messbar in ("Test grün, auch unter Last", "Test grün und Ladezeit unter 2 s", "Test grün, Moderation geprüft", "Test grün, geordert"):
            with self.subTest(gegenprobe=messbar):
                daten = self.ok(self.antrag(story, messbar=messbar))
                self.assertEqual(daten["art"], "schaerfen")
                self.zurueckziehen(daten["id"])


class PruefzelleNurVeto(KriteriumTest):
    """R4-7 (Medium): Die Prüfzelle gibt beim Kriterium nichts frei. Der E-PO gibt frei (bei ersetzen danach Gruender); die Prüfzelle widerspricht oder nicht."""

    def test_freigabe_beim_e_po(self):
        story = self.story_bereit()
        antrag = self.ok(self.antrag(story))["id"]
        daten = self.ok(self.zustimmen("qs-pruefer-1", antrag))
        self.assertEqual((daten["wirkung"], daten["status"], daten["wartet_auf"]), ("kein_widerspruch", "offen", ["e_po"]))
        daten = self.ok(self.zustimmen("einheit-a-po", antrag))
        self.assertEqual((daten["wirkung"], daten["status"]), ("freigabe", "angenommen"))
        # Andere Reihenfolge: Die Freigabe des E-PO wird wirksam, wenn die Prüfzelle nicht widerspricht; der Nachweis nennt den E-PO als Freigebenden.
        antrag = self.ok(self.antrag(story, messbar="Test grün, auch unter Last; Ladezeit unter 2 s"))["id"]
        self.assertEqual(self.ok(self.zustimmen("einheit-a-po", antrag))["wirkung"], "freigabe")
        daten = self.ok(self.zustimmen("qs-pruefer-1", antrag))
        self.assertEqual((daten["wirkung"], daten["status"]), ("kein_widerspruch", "angenommen"))
        self.assertEqual(self.letzter("backlog.kriterium_zustimmen")["daten"]["freigabe_von"], "einheit-a-po")

    def test_texte(self):
        mandat = (REPO / "mandates" / "pruefzelle.md").read_text(encoding="utf-8")
        for teil in ("nur ein Veto", "nicht widersprechen", "Die Freigabe gibt der E-PO"):
            self.assertIn(teil, " ".join(mandat.split()))
        self.assertIn("frei gibt der E-PO", (REPO / "model" / "blueprints" / "pruefer.yaml").read_text(encoding="utf-8"))
        self.assertIn("nur ein Veto", " ".join(profile.PROFILE["pruefung_aussen"]["regeln"]))
        self.assertIn("kein_widerspruch", backlog.kriterium_zustimmen.werkzeug["description"])


class KorrekturImEntwurf(Block2Hilfe):
    """R2-1 (High): Ein Korrektur-Feature im Entwurf hielt die aktive Etappe für immer, und niemand wurde geweckt. Jetzt hält es keine Etappe, der Takt
    weckt den E-PO (planung_korrektur), und setzt er es später bereit, liegt es in der dann aktiven Etappe. Nachstellung P1 aus dem Bericht."""

    def go_befund(self, story):
        ordner = self.home / "werkstatt" / story / "web" / "go"
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / "seite.html").write_text("<h1>Seite</h1>\n", encoding="utf-8")
        with self.als("einheit-a-po"):
            kennung = self.ok(aussen.aussenschritt_anlegen("go", story, "Go für die Startseite", "Ja oder Nein", f"werkstatt/{story}/web/go", wirkung="veroeffentlichung"))["id"]
        with self.als(None):
            self.ok(aussen.abschliessen_mensch("gruender", kennung, notiz="Befund: Text fehlt"))
        return kennung

    def arbeit(self):
        with kern.lesen() as db:
            return [(a[0], a[1], a[2]) for a in planung.faellige_arbeit(db, kern.modell())]

    def test_etappe_endet_und_e_po_wird_geweckt(self):
        a = test_planung.Korrektur.aufbau(self)
        schritt = self.go_befund(a["s1"])
        with self.als("einheit-a-po"):
            kf = self.ok(backlog.eintrag_anlegen("feature", parent=a["ziel"], teams=["A1"], korrektur_zu=schritt, **TEXT))["id"]
        self.assertIn(("planung_korrektur", "einheit-a-po", f"{a['p']}:{kf}"), self.arbeit())
        self.story_durch(a["s1"])
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(a["f1"], messungen=self.feature_messungen(a["f1"])))
        self.assertEqual(self.planung_von(a["s2"])["aktive_etappe"], 2, "Etappe 1 endet trotz des Korrektur-Features im Entwurf")
        with self.als("einheit-a-po"):
            self.ok(backlog.kriterium_setzen(kf, "f1", "Befund behoben", "urteil"))
            daten = self.ok(backlog.bereit_setzen(kf))
        self.assertEqual((daten["etappe"], self.eintrag(kf)["etappe"]), ("2", "2"), "liegt danach in der aktiven Etappe")
        self.assertNotIn(("planung_korrektur", "einheit-a-po", f"{a['p']}:{kf}"), self.arbeit())
        with self.als("a1-autor-1"):
            self.ok(backlog.eintrag_anlegen("story", parent=kf, **TEXT))

    def test_ohne_wirkung_meldet_der_takt(self):
        a = test_planung.Korrektur.aufbau(self)
        schritt = self.go_befund(a["s1"])
        with self.als("einheit-a-po"):
            kf = self.ok(backlog.eintrag_anlegen("feature", parent=a["ziel"], teams=["A1"], korrektur_zu=schritt, **TEXT))["id"]
        with kern.lesen() as db:
            art, agent, gegenstand, auftrag, zustand = next(z for z in planung.faellige_arbeit(db, kern.modell()) if z[0] == "planung_korrektur")
        eintrag = takt._arbeit(art, agent, gegenstand, auftrag, zustand=zustand)
        for _ in range(takt.MAX_VERSUCHE):
            takt._zaehlen(eintrag)
        self.assertEqual(takt._wirkung_pruefen(eintrag), "ohne_wirkung")
        self.assertTrue(an(f"{a['p']}:{kf}", "stabs-agent"), "der Stab erfährt es")

    def test_planung_zu_verweigert_bereit(self):
        a = test_planung.Korrektur.aufbau(self)
        schritt = self.go_befund(a["s1"])
        with self.als("einheit-a-po"):
            kf = self.ok(backlog.eintrag_anlegen("feature", parent=a["ziel"], teams=["A1"], korrektur_zu=schritt, **TEXT))["id"]
            self.ok(backlog.kriterium_setzen(kf, "f1", "Befund behoben", "urteil"))
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'abgeschlossen' WHERE id = ?", (a["p"],))
        with self.als("einheit-a-po"):
            self.nein(backlog.bereit_setzen(kf), "korrektur_planung_zu")

    def test_phase_c_weckt_den_e_po_nicht_den_t_po(self):
        ziel = self.ziel_bereit()
        p = self.planung_offen(etappen=2)
        with self.als("einheit-a-po"):
            f1 = self.ok(backlog.eintrag_anlegen("feature", parent=ziel, etappe="1", teams=["A1"], **TEXT))["id"]
            self.ok(backlog.kriterium_setzen(f1, "f1", "m", "urteil"))
            self.ok(backlog.bereit_setzen(f1))
        self.einheiten_fertig(p)
        with self.als("a1-po"):
            sprint = self.ok(planung.sprint_anlegen(p, 1))["id"]
        s1 = self.story(f1, sprint)
        schritt = self.go_befund(s1)
        with self.als("einheit-a-po"):
            kf = self.ok(backlog.eintrag_anlegen("feature", parent=ziel, etappe="1", teams=["A1"], korrektur_zu=schritt, **TEXT))["id"]
        arbeit = self.arbeit()
        self.assertIn(("planung_korrektur", "einheit-a-po", f"{p}:{kf}"), arbeit)
        with kern.lesen() as db:
            luecken = planung._team_luecken(db, p, "A1")
        self.assertIn(f"feature_im_entwurf:{kf}", luecken)
        self.assertNotIn(f"feature_ohne_story:{kf}", luecken)


class VerwerfenBeendetGo(GoTest):
    """R2-2 (Medium): Ein Go, auch eines unter dem Go vorab, gilt nicht mehr, wenn Gruender den Bezug verwirft; offene go-Schritte sind dann abgelehnt.
    Nachstellung P3 aus dem Bericht. R2-6 (Low): Offene Außenschritte anderer Arten erinnern danach nicht mehr, Gruender bekommt einmal die Bitte abzulehnen."""

    def test_verwerfen_beendet_go(self):
        gegeben = self.ok(self.go_anlegen())["id"]
        self.go(gegeben)
        offen = self.ok(self.go_anlegen(zweck="Go für die Kontaktseite", paket=self.paket(self.story, "kontakt")))["id"]
        review = self.ok(self.anlegen("a1-po", self.story, art="review", zweck="Review von außen"))["id"]
        with self.als(None):
            daten = self.ok(backlog.verwerfen_mensch("gruender", self.story, "Inhalt falsch"))
        self.assertEqual(daten["aussenschritte"], {"go_widerrufen": [gegeben], "abgelehnt": [gegeben, offen], "offen": [review]})
        self.assertIn(review, daten["hinweis_aussen"])
        self.assertEqual(self.gilt(gegeben), (False, "go_widerrufen"))
        self.assertEqual((self.zeile(offen)["status"], self.zeile(offen)["grund"]), ("abgelehnt", f"Bezug verworfen ({daten['id']})"))
        self.ablage()
        self.nein(self.mensch(aussen.ablegen_mensch, "gruender", gegeben), "go_widerrufen")

    def test_go_am_feature_mit_paket_einer_verworfenen_story(self):
        """Ein go-Schritt am Feature trägt das Paket einer Story darunter. Verwirft Gruender die Story, gilt sein Go nicht mehr, auch wenn das Feature bleibt."""
        feature = self.ok(backlog.lesen(self.story))["parent"]
        zweite = self.story_bereit(feature)  # damit das Feature nach dem Verwerfen nicht leer ist
        kennung = self.ok(self.go_anlegen(agent="einheit-a-po", bezug=feature, zweck="Go am Feature"))["id"]
        self.go(kennung)
        with self.als(None):
            daten = self.ok(backlog.verwerfen_mensch("gruender", self.story, "Inhalt falsch"))
        self.assertEqual(daten["aussenschritte"]["go_widerrufen"], [kennung])
        self.assertEqual(self.gilt(kennung), (False, "go_widerrufen"))
        self.assertEqual(self.zeile(kennung)["status"], "abgelehnt")
        with kern.transaktion() as db:  # auch ohne Widerruf und Ablehnen beim Verwerfen: go_gilt sieht die Story des Pakets
            db.execute("UPDATE aussenschritte SET go_widerrufen = '', status = 'in_arbeit' WHERE id = ?", (kennung,))
        self.assertEqual(self.gilt(kennung), (False, "bezug_verworfen"))
        self.ablage()
        self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "bezug_verworfen")
        self.assertEqual(self.eintrag(zweite)["status"], "bereit")

    def test_go_gilt_prueft_den_bezug(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        with kern.transaktion() as db:  # wie eine Vormerkung, die der Takt nach dem Lauf ausführt: nur der Status zählt
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (self.story,))
        self.assertEqual(self.gilt(kennung), (False, "bezug_verworfen"))

    def test_erinnerung_an_verworfenem(self):
        review = self.ok(self.anlegen("a1-po", self.story, art="review", zweck="Review von außen"))["id"]
        start = kern.jetzt()
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", self.story, "überholt"))
        erinnern(25, start)
        erinnern(49, start)
        texte = an(review, "gruender")
        self.assertEqual(len(texte), 1)
        self.assertIn("ist verworfen", texte[0])
        self.assertEqual(an(review, "einheit-a-po"), [])


class MessungErstWennMessbar(Block2Hilfe):
    """R2-3 (Medium): Die Erinnerung an eine Messung der Plattform zählt erst ab dem Durchgang, in dem alles unter ihrem Bezug am Ende ist; Zweck und Anzeige
    sagen, ab wann zu messen ist. Nachstellung P2 aus dem Bericht. R4-9 (Low): Eine Messung „misst Gruender“ bedient der Architekt nicht."""

    def test_erinnerung_erst_nach_den_stories(self):
        a = test_planung.Messungen.aufbau(self)
        self.planung_freigeben(a["p"])
        start = kern.jetzt()
        erinnern(25, start)
        erinnern(49, start)
        self.assertEqual((an("AS-1", "gruender"), an("AS-1", "einheit-a-po")), ([], []), "S-1 ist nicht fertig, es gibt nichts zu messen")
        zeile = self.ok(self.mensch_zeigen("AS-1"))
        self.assertIn("Erst messen, wenn", zeile["zweck"])
        self.assertEqual(zeile["messbar"], {"jetzt": False, "offen": [a["s1"]]})
        self.assertIn("Messbar: noch nicht", cli._aussen_text(zeile))
        self.story_durch(a["s1"])
        erinnern(50, start)  # ab hier zählt es
        erinnern(73, start)
        self.assertEqual(an("AS-1", "gruender"), [])
        erinnern(75, start)
        self.assertEqual(len(an("AS-1", "gruender")), 1)
        self.assertEqual(self.ok(self.mensch_zeigen("AS-1"))["messbar"], {"jetzt": True, "offen": []})

    def test_architekt_misst_nicht_fuer_gruender(self):
        a = test_planung.Messungen.aufbau(self)
        self.planung_freigeben(a["p"])
        with self.als(ARCHITEKT):
            daten = self.nein(aussen.aussenschritt_beginnen("AS-1"), "ausserhalb_mandat")["daten"]
        self.assertEqual(daten["misst"], "Gruender")

    def mensch_zeigen(self, kennung):
        with self.als(None):
            return aussen.zeigen_mensch(kennung)


class TaktMeldungen(KriteriumTest):
    """R4-12, R2-9 (Low): `keine_pruefzelle` meldet der Takt einmal je Story und Runde an Stab, T-PO und E-PO."""

    def test_keine_pruefzelle_wird_gemeldet(self):
        story = self.story_bereit()
        antrag = self.ok(self.antrag(story))["id"]
        self.ok(self.zustimmen("qs-pruefer-1", antrag))
        self.ok(self.zustimmen("einheit-a-po", antrag))
        self.story_berichtet(story=story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        for _ in range(2):
            takt._pruefzelle_melden(takt.faellige_arbeit(kern.modell())[1])
        for empfaenger in ("stabs-agent", "a1-po", "einheit-a-po"):
            texte = [t for t in an(story, empfaenger) if "keine Prüfzelle darf sie prüfen" in t]
            self.assertEqual(len(texte), 1, empfaenger)
            self.assertIn("vier_augen_kriterium", texte[0])


class GoNebenbefunde(GoTest):
    """R4-10, R4-11 (Low): Die Erinnerung an einen go-Schritt mit Go nennt das Ablegen; ein Abschluss ohne Ablage beendet das Go. R2-5, R2-8, R3-3 (Low)."""

    def test_erinnerung_nennt_ablegen(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        erinnern(25, kern.jetzt())
        self.assertIn(f"./firma aussen ablegen {kennung}", an(kennung, "gruender")[-1])

    def test_abschluss_ohne_ablage_beendet_go(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        # S-442 (AS-160): Still erlischt kein Go mehr. Wer den Befund hat, widerruft erst; mit Grund schließt nur der Architekt ab (test_aussen_grenze.K4AS160).
        self.nein(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, notiz="Befund: Text falsch"), "go_ohne_ablage")
        self.assertEqual(self.gilt(kennung), (True, ""))
        self.ok(self.mensch(aussen.widerrufen_mensch, "gruender", kennung, "Text falsch"))
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, notiz="Befund: Text falsch"))
        self.assertEqual(self.gilt(kennung), (False, "go_widerrufen"))
        self.assertNotIn("go_erloschen", self.letzter("aussen.abschliessen")["daten"])

    def test_verwerfen_nennt_die_wache(self):
        with self.als(None):
            daten = self.ok(backlog.verwerfen_mensch("gruender", self.story, "überholt"))
        feature = daten["eltern_ohne_abgenommene"][0]
        self.assertIn("Feature-Wache", daten["hinweis_wache"])
        self.assertIn(f"./firma verwerfen {feature}", daten["hinweis_wache"])

    def test_verwerfen_schliesst_kriterienantraege(self):
        with self.als("a1-po"):
            antrag = self.ok(backlog.kriterium_aendern_beantragen(self.story, "s1", "Ladezeit unter 2 s", "zahl", "Messung fehlte"))["id"]
        with self.als("einheit-a-po"):
            kennung = self.ok(backlog.kriterium_zustimmen(antrag))["freigabe"]
        with self.als(None):
            daten = self.ok(backlog.verwerfen_mensch("gruender", self.story, "überholt"))
        self.assertEqual(daten["kriterium_antraege"], [antrag])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM kriterium_antraege WHERE id = ?", (antrag,)).fetchone()["status"], "abgelehnt")
            self.assertEqual(db.execute("SELECT status FROM freigaben WHERE id = ?", (kennung,)).fetchone()["status"], "abgelehnt")

    def test_ruecknahme_alter_budget_freigabe_trifft_ihre_planung(self):
        """R3-3: Eine Erteilung von vor 0.13.0 kennt ihre Planung nicht (`vorher` ohne planung). Bei abgeschlossener Planung traf die Rücknahme die nächste."""
        ziel = self.ok(self.mensch(planung.zeigen_mensch, self.p))["ziele"][0]["id"]
        with self.als("stabs-agent"):
            kennung = self.ok(freigabe.freigabe_anfragen("budget", f"Zielbudget {ziel}", "Probe", "keines", "ablehnen", "Vorlage",
                                                         {"ebene": "ziel", "id": ziel, "topf": "betrieb", "betrag": 60}))["id"]
        with kern.lesen() as db:
            vorher_betrag = db.execute("SELECT betrag_eur FROM ziel_budgets WHERE ziel = ? AND planung = ? AND topf = 'betrieb'", (ziel, self.p)).fetchone()
        self.ok(self.mensch(freigabe.erteilen, kennung, "sparring"))
        with kern.transaktion() as db:
            zeile = db.execute("SELECT vorher FROM freigaben WHERE id = ?", (kennung,)).fetchone()
            vorher = json.loads(zeile["vorher"])
            vorher.pop("planung")
            db.execute("UPDATE freigaben SET vorher = ? WHERE id = ?", (json.dumps(vorher), kennung))
            db.execute("UPDATE planungen SET status = 'abgeschlossen' WHERE id = ?", (self.p,))
        self.ok(self.mensch(freigabe.ablehnen, kennung, "gruender", "zurück"))
        with kern.lesen() as db:
            zeilen = {z["planung"]: z["betrag_eur"] for z in db.execute("SELECT planung, betrag_eur FROM ziel_budgets WHERE ziel = ? AND topf = 'betrieb'", (ziel,))}
        erwartet = {self.p: vorher_betrag["betrag_eur"]} if vorher_betrag else {}
        self.assertEqual(zeilen, erwartet, "die alte Planung hat ihren Wert zurück, keine neue Zeile für die nächste")


class NachplanenUnterVormerkung(Block2Hilfe):
    """R2-4 (Low): Planungsarbeit an Stories, die Gruender zum Verwerfen vorgemerkt hat, weckt niemanden mehr."""

    def test_vorgemerkt_weckt_nicht(self):
        p, f, sprints, stories = self.planung_mit_sprints(sprints=1)
        with self.als("a1-autor-1"):
            neu = self.ok(backlog.eintrag_anlegen("story", parent=f, **TEXT))["id"]
        with kern.lesen() as db:
            self.assertIn("planung_nachplanen", [a[0] for a in planung.faellige_arbeit(db, kern.modell())])
        with kern.transaktion() as db:
            db.execute("INSERT INTO verwerfungen_vorgemerkt (id, eintrag, grund, mensch, run, agent, status, ts) VALUES ('VV-1', ?, 'g', 'gruender', '', '', 'offen', ?)",
                       (f, kern.jetzt_iso()))
        with kern.lesen() as db:
            self.assertNotIn("planung_nachplanen", [a[0] for a in planung.faellige_arbeit(db, kern.modell())])
        self.assertTrue(neu)
