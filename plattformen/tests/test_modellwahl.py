"""S-420 (Z-38 A-k17, ON-k12 Teil, R-9, R-30): Modellwahl je Auftrag und Subagenten folgen aus Daten.

Geprüft: Ein Bau-Lauf ohne Datenzeile bekommt kein starkes Modell; stark nur mit Mandatsausnahme oder Pfaden der Vertrauensbasis; eine Wahl ohne Datenzeile
wird verweigert; ein Subagent ohne Datenzeile startet nicht; jeder Subagent eines Laufs steht in `subagent_laeufe` und wird mit ihm gebucht; ein Subagent ohne
gebuchten Lauf wird erkannt."""
import ast
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from hilfe import ARBEIT, MODELLWAHL, PLATTFORMEN_ORDNER, SUBAGENTEN, FirmaTest, kleines_modell, schreibe_json
from test_launcher import LauferTest

import buchung
import guard
import integration
import kern
import launcher
import profile
import prueflauf

try:
    import yaml
except ImportError:  # pragma: no cover - die Prüfumgebung hat PyYAML
    yaml = None

REPO = PLATTFORMEN_ORDNER.parent
PLATFORMS = REPO / "model" / "platforms.yaml"
LINTER = REPO / "operator" / "uebergabe" / "linter" / "lint_model.py"
SONNET, OPUS, FABLE = "claude-sonnet-5-6", "claude-opus-5-6", "claude-fable-5-1"
MANDAT = "mandates/bau.md@0.1"
SICHERHEIT = {"id": "security-org", "produkt": "organisation", "faehigkeit": "security_review", "pfade": ["plattformen/guard.py"]}


def modell(**modellwahl):
    return {"platforms": {"modelle_gepinnt": [FABLE, OPUS, SONNET], "arbeit": ARBEIT, "fachreviews": [SICHERHEIT],
                          "modellwahl": {**MODELLWAHL, **modellwahl}}, "blueprints": {}}


def waehlen(m, rolle=OPUS, art="umsetzung", story="", **agent):
    with mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("COASE_MODELL_ERSATZ", None)
        return launcher._modell_waehlen({"id": "a-1", "mandate": MANDAT, "modell": rolle, **agent}, None, m, art, story)[:2]


class BauModell(unittest.TestCase):
    def test_ohne_ausnahme_kein_starkes_modell(self):
        for rolle in (OPUS, FABLE):
            with self.subTest(rolle=rolle):
                self.assertEqual(waehlen(modell(), rolle=rolle), (SONNET, "bau"))

    def test_ausnahme_im_mandat(self):
        zeile = {"agent": "a-1", "mandat": MANDAT, "grund": "Probe"}
        self.assertEqual(waehlen(modell(ausnahmen=[zeile])), (OPUS, "bau_ausnahme_mandat"))
        self.assertEqual(waehlen(modell(ausnahmen=[zeile]), rolle=FABLE), (OPUS, "bau_ausnahme_mandat"), "höchstens stark")
        self.assertEqual(waehlen(modell(ausnahmen=[zeile]), rolle=SONNET), (SONNET, "bau"), "die Ausnahme hebt nie an")

    def test_ausnahme_die_nicht_passt_gilt_nicht(self):
        for zeile in ({"agent": "a-2", "mandat": MANDAT, "grund": "x"}, {"agent": "a-1", "mandat": "mandates/bau.md@0.2", "grund": "x"},
                      {"agent": "a-1", "mandat": MANDAT}, "a-1"):
            with self.subTest(zeile=zeile):
                self.assertEqual(waehlen(modell(ausnahmen=[zeile])), (SONNET, "bau"))

    def test_pfade_der_vertrauensbasis(self):
        baum = {"produkt": "organisation", "commit": "abc", "ordner": "o"}
        faelle = [(baum, ["plattformen/guard.py"], (OPUS, "bau_vertrauensbasis")),
                  (baum, ["README.md"], (SONNET, "bau")),
                  (baum, None, (SONNET, "bau")),  # unlesbarer Diff erlaubt nichts
                  ({**baum, "produkt": "coaseAI"}, ["plattformen/guard.py"], (SONNET, "bau")),
                  ({**baum, "commit": ""}, ["plattformen/guard.py"], (SONNET, "bau"))]
        for b, dateien, erwartet in faelle:
            with self.subTest(baum=b, dateien=dateien), mock.patch.object(prueflauf, "koepfe", return_value=[b]), \
                    mock.patch.object(integration, "geaenderte_dateien", return_value=dateien):
                self.assertEqual(waehlen(modell(), story="S-1"), erwartet)
        with mock.patch.object(prueflauf, "koepfe", side_effect=OSError):
            self.assertEqual(waehlen(modell(), story="S-1"), (SONNET, "bau"))
        with mock.patch.object(prueflauf, "koepfe", return_value=[baum]), \
                mock.patch.object(integration, "geaenderte_dateien", return_value=["plattformen/guard.py"]):
            self.assertEqual(waehlen(modell(vertrauensbasis=[]), story="S-1"), (SONNET, "bau"), "ohne Zeile in vertrauensbasis")

    def test_ohne_datenzeile_verweigert(self):
        ohne = modell()
        del ohne["platforms"]["modellwahl"]
        for m in (ohne, modell(mittel=None), modell(mittel=OPUS), modell(ausnahmen=None), modell(vertrauensbasis="security-org")):
            with self.subTest(modellwahl=m["platforms"].get("modellwahl")):
                with self.assertRaises(kern.Verweigert) as fall:
                    waehlen(m)
                self.assertEqual(fall.exception.grund, "modellwahl_ohne_datenzeile")

    def test_ohne_zeile_zur_art_verweigert(self):
        m = modell()
        m["platforms"]["arbeit"] = [z for z in ARBEIT if z["id"] not in ("umsetzung", "auftrag")]
        for art in ("umsetzung", "", "auftrag"):
            with self.subTest(art=art):
                with self.assertRaises(kern.Verweigert) as fall:
                    waehlen(m, art=art)
                self.assertEqual(fall.exception.grund, "art_unbekannt")


class BauLauf(LauferTest):
    def test_bau_lauf_eines_opus_agenten_laeuft_mittel(self):
        self.budget()
        daten = self.ok(launcher.lauf("einheit-a-po", "Bau", art="umsetzung"))
        aufruf = self.claude.aufrufe()[-1]
        self.assertEqual((aufruf["argv"][aufruf["argv"].index("--model") + 1], aufruf["umgebung"]["COASE_MODELL"]), (SONNET, SONNET))
        self.assertEqual(daten["modell"], SONNET)
        self.assertEqual(self.letzter("launcher.lauf_angenommen")["daten"]["modell_grund"], "bau")


class Subagenten(FirmaTest):
    LAUF = "L-5"

    def setUp(self):
        super().setUp()
        schreibe_json(self.home / "laufzeit" / "modell.json", kleines_modell())
        (kern.laufzeit() / "laeufe" / self.LAUF).mkdir(parents=True)
        kern.nachweis("test.start", {})

    def hook(self, skript, *argumente, subagent="s1"):
        env = {**os.environ, "COASE_AGENT": "a1-autor-1", "COASE_RUN": self.LAUF, "COASE_MODELL": SONNET}
        eingabe = {"agent_type": "Explore", "agent_id": subagent}
        return subprocess.run([sys.executable, str(PLATTFORMEN_ORDNER / skript), *argumente], input=json.dumps(eingabe), capture_output=True, text=True,
                              encoding="utf-8", env=env)

    def zeilen(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT lauf, subagent, typ, agent, modell_hoechstens, ende, gebucht FROM subagent_laeufe ORDER BY subagent")]

    def werkzeug(self, subagent="s1"):
        eingabe = {"tool_name": "Read", "tool_input": {"file_path": str(self.home / "geruest" / "x.md")}, "cwd": str(self.home),
                   "agent_type": "Explore", "agent_id": subagent, "tool_use_id": "t1"}
        with self.als("a1-autor-1"), mock.patch.dict(os.environ, {"COASE_RUN": self.LAUF}):
            return guard.ausfuehren(json.dumps(eingabe))

    def test_start_legt_den_lauf_an_und_der_elternlauf_bucht_ihn(self):
        self.assertEqual(self.hook("subagent_start.py").returncode, 0)
        zeile = self.zeilen()[0]
        self.assertEqual((zeile["lauf"], zeile["subagent"], zeile["typ"], zeile["agent"], zeile["modell_hoechstens"], zeile["gebucht"]),
                         (self.LAUF, "s1", "Explore", "a1-autor-1", SONNET, ""))
        self.ok(buchung.lauf_buchen(self.LAUF, "a1-autor-1", "I-5", SONNET, {"total_cost_usd": 0.1}, ausloeser_code="test.modellwahl"))
        zeile = self.zeilen()[0]
        self.assertEqual(zeile["gebucht"], self.LAUF)
        self.assertTrue(zeile["ende"])
        self.assertEqual(self.letzter("buchung.lauf_buchen")["daten"]["subagenten"], 1)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM laeufe").fetchone()[0], 1, "keine zweite Zeile: Kosten und Deckel zählen nur den Elternlauf")

    def test_werkzeug_ohne_gebuchten_lauf_gesperrt(self):
        code, _, fehler = self.werkzeug()
        self.assertEqual(code, 2)
        self.assertIn("subagent_ohne_lauf", fehler)
        self.hook("subagent_start.py")
        self.assertNotIn("subagent_ohne_lauf", self.werkzeug()[2])
        self.assertIn("subagent_ohne_lauf", self.werkzeug("s2")[2], "die Zeile gilt nur für ihren Subagenten")

    def test_ende_ohne_lauf_wird_erkannt(self):
        self.hook("hook_ereignis.py", "SubagentStop", subagent="s9")
        eintrag = self.letzter("guard.subagent_ohne_lauf")
        self.assertEqual((eintrag["daten"]["subagent"], eintrag["daten"]["lauf"]), ("s9", self.LAUF))

    def test_ende_mit_lauf(self):
        self.hook("subagent_start.py")
        self.hook("hook_ereignis.py", "SubagentStop")
        self.assertIsNone(self.letzter("guard.subagent_ohne_lauf"))
        self.assertTrue(self.zeilen()[0]["ende"])

    def pruefung(self, m):
        with self.als("a1-autor-1"), mock.patch.dict(os.environ, {"COASE_MODELL": SONNET}):
            return guard.Pruefung(kern.ich(m), m, str(self.home)).subagent("Agent", {"subagent_type": "Explore", "prompt": "x"})

    def test_typ_ohne_datenzeile_startet_nicht(self):
        m = kern.modell()
        self.pruefung(m)
        for zeilen in (None, [], [{"typ": "Plan"}], "Explore"):
            with self.subTest(zeilen=zeilen):
                m["platforms"]["subagenten"] = zeilen
                with self.assertRaises(guard.Sperre) as fall:
                    self.pruefung(m)
                self.assertEqual(fall.exception.regel, "subagent_ohne_datenzeile")


@unittest.skipIf(yaml is None or not PLATFORMS.exists(), "PyYAML oder model/ fehlt")
class TabelleImTestmodell(unittest.TestCase):
    def test_gleich_der_quelle(self):
        echt = yaml.safe_load(PLATFORMS.read_text(encoding="utf-8"))
        self.assertEqual(echt["modellwahl"], MODELLWAHL, "ausnahmen ist leer: Wer eine einträgt, ändert diesen Test mit")
        self.assertEqual([{k: v for k, v in z.items() if k != "grund"} for z in echt["subagenten"]], SUBAGENTEN)

    def test_linter_gleich_code(self):
        quelle = ast.parse(LINTER.read_text(encoding="utf-8"))
        werte = {k.targets[0].id: ast.literal_eval(k.value) for k in quelle.body
                 if isinstance(k, ast.Assign) and getattr(k.targets[0], "id", "") in ("SUBAGENT_TYPEN", "ARBEIT_BAU")}
        self.assertEqual(werte["SUBAGENT_TYPEN"], profile.SUBAGENT_TYPEN)
        self.assertEqual(werte["ARBEIT_BAU"], {z["id"] for z in ARBEIT if z["regel"] == "bau"})


if __name__ == "__main__":
    unittest.main()
