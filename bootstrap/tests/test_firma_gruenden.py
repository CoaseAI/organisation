"""Bootstrap aus dem Paket (S-272): Zählmethoden, Verweigerungen und ein Aufbau in einem leeren Temp-Ordner mit 0 Zugriffen auf einen gesperrten Pfad.
Die Zählung der Zugriffe ist rein lokal; der Aufbau läuft mit `--ohne-venv` (kein Netz, PyYAML des Prüfinterpreters) im Test
`test_aufbau_mit_null_zugriffen`. Kein Zugriff auf die laufende Firma."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from bootstrap_hilfe import REPO

_SPEC = importlib.util.spec_from_file_location("firma_gruenden", REPO / "paket" / "firma_gruenden.py")
fg = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fg)


class Zaehlung(unittest.TestCase):
    def test_protokoll_zaehlt_nur_gesperrte(self):
        e = [{"art": "lesen", "pfad": "/a/firma/x"}, {"art": "lesen", "pfad": "/a/andere/x"}, {"art": "lesen", "pfad": "/a/firma"}]
        self.assertEqual(fg.zaehlen_protokoll(e, ["/a/firma"]), 2)
        self.assertEqual(fg.zaehlen_protokoll(e, ["/a/fir"]), 0)  # Präfix ist kein Unterpfad

    def test_globale_konfig(self):
        e = [{"art": "lesen", "pfad": "/a/firma/laufzeit/konfiguration.json"}, {"art": "lesen", "pfad": "/a/firma/.claude/settings.json"},
             {"art": "lesen", "pfad": "/a/firma/geruest/x"}]
        self.assertEqual(fg.zaehlen_globale_konfig(e, ["/a/firma"]), 2)

    def test_spuren_im_ziel(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "ok.txt").write_text("nichts", encoding="utf-8")
            self.assertEqual(fg.zaehlen_spuren(t, ["/a/firma"]), 0)
            (Path(t) / "spur.txt").write_text("Pfad /a/firma/laufzeit", encoding="utf-8")
            self.assertEqual(fg.zaehlen_spuren(t, ["/a/firma"]), 1)

    def test_dienste_differenz(self):
        with tempfile.TemporaryDirectory() as home:
            agenten = Path(home) / "Library" / "LaunchAgents"
            agenten.mkdir(parents=True)
            vorher = fg.dienste_stand(home)
            (agenten / "neu.plist").write_text("x", encoding="utf-8")
            self.assertIn("launchd:neu.plist", fg.dienste_stand(home) - vorher)

    def test_u9b_neue_user_unit_wird_gezaehlt(self):
        """U9b (Umzug WSL): eine User-Unit und der Verweis, den `systemctl --user enable` anlegt (Annahme, Messung M7), zählen beide."""
        with tempfile.TemporaryDirectory() as home:
            units = Path(home) / ".config" / "systemd" / "user"
            units.mkdir(parents=True)
            vorher = fg.dienste_stand(home)
            (units / "coaseai-takt.service").write_text("[Unit]\n", encoding="utf-8")
            (units / "default.target.wants").mkdir()
            (units / "default.target.wants" / "coaseai-takt.service").symlink_to("../coaseai-takt.service")
            self.assertEqual(fg.dienste_stand(home) - vorher, {"systemd:coaseai-takt.service", "systemd:default.target.wants/coaseai-takt.service"})

    def test_u9b_verweis_auf_ordner_gezaehlt_nicht_betreten(self):
        with tempfile.TemporaryDirectory() as home:
            units = Path(home) / ".config" / "systemd" / "user"
            units.mkdir(parents=True)
            fremd = Path(home) / "fremd"
            fremd.mkdir()
            (fremd / "innen.service").write_text("x", encoding="utf-8")
            (units / "fremd.d").symlink_to(fremd, target_is_directory=True)
            (units / "kaputt.service").symlink_to(Path(home) / "fehlt.service")
            (units / "echt.d").mkdir()
            systemd = {e for e in fg.dienste_stand(home) if e.startswith("systemd:")}
            self.assertEqual(systemd, {"systemd:fremd.d", "systemd:kaputt.service"})
            self.assertFalse(any(e.startswith("systemd:fremd.d/") for e in systemd))
            self.assertNotIn("systemd:echt.d", systemd)

    def test_u9b_ohne_ordner_nur_launchd_und_cron(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertFalse(any(e.startswith("systemd:") for e in fg.dienste_stand(home)))
            (Path(home) / "Library" / "LaunchAgents").mkdir(parents=True)
            (Path(home) / "Library" / "LaunchAgents" / "neu.plist").write_text("x", encoding="utf-8")
            (Path(home) / ".config" / "systemd" / "user").mkdir(parents=True)
            (Path(home) / ".config" / "systemd" / "user" / "a.service").write_text("x", encoding="utf-8")
            stand = fg.dienste_stand(home)
            self.assertIn("launchd:neu.plist", stand)
            self.assertIn("systemd:a.service", stand)


class Verweigerungen(unittest.TestCase):
    def test_ohne_gesperrt_wird_nicht_gesucht(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "spur.txt").write_text("Pfad /a/firma/laufzeit", encoding="utf-8")
            self.assertEqual(fg.zaehlen_spuren(t, []), 0)

    def test_ziel_nicht_leer(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "datei").write_text("x", encoding="utf-8")
            with self.assertRaises(fg.Verweigert) as r:
                fg.gruenden(t, "N", "a@b.invalid", ["/nicht/vorhanden"])
        self.assertEqual(str(r.exception), "ziel_nicht_leer")

    def test_ziel_in_gesperrtem_pfad(self):
        with tempfile.TemporaryDirectory() as t, self.assertRaises(fg.Verweigert) as r:
            fg.gruenden(Path(t) / "z", "N", "a@b.invalid", [t])
        self.assertEqual(str(r.exception), "ziel_oder_paket_in_gesperrtem_pfad")


class Aufbau(unittest.TestCase):
    def test_aufbau_mit_null_zugriffen(self):
        """Vollständiger Aufbau in einem leeren Temp-Ordner (Interpreter mit PyYAML, --ohne-venv): Exit 0 und alle drei Zahlen 0."""
        with tempfile.TemporaryDirectory() as t:
            gesperrt = str(Path(t) / "laufende-firma")  # nicht vorhanden, nur als gesperrter Pfad
            code, zahlen = fg.gruenden(Path(t) / "neu", "Probe", "probe@b.invalid", [gesperrt], ohne_venv=True)
            self.assertEqual((zahlen["zugriffe"], zahlen["dienste"], zahlen["globale_konfig"]), (0, 0, 0))
            self.assertEqual(code, 0)
            self.assertTrue((Path(t) / "neu" / "geruest").is_dir())

    def test_aufbau_ohne_gesperrt_schreibt_die_herkunftsmarke(self):
        """S-1462 (Mangel 2, Schnittstelle S-1461): ohne --gesperrt gelingt die Gründung; laufzeit/gruendung.json nennt quelle und version,
        im liefernden Stand entsteht die Datei nicht."""
        marke = REPO / "laufzeit" / "gruendung.json"
        vorher = marke.exists()
        with tempfile.TemporaryDirectory() as t:
            code, _ = fg.gruenden(Path(t) / "neu", "Probe", "probe@b.invalid", [], ohne_venv=True)
            self.assertEqual(code, 0)
            daten = json.loads((Path(t) / "neu" / "laufzeit" / "gruendung.json").read_text(encoding="utf-8"))
        self.assertEqual(daten, {"quelle": "paket", "version": fg._version(REPO)})
        self.assertTrue(daten["version"])
        self.assertEqual(marke.exists(), vorher)

    def test_aufbau_legt_die_briefe_ohne_rechte_an(self):
        """S-1580: Die gegründete Firma hat beide Briefe, die der Auftakt der Stab-Sitzung liest; ihr Text nennt weder Auftrag noch Dauerwort als erteilt."""
        with tempfile.TemporaryDirectory() as t:
            code, zahlen = fg.gruenden(Path(t) / "neu", "Probe", "probe@b.invalid", [], ohne_venv=True)
            self.assertEqual(code, 0)
            ordner = Path(t).resolve() / "neu" / "postfach" / "von-grundstruktur"
            texte = {p.name: p.read_text(encoding="utf-8") for p in ordner.iterdir()}
            geschrieben = {Path(e["pfad"]).name for e in zahlen["protokoll"] if e["art"] == "schreiben"}
        self.assertEqual(texte, {
            "vereinbarungen-arbeitsweise.md": "# Vereinbarungen zur Arbeitsweise\n\nNoch keine Vereinbarungen, kein stehender Auftrag, kein Dauerwort.\n",
            "architekt-logbuch.md": "# Logbuch des Architekten\n\nNoch keine Einträge.\n"})
        self.assertLessEqual(set(texte), geschrieben)

    def test_briefe_ueberschreiben_nichts(self):
        with tempfile.TemporaryDirectory() as t:
            ordner = Path(t) / "postfach" / "von-grundstruktur"
            ordner.mkdir(parents=True)
            (ordner / "architekt-logbuch.md").write_text("eigener Text\n", encoding="utf-8")
            (ordner / "vereinbarungen-arbeitsweise.md").symlink_to(Path(t) / "fremd.md")
            protokoll = fg.Protokoll()
            fg._briefe_anlegen(t, protokoll)
            self.assertEqual((ordner / "architekt-logbuch.md").read_text(encoding="utf-8"), "eigener Text\n")
            self.assertFalse((Path(t) / "fremd.md").exists())
            self.assertEqual(protokoll.eintraege, [])


class Gegenprobe(unittest.TestCase):
    """Die Messung der Kindprozesse zählt einen echten Zugriff als Treffer und einen Lauf ohne Zugriff als 0."""

    def _gesperrt(self, t):
        g = Path(t) / "gesperrt"
        g.mkdir()
        (g / "inhalt.txt").write_text("x", encoding="utf-8")
        return g

    def test_kind_oeffnet_gesperrten_pfad(self):
        import sys
        with tempfile.TemporaryDirectory() as t:
            g = self._gesperrt(t)
            code, treffer = fg.lauf_mit_audit([sys.executable, "-c", f"open({str(g / 'inhalt.txt')!r}).read()"], [str(g)], t)
            self.assertEqual(code, 0)
            self.assertGreaterEqual(treffer, 1)

    def test_kind_listet_gesperrten_pfad(self):
        import sys
        with tempfile.TemporaryDirectory() as t:
            g = self._gesperrt(t)
            _, treffer = fg.lauf_mit_audit([sys.executable, "-c", f"import os; os.listdir({str(g)!r})"], [str(g)], t)
            self.assertGreaterEqual(treffer, 1)

    def test_enkel_prozess_wird_erfasst(self):
        import sys
        with tempfile.TemporaryDirectory() as t:
            g = self._gesperrt(t)
            innen = f"open({str(g / 'inhalt.txt')!r}).read()"
            aussen = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {innen!r}])"
            _, treffer = fg.lauf_mit_audit([sys.executable, "-c", aussen], [str(g)], t)
            self.assertGreaterEqual(treffer, 1)

    def test_kind_ohne_zugriff_ergibt_null(self):
        import sys
        with tempfile.TemporaryDirectory() as t:
            g = self._gesperrt(t)
            andere = Path(t) / "andere.txt"
            andere.write_text("y", encoding="utf-8")
            code, treffer = fg.lauf_mit_audit([sys.executable, "-c", f"open({str(andere)!r}).read()"], [str(g)], t)
            self.assertEqual((code, treffer), (0, 0))

    def test_aufbau_mit_vorhandenem_gesperrtem_ordner(self):
        """Der gesperrte Pfad ist ein vorhandener Ordner mit Inhalt; der Aufbau berührt ihn nicht."""
        with tempfile.TemporaryDirectory() as t:
            g = self._gesperrt(t)
            code, zahlen = fg.gruenden(Path(t) / "neu", "Probe", "probe@b.invalid", [str(g)], ohne_venv=True)
            self.assertEqual((code, zahlen["zugriffe"], zahlen["kind_zugriffe"]), (0, 0, 0))


class Dokumente(unittest.TestCase):
    def test_anleitung_ohne_verweis_auf_laufende_firma(self):
        text = (REPO / "paket" / "firma-gruenden.md").read_text(encoding="utf-8")
        for verboten in ("Projekte/CoaseAI", "quellrepo", "laufzeit/aussen"):
            self.assertNotIn(verboten, text)
        # Der Bau ersetzt den Namen oben auch hier durch einen Platzhalter; diese Prüfung ohne den ganzen Namen sagt am Paket weiter etwas aus
        self.assertNotRegex(text, r"(?i)coaseai_")
        for noetig in ("firma_gruenden.py", "beispielziel.md", "./firma stab", "coaseai-org-paket-v<Version>.tar.gz", "--mensch gruender"):
            self.assertIn(noetig, text)
        for veraltet in ("<dein Kürzel>", "--mensch <K>", "v0.18.0"):
            self.assertNotIn(veraltet, text)

    def test_beispielziel_hat_muss_kriterien(self):
        text = (REPO / "paket" / "beispielziel.md").read_text(encoding="utf-8")
        self.assertGreaterEqual(text.count("| muss |"), 3)

    def test_messmethode_nennt_drei_zahlen(self):
        text = (REPO / "paket" / "zugriffsprotokoll-und-messmethode.md").read_text(encoding="utf-8")
        for zahl in ("zugriffe", "dienste", "globale_konfig"):
            self.assertIn(zahl, text)


if __name__ == "__main__":
    unittest.main()
