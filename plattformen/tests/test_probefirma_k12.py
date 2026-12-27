"""S-727 (F-177, Z-38 A-k12 nach F-128): die beiden Prüfungen zu A-k12 auf der Probefirma, je mit Negativtest. Grundlage ist der Durchlauf von S-482
(`test_probefirma_bereit.BereitTest`): Planfreigabe bis „bereit zur Zielabnahme“, drei Stories, alle Rollen als Stubs.
- k1a: Unter allen Einträgen, die der Lauf in Nachweiskette und Fachtabellen schreibt, ist keiner ohne Herkunft oder Akteur
  (`probefirma.eintraege_ohne_herkunft_oder_akteur`).
- k1b: Das Tagesprotokoll eines Probefirma-Tags (UTC, mindestens ein Lauf) nennt je Einheit und für den Stab Läufe, Kosten und Wartezeit; die Summe der Kosten
  ist gleich der Summe über die Läufe des Tags (`probefirma.tagesprotokoll_befunde`). Die Stubs fragen kein Modell; die Läufe des Tags bucht der Test über das
  echte Verb `buchung.lauf_buchen`, einen davon am Folgetag.
Hilfen und Attribute tragen das Präfix `k12_`, damit sie keine gleichnamigen der Basisklassen überdecken. Basisklassen werden über ihr Modul angesprochen, damit
sie hier nicht ein zweites Mal gesammelt werden. Testkatalog: plattformen/TESTKATALOG.md (A-k12)."""
import copy
import sqlite3
import unittest
from datetime import date, timedelta
from pathlib import Path

import probefirma as pf
import test_probefirma_bereit as bereit  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen

import fachtabellen
import kern
import tagesprotokoll


class ProbefirmaLauf(bereit.BereitTest):
    """Aufbau ohne eigene Tests: der Durchlauf der Probefirma bis „bereit zur Zielabnahme“."""

    def setUp(self):
        super().setUp()
        self.vorbereiten()
        self.alles()
        self.assertTrue(self.ende()["bereit"], "der Durchlauf der Probefirma ist bis zum Ende gelaufen")

    def k12_eintraege(self):
        with kern.lesen() as db:
            return pf.eintraege_ohne_herkunft_oder_akteur(self.kette(), db)

    def k12_zeilennummer(self, tabelle, kennung):
        with kern.lesen() as db:
            return db.execute(f"SELECT rowid FROM {tabelle} WHERE id = ?", (kennung,)).fetchone()[0]


class K12EintraegeMitHerkunftUndAkteur(ProbefirmaLauf):
    def test_s727_k1a_probefirma_kein_eintrag_ohne_herkunft_oder_akteur(self):
        stand = self.k12_eintraege()
        self.assertEqual(stand["befunde"], [])
        self.assertEqual(stand["nachweis"], len(self.kette()), "jede Zeile der Kette ist geprüft")
        self.assertGreater(stand["nachweis"], 0)
        self.assertGreaterEqual(stand["fachtabellen"], 4, "mindestens Antrag und Entscheidung der Planfreigabe, Start und Planfreigabe der Planung")
        with kern.lesen() as db:
            antrag = db.execute("SELECT antrag_akteur, antrag_herkunft, akteur, herkunft FROM freigaben WHERE id = ?", (self.freigabe,)).fetchone()
            plan = db.execute("SELECT start_akteur, planfreigabe_akteur, planfreigabe_herkunft FROM planungen WHERE id = ?", (self.p,)).fetchone()
        self.assertEqual((antrag["antrag_akteur"], antrag["akteur"]), ("stabs-agent", "mensch:gruender"))
        self.assertTrue(antrag["antrag_herkunft"] and antrag["herkunft"])
        self.assertEqual((plan["start_akteur"], plan["planfreigabe_akteur"]), ("mensch:gruender", "mensch:gruender"))
        self.assertTrue(plan["planfreigabe_herkunft"])

    def test_s727_k1a_negativ_eintrag_ohne_herkunft_oder_akteur_macht_die_pruefung_rot(self):
        """Je ein Eintrag ohne Herkunft und einer ohne Akteur, in der Kette und in den Fachtabellen: Jeder ergibt genau seinen Befund."""
        self.assertEqual(self.k12_eintraege()["befunde"], [])
        erwartet = []
        basis = kern.plattform_kontext("takt")
        for feld, k in (("herkunft", {**basis, "herkunft": ""}), ("akteur", {**basis, "agent": ""})):
            with self.subTest(quelle="nachweis", feld=feld):
                with kern.im_kontext(k):
                    eintrag = kern.nachweis("probe.handlung", {"id": self.ziel})
                erwartet.append(f"nachweis:{eintrag['seq']}:{feld}")
                self.assertEqual(self.k12_eintraege()["befunde"], erwartet)
        freigabe, planung = self.k12_zeilennummer("freigaben", self.freigabe), self.k12_zeilennummer("planungen", self.p)
        for tabelle, kennung, zeile, spalte, wert in (("freigaben", self.freigabe, freigabe, "antrag_herkunft", ""),
                                                       ("freigaben", self.freigabe, freigabe, "antrag_akteur", ""),
                                                       ("planungen", self.p, planung, "planfreigabe_akteur", ""),
                                                       ("planungen", self.p, planung, "start_herkunft", "alt")):
            with self.subTest(quelle=tabelle, spalte=spalte, wert=wert):
                with kern.transaktion() as db:
                    echt = db.execute(f"SELECT {spalte} FROM {tabelle} WHERE id = ?", (kennung,)).fetchone()[0]
                    db.execute(f"UPDATE {tabelle} SET {spalte} = ? WHERE id = ?", (wert, kennung))
                try:
                    self.assertEqual(self.k12_eintraege()["befunde"], [*erwartet, f"{tabelle}:{zeile}:{spalte}"])
                finally:
                    with kern.transaktion() as db:
                        db.execute(f"UPDATE {tabelle} SET {spalte} = ? WHERE id = ?", (echt, kennung))
        self.assertEqual(self.k12_eintraege()["befunde"], erwartet, "nach dem Zurücksetzen nur noch die Zeilen der Kette")

    def test_s727_k1a_negativ_ohne_geprueften_eintrag_rot(self):
        """Leere Kette und Fachtabellen ohne Zeile: kein geprüfter Eintrag, also rot. Die Tabellen haben die Spalten aus den Daten."""
        leer = sqlite3.connect(":memory:")
        self.addCleanup(leer.close)
        leer.row_factory = sqlite3.Row
        for tabelle, felder in fachtabellen.tabellen().items():
            leer.execute(f"CREATE TABLE {tabelle} ({', '.join(s for f in felder for s in (f, fachtabellen.herkunftsspalte(f)))})")
        stand = pf.eintraege_ohne_herkunft_oder_akteur([], leer)
        self.assertEqual((stand["nachweis"], stand["fachtabellen"], stand["befunde"]), (0, 0, ["keine_eintraege"]))
        self.assertEqual(self.k12_eintraege()["befunde"], [], "der Durchlauf selbst bleibt grün")

    def test_s727_befund_1_geschehene_handlung_ohne_akteur_und_herkunft_macht_die_pruefung_rot(self):
        """Nachbesserung, Befund 1: Fehlen bei einer geschehenen Handlung ab der zweiten Akteurspalte Akteur UND Herkunft, ist die Prüfung rot. Ob sie geschehen
        ist, belegt ein Merkmal der Zeile (Entscheidung, erteilte Freigabe der Planung), nicht die beiden geprüften Werte."""
        self.assertEqual(self.k12_eintraege()["befunde"], [])
        freigabe, planung = self.k12_zeilennummer("freigaben", self.freigabe), self.k12_zeilennummer("planungen", self.p)
        for tabelle, kennung, zeile, spalte in (("freigaben", self.freigabe, freigabe, "akteur"), ("planungen", self.p, planung, "planfreigabe_akteur")):
            herkunft = fachtabellen.herkunftsspalte(spalte)
            with self.subTest(tabelle=tabelle, spalte=spalte):
                with kern.transaktion() as db:
                    echt = db.execute(f"SELECT {spalte}, {herkunft} FROM {tabelle} WHERE id = ?", (kennung,)).fetchone()
                    db.execute(f"UPDATE {tabelle} SET {spalte} = '', {herkunft} = '' WHERE id = ?", (kennung,))
                try:
                    self.assertEqual(self.k12_eintraege()["befunde"], [f"{tabelle}:{zeile}:{spalte}", f"{tabelle}:{zeile}:{herkunft}"])
                finally:
                    with kern.transaktion() as db:
                        db.execute(f"UPDATE {tabelle} SET {spalte} = ?, {herkunft} = ? WHERE id = ?", (echt[0], echt[1], kennung))
        self.assertEqual(self.k12_eintraege()["befunde"], [], "nach dem Zurücksetzen wieder grün")
        # Nicht geschehene Handlungen (Go vorab, Zurückstellung) bleiben ohne Befund: Ihr Merkmal fehlt in der Zeile.
        with kern.lesen() as db:
            plan = db.execute("SELECT go_vorab_ts, go_vorab_akteur, zurueckstellung_akteur FROM planungen WHERE id = ?", (self.p,)).fetchone()
        self.assertEqual(tuple(plan), ("", "", ""))
        # Jede Akteurspalte ab der zweiten hat ein Merkmal, sonst stünde sie ohne unabhängigen Beleg da; nur die ohne Schreibweg ist ausgenommen.
        ohne = [(t, s) for t, felder in fachtabellen.tabellen().items() for n, s in enumerate(felder)
                if n and (t, s) not in pf.GESCHEHEN and (t, s) not in pf.OHNE_MERKMAL]
        self.assertEqual(ohne, [])
        self.assertTrue(all(not fachtabellen.tabellen()[t][s] for t, s in pf.OHNE_MERKMAL), "ausgenommen ist nur eine Spalte ohne Handlung")


class K12TagesprotokollProbefirma(ProbefirmaLauf):
    """Der Probefirma-Tag ist der UTC-Tag der Planfreigabe. An ihm enden drei gebuchte Läufe (Einheit A, Stab, Prüfzelle), einer endet am Folgetag."""

    K12_LAEUFE = (("run-pf-a", "a1-autor-1", 0.1, "T12:00:00+00:00"), ("run-pf-stab", "stabs-agent", 0.4, "T13:00:00+00:00"),
                  ("run-pf-pz", "qs-pruefer-1", 0.2, "T14:00:00+00:00"))

    def setUp(self):
        super().setUp()
        zeile = next(e for e in reversed(self.kette()) if e["art"] == "freigabe.erteilen" and e["daten"].get("id") == self.freigabe)
        self.k12_tag = zeile["ts"][:10]
        self.k12_folgetag = (date.fromisoformat(self.k12_tag) + timedelta(days=1)).isoformat()
        with kern.lesen() as db:
            self.k12_vorher = tagesprotokoll.protokoll(db, self.k12_tag)
        for run, agent, kosten, zeit in self.K12_LAEUFE:
            self.lauf_buchen(run, agent=agent, kosten=kosten, ende=f"{self.k12_tag}{zeit}")
        self.lauf_buchen("run-pf-morgen", agent="a1-autor-1", kosten=1.6, ende=f"{self.k12_folgetag}T00:00:00+00:00")

    def k12_stand(self, tag=None):
        with kern.lesen() as db:
            daten = tagesprotokoll.protokoll(db, tag or self.k12_tag)
            return daten, pf.tagesprotokoll_befunde(db, tag or self.k12_tag, daten)

    def k12_befunde(self, daten):
        with kern.lesen() as db:
            return pf.tagesprotokoll_befunde(db, self.k12_tag, daten)

    def k12_kosten_am(self, tag):
        """Kosten aller Läufe, die nach UTC an `tag` enden (ohne Ende: beginnen), direkt aus der Tabelle `laeufe`."""
        with kern.lesen() as db:
            return [z["kosten_usd"] for z in db.execute("SELECT kosten_usd, start, ende FROM laeufe") if pf._utc_tag(z["ende"] or z["start"]) == tag]

    def test_s727_k1b_tagesprotokoll_eines_probefirma_tags_je_einheit_und_stab(self):
        daten, befunde = self.k12_stand()
        self.assertEqual(befunde, [])
        bereiche = {"stab", *(e for e in kern.modell()["units"] if e != "stabs"), "pruefzelle"}
        self.assertLessEqual(bereiche, set(daten["last"]))
        self.assertNotIn("stabs", daten["last"])
        for name in sorted(bereiche):
            with self.subTest(bereich=name):
                self.assertEqual(set(daten["last"][name]), {"laeufe", "kosten_usd", "wartezeit_h"})
        dazu = {"A": (1, 0.1), "stab": (1, 0.4), "pruefzelle": (1, 0.2), "Q": (0, 0.0)}
        for name, (laeufe, kosten) in dazu.items():
            with self.subTest(bereich=name):
                alt = self.k12_vorher["last"].get(name, {"laeufe": 0, "kosten_usd": 0.0})
                self.assertEqual(daten["last"][name]["laeufe"] - alt["laeufe"], laeufe)
                self.assertAlmostEqual(daten["last"][name]["kosten_usd"] - alt["kosten_usd"], kosten)
        self.assertEqual(daten["summe"]["laeufe"] - self.k12_vorher["summe"]["laeufe"], 3, "der Lauf des Folgetags zählt nicht")
        self.assertAlmostEqual(daten["summe"]["kosten_usd"] - self.k12_vorher["summe"]["kosten_usd"], 0.7)
        self.assertAlmostEqual(daten["summe"]["kosten_usd"], sum(self.k12_kosten_am(self.k12_tag)),
                               msg="Summe der Kosten gleich Summe über die Läufe des Tags")
        self.assertIn(1.6, self.k12_kosten_am(self.k12_folgetag))
        self.assertEqual(self.k12_stand(self.k12_folgetag)[0]["summe"]["laeufe"], len(self.k12_kosten_am(self.k12_folgetag)))
        text = tagesprotokoll.text(daten)
        for name in sorted(bereiche):
            self.assertIn(f"| {name} | ", text)

    def test_s727_k1b_negativ_abweichende_kostensumme_macht_die_pruefung_rot(self):
        daten, befunde = self.k12_stand()
        self.assertEqual(befunde, [])
        summe = daten["summe"]["kosten_usd"]
        falsch = copy.deepcopy(daten)
        falsch["summe"]["kosten_usd"] = summe + 0.01
        befunde = self.k12_befunde(falsch)
        self.assertEqual(len(befunde), 2, befunde)
        self.assertIn(f"summe_kosten: {summe + 0.01:.6f} USD statt {summe:.6f} USD", befunde)
        self.assertIn(f"summe: Kosten {summe + 0.01:.6f} USD statt {summe:.6f} USD", befunde, "auch die eigene Rechnung des Tagesprotokolls")

    def test_s727_k1b_negativ_kosten_eines_bereichs_fehlende_einheit_und_tag_ohne_lauf(self):
        daten, _ = self.k12_stand()
        stab = daten["last"]["stab"]["kosten_usd"]
        falsch = copy.deepcopy(daten)
        falsch["last"]["stab"]["kosten_usd"] = 0.0
        befunde = self.k12_befunde(falsch)
        self.assertIn(f"kosten:stab: 0.000000 USD statt {stab:.6f} USD", befunde)
        self.assertTrue(any(b.startswith("bereiche: Kosten") for b in befunde), befunde)
        falsch = copy.deepcopy(daten)
        del falsch["last"]["Q"]
        self.assertEqual(self.k12_befunde(falsch), ["bereich_fehlt:Q"])
        falsch = copy.deepcopy(daten)
        del falsch["last"]["A"]["wartezeit_h"]
        self.assertEqual(self.k12_befunde(falsch), ["feld_fehlt:A:wartezeit_h"])
        vortag = (date.fromisoformat(self.k12_tag) - timedelta(days=1)).isoformat()
        self.assertIn("tag_ohne_lauf", self.k12_stand(vortag)[1])


if __name__ == "__main__":
    unittest.main()
