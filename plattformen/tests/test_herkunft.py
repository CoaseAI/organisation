"""S-416 (Z-38 A-k12, Träger R-27): die Herkunft je Handlung in den Fachtabellen und der Akteur `plattform`. Pflichttests: k12-Fachtabellen (Klasse
`K12Fachtabellen`, je Tabelle über die echten Verben: Herkunft passt zur Kettenzeile, ohne Herkunft und mit `alt` wird verweigert) und k12-Akteur-Plattform
(Klasse `K12AkteurPlattform`). Dazu Negativtests, Daten gegen Schema und Quelltext und die Migration hin und zurück auf einer Kopie.
Testkatalog: plattformen/TESTKATALOG.md."""
import re
import sqlite3
import tempfile
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest
from test_go import GoTest
from test_handlung_weg import TEXTE, architekt

import aussen
import controlling
import dauerauftrag
import fachtabellen
import freigabe
import kern
import planung


def dauerauftrag_kontext(kennung="DA-1"):
    return {**architekt("dauerauftrag"), "herkunft": f"dauerauftrag:{kennung}", "auftrag": {"art": "dauerauftrag", "id": kennung}}


def agent_kontext(herkunft, agent="stabs-agent"):
    return {"agent": agent, "art_akteur": "agent", "fuer": "", "herkunft": herkunft, "beleg": "umgebung", "prozess": "cli", "lauf": "", "sitzung": "", "mensch": ""}


class Hilfen:
    def zeile_der(self, tabelle, bedingung="1 = 1", *werte):
        with kern.lesen() as db:
            return dict(db.execute(f"SELECT * FROM {tabelle} WHERE {bedingung}", werte).fetchone())

    def alle(self, tabelle):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute(f"SELECT * FROM {tabelle} ORDER BY rowid")]

    def wie_kette(self, wert, art, erwartet):
        """Spalte, erwartete Herkunft und der Weg der letzten Kettenzeile `art` gehören zusammen."""
        eintrag = self.letzter(art)
        self.assertEqual(wert, erwartet)
        nach_weg = fachtabellen._daten()["herkunft"]["nach_weg"][eintrag["wie"]["weg"]]
        self.assertEqual(wert, eintrag["auftrag"]["id"] if nach_weg == "DA-n" else nach_weg)

    def verweigert_ohne_und_mit_alt(self, tabelle, verb):
        """`verb()` ruft die echte Handlung auf. Belegt der Kontext keine Herkunft oder wäre sie `alt`, wird sie verweigert, und die Tabelle bleibt, wie sie war."""
        vorher = self.alle(tabelle)
        for wert, grund in (("", "herkunft_fehlt"), ("alt", "herkunft_alt")):
            with self.subTest(tabelle=tabelle, grund=grund), mock.patch.object(fachtabellen, "herkunft_aus", return_value=wert):
                self.nein(verb(), grund)
                self.assertEqual(self.alle(tabelle), vorher)

    def am_terminal(self, funktion, *args):
        with self.als(None):
            return funktion(*args)

    def gruende(self, grund, funktion, *args):
        with self.assertRaises(kern.Verweigert) as fang:
            funktion(*args)
        self.assertEqual(fang.exception.grund, grund)


class K12Fachtabellen(Hilfen, FirmaTest):
    def _anfragen(self):
        with self.als("stabs-agent"):
            return self.ok(freigabe.freigabe_anfragen("aktion", gegenstand={"frei": True}, **TEXTE))["id"]

    def _einfuegen(self, k):
        with kern.im_kontext(k), kern.transaktion() as db:
            return freigabe.antrag_einfuegen(db, "aktion", {"frei": True}, f"was {k['herkunft']}", "w", "r", "r", "n", k["agent"])

    def test_freigaben_entscheidung_am_terminal_und_ueber_chat(self):
        kennung = self._anfragen()
        self.assertEqual(self.zeile_der("freigaben", "id = ?", kennung)["herkunft"], "", "noch nicht entschieden")
        self.wie_kette(self.zeile_der("freigaben", "id = ?", kennung)["antrag_herkunft"], "freigabe.freigabe_anfragen", "lauf")  # FirmaTest setzt COASE_RUN
        self.ok(self.am_terminal(freigabe.erteilen, kennung, "gruender"))
        zeile = self.zeile_der("freigaben", "id = ?", kennung)
        self.wie_kette(zeile["herkunft"], "freigabe.erteilen", "Terminal")
        self.assertEqual(zeile["akteur"], "mensch:gruender")
        zweite = self._anfragen()
        with kern.im_kontext(architekt("chat")):
            self.ok(freigabe.erteilen(zweite, "gruender"))
        zeile = self.zeile_der("freigaben", "id = ?", zweite)
        self.wie_kette(zeile["herkunft"], "freigabe.erteilen", "C")
        self.assertEqual(zeile["akteur"], "unternehmensarchitekt", "Weg C mit Chat-Klausel: akteur Architekt")

    def test_freigaben_antrag_aus_lauf_sitzung_und_dauerauftrag(self):
        for k, erwartet in ((agent_kontext("lauf:L-1"), "lauf"), (agent_kontext("sitzung:SI-1"), "stab_sitzung"), (dauerauftrag_kontext("DA-7"), "DA-7")):
            with self.subTest(erwartet=erwartet):
                zeile = self.zeile_der("freigaben", "id = ?", self._einfuegen(k))
                self.assertEqual(zeile["antrag_herkunft"], erwartet)

    def test_freigaben_ohne_herkunft_und_alt(self):
        def anfragen():
            with self.als("stabs-agent"):
                return freigabe.freigabe_anfragen("aktion", gegenstand={"frei": True}, **TEXTE)

        self.verweigert_ohne_und_mit_alt("freigaben", anfragen)
        kennung = self._anfragen()
        self.verweigert_ohne_und_mit_alt("freigaben", lambda: self.am_terminal(freigabe.erteilen, kennung, "gruender"))
        self.verweigert_ohne_und_mit_alt("freigaben", lambda: self.am_terminal(freigabe.ablehnen, kennung, "gruender", "nein"))

    def test_freigaben_kontext_ohne_herkunft_laesst_keine_zeile(self):
        with self.assertRaises(kern.Verweigert) as fang:
            self._einfuegen({**architekt("chat"), "herkunft": ""})
        self.assertEqual(fang.exception.grund, "herkunft_fehlt")
        self.assertEqual(self.alle("freigaben"), [])

    def test_wochenbudgets(self):
        setzen = lambda: self.am_terminal(controlling.wochenbudget_setzen_mensch, "gruender", "A", 10.0)
        self.verweigert_ohne_und_mit_alt("wochenbudgets", setzen)
        self.ok(setzen())
        self.wie_kette(self.zeile_der("wochenbudgets")["herkunft"], "controlling.wochenbudget_setzen", "Terminal")

    def test_dauerauftraege(self):
        erteilen = lambda: self.am_terminal(dauerauftrag.erteilen_mensch, "gruender", ["story.fortsetzen"])
        self.verweigert_ohne_und_mit_alt("dauerauftraege", erteilen)
        kennung = self.ok(erteilen())["id"]
        zeile = self.zeile_der("dauerauftraege", "id = ?", kennung)
        self.wie_kette(zeile["herkunft"], "dauerauftrag.erteilen", "Terminal")
        self.assertEqual(zeile["widerruf_herkunft"], "")
        widerrufen = lambda: self.am_terminal(dauerauftrag.widerrufen_mensch, "gruender", kennung, "Ende")
        self.verweigert_ohne_und_mit_alt("dauerauftraege", widerrufen)
        self.ok(widerrufen())
        self.wie_kette(self.zeile_der("dauerauftraege", "id = ?", kennung)["widerruf_herkunft"], "dauerauftrag.widerrufen", "Terminal")

    def test_planungen_je_handlungsfeld(self):
        story = self.story_bereit()
        kennung = self.planung_von(story)["id"]
        zeile = self.zeile_der("planungen", "id = ?", kennung)
        self.wie_kette(zeile["start_herkunft"], "planung.starten", "Terminal")
        self.wie_kette(zeile["planfreigabe_herkunft"], "freigabe.erteilen", "Terminal")
        self.assertEqual((zeile["go_vorab_herkunft"], zeile["go_vorab_widerruf_herkunft"], zeile["zurueckstellung_herkunft"], zeile["fortschreibung_herkunft"]),
                         ("", "", "", ""))
        ziel = self.zeile_der("planung_ziele", "planung = ?", kennung)["ziel"]
        for funktion, args, spalte, art in (
                (planung.go_vorab_mensch, ("vorab",), "go_vorab_herkunft", "planung.go_vorab"),
                (planung.go_vorab_widerrufen_mensch, ("zurück",), "go_vorab_widerruf_herkunft", "planung.go_vorab_widerrufen"),
                (planung.zurueckstellen_mensch, (f"{ziel}:k1", "Folgeplanung"), "zurueckstellung_herkunft", "planung.zurueckstellen")):
            with self.subTest(art=art):
                handeln = lambda: self.am_terminal(funktion, "gruender", kennung, *args)
                self.verweigert_ohne_und_mit_alt("planungen", handeln)
                self.ok(handeln())
                self.wie_kette(self.zeile_der("planungen", "id = ?", kennung)[spalte], art, "Terminal")


class K12FachtabellenGoAblagen(Hilfen, GoTest):
    """Teil von k12-Fachtabellen: `go_ablagen` braucht die Firma mit go-Schritt."""

    def test_go_ablagen(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        self.ablage()
        ablegen = lambda: self.mensch(aussen.ablegen_mensch, "gruender", kennung)
        self.verweigert_ohne_und_mit_alt("go_ablagen", ablegen)
        self.ok(ablegen())
        self.wie_kette(self.zeile_der("go_ablagen")["herkunft"], "aussen.ablegen", "Terminal")


class K12AkteurPlattform(Hilfen, FirmaTest):
    def test_was_die_plattform_selbst_schreibt(self):
        k = kern.plattform_kontext("takt", fuer="mensch:gruender")
        with kern.im_kontext(k), kern.transaktion() as db:
            kennung = freigabe.antrag_einfuegen(db, "aktion", {"frei": True}, "w", "w", "r", "r", "n", "stabs-agent")
        zeile = self.zeile_der("freigaben", "id = ?", kennung)
        self.assertEqual((zeile["antrag_akteur"], zeile["antrag_herkunft"]), ("plattform", "plattform"))
        self.assertEqual(kern.weg_aus_kontext(k), "plattform")

    def test_jeder_andere_akteur_ohne_rolle_wird_verweigert(self):
        for wert in ("takt", "cli", "kern", "niemand-1", "Plattform"):
            with self.subTest(wert=wert):
                self.gruende("akteur_ohne_rolle", fachtabellen.pruefen, wert, kern.plattform_kontext("takt"))

    def test_ein_agent_ist_nie_akteur_plattform(self):
        for k in (agent_kontext("lauf:L-1"), architekt("chat"), dauerauftrag_kontext()):
            with self.subTest(herkunft=k["herkunft"]):
                self.gruende("akteur_ohne_rolle", fachtabellen.pruefen, "plattform", k)


class HerkunftNegativ(Hilfen, FirmaTest):
    def test_leer_alt_unbelegt_und_abweichend(self):
        k = architekt("chat")
        self.gruende("herkunft_fehlt", fachtabellen.herkunft_pruefen, "", k)
        self.gruende("herkunft_alt", fachtabellen.herkunft_pruefen, "alt", k)
        self.gruende("herkunft_abweichend", fachtabellen.herkunft_pruefen, "Terminal", k)
        self.gruende("herkunft_abweichend", fachtabellen.herkunft_pruefen, "D", k)
        self.gruende("herkunft_unbelegt", fachtabellen.herkunft_pruefen, "C", {**k, "herkunft": ""})
        self.assertEqual(fachtabellen.herkunft_pruefen("C", k), "C")

    def test_dauerauftrag_ohne_kennung_belegt_nichts(self):
        self.assertEqual(fachtabellen.herkunft_aus(architekt("dauerauftrag")), "")
        self.assertEqual(fachtabellen.herkunft_aus({**dauerauftrag_kontext(), "auftrag": {"art": "dauerauftrag", "id": "x"}}), "")
        self.assertEqual(fachtabellen.herkunft_aus(dauerauftrag_kontext("DA-12")), "DA-12")

    def test_spalte_oder_handlung_ausserhalb_der_daten(self):
        self.gruende("fachtabelle_unbekannt", fachtabellen.herkunft, "wochenbudgets", "herkunft", "freigabe.erteilen")
        self.gruende("fachtabelle_unbekannt", fachtabellen.herkunft, "wochenbudgets", "akteur", "controlling.wochenbudget_setzen")
        self.gruende("fachtabelle_unbekannt", fachtabellen.herkunft, "planungen", "fortschreibung_herkunft", "planung.starten")


class HerkunftDatenSchemaMigration(FirmaTest):
    def test_je_akteurspalte_eine_herkunftsspalte(self):
        spalten = {(t, fachtabellen.herkunftsspalte(s)) for t, felder in fachtabellen.tabellen().items() for s in felder}
        self.assertEqual(spalten, set(kern.FACHTABELLEN_HERKUNFT))
        with kern.lesen() as db:
            for tabelle, spalte in sorted(spalten):
                self.assertIn(spalte, {z["name"] for z in db.execute(f"PRAGMA table_info({tabelle})")}, tabelle)

    def test_jeder_weg_der_kette_hat_eine_herkunft(self):
        nach_weg = fachtabellen._daten()["herkunft"]["nach_weg"]
        self.assertEqual(set(nach_weg), set(kern.WEGE) | {"lauf", "plattform"})
        self.assertNotIn(fachtabellen._daten()["herkunft"]["altbestand"], nach_weg.values())

    def test_jede_handlung_der_daten_schreibt_auch_die_herkunft(self):
        quelle = "".join(p.read_text(encoding="utf-8") for p in sorted(PLATTFORMEN_ORDNER.glob("*.py")))
        aufrufe = set(re.findall(r'fachtabellen\.herkunft\("(\w+)", "(\w+)", "([\w.\-]+)"\)', quelle))
        aufrufe.add(("freigaben", "herkunft", "freigabe.erteilen"))
        self.assertIn('fachtabellen.herkunft("freigaben", "herkunft", handlung)', quelle)
        self.assertEqual(aufrufe, {(t, fachtabellen.herkunftsspalte(s), h) for t, felder in fachtabellen.tabellen().items() for s, handlungen in felder.items()
                                   for h in handlungen})

    def test_jedes_einfuegen_nennt_eine_herkunftsspalte(self):
        tabellen = "|".join(fachtabellen.tabellen())
        gefunden = set()
        for pfad in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            for treffer in re.finditer(rf"INSERT(?: OR \w+)? INTO ({tabellen}) \(([^)]*)\)", pfad.read_text(encoding="utf-8")):
                gefunden.add(treffer.group(1))
                self.assertRegex(treffer.group(2), r"herkunft", f"{pfad.name}: {treffer.group(1)}")
        self.assertEqual(gefunden, set(fachtabellen.tabellen()))

    BESTAND = (
        "INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) "
        "VALUES ('A-900', 'aktion', '{}', 'w', 'w', 'r', 'r', 'n', 'stabs-agent', 'offen', 't')",
        "INSERT INTO wochenbudgets (einheit, woche, betrag_usd, gesetzt_von, ts) VALUES ('A', '', 1.0, 'mensch:gruender', 't')",
        "INSERT INTO go_ablagen (id, aussenschritt, ort, dateien, bytes, paket_sha256, go_von, mensch, ts) VALUES ('GA-900', 'AS-1', 'AS-1', '[]', 0, 'x', 'gruender', 'gruender', 't')",
        "INSERT INTO dauerauftraege (id, umfang, von, beginn, erteilt) VALUES ('DA-900', '[]', 'gruender', 't', 't')",
        "INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES ('PL-900', 'abgeschlossen', 2, 'mensch:gruender', 't', 't')",
    )

    def _ohne_herkunft(self, db):
        for tabelle, spalte in kern.FACHTABELLEN_HERKUNFT:
            db.execute(f"ALTER TABLE {tabelle} DROP COLUMN {spalte}")

    def _inhalt(self, db):
        return {t: [dict(z) for z in db.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in sorted(fachtabellen.tabellen())}

    def test_migration_hin_und_zurueck_auf_einer_kopie(self):
        with kern.transaktion() as db:
            for befehl in self.BESTAND:
                db.execute(befehl)
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        original = sqlite3.connect(kern.db_pfad())
        kopie = sqlite3.connect(Path(ordner.name) / "kopie.db")
        self.addCleanup(kopie.close)
        original.backup(kopie)
        original.close()
        kopie.row_factory = sqlite3.Row
        self._ohne_herkunft(kopie)  # der Stand vor Schritt 011
        vorher = self._inhalt(kopie)
        kern._schritt_fachtabellen_herkunft(kopie, set())
        nachher = self._inhalt(kopie)
        neue = {(t, s) for t, s in kern.FACHTABELLEN_HERKUNFT}
        for tabelle, zeilen in nachher.items():
            self.assertEqual(len(zeilen), 1, tabelle)
            for spalte in (s for t, s in neue if t == tabelle):
                self.assertEqual(zeilen[0][spalte], "alt", f"{tabelle}.{spalte}")
            self.assertEqual([{k: v for k, v in z.items() if (tabelle, k) not in neue} for z in zeilen], vorher[tabelle], "Bestand unverändert")
            self.assertEqual({v for k, v in zeilen[0].items() if k.endswith("akteur")}, {""}, "akteur bleibt leer")
        kopie.execute("INSERT INTO wochenbudgets (einheit, woche, betrag_usd, gesetzt_von, ts) VALUES ('B', '', 1.0, 'mensch:gruender', 't')")
        kern._schritt_fachtabellen_herkunft(kopie, set())  # zweiter Lauf: markiert nichts mehr
        self.assertEqual(kopie.execute("SELECT herkunft FROM wochenbudgets WHERE einheit = 'B'").fetchone()[0], "")
        kopie.execute("DELETE FROM wochenbudgets WHERE einheit = 'B'")
        self._ohne_herkunft(kopie)  # zurück
        self.assertEqual(self._inhalt(kopie), vorher, "ohne Datenverlust")

    def test_der_schritt_laeuft_beim_oeffnen_einer_bestandsdatenbank(self):
        with kern.transaktion() as db:
            for befehl in self.BESTAND:
                db.execute(befehl)
            self._ohne_herkunft(db)
            db.execute("DELETE FROM migrationen WHERE name = '011_fachtabellen_herkunft'")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT herkunft FROM wochenbudgets").fetchone()[0], "alt")
            self.assertEqual(tuple(db.execute("SELECT antrag_herkunft, herkunft FROM freigaben").fetchone()), ("alt", "alt"))
