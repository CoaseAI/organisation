"""VZ-1c (S-384): Selbsterteilung einer Freigabe der Art organisation, Rollentest „Selbsterteilung Art organisation“ auf jedem Weg."""
import json

from hilfe import FirmaTest

import freigabe
import kern


def kontext(agent, herkunft, architekt=None):
    k = {"agent": agent, "art_akteur": "agent", "fuer": "mensch:gruender", "herkunft": herkunft, "beleg": "umgebung", "prozess": "cli",
         "lauf": "", "sitzung": "", "mensch": ""}
    if architekt:
        k.update({"auftrag": {"art": architekt}, "architekt_weg": "x"})
    return k


class SelbsterteilungOrganisation(FirmaTest):
    def _antrag(self, von, art="organisation", kennung="F-T9"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, mensch, grund, vorher, erstellt) "
                       "VALUES (?, ?, ?, 'w', 'w', 'r', 'r', 'n', ?, 'offen', '', '', '{}', ?)",
                       (kennung, art, json.dumps({}), von, kern.jetzt_iso()))

    def _selbst(self, antwort):
        return antwort.get("status") == "REFUSED" and str(antwort.get("grund", "")).startswith("selbsterteilung")

    def test_rollentest_selbsterteilung_art_organisation_auf_jedem_weg(self):
        wege = (("stab_sitzung", "stabs-agent", "sitzung:S-1", None),
                ("chat", "unternehmensarchitekt", "chat", "chat"),
                ("dauerauftrag", "unternehmensarchitekt", "dauerauftrag:DA-1", "dauerauftrag"))
        for weg, agent, herkunft, auftrag in wege:
            with self.subTest(weg=weg):
                self._antrag(agent, kennung=f"F-{weg}")
                with kern.im_kontext(kontext(agent, herkunft, auftrag)):
                    self.assertTrue(self._selbst(freigabe.erteilen(f"F-{weg}", "gruender")))
                zeile = self.lies_freigabe(f"F-{weg}")
                self.assertEqual(zeile["status"], "offen")

    def test_terminal_selbst_ueber_agent_in_umgebung(self):
        self._antrag("stabs-agent")
        with self.als("stabs-agent"):
            self.assertTrue(self._selbst(freigabe.erteilen("F-T9", "gruender")))

    def test_fremder_antragsteller_wird_nicht_als_selbst_verweigert(self):
        self._antrag("unternehmensarchitekt")
        with kern.im_kontext(kontext("stabs-agent", "sitzung:S-1")):
            self.assertFalse(self._selbst(freigabe.erteilen("F-T9", "gruender")))
        with self.als(None):
            self.assertFalse(self._selbst(freigabe.erteilen("F-T9", "gruender")))

    def test_andere_art_unberuehrt(self):
        self._antrag("stabs-agent", art="regel")
        with kern.im_kontext(kontext("stabs-agent", "sitzung:S-1")):
            self.assertFalse(self._selbst(freigabe.erteilen("F-T9", "gruender")))

    def lies_freigabe(self, kennung):
        with kern.transaktion() as db:
            return dict(db.execute("SELECT * FROM freigaben WHERE id = ?", (kennung,)).fetchone())
