"""Z-44 P0-4 (S-925): Texte zur Regel „./firma allein in der Zeile“: Ersatztext der CLI, Hinweise des Guards, Auftakte der Profile. Nachweis: Prüflauf org-plattform-pytest@plattformen/tests/test_z44_p0_4_texte.py."""
import unittest

import hilfe  # noqa: F401  (setzt sys.path auf plattformen/)
import cli
import guard
import profile


class Texte(unittest.TestCase):
    def test_auftrag_ersatz(self):
        text = cli.AUFTRAG_ERSATZ
        self.assertNotIn("$(cat", text)
        self.assertIn("einfachen Anführungszeichen", text)
        self.assertIn("--auftrag 'Text'", text)
        self.assertIn("./firma allein in der Zeile", text)

    def test_hinweise_je_regel(self):
        for regel in ("firma_nicht_allein", "schreiben_ohne_claim", "schreiben_ausserhalb_arbeitsbaum", "schreiben_namenssperre"):
            with self.subTest(regel=regel):
                self.assertTrue(guard.HINWEISE.get(regel, "").strip())
        self.assertIn("allein in der Zeile", guard.HINWEISE["firma_nicht_allein"])
        self.assertIn("2>&1", guard.HINWEISE["firma_nicht_allein"])

    def test_stab_auftakt(self):
        text = profile.STAB_AUFTAKT
        for teil in ("allein in der Zeile", "Pipe", "Umleitung", "2>&1", "Semikolon", "&&", "einfachen Anführungszeichen"):
            with self.subTest(teil=teil):
                self.assertIn(teil, text)

    def test_profile_mit_bash_nennen_die_regel(self):
        mit_bash = [n for n, p in profile.PROFILE.items() if p["bash"]]
        self.assertTrue(mit_bash)
        for name in mit_bash:
            with self.subTest(profil=name):
                zeilen = "\n".join(profile._zum_starten(name))
                self.assertIn("allein in der Zeile", zeilen)
                self.assertIn("2>&1", zeilen)
                self.assertIn("einfachen Anführungszeichen", zeilen)


if __name__ == "__main__":
    unittest.main()
