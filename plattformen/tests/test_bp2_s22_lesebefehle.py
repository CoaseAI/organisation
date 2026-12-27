"""BP2-S2.2 (S-1254, ADR 130): Das Leseverb `arbeitsbaum_lesen` (`werkstatt.py`) liest git im Arbeitsbaum ohne Shell, ohne Claim und ohne freie Optionen.
Je Weigerung ein Negativtest mit erwartetem Code: befehl_nicht_erlaubt, ref_ungueltig (auch ein Wert mit führendem Minus), pfad_ausserhalb, pfad_verdeckt,
arbeitsbaum_fehlt. Echte temporäre git-Repos wie in `test_werkstatt_schreibrecht`; die Hilfen stehen hier, weil ein Import dieses Moduls es der Suite
org-plattform zuordnen müsste."""
import hashlib
import os
from unittest import mock

from test_prueflauf import PRODUKT, PrueflaufTest

import backlog
import werkstatt


class Lesen(PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.repo = self.produkt()

    def kopf(self, ordner):
        return self.git(ordner, "rev-parse", "HEAD")

    def angelegt(self):
        """Story gezogen, Arbeitsbaum angelegt: (story, fence, ordner)."""
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        return story, fence, ordner

    @staticmethod
    def schreiben(ordner, dateien):
        for name, text in dateien.items():
            pfad = ordner / name
            pfad.parent.mkdir(parents=True, exist_ok=True)
            pfad.write_text(text, encoding="utf-8")

    def committen(self, story, fence, nachricht):
        with self.als("a1-autor-1"):
            return werkstatt.commit_erstellen(story, fence, PRODUKT, nachricht)

    def lesen(self, story, befehl, ref="", pfad="", agent="a1-autor-1", produkt=PRODUKT):
        with self.als(agent):
            return werkstatt.arbeitsbaum_lesen(story, produkt, befehl, ref, pfad)

    def vorbereitet(self):
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {"a.txt": "A\n", "d/b/c.txt": "C\n"})
        self.ok(self.committen(story, fence, "Grundstand"))
        return story, fence, ordner


class Erlaubt(Lesen):
    def test_befehle_lesen_ohne_aenderung(self):
        story, fence, ordner = self.vorbereitet()
        kopf = self.kopf(ordner)
        self.assertEqual(self.ok(self.lesen(story, "rev-parse"))["ausgabe"].strip(), kopf)
        self.assertIn("Grundstand", self.ok(self.lesen(story, "log"))["ausgabe"])
        self.assertIn("a.txt", self.ok(self.lesen(story, "ls-tree"))["ausgabe"])
        self.assertEqual(self.ok(self.lesen(story, "show", kopf, "a.txt"))["ausgabe"], "A\n")
        self.assertIn("a.txt", self.ok(self.lesen(story, "show"))["ausgabe"])
        self.schreiben(ordner, {"a.txt": "A2\n"})
        self.assertIn("+A2", self.ok(self.lesen(story, "diff", pfad="a.txt"))["ausgabe"])
        antwort = self.ok(self.lesen(story, "sha256", pfad="a.txt"))
        self.assertEqual(antwort["ausgabe"], hashlib.sha256(b"A2\n").hexdigest())
        self.assertNotEqual(self.ok(self.lesen(story, "sha256", "HEAD", "a.txt"))["ausgabe"], antwort["ausgabe"], "Arbeitsbaum und HEAD unterscheiden sich")

    def test_pruefrollen_lesen_ohne_claim(self):
        story, fence, ordner = self.vorbereitet()
        self.assertEqual(self.ok(self.lesen(story, "rev-parse", agent="a1-teamcoach"))["ausgabe"].strip(), self.kopf(ordner))

    def test_ausgabe_gekuerzt_wird_genannt(self):
        story, fence, ordner = self.vorbereitet()
        with mock.patch.object(werkstatt, "LESE_MAX", 5):
            antwort = self.ok(self.lesen(story, "log"))
        self.assertTrue(antwort["gekuerzt"])
        self.assertEqual(len(antwort["ausgabe"]), 5)
        self.assertGreater(antwort["zeichen_gesamt"], 5)


class Verweigert(Lesen):
    def test_befehl_nicht_erlaubt(self):
        story, fence, ordner = self.vorbereitet()
        for befehl in ("commit", "checkout", "config", "grep", "--help", "log --all", "blame"):
            self.nein(self.lesen(story, befehl), "befehl_nicht_erlaubt")

    def test_rolle_ohne_lesen(self):
        story, fence, ordner = self.vorbereitet()
        self.nein(self.lesen(story, "log", agent="a1-po"), "rolle_nicht_erlaubt")

    def test_ref_ungueltig_auch_mit_fuehrendem_minus(self):
        story, fence, ordner = self.vorbereitet()
        for ref in ("-1", "--output=x", "-p", "HEAD:.env", "HEAD..main", "kein/zweig", "a b", "$(x)", "HEAD;ls", "x" * 300):
            for befehl in ("log", "show", "diff", "rev-parse", "ls-tree"):
                self.nein(self.lesen(story, befehl, ref), "ref_ungueltig")
        self.nein(self.lesen(story, "sha256", "--x", "a.txt"), "ref_ungueltig")

    def test_pfad_ausserhalb(self):
        story, fence, ordner = self.vorbereitet()
        os.symlink("/", ordner / "aus")
        os.symlink("a.txt", ordner / "innen")
        for pfad in ("/etc/passwd", "../x", "a/../../x", "a\\b", "~/x", "C:/x", "aus/etc/passwd", "innen", ":(top)a.txt", ":!a.txt"):
            for befehl in ("show", "diff", "ls-tree", "log", "sha256"):
                self.nein(self.lesen(story, befehl, pfad=pfad), "pfad_ausserhalb")

    def test_pfad_verdeckt(self):
        story, fence, ordner = self.vorbereitet()
        for pfad in (".git", ".git/config", "a/.git/HEAD", ".env", "a/.env.local", "schluessel.pem", ".ssh/id", "laufzeit/pruefung/anker/x", "laufzeit/detail/x",
                     "sicherung/umzug/x"):
            for befehl in ("show", "diff", "ls-tree", "log", "sha256"):
                self.nein(self.lesen(story, befehl, pfad=pfad), "pfad_verdeckt")
        self.nein(self.lesen(story, "show", "HEAD", ".env"), "pfad_verdeckt")  # show REF:PFAD

    def test_verdecktes_steht_nicht_in_listen(self):
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {".env": "GEHEIM=1\n", "offen.txt": "offen\n"})
        self.ok(self.committen(story, fence, "mit Geheimnis"))
        for befehl in ("show", "diff", "ls-tree", "log"):
            ausgabe = self.ok(self.lesen(story, befehl, "HEAD"))["ausgabe"]
            self.assertNotIn(".env", ausgabe, befehl)
            self.assertNotIn("GEHEIM", ausgabe, befehl)
        self.assertIn("offen.txt", self.ok(self.lesen(story, "ls-tree"))["ausgabe"])

    GEHEIME = (".ssh/id", "d/.aws/credentials", ".ENV", "server.PEM", ".config/gh/hosts.yml", "laufzeit/detail/x")

    def geheimes_geaendert(self):
        """Geheimes und eine offene Datei sind committet und danach geändert: `diff` hat damit Inhalt, den es ausnehmen muss."""
        story, fence, ordner = self.angelegt()
        self.schreiben(ordner, {**{name: "ALT\n" for name in self.GEHEIME}, "offen.txt": "offen\n"})
        self.ok(self.committen(story, fence, "mit Geheimnissen"))
        self.assertEqual(sorted(self.git(ordner, "ls-files", "--", *self.GEHEIME).splitlines()), sorted(self.GEHEIME), "sonst prüft der Test nichts")
        self.schreiben(ordner, {**{name: "GEHEIM\n" for name in self.GEHEIME}, "offen.txt": "sichtbar\n"})
        return story, ordner

    def test_diff_nimmt_geheime_ordner_und_gross_klein_aus(self):
        story, ordner = self.geheimes_geaendert()
        ausgabe = self.ok(self.lesen(story, "diff"))["ausgabe"]
        self.assertIn("+sichtbar", ausgabe)
        self.assertNotIn("GEHEIM", ausgabe)
        for name in self.GEHEIME:
            self.assertNotIn(name, ausgabe)

    def test_listen_eines_alten_stands_ohne_geheimes(self):
        story, ordner = self.geheimes_geaendert()
        for befehl in ("show", "log", "ls-tree"):
            ausgabe = self.ok(self.lesen(story, befehl))["ausgabe"]
            for name in self.GEHEIME:
                self.assertNotIn(name, ausgabe, befehl)

    def test_geheime_pfade_aus_dem_guard_und_gross_klein(self):
        story, ordner = self.geheimes_geaendert()
        for pfad in (".config/gh", ".config/gh/hosts.yml", ".Config/GH/hosts.yml", ".ENV", "server.PEM", "d/.aws/credentials"):
            for befehl in ("show", "diff", "ls-tree", "log", "sha256"):
                self.nein(self.lesen(story, befehl, pfad=pfad), "pfad_verdeckt")

    def test_joker_im_pfad(self):
        story, ordner = self.geheimes_geaendert()
        for pfad in (".ss?/id", "*", "d/.aw[s]/credentials", "**/hosts.yml"):
            for befehl in ("show", "diff", "ls-tree", "log", "sha256"):
                self.nein(self.lesen(story, befehl, pfad=pfad), "pfad_ausserhalb")

    def test_show_eines_ordners_listet_keine_namen(self):
        story, ordner = self.geheimes_geaendert()
        for pfad in ("d", ".config", "laufzeit"):
            self.nein(self.lesen(story, "show", "HEAD", pfad), "pfad_fehlt")

    def test_untermodule_werden_nicht_betreten(self):
        story, fence, ordner = self.vorbereitet()
        for befehl, pfad in (("diff", ""), ("show", ""), ("show", "a.txt"), ("log", "")):
            with mock.patch.object(werkstatt, "_lese_git", wraps=werkstatt._lese_git) as git:
                self.ok(self.lesen(story, befehl, pfad=pfad))
            self.assertIn("--ignore-submodules=all", git.call_args.args, befehl)

    def test_arbeitsbaum_fehlt(self):
        story, fence, ordner = self.vorbereitet()
        self.nein(self.lesen("S-424242", "log"), "arbeitsbaum_fehlt")
        self.nein(self.lesen(story, "log", produkt="gibt-es-nicht"), "arbeitsbaum_fehlt")
        self.nein(self.lesen(story, "log", produkt=""), "arbeitsbaum_fehlt")
        self.nein(self.lesen(story, "log", produkt="../x"), "arbeitsbaum_fehlt")
