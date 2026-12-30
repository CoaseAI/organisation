"""S-642 (Z-38, Etappe 3): Kern-Budget (`kernbudget.py`). Der Prozessstart ist ersetzt (`prueflauf._laufen`, `parallel_suite.laufen`): Jeder Start meldet
seine Prozesse an und hält, bis der Test ihn freigibt. Die Läufe gehen über `messlauf.ausfuehren` und `zustimmung.testlauf`, also den Weg echter Mess- und
Zustimmungsläufe. Jeder Test der Klasse `Budget` zu einer Teilaussage hat Läufe aus zwei Stories, eine Vollmessung beim Bericht (als Messlauf-Zeile
nachgestellt, den echten Weg prüft S-652) und einen Zustimmungslauf. Eine Sandbox braucht der Test nicht."""
import contextlib
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import hilfe  # zuerst: legt plattformen/ in sys.path, auch unter pytest
import kern
import kernbudget
import messlauf
import parallel_suite
import prueflauf
import zustimmung

FRIST_S = 20  # nur gegen ein Hängen des Tests; kein Ergebnis hängt an einer Dauer
COMMIT = "a" * 40


def pruefung(kennung, prozesse=None, zeitlimit=600):
    eintrag = {"id": kennung, "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "tests"], "zeitlimit_s": zeitlimit}
    return {**eintrag, **({"prozesse": prozesse} if prozesse else {})}


@contextlib.contextmanager
def alle_plaetze(zahl):
    """S-1718: für einen Ersatz von `parallel_suite.laufen`: hält wie ein Lauf, dessen Prozesse alle rechnen, je Prozess einen Platz (`Belegung.platz`)."""
    belegung = kernbudget.aktuell()
    with contextlib.ExitStack() as stapel:
        for _ in range(zahl):
            stapel.enter_context(belegung.platz())
        yield


def fehlen_plaetze(ordner):
    """Zahl der Läufe, die noch nicht laufen oder denen Plätze fehlen (S-1718)."""
    with kernbudget._gesperrt(ordner) as db:
        offen = kernbudget._offen(db)
        return sum(not laeuft or nummer in offen for nummer, _, laeuft in kernbudget._staende(ordner, db))


class Starts:
    """Der ersetzte Prozessstart: zählt die gleichzeitig gestarteten Testprozesse."""

    def __init__(self):
        self.schloss = threading.Lock()
        self.laufend, self.folge, self.hoechstens, self.alle, self.zeitlimit = {}, [], 0, {}, {}

    def start(self, name, prozesse, zeitlimit=None):
        halt = threading.Event()
        with self.schloss:
            self.laufend[name] = (prozesse, halt)
            self.folge.append(name)
            self.alle[name] = prozesse
            self.zeitlimit[name] = zeitlimit
            self.hoechstens = max(self.hoechstens, sum(n for n, _ in self.laufend.values()))
        if not halt.wait(FRIST_S):
            raise AssertionError(f"{name} nie freigegeben")
        with self.schloss:
            del self.laufend[name]
        return "gruen", "", "Ran 1 test in 0.001s\n\nOK\n"

    def frei(self, name):
        self.laufend[name][1].set()


class Standard(unittest.TestCase):
    def test_kerne_minus_zwei_mindestens_eins(self):
        for kerne, soll in ((12, 10), (4, 2), (3, 1), (2, 1), (1, 1), (None, 1)):
            with self.subTest(kerne=kerne), mock.patch.object(kernbudget.os, "cpu_count", return_value=kerne):
                self.assertEqual(kernbudget.budget({"platforms": {}}), soll)

    def test_wert_aus_den_daten_sonst_standard(self):
        with mock.patch.object(kernbudget.os, "cpu_count", return_value=12):
            self.assertEqual(kernbudget.budget({"platforms": {"kern_budget": 6}}), 6)
            for kaputt in (0, -1, True, "6", 2.5, None):
                with self.subTest(wert=kaputt):
                    self.assertEqual(kernbudget.budget({"platforms": {"kern_budget": kaputt}}), 10)

    def test_im_modell_ist_kein_budget_ueber_kerne_minus_zwei_gesetzt(self):
        text = (Path(kernbudget.__file__).resolve().parent.parent / "model" / "platforms.yaml").read_text(encoding="utf-8")
        self.assertNotIn("\nkern_budget:", text)


class Budget(hilfe.FirmaTest):
    BUDGET = 5

    def setUp(self):
        super().setUp()
        self.starts = Starts()
        self.threads, self.fehler, self.ergebnisse, self.gewartet = {}, [], {}, {}
        pruefungen = [pruefung("eins"), pruefung("vier", 4), pruefung("neun", 9), pruefung("kurz", zeitlimit=1)]
        m = {**kern.modell(), "platforms": {**(kern.modell().get("platforms") or {}), "pruefungen": pruefungen, "kern_budget": self.BUDGET}}
        sandbox = mock.Mock(art="seatbelt")
        sandbox.return_value = True

        def einzellauf(art, befehl, baum, platz, zeitlimit, lesbar=()):
            return self.starts.start(threading.current_thread().name, 1, zeitlimit)

        def parallel(eintrag, *rest, **benannt):
            if benannt.get("auch_eine") and eintrag.get("prozesse", 1) <= 1:  # S-849 (BF-444): ein Prozess fällt auf den seriellen Lauf zurück, wie bisher
                return None
            with alle_plaetze(eintrag["prozesse"]):
                return self.starts.start(threading.current_thread().name, eintrag["prozesse"])

        echt = kernbudget.belegen

        @contextlib.contextmanager
        def belegen(prozesse, m=None):  # unverändert durchgereicht; hält nur die gemeldete Wartezeit je Lauf fest
            with echt(prozesse, m) as wartezeit:
                name = threading.current_thread().name
                self.gewartet[name] = self.gewartet.get(name, 0.0) + wartezeit
                yield wartezeit

        for ziel, name, ersatz in ((kernbudget, "belegen", belegen), (kern, "modell", lambda *a, **k: m), (prueflauf, "_Sandbox", lambda temp: sandbox),
                                   (prueflauf, "_programm", lambda eintrag: ("python3", ())), (prueflauf, "_export", lambda *a: None),
                                   (prueflauf, "_laufen", einzellauf), (parallel_suite, "laufen", parallel),
                                   (prueflauf, "pruefungen", lambda modell: {e["id"]: e for e in pruefungen}),
                                   (messlauf, "modell_des_commits", lambda produkt, commit, modell: modell),
                                   (messlauf, "_melden", lambda *a: None), (kernbudget, "TAKT_S", 0.01)):
            patcher = mock.patch.object(ziel, name, ersatz)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.alle_beenden)

    def alle_beenden(self):
        ende = time.monotonic() + FRIST_S
        while any(t.is_alive() for t in self.threads.values()) and time.monotonic() < ende:
            for _, halt in list(self.starts.laufend.values()):
                halt.set()
            time.sleep(0.01)

    def bis(self, bedingung, was):
        ende = time.monotonic() + FRIST_S
        while not bedingung():
            self.assertLess(time.monotonic(), ende, f"nie erreicht: {was}; {self.fehler}")
            time.sleep(0.005)

    def wartende(self):
        return fehlen_plaetze(self.home / "laufzeit" / "kernbudget")

    def starten(self, name, funktion, kennung):
        def arbeit():
            try:
                self.ergebnisse[name] = funktion(kennung)
            except BaseException as fehler:  # im Test sichtbar machen
                self.fehler.append(f"{name}: {fehler!r}")

        self.threads[name] = threading.Thread(target=arbeit, name=name, daemon=True)
        self.threads[name].start()

    def messung(self, name, story, pid, angefordert):
        """Eine Zeile wie aus `messlauf_anfordern` oder dem Messplan beim Bericht, ausgeführt wie vom Takt."""
        kennung = f"ML-{name}"
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                       "VALUES (?, 'probe', ?, 1, 'O1', ?, ?, 'angefordert', 'stabs-agent', ?)", (kennung, story, COMMIT, pid, angefordert))
        self.starten(name, messlauf.ausfuehren, kennung)

    def zl(self, name, pid, angefordert):
        kennung = f"ZL-{name}"
        with kern.transaktion() as db:
            db.execute("INSERT INTO zustimmungslaeufe (id, produkt, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                       "VALUES (?, 'probe', ?, ?, 'angefordert', 'stabs-agent', ?)", (kennung, COMMIT, pid, angefordert))
        self.starten(name, zustimmung.testlauf, kennung)

    def gestartet(self, *namen):
        self.bis(lambda: set(self.starts.laufend) == set(namen), f"laufend {namen}, ist {sorted(self.starts.laufend)}")

    def test_summe_bleibt_im_budget_und_jeder_lauf_hat_alle_prozesse(self):
        self.messung("a", "S-1", "vier", "2026-11-26T10:00:01+00:00")
        self.gestartet("a")
        self.messung("b", "S-2", "eins", "2026-11-26T10:00:02+00:00")
        self.gestartet("a", "b")  # 4 + 1 = 5
        self.messung("bericht", "S-1", "vier", "2026-11-26T10:00:03+00:00")
        self.bis(lambda: self.wartende() == 1, "bericht wartet")
        self.zl("zl", "vier", "2026-11-26T10:00:04+00:00")
        self.bis(lambda: self.wartende() == 2, "zl wartet")
        self.starts.frei("b")  # ein Prozess frei: reicht für keinen der Wartenden
        self.bis(lambda: "b" in self.ergebnisse, "b fertig")
        self.assertEqual((set(self.starts.laufend), self.wartende()), ({"a"}, 2))
        self.starts.frei("a")
        self.gestartet("bericht")
        self.starts.frei("bericht")
        self.gestartet("zl")
        self.starts.frei("zl")
        self.bis(lambda: len(self.ergebnisse) == 4, "alle fertig")
        self.assertEqual(self.fehler, [])
        self.assertLessEqual(self.starts.hoechstens, self.BUDGET)
        self.assertEqual(self.starts.alle, {"a": 4, "b": 1, "bericht": 4, "zl": 4})

    def test_ein_wartender_wird_nicht_ueberholt_und_es_zaehlt_die_anforderung(self):
        self.messung("a", "S-1", "vier", "2026-11-26T10:00:01+00:00")
        self.gestartet("a")
        self.zl("spaet", "vier", "2026-11-26T10:00:05+00:00")
        self.bis(lambda: self.wartende() == 1, "spaet wartet")
        self.messung("frueh", "S-2", "vier", "2026-11-26T10:00:02+00:00")  # kommt später an, wurde früher angefordert
        self.bis(lambda: self.wartende() == 2, "frueh wartet")
        self.messung("klein", "S-2", "eins", "2026-11-26T10:00:09+00:00")  # passte ins Budget, überholt aber nicht
        self.bis(lambda: self.wartende() == 3, "klein wartet")
        self.messung("bericht", "S-1", "eins", "2026-11-26T10:00:10+00:00")  # Vollmessung beim Bericht, als Messlauf-Zeile nachgestellt
        self.bis(lambda: self.wartende() == 4, "bericht wartet")
        self.assertEqual(set(self.starts.laufend), {"a"})
        self.starts.frei("a")
        self.gestartet("frueh")
        self.assertEqual(self.wartende(), 3)  # spaet (4) passt nicht neben frueh (4); klein und bericht (je 1) passten, überholen aber nicht
        self.starts.frei("frueh")
        self.gestartet("spaet", "klein")  # 4 + 1 = 5: bericht wartet weiter
        self.assertEqual(self.wartende(), 1)
        self.assertEqual(self.starts.folge[:2], ["a", "frueh"])
        self.assertEqual(set(self.starts.folge[2:]), {"spaet", "klein"})
        self.starts.frei("klein")
        self.gestartet("spaet", "bericht")
        self.assertLessEqual(self.starts.hoechstens, self.BUDGET)
        self.assertEqual(self.fehler, [])

    def test_ueber_dem_budget_startet_allein(self):
        """Seit S-1718 gilt das für Läufe ohne `kernbudget.einzeln`; mit `einzeln`: `S1718Einzelstart.test_s1718_k4_ueber_dem_budget_nacheinander`."""
        def gross(_):
            with kernbudget.rang("2026-11-26T10:00:02+00:00"), kernbudget.belegen(9):
                return self.starts.start("gross", 9)

        self.messung("a", "S-1", "eins", "2026-11-26T10:00:01+00:00")
        self.gestartet("a")
        self.starten("gross", gross, "")
        self.bis(lambda: self.wartende() == 1, "gross wartet")
        self.zl("danach", "eins", "2026-11-26T10:00:03+00:00")
        self.bis(lambda: self.wartende() == 2, "danach wartet")
        self.messung("bericht", "S-1", "eins", "2026-11-26T10:00:04+00:00")  # Vollmessung beim Bericht, als Messlauf-Zeile nachgestellt
        self.bis(lambda: self.wartende() == 3, "bericht wartet")
        self.assertEqual(set(self.starts.laufend), {"a"})
        self.starts.frei("a")
        self.gestartet("gross")
        self.assertEqual((self.wartende(), self.starts.alle["gross"]), (2, 9))
        self.starts.frei("gross")
        self.gestartet("danach", "bericht")
        self.assertEqual(self.fehler, [])

    def test_warten_zaehlt_nicht_zum_zeitlimit(self):
        self.messung("a", "S-1", "vier", "2026-11-26T10:00:01+00:00")
        self.zl("b", "eins", "2026-11-26T10:00:02+00:00")
        self.gestartet("a", "b")
        beginn = time.monotonic()
        self.messung("kurz", "S-2", "kurz", "2026-11-26T10:00:03+00:00")  # zeitlimit_s 1
        self.messung("bericht", "S-1", "kurz", "2026-11-26T10:00:04+00:00")  # Vollmessung beim Bericht, als Messlauf-Zeile nachgestellt
        self.bis(lambda: self.wartende() == 2, "kurz und bericht warten")
        time.sleep(1.5)  # länger als ihr Zeitlimit
        self.assertTrue(self.threads["kurz"].is_alive() and self.threads["bericht"].is_alive())
        self.assertEqual(set(self.starts.laufend), {"a", "b"})
        self.starts.frei("a")
        self.gestartet("b", "kurz", "bericht")
        self.starts.frei("kurz")
        self.starts.frei("bericht")
        self.bis(lambda: {"kurz", "bericht"} <= set(self.ergebnisse), "kurz und bericht fertig")
        gesamt_ms = (time.monotonic() - beginn) * 1000
        self.assertEqual(self.fehler, [])
        for name in ("kurz", "bericht"):
            with self.subTest(lauf=name):
                with kern.lesen() as db:
                    zeile = db.execute("SELECT zustand, grund, dauer_ms FROM messlaeufe WHERE id = ?", (f"ML-{name}",)).fetchone()
                self.assertEqual((zeile["zustand"], zeile["grund"]), ("gruen", ""))
                self.assertAlmostEqual(self.starts.zeitlimit[name], 1, delta=0.05)  # S-849: der Rückfall rechnet den Rest (Uhr seit dem Budget); # der Start bekommt das volle Zeitlimit, die Uhr beginnt erst dort
                self.assertGreater(self.gewartet[name], 1)  # gewartet wurde länger als das Zeitlimit
                # Die Messzeit enthält das Warten nicht. Geprüft gegen die gemessene Gesamtzeit, damit das Ergebnis nicht an der Last des Rechners hängt.
                self.assertLessEqual(zeile["dauer_ms"], gesamt_ms - self.gewartet[name] * 1000)

    def test_stop_beendet_das_warten(self):
        with kernbudget.belegen(self.BUDGET):
            with mock.patch.object(kern, "stop_aktiv", return_value=True), self.assertRaises(kern.Verweigert) as fang:
                with kernbudget.belegen(1):
                    self.fail("darf nicht starten")
        self.assertEqual(fang.exception.grund, "stop")
        self.assertEqual(self.wartende(), 0)

    def test_ein_gestorbener_lauf_haelt_kein_budget(self):
        # Der Besitzer ist ein eigener Prozess: Er belegt das ganze Budget und endet ohne Aufräumen.
        code = ("import os, sys; sys.path.insert(0, sys.argv[1]); import kernbudget; "
                f"b = kernbudget.belegen({self.BUDGET}, {{'platforms': {{'kern_budget': {self.BUDGET}}}}}); b.__enter__(); "
                "print('belegt', flush=True); sys.stdin.readline(); os._exit(0)")
        besitzer = subprocess.Popen([sys.executable, "-B", "-c", code, str(Path(kernbudget.__file__).resolve().parent)],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env={**os.environ, "COASE_HOME": str(self.home)})
        self.addCleanup(besitzer.communicate)
        self.addCleanup(besitzer.kill)
        self.assertEqual(besitzer.stdout.readline().strip(), "belegt")
        self.starten("danach", lambda _: self._belegen_und_melden(), None)
        self.bis(lambda: self.wartende() == 1, "wartet, solange der Besitzer lebt")
        self.assertNotIn("danach", self.ergebnisse)
        besitzer.stdin.write("\n")
        besitzer.stdin.flush()
        besitzer.wait(FRIST_S)
        self.bis(lambda: "danach" in self.ergebnisse, "startet nach dem Ende des Besitzers")
        self.assertEqual(self.fehler, [])

    def _belegen_und_melden(self):
        with kernbudget.belegen(self.BUDGET):
            return True


class ZweiSpuren(hilfe.FirmaTest):
    """S-1323 k1: zwei Spuren ab einem Budget von 8. Jeder Lauf ist ein Thread in `kernbudget.belegen`, mit `rang` in der Reihenfolge der Anforderung; er hält
    seine Plätze, bis der Test ihn freigibt. „Wartet“ heißt: Er hat seit der letzten Änderung erneut versucht zu starten und läuft nicht (keine Dauer)."""

    def setUp(self):
        super().setUp()
        self.schloss = threading.Lock()
        self.threads, self.halte, self.laufend, self.versuche, self.gruende = {}, {}, {}, {}, {}
        self.folge, self.fehler, self.hoechstens = [], [], 0
        echt = kernbudget._versuchen

        def versuchen(*argumente):
            ergebnis = echt(*argumente)
            name = threading.current_thread().name
            self.versuche[name] = self.versuche.get(name, 0) + 1
            return ergebnis

        for name, ersatz in (("_versuchen", versuchen), ("TAKT_S", 0.01)):
            patcher = mock.patch.object(kernbudget, name, ersatz)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.alle_beenden)

    def alle_beenden(self):
        for halt in self.halte.values():
            halt.set()
        for thread in self.threads.values():
            thread.join(FRIST_S)

    bis, wartende = Budget.bis, Budget.wartende

    def anfordern(self, name, prozesse, budget=28):
        halt = self.halte[name] = threading.Event()
        angefordert = f"2026-12-22T10:00:{len(self.threads) + 1:02d}+00:00"

        def arbeit():
            try:
                with kernbudget.rang(angefordert), kernbudget.belegen(prozesse, {"platforms": {"kern_budget": budget}}):
                    with self.schloss:
                        self.laufend[name] = prozesse
                        self.folge.append(name)
                        self.hoechstens = max(self.hoechstens, sum(self.laufend.values()))
                    halt.wait(FRIST_S)
                    with self.schloss:
                        del self.laufend[name]
            except kern.Verweigert as fehler:
                self.gruende[name] = fehler.grund
            except BaseException as fehler:  # im Test sichtbar machen
                self.fehler.append(f"{name}: {fehler!r}")

        self.threads[name] = threading.Thread(target=arbeit, name=name, daemon=True)
        self.threads[name].start()

    def startet(self, name, prozesse, budget=28):
        self.anfordern(name, prozesse, budget)
        self.bis(lambda: name in self.laufend, f"{name} startet sofort")

    def stellt_an(self, name, prozesse, budget=28):
        self.anfordern(name, prozesse, budget)
        self.wartet(name)

    def wartet(self, *namen):
        for name in namen:
            vorher = self.versuche.get(name, 0)
            self.bis(lambda: self.versuche.get(name, 0) >= vorher + 2, f"{name} versucht erneut")
            self.assertNotIn(name, self.laufend)

    def gestartet(self, *namen):
        self.bis(lambda: set(self.laufend) == set(namen), f"laufend {namen}, ist {sorted(self.laufend)}")

    def frei(self, name):
        self.halte[name].set()
        self.threads[name].join(FRIST_S)
        self.assertFalse(self.threads[name].is_alive(), name)

    def ohne_fehler(self, budget=28):
        self.assertEqual(self.fehler, [])
        self.assertLessEqual(self.hoechstens, budget, "nie über dem Budget")

    @staticmethod
    def suite(budget, kerne=64):
        """Prozesse einer Pflicht-Suite ohne Festwert unter linux bei diesem `kern_budget`."""
        modell = {"platforms": {"prozesse_max": 32, "kern_budget": budget}}
        return parallel_suite.prozesse({**pruefung("org-p"), "befehl": ["python3", "-m", "unittest", "discover", "-s", "tests"]}, modell, "linux", kerne)

    def test_a_zwei_kleine_starten_neben_der_grossen_auch_wenn_eine_grosse_wartet(self):
        self.startet("gross", 26)
        self.stellt_an("gross2", 26)  # früher angefordert als alle kleinen
        self.startet("klein1", 1)
        self.startet("klein2", 1)
        self.stellt_an("klein3", 1)
        self.wartet("gross2")
        self.frei("klein1")
        self.gestartet("gross", "klein2", "klein3")
        self.wartet("gross2")
        self.ohne_fehler()

    def test_b_kleine_verdraengen_keine_grosse(self):
        for name in ("klein1", "klein2", "klein3"):  # ohne wartende große mehr als zwei
            self.startet(name, 1)
        self.stellt_an("gross", 26)  # 3 + 26 > 28
        self.stellt_an("klein4", 1)
        self.stellt_an("klein5", 1)
        self.frei("klein1")
        self.gestartet("klein2", "klein3", "gross")  # ihre Prozesse sind frei, obwohl kleine warten
        self.wartet("klein4", "klein5")
        self.frei("klein2")
        self.gestartet("klein3", "gross", "klein4")  # nach Anforderung
        self.wartet("klein5")
        self.frei("klein3")
        self.gestartet("gross", "klein4", "klein5")
        self.ohne_fehler()

    def test_b_kein_kleiner_start_solange_eine_grosse_wartet_und_zwei_kleine_laufen(self):
        self.startet("gross", 10)
        self.startet("klein1", 1)
        self.startet("klein2", 1)
        self.stellt_an("gross2", 20)
        self.stellt_an("klein3", 1)  # 13 <= 28 passte, aber eine große wartet
        self.frei("gross")
        self.gestartet("klein1", "klein2", "gross2", "klein3")  # ohne wartende große wieder mehr als zwei
        self.ohne_fehler()

    def test_b_die_grosse_spur_startet_nach_anforderung(self):
        self.startet("a", 10)
        self.stellt_an("b", 20)
        self.stellt_an("c", 4)  # passte neben a, überholt b nicht
        self.startet("klein", 1)  # die kleine Spur hat ihre eigene Reihenfolge
        self.frei("a")
        self.gestartet("klein", "b", "c")
        self.ohne_fehler()

    def test_b_ueber_budget_minus_zwei_ueberholt_kein_spaeterer_kleiner(self):
        for prozesse in (27, 30):  # in der Reserve und über dem Budget (S-642: nur allein)
            with self.subTest(prozesse=prozesse):
                a, riese, klein = (f"{name}{prozesse}" for name in ("a", "riese", "klein"))
                self.startet(a, 4)
                self.stellt_an(riese, prozesse)
                self.stellt_an(klein, 1)  # kein kleiner läuft, die Summe passte
                self.frei(a)
                self.gestartet(*((riese, klein) if prozesse == 27 else (riese,)))
                self.frei(riese)
                self.gestartet(klein)
                self.frei(klein)
        self.assertEqual(self.fehler, [])

    def test_c_pflicht_suite_bekommt_budget_minus_zwei_und_die_summe_bleibt_im_budget(self):
        for budget, soll in ((28, 26), (22, 20), (8, 6)):
            with self.subTest(budget=budget):
                self.assertEqual(self.suite(budget), soll)
        self.startet("suite", self.suite(28))
        self.stellt_an("suite2", self.suite(28))
        self.startet("klein1", 1)
        self.startet("klein2", 1)
        self.stellt_an("klein3", 1)
        self.assertEqual(sum(self.laufend.values()), 28)
        self.ohne_fehler()

    def test_d_stop_beendet_das_warten_in_beiden_spuren(self):
        self.startet("gross", 26)
        self.startet("klein1", 1)
        self.startet("klein2", 1)
        self.stellt_an("gross2", 26)
        self.stellt_an("klein3", 1)
        with mock.patch.object(kern, "stop_aktiv", return_value=True):
            self.bis(lambda: len(self.gruende) == 2, "beide Wartenden enden")
        self.assertEqual(self.gruende, {"gross2": "stop", "klein3": "stop"})
        self.assertEqual(self.wartende(), 0)
        self.ohne_fehler()

    def test_e_bei_budget_7_eine_reihenfolge_fuer_alle(self):
        self.assertEqual(self.suite(7), 7)
        self.startet("a", 5, 7)
        self.stellt_an("b", 7, 7)
        self.stellt_an("klein", 1, 7)  # passte, überholt aber keinen früher Wartenden
        self.frei("a")
        self.gestartet("b")
        self.wartet("klein")
        self.frei("b")
        self.gestartet("klein")
        self.ohne_fehler(7)

    def test_e_bei_budget_8_zwei_spuren(self):
        self.assertEqual(self.suite(8), 6)
        self.startet("a", 6, 8)
        self.stellt_an("b", 6, 8)
        self.startet("klein", 1, 8)  # überholt die früher wartende große
        self.wartet("b")
        self.ohne_fehler(8)


class U17oVolleKerne(hilfe.FirmaTest):
    """U17o k2 (Gruender 14.12.: „bitte mehr als nur 4 Kerne?“): Ohne Festwert bekommen org-plattform und org-plattform-2 unter linux auf Main (24 Kerne, kein
    `kern_budget`) den Standard aus U14c, seit S-1323 das Kern-Budget minus 2, also 20 Prozesse. Gleichzeitige Läufe überbuchen den Rechner nicht: Eine zweite
    Suite wartet, ein Lauf mit einem Prozess startet in den frei gehaltenen Plätzen. Und eine wartende Suite wird nicht ausgehungert: Laufen schon zwei kleine,
    startet kein weiterer. Ob eine Suite einen Festwert trägt, liest der Test aus dem echten Modell; die Läufe gehen wie in `Budget` über
    `messlauf.ausfuehren` und `zustimmung.testlauf`."""

    KERNE = 24
    # die Hilfen von `Budget`, ohne dessen Tests zu erben
    alle_beenden, bis, wartende, starten, messung, zl, gestartet = (Budget.alle_beenden, Budget.bis, Budget.wartende, Budget.starten, Budget.messung,
                                                                     Budget.zl, Budget.gestartet)

    def setUp(self):
        super().setUp()
        self.starts = Starts()
        self.threads, self.fehler, self.ergebnisse, self.gewartet = {}, [], {}, {}
        echt = {p["id"]: p for p in __import__("modell_abschnitte").laden(Path(kernbudget.__file__).resolve().parent.parent / "model")["pruefungen"]}
        # Die Prüfungen in der Form des Tests, mit dem Festwert `prozesse` genau dann, wenn das echte Modell ihn trägt.
        pruefungen = [{**pruefung(pid), **({"prozesse": echt[pid]["prozesse"]} if "prozesse" in echt[pid] else {})} for pid in ("org-plattform", "org-plattform-2")]
        pruefungen.append(pruefung("eins"))  # keine Pflicht-Suite: seriell, ein Prozess
        platforms = {k: v for k, v in (kern.modell().get("platforms") or {}).items() if k != "kern_budget"}
        m = {**kern.modell(), "platforms": {**platforms, "pruefungen": pruefungen, "prozesse_max": 32}}
        sandbox = mock.Mock(art="bwrap")
        sandbox.return_value = True

        def einzellauf(art, befehl, baum, platz, zeitlimit, lesbar=()):
            return self.starts.start(threading.current_thread().name, 1, zeitlimit)

        def parallel(eintrag, *rest, **benannt):  # die Prozesszahl, die `prueflauf._einzeln` übergibt (`parallel_suite.prozesse`)
            if benannt.get("auch_eine") and rest[-1] <= 1:  # S-849 (BF-444): ein Prozess fällt auf den seriellen Lauf zurück, wie bisher
                return None
            with alle_plaetze(rest[-1]):
                return self.starts.start(threading.current_thread().name, rest[-1])

        for ziel, name, ersatz in ((kern, "modell", lambda *a, **k: m), (kern, "betriebsart", lambda: "linux"), (os, "cpu_count", lambda: self.KERNE),
                                   (prueflauf, "_Sandbox", lambda temp: sandbox), (prueflauf, "_programm", lambda eintrag: ("python3", ())),
                                   (prueflauf, "_export", lambda *a: None), (prueflauf, "_laufen", einzellauf), (parallel_suite, "laufen", parallel),
                                   (prueflauf, "pruefungen", lambda modell: {e["id"]: e for e in pruefungen}),
                                   (messlauf, "modell_des_commits", lambda produkt, commit, modell: modell),
                                   (messlauf, "_melden", lambda *a: None), (kernbudget, "TAKT_S", 0.01)):
            patcher = mock.patch.object(ziel, name, ersatz)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.alle_beenden)
        self.assertEqual(kernbudget.budget(m), 22, "Kern-Budget auf Main: 24 Kerne minus 2")

    def test_u17o_k2_eine_suite_mit_20_prozessen_laesst_plaetze_fuer_kleine_und_die_naechste_wartet(self):
        self.messung("voll", "S-1", "org-plattform", "2026-12-14T10:00:01+00:00")
        self.gestartet("voll")
        self.zl("zweite", "org-plattform-2", "2026-12-14T10:00:02+00:00")  # 20 + 20 > 22
        self.bis(lambda: self.wartende() == 1, "die zweite Pflicht-Suite wartet")
        self.messung("klein", "S-2", "eins", "2026-12-14T10:00:03+00:00")  # 20 + 1 <= 22, eigene Spur
        self.gestartet("voll", "klein")
        self.assertEqual(self.wartende(), 1)
        self.starts.frei("voll")
        self.gestartet("klein", "zweite")
        self.starts.frei("klein")
        self.starts.frei("zweite")
        self.bis(lambda: len(self.ergebnisse) == 3, "alle fertig")
        self.assertEqual(self.fehler, [])
        self.assertEqual(self.starts.alle, {"voll": 20, "zweite": 20, "klein": 1})
        self.assertEqual(self.starts.hoechstens, 21, "nie über dem Kern-Budget")

    def test_u17o_k2_eine_wartende_suite_startet_sobald_ihre_prozesse_frei_sind(self):
        """Fail-safe gegen Aushungern: Drei kleine Läufe laufen, die Suite wartet. Spätere kleine starten nicht, solange sie wartet und zwei kleine laufen."""
        for nummer in (1, 2, 3):
            self.messung(f"klein{nummer}", "S-2", "eins", f"2026-12-14T10:00:0{nummer}+00:00")
        self.gestartet("klein1", "klein2", "klein3")
        self.messung("voll", "S-1", "org-plattform", "2026-12-14T10:00:04+00:00")  # 3 + 20 > 22
        self.bis(lambda: self.wartende() == 1, "die Suite wartet")
        for nummer in (1, 2):
            self.messung(f"spaet{nummer}", "S-3", "eins", f"2026-12-14T10:00:0{4 + nummer}+00:00")
            self.bis(lambda nummer=nummer: self.wartende() == 1 + nummer, f"spaet{nummer} wartet")
        self.starts.frei("klein1")
        self.gestartet("klein2", "klein3", "voll")
        self.assertEqual((self.starts.alle["voll"], self.wartende()), (20, 2))
        self.starts.frei("klein2")
        self.gestartet("klein3", "voll", "spaet1")
        self.starts.frei("klein3")
        self.gestartet("voll", "spaet1", "spaet2")
        for name in ("voll", "spaet1", "spaet2"):
            self.starts.frei(name)
        self.bis(lambda: len(self.ergebnisse) == 6, "alle fertig")
        self.assertEqual(self.fehler, [])
        self.assertEqual(self.starts.hoechstens, 22)


class S1716Prozessplaetze(hilfe.FirmaTest):
    """S-1716 (B1 zu D-8049): Ein Lauf belegt nur die Plätze seiner echten Prozesse. Echt laufen `prueflauf._einzeln` und `parallel_suite.laufen` mit dem
    Kern-Budget; ersetzt sind Export (Dateien aus `self.baeume`) und Prozessstart. Jeder Testprozess hält, bis der Test ihn freigibt; er heißt
    `<lauf>:<Dateien>`, der serielle Lauf `<lauf>:seriell`."""

    BUDGET = 8
    KEINE = ""  # leere Datei: parallel, ohne Erkennung

    def setUp(self):
        hilfe.FirmaTest.setUp(self)  # nicht super(): S1718Einzelstart übernimmt diese Methode, ohne von der Klasse zu erben
        self.schloss, self.schluss = threading.Lock(), threading.Event()
        self.baeume, self.module, self.funde, self.halte, self.laufend = {}, [], {}, {}, set()
        self.threads, self.fehler, self.ergebnisse, self.hoechstens = {}, [], {}, 0
        self.werfen, self.bei_erkennung = set(), []  # Prozesse, die mit einer Ausnahme enden; belegte Plätze während der Erkennung
        self.vorgemerkt, self.zeitlimits = [], {}  # S-1718: während der Erkennung noch fehlende Plätze; Zeitlimit je Prozess
        self.pruefungen = {f"p{n}": pruefung(f"p{n}", n) for n in (4, 6)}
        self.modell = {**kern.modell(), "platforms": {**(kern.modell().get("platforms") or {}), "kern_budget": self.BUDGET}}

        def export(ordner, commit, ziel):
            ziel.mkdir(parents=True)
            for pfad, text in self.baeume[commit].items():
                (ziel / pfad).parent.mkdir(parents=True, exist_ok=True)
                (ziel / pfad).write_text(text, encoding="utf-8")

        def einzellauf(art, befehl, baum, platz, zeitlimit, lesbar=()):
            quelle = befehl[2] if len(befehl) > 2 else ""
            if quelle in (parallel_suite.LISTE, parallel_suite.ERKENNUNG):
                (platz / "tmp").mkdir(exist_ok=True)
                if quelle == parallel_suite.ERKENNUNG:
                    self.vorgemerkt.append(self.fehlt())
                    self.bei_erkennung.append(self.belegt())
                if quelle == parallel_suite.LISTE:
                    (platz / "tmp" / parallel_suite.MODULE_NAME).write_text(json.dumps(self.module), encoding="utf-8")
                elif self.funde:  # ohne Funde fehlt das Ergebnis: der serielle Rückfall
                    (platz / "tmp" / parallel_suite.ERKENNUNG_NAME).write_text(json.dumps(self.funde), encoding="utf-8")
                return "gruen", "", ""
            dateien = befehl[6:] if quelle == parallel_suite.LAEUFER_SAMMLER else befehl[5:]
            name = f"{platz.parent.name}:{'+'.join(dateien) if quelle in (parallel_suite.LAEUFER, parallel_suite.LAEUFER_SAMMLER) else 'seriell'}"
            with self.schloss:
                halt = self.halte.setdefault(name, threading.Event())
                self.laufend.add(name)
                self.zeitlimits[name] = zeitlimit
                self.hoechstens = max(self.hoechstens, len(self.laufend))
            while not halt.wait(0.01) and not self.schluss.is_set():
                pass
            with self.schloss:
                self.laufend.discard(name)
            if name in self.werfen:
                raise OSError("Platte voll")
            if quelle in (parallel_suite.LAEUFER, parallel_suite.LAEUFER_SAMMLER):  # S-1718: Summe und JUnit wie der echte Läufer, je Prozess ein Test
                (platz.parent / f"{platz.name}.ausgabe").write_text("Ran 1 test in 0.001s\n\nOK\n", encoding="utf-8")
                (platz / "tmp").mkdir(exist_ok=True)
                (platz / "tmp" / parallel_suite.JUNIT_NAME).write_text('<testsuite tests="1"><testcase id="t" name="t"/></testsuite>', encoding="utf-8")
            return "gruen", "", "Ran 1 test in 0.001s\n\nOK\n"

        for ziel, name, ersatz in ((kern, "modell", lambda *a, **k: self.modell), (prueflauf, "_programm", lambda e: ("python3", ())),
                                   (prueflauf, "_export", export), (prueflauf, "_laufen", einzellauf), (prueflauf, "pruefungen", lambda m: self.pruefungen),
                                   (kernbudget, "TAKT_S", 0.01)):
            patcher = mock.patch.object(ziel, name, ersatz)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.beenden)

    def beenden(self):
        self.schluss.set()
        for thread in self.threads.values():
            thread.join(FRIST_S)

    bis, wartende = Budget.bis, Budget.wartende

    def fehlt(self):
        ordner = self.home / "laufzeit" / "kernbudget"
        with kernbudget._gesperrt(ordner) as db:
            return sum(kernbudget._offen(db).values())

    def lauf(self, name, dateien, prozesse=4, angefordert="", vorrang=None):
        self.baeume[name] = {f"tests/{datei}": text for datei, text in dateien.items()}
        temp = self.home / name
        temp.mkdir()
        kriterium = {"schluessel": "k", "version": 1, "pruefung": f"p{prozesse}", "pruefart": "test"}
        baum = {"produkt": "probe", "ordner": self.home, "commit": name, "grund": ""}

        def arbeit():
            try:
                with kernbudget.rang(angefordert, vorrang):
                    self.ergebnisse[name] = prueflauf._einzeln(kriterium, self.modell, baum, mock.Mock(art="bwrap", return_value=True), temp, {})
            except BaseException as fehler:  # im Test sichtbar machen
                self.fehler.append(f"{name}: {fehler!r}")

        self.threads[name] = threading.Thread(target=arbeit, name=name, daemon=True)
        self.threads[name].start()

    def belegt(self):
        ordner = self.home / "laufzeit" / "kernbudget"
        ordner.mkdir(parents=True, exist_ok=True)
        with kernbudget._gesperrt(ordner) as db:
            return sum(n for _, n, laeuft in kernbudget._staende(ordner, db) if laeuft)

    def steht(self, plaetze, *namen):
        self.bis(lambda: self.laufend == set(namen), f"laufend {namen}, ist {sorted(self.laufend)}")
        self.bis(lambda: self.belegt() == plaetze, f"{plaetze} Plätze belegt")
        self.assertEqual(self.belegt(), plaetze)

    def frei(self, name):
        self.halte[name].set()

    def fertig(self, *namen):
        self.bis(lambda: set(namen) <= set(self.ergebnisse), f"{namen} fertig")
        self.assertEqual((self.fehler, self.belegt()), ([], 0))

    def leer(self, *namen):
        return {f"test_{n}.py": self.KEINE for n in namen}

    def test_s1716_k1_das_ende_eines_prozesses_gibt_seinen_platz_frei(self):
        self.modell["platforms"]["kern_budget"] = 4
        self.lauf("A", self.leer("a", "b", "c", "d"))
        alle = [f"A:test_{n}.py" for n in "abcd"]
        self.steht(4, *alle)
        self.lauf("B", self.leer("x"))
        self.bis(lambda: self.wartende() == 1, "B wartet, solange alle Prozesse von A laufen")
        self.assertEqual(self.belegt(), 4)
        self.frei(alle[0])
        self.steht(4, *alle[1:], "B:seriell")
        self.frei(alle[1])
        self.steht(3, *alle[2:], "B:seriell")
        for name in (*alle[2:], "B:seriell"):
            self.frei(name)
        self.fertig("A", "B")

    def test_s1716_k1_auch_ein_prozess_mit_ausnahme_gibt_seinen_platz_frei(self):
        self.werfen = {"A:test_a.py"}
        self.lauf("A", self.leer("a", "b", "c"))
        self.steht(3, "A:test_a.py", "A:test_b.py", "A:test_c.py")
        self.frei("A:test_a.py")
        self.steht(2, "A:test_b.py", "A:test_c.py")

    def test_s1716_k2_weniger_testdateien_als_prozesse(self):
        self.lauf("A", self.leer("a", "b"))
        self.steht(2, "A:test_a.py", "A:test_b.py")

    def test_s1716_k2_eine_testdatei(self):
        self.lauf("A", self.leer("a"))
        self.steht(1, "A:seriell")

    def test_s1716_k2_serieller_rueckfall_ohne_ergebnis_der_erkennung(self):
        self.lauf("A", {f"test_{n}.py": "x = 1\n" for n in "abcd"})
        self.steht(1, "A:seriell")
        self.frei("A:seriell")
        self.fertig("A")

    def test_s1716_k2_serieller_rueckfall_bei_datei_im_unterordner(self):
        self.lauf("A", {**self.leer("a", "b"), "unter/test_c.py": self.KEINE})
        self.steht(1, "A:seriell")

    def test_s1716_k2_serielle_restgruppe_und_zuletzt(self):
        self.lauf("A", {**self.leer("a", "b"), "test_s.py": 'PARALLEL = "seriell"\n', "test_z.py": 'PARALLEL = "zuletzt"\n'})
        self.steht(2, "A:test_a.py", "A:test_b.py")
        self.frei("A:test_a.py")
        self.steht(1, "A:test_b.py")
        self.frei("A:test_b.py")
        self.steht(1, "A:test_s.py")
        self.frei("A:test_s.py")
        self.steht(1, "A:test_z.py")
        self.frei("A:test_z.py")
        self.fertig("A")

    def test_s1716_k2_nur_serielle_restgruppe(self):
        self.lauf("A", {f"test_{n}.py": 'PARALLEL = "seriell"\n' for n in "st"})
        self.steht(1, "A:test_s.py+test_t.py")

    def test_s1716_k2_nur_zuletzt(self):
        self.lauf("A", {f"test_{n}.py": 'PARALLEL = "zuletzt"\n' for n in "yz"})
        self.steht(1, "A:test_y.py+test_z.py")

    def test_s1716_k2_liste_eines_sammlers_verringert_vor_der_erkennung(self):
        self.module = ["tests/m_a.py", "tests/m_b.py"]
        self.lauf("A", {"test_sammler.py": 'SAMMLER = "module"\n', "m_a.py": "x = 1\n", "m_b.py": "x = 1\n"})
        self.bis(lambda: self.bei_erkennung, "Erkennung lief")
        self.assertEqual(self.bei_erkennung, [1])  # S-1718: während der Erkennung rechnet ein Prozess
        self.assertEqual(self.vorgemerkt, [1], "die Liste hat die Forderung von 4 auf 2 Plätze gesenkt")

    def test_s1716_k2_erkennung_schiebt_in_die_serielle_gruppe(self):
        self.funde = {"tests/test_a.py": [], "tests/test_b.py": ["fester Port 1 (Zeile 1)"]}
        self.lauf("A", {"test_a.py": "x = 1\n", "test_b.py": "x = 1\n"})
        self.steht(1, "A:test_a.py")
        self.frei("A:test_a.py")
        self.steht(1, "A:test_b.py")

    def test_s1716_k2_liste_eines_sammlers(self):
        self.module = ["tests/m_a.py", "tests/m_b.py"]
        self.lauf("A", {"test_sammler.py": 'SAMMLER = "module"\n', "m_a.py": self.KEINE, "m_b.py": self.KEINE})
        self.steht(2, "A:tests/m_a.py", "A:tests/m_b.py")

    def test_s1716_k3_ein_geschrumpfter_grosser_lauf_bleibt_in_der_grossen_spur(self):
        namen = "abcdef"
        self.lauf("A", self.leer(*namen), 6)
        self.steht(6, *(f"A:test_{n}.py" for n in namen))
        for n in namen[:-1]:
            self.frei(f"A:test_{n}.py")
        self.steht(1, "A:test_f.py")
        self.lauf("B", self.leer(*namen), 6)  # 1 + 6 passte ins Budget 8, aber neben A bleiben der großen Spur (6) nur 5 Plätze (S-1718)
        self.bis(lambda: len(self.laufend) == 6 and self.belegt() == 6, "A und fünf Prozesse von B")
        self.assertEqual(self.fehlt(), 1)
        self.lauf("C", self.leer("x"))
        self.bis(lambda: "C:seriell" in self.laufend, "C startet")
        self.lauf("D", self.leer("x"))  # der zweite reservierte Platz bleibt für kleine
        self.bis(lambda: "D:seriell" in self.laufend, "D startet")
        self.assertEqual((self.belegt(), self.fehlt()), (8, 1))
        self.frei("A:test_f.py")
        self.bis(lambda: len([n for n in self.laufend if n.startswith("B:")]) == 6, "alle sechs Prozesse von B")
        self.assertEqual((self.belegt(), self.fehlt()), (8, 0))

    def test_s1716_stand_db_von_vorher_bekommt_die_spalte(self):
        ordner = self.home / "laufzeit" / "kernbudget"
        ordner.mkdir(parents=True, exist_ok=True)
        with contextlib.closing(sqlite3.connect(ordner / kernbudget.STAND)) as db:
            db.execute("CREATE TABLE laeufe (nummer INTEGER PRIMARY KEY AUTOINCREMENT, rang TEXT NOT NULL, prozesse INTEGER NOT NULL, "
                       "laeuft INTEGER NOT NULL DEFAULT 0)")
        with kernbudget.belegen(2, self.modell):
            kernbudget.aktuell().verringern(1)
            self.assertEqual(self.belegt(), 1)
            kernbudget.aktuell().verringern(5)  # nie dazunehmen
            self.assertEqual(self.belegt(), 1)
        self.assertEqual((kernbudget.aktuell(), self.belegt()), (None, 0))


class S1718Einzelstart(hilfe.FirmaTest):
    """S-1718 (B2 zu D-8049): Jeder Testprozess startet einzeln, sobald ein Platz frei ist. Echt laufen `prueflauf._einzeln`, `parallel_suite.laufen` und das
    Kern-Budget; die Hilfen sind die von `S1716Prozessplaetze`, ohne dessen Tests."""

    BUDGET, KEINE = S1716Prozessplaetze.BUDGET, S1716Prozessplaetze.KEINE
    setUp, beenden, bis, wartende = (S1716Prozessplaetze.setUp, S1716Prozessplaetze.beenden, S1716Prozessplaetze.bis, S1716Prozessplaetze.wartende)
    lauf, belegt, fehlt, steht, frei, fertig, leer = (S1716Prozessplaetze.lauf, S1716Prozessplaetze.belegt, S1716Prozessplaetze.fehlt,
                                                      S1716Prozessplaetze.steht, S1716Prozessplaetze.frei, S1716Prozessplaetze.fertig,
                                                      S1716Prozessplaetze.leer)

    def von(self, lauf):
        return sorted(n for n in self.laufend if n.startswith(f"{lauf}:"))

    def laufen_bei(self, anzahl, lauf):
        self.bis(lambda: len(self.von(lauf)) == anzahl, f"{anzahl} Prozesse von {lauf}, ist {sorted(self.laufend)}")

    def test_s1718_k1_ein_prozess_startet_auf_dem_ersten_freien_platz(self):
        self.modell["platforms"]["kern_budget"] = 4
        self.lauf("A", self.leer("x"))  # belegt einen Platz, B braucht vier
        self.steht(1, "A:seriell")
        self.lauf("B", self.leer("a", "b", "c", "d"))
        self.laufen_bei(3, "B")
        self.assertEqual((self.belegt(), self.fehlt()), (4, 1))
        self.frei("A:seriell")
        self.laufen_bei(4, "B")
        self.assertEqual(sorted(self.von("B")), [f"B:test_{n}.py" for n in "abcd"])  # die Aufteilung wie bisher
        for name in self.von("B"):
            self.frei(name)
        self.fertig("A", "B")
        self.assertEqual(self.ergebnisse["B"]["ergebnis"], "gruen")
        self.assertIn("Ran 4 tests", self.ergebnisse["B"]["ausgabe"])

    def test_s1718_k1_ohne_freien_platz_startet_kein_prozess(self):
        with kernbudget.belegen(self.BUDGET, self.modell):
            self.lauf("A", self.leer("a", "b"))
            self.bis(lambda: self.wartende() == 1, "A wartet")
            self.assertEqual(self.laufend, set())
        self.laufen_bei(2, "A")

    def test_s1718_k2_warten_mitten_im_lauf_zaehlt_nicht(self):
        self.modell["platforms"]["kern_budget"] = 2
        self.pruefungen["p2"] = pruefung("p2", 2, zeitlimit=30)
        self.lauf("K", self.leer("x"))
        self.steht(1, "K:seriell")
        self.lauf("A", self.leer("a", "b"), 2)
        self.laufen_bei(1, "A")
        time.sleep(1.2)  # A rechnet mit einem Prozess, der zweite wartet
        erster, = self.von("A")
        self.frei(erster)
        self.bis(lambda: len(self.von("A")) == 1 and erster not in self.von("A"), "der zweite Prozess von A")
        zweiter, = self.von("A")
        self.assertEqual(self.zeitlimits[zweiter], 30, "der wartende Prozess hat das volle Zeitlimit")
        self.frei(zweiter)
        self.frei("K:seriell")
        self.fertig("K", "A")
        self.assertIn("Wartezeit auf Plätze", self.ergebnisse["A"]["ausgabe"])

    def test_s1718_k2_rechnende_zeit_zaehlt_weiter(self):
        """Gegenfall: Die zweite Phase bekommt das Zeitlimit ohne die Zeit, in der die erste gerechnet hat."""
        self.pruefungen["p2"] = pruefung("p2", 2, zeitlimit=30)
        self.lauf("A", {**self.leer("a", "b"), "test_s.py": 'PARALLEL = "seriell"\n'}, 2)
        self.laufen_bei(2, "A")
        time.sleep(1.2)
        for name in self.von("A"):
            self.frei(name)
        self.bis(lambda: "A:test_s.py" in self.laufend, "seriell")
        self.assertLess(self.zeitlimits["A:test_s.py"], 29)

    def test_s1718_k2_mit_wenig_plaetzen_zaehlt_der_laengste_prozess_nicht_die_summe(self):
        """Festlegung des Architekten zu k2 (29.12.2026): Rechnen die Prozesse einer Phase mangels Plätzen nacheinander, zählt als Laufzeit ihr längster
        Prozess, der Rest ist Wartezeit. `seriell` danach hat das Zeitlimit ohne diese Laufzeit, nicht ohne die Summe."""
        self.modell["platforms"]["kern_budget"] = 1
        self.pruefungen["p2"] = pruefung("p2", 2, zeitlimit=30)
        self.lauf("A", {**self.leer("a", "b"), "test_s.py": 'PARALLEL = "seriell"\n'}, 2)
        for _ in range(2):
            self.bis(lambda: len(self.von("A")) == 1 and "A:test_s.py" not in self.laufend, "ein Prozess")
            name, = self.von("A")
            time.sleep(1.5)
            self.frei(name)
            self.bis(lambda name=name: name not in self.laufend, f"{name} fertig")
        self.bis(lambda: "A:test_s.py" in self.laufend, "seriell")
        self.assertLess(self.zeitlimits["A:test_s.py"], 28.6)  # 30 minus längster Prozess (rund 1,5 s)
        self.assertGreater(self.zeitlimits["A:test_s.py"], 27.2)  # die Summe (3 s) ließe höchstens 27
        self.frei("A:test_s.py")
        self.fertig("A")

    def test_s1718_k2_messlauf_weist_warten_und_laufen_getrennt_aus(self):
        kennung, commit = "ML-1", "a" * 40
        self.modell["platforms"]["kern_budget"] = 1
        self.baeume[commit] = {f"tests/{datei}": text for datei, text in self.leer("a", "b").items()}
        self.pruefungen["p2"] = pruefung("p2", 2, zeitlimit=30)
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                       "VALUES (?, 'probe', 'S-1', 1, 'O1', ?, 'p2', 'angefordert', 'stabs-agent', '2026-12-29T10:00:00+00:00')", (kennung, commit))
        for ziel, name, ersatz in ((messlauf, "modell_des_commits", lambda produkt, c, modell: modell), (messlauf, "_melden", lambda *a: None),
                                   (prueflauf, "_Sandbox", lambda temp: mock.Mock(art="bwrap", return_value=True))):
            patcher = mock.patch.object(ziel, name, ersatz)
            patcher.start()
            self.addCleanup(patcher.stop)
        def arbeit():
            try:
                self.ergebnisse["ML"] = messlauf.ausfuehren(kennung)
            except BaseException as fehler:  # im Test sichtbar machen
                self.fehler.append(repr(fehler))

        self.threads["ML"] = threading.Thread(target=arbeit, daemon=True)
        self.threads["ML"].start()
        for _ in range(2):
            self.bis(lambda: len(self.laufend) == 1 or "ML" in self.ergebnisse, "ein Prozess")
            self.assertEqual(len(self.laufend), 1, (self.ergebnisse, self.fehler))
            name, = self.laufend
            time.sleep(1.5)
            self.frei(name)
            self.bis(lambda name=name: name not in self.laufend, f"{name} fertig")
        self.threads["ML"].join(FRIST_S)
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM messlaeufe WHERE id = ?", (kennung,)).fetchone()
        self.assertEqual(zeile["zustand"], "gruen", dict(zeile))
        self.assertTrue(1300 <= zeile["gewartet_ms"] < 2900, zeile["gewartet_ms"])
        self.assertTrue(1300 <= zeile["dauer_ms"] < 2900, zeile["dauer_ms"])

    def test_s1718_k4_ueber_dem_budget_nacheinander(self):
        """Neun Prozesse, Budget 5: Der Lauf startet mit weniger, nie rechnen mehr als fünf, alle neun werden fertig."""
        self.modell["platforms"]["kern_budget"] = 5
        self.pruefungen["p9"] = pruefung("p9", 9)
        self.lauf("K", self.leer("x"))
        self.steht(1, "K:seriell")
        self.lauf("A", self.leer(*"abcdefghi"), 9)
        self.laufen_bei(4, "A")
        self.frei("K:seriell")
        fertig = set()
        while len(fertig) < 9:
            rest = min(5, 9 - len(fertig))
            self.laufen_bei(rest, "A")
            name = self.von("A")[0]
            self.frei(name)
            self.bis(lambda name=name: name not in self.laufend, f"{name} fertig")
            fertig.add(name)
        self.fertig("K", "A")
        self.assertEqual((len(fertig), self.hoechstens), (9, 5))
        self.assertIn("Ran 9 tests", self.ergebnisse["A"]["ausgabe"])

    def test_s1718_k3_der_aelteste_volle_lauf_bekommt_freie_plaetze_zuerst(self):
        self.modell["platforms"]["kern_budget"] = 4
        self.lauf("alt", self.leer(*"abcdef"), 6, "2026-12-29T10:00:01+00:00")
        self.laufen_bei(4, "alt")
        self.lauf("jung", self.leer("x", "y"), 4, "2026-12-29T10:00:02+00:00")
        self.bis(lambda: self.wartende() == 2, "jung wartet")  # alt wartet auch: Ihm fehlen zwei Plätze
        for erwartet in (1, 2):  # die freien Plätze gehen an den älteren, solange ihm Prozesse fehlen
            vorher = self.von("alt")
            self.frei(vorher[0])
            self.bis(lambda: len(self.von("alt")) == 4 and vorher[0] not in self.von("alt"), f"alt rückt nach ({erwartet})")
            self.assertEqual(self.von("jung"), [])
        self.frei(self.von("alt")[0])  # Gegenfall: Jetzt braucht der ältere den Platz nicht
        self.laufen_bei(1, "jung")
        self.assertEqual(self.hoechstens, 4, "nie über der Grenze")

    def test_s1718_k3_seriell_wartet_auf_alle_parallelen_des_laufs_nicht_auf_andere(self):
        self.lauf("B", self.leer("x"))
        self.steht(1, "B:seriell")
        self.lauf("A", {**self.leer("a", "b"), "test_s.py": 'PARALLEL = "seriell"\n', "test_z.py": 'PARALLEL = "zuletzt"\n'})
        self.laufen_bei(2, "A")
        self.frei("A:test_a.py")
        self.steht(2, "A:test_b.py", "B:seriell")  # Gegenfall: ein paralleler läuft noch, seriell startet nicht
        self.frei("A:test_b.py")
        self.steht(2, "A:test_s.py", "B:seriell")  # neben einem anderen Lauf wie bisher
        self.frei("A:test_s.py")
        self.steht(2, "A:test_z.py", "B:seriell")

    def test_s1718_k4_grosse_lassen_die_reserve_und_keiner_verhungert(self):
        self.lauf("A", self.leer(*"abcdefgh"), 6, "2026-12-29T10:00:01+00:00")
        self.laufen_bei(6, "A")  # Budget 8 minus Reserve 2
        self.lauf("B", self.leer(*"ab"), 4, "2026-12-29T10:00:02+00:00")
        self.bis(lambda: self.wartende() == 1, "B wartet")  # A hat alle sechs
        for name in ("K1", "K2"):
            self.lauf(name, self.leer("x"))
            self.bis(lambda name=name: f"{name}:seriell" in self.laufend, f"{name} in der Reserve")
        self.lauf("K3", self.leer("x"))
        self.bis(lambda: self.wartende() == 2, "B und K3 warten")
        self.assertEqual((self.belegt(), self.von("B")), (8, []))
        self.frei(self.von("A")[0])  # der freie Platz geht an den wartenden großen Lauf, nicht an den dritten kleinen
        self.laufen_bei(1, "B")
        self.assertEqual((self.belegt(), "K3:seriell" in self.laufend), (8, False))
        self.leeren("A", "B", "K1", "K2", "K3")  # keiner verhungert: alle werden fertig
        self.assertEqual(self.hoechstens, 8)

    def leeren(self, *namen):
        def alles_frei():
            for name in list(self.laufend):
                self.frei(name)
            return set(namen) <= set(self.ergebnisse)
        self.bis(alles_frei, f"{namen} fertig")
        self.fertig(*namen)
        self.assertEqual({self.ergebnisse[n]["ergebnis"] for n in namen}, {"gruen"})

    def test_s1718_k3_der_vorrang_wechselt_mitten_im_lauf(self):
        """S-1714 im Einzelstart: Beide laufen mit einem Platz und warten auf den zweiten; der Jüngere bekommt Vorrang und damit den nächsten freien."""
        self.modell["platforms"]["kern_budget"] = 4
        vorrang = threading.Event()
        with mock.patch.object(kernbudget, "VORRANG_S", 0):
            for name in ("X1", "X2", "X3"):
                self.lauf(name, self.leer("x"))
                self.bis(lambda name=name: f"{name}:seriell" in self.laufend, name)
            self.lauf("jung", self.leer("a", "b"), 4, "2026-12-29T10:00:02+00:00", vorrang.is_set)
            self.laufen_bei(1, "jung")
            self.lauf("alt", self.leer("a", "b"), 4, "2026-12-29T10:00:01+00:00")
            self.bis(lambda: self.wartende() == 2, "beide warten")
            self.frei("X1:seriell")
            self.laufen_bei(1, "alt")
            vorrang.set()
            ordner = self.home / "laufzeit" / "kernbudget"

            def vorne():
                with kernbudget._gesperrt(ordner) as db:
                    return kernbudget._schluessel("2026-12-29T10:00:02+00:00", True) in [z[0] for z in db.execute("SELECT rang FROM laeufe")]
            self.bis(vorne, "der Vorrang steht in der Warteschlange")
            self.frei("X2:seriell")
            self.laufen_bei(2, "jung")
            self.assertEqual(len(self.von("alt")), 1)
            self.leeren("X1", "X2", "X3", "jung", "alt")

    def test_s1718_k4_ein_abgeloester_lauf_wartet_nicht_weiter(self):
        with kernbudget.belegen(2, {"platforms": {"kern_budget": 2}}):
            belegung = kernbudget.aktuell()
            with belegung.platz(), belegung.platz():
                with belegung.platz(abbruch=lambda: True) as gewartet:
                    self.assertIsNone(gewartet)


if __name__ == "__main__":
    unittest.main()
