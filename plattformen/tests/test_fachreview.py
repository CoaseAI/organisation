"""Eintrag 040: Fachreview im Team. Richtung Gruender 2026-11-04: Security-Experte im Team, „um beim bauen schon ausgewogenere Ergebnisse zu bekommen“.
Zweiter echter Lauf: Das Produkt verlangt für src/core/a2a ein Security-Review, die Außenprüfung meldete das nur als Meinung (BF-1), niemand handelte."""
import json

from hilfe import kleines_modell, schreibe_json
from test_prueflauf import PRODUKT, PrueflaufTest

import backlog
import fachreview
import kern
import takt

REGEL = {"id": "security", "produkt": PRODUKT, "faehigkeit": "security_review", "pfade": ["src/sicher/*"], "quelle": ".claude/rules/trust-chain.md"}


def modell(faehig=("a1-autor-2",), regeln=(REGEL,)):
    m = kleines_modell()
    m["platforms"]["fachreviews"] = list(regeln)
    agenten = m["agents"] if isinstance(m["agents"], list) else list(m["agents"].values())
    for agent in agenten:
        if agent["id"] in faehig:
            agent["faehigkeiten"] = ["security_review"]
    schreibe_json(kern.modell_pfad(), m)


class FachreviewHilfe(PrueflaufTest):
    """Aufbau und Hilfen ohne Tests, damit `Pruefbefunde` die Tests von `Fachreview` nicht erbt."""

    def setUp(self):
        super().setUp()
        modell()
        self.produkt()

    def berichtet(self, dateien=None):
        story = self.story_bereit()
        ordner = self.berichten(story, dateien or {"src/sicher/a.py": "A = 1\n"})
        return story, ordner


class Fachreview(FachreviewHilfe):
    def test_pflicht_nur_auf_den_pfaden(self):
        story, _ = self.berichtet({"doku.md": "x\n"})
        self.assertIn(("team_pruefung", "a1-teamcoach", story), self.arbeit())
        with self.als("a1-autor-2"):
            self.nein(fachreview.fachreview_abgeben(story, "security", "ok"), "review_nicht_noetig")

    def test_review_vor_der_teampruefung_nie_vom_autor(self):
        story, _ = self.berichtet()
        self.assertIn(("fachreview", "a1-autor-2", story), self.arbeit())
        auftrag = next(a["auftrag"] for a in takt.faellige_arbeit()[0] if a["art"] == "fachreview")
        self.assertIn("fachreview_abgeben", auftrag)
        # Prüfung zu 049: a1-autor-2 hat das Profil umsetzung_text, also keine Shell. Der Auftrag nennt die geänderten Dateien statt `git diff`.
        self.assertIn(f"unter `werkstatt/{story}/{PRODUKT}/`: `src/sicher/a.py`", auftrag)
        self.assertNotIn("diff main...HEAD", auftrag)
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "fachreview_fehlt")
            self.nein(fachreview.fachreview_abgeben(story, "security", "ok"), "nur_team_mit_faehigkeit")
        with self.als("a1-autor-2"):
            self.nein(fachreview.fachreview_abgeben(story, "gibtsnicht", "ok"), "review_unbekannt")
            self.nein(fachreview.fachreview_abgeben(story, "security", "vielleicht"), "ergebnis_ungueltig")
            self.nein(fachreview.fachreview_abgeben(story, "security", "einwand"), "pflichtfeld_leer:befunde")
            self.ok(fachreview.fachreview_abgeben(story, "security", "ok"))
        modell(faehig=("a1-autor-1", "a1-autor-2"))
        with self.als("a1-autor-1"):
            self.nein(fachreview.fachreview_abgeben(story, "security", "ok"), "ersteller_prueft_nicht")
        self.assertIn(("team_pruefung", "a1-teamcoach", story), self.arbeit())
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        self.assertEqual(self.letzter("fachreview.abgeben")["daten"]["ergebnis"], "ok")

    def test_einwand_gibt_mit_befunden_zurueck(self):
        story, _ = self.berichtet()
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"]["rueckgabe_ursachen"] = [{"code": "fachreview_einwand", "ursache": "bau"}]  # S-660: wie model/platforms.yaml
        kern.modell_pfad().write_text(json.dumps(modell, ensure_ascii=False), encoding="utf-8")
        with self.als("a1-autor-2"):
            daten = self.ok(fachreview.fachreview_abgeben(story, "security", "einwand", "Medium: data ungeprüft, a.py:1, isinstance prüfen"))
        self.assertEqual(daten["status"], "zurueck")
        with kern.lesen() as db:
            self.assertEqual([z["ursache"] for z in db.execute("SELECT ursache FROM rueckgaben WHERE eintrag = ?", (story,))], ["bau"])
        self.assertEqual(self.letzter("backlog.zurueckgeben")["daten"]["ursache"], "bau")
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["status"], eintrag["runde"], eintrag["auto_rueckgaben"]), ("zurueck", 2, 0))
        with self.als("a1-autor-1"):
            gelesen = self.ok(backlog.lesen_voll(story))
        self.assertIn("data ungeprüft", gelesen["fachreviews"][0]["befunde"])
        with self.als("a1-autor-2"):
            self.nein(fachreview.fachreview_abgeben(story, "security", "ok"), "status_falsch")

    def test_neuer_commit_braucht_neues_review(self):
        story, ordner = self.berichtet()
        with self.als("a1-autor-2"):
            self.ok(fachreview.fachreview_abgeben(story, "security", "ok"))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET bericht_fertig = 0 WHERE id = ?", (story,))
        (ordner / "src" / "sicher" / "b.py").write_text("B = 2\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, "-c", "user.name=P", "-c", "user.email=p@example.invalid", "commit", "--quiet", "-m", "B")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET bericht_fertig = 1 WHERE id = ?", (story,))
        self.assertIn(("integration", "", story), self.arbeit(), "Ein Commit nach dem Bericht geht zurück, das alte ok gilt nicht (H1)")
        with self.als("a1-autor-2"):
            self.nein(fachreview.fachreview_abgeben(story, "security", "ok"), "stand_geaendert")

    def test_ohne_pruefer_wartet_die_story_und_der_e_po_hoert_es_einmal(self):
        modell(faehig=())
        story, _ = self.berichtet()
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertNotIn(story, [a["gegenstand"] for a in arbeit])
        self.assertIn({"gegenstand": story, "grund": "kein_fachreviewer", "team": "A1", "review": "security", "runde": 1}, uebersprungen)
        self.ok(takt.einmal())
        self.ok(takt.einmal())
        with self.als("einheit-a-po"):
            texte = [n.get("inhalt") or "" for n in self.ok(__import__("bus").eingang())["nachrichten"]]
        self.assertEqual(sum("security_review" in t for t in texte), 1)
        self.assertTrue(any("agent_anlegen" in t for t in texte))
        self.assertEqual(len([e for e in self.kette() if e["art"] == "takt.kein_fachreviewer"]), 1)

    def test_regeln(self):
        doppelt = {**REGEL}
        kaputt = {"id": "x", "produkt": PRODUKT, "faehigkeit": "f", "pfade": []}
        m = kleines_modell()
        m["platforms"]["fachreviews"] = [REGEL, doppelt, kaputt, "kein dict"]
        self.assertEqual(fachreview.regeln(m), {})
        m["platforms"]["fachreviews"] = [REGEL, kaputt]
        self.assertEqual(list(fachreview.regeln(m)), ["security"])


class BefundeGrenze(FachreviewHilfe):
    """S-1343 (ADR 151, k1 a und b): Befunde werden nie still gekürzt. Über 12.000 Zeichen Weigerung, bis dahin ganz lesbar."""

    def befunde_gelesen(self, story):
        """{Nummer: befunde} aus `lesen` mit abschnitt fachreviews über alle Seiten; ein zu großer Eintrag kommt in Teilen. Und die Zahl der Seiten."""
        texte, seite, seiten = {}, 1, 0
        with self.als("a1-autor-1"):
            while seite:
                daten = self.ok(backlog.lesen(story, "fachreviews", seite))
                self.assertLessEqual(len(json.dumps(daten)), 40000)
                for n, e in enumerate(daten["eintraege"]):
                    if "teil" not in e:
                        texte[len(texte)] = e["befunde"]
                        continue
                    nummer, feld = e["teil"].split("]", 1)
                    if feld == ".befunde" or feld.startswith(".befunde#text"):
                        texte[int(nummer[1:])] = texte.get(int(nummer[1:]), "") + e["wert"]
                seite, seiten = daten["naechste_seite"], daten["seiten"]
        return texte, seiten

    def test_grenze_ist_12000(self):
        self.assertEqual(fachreview.BEFUNDE_MAX, 12000)

    def test_12001_zeichen_verweigert_und_nichts_gespeichert(self):
        story, _ = self.berichtet()
        text = "x" * 12001
        for ergebnis in fachreview.ERGEBNISSE:
            with self.subTest(ergebnis=ergebnis), self.als("a1-autor-2"):
                antwort = self.nein(fachreview.fachreview_abgeben(story, "security", ergebnis, text), "befunde_zu_lang")
                self.assertEqual(antwort["grund"], "befunde_zu_lang")
                self.assertEqual(antwort["daten"], {"grenze": 12000, "laenge": 12001})
        with kern.lesen() as db:
            self.assertEqual(fachreview.zeilen(db, story), [])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM rueckgaben WHERE eintrag = ?", (story,)).fetchone()[0], 0)
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["status"], eintrag["runde"]), ("in_arbeit", 1))
        self.assertIsNone(self.letzter("fachreview.abgeben"))
        self.assertNotIn("x" * 100, json.dumps(self.kette()))

    def test_11999_und_12000_zeichen_ganz_zurueckgelesen(self):
        story, _ = self.berichtet()
        # Anfang und Ende markiert; Umlaute brauchen als JSON je sechs Zeichen und erzwingen Seiten.
        texte = [anfang + zeichen * (laenge - len(anfang) - 4) + "ENDE" for laenge, zeichen, anfang in
                 ((11999, "a", "A:"), (12000, "b", "B:"), (11999, "ä", "C:"), (12000, "ü", "D:"))]
        self.assertEqual([len(t) for t in texte], [11999, 12000, 11999, 12000])
        with self.als("a1-autor-2"):
            for text in texte:
                self.ok(fachreview.fachreview_abgeben(story, "security", "ok", text))
        gelesen, seiten = self.befunde_gelesen(story)
        self.assertEqual([gelesen[n] for n in sorted(gelesen)], texte)
        self.assertGreater(seiten, 1)
        self.assertEqual(self.letzter("fachreview.abgeben")["daten"]["befunde_laenge"], 12000)

    def test_einwand_mit_12000_zeichen_ganz_gespeichert(self):
        story, _ = self.berichtet()
        text = "M" * 11996 + "ENDE"
        with self.als("a1-autor-2"):
            self.assertEqual(self.ok(fachreview.fachreview_abgeben(story, "security", "einwand", text))["status"], "zurueck")
        gelesen, _ = self.befunde_gelesen(story)
        self.assertEqual(list(gelesen.values()), [text])


class ModellEcht(PrueflaufTest):
    def test_regel_fuer_coaseai_aus_den_regeln_des_produkts(self):
        """model/platforms.yaml nennt die Pfade aus der Regel `trust-chain.md` von coaseAI."""
        import yaml
        from hilfe import PLATTFORMEN_ORDNER
        daten = yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        regeln = fachreview.regeln({"platforms": daten})
        self.assertEqual(regeln["security"]["faehigkeit"], "security_review")
        self.assertIn("src/core/a2a/*", regeln["security"]["pfade"])

    def test_regel_fuer_organisation_greift(self):
        """0.15.0, Rahmen R2: Die Regel security-org aus dem echten model/platforms.yaml verlangt für eine Story im Produkt organisation, die eine der
        Sicherheitsdateien ändert, ein Review mit security_review; eine Story mit anderen Dateien oder in einem anderen Produkt nicht."""
        import yaml
        from unittest import mock
        import integration
        from hilfe import PLATTFORMEN_ORDNER
        daten = yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        regel = fachreview.regeln({"platforms": daten})["security-org"]
        self.assertEqual((regel["produkt"], regel["faehigkeit"]), ("organisation", "security_review"))
        baum = {"produkt": "organisation", "commit": "a" * 40}
        for datei in ("plattformen/prueflauf.py", "plattformen/guard.py", "plattformen/profile.py", "plattformen/tests/test_prueflauf.py", "plattformen/tests/hilfe.py"):
            with self.subTest(datei=datei), mock.patch.object(integration, "geaenderte_dateien", return_value=["README.md", datei]):
                self.assertIn(("security-org", "organisation"), [(r["id"], p) for r, p, _ in fachreview.pflichten([baum], {"platforms": daten})])
        with mock.patch.object(integration, "geaenderte_dateien", return_value=["plattformen/takt.py", "model/README.md"]):
            self.assertEqual(fachreview.pflichten([baum], {"platforms": daten}), [], "andere Dateien: kein Review")
        with mock.patch.object(integration, "geaenderte_dateien", return_value=["plattformen/guard.py"]):
            self.assertNotIn("security-org", [r["id"] for r, _, _ in fachreview.pflichten([{**baum, "produkt": "coaseAI"}], {"platforms": daten})])

    def test_einarbeiten_festpruefung_queue_und_handlungsweg_verlangen_security_org(self):
        """S-1469 (BR-363): Einarbeiten, Festprüfung, Merge-Queue und Handlungswege verlangen je Datei das Fachreview security-org."""
        import yaml
        from unittest import mock
        import integration
        from hilfe import PLATTFORMEN_ORDNER
        daten = yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        baum = {"produkt": "organisation", "commit": "a" * 40}
        for datei in ("plattformen/integration.py", "plattformen/festpruefung.py", "plattformen/mergequeue.py", "plattformen/handlung_weg.py"):
            with self.subTest(datei=datei), mock.patch.object(integration, "geaenderte_dateien", return_value=[datei]):
                self.assertTrue((PLATTFORMEN_ORDNER.parent / datei).is_file(), datei)
                self.assertEqual([(r["id"], p) for r, p, _ in fachreview.pflichten([baum], {"platforms": daten})], [("security-org", "organisation")])


class Linter(PrueflaufTest):
    def test_linter_lr24(self):
        import shutil
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest("PyYAML fehlt")
        from hilfe import PLATTFORMEN_ORDNER, linter
        repo = PLATTFORMEN_ORDNER.parent
        wurzel = self.home / "linter"
        for teil in ("model", "mandates", "playbooks"):  # playbooks: Quelle der Fähigkeiten (LR26, Eintrag 049)
            shutil.copytree(repo / teil, wurzel / teil)
        datei = wurzel / "model" / "platforms.yaml"
        text = datei.read_text(encoding="utf-8").replace('pfade: ["src/core/receipts/*"', 'pfade: ["/etc/*"')
        datei.write_text(text.replace("    faehigkeit: security_review\n", ""), encoding="utf-8")
        rot = linter(wurzel)
        self.assertEqual(rot.returncode, 1, rot.stdout[-1500:])
        self.assertIn("LR24: Fachreview security: faehigkeit fehlt", rot.stdout)
        self.assertIn("LR24: Fachreview security: pfade fehlen oder sind nicht relativ", rot.stdout)


    def test_linter_lr26(self):
        """Eintrag 049: allgemeine Fähigkeiten für Fachreviews, ohne Produkt, mit Hinweis und Quelle im Repo."""
        import shutil
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest("PyYAML fehlt")
        from hilfe import PLATTFORMEN_ORDNER, linter
        repo = PLATTFORMEN_ORDNER.parent
        wurzel = self.home / "linter"
        for teil in ("model", "mandates", "playbooks"):
            shutil.copytree(repo / teil, wurzel / teil)
        shutil.copytree(repo / "plattformen", wurzel / "plattformen", ignore=shutil.ignore_patterns("tests", "__pycache__"))  # Module: Elemente des Registers (LR28, 0.16.0)
        gruen = linter(wurzel)
        self.assertEqual(gruen.returncode, 0, gruen.stdout[-1500:])
        datei = wurzel / "model" / "platforms.yaml"
        text = datei.read_text(encoding="utf-8")
        self.assertIn("review_faehigkeiten:\n  - id: aussagen_pruefen\n", text)
        datei.write_text(text.replace("review_faehigkeiten:\n", "review_faehigkeiten:\n  - id: aussagen_pruefen\n    quelle: playbooks/fehlt.md\n"), encoding="utf-8")
        rot = linter(wurzel)
        self.assertEqual(rot.returncode, 1, rot.stdout[-1500:])
        for befund in ("LR26: Fähigkeit aussagen_pruefen: hinweis fehlt", "LR26: Fähigkeit aussagen_pruefen: id doppelt",
                       "LR26: Fähigkeit aussagen_pruefen: Quelle playbooks/fehlt.md fehlt im Repo"):
            self.assertIn(befund, rot.stdout)

    def test_echte_faehigkeit_aussagen_pruefen(self):
        """Eintrag 049: model/platforms.yaml nennt die Fähigkeit ohne Produkt; der Auftrag an das fähige Mitglied trägt ihren Hinweis."""
        import yaml
        from hilfe import PLATTFORMEN_ORDNER
        daten = yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        hinweis = fachreview.faehigkeit_hinweis("aussagen_pruefen", {"platforms": daten})
        self.assertIn("Beleg", hinweis)
        self.assertNotIn("produkt", daten["review_faehigkeiten"][0])
        self.assertNotIn("webauftritt", [e.get("produkt") for e in daten.get("produkt_pruefungen") or []] + [e.get("produkt") for e in daten.get("fachreviews") or []],
                         "Ein Produkt der Firma hat keine Zeile im Modell des Repos")


class Pruefbefunde(FachreviewHilfe):
    """Unabhängige Prüfung von Eintrag 040, M1 und L3."""

    def test_m1_der_pruefer_baut_zuletzt(self):
        erste, zweite = self.story_bereit(), self.story_bereit()
        vergeben = {a["gegenstand"]: a["agent"] for a in takt.faellige_arbeit()[0] if a["art"] == "umsetzung"}
        self.assertEqual(vergeben[erste], "a1-autor-1")
        self.assertEqual(vergeben[zweite], "a1-autor-2", "Erst wenn kein anderer frei ist")

    def test_m1_nur_autoren_mit_faehigkeit_geht_an_den_t_po(self):
        modell(faehig=("a1-autor-1",))
        story, _ = self.berichtet()
        self.ok(takt.einmal())
        eintrag = next(e for e in self.kette() if e["art"] == "takt.kein_fachreviewer")
        self.assertEqual(eintrag["daten"]["fall"], "nur_autoren")
        with self.als("a1-po"):
            texte = [n.get("inhalt") or "" for n in self.ok(__import__("bus").eingang())["nachrichten"]]
        self.assertTrue(any("Zurückgeben ändert daran nichts" in t and story in t for t in texte))

    def test_l3_ohne_diff_gilt_das_review(self):
        story, _ = self.berichtet({"doku.md": "x\n"})
        from unittest import mock
        import integration
        with mock.patch.object(integration, "geaenderte_dateien", return_value=None):
            self.assertIn(("fachreview", "a1-autor-2", story), self.arbeit())


class WerGezogenHatPrueftNie(FachreviewHilfe):
    """S-1415 (ADR 164, k1): Wer die Story je gezogen hat, gibt kein Fachreview ab, auch ohne Bericht und nach dem Umtragen. a1-autor-2 ist das Mitglied,
    das zieht, committet und ohne Bericht zurückgibt; danach baut und berichtet a1-autor-1."""

    def umgetragen(self, faehig=("a1-autor-2",)):
        """Die berichtete Story, die a1-autor-2 vor a1-autor-1 gezogen und in der es committet hat."""
        modell(faehig=faehig)
        story = self.story_bereit()
        with self.als("a1-autor-2"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        (ordner / "src" / "sicher").mkdir(parents=True, exist_ok=True)
        (ordner / "src" / "sicher" / "erst.py").write_text("E = 1\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, "-c", "user.name=P", "-c", "user.email=p@example.invalid", "commit", "--quiet", "-m", "erst")
        with self.als("a1-autor-2"):
            self.ok(backlog.zurueckgeben(story, "abgegeben", ursache="bau"))
        self.berichten(story, {"src/sicher/a.py": "A = 1\n"})
        with kern.lesen() as db:
            self.assertEqual([z["agent"] for z in db.execute("SELECT agent FROM ziehungen WHERE story = ? ORDER BY nr", (story,))], ["a1-autor-2", "a1-autor-1"])
            self.assertEqual([z["agent"] for z in db.execute("SELECT DISTINCT agent FROM berichte WHERE eintrag = ?", (story,))], ["a1-autor-1"])
        return story

    def pruefer(self, story, eingetragen=""):
        with kern.lesen() as db:
            eintrag = {**dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()), "fachreviewer": eingetragen}
            return fachreview.pruefer(db, eintrag, "security_review", kern.modell())

    def texte(self, agent, story):
        with self.als(agent):
            return [n.get("inhalt") or "" for n in self.ok(__import__("bus").eingang())["nachrichten"] if story in (n.get("inhalt") or "")
                    and "security_review" in (n.get("inhalt") or "")]

    def test_k1a_abgabe_verweigert_nichts_gespeichert(self):
        story = self.umgetragen()
        vorher = self.eintrag(story)
        with self.als("a1-autor-2"):
            for ergebnis, befunde in (("ok", ""), ("einwand", "Medium: a.py:1")):
                with self.subTest(ergebnis=ergebnis):
                    self.nein(fachreview.fachreview_abgeben(story, "security", ergebnis, befunde), "ersteller_prueft_nicht")
        with kern.lesen() as db:
            self.assertEqual(fachreview.zeilen(db, story), [])
        nachher = self.eintrag(story)
        self.assertEqual((nachher["status"], nachher["runde"]), (vorher["status"], vorher["runde"]))
        self.assertIsNone(self.letzter("fachreview.abgeben"))

    def test_k1a_pruefer_waehlt_ihn_nicht_auch_nicht_eingetragen(self):
        story = self.umgetragen()
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.BESETZEN_SCHALTER, "Probe in der Fixture"))
        with kern.lesen() as db:
            eintrag = {**dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()), "fachreviewer": "a1-autor-2"}
            self.assertEqual(backlog.fachreviewer_eingetragen(eintrag, db), "a1-autor-2", "der Eintrag wirkt, die Regel schlägt ihn")
        self.assertIsNone(self.pruefer(story, "a1-autor-2"))
        self.assertIsNone(self.pruefer(story))
        self.assertNotIn("fachreview", [art for art, _, gegenstand in self.arbeit() if gegenstand == story])

    def test_k1b_takt_meldet_einmal_an_t_po_und_stab_mit_ausweg(self):
        story = self.umgetragen()
        runde = self.eintrag(story)["runde"]
        self.assertIn({"gegenstand": story, "grund": "kein_fachreviewer", "team": "A1", "review": "security", "runde": runde}, takt.faellige_arbeit()[1])
        self.ok(takt.einmal())
        self.ok(takt.einmal())
        eintraege = [e for e in self.kette() if e["art"] == "takt.kein_fachreviewer"]
        self.assertEqual([(e["daten"]["story"], e["daten"]["fall"]) for e in eintraege], [(story, "nur_autoren")])
        for empfaenger in ("a1-po", "stabs-agent"):
            with self.subTest(empfaenger=empfaenger):
                texte = self.texte(empfaenger, story)
                self.assertEqual(len(texte), 1)
                for teil in ("gezogen", "Zurückgeben ändert daran nichts", "E-PO", "agent_anlegen"):
                    self.assertIn(teil, texte[0])
                self.assertNotIn("damit ein anderer sie baut", texte[0])
                self.assertNotIn("mit `zurueckgeben` zurück", texte[0])

    def test_k1b_text_mit_besetzung_nennt_den_weg_der_das_team_hat(self):
        m = kern.modell()
        m = {**m, "teams": {**m["teams"], "A1": {**m["teams"]["A1"], "besetzung": [{"rolle": "Bau", "faehigkeiten": []}]}}}
        text = fachreview.meldung_nur_autoren("A1", "security_review", "S-1", m)
        self.assertIn("./firma team ergaenzen A1", text)
        self.assertNotIn("agent_anlegen", text)

    def test_k1c_wer_nie_gezogen_und_nie_berichtet_hat_gibt_ab(self):
        story = self.umgetragen(faehig=("a1-autor-2", "a1-teamcoach"))
        self.assertEqual(self.pruefer(story), "a1-teamcoach")
        self.assertIn(("fachreview", "a1-teamcoach", story), self.arbeit())
        with self.als("a1-teamcoach"):
            self.ok(fachreview.fachreview_abgeben(story, "security", "ok"))
        with kern.lesen() as db:
            self.assertEqual([(z["agent"], z["ergebnis"]) for z in fachreview.zeilen(db, story)], [("a1-teamcoach", "ok")])


class AuftragJeProfil(PrueflaufTest):
    """Prüfung zu 049, Befund 14: Ein Prüfer mit dem Profil umsetzung_text hat keine Shell. Der Auftrag nannte `git -C … diff`, den er nicht ausführen kann."""

    def setUp(self):
        super().setUp()
        modell(faehig=("a1-teamcoach",))
        self.produkt()

    def test_shell_je_profil(self):
        m = kern.modell()
        self.assertEqual([fachreview.mit_shell(a, m) for a in ("a1-autor-2", "a1-teamcoach", "einheit-a-repair", "gibt-es-nicht")], [False, True, True, False])
        story = self.story_bereit()
        self.berichten(story, {"src/sicher/a.py": "A = 1\n"})
        auftrag = next(a["auftrag"] for a in takt.faellige_arbeit()[0] if a["art"] == "fachreview")
        self.assertIn(f"git -C werkstatt/{story}/{PRODUKT} diff main...HEAD", auftrag, "a1-teamcoach (pruefung_team) hat die Shell")
        self.assertNotIn("keine Shell", auftrag)
        text = fachreview.auftrag("S-1", REGEL, PRODUKT, m=m, kann_git=False)
        self.assertIn(f"den Arbeitsbaum `werkstatt/S-1/{PRODUKT}` mit Read, Grep und Glob", text)
        viele = [f"seiten/s{n}.md" for n in range(fachreview.DATEIEN_MAX + 5)]
        self.assertIn("und 5 weitere", fachreview.auftrag("S-1", REGEL, PRODUKT, m=m, kann_git=False, dateien=viele))
