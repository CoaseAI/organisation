"""S-1678 (G1): Zielantrag und Erteilung bei ausgeschalteter Zielphase, mit Sicherheitsfilter und Bindung an die beantragte Fassung.

Anders als in test_p1_probefirma.py gilt hier der echte Schalter (`runden_wie_bei_an = False`). Die Zielphase ist in jedem Test aus, solange er nicht selbst
schaltet. Was an der Plattform vorbei geändert wird (`UPDATE`), steht für einen Bestand oder Fehler: Die Werkzeuge sperren ein Ziel mit offenem Antrag.

Checked by: S-1678:k1, S-1678:k2, S-1678:k3."""
import json
import unittest
from unittest import mock

import test_p1_probefirma as p1  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal

import kern
import teilfreigabe
import zielpruefung


class Bindung(p1.ZielphaseTest):
    runden_wie_bei_an = False

    def setUp(self):
        super().setUp()
        self.schalten("aus")

    def sql(self, befehl, *werte):
        with kern.transaktion() as db:
            db.execute(befehl, werte)

    def status(self, ziel):
        with kern.lesen() as db:
            return zielpruefung.ziel_status(db, ziel)

    def beantragt(self, ziel=None):
        ziel = ziel or self.ziel_entwurf()
        return ziel, self.ok(self.antrag(ziel))["id"]

    def von_mensch(self, ziel):
        """Ein Entwurf eines Menschen braucht auch bei Schalter an keinen Zielvorgang."""
        self.sql("UPDATE eintraege SET ersteller = 'mensch:gruender' WHERE id = ?", ziel)

    def wirkt_nicht(self, ziel, antrag, grund):
        antwort = self.nein(self.erteilen(antrag), grund)
        with kern.lesen() as db:
            freigabe = db.execute("SELECT status FROM freigaben WHERE id = ?", (antrag,)).fetchone()["status"]
        self.assertEqual((self.status(ziel), freigabe), ("entwurf", "offen"))
        return antwort


class OhneZielphase(Bindung):
    """k1."""

    def test_aus_antrag_und_erteilung_ohne_vorgang_prueflauf_und_runde(self):
        ziel, antrag = self.beantragt()
        self.assertEqual(self.gegenstand(antrag), {"eintrag": ziel, **self.gebunden(ziel)})
        self.ok(self.erteilen(antrag))
        self.assertEqual((self.status(ziel), self.anzahl("ziel_vorgaenge"), self.anzahl("ziel_prueflaeufe"), self.anzahl("ziel_runden")), ("bereit", 0, 0, 0))

    def test_aus_auch_mit_gespeichertem_prueflauf_und_offener_runde(self):
        for mit_runde in (False, True):
            with self.subTest(mit_runde=mit_runde):
                ziel = self.ziel_entwurf(f"Beispiel mit Lauf {mit_runde}")
                self.prueflauf(ziel)
                if mit_runde:
                    self.vorlegen(ziel, lauf=False)
                antrag = self.beantragt(ziel)[1]
                self.assertEqual(self.gegenstand(antrag), {"eintrag": ziel, **self.gebunden(ziel)})
                self.ok(self.erteilen(antrag))
                self.assertEqual(self.status(ziel), "bereit")

    def test_aus_mitgegebene_werte_eines_prueflaufs_werden_verweigert(self):
        ziel = self.ziel_entwurf()
        self.prueflauf(ziel)
        for feld in ("kontext_sha256", "vorlage_sha256", "antwort_sha256", "protokoll_sha256"):
            with self.subTest(feld=feld):
                self.nein(self.antrag(ziel, **{feld: "0" * 64}), "zielantrag_hash_abweichung")
        self.assertEqual(self.anzahl("freigaben"), 0)

    def test_gegenfall_an_kein_antrag_ohne_vorgang(self):
        ziel = self.ziel_entwurf()
        self.schalten("an")
        self.nein(self.antrag(ziel), "p1_ohne_vorgang")
        self.assertEqual(self.anzahl("freigaben"), 0)

    def test_gegenfall_an_prueflauf_verlangt_die_passende_runde(self):
        ziel = self.ziel_entwurf()
        self.prueflauf(ziel)
        self.von_mensch(ziel)
        self.schalten("an")
        self.nein(self.antrag(ziel), "zielrunde_nicht_passend")
        self.assertEqual(self.anzahl("freigaben"), 0)

    def test_gegenfall_an_erteilung_verlangt_die_passende_runde(self):
        ziel = self.ziel_entwurf()
        self.prueflauf(ziel)
        antrag = self.beantragt(ziel)[1]
        self.schalten("an")
        self.wirkt_nicht(ziel, antrag, "zielrunde_nicht_passend")

    def test_offener_vorgang_behaelt_seine_tore_auch_bei_aus(self):
        self.schalten("an")
        vorgang, ziel = self.eroeffnen(), self.ziel_entwurf()
        self.melden(vorgang, ziel)
        self.schalten("aus")
        self.nein(self.antrag(ziel), "p1_fuehrt_plattform")

    def test_unbekannter_schalter_verweigert_antrag_und_erteilung(self):
        ziel, antrag = self.beantragt()
        self.schalten("kaputt")
        self.wirkt_nicht(ziel, antrag, "zielphase_daten_ungueltig")
        self.nein(self.antrag(self.ziel_entwurf("Zweites Beispiel")), "zielphase_daten_ungueltig")

    def test_teilfreigabe_braucht_weiter_die_runde(self):
        ziel = self.ziel_entwurf()
        self.prueflauf(ziel)
        antrag = self.beantragt(ziel)[1]
        daten = self.home / "teilfreigabe.json"
        daten.write_text(json.dumps({"version": 1, "schalter": "an"}), encoding="utf-8")
        with mock.patch.object(teilfreigabe, "DATEI", daten):
            self.weigert("zielrunde_nicht_passend", self.gruender, teilfreigabe.erteilen, antrag, ["k1"], {})


class Sicherheitsfilter(Bindung):
    """k2."""
    BOESE = p1.Sicherheitsfilter.T07

    def test_antrag_mit_befund_im_zielfeld_wird_verweigert(self):
        for feld in zielpruefung.ZIEL_FELDER:
            with self.subTest(feld=feld):
                ziel = self.ziel_entwurf(f"Beispiel {feld}")
                self.sql(f"UPDATE eintraege SET {feld} = ? WHERE id = ?", self.BOESE, ziel)
                self.nein(self.antrag(ziel), "sicherheit_treffer")
        self.assertEqual(self.anzahl("freigaben"), 0)

    def test_antrag_mit_befund_im_kriterium_wird_verweigert(self):
        ziel = self.ziel_entwurf()
        self.sql("UPDATE kriterien SET messbar = ? WHERE eintrag = ?", self.BOESE, ziel)
        self.nein(self.antrag(ziel), "sicherheit_treffer")
        self.assertEqual(self.anzahl("freigaben"), 0)

    def test_sauberer_text_geht_durch(self):
        ziel, antrag = self.beantragt()
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.status(ziel), "bereit")

    def test_erteilung_mit_befund_im_zielfeld_wird_verweigert(self):
        ziel, antrag = self.beantragt()
        self.sql("UPDATE eintraege SET wozu = ? WHERE id = ?", self.BOESE, ziel)
        self.wirkt_nicht(ziel, antrag, "sicherheit_treffer")

    def test_erteilung_mit_befund_im_kriterium_wird_verweigert(self):
        ziel, antrag = self.beantragt()
        self.sql("UPDATE kriterien SET messbar = ? WHERE eintrag = ?", self.BOESE, ziel)
        self.wirkt_nicht(ziel, antrag, "sicherheit_treffer")

    def test_an_der_filter_gilt_ebenso(self):
        ziel = self.ziel_entwurf()
        self.von_mensch(ziel)
        self.schalten("an")
        antrag = self.beantragt(ziel)[1]
        self.sql("UPDATE eintraege SET was = ? WHERE id = ?", self.BOESE, ziel)
        self.wirkt_nicht(ziel, antrag, "sicherheit_treffer")


class BeantragteFassung(Bindung):
    """k3."""

    def geaendert(self, ziel, antrag):
        antwort = self.wirkt_nicht(ziel, antrag, "zielantrag_hash_abweichung")
        self.assertIn("ziel_sha256", json.dumps(antwort))

    def test_unveraendert_wird_erteilt(self):
        ziel, antrag = self.beantragt()
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.status(ziel), "bereit")

    def test_geaendertes_zielfeld_wirkt_nicht(self):
        for feld in zielpruefung.ZIEL_FELDER:
            with self.subTest(feld=feld):
                ziel, antrag = self.beantragt(self.ziel_entwurf(f"Beispiel {feld}"))
                self.sql(f"UPDATE eintraege SET {feld} = 'Eine andere Fassung' WHERE id = ?", ziel)
                self.geaendert(ziel, antrag)

    def test_geaendertes_kriterium_wirkt_nicht(self):
        for spalte, wert in (("messbar", "HALLO.md liegt anders vor"), ("pruefart", "zahl"), ("stufe", "soll"), ("version", 2)):
            with self.subTest(spalte=spalte):
                ziel, antrag = self.beantragt(self.ziel_entwurf(f"Beispiel {spalte}"))
                self.sql(f"UPDATE kriterien SET {spalte} = ? WHERE eintrag = ?", wert, ziel)
                self.geaendert(ziel, antrag)

    def test_entferntes_kriterium_wirkt_nicht(self):
        ziel = self.ziel_entwurf()
        with self.als("stabs-agent"):
            self.ok(p1.backlog.kriterium_setzen(ziel, "k2", "README.md nennt den Start", "urteil"))
        antrag = self.beantragt(ziel)[1]
        self.sql("DELETE FROM kriterien WHERE eintrag = ? AND schluessel = 'k2'", ziel)
        self.geaendert(ziel, antrag)

    def test_antrag_ohne_gebundene_fassung_wirkt_nicht(self):
        ziel, antrag = self.beantragt()
        self.sql("UPDATE freigaben SET gegenstand = json_remove(gegenstand, '$.ziel_sha256') WHERE id = ?", antrag)
        self.geaendert(ziel, antrag)

    def test_fremder_wert_im_bestand_wirkt_nicht(self):
        ziel, antrag = self.beantragt()
        for wert in ("0" * 64, "", None):
            with self.subTest(wert=wert):
                self.sql("UPDATE freigaben SET gegenstand = json_set(gegenstand, '$.ziel_sha256', ?) WHERE id = ?", wert, antrag)
                self.geaendert(ziel, antrag)

    def test_mitgegebener_fremder_wert_wird_beim_antrag_verweigert(self):
        ziel = self.ziel_entwurf()
        for wert in ("0" * 64, "", None):
            with self.subTest(wert=wert):
                self.nein(self.antrag(ziel, ziel_sha256=wert), "zielantrag_hash_abweichung")
        self.assertEqual(self.anzahl("freigaben"), 0)

    def test_an_die_bindung_gilt_ebenso(self):
        ziel = self.ziel_entwurf()
        self.von_mensch(ziel)
        self.schalten("an")
        antrag = self.beantragt(ziel)[1]
        self.sql("UPDATE eintraege SET was = 'Eine andere Fassung' WHERE id = ?", ziel)
        self.geaendert(ziel, antrag)


if __name__ == "__main__":
    unittest.main()
