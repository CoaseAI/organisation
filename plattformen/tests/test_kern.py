import json
import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, schreibe_json

import kern


class Identitaet(FirmaTest):
    def test_aus_umgebung(self):
        with self.als("a1-po"):
            self.assertEqual(kern.ich()["id"], "a1-po")

    def test_ohne_umgebung_kein_rueckfall_auf_den_stab(self):
        """0.14.0 (Baustein 2): Bis 0.13.0 war jeder Prozess ohne COASE_AGENT der Stab. Jetzt hat die CLI im Terminal die eigene Identität `cli`, und sie ist
        kein Agent; ohne jeden Kontext gilt `identitaet_fehlt`."""
        with self.als(None):
            self.assertEqual(kern.agent_id(), "cli")
            self.assertEqual(kern.kontext()["art_akteur"], "plattform")
            with self.assertRaises(kern.Verweigert) as fehler:
                kern.ich()
            self.assertEqual(fehler.exception.grund, "unbekannte_identitaet")
            with kern.im_kontext(None), self.assertRaises(kern.Verweigert) as fehler:
                kern.agent_id()
            self.assertEqual(fehler.exception.grund, "identitaet_fehlt")

    def test_ohne_umgebung_nie_aus_settings(self):
        """0.14.0: `env.COASE_AGENT` aus `internes Dokument` war eine zweite Quelle der Identität. Es gibt nur noch `kern.kontext()`."""
        schreibe_json(self.home / ".claude" / "settings.json", {"env": {"COASE_AGENT": "unternehmensarchitekt"}})
        with self.als(None):
            self.assertEqual(kern.agent_id(), "cli")

    def test_unbekannt_verweigert(self):
        with self.als("fremd"), self.assertRaises(kern.Verweigert) as fehler:
            kern.ich()
        self.assertEqual(fehler.exception.grund, "unbekannte_identitaet")

    def test_wert_in_fremder_form_zaehlt_als_fehlend(self):
        """0.14.0: leer, nicht aufgelöst (`${COASE_AGENT}` aus `.mcp.json`) oder in fremder Form ist keine Identität, auch nicht die eigene der CLI."""
        for wert in ("mensch:gruender", "${COASE_AGENT}", "${COASE_AGENT:-stabs-agent}", "Stabs-Agent", "a b"):
            with self.subTest(wert=wert), self.als(wert), self.assertRaises(kern.Verweigert) as fehler:
                kern.ich()
            self.assertEqual(fehler.exception.grund, "identitaet_fehlt")

    def test_rollen(self):
        m = kern.modell()
        self.assertTrue(kern.ist_ut("a1-autor-1", "A1", m))
        self.assertFalse(kern.ist_ut("a1-po", "A1", m))
        self.assertTrue(kern.ist_team_po("a1-po", "A1", m))
        self.assertTrue(kern.ist_team_am("a1-teamcoach", "A1", m))
        self.assertEqual(kern.einheit_des_po("einheit-a-po", m), "A")
        self.assertIsNone(kern.einheit_des_po("einheit-a-teamcoach", m))
        self.assertEqual(kern.einheit_des_tandems("einheit-a-teamcoach", m), "A")
        self.assertEqual(kern.team_von("a1-po", m), "A1")

    def test_recht_reserviert_schlaegt_autonom(self):
        m = kern.modell()
        self.assertTrue(kern.recht(kern.agent("qs-pruefer-1", m), "qa.holdout.read", m))
        anderer = {**kern.agent("q5-pruefer-1", m), "rechte": ["qa.holdout.read"]}
        self.assertFalse(kern.recht(anderer, "qa.holdout.read", m))
        self.assertTrue(kern.ist_reserviert("people.case.open", m=m))
        self.assertTrue(kern.recht(kern.agent("stabs-agent", m), "report.compile", m))
        self.assertFalse(kern.recht(kern.agent("stabs-agent", m), "mandate.change.self", m))

    def test_mensch_nur_ohne_agentenumgebung(self):
        with self.assertRaises(kern.Verweigert) as fehler:
            kern.mensch_pruefen("gruender")
        self.assertEqual(fehler.exception.grund, "nur_mensch_im_eigenen_terminal")
        with self.als(None):
            self.assertEqual(kern.mensch_pruefen("sparring"), "mensch:sparring")
            with self.assertRaises(kern.Verweigert):
                kern.mensch_pruefen("jemand")
            os.environ["CLAUDECODE"] = "1"
            with self.assertRaises(kern.Verweigert):
                kern.mensch_pruefen("gruender")


class Kette(FirmaTest):
    def test_kette_verbindet_und_prueft(self):
        kern.nachweis("test.a", {"x": 1})
        kern.nachweis("test.b", {"x": 2})
        eintraege = self.kette()
        self.assertEqual([e["seq"] for e in eintraege], [1, 2])
        self.assertEqual(eintraege[1]["vorher"], eintraege[0]["hash"])
        self.assertEqual(eintraege[0]["agent"], "stabs-agent")
        self.assertEqual(eintraege[0]["run"], "run-test")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_manipulation_wird_gefunden(self):
        kern.nachweis("test.a", {"x": 1})
        kern.nachweis("test.b", {"x": 2})
        pfad = kern.nachweis_pfad()
        pfad.write_text(pfad.read_text(encoding="utf-8").replace('"x":1', '"x":9'), encoding="utf-8")
        ergebnis = kern.kette_pruefen()
        self.assertFalse(ergebnis["ok"])
        self.assertIn("hash", ergebnis["fehler"])

    def test_geloeschte_zeile_wird_gefunden(self):
        for i in range(3):
            kern.nachweis("test", {"i": i})
        pfad = kern.nachweis_pfad()
        zeilen = pfad.read_text(encoding="utf-8").splitlines(True)
        pfad.write_text(zeilen[0] + zeilen[2], encoding="utf-8")
        self.assertFalse(kern.kette_pruefen()["ok"])

    def test_abgeschnittenes_ende_wird_gefunden(self):
        for i in range(3):
            kern.nachweis("test", {"i": i})
        pfad = kern.nachweis_pfad()
        zeilen = pfad.read_text(encoding="utf-8").splitlines(True)
        pfad.write_text("".join(zeilen[:2]), encoding="utf-8")
        self.assertIn("kürzer", kern.kette_pruefen()["fehler"])

    def test_lange_zeile_am_ende(self):
        kern.nachweis("test.a", {"text": "x" * 200000})
        kern.nachweis("test.b")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_nebenlaeufige_prozesse_gabeln_nicht(self):
        skript = textwrap.dedent(f"""
            import sys
            sys.path.insert(0, {str(PLATTFORMEN_ORDNER)!r})
            import kern
            for i in range(15):
                kern.nachweis("parallel", {{"p": sys.argv[1], "i": i}})
        """)
        prozesse = [subprocess.Popen([sys.executable, "-c", skript, str(p)], env=dict(os.environ)) for p in range(4)]
        for prozess in prozesse:
            self.assertEqual(prozess.wait(timeout=120), 0)
        ergebnis = kern.kette_pruefen()
        self.assertTrue(ergebnis["ok"], ergebnis)
        self.assertEqual(ergebnis["eintraege"], 60)


TABELLEN_052 = ("architekt_auftraege", "zustimmungen", "zustimmungslaeufe", "aussenschritte")  # Schema 10 (Eintrag 052, Teile B, C und D)
TABELLEN_054 = ("messlaeufe",)  # Schema 11 (Eintrag 054, Teil A)
TABELLEN_B1 = ("story_vorgaenger", "planung_ziele_verlauf", "verwerfungen_vorgemerkt", "ziel_budgets", "aussen_uebernahmen",
               "kriterium_antraege", "feature_wache")  # Schema 12 (0.13.0, Blöcke 1, 7, 8, 7b, 4, 3 und 2)
# Schema 12: neue Spalten in `eintraege` (Block 1: die ersten zwei, Block 7: planung, Block 2: etappe_sprint, korrektur_von)
SPALTEN_B1 = ("warte_rueckgaben", "deckel_seit", "planung", "etappe_sprint", "korrektur_von")
SPALTEN_B7_AUSSEN = ("kriterium", "faellig", "bedient_von")  # Schema 12, Block 7 (die ersten zwei) und Block 4: neue Spalten in `aussenschritte`
SPALTEN_B3_KRITERIEN = ("misst", "ort")  # Schema 12, Block 3: neue Spalten in `kriterien`
# (0.13.0, Block 9) Schema 12: Go an Außenschritten, Go vorab je Planung, Prüfvermerke und Ablagen
TABELLEN_B9 = ("go_pruefungen", "go_ablagen")
SPALTEN_B9_AUSSEN = ("go_sha256", "go_von", "go_zeit", "go_planung", "go_widerrufen", "go_widerruf_von", "go_widerruf_grund", "go_pruefung")
SPALTEN_B9_PLANUNGEN = ("go_vorab", "go_vorab_von", "go_vorab_ts", "go_vorab_grund", "go_vorab_pruefung", "go_vorab_widerruf_von", "go_vorab_widerruf_ts",
                        "go_vorab_widerruf_grund")
TABELLEN_B6 = ("einarbeitungen",)  # Schema 12, 0.13.0, Block 6 (Eintrag 060): Einarbeitungen des Hauptzweigs durch den Takt


def ohne_block1(alt):
    """0.13.0: Schema 12 ohne `story_vorgaenger`, `planung_ziele_verlauf`, `verwerfungen_vorgemerkt`, `ziel_budgets`, `aussen_uebernahmen`, `kriterium_antraege`
    und `feature_wache`, ohne die fünf neuen Spalten in `eintraege`, die drei in `aussenschritte` und die zwei in `kriterien` (Blöcke 1, 7, 8, 7b, 4, 3 und 2) ist
    genau Schema 11."""
    for tabelle in TABELLEN_B1:
        alt.execute(f"DROP TABLE {tabelle}")
    for spalte in SPALTEN_B1:
        alt.execute(f"ALTER TABLE eintraege DROP COLUMN {spalte}")
    for spalte in SPALTEN_B7_AUSSEN:
        alt.execute(f"ALTER TABLE aussenschritte DROP COLUMN {spalte}")
    for spalte in SPALTEN_B3_KRITERIEN:
        alt.execute(f"ALTER TABLE kriterien DROP COLUMN {spalte}")
    for tabelle in TABELLEN_B9:  # 0.13.0, Block 9
        alt.execute(f"DROP TABLE {tabelle}")
    for spalte in SPALTEN_B9_AUSSEN:
        alt.execute(f"ALTER TABLE aussenschritte DROP COLUMN {spalte}")
    for spalte in SPALTEN_B9_PLANUNGEN:
        alt.execute(f"ALTER TABLE planungen DROP COLUMN {spalte}")
    for tabelle in TABELLEN_B6:  # 0.13.0, Block 6: ohne `einarbeitungen` (samt Index)
        alt.execute(f"DROP TABLE {tabelle}")


class Datenbank(FirmaTest):
    def test_wal_und_schema(self):
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], kern.USER_VERSION_ALT)
            tabellen = {z[0] for z in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertLessEqual({"eintraege", "nachrichten", "laeufe", "buchungen", "freigaben", "sperren"}, tabellen)

    def test_migration_von_version_6_legt_die_tabellen_aus_eintrag_046_an(self):
        """Eine Firma mit Schema 6 bekommt beim ersten Öffnen Impulse, Antworten und Fortsetzungen. Bestehende Zeilen bleiben."""
        import sqlite3
        pfad = kern.db_pfad()
        if pfad.exists():
            pfad.unlink()
        alt = sqlite3.connect(pfad)
        alt.executescript(kern.SCHEMA)  # Schema 12 ohne Block 1 (`ohne_block1`), ohne die drei Tabellen aus Eintrag 046, ohne `verwerfungen` (Eintrag 048), ohne `eintrag_aenderungen` (Eintrag 049), ohne die vier Tabellen aus Eintrag 052 und ohne `messlaeufe` (Eintrag 054) ist genau Schema 6.
        ohne_block1(alt)
        for tabelle in ("planung_impulse", "impuls_antworten", "fortsetzungen", "verwerfungen", "eintrag_aenderungen", *TABELLEN_052, *TABELLEN_054):
            alt.execute(f"DROP TABLE {tabelle}")
        alt.execute("INSERT INTO takt_versuche VALUES ('umsetzung::S-1', 'umsetzung|1|t', 4, 1)")
        alt.execute("PRAGMA user_version=6")
        alt.commit()
        alt.close()
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], kern.USER_VERSION_ALT)
            spalten = {t: [z["name"] for z in db.execute(f"PRAGMA table_info({t})")] for t in ("planung_impulse", "impuls_antworten", "fortsetzungen")}
            schluessel = [z["name"] for z in sorted(db.execute("PRAGMA table_info(impuls_antworten)"), key=lambda z: z["pk"]) if z["pk"]]
            indizes = {z[0] for z in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            bestand = [tuple(z) for z in db.execute("SELECT * FROM takt_versuche")]
        self.assertEqual(spalten["planung_impulse"], ["id", "planung", "art", "grund", "von", "freigabe", "staende", "ts", "antrag"])
        self.assertEqual(spalten["impuls_antworten"], ["impuls", "ebene", "bezug", "antwort", "text", "von", "ts"])
        self.assertEqual(schluessel, ["impuls", "ebene", "bezug"])
        self.assertEqual(spalten["fortsetzungen"], ["id", "story", "runde", "grenze", "entscheidung", "von", "grund", "halt", "marken", "zaehlt", "ts",
                                                    "an"])  # S-459: Migrationsschritt 120_bauend_fachreviewer hängt die Spalte an
        self.assertIn("fortsetzungen_story", indizes)
        self.assertEqual(bestand, [("umsetzung::S-1", "umsetzung|1|t", 4, 1)])
        # Der Weg für Menschen schreibt entscheidung NULL, mehrfach. Eine D-n trägt nur eine Fortsetzung.
        spalten_046 = "(id, story, runde, grenze, entscheidung, von, grund, halt, marken, zaehlt, ts)"
        with kern.transaktion() as db:
            for kennung, entscheidung in (("FS-1", None), ("FS-2", None), ("FS-3", "D-1")):
                db.execute(f"INSERT INTO fortsetzungen {spalten_046} VALUES (?, 'S-1', 5, 5, ?, 'gruender', 'g', 'runden', '[]', 0, 't')", (kennung, entscheidung))
        with self.assertRaises(sqlite3.IntegrityError), kern.transaktion() as db:
            db.execute(f"INSERT INTO fortsetzungen {spalten_046} VALUES ('FS-4', 'S-1', 6, 6, 'D-1', 'a1-po', 'g', 'runden', '[]', 1, 't')")

    def test_migration_von_version_7_legt_verwerfungen_an(self):
        """Eintrag 048: Eine Firma mit Schema 7 bekommt beim ersten Öffnen die Tabelle `verwerfungen` samt Index. Bestehende Zeilen bleiben."""
        import sqlite3
        self.assertEqual(kern.USER_VERSION_ALT, 16)  # 0.13.0, Block 1: Schema 12; 0.14.0, Teil K2: Schema 13 (Daueraufträge); 0.15.0: Schema 14; 0.16.3, Teil 2: Schema 15; 0.16.6, OPL-51: Schema 16
        pfad = kern.db_pfad()
        if pfad.exists():
            pfad.unlink()
        alt = sqlite3.connect(pfad)
        alt.executescript(kern.SCHEMA)  # Schema 12 ohne Block 1 (`ohne_block1`), ohne `verwerfungen`, ohne `eintrag_aenderungen` (Eintrag 049), ohne die vier Tabellen aus Eintrag 052 und ohne `messlaeufe` (Eintrag 054) ist genau Schema 7.
        ohne_block1(alt)
        for tabelle in ("verwerfungen", "eintrag_aenderungen", *TABELLEN_052, *TABELLEN_054):
            alt.execute(f"DROP TABLE {tabelle}")
        alt.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, ersteller, erstellt, geaendert) "
                    "VALUES ('S-1', 'story', 'w', 'x', 'y', 'z', 'q', 'bereit', 'a1-po', 't', 't')")
        alt.execute("PRAGMA user_version=7")
        alt.commit()
        alt.close()
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], kern.USER_VERSION_ALT)  # 0.13.0, Block 1: über 11 hinaus bis 12
            spalten = [z["name"] for z in db.execute("PRAGMA table_info(verwerfungen)")]
            indizes = {z[0] for z in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            bestand = [(z["id"], z["status"]) for z in db.execute("SELECT id, status FROM eintraege")]
        self.assertEqual(spalten, ["id", "eintrag", "grund", "mensch", "betroffen", "ts"])
        self.assertIn("verwerfungen_eintrag", indizes)
        self.assertEqual(bestand, [("S-1", "bereit")])

    def test_migration_von_version_8_legt_eintrag_aenderungen_an(self):
        """Eintrag 049: Eine Firma mit Schema 8 bekommt beim ersten Öffnen die Tabelle `eintrag_aenderungen` samt Index. Bestehende Zeilen bleiben."""
        import sqlite3
        pfad = kern.db_pfad()
        if pfad.exists():
            pfad.unlink()
        alt = sqlite3.connect(pfad)
        alt.executescript(kern.SCHEMA)  # Schema 12 ohne Block 1 (`ohne_block1`), ohne `eintrag_aenderungen`, ohne die vier Tabellen aus Eintrag 052 und ohne `messlaeufe` (Eintrag 054) ist genau Schema 8.
        ohne_block1(alt)
        for tabelle in ("eintrag_aenderungen", *TABELLEN_052, *TABELLEN_054):
            alt.execute(f"DROP TABLE {tabelle}")
        alt.execute("INSERT INTO verwerfungen VALUES ('VW-1', 'S-1', 'g', 'gruender', '[\"S-1\"]', 't')")
        alt.execute("PRAGMA user_version=8")
        alt.commit()
        alt.close()
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], kern.USER_VERSION_ALT)
            spalten = [z["name"] for z in db.execute("PRAGMA table_info(eintrag_aenderungen)")]
            indizes = {z[0] for z in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            bestand = [(z["id"], z["eintrag"]) for z in db.execute("SELECT id, eintrag FROM verwerfungen")]
        self.assertEqual(spalten, ["id", "eintrag", "feld", "vorher", "nachher", "von", "ts"])
        self.assertIn("eintrag_aenderungen_eintrag", indizes)
        self.assertEqual(bestand, [("VW-1", "S-1")])

    def test_migration_von_version_9_legt_tabellen_052_an(self):
        """Eintrag 052: Eine Firma mit Schema 9 bekommt beim ersten Öffnen `architekt_auftraege`, `zustimmungen` (Teil B), `aussenschritte` (Teil C) und
        `zustimmungslaeufe` (Teil D) samt Indizes. Bestehende Zeilen bleiben."""
        import sqlite3
        pfad = kern.db_pfad()
        if pfad.exists():
            pfad.unlink()
        alt = sqlite3.connect(pfad)
        alt.executescript(kern.SCHEMA)  # Schema 12 ohne Block 1 (`ohne_block1`), ohne die vier Tabellen aus Eintrag 052 und ohne `messlaeufe` (Eintrag 054) ist genau Schema 9.
        ohne_block1(alt)
        for tabelle in (*TABELLEN_052, *TABELLEN_054):
            alt.execute(f"DROP TABLE {tabelle}")
        alt.execute("INSERT INTO eintrag_aenderungen VALUES ('EA-1', 'Z-1', 'was', 'alt', 'neu', 'gruender', 't')")
        alt.execute("PRAGMA user_version=9")
        alt.commit()
        alt.close()
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], kern.USER_VERSION_ALT)  # 0.13.0, Block 1: über 11 hinaus bis 12
            spalten = {t: [z["name"] for z in db.execute(f"PRAGMA table_info({t})")] for t in TABELLEN_052}
            schluessel = {t: [z["name"] for z in db.execute(f"PRAGMA table_info({t})") if z["pk"]] for t in TABELLEN_052}
            indizes = {z["name"]: (z["tbl_name"], [s["name"] for s in db.execute(f"PRAGMA index_info({z['name']})")])
                       for z in db.execute("SELECT name, tbl_name FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_autoindex_%'")}
            bestand = [(z["id"], z["eintrag"], z["nachher"]) for z in db.execute("SELECT id, eintrag, nachher FROM eintrag_aenderungen")]
        self.assertEqual(spalten["architekt_auftraege"], ["run", "weg", "referenz", "auftraggeber", "auftrag_sha256", "ts"])
        self.assertEqual(spalten["zustimmungen"], ["id", "produkt", "version", "commit_hash", "org_version", "basis_commit", "basis_version", "story", "pfade", "regeln",
                                                   "ergebnis", "freigabe", "auftrag", "begruendung", "agent", "run", "ts", "mensch", "entschieden"])
        self.assertEqual(spalten["aussenschritte"], ["id", "art", "bezug", "zweck", "erwartet", "bediener", "paket", "paket_dateien", "paket_sha256",
                                                     "status", "von", "erstellt", "mensch", "begonnen", "ergebnis", "notiz", "grund", "entschieden",
                                                     "kriterium", "faellig", "bedient_von", *SPALTEN_B9_AUSSEN,  # 0.13.0, Blöcke 7, 4 und 9: die Tabelle entsteht neu mit Schema 12
                                                     "wirkung"])  # S-414: Migrationsschritt 009 hängt die Spalte an
        self.assertEqual(spalten["zustimmungslaeufe"], ["id", "produkt", "commit_hash", "pruefung", "zustand", "grund", "angefordert_von", "angefordert", "begonnen",
                                                        "beendet", "ausgabe", "dauer_ms", "messlauf"])  # messlauf: S-702 (e), Schritt 017
        self.assertEqual(schluessel, {"architekt_auftraege": ["run"], "zustimmungen": ["id"], "zustimmungslaeufe": ["id"], "aussenschritte": ["id"]})
        self.assertEqual(indizes["architekt_auftraege_referenz"], ("architekt_auftraege", ["referenz"]))
        self.assertEqual(indizes["zustimmungen_commit"], ("zustimmungen", ["commit_hash", "basis_commit"]))
        self.assertEqual(indizes["aussenschritte_bezug"], ("aussenschritte", ["bezug", "status"]))
        self.assertEqual(indizes["zustimmungslaeufe_commit"], ("zustimmungslaeufe", ["commit_hash", "pruefung"]))
        self.assertEqual(indizes["zustimmungslaeufe_zustand"], ("zustimmungslaeufe", ["zustand"]))
        self.assertEqual(bestand, [("EA-1", "Z-1", "neu")])

    def test_migration_von_version_10_legt_messlaeufe_an(self):
        """Eintrag 054: Schema 10 ist veröffentlicht (0.11.0). Eine Firma darauf bekommt beim ersten Öffnen `messlaeufe` samt Indizes; Zeilen in
        `zustimmungslaeufe` bleiben, und die Tabelle der Messläufe ist leer."""
        import sqlite3
        self.assertEqual(kern.USER_VERSION_ALT, 16)  # 0.13.0, Block 1: Schema 12; 0.14.0, Teil K2: Schema 13 (Daueraufträge); 0.15.0: Schema 14; 0.16.3, Teil 2: Schema 15; 0.16.6, OPL-51: Schema 16
        pfad = kern.db_pfad()
        if pfad.exists():
            pfad.unlink()
        alt = sqlite3.connect(pfad)
        alt.executescript(kern.SCHEMA)  # Schema 12 ohne Block 1 (`ohne_block1`), ohne `messlaeufe` ist genau Schema 10.
        ohne_block1(alt)
        for tabelle in TABELLEN_054:
            alt.execute(f"DROP TABLE {tabelle}")
        alt.execute("INSERT INTO zustimmungslaeufe (id, produkt, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert) "
                    "VALUES ('ZL-1', 'organisation', ?, 'org-plattform', 'rot', 'exit 1', 'unternehmensarchitekt', 't')", ("a" * 40,))
        alt.execute("PRAGMA user_version=10")
        alt.commit()
        alt.close()
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], kern.USER_VERSION_ALT)  # 0.13.0, Block 1: über 11 hinaus bis 12
            spalten = [z["name"] for z in db.execute("PRAGMA table_info(messlaeufe)")]
            schluessel = [z["name"] for z in db.execute("PRAGMA table_info(messlaeufe)") if z["pk"]]
            indizes = {z["name"]: [s["name"] for s in db.execute(f"PRAGMA index_info({z['name']})")]
                       for z in db.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name = 'messlaeufe' AND name NOT LIKE 'sqlite_autoindex_%'")}
            bestand = [(z["id"], z["zustand"], z["grund"]) for z in db.execute("SELECT id, zustand, grund FROM zustimmungslaeufe")]
            leer = db.execute("SELECT COUNT(*) FROM messlaeufe").fetchone()[0]
        self.assertEqual(spalten, ["id", "produkt", "story", "runde", "team", "commit_hash", "pruefung", "zustand", "grund", "angefordert_von", "angefordert",
                                   "begonnen", "beendet", "ausgabe", "befund", "dauer_ms", "auswahl",  # auswahl: Patch 0.16.3, Teil 2 (Schema 15)
                                   "definition",  # S-702 (e), Schritt 017
                                   "ursprung", "umfeld",  # S-707, Schritt 020
                                   "rechner", "image_digest", "gestartet", "gewartet_ms",  # S-740, Schritt 220
                                   "vergleich", "architektur"])  # S-741, Schritt 230; S-839 architektur
        self.assertEqual(schluessel, ["id"])
        self.assertEqual(indizes, {"messlaeufe_story": ["story", "pruefung"], "messlaeufe_commit": ["commit_hash", "pruefung"], "messlaeufe_zustand": ["zustand"]})
        self.assertEqual((bestand, leer), ([("ZL-1", "rot", "exit 1")], 0))

    def test_migration_von_schema_14_ergaenzt_auswahl_an_messlaeufen(self):
        """Patch 0.16.3, Teil 2 (Teilmessung): Eine Firma mit Schema 14 (0.15.0 bis 0.16.3, Teil 1) bekommt beim ersten Öffnen `messlaeufe.auswahl`. Bestehende
        Messläufe behalten alles und stehen mit leerer Auswahl da, gelten also als Lauf der ganzen Suite (`messlauf._schon` mit '', Liste [])."""
        import sqlite3
        import messlauf
        self.assertEqual(kern.USER_VERSION_ALT, 16)  # 0.16.6, OPL-51: Schema 16; der Sprung über 15 hinweg ergänzt auswahl ebenso
        pfad = kern.db_pfad()
        if pfad.exists():
            pfad.unlink()
        for rest in (pfad.with_name(pfad.name + "-wal"), pfad.with_name(pfad.name + "-shm")):
            rest.unlink(missing_ok=True)
        alt = sqlite3.connect(pfad)
        alt.executescript(kern.SCHEMA)
        alt.execute("ALTER TABLE messlaeufe DROP COLUMN auswahl")  # genau Schema 14
        alt.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, befund) "
                    "VALUES ('ML-1', 'coaseAI', 'S-1', 1, 'A1', ?, 'coaseai-pytest', 'gruen', '', 'a1-autor-1', 't', '')", ("a" * 40,))
        alt.execute("PRAGMA user_version=14")
        alt.commit()
        alt.close()
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 16)
            spalten = [z["name"] for z in db.execute("PRAGMA table_info(messlaeufe)")]
            zeile = db.execute("SELECT * FROM messlaeufe WHERE id = 'ML-1'").fetchone()
            self.assertEqual(messlauf._schon(db, "coaseAI", "a" * 40, "coaseai-pytest")["id"], "ML-1", "Bestand: Lauf der ganzen Suite")
            self.assertIsNone(messlauf._schon(db, "coaseAI", "a" * 40, "coaseai-pytest", json.dumps(["tests/unit/test_x.py"])))
            kurz = messlauf.an_story(db, "S-1")
        self.assertEqual(spalten[-10:-6], ["auswahl", "definition", "ursprung", "umfeld"])  # Schritte 017 (S-702 e) und 020 (S-707) hängen danach an
        self.assertEqual(spalten[-6:], ["rechner", "image_digest", "gestartet", "gewartet_ms", "vergleich", "architektur"])  # S-740, Schritt 220; S-741, Schritt 230; S-839
        self.assertEqual((zeile["zustand"], zeile["commit_hash"], zeile["auswahl"]), ("gruen", "a" * 40, ""))
        self.assertEqual([(z["id"], z["auswahl"]) for z in kurz], [("ML-1", [])])

    def test_schema_12_migriert_bestand(self):
        """0.13.0, Block 1: Eine Firma mit Schema 11 bekommt beim ersten Öffnen `story_vorgaenger` samt Index und in `eintraege` die Spalten `warte_rueckgaben`
        (0) und `deckel_seit` (der Zeitpunkt des Updates, damit der Deckel je Runde im Bestand nicht sofort greift). Zeilen, Runden und Marken bleiben.
        Block 7: dazu `planung_ziele_verlauf`, `eintraege.planung` mit dem Stempel für Einträge am Ende aus abgeschlossenen Planungen, wo er eindeutig ist,
        und `aussenschritte.kriterium` und `.faellig` (leer). Block 8: dazu die leere Tabelle `verwerfungen_vorgemerkt` samt Index."""
        import sqlite3
        import backlog
        pfad = kern.db_pfad()
        if pfad.exists():
            pfad.unlink()
        alt = sqlite3.connect(pfad)
        alt.executescript(kern.SCHEMA)
        ohne_block1(alt)
        self.assertNotIn("warte_rueckgaben", [z[1] for z in alt.execute("PRAGMA table_info(eintraege)")])
        alt.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, ersteller, erstellt, geaendert, runde, auto_rueckgaben) "
                    "VALUES ('S-1', 'story', 'w', 'x', 'y', 'z', 'q', 'zurueck', 'a1-po', 't', 't', 4, 1)")
        alt.execute("INSERT INTO takt_versuche VALUES ('umsetzung::S-1', 'zurueck|4|t', 2, 0)")
        alt.execute("INSERT INTO laeufe VALUES ('run-1', 'a1-autor-1', '1', 'm', '0.12.1', 'S-1', '', '', 'betrieb', 'A', 'A1', '2026-01-01T00:00:00+00:00', "
                    "'2026-01-01T00:10:00+00:00', 1, 1, 9.0, 0, '[]')")
        # Block 7: PL-1 abgeschlossen mit Z-1, PL-2 läuft mit Z-2. S-4 (abgenommen) lag in einem Sprint von PL-1, hängt aber unter Z-2 (von Hand umgehängt).
        alt.execute("INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES ('PL-1', 'abgeschlossen', 2, 'mensch:gruender', 't', 't'), "
                    "('PL-2', 'freigegeben', 2, 'mensch:gruender', 't', 't')")
        alt.execute("INSERT INTO planung_ziele VALUES ('Z-1', 'PL-1'), ('Z-2', 'PL-2')")
        alt.execute("INSERT INTO sprints (id, planung, team, etappe, nummer, von, erstellt) VALUES ('SP-1', 'PL-1', 'A1', 1, 1, 'a1-po', 't')")
        for kennung, ebene, parent, status, sprint in (("Z-1", "ziel", None, "bereit", None), ("E-1", "epic", "Z-1", "bereit", None),
                                                       ("F-1", "feature", "Z-1", "abgenommen", None), ("S-2", "story", "F-1", "abgenommen", "SP-1"),
                                                       ("S-3", "story", "F-1", "verworfen", None), ("Z-2", "ziel", None, "bereit", None),
                                                       ("F-2", "feature", "Z-2", "abgenommen", None), ("F-3", "feature", "Z-2", "abgenommen", None),
                                                       ("S-4", "story", "F-3", "abgenommen", "SP-1")):
            alt.execute("INSERT INTO eintraege (id, ebene, parent, fuer_wen, was, wozu, konsequenz, qualitaet, status, ersteller, erstellt, geaendert, sprint) "
                        "VALUES (?, ?, ?, 'w', 'x', 'y', 'z', 'q', ?, 'gruender', 't', 't', ?)", (kennung, ebene, parent, status, sprint))
        alt.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                    "VALUES ('AS-1', 'messung', 'Z-1', 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'stabs-agent', 't')")
        # Block 4: ein entschiedener Außenschritt im Bestand; `bedient_von` kommt aus `mensch`
        alt.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt, mensch, entschieden) "
                    "VALUES ('AS-2', 'probe', 'Z-1', 'z', 'e', 'gruender', '', '[]', '', 'abgelehnt', 'stabs-agent', 't', 'sparring', 't')")
        alt.execute("PRAGMA user_version=11")
        alt.commit()
        alt.close()
        vorher = kern.jetzt_iso()
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 16)  # 0.14.0, Teil K2: Schema 13; 0.15.0: Schema 14; 0.16.3, Teil 2: Schema 15; 0.16.6, OPL-51: Schema 16
            spalten = [z["name"] for z in db.execute("PRAGMA table_info(story_vorgaenger)")]
            schluessel = [z["name"] for z in sorted(db.execute("PRAGMA table_info(story_vorgaenger)"), key=lambda z: z["pk"]) if z["pk"]]
            indizes = {z["name"]: [s["name"] for s in db.execute(f"PRAGMA index_info({z['name']})")]
                       for z in db.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name = 'story_vorgaenger' AND name NOT LIKE 'sqlite_autoindex_%'")}
            story = db.execute("SELECT * FROM eintraege WHERE id = 'S-1'").fetchone()
            marken = [tuple(z) for z in db.execute("SELECT * FROM takt_versuche")]
            deckel = backlog.deckel_stand(db, story)
            stempel = {z["id"]: z["planung"] for z in db.execute("SELECT id, planung FROM eintraege")}
            verlauf = [z["name"] for z in db.execute("PRAGMA table_info(planung_ziele_verlauf)")]
            aussen_neu = tuple(db.execute("SELECT kriterium, faellig, bedient_von FROM aussenschritte WHERE id = 'AS-1'").fetchone())
            bedient = db.execute("SELECT bedient_von, mensch FROM aussenschritte WHERE id = 'AS-2'").fetchone()
            uebernahmen = [z["name"] for z in db.execute("PRAGMA table_info(aussen_uebernahmen)")]
            uebernahmen_index = {z["name"]: [s["name"] for s in db.execute(f"PRAGMA index_info({z['name']})")]
                                 for z in db.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name = 'aussen_uebernahmen' "
                                                     "AND name NOT LIKE 'sqlite_autoindex_%'")}
            vorgemerkt = [z["name"] for z in db.execute("PRAGMA table_info(verwerfungen_vorgemerkt)")]
            vorgemerkt_index = {z["name"]: [s["name"] for s in db.execute(f"PRAGMA index_info({z['name']})")]
                                for z in db.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name = 'verwerfungen_vorgemerkt' "
                                                    "AND name NOT LIKE 'sqlite_autoindex_%'")}
            # 0.13.0, Block 9: Go-Spalten leer, die zwei Tabellen leer samt Index
            go_aussen = tuple(db.execute(f"SELECT {', '.join(SPALTEN_B9_AUSSEN)} FROM aussenschritte WHERE id = 'AS-2'").fetchone())
            go_planung = tuple(db.execute(f"SELECT {', '.join(SPALTEN_B9_PLANUNGEN)} FROM planungen WHERE id = 'PL-1'").fetchone())
            go_tabellen = {t: ([z["name"] for z in db.execute(f"PRAGMA table_info({t})")], db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0],
                               {z["name"]: [s["name"] for s in db.execute(f"PRAGMA index_info({z['name']})")]
                                for z in db.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name = ? AND name NOT LIKE 'sqlite_autoindex_%'", (t,))})
                           for t in TABELLEN_B9}
        self.assertEqual(spalten, ["story", "vorgaengerin", "von", "ts"])
        self.assertEqual(schluessel, ["story", "vorgaengerin"])
        self.assertEqual(indizes, {"story_vorgaenger_vorgaengerin": ["vorgaengerin"]})
        self.assertEqual((story["runde"], story["auto_rueckgaben"], story["warte_rueckgaben"], story["status"]), (4, 1, 0, "zurueck"))
        self.assertGreaterEqual(story["deckel_seit"], vorher[:16], "Der Deckel im Bestand beginnt mit dem Update")
        self.assertEqual(backlog.gezaehlte_runden(story), 3)
        self.assertEqual((deckel["laeufe"], deckel["usd"]), (0, 0), "Läufe vor dem Update zählen nicht gegen den Deckel")
        self.assertEqual(marken, [("umsetzung::S-1", "zurueck|4|t", 2, 0)])
        # Block 7: Stempel nur am Ende und nur aus PL-1 (abgeschlossen). S-2, S-4 über den Sprint; F-1 und F-3 über ihre eingeplanten Stories; S-3 über Z-1.
        # E-1 ist nicht am Ende und folgt Z-1; F-2 hängt an Z-2, dessen Planung läuft; Ziele bekommen nie einen Stempel.
        self.assertEqual(stempel, {"S-1": "", "Z-1": "", "E-1": "", "F-1": "PL-1", "S-2": "PL-1", "S-3": "PL-1", "Z-2": "", "F-2": "", "F-3": "PL-1", "S-4": "PL-1"})
        self.assertEqual(verlauf, ["ziel", "planung", "grund", "mensch", "ts"])
        self.assertEqual(aussen_neu, ("", "", ""))
        # Block 4: bedient_von aus mensch, die leere Tabelle der Übernahmen samt Index
        self.assertEqual(tuple(bedient), ("sparring", "sparring"))
        self.assertEqual(uebernahmen, ["id", "aussenschritt", "datei", "story", "ziel", "bytes", "sha256", "agent", "ts"])
        self.assertEqual(uebernahmen_index, {"aussen_uebernahmen_story": ["story"]})
        # Block 8: die Tabelle der Vormerkungen, leer
        self.assertEqual(vorgemerkt, ["id", "eintrag", "grund", "mensch", "run", "agent", "status", "verwerfung", "abbruch", "ts", "erledigt"])
        self.assertEqual(vorgemerkt_index, {"verwerfungen_vorgemerkt_status": ["status", "eintrag"]})
        # Block 9: kein Go und kein Go vorab im Bestand
        self.assertEqual((go_aussen, go_planung), (("",) * len(SPALTEN_B9_AUSSEN), ("",) * len(SPALTEN_B9_PLANUNGEN)))
        self.assertEqual(go_tabellen, {"go_pruefungen": (["id", "planung", "ergebnis", "notiz", "von", "ts", "regeln"], 0,  # S-1033: Schritt 271 hängt `regeln` an
                                                          {"go_pruefungen_planung": ["planung"]}),
                                       "go_ablagen": (["id", "aussenschritt", "ort", "dateien", "bytes", "paket_sha256", "go_von", "mensch", "ts",
                                                       "akteur", "herkunft"], 0,  # S-415: Schritt 010 hängt `akteur` an, S-416: Schritt 011 `herkunft`
                                                      {"go_ablagen_aussenschritt": ["aussenschritt"]})})
        import planung
        with kern.lesen() as db:
            self.assertEqual([f["id"] for f in planung._features(db, "PL-2")], ["F-2"], "F-3 lag in PL-1 und fällt nicht in die laufende Planung")
            self.assertEqual([f["id"] for f in planung._features(db, "PL-1")], ["F-1", "F-3"])
        with kern.lesen() as db:  # Ein zweites Öffnen ändert nichts mehr (der Sprung lief schon).
            self.assertEqual(db.execute("SELECT deckel_seit FROM eintraege WHERE id = 'S-1'").fetchone()[0], story["deckel_seit"])

    def test_migration_budget_zur_letzten_planung(self):
        """0.13.0, Block 7b: Beim Sprung von 11 ziehen Zielbudgets aus `plaene` nach `ziel_budgets`, zur Planung, in der das Ziel zuletzt geplant war (Zeile in
        `planung_ziele`, gleich in welchem Status), ohne Planung für die nächste (leer). Andere Ebenen bleiben in `plaene`. Die Sperre sieht danach dieselben
        Werte wie vorher, denn vor 0.13.0 stand jedes Ziel in höchstens einer Planung (ausgenommen Einträge, die der Backfill aus Block 7 einer anderen Planung
        als der des Ziels zuordnet, b7-11)."""
        import sqlite3
        import controlling
        pfad = kern.db_pfad()
        if pfad.exists():
            pfad.unlink()
        alt = sqlite3.connect(pfad)
        alt.executescript(kern.SCHEMA)
        ohne_block1(alt)
        self.assertNotIn("ziel_budgets", {z[0] for z in alt.execute("SELECT name FROM sqlite_master WHERE type='table'")})
        alt.execute("INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES ('PL-1', 'abgeschlossen', 2, 'mensch:gruender', 't', 't'), "
                    "('PL-2', 'freigegeben', 2, 'mensch:gruender', 't', 't')")
        alt.execute("INSERT INTO planung_ziele VALUES ('Z-1', 'PL-1'), ('Z-2', 'PL-2')")
        for kennung, ebene, parent, status in (("Z-1", "ziel", None, "bereit"), ("Z-2", "ziel", None, "bereit"), ("Z-3", "ziel", None, "bereit"),
                                               ("F-2", "feature", "Z-2", "in_arbeit")):
            alt.execute("INSERT INTO eintraege (id, ebene, parent, fuer_wen, was, wozu, konsequenz, qualitaet, status, ersteller, erstellt, geaendert) "
                        "VALUES (?, ?, ?, 'w', 'x', 'y', 'z', 'q', ?, 'gruender', 't', 't')", (kennung, ebene, parent, status))
        for ebene, bezug, topf, betrag in (("ziel", "Z-1", "betrieb", 100.0), ("ziel", "Z-2", "betrieb", 50.0), ("ziel", "Z-3", "weiterentwicklung", 30.0),
                                           ("einheit", "A", "betrieb", 500.0)):
            alt.execute("INSERT INTO plaene VALUES (?, ?, ?, ?, 'mensch:gruender', 't')", (ebene, bezug, topf, betrag))
        alt.execute("INSERT INTO buchungen VALUES ('B-1', 'run-1', 'a1-autor-1', 'A1', 'A', 'F-2', 'Z-2', '', 'betrieb', 'm', 1, 1, 0, 0, 20.0, 't')")
        alt.execute("PRAGMA user_version=11")
        alt.commit()
        alt.close()
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 16)  # 0.14.0, Teil K2: Schema 13; 0.15.0: Schema 14; 0.16.3, Teil 2: Schema 15; 0.16.6, OPL-51: Schema 16
            budgets = [tuple(z) for z in db.execute("SELECT ziel, planung, topf, betrag_eur, gesetzt_von FROM ziel_budgets ORDER BY ziel")]
            plaene = [tuple(z) for z in db.execute("SELECT ebene, bezug, topf, betrag_eur FROM plaene")]
        self.assertEqual(budgets, [("Z-1", "PL-1", "betrieb", 100.0, "mensch:gruender"), ("Z-2", "PL-2", "betrieb", 50.0, "mensch:gruender"),
                                   ("Z-3", "", "weiterentwicklung", 30.0, "mensch:gruender")])
        self.assertEqual(plaene, [("einheit", "A", "betrieb", 500.0)])
        stand = controlling.rest_im_ziel("Z-2", "betrieb")
        self.assertEqual((stand["planung"], stand["plan_eur"], stand["ist_usd"]), ("PL-2", 50.0, 20.0))
        # Ein Rückweg auf 0.12.1 schriebe wieder in `plaene`. Beim nächsten Sprung zieht die Zeile um, zur jüngsten Planung aus dem Verlauf, wenn das Ziel in
        # keiner steht; ein zweiter Lauf findet nichts mehr.
        with kern.transaktion() as db:
            db.execute("INSERT INTO plaene VALUES ('ziel', 'Z-1', 'betrieb', 120.0, 'mensch:gruender', 't2')")
            db.execute("DELETE FROM planung_ziele WHERE ziel = 'Z-1'")
            db.execute("INSERT INTO planung_ziele_verlauf VALUES ('Z-1', 'PL-1', 'g', 'gruender', 't1')")
            kern._zielbudgets_umziehen(db)
            kern._zielbudgets_umziehen(db)
            budgets = [tuple(z) for z in db.execute("SELECT ziel, planung, topf, betrag_eur FROM ziel_budgets WHERE ziel = 'Z-1'")]
            self.assertEqual(db.execute("SELECT COUNT(*) FROM plaene WHERE ebene = 'ziel'").fetchone()[0], 0)
        self.assertEqual(budgets, [("Z-1", "PL-1", "betrieb", 120.0)])

    def test_rollback_bei_fehler(self):
        with self.assertRaises(ValueError):
            with kern.transaktion() as db:
                kern.neue_id(db, "X")
                raise ValueError
        with kern.transaktion() as db:
            self.assertEqual(kern.neue_id(db, "X"), "X-1")

    def test_sperre(self):
        self.assertTrue(kern.sperre_nehmen("a1-po", "S-1", "r1"))
        self.assertFalse(kern.sperre_nehmen("a1-po", "S-1", "r2"))
        self.assertTrue(kern.sperre_nehmen("a1-po", "S-2", "r2"))
        kern.sperre_loesen("a1-po", "S-1")
        self.assertTrue(kern.sperre_nehmen("a1-po", "S-1", "r2"))
        self.assertTrue(kern.sperre_nehmen("a1-po", "S-3", "r1", minuten=-1))
        self.assertTrue(kern.sperre_nehmen("a1-po", "S-3", "r2"))

    def test_konfiguration(self):
        self.assertEqual(kern.konfiguration()["eur_je_usd"], 0.92)
        kern.konfiguration_setzen(eur_je_usd=0.9)
        self.assertEqual(kern.konfiguration()["eur_je_usd"], 0.9)
        self.assertEqual(kern.konfiguration()["max_turns"], 40)

    def test_ohne_coase_home_fail_closed(self):
        import nachweis
        with self.als("a1-po"):
            del os.environ["COASE_HOME"]
            self.nein(nachweis.kette_pruefen(), "kein_coase_home")

    def test_ohne_modell_fail_closed(self):
        import nachweis
        kern.modell_pfad().unlink()
        self.nein(nachweis.kette_pruefen(), "kein_modell")

    def test_modell_kaputt_fail_closed(self):
        import nachweis
        kern.modell_pfad().write_text("{kaputt", encoding="utf-8")
        self.nein(nachweis.kette_pruefen(), "interner_fehler")


class Antworten(FirmaTest):
    def test_text_format(self):
        self.assertEqual(kern.antwort_text({"status": "DECIDED", "id": "V-1", "grund": None, "daten": {"a": 1}}), 'DECIDED V-1\n{"a": 1}')
        self.assertEqual(kern.antwort_text({"status": "REFUSED", "id": None, "grund": "nein", "daten": {}}), "REFUSED nein\n{}")

    def test_refused_landet_in_der_kette(self):
        import nachweis
        with self.als("gibt-es-nicht"):
            self.nein(nachweis.kette_pruefen(), "unbekannte_identitaet")
        letzter = self.letzter()
        self.assertEqual(letzter["ergebnis"], "REFUSED")
        self.assertEqual(letzter["agent"], "gibt-es-nicht")
        self.assertEqual(letzter["art"], "nachweis.kette_pruefen")


class RefusedFesteDaten(FirmaTest):
    """S-446 (Z-38 A-k5): Jede neue Zeile REFUSED trägt `handlung` und `freigabe_art` neben `grund`."""

    def test_refused_traegt_handlung_und_freigabe_art(self):
        import freigabe
        import nachweis
        texte = {"was": "x", "warum": "x", "risiko": "x", "rollback": "x", "nachweis": "x"}
        with self.als("stabs-agent"):
            kennung = self.ok(freigabe.freigabe_anfragen("aktion", gegenstand={"frei": True}, **texte))["id"]
        with self.als("a1-autor-1"):
            self.nein(freigabe.erteilen(kennung, "gruender"))
            erteilen = self.letzter()
            self.nein(freigabe.freigabe_anfragen("ziel", **texte), "anfrage_nicht_erlaubt")
            anfragen = self.letzter()
            self.nein(freigabe.freigabe_anfragen("gibt-es-nicht", **texte), "art_ungueltig")
            ungueltig = self.letzter()
            self.nein(freigabe.freigabe_status("A-999"), "freigabe_unbekannt")
            unbekannt = self.letzter()
        with self.als("gibt-es-nicht"):
            self.nein(nachweis.kette_pruefen(), "unbekannte_identitaet")
            ohne_freigabe = self.letzter()
        erwartet = [(erteilen, "freigabe.erteilen", "aktion"), (anfragen, "freigabe.freigabe_anfragen", "ziel"),
                    (ungueltig, "freigabe.freigabe_anfragen", ""), (unbekannt, "freigabe.freigabe_status", ""), (ohne_freigabe, "nachweis.kette_pruefen", "")]
        for zeile, handlung, art in erwartet:
            with self.subTest(handlung=handlung, art=art):
                self.assertEqual((zeile["ergebnis"], zeile["art"], zeile["daten"]["handlung"], zeile["daten"]["freigabe_art"]), ("REFUSED", handlung, handlung, art))
                self.assertTrue(zeile["daten"]["grund"])
        self.assertEqual(erteilen["daten"]["behauptet"], "gruender")
        # Ein direkter Schreiber (Guard, Takt, Integration) bekommt die Felder auch; gleichnamige Angaben zählen nicht.
        direkt = kern.nachweis("test.direkt", {"grund": "x", "handlung": "anderes", "freigabe_art": "erfunden"}, "REFUSED", akteur="test")
        self.assertEqual(direkt["daten"], {"grund": "x", "handlung": "test.direkt", "freigabe_art": ""})
        self.assertEqual(kern.nachweis("test.entschieden", {"grund": "x"}, akteur="test")["daten"], {"grund": "x"})
        self.assertEqual(kern.refused_ohne_feste_daten(), [])
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_zeile_ohne_feste_daten_wird_gemeldet(self):
        gut = {"grund": "nein", "handlung": "a.b", "freigabe_art": ""}

        def zeile(seq, daten, ergebnis="REFUSED", v=2):
            return {"seq": seq, "art": "a.b", "ergebnis": ergebnis, "daten": daten, **({"v": v} if v else {})}

        self.assertEqual(kern.refused_ohne_feste_daten([zeile(1, {"grund": "nein"})]), [1])
        schlecht = [zeile(2, {k: w for k, w in gut.items() if k != "handlung"}), zeile(3, {k: w for k, w in gut.items() if k != "freigabe_art"}),
                    zeile(4, {**gut, "handlung": "anders"}), zeile(5, {**gut, "freigabe_art": "erfunden"})]
        self.assertEqual(kern.refused_ohne_feste_daten([zeile(1, gut), *schlecht]), [2, 3, 4, 5])
        self.assertEqual(kern.refused_ohne_feste_daten(schlecht, ab_seq=4), [4, 5])
        # Zeilen der Fassung 1 und DECIDED bleiben unberührt.
        self.assertEqual(kern.refused_ohne_feste_daten([zeile(6, {"grund": "nein"}, v=None), zeile(7, {"grund": "nein"}, "DECIDED")]), [])


class KetteMitZeilentrennern(FirmaTest):
    def test_seltene_zeilentrenner_im_freitext_brechen_die_pruefung_nicht(self):
        for zeichen in ("\u2028", "\u2029", "\x85", "\x0b", "\x0c"):
            kern.nachweis("test.text", {"text": f"erste{zeichen}zweite"}, akteur="test")
        self.assertTrue(kern.kette_pruefen()["ok"])
