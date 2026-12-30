"""S-1784: Der Takt arbeitet den Hauptzweig ein, ohne git in der Schreibtransaktion; lange Schreibtransaktionen werden protokolliert."""
import json
import sqlite3
import subprocess
import tempfile
import time
import types
from unittest import mock

from test_einarbeiten import EinarbeitenTest

import integration
import kern
import prueflauf
import takt


class Sperre(EinarbeitenTest):
    def vorbereitet(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.main_weiter({"weiter.txt": "weiter\n"})
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        return story, ordner, self.kopf(ordner), arbeit

    def beobachtet(self, langsam=0.0, stoeren=None):
        """Patcht `subprocess.run`: merkt git-Aufrufe in offener Schreibtransaktion und prüft bei jedem git, ob ein zweiter Schreiber durchkommt."""
        echt = subprocess.run
        self.in_transaktion, self.gesperrt, self.aufrufe = [], [], 0

        def lauf(args, *a, **kw):
            if not (args and args[0] == "git"):
                return echt(args, *a, **kw)
            self.aufrufe += 1
            if kern._SCHREIBEND:
                self.in_transaktion.append(args[1:8])
            zweiter = sqlite3.connect(kern.db_pfad(), timeout=0, isolation_level=None)
            try:
                zweiter.execute("BEGIN IMMEDIATE")
                zweiter.execute("ROLLBACK")
            except sqlite3.OperationalError:
                self.gesperrt.append(args[1:8])
            finally:
                zweiter.close()
            time.sleep(langsam)
            ergebnis = echt(args, *a, **kw)
            if stoeren:
                stoeren(args)
            return ergebnis

        return mock.patch.object(subprocess, "run", lauf)

    def ohne_git_in_transaktion(self):
        self.assertGreater(self.aufrufe, 0)
        self.assertEqual((self.in_transaktion, self.gesperrt), ([], []))

    # --- k1 -------------------------------------------------------------------

    def test_nach_dem_bericht_laeuft_kein_git_in_der_transaktion(self):
        story, ordner, alt, arbeit = self.vorbereitet()
        with self.beobachtet(langsam=0.01):
            daten = self.ok(takt._einarbeiten(arbeit))
        self.assertEqual(daten["status"], "eingearbeitet")
        self.ohne_git_in_transaktion()
        self.assertEqual(self.git(ordner, "rev-parse", "HEAD^"), alt)

    def test_vor_dem_bericht_laeuft_kein_git_in_der_transaktion(self):
        story, ordner, alt, arbeit = self.vorbereitet()
        with kern.transaktion() as db:  # wie eine Story vor dem fertigen Bericht
            db.execute("UPDATE eintraege SET bericht_fertig = 0 WHERE id = ?", (story,))
        zeile = self.eintrag(story)
        arbeit = {**arbeit, "zustand": takt._zustand(zeile)}
        with self.beobachtet(langsam=0.01):
            daten = self.ok(takt._einarbeiten(arbeit))
        self.assertEqual(daten["status"], "eingearbeitet")
        self.ohne_git_in_transaktion()
        self.assertTrue(self.letzter("integration.einarbeiten")["daten"]["vor_bericht"])

    def test_gegenfall_git_in_der_transaktion_wird_gemerkt(self):
        """Läuft git wieder in der Transaktion, schlägt die Beobachtung an, mit der die Tests oben prüfen."""
        story, ordner, alt, arbeit = self.vorbereitet()
        befunde = integration.objekte_vorab([a["produkt"] for a in integration.veraltet(prueflauf.koepfe(story))], "takt")
        eintrag = self.eintrag(story)
        with self.beobachtet():
            with kern.transaktion() as db:
                integration.einarbeiten(db, eintrag, [], befunde)
        self.assertTrue(self.in_transaktion)
        self.assertTrue(self.gesperrt)
        with self.assertRaises(AssertionError):
            self.ohne_git_in_transaktion()

    # --- k2 -------------------------------------------------------------------

    def nach_dem_merge(self, danach):
        echt = integration._zusammenfuehren

        def mergen(*args):
            echt(*args)
            danach()
        return mock.patch.object(integration, "_zusammenfuehren", side_effect=mergen)

    def unveraendert(self, ordner, alt, story):
        self.assertEqual((self.kopf(ordner), self.zeilen(story)), (alt, []))
        self.assertEqual(self.git(ordner, "status", "--porcelain"), "")
        self.assertIsNone(self.letzter("integration.einarbeiten"))
        self.assertIsNone(self.letzter("prueflauf.zurueckgeben"))

    def test_geaenderte_story_nimmt_den_merge_zurueck(self):
        story, ordner, alt, arbeit = self.vorbereitet()

        def aendern():
            with kern.transaktion() as db:
                db.execute("UPDATE eintraege SET geaendert = ? WHERE id = ?", ("2099-01-01T00:00:00+00:00", story))
        with self.nach_dem_merge(aendern):
            antwort = takt._einarbeiten(arbeit)
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "story_geaendert"))
        self.unveraendert(ordner, alt, story)

    def test_weiterer_hauptzweig_nimmt_den_merge_zurueck(self):
        story, ordner, alt, arbeit = self.vorbereitet()
        with self.nach_dem_merge(lambda: self.main_weiter({"noch.txt": "noch\n"})):
            antwort = takt._einarbeiten(arbeit)
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "story_geaendert"))
        self.unveraendert(ordner, alt, story)

    def test_keine_rueckgabe_auf_altem_stand(self):
        """Ein Konflikt ergäbe eine Rückgabe. Bewegt sich der Hauptzweig nach dem Vorlauf, wird sie nicht gebucht."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "Story\n"})
        self.main_weiter({"a.txt": "Haupt\n"})
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        alt, echt, einmal = self.kopf(ordner), integration.einarbeiten, []

        def rechnen(db, *args, **kw):
            ergebnis = echt(db, *args, **kw)
            if not einmal:
                einmal.append(True)
                self.main_weiter({"noch.txt": "noch\n"})
            return ergebnis
        with mock.patch.object(integration, "einarbeiten", side_effect=rechnen):
            antwort = takt._einarbeiten(arbeit)
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "story_geaendert"))
        self.unveraendert(ordner, alt, story)

    def test_gescheiterter_merge_bucht_keine_rueckgabe_auf_altem_stand(self):
        story, ordner, alt, arbeit = self.vorbereitet()

        def scheitern(*args):
            self.main_weiter({"noch.txt": "noch\n"})
            raise kern.Verweigert("einarbeiten_fehlgeschlagen", produkt="x")
        with mock.patch.object(integration, "_zusammenfuehren", side_effect=scheitern):
            antwort = takt._einarbeiten(arbeit)
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "story_geaendert"))
        self.unveraendert(ordner, alt, story)

    def test_gegenfall_unveraenderter_stand_bucht_die_rueckgabe(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "Story\n"})
        self.main_weiter({"a.txt": "Haupt\n"})
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)
        with self.beobachtet():
            daten = self.ok(takt._einarbeiten(arbeit))
        self.assertEqual(daten["status"], "zurueck")
        self.ohne_git_in_transaktion()
        self.assertEqual(self.eintrag(story)["status"], "zurueck")

    # --- k4: die Prüfung der Git-Konfiguration nie aus dem Vorrat (FR-613) -----

    def ausserhalb_temp(self):
        """Wie im Betrieb liegt die Firma nicht im Temp-Ordner: Der Vorrat zählt ihre Dateien nicht schon deshalb mit dem Inhalt."""
        ersatz = types.SimpleNamespace(gettempdir=lambda: "/nirgends", TemporaryDirectory=tempfile.TemporaryDirectory)
        return mock.patch.object(integration, "tempfile", ersatz)

    def unsicher_machen(self):
        pfad = self.repo / ".git" / "config"
        davor = pfad.read_bytes()
        self.addCleanup(pfad.write_bytes, davor)
        pfad.write_bytes(davor + b'[filter "x"]\n\tclean = false\n')
        return lambda: pfad.write_bytes(davor)

    def konflikt(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "Story\n"})
        self.main_weiter({"a.txt": "Haupt\n"})
        return story, ordner, self.kopf(ordner), next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)

    def test_unsichere_konfiguration_im_vorlauf_wird_beim_naechsten_aufruf_verweigert(self):
        story, ordner, alt, arbeit = self.vorbereitet()
        danach, zurueck = [], []

        def stoeren(args):
            if args[1:3] == ["config", "--file"] or getattr(integration._VORRAT, "aktiv", None) is None:
                return
            if zurueck:
                danach.append(args[1:8])
            else:
                zurueck.append(self.unsicher_machen())
        with self.ausserhalb_temp(), self.beobachtet(stoeren=stoeren):
            antwort = takt._einarbeiten(arbeit)
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "git_konfiguration_unsicher"))
        self.assertEqual(danach, [])
        zurueck[0]()
        self.unveraendert(ordner, alt, story)

    def test_unsichere_konfiguration_zwischen_vorlauf_und_buchung_bucht_nichts(self):
        story, ordner, alt, arbeit = self.konflikt()
        echt, zurueck = integration.einarbeiten, []

        def rechnen(*args, **kw):
            ergebnis = echt(*args, **kw)
            if not zurueck:
                zurueck.append(self.unsicher_machen())
            return ergebnis
        with self.ausserhalb_temp(), self.beobachtet(), mock.patch.object(integration, "einarbeiten", side_effect=rechnen):
            antwort = takt._einarbeiten(arbeit)
        self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "git_konfiguration_unsicher"))
        self.ohne_git_in_transaktion()
        zurueck[0]()
        self.unveraendert(ordner, alt, story)

    def test_gegenfall_unveraenderte_konfiguration_bucht_ausserhalb_des_temp_ordners(self):
        story, ordner, alt, arbeit = self.konflikt()
        with self.ausserhalb_temp(), self.beobachtet():
            daten = self.ok(takt._einarbeiten(arbeit))
        self.assertEqual(daten["status"], "zurueck")
        self.ohne_git_in_transaktion()

    # --- k3 -------------------------------------------------------------------

    def protokoll(self):
        pfad = kern.laufzeit() / kern.LANGE_TRANSAKTIONEN
        return [json.loads(z) for z in pfad.read_text(encoding="utf-8").splitlines()] if pfad.exists() else []

    def dauert(self, sekunden):
        """Die Uhr der Schreibsperre in `kern`: Die Transaktion scheint `sekunden` zu dauern."""
        return mock.patch.object(kern, "_sperruhr", side_effect=(100.0, 100.0 + sekunden))

    def test_lange_transaktion_wird_protokolliert(self):
        with self.dauert(11):
            with kern.transaktion() as db:
                db.execute("SELECT 'geheim-4711'")
        (zeile,) = self.protokoll()
        self.assertEqual(sorted(zeile), ["aufruf", "dauer_s", "zeit"])
        self.assertEqual(zeile["dauer_s"], 11.0)
        self.assertIn("test_takt_einarbeiten_sperre.test_lange_transaktion_wird_protokolliert", zeile["aufruf"])
        self.assertNotIn("geheim-4711", json.dumps(zeile))

    def test_zurueckgerollte_lange_transaktion_wird_protokolliert_ohne_den_fehlertext(self):
        with self.dauert(12), self.assertRaises(RuntimeError):
            with kern.transaktion():
                raise RuntimeError("geheim-4712")
        (zeile,) = self.protokoll()
        self.assertEqual(zeile["dauer_s"], 12.0)
        self.assertNotIn("geheim-4712", json.dumps(zeile))

    def test_bis_zehn_sekunden_kein_eintrag(self):
        with self.dauert(10):
            with kern.transaktion():
                pass
        self.assertEqual(self.protokoll(), [])

    # --- k3: die Schreibsperren außerhalb von `transaktion` (BF-757) -----------

    def uhr(self, *zeiten):
        return mock.patch.object(kern, "_sperruhr", side_effect=zeiten)

    def frei_beim_protokollieren(self):
        """Merkt je Aufruf des Protokolls, ob ein zweiter Schreiber durchkommt."""
        frei, merken = [], kern._lange_transaktion_merken

        def beobachtet(dauer):
            zweiter = sqlite3.connect(kern.db_pfad(), timeout=0, isolation_level=None)
            try:
                zweiter.execute("BEGIN IMMEDIATE")
                zweiter.execute("ROLLBACK")
                frei.append(True)
            except sqlite3.OperationalError:
                frei.append(False)
            finally:
                zweiter.close()
            merken(dauer)
        # `new` statt `side_effect`: ohne Rahmen aus `mock` zwischen Aufrufstelle und Protokoll
        return frei, mock.patch.object(kern, "_lange_transaktion_merken", new=beobachtet)

    def zurueckgerollt_mit_nachweis(self):
        with self.assertRaises(RuntimeError):
            with kern.transaktion() as db:
                kern.nachweis("test.s1784", {"x": "geheim-4713"}, db=db)
                raise RuntimeError("geheim-4714")

    def ausgleich(self, dauer):
        """Eine kurze Transaktion wird zurückgerollt; der Ausgleich danach scheint `dauer` Sekunden zu halten."""
        with kern.im_kontext(kern.plattform_kontext("takt")):
            frei, beobachtet = self.frei_beim_protokollieren()
            with self.uhr(100.0, 101.0, 200.0, 200.0 + dauer), beobachtet:
                self.zurueckgerollt_mit_nachweis()
        return frei

    def test_langer_ausgleich_wird_protokolliert(self):
        frei = self.ausgleich(11)
        (zeile,) = self.protokoll()
        self.assertEqual((sorted(zeile), zeile["dauer_s"]), (["aufruf", "dauer_s", "zeit"], 11.0))
        self.assertIn("kern._ausgleich_nachholen", zeile["aufruf"])
        self.assertNotIn("geheim", json.dumps(zeile))
        self.assertEqual(frei, [True, True])

    def test_gegenfall_ausgleich_bis_zehn_sekunden_kein_eintrag(self):
        self.ausgleich(10)
        self.assertEqual(self.protokoll(), [])

    def test_zurueckgenommener_langer_ausgleich_wird_protokolliert(self):
        echt = kern._luecke_ausgleichen

        def nur_im_ausgleich(db, ab=None):
            if ab is not None:  # `nachweis` gleicht vorab ohne `ab` aus und läuft echt
                raise RuntimeError("geheim-4715")
            return echt(db, ab)
        with mock.patch.object(kern, "_luecke_ausgleichen", new=nur_im_ausgleich):
            frei = self.ausgleich(12)
        (zeile,) = self.protokoll()
        self.assertEqual(zeile["dauer_s"], 12.0)
        self.assertNotIn("geheim", json.dumps(zeile))
        self.assertEqual(frei, [True, True])

    def umstellen(self, dauer, fehler=None):
        """`verbinden` mit ausstehender Umstellung; die Umstellung selbst ist ersetzt und die Uhr scheint `dauer` Sekunden zu laufen."""
        frei, beobachtet = self.frei_beim_protokollieren()
        with mock.patch.object(kern, "_herkunft_pruefen"), mock.patch.object(kern, "_migrationen_offen", return_value=True), \
                mock.patch.object(kern, "_migrieren", side_effect=fehler), self.uhr(100.0, 100.0 + dauer), beobachtet:
            kern.verbinden().close()
        return frei

    def test_lange_umstellung_wird_protokolliert(self):
        frei = self.umstellen(11)
        (zeile,) = self.protokoll()
        self.assertEqual(zeile["dauer_s"], 11.0)
        self.assertIn("kern.verbinden", zeile["aufruf"])
        self.assertEqual(frei, [True])

    def test_zurueckgenommene_lange_umstellung_wird_protokolliert(self):
        with self.assertRaises(RuntimeError):
            self.umstellen(12, RuntimeError("geheim-4716"))
        (zeile,) = self.protokoll()
        self.assertEqual(zeile["dauer_s"], 12.0)
        self.assertNotIn("geheim", json.dumps(zeile))

    def test_gegenfall_umstellung_bis_zehn_sekunden_kein_eintrag(self):
        self.umstellen(10)
        self.assertEqual(self.protokoll(), [])

    def test_lange_lueckenpruefung_wird_protokolliert(self):
        with self.uhr(100.0, 111.0):
            self.assertIs(kern._luecke_offen(), False)
        (zeile,) = self.protokoll()
        self.assertEqual(zeile["dauer_s"], 11.0)
        self.assertIn("kern._luecke_offen", zeile["aufruf"])

    def test_gegenfall_lueckenpruefung_bis_zehn_sekunden_kein_eintrag(self):
        with self.uhr(100.0, 110.0):
            self.assertIs(kern._luecke_offen(), False)
        self.assertEqual(self.protokoll(), [])

    def test_protokollieren_haelt_die_sperre_nicht(self):
        frei, echt = [], kern.laufzeit

        def beim_schreiben():
            zweiter = sqlite3.connect(kern.db_pfad(), timeout=0, isolation_level=None)
            try:
                zweiter.execute("BEGIN IMMEDIATE")
                zweiter.execute("ROLLBACK")
                frei.append(True)
            finally:
                zweiter.close()
            return echt()
        merken = kern._lange_transaktion_merken

        def beobachtet(dauer):
            with mock.patch.object(kern, "laufzeit", side_effect=echt):
                beim_schreiben()
                merken(dauer)
        with mock.patch.object(kern, "_lange_transaktion_merken", side_effect=beobachtet):
            with kern.transaktion():
                pass
        self.assertEqual(frei, [True])
