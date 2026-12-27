"""Eintrag 049: Produkte, die nur in der Firma leben. Richtung Gruender (2026-11-09): „Die konkreten Inhalte bzw. die Webseite selbst inkl. Designs gehören in den Firmenordner.“

`./firma produkt anlegen <name>` legt `produkte/<name>` als lokales Git ohne Remote an, mit einem ersten Commit auf main und dem Register unter
`laufzeit/overlay/produkte/<name>.json`. Ein Produkt ohne origin trägt Arbeitsbaum, Bericht, Abnahme und Übernahmepaket."""
import contextlib
import io
import json
import subprocess
from unittest import mock

from hilfe import kleines_modell, schreibe_json
from test_modell_echt import kompilieren
from test_prueflauf import PRODUKT, PROBE_TEST, PrueflaufTest

import backlog
import cli
import fachreview
import integration
import kern
import prueflauf

FAEHIGKEIT = {"id": "aussagen_pruefen", "hinweis": "Prüfe jede Aussage gegen einen Beleg.", "quelle": "playbooks/webauftritt.md"}
SECURITY = {"id": "security", "produkt": "coaseAI", "faehigkeit": "security_review", "pfade": ["src/*"], "quelle": "Regel des Repos"}


class ProduktTest(PrueflaufTest):
    def setUp(self):
        super().setUp()
        kern.konfiguration_setzen(git_name="Firma", git_email="firma@example.invalid")

    def anlegen(self, name=PRODUKT, mensch="gruender"):
        with self.als(None):
            return integration.produkt_anlegen_mensch(mensch, name)

    def register(self, name=PRODUKT):
        return json.loads((kern.overlay_ordner() / "produkte" / f"{name}.json").read_text(encoding="utf-8"))


class Anlegen(ProduktTest):
    def test_repo_auf_main_mit_identitaet_und_register(self):
        daten = self.ok(self.anlegen())
        repo = self.home / "produkte" / PRODUKT
        self.assertEqual((daten["produkt"], daten["zweig"]), (PRODUKT, "main"))
        self.assertEqual(self.git(repo, "symbolic-ref", "--short", "HEAD"), "main")
        self.assertEqual(self.git(repo, "rev-parse", "refs/heads/main"), daten["commit"])
        self.assertEqual(self.git(repo, "log", "-1", "--format=%an <%ae>"), "Firma <firma@example.invalid>")
        self.assertEqual(self.git(repo, "config", "--local", "user.email"), "firma@example.invalid")
        self.assertEqual(self.git(repo, "remote"), "")
        self.assertNotIn(str(self.home), (repo / "README.md").read_text(encoding="utf-8"))
        register = self.register()
        self.assertEqual((register["produkt"], register["ort"], register["von"], register["pruefungen"], register["fachreviews"]), (PRODUKT, "firma", "mensch:gruender", [], []))
        self.assertEqual(self.letzter("integration.produkt_anlegen")["daten"], {"produkt": PRODUKT, "commit": daten["commit"]})
        self.assertEqual(integration.hauptzweig(PRODUKT), "main")

    def test_verweigerungen(self):
        with self.als("stabs-agent"):
            self.nein(integration.produkt_anlegen_mensch("gruender", PRODUKT), "nur_mensch_im_eigenen_terminal")
        self.nein(self.anlegen(mensch="jemand"), "kein_mensch")
        self.nein(self.anlegen(name=" "), "pflichtfeld_leer:produkt")
        for name in ("../x", "-x", "a b", "a/b", ".git"):
            with self.subTest(name=name):
                self.nein(self.anlegen(name=name), "produkt_ungueltig")
        m = kleines_modell()
        m["platforms"]["produkt_pruefungen"] = [{"produkt": "coaseAI", "pruefungen": ["unittest"], "quelle": "Test"}]
        m["platforms"]["fachreviews"] = [{"id": "security", "produkt": "kern", "faehigkeit": "security_review", "pfade": ["src/*"], "quelle": "Test"}]
        schreibe_json(kern.modell_pfad(), m)
        self.nein(self.anlegen(name="coaseAI"), "produkt_im_modell")
        self.nein(self.anlegen(name="kern"), "produkt_im_modell")
        kern.konfiguration_setzen(git_email="")
        self.nein(self.anlegen(), "keine_git_identitaet")
        self.assertFalse((self.home / "produkte" / PRODUKT).exists())
        kern.konfiguration_setzen(git_email="firma@example.invalid")
        self.ok(self.anlegen())
        self.nein(self.anlegen(), "produkt_vorhanden")
        (self.home / "produkte" / "nur-ordner").mkdir()
        self.nein(self.anlegen(name="nur-ordner"), "produkt_vorhanden")

    def test_git_fehler_laesst_nichts_zurueck(self):
        echt = integration._git

        def kaputt(ordner, *teile):
            if "commit" in teile:
                return subprocess.CompletedProcess(teile, 1, "", "kaputt")
            return echt(ordner, *teile)

        with mock.patch.object(integration, "_git", side_effect=kaputt):
            self.nein(self.anlegen(), "git_fehler")
        self.assertFalse((self.home / "produkte" / PRODUKT).exists())
        self.assertFalse((kern.overlay_ordner() / "produkte" / f"{PRODUKT}.json").exists())

    def test_cli(self):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(["produkt", "anlegen", "webauftritt", "--mensch", "sparring"])
        self.assertEqual(code, 0, ausgabe.getvalue())
        self.assertTrue(ausgabe.getvalue().startswith("DECIDED"))
        self.assertEqual(self.register("webauftritt")["von"], "mensch:sparring")


class OhneOrigin(ProduktTest):
    """Arbeitsbaum, Bericht, Abnahme und Übernahmepaket ohne Remote."""

    def setUp(self):
        super().setUp()
        self.ok(self.anlegen())

    def test_durchlauf_und_uebernahme(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"seiten/start.md": "# Start\n"})
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        repo = self.home / "produkte" / PRODUKT
        self.assertEqual(self.git(repo, "rev-parse", "main"), self.git(repo, "rev-parse", f"story/{story}"), "Die Abnahme spult main vor, ohne origin")
        self.assertFalse(ordner.exists())  # S-654: der saubere Arbeitsbaum ist geräumt
        with kern.lesen() as db:
            ziel = db.execute("SELECT parent FROM eintraege WHERE id = (SELECT parent FROM eintraege WHERE id = ?)", (story,)).fetchone()["parent"]
        with self.als(None):
            daten = self.ok(integration.uebernahme_mensch("gruender", ziel))
        self.assertEqual(daten["produkte"], [{"produkt": PRODUKT, "grund": "nur_in_der_firma", "commits": 0}])
        uebersicht = (kern.laufzeit() / "uebernahme" / ziel / "README.md").read_text(encoding="utf-8")
        self.assertIn("bleibt in der Firma, kein Weg nach GitHub", uebersicht)
        self.assertFalse((kern.laufzeit() / "uebernahme" / ziel / f"{PRODUKT}.bundle").exists())

    def test_ohne_register_bleibt_origin_fehlt(self):
        (kern.overlay_ordner() / "produkte" / f"{PRODUKT}.json").unlink()
        story = self.story_bereit()
        self.berichten(story, {"a.md": "a\n"})
        with kern.lesen() as db:
            ziel = db.execute("SELECT parent FROM eintraege WHERE id = (SELECT parent FROM eintraege WHERE id = ?)", (story,)).fetchone()["parent"]
        with self.als(None):
            self.assertEqual(self.ok(integration.uebernahme_mensch("gruender", ziel))["produkte"][0]["grund"], "origin_fehlt")

    def test_pruefen_nennt_produkte_der_firma(self):
        (kern.overlay_ordner() / "produkte").mkdir(exist_ok=True)
        kern.json_schreiben(kern.overlay_ordner() / "produkte" / "ohne.json", {"produkt": "ohne", "ort": "firma", "pruefungen": [], "fachreviews": []})
        info = cli._produkte()
        self.assertTrue(info["ok"])
        for teil in (f"nur in der Firma: ohne, {PRODUKT}", "ohne Produktordner: ohne", f"ohne Pflichtprüfung: ohne, {PRODUKT}"):
            self.assertIn(teil, info["info"])
        leer = self.home / "produkte" / "leer"
        leer.mkdir()
        subprocess.run(["git", "init", "--quiet", str(leer)], check=True, capture_output=True)
        kern.json_schreiben(kern.overlay_ordner() / "produkte" / "leer.json", {"produkt": "leer", "ort": "firma", "pruefungen": [], "fachreviews": []})
        self.assertIn("ohne Hauptzweig oder Commit: leer", cli._produkte()["info"])


class ProdukteDesTeams(ProduktTest):
    """Eintrag 049, offene Frage 5: Ein Team mit `produkte` legt Arbeitsbäume nur dort an; gibt es genau eines, wird es gewählt. Teams ohne das Feld wie bisher."""

    def setUp(self):
        super().setUp()
        self.ok(self.anlegen())
        self.ok(self.anlegen(name="zweites"))

    def test_arbeitsbaum_nur_in_produkten_des_teams(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            self.nein(backlog.arbeitsbaum_anlegen(story, fence), "produkt_fehlt")
        m = kleines_modell()
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = [PRODUKT]
        schreibe_json(kern.modell_pfad(), m)
        with self.als("a1-autor-1"):
            self.nein(backlog.arbeitsbaum_anlegen(story, fence, "zweites"), "produkt_nicht_im_team")
            self.assertEqual(self.ok(backlog.arbeitsbaum_anlegen(story, fence))["ordner"], f"werkstatt/{story}/{PRODUKT}")


class Regeln(ProduktTest):
    """Pflichtprüfungen und Fachreviews eines Produkts der Firma stehen in seinem Register, nie in model/platforms.yaml. Nur ein Mensch setzt sie."""

    def setUp(self):
        super().setUp()
        m = kleines_modell()
        m["platforms"]["review_faehigkeiten"] = [FAEHIGKEIT]
        m["platforms"]["fachreviews"] = [SECURITY]
        schreibe_json(kern.modell_pfad(), m)
        self.ok(self.anlegen())

    def regeln(self, pruefungen=(), fachreviews=(), mensch="gruender", produkt=PRODUKT):
        with self.als(None):
            return integration.produkt_regeln_mensch(mensch, produkt, list(pruefungen), list(fachreviews))

    def test_regeln_wirken_ohne_zeile_im_modell(self):
        modell_vorher = kern.modell_pfad().read_text(encoding="utf-8")
        daten = self.ok(self.regeln(["unittest"], ["aussagen|aussagen_pruefen|seiten/*,belege/*"]))
        self.assertEqual(daten["nachher"], {"pruefungen": ["unittest"], "fachreviews": ["aussagen"]})
        m = kern.modell()
        self.assertEqual(prueflauf.produkt_pruefungen(m), {PRODUKT: ["unittest"]})
        self.assertEqual([k["schluessel"] for k in prueflauf.pflicht([{"produkt": PRODUKT}], m)], ["pflicht:unittest"])
        regel = fachreview.regeln(m)["aussagen"]
        self.assertEqual((regel["produkt"], regel["faehigkeit"], regel["pfade"]), (PRODUKT, "aussagen_pruefen", ["seiten/*", "belege/*"]))
        self.assertIn("security", fachreview.regeln(m))
        self.assertIn("Zur Fähigkeit: Prüfe jede Aussage gegen einen Beleg.", fachreview.auftrag("S-1", regel, PRODUKT, m=m))
        self.assertNotIn("Zur Fähigkeit", fachreview.auftrag("S-1", fachreview.regeln(m)["security"], "coaseAI", m=m))
        nachweis = self.letzter("integration.produkt_regeln")
        self.assertEqual((nachweis["agent"], nachweis["daten"]), ("mensch:gruender", {"produkt": PRODUKT, "vorher": {"pruefungen": [], "fachreviews": []},
                                                                                   "nachher": {"pruefungen": ["unittest"], "fachreviews": ["aussagen"]}}))
        story = self.story_entwurf()
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(story, "s2", "Jede Aussage belegt", "fachreview", "aussagen"))
        self.ok(self.regeln())
        m = kern.modell()
        self.assertEqual((prueflauf.produkt_pruefungen(m), sorted(fachreview.regeln(m))), ({}, ["security"]), "regeln ersetzt beide Listen")
        self.assertEqual(kern.modell_pfad().read_text(encoding="utf-8"), modell_vorher, "Das Modell des Repos bleibt unberührt")

    def test_verweigerungen(self):
        with self.als("stabs-agent"):
            self.nein(integration.produkt_regeln_mensch("gruender", PRODUKT, ["unittest"], []), "nur_mensch_im_eigenen_terminal")
        self.nein(self.regeln(mensch="jemand"), "kein_mensch")
        self.nein(self.regeln(produkt="gibt-es-nicht"), "produkt_unbekannt")
        self.nein(self.regeln(produkt="../x"), "produkt_unbekannt")
        self.nein(self.regeln(["gibt-es-nicht"]), "pruefung_unbekannt")
        for text in ("aussagen|aussagen_pruefen", "a b|f|x/*", "|f|x/*", "x|f|"):
            with self.subTest(regel=text):
                self.nein(self.regeln(fachreviews=[text]), "regel_ungueltig")
        self.nein(self.regeln(fachreviews=["security|security_review|src/*"]), "regel_im_modell")
        self.nein(self.regeln(fachreviews=["a|f|x/*", "a|g|y/*"]), "regel_doppelt")
        self.nein(self.regeln(fachreviews=["a|f g|x/*"]), "faehigkeit_ungueltig")
        for pfad in ("/etc/*", "../x/*", "a/../../b", "x/*,", "C:/x"):
            with self.subTest(pfad=pfad):
                self.nein(self.regeln(fachreviews=[f"a|f|{pfad}"]), "pfade_ungueltig")
        self.assertEqual((self.register()["pruefungen"], self.register()["fachreviews"]), ([], []))
        self.ok(self.anlegen(name="zweites"))
        self.ok(self.regeln(fachreviews=["a|f|x/*"], produkt="zweites"))
        self.nein(self.regeln(fachreviews=["a|f|y/*"]), "regel_doppelt")

    def test_gleichnamige_regel_von_hand_schaltet_die_repo_regel_nicht_ab(self):
        """fachreview.regeln ließe doppelte ids ganz weg. Eine Regel `security` aus dem Laufbetrieb wird übersprungen, die Regel des Repos gilt weiter."""
        register = self.register()
        register["fachreviews"] = [{"id": "security", "faehigkeit": "x", "pfade": ["*"]}]
        kern.json_schreiben(kern.overlay_ordner() / "produkte" / f"{PRODUKT}.json", register)
        m = kern.modell()
        self.assertEqual(fachreview.regeln(m)["security"]["produkt"], "coaseAI")
        self.assertIn("regel_im_modell:security", m["laufzeit_konflikte"])


class PflichtAusDemRegister(ProduktTest):
    def test_pflichtpruefung_aus_dem_register_ohne_origin(self):
        self.ok(self.anlegen())
        with self.als(None):
            self.ok(integration.produkt_regeln_mensch("gruender", PRODUKT, ["unittest"], []))
        story = self.story_bereit()
        self.berichten(story, {"tests/test_probe.py": PROBE_TEST, "probe.txt": "Probe\n"})
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "prueflauf_fehlt")
        daten = self.ok(prueflauf.ausfuehren(story))
        self.assertEqual([(z["kriterium"], z["ergebnis"]) for z in daten["laeufe"]], [("pflicht:unittest", "gruen")])
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))


# --- Prüfung zu 049 -----------------------------------------------------------

class FremdesProdukt(ProduktTest):
    def test_produkt_ohne_zeile_und_ohne_register_steht_im_hinweis(self):
        """Befund 1: Ein Skript in der Sandbox kann `produkte/<neu>/.git` anlegen. Es erschien nirgends; jetzt nennt es `./firma pruefen` (OFFEN.md, e049-19)."""
        self.ok(self.anlegen())
        frei = self.home / "produkte" / "frei"
        frei.mkdir()
        subprocess.run(["git", "init", "--quiet", str(frei)], check=True, capture_output=True)
        info = cli._produkte()
        self.assertIn("ohne Zeile im Modell und ohne Register: frei", info["info"])
        self.assertNotIn(PRODUKT, info["info"].split(";")[0], "Ein Produkt im Register ist bekannt")
        self.assertEqual(integration.bekannte_produkte(kern.modell()), {PRODUKT})


class RegelnPruefung(ProduktTest):
    def setUp(self):
        super().setUp()
        m = kleines_modell()
        m["platforms"]["review_faehigkeiten"] = [FAEHIGKEIT]
        m["platforms"]["fachreviews"] = [SECURITY]
        schreibe_json(kern.modell_pfad(), m)
        self.ok(self.anlegen())

    def regeln(self, pruefungen=(), fachreviews=()):
        with self.als(None):
            return integration.produkt_regeln_mensch("gruender", PRODUKT, list(pruefungen), list(fachreviews))

    def story_mit_regel(self):
        """Eine bereite Story, deren Kriterium s2 die Regel `aussagen` nennt: Der T-PO kann es nicht mehr ersetzen (`kriterien_gesperrt`)."""
        self.ok(self.regeln(["unittest"], ["aussagen|aussagen_pruefen|seiten/*"]))
        story = self.story_entwurf()
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(story, "s2", "Jede Aussage belegt", "fachreview", "aussagen"))
            self.ok(backlog.bereit_setzen(story))
        return story

    def test_regel_in_gebrauch_bleibt(self):
        """Befund 6: Entfernt, wartete die Story für immer (`fachreview_fehlt`, `review_unbekannt`), und `./firma pruefen` blieb grün."""
        story = self.story_mit_regel()
        vorher = self.register()
        antwort = self.nein(self.regeln(["unittest"], []), "regel_in_gebrauch")
        self.assertEqual(antwort["daten"]["regeln"], {"aussagen": [story]})
        self.nein(self.regeln(["unittest"], ["belege|aussagen_pruefen|seiten/*"]), "regel_in_gebrauch")
        self.assertEqual(self.register(), vorher)
        self.ok(self.regeln(["unittest"], ["aussagen|aussagen_pruefen|seiten/*,belege/*"]))  # ändern geht, entfernen nicht
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", story, "Probe"))
        self.ok(self.regeln(["unittest"], []))

    def test_was_fehlt_bleibt(self):
        """Befund 6: Ein Aufruf nur mit `--fachreview` leerte still die Pflichtprüfungen. None heißt unverändert, leeren nur ausdrücklich."""
        self.ok(self.regeln(["unittest"], ["aussagen|aussagen_pruefen|seiten/*"]))
        with self.als(None):
            self.ok(integration.produkt_regeln_mensch("gruender", PRODUKT, None, ["belege|aussagen_pruefen|belege/*"]))
            self.assertEqual(self.register()["pruefungen"], ["unittest"])
            self.ok(integration.produkt_regeln_mensch("gruender", PRODUKT, ["ruff"], None))
            self.assertEqual([r["id"] for r in self.register()["fachreviews"]], ["belege"])
            self.nein(integration.produkt_regeln_mensch("gruender", PRODUKT), "nichts_zu_aendern")

        def rufe(*argumente):
            ausgabe = io.StringIO()
            with self.als(None), contextlib.redirect_stdout(ausgabe):
                return cli.main(["produkt", "regeln", PRODUKT, *argumente, "--mensch", "gruender"]), ausgabe.getvalue()

        self.assertEqual(rufe("--fachreview", "aussagen|aussagen_pruefen|seiten/*")[0], 0)
        self.assertEqual(self.register()["pruefungen"], ["ruff"])
        code, text = rufe("--keine-pruefung", "--pruefung", "unittest")
        self.assertEqual(code, 1)
        self.assertIn("REFUSED optionen_widersprechen", text)
        self.assertEqual(rufe("--keine-pruefung")[0], 0)
        self.assertEqual((self.register()["pruefungen"], [r["id"] for r in self.register()["fachreviews"]]), ([], ["aussagen"]))
        self.assertEqual(rufe("--kein-fachreview")[0], 0)
        self.assertEqual(self.register()["fachreviews"], [])

    def test_ohne_nachweis_bleibt_das_alte_register(self):
        """Befund 18: Das Register wurde vor dem Nachweis geschrieben und nicht zurückgenommen."""
        self.ok(self.regeln(["unittest"], []))
        vorher = (kern.overlay_ordner() / "produkte" / f"{PRODUKT}.json").read_text(encoding="utf-8")
        with mock.patch.object(kern, "nachweis", side_effect=OSError("Platte voll")):
            self.nein(self.regeln([], ["aussagen|aussagen_pruefen|seiten/*"]), "interner_fehler:OSError")
        self.assertEqual((kern.overlay_ordner() / "produkte" / f"{PRODUKT}.json").read_text(encoding="utf-8"), vorher)

    def test_produkt_spaeter_im_modell_behaelt_seine_fachreviews(self):
        """Befund 8 (M7): Bringt ein Update eine Zeile für das Produkt, fiel das ganze Register weg, mit ihm das Fachreview `aussagen` (fail-open)."""
        self.ok(self.regeln(["unittest"], ["aussagen|aussagen_pruefen|seiten/*"]))
        m = kleines_modell()
        m["platforms"]["review_faehigkeiten"] = [FAEHIGKEIT]
        m["platforms"]["fachreviews"] = [SECURITY]
        m["platforms"]["produkt_pruefungen"] = [{"produkt": PRODUKT, "pruefungen": ["ruff"], "quelle": "Repo"}]
        schreibe_json(kern.modell_pfad(), m)
        m = kern.modell()
        self.assertEqual(m["laufzeit_konflikte"], [f"produkt_im_modell:{PRODUKT}"])
        self.assertIn("aussagen", fachreview.regeln(m))
        self.assertEqual(prueflauf.produkt_pruefungen(m), {PRODUKT: ["ruff", "unittest"]}, "Modell und Register zusammen, nie weniger")
        self.assertIn(f"produkt_im_modell:{PRODUKT}", cli._modell_pruefen()["info"])

    def test_produkt_mit_fachreview_im_modell_ist_im_modell(self):
        """Befund 8: `kern` zählte nur Zeilen in `produkt_pruefungen`, `integration._im_modell` auch `fachreviews`."""
        m = kleines_modell()
        m["platforms"]["fachreviews"] = [dict(SECURITY, produkt=PRODUKT)]
        schreibe_json(kern.modell_pfad(), m)
        self.assertIn(f"produkt_im_modell:{PRODUKT}", kern.modell()["laufzeit_konflikte"])

    def test_doppelte_regel_zweier_register_gilt_nie(self):
        """M6: Eine id in zwei Registern (von Hand) gilt in keinem, der Konflikt steht da."""
        self.ok(self.anlegen(name="zweites"))
        for name in (PRODUKT, "zweites"):
            register = self.register(name)
            register["fachreviews"] = [{"id": "doppelt", "faehigkeit": "f", "pfade": ["*"]}]
            kern.json_schreiben(kern.overlay_ordner() / "produkte" / f"{name}.json", register)
        m = kern.modell()
        self.assertNotIn("doppelt", fachreview.regeln(m))
        self.assertEqual(m["laufzeit_konflikte"], ["regel_doppelt:doppelt", "regel_doppelt:doppelt"])

    def test_unbekannte_pflichtpruefung_ist_ein_fehler(self):
        """Befund 9: Nach einem Update ohne die Kennung endete jeder Prüflauf des Produkts nie grün, `./firma pruefen` blieb grün."""
        register = self.register()
        register["pruefungen"] = ["coaseai-pytest-3.14"]
        kern.json_schreiben(kern.overlay_ordner() / "produkte" / f"{PRODUKT}.json", register)
        m = kern.modell()
        self.assertEqual(m["laufzeit_konflikte"], [f"pruefung_unbekannt:{PRODUKT}:coaseai-pytest-3.14"])
        self.assertEqual(prueflauf.produkt_pruefungen(m), {PRODUKT: ["coaseai-pytest-3.14"]}, "bleibt drin, fail-closed")
        ergebnis = cli._modell_pruefen()
        self.assertFalse(ergebnis["ok"])
        self.assertIn(f"pruefung_unbekannt:{PRODUKT}:coaseai-pytest-3.14", ergebnis["info"])


class ModellZeileOrtFirma(ProduktTest):
    """S-1437: mdoffice hat in der Firma ein Register und im Modell eine Zeile in produkt_pruefungen. Mit `ort: firma` ist das kein Konflikt, ohne wie bisher."""

    MDOFFICE = "mdoffice"

    def setUp(self):
        super().setUp()
        self.ok(self.anlegen(name=self.MDOFFICE))  # Register wie in der Firma: ort firma, ohne Prüfungen und Reviews

    def modell_mit_zeile(self, fachreviews=(), **zeile):
        m = kleines_modell()
        m["platforms"]["review_faehigkeiten"] = [FAEHIGKEIT]
        m["platforms"]["fachreviews"] = list(fachreviews)
        m["platforms"]["produkt_pruefungen"] = [{"produkt": self.MDOFFICE, "pruefungen": ["ruff"], "quelle": "Repo", **zeile}]
        schreibe_json(kern.modell_pfad(), m)

    def test_mit_ort_firma_kein_konflikt_und_pflichtpruefung_gilt(self):
        self.modell_mit_zeile(ort="firma")
        m = kern.modell()
        self.assertEqual(m["laufzeit_konflikte"], [])
        self.assertEqual(prueflauf.produkt_pruefungen(m), {self.MDOFFICE: ["ruff"]})
        self.assertEqual([k["schluessel"] for k in prueflauf.pflicht([{"produkt": self.MDOFFICE}], m)], ["pflicht:ruff"])

    def test_ohne_ort_bleibt_der_konflikt(self):
        self.modell_mit_zeile()
        self.assertEqual(kern.modell()["laufzeit_konflikte"], [f"produkt_im_modell:{self.MDOFFICE}"])

    def test_register_behaelt_pruefung_und_fachreview(self):
        with self.als(None):
            self.ok(integration.produkt_regeln_mensch("gruender", self.MDOFFICE, ["unittest"], ["aussagen|aussagen_pruefen|seiten/*"]))
        self.modell_mit_zeile(fachreviews=[dict(SECURITY, produkt=self.MDOFFICE)], ort="firma")
        m = kern.modell()
        self.assertEqual(m["laufzeit_konflikte"], [])
        self.assertEqual(prueflauf.produkt_pruefungen(m), {self.MDOFFICE: ["ruff", "unittest"]})
        regeln = fachreview.regeln(m)
        self.assertEqual({k: regeln[k]["produkt"] for k in ("security", "aussagen")}, {"security": self.MDOFFICE, "aussagen": self.MDOFFICE})

    def test_echtes_modell_mit_register_ist_ok(self):
        kern.modell_pfad().write_text(json.dumps(kompilieren(), ensure_ascii=False, default=str), encoding="utf-8")
        m = kern.modell()
        kern.agenten_ordner().mkdir(parents=True, exist_ok=True)
        for kennung in m["agents"]:
            (kern.agenten_ordner() / f"{kennung}.md").touch()
        self.assertIn(self.MDOFFICE, m["produkte_firma"])
        self.assertEqual(prueflauf.produkt_pruefungen(m)[self.MDOFFICE], ["mdoffice-pytest"])
        ergebnis = cli._modell_pruefen()
        self.assertEqual((ergebnis["ok"], ergebnis["info"]), (True, ""))


class AusGeruest(ProduktTest):
    """Eintrag 052: `./firma produkt anlegen organisation --aus-geruest` legt eine Kopie des laufenden Gerüsts ohne Remote an."""

    def setUp(self):
        super().setUp()
        m = kleines_modell()
        m["platforms"]["produkt_pruefungen"] = [{"produkt": "organisation", "herkunft": "geruest", "pruefungen": ["unittest"], "quelle": "Test"},
                                               {"produkt": "coaseAI", "pruefungen": ["unittest"], "quelle": "Test"}]
        schreibe_json(kern.modell_pfad(), m)
        geruest = kern.geruest()
        geruest.mkdir(parents=True, exist_ok=True)
        (geruest / "README.md").write_text("Gerüst\n", encoding="utf-8")
        self.git(geruest, "init", "--quiet", "-b", "main")
        self.git(geruest, "add", "README.md")
        self.git(geruest, "-c", "user.name=Q", "-c", "user.email=q@example.invalid", "commit", "--quiet", "-m", "eins")
        self.git(geruest, "tag", "org-v0.11.0")
        self.git(geruest, "remote", "add", "origin", "https://example.invalid/org.git")
        (geruest / "README.md").write_text("Gerüst zwei\n", encoding="utf-8")
        self.git(geruest, "-c", "user.name=Q", "-c", "user.email=q@example.invalid", "commit", "--quiet", "-am", "zwei")
        self.git(geruest, "checkout", "--quiet", "--detach", "HEAD~1")  # wie nach ./firma update: losgelöster HEAD
        self.stand = self.git(geruest, "rev-parse", "HEAD")

    def anlegen_kopie(self, name="organisation", mensch="gruender"):
        with self.als(None):
            return integration.produkt_anlegen_mensch(mensch, name, aus_geruest=True)

    def test_kopie_auf_main_ohne_remote_ohne_register(self):
        daten = self.ok(self.anlegen_kopie())
        repo = self.home / "produkte" / "organisation"
        self.assertEqual((daten["commit"], daten["zweig"], daten["herkunft"]), (self.stand, "main", "geruest"))
        self.assertEqual(self.git(repo, "symbolic-ref", "--short", "HEAD"), "main")
        self.assertEqual(self.git(repo, "rev-parse", "refs/heads/main"), self.stand)
        self.assertEqual(self.git(repo, "remote"), "")
        self.assertEqual(self.git(repo, "tag"), "org-v0.11.0")
        self.assertEqual(self.git(repo, "status", "--porcelain"), "")
        self.assertEqual((repo / "README.md").read_text(encoding="utf-8"), "Gerüst\n")
        self.assertEqual(self.git(repo, "config", "--local", "user.email"), "firma@example.invalid")
        self.assertFalse((repo / ".git" / "FETCH_HEAD").exists())
        for datei in ("config", "HEAD", "packed-refs", "logs/HEAD", "logs/refs/heads/main"):
            pfad = repo / ".git" / datei
            if pfad.exists():
                self.assertNotIn(str(kern.geruest()), pfad.read_text(encoding="utf-8"), datei)
        self.assertFalse((kern.overlay_ordner() / "produkte" / "organisation.json").exists(), "kein Register: die Pflichtprüfungen stehen im Modell")
        self.assertEqual(self.letzter("integration.produkt_anlegen")["daten"], {"produkt": "organisation", "commit": self.stand, "herkunft": "geruest"})
        self.assertIn("organisation", integration.bekannte_produkte(kern.modell()))
        self.assertEqual(kern.modell()["laufzeit_konflikte"], [])

    def test_verweigerungen(self):
        self.nein(self.anlegen(name="organisation"), "produkt_im_modell")
        self.nein(self.anlegen_kopie(name="coaseAI"), "produkt_nicht_aus_geruest")
        self.nein(self.anlegen_kopie(name="frei"), "produkt_nicht_aus_geruest")
        with self.als("stabs-agent"):
            self.nein(integration.produkt_anlegen_mensch("gruender", "organisation", aus_geruest=True), "nur_mensch_im_eigenen_terminal")
        kern.konfiguration_setzen(git_email="")
        self.nein(self.anlegen_kopie(), "keine_git_identitaet")
        kern.konfiguration_setzen(git_email="firma@example.invalid")
        self.ok(self.anlegen_kopie())
        self.nein(self.anlegen_kopie(), "produkt_vorhanden")

    def test_gerust_ohne_commit_und_git_fehler_lassen_nichts_zurueck(self):
        echt = integration._git

        def kaputt(ordner, *teile):
            if "fetch" in teile:
                return subprocess.CompletedProcess(teile, 1, "", "kaputt")
            return echt(ordner, *teile)

        with mock.patch.object(integration, "_git", side_effect=kaputt):
            self.nein(self.anlegen_kopie(), "git_fehler")
        self.assertFalse((self.home / "produkte" / "organisation").exists())
        with mock.patch.object(integration, "_git", side_effect=lambda ordner, *teile: subprocess.CompletedProcess(teile, 1, "", "") if "rev-parse" in teile else echt(ordner, *teile)):
            self.nein(self.anlegen_kopie(), "geruest_ohne_commit")
        self.assertFalse((self.home / "produkte" / "organisation").exists())

    def test_cli(self):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(["produkt", "anlegen", "organisation", "--aus-geruest", "--mensch", "gruender"])
        self.assertEqual(code, 0, ausgabe.getvalue())
        self.assertTrue(ausgabe.getvalue().startswith("DECIDED"))

    def test_team_arbeitet_in_der_kopie_mit_pflichtpruefung(self):
        """Ein Team mit `produkte: [organisation]` bekommt den Arbeitsbaum in der Kopie ohne Angabe des Produkts, und die Pflichtprüfung der Modellzeile hängt an."""
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = ["organisation"]
        schreibe_json(kern.modell_pfad(), m)
        self.ok(self.anlegen_kopie())
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            daten = self.ok(backlog.arbeitsbaum_anlegen(story, fence))
            self.nein(backlog.arbeitsbaum_anlegen(story, fence, "coaseAI"), "produkt_nicht_im_team")
        self.assertEqual(daten["ordner"], f"werkstatt/{story}/organisation")
        self.assertEqual(self.git(self.home / daten["ordner"], "rev-parse", "HEAD"), self.stand)
        pflicht = prueflauf.pflicht([{"produkt": "organisation"}], kern.modell())
        self.assertEqual([(k["schluessel"], k["produkt"]) for k in pflicht], [("pflicht:unittest", "organisation")])

    def test_team_ohne_produkte_bekommt_die_kopie_nicht(self):
        """Eintrag 052: Ein Produkt aus dem Gerüst bekommt nur ein Team, das es in `produkte` nennt, auch nicht bei automatischer Wahl.
        A1 ohne das Feld bekommt `organisation` nicht; nennt A1 es (so wie O1 im Modell), bekommt es den Arbeitsbaum."""
        self.ok(self.anlegen_kopie())
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            antwort = self.nein(backlog.arbeitsbaum_anlegen(story, fence, "organisation"), "produkt_nicht_im_team")
            self.assertEqual(antwort["daten"]["erlaubt"], [])
            self.assertEqual(self.nein(backlog.arbeitsbaum_anlegen(story, fence), "produkt_fehlt")["daten"]["produkte"], [])
        self.ok(self.anlegen(name="frei"))
        with self.als("a1-autor-1"):
            antwort = self.nein(backlog.arbeitsbaum_anlegen(story, fence, "organisation"), "produkt_nicht_im_team")
            self.assertEqual(antwort["daten"]["erlaubt"], ["frei"])
            self.assertEqual(self.ok(backlog.arbeitsbaum_anlegen(story, fence))["ordner"], f"werkstatt/{story}/frei")
        self.assertFalse((self.home / "werkstatt" / story / "organisation").exists())
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = ["frei", "organisation"]
        schreibe_json(kern.modell_pfad(), m)
        with self.als("a1-autor-1"):
            daten = self.ok(backlog.arbeitsbaum_anlegen(story, fence, "organisation"))
        self.assertEqual(daten["ordner"], f"werkstatt/{story}/organisation")
        self.assertEqual(self.git(self.home / daten["ordner"], "rev-parse", "HEAD"), self.stand)

    def test_pruefen_nennt_den_weg(self):
        hinweis = cli._produkte()["info"]
        self.assertIn("ohne Produktordner: coaseAI, organisation", hinweis)
        self.assertIn("Kopie des Gerüsts anlegen: ./firma produkt anlegen organisation --aus-geruest --mensch gruender", hinweis)
        self.assertNotIn("anlegen coaseAI", hinweis)
        self.ok(self.anlegen_kopie())
        self.assertNotIn("--aus-geruest", cli._produkte()["info"])
