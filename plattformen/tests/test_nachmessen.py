"""S-707: Nachmessen nach Wirkung. Für einen neuen Commit einer Story misst die Plattform nur die Pflicht-Suiten neu, deren Pfade (`suiten_pfade`) der Diff gegen
den letzten ganz grünen Commit derselben Story berührt, übernimmt die übrigen mit Verweis und misst im Zweifel alles. Echte temporäre git-Repos, nur die
Sandbox ist ersetzt."""
import ast
import re
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, schreibe_json
from test_messlauf import DREI, GRUEN, MessTest, modell_mit_messen
from test_zustimmung import GIT_ICH

import integration
import kern
import messlauf
import prueflauf
import zustimmung

AUTOR = "a1-autor-1"
PRODUKT_ORG = zustimmung.ORG_PRODUKT
# unittest: mandates und teile/a; org-plattform: teile/b; org-bootstrap: teile/c und teile/a. DREI = [unittest, org-plattform, org-bootstrap].
PFADE = {"unittest": ["mandates/*.md", "teile/a/*"], "org-plattform": ["teile/b/*"], "org-bootstrap": ["teile/c/*", "teile/a/*"]}


def modell_mit_pfaden(zusatz=()):
    """Das Fixture-Modell mit `suiten_pfade`; `zusatz`: Muster, die jede Suite zusätzlich nennt."""
    m = modell_mit_messen()
    m["platforms"]["produkt_pruefungen"][0]["suiten_pfade"] = {k: v + list(zusatz) for k, v in PFADE.items()}
    return m


class NachmessenTest(MessTest):
    def setUp(self):
        super().setUp()
        schreibe_json(kern.modell_pfad(), modell_mit_pfaden())

    def messen(self, story, pruefung=""):
        """Anfordern und jeden angeforderten Lauf grün ausführen. Liefert die Antwort."""
        antwort = self.ok(self.anfordern(AUTOR, story, pruefung))
        for lauf in antwort["angefordert"]:
            with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN):
                self.ok(messlauf.ausfuehren(lauf["id"]))
        return antwort

    def basis(self):
        """Story mit einem ganz grün gemessenen ersten Commit. Liefert (story, ordner, commit, {prüfung: ML})."""
        story, ordner, commit = self.mit_baum()
        antwort = self.messen(story)
        self.assertEqual([a["pruefung"] for a in antwort["angefordert"]], DREI)
        self.assertNotIn("uebernommen", antwort)
        return story, ordner, commit, {a["pruefung"]: a["id"] for a in antwort["angefordert"]}

    @staticmethod
    def lage(antwort):
        """(neu gemessene Prüfungen, {übernommene Prüfung: Verweis})."""
        return [a["pruefung"] for a in antwort["angefordert"]], {u["pruefung"]: u["uebernommen_von"] for u in antwort.get("uebernommen", [])}


class Wirkung(NachmessenTest):
    def test_nur_beruehrte_suiten_neu_gemessen_uebrige_mit_verweis_uebernommen(self):
        story, ordner, erster, laeufe = self.basis()
        neu = self.committen(ordner, {"teile/a/eins.md": "eins\n"})
        antwort = self.ok(self.anfordern(AUTOR, story))
        self.assertEqual(self.lage(antwort), (["unittest", "org-bootstrap"], {"org-plattform": laeufe["org-plattform"]}))
        kopie = antwort["uebernommen"][0]
        self.assertEqual((kopie["commit"], kopie["verglichen_mit"]), (neu, erster))
        zeile = self.zeile(kopie["id"])
        self.assertEqual((zeile["zustand"], zeile["commit_hash"], zeile["ursprung"], zeile["definition"], zeile["umfeld"]),
                         ("gruen", neu, laeufe["org-plattform"], "", ""))
        self.assertEqual([(n["daten"]["id"], n["daten"]["ursprung"], n["daten"]["basis"]) for n in self.kette() if n["art"] == "messlauf.uebernommen"],
                         [(kopie["id"], laeufe["org-plattform"], erster)])
        with self.als(AUTOR):
            liste = {z["id"]: z for z in self.ok(messlauf.messlaeufe(story))["messlaeufe"]}
        self.assertEqual(liste[kopie["id"]]["uebernommen_von"], laeufe["org-plattform"])
        self.assertTrue(liste[kopie["id"]]["nicht_schlussmessung"])
        self.assertNotIn("uebernommen_von", liste[laeufe["org-plattform"]])
        self.assertNotIn("umfeld", liste[kopie["id"]])
        with kern.lesen() as db:
            self.assertIn(f"übernommen von {laeufe['org-plattform']}", messlauf.hinweis(db, story))

    def test_vergleich_mit_letztem_ganz_gruenen_commit_derselben_story(self):
        story, ordner, erster, laeufe = self.basis()
        self.committen(ordner, {"teile/b/ungemessen.md": "b\n"})  # dieser Stand wird nie gemessen, ist also keine Basis
        self.committen(ordner, {"teile/c/drei.md": "c\n"})
        antwort = self.ok(self.anfordern(AUTOR, story))
        self.assertEqual(self.lage(antwort), (["org-plattform", "org-bootstrap"], {"unittest": laeufe["unittest"]}))
        self.assertEqual(antwort["uebernommen"][0]["verglichen_mit"], erster)

    def test_uebernommene_zaehlen_als_gruen_verweis_zeigt_auf_den_gemessenen_lauf(self):
        """D-278."""
        story, ordner, _, laeufe = self.basis()
        zweiter = self.committen(ordner, {"teile/a/eins.md": "eins\n"})
        zwei = {a["pruefung"]: a["id"] for a in self.messen(story)["angefordert"]}
        self.committen(ordner, {"teile/c/drei.md": "c\n"})
        antwort = self.ok(self.anfordern(AUTOR, story))
        self.assertEqual(self.lage(antwort), (["org-bootstrap"], {"unittest": zwei["unittest"], "org-plattform": laeufe["org-plattform"]}))
        self.assertEqual({u["verglichen_mit"] for u in antwort["uebernommen"]}, {zweiter})

    def test_alles_uebernommen_und_einzelne_pruefung(self):
        story, ordner, _, laeufe = self.basis()
        self.committen(ordner)  # leerer Commit: kein Pfad berührt
        eins = self.ok(self.anfordern(AUTOR, story, "org-plattform"))
        self.assertEqual(self.lage(eins), ([], {"org-plattform": laeufe["org-plattform"]}))
        self.assertEqual(eins["hinweis"], messlauf.HINWEIS_ALLES_UEBERNOMMEN)
        self.nein(self.anfordern(AUTOR, story, "org-plattform"), "schon_gemessen")
        self.assertEqual(self.lage(self.ok(self.anfordern(AUTOR, story))), ([], {p: laeufe[p] for p in ("unittest", "org-bootstrap")}))

    def test_messplan_uebernimmt_und_liefert_nur_angeforderte_laeufe(self):
        story, ordner, _, _ = self.basis()
        neu = self.committen(ordner, {"teile/b/zwei.md": "b\n"})
        plan = [(PRODUKT_ORG, neu, pid, []) for pid in DREI]
        m = kern.modell()
        vorlage = messlauf.nachmess_vorlage(story, plan, m)
        with kern.transaktion() as db:
            angefordert = messlauf.messplan_anstossen(db, m, self.eintrag_in(db, story), AUTOR, plan, vorlage)
            stand = messlauf.messplan_stand(db, plan)
        self.assertEqual([a["pruefung"] for a in angefordert], ["org-plattform"])
        self.assertEqual((stand["rot"], [f[2] for f in stand["fehlt"]]), ([], ["org-plattform"]))  # angefordert ist noch kein Ergebnis

    @staticmethod
    def eintrag_in(db, story):
        return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())


class Alles(NachmessenTest):
    def alles(self, story):
        self.assertEqual(self.lage(self.ok(self.anfordern(AUTOR, story))), (DREI, {}))

    def test_negativ_datei_ohne_suite_misst_alles(self):
        story, ordner, _, _ = self.basis()
        self.committen(ordner, {"teile/b/zwei.md": "b\n", "ohne/suite.md": "x\n"})
        self.alles(story)

    def test_negativ_geruest_misst_alles(self):
        """Plattform-Code und Testgerüst, auch wenn `suiten_pfade` sie einer Suite zuschreibt."""
        schreibe_json(kern.modell_pfad(), modell_mit_pfaden(["plattformen/*", "plattformen/tests/*"]))
        for pfad in ("plattformen/kern.py", "plattformen/tests/hilfe.py", "plattformen/tests/zuordnung.json"):
            with self.subTest(pfad=pfad):
                self.assertIsNone(messlauf.beruehrte_suiten([(pfad, ("000000", "100644"))], {k: ["plattformen/*", "plattformen/tests/*"] for k in DREI}, DREI))
        story, ordner, erster, _ = self.basis()
        neu = self.committen(ordner, {"plattformen/tests/hilfe.py": "x = 707\n"})  # das Fixture-Repo führt die Datei schon
        self.assertEqual(self.git(ordner, "diff", "--name-only", erster, neu), "plattformen/tests/hilfe.py")
        self.alles(story)

    def test_negativ_suitendefinition_misst_alles(self):
        schreibe_json(kern.modell_pfad(), modell_mit_pfaden(["model/*"]))
        story, ordner, _, _ = self.basis()
        self.committen(ordner, {"model/testkarte.yaml": "bereiche: []\n"})
        self.alles(story)

    def test_negativ_geaenderte_laufende_definition_misst_alles(self):
        story, ordner, _, _ = self.basis()
        m = modell_mit_pfaden()
        for pruefung in m["platforms"]["pruefungen"]:
            if pruefung["id"] in DREI:
                pruefung["zeitlimit_s"] += 1
        schreibe_json(kern.modell_pfad(), m)
        self.committen(ordner)
        self.alles(story)

    def test_negativ_pruefumgebung_misst_alles(self):
        """Die Sperrdatei im Diff, und eine neu gesperrte Prüfumgebung ohne Diff."""
        m = modell_mit_pfaden(["model/*"])
        for pruefung in m["platforms"]["pruefungen"]:
            if pruefung["id"] in DREI:
                pruefung["umgebung"], pruefung["befehl"][0] = "pruefumgebung", "python3"
        schreibe_json(kern.modell_pfad(), m)
        sperre = kern.geruest() / "model" / "pruefumgebung.txt"
        sperre.parent.mkdir(parents=True, exist_ok=True)
        sperre.write_text("# Stand 1\n", encoding="utf-8")
        story, ordner, _, _ = self.basis()
        with self.subTest(fall="ohne Änderung übernimmt die Plattform"):
            self.committen(ordner)
            self.assertEqual(len(self.ok(self.anfordern(AUTOR, story))["uebernommen"]), 3)
        with self.subTest(fall="Sperrdatei im Diff"):
            self.committen(ordner, {"model/pruefumgebung.txt": "# Stand 2\n"})
            self.assertEqual(self.lage(self.messen(story)), (DREI, {}))
        with self.subTest(fall="Prüfumgebung der Plattform neu gesperrt"):
            sperre.write_text("# Stand 2\n", encoding="utf-8")
            self.committen(ordner)
            self.alles(story)

    def test_negativ_lauf_ohne_umfeld_wird_nie_uebernommen(self):
        story, ordner, _, laeufe = self.basis()
        self.setzen(laeufe["org-plattform"], umfeld="")  # Bestand vor Schritt 020
        self.committen(ordner, {"teile/a/eins.md": "eins\n"})
        self.alles(story)

    def test_negativ_roter_lauf_an_der_basis_und_ohne_suiten_pfade_misst_alles(self):
        story, ordner, _, laeufe = self.basis()
        self.committen(ordner)
        with self.subTest(fall="ohne suiten_pfade"):
            neu = self.git(ordner, "rev-parse", "HEAD")
            self.assertEqual(messlauf.nachmess_vorlage(story, [(PRODUKT_ORG, neu, p, []) for p in DREI], modell_mit_messen()), {})
        with self.subTest(fall="Basis nicht ganz grün"):
            self.setzen(laeufe["unittest"], zustand="rot", grund="exit 1")
            self.assertEqual(messlauf.nachmess_vorlage(story, [(PRODUKT_ORG, neu, p, []) for p in DREI], kern.modell()), {})

    def test_negativ_gruener_lauf_fremder_commit_nicht_uebernommen(self):
        story, ordner, _, laeufe = self.basis()
        for kennung in laeufe.values():
            self.setzen(kennung, story="S-999")  # grün, aber an einem Commit einer fremden Story
        self.committen(ordner, {"teile/a/eins.md": "eins\n"})
        self.alles(story)


class Einarbeiten(NachmessenTest):
    def test_einarbeiten_zaehlt_als_diff_gegen_zusammengefuehrten_stand(self):
        story, ordner, erster, laeufe = self.basis()
        self.committen(self.repo, {"teile/b/main.md": "vom Hauptzweig\n"}, "Hauptzweig")
        self.git(ordner, *GIT_ICH, "merge", "--quiet", "--no-ff", "-m", "main eingearbeitet", integration.hauptzweig(PRODUKT_ORG))
        antwort = self.ok(self.anfordern(AUTOR, story))
        self.assertEqual(self.lage(antwort), (["org-plattform"], {p: laeufe[p] for p in ("unittest", "org-bootstrap")}))
        self.assertEqual({u["verglichen_mit"] for u in antwort["uebernommen"]}, {erster})
        self.assertEqual({a["commit"] for a in antwort["angefordert"]}, {self.git(ordner, "rev-parse", "HEAD")})


class Zustimmen(NachmessenTest):
    def test_negativ_zustimmen_uebernimmt_keinen_uebernommenen_lauf(self):
        story, ordner, _, _ = self.basis()
        neu = self.committen(ordner, {"teile/a/eins.md": "eins\n"})
        self.assertEqual(list(self.lage(self.messen(story))[1]), ["org-plattform"])
        grund, daten = zustimmung._tests_vor_zustimmung(neu, kern.modell(), {"id": "unternehmensarchitekt"})
        self.assertEqual((grund, daten["ausstehend"]), ("tests_ausstehend", ["org-plattform"]))


class EchteZuordnung(unittest.TestCase):
    """Die Daten in model/platforms.yaml dieses Repos."""
    WURZEL = PLATTFORMEN_ORDNER.parent

    def modell(self):
        import yaml  # Ohne PyYAML ist der Test rot, nicht übersprungen (feste Testbasis).
        return {"platforms": yaml.safe_load((self.WURZEL / "model" / "platforms.yaml").read_text(encoding="utf-8"))}

    def beruehrt(self, pfad):
        m = self.modell()
        return messlauf.beruehrte_suiten([(pfad, ("100644", "100644"))], messlauf.suiten_pfade(m, PRODUKT_ORG), prueflauf.vor_zustimmung(m)[PRODUKT_ORG])

    def test_jede_pflicht_suite_hat_pfade(self):
        m = self.modell()
        self.assertEqual(sorted(messlauf.suiten_pfade(m, PRODUKT_ORG)), sorted(prueflauf.vor_zustimmung(m)[PRODUKT_ORG]))

    def test_beispiele(self):
        ohne_erste = {"org-modell", "org-plattform-2", "org-bootstrap"}
        for pfad in ("plattformen/OFFEN.md", "plattformen/tests/test_nachmessen.py", "bootstrap/tests/test_spawn.py"):
            with self.subTest(pfad=pfad):
                self.assertEqual(self.beruehrt(pfad), ohne_erste)
        for pfad in ("plattformen/tests/test_backlog.py", "plattformen/tests/test_prueflauf.py"):
            with self.subTest(pfad=pfad):
                self.assertEqual(self.beruehrt(pfad), ohne_erste | {"org-plattform"})
        for pfad in ("plattformen/werkstatt.py", "model/platforms.yaml", "model/testkarte.yaml", "model/pruefumgebung.txt", "plattformen/tests/hilfe.py",
                     "plattformen/tests/abdeckung_zuordnung.json", "bootstrap/tests/bootstrap_hilfe.py", "paket/manifest.txt", "mandates/o1-organisation.md",
                     "operator/uebergabe/linter/lint_model.py", "README.md"):
            with self.subTest(pfad=pfad):
                self.assertIsNone(self.beruehrt(pfad))

    def test_negativ_link_misst_alles(self):
        self.assertIsNone(messlauf.beruehrte_suiten([("plattformen/OFFEN.md", ("100644", "120000"))], {"a": ["plattformen/*.md"]}, ["a"]))

    def test_importe_der_ersten_plattform_suite_sind_zugeordnet(self):
        """Jedes Testmodul, das org-plattform direkt oder mittelbar importiert (auch über das Testgerüst), verlangt bei Änderung org-plattform."""
        ordner = PLATTFORMEN_ORDNER / "tests"
        importe = {}
        for datei in ordner.glob("*.py"):
            namen = set()
            for knoten in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
                if isinstance(knoten, ast.Import):
                    namen |= {a.name for a in knoten.names}
                elif isinstance(knoten, ast.ImportFrom) and knoten.module:
                    namen.add(knoten.module)
            importe[datei.stem] = namen
        offen = [n for n in importe if not n.startswith("test_") or re.match(r"test_[a-j]", n)]
        erreicht = set(offen)
        while offen:
            for name in importe[offen.pop()] & set(importe):
                if name not in erreicht:
                    erreicht.add(name)
                    offen.append(name)
        fehlen = [n for n in sorted(erreicht) if n.startswith("test_") and "org-plattform" not in self.beruehrt(f"plattformen/tests/{n}.py")]
        self.assertEqual(fehlen, [])


if __name__ == "__main__":
    unittest.main()
