"""S-763 (Nachbesserung A-k21, AS-362, BF-397; H-17, F-127, Z-38): Wartezustand wartet_mensch in den Tabellen von Story (1440 min), Ziel und Planung
(700 min), alle eskalieren. Nach Ablauf der Frist sendet der Aufrufer im Betrieb (`takt._wartefrist_auswerten`, je Durchgang des Takts) genau eine
Nachricht an die nächste Stelle: Wartet der Gründer, an das Sparring; wartet der Zustand nur auf das Sparring (Feld `empfaenger` sparring), an Gruender.
`takt._wartefrist_senden` liest die Stelle aus `uebergaenge_warten.naechste_stelle_wartet_mensch` und ruft genau einmal `eskalation.melden` (Grund
wartefrist; ein Mensch bekommt sie als escalation.raise, Vorgang `wartefrist:<Kennung>:wartet_mensch`). Nie an den Stab (S-733, D-6). Vor Ablauf nichts;
ohne belegte Stelle einmal REFUSED `empfaenger_fehlt`, nichts gesendet.

Die Uhr ist `kern.jetzt`, gestellt im Test (`test_staffel.Uhr`). Der Schalter `wartefrist_auswerten` ist ausgeliefert aus; diese Tests schalten ihn nur in
der Fixture ein (laufzeit/modell.json). Jeder Test ist am Stand vor S-763 rot: Dort eskaliert wartet_mensch nach Ablauf an den Stab, ein Zustand mit
`empfaenger` sparring gilt im Statuslint als ungültig und wartet in `menschwarten.liste` trotzdem auf Gruender, und `naechste_stelle_wartet_mensch` fehlt.

Dateiname in test_[k-z]*.py (Suite org-plattform-2)."""
import copy
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER  # noqa: F401  (setzt sys.path)
from test_wartefrist import ESKALATION, STAB, Grundlage

import kern
import menschwarten
import statuslint
import takt
import uebergaenge
import uebergaenge_warten

WM = menschwarten.STATUS
SPARRING = "sparring"


class WartetMensch(Grundlage):
    """k1 mit eingeschaltetem Schalter (nur in der Fixture)."""

    def setUp(self):
        super().setUp()
        self.schalten({"ein": True})

    def vorgang(self, kennung):
        return f"{takt.WARTEFRIST_MARKE}{kennung}:{WM}"

    def an_den_stab(self):
        """Nachrichten des Takts an den Stab zu einer Frist (Vorgang `wartefrist:`)."""
        return [p for p in self.post() if p[1] == STAB]

    def empfaenger_der_eskalation(self, kennung):
        with kern.lesen() as db:
            return [z["an"] for z in db.execute("SELECT p.an FROM eskalation_empfaenger p JOIN eskalationen e ON e.id = p.eskalation WHERE e.gegenstand = ?",
                                                (kennung,))]

    def ablauf_pruefen(self, kennung, frist, anlegen):
        """Eine Minute vor Ablauf in zwei Durchgängen nichts; zum Ablauf genau eine escalation.raise an das Sparring, auch nach zwei weiteren Durchgängen nur
        diese eine; Nachweis mit `an` sparring, kein empfaenger_fehlt, nichts an den Stab, eine Eskalation mit Grund wartefrist und nur dem Sparring."""
        anlegen(frist - 1)
        for _ in range(2):
            self.durchgang()
        self.assertEqual((self.post(), self.marken(), self.gemeldet(), self.verweigert(), self.eskalationen()), ([], [], [], [], []), "vor Ablauf nichts")
        self.um(1)
        for _ in range(3):
            self.durchgang()
        self.assertEqual(self.post(), [("takt", SPARRING, ESKALATION, self.vorgang(kennung))])
        self.assertEqual(self.gemeldet(), [(kennung, WM, "eskalieren", SPARRING)])
        self.assertEqual(self.verweigert(), [], "kein empfaenger_fehlt für wartet_mensch")
        self.assertEqual(self.an_den_stab(), [], "nie an den Stab (D-6)")
        self.assertEqual(self.eskalationen(), [(kennung, takt.WARTEFRIST_GRUND)])
        self.assertEqual(self.empfaenger_der_eskalation(kennung), [SPARRING])
        self.assertEqual(self.marken(), [self.vorgang(kennung)])

    def test_s763_story_wartet_mensch_genau_eine_an_das_sparring(self):
        """Story in wartet_mensch (1440, eskalieren), der Gründer wartet: Pflichttest über den Takt."""
        self.assertEqual(uebergaenge.laden()["story"]["wartezustaende"][WM], {"frist_min": 1440, "bei_ablauf": "eskalieren", "annahme": True, "empfaenger": "gruender"})
        self.ablauf_pruefen("S-1", 1440, lambda alt: self.eintrag("S-1", alt=alt))

    def test_s763_ziel_wartet_mensch_genau_eine_an_das_sparring(self):
        """Ziel in wartet_mensch (700, eskalieren): Pflichttest über den Takt."""
        self.assertEqual(takt._wartefrist_regel({"art": "ziel"}, WM, uebergaenge.laden()), (700, "eskalieren"))
        self.ablauf_pruefen("Z-1", 700, lambda alt: self.eintrag("Z-1", "ziel", alt=alt))

    def test_s763_planung_wartet_mensch_genau_eine_an_das_sparring(self):
        """Planung in wartet_mensch (700, eskalieren): Pflichttest über den Takt."""
        self.assertEqual(takt._wartefrist_regel({"art": "planung"}, WM, uebergaenge.laden()), (700, "eskalieren"))
        self.ablauf_pruefen("PL-1", 700, lambda alt: self.planung("PL-1", alt=alt))

    def test_s763_ohne_auswertung_nichts(self):
        """Ist der Aufruf im Takt entfernt (`_wartefrist_auswerten` ersetzt), entsteht nach Ablauf nichts. Mit ihm entsteht die Eskalation an das Sparring."""
        self.eintrag("S-1", alt=1440)
        self.eintrag("Z-1", "ziel", alt=700)
        self.planung("PL-1", alt=700)
        with mock.patch.object(takt, "_wartefrist_auswerten", return_value=[]) as entfernt:
            self.durchgang()
        entfernt.assert_called_once()
        self.assertEqual((self.post(), self.marken(), self.gemeldet(), self.verweigert(), self.eskalationen()), ([], [], [], [], []))
        self.durchgang()
        self.assertEqual(sorted(self.post()), sorted(("takt", SPARRING, ESKALATION, self.vorgang(k)) for k in ("S-1", "Z-1", "PL-1")))

    def test_s763_nur_sparring_wartet_eskaliert_an_gruender(self):
        """Wartet der Zustand nur auf das Sparring (Kopie der Daten mit `empfaenger` sparring an der Story), steht er in `menschwarten.liste` mit `an`
        sparring, und nach Ablauf geht genau eine escalation.raise an Gruender, kein empfaenger_fehlt, nichts an den Stab. Der Wert ist für den Statuslint gültig.
        Gegenprobe ohne die Kopie: an das Sparring."""
        daten = copy.deepcopy(uebergaenge.laden())
        daten["story"]["wartezustaende"][WM]["empfaenger"] = SPARRING
        self.assertEqual(statuslint.empfaenger_befunde(daten), [], "sparring ist ein gültiger Empfänger")
        self.eintrag("S-1", alt=1439)
        with mock.patch.object(uebergaenge, "laden", return_value=daten):
            with kern.lesen() as db:
                self.assertEqual([(e["kennung"], e["an"]) for e in menschwarten.liste(db) if e["art"] == "story"], [("S-1", SPARRING)])
            self.assertEqual(self.auswerten(), [], "vor Ablauf nichts")
            self.um(1)
            for runde in range(2):
                gesendet = self.auswerten()
                self.assertEqual([(g["id"], g["an"]) for g in gesendet], [("S-1", "gruender")] if runde == 0 else [])
        self.assertEqual(self.post(), [("takt", "gruender", ESKALATION, self.vorgang("S-1"))])
        self.assertEqual(self.gemeldet(), [("S-1", WM, "eskalieren", "gruender")])
        self.assertEqual(self.verweigert(), [], "auch wenn er nur auf das Sparring wartet: kein empfaenger_fehlt")
        self.assertEqual(self.an_den_stab(), [])
        self.eintrag("S-2", alt=1440)
        self.assertEqual([(g["id"], g["an"]) for g in self.auswerten()], [("S-2", SPARRING)], "Gegenprobe mit den ausgelieferten Daten")

    def test_s763_negativ_ohne_stelle_empfaenger_fehlt_einmal(self):
        """Negativtest: Ist die Stelle des Gründers in `naechste_stelle_wartet_mensch` leer, fehlt sie, ist sie der Stab, Gruender selbst oder ungültig, oder
        fehlt die Tabelle, steht nach Ablauf je Story einmal REFUSED empfaenger_fehlt in der Kette, ohne Nachricht und ohne Eskalation, auch im zweiten
        Durchgang nur einmal. Gegenprobe mit den ausgelieferten Daten: an das Sparring."""
        faelle = {"S-1": "", "S-2": None, "S-3": "Stab", "S-4": "gruender", "S-5": "offen", "S-6": ["sparring"], "S-7": "Sparring", "S-8": "ohne_tabelle"}
        for kennung, wert in faelle.items():
            daten = copy.deepcopy(uebergaenge_warten.laden())
            if wert == "ohne_tabelle":
                del daten[uebergaenge_warten.NAECHSTE_STELLE_WARTET_MENSCH]
            elif wert is None:
                del daten[uebergaenge_warten.NAECHSTE_STELLE_WARTET_MENSCH]["gruender"]
            else:
                daten[uebergaenge_warten.NAECHSTE_STELLE_WARTET_MENSCH]["gruender"] = wert
            with self.subTest(kennung=kennung, wert=wert):
                self.eintrag(kennung, alt=1440)
                with mock.patch.object(uebergaenge_warten, "laden", return_value=daten):
                    for _ in range(2):
                        self.assertEqual(self.auswerten(), [])
                self.assertEqual(self.verweigert()[-1], (kennung, "empfaenger_fehlt"))
        self.assertEqual(sorted(self.verweigert()), sorted((k, "empfaenger_fehlt") for k in faelle), "je Story genau einmal")
        self.assertEqual((self.post(), self.gemeldet(), self.eskalationen()), ([], [], []))
        self.eintrag("S-9", alt=1440)
        self.assertEqual([(g["id"], g["an"]) for g in self.auswerten()], [("S-9", SPARRING)])
        self.assertEqual(self.post(), [("takt", SPARRING, ESKALATION, self.vorgang("S-9"))])


class Daten(unittest.TestCase):
    """Die nächste Stelle für wartet_mensch als Daten; die Tabelle `naechste_stelle` für Außenschritte, Freigaben und Termine bleibt, wie sie ist."""

    def test_s763_naechste_stelle_wartet_mensch_aus_den_daten(self):
        self.assertEqual(uebergaenge_warten.naechste_stelle_wartet_mensch("gruender"), SPARRING)
        self.assertEqual(uebergaenge_warten.naechste_stelle_wartet_mensch(SPARRING), "gruender")
        for wer in ("architekt", "stabs-agent", "", None, "hinweis", ["gruender"]):
            with self.subTest(wer=wer):
                self.assertIsNone(uebergaenge_warten.naechste_stelle_wartet_mensch(wer))
        for daten in (None, {}, {uebergaenge_warten.NAECHSTE_STELLE_WARTET_MENSCH: "sparring"}, {uebergaenge_warten.NAECHSTE_STELLE_WARTET_MENSCH: {}},
                      {uebergaenge_warten.NAECHSTE_STELLE_WARTET_MENSCH: {"gruender": "Stab"}}, {uebergaenge_warten.NAECHSTE_STELLE_WARTET_MENSCH: {"gruender": "gruender"}}):
            with self.subTest(daten=daten):
                self.assertIsNone(uebergaenge_warten.naechste_stelle_wartet_mensch("gruender", daten if daten is not None else []))
        # S-765 (geänderte Testerwartung): Wert des Gründers zu F7 gesetzt, Gruender 11.12.2026 (`sparring`: Stab); sonst unverändert.
        self.assertEqual(uebergaenge_warten.laden()["naechste_stelle"], {"gruender": "Stab", "architekt": "zweite_meldung", "sparring": "Stab"},
                         "für Außenschritte, Freigaben und Termine unverändert")
        self.assertEqual(uebergaenge_warten.WARTENDE_MENSCHEN, ("gruender", "sparring"))
        self.assertTrue(set(uebergaenge_warten.WARTENDE_MENSCHEN) <= set(kern.MENSCHEN))
        self.assertIn(SPARRING, uebergaenge.EMPFAENGER)


if __name__ == "__main__":
    unittest.main()
