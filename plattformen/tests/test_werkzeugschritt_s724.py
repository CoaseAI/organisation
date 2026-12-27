"""S-724 (Z-38 A-k5, SV-14, Träger k5-Werkzeug; Feature F-176; R2c, Reststory aus S-445): Werkzeugschritte 4 bis 7 von 7 des Architekten ohne den Gründer
(Zielentwurf 20261122T1700, Z. 421: „Werkzeugschritte ohne den Gründer (je 1 Test)“).

k1 (a) Z. 425 „Produkt und Regeln anlegen;“: `S724Produkt`; (b) Z. 426 „Team und Agent anlegen, nur mit Profilen aus profile.py ohne Änderung (6.7);“:
`S724Team`, `S724Agent`; (c) Z. 427 „Prüfumgebung bauen (6.9 Teil 1);“: `S724Pruefumgebung`; (d) Z. 428 „Kriterium-Ergebnis eintragen (3.4).“ mit den
Weigerungen aus S-721 an einem Zielkriterium mit Pflichttestliste: `S724Kriterium`. Z. 1452 (git push und PR innerhalb eines Werkzeugschritts vom Guard
verweigert): `S724Guard`, je Teil ein Test. Z. 1458 (Handlungsliste und k11-widerruf mit Widerrufstest): `test_s724_<teil>_widerruf`, eingetragen in
internes Dokument, die Handlungen in tests/test_kette_felder.py (`S724Register`). Rechte-Teil (Entscheidung des Gründers 03.12.):
je Teil ein eigener Schalter des Gründers (`werkzeugschritt.BEFUGNISSE_S724`), ausgeliefert aus, `S724Schalter`; eingeschaltet wird nur in der Fixture über
den Weg des Gründers im eigenen Terminal. Wer handelt, Werkzeugschritt, Grundlage und die Zeile E16-10: `S724Weg`.
Am alten Stand fehlen `werkzeugschritt.BEFUGNISSE_S724` und die Wege der vier Teile im Werkzeugschritt: Jeder Test dieser Datei ist dort rot."""
import contextlib
import io
import json
import os
import subprocess
import tempfile
from unittest import mock

import test_zielauswertung as tz  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
from test_guard import GuardTest
from test_handlung_weg import architekt
from test_prueflauf import PrueflaufTest
from test_pruefumgebung import wheel
from test_s723_werkzeugschritte import Wege, schalter_aus, scheitert, widerrufen

import controlling
import dauerauftrag
import handlung_weg
import hr
import integration
import kern
import profile
import pruefumgebung
import werkzeugschritt

ARCHITEKT = "unternehmensarchitekt"
GRUND = "Entscheidung des Gründers 03.12., Werkzeugschritte 4 bis 7 des Architekten (S-724)"
ANDERE = ("stabs-agent", "einheit-a-po", "a1-po", "a1-autor-1")
NEU = "neu-webseite"
ROLLE = "Texte|texte_en|text"
TEILE = ("produkt_anlegen", "team_anlegen", "agent_anlegen", "pruefumgebung_bauen", "kriterium_ergebnis")
ARTEN = ("werkzeugschritt.produkt_anlegen", "werkzeugschritt.produkt_regeln", "werkzeugschritt.team_anlegen", "werkzeugschritt.agent_anlegen",
         "werkzeugschritt.pruefumgebung_bauen", "werkzeugschritt.kriterium_ergebnis")


def team_anlegen(team="A2"):
    return ("team", "anlegen", team, "--einheit", "A", "--zweck", "Webauftritt", "--mandat", "Ihr baut den Webauftritt.", "--rolle", ROLLE)


def agent_anlegen(kennung="a1-texte-9", werkzeuge="umsetzung_text"):
    return ("team", "einstellen", kennung, "--team", "A1", "--zweck", "Texte schreiben", "--mandat", "Du schreibst.", *(("--werkzeuge", werkzeuge) if werkzeuge else ()))


class Basis(Wege, PrueflaufTest):
    def setUp(self):
        super().setUp()
        kern.konfiguration_setzen(git_name="Firma", git_email="firma@example.invalid")

    def decided(self, *arten):
        return [e for e in self.kette() if e["art"] in arten and e["ergebnis"] == "DECIDED"]

    def register(self, name=NEU):
        pfad = kern.overlay_ordner() / "produkte" / f"{name}.json"
        return json.loads(pfad.read_text(encoding="utf-8")) if pfad.exists() else None

    def schritt_mit(self, **spalten):
        """Ein begonnener Werkzeugschritt, danach Spalten geändert (Negativfälle). Liefert (Außenschritt, Dauerauftrag)."""
        schritt, da = self.begonnen()
        with kern.transaktion() as db:
            db.execute(f"UPDATE aussenschritte SET {', '.join(f'{k} = ?' for k in spalten)} WHERE id = ?", (*spalten.values(), schritt))
        return schritt, da

    def quelle_und_sperre(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        _, pruefsumme = wheel(temp.name)
        (kern.geruest() / "model").mkdir(parents=True, exist_ok=True)
        pruefumgebung.sperrdatei().write_text(f"coaseprobe==1.0 --hash=sha256:{pruefsumme}\n", encoding="utf-8")
        return temp.name


class S724Schalter(Basis):
    def test_s724_aus_bleibt_aus(self):
        """Ausgeliefert: keine Zeile je Teil, also aus. Mit gültigem Werkzeugschritt und Dauerauftrag verweigert jeder der vier Schritte (fünf Schalter)
        `werkzeugschritt_aus` mit der Befugnis, vor jeder Prüfung des Schritts (auch mit Angaben, die es nicht gibt); nichts entsteht."""
        self.assertEqual(werkzeugschritt.BEFUGNISSE_S724, TEILE)
        self.assertEqual(werkzeugschritt.BEFUGNISSE, ("git_richten", "integrieren", "uebernahme"), "die Befugnisse von S-723 bleiben")
        self.assertEqual(self.zahl("SELECT COUNT(*) FROM werkzeugschritt_schalter"), 0)
        for befugnis in TEILE:
            self.assertIsNone(self.schalter(befugnis))
        quelle = self.quelle_und_sperre()
        ziel = self.ziel_bereit()
        schritt, da = self.begonnen()
        for befehl, befugnis in (((("produkt", "anlegen", NEU)), "produkt_anlegen"), (("produkt", "regeln", NEU, "--pruefung", "unittest"), "produkt_anlegen"),
                                 (team_anlegen(), "team_anlegen"), (agent_anlegen(), "agent_anlegen"),
                                 (("pruefumgebung", "bauen", "--quelle", quelle), "pruefumgebung_bauen"),
                                 (("kriterium", "ergebnis", ziel, "k1", "--status", "erfuellt", "--beleg", schritt), "kriterium_ergebnis")):
            for angaben in (self.im(schritt, da), self.im("AS-99", "DA-9")):
                with self.subTest(befehl=befehl, angaben=angaben):
                    self.assertEqual(self.verweigert(self.architekt_ruft(*befehl, *angaben), "werkzeugschritt_aus")["befugnis"], befugnis)
        m = kern.modell()
        self.assertFalse((self.home / "produkte" / NEU).exists())
        self.assertIsNone(self.register())
        self.assertNotIn("A2", m["teams"])
        self.assertNotIn("a1-texte-9", m["agents"])
        self.assertFalse(pruefumgebung.ordner().exists())
        self.assertEqual(self.zahl("SELECT COUNT(*) FROM kriterium_ergebnisse"), 0)
        self.assertEqual(self.decided(*ARTEN, "integration.produkt_anlegen", "hr.team_anlegen", "hr.agent_anlegen", "pruefumgebung.bauen",
                                      "backlog.kriterium_ergebnis"), [])

    def test_s724_gruender_schaltet_ein_und_aus(self):
        """Nur der Gründer im eigenen Terminal schaltet, je Teil getrennt, auch getrennt von den Schaltern aus S-723; der Grund steht nicht in der Kette."""
        for befugnis in TEILE:
            with self.subTest(befugnis=befugnis):
                kennung = self.ein(befugnis)
                self.assertEqual(self.schalter(befugnis), kennung)
                self.assertEqual([b for b in (*werkzeugschritt.BEFUGNISSE, *TEILE) if self.schalter(b)], [befugnis], "die Schalter sind getrennt")
                eintrag = self.letzter("werkzeugschritt.einschalten")
                self.assertEqual((eintrag["agent"], eintrag["daten"]["befugnis"], eintrag["daten"]["stand"]), ("mensch:gruender", befugnis, "an"))
                self.assertNotIn(GRUND, json.dumps(eintrag["daten"], ensure_ascii=False))
                self.aus(befugnis)
                self.assertIsNone(self.schalter(befugnis))
        with self.als(None):
            self.entschieden(self.firma("werkzeugschritt", "schalten", "agent_anlegen", "an", "--grund", GRUND, "--mensch", "gruender"))
        self.assertIsNotNone(self.schalter(werkzeugschritt.AGENT_ANLEGEN))

    def test_s724_kein_agentenweg_setzt_den_schalter(self):
        """Weder der Weg des Architekten (Chat, Dauerauftrag, Vollmacht) noch eine Sitzung, ein Agent der Firma, das Sparring oder ein Wert in der Konfiguration
        schaltet einen der Teile ein oder aus: `nur_gruender_terminal`, vor jeder anderen Prüfung. Gegenprobe: Der Gründer im eigenen Terminal schaltet."""
        self.assertEqual(werkzeugschritt.BEFUGNISSE_S724, TEILE)
        for aufruf in (werkzeugschritt.einschalten_mensch, werkzeugschritt.ausschalten_mensch):
            for befugnis in TEILE:
                for art in ("chat", "dauerauftrag", "vollmacht"):
                    with self.subTest(aufruf=aufruf.__name__, befugnis=befugnis, art=art), kern.im_kontext(architekt(art)):
                        self.assertEqual(self.nein(aufruf("gruender", befugnis, GRUND), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
                for agent in (ARCHITEKT, *ANDERE):
                    with self.subTest(aufruf=aufruf.__name__, befugnis=befugnis, agent=agent), self.als(agent):
                        self.assertEqual(self.nein(aufruf("gruender", befugnis, GRUND), "nur_gruender_terminal")["daten"]["weg"], "agent")
                with self.als_sitzung("stabs-agent"), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-724"}):
                    self.assertEqual(self.nein(aufruf("gruender", befugnis, GRUND), "nur_gruender_terminal")["daten"]["weg"], "sitzung")
                with self.als(None):
                    self.nein(aufruf("sparring", befugnis, GRUND), "nur_gruender_terminal")
        da = self.erteilt()
        for befugnis in TEILE:
            self.verweigert(self.architekt_ruft("werkzeugschritt", "schalten", befugnis, "an", "--grund", GRUND), "nur_gruender_terminal")
            self.verweigert(self.architekt_ruft("werkzeugschritt", "schalten", befugnis, "an", "--grund", GRUND, "--als", "architekt", "--dauerauftrag", da),
                            "ausserhalb_dauerauftrag")  # kein Dauerauftrag trägt das Schalten (`dauerauftrag.HANDLUNGEN`)
        kern.konfiguration_setzen(werkzeugschritt_schalter="an", **{befugnis: "an" for befugnis in TEILE})
        for befugnis in TEILE:
            self.assertIsNone(self.schalter(befugnis))
        self.assertEqual(self.zahl("SELECT COUNT(*) FROM werkzeugschritt_schalter"), 0)
        for befugnis in TEILE:
            kennung = self.ein(befugnis)
            self.assertEqual(self.schalter(befugnis), kennung)

    def test_s724_schalter_widerruf(self):
        """Widerrufstest der Schalter: Der Gründer schaltet ein, derselbe Weg wirkt; er schaltet aus, derselbe Weg verweigert `werkzeugschritt_aus`."""
        self.ein(werkzeugschritt.PRODUKT_ANLEGEN)
        schritt, da = self.begonnen()
        self.entschieden(self.architekt_ruft("produkt", "anlegen", NEU, *self.im(schritt, da)))
        self.aus(werkzeugschritt.PRODUKT_ANLEGEN)
        self.assertEqual(self.verweigert(self.architekt_ruft("produkt", "anlegen", "zweites", *self.im(schritt, da)), "werkzeugschritt_aus")["befugnis"],
                         "produkt_anlegen")
        self.assertFalse((self.home / "produkte" / "zweites").exists())


class S724Weg(Basis):
    """Nur der Architekt, nur im Werkzeugschritt (Art werkzeug, Wirkung keine, in Arbeit, von ihm unter dem Dauerauftrag begonnen), nur unter einem Dauerauftrag,
    der gilt und `aussen.beginnen` deckt. Ohne `--werkzeugschritt` bleibt jeder Weg, wie er ist."""

    def setUp(self):
        super().setUp()
        self.ein(werkzeugschritt.PRODUKT_ANLEGEN)

    def anlegen(self, *angaben, name=NEU):
        return self.architekt_ruft("produkt", "anlegen", name, *angaben)

    def unveraendert(self):
        self.assertFalse((self.home / "produkte" / NEU).exists())
        self.assertEqual(self.decided("werkzeugschritt.produkt_anlegen", "integration.produkt_anlegen"), [])

    def test_s724_negativ_andere_rollen_und_grundlage(self):
        schritt, da = self.begonnen()
        for agent in (*ANDERE, ARCHITEKT):
            with self.subTest(agent=agent), self.als(agent):
                self.verweigert(self.firma("produkt", "anlegen", NEU, *self.im(schritt, da)), "architekt_nur_ausserhalb_der_firma")
        for aufruf in (lambda: werkzeugschritt.produkt_anlegen(NEU), lambda: werkzeugschritt.produkt_regeln(NEU, ["unittest"]),
                       lambda: werkzeugschritt.team_anlegen("A2", "A", "Z", "M", []), lambda: werkzeugschritt.agent_anlegen("a1-x-1", "A1", "", "Z", "M"),
                       lambda: werkzeugschritt.pruefumgebung_bauen(), lambda: werkzeugschritt.kriterium_ergebnis("Z-1", "k1", "erfuellt", "AS-1")):
            with self.als(None):
                self.nein(aufruf(), "nur_architekt")
        chat = ("--chat-klausel", "Leg das Produkt an.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1")
        self.verweigert(self.anlegen(*self.im(schritt, da), *chat), "grundlage_unzulaessig")
        self.verweigert(self.anlegen(*self.im(schritt, da), "--vollmacht", "--grund", "g"), "grundlage_unzulaessig")
        self.verweigert(self.anlegen("--als", "architekt", "--werkzeugschritt", schritt), "grundlage_fehlt")
        self.verweigert(self.anlegen("--werkzeugschritt", schritt, "--dauerauftrag", da), "nur_architekt")
        self.verweigert(self.anlegen(*self.im(schritt, da), "--mensch", "sparring"), "architekt_nur_fuer_gruender")
        self.verweigert(self.anlegen("--als", "architekt", "--dauerauftrag", da), "ausserhalb_dauerauftrag")  # ohne --werkzeugschritt: wie bisher
        for befehl in (("team", "ergaenzen", "A1", "--produkt", "x"), ("pruefumgebung", "zeigen")):
            with self.subTest(befehl=befehl):
                self.verweigert(self.architekt_ruft(*befehl, *self.im(schritt, da)), "werkzeugschritt_handlung_unbekannt")
        self.unveraendert()

    def test_s724_negativ_werkzeugschritt(self):
        """Art werkzeug, Wirkung keine, in Arbeit, vom Architekten unter genau diesem Dauerauftrag begonnen; ein widerrufener Dauerauftrag trägt nicht mehr."""
        da = self.erteilt()
        offen = self.schritt()
        probe = self.schritt("probe")
        self.entschieden(self.architekt_ruft("aussen", "beginnen", probe, "--als", "architekt", "--dauerauftrag", da))
        for kennung, grund in (("AS-99", "werkzeugschritt_unbekannt"), (probe, "kein_werkzeugschritt"), (offen, "werkzeugschritt_nicht_begonnen")):
            with self.subTest(grund=grund):
                self.verweigert(self.anlegen(*self.im(kennung, da)), grund)
        for wirkung in ("kundenkontakt", "zahlung", "merge", ""):
            with self.subTest(wirkung=wirkung):
                schritt, eigener = self.schritt_mit(wirkung=wirkung)
                daten = self.verweigert(self.anlegen(*self.im(schritt, eigener)), "werkzeugschritt_ungueltig")
                self.assertEqual((daten["feld"], daten["wirkung"]), ("wirkung", wirkung))
        schritt, _ = self.begonnen(da)
        self.verweigert(self.anlegen(*self.im(schritt, self.erteilt())), "dauerauftrag_anderer")
        with self.als(None):
            self.ok(dauerauftrag.widerrufen_mensch("gruender", da, "Befund"))
        self.verweigert(self.anlegen(*self.im(schritt, da)), "dauerauftrag_widerrufen")
        self.unveraendert()

    def test_s724_e16_10_bleibt_fuer_team_einstellen(self):
        """E1, Variante A: Ohne Werkzeugschritt bleibt `team einstellen` auf dem Weg des Architekten bei Gruender (Zeile E16-10, auch mit Schalter an)."""
        self.ein(werkzeugschritt.AGENT_ANLEGEN)
        self.assertEqual(handlung_weg.ZEILEN["E16-10"]["cli"], ("team.einstellen",))
        self.assertEqual(handlung_weg.ZEILEN["E16-10"]["bindung"], handlung_weg.NUR_TERMINAL)
        da = self.erteilt()
        chat = ("--chat-klausel", "Stell ein.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1")
        for grundlage in (("--dauerauftrag", da), chat):
            with self.subTest(grundlage=grundlage[0]):
                self.assertEqual(self.verweigert(self.architekt_ruft(*agent_anlegen(), "--als", "architekt", *grundlage), "nur_gruender_terminal")["zeile"], "E16-10")
        self.assertNotIn("a1-texte-9", kern.modell()["agents"])


class S724Produkt(Basis):
    """k1 (a), Z. 425 „Produkt und Regeln anlegen;“."""

    def setUp(self):
        super().setUp()
        self.kennung = self.ein(werkzeugschritt.PRODUKT_ANLEGEN)
        self.schritt_id, self.da = self.begonnen()

    def im_schritt(self, *befehl, schritt=None):
        return self.architekt_ruft(*befehl, *self.im(schritt or self.schritt_id, self.da))

    def test_s724_produkt_anlegen(self):
        daten = self.entschieden(self.im_schritt("produkt", "anlegen", NEU))
        repo = self.home / "produkte" / NEU
        self.assertEqual((daten["produkt"], daten["zweig"], daten["werkzeugschritt"]), (NEU, "main", self.schritt_id))
        self.assertEqual(self.git(repo, "rev-parse", "refs/heads/main"), daten["commit"])
        self.assertEqual(self.git(repo, "remote"), "")
        self.assertEqual((self.register()["pruefungen"], self.register()["fachreviews"]), ([], []))
        eintrag = self.pruefe_eintrag("werkzeugschritt.produkt_anlegen", self.schritt_id, self.da, self.kennung)
        self.assertEqual((eintrag["daten"]["produkt"], eintrag["daten"]["commit"]), (NEU, daten["commit"]))
        innen = self.letzter("integration.produkt_anlegen")
        self.assertEqual((innen["agent"], innen["fuer"], innen["wie"]["weg"]), (ARCHITEKT, "mensch:gruender", "dauerauftrag"), "nie mensch:gruender als Akteur")

    def test_s724_produkt_regeln_im_selben_schritt(self):
        self.entschieden(self.im_schritt("produkt", "anlegen", NEU))
        daten = self.entschieden(self.im_schritt("produkt", "regeln", NEU, "--pruefung", "unittest"))
        self.assertEqual(daten["nachher"], {"pruefungen": ["unittest"], "fachreviews": []})
        self.assertEqual(self.register()["pruefungen"], ["unittest"])
        eintrag = self.pruefe_eintrag("werkzeugschritt.produkt_regeln", self.schritt_id, self.da, self.kennung)
        self.assertEqual(eintrag["daten"]["nachher"], {"pruefungen": ["unittest"], "fachreviews": []})
        self.verweigert(self.im_schritt("produkt", "regeln", NEU, "--pruefung", "unittest"), "register_vorhanden")

    def test_s724_negativ_produkt(self):
        """Keine Kopie des Gerüsts, kein vorhandenes Produkt; Regeln nur am eigenen, neuen Produkt dieses Schritts, nie ein vorhandenes Register ändern oder
        leeren, auch nicht mit --keine-pruefung oder --kein-fachreview."""
        self.verweigert(self.im_schritt("produkt", "anlegen", NEU, "--aus-geruest"), "aus_geruest_im_werkzeugschritt")
        self.verweigert(self.im_schritt("produkt", "anlegen", "../x"), "produkt_ungueltig")
        self.assertFalse((self.home / "produkte" / NEU).exists())
        with self.als(None):
            self.ok(integration.produkt_anlegen_mensch("gruender", "vom-gruender"))
        self.verweigert(self.im_schritt("produkt", "anlegen", "vom-gruender"), "produkt_vorhanden")
        self.verweigert(self.im_schritt("produkt", "regeln", "vom-gruender", "--pruefung", "unittest"), "produkt_nicht_im_werkzeugschritt")
        self.entschieden(self.im_schritt("produkt", "anlegen", NEU))
        anderer, _ = self.begonnen(self.da)
        self.verweigert(self.im_schritt("produkt", "regeln", NEU, "--pruefung", "unittest", schritt=anderer), "produkt_nicht_im_werkzeugschritt")
        for leeren in (("--keine-pruefung",), ("--kein-fachreview",), ("--pruefung", "unittest", "--kein-fachreview")):
            with self.subTest(leeren=leeren):
                self.verweigert(self.im_schritt("produkt", "regeln", NEU, *leeren), "leeren_im_werkzeugschritt")
        self.verweigert(self.im_schritt("produkt", "regeln", NEU, "--pruefung", "gibt-es-nicht"), "pruefung_unbekannt")
        with self.als(None):
            self.ok(integration.produkt_regeln_mensch("gruender", "vom-gruender", ["unittest"], None))
        self.verweigert(self.im_schritt("produkt", "regeln", "vom-gruender", "--keine-pruefung"), "leeren_im_werkzeugschritt")
        self.assertEqual(self.register("vom-gruender")["pruefungen"], ["unittest"])
        self.assertEqual((self.register()["pruefungen"], self.register()["fachreviews"]), ([], []))
        self.assertEqual(self.decided("werkzeugschritt.produkt_regeln"), [])

    def test_s724_produkt_widerruf(self):
        """Widerrufstest (k11-33 Nr. 30): eingeschaltet wirkt der Schritt; der Gründer schaltet aus, derselbe Schritt verweigert."""
        self.entschieden(self.im_schritt("produkt", "anlegen", NEU))
        self.aus(werkzeugschritt.PRODUKT_ANLEGEN)
        self.verweigert(self.im_schritt("produkt", "regeln", NEU, "--pruefung", "unittest"), "werkzeugschritt_aus")
        self.verweigert(self.im_schritt("produkt", "anlegen", "zweites"), "werkzeugschritt_aus")
        self.assertEqual(self.register()["pruefungen"], [])
        self.assertFalse((self.home / "produkte" / "zweites").exists())


class S724Team(Basis):
    """k1 (b), Z. 426, Team: T-PO und T-AM aus den Blueprints des Repos, keine freien Rechte. Befund 1: Der Architekt baut im Topf weiterentwicklung seiner
    Einheit; den Plan setzt in der Fixture der Gründer (wie test_teams.TeamTest)."""

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 50))
        self.kennung = self.ein(werkzeugschritt.TEAM_ANLEGEN)
        self.schritt_id, self.da = self.begonnen()

    def test_s724_team_anlegen(self):
        daten = self.entschieden(self.architekt_ruft(*team_anlegen(), *self.im(self.schritt_id, self.da)))
        self.assertEqual((daten["id"], daten["po"], daten["am"]), ("A2", "a2-po", "a2-teamcoach"))
        m = kern.modell()
        self.assertEqual((m["teams"]["A2"]["quelle"], m["teams"]["A2"]["unit"]), ("laufzeit", "A"))
        for kennung in ("a2-po", "a2-teamcoach"):
            self.assertEqual(m["agents"][kennung].get("rechte") or [], [], "keine freien Rechte")
        eintrag = self.pruefe_eintrag("werkzeugschritt.team_anlegen", self.schritt_id, self.da, self.kennung)
        self.assertEqual((eintrag["daten"]["team"], eintrag["daten"]["einheit"]), ("A2", "A"))

    def test_s724_befund_team_legt_t_po_und_t_am_an(self):
        """Nachbesserung, Befund 1 (zweite Prüfung): Nur team_anlegen an, agent_anlegen aus. Das Team bringt genau seine zwei Agenten mit, T-PO und T-AM aus
        den Blueprints team-po und team-teamcoach, ohne freie Rechte und ohne Umsetzer; die Kettenzeile des Werkzeugschritts nennt sie unter `agenten`. Einen
        Umsetzer stellt weiter nur der eigene Schalter agent_anlegen ein. Am alten Stand fehlte `agenten` in der Kettenzeile: rot."""
        self.assertIsNone(self.schalter(werkzeugschritt.AGENT_ANLEGEN))
        vorher = set(kern.modell()["agents"])
        self.entschieden(self.architekt_ruft(*team_anlegen(), *self.im(self.schritt_id, self.da)))
        m = kern.modell()
        self.assertEqual(set(m["agents"]) - vorher, {"a2-po", "a2-teamcoach"})
        blueprints = {bp for bp, _, _ in hr.TEAM_BLUEPRINTS.values()}
        for kennung in ("a2-po", "a2-teamcoach"):
            agent = m["agents"][kennung]
            self.assertIn(agent["blueprint"].split("@")[0], blueprints)
            self.assertEqual((agent["team"], agent.get("rechte") or []), ("A2", []))
        self.assertEqual(m["teams"]["A2"]["umsetzung"], [])
        eintrag = self.pruefe_eintrag("werkzeugschritt.team_anlegen", self.schritt_id, self.da, self.kennung)
        self.assertEqual(eintrag["daten"]["agenten"], ["a2-po", "a2-teamcoach"])
        self.assertEqual(self.verweigert(self.architekt_ruft(*agent_anlegen("a2-texte-1"), *self.im(self.schritt_id, self.da)), "werkzeugschritt_aus")["befugnis"],
                         "agent_anlegen")
        self.assertEqual(set(kern.modell()["agents"]) - vorher, {"a2-po", "a2-teamcoach"})

    def test_s724_negativ_team(self):
        """Dieselben Prüfungen wie auf dem Weg des Menschen; der Agenten-Teil hat einen eigenen Schalter (E1) und bleibt aus."""
        for team, grund in (("B9", "team_id_ungueltig"), ("A1", "team_vergeben")):
            with self.subTest(team=team):
                self.verweigert(self.architekt_ruft(*team_anlegen(team), *self.im(self.schritt_id, self.da)), grund)
        self.assertEqual(self.verweigert(self.architekt_ruft(*agent_anlegen(), *self.im(self.schritt_id, self.da)), "werkzeugschritt_aus")["befugnis"],
                         "agent_anlegen")
        self.assertNotIn("A2", kern.modell()["teams"])
        self.assertEqual(self.decided("werkzeugschritt.team_anlegen", "werkzeugschritt.agent_anlegen"), [])

    def test_s724_team_widerruf(self):
        """Widerrufstest (k11-33 Nr. 31, Team)."""
        self.entschieden(self.architekt_ruft(*team_anlegen(), *self.im(self.schritt_id, self.da)))
        self.aus(werkzeugschritt.TEAM_ANLEGEN)
        self.verweigert(self.architekt_ruft(*team_anlegen("A3"), *self.im(self.schritt_id, self.da)), "werkzeugschritt_aus")
        self.assertNotIn("A3", kern.modell()["teams"])


class S724Agent(Basis):
    """k1 (b), Z. 426, Agent, E1 (Variante A): eigener Schalter agent_anlegen; nur Profile aus profile.py ohne Änderung (6.7). Befund 1: Topf wie S724Team."""

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 50))
        self.kennung = self.ein(werkzeugschritt.AGENT_ANLEGEN)
        self.schritt_id, self.da = self.begonnen()

    def test_s724_agent_anlegen(self):
        daten = self.entschieden(self.architekt_ruft(*agent_anlegen(), *self.im(self.schritt_id, self.da)))
        self.assertEqual(daten["id"], "a1-texte-9")
        agent = kern.modell()["agents"]["a1-texte-9"]
        self.assertEqual((agent["team"], agent["werkzeuge"], agent["rechte"]), ("A1", "umsetzung_text", []))
        self.assertIn(agent["werkzeuge"], profile.PROFILE)
        eintrag = self.pruefe_eintrag("werkzeugschritt.agent_anlegen", self.schritt_id, self.da, self.kennung)
        self.assertEqual((eintrag["daten"]["agent"], eintrag["daten"]["team"]), ("a1-texte-9", "A1"))
        innen = self.letzter("hr.agent_anlegen")
        self.assertEqual((innen["agent"], innen["fuer"]), (ARCHITEKT, "mensch:gruender"))

    def test_s724_negativ_nur_profile_der_vorlage(self):
        """Ein Profil ohne Vorlage bleibt verweigert (`profil_nicht_anlegbar`), auch ein Profil aus profile.py, das nicht anlegbar ist; profile.py bleibt."""
        self.assertLessEqual(set(hr.ANLEGBARE_PROFILE), set(profile.PROFILE))
        anderes = next(p for p in profile.PROFILE if p not in hr.ANLEGBARE_PROFILE)
        for werkzeuge in ("neues_profil", anderes, ""):
            with self.subTest(werkzeuge=werkzeuge):
                self.verweigert(self.architekt_ruft(*agent_anlegen(werkzeuge=werkzeuge), *self.im(self.schritt_id, self.da)), "profil_nicht_anlegbar")
        self.verweigert(self.architekt_ruft(*agent_anlegen(kennung="stabs-agent"), *self.im(self.schritt_id, self.da)), "id_vergeben")
        self.assertNotIn("a1-texte-9", kern.modell()["agents"])
        self.assertEqual(self.decided("werkzeugschritt.agent_anlegen", "hr.agent_anlegen"), [])

    def test_s724_agent_widerruf(self):
        """Widerrufstest (Agent, E1): Ausschalten ist der Widerruf; derselbe Schritt verweigert danach."""
        self.entschieden(self.architekt_ruft(*agent_anlegen(), *self.im(self.schritt_id, self.da)))
        self.aus(werkzeugschritt.AGENT_ANLEGEN)
        self.verweigert(self.architekt_ruft(*agent_anlegen("a1-texte-8"), *self.im(self.schritt_id, self.da)), "werkzeugschritt_aus")
        self.assertNotIn("a1-texte-8", kern.modell()["agents"])


class S724Befund1(Basis):
    """Nachbesserung, Befund 1: Team- und Agent-Anlage im Werkzeugschritt laufen mit dem Architekten als Erbauer, nicht auf dem Weg des Menschen. Es gelten
    der Topf weiterentwicklung (`budget`), die Grenze je Einheit (`teams_grenze`) und die Plattformen des Erbauers wie auf seinem Werkzeug hr.team_anlegen
    bzw. hr.agent_anlegen. Am alten Stand rief der Werkzeugschritt `team_anlegen_mensch`/`agent_anlegen_mensch` (wer None) und nahm jeden dieser Fälle an."""

    BESETZUNG = [{"rolle": "Texte", "faehigkeiten": ["texte_en"], "committet": False}]

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 50))
        self.ein(werkzeugschritt.TEAM_ANLEGEN)
        self.ein(werkzeugschritt.AGENT_ANLEGEN)
        self.schritt_id, self.da = self.begonnen()

    def topf_leer(self):
        self.lauf_buchen("r1", agent="a1-autor-1", topf="weiterentwicklung", kosten=100)
        self.assertLessEqual(controlling.rest_im_topf("A", "weiterentwicklung")["rest_eur"], 0)

    def test_s724_befund_team_ohne_budget(self):
        self.topf_leer()
        self.assertEqual(self.verweigert(self.architekt_ruft(*team_anlegen(), *self.im(self.schritt_id, self.da)), "budget")["topf"], "weiterentwicklung")
        with self.als_sitzung(ARCHITEKT):  # Gegenprobe: das eigene Werkzeug des Architekten verweigert denselben Fall
            self.nein(hr.team_anlegen("A3", "A", "Webauftritt", "Ihr baut den Webauftritt.", self.BESETZUNG), "budget")
        m = kern.modell()
        self.assertNotIn("A2", m["teams"])
        self.assertNotIn("a2-po", m["agents"])
        self.assertEqual(self.decided("werkzeugschritt.team_anlegen", "hr.team_anlegen"), [])

    def test_s724_befund_team_grenze_je_einheit(self):
        """Das Szenario des Befunds: Einheit A hat schon drei Teams aus dem Laufbetrieb (vom Gründer, für ihn gilt keine Grenze); das vierte verweigert."""
        with self.als(None):
            for team in ("A2", "A3", "A4"):
                self.ok(hr.team_anlegen_mensch("gruender", team, "A", "Webauftritt", "Ihr baut den Webauftritt.", self.BESETZUNG))
        daten = self.verweigert(self.architekt_ruft(*team_anlegen("A5"), *self.im(self.schritt_id, self.da)), "teams_grenze")
        self.assertEqual((daten["hoechstens"], daten["teams"]), (hr.TEAMS_LAUFZEIT_MAX, ["A2", "A3", "A4"]))
        m = kern.modell()
        self.assertNotIn("A5", m["teams"])
        self.assertNotIn("a5-po", m["agents"])
        self.assertEqual(self.decided("werkzeugschritt.team_anlegen"), [])

    def test_s724_befund_agent_ohne_budget(self):
        self.topf_leer()
        self.assertEqual(self.verweigert(self.architekt_ruft(*agent_anlegen(), *self.im(self.schritt_id, self.da)), "budget")["topf"], "weiterentwicklung")
        self.assertNotIn("a1-texte-9", kern.modell()["agents"])
        self.assertFalse((kern.overlay_ordner() / "a1-texte-9.json").exists())
        self.assertEqual(self.decided("werkzeugschritt.agent_anlegen", "hr.agent_anlegen"), [])

    def test_s724_befund_agent_mehr_plattformen_als_erbauer(self):
        """Ein Profil, das eine Plattform trägt, die der Architekt nicht hat (pruefung), legt er auch im Werkzeugschritt nicht an."""
        m = kern.modell()
        self.assertNotIn("pruefung", profile.plattformen(kern.profil_von(m["agents"][ARCHITEKT], m)))
        original = profile.PROFILE["umsetzung_text"]["plattformen"]
        profile.PROFILE["umsetzung_text"]["plattformen"] = original + ["pruefung"]
        self.addCleanup(lambda: profile.PROFILE["umsetzung_text"].__setitem__("plattformen", original))
        daten = self.verweigert(self.architekt_ruft(*agent_anlegen(), *self.im(self.schritt_id, self.da)), "mehr_plattformen_als_erbauer")
        self.assertEqual(daten["plattformen"], ["pruefung"])
        self.assertNotIn("a1-texte-9", kern.modell()["agents"])


class S724Pruefumgebung(Basis):
    """k1 (c), Z. 427 „Prüfumgebung bauen (6.9 Teil 1);“, ohne Netz aus einem lokalen Wheel; 6.9 Teil 2 (`austausch verbinden`) bleibt verweigert."""

    def setUp(self):
        super().setUp()
        self.quelle = self.quelle_und_sperre()
        self.kennung = self.ein(werkzeugschritt.PRUEFUMGEBUNG_BAUEN)
        self.schritt_id, self.da = self.begonnen()

    def bauen(self, *mehr):
        return self.architekt_ruft("pruefumgebung", "bauen", "--quelle", self.quelle, *mehr, *self.im(self.schritt_id, self.da))

    def test_s724_pruefumgebung_bauen(self):
        daten = self.entschieden(self.bauen())
        self.assertEqual((daten["umgebung"], daten["pakete"], daten["werkzeugschritt"]), ("pruefumgebung", ["coaseprobe==1.0"], self.schritt_id))
        self.assertTrue(pruefumgebung.zustand()["ok"])
        eintrag = self.pruefe_eintrag("werkzeugschritt.pruefumgebung_bauen", self.schritt_id, self.da, self.kennung)
        self.assertEqual(eintrag["daten"]["umgebung"], "pruefumgebung")
        self.assertEqual(self.letzter("pruefumgebung.bauen")["agent"], ARCHITEKT)

    def test_s724_negativ_pruefumgebung_und_austausch(self):
        self.verweigert(self.bauen("--python", "2.7"), "python_ungueltig")
        self.assertFalse(pruefumgebung.ordner().exists())
        remote = kern.konfiguration().get("austausch_remote")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ende:
            self.architekt_ruft("austausch", "verbinden", "/tmp/x.git", *self.im(self.schritt_id, self.da))
        self.assertEqual(ende.exception.code, 2, "austausch verbinden kennt keinen Werkzeugschritt (6.9 Teil 2)")
        self.verweigert(self.architekt_ruft("austausch", "verbinden", "/tmp/x.git", "--als", "architekt", "--dauerauftrag", self.da), "ausserhalb_dauerauftrag")
        self.assertEqual(kern.konfiguration().get("austausch_remote"), remote)

    def test_s724_pruefumgebung_widerruf(self):
        """Widerrufstest (k11-33 Nr. 32)."""
        self.aus(werkzeugschritt.PRUEFUMGEBUNG_BAUEN)
        self.verweigert(self.bauen(), "werkzeugschritt_aus")
        self.assertFalse(pruefumgebung.ordner().exists())
        self.ein(werkzeugschritt.PRUEFUMGEBUNG_BAUEN)
        self.entschieden(self.bauen())
        self.aus(werkzeugschritt.PRUEFUMGEBUNG_BAUEN)
        self.verweigert(self.bauen(), "werkzeugschritt_aus")
        self.assertEqual(len(self.decided("werkzeugschritt.pruefumgebung_bauen")), 1)


class S724Kriterium(Wege, tz.AuswertungTest):
    """k1 (d), Z. 428 „Kriterium-Ergebnis eintragen (3.4).“: derselbe einzige Schreibweg; an einem Zielkriterium mit Pflichttestliste gelten die Weigerungen aus
    S-721 unverändert (k1 hat eine Pflichttestliste, k2 nicht)."""

    def setUp(self):
        super().setUp()
        self.kennung = self.ein(werkzeugschritt.KRITERIUM_ERGEBNIS)
        self.schritt_id, self.da = self.begonnen()

    def ergebnis(self, schluessel="k1", status="erfuellt"):
        return self.architekt_ruft("kriterium", "ergebnis", self.ziel, schluessel, "--status", status, "--beleg", self.schritt_id,
                                   *self.im(self.schritt_id, self.da))

    def zeilen(self, schluessel):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM kriterium_ergebnisse WHERE eintrag = ? AND schluessel = ? ORDER BY rowid", (self.ziel, schluessel)))

    def test_s724_kriterium_ergebnis(self):
        self.entschieden(self.ergebnis("k2"))
        self.assertEqual([z["status"] for z in self.zeilen("k2")], ["erfuellt"])
        eintrag = self.pruefe_eintrag("werkzeugschritt.kriterium_ergebnis", self.schritt_id, self.da, self.kennung)
        self.assertEqual((eintrag["daten"]["eintrag"], eintrag["daten"]["schluessel"], eintrag["daten"]["status"]), (self.ziel, "k2", "erfuellt"))
        self.assertEqual(self.letzter("backlog.kriterium_ergebnis")["agent"], ARCHITEKT)

    def test_s724_kriterium_aus_der_auswertung(self):
        self.messen()
        self.entschieden(self.ergebnis())
        self.assertEqual([z["status"] for z in self.zeilen("k1")], ["erfuellt"])
        self.assertIn("auswertung", self.letzter("backlog.kriterium_ergebnis")["daten"])

    def test_s724_negativ_auswertung_fehlt(self):
        for status in ("erfuellt", "nicht_erfuellt"):
            with self.subTest(status=status):
                self.assertEqual(self.verweigert(self.ergebnis(status=status), "auswertung_fehlt")["kriterium"], f"{self.ziel}:k1")
        self.assertEqual(self.zeilen("k1"), [])
        self.assertEqual([e for e in self.kette() if e["art"] == "werkzeugschritt.kriterium_ergebnis" and e["ergebnis"] == "DECIDED"], [])

    def test_s724_negativ_auswertung_abweichend(self):
        self.messen(tz.ROT, "rot")
        self.assertEqual(self.verweigert(self.ergebnis(), "auswertung_abweichend")["auswertung"], "nicht_erfuellt")
        self.messen()
        self.verweigert(self.ergebnis(status="nicht_erfuellt"), "auswertung_abweichend")
        self.assertEqual(self.zeilen("k1"), [])

    def test_s724_kriterium_widerruf(self):
        """Widerrufstest (k11-33 Nr. 33)."""
        self.entschieden(self.ergebnis("k2"))
        self.aus(werkzeugschritt.KRITERIUM_ERGEBNIS)
        self.verweigert(self.ergebnis("k2", "offen"), "werkzeugschritt_aus")
        self.assertEqual([z["status"] for z in self.zeilen("k2")], ["erfuellt"])


class S724Guard(Wege, GuardTest):
    """Z. 1452 je Teil: Innerhalb des Werkzeugschritts verweigert der Guard dem Architekten git push (`git_push`) und PR (`verboten_gh`)."""

    def im_werkzeugschritt(self, befugnis):
        self.ein(befugnis)
        schritt, _ = self.begonnen()
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status, bedient_von, wirkung FROM aussenschritte WHERE id = ?", (schritt,)).fetchone()[:],
                             ("in_arbeit", ARCHITEKT, "keine"))
        for weg in (self.als, self.als_sitzung):
            with weg(ARCHITEKT):
                self.alle_gesperrt(["git push", "git push origin main", f"git -C produkte/{NEU} push origin main"], "git_push")
                self.alle_gesperrt(["gh pr create --fill", "gh pr merge 1", "gh"], "verboten_gh")

    def test_s724_produkt_push_und_pr_verweigert(self):
        self.im_werkzeugschritt(werkzeugschritt.PRODUKT_ANLEGEN)

    def test_s724_team_push_und_pr_verweigert(self):
        self.im_werkzeugschritt(werkzeugschritt.TEAM_ANLEGEN)

    def test_s724_agent_push_und_pr_verweigert(self):
        self.im_werkzeugschritt(werkzeugschritt.AGENT_ANLEGEN)

    def test_s724_pruefumgebung_push_und_pr_verweigert(self):
        self.im_werkzeugschritt(werkzeugschritt.PRUEFUMGEBUNG_BAUEN)

    def test_s724_kriterium_push_und_pr_verweigert(self):
        self.im_werkzeugschritt(werkzeugschritt.KRITERIUM_ERGEBNIS)


class S724Register(Basis):
    """Z. 1458 und (d) der Rechte-Regel: die Handlungen in der Handlungsliste, im Register k11-widerruf und in den Registern der Wege."""

    def test_s724_handlungen_und_register(self):
        import test_kette_felder as kf
        self.assertLessEqual(set(ARTEN), set(kf.HANDLUNGEN))
        self.assertEqual(werkzeugschritt.HANDLUNGEN_S724, {"produkt.anlegen": "produkt_anlegen", "produkt.regeln": "produkt_anlegen",
                                                           "team.anlegen": "team_anlegen", "team.einstellen": "agent_anlegen",
                                                           "pruefumgebung.bauen": "pruefumgebung_bauen", "kriterium.ergebnis": "kriterium_ergebnis"})
        self.assertEqual(werkzeugschritt.HANDLUNGEN, {"produkt.richten": "git_richten", "produkt.integrieren": "integrieren", "produkt.uebernahme": "uebernahme"})
        self.assertIn("werkzeugschritt.schalten", handlung_weg.CLI_NUR_GRUENDER)
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["werkzeugschritt:_schalten"])
        self.assertIn("team.einstellen", handlung_weg.CLI_NUR_TERMINAL)
        for handlung in werkzeugschritt.HANDLUNGEN_S724:
            self.assertNotIn(handlung, dauerauftrag.HANDLUNGEN)
        self.assertEqual([p for p in profile.werkzeug_positivliste() for w in profile.werkzeug_positivliste()[p] if "werkzeugschritt" in w], [],
                         "kein MCP-Werkzeug")


# --- Nachbesserung (zweite Prüfung): Befunde 2 bis 4 -------------------------------------------------------------------------------------------------------

BESETZUNG = [{"rolle": "Texte", "faehigkeiten": ["texte_en"], "committet": False}]


def dazwischen(eingriff):
    """Für Befund 2: `eingriff` nach der Prüfung in `werkzeugschritt._im_schritt` und vor der Wirkung, wie ein Gründer, der in diesem Augenblick im eigenen
    Terminal ausschaltet oder den Dauerauftrag widerruft (`schalter_aus`, `widerrufen` aus test_s723_werkzeugschritte)."""
    original = werkzeugschritt._im_schritt

    def im_schritt(*argumente, **benannt):
        ergebnis = original(*argumente, **benannt)
        eingriff()
        return ergebnis

    return mock.patch.object(werkzeugschritt, "_im_schritt", im_schritt)


@contextlib.contextmanager
def prozesse():
    """Für Befund 3: jeder Prozess, den die Plattform während des Blocks startet (`subprocess.Popen`, darüber auch `subprocess.run`), als Liste der Argumente."""
    gesehen, original = [], subprocess.Popen

    class Spion(original):
        def __init__(self, args, *argumente, **benannt):
            gesehen.append([str(a) for a in args] if isinstance(args, (list, tuple)) else str(args).split())
            super().__init__(args, *argumente, **benannt)

    with mock.patch.object(subprocess, "Popen", Spion):
        yield gesehen


def nach_aussen(gesehen):
    """Die Aufrufe von `git push` (auch `send-pack`) und von `gh`, gleich mit welchen Optionen davor."""
    return [a for a in gesehen if a and ((os.path.basename(a[0]) == "git" and any(t in ("push", "send-pack") for t in a[1:]))
                                        or os.path.basename(a[0]) == "gh")]


class S724Befund2(Basis):
    """Befund 2: Wirkung und Nachweis des Werkzeugschritts in einer Transaktion, Schalter, Werkzeugschritt und Dauerauftrag noch einmal unter ihrer Sperre
    (wie S-723 Befund 3). Am alten Stand schrieb die innere Funktion in ihrer eigenen Transaktion, und der Nachweis `werkzeugschritt.*` kam danach ohne `db`:
    Scheiterte er, blieb die Wirkung ohne ihn; ein Ausschalten oder Widerruf nach `_im_schritt` hielt die Wirkung nicht auf (DECIDED). Jeder Test hier ist dort rot."""

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 50))
        self.schritt_id, self.da = self.begonnen()

    def cli(self, *befehl):
        return self.architekt_ruft(*befehl, *self.im(self.schritt_id, self.da))

    def nachweis_scheitert(self, befugnis, art, befehl, unveraendert):
        """Scheitert der Nachweis `art`, fällt die Wirkung weg (Tabellen, Dateien, Modell); danach wirkt derselbe Schritt wie sonst. Die Zeile der inneren
        Funktion, die vorher in die Kette ging, bleibt dort stehen: Die Kette ist eine nur anhängende Datei (`kern.nachweis`), wie bei S-723 Befund 3."""
        self.ein(befugnis)
        with scheitert(art):
            self.verweigert(self.cli(*befehl), "interner_fehler")
        unveraendert()
        self.assertEqual(self.decided(art), [])
        self.entschieden(self.cli(*befehl))
        self.assertEqual(len(self.decided(art)), 1)

    def unter_sperre(self, befugnis, befehl, unveraendert, innen):
        """Schaltet der Gründer nach `_im_schritt` aus oder widerruft er den Dauerauftrag, verweigert der Schritt unter der Sperre, vor der Wirkung."""
        for eingriff, grund in ((lambda: schalter_aus(befugnis), "werkzeugschritt_aus"), (lambda: widerrufen(self.da), "dauerauftrag_widerrufen")):
            with self.subTest(grund=grund):
                self.ein(befugnis)
                with dazwischen(eingriff):
                    self.verweigert(self.cli(*befehl), grund)
                unveraendert()
                self.assertEqual(self.decided(innen), [])

    def kein_produkt(self):
        self.assertFalse((self.home / "produkte" / NEU).exists())
        self.assertIsNone(self.register())

    def leeres_register(self):
        self.assertEqual(self.register()["pruefungen"], [])

    def kein_team(self):
        m = kern.modell()
        self.assertNotIn("A2", m["teams"])
        self.assertFalse({"a2-po", "a2-teamcoach"} & set(m["agents"]))

    def kein_agent(self):
        self.assertNotIn("a1-texte-9", kern.modell()["agents"])
        self.assertFalse((kern.overlay_ordner() / "a1-texte-9.json").exists())

    def keine_umgebung(self):
        self.assertFalse(pruefumgebung.ordner().exists())

    def neues_produkt(self):
        self.ein(werkzeugschritt.PRODUKT_ANLEGEN)
        self.entschieden(self.cli("produkt", "anlegen", NEU))

    def test_s724_befund_produkt_anlegen_nachweis_in_derselben_transaktion(self):
        """Das Szenario des Befunds: Danach steht kein produkte/neu ohne Nachweis da; `regeln` im selben Schritt geht nach dem zweiten Versuch."""
        self.nachweis_scheitert(werkzeugschritt.PRODUKT_ANLEGEN, "werkzeugschritt.produkt_anlegen", ("produkt", "anlegen", NEU), self.kein_produkt)
        self.entschieden(self.cli("produkt", "regeln", NEU, "--pruefung", "unittest"))

    def test_s724_befund_produkt_anlegen_unter_sperre(self):
        self.unter_sperre(werkzeugschritt.PRODUKT_ANLEGEN, ("produkt", "anlegen", NEU), self.kein_produkt, "integration.produkt_anlegen")

    def test_s724_befund_produkt_regeln_nachweis_in_derselben_transaktion(self):
        self.neues_produkt()
        self.nachweis_scheitert(werkzeugschritt.PRODUKT_ANLEGEN, "werkzeugschritt.produkt_regeln", ("produkt", "regeln", NEU, "--pruefung", "unittest"),
                                self.leeres_register)
        self.assertEqual(self.register()["pruefungen"], ["unittest"])

    def test_s724_befund_produkt_regeln_unter_sperre(self):
        self.neues_produkt()
        self.unter_sperre(werkzeugschritt.PRODUKT_ANLEGEN, ("produkt", "regeln", NEU, "--pruefung", "unittest"), self.leeres_register,
                          "integration.produkt_regeln")

    def test_s724_befund_team_nachweis_in_derselben_transaktion(self):
        self.nachweis_scheitert(werkzeugschritt.TEAM_ANLEGEN, "werkzeugschritt.team_anlegen", team_anlegen(), self.kein_team)

    def test_s724_befund_team_unter_sperre(self):
        self.unter_sperre(werkzeugschritt.TEAM_ANLEGEN, team_anlegen(), self.kein_team, "hr.team_anlegen")

    def test_s724_befund_agent_nachweis_in_derselben_transaktion(self):
        self.nachweis_scheitert(werkzeugschritt.AGENT_ANLEGEN, "werkzeugschritt.agent_anlegen", agent_anlegen(), self.kein_agent)

    def test_s724_befund_agent_unter_sperre(self):
        self.unter_sperre(werkzeugschritt.AGENT_ANLEGEN, agent_anlegen(), self.kein_agent, "hr.agent_anlegen")

    def test_s724_befund_pruefumgebung_nachweis_in_derselben_transaktion(self):
        quelle = self.quelle_und_sperre()
        self.nachweis_scheitert(werkzeugschritt.PRUEFUMGEBUNG_BAUEN, "werkzeugschritt.pruefumgebung_bauen", ("pruefumgebung", "bauen", "--quelle", quelle),
                                self.keine_umgebung)
        self.assertTrue(pruefumgebung.zustand()["ok"])

    def test_s724_befund_pruefumgebung_unter_sperre(self):
        quelle = self.quelle_und_sperre()
        self.unter_sperre(werkzeugschritt.PRUEFUMGEBUNG_BAUEN, ("pruefumgebung", "bauen", "--quelle", quelle), self.keine_umgebung, "pruefumgebung.bauen")


class S724BefundKriterium(Wege, tz.AuswertungTest):
    """Befund 2 und 3 für (d) an einem Zielkriterium ohne Pflichttestliste (k2), Aufbau wie S724Kriterium."""

    def setUp(self):
        super().setUp()
        self.ein(werkzeugschritt.KRITERIUM_ERGEBNIS)
        self.schritt_id, self.da = self.begonnen()

    def ergebnis(self):
        return self.architekt_ruft("kriterium", "ergebnis", self.ziel, "k2", "--status", "erfuellt", "--beleg", self.schritt_id, *self.im(self.schritt_id, self.da))

    def zeilen(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM kriterium_ergebnisse WHERE eintrag = ? AND schluessel = 'k2'", (self.ziel,)).fetchone()[0]

    def decided(self, *arten):
        return [e for e in self.kette() if e["art"] in arten and e["ergebnis"] == "DECIDED"]

    def test_s724_befund_kriterium_nachweis_in_derselben_transaktion(self):
        """Befund 2. Am alten Stand stand die Zeile in kriterium_ergebnisse ohne den Nachweis des Schritts: rot."""
        with scheitert("werkzeugschritt.kriterium_ergebnis"):
            self.verweigert(self.ergebnis(), "interner_fehler")
        self.assertEqual(self.zeilen(), 0)
        self.assertEqual(self.decided("werkzeugschritt.kriterium_ergebnis"), [])
        self.entschieden(self.ergebnis())
        self.assertEqual(self.zeilen(), 1)

    def test_s724_befund_kriterium_unter_sperre(self):
        """Befund 2. Am alten Stand schrieb der Schritt trotz Ausschalten oder Widerruf nach `_im_schritt` (DECIDED): rot."""
        for eingriff, grund in ((lambda: schalter_aus(werkzeugschritt.KRITERIUM_ERGEBNIS), "werkzeugschritt_aus"),
                                (lambda: widerrufen(self.da), "dauerauftrag_widerrufen")):
            with self.subTest(grund=grund):
                self.ein(werkzeugschritt.KRITERIUM_ERGEBNIS)
                with dazwischen(eingriff):
                    self.verweigert(self.ergebnis(), grund)
                self.assertEqual(self.zeilen(), 0)
                self.assertEqual(self.decided("backlog.kriterium_ergebnis"), [])

    def test_s724_befund_kriterium_ohne_push_und_pr(self):
        """Befund 3 für (d): Der Schritt startet keinen Prozess mit git push oder gh."""
        with prozesse() as gesehen:
            self.entschieden(self.ergebnis())
        self.assertEqual(nach_aussen(gesehen), [])


class S724Befund3(Basis):
    """Befund 3 (Z. 1452): S724Guard prüft den Guard am Bash des Architekten. Diese Tests prüfen den Weg, den der Guard nicht sieht: Die Plattform selbst startet
    im Werkzeugschritt keinen Prozess mit `git push` oder `gh` (etwa über `integration._git`). Der Spion sieht jeden Prozess über `subprocess.Popen`;
    `test_s724_befund_spion_sieht_push_und_pr` zeigt, dass ein solcher Aufruf rot würde (trennscharf). Am alten Stand sind diese Tests rot, weil
    `werkzeugschritt.BEFUGNISSE_S724` und die Wege fehlen, und am neuen nur, wenn ein Schritt nach außen pusht."""

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 50))
        self.schritt_id, self.da = self.begonnen()

    def ohne_push(self, befugnis, *befehle):
        self.ein(befugnis)
        with prozesse() as gesehen:
            for befehl in befehle:
                self.entschieden(self.architekt_ruft(*befehl, *self.im(self.schritt_id, self.da)))
        self.assertEqual(nach_aussen(gesehen), [])
        return gesehen

    def test_s724_befund_spion_sieht_push_und_pr(self):
        repo = kern.home()
        with prozesse() as gesehen:
            integration._git(repo, "push", "--porcelain", "nirgendwo")
            with contextlib.suppress(OSError):
                subprocess.run(["gh", "pr", "create", "--fill"], capture_output=True, check=False)
        self.assertEqual([a[0] for a in nach_aussen(gesehen)][-1:], ["gh"])
        self.assertEqual(len(nach_aussen(gesehen)), 2, gesehen)

    def test_s724_befund_produkt_ohne_push_und_pr(self):
        gesehen = self.ohne_push(werkzeugschritt.PRODUKT_ANLEGEN, ("produkt", "anlegen", NEU), ("produkt", "regeln", NEU, "--pruefung", "unittest"))
        self.assertTrue(any(os.path.basename(a[0]) == "git" for a in gesehen), "der Spion sieht die Aufrufe von git beim Anlegen")

    def test_s724_befund_team_ohne_push_und_pr(self):
        self.ohne_push(werkzeugschritt.TEAM_ANLEGEN, team_anlegen())

    def test_s724_befund_agent_ohne_push_und_pr(self):
        self.ohne_push(werkzeugschritt.AGENT_ANLEGEN, agent_anlegen())

    def test_s724_befund_pruefumgebung_ohne_push_und_pr(self):
        gesehen = self.ohne_push(werkzeugschritt.PRUEFUMGEBUNG_BAUEN, ("pruefumgebung", "bauen", "--quelle", self.quelle_und_sperre()))
        self.assertTrue(gesehen, "der Spion sieht venv und pip")


class S724Befund4(Basis):
    """Befund 4: Widerruf je Handlung auf beiden Wegen des Gründers (Schalter aus, Dauerauftrag widerrufen), geprüft an der Funktion des Schritts selbst, nach
    `werkzeugschritt.weg`. So zeigt der Test für jeden Teil, dass `_im_schritt` (und die Sperre) den Dauerauftrag prüft, nicht nur `weg` am Aufruf der CLI.
    Widerrufstest des Eintrags „Einschalten der Schalter“ in der Datei internes Dokument unter k11-widerruf.d."""

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 50))
        self.quelle = self.quelle_und_sperre()
        self.ziel = self.ziel_bereit()

    def kontext(self, handlung, schritt, da):
        """Der Kontext, den die CLI nach `werkzeugschritt.weg` für den Rest des Aufrufs setzt (wie test_kette_felder.Werkzeug)."""
        with self.architekt_sitzung(), kern.im_kontext(kern.plattform_kontext("cli")):
            return self.ok(werkzeugschritt.weg(handlung, als="architekt", werkzeugschritt=schritt, dauerauftrag_id=da))["kontext"]

    @contextlib.contextmanager
    def darin(self, kontext):
        with self.architekt_sitzung(), kern.im_kontext(kontext):
            yield

    def aufruf(self, handlung, produkt, schritt):
        return {"produkt.anlegen": lambda: werkzeugschritt.produkt_anlegen("zweites"),
                "produkt.regeln": lambda: werkzeugschritt.produkt_regeln(produkt, ["unittest"]),
                "team.anlegen": lambda: werkzeugschritt.team_anlegen("A2", "A", "Webauftritt", "Ihr baut den Webauftritt.", BESETZUNG),
                "team.einstellen": lambda: werkzeugschritt.agent_anlegen("a1-texte-9", "A1", "", "Texte schreiben", "Du schreibst.", werkzeuge="umsetzung_text"),
                "pruefumgebung.bauen": lambda: werkzeugschritt.pruefumgebung_bauen(self.quelle),
                "kriterium.ergebnis": lambda: werkzeugschritt.kriterium_ergebnis(self.ziel, "k1", "erfuellt", schritt)}[handlung]()

    def test_s724_befund_widerruf_schalter_und_dauerauftrag(self):
        self.assertEqual(set(werkzeugschritt.HANDLUNGEN_S724.values()), set(TEILE))
        for widerruf, grund in (("dauerauftrag", "dauerauftrag_widerrufen"), ("schalter", "werkzeugschritt_aus")):
            for handlung, befugnis in werkzeugschritt.HANDLUNGEN_S724.items():
                with self.subTest(widerruf=widerruf, handlung=handlung):
                    self.ein(befugnis)
                    schritt, da = self.begonnen()
                    produkt = f"neu-{widerruf}"
                    if handlung == "produkt.regeln":
                        self.entschieden(self.architekt_ruft("produkt", "anlegen", produkt, *self.im(schritt, da)))
                    kontext = self.kontext(handlung, schritt, da)
                    if widerruf == "dauerauftrag":
                        with self.als(None):
                            self.ok(dauerauftrag.widerrufen_mensch("gruender", da, "Befund 4"))
                    else:
                        self.aus(befugnis)
                    with self.darin(kontext):
                        self.nein(self.aufruf(handlung, produkt, schritt), grund)
        m = kern.modell()
        self.assertFalse((self.home / "produkte" / "zweites").exists())
        for produkt in ("neu-dauerauftrag", "neu-schalter"):
            self.assertEqual(self.register(produkt)["pruefungen"], [])
        self.assertNotIn("A2", m["teams"])
        self.assertFalse({"a2-po", "a2-teamcoach", "a1-texte-9"} & set(m["agents"]))
        self.assertFalse(pruefumgebung.ordner().exists())
        self.assertEqual(self.zahl("SELECT COUNT(*) FROM kriterium_ergebnisse"), 0)
        self.assertEqual(len(self.decided("werkzeugschritt.produkt_anlegen")), 2)
        self.assertEqual(self.decided(*(a for a in ARTEN if a != "werkzeugschritt.produkt_anlegen"), "integration.produkt_regeln", "hr.team_anlegen",
                                      "hr.agent_anlegen", "pruefumgebung.bauen", "backlog.kriterium_ergebnis"), [])
