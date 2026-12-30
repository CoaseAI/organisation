"""S-404 (H-18): Is-alive weckt ohne Mensch. wartet: Weckruf mit Absender `plattform`, sobald der Fakt da ist. haengt: beenden und einmal neu starten.
Echte Zeilen in der Datenbank; der hängende Lauf ist ein echter Kindprozess mit eigener Gruppe, wie beim Launcher."""
import contextlib
import io
import json
import os
import subprocess
import sys
from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest

import eskalation
import is_alive
import is_alive_wecken
import kern
import launcher
import mergequeue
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

    def lauf_aendern(self, run, **felder):
        datei = kern.laufzeit() / "laeufe" / run / "prozess.json"
        kern.json_schreiben(datei, json.loads(datei.read_text(encoding="utf-8")) | felder)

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

    # --- S-1720: einmal lesen, vor dem Handeln nachlesen ------------------------

    def test_s1720_k1_ein_durchgang_liest_je_einmal_vor_der_ersten_schreibtransaktion(self):
        jetzt, bis = kern.jetzt_iso(), (kern.jetzt() + timedelta(hours=1)).isoformat(timespec="seconds")
        self.story()  # wartet auf den Gründer
        self.aussenschritt()
        for kennung in ("S-2", "S-4"):  # berichtet, der Hauptzweig ist von S-3 reserviert
            self.story(kennung=kennung, claim=None)
        self.story(kennung="S-3")
        self.story(kennung="S-5", claim=None)  # steht, Eskalation ohne Empfänger: `_is_alive_vorbereiten` prüft sie selbst
        with kern.transaktion() as db:
            for kennung in ("S-2", "S-4"):
                db.execute("UPDATE eintraege SET bericht_fertig = 1 WHERE id = ?", (kennung,))
                db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, 1, 'p', 'c', 'R-1', ?)", (kennung, jetzt))
            db.execute("INSERT INTO merge_reservierungen (produkt, story, runde, bis, ts) VALUES ('p', 'S-3', 1, ?, ?)", (bis, jetzt))
            is_alive_wecken._merken(db, is_alive_wecken.STEHT + "S-5", {"stand": "in_arbeit|1", "anzahl": 10, "letzte": jetzt, "eskaliert": False})
        kind = self.haengender_lauf()
        datei = kern.laufzeit() / "laeufe" / "run-haengt" / "prozess.json"
        self.lauf_aendern("run-haengt", story="S-3", start=vor(1))
        folge = []

        def merken(name, funktion):
            def aufruf(*argumente, **rest):
                folge.append(name)
                return funktion(*argumente, **rest)
            return aufruf

        nicht_da = mock.Mock(side_effect=kern.Verweigert("empfaenger_unbekannt"))
        with mock.patch.object(launcher, "aktive_laeufe", merken("laeufe", launcher.aktive_laeufe)), \
                mock.patch.object(mergequeue, "_menschen_warten", merken("mensch", mergequeue._menschen_warten)), \
                mock.patch.object(kern, "transaktion", merken("transaktion", kern.transaktion)), \
                mock.patch.object(eskalation, "empfaenger", nicht_da), \
                mock.patch.object(is_alive, "pruefen", merken("pruefen", is_alive.pruefen)):
            takt._is_alive_reagieren(kern.modell(), takt._naechster_akteur, [], [], [])
        self.assertEqual((folge.count("laeufe"), folge.count("mensch")), (1, 1), folge)
        self.assertLess(max(folge.index("laeufe"), folge.index("mensch")), folge.index("transaktion"))
        self.assertTrue(nicht_da.called, "der Sonderfall in `_is_alive_vorbereiten` ist durchlaufen")
        self.assertGreater(folge.count("pruefen"), 5, "die fünf Stories und der Sonderfall")
        self.assertIsNone(kind.poll())

        # k2: mit dem gemerkten Stand dasselbe Urteil wie mit frischem Lesen
        with kern.lesen() as db:
            zeit = kern.jetzt()
            frisch = is_alive.pruefen_alle(db, jetzt=zeit)
        with is_alive.einmal_lesen() as gelesen, kern.lesen() as db:
            self.assertTrue(gelesen)
            self.assertEqual(is_alive.pruefen_alle(db, jetzt=zeit), frisch)
        zustaende = {b["story"]: (b["zustand"], (b["begruendung"] or {}).get("grund")) for b in frisch}
        self.assertEqual(zustaende["S-2"], ("wartet", "hauptzweig_reserviert"))
        self.assertEqual(zustaende["S-3"][0], "laeuft")

    def _zwischen_urteil_und_handeln(self, aenderung):
        """Ruft `aenderung` einmal, nachdem der Durchgang gelesen und geurteilt hat und bevor er nachliest."""
        original, offen = is_alive_wecken._nachgelesen, [aenderung]

        def nachgelesen(*argumente):
            if offen:
                offen.pop()()
            return original(*argumente)

        with mock.patch.object(is_alive_wecken, "_nachgelesen", nachgelesen), \
                mock.patch.object(launcher, "_kind_beenden", wraps=launcher._kind_beenden) as beenden:
            reaktionen = self.reagieren()
        self.assertEqual(offen, [], "die Änderung lag zwischen Lesen und Handeln")
        return reaktionen, beenden

    def test_s1720_k3_ende_nach_dem_lesen_beendet_nichts(self):
        self.story()
        kind = self.haengender_lauf()

        def ende():
            kind.kill()
            self.lauf_weg(kind)

        reaktionen, beenden = self._zwischen_urteil_und_handeln(ende)
        self.assertEqual((reaktionen, beenden.call_count), ([], 0))

    def test_s1720_k3_fremde_pid_nach_dem_lesen_beendet_nichts(self):
        self.story()
        kind = self.haengender_lauf()
        fremd = lambda: self.lauf_aendern("run-haengt", kind_start="proc:0:0", kind_start_genau="proc:0:0")
        reaktionen, beenden = self._zwischen_urteil_und_handeln(fremd)
        self.assertEqual((reaktionen, beenden.call_count, kind.poll()), ([], 0, None))

    def _neuer_lauf(self):
        kind = self.haengender_lauf("run-neu")
        self.lauf_aendern("run-neu", start=kern.jetzt_iso())
        return kind

    def test_s1720_k3_neuer_lauf_nach_dem_lesen_beendet_nichts(self):
        self.story()
        alt = self.haengender_lauf()
        neu = []
        reaktionen, beenden = self._zwischen_urteil_und_handeln(lambda: neu.append(self._neuer_lauf()))
        self.assertEqual((reaktionen, beenden.call_count, alt.poll(), neu[0].poll()), ([], 0, None, None))

    def test_s1720_k3_weiter_haengender_lauf_wird_beendet(self):
        self.story()
        kind = self.haengender_lauf()
        reaktionen, _ = self._zwischen_urteil_und_handeln(lambda: None)
        self.assertEqual(reaktionen, [{"story": "S-1", "reaktion": "beendet", "laeufe": ["run-haengt"]}])
        self.assertLess(kind.wait(timeout=10), 0)

    def test_s1720_k3_steht_mit_neuem_lauf_nach_dem_lesen_zaehlt_nicht(self):
        self.story()
        reaktionen, _ = self._zwischen_urteil_und_handeln(self._neuer_lauf)
        self.assertEqual((reaktionen, self.nachrichten(), self.marken()), ([], [], []))

    def test_s1720_k3_fakt_mit_neuem_lauf_nach_dem_lesen_weckt_nicht(self):
        self.story()
        self.aussenschritt()
        self.reagieren()
        self.entschieden()
        reaktionen, _ = self._zwischen_urteil_und_handeln(self._neuer_lauf)
        self.assertEqual((reaktionen, self.nachrichten(), self.marken()), ([], [], []))

    def test_s1720_k3_neustart_mit_neuem_lauf_nach_dem_lesen_beendet_nichts(self):
        self.story()
        alt = self.haengender_lauf()
        self.reagieren()
        self.lauf_weg(alt)
        original, neu = is_alive_wecken._klaerung_fuehren, []

        def klaerung(*argumente):
            if not neu:
                neu.append(self._neuer_lauf())
            return original(*argumente)

        with mock.patch.object(is_alive_wecken, "_klaerung_fuehren", klaerung):
            reaktionen = self.reagieren()
        # wie ohne gemerkten Stand: Der Neustart hängt nur daran, dass der beendete Lauf weg ist
        self.assertEqual(reaktionen, [{"story": "S-1", "reaktion": "neu_gestartet", "laeufe": ["run-haengt"]}])
        self.assertIsNone(neu[0].poll())

    def _nach_dem_lesen(self, aenderung):
        """Ruft `aenderung(db)` einmal, nachdem der Durchgang gelesen hat und bevor er über die erste Story urteilt."""
        original, offen = is_alive_wecken._klaerung_fuehren, [aenderung]

        def klaerung(db, *argumente):
            if offen:
                self.assertTrue(is_alive.gemerkt())
                offen.pop()(db)
            return original(db, *argumente)

        with mock.patch.object(is_alive_wecken, "_klaerung_fuehren", klaerung):
            reaktionen = self.reagieren()
        self.assertEqual(offen, [])
        return reaktionen

    def _lauf_endet(self, kind):
        """Das Kind ist weg, `prozess.json` gelöscht; der Launcher (hier der Test, im Dauerlauf der Takt) lebt weiter."""
        kind.kill()
        self.lauf_weg(kind)

    def _ende_am_fakt(self, start):
        self.story()
        self.aussenschritt()
        kind = self.haengender_lauf()
        self.reagieren()
        self.assertEqual(self.marken(), ["isalive:warten:S-1"])
        self.lauf_aendern("run-haengt", start=vor(start))
        self.entschieden()
        self.assertEqual(self._nach_dem_lesen(lambda db: self._lauf_endet(kind)), [{"story": "S-1", "reaktion": "geweckt", "fakt": "aussenschritt AS-1"}])
        self.assertEqual(len(self.nachrichten()), 1)
        self.assertNotIn("isalive:warten:S-1", self.marken())

    def test_s1720_ende_vor_dem_urteil_weckt_am_fakt_nach_laeuft(self):
        self._ende_am_fakt(1)

    def test_s1720_ende_vor_dem_urteil_weckt_am_fakt_nach_haengt(self):
        self._ende_am_fakt(60)

    def test_s1720_negativ_lebender_lauf_loescht_die_marke_ohne_weckruf(self):
        self.story()
        self.aussenschritt()
        kind = self.haengender_lauf()
        self.reagieren()
        self.lauf_aendern("run-haengt", start=vor(1))
        self.entschieden()
        self.assertEqual((self._nach_dem_lesen(lambda db: None), self.nachrichten(), self.marken(), kind.poll()), ([], [], [], None))

    def test_s1720_ende_vor_dem_urteil_beginnt_die_folge_nicht_neu(self):
        self.story()
        with kern.transaktion() as db:
            is_alive_wecken._merken(db, is_alive_wecken.STEHT + "S-1", {"stand": "in_arbeit|1", "anzahl": 1, "letzte": vor(20), "eskaliert": False})
        kind = self._neuer_lauf()
        self.assertEqual([r["reaktion"] for r in self._nach_dem_lesen(lambda db: (kind.kill(), self.lauf_weg(kind, "run-neu")))], ["eskaliert"])

    def test_s1720_detailprotokoll_nur_vor_dem_beenden_erneut_gelesen(self):
        self.story()  # steht am Fakt
        self.aussenschritt()
        self.reagieren()
        self.entschieden()
        self.story(kennung="S-2")  # steht
        self.story(kennung="S-3")  # hängt
        self.haengender_lauf()
        self.lauf_aendern("run-haengt", story="S-3")
        gelesen = []

        def aufrufe(jetzt):
            gelesen.append(is_alive.gemerkt())
            return {}

        with mock.patch.object(is_alive, "werkzeugaufrufe", aufrufe):
            reaktionen = self.reagieren()
        self.assertEqual([(r["story"], r["reaktion"]) for r in reaktionen], [("S-1", "geweckt"), ("S-2", "geweckt"), ("S-3", "beendet")])
        self.assertEqual(gelesen, [True, False], "einmal für den Durchgang, einmal frisch vor dem Beenden von S-3")

    def _halter_im_eintrag(self, aenderung):
        """S-2 steht hinter S-3, die nach dem Lesen auf den Gründer wartet: der Halter im Is-alive-Eintrag von S-2."""
        jetzt, bis = kern.jetzt_iso(), (kern.jetzt() + timedelta(hours=1)).isoformat(timespec="seconds")
        self.story(kennung="S-2", claim=None)
        self.story(kennung="S-3")
        self.aussenschritt()
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET bezug = 'S-3' WHERE id = 'AS-1'")
            db.execute("UPDATE eintraege SET bericht_fertig = 1 WHERE id = 'S-2'")
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES ('S-2', 1, 'p', 'c', 'R-1', ?)", (jetzt,))
            db.execute("INSERT INTO merge_reservierungen (produkt, story, runde, bis, ts) VALUES ('p', 'S-3', 1, ?, ?)", (bis, jetzt))
        with mock.patch.object(kern, "nachweis", wraps=kern.nachweis) as nachweis:
            self._nach_dem_lesen(aenderung)
        (eintrag,) = [a.args[1] for a in nachweis.call_args_list if a.args[0] == is_alive_wecken.EINTRAG and a.args[1]["story"] == "S-2"]
        (halter,) = eintrag["hauptzweig_reserviert"]
        self.assertEqual(halter["story"], "S-3")
        return halter

    def test_s1720_halter_wartet_auf_menschen(self):
        self.assertEqual(self._halter_im_eintrag(lambda db: None)["aussenschritte"], ["AS-1"])

    def test_s1720_halter_mit_erledigtem_aussenschritt_wartet_nicht_auf_menschen(self):
        halter = self._halter_im_eintrag(lambda db: db.execute("UPDATE aussenschritte SET status = 'abgeschlossen' WHERE id = 'AS-1'"))
        self.assertNotIn("aussenschritte", halter)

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
