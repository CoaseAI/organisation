"""VZ-1b (S-383, Kriterien ka, kd): Die Sitzung des Gründers (`./firma stab`, `./firma architekt`) als eigener Kontext des Terminal-Tors.
Entscheidung des Gründers zu E-16, 24.11. (A-177): Die Ausnahme gilt für genau diese beiden Agenten, wenn der Agent der Kettenzeile `launcher.interaktiv`, der Marke
der Sitzung und des Aufrufers derselbe ist. Checked by: dieser Test (Testkatalog TESTKATALOG.md)."""
import ast
import hashlib
import io
import os
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from hilfe import FirmaTest, PLATTFORMEN_ORDNER
from test_guard import GuardTest
import test_architektweg  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal

import aussen
import backlog
import bus
import cli
import einspielen
import freigabe
import guard
import handlung_weg
import kern
import launcher
import sicherung

TEXTE = dict(was="Was", warum="Warum", risiko="R1", rollback="Zurück", nachweis="Beleg")
KLAUSEL = "Ich, Gruender, erteile diese Freigabe."
AGENTEN = ("stabs-agent", "unternehmensarchitekt")
GRUND = "nur_mensch_im_eigenen_terminal"


class SitzungTest(FirmaTest):
    def _antrag(self, was="Was"):
        with self.als("stabs-agent"):
            return self.ok(freigabe.freigabe_anfragen("aktion", **{**TEXTE, "was": was}))["id"]

    def _sitzung(self, agent, kette_agent=None, marke_agent=None, pid=None, marke=True, kette=True):
        """Was `launcher.interaktiv` anlegt: die Kettenzeile von `mensch:gruender` (Beleg tty) und die Marke mit `launcher_pid` (der Test ist der Launcher)."""
        sid = str(uuid.uuid4())
        if marke:
            kern.json_schreiben(kern.laufzeit() / "sitzungen_aktiv" / f"{sid}.json",
                                {"agent": marke_agent or agent, "sitzung": sid, "launcher_pid": pid or os.getpid()})
        if kette:
            with self.als(None):
                akteur = kern.mensch_pruefen("gruender")
                kern.wie_ergaenzen(sitzung=sid)
                kern.nachweis("launcher.interaktiv", {"agent": kette_agent or agent, "sitzung": sid}, akteur=akteur)
        return sid

    @contextmanager
    def drin(self, agent, sid, klausel=KLAUSEL, run=""):
        """Der Aufruf aus der Sitzung: Agent und `COASE_SITZUNG` in der Umgebung, kein Terminal, die Klausel des Gründers."""
        with self.als_sitzung(agent):
            umgebung = {"COASE_SITZUNG": sid}
            if run:
                umgebung["COASE_RUN"] = run
            with mock.patch.dict(os.environ, umgebung):
                kern.stab_klausel_setzen(klausel)
                yield

    def verweigert(self, antwort):
        self.nein(antwort, GRUND)
        return antwort


class Positiv(SitzungTest):
    def test_beide_sitzungen_erteilen_mit_weg_klausel_und_hash(self):
        for agent in AGENTEN:
            with self.subTest(agent=agent):
                kennung, sid = self._antrag(f"Für {agent}"), self._sitzung(agent)
                ab = len(self.kette())
                with self.drin(agent, sid):
                    self.ok(freigabe.erteilen(kennung, "gruender"))
                with kern.lesen() as db:
                    self.assertEqual(db.execute("SELECT weg FROM freigaben WHERE id = ?", (kennung,)).fetchone()["weg"], "stab_sitzung")
                zeilen = [e for e in self.kette()[ab:] if e["art"] == "stab_sitzung.handlung"]
                self.assertEqual(len(zeilen), 1)
                e = zeilen[0]
                self.assertEqual((e["agent"], e["art_akteur"], e["beleg"], e["wie"]["weg"], e["wie"]["sitzung"]), ("mensch:gruender", "mensch", "tty", "stab_sitzung", sid))
                self.assertEqual((e["daten"]["weg"], e["daten"]["sitzung"], e["daten"]["klausel"], e["daten"]["zeile"], e["daten"]["stelle"]),
                                 ("stab_sitzung", sid, KLAUSEL, "E16-01", "freigabe:erteilen"))
                self.assertEqual(e["daten"]["klausel_sha256"], hashlib.sha256(KLAUSEL.encode("utf-8")).hexdigest())
                self.assertTrue(e["ts"])
                self.assertTrue(kern.kette_pruefen()["ok"])

    def test_beleg_leer_nur_bei_gueltiger_sitzung(self):
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            with self.drin(agent, sid):
                self.assertEqual(kern.stab_sitzung_beleg(), "")


class Negativ(SitzungTest):
    def _verweigert(self, agent, sid, grund_beleg, klausel=KLAUSEL, run=""):
        kennung = self._antrag(f"Neg {grund_beleg} {uuid.uuid4()}")
        with self.drin(agent, sid, klausel, run):
            antwort = self.verweigert(freigabe.erteilen(kennung, "gruender"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM freigaben WHERE id = ?", (kennung,)).fetchone()["status"], "offen", "nichts entschieden")
        return antwort

    def test_a_prozess_ausserhalb_mit_kopierter_kennung(self):
        for agent in AGENTEN:
            tot = 2 ** 22 + 11  # nicht in der Elternkette dieses Prozesses
            sid = self._sitzung(agent, pid=tot)
            with self.drin(agent, sid):
                self.assertEqual(kern.stab_sitzung_beleg(), "kein_nachfahre")
            self._verweigert(agent, sid, "kein_nachfahre")

    def test_b_handlung_ausserhalb_der_positivliste(self):
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            with self.drin(agent, sid):
                self.assertEqual(kern.stab_sitzung_beleg(), "")
                self.verweigert(bus.erledigen_mensch("gruender", "N-1"))  # nicht in E-16: ausdrücklich nein
                self.verweigert(bus.eingang_mensch("gruender"))
        with mock.patch.object(handlung_weg, "STAB_SITZUNG_JA", frozenset()):
            sid = self._sitzung("stabs-agent")
            self._verweigert("stabs-agent", sid, "liste")

    def test_sitzung_des_sparrings_und_nur_gruender(self):
        sid = self._sitzung("stabs-agent")
        kennung = self._antrag("Sparring")
        with self.drin("stabs-agent", sid):
            self.verweigert(freigabe.erteilen(kennung, "sparring"))

    def test_abgerissene_marke(self):
        for agent in AGENTEN:
            sid = self._sitzung(agent, marke=False)
            with self.drin(agent, sid):
                self.assertEqual(kern.stab_sitzung_beleg(), "marke_fehlt")
            self._verweigert(agent, sid, "marke_fehlt")

    def test_kette_ohne_start_durch_den_gruender(self):
        for agent in AGENTEN:
            sid = self._sitzung(agent, kette=False)
            with self.drin(agent, sid):
                self.assertEqual(kern.stab_sitzung_beleg(), "kette_ohne_start")
            self._verweigert(agent, sid, "kette_ohne_start")

    def test_lauf_statt_sitzung_und_gesetztes_run(self):
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            with self.drin(agent, sid, run="run-1"):
                self.assertEqual(kern.stab_sitzung_beleg(), "lauf")
            self._verweigert(agent, sid, "lauf", run="run-1")
        with self.als("stabs-agent"):  # ein Lauf ohne Sitzung
            self.verweigert(freigabe.erteilen(self._antrag("Lauf"), "gruender"))

    def test_fremder_agent_in_der_marke_und_in_der_kette(self):
        """Die Marke `stabs-agent` in einer Sitzung des Architekten (und umgekehrt) und eine Kettenzeile eines anderen Agenten: verweigert."""
        for aufrufer, fremd in (("unternehmensarchitekt", "stabs-agent"), ("stabs-agent", "unternehmensarchitekt")):
            sid = self._sitzung(aufrufer, marke_agent=fremd)
            with self.drin(aufrufer, sid):
                self.assertEqual(kern.stab_sitzung_beleg(), "marke_agent")
            self._verweigert(aufrufer, sid, "marke_agent")
            sid = self._sitzung(aufrufer, kette_agent=fremd)
            with self.drin(aufrufer, sid):
                self.assertEqual(kern.stab_sitzung_beleg(), "kette_ohne_start")
            self._verweigert(aufrufer, sid, "kette_ohne_start")

    def test_gefaelschte_marke_in_architektensitzung(self):
        """Marke und Kettenzeile der Sitzung nennen `stabs-agent`, der Aufrufer ist der Architekt (gefälschte Marke): verweigert."""
        sid = self._sitzung("stabs-agent")
        with self.drin("unternehmensarchitekt", sid):
            self.assertEqual(kern.stab_sitzung_beleg(), "marke_agent")
        self._verweigert("unternehmensarchitekt", sid, "marke_agent")

    def test_dritter_agent(self):
        for agent in ("a1-autor-1", "einheit-a-po", "a1-po", "qs-pruefer-1"):
            sid = self._sitzung(agent)
            with self.drin(agent, sid):
                self.assertEqual(kern.stab_sitzung_beleg(), "agent")
            self._verweigert(agent, sid, "agent")

    def test_ohne_und_mit_zu_langer_klausel(self):
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            for klausel in ("", "   ", "x" * (kern.KLAUSEL_MAX + 1)):
                self._verweigert(agent, sid, "klausel", klausel=klausel)
            kennung = self._antrag(f"Grenze {agent}")
            with self.drin(agent, sid, "x" * kern.KLAUSEL_MAX):
                self.ok(freigabe.erteilen(kennung, "gruender"))  # genau 200 Zeichen gehen

    def _aussen_aufrufe(self):
        """(Stelle, Zeile, ist_go, Aufruf) je Handlung an einem Außenschritt, den es nicht gibt: Hinter dem Tor ändert sich nichts."""
        return (("aussen:beginnen", "E16-14", False, lambda: aussen.beginnen_mensch("gruender", "AS-999")),
                ("aussen:beginnen_go", "E16-12", True, lambda: aussen.beginnen_mensch("gruender", "AS-999")),
                ("aussen:abschliessen", "E16-14", False, lambda: aussen.abschliessen_mensch("gruender", "AS-999", notiz="x")),
                ("aussen:ablehnen_mensch", "E16-14", False, lambda: aussen.ablehnen_mensch("gruender", "AS-999", "grund")),
                ("aussen:widerrufen", "E16-14", False, lambda: aussen.widerrufen_mensch("gruender", "AS-999", "grund")),
                ("aussen:ablegen", "E16-14", False, lambda: aussen.ablegen_mensch("gruender", "AS-999")))

    def test_aussenschritte_in_beiden_sitzungen_mit_klausel(self):
        """S-640: In der Sitzung gehen alle Handlungen an Außenschritten durch das Tor, mit Weg und Klausel in der Kette; ohne Klausel REFUSED."""
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            for stelle, zeile, ist_go, aufruf in self._aussen_aufrufe():
                with self.subTest(agent=agent, stelle=stelle), mock.patch.object(aussen, "_ist_go", return_value=ist_go):
                    self.assertEqual(handlung_weg.AUFRUFSTELLEN[stelle], zeile)
                    ab = len(self.kette())
                    with self.drin(agent, sid):
                        antwort = aufruf()
                    self.assertNotEqual(antwort.get("grund"), GRUND, antwort)
                    tor = [e for e in self.kette()[ab:] if e["art"] == "stab_sitzung.handlung"]
                    self.assertEqual([(e["wie"]["weg"], e["daten"]["stelle"], e["daten"]["zeile"], e["daten"]["klausel"]) for e in tor],
                                     [("stab_sitzung", stelle, zeile, KLAUSEL)])
                    ab = len(self.kette())
                    with self.drin(agent, sid, klausel=""):
                        self.verweigert(aufruf())
                    self.assertEqual([e for e in self.kette()[ab:] if e["art"] == "stab_sitzung.handlung"], [])

    def test_b2_verwerfen_nur_freigegebenes_ziel(self):
        """Fachreview B2: Die Sitzung verwirft keine Story, kein Feature, Epic und kein nicht freigegebenes Ziel (E16-07 nur `verwerfen.ziel_freigegeben`).
        U17g (OPL-145): Story und Feature verwirft die Sitzung seither (U17gSitzung.test_s2_*); hier gibt es S-1 nicht, ein unbekannter Eintrag bleibt verweigert."""
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            with self.drin(agent, sid):
                antwort = self.verweigert(backlog.verwerfen_mensch("gruender", "S-1", "grund"))
                self.assertEqual(antwort["daten"]["stab_sitzung"], "handlung_nicht_in_liste")

    def test_architektenweg_ohne_sitzung_bleibt_verweigert(self):
        """Der Architekt ohne Start durch den Gründer (kein `COASE_SITZUNG`, Lauf oder Dauerauftrag) bleibt am Terminal-Tor."""
        kennung = self._antrag("Ohne Sitzung")
        with self.als("unternehmensarchitekt"):
            self.verweigert(freigabe.erteilen(kennung, "gruender"))
        with self.als_sitzung("unternehmensarchitekt"):
            self.verweigert(freigabe.erteilen(kennung, "gruender"))
        with self.als("unternehmensarchitekt"), mock.patch.dict(os.environ, {"COASE_RUN": "run-9"}):
            self.verweigert(freigabe.erteilen(kennung, "gruender"))


class Rollentest(SitzungTest):
    """Kriterium kd: je Zeile von E-16 gelingt die Stab-Sitzung genau dort, wo „Stab-Sitzung“ ja sagt (Positivliste = Zeilen mit ja, Aufrufstellen)."""

    def test_opl_205_ablehnen_planung_e16_01a_rest_bleibt_terminal(self):
        """OPL-205 (S-1168): Ablehnen der Art planung hat die Zeile E16-01a (Chat-Klausel erlaubt); Erteilen einer Planung und Ablehnen der Art ziel bleiben E16-01,
        nur Terminal auf dem Weg des Architekten. Die Stab-Sitzung bleibt auf beiden Zeilen „ja“."""
        self.assertEqual(handlung_weg.zeile_fuer("freigabe.ablehnen", "planung")["id"], "E16-01a")
        for handlung, art in (("freigabe.erteilen", "planung"), ("freigabe.erteilen", "ziel"), ("freigabe.ablehnen", "ziel")):
            zeile = handlung_weg.zeile_fuer(handlung, art)
            self.assertEqual((zeile["id"], zeile["bindung"]), ("E16-01", handlung_weg.NUR_TERMINAL), (handlung, art))
        self.assertEqual(handlung_weg.AUFRUFSTELLEN["freigabe:erteilen"], "E16-01")
        self.assertIn("E16-01a", handlung_weg.STAB_SITZUNG_JA)
        self.assertIn(handlung_weg.AUFRUFSTELLEN["freigabe:ablehnen"], handlung_weg.STAB_SITZUNG_JA)

    def test_je_zeile_gegen_den_sollwert(self):
        ja = {z["id"] for z in handlung_weg.E16 if z["stab_sitzung"]}
        self.assertEqual(handlung_weg.STAB_SITZUNG_JA, ja)
        self.assertEqual({z["id"] for z in handlung_weg.E16} - ja, {"E16-15b", "E16-21"})  # S-640: jede Zeile ja; S-696: außer `vollmacht setzen`; S-1745: außer Bündel übernehmen
        stellen = {}
        for stelle, zeile in handlung_weg.AUFRUFSTELLEN.items():
            if zeile is not None:
                stellen.setdefault(zeile, []).append(stelle)
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            for zeile in handlung_weg.E16:
                # Zeilen nur mit Freigabe-Arten (E16-02, E16-03) laufen über `freigabe:erteilen`, das für alle Arten E16-01 trägt: dieselbe Spalte „ja“.
                self.assertTrue(stellen.get(zeile["id"]) or zeile["arten"], f"{zeile['id']}: Aufrufstelle oder Freigabe-Arten")
                for stelle in stellen.get(zeile["id"], []):
                    modul, funktion = stelle.split(":")
                    rahmen = SimpleNamespace(f_globals={"__name__": modul}, f_code=SimpleNamespace(co_name=funktion))
                    with self.subTest(agent=agent, zeile=zeile["id"], stelle=stelle), self.drin(agent, sid):
                        if zeile["stab_sitzung"]:
                            self.assertEqual(kern._stab_sitzung_entscheiden("gruender", rahmen), "mensch:gruender")
                        else:
                            with self.assertRaises(kern.Verweigert):
                                kern._stab_sitzung_entscheiden("gruender", rahmen)
            for stelle, zeile in handlung_weg.AUFRUFSTELLEN.items():
                if zeile is None:  # ausdrücklich nein
                    modul, funktion = stelle.split(":")
                    rahmen = SimpleNamespace(f_globals={"__name__": modul}, f_code=SimpleNamespace(co_name=funktion))
                    with self.subTest(agent=agent, stelle=stelle), self.drin(agent, sid), self.assertRaises(kern.Verweigert):
                        kern._stab_sitzung_entscheiden("gruender", rahmen)

    def test_einspielen_und_update_in_beiden_sitzungen_mit_klausel(self):
        """S-640: Die Bindung ist erfüllt (die ungültige Referenz hinter dem Tor antwortet, es ändert sich nichts), Weg und Klausel stehen in der Kette; ohne
        Klausel REFUSED."""
        aufrufe = (("einspielen:einspielen", lambda: einspielen.einspielen("--detach", "gruender")), ("sicherung:update", lambda: sicherung.update("--detach", "gruender")))
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            for stelle, aufruf in aufrufe:
                with self.subTest(agent=agent, stelle=stelle):
                    self.assertEqual(handlung_weg.AUFRUFSTELLEN[stelle], "E16-09")
                    ab = len(self.kette())
                    with self.drin(agent, sid):
                        self.nein(aufruf(), "ref_ungueltig")
                    tor = [e for e in self.kette()[ab:] if e["art"] == "stab_sitzung.handlung"]
                    self.assertEqual([(e["wie"]["weg"], e["daten"]["stelle"], e["daten"]["zeile"], e["daten"]["klausel"]) for e in tor],
                                     [("stab_sitzung", stelle, "E16-09", KLAUSEL)])
                    with self.drin(agent, sid, klausel=""):
                        self.verweigert(aufruf())

    def test_offene_sitzung_haelt_einspielen_und_update_weiter_an(self):
        """Grenze, von S-640 unberührt (Nachprüfung 0.14.0, R4-1): Hinter dem Tor verweigern beide weiter, solange eine Sitzung lebt, auch die eigene."""
        sid = self._sitzung("stabs-agent")
        # Mit der Startzeit wie aus `launcher.interaktiv`: Ohne sie gälte die Marke als abgerissen, und `einspielen` räumte sie beim Aufräumen weg.
        pfad = kern.laufzeit() / "sitzungen_aktiv" / f"{sid}.json"
        start, genau = launcher.startzeit(os.getpid())
        kern.json_schreiben(pfad, {"agent": "stabs-agent", "sitzung": sid, "launcher_pid": os.getpid(), "launcher_start": start, "launcher_start_genau": genau})
        with mock.patch.object(Path, "exists", autospec=True, side_effect=lambda p: True if p.name == ".git" else os.path.exists(p)):
            for aufruf in (lambda: einspielen.einspielen("HEAD", "gruender"), lambda: sicherung.update("", "gruender")):
                with self.drin("stabs-agent", sid), mock.patch.object(einspielen, "_ref_pruefen"):
                    antwort = self.nein(aufruf(), "update_offene_sitzung")
                self.assertEqual(antwort["daten"]["sitzungen"], [{"sitzung": sid, "agent": "stabs-agent"}])

    def test_lauf_verweigert_einspielen_und_aussen_abschliessen(self):
        """S-640, Negativtest: Mit gesetztem COASE_RUN bleibt das Tor zu, auch mit Klausel und gültiger Marke; ebenso im Lauf ohne Sitzung."""
        aufrufe = (lambda: einspielen.einspielen("--detach", "gruender"), lambda: aussen.abschliessen_mensch("gruender", "AS-999", notiz="x"))
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            for aufruf in aufrufe:
                with self.drin(agent, sid, run="run-1"):
                    self.verweigert(aufruf())
                with self.als(agent), mock.patch.dict(os.environ, {"COASE_RUN": "run-9"}):
                    self.verweigert(aufruf())


class Architektenweg(test_architektweg.WegTest, SitzungTest):
    def test_architektenweg_verweigert_einspielen_aber_nicht_die_aussenschritte(self):
        """Negativtest zu E16-09: `--als architekt` mit Wort im Chat oder Dauerauftrag bleibt bei `einspielen` und `update` `nur_gruender_terminal`. S-641: E16-14
        bindet den Weg nicht mehr; er beginnt und schließt einen Außenschritt unter dem Architekten ab (Grenzen je Grundlage: test_architektweg.py)."""
        self.erteilt()
        schritt = self.ok(self.anlegen("stabs-agent", self.story, art="werkzeug"))["id"]
        with self.architekt_sitzung():
            for befehl in (("einspielen", "--ref", "HEAD"), ("update",)):
                for grundlage in (self.chat(), self.da()):
                    with self.subTest(befehl=befehl, grundlage=grundlage[2]):
                        self.verweigert(self.firma(*befehl, *grundlage), "nur_gruender_terminal")
            self.entschieden(self.firma("aussen", "beginnen", schritt, *self.da()))
            self.entschieden(self.firma("aussen", "abschliessen", schritt, "--notiz", "x", *self.chat()))
        self.assertEqual((self.zeile(schritt)["status"], self.zeile(schritt)["bedient_von"]), ("abgeschlossen", "unternehmensarchitekt"))

    def test_sitzung_beginnt_und_schliesst_einen_echten_schritt(self):
        schritt = self.ok(self.anlegen("stabs-agent", self.story, art="werkzeug"))["id"]
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid):
            self.ok(aussen.beginnen_mensch("gruender", schritt))
        with self.drin("stabs-agent", sid):
            self.ok(aussen.abschliessen_mensch("gruender", schritt, notiz="erledigt"))
        self.assertEqual((self.zeile(schritt)["status"], self.zeile(schritt)["bedient_von"]), ("abgeschlossen", "gruender"))
        eintrag = self.letzter("aussen.abschliessen")
        self.assertEqual((eintrag["agent"], eintrag["wie"]["weg"]), ("mensch:gruender", "stab_sitzung"))


class Statisch(SitzungTest):
    def test_jede_aufrufstelle_steht_in_der_liste(self):
        """Jede Aufrufstelle von `kern.mensch_pruefen` (Modul:Funktion) steht in `AUFRUFSTELLEN`: mit einer Zeile von E-16 oder ausdrücklich als „nein“ (None)."""
        gefunden = set()
        for datei in sorted(Path(PLATTFORMEN_ORDNER).glob("*.py")):
            baum = ast.parse(datei.read_text(encoding="utf-8"))
            for funktion in ast.walk(baum):
                if isinstance(funktion, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for knoten in ast.walk(funktion):
                        if (isinstance(knoten, ast.Call) and isinstance(knoten.func, ast.Attribute) and knoten.func.attr == "mensch_pruefen"
                                and isinstance(knoten.func.value, ast.Name) and knoten.func.value.id == "kern"):
                            if funktion.name == "_nur_gruender" and datei.stem == "aussen":
                                continue  # Hilfsfunktion: die Stelle ist die öffentliche Handlung, siehe unten
                            gefunden.add(f"{datei.stem}:{funktion.name}")
                        if (datei.stem == "aussen" and isinstance(knoten, ast.Call) and isinstance(knoten.func, ast.Name) and knoten.func.id == "_nur_gruender"
                                and len(knoten.args) == 2 and isinstance(knoten.args[1], ast.Constant)):
                            gefunden.add(f"aussen:{knoten.args[1].value}")
        self.assertTrue(gefunden)
        self.assertEqual(sorted(gefunden - set(handlung_weg.AUFRUFSTELLEN)), [], "Aufrufstelle ohne Eintrag in der Positivliste")
        self.assertEqual(sorted(set(handlung_weg.AUFRUFSTELLEN) - gefunden), [], "Eintrag ohne Aufrufstelle")
        for stelle, zeile in handlung_weg.AUFRUFSTELLEN.items():
            self.assertTrue(zeile is None or zeile in handlung_weg.ZEILEN, stelle)

    def test_guard_und_kern_lesen_dieselbe_pruefung(self):
        quelle = (Path(PLATTFORMEN_ORDNER) / "guard.py").read_text(encoding="utf-8")
        self.assertIn("kern.stab_sitzung_beleg()", quelle)
        self.assertEqual(kern.SITZUNG_AGENTEN, AGENTEN)
        self.assertIn("handlung_weg.AUFRUFSTELLEN", (Path(PLATTFORMEN_ORDNER) / "kern.py").read_text(encoding="utf-8"))


class GuardEchteBefehle(GuardTest, SitzungTest):
    """F-122 M4: Echte Befehlszeilen durch die Guard-Prüfung (`guard.ausfuehren`); die Sperre kommt aus `handlung_weg`, nicht aus einer festen Liste im Guard."""

    def _frei(self, agent, sid, befehl):
        with self.drin(agent, sid):
            self.erlaubt(self.bash(befehl), befehl)

    def _gesperrt(self, agent, sid, befehl, regel):
        with self.drin(agent, sid):
            self.gesperrt(self.bash(befehl), regel, befehl)

    def test_positivliste_einspielen_und_kopierte_kennung(self):
        mit = "--mensch gruender --klausel 'Ich, Gruender, will das.'"
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            with self.subTest(agent=agent):
                self._frei(agent, sid, f"./firma freigabe erteilen A-1 {mit}")
                self._frei(agent, sid, f"./firma ziel anlegen {mit}")
                self._frei(agent, sid, f"./firma einspielen --ref HEAD {mit}")
                self._frei(agent, sid, f"./firma update {mit}")
                self._frei(agent, sid, f"./firma aussen abschliessen AS-1 --notiz x {mit}")
                self._gesperrt(agent, sid, "./firma einspielen --ref HEAD --mensch gruender", "firma_nur_mensch")  # ohne Klausel
                self._gesperrt(agent, sid, "./firma update --mensch gruender", "firma_nur_mensch")
                self._gesperrt(agent, sid, "./firma freigabe erteilen A-1 --mensch gruender", "freigabe_nur_mensch")  # ohne Klausel
        fremd = self._sitzung("stabs-agent")  # Kennung einer fremden Sitzung, kopiert
        self._gesperrt("unternehmensarchitekt", fremd, f"./firma freigabe erteilen A-1 {mit}", "freigabe_nur_mensch")
        self._gesperrt("unternehmensarchitekt", fremd, f"./firma ziel anlegen {mit}", "firma_nur_mensch")

    def test_sperre_folgt_der_tabelle(self):
        """Nimmt die Tabelle die Zeile E16-05 aus der Positivliste, sperrt der Guard `ziel anlegen`; eine Zeile mit „nein“ sperrt ohne Änderung am Guard."""
        mit = "--mensch gruender --klausel 'Ich, Gruender, will das.'"
        sid = self._sitzung("stabs-agent")
        self._frei("stabs-agent", sid, f"./firma ziel anlegen {mit}")
        with mock.patch.object(handlung_weg, "STAB_SITZUNG_JA", frozenset(handlung_weg.STAB_SITZUNG_JA - {"E16-05"})):
            self._gesperrt("stabs-agent", sid, f"./firma ziel anlegen {mit}", "firma_nur_mensch")
        with mock.patch.object(handlung_weg, "STAB_SITZUNG_JA", frozenset(handlung_weg.STAB_SITZUNG_JA - {"E16-09"})):
            self._gesperrt("stabs-agent", sid, f"./firma update {mit}", "firma_nur_mensch")
        quelle = (Path(PLATTFORMEN_ORDNER) / "guard.py").read_text(encoding="utf-8")
        self.assertNotIn('("einspielen", "update")', quelle)


class CliFreigabeKlausel(SitzungTest):
    """S-387 (F-122 M5): `cli.main` in einer gültigen Stab-Sitzung. `freigabe erteilen` und `ablehnen` nehmen `--klausel` an und reichen sie an die Prüfung weiter."""

    def _main(self, agent, sid, *argumente):
        with self.drin(agent, sid, klausel=""), mock.patch("sys.stdout", new_callable=io.StringIO) as aus:
            code = cli.main(list(argumente))
        return code, aus.getvalue()

    def _weg(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT status, weg FROM freigaben WHERE id = ?", (kennung,)).fetchone())

    def test_erteilen_mit_klausel_speichert_stab_sitzung(self):
        for agent in AGENTEN:
            with self.subTest(agent=agent):
                kennung, sid = self._antrag(f"Cli erteilen {agent}"), self._sitzung(agent)
                code, text = self._main(agent, sid, "freigabe", "erteilen", kennung, "--mensch", "gruender", "--klausel", KLAUSEL)
                self.assertEqual(code, 0, text)
                self.assertEqual(self._weg(kennung)["weg"], "stab_sitzung")

    def test_ablehnen_mit_klausel(self):
        kennung, sid = self._antrag("Cli ablehnen"), self._sitzung("stabs-agent")
        code, text = self._main("stabs-agent", sid, "freigabe", "ablehnen", kennung, "--mensch", "gruender", "--klausel", KLAUSEL, "--grund", "nein")
        self.assertEqual(code, 0, text)
        self.assertEqual(self._weg(kennung)["weg"], "stab_sitzung")
        self.assertNotEqual(self._weg(kennung)["status"], "offen")

    def test_ohne_und_mit_zu_langer_klausel_refused(self):
        sid = self._sitzung("stabs-agent")
        for klausel in ([], ["--klausel", "x" * (kern.KLAUSEL_MAX + 1)]):
            kennung = self._antrag(f"Cli neg {len(klausel)}")
            code, text = self._main("stabs-agent", sid, "freigabe", "erteilen", kennung, "--mensch", "gruender", *klausel)
            self.assertEqual(code, 1, text)
            self.assertIn("REFUSED", text)
            self.assertEqual(self._weg(kennung)["status"], "offen")


class GuardBefehle(SitzungTest):
    """Der Guard lässt den Befehl aus der Sitzung nur mit `--mensch gruender` und Klausel durch, seit S-640 auch `einspielen` und `update`."""

    def test_bedingung_der_sitzung_im_guard(self):
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            with self.drin(agent, sid):
                pruefung = guard.Pruefung.__new__(guard.Pruefung)
                self.assertTrue(pruefung._stab_sitzung("freigabe", ["freigabe", "erteilen", "A-1", "--mensch", "gruender", "--klausel", "Ja"]))
                self.assertTrue(pruefung._stab_sitzung("freigabe", ["freigabe", "erteilen", "A-1", "--mensch=gruender", "--klausel=Ja"]))
                self.assertFalse(pruefung._stab_sitzung("freigabe", ["freigabe", "erteilen", "A-1", "--mensch", "gruender"]))
                self.assertFalse(pruefung._stab_sitzung("freigabe", ["freigabe", "erteilen", "A-1", "--mensch", "sparring", "--klausel", "Ja"]))
                self.assertFalse(pruefung._stab_sitzung("freigabe", ["freigabe", "erteilen", "A-1", "--mensch", "gruender", "--klausel", "x" * 201]))
                self.assertTrue(pruefung._stab_sitzung("einspielen", ["einspielen", "--mensch", "gruender", "--klausel", "Ja"]))
                self.assertTrue(pruefung._stab_sitzung("update", ["update", "--mensch", "gruender", "--klausel", "Ja"]))
                self.assertFalse(pruefung._stab_sitzung("einspielen", ["einspielen", "--mensch", "gruender"]))
                self.assertFalse(pruefung._stab_sitzung("update", ["update", "--mensch", "gruender"]))
                self.assertFalse(pruefung._stab_sitzung("freigabe", ["freigabe", "erteilen", "A-1", "--mensch", "gruender", "--klausel", guard.DYN + "x"]))
        fremd = self._sitzung("stabs-agent")
        with self.drin("unternehmensarchitekt", fremd):
            pruefung = guard.Pruefung.__new__(guard.Pruefung)
            self.assertFalse(pruefung._stab_sitzung("freigabe", ["freigabe", "erteilen", "A-1", "--mensch", "gruender", "--klausel", "Ja"]))


# --- U17g (Richtung des Gründers 13.12.: „bitte die Rechtetabelle anpassen“; OPL-145: „gewollt (Stab darf Stories/Features verwerfen)“) -----------------
# E16-16: `story fortsetzen` in der Sitzung; E16-07: Story und Feature verwerfen in der Sitzung. Am alten Stand verweigert die Sitzung beides mit
# `nur_mensch_im_eigenen_terminal` (AUFRUFSTELLEN None bzw. B2), darum ist jeder Positivfall dort rot; die Negativfälle prüfen dazu die neue Zeile.
HINWEIS = "Nimm zuerst den Prüflauf der letzten Runde."


class U17gSitzung(test_architektweg.WegTest, SitzungTest):
    def zu(self, antwort):
        """Die Weigerung des Terminal-Tors (`SitzungTest.verweigert`; `WegTest.verweigert` prüft die Ausgabe der CLI)."""
        return SitzungTest.verweigert(self, antwort)

    def angehalten(self, story):
        """Halt B wie vom Takt gemeldet: die Marke `umsetzung::<S>` mit dem aktuellen Zustand (`backlog.halt`: ohne_wirkung)."""
        with kern.transaktion() as db:
            zustand = backlog.zustand(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 1, 1)", (f"umsetzung::{story}", zustand))
        return story

    def tor(self, ab):
        return [(e["wie"]["weg"], e["daten"]["stelle"], e["daten"]["zeile"], e["daten"]["klausel"]) for e in self.kette()[ab:] if e["art"] == "stab_sitzung.handlung"]

    def fortsetzungen(self, story):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT von, grund FROM fortsetzungen WHERE story = ? ORDER BY rowid", (story,))]

    def status(self, kennung):
        return self.eintrag(kennung)["status"]

    # k1, k6: fortsetzen
    def test_s1_fortsetzen_in_beiden_sitzungen_mit_beleg_und_klausel(self):
        for agent in AGENTEN:
            with self.subTest(agent=agent):
                story = self.angehalten(self.story if agent == AGENTEN[0] else self.story_bereit())
                sid = self._sitzung(agent)
                ab = len(self.kette())
                with self.drin(agent, sid):
                    antwort = self.ok(backlog.fortsetzen_mensch("gruender", story, HINWEIS))
                self.assertEqual(antwort["halt"], ["ohne_wirkung"])
                self.assertEqual(self.tor(ab), [("stab_sitzung", "backlog:fortsetzen_mensch", "E16-16", KLAUSEL)])
                self.assertEqual(self.fortsetzungen(story), [{"von": "mensch:gruender", "grund": HINWEIS}])
                eintrag = self.letzter("backlog.fortsetzen_mensch")
                self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["wie"]["weg"]), ("DECIDED", "mensch:gruender", "stab_sitzung"))
                self.assertNotIn(HINWEIS, str(eintrag), "der Hinweis steht nur in `fortsetzungen`, nicht in der Kette")
                self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s1_negativ_fortsetzen_ohne_klausel_ohne_beleg_und_im_lauf(self):
        self.assertEqual(handlung_weg.AUFRUFSTELLEN["backlog:fortsetzen_mensch"], "E16-16")
        story = self.angehalten(self.story)
        sid = self._sitzung("stabs-agent")
        for klausel in ("", "   ", "x" * (kern.KLAUSEL_MAX + 1)):
            with self.subTest(klausel=klausel[:5]), self.drin("stabs-agent", sid, klausel=klausel):
                self.zu(backlog.fortsetzen_mensch("gruender", story, HINWEIS))
        with self.drin("stabs-agent", sid, run="run-1"):
            self.zu(backlog.fortsetzen_mensch("gruender", story, HINWEIS))
        for ohne in (self._sitzung("stabs-agent", marke=False), self._sitzung("stabs-agent", kette=False), self._sitzung("stabs-agent", pid=2 ** 22 + 11)):
            with self.drin("stabs-agent", ohne):
                self.zu(backlog.fortsetzen_mensch("gruender", story, HINWEIS))
        with self.drin("stabs-agent", sid):
            self.zu(backlog.fortsetzen_mensch("sparring", story, HINWEIS))
        with self.als("stabs-agent"):  # ein Lauf ohne Sitzung
            self.zu(backlog.fortsetzen_mensch("gruender", story, HINWEIS))
        self.assertEqual(self.fortsetzungen(story), [])

    def test_s1_fortsetzen_mit_denselben_sperren_wie_im_terminal(self):
        """Die Sitzung setzt nur fort, was angehalten ist: nicht angehalten verweigert wie im Terminal, ohne Hinweis `pflichtfeld_leer:grund`."""
        self.assertIn("E16-16", handlung_weg.STAB_SITZUNG_JA)
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid):
            self.nein(backlog.fortsetzen_mensch("gruender", self.story, HINWEIS), "nicht_angehalten")
            self.nein(backlog.fortsetzen_mensch("gruender", self.story, ""), "pflichtfeld_leer:grund")
        with self.als(None):
            self.nein(backlog.fortsetzen_mensch("gruender", self.story, HINWEIS), "nicht_angehalten")

    def test_s1_negativ_architektenweg_aus_der_sitzung_verweigert(self):
        """Der Weg des Architekten (`--als architekt`) geht aus keiner Sitzung der Firma, auch nicht mit E16-16 (Bindung `architektenweg`, wie vorher)."""
        self.assertEqual(handlung_weg.ZEILEN["E16-16"]["bindung"], handlung_weg.ARCHITEKTENWEG)
        story = self.angehalten(self.story)
        self.erteilt()
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            with self.subTest(agent=agent), self.drin(agent, sid), mock.patch.dict(os.environ, {"CLAUDECODE": "1"}):
                for grundlage in (self.da(), self.chat()):
                    self.verweigert(self.firma("story", "fortsetzen", story, "--grund", HINWEIS, *grundlage), "architekt_nur_ausserhalb_der_firma")
        self.assertEqual(self.fortsetzungen(story), [])

    # k2, k6: verwerfen
    def test_s2_verwerfen_story_und_feature_mit_beleg_und_klausel(self):
        for agent in AGENTEN:
            with self.subTest(agent=agent):
                story = self.story_bereit()
                feature = self.feature_bereit()
                sid = self._sitzung(agent)
                for kennung, ebene in ((story, "story"), (feature, "feature")):
                    ab = len(self.kette())
                    with self.drin(agent, sid):
                        antwort = self.ok(backlog.verwerfen_mensch("gruender", kennung, "neu geschnitten"))
                    self.assertEqual((antwort["eintrag"], antwort["status"]), (kennung, "verworfen"))
                    self.assertEqual(self.tor(ab), [("stab_sitzung", "backlog:verwerfen_mensch", "E16-07", KLAUSEL)])
                    self.assertEqual(self.status(kennung), "verworfen", ebene)
                    eintrag = self.letzter("backlog.verwerfen_mensch")
                    self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["wie"]["weg"]), ("DECIDED", "mensch:gruender", "stab_sitzung"))
                self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s2_verwerfen_in_der_sitzung_mit_den_folgen_des_terminals(self):
        """Dieselben Prüfungen und dieselbe Wirkung wie im Terminal (`_verwerfen_pruefen`, `_verwerfen`): eltern_ohne_abgenommene und die Feature-Wache."""
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        sid = self._sitzung("stabs-agent")
        with mock.patch.object(backlog, "_verwerfen_pruefen", wraps=backlog._verwerfen_pruefen) as pruefen, \
                mock.patch.object(backlog, "_verwerfen", wraps=backlog._verwerfen) as wirken, self.drin("stabs-agent", sid):
            antwort = self.ok(backlog.verwerfen_mensch("gruender", story, "neu geschnitten"))
        self.assertEqual((pruefen.call_count, wirken.call_count), (1, 1))
        self.assertEqual(antwort["eltern_ohne_abgenommene"], [feature])
        self.assertIn(f"./firma verwerfen {feature}", antwort["hinweis_wache"])
        self.assertEqual(self.status(feature), "bereit")

    def test_s2_verwerfen_zielkriterium_ohne_traeger_wie_im_terminal(self):
        self.assertEqual(handlung_weg.zeile_fuer("verwerfen.story")["id"], "E16-07")
        story = self.story_bereit()
        sid = self._sitzung("stabs-agent")
        with mock.patch.object(backlog, "zielkriterien_ohne_traeger", return_value=["Z-1:k1"]):
            with self.drin("stabs-agent", sid):
                antwort = self.nein(backlog.verwerfen_mensch("gruender", story, "neu geschnitten"), "zielkriterium_ohne_traeger")
            with self.als(None):
                im_terminal = self.nein(backlog.verwerfen_mensch("gruender", story, "neu geschnitten"), "zielkriterium_ohne_traeger")
        self.assertEqual(antwort["daten"], im_terminal["daten"])
        self.assertEqual(self.status(story), "bereit")

    def test_s2_negativ_verwerfen_ohne_klausel_ohne_beleg_und_im_lauf(self):
        self.assertEqual(handlung_weg.zeile_fuer("verwerfen.feature")["id"], "E16-07")
        story, feature = self.story_bereit(), self.feature_bereit()
        sid = self._sitzung("stabs-agent")
        for kennung in (story, feature):
            with self.subTest(kennung=kennung):
                with self.drin("stabs-agent", sid, klausel=""):
                    self.zu(backlog.verwerfen_mensch("gruender", kennung, "grund"))
                with self.drin("stabs-agent", sid, run="run-1"):
                    self.zu(backlog.verwerfen_mensch("gruender", kennung, "grund"))
                with self.drin("stabs-agent", self._sitzung("stabs-agent", marke=False)):
                    self.zu(backlog.verwerfen_mensch("gruender", kennung, "grund"))
                with self.als("stabs-agent"):
                    self.zu(backlog.verwerfen_mensch("gruender", kennung, "grund"))
                self.assertEqual(self.status(kennung), "bereit")

    def test_s2_negativ_epic_und_nicht_freigegebenes_ziel_bleiben_dem_terminal(self):
        """F3 (b), (c): Epics bleiben gesperrt, für Ziele gilt die Regel von B2 unverändert; abgenommen verweigert wie im Terminal `status_falsch`."""
        self.assertIn("verwerfen.story", handlung_weg.ZEILEN["E16-07"]["intern"])
        story = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid):
            self.nein(backlog.verwerfen_mensch("gruender", story, "grund"), "status_falsch")
        with self.als(None):
            self.nein(backlog.verwerfen_mensch("gruender", story, "grund"), "status_falsch")
        ziel = self.eintrag(self.eintrag(self.story)["parent"])["parent"]
        with self.als(None):
            epic = self.ok(backlog.epic_anlegen_mensch("gruender", ziel, "Epic", "Nutzer", "Nutzen", "Lücke", "hoch",
                                                       [{"schluessel": "e1", "messbar": "Es ist messbar", "pruefart": "urteil"}]))["id"]
        for kennung in (epic, ziel):
            with self.subTest(kennung=kennung), self.drin("stabs-agent", sid):
                antwort = self.zu(backlog.verwerfen_mensch("gruender", kennung, "grund"))
                self.assertEqual(antwort["daten"]["stab_sitzung"], "handlung_nicht_in_liste")
            self.assertNotEqual(self.status(kennung), "verworfen")

    def test_s2_negativ_ohne_zeile_in_der_liste_verweigert(self):
        """Die Sitzung liest die Tabelle: Steht E16-07 nicht in `STAB_SITZUNG_JA`, verwirft sie weder Story noch Feature."""
        story = self.story_bereit()
        sid = self._sitzung("stabs-agent")
        self.assertTrue(backlog._stab_sitzung_verwirft({"ebene": "story", "status": "bereit"}))
        with mock.patch.object(handlung_weg, "STAB_SITZUNG_JA", frozenset(handlung_weg.STAB_SITZUNG_JA - {"E16-07"})):
            self.assertFalse(backlog._stab_sitzung_verwirft({"ebene": "story", "status": "bereit"}))
            with self.drin("stabs-agent", sid):
                self.zu(backlog.verwerfen_mensch("gruender", story, "grund"))
        self.assertEqual(self.status(story), "bereit")


class U17gGuard(GuardTest, SitzungTest):
    """k3: Der Guard braucht für `./firma story fortsetzen` keinen eigenen Durchlass. Er liest die Tabelle (`handlung_weg.zeile_fuer`, `STAB_SITZUNG_JA`):
    Mit `--mensch gruender` und Klausel geht der Befehl in der Sitzung durch, ohne Klausel und ohne E16-16 in der Positivliste sperrt er."""
    MIT = "--mensch gruender --klausel 'Ich, Gruender, will das.'"

    def test_s3_fortsetzen_und_verwerfen_aus_der_sitzung(self):
        self.assertIs(handlung_weg.zeile_fuer("story.fortsetzen"), handlung_weg.ZEILEN["E16-16"])
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            with self.subTest(agent=agent), self.drin(agent, sid):
                for befehl in (f"./firma story fortsetzen S-1 --grund 'Hinweis' {self.MIT}", f"./firma verwerfen S-1 --grund x {self.MIT}",
                               f"./firma verwerfen F-1 --grund x {self.MIT}"):
                    self.erlaubt(self.bash(befehl), befehl)
                for befehl in ("./firma story fortsetzen S-1 --grund 'Hinweis' --mensch gruender", "./firma verwerfen F-1 --grund x --mensch gruender"):
                    self.gesperrt(self.bash(befehl), "firma_nur_mensch", befehl)

    def test_s3_negativ_sperre_folgt_der_tabelle(self):
        sid = self._sitzung("stabs-agent")
        befehl = f"./firma story fortsetzen S-1 --grund 'Hinweis' {self.MIT}"
        with mock.patch.object(handlung_weg, "STAB_SITZUNG_JA", frozenset(handlung_weg.STAB_SITZUNG_JA - {"E16-16"})), self.drin("stabs-agent", sid):
            self.gesperrt(self.bash(befehl), "firma_nur_mensch", befehl)
        with self.drin("stabs-agent", sid, run="run-1"):
            self.gesperrt(self.bash(befehl), "firma_nur_mensch", befehl)
        with self.drin("stabs-agent", sid):
            self.gesperrt(self.bash(f"./firma story fortsetzen S-1 --grund x --als architekt --dauerauftrag DA-1 {self.MIT}"), "firma_als_architekt")


class U17gRegel(SitzungTest):
    """k4: Regel des Profils stab und Mandat des Stabs nennen beide Wege der Sitzung; kein Satz lässt die Hinweise bei Gruender. k5: Entscheidungseintrag."""
    REGEL = "Stab-Sitzung (U17g)"
    TEILE = ("Hinweise an den nächsten T-UT selbst", "`./firma story fortsetzen <S> --grund '…' --mensch gruender --klausel '…'`",
             "`./firma verwerfen <S-n|F-n> --grund '…' --mensch gruender --klausel '…'`", "die Klausel ist sein Wort", "dieselben Sperren",
             "ein Epic oder ein nicht freigegebenes Ziel verwirfst du nie", "im Lauf geht beides nicht")

    def test_s4_regel_im_profil_stab(self):
        """Der Absatz steht in der Regel „Aufträge an Teams (U17f)“, weil die Agentendatei höchstens `erzeugen.MAX_ZEILEN_AGENT` Zeilen hat."""
        import profile
        from hilfe import kleines_modell
        treffer = [r for r in profile.PROFILE["stab"]["regeln"] if self.REGEL in r]
        self.assertEqual(len(treffer), 1)
        self.assertTrue(treffer[0].startswith("Aufträge an Teams (U17f)"))
        for teil in self.TEILE:
            with self.subTest(teil=teil):
                self.assertIn(teil, treffer[0].split(self.REGEL, 1)[1])
        self.assertEqual(sorted(n for n, p in profile.PROFILE.items() if any(self.REGEL in r for r in p["regeln"])), ["stab"])
        m = kleines_modell()
        agent = next(a for a in m["agents"] if a["id"] == kern.STAB_AGENT)
        blueprint = next(b for b in m["blueprints"] if b["id"] == "stabs-agent")
        self.assertIn(f"- {treffer[0]}\n", profile.agentendatei(agent, blueprint, m))

    def test_s4_negativ_kein_satz_laesst_die_hinweise_bei_gruender(self):
        import profile
        mandat = (Path(PLATTFORMEN_ORDNER).parent / "mandates" / "stabs-agent.md").read_text(encoding="utf-8")
        for text in (*profile.PROFILE["stab"]["regeln"], mandat):
            for satz in ("Hinweise bleiben bei Gruender", "Hinweise gibt Gruender", "verwirft nur Gruender"):
                self.assertNotIn(satz, text)
        self.assertNotIn("Bash(./firma verwerfen:*)", profile.PROFILE["stab"]["bash"], "kein neues Muster im Lauf")

    def test_s4_mandat_des_stabs(self):
        mandat = (Path(PLATTFORMEN_ORDNER).parent / "mandates" / "stabs-agent.md").read_text(encoding="utf-8")
        for teil in ("Stab-Sitzung des Gründers (U17g", "„bitte die Rechtetabelle anpassen“", "`./firma story fortsetzen <S-n> --grund \"…\" --mensch gruender",
                     "(Zeile E16-16)", "`./firma verwerfen <S-n|F-n> --grund \"…\" --mensch gruender --klausel \"…\"`", "(Zeile E16-07)",
                     "Epics, nicht freigegebene Ziele und jeder Lauf bleiben", "ohne Schalter"):
            with self.subTest(teil=teil):
                self.assertIn(teil, mandat)


# --- U17j (Befund medium der blinden Prüfung von U17g): `fortsetzen_k9` bindet die Stab-Sitzung wie den Weg des Architekten -----------------------------
# Am alten Stand setzt die Sitzung bei eingeschaltetem Schalter ohne Änderung fort (`gebunden` nannte nur Sparring und Architekt); darum ist jeder Fall rot.


class U17jSitzung(test_architektweg.WegTest, SitzungTest):
    def an_k9(self):
        with self.als(None):
            antwort = backlog.k9_einschalten_mensch("gruender", backlog.FORTSETZEN_SCHALTER, "Probe U17j")
        self.assertEqual(antwort["status"], "DECIDED", antwort)
        self.assertTrue(backlog.schalter_an(backlog.FORTSETZEN_SCHALTER))

    def test_s2_k9_bindet_die_sitzung_wie_den_architektenweg(self):
        """k2: Mit `fortsetzen_k9` verweigert die Sitzung `fortsetzen_ohne_aenderung` mit denselben Angaben wie für eine gebundene Rolle
        (`backlog.aenderung_pruefen`); es entsteht keine Fortsetzung und kein Nachweis der Fortsetzung."""
        story = U17gSitzung.angehalten(self, self.story)
        self.an_k9()
        for agent in AGENTEN:
            sid = self._sitzung(agent)
            with self.subTest(agent=agent), mock.patch.object(backlog, "aenderung_pruefen", wraps=backlog.aenderung_pruefen) as bindung:
                ab = len(self.kette())
                with self.drin(agent, sid):
                    antwort = self.nein(backlog.fortsetzen_mensch("gruender", story, HINWEIS), "fortsetzen_ohne_aenderung")
                self.assertEqual(bindung.call_count, 1, "dieselbe Prüfung wie auf dem Architektenweg")
                self.assertEqual([e for e in self.kette()[ab:] if e["art"] == "backlog.fortsetzen_mensch" and e["ergebnis"] == "DECIDED"], [])
        with self.als(None):
            gebunden = self.nein(backlog.fortsetzen_mensch("sparring", story, HINWEIS), "fortsetzen_ohne_aenderung")
        self.assertEqual(antwort["daten"], gebunden["daten"])
        self.assertEqual(U17gSitzung.fortsetzungen(self, story), [])

    def test_s2_negativ_ohne_schalter_und_im_terminal_ungebunden(self):
        """Gegenprobe: Ausgeschaltet bindet nichts (die Sitzung setzt fort wie in U17g); Gruender im eigenen Terminal bindet die Sperre auch eingeschaltet nicht (E2)."""
        story = U17gSitzung.angehalten(self, self.story)
        sid = self._sitzung("stabs-agent")
        with mock.patch.object(backlog, "aenderung_pruefen", wraps=backlog.aenderung_pruefen) as bindung:
            with self.drin("stabs-agent", sid):
                self.ok(backlog.fortsetzen_mensch("gruender", story, HINWEIS))
            self.assertEqual(bindung.call_count, 0)
            zweite = U17gSitzung.angehalten(self, self.story_bereit())
            self.an_k9()
            with self.als(None):
                self.ok(backlog.fortsetzen_mensch("gruender", zweite, HINWEIS))
            self.assertEqual(bindung.call_count, 0)
        self.assertEqual(U17gSitzung.fortsetzungen(self, zweite), [{"von": "mensch:gruender", "grund": HINWEIS}])



# --- U17s (Gruender 14.12. per Klick „Tore mit Dauerwort“, Vereinbarungen Abschnitt 8.4; Entscheidung des Architekten 14.12.) ---------------------------------
# Das Dauerwort prüft der Code, und es wird ehrlich gebucht. Am alten Stand kennt die Plattform kein Dauerwort: Jede Handlung mit einer solchen Klausel geht
# durch, soweit die Stab-Sitzung sie heute schon erlaubt (E16-01, -04, -05, -09, -12, -13), und die Kette bucht sie wie ein Wort Gruenders im Einzelfall (Beleg
# tty, kein `wie.beleg`). Darum ist jeder Negativfall dort grün statt verweigert, jeder Buchungsfall rot (`wie.beleg` fehlt), und `kern.DAUERWORT_PRAEFIX`,
# `kern.ist_dauerwort`, `kern._dauerwort_stelle_pruefen`, `kern.dauerwort_cli_pruefen` fehlen (AttributeError). Der Präfix steht hier als Text, nicht aus kern
# gelesen, damit die Datei am alten Stand lädt.
PRAEFIX = "Dauerwort Gruender 14.12. (Vereinbarungen Abschnitt 8.4):"
DAUERWORT = f"{PRAEFIX} Folge aus der Zustimmung des E-PO und der Entscheidung des Architekten."
GRUND_DW = "dauerwort_ausserhalb_8_4"


class U17sTest(test_architektweg.WegTest, SitzungTest):
    def setUp(self):
        super().setUp()
        self.addCleanup(kern.stab_klausel_setzen, "")  # die Klausel ist eine Kontextvariable; kein Dauerwort bleibt für den nächsten Test stehen

    @contextmanager
    def mit_dauerwort(self, agent=kern.STAB_AGENT, sid=None):
        """Ein Aufruf aus der Stab-Sitzung mit Dauerwort als Klausel; danach ist die Klausel wieder leer."""
        try:
            with self.drin(agent, sid or self._sitzung(agent), klausel=DAUERWORT):
                yield
        finally:
            kern.stab_klausel_setzen("")

    def zu(self, antwort, grund=GRUND_DW):
        self.nein(antwort, grund)
        self.assertIn("Gruenders eigenes Wort", antwort["daten"]["ersatz"], "der Ersatztext verweist auf Gruenders eigenes Wort")
        return antwort

    def kriterium_freigabe(self):
        """Story mit Antrag „ersetzen“ an s1 und Zustimmung des E-PO: die Freigabe der Art kriterium bei Gruender (Muster test_kriterien)."""
        story = self.story_bereit()
        with self.als("a1-po"):
            antrag = self.ok(backlog.kriterium_aendern_beantragen(story, "s1", "Ladezeit unter 2 s", "zahl", "Urteil war nicht messbar"))["id"]
        with self.als("einheit-a-po"):
            kennung = self.ok(backlog.kriterium_zustimmen(antrag))["freigabe"]
        return story, antrag, kennung

    def freigabe_der_art(self, art):
        """Eine offene Freigabe der Art `art` (der Gegenstand zählt nicht: das Dauerwort verweigert vor jeder Prüfung des Gegenstands und jeder Wirkung)."""
        with kern.transaktion() as db:
            return freigabe.antrag_einfuegen(db, art, {"probe": art}, f"Probe {art} {uuid.uuid4()}", "w", "r", "r", "n", "unternehmensarchitekt")

    def freigabe_status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM freigaben WHERE id = ?", (kennung,)).fetchone()["status"]

    def version(self, story, schluessel="s1"):
        with kern.lesen() as db:
            return next(k for k in backlog._kriterien_aktuell(db, story) if k["schluessel"] == schluessel)["version"]

    def neu(self, ab, art=None):
        return [e for e in self.kette()[ab:] if art is None or e["art"] == art]


class U17sDauerwort(U17sTest):
    # k1: Erkennen
    def test_s1_praefix_als_konstante_an_einer_stelle(self):
        self.assertEqual(kern.DAUERWORT_PRAEFIX, PRAEFIX)
        quellen = {p.name: p.read_text(encoding="utf-8") for p in Path(PLATTFORMEN_ORDNER).glob("*.py")}
        self.assertEqual(sorted(n for n, t in quellen.items() if PRAEFIX in t), ["kern.py", "profile.py"],
                         "im Code nur die Konstante; profile.py trägt den Text für den Agenten")
        self.assertEqual(quellen["kern.py"].count(PRAEFIX), 1, "eine Stelle")
        self.assertIn("vereinbarungen-arbeitsweise.md, Abschnitt 8, Punkt 4", quellen["kern.py"], "mit Quelle")
        import profile
        self.assertIn(kern.DAUERWORT_PRAEFIX, " ".join(profile.PROFILE["stab"]["regeln"]), "der Agententext nennt genau diesen Präfix")

    def test_s1_erkennen_nur_mit_dem_festen_praefix(self):
        for klausel in (DAUERWORT, PRAEFIX, f"  {DAUERWORT}", f"{PRAEFIX}x"):
            with self.subTest(klausel=klausel[:40]):
                self.assertTrue(kern.ist_dauerwort(klausel))
        for klausel in (KLAUSEL, "", "Dauerwort Gruender 14.12.", PRAEFIX[:-1], f"Bitte: {DAUERWORT}", "dauerwort gruender 14.12. (vereinbarungen abschnitt 8.4): x",
                        None, 1, ["x"]):
            with self.subTest(klausel=str(klausel)[:40]):
                self.assertFalse(kern.ist_dauerwort(klausel))

    # k2 (a): Kriterium an einer Story nach Zustimmung des E-PO
    def test_s2a_kriterium_an_story_nach_zustimmung_e_po(self):
        story, antrag, kennung = self.kriterium_freigabe()
        ab = len(self.kette())
        with self.mit_dauerwort():
            self.ok(freigabe.erteilen(kennung, "gruender"))
        self.assertEqual((self.freigabe_status(kennung), self.version(story)), ("erteilt", 2))
        tor = self.neu(ab, "stab_sitzung.handlung")
        self.assertEqual([(e["daten"]["stelle"], e["daten"]["zeile"], e["daten"]["klausel"], e["daten"]["dauerwort"]) for e in tor],
                         [("freigabe:erteilen", "E16-01", DAUERWORT, kern.DAUERWORT_BELEG)])
        erteilt = self.neu(ab, "freigabe.erteilen")
        self.assertEqual([(e["ergebnis"], e["wie"]["beleg"], e["wie"]["weg"]) for e in erteilt], [("DECIDED", "dauerwort_8_4", "stab_sitzung")])
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s2a_negativ_kriterium_am_feature_oder_ohne_zustimmung_e_po(self):
        for fall, feld in (("nur_story", "eintrag"), ("ohne_zustimmung_e_po", "e_po"), ("antrag_fehlt", "freigabe")):
            with self.subTest(fall=fall):
                story, antrag, kennung = self.kriterium_freigabe()
                with kern.transaktion() as db:
                    wert = self.eintrag(story)["parent"] if feld == "eintrag" else ""
                    db.execute(f"UPDATE kriterium_antraege SET {feld} = ? WHERE id = ?", (wert, antrag))
                with self.mit_dauerwort():
                    antwort = self.zu(freigabe.erteilen(kennung, "gruender"))
                self.assertEqual((antwort["daten"]["fall"], antwort["daten"]["art"]), (fall, "kriterium"))
                self.assertEqual((self.freigabe_status(kennung), self.version(story)), ("offen", 1), "nichts gewirkt")

    def test_s2a_negativ_freigaben_ziel_budget_planung_und_ablehnen(self):
        for art in ("ziel", "budget", "planung", "kosten", "organisation", "rahmen", "regel", "aktion"):
            with self.subTest(art=art):
                kennung = self.freigabe_der_art(art)
                with self.mit_dauerwort():
                    antwort = self.zu(freigabe.erteilen(kennung, "gruender"))
                self.assertEqual((antwort["daten"]["fall"], antwort["daten"]["art"]), ("art", art))
                self.assertEqual(self.freigabe_status(kennung), "offen")
        story, antrag, kennung = self.kriterium_freigabe()
        with self.mit_dauerwort():
            antwort = self.zu(freigabe.ablehnen(kennung, "gruender", "nein"))
        self.assertEqual(antwort["daten"]["handlung"], "freigabe:ablehnen")
        self.assertEqual(self.freigabe_status(kennung), "offen")

    # k2 (b): story fortsetzen
    def test_s2b_story_fortsetzen_mit_dauerwort(self):
        story = U17gSitzung.angehalten(self, self.story)
        ab = len(self.kette())
        with self.mit_dauerwort():
            self.ok(backlog.fortsetzen_mensch("gruender", story, HINWEIS))
        self.assertEqual(U17gSitzung.fortsetzungen(self, story), [{"von": "mensch:gruender", "grund": HINWEIS}])
        self.assertEqual([e["wie"]["beleg"] for e in self.neu(ab, "backlog.fortsetzen_mensch")], ["dauerwort_8_4"])

    # k2 (c): Verwerfen als Folge
    def test_s2c_verwerfen_eines_features_als_folge(self):
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        with self.drin(kern.STAB_AGENT, self._sitzung(kern.STAB_AGENT)):  # das erste Verwerfen auf Gruenders Wort im Einzelfall
            self.ok(backlog.verwerfen_mensch("gruender", story, "neu geschnitten"))
        ab = len(self.kette())
        with self.mit_dauerwort():
            antwort = self.ok(backlog.verwerfen_mensch("gruender", feature, "Folge der Verwerfung"))
        self.assertEqual((antwort["eintrag"], self.eintrag(feature)["status"]), (feature, "verworfen"))
        self.assertEqual([e["wie"]["beleg"] for e in self.neu(ab, "backlog.verwerfen_mensch")], ["dauerwort_8_4"])
        leer = self.feature_bereit()  # ein Feature, das nie eine Story hatte
        with self.mit_dauerwort():
            self.ok(backlog.verwerfen_mensch("gruender", leer, "Folge"))
        self.assertEqual(self.eintrag(leer)["status"], "verworfen")

    def test_s2c_negativ_verwerfen_einer_story_und_eines_features_mit_story(self):
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        with self.mit_dauerwort():
            self.assertEqual(self.zu(backlog.verwerfen_mensch("gruender", story, "x"))["daten"]["fall"], "nur_feature")
        with self.mit_dauerwort():
            antwort = self.zu(backlog.verwerfen_mensch("gruender", feature, "x"))
        self.assertEqual((antwort["daten"]["fall"], antwort["daten"]["stories"]), ("feature_mit_story", [story]))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
        with self.mit_dauerwort():
            self.assertEqual(self.zu(backlog.verwerfen_mensch("gruender", feature, "x"))["daten"]["fall"], "feature_mit_story")
        ziel = self.eintrag(feature)["parent"]
        with self.mit_dauerwort():
            self.assertEqual(self.zu(backlog.verwerfen_mensch("gruender", ziel, "x"))["daten"]["fall"], "nur_feature")
        self.assertEqual((self.eintrag(story)["status"], self.eintrag(feature)["status"]), ("abgenommen", "bereit"))

    # k2: jede andere Handlung, auch ohne Prüfung eines Menschen und in Gruenders Terminal
    def test_s2_negativ_einspielen_go_vorab_dauerauftrag_und_ziel_ueber_die_cli(self):
        kennung = self.freigabe_der_art("ziel")
        befehle = (("einspielen", "--ref=--detach"), ("update",), ("planung", "go-vorab", "PL-0", "--grund", "x"),
                   ("dauerauftrag", "erteilen", "--umfang", "verwerfen"), ("ziel", "anlegen"), ("freigabe", "erteilen", kennung),
                   ("plan", "einheit", "A", "betrieb", "10"))
        sid = self._sitzung(kern.STAB_AGENT)
        for befehl in befehle:
            with self.subTest(befehl=befehl):
                with self.drin(kern.STAB_AGENT, sid, klausel=""):
                    self.verweigert(self.firma(*befehl, "--mensch", "gruender", "--klausel", DAUERWORT), GRUND_DW)
        self.assertEqual(self.freigabe_status(kennung), "offen")
        with self.drin(kern.STAB_AGENT, sid):
            self.nein(einspielen.einspielen("--detach", "gruender"), "ref_ungueltig")  # Gegenprobe: mit Gruenders Satz wie bisher
        with self.mit_dauerwort(sid=sid):
            self.zu(einspielen.einspielen("--detach", "gruender"))

    def test_s2_negativ_auch_in_gruenders_terminal(self):
        kennung = self.freigabe_der_art("ziel")
        with self.als(None):
            try:
                kern.stab_klausel_setzen(DAUERWORT)
                self.zu(freigabe.erteilen(kennung, "gruender"))
                self.zu(einspielen.einspielen("--detach", "gruender"))
            finally:
                kern.stab_klausel_setzen("")
            self.nein(einspielen.einspielen("--detach", "gruender"), "ref_ungueltig")  # ohne Klausel wie bisher
        self.assertEqual(self.freigabe_status(kennung), "offen")

    def test_s2_negativ_auf_dem_weg_des_architekten(self):
        """Die Klausel im Chat des Architekten mit Dauerwort: nur die drei Handlungen; `aussen beginnen` verweigert, mit Gruenders Wort im Chat geht es."""
        schritt = self.ok(self.anlegen("stabs-agent", self.story, art="werkzeug"))["id"]
        with self.architekt_sitzung():
            self.verweigert(self.firma("aussen", "beginnen", schritt, *self.chat(DAUERWORT)), GRUND_DW)
            self.entschieden(self.firma("aussen", "beginnen", schritt, *self.chat()))

    # k3: Buchen
    def test_s3_buchung_unterscheidet_dauerwort_vom_einzelwort(self):
        einzel, dauer = U17gSitzung.angehalten(self, self.story), U17gSitzung.angehalten(self, self.story_bereit())
        sid = self._sitzung(kern.STAB_AGENT)
        zeilen = {}
        for story, klausel in ((einzel, KLAUSEL), (dauer, DAUERWORT)):
            ab = len(self.kette())
            try:
                with self.drin(kern.STAB_AGENT, sid, klausel=klausel):
                    self.ok(backlog.fortsetzen_mensch("gruender", story, HINWEIS))
            finally:
                kern.stab_klausel_setzen("")
            zeilen[klausel] = self.neu(ab)
        for klausel in (KLAUSEL, DAUERWORT):
            menschlich = [e for e in zeilen[klausel] if e["agent"] == "mensch:gruender"]
            self.assertEqual({e["art"] for e in menschlich} >= {"stab_sitzung.handlung", "backlog.fortsetzen_mensch"}, True)
            for e in menschlich:
                with self.subTest(klausel=klausel[:10], art=e["art"]):
                    self.assertEqual((e["beleg"], e["wie"]["weg"]), ("tty", "stab_sitzung"))
                    if klausel == DAUERWORT:
                        self.assertEqual(e["wie"]["beleg"], kern.DAUERWORT_BELEG)
                    else:
                        self.assertNotIn("beleg", e["wie"], "Gruenders Wort im Einzelfall trägt kein Dauerwort")
        tor = {k: next(e for e in z if e["art"] == "stab_sitzung.handlung")["daten"] for k, z in zeilen.items()}
        self.assertEqual(tor[DAUERWORT]["dauerwort"], "dauerwort_8_4")
        self.assertNotIn("dauerwort", tor[KLAUSEL])
        self.assertTrue(kern.kette_pruefen()["ok"])


class U17sStellen(SitzungTest):
    """k2 vollständig: Jede Aufrufstelle von `kern.mensch_pruefen` außer den drei aus 8.4 verweigert mit Dauerwort, jeder Befehl der CLI außer den drei auch."""

    def tearDown(self):
        kern.stab_klausel_setzen("")
        super().tearDown()

    def rahmen(self, stelle):
        modul, funktion = stelle.split(":")
        return SimpleNamespace(f_globals={"__name__": modul}, f_code=SimpleNamespace(co_name=funktion))

    def test_s2_jede_aufrufstelle_ausser_den_drei_verweigert(self):
        self.assertEqual(kern.DAUERWORT_STELLEN, {"freigabe:erteilen", "backlog:fortsetzen_mensch", "backlog:verwerfen_mensch"})
        self.assertEqual({s: handlung_weg.AUFRUFSTELLEN[s] for s in kern.DAUERWORT_STELLEN},
                         {"freigabe:erteilen": "E16-01", "backlog:fortsetzen_mensch": "E16-16", "backlog:verwerfen_mensch": "E16-07"})
        for stelle in handlung_weg.AUFRUFSTELLEN:
            with self.subTest(stelle=stelle):
                kern.stab_klausel_setzen(KLAUSEL)
                self.assertFalse(kern._dauerwort_stelle_pruefen(self.rahmen(stelle)), "ohne Dauerwort ohne Wirkung")
                kern.stab_klausel_setzen(DAUERWORT)
                if stelle in kern.DAUERWORT_STELLEN:
                    self.assertTrue(kern._dauerwort_stelle_pruefen(self.rahmen(stelle)))
                else:
                    with self.assertRaises(kern.Verweigert) as fehler:
                        kern._dauerwort_stelle_pruefen(self.rahmen(stelle))
                    self.assertEqual((fehler.exception.grund, fehler.exception.daten["handlung"]), (GRUND_DW, stelle))

    def test_s2_jeder_befehl_der_cli_ausser_den_drei_verweigert(self):
        self.assertEqual(kern.DAUERWORT_CLI, {"freigabe.erteilen", "story.fortsetzen", "verwerfen"})
        kern.stab_klausel_setzen(DAUERWORT)
        with self.als(None):
            for handlung in (*handlung_weg.CLI_NUR_TERMINAL, *handlung_weg.CLI_NUR_GRUENDER, "freigabe.ablehnen", "lauf", "takt", "aussen.beginnen", "stop"):
                with self.subTest(handlung=handlung):
                    self.nein(kern.dauerwort_cli_pruefen(handlung), GRUND_DW)
            for handlung in kern.DAUERWORT_CLI:
                with self.subTest(handlung=handlung):
                    self.ok(kern.dauerwort_cli_pruefen(handlung))
            kern.stab_klausel_setzen(KLAUSEL)
            self.ok(kern.dauerwort_cli_pruefen("einspielen"))  # ohne Dauerwort ohne Wirkung


class U17sDoku(SitzungTest):
    """k4: OFFEN U17q-1 sagt, was wirklich gilt; Mandat und Agententext nennen die Prüfung im Code; die Lücke ohne Präfix steht unter OFFEN."""
    REPO = Path(PLATTFORMEN_ORDNER).parent

    def test_s4_mandat_und_agententext_nennen_die_pruefung(self):
        import profile
        mandat = " ".join((self.REPO / "mandates" / "stabs-agent.md").read_text(encoding="utf-8").split())
        for teil in ("Prüfung im Code (U17s", "`kern.DAUERWORT_PRAEFIX`", "`dauerwort_ausserhalb_8_4`", "auch in Gruenders Terminal", "`dauerwort_8_4`",
                     "Kein neues Recht im Code"):
            with self.subTest(mandat=teil):
                self.assertIn(teil, mandat)
        regel = next(r for r in profile.PROFILE["stab"]["regeln"] if "Stehender Auftrag (Vereinbarungen Abschnitt 8" in r)
        for teil in ("Die Plattform prüft das selbst (U17s)", "`dauerwort_ausserhalb_8_4`", "Kriterium an Ziel oder Feature", "Zustimmung des E-PO",
                     "`dauerwort_8_4`", "Die Entscheidung des Architekten und die Ursache beim Fortsetzen prüfst weiter du"):
            with self.subTest(regel=teil):
                self.assertIn(teil, regel)

    def test_s4_schnittstellen_u17s(self):
        """OFFEN, beide CHANGELOG und Eintrag 118 prüft internes Dokument."""
        self.assertIn("## U17s ", (Path(PLATTFORMEN_ORDNER) / "SCHNITTSTELLEN.md").read_text(encoding="utf-8"))
