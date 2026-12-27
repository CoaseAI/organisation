"""S-824 (F-231:k1): Zeitlimit mit Lastnachweis ist Infrastruktur, eine Neumessung am selben Commit, Suiten außerhalb der Auswahl blockieren nicht.

Zwei Teile: die Prädikate in `prueflauf` und ihr Verhalten an den wirksamen Stellen (BF-433): `messlauf._schon` (schon_gemessen in `messlauf_anfordern`,
`messplan_stand`), `messlauf._voll_gemessen` und `vollmessung_stand` (Vollmessung beim Bericht) und `messlauf.bericht_rot` (Tor `messplan_rot` in
`bericht_abgeben` und die Vormerkung). Der Lastnachweis kommt aus dem Lastschreiber (`laufzeit/last/last.db`), der Zähler aus den Messläufen am Commit."""
import json
import unittest
from unittest import mock

from hilfe import FirmaTest
from test_messen_gestuft import ROT, SUITEN, GestuftTest

import kern
import lastschreiber
import messlauf
import prueflauf

COMMIT = "c" * 40
VON, BIS = "2026-12-16T08:00:00+00:00", "2026-12-16T08:30:00+00:00"


class LastVerhalten(FirmaTest):
    """Messläufe direkt in der Tabelle, wie sie der Takt bucht; die wirksamen Funktionen lesen sie."""

    def lauf(self, zustand, grund="", pruefung="org-plattform", auswahl=""):
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "ML")
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, begonnen, "
                       "beendet, auswahl) VALUES (?, 'organisation', 'S-1', 1, 'O1', ?, ?, ?, ?, 'o1-ut-1', ?, ?, ?, ?)",
                       (kennung, COMMIT, pruefung, zustand, grund, VON, VON, BIS, auswahl))
        return kennung

    def last(self, wartend=1, last1=0.5, ts="2026-12-16T08:10:00+00:00"):
        db = lastschreiber._last_db()
        try:
            nummer = db.execute("INSERT INTO last (ts, last1, belegt, wartend, agenten, zustimmung, suiten) VALUES (?, ?, 4, ?, 1, 0, 4)",
                                (ts, last1, wartend)).lastrowid
        finally:
            db.close()
        return lastschreiber.kennung(nummer)

    def schon(self, pruefung="org-plattform"):
        with kern.lesen() as db:
            return messlauf._schon(db, "organisation", COMMIT, pruefung)

    def voll(self, plan):
        with kern.lesen() as db:
            lage = messlauf.vollmessung_stand(db, plan)
        return lage, messlauf.bericht_rot(lage, plan)

    PLAN = [("organisation", COMMIT, "org-plattform", [])]

    def setUp(self):
        super().setUp()
        self.schwelle = mock.patch.object(lastschreiber, "schwelle", return_value=0.1)  # Z-44: ohne Schwelle gilt kein LS-n
        self.schwelle.start()
        self.addCleanup(self.schwelle.stop)

    def rot_ohne_neumessung(self, kennung):
        self.assertEqual(self.schon()["id"], kennung, "schon_gemessen: keine Neumessung")
        lage, rot = self.voll(self.PLAN)
        self.assertEqual(([r["id"] for r in rot], lage["fehlt"]), ([kennung], []))

    def test_z44_ohne_schwelle_bleibt_zeitlimit_rot(self):
        kennung = self.lauf("fehler", "zeitlimit")
        self.last(wartend=5, last1=10_000.0)
        with mock.patch.object(lastschreiber, "schwelle", return_value=None):
            self.rot_ohne_neumessung(kennung)

    def test_z44_last_unter_oder_gleich_schwelle_bleibt_rot(self):
        kennung = self.lauf("fehler", "zeitlimit")
        self.last(wartend=5, last1=0.5)
        for schwelle in (0.5, 0.9):  # gleich und darüber
            with self.subTest(schwelle=schwelle), mock.patch.object(lastschreiber, "schwelle", return_value=schwelle):
                self.rot_ohne_neumessung(kennung)

    def test_z44_ls_gilt_wird_befragt_und_ohne_nachweis_ist_es_kein_infra(self):
        self.assertTrue(prueflauf.bericht_blockiert("org-plattform", "fehler", ["org-plattform"], "zeitlimit", "LS-999999"))
        self.assertFalse(prueflauf.suite_infra_grund("zeitlimit", "LS-999999"), "unbekannter LS-n")
        self.assertFalse(prueflauf.suite_infra_grund("zeitlimit", True), "True ist kein Nachweis mehr")

    def test_zeitlimit_ohne_lastnachweis_bleibt_rot_und_blockiert(self):
        kennung = self.lauf("fehler", "zeitlimit")
        self.last(wartend=0)  # ein Eintrag ohne Überlast belegt nichts
        self.assertEqual(self.schon()["id"], kennung, "schon_gemessen: keine Neumessung")
        lage, rot = self.voll(self.PLAN)
        self.assertEqual([r["id"] for r in rot], [kennung])
        self.assertEqual(lage["fehlt"], [])

    def test_zeitlimit_mit_lastnachweis_ist_infra_neumessung_moeglich(self):
        self.lauf("fehler", "zeitlimit")
        ls = self.last(wartend=2)
        with kern.lesen() as db:
            zeile = dict(db.execute("SELECT * FROM messlaeufe").fetchone())
        self.assertEqual(messlauf.lastnachweis(zeile), ls)
        self.assertIsNone(self.schon(), "kein Ergebnis: messlauf_anfordern misst am selben Commit neu")
        lage, rot = self.voll(self.PLAN)
        self.assertEqual((lage["fehlt"], lage["rot"], rot), ([("organisation", COMMIT, "org-plattform", [])], [], []))

    def test_last_ueber_kernen_ist_auch_ein_nachweis(self):
        self.lauf("fehler", "zeitlimit")
        self.last(wartend=0, last1=10_000.0)
        self.assertIsNone(self.schon())

    def test_lastnachweis_ausserhalb_des_fensters_zaehlt_nicht(self):
        kennung = self.lauf("fehler", "zeitlimit")
        self.last(wartend=3, ts="2026-12-16T09:00:00+00:00")
        self.assertEqual(self.schon()["id"], kennung)

    def test_zweite_neumessung_abgewiesen(self):
        self.lauf("fehler", "zeitlimit")
        zweiter = self.lauf("fehler", "zeitlimit")
        self.last(wartend=1)
        self.assertEqual(self.schon()["id"], zweiter, "das zweite Zeitlimit zählt: schon_gemessen, keine weitere Neumessung")
        lage, rot = self.voll(self.PLAN)
        self.assertEqual(([r["id"] for r in rot], lage["fehlt"]), ([zweiter], []))

    def test_neumessung_gruen_zaehlt(self):
        self.lauf("fehler", "zeitlimit")
        gruen = self.lauf("gruen")
        self.last(wartend=1)
        lage, rot = self.voll(self.PLAN)
        self.assertEqual((lage["gruen"], rot), ([gruen], []))

    def test_suite_ausserhalb_der_auswahl_blockiert_nicht(self):
        self.lauf("rot", "exit 1", pruefung="org-linux")
        lage, rot = self.voll(self.PLAN)
        self.assertEqual((lage["rot"], rot), ([], []))
        fremd = {"rot": [{"id": "ML-9", "pruefung": "org-linux", "zustand": "rot", "ursache": "exit 1"}]}
        self.assertEqual(messlauf.bericht_rot(fremd, self.PLAN), [])
        self.assertEqual(messlauf.bericht_rot(fremd, []), fremd["rot"], "leere Auswahl: fail-closed")

    def test_rot_in_der_auswahl_blockiert(self):
        kennung = self.lauf("rot", "exit 1")
        _, rot = self.voll(self.PLAN)
        self.assertEqual([r["id"] for r in rot], [kennung])


class TorAuswahl(GestuftTest):
    """BF-435: Die Auswahl der Story (Messplan aus Testkarte und Änderung) wirkt am Bericht-Tor, über `backlog.bericht_abgeben`, die Vormerkung und
    `messlauf.bericht_nach_vollmessung`. Fixture aus test_messen_gestuft: Eine Änderung an alpha.py wählt org-modell, org-plattform und org-plattform-2;
    org-bootstrap liegt außerhalb. Gemessen wird weiter jede Pflicht-Suite voll."""

    def setUp(self):
        super().setUp()
        self.basis()

    def vorgemerkt(self, s):
        daten = self.nein(self.berichten(s), "messplan_offen")["daten"]
        return {x["pruefung"]: x["id"] for x in daten["laeufe"]}

    def verworfen(self):
        return [(n["story"], n["grund"]) for n in self.arten("messlauf.bericht_vormerkung_verworfen")]

    def test_rot_ausserhalb_der_auswahl_blockiert_die_vormerkung_nicht(self):
        s = self.story("a1-autor-1", {"plattformen/alpha.py": "x = 2\n"})
        voll = self.vorgemerkt(s)
        self.assertEqual(sorted(voll), sorted(SUITEN), "gemessen wird weiter jede Pflicht-Suite voll")
        with kern.lesen() as db:
            plan = json.loads(db.execute("SELECT plan FROM bericht_vormerkungen WHERE story = ?", (s.id,)).fetchone()[0])
        self.assertEqual({p: drin for _, _, p, drin in plan}, {"org-modell": True, "org-plattform": True, "org-plattform-2": True, "org-bootstrap": False})
        self.starts.ergebnis[voll["org-bootstrap"]] = ROT
        self.laufen_lassen(*voll.values())
        self.assertEqual((self.verworfen(), self.eintrag(s.id)["bericht_fertig"], len(self.zeilen("berichte"))), ([], 1, 1))

    def test_rot_ausserhalb_der_auswahl_blockiert_den_bericht_nicht(self):
        s = self.story("a1-autor-1", {"plattformen/alpha.py": "x = 2\n"})
        voll = self.vorgemerkt(s)
        for pid, kennung in voll.items():
            self.setzen(kennung, zustand="rot" if pid == "org-bootstrap" else "gruen", grund="exit 1" if pid == "org-bootstrap" else "")
        self.ok(self.berichten(s))
        self.assertEqual(self.eintrag(s.id)["bericht_fertig"], 1)

    def test_rot_in_der_auswahl_blockiert(self):
        s = self.story("a1-autor-1", {"plattformen/alpha.py": "x = 2\n"})
        voll = self.vorgemerkt(s)
        self.starts.ergebnis[voll["org-plattform"]] = ROT
        self.laufen_lassen(*voll.values())
        self.assertEqual(self.verworfen(), [(s.id, "vollmessung_rot")])
        daten = self.nein(self.berichten(s), "messplan_rot")["daten"]
        self.assertEqual([x["pruefung"] for x in daten["laeufe"]], ["org-plattform"])
        self.assertEqual(self.eintrag(s.id)["bericht_fertig"], 0)

    def test_modul_ohne_testkarte_waehlt_alles(self):
        """Fail-closed: gamma.py steht in keinem Bereich, der Messplan misst jede Suite voll; jede Suite gehört zur Auswahl."""
        s = self.story("a1-autor-1", {"plattformen/gamma.py": "x = 2\n"})
        voll = self.vorgemerkt(s)
        self.starts.ergebnis[voll["org-bootstrap"]] = ROT
        self.laufen_lassen(*voll.values())
        self.assertEqual(self.verworfen(), [(s.id, "vollmessung_rot")])
        self.assertEqual(self.nein(self.berichten(s), "messplan_rot")["daten"]["laeufe"][0]["pruefung"], "org-bootstrap")

    def test_vormerkung_ohne_auswahl_blockiert(self):
        """Fail-closed: Eine Vormerkung aus dem Bestand (Einträge ohne viertes Feld) wählt jede Prüfung."""
        s = self.story("a1-autor-1", {"plattformen/alpha.py": "x = 2\n"})
        voll = self.vorgemerkt(s)
        with kern.transaktion() as db:
            plan = json.loads(db.execute("SELECT plan FROM bericht_vormerkungen WHERE story = ?", (s.id,)).fetchone()[0])
            db.execute("UPDATE bericht_vormerkungen SET plan = ? WHERE story = ?", (json.dumps([x[:3] for x in plan]), s.id))
        self.starts.ergebnis[voll["org-bootstrap"]] = ROT
        self.laufen_lassen(*voll.values())
        self.assertEqual(self.verworfen(), [(s.id, "vollmessung_rot")])

    def test_auswahl_ohne_treffer_im_plan_ist_fail_closed(self):
        lage = {"rot": [{"id": "ML-9", "pruefung": "org-bootstrap", "zustand": "rot", "ursache": "exit 1"}]}
        plan = [("organisation", COMMIT, pid, []) for pid in SUITEN]
        self.assertEqual(messlauf.bericht_rot(lage, plan, ["org-modell"]), [])
        for auswahl in (None, [], ["fremd"]):
            with self.subTest(auswahl=auswahl):
                self.assertEqual(messlauf.bericht_rot(lage, plan, auswahl), lage["rot"])


class Haertung(unittest.TestCase):
    """FR-318 H1 und H2."""

    def setUp(self):  # Z-44: "LS-n gilt" kommt aus dem Lastschreiber und der Schwelle; hier als gegeben
        patch = mock.patch.object(lastschreiber, "ls_gilt", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)

    def test_lastnachweis_nur_kennung(self):
        for wert in ("false", "ja", 1, "LS-", "LS-x", None, True):
            with self.subTest(wert=wert):
                self.assertFalse(prueflauf.suite_infra_grund("zeitlimit", wert))
                self.assertFalse(prueflauf.neumessung_erlaubt("zeitlimit", wert, 0))
        self.assertTrue(prueflauf.suite_infra_grund("zeitlimit", "LS-12"))

    def test_zaehler_negativ_oder_keine_zahl(self):
        for zahl in (-1, "0", 0.0, None):
            with self.subTest(zahl=zahl):
                self.assertFalse(prueflauf.neumessung_erlaubt("zeitlimit", "LS-1", zahl))

    def test_leere_auswahl_blockiert(self):
        self.assertTrue(prueflauf.bericht_blockiert("org-plattform", "rot", []))
        self.assertTrue(prueflauf.bericht_blockiert("org-plattform", "rot", None))
        self.assertFalse(prueflauf.bericht_blockiert("org-plattform", "fehler", [], "zeitlimit", "LS-3"))


class SuiteInfraLast(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(lastschreiber, "ls_gilt", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)

    def test_zeitlimit_ohne_lastnachweis_ist_rot(self):
        self.assertFalse(prueflauf.suite_infra_grund("zeitlimit"))
        self.assertFalse(prueflauf.suite_infra_grund("zeitlimit", lastnachweis=False))
        self.assertFalse(prueflauf.neumessung_erlaubt("zeitlimit", False, 0))

    def test_zeitlimit_mit_lastnachweis_ist_infra(self):
        self.assertTrue(prueflauf.suite_infra_grund("zeitlimit", lastnachweis="LS-1"))
        self.assertNotIn("zeitlimit", prueflauf.SUITE_INFRA)

    def test_erste_neumessung_erlaubt_zweite_abgewiesen(self):
        self.assertTrue(prueflauf.neumessung_erlaubt("zeitlimit", "LS-1", 0))
        self.assertFalse(prueflauf.neumessung_erlaubt("zeitlimit", "LS-1", 1))

    def test_anderer_grund_keine_lastneumessung(self):
        self.assertFalse(prueflauf.neumessung_erlaubt("assertion", "LS-1", 0))
        self.assertTrue(prueflauf.suite_infra_grund("sandbox_fehlt"))

    def test_suite_ausserhalb_der_auswahl_blockiert_nicht(self):
        self.assertFalse(prueflauf.bericht_blockiert("org-linux", "rot", ["org-plattform"]))
        self.assertTrue(prueflauf.bericht_blockiert("org-plattform", "rot", ["org-plattform"]))
        self.assertFalse(prueflauf.bericht_blockiert("org-plattform", "gruen", ["org-plattform"]))

    def test_last_rot_in_auswahl_blockiert_nicht(self):
        self.assertFalse(prueflauf.bericht_blockiert("org-plattform", "fehler", ["org-plattform"], "zeitlimit", "LS-1"))
        self.assertTrue(prueflauf.bericht_blockiert("org-plattform", "fehler", ["org-plattform"], "zeitlimit", False))


if __name__ == "__main__":
    unittest.main()
