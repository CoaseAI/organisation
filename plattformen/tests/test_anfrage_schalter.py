"""S-1554: Eingang und Versand haben je einen Schalter, ausgeliefert aus, mit Rückweg; bei Aus wird nichts angenommen oder gesendet (k1).
Die Pflichtreview-Pfade security-org decken die Module der Ticketaufnahme (k2).
Vermerk Runde 5: Neumessung nach einem fremden Wettlauf (ML-9828: test_zuordnung zählte eine leere x.lock im Baum ohne .git); Inhalt der Tests unverändert."""
import ast
import contextlib
import fnmatch
import importlib
import io
import os
import unittest
from pathlib import Path
from unittest import mock

import yaml

from hilfe import FirmaTest
from test_handlung_weg import architekt

import anfrage_schalter
import antwort_tor
import cli
import dauerauftrag
import handlung_weg
import kern
import planung
import profile

PLATTFORMEN = Path(__file__).resolve().parents[1]
REPO = PLATTFORMEN.parent
NETZ = {"socket", "ssl", "urllib", "http", "smtplib", "imaplib", "poplib", "ftplib", "subprocess", "requests"}


def befehl(*argumente):
    aus = io.StringIO()
    with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
        try:
            cli.main(["anfrage", *argumente])
        except SystemExit:
            pass
    return aus.getvalue().strip()


class Anfrage(FirmaTest):
    def setUp(self):
        super().setUp()
        self.angenommen, self.gesendet = [], []

    def herein(self, kanal="email"):
        anfrage_schalter.annehmen(kanal, "Testanfrage", lambda *a: self.angenommen.append(a))

    def hinaus(self):
        antwort_tor.senden("TK-1", lambda *a: self.gesendet.append(a))

    def refused(self, aufruf, grund):
        with self.assertRaises(kern.Verweigert) as fehler:
            aufruf()
        self.assertEqual(fehler.exception.grund, grund)

    def schalten(self, funktion, richtung, grund="Probe"):
        with self.als(None):
            return funktion("gruender", richtung, grund)


class Negativ(Anfrage):
    def test_ausgeliefert_wird_nichts_angenommen(self):
        self.assertFalse(anfrage_schalter.pfad().exists())
        for kanal in anfrage_schalter.KANAELE:
            with self.subTest(kanal):
                self.refused(lambda: self.herein(kanal), "anfrage_eingang_aus")
        self.assertEqual(self.angenommen, [])

    def test_ausgeliefert_wird_nichts_gesendet(self):
        self.refused(self.hinaus, "anfrage_versand_aus")
        self.assertEqual(self.gesendet, [])

    def test_nur_genau_true_ist_an(self):
        for inhalt in ("", "kein json", "[]", '{"eingang": true}', '{"eingang": {"ein": "true"}}', '{"eingang": {"ein": 1}}',
                       '{"eingang": {"ein": true}, "fremd": 1}'):
            with self.subTest(inhalt):
                anfrage_schalter.pfad().write_text(inhalt, encoding="utf-8")
                self.refused(self.herein, "anfrage_eingang_aus")
        self.assertEqual(self.angenommen, [])

    def test_konfiguration_schaltet_nichts(self):
        kern.konfiguration_setzen(anfrage_schalter={"eingang": {"ein": True}}, eingang=True, versand=True)
        self.refused(self.herein, "anfrage_eingang_aus")
        self.refused(self.hinaus, "anfrage_versand_aus")


class Schalter(Anfrage):
    def test_je_richtung_ein_eigener_schalter_mit_rueckweg(self):
        self.ok(self.schalten(anfrage_schalter.einschalten_mensch, "eingang"))
        self.herein()
        self.assertEqual(len(self.angenommen), 1)
        self.refused(self.hinaus, "anfrage_versand_aus")
        self.ok(self.schalten(anfrage_schalter.einschalten_mensch, "versand"))
        self.ok(self.schalten(anfrage_schalter.ausschalten_mensch, "eingang", "Rückweg geheim"))
        self.refused(self.herein, "anfrage_eingang_aus")
        self.assertTrue(anfrage_schalter.offen("versand"))
        self.ok(self.schalten(anfrage_schalter.ausschalten_mensch, "versand"))
        self.refused(self.hinaus, "anfrage_versand_aus")
        self.assertEqual(len(self.angenommen), 1)
        aus = [e for e in self.kette() if e["art"] == "anfrage.ausschalten"][0]
        self.assertEqual((aus["agent"], aus["daten"]["richtung"], aus["daten"]["stand"]), ("mensch:gruender", "eingang", "aus"))
        self.assertNotIn("Rückweg geheim", str(aus))

    def einschalten_mit_ausschalten_dazwischen(self, ein, aus):
        """Schaltet `ein` ein und lässt `aus` genau zwischen der Kettenzeile und dem Schreiben der Datei ausschalten."""
        echt, offen = kern.transaktion, [aus]

        @contextlib.contextmanager
        def dazwischen():
            with echt() as db:
                yield db
            if offen and (self.letzter() or {}).get("art") == "anfrage.einschalten":
                self.ok(anfrage_schalter.ausschalten_mensch("gruender", offen.pop(), "dazwischen"))

        with self.als(None), mock.patch.object(kern, "transaktion", dazwischen):
            antwort = anfrage_schalter.einschalten_mensch("gruender", ein, "Probe")
        self.assertEqual(offen, [])
        return antwort

    def test_ausschalten_zwischen_kette_und_schreiben_gewinnt(self):
        for richtung in anfrage_schalter.RICHTUNGEN:
            with self.subTest(richtung):
                self.nein(self.einschalten_mit_ausschalten_dazwischen(richtung, richtung), "anfrage_ueberholt")
                self.assertFalse(anfrage_schalter.offen(richtung))
                # Die Weigerung steht danach mit eigener Zeile in der Kette; gemeint ist die letzte Zeile eines Wechsels.
                wechsel = [e["art"] for e in self.kette() if e["art"].startswith("anfrage.")]
                self.assertEqual(wechsel[-2:], ["anfrage.einschalten", "anfrage.ausschalten"])

    def test_einschalten_holt_die_andere_richtung_nicht_zurueck(self):
        self.ok(self.schalten(anfrage_schalter.einschalten_mensch, "versand"))
        self.ok(self.einschalten_mit_ausschalten_dazwischen("eingang", "versand"))
        self.assertTrue(anfrage_schalter.offen("eingang"))
        self.assertFalse(anfrage_schalter.offen("versand"))

    def test_auch_eingeschaltet_geht_ohne_freigabe_nichts_hinaus(self):
        self.ok(self.schalten(anfrage_schalter.einschalten_mensch, "versand"))
        with self.als(None):
            self.refused(self.hinaus, "ticket_unbekannt")
        self.assertEqual(self.gesendet, [])

    def test_unbekannter_kanal(self):
        self.ok(self.schalten(anfrage_schalter.einschalten_mensch, "eingang"))
        self.refused(lambda: self.herein("fax"), "anfrage_kanal_unbekannt")
        self.assertEqual(self.angenommen, [])

    def test_richtung_und_grund_sind_pflicht(self):
        self.nein(self.schalten(anfrage_schalter.einschalten_mensch, "beides"), "anfrage_richtung_unbekannt")
        self.nein(self.schalten(anfrage_schalter.einschalten_mensch, "eingang", " "), "pflichtfeld_leer:grund")
        self.nein(self.schalten(anfrage_schalter.einschalten_mensch, "eingang", "x" * (planung.GO_TEXT_MAX + 1)), "text_zu_lang:grund")
        self.assertFalse(anfrage_schalter.pfad().exists())

    def test_kein_agent_und_kein_anderer_weg(self):
        for funktion in (anfrage_schalter.einschalten_mensch, anfrage_schalter.ausschalten_mensch):
            for agent in (kern.STAB_AGENT, "unternehmensarchitekt", "a1-po"):
                with self.subTest(agent=agent), self.als(agent):
                    self.nein(funktion("gruender", "eingang", "g"), "nur_gruender_terminal")
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with self.subTest(art=art), kern.im_kontext(architekt(art)):
                    self.nein(funktion("gruender", "eingang", "g"), "nur_gruender_terminal")
            with self.als(None), mock.patch.dict(os.environ, {"COASE_SITZUNG": "S-1"}):
                self.nein(funktion("gruender", "eingang", "g"), "nur_gruender_terminal")
            with self.als(None):
                self.nein(funktion("sparring", "eingang", "g"), "nur_gruender_terminal")
        self.assertFalse(anfrage_schalter.pfad().exists())

    def test_befehl(self):
        with self.als(None):
            self.assertTrue(befehl("einschalten", "eingang", "--grund", "Gründer").startswith("DECIDED"))
        self.assertTrue(anfrage_schalter.offen("eingang"))
        with self.als(None):
            self.assertTrue(befehl("ausschalten", "eingang", "--grund", "Befund").startswith("DECIDED"))
        self.assertFalse(anfrage_schalter.offen("eingang"))
        with self.als(kern.STAB_AGENT):
            self.assertTrue(befehl("einschalten", "versand", "--grund", "g").startswith("REFUSED nur_gruender_terminal"))


class Rechte(unittest.TestCase):
    """Rechteabgleich: kein Werkzeug, keine Zeile von E-16, kein Dauerauftrag, keine Stab-Sitzung, kein Netz."""

    def test_kein_werkzeug_und_keine_zeile(self):
        namen = {f.werkzeug["name"] for p in profile.PLATTFORMEN for f in importlib.import_module(p).WERKZEUGE}
        namen |= {n for liste in profile.werkzeug_positivliste().values() for n in liste}
        self.assertEqual([n for n in namen if "anfrage_einschalten" in n or "anfrage_ausschalten" in n or "antwort_tor" in n], [])
        for handlung in ("anfrage.einschalten", "anfrage.ausschalten"):
            self.assertIsNone(handlung_weg.zeile_fuer(handlung))
            self.assertIn(handlung, handlung_weg.CLI_NUR_GRUENDER)
            self.assertNotIn(handlung, dauerauftrag.HANDLUNGEN)
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["anfrage_schalter:_schalten"])

    def test_kein_netz_in_den_modulen(self):
        for name in ("anfrage_schalter.py", "antwort_tor.py"):
            baum = ast.parse((PLATTFORMEN / name).read_text(encoding="utf-8"))
            importe = {a.name.split(".")[0] for k in ast.walk(baum) if isinstance(k, ast.Import) for a in k.names}
            importe |= {k.module.split(".")[0] for k in ast.walk(baum) if isinstance(k, ast.ImportFrom)}
            with self.subTest(name):
                self.assertEqual(importe & NETZ, set())


class Pflichtreview(unittest.TestCase):
    def test_pfade_security_org(self):
        daten = yaml.safe_load((REPO / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        pfade = next(r for r in daten["fachreviews"] if r["id"] == "security-org")["pfade"]
        for datei in ("plattformen/anfrage_schalter.py", "plattformen/anfrage_neu.py", "plattformen/antwort_tor.py", "plattformen/tickets.py",
                      "plattformen/handlung_weg.py", "plattformen/zielfilter.py"):
            with self.subTest(datei):
                self.assertTrue(any(fnmatch.fnmatchcase(datei, m) for m in pfade))


if __name__ == "__main__":
    unittest.main()
