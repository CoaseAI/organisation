"""Eintrag 042, Nr. 3: Das Zielbudget gilt im Launcher und im Takt. Dritter echter Lauf (Z-3): Der Stab setzte eine Grenze von 9 USD, die Plattform zeigte sie
nur (`soll_ist`), und Läufe und Gespräche wurden verschieden gezählt (3,07 gegen 7,07 USD)."""
import os
from unittest import mock

import falsches_claude
from test_launcher import LauferTest

import controlling
import kern
import launcher
import takt


class Zielbudget(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget(100)
        self.story = self.story_bereit()
        with kern.lesen() as db:
            self.ziel = db.execute("SELECT parent FROM eintraege WHERE id = (SELECT parent FROM eintraege WHERE id = ?)", (self.story,)).fetchone()["parent"]

    def zielplan(self, betrag):
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "ziel", self.ziel, "betrieb", betrag))

    def test_ohne_zielplan_nur_die_einheit(self):
        """Nachtrag zu Block 7b (b7b-1), bewusst geändert: Ohne Zielplan gilt nur die Einheit, solange das Ziel in keiner laufenden Planung steht (hier ein
        neues Ziel ohne Planung, Arbeit am Ziel selbst). Steht es in einer laufenden Planung ohne Budget, ist es gesperrt (`ZielOhneBudget`); vorher lief
        auch das nur gegen die Einheit."""
        ziel = self.ziel_bereit()
        self.assertIsNone(controlling.rest_im_ziel(ziel, "betrieb"))
        self.assertIsNone(controlling.rest_im_ziel("", "betrieb"))
        self.ok(launcher.lauf("a1-autor-1", "x", story=ziel))

    def test_lauf_am_ziel_stoppt_am_zielbudget(self):
        self.zielplan(0.92)  # 1 USD
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=1.0, modelUsage={"claude-haiku-5-5": {"costUSD": 1.0}}))
        self.ok(launcher.lauf("a1-autor-1", "x", story=self.story))
        antwort = launcher.lauf("a1-autor-1", "y", story=self.story)
        self.nein(antwort, "budget")
        self.assertEqual((antwort["daten"]["ebene"], antwort["daten"]["ziel"]), ("ziel", self.ziel))
        self.assertEqual(len(self.claude.aufrufe()), 1)
        self.ok(launcher.lauf("a1-autor-2", "anderes", story=""))  # Arbeit ohne Ziel läuft weiter auf dem Topf der Einheit

    def test_deckel_ist_der_rest_des_ziels(self):
        self.zielplan(0.46)  # 0,50 USD
        self.ok(launcher.lauf("a1-autor-1", "x", story=self.story))
        argv = self.claude.aufrufe()[-1]["argv"]
        self.assertAlmostEqual(float(argv[argv.index("--max-budget-usd") + 1]), 0.5, places=2)

    def test_laufende_laeufe_des_ziels_zaehlen(self):
        self.zielplan(2.76)  # 3 USD
        andere = {"run": "L-99", "agent": "a1-autor-2", "instanz": "I-99", "modell": "m", "gegenstand": self.story, "story": self.story, "ziel": self.ziel, "kette": "",
                  "topf": "betrieb", "einheit": "A", "org_version": "", "start": kern.jetzt_iso(), "launcher_pid": os.getpid(),
                  "launcher_start": launcher.prozess_start(os.getpid()), "max_usd": 2.5}
        kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-99" / "prozess.json", andere)
        self.ok(launcher.lauf("a1-autor-1", "x", story=self.story))
        argv = self.claude.aufrufe()[-1]["argv"]
        self.assertAlmostEqual(float(argv[argv.index("--max-budget-usd") + 1]), 0.5, places=2)

    def test_alter_lauf_ohne_ziel_zaehlt_ueber_die_story(self):
        """Prüfung zu 042, Befund 8: `prozess.json` von vor 0.7.0 hat kein `ziel`."""
        self.zielplan(2.76)  # 3 USD
        alt = {"run": "L-98", "agent": "a1-autor-2", "instanz": "I-98", "modell": "m", "gegenstand": self.story, "story": self.story, "kette": "", "topf": "betrieb",
               "einheit": "A", "org_version": "", "start": kern.jetzt_iso(), "launcher_pid": os.getpid(), "launcher_start": launcher.prozess_start(os.getpid()), "max_usd": 2.5}
        kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-98" / "prozess.json", alt)
        self.ok(launcher.lauf("a1-autor-1", "x", story=self.story))
        argv = self.claude.aufrufe()[-1]["argv"]
        self.assertAlmostEqual(float(argv[argv.index("--max-budget-usd") + 1]), 0.5, places=2)

    def test_stab_ohne_gegenstand_zaehlt_nicht_zum_ziel(self):
        self.zielplan(0.92)
        self.lauf_buchen(run="L-1", agent="stabs-agent", story="", topf="steuerung", kosten=4.0)
        self.assertAlmostEqual(controlling.rest_im_ziel(self.ziel, "betrieb")["rest_usd"], 1.0, places=4)
        self.lauf_buchen(run="L-2", agent="a1-autor-1", story=self.story, kosten=0.4)
        self.assertAlmostEqual(controlling.rest_im_ziel(self.ziel, "betrieb")["rest_usd"], 0.6, places=4)

    def test_takt_wartet_und_meldet_einmal_je_ziel(self):
        self.zielplan(0.92)
        self.lauf_buchen(run="L-1", agent="a1-autor-1", story=self.story, kosten=1.0)
        ergebnis = self.ok(takt.einmal())
        self.assertIn({"gegenstand": self.story, "agent": "a1-autor-1", "grund": "zielbudget"}, ergebnis["uebersprungen"])
        self.assertEqual(self.claude.aufrufe(), [])
        meldung = self.letzter("takt.zielbudget_stopp")
        self.assertEqual(meldung["daten"]["ziel"], self.ziel)
        with kern.lesen() as db:
            an = sorted(z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = ?", (f"zielbudget:{self.ziel}",)))
        self.assertEqual(an, ["gruender", "stabs-agent"])
        vorher = len([e for e in kern.nachweise_lesen() if e["art"] == "takt.zielbudget_stopp"])
        self.ok(takt.einmal())
        self.assertEqual(len([e for e in kern.nachweise_lesen() if e["art"] == "takt.zielbudget_stopp"]), vorher, "einmal je Ziel")
        self.zielplan(5)
        self.ok(takt.einmal())
        self.assertIn("a1-autor-1", [a["umgebung"]["COASE_AGENT"] for a in self.claude.aufrufe()], "Mit neuem Budget läuft die Arbeit wieder")

    def test_verwerfen_laesst_die_kosten_beim_ziel(self):
        """Eintrag 048: Verwerfen löscht nichts. Gebuchte Kosten bleiben beim Ziel und zählen gegen sein Budget; ein Ergebnis ist die Story nicht."""
        import backlog
        import buchung
        self.zielplan(2.76)  # 3 USD
        self.lauf_buchen(run="L-1", agent="a1-autor-1", story=self.story, kosten=0.4)
        with kern.lesen() as db:
            buchungen = [tuple(z) for z in db.execute("SELECT * FROM buchungen ORDER BY id")]
        with self.als("a1-po"):
            aufwand = self.ok(buchung.aufwand_je("ziel", self.ziel))
            soll_ist = self.ok(controlling.soll_ist("ziel", self.ziel))
        rest = controlling.rest_im_ziel(self.ziel, "betrieb")
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", self.story, "überholt"))
        with kern.lesen() as db:
            self.assertEqual([tuple(z) for z in db.execute("SELECT * FROM buchungen ORDER BY id")], buchungen)
        with self.als("a1-po"):
            self.assertEqual(self.ok(buchung.aufwand_je("ziel", self.ziel)), aufwand)
            self.assertEqual(self.ok(controlling.soll_ist("ziel", self.ziel)), soll_ist)
            self.assertNotIn(self.story, [z["story"] for z in self.ok(buchung.kosten_je_ergebnis())["zeilen"]])
        self.assertEqual(controlling.rest_im_ziel(self.ziel, "betrieb"), rest)


# --- 0.13.0, Block 7b: Zielbudget je Planung, Gesamtübersicht je Ziel -------------------------------------------------------------------------------------

def laeuft_ohne_budget(test):
    """S-437: Einen Planantrag ohne Budget verweigert die Plattform (`planinhalt_fehlt:budget`, test_planinhalt). Die Sperre b7b gilt weiter für Planungen,
    die ohne Budget laufen (aus dem Stand davor oder in einem anderen Topf). Um sie so herzustellen, ist hier nur dieses Tor aus."""
    import planung
    patcher = mock.patch.object(planung, "_planinhalt_pruefen", lambda db, kennung, ohne=(): None)
    patcher.start()
    test.addCleanup(patcher.stop)


class ZielbudgetJePlanung(LauferTest):
    """Richtung Gruender 14.11.: „Neue Planung, neue Budgets.“ Die Zielsperre zählt nur die Planung, in der das Ziel steht; die Übersicht in `./firma lage` zeigt,
    was das Ziel über alle Planungen gekostet hat, gegen die Summe der Budgets. Kurs 1,0, damit Euro und Dollar gleich sind. Der Deckel je Runde einer Story
    (5 USD) ist hier hoch gesetzt: Gebucht werden Beträge in der Größe echter Zielbudgets."""

    ZIELBUDGET_EUR = None  # Nachtrag zu Block 7b: Die Budgets setzen die Tests hier selbst

    def setUp(self):
        super().setUp()
        laeuft_ohne_budget(self)
        import backlog
        patcher = mock.patch.object(backlog, "DECKEL_USD", 100000.0)
        patcher.start()
        self.addCleanup(patcher.stop)
        kern.konfiguration_setzen(eur_je_usd=1.0)
        self.budget(10000)  # Topf der Einheit: Er soll hier nie der Grund sein
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=0.0, modelUsage={"claude-haiku-5-5": {"costUSD": 0.0}}))

    def zielplan(self, ziel, betrag, topf="betrieb"):
        with self.als(None):
            return self.ok(controlling.plan_setzen_mensch("gruender", "ziel", ziel, topf, betrag))

    def nachplanen(self, ziel):
        import backlog
        with self.als(None):
            return self.ok(backlog.ziel_nachplanen_mensch("gruender", ziel, "zweiter Anlauf"))

    def neue_planung(self, ziel, budget=None):
        """Nachplanen, neue Planung starten (mit `budget` für sie), Feature und Story bis zur Freigabe. Liefert (Planung, Feature, Story)."""
        import backlog
        self.nachplanen(ziel)
        neu = self.planung_offen()
        if budget is not None:
            self.assertEqual(self.zielplan(ziel, budget)["planung"], neu)
        with self.als("einheit-a-po"):
            feature = self.ok(backlog.eintrag_anlegen("feature", "Feature", "Nutzer", "Nutzen", "Lücke", "hoch", parent=ziel, etappe="1", teams=["A1"]))["id"]
            self.ok(backlog.kriterium_setzen(feature, "f1", "m", "zahl"))
            self.ok(backlog.bereit_setzen(feature))
        self.einheiten_fertig(neu)
        story = self.story_eingeplant(neu, feature, 1)
        self.teams_fertig(neu)
        self.planung_freigeben(neu)
        return neu, feature, story

    def hindernis(self, story):
        return takt._hindernis({"art": "umsetzung", "agent": "a1-autor-1", "gegenstand": story, "story": story, "zustand": ""}, kern.modell())

    def zeile(self, ziel, topf="betrieb"):
        import dashboard
        return next(z for z in dashboard.stand()["ziele"] if (z["ziel"], z["topf"]) == (ziel, topf))

    def lage(self):
        import contextlib
        import io
        import cli
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            self.assertEqual(cli.main(["lage"]), 0)
        return ausgabe.getvalue()

    def test_zielbudget_zaehlt_nur_laufende_planung(self):
        f = self.zwei_ziele_abgeschlossen(kosten=90.0, zielbudget=100)
        stand = controlling.rest_im_ziel(f["zb"], "betrieb")
        self.assertEqual((stand["planung"], stand["plan_eur"], stand["ist_usd"]), (f["p"], 100.0, 90.0))
        neu, _, story = self.neue_planung(f["zb"], budget=50)
        stand = controlling.rest_im_ziel(f["zb"], "betrieb")
        self.assertEqual((stand["planung"], stand["plan_eur"], stand["ist_usd"], stand["rest_eur"]), (neu, 50.0, 0.0, 50.0))
        self.lauf_buchen(run="neu-1", story=story, kosten=20.0)
        stand = controlling.rest_im_ziel(f["zb"], "betrieb")
        self.assertEqual((stand["ist_usd"], stand["rest_eur"]), (20.0, 30.0))
        with self.als("a1-po"):
            daten = self.ok(controlling.soll_ist("ziel", f["zb"], "betrieb"))
        zeile = daten["zeilen"][0]
        self.assertEqual(daten["planung"], neu)
        self.assertEqual((zeile["soll_eur"], zeile["ist_eur"], zeile["rest_eur"], zeile["soll_gesamt_eur"], zeile["ist_gesamt_eur"]), (50.0, 20.0, 30.0, 150.0, 110.0))
        with self.als("a1-po"):
            abrechnung = self.ok(controlling.abrechnung("ziel", f["zb"]))
        self.assertEqual([(t["soll_eur"], t["ist_eur"]) for t in abrechnung["toepfe"] if t["topf"] == "betrieb"], [(150.0, 110.0)], "Abrechnung: über alle Planungen")

    def test_altkosten_bremsen_neue_planung_nicht(self):
        """Vorher hing das Budget am Ziel: Nach 120 EUR in PL-a bei 100 EUR Budget stand die neue Planung sofort an `zielbudget`."""
        f = self.zwei_ziele_abgeschlossen(kosten=120.0, zielbudget=100)
        self.assertEqual(controlling.rest_im_ziel(f["zb"], "betrieb")["rest_usd"], 0.0, "PL-a ist aufgebraucht")
        neu, _, story = self.neue_planung(f["zb"], budget=50)
        self.assertIsNone(self.hindernis(story))
        self.ok(launcher.lauf("a1-autor-1", "x", story=story))
        argv = self.claude.aufrufe()[-1]["argv"]
        self.assertAlmostEqual(float(argv[argv.index("--max-budget-usd") + 1]), 2.0, places=4, msg="Deckel des Laufs, nicht der Rest von PL-a")
        self.assertEqual(self.zeile(f["zb"])["ist_gesamt_eur"], 120.0, "Die alten Kosten bleiben im Gesamtwert")

    def test_plan_ziel_setzt_budget_fuer_aktuelle_planung(self):
        import contextlib
        import io
        import cli
        import planung
        # Offen nach Planung: Ein neues Budget überschreibt das der alten Planung nicht, es gilt für die nächste. Ein Ziel am Ende (za) behält seine Planung.
        f = self.zwei_ziele_abgeschlossen(zielbudget=100)
        daten = self.zielplan(f["za"], 30)
        self.assertEqual((daten["planung"], "hinweis" in daten), (f["p"], False))
        daten = self.zielplan(f["zb"], 60)
        self.assertEqual((daten["planung"], daten["gilt_fuer"]), ("", "nächste Planung"))
        self.assertIn(f"Planung {f['p']} des Ziels ist abgeschlossen", daten["hinweis"])
        with kern.lesen() as db:
            self.assertEqual(controlling.zielbudget_eur(db, f["zb"], f["p"], "betrieb"), 100.0)
        self.nachplanen(f["zb"])
        neu = self.planung_offen()
        with kern.lesen() as db:
            self.assertEqual(controlling.zielbudget_eur(db, f["zb"], neu, "betrieb"), 60.0)
        # Ohne Planung: für die nächste; `planung starten` bindet es.
        ziel = self.ziel_bereit()
        daten = self.zielplan(ziel, 40)
        self.assertEqual((daten["planung"], daten["gilt_fuer"]), ("", "nächste Planung"))
        self.assertEqual(self.letzter("controlling.plan_setzen_mensch")["daten"]["planung"], "")
        p = self.planung_offen()
        self.assertEqual(self.letzter("planung.starten")["daten"]["budgets"], {ziel: ["betrieb"]})
        with kern.lesen() as db:
            self.assertEqual((controlling.zielbudget_eur(db, ziel, p, "betrieb"), controlling.zielbudget_eur(db, ziel, "", "betrieb")), (40.0, None))
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            self.assertEqual(cli.main(["plan", "ziel", ziel, "betrieb", "70", "--mensch", "gruender"]), 0)
        self.assertIn(f'"planung": "{p}"', ausgabe.getvalue())
        with kern.lesen() as db:
            self.assertEqual(controlling.zielbudget_eur(db, ziel, p, "betrieb"), 70.0)
        with self.als(None):  # Entfernen vor der Umsetzung: Das Budget gilt wieder für die nächste Planung.
            self.ok(planung.entfernen_mensch("gruender", p, ziel))
        with kern.lesen() as db:
            self.assertEqual((controlling.zielbudget_eur(db, ziel, p, "betrieb"), controlling.zielbudget_eur(db, ziel, "", "betrieb")), (None, 70.0))
        self.assertEqual(self.letzter("planung.entfernen")["daten"]["budgets"], ["betrieb"])
        hilfe = io.StringIO()
        with contextlib.redirect_stdout(hilfe), self.assertRaises(SystemExit):
            cli.main(["plan", "--help"])
        self.assertIn("laufende Planung des Ziels", hilfe.getvalue())

    def test_lage_zeigt_gesamtwert_ueber_planungen(self):
        import dashboard
        f = self.zwei_ziele_abgeschlossen(kosten=90.0, zielbudget=100)
        neu, _, story = self.neue_planung(f["zb"], budget=50)
        self.lauf_buchen(run="neu-1", story=story, kosten=30.0)
        zeile = self.zeile(f["zb"])
        self.assertEqual((zeile["planungen"], zeile["planung"], zeile["budget_planung_eur"], zeile["ist_planung_eur"], zeile["budget_gesamt_eur"],
                          zeile["ist_gesamt_eur"], zeile["hinweise"]), (2, neu, 50.0, 30.0, 150.0, 120.0, []))
        text = self.lage()
        self.assertIn("## Budget je Ziel über alle Planungen (EUR)", text)
        self.assertIn(f"| {f['zb']} | betrieb | 2 | {neu} | 50.00 | 30.00 | 150.00 | 120.00 |  |", text)
        self.assertNotIn(f"| {f['za']} |", text, "Ein Ziel ohne Budget und ohne Kosten hat keine Zeile")
        with self.als(None):
            self.ok(dashboard.erzeugen())
        self.assertIn(f"| {f['zb']} | betrieb | 2 | {neu} |", (kern.laufzeit() / "dashboards" / "unternehmen.md").read_text(encoding="utf-8"))

    def test_mehrkosten_hinweis_ab_25_prozent(self):
        # Über zwei Planungen und ohne Sperre: PL-a 10 EUR Budget bei 90 Ist, PL-b 50 bei 0. Summe 60, Ist 90 (≥ 75): Mehrkosten, die Arbeit läuft.
        f = self.zwei_ziele_abgeschlossen(kosten=90.0, zielbudget=10)
        neu, _, story = self.neue_planung(f["zb"], budget=50)
        zeile = self.zeile(f["zb"])
        self.assertEqual((zeile["budget_gesamt_eur"], zeile["ist_gesamt_eur"], zeile["hinweise"]), (60.0, 90.0, ["Mehrkosten"]))
        self.assertIsNone(self.hindernis(story), "Mehrkosten sind ein Hinweis, keine Sperre")
        self.ok(launcher.lauf("a1-autor-1", "x", story=story))
        # Ein Ziel ohne Budget der neuen Planung: kein Mehrkosten-Vergleich gegen 0. Nachtrag zu Block 7b (b7b-1), bewusst geändert: Der Hinweis sagt jetzt,
        # dass das Ziel gesperrt ist (vorher „keine Zielsperre“); vor dem Start steht dort, dass die nächste Planung ohne Budget gesperrt sein wird.
        g = self.zwei_ziele_abgeschlossen(zielbudget=10)
        self.nachplanen(g["zb"])
        self.assertEqual(self.zeile(g["zb"])["hinweise"], [controlling.OHNE_BUDGET_NAECHSTE])
        self.planung_offen()
        self.assertEqual(self.zeile(g["zb"])["hinweise"], [controlling.OHNE_BUDGET_GESPERRT])
        # Die Schwelle: 25 % über der Summe der Budgets, auf Cent gerundet. Ein Ziel ohne Planung, Budget für die nächste, Kosten am Ziel selbst.
        ziel = self.ziel_bereit()
        self.zielplan(ziel, 100)
        self.lauf_buchen(run="mk-1", story=ziel, kosten=124.99)
        self.assertEqual(self.zeile(ziel)["hinweise"], [], "24,99 % darüber: noch kein Hinweis")
        self.lauf_buchen(run="mk-2", story=ziel, kosten=0.01)
        self.assertEqual((self.zeile(ziel)["ist_gesamt_eur"], self.zeile(ziel)["mehrkosten"]), (125.0, True))
        self.assertIn(f"| {ziel} | betrieb | 0 | nächste Planung | 100.00 | 125.00 | 100.00 | 125.00 | Mehrkosten |", self.lage())

    def test_vorlage_zeigt_vorher_zeile(self):
        import cli
        import planung
        f = self.zwei_ziele_abgeschlossen(kosten=90.0, zielbudget=100)
        neu, _, story = self.neue_planung(f["zb"], budget=50)
        self.lauf_buchen(run="neu-1", story=story, kosten=30.0)
        kern.konfiguration_setzen(eur_je_usd=0.92)
        with self.als(None):
            vorlage = self.ok(planung.zeigen_mensch(neu))
            alt = self.ok(planung.zeigen_mensch(f["p"]))
        ziel = vorlage["ziele"][0]
        self.assertEqual((ziel["id"], ziel["vorher"], ziel["vorher_eur"], ziel["vorher_planungen"]), (f["zb"], "vorher: 82.80 EUR", 82.8, [f["p"]]))
        self.assertEqual(sum(s["messung"]["kosten_usd"] for s in vorlage["sprints"]), 30.0, "Das Ist der Planung bleibt die eigene Planung")
        self.assertEqual([(z["id"], "vorher" in z) for z in alt["ziele"]], [(f["za"], False)])
        zeilen = cli._vorher_zeilen(neu)
        self.assertEqual(zeilen, [f"  Ziel {f['zb']}, nachgeplant aus {f['p']}: vorher: 82.80 EUR; Zielbudget dieser Planung: betrieb 50.00 EUR"])
        import freigabe  # Was Gruender im Dialog `./firma freigabe` zur Planung sieht (hier die erteilte Zeile, dieselbe Darstellung)
        antrag = next(z for z in self.ok(freigabe.liste_mensch(""))["freigaben"] if z["art"] == "planung" and z["gegenstand"]["planung"] == neu)
        self.assertIn(zeilen[0], cli._freigabe_zeile(antrag).splitlines())
        with kern.lesen() as db:
            self.assertIn(f"{f['zb']} vorher: 82.80 EUR", planung._auftrag_vorlage(db, neu))
            self.assertNotIn("vorher:", planung._auftrag_vorlage(db, f["p"]))

    def test_wiederholung_100_budget_90_ist_nachplanen_50(self):
        """Wiederholung (Richtung Gruender 14.11.): Ziel in PL-a mit 100 EUR Budget und 90 EUR Ist, nicht abgenommen, nachgeplant; PL-b mit 50 EUR Budget. Die Sperre
        greift erst bei 50 EUR Ist in PL-b; die Übersicht zeigt 140 EUR Ist bei 150 EUR Budget."""
        f = self.zwei_ziele_abgeschlossen(kosten=90.0, zielbudget=100)
        neu, _, story = self.neue_planung(f["zb"], budget=50)
        self.lauf_buchen(run="wh-49", story=story, kosten=49.0)
        self.assertIsNone(self.hindernis(story))
        self.ok(launcher.lauf("a1-autor-1", "x", story=story))
        argv = self.claude.aufrufe()[-1]["argv"]
        self.assertAlmostEqual(float(argv[argv.index("--max-budget-usd") + 1]), 1.0, places=4, msg="Deckel ist der Rest von PL-b")
        self.lauf_buchen(run="wh-50", story=story, kosten=1.0)
        self.assertEqual(self.hindernis(story), "zielbudget")
        antwort = launcher.lauf("a1-autor-1", "y", story=story)
        self.nein(antwort, "budget")
        self.assertEqual((antwort["daten"]["ebene"], antwort["daten"]["ziel"], antwort["daten"]["planung"]), ("ziel", f["zb"], neu))
        zeile = self.zeile(f["zb"])
        self.assertEqual((zeile["ist_gesamt_eur"], zeile["budget_gesamt_eur"], zeile["ist_planung_eur"], zeile["budget_planung_eur"], zeile["planungen"],
                          zeile["mehrkosten"]), (140.0, 150.0, 50.0, 50.0, 2, False))
        self.assertIn(f"| {f['zb']} | betrieb | 2 | {neu} | 50.00 | 50.00 | 150.00 | 140.00 |  |", self.lage())
        ergebnis = self.ok(takt.einmal())
        self.assertIn({"gegenstand": story, "agent": "a1-autor-1", "grund": "zielbudget"}, ergebnis["uebersprungen"])
        self.assertIn("nicht frühere Planungen", self.letzter_text(f"zielbudget:{f['zb']}"))

    def letzter_text(self, vorgang):
        with kern.lesen() as db:
            return db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ? ORDER BY rowid DESC LIMIT 1", (vorgang,)).fetchone()["inhalt"]


# --- Nachtrag zu Block 7b (Richtung Gruender 14.11.): Ziel ohne Budget der Planung gesperrt (b7b-1), Ampel GELB bei Mehrkosten (b7b-5) ---------------------------

class ZielOhneBudget(LauferTest):
    """b7b-1: Ein Ziel in einer laufenden Planung ohne Budget für diese Planung ist gesperrt, für neue und für nachgeplante Ziele; Läufe an seinen Einträgen
    verweigern `zielbudget_fehlt`, bis Gruender ein Budget für diese Planung setzt. Beim Start bekommen Gruender und der Stab je solchem Ziel eine Systemnachricht.
    b7b-5: Mehrkosten über alle Planungen setzen die Ampel auf GELB, ohne Sperre; ROT hat Vorrang. Die Budgets setzen die Tests hier selbst."""
    ZIELBUDGET_EUR = None

    def setUp(self):
        super().setUp()
        laeuft_ohne_budget(self)
        self.budget(10000)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=0.0, modelUsage={"claude-haiku-5-5": {"costUSD": 0.0}}))

    def ziel_der(self, story):
        import buchung
        with kern.lesen() as db:
            return buchung.ziel_von(db, story)

    def hindernis(self, story):
        return takt._hindernis({"art": "umsetzung", "agent": "a1-autor-1", "gegenstand": story, "story": story, "zustand": ""}, kern.modell())

    def zielplan(self, ziel, betrag, topf="betrieb"):
        with self.als(None):
            return self.ok(controlling.plan_setzen_mensch("gruender", "ziel", ziel, topf, betrag))

    def nachrichten(self, vorgang):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT an, inhalt FROM nachrichten WHERE vorgang = ? ORDER BY an, rowid", (vorgang,))]

    def test_ziel_ohne_budget_gesperrt(self):
        story = self.story_bereit()
        ziel, p = self.ziel_der(story), self.planung_von(story)["id"]
        antwort = launcher.lauf("a1-autor-1", "x", story=story)
        self.nein(antwort, "zielbudget_fehlt")
        self.assertEqual((antwort["daten"]["ziel"], antwort["daten"]["planung"], antwort["daten"]["topf"]), (ziel, p, "betrieb"))
        self.assertIn(f"./firma plan ziel {ziel} betrieb", antwort["daten"]["ersatz"])
        self.assertEqual(self.claude.aufrufe(), [])
        self.assertEqual(self.hindernis(story), "zielbudget_fehlt")
        self.assertIsNone(controlling.rest_im_ziel(ziel, "betrieb"), "Die Sperre ist kein Rest von 0, sie hat einen eigenen Grund")
        self.ok(launcher.lauf("a1-autor-2", "anderes", story=""))  # Arbeit ohne Ziel läuft weiter auf dem Topf der Einheit
        with kern.lesen() as db:
            self.assertEqual(controlling.zielbudget_fehlt(db, ziel, "steuerung"), "", "Topf steuerung hat nie ein Zielbudget und sperrt nie")
        self.lauf_buchen(run="alt-1", story=story, kosten=0.1)  # Die Übersicht hat eine Zeile, sobald es Ist oder Budget gibt
        self.assertEqual(next(z for z in controlling.ziele_uebersicht() if z["ziel"] == ziel and z["topf"] == "betrieb")["hinweise"], [controlling.OHNE_BUDGET_GESPERRT])
        # Der Takt überspringt die Arbeit und meldet das Ziel einmal an Stab und Gruender, mit eigenem Text.
        ergebnis = self.ok(takt.einmal())
        self.assertIn((story, "zielbudget_fehlt"), [(u["gegenstand"], u["grund"]) for u in ergebnis["uebersprungen"]])
        self.assertNotIn("a1-autor-1", [a["umgebung"]["COASE_AGENT"] for a in self.claude.aufrufe()])
        meldungen = self.nachrichten(f"zielbudget:{ziel}")
        self.assertEqual([z["an"] for z in meldungen], ["gruender", "stabs-agent"])
        self.assertIn(f"Planung {p} hat für das Ziel kein Zielbudget", meldungen[0]["inhalt"])
        self.assertEqual(self.letzter("takt.zielbudget_stopp")["daten"], {"ziel": ziel, "grund": "zielbudget_fehlt"})
        self.assertIn(ziel, takt.zielbudget_stopps())
        # Nachgeplant: Das Ziel hatte in der alten Planung ein Budget, die neue hat keins. Auch dann gesperrt.
        f = self.zwei_ziele_abgeschlossen(zielbudget=100)
        with self.als(None):
            import backlog
            self.ok(backlog.ziel_nachplanen_mensch("gruender", f["zb"], "Rest"))
        neu = self.planung_offen()
        with kern.lesen() as db:
            self.assertEqual(controlling.zielbudget_fehlt(db, f["zb"], "betrieb"), neu)
            self.assertEqual(controlling.zielbudget_fehlt(db, f["za"], "betrieb"), "", "Ziel am Ende, Planung abgeschlossen: keine Sperre")

    def test_nachricht_bei_start_ohne_budget(self):
        import backlog
        import planung
        f = self.zwei_ziele_abgeschlossen(zielbudget=100)
        with self.als(None):
            self.ok(backlog.ziel_nachplanen_mensch("gruender", f["zb"], "Rest"))
        neu, mit = self.ziel_bereit(), self.ziel_bereit()
        self.zielplan(mit, 50)  # für die nächste Planung, `planung starten` bindet es
        with self.als(None):
            daten = self.ok(planung.starten_mensch("gruender", 2))
        self.assertEqual(daten["ohne_budget"], [f["zb"], neu], "nachgeplant und neu gleich; das Ziel mit Budget nicht")
        self.assertEqual(self.letzter("planung.starten")["daten"]["ohne_budget"], [f["zb"], neu])
        for ziel in (f["zb"], neu):
            meldungen = [z for z in self.nachrichten(f"zielbudget_fehlt:{ziel}") if f"Planung {daten['id']}:" in z["inhalt"]]
            self.assertEqual([z["an"] for z in meldungen], ["gruender", "stabs-agent"], ziel)
            self.assertIn(f"./firma plan ziel {ziel} <topf> <betrag_eur> --mensch gruender", meldungen[0]["inhalt"])
            self.assertIn("zielbudget_fehlt", meldungen[0]["inhalt"])
        self.assertEqual(self.nachrichten(f"zielbudget_fehlt:{mit}"), [])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT decke, code, von FROM nachrichten WHERE vorgang = ? AND an = 'stabs-agent' ORDER BY rowid DESC LIMIT 1",
                                        (f"zielbudget_fehlt:{neu}",)).fetchone()[:], ("auto", "info.system.notice", "planung"))

    def test_budget_setzen_hebt_sperre(self):
        story = self.story_bereit()
        ziel, p = self.ziel_der(story), self.planung_von(story)["id"]
        self.ok(takt.einmal())
        self.assertIn(f"zielbudget:{ziel}", [s for s in self.stehend()])
        self.zielplan(ziel, 20, topf="weiterentwicklung")
        self.assertEqual(self.hindernis(story), "zielbudget_fehlt", "je Topf: ein Budget in weiterentwicklung hebt die Sperre in betrieb nicht")
        self.assertEqual(self.zielplan(ziel, 5)["planung"], p, "das Budget gilt für die laufende Planung")
        self.assertIsNone(self.hindernis(story))
        self.ok(launcher.lauf("a1-autor-1", "x", story=story))
        self.assertEqual(self.claude.aufrufe()[-1]["umgebung"]["COASE_AGENT"], "a1-autor-1")
        self.assertNotIn(controlling.OHNE_BUDGET_GESPERRT, next(z for z in controlling.ziele_uebersicht() if z["ziel"] == ziel and z["topf"] == "betrieb")["hinweise"])
        self.ok(takt.einmal())
        self.assertNotIn(f"zielbudget:{ziel}", self.stehend(), "Mit Budget fällt die Marke")

    def stehend(self):
        import backlog
        with kern.lesen() as db:
            return backlog.gemeldet_aktuell(db)

    def mehrkosten(self):
        """Ein Ziel ohne Planung mit 100 EUR Budget für die nächste, Kosten am Ziel selbst (Kurs 1,0). Liefert das Ziel."""
        kern.konfiguration_setzen(eur_je_usd=1.0)
        ziel = self.ziel_bereit()
        self.zielplan(ziel, 100)
        self.lauf_buchen(run="mk-1", story=ziel, kosten=124.99)
        return ziel

    def test_ampel_gelb_bei_mehrkosten(self):
        import backlog
        import dashboard
        ziel = self.mehrkosten()
        self.assertEqual(dashboard._ampel(dashboard.stand()), "GRÜN", "24,99 % darüber: noch kein Hinweis, die Ampel bleibt")
        self.lauf_buchen(run="mk-2", story=ziel, kosten=0.01)
        erwartet = f"Mehrkosten {ziel} (betrieb): Ist 125.00 EUR bei Budget 100.00 EUR über alle Planungen, 25.00 EUR darüber"
        self.assertEqual(dashboard._ampel(dashboard.stand()), f"GELB: {erwartet}")
        self.assertIn(f"**Lage: GELB: {erwartet}**", dashboard.unternehmen())
        # Ein anderer Grund für GELB verdeckt die Mehrkosten nicht.
        self.budget(150)
        self.assertEqual(dashboard._ampel(dashboard.stand()), f"GELB: offene Einwände oder Budget über 80 %; {erwartet}")

    def test_mehrkosten_sperren_nicht(self):
        """Keine Sperre: zb hat in der alten Planung 10 EUR Budget bei 90 EUR Ist, in der neuen 50 EUR. Summe 60, Ist 90: Mehrkosten, die neue Planung läuft."""
        import backlog
        import dashboard
        kern.konfiguration_setzen(eur_je_usd=1.0)
        with mock.patch.object(backlog, "DECKEL_USD", 100000.0):  # Deckel je Runde (5 USD) hoch, wie in ZielbudgetJePlanung
            f = self.zwei_ziele_abgeschlossen(kosten=90.0, zielbudget=10)
        # Keine Sperre: zb hat in der alten Planung 10 EUR Budget bei 90 EUR Ist, in der neuen 50 EUR. Summe 60, Ist 90: Mehrkosten, die neue Planung läuft.
        with self.als(None):
            self.ok(backlog.ziel_nachplanen_mensch("gruender", f["zb"], "Rest"))
        self.zielplan(f["zb"], 50)
        neu = self.planung_offen()
        stand = controlling.rest_im_ziel(f["zb"], "betrieb")
        self.assertEqual((stand["planung"], stand["rest_eur"]), (neu, 50.0))
        with kern.lesen() as db:
            self.assertEqual(controlling.zielbudget_fehlt(db, f["zb"], "betrieb"), "")
        lage = dashboard._ampel(dashboard.stand())
        self.assertTrue(lage.startswith("GELB: Mehrkosten "), lage)
        self.assertIn(f"{f['zb']} (betrieb): Ist 90.00 EUR bei Budget 60.00 EUR über alle Planungen, 30.00 EUR darüber", lage)

    def test_rot_hat_vorrang_vor_mehrkosten(self):
        import dashboard
        ziel = self.mehrkosten()
        self.lauf_buchen(run="mk-2", story=ziel, kosten=0.01)
        self.assertTrue(dashboard._ampel(dashboard.stand()).startswith("GELB: Mehrkosten"))
        kern.json_schreiben(launcher.notbremse_datei(), {"ursache": "kontingent", "anzahl": 3, "run": "L-1", "seit": kern.jetzt_iso()})
        self.assertEqual(dashboard._ampel(dashboard.stand()), "ROT: Notbremse des Takts (kontingent)")
        kern.stop_pfad().write_text("x", encoding="utf-8")
        self.assertEqual(dashboard._ampel(dashboard.stand()), "ROT: STOP aktiv")
        kern.stop_pfad().unlink()
        launcher.notbremse_datei().unlink()
        self.assertTrue(dashboard._ampel(dashboard.stand()).startswith("GELB: Mehrkosten"))
