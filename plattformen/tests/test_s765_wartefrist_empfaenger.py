"""S-765 (Nachbesserung A-k21, AS-362, BF-397; H-17, F-127, Z-38; Team O1): Wartezustände von Außenschritt, Freigabe und Termin aus
`uebergaenge_warten.json`. Nach Ablauf der Frist sendet der Aufrufer im Betrieb (`takt._wartefrist_auswerten`, je Durchgang des Takts) je nach bei_ablauf
genau einmal eine Nachricht: wecken an den Wartenden (Bediener des Außenschritts, Entscheider der Freigabe, Teilnehmer des Termins), eskalieren an die
nächste Stelle (`naechste_stelle`). Vor Ablauf keine; kein `empfaenger_fehlt` für diese Tabellen mit den ausgelieferten Daten.

Lücke am Stand vor S-765 (BF-397): `naechste_stelle.sparring` war `offen`. Wartete ein Außenschritt in in_arbeit oder ein laufender Termin auf das Sparring,
stand nach Ablauf REFUSED `empfaenger_fehlt`, und nichts wurde gesendet. Jetzt `Stab`, Wert des Gründers zu F7 (Gruender 11.12.2026, Antwort 1 des Architekten,
`internes Dokument`). Antwort 2: Je Gegenstand und Stelle genau eine Nachricht; warten Gruender und das Sparring
auf denselben Termin, geht eine Eskalation an den Stab, die zweite ist nur mit Nachweis `an` Stab gebucht (Feld `mit`). Antwort 4: `empfaenger: wartender`
bleibt.

Die Freigabe wartet immer auf ihren Entscheider Gruender oder, als Zwischenfreigabe, auf den Architekten (`menschwarten._freigaben`); für sie war der Weg schon
gebaut (`tests/test_wartefrist.py`, `tests/test_rs10_empfaenger_daten.py`). Sie steht hier im Pflicht- und im Negativtest mit, damit jede der drei Tabellen
über denselben Aufrufer belegt ist.

Die Uhr ist `kern.jetzt`, gestellt im Test (`test_staffel.Uhr`). Der Schalter `wartefrist_auswerten` ist ausgeliefert aus; diese Tests schalten ihn nur in
der Fixture ein (laufzeit/modell.json). Jeder Test ist am Stand vor S-765 rot: Dort endet jede Eskalation, die auf das Sparring wartet, in
`empfaenger_fehlt`, und der zweite Wartende eines Termins bekommt keinen Nachweis `an` Stab.

Dateiname in test_[k-z]*.py (Suite org-plattform-2)."""
import copy
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER  # noqa: F401  (setzt sys.path)
from test_wartefrist import ARCHITEKT, ESKALATION, NOTIZ, STAB, Grundlage

import kern
import menschwarten
import takt
import uebergaenge_warten

SPARRING = "sparring"


class Wartefrist(Grundlage):
    """k1 mit eingeschaltetem Schalter (nur in der Fixture)."""

    def setUp(self):
        super().setUp()
        self.schalten({"ein": True})

    def nachweise(self):
        """DECIDED-Nachweise `takt.wartefrist_gemeldet` als (id, an, nachricht, mit)."""
        return [(e["daten"]["id"], e["daten"]["an"], e["daten"]["nachricht"], e["daten"].get("mit", "")) for e in self.kette()
                if e["art"] == "takt.wartefrist_gemeldet" and e["ergebnis"] == "DECIDED"]

    def empfaenger_der_eskalation(self, gegenstand):
        with kern.lesen() as db:
            return [z["an"] for z in db.execute("SELECT p.an FROM eskalation_empfaenger p JOIN eskalationen e ON e.id = p.eskalation WHERE e.gegenstand = ?",
                                                (gegenstand,))]

    def vor_ablauf_nichts(self):
        for _ in range(2):
            self.durchgang()
        self.assertEqual((self.post(), self.marken(), self.gemeldet(), self.verweigert(), self.eskalationen()), ([], [], [], [], []), "vor Ablauf nichts")

    # --- Pflichttests je Tabelle über den Aufrufer --------------------------------------------------------------------------------------------------

    def test_s765_aussenschritt_bediener_sparring_wecken_und_eskalieren(self):
        """Außenschritt (Bediener das Sparring, ohne Zeile je Bediener): anfrage (700, wecken) und in_arbeit (700, eskalieren). 699 Minuten in zwei Durchgängen
        nichts; bei 700 genau eine Kenntnis an das Sparring (AS-1) und genau eine Eskalation an den Stab (AS-2, Gegenstand der Bezug), auch nach zwei weiteren
        Durchgängen nur diese; kein empfaenger_fehlt. Am alten Stand: AS-2 REFUSED empfaenger_fehlt, nichts an den Stab."""
        self.aussenschritt("AS-1", alt=699, bediener=SPARRING, bezug="Z-1")
        self.aussenschritt("AS-2", alt=699, status="in_arbeit", bediener=SPARRING, bezug="Z-2")
        with kern.lesen() as db:
            self.assertEqual(sorted((e["kennung"], e["an"]) for e in menschwarten.liste(db) if e["art"] == "aussenschritt"),
                             [("AS-1", SPARRING), ("AS-2", SPARRING)], "der Bediener ist der Wartende")
        self.vor_ablauf_nichts()
        self.um(1)
        for _ in range(3):
            self.durchgang()
        self.assertEqual(sorted(self.post()), [("takt", SPARRING, NOTIZ, "wartefrist:AS-1:anfrage"), ("takt", STAB, ESKALATION, "wartefrist:AS-2:in_arbeit")])
        self.assertEqual(sorted(self.gemeldet()), [("AS-1", "anfrage", "wecken", SPARRING), ("AS-2", "in_arbeit", "eskalieren", STAB)])
        self.assertEqual(self.verweigert(), [], "kein empfaenger_fehlt")
        self.assertEqual(self.eskalationen(), [("Z-2", takt.WARTEFRIST_GRUND)])
        self.assertEqual(self.empfaenger_der_eskalation("Z-2"), [STAB])

    def test_s765_freigabe_entscheider_eskalieren_an_den_stab(self):
        """Freigabe offen (700, eskalieren), Entscheider Gruender: 699 Minuten nichts; bei 700 genau eine Eskalation an den Stab, keine an Gruender. Im selben
        Durchgang ein laufender Termin, der nur auf das Sparring wartet (120, eskalieren): ebenso genau eine an den Stab. Kein empfaenger_fehlt. Am alten
        Stand: T-1 REFUSED empfaenger_fehlt."""
        self.freigabe("A-1", alt=699)
        self.termin("T-1", teilnehmer=("a1-po", SPARRING), alt=119, status="laeuft")
        with kern.lesen() as db:
            self.assertEqual([(e["kennung"], e["an"]) for e in menschwarten.liste(db) if e["art"] == "freigabe"], [("A-1", "gruender")], "der Entscheider")
        self.vor_ablauf_nichts()
        self.um(1)
        for _ in range(3):
            self.durchgang()
        self.assertEqual(sorted(self.post()), [("takt", STAB, ESKALATION, "wartefrist:A-1:offen"), ("takt", STAB, ESKALATION, "wartefrist:T-1:laeuft")])
        self.assertEqual(sorted(self.gemeldet()), [("A-1", "offen", "eskalieren", STAB), ("T-1", "laeuft", "eskalieren", STAB)])
        self.assertEqual(self.verweigert(), [])
        self.assertEqual(sorted(self.eskalationen()), [("A-1", takt.WARTEFRIST_GRUND), ("T-1", takt.WARTEFRIST_GRUND)])

    def test_s765_termin_teilnehmer_sparring_wecken_und_eskalieren(self):
        """Termin mit dem Sparring als Teilnehmer: angefragt (60, wecken) und laeuft (120, eskalieren). Eine Minute vor Ablauf nichts; danach genau eine
        Kenntnis an das Sparring (T-1) und genau eine Eskalation an den Stab (T-2); kein empfaenger_fehlt. Am alten Stand: T-2 REFUSED empfaenger_fehlt."""
        self.termin("T-1", teilnehmer=("a1-po", SPARRING), alt=59)
        self.termin("T-2", teilnehmer=("a1-po", SPARRING), alt=119, status="laeuft")
        self.vor_ablauf_nichts()
        self.um(1)
        for _ in range(3):
            self.durchgang()
        self.assertEqual(sorted(self.post()), [("takt", SPARRING, NOTIZ, "wartefrist:T-1:angefragt"), ("takt", STAB, ESKALATION, "wartefrist:T-2:laeuft")])
        self.assertEqual(sorted(self.gemeldet()), [("T-1", "angefragt", "wecken", SPARRING), ("T-2", "laeuft", "eskalieren", STAB)])
        self.assertEqual(self.verweigert(), [])
        self.assertEqual(self.eskalationen(), [("T-2", takt.WARTEFRIST_GRUND)])
        self.assertEqual(self.empfaenger_der_eskalation("T-2"), [STAB])

    def test_s765_termin_gruender_und_sparring_genau_eine_an_den_stab(self):
        """Antwort 2: Ein laufender Termin wartet auf Gruender und das Sparring, beide mit der Stelle Stab. Nach Ablauf genau eine Eskalation an den Stab, die beide
        nennt; der zweite Wartende ist nur gebucht (Nachweis `an` Stab, `nachricht` leer, `mit` die gesendete). Ein weiterer Durchgang sendet nichts. Der
        Architekt als dritter Teilnehmer bekommt weiter seine zweite Meldung. Am alten Stand: REFUSED empfaenger_fehlt für das Sparring."""
        self.termin("T-1", teilnehmer=("a1-po", "gruender", SPARRING, ARCHITEKT), alt=120, status="laeuft")
        self.assertEqual(sorted((g["id"], g["an"]) for g in self.auswerten()), sorted([("T-1", ARCHITEKT), ("T-1", STAB)]), "eine an den Stab, nicht zwei")
        self.assertEqual(self.auswerten(), [])
        self.assertEqual(sorted(self.post()), sorted([("takt", ARCHITEKT, NOTIZ, "wartefrist:T-1:laeuft"), ("takt", STAB, ESKALATION, "wartefrist:T-1:laeuft")]))
        with kern.lesen() as db:
            an_den_stab = db.execute("SELECT * FROM nachrichten WHERE an = ?", (STAB,)).fetchall()
        self.assertEqual(len(an_den_stab), 1, "je Gegenstand und Stelle genau eine Nachricht")
        self.assertTrue(any(isinstance(wert, str) and "Gruender und das Sparring" in wert for wert in tuple(an_den_stab[0])), "die eine nennt beide")
        nachweise = [n for n in self.nachweise() if n[1] == STAB]
        self.assertEqual(len(nachweise), 2, "beide Wartenden sind gebucht")
        gesendet, gebucht = nachweise
        self.assertTrue(gesendet[2])
        self.assertEqual(gesendet[3], "")
        self.assertEqual(gebucht, ("T-1", STAB, "", gesendet[2]), "der zweite nur mit Nachweis an Stab")
        self.assertEqual(self.verweigert(), [])
        self.assertEqual(self.eskalationen(), [("T-1", takt.WARTEFRIST_GRUND)])
        self.assertEqual(self.empfaenger_der_eskalation("T-1"), [STAB])

    def test_s765_ohne_auswertung_nichts(self):
        """Ist der Aufruf im Takt entfernt (`_wartefrist_auswerten` ersetzt), entsteht nach Ablauf zu keiner der drei Tabellen etwas. Mit ihm je Tabelle die
        erwartete Nachricht."""
        self.aussenschritt("AS-1", alt=700, status="in_arbeit", bediener=SPARRING, bezug="Z-1")
        self.freigabe("A-1", alt=700)
        self.termin("T-1", teilnehmer=("a1-po", SPARRING), alt=120, status="laeuft")
        with mock.patch.object(takt, "_wartefrist_auswerten", return_value=[]) as entfernt:
            self.durchgang()
        entfernt.assert_called_once()
        self.assertEqual((self.post(), self.marken(), self.gemeldet(), self.verweigert(), self.eskalationen()), ([], [], [], [], []))
        self.durchgang()
        self.assertEqual(sorted(self.post()), [("takt", STAB, ESKALATION, "wartefrist:A-1:offen"), ("takt", STAB, ESKALATION, "wartefrist:AS-1:in_arbeit"),
                                               ("takt", STAB, ESKALATION, "wartefrist:T-1:laeuft")])
        self.assertEqual(self.verweigert(), [])

    # --- Negativtests je Tabelle ---------------------------------------------------------------------------------------------------------------------

    def test_s765_negativ_empfaenger_leer_je_tabelle(self):
        """Ist die nächste Stelle des Wartenden leer, fehlt sie, ist sie `offen` oder ungültig, steht nach Ablauf je Gegenstand einmal REFUSED
        empfaenger_fehlt, ohne Nachricht und ohne Eskalation, auch im zweiten Durchgang nur einmal: Außenschritt in_arbeit und Termin laeuft (Sparring),
        Freigabe offen (Gruender). Gegenprobe mit den ausgelieferten Daten: je eine Eskalation an den Stab."""
        faelle = (("", "aussenschritt"), (None, "termin"), ("offen", "freigabe"), ("stab", "termin"), (["Stab"], "aussenschritt"))
        erwartet = []
        for nummer, (wert, tabelle) in enumerate(faelle, 1):
            kennung = {"aussenschritt": "AS", "termin": "T", "freigabe": "A"}[tabelle] + f"-{nummer}"
            wer = "gruender" if tabelle == "freigabe" else SPARRING
            daten = copy.deepcopy(uebergaenge_warten.laden())
            if wert is None:
                del daten[uebergaenge_warten.NAECHSTE_STELLE][wer]
            else:
                daten[uebergaenge_warten.NAECHSTE_STELLE][wer] = wert
            with self.subTest(tabelle=tabelle, wert=wert):
                if tabelle == "aussenschritt":
                    self.aussenschritt(kennung, alt=700, status="in_arbeit", bediener=SPARRING, bezug=f"Z-{nummer}")
                elif tabelle == "termin":
                    self.termin(kennung, teilnehmer=("a1-po", SPARRING), alt=120, status="laeuft")
                else:
                    self.freigabe(kennung, alt=700)
                with mock.patch.object(uebergaenge_warten, "laden", return_value=daten):
                    for _ in range(2):
                        self.assertEqual(self.auswerten(), [])
                erwartet.append((kennung, "empfaenger_fehlt"))
                self.assertEqual(self.verweigert(), erwartet, "je Gegenstand genau einmal")
        self.assertEqual((self.post(), self.gemeldet(), self.eskalationen()), ([], [], []))
        self.aussenschritt("AS-9", alt=700, status="in_arbeit", bediener=SPARRING, bezug="Z-9")
        self.termin("T-9", teilnehmer=("a1-po", SPARRING), alt=120, status="laeuft")
        self.freigabe("A-9", alt=700)
        self.assertEqual(sorted((g["id"], g["an"]) for g in self.auswerten()), [("A-9", STAB), ("AS-9", STAB), ("T-9", STAB)], "Gegenprobe")
        self.assertEqual(len(self.verweigert()), len(faelle))


class Daten(unittest.TestCase):
    """Die nächste Stelle als Daten: Jeder mögliche Wartende der drei Tabellen hat eine Stelle, also kein empfaenger_fehlt mit den ausgelieferten Daten."""

    def test_s765_naechste_stelle_sparring_stab(self):
        self.assertEqual(uebergaenge_warten.naechste_stelle(SPARRING), uebergaenge_warten.STELLE_STAB)
        self.assertEqual(uebergaenge_warten.naechste_stelle("gruender"), uebergaenge_warten.STELLE_STAB)
        self.assertEqual(uebergaenge_warten.naechste_stelle("architekt"), uebergaenge_warten.STELLE_ZWEITE_MELDUNG)
        for wer in (*kern.MENSCHEN, "architekt"):
            with self.subTest(wer=wer):
                self.assertIsNotNone(uebergaenge_warten.naechste_stelle(wer), "jeder Wartende hat eine Stelle")
        for wer in ("beirat", "", None, "Sparring"):
            with self.subTest(wer=wer):
                self.assertIsNone(uebergaenge_warten.naechste_stelle(wer), "ein unbekannter Wartender hat keine")
        warten = uebergaenge_warten.laden()
        for name in ("aussenschritt", "freigabe", "termin"):
            for zustand, regel in warten["tabellen"][name]["zustaende"].items():
                if regel["warten"]:
                    with self.subTest(tabelle=name, zustand=zustand):
                        self.assertEqual(regel.get("empfaenger"), "wartender", "Antwort 4: empfaenger wartender bleibt")


if __name__ == "__main__":
    unittest.main()
