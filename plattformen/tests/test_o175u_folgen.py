"""O175u: Verbund über Transaktionen in der Lücke der Nachweiskette (`kern._verbund`, `kern._luecke_ausgleichen`).

Regel (Auftrag O175u): Jede Ausgleichszeile verbindet ihren Schreibvorgang (Transaktion, ohne Kennung pid) mit den Schreibvorgängen der Zeilen, auf die
sie verweist; alle Zeilen desselben Schreibvorgangs gehören zusammen. Ein Vorgang ist eine Zusammenhangskomponente mit mindestens einer Zeile, die keine
Ausgleichszeile ist. Genau eine → ausgleichen; mehr als eine oder eine fremde Ausgleichszeile → `kette_luecke`, nichts geschrieben.
Die benannten Einzelfälle der Befunde stehen in `tests/test_o175u_befunde.py` (Abnahmetests des Architekten, unverändert). Hier: k1, k2, k4 einzeln und k3
als ein Test mit Fehlerinjektion über zufällige Folgen (fester Seed). Echte Wege: `nachweis.entscheidung_buchen`, `kern.nachweis`, `kern.transaktion`,
`kern._ausgleich_nachholen`, `kern.kette_pruefen`."""
import collections
import contextlib
import io
import random
import sqlite3
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER

import kern
from test_o175_ausgleich import ABBRUCH_ROH, ABBRUCH_TRANSAKTION, REVERTED, O175rTest, _Verbindung

LUECKE = "kette_luecke"  # wörtlich wie in den Tests von O175r


def verweis(e):
    return {"seq": e["seq"], "hash": e["hash"], "art": e["art"], "ergebnis": e["ergebnis"]}


class O175uTest(O175rTest):
    @contextmanager
    def ohne_nachholen(self):
        """Nach der Rücknahme einer Transaktion holt niemand den Ausgleich nach (wie ein Prozess, der nach dem ROLLBACK hart endet)."""
        with mock.patch.object(kern, "_ausgleich_nachholen", lambda ab=None: None):
            yield

    def vorab_und_eigene_zeile(self, art="test.o175u.v"):
        """Eine Transaktion W gleicht die Lücke vorab aus (A in W), schreibt ihre Zeile V und wird zurückgerollt. Liefert (A, V)."""
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(RuntimeError), kern.transaktion() as db:
            v = kern.nachweis(art, {"x": 2}, db=db)
            raise RuntimeError("danach")
        a = next(e for e in self.kette() if e["seq"] == v["seq"] - 1)
        self.assertEqual((a["ergebnis"], a["wie"]["transaktion"]), (REVERTED, v["wie"]["transaktion"]), "A steht in W, unmittelbar vor V")
        return a, v


class O175uVerbund(O175uTest):
    """k1, k4: Ein Ausgleich gehört zum Vorgang, den er ausgleicht. Am alten Stand (O175s) zählte die Zeile V der Transaktion W als zweiter Schreibvorgang,
    darum endete jeder Test hier dort in `kette_luecke` (Positivfälle) oder mit einer anderen Zahl der Schreibvorgänge (Negativfall)."""

    def test_s175u_k1_vorab_ausgleich_verbindet_die_transaktionen(self):
        """T1 (hart beendet) und W (A, V) sind ein Vorgang: Das Nachholen nach der Rücknahme von W nimmt T1 und V zurück und nennt A in `ausgleiche`."""
        t1 = self.abbrechen("test.o175u.t1", ABBRUCH_TRANSAKTION)
        a, v = self.vorab_und_eigene_zeile()
        nach = self.nach(t1)
        self.assertEqual([e["seq"] for e in nach], [a["seq"], v["seq"], v["seq"] + 1], "danach genau eine Ausgleichszeile")
        ausgleich = nach[-1]
        self.assertEqual(ausgleich["ergebnis"], REVERTED)
        self.assertEqual(ausgleich["daten"]["zurueckgenommen"], [verweis(t1), verweis(v)])
        self.assertEqual(ausgleich["daten"]["ausgleiche"], [verweis(a)])
        self.assertEqual(ausgleich["daten"]["kopf"], t1["seq"] - 1)
        self.assertEqual(self.kopf(), (ausgleich["seq"], ausgleich["hash"]))
        self.assertTrue(kern.kette_pruefen()["ok"])
        weg = kern.zurueckgenommen()
        for z in (t1, a, v):
            self.assertIn((z["seq"], z["hash"]), weg)

    def test_s175u_k1_vorab_ausgleich_ohne_nachholen_naechster_nachweis(self):
        """Dasselbe, wenn nach der Rücknahme von W niemand nachholt (W endet hart): Der nächste Nachweis gleicht aus und schreibt DECIDED."""
        t1 = self.abbrechen("test.o175u.t1", ABBRUCH_TRANSAKTION)
        with self.ohne_nachholen():
            a, v = self.vorab_und_eigene_zeile()
        self.assertEqual(kern.kette_pruefen()["fehler"], kern.LUECKE_FEHLER)
        neu = kern.nachweis("test.o175u.danach")
        nach = self.nach(v)
        self.assertEqual([(e["art"], e["ergebnis"]) for e in nach], [("kern.ausgleich", REVERTED), ("test.o175u.danach", "DECIDED")])
        self.assertEqual(nach[0]["daten"]["zurueckgenommen"], [verweis(t1), verweis(v)])
        self.assertEqual(nach[0]["daten"]["ausgleiche"], [verweis(a)])
        self.assertEqual(self.kopf(), (neu["seq"], neu["hash"]))
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s175u_k1_negativ_unabhaengiger_vorgang_neben_dem_verbund(self):
        """Neben dem Verbund aus T1 und W eine Zeile eines dritten Prozesses ohne Ausgleich davor (eigenes BEGIN, hart beendet): zwei Vorgänge, `kette_luecke`,
        nichts geschrieben. Am alten Stand zählte die Weigerung drei Schreibvorgänge (T1, W, der Prozess)."""
        t1 = self.abbrechen("test.o175u.t1", ABBRUCH_TRANSAKTION)
        with self.ohne_nachholen():
            self.vorab_und_eigene_zeile()
        fremd = self.abbrechen("test.o175u.fremd", ABBRUCH_ROH)
        weigerung = self.luecke(t1["seq"], fremd["seq"])
        self.assertEqual((weigerung.daten["schreibvorgaenge"], weigerung.daten["zeilen"], weigerung.daten["ausgleiche"]), (2, 3, 1))
        self.assertEqual(kern._verbund([e for e in self.kette() if e["seq"] >= t1["seq"]])["komponenten"], 2)

    def test_s175u_k4_grund_nennt_alle_transaktionen_nach_seq(self):
        """k4: Umfasst die Komponente mehrere Transaktionen, nennt `daten.transaktion` alle als Liste nach seq ihrer ersten Zeile; kein `pid`."""
        t1 = self.abbrechen("test.o175u.t1", ABBRUCH_TRANSAKTION)
        a, v = self.vorab_und_eigene_zeile()
        ausgleich = self.kette()[-1]
        self.assertEqual(ausgleich["daten"]["grund"], kern.AUSGLEICH_GRUND)
        self.assertEqual(ausgleich["daten"]["transaktion"], [t1["wie"]["transaktion"], v["wie"]["transaktion"]])
        self.assertNotIn("pid", ausgleich["daten"])
        self.assertNotIn(ausgleich["wie"]["transaktion"], ausgleich["daten"]["transaktion"], "der ausgeglichene Vorgang, nicht der Ausgleich")

    def test_s175u_k4_grund_nennt_pid_und_transaktion_als_listen(self):
        """k4: Ein Prozess ohne Kennung (pid) und eine Transaktion in einer Komponente: beide Felder als Liste."""
        t1 = self.abbrechen("test.o175u.roh", ABBRUCH_ROH)
        self.assertNotIn("transaktion", t1["wie"])
        a, v = self.vorab_und_eigene_zeile()
        daten = self.kette()[-1]["daten"]
        self.assertEqual((daten["pid"], daten["transaktion"]), ([t1["wie"]["pid"]], [v["wie"]["transaktion"]]))
        self.assertTrue(kern.kette_pruefen()["ok"])


class O175uGrenze(O175uTest):
    """k2: Keine eigene Grenze für hängende Ausgleichszeilen; `kern.AUSGLEICH_HOECHSTENS` zählt nur die Zeilen des ursprünglichen Vorgangs."""

    @contextmanager
    def commit_scheitert_immer(self):
        """Jedes COMMIT einer Transaktion, die eine Zeile angehängt hat, scheitert (anhaltender Fehler), bis der Block endet."""
        zustand = {}
        echt_verbinden, echt_kopf = kern.verbinden, kern._kopf_setzen

        def kopf_setzen(db, eintrag):
            echt_kopf(db, eintrag)
            zustand["scharf"] = True

        with mock.patch.object(kern, "verbinden", lambda: _Verbindung(echt_verbinden(), zustand)), \
                mock.patch.object(kern, "_kopf_setzen", kopf_setzen), contextlib.redirect_stderr(io.StringIO()):
            yield zustand

    def test_s175u_k2_anhaltender_fehler_keine_dauersperre(self):
        """Fünf Verb-Aufrufe scheitern nacheinander am COMMIT, jeder hinterlässt seine Zeile, seine REFUSED-Zeile und Ausgleichszeilen in derselben Komponente.
        Mit `AUSGLEICH_HOECHSTENS` = 2 sind das weit mehr echte Zeilen als die Grenze, der ursprüngliche Vorgang aber hat eine: Ist die Ursache weg, bucht das
        Verb. Am alten Stand zählte jede Transaktion als eigener Schreibvorgang (`kette_luecke`)."""
        anfang = self.kette()[-1]
        with mock.patch.object(kern, "AUSGLEICH_HOECHSTENS", 2):
            with self.commit_scheitert_immer() as zustand:
                for _ in range(5):
                    self.nein(self.buchen(), "interner_fehler:OperationalError")
            self.assertGreaterEqual(zustand["gescheitert"], 10)
            luecke = self.nach(anfang)
            echte = [e for e in luecke if e["ergebnis"] != REVERTED]
            self.assertGreater(len(echte), kern.AUSGLEICH_HOECHSTENS, "die Folgezeilen liegen über der Grenze")
            self.assertEqual(kern._verbund(luecke)["ursprung"], 1, "der ursprüngliche Vorgang hat eine Zeile")
            self.ok(self.buchen())
        self.assertEqual(self.entscheidungen(), 1)
        ausgleich = next(e for e in self.nach(luecke[-1]) if e["ergebnis"] == REVERTED)
        self.assertEqual(ausgleich["daten"]["zurueckgenommen"], [verweis(e) for e in echte])
        self.assertTrue(kern.kette_pruefen()["ok"])
        self.assertEqual(self.kopf()[0], self.kette()[-1]["seq"])

    def test_s175u_k2_negativ_ursprung_ueber_der_grenze_kette_luecke(self):
        """Der ursprüngliche Vorgang hat mehr Zeilen als die Grenze: `kette_luecke`, die Weigerung nennt `ursprung` (neu in O175u, am alten Stand fehlte das
        Feld); mit genau der Grenze geht es (Gegenprobe)."""
        with mock.patch.object(kern, "AUSGLEICH_HOECHSTENS", 2), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(RuntimeError), kern.transaktion() as db:
                a = kern.nachweis("test.o175u.a", db=db)
                kern.nachweis("test.o175u.b", db=db)
                raise RuntimeError("danach")
            self.assertEqual(self.nach(a)[-1]["ergebnis"], REVERTED, "Gegenprobe: zwei Zeilen gehen")
            with self.assertRaises(RuntimeError), kern.transaktion() as db:
                c = kern.nachweis("test.o175u.c", db=db)
                kern.nachweis("test.o175u.d", db=db)
                e = kern.nachweis("test.o175u.e", db=db)
                raise RuntimeError("danach")
            weigerung = self.luecke(c["seq"], e["seq"])
        self.assertEqual((weigerung.daten["ursprung"], weigerung.daten["zeilen"], weigerung.daten["schreibvorgaenge"]), (3, 3, 1))

    def test_s175u_k2_keine_grenze_fuer_haengende_ausgleichszeilen(self):
        """Die Konstante der O175s-Grenze gibt es nicht mehr; 24 hängende Ausgleichszeilen (über der früheren 16) werden ausgeglichen."""
        self.assertFalse(hasattr(kern, "AUSGLEICH_HAENGEND_HOECHSTENS"))
        with self.ohne_nachholen(), self.assertRaises(RuntimeError), kern.transaktion() as db:
            t = kern.nachweis("test.o175u.t", db=db)
            raise RuntimeError("danach")
        echt = kern._kopf_setzen

        def kopf_setzen(db, eintrag):
            if eintrag["ergebnis"] == REVERTED:
                raise sqlite3.OperationalError("disk I/O error")
            return echt(db, eintrag)
        with mock.patch.object(kern, "_kopf_setzen", kopf_setzen), contextlib.redirect_stderr(io.StringIO()):
            for _ in range(24):
                kern._ausgleich_nachholen()
        haengend = self.nach(t)
        self.assertEqual([e["ergebnis"] for e in haengend], [REVERTED] * 24)
        neu = kern.nachweis("test.o175u.danach")
        ausgleich = self.nach(haengend[-1])[0]
        self.assertEqual(ausgleich["daten"]["ausgleiche"], [verweis(e) for e in haengend])
        self.assertEqual(ausgleich["daten"]["zurueckgenommen"], [verweis(t)])
        self.assertEqual(self.kopf(), (neu["seq"], neu["hash"]))
        self.assertTrue(kern.kette_pruefen()["ok"])


# --- k3: Fehlerinjektion über Folgen ----------------------------------------------------------------------------------------------------------------------

SEED = 20261216
FOLGEN = 400  # Zahl der Folgen (gemessen rund 20 s); die Firma wird alle NEU_NACH Folgen frisch angelegt, damit das Lesen der Kette nicht quadratisch wächst
NEU_NACH = 25
SCHRITTE = ("buchen", "nachweis", "transaktion_ausnahme", "nachholen")
STELLEN = ("anhaengen", "kopf", "commit", "commit_wirkt")  # commit_wirkt: das COMMIT läuft, meldet danach aber einen Fehler
ARTEN = ("verb", "ausgleich", "refused")  # Art der Transaktion nach ihrer Zeile: Verb (DECIDED), Ausgleich (REVERTED), REFUSED-Zeile
UNABHAENGIG = ("db_zurueckgesetzt", "zwei_abbrueche")


def art_der_zeile(eintrag):
    return {REVERTED: "ausgleich", "REFUSED": "refused"}.get(eintrag.get("ergebnis"), "verb")


def schluessel(e):
    """Schreibvorgang einer Zeile, unabhängig von `kern._schreibvorgang` nachgebaut: Transaktion, ohne Kennung pid, ohne pid die Zeile."""
    wie = e.get("wie") or {}
    if wie.get("transaktion"):
        return ("t", wie["transaktion"])
    if "pid" in wie:
        return ("p", wie["pid"])
    return ("z", e["seq"])


def komponenten(luecke):
    """Orakel des Tests für den Verbund (Suche in die Breite, nicht `kern._verbund`): Liste der Komponenten, je eine Liste von Zeilen."""
    je_seq = {e["seq"]: e for e in luecke}
    nachbarn = collections.defaultdict(set)
    for e in luecke:
        nachbarn[schluessel(e)].add(schluessel(e))
        if e["ergebnis"] == REVERTED:
            for z in (e["daten"].get("zurueckgenommen") or []) + (e["daten"].get("ausgleiche") or []):
                ziel = je_seq.get(z.get("seq"))
                if ziel is not None and ziel["hash"] == z.get("hash") and ziel["seq"] < e["seq"]:
                    nachbarn[schluessel(e)].add(schluessel(ziel))
                    nachbarn[schluessel(ziel)].add(schluessel(e))
    gesehen, ergebnis = set(), []
    for start in nachbarn:
        if start in gesehen:
            continue
        teil, offen = set(), [start]
        while offen:
            s = offen.pop()
            if s not in teil:
                teil.add(s)
                offen.extend(nachbarn[s] - teil)
        gesehen |= teil
        ergebnis.append([e for e in luecke if schluessel(e) in teil])
    return ergebnis


class Stoerung:
    """Fehlerinjektion: `profil` {(stelle, art): Wahrscheinlichkeit}; `committet` {(seq, hash)} aller Zeilen, deren Transaktion wirklich committet hat."""

    def __init__(self):
        self.profil, self.rng, self.getroffen, self.committet = {}, random.Random(0), set(), set()

    def trifft(self, stelle, art):
        p = self.profil.get((stelle, art), 0)
        if p and self.rng.random() < p:
            self.getroffen.add((stelle, art))
            return True
        return False


class _Leitung:
    """Verbindung, an deren COMMIT die Störung greift und die mitschreibt, welche Zeilen ihre Transaktion trägt (Kopf gesetzt) und ob sie committet."""

    def __init__(self, db, stoerung):
        self._db, self._s, self.zeilen = db, stoerung, []

    def execute(self, sql, *argumente):
        befehl = sql.strip().upper() if isinstance(sql, str) else ""
        if befehl.startswith("BEGIN") or befehl == "ROLLBACK":
            self.zeilen = []
        elif befehl == "COMMIT":
            art = art_der_zeile(self.zeilen[-1]) if self.zeilen else None
            if art and self._s.trifft("commit", art):
                raise sqlite3.OperationalError("disk I/O error (Fehlerinjektion vor dem COMMIT)")
            ergebnis = self._db.execute(sql, *argumente)
            self._s.committet.update((e["seq"], e["hash"]) for e in self.zeilen)
            self.zeilen = []
            if art and self._s.trifft("commit_wirkt", art):
                raise sqlite3.OperationalError("disk I/O error (Fehlerinjektion nach dem COMMIT)")
            return ergebnis
        return self._db.execute(sql, *argumente)

    def __getattr__(self, name):
        return getattr(self._db, name)


class O175uFolgen(O175uTest):
    """k3 (Entscheidung Architekt): EIN Test mit Fehlerinjektion über zufällige Folgen statt weiterer Einzelfälle. Je Folge 1 bis 6 Aufrufe aus SCHRITTE,
    Störungen an STELLEN für Verb-, Ausgleichs- und REFUSED-Transaktionen (ARTEN), danach ist die Ursache behoben und es gelten (a) bis (c) aus dem Auftrag.
    Am alten Stand (O175s) endete jede Folge mit zwei Transaktionen in einer Komponente (Befund 1 und 2) in `kette_luecke`, darum ist er dort rot.
    Nachstellen: Seed und Nummer stehen in jeder Meldung; `NUMMERN` auf die eine Nummer setzen."""
    NUMMERN = range(FOLGEN)

    def test_s175u_k3_folgen_mit_fehlerinjektion(self):
        s = Stoerung()
        zaehler = collections.Counter()
        echt_verbinden, echt_kopf, echt_anhaengen = kern.verbinden, kern._kopf_setzen, kern._zeile_anhaengen

        def kopf_setzen(db, eintrag):
            if s.trifft("kopf", art_der_zeile(eintrag)):
                raise sqlite3.OperationalError("database is locked (Fehlerinjektion am Kopf)")
            echt_kopf(db, eintrag)
            if isinstance(db, _Leitung):
                db.zeilen.append(eintrag)

        def anhaengen(eintrag):
            if s.trifft("anhaengen", art_der_zeile(eintrag)):
                raise OSError("Platte voll (Fehlerinjektion beim Anhängen)")
            echt_anhaengen(eintrag)

        with mock.patch.object(kern, "verbinden", lambda: _Leitung(echt_verbinden(), s)), mock.patch.object(kern, "_kopf_setzen", kopf_setzen), \
                mock.patch.object(kern, "_zeile_anhaengen", anhaengen), contextlib.redirect_stderr(io.StringIO()):
            for lauf, nummer in enumerate(self.NUMMERN):
                if lauf and lauf % NEU_NACH == 0:
                    self.setUp()  # frische Firma (eigene Cleanups); die Störung ist zwischen den Folgen aus
                    s.committet = set()
                if not s.committet:
                    s.committet = {(e["seq"], e["hash"]) for e in self.kette() if e["seq"] <= self.kopf()[0]}
                rng = random.Random(f"{SEED}-{nummer}")
                folge = [rng.choice(SCHRITTE) for _ in range(rng.randint(1, 6))]
                profil = {(st, art): rng.choice((0.5, 1.0)) for st in STELLEN for art in ARTEN if rng.random() < 0.4}
                unabhaengig = rng.choice(UNABHAENGIG) if rng.random() < 0.15 else ""
                beschreibung = f"Seed {SEED}, Folge {nummer}: {folge}, Störungen {sorted(profil.items())}, unabhängig {unabhaengig or '-'}"
                try:
                    self.folge(s, rng, folge, profil, nummer, zaehler)
                    if unabhaengig:
                        self.unabhaengig(s, unabhaengig, nummer)
                        zaehler[unabhaengig] += 1
                except Exception as fehler:
                    raise AssertionError(f"{beschreibung}: {type(fehler).__name__}: {fehler}") from fehler
        if self.NUMMERN != range(FOLGEN):
            return
        # Die Folgen decken, was sie sollen: jede Stelle je Art einmal gestört, genug Lücken mit einem Vorgang aus mehreren Transaktionen.
        self.assertEqual(s.getroffen, {(st, art) for st in STELLEN for art in ARTEN}, "jede Stelle für jede Art der Transaktion gestört")
        self.assertGreaterEqual(zaehler["ein_vorgang"], 100, zaehler)
        self.assertGreaterEqual(zaehler["mehrere_transaktionen"], 10, zaehler)
        self.assertGreaterEqual(zaehler["haengend_ab_3"], 10, zaehler)
        self.assertGreaterEqual(zaehler["db_zurueckgesetzt"] + zaehler["zwei_abbrueche"], 30, zaehler)
        self.assertEqual(zaehler["mehrere_vorgaenge_in_folge"], 0, "ohne unabhängigen Schreiber verbindet jede Folge ihre Lücke")

    def schritt(self, art, marke):
        if art == "buchen":
            self.buchen()  # das Verb antwortet immer, auch REFUSED
        elif art == "nachweis":
            with contextlib.suppress(Exception):
                kern.nachweis(f"test.o175u.folge.{marke}", {"marke": marke})
        elif art == "transaktion_ausnahme":
            with contextlib.suppress(Exception), kern.transaktion() as db:
                kern.nachweis(f"test.o175u.folge.{marke}", {"marke": marke}, db=db)
                raise RuntimeError("danach")
        else:
            kern._ausgleich_nachholen()

    def unveraendert(self, s, wann):
        """(a): Jede committete Zeile steht in der Kette und wird nie zurückgenommen (gegen die mitgeführte Liste, nicht gegen den Kopf)."""
        kette = self.kette()
        da = {(e["seq"], e["hash"]) for e in kette}
        self.assertEqual(s.committet - da, set(), f"{wann}: committete Zeilen fehlen in der Kette")
        self.assertEqual(s.committet & kern.zurueckgenommen(kette), set(), f"{wann}: committete Zeile REVERTED")

    def folge(self, s, rng, folge, profil, nummer, zaehler):
        s.profil, s.rng = profil, rng
        for i, art in enumerate(folge):
            self.schritt(art, f"{nummer}.{i}")
        s.profil = {}  # Ursache behoben
        self.unveraendert(s, "vor dem Beheben")
        kopf, kette = self.kopf(), self.kette()
        luecke = [e for e in kette if e["seq"] > kopf[0]]
        teile = komponenten(luecke)
        vorgaenge = [t for t in teile if any(e["ergebnis"] != REVERTED for e in t)]
        if not luecke:
            zaehler["ohne_luecke"] += 1
            neu = kern.nachweis(f"test.o175u.folge.{nummer}.heil")
            self.assertEqual(self.nach(kette[-1]), [neu], "ohne Lücke kein Ausgleich")
        elif len(teile) == 1 and len(vorgaenge) == 1:
            # (b) genau ein Vorgang: der nächste Nachweis gleicht aus (REVERTED + DECIDED), kein kette_luecke
            echte = [e for e in luecke if e["ergebnis"] != REVERTED]
            haengend = [e for e in luecke if e["ergebnis"] == REVERTED]
            zaehler["ein_vorgang"] += 1
            zaehler["mehrere_transaktionen"] += len({schluessel(e) for e in echte}) > 1
            zaehler["haengend_ab_3"] += len(haengend) >= 3
            neu = kern.nachweis(f"test.o175u.folge.{nummer}.heil")
            nach = self.nach(kette[-1])
            self.assertEqual([(e["art"], e["ergebnis"]) for e in nach], [("kern.ausgleich", REVERTED), (neu["art"], "DECIDED")])
            self.assertEqual(nach[0]["daten"]["zurueckgenommen"], [verweis(e) for e in echte])
            self.assertEqual(nach[0]["daten"].get("ausgleiche", []), [verweis(e) for e in haengend])
        else:
            # Mehr als ein Vorgang ohne unabhängigen Schreiber kommt nicht vor (gezählt und oben geprüft); gilt aber die Regel, dann kette_luecke.
            zaehler["mehrere_vorgaenge_in_folge"] += 1
            self.verweigert(s, len(vorgaenge))
            self.reparieren(kopf[0])
            kern.nachweis(f"test.o175u.folge.{nummer}.heil")
        self.assertTrue(kern.kette_pruefen()["ok"], kern.kette_pruefen())
        letzte = self.kette()[-1]
        self.assertEqual(self.kopf(), (letzte["seq"], letzte["hash"]), "Kopf = Kettenende")
        self.unveraendert(s, "nach dem Beheben")

    def verweigert(self, s, vorgaenge):
        """(c): `kette_luecke`, nichts geschrieben (keine Zeile, auch keine REFUSED-Zeile, kein Ausgleich, Kopf gleich), auch über das Verb und das Nachholen."""
        kette, kopf = kern.nachweis_pfad().read_bytes(), self.kopf()
        with self.assertRaises(kern.Verweigert) as weigerung:
            kern.nachweis("test.o175u.folge.unabhaengig")
        self.assertEqual(weigerung.exception.grund, LUECKE)
        self.assertEqual(weigerung.exception.daten["schreibvorgaenge"], vorgaenge)
        self.assertEqual(self.nein(self.buchen(), LUECKE)["grund"], LUECKE)
        kern._ausgleich_nachholen()
        self.assertEqual(kern.nachweis_pfad().read_bytes(), kette, "nichts geschrieben")
        self.assertEqual(self.kopf(), kopf)
        self.assertEqual(kern.kette_pruefen()["fehler"], kern.LUECKE_FEHLER)
        self.unveraendert(s, "bei kette_luecke")

    def reparieren(self, bis):
        """Reparatur von Hand (wie OFFEN O175r-1): die Zeilen ohne Commit hinter dem Kopf entfernen. Nur der Test, nie der Kern."""
        pfad = kern.nachweis_pfad()
        behalten = [z for z in pfad.read_text(encoding="utf-8").split("\n") if z and kern.json.loads(z)["seq"] <= bis]
        pfad.write_text("".join(z + "\n" for z in behalten), encoding="utf-8")

    def db_kopie(self, name):
        ziel_pfad = kern.home() / f"o175u-{name}.sqlite"
        ziel_pfad.unlink(missing_ok=True)
        with kern.lesen() as db:
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            ziel = sqlite3.connect(ziel_pfad)
            try:
                db.backup(ziel)
                ziel.execute("PRAGMA journal_mode=DELETE")
            finally:
                ziel.close()
        return ziel_pfad

    def db_einspielen(self, quelle):
        """Die Datei der Datenbank von Hand ersetzen, ohne `sicherung wiederherstellen` (wie O175r k3b)."""
        with kern.lesen() as db:
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        kern.db_pfad().write_bytes(quelle.read_bytes())
        for rest in ("-wal", "-shm"):
            Path(str(kern.db_pfad()) + rest).unlink(missing_ok=True)

    def unabhaengig(self, s, art, nummer):
        """(c) Zwei unabhängige Vorgänge: `kette_luecke`, nichts geschrieben; danach Reparatur von Hand, die Kette ist wieder heil."""
        if art == "db_zurueckgesetzt":  # DB von Hand auf einen alten Stand, dahinter zwei committete Buchungen
            alt = self.db_kopie("alt")
            self.ok(self.buchen())
            self.ok(self.buchen())
            neu = self.db_kopie("neu")
            self.db_einspielen(alt)
            self.verweigert(s, 2)
            self.db_einspielen(neu)  # Reparatur: der Stand nach den Buchungen
        else:  # zwei hart beendete Prozesse ohne Kennung (eigenes BEGIN wie ABBRUCH_ROH), keiner gleicht den anderen aus
            kopf = self.kopf()[0]
            for i in range(2):
                db = kern.verbinden()
                try:
                    db.execute("BEGIN IMMEDIATE")
                    with mock.patch.object(kern.os, "getpid", return_value=4_000_000 + 2 * nummer + i):
                        kern.nachweis(f"test.o175u.folge.hart{i}", {"i": i}, db=db)
                    db.execute("ROLLBACK")
                finally:
                    db.close()
            self.verweigert(s, 2)
            self.reparieren(kopf)
        self.assertTrue(kern.kette_pruefen()["ok"])
        self.unveraendert(s, "nach der Reparatur")


class O175uDoku(unittest.TestCase):
    """k2, k6: CHANGELOG O175u ganz oben, OFFEN Abschnitt O175u (O175-4 stimmt wieder, O175s-2 erledigt), SCHNITTSTELLEN O175u ersetzt O175s."""

    @staticmethod
    def abschnitt(datei, kopf):
        return (PLATTFORMEN_ORDNER / datei).read_text(encoding="utf-8").split(f"## {kopf} ", 1)[1].split("\n## ", 1)[0]

    def test_s175u_k6_schnittstellen(self):
        """CHANGELOG und OFFEN prüft internes Dokument."""
        schnitt = self.abschnitt("SCHNITTSTELLEN.md", "O175u")
        for teil in ("`kern._verbund`", "Zusammenhangskomponente", "`kette_luecke`", "`ursprung`", "`schreibvorgaenge`", "`kern.AUSGLEICH_HOECHSTENS`",
                     "`kern.AUSGLEICH_HAENGEND_HOECHSTENS`", "`daten.transaktion`", "ersetzt"):
            with self.subTest(schnittstellen=teil):
                self.assertIn(teil, schnitt)
        self.assertIn("Stand O175u", self.abschnitt("SCHNITTSTELLEN.md", "O175s"), "die O175s-Formulierung verweist auf O175u")


if __name__ == "__main__":
    unittest.main()
