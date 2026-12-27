"""S-463 (G-53 Teil, Z-38 A-k10): Der Bedarf einer Story folgt aus `aendert`; die Angaben des Teams werden dagegen geprüft, nicht übernommen."""
import json
import unittest

from hilfe import FirmaTest, schreibe_json

import backlog
import kern
import planlinter
import planung
import storyfelder

REGEL = {"id": "security", "produkt": "probe", "faehigkeit": "security_review", "pfade": ["src/sicher/*"], "quelle": "Probe"}


class Zerlegen(unittest.TestCase):
    def test_arten(self):
        text = "`plattformen/a.py`; plattformen/tests/test_a.py::A::test_x, S-12\nbacklog.ziehen, faehigkeit_unbekannt; irgendein Text; go/"
        self.assertEqual([a["art"] for a in storyfelder.zerlegen(text)], ["pfad", "testknoten", "kennung", "verb", "code", "unklar", "pfad"])

    def test_keine_und_leer(self):
        self.assertEqual((storyfelder.zerlegen("keine"), storyfelder.zerlegen(" ")), ([], []))

    def test_pfadregel(self):
        for pfad in ("src/sicher/a.py", "src/sicher/", "src/sicher", "src/", "src/*", "src/*/a.py"):
            self.assertTrue(storyfelder.trifft(pfad, "src/sicher/*"), pfad)
        for pfad in ("src/andere/a.py", "doku/*", "doku/"):
            self.assertFalse(storyfelder.trifft(pfad, "src/sicher/*"), pfad)


class BedarfHilfe(FirmaTest):
    def setUp(self):
        super().setUp()
        self.modell()
        self.feature = self.feature_bereit()
        self.p = self.phase_teams(self.feature)

    def modell(self, faehig=()):
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"]["fachreviews"] = [REGEL]
        for agent in m["agents"].values() if isinstance(m["agents"], dict) else m["agents"]:
            if agent["id"] in faehig:
                agent["faehigkeiten"] = ["security_review"]
        schreibe_json(kern.modell_pfad(), m)

    def story(self, **felder):
        # S-1163: `eintrag_anlegen` verweigert ein `aendert`, das kein Pfad ist; der Bedarf eines Altbestands wird hier über die Datenbank gesetzt
        aendert = felder.pop("aendert", None)
        direkt = aendert is not None and bool(planlinter.form_fehler(aendert))
        with self.als("a1-autor-1"):
            sid = self.ok(backlog.eintrag_anlegen("story", "Story", "Nutzer", "Nutzen", "Lücke", "hoch", parent=self.feature,
                                                  **({} if aendert is None else {"aendert": "keine" if direkt else aendert}), **felder))["id"]
        if direkt:
            with kern.transaktion() as db:
                db.execute("UPDATE eintraege SET aendert = ? WHERE id = ?", (aendert, sid))
        return sid

    def zeile(self, sid):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone())

    def arten(self, sid):
        return [z["art"] for z in storyfelder.luecken(self.zeile(sid), kern.modell())]


class Bedarf(BedarfHilfe):
    def test_recht_ausserhalb_von_profil_oder_guard(self):
        for pfad in ("/etc/hosts", "../geruest/a.py", "~/x.txt", ".git/hooks/x", "src/.env"):
            with self.subTest(pfad=pfad):
                self.assertEqual(self.arten(self.story(aendert=pfad)), ["recht"])

    def test_recht_ohne_schreibendes_profil(self):
        sid = self.story(aendert="src/a.py")
        zeile = {**self.zeile(sid), "team": "Q5"}  # der Umsetzer in Q5 hat das Profil pruefung_aussen
        self.assertEqual([b["art"] for b in storyfelder.bedarf(zeile, kern.modell())], ["recht"])

    def test_fachreviewer_aus_der_pfadregel(self):
        sid = self.story(aendert="src/sicher/a.py")
        self.assertEqual(storyfelder.luecken(self.zeile(sid), kern.modell()),
                         [{"story": sid, "art": "fachreviewer", "wert": "src/sicher/a.py", "regel": "security", "faehigkeit": "security_review"}])

    def test_pfad_wird_vor_dem_vergleich_normalisiert(self):
        for pfad in ("./src/sicher/a.py", "src//sicher/a.py", "src/./sicher/a.py", "./", ".", "probe", "probe/", "./probe/src/sicher/a.py"):
            with self.subTest(pfad=pfad):
                self.assertIn("fachreviewer", self.arten(self.story(aendert=pfad)))

    def test_im_zweifel_ein_pfad(self):
        for name in ("freigabe.py", "bus.py", "backlog.py", "pruefung.md", "src_neu", "Makefile", "test_neu"):
            with self.subTest(name=name):
                m = {**kern.modell()}
                m["platforms"] = {**m["platforms"], "fachreviews": [{**REGEL, "pfade": [name, name + "/*"]}]}
                zeile = self.zeile(self.story(aendert=name))
                self.assertIn("fachreviewer", [b["art"] for b in storyfelder.bedarf(zeile, m)])
                self.assertIn("recht", [b["art"] for b in storyfelder.bedarf({**zeile, "team": "Q5"}, m)])  # Profil ohne Schreiben

    def test_fachreviewer_gedeckt(self):
        self.modell(faehig=("a1-autor-2",))
        self.assertEqual(self.arten(self.story(aendert="src/sicher/a.py", faehigkeiten="security_review")), [])

    def test_kein_bedarf(self):
        for text in ("keine", "src/andere/a.py", "S-12"):
            self.assertEqual(self.arten(self.story(aendert=text)), [], text)

    def test_unklar_ist_luecke(self):
        self.assertEqual(self.arten(self.story(aendert="einige Dateien")), ["unklar"])

    def test_ungedeckte_teamangabe_ist_luecke_und_wird_nicht_uebernommen(self):
        # Das Team nennt die Fähigkeit, aber niemand im Team hat sie; und eine Angabe zu einem anderen Bedarf deckt nichts.
        self.assertEqual(self.arten(self.story(aendert="src/sicher/a.py", faehigkeiten="security_review")), ["fachreviewer"])
        self.assertEqual(self.arten(self.story(aendert="/etc/hosts", faehigkeiten="security_review", voraussetzungen="A-1")), ["recht"])

    def test_lueckenliste_und_vorlage(self):
        sid = self.story(aendert="src/sicher/a.py")
        with self.als("a1-po"):
            sprint = self.ok(planung.sprint_anlegen(self.p, 1))["id"]
            self.ok(planung.story_einplanen(sid, sprint))
        with kern.lesen() as db:
            liste = storyfelder.lueckenliste(db, self.p, kern.modell())
            stories = [s for sp in planung.vorlage(db, self.p)["sprints"] for s in sp["stories"]]
        self.assertEqual([z["art"] for z in liste], ["fachreviewer"])
        self.assertEqual(stories[0]["luecken"], liste)

    def test_ableitung_schreibt_nichts(self):
        sid = self.story(aendert="/etc/hosts")
        vorher, kette = self.zeile(sid), len(self.kette())
        self.arten(sid)
        self.assertEqual((self.zeile(sid), len(self.kette())), (vorher, kette))


class Felder(BedarfHilfe):
    def inhalt(self):
        with kern.lesen() as db:
            return planung.planinhalt(db, self.p)["stories"]

    def test_setzen_aendern_und_plan_hash(self):
        sid = self.story(faehigkeiten="", voraussetzungen="")
        self.assertFalse({"faehigkeiten", "voraussetzungen"} & set(self.inhalt()[0]), "leer zählt nicht im Planinhalt")
        with self.als("a1-autor-1"):
            self.ok(backlog.eintrag_aendern(sid, faehigkeiten=" netz ", voraussetzungen="AS-1"))
        self.assertEqual((self.zeile(sid)["faehigkeiten"], self.zeile(sid)["voraussetzungen"]), ("netz", "AS-1"))
        self.assertEqual(self.inhalt()[0]["faehigkeiten"], "netz")

    def test_nur_an_stories(self):
        with self.als("einheit-a-po"):
            self.nein(backlog.eintrag_anlegen("feature", "F", "N", "N", "L", "h", parent="Z-1", etappe="1", teams=["A1"], faehigkeiten="netz"),
                      "story_feld_nur_story")
