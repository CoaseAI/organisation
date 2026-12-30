"""0.13.0, Block 6 (Eintrag 060, lockert Eintrag 040): Der Takt arbeitet den Hauptzweig nach dem Bericht ohne Modell in den Story-Zweig ein, wenn kein Urteil
nötig ist; sonst gibt er wie bisher zurück. Echte temporäre git-Repos wie in `test_integration`.

S-653: Die Klassen `Eingearbeitet` und `Zurueck` stehen in `test_einarbeiten_zurueck.py`. Basisklasse und Hilfen bleiben hier."""
import os
import sqlite3
import subprocess
from unittest import mock

from hilfe import FirmaTest
from test_prueflauf import GIT_ENV, GIT_ICH, PROBE_TEST, PRODUKT, PrueflaufTest

import backlog
import integration
import kern
import prueflauf
import takt
import werkstatt

FIRMA = ("coaseAI Firma", "firma@noreply.coaseai.invalid")


class EinarbeitenTest(PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.repo = self.produkt()

    def kopf(self, ordner, ref="HEAD"):
        return self.git(ordner, "rev-parse", ref)

    def main_weiter(self, dateien):
        """Ein Commit auf main im Produkt, `dateien` {Pfad: Text oder None (löschen)}."""
        for name, text in dateien.items():
            pfad = self.repo / name
            if text is None:
                self.git(self.repo, "rm", "--quiet", "-r", name)
                continue
            pfad.parent.mkdir(parents=True, exist_ok=True)
            pfad.write_text(text, encoding="utf-8")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, *GIT_ICH, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "main weiter")  # Hooks im Test: nur die der Plattform zählen
        return self.kopf(self.repo)

    def bis_aussen(self, story):
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))

    def schritt(self, story):
        """Die fällige Arbeit `einarbeiten` der Story, ausgeführt wie im Takt (ohne Agentenläufe anderer Arbeit)."""
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story]
        self.assertEqual([a["art"] for a in arbeit], ["einarbeiten"])
        return takt._einarbeiten(arbeit[0])

    def zeilen(self, story):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM einarbeitungen WHERE story = ? ORDER BY rowid", (story,)))

    def berichtet(self, db_eintrag):
        with kern.lesen() as db:
            return integration.berichtet(db, db_eintrag)

    def pruefen(self, story, ergebnis="gruen"):
        """Prüflauf ohne echte Sandbox (wie `test_prueflauf.Ohne.test_automatische_rueckgabe_zaehlt_nicht_zu_max_runden`)."""
        with mock.patch.object(prueflauf, "sandbox_art", return_value="seatbelt"), mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True), \
                mock.patch.object(prueflauf, "_laufen", return_value=(ergebnis, "" if ergebnis == "gruen" else "exit 1", "")):
            return self.ok(prueflauf.ausfuehren(story))


class Fehler(EinarbeitenTest):
    def vorbereitet(self, dateien=None, main=None):
        story = self.story_bereit()
        ordner = self.berichten(story, dateien or {"a.txt": "A\n"})
        self.main_weiter(main or {"weiter.txt": "weiter\n"})
        return story, ordner, self.kopf(ordner)

    def nach_der_pruefung(self, danach):
        """`einarbeitbar` wie echt, danach `danach()`: etwas, das zwischen Prüfung und Merge im Arbeitsbaum geschieht."""
        echt = integration.einarbeitbar

        def pruefen(baum, main=None):
            ergebnis = echt(baum, main)
            danach()
            return ergebnis
        return mock.patch.object(integration, "einarbeitbar", side_effect=pruefen)

    def test_unversionierte_datei_zwischen_pruefung_und_merge_bleibt(self):
        """`read-tree -u` überschreibt keine unversionierte Datei: Der Schritt scheitert, nichts von ihm bleibt, die Datei bleibt."""
        story, ordner, alt = self.vorbereitet()
        with self.nach_der_pruefung(lambda: (ordner / "weiter.txt").write_text("fremd\n", encoding="utf-8")):
            daten = self.ok(self.schritt(story))
        self.assertEqual((daten["status"], daten["grund"]), ("zurueck", "einarbeiten_fehlgeschlagen"))
        self.assertEqual((self.kopf(ordner), self.git(ordner, "rev-parse", f"refs/heads/story/{story}")), (alt, alt))
        self.assertEqual((ordner / "weiter.txt").read_text(encoding="utf-8"), "fremd\n")
        self.assertEqual(self.git(ordner, "status", "--porcelain"), "?? weiter.txt")
        self.assertIn("der Takt hat nichts davon stehen lassen", self.letzter("prueflauf.zurueckgeben")["daten"]["grund"])
        self.assertIsNone(self.letzter("integration.einarbeiten_zuruecksetzen_fehlgeschlagen"))

    def test_fremder_commit_vor_dem_merge_bleibt(self):
        """Blinde Prüfung zu Block 6, H2 (a): Ein Commit zwischen Prüfung und Merge bleibt; der Takt baut nichts darauf und nimmt nichts zurück."""
        story, ordner, alt = self.vorbereitet()

        def committen():
            (ordner / "fremd.txt").write_text("fremd\n", encoding="utf-8")
            self.git(ordner, "add", "-A")
            self.git(ordner, *GIT_ICH, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "fremd")
        with self.nach_der_pruefung(committen):
            antwort = self.schritt(story)
        # S-1784: Der Kopf ist nicht mehr der gerechnete, also wird in diesem Schritt auch keine Rückgabe gebucht.
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "story_geaendert"))
        self.assertIsNone(self.letzter("prueflauf.zurueckgeben"))
        self.assertEqual(self.git(ordner, "rev-parse", "HEAD^"), alt)
        self.assertEqual(self.git(ordner, "log", "-1", "--format=%s"), "fremd")
        self.assertTrue((ordner / "fremd.txt").exists())
        self.assertFalse((ordner / "weiter.txt").exists())
        self.assertIsNone(self.letzter("integration.einarbeiten_zuruecksetzen_fehlgeschlagen"))

    def test_fremder_commit_auf_dem_merge_bleibt_und_stab_und_gruender_hoeren_es(self):
        """Blinde Prüfung zu Block 6, H2 (b): Scheitert nach dem Merge die Datenbank und steht schon ein fremder Commit darauf, setzt der Takt den Zweig nicht
        zurück (Compare-and-Swap), sondern meldet es an Stab und Gruender."""
        story, ordner, alt = self.vorbereitet()
        echt = kern.nachweis

        def kaputt(art, *rest, **benannt):
            if art == "integration.einarbeiten":
                (ordner / "fremd.txt").write_text("fremd\n", encoding="utf-8")
                self.git(ordner, "add", "-A")
                self.git(ordner, *GIT_ICH, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "fremd")
                raise kern.Verweigert("platte_voll")
            return echt(art, *rest, **benannt)
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        with mock.patch.object(kern, "nachweis", side_effect=kaputt):
            self.assertEqual(takt._starten(arbeit)["grund"], "platte_voll")
        self.assertEqual(self.git(ordner, "log", "-1", "--format=%s"), "fremd")
        self.assertEqual(self.git(ordner, "log", "-1", "--format=%an", "HEAD^"), FIRMA[0], "darunter der Merge-Commit der Firma")
        meldung = self.letzter("integration.einarbeiten_zuruecksetzen_fehlgeschlagen")
        self.assertEqual((meldung["ergebnis"], meldung["daten"]["alt"]), ("REFUSED", alt))
        with kern.lesen() as db:
            an = sorted(z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = ? AND code = 'info.system.notice'", (story,)))
        self.assertEqual(an, ["gruender", "stabs-agent"])
        self.assertEqual(self.eintrag(story)["status"], "in_arbeit", "keine Rückgabe ohne Transaktion; der nächste Takt sieht den geänderten Stand")
        self.assertIn(("integration", "", story), self.arbeit())

    def test_scheitert_das_zuruecknehmen_im_schritt_sagt_die_rueckgabe_es(self):
        """Blinde Prüfung zu Block 6, M2: Kann der Takt nicht sicher zurücknehmen, sagt die Rückgabe nicht „alter Stand“, sondern prüfen; Stab und Gruender
        hören es."""
        story, ordner, alt = self.vorbereitet()
        with mock.patch.object(integration, "_index_auf", return_value=False):  # nach dem Merge und nach dem Zurücknehmen „nicht sauber“
            daten = self.ok(self.schritt(story))
        self.assertEqual((daten["grund"], daten["produkte"]), ("zuruecksetzen_fehlgeschlagen", {PRODUKT: "zuruecksetzen_fehlgeschlagen"}))
        text = self.letzter("prueflauf.zurueckgeben")["daten"]["grund"]
        self.assertIn("nicht sicher zurücknehmen", text)
        self.assertNotIn("nichts davon stehen lassen", text)
        self.assertEqual(self.letzter("integration.einarbeiten_zuruecksetzen_fehlgeschlagen")["daten"]["story"], story)
        self.assertEqual(self.kopf(ordner), alt, "Zweig und Arbeitsbaum sind trotzdem zurück")

    def test_laufender_lauf_an_der_story_oder_beim_claim_inhaber(self):
        """Blinde Prüfung zu Block 6, M1: Ein Lauf an der Story oder ein Lauf des Claim-Inhabers (etwa sein Eingang) hält das Einarbeiten an, ohne git und ohne
        Versuch."""
        story, ordner, alt = self.vorbereitet()
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        for agent, gegenstand in (("a1-teamcoach", story), ("a1-autor-1", "eingang:a1-autor-1")):
            with kern.transaktion() as db:
                db.execute("DELETE FROM sperren")
                db.execute("INSERT INTO sperren (agent, gegenstand, run, ablauf) VALUES (?, ?, 'run-x', ?)", (agent, gegenstand, kern.in_minuten(30)))
            antwort = takt._starten(arbeit)
            self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "laeuft"), gegenstand)
        self.assertEqual((self.kopf(ordner), self.zeilen(story)), (alt, []))
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (f"einarbeiten::{story}",)).fetchone())
        with kern.transaktion() as db:
            db.execute("DELETE FROM sperren")
        self.assertEqual(self.ok(takt._einarbeiten(arbeit))["status"], "eingearbeitet")

    # --- S-712: die engere Sperre ---------------------------------------------

    INHABER = "a1-autor-1"

    def gezogen(self, agent=INHABER, arbeitsbaum=True):
        """Eine weitere Story, die `agent` gezogen hat, wahlweise mit Arbeitsbaum."""
        story = self.story_bereit()
        with self.als(agent):
            fence = self.ok(backlog.ziehen(story))["fence"]
            if arbeitsbaum:
                self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))
        return story

    def sperren_setzen(self, *paare):
        with kern.transaktion() as db:
            db.execute("DELETE FROM sperren")
            for nummer, (agent, gegenstand) in enumerate(paare):
                db.execute("INSERT INTO sperren (agent, gegenstand, run, ablauf) VALUES (?, ?, ?, ?)",
                           (agent, gegenstand, f"run-{nummer}", kern.in_minuten(30)))

    def retry_verb(self, kennung, gegenstand):
        with kern.transaktion() as db:
            db.execute("INSERT INTO verben VALUES (?, 'retry', ?, 'K-1', '', 'A', 'nochmal', '{}', 'stabs-agent', '1', 'offen', ?)",
                       (kennung, gegenstand, kern.jetzt_iso()))
        return f"retry:{kennung}"

    def lauf_gebucht(self, run, agent, story):
        with kern.transaktion() as db:
            db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, "
                       "kosten_usd, is_error, permission_denials) VALUES (?, ?, 'I-1', 'm', '0', ?, '', '', '', 'A', 'A1', 't', 't', 0, 0, 0, 0, '[]')",
                       (run, agent, story))

    def gesperrt(self, arbeit, ordner, alt, agent, gegenstand):
        """`laeuft`, ohne git (weder die Prüfung der Stände noch das Einarbeiten beginnt) und ohne Versuch."""
        with mock.patch.object(prueflauf, "_git", wraps=prueflauf._git) as git, \
                mock.patch.object(integration, "einarbeiten", wraps=integration.einarbeiten) as einarbeiten:
            antwort = takt._starten(arbeit)
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "laeuft"), (agent, gegenstand))
        self.assertEqual((git.call_count, einarbeiten.call_count), (0, 0), (agent, gegenstand))
        story = arbeit["gegenstand"]
        self.assertEqual((self.kopf(ordner), self.zeilen(story)), (alt, []), (agent, gegenstand))
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (f"einarbeiten::{story}",)).fetchone())

    def fertig_und_arbeit(self):
        story, ordner, alt = self.vorbereitet()
        return story, ordner, alt, next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)

    def test_lauf_des_inhabers_an_anderer_eigener_story_haelt_nicht_an(self):
        """S-712 (a)."""
        story, ordner, alt, _ = self.fertig_und_arbeit()
        andere = self.gezogen()
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        self.assertEqual(self.eintrag(story)["claim_agent"], self.INHABER)
        self.sperren_setzen((self.INHABER, andere))
        antwort = takt._starten(arbeit)
        self.assertEqual(antwort["status"], "DECIDED", antwort)
        self.assertNotEqual(self.kopf(ordner), alt)
        self.assertEqual(len(self.zeilen(story)), 1)

    def test_jeder_lauf_an_der_story_sperrt_gleich_welches_agenten(self):
        """S-712 (b)(1): auch als eingang-fremder Agent, als Inhaber selbst und neben einem erlaubten Lauf des Inhabers."""
        story, ordner, alt, _ = self.fertig_und_arbeit()
        andere = self.gezogen()
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        for agent in ("a1-teamcoach", "qs-pruefer-1", self.INHABER):
            self.sperren_setzen((agent, story))
            self.gesperrt(arbeit, ordner, alt, agent, story)
        self.sperren_setzen((self.INHABER, andere), ("a1-teamcoach", story))
        self.gesperrt(arbeit, ordner, alt, "a1-teamcoach", story)

    def test_retry_sperre_eines_anderen_agenten_an_der_story_sperrt(self):
        """S-712, Auftrag des E-PO (1): `retry:V-n` eines anderen Agenten, aufgelöst über das Verb (Story oder Lauf an der Story); fail-closed ohne
        auflösbares Verb oder ohne Lauf."""
        story, ordner, alt, arbeit = self.fertig_und_arbeit()
        self.lauf_gebucht("L-901", "a1-teamcoach", story)
        for gegenstand in (self.retry_verb("V-901", story), self.retry_verb("V-902", "L-901"), self.retry_verb("V-903", "L-999"), "retry:V-999"):
            self.sperren_setzen(("a1-teamcoach", gegenstand))
            self.gesperrt(arbeit, ordner, alt, "a1-teamcoach", gegenstand)

    def test_retry_sperre_eines_anderen_agenten_an_anderer_story_haelt_nicht_an(self):
        story, ordner, alt, arbeit = self.fertig_und_arbeit()
        self.lauf_gebucht("L-901", "a1-teamcoach", "S-999999")
        self.sperren_setzen(("a1-teamcoach", self.retry_verb("V-901", "L-901")))
        self.assertEqual(takt._starten(arbeit)["status"], "DECIDED")
        self.assertNotEqual(self.kopf(ordner), alt)

    def test_lauf_des_inhabers_ohne_eigene_story_sperrt_bei_eingang_und_retry(self):
        """S-712 (b)(2), je einzeln. Auch ein retry, dessen Verb eine andere eigene Story nennt, sperrt: Sein Gegenstand ist keine Story."""
        story, ordner, alt, _ = self.fertig_und_arbeit()
        andere = self.gezogen()
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        self.lauf_gebucht("L-901", self.INHABER, andere)
        retry = self.retry_verb("V-901", "L-901")
        for gegenstand in (f"eingang:{self.INHABER}", retry):
            with self.subTest(gegenstand=gegenstand):
                self.sperren_setzen((self.INHABER, gegenstand))
                self.gesperrt(arbeit, ordner, alt, self.INHABER, gegenstand)

    def test_inhaber_gegenstand_unbekannt_oder_keine_story_sperrt(self):
        """S-712 (c)."""
        story, ordner, alt, arbeit = self.fertig_und_arbeit()
        feature = self.eintrag(story)["parent"]
        for gegenstand in ("S-999999", feature, "auftrag:0123456789abcdef", "sitzung:T-1", "", "S-1/.."):
            self.sperren_setzen((self.INHABER, gegenstand))
            self.gesperrt(arbeit, ordner, alt, self.INHABER, gegenstand)

    def test_inhaber_story_ohne_seinen_claim_sperrt(self):
        """S-712 (c): nicht gezogen, von einem anderen gezogen, Claim abgelaufen; jeweils trotz Arbeitsbaum, wo es einen gibt."""
        story, ordner, alt, _ = self.fertig_und_arbeit()
        offen = self.story_bereit()
        fremd = self.gezogen("a1-autor-2")
        abgelaufen = self.gezogen()
        self.setze(abgelaufen, claim_ablauf="2000-01-01T00:00:00+00:00")
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        for gegenstand in (offen, fremd, abgelaufen):
            self.sperren_setzen((self.INHABER, gegenstand))
            self.gesperrt(arbeit, ordner, alt, self.INHABER, gegenstand)

    def test_inhaber_story_ohne_eigenen_arbeitsbaum_sperrt(self):
        """S-712 (c): ohne Arbeitsbaum, mit leerem Ordner und mit einem `.git`, das auf den Arbeitsbaum der berichteten Story zeigt."""
        story, ordner, alt, _ = self.fertig_und_arbeit()
        andere = self.gezogen(arbeitsbaum=False)
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        self.sperren_setzen((self.INHABER, andere))
        self.gesperrt(arbeit, ordner, alt, self.INHABER, andere)
        baum = self.home / "werkstatt" / andere / PRODUKT
        baum.mkdir(parents=True)
        self.gesperrt(arbeit, ordner, alt, self.INHABER, andere)
        (baum / ".git").write_text((ordner / ".git").read_text(encoding="utf-8"), encoding="utf-8")
        self.gesperrt(arbeit, ordner, alt, self.INHABER, andere)

    def test_die_sperre_zaehlt_auch_in_der_transaktion(self):
        """S-712 (d): Beginnt der Lauf erst nach der ersten Prüfung, verweigert die zweite in der Transaktion."""
        story, ordner, alt, arbeit = self.fertig_und_arbeit()

        def dazwischen(*_):
            self.sperren_setzen((self.INHABER, f"eingang:{self.INHABER}"))
            return {}
        with mock.patch.object(integration, "objekte_vorab", side_effect=dazwischen), \
                mock.patch.object(integration, "einarbeiten", wraps=integration.einarbeiten) as einarbeiten:
            self.assertEqual(takt._starten(arbeit)["grund"], "laeuft")
        self.assertEqual((einarbeiten.call_count, self.kopf(ordner), self.zeilen(story)), (0, alt, []))

    def test_retry_sperre_eines_anderen_agenten_zaehlt_auch_in_der_transaktion(self):
        """S-712 (b)(1), KA-135: Beginnt die `retry:V-n`-Sperre eines anderen Agenten an der Story erst nach der ersten Prüfung, verweigert die zweite;
        je für ein Verb auf die Story und auf einen Lauf an ihr."""
        story, ordner, alt, arbeit = self.fertig_und_arbeit()
        self.lauf_gebucht("L-901", "a1-teamcoach", story)
        for form, retry in (("verb_auf_story", self.retry_verb("V-901", story)), ("verb_auf_lauf", self.retry_verb("V-902", "L-901"))):
            with self.subTest(form=form):
                self.sperren_setzen()  # die erste Prüfung sieht keinen Lauf

                def dazwischen(*_, sperre=retry):
                    self.sperren_setzen(("a1-teamcoach", sperre))
                    return {}
                with mock.patch.object(integration, "objekte_vorab", side_effect=dazwischen) as vorab, \
                        mock.patch.object(integration, "einarbeiten", wraps=integration.einarbeiten) as einarbeiten:
                    antwort = takt._starten(arbeit)
                self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "laeuft"), antwort)
                self.assertEqual((vorab.call_count, einarbeiten.call_count, self.kopf(ordner), self.zeilen(story)), (1, 0, alt, []))
                with kern.lesen() as db:
                    self.assertIsNone(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (f"einarbeiten::{story}",)).fetchone())

    def test_inhaber_kann_an_der_berichteten_story_weder_committen_noch_einarbeiten(self):
        """S-712 (d): Während seines Laufs an einer anderen Story bleibt der berichtete Stand für ihn zu."""
        story, ordner, alt, _ = self.fertig_und_arbeit()
        andere = self.gezogen()
        self.sperren_setzen((self.INHABER, andere))
        fence = self.eintrag(story)["fence"]
        (ordner / "nachher.txt").write_text("nachher\n", encoding="utf-8")
        with self.als(self.INHABER):
            self.nein(werkstatt.commit_erstellen(story, fence, PRODUKT, "nach dem Bericht"), "bericht_bereits_fertig")
            self.nein(werkstatt.einarbeiten_anfordern(story, fence, PRODUKT, "main"), "bericht_bereits_fertig")
        self.assertEqual(self.kopf(ordner), alt)

    def test_falsche_identitaet_im_ergebnis_nimmt_den_eigenen_merge_zurueck(self):
        story, ordner, alt = self.vorbereitet()
        echt = integration._merge_konfig
        with mock.patch.object(integration, "_merge_konfig", side_effect=lambda name, email: echt("Jemand", "jemand@example.invalid")):
            daten = self.ok(self.schritt(story))
        self.assertEqual((daten["grund"], daten["produkte"]), ("einarbeiten_fehlgeschlagen", {PRODUKT: "einarbeiten_fehlgeschlagen"}))
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain")), (alt, ""))
        self.assertFalse((ordner / "weiter.txt").exists())
        self.assertIn("der Merge ist gescheitert", self.letzter("prueflauf.zurueckgeben")["daten"]["grund"])

    def test_scheitert_der_nachweis_nach_dem_merge_steht_der_alte_stand_ohne_rueckgabe(self):
        story, ordner, alt = self.vorbereitet()
        vorher = self.eintrag(story)
        echt = kern.nachweis

        def kaputt(art, *rest, **benannt):
            if art == "integration.einarbeiten":
                raise kern.Verweigert("platte_voll")
            return echt(art, *rest, **benannt)
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        with mock.patch.object(kern, "nachweis", side_effect=kaputt):
            self.assertEqual(takt._starten(arbeit)["grund"], "platte_voll")
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain")), (alt, ""))
        self.assertEqual(self.eintrag(story), vorher, "Rollback: Status, Runde und Berichtsstand wie vorher")
        self.assertEqual((self.berichtet(vorher), self.zeilen(story)), ({PRODUKT: alt}, []))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT anzahl FROM takt_versuche WHERE schluessel = ?", (f"einarbeiten::{story}",)).fetchone()["anzahl"], 1,
                             "Verweigert zählt als Versuch wie beim Prüflauf")
        self.ok(self.schritt(story))
        self.assertEqual(len(self.zeilen(story)), 1)

    def test_geaenderte_story_verweigert_ohne_wirkung(self):
        story, ordner, alt = self.vorbereitet()
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        self.setze(story, geaendert="2000-01-01T00:00:00+00:00")
        self.nein(takt._einarbeiten(arbeit), "story_geaendert")
        self.assertEqual((self.kopf(ordner), self.zeilen(story)), (alt, []))
        with kern.lesen() as db:
            for aenderung in ({"status": "zurueck"}, {"ebene": "feature"}):  # S-1234: bericht_fertig 0 geht seit S1.1 den Weg vor dem Bericht (test_hauptzweig_rueckgabe)
                with self.assertRaises(kern.Verweigert) as fall:
                    integration.einarbeiten(db, {**self.eintrag(story), **aenderung}, [])
                self.assertEqual(fall.exception.grund, "status_falsch", aenderung)
        self.assertEqual(self.kopf(ordner), alt)

    def test_zwei_produkte_alles_oder_nichts(self):
        """Scheitert der Merge im zweiten Produkt, nimmt der Takt den gelungenen im ersten zurück und gibt wie bisher zurück."""
        zwei = self.home / "produkte" / "zwei"
        zwei.mkdir(parents=True)
        (zwei / "README.md").write_text("Zwei\n", encoding="utf-8")
        self.git(zwei, "init", "--quiet", "-b", "main")
        self.git(zwei, "add", "-A")
        self.git(zwei, *GIT_ICH, "commit", "--quiet", "-m", "Start")
        story = self.story_bereit()
        ordner = {}
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            for produkt in (PRODUKT, "zwei"):
                ordner[produkt] = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, produkt))["ordner"]
        for produkt, baum in ordner.items():
            (baum / "a.txt").write_text("A\n", encoding="utf-8")
            self.git(baum, "add", "-A")
            self.git(baum, *GIT_ICH, "commit", "--quiet", "-m", "A")
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        alt = {p: self.kopf(b) for p, b in ordner.items()}
        self.main_weiter({"weiter.txt": "weiter\n"})
        (zwei / "weiter.txt").write_text("weiter\n", encoding="utf-8")
        self.git(zwei, "add", "-A")
        self.git(zwei, *GIT_ICH, "commit", "--quiet", "-m", "main weiter")
        echt = integration._zusammenfuehren

        def zweites_scheitert(story_id, pruefung, identitaet, e):
            if pruefung["produkt"] == "zwei":
                raise kern.Verweigert("einarbeiten_fehlgeschlagen", produkt="zwei", schritt="merge")
            return echt(story_id, pruefung, identitaet, e)
        with mock.patch.object(integration, "_zusammenfuehren", side_effect=zweites_scheitert):
            daten = self.ok(self.schritt(story))
        self.assertEqual((daten["status"], daten["produkte"]), ("zurueck", {"zwei": "einarbeiten_fehlgeschlagen"}))
        self.assertEqual({p: self.kopf(b) for p, b in ordner.items()}, alt, "auch das erste Produkt steht wieder auf dem alten Stand")
        self.assertFalse((ordner[PRODUKT] / "weiter.txt").exists())
        self.assertEqual(self.zeilen(story), [])

    def test_unter_stop_kein_git_und_kein_versuch(self):
        story, ordner, alt = self.vorbereitet()
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        kern.stop_pfad().write_text("x", encoding="utf-8")
        self.assertEqual(takt._starten(arbeit)["grund"], "stop")
        self.assertEqual((self.kopf(ordner), self.zeilen(story)), (alt, []))
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (f"einarbeiten::{story}",)).fetchone())

    def test_ist_der_hauptzweig_inzwischen_drin_gibt_es_nichts_zu_tun(self):
        story, ordner, alt = self.vorbereitet()
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        self.git(self.repo, "reset", "--quiet", "--hard", "HEAD~1")
        self.assertEqual(self.ok(takt._einarbeiten(arbeit))["status"], "aktuell")
        self.assertEqual(self.kopf(ordner), alt)

    def test_bericht_abgeben_arbeitet_nicht_ein(self):
        """S-704: Der Bericht wird ohne eingearbeiteten Hauptzweig angenommen und arbeitet selbst nicht ein; das tut nur der Takt danach."""
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        (ordner / "a.txt").write_text("A\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", "A")
        alt = self.kopf(ordner)
        self.main_weiter({"weiter.txt": "weiter\n"})
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        self.assertEqual((self.kopf(ordner), self.zeilen(story)), (alt, []))


class Graph(EinarbeitenTest):
    """Blinde Prüfung 0.13.0, R1-1 und R1-7: Ersatzobjekte (`refs/replace/*`, lose oder in `packed-refs`), Grafts (`info/grafts`) und `shallow` verfälschen
    den Commit-Graphen, auf dem merge-base, diff-tree und merge-tree rechnen. Ein Skript in der Werkstatt mit Schreibrecht auf `produkte/<p>/.git` (e049-19)
    macht den alten Stand der Story zum Elter von main: Ohne Schutz baute der Takt einen Merge ohne den Inhalt der Story, und er ginge durch alle Tore.
    Drei Schichten, je ohne die anderen geprüft: die Weigerung (`prueflauf._git_befunde`), die Umgebung jedes Aufrufs (`sicherung.git_umgebung`) und die
    Nachprüfung des Merge-Baums vor `read-tree` (`integration._baum_nachpruefen`)."""

    def faelschen(self, art, kind, elter):
        """`kind` bekommt `elter` als einzigen Elter (bei `shallow`: gar keinen), wie es ein Skript könnte (`git replace` sperrt der Guard, Dateien unter
        `.git` nicht)."""
        if art in ("replace", "packed"):
            self.git(self.repo, "replace", "--graft", kind, elter)
            if art == "packed":
                self.git(self.repo, "pack-refs", "--all")
        elif art == "grafts":
            (self.repo / ".git" / "info" / "grafts").write_text(f"{kind} {elter}\n", encoding="utf-8")
        else:
            (self.repo / ".git" / "shallow").write_text(f"{kind}\n", encoding="utf-8")

    def aufheben(self, art, kind):
        if art in ("replace", "packed"):
            self.git(self.repo, "replace", "-d", kind)
        else:
            (self.repo / ".git" / ("info/grafts" if art == "grafts" else "shallow")).unlink()

    def echt(self, *teile):
        """git ohne Ersatzobjekte und ohne Grafts: so sähe GitHub den Stand nach dem Push."""
        fertig = subprocess.run(["git", "-C", str(self.repo), "--no-replace-objects", *teile], capture_output=True, text=True,
                                env={**GIT_ENV, "GIT_GRAFT_FILE": str(self.home / "keine-grafts")}, stdin=subprocess.DEVNULL)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        return fertig.stdout.split()

    def test_nachstellung_r1_1_der_takt_haelt_an_und_die_story_kommt_ganz_nach_main(self):
        """Die Nachstellung aus R1-1: `replace --graft main alt`. Vorher: eingearbeitet, `a.txt` gelöscht, abgenommen, main ohne `a.txt`. Jetzt hält der Takt
        die Story an (`git_konfiguration_unsicher`, Klasse `refs/replace`) und meldet es einmal an Stab und Gruender; nach dem Entfernen arbeitet er ein."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "Story-Arbeit\n"})
        alt = self.kopf(ordner)
        main = self.main_weiter({"weiter.txt": "weiter\n"})
        self.faelschen("replace", main, alt)
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertNotIn(story, [a["gegenstand"] for a in arbeit])
        self.assertIn({"gegenstand": story, "grund": "git_konfiguration_unsicher", "produkt": PRODUKT, "ordner": f"werkstatt/{story}/{PRODUKT}",
                       "schluessel": ["refs/replace"]}, uebersprungen)
        self.ok(takt.einmal())
        self.assertEqual((self.kopf(ordner), (ordner / "a.txt").exists(), self.zeilen(story)), (alt, True, []))
        with kern.lesen() as db:
            an = sorted(z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = ?", (f"gitkonfig:{PRODUKT}",)))
        self.assertEqual(an, ["gruender", "stabs-agent"])
        self.aufheben("replace", main)
        self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        self.bis_aussen(story)
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.assertLessEqual({"a.txt", "weiter.txt"}, set(self.echt("ls-tree", "--name-only", "main")))

    def test_umgebung_allein_haelt_ersatz_und_grafts(self):
        """Schicht 2, ohne die Weigerung: `GIT_NO_REPLACE_OBJECTS` und `GIT_GRAFT_FILE` (auf einen Pfad, den es nicht gibt) in jedem Aufruf. Der Takt rechnet
        auf dem echten Graphen: Der Merge-Commit hat die Story-Datei, seine Eltern sind (alt, main), die Abnahme bringt beide Seiten nach main."""
        for art in ("replace", "packed", "grafts"):
            with self.subTest(art=art):
                story = self.story_bereit()
                ordner = self.berichten(story, {f"{art}.txt": "Story-Arbeit\n"})
                alt = self.kopf(ordner)
                main = self.main_weiter({f"weiter-{art}.txt": "weiter\n"})
                self.faelschen(art, main, alt)
                with mock.patch.object(prueflauf, "git_konfiguration_unsicher", return_value=None):
                    self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
                    self.assertTrue((ordner / f"{art}.txt").exists())
                    self.assertEqual(self.echt("log", "-1", "--format=%P", f"refs/heads/story/{story}"), [alt, main])
                    self.bis_aussen(story)
                    with self.als("a1-po"):
                        self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
                self.aufheben(art, main)
                self.assertLessEqual({f"{art}.txt", f"weiter-{art}.txt"}, set(self.echt("ls-tree", "--name-only", "main")))

    def test_nachpruefung_des_baums_haelt_einen_falschen_baum_auf(self):
        """Schicht 3: Liefert merge-tree einen Baum, der nicht zu Basis, Story-Zweig und Hauptzweig passt (hier der Baum von main, wie unter dem gefälschten
        Graphen), bricht der Takt vor `read-tree` ab und gibt mit Grund zurück; im Arbeitsbaum ändert sich nichts."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        alt = self.kopf(ordner)
        main = self.main_weiter({"weiter.txt": "weiter\n"})
        echt = integration.einarbeitbar

        def falscher_baum(baum, haupt=None):
            return {**echt(baum, haupt), "baum": self.git(self.repo, "rev-parse", f"{main}^{{tree}}")}
        with mock.patch.object(integration, "einarbeitbar", side_effect=falscher_baum):
            daten = self.ok(self.schritt(story))
        self.assertEqual((daten["status"], daten["grund"], daten["produkte"]), ("zurueck", "merge_baum_falsch", {PRODUKT: "merge_baum_falsch"}))
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain"), (ordner / "a.txt").exists()), (alt, "", True))
        self.assertFalse((ordner / "weiter.txt").exists())
        self.assertEqual(self.zeilen(story), [])
        self.assertIn("Merge-Baum", self.letzter("prueflauf.zurueckgeben")["daten"]["grund"])
        self.assertIsNone(self.letzter("integration.einarbeiten_zuruecksetzen_fehlgeschlagen"))

    def test_r1_7_bericht_verweigert_bei_gefaelschtem_graphen(self):
        """R1-7: Die Plattform prüft mit `merge-base --is-ancestor`, ob der Hauptzweig im Story-Zweig steckt (`integration.veraltet`). Ein Graft alt → main
        ließe main enthalten scheinen. Mit der Weigerung verweigert der Bericht `git_konfiguration_unsicher`; ohne sie hält die Umgebung."""
        for art in ("replace", "packed", "grafts", "shallow"):
            with self.subTest(art=art):
                story = self.story_bereit()
                with self.als("a1-autor-1"):
                    fence = self.ok(backlog.ziehen(story))["fence"]
                    ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
                (ordner / f"{art}.txt").write_text("A\n", encoding="utf-8")
                self.git(ordner, "add", "-A")
                self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", "A")
                alt = self.kopf(ordner)
                main = self.main_weiter({f"weiter-{art}.txt": "weiter\n"})
                self.faelschen(art, alt, main)
                klasse = {"replace": "refs/replace", "packed": "refs/replace", "grafts": "info/grafts", "shallow": "shallow"}[art]
                with self.als("a1-autor-1"):
                    self.assertEqual(self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]), "git_konfiguration_unsicher")["daten"]["schluessel"],
                                     [klasse])
                if art != "shallow":
                    with mock.patch.object(prueflauf, "git_konfiguration_unsicher", return_value=None):
                        self.assertEqual([v["produkt"] for v in integration.veraltet(prueflauf.koepfe(story))], [PRODUKT])
                self.aufheben(art, alt)
                with self.als("a1-autor-1"):
                    self.ok(backlog.zurueckgeben(story, "Fall zu Ende"))  # S-458 k1 (b): ein offener Claim je T-UT, der nächste Fall zieht eine neue Story

    def test_r1_7_abnahme_spult_nicht_auf_einen_stand_ohne_main(self):
        """Steht nach der Außenprüfung ein Graft alt → main, spulte die Abnahme main per „Fast-Forward“ auf den Stand der Story und nähme die Arbeit von main
        seit der echten Basis zurück. Mit der Weigerung verweigert sie, ohne sie meldet das Vorspulen den weiteren Hauptzweig; main bleibt."""
        for art in ("replace", "grafts"):
            with self.subTest(art=art):
                story = self.story_bereit()
                ordner = self.berichten(story, {f"{art}.txt": "A\n"})
                self.bis_aussen(story)
                alt = self.kopf(ordner)
                main = self.main_weiter({f"weiter-{art}.txt": "weiter\n"})
                self.faelschen(art, alt, main)
                with self.als("a1-po"):
                    self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "git_konfiguration_unsicher")
                self.assertEqual(self.kopf(self.repo), main)
                with mock.patch.object(prueflauf, "git_konfiguration_unsicher", return_value=None), self.als("a1-po"):
                    antwort = backlog.abnehmen(story, messungen=self.abnahme_messungen(story))
                self.assertNotEqual(antwort["status"], "DECIDED", antwort)
                self.assertNotEqual(self.eintrag(story)["status"], "abgenommen")
                self.assertEqual(self.kopf(self.repo), main)
                self.aufheben(art, alt)


class Teilfehler(EinarbeitenTest):
    """Blinde Prüfung 0.13.0, R1-2: `read-tree -m -u` schreibt die Dateien der Reihe nach. Scheitert es mittendrin (Ordner ohne Schreibrecht, Platte voll,
    Zeitgrenze, Abbruch), stehen schon Dateien von main im Arbeitsbaum, der Index meist noch auf dem alten Stand. Der Takt vermerkt den Beginn und stellt den
    alten Stand her: „nichts davon stehen lassen“ sagt er nur, wenn das nachgeprüft gelang, sonst `zuruecksetzen_fehlgeschlagen` an Stab und Gruender."""

    def vorbereitet(self):
        """main legt in einem neuen Ordner `Neu` die Datei `x.txt` an und ändert `README.md` (beides schreibt read-tree vor dem Ordner `tests/`), legt
        unter `tests/` die Datei `internes Dokument` an und ändert dort `test_probe.py`; `tests/` ist im Arbeitsbaum ohne Schreibrecht, dort scheitert read-tree."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.main_weiter({"Neu/x.txt": "neu\n", "README.md": "Neu von main\n", "tests/neu.txt": "neu\n", "tests/test_probe.py": "# von main\n"})
        gesperrt = ordner / "tests"
        gesperrt.chmod(0o555)
        self.addCleanup(gesperrt.chmod, 0o755)
        try:
            (gesperrt / "probe-schreibrecht").write_text("x", encoding="utf-8")
        except OSError:
            return story, ordner, self.kopf(ordner)
        (gesperrt / "probe-schreibrecht").unlink()
        self.skipTest("Ordner ohne Schreibrecht wirkt hier nicht (root oder Windows)")

    def test_read_tree_scheitert_mittendrin_der_alte_stand_steht_wieder(self):
        story, ordner, alt = self.vorbereitet()
        daten = self.ok(self.schritt(story))
        self.assertEqual((daten["status"], daten["grund"], daten["produkte"]), ("zurueck", "einarbeiten_fehlgeschlagen", {PRODUKT: "einarbeiten_fehlgeschlagen"}))
        self.assertEqual((ordner / "README.md").read_text(encoding="utf-8"), "Probe\n", "die Datei von main ist wieder weg")
        self.assertFalse((ordner / "Neu").exists(), "der Ordner, den read-tree angelegt hat, ist ganz weg")
        self.assertEqual((ordner / "tests" / "test_probe.py").read_text(encoding="utf-8"), PROBE_TEST)
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain", "--ignored")), (alt, ""))
        self.assertIn("der Takt hat nichts davon stehen lassen", self.letzter("prueflauf.zurueckgeben")["daten"]["grund"])
        self.assertIsNone(self.letzter("integration.einarbeiten_zuruecksetzen_fehlgeschlagen"))
        (ordner / "tests").chmod(0o755)
        pruefung = integration.einarbeitbar(prueflauf.koepfe(story)[0])
        self.assertEqual((pruefung["ok"], pruefung["grund"]), (True, ""), "nichts liegen geblieben: der Takt kann es beim nächsten Mal")

    def test_scheitert_auch_das_herstellen_hoeren_es_stab_und_gruender(self):
        story, ordner, alt = self.vorbereitet()
        echt = integration._git

        def kaputt(ordner_, *teile):
            if "checkout-index" in teile:
                return subprocess.CompletedProcess(teile, 1, "", "")
            return echt(ordner_, *teile)
        with mock.patch.object(integration, "_git", side_effect=kaputt):
            daten = self.ok(self.schritt(story))
        self.assertEqual((daten["grund"], daten["produkte"]), ("zuruecksetzen_fehlgeschlagen", {PRODUKT: "zuruecksetzen_fehlgeschlagen"}))
        text = self.letzter("prueflauf.zurueckgeben")["daten"]["grund"]
        self.assertIn("nicht sicher zurücknehmen", text)
        self.assertNotIn("nichts davon stehen lassen", text)
        meldung = self.letzter("integration.einarbeiten_zuruecksetzen_fehlgeschlagen")
        self.assertEqual((meldung["ergebnis"], meldung["daten"]["story"], meldung["daten"]["alt"]), ("REFUSED", story, alt))
        with kern.lesen() as db:
            an = sorted(z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = ? AND code = 'info.system.notice'", (story,)))
        self.assertEqual(an, ["gruender", "stabs-agent"])

    def test_abbruch_nach_vollem_read_tree_nimmt_zurueck(self):
        """Zeitgrenze oder Abbruch, nachdem read-tree Index und Arbeitsbaum schon geschrieben hat: Die Marke steht vorher, das Zurücknehmen findet den Index
        auf dem neuen Stand und nimmt ihn mit `read-tree -m -u neu alt` zurück."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        alt = self.kopf(ordner)
        self.main_weiter({"weiter.txt": "weiter\n"})
        echt = integration._git

        def abbruch(ordner_, *teile):
            antwort = echt(ordner_, *teile)
            if "read-tree" in teile and teile[-2] == alt:  # der Merge, nicht das Zurücknehmen
                raise subprocess.TimeoutExpired(list(teile), 120)
            return antwort
        with mock.patch.object(integration, "_git", side_effect=abbruch):
            antwort = self.schritt(story)
        self.assertEqual(antwort["status"], "REFUSED")
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain"), (ordner / "weiter.txt").exists()), (alt, "", False))
        self.assertEqual(self.zeilen(story), [])
        self.assertIsNone(self.letzter("integration.einarbeiten_zuruecksetzen_fehlgeschlagen"))


class Identitaet(EinarbeitenTest):
    """Blinde Prüfung 0.13.0, R1-6: Auch die Reflog-Einträge des Takts (Einarbeiten und Zurücknehmen) tragen die Identität der Firma, nie die des Menschen
    aus der Konfiguration des Produkts. Die Prüfung gegen die Identität des Menschen sieht auch Umschrift, Groß- und Kleinschreibung, Leerraum und
    Plus-Adressen."""

    def test_reflog_mit_der_identitaet_der_firma(self):
        for schluessel, wert in (("user.name", "Gruender Beispiel"), ("user.email", "gruender@example.invalid")):
            self.git(self.repo, "config", schluessel, wert)
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.main_weiter({"weiter.txt": "weiter\n"})
        echt = kern.nachweis

        def kaputt(art, *rest, **benannt):
            if art == "integration.einarbeiten":
                raise kern.Verweigert("platte_voll")
            return echt(art, *rest, **benannt)
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        with mock.patch.object(kern, "nachweis", side_effect=kaputt):
            self.assertEqual(takt._starten(arbeit)["grund"], "platte_voll")
        reflog = self.git(ordner, "log", "-g", "--format=%gn|%ge|%gs", f"refs/heads/story/{story}").splitlines()
        self.assertEqual([z.rsplit("|", 1)[0] for z in reflog[:2]], [f"{FIRMA[0]}|{FIRMA[1]}"] * 2, reflog)
        self.assertEqual(reflog[0].rsplit("|", 1)[1], "Einarbeiten zurückgenommen (Eintrag 060)")


class IdentitaetOhneGit(FirmaTest):
    """S-680: aus `Identitaet`, der Rumpf unverändert."""

    def test_umschrift_und_plus_adresse_des_menschen(self):
        kern.konfiguration_setzen(git_name="Gruender Beispiel", git_email="gruender@example.invalid")
        for wert in ({"name": "Gruender Beispiel", "email": "firma@noreply.coaseai.invalid"}, {"name": "gruender-beispiel", "email": "firma@noreply.coaseai.invalid"},
                     {"name": "GRUENDER  BEISPIEL", "email": "firma@noreply.coaseai.invalid"}, {"name": "coaseAI Firma", "email": "Gruender+firma@Example.invalid"},
                     {"name": "coaseAI Firma", "email": " GRUENDER@EXAMPLE.INVALID "}):
            kern.konfiguration_setzen(git_identitaet=wert)
            with self.assertRaises(kern.Verweigert) as fall:
                integration.firmen_identitaet()
            self.assertEqual((fall.exception.grund, fall.exception.daten["ursache"]), ("git_identitaet_ungueltig", "identitaet_des_menschen"), wert)
        kern.konfiguration_setzen(git_identitaet={"name": "coaseAI Firma", "email": "firma@noreply.coaseai.invalid"})
        self.assertEqual(integration.firmen_identitaet(), FIRMA)


class Attribute(EinarbeitenTest):
    def test_r1_3_attribute_aus_dem_git_verzeichnis_starten_keinen_filter(self):
        """Blinde Prüfung 0.13.0, R1-3: `.git/info/attributes` mit `* filter=x` und ein Filter-Treiber in der Benutzer-Konfiguration (`HOME`). Ohne Weigerung
        startete `read-tree -u` den Filter mit Gruenders Rechten. Die Prüfung verweigert `info/attributes` wie die Filter-Schlüssel; der Takt hält die Story an."""
        heim = self.home / "heim"
        heim.mkdir()
        marke = self.home / "filter-lief"
        (heim / ".gitconfig").write_text(f'[filter "x"]\n\tsmudge = touch {marke}; cat\n', encoding="utf-8")
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.main_weiter({"weiter.txt": "weiter\n"})
        (self.repo / ".git" / "info" / "attributes").write_text("* filter=x\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"HOME": str(heim), "XDG_CONFIG_HOME": str(heim / ".config")}):
            arbeit, uebersprungen = takt.faellige_arbeit()
            self.assertNotIn(story, [a["gegenstand"] for a in arbeit])
            self.assertEqual([u["schluessel"] for u in uebersprungen if u["gegenstand"] == story], [["info/attributes"]])
            self.ok(takt.einmal())
        self.assertFalse(marke.exists())
        self.assertFalse((ordner / "weiter.txt").exists())


class Schema(FirmaTest):
    def setUp(self):
        super().setUp()
        with kern.lesen():  # S-680: legt die Datenbank an, die der Test durch den alten Stand ersetzt
            pass

    def test_schema_11_bekommt_einarbeitungen(self):
        from test_kern import ohne_block1
        pfad = kern.db_pfad()
        pfad.unlink()
        alt = sqlite3.connect(pfad)
        alt.executescript(kern.SCHEMA)
        ohne_block1(alt)
        self.assertNotIn("einarbeitungen", {z[0] for z in alt.execute("SELECT name FROM sqlite_master WHERE type='table'")})
        alt.execute("PRAGMA user_version=11")
        alt.commit()
        alt.close()
        with kern.lesen() as db:
            spalten = [z["name"] for z in db.execute("PRAGMA table_info(einarbeitungen)")]
            schluessel = [z["name"] for z in sorted(db.execute("PRAGMA table_info(einarbeitungen)"), key=lambda z: z["pk"]) if z["pk"]]
            index = [z["name"] for z in db.execute("PRAGMA index_info(einarbeitungen_story)")]
        self.assertEqual(spalten, ["id", "story", "runde", "produkt", "von_commit", "nach_commit", "main_sha", "zeit"])
        self.assertEqual((schluessel, index), (["id", "produkt"], ["story", "runde", "produkt", "nach_commit"]))
