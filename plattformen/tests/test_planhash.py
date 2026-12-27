"""S-435 (Z-38 A-k7, G-38 Teil): Der Messbefehl je Kriterium steht im Plan-Hash. Ein geänderter Messbefehl ändert den Hash."""
import json

from hilfe import FirmaTest, kleines_modell, schreibe_json

import backlog
import freigabe
import kern
import planung

BEFEHL_NEU = ["python3", "-m", "unittest", "discover", "-s", "tests/schmal"]
ZAEHLEN = '{"regel":"tests_gezaehlt","quelle":"unittest:fehlschlaege","soll":{"op":"==","wert":0}}'


class PlanInPhaseC(FirmaTest):
    """Aufbau ohne eigene Tests: Die Planung steht in Phase C, `kriterium_traegt` geht noch in beide Richtungen."""

    def setUp(self):
        super().setUp()
        self.story = self.story_bereit(freigeben=False, pruefung="unittest")  # s1: Prüfart test mit der benannten Prüfung unittest
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(self.story, "s2", "ohne roten Test", "zahl", messung=ZAEHLEN))
            self.ok(backlog.kriterium_setzen(self.story, "s3", "Urteil", "urteil"))
        self.p = self.planung_von(self.story)["id"]

    def modell_mit(self, kennung, **felder):
        """Schreibt das Modell neu, mit geänderten Feldern der benannten Prüfung `kennung`; ohne Felder fehlt sie."""
        modell = kleines_modell()
        liste = modell["platforms"]["pruefungen"]
        if felder:
            next(e for e in liste if e["id"] == kennung).update(felder)
        else:
            liste[:] = [e for e in liste if e["id"] != kennung]
        schreibe_json(self.home / "laufzeit" / "modell.json", modell)

    def stand(self):
        with self.als("a1-po"):
            return self.ok(planung.planung_lesen(self.p))["plan_hash"]

    def je_kriterium(self, stand):
        return {k["schluessel"]: k["sha256"] for k in stand["messbefehle"] if k["eintrag"] == self.story}

    def geaendert(self, vorher, nachher):
        alt, neu = self.je_kriterium(vorher), self.je_kriterium(nachher)
        return sorted(k for k in alt if alt[k] != neu[k])

    def oben_von_story(self):
        """Ein Kriterium des Features über der Story als `<Eintrag>:<Schlüssel>`."""
        with kern.lesen() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (self.story,)).fetchone()["parent"]
            return f"{feature}:{backlog._kriterien_aktuell(db, feature)[0]['schluessel']}"

    def traegt(self, **mehr):
        with self.als("a1-po"):
            self.ok(backlog.kriterium_traegt(self.story, "s2", self.oben_von_story(), **mehr))


class PlanHashTraegt(PlanInPhaseC):
    """S-448 (Z36-k6): Zuordnen und Entfernen vor der Vorlage; in Vorlage und Antrag ist die Planung eingefroren."""

    def test_s448_traegt_steht_im_plan_hash(self):
        vorher = self.stand()
        self.traegt()
        dazu = self.stand()
        self.assertNotEqual(dazu["sha256"], vorher["sha256"])
        self.assertEqual(dazu["messbefehle"], vorher["messbefehle"])  # nur die Zuordnung ist neu, kein Messbefehl
        self.traegt(entfernen=True)
        self.assertEqual(self.stand(), vorher)

    def test_s448_negativ_aufgefrischte_traegerfassung_laesst_den_hash(self):
        self.traegt()
        vorher = self.stand()
        with kern.transaktion() as db:
            geaendert = db.execute("UPDATE kriterium_traeger SET traeger_version = traeger_version + 1 WHERE eintrag = ? AND schluessel = 's2'", (self.story,))
            self.assertEqual(geaendert.rowcount, 1)
        self.assertEqual(self.stand(), vorher)


class PlanHash(PlanInPhaseC):
    def setUp(self):
        super().setUp()
        self.teams_fertig(self.p)

    def test_jedes_kriterium_des_plans_steht_mit_hash_im_plan_hash(self):
        stand = self.stand()
        with kern.lesen() as db:
            story = db.execute("SELECT parent FROM eintraege WHERE id = ?", (self.story,)).fetchone()
            ziel = db.execute("SELECT parent FROM eintraege WHERE id = ?", (story["parent"],)).fetchone()["parent"]
            erwartet = sorted((nr, k["schluessel"]) for nr in (ziel, story["parent"], self.story) for k in backlog._kriterien_aktuell(db, nr))
        self.assertEqual(sorted((k["eintrag"], k["schluessel"]) for k in stand["messbefehle"]), erwartet)
        self.assertEqual(sorted(self.je_kriterium(stand)), ["s1", "s2", "s3"])
        self.assertRegex(stand["sha256"], r"\A[0-9a-f]{64}\Z")
        self.assertEqual((stand["beantragt"], stand["wie_beantragt"]), (None, None))  # noch kein Antrag
        self.assertEqual(self.stand(), stand)

    def test_geaenderter_befehl_aendert_den_hash_auch_ohne_neue_kriteriumsversion(self):
        vorher = self.stand()
        self.modell_mit("unittest", befehl=BEFEHL_NEU)
        nachher = self.stand()
        self.assertNotEqual(nachher["sha256"], vorher["sha256"])
        self.assertEqual(self.geaendert(vorher, nachher), ["s1", "s2"])  # s2 zählt über die Quelle der Messvorschrift dieselbe Prüfung

    def test_geaenderte_umgebung_und_entfernte_pruefung_aendern_den_hash(self):
        vorher = self.stand()
        self.modell_mit("unittest", umgebung="pruefumgebung")
        self.assertEqual(self.geaendert(vorher, self.stand()), ["s1", "s2"])
        self.modell_mit("unittest")  # die Prüfung gibt es nicht mehr
        weg = self.stand()
        self.assertNotEqual(weg["sha256"], vorher["sha256"])
        self.assertEqual(self.geaendert(vorher, weg), ["s1", "s2"])

    def test_negativ_zeitlimit_und_fremde_pruefung_lassen_den_hash(self):
        vorher = self.stand()
        self.modell_mit("unittest", zeitlimit_s=90)
        self.assertEqual(self.stand(), vorher)
        self.modell_mit("ruff", befehl=["python3", "-m", "ruff", "check", "src"])  # kein Kriterium des Plans nennt ruff
        self.assertEqual(self.stand(), vorher)

    def test_jedes_messfeld_des_kriteriums_aendert_den_messbefehl(self):
        bekannt = {}
        kriterium = dict(messbar="m", pruefart="urteil", pruefung="", messung="", misst="Prüfzelle", ort="aussen_notiz")
        summe = planung._sha256_kanonisch(planung._messbefehl(kriterium, bekannt))
        for feld, wert in (("messbar", "Messung: anders"), ("pruefart", "fachreview"), ("pruefung", "regel"), ("misst", "T-PO"), ("ort", "abnahmenotiz")):
            with self.subTest(feld=feld):
                self.assertNotEqual(planung._sha256_kanonisch(planung._messbefehl({**kriterium, feld: wert}, bekannt)), summe)
        zahl = {**kriterium, "pruefart": "zahl", "messung": ZAEHLEN}
        self.assertNotEqual(planung._sha256_kanonisch(planung._messbefehl(zahl, bekannt)),
                            planung._sha256_kanonisch(planung._messbefehl({**zahl, "messung": ZAEHLEN.replace('"wert":0', '"wert":1')}, bekannt)))

    def test_antrag_haelt_den_hash_fest_und_eine_aenderung_nach_der_freigabe_faellt_auf(self):
        vorher = self.stand()
        with self.als("stabs-agent"):  # ein mitgegebener Wert zählt nicht
            antrag = self.ok(freigabe.freigabe_anfragen("planung", "P", "w", "r", "rb", "n", {"planung": self.p, "plan_hash": "0" * 64}))["id"]
            gegenstand = self.ok(freigabe.freigabe_status(antrag))["gegenstand"]
        self.assertEqual(gegenstand, {"planung": self.p, "plan_hash": vorher["sha256"]})
        self.assertEqual(self.letzter("freigabe.freigabe_anfragen")["daten"]["plan_hash"], vorher["sha256"])
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
        self.assertEqual(self.letzter("freigabe.erteilen")["daten"]["gegenstand"]["plan_hash"], vorher["sha256"])
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(self.story))  # Negativ: Die Umsetzung ändert nur den Status
        frei = self.stand()
        self.assertEqual((frei["sha256"], frei["beantragt"], frei["wie_beantragt"]), (vorher["sha256"], vorher["sha256"], True))
        self.modell_mit("unittest", befehl=BEFEHL_NEU)
        spaeter = self.stand()
        self.assertEqual((spaeter["beantragt"], spaeter["wie_beantragt"]), (vorher["sha256"], False))
        self.assertNotEqual(spaeter["sha256"], vorher["sha256"])

    def test_s448_traegt_nach_der_freigabe_faellt_auf(self):
        with self.als("stabs-agent"):
            antrag = self.ok(freigabe.freigabe_anfragen("planung", "P", "w", "r", "rb", "n", {"planung": self.p}))["id"]
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
        self.assertTrue(self.stand()["wie_beantragt"])
        self.traegt()  # nach der Freigabe nur nachträglich (0.16.6)
        self.assertFalse(self.stand()["wie_beantragt"])

    def test_antrag_aus_dem_bestand_ohne_hash(self):
        with self.als("stabs-agent"):
            antrag = self.ok(freigabe.freigabe_anfragen("planung", "P", "w", "r", "rb", "n", {"planung": self.p}))["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE freigaben SET gegenstand = ? WHERE id = ?", (json.dumps({"planung": self.p}), antrag))
        stand = self.stand()
        self.assertEqual((stand["beantragt"], stand["wie_beantragt"]), (None, None))
