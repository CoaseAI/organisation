"""0.16.6, OPL-51, Teil A: Zielkette Ziel → Feature → Story (Richtung Gruender 16.11.: „Dann prüft die Plattform, hat alles eine Heimat …“).

Geprüft: Schema 16 mit `kriterium_traeger`, `kriterium_zurueckgestellt`, `abdeckung_migration` und `planungen.abdeckung`, der Übergang beim Einspielen (E-4,
Nachweis `kern.abdeckung_migriert`), das Verb `backlog.kriterium_traegt` mit allen Weigerungen, `zielblick.abdeckung` (Befunde 8, 9, 10, 12), die Prüfstellen
in Phase B und C, beim Antrag und bei der Erteilung, der Rückhalt vor Phase C und `./firma planung zurueckstellen` nur für Gruender.
Teil B (E-3, Befunde 5, 6, 13, 14): Zielblick des E-PO am Etappenende mit Marke `zielblick_einheit:`, Arbeit zielblick im Takt mit dem Bericht im Auftrag,
Restlücke nach dem gezählten Lauf an Stab und Gruender, `./firma start` behält die Marke, keine Ampel, Vormerken beim Einspielen.
Teil C (Abschnitt 5, E-1, Befunde 3, 7): Tor der Feature-Abnahme je Träger-Paar mit Muss, Messungen des E-PO am Feature, Altbestand ohne Träger wie bisher,
der Auftrag des Takts nennt Träger und Messungen. Befund 2 prüft test_tore_und_messungen."""
import contextlib
import hashlib
import io
import sqlite3
from unittest import mock

from hilfe import FirmaTest
from test_launcher import LauferTest

import aussen
import backlog
import cli
import freigabe
import kern
import launcher
import planung
import takt
import zielblick

TEXT = dict(was="Was", fuer_wen="Wer", wozu="Wozu", konsequenz="Folge", qualitaet="Hoch")


class Kette(FirmaTest):
    """Gemeinsame Abkürzungen über die echten Verben, bewusst ohne die Träger der Abkürzungen in hilfe.py."""

    def ziel(self, kriterien=None):
        with self.als(None):
            return self.ok(backlog.ziel_anlegen_mensch("gruender", kriterien=kriterien or [{"schluessel": "k1", "messbar": "Umsatz > 0", "pruefart": "zahl"}],
                                                       **TEXT))["id"]

    def feature(self, parent, agent="einheit-a-po", teams=("A1",), kriterien=(("f1", "Story abgenommen", "zahl", ""),)):
        with self.als(agent):
            fid = self.ok(backlog.eintrag_anlegen("feature", parent=parent, etappe="1", teams=list(teams), **TEXT))["id"]
            for schluessel, messbar, pruefart, pruefung in kriterien:
                self.ok(backlog.kriterium_setzen(fid, schluessel, messbar, pruefart, pruefung))
            self.ok(backlog.bereit_setzen(fid))
        return fid

    def story(self, feature, autor="a1-autor-1", po="a1-po", messbar="Datei liegt im Repo"):
        with self.als(autor):
            sid = self.ok(backlog.eintrag_anlegen("story", parent=feature, **TEXT))["id"]
        with self.als(po):
            self.ok(backlog.kriterium_setzen(sid, "s1", messbar, "urteil"))
            self.ok(backlog.bereit_setzen(sid))
        return sid

    def traegt(self, agent, eintrag, schluessel, traeger, **rest):
        with self.als(agent):
            return backlog.kriterium_traegt(eintrag, schluessel, traeger, **rest)

    def lage(self, p):
        with kern.lesen() as db:
            return zielblick.abdeckung(db, p)

    def luecken_einheit(self, p, einheit):
        with kern.lesen() as db:
            return planung._einheit_luecken(db, p, einheit)

    def marke(self, p, ebene, bezug):
        with kern.lesen() as db:
            return planung._marke(db, p, ebene, bezug)

    def bis_teams(self):
        """Ziel Z (k1 Muss), Feature F von A mit Träger f1 → Z:k1, Q nicht betroffen: Planung in Phase C."""
        z = self.ziel()
        p = self.planung_offen(2)
        f = self.feature(z)
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        self.einheiten_fertig(p)
        return z, p, f

    def bis_vorlage(self):
        z, p, f = self.bis_teams()
        s = self.story(f)
        self.ok(self.traegt("a1-po", s, "s1", f"{f}:f1"))
        with self.als("a1-po"):
            self.ok(planung.story_einplanen(s, self.ok(planung.sprint_anlegen(p, 1))["id"]))
        self.teams_fertig(p)
        self.assertEqual(self.planung_von(z)["status"], "vorlage")
        return z, p, f, s

    def antrag(self, p):
        with self.als("stabs-agent"):
            return freigabe.freigabe_anfragen("planung", f"Planung {p}", "Probe", "keines", "ablehnen", "Vorlage", {"planung": p})


class Schema(Kette):
    def test_frische_datenbank_hat_tabellen_und_spalte(self):
        self.assertEqual(kern.USER_VERSION_ALT, 16)
        with kern.lesen() as db:
            self.assertEqual([z["name"] for z in db.execute("PRAGMA table_info(kriterium_traeger)")],
                             ["eintrag", "schluessel", "version", "traeger", "traeger_version", "von", "ts"])
            self.assertEqual([z["name"] for z in db.execute("PRAGMA table_info(kriterium_zurueckgestellt)")], ["planung", "kriterium", "grund", "mensch", "ts"])
            spalte = next(z for z in db.execute("PRAGMA table_info(planungen)") if z["name"] == "abdeckung")
            self.assertEqual(spalte["dflt_value"], "'pflicht'")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM abdeckung_migration").fetchone()[0], 0, "frisch: kein Übergang")
        z = self.ziel()
        p = self.planung_offen()
        with kern.lesen() as db:
            self.assertEqual(zielblick.modus(db, p), "pflicht")
        self.assertIsNone(kern.abdeckung_migriert_nachweisen())

    def alt_machen(self):
        """Die Datenbank sieht aus wie Schema 15 (0.16.7, Teilmessung): ohne Spalte abdeckung, ohne die Tabellen der Zielkette und ohne die von Wochenbudget und
        Planfreigabe unter Dauerauftrag (0.16.6, Teile 2 und 3), mit messlaeufe.auswahl."""
        pfad = kern.db_pfad()
        alt = sqlite3.connect(pfad)
        alt.execute("ALTER TABLE planungen DROP COLUMN abdeckung")
        for tabelle in ("abdeckung_migration", "kriterium_zurueckgestellt", "kriterium_traeger", "wochenbudgets", "wochenbudget_meldungen",
                        "dauerauftrag_planfreigabe", "planfreigaben_dauerauftrag"):
            alt.execute(f"DROP TABLE {tabelle}")
        self.assertIn("auswahl", [z[1] for z in alt.execute("PRAGMA table_info(messlaeufe)")])
        alt.execute("PRAGMA user_version=15")
        alt.commit()
        alt.close()

    def test_uebergang_aus_schema_15(self):
        """E-4: einheiten → pflicht, die Marke der Einheit mit Lücke fällt; teams, vorlage, beantragt → hinweis; freigegeben, abgeschlossen → alt; impuls bleibt
        pflicht. Den Nachweis schreibt der erste Takt einmal (Befund 18)."""
        z = self.ziel()
        p = self.planung_offen()
        f = self.feature(z)  # kein Träger: A hat die Lücke
        with self.als("einheit-q-po"):
            self.ok(planung.nicht_betroffen(p, z, "kein Beitrag"))
            self.ok(planung.einheit_fertig(p))
        ts = kern.jetzt_iso()
        with kern.transaktion() as db:  # A meldete unter 0.16.7 fertig; die übrigen Status nur als Zeilen
            db.execute("INSERT INTO planung_fertig VALUES (?, 'einheit', 'A', 'einheit-a-po', ?)", (p, ts))
            for nummer, status in enumerate(("teams", "vorlage", "beantragt", "freigegeben", "abgeschlossen", "impuls"), start=50):
                db.execute("INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES (?, ?, 2, 'mensch:gruender', ?, ?)",
                           (f"PL-{nummer}", status, ts, ts))
        self.alt_machen()
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 16)
            tabellen = {z["name"] for z in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            modi = {z["id"]: z["abdeckung"] for z in db.execute("SELECT id, abdeckung FROM planungen")}
            marken = sorted(z["bezug"] for z in db.execute("SELECT bezug FROM planung_fertig WHERE planung = ?", (p,)))
            zeilen = {z["planung"]: (z["status"], z["abdeckung"], z["marken"], z["nachweis"]) for z in db.execute("SELECT * FROM abdeckung_migration")}
        # 0.16.6, Teile 2 und 3: Die Tabellen von Wochenbudget und Planfreigabe unter Dauerauftrag entstehen beim selben Sprung
        self.assertLessEqual({"wochenbudgets", "wochenbudget_meldungen", "dauerauftrag_planfreigabe", "planfreigaben_dauerauftrag"}, tabellen)
        self.assertEqual(modi, {p: "pflicht", "PL-50": "hinweis", "PL-51": "hinweis", "PL-52": "hinweis", "PL-53": "alt", "PL-54": "alt", "PL-55": "pflicht"})
        self.assertEqual(marken, ["Q"], "Die Marke der Einheit mit Lücke fällt, die ohne Lücke bleibt")
        self.assertEqual(zeilen[p], ("einheiten", "pflicht", '["A"]', 0))
        self.assertIsNone(self.letzter("kern.abdeckung_migriert"), "Die Migration schreibt keinen Nachweis")
        self.assertIn(f"zielkriterium_ohne_traeger:{z}:k1", self.luecken_einheit(p, "A"))
        # Der Takt schreibt den Nachweis einmal, am Anfang des Durchgangs.
        with mock.patch.object(kern, "abdeckung_migriert_nachweisen", wraps=kern.abdeckung_migriert_nachweisen) as beobachtet:
            takt.einmal()
        self.assertEqual(beobachtet.call_count, 1)
        eintrag = self.letzter("kern.abdeckung_migriert")
        self.assertEqual(eintrag["agent"], "takt")
        self.assertEqual(eintrag["daten"]["planungen"][0], {"planung": p, "status": "einheiten", "abdeckung": "pflicht", "marken_geloescht": ["A"]})
        self.assertEqual(len(eintrag["daten"]["planungen"]), 7)
        anzahl = len(self.kette())
        with kern.im_kontext(kern.plattform_kontext("takt")):
            self.assertIsNone(kern.abdeckung_migriert_nachweisen())
        self.assertEqual(len(self.kette()), anzahl, "nur einmal")
        # Setzt ein alter Prozess die Version zurück, läuft der Übergang nicht noch einmal: Die Spalte ist da.
        with kern.transaktion() as db:
            db.execute("INSERT INTO planung_fertig VALUES (?, 'einheit', 'A', 'einheit-a-po', ?)", (p, ts))
            db.execute("UPDATE planungen SET status = 'vorlage' WHERE id = 'PL-55'")
        alt = sqlite3.connect(kern.db_pfad())
        alt.execute("PRAGMA user_version=15")
        alt.commit()
        alt.close()
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 16)
            self.assertTrue(planung._marke(db, p, "einheit", "A"))
            self.assertEqual(zielblick.modus(db, "PL-55"), "pflicht")
        self.assertIsNotNone(f)


class Traegt(Kette):
    def test_erfolg_feature_ziel_epic_und_story_feature(self):
        z = self.ziel()
        with self.als(None):
            epic = self.ok(backlog.epic_anlegen_mensch("gruender", z, kriterien=[{"schluessel": "e1", "messbar": "Epic messbar", "pruefart": "urteil"}], **TEXT))["id"]
        p = self.planung_offen()
        f = self.feature(epic)
        daten = self.ok(self.traegt("einheit-a-po", f, "f1", f"{epic}:e1"))
        self.assertEqual((daten["traeger"], daten["version"], daten["traeger_version"], daten["entfernen"]), (f"{epic}:e1", 1, 1, False))
        self.ok(self.traegt("einheit-a-po", f, "f1", f" {z}:k1 ".strip()))  # das Ziel über dem Epic
        self.assertEqual(self.letzter("backlog.kriterium_traegt")["daten"]["traeger"], f"{z}:k1")
        with self.als("einheit-q-po"):
            self.ok(planung.nicht_betroffen(p, z, "kein Beitrag"))
            self.ok(planung.einheit_fertig(p))
        with self.als("einheit-a-po"):
            self.assertEqual(self.ok(planung.einheit_fertig(p))["status"], "teams")
        s = self.story(f)
        self.ok(self.traegt("a1-po", s, "s1", f"{f}:f1"))
        with kern.lesen() as db:
            zeilen = sorted((z["eintrag"], z["schluessel"], z["traeger"], z["von"]) for z in db.execute("SELECT * FROM kriterium_traeger"))
        self.assertEqual(zeilen, [(f, "f1", f"{epic}:e1", "einheit-a-po"), (f, "f1", f"{z}:k1", "einheit-a-po"), (s, "s1", f"{f}:f1", "a1-po")])

    def test_weigerungen(self):
        z = self.ziel()
        p = self.planung_offen()
        fremd = self.ziel()  # nicht in dieser Planung
        f = self.feature(z)
        with self.als("stabs-agent"):
            self.nein(backlog.kriterium_traegt(z, "k1", f"{z}:k1"), "traeger_nur_feature_oder_story")
        self.nein(self.traegt("einheit-a-po", "F-99", "f1", f"{z}:k1"), "eintrag_unbekannt")
        self.nein(self.traegt("einheit-q-po", f, "f1", f"{z}:k1"), "kriterien_nur_po")
        self.nein(self.traegt("a1-po", f, "f1", f"{z}:k1"), "kriterien_nur_po")
        self.nein(self.traegt("einheit-a-po", f, "f9", f"{z}:k1"), "kriterium_unbekannt")
        for falsch in (z, f"{z}:", "Ziel:k1", f"{z} :k1", "", 7):
            self.nein(self.traegt("einheit-a-po", f, "f1", falsch), "traeger_ungueltig")
        self.nein(self.traegt("einheit-a-po", f, "f1", f"{z}:k9"), "traeger_unbekannt")
        self.nein(self.traegt("einheit-a-po", f, "f1", f"{fremd}:k1"), "traeger_nicht_in_kette")
        self.nein(self.traegt("einheit-a-po", f, "f1", f"{f}:f1"), "traeger_nicht_in_kette")
        self.nein(self.traegt("einheit-a-po", f, "f1", f"{z}:k1", entfernen="ja"), "entfernen_ungueltig")
        self.nein(self.traegt("einheit-a-po", f, "f1", f"{z}:k1", entfernen=True), "traeger_fehlt")
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        self.einheiten_fertig(p)
        s = self.story(f)
        self.nein(self.traegt("q1-po", s, "s1", f"{f}:f1"), "kriterien_nur_po")
        self.nein(self.traegt("a1-po", s, "s1", f"{z}:k1"), "traeger_nicht_in_kette")  # Story → Ziel
        self.ok(self.traegt("a1-po", s, "s1", f"{f}:f1"))
        with self.als("a1-po"):
            self.ok(planung.story_einplanen(s, self.ok(planung.sprint_anlegen(p, 1))["id"]))
        self.teams_fertig(p)
        self.assertEqual(self.planung_von(z)["status"], "vorlage")
        self.nein(self.traegt("a1-po", s, "s1", f"{f}:f1", entfernen=True), "planung_eingefroren")
        self.planung_freigeben(p)
        # F: entfernen gesperrt, hinzufügen geht (es schärft nur)
        antwort = self.nein(self.traegt("a1-po", s, "s1", f"{f}:f1", entfernen=True), "traeger_gesperrt")
        self.assertNotIn("Impuls schnitt", antwort["daten"]["ersatz"], "Prüfung Befund 4: in F geht kein Impuls mehr")
        for teil in ("ein Impuls geht nicht mehr", "`zurueckgeben`", "./firma verwerfen"):
            self.assertIn(teil, antwort["daten"]["ersatz"])
        self.story_durch(s)
        self.nein(self.traegt("a1-po", s, "s1", f"{f}:f1"), "status_falsch")

    def test_hinzufuegen_in_f_geht(self):
        with self.als(None):
            z = self.ok(backlog.ziel_anlegen_mensch("gruender", kriterien=[{"schluessel": "k1", "messbar": "a", "pruefart": "zahl"},
                                                                     {"schluessel": "k2", "messbar": "b", "pruefart": "zahl", "stufe": "soll"}], **TEXT))["id"]
        p = self.planung_offen()
        f = self.feature(z)
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        self.einheiten_fertig(p)
        s = self.story(f)
        self.ok(self.traegt("a1-po", s, "s1", f"{f}:f1"))
        with self.als("a1-po"):
            self.ok(planung.story_einplanen(s, self.ok(planung.sprint_anlegen(p, 1))["id"]))
        self.teams_fertig(p)
        self.planung_freigeben(p)
        self.assertIn(f"soll_ohne_traeger:{z}:k2", self.lage(p)["hinweise"])
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k2"))
        self.assertNotIn(f"soll_ohne_traeger:{z}:k2", self.lage(p)["hinweise"])

    def test_idempotent_ohne_neue_fassung_und_ergebnis_bleibt(self):
        z = self.ziel()
        p = self.planung_offen()
        f = self.feature(z)
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", z, "k1", "nicht_erfuellt", "Messung vor der Planung"))
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        anzahl = len(self.kette())
        daten = self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        self.assertTrue(daten["schon_da"])
        self.assertEqual(len(self.kette()), anzahl, "kein Eintrag ohne Wirkung")
        import ergebnisse
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterien WHERE eintrag IN (?, ?)", (z, f)).fetchone()[0], 2, "keine neue Fassung")
            self.assertEqual(ergebnisse.ergebnisse_aktuell(db, z)["k1"]["status"], "nicht_erfuellt", "das Ergebnis bleibt gültig")
        self.assertEqual(self.planung_von(z)["id"], p)

    def test_marke_faellt_und_entfernen_in_phase_b(self):
        z = self.ziel()
        p = self.planung_offen()
        f = self.feature(z)
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        with self.als("einheit-a-po"):
            self.ok(planung.einheit_fertig(p))
        self.assertTrue(self.marke(p, "einheit", "A"))
        daten = self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1", entfernen=True))
        self.assertTrue(daten["entfernen"])
        self.assertFalse(self.marke(p, "einheit", "A"), "Die Fertig-Marke fällt, der Takt weckt wieder")
        with self.als("einheit-a-po"):
            self.assertEqual(self.nein(planung.einheit_fertig(p), "einheit_nicht_fertig")["daten"]["luecken"], [f"zielkriterium_ohne_traeger:{z}:k1"])

    def test_veraltet_und_auffrischen(self):
        """Befund 9: Eine neue Fassung des tragenden Kriteriums macht die Zeile veraltet (Hinweis); ein neuer Aufruf frischt sie auf."""
        z = self.ziel()
        p = self.planung_offen()
        f = self.feature(z)
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        with self.als("einheit-a-po"):
            self.ok(backlog.kriterium_setzen(f, "f1", "Story abgenommen, alle", "zahl"))
        lage = self.lage(p)
        self.assertIn(f"traeger_veraltet:{f}:f1->{z}:k1", lage["hinweise"])
        self.assertEqual(lage["einheiten"], {}, "veraltet sperrt nicht")
        daten = self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        self.assertEqual((daten["version"], daten.get("aufgefrischt")), (2, True))
        self.assertNotIn(f"traeger_veraltet:{f}:f1->{z}:k1", self.lage(p)["hinweise"])

    def test_ersetzen_loescht_die_zeile(self):
        """Befund 9: Ein Antrag „ersetzen“ an der Story löscht ihre Träger-Zeilen; schärfen nicht."""
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterium_traeger WHERE eintrag = ?", (story,)).fetchone()[0], 1)
        with self.als("a1-po"):
            antrag = self.ok(backlog.kriterium_aendern_beantragen(story, "s1", "Ladezeit unter 2 s", "zahl", "Urteil war nicht messbar"))["id"]
        with self.als("einheit-a-po"):
            kennung = self.ok(backlog.kriterium_zustimmen(antrag))["freigabe"]
        with self.als(None):
            self.ok(freigabe.erteilen(kennung, "gruender"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterium_traeger WHERE eintrag = ?", (story,)).fetchone()[0], 0)
        self.assertIn(f"featurekriterium_ohne_traeger:{feature}:f1", self.lage(self.planung_von(feature)["id"])["sperren"])


class Abdeckung(Kette):
    def test_muss_ohne_traeger_bei_jeder_einheit_mit_feature(self):
        z = self.ziel()
        p = self.planung_offen()
        fa = self.feature(z)
        fq = self.feature(z, "einheit-q-po", ("Q1",))
        lage = self.lage(p)
        self.assertEqual(lage["sperren"], [f"zielkriterium_ohne_traeger:{z}:k1", f"featurekriterium_ohne_traeger:{fa}:f1", f"featurekriterium_ohne_traeger:{fq}:f1"],
                         "Phase B: die Stories fehlen noch, das prüft erst Phase C")
        self.assertEqual(lage["einheiten"], {"A": [f"zielkriterium_ohne_traeger:{z}:k1"], "Q": [f"zielkriterium_ohne_traeger:{z}:k1"]})
        self.assertEqual(sorted(lage["hinweise"]), sorted([f"ohne_bezug:{fa}:f1", f"ohne_bezug:{fq}:f1"]), "ohne Bezug ist nur ein Hinweis")
        self.ok(self.traegt("einheit-q-po", fq, "f1", f"{z}:k1"))  # eine Zuordnung aus Q schließt die Lücke von A
        self.assertNotIn(f"zielkriterium_ohne_traeger:{z}:k1", self.luecken_einheit(p, "A"))
        self.assertEqual(self.lage(p)["einheiten"], {})

    def test_nicht_betroffen_traegt_keine_luecke(self):
        z = self.ziel()
        p = self.planung_offen()
        self.feature(z)
        with self.als("einheit-q-po"):
            self.ok(planung.nicht_betroffen(p, z, "kein Beitrag"))
        self.assertEqual(self.luecken_einheit(p, "Q"), [])
        self.assertEqual(self.luecken_einheit(p, "A"), [f"zielkriterium_ohne_traeger:{z}:k1"])

    def test_stufen_erfuellt_vererbt_und_epic(self):
        """Leere Stufe zählt als Muss, soll und kann sind Hinweise; ein erfülltes Zielkriterium und eines mit vererbter Prüfart (Befund 8) brauchen keinen
        Träger; Epic-Kriterien zählen mit."""
        z = self.ziel([{"schluessel": "k1", "messbar": "ohne Stufe", "pruefart": "zahl"},
                       {"schluessel": "k2", "messbar": "Muss: mit Stufe", "pruefart": "zahl"},
                       {"schluessel": "k3", "messbar": "Soll: weich", "pruefart": "urteil"},
                       {"schluessel": "k4", "messbar": "Kann: optional", "pruefart": "urteil"},
                       {"schluessel": "k5", "messbar": "erfüllt", "pruefart": "zahl"},
                       {"schluessel": "k6", "messbar": "Tests grün", "pruefart": "test", "pruefung": "unittest"}])
        with self.als(None):
            epic = self.ok(backlog.epic_anlegen_mensch("gruender", z, kriterien=[{"schluessel": "e1", "messbar": "Epic", "pruefart": "urteil"}], **TEXT))["id"]
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", z, "k5", "erfuellt", "Messung"))
        p = self.planung_offen()
        self.feature(epic)
        lage = self.lage(p)
        self.assertEqual(lage["einheiten"]["A"], [f"zielkriterium_ohne_traeger:{z}:k1", f"zielkriterium_ohne_traeger:{z}:k2", f"zielkriterium_ohne_traeger:{epic}:e1"])
        self.assertIn(f"soll_ohne_traeger:{z}:k3", lage["hinweise"])
        self.assertIn(f"soll_ohne_traeger:{z}:k4", lage["hinweise"])
        gruende = {m["kriterium"]: m["grund"] for m in lage["matrix"]}
        self.assertEqual((gruende[f"{z}:k5"], gruende[f"{z}:k6"], gruende[f"{z}:k1"]), ("erfuellt", "vererbt", ""))

    def test_verworfenes_feature_traegt_nicht(self):
        z = self.ziel()
        p = self.planung_offen()
        fa = self.feature(z)
        self.feature(z, "einheit-q-po", ("Q1",))
        self.ok(self.traegt("einheit-a-po", fa, "f1", f"{z}:k1"))
        self.assertEqual(self.lage(p)["einheiten"], {})
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", fa, "überholt"))
        self.assertEqual(self.lage(p)["einheiten"], {"Q": [f"zielkriterium_ohne_traeger:{z}:k1"]})

    def test_feature_kriterien_in_phase_c(self):
        z, p, f = self.bis_teams()
        s = self.story(f)
        with self.als("a1-po"):
            self.ok(planung.story_einplanen(s, self.ok(planung.sprint_anlegen(p, 1))["id"]))
        termin = self.sitzung_einig(p)
        with kern.lesen() as db:
            sprint = planung._sprints(db, p, "A1")[0]["id"]
        with self.als("a1-po"):
            self.ok(planung.sprint_schaetzen(sprint, 2.0, termin))
            antwort = self.nein(planung.team_fertig(p), "team_nicht_fertig")
        self.assertEqual(antwort["daten"]["luecken"], [f"featurekriterium_ohne_traeger:{f}:f1"])
        self.assertIn(f"ohne_bezug:{s}:s1", self.lage(p)["hinweise"])
        self.ok(self.traegt("a1-po", s, "s1", f"{f}:f1"))
        with self.als("a1-po"):
            self.assertEqual(self.ok(planung.team_fertig(p))["status"], "vorlage")

    def test_vererbte_feature_kriterien_brauchen_keine_story(self):
        z = self.ziel()
        p = self.planung_offen()
        f = self.feature(z, kriterien=(("f1", "Story abgenommen", "zahl", ""), ("f2", "Tests grün", "test", "unittest")))
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        self.einheiten_fertig(p)
        self.assertEqual(self.lage(p)["teams"], {"A1": [f"featurekriterium_ohne_traeger:{f}:f1"]})

    def test_matrix_zeigt_den_wortlaut_nebeneinander(self):
        """Befund 12: messbar von Z:k, F:k und S:k nebeneinander in Vorlage und Abdeckung."""
        z, p, f, s = self.bis_vorlage()
        with self.als("stabs-agent"):
            vorlage = self.ok(planung.planung_lesen(p))
        zeile = vorlage["abdeckung"]["matrix"][0]
        self.assertEqual((zeile["kriterium"], zeile["messbar"], zeile["grund"]), (f"{z}:k1", "Umsatz > 0", "traeger"))
        traeger = zeile["traeger"][0]
        self.assertEqual((traeger["kriterium"], traeger["messbar"], traeger["einheit"]), (f"{f}:f1", "Story abgenommen", "A"))
        self.assertEqual([(x["kriterium"], x["messbar"]) for x in traeger["stories"]], [(f"{s}:s1", "Datei liegt im Repo")])
        self.assertEqual((vorlage["abdeckung"]["modus"], vorlage["abdeckung"]["sperren"]), ("pflicht", []))
        with kern.lesen() as db:
            auftrag = planung._auftrag_vorlage(db, p)
        self.assertIn("abweichendem Wortlaut", auftrag)


class Pruefstellen(Kette):
    def test_antrag_verweigert_im_modus_pflicht_und_nicht_bei_hinweis(self):
        z, p, f, s = self.bis_vorlage()
        with kern.transaktion() as db:  # Ein Weg abseits der Verben: Die Zeile der Story fehlt.
            db.execute("DELETE FROM kriterium_traeger WHERE eintrag = ?", (s,))
        antwort = self.nein(self.antrag(p), "abdeckung_fehlt")
        self.assertEqual(antwort["daten"]["luecken"], [f"featurekriterium_ohne_traeger:{f}:f1"])
        self.assertIn("escalate.gruender", antwort["daten"]["ersatz"])
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET abdeckung = 'hinweis' WHERE id = ?", (p,))
        self.ok(self.antrag(p))
        with self.als("stabs-agent"):
            self.assertEqual(self.ok(planung.planung_lesen(p))["abdeckung"]["sperren"], [f"featurekriterium_ohne_traeger:{f}:f1"], "hinweis: die Vorlage zeigt sie")

    def test_erteilung_verweigert_mit_rollback_und_ablehnen_setzt_pflicht(self):
        z, p, f, s = self.bis_vorlage()
        antrag = self.ok(self.antrag(p))["id"]
        with kern.transaktion() as db:
            db.execute("DELETE FROM kriterium_traeger WHERE eintrag = ?", (f,))
        with self.als(None):
            antwort = self.nein(freigabe.erteilen(antrag, "gruender"), "abdeckung_fehlt")
        self.assertEqual(antwort["daten"]["luecken"], [f"zielkriterium_ohne_traeger:{z}:k1"])
        self.assertIn("--impuls schnitt", antwort["daten"]["ersatz"])
        self.assertEqual(self.planung_von(z)["status"], "beantragt", "Die Transaktion rollt zurück")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM freigaben WHERE id = ?", (antrag,)).fetchone()["status"], "offen")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET abdeckung = 'hinweis' WHERE id = ?", (p,))
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "Träger fehlt", "schnitt"))
        zeile = self.planung_von(z)
        self.assertEqual((zeile["status"], zeile["abdeckung"]), ("einheiten", "pflicht"), "Nach dem Rückweg wird voll geprüft")

    def test_zurueckstellen_nur_gruender(self):
        z, p, f, s = self.bis_vorlage()
        antrag = self.ok(self.antrag(p))["id"]
        with kern.transaktion() as db:
            db.execute("DELETE FROM kriterium_traeger WHERE eintrag = ?", (f,))
        with self.als(None):
            self.nein(freigabe.erteilen(antrag, "gruender"), "abdeckung_fehlt")
            self.nein(planung.zurueckstellen_mensch("sparring", p, f"{z}:k1", "später"), "nur_gruender")
            self.nein(planung.zurueckstellen_mensch("gruender", p, f"{z}:k1", " "), "pflichtfeld_leer:grund")
            self.nein(planung.zurueckstellen_mensch("gruender", p, f"{z}:k1", "x" * (planung.GO_TEXT_MAX + 1)), "text_zu_lang:grund")
            self.nein(planung.zurueckstellen_mensch("gruender", p, "k1", "später"), "kriterium_ungueltig")
            self.nein(planung.zurueckstellen_mensch("gruender", p, f"{f}:f1", "später"), "kriterium_nicht_in_planung")
            self.nein(planung.zurueckstellen_mensch("gruender", p, f"{z}:k9", "später"), "kriterium_unbekannt")
            self.nein(planung.zurueckstellen_mensch("gruender", "PL-99", f"{z}:k1", "später"), "planung_unbekannt")
        self.nein(planung.zurueckstellen_mensch("gruender", p, f"{z}:k1", "später"), "nur_mensch_im_eigenen_terminal")
        with self.als(None):
            with contextlib.redirect_stdout(io.StringIO()):  # 0.16.6, OPL-51: die Antwort der CLI nicht in die Ausgabe der Suite
                self.assertEqual(cli.main(["planung", "zurueckstellen", p, f"{z}:k1", "--grund", "trägt die Folgeplanung", "--mensch", "gruender"]), 0)
            self.nein(planung.zurueckstellen_mensch("gruender", p, f"{z}:k1", "noch einmal"), "bereits_zurueckgestellt")
        eintrag = self.letzter("planung.zurueckstellen")
        self.assertEqual(eintrag["daten"], {"planung": p, "kriterium": f"{z}:k1", "grund_sha256": hashlib.sha256("trägt die Folgeplanung".encode("utf-8")).hexdigest()})
        self.assertEqual(eintrag["agent"], "mensch:gruender")
        with self.als("stabs-agent"):
            abdeckung = self.ok(planung.planung_lesen(p))["abdeckung"]
        self.assertEqual(abdeckung["zurueckgestellt"][0]["grund"], "trägt die Folgeplanung", "Die Vorlage zeigt den Vermerk")
        self.assertEqual(abdeckung["matrix"][0]["grund"], "zurueckgestellt")
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
            self.nein(planung.zurueckstellen_mensch("gruender", p, f"{z}:k1", "x"), "bereits_zurueckgestellt")
        self.assertEqual(self.planung_von(z)["status"], "freigegeben")

    def test_zurueckstellen_nicht_nach_dem_abschluss(self):
        teile = self.zwei_ziele_abgeschlossen()
        with self.als(None):
            self.nein(planung.zurueckstellen_mensch("gruender", teile["p"], f"{teile['zb']}:k1", "später"), "status_falsch")

    def test_rueckhalt_vor_phase_c(self):
        """E-4, Befund 4: Alle Einheiten sind fertig, aber das tragende Feature ist verworfen. Die Marke der Einheit mit Lücke fällt, der Stab erfährt es."""
        z = self.ziel()
        p = self.planung_offen()
        fa = self.feature(z)
        fq = self.feature(z, "einheit-q-po", ("Q1",))
        self.ok(self.traegt("einheit-a-po", fa, "f1", f"{z}:k1"))
        with self.als("einheit-q-po"):
            self.ok(planung.einheit_fertig(p))  # Q ist gedeckt durch A
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", fa, "überholt"))
        with self.als("einheit-a-po"):
            self.ok(planung.nicht_betroffen(p, z, "Das Feature ist verworfen"))
            self.assertEqual(self.ok(planung.einheit_fertig(p))["status"], "einheiten")
        self.assertFalse(self.marke(p, "einheit", "Q"), "Q plant nach")
        self.assertTrue(self.marke(p, "einheit", "A"))
        with kern.lesen() as db:
            texte = [z["inhalt"] or "" for z in db.execute("SELECT inhalt FROM nachrichten WHERE an = 'stabs-agent' AND vorgang = ?", (p,))]
        self.assertTrue(any(f"zielkriterium_ohne_traeger:{z}:k1" in t for t in texte), texte)
        with kern.lesen() as db:
            arbeit = [a for a in planung.faellige_arbeit(db, kern.modell()) if a[0] == "planung_einheit"]
        self.assertEqual([(a[1], a[2]) for a in arbeit], [("einheit-q-po", f"{p}:Q")])
        self.assertIn(f"zielkriterium_ohne_traeger:{z}:k1", arbeit[0][3])
        self.assertIn("kriterium_traegt", arbeit[0][3])
        self.ok(self.traegt("einheit-q-po", fq, "f1", f"{z}:k1"))
        with self.als("einheit-q-po"):
            self.assertEqual(self.ok(planung.einheit_fertig(p))["status"], "teams")

    def test_hinweis_sperrt_in_phase_b_und_c_nicht(self):
        z = self.ziel()
        p = self.planung_offen()
        self.feature(z)
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET abdeckung = 'hinweis' WHERE id = ?", (p,))
        self.assertEqual(self.luecken_einheit(p, "A"), [])
        with kern.lesen() as db:
            self.assertEqual(zielblick.sperren(db, p), [])
            self.assertEqual(zielblick.abdeckung(db, p)["einheiten"], {"A": [f"zielkriterium_ohne_traeger:{z}:k1"]})

    def test_zuordnen_ist_wirkung_im_takt(self):
        """Ein Lauf des E-PO, der nur zuordnet, ändert den Zustand der Arbeit planung_einheit (MAX_VERSUCHE beginnt nicht von vorn ohne Wirkung)."""
        z = self.ziel()
        p = self.planung_offen()
        f = self.feature(z)

        def zustand():
            with kern.lesen() as db:
                return next(a[4] for a in planung.faellige_arbeit(db, kern.modell()) if a[0] == "planung_einheit" and a[2] == f"{p}:A")
        vorher = zustand()
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        self.assertNotEqual(zustand(), vorher)


def zielblick_marken():
    with kern.lesen() as db:
        return {z["schluessel"]: z["zustand"] for z in db.execute("SELECT schluessel, zustand FROM takt_versuche WHERE schluessel LIKE 'zielblick\\_einheit:%' ESCAPE '\\'")}


class Zielblick(Kette, LauferTest):
    """Teil B: Zielblick des E-PO am Etappenende (E-3, Befunde 5, 6, 13, 14)."""

    def setUp(self):
        super().setUp()
        self.budget()

    def zwei_etappen(self):
        """Ziel z (k1 und k2 Muss), Feature fa in Etappe 1 und fb in Etappe 2 der Einheit A, beide tragen z:k1, je eine Story mit Träger. Planung freigegeben,
        die Story von fa ist abgenommen, fa selbst noch nicht.
        Teil C: Seit dem Tor der Feature-Abnahme hat ein abgenommenes Feature immer einen Messstand. Die Lücke am Etappenende ist deshalb k2 ohne Träger, in
        einer Planung aus dem Altbestand (Modus alt, E-4), die vor 0.16.6 erteilt wurde; so war es bei Z-19."""
        z = self.ziel([{"schluessel": "k1", "messbar": "Umsatz > 0", "pruefart": "zahl"},
                       {"schluessel": "k2", "messbar": "Kunden kommen wieder", "pruefart": "urteil"}])
        p = self.planung_offen(2)
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET abdeckung = 'alt' WHERE id = ?", (p,))
        with self.als("einheit-a-po"):
            fa, fb = (self.ok(backlog.eintrag_anlegen("feature", parent=z, etappe=e, teams=["A1"], **TEXT))["id"] for e in ("1", "2"))
            for f in (fa, fb):
                self.ok(backlog.kriterium_setzen(f, "f1", "Story abgenommen", "zahl"))
                self.ok(backlog.kriterium_traegt(f, "f1", f"{z}:k1"))
                self.ok(backlog.bereit_setzen(f))
        self.einheiten_fertig(p)
        sa, sb = self.story_eingeplant(p, fa, 1), self.story_eingeplant(p, fb, 2)
        self.teams_fertig(p)
        self.planung_freigeben(p)
        self.story_durch(sa)
        return z, p, fa, fb, sb

    def feature_abnehmen(self, feature):
        """Teil C: mit dem Messstand des getragenen Zielkriteriums (`messungen` des E-PO)."""
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(feature, messungen=self.feature_messungen(feature)))

    def bericht(self, p, einheit="A"):
        with kern.lesen() as db:
            return zielblick.bericht(db, p, einheit)

    def zielblick_arbeit(self):
        return [a for a in takt.faellige_arbeit()[0] if a["art"] == "zielblick"]

    def test_etappenende_mit_luecke_merkt_vor_und_weckt_den_e_po(self):
        z, p, fa, fb, sb = self.zwei_etappen()
        self.feature_abnehmen(fa)
        zeile = self.planung_von(z)
        self.assertEqual((zeile["status"], zeile["aktive_etappe"]), ("freigegeben", 2), "Die nächste Etappe beginnt trotzdem sofort")
        self.assertEqual(zielblick_marken(), {f"zielblick_einheit:{p}:1:A": "faellig"})
        self.assertEqual(self.letzter("planung.zielblick")["daten"], {"planung": p, "etappe": 1, "vorgemerkt": ["A"],
                                                                     "einheiten": {"A": {"ziele": 1, "luecken": 1, "hinweise": 0, "traeger": 4}}})
        lage = self.bericht(p)
        self.assertEqual(lage["luecken"], [f"zielkriterium_ohne_traeger:{z}:k2"], "fa hat seinen Messstand aus der Abnahme (Teil C), k2 trägt niemand")
        kriterium = lage["ziele"][0]["kriterien"][0]
        self.assertEqual((lage["ziele"][0]["ziel"], kriterium["kriterium"], kriterium["messbar"]), (z, f"{z}:k1", "Umsatz > 0"))
        self.assertEqual([(t["kriterium"], t["feature_status"], t["stories"], t["stories_erfuellt"]) for t in kriterium["traeger"]],
                         [(f"{fa}:f1", "abgenommen", 1, 1), (f"{fb}:f1", "bereit", 1, 0)], "die Story von fa hat der T-PO mit erfüllt abgenommen")
        self.assertEqual(lage["ziele"][0]["fortschritt"]["abgenommen"], 1)
        arbeit = self.zielblick_arbeit()
        self.assertEqual([(a["agent"], a["gegenstand"], a["lauf_art"], a["zielblick"]) for a in arbeit],
                         [("einheit-a-po", f"zielblick:{p}:E1:A", "zielblick", (p, 1, "A"))])
        auftrag = arbeit[0]["auftrag"]
        for teil in (f"Zielblick zu Planung {p}, am Ende der Etappe 1, Einheit A", f"zielkriterium_ohne_traeger:{z}:k2", "„Umsatz > 0“", "„Kunden kommen wieder“",
                     "„Story abgenommen“", "`kriterium_traegt`", f"bis in die aktive Etappe reicht ({fb})", "`code_senden`", "`korrektur_zu`", "escalate.gruender",
                     "erfahren es Stab und Gruender automatisch"):
            self.assertIn(teil, auftrag)
        self.assertTrue(arbeit[0]["zustand"].startswith(f"{p}/E1|1:"))
        with kern.transaktion() as db:  # Selbst gemeldet erscheint die Marke nicht in der Ampel (OHNE_ANZEIGE).
            db.execute("UPDATE takt_versuche SET gemeldet = 1 WHERE schluessel LIKE 'zielblick\\_einheit:%' ESCAPE '\\'")
        with kern.lesen() as db:
            self.assertEqual([s for s in backlog.gemeldet_aktuell(db) if "zielblick" in s], [])

    def test_gezaehlter_lauf_verbraucht_die_marke_und_meldet_die_restluecke(self):
        """Befund 5: Bleibt nach dem gezählten Lauf eine Lücke, erfahren es Stab und Gruender ohne weiteren Lauf. `./firma start` lässt die Marke stehen."""
        z, p, fa, fb, sb = self.zwei_etappen()
        self.feature_abnehmen(fa)
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertEqual(zielblick_marken(), {f"zielblick_einheit:{p}:1:A": "faellig"}, "start behält die fällige Marke")
        with mock.patch.object(launcher, "lauf", lambda *a, **k: {"status": "REFUSED", "id": None, "grund": "gesperrt", "daten": {}}):
            takt.einmal()
        self.assertEqual(zielblick_marken(), {f"zielblick_einheit:{p}:1:A": "faellig"}, "ein ungezählter Lauf verbraucht sie nicht")
        gestartet = [(g["art"], g["agent"]) for g in self.ok(takt.einmal())["gestartet"]]
        self.assertIn(("zielblick", "einheit-a-po"), gestartet)
        aufruf = [a for a in self.claude.aufrufe() if a["argv"][a["argv"].index("--agent") + 1] == "einheit-a-po"][-1]
        self.assertIn(f"Zielblick zu Planung {p}", aufruf["argv"][1])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT art FROM laeufe WHERE agent = 'einheit-a-po'").fetchone()["art"], "zielblick")
            nachrichten = {z["an"]: z["inhalt"] for z in db.execute("SELECT an, inhalt FROM nachrichten WHERE vorgang = ?", (f"zielblick:{p}:E1:A",))}
        self.assertEqual(zielblick_marken(), {f"zielblick_einheit:{p}:1:A": "geweckt"})
        self.assertEqual(sorted(nachrichten), ["gruender", "stabs-agent"])
        self.assertIn(f"zielkriterium_ohne_traeger:{z}:k2", nachrichten["gruender"])
        rest = self.letzter("planung.zielblick_rest")
        self.assertEqual((rest["agent"], rest["daten"]["luecken"], len(rest["daten"]["nachrichten"])), ("takt", [f"zielkriterium_ohne_traeger:{z}:k2"], 2))
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertEqual(zielblick_marken(), {f"zielblick_einheit:{p}:1:A": "geweckt"}, "start weckt einen verbrauchten nicht neu")
        self.assertEqual(self.zielblick_arbeit(), [])
        self.assertEqual(zielblick.geweckt(p, 1, "A"), [], "nie zweimal")

    def test_ohne_luecke_nur_nachweis_und_geschlossene_luecke_ohne_nachricht(self):
        """E-3: ohne Lücke kein Lauf. Schließt sich die Lücke vor dem Wecken, gibt es keine Arbeit und nach dem Lauf keine Nachricht."""
        z, p, fa, fb, sb = self.zwei_etappen()
        with self.als(None):
            for k in ("k1", "k2"):
                self.ok(backlog.kriterium_ergebnis_mensch("gruender", z, k, "erfuellt", "Messung"))
        self.feature_abnehmen(fa)
        self.assertEqual(zielblick_marken(), {})
        self.assertEqual(self.letzter("planung.zielblick")["daten"]["vorgemerkt"], [])
        self.assertEqual(self.letzter("planung.zielblick")["daten"]["einheiten"]["A"]["luecken"], 0)
        with kern.transaktion() as db:  # Eine fällige Marke, deren Lücke sich geschlossen hat
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, 'faellig', 0, 0)", (zielblick.marke(p, 1, "A"),))
        self.assertEqual(self.zielblick_arbeit(), [])
        anzahl = len(self.kette())
        with kern.im_kontext(kern.plattform_kontext("takt")):
            self.assertEqual(zielblick.geweckt(p, 1, "A"), [])
        self.assertEqual(zielblick_marken(), {zielblick.marke(p, 1, "A"): "geweckt"})
        self.assertEqual(len(self.kette()), anzahl, "keine Nachricht, kein Nachweis")

    def test_nach_der_letzten_etappe_nur_escalate(self):
        z, p, fa, fb, sb = self.zwei_etappen()
        self.feature_abnehmen(fa)
        self.story_durch(sb)
        self.feature_abnehmen(fb)
        self.assertEqual(self.planung_von(z)["status"], "abgeschlossen")
        self.assertEqual(zielblick_marken(), {f"zielblick_einheit:{p}:1:A": "ersetzt", f"zielblick_einheit:{p}:2:A": "faellig"},
                         "Die ungeweckte Marke der Etappe 1 ist ersetzt: kein zweiter Lauf mit demselben Bericht")
        arbeit = self.zielblick_arbeit()
        self.assertEqual([a["zielblick"] for a in arbeit], [(p, 2, "A")])
        auftrag = arbeit[0]["auftrag"]
        self.assertIn("Die Planung ist abgeschlossen", auftrag)
        self.assertIn("escalate.gruender", auftrag)
        self.assertIn("./firma ziel nachplanen", auftrag)
        for teil in ("`code_senden`", "`kriterium_traegt`", "`korrektur_zu`"):
            self.assertNotIn(teil, auftrag)
        self.assertIn(f"zielkriterium_ohne_traeger:{z}:k2", auftrag)

    def test_befund_14_nur_features_am_ende_und_zielkriterium_ohne_traeger(self):
        z, p, fa, fb, sb = self.zwei_etappen()
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", fb, "f1", "nicht_erfuellt", "Zwischenstand"))
        self.feature_abnehmen(fa)
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", fa, "f1", "nicht_erfuellt", "Nachmessung"))
        self.assertEqual(self.bericht(p)["luecken"], [f"traeger_nicht_erfuellt:{fa}:f1->{z}:k1", f"zielkriterium_ohne_traeger:{z}:k2"],
                         "fb in Etappe 2 zählt nicht")
        with kern.transaktion() as db:  # Ein Weg abseits der Verben: Die Träger fehlen.
            db.execute("DELETE FROM kriterium_traeger WHERE eintrag IN (?, ?)", (fa, fb))
        lage = self.bericht(p)
        self.assertEqual(lage["luecken"], [f"zielkriterium_ohne_traeger:{z}:k1", f"zielkriterium_ohne_traeger:{z}:k2"],
                         "auch wenn ein Feature der Einheit am Ende ist")
        self.assertEqual(self.bericht(p, "Q")["luecken"], [], "Q hat kein Feature")

    def test_beim_einspielen_fuer_freigegebene_planungen(self):
        """Befund 13: Der erste Takt nach dem Einspielen merkt für jede freigegebene Planung einen Zielblick mit Etappe 0 vor, auch im Modus alt."""
        z, p, fa, fb, sb = self.zwei_etappen()
        with kern.transaktion() as db:
            db.execute("DELETE FROM kriterium_traeger WHERE eintrag IN (?, ?)", (fa, fb))
        Schema.alt_machen(self)
        with kern.lesen() as db:
            self.assertEqual(zielblick.modus(db, p), "alt")
        with kern.im_kontext(kern.plattform_kontext("takt")):
            self.assertIsNotNone(kern.abdeckung_migriert_nachweisen())
        self.assertEqual(zielblick_marken(), {f"zielblick_einheit:{p}:0:A": "faellig"})
        eintrag = self.letzter("planung.zielblick")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["etappe"], eintrag["daten"]["vorgemerkt"]), ("takt", 0, ["A"]))
        arbeit = self.zielblick_arbeit()
        self.assertEqual([a["gegenstand"] for a in arbeit], [f"zielblick:{p}:E0:A"])
        self.assertIn("beim Einspielen von 0.16.6", arbeit[0]["auftrag"])
        self.assertIn(f"zielkriterium_ohne_traeger:{z}:k1", arbeit[0]["auftrag"])


ERFUELLT = {"status": "erfuellt", "wert": "12", "beleg": "Auswertung B-7"}


class FeatureTor(Kette):
    """Teil C: Tor der Feature-Abnahme (Abschnitt 5, E-1, Befunde 3, 7)."""

    def abnahmebereit(self, f2=False):
        """Ziel z (k1 Muss, zahl), Feature f mit f1 (zahl), das z:k1 trägt, und mit `f2` einem zweiten Kriterium ohne Träger. Die Story ist abgenommen."""
        z = self.ziel_bereit()
        self.planung_offen(2)
        f = self.feature(z, kriterien=(("f1", "Umsatz je Kunde gemessen", "zahl", ""),) + ((("f2", "Text klar", "urteil", ""),) if f2 else ()))
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        self.story_abgenommen(f)
        return z, f

    def abnehmen(self, f, messungen=None):
        with self.als("einheit-a-po"):
            return backlog.abnehmen(f, messungen=messungen)

    def status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (kennung,)).fetchone()["status"]

    def test_ohne_messstand_verweigert(self):
        z, f = self.abnahmebereit()
        daten = self.nein(self.abnehmen(f), "zielkriterium_ohne_messstand")["daten"]
        self.assertEqual((daten["paare"], daten["messen"]), ([f"{f}:f1->{z}:k1"], ["f1"]))
        self.assertIn("`messungen`", daten["ersatz"])
        self.assertEqual(self.status(f), "bereit")

    def test_mit_messung_abgenommen_ergebnis_am_feature(self):
        z, f = self.abnahmebereit()
        daten = self.ok(self.abnehmen(f, {"f1": ERFUELLT}))
        self.assertEqual((daten["status"], list(daten["ergebnisse"])), ("abgenommen", ["f1"]))
        with kern.lesen() as db:
            e = db.execute("SELECT * FROM kriterium_ergebnisse WHERE eintrag = ? AND schluessel = 'f1'", (f,)).fetchone()
        self.assertEqual((e["status"], e["quelle"], e["wert"], e["beleg"], e["produkt"], e["commit_hash"], e["von"]),
                         ("erfuellt", "abnahme", "12", "Auswertung B-7", "", "", "einheit-a-po"))
        self.assertEqual(self.letzter("backlog.abnehmen")["daten"]["ergebnisse"], daten["ergebnisse"])

    def test_messung_nicht_erfuellt_verweigert_mit_nachbestellen(self):
        z, f = self.abnahmebereit()
        daten = self.nein(self.abnehmen(f, {"f1": {"status": "nicht_erfuellt", "wert": "0", "beleg": "B-7"}}), "kriterium_nicht_erfuellt")["daten"]
        self.assertIn("`code_senden`", daten["ersatz"])
        self.assertNotIn("zurueckgeben", daten["ersatz"])
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM kriterium_ergebnisse WHERE eintrag = ?", (f,)).fetchone(), "zurückgerollt")

    def test_befund_7_nicht_erfuelltes_zielkriterium_sperrt(self):
        z, f = self.abnahmebereit()
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", z, "k1", "nicht_erfuellt", "Zwischenmessung"))
        daten = self.nein(self.abnehmen(f, {"f1": ERFUELLT}), "kriterium_nicht_erfuellt")["daten"]
        self.assertEqual(daten["paare"], [f"{f}:f1->{z}:k1"], "auch mit erfüllter Messung am Feature")
        self.assertIn("`code_senden`", daten["ersatz"])
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", z, "k1", "erfuellt", "Nachmessung"))
        self.ok(self.abnehmen(f))  # erfüllt am Zielkriterium ist ein Messstand, ohne Messung am Feature

    def test_ergebnis_am_feature_genuegt(self):
        z, f = self.abnahmebereit()
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", f, "f1", "erfuellt", "Messung von Gruender"))
        self.ok(self.abnehmen(f))
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", f, "f1", "nicht_erfuellt", "Nachmessung"))
        self.assertEqual(self.status(f), "abgenommen")

    def test_altbestand_ohne_traeger_wie_bisher(self):
        """Befund 3: Ohne Träger-Zeile ist keine Messung Pflicht, auch wenn urteil und zahl offen sind."""
        z, f = self.abnahmebereit(f2=True)
        with kern.transaktion() as db:  # Ein Weg abseits der Verben: ein Feature aus der Zeit vor 0.16.6
            db.execute("DELETE FROM kriterium_traeger WHERE eintrag = ?", (f,))
        daten = self.ok(self.abnehmen(f))
        self.assertNotIn("ergebnisse", daten)

    def test_weitere_messungen_erlaubt_fremde_nicht(self):
        z, f = self.abnahmebereit(f2=True)
        self.assertEqual(self.nein(self.abnehmen(f, {"f1": ERFUELLT, "f9": ERFUELLT}), "messung_nicht_offen")["daten"]["schluessel"], ["f9"])
        self.nein(self.abnehmen(f, {"f2": ERFUELLT}), "zielkriterium_ohne_messstand")
        self.nein(self.abnehmen(f, {"f1": {"status": "erfuellt", "beleg": "B-7"}}), "messung_ungueltig")  # zahl ohne Wert
        daten = self.ok(self.abnehmen(f, {"f1": ERFUELLT, "f2": ERFUELLT}))
        self.assertEqual(sorted(daten["ergebnisse"]), ["f1", "f2"])

    def test_misst_aussen_ohne_ergebnis_nennt_gruender(self):
        """Misst Gruender das tragende Kriterium und ist sein Außenschritt abgelehnt, verlangt weder Auftrag noch Weigerung eine Messung des E-PO."""
        z = self.ziel_bereit()
        self.planung_offen(2)
        f = self.feature(z, kriterien=(("f1", "Umsatz gemessen, misst Gruender", "zahl", ""),))
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        self.story_abgenommen(f)
        schritt = self.nein(self.abnehmen(f), "aussenschritt_offen")["daten"]["aussenschritt"]
        with self.als(None):
            self.ok(aussen.ablehnen_mensch("gruender", schritt, "später"))
        daten = self.nein(self.abnehmen(f), "zielkriterium_ohne_messstand")["daten"]
        self.assertEqual((daten["messen"], daten["aussen"]), ([], [f"{f}:f1"]))
        self.assertIn("escalate.gruender", daten["ersatz"])
        self.assertNotIn("`messungen`", daten["ersatz"])
        auftrag = [a for a in takt.faellige_arbeit()[0] if a["art"] == "feature_abnahme"][0]["auftrag"]
        self.assertIn("misst Gruender, nicht du", auftrag)
        self.assertNotIn("`messungen` (", auftrag)
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", f, "f1", "erfuellt", "Messung von Gruender"))
        self.ok(self.abnehmen(f))

    def test_ziel_und_epic_weiter_nur_mensch(self):
        z, f = self.abnahmebereit()
        self.nein(self.abnehmen(z, {"k1": ERFUELLT}), "ziel_nur_mensch")

    def test_auftrag_nennt_traeger_und_messungen(self):
        z, f = self.abnahmebereit()
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["art"] == "feature_abnahme"]
        self.assertEqual([a["gegenstand"] for a in arbeit], [f])
        for teil in (f"{f}:f1 [zahl] „Umsatz je Kunde gemessen“ trägt {z}:k1 „Umsatz > 0“", "`messungen` (f1)", "`code_senden`"):
            self.assertIn(teil, arbeit[0]["auftrag"])
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", z, "k1", "erfuellt", "Messung"))
        auftrag = [a for a in takt.faellige_arbeit()[0] if a["art"] == "feature_abnahme"][0]["auftrag"]
        self.assertIn("Zielkriterium erfüllt", auftrag)
        self.assertNotIn("`messungen` (", auftrag)

    def test_pruefung_3a_vererbte_pruefart_ohne_messstand_gruender_misst(self):
        """Prüfung Befund 3a: Hat das tragende Feature-Kriterium nach dem Zuordnen eine vererbte Prüfart (hier abseits der Verben, wie ein Altbestand), ist das
        kein Messstand für ein Zielkriterium ohne vererbte Prüfart. Messen kann der E-PO es nicht; der Ausweg nennt Gruender, und seine Messung öffnet das Tor."""
        z, f = self.abnahmebereit()
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET pruefart = 'linter', pruefung = 'ruff' WHERE eintrag = ? AND schluessel = 'f1'", (f,))
        daten = self.nein(self.abnehmen(f), "zielkriterium_ohne_messstand")["daten"]
        self.assertEqual((daten["paare"], daten["messen"], daten["unpassend"]), ([f"{f}:f1->{z}:k1"], [], [f"{f}:f1"]))
        for teil in ("escalate.gruender", f"./firma kriterium ergebnis {z} k1"):
            self.assertIn(teil, daten["ersatz"])
        self.assertNotIn("`messungen` für", daten["ersatz"])
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", z, "k1", "erfuellt", "Gruender misst das Zielkriterium"))
        self.ok(self.abnehmen(f))

    def test_pruefung_4_zwischenmessung_nicht_erfuellt_gruender_setzt_offen(self):
        """Prüfung Befund 4: Eine Zwischenmessung am Zielkriterium ist nicht erfüllt, erfüllen kann es erst eine spätere Etappe. Die Weigerung nennt den Weg:
        Gruender setzt die Messung zurück auf offen; dann misst der E-PO das Feature-Kriterium, und die Abnahme geht."""
        z, f = self.abnahmebereit()
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", z, "k1", "nicht_erfuellt", "Zwischenmessung nach Etappe 1"))
        daten = self.nein(self.abnehmen(f, {"f1": ERFUELLT}), "kriterium_nicht_erfuellt")["daten"]
        for teil in (f"./firma kriterium ergebnis {z} k1 --status offen", "escalate.gruender", "spätere Etappe"):
            self.assertIn(teil, daten["ersatz"])
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", z, "k1", "offen", "Erst Etappe 2 kann es erfüllen"))
        self.nein(self.abnehmen(f), "zielkriterium_ohne_messstand")
        self.assertEqual(self.ok(self.abnehmen(f, {"f1": ERFUELLT}))["status"], "abgenommen")


class ZielTor(Kette):
    """Teil C (Befund 11, Gruender 16.11.: „1. ja“): Die Zielabnahme verweigert muss_nicht_erfuellt; der Ausweg `--trotz --grund` gehört nur Gruender."""

    def bereit(self):
        """Ziel z mit k1 (Muss, zahl) und k2 (Soll); Feature und Story abgenommen, das Feature mit Messung."""
        z = self.ziel([{"schluessel": "k1", "messbar": "Umsatz > 0", "pruefart": "zahl"},
                       {"schluessel": "k2", "messbar": "Soll: Kunden loben", "pruefart": "urteil"}])
        f = self.feature_bereit(z)
        self.story_abgenommen(f)
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(f, messungen=self.feature_messungen(f)))
        return z

    def test_offenes_oder_nicht_erfuelltes_muss_verweigert(self):
        z = self.bereit()
        with self.als(None):
            daten = self.nein(backlog.ziel_abnehmen_mensch("gruender", z), "muss_nicht_erfuellt")["daten"]
            self.assertEqual(daten["kriterien"], [{"kriterium": f"{z}:k1", "status": "offen"}], "Soll hält nicht")
            for teil in (f"./firma kriterium ergebnis {z} k1", f"./firma ziel abnehmen {z} --trotz --grund", "--mensch gruender"):
                self.assertIn(teil, daten["ersatz"])
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", z, "k1", "nicht_erfuellt", "Zielmessung"))
            self.assertEqual(self.nein(backlog.ziel_abnehmen_mensch("sparring", z), "muss_nicht_erfuellt")["daten"]["kriterien"],
                             [{"kriterium": f"{z}:k1", "status": "nicht_erfuellt"}])
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", z, "k1", "erfuellt", "Nachmessung"))
            daten = self.ok(backlog.ziel_abnehmen_mensch("sparring", z))
        self.assertEqual(daten, {"id": z, "status": "abgenommen"})
        self.assertEqual(self.letzter("backlog.ziel_abnehmen_mensch")["daten"], {"id": z})

    def test_vererbte_pruefart_haelt_nicht(self):
        z = self.ziel([{"schluessel": "k1", "messbar": "Tests grün", "pruefart": "test", "pruefung": "unittest"},
                       {"schluessel": "k2", "messbar": "Muss: Umsatz > 0", "pruefart": "zahl"}])
        with kern.lesen() as db:
            self.assertEqual(backlog._muss_offen(db, z), [{"kriterium": f"{z}:k2", "status": "offen"}])

    def test_trotz_nur_gruender_mit_grund(self):
        z = self.bereit()
        with self.als(None):
            self.nein(backlog.ziel_abnehmen_mensch("sparring", z, trotz=True, grund="egal"), "nur_gruender")
            self.nein(backlog.ziel_abnehmen_mensch("gruender", z, trotz=True, grund=" "), "pflichtfeld_leer:grund")
            self.nein(backlog.ziel_abnehmen_mensch("gruender", z, trotz=True, grund="x" * (planung.GO_TEXT_MAX + 1)), "text_zu_lang:grund")
            self.nein(backlog.ziel_abnehmen_mensch("gruender", z, trotz="ja", grund="x"), "trotz_ungueltig")
        k = {"agent": "unternehmensarchitekt", "art_akteur": "agent", "fuer": "mensch:gruender", "herkunft": "chat", "beleg": "umgebung", "prozess": "cli",
             "lauf": "", "sitzung": "", "mensch": "", "auftrag": {"art": "chat"}, "architekt_weg": "x"}
        with kern.im_kontext(k):  # Prüfung des Diffs, Befund 6: auch an der CLI vorbei nicht auf dem Weg des Architekten
            self.nein(backlog.ziel_abnehmen_mensch("gruender", z, trotz=True, grund="auf Gruenders Wort im Chat"), "nur_gruender_terminal")
        with self.als(None):
            with contextlib.redirect_stdout(io.StringIO()):  # 0.16.6, OPL-51: die Antwort der CLI nicht in die Ausgabe der Suite
                self.assertEqual(cli.main(["ziel", "abnehmen", z, "--trotz", "--grund", "Umsatz kommt im nächsten Quartal", "--mensch", "gruender"]), 0)
        self.assertEqual(self.status_von(z), "abgenommen")
        eintrag = self.letzter("backlog.ziel_abnehmen_mensch")
        self.assertEqual((eintrag["agent"], eintrag["daten"]),
                         ("mensch:gruender", {"id": z, "trotz": [f"{z}:k1"],
                                          "grund_sha256": hashlib.sha256("Umsatz kommt im nächsten Quartal".encode("utf-8")).hexdigest()}))
        with self.als("stabs-agent"):
            pruefungen = self.ok(backlog.lesen_voll(z))["pruefungen"]
        self.assertEqual([(p["stufe"], p["agent"], p["notiz"]) for p in pruefungen], [(backlog.ZIEL_TROTZ, "mensch:gruender", "Umsatz kommt im nächsten Quartal")])

    def test_trotz_ohne_offenes_muss_verweigert(self):
        """Prüfung des Diffs, Befund 9: Ist jedes Muss erfüllt, verfiele der Grund still; die Abnahme ohne --trotz geht."""
        z = self.bereit()
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", z, "k1", "erfuellt", "Zielmessung"))
            daten = self.nein(backlog.ziel_abnehmen_mensch("gruender", z, trotz=True, grund="sicher ist sicher"), "trotz_ohne_wirkung")["daten"]
            self.assertIn(f"./firma ziel abnehmen {z} --mensch gruender", daten["ersatz"])
            self.assertEqual(self.ok(backlog.ziel_abnehmen_mensch("gruender", z))["status"], "abgenommen")

    def status_von(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (kennung,)).fetchone()["status"]


class Nachpruefung(Kette):
    """Blinde Prüfung des Diffs (0.16.6, OPL-51, Fall Z-19): Befunde 1, 2, 3, 5, 8 mit den Fällen, die dort fehlten."""

    def epic(self, ziel, stufe=""):
        with self.als(None):
            return self.ok(backlog.epic_anlegen_mensch("gruender", ziel, kriterien=[{"schluessel": "e1", "messbar": "Epic: Kunden kommen wieder", "pruefart": "urteil",
                                                                                **({"stufe": stufe} if stufe else {})}], **TEXT))["id"]

    def arbeit(self, art, gegenstand=None):
        with kern.lesen() as db:
            return [a for a in planung.faellige_arbeit(db, kern.modell()) if a[0] == art and (gegenstand is None or a[2] == gegenstand)]

    def stab_texte(self, p):
        with kern.lesen() as db:
            return [z["inhalt"] or "" for z in db.execute("SELECT inhalt FROM nachrichten WHERE an = 'stabs-agent' AND vorgang = ?", (p,))]

    def test_befund_1_epic_ohne_eigenes_feature(self):
        """Ein Muss eines Epics ohne Feature darunter steht bei jeder Einheit mit Feature zum Ziel (sonst hielte der Rückhalt die Planung ohne Weckruf fest),
        im Zielblick und im Auftrag; die Einheit schließt es mit einem Feature unter dem Epic."""
        z = self.ziel()
        epic = self.epic(z)
        p = self.planung_offen()
        f = self.feature(z)
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        luecke = f"zielkriterium_ohne_traeger:{epic}:e1"
        self.assertEqual(self.luecken_einheit(p, "A"), [luecke])
        with self.als("einheit-a-po"):
            self.assertEqual(self.nein(planung.einheit_fertig(p), "einheit_nicht_fertig")["daten"]["luecken"], [luecke])
        with kern.lesen() as db:
            self.assertIn(luecke, zielblick.bericht(db, p, "A")["luecken"])
        with self.als("einheit-q-po"):
            self.ok(planung.nicht_betroffen(p, z, "kein Beitrag"))
            self.ok(planung.einheit_fertig(p))
        arbeit = self.arbeit("planung_einheit")
        self.assertEqual([a[1] for a in arbeit], ["einheit-a-po"], "der Takt weckt den E-PO mit der Lücke")
        self.assertIn(luecke, arbeit[0][3])
        self.assertIn("parent", arbeit[0][3])
        fe = self.feature(epic)
        self.nein(self.traegt("einheit-a-po", f, "f1", f"{epic}:e1"), "traeger_nicht_in_kette")
        self.ok(self.traegt("einheit-a-po", fe, "f1", f"{epic}:e1"))
        with self.als("einheit-a-po"):
            self.assertEqual(self.ok(planung.einheit_fertig(p))["status"], "teams")

    def test_befund_1_rueckhalt_nennt_luecke_ohne_einheit(self):
        """Steht eine Lücke bei keiner Einheit, sagt die Nachricht an den Stab, dass nur Gruender entscheidet (der Takt weckt niemanden)."""
        z = self.ziel()
        p = self.planung_offen()
        lage = {"sperren": ["zielkriterium_ohne_traeger:E-9:e1"], "einheiten": {}}
        with mock.patch.object(zielblick, "abdeckung", return_value=lage), kern.transaktion() as db:
            self.assertTrue(planung._abdeckung_rueckhalt(db, p))
        texte = self.stab_texte(p)
        self.assertTrue(any("plant keine Einheit" in t and "./firma planung zurueckstellen" in t and "E-9:e1" in t for t in texte), texte)
        self.assertIsNotNone(z)

    def test_befund_2_zurueckstellen_in_phase_b_weckt_und_geht_weiter(self):
        """Nach dem Rückhalt (A plant, Q ist fertig) stellt Gruender das Epic-Kriterium zurück: Die Arbeit von A hat einen neuen Zustand und nennt keine Lücke
        mehr; stehen alle Marken, geht die Planung sofort nach Phase C."""
        z = self.ziel()
        p = self.planung_offen()
        f = self.feature(z)
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        with self.als("einheit-a-po"):
            self.ok(planung.einheit_fertig(p))
        epic = self.epic(z)  # Gruender legt das Epic an, nachdem A fertig gemeldet hat
        with self.als("einheit-q-po"):
            self.ok(planung.nicht_betroffen(p, z, "kein Beitrag"))
            self.assertEqual(self.ok(planung.einheit_fertig(p))["status"], "einheiten")
        self.assertFalse(self.marke(p, "einheit", "A"), "Rückhalt: Die Marke von A fällt")
        vorher = self.arbeit("planung_einheit", f"{p}:A")[0]
        self.assertIn(f"zielkriterium_ohne_traeger:{epic}:e1", vorher[3])
        with self.als(None):
            daten = self.ok(planung.zurueckstellen_mensch("gruender", p, f"{epic}:e1", "trägt die Folgeplanung"))
        self.assertEqual(daten["status"], "einheiten")
        nachher = self.arbeit("planung_einheit", f"{p}:A")[0]
        self.assertNotEqual(nachher[4], vorher[4], "der Takt weckt A neu")
        self.assertIn("Es fehlt nichts mehr", nachher[3])
        with kern.transaktion() as db:  # Ein zweiter Fall: Die Marke von A steht (etwa weil A nach dem Weckruf fertig gemeldet hätte)
            db.execute("DELETE FROM kriterium_zurueckgestellt WHERE planung = ?", (p,))
            db.execute("INSERT INTO planung_fertig VALUES (?, 'einheit', 'A', 'einheit-a-po', ?)", (p, kern.jetzt_iso()))
        with self.als(None):
            daten = self.ok(planung.zurueckstellen_mensch("gruender", p, f"{epic}:e1", "trägt die Folgeplanung"))
        self.assertEqual((daten["status"], self.planung_von(z)["status"]), ("teams", "teams"))
        self.assertEqual(self.letzter("planung.zurueckstellen")["daten"]["status"], "teams")

    def test_befund_2_zurueckstellen_in_der_vorlage_weckt_den_stab(self):
        z, p, f, s = self.bis_vorlage()
        with kern.transaktion() as db:
            db.execute("DELETE FROM kriterium_traeger WHERE eintrag = ?", (f,))
        vorher = self.arbeit("planung_vorlage")[0]
        self.assertIn(f"zielkriterium_ohne_traeger:{z}:k1", vorher[3], "Befund 8: der Auftrag nennt die Sperre vor dem Antrag")
        self.nein(self.antrag(p), "abdeckung_fehlt")
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", p, f"{z}:k1", "trägt die Folgeplanung"))
        nachher = self.arbeit("planung_vorlage")[0]
        self.assertNotEqual(nachher[4], vorher[4], "der Takt weckt den Stab neu, auch nach verbrauchten Versuchen")
        self.assertNotIn("abdeckung_fehlt", nachher[3])
        self.ok(self.antrag(p))

    def test_befund_3a_vererbte_pruefart_traegt_kein_urteil(self):
        z = self.ziel([{"schluessel": "k1", "messbar": "Muss: Kunden kommen wieder", "pruefart": "urteil"},
                       {"schluessel": "k2", "messbar": "Code sauber", "pruefart": "linter", "pruefung": "ruff"}])
        p = self.planung_offen(2)
        f = self.feature(z, kriterien=(("f1", "Linter grün", "linter", "ruff"), ("f2", "Kunden bestellen ein zweites Mal", "urteil", "")))
        daten = self.nein(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"), "traeger_pruefart_unpassend")["daten"]
        self.assertEqual((daten["pruefart"], daten["traeger_pruefart"]), ("linter", "urteil"))
        self.assertIn("urteil oder zahl", daten["ersatz"])
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k2"))  # vererbt trägt vererbt
        self.ok(self.traegt("einheit-a-po", f, "f2", f"{z}:k1"))
        self.assertEqual(self.lage(p)["einheiten"], {})
        # Die Prüfart von f2 ändert sich nach dem Zuordnen (neue Fassung in Phase B): Die Zeile trägt nicht mehr, die Lücke steht wieder bei A.
        with self.als("einheit-a-po"):
            self.ok(backlog.kriterium_setzen(f, "f2", "Linter grün", "linter", "ruff"))
        lage = self.lage(p)
        self.assertIn(f"traeger_pruefart_unpassend:{f}:f2->{z}:k1", lage["hinweise"])
        self.assertEqual(lage["einheiten"], {"A": [f"zielkriterium_ohne_traeger:{z}:k1"]})
        with kern.lesen() as db:
            self.assertIn(f"traeger_pruefart_unpassend:{f}:f2->{z}:k1", zielblick.bericht(db, p, "A")["hinweise"])

    def test_befund_3b_soll_traegt_muss_braucht_eine_story(self):
        z = self.ziel([{"schluessel": "k1", "messbar": "Muss: Kunden kommen wieder", "pruefart": "urteil"}])
        p = self.planung_offen(2)
        f = self.feature(z, kriterien=(("f1", "Kunden loben", "urteil", ""),))
        with self.als("einheit-a-po"):
            self.ok(backlog.kriterium_setzen(f, "f1", "Kunden loben", "urteil", stufe="soll"))
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        self.einheiten_fertig(p)
        lage = self.lage(p)
        self.assertEqual(lage["sperren"], [f"featurekriterium_ohne_traeger:{f}:f1"], "ein Soll, das ein Muss trägt, zählt in Phase C wie ein Muss")
        self.assertEqual(lage["teams"], {"A1": [f"featurekriterium_ohne_traeger:{f}:f1"]})

    def test_befund_5_buendel_und_pruefart_im_risiko_des_antrags(self):
        z = self.ziel([{"schluessel": "k1", "messbar": "Umsatz > 0", "pruefart": "zahl"},
                       {"schluessel": "k2", "messbar": "Kunden kommen wieder", "pruefart": "urteil"}])
        p = self.planung_offen(2)
        f = self.feature(z)
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k2"))
        hinweise = self.lage(p)["hinweise"]
        for h in (f"traeger_buendel:{f}:f1", f"traeger_pruefart_abweichend:{f}:f1->{z}:k2"):
            self.assertIn(h, hinweise)
        self.assertNotIn(f"traeger_pruefart_abweichend:{f}:f1->{z}:k1", hinweise)
        self.einheiten_fertig(p)
        s = self.story(f)
        self.ok(self.traegt("a1-po", s, "s1", f"{f}:f1"))
        with self.als("a1-po"):
            self.ok(planung.story_einplanen(s, self.ok(planung.sprint_anlegen(p, 1))["id"]))
        self.teams_fertig(p)
        antrag = self.ok(self.antrag(p))["id"]
        with kern.lesen() as db:
            risiko = db.execute("SELECT risiko FROM freigaben WHERE id = ?", (antrag,)).fetchone()["risiko"]
        self.assertTrue(risiko.startswith("keines\n\nZielkette (von der Plattform angehängt"), risiko)
        for h in (f"traeger_buendel:{f}:f1", f"traeger_pruefart_abweichend:{f}:f1->{z}:k2"):
            self.assertIn(h, risiko)

    def test_befund_5_ohne_hinweis_bleibt_risiko_unveraendert(self):
        z, p, f, s = self.bis_vorlage()
        antrag = self.ok(self.antrag(p))["id"]
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT risiko FROM freigaben WHERE id = ?", (antrag,)).fetchone()["risiko"], "keines")
