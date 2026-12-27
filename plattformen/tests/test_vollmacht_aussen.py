"""S-669 (E7-g, F-190): Außenschritte jeder Art außer go unter der Vollmacht des Architekten, gebaut nach der Entscheidung des Gründers vom 03.12. („jetzt
bauen, ausgeschaltet“). Die Befugnis hängt am Schalter `vollmacht_aussen_schalter`, den nur der Gründer im eigenen Terminal setzt
(`./firma vollmacht aussen-einschalten|aussen-ausschalten --grund …`). Ausgeliefert ist er aus: Dann bleibt alles wie vorher (`S669Schalter`). Die
Positivtests schalten ihn nur in ihrer Fixture ein, über genau diesen Weg des Gründers.

Kriterium k1: (a) `S669Positiv`, (b) und (c) `S669Ausnahmen`, (d) `S669AusDerFirma`, (e) `S669Paare`. Dazu das Mandat unter der Vollmacht (`S669Mandat`,
nur die Prüfung der Art fällt weg) und die Liste „Beim Architekten“ (`S669BeimArchitekten`). Am echten Block aus `model/platforms.yaml`, ohne Eingriff in
`vollmacht.WIRKSAM`."""
import ast
import contextlib
import contextvars
import hashlib
import importlib
import inspect
import io
import json
import os
import re
import sqlite3
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER

import aussen
import cli
import dauerauftrag
import handlung_weg
import kern
import planung
import profile
import vollmacht
import test_beim_architekten as beim  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_vollmacht_zeilen as zeilen  # ebenso
from test_handlung_weg import architekt
from test_vollmacht_weg import RUECKNAHME

ARTEN = tuple(a for a in aussen.ARTEN if a != "go")  # k1 (a): die Arten aus den Daten
VERBEN = (("aussen.beginnen", "beginnen", ()), ("aussen.abschliessen", "abschliessen", ("--notiz", "Befund")), ("aussen.ablehnen", "ablehnen", ()))
STATUS_DANACH = {"beginnen": "in_arbeit", "abschliessen": "abgeschlossen", "ablehnen": "abgelehnt"}

# k1 (e): (Zeile, "handlung", Handlung) -> der Positivfall (Klasse, Methode); `S669Paare` liest die Paare aus E-16 und `vollmacht.VOLLMACHT_AUSSEN`.
FAELLE_AUSSEN = {
    ("E16-14", "handlung", "aussen.beginnen"): ("S669Positiv", "test_s669_a_beginnen_jede_art_ausser_go"),
    ("E16-14", "handlung", "aussen.abschliessen"): ("S669Positiv", "test_s669_a_abschliessen_jede_art_ausser_go"),
    ("E16-14", "handlung", "aussen.ablehnen"): ("S669Positiv", "test_s669_a_ablehnen_jede_art_ausser_go"),
}


def befehl(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts (wie im eigenen Terminal des Aufrufers). Liefert (Code, Ausgabe)."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        code = contextvars.copy_context().run(cli.main, list(argumente))
    return code, ausgabe.getvalue()


class S669Basis(zeilen.Basis):
    """Der echte Block, die Session des Architekten und Helfer. Den Schalter setzt hier nur der Weg des Gründers im eigenen Terminal."""

    def einschalten(self, grund="Fixture: Gründer bestätigt die Erweiterung E7-g"):
        with self.als(None):
            return self.ok(vollmacht.aussen_einschalten_mensch("gruender", grund))

    def ausschalten(self, grund="Fixture: zurück"):
        with self.als(None):
            return self.ok(vollmacht.aussen_ausschalten_mensch("gruender", grund))

    def schalterzeilen(self):
        return self.wert("SELECT COUNT(*) FROM vollmacht_aussen_schalter")

    def schalterzeile(self, stand):
        with kern.transaktion() as db:
            db.execute("INSERT INTO vollmacht_aussen_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, 'g', 'gruender', ?)",
                       (kern.neue_id(db, "VAS"), stand, kern.jetzt_iso()))

    def schritt(self, art, wirkung="keine", kriterium=""):
        """Ein offener Außenschritt mit Bediener Gruender, ohne Paket, angelegt vom Stab."""
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "AS")
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, wirkung, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt, "
                       "kriterium) VALUES (?, ?, 'S-1', 'Zweck', 'Ergebnis', ?, 'gruender', '', '[]', '', 'anfrage', 'stabs-agent', ?, ?)",
                       (kennung, art, wirkung, kern.jetzt_iso(), kriterium))
        return kennung

    def kriterium(self, schluessel, misst):
        with kern.transaktion() as db:
            db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts, misst) "
                       "VALUES ('S-1', ?, 1, 'Muss: Die Seite ist verständlich.', 'urteil', 'a1-po', ?, ?)", (schluessel, kern.jetzt_iso(), misst))
        return f"S-1:{schluessel}"

    def status(self, kennung):
        return self.wert("SELECT status FROM aussenschritte WHERE id = ?", kennung)

    def block_setzen(self, **aenderung):
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"]["vollmacht_architekt"] = {**zeilen.BLOCK, **aenderung}
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")

    def roh(self, *argumente):
        """Die CLI aus der Session des Architekten, ohne die Zusätze von `WegTest.firma`."""
        ausgabe = io.StringIO()
        with self.sitzung(), contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    def alle_verweigert(self, kennung, grund, verben=VERBEN):
        """Jeder Befehl unter `--vollmacht` verweigert `grund`; der Schritt bleibt offen, und keine Nachricht entsteht."""
        for _, verb, dazu in verben:
            with self.subTest(verb=verb):
                self.verweigert_unter(grund, "aussen", verb, kennung, *dazu, "--mensch", "gruender")
        self.assertEqual((self.status(kennung), self.meldungen()), ("anfrage", []))


class S669Schalter(S669Basis):
    """Regel (a) und (b) der Rechte: ausgeliefert aus, aus bleibt aus, und kein Agentenweg setzt den Schalter."""

    def test_s669_schalter_ausgeliefert_aus(self):
        self.assertIn("079_vollmacht_aussen", [name for name, _ in kern.MIGRATIONEN])
        self.assertEqual(self.schalterzeilen(), 0)
        self.assertFalse(vollmacht.aussen_an())
        with kern.lesen() as db:
            self.assertFalse(vollmacht.aussen_an(db))
        self.assertNotIn("E16-14", vollmacht.WIRKSAM)
        self.assertIs(handlung_weg.ZEILEN["E16-14"]["vollmacht"], False)

    def test_s669_schalter_unlesbarer_oder_fremder_wert_ist_aus(self):
        for stand in ("AN", "ja", "", "true", " an", "an ", "1", "aus"):
            self.schalterzeile(stand)
            self.assertFalse(vollmacht.aussen_an(), repr(stand))
        self.schalterzeile("an")
        self.assertTrue(vollmacht.aussen_an())
        self.schalterzeile("kaputt")
        self.assertFalse(vollmacht.aussen_an(), "die letzte Zeile gilt, ein unbekannter Wert ist aus")
        leer = sqlite3.connect(":memory:")
        self.addCleanup(leer.close)
        leer.row_factory = sqlite3.Row
        self.assertFalse(vollmacht.aussen_an(leer), "ohne Tabelle aus")
        with mock.patch.object(kern, "lesen", side_effect=OSError("zu")):
            self.assertFalse(vollmacht.aussen_an(), "unlesbar ist aus")

    def test_s669_schalter_nur_mit_grund(self):
        with self.als(None):
            for grund in ("", "  "):
                self.nein(vollmacht.aussen_einschalten_mensch("gruender", grund), "pflichtfeld_leer:grund")
            self.nein(vollmacht.aussen_einschalten_mensch("gruender", "x" * (planung.GO_TEXT_MAX + 1)), "text_zu_lang:grund")
        self.assertEqual((self.schalterzeilen(), vollmacht.aussen_an()), (0, False))

    def test_s669_schalter_kein_agentenweg_setzt_ihn(self):
        """Agent (Stab, Architekt, T-PO), Architektenweg (Chat, Dauerauftrag, Vollmacht), Stab-Sitzung, Lauf, fehlendes Terminal und das Sparring verweigern
        `nur_gruender_terminal`, vor jeder anderen Prüfung."""
        wege = set()
        for aufruf in (vollmacht.aussen_einschalten_mensch, vollmacht.aussen_ausschalten_mensch):
            for agent in (kern.STAB_AGENT, "unternehmensarchitekt", "a1-po"):
                with self.subTest(aufruf=aufruf.__name__, agent=agent), self.als(agent):
                    wege.add(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"])
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with self.subTest(aufruf=aufruf.__name__, art=art), kern.im_kontext(architekt(art)):
                    wege.add(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"])
            with self.als(None), mock.patch.dict(os.environ, {"COASE_SITZUNG": "S-1"}):
                wege.add(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"])
            with self.als(None), mock.patch.dict(os.environ, {"COASE_RUN": "L-1"}):
                self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")
            with self.als(None), mock.patch.object(kern, "terminal_fehlt", lambda *a, **k: "stdin"):
                wege.add(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"])
            with self.als(None):
                wege.add(self.nein(aufruf("sparring", "g"), "nur_gruender_terminal")["daten"]["weg"])
        self.assertEqual(wege, {"agent", "architektenweg", "sitzung", "kein_terminal", "nur_gruender"})
        self.assertEqual((self.schalterzeilen(), vollmacht.aussen_an()), (0, False))

    def test_s669_schalter_kein_agentenweg_an_der_cli(self):
        """Aus der Session des Architekten mit `--als architekt` und jeder Grundlage, und als Agent der Firma: REFUSED, der Schalter bleibt aus."""
        for aktion in ("aussen-einschalten", "aussen-ausschalten"):
            with self.subTest(aktion=aktion, weg="vollmacht"):
                code, text = self.firma("vollmacht", aktion, "--mensch", "gruender")
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
            with self.subTest(aktion=aktion, weg="chat"):
                code, text = self.roh("vollmacht", aktion, "--grund", "g", "--mensch", "gruender", "--als", "architekt", "--chat-klausel", "Schalte es ein.",
                                      "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1")
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
            with self.subTest(aktion=aktion, weg="dauerauftrag"):
                code, text = self.roh("vollmacht", aktion, "--grund", "g", "--mensch", "gruender", "--als", "architekt", "--dauerauftrag", "DA-1")
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith("REFUSED dauerauftrag_unbekannt"), text)  # Befund 1: ein gültiger Dauerauftrag in test_s669_befund_1_…
            for agent in (kern.STAB_AGENT, "unternehmensarchitekt"):
                with self.subTest(aktion=aktion, agent=agent), self.als(agent):
                    code, text = befehl("vollmacht", aktion, "--grund", "g")
                    self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertEqual((self.schalterzeilen(), vollmacht.aussen_an()), (0, False))

    def test_s669_befund_1_gueltiger_dauerauftrag_an_der_cli(self):
        """Befund 1: Ein gültiger Dauerauftrag des Gründers (für die drei Verben von E16-14) trägt den Schalter an der CLI nicht. Geprüft wird der genaue
        Grund `nur_gruender_terminal` mit dem Weg `architektenweg`, nicht nur das Präfix REFUSED, das schon ein unbekannter Dauerauftrag erfüllt."""
        da = self.gruender(dauerauftrag.erteilen_mensch, [h for h, _, _ in VERBEN])["id"]
        self.assertEqual(self.wert("SELECT COUNT(*) FROM dauerauftraege WHERE id = ?", da), 1, "der Dauerauftrag existiert")
        aktionen = ("aussen-einschalten", "aussen-ausschalten")
        # Erste Schranke: Der gültige Dauerauftrag deckt die Handlung nicht (und kann sie nicht decken, sie steht nicht in dauerauftrag.HANDLUNGEN).
        for aktion in aktionen:
            self.assertNotIn(f"vollmacht.{aktion}", dauerauftrag.HANDLUNGEN)
            with self.subTest(aktion=aktion, schranke="umfang"):
                code, text = self.roh("vollmacht", aktion, "--grund", "g", "--mensch", "gruender", "--als", "architekt", "--dauerauftrag", da)
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith("REFUSED ausserhalb_dauerauftrag"), text)
                self.assertIn(f'"handlung": "vollmacht.{aktion}"', text)
        # Zweite Schranke: Deckte der Dauerauftrag die Handlung doch (Umfang in der Tabelle und Positivliste erweitert), verweigert der Weg selbst
        # `nur_gruender_terminal` mit dem Weg `architektenweg`.
        with kern.transaktion() as db:
            db.execute("UPDATE dauerauftraege SET umfang = ? WHERE id = ?",
                       (json.dumps([h for h, _, _ in VERBEN] + [f"vollmacht.{a}" for a in aktionen]), da))
        erweitert = (*dauerauftrag.HANDLUNGEN, *(f"vollmacht.{a}" for a in aktionen))
        for aktion in aktionen:
            with self.subTest(aktion=aktion, schranke="weg"), mock.patch.object(dauerauftrag, "HANDLUNGEN", erweitert):
                code, text = self.roh("vollmacht", aktion, "--grund", "g", "--mensch", "gruender", "--als", "architekt", "--dauerauftrag", da)
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
                self.assertIn('"weg": "architektenweg"', text)
        self.assertEqual((self.schalterzeilen(), vollmacht.aussen_an()), (0, False))

    def test_s669_schalter_weder_werkzeug_noch_konfiguration_noch_modellwert(self):
        namen = {f.werkzeug["name"] for p in profile.PLATTFORMEN for f in importlib.import_module(p).WERKZEUGE}
        self.assertEqual({n for n in namen if "vollmacht" in n}, set(), "kein Werkzeug schaltet")
        self.assertFalse([n for liste in profile.werkzeug_positivliste().values() for n in liste if "vollmacht" in n])
        for handlung in ("vollmacht.aussen-einschalten", "vollmacht.aussen-ausschalten"):
            self.assertIsNone(handlung_weg.zeile_fuer(handlung), "keine Zeile von E-16, also keine der Vollmacht")
            self.assertIn(handlung, handlung_weg.CLI_NUR_GRUENDER)
            self.assertNotIn(handlung, dauerauftrag.HANDLUNGEN, "kein Dauerauftrag trägt es")
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["vollmacht:_aussen_schalten"], "nie in der Stab-Sitzung")
        kern.konfiguration_setzen(vollmacht_aussen_schalter="an", vollmacht_aussen=True)
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"]["vollmacht_aussen_schalter"] = "an"
        modell["platforms"]["vollmacht_architekt"] = {**zeilen.BLOCK, "aussen": "an"}
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")
        self.assertFalse(vollmacht.aussen_an(), "weder Konfiguration noch Modellwert schalten")
        self.assertFalse(vollmacht.zeile_wirksam("aussen.beginnen"))

    def test_s669_schalter_schreibt_nur_der_weg_des_gruenders(self):
        """Genau eine Stelle schreibt die Tabelle, und sie beginnt mit `handlung_weg.nur_gruender_terminal`."""
        schreibend = re.compile(r"\b(?:INSERT|UPDATE|DELETE|REPLACE)\b[^;]*\bvollmacht_aussen_schalter\b", re.IGNORECASE)
        stellen = set()
        for datei in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            baum = ast.parse(datei.read_text(encoding="utf-8"))
            for funktion in (k for k in ast.walk(baum) if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef))):
                for knoten in ast.walk(funktion):
                    if isinstance(knoten, ast.Constant) and isinstance(knoten.value, str) and schreibend.search(knoten.value):
                        stellen.add((datei.stem, funktion.name))
        self.assertEqual(stellen, {("vollmacht", "_aussen_schalten")})
        quelle = inspect.getsource(vollmacht._aussen_schalten)
        self.assertLess(quelle.index("handlung_weg.nur_gruender_terminal(mensch"), quelle.index("kern.transaktion()"))

    def test_s669_schalter_gruender_schaltet_ein_und_aus(self):
        """Der Gründer im eigenen Terminal: Der Schalter speichert Zeitpunkt und Wortlaut, die Kette trägt nur sha256."""
        wortlaut = "Ja, Außenschritte jeder Art außer go unter der Vollmacht."
        with self.als(None):
            code, text = befehl("vollmacht", "aussen-einschalten", "--grund", wortlaut, "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertTrue(vollmacht.aussen_an())
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM vollmacht_aussen_schalter ORDER BY rowid DESC LIMIT 1").fetchone()
        self.assertEqual((zeile["stand"], zeile["grund"], zeile["mensch"]), ("an", wortlaut, "gruender"))
        self.assertTrue(zeile["ts"])
        eintrag = self.letzter("vollmacht.aussen_einschalten")
        self.assertEqual((eintrag["agent"], eintrag["ergebnis"], eintrag["daten"]["stand"]), ("mensch:gruender", "DECIDED", "an"))
        self.assertEqual(eintrag["daten"]["grund_sha256"], hashlib.sha256(wortlaut.encode("utf-8")).hexdigest())
        self.assertNotIn(wortlaut, json.dumps(eintrag["daten"], ensure_ascii=False))
        with self.als(None):
            self.assertTrue(befehl("vollmacht", "aussen-einschalten", "--grund", "", "--mensch", "gruender")[1].startswith("REFUSED pflichtfeld_leer:grund"))
            code, text = befehl("vollmacht", "aussen-ausschalten", "--grund", "Befund", "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertFalse(vollmacht.aussen_an())
        self.assertEqual(self.letzter("vollmacht.aussen_ausschalten")["daten"]["stand"], "aus")

    def test_s669_aus_bleibt_aus(self):
        """A4: ausgelieferter Stand, Vollmacht aktiv. Je Art außer go und je Befehl REFUSED `nur_gruender_terminal` mit `vollmacht: auf_keiner_zeile_wirksam`, der
        Zustand bleibt, keine Nachricht. Ein go-Schritt bleibt beim Beginnen bei Ausnahme (c)."""
        self.assertFalse(vollmacht.aussen_an())
        for art in ARTEN:
            for _, verb, dazu in VERBEN:
                kennung = self.schritt(art)
                with self.subTest(art=art, verb=verb):
                    code, text = self.firma("aussen", verb, kennung, *dazu, "--mensch", "gruender")
                    self.assertEqual(code, 1, text)
                    self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
                    self.assertIn("auf_keiner_zeile_wirksam", text)
                    self.assertEqual(self.status(kennung), "anfrage")
        go = self.schritt("go", "veroeffentlichung")
        self.verweigert_unter("vollmacht_ausnahme:c", "aussen", "beginnen", go, "--mensch", "gruender")
        for verb, dazu in (("abschliessen", ("--notiz", "Befund")), ("ablehnen", ())):
            self.verweigert_unter("nur_gruender_terminal", "aussen", verb, go, *dazu, "--mensch", "gruender")
        self.assertEqual((self.status(go), self.meldungen()), ("anfrage", []))
        for handlung, _, _ in VERBEN:
            self.assertFalse(vollmacht.zeile_wirksam(handlung))

    def test_s669_ausgeschaltet_nach_dem_weg_verweigert_in_der_transaktion(self):
        """Der Schalter wird zwischen dem Weg und der Handlung ausgeschaltet: Die zweite Prüfung in der Transaktion verweigert."""
        self.einschalten()
        kennung = self.schritt("sonstiges")

        def handeln():
            self.schalterzeile("aus")
            return aussen.beginnen_mensch("gruender", kennung)
        antwort = self.im_weg("aussen.beginnen", handeln)
        self.nein(antwort, "nur_gruender_terminal")
        self.assertEqual(antwort["daten"]["vollmacht"], "auf_keiner_zeile_wirksam")
        self.assertEqual((self.status(kennung), self.meldungen()), ("anfrage", []))


class S669Eingeschaltet(S669Basis):
    """Die Fixture schaltet ein, über den Weg des Gründers im eigenen Terminal."""

    def setUp(self):
        super().setUp()
        self.einschalten()
        self.assertTrue(vollmacht.aussen_an())


class S669Positiv(S669Eingeschaltet):
    """k1 (a): Für jede Art außer go gelingen beginnen, abschliessen und ablehnen, je Aufruf genau eine `info.gruender.entscheidung`, Grundlage vollmacht."""

    def jede_art(self, handlung, verb, dazu):
        self.assertIn("sonstiges", ARTEN)
        self.assertNotIn("go", ARTEN)
        for art in ARTEN:
            kennung = self.schritt(art)
            with self.subTest(art=art):
                self.handeln(handlung, "aussen", verb, kennung, *dazu)  # Echt.zusagen: Grundlage, Fassung, genau eine Nachricht, Lage
                self.assertEqual((self.status(kennung), self.wert("SELECT bedient_von FROM aussenschritte WHERE id = ?", kennung)),
                                 (STATUS_DANACH[verb], "unternehmensarchitekt"))
                eintrag = self.letzter(handlung)
                self.assertEqual((eintrag["daten"]["id"], eintrag["agent"], eintrag["auftrag"]["art"], eintrag["wie"]["weg"]),
                                 (kennung, "unternehmensarchitekt", "vollmacht", "vollmacht"))

    def test_s669_a_beginnen_jede_art_ausser_go(self):
        self.jede_art(*VERBEN[0])

    def test_s669_a_abschliessen_jede_art_ausser_go(self):
        self.jede_art(*VERBEN[1])

    def test_s669_a_ablehnen_jede_art_ausser_go(self):
        self.jede_art(*VERBEN[2])

    def test_s669_a_grund_der_vollmacht_ist_kein_grund_nach_as160(self):
        """A6: Unter `--vollmacht` ist `--grund` die Begründung der Vollmacht. Abschluss mit Notiz gelingt ohne Grund am Schritt, ohne Notiz `ergebnis_fehlt`."""
        kennung = self.schritt("sonstiges")
        self.verweigert_unter("ergebnis_fehlt", "aussen", "abschliessen", kennung, "--mensch", "gruender")
        self.assertEqual((self.status(kennung), self.meldungen()), ("anfrage", []))
        self.gelingt_unter("aussen", "abschliessen", kennung, "--notiz", "Befund", "--mensch", "gruender")
        self.assertEqual((self.status(kennung), self.wert("SELECT grund FROM aussenschritte WHERE id = ?", kennung)), ("abgeschlossen", ""))
        self.assertEqual(len(self.meldungen()), 1)


class S669Ausnahmen(S669Eingeschaltet):
    """k1 (b) und (c)."""

    def test_s669_b_go_bleibt_beim_gruender(self):
        self.alle_verweigert(self.schritt("go", "veroeffentlichung"), "vollmacht_ausnahme:c")

    def test_s669_b_sonstiges_mit_zahlung_oder_kundenkontakt(self):
        for wirkung in vollmacht.AUSNAHME_WIRKUNGEN:
            with self.subTest(wirkung=wirkung):
                self.alle_verweigert(self.schritt("sonstiges", wirkung), "vollmacht_ausnahme:d")

    def test_s669_c_sonstiges_unter_dauerauftrag_nicht_architekt_art(self):
        """Ohne `--vollmacht` unter einem Dauerauftrag bleibt die Art gebunden, auch mit eingeschaltetem Schalter."""
        da = self.gruender(dauerauftrag.erteilen_mensch, [h for h, _, _ in VERBEN])["id"]
        kennung = self.schritt("sonstiges")
        for _, verb, dazu in VERBEN:
            with self.subTest(verb=verb):
                code, text = self.roh("aussen", verb, kennung, *dazu, *(("--grund", "g") if verb == "ablehnen" else ()), "--mensch", "gruender",
                                      "--als", "architekt", "--dauerauftrag", da)
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith("REFUSED nicht_architekt_art"), text)
        self.assertEqual((self.status(kennung), self.meldungen()), ("anfrage", []))
        werkzeug = self.schritt("werkzeug")
        code, text = self.roh("aussen", "beginnen", werkzeug, "--mensch", "gruender", "--als", "architekt", "--dauerauftrag", da)
        self.assertEqual(code, 0, text)  # Gegenprobe: eine Art aus ARCHITEKT_ARTEN geht unter dem Dauerauftrag wie bisher

    def test_s669_c_inaktive_vollmacht(self):
        self.block_setzen(aktiv=False)
        self.alle_verweigert(self.schritt("sonstiges"), "vollmacht_inaktiv")

    def test_s669_c_ohne_grund(self):
        kennung = self.schritt("sonstiges")
        for _, verb, dazu in VERBEN:
            with self.subTest(verb=verb):
                code, text = self.roh("aussen", verb, kennung, *dazu, "--mensch", "gruender", "--als", "architekt", "--vollmacht")
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith("REFUSED pflichtfeld_leer:grund"), text)
        self.assertEqual((self.status(kennung), self.meldungen()), ("anfrage", []))


class S669Mandat(S669Eingeschaltet):
    """A5: Unter der Vollmacht fällt nur die Prüfung der Art weg. Wirkung, wer misst und Messakteur gelten weiter (`aussen._mandat_pruefen`)."""

    VERBEN_MIT_ERGEBNIS = (("aussen.beginnen", "beginnen", ()), ("aussen.abschliessen", "abschliessen", ("--notiz", "passt", "--ergebnis", "erfuellt")),
                           ("aussen.ablehnen", "ablehnen", ()))

    def test_s669_mandat_messung_misst_pruefzelle(self):
        kennung = self.schritt("messung", kriterium=self.kriterium("r2", "Prüfzelle"))
        self.alle_verweigert(kennung, "ausserhalb_mandat", self.VERBEN_MIT_ERGEBNIS)

    def test_s669_mandat_messung_misst_gruender(self):
        kennung = self.schritt("messung", kriterium=self.kriterium("r1", "Gruender"))
        self.alle_verweigert(kennung, "ausserhalb_mandat", self.VERBEN_MIT_ERGEBNIS)

    def test_s669_mandat_sonstiges_veroeffentlichung(self):
        self.alle_verweigert(self.schritt("sonstiges", "veroeffentlichung"), "ausserhalb_mandat")

    def test_s669_mandat_sonstiges_merge(self):
        self.alle_verweigert(self.schritt("sonstiges", "merge"), "ausserhalb_mandat")

    def test_s669_mandat_nur_die_art_faellt_weg(self):
        """Direkt am Mandat: `art_frei` lässt sonstiges zu, go nie; ohne `art_frei` bleibt sonstiges `nicht_architekt_art`."""
        with kern.lesen() as db:
            zeile = {"id": "AS-99", "art": "sonstiges", "wirkung": "keine", "kriterium": "", "zweck": "z", "erwartet": "e"}
            aussen._mandat_pruefen(db, zeile, "aussen.beginnen", art_frei=True)
            for art, frei, grund in (("sonstiges", False, "nicht_architekt_art"), ("go", True, "nicht_architekt_art")):
                with self.subTest(art=art, frei=frei), self.assertRaises(kern.Verweigert) as fehler:
                    aussen._mandat_pruefen(db, {**zeile, "art": art}, "aussen.beginnen", art_frei=frei)
                self.assertEqual(fehler.exception.grund, grund)
            with self.assertRaises(kern.Verweigert) as fehler:
                aussen._mandat_pruefen(db, {**zeile, "wirkung": "veroeffentlichung"}, "aussen.beginnen", art_frei=True)
            self.assertEqual(fehler.exception.grund, "ausserhalb_mandat")
        self.assertFalse(vollmacht.aussen_art_frei("aussen.beginnen"), "ohne Vollmacht nie")


class S669AusDerFirma(S669Eingeschaltet):
    """k1 (d): aus einem Lauf, mit gesetztem COASE_RUN und aus einem Prozess von `firma lauf` ohne COASE_RUN: verweigert wie in S-646."""

    def aus_sitzung(self, handlung, **umgebung):
        def aufruf():
            kern.einstieg("cli")
            return dauerauftrag.als_architekt(handlung, vollmacht=True, grund="Warum", ruecknahme=RUECKNAHME)
        with self.sitzung(), mock.patch.dict(os.environ, umgebung):
            return contextvars.copy_context().run(aufruf)

    def test_s669_d_aus_lauf_mit_variable(self):
        for handlung, _, _ in VERBEN:
            with self.subTest(handlung=handlung):
                self.nein(self.aus_sitzung(handlung, COASE_RUN="L-1"), "architekt_nur_ausserhalb_der_firma")
        self.assertEqual(self.meldungen(), [])

    def test_s669_d_aus_prozess_von_firma_lauf_ohne_variable(self):
        marke = kern.laufzeit() / "laeufe" / "L-1"
        marke.mkdir(parents=True, exist_ok=True)
        (marke / "prozess.json").write_text(json.dumps({"run": "L-1", "launcher_pid": 4242}), encoding="utf-8")
        kennung = self.schritt("sonstiges")
        with mock.patch.object(kern, "elternkette", return_value=[(4242, "python3")]):
            self.alle_verweigert(kennung, "architekt_nur_ausserhalb_der_firma")

    def test_s669_d_unlesbare_elternkette(self):
        kennung = self.schritt("sonstiges")
        with mock.patch.object(kern, "elternkette", side_effect=OSError("nicht lesbar")):
            self.alle_verweigert(kennung, "architekt_nur_ausserhalb_der_firma")


class S669Paare(S669Eingeschaltet):
    """k1 (e): Der Paar-Test aus S-647 (`test_vollmacht_zeilen.Paare`, unverändert) und dieser umfassen zusammen E16-14."""

    def test_s669_e_paar_test_umfasst_e16_14(self):
        zeile = handlung_weg.ZEILEN[vollmacht.AUSSEN_ZEILE]
        self.assertLessEqual(set(vollmacht.VOLLMACHT_AUSSEN), set(zeile["cli"]))
        self.assertEqual(set(vollmacht.VOLLMACHT_AUSSEN), set(aussen.ARCHITEKT_VERBEN))
        paare = {(zeile["id"], "handlung", h) for h in vollmacht.VOLLMACHT_AUSSEN}
        self.assertEqual(paare, set(FAELLE_AUSSEN))
        for paar, (klasse, methode) in FAELLE_AUSSEN.items():
            with self.subTest(paar=paar):
                self.assertTrue(callable(getattr(globals()[klasse], methode, None)))
        self.assertTrue(callable(zeilen.Paare.test_jedes_paar_aus_e16_hat_einen_positivfall))
        self.assertNotIn(zeile["id"], vollmacht.WIRKSAM)
        self.assertEqual((zeile["bindung"], zeile["vollmacht"]), (handlung_weg.ARCHITEKTENWEG, False))
        self.assertEqual({p[2] for p in paare} | {"aussen.widerrufen", "aussen.ablegen"}, set(zeile["cli"]))

    def test_s669_e_zeile_wirksam_folgt_dem_schalter(self):
        """Eingeschaltet: genau beginnen, abschliessen und ablehnen; widerrufen und ablegen nie. `weg` und `zeile_wirksam` sagen dasselbe."""
        for handlung in handlung_weg.ZEILEN["E16-14"]["cli"]:
            with self.subTest(handlung=handlung):
                durch = handlung in vollmacht.VOLLMACHT_AUSSEN
                self.assertEqual(vollmacht.zeile_wirksam(handlung), durch)
                if durch:
                    self.assertEqual(vollmacht.weg(handlung, "Warum", RUECKNAHME)["auftrag"]["art"], "vollmacht")
                else:
                    with self.assertRaises(kern.Verweigert) as fehler:
                        vollmacht.weg(handlung, "Warum", RUECKNAHME)
                    self.assertEqual(fehler.exception.grund, "nur_gruender_terminal")
        with self.assertRaises(kern.Verweigert) as fehler:
            vollmacht.weg("aussen.beginnen.go", "Warum", RUECKNAHME)
        self.assertEqual(fehler.exception.grund, "vollmacht_ausnahme:c")
        self.ausschalten()
        for handlung in vollmacht.VOLLMACHT_AUSSEN:
            with self.subTest(handlung=handlung, schalter="aus"):
                self.assertFalse(vollmacht.zeile_wirksam(handlung))
                with self.assertRaises(kern.Verweigert) as fehler:
                    vollmacht.weg(handlung, "Warum", RUECKNAHME)
                self.assertEqual(fehler.exception.grund, "nur_gruender_terminal")


class S669BeimArchitekten(beim.Basis):
    """A8: Die Liste „Beim Architekten“ nutzt dieselbe geschaltete Regel wie das Bedienen."""

    def test_s669_liste_beim_architekten_folgt_dem_schalter(self):
        sonstiges = self.schritt("sonstiges")
        nach_aussen = self.schritt("sonstiges", wirkung="veroeffentlichung")
        gruender = self.schritt("messung")
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET kriterium = 'S-1:r1' WHERE id = ?", (gruender,))
            db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts, misst) "
                       "VALUES ('S-1', 'r1', 1, 'Muss: Die Seite ist verständlich.', 'urteil', 'a1-po', ?, 'Gruender')", (kern.jetzt_iso(),))
        self.vollmacht_setzen(True)
        text = self.lage()
        self.assertEqual(self.beim(text), [], "ausgeschaltet: unverändert")
        self.assertEqual(self.quelle(), [])
        self.assertLessEqual({sonstiges, nach_aussen, gruender}, self.punkte_bei_dir())
        with self.als(None):
            self.ok(vollmacht.aussen_einschalten_mensch("gruender", "Fixture"))
        text = self.lage()
        self.assertEqual(self.beim(text), [sonstiges])
        self.assertEqual(self.zeilen(text)[0]["Art"], "aussenschritt:sonstiges")
        self.assertEqual([(e["kennung"], e["grundlage"]) for e in self.quelle()], [(sonstiges, "vollmacht")])
        self.assertNotIn(sonstiges, self.punkte_bei_dir())
        self.assertLessEqual({nach_aussen, gruender}, self.punkte_bei_dir())
        self.vollmacht_setzen(False)
        self.assertEqual(self.beim(), [], "inaktive Vollmacht")
