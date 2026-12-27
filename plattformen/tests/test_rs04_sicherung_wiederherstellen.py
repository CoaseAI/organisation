"""RS-04 (Feature FK-38, Quelle OPL-73, Entscheidung Gruender 09.12.): DB-Rückweg nach dem Einspielen. `einspielen` legt nach dem Anhalten und vor
`sicherung.update` eine Kopie von `firma.sqlite` an (`einspielen._db_sichern`, Ablage `laufzeit/db_sicherungen/`), und `./firma sicherung wiederherstellen
--mensch gruender` (`einspielen.sicherung_wiederherstellen_mensch`) spielt nach dem Code-Rückweg die passende zurück (`alt` == HEAD des Gerüsts). Nur der Gründer im
eigenen Terminal (`handlung_weg.nur_gruender_terminal`).

„DB unverändert“ heißt hier: Schema, `migrationen` und alle Tabellen außer `nachweis_kopf` zeilengleich. Jede Weigerung schreibt über `@kern.antwortet` eine
REFUSED-Zeile und dabei `nachweis_kopf`; ein Vergleich der Bytes der Datei ginge darum nicht (Prüfung des Architekten 09.12.).

Jeder Test ist am Stand vor RS-04 rot: Dort fehlen `_db_sichern`, `sicherung_wiederherstellen_mensch`, `db_sicherungen_lesen`, die Aufrufstelle in
`handlung_weg.AUFRUFSTELLEN`, der Befehl `sicherung` der CLI und `db_sicherungen` in `sicherung.LAUFZEIT_OHNE`. Dateiname in test_[k-z]*.py (Suite
org-plattform-2). Die Nähte für launchd kommen aus test_einspielen (als Modul importiert: Seine Testklassen laufen so nicht ein zweites Mal)."""
import argparse
import contextlib
import io
import json
import os
import sqlite3
import subprocess
from pathlib import Path
from unittest import mock

import test_einspielen  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_sicherung  # ebenso
import test_stab_sitzung  # ebenso

import cli
import einspielen
import handlung_weg
import kern
import launcher
import sicherung
import werkzeugschritt

Launchd = test_einspielen.Launchd
PROBE_SCHRITT = "999_rs04_probe"
ERZEUGEN = "import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text({!r})\n"


def zustand(pfad=None):
    """Schema, `migrationen` und die Zeilen aller Tabellen außer `nachweis_kopf` einer Datenbank, gelesen ohne `kern.verbinden` (das migrierte sonst)."""
    db = sqlite3.connect(str(pfad or kern.db_pfad()))
    try:
        schema = [tuple(z) for z in db.execute("SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name")]
        tabellen = [z[1] for z in schema if z[0] == "table" and z[1] != "nachweis_kopf"]
        zeilen = {t: sorted((tuple(z) for z in db.execute(f'SELECT * FROM "{t}"')), key=repr) for t in tabellen}
        migrationen = sorted(z[0] for z in db.execute("SELECT name FROM migrationen"))
    finally:
        db.close()
    return {"schema": schema, "migrationen": migrationen, "zeilen": zeilen}


def schema_und_migrationen(pfad=None):
    stand = zustand(pfad)
    return stand["schema"], stand["migrationen"]


def spalten(tabelle):
    db = sqlite3.connect(str(kern.db_pfad()))
    try:
        return [z[1] for z in db.execute(f'PRAGMA table_info("{tabelle}")')]
    finally:
        db.close()


def ablage():
    """Dateinamen in laufzeit/db_sicherungen/."""
    ordner = kern.laufzeit() / einspielen.DB_SICHERUNGEN
    return sorted(p.name for p in ordner.iterdir()) if ordner.is_dir() else []


def sicherungskopf(pfad):
    """O175t: seq in `nachweis_kopf` einer Sicherungsdatei, nur gelesen; 0 ohne Kopf."""
    db = sqlite3.connect(f"{Path(pfad).resolve().as_uri()}?mode=ro", uri=True)
    try:
        zeile = db.execute("SELECT seq FROM nachweis_kopf WHERE id = 1").fetchone()
    finally:
        db.close()
    return zeile[0] if zeile else 0


class Grundlage(test_einspielen.EinspielenTest):
    def neuer_stand(self, text):
        """Ein neuer Commit im Gerüst über dem aktuellen HEAD; danach steht der Arbeitsbaum wieder auf dem alten HEAD. Liefert (alt, neu)."""
        alt = self.kopf()
        neu = self.erzeugen(ERZEUGEN.format(text))
        subprocess.run(["git", "checkout", "-q", alt], cwd=self.home / "geruest", check=True)
        return alt, neu

    def rueckweg_bereit(self):
        """A eingespielt, dann B, dann der Code-Rückweg auf A: Es gibt die passende Sicherung (alt == A). Liefert (A, B, db_sicherung von B)."""
        a, b = self.neuer_stand("B")
        with self.launchd(Launchd(False)):
            daten = self.ok(self.einspielen(b))
            self.assertEqual(self.ok(self.einspielen(a))["zustimmung"]["art"], "rueckweg")
        self.assertEqual(self.kopf(), a)
        return a, b, daten["db_sicherung"]

    def wiederherstellen(self, mensch="gruender", dienst=None):
        with self.launchd(dienst or Launchd(False)), self.als(None):
            return einspielen.sicherung_wiederherstellen_mensch(mensch)

    def nach_der_sicherung_schreiben(self, name="RS04-NACH"):
        """Eine Zeile, die nach der Sicherung in die DB kommt."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO zaehler (name, wert) VALUES (?, 1)", (name,))

    def zeile_da(self, name="RS04-NACH"):
        return any(z[0] == name for z in zustand()["zeilen"]["zaehler"])

    def unveraendert(self, vorher):
        self.assertEqual(zustand(), vorher, "Schema, migrationen und alle Tabellen außer nachweis_kopf unverändert")


# --- k1: Sicherung vor dem Update, Wiederherstellen -----------------------------

class Anlegen(Grundlage):
    def test_rs04_einspielen_legt_sicherung_vor_update_an(self):
        """Reihe über die Nähte (wie test_einspielen.ModellVorUpdate): bootout, dann die Sicherung, dann update; ohne Takt kein bootout. Zwischen bootout und
        update kein neuer Eintrag in der Kette. Die .json nennt alt (HEAD vor dem Update) und ziel; `db_sicherung` steht in Antwort und Nachweis."""
        for geladen in (True, False):
            with self.subTest(geladen=geladen):
                alt, neu = self.neuer_stand(f"geladen={geladen}")
                reihe, dienst = [], Launchd(geladen, [111] if geladen else [])
                echt_launchctl, echt_sichern, echt_update = dienst.launchctl, einspielen._db_sichern, einspielen.sicherung.update

                def launchctl(*argumente):
                    if argumente[0] == "bootout":
                        reihe.append(("bootout", len(kern.nachweise_lesen())))
                    return echt_launchctl(*argumente)

                def sichern(a, z):
                    reihe.append(("sichern", a, z, len(kern.nachweise_lesen())))
                    return echt_sichern(a, z)

                def update(c, m):
                    reihe.append(("update", c, len(kern.nachweise_lesen())))
                    return echt_update(c, m)

                dienst.launchctl = launchctl
                with self.launchd(dienst), mock.patch.object(einspielen, "_db_sichern", side_effect=sichern), \
                        mock.patch.object(einspielen.sicherung, "update", side_effect=update):
                    daten = self.ok(self.einspielen(neu))
                schritte = [r[0] for r in reihe]
                self.assertEqual(schritte, (["bootout"] if geladen else []) + ["sichern", "update"])
                sichern_zeile, update_zeile = reihe[-2], reihe[-1]
                self.assertEqual((sichern_zeile[1], sichern_zeile[2], update_zeile[1]), (alt, neu, neu))
                laengen = {r[-1] for r in reihe}
                self.assertEqual(len(laengen), 1, f"kein Eintrag in der Kette zwischen bootout und update: {reihe}")
                db_sicherung = daten["db_sicherung"]
                self.assertEqual(set(db_sicherung), {"datei", "alt", "ziel", "sha256"})
                self.assertEqual((db_sicherung["alt"], db_sicherung["ziel"]), (alt, neu))
                ordner = kern.laufzeit() / einspielen.DB_SICHERUNGEN
                self.assertTrue(db_sicherung["datei"].endswith(f"-{alt[:12]}.sqlite"))
                self.assertNotIn("/", db_sicherung["datei"], "nur der Dateiname")
                angaben = json.loads((ordner / db_sicherung["datei"]).with_suffix(".json").read_text(encoding="utf-8"))
                self.assertEqual((angaben["alt"], angaben["ziel"], angaben["sha256"]), (alt, neu, db_sicherung["sha256"]))
                self.assertEqual(angaben["sha256"], einspielen._sha256(ordner / db_sicherung["datei"]))
                self.assertEqual(angaben["migrationen"], sorted(n for n, _ in kern.MIGRATIONEN))
                self.assertTrue(angaben["zeit"])
                self.assertEqual(self.letzter("einspielen.einspielen")["daten"]["db_sicherung"], db_sicherung)
                self.assertEqual(self.kopf(), neu)
                self.assertFalse([n for n in ablage() if n.endswith(".tmp")], "kein Rest der Zwischendatei")

    def test_rs04_sicherung_scheitert_kein_update(self):
        """Scheitert die Sicherung, läuft kein update; der Takt startet wieder, wenn er lief; das Gerüst bleibt auf dem alten Stand."""
        alt, neu = self.neuer_stand("scheitert")
        with self.launchd(Launchd(True, [111])) as d, mock.patch.object(einspielen, "_db_sichern", side_effect=OSError("Probe")), \
                mock.patch.object(einspielen.sicherung, "update") as update, contextlib.redirect_stderr(io.StringIO()):
            antwort = self.einspielen(neu)
        self.assertEqual(antwort["status"], "REFUSED")
        update.assert_not_called()
        self.assertEqual((d.arten(), d.geladen, len(d.pids)), (["bootout", "bootstrap"], True, 1))
        self.assertEqual(self.kopf(), alt)

    def test_rs04_db_sicherung_in_weigerung_nach_dem_update(self):
        """`pruefung_fehlgeschlagen` trägt `**ergebnis`, also auch `db_sicherung`."""
        alt, neu = self.neuer_stand("rot")
        rot = {"ok": False, "ergebnisse": {"linter": False}, "grund": "REFUSED pruefung_fehlgeschlagen"}
        with self.launchd(Launchd(False), rot):
            antwort = self.nein(self.einspielen(neu), "pruefung_fehlgeschlagen")
        self.assertEqual((antwort["daten"]["db_sicherung"]["alt"], antwort["daten"]["db_sicherung"]["ziel"]), (alt, neu))


class Wiederherstellen(Grundlage):
    def test_rs04_wiederherstellen_spielt_sicherung_zurueck(self):
        a, b = self.neuer_stand("B")
        with self.launchd(Launchd(False)):
            db_sicherung = self.ok(self.einspielen(b))["db_sicherung"]
        self.nach_der_sicherung_schreiben()
        with self.launchd(Launchd(False)):
            self.ok(self.einspielen(a))  # Code-Rückweg
        datei = kern.laufzeit() / einspielen.DB_SICHERUNGEN / db_sicherung["datei"]
        erwartet = zustand(datei)
        self.assertTrue(self.zeile_da())
        stand, ende = sicherungskopf(datei), kern._letzter_eintrag()["seq"]  # O175t (k2): Abstand der Sicherung zur Kette vor dem Tausch
        daten = self.ok(self.wiederherstellen())
        angaben = json.loads(datei.with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual(daten, {"datei": db_sicherung["datei"], "alt": a, "zeit": angaben["zeit"],
                                 "nach_sicherung": {"zeilen": ende - stand, "von": stand + 1, "bis": ende}})
        self.assertEqual(zustand(), erwartet, "alle Tabellen außer nachweis_kopf zeilengleich mit der Sicherung")
        self.assertFalse(self.zeile_da(), "die Zeile nach der Sicherung fehlt")
        eintrag = self.letzter(einspielen.WIEDERHERSTELLEN_NACHWEIS)
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"]), ("DECIDED", "mensch:gruender"))
        self.assertEqual((eintrag["daten"]["datei"], eintrag["daten"]["alt"], eintrag["daten"]["zeit"]), (db_sicherung["datei"], a, angaben["zeit"]))
        self.assertEqual(eintrag["daten"]["migrationen_nachher"], angaben["migrationen"])
        self.assertEqual(eintrag["daten"]["migrationen_vorher"], sorted(n for n, _ in kern.MIGRATIONEN))
        pruefung = kern.kette_pruefen()
        self.assertTrue(pruefung["ok"], pruefung)
        self.assertEqual(pruefung["kopf"], eintrag["hash"], "nachweis_kopf steht wieder am Ende der Kette")
        self.assertTrue(datei.is_file(), "die Sicherungsdatei bleibt liegen")
        self.assertEqual(einspielen._sha256(datei), angaben["sha256"])

    def test_rs04_nachweisdatei_wird_nicht_gekuerzt(self):
        self.rueckweg_bereit()
        vorher = kern.nachweis_pfad().read_bytes()
        self.ok(self.wiederherstellen())
        nachher = kern.nachweis_pfad().read_bytes()
        self.assertTrue(nachher.startswith(vorher), "nachweis.jsonl wird nur fortgeschrieben")
        self.assertEqual(json.loads(nachher[len(vorher):].decode("utf-8"))["art"], einspielen.WIEDERHERSTELLEN_NACHWEIS)

    def test_rs04_cli_wiederherstellen_und_hilfe(self):
        self.rueckweg_bereit()
        ausgabe = io.StringIO()
        with self.launchd(Launchd(False)), self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(["sicherung", "wiederherstellen", "--mensch", "gruender"])
        self.assertEqual(code, 0, ausgabe.getvalue())
        self.assertIsNotNone(self.letzter(einspielen.WIEDERHERSTELLEN_NACHWEIS))
        unter = next(a for a in cli._parser()._actions if isinstance(a, argparse._SubParsersAction))
        hilfe = next(c.help for c in unter._choices_actions if c.dest == "sicherung")
        self.assertIn("nur der Gründer im eigenen Terminal", hilfe)
        aktion = next(a for a in unter.choices["sicherung"]._actions if a.dest == "aktion")
        self.assertEqual(list(aktion.choices), ["wiederherstellen", "umzug"])
        self.assertNotIn("sicherung.wiederherstellen", cli.OHNE_MENSCH)
        self.assertNotIn("sicherung.wiederherstellen", cli.LESEND)


# --- k2: Probe -------------------------------------------------------------------

class Probe(Grundlage):
    def test_rs04_probe_einspielen_rueckweg_alter_code_laeuft(self):
        """A eingespielt, B eingespielt (B „migriert“: kern.MIGRATIONEN um 999_rs04_probe erweitert, solange der Rest von B läuft), Code-Rückweg auf A, dann
        wiederherstellen am Terminal: HEAD == A, Spalte und Vermerk weg, Schema und migrationen wie vor B; der alte Code öffnet die DB ohne Schritt."""
        start = self.kopf()
        a = self.erzeugen(ERZEUGEN.format("A"))
        b = self.erzeugen(ERZEUGEN.format("B"))
        subprocess.run(["git", "checkout", "-q", start], cwd=self.home / "geruest", check=True)
        with self.launchd(Launchd(False)):
            self.ok(self.einspielen(a))
        self.assertEqual(self.kopf(), a)
        vor_b = schema_und_migrationen()

        def probe_schritt(db, neu):
            if "rs04_probe" not in {z[1] for z in db.execute("PRAGMA table_info(zaehler)")}:
                db.execute("ALTER TABLE zaehler ADD COLUMN rs04_probe TEXT NOT NULL DEFAULT ''")
                neu.add(("zaehler", "rs04_probe"))

        migration = mock.patch.object(kern, "MIGRATIONEN", (*kern.MIGRATIONEN, (PROBE_SCHRITT, probe_schritt)))
        gesehen = {}

        def pruefen_mit_neuem_code():
            """Wie `_pruefen_als_prozess`: der erste Prozess mit dem Code von B, er migriert. Die Sicherung ist schon geschrieben."""
            gesehen["sicherung"] = einspielen.db_sicherungen_lesen()[0][1]
            migration.start()
            with kern.lesen():
                pass
            return self.pruefung

        try:
            with self.launchd(Launchd(False)), mock.patch.object(einspielen, "_pruefen_als_prozess", side_effect=pruefen_mit_neuem_code):
                b_daten = self.ok(self.einspielen(b))
        finally:
            migration.stop()
        self.assertEqual((gesehen["sicherung"]["alt"], gesehen["sicherung"]["ziel"]), (a, b))
        self.assertNotIn(PROBE_SCHRITT, gesehen["sicherung"]["migrationen"], "die Sicherung entsteht vor der Migration")
        self.assertIn("rs04_probe", spalten("zaehler"), "B hat migriert")
        self.assertIn(PROBE_SCHRITT, zustand()["migrationen"])
        with self.launchd(Launchd(False)):
            rueckweg = self.ok(self.einspielen(a))  # Code-Rückweg, alter Code
        self.assertEqual((rueckweg["zustimmung"]["art"], self.kopf()), ("rueckweg", a))
        self.assertEqual(rueckweg["db_sicherung"]["alt"], b, "auch der Rückweg legt eine Sicherung an")
        self.assertIn(b_daten["db_sicherung"]["datei"], ablage(), "die Sicherung des Rückwegs verdrängt die passende nicht")
        daten = self.ok(self.wiederherstellen())
        self.assertEqual((daten["datei"], daten["alt"], self.kopf()), (b_daten["db_sicherung"]["datei"], a, a))
        self.assertNotIn("rs04_probe", spalten("zaehler"))
        self.assertNotIn(PROBE_SCHRITT, zustand()["migrationen"])
        self.assertEqual(schema_und_migrationen(), vor_b, "Schema und migrationen wie vor dem Einspielen von B")
        gelaufen = []

        def aufzeichnen(name, schritt):
            def lauf(db, neu):
                gelaufen.append(name)
                schritt(db, neu)
            return lauf

        with mock.patch.object(kern, "MIGRATIONEN", tuple((n, aufzeichnen(n, s)) for n, s in kern.MIGRATIONEN)):  # der alte Code
            with kern.lesen() as db:
                db.execute("SELECT COUNT(*) FROM zaehler").fetchone()
                db.execute("SELECT COUNT(*) FROM eintraege").fetchone()
        self.assertEqual(gelaufen, [], "kern.verbinden führt keinen Schritt aus")
        self.assertTrue(kern.kette_pruefen()["ok"])


# --- k3, k6: Negativtests ----------------------------------------------------------

class Negativ(Grundlage):
    def test_rs04_ohne_sicherung_verweigert_db_unveraendert(self):
        with self.subTest(fall="a: keine Sicherung"):
            self.assertEqual(ablage(), [])
            vorher = zustand()
            antwort = self.nein(self.wiederherstellen(), "sicherung_fehlt")
            self.assertEqual(antwort["daten"]["kopf"], self.kopf())
            self.unveraendert(vorher)
        with self.subTest(fall="b: nur Sicherungen mit anderem alt"):
            einspielen._db_sichern("1" * 40, "2" * 40)
            einspielen._db_sichern("3" * 40, "4" * 40)
            vorher = zustand()
            self.nein(self.wiederherstellen(), "sicherung_fehlt")
            self.unveraendert(vorher)
        with self.subTest(fall="c: ohne Code-Rückweg, HEAD noch auf B"):
            a, b = self.neuer_stand("B")
            with self.launchd(Launchd(False)):
                self.ok(self.einspielen(b))
            self.nach_der_sicherung_schreiben()
            self.assertEqual(self.kopf(), b)
            vorher = zustand()
            antwort = self.nein(self.wiederherstellen(), "sicherung_fehlt")
            self.assertEqual(antwort["daten"]["kopf"], b)
            self.unveraendert(vorher)
            self.assertTrue(self.zeile_da())
        self.assertEqual([e for e in self.kette() if e["art"] == einspielen.WIEDERHERSTELLEN_NACHWEIS], [])

    def test_rs04_bei_laufendem_takt_verweigert(self):
        self.rueckweg_bereit()
        self.nach_der_sicherung_schreiben()
        for fall, dienst in (("Dienst geladen", Launchd(True, [111])), ("Takt-Prozess lebt", Launchd(False, [222]))):
            with self.subTest(fall=fall):
                vorher = zustand()
                self.nein(self.wiederherstellen(dienst=dienst), "takt_laeuft")
                self.unveraendert(vorher)
                self.assertEqual([a for a in dienst.aufrufe if a[0] != "print"], [], "nichts angehalten, nichts gestartet")
        self.assertTrue(self.zeile_da())
        self.assertEqual([e for e in self.kette() if e["art"] == einspielen.WIEDERHERSTELLEN_NACHWEIS], [])

    def test_rs04_lauf_oder_sitzung_verweigert(self):
        self.rueckweg_bereit()
        self.nach_der_sicherung_schreiben()
        for grund, ziel, wert in (("lauf_aktiv", "aktive_laeufe", [{"run": "L-9"}]), ("update_offene_sitzung", "offene_sitzungen", [{"sitzung": "S"}])):
            with self.subTest(grund=grund):
                vorher = zustand()
                with mock.patch.object(launcher, ziel, return_value=wert):
                    self.nein(self.wiederherstellen(), grund)
                self.unveraendert(vorher)
        self.assertTrue(self.zeile_da())

    def test_rs04_veraenderte_sicherung_verweigert(self):
        _, _, db_sicherung = self.rueckweg_bereit()
        self.nach_der_sicherung_schreiben()
        datei = kern.laufzeit() / einspielen.DB_SICHERUNGEN / db_sicherung["datei"]
        kopie = sqlite3.connect(str(datei))
        try:
            kopie.execute("INSERT INTO zaehler (name, wert) VALUES ('RS04-UNTERGESCHOBEN', 1)")
            kopie.commit()
        finally:
            kopie.close()
        vorher = zustand()
        antwort = self.nein(self.wiederherstellen(), "sicherung_veraendert")
        self.assertEqual(antwort["daten"]["datei"], db_sicherung["datei"])
        self.unveraendert(vorher)
        self.assertTrue(self.zeile_da())
        self.assertFalse(self.zeile_da("RS04-UNTERGESCHOBEN"))


# --- O175r (k1, k3 a): Kopf im atomaren Tausch -----------------------------------------

class O175rKopfImTausch(Grundlage):
    """Der Kopf steht schon in der getauschten Arbeitskopie am Ende der Kette, die Sicherungsdatei bleibt byte-gleich. Am Stand O175 setzte erst die
    Transaktion des Nachweises den Kopf; scheiterte sie, stand der alte Kopf in der DB, und der nächste Nachweis glich alles seit der Sicherung als REVERTED aus."""

    def bereit(self):
        """Rückweg bereit, danach zwei Zeilen in der Kette (nach der Sicherung). Liefert (Sicherungsdatei, ihre Bytes, die zwei Zeilen)."""
        _, _, db_sicherung = self.rueckweg_bereit()
        self.nach_der_sicherung_schreiben()
        nach = [kern.nachweis("test.o175r.nach_der_sicherung", {"i": i}) for i in range(2)]
        datei = kern.laufzeit() / einspielen.DB_SICHERUNGEN / db_sicherung["datei"]
        return datei, datei.read_bytes(), nach

    def reverted(self):
        return [e for e in self.kette() if e["ergebnis"] == "REVERTED"]

    def test_s175r_k3a_nachweis_scheitert_keine_zeile_reverted(self):
        """(a) `sqlite3.OperationalError` nach `_db_zurueckspielen`, in der Transaktion mit dem Nachweis: keine Zeile REVERTED, die Zeilen nach der Sicherung
        bleiben wirksam, der nächste Nachweis geht durch."""
        datei, bytes_vorher, nach = self.bereit()
        echt = kern.nachweis

        def nachweis(art, daten=None, ergebnis="DECIDED", *argumente, **benannt):
            if art == einspielen.WIEDERHERSTELLEN_NACHWEIS and ergebnis == "DECIDED":
                raise sqlite3.OperationalError("disk I/O error")
            return echt(art, daten, ergebnis, *argumente, **benannt)

        self.assertTrue(self.zeile_da())
        with mock.patch.object(kern, "nachweis", nachweis), contextlib.redirect_stderr(io.StringIO()):
            self.nein(self.wiederherstellen(), "interner_fehler:OperationalError")
        self.assertFalse(self.zeile_da(), "die DB ist zurückgespielt")
        self.assertEqual(self.reverted(), [])
        neu = kern.nachweis("test.o175r.danach")
        self.assertEqual(neu["ergebnis"], "DECIDED")
        self.assertEqual(self.reverted(), [], "auch der nächste Nachweis gleicht nichts aus")
        wirksam = kern.wirksame_nachweise()
        for zeile in nach:
            self.assertIn(zeile, wirksam)
        self.assertTrue(kern.kette_pruefen()["ok"])
        self.assertEqual(datei.read_bytes(), bytes_vorher)

    def test_s175r_k1_kopf_in_der_arbeitskopie_sicherung_byte_gleich(self):
        """`_db_zurueckspielen` bekommt eine Arbeitskopie, deren `nachweis_kopf` schon auf der letzten Zeile steht; die Sicherungsdatei bleibt byte-gleich
        (Prüfsumme), die Arbeitskopie fällt danach."""
        datei, bytes_vorher, nach = self.bereit()
        summe = einspielen._sha256(datei)
        echt, gesehen = einspielen._db_zurueckspielen, {}

        def zurueckspielen(quelle):
            db = sqlite3.connect(f"{quelle.resolve().as_uri()}?mode=ro", uri=True)
            try:
                gesehen["kopf"] = tuple(db.execute("SELECT seq, hash FROM nachweis_kopf WHERE id = 1").fetchone())
            finally:
                db.close()
            gesehen["quelle"] = quelle
            gesehen["letzte"] = (kern._letzter_eintrag()["seq"], kern._letzter_eintrag()["hash"])
            return echt(quelle)

        with mock.patch.object(einspielen, "_db_zurueckspielen", side_effect=zurueckspielen):
            self.ok(self.wiederherstellen())
        self.assertNotEqual(gesehen["quelle"], datei, "nie die Sicherungsdatei selbst")
        self.assertEqual(gesehen["kopf"], gesehen["letzte"], "der Kopf ist Teil des Tauschs")
        self.assertEqual(gesehen["letzte"], (nach[-1]["seq"], nach[-1]["hash"]))
        self.assertEqual(einspielen._sha256(datei), summe)
        self.assertEqual(datei.read_bytes(), bytes_vorher)
        self.assertFalse(gesehen["quelle"].exists(), "die Arbeitskopie fällt")
        self.assertFalse([n for n in ablage() if n.endswith(einspielen.ARBEITSKOPIE_ENDUNG)])
        self.assertEqual(self.reverted(), [])
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s175r_k1_negativ_arbeitskopie_weicht_ab(self):
        """Weicht die Arbeitskopie von der Prüfsumme ab, `sicherung_veraendert`; die DB bleibt unverändert, keine Arbeitskopie bleibt liegen."""
        datei, bytes_vorher, _ = self.bereit()
        echt = einspielen._sha256
        vorher = zustand()
        with mock.patch.object(einspielen, "_sha256",
                               side_effect=lambda p: "0" * 64 if str(p).endswith(einspielen.ARBEITSKOPIE_ENDUNG) else echt(p)):
            self.nein(self.wiederherstellen(), "sicherung_veraendert")
        self.unveraendert(vorher)
        self.assertTrue(self.zeile_da())
        self.assertFalse([n for n in ablage() if n.endswith(einspielen.ARBEITSKOPIE_ENDUNG)])
        self.assertEqual(datei.read_bytes(), bytes_vorher)


# --- O175t (k2): Wiederherstellen nennt den Abstand zur Kette --------------------------------------------------------

class O175tAbstand(Grundlage):
    """Antwort und Nachweis von `sicherung wiederherstellen` nennen in `nach_sicherung` {zeilen, von, bis} die Kettenzeilen nach dem Sicherungsstand
    (`nachweis_kopf` der Sicherung gegen das Ende der Kette vor dem Tausch). Am alten Stand fehlte das Feld, darum ist jeder Test hier dort rot."""

    def test_s175t_k2_zeilen_nach_der_sicherung_in_antwort_und_nachweis(self):
        _, _, db_sicherung = self.rueckweg_bereit()
        nach = [kern.nachweis("test.o175t.nach_der_sicherung", {"i": i}) for i in range(2)]
        datei = kern.laufzeit() / einspielen.DB_SICHERUNGEN / db_sicherung["datei"]
        bytes_vorher, stand = datei.read_bytes(), sicherungskopf(datei)
        daten = self.ok(self.wiederherstellen())
        eintrag = self.letzter(einspielen.WIEDERHERSTELLEN_NACHWEIS)
        erwartet = {"zeilen": nach[-1]["seq"] - stand, "von": stand + 1, "bis": nach[-1]["seq"]}
        self.assertEqual(daten["nach_sicherung"], erwartet)
        self.assertGreaterEqual(erwartet["zeilen"], 2, "mindestens die zwei Zeilen nach der Sicherung")
        self.assertEqual(eintrag["daten"]["nach_sicherung"], erwartet, "auch im Nachweis")
        self.assertEqual(erwartet["bis"], eintrag["seq"] - 1, "Kettenende vor dem Tausch, ohne den Nachweis der Wiederherstellung")
        self.assertEqual(len([e for e in self.kette() if erwartet["von"] <= e["seq"] <= erwartet["bis"]]), erwartet["zeilen"])
        self.assertEqual(datei.read_bytes(), bytes_vorher, "die Sicherung wird nur gelesen")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s175t_k2_null_ohne_zeilen_nach_der_sicherung(self):
        """Sicherung am Ende der Kette (ohne Zeile danach): {zeilen 0, von 0, bis 0}, in Antwort und Nachweis."""
        einspielen._db_sichern(self.kopf(), "f" * 40)  # schreibt keinen Nachweis, `alt` == HEAD des Gerüsts
        datei = einspielen.db_sicherungen_lesen()[0][0].with_suffix(".sqlite")
        self.assertEqual(sicherungskopf(datei), kern._letzter_eintrag()["seq"])
        daten = self.ok(self.wiederherstellen())
        null = {"zeilen": 0, "von": 0, "bis": 0}
        self.assertEqual(daten["nach_sicherung"], null)
        self.assertEqual(self.letzter(einspielen.WIEDERHERSTELLEN_NACHWEIS)["daten"]["nach_sicherung"], null)

    def test_s175t_k2_cli_nennt_den_abstand(self):
        self.rueckweg_bereit()
        ausgabe = io.StringIO()
        with self.launchd(Launchd(False)), self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(["sicherung", "wiederherstellen", "--mensch", "gruender"])
        self.assertEqual(code, 0, ausgabe.getvalue())
        self.assertIn("nach_sicherung", ausgabe.getvalue())
        abstand = self.letzter(einspielen.WIEDERHERSTELLEN_NACHWEIS)["daten"]["nach_sicherung"]
        self.assertGreater(abstand["zeilen"], 0)
        self.assertIn(str(abstand["bis"]), ausgabe.getvalue())

    def test_s175t_k2_negativ_weigerung_ohne_abstand(self):
        """Gegenprobe: Eine Weigerung (`sicherung_fehlt`) liest die Sicherung nicht und nennt keinen Abstand."""
        with mock.patch.object(einspielen, "_abstand_zur_kette") as abstand:
            antwort = self.nein(self.wiederherstellen(), "sicherung_fehlt")
        abstand.assert_not_called()
        self.assertNotIn("nach_sicherung", antwort["daten"])


# --- k4: Rechte -------------------------------------------------------------------

class Rechte(Grundlage):
    def test_rs04_nur_gruender_terminal(self):
        self.rueckweg_bereit()
        self.nach_der_sicherung_schreiben()
        vorher = zustand()
        with self.launchd(Launchd(False)):
            with self.als(None):
                self.assertEqual(self.nein(einspielen.sicherung_wiederherstellen_mensch("sparring"), "nur_gruender_terminal")["daten"]["weg"], "nur_gruender")
            for art in ("dauerauftrag", "vollmacht", "chat"):
                with self.subTest(art=art), self.als(None), mock.patch.object(kern, "architekt_auftrag", return_value={"art": art, "id": "DA-1"}):
                    antwort = self.nein(einspielen.sicherung_wiederherstellen_mensch("gruender"), "nur_gruender_terminal")
                    self.assertEqual((antwort["daten"]["weg"], antwort["daten"]["handlung"]), ("architektenweg", "sicherung.wiederherstellen"))
            for agent in ("a1-po", "stabs-agent", "unternehmensarchitekt"):
                with self.subTest(agent=agent), self.als(agent):
                    self.assertEqual(self.nein(einspielen.sicherung_wiederherstellen_mensch("gruender"), "nur_gruender_terminal")["daten"]["weg"], "agent")
            # wie test_einspielen.Architekt: die Bindung selbst, auch wenn ein Weg das Tor `mensch_pruefen` passierte (Stab-Sitzung, Lauf, Agent)
            for variable, weg in (("COASE_SITZUNG", "sitzung"), ("COASE_RUN", "kein_terminal"), ("COASE_AGENT", "agent")):
                with self.subTest(variable=variable), self.als(None), mock.patch.dict(os.environ, {variable: "x-1"}), \
                        mock.patch.object(kern, "mensch_pruefen", return_value="mensch:gruender"):
                    self.assertEqual(self.nein(einspielen.sicherung_wiederherstellen_mensch("gruender"), "nur_gruender_terminal")["daten"]["weg"], weg)
            with self.als(None), mock.patch.object(kern, "terminal_fehlt", return_value=True):
                self.assertEqual(self.nein(einspielen.sicherung_wiederherstellen_mensch("gruender"), "nur_gruender_terminal")["daten"]["weg"], "kein_terminal")
        self.unveraendert(vorher)
        self.assertTrue(self.zeile_da())
        self.assertEqual([e for e in self.kette() if e["art"] == einspielen.WIEDERHERSTELLEN_NACHWEIS], [])

    def test_rs04_registriert_nur_gruender(self):
        self.assertIn("einspielen:sicherung_wiederherstellen_mensch", handlung_weg.AUFRUFSTELLEN)
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["einspielen:sicherung_wiederherstellen_mensch"])
        self.assertIsNone(handlung_weg.zeile_fuer("sicherung.wiederherstellen"), "keine Zeile in E-16, also auch kein Vollmacht-Block")
        self.assertIn("sicherung.wiederherstellen", handlung_weg.CLI_NUR_GRUENDER)
        self.assertNotIn("sicherung.wiederherstellen", werkzeugschritt.HANDLUNGEN)
        self.assertEqual(einspielen.WIEDERHERSTELLEN_HANDLUNG, "sicherung.wiederherstellen")


class StabSitzung(test_stab_sitzung.SitzungTest):
    def test_rs04_nur_gruender_terminal_stab_sitzung(self):
        with mock.patch.object(einspielen, "dienst_geladen", return_value=False), mock.patch.object(einspielen, "prozesse", return_value=[]):
            for agent in test_stab_sitzung.AGENTEN:
                with self.subTest(agent=agent):
                    sid = self._sitzung(agent)
                    vorher = zustand()
                    with self.drin(agent, sid):
                        antwort = einspielen.sicherung_wiederherstellen_mensch("gruender")
                    self.nein(antwort, "nur_gruender_terminal")
                    self.assertEqual(antwort["daten"]["weg"], "sitzung")
                    self.assertEqual(zustand(), vorher)


# --- k5: Ablage -------------------------------------------------------------------

class Ablage(test_sicherung.SicherungTest):
    """Auf dem Gerüst von test_sicherung ohne die Plist des Takts: Deren absoluter Pfad in der Konfiguration verweigerte `sichern` (`scan_treffer`)."""

    def test_rs04_ablage_nicht_im_archiv_und_hoechstens_drei(self):
        self.assertIn("db_sicherungen", sicherung.LAUFZEIT_OHNE)
        alte = [str(i) * 40 for i in range(1, 5)]
        namen = {}
        for alt in alte:
            namen[alt] = einspielen._db_sichern(alt, "f" * 40)["datei"]
        erwartet = sorted(f"{Path(namen[a]).stem}{e}" for a in alte[1:] for e in (".json", ".sqlite"))
        self.assertEqual(ablage(), erwartet, "nach vier Sicherungen mit verschiedenem alt genau die jüngsten drei")
        fuenf = "5" * 40
        einspielen._db_sichern(fuenf, "f" * 40)
        with kern.transaktion() as db:  # die zweite Sicherung mit demselben alt hat anderen Inhalt
            db.execute("INSERT INTO zaehler (name, wert) VALUES ('RS04-ZWISCHEN', 1)")
        juengere = einspielen._db_sichern(fuenf, "f" * 40)
        erwartet = sorted(f"{Path(n).stem}{e}" for n in (namen[alte[2]], namen[alte[3]], juengere["datei"]) for e in (".json", ".sqlite"))
        self.assertEqual(ablage(), erwartet, "je alt nur die jüngste, davon die jüngsten drei; ältere mit anderem alt bleiben")
        angaben = [a for _, a in einspielen.db_sicherungen_lesen() if a["alt"] == fuenf]
        self.assertEqual([a["sha256"] for a in angaben], [juengere["sha256"]], "von zwei Sicherungen mit demselben alt bleibt die jüngere")
        self.assertEqual([a["alt"] for _, a in einspielen.db_sicherungen_lesen()], [fuenf, alte[3], alte[2]])
        archiv = self.ok(sicherung.sichern())["id"]
        self.assertEqual([n for n in self.archiv_namen(archiv) if "db_sicherungen" in n], [], "nicht im Archiv")
