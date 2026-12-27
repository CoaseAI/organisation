"""S-659 (E7-b1, Teilaussagen c und d): Ursache an Rückgaben. Die Codes der automatischen Rückgaben liest der Test aus dem Quelltext der Plattform (AST),
nicht aus einer zweiten Liste; die Zuordnung kommt aus model/platforms.yaml.

S-660 (Teilaussagen a, b, e): `ursache` ist beim Zurückgeben Pflicht, geprüft auch mit den echten Rollenprofilen."""
import ast
import json
import os
import shutil
import sqlite3
import unittest
from pathlib import Path

import yaml

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, schreibe_json

import backlog
import ergebnisse
import integration
import kern
import profile
import prueflauf
from test_mcp import Sitzung
from test_modell_echt import MODELL, kompilieren

PLATFORMS = Path(PLATTFORMEN_ORDNER).parent / "model" / "platforms.yaml"


def tabelle_echt():
    return yaml.safe_load(PLATFORMS.read_text(encoding="utf-8"))["rueckgabe_ursachen"]


def _baum(modul):
    return ast.parse((Path(PLATTFORMEN_ORDNER) / f"{modul}.py").read_text(encoding="utf-8"))


def _funktionen(modul):
    return {k.name: k for k in _baum(modul).body if isinstance(k, ast.FunctionDef)}


def _text(knoten):
    return knoten.value if isinstance(knoten, ast.Constant) and isinstance(knoten.value, str) else None


def _name(knoten):
    return knoten.id if isinstance(knoten, ast.Name) else knoten.attr if isinstance(knoten, ast.Attribute) else ""


def _erreichbar(wurzeln, module):
    """Die Funktionen, die von `wurzeln` ((modul, name)) aus genannt werden, in den Modulen aus `module`, auch als Wert übergeben."""
    alle = {m: _funktionen(m) for m in module}
    offen, fertig = list(wurzeln), set()
    while offen:
        modul, name = offen.pop()
        if (modul, name) in fertig:
            continue
        fertig.add((modul, name))
        for k in ast.walk(alle[modul][name]):
            if isinstance(k, ast.Name) and k.id in alle[modul]:
                offen.append((modul, k.id))
            elif isinstance(k, ast.Attribute) and isinstance(k.value, ast.Name) and k.value.id in alle and k.attr in alle[k.value.id]:
                offen.append((k.value.id, k.attr))
    return [(modul, name, alle[modul][name]) for modul, name in sorted(fertig)]


def codes_prueflauf():
    """Jeder Grund, den eine Zeile eines Prüflaufs tragen kann: `_Fehler("x")`, `grund = "x"`, `x["grund"] = "x"`, `{"grund": "x"}`, die Paare
    ("fehler" oder "rot", "x") und, in `_kehren`, jede zurückgegebene Zeichenkette. Dazu die Mengen INFRA und SUITE_INFRA."""
    codes = set(prueflauf.INFRA) | set(prueflauf.SUITE_INFRA)
    wurzeln = [("prueflauf", "_einzeln"), ("prueflauf", "koepfe"), ("parallel_suite", "laufen")]
    for _, name, funktion in _erreichbar(wurzeln, ("prueflauf", "parallel_suite", "pruefumgebung")):
        for k in ast.walk(funktion):
            if isinstance(k, ast.Call) and _name(k.func) == "_Fehler" and k.args:
                codes.add(_text(k.args[0]))
            elif isinstance(k, ast.Assign):
                for ziel in k.targets:
                    if _name(ziel) == "grund" or isinstance(ziel, ast.Subscript) and _text(ziel.slice) == "grund":
                        codes |= {_text(w) for w in ast.walk(k.value) if _text(w)} if isinstance(k.value, (ast.Constant, ast.IfExp, ast.BoolOp)) else set()
            elif isinstance(k, ast.Dict):
                codes |= {_text(w) for s, w in zip(k.keys, k.values) if s is not None and _text(s) == "grund"}
            elif isinstance(k, ast.Tuple) and len(k.elts) >= 2 and _text(k.elts[0]) in ("fehler", "rot"):
                codes.add(_text(k.elts[1]))
            elif name == "_kehren" and isinstance(k, ast.Return) and k.value is not None:
                codes.add(_text(k.value))
    return {c for c in codes if c and c not in ("grund", "gruen", "rot", "fehler")}  # Ergebnisse und Feldnamen, keine Gründe


def codes_einarbeiten():
    """Die Gründe, mit denen der Takt nicht selbst einarbeitet: die Schlüssel von GRUENDE_EINARBEITEN und jeder Grund, den der Code von `einarbeiten` und
    `einarbeitbar` aus nennt (`nein("x")`, viertes Argument von `_nicht_eingearbeitet`, `{"grund": "x"}`)."""
    codes = set(integration.GRUENDE_EINARBEITEN)
    for _, name, funktion in _erreichbar([("integration", "einarbeiten"), ("integration", "einarbeitbar")], ("integration",)):
        for k in ast.walk(funktion):
            if isinstance(k, ast.Call) and _name(k.func) == "nein" and k.args:
                codes.add(_text(k.args[0]))
            elif isinstance(k, ast.Call) and _name(k.func) == "_nicht_eingearbeitet" and len(k.args) > 3:
                codes.add(_text(k.args[3]))
            elif isinstance(k, ast.Dict):
                codes |= {_text(w) for s, w in zip(k.keys, k.values) if s is not None and _text(s) == "grund"}
    return {c for c in codes if c}


def aufrufe_der_rueckgabe():
    """(Datei, Zeile, Aufruf) jedes Aufrufs von `_zurueckgeben` oder `integration.zurueckgeben` im Code der Plattform."""
    aus = []
    for datei in sorted(Path(PLATTFORMEN_ORDNER).glob("*.py")):
        for k in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
            if not isinstance(k, ast.Call):
                continue
            ziel = k.func
            automatisch = _name(ziel) == "_zurueckgeben" or (isinstance(ziel, ast.Attribute) and ziel.attr == "zurueckgeben" and _name(ziel.value) == "integration") \
                or (datei.stem == "integration" and isinstance(ziel, ast.Name) and ziel.id == "zurueckgeben")
            if automatisch:
                aus.append((datei.name, k.lineno, k))
    return aus


def codes_aufrufe():
    """Die wörtlich genannten Codes: `codes=["x"]` an den Aufrufen, `rueckgabe_code="x"` an der Arbeit des Takts und der Standard in `_integration_zurueck`."""
    codes = set()
    for _, _, aufruf in aufrufe_der_rueckgabe():
        for kw in aufruf.keywords:
            if kw.arg == "codes" and isinstance(kw.value, ast.List):
                codes |= {_text(e) for e in kw.value.elts} | {_text(w) for e in kw.value.elts if isinstance(e, ast.BoolOp) for w in e.values}
    for k in ast.walk(_baum("takt")):
        if isinstance(k, ast.keyword) and k.arg == "rueckgabe_code":
            codes.add(_text(k.value))
    return {c for c in codes if c}


def codes_der_automatischen_rueckgaben():
    exits = {prueflauf.rueckgabe_code("exit 1"), prueflauf.rueckgabe_code("exit -9")}
    return codes_prueflauf() | codes_einarbeiten() | codes_aufrufe() | exits


class TabelleDerUrsachen(unittest.TestCase):
    def test_jeder_code_aus_dem_code_der_plattform_steht_in_der_tabelle(self):
        codes = codes_der_automatischen_rueckgaben()
        # Greift das Lesen nicht mehr, wäre der Vergleich leer und immer grün.
        for erwartet in ("zeitlimit", "objekte_unecht", "prozess_ueberlebt", "kein_commit", "parallel_kennzeichnung", "tests_ohne_summe",
                         "pruefumgebung_veraltet", "export_unvollstaendig", "konflikt", "deckel", "stand_geaendert", "pruefauftrag_ohne_baum",
                         "hauptzweig", "zaehlung", "exit", "lauf_abgebrochen"):
            self.assertIn(erwartet, codes)
        self.assertEqual(sorted(codes - {z["code"] for z in tabelle_echt()}), [])

    def test_jeder_automatische_aufruf_nennt_codes(self):
        aufrufe = aufrufe_der_rueckgabe()
        self.assertGreaterEqual(len(aufrufe), 5)
        self.assertEqual([(d, z) for d, z, a in aufrufe if "codes" not in {kw.arg for kw in a.keywords}], [])

    def test_jede_arbeit_integration_des_takts_nennt_ihren_code(self):
        arbeiten = [k for k in ast.walk(_baum("takt")) if isinstance(k, ast.Call) and _name(k.func) == "_arbeit" and _text(k.args[0]) == "integration"]
        self.assertGreaterEqual(len(arbeiten), 2)
        self.assertEqual([k.lineno for k in arbeiten if "rueckgabe_code" not in {kw.arg for kw in k.keywords}], [])

    def test_automatische_rueckgaben_schreibt_nur_prueflauf(self):
        treffer = []
        for datei in sorted(Path(PLATTFORMEN_ORDNER).glob("*.py")):
            for k in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
                if isinstance(k, ast.Call) and _name(k.func) == "rueckgabe_schreiben" and "automatisch" in {kw.arg for kw in k.keywords}:
                    treffer.append(datei.stem)
        self.assertEqual(treffer, ["prueflauf"])

    def test_tabelle_hat_je_code_eine_zeile_mit_einer_der_vier_ursachen(self):
        zeilen = tabelle_echt()
        self.assertEqual(len(zeilen), len({z["code"] for z in zeilen}))
        self.assertEqual([z for z in zeilen if z["ursache"] not in ergebnisse.URSACHEN], [])

    def test_einwand_eines_fachreviews_steht_in_der_tabelle(self):
        """S-660: Die Plattform setzt die Ursache dieser Rückgabe selbst; der Code in fachreview.py hat seine Zeile."""
        self.assertIn('"fachreview_einwand"', (Path(PLATTFORMEN_ORDNER) / "fachreview.py").read_text(encoding="utf-8"))
        self.assertEqual({z["code"]: z["ursache"] for z in tabelle_echt()}.get("fachreview_einwand"), "bau")

    def test_standard_infrastruktur(self):
        ursache = {z["code"]: z["ursache"] for z in tabelle_echt()}
        for code in ("zeitlimit", "objekte_unecht", "lauf_abgebrochen", "abgebrochen"):
            self.assertEqual(ursache[code], "infrastruktur", code)


class AutomatischeUrsache(FirmaTest):
    def setUp(self):
        super().setUp()
        pfad = self.home / "laufzeit" / "modell.json"
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        modell["platforms"]["rueckgabe_ursachen"] = tabelle_echt()
        schreibe_json(pfad, modell)

    def zeile(self, story):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM rueckgaben WHERE eintrag = ? ORDER BY rowid DESC LIMIT 1", (story,)).fetchone())

    def automatisch(self, gruende):
        story = self.story_berichtet()
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            prueflauf._zurueckgeben(db, eintrag, "rot", codes=[prueflauf.rueckgabe_code(g) for g in gruende])
        return story

    def test_zeitlimit_traegt_infrastruktur(self):
        story = self.automatisch(["zeitlimit"])
        zeile = self.zeile(story)
        self.assertEqual((zeile["automatisch"], zeile["ursache"]), (1, "infrastruktur"))
        self.assertEqual(self.letzter("prueflauf.zurueckgeben")["daten"]["ursache"], "infrastruktur")

    def test_roter_test_neben_zeitlimit_ist_bau(self):
        self.assertEqual(self.zeile(self.automatisch(["zeitlimit", "exit 1"]))["ursache"], "bau")

    def test_abbruch_durch_signal_traegt_infrastruktur(self):
        self.assertEqual(self.zeile(self.automatisch(["exit -9"]))["ursache"], "infrastruktur")

    def test_takt_gibt_objekte_unecht_mit_infrastruktur_zurueck(self):
        story = self.story_berichtet()
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            integration._nicht_eingearbeitet(db, eintrag, [], integration.GRUND_OBJEKTE)
        self.assertEqual(self.zeile(story)["ursache"], "infrastruktur")

    def test_unbekannter_code_bricht_die_rueckgabe_nicht(self):
        self.assertEqual(self.zeile(self.automatisch(["gibt_es_nicht"]))["ursache"], "ohne")

    def test_schreiben_verweigert_fremde_ursache(self):
        story = self.story_berichtet()
        with kern.transaktion() as db:
            with self.assertRaises(kern.Verweigert) as fall:
                ergebnisse.rueckgabe_schreiben(db, story, 2, "sonstiges", "takt", ursache="laune")
        self.assertEqual(fall.exception.grund, "ursache_unbekannt")


class Bestandsmigration(FirmaTest):
    """(d): Ein Bestandsabbild vor Schritt 016 (Tabelle `rueckgaben` ohne `ursache`, Schritte 001 bis 015 vermerkt, mit Rückgaben aus der Plattform). Migriert
    wird eine Kopie der Datei, geöffnet über den normalen Weg (`kern.verbinden`)."""

    def bestandsabbild(self):
        """Zwei Rückgaben (eine von Hand, eine automatisch), dann die Datenbank auf den Stand vor Schritt 016 zurück und als Abbild gesichert."""
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.zurueckgeben(story, "passt nicht"))
        zweite = self.story_berichtet()
        with kern.transaktion() as db:
            prueflauf._zurueckgeben(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (zweite,)).fetchone(), "rot", codes=["zeitlimit"])
        abbild = self.home / "bestand.db"
        quelle = kern.verbinden()
        ziel = sqlite3.connect(abbild)
        try:
            quelle.backup(ziel)
            ziel.execute("ALTER TABLE rueckgaben DROP COLUMN ursache")
            ziel.execute("DELETE FROM migrationen WHERE name = '016_rueckgaben_ursache'")
            ziel.commit()
        finally:
            quelle.close()
            ziel.close()
        return abbild

    def test_kopie_der_bestands_db_migriert_und_traegt_ohne(self):
        abbild = self.bestandsabbild()
        alt = sqlite3.connect(abbild)
        try:
            self.assertNotIn("ursache", [s[1] for s in alt.execute("PRAGMA table_info(rueckgaben)")])
            vorher = alt.execute("SELECT * FROM rueckgaben ORDER BY rowid").fetchall()
        finally:
            alt.close()
        self.assertEqual(len(vorher), 2)
        pfad = kern.db_pfad()
        for rest in (pfad, Path(f"{pfad}-wal"), Path(f"{pfad}-shm")):
            rest.unlink(missing_ok=True)
        shutil.copyfile(abbild, pfad)
        with kern.lesen() as db:
            nachher = [tuple(z) for z in db.execute("SELECT id, eintrag, runde, art, kriterium, automatisch, grund, von, ts, ursache FROM rueckgaben ORDER BY rowid")]
            self.assertIsNotNone(db.execute("SELECT 1 FROM migrationen WHERE name = '016_rueckgaben_ursache'").fetchone())
        self.assertEqual([z[:9] for z in nachher], [tuple(z) for z in vorher])
        self.assertEqual([z[9] for z in nachher], ["ohne", "ohne"])

    def test_zweiter_lauf_traegt_nichts_nach(self):
        story = self.story_berichtet()
        with kern.transaktion() as db:
            ergebnisse.rueckgabe_schreiben(db, story, 2, "prueflauf", "takt", automatisch=True, ursache="bau")
            db.execute("DELETE FROM migrationen")
            kern._migrieren(db)
            self.assertEqual([z["ursache"] for z in db.execute("SELECT ursache FROM rueckgaben WHERE eintrag = ?", (story,))], ["bau"])


class Pflichtfeld(FirmaTest):
    """S-660 (E7-b1), Teilaussagen a und b. `echt` ist das Werkzeug ohne die Füllung der Testhilfe (`_rueckgabe_ursache_fuellen`)."""

    def echt(self, *args, **kwargs):
        return backlog.zurueckgeben.__wrapped__(*args, **kwargs)

    def stand(self, story):
        """Alles, was eine Rückgabe ändert: Eintrag, Rückgaben, Merker des Takts."""
        with kern.lesen() as db:
            return ([dict(z) for z in db.execute("SELECT * FROM eintraege WHERE id = ?", (story,))],
                    [dict(z) for z in db.execute("SELECT * FROM rueckgaben ORDER BY rowid")],
                    [dict(z) for z in db.execute("SELECT * FROM takt_versuche ORDER BY schluessel")])

    def verweigert(self, grund, werte):
        """Als Claim-Inhaber: Bei ihm schriebe eine Rückgabe auch den Merker des Takts."""
        story, _ = self.story_gezogen()
        vorher = self.stand(story)
        for kwargs in werte:
            with self.subTest(**kwargs), self.als("a1-autor-1"):
                antwort = self.nein(self.echt(story, "geht nicht", **kwargs), grund)
                self.assertEqual(antwort["grund"], grund)
            self.assertEqual(self.stand(story), vorher)

    def test_a_ohne_oder_leer_ist_pflichtfeld_leer(self):
        self.verweigert("pflichtfeld_leer:ursache", [{}, {"ursache": ""}, {"ursache": "   "}])

    def test_b_fremder_wert_und_ohne_sind_unbekannt(self):
        self.verweigert("ursache_unbekannt", [{"ursache": w} for w in ("laune", "ohne", "Bau", " bau", "bau,umfang", "sonstiges")])

    def test_jeder_der_vier_werte_steht_am_eintrag(self):
        story = None
        for ursache in ("infrastruktur", "kriterium", "bau", "umfang"):
            with self.subTest(ursache=ursache):
                story = self.story_berichtet()
                with self.als("a1-teamcoach"):
                    self.ok(self.echt(story, "passt nicht", ursache=ursache))
                    gelesen = self.ok(backlog.lesen_voll(story))["rueckgaben"]
                self.assertEqual([(z["ursache"], z["automatisch"]) for z in gelesen], [(ursache, 0)])
                self.assertEqual(self.letzter("backlog.zurueckgeben")["daten"]["ursache"], ursache)


@unittest.skipIf(not MODELL.exists(), "model/ fehlt")
class EchteRollenprofile(FirmaTest):
    """S-660 (E7-b1), Teilaussage e (Lehre aus Notfallpatch 0.18.3-2): je Rolle, die laut Daten zurückgeben darf, eine Story über den MCP-Server als eigenen
    Prozess, mit dem echten Modell aus model/ (Agenten, Blueprints, Teams) und dem Werkzeugprofil aus profile.py. Wer darf, steht in `backlog.zurueckgeben`:
    Claim-Inhaber (T-UT), T-AM und T-PO des Teams (Teamdaten) und die Prüfzelle (Kettenglied K5). Rolle ist der Blueprint in dieser Beziehung."""

    @staticmethod
    def rollen(m):
        """{(Beziehung, Blueprint): (Agent, Team)}; je Rolle der erste Agent in der Reihenfolge der Daten. Team ist für die Prüfzelle A1."""
        aus = {}

        def dazu(beziehung, kennung, team):
            aus.setdefault((beziehung, m["agents"][kennung]["blueprint"].split("@")[0]), (kennung, team))

        for team, daten in sorted(m["teams"].items()):
            for kennung in daten["umsetzung"]:
                dazu("claim_inhaber", kennung, team)
            dazu("t_am", daten["teamcoach_agent"], team)
            dazu("t_po", daten["po_agent"], team)
        for kennung, daten in sorted(m["agents"].items()):
            if kern.ist_pruefzelle(daten):
                dazu("pruefzelle", kennung, "A1")
        return aus

    def story_fuer(self, vorlage, nummer, team, claim):
        """Eine Kopie der gezogenen Story im Team der Rolle, mit Claim von `claim`."""
        kennung = f"S-{9000 + nummer}"
        with kern.transaktion() as db:
            zeile = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (vorlage,)).fetchone())
            zeile.update(id=kennung, team=team, claim_agent=claim, status="gezogen")
            db.execute(f"INSERT INTO eintraege ({', '.join(zeile)}) VALUES ({', '.join('?' * len(zeile))})", list(zeile.values()))
        return kennung

    def test_e_je_rolle_eine_rueckgabe_mit_echtem_profil(self):
        vorlage, _ = self.story_gezogen()  # angelegt im kleinen Modell, zurückgegeben im echten
        kern.modell_pfad().write_text(json.dumps(kompilieren(), ensure_ascii=False, default=str), encoding="utf-8")
        m = kern.modell()
        rollen = self.rollen(m)
        self.assertEqual({b for b, _ in rollen}, {"claim_inhaber", "t_am", "t_po", "pruefzelle"})
        profile_der_rollen = {kern.profil_von(kern.agent(a, m), m) for a, _ in rollen.values()}
        for erwartet in ("umsetzung_code", "umsetzung_text", "pruefung_team", "fuehrung", "pruefung_aussen"):
            self.assertIn(erwartet, profile_der_rollen)
        werte = ("infrastruktur", "kriterium", "bau", "umfang")
        for nummer, ((beziehung, blueprint), (agent, team)) in enumerate(sorted(rollen.items())):
            with self.subTest(beziehung=beziehung, blueprint=blueprint, agent=agent):
                daten = kern.agent(agent, m)
                profil = kern.profil_von(daten, m)
                self.assertTrue(profile.werkzeug_im_profil(profil, "mcp__backlog__zurueckgeben"), profil)
                self.assertIn("mcp__backlog", profile.agentendatei(daten, kern.blueprint_von(daten, m), m).split("\n---", 1)[0])
                claim = agent if beziehung == "claim_inhaber" else m["teams"][team]["umsetzung"][0]
                story = self.story_fuer(vorlage, nummer, team, claim)
                sitzung = Sitzung("backlog", {**os.environ, "COASE_AGENT": agent})
                try:
                    angebot = {w["name"]: w for w in sitzung.anfrage("tools/list")["result"]["tools"]}
                    self.assertIn("ursache", angebot["zurueckgeben"]["inputSchema"]["properties"])
                    ohne = sitzung.anfrage("tools/call", {"name": "zurueckgeben", "arguments": {"eintrag_id": story, "grund": "E2E"}})["result"]
                    self.assertTrue(ohne["content"][0]["text"].startswith("REFUSED pflichtfeld_leer:ursache"), ohne)
                    ursache = werte[nummer % len(werte)]
                    mit = sitzung.anfrage("tools/call", {"name": "zurueckgeben", "arguments": {"eintrag_id": story, "grund": "E2E", "ursache": ursache}})["result"]
                    self.assertFalse(mit["isError"], mit)
                    gelesen = sitzung.anfrage("tools/call", {"name": "lesen", "arguments": {"eintrag_id": story}})["result"]
                    # O187: der Verlauf (rueckgaben) kommt nur auf Anfrage
                    verlauf = sitzung.anfrage("tools/call", {"name": "lesen", "arguments": {"eintrag_id": story, "abschnitt": "rueckgaben"}})["result"]
                finally:
                    sitzung.schliessen()
                eintrag = json.loads(gelesen["content"][0]["text"].split("\n", 1)[1])
                self.assertEqual(eintrag["status"], "zurueck")
                eintrag["rueckgaben"] = json.loads(verlauf["content"][0]["text"].split("\n", 1)[1])["eintraege"]
                self.assertEqual([(z["von"], z["ursache"]) for z in eintrag["rueckgaben"]], [(agent, ursache)])


if __name__ == "__main__":
    unittest.main()
