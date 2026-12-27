"""S-920 (Q-2, PL-36): Rückwege ohne Datenverlust. Scheitert ein Nachweis oder ein Schritt mitten im Ablauf, bleibt kein gemischter Zustand, und außerhalb
des Arbeitsbaums wird nichts gelöscht. Gescheiterte Rückwege führen zu STOP und einer Nachricht an Gruender (D-1831).

Gegen die echte Form: echte git-Repos, die echte Kette, die echten Verben. Ersetzt ist nur, was den Fehler auslöst (der Nachweis, der Schritt).
(a) sicherung.update, (b) zweites Scheitern, (c) Verweis im Pfad des Diffs, (d) integrieren_mensch, (e) ablegen_mensch."""
import os
import subprocess
import tempfile
from pathlib import Path
from unittest import mock

import test_einarbeiten  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
import test_etappenlauf
import test_merge_queue
from test_go import GoTest
from test_prueflauf import PRODUKT
from test_sicherung import GIT_UMGEBUNG, SicherungTest

import aussen
import integration
import kern
import sicherung


def _git(ordner, *teile):
    return subprocess.run(["git", "-C", str(ordner), *teile], capture_output=True, text=True, check=True, env={**os.environ, **GIT_UMGEBUNG}).stdout.strip()


def _nachrichten(test, vorgang_teil=""):
    with kern.lesen() as db:
        return sorted(z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE code = 'info.system.notice' AND vorgang LIKE ?", (f"%{vorgang_teil}%",)))


class UpdateRueckweg(SicherungTest):
    """(a) und (b): `sicherung.update`, Rückweg bei scheiterndem Nachweis."""

    def erzeugen_anlegen(self, inhalt):
        (self.home / "geruest" / "bootstrap").mkdir(exist_ok=True)
        (self.home / "geruest" / "bootstrap" / "erzeugen.py").write_text(inhalt, encoding="utf-8")
        _git(self.home / "geruest", "add", ".")
        _git(self.home / "geruest", "commit", "-q", "-m", "erzeugen")
        return _git(self.home / "geruest", "rev-parse", "HEAD")

    def kopf(self):
        return _git(self.home / "geruest", "rev-parse", "HEAD")

    @staticmethod
    def schreibt(text):
        return f"import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text({text!r})\n"

    def nachweis_wirft(self, art):
        echt = kern.nachweis

        def kaputt(name, *rest, **benannt):
            if name == art:
                raise kern.Verweigert("platte_voll")
            return echt(name, *rest, **benannt)
        return mock.patch.object(kern, "nachweis", side_effect=kaputt)

    def unter_vollmacht(self):
        return mock.patch.object(kern, "architekt_auftrag", return_value={"auftrag": "test"})

    def stop_aufraeumen(self):
        self.addCleanup(lambda: kern.stop_pfad().unlink(missing_ok=True))

    def test_a_nachweis_wirft_head_und_erzeugnis_wie_vorher_stop_geloest(self):
        alt = self.erzeugen_anlegen(self.schreibt("alt"))
        neu = self.erzeugen_anlegen(self.schreibt("neu"))
        _git(self.home / "geruest", "checkout", "-q", alt)
        with self.als(None), self.unter_vollmacht(), self.nachweis_wirft("sicherung.update"):
            antwort = self.nein(sicherung.update(ref=neu), "platte_voll")
        self.assertEqual(self.kopf(), alt, "HEAD des Gerüsts steht wieder auf dem alten Commit")
        self.assertEqual((self.home / "erzeugt.txt").read_text(), "alt", "das Erzeugnis ist das des alten Stands")
        self.assertFalse(kern.stop_aktiv(), "STOP ist gelöst")
        self.assertIsNone(self.letzter("sicherung.update"))
        self.assertIsNone(self.letzter("sicherung.update_rueckweg_fehlgeschlagen"))
        self.assertNotEqual(antwort["grund"], "update_rueckweg_fehlgeschlagen")

    def test_a_ohne_vollmacht_bleibt_der_neue_stand_wenn_der_nachweis_wirft(self):
        """Gegenprobe zu S-647: Der Rückweg über den Nachweis gilt nur unter Vollmacht; ohne sie wirft der Nachweis ohne Zustandsänderung zurück."""
        alt = self.erzeugen_anlegen(self.schreibt("alt"))
        neu = self.erzeugen_anlegen(self.schreibt("neu"))
        _git(self.home / "geruest", "checkout", "-q", alt)
        with self.als(None), self.nachweis_wirft("sicherung.update"):
            self.nein(sicherung.update(ref=neu), "platte_voll")
        self.assertFalse(kern.stop_aktiv())
        self.assertIsNone(self.letzter("sicherung.update_rueckweg_fehlgeschlagen"))

    def test_b_zweites_scheitern_im_rueckweg_eigener_code_stop_und_meldung_an_gruender(self):
        alt = self.erzeugen_anlegen("raise SystemExit(3)\n")  # der Rückweg erzeugt mit dem Skript des alten Stands und scheitert
        neu = self.erzeugen_anlegen(self.schreibt("neu"))
        _git(self.home / "geruest", "checkout", "-q", alt)
        self.stop_aufraeumen()
        with self.als(None), self.unter_vollmacht(), self.nachweis_wirft("sicherung.update"):
            antwort = self.nein(sicherung.update(ref=neu), "update_rueckweg_fehlgeschlagen")
        self.assertEqual((antwort["daten"]["alt"], antwort["daten"]["neu"]), (alt, neu))
        self.assertTrue(kern.stop_aktiv(), "STOP bleibt: Es gibt keinen sicheren Stand")
        meldung = self.letzter("sicherung.update_rueckweg_fehlgeschlagen")
        self.assertEqual((meldung["ergebnis"], meldung["daten"]["alt"], meldung["daten"]["neu"]), ("REFUSED", alt, neu))
        self.assertEqual(_nachrichten(self), ["gruender", "stabs-agent"], "Gruender hört es")
        self.assertIsNone(self.letzter("sicherung.update"), "kein Erfolgsnachweis")

    def test_b_erzeugen_scheitert_und_der_rueckweg_auch(self):
        alt = self.erzeugen_anlegen("raise SystemExit(4)\n")
        neu = self.erzeugen_anlegen("raise SystemExit(3)\n")
        _git(self.home / "geruest", "checkout", "-q", alt)
        self.stop_aufraeumen()
        with self.als(None):
            antwort = self.nein(sicherung.update(ref=neu), "update_rueckweg_fehlgeschlagen")
        self.assertTrue(kern.stop_aktiv())
        self.assertEqual(antwort["daten"]["ursache"], "erzeugen_fehlgeschlagen")
        self.assertEqual(_nachrichten(self), ["gruender", "stabs-agent"])

    def test_b_erzeugen_scheitert_der_rueckweg_gelingt_ist_der_alte_code(self):
        """Gegenprobe: Gelingt der Rückweg, bleibt der Code `erzeugen_fehlgeschlagen`, STOP ist gelöst, nichts geht an Gruender."""
        alt = self.erzeugen_anlegen(self.schreibt("alt"))
        neu = self.erzeugen_anlegen("raise SystemExit(3)\n")
        _git(self.home / "geruest", "checkout", "-q", alt)
        with self.als(None):
            self.nein(sicherung.update(ref=neu), "erzeugen_fehlgeschlagen")
        self.assertEqual((self.kopf(), (self.home / "erzeugt.txt").read_text(), kern.stop_aktiv()), (alt, "alt", False))
        self.assertEqual(_nachrichten(self), [])


class VerweisImDiffPfad(test_einarbeiten.EinarbeitenTest):
    """(c): Der Rückweg des Takts (`_baum_wiederherstellen`) löscht nie durch einen Verweis hindurch."""

    def test_c_verweis_auf_dem_weg_nichts_ausserhalb_geloescht_meldung_an_den_stab(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        alt = self.kopf(ordner)
        main = self.main_weiter({"weiter.txt": "weiter\n"})
        with tempfile.TemporaryDirectory() as aussen_ordner:
            aussen_pfad = Path(aussen_ordner)
            (aussen_pfad / "opfer.txt").write_text("nicht löschen\n", encoding="utf-8")
            (aussen_pfad / "unter").mkdir()
            (aussen_pfad / "unter" / "auch.txt").write_text("auch nicht\n", encoding="utf-8")
            vorher = sorted(p.relative_to(aussen_pfad).as_posix() for p in aussen_pfad.rglob("*"))
            os.symlink(aussen_pfad, ordner / "link")
            (ordner / "zweite.txt").write_text("vom Takt geschrieben\n", encoding="utf-8")
            leer = integration.LEER
            e = {"story": story, "produkt": PRODUKT, "ordner": str(ordner), "alt": alt, "neu": main, "main": main, "baum": "begonnen", "zweig": False,
                 "pfade": {"link/opfer.txt": (leer, "x"), "link/unter/auch.txt": (leer, "x"), "zweite.txt": (leer, "y")}}
            with kern.im_kontext(kern.plattform_kontext("takt")):
                fehlgeschlagen = integration.einarbeitung_zuruecksetzen([e])
            self.assertEqual(fehlgeschlagen, [e], "zuruecksetzen_fehlgeschlagen")
            self.assertEqual(sorted(p.relative_to(aussen_pfad).as_posix() for p in aussen_pfad.rglob("*")), vorher, "0 Dateien außerhalb gelöscht")
            self.assertEqual((aussen_pfad / "opfer.txt").read_text(encoding="utf-8"), "nicht löschen\n")
            self.assertEqual((aussen_pfad / "unter" / "auch.txt").read_text(encoding="utf-8"), "auch nicht\n")
        self.assertTrue((ordner / "zweite.txt").exists(), "alles oder nichts: auch im Baum wird nichts gelöscht, wenn der Weg unsicher ist")
        meldung = self.letzter("integration.einarbeiten_zuruecksetzen_fehlgeschlagen")
        self.assertEqual((meldung["ergebnis"], meldung["daten"]["story"], meldung["daten"]["alt"]), ("REFUSED", story, alt))
        with kern.lesen() as db:
            an = sorted(z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = ? AND code = 'info.system.notice'", (story,)))
        self.assertEqual(an, ["gruender", "stabs-agent"])

    def test_c_ohne_verweis_raeumt_der_rueckweg_nur_den_eigenen_pfad(self):
        """Gegenprobe: Ohne Verweis nimmt derselbe Weg die vom Takt geschriebene Datei weg und lässt fremde Dateien stehen."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        alt = self.kopf(ordner)
        main = self.main_weiter({"weiter.txt": "weiter\n"})
        (ordner / "weiter.txt").write_text("vom Takt\n", encoding="utf-8")
        (ordner / "fremd.txt").write_text("fremd\n", encoding="utf-8")
        e = {"story": story, "produkt": PRODUKT, "ordner": str(ordner), "alt": alt, "neu": main, "main": main, "baum": "begonnen", "zweig": False,
             "pfade": {"weiter.txt": (integration.LEER, "x")}}
        with kern.im_kontext(kern.plattform_kontext("takt")):
            self.assertEqual(integration.einarbeitung_zuruecksetzen([e]), [])
        self.assertEqual((ordner / "weiter.txt").exists(), False)
        self.assertEqual((ordner / "fremd.txt").read_text(encoding="utf-8"), "fremd\n")


class IntegrierenRueckweg(test_merge_queue.QueueTest):
    """(d): `integrieren_mensch` über `vorspulen`."""

    def abgenommen(self, story):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))

    def test_d_hauptzweig_reserviert(self):
        a, b, _, _ = self.beide_berichtet()
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.abgenommen(b)
        vorher = self.kopf(self.repo)
        with self.als(None):
            daten = self.nein(integration.integrieren_mensch("gruender", b), "hauptzweig_reserviert")["daten"]
        self.assertEqual(daten["reserviert"], {PRODUKT: a})
        self.assertEqual(self.kopf(self.repo), vorher)
        self.assertIsNone(self.letzter("integration.vorspulen"))

    def test_d_vorgaenger_offen(self):
        a, b = self.zwei_stories()
        baum_b = self.berichten(b, {"b.txt": "B\n"}, agent="a1-autor-2")
        self.abgenommen(b)
        with kern.transaktion() as db:
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'o1-po', ?)", (b, a, kern.jetzt_iso()))
        vorher = self.kopf(self.repo)
        with self.als(None):
            daten = self.nein(integration.integrieren_mensch("gruender", b), "vorgaenger_offen")["daten"]
        self.assertEqual(daten["vorgaengerinnen"], [a])
        self.assertEqual((self.kopf(self.repo), self.git(self.repo, "status", "--porcelain", "--untracked-files=no")), (vorher, ""))
        self.assertNotEqual(self.kopf(baum_b), vorher)

    def test_d_scheitert_der_nachweis_steht_der_hauptzweig_auf_dem_alten_commit(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.abgenommen(story)
        vorher = self.kopf(self.repo)
        echt = kern.nachweis

        def kaputt(art, *rest, **benannt):
            if art == "integration.vorspulen":
                raise kern.Verweigert("platte_voll")
            return echt(art, *rest, **benannt)
        with self.als(None), mock.patch.object(kern, "nachweis", side_effect=kaputt):
            self.nein(integration.integrieren_mensch("gruender", story), "platte_voll")
        self.assertEqual(self.kopf(self.repo), vorher, "Hauptzweig auf dem alten Commit")
        self.assertEqual(self.git(self.repo, "rev-parse", "refs/heads/main"), vorher)
        self.assertEqual(self.git(self.repo, "status", "--porcelain", "--untracked-files=no"), "", "Index und Arbeitsbaum stimmig")
        self.assertFalse((self.repo / "a.txt").exists())
        self.assertIsNone(self.letzter("integration.vorspulen"))
        self.assertIsNone(self.letzter("integration.zuruecksetzen_fehlgeschlagen"))
        with self.als(None):  # danach geht es: kein gemischter Zustand
            self.assertEqual(self.ok(integration.integrieren_mensch("gruender", story))["vorgespult"][0]["neu"], self.kopf(ordner))


class MergeStoppRueckweg(test_etappenlauf.EtappenlaufTest):
    """(d): Merge-Stopp des roten Etappenlaufs gilt auch für `integrieren_mensch`."""

    def test_d_merge_stopp_greift(self):
        self.aufbauen({"fehler.txt": "rot\n"}, None)
        self.bericht_ohne_tor(self.c, {"c.txt": "C\n"})
        self.fertig(self.a)
        self.fertig(self.b)
        self.durchlaufen()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (self.c,))
        vorher = self.kopf(self.repo)
        with self.als(None):
            self.nein(integration.integrieren_mensch("gruender", self.c), "etappenlauf_rot")
        self.assertEqual((self.kopf(self.repo), self.git(self.repo, "status", "--porcelain", "--untracked-files=no")), (vorher, ""))
        self.assertIsNone(self.letzter("integration.vorspulen"))


class AblegenRueckweg(GoTest):
    """(e): `ablegen_mensch` hinterlässt bei einem Fehler nichts."""

    def bereit(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        return kennung, self.ablage()

    def nichts(self, kennung, ablage):
        self.assertFalse(os.path.lexists(ablage / kennung), "kein Ordner")
        self.assertEqual(sorted(p.name for p in ablage.iterdir()), [], "kein .neu, kein Zwischenordner")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM go_ablagen").fetchone()[0], 0, "keine go_ablagen-Zeile")
        self.assertIsNone(self.letzter("aussen.ablegen"))

    def test_e_nachweis_wirft_nach_dem_verschieben(self):
        kennung, ablage = self.bereit()
        echt = kern.nachweis

        def kaputt(art, *rest, **benannt):
            if art == "aussen.ablegen":
                raise kern.Verweigert("platte_voll")
            return echt(art, *rest, **benannt)
        with mock.patch.object(kern, "nachweis", side_effect=kaputt):
            self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "platte_voll")
        self.nichts(kennung, ablage)
        self.ok(self.mensch(aussen.ablegen_mensch, "gruender", kennung))  # danach geht es

    def test_e_verschieben_scheitert(self):
        kennung, ablage = self.bereit()
        with mock.patch.object(aussen.os, "rename", side_effect=OSError("voll")):
            self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung))  # kern.antwortet macht aus dem Fehler eine Weigerung
        self.nichts(kennung, ablage)
