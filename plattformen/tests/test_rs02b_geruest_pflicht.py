"""RS-02b (Rest von RS-02, k1 und k2, Bau-Story aus dem Refinement T-101; Entscheidung des Architekten 09.12.): Ist der Schalter `geruest_pflicht`
(`backlog.GERUEST_SCHALTER`, Tabelle `k9_schalter`, nur der Gründer im eigenen Terminal) an, entsteht in einem Produkt aus dem Gerüst kein Commit
(`werkstatt.commit_erstellen`) und kein Messlauf im normalen Weg (`messlauf.messlauf_anfordern`) auf einem Stand, der den HEAD von `geruest/` nicht enthält
(`integration.geruest_pflicht_pruefen`). Jede Weigerung nennt den Ausweg. Ausgeliefert ist der Schalter aus; dann ändert sich nichts und es läuft kein git.

Echte git-Repos wie `test_messlauf` (Gerüst und Produkt `organisation` als Kopie aus `test_zustimmung`). Rot am Stand vor RS-02b: Dort gibt es den Schalter
nicht (`k9_einschalten_mensch` verweigert `schalter_unbekannt`, `backlog.GERUEST_SCHALTER` und `integration.geruest_pflicht_pruefen` fehlen), und Commit und
Messlauf auf einem Zweig ohne Gerüst-Commit gelingen."""
import subprocess
from unittest import mock

from hilfe import schreibe_json
from test_messlauf import MessTest, modell_mit_messen
from test_zustimmung import GIT_ENV, GIT_ICH

import backlog
import integration
import kern
import messlauf
import werkstatt

PRODUKT = "organisation"
AUTOR = "a1-autor-1"
NACHWEIS_WEIGERUNG = "werkstatt.commit_erstellen"


class Grundlage(MessTest):
    def ein(self):
        """Nur in diesen Tests: der Gründer schaltet im eigenen Terminal ein."""
        with self.als(None):
            return self.ok(backlog.k9_einschalten_mensch("gruender", backlog.GERUEST_SCHALTER, "Probe RS-02b"))

    def baum(self):
        """Eine gezogene Story mit Arbeitsbaum im Produkt aus dem Gerüst. Der Story-Zweig steht auf main, also auf dem Start des Gerüsts."""
        story, fence = self.story_gezogen(AUTOR)
        with self.als(AUTOR):
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        return story, fence, ordner

    def geruest_weiter(self, dateien=None, version="0.12.0"):
        """Ein neuer Commit im Gerüst (wie `test_rs02_geruest_weckt_t_po.Grundlage.geruest_weiter`), wahlweise mit weiteren Dateien."""
        org = self.geruest / "model" / "organisation.yaml"
        self.schreiben(self.geruest, {"plattformen/README.md": f"# Plattformen {version}\n",
                                      "model/organisation.yaml": org.read_text(encoding="utf-8").replace('"0.11.0"', f'"{version}"'), **(dateien or {})})
        self.git(self.geruest, "add", "-A")
        self.git(self.geruest, *GIT_ICH, "commit", "--quiet", "-m", f"Gerüst {version}")
        return self.git(self.geruest, "rev-parse", "HEAD")

    def holen(self):
        with self.als(None):
            return self.ok(integration.geruest_holen_mensch("gruender", PRODUKT))

    def committen(self, story, fence, dateien=None, ordner=None):
        if dateien:
            self.schreiben(ordner, dateien)
        with self.als(AUTOR):
            return werkstatt.commit_erstellen(story, fence, PRODUKT, "Arbeit")

    def einarbeiten(self, story, fence):
        with self.als(AUTOR):
            return self.ok(werkstatt.einarbeiten_anfordern(story, fence, PRODUKT, "geruest"))

    def zweig(self, story):
        return self.git(self.repo, "rev-parse", f"refs/heads/story/{story}")

    def ohne_geruest(self):
        """Story-Zweig ohne den neuen Gerüst-Commit, `refs/geruest/kopf` aktuell (abgeglichen). Liefert (story, fence, ordner, kopf)."""
        story, fence, ordner = self.baum()
        kopf = self.geruest_weiter()
        self.holen()
        return story, fence, ordner, kopf

    def weigerung(self, antwort, grund):
        return self.nein(antwort, grund)["daten"]

    def rueckgabe(self, *teile):
        """Rückgabewert von git im Produkt-Repo, ohne Erwartung (für Vorbedingungen mit Ende ungleich 0)."""
        return subprocess.run(["git", "-C", str(self.repo), *teile], capture_output=True, env=GIT_ENV, stdin=subprocess.DEVNULL).returncode

    def gk9_zeilen(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM k9_schalter WHERE schalter = ?", (backlog.GERUEST_SCHALTER,)).fetchone()[0]


class K1Commit(Grundlage):
    def test_rs02b_k1_commit_ohne_geruest_verweigert(self):
        """Am alten Stand entsteht der Commit."""
        self.ein()
        story, fence, ordner, kopf = self.ohne_geruest()
        vorher = self.zweig(story)
        daten = self.weigerung(self.committen(story, fence, {"mandates/a1.md": "# Story\n"}, ordner), "zweig_ohne_geruest")
        self.assertIn("einarbeiten_anfordern", daten["ersatz"])
        self.assertIn("quelle geruest", daten["ersatz"])
        self.assertEqual(daten["geruest"], kopf)
        self.assertEqual(self.zweig(story), vorher, "story/<story> unverändert")
        self.assertEqual(self.git(ordner, "rev-parse", "HEAD"), vorher, "kein neuer Commit")
        self.assertIsNone(self.letzter("backlog.commit_erstellen"))
        nachweis = self.letzter(NACHWEIS_WEIGERUNG)
        self.assertEqual((nachweis["ergebnis"], nachweis["daten"]["grund"]), ("REFUSED", "zweig_ohne_geruest"))

    def test_rs02b_k1_commit_mit_geruest_erlaubt(self):
        """Nach dem Einarbeiten enthält der Zweig den Gerüst-Commit; der Commit entsteht."""
        self.ein()
        story, fence, ordner, kopf = self.ohne_geruest()
        self.assertIn(self.einarbeiten(story, fence)["ergebnis"], ("vorgespult", "eingearbeitet"))
        alt = self.zweig(story)
        self.git(self.repo, "merge-base", "--is-ancestor", kopf, alt)
        daten = self.ok(self.committen(story, fence, {"mandates/a1.md": "# Story\n"}, ordner))
        self.assertEqual((daten["eltern"], self.zweig(story)), ([alt], daten["commit"]))
        self.assertTrue(backlog.schalter_an(backlog.GERUEST_SCHALTER))

    def test_rs02b_k1_einarbeitung_schliesst_ab(self):
        """Nach `einarbeiten_anfordern(quelle="geruest")` mit Konflikt schließt `commit_erstellen` mit zwei Eltern ab: Der zweite Elter ist der Gerüst-Commit."""
        self.ein()
        story, fence, ordner = self.baum()
        erster = self.ok(self.committen(story, fence, {"mandates/a1.md": "# Story\n"}, ordner))["commit"]
        kopf = self.geruest_weiter({"mandates/a1.md": "# Gerüst\n"})
        self.holen()
        self.assertEqual(self.einarbeiten(story, fence)["ergebnis"], "konflikt")
        self.schreiben(ordner, {"mandates/a1.md": "# gelöst\n"})
        fertig = self.ok(self.committen(story, fence))
        self.assertEqual((fertig["eltern"], fertig["einarbeitung_abgeschlossen"]), ([erster, kopf], True))
        self.assertEqual(self.zweig(story), fertig["commit"])


class K2Messlauf(Grundlage):
    def laeufe_zahl(self):
        return len(self.zeilen("messlaeufe"))

    def test_rs02b_k2_messlauf_ohne_geruest_verweigert(self):
        self.ein()
        story, _, _, _ = self.ohne_geruest()
        daten = self.weigerung(self.anfordern(AUTOR, story, "unittest"), "zweig_ohne_geruest")
        self.assertIn("einarbeiten_anfordern", daten["ersatz"])
        self.assertEqual(self.laeufe_zahl(), 0, "kein neuer Lauf in messlaeufe")
        self.weigerung(self.anfordern(AUTOR, story), "zweig_ohne_geruest")
        self.assertEqual(self.laeufe_zahl(), 0)

    def test_rs02b_k2_messlauf_mit_geruest_angenommen(self):
        self.ein()
        story, fence, _, kopf = self.ohne_geruest()
        self.einarbeiten(story, fence)
        daten = self.ok(self.anfordern(AUTOR, story, "unittest"))
        self.assertEqual(daten["angefordert"][0]["commit"], self.zweig(story))
        self.git(self.repo, "merge-base", "--is-ancestor", kopf, daten["angefordert"][0]["commit"])
        self.assertEqual(self.laeufe_zahl(), 1)

    def test_rs02b_k2_vergleichslauf_bleibt_frei(self):
        """Der Vergleichsweg (`vergleich`, `_vergleich_anfordern`) prüft nicht, auch mit eingeschaltetem Schalter; der normale Weg daneben verweigert."""
        self.ein()
        story, _, _, _ = self.ohne_geruest()
        self.weigerung(self.anfordern(AUTOR, story, "unittest"), "zweig_ohne_geruest")
        with mock.patch.object(integration, "geruest_pflicht_pruefen", wraps=integration.geruest_pflicht_pruefen) as pruefung, \
                self.als("unternehmensarchitekt"):
            daten = self.ok(messlauf.messlauf_anfordern(story, "unittest", None, "mac"))
        pruefung.assert_not_called()
        self.assertEqual((daten["angefordert"][0]["vergleich"], daten["angefordert"][0]["commit"]), ("mac", self.zweig(story)))
        self.assertEqual(self.laeufe_zahl(), 1)

    def test_rs02b_k2_beendete_story_ohne_geruest_verweigert(self):
        """Eintrag 054, Punkt 8 (Messlauf an einer beendeten Story): Der T-PO fordert nach dem fertigen Bericht an; mit eingeschaltetem Schalter verweigert, weil
        der Kopf den Gerüst-Commit nicht enthält. Abgenommen bleibt wie bisher `status_falsch` (`messlauf._recht`)."""
        self.ein()
        story, _, _, _ = self.ohne_geruest()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'geprueft_team', bericht_fertig = 1 WHERE id = ?", (story,))
        daten = self.weigerung(self.anfordern("a1-po", story, "unittest"), "zweig_ohne_geruest")
        self.assertIn("einarbeiten_anfordern", daten["ersatz"])
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
        self.nein(self.anfordern("a1-po", story, "unittest"), "status_falsch")
        self.assertEqual(self.laeufe_zahl(), 0)


class K3Betriebsrisiko(Grundlage):
    """RS-02a-2: Fehlt der Gerüst-Commit im Produkt-Repo oder in `refs/geruest/kopf`, hilft `einarbeiten_anfordern` nicht; der Ausweg ist Gruenders Abgleich."""

    def beide_nennen_abgleich(self, story, fence, ordner):
        for antwort in (self.committen(story, fence, {"mandates/a1.md": "# Story\n"}, ordner), self.anfordern(AUTOR, story, "unittest")):
            daten = self.weigerung(antwort, "geruest_nicht_abgeglichen")
            self.assertIn("./firma produkt abgleichen organisation", daten["ersatz"])
            self.assertNotIn("einarbeiten_anfordern", daten["ersatz"])
        self.assertEqual(len(self.zeilen("messlaeufe")), 0)

    def test_rs02b_k3_objekt_fehlt_nennt_abgleich(self):
        """Fall (c): Der neue Commit von `geruest/` ist im Produkt-Repo noch kein Objekt (Release oder Notfallpatch ohne Abgleich)."""
        self.ein()
        story, fence, ordner = self.baum()
        kopf = self.geruest_weiter()
        self.assertNotEqual(self.rueckgabe("cat-file", "-e", f"{kopf}^{{commit}}"), 0, "Vorbedingung: das Objekt fehlt")
        self.beide_nennen_abgleich(story, fence, ordner)

    def test_rs02b_k3_ref_veraltet_nennt_abgleich(self):
        """Fall (e): Das Objekt ist da, `refs/geruest/kopf` steht auf einem älteren Gerüst-Commit."""
        self.ein()
        story, fence, ordner, _ = self.ohne_geruest()
        self.git(self.repo, "update-ref", integration.GERUEST_REF, self.start)
        self.beide_nennen_abgleich(story, fence, ordner)

    def test_rs02b_k3_ref_fehlt_nennt_abgleich(self):
        """Fall (e): Das Objekt ist da, der Ref fehlt."""
        self.ein()
        story, fence, ordner, _ = self.ohne_geruest()
        self.git(self.repo, "update-ref", "-d", integration.GERUEST_REF)
        self.beide_nennen_abgleich(story, fence, ordner)

    def test_rs02b_k3_geruest_unbestimmt_verweigert(self):
        """Fall (b): `_geruest_kopf()` ist leer. Commit und Messlauf verweigern `geruest_unbestimmt`, auch auf einem Zweig, der sonst durchginge."""
        self.ein()
        story, fence, ordner = self.baum()
        with mock.patch.object(integration, "_geruest_kopf", return_value=""):
            for antwort in (self.committen(story, fence, {"mandates/a1.md": "# Story\n"}, ordner), self.anfordern(AUTOR, story, "unittest")):
                self.assertEqual(self.weigerung(antwort, "geruest_unbestimmt")["ersatz"], "Gruender prüft geruest/")
        self.assertEqual(len(self.zeilen("messlaeufe")), 0)

    def test_rs02b_k3_is_ancestor_fehler_ist_unbestimmt(self):
        """Gibt `merge-base --is-ancestor` weder 0 noch 1 zurück (hier ein Commit, den es nicht gibt), ist das kein Nein: `geruest_unbestimmt`."""
        self.ein()
        with self.assertRaises(kern.Verweigert) as fehler:
            integration.geruest_pflicht_pruefen(PRODUKT, self.repo, ["0" * 40])
        self.assertEqual(fehler.exception.grund, "geruest_unbestimmt")
        # Die Eltern werden der Reihe nach gefragt: Enthält der erste ihn, ist es erlaubt; ein Fehler bei einem früheren Elter bleibt unbestimmt.
        integration.geruest_pflicht_pruefen(PRODUKT, self.repo, [self.start, "0" * 40])
        with self.assertRaises(kern.Verweigert) as fehler:
            integration.geruest_pflicht_pruefen(PRODUKT, self.repo, ["0" * 40, self.start])
        self.assertEqual(fehler.exception.grund, "geruest_unbestimmt")


class K4SchalterAus(Grundlage):
    def ohne_git(self):
        """Mock auf die Prüffunktion (aufgerufen) und auf `_geruest_kopf` (nie aufgerufen)."""
        return (mock.patch.object(integration, "geruest_pflicht_pruefen", wraps=integration.geruest_pflicht_pruefen),
                mock.patch.object(integration, "_geruest_kopf", wraps=integration._geruest_kopf))

    def gelingt_ohne_pruefung(self, story, fence, ordner):
        pruefen, kopf = self.ohne_git()
        with pruefen as pruefung, kopf as geruest_kopf:
            commit = self.ok(self.committen(story, fence, {"mandates/a1.md": "# Story\n"}, ordner))["commit"]
            self.assertEqual(self.ok(self.anfordern(AUTOR, story, "unittest"))["angefordert"][0]["commit"], commit)
        self.assertEqual(pruefung.call_count, 2, "Commit und Messlauf rufen die Prüfung")
        geruest_kopf.assert_not_called()
        return commit

    def test_rs02b_k4_schalter_aus_unveraendert(self):
        """Ohne Zeile in `k9_schalter` gelingen Commit und Messlauf auf einem Zweig ohne Gerüst-Commit, und die Prüfung ruft kein git."""
        story, fence, ordner, kopf = self.ohne_geruest()
        self.assertEqual(self.gk9_zeilen(), 0)
        self.assertFalse(backlog.schalter_an(backlog.GERUEST_SCHALTER))
        commit = self.gelingt_ohne_pruefung(story, fence, ordner)
        self.assertEqual(self.rueckgabe("merge-base", "--is-ancestor", kopf, commit), 1, "der Zweig enthält den Gerüst-Commit wirklich nicht")

    def test_rs02b_k4_konfiguration_schaltet_nicht_ein(self):
        kern.konfiguration_setzen(**{backlog.GERUEST_SCHALTER: True})
        self.assertFalse(backlog.schalter_an(backlog.GERUEST_SCHALTER))
        story, fence, ordner, _ = self.ohne_geruest()
        self.gelingt_ohne_pruefung(story, fence, ordner)
        self.assertEqual(self.gk9_zeilen(), 0)

    def test_rs02b_k4_produkt_nicht_aus_geruest_unberuehrt(self):
        """Schalter an, aber die Zeile des Produkts trägt kein `herkunft: geruest`: nicht geprüft, kein git."""
        self.ein()
        story, fence, ordner, _ = self.ohne_geruest()
        m = modell_mit_messen()
        del m["platforms"]["produkt_pruefungen"][0]["herkunft"]
        schreibe_json(kern.modell_pfad(), m)
        self.assertNotIn(PRODUKT, integration.produkte_aus_geruest(kern.modell()))
        self.gelingt_ohne_pruefung(story, fence, ordner)
        self.assertTrue(backlog.schalter_an(backlog.GERUEST_SCHALTER))
