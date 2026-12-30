"""S-1495 (Z-52, Vorlage v0.4 k1): Dienstleisterregister. Linter-Regel LR36 je Fall, `./firma dienstleister liste` (die DB schlägt die YAML), die Adressen nur in
der DB und nur durch den Gründer, und `model/dienstleister.yaml` außerhalb des Rahmens des Architekten."""
import contextlib
import contextvars
import copy
import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from hilfe import PLATTFORMEN_ORDNER, FirmaTest
from test_handlung_weg import architekt
from test_zustimmung import ZustimmungTest

import cli
import dienstleister
import fachreview
import integration
import kern

REPO = PLATTFORMEN_ORDNER.parent
LINTER = REPO / "operator" / "uebergabe" / "linter" / "lint_model.py"

MODELL = {"id": "acme-modell", "art": "modell", "faehigkeiten": ["uebersetzen"], "preis_je_einheit": "2 EUR je 1000 Wörter", "datenklasse_max": "oeffentlich",
          "responsible_human": "gruender", "agb_pruefung": {"datei": "legal/agb-acme.md", "datum": "2026-12-20", "pruefer": "Q6"},
          "subprozessor_freigabe": "2026-12-21", "kundenmitteilung": {"datum": "2026-12-22", "vermerk": "keine Kunden betroffen"},
          "hosts": ["api.acme.example", "www.acme.example"], "kontakte": "gepflegt", "hersteller": "Acme", "modell": "acme-7-20260101", "namen": ["AcmeChat"],
          "konto_ohne_training": True, "hersteller_limit_eur": 50}
PARTNER = {**{k: MODELL[k] for k in ("faehigkeiten", "preis_je_einheit", "datenklasse_max", "responsible_human", "agb_pruefung", "subprozessor_freigabe", "hosts",
                                     "kontakte")},
           "id": "beta-partner", "art": "partner_kanal", "kundenmitteilung": {"datum": "2026-12-22", "verweis": "M-7"}, "kanal": "E-Mail",
           "vertrag": {"verweis": "legal/vertrag-beta.md", "sha256": "a" * 64}, "team": "Q1"}
RICHTLINIE = "## Regeln\n8. **Anderes:** Gamma.\n9. **Subprozessoren:** AWS, Acme,\n   beta-partner und Werkzeuganbieter laut Liste.\n10. **Test:** Delta.\n"


def linter():
    angabe = importlib.util.spec_from_file_location("lint_model_dienstleister", LINTER)
    modul = importlib.util.module_from_spec(angabe)
    angabe.loader.exec_module(modul)
    return modul


class Regel(unittest.TestCase):
    """LR36: je Fall ein Negativtest."""

    @classmethod
    def setUpClass(cls):
        cls.lint = linter()

    def befunde(self, *eintraege, richtlinie=RICHTLINIE):
        return self.lint.dienstleister_befunde({"dienstleister": list(eintraege)}, richtlinie, {"Q1": {}})

    def ein_befund(self, eintrag, teil, richtlinie=RICHTLINIE):
        befunde = self.befunde(eintrag, richtlinie=richtlinie)
        self.assertEqual(len(befunde), 1, befunde)
        self.assertIn(teil, befunde[0])

    def test_vollstaendige_eintraege_ohne_befund(self):
        self.assertEqual(self.befunde(MODELL, PARTNER), [])
        self.assertEqual(self.befunde(), [])

    def test_vollstaendig_als_yaml_gelesen(self):
        """YAML liest JJJJ-MM-TT als Datum."""
        text = yaml.safe_dump({"dienstleister": [MODELL]}, allow_unicode=True).replace("'2026-12-21'", "2026-12-21")
        self.assertEqual(self.lint.dienstleister_befunde(yaml.safe_load(text), RICHTLINIE, {}), [])

    def test_je_pflichtfeld_und_art(self):
        for muster in (MODELL, PARTNER):
            felder = (*self.lint.DIENSTLEISTER_PFLICHT, *self.lint.DIENSTLEISTER_PFLICHT_JE_ART[muster["art"]])
            self.assertEqual(set(muster), set(felder), "der Mustereintrag nennt genau die Pflichtfelder")
            for feld in felder:
                for leer in ("fehlt", None, "", [], {}):
                    with self.subTest(art=muster["art"], feld=feld, leer=leer):
                        eintrag = copy.deepcopy(muster)
                        if leer == "fehlt":
                            del eintrag[feld]
                        else:
                            eintrag[feld] = leer
                        befunde = self.befunde(eintrag)
                        self.assertTrue(any(f"Pflichtfeld {feld} fehlt" in b for b in befunde), befunde)

    def test_werte(self):
        faelle = (
            (MODELL, "art", "agent", "art fehlt oder unbekannt"), (MODELL, "datenklasse_max", "intern", "unbekannte Klasse"),
            (MODELL, "datenklasse_max", "gesperrt", "unbekannte Klasse"), (MODELL, "responsible_human", "stabs-agent", "responsible_human"),
            (MODELL, "konto_ohne_training", False, "konto_ohne_training"), (MODELL, "konto_ohne_training", "true", "konto_ohne_training"),
            (MODELL, "hersteller_limit_eur", 0, "hersteller_limit_eur"), (MODELL, "preis_je_einheit", -1, "preis_je_einheit"),
            (MODELL, "faehigkeiten", "uebersetzen", "faehigkeiten"), (MODELL, "hosts", ["https://api.acme.example"], "hosts"),
            (MODELL, "hosts", ["*.acme.example"], "hosts"), (MODELL, "hosts", ["localhost"], "hosts"),
            (MODELL, "kontakte", "[entfernt]", "nur in der DB"), (MODELL, "kontakte", ["[entfernt]"], "nur in der DB"),
            (MODELL, "subprozessor_freigabe", "bald", "subprozessor_freigabe"), (MODELL, "subprozessor_freigabe", "2026-02-30", "subprozessor_freigabe"),
            (MODELL, "agb_pruefung", {"datei": "a", "datum": "2026-12-20"}, "agb_pruefung"),
            (MODELL, "kundenmitteilung", {"datum": "2026-12-20", "vermerk": "egal"}, "kundenmitteilung"),
            (PARTNER, "vertrag", {"verweis": "v", "sha256": "abc"}, "vertrag"), (PARTNER, "team", "Q9", "unbekannt"),
        )
        for muster, feld, wert, teil in faelle:
            with self.subTest(feld=feld, wert=wert):
                self.assertTrue(any(teil in b for b in self.befunde({**muster, feld: wert})), self.befunde({**muster, feld: wert}))

    def test_fremdes_feld_und_doppelte_id(self):
        for feld in ("gesperrt", "email"):
            self.ein_befund({**MODELL, feld: "x"}, f"unbekanntes Feld {feld}")
        self.assertTrue(any("id doppelt" in b for b in self.befunde(MODELL, MODELL)))
        self.assertTrue(self.lint.dienstleister_befunde({"dienstleister": {}}, RICHTLINIE, {}))
        self.assertTrue(self.lint.dienstleister_befunde({"dienstleister": [], "kontakte": []}, RICHTLINIE, {}))

    def test_ohne_nennung_in_der_sicherheitsrichtlinie(self):
        nur_liste = "9. **Subprozessoren:** AWS, Werkzeuganbieter laut Liste.\n10. Acme und beta-partner stehen woanders.\n"
        self.ein_befund(MODELL, "hersteller Acme steht nicht wörtlich", nur_liste)
        self.ein_befund(PARTNER, "id beta-partner steht nicht wörtlich", nur_liste)
        self.ein_befund(MODELL, "steht nicht wörtlich", "9. **Subprozessoren:** Acmeware und Acme-Cloud.\n")
        self.ein_befund(MODELL, "steht nicht wörtlich", "")


class LinterAufKopie(unittest.TestCase):
    """LR36 im Lauf des Linters selbst."""

    def lauf(self, aendern):
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner) / "repo"
            shutil.copytree(REPO, wurzel, ignore=shutil.ignore_patterns(".git", "__pycache__"), symlinks=True)
            aendern(wurzel / "model" / "dienstleister.yaml")
            aus = io.StringIO()
            with contextlib.redirect_stdout(aus):
                code = linter().main([str(wurzel)])
            return code, [z for z in aus.getvalue().splitlines() if z.startswith("LR36")]

    def test_ausgeliefertes_register_ohne_befund(self):
        self.assertEqual(self.lauf(lambda p: None)[1], [])

    def test_eintrag_ohne_pflichtfeld_und_fehlende_datei(self):
        code, befunde = self.lauf(lambda p: p.write_text("dienstleister:\n- {id: x, art: modell}\n", encoding="utf-8"))
        self.assertEqual(code, 1)
        self.assertTrue(any("Pflichtfeld datenklasse_max fehlt" in b for b in befunde), befunde)
        self.assertEqual(self.lauf(lambda p: p.unlink()), (1, ["LR36: model/dienstleister.yaml fehlt"]))


def befehl(*argumente):
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        contextvars.copy_context().run(cli.main, list(argumente))
    return ausgabe.getvalue()


class FachreviewPflicht(unittest.TestCase):
    """S-1731: Eine Änderung an `plattformen/dienstleister.py` verlangt nach dem echten `model/platforms.yaml` das Fachreview security-org."""

    def test_dienstleister_modul_verlangt_security_org(self):
        datei = "plattformen/dienstleister.py"
        daten = yaml.safe_load((REPO / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        self.assertIn(datei, fachreview.regeln({"platforms": daten})["security-org"]["pfade"])
        self.assertTrue((REPO / datei).is_file(), datei)
        baum = {"produkt": "organisation", "commit": "a" * 40}
        with mock.patch.object(integration, "geaenderte_dateien", return_value=[datei]):
            self.assertEqual([(r["id"], p) for r, p, _ in fachreview.pflichten([baum], {"platforms": daten})], [("security-org", "organisation")])


class Register(FirmaTest):
    def register(self, *eintraege):
        pfad = self.home / "geruest" / "model" / "dienstleister.yaml"
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text(yaml.safe_dump({"dienstleister": list(eintraege)}, allow_unicode=True), encoding="utf-8")

    def sperren(self, kennung):
        with kern.transaktion() as db:
            db.execute("INSERT INTO dienstleister_sperren (dienstleister, grund, von, ts) VALUES (?, 'Probe', 'mensch:gruender', ?)", (kennung, kern.jetzt_iso()))

    def test_liste_zeigt_soll_und_sperre_und_die_db_schlaegt_die_yaml(self):
        self.register({**MODELL, "gesperrt": False}, PARTNER)
        self.sperren("acme-modell")
        self.sperren("nicht-im-register")
        zeilen = {z["id"]: z for z in self.ok(dienstleister.liste())["dienstleister"]}
        self.assertEqual([(k, z["gesperrt"]) for k, z in zeilen.items()], [("acme-modell", True), ("beta-partner", False), ("nicht-im-register", True)])
        self.assertEqual(zeilen["beta-partner"]["soll"]["kanal"], "E-Mail")
        self.assertIsNone(zeilen["nicht-im-register"]["soll"])

    def test_befehl_liste(self):
        self.register(MODELL)
        self.sperren("acme-modell")
        with self.als(None):
            text = befehl("dienstleister", "liste")
        self.assertIn("acme-modell: gesperrt (Probe", text)
        self.assertIn('"hersteller": "Acme"', text)
        self.register()
        with self.als(None):
            self.assertIn("acme-modell: gesperrt (Probe, mensch:gruender", befehl("dienstleister", "liste"))  # die Sperre bleibt auch ohne Eintrag sichtbar

    def test_ohne_register_keine_leere_liste(self):
        self.nein(dienstleister.liste(), "dienstleister_register_unlesbar")

    def test_kontakte_setzt_der_gruender_und_sie_stehen_nur_in_der_db(self):
        self.register(MODELL)
        with self.als(None):
            text = befehl("dienstleister", "kontakte", "acme-modell", "--adresse", "[entfernt]", "--adresse", "konto-7")
        self.assertTrue(text.startswith("DECIDED"), text)
        with kern.lesen() as db:
            werte = sorted(z["adresse"] for z in db.execute("SELECT adresse FROM dienstleister_kontakte"))
        self.assertEqual(werte, ["[entfernt]", "konto-7"])
        self.assertNotIn("acme.example", json.dumps(self.kette(), ensure_ascii=False))
        liste = self.ok(dienstleister.liste())["dienstleister"]
        self.assertEqual(liste[0]["kontakte"], 2)
        self.assertNotIn("konto-7", json.dumps(liste, default=str))

    def test_kontakte_erneut_setzen_ersetzt_die_liste(self):
        """Z36-k11: Widerruf eines Setzens ist das erneute Setzen der früheren Liste."""
        self.register(MODELL)
        with self.als(None):
            for adresse in ("frueher", "falsch", "frueher"):
                self.ok(dienstleister.kontakte_setzen_mensch("gruender", "acme-modell", [adresse]))
        with kern.lesen() as db:
            werte = [z["adresse"] for z in db.execute("SELECT adresse FROM dienstleister_kontakte")]
        self.assertEqual(werte, ["frueher"])

    def test_kontakte_leeren_widerruft_das_erste_setzen(self):
        """Z36-k11: Vor dem ersten Setzen gab es keine Liste; `--leeren` stellt diesen Stand her. Nur ausdrücklich und nur beim Gründer."""
        self.register(MODELL)

        def zahl():
            with kern.lesen() as db:
                return db.execute("SELECT COUNT(*) FROM dienstleister_kontakte").fetchone()[0]

        with self.als(None):
            self.ok(dienstleister.kontakte_setzen_mensch("gruender", "acme-modell", ["[entfernt]"]))
            self.nein(dienstleister.kontakte_setzen_mensch("gruender", "acme-modell", ["b"], leeren=True), "adresse_und_leeren")
            self.nein(dienstleister.kontakte_setzen_mensch("sparring", "acme-modell", [], leeren=True), "nur_gruender_terminal")
            self.assertEqual(zahl(), 1)
            text = befehl("dienstleister", "kontakte", "acme-modell", "--leeren")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertEqual(zahl(), 0)
        self.assertEqual(self.ok(dienstleister.liste())["dienstleister"][0]["kontakte"], 0)

    def test_kontakte_aendert_nur_der_gruender_im_eigenen_terminal(self):
        self.register(MODELL)

        def setzen(mensch="gruender"):
            return dienstleister.kontakte_setzen_mensch(mensch, "acme-modell", ["[entfernt]"])

        with self.als(None):
            self.nein(setzen("sparring"), "nur_gruender_terminal")
        for agent in ("stabs-agent", "unternehmensarchitekt"):
            with self.als(agent):
                self.nein(setzen(), "nur_gruender_terminal")
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with kern.im_kontext(architekt(art)):
                self.nein(setzen(), "nur_gruender_terminal")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM dienstleister_kontakte").fetchone()[0], 0)

    def test_kontakte_unbekannt_oder_leer(self):
        self.register(MODELL)
        with self.als(None):
            self.nein(dienstleister.kontakte_setzen_mensch("gruender", "fremd", ["a"]), "dienstleister_unbekannt")
            self.nein(dienstleister.kontakte_setzen_mensch("gruender", "acme-modell", ["  "]), "pflichtfeld_leer:adresse")


class Rahmen(ZustimmungTest):
    def test_register_braucht_die_freigabe_des_gruenders(self):
        dateien = {"model/dienstleister.yaml": "dienstleister: []\n"}
        antwort = self.nein(self.zustimmen(self.version(dateien)), "ausserhalb_rahmen")
        self.assertEqual(self.regeln(antwort), ["A5"])
        self.assertEqual(antwort["daten"]["regeln"][0]["pfade"], ["model/dienstleister.yaml"])
