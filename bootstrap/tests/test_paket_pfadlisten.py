"""Pfadlisten des Pakets (S-271): Manifest (a) und Verpackungspfade (b) im Repo sind vollständig und ohne verbotene Pfade.
Negativfälle mit künstlichen Listen. Kein Netz, das Repo wird nie verändert."""
import importlib.util
import unittest

import yaml

from bootstrap_hilfe import REPO

_SPEC = importlib.util.spec_from_file_location("pfadlisten_pruefen", REPO / "paket" / "pfadlisten_pruefen.py")
pl = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pl)

ROLLEN = [(r, f"paket/{r}.md") for r in pl.ERFORDERLICHE_ROLLEN]


class PfadlistenImRepo(unittest.TestCase):
    def setUp(self):
        self.manifest = pl.manifest_lesen(REPO / "paket" / "manifest.txt")
        self.verpackung = pl.verpackung_lesen(REPO / "paket" / "verpackungspfade.txt")

    def test_null_befunde(self):
        befunde = pl.pruefen(self.manifest, self.verpackung)
        self.assertEqual({k: v for k, v in befunde.items() if v}, {})

    def test_null_verbotene_pfade_in_b(self):
        self.assertEqual([p for _, p in self.verpackung if p.startswith(pl.VERBOTENE_WURZELN)], [])

    def test_alle_rollen_vorhanden(self):
        self.assertEqual({r for r, _ in self.verpackung} & set(pl.ERFORDERLICHE_ROLLEN), set(pl.ERFORDERLICHE_ROLLEN))

    def test_manifest_enthaelt_jede_datei_der_plattform(self):
        """F-122 M2: Jede Datei unter plattformen/*.py, plattformen/*.md und plattformen/tests/*.py steht im Manifest; die Dateien von VZ ausdrücklich
        (S-1483: im gebauten Paket die, die hinausgehen)."""
        vorhanden = {p.relative_to(REPO).as_posix() for muster in ("plattformen/*.py", "plattformen/*.md", "plattformen/tests/*.py") for p in REPO.glob(muster)}
        self.assertTrue(vorhanden)
        self.assertEqual(sorted(vorhanden - set(self.manifest)), [])
        self.assertTrue(pl.AUSDRUECKLICHE_DATEIEN)
        for pfad in pl.AUSDRUECKLICHE_DATEIEN:
            self.assertIn(pfad, self.manifest)

    def test_manifest_nennt_bestehende_pfade_der_basis(self):
        for pfad in ("plattformen/server.py", "mandates/o1-organisation.md", "model/organisation.yaml", "policies/security-policy.md"):
            self.assertIn(pfad, self.manifest)

    def test_s671_befund_2_playbooks_und_ihre_verweise_im_manifest(self):
        """S-671, Befund 2: Jedes Playbook playbooks/*.md steht im Manifest, ebenso jedes Playbook, auf das model/verantwortung.yaml verweist.
        Sonst zeigt das Register einer Firma aus dem Paket auf eine fehlende Datei (LR28, „Playbook fehlt im Repo“).
        Am Stand vor der Nachbesserung fehlt playbooks/architekt.md, auf das plattformen/eingriff.py verweist."""
        self.assertIn("model/verantwortung.yaml", self.manifest)
        playbooks = {p.relative_to(REPO).as_posix() for p in REPO.glob("playbooks/*.md")}
        self.assertIn("playbooks/architekt.md", playbooks)
        self.assertEqual(sorted(playbooks - set(self.manifest)), [], "Playbook fehlt im Manifest")
        eintraege = yaml.safe_load((REPO / "model" / "verantwortung.yaml").read_text(encoding="utf-8"))["eintraege"]
        verweise = {e["element"]: e["playbook"] for e in eintraege if str(e.get("playbook") or "").strip()}
        self.assertEqual(verweise.get("plattformen/eingriff.py"), "playbooks/architekt.md")
        self.assertEqual(sorted(f"{element}: {pfad}" for element, pfad in verweise.items() if pfad not in self.manifest), [],
                         "Register verweist auf ein Playbook außerhalb des Pakets")


class Negativfaelle(unittest.TestCase):
    def test_verbotener_pfad(self):
        b = ROLLEN + [("x", "plattformen/neu.py")]
        befunde = pl.pruefen([p for _, p in b], b)
        self.assertEqual(befunde["verboten"], ["plattformen/neu.py"])

    def test_pfad_fehlt_im_manifest(self):
        befunde = pl.pruefen([p for _, p in ROLLEN[1:]], ROLLEN)
        self.assertEqual(befunde["nicht_im_manifest"], [ROLLEN[0][1]])

    def test_rolle_fehlt(self):
        b = ROLLEN[1:]
        befunde = pl.pruefen([p for _, p in b], b)
        self.assertEqual(befunde["rolle_fehlt"], [ROLLEN[0][0]])

    def test_doppelt_und_unsicher(self):
        b = ROLLEN + [("x", "paket/a.md"), ("x", "paket/a.md"), ("x", "../aussen.md")]
        befunde = pl.pruefen([p for _, p in b], b)
        self.assertIn("paket/a.md", befunde["doppelt"])
        self.assertEqual(befunde["unsicher"].count("../aussen.md"), 2)


if __name__ == "__main__":
    unittest.main()
