"""BP2-S2.1 Folge (S-1256, ADR 134): `einarbeiten_anfordern` mit quelle `buendel:<kopf>`. Je Weigerung ein Negativtest mit erwartetem REFUSED-Code und der Weg,
der geht: immer ein Merge-Commit mit dem Agenten als Autor, nie ein Fast-Forward, der Hauptzweig bewegt sich nie. Echte temporäre git-Repos wie in
`test_werkstatt_schreibrecht`; die Hilfen stehen hier, weil ein Import dieses Moduls es der Suite org-plattform zuordnen müsste."""
from test_prueflauf import GIT_ICH, PRODUKT, PrueflaufTest

import backlog
import einspielen
import kern
import werkstatt

AUTOR = "a1-autor-1"


class BuendelEinarbeiten(PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.repo = self.produkt()
        self.story, self.fence, self.ordner = self.angelegt()
        self.alt = self.kopf(self.ordner)
        self.buendel = self.vorarbeit({"neu.txt": "Vorarbeit\n"})

    def kopf(self, ordner, ref="HEAD"):
        return self.git(ordner, "rev-parse", ref)

    def angelegt(self):
        """Story gezogen, Arbeitsbaum angelegt: (story, fence, ordner)."""
        story = self.story_bereit()
        with self.als(AUTOR):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        return story, fence, ordner

    @staticmethod
    def schreiben(ordner, dateien):
        for name, text in dateien.items():
            (ordner / name).write_text(text, encoding="utf-8")

    def committen(self, story, fence):
        with self.als(AUTOR):
            return werkstatt.commit_erstellen(story, fence, PRODUKT, "Arbeit")

    def einarbeiten(self, story, fence, quelle, agent=AUTOR):
        with self.als(agent):
            return werkstatt.einarbeiten_anfordern(story, fence, PRODUKT, quelle)

    def main_weiter(self, dateien):
        self.schreiben(self.repo, dateien)
        self.git(self.repo, "-c", "core.hooksPath=/dev/null", "add", "-A")
        self.git(self.repo, *GIT_ICH, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "main weiter")
        return self.kopf(self.repo)

    def vorarbeit(self, dateien):
        """Ein Commit auf dem Hauptzweig-Stand, nur noch über `refs/buendel/<kopf>` erreichbar, wie nach `./firma buendel uebernehmen`."""
        main = self.kopf(self.repo, "main")
        kopf = self.main_weiter(dateien)
        self.git(self.repo, "update-ref", werkstatt.BUENDEL_REF + kopf, kopf)
        self.git(self.repo, "-c", "core.hooksPath=/dev/null", "reset", "--quiet", "--hard", main)
        return kopf

    def nennen(self, text, feld="braucht"):
        with kern.transaktion() as db:
            db.execute(f"UPDATE eintraege SET {feld} = ? WHERE id = ?", (text, self.story))

    def holen(self, kopf=None, fence=None, agent=AUTOR):
        return self.einarbeiten(self.story, self.fence if fence is None else fence, "buendel:" + (self.buendel if kopf is None else kopf), agent=agent)

    def unveraendert(self):
        self.assertEqual(self.kopf(self.ordner), self.alt)
        self.assertFalse((self.ordner / "neu.txt").exists())

    def test_geht_als_merge_commit_und_nie_als_vorspulen(self):
        self.nennen(f"refs/buendel/{self.buendel} aus S-1223")
        main = self.kopf(self.repo, "main")
        daten = self.ok(self.holen())
        neu = self.kopf(self.ordner)
        self.assertEqual((daten["ergebnis"], daten["commit"], daten["ref"]), ("eingearbeitet", neu, f"refs/buendel/{self.buendel}"))
        self.assertEqual(self.git(self.ordner, "log", "-1", "--format=%P"), f"{self.alt} {self.buendel}")
        self.assertEqual(self.git(self.ordner, "log", "-1", "--format=%an"), AUTOR)
        self.assertEqual((self.ordner / "neu.txt").read_text(encoding="utf-8"), "Vorarbeit\n")
        self.assertEqual(self.kopf(self.repo, "main"), main, "der Hauptzweig bleibt")
        eintrag = self.letzter("backlog.einarbeiten_anfordern")["daten"]
        self.assertEqual((eintrag["quelle"], eintrag["ziel"], eintrag["commit"]), (f"buendel:{self.buendel}", self.buendel, neu))
        self.assertEqual(self.ok(self.holen())["ergebnis"], "aktuell")

    def test_jedes_genannte_feld_zaehlt(self):
        for feld in werkstatt.BUENDEL_FELDER:
            with self.subTest(feld=feld):
                for alle in werkstatt.BUENDEL_FELDER:
                    self.nennen("keine", alle)
                self.nennen(f"Stand refs/buendel/{self.buendel}.", feld)
                with kern.lesen() as db:
                    zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (self.story,)).fetchone()
                self.assertTrue(werkstatt._buendel_genannt(zeile, self.buendel))

    def test_konflikt_schliesst_mit_commit_erstellen_ab(self):
        self.nennen(f"refs/buendel/{self.buendel}")
        self.schreiben(self.ordner, {"neu.txt": "Story\n"})
        self.alt = self.ok(self.committen(self.story, self.fence))["commit"]
        daten = self.ok(self.holen())
        self.assertEqual((daten["ergebnis"], daten["konflikte"]), ("konflikt", ["neu.txt"]))
        self.schreiben(self.ordner, {"neu.txt": "beides\n"})
        self.assertEqual(self.ok(self.committen(self.story, self.fence))["eltern"], [self.alt, self.buendel])

    def test_buendel_kopf_ungueltig(self):
        for kopf in ("", "abc", self.buendel[:12], self.buendel.upper(), self.buendel + "^", "--all", "../heads/main"):
            with self.subTest(kopf=kopf):
                self.nein(self.holen(kopf=kopf), "buendel_kopf_ungueltig")
        self.unveraendert()

    def test_quelle_ungueltig(self):
        for quelle in ("buendel", f"refs/buendel/{self.buendel}", self.buendel):
            with self.subTest(quelle=quelle):
                self.nein(self.einarbeiten(self.story, self.fence, quelle), "quelle_ungueltig")
        self.unveraendert()

    def test_buendel_nicht_genannt(self):
        for text in ("", "keine", self.buendel, f"refs/buendel/{self.buendel}ab", f"refs/buendel/{self.alt}"):
            with self.subTest(text=text):
                self.nennen(text)
                self.nein(self.holen(), "buendel_nicht_genannt")
        self.unveraendert()

    def test_buendel_nicht_uebernommen(self):
        self.nennen(f"refs/buendel/{self.buendel}")
        self.git(self.repo, "update-ref", "-d", werkstatt.BUENDEL_REF + self.buendel)
        self.nein(self.holen(), "buendel_nicht_uebernommen")
        self.unveraendert()

    def test_buendel_ref_abweichend(self):
        self.nennen(f"refs/buendel/{self.buendel}")
        self.git(self.repo, "update-ref", werkstatt.BUENDEL_REF + self.buendel, self.alt)
        self.nein(self.holen(), "buendel_ref_abweichend")
        self.unveraendert()

    def test_ohne_claim_und_mit_altem_fence(self):
        self.nennen(f"refs/buendel/{self.buendel}")
        self.nein(self.holen(agent="a1-autor-2"), "kein_claim")
        self.nein(self.holen(fence=self.fence + 1), "fence_veraltet")
        self.unveraendert()

    def test_ref_wie_bei_der_uebernahme(self):
        self.assertEqual(werkstatt.BUENDEL_REF, einspielen.BUENDEL_REF)
