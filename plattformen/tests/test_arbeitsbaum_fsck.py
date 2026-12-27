"""S-655 (Vorgabe „Arbeitsbäume räumen“, Inhalt 3): `integration.objekte_pruefen` hängt nicht an der Zahl der Arbeitsbäume, und die Aussage von N-1 bleibt:
Jedes Objekt wird nachgerechnet. Echte temporäre git-Repos wie in `test_einarbeiten`."""
import os
import subprocess
import sys
import time
import zlib
from unittest import mock

from test_einarbeiten import EinarbeitenTest
from test_prueflauf import GIT_ENV, GIT_ICH, PRODUKT

import integration
import prueflauf
import takt

BAEUME = 150
DATEIEN = 1000  # Einträge je Index; ohne sie wäre ein Index so billig, dass der Test die Abhängigkeit nicht sähe
LAEUFE = 15
GRENZE = 1.5


class Fsck(EinarbeitenTest):
    def setUp(self):
        super().setUp()
        self.main_weiter({f"daten/{n:04d}.txt": f"Datei {n}\n" * 20 for n in range(DATEIEN)})

    def fsck_ohne_koepfe(self):
        """Der Aufruf von vor S-655."""
        return subprocess.run(["git", "-C", str(self.repo), "-c", "core.commitGraph=false", "fsck", "--no-dangling", "--no-progress"], env=GIT_ENV,
                              capture_output=True, stdin=subprocess.DEVNULL)

    def arbeitsbaeume(self, anzahl):
        """`anzahl` Arbeitsbäume mit eigenem Zweig und vollem Index, ohne ausgecheckte Dateien (die liest fsck nicht)."""
        for n in range(anzahl):
            ordner = self.home / "baeume" / str(n)
            self.git(self.repo, "worktree", "add", "--quiet", "--no-checkout", "-b", f"story/W-{n}", str(ordner), "main")
            self.git(ordner, "read-tree", "HEAD")

    def stoppen(self, aufruf):
        start = time.perf_counter()
        ergebnis = aufruf()
        return time.perf_counter() - start, ergebnis

    def test_d_150_arbeitsbaeume_hoechstens_anderthalbfache_laufzeit(self):
        """k1 (d). Beide Messungen am selben Repo mit denselben Refs und Objekten: „ohne“ heißt, `.git/worktrees` liegt für die Dauer des Laufs beiseite.
        Abwechselnd gemessen, je das Minimum aus LAEUFE Läufen, damit wechselnde Last beide gleich trifft."""
        self.arbeitsbaeume(BAEUME)
        eintraege, beiseite = self.repo / ".git" / "worktrees", self.repo / ".git" / "worktrees.beiseite"
        self.assertEqual(len(os.listdir(eintraege)), BAEUME)
        zeiten = {name: [] for name in ("ohne", "mit", "alt_ohne", "alt_mit")}
        for _ in range(LAEUFE):
            for lage in ("ohne", "mit"):
                if lage == "ohne":
                    eintraege.rename(beiseite)
                try:
                    dauer, ursache = self.stoppen(lambda: integration.objekte_pruefen(PRODUKT))
                    self.assertEqual(ursache, "", lage)
                    zeiten[lage].append(dauer)
                    dauer, fertig = self.stoppen(self.fsck_ohne_koepfe)
                    self.assertEqual(fertig.returncode, 0, fertig.stderr)
                    zeiten[f"alt_{lage}"].append(dauer)
                finally:
                    if lage == "ohne":
                        beiseite.rename(eintraege)
        kurz = {name: min(werte) for name, werte in zeiten.items()}
        messung = (f"S-655 (d), {BAEUME} Arbeitsbäume, {DATEIEN} Dateien, Minimum aus {LAEUFE}: objekte_pruefen ohne {kurz['ohne']:.3f} s, mit "
                   f"{kurz['mit']:.3f} s, Faktor {kurz['mit'] / kurz['ohne']:.2f}; fsck ohne Köpfe (Stand vorher) ohne {kurz['alt_ohne']:.3f} s, mit "
                   f"{kurz['alt_mit']:.3f} s, Faktor {kurz['alt_mit'] / kurz['alt_ohne']:.2f}")
        print(messung, file=sys.stderr, flush=True)
        self.assertLessEqual(kurz["mit"], GRENZE * kurz["ohne"], messung)
        self.assertTrue(takt._objekte_echt(PRODUKT))

    def test_kaputter_index_eines_arbeitsbaums_wird_nicht_gelesen(self):
        """Gegenprobe ohne Zeitmessung: Der Aufruf von vorher scheitert an einem kaputten Index eines Arbeitsbaums, `objekte_pruefen` liest ihn nicht."""
        self.arbeitsbaeume(1)
        (self.repo / ".git" / "worktrees" / "0" / "index").write_bytes(b"kein Index")
        self.assertNotEqual(self.fsck_ohne_koepfe().returncode, 0)
        self.assertEqual(integration.objekte_pruefen(PRODUKT), "")

    def lose(self, oid):
        return self.repo / ".git" / "objects" / oid[:2] / oid[2:]

    def blob(self, text):
        fertig = subprocess.run(["git", "-C", str(self.repo), "hash-object", "-w", "--stdin"], input=text, env=GIT_ENV, capture_output=True, text=True)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        return fertig.stdout.strip()

    def test_n1_auch_ein_objekt_ohne_ref_wird_nachgerechnet(self):
        """N-1 bleibt: Ein überschriebenes loses Objekt, das kein Ref erreicht, ist ein Befund."""
        pfad = self.lose(self.blob("ohne Ref\n"))
        self.assertEqual(integration.objekte_pruefen(PRODUKT), "")
        os.chmod(pfad, 0o644)
        pfad.write_bytes(zlib.compress(b"blob 7\0anders\n"))
        self.assertEqual(integration.objekte_pruefen(PRODUKT), "fsck")

    def test_n1_fehlendes_objekt_eines_story_zweigs(self):
        """Ein Blob, den nur der Zweig einer Story erreicht, fehlt: Befund, auch wenn der HEAD des Hauptrepos ihn nicht erreicht."""
        self.git(self.repo, "checkout", "--quiet", "-b", "story/W-fehlt")
        self.main_weiter({"nur-story.txt": "nur im Story-Zweig\n"})
        oid = self.git(self.repo, "rev-parse", "HEAD:nur-story.txt")
        self.git(self.repo, "checkout", "--quiet", "main")
        self.assertEqual(integration.objekte_pruefen(PRODUKT), "")
        self.lose(oid).unlink()
        self.assertEqual(integration.objekte_pruefen(PRODUKT), "fsck")

    def test_n1_ref_auf_fehlendes_objekt_und_kaputter_ref(self):
        """fail-closed: ein Ref auf ein Objekt, das es nicht gibt, und ein Ref mit unlesbarem Inhalt (git übergeht ihn mit einer Warnung)."""
        ref = self.repo / ".git" / "refs" / "heads" / "kaputt"
        for inhalt in ("1" * 40 + "\n", "kein Hash\n"):
            with self.subTest(inhalt=inhalt):
                ref.write_text(inhalt, encoding="utf-8")
                self.assertEqual(integration.objekte_pruefen(PRODUKT), "fsck")
        ref.unlink()
        self.assertEqual(integration.objekte_pruefen(PRODUKT), "")

    def git_antwortet(self, ende, stderr):
        """S-773: Jeder fsck mit `--no-references` endet mit `ende` und `stderr`, jeder andere Aufruf läuft echt. Liefert (Patch, gesehene fsck-Aufrufe)."""
        echt, gesehen = prueflauf._git, []

        def git(ordner, *teile, **rest):
            if "fsck" in teile:
                gesehen.append(teile)
                if "--no-references" in teile:
                    return subprocess.CompletedProcess(teile, ende, "", stderr)
            return echt(ordner, *teile, **rest)

        return mock.patch.object(prueflauf, "_git", git), gesehen

    def test_s773_git_ohne_die_option_prueft_ohne_sie(self):
        """k1 (e): Kennt git `--no-references` nicht, entscheidet derselbe fsck ohne die Option, auch über ein überschriebenes Objekt."""
        pfad = self.lose(self.blob("ohne Ref\n"))
        patch, gesehen = self.git_antwortet(129, "error: unknown option `no-references'\nusage: git fsck [--tags]\n")
        with patch:
            self.assertEqual(integration.objekte_pruefen(PRODUKT), "")
            self.assertEqual(len(gesehen), 2)
            self.assertEqual(gesehen[1], tuple(t for t in gesehen[0] if t != "--no-references"))
            os.chmod(pfad, 0o644)
            pfad.write_bytes(zlib.compress(b"blob 7\0anders\n"))
            self.assertEqual(integration.objekte_pruefen(PRODUKT), "fsck")

    def test_s773_jeder_andere_fehler_bleibt_befund(self):
        """fail-closed: Ende 129 ohne die Option in der Meldung und ein anderes Ende, das sie nennt, führen zu keinem zweiten Aufruf."""
        for ende, stderr in ((129, "usage: git fsck [--tags]\n"), (1, "error: no-references\n")):
            with self.subTest(ende=ende):
                patch, gesehen = self.git_antwortet(ende, stderr)
                with patch:
                    self.assertEqual(integration.objekte_pruefen(PRODUKT), "fsck")
                self.assertEqual(len(gesehen), 1)

    def test_n1_losgeloester_head_ohne_ref(self):
        """Der HEAD des Hauptrepos ist ein Kopf, auch losgelöst und ohne Ref: Fehlt unter ihm ein Blob, ist das ein Befund."""
        self.git(self.repo, "checkout", "--quiet", "--detach")
        (self.repo / "los.txt").write_text("nur unter HEAD\n", encoding="utf-8")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, *GIT_ICH, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "los")
        oid = self.git(self.repo, "rev-parse", "HEAD:los.txt")
        self.assertEqual(integration.objekte_pruefen(PRODUKT), "")
        self.lose(oid).unlink()
        self.assertEqual(integration.objekte_pruefen(PRODUKT), "fsck")
