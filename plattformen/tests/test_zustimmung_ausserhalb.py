"""S-653 (Messzeit senken, Teil c): aus `test_zustimmung.py` unverändert hierher verschoben, damit keine Testdatei die Dauer der Suite bestimmt:
Änderungen außerhalb des Rahmens, Strukturen, Entscheidung und Tabelle. Basisklasse und Hilfen bleiben in `test_zustimmung.py`.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie `test_zustimmung.py`.
"""
import json

from test_zustimmung import AGENT_NEU, GERUEST, ZustimmungTest

import freigabe
import kern
import zustimmung


class Ausserhalb(ZustimmungTest):
    def test_eigenes_mandat_ausserhalb(self):
        commit = self.version({"mandates/unternehmensarchitekt.md": "# Mandat Architekt 0.5\n"})
        antwort = self.nein(self.zustimmen(commit, "Mandat nachgezogen"), "ausserhalb_rahmen")
        self.assertEqual(self.regeln(antwort), ["A1"])
        antrag = self.zeilen("freigaben")
        self.assertEqual([(a["art"], a["status"], a["von"], a["id"]) for a in antrag], [("organisation", "offen", "unternehmensarchitekt", antwort["daten"]["freigabe_id"])])
        self.assertEqual(json.loads(antrag[0]["gegenstand"]), {"zustimmung": antwort["daten"]["zustimmung"], "commit": commit, "org_version": "0.11.1", "regeln": ["A1"]})
        self.assertEqual((antrag[0]["warum"], antrag[0]["rollback"]), ("Mandat nachgezogen", "Ablehnen; die Firma bleibt auf 0.11.0."))
        zeile = self.zeilen("zustimmungen")[0]
        self.assertEqual((zeile["ergebnis"], zeile["freigabe"]), ("ausserhalb", antwort["daten"]["freigabe_id"]))
        self.assertEqual([(n["art"], n["ergebnis"]) for n in self.kette()[-2:]], [("zustimmung.zustimmen", "DECIDED"), ("zustimmung.zustimmen", "REFUSED")])

    def test_ausserhalb_je_regel(self):
        """Je Regel W0 und A2 bis A10 ein Fall Ende zu Ende; A1, A11, A12 und V1 laufen Ende zu Ende in eigenen Tests: A1
        `Ausserhalb.test_eigenes_mandat_ausserhalb`, V1 `Ausserhalb.test_hauptnummer_ausserhalb`, A11 und A12
        `test_zustimmung.RahmenE1E3.test_viele_regeln_in_einem_antrag`. S-681: Die weiteren Fälle prüfen die reine Funktion."""
        ende_zu_ende = [
            ({"mandates/stabs-agent.md": "# neu\n"}, "A2"), ({"model/gates/A.yaml": "gates: [x]\n"}, "A3"), ({"model/codes.yaml": "codes: [x]\n"}, "A4"),
            ({"model/platforms.yaml": "plattformen: [x]\n"}, "A5"), ({"plattformen/backlog.py": "x = 2\n"}, "A6"),
            ({"plans/budget-6-monate.md": "# mehr\n"}, "A7"), ({"model/teams/A1.yaml": "id: A1\npo_agent: x\n"}, "A8"),
            ({"unternehmensmodell/README.md": "# anders\n"}, "W0"),
            ({"model/organisation.yaml": 'id: coaseai\nversion: "0.11.0"   # Organisation\nplanung: {etappen: [2, 3]}\n'}, "A9"),
        ]
        for dateien, regel in ende_zu_ende:
            with self.subTest(dateien=list(dateien), regel=regel):
                antwort = self.nein(self.zustimmen(self.version(dateien)), "ausserhalb_rahmen")
                self.assertEqual(self.regeln(antwort), [regel])
                self.wie_echt(dateien)
        rein = [
            ({"model/rahmen-stabs-agent.yaml": "verben: []\n"}, "A2"), ({"model/policies/unvereinbarkeiten.yaml": "policies: [x]\n"}, "A3"),
            ({"model/principles.yaml": "p: 1\n"}, "A3"), ({"model/exceptions.yaml": "e: 1\n"}, "A3"), ({"model/pruefumgebung.txt": "x==1\n"}, "A5"),
            ({"model/blueprints/team-po.yaml": "id: team-po\nversion: \"0.2\"\n"}, "A6"), ({"model/agents/a1-po.yaml": "id: a1-po\nrechte: [x]\n"}, "A6"),
            ({"plattformen/zustimmung.py": "x = 2\n"}, "A6"), ({"decisions/x.md": "x\n"}, "W0"), ({"neu/datei.md": "x\n"}, "W0"),
        ]
        for dateien, regel in rein:
            with self.subTest(dateien=list(dateien), regel=regel):
                self.assertEqual(self.regeln_rein(dateien), [regel])
        antwort = self.nein(self.zustimmen(self.version(symlink="mandates/link.md")), "ausserhalb_rahmen")
        self.assertEqual(self.regeln(antwort), ["A10"])

    def test_geaenderter_entscheidungseintrag_w0(self):
        """B-K3: Geändert, gelöscht oder falsch benannt bleibt unter decisions/ alles W0."""
        for dateien in ({"decisions/system/2026-11-01-007-architekt-aushandeln.md": "# geändert\n"}, {"decisions/system/2026-11-01-007-architekt-aushandeln.md": None},
                        {"decisions/system/neu.md": "x\n"}, {"decisions/system/2026-11-12-53-kurz.md": "x\n"}, {"decisions/system/2026-11-12-053-Gross.md": "x\n"},
                        {"decisions/system/sub/2026-11-12-053-x.md": "x\n"}, {"decisions/README.md": "x\n"}):
            with self.subTest(dateien=dateien):
                self.assertEqual(self.regeln_rein(dateien), ["W0"])

    def test_ausfuehrbarer_code_und_versionsregel(self):
        """B-K4: *.py, *.sh und *.cmd im ganzen Repo sind A6 (außer Tests), die Versionsregel ist W0."""
        for dateien, regeln in (({"operator/werkzeug.py": "x\n"}, ["A6"]), ({"skript.py": "x\n"}, ["A6", "W0"]), ({"bootstrap/start.sh": "x\n"}, ["A6"]),
                                ({"templates/x.cmd": "x\n"}, ["A6"]), ({"plattformen/tests/hilfe.py": "x\n"}, []), ({"plattformen/Werkzeug.PY": "x\n"}, ["A6"]),
                                ({"bootstrap/repo-inhalt-und-sicherung.md": "# andere Regel\n"}, ["W0"]), ({"bootstrap/vorlagen/firma": "x\n"}, ["A6"]),
                                # Prüfung zu Eintrag 052: Bytecode, Pfaddateien und ausführbare Formate anderer Systeme
                                ({"plattformen/__pycache__/kern.cpython-314.pyc": "x\n"}, ["A6"]), ({"plattformen/x.pyo": "x\n"}, ["A6"]),
                                ({"plattformen/x.pth": "import x\n"}, ["A6"]), ({"bootstrap/vorlage.ps1": "x\n"}, ["A6"]), ({"plattformen/x.bat": "x\n"}, ["A6"]),
                                ({"templates/x.EXE": "x\n"}, ["A6"]),
                                ({"plattformen/kern.cpython-314-darwin.so": "x\n"}, ["A6"]), ({"plattformen/kern.pyd": "x\n"}, ["A6"]), ({"bootstrap/tests/__pycache__/t.pyc": "x\n"}, ["A6"]),
                                # Prüfung zu Teil R: Windows lädt *.pyw beim Import als Quelltext; tests/kern.pyw überdeckte kern für die ganze Suite
                                ({"plattformen/tests/kern.pyw": "x\n"}, ["A6"]), ({"plattformen/tests/test_x.pyw": "x\n"}, ["A6"]), ({"plattformen/kern.pyz": "x\n"}, ["A6"])):
            with self.subTest(dateien=dateien):
                self.assertEqual(self.regeln_rein(dateien), regeln)

    def test_hauptnummer_ausserhalb(self):
        antwort = self.nein(self.zustimmen(self.version({"mandates/a1.md": "# neu\n"}, version="1.0.0")), "ausserhalb_rahmen")
        self.assertEqual(self.regeln(antwort), ["V1"])


class Strukturen(ZustimmungTest):
    TEAM_O2 = {"model/teams/O2.yaml": "id: O2\nunit: O\n", "model/units/O.yaml": "id: O\nteams: [O1, O2]\n"}

    def test_struktur_braucht_gruenders_auftrag(self):
        self.assertEqual(self.regeln(self.nein(self.zustimmen(self.version(self.TEAM_O2)), "ausserhalb_rahmen")), ["A8"])
        antwort = self.nein(self.zustimmen(self.version(self.TEAM_O2), auftrag=self.auftrag(["O"])), "ausserhalb_rahmen")
        self.assertEqual((self.regeln(antwort), antwort["daten"]["regeln"][0]["pfade"]), (["A8"], ["model/teams/O2.yaml", "model/units/O.yaml"]))
        self.nein(self.zustimmen(self.version(self.TEAM_O2), auftrag=self.auftrag(["O2"], mensch="sparring")), "auftrag_ungueltig")
        self.nein(self.zustimmen(self.version(self.TEAM_O2), auftrag=self.auftrag([], art="aktion")), "auftrag_ungueltig")
        for auftrag in ("A-999", "B-1", "x"):
            self.nein(self.zustimmen(self.version(self.TEAM_O2), auftrag=auftrag), "auftrag_ungueltig")
        self.assertEqual(self.ok(self.zustimmen(self.version(self.TEAM_O2), auftrag=self.auftrag(["O2"])))["ergebnis"], "zugestimmt")
        self.assertEqual(self.ok(self.zustimmen(self.version(self.TEAM_O2), auftrag=self.auftrag(["O", "O2"])))["ergebnis"], "zugestimmt")

    def test_auftrag_nicht_erteilt(self):
        """Ein offener oder abgelehnter Auftrag der Art architekt trägt keine Zustimmung."""
        commit = self.version(self.TEAM_O2)
        with self.als("stabs-agent"):
            offen, abgelehnt = (self.ok(freigabe.freigabe_anfragen("architekt", f"Auftrag O2 {n}", "Richtung Gruender", "keines", "ablehnen", "Mandat 0.4",
                                                                   {"auftrag": "Team O2 gründen", "strukturen": ["O", "O2"]}))["id"] for n in (1, 2))
        with self.als(None):
            self.ok(freigabe.ablehnen(abgelehnt, "gruender", grund="nicht jetzt"))
        for auftrag in (offen, abgelehnt):
            with self.subTest(auftrag=auftrag):
                self.assertEqual(self.nein(self.zustimmen(commit, auftrag=auftrag), "auftrag_ungueltig")["daten"]["ursache"], "nicht_erteilt")

    def test_gruendung_mit_agenten_und_verbraucht(self):
        """B-K5: Neue Agentendateien der gegründeten Struktur liegen im Rahmen; der Auftrag trägt genau eine Zustimmung."""
        auftrag = self.auftrag(["O", "O2"])
        agenten = {"model/agents/o2-po.yaml": AGENT_NEU.format(id="o2-po", team="O2")}
        for dateien, regeln in (
                ({"model/agents/o2-po.yaml": AGENT_NEU.format(id="o2-po", team="O2") + "rechte: [plan.budget.submit]\n"}, ["A6"]),
                ({"model/agents/o2-po.yaml": AGENT_NEU.format(id="o2-po", team="O2") + "werkzeuge: stab\n"}, ["A6"]),
                ({"model/agents/o2-po.yaml": AGENT_NEU.format(id="o2-po", team="O2") + 'profil: {"modell": x}\n'}, ["A6"]),
                ({"model/agents/o2-po.yaml": AGENT_NEU.format(id="o2-po", team="O2") + '"\\x72echte": [x]\n'}, ["A6"]),
                ({"model/agents/o2-po.yaml": AGENT_NEU.format(id="o2-po", team="O2") + '"team": A1\n'}, ["A6"]),
                ({"model/agents/o2-po.yaml": AGENT_NEU.format(id="o2-po", team="O2") + "team : A1\n"}, ["A6"]),
                ({"model/agents/o2-po.yaml": AGENT_NEU.format(id="o2-po", team="O2") + "  id: stabs-agent\n"}, ["A6"]),
                ({"model/agents/o2-po.yaml": AGENT_NEU.format(id="o2-po", team="A1").replace("unit: O", "unit: A")}, ["A6"]),
                ({"model/agents/o2-po.yaml": AGENT_NEU.format(id="stabs-agent", team="O2")}, ["A6"]),
                ({"model/agents/o2-po.yaml": AGENT_NEU.format(id="o2-po", team="O2").replace("team-po@0.1", "fehlt@0.1")}, ["A6"]),
                ({**agenten, "model/blueprints/team-po.yaml": "id: team-po\nversion: \"0.2\"\n"}, ["A6"]),
                ({"model/agents/a1-po.yaml": AGENT_NEU.format(id="a1-po", team="O2")}, ["A6"])):
            with self.subTest(dateien=list(dateien), inhalt=list(dateien.values())[0][-30:]):
                antwort = self.nein(self.zustimmen(self.version({**self.TEAM_O2, **dateien}), auftrag=auftrag), "ausserhalb_rahmen")
                self.assertEqual(self.regeln(antwort), regeln)
        self.assertEqual(self.ok(self.zustimmen(self.version({**self.TEAM_O2, **agenten}), auftrag=auftrag))["ergebnis"], "zugestimmt")
        self.nein(self.zustimmen(self.version({**self.TEAM_O2, **agenten}), auftrag=auftrag), "auftrag_verbraucht")
        self.nein(self.zustimmen(self.version({**self.TEAM_O2, **agenten})), "ausserhalb_rahmen")  # ohne Auftrag: A6 und A8

    def test_verbraucht_auch_beim_erteilen(self):
        """B-K5 (b): Zwei Versionen außerhalb mit demselben Auftrag; nach Gruenders Freigabe der ersten ist der Auftrag verbraucht."""
        auftrag = self.auftrag(["O", "O2"])
        erste = self.nein(self.zustimmen(self.version({**self.TEAM_O2, "mandates/stabs-agent.md": "# a\n"}), auftrag=auftrag), "ausserhalb_rahmen")["daten"]
        zweite = self.nein(self.zustimmen(self.version({**self.TEAM_O2, "mandates/stabs-agent.md": "# b\n"}), auftrag=auftrag), "ausserhalb_rahmen")["daten"]
        with self.als(None):
            self.ok(freigabe.erteilen(erste["freigabe_id"], "gruender"))
            self.nein(freigabe.erteilen(zweite["freigabe_id"], "gruender"), "auftrag_verbraucht")
        self.nein(self.zustimmen(self.version(self.TEAM_O2), auftrag=auftrag), "auftrag_verbraucht")


class Entscheidung(ZustimmungTest):
    def test_zweimal(self):
        commit = self.version({"mandates/a1.md": "# neu\n"})
        kennung = self.ok(self.zustimmen(commit))["id"]
        self.assertEqual(self.nein(self.zustimmen(commit), "bereits_zugestimmt")["daten"]["id"], kennung)
        commit = self.version({"mandates/stabs-agent.md": "# neu\n"})
        erste = self.nein(self.zustimmen(commit), "ausserhalb_rahmen")["daten"]
        zweite = self.nein(self.zustimmen(commit), "ausserhalb_rahmen")["daten"]
        self.assertEqual((zweite["freigabe_id"], zweite["zustimmung"]), (erste["freigabe_id"], erste["zustimmung"]))
        self.assertEqual(len(self.zeilen("freigaben")), 1)
        self.assertEqual(len(self.zeilen("zustimmungen")), 2)
        with self.als(None):
            self.ok(freigabe.ablehnen(erste["freigabe_id"], "gruender", "nein"))
        self.assertEqual(self.nein(self.zustimmen(commit), "bereits_abgelehnt")["daten"]["freigabe_id"], erste["freigabe_id"])

    def ausserhalb(self, text):
        return self.nein(self.zustimmen(self.version({"mandates/stabs-agent.md": text})), "ausserhalb_rahmen")["daten"]

    def ergebnis(self, kennung):
        return next((z["ergebnis"], z["mensch"]) for z in self.zeilen("zustimmungen") if z["id"] == kennung)

    def test_gruender_erteilt_und_lehnt_ab(self):
        a = self.ausserhalb("# a\n")
        with self.als(None):
            self.nein(freigabe.erteilen(a["freigabe_id"], "sparring"), "nur_gruender")
            self.assertEqual(self.ok(freigabe.erteilen(a["freigabe_id"], "gruender"))["status"], "erteilt")
        self.assertEqual(self.ergebnis(a["zustimmung"]), ("freigegeben", "gruender"))
        b = self.ausserhalb("# b\n")
        with self.als(None):
            self.ok(freigabe.ablehnen(b["freigabe_id"], "sparring", "nein"))
            self.assertEqual(self.ergebnis(b["zustimmung"]), ("abgelehnt", "sparring"))
            self.ok(freigabe.erteilen(b["freigabe_id"], "gruender"))  # N14: Gruender entscheidet nach dem Sparring
        self.assertEqual(self.ergebnis(b["zustimmung"]), ("freigegeben", "gruender"))
        c = self.ausserhalb("# c\n")
        with self.als(None):
            self.ok(freigabe.ablehnen(c["freigabe_id"], "gruender", "nein"))
            self.nein(freigabe.erteilen(c["freigabe_id"], "gruender"), "bereits_entschieden")
        self.assertEqual(self.ergebnis(c["zustimmung"]), ("abgelehnt", "gruender"))

    def test_antrag_organisation_nicht_ueber_werkzeug(self):
        with self.als("unternehmensarchitekt"):
            self.nein(freigabe.freigabe_anfragen("organisation", "x", "x", "x", "x", "x", {"zustimmung": "ZU-1"}), "anfrage_nicht_erlaubt")
        with self.als("stabs-agent"):
            self.nein(freigabe.freigabe_anfragen("organisation", "x", "x", "x", "x", "x", {"zustimmung": "ZU-1"}), "anfrage_nicht_erlaubt")

    def test_zustimmung_unbekannt_beim_erteilen(self):
        with kern.transaktion() as db:
            kennung = freigabe.antrag_einfuegen(db, "organisation", {"zustimmung": "ZU-99"}, "x", "x", "x", "x", "x", "unternehmensarchitekt")
        with self.als(None):
            self.nein(freigabe.erteilen(kennung, "gruender"), "zustimmung_unbekannt")

    def test_zustimmungen_lesen(self):
        self.ok(self.zustimmen(self.version({"mandates/a1.md": "# neu\n"})))
        self.ausserhalb("# x\n")
        with self.als("stabs-agent"):
            alle = self.ok(zustimmung.zustimmungen())["zustimmungen"]
            self.assertEqual([z["ergebnis"] for z in alle], ["ausserhalb", "zugestimmt"])
            self.assertIsInstance(alle[0]["regeln"], list)
            self.assertEqual([z["ergebnis"] for z in self.ok(zustimmung.zustimmungen("zugestimmt"))["zustimmungen"]], ["zugestimmt"])
            self.nein(zustimmung.zustimmungen("x"), "ergebnis_ungueltig")

    def test_freigabezeile_zeigt_regeln_und_version(self):
        import cli
        a = self.ausserhalb("# a\n")
        with kern.lesen() as db:
            zeile = dict(db.execute("SELECT * FROM freigaben WHERE id = ?", (a["freigabe_id"],)).fetchone())
        text = cli._freigabe_zeile(zeile)
        self.assertIn("  Außerhalb A2: Mandat und Rahmen des Stabs: seine Grenzen setzt nur Gruender (E1) (1 Pfade): mandates/stabs-agent.md", text)
        self.assertIn("  Version 0.11.1 auf Basis 0.11.0, Story S-1, Commit ", text)
        self.assertIn("Zustimmung ZU-9 fehlt", cli._freigabe_zeile({**zeile, "gegenstand": json.dumps({"zustimmung": "ZU-9"})}))
        self.assertIn("  Tests vor der Zustimmung grün: org-plattform (ZL-2), unittest (ZL-1)", text)  # Teil D


class Tabelle(ZustimmungTest):
    """Der Rahmen ist eine Tabelle: Jedes Muster jeder Regel ordnet einen passenden Pfad dieser Regel zu (ohne Git)."""

    def test_jedes_muster_greift(self):
        basis = {"model/organisation.yaml": ("100644", "a")}
        for regel, _, muster in zustimmung.AUSSERHALB:
            for mu in muster:
                pfad = mu.replace("*", "x")
                with self.subTest(regel=regel, pfad=pfad):
                    regeln, pfade = zustimmung._einordnen(basis, {**basis, pfad: ("100644", "b")}, "", "", (0, 1, 0), (0, 1, 1), set(), lambda p: None)
                    self.assertIn(pfad, next(r for r in regeln if r["regel"] == regel)["pfade"])
                    self.assertEqual(pfade, [{"pfad": pfad, "art": "neu"}])
        for bereich in zustimmung.RAHMEN_BEREICHE:
            pfad = bereich + ({"adr/": "0004-hinweis.md"}.get(bereich, "hinweis.md") if bereich.endswith("/") else "")
            with self.subTest(bereich=bereich):
                regeln, _ = zustimmung._einordnen(basis, {**basis, pfad: ("100644", "b")}, "", "", (0, 1, 0), (0, 1, 1), set(), lambda p: None)
                self.assertNotIn(pfad, regeln[0]["pfade"])

    def test_ausfuehrbare_datei_ohne_endung(self):
        """Prüfung zu Eintrag 052: Modus 100755 ist A6, auch ohne Endung und bei einer reinen Moduswechsel, nach Teil R auch in den Testordnern und nie über die
        Gründung."""
        basis = {"model/organisation.yaml": ("100644", "a"), "mandates/a1.md": ("100644", "m"), "model/blueprints/team-po.yaml": ("100644", "bp"),
                 "model/units/O.yaml": ("100644", "u")}
        agent = "model/agents/o2-po.yaml"
        texte = {agent: AGENT_NEU.format(id="o2-po", team="O2"), "model/blueprints/team-po.yaml": GERUEST["model/blueprints/team-po.yaml"],
                 "model/teams/O2.yaml": "id: O2\nunit: O\n"}
        for pfad, modus, erwartet in (("plattformen/werkzeug", "100755", True), ("mandates/a1.md", "100755", True), ("plattformen/tests/lauf", "100755", True),
                                      ("plattformen/werkzeug", "100644", False)):
            with self.subTest(pfad=pfad, modus=modus):
                regeln, _ = zustimmung._einordnen(basis, {**basis, pfad: (modus, "neu")}, "", "", (0, 1, 0), (0, 1, 1), set(), lambda p: None)
                a6 = next(r for r in regeln if r["regel"] == "A6")["pfade"]
                self.assertEqual(pfad in a6, erwartet)
        for modus, erwartet in (("100644", False), ("100755", True)):
            with self.subTest(gruendung=modus):
                regeln, _ = zustimmung._einordnen(basis, {**basis, agent: (modus, "neu"), "model/teams/O2.yaml": ("100644", "t")}, "", "", (0, 1, 0), (0, 1, 1),
                                                  {"O", "O2"}, texte.get)
                self.assertEqual(agent in next(r for r in regeln if r["regel"] == "A6")["pfade"], erwartet)

    def test_schreibweisen(self):
        """Prüfung zu Eintrag 052: Ein Checkout auf macOS oder Windows kennt weder Groß- und Kleinschreibung noch (APFS) die Unicode-Form. Eine zweite
        Schreibweise der Versionsregel, der Organisation oder eines anderen Pfads im Basisbaum oder in der Version liegt außerhalb."""
        basis = {"model/organisation.yaml": ("100644", "a"), "bootstrap/repo-inhalt-und-sicherung.md": ("100644", "v"), "mandates/a1.md": ("100644", "m"),
                 "plattformen/doku/y.md": ("100644", "d"), "mandates/\u00e4nderung.md": ("100644", "u")}
        for pfad, erwartet in (("bootstrap/Repo-Inhalt-und-Sicherung.md", ["W0"]), ("model/Organisation.yaml", ["A9", "W0"]), ("mandates/A1.md", ["W0"]),
                               ("plattformen/Doku/x.md", ["W0"]), ("mandates/a\u0308nderung.md", ["W0"]), ("mandates/b.md", [])):
            with self.subTest(pfad=pfad):
                regeln, _ = zustimmung._einordnen(basis, {**basis, pfad: ("100644", "neu")}, "", "", (0, 1, 0), (0, 1, 1), set(), lambda p: None)
                self.assertEqual(sorted(r["regel"] for r in regeln if pfad in r["pfade"]), erwartet)
        nur_neu = {"model/organisation.yaml": ("100644", "a")}
        for pfad, erwartet in (("bootstrap/REPO-inhalt-und-sicherung.md", ["W0"]), ("MODEL/organisation.yaml", ["A9", "W0"])):
            with self.subTest(ohne_original=pfad):
                regeln, _ = zustimmung._einordnen(nur_neu, {**nur_neu, pfad: ("100644", "neu")}, "", "", (0, 1, 0), (0, 1, 1), set(), lambda p: None)
                self.assertEqual(sorted(r["regel"] for r in regeln if pfad in r["pfade"]), erwartet)
        zwei = {"mandates/x.md": ("100644", "1"), "mandates/X.md": ("100644", "2")}
        regeln, _ = zustimmung._einordnen(nur_neu, {**nur_neu, **zwei}, "", "", (0, 1, 0), (0, 1, 1), set(), lambda p: None)
        self.assertEqual(regeln[0]["pfade"], sorted(zwei))

    def test_unklare_pfade_und_reihenfolge(self):
        basis = {"model/organisation.yaml": ("100644", "a")}
        neu = {**basis, "mandates/..\\x.md": ("100644", "b"), "a/../b.md": ("100644", "c")}
        regeln, _ = zustimmung._einordnen(basis, neu, "", "", (0, 1, 0), (0, 1, 1), set(), lambda p: None)
        self.assertEqual([r["regel"] for r in regeln], ["W0", "A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "A9", "A10", "A11", "A12", "V1"])
        self.assertEqual(regeln[0]["pfade"], ["a/../b.md", "mandates/..\\x.md"])
        viele = {**basis, **{f"neu/{i:03}.md": ("100644", str(i)) for i in range(60)}}
        w0 = zustimmung._einordnen(basis, viele, "", "", (0, 1, 0), (0, 1, 1), set(), lambda p: None)[0][0]
        self.assertEqual((w0["anzahl"], len(w0["pfade"])), (60, zustimmung.ZEIGEN_MAX))
