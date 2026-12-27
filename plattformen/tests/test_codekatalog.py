"""Grundlage des Codekatalogs (model/codes.yaml): prüfbare Form, eindeutige Kennungen, unbekannter Code wird verweigert. PyYAML nur hier."""
import json
import re
import unittest
from pathlib import Path

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import bus
import kern

try:
    import yaml
except ImportError:
    yaml = None

CODES = PLATTFORMEN_ORDNER.parent / "model" / "codes.yaml"
FORM = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
DECKEN = {"auto", "ask", "decke"}


def _roh():
    return yaml.safe_load(Path(CODES).read_text(encoding="utf-8"))["codes"]


@unittest.skipIf(yaml is None or not CODES.exists(), "PyYAML oder model/codes.yaml fehlt")
class Codekatalog(FirmaTest):
    def test_kennungen_sind_eindeutig_und_wohlgeformt(self):
        kennungen = [e["id"] for e in _roh()]
        self.assertTrue(kennungen)
        self.assertEqual(len(kennungen), len(set(kennungen)))
        for kennung in kennungen:
            with self.subTest(code=kennung):
                if kennung != bus.AUFTRAG:  # S-419: der eine Eigenname eines Verbs ohne Namensraum
                    self.assertRegex(kennung, FORM)

    def test_info_codes_und_auftrag_an_stehen_im_katalog(self):
        """S-419, k1."""
        katalog = {e["id"]: e for e in _roh()}
        for kennung in ("info.broadcast", "info.cc.awareness", "info.forward.fyi", "info.provenance.request", "info.report.periodic",
                        "info.request.clarification", "info.request.opinion", "info.share", "info.share.external", "info.system.notice"):
            self.assertIn(kennung, katalog)
        self.assertEqual(katalog[bus.AUFTRAG]["decke"], "auto")
        self.assertIn("system", katalog[bus.AUFTRAG]["beziehung"])

    def test_unbekannte_codes_und_auftrag_ueber_code_senden_werden_verweigert(self):
        """S-419, k1: Ein Name ist nur gültig, wenn er im Katalog steht (auch unter info.*); auftrag_an geht nicht über code_senden."""
        self.vorgaenge()
        from test_modell_echt import kompilieren
        kern.modell_pfad().write_text(json.dumps(kompilieren(), ensure_ascii=False, default=str), encoding="utf-8")
        self.assertNotIn("erfunden.nicht_im_katalog", {e["id"] for e in _roh()})
        with self.als("a1-spec-autor-1"):
            for erfunden in ("erfunden.nicht_im_katalog", "info.erfunden", "info.request", "auftrag_an_alle", "auftrag.an"):
                self.nein(bus.code_senden("a1-po", erfunden, "V-1"), "code_unbekannt")
            self.nein(bus.code_senden("a1-po", bus.AUFTRAG, "V-1"), "nur_ueber_auftrag_an")
            self.ok(bus.code_senden("a1-po", "info.share", "V-1"))

    def test_jeder_eintrag_hat_decke_beziehung_bedeutung(self):
        for eintrag in _roh():
            with self.subTest(code=eintrag["id"]):
                self.assertIn(eintrag["decke"], DECKEN)
                self.assertTrue(str(eintrag.get("beziehung", "")).strip())
                self.assertTrue(str(eintrag.get("bedeutung", "")).strip())

