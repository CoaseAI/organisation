"""Z-39 B-k2, S-511 (N-6 Teil 2): Nach einem Neuschnitt bleiben Schätzungen stehen, und das Ergebnis eines Außenschritts geht innerhalb desselben Features über."""
import hashlib
import unittest
from unittest import mock

import test_aussen

import aussen
import backlog
import bus
import kern
import planung
from hilfe import FirmaTest


class Schaetzung(FirmaTest):
    def setUp(self):
        super().setUp()
        self.feature = self.feature_bereit()
        self.alt = self.story_bereit(self.feature)
        self.p = self.planung_von(self.alt)["id"]
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(self.alt))
        self.vorher = self.sprints()

    def sprints(self):
        with kern.lesen() as db:
            return {s["id"]: (s["schaetzung_h"], s["schaetz_termin"]) for s in planung._sprints(db, self.p)}

    def anfragen(self):
        with self.als("a1-po"):
            return bus.termin_anfragen(["a1-teamcoach", "a1-autor-1"], "Schätzrunde", planung=self.p)

    def neuschnitt(self):
        with self.als(None):
            return self.ok(planung.impuls_mensch("gruender", self.p, "Story zu groß", "schnitt"))["impuls"]

    def test_nach_dem_impuls_ohne_neuen_sprint_nichts_zu_schaetzen(self):
        """Pflicht-Negativtest nichts_zu_schaetzen: Der Impuls und die neue Story im geschätzten Sprint öffnen keine Schätzrunde."""
        self.neuschnitt()
        self.nein(self.anfragen(), "nichts_zu_schaetzen")
        self.story_bereit(self.feature)
        self.nein(self.anfragen(), "nichts_zu_schaetzen")
        self.assertEqual(self.sprints(), self.vorher)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM termine WHERE planung = ? AND status = 'angefragt'", (self.p,)).fetchone()[0], 0)

    def test_nur_der_neue_sprint_wird_geschaetzt(self):
        self.neuschnitt()
        with self.als("a1-po"):
            neu = self.ok(planung.sprint_anlegen(self.p, 1))["id"]
        with kern.lesen() as db:
            self.assertEqual(planung.offene_sprints(db, self.p, "a1-po", kern.modell()), [neu])
        termin = self.sitzung_einig(self.p)
        alt = next(iter(self.vorher))
        with kern.transaktion() as db:  # Auch eine Runde, die den alten Sprint nennt, ändert dessen Schätzung nicht.
            planung.schaetzung_uebernehmen(db, termin, self.p, {alt: 99.0, neu: 1.5})
        self.assertEqual(self.sprints(), {**self.vorher, neu: (1.5, termin)})
        self.nein(self.anfragen(), "nichts_zu_schaetzen")

    def test_der_alte_sprint_bleibt_auch_gegen_den_t_po_stehen(self):
        self.neuschnitt()
        termin = self.sitzung_einig(self.p)
        with self.als("a1-po"):
            self.nein(planung.sprint_schaetzen(next(iter(self.vorher)), 9.0, termin), "planung_nicht_in_phase_teams")
        self.assertEqual(self.sprints(), self.vorher)


class Uebernahme(test_aussen.AussenTest):
    """`aussen._uebernahme_quelle` und der Anfang von `aussen_uebernehmen`; das Schreiben in den Arbeitsbaum prüft test_aussen.Uebernehmen."""

    def setUp(self):
        super().setUp()
        self.feature = self.feature_bereit()
        self.alt = self.story_bereit(self.feature, freigeben=False)
        self.neu = self.story_bereit(self.feature)
        with self.als("a1-autor-1"):
            self.fence = self.ok(backlog.ziehen(self.neu))["fence"]
        self.schritt = self.ok(self.anlegen("a1-po", self.alt))["id"]

    def abschliessen(self, kennung):
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, [self.datei("folge.txt", b"Inhalt\n")], "fertig"))

    def uebernehmen(self, kennung, datei="folge.txt", ziel=None):
        with self.als("a1-autor-1"):
            return aussen.aussen_uebernehmen(kennung, datei, self.neu, self.fence, ziel or "ausserhalb")

    def test_ergebnis_der_geschwisterstory(self):
        self.abschliessen(self.schritt)
        with kern.lesen() as db:
            self.assertEqual(aussen._uebernahme_quelle(db, self.schritt, "folge.txt", self.eintrag(self.neu))["datei"], "folge.txt")
        # Die Quelle ist zulässig: Es scheitert erst am Ziel, nicht mehr am Bezug.
        self.nein(self.uebernehmen(self.schritt), "ziel_")

    def test_auch_nach_dem_verwerfen_der_alten_story(self):
        self.abschliessen(self.schritt)
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", self.alt, "neu geschnitten"))
        with kern.lesen() as db:
            self.assertEqual(aussen._uebernahme_quelle(db, self.schritt, "folge.txt", self.eintrag(self.neu))["datei"], "folge.txt")

    def test_offener_schritt_und_unbekannte_datei_bleiben_verweigert(self):
        self.nein(self.uebernehmen(self.schritt), "status_falsch")
        self.abschliessen(self.schritt)
        self.nein(self.uebernehmen(self.schritt, "fehlt.txt"), "datei_unbekannt")

    def test_bezug_fremd(self):
        """Pflicht-Negativtest bezug_fremd: anderes Feature, Story eines anderen Features und fremdes Ziel bleiben verweigert."""
        self.abschliessen(self.schritt)
        ziel = self.eintrag(self.feature)["parent"]
        self.umhaengen()
        self.assertEqual(self.eintrag("F-90")["parent"], ziel)
        self.nein(self.uebernehmen(self.schritt), "bezug_fremd")
        for bezug in ("F-90", "Z-90"):
            with kern.transaktion() as db:
                db.execute("UPDATE aussenschritte SET bezug = ? WHERE id = ?", (bezug, self.schritt))
            self.nein(self.uebernehmen(self.schritt), "bezug_fremd")

    def umhaengen(self):
        with kern.transaktion() as db:  # ein zweites Feature desselben Ziels, die alte Story gehört dorthin
            spalten = [z["name"] for z in db.execute("PRAGMA table_info(eintraege)")]
            zeile = {**self.eintrag(self.feature), "id": "F-90"}
            db.execute(f"INSERT INTO eintraege ({', '.join(spalten)}) VALUES ({', '.join('?' * len(spalten))})", [zeile[s] for s in spalten])
            db.execute("UPDATE eintraege SET parent = 'F-90' WHERE id = ?", (self.alt,))

    git = test_aussen.Uebernehmen.git

    def arbeitsbaum(self):
        repo = self.home / "produkte" / "web"
        repo.mkdir(parents=True, exist_ok=True)
        (repo / "README.md").write_text("Probe\n", encoding="utf-8")
        self.git(repo, "init", "--quiet", "-b", "main")
        self.git(repo, "add", "-A")
        self.git(repo, *test_aussen.GIT_ICH, "commit", "--quiet", "-m", "Start")
        with self.als("a1-autor-1"):
            return self.home / self.ok(backlog.arbeitsbaum_anlegen(self.neu, self.fence, "web"))["ordner"]

    def uebernahmen(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM aussen_uebernahmen ORDER BY rowid"))

    def test_uebernahme_geht_bis_in_den_arbeitsbaum(self):
        self.abschliessen(self.schritt)
        baum, ziel = self.arbeitsbaum(), f"werkstatt/{self.neu}/web/folge.txt"
        daten = self.ok(self.uebernehmen(self.schritt, ziel=ziel))
        self.assertEqual((baum / "folge.txt").read_bytes(), b"Inhalt\n")
        zeile, = self.uebernahmen()
        self.assertEqual((zeile["id"], zeile["aussenschritt"], zeile["datei"], zeile["story"], zeile["ziel"], zeile["sha256"], zeile["agent"]),
                         (daten["id"], self.schritt, "folge.txt", self.neu, ziel, hashlib.sha256(b"Inhalt\n").hexdigest(), "a1-autor-1"))
        self.assertEqual(self.zeile(self.schritt)["bezug"], self.alt, "der Bezug ist die Geschwisterstory")
        self.assertEqual(self.letzter("aussen.uebernehmen")["daten"]["story"], self.neu)

    def test_die_zweite_pruefung_unter_der_sperre_gilt(self):
        """Wechselt die alte Story zwischen Lesen und Schreiben das Feature, schreibt die Übernahme nichts."""
        self.abschliessen(self.schritt)
        baum, echt = self.arbeitsbaum(), aussen._ablage_lesen

        def lesen(*args):
            daten = echt(*args)
            self.umhaengen()
            return daten

        with mock.patch.object(aussen, "_ablage_lesen", lesen):
            self.nein(self.uebernehmen(self.schritt, ziel=f"werkstatt/{self.neu}/web/folge.txt"), "bezug_fremd")
        self.assertFalse((baum / "folge.txt").exists())
        self.assertEqual(self.uebernahmen(), [])


if __name__ == "__main__":
    unittest.main()
