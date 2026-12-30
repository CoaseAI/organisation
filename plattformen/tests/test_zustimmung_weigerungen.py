"""S-653 (Messzeit senken, Teil c): aus `test_zustimmung.py` unverändert hierher verschoben, damit keine Testdatei die Dauer der Suite bestimmt:
Weigerungen, Kette und Tests vor der Zustimmung. Basisklasse und Hilfen bleiben in `test_zustimmung.py`.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie `test_zustimmung.py`.
"""
import shutil
from unittest import mock

from hilfe import schreibe_json
from test_zustimmung import GIT_ICH, VOR_ZUSTIMMUNG, ZustimmungTest, modell_mit_o

import backlog
import kern
import prueflauf
import takt
import zustimmung


class Weigerungen(ZustimmungTest):
    def test_nur_architekt(self):
        commit = self.version({"mandates/a1.md": "# neu\n"})
        for agent in ("stabs-agent", "o1-po", "einheit-o-po"):
            with self.subTest(agent=agent):
                self.nein(self.zustimmen(commit, agent=agent), "nur_architekt")
        with self.als("unternehmensarchitekt"):
            self.nein(zustimmung.zustimmen(commit, " "), "pflichtfeld_leer:begruendung")
            self.nein(zustimmung.zustimmen("", "x"), "pflichtfeld_leer:version")

    def test_produkt_unbekannt(self):
        shutil.rmtree(self.repo)
        self.nein(self.zustimmen("main"), "produkt_unbekannt")

    def test_version_ungueltig_und_unbekannt(self):
        for version in ("-x", "a b", "main@{1}", "x" * 120):
            with self.subTest(version=version):
                self.nein(self.zustimmen(version), "version_ungueltig")
        self.nein(self.zustimmen("deadbeef"), "version_unbekannt")
        self.nein(self.zustimmen("org-v9"), "version_unbekannt")

    def test_nicht_im_hauptzweig(self):
        self.git(self.repo, "checkout", "--quiet", "-b", "neben")
        (self.repo / "x.md").write_text("x\n", encoding="utf-8")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "neben")
        neben = self.git(self.repo, "rev-parse", "HEAD")
        self.git(self.repo, "checkout", "--quiet", "main")
        self.nein(self.zustimmen(neben), "nicht_im_hauptzweig")
        self.git(self.repo, "checkout", "--quiet", "--detach", "main")
        self.nein(self.zustimmen(self.start), "kein_hauptzweig")

    def test_nicht_abgenommen(self):
        self.nein(self.zustimmen(self.version({"mandates/a1.md": "# a\n"}, status="geprueft_aussen")), "version_nicht_abgenommen")
        self.nein(self.zustimmen(self.version({"mandates/a1.md": "# b\n"}, abnehmer="a1-po")), "version_nicht_abgenommen")
        self.nein(self.zustimmen(self.version({"mandates/a1.md": "# c\n"}, team="A1", abnehmer="a1-po")), "version_nicht_abgenommen")

    def test_pflichtpruefung(self):
        commit = self.version({"mandates/a1.md": "# a\n"}, pflicht="rot")
        self.nein(self.zustimmen(commit), "pflichtpruefung_fehlt")
        commit = self.version({"mandates/a1.md": "# b\n"}, pflicht_commit=self.start)
        antwort = self.nein(self.zustimmen(commit), "pflichtpruefung_fehlt")
        self.assertEqual(antwort["daten"]["kriterien"], ["pflicht:unittest"])
        m = modell_mit_o()
        m["platforms"]["produkt_pruefungen"][0]["pruefungen"] = []
        schreibe_json(kern.modell_pfad(), m)
        self.nein(self.zustimmen(commit), "ohne_pflichtpruefung")

    def test_eigene_aenderung(self):
        self.nein(self.zustimmen(self.version({"mandates/a1.md": "# a\n"}, ut="unternehmensarchitekt")), "eigene_aenderung")
        self.nein(self.zustimmen(self.version({"mandates/a1.md": "# b\n"}, ersteller="unternehmensarchitekt")), "eigene_aenderung")
        # Nur eine frühere Story im Verlauf stammt vom Architekten: Auch dann nicht.
        self.nein(self.zustimmen(self.version({"mandates/a1.md": "# c\n"})), "eigene_aenderung")

    def test_fremde_story_im_verlauf(self):
        self.version({"mandates/a1.md": "# A1\n"}, team="A1", abnehmer="a1-po", ersteller="a1-po", ut="a1-autor-1")
        antwort = self.nein(self.zustimmen(self.version({"mandates/a1.md": "# O1\n"})), "version_mit_fremder_story")
        self.assertEqual(antwort["daten"]["stories"], ["S-1"])

    def test_version_nicht_erhoeht_und_unlesbar(self):
        self.nein(self.zustimmen(self.version({"mandates/a1.md": "# a\n"}, version="0.11.0")), "version_nicht_erhoeht")
        self.nein(self.zustimmen(self.version({"mandates/a1.md": "# b\n"}, version="0.10.9")), "version_nicht_erhoeht")
        antwort = self.nein(self.zustimmen(self.version({"model/organisation.yaml": "id: coaseai\n"}, version=None)), "version_unlesbar")
        self.assertEqual(antwort["daten"]["seite"], "neu")

    def test_keine_aenderung(self):
        commit = self.version(version=None)
        self.assertNotEqual(commit, self.start)
        self.nein(self.zustimmen(commit), "keine_aenderung")

    def test_geruest_unlesbar(self):
        commit = self.version({"mandates/a1.md": "# neu\n"})
        shutil.rmtree(self.geruest / ".git")
        self.nein(self.zustimmen(commit), "geruest_unlesbar")

    def test_basis_nicht_im_produkt(self):
        """B-K2: Nach einem Update steht geruest/ auf einem Commit, der nicht im Produkt steckt (OFFEN e052-3)."""
        commit = self.version({"mandates/a1.md": "# neu\n"})
        (self.geruest / "mandates" / "a1.md").write_text("# Update\n", encoding="utf-8")
        self.git(self.geruest, *GIT_ICH, "commit", "--quiet", "-am", "Update")
        antwort = self.nein(self.zustimmen(commit), "basis_nicht_im_produkt")
        self.assertIn("e052-3", antwort["daten"]["ersatz"])


FREMD = {"team": "A1", "abnehmer": "a1-po", "ersteller": "a1-po", "ut": "a1-autor-1"}

# S-1681: je Eintrag der Sperrliste mindestens ein Pfad.
GESPERRT = (
    "mandates/o1.md", "policies/security-policy.md", "model/policies/unumstoesslich.yaml", "model/principles.yaml", "model/exceptions.yaml", "model/gates/A.yaml",
    "model/rahmen-stabs-agent.yaml", "model/agents/x.yaml", "model/blueprints/x.yaml", "model/teams/O1.yaml", "model/units/O.yaml", "model/codes.yaml",
    "model/relationships/r.yaml", "model/norms/n.yaml", "model/verantwortung.yaml", "model/mandatsblock.json", "plattformen/mandatsblock.py",
    "unternehmensmodell/README.md", "decisions/system/e.md", "adr/0004-x.md", "legal/x.md", "beirat/x.md", "playbooks/x.md", "templates/gruendung/x.md",
    "templates/blueprint-a/x.md", "operator/skills/s/SKILL.md", "operator/CLAUDE-entwurf.md", "bootstrap/repo-inhalt-und-sicherung.md", "bootstrap/vorlagen/x.md",
    "README.md",
    "CLAUDE.md", "plattformen/CLAUDE.md", "plattformen/x/CLAUDE.local.md", "model/AGENTS.md", "plattformen/.mcp.json", ".claude/settings.json",
    "bootstrap/x/.claude/settings.json",
    "mandates/unternehmensarchitekt.md", "model/agents/unternehmensarchitekt.yaml", "model/blueprints/unternehmensarchitekt.yaml",
    "operator/skills/coase-architect/SKILL.md", "mandates/stabs-agent.md", "model/agents/stabs-agent.yaml", "model/blueprints/stabs-agent.yaml",
    "plattformen/zustimmung.py", "plattformen/tests/test_zustimmung.py", "plattformen/tests/test_zustimmung_ausserhalb.py",
    "plattformen/tests/test_zustimmung_weigerungen.py", "plattformen/tests/test_zustimmung_neu.py",
)
FREI = ("CHANGELOG.md", "plattformen/backlog.py", "plattformen/SCHNITTSTELLEN.md", "plattformen/tests/test_backlog.py", "model/platforms.yaml",
        "bootstrap/README.md", "operator/README.md", "templates/entscheidung.md")


class FremdeStory(ZustimmungTest):
    """S-1681 (Wortlaut des Gründers vom 27.12.2026): Stories anderer Einheiten im Verlauf der Version."""

    def kopf(self, **rest):
        """Die Version selbst: eine Story von O1 auf dem Stand davor."""
        return self.version({"plattformen/README.md": "# O1\n"}, frisch=False, **rest)

    def gesperrt(self, ursache, commit=None):
        daten = self.nein(self.zustimmen(commit or self.kopf()), "version_mit_fremder_story")["daten"]
        self.assertEqual((daten["stories"], daten["ursachen"]), (["S-1"], {"S-1": ursache}))
        return daten

    def test_a_fremde_story_mit_abnahme_und_pruefzelle(self):
        self.version({"bootstrap/README.md": "# A1\n"}, version=None, **FREMD)
        self.assertEqual(self.ok(self.zustimmen(self.kopf()))["ergebnis"], "zugestimmt")

    def test_a_schritt_aus_integrieren(self):
        commit = self.version({"bootstrap/README.md": "# A1\n"}, version=None, nachweis=False, **FREMD)
        kern.nachweis("integration.vorspulen", {"story": "S-1", "produkte": [{"produkt": "organisation", "zweig": "main", "alt": self.start, "neu": commit}],
                                               "schon_drin": []}, akteur="mensch:gruender")
        self.assertEqual(self.ok(self.zustimmen(self.kopf()))["ergebnis"], "zugestimmt")

    def test_b_falscher_abnehmer(self):
        self.version({"bootstrap/README.md": "# A1\n"}, version=None, **{**FREMD, "abnehmer": "o1-po"})
        self.gesperrt("abnehmer")

    def test_c_ohne_pruefzelle(self):
        self.version({"bootstrap/README.md": "# A1\n"}, version=None, **FREMD)
        with kern.transaktion() as db:
            db.execute("DELETE FROM pruefungen WHERE eintrag = 'S-1' AND stufe = 'aussen'")
        self.gesperrt("ohne_pruefzelle")

    def test_c_pruefzelle_nur_in_frueherer_runde(self):
        self.version({"bootstrap/README.md": "# A1\n"}, version=None, **FREMD)
        with kern.transaktion() as db:
            db.execute("UPDATE pruefungen SET runde = 0 WHERE eintrag = 'S-1' AND stufe = 'aussen'")
        self.gesperrt("ohne_pruefzelle")

    def test_d_einheit_o_wie_bisher(self):
        self.version({"mandates/a1.md": "# O1 früher\n"}, version=None)
        self.assertEqual(self.ok(self.zustimmen(self.kopf()))["ergebnis"], "zugestimmt")

    def test_d_einheit_o_mit_falschem_abnehmer(self):
        self.version({"bootstrap/README.md": "# O1\n"}, version=None, abnehmer="einheit-o-po")
        self.gesperrt("abnehmer")

    def test_e_mandat(self):
        self.version({"mandates/a1.md": "# A1\n"}, version=None, **FREMD)
        self.assertEqual(self.gesperrt("gesperrte_pfade")["pfade"], {"S-1": ["mandates/a1.md"]})

    def test_e_richtlinie_geloescht(self):
        self.version({"model/policies/unvereinbarkeiten.yaml": None}, version=None, **FREMD)
        self.assertEqual(self.gesperrt("gesperrte_pfade")["pfade"], {"S-1": ["model/policies/unvereinbarkeiten.yaml"]})

    def test_e_mandat_umbenannt(self):
        self.version({"mandates/a1.md": None, "bootstrap/a1.md": "# Mandat A1\n"}, version=None, **FREMD)
        self.assertEqual(self.gesperrt("gesperrte_pfade")["pfade"], {"S-1": ["mandates/a1.md"]})

    def test_f_diese_regel(self):
        self.version({"plattformen/zustimmung.py": "x = 2\n"}, version=None, **FREMD)
        self.assertEqual(self.gesperrt("gesperrte_pfade")["pfade"], {"S-1": ["plattformen/zustimmung.py"]})

    def test_f_tests_dieser_regel(self):
        self.version({"plattformen/tests/test_zustimmung.py": "x = 2\n"}, version=None, **FREMD)
        self.assertEqual(self.gesperrt("gesperrte_pfade")["pfade"], {"S-1": ["plattformen/tests/test_zustimmung.py"]})

    def test_ohne_eigenen_schritt_gesperrt(self):
        """Kam der Stand mit dem Schritt einer anderen Story in den Hauptzweig, ist unbekannt, was die fremde Story geändert hat."""
        commit = self.version({"bootstrap/README.md": "# A1\n"}, version=None, nachweis=False, **FREMD)
        kern.nachweis("backlog.abnehmen", {"id": "S-99", "ebene": "story", "notiz": "",
                                           "hauptzweig": [{"produkt": "organisation", "zweig": "main", "alt": self.start, "neu": commit}]}, akteur="o1-po")
        self.gesperrt("ohne_nachweis")

    def commit_von_s1(self, commit):
        kern.nachweis("backlog.commit_erstellen", {"story": "S-1", "produkt": "organisation", "commit": commit}, akteur="a1-autor-1")

    def test_eigene_commits_im_eigenen_schritt(self):
        commit = self.version({"bootstrap/README.md": "# A1\n"}, version=None, **FREMD)
        self.commit_von_s1(commit)
        self.commit_von_s1("f" * 40)  # verworfener Stand einer früheren Runde, steckt nicht in der Version
        self.assertEqual(self.ok(self.zustimmen(self.kopf()))["ergebnis"], "zugestimmt")

    def test_leerer_eigener_schritt_nach_buendel_gesperrt(self):
        """Das Mandat kam mit dem Schritt einer anderen Story (Bündel) in den Hauptzweig. Die Abnahme von S-1 schreibt danach einen Schritt mit alt == neu."""
        commit = self.version({"mandates/a1.md": "# A1\n"}, version=None, nachweis=False, **FREMD)
        self.commit_von_s1(commit)
        for story, alt in (("S-99", self.start), ("S-1", commit)):
            kern.nachweis("backlog.abnehmen", {"id": story, "ebene": "story", "notiz": "",
                                               "hauptzweig": [{"produkt": "organisation", "zweig": "main", "alt": alt, "neu": commit}]}, akteur="o1-po")
        self.gesperrt("ohne_nachweis")

    def test_rest_im_eigenen_schritt_nach_buendel_gesperrt(self):
        """Wie oben, S-1 bringt danach noch einen harmlosen Commit selbst ein: Der verdeckt den ersten nicht."""
        erster = self.version({"mandates/a1.md": "# A1\n"}, version=None, nachweis=False, **FREMD)
        (self.repo / "bootstrap" / "README.md").parent.mkdir(exist_ok=True)
        (self.repo / "bootstrap" / "README.md").write_text("# Rest\n", encoding="utf-8")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "Rest")
        zweiter = self.git(self.repo, "rev-parse", "HEAD")
        for commit in (erster, zweiter):
            self.commit_von_s1(commit)
        with kern.transaktion() as db:
            db.execute("UPDATE berichtsstaende SET commit_hash = ? WHERE story = 'S-1'", (zweiter,))
        for story, alt, neu in (("S-99", self.start, erster), ("S-1", erster, zweiter)):
            kern.nachweis("backlog.abnehmen", {"id": story, "ebene": "story", "notiz": "",
                                               "hauptzweig": [{"produkt": "organisation", "zweig": "main", "alt": alt, "neu": neu}]}, akteur="o1-po")
        self.gesperrt("ohne_nachweis")

    @staticmethod
    def baum(*pfade, sha="1", modus="100644"):
        """Ein Baum, in dem alle Ordner auf oberster Ebene schon stehen, damit allein der Eintrag der Liste sperrt."""
        ordner = {p.split("/")[0] for p in (*GESPERRT, *FREI) if "/" in p}
        return {**{f"{o}/bleibt": ("100644", "0") for o in ordner}, **{p: (modus, sha) for p in pfade}}

    def test_sperrliste_je_eintrag_und_art(self):
        for pfad in GESPERRT:
            for art, alt, neu in (("neu", self.baum(), self.baum(pfad)), ("geaendert", self.baum(pfad), self.baum(pfad, sha="2")),
                                  ("geloescht", self.baum(pfad), self.baum()), ("umbenannt", self.baum(pfad), self.baum("plattformen/anders.txt"))):
                with self.subTest(pfad=pfad, art=art):
                    self.assertEqual(zustimmung._gesperrte_pfade(alt, neu), [pfad])

    def test_sperrliste_ohne_luecke_im_test(self):
        for muster in zustimmung.SPERRE_FREMD:
            with self.subTest(muster=str(muster)):
                self.assertTrue(any(zustimmung._passt(p, muster, gross_klein=False) for p in GESPERRT))

    def test_freie_pfade(self):
        self.assertEqual(zustimmung._gesperrte_pfade(self.baum(), self.baum(*FREI)), [])

    def test_im_zweifel_gesperrt(self):
        for pfad in ("Mandates/a.md", "plattformen/Zustimmung.py", "plattformen/zu\u017ftimmung.py", "plattformen/ü.md", "plattformen/a\nb.md",
                     "plattformen\\x.md", "neuer-ordner/x.md"):
            with self.subTest(pfad=pfad):
                self.assertEqual(zustimmung._gesperrte_pfade(self.baum(), self.baum(pfad)), [pfad])
        for modus in zustimmung.MODUS_VERBOTEN:
            with self.subTest(modus=modus):
                self.assertEqual(zustimmung._gesperrte_pfade(self.baum(), self.baum("plattformen/verweis", modus=modus)), ["plattformen/verweis"])
        alt = self.baum("plattformen/a.md")
        self.assertEqual(zustimmung._gesperrte_pfade(alt, {**alt, "plattformen/A.md": ("100644", "2")}), ["plattformen/A.md"])


class Kette(ZustimmungTest):
    """B-K1: Jede Bewegung des Hauptzweigs von `organisation` steht lückenlos in der Nachweiskette."""

    def test_hauptzweig_von_hand_verschoben(self):
        erste = self.version({"mandates/a1.md": "# eins\n"})
        self.ok(self.zustimmen(erste))
        (self.repo / "mandates" / "a1.md").write_text("# von Hand\n", encoding="utf-8")
        self.git(self.repo, "add", "-A")
        hand = self.git(self.repo, *GIT_ICH, "commit-tree", self.git(self.repo, "write-tree"), "-p", erste, "-m", "von Hand")
        self.git(self.repo, "update-ref", "refs/heads/main", hand, erste)
        self.git(self.repo, "reset", "--quiet", "--hard", "main")
        antwort = self.nein(self.zustimmen(erste), "hauptzweig_ohne_nachweis")
        self.assertEqual(antwort["daten"]["ursache"], "hauptzweig_weiter_als_nachweis")
        zweite = self.version({"mandates/a1.md": "# zwei\n"}, frisch=False)
        antwort = self.nein(self.zustimmen(zweite), "hauptzweig_ohne_nachweis")
        self.assertEqual((antwort["daten"]["ursache"], antwort["daten"]["commit"]), ("luecke_vor_schritt", hand))

    def test_version_ohne_nachweis_der_abnahme(self):
        commit = self.version({"mandates/a1.md": "# neu\n"}, nachweis=False)
        self.assertEqual(self.nein(self.zustimmen(commit), "hauptzweig_ohne_nachweis")["daten"]["ursache"], "hauptzweig_weiter_als_nachweis")

    def test_version_zwischen_zwei_staenden(self):
        """Der erste von zwei Commits einer Story liegt im Hauptzweig, ist aber kein Stand der Kette: Die Abnahme bewegt den Zweig über ihn hinweg."""
        alt = self.git(self.repo, "rev-parse", "HEAD")
        self.schreiben(self.repo, {"mandates/a1.md": "# erster Schritt\n"})
        self.git(self.repo, "add", "-A")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "erster Schritt")
        erster = self.git(self.repo, "rev-parse", "HEAD")
        zweiter = self.version({"mandates/a1.md": "# zweiter Schritt\n"}, frisch=False, nachweis=False)
        kern.nachweis("backlog.abnehmen", {"id": f"S-{self.nummer}", "ebene": "story", "notiz": "",
                                           "hauptzweig": [{"produkt": "organisation", "zweig": "main", "alt": alt, "neu": zweiter}]}, akteur="o1-po")
        antwort = self.nein(self.zustimmen(erster), "hauptzweig_ohne_nachweis")
        self.assertEqual((antwort["daten"]["ursache"], antwort["daten"]["commit"]), ("version_kein_stand_des_hauptzweigs", erster))
        self.assertEqual(self.ok(self.zustimmen(zweiter))["ergebnis"], "zugestimmt")

    def test_integrieren_zaehlt(self):
        """Ein Schritt aus `./firma produkt integrieren` (Nachweis `integration.vorspulen`, Feld produkte) gehört zur Kette, ein REFUSED-Eintrag nicht."""
        alt = self.git(self.repo, "rev-parse", "HEAD")
        commit = self.version({"mandates/a1.md": "# neu\n"}, nachweis=False)
        kern.nachweis("backlog.abnehmen", {"grund": "x", "hauptzweig": [{"produkt": "organisation", "zweig": "main", "alt": "0" * 40, "neu": "1" * 40}]}, "REFUSED")
        kern.nachweis("integration.vorspulen", {"story": "S-1", "produkte": [{"produkt": "coaseAI", "zweig": "main", "alt": "a", "neu": "b"},
                                                                            {"produkt": "organisation", "zweig": "main", "alt": alt, "neu": commit}], "schon_drin": []},
                      akteur="mensch:gruender")
        self.assertEqual(self.ok(self.zustimmen(commit))["ergebnis"], "zugestimmt")

    def test_ohne_kopie_des_geruests(self):
        commit = self.version({"mandates/a1.md": "# neu\n"})
        kette = kern.nachweis_pfad()
        zeilen = [z for z in kette.read_text(encoding="utf-8").splitlines() if '"integration.produkt_anlegen"' not in z]
        kette.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
        self.assertEqual(self.nein(self.zustimmen(commit), "hauptzweig_ohne_nachweis")["daten"]["ursache"], "keine_kopie_des_geruests")


class TestsVorZustimmung(ZustimmungTest):
    """Teil D (Gruender 2026-11-11: „Natürlich sollten alle Tests grün sein, bevor der Architekt zustimmen darf.“): Vor der Einordnung sind alle Prüfungen aus
    `vor_zustimmung` für genau den Commit grün, gelaufen vom Takt in der Sandbox. Die Sandbox ist hier ersetzt wie in test_prueflauf."""

    def laeufe(self):
        return [(z["pruefung"], z["zustand"], z["grund"]) for z in self.zeilen("zustimmungslaeufe")]

    def nachweis_des_laufs(self):
        """Der letzte Nachweis eines beendeten Laufs; eine Verweigerung von `testlauf` (etwa stop) trägt dieselbe Art, aber kein Ergebnis."""
        return [n for n in self.kette() if n["art"] == "zustimmung.testlauf" and "ergebnis" in n["daten"]][-1]["daten"]

    def test_ausstehend_legt_genau_eine_anforderung_an(self):
        commit = self.version({"mandates/a1.md": "# neu\n"}, tests=None)
        daten = self.nein(self.zustimmen(commit), "tests_ausstehend")["daten"]
        self.assertEqual((daten["commit"], daten["pruefungen"], daten["laufen"], len(daten["angefordert"])), (commit, VOR_ZUSTIMMUNG, [], 2))
        self.assertIn("Takt", daten["hinweis"])
        self.assertEqual(self.laeufe(), [("unittest", "angefordert", ""), ("org-plattform", "angefordert", "")])
        self.assertEqual({z["angefordert_von"] for z in self.zeilen("zustimmungslaeufe")}, {"unternehmensarchitekt"})
        daten = self.nein(self.zustimmen(commit), "tests_ausstehend")["daten"]
        self.assertEqual((daten["pruefungen"], daten["angefordert"]), (VOR_ZUSTIMMUNG, []))
        self.assertEqual(len(self.zeilen("zustimmungslaeufe")), 2, "ein zweiter Aufruf legt keine zweite Anforderung an")
        self.assertEqual([n["daten"]["pruefung"] for n in self.kette() if n["art"] == "zustimmung.testlauf_angefordert"], VOR_ZUSTIMMUNG)
        self.assertEqual((self.zeilen("zustimmungen"), self.zeilen("freigaben")), ([], []))

    def test_laufen(self):
        commit = self.version({"mandates/a1.md": "# neu\n"}, tests=None)
        self.suiten(commit, "gruen", ["unittest"])
        self.suiten(commit, "laeuft", ["org-plattform"])
        daten = self.nein(self.zustimmen(commit), "tests_laufen")["daten"]
        self.assertEqual((daten["laufen"], daten["ausstehend"], daten["angefordert"]), (["org-plattform"], [], []))

    def test_rot_und_fehler_der_version(self):
        """Rot, Zeitlimit, zu viel Ausgabe oder ein überlebender Prozess verursacht die Version: keine neue Anforderung, Gruender bekommt keinen Antrag."""
        for zustand, grund in (("rot", "exit 1"), ("fehler", "zeitlimit"), ("fehler", "ausgabe_zu_gross"), ("fehler", "prozess_ueberlebt"),
                               ("rot", "tests_uebersprungen"), ("rot", "keine_tests"), ("rot", "tests_ohne_summe"), ("fehler", "export_unvollstaendig")):
            with self.subTest(zustand=zustand, grund=grund):
                commit = self.version({"mandates/stabs-agent.md": f"# {grund}\n"}, tests=None)  # außerhalb des Rahmens (A2)
                self.suiten(commit, "gruen", ["unittest"])
                self.suiten(commit, zustand, ["org-plattform"], grund=grund, ausgabe="FAILED (failures=1)\n")
                vorher = len(self.zeilen("zustimmungslaeufe"))
                daten = self.nein(self.zustimmen(commit), "tests_rot")["daten"]
                self.assertEqual((daten["pruefungen"], daten["laeufe"][0]["grund"]), (["org-plattform"], grund))
                self.assertIn("FAILED (failures=1)", daten["laeufe"][0]["ausgabe"])
                self.assertEqual(len(self.zeilen("zustimmungslaeufe")), vorher, "bei Rot keine neue Anforderung")
                self.nein(self.zustimmen(commit), "tests_rot")
        self.assertEqual((self.zeilen("zustimmungen"), self.zeilen("freigaben")), ([], []))

    def test_infra_erlaubt_neue_anforderung(self):
        commit = self.version({"mandates/a1.md": "# neu\n"}, tests=None)
        self.suiten(commit, "gruen", ["unittest"])
        self.suiten(commit, "fehler", ["org-plattform"], grund="sandbox_fehlt")
        daten = self.nein(self.zustimmen(commit), "tests_infra")["daten"]
        self.assertEqual((daten["infra"], daten["ausstehend"], len(daten["angefordert"])), ([{"pruefung": "org-plattform", "grund": "sandbox_fehlt"}], ["org-plattform"], 1))
        self.assertEqual(self.laeufe()[-1], ("org-plattform", "angefordert", ""))
        self.assertEqual(self.nein(self.zustimmen(commit), "tests_ausstehend")["daten"]["angefordert"], [])
        self.suiten(commit, "gruen", ["org-plattform"])
        self.assertEqual(self.ok(self.zustimmen(commit))["ergebnis"], "zugestimmt")

    def test_ergebnis_fuer_anderen_commit_zaehlt_nicht(self):
        erste = self.version({"mandates/a1.md": "# eins\n"})
        zweite = self.version({"mandates/a1.md": "# zwei\n"}, frisch=False, tests=None)
        self.suiten(self.start)
        self.assertNotEqual(erste, zweite)
        self.assertEqual(self.nein(self.zustimmen(zweite), "tests_ausstehend")["daten"]["pruefungen"], VOR_ZUSTIMMUNG)

    def test_ohne_liste_verweigert(self):
        commit = self.version({"mandates/a1.md": "# neu\n"})
        m = modell_mit_o()
        del m["platforms"]["produkt_pruefungen"][0]["vor_zustimmung"]
        schreibe_json(kern.modell_pfad(), m)
        self.nein(self.zustimmen(commit), "ohne_tests_vor_zustimmung")

    def test_nie_als_kriterium(self):
        """Ein T-PO setzt eine Suite nur vor der Zustimmung nie als Kriterium; sie fehlt auch in `erlaubt`."""
        m = modell_mit_o()
        with self.assertRaises(kern.Verweigert) as fehler:
            prueflauf.pruefung_pruefen("test", "org-plattform", m)
        self.assertEqual(fehler.exception.grund, "pruefung_nur_vor_zustimmung")
        self.assertEqual(fehler.exception.daten["erlaubt"], ["unittest"])
        prueflauf.pruefung_pruefen("test", "unittest", m)
        m["platforms"]["pruefungen"][-1]["nur_vor_zustimmung"] = "ja"  # wie LR22: ein anderer Wert als true macht die Prüfung ungültig, sie läuft nie
        self.assertNotIn("org-plattform", prueflauf.pruefungen(m))
        with self.assertRaises(kern.Verweigert) as fehler:
            prueflauf.pruefung_pruefen("test", "org-plattform", m)
        self.assertEqual(fehler.exception.grund, "pruefung_unbekannt")
        story = self.story_entwurf()
        with self.als("a1-po"):
            self.nein(backlog.kriterium_setzen(story, "s1", "m", "test", "org-plattform"), "pruefung_nur_vor_zustimmung")

    def sandbox(self, laufen):
        return (mock.patch.object(prueflauf, "sandbox_art", return_value="seatbelt"), mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True),
                mock.patch.object(prueflauf, "_laufen", side_effect=laufen))

    def test_takt_fuehrt_genau_eine_anforderung_aus(self):
        commit = self.version({"mandates/a1.md": "# neu\n"}, tests=None)
        self.nein(self.zustimmen(commit), "tests_ausstehend")
        gesehen = []

        def laufen(art, argv, baum, platz, zeitlimit, lesbar=()):
            gesehen.append((argv[1:], (baum / "mandates" / "a1.md").read_text(encoding="utf-8"), zeitlimit))
            return "gruen", "", "...\nRan 3 tests in 0.010s\n\nOK\n"

        a, b, c = self.sandbox(laufen)
        with a, b, c:
            erster = [g for g in self.ok(takt.einmal())["gestartet"] if g["art"] == "zustimmungslauf"]
            self.assertEqual([(g["status"], g["run"]) for g in erster], [("DECIDED", "ZL-1")])
            self.assertEqual(self.laeufe(), [("unittest", "gruen", ""), ("org-plattform", "angefordert", "")])
            self.assertEqual(self.nein(self.zustimmen(commit), "tests_ausstehend")["daten"]["pruefungen"], ["org-plattform"])
            zweiter = [g["run"] for g in self.ok(takt.einmal())["gestartet"] if g["art"] == "zustimmungslauf"]
            self.assertEqual(zweiter, ["ZL-2"])
            self.assertEqual([g for g in self.ok(takt.einmal())["gestartet"] if g["art"] == "zustimmungslauf"], [])
        self.assertEqual(gesehen, [(["-m", "unittest", "discover", "-s", "tests"], "# neu\n", 60),
                                   (["-m", "unittest", "discover", "-s", "plattformen/tests"], "# neu\n", 60)], "der exportierte Commit, nicht der Arbeitsbaum")
        nachweis = self.letzter("zustimmung.testlauf")["daten"]
        self.assertEqual((nachweis["id"], nachweis["commit"], nachweis["ergebnis"], nachweis["angefordert_von"]), ("ZL-2", commit, "gruen", "unternehmensarchitekt"))
        self.assertTrue(nachweis["beendet"])
        self.assertNotIn("ausgabe", nachweis)
        self.assertEqual(self.ok(self.zustimmen(commit))["ergebnis"], "zugestimmt")
        with self.als("stabs-agent"):
            self.assertEqual([(z["id"], z["zustand"]) for z in self.ok(zustimmung.zustimmungen())["testlaeufe"]], [("ZL-2", "gruen"), ("ZL-1", "gruen")])

    def test_takt_ohne_sandbox_nie_gruen(self):
        commit = self.version({"mandates/a1.md": "# neu\n"}, tests=None)
        self.nein(self.zustimmen(commit), "tests_ausstehend")
        with mock.patch.object(prueflauf, "sandbox_art", return_value=None), mock.patch.object(prueflauf, "_laufen") as laufen:
            for _ in range(2):
                self.ok(takt.einmal())
        laufen.assert_not_called()
        self.assertEqual(self.laeufe(), [("unittest", "fehler", "sandbox_fehlt"), ("org-plattform", "fehler", "sandbox_fehlt")])
        daten = self.nein(self.zustimmen(commit), "tests_infra")["daten"]
        self.assertEqual(len(daten["angefordert"]), 2)

    def test_uebersprungen_oder_ohne_summe_nie_gruen(self):
        """Prüfung zu D, Befunde 3 und 4: Exit 0 allein ist vor der Zustimmung nicht grün. Ein übersprungener Test, ein leerer Lauf oder eine fehlende Summe ist rot,
        endgültig für diesen Commit."""
        for ausgabe, grund in (("s..\nRan 3 tests in 0.010s\n\nOK (skipped=1)\n", "tests_uebersprungen"), ("\nRan 0 tests in 0.000s\n\nOK\n", "keine_tests"),
                               ("", "tests_ohne_summe")):
            with self.subTest(grund=grund):
                commit = self.version({"mandates/a1.md": f"# {grund}\n"}, tests=None)
                self.suiten(commit, "gruen", ["unittest"])
                self.assertEqual(self.nein(self.zustimmen(commit), "tests_ausstehend")["daten"]["ausstehend"], ["org-plattform"])
                a, b, c = self.sandbox(lambda *args, **kw: ("gruen", "", ausgabe))
                with a, b, c:
                    self.ok(takt.einmal())
                self.assertEqual(self.laeufe()[-1], ("org-plattform", "rot", grund))
                self.assertEqual(self.nein(self.zustimmen(commit), "tests_rot")["daten"]["laeufe"][0]["grund"], grund)
        self.assertEqual((self.zeilen("zustimmungen"), self.zeilen("freigaben")), ([], []))

    def test_export_ignore_nie_gruen(self):
        """Prüfung zu D, Befund 1: Eine `.gitattributes` mit `export-ignore` in einem Unterordner (im Rahmen) versteckt eine rote Testdatei vor `git archive`.
        Der Lauf vergleicht den Export mit dem Commit und endet rot (`export_unvollstaendig`), ohne die Suite zu starten. Gruender bekommt keinen Antrag."""
        commit = self.version({"plattformen/tests/.gitattributes": "test_b.py export-ignore\n", "plattformen/tests/test_b.py": "x = 1\n"}, tests=None)
        self.suiten(commit, "gruen", ["unittest"])
        self.nein(self.zustimmen(commit), "tests_ausstehend")
        a, b, c = self.sandbox(lambda *args, **kw: ("gruen", "", "Ran 1 test in 0.001s\n\nOK\n"))
        with a, b, c as laufen:
            self.ok(takt.einmal())
        laufen.assert_not_called()
        self.assertEqual(self.laeufe()[-1], ("org-plattform", "fehler", "export_unvollstaendig"))
        self.assertEqual(self.nein(self.zustimmen(commit), "tests_rot")["daten"]["pruefungen"], ["org-plattform"])
        self.assertEqual((self.zeilen("zustimmungen"), self.zeilen("freigaben")), ([], []))

    def test_stop_blockiert_nicht_und_ohne_wirkung_gibt_auf(self):
        """Prüfung zu D, Befund 2: STOP während des Laufs zählt nicht als Versuch, die Anforderung läuft danach. Verweigert der Lauf aus einem anderen Grund
        MAX_VERSUCHE-mal, endet die Anforderung als `fehler`/`lauf_ohne_wirkung` (Infrastruktur): Die nächste läuft, und `zustimmen` darf neu anfordern."""
        commit = self.version({"mandates/a1.md": "# neu\n"}, tests=None)
        self.nein(self.zustimmen(commit), "tests_ausstehend")
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=kern.Verweigert("stop")):
            for _ in range(takt.MAX_VERSUCHE + 1):
                self.assertEqual([(g["run"], g["grund"]) for g in self.ok(takt.einmal())["gestartet"] if g["art"] == "zustimmungslauf"], [(None, "stop")])
        gruen = {"ergebnis": "gruen", "grund": "", "ausgabe": "", "dauer_ms": 1}
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=gruen):
            self.assertEqual([g["run"] for g in self.ok(takt.einmal())["gestartet"] if g["art"] == "zustimmungslauf"], ["ZL-1"])
        self.assertEqual(self.laeufe(), [("unittest", "gruen", ""), ("org-plattform", "angefordert", "")])
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=kern.Verweigert("kaputt")):
            for _ in range(takt.MAX_VERSUCHE):
                self.ok(takt.einmal())
            uebersprungen = self.ok(takt.einmal())["uebersprungen"]
        self.assertIn({"gegenstand": "zustimmungslauf:ZL-2", "agent": "", "grund": "ohne_wirkung"}, uebersprungen)
        self.assertEqual(self.laeufe()[-1], ("org-plattform", "fehler", "lauf_ohne_wirkung"))
        nachweis = self.nachweis_des_laufs()
        self.assertEqual((nachweis["id"], nachweis["commit"], nachweis["grund"], nachweis["angefordert_von"]), ("ZL-2", commit, "lauf_ohne_wirkung", "unternehmensarchitekt"))
        daten = self.nein(self.zustimmen(commit), "tests_infra")["daten"]
        self.assertEqual((daten["infra"], daten["angefordert"]), ([{"pruefung": "org-plattform", "grund": "lauf_ohne_wirkung"}], ["ZL-3"]))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=gruen):
            self.assertEqual([g["run"] for g in self.ok(takt.einmal())["gestartet"] if g["art"] == "zustimmungslauf"], ["ZL-3"])
        self.assertEqual(self.ok(self.zustimmen(commit))["ergebnis"], "zugestimmt")

    def test_abgebrochener_lauf_und_stop(self):
        commit = self.version({"mandates/a1.md": "# neu\n"}, tests=None)
        self.nein(self.zustimmen(commit), "tests_ausstehend")
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=kern.Verweigert("stop")):
            self.nein(zustimmung.testlauf("ZL-1"), "stop")
        self.assertEqual(self.laeufe()[0], ("unittest", "angefordert", ""), "STOP setzt die Anforderung zurück")
        with kern.transaktion() as db:
            db.execute("UPDATE zustimmungslaeufe SET zustand = 'laeuft' WHERE id = 'ZL-1'")
        self.nein(self.zustimmen(commit), "tests_laufen")
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=kern.Verweigert("stop")):
            self.ok(takt.einmal())  # schließt ZL-1 unter der Sperre als abgebrochen, ZL-2 geht durch STOP zurück auf angefordert
        self.assertEqual(self.laeufe(), [("unittest", "fehler", "lauf_abgebrochen"), ("org-plattform", "angefordert", "")])
        nachweis = self.nachweis_des_laufs()  # Prüfung zu D, Befund 7: wer angefordert hat und wann der Lauf endete
        self.assertEqual((nachweis["id"], nachweis["commit"], nachweis["pruefung"], nachweis["ergebnis"], nachweis["grund"], nachweis["angefordert_von"]),
                         ("ZL-1", commit, "unittest", "fehler", "lauf_abgebrochen", "unternehmensarchitekt"))
        self.assertTrue(nachweis["angefordert"] and nachweis["beendet"])
        self.assertEqual(zustimmung.testlaeufe_abgebrochene_schliessen(), [])
        self.assertEqual(self.laeufe()[0], ("unittest", "fehler", "lauf_abgebrochen"))
        self.assertEqual(self.nein(self.zustimmen(commit), "tests_infra")["daten"]["infra"], [{"pruefung": "unittest", "grund": "lauf_abgebrochen"}])
        self.nein(zustimmung.testlauf("ZL-1"), "status_falsch")
        self.nein(zustimmung.testlauf("ZL-99"), "zustimmungslauf_unbekannt")
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=RuntimeError("kaputt")), mock.patch("sys.stderr"):
            antwort = zustimmung.testlauf("ZL-2")  # Ein Absturz der Plattform: Infrastruktur, mit Nachweis
        self.assertNotEqual(antwort["status"], "DECIDED")
        self.assertEqual(self.laeufe()[1], ("org-plattform", "fehler", "lauf_abgebrochen"))
        nachweis = self.nachweis_des_laufs()
        self.assertEqual((nachweis["id"], nachweis["commit"], nachweis["grund"], nachweis["angefordert_von"]), ("ZL-2", commit, "lauf_abgebrochen", "unternehmensarchitekt"))
        self.assertTrue(nachweis["beendet"])

    def test_spaetes_ende_ueberschreibt_den_abbruch_nicht(self):
        """Blinde Prüfung 0.11.0 (B6): Läuft die Sperre des Takts während eines langen Durchgangs ab, schließt ein zweiter Takt den laufenden Zustimmungslauf
        als `lauf_abgebrochen`. Endet der erste danach, bleibt die Zeile so; statt eines zweiten Ergebnisses steht `zustimmung.testlauf_verspaetet` in der
        Kette, mit Ergebnis und Grund."""
        commit = self.version({"mandates/a1.md": "# neu\n"}, tests=None)
        self.nein(self.zustimmen(commit), "tests_ausstehend")

        def zweiter_takt(*args, **kwargs):
            self.assertEqual(zustimmung.testlaeufe_abgebrochene_schliessen(), ["ZL-1"])
            return {"ergebnis": "gruen", "grund": "", "ausgabe": "Ran 3 tests in 0.010s\n\nOK\n", "dauer_ms": 5}

        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=zweiter_takt):
            daten = self.ok(zustimmung.testlauf("ZL-1"))
        self.assertTrue(daten["verspaetet"])
        self.assertEqual(self.laeufe()[0], ("unittest", "fehler", "lauf_abgebrochen"))
        ergebnisse = [n["daten"] for n in self.kette() if n["art"] == "zustimmung.testlauf" and n["daten"].get("id") == "ZL-1" and "ergebnis" in n["daten"]]
        self.assertEqual([(n["ergebnis"], n["grund"]) for n in ergebnisse], [("fehler", "lauf_abgebrochen")], "genau ein Ergebnis je Lauf")
        spaet = [n["daten"] for n in self.kette() if n["art"] == "zustimmung.testlauf_verspaetet"]
        self.assertEqual([(n["id"], n["ergebnis"], n["grund"], n["zustand"], n["zustand_grund"]) for n in spaet], [("ZL-1", "gruen", "", "fehler", "lauf_abgebrochen")])
        self.assertNotIn("ausgabe", spaet[0])
        self.assertEqual(self.nein(self.zustimmen(commit), "tests_infra")["daten"]["infra"], [{"pruefung": "unittest", "grund": "lauf_abgebrochen"}])

    def test_status_zeigt_offene_laeufe(self):
        import contextlib
        import io

        import cli
        self.nein(self.zustimmen(self.version({"mandates/a1.md": "# neu\n"}, tests=None)), "tests_ausstehend")
        puffer = io.StringIO()
        with contextlib.redirect_stdout(puffer):
            cli.status(None)
        self.assertIn("Tests vor der Zustimmung: ZL-2 (org-plattform, ", puffer.getvalue())
