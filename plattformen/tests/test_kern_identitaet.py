# Herkunft: test_nachpruefung_0140_r1.py (S-685: nach Version benannte Datei aufgelöst, Klassen und Methoden unverändert übernommen).
# Die Tabelle AUFRUFE und die Hilfe _handlungen stehen seit S-685 in plattformen/tests/aufrufe.py; NUR_GRUENDER und WEIGERT_SELBST bleiben hier.
# Geprüfte Module: kern (Reserviert, BelegLauncher, Terminal), launcher (BelegLauncherEcht), cli (CliOhneMensch), takt (TaktAufGruendersWort),
# guard (GuardAbkuerzungen, GuardFreigabe), planung (GoVorab), dauerauftrag (ChatZeit), sitzung und sicherung (WeitereWegeAufGruendersWort).
"""Nachprüfung 0.14.0, R1 (Identität und Rechte): je Befund der blinden Prüfung ein Test, der vor der Behebung rot war.

1. Reservierte Namen aus `COASE_AGENT` gelten nie als Agent (`identitaet_reserviert`).
2. `beleg: launcher` nur, wenn der Prozess vom Launcher des Laufs oder der Sitzung abstammt.
3. Handelnde Befehle ohne `--mensch` aus einer Claude-Session außerhalb der Firma nur mit `--als architekt` (`als_architekt_noetig`); jede Handlung der CLI ist eingeordnet.
4. Guard: jeder Anfang von `--dauerauftrag` und `--chat-…` an jedem Befehl.
6. Guard: `freigabe` prüft die Aktion, nicht das zweite Wort.
7. Go vorab: zweite Schranke im Kern (`planung.go_vorab_mensch`).
8. `terminal_fehlt` kennt `COASE_SITZUNG`.
9. `--chat-zeit` höchstens 5 Minuten voraus und höchstens 24 Stunden alt (`chat_zeit_ungueltig`).

Befund 5 (Variablenname, den erst die Shell bestimmt) bleibt offen: `OFFEN.md`, r1-5."""
import argparse
import json
import os
import subprocess
import sys
from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest
from aufrufe import AUFRUFE, _handlungen
from test_architektweg import ARCHITEKT, WegTest
from test_guard import GuardTest
from test_launcher import LauferTest

import cli
import dauerauftrag
import falsches_claude
import kern
import launcher
import planung
import profile
import takt


def ohne_firma(**dazu):
    return {**{k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG", "CLAUDECODE")}, **dazu}


class Reserviert(WegTest):
    NAMEN = ("takt", "cli", "launcher", "kern", "planung", "gruender", "sparring", "mensch", "terminal", "Takt", " gruender ")

    def test_reservierter_name_ist_nie_ein_agent(self):
        for name in self.NAMEN:
            with self.subTest(name=name), mock.patch.dict(os.environ, ohne_firma(COASE_AGENT=name), clear=True), kern.im_kontext(None):
                self.assertEqual(kern.agent_aus_umgebung(), "")
                self.assertIsNone(kern.kontext_oder_none())
                with self.assertRaises(kern.Verweigert) as fehler:
                    kern.kontext()
                self.assertEqual(fehler.exception.grund, "identitaet_reserviert")
                with self.assertRaises(kern.Verweigert) as fehler:
                    kern.nachweis("probe.eintrag")
                self.assertEqual(fehler.exception.grund, "identitaet_reserviert")
                self.nein(launcher.stoppen(frist_s=0), "identitaet_reserviert")
                self.assertFalse(kern.stop_pfad().exists(), "der Kill-Switch läuft nicht unter einem geliehenen Namen")
                eintrag = self.letzter()
                self.assertEqual((eintrag["art"], eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["beleg"], eintrag["herkunft"]),
                                 ("launcher.stoppen", "REFUSED", "kern", "plattform", "keiner", "ohne_identitaet"))
        self.assertEqual([e for e in self.kette() if e["art_akteur"] == "agent" and e["agent"].strip().casefold() in kern.RESERVIERTE_NAMEN], [])

    def test_an_der_cli_nie_die_eigene_identitaet_des_prozesses(self):
        for name in ("takt", "gruender"):
            with mock.patch.dict(os.environ, ohne_firma(COASE_AGENT=name), clear=True), kern.im_kontext(None):
                self.verweigert(self.firma("stop"), "identitaet_reserviert")
                self.verweigert(self.firma("plan", "einheit", "A", "betrieb", "100", "--mensch", "gruender"), "identitaet_reserviert")
            for eintrag in self.kette()[-2:]:
                self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["beleg"], eintrag["daten"]["grund"]), ("REFUSED", "cli", "keiner", "identitaet_reserviert"),
                                 "unter dem Prozess, der verweigert")
        self.assertFalse(kern.stop_pfad().exists())
        self.assertEqual([e for e in self.kette() if e["art"] == "launcher.stoppen"], [])

    def test_ein_echter_agent_bleibt_ein_agent_und_kein_agent_heisst_wie_ein_mensch(self):
        with mock.patch.dict(os.environ, ohne_firma(COASE_AGENT="a1-autor-1"), clear=True), kern.im_kontext(None):
            self.assertEqual((kern.kontext()["agent"], kern.kontext()["art_akteur"]), ("a1-autor-1", "agent"))
        for name in (*kern.PLATTFORM_IDENTITAETEN, *kern.MENSCHEN, "mensch", "terminal"):
            self.assertIn(name, kern.RESERVIERTE_NAMEN)
            self.assertTrue(profile.name_reserviert(name), name)
            self.assertNotIn(name, kern.modell()["agents"])
        self.assertFalse(profile.name_reserviert("a1-autor-1"))


class BelegLauncher(FirmaTest):
    def setUp(self):
        super().setUp()
        self.fremd = subprocess.Popen([sys.executable, "-I", "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)  # lebt, steht aber nicht in der Elternkette
        self.addCleanup(self._beenden)
        tot = subprocess.Popen([sys.executable, "-I", "-c", "pass"])
        tot.wait()
        self.tot = tot.pid

    def _beenden(self):
        self.fremd.stdin.close()
        self.fremd.wait()

    def beleg(self, datei, daten, **umgebung):
        kern._VOM_LAUNCHER.clear()
        kern.json_schreiben(kern.laufzeit() / datei, daten)
        with mock.patch.dict(os.environ, ohne_firma(COASE_AGENT="a1-po", **umgebung), clear=True), kern.im_kontext(None):
            k = kern.kontext()
        kern._VOM_LAUNCHER.clear()
        return k["beleg"], k["herkunft"]

    def test_datei_allein_reicht_nicht(self):
        lauf = {"agent": "a1-po", "run": "L-77"}
        for pids in ({"launcher_pid": 1, "kind_pid": 2}, {"launcher_pid": self.fremd.pid, "kind_pid": self.tot}, {"launcher_pid": self.tot}, {}, {"launcher_pid": True},
                     {"launcher_pid": str(os.getpid())}, {"launcher_pid": 0, "kind_pid": -1}):
            with self.subTest(pids=pids):
                self.assertEqual(self.beleg("laeufe/L-77/prozess.json", {**lauf, **pids}, COASE_RUN="L-77"), ("umgebung", "lauf:L-77"))
                self.assertEqual(self.beleg("sitzungen_aktiv/s-9.json", {"agent": "a1-po", "sitzung": "s-9", **pids}, COASE_SITZUNG="s-9"), ("umgebung", "sitzung:s-9"))

    def test_launcher_oder_kind_in_der_elternkette(self):
        # U17d: Die Dateien tragen die Startzeit, wie der Launcher sie schreibt (`launcher.startzeit`); ohne sie zählt eine PID nicht mehr (BelegLauncherStartzeit).
        eigen = {"launcher_pid": os.getpid(), "launcher_start_genau": launcher.prozess_start(os.getpid())}
        self.assertEqual(self.beleg("laeufe/L-77/prozess.json", {"agent": "a1-po", "run": "L-77", **eigen}, COASE_RUN="L-77"), ("launcher", "lauf:L-77"))
        kette = [(os.getpid(), ()), (4242, ()), (4141, ()), (1, ())]  # wie im Lauf: Prozess, claude (Kind), Launcher, PID 1
        start = {4242: "bsd:4242.000001", 4141: "bsd:4141.000001", 1: "bsd:1.000001"}  # die Startzeiten der nachgestellten Prozesse
        with mock.patch.object(kern, "elternkette", return_value=kette), mock.patch.object(launcher, "prozess_start", side_effect=start.get):
            for pids in ({"launcher_pid": self.tot, "kind_pid": 4242, "kind_start_genau": start[4242]},
                         {"launcher_pid": 4141, "launcher_start_genau": start[4141], "kind_pid": self.fremd.pid},
                         {"launcher_pid": 4141, "launcher_start_genau": start[4141]}):
                with self.subTest(pids=pids):
                    self.assertEqual(self.beleg("laeufe/L-77/prozess.json", {"agent": "a1-po", "run": "L-77", **pids}, COASE_RUN="L-77"), ("launcher", "lauf:L-77"))
            self.assertEqual(self.beleg("sitzungen_aktiv/s-9.json", {"agent": "a1-po", "sitzung": "s-9", "launcher_pid": 4141, "launcher_start_genau": start[4141]},
                                        COASE_SITZUNG="s-9"), ("launcher", "sitzung:s-9"))
            self.assertEqual(self.beleg("laeufe/L-77/prozess.json", {"agent": "a1-po", "run": "L-77", "launcher_pid": 1, "launcher_start_genau": start[1]}, COASE_RUN="L-77"),
                             ("umgebung", "lauf:L-77"), "PID 1 steht in jeder Kette")
        self.assertEqual(self.beleg("laeufe/L-77/prozess.json", {"agent": "a1-autor-1", "run": "L-77", **eigen}, COASE_RUN="L-77"), ("umgebung", "lauf:L-77"),
                         "der Lauf gehört einem anderen Agenten")

    def test_unlesbare_kette_ist_umgebung_und_kein_abbruch(self):
        eigen = {"launcher_pid": os.getpid(), "launcher_start_genau": launcher.prozess_start(os.getpid())}  # U17d: mit Startzeit, sonst prüfte das die Kette nicht
        for ersatz in ({"side_effect": OSError("zu")}, {"return_value": []}):
            with mock.patch.object(kern, "elternkette", **ersatz):
                self.assertEqual(self.beleg("laeufe/L-77/prozess.json", {"agent": "a1-po", "run": "L-77", **eigen}, COASE_RUN="L-77"), ("umgebung", "lauf:L-77"))

    def test_im_kindprozess_wie_im_echten_lauf(self):
        """Der Test ist der Launcher: Sein Kind trägt `launcher`. Dasselbe Kind mit der PID eines fremden Prozesses in der Datei trägt `umgebung`.
        U17d: Die Datei trägt wie beim Launcher die Startzeit der PID (`launcher.prozess_start`)."""
        skript = ("import sys; sys.path.insert(0, sys.argv[1]); import kern; print(kern.kontext()['beleg'])")
        ordner = str(kern.Path(kern.__file__).resolve().parent)
        umgebung = ohne_firma(COASE_AGENT="a1-po", COASE_RUN="L-78")
        for pid, erwartet in ((os.getpid(), "launcher"), (self.fremd.pid, "umgebung")):
            kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-78" / "prozess.json",
                                {"agent": "a1-po", "run": "L-78", "launcher_pid": pid, "launcher_start_genau": launcher.prozess_start(pid)})
            fertig = subprocess.run([sys.executable, "-c", skript, ordner], capture_output=True, text=True, env=umgebung, stdin=subprocess.DEVNULL)
            self.assertEqual((fertig.returncode, fertig.stdout.strip()), (0, erwartet), fertig.stderr)


class BelegLauncherEcht(LauferTest):
    """S-684: Verhalten statt Quelltext-Suche. Die Sitzungsmarke prüft test_launcher_sitzung.Sitzungsmarken.test_marke_traegt_die_startzeit_und_der_start_raeumt_abgerissene."""

    def test_lauf_traegt_die_pid_des_launchers_vor_dem_start_des_kinds(self):
        geschrieben, echt = [], kern.json_schreiben

        def mitschreiben(pfad, daten, *args, **kwargs):
            if kern.Path(pfad).name == "prozess.json":
                geschrieben.append(dict(daten))
            return echt(pfad, daten, *args, **kwargs)

        self.claude.verhalten(json=falsches_claude.ERFOLG)
        with mock.patch.object(kern, "json_schreiben", side_effect=mitschreiben):
            self.ok(launcher.lauf("stabs-agent", "Probe"))
        erste = geschrieben[0]
        self.assertNotIn("kind_pid", erste, "die erste Fassung entsteht vor dem Start des Kinds")
        self.assertEqual((erste["launcher_pid"], erste["launcher_start_genau"]), (os.getpid(), launcher.prozess_start(os.getpid())))
        self.assertTrue(erste["launcher_start"])


# AUFRUFE (ein Aufruf je Handlung) und _handlungen (die Handlungen des Parsers): plattformen/tests/aufrufe.py (S-685).
# Allein der Gründer im eigenen Terminal: Diese Handlungen verweigert `handlung_weg.nur_gruender_terminal` noch vor der Menschenprüfung.
NUR_GRUENDER = (frozenset(h for h in AUFRUFE if h.split(".")[0] in ("planpruefer", "p2", "ticket", "zielmittel", "zielhalt", "konsequenzimpuls",
                                                                     "story-entsperren"))  # S-467 (Nachbesserung, Befund 3)
                | {"adhoc.einschalten", "adhoc.ausschalten"}  # S-455, S-590, S-456, S-582
                | {"adhoc.ersetzen-einschalten", "adhoc.ersetzen-ausschalten"}  # S-1664
                | {"anfrage.einschalten", "anfrage.ausschalten"}  # S-1554
                | {"anfrage.zurueckgehalten", "anfrage.lesen", "anfrage.verwerfen"}  # S-1497
                | {"anfrage.kennzeichnen"}  # S-1501
                | {"anfrage.antwort"}  # S-1506
                | {"partner.einschalten", "partner.ausschalten", "partner.vertrag"}  # S-1630
                | {"vollmacht.aussen-einschalten", "vollmacht.aussen-ausschalten"}  # S-669
                | {"vollmacht.beleg-einschalten", "vollmacht.beleg-ausschalten"}  # S-667
                | {"stab.schalten"}  # S-725
                | {"messakteur.schalten"}  # S-722
                | {"werkzeugschritt.schalten"}  # S-723
                | {"mandatsblock.einschalten", "mandatsblock.ausschalten"}  # S-479
                | {"k6.schalten", "k6.zieltore"}  # S-693 (Nachbesserung, Befund 1)
                | {"k9.schalten"}  # S-817 (F-226 k1)
                | {"story.extern-abnehmen"}  # E2b (Entscheidung des Gründers 04.12.)
                | {"produkt.vorspulen"}  # Notfallpatch 0.19.0-2 (Entscheidung 087)
                | {"sicherung.wiederherstellen"}  # RS-04 (Gruender 09.12.)
                | {"planung.zurueckstellung-zuruecknehmen"}  # Nachbesserung S-484 (Eintrag 108)
                | {"messlauf-fernvergabe.einschalten", "messlauf-fernvergabe.ausschalten"}  # S-782
                | {"rechner.setzen"}  # O168
                | {"befund.schliessen"}  # S-912 (BF-481)
                | {"sandbox.messen"}  # S-1461
                | {"dienstleister.kontakte"})  # S-1495
WEIGERT_SELBST = ("nur_mensch_im_eigenen_terminal",)


class CliOhneMensch(WegTest):
    def aufruf(self, handlung, *mehr):
        return self.firma(*handlung.split("."), *AUFRUFE[handlung], *mehr)

    def test_jede_handlung_der_cli_ist_eingeordnet_und_haelt_ihre_klasse(self):
        """Aus der Session des Architekten ohne `--als`: Lesendes läuft, Handelndes ohne Menschenprüfung verweigert `als_architekt_noetig`, alles andere verweigert
        die Menschenprüfung selbst. Keine Handlung außer den lesenden hinterlässt einen Eintrag DECIDED. Eine neue Handlung ohne Zeile hier macht den Test rot."""
        self.assertEqual(_handlungen(), set(AUFRUFE), "jede Handlung des Parsers braucht eine Zeile in AUFRUFE")
        self.assertEqual(cli.LESEND & cli.OHNE_MENSCH, frozenset())
        self.assertLessEqual(cli.LESEND | cli.OHNE_MENSCH, set(AUFRUFE))
        for handlung in sorted(AUFRUFE):
            with self.subTest(handlung=handlung):
                ab = len(self.kette())
                with self.architekt_sitzung():
                    code, text = self.aufruf(handlung)
                neu = self.kette()[ab:]
                if handlung in cli.LESEND:
                    self.assertNotIn("als_architekt_noetig", text)
                    self.assertNotIn("nur_mensch_im_eigenen_terminal", text)
                    self.assertLessEqual({e["agent"] for e in neu}, {"cli", "dashboard", "pruefen"}, neu)
                    continue
                grund = ("als_architekt_noetig" if handlung in cli.OHNE_MENSCH else "nur_stab" if handlung in cli.NUR_STAB
                         else "nur_architekt" if handlung in cli.NUR_ARCHITEKT
                         else "anfrage_freigabe_ohne_terminal" if handlung == "anfrage.freigeben"  # S-1506: eigene Weigerung je Weg
                         else "nur_gruender_terminal" if handlung in NUR_GRUENDER else WEIGERT_SELBST[0])
                self.verweigert((code, text), grund)
                self.assertEqual([e["ergebnis"] for e in neu], ["REFUSED"], neu)
                self.assertEqual((neu[0]["agent"], neu[0]["art_akteur"]), ("cli", "plattform"))
                if handlung in cli.OHNE_MENSCH:
                    self.assertEqual((neu[0]["art"], neu[0]["daten"]["grund"], neu[0]["wie"]["befehl"]), ("dauerauftrag.weg_noetig", "als_architekt_noetig", handlung.replace(".", " ")))
        self.assertFalse(kern.stop_pfad().exists(), "stop ohne --als setzt keinen STOP")

    def test_modellprobe_zaehlt_als_handlung(self):
        with self.architekt_sitzung():
            self.verweigert(self.firma("pruefen", "--modelle"), "als_architekt_noetig")
            self.verweigert(self.firma("pruefen", "--modelle", "--als", "architekt"), "grundlage_fehlt")
        self.assertEqual([e for e in self.kette() if e["art"] == "cli.pruefen"], [])

    def test_stop_auf_gruenders_wort_steht_unter_dem_architekten(self):
        with self.architekt_sitzung():
            self.verweigert(self.firma("stop"), "als_architekt_noetig")
            self.verweigert(self.firma("stop", "--als", "architekt"), "grundlage_fehlt")
            self.assertFalse(kern.stop_pfad().exists())
            self.entschieden(self.firma("stop", *self.chat("Halt die Firma an.")))
        self.assertTrue(kern.stop_pfad().exists())
        eintrag = self.letzter("launcher.stoppen")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["fuer"], eintrag["herkunft"], eintrag["beleg"], eintrag["auftrag"]["klausel"]),
                         ("DECIDED", ARCHITEKT, "agent", "mensch:gruender", "chat", "umgebung", "Halt die Firma an."))
        kennung = self.erteilt()
        with self.architekt_sitzung():
            code, text = self.firma("stop", *self.da(kennung))
        self.assertIn("REFUSED ausserhalb_dauerauftrag", text)

    def test_bericht_und_austausch_auf_gruenders_wort(self):
        with self.architekt_sitzung():
            self.entschieden(self.firma("bericht", *self.chat("Schreib den Bericht.")))
            self.entschieden(self.firma("austausch", "senden", *self.chat("Sende den Bericht.")))
        for art in ("austausch.bericht", "austausch.senden"):
            eintrag = self.letzter(art)
            self.assertEqual((eintrag["agent"], eintrag["fuer"], eintrag["auftrag"]["art"]), ("austausch", ARCHITEKT, "chat"), art)

    def test_terminal_launchd_und_agenten_der_firma_bleiben_wie_sie_waren(self):
        with self.als(None):  # der Mensch im eigenen Terminal
            self.entschieden(self.firma("stop"))
        eintrag = self.letzter("launcher.stoppen")
        self.assertEqual((eintrag["agent"], eintrag["beleg"]), ("mensch:terminal", "tty"))
        kern.stop_pfad().unlink()
        with mock.patch.dict(os.environ, ohne_firma(), clear=True), kern.im_kontext(None):  # wie unter launchd: kein Agent, kein Terminal, kein CLAUDECODE
            self.entschieden(self.firma("stop"))
            kern.stop_pfad().unlink()
            self.entschieden(self.firma("takt", "--einmal"))
        self.assertEqual((self.letzter("launcher.stoppen")["agent"], self.letzter("takt.einmal")["agent"] if self.letzter("takt.einmal") else "takt"), ("cli", "takt"))
        for umgebung in ({"COASE_AGENT": "stabs-agent", "COASE_RUN": "L-1"}, {"COASE_AGENT": "stabs-agent", "COASE_SITZUNG": "s-1"}):
            with mock.patch.dict(os.environ, ohne_firma(CLAUDECODE="1", **umgebung), clear=True), kern.im_kontext(None):  # Agent der Firma: Claude Code setzt CLAUDECODE auch dort
                self.entschieden(self.firma("stop"))
            self.assertEqual(self.letzter("launcher.stoppen")["agent"], "stabs-agent")
            kern.stop_pfad().unlink()
        self.assertEqual([e for e in self.kette() if e["art"] == "dauerauftrag.weg_noetig"], [])

    def test_takt_kennt_dauer_und_dauerauftrag(self):
        parser = cli._parser()
        self.assertTrue(parser.parse_args(["takt", "--dauer"]).dauer)
        a = parser.parse_args(["takt", "--einmal", "--dauerauftrag", "DA-1", "--als", "architekt"])
        self.assertEqual((a.dauer, a.einmal, a.dauerauftrag, a.als), (False, True, "DA-1", "architekt"))


class TaktAufGruendersWort(LauferTest, WegTest):
    def test_takt_startet_den_lauf_fuer_den_architekten(self):
        for einheit in ("A", "pruefzelle", "Q"):
            self.budget(einheit=einheit)
        with self.architekt_sitzung():
            self.verweigert(self.firma("takt", "--einmal"), "als_architekt_noetig")
            self.assertEqual(self.claude.aufrufe(), [])
            code, text = self.firma("takt", "--einmal", *self.chat("Lass den Takt einmal laufen."))
        self.assertEqual(code, 0, text)
        gestartet = json.loads(text.split("\n", 1)[1])["gestartet"]
        self.assertEqual([(g["art"], g["agent"], g["gegenstand"], g["status"]) for g in gestartet], [("umsetzung", "a1-autor-1", self.story, "DECIDED")], text)
        angenommen = self.letzter("launcher.lauf_angenommen")
        self.assertEqual((angenommen["agent"], angenommen["fuer"], angenommen["auftrag"]["art"], angenommen["auftrag"]["klausel"]),
                         ("launcher", "takt", "chat", "Lass den Takt einmal laufen."))
        sperre = next(e for e in self.kette() if e["art"] == "kern.sperre_nehmen" and e["agent"] == "takt")
        self.assertEqual((sperre["fuer"], sperre["auftrag"]["art"]), (ARCHITEKT, "chat"), "der Durchgang nennt, für wen der Takt lief")


class GuardAbkuerzungen(GuardTest):
    def test_jeder_anfang_von_dauerauftrag_und_chat_an_jedem_befehl(self):
        with self.als("stabs-agent"):
            self.alle_gesperrt([f"./firma {befehl} {option}" for befehl in ("lauf a1-autor-1 --auftrag x", "sitzung T-1", "stop", "status", "pruefen", "bericht", "freigabe liste")
                                for option in ("--d DA-1", "--da DA-1", "--dau DA-1", "--dauer DA-1", "--dauer=DA-1", "--dauera DA-1", "--dauerauftrag=DA-1", "--D DA-1",
                                               "--c x", "--ch x", "--chat x", "--chat-k x", "--chat-zeit=2026-11-15T10:00:00", "--chat-sitzung s")], "firma_als_architekt")
            self.alle_gesperrt([f"./firma takt --einmal {option}" for option in ("--d DA-1", "--da DA-1", "--daue DA-1", "--dauer=DA-1", "--dauera DA-1", "--dauerauftrag DA-1",
                                                                              "--c x", "--chat-klausel x")], "firma_als_architekt")
            self.alle_erlaubt(["./firma takt --dauer", "./firma takt --dauer --pause 30", "./firma takt --einmal", "./firma lauf a1-autor-1 --auftrag x", "./firma status",
                               "./firma pruefen"])
        with self.als(ARCHITEKT):
            self.gesperrt(self.bash("./firma zustimmungen --d DA-1"))


class GuardFreigabe(GuardTest):
    def test_die_aktion_zaehlt_nicht_das_zweite_wort(self):
        for agent in ("stabs-agent", "a1-po"):
            with self.als(agent):
                self.alle_gesperrt(["./firma freigabe --status liste erteilen A-1 --mensch gruender", "./firma freigabe --status liste ablehnen A-1 --mensch gruender",
                                    "./firma freigabe --status liste", "./firma freigabe --grund liste", "./firma freigabe --st liste erteilen A-1",
                                    "./firma freigabe --mensch liste erteilen A-1", "./firma freigabe liste --grund erteilen", "./firma freigabe --status=offen",
                                    "./firma freigabe --status=offen erteilen A-1", "./firma freigabe liste erteilen", "./firma freigabe liste $X"], "freigabe_nur_mensch")
                self.alle_erlaubt(["./firma freigabe liste", "./firma freigabe liste --status erteilt", "./firma freigabe liste --status=", "./firma freigabe --status offen liste",
                                   "./firma freigabe --status=erteilt liste"])

    def test_argparse_liest_es_wie_der_guard(self):
        """Der Fall aus der Prüfung: Für argparse ist `liste` der Wert von `--status` und `erteilen` die Aktion."""
        a = cli._parser().parse_args(["freigabe", "--status", "liste", "erteilen", "A-1", "--mensch", "gruender"])
        self.assertEqual((a.aktion, a.id, a.status), ("erteilen", "A-1", "liste"))
        self.assertIsNone(cli._parser().parse_args(["freigabe", "--status", "liste"]).aktion)


class GoVorab(WegTest):
    def test_zweite_schranke_im_kern(self):
        """Am Befehl vorbei (`dauerauftrag.NUR_TERMINAL` greift nur über die CLI): Der Kontext des Architekten mit Wort im Chat setzt kein Go vorab."""
        with self.architekt_sitzung(), kern.im_kontext(kern.plattform_kontext("cli")):
            k = self.ok(dauerauftrag.als_architekt("verwerfen", chat_klausel="Setz das Go vorab.", chat_zeit=kern.jetzt_iso(), chat_sitzung="s-1"))["kontext"]
            with kern.im_kontext(k):
                self.assertEqual(kern.mensch_pruefen("gruender"), "mensch:gruender", "ohne die Schranke gälte der Architekt hier als Gruender")
                self.nein(planung.go_vorab_mensch("gruender", self.p, "Seiten vorab"), "nur_gruender_terminal")
        with kern.lesen() as db:
            self.assertFalse(planung.go_vorab_gilt(db, self.p))
        eintrag = self.letzter("planung.go_vorab_mensch")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["daten"]["grund"]), ("REFUSED", ARCHITEKT, "nur_gruender_terminal"))
        self.ok(self.go_vorab())  # Gruender im eigenen Terminal setzt es weiter
        with kern.lesen() as db:
            self.assertTrue(planung.go_vorab_gilt(db, self.p))


class Terminal(FirmaTest):
    def test_sitzung_der_firma_ist_kein_eigenes_terminal(self):
        with self.als(None):
            self.assertEqual(kern.terminal_fehlt(), "")
            for variable in ("COASE_RUN", "COASE_SITZUNG", "CLAUDECODE"):
                with mock.patch.dict(os.environ, {variable: "s-1"}):
                    self.assertEqual(kern.terminal_fehlt(), f"umgebung:{variable}")
                    with self.assertRaises(kern.Verweigert) as fehler:
                        kern.mensch_pruefen("gruender")
                    self.assertEqual((fehler.exception.grund, fehler.exception.daten), ("nur_mensch_im_eigenen_terminal", {"fehlt": f"umgebung:{variable}"}))
                    self.assertFalse(kern.mensch_am_terminal())
            self.assertEqual(kern.kontext()["agent"], "cli")


class ChatZeit(WegTest):
    def plan(self, zeit):
        # S-382 (D-130): `plan` ist nur Terminal; `start` bleibt auf dem Architektenweg erlaubt und ist wiederholbar.
        return self.firma("start", *self.chat(zeit=zeit.isoformat(timespec="seconds")))

    def test_fenster_fuenf_minuten_voraus_und_24_stunden_zurueck(self):
        jetzt = kern.jetzt().replace(microsecond=0)
        with self.architekt_sitzung(), mock.patch.object(kern, "jetzt", return_value=jetzt):
            for zeit, grenze in ((jetzt - timedelta(hours=24, seconds=1), "alter"), (jetzt - timedelta(days=30), "alter"), (jetzt + timedelta(minutes=5, seconds=1), "zukunft"),
                                 (jetzt + timedelta(hours=1), "zukunft")):
                code, text = self.plan(zeit)
                self.verweigert((code, text), "chat_zeit_ungueltig")
                self.assertEqual(json.loads(text.split("\n", 1)[1])["grenze"], grenze)
            self.verweigert(self.firma("start", *self.chat(zeit="1999-01-01T00:00:00")), "chat_zeit_ungueltig")
            self.assertNotIn(ARCHITEKT, [e["agent"] for e in self.kette()])
            for zeit in (jetzt - timedelta(hours=24), jetzt - timedelta(hours=23, minutes=59), jetzt, jetzt + timedelta(minutes=5)):
                self.entschieden(self.plan(zeit))
        self.assertEqual((dauerauftrag.CHAT_VORLAUF_MIN, dauerauftrag.CHAT_ALTER_MAX_H), (5, 24))


class WeitereWegeAufGruendersWort(LauferTest, WegTest):
    """Die übrigen Befehle, die `--als architekt` neu annehmen: Mit Gruenders Wort scheitert keiner an der Identität."""

    def test_sitzung_modellprobe_und_sichern(self):
        import bus
        self.budget()
        with self.als("a1-po"):
            termin = self.ok(bus.termin_anfragen(["a1-teamcoach", "a1-autor-1"], "Schnittstelle klären", runden=1))["id"]
        self.claude.verhalten(result_je_agent={"a1-teamcoach": "Einverstanden.\nZUSTIMMUNG", "a1-autor-1": "Passt.\nZUSTIMMUNG"})
        with self.architekt_sitzung():
            self.verweigert(self.firma("sitzung", termin), "als_architekt_noetig")
            self.entschieden(self.firma("sitzung", termin, *self.chat("Führ die Sitzung durch.")))
        beitrag = self.letzter("sitzung.beitrag")
        self.assertEqual((beitrag["art_akteur"], beitrag["fuer"], beitrag["auftrag"]["art"]), ("agent", ARCHITEKT, "chat"), "der Beitrag nennt, für wen die Sitzung lief")
        angenommen = self.letzter("launcher.lauf_angenommen")
        self.assertEqual((angenommen["agent"], angenommen["fuer"], angenommen["auftrag"]["klausel"]), ("launcher", "sitzung", "Führ die Sitzung durch."))
        with self.architekt_sitzung():
            code, text = self.firma("pruefen", "--modelle", *self.chat("Prüf die Modelle."))
        eintrag = self.letzter("cli.pruefen")
        self.assertEqual((eintrag["agent"], eintrag["fuer"], eintrag["auftrag"]["art"], eintrag["daten"]["pruefungen"]["modelle"]), ("pruefen", ARCHITEKT, "chat", True), text)
        with self.architekt_sitzung():
            code, text = self.firma("sichern", *self.chat("Sichere die Firma."))
        eintrag = self.letzter("sicherung.sichern")  # ohne Gerüst-Repo im Test endet es fachlich, nicht an der Identität
        self.assertEqual((eintrag["agent"], eintrag["fuer"], eintrag["auftrag"]["art"], eintrag["daten"]["grund"]), (ARCHITEKT, "mensch:gruender", "chat", "geruest_kein_repo"), text)
