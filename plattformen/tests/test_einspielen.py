"""Patch 0.16.7, W6: `./firma einspielen --ref <ref>`. Mit einem Ersatz für launchctl und die Prozessliste (die Nähte `einspielen.launchctl`,
`einspielen.prozesse`, `einspielen.warten`); das Update läuft echt auf einem kleinen Gerüst (wie test_sicherung.Update). Der Takt wird nie doppelt
gestartet, ein Fehler im Update lässt ihn im Zustand von vorher, ein laufender Lauf verweigert `lauf_aktiv`, ohne etwas anzuhalten."""
import contextlib
import errno
import io
import json
import os
import plistlib
import shlex
import shutil
import signal
import subprocess
from datetime import timedelta
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER
from test_architektweg import ARCHITEKT, WegTest
from test_sicherung import GIT_UMGEBUNG, SicherungTest

import cli
import einspielen
import freigabe
import kern
import launcher
import tagesblatt
import takt


class Launchd:
    """Ersatz für launchd: ein Dienst, geladen oder nicht, und die PIDs der Takt-Prozesse."""

    def __init__(self, geladen, pids=(), traege=0, haelt=False):
        """`traege`: so viele Abfragen nach bootout bleibt der Dienst noch geladen (launchd entlädt ihn erst nach dem Ende des Prozesses). `haelt`: nach
        bootout ist der Dienst entladen, aber der Prozess lebt weiter."""
        self.geladen, self.pids, self.aufrufe, self.naechste, self.traege, self.ausstehend = geladen, list(pids), [], 4242, traege, 0
        self.haelt = haelt

    def launchctl(self, *argumente):
        self.aufrufe.append(argumente)
        art = argumente[0]
        if art == "print":
            if self.ausstehend:
                self.ausstehend -= 1
                if not self.ausstehend:
                    self.geladen, self.pids = False, []
                return 0, "state = stopping\n"
            return (0 if self.geladen else 113), "state = running\n"
        if art == "bootout":
            if not self.geladen:
                return 3, ""
            if self.traege:
                self.ausstehend = self.traege
                return 5, "Boot-out failed: 5: Input/output error\n"
            self.geladen = False
            if not self.haelt:
                self.pids = []
            return 0, ""
        if art == "bootstrap":
            if self.geladen:
                return 5, "Bootstrap failed: 5: Input/output error\n"
            self.geladen = True
            self.pids.append(self.naechste)
            self.naechste += 1
            return 0, ""
        return 1, ""

    def arten(self):
        return [a[0] for a in self.aufrufe if a[0] != "print"]


class Systemd:
    """U11a: Ersatz für `systemctl --user`, Gegenstück zu `Launchd`. `traege`, `haelt` wie dort; `zustand`: feste Ausgabe von
    `show -p ActiveState,SubState`, Text (Exit 0) oder (Exit, Text), bis zum nächsten stop; `bus=False`: jeder Aufruf scheitert mit Exit 1."""

    def __init__(self, geladen, pids=(), traege=0, haelt=False, zustand=None, bus=True, load_state="loaded", fragment=""):
        self.geladen, self.pids, self.aufrufe, self.naechste, self.traege, self.ausstehend = geladen, list(pids), [], 4242, traege, 0
        self.haelt, self.zustand, self.bus, self.load_state, self.fragment = haelt, zustand, bus, load_state, fragment

    def systemctl(self, *argumente):
        self.aufrufe.append(argumente)
        if not self.bus:
            return 1, ""
        if argumente == ("show", "-p", "ActiveState,SubState", einspielen.TAKT_UNIT):
            if self.ausstehend:
                self.ausstehend -= 1
                if not self.ausstehend:
                    self.geladen, self.pids = False, []
                return 0, "ActiveState=deactivating\nSubState=stop-sigterm\n"
            if self.zustand is not None:
                return self.zustand if isinstance(self.zustand, tuple) else (0, self.zustand)
            return 0, "ActiveState=active\nSubState=running\n" if self.geladen else "ActiveState=inactive\nSubState=dead\n"
        if argumente == ("show", "-p", "LoadState,FragmentPath", einspielen.TAKT_UNIT):
            return 0, f"LoadState={self.load_state}\nFragmentPath={self.fragment}\n"
        if argumente == ("stop", "--no-block", einspielen.TAKT_UNIT):
            self.zustand = None
            if not self.geladen:
                return 0, ""
            if self.traege:
                self.ausstehend = self.traege
                return 0, ""
            self.geladen = False
            if not self.haelt:
                self.pids = []
            return 0, ""
        if argumente == ("daemon-reload",):
            return 0, ""
        if argumente == ("start", einspielen.TAKT_UNIT):
            if self.geladen:
                return 0, ""
            self.geladen = True
            self.pids.append(self.naechste)
            self.naechste += 1
            return 0, ""
        return 1, ""

    def arten(self):
        return [a[0] for a in self.aufrufe if a[0] != "show"]


def warten_ersatz(bedingung, frist_s):
    """Wie `einspielen.warten`, ohne Schlaf: höchstens zehn Abfragen."""
    for _ in range(10):
        wert = bedingung()
        if wert:
            return wert
    return wert


# S-492: Linter des kleinen Gerüsts, in jedem Stand darüber enthalten. Rot, wenn das Modell des geprüften Stands `ungueltig` sagt.
LINTER_KLEIN = """import os, sys
assert len(sys.argv) == 2 and sys.flags.isolated
pfad = os.path.join(sys.argv[1], "model", "organisation.yaml")
text = open(pfad, encoding="utf-8").read() if os.path.exists(pfad) else ""
if "ungueltig" in text:
    print("LR7: Text aus dem neuen Stand")
    print("Befunde: 1")
    sys.exit(1)
print("Befunde: 0")
"""


class EinspielenTest(SicherungTest):
    def setUp(self):
        super().setUp()
        betriebsart = mock.patch.object(kern, "betriebsart", return_value="macos")  # U10a: alle Erben laufen als macos, auch im Linux-Container
        betriebsart.start()
        self.addCleanup(betriebsart.stop)
        linter = self.home / "geruest" / einspielen.MODELL_LINTER
        linter.parent.mkdir(parents=True, exist_ok=True)
        linter.write_text(LINTER_KLEIN, encoding="utf-8")
        self.plist = self.home / "takt.plist"
        self.plist.write_bytes(plistlib.dumps({"Label": einspielen.TAKT_DIENST, "KeepAlive": {"SuccessfulExit": False}}))
        kern.konfiguration_setzen(takt_plist=str(self.plist))
        self.gut = self.erzeugen("import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text('neu')\n")
        self.pruefung = {"ok": True, "ergebnisse": {"kette": True, "modell": True}}

    def erzeugen(self, inhalt):
        (self.home / "geruest" / "bootstrap").mkdir(exist_ok=True)
        (self.home / "geruest" / "bootstrap" / "erzeugen.py").write_text(inhalt, encoding="utf-8")
        umgebung = {**os.environ, **GIT_UMGEBUNG}
        subprocess.run(["git", "add", "."], cwd=self.home / "geruest", check=True, env=umgebung)
        subprocess.run(["git", "commit", "-q", "-m", "erzeugen"], cwd=self.home / "geruest", check=True, env=umgebung)
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.home / "geruest", capture_output=True, text=True, check=True).stdout.strip()

    @contextlib.contextmanager
    def launchd(self, dienst, pruefung=None):
        with mock.patch.object(einspielen, "launchctl", dienst.launchctl), mock.patch.object(einspielen, "prozesse", lambda: sorted(dienst.pids)), \
                mock.patch.object(einspielen, "warten", warten_ersatz), \
                mock.patch.object(einspielen, "_pruefen_als_prozess", return_value=pruefung or self.pruefung):
            yield dienst

    def einspielen(self, ref):
        with self.als(None):
            return einspielen.einspielen(ref)

    def kopf(self):
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.home / "geruest", capture_output=True, text=True, check=True).stdout.strip()


# U11a (Umzug WSL): die Vorlage der Unit und die echte Naht `dienst` (vor dem Ersatz in SystemdTest).
VORLAGE_UNIT = PLATTFORMEN_ORDNER.parent / "bootstrap" / "vorlagen" / "linux" / einspielen.TAKT_UNIT
ECHTE_NAHT = einspielen.dienst


class SystemdTest(EinspielenTest):
    """U11a: Basis ohne eigene Tests. Die Betriebsart bleibt macos (EinspielenTest.setUp); ersetzt wird nur die Naht `einspielen.dienst`, sie liefert je
    Aufruf ein neues `DienstSystemd`. So laufen fremde Linux-Zweige (launcher, sicherung) auf dem Mac nicht mit. Die Unit ist die ausgefüllte Vorlage.
    `launchd(...)` macht aus einem `Launchd` ein `Systemd`: Geerbte Fälle laufen ohne Änderung unter systemd."""

    def setUp(self):
        super().setUp()
        naht = mock.patch.object(einspielen, "dienst", lambda: einspielen.DienstSystemd())
        naht.start()
        self.addCleanup(naht.stop)
        self.unit = self.home / einspielen.TAKT_UNIT
        self.unit_text = VORLAGE_UNIT.read_text(encoding="utf-8").replace("{{FIRMA}}", str(self.home)).replace("{{CLAUDE_BIN_DIR}}", "/usr/bin")
        self.unit.write_text(self.unit_text, encoding="utf-8")
        kern.konfiguration_setzen(takt_unit=str(self.unit))

    @contextlib.contextmanager
    def systemd(self, dienst, pruefung=None):
        if not dienst.fragment:
            dienst.fragment = str(self.unit)
        with mock.patch.object(einspielen, "systemctl", dienst.systemctl), mock.patch.object(einspielen, "prozesse", lambda: sorted(dienst.pids)), \
                mock.patch.object(einspielen, "warten", warten_ersatz), \
                mock.patch.object(einspielen, "_pruefen_als_prozess", return_value=pruefung or self.pruefung), \
                mock.patch.object(einspielen, "launchctl", side_effect=AssertionError("U11a: launchctl unter systemd")):
            yield dienst

    def launchd(self, dienst, pruefung=None):
        return self.systemd(Systemd(dienst.geladen, dienst.pids, dienst.traege, dienst.haelt), pruefung)


class Ablauf(EinspielenTest):
    def test_takt_lief_wird_angehalten_und_genau_einmal_gestartet(self):
        alt = self.kopf()
        neu = self.erzeugen("import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text('neuer')\n")
        subprocess.run(["git", "checkout", "-q", alt], cwd=self.home / "geruest", check=True)
        with self.launchd(Launchd(True, [111])) as d:
            daten = self.ok(self.einspielen(neu))
        self.assertEqual(d.arten(), ["bootout", "bootstrap"], "genau einmal angehalten und einmal gestartet")
        self.assertEqual([a for a in d.aufrufe if a[0] == "bootstrap"], [("bootstrap", f"gui/{os.getuid()}", str(self.plist))])
        self.assertEqual((daten["alt"], daten["neu"], daten["takt"]), (alt, neu, {"lief": True, "pid": 4242, "prozesse": 1}))
        self.assertEqual(daten["pruefen"], self.pruefung)
        self.assertEqual(self.kopf(), neu)
        eintrag = self.letzter("einspielen.einspielen")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["daten"]["neu"], eintrag["daten"]["takt"]["pid"]), ("DECIDED", "mensch:gruender", neu, 4242))
        self.assertNotIn(str(self.plist), json.dumps(eintrag), "kein Pfad in der Kette")
        self.assertFalse(kern.stop_aktiv())

    def test_ohne_takt_startet_keinen(self):
        with self.launchd(Launchd(False)) as d:
            daten = self.ok(self.einspielen(self.gut))
        self.assertEqual(d.arten(), [])
        self.assertEqual(daten["takt"], {"lief": False, "pid": None, "prozesse": 0})

    def test_fehler_im_update_laesst_den_takt_wie_vorher(self):
        alt = self.kopf()
        schlecht = self.erzeugen("raise SystemExit(3)\n")
        subprocess.run(["git", "checkout", "-q", alt], cwd=self.home / "geruest", check=True)
        for geladen in (True, False):
            with self.subTest(geladen=geladen), self.launchd(Launchd(geladen, [111] if geladen else [])) as d:
                antwort = self.nein(self.einspielen(schlecht), "erzeugen_fehlgeschlagen")
                self.assertEqual(d.geladen, geladen)
                self.assertEqual(len(d.pids), 1 if geladen else 0, "nie doppelt")
                self.assertEqual(d.arten(), ["bootout", "bootstrap"] if geladen else [])
                self.assertEqual(antwort["daten"]["takt"], {"lief": geladen, "pid": 4242 if geladen else None})
                self.assertEqual(self.kopf(), alt)

    def test_absturz_im_update_startet_den_takt_wieder(self):
        with self.launchd(Launchd(True, [111])) as d, mock.patch.object(einspielen.sicherung, "update", side_effect=RuntimeError("Probe")):
            antwort = self.einspielen(self.gut)
        self.assertEqual(antwort["status"], "REFUSED")
        self.assertEqual((d.arten(), d.geladen, len(d.pids)), (["bootout", "bootstrap"], True, 1))

    def test_bootout_mit_fehler_und_traeger_dienst(self):
        """launchd meldet bootout mit Exit 5, entlädt den Dienst aber erst zwei Abfragen später: kein takt_nicht_angehalten, genau ein Start."""
        with self.launchd(Launchd(True, [111], traege=2)) as d:
            daten = self.ok(self.einspielen(self.gut))
        self.assertEqual((d.arten(), daten["takt"]), (["bootout", "bootstrap"], {"lief": True, "pid": 4242, "prozesse": 1}))

    def test_dienst_bleibt_geladen(self):
        with self.launchd(Launchd(True, [111], traege=99)) as d:
            self.nein(self.einspielen(self.gut), "takt_nicht_angehalten")
        self.assertEqual(d.arten(), ["bootout"], "kein update, kein zweiter Start")

    def test_pruefen_rot_laesst_den_takt_angehalten(self):
        with self.launchd(Launchd(True, [111]), {"ok": False, "ergebnisse": {"kette": True, "linter": False}, "grund": "REFUSED pruefung_fehlgeschlagen"}) as d:
            antwort = self.nein(self.einspielen(self.gut), "pruefung_fehlgeschlagen")
        self.assertEqual((d.arten(), d.geladen, d.pids), (["bootout"], False, []))
        self.assertEqual(antwort["daten"]["pruefen"]["ergebnisse"], {"kette": True, "linter": False})
        self.assertIn("launchctl bootstrap", antwort["daten"]["ersatz"])

    def test_abschluss_prueft_genau_einen_prozess(self):
        dienst = Launchd(True, [111])
        echt = dienst.launchctl

        def zwei(*argumente):
            code, aus = echt(*argumente)
            if argumente[0] == "bootstrap":
                dienst.pids.append(999)  # ein zweiter Takt-Prozess taucht auf
            return code, aus
        dienst.launchctl = zwei
        with self.launchd(dienst):
            antwort = self.nein(self.einspielen(self.gut), "abschluss_fehlgeschlagen")
        self.assertEqual(antwort["daten"]["takt"]["prozesse"], 2)


class Abbruch(EinspielenTest):
    """Befunde 2 und 3 der Prüfung: „Der Takt lief“ geht über einen Abbruch nicht verloren (Merker in laufzeit/), Strg-C und SIGTERM starten ihn wieder."""

    def test_nach_takt_haelt_nicht_startet_der_zweite_aufruf_den_takt(self):
        dienst = Launchd(True, [111], haelt=True)
        with self.launchd(dienst) as d:
            self.nein(self.einspielen(self.gut), "takt_haelt_nicht")
            self.assertEqual((d.arten(), d.geladen, d.pids), (["bootout"], False, [111]))
            self.assertTrue(einspielen.merker_steht())
            antwort = self.nein(self.einspielen(self.gut), "takt_haelt_nicht")
            self.assertIn("noch einmal einspielen", antwort["daten"]["ersatz"])
            self.assertEqual(d.arten(), ["bootout"], "solange der alte Prozess lebt: nichts")
            d.pids = []  # der alte Prozess endet
            daten = self.ok(self.einspielen(self.gut))
        self.assertEqual((d.arten(), daten["takt"]), (["bootout", "bootstrap"], {"lief": True, "pid": 4242, "prozesse": 1}))
        self.assertFalse(einspielen.merker_steht(), "gelöscht, sobald der Dienst wieder geladen ist")

    def test_nach_rotem_pruefen_startet_das_naechste_einspielen_den_takt(self):
        alt = self.kopf()
        with self.launchd(Launchd(True, [111]), {"ok": False, "ergebnisse": {"linter": False}, "grund": "REFUSED pruefung_fehlgeschlagen"}) as d:
            self.nein(self.einspielen(self.gut), "pruefung_fehlgeschlagen")
        self.assertTrue(einspielen.merker_steht())
        with self.launchd(d):
            daten = self.ok(self.einspielen(alt))
        self.assertEqual((d.arten(), daten["takt"]["lief"], daten["takt"]["pid"]), (["bootout", "bootstrap"], True, 4242))
        self.assertFalse(einspielen.merker_steht())

    def test_strg_c_im_update_und_in_pruefen_startet_den_takt_wieder(self):
        for wo in ("update", "pruefen"):
            with self.subTest(wo=wo):
                d = Launchd(True, [111])
                with self.launchd(d), self.als(None), self.assertRaises(KeyboardInterrupt):
                    if wo == "update":
                        with mock.patch.object(einspielen.sicherung, "update", side_effect=KeyboardInterrupt):
                            einspielen.einspielen(self.gut)
                    else:
                        with mock.patch.object(einspielen, "_pruefen_als_prozess", side_effect=KeyboardInterrupt):
                            einspielen.einspielen(self.gut)
                self.assertEqual((d.arten(), d.geladen, len(d.pids)), (["bootout", "bootstrap"], True, 1))
                self.assertFalse(einspielen.merker_steht())

    def test_ohne_takt_kein_merker(self):
        with self.launchd(Launchd(False)), mock.patch.object(einspielen.sicherung, "update", side_effect=KeyboardInterrupt), self.als(None), \
                self.assertRaises(KeyboardInterrupt):
            einspielen.einspielen(self.gut)
        self.assertFalse(einspielen.merker_steht())

    def test_gescheiterter_neustart_steht_in_der_antwort(self):
        alt = self.kopf()
        schlecht = self.erzeugen("raise SystemExit(3)\n")
        subprocess.run(["git", "checkout", "-q", alt], cwd=self.home / "geruest", check=True)
        dienst = Launchd(True, [111])
        echt = dienst.launchctl
        dienst.launchctl = lambda *a: (5, "") if a[0] == "bootstrap" else echt(*a)
        with self.launchd(dienst):
            antwort = self.nein(self.einspielen(schlecht), "erzeugen_fehlgeschlagen")
        self.assertEqual(antwort["daten"]["takt"], {"lief": True, "pid": None, "neustart": "fehlgeschlagen"})
        self.assertIn("launchctl bootstrap", antwort["daten"]["ersatz"])
        self.assertTrue(einspielen.merker_steht(), "das nächste einspielen startet ihn")


class Weigerungen(EinspielenTest):
    def test_plist_ungueltig_haelt_nichts_an(self):
        for inhalt in (b"<plist/>", plistlib.dumps({"Label": "de.andere.firma"}), None):
            with self.subTest(inhalt=inhalt):
                if inhalt is None:
                    self.plist.unlink()
                else:
                    self.plist.write_bytes(inhalt)
                with self.launchd(Launchd(True, [111])) as d:
                    self.nein(self.einspielen(self.gut), "takt_plist_ungueltig")
                self.assertEqual((d.arten(), d.geladen, d.pids), ([], True, [111]))
                self.assertFalse(einspielen.merker_steht())

    def test_plist_kaputt_ist_kein_interner_fehler(self):
        """S-226 (OPL-68.a): kaputtes XML, leere Datei, Wurzel ohne Wörterbuch, Ordner statt Datei: takt_plist_ungueltig, nie interner_fehler."""
        for inhalt in (b"<?xml version='1.0'?><plist><dict><key>Label</key>", b"<plist><dict><key>Label</key><string>x", b"",
                       plistlib.dumps(["de.coaseai.firma.takt"]), plistlib.dumps("de.coaseai.firma.takt"), "ordner"):
            with self.subTest(inhalt=inhalt):
                if self.plist.is_dir():
                    self.plist.rmdir()
                else:
                    self.plist.unlink(missing_ok=True)
                if inhalt == "ordner":
                    self.plist.mkdir()
                else:
                    self.plist.write_bytes(inhalt)
                with self.launchd(Launchd(True, [111])) as d:
                    self.nein(self.einspielen(self.gut), "takt_plist_ungueltig")
                self.assertEqual((d.arten(), d.geladen, d.pids), ([], True, [111]))
                self.assertFalse(einspielen.merker_steht())
        self.plist.rmdir()

    def test_takt_plist_kein_text_ist_kein_interner_fehler(self):
        for wert in (5, ["a"], {"pfad": "x"}, True):
            with self.subTest(wert=wert):
                kern.konfiguration_setzen(takt_plist=wert)
                with self.launchd(Launchd(True, [111])) as d:
                    self.nein(self.einspielen(self.gut), "takt_plist_ungueltig")
                self.assertEqual((d.arten(), d.geladen, d.pids), ([], True, [111]))
                self.assertFalse(einspielen.merker_steht())

    def test_lauf_aktiv_haelt_nichts_an(self):
        alt = self.kopf()
        with self.launchd(Launchd(True, [111])) as d, mock.patch.object(launcher, "aufraeumen"), \
                mock.patch.object(launcher, "aktive_laeufe", return_value=[{"run": "run-7", "agent": "a1-autor-1"}]):
            antwort = self.nein(self.einspielen(self.gut), "lauf_aktiv")
        self.assertEqual(antwort["daten"]["laeufe"], ["run-7"])
        self.assertEqual(d.aufrufe, [], "launchctl nie gerufen")
        self.assertEqual((d.geladen, d.pids, self.kopf()), (True, [111], alt))
        self.assertIsNone(self.letzter("sicherung.update"))
        self.assertFalse(kern.stop_aktiv())

    def test_takt_von_hand_wird_nicht_angehalten(self):
        with self.launchd(Launchd(False, [555])) as d:
            self.nein(self.einspielen(self.gut), "takt_ohne_dienst")
        self.assertEqual((d.arten(), d.pids), ([], [555]))

    def test_nur_mensch_und_ref(self):
        with self.launchd(Launchd(True, [111])) as d:
            self.nein(einspielen.einspielen(self.gut), "nur_mensch_im_eigenen_terminal")
            self.nein(self.einspielen("--detach"), "ref_ungueltig")
            self.nein(self.einspielen(""), "ref_ungueltig")
        self.assertEqual(d.aufrufe, [])

    def test_offene_sitzung(self):
        with self.launchd(Launchd(True, [111])) as d, mock.patch.object(launcher, "offene_sitzungen", return_value=[{"sitzung": "T-1", "agent": "stabs-agent"}]):
            self.nein(self.einspielen(self.gut), "update_offene_sitzung")
        self.assertEqual(d.arten(), [])


class Naehte(EinspielenTest):
    def test_starten_nie_wenn_ein_takt_lebt_oder_der_dienst_geladen_ist(self):
        for dienst, erwartet in ((Launchd(False, [7]), 7), (Launchd(True, []), None)):
            with self.subTest(geladen=dienst.geladen), self.launchd(dienst):
                self.assertEqual(einspielen._starten(), erwartet)
                self.assertEqual(dienst.arten(), [])

    def test_plist_ohne_konfiguration_im_home_des_aufrufers(self):
        kern.konfiguration_setzen(takt_plist="")
        with mock.patch.dict(os.environ, {"HOME": str(self.home / "nutzer")}):
            self.assertEqual(einspielen._plist(), self.home / "nutzer" / "Library" / "LaunchAgents" / "de.coaseai.firma.takt.plist")
        self.assertEqual(cli.TAKT_DIENST, einspielen.TAKT_DIENST)

    def test_agenten_sperrt_der_guard(self):
        import guard
        self.assertFalse({"einspielen", "architekt"} & (guard.FIRMA_LESEN | guard.FIRMA_STARTEN), "nur Mensch oder Architekt außerhalb der Firma")

    def test_pruefen_als_eigener_prozess(self):
        ordner = self.home / "geruest" / "plattformen"
        ordner.mkdir(parents=True, exist_ok=True)
        for ausgabe, code, ok in (({"ok": True, "ergebnisse": [{"pruefung": "kette", "ok": True}]}, 0, True),
                                  ({"ergebnisse": [{"pruefung": "kette", "ok": True}, {"pruefung": "linter", "ok": False}]}, 1, False)):
            kopf = "DECIDED" if code == 0 else "REFUSED pruefung_fehlgeschlagen"
            (ordner / "cli.py").write_text(f"import json, os, sys\nassert sys.argv[1:] == ['pruefen'] and os.environ['COASE_HOME']\n"
                                           f"print({kopf!r})\nprint(json.dumps({ausgabe!r}))\nsys.exit({code})\n", encoding="utf-8")
            with self.subTest(ok=ok):
                self.assertEqual(einspielen._pruefen_als_prozess()["ok"], ok)

    def test_cli_gibt_alt_neu_und_pid_aus(self):
        aus = io.StringIO()
        with self.launchd(Launchd(True, [111])), self.als(None), contextlib.redirect_stdout(aus):
            self.assertEqual(cli.main(["einspielen", "--ref", self.gut]), 0)
        kopf, daten = aus.getvalue().split("\n", 1)
        daten = json.loads(daten)
        self.assertEqual((kopf, daten["neu"], daten["takt"]["pid"]), ("DECIDED", self.gut, 4242))


class Zustimmung(EinspielenTest):
    """S-452 (H-47): Ein Stand aus dem Produkt `organisation` geht nur mit Zustimmung ins Gerüst; Gerüst-Patch und Rückweg ohne, mit Vermerk. Das Produkt ist
    eine echte Kopie des Gerüsts, Herkunft wie in der Firma über `integration.produkt_anlegen` in der Kette."""

    VERMERK = "ohne Zustimmung: Patch/Rückweg"

    def setUp(self):
        super().setUp()
        self.start = self.kopf()
        self.produkt = self.home / "produkte" / "organisation"
        self.git(self.home, "clone", "-q", "--no-hardlinks", str(self.home / "geruest"), str(self.produkt))
        self.git(self.produkt, "remote", "remove", "origin")
        with self.als("stabs-agent"):
            kern.nachweis("integration.produkt_anlegen", {"produkt": "organisation", "commit": self.start, "herkunft": "geruest"})

    def git(self, ordner, *argumente):
        return subprocess.run(["git", *argumente], cwd=ordner, capture_output=True, text=True, check=True, env={**os.environ, **GIT_UMGEBUNG}).stdout.strip()

    def commit(self, ordner, datei, inhalt):
        (ordner / datei).write_text(inhalt, encoding="utf-8")
        self.git(ordner, "add", datei)
        self.git(ordner, "commit", "-q", "-m", datei)
        return self.git(ordner, "rev-parse", "HEAD")

    def produkt_commit(self, inhalt="neu\n"):
        """Arbeit im Produkt, ins Gerüst geholt (wie über GitHub), aber noch nicht ausgecheckt."""
        commit = self.commit(self.produkt, "arbeit.txt", inhalt)
        self.git(self.home / "geruest", "fetch", "-q", str(self.produkt), "main")
        return commit

    def patch(self, inhalt="patch\n"):
        """Ein Patch, der nur im Gerüst entsteht; das Gerüst steht danach wieder auf dem alten Stand."""
        vorher = self.kopf()
        commit = self.commit(self.home / "geruest", "patch.txt", inhalt)
        self.git(self.home / "geruest", "tag", "org-patch", commit)
        self.git(self.home / "geruest", "checkout", "-q", "--detach", vorher)
        return commit

    def zeile(self, commit, ergebnis, kennung="ZU-1"):
        werte = (kennung, "organisation", commit, commit, "0.0.2", self.start, "0.0.1", "S-1", "[]", "[]", ergebnis, "Grund", "unternehmensarchitekt", "",
                 kern.jetzt_iso())
        with kern.transaktion() as db:
            db.execute("INSERT INTO zustimmungen (id, produkt, version, commit_hash, org_version, basis_commit, basis_version, story, pfade, regeln, ergebnis, "
                       "begruendung, agent, run, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", werte)

    def antrag(self, kennung="ZU-1"):
        """Freigabeantrag Art organisation wie aus `zustimmen` außerhalb des Rahmens."""
        with kern.transaktion() as db:
            nummer = freigabe.antrag_einfuegen(db, "organisation", {"zustimmung": kennung}, "was", "warum", "risiko", "rollback", "nachweis",
                                               "unternehmensarchitekt")
            db.execute("UPDATE zustimmungen SET freigabe = ? WHERE id = ?", (nummer, kennung))
        return nummer

    def verweigert_ohne_wirkung(self, ref, ursache):
        """Verweigert in den Vorprüfungen: kein launchctl außer der Abfrage, kein Merker, kein update, das Gerüst bleibt."""
        vorher, updates = self.kopf(), len([e for e in self.kette() if e["art"] == "sicherung.update"])
        with self.launchd(Launchd(True, [111])) as d:
            antwort = self.nein(self.einspielen(ref), "zustimmung_fehlt")
        self.assertEqual((d.arten(), d.geladen, d.pids, self.kopf()), ([], True, [111], vorher))
        self.assertEqual(len([e for e in self.kette() if e["art"] == "sicherung.update"]), updates)
        self.assertFalse(einspielen.merker_steht())
        self.assertFalse(kern.stop_aktiv())
        self.assertEqual(antwort["daten"]["ursache"], ursache)
        return antwort["daten"]

    def gelingt(self, ref, erwartet):
        with self.launchd(Launchd(True, [111])) as d:
            daten = self.ok(self.einspielen(ref))
        self.assertEqual(d.arten(), ["bootout", "bootstrap"])
        self.assertEqual(daten["zustimmung"], erwartet)
        eintrag = self.letzter("einspielen.einspielen")
        self.assertEqual((eintrag["ergebnis"], eintrag["daten"]["zustimmung"]), ("DECIDED", erwartet), "derselbe Bezug im Ketteneintrag")
        self.assertEqual(self.kopf(), daten["neu"])
        return daten

    def test_einspielen_ohne_zustimmung_verweigert(self):
        commit = self.produkt_commit()
        daten = self.verweigert_ohne_wirkung(commit, "keine_zeile")
        self.assertEqual(daten["commit"], commit)
        self.assertNotIn("zustimmung", daten)

    def test_einspielen_nennt_zustimmung(self):
        commit = self.produkt_commit()
        self.zeile(commit, "zugestimmt")
        self.assertEqual(self.gelingt(commit, {"id": "ZU-1", "ergebnis": "zugestimmt"})["neu"], commit)

    def test_einspielen_nennt_freigabe_organisation(self):
        commit = self.produkt_commit()
        self.zeile(commit, "ausserhalb")
        nummer = self.antrag()
        with self.als(None):
            self.ok(freigabe.erteilen(nummer, "gruender"))
        self.gelingt(commit, {"id": "ZU-1", "ergebnis": "freigegeben", "freigabe": nummer})

    def test_einspielen_ausserhalb_oder_abgelehnt_verweigert(self):
        commit = self.produkt_commit()
        self.zeile(commit, "ausserhalb")
        daten = self.verweigert_ohne_wirkung(commit, "ausserhalb")
        self.assertEqual(daten["zustimmung"], {"id": "ZU-1", "ergebnis": "ausserhalb"})
        nummer = self.antrag()
        self.verweigert_ohne_wirkung(commit, "ausserhalb")  # offener Antrag ist keine Freigabe
        with self.als(None):
            self.ok(freigabe.ablehnen(nummer, "gruender", "nein"))
        self.verweigert_ohne_wirkung(commit, "abgelehnt")
        with kern.transaktion() as db:  # „freigegeben“ ohne erteilte Freigabe zählt nicht
            db.execute("UPDATE zustimmungen SET ergebnis = 'freigegeben'")
        self.verweigert_ohne_wirkung(commit, "freigabe_fehlt")

    def test_einspielen_patch_ohne_zustimmung_mit_vermerk(self):
        self.produkt_commit()  # offene Arbeit im Produkt, die der Patch nicht enthält
        patch = self.patch()
        self.assertEqual(self.gelingt("org-patch", {"vermerk": self.VERMERK, "art": "patch"})["neu"], patch)

    def test_einspielen_patch_bleibt_patch_nach_abgleich(self):
        """Ein mit `produkt abgleichen` ins Produkt geholter Gerüst-Stand ist keine Arbeit des Produkts."""
        patch = self.patch()
        self.git(self.produkt, "fetch", "-q", str(self.home / "geruest"), "org-patch")
        self.git(self.produkt, "merge", "-q", "--ff-only", patch)
        with self.als("stabs-agent"):
            kern.nachweis("integration.geruest_geholt", {"produkt": "organisation", "commit": patch})
        self.gelingt(patch, {"vermerk": self.VERMERK, "art": "patch"})

    def test_einspielen_rueckweg_ohne_zustimmung_mit_vermerk(self):
        self.git(self.home / "geruest", "tag", "org-alt", self.start)
        commit = self.produkt_commit()
        self.zeile(commit, "zugestimmt")
        self.gelingt(commit, {"id": "ZU-1", "ergebnis": "zugestimmt"})
        patch = self.patch()
        self.gelingt(patch, {"vermerk": self.VERMERK, "art": "patch"})
        shutil.rmtree(self.produkt)  # der Rückweg hängt nicht am Produkt
        self.assertEqual(self.gelingt("org-alt", {"vermerk": self.VERMERK, "art": "rueckweg"})["neu"], self.start)

    def test_einspielen_gleicher_baum_nimmt_die_zustimmung(self):
        """Der Merge auf GitHub hat eine andere Kennung und denselben Baum: Mit Zustimmung geht er, ohne nicht."""
        commit = self.produkt_commit()
        geruest = self.home / "geruest"
        merge = self.git(geruest, "commit-tree", f"{commit}^{{tree}}", "-p", self.start, "-p", commit, "-m", "Merge PR")
        self.verweigert_ohne_wirkung(merge, "keine_zeile")
        self.zeile(commit, "zugestimmt")
        self.gelingt(merge, {"id": "ZU-1", "ergebnis": "zugestimmt"})

    def test_einspielen_patch_ueber_produktarbeit_verweigert(self):
        """Negativtest: Ein Stand mit anderem Baum, der Arbeit des Produkts ohne Zustimmung mitbringt, ist kein Patch."""
        commit = self.produkt_commit()
        self.git(self.home / "geruest", "checkout", "-q", "--detach", commit)
        darauf = self.patch()
        self.git(self.home / "geruest", "checkout", "-q", "--detach", self.start)
        self.verweigert_ohne_wirkung(darauf, "keine_zeile")

    def test_einspielen_produkt_unlesbar_verweigert_neuen_stand(self):
        patch = self.patch()
        shutil.rmtree(self.produkt)
        with self.launchd(Launchd(True, [111])) as d:
            self.nein(self.einspielen(patch), "produkt_unlesbar")
        self.assertEqual((d.arten(), self.kopf()), ([], self.start))

    def test_einspielen_ref_unbekannt_haelt_nichts_an(self):
        with self.launchd(Launchd(True, [111])) as d:
            self.nein(self.einspielen("org-gibt-es-nicht"), "ref_unbekannt")
        self.assertEqual((d.arten(), d.geladen), ([], True))

    # --- S-703: Produktinhalt über Blobs ---

    def abweichend_vom_produkt(self, commit):
        """Kennung und Baum weichen von allen Commits und Bäumen des Produkts ab."""
        produkt = [z.split() for z in self.git(self.produkt, "log", "--all", "--format=%H %T").splitlines()]
        self.assertNotIn(commit, {c for c, _ in produkt})
        self.assertNotIn(self.git(self.home / "geruest", "rev-parse", f"{commit}^{{tree}}"), {b for _, b in produkt})

    def im_geruest(self, *schritte, basis=""):
        """Neue Commits nur im Gerüst, je Schritt {datei: inhalt oder None (löschen)}, ab `basis` (sonst Start); HEAD steht danach wieder auf dem Start.
        Liefert den letzten Commit."""
        geruest = self.home / "geruest"
        self.git(geruest, "checkout", "-q", "--detach", basis or self.start)
        for dateien in schritte:
            for datei, inhalt in dateien.items():
                if inhalt is None:
                    self.git(geruest, "rm", "-q", datei)
                else:
                    (geruest / datei).write_text(inhalt, encoding="utf-8")
                    self.git(geruest, "add", datei)
            self.git(geruest, "commit", "-q", "-m", "Schritt")
        commit = self.kopf()
        self.git(geruest, "checkout", "-q", "--detach", self.start)
        return commit

    def produkt_zwei_dateien(self):
        """Produktstand wie bei 0.18.6: Code und CHANGELOG geändert."""
        self.commit(self.produkt, "arbeit.txt", "Produktarbeit\n")
        commit = self.commit(self.produkt, "CHANGELOG.md", "Eintrag des Produkts\n")
        self.git(self.home / "geruest", "fetch", "-q", str(self.produkt), "main")
        return commit

    def test_negativ_produktbaum_plus_eine_zeile_verweigert(self):
        stand = self.produkt_zwei_dateien()
        darauf = self.im_geruest({"CHANGELOG.md": "Eintrag des Produkts\neine Zeile mehr\n"}, basis=stand)
        einzeln = self.git(self.home / "geruest", "commit-tree", f"{darauf}^{{tree}}", "-p", self.start, "-m", "neu zusammengesetzt")
        for commit in (darauf, einzeln):
            with self.subTest(commit=commit):
                self.abweichend_vom_produkt(commit)
                self.verweigert_ohne_wirkung(commit, "keine_zeile")

    def test_negativ_cherry_pick_aus_produkt_verweigert(self):
        stand = self.produkt_commit()
        geruest = self.home / "geruest"
        basis = self.im_geruest({"eigen.txt": "eigener Patch\n"})
        self.git(geruest, "checkout", "-q", "--detach", basis)
        self.git(geruest, "cherry-pick", stand)
        pick = self.kopf()
        self.git(geruest, "checkout", "-q", "--detach", self.start)
        self.abweichend_vom_produkt(pick)
        self.verweigert_ohne_wirkung(pick, "keine_zeile")

    def test_negativ_produktblob_im_zwischencommit_verweigert(self):
        self.produkt_commit("nur im Produkt\n")
        ziel = self.im_geruest({"zwischen.txt": "nur im Produkt\n"}, {"zwischen.txt": None, "patch.txt": "harmlos\n"})
        self.verweigert_ohne_wirkung(ziel, "keine_zeile")

    def test_negativ_produktblob_unter_anderem_pfad_verweigert(self):
        self.produkt_commit("verschoben\n")
        self.verweigert_ohne_wirkung(self.im_geruest({"anderswo.txt": "verschoben\n"}), "keine_zeile")

    def test_negativ_produkt_unlesbar_verweigert(self):
        """Das Produkt ist da, aber ein Blob seiner Arbeit fehlt."""
        self.produkt_commit()
        patch = self.patch()
        blob = self.git(self.produkt, "rev-parse", "HEAD:arbeit.txt")
        (self.produkt / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
        with self.launchd(Launchd(True, [111])) as d:
            self.nein(self.einspielen(patch), "produkt_unlesbar")
        self.assertEqual((d.arten(), self.kopf()), ([], self.start))

    def test_echter_patch_ohne_produktblob_ohne_zustimmung(self):
        self.produkt_zwei_dateien()  # offene Arbeit im Produkt
        patch = self.im_geruest({"patch.txt": "eins\n"}, {"patch.txt": "zwei\n", "CHANGELOG.md": "Eintrag des Patchs\n"})
        self.gelingt(patch, {"vermerk": self.VERMERK, "art": "patch"})

    def test_echter_patch_nach_abgleich_mit_dem_geruest_ohne_zustimmung(self):
        """Das Produkt hat eigene Arbeit und holt danach den Patch (Merge); der Patch bleibt Patch, auch der nächste."""
        self.produkt_commit()
        patch = self.patch()
        self.git(self.produkt, "fetch", "-q", str(self.home / "geruest"), "org-patch")
        self.git(self.produkt, "merge", "-q", "--no-ff", "-m", "Abgleich", patch)
        with self.als("stabs-agent"):
            kern.nachweis("integration.geruest_geholt", {"produkt": "organisation", "commit": patch})
        self.gelingt(patch, {"vermerk": self.VERMERK, "art": "patch"})
        self.gelingt(self.im_geruest({"zweiter.txt": "noch einer\n"}, basis=patch), {"vermerk": self.VERMERK, "art": "patch"})

    # --- S-703: Notfallpatch ---

    ANGABEN = {"regel": "Zustimmung vor dem Einspielen", "ausnahme": "ohne Zustimmung", "warum": "Takt steht", "grenze": "nur dieser Commit",
               "ablauf": "bis 2026-12-01"}

    def notfall(self, ref, angaben=None, mensch="gruender"):
        with self.als(None):
            return einspielen.einspielen(ref, mensch, self.ANGABEN if angaben is None else angaben)

    def nachweise(self):
        return [e for e in self.kette() if e["art"] == "einspielen.notfallpatch" and e["ergebnis"] == "DECIDED"]

    def ohne_wirkung(self, dienst):
        self.assertEqual((dienst.arten(), dienst.geladen, self.kopf(), self.nachweise()), ([], True, self.start, []))
        self.assertFalse(einspielen.merker_steht())

    def cli_notfall(self, ref):
        return ["einspielen", "--ref", ref, "--mensch", "gruender", "--notfallpatch",
                *(teil for feld, wert in self.ANGABEN.items() for teil in (f"--{feld}", wert))]

    def test_notfallpatch_mit_allen_angaben_im_gruender_terminal_mit_nachweis(self):
        commit = self.produkt_commit()
        self.zeile(commit, "abgelehnt")
        self.verweigert_ohne_wirkung(commit, "abgelehnt")  # ohne Schalter auch im Terminal des Gründers nicht
        aus = io.StringIO()
        with self.launchd(Launchd(True, [111])), self.als(None), contextlib.redirect_stdout(aus):
            self.assertEqual(cli.main(self.cli_notfall(commit)), 0, aus.getvalue())
        self.assertEqual(self.kopf(), commit)
        self.assertEqual(self.letzter("einspielen.einspielen")["daten"]["zustimmung"], {"vermerk": "Notfallpatch ohne Zustimmung", "art": "notfallpatch"})
        [eintrag] = self.nachweise()
        self.assertEqual((eintrag["agent"], eintrag["daten"]), ("mensch:gruender", {"commit": commit, "schalter": "--notfallpatch", **self.ANGABEN}))

    def test_negativ_notfallpatch_fehlende_oder_leere_angabe_verweigert(self):
        commit = self.produkt_commit()
        for feld in einspielen.NOTFALL_FELDER:
            ohne = {f: w for f, w in self.ANGABEN.items() if f != feld}
            for angaben in (ohne, {**ohne, feld: ""}, {**ohne, feld: " \t\n "}):
                with self.subTest(feld=feld, wert=angaben.get(feld)), self.launchd(Launchd(True, [111])) as d:
                    antwort = self.nein(self.notfall(commit, angaben), "notfallpatch_angabe_fehlt")
                    self.assertEqual(antwort["daten"]["fehlt"], [feld])
                    self.ohne_wirkung(d)

    def test_negativ_notfallpatch_nicht_vorgemerkt(self):
        commit = self.produkt_commit()
        aus = io.StringIO()
        with self.launchd(Launchd(True, [111])) as d, self.als(None):
            self.nein(einspielen.vormerken(commit, "gruender", self.ANGABEN), "notfallpatch_nicht_vormerkbar")
            with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main([*self.cli_notfall(commit), "--vormerken"]), 1)
            self.ohne_wirkung(d)
        self.assertTrue(aus.getvalue().startswith("REFUSED notfallpatch_nicht_vormerkbar"), aus.getvalue())
        self.assertIsNone(einspielen.vormerkung_lesen())

    def test_negativ_notfallpatch_wo_keiner_noetig_ist(self):
        patch = self.patch()
        with self.launchd(Launchd(True, [111])) as d:
            self.nein(self.notfall(patch), "notfallpatch_nicht_noetig")
            self.ohne_wirkung(d)

    def test_notfallpatch_nachweis_auch_bei_gescheitertem_pruefen(self):
        commit = self.produkt_commit()
        rot = {"ok": False, "ergebnisse": {"linter": False}, "grund": "REFUSED pruefung_fehlgeschlagen"}
        with self.launchd(Launchd(True, [111]), rot):
            self.nein(self.notfall(commit), "pruefung_fehlgeschlagen")
        self.assertEqual((self.kopf(), [e["daten"]["commit"] for e in self.nachweise()]), (commit, [commit]))

    def test_notfallpatch_nachweis_auch_bei_abbruch_nach_dem_auschecken(self):
        commit = self.produkt_commit()
        echt = einspielen.sicherung.update

        def abbruch(*argumente):
            echt(*argumente)
            raise KeyboardInterrupt
        with self.launchd(Launchd(True, [111])), mock.patch.object(einspielen.sicherung, "update", abbruch), self.assertRaises(KeyboardInterrupt):
            self.notfall(commit)
        self.assertEqual([e["daten"]["commit"] for e in self.nachweise()], [commit])

    def notfall_eingespielt(self):
        commit = self.produkt_commit()
        with self.launchd(Launchd(True, [111])):
            self.ok(self.notfall(commit))
        return commit

    def erwartete_angaben(self, text, commit):
        zeile = next(z for z in text.splitlines() if f"Notfallpatch {commit}" in z)
        self.assertIn(self.nachweise()[0]["ts"], zeile)
        for feld, wert in self.ANGABEN.items():
            self.assertIn(f"{feld.capitalize()}: {wert}", zeile)

    def test_lage_zeigt_notfallpatch(self):
        commit = self.notfall_eingespielt()
        self.gelingt(self.start, {"vermerk": self.VERMERK, "art": "rueckweg"})  # bleibt sichtbar, auch nach dem Rückweg
        aus = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(aus):
            self.assertEqual(cli.main(["lage"]), 0)
        self.erwartete_angaben(aus.getvalue(), commit)

    def test_tagesblatt_zeigt_notfallpatch(self):
        commit = self.notfall_eingespielt()
        tag = self.nachweise()[0]["ts"][:10]
        with kern.lesen() as db:
            self.erwartete_angaben(tagesblatt.blatt(db, tag, 0, nachgeholt_bis=tag), commit)
            self.assertNotIn("Notfallpatch", tagesblatt.blatt(db, "2000-01-01", 0, nachgeholt_bis=tag))

    def test_rueckweg_auf_eingespielten_stand_bleibt_frei(self):
        """Auch ein als Notfallpatch eingespielter Stand mit Produktinhalt: zurück und wieder hin ohne Zustimmung und ohne Angaben."""
        commit = self.notfall_eingespielt()
        rueckweg = {"vermerk": self.VERMERK, "art": "rueckweg"}
        self.gelingt(self.start, rueckweg)
        self.gelingt(commit, rueckweg)
        self.assertEqual(len(self.nachweise()), 1)


class ModellVorUpdate(EinspielenTest):
    """S-492 (N-8 Teil einspielen, A-k27): `einspielen` prüft das Modell des neuen Commits mit dem Linter desselben Commits, vor dem Anhalten und vor `update`."""

    def setUp(self):
        super().setUp()
        self.start = self.kopf()

    def stand(self, **dateien):
        """Ein neuer Commit über dem Start, {Pfad: Inhalt oder None (löschen)}; das Gerüst steht danach wieder auf dem Start."""
        geruest = self.home / "geruest"
        umgebung = {**os.environ, **GIT_UMGEBUNG}
        for pfad, inhalt in dateien.items():
            ziel = geruest / pfad
            if inhalt is None:
                ziel.unlink()
                continue
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_text(inhalt, encoding="utf-8")
        return self.committen(umgebung)

    def committen(self, umgebung=None):
        geruest, umgebung = self.home / "geruest", umgebung or {**os.environ, **GIT_UMGEBUNG}
        for befehl in (("add", "-A"), ("commit", "-q", "-m", "Stand")):
            subprocess.run(["git", *befehl], cwd=geruest, check=True, env=umgebung)
        commit = self.kopf()
        subprocess.run(["git", "checkout", "-q", "--detach", self.start], cwd=geruest, check=True, env=umgebung)
        return commit

    def verweigert_vor_update(self, commit, grund):
        """Verweigert, `update` nie gerufen, nichts angehalten, kein Merker, das Gerüst auf dem alten Stand."""
        with self.launchd(Launchd(True, [111])) as d, mock.patch.object(einspielen.sicherung, "update") as update, \
                contextlib.redirect_stderr(io.StringIO()) as fehler:
            antwort = self.nein(self.einspielen(commit), grund)
        update.assert_not_called()
        self.assertEqual((d.arten(), d.geladen, d.pids, self.kopf()), ([], True, [111], self.start))
        self.assertIsNone(self.letzter("sicherung.update"))
        self.assertFalse(einspielen.merker_steht())
        self.assertFalse(kern.stop_aktiv())
        self.assertEqual(antwort["daten"]["commit"], commit)
        self.assertNotIn("Text aus dem neuen Stand", json.dumps(antwort["daten"]), "Texte des Linters nur auf stderr")
        return antwort["daten"], fehler.getvalue()

    def test_gueltiges_modell_geht_an_update(self):
        commit = self.stand(**{"model/organisation.yaml": "version: 0.0.2\n"})
        with self.launchd(Launchd(True, [111])) as d:
            daten = self.ok(self.einspielen(commit))
        self.assertEqual((daten["neu"], self.kopf(), d.arten()), (commit, commit, ["bootout", "bootstrap"]))

    def test_modell_wird_vor_dem_anhalten_und_vor_update_geprueft(self):
        reihe, dienst = [], Launchd(True, [111])
        echt_update, echt_launchctl, echt_modell = einspielen.sicherung.update, dienst.launchctl, einspielen.modell_pruefen

        def launchctl(*argumente):
            if argumente[0] == "bootout":
                reihe.append("bootout")
            return echt_launchctl(*argumente)
        dienst.launchctl = launchctl
        with self.launchd(dienst), mock.patch.object(einspielen, "modell_pruefen", side_effect=lambda c: (reihe.append(("modell", c)), echt_modell(c))[1]), \
                mock.patch.object(einspielen.sicherung, "update", side_effect=lambda c, m: (reihe.append(("update", c)), echt_update(c, m))[1]):
            self.ok(self.einspielen(self.gut))
        self.assertEqual(reihe, [("modell", self.gut), "bootout", ("update", self.gut)])

    def test_negativ_ungueltiges_modell_wird_vor_update_verweigert(self):
        commit = self.stand(**{"model/organisation.yaml": "ungueltig\n"})
        daten, fehler = self.verweigert_vor_update(commit, "modell_ungueltig")
        self.assertEqual((daten["befunde"], daten["exit_code"]), ({"LR7": 1}, 1))
        self.assertIn("LR7: Text aus dem neuen Stand", fehler)

    def test_negativ_kein_anderes_modul_des_stands_laeuft(self):
        """Neben dem Linter liegen Module, die beim Import eine Spur hinterließen: Der Linter lädt keins davon."""
        spur = self.home / "spur.txt"
        boese = f"open({str(spur)!r}, 'w').close()\nprint('Befunde: 0')\n"
        commit = self.stand(**{"model/organisation.yaml": "ungueltig\n", einspielen.MODELL_LINTER: "import json\n" + LINTER_KLEIN,
                               "os.py": boese, "json.py": boese, "operator/uebergabe/linter/json.py": boese, "sitecustomize.py": boese})
        self.verweigert_vor_update(commit, "modell_ungueltig")
        self.assertFalse(spur.exists())

    def test_negativ_linter_im_arbeitsbaum_zaehlt_nicht(self):
        """Der Stand ist der Commit, nicht eine geänderte Datei im Arbeitsbaum."""
        commit = self.stand(**{"model/organisation.yaml": "ungueltig\n"})
        (self.home / "geruest" / einspielen.MODELL_LINTER).write_text("print('Befunde: 0')\n", encoding="utf-8")
        self.verweigert_vor_update(commit, "modell_ungueltig")

    def test_negativ_attribute_verstecken_nichts(self):
        commit = self.stand(**{"model/organisation.yaml": "ungueltig\n", ".gitattributes": "model/** export-ignore\n"})
        self.verweigert_vor_update(commit, "modell_ungueltig")

    def test_negativ_ohne_gruene_letzte_zeile(self):
        """Exit 0 allein reicht nicht, `Befunde: 0` allein auch nicht, ein Absturz erst recht nicht."""
        for inhalt in ("", "print('Befunde: 0')\nprint('Befunde: 3')\n", "print('Befunde: 0')\nraise SystemExit(1)\n", "raise RuntimeError('Probe')\n"):
            with self.subTest(inhalt=inhalt):
                self.verweigert_vor_update(self.stand(**{einspielen.MODELL_LINTER: inhalt}), "modell_ungueltig")

    def test_negativ_linter_fehlt_im_neuen_stand(self):
        daten, _ = self.verweigert_vor_update(self.stand(**{einspielen.MODELL_LINTER: None}), "modell_nicht_pruefbar")
        self.assertEqual(daten["ursache"], "linter_fehlt")

    def verlangt(self, wort):
        """Ein Linter, der nur ein Modell mit diesem Wort annimmt."""
        return (f"import sys\nif {wort!r} not in open(sys.argv[1] + '/model/organisation.yaml', encoding='utf-8').read():\n"
                "    print('LR30: Probe')\n    print('Befunde: 1')\n    sys.exit(1)\nprint('Befunde: 0')\n")

    def test_stand_der_linter_und_modell_zusammen_aendert(self):
        """Ein Release mit neuen Regeln und passendem Modell geht, obwohl der laufende Linter es ablehnte; danach der Rückweg auf den Stand mit den alten
        Regeln, obwohl der neue Linter ihn ablehnt."""
        alt = self.stand(**{"model/organisation.yaml": "regel: alt\n", einspielen.MODELL_LINTER: self.verlangt("regel: alt")})
        neu = self.stand(**{"model/organisation.yaml": "regel: neu\n", einspielen.MODELL_LINTER: self.verlangt("regel: neu")})
        for commit, art in ((alt, "patch"), (neu, "patch"), (alt, "rueckweg")):
            with self.subTest(commit=commit, art=art), self.launchd(Launchd(True, [111])):
                daten = self.ok(self.einspielen(commit))
                self.assertEqual((self.kopf(), daten["zustimmung"]["art"]), (commit, art))

    def test_negativ_altes_modell_mit_neuem_linter(self):
        """Verlangt der Linter des Stands etwas, das sein Modell nicht hat, wird verweigert, auch wenn der laufende Linter es annähme."""
        self.verweigert_vor_update(self.stand(**{"model/organisation.yaml": "regel: alt\n", einspielen.MODELL_LINTER: self.verlangt("regel: neu")}),
                                   "modell_ungueltig")

    def test_rueckweg_aus_einem_stand_ohne_brauchbaren_linter(self):
        """Das Gerüst steht auf einem Stand, dessen Linter fehlt oder bricht, und `pruefen` war rot: Der Weg zurück (ERSATZ_PRUEFUNG) geht, der Takt startet."""
        for inhalt in (None, "raise RuntimeError('Probe')\n"):
            with self.subTest(linter=inhalt):
                dienst, kaputt = Launchd(True, [111]), self.stand(**{einspielen.MODELL_LINTER: inhalt})
                rot = {"ok": False, "ergebnisse": {"linter": False}, "grund": "REFUSED pruefung_fehlgeschlagen"}
                with self.launchd(dienst, rot), mock.patch.object(einspielen, "modell_pruefen"):  # so kam der Stand ins Gerüst
                    self.nein(self.einspielen(kaputt), "pruefung_fehlgeschlagen")
                self.assertEqual((self.kopf(), dienst.geladen), (kaputt, False))
                with self.launchd(dienst):
                    daten = self.ok(self.einspielen(self.start))
                self.assertEqual((self.kopf(), dienst.geladen, daten["zustimmung"]["art"]), (self.start, True, "rueckweg"))

    def test_negativ_verweis_im_neuen_stand(self):
        (self.home / "geruest" / "verweis.yaml").symlink_to("README.md")
        daten, _ = self.verweigert_vor_update(self.committen(), "modell_nicht_pruefbar")
        self.assertEqual(daten["ursache"], "stand_eintrag")

    def test_negativ_zeitlimit_und_dateifehler(self):
        for fehler, ursache in ((subprocess.TimeoutExpired("git", 1), "zeitlimit"), (OSError("Probe"), "dateifehler")):
            with self.subTest(ursache=ursache), mock.patch.object(einspielen, "_baum_schreiben", side_effect=fehler):
                daten, _ = self.verweigert_vor_update(self.gut, "modell_nicht_pruefbar")
                self.assertEqual(daten["ursache"], ursache)

    def test_negativ_auch_rueckweg_und_notfallpatch(self):
        """Weder der Rückweg auf einen eingespielten Stand noch der Notfallpatch umgeht die Prüfung: Rot nach dem Linter des Stands selbst bleibt verweigert."""
        commit = self.stand(**{"model/organisation.yaml": "ungueltig\n"})
        angaben = {f: "x" for f in einspielen.NOTFALL_FELDER}
        for ersatz, notfall in (({"_schon_eingespielt": {"return_value": {commit}}}, None), ({"_aus_dem_produkt": {"return_value": True}}, angaben)):
            with self.subTest(notfall=bool(notfall)), contextlib.ExitStack() as stapel:
                for name, werte in ersatz.items():
                    stapel.enter_context(mock.patch.object(einspielen, name, **werte))
                update = stapel.enter_context(mock.patch.object(einspielen.sicherung, "update"))
                stapel.enter_context(contextlib.redirect_stderr(io.StringIO()))
                d = stapel.enter_context(self.launchd(Launchd(True, [111])))
                stapel.enter_context(self.als(None))
                self.nein(einspielen.einspielen(commit, "gruender", notfall), "modell_ungueltig")
                update.assert_not_called()
                self.assertEqual(d.arten(), [])
        self.assertIsNone(self.letzter("einspielen.notfallpatch"))

    def test_negativ_vorgemerkt_faellt_die_vormerkung(self):
        commit = self.stand(**{"model/organisation.yaml": "ungueltig\n"})
        with self.launchd(Launchd(True, [111])) as d, self.als(None), contextlib.redirect_stderr(io.StringIO()), \
                mock.patch.object(einspielen, "pause", side_effect=AssertionError("wartet nicht")):
            self.nein(einspielen.vormerken(commit), "modell_ungueltig")
        self.assertIsNone(einspielen.vormerkung_lesen())
        self.assertEqual((d.arten(), self.kopf()), ([], self.start))

    def test_kopie_ist_der_commit_byte_fuer_byte(self):
        roh = b"a\r\n$Id$\xff\x00$Format:%H$\n"
        (self.home / "geruest" / "roh.bin").write_bytes(roh)
        commit = self.stand(**{".gitattributes": "roh.bin ident export-subst\n", "leer.txt": "", "a b/ü.txt": "x"})
        ziel = self.home / "kopie"
        ziel.mkdir()
        self.assertEqual(einspielen._baum_schreiben(commit, ziel), "")
        self.assertEqual((ziel / "roh.bin").read_bytes(), roh)
        self.assertEqual((ziel / "leer.txt").read_bytes(), b"")
        self.assertEqual((ziel / "a b" / "ü.txt").read_text(encoding="utf-8"), "x")

    def test_echter_linter_am_echten_modell(self):
        """Der echte Linter des Produkts, auf beiden Seiten derselbe: das Modell des Produkts geht, mit einem fehlenden Pflichtfeld wird vor `update` verweigert."""
        wurzel = PLATTFORMEN_ORDNER.parent
        geruest = self.home / "geruest"
        for ordner in sorted(p.name for p in wurzel.iterdir() if p.is_dir() and not p.name.startswith(".")):
            shutil.copytree(wurzel / ordner, geruest / ordner, dirs_exist_ok=True, symlinks=True,
                            ignore=shutil.ignore_patterns("__pycache__", ".*", "produkte", "werkstatt", "laufzeit"))
        self.start = self.stand(**{"CHANGELOG.md": "Stand des Produkts\n"})
        subprocess.run(["git", "checkout", "-q", "--detach", self.start], cwd=geruest, check=True)
        einspielen.modell_pruefen(self.start)
        organisation = (geruest / "model" / "organisation.yaml").read_text(encoding="utf-8")
        ohne = "\n".join(z for z in organisation.splitlines() if not z.startswith("version:")) + "\n"
        self.assertNotEqual(ohne, organisation)
        daten, _ = self.verweigert_vor_update(self.stand(**{"model/organisation.yaml": ohne}), "modell_ungueltig")
        self.assertIn("LR18", daten["befunde"])


class Vormerken(EinspielenTest):
    """S-628: `einspielen --vormerken`. `einspielen.pause` ist die Naht: Was dort läuft, geschieht, während der Befehl wartet."""

    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="pruefzelle")
        self.budget(einheit="Q")

    def vormerken(self, dienst, *schritte, pruefung=None):
        """Je Warterunde ein Schritt; gehen sie aus, schlägt der Test fehl, statt ewig zu warten."""
        offen = list(schritte)

        def pause(_):
            self.assertTrue(offen, "der Befehl wartet länger als erwartet")
            offen.pop(0)()
        with self.launchd(dienst, pruefung), mock.patch.object(einspielen, "pause", pause), contextlib.redirect_stderr(io.StringIO()), self.als(None):
            antwort = einspielen.vormerken(self.gut)
        self.assertEqual(offen, [], "jeder Schritt lief, während der Befehl wartete")
        return antwort

    def an_gruender(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM nachrichten WHERE an = 'gruender' AND vorgang = ?", (einspielen.VORMERKUNG_GRUND,)))

    def setzen(self):
        with self.als(None):
            return einspielen._vormerkung_setzen(self.gut, "gruender", "mensch:gruender")

    def spaeter(self):
        jetzt = kern.jetzt() + timedelta(minutes=einspielen.VORMERKUNG_MIN + 1)
        patcher = mock.patch.object(kern, "jetzt", return_value=jetzt)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_blockiert_neue_laeufe_laufende_enden_dann_wird_automatisch_eingespielt(self):
        story = self.story_bereit()
        laufend = einspielen.arbeit_beginnen("prueflauf", "S-laeuft")  # eine Arbeit des Takts, die schon läuft
        dienst = Launchd(True, [111])

        def takt_startet_nichts():
            daten = self.ok(takt.einmal())
            self.assertEqual(daten["gestartet"], [])
            self.assertIn((story, einspielen.VORMERKUNG_GRUND), [(u["gegenstand"], u["grund"]) for u in daten["uebersprungen"]])
            self.assertEqual(self.claude.aufrufe(), [])
            self.assertEqual(dienst.arten(), [], "solange etwas läuft: nichts angehalten, nichts eingespielt")
            self.assertTrue(laufend.is_file(), "die laufende Arbeit bleibt")
        laeufe = mock.patch.object(launcher, "aktive_laeufe", return_value=[{"run": "L-7"}])

        def lauf_beginnt():
            einspielen.arbeit_beenden(laufend)
            laeufe.start()
        aufraeumen = mock.patch.object(launcher, "aufraeumen")
        aufraeumen.start()
        self.addCleanup(aufraeumen.stop)
        daten = self.ok(self.vormerken(dienst, takt_startet_nichts, lauf_beginnt, lambda: self.assertEqual(dienst.arten(), []), laeufe.stop))
        self.assertEqual((daten["neu"], daten["takt"]["pid"], daten["vormerkung"]["ref"]), (self.gut, 4242, self.gut))
        self.assertEqual((dienst.arten(), self.kopf()), (["bootout", "bootstrap"], self.gut))
        self.assertIsNone(einspielen.vormerkung_lesen(), "danach fällt die Vormerkung")
        self.assertEqual(self.letzter("einspielen.einspielen")["agent"], "mensch:gruender")
        eintrag = self.letzter("einspielen.vormerkung_gefallen")
        self.assertEqual((eintrag["ergebnis"], eintrag["daten"]["grund"]), ("DECIDED", "eingespielt"))
        self.assertEqual(self.an_gruender(), [])
        self.assertIn(("umsetzung", story), [(g["art"], g["gegenstand"]) for g in self.ok(takt.einmal())["gestartet"]], "danach macht der Takt weiter")

    def test_nachweis_und_info_ohne_text_an_stab_und_t_po(self):
        """RS-05: Der ganze Test läuft im Ersatz für launchd, in beiden Zuständen des Takts (Dienst geladen und nicht geladen). Das Ergebnis hängt so
        nicht davon ab, ob auf dem Rechner ein Takt geladen ist oder launchctl überhaupt gibt (Linux)."""
        for geladen in (True, False):
            einspielen._vormerkung_datei().unlink(missing_ok=True)  # jeder Zustand beginnt ohne Vormerkung
            with self.subTest(geladen=geladen), self.launchd(Launchd(geladen, [111] if geladen else [])) as d:
                eintrag = self.setzen()
                nachweis = self.letzter("einspielen.vormerken")
                self.assertEqual({k: nachweis["daten"][k] for k in ("ref", "seit", "ablauf")}, {k: eintrag[k] for k in ("ref", "seit", "ablauf")})
                self.assertEqual((kern.zeit_lesen(eintrag["ablauf"]) - kern.zeit_lesen(eintrag["seit"])).total_seconds() // 60, 120)
                with kern.lesen() as db:
                    zeilen = kern.zeilen(db.execute("SELECT * FROM nachrichten WHERE vorgang = ?", (einspielen.VORMERKUNG_GRUND,)))
                self.assertTrue({"stabs-agent", "a1-po"} <= {z["an"] for z in zeilen})
                self.assertEqual({(z["code"], z["decke"], z["inhalt"] or "") for z in zeilen}, {("info.system.notice", "ask", "")})
                with self.als(None):
                    self.nein(einspielen.vormerken(self.gut), einspielen.VORMERKUNG_GRUND)
                self.assertEqual(einspielen.vormerkung_lesen()["kennung"], eintrag["kennung"], "die erste bleibt")
                self.assertIn(("print", f"gui/{os.getuid()}/{einspielen.TAKT_DIENST}"), d.aufrufe, "vormerken fragt den Ersatz, nicht launchctl")
                self.assertEqual((d.arten(), d.geladen, d.pids), ([], geladen, [111] if geladen else []), "nichts angehalten, nichts gestartet")

    def test_rs05_vormerken_ruft_weder_launchctl_noch_ps(self):
        """RS-05 k2: Ein Wächter lässt jeden Aufruf von launchctl oder ps über subprocess scheitern. Erst die Probe, dass er greift, dann der
        Vormerken-Test unter ihm: Er bleibt grün, und kein solcher Aufruf wurde versucht."""
        versucht = []
        echt = subprocess.Popen

        class Waechter(echt):
            def __init__(self, args, *weitere, **benannt):
                teile = shlex.split(args) if isinstance(args, str) else [os.fspath(a) for a in args] if isinstance(args, (list, tuple)) else [os.fspath(args)]
                programm = os.path.basename(teile[0]) if teile else ""
                if programm in ("launchctl", "ps"):
                    versucht.append(programm)
                    raise AssertionError(f"RS-05: {programm} über subprocess aufgerufen")
                super().__init__(args, *weitere, **benannt)
        with mock.patch.object(subprocess, "Popen", Waechter):
            with self.assertRaises(AssertionError):
                einspielen.dienst_geladen()
            with self.assertRaises(AssertionError):
                einspielen.prozesse()
            self.assertEqual(versucht, ["launchctl", "ps"], "der Wächter greift bei launchctl und ps")
            versucht.clear()
            self.test_nachweis_und_info_ohne_text_an_stab_und_t_po()
        self.assertEqual(versucht, [], "vormerken ruft weder launchctl noch ps")

    def test_keine_arbeit_beginnt_auch_ohne_modell(self):
        """Auch ein Durchgang, der schon lief, als vorgemerkt wurde, beginnt nichts mehr: keine Prüf-, Mess- und Zustimmungsläufe, keine Sitzungen."""
        self.setzen()
        with mock.patch.object(takt, "_ausfuehren_arbeit", side_effect=AssertionError("gestartet")):
            for art in (*takt.OHNE_MODELL, "umsetzung"):
                with self.subTest(art=art):
                    ergebnis = takt._starten({"art": art, "agent": "", "gegenstand": f"{art}:1"})
                    self.assertEqual((ergebnis["status"], ergebnis["grund"], ergebnis["is_error"]), ("REFUSED", einspielen.VORMERKUNG_GRUND, None))
        self.assertEqual(einspielen.laufende_arbeit(), [])

    def test_ablauf_loescht_die_vormerkung(self):
        story = self.story_bereit()
        einspielen.arbeit_beginnen("messlauf", "ML-1")
        dienst = Launchd(True, [111])
        antwort = self.nein(self.vormerken(dienst, self.spaeter), "vormerkung_abgelaufen")
        self.assertEqual(antwort["daten"]["vormerkung"]["ref"], self.gut)
        self.assertEqual((dienst.arten(), dienst.geladen), ([], True), "nichts eingespielt, der Takt läuft weiter")
        self.assertIsNone(einspielen.vormerkung_lesen())
        self.assertEqual(len(self.an_gruender()), 1)
        self.assertEqual(self.letzter("einspielen.vormerkung_gefallen")["daten"]["grund"], "abgelaufen")
        self.assertIn(story, [g["gegenstand"] for g in self.ok(takt.einmal())["gestartet"]])

    def test_geloeschte_vormerkung_wird_beim_beginn_nicht_neu_geschrieben(self):
        eintrag = self.setzen()
        self.assertTrue(einspielen._einspielen_beginnt(eintrag))
        spaet = kern.jetzt() + timedelta(minutes=einspielen.VORMERKUNG_MIN + 1)
        with mock.patch.object(kern, "jetzt", return_value=spaet):
            self.assertIsNotNone(einspielen.vormerkung_pflegen(), "läuft das Einspielen, läuft sie nicht ab")
            self.assertFalse(einspielen._einspielen_beginnt(eintrag))
        einspielen._vormerkung_datei().unlink()
        self.assertFalse(einspielen._einspielen_beginnt(eintrag))
        self.assertIsNone(einspielen.vormerkung_lesen())

    def test_takt_loescht_abgelaufene_und_verwaiste(self):
        for grund in ("abgelaufen", "verwaist"):
            with self.subTest(grund=grund):
                vorher = len(self.an_gruender())
                eintrag = self.setzen()
                if grund == "verwaist":  # der wartende Prozess lebt nicht mehr
                    kern.json_schreiben(einspielen._vormerkung_datei(), {**eintrag, "start": "weg", "start_genau": "weg"})
                    self.ok(takt.einmal())
                else:
                    spaet = kern.jetzt() + timedelta(minutes=einspielen.VORMERKUNG_MIN + 1)
                    with mock.patch.object(kern, "jetzt", return_value=spaet):
                        self.ok(takt.einmal())
                        self.ok(takt.einmal())
                self.assertIsNone(einspielen.vormerkung_lesen())
                self.assertEqual(len(self.an_gruender()), vorher + 1, "genau eine Meldung")
                eintrag = self.letzter("einspielen.vormerkung_gefallen")
                self.assertEqual((eintrag["agent"], eintrag["daten"]["grund"]), ("takt", grund))

    def test_strg_c_und_signale_loeschen_die_vormerkung(self):
        einspielen.arbeit_beginnen("sitzung", "T-1")

        def abbruch():
            raise KeyboardInterrupt
        dienst = Launchd(True, [111])
        with self.assertRaises(KeyboardInterrupt):
            self.vormerken(dienst, abbruch)
        self.assertIsNone(einspielen.vormerkung_lesen())
        self.assertEqual((dienst.arten(), self.an_gruender()), ([], []))
        self.assertEqual(self.letzter("einspielen.vormerkung_gefallen")["daten"]["grund"], "abbruch")
        vorher = signal.getsignal(signal.SIGTERM)
        with einspielen.abbruch_signale(cli._sigterm), self.assertRaises(KeyboardInterrupt):
            signal.raise_signal(signal.SIGTERM)
        self.assertEqual(signal.getsignal(signal.SIGTERM), vorher)

    def test_negativ_agent_darf_nicht_vormerken(self):
        dienst = Launchd(True, [111])
        with self.launchd(dienst):
            for agent in ("stabs-agent", "a1-po", "unternehmensarchitekt"):
                with self.subTest(agent=agent), self.als(agent):
                    self.nein(einspielen.vormerken(self.gut), "nur_mensch_im_eigenen_terminal")
                    self.nein(einspielen.vormerken(self.gut, "sparring"), "nur_mensch_im_eigenen_terminal")
        self.assertIsNone(einspielen.vormerkung_lesen())
        self.assertEqual({e["ergebnis"] for e in self.kette() if e["art"] == "einspielen.vormerken"}, {"REFUSED"})
        self.assertEqual(dienst.aufrufe, [])

    def test_ungueltige_ref_setzt_nichts(self):
        with self.launchd(Launchd(True, [111])), self.als(None):
            self.nein(einspielen.vormerken("--detach"), "ref_ungueltig")
        self.assertIsNone(einspielen.vormerkung_lesen())

    def test_negativ_pruefen_rot_startet_den_takt_nicht(self):
        dienst = Launchd(True, [111])
        rot = {"ok": False, "ergebnisse": {"linter": False}, "grund": "REFUSED pruefung_fehlgeschlagen"}
        laufend = einspielen.arbeit_beginnen("prueflauf", "S-1")
        antwort = self.nein(self.vormerken(dienst, lambda: einspielen.arbeit_beenden(laufend), pruefung=rot), "pruefung_fehlgeschlagen")
        self.assertEqual((dienst.arten(), dienst.geladen, dienst.pids), (["bootout"], False, []))
        self.assertEqual(antwort["daten"]["pruefen"]["ergebnisse"], {"linter": False})
        self.assertIsNone(einspielen.vormerkung_lesen())
        self.assertTrue(einspielen.merker_steht())
        self.assertEqual(len(self.an_gruender()), 1)

    def test_cli_vormerken_spielt_sofort_ein_wenn_frei(self):
        aus = io.StringIO()
        with self.launchd(Launchd(True, [111])), self.als(None), contextlib.redirect_stdout(aus), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["einspielen", "--ref", self.gut, "--vormerken"]), 0)
        kopf, daten = aus.getvalue().split("\n", 1)
        self.assertEqual((kopf, json.loads(daten)["neu"]), ("DECIDED", self.gut))
        self.assertIsNone(einspielen.vormerkung_lesen())


class Architekt(EinspielenTest, WegTest):
    """Rechte wie update: aus der Session des Architekten nur mit `--als architekt` und Grundlage; dann unter dem Architekten für mensch:gruender."""

    def test_negativ_notfallpatch_nicht_als_architekt_stab_sitzung_lauf_oder_sparring(self):
        angaben = {f: "x" for f in einspielen.NOTFALL_FELDER}
        befehl = ["einspielen", "--ref", self.gut, "--mensch", "gruender", "--notfallpatch", *(t for f in angaben for t in (f"--{f}", "x"))]
        with self.launchd(Launchd(True, [111])) as d:
            with self.architekt_sitzung():
                self.verweigert(self.firma(*befehl), "nur_mensch_im_eigenen_terminal")
                self.verweigert(self.firma(*befehl, *self.chat("Spiel den Notfallpatch ein.")), "nur_gruender_terminal")
                self.verweigert(self.firma(*befehl, *self.da()), "nur_gruender_terminal")
            with self.als("stabs-agent"):
                self.nein(einspielen.einspielen(self.gut, "gruender", angaben), "nur_mensch_im_eigenen_terminal")
            with self.als(None):
                self.assertEqual(self.nein(einspielen.einspielen(self.gut, "sparring", angaben), "nur_gruender_terminal")["daten"]["weg"], "nur_gruender")
            # Die Bindung selbst, auch wenn ein Weg das Tor `mensch_pruefen` passiert: Architektenweg, Stab-Sitzung, Lauf, Agent.
            with self.als(None), mock.patch.object(kern, "architekt_auftrag", return_value={"art": "dauerauftrag", "id": "DA-1"}):
                self.assertEqual(self.nein(einspielen.einspielen(self.gut, "gruender", angaben), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
            for variable, weg in (("COASE_SITZUNG", "sitzung"), ("COASE_RUN", "kein_terminal"), ("COASE_AGENT", "agent")):
                with self.subTest(variable=variable), self.als(None), mock.patch.dict(os.environ, {variable: "x-1"}), \
                        mock.patch.object(kern, "mensch_pruefen", return_value="mensch:gruender"):
                    antwort = self.nein(einspielen.einspielen(self.gut, "gruender", angaben), "nur_gruender_terminal")
                    self.assertEqual(antwort["daten"]["weg"], weg)
            self.assertEqual(d.arten(), [])
        self.assertFalse([e for e in self.kette() if e["art"] == "einspielen.notfallpatch"])

    def test_auf_gruenders_wort(self):
        with self.architekt_sitzung(), self.launchd(Launchd(True, [111])) as d:
            self.verweigert(self.firma("einspielen", "--ref", self.gut), "nur_mensch_im_eigenen_terminal")
            # S-382 (D-130): einspielen ist Zeile E16-09, nur Terminal; der Architektenweg ist gesperrt, auch mit Wort im Chat.
            self.verweigert(self.firma("einspielen", "--ref", self.gut, "--als", "architekt"), "nur_gruender_terminal")
            self.verweigert(self.firma("einspielen", "--ref", self.gut, "--vormerken"), "nur_mensch_im_eigenen_terminal")
            self.verweigert(self.firma("einspielen", "--ref", self.gut, "--vormerken", "--als", "architekt"), "nur_gruender_terminal")
            self.verweigert(self.firma("einspielen", "--ref", self.gut, *self.chat("Spiel den neuen Stand ein.")), "nur_gruender_terminal")
            self.assertEqual(d.arten(), [], "eine Weigerung des Wegs ruft kein launchctl")
        eintraege = [e for e in self.kette() if e["art"] == "einspielen.einspielen"]
        self.assertTrue(all(e["ergebnis"] == "REFUSED" for e in eintraege), "nichts eingespielt, nur Weigerungen in der Kette")


class Naht(EinspielenTest):
    """U10a (Umzug WSL): Das Einspielen spricht den Takt-Dienst nur über die Naht `einspielen.dienst()` an. Unter macOS die Umsetzung mit launchctl, mit
    gleichen Aufrufen in gleicher Reihenfolge; unter linux und wsl verweigert die erste Abfrage `dienst_nicht_unterstuetzt`, vor jeder Wirkung und ohne
    launchctl oder ps. Die Betriebsart kommt aus dem Patch in `EinspielenTest.setUp` (macos) oder aus einem Patch im Test."""

    @contextlib.contextmanager
    def waechter(self):
        """Wie der Wächter in `Vormerken.test_rs05_vormerken_ruft_weder_launchctl_noch_ps` (kopiert): Jeder Aufruf von launchctl oder ps über subprocess
        landet in `versucht` und wirft AssertionError; alles andere (git) läuft echt. Liefert `versucht`."""
        versucht = []
        echt = subprocess.Popen

        class Waechter(echt):
            def __init__(self, args, *weitere, **benannt):
                teile = shlex.split(args) if isinstance(args, str) else [os.fspath(a) for a in args] if isinstance(args, (list, tuple)) else [os.fspath(args)]
                programm = os.path.basename(teile[0]) if teile else ""
                if programm in ("launchctl", "ps"):
                    versucht.append(programm)
                    raise AssertionError(f"U10a: {programm} über subprocess aufgerufen")
                super().__init__(args, *weitere, **benannt)
        with mock.patch.object(subprocess, "Popen", Waechter):
            yield versucht

    def db_sicherungen(self):
        ordner = kern.laufzeit() / einspielen.DB_SICHERUNGEN
        return sorted(p.name for p in ordner.iterdir()) if ordner.is_dir() else []

    def test_u10a_naht_waehlt_launchctl_unter_macos(self):
        self.assertIsInstance(einspielen.dienst(), einspielen.DienstLaunchd)
        self.assertIs(einspielen.DIENSTE["macos"], einspielen.DienstLaunchd)
        self.assertIs(einspielen.DIENSTE["linux"], einspielen.DienstSystemd)  # U11a: linux und wsl haben die Umsetzung über systemctl --user
        self.assertIs(einspielen.DIENSTE["wsl"], einspielen.DienstSystemd)
        alt = self.kopf()
        neu = self.erzeugen("import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text('neuer')\n")
        subprocess.run(["git", "checkout", "-q", alt], cwd=self.home / "geruest", check=True)
        with self.launchd(Launchd(True, [111])) as d:
            self.ok(self.einspielen(neu))
        dienst = f"gui/{os.getuid()}/{einspielen.TAKT_DIENST}"
        self.assertEqual(d.aufrufe, [("print", dienst), ("bootout", dienst), ("print", dienst), ("print", dienst), ("print", dienst),
                                     ("bootstrap", f"gui/{os.getuid()}", str(self.plist)), ("print", dienst)],
                         "gleiche Aufrufe in gleicher Reihenfolge wie vor der Naht, keine zusätzliche Abfrage")
        with self.launchd(Launchd(True)) as d:
            einspielen.dienst()
        self.assertEqual(d.aufrufe, [], "die Naht selbst ruft kein launchctl")

    def test_u10a_linux_und_wsl_verweigern_vor_jeder_wirkung(self):
        # U11a: linux und wsl haben jetzt eine Umsetzung. Der Test prüft weiter den Weg einer Betriebsart ohne Umsetzung, mit DIENSTE nur für macos.
        with mock.patch.dict(einspielen.DIENSTE, {"macos": einspielen.DienstLaunchd}, clear=True):
            self.linux_und_wsl_ohne_umsetzung()

    def linux_und_wsl_ohne_umsetzung(self):
        for wert in ("linux", "wsl"):
            with self.subTest(betriebsart=wert), mock.patch.object(kern, "betriebsart", return_value=wert):
                # (0) Probe: Der Wächter greift bei launchctl und ps (U11a: unter macos, dort ruft prozesse() weiter ps).
                with self.waechter() as versucht, mock.patch.object(kern, "betriebsart", return_value="macos"):
                    with self.assertRaises(AssertionError):
                        einspielen.launchctl("print", "x")
                    with self.assertRaises(AssertionError):
                        einspielen.prozesse()
                    self.assertEqual(versucht, ["launchctl", "ps"])
                    versucht.clear()
                # (a) einspielen: vor Merker, Anhalten, DB-Sicherung und Update; einmal mit dem Ersatz für launchd, einmal nur unter dem Wächter.
                for mit_ersatz in (True, False):
                    with self.subTest(einspielen_mit_ersatz=mit_ersatz):
                        kopf, sicherungen = self.kopf(), self.db_sicherungen()
                        with contextlib.ExitStack() as stapel:
                            d = stapel.enter_context(self.launchd(Launchd(True, [111]))) if mit_ersatz else None
                            versucht = stapel.enter_context(self.waechter()) if not mit_ersatz else None
                            antwort = self.nein(self.einspielen(self.gut), "dienst_nicht_unterstuetzt")
                        self.assertEqual(antwort["grund"], "dienst_nicht_unterstuetzt")
                        self.assertEqual(antwort["daten"]["betriebsart"], wert)
                        self.assertEqual(antwort["daten"]["ersatz"], einspielen.ERSATZ_DIENST)
                        if mit_ersatz:
                            self.assertEqual(d.aufrufe, [])
                        else:
                            self.assertEqual(versucht, [])
                        self.assertFalse(einspielen.merker_steht())
                        self.assertEqual(self.kopf(), kopf)
                        self.assertIsNone(self.letzter("sicherung.update"))
                        self.assertEqual(self.db_sicherungen(), sicherungen)
                # (b) vormerken: vor der Vormerkung.
                for mit_ersatz in (True, False):
                    with self.subTest(vormerken_mit_ersatz=mit_ersatz):
                        with contextlib.ExitStack() as stapel:
                            d = stapel.enter_context(self.launchd(Launchd(True, [111]))) if mit_ersatz else None
                            versucht = stapel.enter_context(self.waechter()) if not mit_ersatz else None
                            stapel.enter_context(self.als(None))
                            antwort = self.nein(einspielen.vormerken(self.gut), "dienst_nicht_unterstuetzt")
                        self.assertEqual(antwort["grund"], "dienst_nicht_unterstuetzt")
                        self.assertIsNone(einspielen.vormerkung_lesen())
                        self.assertFalse([e for e in self.kette() if e["art"] == "einspielen.vormerken" and e["ergebnis"] == "DECIDED"])
                        if mit_ersatz:
                            self.assertEqual(d.aufrufe, [])
                        else:
                            self.assertEqual(versucht, [])
                # (c) dienst_geladen selbst.
                with self.waechter() as versucht:
                    with self.assertRaises(kern.Verweigert) as fall:
                        einspielen.dienst_geladen()
                    self.assertEqual(fall.exception.grund, "dienst_nicht_unterstuetzt")
                    self.assertEqual(versucht, [])
                # (d) sicherung wiederherstellen: vor launcher.aufraeumen und vor jeder Änderung an der DB.
                with self.waechter() as versucht, self.als(None), \
                        mock.patch.object(launcher, "aufraeumen", side_effect=AssertionError("nach :687")), \
                        mock.patch.object(einspielen, "_db_zurueckspielen", side_effect=AssertionError("DB geändert")):
                    antwort = einspielen.sicherung_wiederherstellen_mensch("gruender")
                self.nein(antwort, "dienst_nicht_unterstuetzt")
                self.assertEqual(antwort["grund"], "dienst_nicht_unterstuetzt", "nicht interner_fehler")
                self.assertEqual(versucht, [])
                self.assertIsNone(self.letzter(einspielen.WIEDERHERSTELLEN_NACHWEIS))
        # (e) Gegenprobe mit macos aus setUp: Derselbe Aufbau kommt an nur_gruender_terminal und der Menschenprüfung vorbei, erst danach weigert es.
        with self.launchd(Launchd(False)), self.als(None):
            antwort = einspielen.sicherung_wiederherstellen_mensch("gruender")
        self.nein(antwort, "sicherung_fehlt")

    def test_u10a_betriebsart_unbekannt_geht_durch(self):
        with mock.patch.object(kern, "betriebsart", side_effect=kern.Verweigert("betriebsart_unbekannt", plattform="win32")):
            for aufruf in (einspielen.dienst, einspielen.dienst_geladen):
                with self.subTest(aufruf=aufruf.__name__), self.assertRaises(kern.Verweigert) as fall:
                    aufruf()
                self.assertEqual((fall.exception.grund, fall.exception.daten), ("betriebsart_unbekannt", {"plattform": "win32"}))
            with self.launchd(Launchd(True, [111])) as d:
                antwort = self.nein(self.einspielen(self.gut), "betriebsart_unbekannt")
        self.assertEqual(antwort["grund"], "betriebsart_unbekannt")
        self.assertEqual(d.aufrufe, [])
        self.assertFalse(einspielen.merker_steht())


# --- U11a (Umzug WSL): Einspielen über systemctl --user, mit dem Ersatz `Systemd` -------------------------------------------------------

SHOW_ZUSTAND = ("show", "-p", "ActiveState,SubState", "coaseai-takt.service")
SHOW_UNIT = ("show", "-p", "LoadState,FragmentPath", "coaseai-takt.service")
ACTIVATING = "ActiveState=activating\nSubState=auto-restart\n"


class EinspielenSystemd(SystemdTest):
    """U11a: Unter linux und wsl spricht das Einspielen den Takt über `systemctl --user` an (Naht `dienst` mit `DienstSystemd`). Die Fälle spiegeln
    `Ablauf`, `Abbruch`, `Weigerungen` und `Naehte`; dazu Zustand aus `show`, ohne User-Bus kein zweiter Takt, die Prüfung der Unit, `/proc` und der
    unveränderte Mac-Weg."""

    waechter = Naht.waechter

    def neuer_stand(self, inhalt="neuer"):
        alt = self.kopf()
        neu = self.erzeugen(f"import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text({inhalt!r})\n")
        subprocess.run(["git", "checkout", "-q", alt], cwd=self.home / "geruest", check=True)
        return alt, neu

    def schlechter_stand(self):
        alt = self.kopf()
        schlecht = self.erzeugen("raise SystemExit(3)\n")
        subprocess.run(["git", "checkout", "-q", alt], cwd=self.home / "geruest", check=True)
        return alt, schlecht

    def ohne_pfad(self, *teile):
        for teil in teile:
            self.assertNotIn(str(self.unit), json.dumps(teil, ensure_ascii=False, default=str), "kein Pfad der Unit")

    # --- k1: Naht und Vorlage ---

    def test_u11a_naht_waehlt_systemctl_unter_linux_und_wsl(self):
        with mock.patch.object(einspielen, "dienst", ECHTE_NAHT):
            for wert in ("linux", "wsl"):
                with self.subTest(betriebsart=wert), mock.patch.object(kern, "betriebsart", return_value=wert), self.systemd(Systemd(True)) as d:
                    umsetzung = einspielen.dienst()
                    self.assertIsInstance(umsetzung, einspielen.DienstSystemd)
                    self.assertEqual(umsetzung.art, "systemd")
                    self.assertEqual(d.aufrufe, [], "die Naht selbst ruft kein systemctl")
            self.assertIs(einspielen.DIENSTE["macos"], einspielen.DienstLaunchd)
            _, neu = self.neuer_stand()
            with mock.patch.object(kern, "betriebsart", return_value="wsl"), self.systemd(Systemd(True, [111])) as d:
                daten = self.ok(self.einspielen(neu))
        self.assertEqual(d.arten(), ["stop", "daemon-reload", "start"], "genau ein Start")
        self.assertEqual((daten["neu"], daten["takt"]), (neu, {"lief": True, "pid": 4242, "prozesse": 1}))

    def test_u11a_takt_unit_wie_vorlage(self):
        self.assertTrue(VORLAGE_UNIT.is_file())
        werte = [z.split("=", 2)[2] for z in VORLAGE_UNIT.read_text(encoding="utf-8").splitlines() if z.startswith("Environment=COASE_DIENST=")]
        self.assertEqual([w + ".service" for w in werte], [einspielen.TAKT_UNIT])
        with self.systemd(Systemd(True)) as d:
            self.assertIsNone(einspielen.unit_pruefen(), "die ausgefüllte Vorlage besteht die Prüfung")
        self.assertEqual(d.aufrufe, [SHOW_UNIT])

    # --- k2: Zustand aus show, ohne User-Bus ---

    def test_u11a_zustand_aus_show(self):
        for aktiv, unter, erwartet in (("active", "running", True), ("activating", "start", True), ("deactivating", "stop-sigterm", True),
                                       ("reloading", "reload", True), ("inactive", "dead", False), ("failed", "failed", False)):
            for umgekehrt in (False, True):
                zeilen = [f"ActiveState={aktiv}", f"SubState={unter}"][::-1 if umgekehrt else 1]
                with self.subTest(zustand=aktiv, umgekehrt=umgekehrt), self.systemd(Systemd(not erwartet, zustand="\n".join(zeilen) + "\n")) as d:
                    self.assertIs(einspielen.dienst_geladen(), erwartet)
                    self.assertEqual(d.aufrufe, [SHOW_ZUSTAND])

    def test_u11a_activating_gilt_als_laufend(self):
        _, neu = self.neuer_stand()
        with self.systemd(Systemd(True, [], zustand=ACTIVATING)) as d:
            daten = self.ok(self.einspielen(neu))
        self.assertEqual(d.arten(), ["stop", "daemon-reload", "start"])
        self.assertEqual(daten["takt"], {"lief": True, "pid": 4242, "prozesse": 1})
        with self.systemd(Systemd(True, [], zustand=ACTIVATING)) as d:
            self.assertIsNone(einspielen._starten())
        self.assertEqual(d.arten(), [], "bei activating startet _starten nicht")

    def test_u11a_show_ausgabe_unklar_ist_unerreichbar(self):
        faelle = (((1, ""), "aufruf"), ((127, ""), "aufruf"), ("ActiveState=inactive\n", "ausgabe"),
                  ("ActiveState=inactive\nActiveState=inactive\nSubState=dead\n", "ausgabe"),
                  ("ActiveState=inactive\nSubState=dead\nLoadState=loaded\n", "ausgabe"), ("ActiveState=maintenance\nSubState=dead\n", "zustand"),
                  ("ActiveState=Inactive\nSubState=dead\n", "ausgabe"), ("", "ausgabe"))
        for zustand, ursache in faelle:
            with self.subTest(zustand=zustand), self.systemd(Systemd(False, zustand=zustand)):
                with self.assertRaises(kern.Verweigert) as fall:
                    einspielen.dienst_geladen()
                self.assertEqual((fall.exception.grund, fall.exception.daten), ("dienst_unerreichbar", {"ursache": ursache, "ersatz": einspielen.ERSATZ_BUS}),
                                 "nie False bei Zweifel")

    def test_u11a_ohne_user_bus_kein_zweiter_takt(self):
        alt, neu = self.neuer_stand()
        # (a) Der Bus fehlt von Anfang an.
        with self.systemd(Systemd(True, [111], bus=False)) as d:
            antwort = self.nein(self.einspielen(neu), "dienst_unerreichbar")
        self.assertEqual((antwort["daten"]["ersatz"], antwort["daten"]["ursache"]), (einspielen.ERSATZ_BUS, "aufruf"))
        self.assertEqual((d.arten(), d.pids, self.kopf()), ([], [111], alt), "kein stop, kein Update")
        self.assertFalse(einspielen.merker_steht())
        self.assertIsNone(self.letzter("sicherung.update"))
        # (b) Der Bus fällt nach stop weg.
        d = Systemd(True, [111])
        echt = d.systemctl

        def nach_stop(*argumente):
            ergebnis = echt(*argumente)
            if argumente[0] == "stop":
                d.bus = False
            return ergebnis
        d.systemctl = nach_stop
        with self.systemd(d):
            antwort = self.nein(self.einspielen(neu), "dienst_unerreichbar")
        self.assertEqual(antwort["daten"]["ersatz"], einspielen.ERSATZ_BUS)
        self.assertEqual(d.arten(), ["stop"], "kein start")
        self.assertLessEqual(len(d.pids), 1)
        self.assertEqual(self.kopf(), alt)
        self.assertIsNone(self.letzter("sicherung.update"))
        self.assertTrue(einspielen.merker_steht(), "das nächste Einspielen startet ihn")
        einspielen._merker().unlink()
        # (c) Der Bus fällt nach dem Update weg.
        d = Systemd(True, [111])
        echt_update = einspielen.sicherung.update

        def update_dann_weg(commit, mensch):
            ergebnis = echt_update(commit, mensch)
            d.bus = False
            return ergebnis
        with self.systemd(d), mock.patch.object(einspielen.sicherung, "update", side_effect=update_dann_weg):
            antwort = self.nein(self.einspielen(neu), "dienst_unerreichbar")
        self.assertEqual(antwort["daten"]["ersatz"], einspielen.ERSATZ_BUS)
        self.assertEqual(d.arten(), ["stop"], "kein start")
        self.assertLessEqual(len(d.pids), 1)
        self.assertTrue(einspielen.merker_steht())
        self.assertEqual(self.kopf(), neu, "das Gerüst steht auf dem neuen Stand")

    # --- k3: Ablauf ---

    def test_u11a_takt_lief_wird_angehalten_und_genau_einmal_gestartet(self):
        alt, neu = self.neuer_stand()
        with self.systemd(Systemd(True, [111])) as d:
            daten = self.ok(self.einspielen(neu))
        self.assertEqual(d.aufrufe, [SHOW_ZUSTAND, SHOW_UNIT, ("stop", "--no-block", einspielen.TAKT_UNIT), SHOW_ZUSTAND, SHOW_ZUSTAND, SHOW_ZUSTAND,
                                     ("daemon-reload",), ("start", einspielen.TAKT_UNIT), SHOW_ZUSTAND])
        self.assertEqual((daten["alt"], daten["neu"], daten["takt"]), (alt, neu, {"lief": True, "pid": 4242, "prozesse": 1}))
        self.assertEqual(self.kopf(), neu)
        eintrag = self.letzter("einspielen.einspielen")
        self.assertEqual((eintrag["ergebnis"], eintrag["daten"]["takt"]["pid"]), ("DECIDED", 4242))
        self.ohne_pfad(eintrag, daten)

    def test_u11a_ohne_takt_startet_keinen(self):
        with self.systemd(Systemd(False)) as d, mock.patch.object(einspielen, "unit_pruefen", side_effect=AssertionError("unit_pruefen gerufen")):
            daten = self.ok(self.einspielen(self.gut))
        self.assertEqual(d.arten(), [])
        self.assertEqual(daten["takt"], {"lief": False, "pid": None, "prozesse": 0})
        self.assertNotIn(SHOW_UNIT, d.aufrufe)

    def test_u11a_fehler_im_update_laesst_den_takt_wie_vorher(self):
        alt, schlecht = self.schlechter_stand()
        for geladen in (True, False):
            with self.subTest(geladen=geladen), self.systemd(Systemd(geladen, [111] if geladen else [])) as d:
                antwort = self.nein(self.einspielen(schlecht), "erzeugen_fehlgeschlagen")
                self.assertEqual(d.geladen, geladen)
                self.assertEqual(len(d.pids), 1 if geladen else 0, "nie doppelt")
                self.assertEqual(d.arten(), ["stop", "daemon-reload", "start"] if geladen else [])
                self.assertEqual(antwort["daten"]["takt"], {"lief": geladen, "pid": 4242 if geladen else None})
                self.assertEqual(self.kopf(), alt)

    def test_u11a_absturz_im_update_startet_den_takt_wieder(self):
        with self.systemd(Systemd(True, [111])) as d, mock.patch.object(einspielen.sicherung, "update", side_effect=RuntimeError("Probe")):
            antwort = self.einspielen(self.gut)
        self.assertEqual(antwort["status"], "REFUSED")
        self.assertEqual((d.arten(), d.geladen, len(d.pids)), (["stop", "daemon-reload", "start"], True, 1))

    def test_u11a_stop_mit_traegem_dienst(self):
        with self.systemd(Systemd(True, [111], traege=2)) as d:
            daten = self.ok(self.einspielen(self.gut))
        self.assertEqual((d.arten(), daten["takt"]), (["stop", "daemon-reload", "start"], {"lief": True, "pid": 4242, "prozesse": 1}))

    def test_u11a_dienst_bleibt_geladen(self):
        with self.systemd(Systemd(True, [111], traege=99)) as d:
            antwort = self.nein(self.einspielen(self.gut), "takt_nicht_angehalten")
        self.assertEqual(antwort["daten"]["ersatz"], einspielen.ERSATZ_ANHALTEN_SYSTEMD)
        self.assertEqual(d.arten(), ["stop"], "kein update, kein zweiter Start")

    def test_u11a_pruefen_rot_laesst_den_takt_angehalten(self):
        rot = {"ok": False, "ergebnisse": {"kette": True, "linter": False}, "grund": "REFUSED pruefung_fehlgeschlagen"}
        with self.systemd(Systemd(True, [111]), rot) as d:
            antwort = self.nein(self.einspielen(self.gut), "pruefung_fehlgeschlagen")
        self.assertEqual((d.arten(), d.geladen, d.pids), (["stop"], False, []))
        self.assertEqual(antwort["daten"]["ersatz"], einspielen.ERSATZ_PRUEFUNG_SYSTEMD)
        self.assertIn("systemctl --user start coaseai-takt.service", antwort["daten"]["ersatz"])
        self.assertNotIn("launchctl", antwort["daten"]["ersatz"])

    def test_u11a_abschluss_prueft_genau_einen_prozess(self):
        dienst = Systemd(True, [111])
        echt = dienst.systemctl

        def zwei(*argumente):
            ergebnis = echt(*argumente)
            if argumente[0] == "start":
                dienst.pids.append(999)  # ein zweiter Takt-Prozess taucht auf
            return ergebnis
        dienst.systemctl = zwei
        with self.systemd(dienst):
            antwort = self.nein(self.einspielen(self.gut), "abschluss_fehlgeschlagen")
        self.assertEqual(antwort["daten"]["takt"]["prozesse"], 2)

    # --- k4: Abbruch ---

    def test_u11a_nach_takt_haelt_nicht_startet_der_zweite_aufruf_den_takt(self):
        with self.systemd(Systemd(True, [111], haelt=True)) as d:
            self.nein(self.einspielen(self.gut), "takt_haelt_nicht")
            self.assertEqual((d.arten(), d.geladen, d.pids), (["stop"], False, [111]))
            self.assertTrue(einspielen.merker_steht())
            antwort = self.nein(self.einspielen(self.gut), "takt_haelt_nicht")
            self.assertIn("noch einmal einspielen", antwort["daten"]["ersatz"])
            self.assertEqual(d.arten(), ["stop"], "solange der alte Prozess lebt: nichts")
            d.pids = []  # der alte Prozess endet
            daten = self.ok(self.einspielen(self.gut))
        self.assertEqual((d.arten(), daten["takt"]), (["stop", "daemon-reload", "start"], {"lief": True, "pid": 4242, "prozesse": 1}))
        self.assertFalse(einspielen.merker_steht(), "gelöscht, sobald der Dienst wieder geladen ist")

    def test_u11a_nach_rotem_pruefen_startet_das_naechste_einspielen_den_takt(self):
        alt = self.kopf()
        rot = {"ok": False, "ergebnisse": {"linter": False}, "grund": "REFUSED pruefung_fehlgeschlagen"}
        with self.systemd(Systemd(True, [111]), rot) as d:
            self.nein(self.einspielen(self.gut), "pruefung_fehlgeschlagen")
        self.assertTrue(einspielen.merker_steht())
        with self.systemd(d):
            daten = self.ok(self.einspielen(alt))
        self.assertEqual((d.arten(), daten["takt"]["lief"], daten["takt"]["pid"]), (["stop", "daemon-reload", "start"], True, 4242))
        self.assertFalse(einspielen.merker_steht())

    def test_u11a_strg_c_im_update_und_in_pruefen_startet_den_takt_wieder(self):
        for wo in ("update", "pruefen"):
            with self.subTest(wo=wo):
                d = Systemd(True, [111])
                with self.systemd(d), self.als(None), self.assertRaises(KeyboardInterrupt):
                    if wo == "update":
                        with mock.patch.object(einspielen.sicherung, "update", side_effect=KeyboardInterrupt):
                            einspielen.einspielen(self.gut)
                    else:
                        with mock.patch.object(einspielen, "_pruefen_als_prozess", side_effect=KeyboardInterrupt):
                            einspielen.einspielen(self.gut)
                self.assertEqual((d.arten(), d.geladen, len(d.pids)), (["stop", "daemon-reload", "start"], True, 1))
                self.assertFalse(einspielen.merker_steht())

    def test_u11a_ohne_takt_kein_merker(self):
        with self.systemd(Systemd(False)), mock.patch.object(einspielen.sicherung, "update", side_effect=KeyboardInterrupt), self.als(None), \
                self.assertRaises(KeyboardInterrupt):
            einspielen.einspielen(self.gut)
        self.assertFalse(einspielen.merker_steht())

    def test_u11a_gescheiterter_neustart_steht_in_der_antwort(self):
        _, schlecht = self.schlechter_stand()
        for scheitert, arten in (("start", ["stop", "daemon-reload", "start"]), ("daemon-reload", ["stop", "daemon-reload"])):
            with self.subTest(scheitert=scheitert):
                einspielen._merker().unlink(missing_ok=True)
                dienst = Systemd(True, [111])
                echt = dienst.systemctl
                dienst.systemctl = lambda *a, echt=echt, art=scheitert, d=dienst: (d.aufrufe.append(a), (5 if art == "start" else 1, ""))[1] \
                    if a[0] == art else echt(*a)
                with self.systemd(dienst):
                    antwort = self.nein(self.einspielen(schlecht), "erzeugen_fehlgeschlagen")
                self.assertEqual(antwort["daten"]["takt"], {"lief": True, "pid": None, "neustart": "fehlgeschlagen"})
                self.assertEqual(antwort["daten"]["ersatz"], einspielen.ERSATZ_START_SYSTEMD)
                self.assertEqual(dienst.arten(), arten)
                self.assertTrue(einspielen.merker_steht(), "das nächste einspielen startet ihn")

    # --- k5: Unit ---

    def unit_schreiben(self, inhalt):
        if self.unit.is_dir():
            self.unit.rmdir()
        else:
            self.unit.unlink(missing_ok=True)
        if inhalt == "ordner":
            self.unit.mkdir()
        elif isinstance(inhalt, bytes):
            self.unit.write_bytes(inhalt)
        elif inhalt is not None:
            self.unit.write_text(inhalt, encoding="utf-8")

    def test_u11a_unit_ungueltig_haelt_nichts_an(self):
        text, home = self.unit_text, str(self.home)
        exec_gut = f"ExecStart={home}/firma takt --dauer"
        self.assertIn(exec_gut, text)
        anders = self.home / "andere"
        anders.mkdir()

        def exec_(neu):
            return text.replace(exec_gut, neu)
        faelle = (
            ("fehlt", None, "nicht_lesbar"), ("ordner", "ordner", "nicht_lesbar"), ("kein_utf8", b"[Service]\nExecStart=\xff\n", "nicht_lesbar"),
            ("vor_abschnitt", "Type=simple\n" + text, "aufbau"), ("ohne_gleich", text.replace("Type=simple", "Type simple"), "aufbau"),
            ("fortsetzung", text.replace("Type=simple", "Type=simple \\"), "aufbau"),
            ("andere_firma", exec_(f"ExecStart={anders}/firma takt --dauer"), "execstart"), ("relativ", exec_("ExecStart=firma takt --dauer"), "execstart"),
            ("platzhalter", exec_("ExecStart={{FIRMA}}/firma takt --dauer"), "execstart"), ("kennzeichner", exec_("ExecStart=%h/firma takt --dauer"), "execstart"),
            ("ohne_dauer", exec_(f"ExecStart={home}/firma takt"), "execstart"), ("praefix", exec_(f"ExecStart=-{home}/firma takt --dauer"), "execstart"),
            ("doppelt", exec_(f"{exec_gut}\n{exec_gut}"), "execstart"),
            ("killmode_fehlt", text.replace("KillMode=mixed\n", ""), "killmode"), ("killmode_anders", text.replace("KillMode=mixed", "KillMode=control-group"), "killmode"),
            ("restart", text.replace("Restart=on-failure", "Restart=always"), "restart"),
        )
        for name, inhalt, befund in faelle:
            with self.subTest(fall=name):
                self.unit_schreiben(inhalt)
                with self.systemd(Systemd(True, [111])) as d:
                    antwort = self.nein(self.einspielen(self.gut), "takt_unit_ungueltig")
                self.assertEqual(antwort["daten"], {"befund": befund, "ersatz": einspielen.ERSATZ_UNIT})
                self.assertEqual((d.arten(), d.geladen, d.pids), ([], True, [111]))
                self.assertNotIn(SHOW_UNIT, d.aufrufe, "systemd wird erst nach der Datei gefragt")
                self.assertFalse(einspielen.merker_steht())
                self.ohne_pfad(antwort, self.kette())
        self.unit_schreiben(text)

    def test_u11a_unit_von_systemd_geladen(self):
        andere = self.home / "andere.service"
        andere.write_text(self.unit_text, encoding="utf-8")
        for name, dienst, befund in (("not-found", Systemd(True, [111], load_state="not-found"), "nicht_geladen"),
                                     ("andere_datei", Systemd(True, [111], fragment=str(andere)), "anderer_pfad"),
                                     ("leer", Systemd(True, [111], fragment="leer"), "anderer_pfad")):
            with self.subTest(fall=name), self.systemd(dienst) as d:
                if name == "leer":
                    d.fragment = ""
                antwort = self.nein(self.einspielen(self.gut), "takt_unit_ungueltig")
                self.assertEqual(antwort["daten"]["befund"], befund)
                self.assertEqual((d.arten(), d.geladen, d.pids), ([], True, [111]))
                self.ohne_pfad(antwort)
        verweis = self.home / "verweis.service"
        verweis.symlink_to(self.unit)
        with self.systemd(Systemd(True, fragment=str(verweis))):
            self.assertIsNone(einspielen.unit_pruefen(), "derselbe Ort über einen symbolischen Verweis")
        dienst = Systemd(True, [111])
        echt = dienst.systemctl
        dienst.systemctl = lambda *a: (dienst.aufrufe.append(a), (1, ""))[1] if a == SHOW_UNIT else echt(*a)
        with self.systemd(dienst):
            antwort = self.nein(self.einspielen(self.gut), "dienst_unerreichbar")
        self.assertEqual((antwort["daten"]["ursache"], antwort["daten"]["ersatz"]), ("aufruf", einspielen.ERSATZ_BUS))
        self.assertEqual((dienst.arten(), dienst.pids), ([], [111]))

    def test_u11a_takt_unit_kein_text_ist_kein_interner_fehler(self):
        for wert in (5, ["a"], {"pfad": "x"}, True):
            with self.subTest(wert=wert):
                kern.konfiguration_setzen(takt_unit=wert)
                with self.systemd(Systemd(True, [111])) as d:
                    antwort = self.nein(self.einspielen(self.gut), "takt_unit_ungueltig")
                self.assertEqual(antwort["daten"], {"befund": "kein_text", "ersatz": einspielen.ERSATZ_UNIT})
                self.assertEqual((d.arten(), d.geladen, d.pids), ([], True, [111]))
                self.assertFalse(einspielen.merker_steht())

    def test_u11a_unit_ohne_konfiguration_im_home_des_aufrufers(self):
        kern.konfiguration_setzen(takt_unit="")
        erwartet = self.home / "nutzer" / ".config" / "systemd" / "user" / "coaseai-takt.service"
        with mock.patch.dict(os.environ, {"HOME": str(self.home / "nutzer")}):
            os.environ.pop("XDG_CONFIG_HOME", None)
            self.assertEqual(einspielen._unit(), erwartet)
        with mock.patch.dict(os.environ, {"HOME": str(self.home / "nutzer"), "XDG_CONFIG_HOME": str(self.home / "xdg")}):
            self.assertEqual(einspielen._unit(), erwartet, "XDG_CONFIG_HOME zählt nicht")

    # --- k6: Weigerungen und Nähte ---

    def test_u11a_lauf_aktiv_haelt_nichts_an(self):
        alt = self.kopf()
        with self.systemd(Systemd(True, [111])) as d, mock.patch.object(launcher, "aufraeumen"), \
                mock.patch.object(launcher, "aktive_laeufe", return_value=[{"run": "run-7", "agent": "a1-autor-1"}]):
            antwort = self.nein(self.einspielen(self.gut), "lauf_aktiv")
        self.assertEqual(antwort["daten"]["laeufe"], ["run-7"])
        self.assertEqual(d.aufrufe, [], "systemctl nie gerufen")
        self.assertEqual((d.geladen, d.pids, self.kopf()), (True, [111], alt))
        self.assertIsNone(self.letzter("sicherung.update"))

    def test_u11a_takt_von_hand_wird_nicht_angehalten(self):
        with self.systemd(Systemd(False, [555])) as d:
            self.nein(self.einspielen(self.gut), "takt_ohne_dienst")
        self.assertEqual((d.arten(), d.pids), ([], [555]))

    def test_u11a_starten_nie_wenn_ein_takt_lebt_oder_der_dienst_geladen_ist(self):
        for dienst, erwartet in ((Systemd(False, [7]), 7), (Systemd(True, []), None)):
            with self.subTest(geladen=dienst.geladen), self.systemd(dienst):
                self.assertEqual(einspielen._starten(), erwartet)
                self.assertEqual(dienst.arten(), [])

    def test_u11a_vormerken_und_wiederherstellen_unter_systemd(self):
        self.unit_schreiben(self.unit_text.replace("Restart=on-failure", "Restart=always"))
        with self.systemd(Systemd(True, [111])) as d, self.als(None), contextlib.redirect_stderr(io.StringIO()):
            antwort = self.nein(einspielen.vormerken(self.gut), "takt_unit_ungueltig")
        self.assertEqual(antwort["daten"]["befund"], "restart")
        self.assertIsNone(einspielen.vormerkung_lesen())
        self.assertEqual(d.arten(), [])
        self.unit_schreiben(self.unit_text)
        with self.systemd(Systemd(True, [111])) as d, self.als(None):
            antwort = self.nein(einspielen.sicherung_wiederherstellen_mensch("gruender"), "takt_laeuft")
        self.assertEqual(antwort["daten"]["ersatz"], einspielen.ERSATZ_TAKT_LAEUFT_SYSTEMD)
        self.assertEqual(d.arten(), [])
        with self.systemd(Systemd(False)), self.als(None):
            self.nein(einspielen.sicherung_wiederherstellen_mensch("gruender"), "sicherung_fehlt")

    # --- k7: Prozesse über /proc ---

    def proc_anlegen(self):
        proc = self.home / "proc"
        cli_pfad = os.fsencode(str(kern.geruest() / "plattformen" / "cli.py"))
        treffer = b"\0".join([b"/usr/bin/python3", cli_pfad, b"takt", b"--dauer"]) + b"\0"
        for name, inhalt in (("111", treffer), ("222", b"/usr/bin/python3\0/anderswo/cli.py\0takt\0"), ("333", None), ("444", b""),
                             ("555", b"\0".join([b"/usr/bin/python3", cli_pfad, b"takt", b"--dauerX"]) + b"\0"), ("self", treffer),
                             (str(os.getpid()), treffer)):
            (proc / name).mkdir(parents=True)
            if inhalt is not None:
                (proc / name / "cmdline").write_bytes(inhalt)
        return proc

    def test_u11a_prozesse_aus_proc(self):
        proc = self.proc_anlegen()
        for wert in ("linux", "wsl"):
            with self.subTest(betriebsart=wert), mock.patch.object(einspielen, "PROC", str(proc)), \
                    mock.patch.object(kern, "betriebsart", return_value=wert), self.waechter() as versucht:
                self.assertEqual(einspielen.prozesse(), [111])
                self.assertEqual(versucht, [], "kein ps")

    def test_u11a_proc_unlesbar_verweigert(self):
        proc = self.proc_anlegen()
        with mock.patch.object(kern, "betriebsart", return_value="linux"), self.waechter() as versucht:
            with mock.patch.object(einspielen, "PROC", str(self.home / "fehlt")), self.assertRaises(kern.Verweigert) as fall:
                einspielen.prozesse()
            self.assertEqual(fall.exception.grund, "prozesse_unlesbar")
            for fehler in (PermissionError(errno.EACCES, "Probe"), OSError(errno.EIO, "Probe")):
                with self.subTest(fehler=type(fehler).__name__), mock.patch.object(einspielen, "PROC", str(proc)), \
                        mock.patch.object(einspielen, "_cmdline", side_effect=fehler), self.assertRaises(kern.Verweigert) as fall:
                    einspielen.prozesse()
                self.assertEqual(fall.exception.grund, "prozesse_unlesbar")
            for fehler in (FileNotFoundError(errno.ENOENT, "Probe"), ProcessLookupError(errno.ESRCH, "Probe")):
                with self.subTest(fehler=type(fehler).__name__), mock.patch.object(einspielen, "PROC", str(proc)), \
                        mock.patch.object(einspielen, "_cmdline", side_effect=fehler):
                    self.assertEqual(einspielen.prozesse(), [], "der Prozess ist eben beendet")
            self.assertEqual(versucht, [])

    def test_u11a_prozesse_weiche(self):
        proc = self.proc_anlegen()
        with mock.patch.object(einspielen, "PROC", str(proc)), mock.patch.object(einspielen, "_proc_pids", side_effect=AssertionError("PROC gelesen")) as lesen:
            for name, art in (("macos", {"return_value": "macos"}), ("unbekannt", {"side_effect": kern.Verweigert("betriebsart_unbekannt", plattform="x")})):
                with self.subTest(betriebsart=name), mock.patch.object(kern, "betriebsart", **art), self.waechter() as versucht:
                    with self.assertRaises(AssertionError) as fall:
                        einspielen.prozesse()
                    self.assertIn("ps über subprocess", str(fall.exception))
                    self.assertEqual(versucht, ["ps"])
            lesen.assert_not_called()
        for wert in ("linux", "wsl"):
            with self.subTest(betriebsart=wert), mock.patch.object(einspielen, "PROC", str(proc)), \
                    mock.patch.object(kern, "betriebsart", return_value=wert), self.waechter() as versucht:
                einspielen.prozesse()
                self.assertEqual(versucht, [])
        with mock.patch.object(kern, "betriebsart", side_effect=RuntimeError("Probe")), self.assertRaises(RuntimeError):
            einspielen.prozesse()

    # --- k8: Mac unverändert ---

    def test_u11a_mac_ruft_kein_systemctl(self):
        alt, neu = self.neuer_stand()
        with mock.patch.object(einspielen, "dienst", ECHTE_NAHT), mock.patch.object(einspielen, "systemctl", side_effect=AssertionError("systemctl unter macos")), \
                EinspielenTest.launchd(self, Launchd(True, [111])) as d:
            self.assertIsInstance(einspielen.dienst(), einspielen.DienstLaunchd)
            self.ok(self.einspielen(neu))
        dienst = f"gui/{os.getuid()}/{einspielen.TAKT_DIENST}"
        self.assertEqual(d.aufrufe, [("print", dienst), ("bootout", dienst), ("print", dienst), ("print", dienst), ("print", dienst),
                                     ("bootstrap", f"gui/{os.getuid()}", str(self.plist)), ("print", dienst)])
        heute = {
            "start": "Den Takt starten: launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/de.coaseai.firma.takt.plist (oder noch einmal einspielen)",
            "pruefung": ("Der Takt bleibt angehalten. Befund mit `./firma pruefen` lesen und beheben (oder mit `./firma einspielen --ref <alter Stand>` "
                         "zurück), danach den Takt starten: launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/de.coaseai.firma.takt.plist"),
            "anhalten": "launchctl bootout gui/$(id -u)/de.coaseai.firma.takt, dann noch einmal einspielen",
            "takt_laeuft": "Den Takt anhalten (launchctl bootout gui/$(id -u)/de.coaseai.firma.takt), dann noch einmal; die DB ist unverändert",
        }
        for art, text in heute.items():
            with self.subTest(art=art):
                self.assertEqual(einspielen.DienstLaunchd().ersatz(art), text)
