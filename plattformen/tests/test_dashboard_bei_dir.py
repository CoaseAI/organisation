# Herkunft: test_dashboard_0150.py (S-685: nach Version benannte Datei aufgelöst, Klassen und Methoden unverändert übernommen).
# Geprüfte Module: dashboard (alle Klassen), dazu cli, tokenbericht und austausch über die Anzeige.
"""0.15.0, Baustein d: Dashboard-Scheibe (Spec D1 bis D6). „Bei dir“, Prozent je Ziel, Token, Tragfähigkeit, Runden und Rückgabegründe."""
import contextlib
import io
from datetime import datetime, timedelta, timezone
from unittest import mock

from hilfe import FirmaTest

import aussen
import austausch
import bus
import cli
import dashboard
import freigabe
import kern

GEHEIM = ("GEHEIM-WARUM-7f3", "GEHEIM-ZWECK-7f3", "GEHEIM-ESKALATION-7f3")


def um(zeit):
    return mock.patch.object(kern, "jetzt", return_value=zeit)


class BeiDir(FirmaTest):
    def punkte(self, mit_text=False):
        with kern.lesen() as db:
            return dashboard.bei_dir(db, mit_text=mit_text)

    def rufe(self, *argumente):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(list(argumente))
        return code, ausgabe.getvalue()

    def drei_arten(self):
        """Eine Freigabe ohne Ziel (Art kosten), ein Außenschritt an einem offenen Ziel (blockiert) und eine Eskalation an Gruender, in dieser Zeitfolge."""
        start = datetime(2026, 11, 14, 8, 0, tzinfo=timezone.utc)
        with um(start):
            ziel = self.ziel_bereit()
            antrag = self.ok(freigabe.freigabe_anfragen("kosten", "Kurs", GEHEIM[0], "r", "r", "n", gegenstand={"eur_je_usd": 0.9}))["id"]
        with um(start + timedelta(hours=1)):
            schritt = self.ok(aussen.aussenschritt_anlegen("probe", ziel, GEHEIM[1], "Log", wirkung="keine"))["id"]
        with um(start + timedelta(hours=2)), kern.transaktion() as db:
            nachricht = bus.systemnachricht(db, "a1-po", "gruender", "escalation.raise", ziel, GEHEIM[2])
        return ziel, antrag, schritt, nachricht

    def test_danach_fuer_jede_art(self):
        """Spec D1: Danach aus fester Tabelle je Art im Code. Jede Art einer Freigabe und eines Außenschritts hat einen Eintrag."""
        fehlt = [f"freigabe:{a}" for a in freigabe.ARTEN if f"freigabe:{a}" not in dashboard.DANACH]
        fehlt += [f"aussenschritt:{a}" for a in aussen.ARTEN if f"aussenschritt:{a}" not in dashboard.DANACH]
        self.assertEqual(fehlt, [])
        for art in ("eskalation", "offen_nach_planung", "halt", "zielbudget", "mehrkosten"):
            self.assertIn(art, dashboard.DANACH)

    def test_rangfolge_ziel_und_texte(self):
        ziel, antrag, schritt, nachricht = self.drei_arten()
        punkte = self.punkte(mit_text=True)
        self.assertEqual([p["kennung"] for p in punkte], [schritt, antrag, nachricht], "blockiert zuerst, dann das Älteste")
        self.assertEqual([p["blockiert"] for p in punkte], [True, False, False])
        self.assertEqual([p["ziel"] for p in punkte], [ziel, "", ziel])
        self.assertEqual(punkte[0]["danach"], dashboard.DANACH["aussenschritt:probe"])
        self.assertEqual(punkte[1]["wozu"], GEHEIM[0])
        self.assertIn(GEHEIM[2], punkte[2]["wozu"])
        zeilen = dashboard.bei_dir_zeilen(punkte, mit_text=True)
        self.assertTrue(zeilen[1].startswith(dashboard.OHNE_ZIEL), "ein Punkt ohne Ziel zeigt „ohne Ziel“, nicht nichts")
        self.assertIn(f"`./firma aussen zeigen {schritt}`", zeilen[0])

    def test_kosten_entscheiden_bei_gleichem_alter(self):
        zeit = datetime(2026, 11, 14, 8, 0, tzinfo=timezone.utc)
        with um(zeit):
            za, zb = self.ziel_bereit(), self.ziel_bereit()
            with kern.transaktion() as db:
                for z in (za, zb):
                    bus.systemnachricht(db, "a1-po", "gruender", "escalation.raise", z, "x")
            with kern.transaktion() as db:
                db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, "
                           "kosten_usd, is_error, permission_denials) VALUES ('r1', 'a1-po', '1', 'm', '', '', '', ?, 'betrieb', 'A', 'A1', '', '', 0, 0, 3.0, 0, '[]')",
                           (zb,))
        self.assertEqual([p["ziel"] for p in self.punkte()], [zb, za], "gleiches Alter: höhere gebundene Kosten zuerst")

    def test_hoechstens_fuenf_und_weitere(self):
        with kern.transaktion() as db:
            for i in range(7):
                bus.systemnachricht(db, "a1-po", "gruender", "escalation.raise", f"V-{i}", "x")
        zeilen = dashboard.bei_dir_zeilen(self.punkte())
        self.assertEqual(len(zeilen), 6)
        self.assertEqual(zeilen[-1], "und 2 weitere: `./firma lage`")
        code, text = self.rufe("status")  # S-1742: status kürzt nicht, das tun Tagesblatt und Bericht
        self.assertEqual(code, 0)
        self.assertIn("Bei dir: 7", text)
        self.assertNotIn("weitere: `./firma lage`", text)
        self.assertEqual(sum(1 for z in text.splitlines() if z.startswith("  ") and "escalation" not in z and "eskalation" in z), 7)

    def test_leer(self):
        code, text = self.rufe("status")
        self.assertIn("Bei dir: nichts", text)
        self.assertIn("## Bei dir (0)", dashboard.unternehmen())

    def test_texte_nur_lokal(self):
        """Spec D1: Wozu und Danach nur lokal. Der Bericht an die Grundstruktur (`austausch.bericht`) trägt keinen Text Gruenders und keinen der Agenten hinaus."""
        ziel, antrag, schritt, nachricht = self.drei_arten()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET was = 'GEHEIM-TITEL-7f3' WHERE id = ?", (ziel,))
        self.ok(austausch.bericht())
        ordner = kern.laufzeit() / "bericht"
        bericht = "".join(p.read_text(encoding="utf-8") for p in sorted(ordner.glob("*.md")))
        self.assertIn("## Bei dir (3)", bericht)
        self.assertIn(schritt, bericht)
        for geheim in (*GEHEIM, "GEHEIM-TITEL-7f3", dashboard.DANACH["aussenschritt:probe"]):
            self.assertNotIn(geheim, bericht)
        self.assertNotIn(GEHEIM[0], str(dashboard.stand()))
        lokal = dashboard.unternehmen(lokal=True)
        for geheim in (*GEHEIM, "GEHEIM-TITEL-7f3", dashboard.DANACH["aussenschritt:probe"]):
            self.assertIn(geheim, lokal)
        self.ok(dashboard.erzeugen())
        self.assertIn(GEHEIM[1], (kern.laufzeit() / "dashboards" / "unternehmen.md").read_text(encoding="utf-8"))
        code, text = self.rufe("lage")
        self.assertIn(GEHEIM[0], text)


class Fortschritt(FirmaTest):
    def stufe(self, eintrag, schluessel, stufe, pruefart=None):
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET stufe = ?" + (", pruefart = ?" if pruefart else "") + " WHERE eintrag = ? AND schluessel = ?",
                       (stufe, *((pruefart,) if pruefart else ()), eintrag, schluessel))

    def zahlen(self, ziel):
        with kern.lesen() as db:
            return dashboard.ziel_fortschritt(db, ziel)

    def ergebnis(self, eintrag, schluessel, status):
        import ergebnisse
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, eintrag, schluessel, status, "messung", "Messbericht Zeile 3", "unternehmensarchitekt")

    def test_kein_muss_und_keine_story(self):
        ziel = self.ziel_bereit()
        f = self.zahlen(ziel)
        self.assertEqual((f["stories"], f["umsetzung_prozent"], f["muss"], f["muss_prozent"], f["wahl"]), (0, None, {"erfuellt": 0, "gesamt": 0}, None, False))
        zeile = dashboard.fortschritt_zeile(f)
        self.assertIn("kein Muss", zeile)
        self.assertIn("Umsetzung - (keine Story)", zeile)
        self.assertNotIn("0 von 0 (", zeile)

    def test_muss_aus_dem_speicher_und_wahl_fuer_den_stab(self):
        ziel = self.ziel_bereit()
        self.stufe(ziel, "k1", "muss")
        feature = self.feature_bereit(ziel)
        story = self.story_abgenommen(feature)
        self.stufe(story, "s1", "muss")  # Baustein c: die Abnahme hat s1 mit Quelle abnahme als erfüllt eingetragen
        self.stufe(feature, "f1", "soll")
        f = self.zahlen(ziel)
        self.assertEqual((f["stories"], f["abgenommen"], f["umsetzung_prozent"]), (1, 1, 100))
        self.assertEqual((f["muss"], f["muss_ziel"], f["soll"]), ({"erfuellt": 1, "gesamt": 2}, {"erfuellt": 0, "gesamt": 1}, {"erfuellt": 0, "gesamt": 1}))
        self.assertTrue(f["wahl"], "Umsetzung 100 %, Muss darunter: der Stab bereitet die Wahl vor")
        self.assertIn(dashboard.FORTSCHRITT_WER, dashboard.fortschritt_zeile(f))
        self.ergebnis(ziel, "k1", "erfuellt")
        self.assertEqual(self.zahlen(ziel)["muss"], {"erfuellt": 2, "gesamt": 2})
        self.ergebnis(ziel, "k1", "nicht_erfuellt")  # das jüngste Ergebnis gilt
        self.assertEqual(self.zahlen(ziel)["muss"], {"erfuellt": 1, "gesamt": 2})
        self.ergebnis(ziel, "k1", "erfuellt")
        self.ergebnis(story, "s1", "erfuellt")
        f = self.zahlen(ziel)
        self.assertEqual((f["muss_prozent"], f["wahl"]), (100, False))
        self.assertIn(f"{ziel} · Umsetzung 100 % (1 von 1 Stories) · Muss 2 von 2 (100 %) · Soll 0 von 1 · Kann 0 von 0", dashboard.fortschritt_zeile(f))

    def test_tor_kriterium_einer_abgenommenen_story_gilt_als_erfuellt(self):
        """test, linter, schema und fachreview werden nicht in den Speicher gespiegelt. Ohne Ausnahme bliebe Muss für immer unter 100 %."""
        ziel = self.ziel_bereit()
        feature = self.feature_bereit(ziel)
        story = self.story_abgenommen(feature)
        self.stufe(story, "s1", "muss", pruefart="test")
        offen = self.story_bereit(feature)
        self.stufe(offen, "s1", "muss", pruefart="test")
        f = self.zahlen(ziel)
        self.assertEqual((f["muss"], f["umsetzung_prozent"]), ({"erfuellt": 1, "gesamt": 2}, 50), "an der offenen Story bleibt es offen")

    def test_verworfene_zaehlen_nicht(self):
        ziel = self.ziel_bereit()
        feature = self.feature_bereit(ziel)
        self.story_abgenommen(feature)
        weg = self.story_bereit(feature)
        self.stufe(weg, "s1", "muss")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (weg,))
        f = self.zahlen(ziel)
        self.assertEqual((f["stories"], f["umsetzung_prozent"], f["muss"]["gesamt"]), (1, 100, 0))

    def test_anzeige_in_status_lage_und_stand(self):
        ziel = self.ziel_bereit()
        self.stufe(ziel, "k1", "muss")
        self.assertEqual([f["ziel"] for f in dashboard.stand()["fortschritt"]], [ziel])
        self.assertIn("## Prozent je Ziel", dashboard.unternehmen())
        code, text = BeiDir.rufe(self, "status")
        self.assertIn(f"Ziel {ziel} · Umsetzung - (keine Story) · Muss 0 von 1 (0 %)", text)


class Token(FirmaTest):
    def buchen(self, run, zeit, kosten, modell="claude-haiku-5-5"):
        import buchung
        ergebnis = {"is_error": False, "duration_ms": 1000, "num_turns": 1, "total_cost_usd": kosten, "permission_denials": [],
                    "modelUsage": {modell: {"inputTokens": 10, "outputTokens": 20, "cacheReadInputTokens": 300, "cacheCreationInputTokens": 4, "costUSD": kosten}}}
        with um(zeit):
            self.ok(buchung.lauf_buchen(run, "a1-autor-1", "1", modell, ergebnis, topf="betrieb", org_version="0.3.0", ausloeser_code="test.dashboard"))

    def test_je_tag_gleich_der_summe_der_buchungen(self):
        import tokenbericht
        heute = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)
        self.buchen("r1", heute - timedelta(days=1), 0.25)
        self.buchen("r2", heute - timedelta(days=1, hours=2), 0.5, modell="claude-sonnet-5-6")
        self.buchen("r3", heute, 1.0)
        self.buchen("r4", heute - timedelta(days=9), 7.0)  # außerhalb des Fensters
        with um(heute):
            daten = self.ok(kern.antwortet(tokenbericht.bericht)(3))
        self.assertEqual(daten["tage"], ["2026-11-13", "2026-11-14", "2026-11-15"])
        firma = daten["firma"]
        self.assertEqual((firma["2026-11-13"]["laeufe"], firma["2026-11-13"]["usd"]), (0, 0.0), "in der Firma heißt ohne Buchung wirklich nichts gelaufen")
        tag = firma["2026-11-14"]
        self.assertEqual((tag["laeufe"], tag["usd"], tag["input_tokens"], tag["cache_read"]), (2, 0.75, 20, 600))
        self.assertEqual(sorted(tag["modelle"]), ["claude-haiku-5-5", "claude-sonnet-5-6"])
        with kern.lesen() as db:
            summe = db.execute("SELECT SUM(kosten_usd) FROM buchungen WHERE ts LIKE '2026-11-14%'").fetchone()[0]
        self.assertAlmostEqual(tag["usd"], summe)
        self.assertIn("| 2026-11-15 | 1 | 10 | 20 | 300 | 4 | 1.00 |", daten["text"])

    def test_cli_token_und_tage_ungueltig(self):
        heute = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)
        self.buchen("r1", heute, 0.5)
        with um(heute):
            code, text = BeiDir.rufe(self, "token", "--tage", "2")
        self.assertEqual(code, 0)
        self.assertIn("| 2026-11-15 | 1 |", text)
        self.assertIn("| 2026-11-14 | 0 |", text)
        for falsch in ("0", "91"):
            code, text = BeiDir.rufe(self, "token", "--tage", falsch)
            self.assertEqual((code, text.strip()), (1, "REFUSED tage_ungueltig"))
        self.assertIn("## Token und Kosten je Tag (UTC, Firma)", dashboard.unternehmen())


class Rueckgaben(FirmaTest):
    def test_lage_je_art_team_runden_und_wiederholung_ohne_grund(self):
        import backlog
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.zurueckgeben(story, "GEHEIM-GRUND-7f3", art="einwand", kriterium="s1"))
        import ergebnisse
        with kern.transaktion() as db:
            for _ in range(2):
                ergebnisse.rueckgabe_schreiben(db, story, 3, "einwand", "takt", kriterium="s1", automatisch=True, grund="GEHEIM-GRUND-7f3")
        with kern.lesen() as db:
            r = dashboard.rueckgaben_lage(db)
        self.assertEqual((r["gesamt"], r["automatisch"], r["je_art"], r["je_team"]), (3, 2, [["einwand", 3, 2]], [["A1", 3]]))
        self.assertEqual(r["wiederholt"], [{"team": "A1", "art": "einwand", "kriterium": "s1", "anzahl": 3, "stories": [story]}])
        self.assertEqual(r["runden"], {2: 1})
        lage = dashboard.unternehmen()
        self.assertIn("## Runden und Rückgabegründe (7 Tage)", lage)
        self.assertIn(f"| A1 | einwand | s1 | 3 | {story} |", lage)
        self.assertIn(dashboard.WIEDERHOLT_WER, lage)
        self.assertNotIn("GEHEIM-GRUND-7f3", lage + str(dashboard.stand()) + dashboard.unternehmen(lokal=True))


class Tragfaehigkeit(FirmaTest):
    JETZT = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)

    def zeilen(self):
        with um(self.JETZT), kern.lesen() as db:
            return {z["stelle"]: z for z in dashboard.tragfaehigkeit(db)}

    def lauf(self, run, start, ende, agent="a1-autor-1"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, kosten_usd, "
                       "is_error, permission_denials) VALUES (?, ?, '1', 'm', '', '', '', '', 'betrieb', 'A', 'A1', ?, ?, 0, 0, 0, 0, '[]')",
                       (run, agent, start.isoformat(timespec="seconds"), ende.isoformat(timespec="seconds")))

    def test_ruhige_firma_ist_nirgends_ueber_der_schwelle(self):
        zeilen = self.zeilen()
        self.assertEqual(list(zeilen), ["Prüfzelle", "Parallelplätze", "Stab", "Architekt", "Gruender"])
        self.assertEqual([s for s, z in zeilen.items() if z["ueber"]], [])
        self.assertTrue(all(z["akteur"] and z["schwelle"] for z in zeilen.values()), "jede Zeile nennt Schwelle und Akteur")

    def test_pruefzelle_schlange_und_p90(self):
        stories = [self.story_bereit() for _ in range(3)]
        with kern.transaktion() as db:
            db.executemany("UPDATE eintraege SET status = 'geprueft_team' WHERE id = ?", [(s,) for s in stories])
        z = self.zeilen()["Prüfzelle"]
        self.assertEqual((z["ueber"], z["akteur"], z["werte"]["schlange"], z["werte"]["pruefzellen"]), (True, "Architekt (Besetzung)", 3, 1))
        with kern.transaktion() as db:
            db.executemany("UPDATE eintraege SET status = 'bereit' WHERE id = ?", [(s,) for s in stories])
            for i, s in enumerate(stories):
                db.execute("INSERT INTO pruefungen VALUES (?, ?, 1, 'team', 'a1-teamcoach', '', ?)", (f"P-t{i}", s, (self.JETZT - timedelta(hours=3)).isoformat()))
                db.execute("INSERT INTO pruefungen VALUES (?, ?, 1, 'aussen', 'qs-pruefer-1', '', ?)",
                           (f"P-a{i}", s, (self.JETZT - timedelta(hours=3) + timedelta(minutes=10 + 40 * i)).isoformat()))
        z = self.zeilen()["Prüfzelle"]
        self.assertEqual((z["werte"]["p90_min"], z["ueber"]), (90.0, True), "P90 der Minuten 10, 50, 90")

    def test_parallelplaetze_spitze_gegen_max_parallel(self):
        t = self.JETZT - timedelta(hours=5)
        self.lauf("r1", t, t + timedelta(minutes=30))
        self.lauf("r2", t + timedelta(minutes=10), t + timedelta(minutes=40))
        self.lauf("r3", t + timedelta(minutes=30), t + timedelta(minutes=50))  # beginnt, wenn r1 endet
        z = self.zeilen()["Parallelplätze"]
        self.assertEqual((z["werte"]["spitze"], z["ueber"]), (2, False))
        for i, erwartet in ((4, 3), (5, 4), (6, 5)):  # S-1294: max_parallel 6, die Schwelle (90 %) liegt bei 6
            self.lauf(f"r{i}", t + timedelta(minutes=35), t + timedelta(minutes=39))
            z = self.zeilen()["Parallelplätze"]
            self.assertEqual((z["werte"]["spitze"], z["ueber"]), (erwartet, False))
        self.lauf("r7", t + timedelta(minutes=35), t + timedelta(minutes=39))
        z = self.zeilen()["Parallelplätze"]
        self.assertEqual((z["werte"]["spitze"], z["ueber"], z["akteur"]), (6, True, "Architekt"))

    def test_stab_architekt_und_gruender(self):
        with um(self.JETZT), kern.transaktion() as db:
            for i in range(11):
                bus.systemnachricht(db, "takt", "stabs-agent", "info.system.notice", f"V-{i}", "x")
            for i in range(6):
                bus.systemnachricht(db, "a1-po", "gruender", "escalation.raise", f"E-{i}", "x")
        with um(self.JETZT - timedelta(days=2)), kern.transaktion() as db:
            for i in range(4):
                db.execute("INSERT INTO architekt_auftraege VALUES (?, 'stab', 'A-1', 'stabs-agent', 'x', ?)", (f"run-a{i}", kern.jetzt_iso()))
        zeilen = self.zeilen()
        self.assertEqual((zeilen["Stab"]["ueber"], zeilen["Stab"]["akteur"]), (True, "Architekt (Aufgabenschnitt)"))
        self.assertEqual((zeilen["Architekt"]["ueber"], zeilen["Architekt"]["werte"]["offen_alt"]), (True, 4))
        self.assertEqual((zeilen["Gruender"]["ueber"], zeilen["Gruender"]["werte"]["punkte"]), (True, 6))
        lage = dashboard.unternehmen()
        self.assertIn("## Tragfähigkeit der geteilten Stellen", lage)
        self.assertIn("| Gruender | 6 Punkte bei dir", lage)
