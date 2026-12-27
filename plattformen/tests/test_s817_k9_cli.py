"""S-817 (F-226 k1): `./firma k9 schalten <Schalter> an|aus --grund … --mensch gruender` und `./firma k9 liste`.
Schalten bucht einen Nachweis und geht nur im eigenen Terminal; jeder andere Weg (Architekt, Lauf) wird verweigert; die Liste zeigt alle K9_SCHALTER."""
import contextlib
import contextvars
import io
import json
import os
from contextlib import contextmanager
from unittest import mock

from hilfe import FirmaTest

import backlog
import cli
import handlung_weg
import kern

GRUND = "Entscheidung des Gründers, S-817"


def befehl(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in eigener Kopie des Kontexts. Liefert (Exit, Ausgabe)."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        code = contextvars.copy_context().run(cli.main, list(argumente))
    return code, ausgabe.getvalue()


class K9Cli(FirmaTest):
    @contextmanager
    def sitzung(self):
        """Die Session des Architekten: Claude Code außerhalb der Firma."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def liste(self):
        with self.als(None):
            code, text = befehl("k9", "liste")
        self.assertEqual(code, 0, text)
        return json.loads(text)["schalter"]

    def test_handlung_ist_nur_gruender_terminal(self):
        self.assertIn("k9.schalten", handlung_weg.CLI_NUR_GRUENDER)
        self.assertIn("k9.liste", cli.LESEND)

    def test_schalten_bucht_einen_nachweis(self):
        for schalter in backlog.K9_SCHALTER:
            with self.subTest(schalter=schalter), self.als(None):
                code, text = befehl("k9", "schalten", schalter, "an", "--grund", GRUND, "--mensch", "gruender")
                self.assertEqual(code, 0, text)
                self.assertTrue(backlog.schalter_an(schalter))
                eintrag = self.letzter(f"{schalter}.einschalten")
                self.assertEqual((eintrag["agent"], eintrag["daten"]["schalter"], eintrag["daten"]["stand"]), ("mensch:gruender", schalter, "an"))
                code, text = befehl("k9", "schalten", schalter, "aus", "--grund", "Befund", "--mensch", "gruender")
                self.assertEqual(code, 0, text)
                self.assertFalse(backlog.schalter_an(schalter))
                self.assertIsNotNone(self.letzter(f"{schalter}.ausschalten"))

    def test_anderer_weg_wird_verweigert(self):
        with self.sitzung():
            code, text = befehl("k9", "schalten", backlog.BESETZEN_SCHALTER, "an", "--grund", GRUND, "--als", "architekt", "--chat-klausel", "Schalte das ein.",
                                "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-817")
            self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertFalse(backlog.schalter_an(backlog.BESETZEN_SCHALTER))
        with self.als("o1-po"):
            code, text = befehl("k9", "schalten", backlog.BESETZEN_SCHALTER, "an", "--grund", GRUND, "--mensch", "gruender")
            self.assertTrue(text.startswith("REFUSED"), text)
        self.assertFalse(backlog.schalter_an(backlog.BESETZEN_SCHALTER))

    def test_fehler_stand_schalter_grund(self):
        with self.als(None):
            code, text = befehl("k9", "schalten", backlog.BESETZEN_SCHALTER, "--grund", GRUND, "--mensch", "gruender")
            self.assertTrue(text.startswith("REFUSED stand_noetig"), text)
            code, text = befehl("k9", "schalten", "alles", "an", "--grund", GRUND, "--mensch", "gruender")
            self.assertTrue(text.startswith("REFUSED schalter_unbekannt"), text)
            code, text = befehl("k9", "schalten", backlog.BESETZEN_SCHALTER, "an", "--mensch", "gruender")
            self.assertTrue(text.startswith("REFUSED"), text)
        self.assertFalse(backlog.schalter_an(backlog.BESETZEN_SCHALTER))

    def test_liste_ist_vollstaendig_und_zeigt_den_stand(self):
        stand = self.liste()
        self.assertEqual(list(stand), list(backlog.K9_SCHALTER))
        self.assertEqual(set(stand.values()), {"aus"})
        with self.als(None):
            self.assertEqual(befehl("k9", "schalten", backlog.FORTSETZEN_SCHALTER, "an", "--grund", GRUND, "--mensch", "gruender")[0], 0)
        stand = self.liste()
        self.assertEqual(stand[backlog.FORTSETZEN_SCHALTER], "an")
        self.assertEqual(sum(1 for s in stand.values() if s == "an"), 1)
