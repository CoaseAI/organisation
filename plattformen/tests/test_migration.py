"""S-219 (S-O1.2): Schema-Migration aus benannten, idempotenten Schritten statt einer gemeinsamen Schemaversion."""
import sqlite3
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import kern


def _schema(db):
    """Gesamtes Schema (Tabellen, Spalten, Indizes) als vergleichbare Zeilen, ohne Zeitstempel der Migrationen."""
    zeilen = [tuple(z) for z in db.execute("SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name")]
    spalten = []
    for tabelle in sorted(z[1] for z in zeilen if z[0] == "table"):
        spalten.append((tabelle, tuple(tuple(s) for s in db.execute(f"PRAGMA table_info({tabelle})"))))
    return zeilen, spalten


class MigrationBenannt(FirmaTest):
    def test_schritte_sind_benannt_eindeutig_und_geordnet(self):
        namen = [name for name, _ in kern.MIGRATIONEN]
        self.assertEqual(len(namen), len(set(namen)))
        self.assertEqual(namen, sorted(namen))
        for name in namen:
            self.assertRegex(name, r"^\d{3}_[a-z_]+$")

    def test_frische_datenbank_vermerkt_alle_schritte(self):
        with kern.lesen() as db:
            fertig = {z["name"] for z in db.execute("SELECT name FROM migrationen")}
        self.assertEqual(fertig, {name for name, _ in kern.MIGRATIONEN})

    def test_zweimal_ausgefuehrt_ergibt_dasselbe_schema(self):
        with kern.transaktion() as db:
            vorher = _schema(db)
            kern._migrieren(db)  # alles vermerkt: nichts zu tun
            self.assertEqual(_schema(db), vorher)
            db.execute("DELETE FROM migrationen")  # erzwungen: jeder Schritt läuft noch einmal über ein fertiges Schema
            kern._migrieren(db)
            self.assertEqual(_schema(db), vorher)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM migrationen").fetchone()[0], len(kern.MIGRATIONEN))

    def test_bestand_ohne_entscheidung_belege_wird_nachgezogen(self):
        """Notfallpatch 0.18.3-1: Bestand mit 001..013 vermerkt und ohne `entscheidung_belege` (wie die Firma nach dem Einspielen von 0.18.3)."""
        with kern.transaktion() as db:
            db.execute("DROP TABLE entscheidung_belege")
            db.execute("DELETE FROM migrationen WHERE name = '014_tabellen_nachziehen'")
            kern._migrieren(db)
            self.assertIsNotNone(db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'entscheidung_belege'").fetchone())
            self.assertIsNotNone(db.execute("SELECT 1 FROM migrationen WHERE name = '014_tabellen_nachziehen'").fetchone())

    def test_bestand_ohne_dienstleister_tabellen_wird_nachgezogen(self):
        """S-1495: Ein Bestand mit allen Schritten vor 283 bekommt Sperr- und Kontakttabelle leer."""
        with kern.transaktion() as db:
            for tabelle in ("dienstleister_sperren", "dienstleister_kontakte"):
                db.execute(f"DROP TABLE {tabelle}")
            db.execute("DELETE FROM migrationen WHERE name = '283_dienstleister'")
            kern._migrieren(db)
            for tabelle in ("dienstleister_sperren", "dienstleister_kontakte"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {tabelle}").fetchone()[0], 0)

    def test_bestand_ohne_teilauftraege_wird_nachgezogen(self):
        """S-1500: Ein Bestand mit allen Schritten vor 284 bekommt die Tabelle der Teilaufträge leer."""
        with kern.transaktion() as db:
            db.execute("DROP TABLE dienstleister_teilauftraege")
            db.execute("DELETE FROM migrationen WHERE name = '284_dienstleister_teilauftraege'")
            kern._migrieren(db)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM dienstleister_teilauftraege").fetchone()[0], 0)

    def test_jede_tabelle_aus_schema_besteht_nach_der_migration(self):
        """Jede Tabelle aus SCHEMA ist nach der Migration da, auch wenn sie erst nach 001 in SCHEMA kam."""
        import re
        with kern.lesen() as db:
            da = {z[0] for z in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertEqual(set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", kern.SCHEMA)) - da, set())

    def test_bestand_ohne_migrationstabelle_wird_nachgezogen(self):
        pfad = kern.db_pfad()
        pfad.unlink(missing_ok=True)
        alt = sqlite3.connect(pfad)
        alt.executescript(kern.SCHEMA)
        alt.execute("PRAGMA user_version=16")
        alt.commit()
        alt.close()
        with kern.lesen() as db:
            fertig = {z["name"] for z in db.execute("SELECT name FROM migrationen")}
        self.assertEqual(fertig, {name for name, _ in kern.MIGRATIONEN})

    def test_keine_gemeinsame_schemaversion_im_produkt(self):
        gesucht = "SCHEMA" + "_VERSION"  # nicht als Ganzes im Quelltext, sonst zählte dieser Test selbst
        treffer = [p.name for p in PLATTFORMEN_ORDNER.rglob("*.py") if gesucht in p.read_text(encoding="utf-8")]
        self.assertEqual(treffer, [])


# RS-04a (Feature FK-38, Quelle OPL-73): Migration gegen ein Altabbild der Linie 0.18.x statt nur gegen einen frischen oder nachgebauten Bestand.
ALTABBILD = Path(__file__).resolve().parent / "daten" / "altabbild-0.18.11.sql"


def _spalten_je_tabelle(db):
    """{Tabelle: [Spalten in Reihenfolge]} aller Tabellen außer den internen von SQLite."""
    tabellen = [z[0] for z in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {t: [s[1] for s in db.execute(f'PRAGMA table_info("{t}")')] for t in tabellen}


def _zeilen_je_tabelle(db, spalten):
    """{Tabelle: [(rowid, Werte der genannten Spalten)]} je Tabelle aus `spalten`, nach rowid."""
    return {t: [tuple(z) for z in db.execute(f'SELECT rowid, {", ".join(chr(34) + s + chr(34) for s in sp)} FROM "{t}" ORDER BY rowid')]
            for t, sp in spalten.items()}


def _aktuelles_schema():
    """{Tabelle: [Spalten]} des aktuellen `kern.SCHEMA`, angelegt in einer leeren Datenbank im Speicher."""
    db = sqlite3.connect(":memory:")
    try:
        db.executescript(kern.SCHEMA)
        return _spalten_je_tabelle(db)
    finally:
        db.close()


# RS-04an (Feature FK-38, Nachbesserung zu RS-04a): der echte Vermerkstand einer Datenbank aus org-v0.18.11. Herkunft: Commit 0aa46ac7 (Stand 0.18.11),
# plattformen/kern.py ca. :795-817, Schrittliste MIGRATIONEN dort: 001_tabellen bis 022_schrittbindung. Eine Datenbank aus diesem Stand hat jeden dieser
# Schritte in `migrationen`; im Betrieb laufen beim Umzug nur 023 und folgende. Das Abbild selbst vermerkt nur 001 und 002, der Test trägt den Rest nach.
VERMERKT_0_18_11 = (
    "001_tabellen", "002_spalten", "003_zielbudgets_umziehen", "004_stufe_nachtragen", "005_abdeckung_uebergang", "006_freigaben_weg",
    "007_entscheidung_nutzung", "008_nachrichten_trace", "009_aussen_wirkung", "010_fachtabellen_akteur", "011_fachtabellen_herkunft",
    "012_nachrichten_journal", "013_subagent_laeufe", "014_tabellen_nachziehen", "015_story_vorlage", "016_rueckgaben_ursache",
    "017_zustimmung_uebernahme", "018_merge_queue", "019_release_vorrang", "020_nachmessen", "021_bericht_vormerkung", "022_schrittbindung",
)
VERMERK_ZEIT = "2026-11-01T08:00:00+00:00"  # erfunden, wie die Zeilen des Abbilds


def _db_entfernen():
    """Löscht die Datenbank der Testfirma samt WAL und SHM; der nächste `kern.lesen` legt sie neu an."""
    pfad = kern.db_pfad()
    for rest in (pfad, pfad.with_name(pfad.name + "-wal"), pfad.with_name(pfad.name + "-shm")):
        rest.unlink(missing_ok=True)


def _fehlende_spalten(soll, ist):
    """{Tabelle: [Spalten]} aus `soll`, die in `ist` fehlen; eine fehlende Tabelle mit allen ihren Spalten. Leer heißt vollständig (RS-04a k2, RS-04an k2/k3)."""
    return {t: sorted(set(sp) - set(ist.get(t, []))) for t, sp in soll.items() if set(sp) - set(ist.get(t, []))}


class MigrationAltabbild(FirmaTest):
    """RS-04a k1 und k2: Das Abbild unter tests/daten/ ist eine Datenbank aus org-v0.18.11; `kern.verbinden` migriert sie wie im Betrieb.
    Vergleichsgrundlage ist zweimal das aktuelle Schema: der Text `kern.SCHEMA` für sich (`_aktuelles_schema`) und die frische Datenbank der Testfirma, die
    `verbinden` aus SCHEMA und allen Schritten aus MIGRATIONEN anlegt (`frisch`). Die zweite enthält auch die Spalten, die nur ein Schritt mit ALTER TABLE anlegt."""

    def _altabbild_laden(self, vermerkt=()):
        """Ersetzt die Datenbank der Testfirma durch das Abbild (wie `test_bestand_ohne_migrationstabelle_wird_nachgezogen`). Liefert den Stand vor der
        Migration: (Spalten je Tabelle, Zeilen je Tabelle, user_version, vermerkte Schritte), und in `self.frisch` die Spalten je Tabelle der frischen
        Datenbank davor. RS-04an: `vermerkt` sind Schritte, die nach dem Laden in `migrationen` nachgetragen werden (VERMERKT_0_18_11: echter Vermerkstand)."""
        with kern.lesen() as db:
            self.frisch = _spalten_je_tabelle(db)
        _db_entfernen()
        alt = sqlite3.connect(kern.db_pfad())
        try:
            alt.executescript(ALTABBILD.read_text(encoding="utf-8"))
            alt.executemany("INSERT OR IGNORE INTO migrationen (name, ts) VALUES (?, ?)", [(name, VERMERK_ZEIT) for name in vermerkt])
            alt.commit()
            spalten = _spalten_je_tabelle(alt)
            zeilen = _zeilen_je_tabelle(alt, spalten)
            stempel = alt.execute("PRAGMA user_version").fetchone()[0]
            vermerkt = {z[0] for z in alt.execute("SELECT name FROM migrationen")}
        finally:
            alt.close()
        return spalten, zeilen, stempel, vermerkt

    # k1: das Abbild
    def test_rs04a_altabbild_ist_sql_text_unter_daten(self):
        self.assertEqual(ALTABBILD.parent.name, "daten")
        self.assertEqual(ALTABBILD.suffix, ".sql")
        roh = ALTABBILD.read_bytes()
        self.assertNotIn(b"\0", roh)
        self.assertFalse(roh.startswith(b"SQLite format 3"))
        roh.decode("utf-8")  # Text, kein Binär

    def test_rs04a_altabbild_herkunft_im_kopfkommentar(self):
        kopf = []
        for zeile in ALTABBILD.read_text(encoding="utf-8").splitlines():
            if not zeile.startswith("--"):
                break
            kopf.append(zeile)
        kopf = "\n".join(kopf)
        self.assertIn("org-v0.18.11", kopf)  # Tag
        self.assertIn("_quellen/beilagen/ALTSCHEMA-0.18.x.sql", kopf)  # Datei
        self.assertIn("RS-04a", kopf)

    def test_rs04a_altabbild_hat_schema_der_linie_018(self):
        spalten, _, stempel, vermerkt = self._altabbild_laden()
        self.assertEqual(stempel, 16)
        self.assertEqual(stempel, kern.USER_VERSION_ALT)
        self.assertIn("migrationen", spalten)
        self.assertNotEqual(vermerkt, {name for name, _ in kern.MIGRATIONEN})
        aktuell = _aktuelles_schema()
        # Älter als das aktuelle Schema: Es fehlen Tabellen aus SCHEMA und Spalten, die erst ein Schritt anlegt; keine Tabelle ist fremd.
        self.assertTrue(set(aktuell) - set(spalten))
        self.assertTrue(any(set(self.frisch[t]) - set(sp) for t, sp in spalten.items() if t in self.frisch))
        self.assertEqual(set(spalten) - set(self.frisch), set())

    def test_rs04a_altabbild_je_tabelle_eine_bis_zwei_zeilen(self):
        _, zeilen, _, _ = self._altabbild_laden()
        self.assertEqual({t: len(z) for t, z in zeilen.items() if not 1 <= len(z) <= 2}, {})

    # k2: Migration wie im Betrieb
    def test_rs04a_migration_altabbild_jede_schema_tabelle(self):
        """Lädt das Abbild, migriert über `kern.lesen` (`verbinden`, wie jeder Prozess der Firma) und prüft jede Tabelle und Spalte aus SCHEMA und jede Zeile."""
        spalten_vorher, zeilen_vorher, _, _ = self._altabbild_laden()
        with kern.lesen() as db:
            spalten_nachher = _spalten_je_tabelle(db)
            zeilen_nachher = _zeilen_je_tabelle(db, spalten_vorher)
        aktuell = _aktuelles_schema()
        for name, soll in (("SCHEMA", aktuell), ("frische Datenbank", self.frisch)):
            with self.subTest(grundlage=name):
                self.assertEqual(set(soll) - set(spalten_nachher), set())
                fehlend = {t: sorted(set(sp) - set(spalten_nachher.get(t, []))) for t, sp in soll.items() if set(sp) - set(spalten_nachher.get(t, []))}
                self.assertEqual(fehlend, {})
        # Jede Zeile des Abbilds ist erhalten, mit derselben rowid und denselben Werten in jeder Spalte, die sie schon hatte.
        for tabelle, zeilen in zeilen_vorher.items():
            with self.subTest(tabelle=tabelle):
                nachher = {z[0]: z for z in zeilen_nachher[tabelle]}
                self.assertEqual([nachher.get(z[0]) for z in zeilen], zeilen)

    def test_rs04a_migration_altabbild_alle_schritte_vermerkt(self):
        self._altabbild_laden()
        with kern.lesen() as db:
            fertig = {z["name"] for z in db.execute("SELECT name FROM migrationen")}
            stempel = db.execute("PRAGMA user_version").fetchone()[0]
            journal = db.execute("SELECT COUNT(*) FROM nachrichten_journal WHERE nachricht = 'N-1'").fetchone()[0]
        self.assertEqual(fertig, {name for name, _ in kern.MIGRATIONEN})
        self.assertEqual(stempel, kern.USER_VERSION_ALT)
        self.assertEqual(journal, 1)  # 012 legt für N-1 keinen zweiten Eintrag an: Sie hat ihren Eingang schon


class MigrationAltabbildEchterVermerkstand(FirmaTest):
    """RS-04an (Feature FK-38): wie MigrationAltabbild, aber mit dem echten Vermerkstand einer Datenbank aus org-v0.18.11 (VERMERKT_0_18_11). Nur so läuft im
    Test, was im Betrieb läuft (023 und folgende), und eine Spalte, die jemand im Rumpf eines schon gelaufenen Schritts ergänzt, fällt auf."""

    _altabbild_laden = MigrationAltabbild._altabbild_laden  # dasselbe Laden, ohne die RS-04a-Tests ein zweites Mal zu erben

    # k1: echter Vermerkstand
    def test_rs04an_k1_vermerkstand_genau_die_schritte_aus_0_18_11(self):
        _, _, stempel, vermerkt = self._altabbild_laden(VERMERKT_0_18_11)
        self.assertEqual(vermerkt, set(VERMERKT_0_18_11))
        self.assertEqual(len(VERMERKT_0_18_11), 22)
        self.assertEqual(VERMERKT_0_18_11[-1], "022_schrittbindung")
        self.assertEqual(stempel, kern.USER_VERSION_ALT)  # der Stempel setzt die Vermerke nicht zurück (`_stempel_zu_alt`)

    def test_rs04an_k1_konstante_ist_der_anfang_von_migrationen(self):
        """Vermerkte Schritte werden nie umbenannt oder umgestellt: Die Konstante ist genau der Anfang der heutigen Schrittliste."""
        self.assertEqual(tuple(n for n, _ in kern.MIGRATIONEN[:len(VERMERKT_0_18_11)]), VERMERKT_0_18_11)

    def test_rs04an_k1_im_umzug_laufen_nur_die_schritte_ab_023(self):
        """Wie im Betrieb: Beim Umzug läuft kein Schritt aus 001 bis 022 noch einmal, jeder spätere genau einmal, in der Reihenfolge der Liste."""
        self._altabbild_laden(VERMERKT_0_18_11)
        erwartet = [n for n, _ in kern.MIGRATIONEN if n not in VERMERKT_0_18_11]
        gelaufen = []

        def aufzeichnen(name, schritt):
            def lauf(db, neu):
                gelaufen.append(name)
                schritt(db, neu)
            return lauf

        with mock.patch.object(kern, "MIGRATIONEN", tuple((n, aufzeichnen(n, s)) for n, s in kern.MIGRATIONEN)):
            with kern.lesen() as db:
                fertig = {z["name"] for z in db.execute("SELECT name FROM migrationen")}
        self.assertEqual(gelaufen, erwartet)
        self.assertEqual(gelaufen[0], "023_messlauf_pflicht")
        self.assertEqual(fertig, {n for n, _ in kern.MIGRATIONEN})

    # k2: jede Tabelle und Spalte des aktuellen Schemas nach der Migration
    def test_rs04an_k2_migration_echter_vermerkstand_jede_spalte(self):
        spalten_vorher, zeilen_vorher, _, _ = self._altabbild_laden(VERMERKT_0_18_11)
        with kern.lesen() as db:
            spalten_nachher = _spalten_je_tabelle(db)
            zeilen_nachher = _zeilen_je_tabelle(db, spalten_vorher)
        for name, soll in (("SCHEMA", _aktuelles_schema()), ("frische Datenbank", self.frisch)):
            with self.subTest(grundlage=name):
                self.assertEqual(_fehlende_spalten(soll, spalten_nachher), {})
        for tabelle, zeilen in zeilen_vorher.items():
            with self.subTest(tabelle=tabelle):
                nachher = {z[0]: z for z in zeilen_nachher[tabelle]}
                self.assertEqual([nachher.get(z[0]) for z in zeilen], zeilen)

    # k3: Gegenprobe, rot ohne Schutz
    def _mit_probespalte(self):
        """Ersetzt im Testlauf Schritt 022 durch sich selbst plus eine Spalte `bericht_vormerkungen.rs04an_probe`: der Fehler „Spalte im Rumpf eines schon
        gelaufenen Schritts ergänzt statt neuer Schritt“. Nur per mock, der Code bleibt unverändert."""
        original = dict(kern.MIGRATIONEN)["022_schrittbindung"]

        def schritt_022_mit_probe(db, neu):
            original(db, neu)
            if "rs04an_probe" not in {z[1] for z in db.execute("PRAGMA table_info(bericht_vormerkungen)")}:
                db.execute("ALTER TABLE bericht_vormerkungen ADD COLUMN rs04an_probe TEXT NOT NULL DEFAULT ''")
                neu.add(("bericht_vormerkungen", "rs04an_probe"))

        return mock.patch.object(kern, "MIGRATIONEN", tuple((n, schritt_022_mit_probe if n == "022_schrittbindung" else s) for n, s in kern.MIGRATIONEN))

    def _vergleich_mit_probe(self, vermerkt):
        """Frische Datenbank und Umzug des Abbilds, beide mit der Probespalte in 022; liefert den Vergleich aus k2 gegen die frische Datenbank."""
        with self._mit_probespalte():
            _db_entfernen()  # die frische Datenbank in `_altabbild_laden` entsteht so mit dem veränderten Schritt 022
            self._altabbild_laden(vermerkt)
            with kern.lesen() as db:
                nachher = _spalten_je_tabelle(db)
        self.assertIn("rs04an_probe", self.frisch["bericht_vormerkungen"])
        return _fehlende_spalten(self.frisch, nachher)

    def test_rs04an_k3_spalte_in_vermerktem_schritt_wird_gemeldet(self):
        self.assertEqual(self._vergleich_mit_probe(VERMERKT_0_18_11), {"bericht_vormerkungen": ["rs04an_probe"]})

    def test_rs04an_k3_ohne_echten_vermerkstand_bliebe_der_fehler_verdeckt(self):
        """Der Grund der Nachbesserung: Mit dem Vermerkstand des Abbilds allein (001, 002) läuft 022 noch einmal und legt die Spalte an, der Vergleich schweigt."""
        self.assertEqual(self._vergleich_mit_probe(()), {})
