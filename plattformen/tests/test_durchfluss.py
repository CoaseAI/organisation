"""S-1056 (F-304, Z-45): Durchfluss. F3 (OPL-216): Eine erteilte Kriterienänderung nach der letzten Rückgabe ist eine plattformbelegte Ursache für
`fortsetzen`, wenn ein anderer wirklicher Akteur sie erteilt hat als der, der fortsetzt. Die Rückgaben, Anträge, Freigaben und Fortsetzungen stehen als Daten.

Der Dateiname liegt in test_[a-j]*.py (Suite org-plattform) und importiert kein Testmodul aus [k-z].
"""
import json
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest

import backlog
import bus
import kern
import messlauf
import nachweis
import takt
import test_einarbeiten

FRUEH, MITTE, SPAET = "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:05+00:00", "2026-01-01T00:00:10+00:00"


class KriteriumAlsUrsache(FirmaTest):
    def rueckgabe(self, story, ts=MITTE):
        with kern.transaktion() as db:
            db.execute("INSERT INTO rueckgaben (id, eintrag, runde, art, kriterium, automatisch, grund, von, ts, ursache) "
                       "VALUES (?, ?, 1, 'sonstiges', '', 0, 'geht nicht', 'a1-autor-1', ?, 'kriterium')", (kern.neue_id(db, "RK"), story, ts))

    GRUENDER = ("mensch:gruender", "terminal")
    ARCHITEKT = ("unternehmensarchitekt", "chat")
    STAB = ("mensch:gruender", "stab_sitzung")
    FORT_SPARRING = {"agent": "mensch:sparring", "art_akteur": "mensch", "herkunft": "terminal"}
    FORT_ARCHITEKT = {"agent": "unternehmensarchitekt", "art_akteur": "agent", "architekt_weg": True, "auftrag": {"art": "vollmacht"}}
    FORT_STAB = {"agent": "mensch:gruender", "art_akteur": "mensch", "herkunft": "sitzung:s1"}

    def antrag(self, story, status="angenommen", entschieden=SPAET, erteilt_von=GRUENDER, freigabe_status="erteilt"):
        """Antrag samt Freigabe als Daten; `erteilt_von` ist (akteur, weg) der Erteilung, None heißt ohne Freigabe."""
        with kern.transaktion() as db:
            freigabe = ""
            if erteilt_von is not None:
                freigabe = kern.neue_id(db, "F")
                db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt, akteur, weg) "
                           "VALUES (?, 'kriterium', '{}', 'w', 'w', 'r', 'r', 'n', 'a1-po', ?, ?, ?, ?)",
                           (freigabe, freigabe_status, FRUEH, *erteilt_von))
            db.execute("INSERT INTO kriterium_antraege (id, eintrag, schluessel, version_alt, messbar, pruefart, grund, art, von, status, entschieden, ts, freigabe) "
                       "VALUES (?, ?, 'k1', 1, 'neu', 'urteil', 'g', 'ersetzen', 'a1-po', ?, ?, ?, ?)",
                       (kern.neue_id(db, "KA"), story, status, entschieden, FRUEH, freigabe))

    def zurueckgegeben(self):
        story = self.story_bereit()
        self.rueckgabe(story)
        return story

    def pruefen(self, story, fortsetzer=FORT_SPARRING):
        with kern.im_kontext(fortsetzer), kern.lesen() as db:
            return backlog.aenderung_pruefen(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone(), "")

    def verweigert(self, story, fortsetzer=FORT_SPARRING):
        with self.assertRaises(kern.Verweigert) as f:
            self.pruefen(story, fortsetzer)
        self.assertEqual(f.exception.grund, "fortsetzen_ohne_aenderung")

    def test_erteilte_aenderung_nach_rueckgabe_ist_ursache(self):
        story = self.zurueckgegeben()
        self.verweigert(story)
        self.antrag(story)
        self.assertEqual(self.pruefen(story), "kriterium")

    def test_fremde_erteilung_zaehlt(self):
        for erteilt, fortsetzer in ((self.GRUENDER, self.FORT_ARCHITEKT), (self.ARCHITEKT, self.FORT_SPARRING), (self.ARCHITEKT, self.FORT_STAB),
                                    (self.STAB, self.FORT_ARCHITEKT)):
            with self.subTest(erteilt=erteilt, fortsetzer=fortsetzer["agent"]):
                story = self.zurueckgegeben()
                self.antrag(story, erteilt_von=erteilt)
                self.assertEqual(self.pruefen(story, fortsetzer), "kriterium")

    def test_eigene_erteilung_zaehlt_nicht(self):
        # Der Architekt unter anderem Weg bleibt derselbe Akteur; in der Stab-Sitzung steht Gruender im Feld, gehandelt hat die Sitzung.
        for erteilt, fortsetzer in ((self.ARCHITEKT, self.FORT_ARCHITEKT), (self.STAB, self.FORT_STAB),
                                    (("mensch:sparring", "terminal"), self.FORT_SPARRING)):
            with self.subTest(erteilt=erteilt):
                story = self.zurueckgegeben()
                self.antrag(story, erteilt_von=erteilt)
                self.verweigert(story, fortsetzer)

    def test_unbekannter_akteur_zaehlt_nicht(self):
        for erteilt in (None, ("", "terminal"), ("mensch:gruender", ""), ("a1-po", "chat"), ("a1-po", "terminal")):
            with self.subTest(erteilt=erteilt):
                story = self.zurueckgegeben()
                self.antrag(story, erteilt_von=erteilt)
                self.verweigert(story)
        story = self.zurueckgegeben()
        self.antrag(story)
        self.verweigert(story, {"agent": "a1-po", "art_akteur": "agent", "herkunft": "lauf:L-1"})

    def test_offen_abgelehnt_oder_vor_der_rueckgabe_zaehlt_nicht(self):
        story = self.zurueckgegeben()
        self.antrag(story, status="offen", entschieden="", freigabe_status="offen")
        self.antrag(story, status="abgelehnt", freigabe_status="abgelehnt")
        self.antrag(story, entschieden=FRUEH)
        self.verweigert(story)

    def test_vor_der_letzten_fortsetzung_zaehlt_nicht(self):
        story = self.story_bereit()
        self.rueckgabe(story, ts=FRUEH)
        self.antrag(story, entschieden=MITTE)
        with kern.transaktion() as db:
            db.execute("INSERT INTO fortsetzungen (id, story, runde, grenze, entscheidung, von, grund, halt, marken, zaehlt, ts, an) "
                       "VALUES (?, ?, 1, 5, NULL, 'mensch:sparring', 'g', '[]', '[]', 0, ?, '')", (kern.neue_id(db, "FS"), story, SPAET))
        self.verweigert(story)


class K9(FirmaTest):
    """S-1317: Die Schalter setzt nur der Gründer im eigenen Terminal (`backlog.k9_einschalten_mensch`)."""

    def k9(self, schalter, an=True):
        with self.als(None):
            funktion = backlog.k9_einschalten_mensch if an else backlog.k9_ausschalten_mensch
            self.ok(funktion("gruender", schalter, "Probe in der Fixture"))


class Dublettensperre(K9):
    """k2: Ein zweiter Anlageversuch mit gleichem Inhalt im selben Ziel wird mit `eintrag_dublette` verweigert."""

    FELDER = ("Liegezeit messen", "Nutzer", "Nutzen", "Lücke", "hoch")

    def schalter(self, an=True):
        self.k9(backlog.DUBLETTE_SCHALTER, an)

    def anlegen(self, parent, *felder):
        with self.als("a1-autor-1"):
            return backlog.eintrag_anlegen("story", *(felder or self.FELDER), parent=parent)

    def feature(self):
        with kern.lesen() as db:
            return db.execute("SELECT parent FROM eintraege WHERE id = ?", (self.story,)).fetchone()["parent"]

    def stories(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM eintraege WHERE ebene = 'story'").fetchone()[0]

    def setUp(self):
        super().setUp()
        self.story = self.story_bereit()
        self.f = self.feature()
        self.erste = self.ok(self.anlegen(self.f))["id"]

    def test_ausgeliefert_aus_und_in_k9_liste(self):
        self.assertIn(backlog.DUBLETTE_SCHALTER, backlog.K9_SCHALTER)
        self.assertEqual(backlog.k9_liste()["dublettensperre"], "aus")

    def test_gleicher_inhalt_im_selben_ziel_wird_verweigert(self):
        self.schalter()
        vorher = self.stories()
        antwort = self.anlegen(self.f, "  liegezeit   MESSEN ", *self.FELDER[1:])
        self.nein(antwort, "eintrag_dublette")
        self.assertEqual(self.stories(), vorher)

    def test_anderer_inhalt_und_verworfener_eintrag_gehen(self):
        self.schalter()
        self.ok(self.anlegen(self.f, "Liegezeit senken", *self.FELDER[1:]))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (self.erste,))
        self.ok(self.anlegen(self.f))

    def test_ohne_schalter_oder_wieder_ausgeschaltet_bleibt_es_wie_bisher(self):
        self.ok(self.anlegen(self.f))
        self.schalter()
        self.schalter(False)
        self.ok(self.anlegen(self.f))

    def test_konfiguration_wirkt_nicht(self):
        kern.konfiguration_setzen(dublettensperre=True)
        zweite = self.ok(self.anlegen(self.f))["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (zweite,))
        with kern.lesen() as db:
            self.assertFalse(backlog.verworfene_dublette(db, zweite))

    def test_verworfene_dublette_nur_mit_schalter_und_original(self):
        zweite = self.ok(self.anlegen(self.f))["id"]  # Schalter aus: Die Dublette entsteht
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (zweite,))

        def dublette():
            with kern.lesen() as db:
                return backlog.verworfene_dublette(db, zweite)

        self.assertFalse(dublette())
        self.schalter()
        self.assertTrue(dublette())
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (self.erste,))
        self.assertFalse(dublette())


class EinLaufJeAgent(K9):
    """F4 (OPL-204): Der Takt startet je Agent höchstens einen Modell-Lauf; der zweite wird mit `laeuft_schon` übersprungen."""

    def durchgang(self, an=False):
        if an:
            self.k9(backlog.EIN_LAUF_SCHALTER)
        arbeit = [takt._arbeit("eingang", "a1-autor-1", g, "Auftrag") for g in ("N-1", "N-2")]  # alle Felder, die der Durchgang liest

        def starten(e):
            return {**e, "status": "DECIDED", "grund": None, "run": None, "is_error": False, "ursache": ""}

        with mock.patch.object(takt, "faellige_arbeit", return_value=(arbeit, [])), mock.patch.object(takt, "_starten", starten), \
                mock.patch.object(takt, "_hindernis", return_value=None), mock.patch.object(takt, "_wirkung_pruefen", return_value=None), \
                mock.patch.object(takt, "_bremse_pruefen", return_value=None):
            antwort = self.ok(takt.einmal(abgekoppelt=False))
        return ([e["gegenstand"] for e in antwort["gestartet"]],
                [(e["gegenstand"], e["grund"]) for e in antwort["uebersprungen"]])

    def test_zweiter_lauf_desselben_agenten_wird_uebersprungen(self):
        self.assertEqual(self.durchgang(True), (["N-1"], [("N-2", "laeuft_schon")]))

    def test_laufende_sperre_haelt_beide(self):
        self.assertTrue(kern.sperre_nehmen("a1-autor-1", "S-99", "L-1"))
        self.assertEqual(self.durchgang(True), ([], [("N-1", "laeuft_schon"), ("N-2", "laeuft_schon")]))

    def test_ausgeliefert_aus_und_in_k9_liste(self):
        self.assertIn(backlog.EIN_LAUF_SCHALTER, backlog.K9_SCHALTER)
        self.assertEqual(backlog.k9_liste()["ein_lauf_je_agent"], "aus")

    def test_ohne_schalter_laufen_beide(self):
        self.assertEqual(self.durchgang(), (["N-1", "N-2"], []))

    def test_konfiguration_wirkt_nicht(self):
        kern.konfiguration_setzen(ein_lauf_je_agent=True)
        self.assertEqual(self.durchgang(), (["N-1", "N-2"], []))


def post(an):
    with kern.lesen() as db:
        return [dict(z) for z in db.execute("SELECT von, code, vorgang FROM nachrichten WHERE an = ? ORDER BY rowid", (an,))]


class ModellEinmalJeDurchgang(FirmaTest):
    """S-1313 (ADR 141): Ein Durchgang von `faellige_arbeit` liest das Modell höchstens 20-mal (gebaut: einmal), und Arbeit und Übersprungenes bleiben gleich.
    `__wrapped__` ist dieselbe Funktion ohne den festgehaltenen Stand, also das Verhalten vorher. Gezählt wird `_produkte_mischen`, einmal je echtem Lesen."""

    def setUp(self):
        super().setUp()
        self.stories = [self.story_bereit() for _ in range(3)]
        self.gezogen, _ = self.story_gezogen("a1-autor-1")
        with kern.transaktion() as db:
            bus.systemnachricht(db, "takt", "a1-po", bus.AUFTRAG, "V-1")
        self.fest = kern.jetzt()

    def lauf(self, funktion, *argumente):
        with mock.patch.object(kern, "jetzt", return_value=self.fest), \
                mock.patch.object(kern, "_produkte_mischen", wraps=kern._produkte_mischen) as lesen:
            ergebnis = funktion(*argumente)
        return ergebnis, lesen.call_count

    def test_zaehltest_hoechstens_20_lesungen(self):
        _, vorher = self.lauf(takt.faellige_arbeit.__wrapped__, None)
        _, nachher = self.lauf(takt.faellige_arbeit)
        self.assertGreater(vorher, 1, "Gegenprobe: ohne den Stand liest ein Durchgang mehrfach")
        self.assertLessEqual(nachher, 20)
        self.assertEqual(nachher, 1)
        _, mitgegeben = self.lauf(takt.faellige_arbeit, kern.modell())
        self.assertEqual(mitgegeben, 0, "wer das Modell mitgibt, wie der Takt, löst kein weiteres Lesen aus")

    def test_vergleich_arbeit_und_uebersprungenes_gleich(self):
        vorher, _ = self.lauf(takt.faellige_arbeit.__wrapped__, None)
        nachher, _ = self.lauf(takt.faellige_arbeit)
        self.assertEqual(nachher, vorher)
        self.assertTrue(nachher[0], "die Lage ist nicht leer")

    def test_stand_gilt_nur_im_durchgang(self):
        takt.faellige_arbeit()
        _, lesungen = self.lauf(kern.modell)
        self.assertEqual(lesungen, 1)
        with self.assertRaises(ZeroDivisionError), kern.modell_einmal():
            1 / 0
        _, lesungen = self.lauf(kern.modell)
        self.assertEqual(lesungen, 1, "auch nach einem Fehler liest der nächste Aufruf neu")


class ProfilUndWiederholschutz(FirmaTest):
    """S-1313 (OPL-212): Zeitprofil je Durchgang; je Story höchstens ein Modell-Lauf je Durchgang, der zweite mit `laeuft_schon`."""

    def durchgang(self, arbeit, protokoll=False):
        def starten(e):
            return {**e, "status": "DECIDED", "grund": None, "run": None, "is_error": False, "ursache": ""}

        with mock.patch.object(takt, "faellige_arbeit", return_value=(arbeit, [])), mock.patch.object(takt, "_starten", starten), \
                mock.patch.object(takt, "_hindernis", return_value=None), mock.patch.object(takt, "_wirkung_pruefen", return_value=None), \
                mock.patch.object(takt, "_bremse_pruefen", return_value=None), mock.patch.object(takt.vergabe, "neue_vergabe", return_value=False):
            return self.ok(takt.einmal(abgekoppelt=False, protokoll=protokoll))

    def paar(self, zweite):
        antwort = self.durchgang([takt._arbeit("umsetzung", "a1-autor-1", "S-901", "Auftrag", story="S-901"),
                                  takt._arbeit("retry", "a1-autor-2", "retry:V-1", "Auftrag", story=zweite, lauf_art="umsetzung")])
        return ([e["gegenstand"] for e in antwort["gestartet"]], [(e["gegenstand"], e["grund"]) for e in antwort["uebersprungen"]])

    def test_wiederholung_und_faelligkeit_derselben_story_ein_lauf(self):
        self.assertEqual(self.paar("S-901"), (["retry:V-1"], [("S-901", "laeuft_schon")]))

    def test_gehaltene_wiederholung_laesst_die_umsetzung_laufen(self):
        with mock.patch.object(takt, "_retry_gebunden", side_effect=lambda db, e, *_: e["art"] == "retry"), \
                mock.patch.object(takt.vergabe, "neue_vergabe", return_value=True):
            arbeit = [takt._arbeit("umsetzung", "a1-autor-1", "S-901", "Auftrag", story="S-901"),
                      takt._arbeit("retry", "a1-autor-2", "retry:V-1", "Auftrag", story="S-901", lauf_art="umsetzung")]
            with mock.patch.object(takt, "faellige_arbeit", return_value=(arbeit, [])), mock.patch.object(takt, "_hindernis", return_value=None), \
                    mock.patch.object(takt, "_wirkung_pruefen", return_value=None), mock.patch.object(takt, "_bremse_pruefen", return_value=None), \
                    mock.patch.object(takt, "_starten", lambda e: {**e, "status": "DECIDED", "grund": None, "run": None, "is_error": False, "ursache": ""}):
                # die Umsetzung zieht, die Wiederholung ist gebunden
                antwort = self.ok(takt.einmal(abgekoppelt=False))
        self.assertEqual([e["gegenstand"] for e in antwort["gestartet"]], ["S-901"])
        self.assertEqual([(e["gegenstand"], e["grund"]) for e in antwort["uebersprungen"]], [("retry:V-1", "ut_hat_claim")])

    def test_verschiedene_stories_laufen_beide(self):
        self.assertEqual(self.paar("S-902"), (["S-901", "retry:V-1"], []))

    def test_zeitprofil_je_durchgang(self):
        with mock.patch.object(takt, "_protokoll") as zeile:
            antwort = self.durchgang([], protokoll=True)
        abschnitte = ["vorbereitung", "faellige_arbeit", "auswahl", "meldungen", "laeufe"]
        self.assertEqual(list(antwort["profil"]), abschnitte)
        self.assertTrue(all(dauer >= 0 for dauer in antwort["profil"].values()))
        text = zeile.call_args_list[-1].args[0]
        for name in abschnitte:
            self.assertIn(f"{name}_s ", text)


class NurWerHandelnKann(FirmaTest):
    """S-1314 (Punkt 1): Messlauf-Meldungen an einen, der den Claim nicht hält, und Halt-Meldungen an einen T-PO ohne Fortsetzungen wecken nicht."""

    def messlauf_melden(self, story, anforderer):
        zeile = {"id": "ML-1", "story": story, "angefordert_von": anforderer, "produkt": "p", "pruefung": "s", "commit_hash": "a" * 40, "auswahl": "", "vergleich": ""}
        with mock.patch.object(messlauf, "_ist_fern", return_value=False), mock.patch.object(messlauf, "_kopplung", return_value={}), \
                mock.patch.object(messlauf, "_zahlen_text", return_value="1 Test"), mock.patch.object(messlauf, "neu_text", return_value=""), \
                mock.patch.object(messlauf, "umsetzung_text", return_value=""), mock.patch.object(messlauf, "wartet", return_value=False), \
                mock.patch.object(messlauf, "vormerkung_traegt", return_value=False), kern.transaktion() as db:
            messlauf._melden(db, zeile, "gruen", "", {})

    def test_messlauf_an_nicht_claim_halter_ist_kenntnis(self):
        story, _ = self.story_gezogen("a1-autor-1")
        self.messlauf_melden(story, "a1-po")
        self.messlauf_melden(story, "a1-autor-1")
        self.assertEqual(post("a1-po")[-1]["code"], "info.system.notice")
        self.assertEqual(post("a1-autor-1")[-1]["code"], bus.AUFTRAG)

    def halt(self, eskalieren):
        eintrag = {"art": "umsetzung", "agent": "", "gegenstand": "S-9", "zustand": "z", "team": "A1", "meldung": "steht", "eskalieren": eskalieren}
        with mock.patch.object(takt, "_grenze_eskalieren"), kern.transaktion() as db:
            takt._melden(db, eintrag, 3, f"umsetzung::S-9-{eskalieren}")
        return post("a1-po")[-1]["code"], post("stabs-agent")[-1]["code"]

    def test_halt_an_t_po_ohne_fortsetzungen_ist_kenntnis(self):
        self.assertEqual(self.halt(False), (bus.AUFTRAG, bus.AUFTRAG))
        self.assertEqual(self.halt(True), ("info.system.notice", bus.AUFTRAG))


class EingangBuendeln(FirmaTest):
    """S-1314 (Punkt 2): Nur Meldungen der Plattform offen: höchstens ein Eingangslauf je Stunde."""

    def senden(self, von):
        with kern.transaktion() as db:
            bus.systemnachricht(db, von, "a1-po", bus.AUFTRAG, f"V-{von}")

    def durchgang(self):
        arbeit = [takt._arbeit("eingang", "a1-po", "eingang:a1-po", "Auftrag", zustand="z")]
        lauf = {"status": "DECIDED", "daten": {"kosten_usd": 1}}

        def starten(e):
            takt._gelaufen(e, lauf)
            return {**e, "status": "DECIDED", "grund": None, "run": None, "is_error": False, "ursache": ""}

        with mock.patch.object(takt, "faellige_arbeit", return_value=(arbeit, [])), mock.patch.object(takt, "_starten", starten), \
                mock.patch.object(takt, "_hindernis", return_value=None), mock.patch.object(takt, "_wirkung_pruefen", return_value=None), \
                mock.patch.object(takt, "_bremse_pruefen", return_value=None):
            antwort = self.ok(takt.einmal(abgekoppelt=False))
        return len(antwort["gestartet"]), [u["grund"] for u in antwort["uebersprungen"]]

    def test_nur_plattform_meldungen_ein_lauf_je_stunde(self):
        self.senden("takt")
        self.assertEqual(self.durchgang(), (1, []))
        self.assertEqual(self.durchgang(), (0, ["eingang_gebuendelt"]))
        with kern.transaktion() as db:
            db.execute("UPDATE takt_versuche SET zustand = ? WHERE schluessel = ?", (FRUEH, takt.EINGANG_BUENDEL_MARKE + "a1-po"))
        self.assertEqual(self.durchgang(), (1, []))

    def test_nachricht_eines_agenten_hebt_das_buendeln_auf(self):
        self.senden("takt")
        self.assertEqual(self.durchgang(), (1, []))
        self.senden("a1-teamcoach")
        self.assertEqual(self.durchgang(), (1, []))


class StichtageBuendeln(FirmaTest):
    """S-1314 (Punkt 3): Alle fälligen Stichtage eines Agenten sind ein Lauf, jede Entscheidung behält ihr Ergebnis."""

    def test_zwei_faellige_stichtage_ein_lauf_zwei_ergebnisse(self):
        with self.als("a1-po"):
            kennungen = [self.ok(nachweis.entscheidung_buchen("agent", t, ["a", "b"], "a", "weil", "Kosten sinken", "2026-01-01", ["Quelle"], "Bezug"))["id"]
                         for t in ("Eins", "Zwei")]
        self.assertEqual([r["entscheidung"] for r in nachweis.stichtage_wecken(kern.modell())], kennungen)
        [arbeit] = [a for a in takt.faellige_arbeit()[0] if a["art"] == "stichtag"]
        self.assertEqual(arbeit["stichtag"], kennungen)
        for kennung in kennungen:
            self.assertIn(kennung, arbeit["auftrag"])
        takt._gelaufen(arbeit, {"status": "DECIDED", "daten": {"kosten_usd": 1}})
        self.assertEqual([a for a in takt.faellige_arbeit()[0] if a["art"] == "stichtag"], [], "beide geweckt")
        with self.als("a1-po"):
            for kennung, eingetreten in zip(kennungen, (True, False)):
                daten = self.ok(nachweis.entscheidung_pruefen(kennung, eingetreten, "Beleg"))
                self.assertEqual(len(daten["nachrichten_geschlossen"]), 1)


class Liegezeit(FirmaTest):
    """S-1314 (Punkt 6): Summe der zählenden Wartezeiten je abgenommener Story, Median darüber."""

    def test_median_ueber_abgenommene_stories(self):
        erste, zweite, offen = self.story_bereit(), self.story_bereit(), self.story_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id IN (?, ?)", (erste, zweite))
            for gegenstand, grund, bis in ((erste, "kein_freier_ut", "02"), (erste, "messlauf", "01"), (erste, "vorgaenger_offen", "05"),
                                           (offen, "kein_freier_ut", "09")):
                db.execute("INSERT INTO wartezeiten VALUES (?, ?, 1, 2, ?, ?)", (gegenstand, grund, "2026-01-01T00:00:00+00:00", f"2026-01-01T{bis}:00:00+00:00"))
        with kern.lesen() as db:
            ergebnis = backlog.liegezeit(db)
        self.assertEqual(ergebnis["stories"], {erste: 3.0, zweite: 0.0})
        self.assertEqual((ergebnis["median_h"], ergebnis["n"], ergebnis["basis"]), (1.5, 2, {"median_h": 3.86, "n": 50}))


class MesslaufSlots(unittest.TestCase):
    """OPL-215: Die Konfigurationsvorlage des Gerüsts gibt einer neuen Firma 12 Slots für Messläufe."""

    def test_vorlage_setzt_zwoelf_slots(self):
        vorlage = Path(__file__).resolve().parents[2] / "bootstrap" / "vorlagen" / "konfiguration.json"
        self.assertEqual(messlauf.slots(json.loads(vorlage.read_text(encoding="utf-8"))), 12)


class VerteilungSchwererLaeufe(FirmaTest):
    """S-1312 (F-304, OPL-209 bis 211): je Regel ein Test mit dem Code in der Kette; ausgeliefert aus."""

    RECHNER = {"kennung": "MR1", "warten_s": 0}

    def setUp(self):
        super().setUp()
        kern.konfiguration_setzen(verteilung_schwer=True, messlauf_fernvergabe=True)

    def zeile(self, kennung, story="S-1", auswahl="", zustand="angefordert"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, auswahl, befund, rechner) "
                       "VALUES (?, 'organisation', ?, 1, 'O1', ?, 'p', ?, 'takt', ?, ?, '', 'firmen-mac')", (kennung, story, "a" * 40, zustand, FRUEH, auswahl))
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM messlaeufe WHERE id = ?", (kennung,)).fetchone())

    def codes(self):
        return [e["daten"]["grund"] for e in self.kette() if e["art"] == messlauf.VERTEILUNG]

    def pacht(self, zeile):
        with mock.patch.object(messlauf, "fern_rechner", return_value=[self.RECHNER]), mock.patch.object(messlauf, "pacht_vergeben", return_value=self.RECHNER):
            return messlauf.pacht_mit_warten({}, zeile["id"], zeile)

    def test_volle_pruefung_bekommt_den_messrechner_zuerst(self):
        teil = self.zeile("ML-1", auswahl='["plattformen/tests/test_x.py"]')
        voll = self.zeile("ML-2")
        with kern.lesen() as db:
            self.assertEqual([z["id"] for z in messlauf.naechste(db, 2)], ["ML-2", "ML-1"])
        self.assertIsNone(self.pacht(teil))
        self.assertEqual(self.codes(), [messlauf.VOLL_VORRANG])
        self.assertEqual(self.pacht(voll), self.RECHNER)
        kern.konfiguration_setzen(verteilung_schwer=False)
        with kern.lesen() as db:
            self.assertEqual([z["id"] for z in messlauf.naechste(db, 2)], ["ML-1", "ML-2"])
        self.assertEqual(self.pacht(teil), self.RECHNER)

    def test_release_story_wird_immer_gegengemessen(self):
        story = self.story_bereit()
        zeile, andere = self.zeile("ML-1", story=story), self.zeile("ML-2", story="S-999")
        rechner = {"kennung": "MR1"}

        def gezogen(z):
            with mock.patch.object(messlauf, "stichprobe_ziehen", return_value=False), kern.transaktion() as db:
                return messlauf.gezogen_wird(db, z, rechner)

        self.assertFalse(gezogen(zeile))  # ohne Kennzeichen nur die Stichprobe
        with kern.transaktion() as db:
            db.execute("INSERT INTO release_kennzeichen (eintrag, von, ts) VALUES (?, 'a1-po', ?)", (story, FRUEH))
        self.assertTrue(gezogen(zeile))
        self.assertFalse(gezogen(andere))
        self.assertEqual(self.codes(), [messlauf.RELEASE_PFLICHT])
        kern.konfiguration_setzen(verteilung_schwer=False)
        self.assertFalse(gezogen(zeile))

    def gleichzeitig(self, *auswahlen):
        """Führt je Auswahl einen Lauf auf Main in einem eigenen Faden aus; liefert, wie viele höchstens zugleich maßen."""
        story = self.story_bereit()
        for nr, auswahl in enumerate(auswahlen, 1):
            self.zeile(f"ML-{nr}", story=story, auswahl=auswahl)
        schloss, laufend, hoechstens = threading.Lock(), [0], [0]

        def messen(*_, **__):
            with schloss:
                laufend[0] += 1
                hoechstens[0] = max(hoechstens[0], laufend[0])
            time.sleep(0.5)
            with schloss:
                laufend[0] -= 1
            return {"ergebnis": "gruen", "grund": "", "ausgabe": "", "dauer_ms": 1, "befund": {}}

        antworten = []
        with mock.patch.object(messlauf, "modell_des_commits", lambda produkt, commit, m: m), mock.patch.object(messlauf.prueflauf, "commit_pruefen", messen):
            faeden = [threading.Thread(target=lambda k=f"ML-{nr}": antworten.append(messlauf.ausfuehren(k))) for nr in range(1, len(auswahlen) + 1)]
            for faden in faeden:
                faden.start()
            for faden in faeden:
                faden.join(30)
        self.assertEqual([self.ok(a)["ergebnis"] for a in antworten], ["gruen"] * len(auswahlen), antworten)
        return hoechstens[0]

    def test_schwere_laeufe_auf_main_nacheinander(self):
        self.assertEqual(self.gleichzeitig("", ""), 1)
        self.assertEqual(self.codes(), [messlauf.MAIN_WARTET])

    def test_ohne_schalter_messen_beide_zugleich(self):
        kern.konfiguration_setzen(verteilung_schwer=False)
        self.assertEqual(self.gleichzeitig("", ""), 2)
        self.assertEqual(self.codes(), [])


class SpaetesReleaseKennzeichen(test_einarbeiten.EinarbeitenTest):
    """S-1312 (RK-1905): erst grüne Fernläufe, dann das Kennzeichen, dann die Abnahme."""

    def setUp(self):
        super().setUp()
        kern.konfiguration_setzen(verteilung_schwer=True, messlauf_fernvergabe=True)

    def abnahmereif(self):
        """Story nach beiden Prüfungen mit einem grünen Fernlauf von MR1 am berichteten Commit, den niemand gezogen hat."""
        story = self.story_bereit(pruefung="unittest")
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.pruefen(story)
        self.bis_aussen(story)
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT runde, team FROM eintraege WHERE id = ?", (story,)).fetchone()
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, auswahl, befund, rechner) "
                       "VALUES ('ML-901', ?, ?, ?, ?, ?, 'unittest', 'gruen', 'a1-autor-1', ?, '', '', 'MR1')",
                       (test_einarbeiten.PRODUKT, story, eintrag["runde"], eintrag["team"], self.kopf(ordner), FRUEH))
            db.execute("INSERT INTO messlauf_stichproben (messlauf, rechner, epoche, gezogen, ergebnis, grund, gegen, stand) "
                       "VALUES ('ML-901', 'MR1', '#0', 0, 'gruen', '', '', '')")
        return story

    def abnehmen(self, story):
        with self.als("a1-po"):
            return backlog.abnehmen(story, messungen=self.abnahme_messungen(story))

    def kennzeichnen(self, story):
        with self.als("a1-po"):
            self.ok(backlog.release_kennzeichnen(story, True))

    def lauf(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM messlaeufe WHERE id = ?", (kennung,)).fetchone())

    def gegen_beendet(self, gegen, ergebnis):
        """Die Gegenmessung endet auf MR2 mit `ergebnis`, wie `ausfuehren` sie festhält."""
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'fehler', grund = ?, rechner = 'MR2', image_digest = 'sha256:x', befund = ? WHERE id = ?",
                       (messlauf.NUR_GEGENMESSUNG, json.dumps({messlauf.GEGEN_BEFUND: {"ergebnis": ergebnis}}), gegen))

    def test_spaet_gekennzeichnet_keine_abnahme_ohne_gegenmessung(self):
        story = self.abnahmereif()
        self.kennzeichnen(story)
        daten = self.nein(self.abnehmen(story), messlauf.RELEASE_PFLICHT)["daten"]
        gegen = daten["offen"][0]["gegen"]
        self.assertEqual([(o["messlauf"], o["stand"]) for o in daten["offen"]], [("ML-901", "offen")])
        self.assertEqual((self.lauf(gegen)["zustand"], self.lauf(gegen)["commit_hash"]), ("angefordert", self.lauf("ML-901")["commit_hash"]))
        self.assertEqual(self.nein(self.abnehmen(story), messlauf.RELEASE_PFLICHT)["daten"]["offen"][0]["gegen"], gegen, "keine zweite Gegenmessung")
        self.gegen_beendet(gegen, "gruen")
        self.ok(self.abnehmen(story))

    def test_abweichende_gegenmessung_haelt_die_abnahme_an(self):
        story = self.abnahmereif()
        self.kennzeichnen(story)
        gegen = self.nein(self.abnehmen(story), messlauf.RELEASE_PFLICHT)["daten"]["offen"][0]["gegen"]
        self.gegen_beendet(gegen, "rot")
        self.assertEqual(self.nein(self.abnehmen(story), messlauf.RELEASE_PFLICHT)["daten"]["offen"][0]["stand"], "abweichend")
        self.assertEqual((self.lauf("ML-901")["zustand"], self.lauf("ML-901")["grund"]), ("fehler", messlauf.STICHPROBE_ABWEICHEND))

    def test_ohne_kennzeichen_oder_schalter_bleibt_die_abnahme(self):
        story = self.abnahmereif()
        self.ok(self.abnehmen(story))
        kern.konfiguration_setzen(verteilung_schwer=False)
        with kern.lesen() as db:
            self.assertEqual(messlauf.release_gegenmessung_nachholen(db, story, {}), [])


if __name__ == "__main__":
    unittest.main()
