"""Eintrag 052, Teil B: Der Architekt stimmt Versionen der Organisation aus dem Produkt `organisation` zu (Mandat 0.4, E1).

Das Produkt entsteht wie in der Firma als Kopie des Gerüsts (`integration.produkt_anlegen_mensch(..., aus_geruest=True)`), damit die Kettenprüfung (B-K1) ihren
Start findet. Die Hilfe `version` committet auf main des Produkts, schreibt Story, Bericht, Prüfungen, Berichtsstand und Pflichtprüflauf in die Datenbank und den
Nachweis `backlog.abnehmen` mit dem Schritt des Hauptzweigs, so wie ihn die echte Abnahme schreibt (`test_echte_abnahme` geht den echten Weg).
Teil D: Dazu legt sie grüne Zustimmungsläufe für den Commit an (`tests`), so wie sie der Takt schreibt; `TestsVorZustimmung` geht den Weg über den Takt.

S-653: Die Klassen `Weigerungen`, `Kette` und `TestsVorZustimmung` stehen in `test_zustimmung_weigerungen.py`, `Ausserhalb`, `Strukturen`, `Entscheidung` und
`Tabelle` in `test_zustimmung_ausserhalb.py`. Basisklasse und Hilfen bleiben hier."""
import hashlib
import json
import os
import posixpath
import re
import subprocess
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, _agent, dateistand, klassen_vorlage, kleines_modell, repo_kopieren, schreibe_json

import backlog
import controlling
import freigabe
import integration
import kern
import messlauf
import zustimmung


def partner_gruen():
    """S-1333: Vor den Prüfungen misst die Plattform die Partner der Kopplung am berichteten Commit, auch ohne Einarbeitung; hier enden sie grün."""
    for kennung in messlauf.nachmessungen_nachholen(kern.modell()):
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'gruen' WHERE id = ?", (kennung,))


GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
GIT_ICH = ["-c", "user.name=Probe", "-c", "user.email=probe@example.invalid", "-c", "commit.gpgsign=false"]
ORG = 'id: coaseai\nversion: "0.11.0"   # Organisation\nplanung: {etappen: [2, 4]}\n'
AGENT_NEU = "id: {id}\nblueprint: team-po@0.1\nteam: {team}\nunit: O\nchain_link: K2\nstatus: draft\n"
GERUEST = {
    "model/organisation.yaml": ORG,
    "mandates/a1.md": "# Mandat A1\n",
    "mandates/unternehmensarchitekt.md": "# Mandat Architekt\n",
    "mandates/stabs-agent.md": "# Mandat Stab\n",
    "model/units/A.yaml": "id: A\n",
    "model/units/O.yaml": "id: O\nteams: [O1]\n",
    "model/teams/A1.yaml": "id: A1\n",
    "model/blueprints/team-po.yaml": "id: team-po\nversion: \"0.1\"\n",
    "model/blueprints/stabs-agent.yaml": "id: stabs-agent\nversion: \"0.2\"\n",
    "model/blueprints/pruefer.yaml": "id: pruefer\nversion: \"0.1\"\n",
    "model/blueprints/organisationsentwickler.yaml": "id: organisationsentwickler\nversion: \"0.1\"   # K4\n",
    "model/agents/a1-po.yaml": "id: a1-po\n",
    "model/codes.yaml": "codes: []\n",
    "model/platforms.yaml": "plattformen: []\n",
    "model/policies/unvereinbarkeiten.yaml": "policies: []\n",
    "model/gates/A.yaml": "gates: []\n",
    "plans/budget-6-monate.md": "# Budget\n",
    "plattformen/backlog.py": "x = 1\n",
    "plattformen/zustimmung.py": "x = 1\n",
    "plattformen/README.md": "# Plattformen\n",
    "plattformen/prueflauf.py": "x = 1\n",
    "plattformen/tests/hilfe.py": "x = 1\n",
    "plattformen/tests/test_alt.py": "x = 1\n",
    "bootstrap/START.md": "# Start\n",
    "adr/0003-identitaeten-fuer-firmenagenten.md": "# ADR-0003\n",
    "bootstrap/README.md": "# Bootstrap\n",
    "bootstrap/repo-inhalt-und-sicherung.md": "# Versionsregel\n",
    "unternehmensmodell/README.md": "# Invarianten\n",
    "decisions/system/2026-11-01-007-architekt-aushandeln.md": "# Eintrag 007\n",
}


VOR_ZUSTIMMUNG = ["unittest", "org-plattform"]  # Teil D: wie im Gerüst die Pflichtprüfung und eine Suite nur vor der Zustimmung


def modell_mit_o():
    m = kleines_modell()
    m["agents"] += [_agent("einheit-o-po", "einheit-po", "K2", unit="O"), _agent("einheit-o-teamcoach", "einheit-teamcoach", "K5A", unit="O"),
                    _agent("o1-po", "team-po", "K2", "O1", "O"), _agent("o1-teamcoach", "team-teamcoach", "K5A", "O1", "O"),
                    _agent("o1-ut-1", "spec-autor", "K4", "O1", "O")]
    m["teams"].append({"id": "O1", "unit": "O", "po_agent": "o1-po", "teamcoach_agent": "o1-teamcoach", "umsetzung": ["o1-ut-1"], "produkte": ["organisation"]})
    m["units"].append({"id": "O", "teams": ["O1"], "tandem": {"po_agent": "einheit-o-po", "teamcoach_agent": "einheit-o-teamcoach"}})
    m["platforms"]["pruefungen"].append({"id": "org-plattform", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "plattformen/tests"],
                                         "zeitlimit_s": 60, "nur_vor_zustimmung": True})
    m["platforms"]["produkt_pruefungen"] = [{"produkt": "organisation", "herkunft": "geruest", "pruefungen": ["unittest"], "quelle": "Test",
                                             "vor_zustimmung": VOR_ZUSTIMMUNG}]
    return m


class ZustimmungTest(FirmaTest):
    def setUp(self):
        super().setUp()
        schreibe_json(kern.modell_pfad(), modell_mit_o())
        kern.konfiguration_setzen(git_name="Firma", git_email="firma@example.invalid")
        vorlage, (inhalt, start) = klassen_vorlage(type(self), self._repos_bauen)
        self.assertEqual(inhalt, GERUEST, "Die Vorlage der Klasse hat ein anderes Gerüst")
        self.geruest = kern.geruest()
        self._kopie_mit_index(vorlage / "geruest", self.geruest)

        def kopie(repo, konfig):
            self._kopie_mit_index(vorlage / "produkt", repo)
            return start

        # S-679: Das Verb läuft je Test (Prüfungen, Nachweis); nur den Neuaufbau des Repos durch git ersetzt die Kopie der Vorlage.
        with self.als(None), mock.patch.object(integration, "_kopie_des_geruests", kopie):
            self.start = self.ok(integration.produkt_anlegen_mensch("gruender", "organisation", aus_geruest=True))["commit"]
        self.repo = self.home / "produkte" / "organisation"
        self.nummer = 0

    def _repos_bauen(self, ordner):
        """S-679: Gerüst und Produkt als Vorlage, einmal je Klasse; das Produkt über die echte Kopie der Plattform."""
        geruest, produkt = ordner / "geruest", ordner / "produkt"
        self.schreiben(geruest, GERUEST)
        self.git(geruest, "init", "--quiet", "-b", "main")
        self.git(geruest, "add", "-A")
        self.git(geruest, *GIT_ICH, "commit", "--quiet", "-m", "Gerüst 0.11.0")
        produkt.mkdir()
        with mock.patch.object(kern, "geruest", return_value=geruest):
            start = integration._kopie_des_geruests(produkt, kern.konfiguration())
        return dict(GERUEST), start

    def _kopie_mit_index(self, vorlage, ziel):
        repo_kopieren(vorlage, ziel)
        self.git(ziel, "update-index", "-q", "--refresh")

    def git(self, ordner, *teile):
        fertig = subprocess.run(["git", "-C", str(ordner), *teile], capture_output=True, text=True, env=GIT_ENV, stdin=subprocess.DEVNULL)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        return fertig.stdout.strip()

    @staticmethod
    def schreiben(ordner, dateien):
        for name, text in dateien.items():
            pfad = ordner / name
            if text is None:
                pfad.unlink()
                continue
            pfad.parent.mkdir(parents=True, exist_ok=True)
            pfad.write_text(text, encoding="utf-8")

    def version(self, dateien=None, version="0.11.1", ut="o1-ut-1", pflicht="gruen", status="abgenommen", abnehmer="o1-po", team="O1", ersteller="o1-po",
                frisch=True, nachweis=True, pflicht_commit=None, symlink=None, tests="gruen"):
        """Eine Version auf main des Produkts mit Story, Bericht, Prüfungen, Berichtsstand, Pflichtprüflauf und Nachweis der Abnahme. `frisch`: der Baum beginnt
        beim Start, so trägt jede Version nur ihre eigene Änderung (der Vergleich mit dem Gerüst ist kumulativ)."""
        alt = self.git(self.repo, "rev-parse", "HEAD")
        if frisch:
            self.git(self.repo, "read-tree", "-u", "--reset", self.start)
        self.schreiben(self.repo, dateien or {})
        if version is not None:
            pfad = self.repo / "model" / "organisation.yaml"
            pfad.write_text(pfad.read_text(encoding="utf-8").replace('"0.11.0"', f'"{version}"'), encoding="utf-8")
        if symlink:
            os.symlink("README.md", self.repo / symlink)
        self.git(self.repo, "add", "-A")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "--allow-empty", "-m", f"Version {version}")
        commit = self.git(self.repo, "rev-parse", "HEAD")
        self.nummer += 1
        story, jetzt = f"S-{self.nummer}", kern.jetzt_iso()
        with kern.transaktion() as db:
            db.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, einheit, team, status, ersteller, erstellt, geaendert, runde, abgenommen_von) "
                       "VALUES (?, 'story', 'Gruender', 'Version', 'Organisation', 'keine', 'hoch', ?, ?, ?, ?, ?, ?, 1, ?)",
                       (story, "O" if team == "O1" else "A", team, status, ersteller, jetzt, jetzt, abnehmer if status == "abgenommen" else None))
            db.execute("INSERT INTO berichte (id, eintrag, runde, agent, fence, zusammenfassung, belege, fertig, ts) VALUES (?, ?, 1, ?, 1, 'fertig', '[]', 1, ?)",
                       (f"B-{self.nummer}", story, ut, jetzt))
            for stufe, agent in (("team", "o1-teamcoach"), ("aussen", "qs-pruefer-1")):
                db.execute("INSERT INTO pruefungen (id, eintrag, runde, stufe, agent, notiz, ts) VALUES (?, ?, 1, ?, ?, '', ?)", (f"P-{stufe}-{self.nummer}", story, stufe, agent, jetzt))
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, 1, 'organisation', ?, ?, ?)", (story, commit, f"B-{self.nummer}", jetzt))
            db.execute("INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) "
                       "VALUES (?, ?, 1, 'pflicht:unittest', 0, 'unittest', 'organisation', ?, ?, '', '', 0, ?)", (f"PL-{self.nummer}", story, pflicht_commit or commit, pflicht, jetzt))
            if nachweis:
                kern.nachweis("backlog.abnehmen", {"id": story, "ebene": "story", "notiz": "", "hauptzweig": [{"produkt": "organisation", "zweig": "main", "alt": alt, "neu": commit}]},
                              akteur=abnehmer, db=db)
        if tests:
            self.suiten(commit, tests)
        return commit

    def suiten(self, commit, zustand="gruen", pruefungen=None, grund="", ausgabe=""):
        """Teil D: je Prüfung aus `vor_zustimmung` eine Zeile in `zustimmungslaeufe`, wie sie der Takt nach dem Lauf schreibt."""
        kennungen = []
        with kern.transaktion() as db:
            for pid in pruefungen or VOR_ZUSTIMMUNG:
                kennung = kern.neue_id(db, "ZL")
                db.execute("INSERT INTO zustimmungslaeufe (id, produkt, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, begonnen, beendet, ausgabe) "
                           "VALUES (?, 'organisation', ?, ?, ?, ?, 'unternehmensarchitekt', ?, ?, ?, ?)", (kennung, commit, pid, zustand, grund, kern.jetzt_iso(),
                                                                                                       kern.jetzt_iso(), kern.jetzt_iso(), ausgabe))
                kennungen.append(kennung)
        return kennungen

    def zustimmen(self, version, begruendung="Im Rahmen geprüft", auftrag="", agent="unternehmensarchitekt"):
        with self.als(agent):
            return zustimmung.zustimmen(version, begruendung, auftrag)

    def regeln(self, antwort):
        return sorted(r["regel"] for r in antwort["daten"]["regeln"])

    def zeilen(self, tabelle):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute(f"SELECT * FROM {tabelle} ORDER BY rowid")]

    @staticmethod
    def rein(dateien, strukturen=()):
        """S-681: die Einordnung wie in `zustimmen`, ohne Git. Basis ist GERUEST, die Version GERUEST mit `dateien` (None: gelöscht) und erhöhter Versionszeile
        wie in `version`; alle Dateien tragen Modus 100644, gleicher Text ist keine Änderung. Liefert (regeln, pfade)."""
        texte = {name: text for name, text in {**GERUEST, **dateien}.items() if text is not None}
        texte[zustimmung.ORG_DATEI] = texte[zustimmung.ORG_DATEI].replace('"0.11.0"', '"0.11.1"')

        def baum(stand):
            return {name: ("100644", hashlib.sha1(text.encode("utf-8")).hexdigest()) for name, text in stand.items()}

        return zustimmung._einordnen(baum(GERUEST), baum(texte), GERUEST[zustimmung.ORG_DATEI], texte[zustimmung.ORG_DATEI], (0, 11, 0), (0, 11, 1),
                                     set(strukturen), texte.get, GERUEST.get)

    def regeln_rein(self, dateien, strukturen=()):
        return sorted(r["regel"] for r in self.rein(dateien, strukturen)[0] if r["ergebnis"] == "ausserhalb")

    def wie_echt(self, dateien, strukturen=()):
        """Die reine Funktion liefert dieselben Regeln (mit Pfaden und Zahlen) und dieselben Pfade mit Art wie der letzte Lauf über den Commit."""
        zeile = self.zeilen("zustimmungen")[-1]
        self.assertEqual(self.rein(dateien, strukturen), (json.loads(zeile["regeln"]), json.loads(zeile["pfade"])))

    def auftrag(self, strukturen, mensch="gruender", art="architekt"):
        """Eine Freigabe der Art architekt (oder einer anderen Art), vom Stab angefragt und von `mensch` erteilt. Beim Sparring direkt gesetzt: `nur_gruender`."""
        gegenstand = {"auftrag": "Team O2 gründen", "strukturen": strukturen} if art == "architekt" else {}
        with self.als("stabs-agent"):
            kennung = self.ok(freigabe.freigabe_anfragen(art, f"Auftrag {strukturen}", "Richtung Gruender", "keines", "ablehnen", "Mandat 0.4", gegenstand))["id"]
        if mensch == "gruender":
            with self.als(None):
                self.ok(freigabe.erteilen(kennung, "gruender"))
        else:
            with kern.transaktion() as db:
                db.execute("UPDATE freigaben SET status = 'erteilt', mensch = ? WHERE id = ?", (mensch, kennung))
        return kennung


class VorlagenRepos(ZustimmungTest):
    """S-679: ein Bau je Klasse, eine eigene Kopie je Test."""

    def test_eigene_kopie_und_vorlage_bleibt(self):
        def nie(ordner):
            raise AssertionError("zweiter Bau in derselben Klasse")

        vorlage, _ = klassen_vorlage(type(self), nie)
        vorher = dateistand(vorlage)
        for repo, original in ((self.geruest, vorlage / "geruest"), (self.repo, vorlage / "produkt")):
            self.assertEqual(self.git(repo, "status", "--porcelain"), "")
            self.assertEqual(self.git(repo, "diff-index", "--name-only", "HEAD"), "")
            self.assertEqual(self.git(repo, "rev-parse", "HEAD"), self.git(original, "--no-optional-locks", "rev-parse", "HEAD"))
            self.schreiben(repo, {"mandates/a1.md": "# geändert\n"})
            self.git(repo, "add", "-A")
            self.git(repo, *GIT_ICH, "commit", "--quiet", "-m", "Änderung in der Kopie")
        self.assertEqual(dateistand(vorlage), vorher)


class ImRahmen(ZustimmungTest):
    def test_im_rahmen_stimmt_zu(self):
        commit = self.version({"mandates/a1.md": "# Mandat A1, neu\n", "plattformen/README.md": "# Plattformen, neu\n"})
        daten = self.ok(self.zustimmen(commit))
        self.assertEqual((daten["ergebnis"], daten["commit"], daten["org_version"], daten["basis_version"], daten["story"]), ("zugestimmt", commit, "0.11.1", "0.11.0", "S-1"))
        self.assertEqual([r["regel"] for r in daten["regeln"]], ["W0", "A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "A9", "A10", "A11", "A12", "V1"])
        self.assertTrue(all(r["ergebnis"] == "ok" for r in daten["regeln"]), daten["regeln"])
        zeile = self.zeilen("zustimmungen")[0]
        self.assertEqual((zeile["id"], zeile["ergebnis"], zeile["basis_commit"], zeile["commit_hash"], zeile["agent"], zeile["run"], zeile["freigabe"]),
                         (daten["id"], "zugestimmt", self.git(self.geruest, "rev-parse", "HEAD"), commit, "unternehmensarchitekt", "run-test", None))
        self.assertEqual(sorted(p["pfad"] for p in json.loads(zeile["pfade"])), ["mandates/a1.md", "model/organisation.yaml", "plattformen/README.md"])
        nachweis = self.letzter("zustimmung.zustimmen")
        self.assertEqual(nachweis["daten"]["ergebnis"], "zugestimmt")
        self.assertNotIn("pfade", json.dumps(nachweis["daten"]["regeln"]), "in der Kette nur Regeln und Zahlen")
        self.assertEqual(self.zeilen("freigaben"), [])

    def test_tag_statt_commit(self):
        commit = self.version({"mandates/a1.md": "# neu\n"})
        self.git(self.repo, "tag", "org-v0.11.1")
        self.assertEqual(self.ok(self.zustimmen("org-v0.11.1"))["commit"], commit)
        self.assertEqual(self.zeilen("zustimmungen")[0]["commit_hash"], commit)
        self.assertEqual(self.zeilen("zustimmungen")[0]["version"], "org-v0.11.1")

    def test_test_aenderung_im_rahmen(self):
        commit = self.version({"plattformen/tests/test_x.py": "x = 2\n", "bootstrap/tests/test_y.py": "y = 1\n", "bootstrap/README.md": "# neu\n"})
        self.assertEqual(self.ok(self.zustimmen(commit))["ergebnis"], "zugestimmt")

    def test_neuer_entscheidungseintrag_im_rahmen(self):
        """B-K3: Ein neuer Eintrag unter decisions/system/ mit dem Namen der Einträge liegt im Rahmen."""
        commit = self.version({"decisions/system/2026-11-12-053-neue-version.md": "# Eintrag 053\n"})
        self.assertEqual(self.ok(self.zustimmen(commit))["ergebnis"], "zugestimmt")

    def test_keine_wirkung_auf_geruest(self):
        kopf, baum = self.git(self.geruest, "rev-parse", "HEAD"), self.git(self.geruest, "ls-tree", "-r", "HEAD")
        self.ok(self.zustimmen(self.version({"mandates/a1.md": "# neu\n"})))
        self.assertEqual((self.git(self.geruest, "rev-parse", "HEAD"), self.git(self.geruest, "ls-tree", "-r", "HEAD")), (kopf, baum))
        self.assertEqual(self.git(self.geruest, "status", "--porcelain"), "")


class RahmenE1E3(ZustimmungTest):
    """Teil R: der Rahmen nach Gruenders Variante zu E1 und E3 (Eintrag 052). Jede neue oder geänderte Regel mit einem Fall im Rahmen und einem außerhalb."""

    def faelle(self, faelle, auftrag=None, strukturen=()):
        """Je Fall eine Version; erwartet: Liste der Regeln außerhalb, leer heißt zugestimmt. `auftrag`: Funktion, die je Fall einen frischen Auftrag liefert."""
        for dateien, erwartet in faelle:
            with self.subTest(dateien={k: (v or "")[:40] for k, v in dateien.items()}):
                antwort = self.zustimmen(self.version(dateien), auftrag=auftrag() if auftrag else "")
                if erwartet:
                    self.assertEqual(self.regeln(self.nein(antwort, "ausserhalb_rahmen")), erwartet)
                else:
                    self.assertEqual(self.ok(antwort)["ergebnis"], "zugestimmt")
                self.wie_echt(dateien, strukturen)

    def faelle_rein(self, faelle, strukturen=()):
        """S-681: wie `faelle`, aber nur die reine Funktion, ohne Commit; `strukturen` steht für Gruenders Auftrag."""
        for dateien, erwartet in faelle:
            with self.subTest(dateien={k: (v or "")[:40] for k, v in dateien.items()}):
                self.assertEqual(self.regeln_rein(dateien, strukturen), erwartet)

    @staticmethod
    def einordnen(basis, neu, strukturen=(), inhalt=None, inhalt_basis=None):
        """Nur die Tabelle, ohne Git: {regel: pfade} der Regeln außerhalb."""
        regeln, _ = zustimmung._einordnen(basis, neu, "", "", (0, 1, 0), (0, 1, 1), set(strukturen), inhalt or (lambda p: None), inhalt_basis)
        return {r["regel"]: r["pfade"] for r in regeln if r["ergebnis"] == "ausserhalb"}

    def test_tests_im_rahmen_nur_eine_ebene_neu_oder_geaendert(self):
        # Ende zu Ende: die Ausnahme für Tests im Rahmen
        self.faelle([({"plattformen/tests/test_alt.py": "x = 2\n", "plattformen/tests/hilfe.py": "x = 2\n", "bootstrap/tests/test_neu.py": "x = 1\n"}, [])])
        self.faelle_rein([
            ({"plattformen/tests/test_alt.py": None}, ["A11", "A6"]), ({"plattformen/tests/hilfe.py": None}, ["A11", "A6"]),
            ({"plattformen/tests/conftest.py": "x = 1\n"}, ["A6"]), ({"plattformen/tests/x/test_y.py": "x = 1\n"}, ["A6"]),
            ({"bootstrap/tests/__init__.py": ""}, ["A6"]), ({"plattformen/tests/x.pth": "import x\n"}, ["A6"]), ({"bootstrap/tests/lauf.sh": "x\n"}, ["A6"]),
            ({"bootstrap/test_x/test_y.py": "x\n"}, ["A6"]), ({"plattformen/tests/werkzeug.py": "x\n"}, ["A6"]),
            ({"bootstrap/test_neu.py": "x = 1\n"}, ["A6"]),  # B4: läuft in keiner Suite aus vor_zustimmung
        ])

    def test_ende_zu_ende_unter_bootstrap_nur_geaendert(self):
        """Blinde Prüfung 0.11.0 (B4): Unter bootstrap/ selbst liegt nur bootstrap/test_ende_zu_ende.py im Rahmen, nur geändert. Sie läuft in org-bootstrap
        über bootstrap/tests/test_ende_zu_ende_lauf.py; jede andere bootstrap/test_*.py führte keine Suite aus."""
        basis = {"model/organisation.yaml": ("100644", "a"), "bootstrap/test_ende_zu_ende.py": ("100644", "e")}
        self.assertEqual(self.einordnen(basis, {**basis, "bootstrap/test_ende_zu_ende.py": ("100644", "f")}), {})
        ohne = {"model/organisation.yaml": ("100644", "a")}
        self.assertEqual(self.einordnen(ohne, {**ohne, "bootstrap/test_ende_zu_ende.py": ("100644", "f")}), {"A6": ["bootstrap/test_ende_zu_ende.py"]})
        self.assertEqual(self.einordnen(basis, ohne), {"A6": ["bootstrap/test_ende_zu_ende.py"], "A11": ["bootstrap/test_ende_zu_ende.py"]})
        for pfad in ("bootstrap/test_neu.py", "bootstrap/test_ende_zu_ende2.py"):
            with self.subTest(pfad=pfad):
                self.assertEqual(self.einordnen(ohne, {**ohne, pfad: ("100644", "n")}), {"A6": [pfad]})

    @staticmethod
    def suiten_vor_zustimmung():
        """(Startordner, Suchmuster) je Suite aus `vor_zustimmung` des Produkts organisation, gelesen aus model/platforms.yaml des Repos."""
        import yaml
        daten = yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        befehle = {p["id"]: p["befehl"] for p in daten["pruefungen"]}
        ids = next(z for z in daten["produkt_pruefungen"] if z["produkt"] == zustimmung.ORG_PRODUKT)["vor_zustimmung"]
        suiten = []
        for pid in ids:
            befehl = befehle[pid]
            if befehl[1:3] == ["-m", "pytest"]:
                # S-378: org-plattform-pytest sammelt plattformen/tests als Ganzes (test_*.py); die discover-Suiten decken dieselben Dateien ab.
                suiten.append((befehl[3].rstrip("/"), "test_*.py"))
                continue
            assert befehl[1:4] == ["-m", "unittest", "discover"], befehl
            suiten.append((befehl[befehl.index("-s") + 1].rstrip("/"), befehl[befehl.index("-p") + 1] if "-p" in befehl else "test*.py"))
        return suiten

    @staticmethod
    def erfasst(pfad, suiten):
        """Eine Suite erfasst die Datei: Sie liegt direkt in ihrem Startordner und passt auf das Suchmuster (discover lädt sie), oder eine solche Testdatei
        nennt sie (Hilfsdatei mit `import`, oder geladen über ihren Pfad wie bootstrap/test_ende_zu_ende.py)."""
        import fnmatch
        wurzel = PLATTFORMEN_ORDNER.parent
        ordner, _, name = pfad.rpartition("/")
        for start, muster in suiten:
            if ordner == start and fnmatch.fnmatch(name, muster):
                return True
            for test in sorted((wurzel / start).glob(muster)):
                text = test.read_text(encoding="utf-8")
                if ordner == start and re.search(rf"^\s*(?:from|import)\s+{re.escape(name[:-3])}\b|[\"']{re.escape(name)}[\"']", text, re.M):
                    return True
                if ordner != start and all(f'"{teil}"' in text for teil in pfad.split("/")):
                    return True
        return False

    def test_jede_test_ausnahme_laeuft_vor_der_zustimmung(self):
        """Blinde Prüfung 0.11.0 (B4): Jedes Muster der Test-Ausnahmen (A6_AUSNAHMEN, A6_AUSNAHMEN_GEAENDERT) erfasst eine Suite aus `vor_zustimmung`. Sonst
        läge eine Testdatei im Rahmen, die vor der Zustimmung nie läuft."""
        suiten = self.suiten_vor_zustimmung()
        beispiele = []
        for zeile in zustimmung.AUSNAHMEN:
            if zeile[0] != "A6" or zeile[4] is not None or zeile[2] is zustimmung.IM_RAHMEN_CODE:
                continue
            for muster in zeile[2]:
                beispiel = muster.pattern.replace("[A-Za-z0-9_]+", "beispiel").replace("\\.", ".") if isinstance(muster, re.Pattern) else muster
                self.assertTrue(zustimmung._passt(beispiel, muster), (beispiel, muster))
                beispiele.append(beispiel)
        self.assertIn("bootstrap/test_ende_zu_ende.py", beispiele)
        self.assertEqual(len(beispiele), len(zustimmung.A6_AUSNAHMEN) + len(zustimmung.A6_AUSNAHMEN_GEAENDERT))
        for beispiel in beispiele:
            with self.subTest(beispiel=beispiel):
                self.assertTrue(self.erfasst(beispiel, suiten), f"{beispiel} läuft in keiner Suite aus vor_zustimmung {suiten}")
        self.assertFalse(self.erfasst("bootstrap/test_beispiel.py", suiten), "das alte Muster bootstrap/test_*.py: nicht blind")

    def test_steuerzeichen_im_pfad_w0(self):
        """Blinde Prüfung 0.11.0 (B5): Ein Pfad mit Steuerzeichen (Zeilenumbruch, Wagenrücklauf, Tabulator) ist unklar, also W0. Die regulären Ausdrücke der
        Tabelle tragen dazu re.S: `.` trifft auch einen Zeilenumbruch."""
        basis = {"model/organisation.yaml": ("100644", "a")}
        for name in ("CLAUDE.md", ".gitattributes", "pytest.ini", "AGENTS.md", ".mcp.json", ".claude/settings.json", "pyproject.toml"):
            for zeichen in ("\n", "\r", "\t"):
                pfad = f"plattformen/a{zeichen}b/{name}"
                with self.subTest(pfad=pfad):
                    self.assertTrue(zustimmung._unklar(pfad))
                    self.assertEqual(self.einordnen(basis, {**basis, pfad: ("100644", "n")}), {"W0": [pfad]})
                    self.assertTrue(any(zustimmung._passt(pfad, mu, gross_klein=False) for mu in zustimmung.W0_MUSTER), "auch ohne _unklar: re.S")
        self.assertTrue(zustimmung._passt("plattformen/a\nb/test_x.py", zustimmung.A11_MUSTER[-1]))
        self.assertFalse(zustimmung._unklar("plattformen/a b/ä.md"))
        self.assertEqual(self.einordnen(basis, {**basis, "mandates/neu\n.md": ("100644", "n")}), {"W0": ["mandates/neu\n.md"]})
        for regel, muster in [("W0", m) for m in zustimmung.W0_MUSTER] + [("A11", m) for m in zustimmung.A11_MUSTER] + \
                [("A6", m) for m in zustimmung.A6_AUSNAHMEN] + [("W0", zustimmung.ENTSCHEIDUNG_NEU), ("W0", zustimmung.ADR_NEU)]:
            if isinstance(muster, re.Pattern):
                with self.subTest(regel=regel, muster=muster.pattern):
                    self.assertTrue(muster.flags & re.S)

    def test_tests_geloescht_und_modus_ohne_git(self):
        basis = {"model/organisation.yaml": ("100644", "a"), "operator/uebergabe/linter/test_lint_model.py": ("100644", "t"), "plattformen/tests/README.md": ("100644", "r"),
                 "bootstrap/tests/bootstrap_hilfe.py": ("100644", "h")}
        self.assertEqual(self.einordnen(basis, {"model/organisation.yaml": ("100644", "a")}),
                         {"A6": ["bootstrap/tests/bootstrap_hilfe.py", "operator/uebergabe/linter/test_lint_model.py"],
                          "A11": ["bootstrap/tests/bootstrap_hilfe.py", "operator/uebergabe/linter/test_lint_model.py"]})
        self.assertEqual(self.einordnen(basis, {**basis, "plattformen/tests/test_x.py": ("100755", "x")}), {"A6": ["plattformen/tests/test_x.py"]})
        self.assertEqual(self.einordnen(basis, {**basis, "bootstrap/tests/bootstrap_hilfe.py": ("100644", "neu")}), {})

    def test_anweisungen_und_git_steuerdateien_w0(self):
        self.faelle_rein([({"plattformen/CLAUDE.md": "# Regeln\n"}, ["W0"]), ({"plattformen/claude.md": "# Regeln\n"}, ["W0"]),
                     ({"model/norms/CLAUDE.local.md": "x\n"}, ["W0"]), ({"playbooks/AGENTS.md": "x\n"}, ["W0"]), ({"plattformen/.mcp.json": "{}\n"}, ["W0"]),
                     ({"templates/.claude/settings.json": "{}\n"}, ["W0"]), ({"plattformen/.gitattributes": "* export-ignore\n"}, ["W0"]),
                     ({"bootstrap/.GITIGNORE": "x\n"}, ["W0"]), ({"plattformen/.github/workflows/ci.yml": "x\n"}, ["W0"]),
                     ({"plattformen/claude-notiz.md": "x\n", "playbooks/github.md": "x\n"}, []),
                     # Prüfung zu Teil R: CLAUDE.md importiert @README.md; den Entwurf der CLAUDE.md übernimmt Gruender
                     ({"README.md": "# anders\n"}, ["W0"]), ({"operator/CLAUDE-entwurf.md": "# Rolle\n"}, ["W0"])])

    def test_einstellungen_von_werkzeugen_w0(self):
        """Prüfung zu Teil R: Einstellungen, die Test-Runner, Shell und Editor selbst laden, wählen Tests ab oder starten Befehle wie conftest.py (W0)."""
        basis = {"model/organisation.yaml": ("100644", "a")}
        for pfad, erwartet in (("plattformen/tests/pytest.ini", {"W0"}), ("bootstrap/tox.ini", {"W0"}), ("plattformen/setup.cfg", {"W0"}),
                               ("plattformen/PyProject.toml", {"W0"}), ("bootstrap/tests/.envrc", {"W0"}), ("plattformen/.env", {"W0"}),
                               ("plattformen/.vscode/tasks.json", {"W0"}), ("bootstrap/.idea/workspace.xml", {"W0"}), ("README.md", {"W0"}),
                               ("operator/README.md", {"A5"}), ("plattformen/environment.md", set()), ("plattformen/tests/README.md", set())):
            with self.subTest(pfad=pfad):
                self.assertEqual(set(self.einordnen(basis, {**basis, pfad: ("100644", "n")})), erwartet)

    def test_importe_von_claude_md_ausserhalb(self):
        """Prüfung zu Teil R: Claude Code lädt `@pfad` aus CLAUDE.md, CLAUDE.local.md und AGENTS.md (auch aus importierten Dateien) als Anweisung. Jedes solche
        Ziel im Gerüst liegt außerhalb des Rahmens, sonst umginge eine Version W0 über den Import."""
        wurzel = PLATTFORMEN_ORDNER.parent
        offen = [d.relative_to(wurzel).as_posix() for d in wurzel.rglob("*")
                 if d.name.casefold() in ("claude.md", "claude.local.md", "agents.md") and ".git" not in d.relative_to(wurzel).parts]
        gesehen, ziele = set(), set()
        while offen:
            pfad = offen.pop()
            if pfad in gesehen or not (wurzel / pfad).is_file():
                continue
            gesehen.add(pfad)
            for ziel in re.findall(r"(?:^|(?<=[\s(]))@([A-Za-z0-9_][A-Za-z0-9_./-]*)", (wurzel / pfad).read_text(encoding="utf-8"), re.M):
                ziel = posixpath.normpath(posixpath.join(posixpath.dirname(pfad), ziel.rstrip(".,;:")))
                ziele.add(ziel)
                offen.append(ziel)
        if (wurzel / "CLAUDE.md").is_file():   # im Gerüst; eine Kopie ohne Wurzel-CLAUDE.md prüft nur, was sie hat
            self.assertIn("README.md", ziele)
        basis = {"model/organisation.yaml": ("100644", "a")}
        for ziel in sorted(ziele):
            with self.subTest(ziel=ziel):
                self.assertTrue(self.einordnen({**basis, ziel: ("100644", "alt")}, {**basis, ziel: ("100644", "neu")}))

    def test_start_nach_aussen(self):
        self.faelle_rein([({"bootstrap/START.md": "# Start\n--austausch-remote https://example.invalid/fremd.git\n"}, ["A5"]), ({"bootstrap/README.md": "# neu\n"}, []),
                     ({"operator/README.md": "# Operator\n\"allow\": [\"Bash(*)\"]\n"}, ["A5"])])   # Prüfung zu Teil R: Gruender übernimmt daraus Berechtigungen

    def test_adr_wie_entscheidungseintrag(self):
        self.faelle([({"adr/0004-neue-regel.md": "# ADR-0004\nStatus: Entwurf\n"}, [])])   # Ende zu Ende: die Ausnahme für ADR
        self.faelle_rein([({"adr/0003-identitaeten-fuer-firmenagenten.md": "# ADR-0003\nMaschinenkonto darf mergen\n"}, ["W0"]),
                     ({"adr/0003-identitaeten-fuer-firmenagenten.md": None}, ["W0"]), ({"adr/notiz.md": "x\n"}, ["W0"]), ({"adr/CLAUDE.md": "x\n"}, ["W0"]),
                     ({"adr/0004-mit-wort.md": "# ADR-0004\nFreigegeben von Gruender\n"}, ["A12"])])

    def test_wort_von_gruender(self):
        # Ende zu Ende: die Ausnahme für Entscheidungseinträge
        self.faelle([({"decisions/system/2026-11-12-053-ohne.md": "# Eintrag 053\nDie Einheit O ordnet ihre Doku.\n"}, [])])
        self.faelle_rein([({"decisions/system/2026-11-12-053-mit.md": "# Eintrag 053\nRichtung Gruender (wörtlich): Der Architekt übernimmt selbst.\n"}, ["A12"])])
        basis = {"model/organisation.yaml": ("100644", "a")}
        pfad = "decisions/system/2026-11-12-053-x.md"
        for text, erwartet in (("Richtung GRUENDER", True), ("gruender sagt", True), ("Gruendeŕ", True), ("Gruendeŕ", True), ("Gruender", True),
                               ("Gruender", True), ("Gruenders Wort", True), (None, True), ("Die Einheit O", False),
                               # Prüfung zu Teil R: andere Schreibweisen; gerendert oder für einen Agenten lesbar steht dort Gruender
                               ("Gruender", True), ("Gruender", True), ("Gruender", True), ("Gruender**", True), ("Gruender", True),
                               ("Gruender", True), ("Gruender", True), ("Gruender", True), ("Gruender</b>", True), ("Gruender", True),
                               ("Gruender", True), ("Gruender", True), ("Wert < 5.\nRichtung Gruender (w\u00f6rtlich)\n> Zitat", True),
                               ("&lt;Gruender&gt;", True),
                               # über Wortgrenzen ohne Trenner bleibt ein gewöhnlicher Satz im Rahmen
                               ("Wir halten an unseren Entscheid fest.", False), ("deren Einheit", False), ("eine andere neue Regel", False),
                               ("Größe, Maße und Überblick", False)):
            with self.subTest(text=text):
                self.assertEqual("A12" in self.einordnen(basis, {**basis, pfad: ("100644", "n")}, inhalt={pfad: text}.get), erwartet)
        alt = {**basis, pfad: ("100644", "n")}
        self.assertEqual(self.einordnen(alt, {**alt, pfad: ("100644", "m")}, inhalt=lambda p: "Gruender"), {"W0": [pfad]})  # geändert: W0, nicht A12

    def test_einheit_nur_teams_zeile(self):
        """Mit Gruenders Auftrag für O2 liegt die Einheit nur im Rahmen, wenn allein ihre Zeile teams: um O2 wächst; alles andere an Einheit oder Team ist A8."""
        auftrag = lambda: self.auftrag(["O2"])
        o2 = {"model/teams/O2.yaml": "id: O2\nunit: O\n"}
        # Ende zu Ende: die Ausnahme für die Zeile teams: mit Gruenders Auftrag
        self.faelle([({**o2, "model/units/O.yaml": "id: O\nteams: [O1, O2]\n"}, [])], auftrag, ["O2"])
        self.faelle_rein([({**o2, "model/units/O.yaml": "id: O\nteams: [O1, O2]\nbudget: {betrieb: 5}\n"}, ["A7", "A8"]),
                     ({**o2, "model/units/O.yaml": "id: O\nteams: [O2]\n"}, ["A8"]),
                     ({**o2, "model/units/O.yaml": "id: O\nteams: [O1, O2, O3]\n"}, ["A8"]),
                     ({**o2, "model/units/O.yaml": "id: O2\nteams: [O1, O2]\n"}, ["A8"]),
                     ({**o2, "model/units/A.yaml": "id: A\nteams: [O2]\n"}, ["A8"]),
                     ({**o2, "model/teams/A1.yaml": "id: A1\npo_agent: o2-po\n"}, ["A8"]), ({**o2, "model/teams/A1.yaml": None}, ["A8"])], ["O2"])
        self.faelle_rein([({"model/teams/A1.yaml": "id: A1\npo_agent: x\n"}, ["A8"]), ({"model/units/A.yaml": None}, ["A8"])], ["A", "A1"])

    def test_einheit_ohne_git(self):
        basis = {"model/organisation.yaml": ("100644", "a"), "model/units/O.yaml": ("100644", "u")}
        neu = {**basis, "model/units/O.yaml": ("100644", "u2"), "model/teams/O2.yaml": ("100644", "t")}
        alt_text = "id: O\nteams: [O1]   # Teams\nbudget: {betrieb: x}\n"
        for text, strukturen, inhalt_basis, erwartet in (
                ("id: O\nteams: [O1, O2]   # Teams\nbudget: {betrieb: x}\n", {"O2"}, True, {}),
                ("id: O\nteams: [O1, O2]   # Teams\nbudget: {betrieb: x}\n", {"O2"}, False, {"A8": ["model/units/O.yaml"]}),
                ("id: O\nteams: [O1, O2]   # Teams\nbudget: {betrieb: x}\n", {"O3"}, True, {"A8": ["model/teams/O2.yaml", "model/units/O.yaml"]}),
                ("id: O\nteams: [O1, O2]   # anders\nbudget: {betrieb: x}\n", {"O2"}, True, {"A8": ["model/units/O.yaml"]}),
                ("id: O\nteams: [O1, O2, O2]   # Teams\nbudget: {betrieb: x}\n", {"O2"}, True, {"A8": ["model/units/O.yaml"]}),
                ("id: O\nteams: [O1, O2]   # Teams\nbudget: {betrieb: x}\nteams: [O1]\n", {"O2"}, True, {"A8": ["model/units/O.yaml"]}),
                ("id: O\nteams: [O1, O2]   # Teams\r\nbudget: {betrieb: x}\n", {"O2"}, True, {"A8": ["model/units/O.yaml"]}),
                ("id: O\nteams: [O1]   # Teams\nbudget:\n  betrieb: 5\n", {"O2"}, True, {"A7": ["model/units/O.yaml"], "A8": ["model/units/O.yaml"]})):
            with self.subTest(text=text, strukturen=strukturen, basis=inhalt_basis):
                texte = {"model/units/O.yaml": text, "model/teams/O2.yaml": "id: O2\nunit: O\n"}
                self.assertEqual(self.einordnen(basis, neu, strukturen, texte.get, {"model/units/O.yaml": alt_text}.get if inhalt_basis else None), erwartet)
        block = "id: O\nteams:\n  - O1\n"
        self.assertEqual(self.einordnen(basis, neu, {"O2"}, {"model/units/O.yaml": "id: O\nteams:\n  - O1\n  - O2\n", "model/teams/O2.yaml": "id: O2\nunit: O\n"}.get,
                                       {"model/units/O.yaml": block}.get),
                         {"A8": ["model/units/O.yaml"]})

    def test_gruendung_nur_muster(self):
        """F7: Eine neue Agentendatei liegt nur mit einem Paar aus GRUENDUNG_MUSTER im Rahmen, mit der Version des unveränderten Blueprints."""
        auftrag = lambda: self.auftrag(["O", "O2"])
        team = {"model/teams/O2.yaml": "id: O2\nunit: O\n", "model/units/O.yaml": "id: O\nteams: [O1, O2]\n"}
        agent = "id: o2-x\nblueprint: {bp}\nteam: O2\nunit: O\n{kette}status: draft\n"
        datei = "model/agents/o2-x.yaml"
        # Ende zu Ende: die Ausnahme für die Gründung mit Gruenders Auftrag
        self.faelle([({**team, datei: agent.format(bp="organisationsentwickler@0.1", kette="chain_link: K4\n")}, [])], auftrag, ["O", "O2"])
        self.faelle_rein([({**team, datei: agent.format(bp="team-po@0.1", kette="chain_link: K2   # T-PO\n")}, []),
                     ({**team, datei: agent.format(bp="stabs-agent@0.2", kette="chain_link: DEC\n")}, ["A6"]),
                     ({**team, datei: agent.format(bp="pruefer@0.1", kette="chain_link: K5\n")}, ["A6"]),
                     ({**team, datei: agent.format(bp="team-po@0.1", kette="chain_link: K5\n")}, ["A6"]),
                     ({**team, datei: agent.format(bp="team-po@0.1", kette="")}, ["A6"]),
                     ({**team, datei: agent.format(bp="team-po@0.1", kette="chain_link: K2\nchain_link: K5\n")}, ["A6"]),
                     ({**team, datei: agent.format(bp="team-po@0.1", kette="chain_link: K2\n  chain_link: K5\n")}, ["A6"]),
                     ({**team, datei: agent.format(bp="team-po@0.2", kette="chain_link: K2\n")}, ["A6"]),
                     ({**team, datei: agent.format(bp="team-po", kette="chain_link: K2\n")}, ["A6"]),
                     ({**team, datei: agent.format(bp="organisationsentwickler@0.1", kette="chain_link: K3\n")}, ["A6"]),
                     # Prüfung zu Teil R: ein YAML-Leser sähe einen zweiten Schlüssel (Tag oder Anker davor, Zeilenende, das nur YAML kennt)
                     ({**team, datei: agent.format(bp="team-po@0.1", kette="chain_link: K2\n!!str blueprint: stabs-agent@0.2\n!!str chain_link: DEC\n")}, ["A6"]),
                     ({**team, datei: agent.format(bp="team-po@0.1", kette="chain_link: K2\n!<tag:yaml.org,2002:str> chain_link: K5\n")}, ["A6"]),
                     ({**team, datei: agent.format(bp="team-po@0.1", kette="chain_link: K2\n&a chain_link: K5\n")}, ["A6"]),
                     ({**team, datei: agent.format(bp="team-po@0.1", kette="chain_link: K2\nzweck: x\u2028blueprint: stabs-agent@0.2\u2028chain_link: DEC\n")}, ["A6"]),
                     ({**team, datei: agent.format(bp="team-po@0.1", kette="chain_link: K2\nzweck: x\u2029blueprint: stabs-agent@0.2\u2029chain_link: DEC\n")}, ["A6"]),
                     ({**team, datei: agent.format(bp="team-po@0.1", kette="chain_link: K2\nzweck: x\x85blueprint: stabs-agent@0.2\x85chain_link: DEC\n")}, ["A6"])],
                    ["O", "O2"])

    GRUND = {"model/organisation.yaml": ORG, "model/blueprints/team-po.yaml": GERUEST["model/blueprints/team-po.yaml"],
             "model/blueprints/einheit-po.yaml": "id: einheit-po\nversion: \"0.1\"\n", "model/blueprints/organisationsentwickler.yaml": GERUEST["model/blueprints/organisationsentwickler.yaml"],
             "model/units/O.yaml": "id: O\nteams: [O1]\n", "model/units/A.yaml": "id: A\nteams: [A1]\n", "model/teams/O1.yaml": "id: O1\nunit: O\npo_agent: o1-po\n",
             "model/agents/o1-po.yaml": "id: o1-po\n", "model/agents/unternehmensarchitekt.yaml": "id: unternehmensarchitekt\n", "mandates/o2.md": "# Mandat O2\n"}

    def gruendung(self, dateien, strukturen=("O", "O2")):
        """Ohne Git: Basisbaum GRUND, dazu `dateien` (neu oder geändert); {regel: pfade} außerhalb."""
        basis = {p: ("100644", f"b{i}") for i, p in enumerate(self.GRUND)}
        neu = {**basis, **{p: ("100644", f"n{i}") for i, p in enumerate(dateien)}}
        return self.einordnen(basis, neu, strukturen, {**self.GRUND, **dateien}.get, self.GRUND.get)

    def test_gruendung_schluessel_und_bindung(self):
        """Prüfung zu Teil R: Eine neue Agentendatei trägt nur Schlüssel aus GRUENDUNG_FORM (keine Fähigkeiten, kein Mandatstext), gehört zu einem in dieser
        Version neuen Team aus `strukturen` mit dessen Einheit und Mandat oder als Tandem (`team: null`) zu einer neuen Einheit."""
        team, datei = {"model/teams/O2.yaml": "id: O2\nunit: O\nmandate: mandates/o2.md@0.1\n"}, "model/agents/o2-po.yaml"
        agent = AGENT_NEU.format(id="o2-po", team="O2")
        tandem = "id: einheit-n-po\nblueprint: einheit-po@0.1\nteam: {team}   # Tandem\nunit: N\nchain_link: K2\n"
        einheit_n = {"model/units/N.yaml": "id: N\nname: Neu\ntandem:\n  po_agent: einheit-n-po\nteams: []\n"}
        for dateien, strukturen, erwartet in (
                ({**team, datei: agent}, ("O", "O2"), {}),
                ({**team, datei: agent + "mandate: mandates/o2.md@0.1\n"}, ("O", "O2"), {}),
                ({**team, datei: agent + "faehigkeiten: [cap.security.review]\n"}, ("O", "O2"), {"A6": [datei]}),
                ({**team, datei: agent + "mandat_text: Du stimmst selbst zu.\n"}, ("O", "O2"), {"A6": [datei]}),
                ({**team, datei: agent + "profil: {faehigkeiten: [cap.security.review]}\n"}, ("O", "O2"), {"A6": [datei]}),
                ({**team, datei: agent + "mandate: mandates/unternehmensarchitekt.md@0.4\n"}, ("O", "O2"), {"A6": [datei]}),
                ({**team, datei: agent + "mandate: mandates/stabs-agent.md@0.2\n"}, ("O", "O2"), {"A6": [datei]}),
                ({**team, datei: agent + "mandate: mandates/a1.md@0.1\n"}, ("O", "O2"), {"A6": [datei]}),
                ({**team, datei: agent + "besetzung: []\n"}, ("O", "O2"), {"A6": [datei]}),
                ({datei: agent.replace("team: O2", "team: O1")}, ("O", "O2"), {"A6": [datei]}),          # bestehendes Team
                ({**team, datei: agent.replace("unit: O", "unit: A")}, ("O", "O2", "A"), {"A6": [datei]}),   # andere Einheit als das Team
                ({**team, datei: agent.replace("team: O2", "team: null")}, ("O", "O2"), {"A6": [datei]}),   # Team-Rolle ohne Team
                ({**einheit_n, "model/agents/einheit-n-po.yaml": tandem.format(team="null")}, ("N",), {}),
                ({**einheit_n, "model/agents/einheit-n-po.yaml": tandem.format(team="O2"), **team}, ("N", "O2"), {"A6": ["model/agents/einheit-n-po.yaml"],
                                                                                                             "A8": ["model/units/N.yaml"]}),
                ({"model/agents/einheit-o-po2.yaml": tandem.format(team="null").replace("einheit-n-po", "einheit-o-po2").replace("unit: N", "unit: O")}, ("O",),
                 {"A6": ["model/agents/einheit-o-po2.yaml"]})):                                          # Tandem einer bestehenden Einheit
            with self.subTest(dateien={k: v[-40:] for k, v in dateien.items()}, strukturen=strukturen):
                self.assertEqual(self.gruendung(dateien, strukturen), erwartet)

    def test_struktur_nur_mit_neuen_agenten_ohne_budget(self):
        """Prüfung zu Teil R: Eine neue Einheit oder ein neues Team aus Gruenders Auftrag liegt nur in der Form aus GRUENDUNG_FORM im Rahmen, ohne Budget, besetzt
        nur mit neuen Agenten dieser Struktur, `organisation` nur in der Einheit O; eine Einheit nimmt nur neue Teams auf, die sie in `unit:` nennen."""
        t, o, a = "model/teams/O2.yaml", "model/units/O.yaml", "model/units/A.yaml"
        po = {"model/agents/o2-po.yaml": AGENT_NEU.format(id="o2-po", team="O2")}
        ut = {"model/agents/o2-ut-1.yaml": "id: o2-ut-1\nblueprint: organisationsentwickler@0.1\nteam: O2\nunit: O\nchain_link: K4\n"}
        o3 = {"model/teams/O3.yaml": "id: O3\nunit: O\n", "model/agents/o3-po.yaml": AGENT_NEU.format(id="o3-po", team="O3")}
        for dateien, strukturen, erwartet in (
                ({t: "id: O2\nunit: O\npo_agent: o2-po\numsetzung: [o2-ut-1]\nprodukte: [organisation]\nbusiness_case:\n  kostenstelle: O2\n", **po, **ut,
                  o: "id: O\nteams: [O1, O2]\n"}, ("O2",), {}),
                ({t: "id: O2\nunit: O\nbudget: {betrieb: 99999}\n"}, ("O2",), {"A7": [t], "A8": [t]}),
                ({t: "id: O2\nunit: O\npo_agent: o1-po\n"}, ("O2",), {"A8": [t]}),                          # bestehender Agent wird T-PO
                ({t: "id: O2\nunit: O\numsetzung: [unternehmensarchitekt]\n"}, ("O2",), {"A8": [t]}),
                ({t: "id: O2\nunit: O\npo_agent: o3-po\n", **o3}, ("O2", "O3"), {"A8": [t]}),             # neuer Agent eines anderen Teams
                ({t: "id: O2\nunit: O\nbesetzung:\n  - rolle: x\n"}, ("O2",), {"A8": [t]}),
                ({t: "id: O2\nunit: O\nmandate: mandates/unternehmensarchitekt.md@0.4\n"}, ("O2",), {"A8": [t]}),
                ({t: "id: O2\n"}, ("O2",), {"A8": [t]}), ({t: "id: O2\nunit: Z\n"}, ("O2",), {"A8": [t]}),
                ({t: "id: O2\nunit: O\nzweck: x\u2028budget: 5\n"}, ("O2",), {"A8": [t]}),
                ({"model/teams/A2.yaml": "id: A2\nunit: A\nprodukte: [organisation]\n"}, ("A2",), {"A8": ["model/teams/A2.yaml"]}),
                ({"model/teams/A2.yaml": "id: A2\nunit: A\nprodukte: [coaseAI]\n"}, ("A2",), {}),
                ({t: "id: O2\nunit: O\n", a: "id: A\nteams: [A1, O2]\n"}, ("O2",), {"A8": [a]}),         # fremde Einheit nimmt O2 auf
                ({t: "id: O2\nunit: O\n", a: "id: A\nteams: [A1, O2]\n", o: "id: O\nteams: [O1, O2]\n"}, ("O2",), {"A8": [a]}),
                ({"model/units/N.yaml": "id: N\nteams: [O1]\n"}, ("N",), {"A8": ["model/units/N.yaml"]}),  # bestehendes Team
                ({"model/units/N.yaml": "id: N\nteams: [N1]\n", "model/teams/N1.yaml": "id: N1\nunit: N\n"}, ("N", "N1"), {}),
                ({"model/units/N.yaml": "id: N\nteams: [N1]\n", "model/teams/N1.yaml": "id: N1\nunit: O\n"}, ("N", "N1"), {"A8": ["model/units/N.yaml"]}),
                ({"model/units/N.yaml": "id: N\nbudget:\n  betrieb: 5\n"}, ("N",), {"A7": ["model/units/N.yaml"], "A8": ["model/units/N.yaml"]}),
                ({"model/units/N.yaml": "id: N\nmehrwertfunktionen:\n  - funktion: Impediments auflösen\n    kpi: entlastung_teams\n"}, ("N",), {})):
            with self.subTest(dateien={k: v[-40:] for k, v in dateien.items()}, strukturen=strukturen):
                self.assertEqual(self.gruendung(dateien, strukturen), erwartet)

    def test_gruendung_wie_o(self):
        """Prüfung zu Teil R: Einheit O, Team O1 und ihre sieben Agenten aus dem Gerüst, als neu gegründet, liegen im Rahmen; nur ihr Budget nicht (A7)."""
        wurzel = PLATTFORMEN_ORDNER.parent
        texte = {d.relative_to(wurzel).as_posix(): d.read_text(encoding="utf-8") for d in (wurzel / "model").rglob("*.yaml")}
        gruendung = ["model/units/O.yaml", "model/teams/O1.yaml"] + [p for p in texte if p.startswith(("model/agents/o1-", "model/agents/einheit-o-"))]
        basis = {p: ("100644", "b") for p in texte if p not in gruendung}
        neu = {**basis, **{p: ("100644", "n") for p in gruendung}}
        self.assertEqual(len(gruendung), 9)
        ohne_budget = {**texte, "model/units/O.yaml": "\n".join(z for z in texte["model/units/O.yaml"].split("\n") if not z.startswith("budget:"))}
        self.assertEqual(self.einordnen(basis, neu, {"O", "O1"}, ohne_budget.get, texte.get), {})
        self.assertEqual(self.einordnen(basis, neu, {"O", "O1"}, texte.get, texte.get), {"A7": ["model/units/O.yaml"], "A8": ["model/units/O.yaml"]})

    def test_gruendung_muster_aus_dem_baum(self):
        """Jedes Paar der Liste gibt es im Gerüst: Blueprint vorhanden, Kettenglied in `chain_links`; die Rollen mit Sonderrechten fehlen."""
        ordner = PLATTFORMEN_ORDNER.parent / "model" / "blueprints"
        for blueprint, kette in zustimmung.GRUENDUNG_MUSTER:
            with self.subTest(blueprint=blueprint):
                text = (ordner / f"{blueprint}.yaml").read_text(encoding="utf-8")
                glieder = [g.strip() for g in text.split("chain_links: [", 1)[1].split("]", 1)[0].split(",")]
                self.assertIn(kette, glieder)
                self.assertNotRegex(text, r"(?m)^irreversible_handlungen:[ \t]*\S*\n[ \t]+-")
        namen = {b for b, _ in zustimmung.GRUENDUNG_MUSTER}
        for verboten in ("unternehmensarchitekt", "stabs-agent", "pruefer", "abnahmepruefer", "fehlerinjektion", "chaos-agent", "reparatur-agent", "plattform-entwickler"):
            self.assertNotIn(verboten, namen)
        self.assertEqual({k for _, k in zustimmung.GRUENDUNG_MUSTER}, {"K2", "K4", "K5A"})

    def test_beziehungen_plattformen_und_teil_d(self):
        """A4 nimmt die Beziehungen auf. Teil D: Pflicht- und Zustimmungsprüfungen (platforms.yaml) und der Code, der sie durchsetzt, liegen außerhalb."""
        self.faelle_rein([({"model/relationships/A1__Q3.yaml": "codes: [{autonomy: auto}]\n"}, ["A4"]),
                     ({"model/platforms.yaml": "plattformen: []\nvor_zustimmung: []\n"}, ["A5"]), ({"plattformen/prueflauf.py": "x = 2\n"}, ["A6"]),
                     ({"plattformen/zustimmung.py": "IM_RAHMEN_CODE = ('plattformen/backlog.py',)\n"}, ["A6"]), ({"model/kpis.yaml": "kpis: []\n"}, [])])

    def test_viele_regeln_in_einem_antrag(self):
        """Eine Version trifft W0, A5, A6, A11 und A12 zugleich: Antrag und Antwort nennen jede Regel mit Text und Zahl."""
        dateien = {"plattformen/CLAUDE.md": "x\n", "bootstrap/START.md": "# anders\n", "plattformen/prueflauf.py": "x = 2\n", "plattformen/tests/test_alt.py": None,
                   "decisions/system/2026-11-12-053-wort.md": "# Eintrag 053\nRichtung Gruender\n"}
        daten = self.nein(self.zustimmen(self.version(dateien)), "ausserhalb_rahmen")["daten"]
        self.assertEqual([r["regel"] for r in daten["regeln"]], ["W0", "A5", "A6", "A11", "A12"])
        texte = {r["regel"]: r["text"] for r in daten["regeln"]}
        self.assertEqual(texte, {r: t for r, t in [zustimmung.W0[:2], *[(r, t) for r, t, _ in zustimmung.AUSSERHALB], *zustimmung.SONDERREGELN] if r in texte})
        antrag = next(a for a in self.zeilen("freigaben") if a["id"] == daten["freigabe_id"])
        self.assertEqual(json.loads(antrag["gegenstand"])["regeln"], ["W0", "A5", "A6", "A11", "A12"])
        for regel, text in texte.items():
            self.assertIn(f"{regel} {text}: ", antrag["risiko"])
        self.assertIn("A6 Rechte und Sicherheit", antrag["risiko"])

    def test_im_rahmen_code_nur_geaendert(self):
        """IM_RAHMEN_CODE ist leer; nennt Gruender ein Modul, liegt nur seine Änderung im Rahmen, nicht Neuanlage, Löschung oder Modus 100755."""
        self.assertEqual(zustimmung.IM_RAHMEN_CODE, ())
        basis = {"model/organisation.yaml": ("100644", "a"), "plattformen/backlog.py": ("100644", "b")}
        geaendert = {**basis, "plattformen/backlog.py": ("100644", "c")}
        self.assertEqual(self.einordnen(basis, geaendert), {"A6": ["plattformen/backlog.py"]})
        ausnahmen = tuple((r, t, ("plattformen/backlog.py", "plattformen/neu.py") if "IM_RAHMEN_CODE" in t else m, a, b) for r, t, m, a, b in zustimmung.AUSNAHMEN)
        with mock.patch.object(zustimmung, "AUSNAHMEN", ausnahmen):
            self.assertEqual(self.einordnen(basis, geaendert), {})
            self.assertEqual(self.einordnen(basis, {**basis, "plattformen/backlog.py": ("100755", "c")}), {"A6": ["plattformen/backlog.py"]})
            self.assertEqual(self.einordnen(basis, {**basis, "plattformen/neu.py": ("100644", "n")}), {"A6": ["plattformen/neu.py"]})
            self.assertEqual(self.einordnen(basis, {"model/organisation.yaml": ("100644", "a")}), {"A6": ["plattformen/backlog.py"]})


class EchteAbnahme(ZustimmungTest):
    """Der echte Weg über `abnehmen`: Der Nachweis, den die Kettenprüfung liest, entsteht wie in der Firma. Team A1 steht für ein Team der Einheit O."""

    def test_echte_abnahme(self):
        m = modell_mit_o()
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = ["organisation"]
        schreibe_json(kern.modell_pfad(), m)
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 10))
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, "organisation"))["ordner"]
        (ordner / "mandates" / "a1.md").write_text("# Mandat A1, Story\n", encoding="utf-8")
        org = ordner / "model" / "organisation.yaml"
        org.write_text(org.read_text(encoding="utf-8").replace('"0.11.0"', '"0.11.1"'), encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", f"Story {story}")
        commit = self.git(ordner, "rev-parse", "HEAD")
        with self.als("a1-autor-1"):
            self.ok(self.bericht_mit_vollmessung(story, fence))  # Nacharbeit zu S-652: das Tor der Vollmessung gilt auch ohne Testkarte
        with kern.transaktion() as db:
            db.execute("INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) "
                       "VALUES ('PL-1', ?, 1, 'pflicht:unittest', 0, 'unittest', 'organisation', ?, 'gruen', '', '', 0, ?)", (story, commit, kern.jetzt_iso()))
        partner_gruen()
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.assertEqual(self.git(self.repo, "rev-parse", "main"), commit)
        self.suiten(commit)  # Teil D: grüne Suiten für genau diesen Commit, siehe TestsVorZustimmung
        self.nein(self.zustimmen(commit), "version_nicht_abgenommen")  # A1 gehört nicht zur Einheit O
        with mock.patch.object(zustimmung, "ORG_EINHEIT", "A"):
            daten = self.ok(self.zustimmen(commit))
        self.assertEqual((daten["ergebnis"], daten["story"], daten["org_version"]), ("zugestimmt", story, "0.11.1"))
