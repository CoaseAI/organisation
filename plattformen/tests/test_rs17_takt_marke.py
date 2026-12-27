"""RS-17 (Feature FK-38, Quelle OPL-111): Prüf- und Messläufe mit lebender Takt-Marke zählen für Is-alive als Bewegung.

Ein Prüf- oder Messlauf des Takts nimmt keine Story-Sperre und hat keinen Lauf des Launchers. Bisher galt eine Story in diesem Lauf als „steht“. Jetzt liest
Is-alive die Marken unter `laufzeit/takt_arbeit/` über `einspielen.arbeit_lesen` (liest nur, löscht nichts): Eine lebende Marke der Art prueflauf (Gegenstand
die Story) oder messlauf (Gegenstand messlauf:<ML-n> eines Messlaufs der Story) heißt lebt und bewegt, also „läuft“, nur solange sie lebt. Ohne lebende Marke
gilt alles wie vorher, auch die Frist eines offenen Messlaufs.

Echte Zeilen in der Datenbank, echte Marken: die lebende über `einspielen.arbeit_beginnen` mit dem Prozess des Tests, die tote mit derselben PID und anderer
Startzeit (wie `test_is_alive.IsAlive.lauf` mit lebend=False). Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2)."""
import os
from datetime import timedelta

from hilfe import FirmaTest

import einspielen
import is_alive
import is_alive_wecken
import kern
import takt


def vor(minuten):
    return (kern.jetzt() - timedelta(minutes=minuten)).isoformat(timespec="seconds")


TOT = ("Thu Jan  1 00:00:00 1970", "bsd:1.0")  # Startzeit, die der Prozess des Tests nie hat: dieselbe PID gilt als tot


class TaktMarke(FirmaTest):
    def story(self, alt=60, kennung="S-1", status="in_arbeit"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, team, claim_agent, ersteller, erstellt, geaendert) "
                       "VALUES (?, 'story', 'f', 'w', 'z', 'k', 'q', ?, 'A1', 'a1-autor-1', 'a1-po', ?, ?)", (kennung, status, vor(alt), vor(alt)))
        return kennung

    def messlauf(self, story="S-1", alt=30):
        """Ein offener Messlauf der Story, angefordert vor `alt` Minuten."""
        with kern.transaktion() as db:
            runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()["runde"]
            kennung = kern.neue_id(db, "ML")
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, auswahl) "
                       "VALUES (?, 'organisation', ?, ?, 'A1', ?, 'unittest', 'angefordert', 'a1-po', ?, '')", (kennung, story, runde, "a" * 40, vor(alt)))
        return kennung

    def marke(self, art, gegenstand, lebend=True):
        """Lebend: die Marke des Takts wie in `takt._starten`. Tot: dieselbe PID mit einer Startzeit, die der Prozess nicht hat."""
        if lebend:
            datei = einspielen.arbeit_beginnen(art, gegenstand)
            self.assertIsNotNone(datei)
            self.addCleanup(einspielen.arbeit_beenden, datei)
            return datei
        datei = kern.laufzeit() / einspielen.TAKT_ARBEIT / f"{os.getpid()}-tot-{art}.json"
        kern.json_schreiben(datei, {"art": art, "gegenstand": gegenstand, "pid": os.getpid(), "start": TOT[0], "start_genau": TOT[1]})
        return datei

    def pruefen(self, kennung="S-1", spaeter=0):
        with kern.lesen() as db:
            story = db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone()
            return is_alive.pruefen(db, story, jetzt=kern.jetzt() + timedelta(minutes=spaeter))

    def signale(self, befund):
        return befund["zustand"], befund["lebt"], befund["bewegt"], befund["takt_arbeit"]

    # --- k1 ----------------------------------------------------------------------

    def test_rs17_prueflauf_marke_zaehlt_als_bewegung(self):
        """k1: Eine lebende Marke prueflauf mit der Story als Gegenstand, ebenso messlauf mit einem Messlauf der Story, heißt lebt und bewegt: „läuft“.
        Die Definition von lebt aus dem Launcher bleibt (`laeufe` leer); eine Marke für eine andere Story zählt dort nicht."""
        self.story()
        self.assertEqual(self.pruefen()["zustand"], "steht", "ohne Marke wie bisher")
        marke = self.marke("prueflauf", "S-1")
        befund = self.pruefen()
        self.assertEqual(self.signale(befund), ("laeuft", True, True, [{"art": "prueflauf", "gegenstand": "S-1"}]))
        self.assertEqual(befund["laeufe"], [], "kein Lauf des Launchers, lebt kommt aus der Marke")
        self.assertIsNone(befund["begruendung"])
        einspielen.arbeit_beenden(marke)

        ml = self.messlauf(alt=120)  # die Frist des offenen Messlaufs (60 min) ist abgelaufen
        self.assertEqual(self.pruefen()["zustand"], "steht")
        self.marke("messlauf", f"messlauf:{ml}")
        self.assertEqual(self.signale(self.pruefen()), ("laeuft", True, True, [{"art": "messlauf", "gegenstand": f"messlauf:{ml}"}]))

        self.story(kennung="S-2")
        self.assertEqual(self.signale(self.pruefen("S-2")), ("steht", False, False, []), "die Marken von S-1 zählen nicht für S-2")
        with kern.lesen() as db:
            alle = {e["story"]: e["zustand"] for e in is_alive.pruefen_alle(db)}
        self.assertEqual(alle, {"S-1": "laeuft", "S-2": "steht"}, "auch über pruefen_alle")

    # --- k2 ----------------------------------------------------------------------

    def test_rs17_ohne_marke_gilt_frist_unveraendert(self):
        """k2: Ohne lebende Marke wartet die Story auf den offenen Messlauf mit seiner Frist und steht danach, wie bisher. Die Marke zählt nur, solange
        sie lebt: Nach ihrem Ende gilt wieder die Frist."""
        self.story(alt=120)
        ml = self.messlauf(alt=30)
        befund = self.pruefen()
        self.assertEqual((befund["zustand"], befund["takt_arbeit"]), ("wartet", []))
        self.assertEqual((befund["begruendung"]["grund"], befund["begruendung"]["auf"], befund["begruendung"]["frist_min"]), ("messlauf", ml, 60))
        nach_frist = self.pruefen(spaeter=45)
        self.assertEqual(nach_frist["zustand"], "steht")
        self.assertIn("messlauf", [a["grund"] for a in nach_frist["abgelaufen"]])

        marke = self.marke("messlauf", f"messlauf:{ml}")
        self.assertEqual(self.pruefen(spaeter=45)["zustand"], "laeuft", "solange die Marke lebt")
        einspielen.arbeit_beenden(marke)
        self.assertEqual(self.signale(self.pruefen(spaeter=45)), ("steht", False, False, []), "danach wieder die Frist")
        self.assertEqual(self.pruefen()["begruendung"]["frist_min"], 60)

    # --- k3 ----------------------------------------------------------------------

    def test_rs17_ohne_lauf_steht(self):
        """k3: Ohne Marke und ohne Lauf bleibt „steht“. Marken anderer Stories und anderer Arten (einarbeiten) machen daraus nichts."""
        self.story()
        self.assertEqual(self.signale(self.pruefen()), ("steht", False, False, []))
        self.story(kennung="S-2")
        fremd = self.messlauf(story="S-2")
        self.marke("prueflauf", "S-2")
        self.marke("messlauf", f"messlauf:{fremd}")
        self.marke("einarbeiten", "S-1")
        self.marke("messlauf", "messlauf:ML-999")  # ein Messlauf, den es nicht gibt
        befund = self.pruefen()
        self.assertEqual(self.signale(befund), ("steht", False, False, []))
        self.assertEqual([a["grund"] for a in befund["abgelaufen"]], ["uebergabe"])

    def test_rs17_tote_marke_zaehlt_nicht(self):
        """k3: Eine Marke, deren Prozess weg ist, zählt nicht, für prueflauf wie für messlauf. Is-alive löscht sie nicht."""
        self.story()
        ml = self.messlauf(alt=120)
        tot_pruef = self.marke("prueflauf", "S-1", lebend=False)
        tot_mess = self.marke("messlauf", f"messlauf:{ml}", lebend=False)
        self.assertEqual(einspielen.arbeit_lesen(), [], "tote Marken liefert arbeit_lesen nicht")
        self.assertEqual(self.signale(self.pruefen()), ("steht", False, False, []))
        self.assertTrue(tot_pruef.exists() and tot_mess.exists(), "Is-alive liest nur")

    # --- arbeit_lesen ------------------------------------------------------------

    def test_rs17_arbeit_lesen_loescht_nichts(self):
        """k1: `arbeit_lesen` liefert Art und Gegenstand der lebenden Marken und löscht nichts, auch keine tote oder unlesbare. `laufende_arbeit` bleibt,
        wie es war: Es räumt die tote Marke und zählt die unlesbare als laufend."""
        lebend = self.marke("prueflauf", "S-1")
        tot = self.marke("messlauf", "messlauf:ML-9", lebend=False)
        unlesbar = kern.laufzeit() / einspielen.TAKT_ARBEIT / "kaputt.json"
        unlesbar.write_text("{", encoding="utf-8")
        self.assertEqual(einspielen.arbeit_lesen(), [{"art": "prueflauf", "gegenstand": "S-1"}])
        self.assertEqual(einspielen.arbeit_lesen(), [{"art": "prueflauf", "gegenstand": "S-1"}], "zweimal gelesen, dasselbe")
        self.assertTrue(lebend.exists() and tot.exists() and unlesbar.exists(), "nichts gelöscht")

        self.assertEqual(sorted(einspielen.laufende_arbeit()), ["S-1", "unlesbar"])
        self.assertFalse(tot.exists(), "laufende_arbeit räumt die tote Marke wie bisher")
        self.assertTrue(lebend.exists() and unlesbar.exists())

    # --- Wecken am Fakt ------------------------------------------------------------

    def test_rs17_warten_auf_messlauf_bleibt_gemerkt_solange_die_marke_lebt(self):
        """Folge von k1 für `is_alive_wecken`: Läuft die Story nur durch die Marke des Messlaufs, bleibt das gemerkte Warten auf ihn stehen, und nach dem
        Ende des Laufs weckt die Plattform am Fakt wie bisher. Sonst vergäße „läuft“ das Warten, und die Story fiele erst als „steht“ auf."""
        self.story()
        ml = self.messlauf(alt=30)
        self.assertEqual(self.reagieren(), [])
        self.assertEqual(self.gemerkt(), ["isalive:warten:S-1"])
        marke = self.marke("messlauf", f"messlauf:{ml}")
        self.assertEqual(self.pruefen()["zustand"], "laeuft")
        self.assertEqual(self.reagieren(), [])
        self.assertEqual(self.gemerkt(), ["isalive:warten:S-1"], "das Warten bleibt gemerkt")
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'gruen', beendet = ? WHERE id = ?", (kern.jetzt_iso(), ml))
        einspielen.arbeit_beenden(marke)
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "geweckt", "fakt": f"messlauf {ml}"}])

    def reagieren(self):
        return is_alive_wecken.reagieren(kern.modell(), takt._naechster_akteur, [], [], [])

    def gemerkt(self):
        with kern.lesen() as db:
            return [z["schluessel"] for z in db.execute("SELECT schluessel FROM takt_versuche WHERE schluessel LIKE 'isalive:warten:%' ORDER BY schluessel")]
