"""S-721 (b) bis (e) (A-k5, Z. 399, 400, 429, 444, 1452, 1454, 1455): Werkzeug-Positivliste, kein `--als` für Agenten, kein Recht ohne Vorlage, kein `git push`
und kein PR, während ein Werkzeugschritt läuft. Nur Weigerungen; nichts hier erlaubt, was vorher verweigert war."""
import contextlib
import contextvars
import importlib
import io
import json
import os
import re
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest
from test_guard import GuardTest
from test_hr import anlegen
from test_launcher import LauferTest

import aussen
import cli
import controlling
import kern
import launcher
import profile
import server
import zustimmung

ARCHITEKT = "unternehmensarchitekt"
# Werkzeuge mit Außenwirkung (Z. 399): Mail senden, Datei hochladen oder teilen, Kalender schreiben, Zahlung.
AUSSENWIRKUNG = re.compile(r"mail|upload|hochlad|share|teilen|kalender|calendar|zahlung|zahlen|payment|\bpay|ueberweis", re.I)


def angeboten(plattform):
    return [w.werkzeug["name"] for w in importlib.import_module(plattform).WERKZEUGE]


class Positivliste(FirmaTest):
    def zustaende(self):
        """U17u (k5 aus U17t): beide Zustände des Gründer-Schalters `stab_sitzung_voll`, erst aus, dann eingeschaltet über den Weg des Gründers.
        Positivliste und Profile hängen nicht am Schalter; die volle Stab-Sitzung ändert nur ihre eigenen Einstellungen."""
        import backlog
        import test_u17f_stab_sitzung

        yield False
        with self.als(None):
            test_u17f_stab_sitzung.schalten(True, backlog.STAB_SITZUNG_VOLL_SCHALTER)
        self.assertTrue(backlog.schalter_an(backlog.STAB_SITZUNG_VOLL_SCHALTER))
        yield True

    def test_jedes_profil_hat_nur_werkzeuge_der_liste(self):
        for an in self.zustaende():
            liste = profile.werkzeug_positivliste()
            for name, eintrag in profile.PROFILE.items():
                for plattform in eintrag["plattformen"]:
                    with self.subTest(voll=an, profil=name, plattform=plattform):
                        self.assertEqual(set(angeboten(plattform)) - set(liste[plattform]), set())
                for muster in [*profile.frontmatter_tools(name), *profile.allowed_tools(name)]:
                    if muster.startswith("mcp__"):
                        with self.subTest(voll=an, profil=name, muster=muster):
                            self.assertIn(muster.split("__")[1], liste)

    def test_liste_nennt_kein_werkzeug_das_es_nicht_gibt(self):
        for plattform, namen in profile.werkzeug_positivliste().items():
            with self.subTest(plattform=plattform):
                self.assertEqual(set(namen) - set(angeboten(plattform)), set())

    def test_kein_werkzeug_mit_aussenwirkung(self):
        for an in self.zustaende():
            namen = [n for liste in profile.werkzeug_positivliste().values() for n in liste]
            self.assertEqual([n for n in namen if AUSSENWIRKUNG.search(n)], [], f"voll={an}")
        for name in ("send_email", "upload_file", "share_file", "kalender_schreiben", "zahlung_ausfuehren"):
            self.assertTrue(AUSSENWIRKUNG.search(name), name)

    def test_server_bietet_nur_werkzeuge_der_liste_an(self):
        import bus
        liste = {**profile.werkzeug_positivliste(), "bus": ["eingang"]}
        with mock.patch.object(profile, "werkzeug_positivliste", return_value=liste):
            self.assertEqual([w.werkzeug["name"] for w in profile.werkzeuge_zugelassen("bus", bus.WERKZEUGE)], ["eingang"])
        with mock.patch.object(profile, "werkzeug_positivliste", return_value={}):
            self.assertEqual(profile.werkzeuge_zugelassen("bus", bus.WERKZEUGE), [])

    def starten(self):
        with mock.patch("mcp_stdio.bedienen") as bedienen, mock.patch("sys.stderr"):
            code = contextvars.copy_context().run(server.main, ["bus"])
        return code, [[w.werkzeug["name"] for w in ruf.args[1]] for ruf in bedienen.call_args_list]

    def test_server_ruft_die_pruefung(self):
        self.assertEqual(self.starten(), (0, [angeboten("bus")]))
        with mock.patch.object(profile, "POSITIVLISTE_DATEI", Path(os.devnull)):
            self.assertEqual(self.starten(), (2, []))

    def test_negativ_liste_ungueltig_oder_fehlt(self):
        gut = json.loads(profile.POSITIVLISTE_DATEI.read_text(encoding="utf-8"))
        for daten in ({}, [], {"version": 2, "plattformen": gut["plattformen"]}, {"version": 1, "plattformen": []}, {"version": 1, "plattformen": {"gmail": ["send"]}},
                      {"version": 1, "plattformen": {"bus": []}}, {"version": 1, "plattformen": {"bus": ["eingang", "eingang"]}},
                      {"version": 1, "plattformen": {"bus": ["*"]}}, {"version": 1, "plattformen": {"bus": [1]}}):
            with self.subTest(daten=daten), self.assertRaises(kern.Verweigert) as fehler:
                profile.werkzeug_positivliste(daten)
            self.assertEqual(fehler.exception.grund, "werkzeug_positivliste_ungueltig")
        with mock.patch.object(profile, "POSITIVLISTE_DATEI", self.home / "fehlt.json"), self.assertRaises(kern.Verweigert):
            profile.werkzeug_positivliste()

    def test_liste_aendert_nur_der_gruender(self):
        regeln = [regel for regel, _, muster in zustimmung.AUSSERHALB if "model/werkzeug_positivliste.json" in muster]
        self.assertEqual(regeln, ["A5"])


class Start(LauferTest):
    def test_lauf_mit_plattform_ausserhalb_der_liste_verweigert(self):
        self.budget()
        with mock.patch.object(profile, "werkzeug_positivliste", return_value={"bus": ["eingang"]}):
            self.nein(launcher.lauf("a1-autor-1", "Tu etwas"), "werkzeug_nicht_auf_positivliste")
        with mock.patch.object(profile, "POSITIVLISTE_DATEI", self.home / "fehlt.json"):
            self.nein(launcher.lauf("a1-autor-1", "Tu etwas"), "werkzeug_positivliste_ungueltig")
        self.assertEqual(self.claude.aufrufe(), [])
        self.ok(launcher.lauf("a1-autor-1", "Tu etwas"))


class KeinAls(GuardTest):
    """(c) G6: Ein Agent der Firma hängt kein `--als` und kein `--dauerauftrag` an, in keiner Rolle und mit keinem Profil."""
    WEGE = (("--als", "architekt", "--dauerauftrag", "DA-1"), ("--als", "architekt"), ("--als=architekt", "--dauerauftrag=DA-1"))

    def rollen(self):
        m = kern.modell()
        return {kennung: kern.profil_von(daten, m) for kennung, daten in m["agents"].items()}

    def test_jedes_profil_hat_eine_rolle(self):
        self.assertEqual(set(self.rollen().values()), set(profile.PROFILE))

    def test_guard_sperrt_je_rolle(self):
        for agent, name in self.rollen().items():
            for weg in (*self.WEGE, ("--dauerauftrag", "DA-1")):
                with self.subTest(agent=agent, weg=weg), self.als(agent):
                    ergebnis = self.bash(f"./firma plan einheit A betrieb 100 {' '.join(weg)}")
                    self.gesperrt(ergebnis)
                    if "werkzeug_nicht_im_profil" not in ergebnis[2]:
                        self.assertIn("firma", ergebnis[2])

    def test_cli_verweigert_je_rolle_ohne_wirkung(self):
        for agent in self.rollen():
            for weg in self.WEGE:
                with self.subTest(agent=agent, weg=weg), self.als(agent), contextlib.redirect_stdout(io.StringIO()) as aus:
                    code = contextvars.copy_context().run(cli.main, ["plan", "einheit", "A", "betrieb", "100", *weg])
                    self.assertEqual(code, 1, aus.getvalue())
                    self.assertTrue(aus.getvalue().startswith("REFUSED architekt_nur_ausserhalb_der_firma"), aus.getvalue())
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM plaene").fetchone()[0], 0)

    def test_cli_verweigert_dauerauftrag_ohne_als_je_rolle(self):
        for agent in self.rollen():
            with self.subTest(agent=agent), self.als(agent), contextlib.redirect_stdout(io.StringIO()) as aus:
                with contextlib.redirect_stderr(io.StringIO()):
                    try:
                        code = contextvars.copy_context().run(cli.main, ["plan", "einheit", "A", "betrieb", "100", "--dauerauftrag", "DA-1"])
                    except SystemExit as ende:
                        code = ende.code
                self.assertNotEqual(code, 0, aus.getvalue())
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM plaene").fetchone()[0], 0)


class Werkzeugschritt(GuardTest):
    """(b) Z. 1452 am einzigen Werkzeugschritt, den es heute gibt: dem Außenschritt der Art werkzeug, den der Architekt begonnen hat."""

    def test_push_und_pr_im_werkzeugschritt_verweigert(self):
        ziel = self.ziel_bereit()
        with self.als("stabs-agent"):
            kennung = self.ok(aussen.aussenschritt_anlegen("werkzeug", ziel, "Zweck", "Erwartet", wirkung="keine"))["id"]
        with self.als(ARCHITEKT):
            self.assertEqual(self.ok(aussen.aussenschritt_beginnen(kennung))["status"], "in_arbeit")
            self.ausgang()
        with self.als_sitzung(ARCHITEKT):
            self.ausgang()

    def ausgang(self):
        self.alle_gesperrt(["git push", "git push origin main", "git -C werkstatt/w push origin main"], "git_push")
        self.alle_gesperrt(["gh pr create --fill", "gh pr merge 1", "gh"], "verboten_gh")


class OhneVorlage(FirmaTest):
    """(d) Z. 444, 1455: Profil oder Recht, das keine Vorlage hat."""

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 50))

    def test_profil_ohne_vorlage_verweigert(self):
        with self.als(ARCHITEKT):
            self.nein(anlegen(werkzeuge="neues_profil"), "profil_nicht_anlegbar")

    def test_recht_ohne_vorlage_verweigert(self):
        """Der Erbauer selbst hat das Recht aus seinem Overlay; keine Vorlage kennt es."""
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        next(a for a in m["agents"] if a["id"] == "einheit-a-po")["rechte"] = ["neu.erfunden"]
        kern.modell_pfad().write_text(json.dumps(m), encoding="utf-8")
        with self.als("einheit-a-po"):
            self.nein(anlegen(rechte=["neu.erfunden"]), "recht_ohne_vorlage")
            self.nein(anlegen(rechte=["info.share", "neu.erfunden"]), "recht_ohne_vorlage")
            self.ok(anlegen(rechte=["info.share"]))
