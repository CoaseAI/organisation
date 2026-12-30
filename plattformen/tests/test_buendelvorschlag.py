"""S-1727: Bündelvorschlag der Plattform (`buendelvorschlag.melden`). Echte temporäre git-Repos wie in `test_merge_queue`.

k1: Vorschlag mit Stories, Commits, Konfliktdateien und Gründen; Gegenfälle nur eine Story, rot, offener Einwand, angehalten. k2: nichts wird ausgelöst.
k3: je Zusammensetzung und Commits genau eine Meldung. k4: git ohne Schreibtransaktion, ein git-Fehler hält nichts an und heißt nie „kein Konflikt“."""
import subprocess
from unittest import mock

import test_merge_queue  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
from test_prueflauf import PRODUKT

import buendelvorschlag
import backlog
import buchung
import bus
import fristuhr
import integration
import kern
import launcher
import mergequeue
import prueflauf
import takt

AGENTEN = ("a1-autor-1", "a1-autor-2")


class Vorschlag(test_merge_queue.QueueTest):
    def zwei(self, a_dateien=None, b_dateien=None, gruen=True):
        """Zwei fertige Stories eines Produkts, mit `gruen` je mit grüner voller Messung am berichteten Commit."""
        a, b = self.zwei_stories()
        commits = []
        for story, dateien, agent in ((a, a_dateien or {"a.txt": "A\n"}, AGENTEN[0]), (b, b_dateien or {"b.txt": "B\n"}, AGENTEN[1])):
            commits.append(self.kopf(self.berichten(story, dateien, agent=agent)))
            self.spaeter(5)
            if gruen:
                self.messlauf_legen(story, commits[-1], "gruen")
        return a, b, commits[0], commits[1]

    def melden(self):
        with mock.patch.object(prueflauf, "vor_zustimmung", return_value={PRODUKT: ["unittest"]}):
            return buendelvorschlag.melden(kern.modell())

    def hinweise(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM nachrichten WHERE code = 'info.system.notice' AND inhalt LIKE 'Bündelvorschlag der Plattform%' ORDER BY rowid"))

    def text(self):
        return self.hinweise()[-1]["inhalt"]

    def stand(self):
        """Was die Plattform nicht ändern darf: Einträge, Reservierungen, Warteschlange, Verben, Zweige und Arbeitsbäume."""
        with kern.lesen() as db:
            tabellen = {t: kern.zeilen(db.execute(f"SELECT * FROM {t} ORDER BY rowid"))
                        for t in ("eintraege", "merge_reservierungen", "merge_warteschlange", "verben", "einarbeitungen", "messlaeufe", "termine")}
        baeume = sorted(self.home.glob(f"werkstatt/*/{PRODUKT}"))
        return (tabellen, self.git(self.repo, "for-each-ref"), self.git(self.repo, "status", "--porcelain"),
                [(str(o), self.kopf(o), self.git(o, "status", "--porcelain")) for o in baeume])


class K1(Vorschlag):
    def test_zwei_gruene_stories_an_stab_und_architekt(self):
        a, b, ca, cb = self.zwei()
        self.assertEqual(self.melden(), {PRODUKT: [a, b]})
        self.assertEqual([h["an"] for h in self.hinweise()], ["stabs-agent", "unternehmensarchitekt"])
        haupt = self.kopf(self.repo)
        for teil in (f"- {a} an {ca}; gegen den Hauptzweig {haupt}: kein Konflikt", f"- {b} an {cb};", f"- {a} und {b}: kein Konflikt"):
            self.assertIn(teil, self.text())
        self.assertNotIn("Nicht passend", self.text())

    def test_konfliktdateien_je_paar_und_gegen_den_hauptzweig(self):
        a, b, ca, cb = self.zwei({"gleich.txt": "A\n", "a.txt": "A\n"}, {"gleich.txt": "B\n"})
        self.main_weiter({"a.txt": "main\n"})
        self.melden()
        text = self.text()
        self.assertIn(f"- {a} und {b}: gleich.txt", text)
        self.assertRegex(text, f"- {a} an {ca}; gegen den Hauptzweig [0-9a-f]+: a.txt")
        self.assertIn(f"Nicht passend:\n- {a} an {ca}: Konflikt mit dem Hauptzweig", text)
        self.assertNotIn(f"- {b} an {cb}: Konflikt", text)

    def test_nur_eine_story(self):
        a = self.story_bereit(pruefung="unittest")
        self.messlauf_legen(a, self.kopf(self.berichten(a, {"a.txt": "A\n"})), "gruen")
        self.assertIsNone(self.melden())
        self.assertEqual(self.hinweise(), [])

    def test_rot_zaehlt_nicht(self):
        a, b, _, cb = self.zwei()
        self.messlauf_legen(b, cb, "rot")
        self.assertIsNone(self.melden())
        self.assertEqual(self.hinweise(), [])

    def test_ohne_messung_zaehlt_nicht(self):
        self.zwei(gruen=False)
        self.assertIsNone(self.melden())

    def lage(self):
        with mock.patch.object(prueflauf, "vor_zustimmung", return_value={PRODUKT: ["unittest"]}), kern.lesen() as db:
            return buendelvorschlag._lagen(db, kern.modell())[PRODUKT]

    def haelt(self, a, b, commit, grund):
        """Nur b passt nicht, aus genau diesem Grund; mit einer Story allein gibt es keine Meldung."""
        lage = self.lage()
        self.assertEqual(([s for s, _, _ in lage["passend"]], lage["nicht"]), ([a], [(b, commit, grund)]))
        self.assertIsNone(self.melden())
        self.assertEqual(self.hinweise(), [])

    def test_offener_einwand_zaehlt_nicht(self):
        a, b, _, cb = self.zwei()
        with self.als("a1-teamcoach"):
            self.ok(backlog.befund(b, "einwand", "x", kriterium="s1", beleg="b"))
        self.haelt(a, b, cb, "einwand_offen")

    def test_zurueckgestellt_zaehlt_nicht(self):
        a, b, _, cb = self.zwei()
        self.sql("INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) "
                 "VALUES ('V-1', 'defer', ?, 'k', 'l', 'A', 'g', '{}', 'stabs-agent', 'i', 'offen', ?)", b, kern.jetzt_iso())
        self.haelt(a, b, cb, "angehalten: zurückgestellt")
        self.sql("UPDATE verben SET status = 'geschlossen'")
        self.assertEqual(self.melden(), {PRODUKT: [a, b]})

    def test_wartet_auf_vorgaengerin_zaehlt_nicht(self):
        a, b, _, cb = self.zwei()
        self.sql("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', 't')", b, a)
        self.haelt(a, b, cb, "angehalten: wartet auf eine Vorgängerin")

    def test_angehaltenes_ziel_zaehlt_nicht(self):
        a, b, _, cb = self.zwei()
        with kern.transaktion() as db:
            fristuhr.pause_beginnen(db, "angehalten", "Z-ANG", "test")
        with mock.patch.object(buchung, "ziel_von", side_effect=lambda db, story: "Z-ANG" if story == b else "Z-LAUF"):
            self.haelt(a, b, cb, "angehalten: Ziel angehalten")

    def test_wartet_auf_einen_menschen_zaehlt_nicht(self):
        a, b, _, cb = self.zwei()
        self.sql("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                 "VALUES ('AS-9', 'probe', ?, 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'a1-po', ?)", b, kern.jetzt_iso())
        self.haelt(a, b, cb, "angehalten: wartet auf einen Menschen")

    def test_merge_stopp_haelt_alle_im_produkt(self):
        a, b, ca, cb = self.zwei()
        with kern.lesen() as db:
            planung = db.execute("SELECT id FROM planungen WHERE status = 'freigegeben' ORDER BY rowid LIMIT 1").fetchone()["id"]
        self.sql("INSERT INTO etappenlaeufe (id, planung, etappe, produkt, kopf, stories, zustand, begonnen, beendet) VALUES ('EL-1', ?, '7', ?, ?, '[]', 'rot', ?, ?)",
                 planung, PRODUKT, self.kopf(self.repo), kern.jetzt_iso(), kern.jetzt_iso())
        self.assertEqual(self.lage(), {"passend": [], "nicht": [(a, ca, "angehalten: Merge-Stopp"), (b, cb, "angehalten: Merge-Stopp")]})
        self.assertIsNone(self.melden())

    def test_rot_in_einem_anderen_produkt_haelt_die_ganze_story(self):
        a, b, _, cb = self.zwei()
        echt, gestoppt = integration.berichtet, []
        suiten = {PRODUKT: ["unittest"], "zweites": ["unittest"]}
        with mock.patch.object(integration, "berichtet", side_effect=lambda db, e: {**echt(db, e), **({"zweites": "f" * 40} if e["id"] == b else {})}), \
                mock.patch.object(prueflauf, "vor_zustimmung", return_value=suiten), \
                mock.patch.object(buendelvorschlag.etappenlauf, "stopps", return_value=["x"]), \
                mock.patch.object(buendelvorschlag.etappenlauf, "gestoppt", side_effect=lambda db, e, p, s: gestoppt.append((e["id"], p)) or False):
            with kern.lesen() as db:
                lage = buendelvorschlag._lagen(db, kern.modell())[PRODUKT]
        self.assertEqual([s for s, _, _ in lage["passend"]], [a])
        self.assertEqual(lage["nicht"], [(b, cb, "zweites: nicht grün gemessen: unittest")])
        self.assertEqual(gestoppt, [(a, [PRODUKT]), (b, sorted([PRODUKT, "zweites"]))])

    def test_nur_sammeldateien_passen(self):
        pfad = integration.UNION_DATEIEN[0]
        self.main_weiter({pfad: "Kopf\n"})
        a, b, _, _ = self.zwei({pfad: "Kopf\nA\n"}, {"b.txt": "B\n"})
        self.main_weiter({pfad: "Kopf\nmain\n"})
        self.melden()
        self.assertRegex(self.text(), f"- {a} an [0-9a-f]+; gegen den Hauptzweig [0-9a-f]+: {pfad}")
        self.assertNotIn("Nicht passend", self.text())

    def test_einfuegung_mitten_in_einer_sammeldatei_nur_mit_nachweisfolge(self):
        """Wie `integration.einarbeitbar`: oben eingefügte Zeilen rechnet die Plattform nur, wenn die Bewegungen des Hauptzweigs belegt sind."""
        pfad = integration.EINFUEGE_DATEIEN[1]
        self.assertIn(pfad, integration.UNION_DATEIEN)
        self.main_weiter({pfad: "Kopf\n- alt\n"})
        a, _, ca, _ = self.zwei({pfad: "Kopf\n- A\n- alt\n"}, {"b.txt": "B\n"})
        self.main_weiter({pfad: "Kopf\n- main\n- alt\n"})
        self.melden()
        self.assertIn(f"Nicht passend:\n- {a} an {ca}: Konflikt mit dem Hauptzweig", self.text())
        self.sql("DELETE FROM takt_versuche WHERE schluessel LIKE 'buendelvorschlag:%'")
        with mock.patch.object(integration, "_ueber_zustimmen", return_value=True):
            self.melden()
        self.assertNotIn("Nicht passend", self.text())

    def test_geaenderte_zeile_einer_sammeldatei_passt_nicht(self):
        pfad = integration.UNION_DATEIEN[0]
        self.main_weiter({pfad: "Kopf\n"})
        a, _, ca, _ = self.zwei({pfad: "A\n"}, {"b.txt": "B\n"})
        self.main_weiter({pfad: "main\n"})
        self.melden()
        self.assertIn(f"Nicht passend:\n- {a} an {ca}: Konflikt mit dem Hauptzweig", self.text())

    def test_nicht_passende_mit_grund(self):
        a, b, _, _ = self.zwei()
        c = self.story_bereit(self.eintrag(a)["parent"], pruefung="unittest")
        cc = self.kopf(self.berichten(c, {"c.txt": "C\n"}))
        self.messlauf_legen(c, cc, "rot")
        self.assertEqual(self.melden(), {PRODUKT: [a, b]})
        self.assertIn(f"Nicht passend:\n- {c} an {cc}: rot: unittest", self.text())


class K2(Vorschlag):
    def test_nichts_wird_ausgeloest(self):
        self.zwei({"gleich.txt": "A\n"}, {"gleich.txt": "B\n"})
        self.fortschreiben()
        vorher = self.stand()
        with mock.patch.object(takt.launcher, "lauf") as lauf:
            self.assertTrue(self.melden())
        lauf.assert_not_called()
        self.assertEqual(self.stand(), vorher)
        with kern.lesen() as db:
            self.assertEqual(bus.weckende(db, [h["id"] for h in self.hinweise()]), [])
        wecken = [(art, agent) for art, agent, _ in self.arbeit() if art == "eingang" and agent in buendelvorschlag.EMPFAENGER]
        self.assertEqual(wecken, [])


class K3(Vorschlag):
    def test_je_zusammensetzung_genau_eine_meldung(self):
        a, b, _, _ = self.zwei()
        self.assertTrue(self.melden())
        self.spaeter(3600)
        takt._alte_versuche_entfernen([])  # die Marke bleibt
        self.assertIsNone(self.melden())
        self.assertEqual(len(self.hinweise()), 2)

    def test_start_der_firma_meldet_nicht_noch_einmal(self):
        self.zwei()
        self.assertTrue(self.melden())
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertIsNone(self.melden())
        self.assertEqual(len(self.hinweise()), 2)

    def test_die_marke_ist_keine_stehende_arbeit(self):
        self.zwei()
        self.assertTrue(self.melden())
        with kern.lesen() as db:
            self.assertEqual([s for s in backlog.gemeldet_aktuell(db) if s.startswith(buendelvorschlag.MARKE)], [])

    def test_inzwischen_zurueckgegeben_oder_abgenommen_meldet_nicht(self):
        a, _, _, _ = self.zwei()
        echt = buendelvorschlag._text
        with kern.lesen() as db:
            vorher = db.execute("SELECT status FROM eintraege WHERE id = ?", (a,)).fetchone()["status"]
        for status in ("zurueck", "abgenommen"):
            with self.subTest(status=status):
                def text(*args):
                    self.sql("UPDATE eintraege SET status = ? WHERE id = ?", status, a)
                    return echt(*args)
                self.sql("UPDATE eintraege SET status = ? WHERE id = ?", vorher, a)
                with mock.patch.object(buendelvorschlag, "_text", text):
                    self.assertIsNone(self.melden())
                self.assertEqual(self.hinweise(), [])

    def test_eine_aenderung_gibt_eine_neue_meldung(self):
        a, b, _, _ = self.zwei()
        self.melden()
        c = self.story_bereit(self.eintrag(a)["parent"], pruefung="unittest")
        self.messlauf_legen(c, self.kopf(self.berichten(c, {"c.txt": "C\n"})), "gruen")
        self.assertEqual(self.melden(), {PRODUKT: [a, b, c]})
        self.assertIsNone(self.melden())
        self.assertEqual(len(self.hinweise()), 4)

    def test_neuer_commit_gibt_eine_neue_meldung(self):
        a, b, _, cb = self.zwei()
        self.melden()
        neu = self.kopf(self.repo)  # irgendein anderer Commit als berichteter Stand
        self.sql("UPDATE berichtsstaende SET commit_hash = ? WHERE story = ?", neu, b)
        self.messlauf_legen(b, neu, "gruen")
        self.assertTrue(self.melden())
        self.assertIn(f"- {b} an {neu}", self.text())


class K4(Vorschlag):
    def test_git_laeuft_ohne_schreibtransaktion(self):
        self.zwei()
        echt, transaktion, offen, gerufen = integration._git, kern.transaktion, [], []

        def gezaehlt(*args, **kwargs):
            rahmen = transaktion(*args, **kwargs)

            class Rahmen:
                def __enter__(self):
                    offen.append(1)
                    return rahmen.__enter__()

                def __exit__(self, *fehler):
                    offen.pop()
                    return rahmen.__exit__(*fehler)
            return Rahmen()

        def git(*args, **kwargs):
            gerufen.append(len(offen))
            return echt(*args, **kwargs)
        with mock.patch.object(kern, "transaktion", gezaehlt), mock.patch.object(integration, "_git", git):
            self.assertTrue(self.melden())
        self.assertTrue(gerufen)
        self.assertEqual(set(gerufen), {0})

    def test_git_fehler_heisst_nie_kein_konflikt(self):
        a, b, _, _ = self.zwei()
        echt = integration._git

        for fehler in (subprocess.CompletedProcess([], 128, "", "kaputt"), subprocess.TimeoutExpired("git", 1), kern.Verweigert("git_konfiguration_unsicher")):
            with self.subTest(fehler=type(fehler).__name__):
                def git(ordner, *teile, **rest):
                    if "merge-tree" not in teile:
                        return echt(ordner, *teile, **rest)
                    if isinstance(fehler, Exception):
                        raise fehler
                    return fehler
                self.sql("DELETE FROM takt_versuche WHERE schluessel LIKE 'buendelvorschlag:%'")
                with mock.patch.object(integration, "_git", git):
                    self.assertTrue(self.melden())
                self.assertIn(f"- {a} und {b}: nicht bestimmbar (git-Fehler)", self.text())
                self.assertIn("Konflikt mit dem Hauptzweig nicht bestimmbar", self.text())
                self.assertNotIn("kein Konflikt", self.text())

    def test_fehler_haelt_den_takt_nicht_an(self):
        self.zwei()
        with mock.patch.object(buendelvorschlag, "melden", side_effect=OSError("git")):
            ergebnis = takt._nebenher("buendelvorschlag", buendelvorschlag.melden, kern.modell())
        self.assertIsNone(ergebnis)
        self.assertEqual(self.letzter("takt.nebenher_fehler")["daten"]["schritt"], "buendelvorschlag")

    def test_der_takt_ruft_den_vorschlag(self):
        with mock.patch.object(buendelvorschlag, "melden", return_value=None) as melden:
            takt.einmal()
        melden.assert_called_once()

    def test_die_ausgabe_des_takts_bleibt_die_antwort(self):
        """`_nebenher` schriebe eine Rückgabe auf stdout, vor die Antwort von `./firma takt --einmal`."""
        with mock.patch.object(buendelvorschlag, "melden", return_value={"probe": ["S-1"]}), mock.patch.object(takt, "_mahnen", return_value=[{"id": "Z-1"}]), \
                mock.patch.object(takt, "_protokoll") as protokoll:
            takt.einmal()
        self.assertEqual([z.args[0] for z in protokoll.call_args_list if "buendelvorschlag" in z.args[0] or "mahnungen" in z.args[0]], [])

    def test_im_abgenommenen_buendel_zaehlt_nicht(self):
        a, b, _, _ = self.zwei()
        with mock.patch.object(mergequeue, "_ueber_buendel", side_effect=lambda db, e, m: e["id"] == b):
            self.assertIsNone(self.melden())
