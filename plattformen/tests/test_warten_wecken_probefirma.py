"""S-1755 (F-361 k2): In der Probefirma ist jede wartende Story spätestens 20 Minuten nach Ablauf ihrer Frist geweckt oder eskaliert; wartet sie ohne Frist
auf einen Fakt, spätestens 20 Minuten nach dessen Eintritt.

Die Uhr ist gestellt (`kern.jetzt`), der Takt läuft alle INTERVALL_MIN Minuten (Annahme) mit seinen beiden Schritten zum Warten: `_hindernisse_fuehren` und
`_is_alive_reagieren`. Je Grund aus `is_alive.json` ein Fall mit Gutfall (Weckruf oder Eskalation in der Grenze) und Negativfall (vorher nichts). Die
Probefirma hat keinen Gründer und keinen Architekten (SV-22); Wartende auf einen Menschen sind darum kein Fall. Wo der Wartegrund aus einer Planung, einem
Etappenlauf oder dem Hauptzweig käme, ersetzt der Test nur die Funktion, die den Fakt liefert."""
from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest

import eskalation
import etappenlauf
import is_alive
import kern
import messlauf
import planung
import rahmen
import takt

GRENZE_MIN = 20
INTERVALL_MIN = 5

# Grund: Frist in Minuten ab Beginn des Wartens (is_alive.json, uebergaenge_warten.json)
MIT_FRIST = {"aussenschritt": 700, "termin": 60, "messlauf": 60, "plattformarbeit": 60, "uebergabe": 10, "planlinter_verstoss": 60,
             "planlinter_ungueltig": 60, "messplan_veraltet": 60, "messplan_daten_ungueltig": 60, "etappenlauf_offen": 60, "nachmessung": 60}
OHNE_FRIST = ("zurueckgestellt", "ohne_planung", "planung_nicht_freigegeben", "vorgaenger_offen", "abhaengigkeit_offen", "staffel_fenster_voll",
              "etappenlauf_rot", "etappenlauf_nacharbeit", "hauptzweig_reserviert", "konfiguration_ungueltig")
FAKT_NACH_MIN = 3000  # so lange steht der Fakt aus, länger als jede Frist


class WartenUndWecken(FirmaTest):
    def setUp(self):
        super().setUp()
        self.beginn = kern.jetzt()
        self.minute = 0
        self.takt_min = 1
        uhr = mock.patch.object(kern, "jetzt", lambda: self.beginn + timedelta(minutes=self.minute))
        uhr.start()
        self.addCleanup(uhr.stop)

    # --- Hilfen ---------------------------------------------------------------

    def zeit(self, minute=0):
        return (self.beginn + timedelta(minutes=minute)).isoformat(timespec="seconds")

    def sql(self, text, *werte):
        with kern.transaktion() as db:
            db.execute(text, werte)

    def ersetze(self, modul, name, wert):
        ersatz = mock.patch.object(modul, name, wert)
        ersatz.start()
        self.addCleanup(ersatz.stop)

    def story(self, status="in_arbeit", kennung="S-1", bericht_fertig=0):
        self.sql("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, team, claim_agent, ersteller, erstellt, geaendert, "
                 "bericht_fertig) VALUES (?, 'story', 'f', 'w', 'z', 'k', 'q', ?, 'A1', ?, 'a1-po', ?, ?, ?)",
                 kennung, status, "a1-autor-1" if status in ("gezogen", "in_arbeit") else None, self.zeit(), self.zeit(), bericht_fertig)

    def nachrichten(self):
        with kern.lesen() as db:
            return [(z["an"], z["code"]) for z in db.execute("SELECT an, code FROM nachrichten WHERE vorgang = 'S-1' ORDER BY rowid")]

    def takt_bis(self, ende, uebersprungen=()):
        """Jeder Durchgang bis Minute `ende`. Liefert [(Minute, Empfänger, Code)] der in dieser Spanne entstandenen Nachrichten."""
        neu = []
        while self.takt_min <= ende:
            self.minute, vorher = self.takt_min, len(self.nachrichten())
            m = kern.modell()
            takt._hindernisse_fuehren(m)
            takt._is_alive_reagieren(m, takt._naechster_akteur, [], [dict(u) for u in uebersprungen], [])
            neu += [(self.minute, *n) for n in self.nachrichten()[vorher:]]
            self.takt_min += INTERVALL_MIN
        return neu

    def grund(self):
        with kern.lesen() as db:
            befund = is_alive.pruefen(db, db.execute("SELECT * FROM eintraege WHERE id = 'S-1'").fetchone())
        return befund["begruendung"] and befund["begruendung"]["grund"]

    # --- Warten mit Frist ------------------------------------------------------

    def warten_mit_frist(self, grund):
        """Richtet das Warten ab Minute 0 ein."""
        if grund == "nachmessung":
            self.story(bericht_fertig=1)
            self.ersetze(messlauf, "nachmessung_stand", lambda db, m, e: ("fehlt", [{"produkt": "beispiel", "pruefung": "test"}]))
            self.ersetze(messlauf, "nachmessung_wartet_seit", lambda db, e, f: self.beginn)
        elif grund.startswith(("planlinter_", "messplan_")):
            self.story("bereit")
            self.ersetze(planung, "ziehbar", lambda db, story: (False, grund))
        elif grund == "etappenlauf_offen":
            self.story("bereit")
            self.ersetze(planung, "ziehbar", lambda db, story: (False, "etappenlauf_offen"))
            self.ersetze(etappenlauf, "wartelage_ziehen", lambda db, story: [(grund, "EL-1", self.beginn)])
        else:
            self.story()
        if grund == "aussenschritt":
            self.sql("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                     "VALUES ('AS-1', 'werkzeug', 'S-1', 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'a1-po', ?)", self.zeit())
        elif grund == "termin":
            self.sql("INSERT INTO termine (id, thema, story, runden, teilnehmer, zeitpunkt, status, von, erstellt) "
                     "VALUES ('T-1', 't', 'S-1', 1, '[]', ?, 'angefragt', 'a1-po', ?)", self.zeit(), self.zeit())
        elif grund == "messlauf":
            self.sql("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                     "VALUES ('ML-1', 'beispiel', 'S-1', 1, 'A1', 'c', 'test', ?, 'a1-autor-1', ?)", messlauf.OFFEN[0], self.zeit())
        elif grund == "plattformarbeit":
            self.sql("INSERT INTO sperren (agent, gegenstand, run, ablauf) VALUES ('plattform', 'S-1', 'run-plattform', ?)", self.zeit(10000))

    def frist_fall(self, grund):
        frist = MIT_FRIST[grund]
        self.warten_mit_frist(grund)
        self.assertEqual(self.grund(), grund)
        self.assertEqual(self.takt_bis(frist), [], "Negativfall: innerhalb der Frist wird weder geweckt noch eskaliert")
        neu = self.takt_bis(frist + GRENZE_MIN)
        self.assertTrue(neu, f"{grund}: {GRENZE_MIN} min nach der Frist weder geweckt noch eskaliert")
        self.assertLessEqual(neu[0][0], frist + GRENZE_MIN)

    def test_frist_aussenschritt(self):
        self.frist_fall("aussenschritt")

    def test_frist_termin(self):
        self.frist_fall("termin")

    def test_frist_messlauf(self):
        self.frist_fall("messlauf")

    def test_frist_plattformarbeit(self):
        self.frist_fall("plattformarbeit")

    def test_frist_uebergabe(self):
        self.frist_fall("uebergabe")

    def test_frist_planlinter_verstoss(self):
        self.frist_fall("planlinter_verstoss")

    def test_frist_planlinter_ungueltig(self):
        self.frist_fall("planlinter_ungueltig")

    def test_frist_messplan_veraltet(self):
        self.frist_fall("messplan_veraltet")

    def test_frist_messplan_daten_ungueltig(self):
        self.frist_fall("messplan_daten_ungueltig")

    def test_frist_etappenlauf_offen(self):
        self.frist_fall("etappenlauf_offen")

    def test_frist_nachmessung(self):
        self.frist_fall("nachmessung")

    def test_frist_zurueckgehaltene_story_wird_eskaliert(self):
        self.warten_mit_frist("messlauf")
        halt = [{"gegenstand": "S-1", "grund": "einwand_offen"}]
        self.assertEqual(self.takt_bis(60, halt), [], "Negativfall: innerhalb der Frist keine Eskalation")
        neu = self.takt_bis(60 + GRENZE_MIN, halt)
        self.assertEqual([(an, code) for _, an, code in neu], [("a1-po", "escalation.raise")], "nicht weckbar, also eskaliert")

    # --- Neues Warten nach einer Eskalation (BF-759) ----------------------------

    def eskaliert(self, grund, bis):
        """Erstes Warten läuft ab, bis Is-alive eskaliert ist."""
        self.warten_mit_frist(grund)
        neu = self.takt_bis(bis)
        self.assertEqual([code for _, _, code in neu].count("escalation.raise"), 1, neu)
        with kern.lesen() as db:
            self.assertIsNotNone(eskalation.offen(db, "S-1"))

    def schliessen(self):
        """Der Empfänger schließt die Eskalation und erledigt die Nachrichten zur Story."""
        self.sql("UPDATE eskalationen SET ende = ? WHERE gegenstand = 'S-1' AND ende = ''", self.zeit(self.minute))
        self.sql("UPDATE nachrichten SET status = 'erledigt', erledigt_ts = ? WHERE vorgang = 'S-1'", self.zeit(self.minute))

    def bewegung(self, minute):
        """Die Nachricht eines Agenten zur Story ohne Lauf: Bewegung, also eine neue Übergabe."""
        self.minute = minute
        self.sql("INSERT INTO nachrichten (id, von, an, code, decke, vorgang, frist, fingerprint, status, erstellt) "
                 "VALUES ('N-900', 'a1-po', 'a1-autor-1', 'info.share', 'auto', 'S-1', '', 'f', 'erledigt', ?)", self.zeit(minute))

    def neues_warten_fall(self, grund):
        frist, m = MIT_FRIST[grund], MIT_FRIST[grund] + 40
        self.eskaliert(grund, m - 1)
        self.minute = m
        self.schliessen()
        self.assertEqual(self.takt_bis(m + 9), [], "Negativfall: ohne neues Warten keine zweite Eskalation")
        beginn = m + 10
        self.bewegung(beginn)
        self.assertEqual(self.takt_bis(beginn + frist), [], "Negativfall: innerhalb der Frist wird weder geweckt noch eskaliert")
        self.assertEqual(self.grund(), grund)
        neu = self.takt_bis(beginn + frist + GRENZE_MIN)
        self.assertTrue(neu, f"{grund}: {GRENZE_MIN} min nach der neuen Frist weder geweckt noch eskaliert")
        self.assertLessEqual(neu[0][0], beginn + frist + GRENZE_MIN)

    def test_neues_warten_nach_geschlossener_eskalation_uebergabe(self):
        self.neues_warten_fall("uebergabe")

    def test_neues_warten_nach_geschlossener_eskalation_plattformarbeit(self):
        self.neues_warten_fall("plattformarbeit")

    def test_neues_warten_bei_offener_eskalation_ohne_zweite(self):
        self.eskaliert("uebergabe", 49)
        self.bewegung(50)
        neu = self.takt_bis(50 + 10 + 3 * GRENZE_MIN)
        self.assertEqual([code for _, _, code in neu if code == "escalation.raise"], [])

    # --- Warten ohne Frist auf einen Fakt ---------------------------------------

    def warten_auf_fakt(self, grund):
        """Richtet das Warten ein und liefert die Handlung, mit der der Fakt eintritt."""
        offen = [True]

        def eintreten():
            offen[0] = False

        if grund == "zurueckgestellt":
            self.story()
            self.ersetze(rahmen, "zurueckgestellt", lambda db: {"S-1"} if offen[0] else set())
        elif grund == "vorgaenger_offen":  # echte Kante, ohne Ersatz
            self.story()
            self.story("entwurf", "S-2")
            self.sql("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES ('S-1', 'S-2', 'a1-po', ?)", self.zeit())
            return lambda: self.sql("UPDATE eintraege SET status = 'abgenommen', geaendert = ? WHERE id = 'S-2'", self.zeit(self.minute))
        elif grund == "hauptzweig_reserviert":
            self.story(bericht_fertig=1)
            halter = [{"story": "S-9", "runde": 1, "produkt": "beispiel", "bis": self.zeit(10000)}]
            self.ersetze(is_alive, "hauptzweig_halter", lambda db, story, m=None: halter if offen[0] else [])
            self.ersetze(is_alive, "_halter_traegt", lambda *a: True)
        elif grund.startswith("etappenlauf_"):
            self.story("bereit")
            self.ersetze(planung, "ziehbar", lambda db, story: (False, "etappenlauf_offen") if offen[0] else (True, None))
            self.ersetze(etappenlauf, "wartelage_ziehen", lambda db, story: [(grund, "EL-1", None)] if offen[0] else [])
        else:
            self.story("bereit")
            self.ersetze(planung, "ziehbar", lambda db, story: (False, grund) if offen[0] else (True, None))
        return eintreten

    def fakt_fall(self, grund):
        eintreten = self.warten_auf_fakt(grund)
        self.assertEqual(self.grund(), grund)
        self.assertEqual(self.takt_bis(FAKT_NACH_MIN), [], "Negativfall: ohne den Fakt wird weder geweckt noch eskaliert")
        eintreten()
        neu = self.takt_bis(FAKT_NACH_MIN + GRENZE_MIN)
        self.assertTrue(neu, f"{grund}: {GRENZE_MIN} min nach dem Fakt nicht geweckt")
        self.assertLessEqual(neu[0][0], FAKT_NACH_MIN + GRENZE_MIN)
        self.assertEqual(neu[0][2], "auftrag_an", "am Fakt ein Weckruf, keine Eskalation")

    def test_fakt_zurueckgestellt(self):
        self.fakt_fall("zurueckgestellt")

    def test_fakt_ohne_planung(self):
        self.fakt_fall("ohne_planung")

    def test_fakt_planung_nicht_freigegeben(self):
        self.fakt_fall("planung_nicht_freigegeben")

    def test_fakt_vorgaenger_offen(self):
        self.fakt_fall("vorgaenger_offen")

    def test_fakt_abhaengigkeit_offen(self):
        self.fakt_fall("abhaengigkeit_offen")

    def test_fakt_staffel_fenster_voll(self):
        self.fakt_fall("staffel_fenster_voll")

    def test_fakt_etappenlauf_rot(self):
        self.fakt_fall("etappenlauf_rot")

    def test_fakt_etappenlauf_nacharbeit(self):
        self.fakt_fall("etappenlauf_nacharbeit")

    def test_fakt_hauptzweig_reserviert(self):
        self.fakt_fall("hauptzweig_reserviert")

    def test_fakt_konfiguration_ungueltig(self):
        self.fakt_fall("konfiguration_ungueltig")

    # --- blockiert: nicht von Is-alive geprüft, sondern über das Hindernis (S-468) --

    def blockiert(self):
        self.story("blockiert")
        self.sql("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                 "VALUES ('AS-1', 'werkzeug', 'S-1', 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'a1-po', ?)", self.zeit())
        self.sql("INSERT INTO hindernisse (id, story, art, kennung, von, ts) VALUES ('H-1', 'S-1', 'werkzeug', 'AS-1', 'a1-autor-1', ?)", self.zeit())

    def test_frist_blockiert_wird_eskaliert(self):
        frist = is_alive.laden()["eskalation"][0]["fristen"]["mensch_min"]
        self.blockiert()
        self.assertEqual(self.takt_bis(frist - 1), [], "Negativfall: vor der Frist keine Eskalation")
        neu = self.takt_bis(frist + GRENZE_MIN)
        self.assertEqual([(an, code) for _, an, code in neu], [("a1-po", "escalation.raise")])
        self.assertLessEqual(neu[0][0], frist + GRENZE_MIN)

    def test_fakt_hindernis_abgeschlossen(self):
        self.blockiert()
        self.ersetze(planung, "ziehbar", lambda db, story: (True, None))
        self.assertEqual(self.takt_bis(100), [], "Negativfall: ohne abgeschlossenen Schritt bleibt sie liegen")
        self.sql("UPDATE aussenschritte SET status = 'abgeschlossen' WHERE id = 'AS-1'")
        neu = self.takt_bis(100 + GRENZE_MIN)
        self.assertTrue(neu, "nach dem Abschluss des Hindernisses nicht geweckt")
        self.assertEqual(neu[0][2], "auftrag_an")

    # --- Vollständigkeit ---------------------------------------------------------

    def test_jeder_wartegrund_hat_einen_fall(self):
        gruende = is_alive.laden()["gruende"]
        self.assertEqual(set(gruende), set(MIT_FRIST) | set(OHNE_FRIST))
        self.assertEqual({g for g, regel in gruende.items() if regel.get("fakt") and "frist_aus" not in regel and regel["frist_min"] is None}, set(OHNE_FRIST))
        for name in (*(f"test_frist_{g}" for g in MIT_FRIST), *(f"test_fakt_{g}" for g in OHNE_FRIST)):
            self.assertTrue(hasattr(self, name), name)
