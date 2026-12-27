"""S-479 (Z-38 A-k5, SV-24, Träger k5-Mandatsblock, MP-b, FV-5; E-5, D-12; Feature F-176): Mandatsblock des Architekten in Daten, Abgleich Block gleich Code,
unwirksam bis zum Schalter des Gründers (Zielentwurf 20261122T1700, Z. 430 bis 441, 1707 bis 1715).

k1, Teilaussagen:
- (a) Der Block ist gebaut und gleich `dauerauftrag.HANDLUNGEN`, 0 Abweichungen in beide Richtungen; HANDLUNGEN bleibt ein Literal im Code: `S479Block`.
- (b) `story besetzen` steht nie im Block: `S479Block.test_story_besetzen_nicht_im_block_des_architekten` (Name aus dem Zielentwurf, Z. 440, 1711).
- (c) Unwirksam bis zur Erteilung: Schalter des Gründers, ausgeliefert aus, kein Agentenweg setzt ihn: `S479Schalter`.
- (d) Wirkung nur einschränkend, eingeschaltet nur in der Fixture (Block ∩ HANDLUNGEN, fail-closed bei unlesbarem Block; Weg C und Terminal gleich): `S479Wirkung`.
- Guard: `S479Guard`. Widerrufstest im Register k11-widerruf (internes Dokument): `S479Schalter.test_s479_mandatsblock_widerruf`.
Antrag der Art regel und Meldung `SV-24-Antrag` stellt der Stab in der laufenden Firma, nicht dieser Code. Am alten Stand fehlt `mandatsblock`: Jeder Test dieser
Datei ist dort rot."""
import ast
import importlib.util
import json
import os
from contextlib import contextmanager
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest
from test_architektweg import UMFANG_058, WegTest
from test_handlung_weg import architekt

import dauerauftrag
import freigabe
import kern
import mandatsblock
import nachweis

REPO = PLATTFORMEN_ORDNER.parent
STAB = "stabs-agent"
ARCHITEKT = "unternehmensarchitekt"
ANDERE = ("unternehmensarchitekt", "einheit-a-po", "a1-po", "a1-autor-1")
GRUND = "Entscheidung des Gründers: Antrag A-12 der Art regel erteilt im Einspieltermin 0.18.7"
UMFANG_ALLE = UMFANG_058 + ",story.entsperren,feature.verwerfen"


def handlungen_aus_dem_code():
    """HANDLUNGEN aus dauerauftrag.py per ast, wie `operator/werkzeuge/messregeln.py` (`grundmenge`): nur ein Literal-Tupel zählt."""
    baum = ast.parse((PLATTFORMEN_ORDNER / "dauerauftrag.py").read_text(encoding="utf-8"))
    [knoten] = [k for k in baum.body if isinstance(k, ast.Assign) and [getattr(z, "id", "") for z in k.targets] == ["HANDLUNGEN"]]
    assert isinstance(knoten.value, ast.Tuple) and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in knoten.value.elts), "kein Literal"
    return tuple(ast.literal_eval(knoten.value))


def messregeln():
    spec = importlib.util.spec_from_file_location("messregeln_s479", REPO / "operator" / "werkzeuge" / "messregeln.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class Aufbau(WegTest):
    def block(self, liste=None, roh=None):
        """Ein Block in der Fixture (Datei im Home des Tests), statt model/mandatsblock.json; der ausgelieferte bleibt unberührt."""
        pfad = self.home / "mandatsblock-fixture.json"
        if roh is None:
            roh = json.dumps({"version": 1, "hinweis": "Fixture S-479", "unternehmensarchitekt": list(liste)})
        pfad.write_text(roh, encoding="utf-8")
        return mock.patch.object(mandatsblock, "DATEI", pfad)

    def schalten(self, an=True, grund=GRUND, mensch="gruender"):
        with self.als(None):
            return (mandatsblock.einschalten_mensch if an else mandatsblock.ausschalten_mensch)(mensch, grund)

    def ein(self):
        return self.ok(self.schalten())["id"]

    def aus(self):
        return self.ok(self.schalten(an=False, grund="Befund"))["id"]

    def schalter(self):
        with kern.lesen() as db:
            return mandatsblock.schalter(db)

    def zeilen(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM mandatsblock_schalter").fetchone()[0]

    def deckender(self, handlung):
        with kern.lesen() as db:
            return dauerauftrag.deckender(db, handlung)

    def weg(self, handlung, kennung="DA-1"):
        """Der Weg des Architekten mit Dauerauftrag, wie die CLI ihn vor dem Befehl prüft."""
        with self.architekt_sitzung(), kern.im_kontext(kern.plattform_kontext("cli")):
            return dauerauftrag.als_architekt(handlung, dauerauftrag=kennung)

    def schritt(self):
        self.schritte = getattr(self, "schritte", 0) + 1
        return self.ok(self.anlegen("stabs-agent", self.story, art="probe", zweck=f"Probeschritt {self.schritte} für S-479"))["id"]

    def ablehnen(self, schritt, *grundlage):
        with self.architekt_sitzung():
            return self.firma("aussen", "ablehnen", schritt, "--grund", "nicht nötig", *grundlage)

    @contextmanager
    def im_lauf(self, agent=STAB, run="L-479"):
        """Ein Lauf, wie der Launcher ihn führt (Muster test_s725_stab_verben): `prozess.json` mit der PID des Testprozesses."""
        kern._VOM_LAUNCHER.clear()
        datei = kern.laufzeit() / "laeufe" / run / "prozess.json"
        datei.parent.mkdir(parents=True, exist_ok=True)
        kern.json_schreiben(datei, {"run": run, "agent": agent, "launcher_pid": os.getpid()})
        try:
            with mock.patch.dict(os.environ, {"COASE_AGENT": agent, "COASE_RUN": run}), kern.im_kontext(None):
                yield
        finally:
            datei.unlink()
            kern._VOM_LAUNCHER.clear()

    @contextmanager
    def in_sitzung(self, agent=STAB, sitzung="s-479"):
        """Die Stab-Sitzung (`./firma stab`), wie test_s725_stab_verben."""
        kern._VOM_LAUNCHER.clear()
        datei = kern.laufzeit() / "sitzungen_aktiv" / f"{sitzung}.json"
        datei.parent.mkdir(parents=True, exist_ok=True)
        kern.json_schreiben(datei, {"agent": agent, "sitzung": sitzung, "launcher_pid": os.getpid()})
        try:
            with self.als_sitzung(agent), mock.patch.dict(os.environ, {"COASE_SITZUNG": sitzung}), kern.im_kontext(None):
                yield
        finally:
            datei.unlink()
            kern._VOM_LAUNCHER.clear()


class S479Block(FirmaTest):
    """k1 (a), (b): Der Block in den Daten, gleich dem Code."""

    def test_s479_block_gleich_handlungen_in_beide_richtungen(self):
        """Pflichttest k5-Mandatsblock: Block = HANDLUNGEN, 0 Abweichungen in beide Richtungen. HANDLUNGEN per ast wie `messregeln.grundmenge`."""
        block = mandatsblock.laden()
        code = handlungen_aus_dem_code()
        self.assertEqual(mandatsblock.abgleich(block, code), {"nur_im_block": [], "nur_im_code": []})
        self.assertEqual(set(block), set(dauerauftrag.HANDLUNGEN))
        self.assertEqual(len(block), len(code))
        self.assertEqual(set(block), messregeln().grundmenge(REPO)["handlungen"])

    def test_s479_negativ_abweichung_in_beide_richtungen(self):
        code = handlungen_aus_dem_code()
        self.assertEqual(mandatsblock.abgleich((*code, "story.besetzen"), code), {"nur_im_block": ["story.besetzen"], "nur_im_code": []})
        self.assertEqual(mandatsblock.abgleich(code[1:], code), {"nur_im_block": [], "nur_im_code": [code[0]]})
        self.assertEqual(mandatsblock.abgleich(("x.y",), ("a.b",)), {"nur_im_block": ["x.y"], "nur_im_code": ["a.b"]})

    def test_story_besetzen_nicht_im_block_des_architekten(self):
        """Zielentwurf Z. 440, 1711: `story besetzen` steht nie im Block des Architekten, in keiner Schreibweise, und nicht im Code."""
        block = mandatsblock.laden()
        for name in ("story.besetzen", "story besetzen", "story_besetzen", "besetzen"):
            with self.subTest(name=name):
                self.assertNotIn(name, block)
                self.assertNotIn(name, dauerauftrag.HANDLUNGEN)
        self.assertEqual([h for h in block if "besetzen" in h], [])

    def test_s479_handlungen_bleibt_literal_und_quelle_ist_der_code(self):
        """A2: HANDLUNGEN bleibt ein Literal-Tupel in dauerauftrag.py; kein Modul lädt es aus dem Block, der Block liest den Code nicht."""
        self.assertEqual(handlungen_aus_dem_code(), dauerauftrag.HANDLUNGEN)
        baum = ast.parse((PLATTFORMEN_ORDNER / "mandatsblock.py").read_text(encoding="utf-8"))
        importe = {a.name for k in ast.walk(baum) if isinstance(k, (ast.Import, ast.ImportFrom)) for a in k.names}
        self.assertNotIn("dauerauftrag", importe)
        self.assertEqual([k for k in ast.walk(baum) if (isinstance(k, ast.Name) and k.id == "HANDLUNGEN") or (isinstance(k, ast.Attribute) and k.attr == "HANDLUNGEN")],
                         [], "mandatsblock liest HANDLUNGEN nicht und setzt es nicht")
        self.assertEqual(mandatsblock.DATEI, REPO / "model" / "mandatsblock.json")
        daten = json.loads(mandatsblock.DATEI.read_text(encoding="utf-8"))
        for zeichen in ("S-479", "SV-24", "E-5", "D-12", "0.18.7"):
            self.assertIn(zeichen, daten["hinweis"])

    def test_s479_negativ_ungueltiger_block(self):
        gut = {"version": 1, "hinweis": "h", "unternehmensarchitekt": ["verwerfen"]}
        pfad = self.home / "block.json"
        faelle = ("kein json", "[]", json.dumps({**gut, "version": 2}), json.dumps({**gut, "version": True}), json.dumps({**gut, "hinweis": " "}),
                  json.dumps({**gut, "unternehmensarchitekt": []}), json.dumps({**gut, "unternehmensarchitekt": "verwerfen"}),
                  json.dumps({**gut, "unternehmensarchitekt": ["verwerfen", "verwerfen"]}), json.dumps({**gut, "unternehmensarchitekt": ["Story besetzen"]}),
                  json.dumps({**gut, "unternehmensarchitekt": [1]}), json.dumps({**gut, "mehr": 1}), json.dumps({"version": 1, "hinweis": "h"}))
        pfad.write_text(json.dumps(gut), encoding="utf-8")
        self.assertEqual(mandatsblock.laden(pfad), ("verwerfen",))
        for roh in faelle:
            with self.subTest(roh=roh):
                pfad.write_text(roh, encoding="utf-8")
                with self.assertRaises(kern.Verweigert) as fehler:
                    mandatsblock.laden(pfad)
                self.assertEqual(fehler.exception.grund, "mandatsblock_ungueltig")
        with self.assertRaises(kern.Verweigert):
            mandatsblock.laden(self.home / "fehlt.json")


class S479Schalter(Aufbau):
    """k1 (c): unwirksam bis zum Schalter des Gründers; nur er schaltet, im eigenen Terminal."""

    def test_s479_aus_bleibt_aus(self):
        """Ausgeliefert: keine Zeile, also aus. Der Block wird nicht gelesen, auch ein Block ohne die Handlung oder ein unlesbarer schränkt nichts ein; ein
        Dauerauftrag deckt wie bisher genau nach HANDLUNGEN und Umfang."""
        self.assertEqual(self.zeilen(), 0)
        self.assertIsNone(self.schalter())
        kennung = self.erteilt()
        with mock.patch.object(mandatsblock, "laden", side_effect=AssertionError("Block gelesen, obwohl der Schalter aus ist")):
            self.assertEqual(self.ok(self.weg("aussen.ablehnen"))["kontext"]["auftrag"], {"art": "dauerauftrag", "id": kennung})
            self.assertEqual(self.deckender("aussen.ablehnen"), kennung)
        with self.block(roh="kein json"):
            self.ok(self.weg("verwerfen"))
            self.assertEqual(self.deckender("verwerfen"), kennung)
            self.entschieden(self.ablehnen(self.schritt(), *self.da(kennung)))
        self.assertEqual([e for e in self.kette() if e["art"].startswith("mandatsblock.")], [])

    def test_s479_gruender_schaltet_ein_und_aus(self):
        """Nur der Gründer im eigenen Terminal, mit Grund und der Kennung des Antrags (E1); die Kette trägt sie und sha256, nie den Grund. Ein Stand, der
        nicht genau `an` ist, gilt als aus."""
        kennung = self.ein()
        self.assertTrue(kennung.startswith("MBS-"))
        self.assertEqual(self.schalter(), kennung)
        eintrag = self.letzter("mandatsblock.einschalten")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["beleg"], eintrag["daten"]["id"], eintrag["daten"]["stand"], eintrag["daten"]["antrag"]),
                         ("DECIDED", "mensch:gruender", "tty", kennung, "an", "A-12"))
        self.assertNotIn(GRUND, json.dumps(eintrag["daten"], ensure_ascii=False))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        self.aus()
        self.assertIsNone(self.schalter())
        self.assertEqual((self.letzter("mandatsblock.ausschalten")["agent"], self.letzter("mandatsblock.ausschalten")["daten"]["stand"]), ("mensch:gruender", "aus"))
        for grund in ("", "  ", None):
            with self.subTest(grund=grund):
                self.nein(self.schalten(grund=grund), "pflichtfeld_leer:grund")
        self.nein(self.schalten(grund="A-1 " + "x" * 5000), "text_zu_lang:grund")
        for grund in ("Antrag erteilt", "AA-12", "A-0", "A-x", "SV-24-Antrag"):
            with self.subTest(grund=grund):
                self.nein(self.schalten(grund=grund), "antrag_fehlt")
        self.assertIsNone(self.schalter())
        self.ein()
        for stand in ("AN", "an ", "ein", ""):
            with self.subTest(stand=stand), kern.transaktion() as db:
                db.execute("INSERT INTO mandatsblock_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, 'g', 'gruender', ?)",
                           (f"MBS-9{len(stand)}{stand.strip()}", stand, kern.jetzt_iso()))
            self.assertIsNone(self.schalter())

    def test_s479_einschalten_ueber_die_cli_im_eigenen_terminal(self):
        with self.als(None):
            code, text = self.firma("mandatsblock", "einschalten", "--grund", GRUND, "--mensch", "gruender")
            self.assertEqual(code, 0, text)
            self.assertIsNotNone(self.schalter())
            self.verweigert(self.firma("mandatsblock", "einschalten", "--grund", "ohne Kennung", "--mensch", "gruender"), "antrag_fehlt")
            self.assertEqual(self.firma("mandatsblock", "ausschalten", "--grund", "Befund", "--mensch", "gruender")[0], 0)
        self.assertIsNone(self.schalter())

    def test_s479_kein_agentenweg_setzt_den_schalter(self):
        """Weder der Weg des Architekten (Chat, Dauerauftrag, Vollmacht, auch über die CLI mit `--als architekt`) noch die Stab-Sitzung, ein Agent der Firma im
        Lauf (auch Stab und Architekt), das Sparring, die Session des Architekten ohne `--als` oder ein Wert in der Konfiguration schalten ein oder aus:
        `nur_gruender_terminal`, vor jeder anderen Prüfung (auch mit leerem Grund)."""
        for aufruf in (mandatsblock.einschalten_mensch, mandatsblock.ausschalten_mensch):
            for grund in (GRUND, ""):
                for art in ("chat", "dauerauftrag", "vollmacht"):
                    with self.subTest(aufruf=aufruf.__name__, art=art, grund=grund), kern.im_kontext(architekt(art)):
                        self.assertEqual(self.nein(aufruf("gruender", grund), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
                for agent in (STAB, *ANDERE):
                    with self.subTest(aufruf=aufruf.__name__, agent=agent, grund=grund), self.im_lauf(agent):
                        self.assertEqual(self.nein(aufruf("gruender", grund), "nur_gruender_terminal")["daten"]["weg"], "agent")
                with self.in_sitzung():
                    self.assertEqual(self.nein(aufruf("gruender", grund), "nur_gruender_terminal")["daten"]["weg"], "sitzung")
                with self.als(None):
                    self.assertEqual(self.nein(aufruf("sparring", grund), "nur_gruender_terminal")["daten"]["weg"], "nur_gruender")
        kennung = self.erteilt()
        with self.architekt_sitzung():
            for aktion in ("einschalten", "ausschalten"):
                befehl = ("mandatsblock", aktion, "--grund", GRUND)
                self.verweigert(self.firma(*befehl, *self.chat("Schalte den Mandatsblock ein.")), "nur_gruender_terminal")
                self.verweigert(self.firma(*befehl, *self.da(kennung)), "ausserhalb_dauerauftrag")
                code, text = self.firma(*befehl, "--als", "architekt", "--vollmacht", "--ruecknahme", "nicht rücknehmbar")
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith("REFUSED "), text)
                # Nachbesserung, Befund 1: der genaue Grund. Ohne Vollmacht-Block in der Fixture weigert `vollmacht.weg` vor dem Befehl; dass danach
                # `nur_gruender_terminal` greift, zeigt S479BefundVollmachtCli.
                self.assertTrue(text.startswith("REFUSED vollmacht_inaktiv\n"), text)
                self.verweigert(self.firma(*befehl), "nur_gruender_terminal")  # ohne --als: kein eigenes Terminal
        with self.im_lauf():
            self.assertTrue(self.firma("mandatsblock", "einschalten", "--grund", GRUND)[1].startswith("REFUSED nur_gruender_terminal"))
        kern.konfiguration_setzen(mandatsblock="an", mandatsblock_schalter="an", mandatsblock_ein=True)
        self.assertIsNone(self.schalter())
        self.assertEqual(self.zeilen(), 0)
        self.assertEqual([e for e in self.kette() if e["art"] in ("mandatsblock.einschalten", "mandatsblock.ausschalten") and e["ergebnis"] == "DECIDED"], [])

    def test_s479_mandatsblock_widerruf(self):
        """Widerrufstest (k11-widerruf, S-479): eingeschaltet wirkt der Block (eine Handlung außerhalb verweigert); der Gründer schaltet aus, dieselbe Handlung
        unter demselben Dauerauftrag gilt wieder allein nach HANDLUNGEN."""
        kennung = self.erteilt()
        self.ein()
        ohne = [h for h in dauerauftrag.HANDLUNGEN if h != "aussen.ablehnen"]
        schritt = self.schritt()
        with self.block(ohne):
            self.verweigert(self.ablehnen(schritt, *self.da(kennung)), "ausserhalb_mandatsblock")
            self.assertEqual(self.zeile(schritt)["status"], "anfrage")
            self.aus()
            self.entschieden(self.ablehnen(schritt, *self.da(kennung)))
        self.assertEqual(self.zeile(schritt)["status"], "abgelehnt")


class S479Wirkung(Aufbau):
    """k1 (d): eingeschaltet, nur in der Fixture. Die Wirkung ist nur einschränkend: Block ∩ HANDLUNGEN."""

    def test_s479_positiv_handlung_in_beiden_listen_gedeckt(self):
        """Schalter an, der ausgelieferte Block: Jede Handlung aus HANDLUNGEN im Umfang eines Fixture-Dauerauftrags (nicht DA-2) ist gedeckt, wie bisher."""
        kennung = self.erteilt(UMFANG_ALLE)
        self.assertEqual(kennung, "DA-1")
        self.ein()
        for handlung in dauerauftrag.HANDLUNGEN:
            with self.subTest(handlung=handlung):
                self.assertEqual(self.ok(self.weg(handlung, kennung))["kontext"]["auftrag"], {"art": "dauerauftrag", "id": kennung})
                self.assertEqual(self.deckender(handlung), kennung)
        schritt = self.schritt()
        self.entschieden(self.ablehnen(schritt, *self.da(kennung)))
        eintrag = self.letzter("aussen.ablehnen")
        self.assertEqual((eintrag["agent"], eintrag["herkunft"], eintrag["auftrag"]), (ARCHITEKT, f"dauerauftrag:{kennung}", {"art": "dauerauftrag", "id": kennung}))

    def test_s479_negativ_handlung_nicht_im_block_verweigert(self):
        kennung = self.erteilt(UMFANG_ALLE)
        schalter = self.ein()
        ohne = [h for h in dauerauftrag.HANDLUNGEN if h != "aussen.ablehnen"]
        schritt = self.schritt()
        with self.block(ohne):
            daten = self.nein(self.weg("aussen.ablehnen", kennung), "ausserhalb_mandatsblock")["daten"]
            self.assertEqual((daten["handlung"], daten["schalter"], daten["id"]), ("aussen.ablehnen", schalter, kennung))
            self.assertEqual(self.deckender("aussen.ablehnen"), "")
            self.verweigert(self.ablehnen(schritt, *self.da(kennung)), "ausserhalb_mandatsblock")
            for handlung in ohne:  # die übrigen bleiben gedeckt
                with self.subTest(handlung=handlung):
                    self.ok(self.weg(handlung, kennung))
                    self.assertEqual(self.deckender(handlung), kennung)
        self.assertEqual(self.zeile(schritt)["status"], "anfrage")

    def test_s479_negativ_unlesbarer_block_verweigert_jede_handlung(self):
        """Fail-closed: Ist der Schalter an und der Block unlesbar oder ungültig, verweigert jede Handlung unter jedem Dauerauftrag `mandatsblock_ungueltig`."""
        kennung = self.erteilt(UMFANG_ALLE)
        self.ein()
        schritt = self.schritt()
        for roh in ("kein json", json.dumps({"version": 1, "hinweis": "h", "unternehmensarchitekt": []})):
            with self.subTest(roh=roh), self.block(roh=roh):
                for handlung in dauerauftrag.HANDLUNGEN:
                    self.nein(self.weg(handlung, kennung), "mandatsblock_ungueltig")
                    self.assertEqual(self.deckender(handlung), "")
                self.verweigert(self.ablehnen(schritt, *self.da(kennung)), "mandatsblock_ungueltig")
        with mock.patch.object(mandatsblock, "DATEI", self.home / "fehlt.json"):
            self.nein(self.weg("verwerfen", kennung), "mandatsblock_ungueltig")
        self.assertEqual(self.zeile(schritt)["status"], "anfrage")

    def test_s479_negativ_eintrag_nur_im_block_wird_nie_wirksam(self):
        """Eine Handlung, die nur im Block steht (nicht in HANDLUNGEN), wird verweigert, bei aus und bei an: Der Block vergibt kein Recht."""
        with kern.transaktion() as db:  # an `erteilen_mensch` vorbei (dort `umfang_unbekannt`): ein Dauerauftrag, dessen Umfang sie nennt
            db.execute("INSERT INTO dauerauftraege (id, umfang, von, beginn, erteilt) VALUES ('DA-9', ?, 'gruender', ?, ?)",
                       (json.dumps(["story.besetzen", "ziel.anhalten"]), kern.jetzt_iso(), kern.jetzt_iso()))
        with self.block([*dauerauftrag.HANDLUNGEN, "story.besetzen", "ziel.anhalten"]):
            for an in (False, True):
                if an:
                    self.ein()
                for handlung in ("story.besetzen", "ziel.anhalten"):
                    with self.subTest(an=an, handlung=handlung):
                        self.assertNotIn(handlung, dauerauftrag.HANDLUNGEN)
                        self.nein(self.weg(handlung, "DA-9"), "ausserhalb_dauerauftrag")
                        self.assertEqual(self.deckender(handlung), "")

    def test_s479_weg_c_und_terminal_gleich(self):
        """Der Block wirkt nur auf den Weg mit Dauerauftrag. Mit dem Wort des Gründers im Chat (Weg C) und am Terminal ist das Ergebnis dasselbe, ob der
        Schalter an oder aus ist, auch wenn die Handlung nicht im Block steht."""
        kennung = self.erteilt()
        ohne = [h for h in dauerauftrag.HANDLUNGEN if h != "aussen.ablehnen"]
        for an in (False, True):
            if an:
                self.ein()
            with self.subTest(an=an), self.block(ohne):
                chat, terminal, da = self.schritt(), self.schritt(), self.schritt()
                self.entschieden(self.ablehnen(chat, *self.chat("Lehn den Probeschritt ab.")))
                with self.als(None):
                    self.entschieden(self.firma("aussen", "ablehnen", terminal, "--grund", "nicht nötig", "--mensch", "gruender"))
                self.assertEqual((self.zeile(chat)["status"], self.zeile(terminal)["status"]), ("abgelehnt", "abgelehnt"))
                if an:
                    self.verweigert(self.ablehnen(da, *self.da(kennung)), "ausserhalb_mandatsblock")
                    self.assertEqual(self.zeile(da)["status"], "anfrage")
                else:
                    self.entschieden(self.ablehnen(da, *self.da(kennung)))


class S479Guard(FirmaTest):
    """Im Guard ist `./firma mandatsblock` kein Befehl für Agenten, auch nicht für Stab oder Architekt."""

    def guard(self, agent, befehl):
        import guard
        with self.als(agent):
            return guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": befehl}, "cwd": str(self.home)}))

    def test_s479_guard_sperrt_den_schalter_fuer_agenten(self):
        (self.home / "geruest").mkdir()
        for befehl in ("./firma mandatsblock einschalten --grund \"A-12\" --mensch gruender", "./firma mandatsblock ausschalten --grund x",
                       "./firma mandatsblock einschalten --grund A-12 --als architekt --chat-klausel x"):
            for agent in (STAB, ARCHITEKT, "einheit-a-po"):
                with self.subTest(befehl=befehl, agent=agent):
                    code, _, fehler = self.guard(agent, befehl)
                    self.assertEqual(code, 2, fehler)


class S479BefundPlanfreigabe(Aufbau):
    """Nachbesserung S-479, Befund 1: Der eingeschaltete Block sperrt den Dauerauftrag der Art „Planfreigabe bis Betrag“ nicht. PLANFREIGABE steht nicht in
    HANDLUNGEN und kann nicht im Block stehen (Abgleich 0 Abweichungen); ihn prüft weiter allein `planfreigabe_pruefen`. Am alten Stand verweigerte der Weg
    mit Schalter an `ausserhalb_mandatsblock`."""

    def planfreigabe_da(self):
        with self.als(None):
            return self.ok(dauerauftrag.erteilen_mensch("gruender", [dauerauftrag.PLANFREIGABE], einheit="A", hoechst_usd=60.0))["id"]

    def test_s479_befund_planfreigabe_unter_dauerauftrag_bei_schalter_an_wie_aus(self):
        """Der Weg `--als architekt --dauerauftrag DA-n` für `freigabe.erteilen` ergibt bei Schalter an dasselbe wie bei aus, und der Block wird dafür nicht
        gelesen (auch ein unlesbarer Block ändert nichts)."""
        kennung = self.planfreigabe_da()
        self.assertNotIn(dauerauftrag.PLANFREIGABE, mandatsblock.laden())
        aus = self.ok(self.weg(dauerauftrag.PLANFREIGABE, kennung))["kontext"]["auftrag"]
        self.assertEqual(aus, {"art": "dauerauftrag", "id": kennung})
        self.ein()
        self.assertIsNotNone(self.schalter())
        with mock.patch.object(mandatsblock, "laden", side_effect=AssertionError("Block für PLANFREIGABE gelesen")):
            self.assertEqual(self.ok(self.weg(dauerauftrag.PLANFREIGABE, kennung))["kontext"]["auftrag"], aus)
        with self.block(roh="kein json"):
            self.assertEqual(self.ok(self.weg(dauerauftrag.PLANFREIGABE, kennung))["kontext"]["auftrag"], aus)
        with kern.lesen() as db:
            self.assertEqual(dauerauftrag.deckender(db, dauerauftrag.PLANFREIGABE), "", "deckender kennt PLANFREIGABE nie, wie bisher")

    def test_s479_befund_planfreigabe_cli_erreicht_planfreigabe_pruefen(self):
        """Über die CLI mit Schalter an: Die Weigerung kommt aus `planfreigabe_pruefen` (eine Freigabe der Art aktion: `dauerauftrag_nur_planfreigabe`), wie bei
        Schalter aus, nie `ausserhalb_mandatsblock`. Die Freigabe bleibt offen; es wird kein Recht vergeben."""
        kennung = self.planfreigabe_da()
        with self.als("stabs-agent"):
            antrag = self.ok(freigabe.freigabe_anfragen("aktion", "Etwas tun", "Warum", "R1", "Zurück", "Beleg", {"frei": True}))["id"]
        for an in (False, True):
            if an:
                self.ein()
            with self.subTest(an=an), self.architekt_sitzung():
                self.verweigert(self.firma("freigabe", "erteilen", antrag, *self.da(kennung)), "dauerauftrag_nur_planfreigabe")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM freigaben WHERE id = ?", (antrag,)).fetchone()["status"], "offen")

    def test_s479_befund_handlungen_bleiben_bei_schalter_an_eingeschraenkt(self):
        """Gegenprobe: Die Ausnahme gilt nur für PLANFREIGABE. Eine Handlung aus HANDLUNGEN außerhalb des Blocks verweigert weiter `ausserhalb_mandatsblock`,
        ein unlesbarer Block weiter `mandatsblock_ungueltig`."""
        kennung = self.erteilt(UMFANG_ALLE)
        self.ein()
        with self.block([h for h in dauerauftrag.HANDLUNGEN if h != "verwerfen"]):
            self.nein(self.weg("verwerfen", kennung), "ausserhalb_mandatsblock")
        with self.block(roh="kein json"):
            self.nein(self.weg("verwerfen", kennung), "mandatsblock_ungueltig")


class S479BefundVollmachtCli(Aufbau):
    """Nachbesserung S-479, Befund 1: Der CLI-Test für `--als architekt --vollmacht` prüfte nur `REFUSED `. Mit aktivem Vollmacht-Block in der Fixture zeigen
    diese Tests, welche Sperre an welcher Stelle greift: zuerst `vollmacht.weg` (keine wirksame Zeile für `mandatsblock.*`, auch wenn jede Zeile von E-16
    wirksam wäre), und ließe der Weg künftig durch, verweigert der Befehl selbst `nur_gruender_terminal` mit `weg=architektenweg`. Kein Schalter wird gesetzt."""

    RUECKNAHME = "./firma vollmacht widerrufen --mensch gruender"

    def setUp(self):
        super().setUp()
        from test_vollmacht import block
        self.vollmacht_block = block()
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"] = {**(modell.get("platforms") or {}), "vollmacht_architekt": self.vollmacht_block}
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")

    def unter_vollmacht(self, aktion):
        with self.architekt_sitzung():
            return self.firma("mandatsblock", aktion, "--grund", GRUND, "--als", "architekt", "--vollmacht", "--ruecknahme", self.RUECKNAHME)

    def grund_und_daten(self, antwort):
        code, text = antwort
        self.assertEqual(code, 1, text)
        kopf, _, rest = text.partition("\n")
        self.assertTrue(kopf.startswith("REFUSED "), text)
        return kopf[len("REFUSED "):], json.loads(rest)

    def test_s479_befund_vollmacht_cli_weigert_am_weg_ohne_wirksame_zeile(self):
        """Aktive Vollmacht: `vollmacht.weg` verweigert `nur_gruender_terminal` mit `vollmacht=auf_keiner_zeile_wirksam` für genau diese Handlung, auch wenn jede
        Zeile von E-16 wirksam wäre (der Schalter hat keine Zeile). Am alten Stand prüfte der Test weder Grund noch Handlung."""
        import handlung_weg
        import vollmacht
        for wirksam in (vollmacht.WIRKSAM, frozenset(z["id"] for z in handlung_weg.E16)):
            for aktion in ("einschalten", "ausschalten"):
                with self.subTest(wirksam=len(wirksam), aktion=aktion), mock.patch.object(vollmacht, "WIRKSAM", wirksam):
                    grund, daten = self.grund_und_daten(self.unter_vollmacht(aktion))
                    self.assertEqual((grund, daten["handlung"], daten["vollmacht"]), ("nur_gruender_terminal", f"mandatsblock.{aktion}", "auf_keiner_zeile_wirksam"))
        self.assertEqual(self.zeilen(), 0)

    def test_s479_befund_vollmacht_cli_hinter_dem_weg_greift_nur_gruender_terminal(self):
        """Ließe `vollmacht.weg` den Aufruf durch (künftige Zeile, hier in der Fixture nachgestellt), verweigert der Befehl über die CLI `nur_gruender_terminal`
        mit `weg=architektenweg` für genau diese Handlung, vor jeder anderen Prüfung; keine Zeile, kein DECIDED in der Kette. Rot, sobald `_schalten` die
        Sperre nicht mehr zuerst prüft."""
        import vollmacht

        def weg_laesst_durch(handlung, grund, ruecknahme=""):
            return {"auftrag": {"art": vollmacht.GRUNDLAGE, "fassung": self.vollmacht_block["fassung"], "grund": grund}, "meldung": {"ruecknahme": ruecknahme}}

        with mock.patch.object(vollmacht, "weg", weg_laesst_durch):
            for aktion in ("einschalten", "ausschalten"):
                with self.subTest(aktion=aktion):
                    grund, daten = self.grund_und_daten(self.unter_vollmacht(aktion))
                    self.assertEqual((grund, daten["handlung"], daten["weg"]), ("nur_gruender_terminal", f"mandatsblock.{aktion}", "architektenweg"))
        self.assertEqual(self.zeilen(), 0)
        self.assertIsNone(self.schalter())
        self.assertEqual([e for e in self.kette() if e["art"].startswith("mandatsblock.") and e["ergebnis"] == "DECIDED"], [])
