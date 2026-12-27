"""Eintrag 040: Weg in den Hauptzweig. Richtung Gruender 2026-11-04: „Gerne den Weg auf den Hauptzweig gehen. Keine parallelen Stränge mehr.“
Zweiter echter Lauf in Gruenders Firma: S-3 (Nachbesserung zu S-2) zweigte von main ab, auf dem S-2 nie ankam."""
import re
import subprocess
from unittest import mock

from hilfe import lose_objekte, schreibe_json
from test_prueflauf import GIT_ICH, PRODUKT, PrueflaufTest
from test_zustimmung import GIT_ENV as ZGIT_ENV, GIT_ICH as ZGIT_ICH, ZustimmungTest, modell_mit_o, partner_gruen

import backlog
import controlling
import integration
import kern
import sicherung
import takt
import zustimmung


class HauptzweigHilfe(PrueflaufTest):
    """Aufbau und Hilfen ohne Tests, damit `Pruefbefunde` die Tests von `Hauptzweig` nicht erbt."""

    def setUp(self):
        super().setUp()
        self.repo = self.produkt()

    def kopf(self, ordner):
        return self.git(ordner, "rev-parse", "HEAD")

    def main_weiter(self, name="weiter.txt"):
        (self.repo / name).write_text("weiter\n", encoding="utf-8")
        self.git(self.repo, "add", name)
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "main weiter")
        return self.kopf(self.repo)

    def bis_aussen(self, story):
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))


class Hauptzweig(HauptzweigHilfe):
    def test_abnahme_spult_main_vor_und_die_folge_story_baut_darauf(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        commit = self.kopf(ordner)
        self.bis_aussen(story)
        with self.als("a1-po"):
            daten = self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.assertEqual(self.kopf(self.repo), commit)
        self.assertEqual(daten["hauptzweig"][0]["neu"], commit)
        self.assertEqual(self.letzter("backlog.abnehmen")["daten"]["hauptzweig"][0]["produkt"], PRODUKT)
        folge = self.story_bereit()
        folge_ordner = self.berichten(folge, {"b.txt": "B\n"})
        self.assertEqual(self.git(folge_ordner, "rev-parse", "HEAD~1"), commit, "Die Folge-Story zweigt vom neuen main ab")
        self.assertTrue((folge_ordner / "a.txt").exists())

    def test_bericht_ohne_hauptzweig_im_zweig_angenommen(self):  # S-704
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        (ordner / "a.txt").write_text("A\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", "A")
        self.main_weiter()
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "halb", [], fertig=False))
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))

    def test_ist_main_weiter_gibt_der_takt_zurueck_und_die_abnahme_verweigert(self):
        """Eintrag 060 (0.13.0, Block 6): Der Takt plant `einarbeiten`; ändert der Hauptzweig dieselbe Datei wie die Story, gibt er wie bisher zurück."""
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.bis_aussen(story)
        vorher = self.main_weiter("a.txt")
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "hauptzweig_weiter")
        self.assertEqual(self.kopf(self.repo), vorher)
        self.assertEqual(self.eintrag(story)["status"], "geprueft_aussen")
        self.assertIn(("einarbeiten", "", story), self.arbeit())
        self.ok(takt.einmal())
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["status"], eintrag["auto_rueckgaben"]), ("zurueck", 1))
        self.assertIn("`einarbeiten_anfordern` (quelle main)", self.letzter("prueflauf.zurueckgeben")["daten"]["grund"])  # 0.15.0, Baustein b (B9)

    def test_nach_dem_bericht_weiter_gibt_der_takt_vor_jeder_pruefung_zurueck(self):
        """Eintrag 060: vor jeder Prüfung nur der Schritt `einarbeiten`, der einarbeitet oder (hier: dieselbe Datei) zurückgibt."""
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.main_weiter("a.txt")
        self.assertEqual([a for a in self.arbeit() if a[2] == story], [("einarbeiten", "", story)])
        self.ok(takt.einmal())
        self.assertEqual(self.eintrag(story)["status"], "zurueck")

    def test_unsauberes_produkt_verweigert_ohne_halben_stand(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.bis_aussen(story)
        (self.repo / "README.md").write_text("geändert\n", encoding="utf-8")
        vorher = self.kopf(self.repo)
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "produkt_nicht_sauber")
        self.assertEqual((self.kopf(self.repo), self.eintrag(story)["status"]), (vorher, "geprueft_aussen"))

    def test_scheitert_die_abnahme_nach_dem_vorspulen_geht_main_zurueck(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.bis_aussen(story)
        vorher = self.kopf(self.repo)
        echt = kern.nachweis

        def kaputt(art, *rest, **benannt):
            if art == "backlog.abnehmen":
                raise kern.Verweigert("platte_voll")
            return echt(art, *rest, **benannt)
        from unittest import mock
        with self.als("a1-po"), mock.patch.object(kern, "nachweis", side_effect=kaputt):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "platte_voll")
        self.assertEqual((self.kopf(self.repo), self.eintrag(story)["status"]), (vorher, "geprueft_aussen"))

    def test_mensch_spult_eine_alte_abgenommene_story_vor(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.nein(integration.integrieren_mensch("gruender", story), "nur_mensch_im_eigenen_terminal")
        with self.als(None):
            self.nein(integration.integrieren_mensch("gruender", story), "nur_abgenommene_story")
            self.nein(integration.integrieren_mensch("gruender", "S-99"), "eintrag_unbekannt")
        with kern.transaktion() as db:  # Wie S-1 bis S-3 in Gruenders Firma: abgenommen vor Eintrag 040, nie im Hauptzweig.
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
        with self.als(None):
            daten = self.ok(integration.integrieren_mensch("gruender", story))
            self.assertEqual(daten["vorgespult"][0]["neu"], self.kopf(ordner))
            self.assertEqual(self.ok(integration.integrieren_mensch("gruender", story))["schon_drin"], [PRODUKT])
        self.assertEqual(self.letzter("integration.vorspulen")["agent"], "mensch:gruender")
        self.assertEqual(self.kopf(self.repo), self.kopf(ordner))

    def test_cli(self):
        import cli
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
        with self.als(None):
            self.assertEqual(cli.main(["produkt", "integrieren", story]), 0)

    def test_verwerfen_laesst_zweig_und_hauptzweig(self):
        """Eintrag 048: Verwerfen löscht keine Arbeit. Der Zweig der Story bleibt, der Hauptzweig rückt nicht vor, Integrieren verweigert weiter. S-654: Den
        sauberen Arbeitsbaum räumt die Plattform."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        commit, vorher = self.kopf(ordner), self.kopf(self.repo)
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", story, "überholt"))
            self.nein(integration.integrieren_mensch("gruender", story), "nur_abgenommene_story")
        self.assertFalse(ordner.exists())
        self.assertEqual(self.git(self.repo, "rev-parse", f"refs/heads/story/{story}"), commit)
        self.assertEqual(self.kopf(self.repo), vorher)
        self.assertNotIn(story, [a[2] for a in self.arbeit()])

    def test_arbeitsbaum_nennt_die_git_form(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            daten = self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))
        self.assertEqual(daten["git"], f"git -C werkstatt/{story}/{PRODUKT}")
        # 0.15.0, Baustein b (B9): Der Hinweis nennt die Werkzeuge, nie schreibendes git
        self.assertIn(f"`commit_erstellen` mit eintrag_id {story}, produkt {PRODUKT}", daten["hinweis"])
        self.assertIn("`einarbeiten_anfordern` mit quelle main", daten["hinweis"])
        for wort in (" add", " commit -m", " merge"):
            self.assertNotIn(f"git -C werkstatt/{story}/{PRODUKT}{wort}", daten["hinweis"])

    def test_takt_zurueck_verweigert_bei_geaenderter_story(self):
        """Eintrag 060: Die Arbeit `integration` entsteht seither nur noch aus einem geänderten Stand, nicht mehr aus einem weiteren Hauptzweig."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        (ordner / "b.txt").write_text("nach dem Bericht\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", "nach dem Bericht")
        eintrag = next(a for a in takt.faellige_arbeit()[0] if a["art"] == "integration")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET geaendert = '2000-01-01T00:00:00+00:00' WHERE id = ?", (story,))
        self.nein(takt._integration_zurueck(eintrag), "story_geaendert")


class Pruefbefunde(HauptzweigHilfe):
    """Unabhängige Prüfung von Eintrag 040, H1, H2, M5, L1, L8: geprüft wird genau der berichtete Stand, ungültige Arbeitsbäume halten an."""

    def test_h1_commit_nach_der_teampruefung_kommt_nicht_in_main(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        vorher = self.kopf(self.repo)
        (ordner / "boese.txt").write_text("ungeprüft\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", "nach der Prüfung")
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(story), "stand_geaendert")
        self.assertIn(("integration", "", story), self.arbeit())
        with kern.transaktion() as db:  # Selbst wenn die Außenprüfung schon durch wäre: Die Abnahme spult nie auf den neuen Commit.
            db.execute("UPDATE eintraege SET status = 'geprueft_aussen' WHERE id = ?", (story,))
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "stand_geaendert")
        self.assertEqual(self.kopf(self.repo), vorher)
        self.ok(takt.einmal())
        self.assertEqual(self.eintrag(story)["status"], "zurueck")

    def test_h1_die_abnahme_spult_auf_den_berichteten_commit(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.bis_aussen(story)
        with kern.lesen() as db:
            soll = integration.berichtet(db, self.eintrag(story))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.assertEqual(self.kopf(self.repo), soll[PRODUKT])
        self.assertEqual(self.git(self.repo, "rev-parse", f"refs/heads/story/{story}"), soll[PRODUKT])  # S-654: der Arbeitsbaum ist geräumt

    def test_h2_losgeloest_oder_falscher_zweig_ist_nie_kein_code(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        (ordner / "a.txt").write_text("A\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", "A")
        self.git(ordner, "checkout", "--quiet", "--detach")
        with self.als("a1-autor-1"):
            self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]), "arbeitsbaum_ungueltig")
        self.git(ordner, "checkout", "--quiet", f"story/{story}")
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        self.git(ordner, "checkout", "--quiet", "-b", "anders")
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "stand_geaendert")
        self.assertIn(("integration", "", story), self.arbeit())

    def test_m5_ohne_hauptzweig_wartet_die_story_und_gruender_hoert_es_einmal(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.git(self.repo, "checkout", "--quiet", "--detach")
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertNotIn(story, [a["gegenstand"] for a in arbeit])
        self.assertIn({"gegenstand": story, "grund": "kein_hauptzweig", "produkte": [PRODUKT]}, uebersprungen)
        self.ok(takt.einmal())
        self.ok(takt.einmal())
        self.assertEqual(len([e for e in self.kette() if e["art"] == "takt.kein_hauptzweig"]), 1)
        zweite = self.story_bereit()
        with self.als("a1-autor-2"):
            fence = self.ok(backlog.ziehen(zweite))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(zweite, fence, PRODUKT))["ordner"]
        (ordner / "b.txt").write_text("B\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", "B")
        with self.als("a1-autor-2"):
            self.nein(backlog.bericht_abgeben(zweite, fence, "fertig", ["commit"]), "kein_hauptzweig")

    def test_l1_zuruecksetzen_nur_vom_eigenen_stand_und_mit_nachweis(self):
        alt = self.kopf(self.repo)
        neu = self.main_weiter("eins.txt")
        drittes = self.main_weiter("zwei.txt")
        integration.zuruecksetzen([{"produkt": PRODUKT, "zweig": "main", "alt": alt, "neu": neu}])
        self.assertEqual(self.kopf(self.repo), drittes, "Steht main nicht mehr auf dem eigenen Stand, bleibt er")
        self.assertEqual(self.letzter("integration.zuruecksetzen_fehlgeschlagen")["daten"]["kopf"], drittes)

    def test_l8_hooks_des_produkts_laufen_beim_vorspulen_nicht(self):
        hooks = self.repo / "werkzeug-hooks"
        hooks.mkdir()
        marke = self.home / "hook-lief"
        (hooks / "post-merge").write_text(f"#!/bin/sh\ntouch {marke}\n", encoding="utf-8")
        (hooks / "post-merge").chmod(0o755)
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.bis_aussen(story)
        self.git(self.repo, "config", "core.hooksPath", str(hooks))
        with self.als("a1-po"):  # Härtung zu 054: Die Konfiguration verweigert schon vor dem Merge.
            self.assertEqual(self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "git_konfiguration_unsicher")["daten"]["schluessel"], ["core.hookspath"])
        self.assertFalse(marke.exists())
        with self.als("a1-po"), mock.patch.object(integration.prueflauf, "git_konfiguration_pruefen"):  # Ohne die Prüfung hält `OHNE_HOOKS` (doppelt).
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.assertFalse(marke.exists())


class Abgleich(ZustimmungTest):
    """Eintrag 054, Teil C (e052-3): `./firma produkt abgleichen organisation` holt den HEAD von `geruest/` nach `refs/geruest/kopf` im Produkt. main und die
    Arbeitsbäume bleiben, kein Remote, kein FETCH_HEAD, kein Pfad des Gerüsts in Konfiguration oder Reflog. Eine Story führt den Ref zusammen, die Abnahme spult
    vor, danach entfällt `basis_nicht_im_produkt`."""

    def geruest_weiter(self, version="0.12.0", datei="plattformen/README.md", text="# Plattformen 0.12.0\n"):
        org = self.geruest / "model" / "organisation.yaml"
        self.schreiben(self.geruest, {datei: text, "model/organisation.yaml": org.read_text(encoding="utf-8").replace('"0.11.0"', f'"{version}"')})
        self.git(self.geruest, "add", "-A")
        self.git(self.geruest, *ZGIT_ICH, "commit", "--quiet", "-m", f"Gerüst {version}")
        return self.git(self.geruest, "rev-parse", "HEAD")

    def holen(self, mensch="gruender", produkt="organisation"):
        with self.als(None):
            return integration.geruest_holen_mensch(mensch, produkt)

    def ref(self):
        return subprocess.run(["git", "-C", str(self.repo), "rev-parse", "--verify", "-q", "refs/geruest/kopf"], capture_output=True, text=True, env=ZGIT_ENV).stdout.strip()

    def nachrichten(self):
        with kern.lesen() as db:
            return [(z["von"], z["an"], z["code"], z["decke"], z["vorgang"]) for z in db.execute("SELECT * FROM nachrichten WHERE vorgang = 'organisation' ORDER BY rowid")]

    def test_holt_den_kopf_ohne_main_und_arbeitsbaum_zu_bewegen(self):
        baum = self.home / "werkstatt" / "S-1" / "organisation"
        self.git(self.repo, "worktree", "add", "--quiet", "-b", "story/S-1", str(baum), "main")
        self.git(self.repo, "tag", "org-v0.12.0", self.start)  # Ein Tag aus O mit demselben Namen wie im Gerüst
        neu = self.geruest_weiter()
        self.git(self.geruest, "tag", "org-v0.12.0")
        main, kopf_baum = self.git(self.repo, "rev-parse", "main"), self.git(baum, "rev-parse", "HEAD")
        daten = self.ok(self.holen())
        self.assertEqual((daten["commit"], daten["ref"], daten["org_version"], daten["zweig"], daten["hauptzweig"]), (neu, "refs/geruest/kopf", "0.12.0", "main", main))
        self.assertEqual(self.ref(), neu)
        self.assertEqual((self.git(self.repo, "rev-parse", "main"), self.git(baum, "rev-parse", "HEAD")), (main, kopf_baum), "main und Arbeitsbaum unverändert")
        self.assertEqual(self.git(self.repo, "rev-parse", "org-v0.12.0"), self.start, "keine Tags aus dem Gerüst")
        self.assertEqual(self.git(self.repo, "remote"), "")
        self.assertFalse((self.repo / ".git" / "FETCH_HEAD").exists())
        self.assertFalse((self.repo / ".git" / "logs" / "refs" / "geruest").exists())
        pfad = str(self.geruest)
        for datei in [self.repo / ".git" / "config", *(self.repo / ".git" / "logs").rglob("*")]:
            if datei.is_file():
                self.assertNotIn(pfad, datei.read_text(encoding="utf-8", errors="replace"), str(datei))
        nachweis = self.letzter("integration.geruest_geholt")["daten"]
        self.assertEqual((nachweis["produkt"], nachweis["commit"], nachweis["ref"], nachweis["org_version"], nachweis["hauptzweig"]),
                         ("organisation", neu, "refs/geruest/kopf", "0.12.0", main))
        self.assertEqual(len([n for n in self.kette() if n["art"] == "integration.produkt_anlegen"]), 1, "kein zweiter Start für die Kette")
        self.assertEqual(sorted(n[1] for n in self.nachrichten()), ["einheit-o-po", "o1-po", "stabs-agent"])
        self.assertEqual({(n[0], n[2], n[3]) for n in self.nachrichten()}, {("mensch:gruender", "info.system.notice", "auto")})
        with kern.lesen() as db:
            text = db.execute("SELECT inhalt FROM nachrichten WHERE an = 'o1-po'").fetchone()["inhalt"]
        self.assertIn("`einarbeiten_anfordern` mit produkt organisation und quelle geruest", text)  # 0.15.0, Baustein b (B9)
        self.assertNotIn("merge refs/geruest/kopf", text)
        self.assertIn(neu[:12], text)
        vorher = (len(self.kette()), len(self.nachrichten()))
        self.assertEqual(self.nein(self.holen("sparring"), "schon_geholt")["daten"], {"commit": neu, "ref": "refs/geruest/kopf"})
        self.assertEqual((len([n for n in self.kette() if n["art"] == "integration.geruest_geholt" and n["ergebnis"] == "DECIDED"]), len(self.nachrichten())), (1, vorher[1]))

    def test_verweigerungen(self):
        self.nein(self.holen(), "schon_abgeglichen")
        self.geruest_weiter()
        self.nein(self.holen("x"), "kein_mensch")
        with self.als("stabs-agent"):
            self.nein(integration.geruest_holen_mensch("gruender", "organisation"), "nur_mensch_im_eigenen_terminal")
        self.nein(self.holen(produkt=""), "pflichtfeld_leer:produkt")
        self.nein(self.holen(produkt="../x"), "produkt_ungueltig")
        self.assertEqual(self.nein(self.holen(produkt="coaseAI"), "produkt_nicht_aus_geruest")["daten"]["erlaubt"], ["organisation"])
        m = modell_mit_o()
        m["platforms"]["produkt_pruefungen"].append({"produkt": "org2", "herkunft": "geruest", "pruefungen": ["unittest"], "quelle": "Test"})
        schreibe_json(kern.modell_pfad(), m)
        self.nein(self.holen(produkt="org2"), "produkt_unbekannt")
        (self.geruest / ".git").rename(self.geruest / "git-weg")
        self.nein(self.holen(), "geruest_ohne_commit")
        (self.geruest / "git-weg").rename(self.geruest / ".git")
        self.git(self.repo, "checkout", "--quiet", "--detach")
        self.nein(self.holen(), "kein_hauptzweig")
        self.git(self.repo, "checkout", "--quiet", "main")
        self.assertEqual(self.ref(), "")
        self.assertEqual([n for n in self.kette() if n["art"] == "integration.geruest_geholt" and n["ergebnis"] == "DECIDED"], [])

    def test_fehler_nach_dem_holen_laesst_keinen_ref_stehen(self):
        """4.3: Scheitert ein Schritt nach dem Fetch, steht der Ref wieder wie vorher; ein zweiter Aufruf bringt Nachweis und Nachricht, nicht `schon_geholt`."""
        neu = self.geruest_weiter()
        echt = integration._git

        def fetch_kaputt(ordner, *teile):
            if "fetch" in teile:
                return subprocess.CompletedProcess(["git"], 1, "", "kaputt")
            return echt(ordner, *teile)

        with mock.patch.object(integration, "_git", side_effect=fetch_kaputt):
            self.assertEqual(self.nein(self.holen(), "git_fehler")["daten"], {"schritt": "fetch"})

        def main_bewegt(ordner, *teile):
            antwort = echt(ordner, *teile)
            if "fetch" in teile:
                echt(self.repo, "update-ref", "refs/heads/main", self.start)  # wie eine Abnahme am Holen vorbei
            return antwort

        def remote_da(ordner, *teile):
            if teile[-1:] == ("remote",):
                return subprocess.CompletedProcess(["git"], 0, "origin\n", "")  # wie ein Remote, den die Konfiguration des Produkts beim Holen anlegte
            return echt(ordner, *teile)

        with mock.patch.object(integration, "_git", side_effect=remote_da):
            self.assertEqual(self.nein(self.holen(), "git_fehler")["daten"], {"schritt": "pruefen"})
        self.assertEqual(self.ref(), "", "kein Ref ohne Nachweis")
        self.assertEqual([n for n in self.kette() if n["art"] == "integration.geruest_geholt"], [])

        hauptzweig_vorher = self.git(self.repo, "rev-parse", "main")
        self.version({"mandates/a1.md": "# neu\n"})  # main steht jetzt weiter als start
        with mock.patch.object(integration, "_git", side_effect=main_bewegt):
            self.assertEqual(self.nein(self.holen(), "git_fehler")["daten"], {"schritt": "hauptzweig"})
        self.assertEqual(self.ref(), "", "kein Ref ohne Nachweis")
        self.git(self.repo, "reset", "--quiet", "--hard", hauptzweig_vorher)
        with mock.patch.object(integration.bus, "systemnachricht", side_effect=RuntimeError("kaputt")), mock.patch("sys.stderr"):
            self.nein(self.holen())
        self.assertEqual((self.ref(), self.nachrichten()), ("", []))
        self.assertEqual(self.ok(self.holen())["commit"], neu)
        self.assertEqual(self.ref(), neu)
        self.assertEqual(len(self.nachrichten()), 3)

    def test_konfiguration_des_produkts_fuehrt_beim_holen_nichts_aus(self):
        """e054-14: Der Fetch läuft mit Gruenders Rechten und liest die `.git/config` des Produkts, die ein Skript in der Werkstatt ändern kann (e052-28). Mit
        `objects/info/alternates` führte `core.alternateRefsCommand` beim Fetch einen Befehl aus, ebenso `core.fsmonitor`. Seit der Härtung zu 054 verweigert
        schon der erste git-Aufruf des Abgleichs (`git_konfiguration_unsicher`); entstehen beide erst zwischen Prüfung und Fetch, überschreibt `NUR_DATEI`
        die Schlüssel, und der nächste Aufruf verweigert."""
        neu = self.geruest_weiter()
        anderes = self.home / "anderes"
        self.git(self.home, "init", "--quiet", "-b", "main", str(anderes))
        alternates = self.repo / ".git" / "objects" / "info" / "alternates"
        marke = self.home / "befehl-lief"
        skript = self.home / "fsmonitor.sh"
        skript.write_text(f"#!/bin/sh\ntouch {marke}\n", encoding="utf-8")
        skript.chmod(0o755)
        self.git(self.repo, "config", "core.alternateRefsCommand", f"touch {marke}; true")
        alternates.write_text(f"{anderes / '.git' / 'objects'}\n", encoding="utf-8")
        daten = self.nein(self.holen(), "git_konfiguration_unsicher")["daten"]
        self.assertEqual(daten["schluessel"], ["core.alternaterefscommand", "objects/info/alternates"])
        self.assertFalse(marke.exists())
        self.assertEqual(self.ref(), "")
        self.assertEqual([n for n in self.kette() if n["art"] == "integration.geruest_geholt"], [])
        self.git(self.repo, "config", "--unset", "core.alternateRefsCommand")
        self.assertEqual(self.nein(self.holen(), "git_konfiguration_unsicher")["daten"]["schluessel"], ["objects/info/alternates"])
        alternates.unlink()
        echt = integration._git

        def alternates_beim_holen(ordner, *teile):  # wie ein Skript, das zwischen Prüfung und Fetch schreibt
            if "fetch" in teile:
                alternates.write_text(f"{anderes / '.git' / 'objects'}\n", encoding="utf-8")
                self.git(ordner, "config", "core.fsmonitor", str(skript))
                self.git(ordner, "config", "core.alternateRefsCommand", f"touch {marke}; true")
                with mock.patch.object(integration.prueflauf, "git_konfiguration_pruefen"):
                    return echt(ordner, *teile)
            return echt(ordner, *teile)

        try:
            with mock.patch.object(integration, "_git", side_effect=alternates_beim_holen):
                self.nein(self.holen(), "git_konfiguration_unsicher")  # der Aufruf nach dem Fetch sieht die neue Konfiguration
            self.assertFalse(marke.exists(), "weder core.alternateRefsCommand noch core.fsmonitor lief")
            self.assertEqual([n for n in self.kette() if n["art"] == "integration.geruest_geholt"], [])
        finally:
            alternates.unlink(missing_ok=True)
            self.git(self.repo, "config", "--unset", "core.fsmonitor")
            self.git(self.repo, "config", "--unset", "core.alternateRefsCommand")
        self.assertEqual(self.ok(self.holen())["commit"], neu)
        self.assertEqual(self.ref(), neu)

    def test_auto_wartung_startet_beim_holen_keinen_befehl(self):
        """Nachprüfung der Härtung zu 054: Nach dem Fetch startet git die Auto-Wartung, und deren gc ruft `gc.recentObjectsHook` über die Shell (git 2.53),
        mit Gruenders Rechten. Ein Skript in der Werkstatt setzt den Schlüssel in der gemeinsamen `.git/config` und macht gc fällig. Der Abgleich verweigert vor
        dem ersten git; ohne die Prüfung schaltet die Umgebung jedes Aufrufs die Auto-Wartung ab. Gegenprobe mit der Umgebung von vorher: Der Hook liefe."""
        neu = self.geruest_weiter()
        marke = self.home / "befehl-lief"
        for schluessel, wert in (("gc.recentObjectsHook", f"touch {marke}"), ("gc.auto", "1"), ("gc.autoDetach", "false"), ("maintenance.autoDetach", "false"),
                                 ("maintenance.auto", "true"), ("maintenance.strategy", "geometric"), ("maintenance.geometric-repack.auto", "1")):
            self.git(self.repo, "config", schluessel, wert)
        lose_objekte(self.repo, git_env=ZGIT_ENV)  # gc fällig, gültige Objekte älter als die Frist: erst dann fragt gc den Hook (Patch 0.16.7, W2)
        self.assertEqual(self.nein(self.holen(), "git_konfiguration_unsicher")["daten"]["schluessel"], ["gc.recentobjectshook"])
        self.assertFalse(marke.exists())
        self.assertEqual(self.ref(), "")
        with mock.patch.object(integration.prueflauf, "git_konfiguration_pruefen"):
            self.assertEqual(self.ok(self.holen())["commit"], neu)
        self.assertFalse(marke.exists(), "die Umgebung schaltet die Auto-Wartung ab, auch den geometrischen Repack")
        weiter = self.geruest_weiter(text="# Plattformen 0.12.0, zweiter Stand\n")
        alt = tuple(p for p in sicherung.GIT_OHNE_NETZ if p[0] not in ("gc.auto", "maintenance.auto"))
        with mock.patch.object(integration.prueflauf, "git_konfiguration_pruefen"), mock.patch.object(sicherung, "GIT_OHNE_NETZ", alt):
            self.assertEqual(self.ok(self.holen())["commit"], weiter)
        self.assertTrue(marke.exists(), "Gegenprobe: mit der Umgebung von vorher lief der Hook beim Holen")

    def test_fremder_ref_hilft_nicht_und_hauptzweig_mit_anderem_namen(self):
        self.geruest_weiter()
        version = self.version({"mandates/a1.md": "# neu\n"})
        self.git(self.repo, "update-ref", "refs/geruest/kopf", version)  # von Hand auf einen fremden Commit gesetzt
        self.nein(self.zustimmen(version), "basis_nicht_im_produkt")
        self.assertIn("./firma produkt abgleichen organisation --mensch gruender", self.nein(self.zustimmen(version))["daten"]["ersatz"])
        self.git(self.repo, "branch", "-m", "main", "haupt")
        daten = self.ok(self.holen())
        self.assertEqual((daten["zweig"], daten["hauptzweig"]), ("haupt", version))
        self.assertEqual(self.git(self.repo, "rev-parse", "haupt"), version)

    def test_pruefen_zeigt_den_hinweis(self):
        import cli
        self.assertNotIn("steht nicht auf dem Gerüst", cli._produkte()["info"])
        self.geruest_weiter()
        self.assertIn("organisation steht nicht auf dem Gerüst: ./firma produkt abgleichen organisation --mensch gruender", cli._produkte()["info"])
        self.assertTrue(cli._produkte()["ok"], "nur ein Hinweis")

    def test_ende_zu_ende(self):
        """Produkt anlegen; das Gerüst bekommt einen Commit; zustimmen gibt basis_nicht_im_produkt. Abgleichen, eine Story führt zusammen und hebt die Version, die
        Abnahme spult vor: `_kette` ist heil, basis_nicht_im_produkt entfällt, zustimmen kommt bis zu den Tests vor der Zustimmung. Team A1 steht für O1."""
        m = modell_mit_o()
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = ["organisation"]
        schreibe_json(kern.modell_pfad(), m)
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 10))
        erste = self.story_abnehmen({"mandates/a1.md": "# Mandat A1, Story\n"}, "0.11.1")
        neu = self.geruest_weiter()
        with mock.patch.object(zustimmung, "ORG_EINHEIT", "A"):
            self.nein(self.zustimmen(erste), "basis_nicht_im_produkt")
        self.ok(self.holen())
        zusammen = self.story_abnehmen(None, "0.12.1", zusammenfuehren=True)
        self.assertEqual(self.git(self.repo, "rev-parse", "main"), zusammen)
        self.git(self.repo, "merge-base", "--is-ancestor", neu, "main")
        with mock.patch.object(zustimmung, "ORG_EINHEIT", "A"):
            daten = self.nein(self.zustimmen(zusammen), "tests_ausstehend")["daten"]
        self.assertEqual(daten["commit"], zusammen)
        self.assertEqual(len([n for n in self.kette() if n["art"] == "integration.produkt_anlegen"]), 1)
        # Gegentest: Ein zweiter Eintrag integration.produkt_anlegen (statt der eigenen Art) verschöbe den Start der Kette und bräche sie.
        kern.nachweis("integration.produkt_anlegen", {"produkt": "organisation", "commit": neu, "herkunft": "geruest"}, akteur="mensch:gruender")
        with mock.patch.object(zustimmung, "ORG_EINHEIT", "A"):
            self.nein(self.zustimmen(zusammen), "hauptzweig_ohne_nachweis")

    def test_ende_zu_ende_ohne_eigene_aenderung(self):
        """Prüfung zu 054, Befund 7 (Spezifikation 4.4, erster Punkt): main von `organisation` trägt seit der Kopie keine eigene Änderung. Dann spult der Merge
        nur vor, der Kopf der Story ist der Commit des Gerüsts, ohne eigenen Commit. Bericht, Prüfungen und Abnahme gehen durch, die Abnahme spult main auf
        ihn vor, und `zustimmen` antwortet `keine_aenderung` (nicht `hauptzweig_ohne_nachweis`): `_kette` ist heil."""
        m = modell_mit_o()
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = ["organisation"]
        schreibe_json(kern.modell_pfad(), m)
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 10))
        self.assertEqual(self.git(self.repo, "rev-parse", "main"), self.start)
        neu = self.geruest_weiter()
        self.ok(self.holen())
        kopf = self.story_abnehmen(None, None, zusammenfuehren=True, eigener_commit=False)
        self.assertEqual(kopf, neu, "Fast-Forward: der Kopf der Story ist der Commit des Gerüsts")
        self.assertEqual(self.git(self.repo, "rev-parse", "main"), neu, "die Abnahme spult main vor")
        with mock.patch.object(zustimmung, "ORG_EINHEIT", "A"):
            self.nein(self.zustimmen(neu), "keine_aenderung")

    def story_abnehmen(self, dateien, version, zusammenfuehren=False, eigener_commit=True):
        """Der echte Weg wie `test_zustimmung.EchteAbnahme`: ziehen, Arbeitsbaum, committen (mit `zusammenfuehren` erst `merge refs/geruest/kopf`), berichten,
        Pflichtprüflauf grün, prüfen, abnehmen. Ohne `eigener_commit` nur der Merge, ohne Dateien, Version und Commit der Story (Spezifikation 4.4)."""
        story = self.story_bereit(self.feature) if getattr(self, "feature", None) else self.story_bereit()
        with kern.lesen() as db:
            self.feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (story,)).fetchone()["parent"]
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, "organisation"))["ordner"]
        if zusammenfuehren:
            fertig = subprocess.run(["git", "-C", str(ordner), *ZGIT_ICH, "merge", "--quiet", "--no-edit", "refs/geruest/kopf"], capture_output=True, text=True, env=ZGIT_ENV)
            if fertig.returncode != 0:  # Prüfung zu 054, Befund 7: nur der erwartete Konflikt in der Version, sonst stimmt der Test nicht
                self.assertEqual(self.git(ordner, "diff", "--name-only", "--diff-filter=U"), "model/organisation.yaml", fertig.stdout + fertig.stderr)
                self.schreiben(ordner, {"model/organisation.yaml": (self.geruest / "model" / "organisation.yaml").read_text(encoding="utf-8")})  # Konflikt gelöst
        if eigener_commit:
            self.schreiben(ordner, dateien or {})
            org = ordner / "model" / "organisation.yaml"
            org.write_text(re.sub(r'version: "[0-9.]+"', f'version: "{version}"', org.read_text(encoding="utf-8")), encoding="utf-8")
            self.git(ordner, "add", "-A")
            self.git(ordner, *ZGIT_ICH, "commit", "--quiet", "--no-edit", "-m", f"Story {story}")
        commit = self.git(ordner, "rev-parse", "HEAD")
        with self.als("a1-autor-1"):
            self.ok(self.bericht_mit_vollmessung(story, fence))  # Nacharbeit zu S-652: das Tor der Vollmessung gilt auch ohne Testkarte
        with kern.transaktion() as db:
            db.execute("INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) "
                       "VALUES (?, ?, 1, 'pflicht:unittest', 0, 'unittest', 'organisation', ?, 'gruen', '', '', 0, ?)", (f"PL-{story}", story, commit, kern.jetzt_iso()))
        partner_gruen()
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        return commit
