"""S-432 (A-k23 Teil 7, T-95): Die festen Prüfungen (`festpruefung.py`: Paketliste, LR28, Verantwortung) laufen bei jedem `commit_erstellen` in einem Produkt aus
dem Gerüst; ein Commit mit Befund wird verweigert, nichts ist committet, die Runde zählt nicht. Ende zu Ende über das Werkzeug mit echten git-Repos wie
`test_zustimmung`, dazu der echte Stand dieses Repos und der Vergleich mit dem Linter."""
import ast
import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, schreibe_json
from test_einarbeiten import EinarbeitenTest
from test_prueflauf import PRODUKT
from test_zustimmung import GERUEST, ZustimmungTest, modell_mit_o

import backlog
import controlling
import festpruefung
import integration
import kern
import werkstatt

REPO = PLATTFORMEN_ORDNER.parent
ALLE = list(festpruefung.PRUEFUNGEN)
KENNUNG = 'KOMMISSARISCH = "architekt-kommissarisch"\n'
MODULE = ("backlog", "cli", "prueflauf", "zustimmung")

_SPEC = importlib.util.spec_from_file_location("pfadlisten_fuer_festpruefung", REPO / "paket" / "pfadlisten_pruefen.py")
PFADLISTEN = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(PFADLISTEN)


def eintrag(element, art, **mehr):
    felder = {"element": element, "art": art, "fachlich_verantwortlich": "architekt-kommissarisch", "playbook": '""', "stand": '"2026-11-26"', **mehr}
    return "  - {" + ", ".join(f"{k}: {v}" for k, v in felder.items()) + "}\n"


def register(ohne=(), zusatz=""):
    zeilen = [eintrag("P1", "plattform", fachlich_verantwortlich="a1-po")]
    zeilen += [eintrag(f, "fachgebiet") for f in festpruefung.FACHGEBIETE]
    zeilen += [eintrag(f"plattformen/{n}.py", "modul") for n in MODULE if n not in ohne]
    return "eintraege:\n" + "".join(zeilen) + zusatz


def gruener_stand():
    """Die Anker aller drei Prüfungen ohne Befund, passend zum kleinen Gerüst aus `test_zustimmung`."""
    rollen = [(rolle, f"paket/rolle-{rolle}.md") for rolle in PFADLISTEN.ERFORDERLICHE_ROLLEN]
    manifest = [f"plattformen/{n}.py" for n in MODULE] + ["plattformen/README.md", "plattformen/tests/hilfe.py", "plattformen/tests/test_alt.py"]
    return {
        "paket/manifest.txt": "# Liste (a)\n" + "".join(f"{p}\n" for p in manifest + [p for _, p in rollen]),
        "paket/verpackungspfade.txt": "".join(f"{r} {p}\n" for r, p in rollen),
        **{pfad: f"# {rolle}\n" for rolle, pfad in rollen},
        "model/platforms.yaml": "platforms:\n  - {id: P1}\n",
        "model/verantwortung.yaml": register(),
        "operator/uebergabe/linter/lint_model.py": KENNUNG,
        "plattformen/cli.py": KENNUNG,
    }


def pruefen_rein(aenderung):
    """S-681: `festpruefung.pruefen` ohne echtes Repo. Elternstand ist das kleine Gerüst mit grünem Stand, der neue Baum dazu `aenderung`; `git` antwortet aus
    dem Speicher (Objekt = Pfad, Modus 100644)."""
    alt = {**GERUEST, **gruener_stand()}
    staende = {"alt": alt, "neu": {**alt, **aenderung}}

    def git(ordner, befehl, *teile):
        if befehl == "ls-tree":
            aus = "".join(f"100644 blob {p} {len(t.encode('utf-8'))}\t{p}\0" for p, t in staende[teile[-1]].items())
        else:
            assert (befehl, teile[0]) == ("cat-file", "blob"), (befehl, teile)
            aus = staende["neu"][teile[1]]
        return subprocess.CompletedProcess([], 0, aus, "")

    return festpruefung.pruefen(git, None, ["alt"], "neu")


class _MitArbeitsbaum(ZustimmungTest):
    """Ein gezogener Arbeitsbaum im Produkt aus dem Gerüst."""

    def setUp(self):
        super().setUp()
        m = modell_mit_o()
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = ["organisation"]
        schreibe_json(kern.modell_pfad(), m)
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 10))
        self.story = self.story_bereit()
        with self.als("a1-autor-1"):
            self.fence = self.ok(backlog.ziehen(self.story))["fence"]
            self.ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(self.story, self.fence, "organisation"))["ordner"]

    def aendern(self, dateien):
        for name in dateien:
            (self.ordner / name).parent.mkdir(parents=True, exist_ok=True)
        self.schreiben(self.ordner, dateien)

    def committen(self):
        with self.als("a1-autor-1"):
            return werkstatt.commit_erstellen(self.story, self.fence, "organisation", "Arbeit")

    def kopf(self):
        return self.git(self.ordner, "rev-parse", "HEAD")

    def gruen_committen(self):
        self.aendern(gruener_stand())
        return self.ok(self.committen())


class FestpruefungBeimCommit(_MitArbeitsbaum):
    def verweigert(self, dateien, *befunde):
        """Der Commit mit `dateien` wird verweigert: je Teiltext ein Befund, kein neuer Commit, keine neue Runde."""
        self.aendern(dateien)
        alt = self.kopf()
        with kern.lesen() as db:
            vorher = tuple(db.execute("SELECT runde, status, fence FROM eintraege WHERE id = ?", (self.story,)).fetchone())
        antwort = self.nein(self.committen(), "festpruefung_rot")
        for text in befunde:
            self.assertTrue(any(text in b for b in antwort["daten"]["befunde"]), (text, antwort))
        self.assertEqual(self.kopf(), alt)
        with kern.lesen() as db:
            self.assertEqual(tuple(db.execute("SELECT runde, status, fence FROM eintraege WHERE id = ?", (self.story,)).fetchone()), vorher)
        nachweis = self.letzter("werkstatt.commit_erstellen")  # eine Weigerung steht unter <modul>.<funktion>
        self.assertEqual((nachweis["ergebnis"], nachweis["daten"]["grund"]), ("REFUSED", "festpruefung_rot"))
        return antwort

    def test_sauberer_stand_laeuft_durch_alle_pruefungen(self):
        daten = self.gruen_committen()
        self.assertEqual((daten["festpruefungen"], daten["commit"]), (ALLE, self.kopf()))
        self.assertEqual(self.letzter("backlog.commit_erstellen")["daten"]["festpruefungen"], ALLE)

    def test_jeder_commit_wird_geprueft(self):
        self.gruen_committen()
        self.aendern({"mandates/a1.md": "# neu\n"})
        self.assertEqual(self.ok(self.committen())["festpruefungen"], ALLE)

    def test_neues_modul_ohne_manifest_und_register(self):
        self.gruen_committen()
        antwort = self.verweigert({"plattformen/neu.py": "x = 1\n"}, "paketliste: nicht_im_manifest: plattformen/neu.py",
                                  "lr28: modul plattformen/neu.py: ohne Eintrag")
        self.assertEqual(antwort["daten"]["pruefungen"], ALLE)
        (self.ordner / "plattformen" / "neu.py").unlink()
        self.aendern({"mandates/a1.md": "# behoben\n"})
        self.ok(self.committen())

    def test_paketliste_doppelt_und_fehlt_im_baum(self):
        self.gruen_committen()
        manifest = gruener_stand()["paket/manifest.txt"]
        self.verweigert({"paket/manifest.txt": manifest + "plattformen/cli.py\npaket/gibt-es-nicht.md\n"},
                        "paketliste: doppelt: plattformen/cli.py", "paketliste: fehlt_im_baum: paket/gibt-es-nicht.md")

    def test_lr28_register(self):
        self.gruen_committen()
        zusatz = eintrag("plattformen/weg.py", "modul", fachlich_verantwortlich="niemand", playbook="playbooks/fehlt.md", stand="gestern")
        self.verweigert({"model/verantwortung.yaml": register(ohne=("cli",), zusatz=zusatz)}, "ohne Eintrag", "Element gibt es nicht",
                        "fachlich_verantwortlich unbekannt", "Playbook fehlt", "stand nicht")

    def test_lr28_register_andere_form_ist_befund(self):
        """Der Leser überspringt nichts: Alias, mehrzeiliger Eintrag, doppelter Schlüssel, überlange Zeile."""
        self.gruen_committen()
        gut = register()
        neu = gut.count("\n") + 1
        # Ende zu Ende: ein Fall der Formtabelle; S-681: die übrigen prüfen die reine Funktion
        self.wie_rein({"model/verantwortung.yaml": "a: &a [x]\neintraege: [*a]\n"}, "lr28: model/verantwortung.yaml Zeile 1:")
        for name, text, zeile in (("mehrzeilig", gut + "  - element: P1\n    art: plattform\n", neu),
                                  ("doppelt", gut + "  - {element: P1, element: P2}\n", neu),
                                  ("lang", gut + "#" + "x" * festpruefung.ZEILE_MAX + "\n", neu)):
            with self.subTest(name):
                self.nur_rein({"model/verantwortung.yaml": text}, f"lr28: model/verantwortung.yaml Zeile {zeile}:")

    def wie_rein(self, dateien, *befunde):
        antwort = self.verweigert(dateien, *befunde)
        rein = self.nur_rein(dateien, *befunde)
        self.assertEqual((rein["befunde"], rein["pruefungen"]), (antwort["daten"]["befunde"], antwort["daten"]["pruefungen"]))

    def nur_rein(self, dateien, *befunde):
        """S-681: Die reine Prüfung verweigert `dateien`, je Teiltext ein Befund; der Stand ohne `dateien` ist grün. Nachbesserung: verglichen wird das ganze
        Ergebnis der reinen Funktion, also auch alle Prüfungen gelaufen, die Zahl der Befunde vollständig und kein Befund ohne erwarteten Teiltext."""
        with self.assertRaises(kern.Verweigert) as rein:
            pruefen_rein(dateien)
        self.assertEqual(rein.exception.grund, "festpruefung_rot")
        daten = rein.exception.daten
        for text in befunde:
            self.assertTrue(any(text in b for b in daten["befunde"]), (text, daten))
        self.assertEqual(daten["pruefungen"], ALLE)
        self.assertEqual(daten["befunde_zahl"], len(daten["befunde"]), daten)
        for befund in daten["befunde"]:
            self.assertTrue(any(text in befund for text in befunde), ("Befund ohne erwarteten Teiltext", befund, befunde))
        self.assertEqual(pruefen_rein({}), ALLE)
        return rein.exception.daten

    def test_lr28_plattformliste_andere_form_ist_befund(self):
        self.gruen_committen()
        self.wie_rein({"model/platforms.yaml": "platforms:\n  - {id: P1}\n- {id: P2}\n"}, "lr28: model/platforms.yaml")   # ohne Einzug, Ende zu Ende
        for name, text in (("ohne_id", "platforms:\n  - name: x\n"), ("ohne_liste", "anderes:\n  - {id: P1}\n")):
            with self.subTest(name):
                self.nur_rein({"model/platforms.yaml": text}, "lr28: model/platforms.yaml")

    def test_verantwortung_kennung_verschieden(self):
        self.gruen_committen()
        self.verweigert({"plattformen/cli.py": 'KOMMISSARISCH = "anders"\n'}, "verantwortung: Kennung KOMMISSARISCH")

    def test_anker_loeschen_schaltet_nicht_ab(self):
        self.gruen_committen()
        self.verweigert({"paket/manifest.txt": None, "model/verantwortung.yaml": None, "operator/uebergabe/linter/lint_model.py": None},
                        "paketliste: paket/manifest.txt fehlt", "lr28: model/verantwortung.yaml fehlt",
                        "verantwortung: operator/uebergabe/linter/lint_model.py fehlt")

    def test_verweis_statt_datei(self):
        self.gruen_committen()
        (self.ordner / "paket" / "manifest.txt").unlink()
        (self.ordner / "paket" / "manifest.txt").symlink_to("verpackungspfade.txt")
        self.verweigert({}, "paketliste: paket/manifest.txt fehlt oder ist keine reguläre Datei")

    def test_kein_code_aus_dem_arbeitsbaum(self):
        """Sicherheit: `commit_erstellen` läuft außerhalb der Sandbox. Weder die Prüfskripte noch die Module des Baums werden ausgeführt."""
        marke = self.home / "ausgefuehrt"
        code = f"open({str(marke)!r}, 'w').close()\n"
        dateien = gruener_stand()
        dateien.update({"paket/pfadlisten_pruefen.py": code, "operator/uebergabe/linter/lint_model.py": code + KENNUNG,
                        "plattformen/cli.py": code + KENNUNG, "yaml.py": code})
        self.aendern(dateien)
        self.ok(self.committen())
        self.assertFalse(marke.exists())

    def test_laeuft_ohne_pyyaml(self):
        self.aendern(gruener_stand())
        with mock.patch.dict(sys.modules, {"yaml": None}):
            self.assertEqual(self.ok(self.committen())["festpruefungen"], ALLE)

    def test_nicht_moeglich_ohne_commit(self):
        self.aendern(gruener_stand())
        alt = self.kopf()
        with mock.patch.object(festpruefung, "__file__", str(self.home / "nirgends" / "festpruefung.py")):
            antwort = self.nein(self.committen(), "festpruefung_nicht_moeglich")
        self.assertEqual((antwort["daten"]["ursache"], self.kopf()), ("pfadlisten_pruefen", alt))

    def test_ohne_anker_keine_pruefung(self):
        self.aendern({"mandates/a1.md": "# neu\n"})
        self.assertNotIn("festpruefungen", self.ok(self.committen()))


class FestpruefungBeimEinarbeiten(_MitArbeitsbaum):
    """`einarbeiten_anfordern`: Ein Merge-Commit ohne grüne feste Prüfungen entsteht nicht."""

    def main_weiter(self, dateien):
        repo = self.home / "produkte" / "organisation"
        for name in dateien:
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
        self.schreiben(repo, dateien)
        self.git(repo, "add", "-A")
        self.git(repo, "-c", "user.name=Probe", "-c", "user.email=probe@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
                 "commit", "--quiet", "-m", "main weiter")
        return self.git(repo, "rev-parse", "HEAD")

    def einarbeiten(self):
        with self.als("a1-autor-1"):
            return werkstatt.einarbeiten_anfordern(self.story, self.fence, "organisation", "main")

    def test_gruener_merge_wird_geprueft(self):
        self.gruen_committen()
        alt, main = self.kopf(), self.main_weiter({"weiter.txt": "weiter\n"})
        daten = self.ok(self.einarbeiten())
        self.assertEqual((daten["ergebnis"], daten["festpruefungen"]), ("eingearbeitet", ALLE))
        self.assertEqual(self.git(self.ordner, "log", "-1", "--format=%P"), f"{alt} {main}")
        self.assertEqual(self.letzter("backlog.einarbeiten_anfordern")["daten"]["festpruefungen"], ALLE)

    def test_roter_merge_ohne_commit(self):
        self.gruen_committen()
        alt, main = self.kopf(), self.main_weiter({"plattformen/neu.py": "x = 1\n"})
        daten = self.ok(self.einarbeiten())
        self.assertEqual((daten["ergebnis"], self.kopf()), ("pruefung_rot", alt))
        self.assertNotIn("commit", daten)
        self.assertTrue(any("plattformen/neu.py" in b for b in daten["befunde"]), daten)
        self.nein(self.einarbeiten(), "einarbeitung_offen")
        self.nein(self.committen(), "festpruefung_rot")
        self.assertEqual(self.kopf(), alt)
        (self.ordner / "plattformen" / "neu.py").unlink()
        fertig = self.ok(self.committen())
        self.assertEqual((fertig["eltern"], fertig["festpruefungen"]), ([alt, main], ALLE))

    def test_nicht_moeglich_aendert_nichts(self):
        self.gruen_committen()
        alt = self.kopf()
        self.main_weiter({"weiter.txt": "weiter\n"})
        with mock.patch.object(festpruefung, "__file__", str(self.home / "nirgends" / "festpruefung.py")):
            self.nein(self.einarbeiten(), "festpruefung_nicht_moeglich")
        self.assertEqual((self.kopf(), self.git(self.ordner, "status", "--porcelain")), (alt, ""))
        self.assertEqual(self.ok(self.einarbeiten())["ergebnis"], "eingearbeitet")


class FestpruefungBeimTakt(EinarbeitenTest):
    """Der Schritt `einarbeiten` des Takts. `PRODUKT` gilt hier als Produkt aus dem Gerüst; als Anker bringt main nur den Linter mit (`verantwortung`)."""

    def vorbereiten(self, kennung_cli):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        alt = self.kopf(ordner)
        self.main_weiter({festpruefung.LINTER: KENNUNG, festpruefung.CLI: kennung_cli})
        return story, ordner, alt

    def aus_geruest(self):
        return mock.patch.object(integration, "produkte_aus_geruest", return_value={PRODUKT})

    def test_roter_merge_geht_zurueck_ohne_commit(self):
        story, ordner, alt = self.vorbereiten('KOMMISSARISCH = "anders"\n')
        with self.aus_geruest():
            daten = self.ok(self.schritt(story))
        self.assertEqual((daten["status"], daten["grund"]), ("zurueck", "festpruefung_rot"))
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain"), self.zeilen(story)), (alt, "", []))
        self.assertEqual(self.eintrag(story)["status"], "zurueck")

    def test_nicht_moeglich_geht_zurueck_ohne_commit(self):
        story, ordner, alt = self.vorbereiten(KENNUNG)
        with self.aus_geruest(), mock.patch.object(festpruefung, "__file__", str(self.home / "nirgends" / "festpruefung.py")), \
                mock.patch.dict(festpruefung.ANKER, {"paketliste": festpruefung.LINTER}):
            daten = self.ok(self.schritt(story))
        self.assertEqual((daten["grund"], self.kopf(ordner)), ("festpruefung_nicht_moeglich", alt))

    def test_gruener_merge_wird_eingearbeitet(self):
        story, ordner, alt = self.vorbereiten(KENNUNG)
        with self.aus_geruest(), mock.patch.object(festpruefung, "pruefen", wraps=festpruefung.pruefen) as lauf:
            self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        self.assertEqual((lauf.call_count, self.git(ordner, "rev-parse", "HEAD^1")), (1, alt))


class NurReinTrennscharf(unittest.TestCase):
    """S-681 Nachbesserung (Befund 1, k1(b)): `nur_rein` vergleicht das ganze Ergebnis der reinen Prüfung, nicht nur Teiltexte: gelaufene Prüfungen, Zahl der
    Befunde und keinen Befund über die erwarteten hinaus. Läuft ohne Repo; `pruefen_rein` ist durch eine feste Antwort ersetzt."""

    TEXT = "lr28: model/verantwortung.yaml Zeile 1: Form nicht lesbar"

    def antwort(self, **daten):
        daten = {"befunde": [self.TEXT], "befunde_zahl": 1, "pruefungen": ALLE, **daten}

        def rein(aenderung):
            if not aenderung:
                return ALLE
            raise kern.Verweigert("festpruefung_rot", **daten)

        return mock.patch.object(sys.modules[__name__], "pruefen_rein", rein)

    def nur_rein(self):
        return FestpruefungBeimCommit.nur_rein(self, {"model/verantwortung.yaml": "x\n"}, "lr28: model/verantwortung.yaml Zeile 1:")

    def test_s681_befund_nur_rein_prueft_pruefungen_und_zusatzbefunde(self):
        with self.antwort():
            self.assertEqual(self.nur_rein()["befunde"], [self.TEXT])
        for name, daten in (("andere_pruefungen", {"pruefungen": ["lr28"]}),
                            ("zusatzbefund", {"befunde": [self.TEXT, "paketliste: doppelt: x"], "befunde_zahl": 2}),
                            ("abgeschnitten", {"befunde_zahl": 2})):
            with self.subTest(name), self.antwort(**daten), self.assertRaises(self.failureException):
                self.nur_rein()


class _Ordner:
    """Der echte Stand dieses Repos aus dem Dateisystem, mit der Schnittstelle von `festpruefung._Stand`."""

    def __init__(self, wurzel):
        self.wurzel = wurzel
        self.dateien = {p.relative_to(wurzel).as_posix() for p in wurzel.rglob("*")
                        if p.is_file() and not {".git", "__pycache__"} & set(p.relative_to(wurzel).parts)}

    def datei(self, pfad):
        return pfad in self.dateien

    def lesen(self, pfad, hoechstens=festpruefung.DATEN_MAX_BYTES):
        daten = (Path(self.wurzel) / pfad).read_bytes()
        assert len(daten) <= hoechstens, pfad
        return daten.decode("utf-8")


class EchterStand(unittest.TestCase):
    def test_echter_stand_ohne_befund(self):
        """Sonst wäre jeder Commit im Produkt organisation gesperrt."""
        stand = _Ordner(REPO)
        for name in festpruefung.PRUEFUNGEN:
            with self.subTest(name):
                self.assertTrue(stand.datei(festpruefung.ANKER[name]))
                self.assertEqual(getattr(festpruefung, name)(stand), [])

    def test_wie_im_linter(self):
        baum = ast.parse((REPO / festpruefung.LINTER).read_text(encoding="utf-8"))
        werte = {k.targets[0].id: ast.literal_eval(k.value) for k in baum.body if isinstance(k, ast.Assign)
                 and getattr(k.targets[0], "id", "") in ("VERANTWORTUNG_ARTEN", "FACHGEBIETE", "KOMMISSARISCH")}
        self.assertEqual(werte, {"VERANTWORTUNG_ARTEN": festpruefung.VERANTWORTUNG_ARTEN, "FACHGEBIETE": festpruefung.FACHGEBIETE,
                                 "KOMMISSARISCH": festpruefung.KOMMISSARISCH})


if __name__ == "__main__":
    unittest.main()
