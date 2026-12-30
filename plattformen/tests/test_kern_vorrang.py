"""S-1714 (D-8044): Vorrang der Hauptzweig-Halterin bei Platzvergabe, Sperre `main_schwer` und Kern-Budget. Je Regel ein Test, je Gegenfall ein Test."""

import sqlite3
import threading
import time
import unittest
from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest

import kern
import kernbudget
import messlauf
import takt

KOPF, ALT = "a" * 40, "b" * 40
FRUEH, SPAET = "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:10+00:00"


class Aufbau(FirmaTest):
    """`self.halterin` hält den Hauptzweig von organisation; S-999 ist eine andere Story. Pflicht-Suite ist `p`, der Kopf des Arbeitsbaums KOPF."""

    def setUp(self):
        super().setUp()
        self.halterin = self.story_bereit()
        with kern.lesen() as db:
            self.runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (self.halterin,)).fetchone()["runde"]
        for ziel, name, wert in ((messlauf, "_messpruefungen", lambda *a, **k: {"organisation": ["p"]}),
                                 (messlauf.prueflauf, "koepfe", lambda story: [{"produkt": "organisation", "commit": KOPF}])):
            patch = mock.patch.object(ziel, name, wert)
            patch.start()
            self.addCleanup(patch.stop)

    def reservieren(self, sekunden=3600, runde=None):
        bis = (kern.jetzt() + timedelta(seconds=sekunden)).isoformat(timespec="seconds")
        with kern.transaktion() as db:
            db.execute("INSERT OR REPLACE INTO merge_reservierungen (produkt, story, runde, bis, ts) VALUES ('organisation', ?, ?, ?, ?)",
                       (self.halterin, runde or self.runde, bis, kern.jetzt_iso()))

    def lauf(self, kennung, story=None, pruefung="p", commit=KOPF, auswahl="", vergleich="", angefordert=FRUEH):
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, auswahl, vergleich, befund, rechner) "
                       "VALUES (?, 'organisation', ?, ?, 'O1', ?, ?, 'angefordert', 'takt', ?, ?, ?, '', 'firmen-mac')",
                       (kennung, story or self.halterin, self.runde, commit, pruefung, angefordert, auswahl, vergleich))
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM messlaeufe WHERE id = ?", (kennung,)).fetchone())

    def auswahl(self, anzahl=9):
        with kern.lesen() as db:
            return [z["id"] for z in messlauf.naechste(db, anzahl)]


class Platzvergabe(Aufbau):
    def test_halterin_kommt_vor_aelteren_anforderungen(self):
        self.lauf("ML-1", story="S-999")
        self.lauf("ML-2", angefordert=SPAET)
        self.reservieren()
        self.assertEqual(self.auswahl(), ["ML-2", "ML-1"])
        self.assertEqual(self.auswahl(1), ["ML-2"])

    def test_partnerlaeufe_der_halterin_kommen_mit(self):
        self.lauf("ML-1", story="S-999")
        for nr, partner in enumerate(("org-linux", "org-linux-voll"), 2):
            self.lauf(f"ML-{nr}", pruefung=partner, angefordert=SPAET)
        self.reservieren()
        with mock.patch.object(messlauf, "kopplung", lambda: ("org-linux", "org-linux-voll")):
            self.assertEqual(self.auswahl(), ["ML-2", "ML-3", "ML-1"])

    def test_merge_commit_der_schlussmessung_ist_der_kopf(self):
        self.lauf("ML-1", story="S-999")
        self.lauf("ML-2", commit=ALT, angefordert=SPAET)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET bericht_fertig = 1 WHERE id = ?", (self.halterin,))
            db.execute("INSERT OR REPLACE INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, 'organisation', ?, 'R-1', ?)",
                       (self.halterin, self.runde, ALT, FRUEH))
        self.reservieren()
        self.assertEqual(self.auswahl(), ["ML-2", "ML-1"])

    def test_auch_bei_fernvergabe_vor_dem_aelteren_lauf(self):
        kern.konfiguration_setzen(messlauf_fernvergabe=True)
        self.lauf("ML-1", story="S-999")
        self.lauf("ML-2", angefordert=SPAET)
        self.reservieren()
        with mock.patch.object(messlauf, "_fern_plaetze", lambda db, m: (1, False)), mock.patch.object(messlauf, "fern_faehig", lambda *a: True):
            self.assertEqual(self.auswahl(0), ["ML-2"])

    def test_die_anderen_behalten_die_alte_reihenfolge(self):
        for kennung in ("ML-1", "ML-2"):
            self.lauf(kennung, story="S-999")
        self.lauf("ML-3", angefordert=SPAET)
        self.lauf("ML-4", story="S-998")
        self.reservieren()
        self.assertEqual(self.auswahl(), ["ML-3", "ML-1", "ML-2", "ML-4"])


class Gegenfaelle(Aufbau):
    """k2: ohne Vorrang bleibt die Reihenfolge der Anforderung."""

    def ohne_vorrang(self, **lauf):
        self.lauf("ML-1", story="S-999")
        self.lauf("ML-2", angefordert=SPAET, **lauf)
        self.assertEqual(self.auswahl(), ["ML-1", "ML-2"])

    def test_keine_reservierung(self):
        self.ohne_vorrang()

    def test_abgelaufene_reservierung(self):
        self.reservieren(sekunden=-60)
        self.ohne_vorrang()

    def test_reservierung_einer_frueheren_runde(self):
        self.reservieren(runde=self.runde + 1)
        self.ohne_vorrang()

    def test_teilmessung(self):
        self.reservieren()
        self.ohne_vorrang(auswahl='["plattformen/tests/test_x.py"]')

    def test_vergleichslauf(self):
        self.reservieren()
        self.ohne_vorrang(vergleich="mac")

    def test_lauf_an_einem_alten_commit(self):
        self.reservieren()
        self.ohne_vorrang(commit=ALT)

    def test_keine_pflichtsuite(self):
        self.reservieren()
        self.ohne_vorrang(pruefung="freiwillig")


class Faeden(FirmaTest):
    """k3: Jeder Lauf ist ein Faden in `kernbudget.belegen`; `gestartet` hält die Reihenfolge der Starts."""

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(kernbudget, "VORRANG_S", 0)
        patch.start()
        self.addCleanup(patch.stop)
        self.gestartet, self.faeden = [], []
        self.ende = threading.Event()
        self.addCleanup(self.beenden)

    def beenden(self):
        self.ende.set()
        for faden in self.faeden:
            faden.join(30)

    def zeilen(self):
        db = sqlite3.connect(kern.home() / "laufzeit" / "kernbudget" / kernbudget.STAND, timeout=30)
        try:
            return db.execute("SELECT rang, laeuft FROM laeufe").fetchall()
        finally:
            db.close()

    def bis(self, bedingung):
        for _ in range(500):
            if bedingung():
                return
            time.sleep(0.02)
        self.fail(f"nicht erreicht: gestartet {self.gestartet}")

    def starten(self, arbeit, name, wartet):
        """Kehrt zurück, wenn der Lauf gestartet ist; mit `wartet`, sobald er in der Schlange steht (dann läuft schon ein anderer)."""
        vorher = len(self.zeilen()) if wartet else 0
        faden = threading.Thread(target=arbeit)
        self.faeden.append(faden)
        faden.start()
        self.bis(lambda: len(self.zeilen()) > vorher if wartet else name in self.gestartet)

    def budgetlauf(self, name, prozesse, angefordert, budget, vorrang=None, halten=False, wartet=False):
        def arbeit():
            with kernbudget.rang(angefordert, vorrang), kernbudget.belegen(prozesse, {"platforms": {"kern_budget": budget}}):
                self.gestartet.append(name)
                if halten:
                    self.ende.wait(30)
        self.starten(arbeit, name, wartet)


class KernBudget(Faeden):
    def reihenfolge(self, vorrang, wechsel=None):
        with kernbudget.belegen(2, {"platforms": {"kern_budget": 2}}):
            self.budgetlauf("aelter", 2, FRUEH, 2, wartet=True)
            self.budgetlauf("juenger", 2, SPAET, 2, vorrang=vorrang, wartet=True)
            if wechsel:
                wechsel()
            self.assertEqual(self.gestartet, [], "der laufende Lauf wird nicht unterbrochen")
        self.bis(lambda: len(self.gestartet) == 2)
        return self.gestartet

    def vorne(self):
        return sum(1 for rang, _ in self.zeilen() if rang.startswith("0"))

    def test_halterin_bekommt_den_fruehesten_rang(self):
        self.assertEqual(self.reihenfolge(lambda: True), ["juenger", "aelter"])

    def test_ohne_reservierung_gilt_die_anforderung(self):
        self.assertEqual(self.reihenfolge(lambda: False), ["aelter", "juenger"])

    def test_nach_ablauf_gilt_wieder_die_anforderung(self):
        gilt = [True]

        def ablaufen():
            self.bis(lambda: self.vorne() == 1)
            gilt[0] = False
            self.bis(lambda: self.vorne() == 0)
        self.assertEqual(self.reihenfolge(lambda: gilt[0], ablaufen), ["aelter", "juenger"])

    def test_reservierung_waehrend_des_wartens(self):
        gilt = [False]

        def beginnen():
            gilt[0] = True
            self.bis(lambda: self.vorne() == 1)
        self.assertEqual(self.reihenfolge(lambda: gilt[0], beginnen), ["juenger", "aelter"])

    def test_reserve_und_spuren_bleiben(self):
        self.budgetlauf("gross", 6, FRUEH, 8, halten=True)
        self.budgetlauf("halterin", 2, SPAET, 8, vorrang=lambda: True, halten=True, wartet=True)
        self.budgetlauf("klein", 1, SPAET, 8, halten=True)
        self.assertEqual(self.gestartet, ["gross", "klein"], "die Halterin nimmt die Reserve nicht")

    def test_sofort_zaehlt_den_vorrang(self):
        modell = {"platforms": {"kern_budget": 2}}
        self.budgetlauf("haelt", 1, FRUEH, 2, halten=True)
        self.budgetlauf("wartet", 2, FRUEH, 2, wartet=True)
        self.assertFalse(kernbudget.sofort(1, SPAET, m=modell))
        self.assertTrue(kernbudget.sofort(1, SPAET, m=modell, vorrang=True))
        self.assertFalse(kernbudget.sofort(2, SPAET, m=modell, vorrang=True), "das Budget bleibt")


class Prueflauf(Faeden, Aufbau):
    """k3: Der Prüflauf der Story, wie der Takt ihn startet. Ersetzt ist nur `prueflauf.ausfuehren` selbst: Es belegt hier zwei Prozesse."""

    def reihenfolge(self):
        modell = {"platforms": {"kern_budget": 2}}

        def ausfuehren(story):
            with kernbudget.belegen(2, modell):
                self.gestartet.append("prueflauf")
            return {"status": "DECIDED", "grund": "", "id": "PR-1"}

        arbeit = {"art": "prueflauf", "agent": "", "gegenstand": self.halterin}
        with mock.patch.object(takt.prueflauf, "ausfuehren", ausfuehren), mock.patch.object(takt, "_nebenher"):
            with kernbudget.belegen(2, modell):
                self.budgetlauf("aelter", 2, FRUEH, 2, wartet=True)
                self.starten(lambda: takt._ausfuehren_arbeit(arbeit), "prueflauf", True)
                self.assertEqual(self.gestartet, [], "der laufende Lauf wird nicht unterbrochen")
            self.bis(lambda: len(self.gestartet) == 2)
            self.beenden()
        return self.gestartet

    def test_prueflauf_der_halterin_kommt_zuerst(self):
        self.reservieren()
        self.assertEqual(self.reihenfolge(), ["prueflauf", "aelter"])

    def test_ohne_reservierung_gilt_die_anforderung(self):
        self.assertEqual(self.reihenfolge(), ["aelter", "prueflauf"])

    def test_nach_ablauf_gilt_die_anforderung(self):
        self.reservieren(sekunden=-60)
        self.assertEqual(self.reihenfolge(), ["aelter", "prueflauf"])

    def test_reservierung_einer_anderen_runde(self):
        self.reservieren(runde=self.runde + 1)
        self.assertEqual(self.reihenfolge(), ["aelter", "prueflauf"])


class Wartegrund(Faeden, Aufbau):
    """S-1699: Der abgekoppelte Takt nennt das Warten eines Prüflaufs auf Kerne `kerne_belegt`; ein Lauf, der seine Kerne hat, bleibt `laeuft_schon`.
    Ersetzt sind die Fälligkeit, ihre Hindernisse und `prueflauf.ausfuehren`, das hier wie der Prüflauf im Kern-Budget belegt."""

    MODELL = {"platforms": {"kern_budget": 2}}

    def setUp(self):
        super().setUp()
        self.weiter = threading.Event()
        self.addCleanup(self.weiter.set)  # vor `beenden` (Cleanups laufen rückwärts)

        def ausfuehren(story):
            with kernbudget.belegen(2, self.MODELL):
                self.gestartet.append("prueflauf")
                self.weiter.wait(30)
            return {"status": "DECIDED", "grund": "", "id": "PR-1"}

        arbeit = [takt._arbeit("prueflauf", "", self.halterin, "", story=self.halterin)]
        for ziel, name, ersatz in ((takt.prueflauf, "ausfuehren", ausfuehren), (takt, "faellige_arbeit", lambda *a, **k: (list(arbeit), [])),
                                   (takt, "_hindernis", lambda *a: None), (takt, "_wirkung_pruefen", lambda *a: None),
                                   (takt, "_bremse_pruefen", lambda *a: None)):
            patch = mock.patch.object(ziel, name, ersatz)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.auslaufen)

    def auslaufen(self):
        self.weiter.set()
        self.bis(lambda: ("", self.halterin) not in takt.LAEUFT)

    def durchgang(self):
        antwort = self.ok(takt.einmal(abgekoppelt=True))
        return [u["grund"] for u in antwort["uebersprungen"] if u["gegenstand"] == self.halterin]

    def gebucht(self):
        with kern.lesen() as db:
            return [z["grund"] for z in db.execute("SELECT grund FROM wartezeiten WHERE gegenstand = ? ORDER BY von_durchgang", (self.halterin,))]

    def test_warten_auf_kerne_hat_einen_eigenen_grund_und_endet_mit_dem_start(self):
        with kernbudget.belegen(2, self.MODELL):
            self.assertEqual(self.durchgang(), [])  # startet den Lauf; er findet keinen Platz
            self.bis(lambda: self.halterin in takt.WARTET_AUF_KERNE)
            self.assertEqual(self.durchgang(), ["kerne_belegt"])
            self.assertEqual(self.gebucht(), ["kerne_belegt"])
        self.bis(lambda: "prueflauf" in self.gestartet)
        self.assertNotIn(self.halterin, takt.WARTET_AUF_KERNE)
        self.assertEqual(self.durchgang(), ["laeuft_schon"])
        self.assertEqual(self.gebucht(), ["kerne_belegt", "laeuft_schon"])

    def test_lauf_mit_seinen_kernen_bleibt_laeuft_schon(self):
        self.assertEqual(self.durchgang(), [])
        self.bis(lambda: "prueflauf" in self.gestartet)
        self.assertEqual(self.durchgang(), ["laeuft_schon"])
        self.assertEqual(self.gebucht(), ["laeuft_schon"])

    def test_stop_beendet_das_warten_und_raeumt_die_marke(self):
        gemeldet = []
        self.budgetlauf("haelt", 2, FRUEH, 2, halten=True)
        with mock.patch.object(kern, "stop_aktiv", return_value=True), self.assertRaises(kern.Verweigert):
            with kernbudget.rang("", None, gemeldet.append), kernbudget.belegen(2, self.MODELL):
                self.fail("kein Platz frei")
        self.assertEqual(gemeldet, [True, False])


class MainSchwer(Aufbau):
    """k4: Die Sperre ist belegt, zuerst wartet ein anderer, dann der zweite Lauf."""

    def setUp(self):
        super().setUp()
        kern.konfiguration_setzen(verteilung_schwer=True)
        patch = mock.patch.object(messlauf, "WARTEN_TAKT_S", 0.02)
        patch.start()
        self.addCleanup(patch.stop)

    def reihenfolge(self):
        andere, zweite = self.lauf("ML-1", story="S-999"), self.lauf("ML-2", angefordert=SPAET)
        genommen, fehler = [], []

        def warten(zeile):
            try:
                with messlauf.main_schwer(zeile["id"], zeile):
                    genommen.append(zeile["id"])
                    time.sleep(0.1)
            except Exception as e:  # der Faden meldet seinen Fehler an den Test
                fehler.append(e)

        faeden = [threading.Thread(target=warten, args=(z,)) for z in (andere, zweite)]
        messlauf.MAIN_SCHWER_SCHLOSS.acquire()
        try:
            for nr, faden in enumerate(faeden, 1):
                faden.start()
                for _ in range(500):
                    if sum(1 for e in self.kette() if e["art"] == messlauf.VERTEILUNG) >= nr:
                        break
                    time.sleep(0.02)
            self.assertEqual(genommen, [], "der laufende Lauf bleibt ungestört")
        finally:
            messlauf.MAIN_SCHWER_SCHLOSS.release()
        for faden in faeden:
            faden.join(30)
        self.assertEqual(fehler, [])
        self.assertEqual(messlauf.VORRANG_WARTEN, set())
        return genommen

    def test_halterin_bekommt_die_sperre_als_naechste(self):
        self.reservieren()
        self.assertEqual(self.reihenfolge(), ["ML-2", "ML-1"])

    def test_ohne_reservierung_beide_ohne_vorrang(self):
        self.assertEqual(sorted(self.reihenfolge()), ["ML-1", "ML-2"])


if __name__ == "__main__":
    unittest.main()
