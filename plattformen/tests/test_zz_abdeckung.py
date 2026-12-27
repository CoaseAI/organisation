"""Querschnitt: Jedes Werkzeug hat Erfolg und Verbot im Test gesehen, jede Wirkung steht in der Kette, nichts enthält Pfade dieses Rechners.

Der Dateiname sorgt dafür, dass diese Datei bei `discover` als letzte läuft. Einzeln gestartet fehlen die Beobachtungen, dann wird der Abdeckungstest übersprungen.
"""
import ast
import sys
import importlib
import json
import tempfile
from pathlib import Path

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import controlling
import freigabe
import kern
import profile
import rahmen

PARALLEL = "zuletzt"  # S-426: braucht die Beobachtungen aller Prozesse (parallel_suite.py)

# Werkzeuge, die für Agenten immer verweigern; der Erfolg läuft über den Weg für Menschen und ist dort getestet.
NUR_VERBOT = {"controlling.kosten_setzen"}
# Ab Eintrag 039: Jedes neue Werkzeug-Argument sah Erfolg und Verbot, jeweils mit Wert.
NEUE_ARGUMENTE = {"backlog.kriterium_setzen": ["pruefung", "misst", "ort", "stufe", "messung", "ausnahme", "messzeitpunkt",
                                                "werte_von"], "zustimmung.zustimmen": ["auftrag"],
                  # 0.15.0, Baustein c: wo beobachtet: test_zaehlbar (StufeUndMessung, Antrag, Abnahme, Aussenschritt); stufe, messung unten am Antrag
                  "backlog.abnehmen": ["messungen"],
                  # 0.16.6, OPL-51: wo beobachtet: test_zielkette (Traegt), dazu die Abkürzungen in hilfe.py und bootstrap/test_ende_zu_ende.py
                  "backlog.kriterium_traegt": ["eintrag_id", "schluessel", "traeger", "entfernen"],
                  # 0.13.0, Block 1: neue Werkzeuge des T-PO, beide Argumente mit Erfolg und Verbot
                  "planung.story_vorgaenger_setzen": ["story_id", "vorgaengerin"], "planung.story_vorgaenger_entfernen": ["story_id", "vorgaengerin"],
                  # 0.13.0, Block 4: der Architekt bedient (Mandat 0.5), der T-UT übernimmt ein Ergebnis in den Arbeitsbaum (test_aussen.Architekt, .Uebernehmen)
                  "aussen.aussenschritt_beginnen": ["aussenschritt_id"],
                  "aussen.aussenschritt_abschliessen": ["aussenschritt_id", "dateien", "notiz", "status", "wert"],
                  "aussen.aussenschritt_ablehnen": ["aussenschritt_id", "grund"],
                  "aussen.aussen_uebernehmen": ["aussenschritt_id", "datei", "story", "fence", "ziel"],
                  # 0.13.0, Block 3: Antrag auf ein geändertes Kriterium, Zustimmung, Ablehnung; misst und ort an kriterium_setzen (test_kriterien)
                  "backlog.kriterium_aendern_beantragen": ["eintrag_id", "schluessel", "messbar", "pruefart", "grund", "pruefung", "misst", "ort", "stufe",
                                                           "messung", "ausnahme", "messzeitpunkt", "werte_von"],  # S-632: werte_von in test_b_k4_planlinter (WerteVonImPlan); S-521: ausnahme in test_b_k4_planlinter (AusnahmeImPlan); S-498: test_b_k1_ablaufgraph
                  "backlog.kriterium_zustimmen": ["antrag_id"], "backlog.kriterium_ablehnen": ["antrag_id", "grund"],
                  # 0.13.0, Block 2: Korrektur-Feature nach Phase B (test_planung.Korrektur)
                  # S-434, G-2: Pflichtfelder der Story-Vorlage (test_story_vorlage)
                  # S-656, E7-c: k1 im selben Schritt wie die Story (test_story_vorlage.Obergrenze)
                  "backlog.eintrag_anlegen": ["korrektur_zu", "aendert", "braucht", "erzeugt", "k1", "k1_pruefart",
                                             "faehigkeiten", "voraussetzungen", "eingang"],  # S-504; S-464 (test_ausfuehrbarkeit)
                  "backlog.eintrag_aendern": ["aendert", "braucht", "erzeugt", "faehigkeiten", "voraussetzungen",
                                              "messplan", "eingang"],  # S-539 (test_b_k12_messplan), S-504 (test_b_k2_kanten_korrektur)
                  # 0.13.0, Block 9: Prüfvermerk für ein Go vorab (test_go.GoVorab); Prüfung zu 0.13.0: je go-Schritt, an der Plattform backlog; 0.14.0 vom Stab
                  # S-1033 (Z41-k5, K10): `regeln`, wo beobachtet: test_z44_z41_k5_k10
                  "aussen.go_pruefung_vermerken": ["aussenschritt_id", "ergebnis", "notiz", "regeln"],
                  # S-414 (SV-03): Wirkung nach außen, Pflichtfeld mit fester Wertemenge (test_begriffe)
                  "aussen.aussenschritt_anlegen": ["wirkung", "vorbereitung_planung", "kosten_eur",  # S-464: die beiden letzten in test_ausfuehrbarkeit
                                                   "kriterium"],  # S-527 (test_b_k5_messregeln)
                  # 0.15.0, Baustein b: Committen und Einarbeiten über die Plattform (test_werkstatt_schreibrecht)
                  "werkstatt.commit_erstellen": ["eintrag_id", "fence", "produkt", "nachricht"],
                  "werkstatt.einarbeiten_anfordern": ["eintrag_id", "fence", "produkt", "quelle"],
                  # S-608, S-609: Beleg einer Maßnahme, Retro je Ziel und Bezug der Lehre (test_c_k9_retro)
                  "controlling.massnahme_nachhalten": ["beleg", "frist", "grund"], "retro.lehre_buchen": ["ziel", "ebene", "bezug"],
                  "controlling.massnahmen": ["team", "nur_faellig"],  # Entscheidung 154 (test_retro_lehre)
                  # S-515 (test_p1_probefirma), S-536 (test_b_k6_invarianten)
                  "firmenwissen.firmenwissen_beginnen": ["ziel"], "firmenwissen.firmenwissen_lesen": ["ziel", "bereich", "ab"],
                  "invarianten.invariante_setzen": ["eintrag_id", "art", "produkt", "pfade", "grund", "pruefart", "pruefung"],
                  # S-576 Nachbesserung (Befund 1): Kosten beim Beginnen eines Tickets aus der Erkennung (test_c_k13_z36_teile.Erkennungsweg)
                  "tickets.ticket_beginnen": ["kosten"],
                  # O166 (OPL-166, k1): Rolle des T-UT beim Einstellen (test_hr.O166Einstellen)
                  "hr.agent_anlegen": ["tut_rolle"],
                  # O187 (OPL-187): Verlauf nur auf Anfrage, seitenweise (test_o187_lesen_kompakt, Suite org-plattform-2)
                  "backlog.lesen": ["abschnitt", "seite"]}
# 0.13.0, Block 7: kein neues Werkzeug-Argument. `./firma ziel nachplanen` ist ein Weg für Menschen (`backlog.ziel_nachplanen_mensch`, test_planung.Weiterplanen),
# `aussen.anlegen_intern` ein Python-Weg der Plattform (test_aussen.Intern); `backlog.lesen` liefert nur zwei Felder mehr.
# Neue Argumente, die im Schema optional bleiben müssen.
OPTIONAL = {"backlog.kriterium_setzen": ["stufe", "messung", "ausnahme", "messzeitpunkt", "werte_von"],
            "backlog.kriterium_aendern_beantragen": ["stufe", "messung", "ausnahme", "messzeitpunkt", "werte_von"], "backlog.abnehmen": ["messungen"],
            "aussen.aussenschritt_abschliessen": ["status", "wert"], "backlog.kriterium_traegt": ["entfernen"],
            "aussen.aussenschritt_anlegen": ["kriterium"], "tickets.ticket_beginnen": ["kosten"], "hr.agent_anlegen": ["tut_rolle"],
            "backlog.lesen": ["abschnitt", "seite"],
            "controlling.massnahme_nachhalten": ["frist", "grund"], "controlling.massnahmen": ["team", "nur_faellig"]}
MODULE = [importlib.import_module(p) for p in profile.PLATTFORMEN]


def alle_werkzeuge():
    return [(modul.__name__, f) for modul in MODULE for f in modul.WERKZEUGE]


def beispiel(typ):
    return {"string": "x", "integer": 1, "number": 1.0, "boolean": False, "array": ["x"], "object": {"x": 1}}[typ]


def pflicht_argumente(f):
    schema = f.werkzeug["inputSchema"]
    return {name: beispiel(schema["properties"][name]["type"]) for name in schema["required"]}


class JedesWerkzeug(FirmaTest):
    def test_unbekannte_identitaet_wird_verweigert(self):
        with self.als("fremd"):
            for modul, f in alle_werkzeuge():
                with self.subTest(werkzeug=f"{modul}.{f.werkzeug['name']}"):
                    self.nein(f(**pflicht_argumente(f)), "unbekannte_identitaet")

    def test_identitaet_ist_kein_parameter(self):
        for modul, f in alle_werkzeuge():
            felder = set(f.werkzeug["inputSchema"]["properties"])
            self.assertFalse(felder & {"mensch", "identitaet", "coase_agent", "als"}, f"{modul}.{f.werkzeug['name']}")

    def test_form(self):
        for modul, f in alle_werkzeuge():
            with self.subTest(werkzeug=f"{modul}.{f.werkzeug['name']}"):
                self.assertTrue(f.werkzeug["description"].strip())
                self.assertFalse(f.werkzeug["inputSchema"]["additionalProperties"])

    # Erfolg und Verbot je Werkzeug und je neues Argument prüft seit S-378 (Weg b) jede Suite für die ihr zugeordneten Einträge (abdeckung_suite.py).
    def test_neue_argumente_stehen_im_schema(self):
        werkzeuge = {f"{f.__module__}.{f.werkzeug['name']}": f for _, f in alle_werkzeuge()}
        for name, argumente in NEUE_ARGUMENTE.items():
            for argument in argumente:
                self.assertIn(argument, werkzeuge[name].werkzeug["inputSchema"]["properties"], name)
        for name, argumente in OPTIONAL.items():
            for argument in argumente:
                self.assertNotIn(argument, werkzeuge[name].werkzeug["inputSchema"]["required"], f"{name}: {argument} bleibt optional")
        self.assertEqual(werkzeuge["backlog.kriterium_traegt"].werkzeug["inputSchema"]["properties"]["entfernen"]["type"], "boolean")


class Kette(FirmaTest):
    def test_jede_schreibende_funktion_ruft_nachweis_auf(self):
        """Quelltextprüfung: Eine Funktion, die in die Datenbank schreibt und zum Werkzeug gehört, ruft kern.nachweis auf."""
        # Je Quelldatei: Eintrag 038 legt Werkzeuge der Backlog-Plattform in planung.py. Ein Hilfsaufruf zählt, wenn die Hilfe selbst nachweist.
        dateien = {}
        for modul in MODULE:
            for f in modul.WERKZEUGE:
                dateien.setdefault(sys.modules[f.__module__].__file__, {})[f.werkzeug["name"]] = f.werkzeug["liest"]

        def aufrufe(knoten):
            alle = [n for n in ast.walk(knoten) if isinstance(n, ast.Call)]
            return ({f"{n.func.value.id}.{n.func.attr}" for n in alle if isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)},
                    {n.func.id for n in alle if isinstance(n.func, ast.Name)})

        for datei, namen in dateien.items():
            funktionen = {k.name: k for k in ast.parse(Path(datei).read_text(encoding="utf-8")).body if isinstance(k, ast.FunctionDef)}
            weisen_nach = {name for name, k in funktionen.items() if "kern.nachweis" in aufrufe(k)[0]}
            for name, liest in namen.items():
                self.assertIn(name, funktionen, f"{datei}: {name} nicht gefunden")
                ruft, eigene = aufrufe(funktionen[name])
                if liest:
                    self.assertNotIn("kern.transaktion", ruft, f"{name} heißt liest, schreibt aber")
                elif name != "kosten_setzen":
                    self.assertTrue("kern.nachweis" in ruft or eigene & weisen_nach, f"{name} ohne Nachweis")


class Portabel(FirmaTest):
    def test_keine_absoluten_pfade_in_laufzeitdaten(self):
        """Ein voller Durchlauf, dann werden Kette, Tabellen und JSON-Dateien nach dem Pfad dieser Firma durchsucht."""
        ziel = self.ziel_bereit()
        feature = self.feature_bereit(ziel)
        self.story_abgenommen(feature)
        self.lauf_buchen("r1", story="S-1", kosten=0.1)
        rahmen.festlegen("mensch:gruender")
        self.ok(rahmen.verb("inform", "G-1", "Grund"))
        anfrage = self.ok(freigabe.freigabe_anfragen("kosten", "w", "w", "r", "r", "n", gegenstand={"eur_je_usd": 0.9}))["id"]
        with self.als(None):
            self.ok(freigabe.erteilen(anfrage, "gruender"))
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 10))
        import hr
        with self.als("einheit-a-po"):
            self.ok(hr.agent_anlegen("a1-neu", "A", "Mandat", {"rolle": "x"}, "umsetzung_text", "Zweck", team="A1"))
        with self.als("gibt-es-nicht"):
            self.nein(hr.agenten_liste())
        import aussen  # Eintrag 052: Außenschritt mit Paket, abgeschlossen mit einer Datei aus einem fremden Temp-Ordner
        (self.home / "werkstatt" / "S-1" / "paket").mkdir(parents=True)
        (self.home / "werkstatt" / "S-1" / "paket" / "README.md").write_text("Quelle\n", encoding="utf-8")
        self.ok(aussen.aussenschritt_anlegen("probe", ziel, "Probe", "Log", "werkstatt/S-1/paket", wirkung="keine"))
        with tempfile.TemporaryDirectory() as fremd:
            (Path(fremd) / "probe.log").write_text("ok\n", encoding="utf-8")
            with self.als(None):
                self.ok(aussen.abschliessen_mensch("gruender", "AS-1", [str(Path(fremd) / "probe.log")], "Notiz"))
            fremd_roh, fremd_echt = fremd, str(Path(fremd).resolve())
        self.assertNotIn(fremd_roh, kern.nachweis_pfad().read_text(encoding="utf-8"))
        self.assertNotIn(fremd_echt, kern.nachweis_pfad().read_text(encoding="utf-8"))
        pfad = str(self.home)
        roh = str(Path(pfad).resolve())
        def pruefe(text, wo):
            self.assertNotIn(pfad, text, wo)
            self.assertNotIn(roh, text, wo)
        pruefe(kern.nachweis_pfad().read_text(encoding="utf-8"), "nachweis")
        for datei in (self.home / "laufzeit").rglob("*.json"):
            if datei.relative_to(self.home / "laufzeit").parts[0] == "mcp":
                continue  # Eintrag 049: erzeugt mit Pfaden dieser Maschine wie bei `erzeugen.py`, nicht in der Sicherung (`sicherung.LAUFZEIT_OHNE`)
            pruefe(datei.read_text(encoding="utf-8"), str(datei.name))
        pruefe((self.home / ".claude" / "agents" / "a1-neu.md").read_text(encoding="utf-8"), "agentendatei")
        with kern.lesen() as db:
            tabellen = [z[0] for z in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            for tabelle in tabellen:
                for zeile in db.execute(f"SELECT * FROM {tabelle}"):
                    pruefe(json.dumps(tuple(zeile), default=str), tabelle)

    def test_interner_fehler_verraet_keinen_pfad(self):
        import nachweis
        kern.modell_pfad().write_text("{kaputt", encoding="utf-8")
        antwort = nachweis.kette_pruefen()
        self.assertNotIn(str(self.home), json.dumps(antwort))

    def test_nur_standardbibliothek_und_kein_fcntl(self):
        import sys
        eigene = {p.stem for p in PLATTFORMEN_ORDNER.glob("*.py")}
        for datei in PLATTFORMEN_ORDNER.glob("*.py"):
            for knoten in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
                module = []
                if isinstance(knoten, ast.Import):
                    module = [a.name.split(".")[0] for a in knoten.names]
                elif isinstance(knoten, ast.ImportFrom):
                    module = [(knoten.module or "").split(".")[0]]
                for modul in module:
                    self.assertTrue(modul in eigene or modul in sys.stdlib_module_names, f"{datei.name}: {modul}")
                    self.assertNotEqual(modul, "fcntl", datei.name)

    def test_kein_shell_true(self):
        for datei in PLATTFORMEN_ORDNER.glob("*.py"):
            self.assertNotIn("shell=True", datei.read_text(encoding="utf-8"), datei.name)
