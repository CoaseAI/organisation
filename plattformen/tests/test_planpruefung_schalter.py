"""S-486 (Z-38 A-k7; G-24), S-1676 (V1): Der Planprüfer ist ohne gebuchten, bestandenen Probelauf aus; an nur durch eine Entscheidung des Gründers danach."""
import contextlib
import contextvars
import io
import unittest

from hilfe import FirmaTest
from test_handlung_weg import architekt
from test_planpruefer_probelauf import Probe

import cli
import kern
import planpruefung


def befehl(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts. Liefert die Ausgabe."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        contextvars.copy_context().run(cli.main, list(argumente))
    return ausgabe.getvalue()


class Schalter(Probe, FirmaTest):
    def setUp(self):
        super().setUp()
        self.probe_vorbereiten()

    def einschalten(self, grund="Probelauf bestanden", mensch="gruender"):
        with self.als(None):
            return planpruefung.einschalten_mensch(mensch, grund)

    def test_standard_aus(self):
        self.assertFalse(self.an())

    def test_ohne_probelauf_bleibt_er_aus(self):
        self.nein(self.einschalten(), "probelauf_fehlt")
        self.assertFalse(self.an())

    def test_schalter_allein_genuegt_nicht(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO planpruefer_schalter (id, stand, grund, mensch, ts) VALUES ('PS-1', 'an', 'g', 'gruender', ?)", (kern.jetzt_iso(),))
        self.assertFalse(self.an())

    def test_probelauf_allein_schaltet_nicht_ein(self):
        self.durchlauf()
        self.assertFalse(self.an())

    def test_gruender_schaltet_nach_probelauf_ein_und_aus(self):
        self.durchlauf()
        self.ok(self.einschalten())
        self.assertTrue(self.an())
        self.assertNotIn("Probelauf bestanden", str(self.letzter("planpruefer.einschalten")["daten"]))
        with self.als(None):
            self.ok(planpruefung.ausschalten_mensch("gruender", "Befund"))
        self.assertFalse(self.an())

    def test_nur_der_gruender_im_eigenen_terminal(self):
        self.durchlauf()
        self.nein(self.einschalten(mensch="sparring"), "nur_gruender_terminal")
        for aufruf in (planpruefung.einschalten_mensch, planpruefung.ausschalten_mensch):
            with self.als("stabs-agent"):
                self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with kern.im_kontext(architekt(art)):
                    self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")
        self.assertFalse(self.an())

    def test_ohne_grund_verweigert(self):
        self.durchlauf()
        for grund in ("", "  ", None):
            self.nein(self.einschalten(grund=grund), "pflichtfeld_leer:grund")


class Befehl(Schalter):
    """S-486: derselbe Weg über `./firma planpruefer`; die Plattformaufrufe des Probelaufs bleiben Werkzeuge."""

    def einschalten(self, grund="Probelauf bestanden", mensch="gruender"):
        with self.als(None):
            return befehl("planpruefer", "einschalten", "--mensch", mensch, "--grund", grund or "")

    def ok(self, antwort):
        return super().ok(antwort) if isinstance(antwort, dict) else self.assertTrue(antwort.startswith("DECIDED"), antwort)

    def nein(self, antwort, grund=None):
        if isinstance(antwort, dict):
            return super().nein(antwort, grund)
        self.assertTrue(antwort.startswith(f"REFUSED {grund}"), antwort)

    def test_ausschalten_ueber_den_befehl_und_nie_durch_einen_agenten(self):
        self.durchlauf()
        self.ok(self.einschalten())
        self.assertTrue(self.an())
        for agent in ("stabs-agent", "unternehmensarchitekt"):
            with self.als(agent):
                self.nein(befehl("planpruefer", "ausschalten", "--grund", "g"), "nur_gruender_terminal")
        self.assertTrue(self.an())
        with self.als(None):
            self.ok(befehl("planpruefer", "ausschalten", "--grund", "g"))
        self.assertFalse(self.an())

    def test_probelauf_widerrufen_ueber_den_befehl(self):
        probe = self.durchlauf()["probe"]
        self.ok(self.einschalten())
        with self.als(None):
            self.ok(befehl("planpruefer", "probelauf-widerrufen", probe, "--grund", "g"))
        self.assertFalse(self.an())


class Identitaet(FirmaTest):
    """S-485: Nur der Gründer benennt den Planprüfer, `./firma planpruefer benennen` und `widerrufen`."""

    def hat(self, agent):
        with kern.lesen() as db:
            try:
                planpruefung.identitaet_pruefen(db, agent)
            except kern.Verweigert:
                return False
            return True

    def gruender(self, *argumente):
        with self.als(None):
            return befehl("planpruefer", *argumente)

    def weigert(self, grund, text):
        self.assertTrue(text.startswith(f"REFUSED {grund}"), text)

    def test_benennen_und_widerrufen(self):
        self.assertFalse(self.hat("qs-pruefer-1"))
        self.assertTrue(self.gruender("benennen", "qs-pruefer-1").startswith("DECIDED"))
        self.assertTrue(self.hat("qs-pruefer-1"))
        self.assertEqual(self.letzter("planpruefer.benennen")["agent"], "mensch:gruender")
        self.weigert("identitaet_bereits_da", self.gruender("benennen", "qs-pruefer-1"))
        self.assertTrue(self.gruender("widerrufen", "qs-pruefer-1").startswith("DECIDED"))
        self.assertFalse(self.hat("qs-pruefer-1"))
        self.weigert("nur_planpruefer", self.gruender("widerrufen", "qs-pruefer-1"))
        self.weigert("identitaet_widerrufen", self.gruender("benennen", "qs-pruefer-1"))
        self.assertFalse(self.hat("qs-pruefer-1"))

    def test_wer_nicht_benannt_werden_darf(self):
        for agent, grund in (("unternehmensarchitekt", "pruefer_nicht_unabhaengig"), ("stabs-agent", "pruefer_nicht_unabhaengig"), ("niemand", "agent_unbekannt"),
                             ("", "agent_unbekannt")):
            with self.subTest(agent=agent):
                self.weigert(grund, self.gruender("benennen", agent))
                self.assertFalse(self.hat(agent))

    def test_nur_der_gruender_im_eigenen_terminal(self):
        for aufruf in (planpruefung.benennen_mensch, planpruefung.widerrufen_mensch):
            for agent in ("stabs-agent", "unternehmensarchitekt", "qs-pruefer-1"):
                with self.als(agent):
                    self.nein(aufruf("gruender", "qs-pruefer-1"), "nur_gruender_terminal")
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with kern.im_kontext(architekt(art)):
                    self.nein(aufruf("gruender", "qs-pruefer-1"), "nur_gruender_terminal")
            with self.als(None):
                self.nein(aufruf("sparring", "qs-pruefer-1"), "nur_gruender_terminal")
        self.assertFalse(self.hat("qs-pruefer-1"))


if __name__ == "__main__":
    unittest.main()
