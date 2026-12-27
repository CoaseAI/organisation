"""0.15.0, Baustein a (A3): Modell je Art der Arbeit aus `platforms.arbeit` (model/platforms.yaml, einzige Quelle).

Geprüft: Vorrang im Launcher (Ersatz, Wunsch, fest, hoechstens, rolle), fail-closed bei unbekannter Art, Art am Lauf (laeufe.art, Nachweis mit modell_grund),
Art im Takt (Eingang des Stabs, Wache, retry), Abgleich der Arten im Code mit der Tabelle, dem Testmodell und dem Linter (LR27)."""
import ast
import json
import os
import re
import unittest
from pathlib import Path
from unittest import mock

from hilfe import ARBEIT, MODELLWAHL, PLATTFORMEN_ORDNER, schreibe_json
from test_launcher import LauferTest

import bus
import kern
import launcher
import takt

try:
    import yaml
except ImportError:  # pragma: no cover - die Prüfumgebung hat PyYAML
    yaml = None

REPO = PLATTFORMEN_ORDNER.parent
PLATFORMS = REPO / "model" / "platforms.yaml"
LINTER = REPO / "operator" / "uebergabe" / "linter" / "lint_model.py"
SONNET, OPUS, HAIKU = "claude-sonnet-5-6", "claude-opus-5-6", "claude-haiku-5-5"


def _linter_konstante(name):
    quelle = LINTER.read_text(encoding="utf-8")
    zuweisung = next(k for k in ast.parse(quelle).body if isinstance(k, ast.Assign) and getattr(k.targets[0], "id", "") == name)
    return ast.literal_eval(zuweisung.value)


def arten_im_code():
    """Jede Art in `platforms.arbeit`, die ein Weg der Plattform erzeugt, gelesen aus dem Quelltext: `_arbeit("<art>", …)` im Takt (über `takt.lauf_art`, mit
    den Varianten für den Stab und die Stufen der Wache), die Tupel `("planung_…", …)` aus `planung.faellige_arbeit` und `_korrektur_arbeit`, `art=` an
    `launcher.lauf` in Sitzung und CLI. retry trägt die Art des wiederholten Laufs und ist keine eigene Zeile."""
    arten = set()
    takt_quelle = (PLATTFORMEN_ORDNER / "takt.py").read_text(encoding="utf-8")
    for knoten in ast.walk(ast.parse(takt_quelle)):
        if (isinstance(knoten, ast.Call) and getattr(knoten.func, "id", "") == "_arbeit" and knoten.args
                and isinstance(knoten.args[0], ast.Constant) and isinstance(knoten.args[0].value, str)):
            arten.add(knoten.args[0].value)
    arten.discard("retry")
    arten |= set(re.findall(r'arbeit\.append\(\("(planung_[a-z_]+)"', (PLATTFORMEN_ORDNER / "planung.py").read_text(encoding="utf-8")))
    # S-485: Der Weckweg des Planprüfers nennt seine Art als Konstante (`planpruefung.ART`), `planung.faellige_arbeit` reicht seine Tupel durch.
    arten |= set(re.findall(r'^ART = "([a-z_]+)"', (PLATTFORMEN_ORDNER / "planpruefung.py").read_text(encoding="utf-8"), re.M))
    # S-864: Ebenso der Weckweg der Beitragenden von P2 (`p2_werkzeuge.ART`).
    arten |= set(re.findall(r'^ART = "([a-z_0-9]+)"', (PLATTFORMEN_ORDNER / "p2_werkzeuge.py").read_text(encoding="utf-8"), re.M))
    for datei in ("sitzung.py", "cli.py"):
        arten |= set(re.findall(r'art="([a-z_]+)"\)', (PLATTFORMEN_ORDNER / datei).read_text(encoding="utf-8")))
    ergebnis = set()
    for art in arten:
        ergebnis.add(takt.lauf_art(art, "a1-po"))
        ergebnis.add(takt.lauf_art(art, "stabs-agent"))
        for stufe in takt.LAUF_ART_WACHE:
            ergebnis.add(takt.lauf_art(art, "a1-po", stufe))
    return ergebnis - {"feature_leer"}


class ArtenAbgleich(unittest.TestCase):
    """LR27 hat seine eigene Liste, der Linter läuft ohne die Plattformen. Sie muss gleich der Menge im Code und im Testmodell sein."""

    def test_code_gleich_linter_gleich_testmodell(self):
        im_code = arten_im_code()
        self.assertIn("planung_korrektur", im_code)
        self.assertIn("sitzung_beitrag", im_code)
        self.assertIn("auftrag", im_code)
        self.assertEqual(im_code, _linter_konstante("ARBEIT_ARTEN"))
        self.assertEqual(im_code, {z["id"] for z in ARBEIT})

    def test_schritte_ohne_modell(self):
        """regel code genau für die Schritte, die `takt._hindernis` und `takt._starten` ohne Launcher führen."""
        code = {z["id"] for z in ARBEIT if z["regel"] == "code"}
        self.assertEqual(code, _linter_konstante("ARBEIT_CODE"))
        hindernis = (PLATTFORMEN_ORDNER / "takt.py").read_text(encoding="utf-8").split("def _hindernis", 1)[1].split("\n", 3)[2]
        self.assertEqual(set(re.findall(r'"([a-z_]+)"', hindernis.split(" in (", 1)[1])), code)

    def test_go_pruefung_fest_wie_im_takt(self):
        zeile = next(z for z in ARBEIT if z["id"] == "go_pruefung")
        self.assertEqual((zeile["regel"], zeile["modell"]), ("fest", takt.GO_PRUEFUNG_MODELL))
        self.assertEqual(_linter_konstante("ARBEIT_OPUS"), takt.GO_PRUEFUNG_MODELL)


@unittest.skipIf(yaml is None or not PLATFORMS.exists(), "PyYAML oder model/ fehlt")
class TabelleImTestmodell(unittest.TestCase):
    """Das Testmodell (hilfe.ARBEIT) ist eine Kopie ohne `grund`; die Quelle ist model/platforms.yaml."""

    def test_gleich_der_quelle(self):
        echt = yaml.safe_load(PLATFORMS.read_text(encoding="utf-8"))["arbeit"]
        self.assertEqual([{k: v for k, v in z.items() if k != "grund"} for z in echt], ARBEIT)


class Vorrang(unittest.TestCase):
    """`launcher._modell_waehlen` ohne Firma, mit einem kleinen Modell."""

    def modell(self, arbeit=None):
        return {"platforms": {"modelle_gepinnt": [OPUS, SONNET, HAIKU], "arbeit": ARBEIT if arbeit is None else arbeit, "modellwahl": MODELLWAHL},
                "blueprints": {"bp": {"id": "bp", "modell": SONNET}}}

    def waehlen(self, rolle, art, wunsch=None, arbeit=None):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("COASE_MODELL_ERSATZ", None)
            return launcher._modell_waehlen({"modell": rolle, "blueprint": "bp@0.1"}, wunsch, self.modell(arbeit), art)

    def test_regeln(self):
        faelle = [
            (HAIKU, "eingang", (HAIKU, "art_hoechstens", HAIKU)),  # Ein Haiku-Agent bleibt Haiku
            (SONNET, "eingang", (SONNET, "art_hoechstens", SONNET)),
            (OPUS, "eingang", (SONNET, "art_hoechstens", SONNET)),  # Ein Opus-Agent läuft hinter einem Tor mit Sonnet
            (OPUS, "sitzung_beitrag", (SONNET, "art_hoechstens", SONNET)),
            (SONNET, "aussen_pruefung", (OPUS, "art_fest", OPUS)),  # fest auch über dem Modell der Rolle
            (HAIKU, "go_pruefung", (OPUS, "art_fest", OPUS)),
            (OPUS, "umsetzung", (SONNET, "bau", SONNET)),  # S-420 (E-6): Bau mittel
            (HAIKU, "umsetzung", (HAIKU, "bau", HAIKU)),  # Gremium Q5: die Regel hebt nie an
            (OPUS, "eingang_stab", (OPUS, "rolle", OPUS)),
            (OPUS, "", (OPUS, "rolle", OPUS)),  # ohne Art (Altbestand, direkte Aufrufe): Zeile auftrag
        ]
        for rolle, art, erwartet in faelle:
            with self.subTest(rolle=rolle, art=art):
                self.assertEqual(self.waehlen(rolle, art), erwartet)

    def test_ohne_modell_am_agenten_gilt_der_blueprint(self):
        self.assertEqual(self.waehlen(None, "team_pruefung"), (SONNET, "art_hoechstens", SONNET))

    def test_unbekannter_rang_nimmt_die_tabelle(self):
        """hoechstens heißt nie teurer: Kennt `profile.modell_rang` das Modell der Rolle nicht, gilt das Modell der Tabelle."""
        arbeit = [{"id": "eingang", "regel": "hoechstens", "modell": SONNET}]
        m = self.modell(arbeit)
        m["platforms"]["modelle_gepinnt"].append("modell-ohne-rang")
        os.environ.pop("COASE_MODELL_ERSATZ", None)
        self.assertEqual(launcher._modell_waehlen({"modell": "modell-ohne-rang"}, None, m, "eingang"), (SONNET, "art_hoechstens", SONNET))

    def test_wunsch_und_ersatz(self):
        self.assertEqual(self.waehlen(SONNET, "auftrag", wunsch=OPUS), (OPUS, "wunsch", SONNET))
        with mock.patch.dict(os.environ, {"COASE_MODELL_ERSATZ": HAIKU}):
            self.assertEqual(launcher._modell_waehlen({"modell": SONNET}, OPUS, self.modell(), "go_pruefung"), (HAIKU, "ersatz", OPUS),
                             "der Ersatz schlägt auch das feste Modell, die Tabelle steht daneben")

    def test_unbekannte_art_verweigert(self):
        for art, arbeit in (("gibt_es_nicht", None), ("prueflauf", None), ("eingang", [])):
            with self.subTest(art=art, arbeit=arbeit):
                with self.assertRaises(kern.Verweigert) as fall:
                    self.waehlen(SONNET, art, arbeit=arbeit)
                self.assertEqual(fall.exception.grund, "art_unbekannt")
        with mock.patch.dict(os.environ, {"COASE_MODELL_ERSATZ": HAIKU}):  # auch mit Ersatz: die Art wird zuerst geprüft
            with self.assertRaises(kern.Verweigert) as fall:
                launcher._modell_waehlen({"modell": SONNET}, None, self.modell(), "gibt_es_nicht")
            self.assertEqual(fall.exception.grund, "art_unbekannt")

    def test_tabellenmodell_nicht_gepinnt(self):
        arbeit = [{"id": "eingang", "regel": "hoechstens", "modell": "claude-fable-5-1"}]
        with self.assertRaises(kern.Verweigert) as fall:
            self.waehlen("claude-fable-5-1", "eingang", arbeit=arbeit)
        self.assertEqual(fall.exception.grund, "modell_nicht_gepinnt")


class ArtAmLauf(LauferTest):
    """Der Launcher nimmt die Art, bucht sie in `laeufe.art` und schreibt `modell_grund` in die Kette."""

    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="pruefzelle")

    def modell_argument(self, aufruf):
        return aufruf["argv"][aufruf["argv"].index("--model") + 1]

    def art_gebucht(self, run):
        with kern.lesen() as db:
            return db.execute("SELECT art, modell FROM laeufe WHERE run = ?", (run,)).fetchone()

    def test_opus_agent_im_eingang_mit_sonnet(self):
        daten = self.ok(launcher.lauf("einheit-a-po", "Eingang", art="eingang"))
        aufruf = self.claude.aufrufe()[-1]
        self.assertEqual((self.modell_argument(aufruf), aufruf["umgebung"]["COASE_MODELL"]), (SONNET, SONNET), "auch Subagenten höchstens Sonnet (Guard)")
        self.assertEqual(tuple(self.art_gebucht(daten["run"])), ("eingang", SONNET))
        angenommen = self.letzter("launcher.lauf_angenommen")["daten"]
        self.assertEqual((angenommen["art"], angenommen["modell"], angenommen["modell_grund"]), ("eingang", SONNET, "art_hoechstens"))
        self.assertNotIn("modell_tabelle", angenommen)
        lauf = self.letzter("launcher.lauf")["daten"]
        self.assertEqual((lauf["art"], lauf["modell_grund"]), ("eingang", "art_hoechstens"))

    def test_ersatz_steht_in_der_kette(self):
        with mock.patch.dict(os.environ, {"COASE_MODELL_ERSATZ": HAIKU}):
            daten = self.ok(launcher.lauf("qs-pruefer-1", "Prüfe", art="aussen_pruefung"))
        self.assertEqual(self.modell_argument(self.claude.aufrufe()[-1]), HAIKU)
        angenommen = self.letzter("launcher.lauf_angenommen")["daten"]
        self.assertEqual((angenommen["modell"], angenommen["modell_grund"], angenommen["modell_tabelle"]), (HAIKU, "ersatz", OPUS))
        self.assertEqual(tuple(self.art_gebucht(daten["run"])), ("aussen_pruefung", HAIKU))

    def test_unbekannte_art_startet_nicht(self):
        self.nein(launcher.lauf("a1-autor-1", "x", art="gibt_es_nicht"), "art_unbekannt")
        self.nein(launcher.lauf("a1-autor-1", "x", art="prueflauf"), "art_unbekannt")
        self.nein(launcher.lauf("a1-autor-1", "x", art=["eingang"]), "art_unbekannt")
        self.assertEqual(self.claude.aufrufe(), [])

    def test_ohne_art_wie_bisher(self):
        daten = self.ok(launcher.lauf("einheit-a-po", "von Hand"))
        self.assertEqual(self.modell_argument(self.claude.aufrufe()[-1]), OPUS)
        self.assertEqual(tuple(self.art_gebucht(daten["run"])), ("", OPUS))
        self.assertEqual(self.letzter("launcher.lauf_angenommen")["daten"]["modell_grund"], "rolle")

    def test_verwaister_lauf_behaelt_die_art(self):
        """`aufraeumen` bucht aus `prozess.json`; die Art steht dort seit 0.15.0, vorher fehlt sie (leer)."""
        for run, art in (("L-900", "eingang"), ("L-901", None)):
            ordner = kern.laufzeit() / "laeufe" / run
            ordner.mkdir(parents=True)
            eintrag = {"run": run, "agent": "a1-autor-1", "instanz": "I-9", "modell": SONNET, "gegenstand": run, "story": "", "kette": "", "topf": "betrieb",
                       "einheit": "A", "org_version": "", "start": kern.jetzt_iso(), "launcher_pid": 999999, "launcher_start": "", "launcher_start_genau": "", "max_usd": 1}
            if art:
                eintrag["art"] = art
            schreibe_json(ordner / "prozess.json", eintrag)
        self.assertEqual(sorted(launcher.aufraeumen()), ["L-900", "L-901"])
        self.assertEqual(tuple(self.art_gebucht("L-900")), ("eingang", SONNET))
        self.assertEqual(tuple(self.art_gebucht("L-901")), ("", SONNET))


class ArtImTakt(LauferTest):
    """Der Takt gibt die Art seiner Arbeit an den Launcher; Stab, Wache und retry haben eigene Zeilen oder tragen die Art des wiederholten Laufs."""

    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="stabs")

    def argument(self, agent):
        aufrufe = [a for a in self.claude.aufrufe() if a["umgebung"]["COASE_AGENT"] == agent]
        return aufrufe[-1]["argv"][aufrufe[-1]["argv"].index("--model") + 1]

    def test_eingang_e_po_sonnet_stab_rolle(self):
        with kern.transaktion() as db:
            bus.systemnachricht(db, "x", "einheit-a-po", "auftrag_an", "v1", "Hallo")
            bus.systemnachricht(db, "x", "stabs-agent", "auftrag_an", "v2", "Hallo Stab")
        arbeit = {a["agent"]: a["lauf_art"] for a in takt.faellige_arbeit()[0] if a["art"] == "eingang"}
        self.assertEqual(arbeit, {"einheit-a-po": "eingang", "stabs-agent": "eingang_stab"})
        gestartet = self.ok(takt.einmal())["gestartet"]
        self.assertEqual(sorted((g["art"], g["agent"]) for g in gestartet), [("eingang", "einheit-a-po"), ("eingang", "stabs-agent")])
        self.assertEqual((self.argument("einheit-a-po"), self.argument("stabs-agent")), (SONNET, OPUS))
        with kern.lesen() as db:
            self.assertEqual({z["agent"]: z["art"] for z in db.execute("SELECT agent, art FROM laeufe")}, {"einheit-a-po": "eingang", "stabs-agent": "eingang_stab"})

    def test_wache_je_stufe(self):
        self.assertEqual(takt._arbeit("feature_leer", "a1-po", "F-1", "x", wache="t_po")["lauf_art"], "feature_leer_tpo")
        self.assertEqual(takt._arbeit("feature_leer", "einheit-a-po", "F-1", "x", wache="e_po")["lauf_art"], "feature_leer_epo")
        self.assertEqual(takt._arbeit("feature_leer", "a1-po", "F-1", "x")["lauf_art"], "feature_leer", "ohne Stufe: art_unbekannt im Launcher")

    def retry(self, run, art):
        with kern.transaktion() as db:
            db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, "
                       "kosten_usd, is_error, permission_denials, art) VALUES (?, 'einheit-a-po', '', ?, '', '', '', '', 'betrieb', 'A', '', ?, ?, 1, 1, 0, 1, '[]', ?)",
                       (run, OPUS, kern.jetzt_iso(), kern.jetzt_iso(), art))
            kennung = kern.neue_id(db, "V")
            db.execute("INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) "
                       "VALUES (?, 'retry', ?, '', '', '', 'g', '{}', 'stabs-agent', '', 'offen', ?)", (kennung, run, kern.jetzt_iso()))
        ordner = kern.laufzeit() / "laeufe" / run
        ordner.mkdir(parents=True)
        (ordner / "auftrag.md").write_text("Eingang lesen.", encoding="utf-8")
        return kennung

    def test_retry_behaelt_die_art(self):
        neu, alt = self.retry("L-910", "eingang"), self.retry("L-911", "")
        arbeit = {a["verb"]: a for a in takt.faellige_arbeit()[0] if a["art"] == "retry"}
        self.assertEqual((arbeit[neu]["lauf_art"], arbeit[alt]["lauf_art"]), ("eingang", ""))
        self.ok(takt.einmal())
        with kern.lesen() as db:
            arten = [z["art"] for z in db.execute("SELECT art FROM laeufe WHERE run NOT IN ('L-910', 'L-911') ORDER BY start, run")]
        self.assertEqual(sorted(arten), ["", "eingang"], "retry eines Laufs ohne Art: Modell der Rolle, ohne Art gebucht")
        self.assertEqual(sorted(a["argv"][a["argv"].index("--model") + 1] for a in self.claude.aufrufe()), [OPUS, SONNET])


if __name__ == "__main__":
    unittest.main()
