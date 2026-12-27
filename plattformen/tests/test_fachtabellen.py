"""S-415 (Z-38 A-k12, Träger SV-06): der Akteur je Handlung in den Fachtabellen. Je Tabelle ein Test über die echten Verben (Spalte gleich der Kettenzeile
derselben Handlung), dazu Negativtests, der Abgleich Daten gegen Schema und Quelltext und die Migration eines Bestands. Testkatalog: plattformen/TESTKATALOG.md."""
import re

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


class Abgleich:
    """Hilfen der Tabellentests: eine Zeile lesen und eine Akteurspalte gegen die Kette halten."""

    def zeile_der(self, tabelle, bedingung="1 = 1", *werte):
        with kern.lesen() as db:
            return dict(db.execute(f"SELECT * FROM {tabelle} WHERE {bedingung}", werte).fetchone())

    def wie_kette(self, wert, art, erwartet):
        """Spalte, erwarteter Akteur und die letzte Kettenzeile `art` nennen denselben Handelnden, auch in der Art (Mensch, Agent, Plattform)."""
        eintrag = self.letzter(art)
        self.assertEqual(wert, erwartet)
        self.assertEqual(fachtabellen.art(wert), eintrag["art_akteur"])
        self.assertEqual(wert, "plattform" if eintrag["art_akteur"] == "plattform" else eintrag["agent"])


class Freigaben(Abgleich, FirmaTest):
    def _anfragen(self):
        with self.als("stabs-agent"):
            return self.ok(freigabe.freigabe_anfragen("aktion", gegenstand={"frei": True}, **TEXTE))["id"]

    def test_antrag_und_entscheidung_des_menschen(self):
        for entscheiden, art in ((lambda k: freigabe.erteilen(k, "gruender"), "freigabe.erteilen"),
                                 (lambda k: freigabe.ablehnen(k, "gruender", "nein"), "freigabe.ablehnen")):
            with self.subTest(art=art):
                kennung = self._anfragen()
                zeile = self.zeile_der("freigaben", "id = ?", kennung)
                self.wie_kette(zeile["antrag_akteur"], "freigabe.freigabe_anfragen", "stabs-agent")
                self.assertEqual(zeile["akteur"], "", "noch nicht entschieden")
                with self.als(None):
                    self.ok(entscheiden(kennung))
                zeile = self.zeile_der("freigaben", "id = ?", kennung)
                self.wie_kette(zeile["akteur"], art, "mensch:gruender")
                self.assertEqual(zeile["antrag_akteur"], "stabs-agent", "die Entscheidung überschreibt den Antrag nicht")

    def test_unter_vollmacht_ist_der_akteur_der_architekt(self):
        kennung = self._anfragen()
        with kern.im_kontext(architekt("chat")):
            self.ok(freigabe.erteilen(kennung, "gruender"))
        zeile = self.zeile_der("freigaben", "id = ?", kennung)
        self.assertEqual(zeile["mensch"], "gruender", "für wen")
        self.wie_kette(zeile["akteur"], "freigabe.erteilen", "unternehmensarchitekt")

    def test_antrag_der_plattform(self):
        with kern.im_kontext(kern.plattform_kontext("takt")), kern.transaktion() as db:
            kennung = freigabe.antrag_einfuegen(db, "aktion", {"frei": True}, "w", "w", "r", "r", "n", "stabs-agent")
        zeile = self.zeile_der("freigaben", "id = ?", kennung)
        self.assertEqual((zeile["antrag_akteur"], fachtabellen.art(zeile["antrag_akteur"])), ("plattform", "plattform"))


class Wochenbudgets(Abgleich, FirmaTest):
    def test_setzen(self):
        with self.als(None):
            self.ok(controlling.wochenbudget_setzen_mensch("gruender", "A", 10.0))
        self.wie_kette(self.zeile_der("wochenbudgets")["akteur"], "controlling.wochenbudget_setzen", "mensch:gruender")


class GoAblagen(Abgleich, GoTest):
    def test_ablegen(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        self.ablage()
        self.ok(self.mensch(aussen.ablegen_mensch, "gruender", kennung))
        self.wie_kette(self.zeile_der("go_ablagen")["akteur"], "aussen.ablegen", "mensch:gruender")


class Dauerauftraege(Abgleich, FirmaTest):
    def test_erteilen_und_widerrufen(self):
        with self.als(None):
            kennung = self.ok(dauerauftrag.erteilen_mensch("gruender", ["story.fortsetzen"]))["id"]
        zeile = self.zeile_der("dauerauftraege", "id = ?", kennung)
        self.wie_kette(zeile["akteur"], "dauerauftrag.erteilen", "mensch:gruender")
        self.assertEqual(zeile["widerruf_akteur"], "")
        with self.als(None):
            self.ok(dauerauftrag.widerrufen_mensch("gruender", kennung, "Ende"))
        self.wie_kette(self.zeile_der("dauerauftraege", "id = ?", kennung)["widerruf_akteur"], "dauerauftrag.widerrufen", "mensch:gruender")


class Planungen(Abgleich, FirmaTest):
    def test_je_handlungsfeld(self):
        story = self.story_bereit()
        kennung = self.planung_von(story)["id"]
        zeile = self.zeile_der("planungen", "id = ?", kennung)
        self.wie_kette(zeile["start_akteur"], "planung.starten", "mensch:gruender")
        self.wie_kette(zeile["planfreigabe_akteur"], "freigabe.erteilen", "mensch:gruender")
        self.assertEqual((zeile["go_vorab_akteur"], zeile["go_vorab_widerruf_akteur"], zeile["zurueckstellung_akteur"], zeile["fortschreibung_akteur"]),
                         ("", "", "", ""))
        ziel = self.zeile_der("planung_ziele", "planung = ?", kennung)["ziel"]
        with self.als(None):
            self.ok(planung.go_vorab_mensch("gruender", kennung, "vorab"))
            self.wie_kette(self.zeile_der("planungen", "id = ?", kennung)["go_vorab_akteur"], "planung.go_vorab", "mensch:gruender")
            self.ok(planung.go_vorab_widerrufen_mensch("gruender", kennung, "zurück"))
            self.wie_kette(self.zeile_der("planungen", "id = ?", kennung)["go_vorab_widerruf_akteur"], "planung.go_vorab_widerrufen", "mensch:gruender")
            self.ok(planung.zurueckstellen_mensch("gruender", kennung, f"{ziel}:k1", "Folgeplanung"))
        self.wie_kette(self.zeile_der("planungen", "id = ?", kennung)["zurueckstellung_akteur"], "planung.zurueckstellen", "mensch:gruender")


class Negativ(Abgleich, FirmaTest):
    def _verweigert(self, grund, funktion, *args):
        with self.assertRaises(kern.Verweigert) as fang:
            funktion(*args)
        self.assertEqual(fang.exception.grund, grund)

    def test_gruender_ist_nie_akteur_einer_agentenhandlung(self):
        agent = {**architekt("chat"), "agent": "a1-po"}
        for k in (architekt("chat"), architekt("dauerauftrag"), agent, kern.plattform_kontext("takt", fuer="mensch:gruender")):
            with self.subTest(agent=k["agent"], herkunft=k["herkunft"]):
                self._verweigert("akteur_mensch_ohne_beleg", fachtabellen.pruefen, "mensch:gruender", k)

    def test_akteur_ohne_rolle_oder_leer(self):
        k = architekt("chat")
        self._verweigert("akteur_fehlt", fachtabellen.pruefen, "", k)
        self._verweigert("akteur_ohne_rolle", fachtabellen.pruefen, "irgendwer", k)
        self._verweigert("akteur_ohne_rolle", fachtabellen.pruefen, "plattform", k)

    def test_schreiben_ohne_rolle_laesst_keine_zeile(self):
        fremd = {**architekt("chat"), "agent": "niemand-1"}
        with kern.im_kontext(fremd), self.assertRaises(kern.Verweigert) as fang, kern.transaktion() as db:
            freigabe.antrag_einfuegen(db, "aktion", {"frei": True}, "w", "w", "r", "r", "n", "niemand-1")
        self.assertEqual(fang.exception.grund, "akteur_ohne_rolle")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM freigaben").fetchone()[0], 0)

    def test_handlung_ausserhalb_der_daten(self):
        self._verweigert("fachtabelle_unbekannt", fachtabellen.akteur, "wochenbudgets", "akteur", "freigabe.erteilen")
        self._verweigert("fachtabelle_unbekannt", fachtabellen.akteur, "planungen", "fortschreibung_akteur", "planung.starten")


class DatenSchemaQuelltext(FirmaTest):
    def test_fuenf_tabellen_und_spalten_wie_in_den_daten(self):
        daten = fachtabellen.tabellen()
        self.assertEqual(set(daten), {"freigaben", "wochenbudgets", "go_ablagen", "dauerauftraege", "planungen"})
        spalten = {(t, s) for t, felder in daten.items() for s in felder}
        self.assertEqual(spalten, set(kern.FACHTABELLEN_AKTEUR))
        with kern.lesen() as db:
            for tabelle, spalte in sorted(spalten):
                self.assertIn(spalte, {z["name"] for z in db.execute(f"PRAGMA table_info({tabelle})")}, tabelle)

    def test_jede_handlung_der_daten_hat_ihre_schreibstelle(self):
        """Je (Tabelle, Spalte, Handlung) steht der Aufruf `fachtabellen.akteur` im Code. `_beschliessen` wählt zwischen erteilen und ablehnen."""
        quelle = "".join(p.read_text(encoding="utf-8") for p in sorted(PLATTFORMEN_ORDNER.glob("*.py")))
        aufrufe = set(re.findall(r'fachtabellen\.akteur\("(\w+)", "(\w+)", "([\w.\-]+)"\)', quelle))
        aufrufe.add(("freigaben", "akteur", "freigabe.erteilen"))
        self.assertIn('fachtabellen.akteur("freigaben", "akteur", handlung)', quelle)
        self.assertEqual(aufrufe, {(t, s, h) for t, felder in fachtabellen.tabellen().items() for s, handlungen in felder.items() for h in handlungen})

    def test_jedes_einfuegen_nennt_eine_akteurspalte(self):
        tabellen = "|".join(fachtabellen.tabellen())
        gefunden = set()
        for pfad in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            for treffer in re.finditer(rf"INSERT(?: OR \w+)? INTO ({tabellen}) \(([^)]*)\)", pfad.read_text(encoding="utf-8")):
                gefunden.add(treffer.group(1))
                self.assertRegex(treffer.group(2), r"akteur", f"{pfad.name}: {treffer.group(1)}")
        self.assertEqual(gefunden, set(fachtabellen.tabellen()))

    def test_bestand_bekommt_leere_spalten(self):
        with kern.transaktion() as db:
            for tabelle, spalte in kern.FACHTABELLEN_AKTEUR:
                db.execute(f"ALTER TABLE {tabelle} DROP COLUMN {spalte}")
            db.execute("INSERT INTO wochenbudgets (einheit, woche, betrag_usd, gesetzt_von, ts) VALUES ('A', '', 1.0, 'mensch:gruender', 't')")
            db.execute("DELETE FROM migrationen WHERE name = '010_fachtabellen_akteur'")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT akteur FROM wochenbudgets").fetchone()[0], "")
