"""S-437 (SV-15, Liste nach G-2 soweit in Etappe 3 gebaut): feste Liste des Planinhalts im Modell, Plan-Hash und Eingabepaket genau darüber, Weigerung eines
Planantrags ohne einen Teil."""
import copy
import hashlib
import json
import tempfile
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest, kleines_modell, schreibe_json

import backlog
import freigabe
import kern
import planpruefer
import planung

TEILE = ("features", "stories", "kriterien", "traegt", "pflichttestlisten", "zurueckstellungsliste", "budget", "geplante_knoten", "go_schritte",
         "messbefehle", "auswertungsskript")
LEER_ZULAESSIG = ("zurueckstellungsliste", "go_schritte")


class PlanInhalt(FirmaTest):
    """Eine Planung in der Vorlage, über die echten Verben."""

    def setUp(self):
        super().setUp()
        self.story = self.story_bereit(freigeben=False, pruefung="unittest")
        self.p = self.planung_von(self.story)["id"]
        self.teams_fertig(self.p)

    def inhalt(self):
        with kern.lesen() as db:
            return planung.planinhalt(db, self.p)

    def hashwert(self):
        with kern.lesen() as db:
            return planung.plan_hash(db, self.p)["sha256"]

    def sql(self, befehl, *werte):
        with kern.transaktion() as db:
            self.assertGreater(db.execute(befehl, werte).rowcount, 0, befehl)

    def beantragen(self):
        with self.als("stabs-agent"):
            return freigabe.freigabe_anfragen("planung", "P", "w", "r", "rb", "n", {"planung": self.p})

    def test_planinhalt_liste(self):
        teile = planpruefer.planinhalt_teile()
        self.assertEqual(tuple(teile), TEILE)
        self.assertEqual(tuple(t for t, leer in teile.items() if leer), LEER_ZULAESSIG)
        inhalt = self.inhalt()
        self.assertEqual(tuple(inhalt), TEILE)
        for teil in TEILE:
            with self.subTest(teil=teil):
                self.assertEqual(not inhalt[teil], teil in LEER_ZULAESSIG)
        story = next(s for s in inhalt["stories"] if s["id"] == self.story)
        self.assertLessEqual({"kanten", "aendert", "braucht", "erzeugt"}, set(story))
        self.assertIn({"art": "story", "id": self.story}, [{k: n.get(k) for k in ("art", "id")} for n in inhalt["geplante_knoten"]])
        skript = planung.PRODUKT_WURZEL / "operator" / "werkzeuge" / "auswertung.py"
        self.assertEqual(inhalt["auswertungsskript"]["sha256"], hashlib.sha256(skript.read_bytes()).hexdigest())
        # Negativ: Die Datei im Modell allein entfernt keinen Teil, ergänzt keinen und erlaubt keinen weiteren leeren.
        daten = json.loads(planpruefer.PLANINHALT_DATEI.read_text(encoding="utf-8"))
        ohne, leer, doppelt = copy.deepcopy(daten), copy.deepcopy(daten), copy.deepcopy(daten)
        del ohne["teile"][0]
        leer["teile"][0]["leer_zulaessig"] = True
        doppelt["teile"][1] = doppelt["teile"][0]
        for falsch in (ohne, leer, doppelt, {"version": 1}, []):
            with self.assertRaises(kern.Verweigert) as fehler:
                planpruefer.planinhalt_teile(falsch)
            self.assertEqual(fehler.exception.grund, "planinhalt_liste_ungueltig")

    def test_planhash_je_teil(self):
        """Eine Änderung in jedem Teil ändert den Teil und den Hash; der Hash ist der sha256 über genau den Planinhalt."""
        geprueft = []

        def aendert(teil, tun):
            vorher, alt = self.inhalt(), self.hashwert()
            tun()
            nachher, neu = self.inhalt(), self.hashwert()
            with self.subTest(teil=teil):
                self.assertNotEqual(nachher[teil], vorher[teil])
                self.assertNotEqual(neu, alt)
                roh = json.dumps(nachher, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                self.assertEqual(neu, hashlib.sha256(roh).hexdigest())
            geprueft.append(teil)

        inhalt = self.inhalt()
        feature, ziel = inhalt["features"][0]["id"], inhalt["budget"][0]["ziel"]
        aendert("features", lambda: self.sql("UPDATE eintraege SET was = 'anders' WHERE id = ?", feature))
        aendert("stories", lambda: self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story))
        aendert("kriterien", lambda: self.sql("UPDATE kriterien SET stufe = 'kann' WHERE eintrag = ?", self.story))
        aendert("pflichttestlisten", lambda: self.sql("UPDATE kriterien SET messbar = 'Pflichttest test_neu grün' WHERE eintrag = ?", ziel))
        self.assertEqual(self.inhalt()["pflichttestlisten"], [{"kriterium": f"{ziel}:k1", "tests": ["test_neu"]}])
        aendert("zurueckstellungsliste", lambda: self.sql(
            "INSERT INTO kriterium_zurueckgestellt (planung, kriterium, grund, mensch, ts) VALUES (?, ?, 'später', 'gruender', ?)", self.p, f"{ziel}:k1", kern.jetzt_iso()))
        aendert("budget", lambda: self.sql("UPDATE ziel_budgets SET betrag_eur = betrag_eur + 1 WHERE planung = ?", self.p))
        aendert("geplante_knoten", lambda: self.sql("UPDATE sprints SET schaetzung_h = schaetzung_h + 1 WHERE planung = ?", self.p))
        aendert("go_schritte", lambda: self.sql(
            "INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
            "VALUES ('AS-900', 'go', ?, 'z', 'e', 'gruender', 'p', '[]', ?, 'anfrage', 'a1-po', ?)", self.story, "a" * 64, kern.jetzt_iso()))
        # Negativ: Der Status eines Außenschritts oder Eintrags zählt nicht.
        stand = self.hashwert()
        self.sql("UPDATE aussenschritte SET status = 'in_arbeit' WHERE id = 'AS-900'")
        self.sql("UPDATE eintraege SET status = 'gezogen' WHERE id = ?", self.story)
        self.assertEqual(self.hashwert(), stand)

        def befehl():
            modell = kleines_modell()
            next(e for e in modell["platforms"]["pruefungen"] if e["id"] == "unittest")["befehl"] = ["python3", "-m", "unittest", "discover", "-s", "tests/schmal"]
            schreibe_json(self.home / "laufzeit" / "modell.json", modell)

        aendert("messbefehle", befehl)
        aendert("traegt", lambda: self.sql("DELETE FROM kriterium_traeger WHERE eintrag = ?", self.story))
        with tempfile.TemporaryDirectory() as ordner:
            skript = Path(ordner) / planung.AUSWERTUNGSSKRIPT
            skript.parent.mkdir(parents=True)
            skript.write_text("# anders\n", encoding="utf-8")
            patcher = mock.patch.object(planung, "PRODUKT_WURZEL", Path(ordner))
            self.addCleanup(patcher.stop)
            aendert("auswertungsskript", patcher.start)
        self.assertEqual(sorted(geprueft), sorted(TEILE))

    def test_pflichttestliste_sammelt_ueber_die_traeger(self):
        texte = {"Z-1:k1": ("ziel", "Pflichttest test_oben grün; Datei tests/test_datei.py zählt nicht"),
                 "F-1:k1": ("feature", "test_feature zählt nicht"),
                 "S-1:k1": ("story", "tests/unit/test_x.py::Klasse::test_unten und test_planinhalt.py"),
                 "S-2:k1": ("story", "test_fremd")}
        traeger = [("F-1", "k1", "Z-1:k1"), ("S-1", "k1", "F-1:k1")]
        self.assertEqual(planung._pflichttestlisten(["Z-1:k1"], texte, traeger),
                         [{"kriterium": "Z-1:k1", "tests": ["test_oben", "tests/unit/test_x.py::Klasse::test_unten"]}])

    def test_eingabepaket_gleich_planinhalt(self):
        ziel = self.inhalt()["budget"][0]["ziel"]
        self.sql("INSERT INTO kriterium_zurueckgestellt (planung, kriterium, grund, mensch, ts) VALUES (?, ?, 'später', 'gruender', ?)",
                 self.p, f"{ziel}:k1", kern.jetzt_iso())
        with kern.lesen() as db:
            paket = planung.eingabepaket(db, self.p)
        self.assertEqual({k: w for k, w in paket.items() if k != "beilage"}, {"planung": self.p, "plan_hash": self.hashwert(), "planinhalt": self.inhalt()})
        self.assertEqual(paket["beilage"]["version"], 1)  # S-1677: die Beilage liegt daneben
        self.assertEqual(paket["planinhalt"]["zurueckstellungsliste"], [{"kriterium": f"{ziel}:k1", "grund": "später"}])
        self.assertEqual(paket["plan_hash"], planung._sha256_kanonisch(paket["planinhalt"]))
        antrag = self.ok(self.beantragen())["id"]
        with self.als("stabs-agent"):
            self.assertEqual(self.ok(freigabe.freigabe_status(antrag))["gegenstand"]["plan_hash"], paket["plan_hash"])

    def test_planantrag_ohne_teil_verweigert(self):
        echt = planung.planinhalt

        def ohne(teil, wegnehmen):
            def inhalt(db, kennung, m=None):
                daten = echt(db, kennung, m)
                if wegnehmen:
                    del daten[teil]
                else:
                    daten[teil] = type(daten[teil])()
                return daten
            return mock.patch.object(planung, "planinhalt", inhalt)

        for teil in TEILE:  # jeder Teil muss vorhanden sein, alle außer zwei auch gefüllt
            for wegnehmen in ((True,) if teil in LEER_ZULAESSIG else (True, False)):
                with self.subTest(teil=teil, wegnehmen=wegnehmen), ohne(teil, wegnehmen):
                    antwort = self.nein(self.beantragen(), f"planinhalt_fehlt:{teil}")
                    self.assertEqual(antwort["daten"]["teile"], [teil], antwort)
        self.assertEqual(self.planung_von(self.story)["status"], "vorlage")
        # Leer zulässig sind nur die Zurückstellungsliste und die go-Schritte: Beide sind hier leer, der Antrag geht.
        self.assertEqual([self.inhalt()[teil] for teil in LEER_ZULAESSIG], [[], []])
        self.ok(self.beantragen())

    def test_planantrag_ohne_budget_oder_skript_verweigert_ohne_attrappe(self):
        with tempfile.TemporaryDirectory() as ordner, mock.patch.object(planung, "PRODUKT_WURZEL", Path(ordner)):
            self.nein(self.beantragen(), "planinhalt_fehlt:auswertungsskript")
        self.sql("DELETE FROM ziel_budgets WHERE planung = ?", self.p)
        self.nein(self.beantragen(), "planinhalt_fehlt:budget")
        # Eine Planung aus dem Bestand bleibt beantragbar.
        self.sql("UPDATE planungen SET story_vorlage = 'alt' WHERE id = ?", self.p)
        self.ok(self.beantragen())

    def test_planantrag_ohne_traegt_verweigert(self):
        self.sql("UPDATE planungen SET abdeckung = 'hinweis' WHERE id = ?", self.p)  # sonst hält schon die Zielkette (abdeckung_fehlt)
        with kern.transaktion() as db:
            db.execute("DELETE FROM kriterium_traeger")
        self.nein(self.beantragen(), "planinhalt_fehlt:traegt")
