import json
import os
import subprocess
import sys
import textwrap
from datetime import timedelta
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest
from nachweis import entscheidung_buchen

import backlog
import kern
import planung

TEXT = dict(was="Was", fuer_wen="Wer", wozu="Wozu", konsequenz="Folge", qualitaet="Hoch")
KRITERIEN = [{"schluessel": "k1", "messbar": "Zahl > 0", "pruefart": "zahl"}]


def spaeter(minuten):
    zeitpunkt = kern.jetzt() + timedelta(minutes=minuten)
    return mock.patch.object(kern, "jetzt", lambda: zeitpunkt)


def fortsetzungen_verbrauchen(story):
    """Für Tests am Stand „Fortsetzungen des T-PO aufgebraucht“: FORTSETZEN_MAX gezählte Zeilen, ohne Runden, Grenze oder Zeitfenster zu verschieben."""
    with kern.transaktion() as db:
        for nummer in range(backlog.FORTSETZEN_MAX):
            db.execute("INSERT INTO fortsetzungen (id, story, runde, grenze, entscheidung, von, grund, halt, marken, zaehlt, ts) "
                       "VALUES (?, ?, 0, 0, ?, 'a1-po', 'verbraucht', '[]', '[]', 1, '2000-01-01T00:00:00+00:00')",
                       (f"FS-V{nummer}-{story}", story, f"D-V{nummer}-{story}"))


class Anlegen(FirmaTest):
    def test_ziel_vom_stab_ist_entwurf(self):
        with self.als("stabs-agent"):
            daten = self.ok(backlog.eintrag_anlegen("ziel", **TEXT))
        self.assertEqual(daten["status"], "entwurf")
        self.assertEqual(self.letzter()["art"], "backlog.eintrag_anlegen")

    def test_ziel_verboten(self):
        for agent in ("einheit-a-po", "a1-po", "a1-autor-1", "qs-pruefer-1", "unternehmensarchitekt"):
            with self.als(agent):
                self.nein(backlog.eintrag_anlegen("ziel", **TEXT), "ziel_nur_mensch_oder_stab")
        with self.als("stabs-agent"):
            self.nein(backlog.eintrag_anlegen("ziel", parent="Z-1", **TEXT), "ziel_ohne_parent")

    def test_ziel_vom_menschen_ist_bereit(self):
        with self.als(None):
            kennung = self.ok(backlog.ziel_anlegen_mensch("gruender", kriterien=KRITERIEN, **TEXT))["id"]
            self.assertEqual(self.letzter()["agent"], "mensch:gruender")
            self.nein(backlog.ziel_anlegen_mensch("gruender", kriterien=[], **TEXT), "ohne_kriterien")
            self.nein(backlog.ziel_anlegen_mensch("jemand", kriterien=KRITERIEN, **TEXT), "kein_mensch")
        self.nein(backlog.ziel_anlegen_mensch("gruender", kriterien=KRITERIEN, **TEXT), "nur_mensch_im_eigenen_terminal")
        self.assertEqual(self.ok(backlog.lesen(kennung))["status"], "bereit")

    def test_pflichtfelder_und_ebene(self):
        with self.als("stabs-agent"):
            self.nein(backlog.eintrag_anlegen("ziel", **{**TEXT, "konsequenz": ""}), "pflichtfeld_leer:konsequenz")
            self.nein(backlog.eintrag_anlegen("aufgabe", **TEXT), "ebene_ungueltig")

    def test_feature_nur_einheiten_po_unter_gueltigem_ziel(self):
        ziel = self.ziel_bereit()
        for agent in ("a1-po", "stabs-agent", "einheit-a-teamcoach"):
            with self.als(agent):
                self.nein(backlog.eintrag_anlegen("feature", parent=ziel, **TEXT), "feature_nur_einheiten_po")
        with self.als("einheit-a-po"):
            self.nein(backlog.eintrag_anlegen("feature", **TEXT), "parent_fehlt")
            self.nein(backlog.eintrag_anlegen("feature", parent="Z-99", **TEXT), "eintrag_unbekannt")
            self.nein(backlog.eintrag_anlegen("feature", parent=ziel, etappe="1", teams=["A1"], **TEXT), "ziel_ohne_planung")
        self.planung_offen(etappen=3)
        with self.als("einheit-a-po"):
            self.nein(backlog.eintrag_anlegen("feature", parent=ziel, etappe="E1", teams=["A1"], **TEXT), "etappe_ungueltig")
            self.nein(backlog.eintrag_anlegen("feature", parent=ziel, etappe="4", teams=["A1"], **TEXT), "etappe_ungueltig")
            self.nein(backlog.eintrag_anlegen("feature", parent=ziel, etappe="2", **TEXT), "teams_fehlen")
            self.nein(backlog.eintrag_anlegen("feature", parent=ziel, etappe="2", teams=["Q1"], **TEXT), "team_nicht_in_einheit")
            daten = self.ok(backlog.eintrag_anlegen("feature", parent=ziel, etappe="2", teams=["A1"], **TEXT))
            eintrag = self.ok(backlog.lesen(daten["id"]))
            self.assertEqual((eintrag["einheit"], eintrag["team"], eintrag["etappe"], eintrag["teams"]), ("A", None, "2", ["A1"]))
            self.nein(backlog.eintrag_anlegen("feature", parent=daten["id"], **TEXT), "parent_falsche_ebene")

    def test_feature_unter_ziel_im_entwurf_verboten(self):
        with self.als("stabs-agent"):
            ziel = self.ok(backlog.eintrag_anlegen("ziel", **TEXT))["id"]
        with self.als("einheit-a-po"):
            self.nein(backlog.eintrag_anlegen("feature", parent=ziel, **TEXT), "parent_nicht_gueltig")

    def test_feature_unter_epic(self):
        ziel = self.ziel_bereit()
        with self.als(None):
            epic = self.ok(backlog.epic_anlegen_mensch("gruender", ziel, kriterien=KRITERIEN, **TEXT))["id"]
            self.nein(backlog.epic_anlegen_mensch("gruender", epic, kriterien=KRITERIEN, **TEXT), "parent_nicht_gueltig")
            self.nein(backlog.epic_anlegen_mensch("gruender", ziel, kriterien=[], **TEXT), "ohne_kriterien")
        self.planung_offen()
        with self.als("einheit-a-po"):
            self.ok(backlog.eintrag_anlegen("feature", parent=epic, etappe="1", teams=["A1"], **TEXT))
            self.nein(backlog.abnehmen(epic), "ziel_nur_mensch")
        with self.als("stabs-agent"):
            self.nein(backlog.eintrag_anlegen("epic", parent=ziel, **TEXT), "epic_erst_mit_clustern")

    def test_story_nur_team_unter_eigener_einheit(self):
        feature = self.feature_bereit()
        with self.als("a1-autor-1"):
            self.nein(backlog.eintrag_anlegen("story", parent=feature, **TEXT), "planung_nicht_in_phase_teams")
        self.phase_teams(feature)
        for agent in ("a1-teamcoach", "qs-pruefer-1", "einheit-a-po", "stabs-agent"):
            with self.als(agent):
                self.nein(backlog.eintrag_anlegen("story", parent=feature, **TEXT), "story_nur_team")
        with self.als("q1-controller-1"):
            self.nein(backlog.eintrag_anlegen("story", parent=feature, **TEXT), "feature_anderer_einheit")
        with self.als("a1-autor-1"):
            story = self.ok(backlog.eintrag_anlegen("story", parent=feature, **TEXT))["id"]
            self.assertEqual(self.ok(backlog.lesen(story))["team"], "A1")
            self.assertEqual(self.ok(backlog.lesen(story))["etappe"], "1")
            self.nein(backlog.eintrag_anlegen("story", parent=story, **TEXT), "parent_falsche_ebene")
        with self.als("a1-po"):
            self.ok(backlog.eintrag_anlegen("story", parent=feature, **TEXT))


class Kriterien(FirmaTest):
    def _story(self):
        feature = self.feature_bereit()
        self.phase_teams(feature)
        with self.als("a1-autor-1"):
            return self.ok(backlog.eintrag_anlegen("story", parent=feature, **TEXT))["id"]

    def test_versioniert_und_nach_bereit_gesperrt(self):
        story = self._story()
        with self.als("a1-po"):
            self.assertEqual(self.ok(backlog.kriterium_setzen(story, "s1", "A", "urteil"))["version"], 1)
            self.assertEqual(self.ok(backlog.kriterium_setzen(story, "s1", "B", "urteil"))["version"], 2)
            eintrag = self.ok(backlog.lesen_voll(story))
            self.assertEqual(eintrag["kriterien"][0]["messbar"], "B")
            self.assertEqual(len(eintrag["kriterien_historie"]), 2)
            self.ok(backlog.bereit_setzen(story))
            # Eintrag 038: In offener Planung (Phase B, C) bleiben Kriterien versioniert änderbar, gesperrt ab dem Antrag.
            self.assertEqual(self.ok(backlog.kriterium_setzen(story, "s1", "C", "urteil"))["version"], 3)
        import planung
        planung_id = self.planung_von(story)["id"]
        with self.als("a1-po"):
            sprint = self.ok(planung.sprint_anlegen(planung_id, 1))["id"]
            self.ok(planung.story_einplanen(story, sprint))
        self.teams_fertig(planung_id)
        with self.als("a1-po"):
            self.nein(backlog.kriterium_setzen(story, "s1", "D", "urteil"), "kriterien_gesperrt")
            self.nein(backlog.kriterium_setzen(story, "s2", "D", "urteil"), "kriterien_gesperrt")

    def test_ut_und_am_setzen_keine_kriterien(self):
        story = self._story()
        for agent in ("a1-autor-1", "a1-teamcoach", "einheit-a-po", "qs-pruefer-1"):
            with self.als(agent):
                self.nein(backlog.kriterium_setzen(story, "s1", "A", "urteil"), "kriterien_nur_po")

    def test_form(self):
        story = self._story()
        with self.als("a1-po"):
            self.nein(backlog.kriterium_setzen(story, "s1", " ", "urteil"), "pflichtfeld_leer:messbar")
            self.nein(backlog.kriterium_setzen(story, "s1", "A", "gefuehl"), "pruefart_ungueltig")

    def test_feature_nur_eigene_einheit(self):
        ziel = self.ziel_bereit()
        self.planung_offen()
        with self.als("einheit-a-po"):
            feature = self.ok(backlog.eintrag_anlegen("feature", parent=ziel, etappe="1", teams=["A1"], **TEXT))["id"]
        with self.als("einheit-q-po"):
            self.nein(backlog.kriterium_setzen(feature, "f1", "A", "urteil"), "kriterien_nur_po")
            self.nein(backlog.bereit_setzen(feature), "bereit_nur_po")
        with self.als("einheit-a-po"):
            self.ok(backlog.kriterium_setzen(feature, "f1", "A", "urteil"))

    def test_ziel_kriterien_nur_stab(self):
        with self.als("stabs-agent"):
            ziel = self.ok(backlog.eintrag_anlegen("ziel", **TEXT))["id"]
            self.ok(backlog.kriterium_setzen(ziel, "z1", "A", "zahl"))
        with self.als("einheit-a-po"):
            self.nein(backlog.kriterium_setzen(ziel, "z2", "A", "zahl"), "kriterien_nur_po")


class Bereit(FirmaTest):
    def test_regeln(self):
        feature = self.feature_bereit()
        self.phase_teams(feature)
        with self.als("a1-autor-1"):
            story = self.ok(backlog.eintrag_anlegen("story", parent=feature, **TEXT))["id"]
            self.nein(backlog.bereit_setzen(story), "bereit_nur_po")
        with self.als("a1-po"):
            self.nein(backlog.bereit_setzen(story), "ohne_kriterien")
            self.ok(backlog.kriterium_setzen(story, "s1", "A", "urteil"))
            self.ok(backlog.bereit_setzen(story))
            self.nein(backlog.bereit_setzen(story), "status_falsch")

    def test_ziel_nur_ueber_freigabe(self):
        with self.als("stabs-agent"):
            ziel = self.ok(backlog.eintrag_anlegen("ziel", **TEXT))["id"]
            self.ok(backlog.kriterium_setzen(ziel, "z1", "A", "zahl"))
            self.nein(backlog.bereit_setzen(ziel), "ziel_nur_ueber_freigabe")


class Ziehen(FirmaTest):
    def test_nur_ut_des_teams(self):
        story = self.story_bereit()
        for agent in ("a1-po", "a1-teamcoach", "einheit-a-po", "qs-pruefer-1", "q1-controller-1", "stabs-agent"):
            with self.als(agent):
                self.nein(backlog.ziehen(story), "nur_ut_des_teams")
        with self.als("a1-autor-1"):
            daten = self.ok(backlog.ziehen(story))
            self.assertEqual(daten["fence"], 1)
            self.assertEqual(self.ok(backlog.lesen(story))["status"], "gezogen")

    def test_nur_stories_und_nur_bereit(self):
        feature = self.feature_bereit()
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(feature), "nur_stories_ziehbar")
        entwurf = self.story_entwurf(feature)
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(entwurf), "status_falsch")
            self.nein(backlog.ziehen("S-99"), "eintrag_unbekannt")

    def test_claim_ist_exklusiv_bis_zum_ablauf(self):
        story, fence = self.story_gezogen("a1-autor-1")
        with self.als("a1-autor-2"):
            self.nein(backlog.ziehen(story), "bereits_gezogen")
            with spaeter(241):
                neu = self.ok(backlog.ziehen(story))["fence"]
        self.assertEqual(neu, fence + 1)

    def test_minuten_begrenzt(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(story, minuten=0), "minuten_ungueltig")
            self.nein(backlog.ziehen(story, minuten=99999), "minuten_ungueltig")

    def test_zwei_prozesse_nur_einer_gewinnt(self):
        story = self.story_bereit()
        skript = textwrap.dedent(f"""
            import json, sys
            sys.path.insert(0, {str(PLATTFORMEN_ORDNER)!r})
            import backlog
            print(backlog.ziehen({story!r})["status"])
        """)
        prozesse = [
            subprocess.Popen([sys.executable, "-c", skript], stdout=subprocess.PIPE, env={**os.environ, "COASE_AGENT": agent})
            for agent in ("a1-autor-1", "a1-autor-2", "a1-autor-1", "a1-autor-2")
        ]
        ergebnisse = sorted(p.communicate(timeout=60)[0].decode().strip() for p in prozesse)
        self.assertEqual(ergebnisse, ["DECIDED", "REFUSED", "REFUSED", "REFUSED"])

    def test_eingeschraenktes_team_zieht_nicht(self):
        story = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("INSERT INTO einschraenkungen (id, art, ziel, grund, von, status, ts) VALUES ('EG-1', 'team', 'A1', 'g', 'stabs-agent', 'aktiv', 'x')")
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(story), "team_eingeschraenkt")


class Arbeitsbaum(FirmaTest):
    def setUp(self):
        super().setUp()
        self.repo = kern.home() / "produkte" / "werk"
        self.repo.mkdir(parents=True)
        leer = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for befehl in (["init", "-q", "-b", "main"], ["config", "user.name", "Firma"], ["config", "user.email", "firma@example.invalid"], ["commit", "-q", "--allow-empty", "-m", "start"]):
            subprocess.run(["git", "-C", str(self.repo), *befehl], check=True, env=leer)
        self.kennung, _, _ = self.story()

    def story(self):
        story = self.story_bereit()
        feature = self.ok(backlog.lesen(story))["parent"]
        return story, feature, self.ok(backlog.lesen(feature))["parent"]

    def test_arbeitsbaum_mit_claim(self):
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(self.kennung))["fence"]
            daten = self.ok(backlog.arbeitsbaum_anlegen(self.kennung, fence, "werk"))
            self.assertEqual({k: daten[k] for k in ("ordner", "zweig", "neu", "git")},
                             {"ordner": f"werkstatt/{self.kennung}/werk", "zweig": f"story/{self.kennung}", "neu": True, "git": f"git -C werkstatt/{self.kennung}/werk"})
            self.assertTrue((kern.home() / daten["ordner"] / ".git").exists())
            self.assertEqual(self.letzter()["art"], "backlog.arbeitsbaum_anlegen")
            self.assertFalse(self.ok(backlog.arbeitsbaum_anlegen(self.kennung, fence, "werk"))["neu"])

    def test_arbeitsbaum_verbote(self):
        with self.als("a1-autor-1"):
            self.nein(backlog.arbeitsbaum_anlegen(self.kennung, 1, "werk"), "kein_claim")
            fence = self.ok(backlog.ziehen(self.kennung))["fence"]
            self.nein(backlog.arbeitsbaum_anlegen(self.kennung, fence + 1, "werk"), "fence_veraltet")
            self.nein(backlog.arbeitsbaum_anlegen(self.kennung, fence, "gibt-es-nicht"), "produkt_unbekannt")
            for name in ("../werk", "-x", "a/b"):
                self.nein(backlog.arbeitsbaum_anlegen(self.kennung, fence, name), "produkt_ungueltig")
        with self.als("a1-po"):
            self.nein(backlog.arbeitsbaum_anlegen(self.kennung, fence, "werk"), "kein_claim")

    def test_arbeitsbaum_ohne_namen(self):
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(self.kennung))["fence"]
            self.assertEqual(self.ok(backlog.arbeitsbaum_anlegen(self.kennung, fence))["ordner"], f"werkstatt/{self.kennung}/werk")
            (kern.home() / "produkte" / "zweites" / ".git").mkdir(parents=True)
            self.nein(backlog.arbeitsbaum_anlegen(self.kennung, fence), "produkt_fehlt")

    def test_arbeitsbaum_fehler_von_git(self):
        (self.repo / ".git" / "HEAD").write_text("kaputt", encoding="utf-8")
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(self.kennung))["fence"]
            self.nein(backlog.arbeitsbaum_anlegen(self.kennung, fence, "werk"), "arbeitsbaum_fehlgeschlagen")

    def test_vorschlag_arbeitsbaum_nur_architekt(self):
        geruest = kern.geruest()
        geruest.mkdir(parents=True, exist_ok=True)
        leer = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for befehl in (["init", "-q", "-b", "main"], ["config", "user.name", "Firma"], ["config", "user.email", "firma@example.invalid"], ["commit", "-q", "--allow-empty", "-m", "start"]):
            subprocess.run(["git", "-C", str(geruest), *befehl], check=True, env=leer)
        with self.als("stabs-agent"):
            self.nein(backlog.vorschlag_arbeitsbaum("thema"), "nur_architekt")
        with self.als("unternehmensarchitekt"):
            self.nein(backlog.vorschlag_arbeitsbaum("../raus"), "thema_ungueltig")
            daten = self.ok(backlog.vorschlag_arbeitsbaum("thema"))
            self.assertEqual(daten["zweig"], "vorschlag/thema")
            ordner = kern.home() / daten["ordner"]
            self.assertTrue((ordner / ".git").is_dir(), "Ein eigener Klon: Im Worktree läge .git unter geruest/, das die Sandbox sperrt")
            self.assertEqual(subprocess.run(["git", "-C", str(ordner), "config", "--local", "user.email"], capture_output=True, text=True).stdout.strip(), "firma@example.invalid")
            self.assertFalse(self.ok(backlog.vorschlag_arbeitsbaum("thema"))["neu"])
            self.assertEqual(self.letzter()["art"], "backlog.vorschlag_arbeitsbaum")


class Bericht(FirmaTest):
    def test_erfolg_und_status(self):
        story, fence = self.story_gezogen()
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "Zwischenstand", fertig=False))
            eintrag = self.ok(backlog.lesen(story))
            self.assertEqual((eintrag["status"], eintrag["bericht_fertig"]), ("in_arbeit", 0))
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["beleg"]))
            eintrag = self.ok(backlog.lesen_voll(story))
            self.assertEqual((eintrag["status"], eintrag["bericht_fertig"]), ("in_arbeit", 1))
            self.assertEqual(len(eintrag["berichte"]), 2)
            self.nein(backlog.bericht_abgeben(story, fence, "nochmal", ["beleg"]), "bericht_bereits_fertig")

    def test_fremder_claim_falsches_token_ablauf(self):
        story, fence = self.story_gezogen("a1-autor-1")
        with self.als("a1-autor-2"):
            self.nein(backlog.bericht_abgeben(story, fence, "x", ["b"]), "nicht_dein_claim")
        with self.als("a1-autor-1"):
            self.nein(backlog.bericht_abgeben(story, fence + 1, "x", ["b"]), "fence_veraltet")
            self.nein(backlog.bericht_abgeben(story, fence, "x", []), "bericht_ohne_beleg")
            self.nein(backlog.bericht_abgeben(story, fence, " ", ["b"]), "pflichtfeld_leer:zusammenfassung")
            with spaeter(241):
                self.nein(backlog.bericht_abgeben(story, fence, "x", ["b"]), "claim_abgelaufen")

    def test_alter_claim_nach_neuem_ziehen_ist_tot(self):
        story, alt = self.story_gezogen("a1-autor-1")
        with spaeter(241):
            with self.als("a1-autor-2"):
                neu = self.ok(backlog.ziehen(story))["fence"]
                self.nein(backlog.bericht_abgeben(story, alt, "x", ["b"]), "fence_veraltet")
                self.ok(backlog.bericht_abgeben(story, neu, "x", ["b"]))
            with self.als("a1-autor-1"):
                self.nein(backlog.bericht_abgeben(story, neu, "x", ["b"]), "bericht_bereits_fertig")

    def test_status_falsch(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            self.nein(backlog.bericht_abgeben(story, 0, "x", ["b"]), "status_falsch")


class Pruefung(FirmaTest):
    def test_team_pruefung_nur_am(self):
        story = self.story_berichtet()
        for agent in ("a1-po", "a1-autor-1", "qs-pruefer-1", "einheit-a-teamcoach", "q1-teamcoach"):
            with self.als(agent):
                self.nein(backlog.team_pruefung(story), "nur_am_des_teams")
        with self.als("a1-teamcoach"):
            self.assertEqual(self.ok(backlog.team_pruefung(story))["status"], "geprueft_team")
            self.nein(backlog.team_pruefung(story), "status_falsch")

    def test_team_pruefung_braucht_fertigen_bericht(self):
        story, fence = self.story_gezogen()
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "status_falsch")
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "Zwischenstand", fertig=False))
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "status_falsch")

    def test_aussen_pruefung_nur_k5_nach_team(self):
        story = self.story_berichtet()
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(story), "status_falsch")
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        for agent in ("a1-teamcoach", "a1-po", "a1-autor-1", "q5-pruefer-1", "fehlerinjektion-1"):
            with self.als(agent):
                self.nein(backlog.aussen_pruefung(story), "nur_pruefzelle")
        with self.als("qs-pruefer-1"):
            self.assertEqual(self.ok(backlog.aussen_pruefung(story))["status"], "geprueft_aussen")


class Abnahme(FirmaTest):
    def _bis_aussen(self, feature=None):
        story = self.story_berichtet(story=self.story_bereit(feature) if feature else None)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        return story

    def test_story_nur_po_nach_aussenpruefung(self):
        story = self.story_berichtet()
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "status_falsch")
        story = self._bis_aussen()
        for agent in ("a1-autor-1", "a1-teamcoach", "qs-pruefer-1", "einheit-a-po"):
            with self.als(agent):
                self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "nur_po_des_teams")
        with self.als("a1-po"):
            self.assertEqual(self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))["status"], "abgenommen")
            self.assertEqual(self.ok(backlog.lesen(story))["abgenommen_von"], "a1-po")

    def test_nie_der_ersteller(self):
        """Ein PO, der zugleich UT ist, darf das Ergebnis nicht abnehmen, das er selbst erstellt hat."""
        story = self._bis_aussen()
        with kern.transaktion() as db:
            db.execute("UPDATE berichte SET agent = 'a1-po' WHERE eintrag = ?", (story,))
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "ersteller_nimmt_nicht_ab")

    def test_ersteller_prueft_nicht(self):
        story = self.story_berichtet()
        with kern.transaktion() as db:
            db.execute("UPDATE berichte SET agent = 'a1-teamcoach' WHERE eintrag = ?", (story,))
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "ersteller_prueft_nicht")
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with kern.transaktion() as db:
            db.execute("UPDATE berichte SET agent = 'qs-pruefer-1' WHERE eintrag = ?", (story,))
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(story), "ersteller_prueft_nicht")

    def test_feature_erst_wenn_alle_kinder_abgenommen(self):
        feature = self.feature_bereit()
        with self.als("einheit-a-po"):
            self.nein(backlog.abnehmen(feature), "keine_kinder")
        self.story_abgenommen(feature)
        offen = self._bis_aussen(feature)
        with self.als("einheit-a-po"):
            self.nein(backlog.abnehmen(feature), "kinder_offen")
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(offen, messungen=self.abnahme_messungen(offen)))
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(feature), "nur_einheiten_po")
        with self.als("einheit-q-po"):
            self.nein(backlog.abnehmen(feature), "nur_einheiten_po")
        with self.als("einheit-a-po"):
            self.assertEqual(self.ok(backlog.abnehmen(feature, messungen=self.feature_messungen(feature)))["status"], "abgenommen")
            self.nein(backlog.abnehmen(feature), "status_falsch")

    def test_ziel_nur_mensch_und_alle_kinder(self):
        ziel = self.ziel_bereit()
        feature = self.feature_bereit(ziel)
        for agent in ("stabs-agent", "einheit-a-po"):
            with self.als(agent):
                self.nein(backlog.abnehmen(ziel), "ziel_nur_mensch")
        with self.als(None):
            self.nein(backlog.ziel_abnehmen_mensch("gruender", ziel), "kinder_offen")
        self.story_abgenommen(feature)
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(feature, messungen=self.feature_messungen(feature)))
        self.nein(backlog.ziel_abnehmen_mensch("gruender", ziel), "nur_mensch_im_eigenen_terminal")
        with self.als(None):
            self.nein(backlog.ziel_abnehmen_mensch("gruender", feature), "nur_ziel_oder_epic")
            self.ziel_messen(ziel)  # 0.16.6, Befund 11
            self.assertEqual(self.ok(backlog.ziel_abnehmen_mensch("sparring", ziel))["status"], "abgenommen")
            self.nein(backlog.ziel_abnehmen_mensch("gruender", ziel), "status_falsch")


class Befund(FirmaTest):
    def test_einwand_stoppt_meinung_zaehlt(self):
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.assertEqual(self.ok(backlog.befund(story, "meinung", text="gefällt mir nicht"))["stoppt"], False)
            self.assertEqual(self.ok(backlog.befund(story, "meinung", text="noch eine"))["meinungen"], 2)
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            daten = self.ok(backlog.befund(story, "einwand", kriterium="s1", beleg="Test rot"))
            self.assertTrue(daten["stoppt"])
            self.assertEqual(daten["einwaende_offen"], 1)
            self.nein(backlog.aussen_pruefung(story), "einwand_offen")
        eintrag = self.ok(backlog.lesen(story))
        self.assertEqual(eintrag["einwaende_offen"], 1)
        self.assertEqual(eintrag["meinungen"], 2)
        self.assertEqual(self.ok(backlog.liste(status="geprueft_team"))["eintraege"][0]["einwaende_offen"], 1)

    def test_einwand_stoppt_auch_team_und_abnahme(self):
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.befund(story, "einwand", kriterium="s1", beleg="rot"))
            self.nein(backlog.team_pruefung(story), "einwand_offen")
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als("a1-autor-2"):
            self.ok(backlog.befund(story, "einwand", kriterium="s1", beleg="rot"))
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "einwand_offen")

    def test_einwand_braucht_kriterium_und_beleg(self):
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.nein(backlog.befund(story, "einwand", kriterium="s1"), "einwand_braucht_kriterium_und_beleg")
            self.nein(backlog.befund(story, "einwand", beleg="rot"), "einwand_braucht_kriterium_und_beleg")
            self.nein(backlog.befund(story, "einwand", kriterium="gibt-es-nicht", beleg="rot"), "kriterium_unbekannt")
            self.nein(backlog.befund(story, "meinung"), "pflichtfeld_leer:text")
            self.nein(backlog.befund(story, "laune", text="x"), "art_ungueltig")

    def test_nur_beteiligte(self):
        story = self.story_berichtet()
        for agent in ("q1-controller-1", "einheit-q-po", "fehlerinjektion-1"):
            with self.als(agent):
                self.nein(backlog.befund(story, "meinung", text="x"), "nicht_beteiligt")

    def test_nach_abnahme_kein_befund(self):
        story = self.story_abgenommen()
        with self.als("qs-pruefer-1"):
            self.nein(backlog.befund(story, "meinung", text="x"), "bereits_abgenommen")


class EinwandNachRueckgabe(FirmaTest):
    def test_einwand_nach_rueckgabe_stoppt_die_nacharbeit_nicht(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["b"]))
        with self.als("a1-teamcoach"):
            self.ok(backlog.zurueckgeben(story, "passt nicht"))
            antwort = backlog.befund(story, "einwand", kriterium="falsch", beleg="b")
            self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "kriterium_unbekannt"))
            self.assertEqual(antwort["daten"]["erlaubt"], ["s1"])
            self.assertEqual(self.ok(backlog.befund(story, "einwand", kriterium="s1", beleg="b"))["einwaende_offen"], 0)
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            self.ok(backlog.bericht_abgeben(story, fence, "nachgebessert", ["b"]))
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))


class Rueckgabe(FirmaTest):
    def test_neue_runde_loest_einwand_und_alten_claim(self):
        story, fence = self.story_gezogen("a1-autor-1")
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "x", ["b"]))
        with self.als("a1-teamcoach"):
            self.ok(backlog.befund(story, "einwand", kriterium="s1", beleg="rot"))
            self.assertEqual(self.ok(backlog.zurueckgeben(story, "Einwand s1"))["runde"], 2)
        eintrag = self.ok(backlog.lesen(story))
        self.assertEqual((eintrag["status"], eintrag["claim_agent"], eintrag["einwaende_offen"]), ("zurueck", None, 0))
        with self.als("a1-autor-1"):
            self.nein(backlog.bericht_abgeben(story, fence, "x", ["b"]), "status_falsch")
        with self.als("a1-autor-2"):
            neu = self.ok(backlog.ziehen(story))["fence"]
            self.assertGreater(neu, fence)
            self.ok(backlog.bericht_abgeben(story, neu, "x", ["b"]))
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))

    def test_wer_darf(self):
        story = self.story_berichtet()
        for agent in ("q1-controller-1", "einheit-a-po", "a1-autor-2", "stabs-agent"):
            with self.als(agent):
                self.nein(backlog.zurueckgeben(story, "g"), "rueckgabe_nicht_erlaubt")
        with self.als("qs-pruefer-1"):
            self.nein(backlog.zurueckgeben(story, " "), "pflichtfeld_leer:grund")
            self.ok(backlog.zurueckgeben(story, "g"))
            self.nein(backlog.zurueckgeben(story, "g"), "status_falsch")

    def test_nur_stories_nicht_nach_abnahme(self):
        feature = self.feature_bereit()
        with self.als("einheit-a-po"):
            self.nein(backlog.zurueckgeben(feature, "g"), "nur_stories")
        story = self.story_abgenommen()
        with self.als("a1-po"):
            self.nein(backlog.zurueckgeben(story, "g"), "status_falsch")


class Lesen(FirmaTest):
    def test_liste_filter(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            self.assertEqual([e["id"] for e in self.ok(backlog.liste(ebene="story"))["eintraege"]], [story])
            self.assertEqual(len(self.ok(backlog.liste(team="A1", status="bereit"))["eintraege"]), 1)
            self.assertEqual(self.ok(backlog.liste(team="Q1"))["eintraege"], [])
            self.assertEqual(len(self.ok(backlog.liste())["eintraege"]), 3)
        with self.als("fremd"):
            self.nein(backlog.liste(), "unbekannte_identitaet")

    def test_lesen_mit_kindern(self):
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        with self.als("a1-autor-1"):
            eintrag = self.ok(backlog.lesen_voll(feature))
            self.assertEqual([k["id"] for k in eintrag["kinder"]], [story])
            self.nein(backlog.lesen("F-99"), "eintrag_unbekannt")


class Fortsetzen(FirmaTest):
    """Eintrag 046 (z8-11): Verbote von `fortsetzen`, `ziehen` über der Rundengrenze, der Weg für Menschen und Halt C, der nicht gegen die Grenze zählt."""

    def runden(self, story, n, agent="a1-autor-1"):
        for _ in range(n):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))

    def entscheidung(self, story, agent="a1-po", titel=None, text="fortsetzen"):
        with self.als(agent):
            return self.ok(entscheidung_buchen("team", titel or f"{story} fortsetzen", ["fortsetzen", "anders schneiden"], text, "Begründung", "eine Runde", "2026-12-31", ["lesen"], story))["id"]

    def fortsetzen(self, story, **rest):
        kennung = self.entscheidung(story, **rest)
        with self.als("a1-po"):
            return backlog.fortsetzen(story, kennung)

    def setze(self, story, **werte):
        with kern.transaktion() as db:
            db.execute(f"UPDATE eintraege SET {', '.join(f'{k} = ?' for k in werte)} WHERE id = ?", (*werte.values(), story))

    def angehalten(self):
        story = self.story_bereit()
        self.runden(story, backlog.MAX_RUNDEN)
        return story

    def test_ziehen_ueber_der_rundengrenze_verweigert(self):
        story = self.angehalten()
        with self.als("a1-autor-2"):
            antwort = self.nein(backlog.ziehen(story), "angehalten")
        self.assertEqual(antwort["daten"]["grenze"], backlog.MAX_RUNDEN)
        self.assertIn("fortsetzen", antwort["daten"]["ersatz"])
        fortsetzungen_verbrauchen(story)
        self.nein(self.fortsetzen(story), "grenze_fortsetzen")  # VZ-7: die Fortsetzungen des T-PO sind aufgebraucht
        with self.als(None):
            daten = self.ok(backlog.fortsetzen_mensch("gruender", story, "weiter"))
        self.assertEqual((daten["grenze"], daten["halt"], daten["zaehlt"]), (5, ["runden"], False))
        self.runden(story, 1, "a1-autor-2")
        with self.als("a1-autor-2"):
            self.nein(backlog.ziehen(story), "angehalten")

    def test_verbote(self):
        story = self.angehalten()
        fortsetzungen_verbrauchen(story)
        feature = self.ok(backlog.lesen(story))["parent"]
        eigene = self.entscheidung(story)
        fremde = self.entscheidung(story, agent="a1-teamcoach")
        for agent in ("a1-teamcoach", "einheit-a-po", "a1-autor-1", "stabs-agent"):
            with self.als(agent):
                self.nein(backlog.fortsetzen(story, eigene), "nur_po_des_teams")
        andere = [self.entscheidung(story, titel=f"{story}7 fortsetzen"), self.entscheidung(story, titel=f"{story}-b fortsetzen"), self.entscheidung(story, titel="Sprint")]
        with self.als("a1-po"):
            self.nein(backlog.fortsetzen(feature, eigene), "nur_stories")
            self.nein(backlog.fortsetzen("S-99", eigene), "eintrag_unbekannt")
            self.nein(backlog.fortsetzen(story, "D-99"), "entscheidung_unbekannt")
            self.nein(backlog.fortsetzen(story, fremde), "entscheidung_nicht_deine")
            for kennung in andere:
                self.nein(backlog.fortsetzen(story, kennung), "entscheidung_fremd")
        geaendert = self.ok(backlog.lesen(story))["geaendert"]
        self.setze(story, geaendert=(kern.jetzt() + timedelta(minutes=1)).isoformat(timespec="seconds"))
        with self.als("a1-po"):
            self.nein(backlog.fortsetzen(story, eigene), "entscheidung_veraltet")
        self.setze(story, geaendert=geaendert)
        with kern.transaktion() as db:
            db.execute("INSERT INTO verben VALUES ('V-1', 'defer', ?, 'K-1', '', 'A', 'warten', '{}', 'stabs-agent', '1', 'offen', ?)", (story, kern.jetzt_iso()))
        with self.als("a1-po"):
            self.assertEqual(self.nein(backlog.fortsetzen(story, eigene), "zurueckgestellt")["daten"]["verb"], "V-1")
        with kern.transaktion() as db:
            db.execute("UPDATE verben SET status = 'geschlossen' WHERE id = 'V-1'")
        kern.sperre_nehmen("a1-autor-2", story, "L-9")
        with self.als("a1-po"):
            self.assertEqual(self.nein(backlog.fortsetzen(story, eigene), "laeuft")["daten"]["agent"], "a1-autor-2")
        kern.sperre_loesen("a1-autor-2", story)
        with mock.patch.object(planung, "ziehbar", return_value=(False, "sprint_nicht_aktiv")), self.als("a1-po"):
            self.nein(backlog.fortsetzen(story, eigene), "sprint_nicht_aktiv")
        kern.sperre_nehmen("a1-po", story, "L-9")  # Der eigene Lauf des T-PO an der Story hält ihn nicht auf.
        with self.als("a1-po"):
            self.nein(backlog.fortsetzen(story, eigene), "grenze_fortsetzen")  # VZ-7: Halt A zählt, die Fortsetzungen sind aufgebraucht
        kern.sperre_loesen("a1-po", story)
        with self.als(None):
            self.ok(backlog.fortsetzen_mensch("gruender", story, "weiter"))
        geaendert = self.ok(backlog.lesen(story))["geaendert"]
        self.setze(story, geaendert=(kern.jetzt() + timedelta(minutes=1)).isoformat(timespec="seconds"))
        with self.als("a1-po"):
            self.nein(backlog.fortsetzen(story, eigene), "entscheidung_veraltet")
        self.setze(story, geaendert=geaendert)
        self.nein(self.fortsetzen(story), "nicht_angehalten")
        with self.als("a1-autor-2"):
            self.ok(backlog.ziehen(story))
        self.nein(self.fortsetzen(story), "status_falsch")
        with self.als("a1-autor-2"):
            self.ok(backlog.zurueckgeben(story, "geht nicht"))
        antwort = self.nein(self.fortsetzen(story, titel="Ansatz B", text=f"Fortsetzen ({story})"), "grenze_fortsetzen")
        self.assertEqual(antwort["daten"]["hoechstens"], backlog.FORTSETZEN_MAX)
        self.assertIn(f"./firma story fortsetzen {story}", antwort["daten"]["ersatz"])
        self.setze(story, status="abgenommen")
        self.nein(self.fortsetzen(story), "status_falsch")

    def test_nur_alle_gaben_zurueck_zaehlt_nicht_gegen_die_grenze(self):
        """Ein Team mit einem einzigen T-UT, wie Q1 bis Q4: Jede Rückgabe ist Halt C. Jeder Zyklus kostet eine gezählte Runde, die Rundengrenze begrenzt ihn."""
        kern.json_schreiben(kern.overlay_ordner() / "a1-autor-2.json", {"id": "a1-autor-2", "status": "archiviert"})
        story = self.story_bereit()
        for _ in range(backlog.MAX_RUNDEN - 1):
            self.runden(story, 1)
            daten = self.ok(self.fortsetzen(story))
            self.assertEqual((daten["halt"], daten["zaehlt"]), (["alle_gaben_zurueck"], False))
        self.assertGreater(backlog.MAX_RUNDEN - 1, backlog.FORTSETZEN_MAX)
        self.runden(story, 1)
        fortsetzungen_verbrauchen(story)
        self.nein(self.fortsetzen(story), "grenze_fortsetzen")  # VZ-7: mit der Rundengrenze zählt es, aufgebraucht ist aufgebraucht
        with kern.lesen() as db:
            self.assertEqual(backlog.fortsetzungen_rest(db, story), 0)

    def test_t27_fortsetzen_max_null_t_po_setzt_nicht_fort(self):
        """T-27 (VZ-7): `FORTSETZEN_MAX` ist 2 (der Testname nennt den früheren Stand 0). Sind die Fortsetzungen aufgebraucht, verweigert der T-PO an der
        Rundengrenze mit `grenze_fortsetzen` und `hoechstens` 2, Gruender fährt fort; Halt C (alle fähigen T-UT haben zurückgegeben) bleibt dem T-PO und zählt nicht."""
        self.assertEqual(backlog.FORTSETZEN_MAX, 2)
        story = self.angehalten()
        fortsetzungen_verbrauchen(story)
        antwort = self.nein(self.fortsetzen(story), "grenze_fortsetzen")
        self.assertEqual(antwort["daten"]["hoechstens"], 2)
        with kern.lesen() as db:
            self.assertEqual(backlog.fortsetzungen_rest(db, story), 0)
        with self.als(None):
            self.assertEqual(self.ok(backlog.fortsetzen_mensch("gruender", story, "weiter"))["zaehlt"], False)
        andere = self.story_bereit()
        self.runden(andere, 1, "a1-autor-1")
        self.runden(andere, 1, "a1-autor-2")
        daten = self.ok(self.fortsetzen(andere))
        self.assertEqual((daten["halt"], daten["zaehlt"]), (["alle_gaben_zurueck"], False))

    def test_weg_fuer_menschen(self):
        story = self.angehalten()
        with self.als(None):
            self.nein(backlog.fortsetzen_mensch("gruender", story, " "), "pflichtfeld_leer:grund")
            self.nein(backlog.fortsetzen_mensch("jemand", story, "x"), "kein_mensch")
        self.nein(backlog.fortsetzen_mensch("gruender", story, "x"), "nur_mensch_im_eigenen_terminal")
        with self.als(None):
            daten = self.ok(backlog.fortsetzen_mensch("sparring", story, "Nimm den kleineren Schnitt"))
            self.nein(backlog.fortsetzen_mensch("gruender", story, "noch mal"), "nicht_angehalten")
        self.assertEqual((daten["grenze"], daten["halt"], daten["zaehlt"]), (5, ["runden"], False))
        nachweis = [e for e in self.kette() if e["art"] == "backlog.fortsetzen_mensch" and e["ergebnis"] == "DECIDED"][-1]
        self.assertEqual((nachweis["agent"], nachweis["daten"]["entscheidung"], nachweis["daten"]["nachricht"]), ("mensch:sparring", None, daten["nachricht"]))
        with self.als("a1-po"):
            nachricht = self.ok(__import__("bus").eingang())["nachrichten"]
        self.assertEqual([(n["von"], n["vorgang"], n["decke"]) for n in nachricht], [("mensch:sparring", story, "ask")])
        self.assertIn("das Sparring", nachricht[0]["inhalt"])
        with self.als("a1-autor-1"):
            self.assertEqual(self.ok(backlog.lesen_voll(story))["fortsetzungen"][0]["grund"], "Nimm den kleineren Schnitt")

    def test_abgelaufener_claim_ist_fuer_fortsetzen_ziehbar(self):
        """Prüfung zu 046: Läuft der Claim ohne fertigen Bericht ab, ist die Story wie im Takt ziehbar (`halt`, Zweig abgelaufen), für den T-PO und für Gruender.
        Ein lebender Claim bleibt status_falsch. Sonst stünde eine Story nach Halt B mit abgelaufenem Claim in einer Sackgasse."""
        vorbei = (kern.jetzt() - timedelta(minutes=1)).isoformat(timespec="seconds")
        lebt = (kern.jetzt() + timedelta(hours=1)).isoformat(timespec="seconds")
        for status, weg in (("gezogen", "t_po"), ("in_arbeit", "mensch")):
            story = self.angehalten()
            self.setze(story, status=status, claim_agent="a1-autor-2", claim_ablauf=lebt, bericht_fertig=0)
            if weg == "t_po":
                self.nein(self.fortsetzen(story), "status_falsch")
                self.setze(story, claim_ablauf=vorbei)
                fortsetzungen_verbrauchen(story)
                self.nein(self.fortsetzen(story), "grenze_fortsetzen")  # VZ-7: Die Story ist ziehbar, die Fortsetzungen sind aufgebraucht
                with self.als(None):
                    daten = self.ok(backlog.fortsetzen_mensch("gruender", story, "weiter"))
            else:
                with self.als(None):
                    self.nein(backlog.fortsetzen_mensch("gruender", story, "weiter"), "status_falsch")
                    self.setze(story, claim_ablauf=vorbei)
                    daten = self.ok(backlog.fortsetzen_mensch("gruender", story, "weiter"))
            self.assertEqual((daten["halt"], daten["grenze"]), (["runden"], backlog.MAX_RUNDEN + 1), weg)

    def test_zurueckgestellt_nennt_bedingung_und_frist(self):
        """Prüfung zu 046: Die Verweigerung zeigt, worauf das defer wartet; ein Zeitpunkt hat keine Obergrenze (OFFEN.md, e046-25)."""
        story = self.angehalten()
        with kern.transaktion() as db:
            db.execute("INSERT INTO verben VALUES ('V-1', 'defer', ?, 'K-1', '', 'A', 'warten', ?, 'stabs-agent', '1', 'offen', ?)",
                       (story, '{"bedingung": "2027-12-31"}', kern.jetzt_iso()))
        with self.als(None):
            daten = self.nein(backlog.fortsetzen_mensch("gruender", story, "weiter"), "zurueckgestellt")["daten"]
        self.assertEqual((daten["verb"], daten["bedingung"], daten["frist"]), ("V-1", "2027-12-31", ""))


class Verwerfen(FirmaTest):
    """Eintrag 048: Nur ein Mensch verwirft Ziel, Epic, Feature oder Story. Offene Nachfahren werden mit verworfen, Abgenommenes bleibt, der Grund steht
    nur in der Tabelle `verwerfungen`. Überall, wo `abgenommen` das Ende ist, gilt `verworfen` ebenso; Eltern brauchen mindestens ein abgenommenes Kind."""

    GRUND = "Überholt durch den neuen Schnitt, entschieden von Gruender"

    def verwerfen(self, kennung, mensch="gruender", grund=None):
        with self.als(None):
            return backlog.verwerfen_mensch(mensch, kennung, self.GRUND if grund is None else grund)

    def status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (kennung,)).fetchone()["status"]

    def setze(self, kennung, **werte):
        with kern.transaktion() as db:
            db.execute(f"UPDATE eintraege SET {', '.join(f'{k} = ?' for k in werte)} WHERE id = ?", (*werte.values(), kennung))

    def drei_stories(self):
        """Feature mit S-a abgenommen, S-b bereit, S-c im Entwurf, in einer freigegebenen Planung."""
        feature = self.feature_bereit()
        a = self.story_abgenommen(feature)
        b = self.story_bereit(feature)
        c = self.story_entwurf(feature)
        return feature, a, b, c

    def test_nur_mensch_und_pflichten(self):
        story = self.story_bereit()
        self.nein(backlog.verwerfen_mensch("gruender", story, self.GRUND), "nur_mensch_im_eigenen_terminal")
        self.nein(self.verwerfen(story, mensch="jemand"), "kein_mensch")
        self.nein(self.verwerfen(story, grund=" "), "pflichtfeld_leer:grund")
        self.nein(self.verwerfen("S-99"), "eintrag_unbekannt")
        self.assertEqual(self.status(story), "bereit")
        daten = self.ok(self.verwerfen(story))
        self.assertEqual((daten["id"], daten["eintrag"], daten["status"], daten["betroffen"]), ("VW-1", story, "verworfen", [story]))
        nachweis = [e for e in self.kette() if e["art"] == "backlog.verwerfen_mensch" and e["ergebnis"] == "DECIDED"][-1]
        self.assertEqual(nachweis["agent"], "mensch:gruender")
        self.assertNotIn("verwerfen", {f.werkzeug["name"] for f in backlog.WERKZEUGE}, "Für Agenten gibt es kein Werkzeug")

    def test_feature_mit_nachfahren_abgenommene_bleiben(self):
        feature, a, b, c = self.drei_stories()
        daten = self.ok(self.verwerfen(feature))
        self.assertEqual(daten["betroffen"], sorted([feature, b, c]))
        self.assertEqual(daten["bleiben"], [a])
        self.assertEqual([self.status(k) for k in (feature, a, b, c)], ["verworfen", "abgenommen", "verworfen", "verworfen"])
        with kern.lesen() as db:
            claims = [tuple(z) for z in db.execute("SELECT claim_agent, claim_instanz, claim_ablauf FROM eintraege WHERE id IN (?, ?)", (b, c))]
        self.assertEqual(claims, [(None, None, None)] * 2)

    def test_ziel_mit_epic_feature_und_story(self):
        ziel = self.ziel_bereit()
        p = self.planung_offen()
        with self.als(None):
            epic = self.ok(backlog.epic_anlegen_mensch("gruender", ziel, kriterien=KRITERIEN, **TEXT))["id"]
        feature = self.feature_bereit(epic)
        with self.als("einheit-q-po"):
            self.ok(planung.nicht_betroffen(p, ziel, "kein Beitrag"))
            self.ok(planung.einheit_fertig(p))
        with self.als("einheit-a-po"):
            self.ok(planung.einheit_fertig(p))
        story = self.story_entwurf(feature)
        daten = self.ok(self.verwerfen(ziel))
        self.assertEqual(daten["betroffen"], sorted([ziel, epic, feature, story]))
        self.assertEqual({self.status(k) for k in (ziel, epic, feature, story)}, {"verworfen"})

    def test_abgenommen_oder_schon_verworfen_verweigert(self):
        feature = self.feature_bereit()
        story = self.story_abgenommen(feature)
        self.assertEqual(self.nein(self.verwerfen(story), "status_falsch")["daten"]["status"], "abgenommen")
        andere = self.story_bereit(feature)
        self.ok(self.verwerfen(andere))
        self.assertEqual(self.nein(self.verwerfen(andere), "status_falsch")["daten"]["status"], "verworfen")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM verwerfungen").fetchone()[0], 1)

    def test_laufender_lauf_haelt_auf_auch_am_nachfahren(self):
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        kern.sperre_nehmen("a1-autor-1", story, "run-x")
        antwort = self.nein(self.verwerfen(story), "laeuft")
        self.assertEqual((antwort["daten"]["eintrag"], antwort["daten"]["agent"]), (story, "a1-autor-1"))
        self.assertIn("./firma stop", antwort["daten"]["ersatz"])
        self.assertEqual(self.nein(self.verwerfen(feature), "laeuft")["daten"]["eintrag"], story)
        kern.sperre_loesen("a1-autor-1", story)
        self.ok(self.verwerfen(feature))

    def test_lebender_claim_haelt_auf_bis_zum_ablauf(self):
        story, _ = self.story_gezogen()
        antwort = self.nein(self.verwerfen(story), "laeuft")
        self.assertEqual(antwort["daten"]["agent"], "a1-autor-1")
        self.assertEqual(antwort["daten"]["bis"], self.ok(backlog.lesen(story))["claim_ablauf"])
        self.assertIn("zurueckgeben", antwort["daten"]["ersatz"])
        with spaeter(300):
            self.ok(self.verwerfen(story))
        berichtet = self.story_berichtet()  # Mit fertigem Bericht ist der Claim keine laufende Arbeit mehr.
        self.ok(self.verwerfen(berichtet))

    def test_ziel_in_offener_zielfreigabe(self):
        import freigabe
        with self.als("stabs-agent"):
            ziel = self.ok(backlog.eintrag_anlegen("ziel", **TEXT))["id"]
            self.ok(backlog.kriterium_setzen(ziel, "k1", "m", "zahl"))
            antrag = self.ok(freigabe.freigabe_anfragen("ziel", "Z", "w", "r", "rb", "n", {"eintrag": ziel}))["id"]
        self.assertEqual(self.nein(self.verwerfen(ziel), "ziel_liegt_zur_freigabe")["daten"]["freigabe"], antrag)
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "nein"))
        self.ok(self.verwerfen(ziel))

    def test_ruecknahme_der_zielfreigabe_macht_kein_verworfenes_ziel_zum_entwurf(self):
        """Ein verworfenes Ziel schließt seine Planung ab. Nimmt Gruender danach die Freigabe des Sparrings zurück, bliebe sonst ein Entwurf übrig (wie ablauf-7)."""
        import freigabe
        with self.als("stabs-agent"):
            ziel = self.ok(backlog.eintrag_anlegen("ziel", **TEXT))["id"]
            self.ok(backlog.kriterium_setzen(ziel, "k1", "m", "zahl"))
            antrag = self.ok(freigabe.freigabe_anfragen("ziel", "Z", "w", "r", "rb", "n", {"eintrag": ziel}))["id"]
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "sparring"))
        p = self.planung_offen()
        daten = self.ok(self.verwerfen(ziel))
        self.assertEqual(daten["planung"], {p: {"status": "abgeschlossen", "aktive_etappe": 0}})
        self.assertEqual(self.letzter("planung.abgeschlossen")["daten"], {"planung": p, "verwerfung": "VW-1"})
        with self.als(None):
            antwort = self.nein(freigabe.ablehnen(antrag, "gruender", "doch nicht"), "status_falsch")
        self.assertEqual((antwort["daten"]["status"], antwort["daten"]["verwerfung"]), ("verworfen", "VW-1"))
        self.assertEqual(self.status(ziel), "verworfen")

    def test_atomar_bei_laufender_nachfahren_story(self):
        feature = self.feature_bereit()
        b = self.story_bereit(feature)
        c = self.story_entwurf(feature)
        kern.sperre_nehmen("a1-autor-2", c, "run-y")
        vorher = [self.status(k) for k in (feature, b, c)]
        self.nein(self.verwerfen(feature), "laeuft")
        self.assertEqual([self.status(k) for k in (feature, b, c)], vorher)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM verwerfungen").fetchone()[0], 0)
            self.assertIsNone(db.execute("SELECT wert FROM zaehler WHERE name = 'VW'").fetchone())
        self.assertFalse([e for e in self.kette() if e["art"] == "backlog.verwerfen_mensch" and e["ergebnis"] == "DECIDED"])

    def test_tabelle_nachweis_ohne_grund_und_lesen(self):
        feature, a, b, c = self.drei_stories()
        self.ok(self.verwerfen(feature, mensch="sparring"))
        with kern.lesen() as db:
            zeile = dict(db.execute("SELECT * FROM verwerfungen").fetchone())
        self.assertEqual({k: zeile[k] for k in ("id", "eintrag", "grund", "mensch")}, {"id": "VW-1", "eintrag": feature, "grund": self.GRUND, "mensch": "sparring"})
        self.assertEqual(json.loads(zeile["betroffen"]), sorted([feature, b, c]))
        self.assertTrue(zeile["ts"])
        nachweis = self.letzter("backlog.verwerfen_mensch")
        self.assertEqual((nachweis["agent"], nachweis["ergebnis"]), ("mensch:sparring", "DECIDED"))
        self.assertEqual(set(nachweis["daten"]), {"id", "eintrag", "betroffen", "marken", "abhaengigkeiten", "verben", "nachrichten", "planung"})
        self.assertNotIn("Überholt durch den neuen Schnitt", json.dumps(self.kette(), ensure_ascii=False))
        with self.als("a1-autor-1"):
            gelesen = self.ok(backlog.lesen(b))
            self.assertEqual(gelesen["status"], "verworfen")
            self.assertEqual({k: gelesen["verwerfung"][k] for k in ("id", "eintrag", "grund", "mensch")}, {"id": "VW-1", "eintrag": feature, "grund": self.GRUND, "mensch": "sparring"})
            self.assertIsNone(self.ok(backlog.lesen(a))["verwerfung"])
            self.assertIn({"id": b, "ebene": "story", "status": "verworfen"}, self.ok(backlog.lesen_voll(feature))["kinder"])

    def test_nachricht_an_po_und_stab_ohne_grund(self):
        story = self.story_bereit()
        daten = self.ok(self.verwerfen(story))
        with kern.lesen() as db:
            nachrichten = kern.zeilen(db.execute("SELECT * FROM nachrichten WHERE von = 'mensch:gruender' AND vorgang = ? ORDER BY id", (story,)))
        self.assertEqual(sorted(n["an"] for n in nachrichten), ["a1-po", "einheit-a-po", "stabs-agent"])
        self.assertEqual({(n["code"], n["decke"], n["vorgang"]) for n in nachrichten}, {("info.system.notice", "ask", story)})
        self.assertEqual(sorted(daten["nachrichten"]), sorted(n["id"] for n in nachrichten))
        for nachricht in nachrichten:
            self.assertIn("VW-1", nachricht["inhalt"])
            self.assertNotIn("Überholt", nachricht["inhalt"])

    def test_eltern_brauchen_ein_abgenommenes_kind(self):
        feature, a, b, c = self.drei_stories()
        self.ok(self.verwerfen(b))
        with self.als("einheit-a-po"):
            self.assertEqual(self.nein(backlog.abnehmen(feature), "kinder_offen")["daten"]["offen"], 1, "verworfen zählt nicht als offen")
        self.ok(self.verwerfen(c))
        with self.als("einheit-a-po"):
            self.assertEqual(self.ok(backlog.abnehmen(feature, messungen=self.feature_messungen(feature)))["status"], "abgenommen")

    def test_alle_kinder_verworfen_nimmt_niemand_ab(self):
        feature = self.feature_bereit()
        story = self.story_entwurf(feature)
        daten = self.ok(self.verwerfen(story))
        self.assertEqual(daten["eltern_ohne_abgenommene"], [feature])
        with self.als("einheit-a-po"):
            antwort = self.nein(backlog.abnehmen(feature), "kinder_alle_verworfen")
        self.assertEqual(antwort["daten"]["verworfen"], 1)
        self.assertIn("./firma verwerfen", antwort["daten"]["ersatz"])
        with self.als("einheit-a-po"):
            self.nein(backlog.abnehmen(self.feature_bereit()), "keine_kinder")

    def test_ziel_abnehmen_mit_verworfenem_feature(self):
        """Den ganzen Weg über Phase C und F prüft test_planung.Verwerfen; hier nur die Regel für Gruender."""
        ziel = self.ziel_bereit()
        f1 = self.feature_bereit(ziel)
        f2 = self.feature_bereit(ziel)
        self.setze(f1, status="abgenommen", abgenommen_von="einheit-a-po")
        self.ok(self.verwerfen(f2))
        with self.als(None):
            self.ziel_messen(ziel)  # 0.16.6, Befund 11
            self.assertEqual(self.ok(backlog.ziel_abnehmen_mensch("gruender", ziel))["status"], "abgenommen")
        anderes = self.ziel_bereit()
        nur = self.feature_bereit(anderes)
        self.assertEqual(self.ok(self.verwerfen(nur))["eltern_ohne_abgenommene"], [anderes])
        with self.als(None):
            self.nein(backlog.ziel_abnehmen_mensch("gruender", anderes), "kinder_alle_verworfen")

    def test_verworfene_story_nimmt_nichts_mehr_an(self):
        story = self.story_berichtet()
        self.ok(self.verwerfen(story))
        with self.als("a1-teamcoach"):
            self.nein(backlog.befund(story, "meinung", text="noch etwas"), "bereits_verworfen")
            self.nein(backlog.team_pruefung(story), "status_falsch")
        with self.als("a1-autor-2"):
            self.nein(backlog.ziehen(story), "status_falsch")
        with kern.transaktion() as db:
            db.execute("INSERT INTO verben VALUES ('V-1', 'defer', ?, 'K-1', '', 'A', 'warten', '{}', 'stabs-agent', '1', 'offen', ?)", (story, kern.jetzt_iso()))
        with self.als(None):
            self.assertEqual(self.nein(backlog.fortsetzen_mensch("gruender", story, "weiter"), "status_falsch")["daten"]["status"], "verworfen")
        with self.als("a1-po"):
            self.nein(backlog.zurueckgeben(story, "doch"), "status_falsch")
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "status_falsch")

    def test_nachricht_an_den_t_po_eines_features_ohne_story(self):
        """Prüfung zu 048: Ein Feature trägt kein Team, seine Teams stehen in `feature_teams`. Deren T-PO bekommt die Nachricht auch ohne Story darunter."""
        feature = self.feature_bereit()
        self.ok(self.verwerfen(feature))
        with kern.lesen() as db:
            an = sorted(z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE von = 'mensch:gruender' AND vorgang = ?", (feature,)))
        self.assertEqual(an, ["a1-po", "einheit-a-po", "stabs-agent"])


class VerwerfenNachLauf(FirmaTest):
    """0.13.0, Block 8 (VW-7, VW-8 vom 13.11.): Der Architekt verwarf eine Story, die der T-PO kurz zuvor fortgesetzt hatte bzw. an der gerade ein Lauf arbeitete.
    `laeuft` nennt jetzt Lauf und frische Fortsetzungen, eine frische Fortsetzung verweigert `fortsetzung_frisch` (außer `--trotz-fortsetzung`), und
    `--nach-lauf` merkt vor, wenn nur `laeuft` hindert. Die Ausführung im Takt prüft test_takt.VerwerfenNachLauf."""

    GRUND = "Überholt durch den neuen Schnitt, entschieden von Gruender"

    def verwerfen(self, kennung, mensch="gruender", **flags):
        with self.als(None):
            return backlog.verwerfen_mensch(mensch, kennung, self.GRUND, **flags)

    def status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (kennung,)).fetchone()["status"]

    def fortsetzung(self, story, von="a1-po", vor_minuten=10):
        """Eine Fortsetzung vor `vor_minuten` Minuten, ohne den Weg über den Halt; den echten Weg geht test_vw7."""
        ts = (kern.jetzt() - timedelta(minutes=vor_minuten)).isoformat(timespec="seconds")
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "FS")
            db.execute("INSERT INTO fortsetzungen (id, story, runde, grenze, entscheidung, von, grund, halt, marken, zaehlt, ts) "
                       "VALUES (?, ?, 1, 5, NULL, ?, 'weiter', '[\"runden\"]', '[]', 1, ?)", (kennung, story, von, ts))
        return kennung, ts

    def vormerkungen(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM verwerfungen_vorgemerkt ORDER BY rowid"))

    def verworfen_gezaehlt(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM verwerfungen").fetchone()[0]

    def test_laeuft_nennt_lauf_und_frische_fortsetzung(self):
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        andere = self.story_bereit(feature)
        self.story_gezogen(story=story)  # lebender Claim an der ersten Story
        kern.sperre_nehmen("a1-autor-2", andere, "L-7")  # laufender Lauf an der zweiten: Er geht dem Claim vor, auch wenn die Story später kommt
        fs, ts = self.fortsetzung(andere)
        daten = self.nein(self.verwerfen(feature), "laeuft")["daten"]
        self.assertEqual((daten["eintrag"], daten["agent"], daten["lauf"]), (andere, "a1-autor-2", {"run": "L-7", "agent": "a1-autor-2"}))
        self.assertNotIn("bis", daten)
        self.assertEqual(daten["fortsetzungen"], [{"id": fs, "story": andere, "von": "a1-po", "ts": ts}])
        self.assertTrue(daten["ersatz"].startswith(f'./firma verwerfen {feature} --grund "…" --nach-lauf --trotz-fortsetzung --mensch gruender:'), daten["ersatz"])
        self.assertIn(fs, daten["ersatz"])
        self.assertIn("./firma stop", daten["ersatz"])
        kern.sperre_loesen("a1-autor-2", andere)
        with self.als(None):  # Claim ohne Lauf: kein Lauf, dafür `bis`; das Sparring bekommt seinen eigenen Befehl
            daten = self.nein(backlog.verwerfen_mensch("sparring", story, self.GRUND), "laeuft")["daten"]
        self.assertEqual((daten["eintrag"], daten["agent"], daten["lauf"], daten["fortsetzungen"]), (story, "a1-autor-1", None, []))
        self.assertEqual(daten["bis"], self.ok(backlog.lesen(story))["claim_ablauf"])
        self.assertTrue(daten["ersatz"].startswith(f'./firma verwerfen {story} --grund "…" --nach-lauf --mensch sparring:'), daten["ersatz"])
        self.assertIn("zurueckgeben", daten["ersatz"])
        self.assertEqual((self.status(feature), self.verworfen_gezaehlt(), self.vormerkungen()), ("bereit", 0, []))

    def test_fortsetzung_frisch_verweigert(self):
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        fs, ts = self.fortsetzung(story, von="mensch:sparring")
        for kennung in (story, feature):  # auch am Elterneintrag: Die Fortsetzung hängt an einem Betroffenen
            daten = self.nein(self.verwerfen(kennung), "fortsetzung_frisch")["daten"]
            self.assertEqual(daten["fortsetzungen"], [{"id": fs, "story": story, "von": "mensch:sparring", "ts": ts}])
            self.assertTrue(daten["ersatz"].startswith(f'./firma verwerfen {kennung} --grund "…" --trotz-fortsetzung --mensch gruender:'), daten["ersatz"])
        self.assertEqual((self.status(story), self.verworfen_gezaehlt()), ("bereit", 0))
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT wert FROM zaehler WHERE name = 'VW'").fetchone())
        self.assertEqual(self.letzter("backlog.verwerfen_mensch")["daten"], {"grund": "fortsetzung_frisch", "handlung": "backlog.verwerfen_mensch", "freigabe_art": ""})
        self.assertNotIn("Überholt durch", json.dumps(self.kette(), ensure_ascii=False))

    def test_trotz_fortsetzung_verwirft(self):
        story = self.story_bereit()
        fs, _ = self.fortsetzung(story)
        daten = self.ok(self.verwerfen(story, trotz_fortsetzung=True))
        self.assertEqual((daten["status"], daten["trotz_fortsetzung"]), ("verworfen", [fs]))
        nachweis = self.letzter("backlog.verwerfen_mensch")
        self.assertEqual((nachweis["agent"], nachweis["daten"]["trotz_fortsetzung"]), ("mensch:gruender", [fs]))
        self.assertNotIn("Überholt durch", json.dumps(self.kette(), ensure_ascii=False))
        andere = self.story_bereit()  # ohne frische Fortsetzung wirkt das Flag nicht und steht nicht im Nachweis
        self.assertNotIn("trotz_fortsetzung", self.ok(self.verwerfen(andere, trotz_fortsetzung=True)))
        self.assertNotIn("trotz_fortsetzung", self.letzter("backlog.verwerfen_mensch")["daten"])

    def test_fortsetzung_nach_abgeschlossenem_lauf_ist_nicht_frisch(self):
        """Ereignisbasiert: Frisch ist eine Fortsetzung, solange kein Lauf an der Story ohne Fehler abgeschlossen ist, der nach ihr begann."""
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        fremde = self.story_bereit(feature)
        _, ts = self.fortsetzung(story, vor_minuten=10)
        vorher = (kern.jetzt() - timedelta(minutes=20)).isoformat(timespec="seconds")
        self.lauf_buchen("run-vorher", story=story, ende=vorher)
        self.lauf_buchen("run-fehler", story=story, is_error=True)
        self.lauf_buchen("run-fremd", story=fremde)
        self.lauf_buchen("run-gleich", story=story, ende=ts)  # dieselbe Sekunde wie die Fortsetzung zählt nicht
        self.nein(self.verwerfen(story), "fortsetzung_frisch")
        with kern.lesen() as db:
            self.assertEqual(backlog.fortsetzungen_frisch(db, [fremde]), [])
            self.assertEqual(backlog.fortsetzungen_frisch(db, [story], seit=ts), [], "seit: nur Fortsetzungen danach")
        self.lauf_buchen("run-danach", story=story)
        daten = self.ok(self.verwerfen(story))
        self.assertNotIn("trotz_fortsetzung", daten)

    def test_verwerfen_nach_lauf_vorgemerkt(self):
        story, _ = self.story_gezogen()
        kern.sperre_nehmen("a1-autor-1", story, "L-7")
        daten = self.ok(self.verwerfen(story, nach_lauf=True))
        self.assertEqual({k: daten[k] for k in ("id", "eintrag", "status", "betroffen", "laeuft", "run", "agent")},
                         {"id": "VV-1", "eintrag": story, "status": "vorgemerkt", "betroffen": [story], "laeuft": story, "run": "L-7", "agent": "a1-autor-1"})
        self.assertIn("L-7", daten["weiter"])
        self.assertEqual((self.status(story), self.verworfen_gezaehlt()), ("gezogen", 0))
        zeile = self.vormerkungen()[0]
        self.assertEqual({k: zeile[k] for k in ("id", "eintrag", "grund", "mensch", "run", "agent", "status", "verwerfung", "abbruch", "erledigt")},
                         {"id": "VV-1", "eintrag": story, "grund": self.GRUND, "mensch": "gruender", "run": "L-7", "agent": "a1-autor-1", "status": "offen",
                          "verwerfung": "", "abbruch": "", "erledigt": None})
        nachweis = self.letzter("backlog.verwerfen_vorgemerkt")
        self.assertEqual((nachweis["agent"], nachweis["ergebnis"], nachweis["daten"]),
                         ("mensch:gruender", "DECIDED", {"id": "VV-1", "eintrag": story, "betroffen": [story], "laeuft": story, "run": "L-7", "agent": "a1-autor-1"}))
        self.assertNotIn("Überholt durch", json.dumps(self.kette(), ensure_ascii=False))
        self.assertEqual(self.nein(self.verwerfen(story, nach_lauf=True), "bereits_vorgemerkt")["daten"]["vormerkung"], "VV-1")
        self.nein(self.verwerfen(story), "laeuft")  # ohne Flag bleibt es bei laeuft
        # Frische Fortsetzung: --nach-lauf allein reicht nicht, sie bewusst zu übersteuern.
        andere = self.story_bereit()
        fs, _ = self.fortsetzung(andere)
        kern.sperre_nehmen("a1-po", andere, "L-8")
        ersatz = self.nein(self.verwerfen(andere, nach_lauf=True), "fortsetzung_frisch")["daten"]["ersatz"]
        self.assertTrue(ersatz.startswith(f'./firma verwerfen {andere} --grund "…" --nach-lauf --trotz-fortsetzung --mensch gruender:'), ersatz)
        self.assertEqual(len(self.vormerkungen()), 1)
        daten = self.ok(self.verwerfen(andere, nach_lauf=True, trotz_fortsetzung=True))
        self.assertEqual((daten["id"], daten["agent"], daten["trotz_fortsetzung"]), ("VV-2", "a1-po", [fs]))
        self.assertEqual(self.letzter("backlog.verwerfen_vorgemerkt")["daten"]["trotz_fortsetzung"], [fs])
        # Lebender Claim ohne Lauf: vorgemerkt mit leerem Lauf und dem Inhaber des Claims.
        dritte, _ = self.story_gezogen(agent="a1-autor-2", story=self.story_bereit())
        daten = self.ok(self.verwerfen(dritte, nach_lauf=True))
        self.assertEqual((daten["id"], daten["run"], daten["agent"]), ("VV-3", "", "a1-autor-2"))
        self.assertIn("Claim von a1-autor-2", daten["weiter"])

    def test_vormerkung_nur_bei_laeuft(self):
        """`--nach-lauf` gilt nur, wenn `laeuft` der einzige Hinderungsgrund ist. Ohne laufende Arbeit verwirft es sofort; andere Gründe gehen vor."""
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        daten = self.ok(self.verwerfen(story, nach_lauf=True))
        self.assertEqual((daten["id"], daten["status"]), ("VW-1", "verworfen"))
        abgenommen = self.story_abgenommen(feature)
        kern.sperre_nehmen("a1-po", abgenommen, "L-7")
        self.assertEqual(self.nein(self.verwerfen(abgenommen, nach_lauf=True), "status_falsch")["daten"]["status"], "abgenommen")
        offen = self.story_bereit(feature)
        kern.sperre_nehmen("a1-autor-1", offen, "L-8")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'vorlage'")
        self.nein(self.verwerfen(offen, nach_lauf=True), "planung_eingefroren")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'freigegeben'")
        kern.sperre_loesen("a1-autor-1", offen)
        fs, _ = self.fortsetzung(offen)  # frisch ohne laufende Arbeit: das Flag hilft nicht, der Ersatz nennt es nicht
        ersatz = self.nein(self.verwerfen(offen, nach_lauf=True), "fortsetzung_frisch")["daten"]["ersatz"]
        self.assertTrue(ersatz.startswith(f'./firma verwerfen {offen} --grund "…" --trotz-fortsetzung --mensch gruender:'), ersatz)
        self.assertEqual(self.vormerkungen(), [])
        self.assertIsNone(self.letzter("backlog.verwerfen_vorgemerkt"))

    def test_vw7_fortsetzung_des_t_po_haelt_den_architekten_an(self):
        """Wiederholung VW-7: Der T-PO setzt eine Story über den echten Weg fort (seit VZ-7 nur Halt C: alle fähigen T-UT gaben zurück); der Architekt verwirft sie als Mensch ohne Flag."""
        story = self.story_bereit()
        for agent in ("a1-autor-1", "a1-autor-2"):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))
        with self.als("a1-po"):
            beschluss = self.ok(entscheidung_buchen("team", f"{story} fortsetzen", ["fortsetzen", "verwerfen"], "fortsetzen", "kleiner Schnitt", "eine Runde", "2026-12-31", ["lesen"], story))["id"]
            fs = self.ok(backlog.fortsetzen(story, beschluss))["id"]
        daten = self.nein(self.verwerfen(story), "fortsetzung_frisch")["daten"]
        self.assertEqual([(f["id"], f["von"]) for f in daten["fortsetzungen"]], [(fs, "a1-po")])
        self.assertEqual((self.status(story), self.verworfen_gezaehlt()), ("zurueck", 0))
        self.assertEqual(self.ok(self.verwerfen(story, trotz_fortsetzung=True))["trotz_fortsetzung"], [fs])


class GanzerWeg(FirmaTest):
    def test_jede_wirkung_steht_in_der_kette(self):
        ziel = self.ziel_bereit()
        feature = self.feature_bereit(ziel)
        self.story_abgenommen(feature)
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(feature, messungen=self.feature_messungen(feature)))
        arten = [e["art"] for e in self.kette()]
        for art in ("backlog.ziel_anlegen_mensch", "backlog.eintrag_anlegen", "backlog.kriterium_setzen", "backlog.bereit_setzen", "backlog.ziehen",
                    "backlog.bericht_abgeben", "backlog.team_pruefung", "backlog.aussen_pruefung", "backlog.abnehmen"):
            self.assertIn(art, arten)
        self.assertTrue(kern.kette_pruefen()["ok"])


class Besetzen(FirmaTest):
    """S-459 (Z-38 A-k9; A-16): `story besetzen` setzt bauend und fachreviewer, nur der T-PO des Teams. Hinter dem Schalter story_besetzen, ausgeliefert aus."""

    def ein(self):
        """Nur in der Fixture: der Gründer im eigenen Terminal (Nachbesserung, Befund 3)."""
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.BESETZEN_SCHALTER, "Probe in der Fixture"))

    def felder(self, story):
        with kern.lesen() as db:
            z = db.execute("SELECT bauend, fachreviewer FROM eintraege WHERE id = ?", (story,)).fetchone()
        return z["bauend"], z["fachreviewer"]

    def test_story_besetzen_nur_t_po(self):
        self.ein()
        story = self.story_bereit()
        for agent in ("einheit-a-po", "a1-autor-1", "a1-teamcoach", "qs-pruefer-1", "stabs-agent", "unternehmensarchitekt", "q1-po"):
            with self.als(agent):
                self.nein(backlog.story_besetzen(story, bauend="a1-autor-2"), "nur_po_des_teams")
        with self.als("a1-po"):
            daten = self.ok(backlog.story_besetzen(story, bauend="a1-autor-2", fachreviewer="a1-autor-1"))
        self.assertEqual((daten["bauend"], daten["fachreviewer"]), ("a1-autor-2", "a1-autor-1"))
        self.assertEqual(self.felder(story), ("a1-autor-2", "a1-autor-1"))
        self.assertEqual(self.letzter("backlog.story_besetzen")["daten"], {"id": story, "bauend": "a1-autor-2", "fachreviewer": "a1-autor-1"})

    def test_bauend_muss_bauender_t_ut_des_teams_sein(self):
        self.ein()
        story = self.story_bereit()
        with self.als("a1-po"):
            self.nein(backlog.story_besetzen(story), "pflichtfeld_leer:bauend")
            self.nein(backlog.story_besetzen(story, bauend="q1-controller-1"), "bauend_ungueltig")
            self.nein(backlog.story_besetzen(story, fachreviewer="q1-controller-1"), "fachreviewer_ungueltig")
            self.ok(backlog.story_besetzen(story, fachreviewer="a1-autor-1"))
        self.assertEqual(self.felder(story), ("", "a1-autor-1"), "ein leeres Feld bleibt, wie es ist")

    def test_s459_besetzen_aus_bleibt_aus(self):
        story = self.story_bereit()
        for agent in ("a1-po", "unternehmensarchitekt"):
            with self.als(agent):
                self.nein(backlog.story_besetzen(story, bauend="a1-autor-2"), "story_besetzen_aus")
        self.assertEqual(self.felder(story), ("", ""))


class FortsetzenRegression(FirmaTest):
    """S-459 (A-k9), seit S-1375 mit FORTSETZEN_MAX = 2: Sind die Fortsetzungen aufgebraucht, setzt der T-PO nicht fort. Regression zur Rundengrenze; Halt C bleibt dem T-PO (S-458, A5).
    Nachbesserung (Befund 1): eigener Name, damit die Klasse `Fortsetzen` (Eintrag 046) mit ihren sieben Tests samt dem Pflichtknoten
    `Fortsetzen::test_t27_fortsetzen_max_null_t_po_setzt_nicht_fort` nicht überschattet wird."""

    def runden(self, story, n, agent="a1-autor-1"):
        for _ in range(n):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))

    def test_t27_fortsetzen_max_null_t_po_setzt_nicht_fort(self):
        from nachweis import entscheidung_buchen
        story = self.story_bereit()
        self.runden(story, backlog.MAX_RUNDEN)
        self.assertEqual(backlog.FORTSETZEN_MAX, 2, "VZ-7: zweimal je Story")
        fortsetzungen_verbrauchen(story)
        with self.als("a1-po"):
            beschluss = self.ok(entscheidung_buchen("team", f"{story} fortsetzen", ["fortsetzen", "anders"], "fortsetzen", "Grund", "eine Runde",
                                                    "2026-12-31", ["lesen"], story))["id"]
            antwort = self.nein(backlog.fortsetzen(story, beschluss), "grenze_fortsetzen")
        self.assertEqual(antwort["daten"]["hoechstens"], 2)


if __name__ == "__main__":
    import unittest
    unittest.main()
