"""S-912 k1 (Schließweg): Ein Befund mit sicherheit=1 schließt nur `resolve.evidence` mit Beleg `ML-n Datei:Zeile`, nur durch Prüfmandat security (nicht den Bauer)
oder den Architekten, nie durch den Stab. Je Fall eine Weigerung und ein erfolgreiches Schließen; unlesbarer Beleg ergibt Weigerung (fail-closed)."""
import json
import unittest
from unittest import mock

from hilfe import FirmaTest, schreibe_json

import kern
import rahmen

BELEG = "ML-1 plattformen/rahmen.py:240"


class SicherheitsbefundSchliessen(FirmaTest):
    COMMIT_ZEIT = "2026-01-03T00:00:00+00:00"

    def setUp(self):
        super().setUp()
        self.commit_zeit = mock.patch.object(rahmen, "_commit_zeit", side_effect=lambda produkt, commit: self.COMMIT_ZEIT)
        self.commit_zeit.start()
        self.addCleanup(self.commit_zeit.stop)
        m =json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        for agent in m["agents"].values() if isinstance(m["agents"], dict) else m["agents"]:
            if agent["id"] in ("qs-pruefer-1", "a1-autor-1"):
                agent["faehigkeiten"] = ["security_review"]
        schreibe_json(kern.modell_pfad(), m)
        rahmen.festlegen("mensch:gruender")
        with kern.transaktion() as db:
            db.execute("INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts) VALUES "
                       "('BF-1', 'S-1', 1, 'einwand', 'k1', 'b', 't', 1, 'a', '2026-01-01T00:00:00+00:00')")
            db.execute("INSERT INTO berichte (id, eintrag, runde, agent, instanz, fence, zusammenfassung, belege, fertig, ts) VALUES "
                       "('R-1', 'S-1', 1, 'a1-autor-1', 'I-1', 1, 'z', '[]', 0, '2026-01-01T00:00:00+00:00')")
            self.messlauf(db, "ML-1", "S-1", "gruen", "abc", "2026-01-02T00:00:00+00:00")

    def messlauf(self, db, kennung, story, zustand, commit, wann):
        db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert) VALUES "
                   "(?, 'organisation', ?, 1, 'O1', ?, 'org-plattform-pytest', ?, 'a', ?)", (kennung, story, commit, zustand, wann))

    def geschlossen(self):
        with kern.lesen() as db:
            return db.execute("SELECT geschlossen FROM befunde WHERE id = 'BF-1'").fetchone()["geschlossen"]

    def test_schliesst_mit_beleg_durch_security_nicht_bauer(self):
        with self.als("qs-pruefer-1"):
            self.ok(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=BELEG))
        self.assertEqual(self.geschlossen(), BELEG)

    def test_stab_schliesst_nie(self):
        self.nein(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=BELEG), "nie_sicherheit")
        self.assertIsNone(self.geschlossen())

    def test_bauer_schliesst_nie_selbst(self):
        with self.als("a1-autor-1"):
            self.nein(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=BELEG), "befund_eigene_story")
        self.assertIsNone(self.geschlossen())

    def test_s1331_wer_gezogen_hat_bleibt_bauer(self):
        """`fortsetzen --an` trägt `bauend` um: Wer die Story gezogen hat, schließt ihren Befund auch ohne Bericht und ohne `bauend` nicht selbst."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO ziehungen (story, agent, ts) VALUES ('S-1', 'qs-pruefer-1', '2026-01-01T00:00:00+00:00')")
        with self.als("qs-pruefer-1"):
            self.nein(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=BELEG), "befund_eigene_story")
        self.assertIsNone(self.geschlossen())

    def test_ohne_prueferfaehigkeit_nie(self):
        with self.als("a1-teamcoach"):
            self.nein(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=BELEG), "nur_stab_oder_tandem")
        self.assertIsNone(self.geschlossen())

    def test_security_nur_fuer_sicherheitsbefunde(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts) VALUES "
                       "('BF-2', 'S-1', 1, 'einwand', 'k1', 'b', 't', 0, 'a', '2026-01-01T00:00:00+00:00')")
        with self.als("qs-pruefer-1"):
            self.nein(rahmen.verb("resolve.evidence", "BF-2", "Grund", nachweis_lauf=BELEG), "nur_stab_oder_tandem")

    def test_beleg_fehlt_oder_unlesbar(self):
        with self.als("qs-pruefer-1"):
            for beleg in ("", "ML-1", "ML-1 ohne-zeile", "L-5", "ML-x Datei:1", "ML-1 Datei:1 extra"):
                with self.subTest(beleg=beleg):
                    self.nein(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=beleg), "befund_beleg_fehlt" if beleg else "befund_beleg_fehlt")
        self.assertIsNone(self.geschlossen())

    def test_messlauf_unbekannt_fremd_rot_zu_frueh(self):
        with kern.transaktion() as db:
            self.messlauf(db, "ML-2", "S-2", "gruen", "abc", "2026-01-02T00:00:00+00:00")
            self.messlauf(db, "ML-3", "S-1", "rot", "abc", "2026-01-02T00:00:00+00:00")
            self.messlauf(db, "ML-4", "S-1", "gruen", "abc", "2025-12-31T00:00:00+00:00")
            self.messlauf(db, "ML-5", "S-1", "gruen", "", "2026-01-02T00:00:00+00:00")
            self.messlauf(db, "ML-6", "S-1", "gruen", "abc", "kein-zeitpunkt")
        faelle = {"ML-9": "befund_beleg_unbekannt", "ML-2": "befund_beleg_fremd", "ML-3": "befund_beleg_nicht_gruen",
                  "ML-4": "befund_beleg_nicht_spaeter", "ML-5": "befund_beleg_nicht_gruen", "ML-6": "befund_beleg_unlesbar"}
        with self.als("qs-pruefer-1"):
            for messlauf, grund in faelle.items():
                with self.subTest(messlauf=messlauf):
                    self.nein(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=f"{messlauf} Datei.py:3"), grund)
        self.assertIsNone(self.geschlossen())

    def test_architekt_schliesst_mit_beleg(self):
        """k1 (2), BF-481: der Architekt schließt über denselben Weg, mit demselben Beleg."""
        with self.als("unternehmensarchitekt"):
            self.nein(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf="ML-1 ohne-zeile"), "befund_beleg_fehlt")
        self.assertIsNone(self.geschlossen())
        with self.als("unternehmensarchitekt"):
            self.ok(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=BELEG))
        self.assertEqual(self.geschlossen(), BELEG)

    def test_gruender_schliesst_mit_beleg(self):
        """k1 (2), BF-481: Gruender schließt im eigenen Terminal; Akteur der Kette ist mensch:gruender, das Verb steht als resolve.evidence in der Tabelle."""
        with self.als(None):
            self.ok(rahmen.befund_schliessen_mensch("gruender", "BF-1", BELEG, "Grund"))
        self.assertEqual(self.geschlossen(), BELEG)
        with kern.lesen() as db:
            verb = db.execute("SELECT verb, agent, gegenstand FROM verben WHERE gegenstand = 'BF-1'").fetchone()
        self.assertEqual((verb["verb"], verb["agent"]), ("resolve.evidence", "mensch:gruender"))

    def test_gruender_ohne_beleg_oder_mit_schlechtem_beleg_nie(self):
        """k1 (3)/(4), BF-481: dieselben Weigerungen wie für Agenten, fail-closed; der Befund bleibt offen."""
        faelle = {"": "befund_beleg_fehlt", "ML-1": "befund_beleg_fehlt", "ML-x Datei:1": "befund_beleg_fehlt", "ML-9 Datei.py:3": "befund_beleg_unbekannt"}
        with kern.transaktion() as db:
            self.messlauf(db, "ML-2", "S-2", "gruen", "abc", "2026-01-02T00:00:00+00:00")
            self.messlauf(db, "ML-3", "S-1", "rot", "abc", "2026-01-02T00:00:00+00:00")
            self.messlauf(db, "ML-4", "S-1", "gruen", "abc", "2025-12-31T00:00:00+00:00")
        faelle.update({"ML-2 Datei.py:3": "befund_beleg_fremd", "ML-3 Datei.py:3": "befund_beleg_nicht_gruen", "ML-4 Datei.py:3": "befund_beleg_nicht_spaeter"})
        with self.als(None):
            for beleg, grund in faelle.items():
                with self.subTest(beleg=beleg):
                    self.nein(rahmen.befund_schliessen_mensch("gruender", "BF-1", beleg, "Grund"), grund)
            self.nein(rahmen.befund_schliessen_mensch("gruender", "BF-1", BELEG, ""), "pflichtfeld_leer:grund")
        self.assertIsNone(self.geschlossen())

    def test_gruender_nur_im_eigenen_terminal_und_nur_fuer_sicherheitsbefunde(self):
        """BF-481: Agent, Sparring und Architekt (auch als Gruender) schließen nicht über diesen Weg; Befunde ohne sicherheit=1 und geschlossene bleiben unberührt."""
        with self.als("qs-pruefer-1"):
            self.nein(rahmen.befund_schliessen_mensch("gruender", "BF-1", BELEG, "Grund"), "nur_gruender_terminal")
        with self.als(None):
            self.nein(rahmen.befund_schliessen_mensch("sparring", "BF-1", BELEG, "Grund"), "nur_gruender_terminal")
            with kern.transaktion() as db:
                db.execute("INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts) VALUES "
                           "('BF-2', 'S-1', 1, 'einwand', 'k1', 'b', 't', 0, 'a', '2026-01-01T00:00:00+00:00')")
            self.nein(rahmen.befund_schliessen_mensch("gruender", "BF-2", BELEG, "Grund"), "item_unbekannt")
            self.nein(rahmen.befund_schliessen_mensch("gruender", "BF-9", BELEG, "Grund"), "item_unbekannt")
            self.ok(rahmen.befund_schliessen_mensch("gruender", "BF-1", BELEG, "Grund"))
            self.nein(rahmen.befund_schliessen_mensch("gruender", "BF-1", BELEG, "Grund"), "item_bereits_geschlossen")

    def test_commit_vor_dem_befund_belegt_nichts(self):
        """FR-373 B1: Lauf nach dem Befund angefordert, aber an einem Commit von vor dem Befund: Weigerung (Agent und Gruender); ein Commit danach schließt."""
        self.COMMIT_ZEIT = "2025-12-31T00:00:00+00:00"
        with self.als("qs-pruefer-1"):
            self.nein(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=BELEG), "befund_beleg_commit_zu_alt")
        with self.als(None):
            self.nein(rahmen.befund_schliessen_mensch("gruender", "BF-1", BELEG, "Grund"), "befund_beleg_commit_zu_alt")
        self.assertIsNone(self.geschlossen())
        self.COMMIT_ZEIT = "2026-01-03T00:00:00+00:00"
        with self.als("qs-pruefer-1"):
            self.ok(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=BELEG))
        self.assertEqual(self.geschlossen(), BELEG)

    def test_commit_zeit_unlesbar_ist_weigerung(self):
        """FR-373 B1, fail-closed: Ist die Commit-Zeit nicht zu lesen (git-Fehler, Unsinn), weigert es."""
        with self.als("qs-pruefer-1"):
            for fehler in (ValueError("commit_unlesbar"), OSError("git")):
                with self.subTest(fehler=fehler), mock.patch.object(rahmen, "_commit_zeit", side_effect=fehler):
                    self.nein(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=BELEG), "befund_beleg_unlesbar")
            with mock.patch.object(rahmen, "_commit_zeit", return_value="kein-zeitpunkt"):
                self.nein(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=BELEG), "befund_beleg_unlesbar")
        self.assertIsNone(self.geschlossen())

    def test_commit_zeit_ohne_repo_weigert(self):
        """FR-373 B1: Die echte Lesung (ohne Patch) weigert fail-closed bei ungültigem Commit oder Produkt."""
        self.commit_zeit.stop()
        self.addCleanup(self.commit_zeit.start)
        for produkt, commit in (("organisation", "abc"), ("organisation", "../x"), ("../x", "abcdef1"), ("", "abcdef1")):
            with self.subTest(produkt=produkt, commit=commit):
                with self.assertRaises(Exception):
                    rahmen._commit_zeit(produkt, commit)

    def test_vergleichslauf_belegt_nichts(self):
        """FR-373 B2: Ein Vergleichslauf (vergleich mac oder container) zählt nie als Beleg, auch grün und nach dem Befund."""
        with kern.transaktion() as db:
            self.messlauf(db, "ML-7", "S-1", "gruen", "abc", "2026-01-02T00:00:00+00:00")
            self.messlauf(db, "ML-8", "S-1", "gruen", "abc", "2026-01-02T00:00:00+00:00")
            db.execute("UPDATE messlaeufe SET vergleich = 'mac' WHERE id = 'ML-7'")
            db.execute("UPDATE messlaeufe SET vergleich = 'container' WHERE id = 'ML-8'")
        with self.als("qs-pruefer-1"):
            for messlauf in ("ML-7", "ML-8"):
                with self.subTest(messlauf=messlauf):
                    self.nein(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=f"{messlauf} Datei.py:3"), "befund_beleg_vergleich")
        with self.als(None):
            self.nein(rahmen.befund_schliessen_mensch("gruender", "BF-1", "ML-7 Datei.py:3", "Grund"), "befund_beleg_vergleich")
        self.assertIsNone(self.geschlossen())

    def test_bereits_geschlossen(self):
        with self.als("qs-pruefer-1"):
            self.ok(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=BELEG))
            self.nein(rahmen.verb("resolve.evidence", "BF-1", "Grund", nachweis_lauf=BELEG), "item_bereits_geschlossen")


if __name__ == "__main__":
    unittest.main()
