"""O186 (OPL-186): Ein T-UT löscht Dateien im Arbeitsbaum über `commit_erstellen` mit `entfernen` (`werkstatt.py`). `rm` und `git rm` bleiben gesperrt
(don't-ask-Modus, Guard `git_schreiben_ueber_werkzeug`). Jeder Pfad wird geprüft wie ein Ziel von `aussen_uebernehmen` (`aussen._ziel_teile`), Glied für Glied
ohne Symlink geöffnet (`aussen._ordner`), alle oder keiner gelöscht und nach einem Fehler bytegenau zurückgelegt. Echte temporäre git-Repos wie in
`test_werkstatt_schreibrecht`."""
import hashlib
import os
import stat
from pathlib import Path
from unittest import mock

from test_prueflauf import PRODUKT
from test_werkstatt_schreibrecht import WerkstattTest

import guard
import kern
import werkstatt

ORDNER_PLATTFORMEN = Path(__file__).resolve().parent.parent


def o186_eintrag(changelog):
    """Der Eintrag O186 im CHANGELOG (eine Zeile, samt Nachträgen O186e und O186f)."""
    zeilen = [z for z in changelog.split("\n") if z.startswith("- 2026-12-17 O186 ")]
    assert len(zeilen) == 1, f"genau ein Eintrag O186, gefunden {len(zeilen)}"
    return zeilen[0]


def ids_aus_text(text):
    """O186f (k4): die Test-IDs eines CHANGELOG-Eintrags als Namen für `unittest` (Modul.Klasse[.methode]), in der Reihenfolge des Texts. Gelesen werden die
    Angaben in Backticks: `tests/<datei>.py` (setzt die Datei), `tests/<datei>.py::Klasse[::methode]`, `::Klasse::methode` und `Klasse::methode` (in der
    zuletzt genannten Datei), `::methode` (in der zuletzt genannten Klasse) und eine Klasse allein (`Doku`, Name mit Großbuchstabe und ohne Unterstrich)."""
    import re
    ids, datei, klasse = [], None, None
    for teil in re.findall(r"`([^`]+)`", text):
        treffer = re.fullmatch(r"tests/(test_\w+)\.py((?:::\w+){0,2})", teil)
        if treffer:
            datei, rest = treffer.group(1), [t for t in treffer.group(2).split("::") if t]
        elif datei and re.fullmatch(r"(?:::)?[A-Z]\w*::test\w*|::test\w+|::[A-Z]\w*::test\w*", teil):
            rest = [t for t in teil.split("::") if t]
            if len(rest) == 1:
                rest = [klasse, rest[0]]
        elif datei and re.fullmatch(r"[A-Z][a-z][A-Za-z0-9]*", teil):
            rest = [teil]
        else:
            continue
        if rest:
            klasse = rest[0]
            ids.append(".".join([datei, *rest]))
    return ids


def stand(ordner):
    """Der Arbeitsbaum ohne `.git`: {Pfad: (art, Inhalt oder Ziel, Modus)}; Symlinks nicht verfolgt."""
    ergebnis = {}
    for wurzel, ordnernamen, dateien in os.walk(ordner, followlinks=False):
        if Path(wurzel) == Path(ordner):
            ordnernamen[:] = [o for o in ordnernamen if o != ".git"]
            dateien = [d for d in dateien if d != ".git"]
        for name in ordnernamen + dateien:
            pfad = Path(wurzel) / name
            info = os.lstat(pfad)
            relativ = pfad.relative_to(ordner).as_posix()
            if stat.S_ISLNK(info.st_mode):
                ergebnis[relativ] = ("link", os.readlink(pfad), None)
            elif stat.S_ISDIR(info.st_mode):
                ergebnis[relativ] = ("ordner", None, stat.S_IMODE(info.st_mode))
            else:
                ergebnis[relativ] = ("datei", pfad.read_bytes(), stat.S_IMODE(info.st_mode))
    return ergebnis


class EntfernenTest(WerkstattTest):
    def committen(self, story, fence, nachricht="Arbeit", agent="a1-autor-1", produkt=PRODUKT, entfernen=None):
        with self.als(agent):
            if entfernen is None:
                return werkstatt.commit_erstellen(story, fence, produkt, nachricht)
            return werkstatt.commit_erstellen(story, fence, produkt, nachricht, entfernen=entfernen)

    def vorbereitet(self, dateien=None):
        """Story mit Arbeitsbaum, darin `dateien` committet: (story, fence, ordner)."""
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, dateien or {"a.txt": "A\n", "a/b/c.txt": "C\n", "d.txt": "D\n"})
        self.ok(self.committen(story, fence, "Grundstand"))
        return story, fence, ordner

    def im_kopf(self, ordner):
        return set(self.git(ordner, "ls-tree", "-r", "--name-only", "HEAD").split("\n")) - {""}

    def weigert(self, entfernen, grund, vorbereiten=None):
        """Die Weigerung `grund`; danach Arbeitsbaum, HEAD und Index unverändert. Eine offene Änderung (internes Dokument) zeigt: Ohne `entfernen` ginge der Commit."""
        story, fence, ordner = self.vorbereitet()
        if vorbereiten:
            vorbereiten(ordner)
        self.schreiben(ordner, {"neu.txt": "neu\n"})
        vorher, kopf, status = stand(ordner), self.kopf(ordner), self.git(ordner, "status", "--porcelain")
        antwort = self.nein(self.committen(story, fence, entfernen=entfernen), grund)
        self.assertEqual(stand(ordner), vorher, "der Arbeitsbaum bleibt, wie er war")
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain")), (kopf, status))
        self.assertEqual(self.kette()[-1]["ergebnis"], "REFUSED")
        self.ok(self.committen(story, fence))  # Gegenprobe: ohne `entfernen` geht derselbe Commit
        return antwort


class Loeschen(EntfernenTest):
    def test_s186_k1_k5_datei_loeschen_und_committen(self):
        story, fence, ordner = self.vorbereitet()
        alt = self.kopf(ordner)
        daten = self.ok(self.committen(story, fence, "a weg", entfernen=["a.txt"]))
        neu = self.kopf(ordner)
        self.assertFalse(os.path.lexists(ordner / "a.txt"))
        self.assertNotIn("a.txt", self.im_kopf(ordner))
        self.assertIn("d.txt", self.im_kopf(ordner))
        self.assertEqual((daten["commit"], daten["eltern"], daten["entfernt"], daten["dateien"]), (neu, [alt], ["a.txt"], 1))
        eintrag = self.letzter("backlog.commit_erstellen")
        self.assertEqual((eintrag["daten"]["entfernt"], eintrag["daten"]["commit"]), (["a.txt"], neu))
        self.assertEqual(self.git(ordner, "status", "--porcelain"), "")

    def test_s186_k1_verschachtelt_mit_geaenderter_datei(self):
        story, fence, ordner = self.vorbereitet()
        self.schreiben(ordner, {"d.txt": "D2\n"})
        daten = self.ok(self.committen(story, fence, "c weg, d neu", entfernen=["a/b/c.txt"]))
        self.assertEqual(daten["entfernt"], ["a/b/c.txt"])
        self.assertNotIn("a/b/c.txt", self.im_kopf(ordner))
        self.assertEqual(self.git(ordner, "show", "HEAD:d.txt"), "D2")
        self.assertEqual(sorted(self.git(ordner, "diff-tree", "-r", "--name-only", "--no-commit-id", "HEAD~1", "HEAD").split()), ["a/b/c.txt", "d.txt"])
        self.assertTrue((ordner / "a" / "b").is_dir(), "leere Ordner dürfen bleiben")
        self.assertEqual(self.letzter("backlog.commit_erstellen")["daten"]["entfernt"], ["a/b/c.txt"])

    def test_s186_k1_mehrere_pfade_mit_rueckstrich(self):
        """`\\` gilt wie `/` (`aussen._pfad_teile`); die Antwort nennt den Pfad in der Schreibweise mit `/`."""
        story, fence, ordner = self.vorbereitet()
        daten = self.ok(self.committen(story, fence, "zwei weg", entfernen=["a\\b\\c.txt", "d.txt"]))
        self.assertEqual(daten["entfernt"], ["a/b/c.txt", "d.txt"])
        self.assertEqual(self.im_kopf(ordner) & {"a/b/c.txt", "d.txt"}, set())

    def test_s186_k3_symlink_verschwindet_ziel_bleibt(self):
        story, fence, ordner = self.vorbereitet()
        os.symlink("d.txt", ordner / "verweis")
        os.symlink("a", ordner / "ordnerverweis")
        self.ok(self.committen(story, fence, "Verweise"))
        daten = self.ok(self.committen(story, fence, "Verweise weg", entfernen=["verweis", "ordnerverweis"]))
        self.assertEqual(daten["entfernt"], ["verweis", "ordnerverweis"])
        self.assertFalse(os.path.lexists(ordner / "verweis"))
        self.assertFalse(os.path.lexists(ordner / "ordnerverweis"))
        self.assertEqual((ordner / "d.txt").read_text(encoding="utf-8"), "D\n", "das Ziel bleibt")
        self.assertTrue((ordner / "a" / "b" / "c.txt").is_file(), "der Ordner hinter dem Verweis bleibt")
        self.assertEqual(self.im_kopf(ordner) & {"verweis", "ordnerverweis"}, set())
        self.assertIn("d.txt", self.im_kopf(ordner))


class OhneEntfernen(EntfernenTest):
    def test_s186_k1_k5_ohne_entfernen_wie_bisher(self):
        """Leer oder nicht angegeben: dasselbe Werkzeug wie vorher, ohne Feld `entfernt` in Antwort und Nachweis."""
        story, fence, ordner = self.vorbereitet()
        for entfernen in (None, []):
            with self.subTest(entfernen=entfernen):
                self.schreiben(ordner, {"d.txt": f"D {entfernen}\n"})
                daten = self.ok(self.committen(story, fence, entfernen=entfernen))
                self.assertNotIn("entfernt", daten)
                self.assertNotIn("entfernt", self.letzter("backlog.commit_erstellen")["daten"])
                self.assertTrue((ordner / "a.txt").is_file())
        self.nein(self.committen(story, fence, entfernen=[]), "nichts_zu_committen")


class Weigerungen(EntfernenTest):
    def test_s186_k2_punktpunkt(self):
        self.assertEqual(self.weigert(["a/../a.txt"], "entfernen_pfad_ungueltig")["daten"]["ursache"], "ziel_ungueltig")

    def test_s186_k2_punktpunkt_aus_dem_produkt(self):
        self.assertEqual(self.weigert(["../../../README.md"], "entfernen_pfad_ungueltig")["daten"]["ursache"], "ziel_ungueltig")

    def test_s186_k2_absolut(self):
        self.weigert([str(Path("/etc/hosts"))], "entfernen_pfad_ungueltig")

    def test_s186_k2_punkt(self):
        self.weigert(["./a.txt"], "entfernen_pfad_ungueltig")

    def test_s186_k2_leerer_teil(self):
        self.weigert(["a//b/c.txt"], "entfernen_pfad_ungueltig")

    def test_s186_k2_leerer_pfad(self):
        self.weigert([""], "entfernen_pfad_ungueltig")

    def test_s186_k2_tilde(self):
        self.weigert(["~/a.txt"], "entfernen_pfad_ungueltig")

    def test_s186_k2_laufwerk(self):
        self.weigert(["C:a.txt"], "entfernen_pfad_ungueltig")

    def test_s186_k2_git_config(self):
        self.weigert([".git/config"], "entfernen_pfad_ungueltig")

    def test_s186_k2_git_gross(self):
        self.weigert([".GIT/HEAD"], "entfernen_pfad_ungueltig")

    def test_s186_k2_git_unten(self):
        self.weigert(["a/.git"], "entfernen_pfad_ungueltig")

    def test_s186_k2_geheimer_name(self):
        daten = self.weigert(["server.pem"], "entfernen_pfad_ungueltig", lambda o: (o / "server.pem").write_text("x\n", encoding="utf-8"))["daten"]
        self.assertEqual((daten["ursache"], daten["nummer"]), ("ziel_geheim", 1))
        self.assertNotIn("server.pem", str(daten), "die Weigerung nennt den Pfad nicht")

    def test_s186_k2_zu_viele(self):
        self.assertEqual(self.weigert([f"x{i}.txt" for i in range(werkstatt.ENTFERNEN_MAX + 1)], "entfernen_zu_viele")["daten"]["hoechstens"], 200)

    def test_s186_k2_duplikat(self):
        self.assertEqual(self.weigert(["a.txt", "d.txt", "a.txt"], "entfernen_doppelt")["daten"]["nummer"], 3)

    def test_s186_k2_duplikat_ueber_rueckstrich(self):
        self.weigert(["a/b/c.txt", "a\\b\\c.txt"], "entfernen_doppelt")

    def test_s186_k2_nicht_string(self):
        self.weigert(["a.txt", 1], "entfernen_ungueltig")

    def test_s186_k2_keine_liste(self):
        self.weigert("a.txt", "entfernen_ungueltig")

    def test_s186_k3_ordner(self):
        self.assertEqual(self.weigert(["a/b"], "entfernen_kein_datei")["daten"]["datei"], "a/b")

    def test_s186_k3_fehlende_datei(self):
        """O186e (k3): `entfernen_fehlt` heißt jetzt `pfad_fehlt`."""
        self.assertEqual(self.weigert(["fehlt.txt"], "pfad_fehlt")["daten"]["datei"], "fehlt.txt")

    def test_s186_k3_fehlender_ordner_auf_dem_weg(self):
        """O186e (k3): `entfernen_fehlt` heißt jetzt `pfad_fehlt`."""
        self.assertEqual(self.weigert(["gibt/es/nicht.txt"], "pfad_fehlt")["daten"]["datei"], "gibt/es/nicht.txt")

    def test_s186_k3_symlink_ordner_auf_dem_weg(self):
        def verweis(ordner):
            os.symlink("a", ordner / "umweg")
        daten = self.weigert(["umweg/b/c.txt"], "entfernen_symlink_weg", verweis)["daten"]
        self.assertEqual(daten["datei"], "umweg/b/c.txt")

    def test_s186_k4_alle_oder_keiner(self):
        """Der erste Pfad ist gültig, der zweite fehlt: Gelöscht wird keiner. O186e (k3): `pfad_fehlt` statt `entfernen_fehlt`."""
        self.weigert(["a.txt", "d.txt", "fehlt.txt"], "pfad_fehlt")

    def test_s186_k4_erst_nach_den_bisherigen_pruefungen(self):
        """Fence, Claim und Untermodul kommen vor dem Löschen: Die Datei bleibt."""
        story, fence, ordner = self.vorbereitet()
        self.nein(self.committen(story, fence + 1, entfernen=["a.txt"]), "fence_veraltet")
        self.nein(self.committen(story, fence, agent="a1-autor-2", entfernen=["a.txt"]), "kein_claim")
        self.schreiben(ordner, {"innen/x.txt": "x\n"})
        self.git(ordner / "innen", "init", "--quiet")
        self.nein(self.committen(story, fence, entfernen=["a.txt"]), "untermodul")
        self.assertEqual((ordner / "a.txt").read_text(encoding="utf-8"), "A\n")


class Ruecknahme(EntfernenTest):
    def grundstand(self):
        story, fence, ordner = self.vorbereitet({"a.txt": "A\n", "n/m.bin": "", "d.txt": "D\n"})
        (ordner / "n" / "m.bin").write_bytes(bytes(range(256)) + b"\r\n\0ende")
        (ordner / "a.txt").chmod(0o755)
        os.symlink("d.txt", ordner / "verweis")
        self.ok(self.committen(story, fence, "mit Modus, Bytes und Verweis"))
        return story, fence, ordner

    def zurueck(self, ersatz, grund):
        story, fence, ordner = self.grundstand()
        self.schreiben(ordner, {"d.txt": "D2\n"})
        vorher, kopf = stand(ordner), self.kopf(ordner)
        with mock.patch.object(werkstatt, *ersatz):
            self.nein(self.committen(story, fence, entfernen=["a.txt", "n/m.bin", "verweis"]), grund)
        nachher = stand(ordner)
        self.assertEqual(nachher, vorher, "jede Datei bytegenau, mit gleichem Modus, der Verweis mit seinem Ziel")
        self.assertEqual(stat.S_IMODE(os.lstat(ordner / "a.txt").st_mode), 0o755)
        self.assertEqual(os.readlink(ordner / "verweis"), "d.txt")
        self.assertEqual(self.kopf(ordner), kopf)
        self.assertEqual(self.git(ordner, "status", "--porcelain"), "M  d.txt", "der Index hält die gelöschten Pfade wieder wie den Arbeitsbaum")
        self.assertIsNone(next((n for n in reversed(self.kette()) if n["art"] == "backlog.commit_erstellen" and n["ergebnis"] == "DECIDED"
                                and n["daten"].get("entfernt")), None))
        daten = self.ok(self.committen(story, fence, entfernen=["a.txt"]))  # danach geht es
        self.assertEqual(daten["entfernt"], ["a.txt"])

    def test_s186_k4_ruecknahme_bei_commit_fehlgeschlagen(self):
        def scheitert(*args, **kwargs):
            raise kern.Verweigert("commit_fehlgeschlagen", schritt="commit")
        self.zurueck(("_commit", scheitert), "commit_fehlgeschlagen")

    def test_s186_k4_ruecknahme_bei_bewegtem_zweig(self):
        def bewegt(*args, **kwargs):
            raise kern.Verweigert("story_zweig_bewegt")
        self.zurueck(("_zweig_setzen", bewegt), "story_zweig_bewegt")

    def test_s186_k4_ruecknahme_bei_festpruefung_rot(self):
        """Wie in einem Produkt aus dem Gerüst: Die festen Prüfungen nach `add -A` sind rot."""
        echt = werkstatt.integration.produkte_aus_geruest

        def rot(*args, **kwargs):
            raise kern.Verweigert("festpruefung_rot", befunde=[], befunde_zahl=1)
        story, fence, ordner = self.grundstand()
        vorher, kopf = stand(ordner), self.kopf(ordner)
        with mock.patch.object(werkstatt.festpruefung, "pruefen", side_effect=rot), \
                mock.patch.object(werkstatt.integration, "produkte_aus_geruest", side_effect=lambda *a, **k: set(echt(*a, **k)) | {PRODUKT}), \
                mock.patch.object(werkstatt, "produkt_waehlen", side_effect=lambda m, wer, produkt: produkt):
            self.nein(self.committen(story, fence, entfernen=["a.txt", "n/m.bin", "verweis"]), "festpruefung_rot")
        self.assertEqual((stand(ordner), self.kopf(ordner), self.git(ordner, "status", "--porcelain")), (vorher, kopf, ""))

    def test_s186_k4_nichts_zu_committen_nur_ohne_loeschung(self):
        """O186e (k1) ändert die Erwartung aus O186: Eine unversionierte Datei allein zu löschen ist kein nichts_zu_committen mehr, das Löschen bleibt
        (`nur_entfernt`). nichts_zu_committen mit Rücknahme bleibt in jedem anderen Fall: ohne Löschung und mit einem getrackten Pfad, der den Baum nicht
        ändert (nur im Index, nicht im Kopf, etwa nach einem gescheiterten Commit), samt Index."""
        story, fence, ordner = self.vorbereitet()
        self.nein(self.committen(story, fence, entfernen=[]), "nichts_zu_committen")
        (ordner / "frei.txt").write_bytes(b"frei\n")
        daten = self.ok(self.committen(story, fence, entfernen=["frei.txt"]))
        self.assertEqual((daten["commit"], daten["nur_entfernt"]), (None, True))
        self.assertFalse(os.path.lexists(ordner / "frei.txt"))
        self.schreiben(ordner, {"gestaget.txt": "G\n"})
        with mock.patch.object(werkstatt, "_commit", side_effect=kern.Verweigert("commit_fehlgeschlagen", schritt="commit")):
            self.nein(self.committen(story, fence), "commit_fehlgeschlagen")
        self.assertIn("gestaget.txt", self.git(ordner, "ls-files").split("\n"), "nach add -A im Index, nicht im Kopf")
        vorher, index = stand(ordner), self.git(ordner, "ls-files", "-s")
        self.nein(self.committen(story, fence, entfernen=["gestaget.txt"]), "nichts_zu_committen")
        self.assertEqual((stand(ordner), self.git(ordner, "ls-files", "-s")), (vorher, index))


class Ungetrackt(EntfernenTest):
    """O186e (k1, k2, k4): ungetrackte und ignorierte Dateien, Fall S-832 (ein falsches Auspacken hinterließ ungetrackte Reste)."""

    def mit_ignore(self):
        return self.vorbereitet({"a.txt": "A\n", "a/b/c.txt": "C\n", "d.txt": "D\n", ".gitignore": "*.log\nreste/\n"})

    def test_s186e_k4_ungetrackt_neben_getrackter_ein_commit(self):
        story, fence, ordner = self.vorbereitet()
        alt = self.kopf(ordner)
        (ordner / "frei.txt").write_bytes(b"frei\n")
        daten = self.ok(self.committen(story, fence, "a und Rest weg", entfernen=["a.txt", "frei.txt"]))
        self.assertEqual((daten["eltern"], self.kopf(ordner, "HEAD~1"), daten["entfernt"]), ([alt], alt, ["a.txt", "frei.txt"]))
        self.assertNotIn("nur_entfernt", daten)
        self.assertFalse(os.path.lexists(ordner / "a.txt") or os.path.lexists(ordner / "frei.txt"))
        self.assertEqual(self.git(ordner, "diff-tree", "-r", "--name-only", "--no-commit-id", alt, "HEAD"), "a.txt", "genau ein Commit, nur a.txt")
        self.assertEqual([d["getrackt"] for d in daten["entfernt_dateien"]], [True, False])
        self.assertEqual(self.git(ordner, "status", "--porcelain"), "")

    def test_s186e_k1_nur_ungetrackt_loeschen_bleibt(self):
        """Der k1-Fall: nur ungetrackte Dateien, sonst nichts zu committen. Kein Commit, keine Rücknahme, Nachweis backlog.entfernen."""
        story, fence, ordner = self.vorbereitet()
        kopf, zahl = self.kopf(ordner), len([n for n in self.kette() if n["art"] == "backlog.commit_erstellen"])
        self.schreiben(ordner, {"rest/eins.txt": "1\n", "rest/zwei.txt": "2\n"})
        daten = self.ok(self.committen(story, fence, entfernen=["rest/eins.txt", "rest/zwei.txt"]))
        self.assertEqual((daten["commit"], daten["nur_entfernt"], daten["entfernt"]), (None, True, ["rest/eins.txt", "rest/zwei.txt"]))
        self.assertFalse(os.path.lexists(ordner / "rest" / "eins.txt") or os.path.lexists(ordner / "rest" / "zwei.txt"))
        self.assertTrue((ordner / "rest").is_dir(), "leere Ordner bleiben")
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain")), (kopf, ""))
        eintrag = self.letzter("backlog.entfernen")
        self.assertEqual((eintrag["agent"], eintrag["ergebnis"]), ("a1-autor-1", "DECIDED"))
        self.assertEqual((eintrag["daten"]["commit"], eintrag["daten"]["nur_entfernt"], eintrag["daten"]["entfernt"], eintrag["daten"]["story"]),
                         (None, True, ["rest/eins.txt", "rest/zwei.txt"], story))
        self.assertEqual(len([n for n in self.kette() if n["art"] == "backlog.commit_erstellen"]), zahl, "kein Nachweis backlog.commit_erstellen")
        self.assertEqual(self.ok(self.committen(story, fence, entfernen=["d.txt"]))["entfernt"], ["d.txt"], "danach geht es normal weiter")

    def test_s186e_k4_ignorierte_datei_entfernen(self):
        """Auch von .gitignore erfasste Dateien, je Datei; allein bleibt das Löschen wie im k1-Fall."""
        story, fence, ordner = self.mit_ignore()
        kopf = self.kopf(ordner)
        self.schreiben(ordner, {"lauf.log": "log\n", "reste/x.bin": "x\n"})
        self.assertEqual(self.git(ordner, "status", "--porcelain"), "", "beide ignoriert")
        daten = self.ok(self.committen(story, fence, entfernen=["lauf.log", "reste/x.bin"]))
        self.assertEqual((daten["commit"], daten["nur_entfernt"]), (None, True))
        self.assertEqual([d["getrackt"] for d in daten["entfernt_dateien"]], [False, False])
        self.assertFalse(os.path.lexists(ordner / "lauf.log") or os.path.lexists(ordner / "reste" / "x.bin"))
        self.assertEqual(self.kopf(ordner), kopf)
        self.assertEqual(self.git(ordner, "status", "--porcelain", "--ignored"), "", "nichts bleibt, auch nichts Ignoriertes")

    def test_s186e_k4_ruecknahme_stellt_ungetrackte_bytegenau_wieder_her(self):
        """Scheitert der Commit, kommen getrackte, ungetrackte und ignorierte Dateien bytegenau mit Modus zurück, und die ungetrackten geraten nicht in den
        Index (bis O186 legte `git add -A -- <pfade>` sie dort ab)."""
        story, fence, ordner = self.mit_ignore()
        (ordner / "frei.bin").write_bytes(bytes(range(256)) + b"\0\r\n")
        (ordner / "frei.bin").chmod(0o640)
        (ordner / "lauf.log").write_bytes(b"log\n")
        os.symlink("d.txt", ordner / "frei-verweis")
        self.schreiben(ordner, {"d.txt": "D2\n"})
        index = set(self.git(ordner, "ls-files").split("\n"))
        vorher = stand(ordner)
        with mock.patch.object(werkstatt, "_commit", side_effect=kern.Verweigert("commit_fehlgeschlagen", schritt="commit")):
            self.nein(self.committen(story, fence, entfernen=["a.txt", "frei.bin", "lauf.log", "frei-verweis"]), "commit_fehlgeschlagen")
        self.assertEqual(stand(ordner), vorher, "bytegenau, mit Modus, der Verweis mit seinem Ziel")
        self.assertEqual(stat.S_IMODE(os.lstat(ordner / "frei.bin").st_mode), 0o640)
        self.assertEqual(set(self.git(ordner, "ls-files").split("\n")), index, "der Index wie vorher, ohne die ungetrackten")
        self.assertEqual(sorted(self.git(ordner, "status", "--porcelain", "--ignored").split("\n")),
                         ["!! lauf.log", "?? frei-verweis", "?? frei.bin", "M  d.txt"])


class Nachweis(EntfernenTest):
    def test_s186e_k2_nachweis_und_antwort_mit_sha256_und_getrackt(self):
        story, fence, ordner = self.vorbereitet()
        inhalt = bytes(range(256)) + b"\r\n\0ende"
        (ordner / "frei.bin").write_bytes(inhalt)
        os.symlink("a/b/c.txt", ordner / "frei-verweis")
        daten = self.ok(self.committen(story, fence, "drei weg", entfernen=["a.txt", "frei.bin", "frei-verweis"]))
        erwartet = [{"pfad": "a.txt", "sha256": hashlib.sha256(b"A\n").hexdigest(), "getrackt": True},
                    {"pfad": "frei.bin", "sha256": hashlib.sha256(inhalt).hexdigest(), "getrackt": False},
                    {"pfad": "frei-verweis", "sha256": hashlib.sha256(b"a/b/c.txt").hexdigest(), "getrackt": False}]
        self.assertEqual(daten["entfernt_dateien"], erwartet)
        eintrag = self.letzter("backlog.commit_erstellen")
        self.assertEqual((eintrag["daten"]["entfernt_dateien"], eintrag["daten"]["commit"]), (erwartet, daten["commit"]))
        self.assertEqual(eintrag["daten"]["entfernt"], ["a.txt", "frei.bin", "frei-verweis"])

    def test_s186e_k2_nur_entfernt_nennt_sha256_und_getrackt(self):
        story, fence, ordner = self.vorbereitet()
        os.symlink("nirgends", ordner / "toter-verweis")
        daten = self.ok(self.committen(story, fence, entfernen=["toter-verweis"]))
        erwartet = [{"pfad": "toter-verweis", "sha256": hashlib.sha256(b"nirgends").hexdigest(), "getrackt": False}]
        self.assertEqual(daten["entfernt_dateien"], erwartet)
        self.assertEqual(self.letzter("backlog.entfernen")["daten"]["entfernt_dateien"], erwartet)

    def test_s186e_k3_pfad_fehlt_nennt_den_pfad(self):
        """Nicht `entfernen_fehlt`, nicht still übergangen: Der fehlende Pfad unter anderen gültigen verweigert alle, mit dem Pfad in der Antwort."""
        antwort = self.weigert(["a.txt", "a/fehlt.txt"], "pfad_fehlt")
        self.assertEqual((antwort["grund"], antwort["daten"]["pfad"], antwort["daten"]["datei"]), ("pfad_fehlt", "a/fehlt.txt", "a/fehlt.txt"))


class Plattformpfade(EntfernenTest):
    """O186e (k4b): Pfade, die die Plattform im Arbeitsbaum selbst verwaltet. Ermittelt: keine (Begründung an `werkstatt.ENTFERNEN_PLATTFORM_PFADE`)."""

    def test_s186e_k4b_liste_leer_und_keine_eigene_datei_im_arbeitsbaum(self):
        """Gegenprobe zur leeren Liste: Nach `arbeitsbaum_anlegen` und einem Commit liegt im Arbeitsbaum keine Datei der Plattform, auch keine ignorierte."""
        self.assertEqual(werkstatt.ENTFERNEN_PLATTFORM_PFADE, ())
        story, fence, ordner = self.angelegt()
        self.assertEqual(self.git(ordner, "status", "--porcelain", "--ignored"), "")
        self.schreiben(ordner, {"a.txt": "A\n"})
        self.ok(self.committen(story, fence))
        self.assertEqual(self.git(ordner, "status", "--porcelain", "--ignored"), "")

    def test_s186e_k4b_eingespielter_eintrag_getrackt_verweigert(self):
        with mock.patch.object(werkstatt, "ENTFERNEN_PLATTFORM_PFADE", (("d.txt", "Testeintrag"),)):
            daten = self.weigert(["a.txt", "d.txt"], "pfad_plattform")["daten"]
        self.assertEqual((daten["nummer"], daten["datei"]), (2, "d.txt"))

    def test_s186e_k4b_eingespielter_ordner_ungetrackt_verweigert(self):
        """Ein Ordner im Eintrag deckt alles darunter, ohne Groß- und Kleinschreibung; ungetrackt wie getrackt."""
        def marke(ordner):
            self.schreiben(ordner, {"plattform/marke": "m\n"})
        with mock.patch.object(werkstatt, "ENTFERNEN_PLATTFORM_PFADE", (("plattform", "Testeintrag"),)):
            self.assertEqual(self.weigert(["PLATTFORM/marke"], "pfad_plattform", marke)["daten"]["eintrag"], "plattform")
            self.assertEqual(werkstatt._plattform_pfad("plattform/marke"), "plattform")
            self.assertEqual(werkstatt._plattform_pfad("plattform"), "plattform")
            self.assertEqual(werkstatt._plattform_pfad("plattformweg/x"), None, "nur der Ordner, nicht jeder Name mit diesem Anfang")

    def test_s186f_k3_git_datei_verweigert_und_bleibt(self):
        """Die einzige Datei, die die Plattform im Arbeitsbaum anlegt (`.git` aus `git worktree add`), verweigert `_ziel_teile`; sie bleibt byte-gleich.
        Dazu nennt der Kommentar an ENTFERNEN_PLATTFORM_PFADE die Suche mit Datum, Befehl und Fundstellen, und OFFEN O186e-2 ist erledigt."""
        story, fence, ordner = self.vorbereitet()
        datei = ordner / ".git"
        self.assertTrue(datei.is_file(), "im Arbeitsbaum ist .git eine Datei")
        vorher = datei.read_bytes()
        for pfad in (".git", ".GIT"):
            with self.subTest(pfad=pfad):
                daten = self.nein(self.committen(story, fence, entfernen=[pfad]), "entfernen_pfad_ungueltig")["daten"]
                self.assertEqual((daten["nummer"], daten["ursache"]), (1, "ziel_ungueltig"))
                self.assertEqual(datei.read_bytes(), vorher)
        self.assertEqual(self.git(ordner, "status", "--porcelain"), "", "der Arbeitsbaum arbeitet weiter")
        quelle = (ORDNER_PLATTFORMEN / "werkstatt.py").read_text(encoding="utf-8")
        kommentar = quelle.split("\nENTFERNEN_PLATTFORM_PFADE = ()", 1)[0].rsplit("# O186e (k4b", 1)[1]
        for teil in ("O186f (k3)", "2026-12-17", "END10", "grep -nE", "plattformen/*.py", "arbeitsbaum_anlegen", "git worktree add", "_export",
                     "messlauf_junit", "Übergabeordner", "MERGE_HEAD", "aussen._ziel_vorlegen", "_entfernen_zurueck", "read-tree -u"):
            with self.subTest(teil=teil):
                self.assertIn(teil, kommentar)


class Lesegrenze(EntfernenTest):
    """O186f (k1, k2): `_entfernen_lesen` liest nie mehr als nötig: `st_size` am Deskriptor vor dem Lesen, beim Lesen höchstens die Grenze plus 1."""

    def gezaehlt(self, datei, wachsen=None):
        """Patcht `os.read` so, dass es die Bytes zählt, die aus `datei` (dev/ino) gelesen werden; `wachsen` hängt beim ersten Lesen Bytes an."""
        echt_read, echt_fstat = os.read, os.fstat
        ziel = os.stat(datei)
        zahl = {"bytes": 0, "aufrufe": 0}

        def lesen(fd, n):
            info = echt_fstat(fd)
            if (info.st_dev, info.st_ino) == (ziel.st_dev, ziel.st_ino):
                if wachsen and not zahl["aufrufe"]:
                    with open(datei, "ab") as anhang:
                        anhang.write(wachsen)
                zahl["aufrufe"] += 1
                stueck = echt_read(fd, n)
                zahl["bytes"] += len(stueck)
                return stueck
            return echt_read(fd, n)
        return mock.patch.object(werkstatt.os, "read", side_effect=lesen), zahl

    def unveraendert(self, story, fence, ordner, entfernen, pruefen):
        """Die Weigerung `entfernen_zu_gross` mit Pfad; danach nichts gelöscht, HEAD und Index gleich, kein Nachweis einer Löschung."""
        kopf, status = self.kopf(ordner), self.git(ordner, "status", "--porcelain")
        kette = len(self.kette())
        antwort = self.nein(self.committen(story, fence, entfernen=entfernen), "entfernen_zu_gross")
        for pfad in entfernen:
            self.assertTrue(os.path.lexists(ordner / pfad), f"{pfad} bleibt")
        pruefen()
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain")), (kopf, status))
        neu = self.kette()[kette:]
        self.assertEqual(self.kette()[-1]["ergebnis"], "REFUSED")
        self.assertFalse([n for n in neu if n["art"] in ("backlog.commit_erstellen", "backlog.entfernen")], "kein Nachweis einer Löschung")
        return antwort["daten"]

    def test_s186f_k2_sparse_datei_ohne_lesen_verweigert(self):
        """Eine Sparse-Datei weit über ENTFERNEN_MAX_BYTES (seek + 1 Byte, keine Daten auf der Platte): verweigert am `st_size`, gelesen wird nichts,
        höchstens ENTFERNEN_MAX_BYTES + 1. Bis O186e las `_entfernen_lesen` sie ganz in den Speicher (400 MiB) und verweigerte erst danach."""
        story, fence, ordner = self.vorbereitet()
        gross = ordner / "riesig.bin"
        groesse = 4 * werkstatt.ENTFERNEN_MAX_BYTES + 1
        with open(gross, "wb") as datei:
            datei.seek(groesse - 1)
            datei.write(b"x")
        self.assertEqual(os.stat(gross).st_size, groesse)
        patch, zahl = self.gezaehlt(gross)
        with patch:
            daten = self.unveraendert(story, fence, ordner, ["a.txt", "riesig.bin"],
                                      lambda: self.assertEqual(os.stat(gross).st_size, groesse))
        self.assertEqual((daten["hoechstens"], daten["datei"]), (werkstatt.ENTFERNEN_MAX_BYTES, "riesig.bin"))
        self.assertLessEqual(zahl["bytes"], werkstatt.ENTFERNEN_MAX_BYTES + 1)
        self.assertEqual(zahl["bytes"], 0, "st_size reicht, kein Byte gelesen")
        self.assertIn("a.txt", self.im_kopf(ordner))

    def test_s186f_k1_zusammen_mit_den_schon_gelesenen(self):
        """Allein unter der Grenze, zusammen mit den vorigen Pfaden darüber: verweigert vor dem Lesen der zweiten Datei. Gegenprobe: genau an der Grenze geht es."""
        story, fence, ordner = self.vorbereitet()
        (ordner / "eins.bin").write_bytes(b"1" * 600)
        (ordner / "zwei.bin").write_bytes(b"2" * 600)
        (ordner / "rest.bin").write_bytes(b"3" * 400)
        with mock.patch.object(werkstatt, "ENTFERNEN_MAX_BYTES", 1000):
            patch, zahl = self.gezaehlt(ordner / "zwei.bin")
            with patch:
                daten = self.unveraendert(story, fence, ordner, ["eins.bin", "zwei.bin"], lambda: None)
            self.assertEqual((daten["hoechstens"], daten["datei"]), (1000, "zwei.bin"))
            self.assertEqual(zahl["bytes"], 0, "die zweite Datei wird nicht gelesen")
            erledigt = self.ok(self.committen(story, fence, entfernen=["eins.bin", "rest.bin"]))  # 600 + 400 = 1000: genau an der Grenze
        self.assertEqual(erledigt["entfernt"], ["eins.bin", "rest.bin"])
        self.assertFalse(os.path.lexists(ordner / "eins.bin") or os.path.lexists(ordner / "rest.bin"))

    def test_s186f_k1_datei_waechst_beim_lesen(self):
        """Nach `fstat` wächst die Datei weit über die Grenze: gelesen werden höchstens Grenze + 1 Bytes, dann `entfernen_zu_gross`."""
        story, fence, ordner = self.vorbereitet()
        datei = ordner / "waechst.log"
        datei.write_bytes(b"klein\n")
        with mock.patch.object(werkstatt, "ENTFERNEN_MAX_BYTES", 1000):
            patch, zahl = self.gezaehlt(datei, wachsen=b"w" * 50000)
            with patch:
                daten = self.unveraendert(story, fence, ordner, ["waechst.log"], lambda: None)
        self.assertEqual(daten["datei"], "waechst.log")
        self.assertGreater(zahl["bytes"], 0, "die Datei war beim fstat klein und wird gelesen")
        self.assertLessEqual(zahl["bytes"], 1001)
        self.assertEqual(datei.stat().st_size, 6 + 50000)


class Doku(EntfernenTest):
    def test_s186e_k5_beschreibung_und_schnittstellen(self):
        """Die Einträge in CHANGELOG und OFFEN prüft internes Dokument."""
        text = werkstatt.commit_erstellen.werkzeug["description"]
        for teil in ("pfad_fehlt", "pfad_plattform", "nur_entfernt", "entfernt_dateien", "ungetrackt", "backlog.entfernen"):
            with self.subTest(teil=teil):
                self.assertIn(teil, text)
        self.assertNotIn("entfernen_fehlt", text)
        schnittstellen = (ORDNER_PLATTFORMEN / "SCHNITTSTELLEN.md").read_text(encoding="utf-8")
        abschnitt = schnittstellen.split("## O186 ", 1)[1].split("\n## ", 1)[0]
        for teil in ("O186e", "pfad_fehlt", "pfad_plattform", "nur_entfernt", "entfernt_dateien", "backlog.entfernen", "ENTFERNEN_PLATTFORM_PFADE"):
            with self.subTest(teil=teil):
                self.assertIn(teil, abschnitt)

    def test_s186_k1_k6_beschreibung_nennt_den_weg(self):
        text = werkstatt.commit_erstellen.werkzeug["description"]
        for teil in ("`entfernen`", "`rm` und `git rm` sind gesperrt", "entfernen_zu_viele", "entfernen_doppelt", "entfernen_ungueltig", "pfad_fehlt",
                     "entfernen_kein_datei", "entfernen_pfad_ungueltig", "aussen_uebernehmen"):
            with self.subTest(teil=teil):
                self.assertIn(teil, text)

    def test_s186_k1_schema_wie_andere_listen(self):
        """Wie `dateien` von `aussenschritt_abschliessen`: Typ array, nicht Pflicht."""
        schema = werkstatt.commit_erstellen.werkzeug["inputSchema"]
        import aussen
        vorbild = aussen.aussenschritt_abschliessen.werkzeug["inputSchema"]
        self.assertEqual(schema["properties"]["entfernen"], vorbild["properties"]["dateien"])
        self.assertNotIn("entfernen", schema["required"])

    def test_s186_k6_guard_nennt_den_ersatz_ohne_lockerung(self):
        self.assertIn("`commit_erstellen` mit `entfernen`", guard.HINWEISE["git_schreiben_ueber_werkzeug"])
        self.assertFalse(guard.Pruefung._git_liest("rm", ["a.txt"]), "git rm bleibt schreibend")

    def test_s186f_k4_negativ_falsche_id_wird_gefunden(self):
        """Gegenprobe: Die Prüfung erkennt eine Angabe wie die alte `Beschreibung::…` als nicht auffindbar."""
        import unittest
        ids = ids_aus_text("Tests in `tests/test_o186_entfernen.py`: `Beschreibung::test_s186_k1_k6_beschreibung_nennt_den_weg`, `::test_x`, `Loeschen`")
        self.assertEqual(ids, ["test_o186_entfernen.Beschreibung.test_s186_k1_k6_beschreibung_nennt_den_weg", "test_o186_entfernen.Beschreibung.test_x",
                               "test_o186_entfernen.Loeschen"])
        geladen = unittest.defaultTestLoader.loadTestsFromName(ids[0])
        self.assertEqual([type(f).__name__ for f in geladen], ["_FailedTest"])

    def test_s186f_k6_schnittstellen(self):
        schnittstellen = (ORDNER_PLATTFORMEN / "SCHNITTSTELLEN.md").read_text(encoding="utf-8")
        abschnitt = schnittstellen.split("## O186 ", 1)[1].split("\n## ", 1)[0]
        for teil in ("O186f", "st_size", "os.fstat", "plus 1", "wächst", "entfernen_zu_gross` {hoechstens, datei"):
            with self.subTest(teil=teil):
                self.assertIn(teil, abschnitt)
