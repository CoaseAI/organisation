"""Probefirma: Fixture ohne Kriterien mit misst Architekt oder Gründer, Stubs ohne eigene Identität, Testclient mit Zählung.
S-450 (SV-22 Rest): Der Testclient hat eine eigene Identität (reservierter Name, eigener ed25519-Schlüssel); eine Verwechslung mit einem Mensch-Konto wird
verweigert. `cryptography` gibt es nur in der Prüfumgebung (E-13); ohne sie ist diese Datei rot, nie übersprungen.

Basisklassen werden über ihr Modul angesprochen, damit pytest sie hier nicht ein zweites Mal sammelt."""
import copy
import os
import unittest
from unittest import mock

import probefirma as pf
import test_arbeitsplatz

import aussen
import kern
import profile


class FixtureTest(unittest.TestCase):
    def test_fixture_hat_keine_menschlichen_messer(self):
        daten = pf.fixture()
        self.assertGreaterEqual(len(pf.alle_kriterien(daten)), 1)
        self.assertEqual(pf.zaehle_menschliche_messer(daten), 0)

    def test_negativ_architekt_zaehlt_eins(self):
        daten = pf.fixture()
        daten["ziel"]["kriterien"][0]["misst"] = "Architekt"
        self.assertEqual(pf.zaehle_menschliche_messer(daten), 1)

    def test_negativ_gruender_zaehlt_eins(self):
        daten = copy.deepcopy(pf.fixture())
        daten["story"]["kriterien"][0]["misst"] = "Gründer"
        self.assertEqual(pf.zaehle_menschliche_messer(daten), 1)

    def test_e1e3_befund_1_beispielziel_k1_bis_k3_mechanisch(self):
        """E1-e3, Befund 1 (Entscheidung 079): Jedes Kriterium des Beispielziels hat Prüfart test und misst Plattform, kein Kriterium braucht ein Urteil am Ziel.
        Die Texte (`messbar`) bleiben wie vor dem Schnitt."""
        kriterien = pf.fixture()["ziel"]["kriterien"]
        self.assertEqual([(k["schluessel"], k["pruefart"], k["misst"]) for k in kriterien],
                         [("k1", "test", "Plattform"), ("k2", "test", "Plattform"), ("k3", "test", "Plattform")])
        self.assertEqual([k["messbar"] for k in kriterien], ["HALLO.md vorhanden", "HALLO.md nennt den Zweck in einem Satz", "Abnahmenotiz liegt vor"])

    # Läuft aus internes Dokument, weil er decisions/ liest.
    def pruefe_s482_befund_1_verweise_nennen_den_eintrag_des_neuschnitts(self):
        """S-482 Nachbesserung, Befund 1 (letzter Satz): Jede Nummer hinter „Entscheidung“ in den Dateien des Neuschnitts nennt genau einen Eintrag in
        `decisions/`, und der gehört zu S-482. Der Neuschnitt steht in Eintrag 079; 078 ist die Ausnahme k11 zu 0.19.0 und hat mit S-482 nichts zu tun."""
        import re
        tests = pf.PLATTFORMEN_ORDNER / "tests"
        eintraege = sorted((pf.PLATTFORMEN_ORDNER.parent / "decisions").glob("*.md"))
        verweise = 0
        for datei in (tests / "probefirma.py", tests / "test_probefirma_bereit.py", tests / "test_probefirma.py"):
            for nummer in re.findall(r"Entscheidung (\d{3})\b", datei.read_text(encoding="utf-8")):
                verweise += 1
                treffer = [e.name for e in eintraege if re.match(rf"\d{{4}}-\d{{2}}-\d{{2}}-{nummer}-", e.name)]
                with self.subTest(datei=datei.name, nummer=nummer):
                    self.assertEqual(len(treffer), 1, f"Entscheidung {nummer}: {treffer}")
                    self.assertIn("-s482-", treffer[0], f"Entscheidung {nummer} gehört nicht zu S-482: {treffer[0]}")
        self.assertGreater(verweise, 0, "kein Verweis gefunden, die Prüfung liefe leer")

    def test_stub_fachreviewer_ohne_eigene_identitaet(self):
        stub = pf.StubFachreviewer()
        self.assertIsNone(stub.identitaet)
        ergebnis = stub.review("PS-1", "security-org")
        self.assertIsNone(ergebnis["akteur"])
        self.assertEqual(ergebnis["ergebnis"], "ok")
        self.assertEqual(len(stub.reviews), 1)


class TestclientTest(unittest.TestCase):
    def test_identitaet_ist_keine_rolle_und_kein_mensch(self):
        self.assertNotIn(pf.TESTCLIENT, pf.MENSCHLICHE_AKTEURE)
        self.assertNotEqual(pf.TESTCLIENT, kern.ARBEITSPLATZ_NAME)
        self.assertFalse(pf.ist_mensch_konto(pf.TESTCLIENT))

    def test_name_ist_reserviert_kein_agent_traegt_ihn(self):
        self.assertIn(pf.TESTCLIENT, kern.RESERVIERTE_NAMEN)
        self.assertTrue(profile.name_reserviert(pf.TESTCLIENT))
        for name in (pf.TESTCLIENT, pf.TESTCLIENT.upper(), f" {pf.TESTCLIENT} "):
            with self.subTest(name=name), mock.patch.dict(os.environ, {"COASE_AGENT": name}):
                self.assertTrue(kern.umgebung_reserviert())
                self.assertEqual(kern.agent_aus_umgebung(), "")

    def test_durchlauf_ohne_menschen_zaehlt_null(self):
        client = pf.Testclient()
        client.handeln("ziehen")
        client.handeln("bericht_abgeben", akteur=pf.TESTCLIENT)
        self.assertEqual([h["akteur"] for h in client.handlungen], [pf.TESTCLIENT] * 2)
        self.assertEqual(client.menschliche_handlungen(), 0)

    def test_negativ_architekt_zaehlt_genau_eins(self):
        """Die Zählung selbst: Eine Zeile des Architekten im Protokoll zählt. `handeln` schreibt eine solche nie, darum steht sie hier von Hand."""
        client = pf.Testclient()
        client.handeln("ziehen")
        client.handlungen.append({"name": "zustimmen", "akteur": "unternehmensarchitekt"})
        self.assertEqual(client.menschliche_handlungen(), 1)

    def test_negativ_mensch_aus_kern_zaehlt_genau_eins(self):
        client = pf.Testclient()
        client.handlungen.append({"name": "freigeben", "akteur": kern.MENSCHEN[0]})
        self.assertEqual(client.menschliche_handlungen(), 1)

    def _verweigert(self, akteur, grund):
        client = pf.Testclient()
        with self.assertRaises(kern.Verweigert) as fehler:
            client.handeln("freigeben", akteur=akteur)
        self.assertEqual(fehler.exception.grund, grund)
        self.assertEqual(client.handlungen, [])

    def test_negativ_verwechslung_mit_mensch_konto_verweigert(self):
        """Der Negativtest des Kriteriums."""
        faelle = [*kern.MENSCHEN, *(f"mensch:{name}" for name in kern.MENSCHEN), "mensch", "mensch:terminal", "GRUENDER", " gruender ", "Mensch:Gruender"]
        for akteur in faelle:
            with self.subTest(akteur=akteur):
                self._verweigert(akteur, "verwechslung_mensch_konto")

    def test_negativ_fremde_identitaet_verweigert(self):
        for akteur in ("unternehmensarchitekt", "o1-po", kern.ARBEITSPLATZ_NAME, "", pf.TESTCLIENT.upper(), f"{pf.TESTCLIENT} "):
            with self.subTest(akteur=akteur):
                self._verweigert(akteur, "identitaet_fremd")

    def test_jede_instanz_hat_ihren_eigenen_schluessel(self):
        client, anderer = pf.Testclient(), pf.Testclient()
        self.assertRegex(client.oeffentlich, f"^{aussen.ARBEITSPLATZ_SCHLUESSEL.pattern}$")
        self.assertEqual(client.oeffentlich, client.oeffentlich)
        self.assertNotEqual(client.oeffentlich, anderer.oeffentlich)

    def test_signatur_bindet_schritt_und_summe_an_den_eigenen_schluessel(self):
        client, summe = pf.Testclient(), "a" * 64
        oeffentlich, signatur = bytes.fromhex(client.oeffentlich), bytes.fromhex(client.signiere("AS-1", summe))
        self.assertTrue(test_arbeitsplatz.pruefer(oeffentlich, aussen.signatur_nachricht("AS-1", summe), signatur))
        for name, schluessel, nachricht in (("anderer Schritt", oeffentlich, aussen.signatur_nachricht("AS-2", summe)),
                                            ("andere Summe", oeffentlich, aussen.signatur_nachricht("AS-1", "b" * 64)),
                                            ("fremder Schlüssel", bytes.fromhex(pf.Testclient().oeffentlich), aussen.signatur_nachricht("AS-1", summe))):
            with self.subTest(fall=name):
                self.assertFalse(test_arbeitsplatz.pruefer(schluessel, nachricht, signatur))


class TestclientAnDerPlattformTest(test_arbeitsplatz.ArbeitsplatzTest):
    """Der Testclient an der echten Plattform einer frischen Firma: als Browser-Arbeitsplatz nach A-k4, nie als Mensch."""

    def setUp(self):
        super().setUp()
        self.client = pf.Testclient()
        self.ok(self.erteilen(self.client.oeffentlich))
        self.kennung, self.summe, _ = self.abgelegt()

    def test_schliesst_mit_eigener_signatur_ab_und_steht_nie_als_mensch_in_der_kette(self):
        daten = self.ok(self.bedienen(self.kennung, self.summe, self.client.signiere(self.kennung, self.summe)))
        self.assertEqual((daten["status"], daten["arbeitsplatz"]), ("abgeschlossen", "AP-1"))
        self.assertEqual(self.zeile(self.kennung)["bedient_von"], kern.ARBEITSPLATZ_NAME)
        eintrag = self.letzter("aussen.arbeitsplatz_abschliessen")
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"]), (kern.ARBEITSPLATZ_NAME, "plattform"))
        self.assertFalse(pf.ist_mensch_konto(eintrag["agent"]))

    def test_negativ_anderer_testclient_wird_verweigert(self):
        antwort = self.bedienen(self.kennung, self.summe, pf.Testclient().signiere(self.kennung, self.summe))
        self.verweigert(antwort, "signatur_ungueltig", self.kennung)

    def test_negativ_testclient_ist_kein_mensch_konto(self):
        """Weder als `--mensch` noch als Mensch-Wert: Die Tore für Menschen verweigern den Testclient."""
        self.nein(self.mensch(aussen.arbeitsplatz_widerrufen_mensch, pf.TESTCLIENT, "AP-1"), "kein_mensch")
        self.nein(self.mensch(aussen.beginnen_mensch, pf.TESTCLIENT, self.kennung), "kein_mensch")
        self.assertEqual(self.zeile(self.kennung)["status"], "in_arbeit")
        self.assertTrue(aussen.arbeitsplatz_nennen()["gueltig"])

    def test_negativ_testclient_als_agent_verweigert(self):
        self.assertNotIn(pf.TESTCLIENT, kern.modell()["agents"])
        with self.als(pf.TESTCLIENT):
            self.nein(aussen.aussenschritte_liste(), "identitaet_reserviert")


if __name__ == "__main__":
    unittest.main()
