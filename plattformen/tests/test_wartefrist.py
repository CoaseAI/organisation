"""S-735 (Z-38 A-k21, H-17; F-127, Nachbesserung AS-362): Ein Aufrufer im Betrieb wertet bei_ablauf aus. Der Takt (`takt._wartefrist_auswerten`, je
Durchgang nach `_mensch_erinnern`) liest, was auf einen Menschen wartet (`menschwarten.liste`), und tut nach Ablauf der Frist eines Wartezustands genau einmal,
was bei_ablauf nennt: wecken eine Kenntnis an den Wartenden, eskalieren eine Eskalation an die nächste Stelle (Gruender: Stab, E1 und E2; Architekt: zweite Meldung
an ihn, E-31). Vor Ablauf nichts. Außenschritte in anfrage mit Zeile je Bediener bleiben bei `_aussen_frist` (A4).
S-763: Story, Ziel und Planung in wartet_mensch eskalieren nicht an den Stab, sondern an das Sparring (D-6; `tests/test_s763_wartet_mensch_sparring.py`).

Die Uhr ist `kern.jetzt`, gestellt im Test (`test_staffel.Uhr`). Der Schalter `wartefrist_auswerten` ist seit S-1199 ausgeliefert ein; das Testmodell führt ihn
nicht, die Positivtests schalten ihn in der Fixture ein (laufzeit/modell.json), die Negativtests zeigen, dass aus aus bleibt und kein Agentenweg ihn setzt. Die Durchgänge laufen ohne fällige
Arbeit (`faellige_arbeit` leer), damit kein Lauf und keine Sitzung startet. Jeder Test ist am Stand vor S-735 rot: Dort gibt es `wartefrist_ein`,
`_wartefrist_auswerten` und den Schlüssel in plattformschalter.py nicht, und keine Nachricht mit Vorgang `wartefrist:` entsteht.

Dateiname in test_[k-z]*.py (Suite org-plattform-2)."""
import copy
import importlib
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, kleines_modell, schreibe_json
from test_staffel import Uhr

import kern
import bus
import eskalation
import is_alive
import menschwarten
import plattformschalter
import profile
import sitzung
import takt
import uebergaenge
import uebergaenge_warten

STAB = kern.STAB_AGENT
SPARRING = "sparring"  # S-763: nächste Stelle, wenn eine Story, ein Ziel oder eine Planung in wartet_mensch auf Gruender wartet
ARCHITEKT = "unternehmensarchitekt"
WM = menschwarten.STATUS
NOTIZ = "info.system.notice"
ESKALATION = "escalation.raise"
ROLLE_WECKEN = "wartefrist_rolle_wecken"  # RS-11: wie `takt.WARTEFRIST_ROLLE_WECKEN_SCHALTER` und `plattformschalter.ROLLE_WECKEN`


class Grundlage(Uhr, FirmaTest):
    def setUp(self):
        super().setUp()
        self.uhr_stellen()

    def vor(self, minuten):
        return (kern.jetzt() - timedelta(minutes=minuten)).isoformat(timespec="seconds")

    def sql(self, text, werte=()):
        with kern.transaktion() as db:
            db.execute(text, werte)

    def eintrag(self, kennung, ebene="story", status=WM, alt=0):
        self.sql("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, team, ersteller, erstellt, geaendert) "
                 "VALUES (?, ?, 'f', 'w', 'z', 'k', 'q', ?, 'A1', 'a1-po', ?, ?)", (kennung, ebene, status, self.vor(alt), self.vor(alt)))

    def planung(self, kennung="PL-1", alt=0):
        self.sql("INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES (?, ?, 2, 'mensch:gruender', ?, ?)",
                 (kennung, WM, self.vor(alt), self.vor(alt)))

    def aussenschritt(self, kennung="AS-1", alt=0, status="anfrage", bediener="gruender", bezug="Z-9"):
        self.sql("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                 "VALUES (?, 'probe', ?, 'z', 'e', ?, '', '[]', '', ?, 'a1-po', ?)", (kennung, bezug, bediener, status, self.vor(alt)))
        if status == "in_arbeit":
            self.sql("UPDATE aussenschritte SET begonnen = ? WHERE id = ?", (self.vor(alt), kennung))

    def freigabe(self, kennung="A-1", alt=0, status="offen"):
        self.sql("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) "
                 "VALUES (?, 'aktion', '{}', 'w', 'w', 'r', 'r', 'n', 'a1-po', ?, ?)", (kennung, status, self.vor(alt)))

    def termin(self, kennung="T-1", teilnehmer=("a1-po", "gruender"), alt=0, status="angefragt"):
        self.sql("INSERT INTO termine (id, thema, story, runden, teilnehmer, zeitpunkt, verschiebungen, status, von, erstellt) "
                 "VALUES (?, 't', 'S-9', 6, ?, ?, 0, ?, 'a1-po', ?)", (kennung, json.dumps(list(teilnehmer)), self.vor(alt), status, self.vor(alt)))

    def schalten(self, wert):
        modell = kleines_modell()
        modell["platforms"][takt.WARTEFRIST_SCHALTER] = wert
        schreibe_json(self.home / "laufzeit" / "modell.json", modell)

    def mit_schalter(self, wert):
        m = kern.modell()
        return {**m, "platforms": {**m["platforms"], takt.WARTEFRIST_SCHALTER: wert}}

    def auswerten(self, m=None):
        return takt._wartefrist_auswerten(m if m is not None else kern.modell())

    def durchgang(self):
        """Ein echter Durchgang des Takts, ohne fällige Arbeit: Es startet kein Lauf und keine Sitzung."""
        with mock.patch.object(takt, "faellige_arbeit", return_value=([], [])):
            return self.ok(takt.einmal(max_parallel=1))

    def post(self):
        """Nachrichten zu den Vorgängen dieser Story als (von, an, code, vorgang)."""
        with kern.lesen() as db:
            return [(z["von"], z["an"], z["code"], z["vorgang"]) for z in db.execute(
                "SELECT von, an, code, vorgang FROM nachrichten WHERE substr(vorgang, 1, ?) = ? ORDER BY rowid", (len(takt.WARTEFRIST_MARKE), takt.WARTEFRIST_MARKE))]

    def marken(self):
        with kern.lesen() as db:
            return sorted(z[0] for z in db.execute("SELECT schluessel FROM takt_versuche") if z[0].startswith(takt.WARTEFRIST_MARKE))

    def gemeldet(self):
        return [(e["daten"]["id"], e["daten"]["zustand"], e["daten"]["bei_ablauf"], e["daten"]["an"]) for e in self.kette()
                if e["art"] == "takt.wartefrist_gemeldet" and e["ergebnis"] == "DECIDED"]

    def verweigert(self):
        return [(e["daten"]["id"], e["daten"]["grund"]) for e in self.kette() if e["art"] == "takt.wartefrist_gemeldet" and e["ergebnis"] == "REFUSED"]

    def eskalationen(self):
        with kern.lesen() as db:
            return [(z["gegenstand"], z["grund"]) for z in db.execute("SELECT gegenstand, grund FROM eskalationen WHERE ende = '' ORDER BY rowid")]


class Ein(Grundlage):
    """k1 mit eingeschaltetem Schalter (nur in der Fixture)."""

    def setUp(self):
        super().setUp()
        self.schalten({"ein": True})

    def drei_fristen(self, fehlt=0):
        """Termin angefragt (60, wecken), Freigabe offen (700, eskalieren), Story in wartet_mensch (1440, eskalieren), je `fehlt` Minuten vor Ablauf."""
        self.termin(alt=60 - fehlt)
        self.freigabe(alt=700 - fehlt)
        self.eintrag("S-1", alt=1440 - fehlt)

    # S-763 (geänderte Testerwartung): Die Story in wartet_mensch eskaliert an das Sparring, nie an den Stab (D-6); Freigabe und Termin unverändert.
    ERWARTET = [("takt", SPARRING, ESKALATION, f"wartefrist:S-1:{WM}"), ("takt", STAB, ESKALATION, "wartefrist:A-1:offen"),
                ("takt", "gruender", NOTIZ, "wartefrist:T-1:angefragt")]

    def test_s735_pflicht_vor_ablauf_keine_nachricht(self):
        """Pflichttest 1: injizierte Uhr eine Minute vor Ablauf, dann genau zum Ablauf. Vorher keine Nachricht, keine Marke, kein Nachweis."""
        self.drei_fristen(fehlt=1)
        for _ in range(2):
            self.durchgang()
        self.assertEqual((self.post(), self.marken(), self.gemeldet()), ([], [], []))
        self.um(1)
        self.durchgang()
        self.assertEqual(sorted(self.post()), sorted(self.ERWARTET))

    def test_s735_pflicht_wecken_an_den_warteten_ueber_den_takt(self):
        """Pflichttest 2: Termin angefragt, nach 60 Minuten genau eine Kenntnis an Gruender (den Warteten), keine Eskalation; im nächsten Durchgang keine zweite."""
        self.termin(alt=60)
        for _ in range(3):
            self.durchgang()
        self.assertEqual(self.post(), [("takt", "gruender", NOTIZ, "wartefrist:T-1:angefragt")])
        self.assertEqual(self.gemeldet(), [("T-1", "angefragt", "wecken", "gruender")])
        self.assertEqual(self.marken(), ["wartefrist:T-1:angefragt"])
        self.assertEqual(self.eskalationen(), [])

    def test_s735_pflicht_eskalieren_an_die_naechste_stelle_ueber_den_takt(self):
        """Pflichttest 3: Freigabe offen (E1) und Story in wartet_mensch warten auf Gruender; nach Ablauf je genau eine Eskalation an die nächste Stelle, keine an
        Gruender. S-763 (geänderte Testerwartung): Für die Freigabe ist das der Stab, für die Story in wartet_mensch das Sparring (nie der Stab, D-6)."""
        self.freigabe(alt=700)
        self.eintrag("S-1", alt=1440)
        for _ in range(3):
            self.durchgang()
        self.assertEqual(sorted(self.post()), sorted(self.ERWARTET[:2]))
        self.assertEqual(sorted(self.gemeldet()), [("A-1", "offen", "eskalieren", STAB), ("S-1", WM, "eskalieren", SPARRING)])
        self.assertEqual(sorted(self.eskalationen()), [("A-1", takt.WARTEFRIST_GRUND), ("S-1", takt.WARTEFRIST_GRUND)])

    def test_s735_pflicht_negativ_ohne_auswertung_im_takt_keine_nachricht(self):
        """Pflichttest 5: Ist der Aufruf im Takt entfernt, entsteht nach Ablauf nichts; die Pflichttests 2 und 3 werden damit rot. Mit ihm entsteht es."""
        self.drei_fristen()
        with mock.patch.object(takt, "_wartefrist_auswerten", return_value=[]) as entfernt:
            self.durchgang()
        entfernt.assert_called_once()
        self.assertEqual((self.post(), self.marken(), self.gemeldet()), ([], [], []))
        self.durchgang()
        self.assertEqual(sorted(self.post()), sorted(self.ERWARTET))

    def test_s735_pflicht_aussen_anfrage_mit_zeile_je_bediener_nichts_zusaetzlich(self):
        """Pflichttest 6: Außenschritte in anfrage mit Zeile je Bediener (Gruender, Architekt) wertet `_aussen_frist` aus (E-31). S-735 sendet nichts dazu."""
        self.aussenschritt("AS-1", bediener="gruender")
        self.aussenschritt("AS-2", bediener=ARCHITEKT)
        self.durchgang()
        self.um(1440)
        self.durchgang()
        with kern.lesen() as db:
            stab = db.execute("SELECT COUNT(*) FROM nachrichten WHERE vorgang = 'aussen_frist:AS-1' AND an = ? AND code = ?", (STAB, ESKALATION)).fetchone()[0]
        self.assertEqual(stab, 1, "die Frist von AS-1 wertet `_aussen_frist` aus")
        self.assertEqual((self.post(), self.marken(), self.gemeldet(), self.verweigert()), ([], [], [], []))

    def test_s735_ziel_und_planung_eskalieren_an_den_stab(self):
        """S-763 (geänderte Testerwartung, Name unverändert): Ziel und Planung in wartet_mensch (700, eskalieren) eskalieren an das Sparring, nicht an den
        Stab (D-6); vor Ablauf nichts."""
        self.eintrag("Z-1", "ziel", alt=699)
        self.planung(alt=699)
        self.assertEqual(self.auswerten(), [])
        self.um(1)
        self.assertEqual(sorted((g["id"], g["an"]) for g in self.auswerten()), [("PL-1", SPARRING), ("Z-1", SPARRING)])
        self.assertEqual(sorted(self.post()), [("takt", SPARRING, ESKALATION, f"wartefrist:PL-1:{WM}"), ("takt", SPARRING, ESKALATION, f"wartefrist:Z-1:{WM}")])

    def test_s735_aussen_in_arbeit_gruender_an_den_stab_architekt_zweite_meldung(self):
        """Außenschritt in_arbeit (700, eskalieren): Wartet er auf Gruender, an den Stab; wartet er auf den Architekten, nie an den Stab, eine zweite Meldung an ihn."""
        self.aussenschritt("AS-1", alt=700, status="in_arbeit", bediener="gruender")
        self.aussenschritt("AS-2", alt=700, status="in_arbeit", bediener=ARCHITEKT)
        self.auswerten()
        self.assertEqual(sorted(self.post()), [("takt", STAB, ESKALATION, "wartefrist:AS-1:in_arbeit"), ("takt", ARCHITEKT, NOTIZ, "wartefrist:AS-2:in_arbeit")])
        self.assertEqual(sorted(self.gemeldet()), [("AS-1", "in_arbeit", "eskalieren", STAB), ("AS-2", "in_arbeit", "eskalieren", ARCHITEKT)])
        self.assertEqual(self.eskalationen(), [("Z-9", takt.WARTEFRIST_GRUND)], "Gegenstand ist der Bezug (Nachbesserung S-735, Befund 1 der zweiten Prüfung)")

    def test_s735_termin_laeuft_e2_und_wecken_beim_architekten(self):
        """E2: Laufender Termin (120, eskalieren) mit Gruender und Architekt: Eskalation an den Stab, zweite Meldung an den Architekten. Ein Termin, der auf den
        Architekten wartet (angefragt, wecken), bekommt nur eine Kenntnis."""
        self.termin("T-1", teilnehmer=("a1-po", "gruender", ARCHITEKT), alt=120, status="laeuft")
        self.termin("T-2", teilnehmer=(ARCHITEKT,), alt=60)
        self.auswerten()
        self.assertEqual(sorted(self.post()), sorted([("takt", ARCHITEKT, NOTIZ, "wartefrist:T-1:laeuft"), ("takt", ARCHITEKT, NOTIZ, "wartefrist:T-2:angefragt"),
                                                      ("takt", STAB, ESKALATION, "wartefrist:T-1:laeuft")]))
        self.assertEqual(self.eskalationen(), [("T-1", takt.WARTEFRIST_GRUND)])

    def test_s735_negativ_ohne_naechste_stelle_verweigert_einmal(self):
        """S-765 (geänderte Testerwartung, Wert des Gründers zu F7 gesetzt, Gruender 11.12.2026; Name unverändert): Wartet ein laufender Termin nur auf das
        Sparring, ist die nächste Stelle jetzt der Stab: genau eine Eskalation an ihn, kein empfaenger_fehlt. Negativtest behalten (Antwort 3): Wartet er auf
        einen Menschen ohne Eintrag in `naechste_stelle` (unbekannter Wartender), ist keine Stelle belegt: REFUSED empfaenger_fehlt, einmal, ohne Nachricht."""
        self.termin("T-1", teilnehmer=("a1-po", "sparring"), alt=120, status="laeuft")
        self.assertEqual([(g["id"], g["an"]) for g in self.auswerten()], [("T-1", STAB)])
        self.assertEqual(self.auswerten(), [])
        self.assertEqual((self.post(), self.verweigert()), ([("takt", STAB, ESKALATION, "wartefrist:T-1:laeuft")], []))
        self.termin("T-2", teilnehmer=("a1-po", "beirat"), alt=120, status="laeuft")
        with mock.patch.object(kern, "MENSCHEN", (*kern.MENSCHEN, "beirat")):
            for _ in range(2):
                self.assertEqual(self.auswerten(), [])
        self.assertEqual(self.post(), [("takt", STAB, ESKALATION, "wartefrist:T-1:laeuft")])
        self.assertEqual(self.verweigert(), [("T-2", "empfaenger_fehlt")])

    def test_s735_einmal_je_eintritt_in_den_zustand(self):
        """Die Marke hält die Meldung einmal; verlässt die Freigabe den Zustand, fällt sie, und beim nächsten Eintritt meldet der Takt neu."""
        self.freigabe(alt=700)
        self.auswerten()
        self.auswerten()
        self.assertEqual([p[3] for p in self.post()], ["wartefrist:A-1:offen"])
        self.sql("UPDATE freigaben SET status = 'erteilt' WHERE id = 'A-1'")
        self.auswerten()
        self.assertEqual(self.marken(), [])
        self.sql("UPDATE freigaben SET status = 'offen' WHERE id = 'A-1'")
        self.auswerten()
        self.assertEqual([(p[1], p[3]) for p in self.post()], [(STAB, "wartefrist:A-1:offen")] * 2)
        self.assertEqual(self.marken(), ["wartefrist:A-1:offen"])

    def test_s735_frist_ruht_in_der_pause(self):
        """Die Zeit zählt `fristuhr.verstrichen_min`: Während eines STOP ruht die Frist."""
        self.eintrag("S-1", alt=1440)
        self.sql("INSERT INTO pausen (art, gegenstand, von) VALUES ('stop', '', ?)", (self.vor(10),))
        self.assertEqual(self.auswerten(), [])
        self.assertEqual(self.post(), [])

    def test_s735_negativ_ungueltige_zeile_verweigert_einmal(self):
        daten = copy.deepcopy(uebergaenge.laden())
        daten["story"]["wartezustaende"][WM] = {"frist_min": 0, "bei_ablauf": "eskalieren"}
        self.eintrag("S-1", alt=5000)
        with mock.patch.object(uebergaenge, "laden", return_value=daten):
            for _ in range(2):
                self.assertEqual(self.auswerten(), [])
        self.assertEqual((self.post(), self.verweigert()), ([], [("S-1", "frist_ungueltig")]))
        eintrag = {"art": "story", "an": "gruender"}
        for regel in ({"frist_min": 0, "bei_ablauf": "wecken"}, {"frist_min": True, "bei_ablauf": "wecken"}, {"frist_min": "60", "bei_ablauf": "wecken"},
                      {"frist_min": 60, "bei_ablauf": "anders"}, "60", None):
            daten["story"]["wartezustaende"][WM] = regel
            with self.subTest(regel=regel), self.assertRaises(ValueError):
                takt._wartefrist_regel(eintrag, WM, daten)
        del daten["story"]["wartezustaende"][WM]
        self.assertIsNone(takt._wartefrist_regel(eintrag, WM, daten), "ohne Zeile keine Frist")

    # --- Nachbesserung S-735: Befunde der unabhängigen Prüfung ---------------------------------------------

    def test_s735_befund_1_wartezustaende_aus_s734_werden_ausgewertet(self):
        """Befund 1: Story in geprueft_team, geprueft_aussen (60, wecken) und blockiert (1440, eskalieren) kommen über den Takt in die Auswertung. Vor Ablauf
        nichts; nach Ablauf je einmal REFUSED empfaenger_fehlt für geprueft_team und geprueft_aussen, mit Marke, ohne Nachricht. RS-11 (nur Docstring geändert):
        Beide tragen jetzt empfaenger T-PO; weil diese Fixture `wartefrist_rolle_wecken` nicht setzt (aus), bleibt es bei empfaenger_fehlt. S-762
        (geänderte Testerwartung): blockiert trägt empfaenger T-PO, S-3 eskaliert einmal an den T-PO des Teams (a1-po) statt empfaenger_fehlt. Am alten
        Stand liest die Auswertung nur `menschwarten.liste`: keine Marke, kein Nachweis."""
        self.eintrag("S-1", status="geprueft_team", alt=59)
        self.eintrag("S-2", status="geprueft_aussen", alt=59)
        self.eintrag("S-3", status="blockiert", alt=1439)
        self.durchgang()
        self.assertEqual((self.post(), self.marken(), self.verweigert()), ([], [], []), "vor Ablauf nichts")
        self.um(1)
        for _ in range(2):
            self.durchgang()
        self.assertEqual(self.marken(), ["wartefrist:S-1:geprueft_team", "wartefrist:S-2:geprueft_aussen", "wartefrist:S-3:blockiert"])
        self.assertEqual(sorted(self.verweigert()), [("S-1", "empfaenger_fehlt"), ("S-2", "empfaenger_fehlt")])
        self.assertEqual((self.post(), self.gemeldet(), self.eskalationen()),
                         ([("takt", "a1-po", ESKALATION, "wartefrist:S-3:blockiert")], [("S-3", "blockiert", "eskalieren", "a1-po")],
                          [("S-3", takt.WARTEFRIST_GRUND)]))
        self.sql("UPDATE eintraege SET status = 'zurueck' WHERE id = 'S-1'")
        self.durchgang()
        self.assertEqual(self.marken(), ["wartefrist:S-2:geprueft_aussen", "wartefrist:S-3:blockiert"], "verlässt sie den Zustand, fällt die Marke")

    def ende(self, gegenstand):
        with kern.lesen() as db:
            return [(z["grund"], z["ende"] != "") for z in db.execute("SELECT grund, ende FROM eskalationen WHERE gegenstand = ? ORDER BY rowid", (gegenstand,))]

    def test_s735_befund_2_eskalation_wartefrist_endet_mit_ihrem_anlass(self):
        """Befund 2: Die Eskalation an A-1 (Grund wartefrist) bleibt offen, solange die Freigabe offen ist, und endet mit `anlass_beenden`, sobald sie erteilt
        ist; danach eröffnet eine neue Eskalation an A-1 eine neue Zeile. Am alten Stand bleibt `ende` leer."""
        self.freigabe(alt=700)
        self.auswerten()
        eskalation.anlass_beenden()
        self.assertEqual(self.ende("A-1"), [(takt.WARTEFRIST_GRUND, False)], "solange sie offen ist, hält der Anlass")
        self.sql("UPDATE freigaben SET status = 'erteilt' WHERE id = 'A-1'")
        eskalation.anlass_beenden()
        self.assertEqual(self.ende("A-1"), [(takt.WARTEFRIST_GRUND, True)])
        with kern.transaktion() as db:
            eskalation.aufnehmen(db, "A-1", "aussen_frist", STAB)
        self.assertEqual(self.ende("A-1"), [(takt.WARTEFRIST_GRUND, True), ("aussen_frist", False)], "eine spätere Eskalation ist eine neue Zeile")

    def test_s735_befund_2_ersetzt_keinen_vorlaeufigen_grund(self):
        """Befund 2, zweiter Teil: Eine offene vorläufige Eskalation (aussen_frist, ihr Anlass: eine offene escalation.raise zu S-1 beim Stab) behält ihren Grund,
        wenn die Frist von S-1 in wartet_mensch eskaliert. Sie endet erst, wenn beide Anlässe vorbei sind. Am alten Stand wird ihr Grund wartefrist
        und sie endet nie. S-763 (geänderte Testerwartung): Die Frist von S-1 geht an das Sparring statt an den Stab; der Grund und das Ende bleiben."""
        with kern.transaktion() as db:
            eskalation.melden(db, "takt", "S-1", "aussen_frist", STAB, "S-1", "Anlass aussen_frist")
        self.eintrag("S-1", alt=1440)
        self.auswerten()
        self.assertEqual([(p[1], p[3]) for p in self.post()], [(SPARRING, f"wartefrist:S-1:{WM}")])
        eskalation.anlass_beenden()
        self.assertEqual(self.ende("S-1"), [("aussen_frist", False)], "der Grund bleibt")
        self.sql("UPDATE nachrichten SET status = 'erledigt' WHERE vorgang = 'S-1'")
        eskalation.anlass_beenden()
        self.assertEqual(self.ende("S-1"), [("aussen_frist", False)], "die Frist hält sie offen, solange S-1 wartet")
        self.sql("UPDATE eintraege SET status = 'bereit' WHERE id = 'S-1'")
        eskalation.anlass_beenden()
        self.assertEqual(self.ende("S-1"), [("aussen_frist", True)])

    def test_s735_befund_3_bezug_in_wartet_mensch_nie_an_den_stab(self):
        """Befund 3 (S-733, D-6): Außenschritt in_arbeit (700, eskalieren) für Gruender, sein Bezug S-1 steht in wartet_mensch: keine Eskalation an den Stab,
        sondern eine zweite Meldung an Gruender, wie in `_aussen_frist`. Gegenprobe: Ohne wartet_mensch am Bezug geht sie an den Stab. Am alten Stand an den Stab."""
        self.eintrag("S-1")
        self.aussenschritt("AS-1", alt=700, status="in_arbeit", bediener="gruender", bezug="S-1")
        self.auswerten()
        self.assertEqual(self.post(), [("takt", "gruender", NOTIZ, "wartefrist:AS-1:in_arbeit")])
        self.assertEqual(self.gemeldet(), [("AS-1", "in_arbeit", "eskalieren", "gruender")])
        self.assertEqual(self.eskalationen(), [])
        self.aussenschritt("AS-2", alt=700, status="in_arbeit", bediener="gruender", bezug="S-2")
        self.eintrag("S-2", status="in_arbeit")
        self.auswerten()
        self.assertEqual(self.post()[1:], [("takt", STAB, ESKALATION, "wartefrist:AS-2:in_arbeit")], "Gegenprobe ohne wartet_mensch")

    # --- Nachbesserung S-735, zweite Prüfung ------------------------------------------------------------------

    def stab_zu_s1(self):
        """(escalation.raise an den Stab zu den Außenschritten an S-1, offene Eskalationen) nach einem Durchgang."""
        with kern.lesen() as db:
            raise_ = db.execute("SELECT vorgang FROM nachrichten WHERE an = ? AND code = ? AND vorgang IN ('aussen_frist:AS-1', 'wartefrist:AS-2:in_arbeit') "
                                "ORDER BY rowid", (STAB, ESKALATION)).fetchall()
        return [z[0] for z in raise_], self.eskalationen()

    def test_s735_befund_1_aussen_eskalation_am_bezug_wartefrist_zuerst(self):
        """Befund 1 (zweite Prüfung; S-574 D-2, E-31): AS-2 (in_arbeit, Gruender, Bezug S-1) eskaliert nach 700 Minuten über diese Frist, danach AS-1 (anfrage,
        Gruender, Bezug S-1) über `_aussen_frist`. Eine offene Eskalation am Bezug S-1, eine escalation.raise an den Stab; die zweite kommt als Auftrag zu ihr
        (`_liegt_bei` erkennt `wartefrist:AS-2:in_arbeit`). Die Eskalation hält, solange AS-2 wartet. Am alten Stand: Gegenstand AS-2, zwei Eskalationen, zwei raise."""
        self.eintrag("S-1", status="in_arbeit")
        self.aussenschritt("AS-1", bezug="S-1")
        self.aussenschritt("AS-2", alt=700, status="in_arbeit", bezug="S-1")
        self.durchgang()
        self.assertEqual(self.stab_zu_s1(), (["wartefrist:AS-2:in_arbeit"], [("S-1", takt.WARTEFRIST_GRUND)]))
        self.um(1440)
        self.durchgang()
        self.assertEqual(self.stab_zu_s1(), (["wartefrist:AS-2:in_arbeit"], [("S-1", takt.WARTEFRIST_GRUND)]))
        with kern.lesen() as db:
            auftrag = db.execute("SELECT code FROM nachrichten WHERE an = ? AND vorgang = 'aussen_frist:AS-1'", (STAB,)).fetchall()
        self.assertEqual([z[0] for z in auftrag], [bus.AUFTRAG], "die zweite Meldung zum selben Bezug ist ein Auftrag zur offenen Eskalation")
        self.sql("UPDATE nachrichten SET status = 'erledigt' WHERE an = ?", (STAB,))
        self.sql("UPDATE aussenschritte SET status = 'in_arbeit', begonnen = ? WHERE id = 'AS-1'", (kern.jetzt_iso(),))
        eskalation.anlass_beenden()
        self.assertEqual(self.eskalationen(), [("S-1", takt.WARTEFRIST_GRUND)], "die Frist von AS-2 hält die Eskalation am Bezug")
        self.sql("UPDATE aussenschritte SET status = 'erledigt' WHERE bezug = 'S-1'")
        eskalation.anlass_beenden()
        self.assertEqual(self.eskalationen(), [], "mit dem Anlass endet sie")

    def test_s735_befund_1_aussen_eskalation_am_bezug_aussen_frist_zuerst(self):
        """Befund 1, umgekehrte Reihenfolge: Erst eskaliert AS-1 über `_aussen_frist` an S-1, dann AS-2 über diese Frist. Am alten Stand eine zweite
        Eskalation (Gegenstand AS-2) und eine zweite escalation.raise an den Stab."""
        self.eintrag("S-1", status="in_arbeit")
        self.aussenschritt("AS-1", bezug="S-1")
        self.durchgang()
        self.um(1440)
        self.durchgang()
        self.assertEqual(self.stab_zu_s1(), (["aussen_frist:AS-1"], [("S-1", "aussen_frist")]))
        self.aussenschritt("AS-2", alt=700, status="in_arbeit", bezug="S-1")
        self.durchgang()
        self.assertEqual(self.stab_zu_s1(), (["aussen_frist:AS-1"], [("S-1", "aussen_frist")]))
        self.assertEqual([(p[1], p[2]) for p in self.post()], [(STAB, bus.AUFTRAG)])
        self.assertEqual(self.gemeldet(), [("AS-2", "in_arbeit", "eskalieren", STAB)])

    # --- Nachbesserung S-735, dritte Prüfung ------------------------------------------------------------------

    def test_s735_befund_d1_zweite_eskalation_am_selben_gegenstand_erkannt(self):
        """Dritte Prüfung, Befund 1 (S-574 D-2): Hat die Frist eines Wartezustands an A-1 (Freigabe offen) und an T-1 (Termin laeuft) an den Stab eskaliert,
        ist ein zweiter Grund am selben Gegenstand ein Auftrag zu der offenen Eskalation, keine zweite escalation.raise. `_liegt_bei` erkennt den Vorgang
        `wartefrist:<Gegenstand>:<Zustand>`. Am alten Stand nur bei Außenschritten: Der Stab bekommt eine zweite escalation.raise.
        S-763 (geänderte Testdaten, Aussage gleich): vorher S-1 und PL-1 in wartet_mensch; die eskalieren jetzt an das Sparring, nicht an den Stab (D-6), und
        einen Auftrag bekommt ein Mensch nie. Freigabe und Termin eskalieren weiter an den Stab und tragen die Aussage."""
        self.freigabe("A-1", alt=700)
        self.termin("T-1", alt=120, status="laeuft")
        self.auswerten()
        with kern.transaktion() as db:
            for gegenstand in ("A-1", "T-1"):
                eskalation.melden(db, "takt", gegenstand, "aussen_frist", STAB, gegenstand, f"Zweiter Grund an {gegenstand}")
        with kern.lesen() as db:
            post = [(z["vorgang"], z["code"]) for z in db.execute("SELECT vorgang, code FROM nachrichten WHERE an = ? ORDER BY rowid", (STAB,))]
        self.assertEqual(sorted(post), sorted([("wartefrist:A-1:offen", ESKALATION), ("wartefrist:T-1:laeuft", ESKALATION), ("A-1", bus.AUFTRAG),
                                               ("T-1", bus.AUFTRAG)]))
        self.assertEqual(sorted(self.eskalationen()), [("A-1", takt.WARTEFRIST_GRUND), ("T-1", takt.WARTEFRIST_GRUND)])
        with kern.lesen() as db:
            self.assertFalse(eskalation._liegt_bei(db, "takt", "A-10", STAB, None), "A-10 ist nicht A-1: der Vorgang endet mit dem Doppelpunkt")

    def test_s735_befund_d1_ungueltige_wartedaten_halten_den_takt_nicht_an(self):
        """Dritte Prüfung, Befund 1: Ein ungültiger Wert in uebergaenge_warten.json (frist_min als Text) verweigert einmal frist_ungueltig, ein fehlender Wert,
        an dem die Warteschlange scheitert, einmal daten_ungueltig. Der Durchgang des Takts läuft in beiden Fällen weiter. Sind die Daten wieder gültig, fällt
        die Marke der Daten. Am alten Stand bricht der Durchgang ab (TypeError beim Vergleich, KeyError in `menschwarten.liste`)."""
        self.termin("T-1", alt=120, status="laeuft")
        daten = copy.deepcopy(uebergaenge_warten.laden())
        daten["tabellen"]["termin"]["zustaende"]["laeuft"]["frist_min"] = "120"
        with mock.patch.object(uebergaenge_warten, "laden", return_value=daten):
            for _ in range(2):
                self.durchgang()
        self.assertEqual((self.post(), self.verweigert()), ([], [("T-1", "frist_ungueltig")]))
        del daten["tabellen"]["freigabe"]["zustaende"]["offen"]["frist_min"]
        with mock.patch.object(uebergaenge_warten, "laden", return_value=daten):
            for _ in range(2):
                self.durchgang()
        self.assertEqual(self.verweigert(), [("T-1", "frist_ungueltig"), ("uebergaenge_warten", "daten_ungueltig")])
        self.assertEqual(self.marken(), sorted(["wartefrist:T-1:laeuft", f"wartefrist:{takt.WARTEFRIST_DATEN}"]), "die Marken bleiben")
        self.durchgang()
        self.assertEqual((self.post(), self.marken()), ([], ["wartefrist:T-1:laeuft"]), "gültig: die Marke der Daten fällt")
        for regel in ({"warten": True, "frist_min": 0, "bei_ablauf": "wecken"}, {"warten": True, "frist_min": True, "bei_ablauf": "wecken"},
                      {"warten": True, "frist_min": 60, "bei_ablauf": "anders"}, {"warten": True}, {"frist_min": 60}, "60"):
            daten["tabellen"]["termin"]["zustaende"]["angefragt"] = regel
            with self.subTest(regel=regel), mock.patch.object(uebergaenge_warten, "laden", return_value=daten), self.assertRaises(ValueError):
                takt._wartefrist_regel({"art": "termin", "an": "gruender"}, "angefragt", {})

    def test_s735_befund_d3_termin_laeuft_zaehlt_ab_eintritt(self):
        """Dritte Prüfung, Befund 3 (regel_wartezustand: Frist ab Eintritt in den Zustand): T-1 mit Gruender, Zeitpunkt vor 119 Minuten, angefragt (Kenntnis nach
        60), geht über den Weg der Sitzung nach laeuft. Eine Minute später (120 Minuten nach dem Zeitpunkt) nichts; die 120 Minuten von laeuft zählen ab dem
        Wechsel, danach genau eine Eskalation an den Stab (E2). Am alten Stand zählt laeuft ab dem Zeitpunkt und eskaliert nach einer Minute."""
        self.termin("T-1", alt=119)
        self.auswerten()
        self.assertEqual(self.post(), [("takt", "gruender", NOTIZ, "wartefrist:T-1:angefragt")])
        sitzung._status_setzen("T-1", "laeuft")
        self.um(1)
        self.assertEqual((self.auswerten(), self.marken()), ([], []))
        self.um(118)
        self.assertEqual(self.auswerten(), [])
        self.um(1)
        self.assertEqual([(g["id"], g["zustand"], g["an"]) for g in self.auswerten()], [("T-1", "laeuft", STAB)])
        self.assertEqual(self.eskalationen(), [("T-1", takt.WARTEFRIST_GRUND)])


class RolleWecken(Grundlage):
    """RS-11 (Architekt 09.12., F7-Startwert; F-127, OPL-104 b): geprueft_team und geprueft_aussen tragen empfaenger T-PO (60, wecken). Mit beiden Schaltern
    (`wartefrist_auswerten`, `wartefrist_rolle_wecken`, nur in der Fixture) bekommt der po_agent des Teams nach Ablauf genau eine Kenntnis
    (`info.system.notice`, weckt nicht), vorher nichts. Ohne `wartefrist_rolle_wecken` bleibt es bei einmal REFUSED `empfaenger_fehlt`, der Nachweis trägt
    `an` T-PO. Jeder Test ist am Stand vor RS-11 rot: Dort stehen beide Zustände auf offen (`an` leer), `wartefrist_rolle_wecken_ein` fehlt, und ein
    Rollenwert bei wecken sendet nie."""

    def setUp(self):
        super().setUp()
        self.t_po = kern.modell()["teams"]["A1"]["po_agent"]

    def schalten_beide(self, rolle=None):
        """`wartefrist_auswerten` an; `wartefrist_rolle_wecken` mit `rolle`, ohne Wert fehlt er (aus)."""
        modell = kleines_modell()
        modell["platforms"][takt.WARTEFRIST_SCHALTER] = {"ein": True}
        if rolle is not None:
            modell["platforms"][ROLLE_WECKEN] = rolle
        schreibe_json(self.home / "laufzeit" / "modell.json", modell)

    def verweigert_an(self):
        return sorted((e["daten"]["id"], e["daten"]["grund"], e["daten"]["an"]) for e in self.kette()
                      if e["art"] == "takt.wartefrist_gemeldet" and e["ergebnis"] == "REFUSED")

    def test_rs11_geprueft_team_und_aussen_wecken_den_t_po(self):
        """k1, k2: S-1 in geprueft_team, S-2 in geprueft_aussen. Bei 59 Minuten kein Post mit Vorgang `wartefrist:`, keine Marke. Bei 60 Minuten je Story genau
        eine Kenntnis an den po_agent und ein Nachweis ohne `grund` mit `an` = po_agent; kein empfaenger_fehlt, keine Eskalation. Ein weiterer Durchgang
        sendet nichts mehr."""
        self.schalten_beide({"ein": True})
        self.assertEqual(self.t_po, "a1-po")
        self.eintrag("S-1", status="geprueft_team", alt=59)
        self.eintrag("S-2", status="geprueft_aussen", alt=59)
        for _ in range(2):
            self.durchgang()
        self.assertEqual((self.post(), self.marken(), self.gemeldet(), self.verweigert()), ([], [], [], []), "vor Ablauf nichts")
        self.um(1)
        self.durchgang()
        erwartet = [("takt", self.t_po, NOTIZ, "wartefrist:S-1:geprueft_team"), ("takt", self.t_po, NOTIZ, "wartefrist:S-2:geprueft_aussen")]
        self.assertEqual(sorted(self.post()), erwartet)
        self.assertEqual(sorted(self.gemeldet()), [("S-1", "geprueft_team", "wecken", self.t_po), ("S-2", "geprueft_aussen", "wecken", self.t_po)])
        nachweise = [e for e in self.kette() if e["art"] == "takt.wartefrist_gemeldet"]
        self.assertEqual(len(nachweise), 2)
        self.assertEqual([("grund" in e["daten"], e["daten"]["an"]) for e in nachweise], [(False, self.t_po)] * 2, "ohne grund, an = po_agent")
        self.assertEqual(self.verweigert(), [], "k2: kein empfaenger_fehlt für S-1 und S-2")
        self.assertEqual(self.eskalationen(), [], "wecken ist keine Eskalation")
        self.assertEqual(self.marken(), ["wartefrist:S-1:geprueft_team", "wartefrist:S-2:geprueft_aussen"])
        for _ in range(2):
            self.durchgang()
        self.assertEqual(sorted(self.post()), erwartet, "ein weiterer Durchgang sendet nichts mehr")
        self.assertEqual(len([e for e in self.kette() if e["art"] == "takt.wartefrist_gemeldet"]), 2)

    def test_rs11_ohne_t_po_bleibt_empfaenger_fehlt(self):
        """k2, Gegenprobe: Das Team der Story hat keinen T-PO (`eskalation.empfaenger` verweigert empfaenger_unbekannt). Nach Ablauf je Story einmal REFUSED
        empfaenger_fehlt mit `an` T-PO, keine Nachricht, auch im zweiten Durchgang. S-3 im Team A1 bekommt die Kenntnis (am alten Stand: REFUSED, `an` leer)."""
        self.schalten_beide({"ein": True})
        self.eintrag("S-1", status="geprueft_team", alt=60)
        self.eintrag("S-2", status="geprueft_aussen", alt=60)
        self.sql("UPDATE eintraege SET team = 'X9' WHERE id IN ('S-1', 'S-2')")
        with kern.lesen() as db, self.assertRaises(kern.Verweigert) as fehler:
            eskalation.empfaenger(db, "T-PO", "S-1", kern.modell())
        self.assertIn("empfaenger_unbekannt", str(fehler.exception) + repr(fehler.exception.args))
        for _ in range(2):
            self.assertEqual(self.auswerten(), [])
        self.assertEqual((self.post(), self.gemeldet(), self.eskalationen()), ([], [], []))
        self.assertEqual(self.verweigert_an(), [("S-1", "empfaenger_fehlt", "T-PO"), ("S-2", "empfaenger_fehlt", "T-PO")])
        self.eintrag("S-3", status="geprueft_team", alt=60)
        self.assertEqual([(g["id"], g["an"]) for g in self.auswerten()], [("S-3", self.t_po)])
        self.assertEqual(self.post(), [("takt", self.t_po, NOTIZ, "wartefrist:S-3:geprueft_team")])
        self.assertEqual(len(self.verweigert_an()), 2)

    def test_rs11_schalter_aus_aendert_nichts(self):
        """k3: `wartefrist_auswerten` an, `wartefrist_rolle_wecken` fehlt. Nach Ablauf je Story genau einmal REFUSED empfaenger_fehlt, keine Nachricht, keine
        Eskalation, wie bisher; einzige Abweichung vom alten Stand: Der Nachweis trägt `an` T-PO statt leer. Ebenso mit {"ein": "ja"} im Modell."""
        self.schalten_beide()
        self.assertFalse(takt.wartefrist_rolle_wecken_ein(kern.modell()))
        self.assertTrue(takt.wartefrist_ein(kern.modell()))
        self.eintrag("S-1", status="geprueft_team", alt=60)
        self.eintrag("S-2", status="geprueft_aussen", alt=60)
        for _ in range(2):
            self.durchgang()
        self.assertEqual((self.post(), self.gemeldet(), self.eskalationen()), ([], [], []))
        self.assertEqual(self.verweigert_an(), [("S-1", "empfaenger_fehlt", "T-PO"), ("S-2", "empfaenger_fehlt", "T-PO")], "an = T-PO (RS-11)")
        self.assertEqual(self.marken(), ["wartefrist:S-1:geprueft_team", "wartefrist:S-2:geprueft_aussen"])
        for wert in ({"ein": "ja"}, {"ein": False}, {"ein": 1}, {"ein": "true"}, {}, None, True, [{"ein": True}]):
            with self.subTest(wert=wert):
                m = kern.modell()
                self.assertFalse(takt.wartefrist_rolle_wecken_ein({**m, "platforms": {**m["platforms"], ROLLE_WECKEN: wert}}))
        self.schalten_beide({"ein": "ja"})
        self.assertFalse(takt.wartefrist_rolle_wecken_ein(kern.modell()))
        self.eintrag("S-3", status="geprueft_team", alt=60)
        self.eintrag("S-4", status="geprueft_aussen", alt=60)
        for _ in range(2):
            self.assertEqual(self.auswerten(), [])
        self.assertEqual((self.post(), self.gemeldet(), self.eskalationen()), ([], [], []))
        self.assertEqual(self.verweigert_an(), [(k, "empfaenger_fehlt", "T-PO") for k in ("S-1", "S-2", "S-3", "S-4")])
        m = kern.modell()
        self.assertTrue(takt.wartefrist_rolle_wecken_ein({**m, "platforms": {**m["platforms"], ROLLE_WECKEN: {"ein": True}}}),
                        "Gegenprobe: nur genau true schaltet ein")


class Aus(Grundlage):
    """Negativtests „aus bleibt aus“: ohne Schlüssel, mit unlesbarem Wert und über keinen Agentenweg."""

    def abgelaufen(self):
        self.termin(alt=600)
        self.freigabe(alt=6000)
        self.eintrag("S-1", alt=6000)
        self.aussenschritt("AS-1", alt=6000, status="in_arbeit")

    def test_s735_pflicht_aus_bleibt_aus(self):
        """Pflichttest 4: Schalter fehlt, Fristen abgelaufen: im Durchgang keine Nachricht, keine Marke, kein Nachweis."""
        self.assertFalse(takt.wartefrist_ein(kern.modell()))
        self.abgelaufen()
        for _ in range(2):
            self.durchgang()
        self.assertEqual((self.post(), self.marken(), self.gemeldet(), self.verweigert()), ([], [], [], []))

    def test_s735_negativ_false_oder_unlesbar_ist_aus(self):
        self.abgelaufen()
        for wert in (False, None, {}, {"ein": False}, {"ein": "true"}, {"ein": 1}, [], "ein", True, [{"ein": True}]):
            with self.subTest(wert=wert):
                m = self.mit_schalter(wert)
                self.assertFalse(takt.wartefrist_ein(m))
                self.assertEqual(self.auswerten(m), [])
        self.assertEqual((self.post(), self.marken(), self.gemeldet(), self.verweigert()), ([], [], [], []))
        self.assertTrue(takt.wartefrist_ein(self.mit_schalter({"ein": True})), "Gegenprobe: nur genau true schaltet ein")

    def test_s735_negativ_kein_agentenweg_setzt_den_schalter(self):
        """S-1199: Ausgeliefert steht der Schlüssel in plattformschalter.json auf ein. Ohne ihn in der Datei setzen ihn weder konfiguration.json
        (`konfiguration_setzen`), noch ein Werkzeug, noch ein Befehl der CLI, noch ein Schlüssel in model/platforms.yaml (ein Pull Request): `mischen` lässt ihn
        fallen. Gegen die ausgelieferte Datei gewinnt die Datei."""
        self.assertEqual(plattformschalter.laden(PLATTFORMEN_ORDNER)[plattformschalter.WARTEFRIST], {"ein": True})
        self.assertEqual(json.loads((PLATTFORMEN_ORDNER / plattformschalter.NAME).read_text(encoding="utf-8"))[plattformschalter.WARTEFRIST], {"ein": True})
        gemischt = plattformschalter.mischen({"a": 1, takt.WARTEFRIST_SCHALTER: {"ein": False}}, PLATTFORMEN_ORDNER)
        self.assertEqual(gemischt[takt.WARTEFRIST_SCHALTER], {"ein": True}, "die Datei gewinnt")
        with tempfile.TemporaryDirectory() as ordner:
            (Path(ordner) / plattformschalter.NAME).write_text("{}", encoding="utf-8")
            gemischt = plattformschalter.mischen({"a": 1, takt.WARTEFRIST_SCHALTER: {"ein": True}}, ordner)
        self.assertNotIn(takt.WARTEFRIST_SCHALTER, gemischt)
        self.assertFalse(takt.wartefrist_ein({"platforms": gemischt}))
        schreibe_json(self.home / "laufzeit" / "konfiguration.json", {takt.WARTEFRIST_SCHALTER: {"ein": True}})
        self.assertFalse(takt.wartefrist_ein(kern.modell()))
        self.abgelaufen()
        self.assertEqual(self.auswerten(), [])
        for name in profile.PLATTFORMEN:
            for f in importlib.import_module(name).WERKZEUGE:
                self.assertNotIn("wartefrist", json.dumps(f.werkzeug, ensure_ascii=False), f"{name}.{f.werkzeug['name']}")
        self.assertNotIn("wartefrist", (PLATTFORMEN_ORDNER / "cli.py").read_text(encoding="utf-8"), "kein Befehl setzt oder liest den Schalter")
        self.assertEqual((self.post(), self.marken(), self.gemeldet()), ([], [], []))


class Schalter(unittest.TestCase):
    """plattformschalter.py: Nur genau {"ein": true} aus der Datei schaltet ein (Positivfall nur in einer Datei der Fixture); ein ungültiger Wert ist aus und
    macht die anderen Schlüssel nicht ungültig."""

    def laden(self, inhalt):
        with tempfile.TemporaryDirectory() as ordner:
            (Path(ordner) / plattformschalter.NAME).write_text(json.dumps(inhalt), encoding="utf-8")
            return plattformschalter.laden(ordner), plattformschalter.mischen({"a": 1}, ordner)

    def test_s735_schalter_nur_aus_der_datei_des_gruenders(self):
        geladen, gemischt = self.laden({"retro_kaskade": {"massnahme_beleg": False}, "detail_leserechte": [], plattformschalter.WARTEFRIST: {"ein": True}})
        self.assertEqual(geladen, {"retro_kaskade": {"massnahme_beleg": False}, "detail_leserechte": [], plattformschalter.WARTEFRIST: {"ein": True}})
        self.assertTrue(takt.wartefrist_ein({"platforms": gemischt}))
        self.assertEqual(plattformschalter.WARTEFRIST, takt.WARTEFRIST_SCHALTER)

    def test_s735_negativ_ungueltiger_wert_ist_aus(self):
        for wert in ({"ein": False}, {"ein": "true"}, {"ein": 1}, {"ein": True, "mehr": 1}, {}, [], True, None):
            with self.subTest(wert=wert):
                geladen, gemischt = self.laden({"retro_kaskade": {"massnahme_beleg": False}, "detail_leserechte": [], plattformschalter.WARTEFRIST: wert})
                self.assertEqual(geladen, {"retro_kaskade": {"massnahme_beleg": False}, "detail_leserechte": []}, "die übrigen Schlüssel gelten weiter")
                self.assertFalse(takt.wartefrist_ein({"platforms": gemischt}))

    def test_rs11_schalter_nur_aus_der_datei(self):
        """k4 (RS-11): `wartefrist_rolle_wecken` liefert `laden` nur bei genau {"ein": true}; ein gleichnamiger Schlüssel aus platforms.yaml fällt in `mischen`
        weg, wie für `wartefrist_auswerten`. Seit S-1199 ausgeliefert ein. `wartefrist_auswerten` schaltet ihn nicht mit ein."""
        self.assertEqual(takt.WARTEFRIST_ROLLE_WECKEN_SCHALTER, ROLLE_WECKEN)
        self.assertIn(ROLLE_WECKEN, plattformschalter.NUR_AUS_DER_DATEI)
        basis = {"retro_kaskade": {"massnahme_beleg": False}, "detail_leserechte": []}
        geladen, gemischt = self.laden({**basis, ROLLE_WECKEN: {"ein": True}})
        self.assertEqual(geladen, {**basis, ROLLE_WECKEN: {"ein": True}})
        self.assertTrue(takt.wartefrist_rolle_wecken_ein({"platforms": gemischt}))
        for wert in ({"ein": "ja"}, {"ein": True, "x": 1}, {"ein": False}, {"ein": 1}, {}, [], True, None):
            with self.subTest(wert=wert):
                geladen, gemischt = self.laden({**basis, ROLLE_WECKEN: wert})
                self.assertEqual(geladen, basis, "ungültig ist aus, die übrigen Schlüssel gelten weiter")
                self.assertFalse(takt.wartefrist_rolle_wecken_ein({"platforms": gemischt}))
        geladen, gemischt = self.laden({**basis, plattformschalter.WARTEFRIST: {"ein": True}})
        self.assertNotIn(ROLLE_WECKEN, geladen)
        self.assertFalse(takt.wartefrist_rolle_wecken_ein({"platforms": gemischt}), "wartefrist_auswerten schaltet RS-11 nicht mit ein")
        with tempfile.TemporaryDirectory() as ordner:
            (Path(ordner) / plattformschalter.NAME).write_text(json.dumps(basis), encoding="utf-8")
            gemischt = plattformschalter.mischen({"a": 1, ROLLE_WECKEN: {"ein": True}}, ordner)
        self.assertNotIn(ROLLE_WECKEN, gemischt, "ein Schlüssel aus platforms.yaml fällt weg")
        self.assertFalse(takt.wartefrist_rolle_wecken_ein({"platforms": gemischt}))
        self.assertEqual(plattformschalter.laden(PLATTFORMEN_ORDNER)[ROLLE_WECKEN], {"ein": True}, "ausgeliefert ein (S-1199)")
        self.assertEqual(json.loads((PLATTFORMEN_ORDNER / plattformschalter.NAME).read_text(encoding="utf-8"))[ROLLE_WECKEN], {"ein": True})
        self.assertEqual(plattformschalter.mischen({"a": 1, ROLLE_WECKEN: {"ein": False}}, PLATTFORMEN_ORDNER)[ROLLE_WECKEN], {"ein": True},
                         "die Datei gewinnt")


def ohne_frist_und_grund(alive, tabellen, warten):
    """S-1754 (F-361 k1): Jeder Wartezustand hat eine Frist in den Daten oder im Feld `ohne_frist` eine Begründung, genau eines von beiden. Liefert die
    Verstöße als Menge von (Datei, Ort). Geprüft werden alle Wartegründe in is_alive.json, alle Zustände ohne Ende in uebergaenge.json (eine Story, die
    is_alive.json unter `erwartet` führt, hat die Frist schwellen.stillstand_min) und alle Zustände in uebergaenge_warten.json mit einem Ausgang."""
    def gueltig(wert):
        return type(wert) is int and wert > 0

    def pruefe(datei, ort, gruende, zustaende, mit_frist):
        for name in zustaende:
            text = gruende.get(name)
            begruendet = isinstance(text, str) and bool(text.strip())
            if mit_frist(name) == begruendet:
                fehler.add((datei, f"{ort}{name}"))
        fehler.update((datei, f"{ort}{name}") for name in set(gruende) - set(zustaende))

    fehler = set()
    pruefe("is_alive.json", "", alive.get("ohne_frist", {}), list(alive["gruende"]),
           lambda g: alive["gruende"][g].get("frist_aus") in warten["tabellen"] or gueltig(alive["gruende"][g].get("frist_min")))
    for ebene in uebergaenge.EBENEN:
        t = tabellen[ebene]
        erwartet = alive["erwartet"] if ebene == "story" and gueltig(alive["schwellen"].get("stillstand_min")) else {}
        gruende = t.get("ohne_frist", {})
        pruefe("uebergaenge.json", f"{ebene}.", gruende, [z for z in t["zustaende"] if z not in t["ende"] or z in gruende],
               lambda z: z in erwartet or gueltig(t["wartezustaende"].get(z, {}).get("frist_min")))
    for name, t in warten["tabellen"].items():
        gruende = t.get("ohne_frist", {})
        offen = {u["von"] for u in t["uebergaenge"]}
        pruefe("uebergaenge_warten.json", f"{name}.", gruende, [z for z, regel in t["zustaende"].items() if regel["warten"] or z in offen or z in gruende],
               lambda z: t["zustaende"][z]["warten"] and gueltig(t["zustaende"][z].get("frist_min")))
    return fehler


class JederWartezustand(unittest.TestCase):
    """S-1754 k1: Frist oder Begründung je Wartezustand; an geänderten Kopien der Daten wird ein Zustand ohne beides rot."""

    def fehler(self, aendern=None):
        daten = [copy.deepcopy(m.laden()) for m in (is_alive, uebergaenge, uebergaenge_warten)]
        if aendern:
            aendern(*daten)
        return ohne_frist_und_grund(*daten)

    def test_s1754_jeder_wartezustand_hat_frist_oder_begruendung(self):
        self.assertEqual(self.fehler(), set())

    def test_s1754_negativ_neuer_zustand_ohne_beides_ist_rot(self):
        faelle = {
            ("is_alive.json", "neu"): lambda a, u, w: a["gruende"].update(neu={"frist_min": None, "fakt": True}),
            ("uebergaenge.json", "story.neu"): lambda a, u, w: u["story"]["zustaende"].append("neu"),
            ("uebergaenge.json", "ziel.neu"): lambda a, u, w: u["ziel"]["zustaende"].append("neu"),
            ("uebergaenge.json", "planung.neu"): lambda a, u, w: u["planung"]["zustaende"].append("neu"),
            ("uebergaenge_warten.json", "termin.angefragt"): lambda a, u, w: w["tabellen"]["termin"]["zustaende"]["angefragt"].pop("frist_min"),
            ("uebergaenge_warten.json", "freigabe.erteilt"): lambda a, u, w: w["tabellen"]["freigabe"].pop("ohne_frist") and None,
        }
        for erwartet, aendern in faelle.items():
            with self.subTest(fall=erwartet):
                self.assertIn(erwartet, self.fehler(aendern))

    def test_s1754_negativ_leere_begruendung_oder_frist_weg_ist_rot(self):
        faelle = {
            ("is_alive.json", "vorgaenger_offen"): lambda a, u, w: a["ohne_frist"].update(vorgaenger_offen=" "),
            ("is_alive.json", "messlauf"): lambda a, u, w: a["gruende"]["messlauf"].update(frist_min=0),
            ("is_alive.json", "termin"): lambda a, u, w: a["gruende"]["termin"].update(frist_aus="fehlt"),
            ("uebergaenge.json", "story.blockiert"): lambda a, u, w: u["story"]["wartezustaende"].pop("blockiert"),
            ("uebergaenge.json", "story.bereit"): lambda a, u, w: a["schwellen"].pop("stillstand_min"),
            ("uebergaenge.json", "planung.teams"): lambda a, u, w: u["planung"]["ohne_frist"].pop("teams"),
        }
        for erwartet, aendern in faelle.items():
            with self.subTest(fall=erwartet):
                self.assertIn(erwartet, self.fehler(aendern))

    def test_s1754_negativ_frist_und_begruendung_zugleich_oder_fremde_begruendung_ist_rot(self):
        faelle = {
            ("is_alive.json", "uebergabe"): lambda a, u, w: a["ohne_frist"].update(uebergabe="x"),
            ("is_alive.json", "gibt_es_nicht"): lambda a, u, w: a["ohne_frist"].update(gibt_es_nicht="x"),
            ("uebergaenge.json", "story.blockiert"): lambda a, u, w: u["story"]["ohne_frist"].update(blockiert="x"),
            ("uebergaenge_warten.json", "freigabe.offen"): lambda a, u, w: w["tabellen"]["freigabe"]["ohne_frist"].update(offen="x"),
        }
        for erwartet, aendern in faelle.items():
            with self.subTest(fall=erwartet):
                self.assertEqual(self.fehler(aendern), {erwartet})


if __name__ == "__main__":
    unittest.main()
