"""S-1673: `planpruefung_lesen` seitenweise (Muster S-825), je Teilkriterium von k1 ein Test mit Gegenfall, und `pruefung_abgeben` über MCP erst, wenn
derselbe Lauf jede Seite gelesen hat."""
import re
import unittest
from unittest import mock

import test_s485_rechte as r

import kern
import planpruefer
import planpruefung
import planung

GRENZE = 40000
SCHRITT = re.compile(r"\[(\d+)\]|#text(\d+)|\.?([^.\[#]+)")


def zusammensetzen(teile):
    """Umkehrung von `planung._zerlegen` über alle Seiten in ihrer Reihenfolge."""
    wurzel = {}
    for teil in teile:
        ziel, schluessel = wurzel, None
        text = None
        for nr, abschnitt, name in SCHRITT.findall(teil["pfad"]):
            if abschnitt:
                text = int(abschnitt)
                break
            neu = int(nr) if nr else name
            if schluessel is not None:
                leer = [] if nr else {}
                if isinstance(ziel, list):
                    if schluessel == len(ziel):
                        ziel.append(leer)
                    ziel = ziel[schluessel]
                else:
                    ziel = ziel.setdefault(schluessel, leer)
            schluessel = neu
        wert = teil["wert"]
        if text:
            ziel[schluessel] += wert
        elif isinstance(ziel, list):
            ziel.append(wert)
        else:
            ziel[schluessel] = wert
    return wurzel


class Seiten(r.S485Test):
    def setUp(self):
        super().setUp()
        self.ein()

    def gross(self, zeichen=1_900_000, zeichenart="x"):
        self.sql("UPDATE eintraege SET braucht = ? WHERE id = ?", zeichenart * zeichen, self.story)

    def alle_seiten(self, lauf="L-s485"):
        erste = self.lesen(lauf=lauf)
        self.ok(erste)
        antworten = [erste] + [self.lesen(seite=n, lauf=lauf) for n in range(2, erste["daten"]["seiten"] + 1)]
        for antwort in antworten:
            self.ok(antwort)
        return antworten

    def paket(self):
        with kern.lesen() as db:
            return planung.eingabepaket(db, self.p)

    def pruefe_seiten(self, antworten):
        for antwort in antworten:
            self.assertLessEqual(len(kern.antwort_text(antwort)), GRENZE)
        return zusammensetzen([t for a in antworten for t in a["daten"]["teile"]])

    def test_s1673_a_jede_antwort_bleibt_unter_der_grenze(self):
        self.gross()
        self.assertGreater(len(str(self.paket())), 1_800_000)
        antworten = self.alle_seiten()
        self.assertGreater(len(antworten), 45)
        self.pruefe_seiten(antworten)

    def test_s1673_a_gegenfall_kleines_paket_kommt_ganz(self):
        antwort = self.ok(self.lesen())
        self.assertNotIn("teile", antwort)
        self.assertEqual(antwort["paket"], self.paket())
        self.assertEqual(self.ok(self.lesen(seite=1)), antwort)

    def test_s1673_b_alle_seiten_ergeben_das_paket_und_der_hash_steht_auf_jeder(self):
        self.gross(120_000, "ä")
        plan_hash, eingabe = self.eingabe()
        antworten = self.alle_seiten()
        ganz = self.pruefe_seiten(antworten)
        self.assertEqual(ganz["paket"], self.paket())
        self.assertEqual(planpruefer.eingabe_sha256(ganz["paket"]), eingabe)
        for nr, antwort in enumerate(antworten, 1):
            daten = antwort["daten"]
            self.assertEqual((daten["planung"], daten["plan_hash"], daten["eingabe_sha256"], daten["seite"], daten["seiten"]),
                             (self.p, plan_hash, eingabe, nr, len(antworten)))
            self.assertEqual(daten["naechste_seite"], nr + 1 if nr < len(antworten) else None)

    def test_s1673_c_auftrag_und_checkliste_sind_vollstaendig_und_begrenzt(self):
        liste = planpruefer.checkliste()
        lang = {**liste, "auftrag": "A" * 100_000, "regeln": [{**liste["regeln"][0], "id": f"R-{n}", "lang": "ü" * 3000} for n in range(40)]}
        with mock.patch.object(planpruefer, "checkliste", lambda *a, **k: lang):
            ganz = self.pruefe_seiten(self.alle_seiten())
        self.assertEqual((ganz["auftrag"], ganz["regeln"]), (lang["auftrag"], lang["regeln"]))

    def test_s1673_d_abgeben_erst_nach_allen_seiten_desselben_laufs(self):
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
                self.ok(self.lesen(seite=nr))
        antwort = self.abgeben()
        self.nein(antwort, "seiten_ungelesen")
        self.assertEqual(antwort["daten"]["fehlende_seiten"], [2])
        self.assertEqual(self.berichte(), 0)
        self.ok(self.lesen(seite=2))
        self.ok(self.abgeben())
        self.assertEqual(self.berichte(), 1)

    def test_s1673_d_ohne_lauf_zaehlt_kein_lesen(self):
        self.ok(self.lesen(lauf=""))
        self.nein(self.abgeben(lauf=""), "seiten_ungelesen")
        self.assertEqual(self.berichte(), 0)

    def test_s1673_d_geaendertes_paket_ist_neu_zu_lesen(self):
        self.lesen_alles()
        self.gross(120_000)
        self.nein(self.abgeben(), "seiten_ungelesen")
        self.lesen_alles()
        self.ok(self.abgeben())

    def test_s1673_d_der_weg_ohne_mcp_bleibt(self):
        plan_hash, eingabe = self.eingabe()
        with self.als(r.PRUEFER):
            self.ok(planpruefung.pruefung_abgeben(self.p, eingabe, {"planung": self.p, "plan_hash": plan_hash, "urteil": "bestanden", "befunde": []}))

    def test_s1673_e_ungueltige_und_zu_hohe_seite(self):
        self.gross(120_000)
        anzahl = self.ok(self.lesen())["seiten"]
        for wert in (-1, True, "2", 1.5):
            with self.subTest(wert=wert):
                self.nein(self.lesen(seite=wert), "seite_ungueltig")
        self.nein(self.lesen(seite=anzahl + 1), "seite_ausserhalb")
        self.ok(self.lesen(seite=anzahl))

    def test_s1673_e_weigerungen_des_verbs_kommen_vor_der_seite(self):
        self.nein(self.lesen("a1-autor-2", seite=-1), "nur_planpruefer")
        self.aus()
        self.nein(self.lesen(seite=-1), planpruefung.WERKZEUG_AUS)

    def test_s1673_lesen_widerruf(self):
        """Widerrufstest (k11-widerruf, S-1673): Nach dem Ausschalten durch den Gründer verweigert das Lesen und hält keinen Lesestand fest."""
        def stand():
            with kern.lesen() as db:
                zeilen = db.execute("SELECT COUNT(*) FROM planpruefung_gelesen").fetchone()[0]
            return zeilen, len([e for e in self.kette() if e["art"] == "backlog.planpruefung_lesen" and "seite" in e["daten"]])  # ohne die Weigerung
        self.ok(self.lesen())
        self.assertEqual(stand(), (1, 1))
        self.aus()
        self.nein(self.lesen(lauf="L-danach"), planpruefung.WERKZEUG_AUS)
        self.assertEqual(stand(), (1, 1))


if __name__ == "__main__":
    unittest.main()
