"""S-1630 k1: je Partnerkennung ein Schalter, ausgeliefert aus; Nachweis je Nachricht und je Vertragsannahme ohne Inhalt; je Weigerung ein Negativtest.
Alle Partner sind erfunden (P-901, P-902)."""
import ast
import contextlib
import importlib
import io
import os
import unittest
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest
from test_handlung_weg import architekt

import cli
import handlung_weg
import kern
import partner_nachweis
import partner_schalter
import planung
import profile

PLATTFORMEN = Path(__file__).resolve().parents[1]
NETZ = {"socket", "ssl", "urllib", "http", "smtplib", "imaplib", "poplib", "ftplib", "subprocess", "requests"}
P, ANDERER = "P-901", "P-902"
SUMME, SUMME_2 = "a" * 64, "0123456789abcdef" * 4
GESENDET, EMPFANGEN = "2026-01-02T10:00:00+00:00", "2026-01-02T10:00:05+00:00"


def befehl(*argumente):
    aus = io.StringIO()
    with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
        try:
            cli.main(["partner", *argumente])
        except SystemExit:
            pass
    return aus.getvalue().strip()


class Partner(FirmaTest):
    def setUp(self):
        super().setUp()
        self.gelaufen = []

    def wege(self, kennung=P):
        return (("partner_annahme_aus", lambda: partner_schalter.annehmen(kennung, b"x", lambda *a: self.gelaufen.append(a))),
                ("partner_ausgabe_aus", lambda: partner_schalter.hinausgeben(kennung, b"x", lambda *a: self.gelaufen.append(a))),
                ("partner_kern_aus", lambda: partner_schalter.kern_starten(kennung, lambda *a: self.gelaufen.append(a))))

    def alles_aus(self, kennung=P):
        for grund, aufruf in self.wege(kennung):
            with self.subTest(grund=grund, kennung=kennung), self.assertRaises(kern.Verweigert) as fehler:
                aufruf()
            self.assertEqual(fehler.exception.grund, grund)
        self.assertEqual(self.gelaufen, [])

    def schalten(self, funktion, kennung=P, grund="Probe"):
        with self.als(None):
            return funktion("gruender", kennung, grund)

    def vertrag(self, kennung=P, summen=(SUMME,), datum="2026-01-02", mensch="gruender"):
        return partner_nachweis.vertrag_mensch(mensch, kennung, list(summen), datum)

    def nachricht(self, **anders):
        werte = {"kennung": P, "richtung": "gesendet", "sha256": SUMME, "gesendet": GESENDET, "empfangen": EMPFANGEN, **anders}
        with self.als(None):
            return partner_nachweis.nachricht(**werte)

    def partnerzeilen(self):
        return [e for e in self.kette() if e["art"].startswith("partner.") and e["ergebnis"] == "DECIDED"]


class Schalter(Partner):
    def test_ausgeliefert_ist_aus(self):
        self.assertFalse(partner_schalter.pfad().exists())
        self.alles_aus()

    def test_fremde_form_heisst_aus(self):
        gut = '{"ein": true, "grund": "g", "mensch": "gruender", "ts": "t", "wechsel": 1}'
        for inhalt in ("", "kein json", "[]", '{"P-901": true}', '{"P-901": {"ein": true}}', '{"P-901": %s}' % gut.replace("true", '"true"'),
                       '{"P-901": %s}' % gut.replace("true", "1"), '{"P-901": %s, "fremd": %s}' % (gut, gut),
                       '{"P-901": %s}' % gut.replace('"wechsel"', '"mehr": 1, "wechsel"')):
            with self.subTest(inhalt):
                partner_schalter.pfad().write_text(inhalt, encoding="utf-8")
                self.alles_aus()
        partner_schalter.pfad().write_text('{"P-901": %s}' % gut, encoding="utf-8")
        self.assertTrue(partner_schalter.offen(P))

    def test_unlesbar_heisst_aus(self):
        partner_schalter.pfad().mkdir()
        self.alles_aus()

    def test_unbekannte_kennung_heisst_aus(self):
        self.ok(self.schalten(partner_schalter.einschalten_mensch))
        for kennung in (ANDERER, "", "P-0", "Beispielname", None, ["P-901"]):
            self.alles_aus(kennung)

    def test_konfiguration_schaltet_nichts(self):
        kern.konfiguration_setzen(partner_schalter={P: {"ein": True}})
        self.alles_aus()

    def test_ein_und_aus_je_kennung(self):
        self.ok(self.schalten(partner_schalter.einschalten_mensch))
        for _, aufruf in self.wege():
            aufruf()
        self.assertEqual(len(self.gelaufen), 3)
        self.gelaufen.clear()
        self.alles_aus(ANDERER)
        self.ok(self.schalten(partner_schalter.ausschalten_mensch, grund="Rückweg geheim"))
        self.alles_aus()
        zeile = self.letzter("partner.ausschalten")
        self.assertEqual((zeile["agent"], zeile["daten"]["kennung"], zeile["daten"]["stand"]), ("mensch:gruender", P, "aus"))
        self.assertNotIn("Rückweg geheim", str(zeile))

    def test_kennung_und_grund_sind_pflicht(self):
        self.nein(self.schalten(partner_schalter.einschalten_mensch, "Beispielname"), "partner_kennung_ungueltig")
        self.nein(self.schalten(partner_schalter.einschalten_mensch, grund=" "), "pflichtfeld_leer:grund")
        self.nein(self.schalten(partner_schalter.einschalten_mensch, grund="x" * (planung.GO_TEXT_MAX + 1)), "text_zu_lang:grund")
        self.assertFalse(partner_schalter.pfad().exists())
        self.assertNotIn("Beispielname", str(self.partnerzeilen()))

    def test_ausschalten_zwischen_kette_und_schreiben_gewinnt(self):
        echt, offen = kern.transaktion, [P]

        @contextlib.contextmanager
        def dazwischen():
            with echt() as db:
                yield db
            if offen and (self.letzter() or {}).get("art") == "partner.einschalten":
                self.ok(partner_schalter.ausschalten_mensch("gruender", offen.pop(), "dazwischen"))

        with self.als(None), mock.patch.object(kern, "transaktion", dazwischen):
            self.nein(partner_schalter.einschalten_mensch("gruender", P, "Probe"), "partner_ueberholt")
        self.assertEqual(offen, [])
        self.alles_aus()


class Wege(Partner):
    """Schalten und Vertragsannahme: nur der Gründer im eigenen Terminal."""

    def aufrufe(self):
        return (lambda m: partner_schalter.einschalten_mensch(m, P, "g"), lambda m: partner_schalter.ausschalten_mensch(m, P, "g"),
                lambda m: self.vertrag(mensch=m))

    def verweigert(self, weg, mensch="gruender"):
        for aufruf in self.aufrufe():
            antwort = self.nein(aufruf(mensch), "nur_gruender_terminal")
            self.assertEqual(antwort["daten"]["weg"], weg, antwort)
        self.assertFalse(partner_schalter.pfad().exists())
        self.assertEqual(self.partnerzeilen(), [])

    def test_agentenlauf(self):
        for agent in ("a1-po", kern.STAB_AGENT, "unternehmensarchitekt"):
            with self.subTest(agent), self.als(agent), mock.patch.dict(os.environ, {"COASE_RUN": "L-1"}):
                self.verweigert("agent")

    def test_lauf_ohne_agent_hat_kein_terminal(self):
        with self.als(None), mock.patch.dict(os.environ, {"COASE_RUN": "L-1"}):
            self.verweigert("kein_terminal")

    def test_weg_des_architekten_auch_mit_dauerauftrag_und_vollmacht(self):
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with self.subTest(art), kern.im_kontext(architekt(art)):
                self.verweigert("architektenweg")

    def test_stab_sitzung(self):
        with self.als(None), mock.patch.dict(os.environ, {"COASE_SITZUNG": "S-1"}):
            self.verweigert("sitzung")

    def test_sparring(self):
        with self.als(None):
            self.verweigert("nur_gruender", mensch="sparring")

    def test_befehl(self):
        with self.als(None):
            self.assertTrue(befehl("einschalten", P, "--grund", "Gründer").startswith("DECIDED"))
        self.assertTrue(partner_schalter.offen(P))
        with self.als(None):
            self.assertTrue(befehl("ausschalten", P, "--grund", "Befund").startswith("DECIDED"))
            self.assertTrue(befehl("vertrag", P, "--sha256", SUMME, "--sha256", SUMME_2, "--datum", "2026-01-02").startswith("DECIDED"))
        self.assertFalse(partner_schalter.offen(P))
        self.assertEqual(self.letzter("partner.vertrag")["daten"]["pruefsummen"], [SUMME, SUMME_2])
        with self.als(kern.STAB_AGENT):
            self.assertTrue(befehl("einschalten", P, "--grund", "g").startswith("REFUSED nur_gruender_terminal"))


class Nachweis(Partner):
    def test_je_nachricht_eine_zeile_ohne_inhalt_auch_bei_aus(self):
        for richtung in partner_nachweis.RICHTUNGEN:
            self.ok(self.nachricht(richtung=richtung, gesendet="2026-01-02T10:00:00"))
        zeilen = self.partnerzeilen()
        self.assertEqual([z["art"] for z in zeilen], ["partner.nachricht"] * 2)
        self.assertEqual(zeilen[1]["daten"], {"kennung": P, "richtung": "empfangen", "sha256": SUMME, "gesendet": GESENDET, "empfangen": EMPFANGEN})

    def test_nachricht_nimmt_nur_feste_formen(self):
        for anders, grund in (({"kennung": "Beispielname"}, "partner_kennung_ungueltig"), ({"richtung": "Freitext"}, "partner_richtung_unbekannt"),
                              ({"sha256": "Freitext"}, "partner_pruefsumme_ungueltig"), ({"sha256": SUMME + "\n"}, "partner_pruefsumme_ungueltig"),
                              ({"gesendet": "Freitext"}, "partner_zeit_ungueltig"), ({"empfangen": ""}, "partner_zeit_ungueltig"),
                              ({"empfangen": None}, "partner_zeit_ungueltig")):
            with self.subTest(anders):
                self.nein(self.nachricht(**anders), grund)
        self.assertEqual(self.partnerzeilen(), [])

    def test_vertrag_mit_pruefsummen_und_datum(self):
        with self.als(None):
            self.ok(self.vertrag(summen=(SUMME, SUMME_2)))
        zeile = self.letzter("partner.vertrag")
        self.assertEqual((zeile["agent"], zeile["daten"]), ("mensch:gruender", {"kennung": P, "pruefsummen": [SUMME, SUMME_2], "datum": "2026-01-02"}))

    def test_vertrag_weigerungen(self):
        for anders, grund in (({"kennung": "Beispielname"}, "partner_kennung_ungueltig"), ({"summen": ()}, "pflichtfeld_leer:sha256"),
                              ({"summen": (SUMME, "Freitext")}, "partner_pruefsumme_ungueltig"), ({"datum": "Freitext"}, "partner_datum_ungueltig"),
                              ({"datum": "20260102"}, "partner_datum_ungueltig"), ({"datum": "2026-02-30"}, "partner_datum_ungueltig")):
            with self.subTest(anders), self.als(None):
                self.nein(self.vertrag(**anders), grund)
        self.assertEqual(self.partnerzeilen(), [])


class Rechte(unittest.TestCase):
    """Kein Werkzeug, keine Zeile von E-16, kein Dauerauftrag, keine Stab-Sitzung, kein Netz."""

    def test_kein_werkzeug_und_keine_zeile(self):
        namen = {f.werkzeug["name"] for p in profile.PLATTFORMEN for f in importlib.import_module(p).WERKZEUGE}
        namen |= {n for liste in profile.werkzeug_positivliste().values() for n in liste}
        self.assertEqual([n for n in namen if "partner_schalt" in n or "partner_nachweis" in n or "partner_vertrag" in n], [])
        for handlung in ("partner.einschalten", "partner.ausschalten", "partner.vertrag"):
            self.assertIn(handlung, handlung_weg.CLI_NUR_GRUENDER)
            self.assertIsNone(handlung_weg.zeile_fuer(handlung))
        for stelle in ("partner_schalter:_schalten", "partner_nachweis:vertrag_mensch"):
            self.assertIsNone(handlung_weg.AUFRUFSTELLEN[stelle])

    def test_kein_netz_und_kein_prozess(self):
        for modul in ("partner_schalter.py", "partner_nachweis.py"):
            baum = ast.parse((PLATTFORMEN / modul).read_text(encoding="utf-8"))
            namen = {a.name.split(".")[0] for k in ast.walk(baum) if isinstance(k, ast.Import) for a in k.names}
            namen |= {k.module.split(".")[0] for k in ast.walk(baum) if isinstance(k, ast.ImportFrom) and k.module}
            self.assertEqual(namen & NETZ, set(), modul)


if __name__ == "__main__":
    unittest.main()
