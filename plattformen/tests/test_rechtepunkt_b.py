"""OPL-213 (S-1201, ADR internes Dokument): Berufung auf Gruender im Grund nur mit Belegkennung aus der Kette (REFUSED gruender_beleg_fehlt).

Vier Fälle (k1): Berufung ohne Kennung; erfundene Kennung; echte Chat-Klausel (DECIDED); Grund ohne Berufung (DECIDED). Dazu (k3) je ein Test für
freigabe.beantragen, backlog.kriterium_beantragen und freigabe.ablehnen; die Notizen von aussen.abschliessen laufen nicht durch die Prüfung."""
import hashlib
import re
from unittest import mock

import test_wochenbudget

import backlog
import freigabe
import gruenderbeleg
import kern

KLAUSEL = "Lehne die Planung ab."
SITZUNG = "session_opl213"
SHA = hashlib.sha256(KLAUSEL.encode("utf-8")).hexdigest()
CHAT_ZEILE = {"seq": 7, "agent": "unternehmensarchitekt", "auftrag": {"art": "chat", "sha256": SHA, "klausel": KLAUSEL}}
BERUFUNG = "Gruender hat entschieden, dass die Planung nicht gilt."


class RechtepunktB(test_wochenbudget.PlanfreigabeTest):
    def chat(self, antrag, grund):
        with self.architekt_sitzung():
            return self.firma("freigabe", "ablehnen", antrag, "--mensch", "gruender", "--als", "architekt", "--chat-klausel", KLAUSEL, "--chat-zeit", kern.jetzt_iso(),
                              "--chat-sitzung", SITZUNG, "--grund", grund, "--impuls", "ziele")

    def test_1_berufung_ohne_kennung_refused(self):
        _, antrag = self.beantragt()
        self.verweigert(self.chat(antrag, BERUFUNG), "gruender_beleg_fehlt")
        self.assertEqual(self.status(antrag), "offen")

    def test_2_erfundene_kennung_refused(self):
        _, antrag = self.beantragt()
        erfunden = f"{BERUFUNG} Beleg chat:{'a' * 64} und seq:999999."
        self.verweigert(self.chat(antrag, erfunden), "gruender_beleg_fehlt")
        self.assertEqual(self.status(antrag), "offen")

    def test_3_echte_chat_klausel_decided(self):
        _, antrag = self.beantragt()
        with mock.patch.object(gruenderbeleg, "_zeilen", return_value=[CHAT_ZEILE]):
            code, text = self.chat(antrag, f"{BERUFUNG} Beleg chat:{SHA}")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.status(antrag), "abgelehnt")

    def test_4_grund_ohne_berufung_decided(self):
        _, antrag = self.beantragt()
        code, text = self.chat(antrag, "Die Zahlen passen nicht.")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.status(antrag), "abgelehnt")

    def test_erkennung_und_kennungen(self):
        for text in ("Der Gründer hat per Klick freigegeben", "Gruender will das", "Gruender sagt: ja"):
            self.assertTrue(gruenderbeleg.beruft_sich(text), text)
        for text in ("Gruender ist der Gründer.", "Die Freigabe fehlt noch.", ""):
            self.assertFalse(gruenderbeleg.beruft_sich(text), text)
        stab = {"seq": 9, "agent": "mensch:gruender", "herkunft": "sitzung:S1", "auftrag": ""}
        agent = {"seq": 10, "agent": "a1-po", "auftrag": ""}
        self.assertEqual(gruenderbeleg.belege_gefunden("seq:9", [stab, agent]), ["seq:9"])
        self.assertEqual(gruenderbeleg.belege_gefunden("seq:10", [stab, agent]), [])

    # k3: je Einstieg ein Test
    def test_k3_freigabe_beantragen(self):
        with self.als("stabs-agent"):
            self.nein(freigabe.freigabe_anfragen("ziel", "was", BERUFUNG, "risiko", "rollback", "nachweis", {}), "gruender_beleg_fehlt")

    def test_k3_kriterium_beantragen(self):
        ziel = self.ziel_bereit()
        with self.als("stabs-agent"):
            self.nein(backlog.kriterium_aendern_beantragen(ziel, "k1", "text", "urteil", BERUFUNG), "gruender_beleg_fehlt")

    def test_k3_freigabe_ablehnen(self):
        _, antrag = self.beantragt()
        self.verweigert(self.chat(antrag, BERUFUNG), "gruender_beleg_fehlt")

    def test_aussen_abschliessen_ausgenommen(self):
        import aussen
        quelle = re.sub(r"\s+", " ", open(aussen.__file__, encoding="utf-8").read())
        self.assertNotIn("gruenderbeleg", quelle)
