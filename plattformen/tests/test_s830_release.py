"""S-830 (Release 0.19.20, PL-35): Version gleich CHANGELOG-Kopf, Blueprints gleich Version, Release-Skript sichert vor dem Setzen von rechner=main.

Checked by: S-830:k1."""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SKRIPT = REPO / "umzug" / "release.sh"
VERSION = "0.19.36"
LOCKERND_1462 = "Keine Rechteänderung. Lockernd: Ohne `--gesperrt` entfällt die Suche nach Zugriffen auf eine laufende Firma."
ALT_1462 = "Keine Rechteänderung, keine Prüfung gelockert."
NACH_0_19_33 = ("S-1199", "S-1375", "S-1383", "S-1665")
NEU_0_19_34 = ("S-1354", "S-1495", "S-1500", "S-1501", "S-1630", "S-1640", "S-1643", "S-1644", "S-1645", "S-1646", "S-1647", "S-1648", "S-1655",
               "S-1658", "S-1670", "S-1673", "S-1674", "S-1675", "S-1677", "S-1678", "S-1679", "S-1680", "S-1693", "S-1694", "S-1695", "S-1698",
               "S-1702", "S-1704", "S-1705", "S-1709", "S-1714", "S-1715", "S-1725", "S-1729", "S-1731", "S-1733", "S-1734")
# S-1787: aus der Historie des Hauptzweigs seit org-v0.19.34. Diese stehen genau einmal unter „Inhalt“ …
INHALT_0_19_35 = ("S-1506", "S-1660", "S-1666", "S-1669", "S-1699", "S-1706", "S-1716", "S-1717", "S-1718", "S-1720", "S-1723", "S-1727", "S-1730",
                  "S-1739", "S-1740", "S-1741", "S-1742", "S-1746", "S-1748", "S-1751", "S-1781", "S-1782", "S-1783", "S-1785", "S-1786", "S-1787")
# … und diese nur in den Abschnitten zu Regeln und Rechten.
AUSSERHALB_0_19_35 = ("S-1659", "S-1664", "S-1672", "S-1676", "S-1681", "S-1728", "S-1743", "S-1745", "S-1750")
RECHTE_0_19_35 = ("S-1506", "S-1659", "S-1664", "S-1676", "S-1728", "S-1745")


def _abschnitt(text, version):
    return text.split(f"## org-v{version} ", 1)[1].split("\n## ", 1)[0]


def _eintraege(text, story):
    return [zeile for zeile in text.splitlines() if re.match(rf"- (\*\*)?{story}\b", zeile)]


def _inhaltseintraege(text, story):
    """Einträge zur Story in allen Unterabschnitten „### Inhalt“."""
    bloecke = re.findall(r"(?ms)^### Inhalt[^\n]*\n(.*?)(?=^##|\Z)", text)
    return [zeile for block in bloecke for zeile in _eintraege(block, story)]


def _regelaenderungen(test, neu):
    (strenger,) = [z for z in neu.splitlines() if z.startswith("- **Verschärfend:**")]
    (beides,) = [z for z in neu.splitlines() if z.startswith("- **Lockernd und verschärfend:**")]
    for story in ("S-1648", "S-1495", "S-1500"):
        test.assertIn(story, strenger)
    test.assertNotIn("S-1678", strenger)
    test.assertIn("S-1678 (bei ausgeschalteter Zielphase entfallen", beides)
    test.assertIn("(enger gefasst durch S-1733)", _eintraege(neu, "S-1658")[0])
    test.assertIn("ab dem 08.01.2027, 00:00 UTC", neu)


def _release_0_19_35(test, text):
    """S-1787: jede Story genannt, keine doppelt unter „Inhalt“, Rechte und Schalter gesammelt."""
    neu = _abschnitt(text, "0.19.35")
    for story in INHALT_0_19_35:
        test.assertEqual(len(_inhaltseintraege(neu, story)), 1, story)
    for story in AUSSERHALB_0_19_35:
        test.assertEqual(_inhaltseintraege(neu, story), [], story)
        test.assertRegex(neu, rf"(?m)^- [^:\n]*{story}\b", story)
    for story in INHALT_0_19_35 + AUSSERHALB_0_19_35:
        test.assertEqual(_eintraege(_abschnitt(text, "0.19.34"), story), [], f"{story} steht noch in 0.19.34")
    rechte = neu.split("### Rechteänderungen", 1)[1].split("\n### ", 1)[0]
    for story in RECHTE_0_19_35:
        test.assertRegex(rechte, rf"(?m)^- \*\*RECHTEERWEITERUNG, {story}\b", story)
    (sammlung,) = [z for z in neu.splitlines() if z.startswith("- **Rechteerweiterungen:**")]
    for story in RECHTE_0_19_35:
        test.assertIn(story, sammlung)
    (lockerungen,) = [z for z in neu.splitlines() if z.startswith("- **Lockerungen:**")]
    for story in ("S-1672", "S-1681", "S-1740", "S-1743", "S-1750"):
        test.assertIn(story, lockerungen)
    (schalter,) = [z for z in neu.splitlines() if z.startswith("- **Neue Schalter, alle ausgeliefert aus:**")]
    for name in ("`buendel_schliessen`", "`buendel_uebernehmen_architekt`", "`./firma adhoc ersetzen-einschalten`"):
        test.assertIn(name, schalter)
    test.assertIn("0.19.34-1, -2 und -3 waren Zwischenstände", neu)


# S-1805: aus der Historie des Hauptzweigs seit dem Release-Commit von 0.19.35 (30b902cf), jede genau einmal unter „Inhalt“.
INHALT_0_19_36 = ("S-1696", "S-1697", "S-1754", "S-1755", "S-1758", "S-1770", "S-1784", "S-1788", "S-1789", "S-1805")
VERSIONSDATEIEN = ("model/organisation.yaml", "oeffentlich/ersatz/templates/blueprint-v0.1/prozesse.yaml") + tuple(
    f"templates/{ordner}" for ordner in ("blueprint-v0.1/plattformen.yaml", "blueprint-v0.1/prozesse.yaml", "blueprint-v0.1/regeln.yaml",
                                         "blueprint-v0.1/rollen.yaml", "blueprint-v0.2/einheiten.yaml", "blueprint-v0.2/teams.yaml"))


def _release_0_19_36(test, text):
    """S-1805: jede Story genannt, keine doppelt, S-1696 nicht mehr in 0.19.35, Sammlung im Kopf vollständig."""
    neu = _abschnitt(text, "0.19.36")
    for story in INHALT_0_19_36:
        test.assertEqual(len(_inhaltseintraege(neu, story)), 1, story)
    genannt = re.findall(r"(?m)^- (?:\*\*)?(S-\d+)", "".join(re.findall(r"(?ms)^### Inhalt[^\n]*\n(.*?)(?=^##|\Z)", neu)))
    test.assertEqual(sorted(genannt), sorted(INHALT_0_19_36))
    test.assertEqual(_eintraege(_abschnitt(text, "0.19.35"), "S-1696"), [], "S-1696 steht noch in 0.19.35")
    kopf = neu.split("### Lockerungen, Rechteerweiterungen, neue Schalter und Datenbankschritte", 1)[1].split("\n### ", 1)[0]
    for anfang in ("- **Lockerungen:** eine, S-1697", "- **Rechteerweiterungen:** keine für Agenten", "- **Neue Schalter:** keine.",
                   "- **Datenbankschritte:** keine."):
        test.assertIn(anfang, kopf)


def _versionen(test, texte):
    """S-1805: jede Stelle trägt VERSION, in den Registern und im CHANGELOG-Kopf."""
    for datei in VERSIONSDATEIEN:
        werte = re.findall(r'(?<![A-Za-z0-9_])version: "([^"]*)"', texte[datei])
        test.assertTrue(werte, datei)
        test.assertEqual(set(werte), {VERSION}, datei)
    test.assertEqual(re.findall(r"(?m)^## org-v(\S+) ", texte["CHANGELOG.md"])[0], VERSION)


def _lauf(*argumente):
    umgebung = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PYTHON": sys.executable, "LC_ALL": "C"}
    return subprocess.run(["sh", str(SKRIPT), *argumente], capture_output=True, text=True, env=umgebung, timeout=60)


def _summe(pfad):
    return hashlib.sha256(Path(pfad).read_bytes()).hexdigest()


class VersionUndChangelog(unittest.TestCase):
    # Die Fälle zum internen CHANGELOG.md (pruefe_*) laufen aus internes Dokument.
    def berichtigungen(self, text):
        alt = _abschnitt(text, "0.19.33")
        (schalter,) = _inhaltseintraege(alt, "S-1554")
        self.assertIn("`eingang` und `versand` je Richtung", schalter)
        self.assertNotIn("je Anfragekanal", schalter)
        self.assertIn("hauptzweig_reserviert", _inhaltseintraege(alt, "S-1337")[0])
        for story in ("S-1462", "S-1652"):
            self.assertEqual(len(_inhaltseintraege(text, story)), 1, story)
        self.assertTrue(_inhaltseintraege(alt, "S-1462")[0].endswith(LOCKERND_1462))

    def pruefe_berichtigungen_zu_0_19_33(self):
        text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        self.berichtigungen(text)
        gegenfaelle = (
            ("je Richtung, ausgeliefert aus", "je Anfragekanal, ausgeliefert aus"),
            (" (Wartecode `hauptzweig_reserviert`)", ""),
            (LOCKERND_1462, ALT_1462),
            ("- **S-1694:**", "- **S-1462:** zweiter Eintrag\n- **S-1694:**"),
            ("- **S-1694:**", "- **S-1652:** zweiter Eintrag\n- **S-1694:**"),
        )
        for neu, alt in gegenfaelle:
            with self.subTest(gegenfall=alt):
                self.assertIn(neu, text)
                with self.assertRaises(AssertionError):
                    self.berichtigungen(text.replace(neu, alt, 1))

    def pruefe_abschnitt_0_19_34(self):
        text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        neu, alt = _abschnitt(text, "0.19.34"), _abschnitt(text, "0.19.33")
        for story in NEU_0_19_34 + NACH_0_19_33:
            with self.subTest(story=story):
                self.assertTrue(_eintraege(neu, story), "fehlt in 0.19.34")
                self.assertEqual(_eintraege(alt, story), [], "steht noch in 0.19.33")
        (fortsetzen,) = _eintraege(neu, "S-1375")
        self.assertIn("RECHTEERWEITERUNG.** `FORTSETZEN_MAX` steht auf 2", fortsetzen)
        _regelaenderungen(self, neu)
        gegenfaelle = (
            ("(enger gefasst durch S-1733)", "(auch auf einen eigenen Außenschritt)"),
            ("S-1693 (`anfrage_eingang_aus`), S-1648", "S-1693 (`anfrage_eingang_aus`), S-1678"),
            ("S-1495 und S-1500 (Änderungen", "(Änderungen"),
            ("ab dem 08.01.2027, 00:00 UTC", "nach dem 08.01.2027"),
        )
        for richtig, falsch in gegenfaelle:
            with self.subTest(gegenfall=falsch):
                self.assertIn(richtig, neu)
                with self.assertRaises(AssertionError):
                    _regelaenderungen(self, neu.replace(richtig, falsch, 1))

    def pruefe_abschnitt_0_19_35(self):
        text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        _release_0_19_35(self, text)
        (inhalt,) = _inhaltseintraege(_abschnitt(text, "0.19.35"), "S-1782")
        (recht,) = [z for z in text.splitlines() if z.startswith("- **RECHTEERWEITERUNG, S-1745 ")]
        gegenfaelle = (
            (inhalt + "\n", ""),  # ein Eintrag fehlt
            (inhalt + "\n", f"{inhalt}\n{inhalt}\n"),  # ein Eintrag steht doppelt
            (recht + "\n", ""),
            ("`buendel_uebernehmen_architekt` (S-1745), ", ""),
        )
        for richtig, falsch in gegenfaelle:
            with self.subTest(gegenfall=(richtig[:40], falsch[:40])):
                self.assertIn(richtig, text)
                with self.assertRaises(AssertionError):
                    _release_0_19_35(self, text.replace(richtig, falsch, 1))

    def pruefe_abschnitt_0_19_36(self):
        text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        _release_0_19_36(self, text)
        neu = _abschnitt(text, "0.19.36")
        (inhalt,) = _inhaltseintraege(neu, "S-1758")
        (alt,) = _inhaltseintraege(neu, "S-1696")
        gegenfaelle = (
            (inhalt + "\n", ""),  # ein Eintrag fehlt
            (inhalt + "\n", f"{inhalt}\n{inhalt}\n"),  # ein Eintrag steht doppelt
            ("- **S-1787:** Diese Release-Story.\n", f"- **S-1787:** Diese Release-Story.\n{alt}\n"),  # S-1696 noch in 0.19.35
            ("- **Datenbankschritte:** keine.\n", ""),
        )
        for richtig, falsch in gegenfaelle:
            with self.subTest(gegenfall=(richtig[:40], falsch[:40])):
                self.assertIn(richtig, text)
                with self.assertRaises(AssertionError):
                    _release_0_19_36(self, text.replace(richtig, falsch, 1))

    def pruefe_version_an_allen_stellen(self):
        texte = {datei: (REPO / datei).read_text(encoding="utf-8") for datei in VERSIONSDATEIEN + ("CHANGELOG.md",)}
        _versionen(self, texte)
        for datei, text in texte.items():
            alt = f"## org-v{VERSION} " if datei == "CHANGELOG.md" else f'version: "{VERSION}"'
            with self.subTest(gegenfall=datei):
                with self.assertRaises(AssertionError):
                    _versionen(self, {**texte, datei: text.replace(alt, alt.replace(VERSION, "0.19.35"), 1)})

    def pruefe_version_gleich_changelog_kopf(self):
        org = (REPO / "model" / "organisation.yaml").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'(?m)^version: "([^"]*)"$', org), [VERSION])
        kopf = re.findall(r"(?m)^## org-v(\S+) ", (REPO / "CHANGELOG.md").read_text(encoding="utf-8"))[0]
        self.assertEqual(kopf, VERSION)

    def pruefe_changelog_nennt_jede_abgenommene_story_der_etappe_1(self):
        paket = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        abschnitt = paket.split("## org-v0.19.20", 1)[1].split("\n## ", 1)[0]
        for story in ("S-803", "S-807", "S-811", "S-817", "S-818", "S-822", "S-823", "S-830"):
            with self.subTest(story=story):
                self.assertIn(story, abschnitt)

    def test_blueprints_tragen_die_version(self):
        for ordner in ("blueprint-v0.1", "blueprint-v0.2"):
            for datei in sorted((REPO / "templates" / ordner).glob("*.yaml")):
                text = datei.read_text(encoding="utf-8")
                with self.subTest(datei=str(datei.relative_to(REPO))):
                    self.assertNotIn("0.19.20", text)
                    for wert in re.findall(r'(?<![A-Za-z0-9_])version: "([^"]*)"', text):
                        self.assertEqual(wert, VERSION)


class ReleaseSkript(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.firma = Path(self._temp.name) / "firma"
        (self.firma / "laufzeit").mkdir(parents=True)
        self.konfig = self.firma / "laufzeit" / "konfiguration.json"

    def _konfig_schreiben(self, inhalt, modus=0o640):
        self.konfig.write_text(inhalt, encoding="utf-8")
        os.chmod(self.konfig, modus)

    def _sicherungen(self):
        ordner = self.firma / "sicherung" / "release-konfiguration"
        return sorted(ordner.glob("konfiguration-*.json")) if ordner.is_dir() else []

    def test_sichert_konfiguration_und_setzt_danach_rechner_main(self):
        original = json.dumps({"budget": 5, "schalter": {"a": True}}, indent=2) + "\n"
        self._konfig_schreiben(original)
        vorher = _summe(self.konfig)
        ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main")
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stdout + ergebnis.stderr)
        kopien = self._sicherungen()
        self.assertEqual(len(kopien), 1)
        self.assertEqual(_summe(kopien[0]), vorher, "die Sicherung ist der Stand vor dem Setzen")
        self.assertEqual(kopien[0].read_text(encoding="utf-8"), original)
        neu = json.loads(self.konfig.read_text(encoding="utf-8"))
        self.assertEqual(neu, {"budget": 5, "schalter": {"a": True}, "rechner": "main"})
        self.assertEqual(stat.S_IMODE(self.konfig.stat().st_mode), 0o640)
        self.assertIn(vorher, ergebnis.stdout)
        self.assertEqual([p.name for p in self.konfig.parent.iterdir()], ["konfiguration.json"], "keine temporäre Datei bleibt")

    def test_eigener_sicherungsordner(self):
        self._konfig_schreiben("{}\n")
        ziel = Path(self._temp.name) / "woanders"
        ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main", "--sicherung", str(ziel))
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stdout + ergebnis.stderr)
        self.assertEqual(len(list(ziel.glob("konfiguration-*.json"))), 1)

    def test_negativ_sicherung_scheitert_konfiguration_bleibt(self):
        original = '{"budget": 5}\n'
        self._konfig_schreiben(original)
        blockiert = Path(self._temp.name) / "datei_statt_ordner"
        blockiert.write_text("x", encoding="utf-8")
        ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main", "--sicherung", str(blockiert))
        self.assertEqual(ergebnis.returncode, 1)
        self.assertIn("REFUSED sicherung_nicht_anlegbar", ergebnis.stderr)
        self.assertEqual(self.konfig.read_text(encoding="utf-8"), original, "ohne Sicherung kein Setzen")

    def test_negativ_kaputte_konfiguration(self):
        for inhalt in ("{kaputt", "[1, 2]\n"):
            with self.subTest(inhalt=inhalt):
                self._konfig_schreiben(inhalt)
                ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main")
                self.assertEqual(ergebnis.returncode, 1)
                self.assertIn("REFUSED konfiguration_ungueltig", ergebnis.stderr)
                self.assertEqual(self.konfig.read_text(encoding="utf-8"), inhalt)
                self.assertEqual(self._sicherungen(), [], "nichts gesichert, nichts geändert")

    def test_negativ_konfiguration_fehlt(self):
        ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main")
        self.assertEqual(ergebnis.returncode, 1)
        self.assertIn("REFUSED konfiguration_fehlt", ergebnis.stderr)
        self.assertFalse(self.konfig.exists(), "das Skript legt keine Konfiguration an")

    def test_negativ_rechner_ungueltig_oder_fehlt(self):
        self._konfig_schreiben("{}\n")
        for argumente, grund in ((("--rechner", "ma in"), "rechner_ungueltig"), (("--rechner", "-x"), "rechner_ungueltig"), ((), "rechner_fehlt")):
            with self.subTest(argumente=argumente):
                ergebnis = _lauf("--ziel", str(self.firma), *argumente)
                self.assertEqual(ergebnis.returncode, 1)
                self.assertIn(f"REFUSED {grund}", ergebnis.stderr)
                self.assertEqual(self.konfig.read_text(encoding="utf-8"), "{}\n")

    def test_zweiter_lauf_sichert_wieder_und_bleibt_main(self):
        self._konfig_schreiben("{}\n")
        for _ in range(2):
            ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main")
            self.assertEqual(ergebnis.returncode, 0, ergebnis.stdout + ergebnis.stderr)
        self.assertEqual(json.loads(self.konfig.read_text(encoding="utf-8")), {"rechner": "main"})
        self.assertEqual(len(self._sicherungen()), 2, "jeder Lauf sichert den Stand davor")

    def test_unbekanntes_argument(self):
        ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main", "--anders", "x")
        self.assertEqual(ergebnis.returncode, 1)
        self.assertIn("REFUSED argument_unbekannt", ergebnis.stderr)


if __name__ == "__main__":
    unittest.main()
