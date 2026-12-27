"""S-1058 (OPL-46, Z-45 k7 und k8, Z-48 k3): Retro-Automatik mit Anhang-Schnittstelle und Standardvorlage für Teams und Einheiten.

Geprüft: Nach dem Ende einer Etappe legt der Takt eine Retro an, ohne Eingriff des Gründers (`retro.anlegen`); die Anhang-Schnittstelle nimmt einen Testanhang
auf, schreibt ihn mit sha256 in Datei und Nachweis und bricht bei einem fehlerhaften Anhang nicht ab. `team_vorlage` und `team_anlegen_standard_mensch` gründen ein
Team ohne Besetzung und Mandat von Hand (Mandat, T-PO, T-AM mit Fähigkeiten); `einheit_dateien` erzeugt Einheit, E-PO und E-AM mit Anbindung an den Querschnitt."""
import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path
from unittest import mock

import yaml

from hilfe import PLATTFORMEN_ORDNER, linter
from test_retro_stichtag import RetroTest, termin_zeile

import hr
import kern
import retro


class Anhang(RetroTest):
    def tearDown(self):
        retro.ANHAENGE.clear()
        super().tearDown()

    def test_name_und_funktion_geprueft(self):
        for name in ("", "Gross", "1x", None, "a b"):
            with self.assertRaises(kern.Verweigert):
                retro.anhang_registrieren(name, lambda *a: "x")
        with self.assertRaises(kern.Verweigert):
            retro.anhang_registrieren("ok", "kein_aufruf")

    def test_testanhang_landet_in_datei_und_nachweis(self):
        aufrufe = []
        retro.anhang_registrieren("testanhang", lambda db, team, planung, etappe: aufrufe.append((team, planung, etappe)) or "Zahl der Stories: 1")
        _, planung_id = self.retro_fertig()
        neu = retro.anlegen(kern.modell())
        self.assertEqual(len(neu), 1)
        self.assertEqual(aufrufe, [("A1", planung_id, "")])
        text = "Zahl der Stories: 1\n"
        beleg = self.letzter("retro.anlegen")["daten"]
        self.assertEqual(beleg["anhaenge"], [{"name": "testanhang", "sha256": hashlib.sha256(text.encode()).hexdigest()}])
        pfad = kern.laufzeit() / retro.ANHANG_ORDNER / f"{neu[0]}-testanhang.md"
        self.assertEqual(pfad.read_text(encoding="utf-8"), text)
        self.assertEqual(retro.anhang_pfade(neu[0]), [pfad])
        self.assertIn(pfad.name, retro.auftrag(termin_zeile(neu[0])))

    def test_fehlerhafter_anhang_bricht_die_retro_nicht(self):
        def kaputt(*_):
            raise RuntimeError("nein")
        retro.anhang_registrieren("kaputt", kaputt)
        self.retro_fertig()
        neu = retro.anlegen(kern.modell())
        self.assertEqual(len(neu), 1)
        self.assertIn("nicht lieferbar", retro.anhang_pfade(neu[0])[0].read_text(encoding="utf-8"))

    def test_ohne_anhang_unveraendert(self):
        self.retro_fertig()
        neu = retro.anlegen(kern.modell())
        self.assertNotIn("anhaenge", self.letzter("retro.anlegen")["daten"])
        self.assertEqual(retro.anhang_pfade(neu[0]), [])
        self.assertNotIn("Anhänge", retro.auftrag(termin_zeile(neu[0])))


class Etappe(RetroTest):
    def tearDown(self):
        retro.ANHAENGE.clear()
        super().tearDown()

    def test_ende_der_etappe_oeffnet_retro_selbst_mit_anhang(self):
        retro.anhang_registrieren("testanhang", lambda db, team, planung, etappe: f"{team} {planung} Etappe {etappe}")
        self.assertEqual(retro.anlegen(kern.modell()), [])
        story = self.story_abgenommen()
        planung_id = self.planung_von(story)["id"]
        with kern.lesen() as db:
            self.assertEqual([(p, t, str(n)) for p, t, n in retro.fertige_etappen(db)], [], "das Team ist ganz fertig: dessen Retro deckt die Etappe")
        with mock.patch.object(retro, "fertige_teams", return_value=[]):  # das Team hat noch eine spätere Etappe offen
            with kern.lesen() as db:
                etappen = [(p, t, str(n)) for p, t, n in retro.fertige_etappen(db)]
            self.assertEqual(etappen, [(planung_id, "A1", "1")])
            neu = retro.anlegen(kern.modell())
        self.assertEqual(len(neu), 1)
        termin = termin_zeile(neu[0])
        self.assertEqual((termin["thema"], termin["von"], termin["status"]), (f"Retro A1 {planung_id}-E1", "takt", "angefragt"))
        self.assertTrue(retro.ist_retro(termin))
        beleg = self.letzter("retro.anlegen")["daten"]
        self.assertEqual(beleg["etappe"], "1")
        self.assertEqual(json.loads(termin["teilnehmer"])[:2], ["a1-po", "a1-teamcoach"])
        self.assertEqual(retro.anhang_pfade(neu[0])[0].read_text(encoding="utf-8"), f"A1 {planung_id} Etappe 1\n")
        with mock.patch.object(retro, "fertige_teams", return_value=[]):
            self.assertEqual(retro.anlegen(kern.modell()), [], "einmal je Etappe")


class Vorlage(RetroTest):
    def test_team_vorlage_vollstaendig(self):
        v = hr.team_vorlage("A2", "A", "Webauftritt")
        self.assertEqual((v["id"], v["einheit"], v["zweck"]), ("A2", "A", "Webauftritt"))
        self.assertTrue(v["mandat_text"].strip() and v["besetzung"] and v["am_faehigkeiten"])
        v["besetzung"][0]["rolle"] = "Geändert"
        self.assertNotEqual(hr.STANDARD_BESETZUNG[0]["rolle"], "Geändert", "Kopie, nicht die Konstante")
        with self.assertRaises(kern.Verweigert):
            hr.team_vorlage("A2", "A", " ")

    def test_team_anlegen_standard_ohne_handnacharbeit(self):
        with self.als(None):
            self.nein(hr.team_anlegen_standard_mensch("jemand", "A2", "A", "Webauftritt"), "kein_mensch")
            self.assertNotIn("A2", kern.modell()["teams"], "verweigert: nichts angelegt")
            erg = self.ok(hr.team_anlegen_standard_mensch("gruender", "A2", "A", "Webauftritt"))
        self.assertEqual((erg["po"], erg["am"]), ("a2-po", "a2-teamcoach"))
        m = kern.modell()
        team = m["teams"]["A2"]
        self.assertEqual(team["mandat_text"], hr.STANDARD_MANDAT)
        self.assertEqual([r["rolle"] for r in team["besetzung"]], [r["rolle"] for r in hr.STANDARD_BESETZUNG])
        self.assertEqual((m["agents"]["a2-po"]["chain_link"], m["agents"]["a2-teamcoach"]["chain_link"]), ("K2", "K5A"))
        self.assertTrue(set(hr.STANDARD_AM_FAEHIGKEITEN) <= set(m["agents"]["a2-teamcoach"]["faehigkeiten"]))
        self.assertEqual(erg["offen"], [r["rolle"] for r in hr.STANDARD_BESETZUNG])

    def test_einheit_dateien_mit_epo_und_querschnitt(self):
        dateien = hr.einheit_dateien("X", "Neue Einheit", "produktion")
        self.assertEqual(sorted(dateien), ["model/agents/einheit-x-po.yaml", "model/agents/einheit-x-teamcoach.yaml", "model/units/X.yaml"])
        self.assertIn("anbindung_querschnitt: Q", dateien["model/units/X.yaml"])
        self.assertIn("po_agent: einheit-x-po", dateien["model/units/X.yaml"])
        po = dateien["model/agents/einheit-x-po.yaml"]
        self.assertIn("blueprint: einheit-po@0.1", po)
        self.assertIn("chain_link: K2", po)
        self.assertIn("mandate: mandates/einheit-a-tandem.md@0.5", po)
        self.assertIn("blueprint: einheit-teamcoach@0.1", dateien["model/agents/einheit-x-teamcoach.yaml"])

    def test_einheit_dateien_bestehen_den_modell_linter(self):
        """S-1240 (F-318 k2): Die Dateien einer neuen Einheit bestehen unverändert den Modell-Linter mit 0 Befunden."""
        dateien = hr.einheit_dateien("X", "Neue Einheit", "produktion")
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            for teil in ("model", "playbooks", "mandates"):
                shutil.copytree(PLATTFORMEN_ORDNER.parent / teil, wurzel / teil)
            (wurzel / "plattformen").mkdir()  # LR28: die Module plattformen/*.py sind Elemente des Registers der Verantwortung
            for modul in PLATTFORMEN_ORDNER.glob("*.py"):
                shutil.copy2(modul, wurzel / "plattformen" / modul.name)
            ohne = linter(wurzel)
            for pfad, text in dateien.items():
                (wurzel / pfad).write_text(text, encoding="utf-8")
            mit = linter(wurzel)
        self.assertEqual(ohne.returncode, 0, ohne.stdout)
        self.assertEqual(mit.returncode, 0, mit.stdout)
        self.assertEqual([z for z in mit.stdout.splitlines() if re.match(r"LR\d+", z)], [], mit.stdout)
        p, a = (yaml.safe_load(dateien[f"model/agents/einheit-x-{k}.yaml"]) for k in ("po", "teamcoach"))
        self.assertNotEqual(p["perspective"]["style"], a["perspective"]["style"])

    def test_einheit_dateien_weigerungen(self):
        for args in (("a", "n", "l"), ("AB", "n", "l"), ("A", "n", "l"), ("X", " ", "l"), ("X", "n", "")):
            with self.assertRaises(kern.Verweigert, msg=args):
                hr.einheit_dateien(*args)
