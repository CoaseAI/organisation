"""S-672 (Nachtrag des Architekten, 27.11.): Zeitgrenze von fsck. fsck läuft außerhalb der Datenbank-Transaktion; `zeitlimit` ist ein Befund über die
Infrastruktur, kein `objekte_unecht`. k1 (a) `Ausserhalb`, (b) `EinZeitlimit`, (c) in
`test_objektdatenbank_einwand.Objektdatenbank.test_n1b_ueberschriebenes_loses_objekt_der_takt_arbeitet_nicht_ein`, (d) `DreiZeitlimits`; dazu Bindung, Wiederholung
durch den Takt und `git repack -d` je Tag. Echte temporäre git-Repos wie in `test_einarbeiten`; nur Dauer und Zeitlimit von fsck sind simuliert."""
import sqlite3
import subprocess
from datetime import timedelta
from unittest import mock

from test_einarbeiten import EinarbeitenTest
from test_prueflauf import PRODUKT

import backlog
import integration
import kern
import takt

ZEIT = f"fsckzeit:{PRODUKT}"


class FsckTest(EinarbeitenTest):
    def fsck(self, verhalten):
        """Ersetzt nur die fsck-Aufrufe: `verhalten(zeit)` läuft anstelle der Dauer; liefert es "zeitlimit", endet der Aufruf mit TimeoutExpired, sonst läuft
        das echte fsck. `self.laeufe` sammelt die Zeitgrenzen. S-773: Bricht git an einer unbekannten Option ab, hat es nichts geprüft; das ist kein Lauf."""
        echt = integration.prueflauf._git
        self.laeufe = []

        def ersatz(ordner, *teile, **rest):
            antwort = echt(ordner, *teile, **rest)
            if "fsck" in teile and antwort.returncode != integration.OPTION_UNBEKANNT:
                self.laeufe.append(rest.get("zeit"))
                if verhalten(rest.get("zeit")) == "zeitlimit":
                    raise subprocess.TimeoutExpired(["git", "fsck"], rest.get("zeit"))
            return antwort
        return mock.patch.object(integration.prueflauf, "_git", side_effect=ersatz)

    def faellig(self, story):
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story]
        self.assertEqual([a["art"] for a in arbeit], ["einarbeiten"])
        return arbeit[0]

    def zu_einarbeiten(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "Story-Arbeit\n"})
        self.main_weiter({"weiter.txt": "weiter\n"})
        return story, ordner

    def zu_abnehmen(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "Story-Arbeit\n"})
        self.bis_aussen(story)
        return story

    def abnehmen(self, story):
        with self.als("a1-po"):
            return backlog.abnehmen(story, messungen=self.abnahme_messungen(story))

    def marke(self, schluessel=ZEIT):
        with kern.lesen() as db:
            zeile = db.execute("SELECT zustand, anzahl, gemeldet FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone()
        return dict(zeile) if zeile else None

    def abstand_vorbei(self, sekunden=integration.FSCK_ABSTAND_S + 1):
        """Datiert den letzten Versuch zurück, statt zu warten."""
        zeile = self.marke()
        ts, _, ursache = zeile["zustand"].partition("|")
        frueher = (kern.zeit_lesen(ts) - timedelta(seconds=sekunden)).isoformat(timespec="seconds")
        with kern.transaktion() as db:
            db.execute("UPDATE takt_versuche SET zustand = ? WHERE schluessel = ?", (f"{frueher}|{ursache}", ZEIT))

    def an(self, empfaenger):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = ?", (empfaenger,)).fetchone()[0]


class Ausserhalb(FsckTest):
    """k1 (a): fsck dauert 40 s, die Prüfung gelingt, und währenddessen schreibt ein zweiter Schreiber ohne zu warten."""

    def vierzig_sekunden(self, zeit):
        if zeit < 40:
            return "zeitlimit"
        for sekunde in range(0, 41, 10):  # simulierte Dauer: zu jedem Zeitpunkt eine eigene Schreibtransaktion
            db = sqlite3.connect(kern.db_pfad(), timeout=0.2, isolation_level=None)
            try:
                db.execute("BEGIN IMMEDIATE")  # scheitert mit „database is locked“, hielte jemand die Schreibsperre
                db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES ('test:schreiber', ?, 0, 0)", (str(sekunde),))
                db.execute("COMMIT")
            finally:
                db.close()
            self.geschrieben.append(sekunde)
        return ""

    def setUp(self):
        super().setUp()
        self.geschrieben = []

    def test_a_einarbeiten_des_takts(self):
        story, ordner = self.zu_einarbeiten()
        arbeit = self.faellig(story)
        with self.fsck(self.vierzig_sekunden):
            daten = self.ok(takt._einarbeiten(arbeit))
        self.assertEqual((daten["status"], self.laeufe, self.geschrieben), ("eingearbeitet", [180], [0, 10, 20, 30, 40]))

    def test_a_abnahme(self):
        story = self.zu_abnehmen()
        with self.fsck(self.vierzig_sekunden):
            self.ok(self.abnehmen(story))
        self.assertEqual((self.eintrag(story)["status"], self.laeufe, self.geschrieben), ("abgenommen", [180], [0, 10, 20, 30, 40]))

    def test_a_zeitgrenze_kommt_aus_dem_modell(self):
        for wert, soll in ((7, 7), (None, 180), (0, 180), (True, 180), ("90", 180)):
            with self.subTest(wert=wert), mock.patch.object(integration.kern, "modell", return_value={"platforms": {"fsck_zeit_s": wert}}):
                self.assertEqual(integration.fsck_zeit_s(), soll)


class EinZeitlimit(FsckTest):
    """k1 (b): Zeitlimit beim ersten Versuch, Erfolg beim zweiten: kein `objekte_unecht`, keine Rückgabe, keine Nachricht an den Gründer."""

    def test_b_einarbeiten_des_takts(self):
        story, ordner = self.zu_einarbeiten()
        vorher, gruender = self.eintrag(story), self.an("gruender")
        arbeit = self.faellig(story)
        folge = iter(["zeitlimit", ""])
        with self.fsck(lambda zeit: next(folge)):
            erst = takt._ausfuehren_arbeit(arbeit)
            self.assertEqual((erst["status"], erst["grund"], erst["is_error"]), ("REFUSED", "objekte_zeitlimit", None))
            self.assertIsNone(self.marke(takt._schluessel(arbeit)), "kein Versuch ohne Wirkung")
            self.nein(takt._einarbeiten(arbeit), "objekte_zeitlimit")
            self.assertEqual(len(self.laeufe), 1, "innerhalb des Abstands startet kein fsck")
            self.abstand_vorbei()
            self.assertEqual(self.ok(takt._einarbeiten(arbeit))["status"], "eingearbeitet")
        nachher = self.eintrag(story)
        self.assertEqual((nachher["status"], nachher["runde"]), (vorher["status"], vorher["runde"]))
        self.assertEqual((self.an("gruender"), self.an("unternehmensarchitekt"), self.marke()), (gruender, 0, None))
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (f"gitobjekte:{PRODUKT}",)).fetchone())

    def test_b_abnahme(self):
        story = self.zu_abnehmen()
        gruender = self.an("gruender")
        folge = iter(["zeitlimit", ""])
        with self.fsck(lambda zeit: next(folge)):
            antwort = self.nein(self.abnehmen(story), "objekte_zeitlimit")
            self.assertEqual((antwort["daten"]["ursache"], antwort["daten"]["versuch"]), ("zeitlimit", 1))
            self.assertEqual(self.eintrag(story)["status"], "geprueft_aussen")
            self.abstand_vorbei()
            self.ok(self.abnehmen(story))
        self.assertEqual((self.eintrag(story)["status"], self.an("gruender"), self.marke()), ("abgenommen", gruender, None))


class DreiZeitlimits(FsckTest):
    """k1 (d): drei Zeitlimits in Folge: eine Nachricht an den Architekten, keine Rückgabe, keine Abnahme."""

    def dreimal(self, aufruf):
        for versuch in (1, 2, 3):
            if versuch > 1:
                self.abstand_vorbei()
            antwort = self.nein(aufruf(), "objekte_zeitlimit")
            self.assertEqual((antwort["daten"]["versuch"], self.an("unternehmensarchitekt")), (versuch, int(versuch == 3)))

    def test_d_keine_rueckgabe(self):
        story, ordner = self.zu_einarbeiten()
        vorher, gruender, kopf = self.eintrag(story), self.an("gruender"), self.kopf(ordner)
        arbeit = self.faellig(story)
        with self.fsck(lambda zeit: "zeitlimit"):
            self.dreimal(lambda: takt._einarbeiten(arbeit))
            self.abstand_vorbei()
            self.nein(takt._einarbeiten(arbeit), "objekte_zeitlimit")
            self.assertEqual(len(self.laeufe), 3, "nach dem dritten Versuch gilt die längere Ruhe")
            self.abstand_vorbei(integration.FSCK_RUHE_S)
            self.nein(takt._einarbeiten(arbeit), "objekte_zeitlimit")
        nachher = self.eintrag(story)
        self.assertEqual((nachher["status"], nachher["runde"], self.kopf(ordner), self.zeilen(story)), (vorher["status"], vorher["runde"], kopf, []))
        self.assertEqual((self.an("gruender"), self.an("unternehmensarchitekt")), (gruender, 1), "einmal je Folge")
        self.assertEqual(self.letzter("integration.objekte_zeitlimit")["daten"]["versuche"], 3)

    def test_d_keine_abnahme(self):
        story = self.zu_abnehmen()
        gruender, main = self.an("gruender"), self.kopf(self.repo)
        with self.fsck(lambda zeit: "zeitlimit"):
            self.dreimal(lambda: self.abnehmen(story))
        self.assertEqual((self.eintrag(story)["status"], self.kopf(self.repo), self.an("gruender")), ("geprueft_aussen", main, gruender))

    def test_d_der_takt_wiederholt_selbst_hoechstens_bis_zum_dritten_versuch(self):
        self.zu_abnehmen()
        with self.fsck(lambda zeit: "zeitlimit"):
            integration.objekte_vorab([PRODUKT])
            self.assertEqual(takt._fsck_wiederholen(), {}, "erst nach dem Abstand")
            for _ in range(4):
                self.abstand_vorbei(integration.FSCK_RUHE_S + 1)
                takt._fsck_wiederholen()
        self.assertEqual((len(self.laeufe), self.marke()["anzahl"], self.an("unternehmensarchitekt")), (3, 3, 1))


class BindungUndPflege(FsckTest):
    def test_ohne_ergebnis_oder_nach_neuem_head_weder_merge_noch_vorspulen(self):
        """Fail-closed: ohne Befund, und wenn sich HEAD oder die Packliste nach fsck geändert haben, `objekte_ungeprueft`."""
        self.zu_abnehmen()

        def grund(befunde):
            with self.assertRaises(kern.Verweigert) as fehler:
                integration.objekte_verlangen(PRODUKT, befunde)
            return fehler.exception.grund, fehler.exception.daten.get("ursache")
        self.assertEqual(grund({}), ("objekte_ungeprueft", "kein_ergebnis"))
        befunde = integration.objekte_vorab([PRODUKT])
        integration.objekte_verlangen(PRODUKT, befunde)
        self.main_weiter({"neu.txt": "neu\n"})
        self.assertEqual(grund(befunde), ("objekte_ungeprueft", "stand_geaendert"))
        befunde = integration.objekte_vorab([PRODUKT])
        self.git(self.repo, "repack", "-d", "-q")
        self.assertEqual(grund(befunde), ("objekte_ungeprueft", "stand_geaendert"))

    def test_repack_einmal_am_tag_und_nicht_bei_unechten_objekten(self):
        self.zu_abnehmen()
        with mock.patch.object(integration, "repacken", wraps=integration.repacken) as lauf:
            self.assertEqual(takt._repack_taeglich(), {})
            takt._repack_taeglich()
            self.assertEqual([a.args for a in lauf.call_args_list].count((PRODUKT,)), 1)
            with kern.transaktion() as db:
                db.execute("UPDATE takt_versuche SET zustand = '2000-01-01' WHERE schluessel = ?", (f"repack:{PRODUKT}",))
                db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, 'fsck', 0, 1)", (f"gitobjekte:{PRODUKT}",))
            takt._repack_taeglich()
            self.assertEqual([a.args for a in lauf.call_args_list].count((PRODUKT,)), 1)
        self.assertEqual(integration.objekte_pruefen(PRODUKT), "")
