"""O189 (OPL-189): `aussen_uebernehmen(…, ziel, auspacken=True)` packt ein Archiv auch direkt in die Produktwurzel werkstatt/<story>/<produkt>.

k1: `_ziel_teile` mit dem ausdrücklichen Modus `ordner` (drei Teile zulässig), ohne auspacken bleibt die Wurzel `ziel_ausserhalb` wie bisher. k2: Jede Datei des
Archivs geht weiter einzeln durch `_ziel_teile` (mindestens vier Teile), ein unzulässiger Eintrag verweigert das ganze Archiv. k3: `…/<produkt>/` und `…/<produkt>/.`
bleiben `ziel_ungueltig`, `ersatz` nennt die kanonische Form. k4: Nachweis und Zeilen. k5: Werkzeugtext. k7: Doku.
Am alten Stand ist jeder Test dieser Datei rot: Dort verweigerte `_ziel_teile` jedes Ziel mit drei Teilen (`ziel_ausserhalb`), auch mit auspacken."""
import hashlib
import json
import re
import stat
import tarfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import test_aussen
from test_c_k5_laufzeit import UT, sonder, tar, zip_

import aussen
import backlog

PLATTFORMEN = Path(__file__).resolve().parents[1]
# Dateien auf erster und tieferer Ebene; alt.txt liegt im HEAD (b"alt\n") und ist im Arbeitsbaum unverändert, darf also ersetzt werden.
INHALT = [("LIESMICH.md", b"Quellbaum\n"), ("alt.txt", b"neu\n"), ("src/teil.py", b"wert = 1\n"), ("src/tief/daten.bin", bytes(range(256)) + b"\r\n\0")]


def sha(daten):
    return hashlib.sha256(daten).hexdigest()


class WurzelTest(test_aussen.AussenTest):
    git, ziel, uebernahmen = (getattr(test_aussen.Uebernehmen, n) for n in ("git", "ziel", "uebernahmen"))

    def setUp(self):
        super().setUp()
        repo = self.home / "produkte" / "web"
        repo.mkdir(parents=True)
        (repo / "alt.txt").write_bytes(b"alt\n")
        self.git(repo, "init", "--quiet", "-b", "main")
        self.git(repo, "add", "-A")
        self.git(repo, *test_aussen.GIT_ICH, "commit", "--quiet", "-m", "Start")
        self.story, self.fence = self.story_gezogen(UT)
        with self.als(UT):
            self.baum = self.home / self.ok(backlog.arbeitsbaum_anlegen(self.story, self.fence, "web"))["ordner"]
        self.assertEqual(self.baum, self.home / self.ziel(), "der Arbeitsbaum ist die Produktwurzel")

    def schritt(self, daten, name="baum.tar"):
        """Ein abgeschlossener Schritt mit dieser Ergebnisdatei; liefert die Kennung."""
        kennung = self.ok(self.anlegen(UT, self.story))["id"]
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, [self.datei(name, daten)], "Quellbaum"))
        return kennung

    def holen(self, kennung, ziel, name="baum.tar", auspacken=True):
        with self.als(UT):
            return aussen.aussen_uebernehmen(kennung, name, self.story, self.fence, ziel, auspacken=auspacken)

    def stand(self):
        """Alles unter werkstatt/ (Dateien mit Bytes, Ordner mit None): auch ein angelegter Ordner oder ein Ausbruch in eine andere Story fiele auf."""
        wurzel = self.home / "werkstatt"
        return {p.relative_to(wurzel).as_posix(): (p.read_bytes() if p.is_file() else None) for p in sorted(wurzel.rglob("*"))}

    def nichts_geschrieben(self, vorher):
        self.assertEqual(self.stand(), vorher, "Arbeitsbaum unverändert, auch keine angelegten Ordner")
        self.assertEqual(self.uebernahmen(), [])
        self.assertIsNone(self.letzter("aussen.uebernehmen"))


class Wurzel(WurzelTest):
    def test_s1a_k4_archiv_tar_gz_und_zip_in_die_wurzel(self):
        """k1, k4, k6 a): Dateien auf erster und tieferer Ebene liegen bytegenau unter der Wurzel, Zeilen tragen den vollen Pfad, der Nachweis die Wurzel."""
        for name, daten in (("baum.tar.gz", tar(*INHALT, modus="w:gz")), ("baum.zip", zip_(*INHALT))):
            with self.subTest(name=name):
                vorher = len(self.uebernahmen())
                antwort = self.ok(self.holen(self.schritt(daten, name), self.ziel(), name))
                for pfad, inhalt in INHALT:
                    self.assertEqual((self.baum / pfad).read_bytes(), inhalt, pfad)
                    self.assertEqual(stat.S_IMODE((self.baum / pfad).stat().st_mode), 0o644)
                voll = [(self.ziel(*p.split("/")), len(i), sha(i)) for p, i in sorted(INHALT)]
                self.assertEqual(antwort["ziel"], self.ziel())
                self.assertEqual([(d["ziel"], d["bytes"], d["sha256"]) for d in antwort["dateien"]], voll)
                zeilen = self.uebernahmen()[vorher:]
                self.assertEqual([(z["ziel"], z["bytes"], z["sha256"]) for z in zeilen], voll)
                self.assertEqual({(z["datei"], z["story"], z["agent"]) for z in zeilen}, {(name, self.story, UT)})
                nachweis = self.letzter("aussen.uebernehmen")["daten"]
                liste = [[d["id"], d["ziel"], d["sha256"]] for d in antwort["dateien"]]
                self.assertEqual((nachweis["ziel"], nachweis["ausgepackt"], nachweis["sha256"], nachweis["liste_sha256"]),
                                 (self.ziel(), len(INHALT), sha(daten), sha(json.dumps(liste, ensure_ascii=False).encode("utf-8"))))
                self.assertIn(f"`commit_erstellen` mit eintrag_id {self.story}, produkt web und einer nachricht", antwort["hinweis"])
        self.assertEqual(len(self.uebernahmen()), 2 * len(INHALT))

    def test_s1b_wurzel_ohne_auspacken_verweigert_wie_bisher(self):
        """k1, k6 b): Dieselbe Wurzel geht mit auspacken, ohne auspacken ist das Ziel eine Datei und die Weigerung bleibt `ziel_ausserhalb` mit dem alten Text."""
        daten = tar(*INHALT)
        kennung = self.schritt(daten)
        vorher = self.stand()
        antwort = self.nein(self.holen(kennung, self.ziel(), auspacken=False), "ziel_ausserhalb")
        self.assertEqual(antwort["grund"], "ziel_ausserhalb")
        self.assertEqual(antwort["daten"]["erwartet"], f"werkstatt/{self.story}/<produkt>/<Pfad>")
        self.nichts_geschrieben(vorher)
        self.ok(self.holen(kennung, self.ziel()))
        self.assertEqual((self.baum / "src" / "teil.py").read_bytes(), b"wert = 1\n")

    def test_s1_negativ_ordner_ist_ein_ausdruecklicher_modus(self):
        """k1: kein zweiter Prüfweg daneben. `_ziel_teile` nimmt drei Teile nur mit `ordner`, Dateien brauchen weiter vier."""
        self.assertEqual(aussen._ziel_teile(self.ziel(), self.story, ordner=True), ["werkstatt", self.story, "web"])
        with self.assertRaises(aussen.kern.Verweigert) as r:
            aussen._ziel_teile(self.ziel(), self.story)
        self.assertEqual(r.exception.grund, "ziel_ausserhalb")
        self.assertEqual(aussen._ziel_teile(self.ziel("a.txt"), self.story), ["werkstatt", self.story, "web", "a.txt"])


class Kanonisch(WurzelTest):
    def test_s3_schraegstrich_und_punkt_bleiben_ungueltig(self):
        """k3, k6 c): `…/<produkt>/` und `…/<produkt>/.` → `ziel_ungueltig`, nichts geschrieben; `ersatz` nennt die Form ohne Schrägstrich."""
        kennung = self.schritt(tar(*INHALT))
        vorher = self.stand()
        for ziel in (self.ziel() + "/", self.ziel() + "/."):
            with self.subTest(ziel=ziel):
                antwort = self.nein(self.holen(kennung, ziel), "ziel_ungueltig")
                self.assertEqual(antwort["grund"], "ziel_ungueltig")
                ersatz = antwort["daten"]["ersatz"]
                self.assertIn(f"genau werkstatt/{self.story}/<produkt>", ersatz)
                self.assertIn("ohne Schrägstrich am Ende", ersatz)
        self.nichts_geschrieben(vorher)

    def test_s3_negativ_ohne_auspacken_kein_ersatz(self):
        """k3: Ohne auspacken bleibt die Weigerung `ziel_ungueltig` genau wie bisher (ohne `ersatz`)."""
        kennung = self.schritt(tar(*INHALT))
        antwort = self.nein(self.holen(kennung, self.ziel() + "/", auspacken=False), "ziel_ungueltig")
        self.assertNotIn("ersatz", antwort["daten"])
        self.assertEqual(aussen.WURZEL_FORM.format(story=self.story), f"werkstatt/{self.story}/<produkt>")
        self.assertIn(aussen.WURZEL_FORM.format(story=self.story), aussen.WURZEL_ERSATZ.format(form=aussen.WURZEL_FORM.format(story=self.story)))


class Ausbruch(WurzelTest):
    def test_s2_ausbruch_aus_der_wurzel_verweigert_das_ganze_archiv(self):
        """k2, k6 d): `../x`, `../../andere-story/x`, absoluter Pfad, `.git/config` und `.GIT/hooks/pre-commit` auf erster Ebene unter der Wurzel, Symlink und
        Hardlink: das ganze Archiv verweigert, auch die gute Datei daneben fehlt, keine Ordner angelegt."""
        gut = ("gut.txt", b"gut\n")
        faelle = [(tar(gut, (n, b"x")), "archiv_pfad_ausbruch") for n in ("../x", "../../andere-story/x", "/x", ".git/config", ".GIT/hooks/pre-commit")]
        faelle += [(zip_(gut, (n, b"x")), "archiv_pfad_ausbruch") for n in ("../x", ".git/config")]
        faelle += [(tar(gut, sonder(n, art, ziel)), "archiv_eintrag_unzulaessig")
                   for n, art, ziel in (("zeiger", tarfile.SYMTYPE, "../../x"), ("hart", tarfile.LNKTYPE, "gut.txt"), ("tief/zeiger", tarfile.SYMTYPE, "/etc/hosts"))]
        link = zipfile.ZipInfo("zeiger")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        faelle.append((zip_(gut, (link, b"../../x")), "archiv_eintrag_unzulaessig"))
        vorher = self.stand()
        for daten, grund in faelle:
            with self.subTest(grund=grund, n=len(daten)):
                self.nein(self.holen(self.schritt(daten), self.ziel()), grund)
        self.nichts_geschrieben(vorher)
        self.assertFalse((self.home / "werkstatt" / "andere-story").exists())

    def test_s2_jede_datei_einzeln_durch_ziel_teile(self):
        """k2: Auch an der Wurzel prüft `_ziel_teile` jede Datei mit mindestens vier Teilen, unabhängig von `archiv` (hier umgangen): kein `..`, kein `.git`
        (auch `.GIT`) auf erster Ebene, kein absoluter Teil, Namen nach DATEINAME, nichts Geheimes. Ein Eintrag verweigert alles."""
        kennung = self.schritt(tar(*INHALT))
        vorher = self.stand()
        gut = ("gut.txt", b"gut\n")
        for eintrag, grund in ((("../x", b"x"), "ziel_ungueltig"), (("../../andere-story/x", b"x"), "ziel_ungueltig"), (("/x", b"x"), "ziel_ungueltig"),
                               ((".git/config", b"x"), "ziel_ungueltig"), ((".GIT/hooks/pre-commit", b"x"), "ziel_ungueltig"),
                               ((".versteckt", b"x"), "ziel_dateiname"), (("schluessel.pem", b"x"), "ziel_geheim")):
            with self.subTest(eintrag=eintrag[0]), mock.patch.object(aussen.archiv, "auspacken", return_value=[gut, eintrag]):
                antwort = self.nein(self.holen(kennung, self.ziel()), grund)
                self.assertEqual(antwort["grund"], grund)
        self.nichts_geschrieben(vorher)

    def test_s2_andere_story_und_zwei_teile_weiter_verweigert(self):
        """k6 e): werkstatt/<andere Story>/<produkt> und werkstatt/<story> bleiben `ziel_ausserhalb`; die Weigerung nennt die Wurzel als zulässige Form."""
        kennung = self.schritt(tar(*INHALT))
        andere = self.story_bereit()
        vorher = self.stand()
        for ziel in (f"werkstatt/{andere}/web", f"werkstatt/{self.story}", "werkstatt", f"werkstatt/{andere}/web/neu"):
            with self.subTest(ziel=ziel):
                antwort = self.nein(self.holen(kennung, ziel), "ziel_ausserhalb")
                self.assertEqual(antwort["daten"]["erwartet"], f"werkstatt/{self.story}/<produkt> oder werkstatt/{self.story}/<produkt>/<Pfad>")
        self.nichts_geschrieben(vorher)

    def test_s2_geaenderte_datei_in_der_wurzel_ziel_geaendert(self):
        """k6 f): Eine vorhandene, seit dem HEAD geänderte Datei in der Wurzel → `ziel_geaendert` wie bisher, nichts geschrieben."""
        (self.baum / "alt.txt").write_bytes(b"eigene Arbeit\n")
        kennung = self.schritt(tar(*INHALT))
        vorher = self.stand()
        antwort = self.nein(self.holen(kennung, self.ziel()), "ziel_geaendert")
        self.assertEqual(antwort["daten"]["datei"], self.ziel("alt.txt"))
        self.nichts_geschrieben(vorher)
        self.assertEqual((self.baum / "alt.txt").read_bytes(), b"eigene Arbeit\n")


class Werkzeugtext(WurzelTest):
    FORM = "werkstatt/<story>/<produkt>"

    def test_s5_werkzeugtext_nennt_die_wurzel_und_genau_diese_form_gilt(self):
        """k5 (Vorgabe Architekt): Der Text nennt die Produktwurzel als Ziel für auspacken in der Form ohne Schrägstrich am Ende, und genau diese Form ist gültig."""
        text = aussen.aussen_uebernehmen.werkzeug["description"]
        treffer = re.search(r"auspacken=true.*?Produktwurzel (werkstatt/<story>/<produkt>)(?![/\w.])", text)
        self.assertIsNotNone(treffer, text)
        self.assertIn("ohne Schrägstrich am Ende", text[treffer.end():treffer.end() + 40])
        self.assertEqual(treffer.group(1), self.FORM)
        self.assertEqual(aussen.WURZEL_FORM.format(story="<story>"), self.FORM)
        ziel = treffer.group(1).replace("<story>", self.story).replace("<produkt>", "web")
        antwort = self.ok(self.holen(self.schritt(tar(*INHALT)), ziel))
        self.assertEqual(antwort["ziel"], ziel)
        self.assertEqual((self.baum / "src" / "tief" / "daten.bin").read_bytes(), INHALT[3][1])


class Doku(unittest.TestCase):
    def lesen(self, name):
        return (PLATTFORMEN / name).read_text(encoding="utf-8")

    def test_s7_schnittstellen_und_docstring(self):
        """k3, k7: SCHNITTSTELLEN (aussen_uebernehmen) nennt die Wurzel und begründet die eine kanonische Form; ebenso der Docstring von `_ziel_teile`."""
        schnitt = self.lesen("SCHNITTSTELLEN.md")
        anfang = schnitt.index("## O189 ")
        abschnitt = schnitt[anfang:schnitt.index("\n## ", anfang)]
        for teil in ("aussen_uebernehmen", "auspacken", "werkstatt/<story>/<produkt>", "ordner", "ziel_ungueltig", "ersatz", "kanonische Form"):
            self.assertIn(teil, abschnitt)
        for teil in ("ordner", "kanonische Form", "ziel_ungueltig"):
            self.assertIn(teil, aussen._ziel_teile.__doc__)


if __name__ == "__main__":
    unittest.main()
