"""S-725 (Z-38 A-k5, SV-14, Träger k5-Stab; Feature F-176): Stab-Verben G5 bis G7 und die bestehende Go-Prüfung (Zielentwurf 20261122T1700, Z. 429).

k1 (a) `stab rueckgabe` (4.3): `S725Rueckgabe`, (b) `stab epic-anlegen` (3.8): `S725Epic`, (c) `stab zweites-auge` (2.8): `S725ZweitesAuge`, (d) die
bestehende Go-Prüfung (1.6): `S725GoPruefung`. Rechte-Teil (Entscheidung des Gründers 03.12.): Je Verb ein eigener Schalter des Gründers
(`stab_verben.VERBEN`), ausgeliefert aus, `S725Schalter`; eingeschaltet wird nur in der Fixture über den Weg des Gründers im eigenen Terminal. Die
Widerrufstests (`test_s725_<verb>_widerruf`) stehen im Register k11-widerruf (internes Dokument). Guard: `S725Guard`.
Am alten Stand fehlt `stab_verben`: Jeder Test dieser Datei ist dort rot."""
import contextlib
import contextvars
import io
import json
import os
from contextlib import contextmanager
from unittest import mock

import test_b_k2_impuls as ib  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
from hilfe import FirmaTest
from test_go import GoTest
from test_handlung_weg import architekt

import backlog
import bus
import cli
import kern
import launcher
import nachweis
import planung
import prozesse
import stab_verben

STAB = "stabs-agent"
GRUND = "Entscheidung des Gründers 03.12., Stab-Verben G5 bis G7"
TEXT = dict(was="Epic", fuer_wen="Kunden", wozu="Nutzen", konsequenz="Lücke", qualitaet="hoch")
KRITERIEN = [{"schluessel": "e1", "messbar": "Muss: Umsatz > 0", "pruefart": "zahl"}]
ANDERE = ("unternehmensarchitekt", "einheit-a-po", "a1-po", "a1-autor-1")


class Aufbau(FirmaTest):
    @contextmanager
    def im_lauf(self, agent=STAB, run="L-725"):
        """Ein Lauf, wie der Launcher ihn führt (Muster test_pruefvermerk): `prozess.json` mit der PID des Testprozesses und, seit U17d, ihrer Startzeit
        (`launcher_start_genau`), dann gilt `beleg: launcher`."""
        kern._VOM_LAUNCHER.clear()
        datei = kern.laufzeit() / "laeufe" / run / "prozess.json"
        datei.parent.mkdir(parents=True, exist_ok=True)
        kern.json_schreiben(datei, {"run": run, "agent": agent, "launcher_pid": os.getpid(), "launcher_start_genau": launcher.prozess_start(os.getpid())})
        try:
            with mock.patch.dict(os.environ, {"COASE_AGENT": agent, "COASE_RUN": run}), kern.im_kontext(None):
                yield
        finally:
            datei.unlink()
            kern._VOM_LAUNCHER.clear()

    @contextmanager
    def in_sitzung(self, agent=STAB, sitzung="s-725"):
        """Die Stab-Sitzung (`./firma stab`), wie test_pruefvermerk: Marke mit der PID des Testprozesses und, seit U17d, ihrer Startzeit."""
        kern._VOM_LAUNCHER.clear()
        datei = kern.laufzeit() / "sitzungen_aktiv" / f"{sitzung}.json"
        datei.parent.mkdir(parents=True, exist_ok=True)
        kern.json_schreiben(datei, {"agent": agent, "sitzung": sitzung, "launcher_pid": os.getpid(), "launcher_start_genau": launcher.prozess_start(os.getpid())})
        try:
            with self.als_sitzung(agent), mock.patch.dict(os.environ, {"COASE_SITZUNG": sitzung}), kern.im_kontext(None):
                yield
        finally:
            datei.unlink()
            kern._VOM_LAUNCHER.clear()

    def firma(self, *argumente):
        """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts (wie test_architektweg.WegTest). Liefert (Exit, Ausgabe)."""
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    def schalten(self, verb, an=True, grund=GRUND, mensch="gruender"):
        with self.als(None):
            aufruf = stab_verben.einschalten_mensch if an else stab_verben.ausschalten_mensch
            return aufruf(mensch, verb, grund)

    def ein(self, verb):
        return self.ok(self.schalten(verb))["id"]

    def aus(self, verb):
        return self.ok(self.schalten(verb, an=False, grund="Befund"))["id"]

    def schalter(self, verb):
        with kern.lesen() as db:
            return stab_verben.schalter(db, verb)

    def wert(self, befehl, *werte):
        with kern.lesen() as db:
            zeile = db.execute(befehl, werte).fetchone()
        return zeile[0] if zeile is not None else None

    def decided(self, art):
        return [e for e in self.kette() if e["art"] == art and e["ergebnis"] == "DECIDED"]

    def pruefe_eintrag(self, art):
        """Der Ketteneintrag des Verbs: DECIDED, Akteur der Stab, mit Beleg des Launchers und vollständiger Auskunft."""
        eintrag = self.letzter(art)
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["beleg"]), ("DECIDED", STAB, "agent", "launcher"))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        return eintrag


class S725Schalter(Aufbau):
    def test_s725_aus_bleibt_aus(self):
        """Ausgeliefert: keine Zeile je Verb, also aus. Der Stab in seinem Lauf bekommt je Verb `stab_verb_aus` mit dem Namen des Verbs, vor jeder anderen
        Prüfung (auch mit Angaben, die es nicht gibt); nichts ändert sich, die Kette trägt kein DECIDED eines Verbs."""
        self.assertEqual(stab_verben.VERBEN, ("rueckgabe", "epic_anlegen", "zweites_auge"))
        self.assertEqual(self.wert("SELECT COUNT(*) FROM stab_verb_schalter"), 0)
        for verb in stab_verben.VERBEN:
            self.assertIsNone(self.schalter(verb))
        self.assertIsNone(self.schalter("gibt_es_nicht"))
        vorher = self.wert("SELECT COUNT(*) FROM eintraege")
        with self.im_lauf():
            for antwort, verb in ((stab_verben.rueckgabe("PL-99", "Grund"), "rueckgabe"),
                                  (stab_verben.epic_anlegen("Z-99", **TEXT, kriterien=KRITERIEN), "epic_anlegen"),
                                  (stab_verben.zweites_auge("DL-99", "fertig"), "zweites_auge")):
                with self.subTest(verb=verb):
                    self.assertEqual(self.nein(antwort, "stab_verb_aus")["daten"]["verb"], verb)
        self.assertEqual(self.wert("SELECT COUNT(*) FROM eintraege"), vorher)
        self.assertEqual([e for e in self.kette() if e["art"].startswith("stab.")], [])

    def test_s725_gruender_schaltet_ein_und_aus(self):
        """Nur der Gründer im eigenen Terminal schaltet, mit Grund; der Grund steht nicht in der Kette. Die Schalter sind getrennt. Ein Stand, der nicht genau
        `an` ist, gilt als aus."""
        kennung = self.ein(stab_verben.RUECKGABE)
        self.assertTrue(kennung.startswith("SVS-"))
        self.assertEqual(self.schalter(stab_verben.RUECKGABE), kennung)
        self.assertIsNone(self.schalter(stab_verben.EPIC_ANLEGEN), "die Schalter sind getrennt")
        eintrag = self.letzter("stab.verb_einschalten")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["verb"], eintrag["daten"]["stand"]), ("mensch:gruender", kennung, "rueckgabe", "an"))
        self.assertNotIn(GRUND, json.dumps(eintrag["daten"], ensure_ascii=False))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        self.aus(stab_verben.RUECKGABE)
        self.assertIsNone(self.schalter(stab_verben.RUECKGABE))
        self.assertEqual(self.letzter("stab.verb_ausschalten")["agent"], "mensch:gruender")
        for grund in ("", "  ", None):
            with self.subTest(grund=grund):
                self.nein(self.schalten(stab_verben.RUECKGABE, grund=grund), "pflichtfeld_leer:grund")
        self.nein(self.schalten(stab_verben.RUECKGABE, grund="x" * (stab_verben.GRUND_MAX + 1)), "text_zu_lang:grund")
        self.nein(self.schalten("alles"), "schalter_unbekannt")
        self.ein(stab_verben.EPIC_ANLEGEN)
        for stand in ("AN", "an ", "ein", ""):
            with self.subTest(stand=stand), kern.transaktion() as db:
                db.execute("INSERT INTO stab_verb_schalter (id, verb, stand, grund, mensch, ts) VALUES (?, ?, ?, 'g', 'gruender', ?)",
                           (f"SVS-9{len(stand)}{stand.strip()}", stab_verben.EPIC_ANLEGEN, stand, kern.jetzt_iso()))
            self.assertIsNone(self.schalter(stab_verben.EPIC_ANLEGEN))

    def test_s725_einschalten_ueber_die_cli_im_eigenen_terminal(self):
        with self.als(None):
            code, text = self.firma("stab", "schalten", "epic-anlegen", "an", "--grund", GRUND, "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertIsNotNone(self.schalter(stab_verben.EPIC_ANLEGEN))
        with self.als(None):
            self.assertEqual(self.firma("stab", "schalten", "epic-anlegen", "aus", "--grund", "Befund", "--mensch", "gruender")[0], 0)
            self.assertEqual(self.firma("stab", "schalten", "epic-anlegen", "--grund", "g", "--mensch", "gruender"), (2, "REFUSED stand_noetig\n"))
        self.assertIsNone(self.schalter(stab_verben.EPIC_ANLEGEN))

    def test_s725_kein_agentenweg_setzt_den_schalter(self):
        """Weder der Weg des Architekten (Chat, Dauerauftrag, Vollmacht) noch die Stab-Sitzung, ein Agent der Firma im Lauf (auch der Stab), das Sparring oder
        ein Wert in der Konfiguration schalten ein oder aus: `nur_gruender_terminal`, vor jeder anderen Prüfung."""
        for aufruf in (stab_verben.einschalten_mensch, stab_verben.ausschalten_mensch):
            for verb in stab_verben.VERBEN:
                for art in ("chat", "dauerauftrag", "vollmacht"):
                    with self.subTest(aufruf=aufruf.__name__, verb=verb, art=art), kern.im_kontext(architekt(art)):
                        self.assertEqual(self.nein(aufruf("gruender", verb, GRUND), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
                for agent in (STAB, *ANDERE):
                    with self.subTest(aufruf=aufruf.__name__, verb=verb, agent=agent), self.im_lauf(agent):
                        self.assertEqual(self.nein(aufruf("gruender", verb, GRUND), "nur_gruender_terminal")["daten"]["weg"], "agent")
                with self.in_sitzung():
                    self.assertEqual(self.nein(aufruf("gruender", verb, GRUND), "nur_gruender_terminal")["daten"]["weg"], "sitzung")
                with self.als(None):
                    self.nein(aufruf("sparring", verb, GRUND), "nur_gruender_terminal")
        with self.im_lauf():  # auch nicht über die CLI im Lauf des Stabs
            self.assertTrue(self.firma("stab", "schalten", "rueckgabe", "an", "--grund", GRUND)[1].startswith("REFUSED nur_gruender_terminal"))
        kern.konfiguration_setzen(stab_verb_schalter="an", rueckgabe="an", epic_anlegen="an", zweites_auge="an", stab_rueckgabe="an")
        for verb in stab_verben.VERBEN:
            self.assertIsNone(self.schalter(verb))
        self.assertEqual(self.wert("SELECT COUNT(*) FROM stab_verb_schalter"), 0)
        self.assertEqual(self.decided("stab.verb_einschalten"), [])


class S725Rueckgabe(Aufbau):
    """k1 (a), 4.3: Der Stab gibt eine Planung vor dem Start an die Einheiten zurück (Art schnitt)."""

    def setUp(self):
        super().setUp()
        self.ziel_bereit()
        self.p = self.planung_offen()

    def rueckgabe(self, art="schnitt", grund="Schnitt der Einheiten passt nicht", agent=STAB, planung_id=None):
        with self.im_lauf(agent):
            return stab_verben.rueckgabe(planung_id or self.p, grund, art)

    def impulse(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM planung_impulse WHERE planung = ? ORDER BY rowid", (self.p,)))

    def test_s725_stab_gibt_zurueck(self):
        schalter = self.ein(stab_verben.RUECKGABE)
        self.assertIn(self.planung_von_id()["status"], stab_verben.RUECKGABE_STATUS)
        daten = self.ok(self.rueckgabe())
        self.assertEqual((daten["id"], daten["status"], daten["schalter"]), (self.p, "einheiten", schalter))
        [impuls] = self.impulse()
        self.assertEqual((impuls["id"], impuls["art"], impuls["von"], impuls["grund"]), (daten["impuls"], "schnitt", STAB, "Schnitt der Einheiten passt nicht"))
        eintrag = self.pruefe_eintrag("stab.rueckgabe")
        self.assertEqual((eintrag["daten"]["planung"], eintrag["daten"]["impuls"], eintrag["daten"]["art"], eintrag["daten"]["schalter"]),
                         (self.p, daten["impuls"], "schnitt", schalter))
        self.assertNotIn("Schnitt der Einheiten", json.dumps(eintrag["daten"], ensure_ascii=False))
        self.assertEqual((self.letzter("planung.impuls")["agent"], self.letzter("planung.impuls")["daten"]["art"]), (STAB, "schnitt"))
        self.assertEqual(self.letzter("planung.neu")["agent"], STAB)

    def planung_von_id(self):
        with kern.lesen() as db:
            return dict(planung._planung(db, self.p))

    def test_s725_stab_gibt_ueber_die_cli_zurueck(self):
        self.ein(stab_verben.RUECKGABE)
        with self.im_lauf():
            code, text = self.firma("stab", "rueckgabe", self.p, "--grund", "Neu schneiden")
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertEqual([i["von"] for i in self.impulse()], [STAB])

    def test_s725_negativ_art_ziele(self):
        """Art ziele setzt die Ziele auf Entwurf und berührt die Zielfreigabe: sie bleibt beim Gründer (k2-Zeile 2.2)."""
        self.ein(stab_verben.RUECKGABE)
        for art in ("ziele", "", None, "anders"):
            with self.subTest(art=art):
                self.nein(self.rueckgabe(art=art), "stab_rueckgabe_nur_schnitt")
        self.nein(self.rueckgabe(grund=" "), "pflichtfeld_leer:grund")
        self.nein(self.rueckgabe(planung_id="PL-99"), "planung_unbekannt")
        self.assertEqual(self.impulse(), [])

    def test_s725_negativ_andere_rolle(self):
        """Nur der Stab, im Lauf oder in der Stab-Sitzung, nie auf dem Weg des Architekten; die Variable COASE_AGENT allein macht keinen Stab."""
        self.ein(stab_verben.RUECKGABE)
        for agent in ANDERE:
            with self.subTest(agent=agent):
                self.nein(self.rueckgabe(agent=agent), "nur_stab")
        with self.als(STAB):  # ohne Lauf des Launchers
            self.nein(stab_verben.rueckgabe(self.p, "Grund"), "nur_stab")
        with self.im_lauf():
            self.nein(stab_verben.rueckgabe(self.p, "Grund", architektenweg=True), "nur_stab")
            self.assertTrue(self.firma("stab", "rueckgabe", self.p, "--grund", "g", "--als", "architekt")[1].startswith("REFUSED nur_stab"))
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                self.nein(stab_verben.rueckgabe(self.p, "Grund"), "nur_stab")
        with self.als(None):
            self.nein(stab_verben.rueckgabe(self.p, "Grund"), "nur_stab")
        self.assertEqual(self.impulse(), [])

    def test_s725_rueckgabe_widerruf(self):
        """Widerrufstest (k11-33 Nr. 24): einschalten, das Verb wirkt; der Gründer schaltet aus, dasselbe Verb verweigert."""
        self.ein(stab_verben.RUECKGABE)
        self.ok(self.rueckgabe())
        self.aus(stab_verben.RUECKGABE)
        self.nein(self.rueckgabe(grund="Noch einmal"), "stab_verb_aus")
        self.assertEqual(len(self.impulse()), 1)


class S725RueckgabeNachStart(Aufbau, ib.Basis):
    """k1 (a), Negativtest: Nach dem Start (`nach_start`) gibt nur der Gründer zurück (S-509)."""

    def test_s725_negativ_nach_start(self):
        self.ein(stab_verben.RUECKGABE)
        vorher = self.unveraendert()
        with self.im_lauf():
            daten = self.nein(stab_verben.rueckgabe(self.p, "Story zu groß"), "status_falsch")["daten"]
        self.assertEqual((daten["status"], daten["erlaubt"]), ("freigegeben", list(stab_verben.RUECKGABE_STATUS)))
        self.assertEqual(self.unveraendert(), vorher)
        self.ok(self.impuls())  # der Gründer weiter


class S725Epic(Aufbau):
    """k1 (b), 3.8: Der Stab legt Epics an, über die Anlage aus S-693. Abnehmen gehört nicht zum Verb."""

    def setUp(self):
        super().setUp()
        self.ziel = self.ziel_bereit()

    def anlegen(self, agent=STAB, parent=None, kriterien=None):
        with self.im_lauf(agent):
            return stab_verben.epic_anlegen(parent or self.ziel, **TEXT, kriterien=KRITERIEN if kriterien is None else kriterien)

    def epics(self):
        return self.wert("SELECT COUNT(*) FROM eintraege WHERE ebene = 'epic'")

    def test_s725_stab_legt_epic_an(self):
        schalter = self.ein(stab_verben.EPIC_ANLEGEN)
        daten = self.ok(self.anlegen())
        epic = daten["id"]
        self.assertTrue(epic.startswith("E-"))
        self.assertEqual((daten["status"], daten["schalter"]), ("bereit", schalter))
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (epic,)).fetchone()
            kriterium = db.execute("SELECT * FROM kriterien WHERE eintrag = ?", (epic,)).fetchone()
        self.assertEqual((zeile["ebene"], zeile["parent"], zeile["status"], zeile["ersteller"]), ("epic", self.ziel, "bereit", STAB))
        self.assertEqual((kriterium["schluessel"], kriterium["gesetzt_von"], kriterium["stufe"]), ("e1", STAB, "muss"))
        eintrag = self.pruefe_eintrag("stab.epic_anlegen")
        self.assertEqual((eintrag["daten"]["id"], eintrag["daten"]["parent"], eintrag["daten"]["schalter"]), (epic, self.ziel, schalter))
        with kern.lesen() as db:
            self.assertIsNone(prozesse.k6_schalter(db, prozesse.EPIC_E_PO), "der Schalter des E-PO aus S-693 bleibt aus, das Verb hat seinen eigenen")

    def test_s725_stab_legt_epic_in_der_sitzung_an(self):
        self.ein(stab_verben.EPIC_ANLEGEN)
        with self.in_sitzung():
            epic = self.ok(stab_verben.epic_anlegen(self.ziel, **TEXT, kriterien=KRITERIEN))["id"]
        self.assertEqual(self.letzter("stab.epic_anlegen")["herkunft"], "sitzung:s-725")
        self.assertEqual(self.wert("SELECT ersteller FROM eintraege WHERE id = ?", epic), STAB)

    def test_s725_negativ_andere_rolle(self):
        self.ein(stab_verben.EPIC_ANLEGEN)
        for agent in ANDERE:
            with self.subTest(agent=agent):
                self.nein(self.anlegen(agent=agent), "nur_stab")
        with self.im_lauf():
            self.nein(stab_verben.epic_anlegen(self.ziel, **TEXT, kriterien=KRITERIEN, architektenweg=True), "nur_stab")
        with self.als(None):
            self.nein(stab_verben.epic_anlegen(self.ziel, **TEXT, kriterien=KRITERIEN), "nur_stab")
        self.assertEqual(self.epics(), 0)

    def test_s725_negativ_dieselben_pruefungen_wie_s693(self):
        """Die Anlage aus S-693 prüft weiter: gültiges Ziel, Kriterien, Pflichtfelder. Abnehmen darf der Stab auch eingeschaltet nicht."""
        self.ein(stab_verben.EPIC_ANLEGEN)
        feature = self.feature_bereit(self.ziel)
        self.nein(self.anlegen(parent=feature), "parent_nicht_gueltig")
        self.nein(self.anlegen(kriterien=[]), "ohne_kriterien")
        with self.im_lauf():
            self.nein(stab_verben.epic_anlegen(self.ziel, **{**TEXT, "was": " "}, kriterien=KRITERIEN), "pflichtfeld_leer:was")
        self.assertEqual(self.epics(), 0)
        epic = self.ok(self.anlegen())["id"]
        with self.als(None):
            self.ok(prozesse.k6_einschalten_mensch("gruender", prozesse.EPIC_E_PO, GRUND))
        with self.im_lauf():
            self.nein(backlog.epic_abnehmen_e_po(epic), "nur_e_po")
        self.assertEqual(self.wert("SELECT status FROM eintraege WHERE id = ?", epic), "bereit")

    def test_s725_epic_anlegen_widerruf(self):
        """Widerrufstest (k11-33 Nr. 25)."""
        self.ein(stab_verben.EPIC_ANLEGEN)
        self.ok(self.anlegen())
        self.aus(stab_verben.EPIC_ANLEGEN)
        self.nein(self.anlegen(), "stab_verb_aus")
        self.assertEqual(self.epics(), 1)


class S725ZweitesAuge(Aufbau):
    """k1 (c), 2.8: Der Stab gibt bei Vier-Augen-Prozessen als andere Rolle das zweite Auge, nach der Regel und der Zieltor-Liste aus S-693."""

    def setUp(self):
        super().setUp()
        with self.als(STAB):
            self.prozess = self.ok(prozesse.prozess_anlegen("Abnahme", "qualitaet", ["Prüfen", "Bestätigen"], vier_augen=True))["id"]
            self.tor = self.ok(prozesse.prozess_anlegen("Zieltor", "qualitaet", ["Prüfen", "Bestätigen"], vier_augen=True))["id"]
            self.einfach = self.ok(prozesse.prozess_anlegen("Einfach", "qualitaet", ["Prüfen"]))["id"]

    def zieltore(self, prozess_kennungen=None):
        with self.als(None):
            return self.ok(prozesse.zieltore_setzen_mensch("gruender", [self.tor] if prozess_kennungen is None else prozess_kennungen, [], GRUND))

    def eingeschaltet(self):
        self.zieltore()
        return self.ein(stab_verben.ZWEITES_AUGE)

    def start(self, prozess=None, agent="a1-autor-1"):
        with self.als(agent):
            return self.ok(prozesse.durchlauf_start(prozess or self.prozess))["id"]

    def auge(self, durchlauf, agent=STAB):
        with self.im_lauf(agent):
            return stab_verben.zweites_auge(durchlauf, "fertig")

    def offen(self, durchlauf):
        return self.wert("SELECT ende FROM durchlaeufe WHERE id = ?", durchlauf) is None

    def test_s725_stab_gibt_das_zweite_auge(self):
        schalter = self.eingeschaltet()
        self.assertIsNone(self.wert("SELECT id FROM k6_rechte_schalter LIMIT 1"), "der Schalter aus S-693 bleibt aus, das Verb hat seinen eigenen")
        durchlauf = self.start()
        daten = self.ok(self.auge(durchlauf))
        self.assertEqual(daten["rollentrennung"], {"schalter": schalter, "erster": "a1-autor-1", "zweiter": STAB, "rollen": ["spec-autor", "stabs-agent"]})
        self.assertEqual((self.wert("SELECT beendet_von FROM durchlaeufe WHERE id = ?", durchlauf), self.wert("SELECT freigabe FROM durchlaeufe WHERE id = ?", durchlauf),
                          self.wert("SELECT ergebnis FROM durchlaeufe WHERE id = ?", durchlauf)), (STAB, None, "fertig"))
        eintrag = self.pruefe_eintrag("stab.zweites_auge")
        self.assertEqual((eintrag["daten"]["id"], eintrag["daten"]["prozess"], eintrag["daten"]["rollentrennung"]["schalter"]), (durchlauf, self.prozess, schalter))
        self.nein(self.auge(durchlauf), "bereits_beendet")

    def test_s725_stab_gibt_das_zweite_auge_ueber_die_cli(self):
        self.eingeschaltet()
        durchlauf = self.start()
        with self.im_lauf():
            code, text = self.firma("stab", "zweites-auge", durchlauf, "--ergebnis", "fertig")
        self.assertEqual(code, 0, text)
        self.assertFalse(self.offen(durchlauf))

    def test_s725_negativ_zieltor(self):
        """k1 (c): An einem Zieltor der Liste aus S-693 wird verweigert; es entscheidet ein Mensch."""
        self.eingeschaltet()
        durchlauf = self.start(self.tor)
        daten = self.nein(self.auge(durchlauf), "zieltor_mensch_entscheidet")["daten"]
        self.assertEqual((daten["kennung"], daten["streng"]), (self.tor, False))
        self.assertTrue(self.offen(durchlauf))

    def test_s725_negativ_liste_leer_fehlt_oder_unlesbar(self):
        """A6, fail-closed: Ohne Liste lässt sich das Verb nicht einschalten (`zieltore_leer`); wird sie danach leer, fehlt oder ist unlesbar, verweigert es
        bei eingeschaltetem Verb an jedem Durchlauf."""
        self.nein(self.schalten(stab_verben.ZWEITES_AUGE), "zieltore_leer")
        self.zieltore([])
        self.nein(self.schalten(stab_verben.ZWEITES_AUGE), "zieltore_leer")
        self.assertIsNone(self.schalter(stab_verben.ZWEITES_AUGE))
        self.eingeschaltet()
        self.zieltore([])
        durchlauf = self.start()
        self.assertTrue(self.nein(self.auge(durchlauf), "zieltor_mensch_entscheidet")["daten"]["streng"])
        for inhalt in (None, "kein json", json.dumps({"prozesse": [self.tor], "codes": [], "mehr": 1})):
            with self.subTest(inhalt=inhalt):
                if inhalt is None:
                    prozesse.zieltore_pfad().unlink(missing_ok=True)
                else:
                    prozesse.zieltore_pfad().write_text(inhalt, encoding="utf-8")
                self.assertTrue(self.nein(self.auge(durchlauf), "zieltor_mensch_entscheidet")["daten"]["streng"])
        self.assertTrue(self.offen(durchlauf))
        self.assertIsNotNone(self.schalter(stab_verben.ZWEITES_AUGE), "das Verb bleibt an, die Liste macht streng")

    def test_s725_negativ_stab_hat_selbst_gestartet(self):
        """`vier_augen_selbst` gilt weiter: Wer den Durchlauf gestartet hat, ist nicht das zweite Auge."""
        self.eingeschaltet()
        durchlauf = self.start(agent=STAB)
        self.nein(self.auge(durchlauf), "vier_augen_selbst")
        self.assertTrue(self.offen(durchlauf))

    def test_s725_negativ_andere_rolle_und_ohne_vier_augen(self):
        self.eingeschaltet()
        durchlauf = self.start()
        for agent in ANDERE:
            with self.subTest(agent=agent):
                self.nein(self.auge(durchlauf, agent=agent), "nur_stab")
        with self.im_lauf():
            self.nein(stab_verben.zweites_auge(durchlauf, "fertig", architektenweg=True), "nur_stab")
            self.nein(stab_verben.zweites_auge(durchlauf, " "), "pflichtfeld_leer:ergebnis")
            self.nein(stab_verben.zweites_auge("DL-99", "fertig"), "durchlauf_unbekannt")
        self.assertTrue(self.offen(durchlauf))
        einfach = self.start(self.einfach)
        self.nein(self.auge(einfach), "kein_vier_augen_prozess")
        self.assertTrue(self.offen(einfach))

    def test_s725_zweites_auge_widerruf(self):
        """Widerrufstest (k11-33 Nr. 26)."""
        self.eingeschaltet()
        self.ok(self.auge(self.start()))
        self.aus(stab_verben.ZWEITES_AUGE)
        durchlauf = self.start()
        self.nein(self.auge(durchlauf), "stab_verb_aus")
        self.assertTrue(self.offen(durchlauf))


class S725BefundZweitesAugeCode(Aufbau):
    """Nachbesserung, Befund 1 (A2 c): `stab zweites-auge` deckt auch den zweiten Fall aus Inventar 2.8, Codes mit der Decke `decke`. Ein Agent kann einen
    solchen Code nur an einen Menschen senden (`decke_mensch_entscheidet`); der Stab bestätigt die Nachricht dort als andere Rolle, nach der Regel und der
    Zieltor-Liste (`codes`) aus S-693. Am alten Stand kennt das Verb nur Durchläufe: Jede Kennung N-n verweigert dort `durchlauf_unbekannt`."""

    SENDER = "a1-po"
    CODE = "decision.request.option"  # Decke decke, nicht auf der Zieltor-Liste der Tests
    TOR = "incident.report.first"  # Decke decke, auf der Zieltor-Liste der Tests

    def setUp(self):
        super().setUp()
        self.ziel = self.ziel_bereit()

    def zieltore(self, codes):
        with self.als(None):
            return self.ok(prozesse.zieltore_setzen_mensch("gruender", ["PZ-90"] if codes else [], codes, GRUND))

    def eingeschaltet(self):
        self.zieltore([self.TOR])
        return self.ein(stab_verben.ZWEITES_AUGE)

    def senden(self, code=None, von=None, an="gruender"):
        with self.als(von or self.SENDER):
            return self.ok(bus.code_senden(an, code or self.CODE, self.ziel))["id"]

    def auge(self, nachricht, agent=STAB, ergebnis="bestätigt"):
        with self.im_lauf(agent):
            return stab_verben.zweites_auge(nachricht, ergebnis)

    def nachricht(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM nachrichten WHERE id = ?", (kennung,)).fetchone())

    def test_s725_befund_stab_gibt_das_zweite_auge_bei_decke_code(self):
        """Das Szenario des Befunds: An einen Agenten verweigert der Bus den Code; an den Gründer gesendet, bestätigt ihn der Stab als andere Rolle und
        schließt die Nachricht (wie `bus.erledigen_mensch` mit MITWISSEN). Die Kette trägt den Stab, den Schalter und die Rollen, das Ergebnis nur als sha256."""
        schalter = self.eingeschaltet()
        with self.als(self.SENDER):
            self.nein(bus.code_senden("a1-autor-1", self.CODE, self.ziel), "decke_mensch_entscheidet")
        kennung = self.senden()
        self.assertTrue(kennung.startswith("N-"))
        daten = self.ok(self.auge(kennung, ergebnis="Option B passt"))
        self.assertEqual((daten["id"], daten["art"], daten["code"]), (kennung, "code", self.CODE))
        self.assertEqual(daten["rollentrennung"], {"schalter": schalter, "erster": self.SENDER, "zweiter": STAB,
                                                   "rollen": [prozesse.rolle(self.SENDER), "stabs-agent"]})
        zeile = self.nachricht(kennung)
        self.assertEqual((zeile["status"], zeile["erledigt_code"]), ("erledigt", bus.MITWISSEN))
        eintrag = self.pruefe_eintrag("stab.zweites_auge")
        self.assertEqual((eintrag["daten"]["id"], eintrag["daten"]["art"], eintrag["daten"]["code"], eintrag["daten"]["an"],
                          eintrag["daten"]["rollentrennung"]["schalter"]), (kennung, "code", self.CODE, "gruender", schalter))
        self.assertNotIn("Option B passt", json.dumps(eintrag["daten"], ensure_ascii=False))
        self.nein(self.auge(kennung), "bereits_erledigt")
        with kern.lesen() as db:
            self.assertIsNone(prozesse.k6_schalter(db, prozesse.ZWEITES_AUGE_ROLLE), "der Schalter aus S-693 bleibt aus, das Verb hat seinen eigenen")

    def test_s725_befund_zweites_auge_code_ueber_die_cli(self):
        self.eingeschaltet()
        kennung = self.senden()
        with self.im_lauf():
            code, text = self.firma("stab", "zweites-auge", kennung, "--ergebnis", "bestätigt")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.nachricht(kennung)["status"], "erledigt")

    def test_s725_befund_negativ_zieltor_code(self):
        """k1 (c): Ein Code auf der Zieltor-Liste aus S-693 bleibt beim Menschen."""
        self.eingeschaltet()
        kennung = self.senden(self.TOR)
        daten = self.nein(self.auge(kennung), "zieltor_mensch_entscheidet")["daten"]
        self.assertEqual((daten["kennung"], daten["streng"]), (self.TOR, False))
        self.assertEqual(self.nachricht(kennung)["status"], "offen")

    def test_s725_befund_negativ_liste_leer_code(self):
        """A6, fail-closed: Wird die Liste leer oder fehlt sie, verweigert das eingeschaltete Verb auch an jedem Code."""
        self.eingeschaltet()
        kennung = self.senden()
        self.zieltore([])
        self.assertTrue(self.nein(self.auge(kennung), "zieltor_mensch_entscheidet")["daten"]["streng"])
        prozesse.zieltore_pfad().unlink(missing_ok=True)
        self.assertTrue(self.nein(self.auge(kennung), "zieltor_mensch_entscheidet")["daten"]["streng"])
        self.assertEqual(self.nachricht(kennung)["status"], "offen")

    def test_s725_befund_negativ_selbst_gesendet_andere_rolle_und_falsche_nachricht(self):
        """Wer gesendet hat, ist nicht das zweite Auge (`vier_augen_selbst`); nur der Stab; nur ein Code der Decke decke, der beim Menschen liegt."""
        self.eingeschaltet()
        eigene = self.senden(von=STAB)
        self.nein(self.auge(eigene), "vier_augen_selbst")
        kennung = self.senden()
        for agent in ANDERE:
            with self.subTest(agent=agent):
                self.nein(self.auge(kennung, agent=agent), "nur_stab")
        with self.im_lauf():
            self.nein(stab_verben.zweites_auge(kennung, "x", architektenweg=True), "nur_stab")
            self.nein(stab_verben.zweites_auge(kennung, " "), "pflichtfeld_leer:ergebnis")
            self.nein(stab_verben.zweites_auge("N-999", "x"), "nachricht_unbekannt")
        ohne_decke = self.senden("info.share")
        self.nein(self.auge(ohne_decke), "kein_decke_code")
        with kern.transaktion() as db:
            beim_agenten = bus.systemnachricht(db, self.SENDER, "a1-autor-1", self.CODE, self.ziel, decke="decke")
        self.nein(self.auge(beim_agenten), "decke_nicht_beim_menschen")
        for offen in (eigene, kennung, ohne_decke, beim_agenten):
            self.assertEqual(self.nachricht(offen)["status"], "offen")

    def test_s725_befund_zweites_auge_code_aus_bleibt_aus_und_widerruf(self):
        """Ausgeliefert aus: auch am Code `stab_verb_aus`. Widerruf (k11-33 Nr. 26): einschalten, das Verb wirkt am Code; ausschalten, es verweigert."""
        kennung = self.senden()
        self.assertEqual(self.nein(self.auge(kennung), "stab_verb_aus")["daten"]["verb"], "zweites_auge")
        self.eingeschaltet()
        self.ok(self.auge(kennung))
        self.aus(stab_verben.ZWEITES_AUGE)
        weitere = self.senden(an="sparring")
        self.nein(self.auge(weitere), "stab_verb_aus")
        self.assertEqual(self.nachricht(weitere)["status"], "offen")

    def eingang_von(self, wer):
        """Die Nachrichten im Eingang von `wer` (Agent über `bus.eingang`, Mensch über `bus.eingang_mensch`)."""
        if wer in kern.MENSCHEN:
            with self.als(None):
                return self.ok(bus.eingang_mensch(wer))["nachrichten"]
        with self.als(wer):
            return self.ok(bus.eingang())["nachrichten"]

    def test_s725_befund_ergebnis_steht_beim_absender_und_beim_menschen(self):
        """Befund 3 (und 1): Das Ergebnis des zweiten Auges geht nicht verloren. Absender und der Mensch, bei dem die Nachricht lag, lesen es in ihrem
        Eingang als Kenntnis des Stabs (weckt nicht) im Vorgang der Nachricht; die Kette trägt weiter nur die Prüfsumme. Am alten Stand schließt das Verb die
        Nachricht nur, `Option B passt` steht nirgends: kein Eingang hat eine Nachricht des Stabs, die Antwort hat kein Feld `antworten`."""
        self.eingeschaltet()
        kennung = self.senden()
        daten = self.ok(self.auge(kennung, ergebnis="Option B passt"))
        self.assertEqual(len(daten["antworten"]), 2)
        for wer in (self.SENDER, "gruender"):
            with self.subTest(wer=wer):
                [antwort] = [n for n in self.eingang_von(wer) if n["von"] == STAB]
                self.assertEqual((antwort["code"], antwort["vorgang"], antwort["decke"]), (stab_verben.ANTWORT_CODE, self.ziel, "auto"))
                self.assertIn(antwort["id"], daten["antworten"])
                self.assertIn("Option B passt", antwort["inhalt"])
                self.assertIn(kennung, antwort["inhalt"])
                self.assertTrue(bus.nur_kenntnis(antwort["code"]), "die Antwort weckt nicht")
        self.assertNotIn(kennung, [n["id"] for n in self.eingang_von("gruender")], "die bestätigte Nachricht selbst ist geschlossen")
        eintrag = self.letzter("stab.zweites_auge")
        self.assertEqual(eintrag["daten"]["antworten"], daten["antworten"])
        self.assertNotIn("Option B passt", json.dumps(eintrag["daten"], ensure_ascii=False))

    def test_s725_befund_ergebnis_erbt_die_marke_extern(self):
        """Befund 3: Trug die Nachricht Text von außen, trägt auch die Antwort die Marke (Text von außen bleibt Daten). Am alten Stand gibt es keine Antwort."""
        self.eingeschaltet()
        kennung = self.senden()
        with self.als(self.SENDER):
            self.ok(bus.inhalt_senden(kennung, "Text eines Kunden", extern=True))
        self.ok(self.auge(kennung, ergebnis="Option A"))
        [antwort] = [n for n in self.eingang_von(self.SENDER) if n["von"] == STAB]
        self.assertEqual((antwort["extern"], antwort.get("marke")), (True, "extern"))

    def test_s725_befund_decke_aus_der_nachrichtenzeile(self):
        """Befund 1 (kleinerer Punkt): Die Decke kommt aus der Spalte der Nachricht, wie bei `bus.erledigen`, nicht aus dem Katalog. Eine Nachricht, die mit
        Decke auto an den Gründer ging, braucht kein zweites Auge, auch wenn ihr Code im Katalog `decke` hat: `kein_decke_code`. Umgekehrt zählt eine Nachricht,
        die mit Decke `decke` gesendet wurde, auch wenn der Katalog den Code heute anders führt. Am alten Stand entscheidet der Katalog: Die erste wird
        geschlossen, die zweite verweigert `kein_decke_code`."""
        self.eingeschaltet()
        with kern.transaktion() as db:
            auto = bus.systemnachricht(db, self.SENDER, "gruender", self.CODE, self.ziel)  # Decke auto in der Zeile
            decke = bus.systemnachricht(db, self.SENDER, "gruender", "info.share", self.ziel, decke="decke")  # Katalog: auto
        self.nein(self.auge(auto), "kein_decke_code")
        self.assertEqual(self.nachricht(auto)["status"], "offen")
        self.assertEqual(self.ok(self.auge(decke))["code"], "info.share")
        self.assertEqual(self.nachricht(decke)["status"], "erledigt")

    def test_s725_befund_pflichtfelder_und_ohne_journal_an_der_nachricht(self):
        """Befund 1 (kleinerer Punkt, Testlücke): am Weg der Nachricht jedes leere Ergebnis `pflichtfeld_leer:ergebnis` und eine Nachricht ohne Eintrag im
        Journal `nachricht_ohne_journal` (wie `bus.erledigen_mensch`). Beides prüft der Code schon; der Test schließt die Lücke und ist darum am alten Stand
        grün. Nichts wird geschlossen, keine Antwort entsteht."""
        self.eingeschaltet()
        kennung = self.senden()
        with self.im_lauf():
            for leer in ("", " ", None):
                with self.subTest(ergebnis=leer):
                    self.nein(stab_verben.zweites_auge(kennung, leer), "pflichtfeld_leer:ergebnis")
        with kern.transaktion() as db:  # an `bus` vorbei, wie test_eingang_journal.ohne_journal
            db.execute("INSERT INTO nachrichten (id, von, an, code, decke, vorgang, frist, fingerprint, status, erstellt) "
                       "VALUES ('N-900', ?, 'gruender', ?, 'decke', ?, '', ?, 'offen', ?)",
                       (self.SENDER, self.CODE, self.ziel, bus._fingerprint(self.SENDER, "gruender", self.CODE, self.ziel), kern.jetzt_iso()))
        self.nein(self.auge("N-900"), "nachricht_ohne_journal")
        for offen in (kennung, "N-900"):
            self.assertEqual(self.nachricht(offen)["status"], "offen")
        self.assertEqual(self.wert("SELECT COUNT(*) FROM nachrichten WHERE von = ?", STAB), 0)
        self.assertEqual(self.decided("stab.zweites_auge"), [])


class S725GoPruefung(GoTest, Aufbau):
    """k1 (d), 1.6: Die bestehende Go-Prüfung des Stabs bleibt, wie sie ist: kein Schalter, kein neues Recht, auch nicht über die Stab-Verben."""

    def test_s725_go_pruefung_bleibt_positiv(self):
        """Ausgeliefert, alle Schalter der Stab-Verben aus: Der Stab vermerkt seine Go-Prüfung wie bisher."""
        self.assertNotIn("go_pruefung", stab_verben.VERBEN)
        self.assertEqual(self.wert("SELECT COUNT(*) FROM stab_verb_schalter"), 0)
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.ok(self.vermerk(kennung))
        self.assertEqual(self.wert("SELECT COUNT(*) FROM go_pruefungen"), 1)

    def test_s725_go_pruefung_bleibt_negativ(self):
        """Auch mit allen Stab-Verben eingeschaltet vermerkt außer dem Stab niemand (`nur_stab`), und an einem eigenen Schritt auch der Stab nicht."""
        with self.als(None):
            self.ok(prozesse.zieltore_setzen_mensch("gruender", ["PZ-90"], [], GRUND))
        for verb in stab_verben.VERBEN:
            self.ein(verb)
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        for agent in ANDERE:
            with self.subTest(agent=agent):
                self.nein(self.vermerk(kennung, agent=agent), "nur_stab")
        eigener = self.ok(self.go_anlegen(agent=STAB, zweck="Go vom Stab", paket=self.paket(self.story, "stab")))["id"]
        self.nein(self.vermerk(eigener), "go_selbst_angelegt")
        self.assertEqual(self.wert("SELECT COUNT(*) FROM go_pruefungen"), 0)


class S725Guard(FirmaTest):
    """A4: Im Guard ein eigener Zweig für `stab` mit Verb, wie beim Prüfvermerk."""

    BEFEHLE = ("./firma stab rueckgabe PL-1 --grund \"neu schneiden\"", "./firma stab epic-anlegen Z-1 --was Epic --kriterium \"e1|Umsatz > 0|zahl\"",
               "./firma stab zweites-auge DL-1 --ergebnis fertig")

    def guard(self, agent, befehl):
        import guard
        with self.als(agent):
            return guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": befehl}, "cwd": str(self.home)}))

    def test_s725_nur_der_stab_kommt_durch(self):
        (self.home / "geruest").mkdir()
        for befehl in self.BEFEHLE:
            with self.subTest(befehl=befehl):
                self.assertEqual(self.guard(STAB, befehl)[:2], (0, ""))
                for agent in ANDERE:
                    code, _, fehler = self.guard(agent, befehl)
                    self.assertEqual(code, 2, agent)
                    if agent in ("unternehmensarchitekt", "einheit-a-po"):  # die übrigen haben kein Bash im Profil (werkzeug_nicht_im_profil_Bash)
                        self.assertIn("firma_stab_verb_nur_stab", fehler)

    def test_s725_negativ_architektenweg_session_und_schalter(self):
        """`--als` am Verb bleibt `firma_als_architekt`; `./firma stab` ohne Verb und `stab schalten` bleiben dem Menschen, auch für den Stab."""
        (self.home / "geruest").mkdir()
        for befehl in self.BEFEHLE:
            with self.subTest(befehl=befehl):
                code, _, fehler = self.guard(STAB, befehl + " --als architekt")
                self.assertEqual(code, 2)
                self.assertIn("firma_als_architekt", fehler)
        for befehl in ("./firma stab", "./firma stab schalten rueckgabe an --grund g", "./firma stab --grund x rueckgabe PL-1"):
            for agent in (STAB, "einheit-a-po"):
                with self.subTest(befehl=befehl, agent=agent):
                    code, _, fehler = self.guard(agent, befehl)
                    self.assertEqual(code, 2)
                    self.assertIn("firma_nur_mensch", fehler)
