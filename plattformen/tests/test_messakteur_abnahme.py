# Herkunft: test_korrektur_0150_abnahme.py (S-685: nach Version benannte Datei aufgelöst, Klassen und Methoden unverändert übernommen).
# Geprüfte Module: backlog (Abnahme, Messakteur, Schritt-Bindungen), kern (misst_aussen, plattform_zaehlt, STUFE_AM_ANFANG), aussen, ergebnisse, werkstatt.
# Die Hilfsklasse `Hilfe` nutzt test_tore_und_messungen (vorher test_korrektur_0150_tore).
"""Korrektur 0.15.0 nach der blinden Prüfung (Abnahme und Arbeitsbaum).

abnahme-c-1, c-2: Eine Regel „misst außen“ (`kern.misst_aussen`, Feld misst ODER Text) für `backlog.abnahme_lage`, `planung._kriterien_messung` und
`aussen._misst_gruender`.
N2: Eine nicht erfüllte Messung mit Stufe soll oder kann darf eine gebuchte Entscheidung D-n tragen und wird dann trotzdem abgenommen.
sicherheit-b-4: `backlog.arbeitsbaum_anlegen` folgt keinem Symlink unter werkstatt/.
abnahme-c-7: `kern.STUFE_AM_ANFANG` nur mit Trennzeichen nach dem Wort.
"""
import json
import os
import sqlite3
import subprocess
from unittest import mock

import test_stab_sitzung  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
from hilfe import FirmaTest
from nachweis import entscheidung_buchen
from test_einarbeiten import EinarbeitenTest
from test_prueflauf import GIT_ICH, PRODUKT
from test_zaehlbar import ZAEHLEN, ZaehlbarTest

import aussen
from test_backlog import fortsetzungen_verbrauchen  # noqa: E402
import backlog
import ergebnisse
import kern
import werkstatt


class Hilfe(ZaehlbarTest):
    def bis_aussen(self, story):
        self.story_berichtet(story=story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))

    def abnehmen(self, story, **rest):
        with self.als("a1-po"):
            return backlog.abnehmen(story, **rest)

    def lage(self, story):
        with kern.lesen() as db:
            return backlog.abnahme_lage(db, dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()))

    def schritte(self):
        with kern.lesen() as db:
            zeilen = [dict(z) for z in db.execute("SELECT id, art, bezug, kriterium, status FROM aussenschritte ORDER BY rowid")]
        return [z for z in zeilen if z["id"] not in self.fuell_reviews]  # nur die Review-Schritte der Füllung (S-497) zählen nicht

    def ergebnisse(self, story):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM kriterium_ergebnisse WHERE eintrag = ? ORDER BY rowid", (story,))]


# --- S-445 (BF-342, 2): T-UT, T-AM und Prüfzelle messen in ihrem Schritt, nicht der T-PO ----------------------------------------------------------------------

class MessakteurImEigenenSchritt(Hilfe):
    ROLLEN = ("T-UT", "T-AM", "Prüfzelle")

    def story_messakteur(self, misst, stufe=""):
        return self.gesperrt([("s1", "Text verständlich", "urteil", {"misst": misst, **({"stufe": stufe} if stufe else {})})])

    def bis_geprueft(self, misst):
        story = self.story_messakteur(misst)
        self.bis_aussen(story)  # Prüfungen ohne Notiz: kein neuer Sperrgrund (N-5673)
        return story

    def bis_soll(self, status):
        """Die Prüfzelle misst ein soll-Kriterium und hält `status` in ihrem Schritt fest."""
        story = self.story_messakteur("Prüfzelle", "soll")
        self.story_berichtet(story=story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(story), "messung_fehlt")
            self.ok(backlog.aussen_pruefung(story, messungen={"s1": {"status": status, "beleg": "ML-1"}}))
        return story

    def beschluss(self, story, wer="einheit-a-po", ebene="einheit"):
        with self.als(wer):
            titel = f"{story}: s1 offen"
            return self.ok(entscheidung_buchen(ebene, titel, ["abnehmen", "zurückgeben"], "abnehmen", "Soll nicht erfüllt, Risiko gering",
                                               "Nachbesserung später", "2026-12-31", ["lesen"], titel))["id"]

    def test_t_po_misst_nicht_was_ein_anderer_misst(self):
        for misst in self.ROLLEN:  # Positivtest je Rolle, ohne Notiz und ohne `messungen` (auch der Bestand)
            with self.subTest(misst=misst):
                story = self.bis_geprueft(misst)
                lage = self.lage(story)
                self.assertEqual((lage["offen"], [(k["schluessel"], k["misst"]) for k in lage["schritt"]]), ([], [("s1", misst)]))
                self.nein(self.abnehmen(story, messungen={"s1": {"status": "erfuellt", "beleg": "B-1"}}), "messung_nicht_offen")
                self.assertEqual(self.ergebnisse(story), [])
                self.ok(self.abnehmen(story))
                (e,) = self.ergebnisse(story)
                self.assertEqual((e["status"], e["quelle"]), ("erfuellt", "messung"))
                self.assertNotEqual(e["von"], "a1-po")
                self.assertRegex(e["beleg"], r"^R-" if misst == "T-UT" else r"^P-")

    def test_ohne_beleg_des_messakteurs_keine_abnahme(self):
        for misst, loeschen in (("T-UT", "UPDATE berichte SET fertig = 0 WHERE eintrag = ?"),
                                ("T-AM", "DELETE FROM pruefungen WHERE eintrag = ? AND stufe = 'team'"),
                                ("Prüfzelle", "DELETE FROM pruefungen WHERE eintrag = ? AND stufe = 'aussen'")):
            with self.subTest(misst=misst):
                story = self.bis_geprueft(misst)
                with kern.transaktion() as db:
                    db.execute(loeschen, (story,))
                self.nein(self.abnehmen(story), "messung_messakteur_fehlt")
                self.assertEqual(self.ergebnisse(story), [])

    def test_neue_fassung_nach_dem_schritt_entwertet_den_beleg(self):
        """FR-261, 3a: Der Schritt belegt keine Fassung, die es bei ihm noch nicht gab."""
        for misst in self.ROLLEN:
            with self.subTest(misst=misst):
                story = self.bis_geprueft(misst)
                with kern.transaktion() as db:  # wie ein nach dem Schritt angewandter Antrag: Version 2, jünger als jeder Schritt
                    db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts, misst, ort, stufe) "
                               "SELECT eintrag, schluessel, 2, messbar, pruefart, gesetzt_von, '2099-01-01T00:00:00+00:00', misst, ort, stufe "
                               "FROM kriterien WHERE eintrag = ? AND schluessel = 's1'", (story,))
                self.nein(self.abnehmen(story), "messung_messakteur_fehlt")
                self.assertEqual(self.ergebnisse(story), [])

    def test_zwischenstand_nimmt_keine_messungen(self):
        story, fence = self.story_gezogen("a1-autor-1", self.story_messakteur("T-UT"))
        with self.als("a1-autor-1"):
            self.nein(backlog.bericht_abgeben(story, fence, "Zwischenstand", fertig=False, messungen={"s1": {"status": "erfuellt", "beleg": "B-1"}}),
                      "messung_nicht_offen")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM schritt_bindungen").fetchone()[0], 0)

    def test_zeiten_aendern_nichts(self):
        """Fälle 22 bis 24: kein Zeitvergleich. Alle Zeiten verdreht, das Ergebnis bleibt."""
        for misst in self.ROLLEN:
            with self.subTest(misst=misst):
                story = self.bis_geprueft(misst)
                with kern.transaktion() as db:
                    db.execute("UPDATE kriterien SET ts = '2099-01-01T00:00:00+00:00' WHERE eintrag = ?", (story,))
                    for tabelle in ("berichte", "pruefungen"):
                        db.execute(f"UPDATE {tabelle} SET ts = '2000-01-01T00:00:00+00:00' WHERE eintrag = ?", (story,))
                self.ok(self.abnehmen(story))

    def gebunden_mit_stand(self, story, kette, berichtet="neu2"):
        """Die Bindung der Prüfzelle steht auf probe@alt, berichtet ist jetzt probe@`berichtet`, mit den Einarbeitungen `kette` [(von, nach, runde_delta)]."""
        with kern.transaktion() as db:
            eintrag = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())
            db.execute("""UPDATE schritt_bindungen SET stand = '{"probe": "alt"}', ohne_arbeitsbaum = 0 WHERE story = ?""", (story,))
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, 'probe', ?, 'R-0', ?)",
                       (story, eintrag["runde"], berichtet, kern.jetzt_iso()))
            for nummer, (von, nach, delta) in enumerate(kette):
                db.execute("INSERT INTO einarbeitungen (id, story, runde, produkt, von_commit, nach_commit, main_sha, zeit) VALUES (?, ?, ?, 'probe', ?, ?, 'm', ?)",
                           (f"EI-{nummer}-{story}", story, eintrag["runde"] + delta, von, nach, kern.jetzt_iso()))
            lage = backlog.abnahme_lage(db, eintrag)
        return eintrag, lage

    def test_ergebnis_nennt_den_gemessenen_commit_auch_nach_einarbeitung(self):
        story = self.bis_geprueft("Prüfzelle")
        eintrag, lage = self.gebunden_mit_stand(story, [("alt", "neu1", 0), ("neu1", "neu2", 0)])
        with kern.lesen() as db:
            (zeile,), _ = backlog._schritt_belege(db, eintrag, lage["schritt"], None)
        self.assertEqual((zeile["produkt"], zeile["commit_hash"]), ("probe", "alt"))
        self.assertIn("Hauptzweig eingearbeitet", zeile["notiz"])

    def test_luecke_in_der_kette_und_fremde_runde(self):
        """Fälle 30, 31: ohne lückenlose Kette dieser Runde zählt der Schritt nicht."""
        for kette in ([], [("neu1", "neu2", 0)], [("alt", "neu1", 0), ("neu1", "neu2", 1)]):
            with self.subTest(kette=kette):
                story = self.bis_geprueft("Prüfzelle")
                eintrag, lage = self.gebunden_mit_stand(story, kette)
                with kern.lesen() as db:
                    with self.assertRaises(kern.Verweigert):
                        backlog._schritt_belege(db, eintrag, lage["schritt"], None)

    def test_bindung_muss_ganz_passen(self):
        """Fälle 20, 39, B8 und S7: Person, fehlende Bindung (Bestand), nachgetragene Stufe, Vermerk ohne Arbeitsbaum. D-n ersetzt nichts."""
        for aendern in ("UPDATE schritt_bindungen SET person = 'a1-po' WHERE story = ?",
                        "DELETE FROM schritt_bindungen WHERE story = ?",
                        "UPDATE kriterien SET stufe = 'soll' WHERE eintrag = ?",
                        """UPDATE schritt_bindungen SET ohne_arbeitsbaum = 0, stand = '{"probe": "alt"}' WHERE story = ?"""):
            with self.subTest(aendern=aendern):
                story = self.bis_geprueft("Prüfzelle")
                with kern.transaktion() as db:
                    db.execute(aendern, (story,))
                self.nein(self.abnehmen(story), "messung_messakteur_fehlt")
                self.nein(self.abnehmen(story, messungen={"s1": {"entscheidung": self.beschluss(story)}}), "messung_messakteur_fehlt")
                self.assertEqual(self.ergebnisse(story), [])

    # --- k1 (d): Bestand, Weg zurueckgeben bis zur Abnahme, je Rolle ------------------------------------------------------------------------------------

    def bis_stand(self, story, status, misst, stufe):
        angabe = {"messungen": {"s1": {"status": "erfuellt", "beleg": "ML-1"}}} if stufe in ("soll", "kann") else {}
        fence = self.story_gezogen("a1-autor-1", story)[1]
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["beleg.txt"], **(angabe if misst == "T-UT" else {})))
        if status == "in_arbeit":
            return
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story, **(angabe if misst == "T-AM" else {})))
        if status == "geprueft_team":
            return
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story, **(angabe if misst == "Prüfzelle" else {})))

    def zurueck(self, story):
        with self.als("a1-po"):
            self.ok(backlog.zurueckgeben(story, "Bestand ohne Bindung", ursache="infrastruktur"))

    def bestand_bis_abnahme(self, misst, stufe, status, grenze=False):
        story = self.story_messakteur(misst, stufe)
        if grenze:
            with kern.transaktion() as db:
                db.execute("UPDATE eintraege SET runde = ? WHERE id = ?", (backlog.MAX_RUNDEN, story))
        self.bis_stand(story, status, misst, stufe)
        with kern.transaktion() as db:  # Bestand: Schritt aus der Zeit vor S-445
            db.execute("DELETE FROM schritt_bindungen WHERE story = ?", (story,))
        if status == "geprueft_aussen":
            self.nein(self.abnehmen(story), "messung_messakteur_fehlt")
        self.zurueck(story)
        if grenze:
            with self.als("a1-autor-1"):
                self.nein(backlog.ziehen(story), "angehalten")
            fortsetzungen_verbrauchen(story)
            beschluss = self.beschluss(story, "a1-po", "team")  # Fall 43: die eigene, nach der Rückgabe gebuchte Entscheidung des T-PO
            with self.als("a1-po"):
                self.nein(backlog.fortsetzen(story, beschluss), "grenze_fortsetzen")
            with self.als(None):
                self.ok(backlog.fortsetzen_mensch("gruender", story, "neu messen"))
        self.bis_stand(story, "geprueft_aussen", misst, stufe)
        self.ok(self.abnehmen(story))
        (e,) = self.ergebnisse(story)
        self.assertEqual((e["status"], e["quelle"]), ("erfuellt", "messung"))
        self.assertNotEqual(e["von"], "a1-po")

    def test_bestand_t_ut(self):
        for stufe in ("muss", "soll", "kann", ""):
            for status in ("in_arbeit", "geprueft_team", "geprueft_aussen"):
                with self.subTest(stufe=stufe, status=status):
                    self.bestand_bis_abnahme("T-UT", stufe, status)

    def test_bestand_t_am(self):
        for stufe in ("muss", "soll", "kann", ""):
            for status in ("in_arbeit", "geprueft_team", "geprueft_aussen"):
                with self.subTest(stufe=stufe, status=status):
                    self.bestand_bis_abnahme("T-AM", stufe, status)

    def test_bestand_pruefzelle(self):
        for stufe in ("muss", "soll", "kann", ""):
            for status in ("in_arbeit", "geprueft_team", "geprueft_aussen"):
                with self.subTest(stufe=stufe, status=status):
                    self.bestand_bis_abnahme("Prüfzelle", stufe, status)

    def test_bestand_an_der_rundengrenze(self):
        for misst in self.ROLLEN:
            with self.subTest(misst=misst):
                self.bestand_bis_abnahme(misst, "muss", "geprueft_aussen", grenze=True)

    # --- k1 (d): nicht_erfuellt bleibt, bis es abgelöst ist; Gründer und Sparring über den echten Menschweg ---------------------------------------------

    def mensch(self, story, status):
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", story, "s1", status, "Wort im Terminal"))

    def alt_zeile(self, story, status, von="unternehmensarchitekt", runde=None):
        with kern.transaktion() as db:
            kennung = ergebnisse.ergebnis_schreiben(db, story, "s1", status, "messung", "alt", von)["id"]
            db.execute("UPDATE kriterium_ergebnisse SET runde = ? WHERE id = ?", (runde, kennung))

    def feature_tor(self, story):
        with kern.lesen() as db:
            backlog._feature_ergebnisse_tor(db, db.execute("SELECT parent FROM eintraege WHERE id = ?", (story,)).fetchone()[0])

    def feature_tor_haelt(self, story):
        """Das Feature-Tor verweigert, und zwar wegen s1 dieser Story."""
        with self.assertRaises(kern.Verweigert) as fall:
            self.feature_tor(story)
        self.assertEqual(fall.exception.grund, "kriterium_nicht_erfuellt")
        self.assertIn(f"{story}:s1", fall.exception.daten["kriterien"])

    def test_mensch_nicht_erfuellt_sperrt_trotz_schritt(self):
        story = self.bis_geprueft("Prüfzelle")
        self.mensch(story, "nicht_erfuellt")
        self.nein(self.abnehmen(story), "kriterium_nicht_erfuellt")
        self.alt_zeile(story, "erfuellt", von="qs-pruefer-1", runde=99)  # eine jüngere Zeile eines anderen löst es nicht ab
        self.nein(self.abnehmen(story), "kriterium_nicht_erfuellt")
        with self.assertRaises(kern.Verweigert):
            self.feature_tor(story)
        self.mensch(story, "erfuellt")
        self.ok(self.abnehmen(story))
        self.feature_tor(story)

    def test_mensch_erfuellt_zaehlt_ohne_schritt(self):
        story = self.bis_geprueft("Prüfzelle")
        with kern.transaktion() as db:
            db.execute("DELETE FROM schritt_bindungen WHERE story = ?", (story,))
        self.mensch(story, "erfuellt")
        self.ok(self.abnehmen(story))

    def test_mensch_erfuellt_neben_rolle_nicht_erfuellt_braucht_entscheidung(self):
        story = self.bis_soll("nicht_erfuellt")
        self.mensch(story, "erfuellt")
        self.nein(self.abnehmen(story), "kriterium_nicht_erfuellt")
        self.ok(self.abnehmen(story, messungen={"s1": {"entscheidung": self.beschluss(story)}}))

    def test_nicht_erfuellt_ohne_runde_loest_nur_der_mensch_ab(self):
        story = self.bis_geprueft("Prüfzelle")
        self.alt_zeile(story, "nicht_erfuellt")
        self.alt_zeile(story, "erfuellt", runde=99)
        self.nein(self.abnehmen(story), "kriterium_nicht_erfuellt")
        with self.assertRaises(kern.Verweigert):
            self.feature_tor(story)
        self.mensch(story, "erfuellt")
        self.ok(self.abnehmen(story))
        self.feature_tor(story)

    def test_nicht_erfuellt_mit_runde_loest_nur_ein_spaeterer_schritt_ab(self):
        for delta, geht in ((0, False), (-1, True)):
            with self.subTest(delta=delta):
                story = self.bis_geprueft("Prüfzelle")
                with kern.lesen() as db:
                    runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()[0]
                self.alt_zeile(story, "nicht_erfuellt", runde=runde + delta)
                if geht:
                    self.ok(self.abnehmen(story))
                    self.feature_tor(story)
                else:
                    self.nein(self.abnehmen(story), "kriterium_nicht_erfuellt")

    # --- Vorlesen an 75adc61 (N-5795, N-5797) und BF-349 ------------------------------------------------------------------------------------------------------------

    def vor_schritt(self, misst, stufe):
        """Die Story steht unmittelbar vor dem Schritt von `misst`. Liefert (story, aufruf(messungen))."""
        with kern.lesen() as db:
            gehalten = [z["id"] for z in db.execute("SELECT id FROM eintraege WHERE claim_agent = 'a1-autor-1' AND status = 'gezogen' AND bericht_fertig = 0")]
        for alt in gehalten:  # S-458 k1 (b): ein offener Claim je T-UT; den aus dem Fall davor gibt er zurück
            with self.als("a1-autor-1"):
                self.ok(backlog.zurueckgeben(alt, "Fall zu Ende"))
        story = self.story_messakteur(misst, stufe)
        if misst == "T-UT":
            fence = self.story_gezogen("a1-autor-1", story)[1]
            agent, werkzeug = "a1-autor-1", lambda m: backlog.bericht_abgeben(story, fence, "fertig", ["beleg.txt"], messungen=m)
        else:
            self.story_berichtet(story=story)
            if misst == "T-AM":
                agent, werkzeug = "a1-teamcoach", lambda m: backlog.team_pruefung(story, messungen=m)
            else:
                with self.als("a1-teamcoach"):
                    self.ok(backlog.team_pruefung(story))
                agent, werkzeug = "qs-pruefer-1", lambda m: backlog.aussen_pruefung(story, messungen=m)

        def aufruf(messungen=None):
            with self.als(agent):
                return werkzeug(messungen)
        return story, aufruf

    def bis_zur_abnahme(self, story, misst):
        if misst == "T-UT":
            with self.als("a1-teamcoach"):
                self.ok(backlog.team_pruefung(story))
        if misst != "Prüfzelle":
            with self.als("qs-pruefer-1"):
                self.ok(backlog.aussen_pruefung(story))

    def spur(self, story):
        """Alles, was ein verweigerter Schritt nicht ändern darf."""
        with kern.lesen() as db:
            return (tuple(db.execute("SELECT status, bericht_fertig, runde FROM eintraege WHERE id = ?", (story,)).fetchone()),
                    *(db.execute(f"SELECT COUNT(*) FROM {tabelle} WHERE {spalte} = ?", (story,)).fetchone()[0] for tabelle, spalte in
                      (("berichte", "eintrag"), ("pruefungen", "eintrag"), ("schritt_bindungen", "story"), ("kriterium_ergebnisse", "eintrag"))))

    def verweigert_ohne_spur(self, story, aufruf, grund, messungen=None):
        vorher = self.spur(story)
        self.nein(aufruf(messungen), grund)
        self.assertEqual(self.spur(story), vorher)

    def test_soll_und_kann_je_rolle(self):
        """Fälle 3 bis 5: ohne Angabe nichts; nicht_erfuellt nur mit eigener, bekannter D-n."""
        for misst in self.ROLLEN:
            for stufe in ("soll", "kann"):
                with self.subTest(misst=misst, stufe=stufe):
                    story, aufruf = self.vor_schritt(misst, stufe)
                    self.verweigert_ohne_spur(story, aufruf, "messung_fehlt")
                    self.ok(aufruf({"s1": {"status": "nicht_erfuellt", "beleg": "ML-1"}}))
                    self.bis_zur_abnahme(story, misst)
                    for messungen, grund in ((None, "kriterium_nicht_erfuellt"), ({"s1": {"entscheidung": "D-999"}}, "entscheidung_unbekannt"),
                                             ({"s1": {"entscheidung": self.beschluss("S-999")}}, "entscheidung_fremd")):
                        self.nein(self.abnehmen(story, messungen=messungen), grund)
                    self.assertEqual(self.ergebnisse(story), [])
                    d = self.beschluss(story)
                    self.ok(self.abnehmen(story, messungen={"s1": {"entscheidung": d}}))
                    (e,) = self.ergebnisse(story)
                    self.assertEqual((e["status"], e["bezug"], e["beleg"][0]), ("nicht_erfuellt", d, "R" if misst == "T-UT" else "P"))
                    self.assertIn("ML-1", e["notiz"])

    def test_soll_erfuellt_je_rolle_ohne_entscheidung(self):
        """Fälle 2 und 5: Bei erfuellt gibt es keine Entscheidung; Wert, Beleg und Fassung kommen aus der Bindung."""
        for misst in self.ROLLEN:
            with self.subTest(misst=misst):
                story, aufruf = self.vor_schritt(misst, "soll")
                self.ok(aufruf({"s1": {"status": "erfuellt", "wert": "7", "beleg": "ML-7"}}))
                self.bis_zur_abnahme(story, misst)
                self.nein(self.abnehmen(story, messungen={"s1": {"entscheidung": self.beschluss(story)}}), "messung_nicht_offen")
                self.ok(self.abnehmen(story))
                (e,) = self.ergebnisse(story)
                self.assertEqual((e["status"], e["wert"], e["version"], e["bezug"]), ("erfuellt", "7", 1, ""))
                self.assertIn("ML-7", e["notiz"])

    def test_muss_nicht_erfuellt_je_rolle_ohne_spur(self):
        """Fall 6: weder Schritt noch Bindung."""
        for misst in self.ROLLEN:
            for stufe in ("muss", ""):
                with self.subTest(misst=misst, stufe=stufe):
                    story, aufruf = self.vor_schritt(misst, stufe)
                    self.verweigert_ohne_spur(story, aufruf, "kriterium_nicht_erfuellt", {"s1": {"status": "nicht_erfuellt", "beleg": "ML-1"}})

    def neue_fassung(self, story, **felder):
        """Wie ein angewandter Antrag: die nächste Fassung, in derselben Sekunde wie die vorige."""
        with kern.transaktion() as db:
            zeile = dict(db.execute("SELECT * FROM kriterien WHERE eintrag = ? AND schluessel = 's1' ORDER BY version DESC LIMIT 1", (story,)).fetchone())
            zeile.update(felder, version=zeile["version"] + 1)
            db.execute(f"INSERT INTO kriterien ({', '.join(zeile)}) VALUES ({', '.join('?' * len(zeile))})", tuple(zeile.values()))

    def test_neue_fassung_in_derselben_sekunde_je_stufe(self):
        """Fälle 21 und 23: auch wortgleich oder nur mit anderer Stufe."""
        for misst in self.ROLLEN:
            for stufe in (None, "muss", "soll", "kann"):
                with self.subTest(misst=misst, stufe=stufe):
                    story = self.bis_geprueft(misst)
                    self.neue_fassung(story, **({} if stufe is None else {"stufe": stufe}))
                    antwort = self.nein(self.abnehmen(story), "messung_messakteur_fehlt")
                    self.assertEqual(antwort["daten"]["mangel"], "fassung")
                    self.assertEqual(self.ergebnisse(story), [])

    def test_misst_weg_und_zurueck(self):
        """Fall 25: Nach einem Wechsel von `misst` zählt der alte Schritt nie, auch nicht nach dem Weg zurück."""
        for misst, anderer in (("T-UT", "T-AM"), ("T-AM", "Prüfzelle"), ("Prüfzelle", "T-UT")):
            with self.subTest(misst=misst):
                story = self.bis_geprueft(misst)
                self.neue_fassung(story, misst=anderer)
                self.nein(self.abnehmen(story), "messung_messakteur_fehlt")
                self.neue_fassung(story, misst=misst)
                self.nein(self.abnehmen(story), "messung_messakteur_fehlt")
                self.assertEqual(self.ergebnisse(story), [])

    def test_erfuellt_von_architekt_oder_stab_ersetzt_keine_bindung(self):
        """Fall 34."""
        for misst in self.ROLLEN:
            for von in ("unternehmensarchitekt", "stabs-agent"):
                with self.subTest(misst=misst, von=von):
                    story = self.bis_geprueft(misst)
                    with kern.transaktion() as db:
                        db.execute("DELETE FROM schritt_bindungen WHERE story = ?", (story,))
                    self.alt_zeile(story, "erfuellt", von=von, runde=99)
                    self.nein(self.abnehmen(story), "messung_messakteur_fehlt")

    def test_architekt_und_stab_gehen_keinen_schritt(self):
        """Fall 36, k1 (c)."""
        for misst in self.ROLLEN:
            story, aufruf = self.vor_schritt(misst, "")
            for agent in ("unternehmensarchitekt", "stabs-agent"):
                with self.subTest(misst=misst, agent=agent):
                    vorher = self.spur(story)
                    with self.als(agent):
                        for antwort in (backlog.team_pruefung(story), backlog.aussen_pruefung(story), backlog.abnehmen(story),
                                        backlog.bericht_abgeben(story, 1, "fertig", ["beleg.txt"])):
                            self.nein(antwort)
                    self.assertEqual(self.spur(story), vorher)

    def test_spaeteres_erfuellt_desselben_urhebers_loest_nicht_ab(self):
        """H1 (D-395): ohne späteren Schritt einer Rolle bleibt nicht_erfuellt, in derselben und in einer späteren Runde."""
        for delta in (0, 1):
            with self.subTest(delta=delta):
                story = self.bis_geprueft("Prüfzelle")
                with kern.lesen() as db:
                    runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()[0]
                self.alt_zeile(story, "nicht_erfuellt", runde=runde)
                self.alt_zeile(story, "erfuellt", runde=runde + delta)
                self.nein(self.abnehmen(story), "kriterium_nicht_erfuellt")
                with self.assertRaises(kern.Verweigert):
                    self.feature_tor(story)
                with kern.lesen() as db:  # H6: Die Anzeige sagt dasselbe wie die Tore
                    self.assertEqual(backlog.ergebnisse_mit_sperre(db, story)["s1"]["status"], "nicht_erfuellt")
                    self.assertEqual(ergebnisse.ergebnisse_aktuell(db, story)["s1"]["status"], "erfuellt")

    def messschritt(self, story, zweck):
        """Ein offener Außenschritt am Kriterium s1. Die Spalte `kriterium` setzt sonst nur die Plattform (Messung der Planung), hier über die Datenbank."""
        with self.als("a1-po"):
            kennung = self.ok(aussen.aussenschritt_anlegen("review", story, zweck, "Urteil zu s1", "", wirkung="keine"))["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET kriterium = ? WHERE id = ?", (f"{story}:s1", kennung))
        return kennung

    def test_stab_sitzung_zaehlt_nie_als_gruender(self):
        """BF-349, H3; AS-330, B1: Die Zeile entsteht auf dem echten Weg über `aussen.abschliessen_mensch`, aus der Stab-Sitzung und aus dem eigenen Terminal."""
        story = self.bis_geprueft("Prüfzelle")
        self.mensch(story, "nicht_erfuellt")
        schritt = self.messschritt(story, "s1 in der Stab-Sitzung ansehen")
        sid = test_stab_sitzung.SitzungTest._sitzung(self, "stabs-agent")
        with test_stab_sitzung.SitzungTest.drin(self, "stabs-agent", sid):
            self.ok(aussen.abschliessen_mensch("gruender", schritt, notiz="erfüllt", status="erfuellt"))
        zeile = self.ergebnisse(story)[-1]
        self.assertEqual((zeile["quelle"], zeile["bezug"], zeile["status"], zeile["von"]), ("aussenschritt", schritt, "erfuellt", "stabs-agent"))
        self.nein(self.abnehmen(story), "kriterium_nicht_erfuellt")
        self.feature_tor_haelt(story)
        # Gegenfall: Aus dem eigenen Terminal ist es das Ergebnis des Gründers und löst sein nicht_erfuellt ab
        schritt = self.messschritt(story, "s1 im eigenen Terminal ansehen")
        with self.als(None):
            self.ok(aussen.abschliessen_mensch("gruender", schritt, notiz="erfüllt", status="erfuellt"))
        zeile = self.ergebnisse(story)[-1]
        self.assertEqual((zeile["quelle"], zeile["bezug"], zeile["status"], zeile["von"]), ("aussenschritt", schritt, "erfuellt", "mensch:gruender"))
        self.feature_tor(story)
        self.ok(self.abnehmen(story))

    def test_nicht_erfuellt_aus_aussenschritt_und_zaehlung_haelt(self):
        """k1 (d); AS-330, B2: Je Quelle hält ein nicht_erfuellt trotz eines danach gegangenen Schritts und eines jüngeren erfuellt derselben Runde.
        Die Abnahme der Story nennt bei der Zählung ihren eigenen Grund (`backlog._ergebnisse_tor`)."""
        for quelle, von, grund in (("aussenschritt", "unternehmensarchitekt", "kriterium_nicht_erfuellt"), ("zaehlung", "takt", "zaehlung_nicht_erfuellt")):
            with self.subTest(quelle=quelle):
                story, aufruf = self.vor_schritt("Prüfzelle", "muss")
                with kern.transaktion() as db:
                    ergebnisse.ergebnis_schreiben(db, story, "s1", "nicht_erfuellt", quelle, "x", von)
                self.ok(aufruf())
                with kern.transaktion() as db:
                    ergebnisse.ergebnis_schreiben(db, story, "s1", "erfuellt", quelle, "y", von)
                    self.assertEqual(ergebnisse.ergebnisse_aktuell(db, story)["s1"]["status"], "erfuellt")
                self.assertEqual(len({e["runde"] for e in self.ergebnisse(story)}), 1)
                self.assertEqual([(k["status"], k["quelle"]) for k in self.lage(story)["ergebnisse"]], [("nicht_erfuellt", quelle)])
                vorher = self.spur(story)
                self.nein(self.abnehmen(story), grund)
                self.assertEqual(self.spur(story), vorher)
                self.feature_tor_haelt(story)

    def test_mensch_nicht_erfuellt_bei_soll_hilft_keine_entscheidung(self):
        """BF-349, H8: bleibt streng."""
        story = self.bis_soll("erfuellt")
        self.mensch(story, "nicht_erfuellt")
        vorher = self.spur(story)
        self.nein(self.abnehmen(story), "kriterium_nicht_erfuellt")
        self.nein(self.abnehmen(story, messungen={"s1": {"entscheidung": self.beschluss(story)}}))
        self.assertEqual(self.spur(story), vorher)

    def test_gezaehltes_nicht_erfuellt_haelt_auch_wenn_aussen_gemessen_wird(self):
        """BF-349, H4: Kein erfuellt aus messung oder aussenschritt löst die Zählung ab."""
        for misst in ("Architekt", "Gruender"):
            with self.subTest(misst=misst):
                story = self.gesperrt([("s1", "Fehler gezählt", "zahl", {"messung": ZAEHLEN, "misst": "T-PO"})])
                with kern.transaktion() as db:
                    db.execute("UPDATE kriterien SET misst = ? WHERE eintrag = ?", (misst, story))
                    runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()[0]
                    db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, 'probe', 'neu', 'R-0', ?)",
                               (story, runde, kern.jetzt_iso()))
                    ergebnisse.ergebnis_schreiben(db, story, "s1", "nicht_erfuellt", "zaehlung", "PR-1", "takt", produkt="probe", commit_hash="neu")
                for quelle in ("messung", "aussenschritt"):
                    with kern.transaktion() as db:
                        ergebnisse.ergebnis_schreiben(db, story, "s1", "erfuellt", quelle, "x", "unternehmensarchitekt")
                    lage = self.lage(story)
                    self.assertEqual([(k["status"], k["quelle"]) for k in lage["ergebnisse"]], [("nicht_erfuellt", "zaehlung")])
                    self.assertEqual(lage["aussen"], [])
                    with self.assertRaises(kern.Verweigert):
                        self.feature_tor(story)
                with kern.transaktion() as db:  # BF-350: nur am berichteten Stand; die Zählung eines anderen Stands hält nicht an
                    db.execute("UPDATE berichtsstaende SET commit_hash = 'anderer' WHERE story = ?", (story,))
                self.assertEqual([(k["status"], k["quelle"]) for k in self.lage(story)["ergebnisse"]], [("erfuellt", "aussenschritt")])
                self.feature_tor(story)

    # --- FR-261, 2: je Weg verweigert ein Werkzeug außerhalb ------------------------------------------------------------------------------------------------------

    def test_werkzeug_ausserhalb_bericht_abgeben(self):
        story, fence = self.story_gezogen("a1-autor-1", self.story_messakteur("T-UT"))
        self.ohne_werkzeug("T-UT")
        vorher = self.spur(story)
        with self.als("a1-autor-1"):
            self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["beleg.txt"]), "messwerkzeug_ausserhalb")
        self.assertEqual(self.spur(story), vorher)  # weder Bericht noch Bindung, Status gleich

    def test_werkzeug_ausserhalb_team_pruefung(self):
        story = self.story_messakteur("T-AM")
        self.story_berichtet(story=story)
        self.ohne_werkzeug("T-AM")
        vorher = self.spur(story)
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "messwerkzeug_ausserhalb")
        self.assertEqual(self.spur(story), vorher)

    def test_werkzeug_ausserhalb_aussen_pruefung(self):
        story = self.story_messakteur("Prüfzelle")
        self.story_berichtet(story=story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        self.ohne_werkzeug("Prüfzelle")
        vorher = self.spur(story)
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(story), "messwerkzeug_ausserhalb")
        self.assertEqual(self.spur(story), vorher)

    def test_werkzeug_ausserhalb_abnahme_nach_dem_schritt_der_rolle(self):
        for misst in self.ROLLEN:
            with self.subTest(misst=misst):
                modell = kern.modell_pfad().read_text(encoding="utf-8")
                story = self.bis_geprueft(misst)
                self.ohne_werkzeug(misst)
                self.nein(self.abnehmen(story), "messwerkzeug_ausserhalb")
                self.assertEqual(self.ergebnisse(story), [])
                kern.modell_pfad().write_text(modell, encoding="utf-8")

    def test_werkzeug_ausserhalb_abnahme_der_story_durch_den_t_po(self):
        story = self.story_messakteur("T-PO")
        self.bis_aussen(story)
        self.ohne_werkzeug("T-PO")
        self.nein(self.abnehmen(story, notiz="s1 gemessen", messungen={"s1": {"status": "erfuellt", "beleg": "B-1"}}), "messwerkzeug_ausserhalb")
        self.assertEqual(self.ergebnisse(story), [])

    def test_werkzeug_ausserhalb_abnahme_am_feature(self):
        story = self.bis_geprueft("Prüfzelle")
        self.ok(self.abnehmen(story))
        with kern.transaktion() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (story,)).fetchone()[0]
            db.execute("UPDATE kriterien SET misst = 'T-PO', pruefart = 'urteil', messung = '' WHERE eintrag = ?", (feature,))
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE parent = ? AND id != ?", (feature, story))
            schluessel = [z[0] for z in db.execute("SELECT DISTINCT schluessel FROM kriterien WHERE eintrag = ?", (feature,))]
        self.ohne_werkzeug("T-PO")
        with self.als("einheit-a-po"):
            self.nein(backlog.abnehmen(feature, messungen={s: {"status": "erfuellt", "beleg": "x"} for s in schluessel}), "messwerkzeug_ausserhalb")
        self.assertEqual(self.ergebnisse(feature), [])

    def test_soll_nicht_erfuellt_nur_mit_entscheidung(self):
        story = self.bis_soll("nicht_erfuellt")
        self.assertEqual([k["status"] for k in self.lage(story)["schritt"]], ["nicht_erfuellt"])
        self.nein(self.abnehmen(story), "kriterium_nicht_erfuellt")
        d = self.beschluss(story)
        self.nein(self.abnehmen(story, messungen={"s1": {"status": "nicht_erfuellt", "beleg": "x", "entscheidung": d}}), "kriterium_nicht_erfuellt")
        self.ok(self.abnehmen(story, messungen={"s1": {"entscheidung": d}}))
        letztes = self.ergebnisse(story)[-1]
        self.assertEqual((letztes["status"], letztes["von"], letztes["bezug"]), ("nicht_erfuellt", "qs-pruefer-1", d))

    def test_soll_erfuellt_wie_festgehalten(self):
        story = self.bis_soll("erfuellt")
        self.ok(self.abnehmen(story))
        self.assertEqual([(e["status"], e["von"]) for e in self.ergebnisse(story)], [("erfuellt", "qs-pruefer-1")])

    def test_soll_im_bestand_ohne_bindung_wird_verweigert(self):
        story = self.bis_soll("erfuellt")
        with kern.transaktion() as db:  # Bestand: vor S-445 geprüft
            db.execute("DELETE FROM schritt_bindungen WHERE story = ?", (story,))
        self.nein(self.abnehmen(story), "messung_messakteur_fehlt")
        self.assertEqual(self.ergebnisse(story), [])

    def test_muss_nicht_erfuellt_heisst_zurueckgeben(self):
        story = self.story_messakteur("Prüfzelle")
        self.story_berichtet(story=story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(story, messungen={"s1": {"status": "nicht_erfuellt", "beleg": "ML-1"}}), "kriterium_nicht_erfuellt")
        self.assertEqual(self.ergebnisse(story), [])

    def test_abnahme_am_feature_nimmt_keine_messung_eines_anderen(self):
        story = self.bis_geprueft("Prüfzelle")
        self.ok(self.abnehmen(story))
        with kern.transaktion() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (story,)).fetchone()[0]
            db.execute("UPDATE kriterien SET misst = 'Prüfzelle', pruefart = 'urteil', messung = '' WHERE eintrag = ?", (feature,))
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE parent = ? AND id != ?", (feature, story))
            schluessel = db.execute("SELECT schluessel FROM kriterien WHERE eintrag = ?", (feature,)).fetchone()[0]
        with self.als("einheit-a-po"):
            self.nein(backlog.abnehmen(feature, messungen={schluessel: {"status": "erfuellt", "beleg": "x"}}), "messung_nicht_offen")
        self.assertEqual(self.ergebnisse(feature), [])


# --- S-445 (k1 a): Zählung und Rückfall nicht_gezaehlt -----------------------------------------------------------------------------------------------------------

class SchrittRest(Hilfe):
    """Weitere Fälle aus `s445-testliste.md` (AS-329). Die Hilfen stammen aus `MessakteurImEigenenSchritt`, dessen Tests laufen hier nicht noch einmal."""
    ROLLEN = MessakteurImEigenenSchritt.ROLLEN
    story_messakteur = MessakteurImEigenenSchritt.story_messakteur
    bis_geprueft = MessakteurImEigenenSchritt.bis_geprueft
    beschluss = MessakteurImEigenenSchritt.beschluss
    vor_schritt = MessakteurImEigenenSchritt.vor_schritt
    bis_zur_abnahme = MessakteurImEigenenSchritt.bis_zur_abnahme
    spur = MessakteurImEigenenSchritt.spur
    verweigert_ohne_spur = MessakteurImEigenenSchritt.verweigert_ohne_spur
    neue_fassung = MessakteurImEigenenSchritt.neue_fassung
    alt_zeile = MessakteurImEigenenSchritt.alt_zeile
    feature_tor = MessakteurImEigenenSchritt.feature_tor
    zurueck = MessakteurImEigenenSchritt.zurueck

    def mensch(self, story, status, wer="gruender"):
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch(wer, story, "s1", status, "Wort im Terminal"))

    def mangel(self, story, erwartet, **rest):
        self.assertEqual(self.nein(self.abnehmen(story, **rest), "messung_messakteur_fehlt")["daten"]["mangel"], erwartet)

    def test_scheitert_der_nachweis_bleibt_nichts(self):
        """Fall 9: Scheitert der Aufruf nach dem Schreiben, ist weder Schritt noch Bindung noch Ergebnis da."""
        kaputt = mock.patch.object(kern, "nachweis", side_effect=kern.Verweigert("platte_voll"))
        for misst in self.ROLLEN:
            with self.subTest(misst=misst):
                story, aufruf = self.vor_schritt(misst, "")
                with kaputt:
                    self.verweigert_ohne_spur(story, aufruf, "platte_voll")
                self.ok(aufruf())
                self.bis_zur_abnahme(story, misst)
                vorher = self.spur(story)
                with kaputt:
                    self.nein(self.abnehmen(story), "platte_voll")
                self.assertEqual(self.spur(story), vorher)

    def test_schritt_an_der_neuen_fassung_in_derselben_sekunde_zaehlt(self):
        """Fall 22 (gewollt)."""
        for misst in self.ROLLEN:
            with self.subTest(misst=misst):
                story, aufruf = self.vor_schritt(misst, "")
                self.neue_fassung(story)
                self.ok(aufruf())
                self.bis_zur_abnahme(story, misst)
                self.ok(self.abnehmen(story))
                self.assertEqual([e["version"] for e in self.ergebnisse(story)], [2])

    def test_wechsel_auf_t_po_oder_aussen_macht_die_bindung_wirkungslos(self):
        """Fall 26."""
        for misst in self.ROLLEN:
            for neu, feld in (("T-PO", "offen"), ("Architekt", "aussen"), ("Gruender", "aussen")):
                with self.subTest(misst=misst, neu=neu):
                    story = self.bis_geprueft(misst)
                    self.neue_fassung(story, misst=neu)
                    lage = self.lage(story)
                    self.assertEqual(lage["schritt"], [])
                    self.assertEqual(len(lage[feld]), 1)
                    antwort = self.abnehmen(story)
                    if neu == "T-PO":
                        self.nein(antwort, "messung_fehlt")
                    else:  # wie bei jedem Kriterium von außen: Die Abnahme legt den Außenschritt an, das Ergebnis kommt von dort
                        self.ok(antwort)
                    self.assertEqual(self.ergebnisse(story), [])  # nichts aus der alten Bindung

    def test_neue_runde_nimmt_nur_den_neuen_berichtenden(self):
        """Fall 27: Die Werte von A erscheinen nirgends."""
        for stand in ("erfuellt", "nicht_erfuellt"):
            with self.subTest(stand=stand):
                story, aufruf = self.vor_schritt("T-UT", "soll")
                self.ok(aufruf({"s1": {"status": stand, "wert": "alt-A", "beleg": "ML-A"}}))
                self.zurueck(story)
                fence = self.story_gezogen("a1-autor-2", story)[1]
                with self.als("a1-autor-2"):
                    self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["beleg.txt"]), "messung_fehlt")
                    self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["beleg.txt"], messungen={"s1": {"status": "erfuellt", "beleg": "ML-B"}}))
                self.bis_zur_abnahme(story, "T-UT")
                self.ok(self.abnehmen(story))
                (e,) = self.ergebnisse(story)
                self.assertEqual((e["status"], e["wert"], e["von"], e["bezug"]), ("erfuellt", "", "a1-autor-2", ""))
                self.assertNotIn("ML-A", e["notiz"])

    def test_nicht_erfuellt_an_alter_fassung_wird_nie_durchgelassen(self):
        """Fall 35, auch mit D-n."""
        for misst in self.ROLLEN:
            with self.subTest(misst=misst):
                story, aufruf = self.vor_schritt(misst, "soll")
                self.ok(aufruf({"s1": {"status": "nicht_erfuellt", "beleg": "ML-1"}}))
                self.bis_zur_abnahme(story, misst)
                self.neue_fassung(story)
                self.mangel(story, "fassung", messungen={"s1": {"entscheidung": self.beschluss(story)}})
                self.assertEqual(self.ergebnisse(story), [])

    def test_bindung_nur_einmal(self):
        """Fall 37: Eine zweite Bindung zu Schritt und Schlüssel scheitert am Schlüssel, die erste bleibt."""
        story = self.bis_geprueft("Prüfzelle")

        def bindungen():
            with kern.lesen() as db:
                return [tuple(z) for z in db.execute("SELECT * FROM schritt_bindungen WHERE story = ?", (story,))]
        vorher = bindungen()
        with self.assertRaises(sqlite3.IntegrityError):
            with kern.transaktion() as db:
                db.execute("INSERT INTO schritt_bindungen SELECT * FROM schritt_bindungen WHERE story = ?", (story,))
        self.assertEqual(bindungen(), vorher)

    def test_ohne_werkzeugzeile_weder_schritt_noch_abnahme(self):
        """Fall 38: Die Zeile in `platforms.messakteure` fehlt ganz."""
        def ohne_zeile(wer):
            modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
            modell["platforms"]["messakteure"] = [z for z in modell["platforms"]["messakteure"] if z["wer"] != wer]
            kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")
        for misst in self.ROLLEN:
            with self.subTest(misst=misst):
                story, aufruf = self.vor_schritt(misst, "")
                original = kern.modell_pfad().read_text(encoding="utf-8")
                ohne_zeile(misst)
                self.verweigert_ohne_spur(story, aufruf, "messwerkzeug_ausserhalb")
                kern.modell_pfad().write_text(original, encoding="utf-8")
                self.ok(aufruf())
                self.bis_zur_abnahme(story, misst)
                ohne_zeile(misst)
                self.nein(self.abnehmen(story), "messwerkzeug_ausserhalb")
                kern.modell_pfad().write_text(original, encoding="utf-8")

    def test_bindung_einer_anderen_story_oder_rolle_zaehlt_nicht(self):
        """Fälle 20, S5: Story oder `misst` der Bindung passen nicht."""
        for misst in self.ROLLEN:
            for spalte, wert in (("story", "S-999"), ("misst", "T-PO"), ("person", "a1-po")):
                with self.subTest(misst=misst, spalte=spalte):
                    story = self.bis_geprueft(misst)
                    with kern.transaktion() as db:
                        db.execute(f"UPDATE schritt_bindungen SET {spalte} = ? WHERE story = ?", (wert, story))
                    self.mangel(story, "person")

    def test_gruender_und_sparring_erfuellt_je_rolle(self):
        """Fall 32: ohne Schritt der Rolle."""
        for misst in self.ROLLEN:
            for wer in ("gruender", "sparring"):
                with self.subTest(misst=misst, wer=wer):
                    story = self.bis_geprueft(misst)
                    with kern.transaktion() as db:
                        db.execute("DELETE FROM schritt_bindungen WHERE story = ?", (story,))
                    self.mensch(story, "erfuellt", wer)
                    self.ok(self.abnehmen(story))

    def test_gruender_und_sparring_nicht_erfuellt_vor_dem_schritt(self):
        """Fälle 33, S1, S2: Ein späterer echter Schritt verdeckt es nicht, auch nicht in der Anzeige und am Feature."""
        for misst in self.ROLLEN:
            for wer in ("gruender", "sparring"):
                with self.subTest(misst=misst, wer=wer):
                    story, aufruf = self.vor_schritt(misst, "")
                    self.mensch(story, "nicht_erfuellt", wer)
                    self.ok(aufruf())
                    self.bis_zur_abnahme(story, misst)
                    self.nein(self.abnehmen(story), "kriterium_nicht_erfuellt")
                    with self.assertRaises(kern.Verweigert):
                        self.feature_tor(story)
                    with kern.lesen() as db:
                        self.assertEqual(backlog.ergebnisse_mit_sperre(db, story)["s1"]["status"], "nicht_erfuellt")

    def test_von_zwei_kriterien_aendert_eines_die_fassung(self):
        story = self.gesperrt([(n, f"Text {n} verständlich", "urteil", {"misst": "Prüfzelle"}) for n in ("s1", "s2")])
        self.bis_aussen(story)
        self.neue_fassung(story)  # nur s1
        daten = self.nein(self.abnehmen(story), "messung_messakteur_fehlt")["daten"]
        self.assertEqual((daten["kriterium"], daten["mangel"]), ("s1", "fassung"))
        self.assertEqual(self.ergebnisse(story), [])

    def neu_messen_bis_abnahme(self, story, misst):
        """Der Weg jeder muss-Verweigerung: zurueckgeben, alle Schritte neu, abnehmen."""
        self.zurueck(story)
        MessakteurImEigenenSchritt.bis_stand(self, story, "geprueft_aussen", misst, "")
        self.ok(self.abnehmen(story))
        self.assertEqual([e["status"] for e in self.ergebnisse(story)], ["erfuellt"])

    def test_weg_nach_jeder_verweigerung_bis_zur_abnahme(self):
        """Fälle 20, 40, 42: auch nach fassung, person, stand und falscher Schritt-Kennung."""
        for misst in self.ROLLEN:
            for mangel in ("fassung", "person", "stand", "keine_bindung"):
                with self.subTest(misst=misst, mangel=mangel):
                    story = self.bis_geprueft(misst)
                    if mangel == "fassung":
                        self.neue_fassung(story)
                    else:
                        setzen = {"person": "person = 'a1-po'", "keine_bindung": f"schritt = 'R-999-{story}'",
                                  "stand": """ohne_arbeitsbaum = 0, stand = '{"probe": "alt"}'"""}[mangel]
                        with kern.transaktion() as db:
                            db.execute(f"UPDATE schritt_bindungen SET {setzen} WHERE story = ?", (story,))
                    self.mangel(story, mangel)
                    self.neu_messen_bis_abnahme(story, misst)

    def test_andere_tore_bleiben_auch_mit_messungen(self):
        """Fall 38: Vier-Augen und Rolle verweigern je Werkzeug auch mit übergebenen `messungen`, ohne Spur."""
        angabe = {"s1": {"status": "erfuellt", "beleg": "ML-1"}}
        for misst, werkzeug in (("T-AM", backlog.team_pruefung), ("Prüfzelle", backlog.aussen_pruefung)):
            with self.subTest(misst=misst):
                story = self.vor_schritt(misst, "soll")[0]
                vorher = self.spur(story)
                with self.als("a1-autor-1"):
                    self.nein(werkzeug(story, messungen=angabe))
                self.assertEqual(self.spur(story), vorher)
        story = self.story_gezogen("a1-autor-1", self.story_messakteur("T-UT", "soll"))
        vorher = self.spur(story[0])
        with self.als("a1-autor-2"):
            self.nein(backlog.bericht_abgeben(story[0], story[1], "fertig", ["beleg.txt"], messungen=angabe))
        self.assertEqual(self.spur(story[0]), vorher)

    def test_zahl_ohne_angabe_fuehrt_keinen_wert(self):
        """Fall 1: auch bei `zahl`; das Ergebnis nennt Fassung, Schritt und Person, der Wert bleibt leer."""
        for misst in self.ROLLEN:
            for stufe in ("muss", ""):
                with self.subTest(misst=misst, stufe=stufe):
                    story = self.gesperrt([("s1", "Fehler gezählt", "zahl", {"misst": misst, **({"stufe": stufe} if stufe else {})})])
                    self.bis_aussen(story)
                    self.ok(self.abnehmen(story))
                    (e,) = self.ergebnisse(story)
                    self.assertEqual((e["status"], e["wert"], e["version"], e["commit_hash"]), ("erfuellt", "", 1, ""))
                    self.assertRegex(e["beleg"], r"^R-" if misst == "T-UT" else r"^P-")
                    self.assertIn("Schritt bestanden", e["notiz"])

    def test_vermerk_ohne_arbeitsbaum_passt_nicht_zu_einem_berichteten_stand(self):
        """S7, Gegenrichtung: gebunden ohne Arbeitsbaum, berichtet ist ein Stand."""
        story = self.bis_geprueft("Prüfzelle")
        with kern.transaktion() as db:
            runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()[0]
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, 'probe', 'neu', 'R-0', ?)",
                       (story, runde, kern.jetzt_iso()))
        self.mangel(story, "stand")

    def test_schritt_022_aus_dem_alten_schema_traegt_nichts_nach(self):
        """Fall 41: Aus dem Schema ohne Tabelle und Spalten, zweimal ausgeführt. Der Bestand bleibt ohne Bindung und ohne Runde."""
        story = self.bis_geprueft("Prüfzelle")
        self.alt_zeile(story, "erfuellt", runde=1)
        with kern.transaktion() as db:
            db.execute("DROP TABLE schritt_bindungen")
            db.execute("ALTER TABLE kriterium_ergebnisse DROP COLUMN runde")
            db.execute("ALTER TABLE bericht_vormerkungen DROP COLUMN schritt")
            for _ in range(2):
                kern._schritt_bindung(db, set())
            self.assertEqual(db.execute("SELECT COUNT(*) FROM schritt_bindungen").fetchone()[0], 0)
            self.assertEqual([z[0] for z in db.execute("SELECT runde FROM kriterium_ergebnisse WHERE eintrag = ?", (story,))], [None])
            self.assertIn("schritt", {z["name"] for z in db.execute("PRAGMA table_info(bericht_vormerkungen)")})
        self.mangel(story, "keine_bindung")

    def test_produkte_muessen_je_produkt_und_story_verbunden_sein(self):
        """Fälle 30, 31: Produkt zusätzlich oder fehlt, eines von zweien passt nicht, Zeile einer anderen Story oder eines anderen Produkts."""
        faelle = (({"probe": "neu", "zwei": "z"}, {"probe": "neu"}, []), ({"probe": "neu"}, {"probe": "neu", "zwei": "z"}, []),
                  ({"probe": "neu", "zwei": "alt-z"}, {"probe": "neu", "zwei": "z"}, []),
                  ({"probe": "alt"}, {"probe": "neu"}, [("S-999", "probe")]), ({"probe": "alt"}, {"probe": "neu"}, [(None, "zwei")]))
        for gebunden, berichtet, zeilen in faelle:
            with self.subTest(gebunden=gebunden, berichtet=berichtet, zeilen=zeilen):
                story = self.bis_geprueft("Prüfzelle")
                with kern.transaktion() as db:
                    runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()[0]
                    db.execute("UPDATE schritt_bindungen SET stand = ?, ohne_arbeitsbaum = 0 WHERE story = ?", (json.dumps(gebunden), story))
                    for produkt, commit in berichtet.items():
                        db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, ?, ?, 'R-0', ?)",
                                   (story, runde, produkt, commit, kern.jetzt_iso()))
                    for andere, produkt in zeilen:
                        db.execute("INSERT INTO einarbeitungen (id, story, runde, produkt, von_commit, nach_commit, main_sha, zeit) "
                                   "VALUES (?, ?, ?, ?, 'alt', 'neu', 'm', ?)", (f"EI-{story}", andere or story, runde, produkt, kern.jetzt_iso()))
                self.mangel(story, "stand")
                self.assertEqual(self.ergebnisse(story), [])

    def test_kette_im_kreis_oder_rueckwaerts(self):
        """Zusatz aus D-390: Ein Kreis hängt nicht und verbindet nichts Fremdes; rückwärts zählt nicht."""
        for kette in ([("neu1", "neu2"), ("neu2", "neu1")], [("neu2", "alt")]):
            with self.subTest(kette=kette):
                story = self.bis_geprueft("Prüfzelle")
                with kern.transaktion() as db:
                    runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()[0]
                    db.execute("""UPDATE schritt_bindungen SET stand = '{"probe": "alt"}', ohne_arbeitsbaum = 0 WHERE story = ?""", (story,))
                    db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, 'probe', 'neu2', 'R-0', ?)",
                               (story, runde, kern.jetzt_iso()))
                    for nummer, (von, nach) in enumerate(kette):
                        db.execute("INSERT INTO einarbeitungen (id, story, runde, produkt, von_commit, nach_commit, main_sha, zeit) "
                                   "VALUES (?, ?, ?, 'probe', ?, ?, 'm', ?)", (f"EI-{nummer}-{story}", story, runde, von, nach, kern.jetzt_iso()))
                self.mangel(story, "stand")


# --- S-445: Stand und Einarbeitung mit echten git-Repos (Fälle 17, 28 bis 30, S8) -----------------------------------------------------------------------------

class SchrittNachEinarbeitung(Hilfe, EinarbeitenTest):
    story_messakteur = MessakteurImEigenenSchritt.story_messakteur

    def setUp(self):
        super().setUp()  # `EinarbeitenTest.setUp` legt das Produkt an

    def berichtet_am_kopf(self, misst):
        story = self.story_messakteur(misst)
        ordner = self.berichten(story, {f"a-{story}.txt": "A\n"})  # je Story neu: Die abgenommene davor steht schon auf main
        return story, ordner, self.kopf(ordner)

    def bindung(self, story):
        with kern.lesen() as db:
            (z,) = db.execute("SELECT stand FROM schritt_bindungen WHERE story = ?", (story,)).fetchall()
        return json.loads(z["stand"])

    def test_eine_und_zwei_einarbeitungen_des_takts(self):
        """Fälle 17, 28: T-UT misst vor der Einarbeitung. Das Ergebnis nennt den gemessenen Commit mit der Notiz zum Takt."""
        for anzahl in (1, 2):
            with self.subTest(anzahl=anzahl):
                story, ordner, gemessen = self.berichtet_am_kopf("T-UT")
                self.assertEqual(self.bindung(story), {PRODUKT: gemessen})
                for nummer in range(anzahl):
                    self.main_weiter({f"weiter-{anzahl}-{nummer}.txt": "weiter\n"})
                    self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
                self.assertEqual(len(self.zeilen(story)), anzahl)
                self.assertNotEqual(self.kopf(ordner), gemessen)
                self.bis_aussen_nach_bericht(story)
                self.ok(self.abnehmen(story))
                (e,) = self.ergebnisse(story)
                self.assertEqual((e["produkt"], e["commit_hash"]), (PRODUKT, gemessen))
                self.assertIn("Hauptzweig eingearbeitet", e["notiz"])

    def bis_aussen_nach_bericht(self, story):
        EinarbeitenTest.bis_aussen(self, story)

    def test_pruefung_nach_der_einarbeitung_bindet_den_neuen_stand(self):
        """Fall 29: T-AM und Prüfzelle binden den eingearbeiteten Commit, ohne Notiz zum Takt."""
        for misst in ("T-AM", "Prüfzelle"):
            with self.subTest(misst=misst):
                story, ordner, vorher = self.berichtet_am_kopf(misst)
                self.main_weiter({f"weiter-{story}.txt": "weiter\n"})
                self.ok(self.schritt(story))
                nachher = self.kopf(ordner)
                self.assertNotEqual(nachher, vorher)
                self.bis_aussen_nach_bericht(story)
                self.assertEqual(self.bindung(story), {PRODUKT: nachher})
                self.ok(self.abnehmen(story))
                (e,) = self.ergebnisse(story)
                self.assertEqual(e["commit_hash"], nachher)
                self.assertNotIn("Hauptzweig eingearbeitet", e["notiz"])

    def test_eigener_commit_nach_dem_schritt_zaehlt_nicht(self):
        """Fälle 30, S8: Die Werkzeuge verweigern nach dem Bericht. Ein Commit am Werkzeug vorbei hat keine Zeile des Takts und kommt nicht durch."""
        story, ordner, gemessen = self.berichtet_am_kopf("T-UT")
        fence = self.eintrag(story)["fence"]
        with self.als("a1-autor-1"):
            self.nein(werkstatt.commit_erstellen(story, fence, PRODUKT, "nach dem Bericht"), "bericht_bereits_fertig")
            self.nein(werkstatt.einarbeiten_anfordern(story, fence, PRODUKT, "main"), "bericht_bereits_fertig")
        self.bis_aussen_nach_bericht(story)
        (ordner / "eigen.txt").write_text("eigen\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "eigen")
        self.nein(self.abnehmen(story))
        self.assertEqual((self.ergebnisse(story), self.zeilen(story), self.bindung(story)), ([], [], {PRODUKT: gemessen}))


class ZaehlungNurLautDaten(Hilfe):
    def test_wen_die_zaehlung_ersetzen_darf(self):
        for felder, zaehlt in (({"misst": "", "messbar": "x"}, True), ({"misst": "T-PO", "messbar": "x"}, True), ({"misst": "Plattform", "messbar": "x"}, True),
                               ({"misst": "T-UT", "messbar": "x"}, False), ({"misst": "T-AM", "messbar": "x"}, False), ({"misst": "Prüfzelle", "messbar": "x"}, False),
                               ({"misst": "Architekt", "messbar": "x"}, False), ({"misst": "", "messbar": "x, misst Gruender"}, False)):
            with self.subTest(felder=felder):
                self.assertIs(kern.plattform_zaehlt(felder), zaehlt)

    def test_rueckfall_gibt_dem_t_po_nichts_was_ein_anderer_misst(self):
        for misst, wo in (("Prüfzelle", "schritt"), ("Gruender", "aussen"), ("Architekt", "aussen")):
            with self.subTest(misst=misst):
                story = self.gesperrt([("s1", "Fehler gezählt", "zahl", {"messung": ZAEHLEN, "misst": "T-PO"})])
                with kern.transaktion() as db:  # Bestand: Messvorschrift neben einem anderen Messakteur, ungezählt
                    db.execute("UPDATE kriterien SET misst = ? WHERE eintrag = ?", (misst, story))
                lage = self.lage(story)
                self.assertEqual(lage["offen"], [])
                self.assertEqual([k if isinstance(k, str) else k["schluessel"] for k in lage[wo]], ["s1"])


# --- abnahme-c-1, c-2: misst außen aus Feld oder Text ---------------------------------------------------------------------------------------------------------

class MisstAussenRegel(FirmaTest):
    def test_s445_vier_faelle_feld_vor_text(self):
        for fall, misst, messbar, erwartet in (("1 Feld nennt einen anderen", "T-PO", "misst der Architekt", ""),
                                               ("2 Feld nennt den Architekten", "Architekt", "Aufbau", "Architekt"),
                                               ("3 Feld leer, Text Architekt", "", "misst der Architekt", "Architekt"),
                                               ("4 Gründer im Feld", "Gruender", "misst der Architekt", "Gruender"),
                                               ("4 Gründer im Text", "T-PO", "misst Gruender", "Gruender")):
            with self.subTest(fall=fall):
                self.assertEqual(kern.misst_aussen({"misst": misst, "messbar": messbar}), erwartet)

    def test_feld_oder_text_gruender_gewinnt(self):
        for k, erwartet in (({"misst": "Architekt", "messbar": "Die Seite ist verständlich"}, "Architekt"),
                            ({"misst": "Gruender", "messbar": "Ladezeit"}, "Gruender"),
                            ({"misst": "Gruender", "messbar": "Ladezeit"}, "Gruender"),
                            ({"misst": "", "messbar": "Ladezeit, misst Gruender"}, "Gruender"),
                            ({"misst": "", "messbar": "Misst der Architekt: Aufbau"}, "Architekt"),
                            ({"misst": "Architekt", "messbar": "Ladezeit, misst Gruender"}, "Gruender"),
                            ({"misst": "T-PO", "messbar": "misst der Architekt"}, ""),  # S-445 (BF-342): das Feld gilt vor dem Text
                            ({"misst": "Prüfzelle", "messbar": "Aufbau, misst der Architekt"}, ""),
                            ({"misst": "T-PO", "messbar": "Text verständlich"}, ""),
                            ({"misst": "", "messbar": "Nichts vermisst Gruender"}, ""),
                            ({"messbar": "ohne Feld"}, "")):
            with self.subTest(k=k):
                self.assertEqual(kern.misst_aussen(k), erwartet)


class MisstAussen(Hilfe):
    def test_feld_architekt_ohne_text_bis_zur_feature_abnahme(self):
        """abnahme-c-1: Feld misst Architekt, Text ohne „misst …“. Die Planung legt den Außenschritt am Feature an, der T-PO misst nicht, das Feature wartet."""
        story = self.gesperrt([("s1", "Die Seite ist verständlich", "urteil", {"misst": "Architekt"})])
        feature = self.ok(backlog.lesen(story))["parent"]
        schritte = self.schritte()
        self.assertEqual([(s["art"], s["bezug"], s["kriterium"]) for s in schritte], [("messung", feature, f"{story}:s1")])
        self.bis_aussen(story)
        self.assertEqual(self.lage(story)["aussen"], ["s1"])
        self.assertEqual(self.lage(story)["offen"], [])
        self.nein(self.abnehmen(story, messungen={"s1": {"status": "erfuellt", "beleg": "B-1"}}), "messung_nicht_offen")
        self.ok(self.abnehmen(story))
        with self.als("einheit-a-po"):
            self.assertEqual(self.nein(backlog.abnehmen(feature), "aussenschritt_offen")["daten"]["aussenschritt"], schritte[0]["id"])
        with self.als("unternehmensarchitekt"):
            daten = self.ok(aussen.aussenschritt_abschliessen(schritte[0]["id"], notiz="verständlich gelesen", status="erfuellt"))
        ergebnis = [e for e in self.ergebnisse(story) if e["id"] == daten["kriterium_ergebnis"]]
        self.assertEqual([(e["schluessel"], e["status"], e["quelle"], e["bezug"]) for e in ergebnis], [("s1", "erfuellt", "aussenschritt", schritte[0]["id"])])
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(feature, messungen=self.feature_messungen(feature)))

    def test_nicht_erfuelltes_muss_des_messenden_haelt_das_feature(self):
        """Nachprüfung 0.15.0 (abnahme-c-3): Misst der Architekt ein Muss als nicht erfüllt, nimmt der E-PO das Feature nicht ab; ein späteres erfuellt
        derselben Fassung hebt die Sperre auf. Ein nicht erfülltes Soll hält das Feature nicht."""
        for stufe, haelt in (("Muss", True), ("Soll", False)):
            with self.subTest(stufe=stufe):
                story = self.gesperrt([("s1", f"{stufe}: Die Seite ist verständlich", "urteil", {"misst": "Architekt"})])
                feature = self.ok(backlog.lesen(story))["parent"]
                schritt = [s for s in self.schritte() if s["kriterium"] == f"{story}:s1"][0]["id"]
                self.bis_aussen(story)
                self.ok(self.abnehmen(story))
                with self.als("unternehmensarchitekt"):
                    self.ok(aussen.aussenschritt_abschliessen(schritt, notiz="unverständlich", status="nicht_erfuellt"))
                with self.als("einheit-a-po"):
                    if not haelt:
                        self.ok(backlog.abnehmen(feature, messungen=self.feature_messungen(feature)))
                        continue
                    daten = self.nein(backlog.abnehmen(feature), "kriterium_nicht_erfuellt")["daten"]
                self.assertEqual(daten["kriterien"], [f"{story}:s1"])
                with kern.transaktion() as db:
                    ergebnisse.ergebnis_schreiben(db, story, "s1", "erfuellt", "messung", "neu gemessen", "unternehmensarchitekt")
                with self.als("einheit-a-po"):
                    self.ok(backlog.abnehmen(feature, messungen=self.feature_messungen(feature)))

    def test_text_gruender_ohne_feld_steht_unter_aussen(self):
        """abnahme-c-2: Text „misst Gruender“ ohne Feld steht unter aussen, nicht unter offen; der T-PO misst es nicht."""
        story = self.gesperrt([("s1", "Ladezeit unter 2 s, misst Gruender", "zahl", {}), ("s2", "Text verständlich", "urteil", {})])
        feature = self.ok(backlog.lesen(story))["parent"]
        self.assertEqual([(s["bezug"], s["kriterium"]) for s in self.schritte()], [(feature, f"{story}:s1")])
        self.bis_aussen(story)
        lage = self.lage(story)
        self.assertEqual((lage["aussen"], [k["schluessel"] for k in lage["offen"]]), (["s1"], ["s2"]))
        self.nein(self.abnehmen(story, messungen={"s1": {"status": "erfuellt", "wert": "1,2", "beleg": "B-1"},
                                                  "s2": {"status": "erfuellt", "beleg": "B-1"}}), "messung_nicht_offen")
        self.assertEqual(self.nein(self.abnehmen(story), "messung_fehlt")["daten"]["fehlt"], ["s2"])
        self.ok(self.abnehmen(story, messungen={"s2": {"status": "erfuellt", "beleg": "B-1"}}))

    def test_feld_architekt_text_gruender_misst_gruender(self):
        """Gleiche Regel im Mandat: Feld Architekt mit Text „misst Gruender“ misst Gruender, der Architekt schließt den Schritt nicht ab."""
        story = self.gesperrt([("s1", "Ton passt, misst Gruender", "urteil", {"misst": "Architekt"})])
        kennung = self.schritte()[0]["id"]
        with self.als("unternehmensarchitekt"):
            self.assertEqual(self.nein(aussen.aussenschritt_abschliessen(kennung, notiz="passt", status="erfuellt"), "ausserhalb_mandat")["daten"]["misst"], "Gruender")
        self.assertEqual(self.lage(story)["aussen"], ["s1"])


# --- N2: nicht erfüllt mit Entscheidung bei soll und kann -----------------------------------------------------------------------------------------------------

class MessungMitEntscheidung(Hilfe):
    def buchen(self, titel, agent="einheit-a-po", ebene="einheit"):
        with self.als(agent):
            return self.ok(entscheidung_buchen(ebene, titel, ["abnehmen", "zurückgeben"], "abnehmen", "Begründung", "Nachbesserung später", "2026-12-31", ["lesen"], titel))["id"]

    def test_entscheidung_des_tpo_reicht_nicht(self):
        """Nachprüfung 0.15.0: Eine Entscheidung der Ebene team oder agent (bucht der T-PO selbst) deckt kein nicht erfülltes Soll."""
        story = self.gesperrt([("s1", "Soll: Text verständlich", "urteil", {})])
        self.bis_aussen(story)
        for ebene in ("team", "agent"):
            with self.subTest(ebene=ebene):
                beschluss = self.buchen(f"{story}: s1 nicht erfüllt, trotzdem abnehmen", agent="a1-po", ebene=ebene)
                self.nein(self.abnehmen(story, messungen=self.messung(entscheidung=beschluss)), "entscheidung_ebene_zu_tief")
        self.assertEqual(self.ergebnisse(story), [])

    def messung(self, schluessel="s1", **rest):
        return {schluessel: {"status": "nicht_erfuellt", "beleg": "B-1", **rest}}

    def test_soll_mit_entscheidung_wird_abgenommen(self):
        story = self.gesperrt([("s1", "Soll: Text verständlich", "urteil", {})])
        self.bis_aussen(story)
        beschluss = self.buchen(f"{story}: s1 nicht erfüllt, trotzdem abnehmen")
        daten = self.ok(self.abnehmen(story, messungen=self.messung(entscheidung=beschluss)))
        zeile = [e for e in self.ergebnisse(story) if e["id"] == daten["ergebnisse"]["s1"]][0]
        self.assertEqual((zeile["status"], zeile["quelle"], zeile["bezug"]), ("nicht_erfuellt", "abnahme", beschluss))
        self.assertIn(beschluss, zeile["notiz"])
        self.assertEqual(self.letzter("backlog.abnehmen")["daten"]["entscheidungen"], {"s1": beschluss})

    def test_kann_mit_entscheidung_zum_feature(self):
        story = self.gesperrt([("s1", "Kann: Bilder mit Alt-Text", "urteil", {})])
        feature = self.ok(backlog.lesen(story))["parent"]
        self.bis_aussen(story)
        beschluss = self.buchen(f"Alt-Text in {feature} später")
        self.ok(self.abnehmen(story, messungen=self.messung(entscheidung=beschluss)))

    def test_muss_mit_entscheidung_verweigert(self):
        story = self.gesperrt([("s1", "Muss: Text verständlich", "urteil", {})])
        self.bis_aussen(story)
        beschluss = self.buchen(f"{story}: s1 nicht erfüllt, trotzdem abnehmen")
        self.nein(self.abnehmen(story, messungen=self.messung(entscheidung=beschluss)), "kriterium_nicht_erfuellt")
        self.nein(self.abnehmen(story, messungen=self.messung(entscheidung="D-999")), "kriterium_nicht_erfuellt")  # muss gewinnt vor der Kennung
        self.assertEqual(self.ergebnisse(story), [])

    def test_ohne_stufe_mit_entscheidung_verweigert(self):
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
        self.bis_aussen(story)
        beschluss = self.buchen(f"{story}: s1 trotzdem abnehmen")
        self.nein(self.abnehmen(story, messungen=self.messung(entscheidung=beschluss)), "kriterium_nicht_erfuellt")

    def test_soll_ohne_entscheidung_verweigert(self):
        story = self.gesperrt([("s1", "Soll: Text verständlich", "urteil", {})])
        self.bis_aussen(story)
        antwort = self.nein(self.abnehmen(story, messungen=self.messung()), "kriterium_nicht_erfuellt")
        self.assertIn("entscheidung D-n", antwort["daten"]["ersatz"])
        self.nein(self.abnehmen(story, messungen=self.messung(entscheidung="")), "kriterium_nicht_erfuellt")

    def test_soll_mit_erfundener_oder_fremder_entscheidung(self):
        story = self.gesperrt([("s1", "Soll: Text verständlich", "urteil", {})])
        self.bis_aussen(story)
        self.nein(self.abnehmen(story, messungen=self.messung(entscheidung="D-999")), "entscheidung_unbekannt")
        fremd = self.buchen("S-999: etwas anderes")
        self.nein(self.abnehmen(story, messungen=self.messung(entscheidung=fremd)), "entscheidung_fremd")
        self.assertEqual(self.ergebnisse(story), [])

    def test_entscheidung_nur_bei_nicht_erfuellt(self):
        story = self.gesperrt([("s1", "Soll: Text verständlich", "urteil", {})])
        self.bis_aussen(story)
        beschluss = self.buchen(f"{story}: s1")
        for angabe in ({"status": "erfuellt", "beleg": "B-1", "entscheidung": beschluss},
                       {"status": "nicht_erfuellt", "beleg": "B-1", "entscheidung": 3}):
            with self.subTest(angabe=angabe):
                self.nein(self.abnehmen(story, messungen={"s1": angabe}), "messung_ungueltig")
        self.assertIn("entscheidung", backlog.MESSUNG_FORM["<schlüssel>"])


# --- sicherheit-b-4: kein Symlink unter werkstatt/ ------------------------------------------------------------------------------------------------------------

class ArbeitsbaumSymlink(FirmaTest):
    def setUp(self):
        super().setUp()
        self.repo = kern.home() / "produkte" / "werk"
        self.repo.mkdir(parents=True)
        leer = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for befehl in (["init", "-q", "-b", "main"], ["config", "user.name", "Firma"], ["config", "user.email", "firma@example.invalid"],
                       ["commit", "-q", "--allow-empty", "-m", "start"]):
            subprocess.run(["git", "-C", str(self.repo), *befehl], check=True, env=leer)
        self.kennung = self.story_bereit()
        self.draussen = kern.home() / "draussen"
        self.draussen.mkdir()

    def worktrees(self):
        return subprocess.run(["git", "-C", str(self.repo), "worktree", "list", "--porcelain"], capture_output=True, text=True).stdout.count("worktree ")

    def anlegen(self):
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(self.kennung))["fence"]
            return backlog.arbeitsbaum_anlegen(self.kennung, fence, "werk")

    def pruefen(self):
        self.nein(self.anlegen(), "arbeitsbaum_fehlt")
        self.assertEqual(list(self.draussen.iterdir()), [], "am Ziel des Symlinks entsteht nichts")
        self.assertEqual(self.worktrees(), 1, "kein zusätzlicher Worktree")

    def test_story_ordner_als_symlink(self):
        (kern.home() / "werkstatt").mkdir(exist_ok=True)
        (kern.home() / "werkstatt" / self.kennung).symlink_to(self.draussen, target_is_directory=True)
        self.pruefen()

    def test_produkt_ordner_als_haengender_symlink(self):
        (kern.home() / "werkstatt" / self.kennung).mkdir(parents=True)
        (kern.home() / "werkstatt" / self.kennung / "werk").symlink_to(self.draussen / "fehlt", target_is_directory=True)
        self.pruefen()

    def test_werkstatt_als_symlink(self):
        if (kern.home() / "werkstatt").exists():
            os.rmdir(kern.home() / "werkstatt")
        (kern.home() / "werkstatt").symlink_to(self.draussen, target_is_directory=True)
        self.pruefen()

    def test_ohne_symlink_wie_bisher(self):
        self.assertTrue(self.ok(self.anlegen())["neu"])
        self.assertEqual(self.worktrees(), 2)


# --- abnahme-c-7: Stufe nur mit Trennzeichen ------------------------------------------------------------------------------------------------------------------

class StufeAmAnfang(ZaehlbarTest):
    GUELTIG = (("Muss: keine roten Tests", "muss"), ("soll (misst Gruender) Ladezeit", "soll"), ("Soll (misst der Architekt): Aufbau", "soll"),
               ("Kann: Umsatz > 0", "kann"), ("[Kann] Bilder", "kann"), ("Soll – Ton passt", "soll"), ("muss - schnell", "muss"),
               ("  MUSS : Tests", "muss"), ("„Muss: …“", "muss"), ("Soll", "soll"))
    UNGUELTIG = ("Soll-Ist-Vergleich zeigt keine Lücke", "Kann der Nutzer sich anmelden", "Mussten alle Tests laufen", "Sollwert erreicht",
                 "Muss ich das?", "Text verständlich")

    def test_regex(self):
        for text, stufe in self.GUELTIG:
            with self.subTest(text=text):
                self.assertEqual(kern.STUFE_AM_ANFANG.match(text).group(1).lower(), stufe)
        for text in self.UNGUELTIG:
            with self.subTest(text=text):
                self.assertIsNone(kern.STUFE_AM_ANFANG.match(text))

    def test_setzen_und_migration(self):
        story = self.story_entwurf()
        self.assertEqual(self.ok(self.setzen(story, "k1", "Kann der Nutzer sich anmelden", "urteil", stufe="muss"))["stufe"], "muss",
                         "„Kann der Nutzer“ ist keine Stufe und widerspricht muss nicht")
        self.ok(self.setzen(story, "k2", "Soll-Ist-Vergleich zeigt keine Lücke", "urteil"))
        self.ok(self.setzen(story, "k3", "soll (misst Gruender) Ladezeit", "urteil"))
        self.assertEqual((self.kriterium(story, "k2")["stufe"], self.kriterium(story, "k3")["stufe"]), ("", "soll"))
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET stufe = '' WHERE eintrag = ?", (story,))
            kern._stufe_nachtragen(db)
        self.assertEqual([self.kriterium(story, k)["stufe"] for k in ("k1", "k2", "k3")], ["", "", "soll"])
