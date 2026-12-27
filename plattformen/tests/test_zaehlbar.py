"""0.15.0, Baustein c (Spec C1 bis C6): T-PO-Abnahme als Code für zählbare Kriterien.

C1: Stufe und Messvorschrift an Kriterien und Anträgen (`backlog.kriterium_setzen`, `kriterium_aendern_beantragen`, `zaehlung.messung_pruefen`).
C3, C4: Der T-PO misst je offenem Schlüssel in `abnehmen(…, messungen)` (`backlog.abnahme_lage`, `_messungen_pruefen`), sein Auftrag nennt nur das Offene.
C2: Zählen nach dem grünen Prüflauf (`zaehlung.nach_prueflauf`), Rückgabe Art zaehlung höchstens `zaehlung.RUECKGABEN_MAX`-mal.
C5: Hinweis vor der Planfreigabe (`zaehlung.formen_je_ziel`, `cli._freigabe_zeile`), keine Sperre.
C6: Ergebnis beim Abschluss eines Außenschritts mit Kriterium und über `./firma kriterium ergebnis` (`backlog.kriterium_ergebnis_mensch`).
"""
import json
from unittest import mock

from hilfe import FirmaTest
import test_architektweg
import test_prueflauf

import aussen
import backlog
import cli
import ergebnisse
import freigabe
import integration
import kern
import prueflauf
import takt
import zaehlung
from ergebnisse import ergebnisse_aktuell

ZAEHLEN = json.dumps({"regel": "tests_gezaehlt", "quelle": "unittest:fehlschlaege", "soll": {"op": "==", "wert": 0}})
DATEIEN = json.dumps({"regel": "dateien_vorhanden", "quelle": "organisation:README.md,plattformen/kern.py", "soll": {"op": ">=", "wert": 2}})
KANONISCH = '{"quelle":"unittest:fehlschlaege","regel":"tests_gezaehlt","soll":{"op":"==","wert":0}}'


class ZaehlbarTest(FirmaTest):
    def ohne_werkzeug(self, wer):
        """S-445: Die Zeile `wer` in `platforms.messakteure` des Modells der Testfirma bleibt gültig, nennt aber nur ein fremdes Werkzeug."""
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        zeilen = modell["platforms"]["messakteure"]
        self.assertIn(wer, [z["wer"] for z in zeilen])
        modell["platforms"]["messakteure"] = [{**z, "werkzeuge": ["anderes"]} if z["wer"] == wer else z for z in zeilen]
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")
        self.assertIn(wer, kern.messakteure())

    def setzen(self, story, schluessel, messbar, pruefart, **rest):
        with self.als("a1-po"):
            return backlog.kriterium_setzen(story, schluessel, messbar, pruefart, **rest)

    def kriterium(self, eintrag, schluessel):
        with kern.lesen() as db:
            return next(k for k in backlog._kriterien_aktuell(db, eintrag) if k["schluessel"] == schluessel)

    def gesperrt(self, kriterien):
        """Story mit diesen Kriterien [(schluessel, messbar, pruefart, rest)], bereit in einer freigegebenen Planung: Kriterien gesperrt."""
        story = self.story_entwurf()
        for schluessel, messbar, pruefart, rest in kriterien:
            self.ok(self.setzen(story, schluessel, messbar, pruefart, **rest))
        with self.als("a1-po"):
            self.ok(backlog.bereit_setzen(story))
        planung_id = self.planung_von(story)["id"]
        self.teams_fertig(planung_id)
        self.planung_freigeben(planung_id)
        return story

    def antrag(self, story, schluessel, messbar, pruefart, **rest):
        with self.als("a1-po"):
            return backlog.kriterium_aendern_beantragen(story, schluessel, messbar, pruefart, "Grund", **rest)


class StufeUndMessung(ZaehlbarTest):
    def test_setzen_speichert_kanonisch_und_leitet_stufe_ab(self):
        story = self.story_entwurf()
        daten = self.ok(self.setzen(story, "k1", "Muss: keine roten Tests", "zahl", messung=ZAEHLEN))
        self.assertEqual((daten["stufe"], daten["messung"]), ("muss", KANONISCH), "Stufe aus dem Textanfang, Messvorschrift als sortiertes JSON")
        self.ok(self.setzen(story, "k2", "Dateien liegen da", "zahl", stufe="Soll", messung=json.loads(DATEIEN)))
        self.ok(self.setzen(story, "k3", "Text verständlich", "urteil"))
        k1, k2, k3 = (self.kriterium(story, k) for k in ("k1", "k2", "k3"))
        self.assertEqual((k1["stufe"], k1["messung"]), ("muss", KANONISCH))
        self.assertEqual((k2["stufe"], json.loads(k2["messung"])["regel"]), ("soll", "dateien_vorhanden"))
        self.assertEqual((k3["stufe"], k3["messung"]), ("", ""), "ohne Angabe und ohne Stufe im Text bleibt beides leer")
        kette = [e["daten"] for e in self.kette() if e["art"] == "backlog.kriterium_setzen" and e["ergebnis"] == "DECIDED"]
        self.assertEqual((kette[-3]["stufe"], kette[-3]["messung"]), ("muss", KANONISCH))
        self.assertNotIn("stufe", kette[-1])
        self.assertEqual(zaehlung.kurz(KANONISCH), "tests_gezaehlt unittest:fehlschlaege == 0")
        self.assertIn("Stufe muss", "\n".join(cli._ziel_zeilen(story)))
        self.assertIn("Messung tests_gezaehlt unittest:fehlschlaege == 0", "\n".join(cli._ziel_zeilen(story)))

    def test_weigerungen_der_form(self):
        story = self.story_entwurf()
        for rest, grund in (
                ({"stufe": "pflicht"}, "stufe_ungueltig"),
                ({"stufe": 3}, "stufe_ungueltig"),
                ({"stufe": "kann"}, "stufe_widerspricht_text"),  # Text beginnt mit Muss
                ({"messung": "{kein json"}, "messung_ungueltig"),
                ({"messung": 5}, "messung_ungueltig"),
                ({"messung": json.dumps({"regel": "tests_gezaehlt", "quelle": "unittest:tests", "soll": {"op": "==", "wert": 1}, "befehl": "rm"})},
                 "messung_ungueltig"),
                ({"messung": json.dumps({"regel": "tests_gezaehlt", "quelle": "unittest:tests", "soll": {"op": "<", "wert": 1}})}, "messung_ungueltig"),
                ({"messung": json.dumps({"regel": "tests_gezaehlt", "quelle": "unittest:tests", "soll": {"op": "==", "wert": True}})}, "messung_ungueltig"),
                ({"messung": json.dumps({"regel": "tests_gezaehlt", "quelle": "unittest:tests", "soll": {"op": "==", "wert": -1}})}, "messung_ungueltig"),
                ({"messung": json.dumps({"regel": "tests_gezaehlt", "quelle": "unittest:tests", "soll": {"op": "==", "wert": "0"}})}, "messung_ungueltig"),
                ({"messung": json.dumps({"regel": "python3 -c 1", "quelle": "x:y", "soll": {"op": "==", "wert": 1}})}, "zaehlregel_unbekannt"),
                ({"messung": json.dumps({"regel": "tests_gezaehlt", "quelle": "ruff:tests", "soll": {"op": "==", "wert": 1}})}, "messung_quelle_ungueltig"),
                ({"messung": json.dumps({"regel": "tests_gezaehlt", "quelle": "unittest:gruen", "soll": {"op": "==", "wert": 1}})}, "messung_quelle_ungueltig"),
                ({"messung": json.dumps({"regel": "tests_gezaehlt", "quelle": "unittest", "soll": {"op": "==", "wert": 1}})}, "messung_quelle_ungueltig"),
                ({"messung": json.dumps({"regel": "dateien_vorhanden", "quelle": "organisation:../geheim", "soll": {"op": "==", "wert": 1}})},
                 "messung_quelle_ungueltig"),
                ({"messung": json.dumps({"regel": "dateien_vorhanden", "quelle": "organisation:a,a", "soll": {"op": "==", "wert": 1}})}, "messung_quelle_ungueltig"),
                ({"messung": json.dumps({"regel": "dateien_vorhanden", "quelle": "organisation:" + ",".join(f"d{i}" for i in range(21)),
                                         "soll": {"op": "==", "wert": 1}})}, "messung_quelle_ungueltig")):
            with self.subTest(rest=rest):
                antwort = self.nein(self.setzen(story, "k1", "Muss: Zahl stimmt", "zahl", **rest), grund)
                if grund.startswith("messung_"):
                    self.assertIn("regel", antwort["daten"]["erwartet"], "die Weigerung nennt die verlangte Form")
        self.nein(self.setzen(story, "k1", "Text verständlich", "urteil", messung=ZAEHLEN), "messung_nur_zahl")
        with kern.lesen() as db:
            self.assertEqual(backlog._kriterien_aktuell(db, story), [], "nichts eingefügt")

    def test_ziel_des_menschen_traegt_stufe_und_messung(self):
        with self.als(None):
            ziel = self.ok(backlog.ziel_anlegen_mensch("gruender", "Ziel", "Kunden", "Nutzen", "kein Umsatz", "hoch", [
                {"schluessel": "k1", "messbar": "Kann: Umsatz > 0", "pruefart": "zahl"},
                {"schluessel": "k2", "messbar": "Dateien da", "pruefart": "zahl", "stufe": "muss", "messung": DATEIEN}]))["id"]
            self.nein(backlog.ziel_anlegen_mensch("gruender", "Ziel", "Kunden", "Nutzen", "kein Umsatz", "hoch", [
                {"schluessel": "k1", "messbar": "x", "pruefart": "urteil", "messung": ZAEHLEN}]), "messung_nur_zahl")
        self.assertEqual(self.kriterium(ziel, "k1")["stufe"], "kann")
        self.assertEqual((self.kriterium(ziel, "k2")["stufe"], json.loads(self.kriterium(ziel, "k2")["messung"])["soll"]), ("muss", {"op": ">=", "wert": 2}))


class Antrag(ZaehlbarTest):
    def test_stufe_schwaecher_und_messung_geaendert_sind_ersetzen(self):
        story = self.gesperrt([("s1", "Muss: Tests grün", "zahl", {"messung": ZAEHLEN}), ("s2", "Fehler gezählt", "zahl", {})])
        for schluessel, messbar, rest, art, gruende in (
                ("s1", "Muss: Tests grün, alle", {"messung": ZAEHLEN}, "schaerfen", []),
                ("s1", "Muss: Tests grün, alle", {}, "ersetzen", ["messung_geaendert"]),
                ("s1", "Muss: Tests grün, alle", {"messung": DATEIEN}, "ersetzen", ["messung_geaendert"]),
                ("s2", "Fehler gezählt, je Lauf", {"messung": ZAEHLEN}, "schaerfen", []),  # neu dazu bei leerem Bestand
                ("s2", "Fehler gezählt, je Lauf", {"stufe": "muss"}, "schaerfen", [])):
            with self.subTest(schluessel=schluessel, rest=rest):
                daten = self.ok(self.antrag(story, schluessel, messbar, "zahl", **rest))
                self.assertEqual((daten["art"], daten["gruende"]), (art, gruende))
                with self.als("a1-po"):
                    self.ok(backlog.kriterium_ablehnen(daten["id"], "zurückgezogen"))
        self.nein(self.antrag(story, "s1", "Muss: Tests grün", "zahl", messung=json.loads(ZAEHLEN)), "kriterium_unveraendert")
        self.nein(self.antrag(story, "s1", "Muss: Tests grün", "zahl", messung=ZAEHLEN, stufe="soll"), "stufe_widerspricht_text")
        self.nein(self.antrag(story, "s2", "Fehler gezählt", "urteil", messung=ZAEHLEN), "messung_nur_zahl")

    def test_stufe_faellt_weg_ist_ersetzen_und_freigabe_zeigt_alt_und_neu(self):
        story = self.gesperrt([("s1", "Antwortzeit gemessen", "zahl", {"stufe": "muss", "messung": ZAEHLEN})])
        daten = self.ok(self.antrag(story, "s1", "Antwortzeit gemessen, je Seite", "zahl", stufe="kann"))
        self.assertEqual((daten["art"], daten["gruende"]), ("ersetzen", ["stufe_schwaecher", "messung_geaendert"]))
        with kern.lesen() as db:
            zeile = db.execute("SELECT stufe, messung FROM kriterium_antraege WHERE id = ?", (daten["id"],)).fetchone()
        self.assertEqual((zeile["stufe"], zeile["messung"]), ("kann", ""))
        with self.als("einheit-a-po"):
            kennung = self.ok(backlog.kriterium_zustimmen(daten["id"]))["freigabe"]
        zeile = next(z for z in self.ok(freigabe.liste_mensch())["freigaben"] if z["id"] == kennung)
        self.assertEqual((zeile["gegenstand"]["alt"]["stufe"], zeile["gegenstand"]["alt"]["messung"]), ("muss", KANONISCH))
        self.assertEqual((zeile["gegenstand"]["neu"]["stufe"], zeile["gegenstand"]["neu"]["messung"]), ("kann", ""))
        text = cli._freigabe_zeile(zeile)
        self.assertIn("Stufe muss, Messung tests_gezaehlt unittest:fehlschlaege == 0", text)
        self.assertIn("Stufe kann]", text)
        with self.als(None):
            self.ok(freigabe.erteilen(kennung, "gruender"))
        k = self.kriterium(story, "s1")
        self.assertEqual((k["version"], k["stufe"], k["messung"]), (2, "kann", ""), "die neue Fassung trägt Stufe und Messvorschrift des Antrags")

    def test_schaerfen_fuegt_messung_ein(self):
        story = self.gesperrt([("s1", "Fehler gezählt", "zahl", {})])
        antrag = self.ok(self.antrag(story, "s1", "Fehler gezählt, je Lauf", "zahl", messung=ZAEHLEN))["id"]
        for agent in ("einheit-a-po", "qs-pruefer-1"):
            with self.als(agent):
                self.ok(backlog.kriterium_zustimmen(antrag))
        k = self.kriterium(story, "s1")
        self.assertEqual((k["version"], k["messung"]), (2, KANONISCH))


# --- C3, C4: Abnahme mit strukturierter Messung des T-PO ------------------------------------------------------------------------------------------------------

class Abnahme(ZaehlbarTest):
    def bis_aussen(self, story):
        self.story_berichtet(story=story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))

    def abnehmen(self, story, **rest):
        with self.als("a1-po"):
            return backlog.abnehmen(story, **rest)

    def ergebnisse(self, story):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM kriterium_ergebnisse WHERE eintrag = ? ORDER BY rowid", (story,))]

    def test_messung_je_offenem_schluessel_sonst_messung_fehlt(self):
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {}), ("s2", "Ladezeit unter 2 s", "zahl", {}),
                               ("s3", "Tests grün", "test", {"pruefung": "unittest"})])
        self.bis_aussen_ohne_prueflauf(story)
        antwort = self.nein(self.abnehmen(story), "messung_fehlt")
        self.assertEqual(antwort["daten"]["fehlt"], ["s1", "s2"], "test hat sein Tor im Prüflauf, der T-PO misst es nicht")
        self.assertIn("status", antwort["daten"]["erwartet"]["<schlüssel>"])
        gut = {"s1": {"status": "erfuellt", "beleg": "B-1"}, "s2": {"status": "erfuellt", "wert": 1.4, "beleg": "Bericht, Messung Zeile 3"}}
        for messungen, grund in (("s1", "messung_ungueltig"),
                                 ({"s1": gut["s1"]}, "messung_fehlt"),
                                 ({**gut, "s3": {"status": "erfuellt", "beleg": "x"}}, "messung_nicht_offen"),
                                 ({**gut, "s1": {"status": "offen", "beleg": "B-1"}}, "messung_ungueltig"),
                                 ({**gut, "s1": {"status": "erfuellt", "beleg": " "}}, "messung_ungueltig"),
                                 ({**gut, "s1": {"status": "erfuellt", "beleg": "B-1", "notiz": "x"}}, "messung_ungueltig"),
                                 ({**gut, "s2": {"status": "erfuellt", "beleg": "B-1"}}, "messung_ungueltig"),  # zahl ohne Wert
                                 ({**gut, "s2": {"status": "nicht_erfuellt", "wert": "2,3", "beleg": "B-1"}}, "kriterium_nicht_erfuellt")):
            with self.subTest(messungen=messungen):
                antwort = self.nein(self.abnehmen(story, messungen=messungen), grund)
        self.assertIn("zurueckgeben mit art kriterium_nicht_erfuellt und kriterium s2", antwort["daten"]["ersatz"])
        self.assertEqual(self.ergebnisse(story), [], "eine Weigerung schreibt kein Ergebnis")
        with self.als("a1-po"):
            self.ok(backlog.zurueckgeben(story, "s2: 2,3 s", art="kriterium_nicht_erfuellt", kriterium="s2"))

    def bis_aussen_ohne_prueflauf(self, story):
        """Bericht, dann der Prüflauf für s3 als grün eingetragen (ohne Arbeitsbaum: Produkt und Commit leer), dann Team- und Außenprüfung."""
        self.story_berichtet(story=story)
        with kern.transaktion() as db:
            runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()[0]
            db.execute("INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) "
                       "VALUES ('PR-1', ?, ?, 's3', 1, 'unittest', '', '', 'gruen', '', 'Ran 1 test in 0.1s\n\nOK', 0, 't')", (story, runde))
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))

    def test_abnahme_schreibt_ergebnisse_der_quelle_abnahme(self):
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {}), ("s2", "Ladezeit unter 2 s", "zahl", {})])
        self.bis_aussen(story)
        daten = self.ok(self.abnehmen(story, messungen={"s1": {"status": "erfuellt", "beleg": "B-1", "wert": ""},
                                                        "s2": {"status": "erfuellt", "wert": 1.4, "beleg": "Bericht, Messung Zeile 3"}}))
        zeilen = self.ergebnisse(story)
        self.assertEqual([(z["schluessel"], z["status"], z["quelle"], z["wert"], z["beleg"], z["von"], z["version"]) for z in zeilen],
                         [("s1", "erfuellt", "abnahme", "", "B-1", "a1-po", 1), ("s2", "erfuellt", "abnahme", "1.4", "Bericht, Messung Zeile 3", "a1-po", 1)])
        self.assertEqual(daten["ergebnisse"], {"s1": zeilen[0]["id"], "s2": zeilen[1]["id"]})
        kette = self.letzter("backlog.abnehmen")["daten"]
        self.assertEqual(kette["ergebnisse"], daten["ergebnisse"])
        self.assertNotIn("Messung Zeile 3", json.dumps(kette, ensure_ascii=False), "Belege nur in der Tabelle")
        with kern.lesen() as db:
            self.assertEqual(ergebnisse_aktuell(db, story)["s2"]["status"], "erfuellt")

    def test_ergebnis_von_gruender_oder_architekt_misst_der_t_po_nicht(self):
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {}), ("s2", "Ladezeit", "zahl", {"misst": "Gruender"}),
                               ("s3", "Tonfall", "urteil", {})])
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, story, "s3", "nicht_erfuellt", "messung", "AS-9", "unternehmensarchitekt")
        self.bis_aussen(story)
        self.nein(self.abnehmen(story, messungen={"s1": {"status": "erfuellt", "beleg": "B-1"}}), "kriterium_nicht_erfuellt")
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, story, "s3", "erfuellt", "messung", "AS-9", "unternehmensarchitekt")
        auftrag = takt._auftrag_po(story)
        self.assertIn("s1 [urteil] „Text verständlich“", auftrag)
        self.assertNotIn("s3 [", auftrag)
        self.assertIn("erfüllt: s3 (messung", auftrag)
        self.assertIn("Misst Gruender oder der Architekt am Feature, nicht du: s2", auftrag)
        self.nein(self.abnehmen(story, messungen={"s1": {"status": "erfuellt", "beleg": "B-1"}, "s3": {"status": "erfuellt", "beleg": "x"}}),
                  "messung_nicht_offen")
        daten = self.ok(self.abnehmen(story, messungen={"s1": {"status": "erfuellt", "beleg": "B-1"}}))
        self.assertEqual(list(daten["ergebnisse"]), ["s1"])
        self.assertEqual(list(self.letzter("backlog.abnehmen")["daten"]["code"]), ["s3"])

    def test_ohne_offene_kriterien_wie_bisher(self):
        story = self.gesperrt([("s1", "Tests grün", "test", {"pruefung": "unittest"})])
        self.assertIn("Kein Kriterium ist von dir zu messen", takt._auftrag_po(story))
        feature = self.planung_von(story) and self.ok(backlog.lesen(story))["parent"]
        with self.als("einheit-a-po"):  # 0.16.6, OPL-51: Messungen am Feature gibt es (messungen_nur_story entfällt); vorher prüft die Abnahme die Kinder
            self.nein(backlog.abnehmen(feature, messungen={"f1": {"status": "erfuellt", "beleg": "x"}}), "kinder_offen")

    def test_form_nur_aus_der_zaehlung_am_berichteten_stand(self):
        story = self.gesperrt([("s1", "Fehler gezählt", "zahl", {"messung": ZAEHLEN})])
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            lage = backlog.abnahme_lage(db, eintrag)
            self.assertEqual([(k["schluessel"], k["grund"]) for k in lage["offen"]], [("s1", "nicht_gezaehlt")], "ungezählt: Rückfall V1 beim T-PO")
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, 'probe', 'c1', 'B-1', 't')",
                       (story, eintrag["runde"]))
            ergebnisse.ergebnis_schreiben(db, story, "s1", "erfuellt", "messung", "Gruender hat gezählt", "gruender")  # andere Quelle zählt bei einer Form nicht
            ergebnisse.ergebnis_schreiben(db, story, "s1", "erfuellt", "zaehlung", "PR-1", "takt", produkt="probe", commit_hash="c0")  # alter Commit
            self.assertEqual([k["schluessel"] for k in backlog.abnahme_lage(db, eintrag)["offen"]], ["s1"])
            ergebnisse.ergebnis_schreiben(db, story, "s1", "nicht_erfuellt", "zaehlung", "PR-2", "takt", wert="2", soll="== 0", produkt="probe", commit_hash="c1")
            lage = backlog.abnahme_lage(db, eintrag)
            self.assertEqual((lage["offen"], [(e["schluessel"], e["status"], e["wert"]) for e in lage["ergebnisse"]]), ([], [("s1", "nicht_erfuellt", "2")]))
            with self.assertRaises(kern.Verweigert) as fehler:
                backlog._ergebnisse_tor(lage)
            self.assertEqual((fehler.exception.grund, fehler.exception.daten["kriterien"]), ("zaehlung_nicht_erfuellt", [{"schluessel": "s1", "ist": "2", "soll": "== 0"}]))
            self.assertIn("art zaehlung", fehler.exception.daten["ersatz"])
            ergebnisse.ergebnis_schreiben(db, story, "s1", "erfuellt", "zaehlung", "PR-3", "takt", wert="0", soll="== 0", produkt="probe", commit_hash="c1")
            self.assertEqual(backlog.abnahme_lage(db, eintrag)["ergebnisse"][0]["status"], "erfuellt")
        self.assertIn("erfüllt: s1 (zaehlung, Ist 0, Soll == 0", takt._auftrag_po(story))

    def test_takt_gibt_dem_t_po_den_auftrag_mit_den_offenen_kriterien(self):
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
        self.bis_aussen(story)
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["art"] == "abnahme" and a["gegenstand"] == story)
        self.assertEqual(arbeit["agent"], "a1-po")
        self.assertIn("Offen, von dir zu messen: s1 [urteil] „Text verständlich“", arbeit["auftrag"])
        self.assertIn("art kriterium_nicht_erfuellt", arbeit["auftrag"])


class Aussenschritt(ZaehlbarTest):
    """C6: Ein Außenschritt mit Kriterium (Messung der Planung) schließt nur mit Status ab und schreibt ein Ergebnis der Quelle aussenschritt."""

    def messung(self):
        ziel = self.ziel_bereit()
        with kern.transaktion() as db:
            kennung = aussen.anlegen_intern(db, "messung", ziel, "misst Gruender: Umsatz", "Zahl", kriterium=f"{ziel}:k1", faellig="PL-1/E1")["id"]
        return ziel, kennung

    def abschliessen(self, kennung, **rest):
        with self.als(None):
            return aussen.abschliessen_mensch("gruender", kennung, **rest)

    def test_gruender_schliesst_mit_ergebnis_ab(self):
        ziel, kennung = self.messung()
        for rest, grund in (({"notiz": "1200"}, "ergebnis_status_fehlt"),
                            ({"notiz": "1200", "status": "gut"}, "ergebnis_status_ungueltig"),
                            ({"notiz": "1200", "status": "erfuellt", "wert": "x" * (ergebnisse.TEXT_MAX + 1)}, "feld_zu_lang"),
                            ({"notiz": "1200", "status": 1}, "feld_ungueltig")):
            with self.subTest(grund=grund):
                antwort = self.nein(self.abschliessen(kennung, **rest), grund)
        antwort = self.nein(self.abschliessen(kennung, notiz="1200"), "ergebnis_status_fehlt")
        self.assertIn(f"./firma aussen abschliessen {kennung} --ergebnis", antwort["daten"]["ersatz"])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM aussenschritte WHERE id = ?", (kennung,)).fetchone()[0], "anfrage", "eine Weigerung schließt nichts ab")
        daten = self.ok(self.abschliessen(kennung, notiz="1200 Euro", status="erfuellt", wert="1200"))
        with kern.lesen() as db:
            zeile = dict(db.execute("SELECT * FROM kriterium_ergebnisse WHERE id = ?", (daten["kriterium_ergebnis"],)).fetchone())
            aktuell = ergebnisse_aktuell(db, ziel)["k1"]
        self.assertEqual((zeile["eintrag"], zeile["schluessel"], zeile["version"], zeile["status"], zeile["quelle"], zeile["wert"], zeile["bezug"], zeile["beleg"]),
                         (ziel, "k1", 1, "erfuellt", "aussenschritt", "1200", kennung, f"{kennung}, Notiz"))
        self.assertEqual(aktuell["ergebnis"], daten["kriterium_ergebnis"])
        kette = self.letzter("aussen.abschliessen")["daten"]
        self.assertEqual((kette["kriterium_ergebnis"], kette["kriterium"], kette["status"]), (daten["kriterium_ergebnis"], f"{ziel}:k1", "erfuellt"))
        self.assertNotIn("1200 Euro", json.dumps(kette, ensure_ascii=False))

    def test_ohne_kriterium_kein_status(self):
        ziel = self.ziel_bereit()
        with self.als("stabs-agent"):
            kennung = self.ok(aussen.aussenschritt_anlegen("probe", ziel, "Docker-Probe der Anleitung", "Log der Probe", "", wirkung="keine"))["id"]
        self.nein(self.abschliessen(kennung, notiz="grün", status="erfuellt"), "ergebnis_ohne_kriterium")
        self.nein(self.abschliessen(kennung, notiz="grün", wert="3"), "ergebnis_ohne_kriterium")
        daten = self.ok(self.abschliessen(kennung, notiz="grün"))
        self.assertNotIn("kriterium_ergebnis", daten)
        self.assertNotIn("kriterium_ergebnis", self.letzter("aussen.abschliessen")["daten"])
        with kern.transaktion() as db:  # Kriterium entfernt (oder nie da): abschließbar wie ohne Kriterium, kein Ergebnis
            weg = aussen.anlegen_intern(db, "messung", ziel, "misst Gruender: k9", "Zahl", kriterium=f"{ziel}:k9", faellig="PL-1/E1")["id"]
        self.assertEqual(self.nein(self.abschliessen(weg, notiz="5", status="erfuellt"), "ergebnis_ohne_kriterium")["daten"]["entfallen"], f"{ziel}:k9")
        self.assertNotIn("kriterium_ergebnis", self.ok(self.abschliessen(weg, notiz="5")))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterium_ergebnisse").fetchone()[0], 0)

    def test_architekt_schliesst_mit_ergebnis_ab(self):
        ziel, kennung = self.messung()
        with self.als("unternehmensarchitekt"):
            self.nein(aussen.aussenschritt_abschliessen(kennung, notiz="3 Treffer", status="gut", wert="3"), "ergebnis_status_ungueltig")
            daten = self.ok(aussen.aussenschritt_abschliessen(kennung, notiz="3 Treffer", status="nicht_erfuellt", wert="3"))
        with kern.lesen() as db:
            aktuell = ergebnisse_aktuell(db, ziel)["k1"]
        self.assertEqual((aktuell["status"], aktuell["quelle"], aktuell["wert"], aktuell["ergebnis"]), ("nicht_erfuellt", "aussenschritt", "3", daten["kriterium_ergebnis"]))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT von FROM kriterium_ergebnisse WHERE id = ?", (daten["kriterium_ergebnis"],)).fetchone()[0], "unternehmensarchitekt")

    def test_cli_zeigt_ergebnis_im_weiter(self):
        _, kennung = self.messung()
        with self.als(None):
            text = cli._aussen_text(self.ok(aussen.zeigen_mensch(kennung)))
        self.assertIn("--ergebnis erfuellt|nicht_erfuellt|offen", text)


class KriteriumErgebnis(ZaehlbarTest):
    """C6: `./firma kriterium ergebnis` (Quelle messung) für Gruender und das Sparring im eigenen Terminal."""

    def eintragen(self, *args, mensch="gruender", **rest):
        with self.als(None):
            return backlog.kriterium_ergebnis_mensch(mensch, *args, **rest)

    def test_mensch_traegt_ergebnis_ein(self):
        ziel = self.ziel_bereit()
        daten = self.ok(self.eintragen(ziel, "k1", "erfuellt", "Shop-Auszug, Zeile 4", wert="1200", notiz="Merkwort-Notiz-5"))
        self.assertEqual((daten["eintrag"], daten["schluessel"], daten["version"], daten["status"]), (ziel, "k1", 1, "erfuellt"))
        with kern.lesen() as db:
            zeile = dict(db.execute("SELECT * FROM kriterium_ergebnisse WHERE id = ?", (daten["id"],)).fetchone())
        self.assertEqual((zeile["quelle"], zeile["von"], zeile["wert"], zeile["beleg"], zeile["notiz"]),
                         ("messung", "mensch:gruender", "1200", "Shop-Auszug, Zeile 4", "Merkwort-Notiz-5"))
        kette = self.letzter("backlog.kriterium_ergebnis")
        self.assertEqual((kette["agent"], kette["daten"]["quelle"], kette["daten"]["version"]), ("mensch:gruender", "messung", 1))
        self.assertNotIn("Merkwort-Notiz-5", kern.nachweis_pfad().read_text(encoding="utf-8"))
        self.assertNotIn("Shop-Auszug", kern.nachweis_pfad().read_text(encoding="utf-8"))
        zweite = self.ok(self.eintragen(ziel, "k1", "nicht_erfuellt", "AS-3", mensch="sparring"))
        with kern.lesen() as db:
            self.assertEqual(ergebnisse_aktuell(db, ziel)["k1"]["ergebnis"], zweite["id"], "nur anhängen, das jüngste gilt")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterium_ergebnisse WHERE eintrag = ?", (ziel,)).fetchone()[0], 2)

    def test_weigerungen(self):
        ziel = self.ziel_bereit()
        for args, rest, grund in (((ziel, "k1", "gut", "B"), {}, "ergebnis_status_ungueltig"),
                                  ((ziel, "k1", "erfuellt", " "), {}, "beleg_fehlt"),
                                  ((ziel, "k9", "erfuellt", "B"), {}, "kriterium_unbekannt"),
                                  (("Z-99", "k1", "erfuellt", "B"), {}, "eintrag_unbekannt"),
                                  ((ziel, "k1", "erfuellt", "B"), {"wert": 5}, "feld_ungueltig"),
                                  ((ziel, "k1", "erfuellt", "B"), {"mensch": "gast"}, "kein_mensch")):
            with self.subTest(grund=grund):
                self.nein(self.eintragen(*args, **rest), grund)
        with self.als("a1-po"):
            self.nein(backlog.kriterium_ergebnis_mensch("gruender", ziel, "k1", "erfuellt", "B"), "nur_mensch_im_eigenen_terminal")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterium_ergebnisse").fetchone()[0], 0)


class KriteriumErgebnisArchitekt(test_architektweg.WegTest):
    def test_architekt_auf_gruenders_wort(self):
        ziel = self.ziel_bereit()
        with self.architekt_sitzung():
            self.entschieden(self.firma("kriterium", "ergebnis", ziel, "k1", "--status", "erfuellt", "--beleg", "AS-4", "--wert", "7",
                                        *self.chat("Trag k1 als erfüllt ein.")))
            self.verweigert(self.firma("kriterium", "ergebnis", ziel, "k1", "--status", "erfuellt", "--beleg", "AS-4", "--mensch", "sparring",
                                       *self.chat("Trag k1 ein.")), "architekt_nur_fuer_gruender")
        eintrag = self.letzter("backlog.kriterium_ergebnis")
        self.assertEqual((eintrag["agent"], eintrag["fuer"], eintrag["herkunft"]), ("unternehmensarchitekt", "mensch:gruender", "chat"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT von, wert FROM kriterium_ergebnisse").fetchall()[0][:], ("unternehmensarchitekt", "7"))


class Zaehlung(ZaehlbarTest, test_prueflauf.PrueflaufTest):
    """C2: Nach dem grünen Prüflauf zählt die Plattform jede Messvorschrift (`zaehlung.nach_prueflauf`), ohne Lauf und ohne Agent."""

    def aufbau(self, tests_soll=1, dateien_soll=2):
        self.produkt()
        story = self.gesperrt([
            ("s1", "Tests grün", "test", {"pruefung": "unittest"}),
            ("s2", "Tests gezählt", "zahl", {"messung": {"regel": "tests_gezaehlt", "quelle": "unittest:tests", "soll": {"op": ">=", "wert": tests_soll}}}),
            ("s3", "Dateien da", "zahl", {"messung": {"regel": "dateien_vorhanden", "quelle": "probe:README.md,tests/test_probe.py,fehlt.txt",
                                                      "soll": {"op": ">=", "wert": dateien_soll}}})])
        self.berichten(story, {"probe.txt": "Probe\n"})  # die Probe des Produkts verlangt probe.txt
        return story

    def stand(self, story):
        eintrag = self.eintrag(story)
        with kern.lesen() as db:
            return eintrag["runde"], integration.berichtet(db, eintrag)["probe"]

    def lauf(self, story, ausgabe="Ran 3 tests in 0.1s\n\nOK", commit=None, pruefung="unittest", kennung="PR-1"):
        runde, berichtet = self.stand(story)
        with kern.transaktion() as db:
            db.execute("INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) "
                       "VALUES (?, ?, ?, 's1', 1, ?, 'probe', ?, 'gruen', '', ?, 0, 't')", (kennung, story, runde, pruefung, commit or berichtet, ausgabe))
        return {"status": "DECIDED", "id": kennung, "grund": None, "daten": {"ergebnis": "gruen", "runde": runde, "laeufe": [{"id": kennung}]}}

    def zaehlen(self, story, antwort):
        return zaehlung.nach_prueflauf(story, antwort)

    def ergebnisse(self, story):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM kriterium_ergebnisse WHERE eintrag = ? ORDER BY rowid", (story,))]

    def test_summe(self):
        self.assertEqual(zaehlung.summe("Ran 3 tests in 0.1s\n\nFAILED (failures=1, errors=2, skipped=1)"),
                         {"tests": 3, "fehlschlaege": 1, "fehler": 2, "uebersprungen": 1})
        self.assertEqual(zaehlung.summe("Ran 1 test in 0.0s\n\nOK"), {"tests": 1, "fehlschlaege": 0, "fehler": 0, "uebersprungen": 0})
        self.assertEqual(zaehlung.summe("==== 1 failed, 4 passed, 2 skipped, 1 error in 0.12s ====", "pytest"),
                         {"tests": 8, "fehlschlaege": 1, "fehler": 1, "uebersprungen": 2})
        self.assertEqual(zaehlung.summe("5 passed in 61.00s (0:01:01)", "pytest")["tests"], 5)
        self.assertEqual(zaehlung.summe("no tests ran in 0.01s", "pytest")["tests"], 0)
        # Prüfung zu Patch 0.16.3, Teil 2, Befund 1: pytest 9 mit Unter-Tests (dieselbe Summe wie `prueflauf.pytest_summenzeile`)
        self.assertEqual(zaehlung.summe("PASSED tests/unit/test_ut.py::T::test_s\nSUBFAILED(i=2) tests/unit/test_ut.py::T::test_s - AssertionError\n"
                                        "1 failed, 1 passed, 2 subtests passed in 0.01s", "pytest"),
                         {"tests": 2, "fehlschlaege": 1, "fehler": 0, "uebersprungen": 0})
        for ausgabe in ("", "Ran 3 tests in 0.1s", "OK", "alles gut"):
            self.assertIsNone(zaehlung.summe(ausgabe), ausgabe)
        self.assertIsNone(zaehlung.summe("Ran 3 tests in 0.1s\n\nOK", "pytest"))

    def nichts_gezaehlt(self, story, grund):
        self.zaehlen(story, self.lauf(story))
        self.assertEqual(self.ergebnisse(story), [])
        self.assertEqual(self.letzter("zaehlung.nach_prueflauf")["daten"]["nicht_gezaehlt"], {"s2": grund, "s3": grund})

    def test_s445_fremder_messakteur_wird_nicht_gezaehlt(self):
        """FR-261, 1: Die Zählung selbst schreibt nichts, wo laut Feld ein anderer misst."""
        story = self.aufbau()
        with kern.transaktion() as db:  # Bestand: Messvorschrift neben einem anderen Messakteur
            db.execute("UPDATE kriterien SET misst = 'Prüfzelle' WHERE eintrag = ? AND schluessel = 's2'", (story,))
            db.execute("UPDATE kriterien SET misst = 'Architekt' WHERE eintrag = ? AND schluessel = 's3'", (story,))
        self.nichts_gezaehlt(story, "messakteur_ausserhalb")

    def test_s445_ohne_werkzeug_der_plattform_wird_nicht_gezaehlt(self):
        story = self.aufbau()
        self.ohne_werkzeug("Plattform")
        self.nichts_gezaehlt(story, "messwerkzeug_ausserhalb")

    def test_zaehlt_tests_und_dateien_am_berichteten_stand(self):
        story = self.aufbau()
        runde, commit = self.stand(story)
        text = self.zaehlen(story, self.lauf(story))
        self.assertIn("gezählt: s2, s3", text)
        zeilen = self.ergebnisse(story)
        self.assertEqual([(z["schluessel"], z["status"], z["quelle"], z["wert"], z["soll"], z["produkt"], z["commit_hash"], z["von"]) for z in zeilen],
                         [("s2", "erfuellt", "zaehlung", "3", ">= 1", "probe", commit, "takt"), ("s3", "erfuellt", "zaehlung", "2", ">= 2", "probe", commit, "takt")])
        self.assertEqual((zeilen[0]["beleg"], zeilen[1]["beleg"]), ("PR-1", f"git ls-tree {commit[:12]}"))
        kette = self.letzter("zaehlung.nach_prueflauf")
        self.assertEqual((kette["agent"], kette["daten"]["ergebnisse"], kette["daten"]["zurueckgegeben"]),
                         ("takt", {"s2": zeilen[0]["id"], "s3": zeilen[1]["id"]}, False))
        self.assertEqual(self.eintrag(story)["status"], "in_arbeit")
        with kern.lesen() as db:
            lage = backlog.abnahme_lage(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())
        self.assertEqual(([k["schluessel"] for k in lage["offen"]], sorted(e["schluessel"] for e in lage["ergebnisse"])), ([], ["s2", "s3"]),
                         "gezählte Formen misst der T-PO nicht mehr")
        self.zaehlen(story, self.lauf(story, kennung="PR-2"))
        self.assertEqual(len(self.ergebnisse(story)), 2, "derselbe Stand zählt nur einmal")

    def test_nicht_erfuellt_gibt_zurueck_hoechstens_rueckgaben_max(self):
        story = self.aufbau(tests_soll=5)
        text = self.zaehlen(story, self.lauf(story))
        self.assertIn("zurück an den T-UT", text)
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["status"], eintrag["auto_rueckgaben"]), ("zurueck", 1))
        with kern.lesen() as db:
            rueck = dict(db.execute("SELECT * FROM rueckgaben WHERE eintrag = ?", (story,)).fetchone())
        self.assertEqual((rueck["art"], rueck["kriterium"], rueck["automatisch"], rueck["von"]), ("zaehlung", "s2", 1, "takt"))
        self.assertIn("T-UT", rueck["grund"])
        self.assertIn("Ist 3", rueck["grund"])
        self.assertEqual(self.letzter("prueflauf.zurueckgeben")["daten"]["art"], "zaehlung")
        # Grenze: nach RUECKGABEN_MAX automatischen Rückgaben der Art zaehlung keine weitere, die Story geht weiter bis zum Abnahmetor des T-PO.
        with kern.transaktion() as db:
            for i in range(zaehlung.RUECKGABEN_MAX - 1):
                ergebnisse.rueckgabe_schreiben(db, story, eintrag["runde"], "zaehlung", "takt", kriterium="s2", automatisch=True, grund="vorher")
            commit = db.execute("SELECT commit_hash FROM berichtsstaende WHERE story = ?", (story,)).fetchone()[0]
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, 'probe', ?, 'B-2', 't')",
                       (story, eintrag["runde"], commit))
        self.setze(story, status="in_arbeit", bericht_fertig=1)
        text = self.zaehlen(story, self.lauf(story, kennung="PR-2"))
        self.assertIn("keine weitere: der T-PO entscheidet in der Abnahme", text)
        self.assertEqual(self.eintrag(story)["status"], "in_arbeit")
        self.assertTrue(self.letzter("zaehlung.nach_prueflauf")["daten"]["steht"])
        self.assertEqual([z["schluessel"] for z in self.ergebnisse(story)], ["s2", "s3"], "derselbe Stand, kein zweites Ergebnis")
        with kern.lesen() as db:
            lage = backlog.abnahme_lage(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())
            with self.assertRaises(kern.Verweigert) as fehler:
                backlog._ergebnisse_tor(lage)
        self.assertEqual(fehler.exception.grund, "zaehlung_nicht_erfuellt")

    def test_nicht_zaehlbar_schreibt_nichts(self):
        story = self.aufbau()
        rot = self.lauf(story, kennung="PR-9")
        rot["daten"]["ergebnis"] = "rot"
        self.assertIsNone(self.zaehlen(story, rot), "nur nach grün")
        self.assertIsNone(self.zaehlen(story, {"status": "REFUSED", "grund": "stop", "daten": {}}))
        falsch = self.lauf(story, kennung="PR-8")
        falsch["daten"]["runde"] += 1
        self.assertIsNone(self.zaehlen(story, falsch), "nur die laufende Runde")
        with mock.patch.object(prueflauf, "koepfe", return_value=[]):
            text = self.zaehlen(story, self.lauf(story, ausgabe="Ran 3 tests in 0.1s", kennung="PR-2"))
        self.assertIn("s2 ohne_summe", text)
        self.assertIn("s3 kein_arbeitsbaum", text)
        with mock.patch.object(prueflauf, "koepfe", side_effect=kern.Verweigert("git_konfiguration_unsicher")):
            self.assertIn("s3 kein_arbeitsbaum", self.zaehlen(story, self.lauf(story, ausgabe="", kennung="PR-5")))
        baeume = prueflauf.koepfe(story)
        with mock.patch.object(prueflauf, "koepfe", return_value=baeume), mock.patch.object(prueflauf, "_git", side_effect=kern.Verweigert("git_konfiguration_unsicher")):
            text = self.zaehlen(story, self.lauf(story, commit="0" * 40, kennung="PR-3"))
        self.assertIn("s2 nicht_am_berichteten_stand", text)
        self.assertIn("s3 git_konfiguration_unsicher", text)
        with mock.patch.object(prueflauf, "koepfe", return_value=baeume), mock.patch.object(prueflauf, "_git", side_effect=OSError("weg")):
            text = self.zaehlen(story, self.lauf(story, pruefung="andere", kennung="PR-4"))
        self.assertIn("s2 kein_lauf", text)
        self.assertIn("s3 git_fehler", text)
        self.assertEqual(self.ergebnisse(story), [])
        self.assertEqual(self.letzter("zaehlung.nach_prueflauf")["daten"]["nicht_gezaehlt"], {"s2": "kein_lauf", "s3": "git_fehler"})
        with kern.lesen() as db:
            lage = backlog.abnahme_lage(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())
        self.assertEqual([(k["schluessel"], k["grund"]) for k in lage["offen"]], [("s2", "nicht_gezaehlt"), ("s3", "nicht_gezaehlt")], "dann misst der T-PO")

    @test_prueflauf.mit_sandbox
    def test_echter_prueflauf_zaehlt_aus_der_gespeicherten_ausgabe(self):
        """Ende zu Ende: ein echter Prüflauf in der Sandbox speichert das Ende der Ausgabe, die Zählung liest daraus die Summe von unittest."""
        story = self.aufbau()
        antwort = prueflauf.ausfuehren(story)
        with kern.lesen() as db:
            info = [dict(z) for z in db.execute("SELECT kriterium, pruefung, ergebnis, grund, ausgabe FROM prueflaeufe WHERE story = ?", (story,))]
        self.assertEqual(self.ok(antwort)["ergebnis"], "gruen", info)
        with kern.lesen() as db:
            ausgabe = db.execute("SELECT ausgabe FROM prueflaeufe WHERE story = ? ORDER BY rowid DESC LIMIT 1", (story,)).fetchone()[0]
        erwartet = zaehlung.summe(ausgabe)["tests"]
        self.assertGreaterEqual(erwartet, 1)
        zaehlung.nach_prueflauf(story, antwort)
        zeilen = {z["schluessel"]: z for z in self.ergebnisse(story)}
        self.assertEqual((zeilen["s2"]["status"], zeilen["s2"]["wert"], zeilen["s2"]["beleg"]), ("erfuellt", str(erwartet), antwort["id"]))
        self.assertEqual((zeilen["s3"]["status"], zeilen["s3"]["wert"]), ("erfuellt", "2"))

    def test_story_bewegt_waehrend_der_zaehlung(self):
        story = self.aufbau()
        echt = prueflauf.koepfe

        def bewegen(kennung):
            self.setze(story, fence=self.eintrag(story)["fence"] + 1)
            return echt(kennung)
        with mock.patch.object(prueflauf, "koepfe", side_effect=bewegen):
            self.assertIn("während der Zählung bewegt", self.zaehlen(story, self.lauf(story)))
        self.assertEqual(self.ergebnisse(story), [])

    def test_takt_zaehlt_nach_dem_pruefllauf(self):
        story = self.aufbau()
        antwort = self.lauf(story)
        with mock.patch.object(prueflauf, "ausfuehren", return_value=antwort):
            takt._starten({"art": "prueflauf", "gegenstand": story, "agent": None})
        self.assertEqual([z["schluessel"] for z in self.ergebnisse(story)], ["s2", "s3"])
        with mock.patch.object(prueflauf, "ausfuehren", return_value=antwort), mock.patch.object(zaehlung, "_formen", side_effect=RuntimeError("kaputt")):
            takt._starten({"art": "prueflauf", "gegenstand": story, "agent": None})
        self.assertEqual(self.letzter("takt.nebenher_fehler")["daten"], {"schritt": "zaehlung", "fehler": "RuntimeError", "handlung": "takt.nebenher_fehler", "freigabe_art": ""}, "ein Fehler hält den Takt nicht an")


class HinweisVorFreigabe(ZaehlbarTest):
    """C5: Vor der Planfreigabe zeigt `./firma freigabe` je Ziel die zahl-Kriterien an Stories mit und ohne Messvorschrift. Keine Sperre."""

    def test_hinweis_je_ziel_und_erteilen_geht(self):
        story = self.story_entwurf()
        self.ok(self.setzen(story, "s1", "Fehler gezählt", "zahl", messung=ZAEHLEN))
        self.ok(self.setzen(story, "s2", "Ladezeit unter 2 s", "zahl"))
        self.ok(self.setzen(story, "s3", "Text verständlich", "urteil"))
        with self.als("a1-po"):
            self.ok(backlog.bereit_setzen(story))
        planung_id = self.planung_von(story)["id"]
        with kern.lesen() as db:
            ziel = db.execute("SELECT f.parent FROM eintraege s JOIN eintraege f ON f.id = s.parent WHERE s.id = ?", (story,)).fetchone()[0]
        self.teams_fertig(planung_id)
        with kern.lesen() as db:
            self.assertEqual(zaehlung.formen_je_ziel(db, planung_id), [{"ziel": ziel, "mit": 1, "ohne": 1, "ohne_liste": [f"{story}:s2"]}])
        with self.als("stabs-agent"):
            antrag = self.ok(freigabe.freigabe_anfragen("planung", f"Planung {planung_id}", "Probe", "keines", "ablehnen", "Vorlage", {"planung": planung_id}))["id"]
        zeile = next(z for z in self.ok(freigabe.liste_mensch())["freigaben"] if z["id"] == antrag)
        text = cli._freigabe_zeile(zeile)
        self.assertIn(f"Zahl-Kriterien an Stories unter {ziel}: 1 mit Messvorschrift (zählt die Plattform), 1 ohne (misst der T-PO): {story}:s2", text)
        self.assertIn("Hinweis, keine Sperre", text)
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
        with kern.lesen() as db:
            self.assertEqual(zaehlung.hinweis_zeilen(db, "PL-99"), [], "unbekannte Planung: kein Hinweis")
