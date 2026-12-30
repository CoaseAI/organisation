"""S-647: die freigeschalteten Zeilen von E-16 auf dem Weg `--als architekt --vollmacht`, mit dem echten Block aus `model/platforms.yaml` und ohne Eingriff in
`vollmacht.WIRKSAM`. Je Paar (Zeile, Handlung oder Art) ein Positivfall (`FAELLE`); `Paare` liest die Paare aus `handlung_weg.E16` und scheitert, wenn eines
fehlt. Dazu die Negativfälle und der Widerruf am echten Stand."""
import contextlib
import contextvars
import inspect
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

import yaml

import backlog
import bus
import cli
import controlling
import dashboard
import dauerauftrag
import freigabe
import handlung_weg
import kern
import nachweis
import sicherung
import vollmacht
import zielrunden
from test_altbestand_k4 import alt
from test_einspielen import EinspielenTest, Launchd
from test_sicherung import GIT_UMGEBUNG, repo_anlegen
from test_teams import TEXTE, TeamTest
from test_vollmacht_weg import RUECKNAHME, WURZEL, ZIEL, WegTest

BLOCK = yaml.safe_load((WURZEL / "model" / "platforms.yaml").read_text(encoding="utf-8"))["vollmacht_architekt"]
FELDER = ("Handlung", "Gegenstand", "Ziel", "Wozu", "Danach", "Rücknahme")
# S-665 Nachbesserung, Befund 2: Nur die Handlungen und Arten der Zeile E16-04 (Budget) setzen einen Budgetwert; nur dort trägt die Nachricht wert_alt,
# wert_neu und waehrung. Eine Freigabe der Art kosten mit Kurs (`eur_je_usd`) setzt keinen Budgetwert (`freigabe._wirken`).
BUDGET_ZEILE = next(z for z in handlung_weg.E16 if z["id"] == "E16-04")
BUDGET_ZEILEN = "budget_zeilen_je_handlung"


def budget_erwartet(handlung, eintraege):
    """Setzt die Handlung einen Budgetwert? Ein Befehl der Zeile E16-04 immer, `freigabe.erteilen` nach der Art im Nachweis der Erteilung (`eintraege`)."""
    if handlung in BUDGET_ZEILE["cli"]:
        return True
    if handlung != "freigabe.erteilen":
        return False
    return any(e["art"] == "freigabe.erteilen" and (e.get("daten") or {}).get("art") in BUDGET_ZEILE["arten"]
               and "eur_je_usd" not in ((e.get("daten") or {}).get("gegenstand") or {}) for e in eintraege)

# (Zeile, "handlung" oder "art", Name) -> der Positivfall: (Klasse, Methode)
FAELLE = {
    ("E16-01", "art", "ziel"): ("Freigaben", "test_art_ziel"),
    ("E16-01", "art", "planung"): ("Freigaben", "test_art_planung"),
    ("E16-02", "art", "organisation"): ("Freigaben", "test_art_organisation"),
    ("E16-02", "art", "architekt"): ("Freigaben", "test_art_architekt"),
    ("E16-02", "art", "rahmen"): ("Freigaben", "test_art_rahmen"),
    ("E16-02", "art", "regel"): ("Freigaben", "test_art_regel"),
    ("E16-04", "art", "budget"): ("Freigaben", "test_art_budget"),
    ("E16-04", "art", "kosten"): ("Freigaben", "test_art_kosten"),
    ("E16-04", "handlung", "plan"): ("Befehle", "test_plan"),
    ("E16-04", "handlung", "wochenbudget.setzen"): ("Befehle", "test_wochenbudget_setzen"),
    ("E16-04", "handlung", "kosten"): ("Befehle", "test_kosten"),
    ("E16-05", "handlung", "ziel.anlegen"): ("Befehle", "test_ziel_anlegen"),
    ("E16-06", "handlung", "ziel.abnehmen"): ("Befehle", "test_ziel_abnehmen_trotz"),
    ("E16-07", "handlung", "verwerfen.ziel_freigegeben"): ("Befehle", "test_verwerfen_freigegebenes_ziel"),
    # U17g (F4): E16-07 führt Story und Feature nur für die Stab-Sitzung. Der Fall je Paar zeigt die Wirkung am echten Stand: Die Vollmacht verwirft weiter
    # nur das freigegebene Ziel (S-647), Story und Feature bleiben gebunden.
    ("E16-07", "handlung", "verwerfen.story"): ("Befehle", "test_s2_verwerfen_story_unter_vollmacht_bleibt_gebunden"),
    ("E16-07", "handlung", "verwerfen.feature"): ("Befehle", "test_s2_verwerfen_feature_unter_vollmacht_bleibt_gebunden"),
    ("E16-08", "handlung", "planung.starten"): ("Befehle", "test_planung_starten"),
    ("E16-09", "handlung", "einspielen"): ("Stand", "test_einspielen"),
    ("E16-09", "handlung", "update"): ("Stand", "test_update"),
    ("E16-10", "handlung", "team.einstellen"): ("Einstellen", "test_team_einstellen"),
    ("E16-11", "handlung", "nachweis.korrektur"): ("Befehle", "test_nachweis_korrektur"),
    ("E16-13", "handlung", "dauerauftrag.erteilen"): ("Befehle", "test_dauerauftrag_erteilen"),
    ("E16-13", "handlung", "dauerauftrag.widerrufen"): ("Befehle", "test_dauerauftrag_widerrufen"),
    ("E16-21", "handlung", "buendel.uebernehmen"): ("Befehle", "test_buendel_uebernehmen"),
}


class Echt:
    """Der echte Block im Modell der Test-Firma und die Zusagen, die jeder Positivfall prüft. Wird vor eine Klasse mit `FirmaTest` gemischt."""
    sitzung = WegTest.sitzung
    firma = WegTest.firma
    gelingt_unter = WegTest.gelingt
    verweigert_unter = WegTest.verweigert
    meldungen = WegTest.meldungen

    def setUp(self):
        super().setUp()
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"] = {**(modell.get("platforms") or {}), "vollmacht_architekt": BLOCK}
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")

    def zusagen(self, handlung, wirken):
        """`wirken` führt die Handlung aus. Danach: Nachweise mit Grundlage vollmacht und aktueller Fassung, genau eine vollständige Nachricht, die niemanden
        weckt, und sichtbar in der Lage und in der Datei des Dashboards."""
        vorher, nachrichten = len(kern.nachweise_lesen()), len(self.meldungen())
        wirken()
        neu = [e for e in kern.nachweise_lesen()[vorher:] if e["ergebnis"] == "DECIDED" and e["agent"] == "unternehmensarchitekt"]
        self.assertTrue(neu)
        for eintrag in neu:
            self.assertEqual((eintrag["auftrag"]["art"], eintrag["auftrag"]["fassung"]), ("vollmacht", BLOCK["fassung"]), eintrag["art"])
        meldungen = self.meldungen()[nachrichten:]
        self.assertEqual(len(meldungen), 1, meldungen)
        zeilen = meldungen[0].split("\n")
        # S-665: nach den Feldern `klasse`, dazu keine oder alle drei Werte einer Budgethandlung
        titel = [z.split(":", 1)[0] for z in zeilen]
        self.assertIn(titel, ([*FELDER, "klasse"], [*FELDER, "klasse", *vollmacht.BUDGET_FELDER]))
        # S-665 Nachbesserung, Befund 2: die drei Werte genau dann, wenn die Handlung einen Budgetwert setzt (`budget_erwartet`), sonst keiner
        erwartet = [*FELDER, "klasse", *(vollmacht.BUDGET_FELDER if budget_erwartet(handlung, neu) else ())]
        self.assertEqual(titel, erwartet, f"{BUDGET_ZEILEN}: {handlung}")
        self.assertIn(zeilen[len(FELDER)], [f"klasse: {k}" for k in vollmacht.KLASSEN])
        for zeile in zeilen:
            wert = zeile.split(":", 1)[1].strip()
            self.assertTrue(wert and not vollmacht.PLATZHALTER.search(wert), zeile)
        self.assertEqual(zeilen[0], f"Handlung: {handlung}")
        self.assertEqual(zeilen[len(FELDER) - 1], f"Rücknahme: {RUECKNAHME}")  # S-668 (c): die Rücknahme des Aufrufs, wörtlich
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM nachrichten WHERE code = ? ORDER BY rowid DESC LIMIT 1", (bus.ENTSCHEIDUNG,)).fetchone()
            lage = dashboard.unternehmen(lokal=True)
        self.assertEqual((zeile["an"], zeile["code"].split(".")[0], zeile["frist"] or ""), ("gruender", "info", ""))
        self.assertIn(vollmacht.ANZEIGE_TITEL, lage)  # die Datenquelle des Dashboards (`dashboard.erzeugen` schreibt genau diesen Text)
        self.assertIn(zeile["id"], lage)
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            cli.main(["lage"])
        self.assertIn(vollmacht.ANZEIGE_TITEL, ausgabe.getvalue())
        self.assertIn(zeile["id"], ausgabe.getvalue())
        self.assertTrue(kern.kette_pruefen()["ok"])

    def handeln(self, handlung, *befehl):
        self.zusagen(handlung, lambda: self.gelingt_unter(*befehl, "--mensch", "gruender"))

    def wert(self, sql, *parameter):
        with kern.lesen() as db:
            zeile = db.execute(sql, parameter).fetchone()
        return None if zeile is None else zeile[0]

    def planwert(self, ebene, bezug, topf):
        return self.wert("SELECT betrag_eur FROM plaene WHERE ebene = ? AND bezug = ? AND topf = ?", ebene, bezug, topf)

    def wochenwert(self, einheit):
        """Der stehende Betrag in USD (`woche` leer)."""
        return self.wert("SELECT betrag_usd FROM wochenbudgets WHERE einheit = ? AND woche = ''", einheit)


class Basis(Echt, WegTest):
    def setUp(self):
        WegTest.setUp(self)
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"]["vollmacht_architekt"] = BLOCK
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")

    def gruender(self, funktion, *argumente):
        with self.als(None):
            return self.ok(funktion("gruender", *argumente))


class Freigaben(Basis):
    def antrag(self, art, gegenstand):
        with kern.transaktion() as db:
            return freigabe.antrag_einfuegen(db, art, gegenstand, "Probe", "warum", "risiko", "rollback", "nachweis", "stabs-agent")

    def erteilen(self, kennung):
        self.handeln("freigabe.erteilen", "freigabe", "erteilen", kennung)
        self.assertEqual(self.wert("SELECT status FROM freigaben WHERE id = ?", kennung), "erteilt")

    def test_art_ziel(self):
        ziel = self.ziel_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'entwurf' WHERE id = ?", (ziel,))
            gegenstand = zielrunden.antrag_ergaenzen(db, {"eintrag": ziel})  # S-1678: mit der gebundenen Fassung wie der echte Antrag
        self.erteilen(self.antrag("ziel", gegenstand))
        self.assertEqual(self.wert("SELECT status FROM eintraege WHERE id = ?", ziel), "bereit")

    def test_art_planung(self):
        feature = self.feature_bereit()
        self.story_bereit(feature, freigeben=False)
        planung_id = self.planung_von(feature)["id"]
        self.teams_fertig(planung_id)
        with self.als("stabs-agent"):
            kennung = self.ok(freigabe.freigabe_anfragen("planung", "P", "w", "r", "rb", "n", {"planung": planung_id}))["id"]
        self.erteilen(kennung)
        self.assertEqual(self.wert("SELECT status FROM planungen WHERE id = ?", planung_id), "freigegeben")

    def test_art_organisation(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO zustimmungen (id, produkt, version, commit_hash, org_version, basis_commit, basis_version, story, pfade, regeln, ergebnis, "
                       "begruendung, agent, run, ts) VALUES ('ZU-1', 'organisation', '0.0.2', 'abc', '0.0.2', 'abc', '0.0.1', 'S-1', '[]', '[]', 'ausserhalb', "
                       "'Grund', 'unternehmensarchitekt', '', ?)", (kern.jetzt_iso(),))
        self.erteilen(self.antrag("organisation", {"zustimmung": "ZU-1"}))
        self.assertEqual(self.wert("SELECT ergebnis FROM zustimmungen WHERE id = 'ZU-1'"), "freigegeben")

    def test_art_architekt(self):
        self.erteilen(self.antrag("architekt", {"auftrag": "Die Doku prüfen"}))

    def test_art_rahmen(self):
        vorher = json.loads(kern.rahmen_pfad().read_text(encoding="utf-8"))
        self.erteilen(self.antrag("rahmen", {}))
        nachher = json.loads(kern.rahmen_pfad().read_text(encoding="utf-8"))
        self.assertNotEqual(nachher, vorher)
        self.assertEqual(nachher["status"], "festgelegt")

    def test_art_regel(self):
        self.erteilen(self.antrag("regel", {"regel": "Berichte sind kurz", "gilt_fuer": "alle"}))
        self.assertEqual(self.wert("SELECT COUNT(*) FROM regeln WHERE regel = 'Berichte sind kurz'"), 1)

    def test_art_budget(self):
        self.gruender(controlling.plan_setzen_mensch, "einheit", "A", "betrieb", 100)
        gegenstand = {"ebene": "einheit", "id": "A", "topf": "betrieb"}
        darueber = self.antrag("budget", {**gegenstand, "betrag": 201})
        self.verweigert_unter("vollmacht_ausnahme:e", "freigabe", "erteilen", darueber, "--mensch", "gruender")
        self.assertEqual(self.planwert("einheit", "A", "betrieb"), 100)
        self.erteilen(self.antrag("budget", {**gegenstand, "betrag": 200}))
        self.assertEqual(self.planwert("einheit", "A", "betrieb"), 200)

    def test_art_kosten(self):
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.erteilen(self.antrag("kosten", {"posten": "posten", "art": "fix", "jahreswert": 150}))
        self.assertEqual(self.wert("SELECT jahreswert_eur FROM kosten WHERE posten = 'posten'"), 150)

    def test_wirkung_zahlung_und_kundenkontakt_bleiben_beim_gruender(self):
        for wirkung in vollmacht.AUSNAHME_WIRKUNGEN:
            with self.subTest(wirkung=wirkung):
                kennung = self.antrag("aktion", {"frei": True, "wirkung": wirkung})
                self.verweigert_unter("vollmacht_ausnahme:d", "freigabe", "erteilen", kennung, "--mensch", "gruender")
        self.assertEqual(self.meldungen(), [])


class Befehle(Basis):
    def test_buendel_uebernehmen(self):
        """S-1745 (E16-21): mit eingeschaltetem k9-Schalter; die Weigerungen stehen in tests/test_vollmacht_buendel.py."""
        repo = self.home / "produkte" / "organisation"
        repo_anlegen(repo, "code.py", "print(1)\n")

        def git(*teile):
            return subprocess.run(["git", "-C", str(repo), *teile], capture_output=True, text=True, check=True, env={**os.environ, **GIT_UMGEBUNG}).stdout.strip()

        git("checkout", "-q", "-b", "vorarbeit")
        git("commit", "-q", "--allow-empty", "-m", "vorarbeit")
        kopf = git("rev-parse", "HEAD")
        datei = self.home / "vorarbeit.bundle"
        git("bundle", "create", "-q", str(datei), "vorarbeit", "^HEAD~1")
        git("checkout", "-q", "-")
        git("branch", "-q", "-D", "vorarbeit")
        self.gruender(backlog.k9_einschalten_mensch, "buendel_uebernehmen_architekt", "Fixture: Wort des Gründers")
        self.handeln("buendel.uebernehmen", "buendel", "uebernehmen", str(datei), kopf)
        self.assertEqual(git("rev-parse", f"refs/buendel/{kopf}"), kopf)

    def test_plan(self):
        self.gruender(controlling.plan_setzen_mensch, "einheit", "A", "betrieb", 100)
        self.assertEqual(self.planwert("einheit", "A", "betrieb"), 100)
        self.handeln("plan", "plan", "einheit", "A", "betrieb", "200")
        self.assertEqual(self.planwert("einheit", "A", "betrieb"), 200)

    def test_wochenbudget_setzen(self):
        self.gruender(controlling.wochenbudget_setzen_mensch, "A", 10)
        self.assertEqual(self.wochenwert("A"), 10)
        self.handeln("wochenbudget.setzen", "wochenbudget", "setzen", "A", "20")
        self.assertEqual(self.wochenwert("A"), 20)
        self.verweigert_unter("vollmacht_ausnahme:e", "wochenbudget", "setzen", "A", "21", "--mensch", "gruender")
        self.assertEqual(self.wochenwert("A"), 20)

    def test_kosten(self):
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.handeln("kosten", "kosten", "posten", "fix", "150")
        self.assertEqual(self.wert("SELECT jahreswert_eur FROM kosten WHERE posten = 'posten'"), 150)

    def test_ziel_anlegen(self):
        self.handeln("ziel.anlegen", *ZIEL)
        self.assertEqual(self.wert("SELECT COUNT(*) FROM eintraege WHERE ebene = 'ziel'"), 1)

    def test_ziel_abnehmen_trotz(self):
        ziel = self.ziel_bereit()
        with mock.patch.object(backlog, "_kinder_abgenommen"):  # die Arbeit unter dem Ziel ist nicht Gegenstand; alle anderen Prüfungen laufen
            self.handeln("ziel.abnehmen", "ziel", "abnehmen", ziel, "--trotz")
        self.assertEqual(self.wert("SELECT status FROM eintraege WHERE id = ?", ziel), "abgenommen")

    def test_verwerfen_freigegebenes_ziel(self):
        ziel = self.ziel_bereit()
        self.handeln("verwerfen", "verwerfen", ziel)
        self.assertEqual(self.wert("SELECT status FROM eintraege WHERE id = ?", ziel), "verworfen")

    def test_verwerfen_anderer_eintraege_bleibt_gebunden(self):
        ziel = self.ziel_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'entwurf' WHERE id = ?", (ziel,))
        self.verweigert_unter("nur_gruender_terminal", "verwerfen", ziel, "--mensch", "gruender")
        self.assertEqual(self.meldungen(), [])

    def verwerfen_bleibt_gebunden(self, ebene, kennung):
        """U17g (F4): Die Handlung steht in E16-07, unter Vollmacht verweigert `verwerfen` aber weiter `nur_gruender_terminal` mit `nur_freigegebenes_ziel`."""
        self.assertEqual(handlung_weg.zeile_fuer(handlung_weg.VERWERFEN_STAB_SITZUNG[ebene])["id"], "E16-07")
        vorher = self.wert("SELECT status FROM eintraege WHERE id = ?", kennung)
        code, text = self.firma("verwerfen", kennung, "--mensch", "gruender")
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertIn("nur_freigegebenes_ziel", text)
        self.assertEqual((self.wert("SELECT status FROM eintraege WHERE id = ?", kennung), self.meldungen()), (vorher, []))

    def test_s2_verwerfen_story_unter_vollmacht_bleibt_gebunden(self):
        self.verwerfen_bleibt_gebunden("story", self.story_bereit())

    def test_s2_verwerfen_feature_unter_vollmacht_bleibt_gebunden(self):
        self.verwerfen_bleibt_gebunden("feature", self.feature_bereit())

    def test_planung_starten(self):
        ziel = self.ziel_bereit()
        self.gruender(controlling.plan_setzen_mensch, "ziel", ziel, "betrieb", 1000)
        self.handeln("planung.starten", "planung", "starten", "--etappen", "2")
        self.assertEqual(self.wert("SELECT COUNT(*) FROM planungen"), 1)

    def test_nachweis_korrektur(self):
        alt("takt.einmal", {"gestartet": 0}, "takt")
        with kern.im_kontext(kern.plattform_kontext("cli")):
            kern.nachweis("cli.probe", {})  # erster Eintrag der Fassung 2: Er setzt die Grenze
        zeile = alt("takt.einmal", {"gestartet": 0}, "takt")  # eine Zeile der Fassung 1 hinter der Grenze
        datei = self.home / "korrektur.csv"
        datei.write_text(f"seq,klasse\n{zeile['seq']},fassung1_nach_grenze\n", encoding="utf-8")
        self.handeln("nachweis.korrektur", "nachweis", "korrektur", "--datei", str(datei))
        self.assertEqual(self.letzter(nachweis.KORREKTUR_ART)["ergebnis"], "DECIDED")

    def test_dauerauftrag_erteilen(self):
        self.handeln("dauerauftrag.erteilen", "dauerauftrag", "erteilen", "--umfang", "story.fortsetzen")
        self.assertEqual(self.wert("SELECT COUNT(*) FROM dauerauftraege"), 1)

    def test_dauerauftrag_widerrufen(self):
        kennung = self.gruender(dauerauftrag.erteilen_mensch, ["story.fortsetzen"])["id"]
        self.handeln("dauerauftrag.widerrufen", "dauerauftrag", "widerrufen", kennung)
        self.assertTrue(self.wert("SELECT widerrufen FROM dauerauftraege WHERE id = ?", kennung))


class Einstellen(Echt, TeamTest):
    def test_team_einstellen(self):
        import hr
        with self.als(None):
            self.ok(hr.team_anlegen_mensch("gruender", "A2", "A", "Web", "Mandat", TEXTE))
        self.handeln("team.einstellen", "team", "einstellen", "a2-texte-1", "--team", "A2", "--rolle", "Texte", "--zweck", "Z", "--mandat", "M",
                     "--faehigkeit", "texte_en")
        self.assertIn("a2-texte-1", kern.modell()["agents"])


class Stand(Echt, EinspielenTest):
    """E16-09 am echten Git-Repo des Gerüsts: ein Stand, der nur Doku ändert."""

    def doku_stand(self):
        vorher = self.kopf()
        ordner = self.home / "geruest"
        (ordner / "docs").mkdir(exist_ok=True)
        (ordner / "docs" / "stand.md").write_text("neu\n", encoding="utf-8")
        for befehl in (("add", "docs/stand.md"), ("commit", "-q", "-m", "doku")):
            sicherung.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *befehl, ordner=ordner)
        neu = self.kopf()
        sicherung.git("tag", "org-doku", neu, ordner=ordner)
        sicherung.git("checkout", "-q", "--detach", vorher, ordner=ordner)
        return vorher, neu

    def test_einspielen(self):
        _, neu = self.doku_stand()
        with self.launchd(Launchd(True, [111])):
            self.handeln("einspielen", "einspielen", "--ref", neu)
        self.assertEqual(self.kopf(), neu)

    def test_update(self):
        _, neu = self.doku_stand()
        self.handeln("update", "update", "--ref", neu)
        self.assertEqual(self.kopf(), neu)

    def test_update_ohne_nachricht_bleibt_der_alte_stand(self):
        alt_stand, neu = self.doku_stand()
        with mock.patch.object(bus, "plattform_senden", side_effect=kern.Verweigert("bus_nicht_schreibbar")):
            self.verweigert_unter("bus_nicht_schreibbar", "update", "--ref", neu, "--mensch", "gruender")
        self.assertEqual((self.kopf(), self.meldungen()), (alt_stand, []))

    def verwaister_lauf(self):
        """Ein Lauf, dessen Launcher nicht mehr lebt: ein beendeter Prozess. Die eigene PID ginge nicht, denn dann käme der Aufruf für den Weg des Architekten
        aus diesem Lauf (`architekt_nur_ausserhalb_der_firma`)."""
        beendet = subprocess.Popen([sys.executable, "-c", ""])
        beendet.wait()
        eintrag = {"run": "L-77", "agent": "a1-autor-1", "instanz": "I-77", "modell": "claude-haiku-5-5", "gegenstand": "g", "story": "", "kette": "",
                   "topf": "betrieb", "einheit": "A", "org_version": "0.3.0", "start": kern.jetzt_iso(), "launcher_pid": beendet.pid,
                   "launcher_start": "ein anderer Zeitpunkt", "max_usd": 1.5}
        kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-77" / "prozess.json", eintrag)

    def verwaist_abgeraeumt(self):
        self.assertFalse((kern.laufzeit() / "laeufe" / "L-77" / "prozess.json").exists())
        self.assertIsNotNone(self.letzter("launcher.lauf_verwaist"))

    def test_einspielen_mit_verwaistem_lauf_meldet_nur_das_einspielen(self):
        _, neu = self.doku_stand()
        self.verwaister_lauf()
        with self.launchd(Launchd(True, [111])):
            self.gelingt_unter("einspielen", "--ref", neu, "--mensch", "gruender")
        self.verwaist_abgeraeumt()
        meldungen = self.meldungen()
        self.assertEqual(len(meldungen), 1, meldungen)
        zeilen = meldungen[0].split("\n")
        self.assertEqual(zeilen[0], "Handlung: einspielen")
        self.assertNotIn("launcher.", zeilen[1])
        self.assertNotIn("buchung.", zeilen[1])

    def test_verweigertes_einspielen_mit_verwaistem_lauf_meldet_nichts(self):
        vorher = self.kopf()
        self.verwaister_lauf()
        with self.launchd(Launchd(True, [111])):
            code, text = self.firma("einspielen", "--ref", "gibt-es-nicht", "--mensch", "gruender")
        self.assertEqual(code, 1, text)
        self.verwaist_abgeraeumt()
        self.assertEqual((self.kopf(), self.meldungen()), (vorher, []))

    def test_einspielen_vormerken_verweigert(self):
        _, neu = self.doku_stand()
        with self.launchd(Launchd(True, [111])):
            self.verweigert_unter("vollmacht_ohne_vormerken", "einspielen", "--ref", neu, "--vormerken", "--mensch", "gruender")
        self.assertEqual(self.meldungen(), [])


class Paare(Basis):
    def test_jedes_paar_aus_e16_hat_einen_positivfall(self):
        paare = set()
        for zeile in handlung_weg.E16:
            if zeile["bindung"] == handlung_weg.NUR_TERMINAL and zeile["vollmacht"]:
                paare |= {(zeile["id"], "handlung", h) for h in (*zeile["cli"], *zeile["intern"])}
                paare |= {(zeile["id"], "art", a) for a in zeile["arten"]}
        self.assertEqual(paare, set(FAELLE))
        for paar, (klasse, methode) in FAELLE.items():
            with self.subTest(paar=paar):
                self.assertTrue(callable(getattr(globals()[klasse], methode, None)))
        self.assertEqual(vollmacht.WIRKSAM, frozenset(p[0] for p in paare))

    def test_block_am_stand_ist_aktiv_mit_allen_ausnahmen(self):
        self.assertEqual(vollmacht.aktive_fassung(BLOCK), BLOCK["fassung"])
        self.assertEqual(sorted(a["id"] for a in BLOCK["ausnahmen"]), list(vollmacht.AUSNAHME_IDS))


class NegativEcht(Basis):
    """Regression am freigeschalteten Stand, ohne Eingriff in `vollmacht.WIRKSAM`."""

    def nichts_geschehen(self):
        self.assertEqual((self.ziele_zahl(), self.meldungen()), (0, []))

    def ziele_zahl(self):
        return self.wert("SELECT COUNT(*) FROM eintraege WHERE ebene = 'ziel'")

    def block_setzen(self, **aenderung):
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"]["vollmacht_architekt"] = {**BLOCK, **aenderung}
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")

    def test_ohne_grund(self):
        ausgabe = io.StringIO()
        with self.sitzung(), contextlib.redirect_stdout(ausgabe):
            self.assertEqual(cli.main([*ZIEL, "--mensch", "gruender", "--als", "architekt", "--vollmacht"]), 1)
        self.assertTrue(ausgabe.getvalue().startswith("REFUSED pflichtfeld_leer:grund"), ausgabe.getvalue())
        self.nichts_geschehen()

    def test_inaktiv(self):
        self.block_setzen(aktiv=False)
        self.verweigert_unter("vollmacht_inaktiv", *ZIEL, "--mensch", "gruender")
        self.nichts_geschehen()

    def antwort_aus_sitzung(self, handlung, **umgebung):
        """Die Antwort des Wegs in der Session des Architekten, wie die CLI ihn ruft, mit zusätzlichen Variablen in `umgebung`."""
        def aufruf():
            kern.einstieg("cli")
            return dauerauftrag.als_architekt(handlung, vollmacht=True, grund="Warum")
        with self.sitzung(), mock.patch.dict(os.environ, umgebung):
            return contextvars.copy_context().run(aufruf)

    def test_aus_lauf_mit_variable(self):
        self.nein(self.antwort_aus_sitzung("ziel.anlegen", COASE_RUN="L-1"), "architekt_nur_ausserhalb_der_firma")
        self.nichts_geschehen()

    def test_aus_prozess_von_firma_lauf_ohne_variable(self):
        marke = kern.laufzeit() / "laeufe" / "L-1"
        marke.mkdir(parents=True, exist_ok=True)
        (marke / "prozess.json").write_text(json.dumps({"run": "L-1", "launcher_pid": 4242}), encoding="utf-8")
        with mock.patch.object(kern, "elternkette", return_value=[(4242, "python3")]):
            self.verweigert_unter("architekt_nur_ausserhalb_der_firma", *ZIEL, "--mensch", "gruender")
        self.nichts_geschehen()

    def test_notweg_unlesbare_elternkette(self):
        with mock.patch.object(kern, "elternkette", side_effect=OSError("nicht lesbar")):
            self.verweigert_unter("architekt_nur_ausserhalb_der_firma", *ZIEL, "--mensch", "gruender")
        self.nichts_geschehen()

    def test_go_vorab(self):
        self.verweigert_unter("vollmacht_ausnahme:c", "planung", "go-vorab", "PL-0", "--mensch", "gruender")
        self.nichts_geschehen()

    def schritt(self, kennung, art):
        with kern.transaktion() as db:
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                       "VALUES (?, ?, 'S-1', 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'stabs-agent', ?)", (kennung, art, kern.jetzt_iso()))

    def test_go_schritt(self):
        self.nein(self.antwort_aus_sitzung("aussen.beginnen.go"), "vollmacht_ausnahme:c")

    def test_go_schritt_an_der_cli(self):
        self.schritt("AS-1", "go")
        self.verweigert_unter("vollmacht_ausnahme:c", "aussen", "beginnen", "AS-1", "--mensch", "gruender")
        self.assertEqual(self.wert("SELECT status FROM aussenschritte WHERE id = 'AS-1'"), "anfrage")
        self.nichts_geschehen()

    def test_anderer_aussenschritt_an_der_cli_bleibt_wie_bisher(self):
        self.schritt("AS-2", "werkzeug")
        self.verweigert_unter("nur_gruender_terminal", "aussen", "beginnen", "AS-2", "--mensch", "gruender")
        self.assertEqual(self.wert("SELECT status FROM aussenschritte WHERE id = 'AS-2'"), "anfrage")
        self.nichts_geschehen()

    def test_vollmacht_aendern_ueber_den_architektenweg(self):
        for befehl in (("vollmacht", "setzen", "--fassung", BLOCK["fassung"]), ("vollmacht", "widerrufen")):
            with self.subTest(befehl=befehl[1]):
                self.verweigert_unter("vollmacht_ausnahme:a", *befehl, "--mensch", "gruender")
        self.assertIsNone(vollmacht.widerrufen_seit())

    def test_nachricht_nicht_schreibbar(self):
        with mock.patch.object(bus, "plattform_senden", side_effect=kern.Verweigert("bus_nicht_schreibbar")):
            self.verweigert_unter("bus_nicht_schreibbar", *ZIEL, "--mensch", "gruender")
        self.nichts_geschehen()

    def test_widerruf_in_der_stab_sitzung_dann_nur_terminal(self):
        self.gelingt_unter(*ZIEL, "--mensch", "gruender")
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid):
            self.ok(vollmacht.widerrufen_mensch("gruender"))
        self.verweigert_unter("nur_gruender_terminal", *ZIEL, "--mensch", "gruender")
        self.assertEqual((self.ziele_zahl(), len(self.meldungen())), (1, 1))


class S668Ruecknahme(Basis):
    """S-668 (E7-f4): Unter `--vollmacht` hat die Rücknahme eine von vier Formen (`vollmacht.ruecknahme_pruefen`). Am echten Block und an einer wirksamen
    Zeile (E16-05, `ziel anlegen`). Je Form ein Positivfall mit der Rücknahme wörtlich in `info.gruender.entscheidung`, dazu die Weigerungen ohne Wirkung."""

    def zustand(self):
        """Der Inhalt aller Tabellen außer der Nachweiskette: Dort steht jede Weigerung."""
        with kern.lesen() as db:
            namen = [z[0] for z in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
            return {n: sorted(repr(tuple(z)) for z in db.execute(f'SELECT * FROM "{n}"')) for n in namen if "nachweis" not in n}

    def ziele_zahl(self):
        return self.wert("SELECT COUNT(*) FROM eintraege WHERE ebene = 'ziel'")

    def ziel_mit(self, ruecknahme):
        return self.firma(*ZIEL, "--mensch", "gruender", ruecknahme=ruecknahme)

    def abgelehnt(self, grund, ruecknahme):
        code, text = self.ziel_mit(ruecknahme)
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith(f"REFUSED {grund}"), text)

    def gueltig(self, ruecknahme):
        """DECIDED, genau eine Nachricht `info.gruender.entscheidung`, und ihre letzte Zeile trägt die Rücknahme wörtlich."""
        vorher = len(self.meldungen())
        code, text = self.ziel_mit(ruecknahme)
        self.assertEqual(code, 0, text)
        self.assertEqual(self.ziele_zahl(), 1)
        neu = self.meldungen()[vorher:]
        self.assertEqual(len(neu), 1, neu)
        self.assertEqual(neu[0].split("\n")[len(FELDER) - 1], f"Rücknahme: {ruecknahme}")  # S-665: danach folgt `klasse`
        self.assertTrue(kern.kette_pruefen()["ok"])

    def ungueltig(self, wert, grund="ruecknahme_ungueltig"):
        with self.assertRaises(kern.Verweigert) as fehler:
            vollmacht.ruecknahme_pruefen(wert)
        self.assertEqual(fehler.exception.grund, grund, wert)

    # (a)
    def test_s668_a_irgendwas_und_unbekanntes_verb_verweigert_ohne_zustand_und_nachricht(self):
        self.abgelehnt("pflichtfeld_leer:ruecknahme", "")  # die erste Weigerung legt Verwaltungszeilen an; sie gehören nicht zum Vergleich
        vorher = self.zustand()
        for ruecknahme in ("irgendwas", "./firma unbekanntesverb"):
            with self.subTest(ruecknahme=ruecknahme):
                self.abgelehnt("ruecknahme_ungueltig", ruecknahme)
                self.assertEqual(self.zustand(), vorher)
        self.assertEqual((self.ziele_zahl(), self.meldungen()), (0, []))
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s668_a_negativ_ohne_ruecknahme_und_mit_platzhalter(self):
        self.abgelehnt("pflichtfeld_leer:ruecknahme", "")
        self.abgelehnt("pflichtfeld_leer:ruecknahme", "   ")
        self.abgelehnt("pflichtfeld_platzhalter:ruecknahme", "./firma verwerfen <Z-n> --mensch gruender")
        self.assertEqual((self.ziele_zahl(), self.meldungen()), (0, []))

    def test_s668_a_negativ_formen_am_rand(self):
        ordner = self.home / "vorgaben"
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / "da.md").write_text("x\n", encoding="utf-8")
        with tempfile.TemporaryDirectory() as fremd:
            draussen = Path(fremd) / "draussen.md"
            draussen.write_text("x\n", encoding="utf-8")
            (ordner / "link.md").symlink_to(draussen)
            for wert in ("Nicht rücknehmbar", "nicht rücknehmbar.", "./firma unbekanntesverb --mensch gruender", "firma verwerfen Z-1", "git ", "vorgaben",
                         "vorgaben/fehlt.md", "../vorgaben/da.md", "vorgaben/../../draussen.md", "vorgaben/link.md", str(ordner / "da.md"), str(draussen)):
                with self.subTest(wert=wert):
                    self.ungueltig(wert)
        for wert in ("", "  ", None, 1):
            with self.subTest(wert=wert):
                self.ungueltig(wert, "pflichtfeld_leer:ruecknahme")
        for wert, erwartet in (("./firma lage", "./firma lage"), ("  nicht   rücknehmbar ", "nicht rücknehmbar"), ("git revert HEAD", "git revert HEAD"),
                               ("vorgaben/da.md", "vorgaben/da.md")):
            with self.subTest(wert=wert):
                self.assertEqual(vollmacht.ruecknahme_pruefen(wert), erwartet)
        self.assertIn("ziel", vollmacht.verben())
        self.assertNotIn("unbekanntesverb", vollmacht.verben())

    # (b) je Form ein Test
    def test_s668_b_nicht_ruecknehmbar(self):
        self.gueltig("nicht rücknehmbar")

    def test_s668_b_firma_mit_bekanntem_verb(self):
        self.gueltig("./firma verwerfen Z-1 --grund zurück --mensch gruender")

    def test_s668_b_git(self):
        self.gueltig("git revert --no-edit HEAD")

    def test_s668_b_pfad_einer_vorhandenen_datei(self):
        datei = self.home / "vorgaben" / "s668-ruecknahme.md"
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text("Rücknahme: das Ziel verwerfen.\n", encoding="utf-8")
        self.gueltig("vorgaben/s668-ruecknahme.md")

    # (c)
    def test_s668_c_paar_test_laeuft_mit_gueltiger_ruecknahme(self):
        """Die Positivfälle der Paare (`FAELLE`) laufen über `WegTest.firma` mit RUECKNAHME, und `zusagen` prüft sie wörtlich in der Nachricht."""
        self.assertEqual(vollmacht.ruecknahme_pruefen(RUECKNAHME), RUECKNAHME)
        self.assertIs(Echt.firma, WegTest.firma)
        self.assertEqual(inspect.signature(WegTest.firma).parameters["ruecknahme"].default, RUECKNAHME)
        self.handeln("ziel.anlegen", *ZIEL)
