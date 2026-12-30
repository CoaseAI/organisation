"""S-1674: `planpruefung_kriterium_lesen` seitenweise (gemeinsame Funktion aus S-1673), je Teilkriterium von k1 ein Test mit Gegenfall, und
`pruefung_kriterium_abgeben` über MCP erst, wenn derselbe Lauf jede Seite gelesen hat. Dazu k2: Lesen ändert nichts, bisherige Weigerungen zuerst."""
import unittest
from unittest import mock

import test_planpruefung_seiten as seiten
import test_s691_kriterien_k6 as k6

import kern
import planpruefer
import planpruefung

GRENZE = 40000


class Seiten(k6.Aufbau):
    """Freigegebene Planung, k6 und Werkzeug an, ein offener Antrag."""

    werkzeug_ein = k6.S691BefundeWerkzeug.werkzeug_ein
    werkzeug_aus = k6.S691BefundeWerkzeug.werkzeug_aus
    im_lauf = k6.S691BefundeWerkzeug.im_lauf
    lesen_werkzeug = k6.S691BefundeWerkzeug.lesen_werkzeug
    argumente = k6.S691BefundeWerkzeug.argumente
    abgeben_werkzeug = k6.S691BefundeWerkzeug.abgeben_werkzeug
    berichte = k6.S691BefundeWerkzeug.berichte

    def setUp(self):
        super().setUp()
        self.einschalten()
        self.werkzeug_ein()
        self.antrag = self.beantragt()["id"]

    def gross(self, zeichen=1_900_000, zeichenart="x"):
        self.sql("UPDATE eintraege SET braucht = ? WHERE id = ?", zeichenart * zeichen, self.story)

    def lesen(self, seite=0, lauf="L-s691", agent=k6.PRUEFER, antrag=None):
        return self.lesen_werkzeug(antrag or self.antrag, agent, seite, lauf)

    def abgeben(self, lauf="L-s691", eingabe=None):
        return self.abgeben_werkzeug(self.antrag, eingabe=eingabe, lauf=lauf)

    def alle_seiten(self, lauf="L-s691"):
        erste = self.lesen(lauf=lauf)
        self.ok(erste)
        antworten = [erste] + [self.lesen(n, lauf) for n in range(2, erste["daten"]["seiten"] + 1)]
        for antwort in antworten:
            self.ok(antwort)
        return antworten

    def pruefe_seiten(self, antworten):
        for antwort in antworten:
            self.assertLessEqual(len(kern.antwort_text(antwort)), GRENZE)
        return seiten.zusammensetzen([t for a in antworten for t in a["daten"]["teile"]])

    def test_s1674_a_jede_antwort_bleibt_unter_der_grenze(self):
        self.gross()
        self.assertGreater(len(str(self.stand(self.antrag)["paket"])), 1_800_000)
        antworten = self.alle_seiten()
        self.assertGreater(len(antworten), 45)
        self.pruefe_seiten(antworten)

    def test_s1674_a_gegenfall_kleines_paket_kommt_ganz(self):
        antwort = self.ok(self.lesen())
        self.assertNotIn("teile", antwort)
        self.assertEqual(antwort["paket"], self.stand(self.antrag)["paket"])
        self.assertEqual(self.ok(self.lesen(1)), antwort)

    def test_s1674_b_alle_seiten_ergeben_das_paket_und_der_hash_steht_auf_jeder(self):
        self.gross(120_000, "ä")
        stand = self.stand(self.antrag)
        eingabe = planpruefer.eingabe_sha256(stand["paket"])
        antworten = self.alle_seiten()
        ganz = self.pruefe_seiten(antworten)
        self.assertEqual(ganz["paket"], stand["paket"])
        self.assertEqual(planpruefer.eingabe_sha256(ganz["paket"]), eingabe)
        for nr, antwort in enumerate(antworten, 1):
            daten = antwort["daten"]
            self.assertEqual((daten["antrag"], daten["planung"], daten["plan_hash"], daten["plan_hash_vorher"], daten["eingabe_sha256"]),
                             (self.antrag, self.p, stand["nachher"], stand["vorher"], eingabe))
            self.assertEqual((daten["seite"], daten["seiten"], daten["naechste_seite"]), (nr, len(antworten), nr + 1 if nr < len(antworten) else None))

    def test_s1674_c_auftrag_und_checkliste_sind_vollstaendig_und_begrenzt(self):
        liste = planpruefer.checkliste()
        lang = {**liste, "auftrag": "A" * 100_000, "regeln": [{**liste["regeln"][0], "id": f"R-{n}", "lang": "ü" * 3000} for n in range(40)]}
        with mock.patch.object(planpruefer, "checkliste", lambda *a, **k: lang):
            ganz = self.pruefe_seiten(self.alle_seiten())
        self.assertEqual((ganz["auftrag"], ganz["regeln"]), (lang["auftrag"], lang["regeln"]))

    def test_s1674_d_abgeben_erst_nach_allen_seiten_desselben_laufs(self):
        self.gross(120_000)
        anzahl = self.ok(self.lesen(lauf="L-anderer"))["seiten"]
        self.assertGreater(anzahl, 2)
        alle = list(range(1, anzahl + 1))
        self.alle_seiten(lauf="L-anderer")
        antwort = self.abgeben()
        self.nein(antwort, "seiten_ungelesen")
        self.assertEqual(antwort["daten"]["fehlende_seiten"], alle, "ein anderer Lauf zählt nicht")
        for nr in alle:
            if nr != 2:
                self.ok(self.lesen(nr))
        antwort = self.abgeben()
        self.nein(antwort, "seiten_ungelesen")
        self.assertEqual(antwort["daten"]["fehlende_seiten"], [2])
        self.assertEqual(self.berichte(), 0)
        self.ok(self.lesen(2))
        self.ok(self.abgeben())
        self.assertEqual(self.berichte(), 1)

    def test_s1674_d_ohne_lauf_zaehlt_kein_lesen(self):
        self.ok(self.lesen(lauf=""))
        self.nein(self.abgeben(lauf=""), "seiten_ungelesen")
        self.assertEqual(self.berichte(), 0)

    def test_s1674_d_geaendertes_paket_ist_neu_zu_lesen(self):
        self.ok(self.lesen())
        self.gross(120_000)
        self.nein(self.abgeben(), "seiten_ungelesen")
        self.alle_seiten()
        self.ok(self.abgeben())

    def test_s1674_d_der_weg_ohne_mcp_bleibt(self):
        self.ok(self.bericht(self.antrag))

    def test_s1674_e_ungueltige_und_zu_hohe_seite(self):
        self.gross(120_000)
        anzahl = self.ok(self.lesen())["seiten"]
        for wert in (-1, True, "2", 1.5):
            with self.subTest(wert=wert):
                self.nein(self.lesen(wert), "seite_ungueltig")
        self.nein(self.lesen(anzahl + 1), "seite_ausserhalb")
        self.ok(self.lesen(anzahl))

    def test_s1674_k2_lesen_aendert_am_plan_nichts(self):
        self.gross(120_000)
        vorher = (self.plan_hash(), self.version(self.alt))
        self.alle_seiten()
        self.assertEqual((self.plan_hash(), self.version(self.alt)), vorher)
        self.assertEqual(self.berichte(), 0)

    def test_s1674_k2_weigerungen_des_lesens_kommen_vor_der_seite(self):
        self.nein(self.lesen(-1, agent="a1-autor-2"), "nur_planpruefer")
        self.nein(self.lesen(-1, agent="a1-po"), "pruefer_nicht_unabhaengig")
        self.nein(self.lesen(-1, antrag="KA-999"), "antrag_unbekannt")
        with self.als(None):
            self.ok(planpruefung.k6_ausschalten_mensch("gruender", "Befund"))
        self.nein(self.lesen(-1), "k6_aus")
        self.werkzeug_aus()
        self.nein(self.lesen(-1), planpruefung.WERKZEUG_AUS)

    def test_s1674_k2_weigerungen_des_berichts_kommen_vor_seiten_ungelesen(self):
        self.nein(self.abgeben(eingabe="b" * 64), "pruefung_eingabe_abweichend")
        self.ok(self.bericht(self.antrag))
        self.nein(self.abgeben(), "pruefung_bereits_da")

    def test_s1674_lesen_widerruf(self):
        """Widerrufstest (k11-widerruf, S-1674): Nach dem Ausschalten durch den Gründer verweigert das Lesen und hält keinen Lesestand fest."""
        def stand():
            with kern.lesen() as db:
                zeilen = db.execute("SELECT COUNT(*) FROM planpruefung_gelesen").fetchone()[0]
            return zeilen, len([e for e in self.kette() if e["art"] == "backlog.planpruefung_kriterium_lesen" and "seite" in e["daten"]])
        self.ok(self.lesen())
        self.assertEqual(stand(), (1, 1))
        self.werkzeug_aus()
        self.nein(self.lesen(lauf="L-danach"), planpruefung.WERKZEUG_AUS)
        self.assertEqual(stand(), (1, 1))


if __name__ == "__main__":
    unittest.main()
