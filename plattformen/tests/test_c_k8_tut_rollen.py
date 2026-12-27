"""Z-40 k8, S-578 (G-57 mit R-3 Teil C-E3, R-3/R-4, Q-Begriff-bauend): Der T-UT hat die Rolle `bauend` und Skills, als Daten ohne Rechtewirkung
(`hr.tut`, `hr.tut_rolle`, `hr.tut_skills`). Skills sind die vorhandenen `faehigkeiten`. Die Mitwirkung (`test_mitwirkend_rolle`, `test_mitwirkung_im_tut`)
baut S-579 (H-13): zweite Rolle `mitwirkend` im T-UT, ebenfalls Datum ohne Rechtewirkung. Das Kapazitätsmodell (`test_kapazitaet_mit_mitwirkung`) baut S-580 (D-13):
`hr.tut_kapazitaet` zählt je T-UT die gehaltenen Stories als gebaut und die Mitwirkung je Story (vom Aufrufer genannt) als mitgewirkt, Gewicht je Beitrag als Datum
ohne Wert, nur Anzeige, keine Sperre (Nachbesserung S-580, Befund 1: nicht mehr nach der heutigen Rolle des Halters).

Dateiname in test_[a-j]*.py (Suite org-plattform)."""
import copy

from hilfe import FirmaTest

import hr
import kern


class TutRollen(FirmaTest):
    def modell(self):
        return copy.deepcopy(kern.modell())

    def verweigert(self, grund, funktion, *argumente):
        with self.assertRaises(kern.Verweigert) as fehler:
            funktion(*argumente)
        self.assertEqual(fehler.exception.grund, grund)
        return fehler.exception

    def test_bauend_rolle(self):
        """k1 (G-57, R-3/R-4): Jeder T-UT hat die Rolle `bauend`, ohne Feld als Standard und mit Feld `tut_rolle: bauend` am Agenten."""
        m = self.modell()
        self.assertIn("bauend", hr.TUT_ROLLEN)
        for agent in ("a1-autor-1", "a1-autor-2", "q1-controller-1"):
            with self.subTest(agent=agent):
                self.assertEqual(hr.tut_rolle(agent, m), "bauend")
        self.assertEqual([(e["agent"], e["rolle"]) for e in hr.tut("A1", m)], [("a1-autor-1", "bauend"), ("a1-autor-2", "bauend")])
        m["agents"]["a1-autor-2"]["tut_rolle"] = "bauend"
        self.assertEqual(hr.tut_rolle("a1-autor-2", m), "bauend")

    def test_skills_im_tut(self):
        """k1 (G-57): Skills des T-UT sind seine `faehigkeiten`, am Agenten vor dem Blueprint, ohne Dubletten; ohne Fähigkeiten eine leere Liste."""
        m = self.modell()
        self.assertEqual(hr.tut("A1", m), [{"agent": "a1-autor-1", "rolle": "bauend", "skills": ["cap.spec.write"]},
                                           {"agent": "a1-autor-2", "rolle": "bauend", "skills": ["cap.spec.write"]}])
        self.assertEqual(hr.tut("Q1", m), [{"agent": "q1-controller-1", "rolle": "bauend", "skills": []}])
        m["agents"]["a1-autor-2"]["faehigkeiten"] = ["cap.review", "cap.spec.write", "cap.review"]
        self.assertEqual(hr.tut_skills("a1-autor-2", m), ["cap.review", "cap.spec.write"])
        self.assertEqual(hr.tut_skills("a1-autor-1", m), ["cap.spec.write"])
        self.assertEqual(hr.tut("A1", m)[1]["skills"], ["cap.review", "cap.spec.write"])

    def test_s578_begriff_bauend(self):
        """Q-Begriff-bauend: Der Wert heißt in Code und Daten `bauend`."""
        self.assertEqual(hr.TUT_ROLLE_STANDARD, "bauend")
        self.assertEqual({e["rolle"] for e in hr.tut("A1", self.modell())}, {"bauend"})

    def test_s578_archivierter_agent_ist_kein_tut(self):
        m = self.modell()
        m["agents"]["a1-autor-2"]["status"] = "archiviert"
        self.assertEqual([e["agent"] for e in hr.tut("A1", m)], ["a1-autor-1"])
        self.verweigert("kein_tut", hr.tut_rolle, "a1-autor-2", m)
        self.verweigert("kein_tut", hr.tut_skills, "a1-autor-2", m)

    def test_s578_negativ_kein_tut(self):
        """PO, AM, Stab, Architekt und Prüfzelle sind kein T-UT; unbekannte Kennungen verweigern `agent_unbekannt`."""
        m = self.modell()
        for agent in ("a1-po", "a1-teamcoach", "stabs-agent", "unternehmensarchitekt", "qs-pruefer-1", "einheit-a-po"):
            with self.subTest(agent=agent):
                self.verweigert("kein_tut", hr.tut_rolle, agent, m)
                self.verweigert("kein_tut", hr.tut_skills, agent, m)
        for agent in ("niemand", "", None, 7, ["a1-autor-1"]):
            with self.subTest(agent=agent):
                self.verweigert("agent_unbekannt", hr.tut_rolle, agent, m)
        m["agents"]["a1-autor-1"]["team"] = "Q1"
        self.verweigert("kein_tut", hr.tut_rolle, "a1-autor-1", m)

    def test_s578_negativ_rolle_unbekannt(self):
        for wert in ("pruefend", "", "Bauend", None, 1, ["bauend"]):
            with self.subTest(wert=wert):
                m = self.modell()
                m["agents"]["a1-autor-1"]["tut_rolle"] = wert
                fehler = self.verweigert("tut_rolle_unbekannt", hr.tut_rolle, "a1-autor-1", m)
                self.assertEqual(fehler.daten["erlaubt"], list(hr.TUT_ROLLEN))
                self.verweigert("tut_rolle_unbekannt", hr.tut, "A1", m)

    def test_s578_negativ_skills_ungueltig(self):
        for wert in ("cap.spec.write", [""], ["  "], [3], {"cap.spec.write": True}):
            with self.subTest(wert=wert):
                m = self.modell()
                m["agents"]["a1-autor-1"]["faehigkeiten"] = wert
                self.verweigert("skills_ungueltig", hr.tut_skills, "a1-autor-1", m)
                self.verweigert("skills_ungueltig", hr.tut, "A1", m)

    def test_s578_negativ_team_unbekannt(self):
        m = self.modell()
        for team in ("X9", "", None, 1):
            with self.subTest(team=team):
                self.verweigert("team_unbekannt", hr.tut, team, m)

    def test_s578_ohne_rechtewirkung(self):
        """Rolle und Skills sind Daten: kein Werkzeug, und Profil, Rechte und Tabu des Agenten bleiben gleich."""
        namen = {w.__name__ for w in hr.WERKZEUGE}
        for name in ("tut", "tut_rolle", "tut_skills"):
            self.assertNotIn(name, namen)
        m = self.modell()
        daten = m["agents"]["a1-autor-1"]
        vorher = (kern.profil_von(daten, m), kern.recht(daten, "delegate.task.claim", m), kern.recht(daten, "cap.review", m))
        daten["faehigkeiten"] = ["cap.review"]
        daten["tut_rolle"] = "bauend"
        self.assertEqual(hr.tut_skills("a1-autor-1", m), ["cap.review"])
        self.assertEqual((kern.profil_von(daten, m), kern.recht(daten, "delegate.task.claim", m), kern.recht(daten, "cap.review", m)), vorher)
        self.assertEqual(vorher[1:], (True, False))

    # --- S-579 (H-13): Mitwirkung im T-UT ------------------------------------------------------------------------------------------

    def test_mitwirkend_rolle(self):
        """k8 (H-13): Der T-UT kennt neben `bauend` die Rolle `mitwirkend`. Sie gilt mit Feld `tut_rolle: mitwirkend` am Agenten, ohne Feld bleibt es `bauend`."""
        self.assertEqual(hr.TUT_ROLLEN, ("bauend", "mitwirkend"))
        self.assertEqual(hr.TUT_ROLLE_MITWIRKEND, "mitwirkend")
        self.assertEqual(hr.TUT_ROLLE_STANDARD, "bauend")
        m = self.modell()
        m["agents"]["a1-autor-2"]["tut_rolle"] = "mitwirkend"
        self.assertEqual(hr.tut_rolle("a1-autor-2", m), "mitwirkend")
        self.assertEqual(hr.tut_rolle("a1-autor-1", m), "bauend")
        m["agents"]["q1-controller-1"]["tut_rolle"] = "mitwirkend"
        self.assertEqual(hr.tut("Q1", m), [{"agent": "q1-controller-1", "rolle": "mitwirkend", "skills": []}])
        m["agents"]["a1-autor-2"]["tut_rolle"] = "bauend"
        self.assertEqual(hr.tut_rolle("a1-autor-2", m), "bauend")

    def test_mitwirkung_im_tut(self):
        """k1 (H-13): Die Mitwirkung gilt im T-UT. Ein mitwirkender Agent steht mit Rolle und Skills im T-UT seines Teams, neben den bauenden; ein Team kann
        auch nur Mitwirkende haben. Außerhalb des T-UT (T-PO, T-AM, Stab, Architekt, Prüfzelle, E-PO, fremdes Team) gilt sie nicht: `kein_tut`."""
        m = self.modell()
        m["agents"]["a1-autor-2"]["tut_rolle"] = "mitwirkend"
        m["agents"]["a1-autor-2"]["faehigkeiten"] = ["cap.review"]
        self.assertEqual(hr.tut("A1", m), [{"agent": "a1-autor-1", "rolle": "bauend", "skills": ["cap.spec.write"]},
                                           {"agent": "a1-autor-2", "rolle": "mitwirkend", "skills": ["cap.review"]}])
        self.assertEqual(hr.tut_skills("a1-autor-2", m), ["cap.review"])
        self.assertEqual([e["agent"] for e in hr.tut("A1", m) if e["rolle"] == hr.TUT_ROLLE_MITWIRKEND], ["a1-autor-2"])
        m["agents"]["a1-autor-1"]["tut_rolle"] = "mitwirkend"
        self.assertEqual({e["rolle"] for e in hr.tut("A1", m)}, {"mitwirkend"})
        for agent in ("a1-po", "a1-teamcoach", "stabs-agent", "unternehmensarchitekt", "qs-pruefer-1", "einheit-a-po"):
            with self.subTest(agent=agent):
                m["agents"][agent]["tut_rolle"] = "mitwirkend"
                self.verweigert("kein_tut", hr.tut_rolle, agent, m)
                self.verweigert("kein_tut", hr.tut_skills, agent, m)
        m["agents"]["a1-autor-2"]["team"] = "Q1"
        self.verweigert("kein_tut", hr.tut_rolle, "a1-autor-2", m)

    def test_s579_negativ_mitwirkend_nur_genau_so(self):
        """Nur der Wert `mitwirkend` genau so. Andere Schreibweisen verweigern `tut_rolle_unbekannt` und nennen beide erlaubten Rollen."""
        for wert in ("Mitwirkend", " mitwirkend", "mitwirkend ", "mitwirken", "mitwirkend,bauend", ["mitwirkend"]):
            with self.subTest(wert=wert):
                m = self.modell()
                m["agents"]["a1-autor-1"]["tut_rolle"] = wert
                fehler = self.verweigert("tut_rolle_unbekannt", hr.tut_rolle, "a1-autor-1", m)
                self.assertEqual(fehler.daten["erlaubt"], ["bauend", "mitwirkend"])
                self.verweigert("tut_rolle_unbekannt", hr.tut, "A1", m)

    def test_s579_negativ_archivierter_mitwirkender_ist_kein_tut(self):
        m = self.modell()
        for agent in ("a1-autor-1", "a1-autor-2"):
            m["agents"][agent]["tut_rolle"] = "mitwirkend"
        m["agents"]["a1-autor-2"]["status"] = "archiviert"
        self.assertEqual(hr.tut("A1", m), [{"agent": "a1-autor-1", "rolle": "mitwirkend", "skills": ["cap.spec.write"]}])
        self.verweigert("kein_tut", hr.tut_rolle, "a1-autor-2", m)
        self.verweigert("kein_tut", hr.tut_skills, "a1-autor-2", m)

    def test_s579_mitwirkend_ohne_rechtewirkung(self):
        """Auch `mitwirkend` ist Datum: kein Werkzeug, und Profil, Modell, Rechte und Skills des Agenten bleiben gleich."""
        self.assertEqual({w.__name__ for w in hr.WERKZEUGE if "mitwirk" in w.__name__}, set())
        m = self.modell()
        daten = m["agents"]["a1-autor-1"]
        def stand():
            return (kern.profil_von(daten, m), kern.modell_von(daten, m), kern.recht(daten, "delegate.task.claim", m), kern.recht(daten, "cap.review", m),
                    hr.tut_skills("a1-autor-1", m))
        vorher = stand()
        daten["tut_rolle"] = "mitwirkend"
        self.assertEqual(hr.tut_rolle("a1-autor-1", m), "mitwirkend")
        self.assertEqual(stand(), vorher)
        self.assertEqual(vorher[2:], (True, False, ["cap.spec.write"]))

    # --- S-580 (D-13): Kapazitätsmodell mit Mitwirkung ------------------------------------------------------------------------------

    @staticmethod
    def _s580_story(kennung, halter, status="in_arbeit", team="A1"):
        return {"id": kennung, "team": team, "status": status, "claim_agent": halter}

    def _s580_stories(self):
        """S-1 und S-2 hält a1-autor-1 (S-2 abgenommen, S-1 doppelt), S-3 a1-autor-2; S-4 ist verworfen, S-5 hält der T-PO, S-6 niemand, S-7 ist fremd."""
        return [self._s580_story("S-1", "a1-autor-1"), self._s580_story("S-2", "a1-autor-1", "abgenommen"), self._s580_story("S-3", "a1-autor-2", "gezogen"),
                self._s580_story("S-4", "a1-autor-2", "verworfen"), self._s580_story("S-5", "a1-po"), self._s580_story("S-6", None, "bereit"),
                self._s580_story("S-7", "a1-autor-1", team="Q1"), self._s580_story("S-1", "a1-autor-1")]

    @staticmethod
    def _s580_mitwirkung():
        """Nachbesserung S-580 (Befund 1): Mitwirkung je Story. a1-autor-2 wirkt an S-1 und S-6 mit; S-2 nennt den Halter selbst (zählt nur als gebaut), S-4 ist
        verworfen, S-5 nennt den T-PO, S-7 ist fremd, S-99 liegt außerhalb des Ausschnitts: Diese zählen nicht."""
        return {"S-1": ["a1-autor-2", "a1-autor-2"], "S-6": ("a1-autor-2",), "S-2": ["a1-autor-1"], "S-4": ["a1-autor-2"], "S-5": ["a1-po"],
                "S-7": ["a1-autor-2"], "S-99": ["a1-autor-2"]}

    def test_kapazitaet_mit_mitwirkung(self):
        """k1 (D-13): Das Kapazitätsmodell rechnet je T-UT gebaute und mitgewirkte Stories. Gebaut ist, was er hält (ein Claim ist seit S-604 immer Bauen, auch ein
        Altclaim eines heute Mitwirkenden: S-3), mitgewirkt, woran er laut Mitwirkung je Story mitwirkt, ohne sie zu halten. Das Gewicht je Beitrag ist Datum
        (`platforms.tut_kapazitaet_gewicht`): ohne Wert nur Anzeige, mit Wert die Last je T-UT und Team, nie eine Sperre."""
        m = self.modell()
        m["agents"]["a1-autor-2"]["tut_rolle"] = "mitwirkend"
        k = hr.tut_kapazitaet("A1", m, self._s580_stories(), self._s580_mitwirkung())
        self.assertEqual(k, {"team": "A1",
                             "tut": [{"agent": "a1-autor-1", "rolle": "bauend", "gebaut": 2, "mitgewirkt": 0, "stories": 2, "last": None},
                                     {"agent": "a1-autor-2", "rolle": "mitwirkend", "gebaut": 1, "mitgewirkt": 2, "stories": 3, "last": None}],
                             "gebaut": 3, "mitgewirkt": 2, "mitwirkung_erfasst": True, "gewicht": {"bauend": None, "mitwirkend": None}, "last": None,
                             "sperre": False})
        m["platforms"]["tut_kapazitaet_gewicht"] = {"bauend": 1, "mitwirkend": 0.5}
        k = hr.tut_kapazitaet("A1", m, self._s580_stories(), self._s580_mitwirkung())
        self.assertEqual([(z["agent"], z["rolle"], z["gebaut"], z["mitgewirkt"], z["last"]) for z in k["tut"]],
                         [("a1-autor-1", "bauend", 2, 0, 2), ("a1-autor-2", "mitwirkend", 1, 2, 2.0)])
        self.assertEqual((k["gebaut"], k["mitgewirkt"], k["gewicht"], k["last"], k["sperre"]), (3, 2, {"bauend": 1, "mitwirkend": 0.5}, 4.0, False))

    def test_s580_rolle_bestimmt_gebaut_oder_mitgewirkt(self):
        """Nachbesserung S-580 (Befund 1): Nicht die heutige Rolle des Halters, sondern der Beitrag an der Story bestimmt gebaut oder mitgewirkt. Dieselben
        Stories und dieselbe Mitwirkung zählen gleich, ob beide T-UT bauend oder beide mitwirkend sind; die Rolle steht nur als Anzeige in der Zeile."""
        m = self.modell()
        bauend = hr.tut_kapazitaet("A1", m, self._s580_stories(), self._s580_mitwirkung())
        self.assertEqual({z["rolle"] for z in bauend["tut"]}, {"bauend"})
        for agent in ("a1-autor-1", "a1-autor-2"):
            m["agents"][agent]["tut_rolle"] = "mitwirkend"
        mitwirkend = hr.tut_kapazitaet("A1", m, self._s580_stories(), self._s580_mitwirkung())
        self.assertEqual({z["rolle"] for z in mitwirkend["tut"]}, {"mitwirkend"})
        for k in (bauend, mitwirkend):
            self.assertEqual((k["gebaut"], k["mitgewirkt"]), (3, 2))
            self.assertEqual([(z["agent"], z["gebaut"], z["mitgewirkt"]) for z in k["tut"]], [("a1-autor-1", 2, 0), ("a1-autor-2", 1, 2)])

    def test_s580_ohne_wert_nur_anzeige(self):
        """Ohne Eintrag, mit None und mit None je Rolle: Zahlen ja, Last None, keine Sperre. Fehlt nur einem gezählten Beitrag der Wert, fehlt die Last dieses T-UT
        und des Teams."""
        for wert in ("fehlt", None, {}, {"bauend": None, "mitwirkend": None}):
            with self.subTest(wert=wert):
                m = self.modell()
                m["agents"]["a1-autor-2"]["tut_rolle"] = "mitwirkend"
                if wert != "fehlt":
                    m["platforms"]["tut_kapazitaet_gewicht"] = wert
                k = hr.tut_kapazitaet("A1", m, self._s580_stories(), self._s580_mitwirkung())
                self.assertEqual(k["gewicht"], {"bauend": None, "mitwirkend": None})
                self.assertEqual([(z["gebaut"], z["mitgewirkt"], z["last"]) for z in k["tut"]], [(2, 0, None), (1, 2, None)])
                self.assertEqual((k["gebaut"], k["mitgewirkt"], k["last"], k["sperre"]), (3, 2, None, False))
        m = self.modell()
        m["agents"]["a1-autor-2"]["tut_rolle"] = "mitwirkend"
        m["platforms"]["tut_kapazitaet_gewicht"] = {"bauend": 2}
        k = hr.tut_kapazitaet("A1", m, self._s580_stories(), self._s580_mitwirkung())
        self.assertEqual([z["last"] for z in k["tut"]], [4, None], "a1-autor-2 hat Mitwirkung ohne Wert")
        self.assertEqual((k["gewicht"], k["last"], k["sperre"]), ({"bauend": 2, "mitwirkend": None}, None, False))
        k = hr.tut_kapazitaet("A1", m, self._s580_stories())
        self.assertEqual([z["last"] for z in k["tut"]], [4, 2], "ohne Mitwirkung fehlt kein Wert")
        self.assertEqual(k["last"], 6)

    def test_s580_ausgelieferter_stand_ohne_wert(self):
        """Das ausgelieferte Modell setzt kein Gewicht (kein erfundener Wert): weder das Testmodell noch model/platforms.yaml hat den Schlüssel."""
        import re
        from hilfe import PLATTFORMEN_ORDNER
        self.assertEqual(hr.KAPAZITAET_GEWICHT, "tut_kapazitaet_gewicht")
        self.assertEqual(hr.kapazitaet_gewichte(self.modell()), {"bauend": None, "mitwirkend": None})
        pfad = PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml"
        text = pfad.read_text(encoding="utf-8") if pfad.exists() else ""  # ohne model/ (Paket) gilt nur das Testmodell; kein Überspringen
        self.assertIsNone(re.search(r"^\s*tut_kapazitaet_gewicht\s*:", text, re.MULTILINE))

    def test_s580_zeilen_der_datenbank(self):
        """Zeilen aus SQLite (`sqlite3.Row`) wie aus `eintraege` gehen wie Objekte."""
        import sqlite3
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE probe (id TEXT, team TEXT, status TEXT, claim_agent TEXT)")
        db.executemany("INSERT INTO probe VALUES (?, ?, ?, ?)", [(s["id"], s["team"], s["status"], s["claim_agent"]) for s in self._s580_stories()])
        m = self.modell()
        m["agents"]["a1-autor-2"]["tut_rolle"] = "mitwirkend"
        zeilen = db.execute("SELECT * FROM probe").fetchall()
        self.assertEqual(hr.tut_kapazitaet("A1", m, zeilen), hr.tut_kapazitaet("A1", m, self._s580_stories()))

    def test_s580_archivierter_und_leeres_team(self):
        """Ein archivierter Agent ist kein T-UT: Er hat keine Zeile, seine Stories zählen nicht. Ohne Stories ist alles 0."""
        m = self.modell()
        m["agents"]["a1-autor-2"]["status"] = "archiviert"
        k = hr.tut_kapazitaet("A1", m, self._s580_stories(), self._s580_mitwirkung())
        self.assertEqual([(z["agent"], z["stories"]) for z in k["tut"]], [("a1-autor-1", 2)])
        self.assertEqual((k["gebaut"], k["mitgewirkt"]), (2, 0), "auch die Mitwirkung des archivierten zählt nicht")
        k = hr.tut_kapazitaet("Q1", m, [])
        self.assertEqual(k["tut"], [{"agent": "q1-controller-1", "rolle": "bauend", "gebaut": 0, "mitgewirkt": 0, "stories": 0, "last": None}])
        self.assertEqual((k["gebaut"], k["mitgewirkt"], k["last"], k["sperre"]), (0, 0, None, False))
        m["platforms"]["tut_kapazitaet_gewicht"] = {"bauend": 1, "mitwirkend": 1}
        self.assertEqual(hr.tut_kapazitaet("Q1", m, ())["last"], 0)

    def test_s580_keine_sperre_ohne_rechtewirkung(self):
        """Die Rechnung ist kein Werkzeug und ändert nichts: auch mit Gewicht und vielen Stories keine Sperre, Rechte, Rolle und T-UT bleiben gleich."""
        namen = {w.__name__ for w in hr.WERKZEUGE}
        for name in ("tut_kapazitaet", "kapazitaet_gewichte"):
            self.assertNotIn(name, namen)
        m = self.modell()
        m["agents"]["a1-autor-2"]["tut_rolle"] = "mitwirkend"
        m["platforms"]["tut_kapazitaet_gewicht"] = {"bauend": 3, "mitwirkend": 2}
        daten = m["agents"]["a1-autor-2"]
        vorher = (kern.recht(daten, "delegate.task.claim", m), hr.tut("A1", m), copy.deepcopy(m))
        viele = [self._s580_story(f"S-{n}", "a1-autor-1") for n in range(1, 41)]
        k = hr.tut_kapazitaet("A1", m, viele, {s["id"]: ["a1-autor-2"] for s in viele})
        self.assertEqual((k["gebaut"], k["mitgewirkt"], k["last"], k["sperre"]), (40, 40, 200, False))
        self.assertEqual((kern.recht(daten, "delegate.task.claim", m), hr.tut("A1", m), m), vorher)
        self.assertTrue(vorher[0])

    def test_s580_negativ_gewicht_ungueltig(self):
        for wert in ("1", 1, ["bauend"], {"pruefend": 1}, {1: 1}, {"Bauend": 1}, {"bauend": 0}, {"bauend": -1}, {"bauend": True},
                     {"mitwirkend": "0.5"}, {"bauend": float("inf")}, {"bauend": float("nan")}, {"mitwirkend": [1]}):
            with self.subTest(wert=wert):
                m = self.modell()
                m["platforms"]["tut_kapazitaet_gewicht"] = wert
                fehler = self.verweigert("kapazitaet_gewicht_ungueltig", hr.tut_kapazitaet, "A1", m, self._s580_stories())
                self.assertEqual(fehler.daten["erlaubt"], ["bauend", "mitwirkend"])
                self.verweigert("kapazitaet_gewicht_ungueltig", hr.kapazitaet_gewichte, m)

    def test_s580_negativ_stories_ungueltig(self):
        for stories in (None, "S-1", {"id": "S-1"}, [{"id": "S-1"}], [{"id": "S-1", "team": "A1", "status": "bereit"}], ["S-1"], [None], [7]):
            with self.subTest(stories=stories):
                self.verweigert("stories_ungueltig", hr.tut_kapazitaet, "A1", self.modell(), stories)

    def test_s580_negativ_team_und_rolle(self):
        for team in ("X9", "", None, 1):
            with self.subTest(team=team):
                self.verweigert("team_unbekannt", hr.tut_kapazitaet, team, self.modell(), self._s580_stories())
        m = self.modell()
        m["agents"]["a1-autor-2"]["tut_rolle"] = "Mitwirkend"
        self.verweigert("tut_rolle_unbekannt", hr.tut_kapazitaet, "A1", m, self._s580_stories())

    # --- Nachbesserung S-580, Befund 1: Mitwirkung je Story statt Rolle des Halters ---------------------------------------------------

    def _s580_rolle_setzen(self, rollen):
        """`tut_rolle` je Agent im Modell der laufenden Firma (wie `test_c_k15_mitwirkend.rolle_setzen`)."""
        import json
        pfad = kern.modell_pfad()
        roh = json.loads(pfad.read_text(encoding="utf-8"))
        for agent in roh["agents"]:
            if agent["id"] in rollen:
                agent["tut_rolle"] = rollen[agent["id"]]
        pfad.write_text(json.dumps(roh), encoding="utf-8")

    @staticmethod
    def _s580_zeilen():
        with kern.lesen() as db:
            return db.execute("SELECT * FROM eintraege").fetchall()

    def test_s580_befund_altclaim_zaehlt_nicht_rueckwirkend_als_mitgewirkt(self):
        """Befund 1, Szenario 2, am echten Claim: a1-autor-1 zieht als bauender (`backlog.ziehen`), danach wird er mitwirkend. Die Story bleibt gebaut; bisher
        zählte sie mit der heutigen Rolle rückwirkend als mitgewirkt."""
        story, _ = self.story_gezogen("a1-autor-1")
        self._s580_rolle_setzen({"a1-autor-1": "mitwirkend"})
        m = kern.modell()
        self.assertEqual(hr.tut_rolle("a1-autor-1", m), "mitwirkend")
        k = hr.tut_kapazitaet("A1", m, self._s580_zeilen())
        self.assertEqual(k["tut"][0], {"agent": "a1-autor-1", "rolle": "mitwirkend", "gebaut": 1, "mitgewirkt": 0, "stories": 1, "last": None})
        self.assertEqual((k["gebaut"], k["mitgewirkt"]), (1, 0), story)

    def test_s580_befund_mitwirkung_ohne_claim_erscheint(self):
        """Befund 1, Szenario 1, am echten Claim: a1-autor-2 ist mitwirkend und darf nicht ziehen (`nur_bauend`); a1-autor-1 zieht als bauender. Die Mitwirkung
        von a1-autor-2 an dieser Story erscheint in der Kapazität; bisher blieb sie immer 0."""
        import backlog
        story = self.story_bereit()
        self._s580_rolle_setzen({"a1-autor-2": "mitwirkend"})
        with self.als("a1-autor-2"):
            self.nein(backlog.ziehen(story), "nur_bauend")
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))
        k = hr.tut_kapazitaet("A1", kern.modell(), self._s580_zeilen(), {story: ["a1-autor-2"]})
        self.assertEqual([(z["agent"], z["rolle"], z["gebaut"], z["mitgewirkt"], z["stories"]) for z in k["tut"]],
                         [("a1-autor-1", "bauend", 1, 0, 1), ("a1-autor-2", "mitwirkend", 0, 1, 1)])
        self.assertEqual((k["gebaut"], k["mitgewirkt"], k["mitwirkung_erfasst"]), (1, 1, True))

    def test_s580_befund_ohne_mitwirkung_nicht_erfasst(self):
        """Befund 1: Ohne Angabe der Mitwirkung (die Plattform hat keine Quelle dafür, OFFEN S-579) ist sie als nicht erfasst gekennzeichnet, nicht als 0 behauptet;
        der Halter zählt als gebaut, auch wenn er heute mitwirkend ist. Eine leere Angabe ist erfasst."""
        m = self.modell()
        m["agents"]["a1-autor-2"]["tut_rolle"] = "mitwirkend"
        k = hr.tut_kapazitaet("A1", m, self._s580_stories())
        self.assertEqual((k["gebaut"], k["mitgewirkt"], k["mitwirkung_erfasst"]), (3, 0, False))
        self.assertEqual(hr.tut_kapazitaet("A1", m, self._s580_stories(), {})["mitwirkung_erfasst"], True)

    def test_s580_befund_negativ_mitwirkung_ungueltig(self):
        """Befund 1: Die Mitwirkung ist {Story: [T-UT]}; alles andere verweigert `mitwirkung_ungueltig`, ohne etwas zu zählen."""
        for wert in ("S-1", ["S-1"], {"S-1": "a1-autor-2"}, {"S-1": [None]}, {"S-1": [""]}, {"S-1": [" "]}, {"": ["a1-autor-2"]}, {1: ["a1-autor-2"]},
                     {"S-1": {"a1-autor-2"}}, {"S-1": [7]}, {"S-1": None}):
            with self.subTest(wert=wert):
                self.verweigert("mitwirkung_ungueltig", hr.tut_kapazitaet, "A1", self.modell(), self._s580_stories(), wert)
