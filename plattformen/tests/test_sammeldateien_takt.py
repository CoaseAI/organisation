"""S-1396 (ADR 160, lockert 146): Der Takt arbeitet SCHNITTSTELLEN.md, OFFEN.md und eine entfernte Manifestzeile selbst ein.

`NeunFaelle` baut die neun automatischen Rückgaben der Art hauptzweig vom 23.12. (07:40 bis 11:05 MEZ) nach: je Fall dieselben gemeinsamen Dateien und
dieselbe Art der Änderung (nur eingefügt, Zeile geändert, mitten in der Tabelle eingefügt, entfernt, Code auf beiden Seiten), mit kurzen Ersatzinhalten.
Die Commits (Story-Kopf, Hauptzweig), aus denen die Art abgelesen ist, stehen je Test.

Der Dateiname liegt in test_[k-z]*.py, die Klassen aus `test_einarbeiten_zurueck` werden nur als Modul angesprochen, damit sie hier nicht noch einmal laufen.
"""
import json
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest, schreibe_json
from test_einarbeiten import EinarbeitenTest
from test_prueflauf import GIT_ICH, PRODUKT
import test_einarbeiten_zurueck as sammel

import backlog
import integration
import kern

SCH, OFFEN = "plattformen/SCHNITTSTELLEN.md", "plattformen/OFFEN.md"
LOG, PLOG, KATALOG = "CHANGELOG.md", "plattformen/CHANGELOG.md", "plattformen/TESTKATALOG.md"
MANIFEST = "paket/manifest.txt"
GERUEST, MESSLAUF, DURCHFLUSS = "plattformen/tests/test_messgeruest.py", "plattformen/messlauf.py", "plattformen/tests/test_durchfluss.py"
ALT = "docs/x.md"

DOKU = "# D\n\n## A\n- a\n\n## B\n- b\n\n## C\n- c\n"
LOG_BASIS = "# C\n\n## U\n- alt\n"
KATALOG_BASIS = "# K\n\n## X\n| a |\n\n## Y\n| b |\n"
MANIFEST_BASIS = "# Liste\nplattformen/a.py\nplattformen/tests/test_a.py\ndocs/x.md\n"
CODE = "A = 1\nB = 2\n"

BASIS = {SCH: DOKU, OFFEN: DOKU, LOG: LOG_BASIS, PLOG: LOG_BASIS, KATALOG: KATALOG_BASIS, MANIFEST: MANIFEST_BASIS, GERUEST: CODE, MESSLAUF: CODE,
         DURCHFLUSS: CODE, ALT: "alt\n"}


def unter(text, anker, name):
    """`text` mit der Zeile `name` direkt unter `anker` (nur eingefügt)."""
    assert anker + "\n" in text
    return text.replace(anker + "\n", f"{anker}\n{name}\n", 1)


def manifest(*zeilen, ohne=""):
    return MANIFEST_BASIS.replace(ohne + "\n", "", 1) + "".join(z + "\n" for z in zeilen) if ohne else MANIFEST_BASIS + "".join(z + "\n" for z in zeilen)


def changelogs(name, pfade=(LOG, PLOG)):
    return {p: unter(LOG_BASIS, "## U", f"- {name}") for p in pfade}


class SammeldateienTakt(EinarbeitenTest):
    zugestimmt, lesen = sammel.Sammeldateien.zugestimmt, sammel.Sammeldateien.lesen

    def berichten(self, story, dateien=None, offen=None, agent="a1-autor-1"):
        """Wie in `PrueflaufTest`; ein Inhalt None löscht die Datei."""
        with self.als(agent):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        for name, text in dateien.items():
            if text is None:
                (ordner / name).unlink()
                continue
            (ordner / name).parent.mkdir(parents=True, exist_ok=True)
            (ordner / name).write_text(text, encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", f"Story {story}")
        with self.als(agent):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        return ordner

    def lauf(self, story_dateien, main_dateien, nachweis=True, basis=None):
        """Basis auf main, Story darauf, dann ein Commit auf main; (story, ordner, alt, main, patch)."""
        self.main_weiter(basis or BASIS)
        story = self.story_bereit()
        ordner = self.berichten(story, story_dateien)
        vorher = self.kopf(self.repo)
        main = self.main_weiter(main_dateien)
        return story, ordner, self.kopf(ordner), main, self.zugestimmt([(vorher, main)] if nachweis else [])

    def eingearbeitet(self, story_dateien, main_dateien):
        story, ordner, alt, main, patch = self.lauf(story_dateien, main_dateien)
        with patch:
            self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        self.assertEqual((self.git(ordner, "log", "-1", "--format=%P"), self.git(ordner, "status", "--porcelain")), (f"{alt} {main}", ""))
        return ordner

    def zurueck(self, story_dateien, main_dateien, grund="dateien_ueberlappen", nachweis=True):
        story, ordner, alt, _, patch = self.lauf(story_dateien, main_dateien, nachweis=nachweis)
        with patch:
            self.assertEqual(self.ok(self.schritt(story))["grund"], grund)
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain"), self.zeilen(story)), (alt, "", []))


class NeunFaelle(SammeldateienTakt):
    """k1 (a). Ergebnis: eingearbeitet 1, 4, 6, 7, 9; zurückgegeben 2, 3, 5, 8."""

    def test_fall_1_s1358_eingearbeitet(self):
        """RK-1801, ba16d241 gegen 1f7e1ff4: Changelogs, Manifest, SCHNITTSTELLEN, beide nur eingefügt (an derselben Stelle)."""
        ordner = self.eingearbeitet({**changelogs("s"), MANIFEST: manifest("plattformen/s.py"), SCH: unter(DOKU, "- a", "- s")},
                                    {**changelogs("m"), MANIFEST: manifest("plattformen/m.py"), SCH: unter(DOKU, "- a", "- m")})
        self.assertEqual(self.lesen(ordner, SCH), unter(unter(DOKU, "- a", "- m"), "- a", "- s"))
        self.assertEqual(self.lesen(ordner, MANIFEST), manifest("plattformen/m.py", "plattformen/s.py"))

    def test_fall_2_s1343_zurueckgegeben(self):
        """RK-1820, 080ebef5 gegen 8e82edf5: dazu TESTKATALOG mit einer Einfügung mitten in der Datei; er bleibt beim Anhängen am Ende (S-779)."""
        self.zurueck({**changelogs("s"), MANIFEST: manifest("plattformen/s.py"), SCH: unter(DOKU, "- a", "- s"), OFFEN: unter(DOKU, "- a", "- s"),
                      KATALOG: unter(KATALOG_BASIS, "| a |", "| s |")},
                     {**changelogs("m"), MANIFEST: manifest("plattformen/m.py"), SCH: unter(DOKU, "- c", "- m"), OFFEN: unter(DOKU, "- c", "- m"),
                      KATALOG: KATALOG_BASIS + "| m |\n"})

    def test_fall_3_s1331_zurueckgegeben(self):
        """RK-1829, d9e341a3 gegen 77eec886: test_messgeruest.py auf beiden Seiten."""
        self.zurueck({**changelogs("s"), MANIFEST: manifest("plattformen/s.py"), SCH: DOKU.replace("- a\n", "- a neu\n"), GERUEST: CODE + "S = 1\n"},
                     {**changelogs("m"), MANIFEST: manifest("plattformen/m.py"), SCH: unter(DOKU, "- c", "- m"), GERUEST: CODE + "M = 1\n"})

    def test_fall_4_s1214_eingearbeitet(self):
        """RK-1830, 28284d0b gegen 77eec886: eine Manifestzeile entfernt, die Datei gelöscht."""
        ordner = self.eingearbeitet({MANIFEST: manifest(ohne=ALT), ALT: None}, {MANIFEST: manifest("plattformen/m.py")})
        self.assertEqual(self.lesen(ordner, MANIFEST), manifest("plattformen/m.py", ohne=ALT))
        self.assertFalse((ordner / ALT).exists())

    def test_fall_5_s1312_zurueckgegeben(self):
        """RK-1831, c4158c3a gegen 77eec886: messlauf.py und test_durchfluss.py auf beiden Seiten."""
        self.zurueck({LOG: unter(LOG_BASIS, "## U", "- s"), MANIFEST: manifest("plattformen/s.py"), SCH: unter(DOKU, "- a", "- s"),
                      MESSLAUF: CODE.replace("A = 1", "A = 3"), DURCHFLUSS: CODE + "S = 1\n"},
                     {LOG: unter(LOG_BASIS, "## U", "- m"), MANIFEST: manifest("plattformen/m.py"), SCH: unter(DOKU, "- c", "- m"),
                      MESSLAUF: CODE.replace("B = 2", "B = 4"), DURCHFLUSS: CODE + "M = 1\n"})

    def test_fall_6_s1294_eingearbeitet(self):
        """RK-1832, 3228a3dc gegen ced151da: Manifest, OFFEN und SCHNITTSTELLEN; die Story ändert Zeilen, git meldet keinen Konflikt."""
        ordner = self.eingearbeitet({MANIFEST: manifest("plattformen/s.py"), OFFEN: DOKU.replace("- a\n", "- a neu\n"), SCH: DOKU.replace("- b\n", "- b neu\n")},
                                    {MANIFEST: manifest("plattformen/m.py"), OFFEN: unter(DOKU, "- c", "- m"), SCH: unter(DOKU, "## C", "- m")})
        self.assertEqual(self.lesen(ordner, OFFEN), unter(DOKU.replace("- a\n", "- a neu\n"), "- c", "- m"))
        self.assertEqual(self.lesen(ordner, SCH), unter(DOKU.replace("- b\n", "- b neu\n"), "## C", "- m"))

    def test_fall_7_s1214_eingearbeitet(self):
        """RK-1833, 57e4015c gegen ced151da: wie Fall 4 mit zwei neuen Zeilen des Hauptzweigs."""
        ordner = self.eingearbeitet({MANIFEST: manifest(ohne=ALT), ALT: None}, {MANIFEST: manifest("plattformen/m.py", "plattformen/n.py")})
        self.assertEqual(self.lesen(ordner, MANIFEST), manifest("plattformen/m.py", "plattformen/n.py", ohne=ALT))

    def test_fall_8_s1331_zurueckgegeben(self):
        """RK-1834, 3aeb4c26 gegen ced151da: der Hauptzweig fügt mitten in TESTKATALOG ein."""
        self.zurueck({**changelogs("s"), MANIFEST: manifest("plattformen/s.py"), SCH: DOKU.replace("- a\n", "- a neu\n"),
                      KATALOG: KATALOG_BASIS + "| s |\n"},
                     {**changelogs("m"), MANIFEST: manifest("plattformen/m.py"), SCH: unter(DOKU, "- c", "- m"), KATALOG: unter(KATALOG_BASIS, "| a |", "| m |")})

    def test_fall_9_s1312_eingearbeitet(self):
        """RK-1836, ed664e70 gegen ced151da: Changelog, Manifest und SCHNITTSTELLEN (die Story ändert dort eine Zeile), kein Konflikt."""
        ordner = self.eingearbeitet({LOG: unter(LOG_BASIS, "## U", "- s"), MANIFEST: manifest("operator/werkzeuge/k11-widerruf.d/S-1.yaml"),
                                     SCH: DOKU.replace("- a\n", "- a neu\n")},
                                    {LOG: unter(LOG_BASIS, "## U", "- m"), MANIFEST: manifest("plattformen/m.py"), SCH: unter(DOKU, "- c", "- m")})
        self.assertEqual(self.lesen(ordner, SCH), unter(DOKU.replace("- a\n", "- a neu\n"), "- c", "- m"))


class Grenzen(SammeldateienTakt):
    """k1 (b) bis (d)."""

    def test_b_konflikt_mit_geaenderter_zeile_geht_zurueck(self):
        self.zurueck({SCH: DOKU.replace("- a\n", "- story\n")}, {SCH: DOKU.replace("- a\n", "- main\n")})

    def test_b_konflikt_geaenderte_gegen_eingefuegte_zeile_in_offen_geht_zurueck(self):
        self.zurueck({OFFEN: DOKU.replace("- a\n", "- story\n")}, {OFFEN: unter(DOKU, "- a", "- main")})

    def test_c_entfernte_zeile_ohne_geloeschte_datei_geht_zurueck(self):
        self.zurueck({MANIFEST: manifest(ohne=ALT)}, {MANIFEST: manifest("plattformen/m.py")})

    def test_c_hauptzweig_aendert_die_datei_geht_zurueck(self):
        self.zurueck({MANIFEST: manifest(ohne=ALT), ALT: None}, {MANIFEST: manifest("plattformen/m.py"), ALT: "neu\n"})

    def test_c_hauptzweig_aendert_die_zeile_geht_zurueck(self):
        self.zurueck({MANIFEST: manifest(ohne=ALT), ALT: None}, {MANIFEST: MANIFEST_BASIS.replace(ALT, "docs/y.md")})

    def test_d_ohne_nachweis_geht_alles_zurueck(self):
        self.zurueck({SCH: unter(DOKU, "- a", "- s")}, {SCH: unter(DOKU, "- c", "- m")}, nachweis=False)

    def test_d_entfernte_zeile_ohne_nachweis_geht_zurueck(self):
        self.zurueck({MANIFEST: manifest(ohne=ALT), ALT: None}, {MANIFEST: manifest("plattformen/m.py")}, nachweis=False)

    def test_d_gemeinsame_codedatei_geht_zurueck(self):
        self.zurueck({SCH: unter(DOKU, "- a", "- s"), MESSLAUF: CODE.replace("A = 1", "A = 3")},
                     {SCH: unter(DOKU, "- c", "- m"), MESSLAUF: CODE.replace("B = 2", "B = 4")})

    def test_d_sperrliste_bleibt(self):
        self.zurueck({SCH: unter(DOKU, "- a", "- s")}, {SCH: unter(DOKU, "- c", "- m"), "model/platforms.yaml": "a: 2\n"}, grund="sperrliste")

    def test_d_eingeschmuggelte_zeile_ist_merge_baum_falsch(self):
        story, ordner, alt, _, patch = self.lauf({SCH: unter(DOKU, "- a", "- s")}, {SCH: unter(DOKU, "- a", "- m")})
        echt = integration.einarbeitbar

        def geschmuggelt(baum, haupt=None):
            ergebnis = echt(baum, haupt)
            blob = integration._blob_schreiben(ordner, (DOKU + "- fremd\n").encode())
            return {**ergebnis, "baum": integration._baum_mit(ordner, ergebnis["baum"], {SCH: ("100644", blob)})}
        with patch, mock.patch.object(integration, "einarbeitbar", side_effect=geschmuggelt):
            self.assertEqual(self.ok(self.schritt(story))["grund"], "merge_baum_falsch")
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain")), (alt, ""))

    def test_d_schlussmessung_am_merge_commit_wird_angefordert(self):
        self.main_weiter(BASIS)
        story = self.story_bereit()
        ordner = self.berichten(story, {SCH: unter(DOKU, "- a", "- s")})
        self.bis_aussen(story)
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"]["produkt_pruefungen"] = [*(m["platforms"].get("produkt_pruefungen") or []),
                                                {"produkt": PRODUKT, "pruefungen": [], "vor_zustimmung": ["unittest"], "quelle": "Test"}]
        schreibe_json(kern.modell_pfad(), m)
        vorher = self.kopf(self.repo)
        main = self.main_weiter({SCH: unter(DOKU, "- c", "- m")})
        with self.zugestimmt([(vorher, main)]):
            self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        with kern.lesen() as db:
            laeufe = [tuple(z) for z in db.execute("SELECT pruefung, commit_hash, zustand FROM messlaeufe WHERE story = ?", (story,))]
        self.assertEqual(laeufe, [("unittest", self.kopf(ordner), "angefordert")])


SR = "oeffentlich/ersatz/docs/switches-and-rights.md"
SR_BASIS = ("# S\n\n<!-- switches: k9 -->\n| Switch | Shipped |\n|---|---|\n| `a` | off |\n| `b` | off |\n| `c` | off |\n\n"
            "Text.\n\n<!-- switches: k6 -->\n| Switch | Shipped |\n|---|---|\n| `x` | off |\n")


class Schalterdoku(SammeldateienTakt):
    """S-1672: Die Schalter- und Rechte-Doku rechnet der Takt nur als Dreiwegemerge ohne Konflikt und mit eindeutigen Tabellenzeilen."""

    def fall(self, story, main, nachweis=True):
        return self.lauf({SR: story}, {SR: main}, nachweis=nachweis, basis={**BASIS, SR: SR_BASIS})

    def bleibt_beim_t_ut(self, story, main, nachweis=True):
        nummer, ordner, alt, _, patch = self.fall(story, main, nachweis=nachweis)
        with patch:
            self.assertEqual(self.ok(self.schritt(nummer))["grund"], "dateien_ueberlappen")
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain"), self.zeilen(nummer)), (alt, "", []))

    def gerechnet(self, story, main, soll):
        nummer, ordner, alt, haupt, patch = self.fall(story, main)
        with patch:
            self.assertEqual(self.ok(self.schritt(nummer))["status"], "eingearbeitet")
        self.assertEqual((self.git(ordner, "log", "-1", "--format=%P"), self.git(ordner, "status", "--porcelain")), (f"{alt} {haupt}", ""))
        self.assertEqual((ordner / SR).read_bytes(), soll.encode())

    def test_zeilen_in_verschiedenen_tabellen(self):
        story, main = unter(SR_BASIS, "| `a` | off |", "| `s` | off |"), SR_BASIS + "| `m` | off |\n"
        self.gerechnet(story, main, story + "| `m` | off |\n")

    def test_geaenderte_zeile_gegen_neue_zeile_an_anderer_stelle(self):
        story = SR_BASIS.replace("| `a` | off |", "| `a` | on |")
        self.gerechnet(story, SR_BASIS + "| `m` | off |\n", story + "| `m` | off |\n")

    def test_dieselbe_zeile_geaendert_geht_zurueck(self):
        self.bleibt_beim_t_ut(SR_BASIS.replace("| `a` | off |", "| `a` | on |"), SR_BASIS.replace("| `a` | off |", "| `a` | maybe |"))

    def test_zwei_neue_zeilen_an_derselben_stelle_gehen_zurueck(self):
        """Die Einfüge-Regel der anderen Sammeldateien gilt hier nicht: Die Reihenfolge wäre offen."""
        self.bleibt_beim_t_ut(unter(SR_BASIS, "| `a` | off |", "| `s` | off |"), unter(SR_BASIS, "| `a` | off |", "| `m` | off |"))

    def test_derselbe_schalter_an_zwei_stellen_geht_zurueck(self):
        self.bleibt_beim_t_ut(unter(SR_BASIS, "| `a` | off |", "| `neu` | off |"), unter(SR_BASIS, "| `c` | off |", "| `neu` | on |"))

    def test_ohne_nachweis_geht_zurueck(self):
        self.bleibt_beim_t_ut(unter(SR_BASIS, "| `a` | off |", "| `s` | off |"), SR_BASIS + "| `m` | off |\n", nachweis=False)


class TabellenOhneGit(FirmaTest):
    def test_rechtetabelle_darf_kennungen_wiederholen_aber_keine_zeile(self):
        kopf = "<!-- rights -->\n| Row | Binding |\n|---|---|\n| `E16-07` | terminal |\n"
        self.assertTrue(integration._eindeutig(SR, (kopf + "| `E16-07` | architect |\n").encode()))
        self.assertFalse(integration._eindeutig(SR, (kopf + "| `E16-07` | terminal |\n").encode()))

    def test_doppelte_marke(self):
        self.assertFalse(integration._eindeutig(SR, b"<!-- limits -->\n| a |\n\n<!-- limits -->\n| b |\n"))

    def test_die_echte_doku_ist_eindeutig(self):
        """Sonst rechnete der Takt sie nie. Im Paket liegt sie unter docs/."""
        wurzel = Path(__file__).resolve().parents[2]
        doku = wurzel / SR if (wurzel / SR).is_file() else wurzel / "docs" / "switches-and-rights.md"
        self.assertTrue(integration._eindeutig(SR, doku.read_bytes()))


class ManifestOhneGit(FirmaTest):
    def test_entfernen_nur_fuer_geloeschte_dateien(self):
        basis, haupt = MANIFEST_BASIS.encode(), manifest("plattformen/m.py").encode()
        story = manifest("plattformen/s.py", ohne=ALT).encode()
        self.assertEqual(integration._manifest_rechnen(basis, story, haupt, {ALT}), manifest("plattformen/m.py", "plattformen/s.py", ohne=ALT).encode())
        self.assertIsNone(integration._manifest_rechnen(basis, story, haupt))
        self.assertIsNone(integration._manifest_rechnen(basis, story, haupt, {"plattformen/a.py"}), "gelöscht ist eine andere Datei")

    def test_liste_ist_fest(self):
        self.assertEqual(integration.TEXT_DATEIEN, (SCH, OFFEN))
