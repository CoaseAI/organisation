"""S-670 (E7-i1, F-190): Betriebseingriff melden, `./firma eingriff melden --als architekt …` (`eingriff.melden`). Die Meldung erfasst, sie erlaubt nichts.

Je Teilaussage von k1: (a) `Pflichtfelder` (sechs Tests, je ein fehlendes Feld), (b) `Formen` (anlass_unbekannt, folge_unbekannt, ruecknahme_ungueltig),
(c) `Meldung` (Nachricht, Nachweis, kein Weckeintrag, Anzeige in `lage`), (d) `NurArchitekt` (Lauf mit und ohne COASE_RUN, andere Rolle).

S-671 (E7-i2, F-190): Das Playbook des Architekten (`PLAYBOOK`) hat die Abschnitte „Betriebseingriff“ und „Subagenten des Architekten“ (`S671Playbook`,
k1 (a) bis (c)). Der Abschnitt schafft kein Recht; geprüft wird nur der Text."""
import contextlib
import io
import json
import os
import re
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER
from test_architektweg import ARCHITEKT, WegTest

import bus
import cli
import eingriff
import kern
import nachweis
import vollmacht

FELDER = ("anlass", "handlung", "messung_vorher", "messung_nachher", "ruecknahme", "folge")
VORGABE = "postfach/von-grundstruktur/vorgabe-e7.md"


class EingriffTest(WegTest):
    def setUp(self):
        super().setUp()
        self.werte = {"anlass": self.story, "handlung": "Arbeitsbäume unter werkstatt von Hand geräumt", "messung_vorher": "12 Arbeitsbäume, 3,1 GB",
                      "messung_nachher": "2 Arbeitsbäume, 0,4 GB", "ruecknahme": "nicht rücknehmbar", "folge": self.story}

    def befehl(self, ohne="", als=True, **anders):
        """Der Befehl wie am Terminal getippt; `ohne` lässt ein Feld ganz weg."""
        werte = {**self.werte, **anders}
        argumente = ["eingriff", "melden", *(("--als", "architekt") if als else ())]
        for feld in FELDER:
            if feld != ohne:
                argumente += [f"--{feld.replace('_', '-')}", werte[feld]]
        return argumente

    def melden(self, *mehr, umgebung=None, **anders):
        with self.architekt_sitzung(**(umgebung or {})):
            return self.firma(*self.befehl(**anders), *mehr)

    def meldungen(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM nachrichten WHERE code = ? ORDER BY rowid", (bus.EINGRIFF,))]

    def nachrichten_zahl(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0]

    def nachweise(self):
        return [e for e in self.kette() if e["art"] == eingriff.ART and e["ergebnis"] == "DECIDED"]

    def nichts_entstanden(self, nachrichten_vorher):
        self.assertEqual(self.meldungen(), [], "keine Nachricht info.gruender.eingriff")
        self.assertEqual(self.nachrichten_zahl(), nachrichten_vorher, "überhaupt keine Nachricht")
        self.assertEqual(self.nachweise(), [], "kein Nachweis der Art eingriff")

    def vorgabe_anlegen(self):
        datei = self.home / VORGABE
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text("# Vorgabe\n", encoding="utf-8")
        return VORGABE


class Pflichtfelder(EingriffTest):
    """k1 (a): je Feld ein Test. Das Feld fehlt ganz oder ist leer; die übrigen fünf sind gültig."""

    def fehlt(self, feld):
        vorher = self.nachrichten_zahl()
        for fall, befehl in (("fehlt", self.befehl(ohne=feld)), ("leer", self.befehl(**{feld: "   "}))):
            with self.subTest(fall=fall), self.architekt_sitzung():
                self.verweigert(self.firma(*befehl), f"pflichtfeld_leer:{feld}")
        self.nichts_entstanden(vorher)

    def test_s670_a_ohne_anlass(self):
        self.fehlt("anlass")

    def test_s670_a_ohne_handlung(self):
        self.fehlt("handlung")

    def test_s670_a_ohne_messung_vorher(self):
        self.fehlt("messung_vorher")

    def test_s670_a_ohne_messung_nachher(self):
        self.fehlt("messung_nachher")

    def test_s670_a_ohne_ruecknahme(self):
        self.fehlt("ruecknahme")

    def test_s670_a_ohne_folge(self):
        self.fehlt("folge")


class Formen(EingriffTest):
    """k1 (b): Anlass, Folge und Rücknahme in ihrer Form; dazu die gültigen Gegenstücke."""

    def test_s670_b_negativ_anlass_unbekannt(self):
        feature = self.eintrag(self.story)["parent"]
        vorher = self.nachrichten_zahl()
        for anlass in ("S-9999", "AS-9999", feature, "Z-1", "irgendwas"):
            with self.subTest(anlass=anlass):
                self.verweigert(self.melden(anlass=anlass), "anlass_unbekannt")
        self.nichts_entstanden(vorher)

    def test_s670_b_negativ_folge_unbekannt(self):
        vorher = self.nachrichten_zahl()
        for folge in ("S-9999", "postfach/von-grundstruktur/gibt-es-nicht.md", "../vorgabe.md", "postfach"):
            with self.subTest(folge=folge):
                self.verweigert(self.melden(folge=folge), "folge_unbekannt")
        self.nichts_entstanden(vorher)

    def test_s670_b_negativ_ruecknahme_ungueltig(self):
        vorher = self.nachrichten_zahl()
        for ruecknahme in ("irgendwas", "./firma unbekanntesverb", "git ", "laufzeit/gibt-es-nicht.txt"):
            with self.subTest(ruecknahme=ruecknahme):
                self.verweigert(self.melden(ruecknahme=ruecknahme), "ruecknahme_ungueltig")
        self.nichts_entstanden(vorher)

    def test_s670_b_anlass_aussenschritt_und_folge_als_vorgabe_datei(self):
        """Die gültigen Formen: Anlass ein Außenschritt, Folge eine vorhandene Datei, Rücknahme als git-Befehl und als Befehl der Plattform."""
        aussenschritt = self.ok(self.anlegen("stabs-agent", self.story, art="probe", zweck="Probe der Anleitung", erwartet="Log"))["id"]
        folge = self.vorgabe_anlegen()
        self.entschieden(self.melden(anlass=aussenschritt, folge=folge, ruecknahme="git worktree add werkstatt/S-1 story/S-1"))
        self.entschieden(self.melden(ruecknahme=f"./firma story fortsetzen {self.story} --grund x --mensch gruender"))
        self.assertEqual([m["inhalt"].split("\n")[0] for m in self.meldungen()], [f"Anlass: {aussenschritt}", f"Anlass: {self.story}"])
        self.assertIn(f"Folge: {folge}", self.meldungen()[0]["inhalt"])
        self.assertEqual(len(self.nachweise()), 2)


class Meldung(EingriffTest):
    """k1 (c): genau eine Nachricht mit allen sechs Feldern, genau ein Nachweis, kein Weckeintrag, Anzeige in `lage`."""

    def test_s670_c_eine_nachricht_mit_sechs_feldern_und_ein_nachweis(self):
        code, text = self.melden()
        self.entschieden((code, text))
        [meldung] = self.meldungen()
        self.assertTrue(text.startswith(f"DECIDED {meldung['id']}"), text)
        self.assertEqual((meldung["von"], meldung["an"], meldung["frist"], meldung["status"]), ("plattform", "gruender", "", "offen"))
        zeilen = meldung["inhalt"].split("\n")
        self.assertEqual([z.split(": ", 1)[0] for z in zeilen], [titel for _, titel in eingriff.MELDUNG_FELDER])
        self.assertEqual([z.split(": ", 1)[1] for z in zeilen], [self.werte[feld] for feld in FELDER])
        [eintrag] = self.nachweise()
        self.assertEqual((eintrag["daten"]["nachricht"], eintrag["daten"]["anlass"], eintrag["daten"]["folge"]), (meldung["id"], self.story, self.story))
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"], eintrag["fuer"], eintrag["herkunft"], eintrag["auftrag"]),
                         (ARCHITEKT, "agent", "", eingriff.HERKUNFT, ""))
        self.assertNotIn(self.werte["handlung"], json.dumps(eintrag, ensure_ascii=False), "kein Freitext in der Kette")
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        self.assertEqual([e for e in self.kette() if e["art"] == "vollmacht.entscheidung"], [], "keine Entscheidung unter Vollmacht")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s670_c_kein_weckeintrag(self):
        with kern.lesen() as db:
            versuche = db.execute("SELECT COUNT(*) FROM takt_versuche").fetchone()[0]
            eskalationen = db.execute("SELECT COUNT(*) FROM eskalationen").fetchone()[0]
        self.entschieden(self.melden())
        [meldung] = self.meldungen()
        self.assertTrue(bus.nur_kenntnis(meldung["code"]))
        self.assertEqual((meldung["frist"], meldung["decke"]), ("", "auto"))
        with kern.lesen() as db:
            self.assertEqual(bus.weckende(db, [meldung["id"]]), [], "die Nachricht weckt niemanden")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM takt_versuche").fetchone()[0], versuche, "keine Marke des Takts")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM eskalationen").fetchone()[0], eskalationen, "keine Eskalation")

    def test_s670_c_lage_zeigt_den_eingriff_unter_vom_architekten_entschieden(self):
        self.entschieden(self.melden())
        [meldung] = self.meldungen()
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            self.assertEqual(cli.lage(None), 0)
        teil = ausgabe.getvalue().split(f"## {vollmacht.ANZEIGE_TITEL} (1)")[1].split("\n## ")[0]
        self.assertIn(meldung["id"], teil)
        for wert in self.werte.values():
            self.assertIn(wert, teil)
        with kern.lesen() as db:
            self.assertEqual(vollmacht.entscheidungen(db), [], "ohne Angabe zählt nur die Entscheidung unter Vollmacht")

    def test_s670_c_negativ_agent_sendet_den_code_nicht(self):
        with self.als("q1-controller-1"):
            self.nein(bus.code_senden("gruender", bus.EINGRIFF, "V-1"), "nur_plattform")
        self.assertEqual(self.meldungen(), [])


class NurArchitekt(EingriffTest):
    """k1 (d): aus einem Lauf mit und ohne COASE_RUN, durch eine andere Rolle, ohne Claude-Session und mit einer Grundlage: verweigert, nichts entsteht."""

    def test_s670_d_negativ_aus_einem_lauf_mit_coase_run(self):
        vorher = self.nachrichten_zahl()
        for variable in ("COASE_RUN", "COASE_SITZUNG"):
            with self.subTest(variable=variable):
                code, text = self.melden(umgebung={variable: "L-1"})
                self.verweigert((code, text), "architekt_nur_ausserhalb_der_firma")
                self.assertIn(variable, text)
        self.nichts_entstanden(vorher)

    def test_s670_d_negativ_aus_einem_prozess_von_firma_lauf_ohne_coase_run(self):
        marke = self.home / "laufzeit" / "laeufe" / "L-7" / "prozess.json"
        marke.parent.mkdir(parents=True, exist_ok=True)
        kette = [(os.getpid(), ()), (4242, ()), (1, ())]
        vorher = self.nachrichten_zahl()
        for inhalt in (json.dumps({"run": "L-7", "launcher_pid": 99, "kind_pid": 4242}), "kein json"):  # unlesbare Marke: fail-closed
            marke.write_text(inhalt, encoding="utf-8")
            with self.subTest(inhalt=inhalt), mock.patch.object(kern, "elternkette", return_value=kette):
                self.verweigert(self.melden(), "architekt_nur_ausserhalb_der_firma")
        for ersatz in ({"return_value": []}, {"side_effect": OSError("unlesbar")}):  # unlesbare Elternkette: fail-closed
            with self.subTest(ersatz=list(ersatz)), mock.patch.object(kern, "elternkette", **ersatz):
                self.verweigert(self.melden(), "architekt_nur_ausserhalb_der_firma")
        self.nichts_entstanden(vorher)

    def test_s670_d_negativ_andere_rolle(self):
        vorher = self.nachrichten_zahl()
        for agent in ("stabs-agent", "a1-po", "a1-autor-1", ARCHITEKT):  # der Architekt in einem Lauf der Firma zählt wie jede Rolle
            with self.subTest(agent=agent), self.als(agent):
                self.verweigert(self.firma(*self.befehl()), "architekt_nur_ausserhalb_der_firma")
                self.verweigert(self.firma(*self.befehl(als=False)), "nur_architekt")
        with self.als(None):  # der Mensch im eigenen Terminal
            self.verweigert(self.firma(*self.befehl(als=False)), "nur_architekt")
        with self.architekt_sitzung():  # die Session des Architekten ohne --als
            self.verweigert(self.firma(*self.befehl(als=False)), "nur_architekt")
        self.nichts_entstanden(vorher)

    def test_s670_d_negativ_ohne_claude_sitzung(self):
        vorher = self.nachrichten_zahl()
        with self.architekt_sitzung():
            os.environ.pop("CLAUDECODE")
            self.verweigert(self.firma(*self.befehl()), "architekt_nur_aus_claude_sitzung")
        self.nichts_entstanden(vorher)

    def test_s670_d_negativ_mit_grundlage(self):
        """Die Meldung nimmt keine Grundlage: Sie erlaubt nichts, also braucht sie weder Dauerauftrag noch Wort im Chat noch Vollmacht."""
        vorher = self.nachrichten_zahl()
        for grundlage in (("--vollmacht", "--grund", "Warum"), ("--dauerauftrag", "DA-1"),
                          ("--chat-klausel", "Melde den Eingriff.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s")):
            with self.subTest(grundlage=grundlage[0]):
                self.verweigert(self.melden(*grundlage), "grundlage_nicht_vorgesehen")
        self.nichts_entstanden(vorher)

    def test_s670_d_weigerung_steht_nicht_unter_dem_architekten(self):
        ab = len(self.kette())
        self.verweigert(self.melden(anlass="S-9999"), "anlass_unbekannt")
        neu = self.kette()[ab:]
        self.assertEqual([(e["art"], e["ergebnis"], e["agent"]) for e in neu], [("eingriff.melden", "REFUSED", "cli")])


# S-671 (E7-i2): Pfad der Playbook-Datei, Festlegung des T-PO vom 27.11.; derselbe Pfad steht in der Story.
PLAYBOOK = "playbooks/architekt.md"
UEBERSCHRIFT = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


def abschnitt(text, titel):
    """Der Text unter genau einer Überschrift `titel`, bis zur nächsten Überschrift derselben oder einer höheren Ebene.
    Fehlt die Überschrift oder steht sie mehr als einmal da, None: Die Abschnittsprüfung braucht eindeutige Überschriften."""
    zeilen = text.splitlines()
    treffer = [(i, len(m.group(1))) for i, z in enumerate(zeilen) if (m := UEBERSCHRIFT.match(z)) and m.group(2) == titel]
    if len(treffer) != 1:
        return None
    start, ebene = treffer[0]
    ende = next((j for j in range(start + 1, len(zeilen)) if (m := UEBERSCHRIFT.match(zeilen[j])) and len(m.group(1)) <= ebene), len(zeilen))
    return "\n".join(zeilen[start + 1:ende])


class S671Playbook(unittest.TestCase):
    """S-671 k1: die zwei Abschnitte im Playbook des Architekten, je Teilaussage ein Test. Am alten Stand fehlt die Datei."""

    def teil(self, titel):
        text = (PLATTFORMEN_ORDNER.parent / PLAYBOOK).read_text(encoding="utf-8")
        gefunden = abschnitt(text, titel)
        self.assertIsNotNone(gefunden, f"Überschrift „{titel}“ fehlt in {PLAYBOOK} oder ist nicht eindeutig")
        return gefunden

    def test_s671_a_betriebseingriff_mit_meldung_und_drei_grenzen(self):
        teil = self.teil("Betriebseingriff")
        for text in ("eingriff melden", "blockierte Arbeit", "rücknehmbar", "laufzeit/", "Nachweise"):
            with self.subTest(text=text):
                self.assertIn(text, teil)

    def test_s671_b_betriebseingriff_mit_dem_vorbehalt_woertlich(self):
        self.assertIn("Vorschlag. Die Grenzen setzt der Gründer.", self.teil("Betriebseingriff"))

    def test_s671_c_subagenten_des_architekten(self):
        teil = self.teil("Subagenten des Architekten")
        for text in ("bereinigte Kopie", "Firmenordner", "Betriebseingriff"):
            with self.subTest(text=text):
                self.assertIn(text, teil)

    def test_s671_negativ_abschnitte_sind_getrennt(self):
        """Ein Text zählt nur unter seiner Überschrift: Was im anderen Abschnitt steht, trägt die Teilaussage nicht. Dazu die Grenzen der Abschnittsprüfung."""
        betrieb, subagenten = self.teil("Betriebseingriff"), self.teil("Subagenten des Architekten")
        self.assertNotIn("bereinigte Kopie", betrieb)
        self.assertNotIn("Vorschlag. Die Grenzen setzt der Gründer.", subagenten)
        probe = "# Titel\n## Betriebseingriff\nA\n### Unterpunkt\nB\n## Subagenten des Architekten\nbereinigte Kopie\n"
        self.assertEqual(abschnitt(probe, "Betriebseingriff"), "A\n### Unterpunkt\nB")
        self.assertIsNone(abschnitt(probe.replace("## Betriebseingriff", "## Eingriffe"), "Betriebseingriff"), "ohne Überschrift")
        self.assertIsNone(abschnitt(probe + "## Betriebseingriff\nC\n", "Betriebseingriff"), "Überschrift doppelt")
        self.assertIsNone(abschnitt("Betriebseingriff\nblockierte Arbeit\n", "Betriebseingriff"), "Fließtext ist keine Überschrift")
