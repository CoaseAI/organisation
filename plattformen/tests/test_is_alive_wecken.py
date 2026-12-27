"""S-404 (H-18): Is-alive weckt ohne Mensch. wartet: Weckruf mit Absender `plattform`, sobald der Fakt da ist. haengt: beenden und einmal neu starten.
Echte Zeilen in der Datenbank; der hängende Lauf ist ein echter Kindprozess mit eigener Gruppe, wie beim Launcher."""
import contextlib
import io
import os
import subprocess
import sys
from datetime import timedelta

from hilfe import FirmaTest

import is_alive
import is_alive_wecken
import kern
import launcher
import takt


def vor(minuten):
    return (kern.jetzt() - timedelta(minutes=minuten)).isoformat(timespec="seconds")


class Wecken(FirmaTest):
    def story(self, status="in_arbeit", kennung="S-1", claim="a1-autor-1"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, team, claim_agent, ersteller, erstellt, geaendert) "
                       "VALUES (?, 'story', 'f', 'w', 'z', 'k', 'q', ?, 'A1', ?, 'a1-po', ?, ?)", (kennung, status, claim, vor(60), vor(60)))
        return kennung

    def aussenschritt(self, alt=30):
        with kern.transaktion() as db:
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                       "VALUES ('AS-1', 'werkzeug', 'S-1', 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'a1-po', ?)", (vor(alt),))

    def entschieden(self):
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET status = 'abgeschlossen' WHERE id = 'AS-1'")

    def haengender_lauf(self, run="run-haengt", agent="a1-autor-1"):
        """Ein Lauf seit 60 Minuten ohne Werkzeugaufruf: echter Prozess in eigener Gruppe, Launcher ist der Test."""
        kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True)
        self.addCleanup(kind.wait)
        self.addCleanup(kind.kill)
        eintrag = {"run": run, "agent": agent, "story": "S-1", "start": vor(60), "launcher_pid": os.getpid(), "kind_pid": kind.pid}
        eintrag["launcher_start"], eintrag["launcher_start_genau"] = launcher.startzeit(os.getpid())
        eintrag["kind_start"], eintrag["kind_start_genau"] = launcher.startzeit(kind.pid)
        kern.json_schreiben(kern.laufzeit() / "laeufe" / run / "prozess.json", eintrag)
        return kind

    def lauf_weg(self, kind, run="run-haengt"):
        """Wie der Launcher nach dem Ende des Kindes: warten und `prozess.json` entfernen."""
        kind.wait(timeout=10)
        (kern.laufzeit() / "laeufe" / run / "prozess.json").unlink()

    def reagieren(self, start=(), uebersprungen=(), arbeit=None, **rest):
        return is_alive_wecken.reagieren(kern.modell(), takt._naechster_akteur, list(start), list(uebersprungen),
                                         list(start if arbeit is None else arbeit), **rest)

    def nachrichten(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT von, an, code, decke, vorgang, status FROM nachrichten ORDER BY rowid")]

    def marken(self):
        with kern.lesen() as db:
            return [z["schluessel"] for z in db.execute("SELECT schluessel FROM takt_versuche WHERE schluessel LIKE 'isalive:%' ORDER BY schluessel")]

    # --- wartet ----------------------------------------------------------------

    def test_weckruf_am_fakt_mit_absender_plattform(self):
        self.story()
        self.aussenschritt()
        self.assertEqual(self.reagieren(), [])
        self.entschieden()
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "geweckt", "fakt": "aussenschritt AS-1"}])
        self.assertEqual(self.nachrichten(), [{"von": "plattform", "an": "a1-autor-1", "code": "auftrag_an","decke": "auto", "vorgang": "S-1", "status": "offen"}])
        self.assertEqual(self.reagieren(), [], "einmal je Fakt")
        self.assertEqual(len(self.nachrichten()), 1)

    def test_startet_der_takt_ohnehin_entsteht_kein_zweiter_lauf(self):
        self.story()
        self.aussenschritt()
        self.reagieren()
        self.entschieden()
        self.reagieren(start=[{"story": "S-1", "agent": "a1-autor-1", "art": "umsetzung"}])
        (nachricht,) = self.nachrichten()
        self.assertEqual((nachricht["von"], nachricht["an"], nachricht["status"]), ("plattform", "a1-autor-1", "erledigt"))

    def test_negativ_ohne_fakt_kein_weckruf_auch_nach_ablauf_der_frist(self):
        self.story()
        self.aussenschritt()
        self.reagieren()
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET erstellt = ? WHERE id = 'AS-1'", (vor(800),))
        # S-405: Mit abgelaufener Frist steht die Story, das ist ein Weckruf wegen „steht“, keiner am Fakt.
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "geweckt", "anlass": "steht"}])
        self.assertEqual(self.marken(), ["isalive:steht:S-1", "isalive:warten:S-1"], "der spätere Fakt weckt noch")

    def test_negativ_zurueckgehaltene_story_wird_spaeter_geweckt(self):
        self.story()
        self.aussenschritt()
        self.reagieren()
        self.entschieden()
        self.assertEqual(self.reagieren(uebersprungen=[{"gegenstand": "S-1", "grund": "einwand_offen"}]), [])
        self.assertEqual(self.reagieren(arbeit=[{"story": "S-1", "agent": "", "art": "umsetzung", "steht": True}]), [])
        self.assertEqual(self.reagieren(arbeit=[{"story": "S-1", "agent": "", "art": "prueflauf"}]), [])
        self.assertEqual(self.nachrichten(), [])
        self.assertEqual([r["reaktion"] for r in self.reagieren()], ["geweckt"])

    def test_negativ_belegter_empfaenger_wird_nicht_doppelt_gestartet(self):
        self.story()
        self.aussenschritt()
        self.reagieren()
        self.entschieden()
        self.assertEqual(self.reagieren(start=[{"story": "S-2", "agent": "a1-autor-1", "art": "umsetzung"}]), [])
        self.assertEqual(self.nachrichten(), [])

    def test_ende_der_story_raeumt_die_marke(self):
        self.story()
        self.aussenschritt()
        self.reagieren()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = 'S-1'")
        self.assertEqual(self.reagieren(), [])
        self.assertEqual(self.marken(), [])

    # --- haengt ----------------------------------------------------------------

    def test_haengt_wird_beendet_und_einmal_neu_gestartet(self):
        self.story()
        kind = self.haengender_lauf()
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "beendet", "laeufe": ["run-haengt"]}])
        self.assertLess(kind.wait(timeout=10), 0, "durch ein Signal beendet")
        self.assertEqual(self.nachrichten(), [], "erst wenn der Lauf weg ist, kommt der Neustart")
        self.lauf_weg(kind)
        self.assertEqual(self.reagieren(), [{"story": "S-1", "reaktion": "neu_gestartet", "laeufe": ["run-haengt"]}])
        (nachricht,) = self.nachrichten()
        self.assertEqual((nachricht["von"], nachricht["an"], nachricht["decke"], nachricht["status"]), ("plattform", "a1-autor-1", "auto", "offen"))
        self.assertEqual(self.reagieren(), [])
        self.assertEqual(len(self.nachrichten()), 1)

    def test_negativ_kein_zweiter_neustart_im_selben_stand(self):
        self.story()
        erstes = self.haengender_lauf()
        self.reagieren()
        self.lauf_weg(erstes)
        self.reagieren()
        zweites = self.haengender_lauf("run-zwei")
        self.assertEqual(self.reagieren(), [])
        self.assertIsNone(zweites.poll(), "der zweite hängende Lauf bleibt; die Eskalation ist nicht Sache dieses Moduls")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET runde = runde + 1 WHERE id = 'S-1'")
        self.assertEqual([r["reaktion"] for r in self.reagieren()], ["beendet"], "eine neue Runde hat wieder einen Neustart")

    def test_negativ_bewegter_lauf_wird_nicht_beendet(self):
        self.story()
        kind = self.haengender_lauf()
        daten = is_alive.laden()
        daten["schwellen"]["stillstand_min"] = 120
        self.assertEqual(self.reagieren(daten=daten), [])
        self.assertIsNone(kind.poll())

    def test_negativ_angehalten_beendet_und_weckt_nicht(self):
        self.story()
        kind = self.haengender_lauf()
        self.assertEqual(self.reagieren(angehalten=True), [])
        self.assertIsNone(kind.poll())
        self.assertEqual(self.nachrichten(), [])

    # --- Empfänger -------------------------------------------------------------

    def test_naechster_akteur_je_rolle_ist_ein_agent_nie_ein_mensch(self):
        self.story()
        m = kern.modell()
        with kern.lesen() as db:
            story = db.execute("SELECT * FROM eintraege WHERE id = 'S-1'").fetchone()
            for rolle in sorted({r["akteur"] for r in is_alive.laden()["erwartet"].values()} | {"T-AM"}):
                with self.subTest(rolle=rolle):
                    an = takt._naechster_akteur(db, story, rolle)
                    self.assertIn(an, m["agents"])
                    self.assertNotIn(an, kern.MENSCHEN)

    def test_takt_ruft_is_alive_in_jedem_durchgang(self):
        gerufen = []
        original = is_alive_wecken.reagieren
        is_alive_wecken.reagieren = lambda m, *rest: gerufen.append(rest) or [{"story": "S-1", "reaktion": "geweckt"}]
        self.addCleanup(setattr, is_alive_wecken, "reagieren", original)
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            self.ok(takt.einmal(max_parallel=1))
        self.assertEqual(ausgabe.getvalue(), "", "vor der Antwort von `./firma takt --einmal` steht nichts auf stdout")
        self.assertEqual(len(gerufen), 1)
        self.assertIs(gerufen[0][0], takt._naechster_akteur)
