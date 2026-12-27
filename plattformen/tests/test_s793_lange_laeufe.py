"""S-793 (F-217, Befund OPL-123): Lange Messläufe des Takts verteilen.

k1: Etappenlauf und Nachmessung laufen wie Story-Pflichtläufe im Container bzw. auf einem Messrechner; ihr Grün zählt nur gekoppelt mit grünem
org-mac-rest am selben Commit im selben Etappenlauf. k2: Teilmessungen laufen im Container bzw. auf einem Messrechner und zählen nie als volle Messung.
k3: `messimage.parallel` ist 6, der Container des Macs misst mit 6 Prozessen. k4: Negativtests.
Checked: plattformen/messlauf.py (`im_etappenlauf`, `container_teil`, `befehl_im_container`, `teil_befund`, `ausfuehren`), plattformen/etappenlauf.py
(`_messungen`, `mac_rest_anfordern`, `fortschreiben`), plattformen/container_lauf.py (`teil_befehl`, `pytest_teil_befehl`, Sammler `--namen`),
model/abschnitte/messimage.yaml."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

import yaml

from test_container_lauf import DIGEST
from test_messlauf import GRUEN, ROT
import test_messlauf_herkunft as herkunft
from test_messlauf_herkunft import ContainerTest

import container_lauf
import etappenlauf
import kern
import messlauf
import prueflauf

MODELL = Path(container_lauf.__file__).resolve().parent.parent / "model"


class EtappenlaufTest(ContainerTest):
    """Ein Etappenlauf EL-1 am Commit der Story, mit der Messung ML-1 (unittest) am Kopf."""

    def etappenlauf(self):
        story, _, commit = self.mit_baum()
        with kern.transaktion() as db:
            db.execute("INSERT INTO etappenlaeufe (id, planung, etappe, produkt, kopf, stories, zustand, begonnen) VALUES ('EL-1', 'PL-1', '1', 'organisation', ?, ?, "
                       "'messen', ?)", (commit, json.dumps([story]), kern.jetzt_iso()))
            lauf = dict(db.execute("SELECT * FROM etappenlaeufe WHERE id = 'EL-1'").fetchone())
            etappenlauf._messen(db, lauf, etappenlauf._traegerin(db, lauf), commit, "unittest", etappenlauf.KOPF)
        return story, commit, lauf

    def im_container(self, kennung, commit, **ergebnis):
        antwort = {"ergebnis": "gruen", "grund": "", "ausgabe": "Ran 3 tests in 0.1s\n\nOK\nprozesse: 6\n", "image_digest": DIGEST,
                   "rueckmeldung": self.rueckmeldung(commit), **ergebnis}
        with mock.patch.object(container_lauf, "messen", return_value=antwort) as container, mock.patch.object(prueflauf, "commit_pruefen") as mac:
            self.ok(messlauf.ausfuehren(kennung))
        mac.assert_not_called()
        container.assert_called_once()
        return container

    def auf_dem_mac(self, kennung, ergebnis):
        with mock.patch.object(container_lauf, "messen") as container, mock.patch.object(prueflauf, "commit_pruefen", return_value=ergebnis) as mac:
            self.ok(messlauf.ausfuehren(kennung))
        container.assert_not_called()
        mac.assert_called_once()

    def kopf(self, lauf):
        with kern.lesen() as db:
            return next(z for z in etappenlauf._messungen(db, lauf) if z["art"] == etappenlauf.KOPF)

    def mac_rest_anfordern(self, lauf):
        with kern.transaktion() as db:
            return etappenlauf.mac_rest_anfordern(db, lauf)


class EtappenlaufImContainer(EtappenlaufTest):
    """k1."""

    def test_k1_lauf_des_etappenlaufs_misst_im_container(self):
        _, commit, _ = self.etappenlauf()
        self.assertEqual(self.zeile("ML-1")["angefordert_von"], etappenlauf.ANFORDERER)
        self.im_container("ML-1", commit)
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["image_digest"], zeile["rechner"]), ("gruen", DIGEST, "firmen-mac"))
        self.assertEqual([z[0] for z in self.laeufe()], ["ML-1"], "den Mac-Rest fordert der Etappenlauf selbst an, nicht die Story-Kopplung")

    def test_k1_mac_rest_wird_messung_desselben_etappenlaufs(self):
        story, commit, lauf = self.etappenlauf()
        self.im_container("ML-1", commit)
        self.assertEqual(self.mac_rest_anfordern(lauf), [commit])
        self.assertEqual(self.mac_rest_anfordern(lauf), [], "einmal je Commit")
        rest = self.zeile("ML-2")
        self.assertEqual((rest["pruefung"], rest["commit_hash"], rest["story"], rest["angefordert_von"]), (messlauf.MAC_REST, commit, story, "takt"))
        with kern.lesen() as db:
            art = db.execute("SELECT etappenlauf, art FROM etappenlauf_messungen WHERE messlauf = 'ML-2'").fetchone()
        self.assertEqual(tuple(art), ("EL-1", etappenlauf.MAC))
        self.auf_dem_mac("ML-2", GRUEN)  # der Mac-Rest läuft nie im Container
        self.assertEqual(self.kopf(lauf)["ergebnis"], "gruen")

    def test_k1_fortschreiben_fordert_den_mac_rest_an(self):
        _, commit, lauf = self.etappenlauf()
        self.im_container("ML-1", commit)
        etappenlauf.fortschreiben(kern.modell())
        with kern.lesen() as db:
            self.assertEqual([tuple(z) for z in db.execute("SELECT pruefung, art FROM etappenlauf_messungen WHERE etappenlauf = 'EL-1' ORDER BY rowid")],
                             [("unittest", etappenlauf.KOPF), (messlauf.MAC_REST, etappenlauf.MAC)])

    def test_k1_etappenlauf_wird_gruen_erst_mit_gruenem_mac_rest(self):
        _, commit, lauf = self.etappenlauf()
        self.im_container("ML-1", commit)
        self.mac_rest_anfordern(lauf)
        self.auf_dem_mac("ML-2", GRUEN)
        with mock.patch.object(etappenlauf.planungen, "nach_abnahme"):
            with kern.transaktion() as db:
                etappenlauf._weiter(db, kern.modell(), lauf, [])
        with kern.lesen() as db:
            self.assertEqual(etappenlauf.letzter(db, "PL-1", 1, "organisation")["zustand"], "gruen")

    def test_k1_nachmessung_misst_im_container_und_zaehlt_gekoppelt(self):
        story, _, commit = self.mit_baum()
        with kern.transaktion() as db:
            eintrag = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())
            [lauf] = messlauf._nachmessen(db, kern.modell(), eintrag, [("organisation", commit, "unittest")])
        self.im_container(lauf["id"], commit)
        plan = [("organisation", commit, "unittest", [])]
        with kern.lesen() as db:
            self.assertEqual(messlauf.messplan_stand(db, plan)["fehlt"], [("organisation", commit, messlauf.MAC_REST, [])], "Grün ohne Mac-Rest zählt nicht")
        rest = next(z[0] for z in self.laeufe() if z[1] == messlauf.MAC_REST)
        self.auf_dem_mac(rest, GRUEN)
        with kern.lesen() as db:
            self.assertEqual(messlauf.messplan_stand(db, plan), {"fehlt": [], "rot": []})


class EtappenlaufNegativ(EtappenlaufTest):
    """k4: kein Grün eines Etappenlaufs oder einer Nachmessung ohne grünen org-mac-rest am selben Commit; kein stiller Rückfall auf native Mac-Läufe."""

    def test_k4_ohne_mac_rest_bleibt_der_etappenlauf_offen(self):
        _, commit, lauf = self.etappenlauf()
        self.im_container("ML-1", commit)
        self.assertEqual(self.kopf(lauf)["ergebnis"], "offen")
        with kern.transaktion() as db:
            self.assertEqual(etappenlauf._weiter(db, kern.modell(), lauf, []), "")
        with kern.lesen() as db:
            self.assertEqual(etappenlauf.letzter(db, "PL-1", 1, "organisation")["zustand"], "messen")

    def test_k4_roter_mac_rest_macht_den_etappenlauf_rot(self):
        _, commit, lauf = self.etappenlauf()
        self.im_container("ML-1", commit)
        self.mac_rest_anfordern(lauf)
        self.auf_dem_mac("ML-2", ROT)
        kopf = self.kopf(lauf)
        self.assertEqual((kopf["ergebnis"], kopf["grund"], kopf["mac_rest"]), ("rot", "mac_rest_rot", "ML-2"))

    def test_k4_mac_rest_ohne_ergebnis_ist_kein_gruen(self):
        _, commit, lauf = self.etappenlauf()
        self.im_container("ML-1", commit)
        self.mac_rest_anfordern(lauf)
        self.setzen("ML-2", zustand="fehler", grund="lauf_abgebrochen")
        self.assertEqual(self.kopf(lauf)["ergebnis"], "infra")

    def test_k4_mac_rest_einer_story_zaehlt_nicht_fuer_den_etappenlauf(self):
        story, commit, lauf = self.etappenlauf()
        self.im_container("ML-1", commit)
        self.offener_lauf(story, commit, messlauf.MAC_REST)
        self.setzen("ML-2", zustand="gruen")
        self.assertEqual(self.kopf(lauf)["ergebnis"], "offen", "nur der Mac-Rest im selben Etappenlauf koppelt")

    def test_k4_abgewiesener_container_faellt_nicht_auf_den_mac_zurueck(self):
        _, commit, lauf = self.etappenlauf()
        self.im_container("ML-1", commit, ergebnis="abgewiesen", grund="image_nicht_bereit", image_digest="")
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("fehler", "image_nicht_bereit"))
        self.assertEqual(self.kopf(lauf)["ergebnis"], "infra")
        self.assertEqual(self.mac_rest_anfordern(lauf), [])

    def test_k4_mac_lauf_des_etappenlaufs_braucht_keinen_mac_rest(self):
        """Ohne Schalter misst der Mac wie bisher den ganzen Lauf; ein Lauf ohne Image koppelt nicht."""
        _, _, lauf = self.etappenlauf()
        with mock.patch.object(kern, "konfiguration", return_value={"rechner": "firmen-mac"}):  # S-807: ohne Schalter, aber mit Rechner (fail-closed)
            self.auf_dem_mac("ML-1", GRUEN)
        self.assertEqual(self.kopf(lauf)["ergebnis"], "gruen")
        self.assertEqual(self.mac_rest_anfordern(lauf), [])


class TeilmessungImContainer(ContainerTest):
    """k2."""

    def definition(self):
        return prueflauf.pruefungen(kern.modell())["unittest"]

    def test_k2_teil_mit_neuen_testdateien_der_story(self):
        with mock.patch.object(prueflauf, "neu_in_umsetzung", return_value=["tests/test_neu.py"]):
            teil = messlauf.container_teil(self.definition(), kern.modell(), ["tests/test_a.py::K::test_x"], Path("/x"), "a" * 40)
        self.assertEqual(teil, {"art": "unittest", "auswahl": ["tests/test_a.py::K::test_x", "tests/test_neu.py"], "umsetzung": ["tests/test_neu.py"]})
        befehl = messlauf.befehl_im_container({}, self.definition(), teil)
        self.assertEqual(json.loads(befehl[befehl.index("--namen") + 1]), ["test_a.K.test_x", "test_neu"])

    def test_k2_datei_der_mac_liste_bleibt_auf_dem_mac(self):
        eigenes = {"platforms": {"macos_tests": [{"id": "test_a", "datei": "tests/test_a.py", "behandlung": "bleibt_auf_dem_mac"}]}}
        with mock.patch.object(prueflauf, "neu_in_umsetzung", return_value=[]):
            self.assertIsNone(messlauf.container_teil(self.definition(), eigenes, ["tests/test_a.py"], Path("/x"), "a" * 40))
            self.assertIsNotNone(messlauf.container_teil(self.definition(), eigenes, ["tests/test_b.py"], Path("/x"), "a" * 40))

    def test_k2_unbestimmte_neue_dateien_bleiben_auf_dem_mac(self):
        with mock.patch.object(prueflauf, "neu_in_umsetzung", side_effect=prueflauf._Fehler("kein_merge_base")):
            self.assertIsNone(messlauf.container_teil(self.definition(), kern.modell(), ["tests/test_a.py"], Path("/x"), "a" * 40))

    def test_k2_pytest_teil_und_messrechner(self):
        definition = {"id": "org-plattform-pytest", "befehl": ["python3", "-m", "pytest", "plattformen/tests", "-q"], "zeitlimit_s": 60}
        teil = {"art": "pytest", "auswahl": ["plattformen/tests/test_a.py::test_x"], "umsetzung": []}
        erwartet = ["python3", "-m", "pytest", "plattformen/tests/test_a.py::test_x", "-q", "-rA", "-p", "no:cacheprovider"]
        platforms = {"messrechner": [{"kennung": "MR2", "parallel": 8}], "messimage": {"parallel": 6}}
        self.assertEqual(messlauf.befehl_im_container(platforms, definition, teil), erwartet)
        self.assertEqual(messlauf.befehl_im_container(platforms, definition, teil, "MR2"), erwartet, "auf einem Messrechner dieselbe Teilmessung")
        unittest_teil = {"art": "unittest", "auswahl": ["tests/test_a.py"], "umsetzung": []}
        self.assertNotIn("--prozesse", messlauf.befehl_im_container(platforms, self.definition(), unittest_teil, "MR2"))
        with self.assertRaises(container_lauf.Abgewiesen):
            container_lauf.pytest_teil_befehl(["python3"], ["-k", "x"])
        with self.assertRaises(container_lauf.Abgewiesen):
            container_lauf.teil_befehl(["python3", "-m", "unittest", "discover", "-s", "tests"], [])

    def test_k2_teil_befund_aus_der_ausgabe(self):
        teil = {"art": "unittest", "auswahl": ["tests/test_a.py"], "umsetzung": ["tests/test_a.py"]}
        lauf = messlauf.teil_befund(teil, {"ergebnis": "rot", "ausgabe": ROT["ausgabe"], "befund": {"prozesse": 1}})
        self.assertEqual((lauf["befund"]["tests"], lauf["befund"]["prozesse"], lauf["befund"]["neu_in_umsetzung"]), (3, 1, 1))

    def test_k2_teilmessung_im_container_zaehlt_nie_voll(self):
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        self.setzen("ML-1", auswahl=messlauf._auswahl_json(["tests/test_a.py"]))
        antwort = {"ergebnis": "gruen", "grund": "", "ausgabe": "Ran 1 test in 0.1s\n\nOK\nprozesse: 1\n", "image_digest": DIGEST,
                   "rueckmeldung": self.rueckmeldung(commit)}
        with mock.patch.object(prueflauf, "neu_in_umsetzung", return_value=[]), mock.patch.object(container_lauf, "messen", return_value=antwort):
            self.ok(messlauf.ausfuehren("ML-1"))
        plan = [("organisation", commit, "unittest", [])]
        with kern.lesen() as db:
            stand = messlauf.vollmessung_stand(db, plan)
        self.assertEqual((stand["fehlt"], stand["gruen"]), (plan, []))


class SammlerMitNamen(unittest.TestCase):
    """k2: Der Sammler im Container misst mit `--namen` genau die Auswahl, ohne die Tests der Mac-Liste. Baum wie in `test_messlauf_herkunft`."""

    TEST = herkunft.VereinigungGleichMacVollauf.TEST
    setUp = herkunft.VereinigungGleichMacVollauf.setUp
    lauf = herkunft.VereinigungGleichMacVollauf.lauf

    def test_k2_namen_laufen_ohne_listentests(self):
        voll = [sys.executable, "-m", "unittest", "discover", "-s", "suite", "-t", "suite", "-p", "test_*.py"]
        code, liefen, fehler = self.lauf(container_lauf.teil_befehl(voll, ["test_gleich.gleich.test_gleich", "test_nur_mac"]))
        self.assertEqual((code, liefen), (0, ["gleich"]), fehler)
        self.assertIn("prozesse: 1", fehler)
        code, liefen, fehler = self.lauf(container_lauf.teil_befehl(voll, ["test_nur_mac"]))
        self.assertEqual((code, liefen), (5, []), "ohne Test kein Grün")


class MessimageParallel(unittest.TestCase):
    """k3: Gruender 09.12.: „Beim Mac bitte 6 Plätze“."""

    def test_k3_modell_nennt_sechs_und_der_mac_container_misst_damit(self):
        daten = yaml.safe_load((MODELL / "abschnitte" / "messimage.yaml").read_text(encoding="utf-8"))
        self.assertEqual(daten["messimage"]["parallel"], 6)
        befehl = container_lauf.befehl_fuer(daten, ["python3", "-m", "unittest", "discover", "-s", "plattformen/tests"])
        self.assertEqual(container_lauf.prozesse_gefordert(befehl), "6")
        self.assertEqual(container_lauf.pids_grenze(befehl), 6 * container_lauf.PIDS_JE_PROZESS)


if __name__ == "__main__":
    unittest.main()
