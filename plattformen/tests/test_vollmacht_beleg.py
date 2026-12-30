"""S-667 (E7-f3, F-190): die zweite Stimme (`--beleg PV-n`) bei weitreichenden Handlungen unter der Vollmacht des Architekten.

Gebaut nach der Entscheidung des Gründers vom 03.12. („jetzt bauen, ausgeschaltet“): Die Pflicht hängt am Schalter `vollmacht_beleg_schalter`, den nur der
Gründer im eigenen Terminal setzt (`./firma vollmacht beleg-einschalten|beleg-ausschalten --grund …`). Ausgeliefert ist er aus, dann bleibt alles wie vorher
(`S667Schalter`). Die Positivtests schalten ihn nur in ihrer Fixture ein (`Eingeschaltet`), über genau diesen Weg des Gründers. Der Beleg ist ein echter
Prüfvermerk des Stabs aus S-666 (`nachweis.pruefvermerk_buchen` im Lauf des Stabs).

Kriterium k1: (a) `S667Paare` über die Fälle in `FAELLE` (`S667Faelle`, `S667Stand`) und `S667Form`, (b) `S667Ungueltig`, (c) `S667Routine`,
(d) `S667Faelle.test_s667_d_*` und `S667Stand.test_s667_d_*`, (e) `S667Terminal` und `S667Stand.test_s667_e_*`. Am echten Block und an der echten Liste
`vollmacht_weitreichend` aus model/platforms.yaml, ohne Eingriff in `vollmacht.WIRKSAM`."""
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
import shutil
import sqlite3
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER

import backlog
import cli
import controlling
import dauerauftrag
import freigabe
import handlung_weg
import kern
import nachweis
import planung
import profile
import sicherung
import vollmacht
import test_einspielen  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_pruefvermerk as vermerk_tests  # ebenso
import test_vollmacht_klasse as klasse_tests  # ebenso
import test_vollmacht_zeilen as zeilen  # ebenso
from test_einspielen import Launchd
from test_handlung_weg import TEXTE, architekt
from test_vollmacht_weg import WURZEL

BUDGET = klasse_tests.BUDGET
W = "klasse: weitreichend"

# k1 (a): (Handlung, Bedingung) der Liste -> (Fall ohne `--beleg`, Fall mit gültigem Beleg), je (Klasse, Methode).
FAELLE = {
    ("ziel.abnehmen", "trotz"): (("S667Faelle", "test_s667_a_ziel_abnehmen_trotz_ohne_beleg"),
                                 ("S667Faelle", "test_s667_a_ziel_abnehmen_trotz_mit_beleg")),
    ("verwerfen", "ziel_freigegeben"): (("S667Faelle", "test_s667_a_verwerfen_freigegebenes_ziel_ohne_beleg"),
                                        ("S667Faelle", "test_s667_a_verwerfen_freigegebenes_ziel_mit_beleg")),
    ("einspielen", "immer"): (("S667Stand", "test_s667_a_einspielen_ohne_beleg"), ("S667Stand", "test_s667_a_einspielen_mit_beleg")),
    ("update", "immer"): (("S667Stand", "test_s667_a_update_ohne_beleg"), ("S667Stand", "test_s667_a_update_mit_beleg")),
    ("freigabe.erteilen", "art:rahmen"): (("S667Faelle", "test_s667_a_freigabe_rahmen_ohne_beleg"), ("S667Faelle", "test_s667_a_freigabe_rahmen_mit_beleg")),
    ("freigabe.erteilen", "art:regel"): (("S667Faelle", "test_s667_a_freigabe_regel_ohne_beleg"), ("S667Faelle", "test_s667_a_freigabe_regel_mit_beleg")),
    ("budget", BUDGET): (("S667Faelle", "test_s667_a_budget_ueber_dem_letzten_wert_ohne_beleg"),
                         ("S667Faelle", "test_s667_a_budget_ueber_dem_letzten_wert_mit_beleg")),
}
OHNE, MIT = "self.ohne_beleg_verweigert(", "self.mit_beleg_gemeldet("


def befehl(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts (wie im eigenen Terminal des Aufrufers). Liefert (Code, Ausgabe)."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        code = contextvars.copy_context().run(cli.main, list(argumente))
    return code, ausgabe.getvalue()


class Zweite:
    """Helfer für Schalter, Prüfvermerk und die beiden Fälle je Eintrag der Liste. Vor eine Klasse mit `zeilen.Echt` gemischt."""
    im_lauf = vermerk_tests.VermerkTest.im_lauf
    _laeufe = 0

    def einschalten(self, grund="Fixture: Gründer schaltet die zweite Stimme ein"):
        with self.als(None):
            return self.ok(vollmacht.beleg_einschalten_mensch("gruender", grund))

    def ausschalten(self, grund="Fixture: zurück"):
        with self.als(None):
            return self.ok(vollmacht.beleg_ausschalten_mensch("gruender", grund))

    def schalterzeilen(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM vollmacht_beleg_schalter").fetchone()[0]

    def schalterzeile(self, stand):
        with kern.transaktion() as db:
            db.execute("INSERT INTO vollmacht_beleg_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, 'g', 'gruender', ?)",
                       (kern.neue_id(db, "VBS"), stand, kern.jetzt_iso()))

    def belege(self):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT beleg, handlung, gegenstand FROM vollmacht_belege ORDER BY rowid")]

    def nachrichten_zahl(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0]

    def zustand(self):
        """Der Inhalt aller Tabellen außer der Nachweiskette (wie `test_vollmacht_zeilen.S668Ruecknahme.zustand`)."""
        with kern.lesen() as db:
            namen = [z[0] for z in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
            return {n: sorted(repr(tuple(z)) for z in db.execute(f'SELECT * FROM "{n}"')) for n in namen if "nachweis" not in n}

    def vermerk(self, handlung, gegenstand, urteil="einverstanden"):
        """Ein echter Prüfvermerk des Stabs (S-666) in einem Lauf des Stabs; liefert die Kennung PV-n."""
        Zweite._laeufe += 1
        run = f"L-667{Zweite._laeufe}"
        try:
            with self.im_lauf(run=run):
                return self.ok(nachweis.pruefvermerk_buchen(handlung=handlung, gegenstand=gegenstand, urteil=urteil, grund="Geprüft, passt."))["id"]
        finally:
            shutil.rmtree(kern.laufzeit() / "laeufe" / run, ignore_errors=True)

    def unter_vollmacht(self, grund, *befehl):
        code, text = self.firma(*befehl, "--mensch", "gruender")
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith(f"REFUSED {grund}"), text)
        return text

    def ohne_beleg_verweigert(self, stand, *befehl, tabellen=True):
        """k1 (a) ohne `--beleg`: REFUSED `zweite_stimme_fehlt`, der Zustand bleibt (`stand` und, mit `tabellen`, alle Tabellen außer der Kette), keine Nachricht
        entsteht, kein Beleg ist verwendet."""
        vorher, nachrichten = stand(), self.nachrichten_zahl()
        self.unter_vollmacht("zweite_stimme_fehlt", *befehl)  # die erste Weigerung legt Verwaltungszeilen an; sie gehören nicht zum Vergleich
        alle = self.zustand() if tabellen else None
        self.unter_vollmacht("zweite_stimme_fehlt", *befehl)
        if tabellen:
            self.assertEqual(self.zustand(), alle)
        self.assertEqual((stand(), self.nachrichten_zahl(), self.meldungen(), self.belege()), (vorher, nachrichten, [], []))
        self.assertTrue(kern.kette_pruefen()["ok"])

    def mit_beleg_gemeldet(self, handlung, gegenstand, *befehl):
        """k1 (a) mit gültigem Beleg: DECIDED, genau eine `info.gruender.entscheidung` mit `klasse: weitreichend` und der Kennung als letzter Zeile, die Kennung im
        Nachweis `vollmacht.entscheidung` und im Nachweis der Handlung, die Verwendung vermerkt. Liefert die Kennung."""
        kennung = self.vermerk(handlung, gegenstand)
        vorher = len(self.meldungen())
        code, text = self.firma(*befehl, "--mensch", "gruender", "--beleg", kennung)
        self.assertEqual(code, 0, text)
        neu = self.meldungen()[vorher:]
        self.assertEqual(len(neu), 1, neu)
        zeilen_text = neu[0].split("\n")
        self.assertEqual(zeilen_text[0], f"Handlung: {handlung}")
        self.assertIn(W, zeilen_text)
        self.assertEqual(zeilen_text[-1], f"beleg: {kennung}")
        self.assertEqual(self.letzter("vollmacht.entscheidung")["daten"]["beleg"], kennung)
        getragen = [e for e in self.kette() if e["ergebnis"] == "DECIDED" and (e.get("daten") or {}).get(vollmacht.BELEG_NACHWEIS) == kennung]
        self.assertEqual(len(getragen), 1, getragen)
        self.assertEqual(getragen[0]["auftrag"]["art"], "vollmacht")
        self.assertIn("unternehmensarchitekt", (getragen[0]["agent"], getragen[0]["fuer"]), getragen[0])  # der Architekt oder eine Plattform für ihn
        self.assertEqual(self.belege(), [(kennung, handlung, gegenstand)])
        self.assertTrue(kern.kette_pruefen()["ok"])
        return kennung


class Eingeschaltet:
    """Die Fixture schaltet die zweite Stimme ein, über den Weg des Gründers im eigenen Terminal."""

    def setUp(self):
        super().setUp()
        self.einschalten()
        self.assertTrue(vollmacht.beleg_an())


class S667Basis(Zweite, klasse_tests.S665Basis):
    """Der echte Block und die echte Liste, die Session des Architekten und die Helfer aus S-665."""

    def status(self, kennung):
        return self.wert("SELECT status FROM eintraege WHERE id = ?", kennung)

    def kostenwert(self):
        return self.wert("SELECT jahreswert_eur FROM kosten WHERE posten = 'posten'")

    def freigabe_stand(self, kennung):
        return self.wert("SELECT status FROM freigaben WHERE id = ?", kennung)


class S667Paare(klasse_tests.S665Basis):
    """k1 (a): Der Test liest die Liste `weitreichend` und scheitert, wenn nicht für jeden Eintrag beide Fälle existieren."""

    def test_s667_a_jeder_eintrag_hat_beide_faelle(self):
        liste = klasse_tests.liste_im_release()
        self.assertEqual(len(liste), 7)
        for eintrag in liste:
            paar = (eintrag["handlung"], eintrag["bedingung"])
            with self.subTest(paar=paar):
                self.assertIn(paar, FAELLE)
                for (klasse, methode), marke in zip(FAELLE[paar], (OHNE, MIT)):
                    fall = getattr(globals()[klasse], methode, None)
                    self.assertTrue(callable(fall), methode)
                    self.assertIn(marke, inspect.getsource(fall), methode)
        self.assertEqual(set(FAELLE), {(e["handlung"], e["bedingung"]) for e in liste})


class S667Faelle(Eingeschaltet, S667Basis):
    """k1 (a) und (d): die Handlungen der Liste, die in der Datenbank wirken, je ohne und mit Beleg."""

    def test_s667_a_ziel_abnehmen_trotz_ohne_beleg(self):
        ziel = self.ziel_bereit()
        with mock.patch.object(backlog, "_kinder_abgenommen"):
            self.ohne_beleg_verweigert(lambda: self.status(ziel), "ziel", "abnehmen", ziel, "--trotz")

    def test_s667_a_ziel_abnehmen_trotz_mit_beleg(self):
        ziel = self.ziel_bereit()
        with mock.patch.object(backlog, "_kinder_abgenommen"):  # die Arbeit unter dem Ziel ist nicht Gegenstand; alle anderen Prüfungen laufen
            self.mit_beleg_gemeldet("ziel.abnehmen", ziel, "ziel", "abnehmen", ziel, "--trotz")
        self.assertEqual(self.status(ziel), "abgenommen")

    def test_s667_a_verwerfen_freigegebenes_ziel_ohne_beleg(self):
        ziel = self.ziel_bereit()
        self.ohne_beleg_verweigert(lambda: (self.status(ziel), self.wert("SELECT COUNT(*) FROM verwerfungen")), "verwerfen", ziel)

    def test_s667_a_verwerfen_freigegebenes_ziel_mit_beleg(self):
        ziel = self.ziel_bereit()
        self.mit_beleg_gemeldet("verwerfen", ziel, "verwerfen", ziel)
        self.assertEqual(self.status(ziel), "verworfen")

    def test_s667_a_freigabe_rahmen_ohne_beleg(self):
        kennung = self.antrag("rahmen", {})
        self.ohne_beleg_verweigert(lambda: (self.freigabe_stand(kennung), kern.rahmen_pfad().read_text(encoding="utf-8")), "freigabe", "erteilen", kennung)
        self.assertEqual(self.freigabe_stand(kennung), "offen")

    def test_s667_a_freigabe_rahmen_mit_beleg(self):
        kennung = self.antrag("rahmen", {})
        self.mit_beleg_gemeldet("freigabe.erteilen", kennung, "freigabe", "erteilen", kennung)
        self.assertEqual(self.freigabe_stand(kennung), "erteilt")
        self.assertEqual(json.loads(kern.rahmen_pfad().read_text(encoding="utf-8"))["status"], "festgelegt")

    def test_s667_a_freigabe_regel_ohne_beleg(self):
        kennung = self.antrag("regel", {"regel": "Berichte sind kurz", "gilt_fuer": "alle"})
        self.ohne_beleg_verweigert(lambda: (self.freigabe_stand(kennung), self.wert("SELECT COUNT(*) FROM regeln")), "freigabe", "erteilen", kennung)

    def test_s667_a_freigabe_regel_mit_beleg(self):
        kennung = self.antrag("regel", {"regel": "Berichte sind kurz", "gilt_fuer": "alle"})
        self.mit_beleg_gemeldet("freigabe.erteilen", kennung, "freigabe", "erteilen", kennung)
        self.assertEqual(self.wert("SELECT COUNT(*) FROM regeln WHERE regel = 'Berichte sind kurz'"), 1)

    def test_s667_a_budget_ueber_dem_letzten_wert_ohne_beleg(self):
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.ohne_beleg_verweigert(self.kostenwert, "kosten", "posten", "fix", "150")
        self.assertEqual(self.kostenwert(), 100)

    def test_s667_a_budget_ueber_dem_letzten_wert_mit_beleg(self):
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.mit_beleg_gemeldet("kosten", "kosten posten 150 EUR", "kosten", "posten", "fix", "150")
        self.assertEqual(self.kostenwert(), 150)
        self.assertEqual(self.meldungen()[-1].split("\n")[-4:], ["wert_alt: 100", "wert_neu: 150", "waehrung: EUR", f"beleg: {self.belege()[0][0]}"])

    def test_s667_a_budget_je_groesse_mit_beleg(self):
        """Wochenbudget je Einheit (USD) und Plan je Ziel binden je an Größe und neuen Wert."""
        self.gruender(controlling.wochenbudget_setzen_mensch, "A", 10)
        self.mit_beleg_gemeldet("wochenbudget.setzen", "wochenbudget A 20 USD", "wochenbudget", "setzen", "A", "20")
        self.assertEqual(self.wochenwert("A"), 20)
        ziel = self.ziel_bereit()
        self.gruender(controlling.plan_setzen_mensch, "ziel", ziel, "betrieb", 1000)
        kennung = self.vermerk("plan", f"plan ziel {ziel} betrieb 1500 EUR")
        code, text = self.firma("plan", "ziel", ziel, "betrieb", "1500", "--mensch", "gruender", "--beleg", kennung)
        self.assertEqual(code, 0, text)
        self.assertEqual(self.meldungen()[-1].split("\n")[-1], f"beleg: {kennung}")
        # Ein Zielbudget steht in `ziel_budgets` je Planung, nicht in `plaene` (`controlling._plan_eur`); `planwert` liest nur `plaene`.
        with kern.lesen() as db:
            self.assertEqual(controlling.zielbudget_eur(db, ziel, controlling.budget_planung(db, ziel), "betrieb"), 1500)

    def test_s667_d_budget_ueber_dem_deckel_mit_gueltigem_beleg(self):
        """Ausnahme vor Beleg: über dem Doppelten des Werts des Gründers REFUSED `vollmacht_ausnahme:e`; der Beleg bleibt unverbraucht."""
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        kennung = self.vermerk("kosten", "kosten posten 201 EUR")
        code, text = self.firma("kosten", "posten", "fix", "201", "--mensch", "gruender", "--beleg", kennung)
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED vollmacht_ausnahme:e"), text)
        self.assertEqual((self.kostenwert(), self.meldungen(), self.belege()), (100, [], []))
        with kern.lesen() as db:
            self.assertEqual(vollmacht.beleg_pruefen(db, "kosten", "kosten posten 201 EUR", kennung), kennung, "nicht verbraucht")


class S667Stand(Eingeschaltet, Zweite, klasse_tests.MitListe, zeilen.Echt, test_einspielen.EinspielenTest):
    """k1 (a), (d) und (e) für E16-09 am echten Git-Repo des Gerüsts. Der Gegenstand ist der volle Commit (Entscheidung E1)."""
    doku_stand = zeilen.Stand.doku_stand

    def bindung_stand(self):
        """Alter Stand mit der echten Tabelle E-16, neuer Stand mit einer geänderten Bindung darin. Danach steht HEAD auf dem alten."""
        ordner = self.home / "geruest"
        text = (WURZEL / "plattformen" / "handlung_weg.py").read_text(encoding="utf-8")
        alt_zeile, neu_zeile = '_zeile("E16-05", NUR_TERMINAL,', '_zeile("E16-05", ARCHITEKTENWEG,'
        self.assertIn(alt_zeile, text)
        datei = ordner / "plattformen" / "handlung_weg.py"
        datei.parent.mkdir(exist_ok=True)
        for inhalt, nachricht in ((text, "tabelle"), (text.replace(alt_zeile, neu_zeile, 1), "bindung")):
            datei.write_text(inhalt, encoding="utf-8")
            for teil in (("add", "plattformen/handlung_weg.py"), ("commit", "-q", "-m", nachricht)):
                sicherung.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *teil, ordner=ordner)
            if nachricht == "tabelle":
                vorher = self.kopf()
        neu = self.kopf()
        sicherung.git("checkout", "-q", "--detach", vorher, ordner=ordner)
        return vorher, neu

    def test_s667_a_einspielen_ohne_beleg(self):
        _, neu = self.doku_stand()
        with self.launchd(Launchd(True, [111])) as dienst:
            self.ohne_beleg_verweigert(self.kopf, "einspielen", "--ref", neu, tabellen=False)
        self.assertEqual(dienst.arten(), [], "nichts angehalten")

    def test_s667_a_einspielen_mit_beleg(self):
        _, neu = self.doku_stand()
        with self.launchd(Launchd(True, [111])):
            self.mit_beleg_gemeldet("einspielen", neu, "einspielen", "--ref", neu)
        self.assertEqual(self.kopf(), neu)

    def test_s667_a_update_ohne_beleg(self):
        _, neu = self.doku_stand()
        self.ohne_beleg_verweigert(self.kopf, "update", "--ref", neu, tabellen=False)

    def test_s667_a_update_mit_beleg(self):
        _, neu = self.doku_stand()
        self.mit_beleg_gemeldet("update", neu, "update", "--ref", neu)
        self.assertEqual(self.kopf(), neu)

    def test_s667_a_update_bindet_an_den_vollen_commit(self):
        """Ein Beleg zum gekürzten Commit ist fremd; der Stand bleibt."""
        vorher, neu = self.doku_stand()
        kennung = self.vermerk("update", neu[:12])
        self.assertIn("REFUSED zweite_stimme_fremd", self.firma("update", "--ref", neu, "--mensch", "gruender", "--beleg", kennung)[1])
        self.assertEqual((self.kopf(), self.meldungen(), self.belege()), (vorher, [], []))

    def test_s667_d_einspielen_geaenderte_bindung_mit_gueltigem_beleg(self):
        """Ausnahme vor Beleg: ein Stand mit geänderter Bindung in E-16 REFUSED `vollmacht_ausnahme:a`; nichts angehalten, der Beleg bleibt unverbraucht."""
        vorher, neu = self.bindung_stand()
        kennung = self.vermerk("einspielen", neu)
        with self.launchd(Launchd(True, [111])) as dienst:
            code, text = self.firma("einspielen", "--ref", neu, "--mensch", "gruender", "--beleg", kennung)
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED vollmacht_ausnahme:a"), text)
        self.assertEqual((self.kopf(), dienst.arten(), self.meldungen(), self.belege()), (vorher, [], [], []))
        self.assertNotIn(kennung, [b[0] for b in self.belege()])

    def test_s667_e_gruender_spielt_ohne_beleg_ein(self):
        _, neu = self.doku_stand()
        with self.launchd(Launchd(True, [111])):
            self.ok(self.einspielen(neu))
        self.assertEqual((self.kopf(), self.meldungen(), self.belege()), (neu, [], []))

    def test_s667_e_gruender_aktualisiert_ohne_beleg(self):
        _, neu = self.doku_stand()
        with self.als(None):
            self.ok(sicherung.update(neu))
        self.assertEqual((self.kopf(), self.meldungen(), self.belege()), (neu, [], []))


class S667Ungueltig(Eingeschaltet, S667Basis):
    """k1 (b): ungültige Belege, je ein Test, an einer Erhöhung der Kosten von 100 auf 150 EUR. Der Zustand bleibt, keine Nachricht entsteht."""
    GEGENSTAND = "kosten posten 150 EUR"

    def setUp(self):
        super().setUp()
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)

    def abgelehnt(self, grund, kennung):
        vorher = (self.kostenwert(), self.nachrichten_zahl(), self.belege())
        self.unter_vollmacht(grund, "kosten", "posten", "fix", "150", "--beleg", kennung)
        self.assertEqual((self.kostenwert(), self.nachrichten_zahl(), self.belege()), vorher)
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s667_b_unbekannte_kennung(self):
        self.abgelehnt("zweite_stimme_ungueltig", "PV-999")
        self.assertEqual(self.meldungen(), [])

    def test_s667_b_nachweis_einer_anderen_art(self):
        with self.als("stabs-agent"):
            kennung = self.ok(freigabe.freigabe_anfragen("aktion", gegenstand={"frei": True}, **TEXTE))["id"]
        self.assertTrue(any(e["art"] == "freigabe.freigabe_anfragen" and (e.get("daten") or {}).get("id") == kennung for e in self.kette()))
        self.abgelehnt("zweite_stimme_ungueltig", kennung)

    def test_s667_b_urteil_einwand(self):
        self.abgelehnt("zweite_stimme_ungueltig", self.vermerk("kosten", self.GEGENSTAND, urteil="einwand"))

    def test_s667_b_andere_handlung(self):
        self.abgelehnt("zweite_stimme_fremd", self.vermerk("plan", self.GEGENSTAND))

    def test_s667_b_anderer_gegenstand(self):
        self.abgelehnt("zweite_stimme_fremd", self.vermerk("kosten", "kosten posten 160 EUR"))

    def test_s667_b_zweite_verwendung_desselben_belegs(self):
        kennung = self.mit_beleg_gemeldet("kosten", self.GEGENSTAND, "kosten", "posten", "fix", "150")
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)  # der Gründer setzt zurück: Dieselbe Erhöhung ist wieder weitreichend
        meldungen = len(self.meldungen())
        self.abgelehnt("zweite_stimme_verbraucht", kennung)
        self.assertEqual((self.kostenwert(), len(self.meldungen()), self.belege()), (100, meldungen, [(kennung, "kosten", self.GEGENSTAND)]))

    def test_s667_b_verwendung_ist_eindeutig_auch_zugleich(self):
        """Zwei Aufrufe, die beide die Prüfung bestanden haben: Die Eindeutigkeit der Kennung lässt nur einen durch."""
        with kern.transaktion() as db:
            vollmacht._beleg_verbrauchen(db, "PV-5", "kosten", self.GEGENSTAND, "v-1")
        with self.assertRaises(kern.Verweigert) as fehler:
            with kern.transaktion() as db:
                vollmacht._beleg_verbrauchen(db, "PV-5", "kosten", self.GEGENSTAND, "v-2")
        self.assertEqual(fehler.exception.grund, "zweite_stimme_verbraucht")
        self.assertEqual(self.belege(), [("PV-5", "kosten", self.GEGENSTAND)])

    def test_s667_b_negativ_reihenfolge_und_vergleich(self):
        """Direkt an `beleg_pruefen`: fehlt, Form, Leerraum beim Vergleich, Vermerk eines anderen Akteurs."""
        kennung = self.vermerk("kosten", self.GEGENSTAND)
        with kern.lesen() as db:
            for wert, grund in (("", "zweite_stimme_fehlt"), ("  ", "zweite_stimme_fehlt"), (None, "zweite_stimme_fehlt"), ("P" * 65, "zweite_stimme_ungueltig")):
                with self.subTest(wert=wert), self.assertRaises(kern.Verweigert) as fehler:
                    vollmacht.beleg_pruefen(db, "kosten", self.GEGENSTAND, wert)
                self.assertEqual(fehler.exception.grund, grund)
            self.assertEqual(vollmacht.beleg_pruefen(db, " kosten ", "kosten  posten 150 EUR", f" {kennung} "), kennung)
        eintraege = [{**e, "agent": "a1-po"} if e.get("art") == vollmacht.PRUEFVERMERK else e for e in self.kette()]
        self.assertEqual(vollmacht._vermerk(kennung, eintraege), (None, "nicht_vom_stab"))
        self.assertEqual(vollmacht._vermerk(kennung)[1], "")


class S667Routine(Eingeschaltet, S667Basis):
    """k1 (c): Routine unter Vollmacht braucht keinen Beleg, auch mit eingeschaltetem Schalter."""

    def test_s667_c_freigabe_kriterium_ohne_beleg(self):
        kennung = self.antrag("kriterium", {"antrag": "KA-1"})
        with mock.patch.object(backlog, "kriterium_freigabe_wirken", return_value={"antrag": "KA-1", "version": 2}):
            self.erteilen(kennung)  # Echt.zusagen: genau eine Nachricht, Felder wie vor S-667
        self.gemeldet(klasse_tests.R, [])
        self.assertEqual(self.belege(), [])

    def test_s667_c_budget_gleich_dem_letzten_wert_ohne_beleg(self):
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.handeln("kosten", "kosten", "posten", "fix", "100")
        self.gemeldet(klasse_tests.R, ["wert_alt: 100", "wert_neu: 100", "waehrung: EUR"])
        self.assertEqual(self.belege(), [])

    def test_s667_c_budget_unter_dem_letzten_wert_ohne_beleg(self):
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.handeln("kosten", "kosten", "posten", "fix", "80")
        self.gemeldet(klasse_tests.R, ["wert_alt: 100", "wert_neu: 80", "waehrung: EUR"])
        self.assertEqual((self.kostenwert(), self.belege()), (80, []))


class S667Terminal(Eingeschaltet, S667Basis):
    """k1 (e): Dieselben Handlungen ohne `--vollmacht` im Terminal des Gründers verlangen keinen Beleg, auch mit eingeschaltetem Schalter."""

    def im_terminal(self, *argumente):
        with self.als(None):
            return befehl(*argumente)

    def test_s667_e_gruender_budget_und_freigaben_ohne_beleg(self):
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 500)
        self.assertEqual(self.kostenwert(), 500)
        for art, gegenstand in (("rahmen", {}), ("regel", {"regel": "Berichte sind kurz", "gilt_fuer": "alle"})):
            kennung = self.antrag(art, gegenstand)
            with self.als(None):
                self.ok(freigabe.erteilen(kennung, "gruender"))
            self.assertEqual(self.freigabe_stand(kennung), "erteilt", art)
        self.assertEqual((self.meldungen(), self.belege()), ([], []))
        self.assertTrue(vollmacht.beleg_an())

    def test_s667_e_gruender_nimmt_trotz_ab_ohne_beleg(self):
        ziel = self.ziel_bereit()
        with mock.patch.object(backlog, "_kinder_abgenommen"):
            code, text = self.im_terminal("ziel", "abnehmen", ziel, "--trotz", "--grund", "Abnahme trotz offenem Muss", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertEqual((self.status(ziel), self.meldungen(), self.belege()), ("abgenommen", [], []))

    def test_s667_e_gruender_verwirft_ohne_beleg(self):
        ziel = self.ziel_bereit()
        code, text = self.im_terminal("verwerfen", ziel, "--grund", "überholt, entschieden von Gruender", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertEqual((self.status(ziel), self.meldungen(), self.belege()), ("verworfen", [], []))


class S667Form(klasse_tests.S665Basis):
    """k1 (a), Form: die Kennung als letzte Zeile der Nachricht und der Gegenstand eines Budgetwerts."""

    def test_s667_a_nachricht_traegt_den_beleg_als_letzte_zeile(self):
        felder = {**klasse_tests.FELDER, "klasse": "weitreichend"}
        self.assertEqual(vollmacht.nachricht_text({**felder, "beleg": "PV-3"}).split("\n")[-2:], ["klasse: weitreichend", "beleg: PV-3"])
        mit_werten = vollmacht.nachricht_text({**felder, "wert_alt": 40, "wert_neu": 50, "waehrung": "EUR", "beleg": "PV-12"})
        self.assertEqual(mit_werten.split("\n")[-4:], ["wert_alt: 40", "wert_neu: 50", "waehrung: EUR", "beleg: PV-12"])
        self.assertNotIn("beleg", vollmacht.nachricht_text(felder))
        for wert in ("A-1", "PV-0", "PV-", "", "PV-1\nklasse: routine", 3, None):
            with self.subTest(wert=wert), self.assertRaises(kern.Verweigert) as fehler:
                vollmacht.nachricht_text({**felder, "beleg": wert})
            self.assertEqual(fehler.exception.grund, "zweite_stimme_ungueltig")

    def test_s667_a_gegenstand_eines_budgetwerts(self):
        for eintrag, erwartet in (({"groesse": ["kosten", "fix"], "neu": 150.0, "waehrung": "EUR"}, "kosten fix 150 EUR"),
                                  ({"groesse": ["wochenbudget", "O"], "neu": 50, "waehrung": "USD"}, "wochenbudget O 50 USD"),
                                  ({"groesse": ["plan", "unternehmen", "", "betrieb"], "neu": 40.5, "waehrung": "EUR"}, "plan unternehmen betrieb 40.5 EUR")):
            with self.subTest(erwartet=erwartet):
                self.assertEqual(vollmacht.budget_gegenstand(eintrag), erwartet)
        self.assertEqual(vollmacht.STAND_HANDLUNGEN, ("einspielen", "update"))
        self.assertEqual(cli.ZWEITE_STIMME_KENNUNG, frozenset({"ziel.abnehmen", "verwerfen", "freigabe.erteilen"}))


class S667Schalter(S667Basis):
    """Regel (a) und (b) der Rechte: ausgeliefert aus, aus bleibt aus, und kein Agentenweg setzt den Schalter."""

    def test_s667_schalter_ausgeliefert_aus(self):
        self.assertIn("180_vollmacht_beleg", [name for name, _ in kern.MIGRATIONEN])
        self.assertEqual((self.schalterzeilen(), self.belege()), (0, []))
        self.assertFalse(vollmacht.beleg_an())
        with kern.lesen() as db:
            self.assertFalse(vollmacht.beleg_an(db))
        self.assertEqual(vollmacht.WIRKSAM, frozenset(("E16-01", "E16-02", "E16-04", "E16-05", "E16-06", "E16-07", "E16-08", "E16-09", "E16-10", "E16-11",
                                                       "E16-13", "E16-21")))  # E16-21: S-1745

    def test_s667_aus_bleibt_aus(self):
        """Ausgelieferter Stand: Eine weitreichende Handlung unter Vollmacht geht ohne Beleg durch wie heute. Ein übergebenes `--beleg` wird weder geprüft noch
        verbraucht noch in Nachweis oder Nachricht geschrieben."""
        self.assertFalse(vollmacht.beleg_an())
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.handeln("kosten", "kosten", "posten", "fix", "150")  # Echt.zusagen: Felder wie vor S-667
        self.weitreichend_gemeldet(["wert_alt: 100", "wert_neu: 150", "waehrung: EUR"])
        kennung = self.vermerk("kosten", "kosten posten 160 EUR")
        code, text = self.firma("kosten", "posten", "fix", "160", "--mensch", "gruender", "--beleg", kennung)
        self.assertEqual(code, 0, text)
        self.weitreichend_gemeldet(["wert_alt: 150", "wert_neu: 160", "waehrung: EUR"])
        self.assertNotIn("beleg", self.letzter("vollmacht.entscheidung")["daten"])
        code, text = self.firma("kosten", "posten", "fix", "170", "--mensch", "gruender", "--beleg", "PV-999")  # auch ein unbekannter Beleg wird nicht geprüft
        self.assertEqual(code, 0, text)
        self.erteilen(self.antrag("rahmen", {}))
        self.weitreichend_gemeldet([])
        self.assertEqual([e for e in self.kette() if vollmacht.BELEG_NACHWEIS in (e.get("daten") or {})], [])
        self.assertEqual((self.belege(), self.schalterzeilen()), ([], 0))

    def test_s667_schalter_unlesbarer_oder_fremder_wert_ist_aus(self):
        for stand in ("AN", "ja", "", "true", " an", "an ", "1", "aus"):
            self.schalterzeile(stand)
            self.assertFalse(vollmacht.beleg_an(), repr(stand))
        self.schalterzeile("an")
        self.assertTrue(vollmacht.beleg_an())
        self.schalterzeile("kaputt")
        self.assertFalse(vollmacht.beleg_an(), "die letzte Zeile gilt, ein unbekannter Wert ist aus")
        leer = sqlite3.connect(":memory:")
        self.addCleanup(leer.close)
        leer.row_factory = sqlite3.Row
        self.assertFalse(vollmacht.beleg_an(leer), "ohne Tabelle aus")
        with mock.patch.object(kern, "lesen", side_effect=OSError("zu")):
            self.assertFalse(vollmacht.beleg_an(), "unlesbar ist aus")

    def test_s667_schalter_nur_mit_grund(self):
        with self.als(None):
            for grund in ("", "  "):
                self.nein(vollmacht.beleg_einschalten_mensch("gruender", grund), "pflichtfeld_leer:grund")
            self.nein(vollmacht.beleg_einschalten_mensch("gruender", "x" * (planung.GO_TEXT_MAX + 1)), "text_zu_lang:grund")
        self.assertEqual((self.schalterzeilen(), vollmacht.beleg_an()), (0, False))

    def test_s667_schalter_kein_agentenweg_setzt_ihn(self):
        """Agent (Stab, Architekt, T-PO), Architektenweg (Chat, Dauerauftrag, Vollmacht), Stab-Sitzung, Lauf, fehlendes Terminal und das Sparring verweigern
        `nur_gruender_terminal`, vor jeder anderen Prüfung, für das Ein- wie für das Ausschalten."""
        wege = set()
        for aufruf in (vollmacht.beleg_einschalten_mensch, vollmacht.beleg_ausschalten_mensch):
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
        self.assertEqual((self.schalterzeilen(), vollmacht.beleg_an()), (0, False))

    def test_s667_schalter_kein_agentenweg_an_der_cli(self):
        """Aus der Session des Architekten mit `--als architekt` und jeder Grundlage, und als Agent der Firma: REFUSED, der Schalter bleibt aus."""
        for aktion in ("beleg-einschalten", "beleg-ausschalten"):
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
                self.assertTrue(text.startswith("REFUSED"), text)
            for agent in (kern.STAB_AGENT, "unternehmensarchitekt"):
                with self.subTest(aktion=aktion, agent=agent), self.als(agent):
                    code, text = befehl("vollmacht", aktion, "--grund", "g")
                    self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertEqual((self.schalterzeilen(), vollmacht.beleg_an()), (0, False))

    def roh(self, *argumente):
        """Die CLI aus der Session des Architekten, ohne die Zusätze von `WegTest.firma`."""
        ausgabe = io.StringIO()
        with self.sitzung(), contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    def test_s667_schalter_weder_werkzeug_noch_konfiguration_noch_modellwert(self):
        namen = {f.werkzeug["name"] for p in profile.PLATTFORMEN for f in importlib.import_module(p).WERKZEUGE}
        self.assertEqual({n for n in namen if "beleg_einschalten" in n or "beleg_ausschalten" in n or "vollmacht" in n}, set(), "kein Werkzeug schaltet")
        for handlung in ("vollmacht.beleg-einschalten", "vollmacht.beleg-ausschalten"):
            self.assertIsNone(handlung_weg.zeile_fuer(handlung), "keine Zeile von E-16, also keine der Vollmacht")
            self.assertIn(handlung, handlung_weg.CLI_NUR_GRUENDER)
            self.assertNotIn(handlung, dauerauftrag.HANDLUNGEN, "kein Dauerauftrag trägt es")
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["vollmacht:_beleg_schalten"], "nie in der Stab-Sitzung")
        kern.konfiguration_setzen(vollmacht_beleg_schalter="an", vollmacht_beleg=True)
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"]["vollmacht_beleg_schalter"] = "an"
        modell["platforms"]["vollmacht_architekt"] = {**zeilen.BLOCK, "beleg": "an"}
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")
        self.assertFalse(vollmacht.beleg_an(), "weder Konfiguration noch Modellwert schalten")

    def test_s667_schalter_schreibt_nur_der_weg_des_gruenders(self):
        """Genau eine Stelle schreibt den Schalter, und sie beginnt mit `handlung_weg.nur_gruender_terminal`; genau eine Stelle vermerkt die Verwendung."""
        stellen = {"vollmacht_beleg_schalter": set(), "vollmacht_belege": set()}
        for datei in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            baum = ast.parse(datei.read_text(encoding="utf-8"))
            for funktion in (k for k in ast.walk(baum) if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef))):
                for knoten in ast.walk(funktion):
                    if not (isinstance(knoten, ast.Constant) and isinstance(knoten.value, str)):
                        continue
                    for tabelle, gefunden in stellen.items():
                        if re.search(rf"\b(?:INSERT|UPDATE|DELETE|REPLACE)\b[^;]*\b{tabelle}\b", knoten.value, re.IGNORECASE):
                            gefunden.add((datei.stem, funktion.name))
        self.assertEqual(stellen, {"vollmacht_beleg_schalter": {("vollmacht", "_beleg_schalten")}, "vollmacht_belege": {("vollmacht", "_beleg_verbrauchen")}})
        quelle = inspect.getsource(vollmacht._beleg_schalten)
        self.assertLess(quelle.index("handlung_weg.nur_gruender_terminal(mensch"), quelle.index("kern.transaktion()"))

    def test_s667_schalter_gruender_schaltet_ein_und_aus(self):
        """Der Gründer im eigenen Terminal: Der Schalter speichert Zeitpunkt und Wortlaut, die Kette trägt nur sha256. Ausschalten nimmt die Pflicht zurück."""
        wortlaut = "Ja, die zweite Stimme bei weitreichenden Handlungen unter der Vollmacht."
        with self.als(None):
            code, text = befehl("vollmacht", "beleg-einschalten", "--grund", wortlaut, "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertTrue(vollmacht.beleg_an())
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM vollmacht_beleg_schalter ORDER BY rowid DESC LIMIT 1").fetchone()
        self.assertEqual((zeile["stand"], zeile["grund"], zeile["mensch"]), ("an", wortlaut, "gruender"))
        self.assertTrue(zeile["ts"])
        eintrag = self.letzter("vollmacht.beleg_einschalten")
        self.assertEqual((eintrag["agent"], eintrag["ergebnis"], eintrag["daten"]["stand"]), ("mensch:gruender", "DECIDED", "an"))
        self.assertEqual(eintrag["daten"]["grund_sha256"], hashlib.sha256(wortlaut.encode("utf-8")).hexdigest())
        self.assertNotIn(wortlaut, json.dumps(eintrag["daten"], ensure_ascii=False))
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.unter_vollmacht("zweite_stimme_fehlt", "kosten", "posten", "fix", "150")  # eingeschaltet: ohne Beleg verweigert
        with self.als(None):
            self.assertTrue(befehl("vollmacht", "beleg-einschalten", "--grund", "", "--mensch", "gruender")[1].startswith("REFUSED pflichtfeld_leer:grund"))
            code, text = befehl("vollmacht", "beleg-ausschalten", "--grund", "Befund", "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertFalse(vollmacht.beleg_an())
        self.assertEqual(self.letzter("vollmacht.beleg_ausschalten")["daten"]["stand"], "aus")
        self.handeln("kosten", "kosten", "posten", "fix", "150")  # ausgeschaltet: wie vor S-667
        self.assertEqual((self.kostenwert(), self.belege()), (150, []))


class S667Befunde(Eingeschaltet, S667Basis):
    """Nachbesserung zu S-667 nach der unabhängigen Prüfung: Befund 1 (Gegenstand bei mehreren Budgetwerten) und Befund 3 (Form des Gegenstands erkennbar)."""

    def zwei_budgetwerte(self):
        """Die Handlung merkt vor ihrem eigenen Wert eine Senkung einer anderen Größe vor (kosten a 100 -> 80): zwei Budgetwerte in einem Aufruf."""
        original = vollmacht.budget_merken

        def zwei(groesse, alt, neu, waehrung):
            original(("kosten", "a"), 100, 80, "EUR")
            original(groesse, alt, neu, waehrung)
        return mock.patch.object(vollmacht, "budget_merken", zwei)

    def test_s667_befund_1_beleg_der_senkung_deckt_die_erhoehung_nicht(self):
        """Befund 1: Bei [Senkung kosten a 80, Erhöhung kosten posten 150] bindet der Beleg die Erhöhung, die die Handlung weitreichend macht. Ein Beleg zur
        Senkung ist fremd, nichts ändert sich; mit dem Beleg zur Erhöhung DONE."""
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        with self.zwei_budgetwerte():
            senkung = self.vermerk("kosten", "kosten a 80 EUR")
            vorher = self.nachrichten_zahl()
            self.unter_vollmacht("zweite_stimme_fremd", "kosten", "posten", "fix", "150", "--beleg", senkung)
            self.assertEqual((self.kostenwert(), self.nachrichten_zahl(), self.meldungen(), self.belege()), (100, vorher, [], []))
            self.mit_beleg_gemeldet("kosten", "kosten posten 150 EUR", "kosten", "posten", "fix", "150")
        self.assertEqual(self.kostenwert(), 150)

    def test_s667_befund_1_gegenstand_nennt_jeden_weitreichenden_wert(self):
        """Befund 1, Regel: dieselben Werte wie `klasse` (Größe zählt, über dem letzten Wert), in der Reihenfolge der Handlung; ohne solchen der erste."""
        senkung = {"groesse": ["kosten", "a"], "alt": 100, "neu": 80, "waehrung": "EUR"}
        erhoehung = {"groesse": ["kosten", "b"], "alt": 100, "neu": 500, "waehrung": "EUR"}
        woche = {"groesse": ["wochenbudget", "O"], "alt": 10, "neu": 50, "waehrung": "USD"}
        team = {"groesse": ["plan", "team", "T1", "betrieb"], "alt": 0, "neu": 900, "waehrung": "EUR"}  # Plan einer anderen Ebene ist Routine
        for budget, soll in (([senkung, erhoehung], "kosten b 500 EUR"), ([erhoehung, senkung], "kosten b 500 EUR"),
                             ([senkung, erhoehung, woche], "kosten b 500 EUR; wochenbudget O 50 USD"), ([team, erhoehung], "kosten b 500 EUR"),
                             ([senkung], "kosten a 80 EUR"), ([team, senkung], "plan team T1 betrieb 900 EUR"), ([], "")):
            with self.subTest(soll=soll):
                self.assertEqual(vollmacht.budget_beleg_gegenstand(budget), soll)

    def test_s667_befund_3_weigerung_nennt_den_befehl_mit_genau_dem_gegenstand(self):
        """Befund 3: Bucht der Stab nach dem Wortlaut des Beispiels in E1 (EUR), ist der Beleg fremd. Die Weigerung (fehlt wie fremd) nennt den Befehl mit
        genau dem Gegenstand, an den der Beleg bindet (Wochenbudget in USD); ein Vermerk nach diesem Befehl gibt DONE."""
        self.gruender(controlling.wochenbudget_setzen_mensch, "A", 10)
        soll = ("./firma pruefvermerk buchen --handlung wochenbudget.setzen --gegenstand 'wochenbudget A 20 USD' --urteil einverstanden "
                "--grund \"…\"")
        nach_e1 = self.vermerk("wochenbudget.setzen", "wochenbudget A 20 EUR")
        self.unter_vollmacht("zweite_stimme_fremd", "wochenbudget", "setzen", "A", "20", "--beleg", nach_e1)
        with kern.lesen() as db:
            for beleg, grund in (("", "zweite_stimme_fehlt"), (nach_e1, "zweite_stimme_fremd")):
                with self.subTest(grund=grund), self.assertRaises(kern.Verweigert) as fehler:
                    vollmacht.beleg_pruefen(db, "wochenbudget.setzen", "wochenbudget A 20 USD", beleg)
                self.assertEqual(fehler.exception.grund, grund)
                self.assertEqual(fehler.exception.daten["vermerk_befehl"], soll)
        self.assertEqual(vollmacht.vermerk_befehl("update", "abc; rm -rf x"), "./firma pruefvermerk buchen --handlung update --gegenstand 'abc; rm -rf x' "
                                                                               "--urteil einverstanden --grund \"…\"")
        self.assertEqual(self.wochenwert("A"), 10)
        self.mit_beleg_gemeldet("wochenbudget.setzen", "wochenbudget A 20 USD", "wochenbudget", "setzen", "A", "20")
        self.assertEqual(self.wochenwert("A"), 20)
