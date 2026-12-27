"""RS-62 (OPL-76, L-8209): `./firma lauf --auftrag` aus nur einem Pfad oder Platzhalter wird verweigert, ohne Lauf und ohne Kosten.

k1: `cli.lauf` verweigert vor `launcher.lauf` mit REFUSED auftrag_nur_pfad, wenn nach `_texte_bereinigen` nur Marken (`<pfad>`, `<firma>`, `<entfernt>`),
Pfad-Tokens (`~/`, `/`, `./`, `../`) oder Dateinamen (.md, .txt, .json, .yaml, .yml, .sh) übrig sind. Rückgabe 1, keine neue Zeile in `laeufe` und
`buchungen`, das falsche claude wird nicht aufgerufen.
k2: Gegenprobe. Ein Auftrag mit Text (auch mit Pfad darin) und der kurze Auftrag „x“ starten wie test_cli.py (Lauf.test_erfolg_letzte_zeile_result)."""
import json

from test_cli import CliOhneGit

import cli
import kern

ERSATZ = "Den Auftrag als Text in einfachen Anführungszeichen übergeben: --auftrag 'Text'; ./firma allein in der Zeile, ohne $(…), Pipe oder Umleitung"


class AuftragNurPfad(CliOhneGit):
    def zaehlen(self):
        with kern.lesen() as db:
            return {tabelle: db.execute(f"SELECT COUNT(*) FROM {tabelle}").fetchone()[0] for tabelle in ("laeufe", "buchungen")}

    def result(self, text):
        letzte = text.strip().splitlines()[-1]
        self.assertTrue(letzte.startswith("RESULT "), text)
        return json.loads(letzte[len("RESULT "):])

    def verweigert(self, auftrag):
        vorher = self.zaehlen()
        code, text = self.rufe("lauf", "a1-autor-1", "--auftrag", auftrag)
        self.assertEqual(code, 1, text)
        self.assertIn("REFUSED auftrag_nur_pfad", text)
        self.assertEqual(self.result(text), {"status": "REFUSED", "grund": "auftrag_nur_pfad", "ersatz": ERSATZ})
        self.assertEqual(self.zaehlen(), vorher, "kein Lauf und keine Buchung")
        self.assertEqual(self.claude.aufrufe(), [], "claude wird nicht gestartet")

    def startet(self, auftrag):
        vorher = self.zaehlen()
        code, text = self.rufe("lauf", "a1-autor-1", "--auftrag", auftrag)
        self.assertNotIn("auftrag_nur_pfad", text)
        self.assertEqual(code, 0, text)
        self.assertEqual(self.result(text)["status"], "DECIDED")
        self.assertEqual(len(self.claude.aufrufe()), 1)
        self.assertEqual(self.zaehlen()["laeufe"], vorher["laeufe"] + 1)

    # --- k1 ---------------------------------------------------------------

    def test_rs62_k1_absoluter_pfad_verweigert(self):
        """Ein Pfad unter /Users/ wird zu `<pfad>` bereinigt. Alter Stand: der Lauf startet (Rückgabe 0, claude aufgerufen)."""
        self.verweigert("/Users/jemand/auftrag.md")

    def test_rs62_k1_home_pfad_verweigert(self):
        """`~/a.md` (Token mit `~/`). Alter Stand: der Lauf startet."""
        self.verweigert("~/a.md")

    def test_rs62_k1_dateiname_verweigert(self):
        """Ein Dateiname ohne Pfad mit Endung .md. Alter Stand: der Lauf startet."""
        self.verweigert("auftrag.md")

    def test_rs62_k1_marke_pfad_verweigert(self):
        """Die Marke `<pfad>` selbst. Alter Stand: der Lauf startet."""
        self.verweigert("<pfad>")

    def test_rs62_k1_pfad_mit_leerraum_verweigert(self):
        """` /private/tmp/x ` mit Leerraum ringsum. Alter Stand: der Lauf startet."""
        self.verweigert(" /private/tmp/x ")

    def test_rs62_k1_funktion_erkennt_verweise(self):
        """`_auftrag_nur_verweis` deckt die drei Schritte der Definition ab. Alter Stand: die Funktion fehlt (AttributeError)."""
        for text in ("<pfad>/a/b.md", "<firma>/postfach/x", "<entfernt>", "~/a.md, ./b.txt; ../c.json", "/etc/x", "d.yaml", "e.yml", "f.sh",
                     " <pfad> . "):
            with self.subTest(text=text):
                self.assertTrue(cli._auftrag_nur_verweis(text))
        for text in ("", "   ", "x", "Tu das", "Lies <pfad> und setze ihn um", "auftrag.md bitte umsetzen", "md", "Ziel Z-1"):
            with self.subTest(text=text):
                self.assertFalse(cli._auftrag_nur_verweis(text))

    def test_rs62_k1_leerer_auftrag_wie_bisher(self):
        """Negativtest der Abgrenzung: ein leerer Auftrag bleibt `pflichtfeld_leer:auftrag`, nicht auftrag_nur_pfad. Regressionstest."""
        code, text = self.rufe("lauf", "a1-autor-1")
        self.assertEqual((code, text.splitlines()[0]), (1, "REFUSED pflichtfeld_leer:auftrag"))
        self.assertNotIn("auftrag_nur_pfad", text)

    # --- k2 ---------------------------------------------------------------

    def test_rs62_k2_text_mit_pfad_startet(self):
        """Gegenprobe: Text mit Pfad darin startet. Alter Stand: startet ebenfalls; rot nur, wenn die Prüfung zu weit greift (Regressionstest)."""
        self.startet("Lies /Users/jemand/auftrag.md und setze ihn um")

    def test_rs62_k2_kurzes_wort_startet(self):
        """Gegenprobe: „x“ ist kein Platzhalter und startet (wie 11 CLI-Tests und aufrufe.py:31). Regressionstest."""
        self.startet("x")


if __name__ == "__main__":
    import unittest
    unittest.main()
