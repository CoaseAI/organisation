"""S-711 (Z-38 A-k3, SV-17; Zielentwurf 20261122T1700 Z. 1558): Handlungsliste der Kette mit Widerrufstest.

`HANDLUNGEN` nennt Handlungen der Kette (Kettentypen), die einen Widerruf brauchen; weitere Einträge sind erlaubt, eine feste Anzahl gibt es nicht. Je
gelisteter Handlung verlangt `test_handlung_mit_widerrufstest` einen Eintrag im Register k11-widerruf (die Vereinigung der Teile
`operator/werkzeuge/k11-widerruf.d/S-<n>.yaml`, Schema in `operator/werkzeuge/k11-widerruf.yaml`) mit `handlung`, `widerruf` und `quelle`, dessen `widerruf`
genau einen vorhandenen Test nennt. Die Pflichtfeld-Tests je Handlung aus SV-06 (Akteur, Grundlage, Ziel, Zeit, Weg) gehören nicht hierher. S-720 ergänzt
diese Datei später.

S-720 (Z-38 A-k12, Träger SV-06 nach D-320; Feature F-178): die Pflichtfeldtests der Handlungsliste (Klassen `S720…`). k1 (a): je gelisteter Handlung und
Pflichtfeld Grundlage, Ziel, Zeit und Weg ein benannter Test `test_s720_<handlung>_<feld>_fehlt` (Feld leer: verweigert, kein Eintrag, keine Zeile in einer
Tabelle) und je Handlung `…_grundlage_ungueltig` und `…_weg_ungueltig` (Werte außerhalb von E1 und E2). k1 (b): Akteur und Herkunft belegen S-415 und S-416
nur für planung.go_vorab (`BELEGT`); für jede andere gelistete Handlung `…_akteur_fehlt` und `…_herkunft_fehlt`. k1 (c): `S720Liste` liest `HANDLUNGEN` und
wird rot, wenn einer gelisteten Handlung ein Test je Pflichtfeld oder ihre Regel in `kettenfelder.HANDLUNGEN` fehlt."""
import ast
import contextlib
import importlib.util
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

import test_go as tg  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_go_vorab as gv  # ebenso
import test_s722_messakteur as sm  # ebenso
import test_s723_werkzeugschritte as sw  # ebenso
import test_s725_stab_verben as sv  # ebenso
from hilfe import FirmaTest
from test_handlung_weg import architekt

import kern
import kettenfelder
import messakteur
import prozesse
import stab_verben
import werkzeugschritt

REPO = Path(__file__).resolve().parents[2]
WERKZEUGE = REPO / "operator" / "werkzeuge"
FELDER = ("handlung", "widerruf", "quelle")
TEST = re.compile(r"(?<![\w/])plattformen/tests/test_\w+\.py(?:::\w+){1,2}")  # wie `messregeln._TEST`

HANDLUNGEN = ["planung.go_vorab", "planung.go_vorab_fortgeschrieben",
              "stab.rueckgabe", "stab.epic_anlegen", "stab.zweites_auge",  # S-725 (k5-Stab): die drei Stab-Handlungen
              "messakteur.ziel_akteur",  # S-722 (k5-Messakteur): ziel akteur, k11-33 Nr. 23
              "werkzeugschritt.git_richten", "werkzeugschritt.integrieren", "werkzeugschritt.uebernahme",  # S-723 (k5-Werkzeug): k11-33 Nr. 27 bis 29
              "werkzeugschritt.produkt_anlegen", "werkzeugschritt.produkt_regeln", "werkzeugschritt.team_anlegen",  # S-724 (k5-Werkzeug): k11-33 Nr. 30, 31
              "werkzeugschritt.agent_anlegen", "werkzeugschritt.pruefumgebung_bauen", "werkzeugschritt.kriterium_ergebnis"]  # S-724: Agent (E1), Nr. 32, 33


def register():
    """Die Einträge des Registers k11-widerruf, gerechnet aus den Teilen je Story (wie test_messgeruest)."""
    spec = importlib.util.spec_from_file_location("geteilte_register_s711", WERKZEUGE / "geteilte_register.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul.pruefen(REPO)["eintraege"]


def genannt(handlung, text):
    """Steht die Handlung als ganzes Wort im Text? `planung.go_vorab` steht nicht in `planung.go_vorab_fortgeschrieben` (wie `messregeln.luecken`)."""
    return re.search(rf"(?<![\w.]){re.escape(handlung)}(?![\w]|\.\w)", text) is not None


def knoten_vorhanden(knoten, wurzel=REPO):
    """Gibt es den Testknoten `pfad.py::Klasse::test_…` (oder `pfad.py::test_…`)?"""
    datei, *teile = knoten.split("::")
    try:
        ebene = ast.parse((Path(wurzel) / datei).read_text(encoding="utf-8")).body
    except (OSError, SyntaxError):
        return False
    for nummer, teil in enumerate(teile):
        letzte = nummer == len(teile) - 1
        art = (ast.FunctionDef, ast.AsyncFunctionDef) if letzte else ast.ClassDef
        treffer = next((k for k in ebene if isinstance(k, art) and k.name == teil), None)
        if treffer is None or (letzte and not teil.startswith("test_")):
            return False
        ebene = treffer.body
    return True


def widerruf_fehler(handlungen, eintraege, wurzel=REPO):
    """Je Handlung ohne Eintrag `eintrag_fehlt:<h>`; je Eintrag, der sie nennt, `feld_fehlt:<h>:<feld>` für ein leeres Pflichtfeld,
    `test_anzahl:<h>:<n>` ohne genau einen Testknoten im Feld widerruf und `test_unbekannt:<h>:<knoten>` für einen Test, den es nicht gibt. Leer: alle gedeckt."""
    fehler = []
    for handlung in handlungen:
        treffer = [e for e in eintraege if isinstance(e, dict) and genannt(handlung, str(e.get("handlung") or ""))]
        if not treffer:
            fehler.append(f"eintrag_fehlt:{handlung}")
            continue
        for eintrag in treffer:
            fehler += [f"feld_fehlt:{handlung}:{feld}" for feld in FELDER if not (isinstance(eintrag.get(feld), str) and eintrag[feld].strip())]
            knoten = TEST.findall(str(eintrag.get("widerruf") or ""))
            if len(knoten) != 1:
                fehler.append(f"test_anzahl:{handlung}:{len(knoten)}")
            elif not knoten_vorhanden(knoten[0], wurzel):
                fehler.append(f"test_unbekannt:{handlung}:{knoten[0]}")
    return fehler


class Handlungsliste(unittest.TestCase):
    def pruefe_handlung_mit_widerrufstest(self):
        """S-1486: liest das private Register, läuft als test_handlung_mit_widerrufstest in internes Dokument.
        Je Handlung der Liste ein Eintrag mit handlung, widerruf und quelle, dessen widerruf genau einen vorhandenen Test nennt."""
        self.assertIn("planung.go_vorab", HANDLUNGEN)
        self.assertIn("planung.go_vorab_fortgeschrieben", HANDLUNGEN)
        self.assertEqual(widerruf_fehler(HANDLUNGEN, register()), [])

    def test_handlung_ohne_widerruf_verweigert(self):
        """Negativfall: Fehlt der Eintrag, ein Pflichtfeld oder der Test, oder nennt widerruf keinen oder einen unbekannten Test, ist die Liste nicht gedeckt.
        Eine Handlung, die nur als Teil eines längeren Namens steht, zählt nicht."""
        da = "plattformen/tests/test_kette_felder.py::Handlungsliste::test_handlung_ohne_widerruf_verweigert"
        gut = {"handlung": "m.neu (Probe)", "widerruf": f"Rücknahme; Test {da}", "quelle": "S-711, Probe"}
        self.assertEqual(widerruf_fehler(["m.neu"], [gut]), [])
        for eintraege, erwartet in (
                ([], ["eintrag_fehlt:m.neu"]),
                ([{**gut, "handlung": "m.neu_mehr (Probe)"}], ["eintrag_fehlt:m.neu"]),
                ([{**gut, "handlung": "x.m.neu"}], ["eintrag_fehlt:m.neu"]),
                ([{**gut, "widerruf": "nur Text"}], ["test_anzahl:m.neu:0"]),
                ([{**gut, "widerruf": f"{da} und {da}"}], ["test_anzahl:m.neu:2"]),
                ([{**gut, "widerruf": f"Test {da}_x"}], [f"test_unbekannt:m.neu:{da}_x"]),
                ([{**gut, "widerruf": "Test plattformen/tests/test_gibt_es_nicht.py::K::test_x"}],
                 ["test_unbekannt:m.neu:plattformen/tests/test_gibt_es_nicht.py::K::test_x"]),
                ([{**gut, "quelle": ""}], ["feld_fehlt:m.neu:quelle"])):
            with self.subTest(erwartet=erwartet):
                self.assertEqual(widerruf_fehler(["m.neu"], eintraege), erwartet)


# --- S-720 (SV-06): Pflichtfelder je gelisteter Handlung ------------------------------------------------------------------------------------------------

FELDER_EIGEN = ("grundlage", "ziel", "zeit", "weg")  # k1 (a): immer ein eigener Test
FELDER_BELEGBAR = ("akteur", "herkunft")  # k1 (b): Beleg aus S-415 oder S-416, sonst ein eigener Test
BELEGT = {"planung.go_vorab": {"akteur": "plattformen/tests/test_fachtabellen.py::Planungen::test_je_handlungsfeld",
                               "herkunft": "plattformen/tests/test_herkunft.py::K12Fachtabellen::test_planungen_je_handlungsfeld"}}
# Befund 2 (Nachbesserung S-720): Belege aus BELEGT, die nur den Wert vergleichen und keine Weigerung ohne das Feld prüfen, mit dem Test, der die Weigerung
# ergänzt (k1 (b): „wo keine den Fall belegt, gibt es einen eigenen Test“). Planungen::test_je_handlungsfeld vergleicht go_vorab_akteur, verweigert nie.
BELEG_OHNE_WEIGERUNG = {("planung.go_vorab", "akteur"): "test_s720_befund_planung_go_vorab_akteur_verweigert"}
STAB_LAUF = {"agent": "stabs-agent", "art_akteur": "agent", "fuer": "", "herkunft": "lauf:L-720", "beleg": "launcher", "prozess": "mcp", "lauf": "L-720",
             "sitzung": "", "mensch": ""}
GRUENDER_TERMINAL = {"agent": "mensch:gruender", "art_akteur": "mensch", "fuer": "", "herkunft": "terminal", "beleg": "tty", "prozess": "cli", "lauf": "",
                     "sitzung": "", "mensch": "mensch:gruender"}


def kurz(handlung):
    return handlung.replace(".", "_")


def pflichttests(handlung, belegt=BELEGT):
    """Die Namen der Pflichttests einer gelisteten Handlung: je Pflichtfeld `…_fehlt`, dazu `…_grundlage_ungueltig` und `…_weg_ungueltig`."""
    felder = [*FELDER_EIGEN, *(f for f in FELDER_BELEGBAR if f not in belegt.get(handlung, {}))]
    return [f"test_s720_{kurz(handlung)}_{feld}_fehlt" for feld in felder] + [f"test_s720_{kurz(handlung)}_{feld}_ungueltig" for feld in ("grundlage", "weg")]


def ergaenzungen(handlung, belegt=BELEGT):
    """Befund 2: die Tests, die zu einem Beleg aus `BELEG_OHNE_WEIGERUNG` die Weigerung ohne das Feld nachweisen."""
    return [name for (h, feld), name in BELEG_OHNE_WEIGERUNG.items() if h == handlung and feld in belegt.get(handlung, {})]


def pflichttest_fehler(handlungen, namen, belegt=BELEGT, regeln=None, wurzel=REPO):
    """k1 (c): je gelisteter Handlung `regel_fehlt:<h>` ohne Regel in `kettenfelder.HANDLUNGEN`, `test_fehlt:<h>:<name>` je fehlendem Pflichttest (auch der
    Ergänzung eines Belegs ohne Weigerung) und `beleg_unbekannt:<h>:<feld>` für einen Beleg aus S-415 oder S-416, den es nicht gibt. Leer: alle gedeckt."""
    regeln = kettenfelder.HANDLUNGEN if regeln is None else regeln
    fehler = []
    for handlung in handlungen:
        if handlung not in regeln:
            fehler.append(f"regel_fehlt:{handlung}")
        fehler += [f"test_fehlt:{handlung}:{name}" for name in pflichttests(handlung, belegt) + ergaenzungen(handlung, belegt) if name not in namen]
        fehler += [f"beleg_unbekannt:{handlung}:{feld}" for feld, knoten in belegt.get(handlung, {}).items() if not knoten_vorhanden(knoten, wurzel)]
    return fehler


PFLICHTFORM = re.compile(r"test_s720_\w+_(?:fehlt|ungueltig)")


def testnamen():
    """Die Namen aller Testmethoden der Klassen dieser Datei. Befund 3 (Nachbesserung S-720): Ein Name in Form eines Pflichttests zählt nur, wenn ihn die
    Klasse für die Handlung trägt, die sie über `S720_HANDLUNG` ausführt; sonst prüft er die Handlung seines Namens nicht. Ebenso die Ergänzungen (Befund 2)."""
    modul = sys.modules[__name__]
    gebunden = set(BELEG_OHNE_WEIGERUNG.values())
    namen = set()
    for klasse in vars(modul).values():
        if not (isinstance(klasse, type) and issubclass(klasse, unittest.TestCase) and klasse.__module__ == __name__):
            continue
        handlung = getattr(klasse, "S720_HANDLUNG", "")
        eigene = set(pflichttests(handlung, {}) + ergaenzungen(handlung)) if handlung else set()
        namen |= {name for name in dir(klasse) if name.startswith("test_") and (not (PFLICHTFORM.fullmatch(name) or name in gebunden) or name in eigene)}
    return namen


class Pflicht:
    """Hilfen der Klassen zu S-720, ohne eigene Tests. `S720_HANDLUNG` ist die Kettenart; `s720_handlung` führt sie aus und liefert die Antwort,
    `s720_vorbereiten` legt einmal an, was sie braucht. Ein Feld fehlt, indem `kettenfelder.felder` nur dieses Feld leer liefert."""
    S720_HANDLUNG = ""
    S720_FREMDER_WEG = ""  # ein Weg der Kette, den die Handlung nicht nimmt
    S720_FREMDE_GRUNDLAGE = ""  # eine Grundlage einer Art, die die Handlung nicht nimmt

    def s720_vorbereiten(self):
        pass

    def s720_handlung(self):
        raise NotImplementedError

    @contextlib.contextmanager
    def s720_mit(self, feld, wert):
        echt = kettenfelder.felder

        def felder(handlung, *args, **kwargs):
            werte = echt(handlung, *args, **kwargs)
            return {**werte, feld: wert} if handlung == self.S720_HANDLUNG else werte

        with mock.patch.object(kettenfelder, "felder", felder):
            yield

    @contextlib.contextmanager
    def s720_geprueft(self):
        """Die Felder jeder Prüfung während des Blocks: [(Handlung, Felder)]."""
        gesehen, echt = [], kettenfelder.pruefen

        def pruefen(handlung, *args, **kwargs):
            werte = echt(handlung, *args, **kwargs)
            gesehen.append((handlung, werte))
            return werte

        with mock.patch.object(kettenfelder, "pruefen", pruefen):
            yield gesehen

    def s720_zustand(self):
        """Jede Tabelle Zeile für Zeile (ohne Kopf der Kette und Zähler) und die Nummern der DECIDED-Zeilen der Kette."""
        with kern.lesen() as db:
            namen = [z[0] for z in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT IN ('nachweis_kopf', 'zaehler') ORDER BY name")]
            tabellen = {n: sorted(repr(tuple(z)) for z in db.execute(f'SELECT * FROM "{n}"')) for n in namen}
        return tabellen, [e["seq"] for e in kern.nachweise_lesen() if e["ergebnis"] == "DECIDED"]

    def s720_verweigert(self, feld, wert, grund):
        """Die Handlung mit `feld` = `wert`: REFUSED `grund`, danach dieselben Tabellen und keine neue DECIDED-Zeile; die letzte Zeile der Kette ist die
        Weigerung."""
        if not getattr(self, "_s720_bereit", False):
            self.s720_vorbereiten()
            self._s720_bereit = True
        vorher = self.s720_zustand()
        with self.s720_mit(feld, wert):
            antwort = self.s720_handlung()
        self.nein(antwort, grund)
        if grund.startswith("pflichtfeld_leer:"):
            self.assertEqual((antwort["grund"], antwort["daten"]["handlung"]), (grund, self.S720_HANDLUNG))
        self.assertEqual(self.s720_zustand(), vorher, "kein Eintrag und keine Zeile in einer Tabelle")
        self.assertEqual(self.kette()[-1]["ergebnis"], "REFUSED")
        return antwort

    def s720_fehlt(self, feld):
        """Grundlage, Ziel, Zeit, Weg: `pflichtfeld_leer:<feld>`; Akteur und Herkunft mit den Gründen aus S-415 und S-416."""
        grund = {"akteur": "akteur_fehlt", "herkunft": "herkunft_fehlt"}.get(feld, f"pflichtfeld_leer:{feld}")
        return self.s720_verweigert(feld, [] if feld == "ziel" else "", grund)

    def s720_grundlage_ungueltig(self):
        """E2: DA-2 (hier unbekannt, in der Firma widerrufen), ein Wert ohne Art, „D“ und eine Grundlage einer Art, die die Handlung nicht nimmt."""
        for wert in ("DA-2", "x", "D", self.S720_FREMDE_GRUNDLAGE):
            with self.subTest(grundlage=wert):
                self.assertTrue(self.s720_verweigert("grundlage", wert, "grundlage_ungueltig")["daten"]["erlaubt"])

    def s720_weg_ungueltig(self):
        """E1: „D“ (unerklärt), ein Wert außerhalb der Kette und ein Weg der Kette, den die Handlung nicht nimmt."""
        for wert in ("D", "x", self.S720_FREMDER_WEG):
            with self.subTest(weg=wert):
                daten = self.s720_verweigert("weg", wert, "weg_ungueltig")["daten"]
                self.assertEqual(daten["erlaubt"], list(kettenfelder.HANDLUNGEN[self.S720_HANDLUNG]["wege"]))


class S720GoVorab(Pflicht, tg.GoTest):
    """planung.go_vorab: der Gründer im eigenen Terminal (Bestand, Schalter aus). Akteur und Herkunft belegen S-415 und S-416 (`BELEGT`)."""
    S720_HANDLUNG = "planung.go_vorab"
    S720_FREMDER_WEG = "chat"
    S720_FREMDE_GRUNDLAGE = "SVS-1"

    def s720_handlung(self):
        return self.go_vorab()

    def test_s720_planung_go_vorab_felder(self):
        """Positiv: Grundlage gruender_terminal (E2), Ziel die Ziele der Planung, Weg terminal wie `wie.weg` der Kettenzeile."""
        with self.s720_geprueft() as gesehen:
            self.ok(self.go_vorab())
        ((handlung, werte),) = gesehen
        eintrag = self.letzter("planung.go_vorab")
        with kern.lesen() as db:
            ziele = [z[0] for z in db.execute("SELECT ziel FROM planung_ziele WHERE planung = ?", (self.p,))]
        self.assertEqual((handlung, werte["akteur"], werte["herkunft"], werte["grundlage"], werte["ziel"], werte["weg"]),
                         ("planung.go_vorab", "mensch:gruender", "Terminal", "gruender_terminal", ziele, "terminal"))
        self.assertEqual((eintrag["agent"], eintrag["wie"]["weg"]), ("mensch:gruender", "terminal"))
        self.assertTrue(ziele and eintrag["ts"])

    def test_s720_planung_go_vorab_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_planung_go_vorab_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_planung_go_vorab_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_planung_go_vorab_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_planung_go_vorab_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_planung_go_vorab_weg_ungueltig(self):
        self.s720_weg_ungueltig()

    def test_s720_befund_planung_go_vorab_akteur_verweigert(self):
        """Befund 2: Der Beleg aus S-415 vergleicht nur den Wert; ohne Akteur verweigert das Go vorab `akteur_fehlt`, kein Eintrag, keine Zeile."""
        self.s720_fehlt("akteur")


class S720GoVorabFortgeschrieben(Pflicht, gv.S711Bindung):
    """planung.go_vorab_fortgeschrieben: die Plattform nach der Fortschreibung der Planfreigabe nach k6 (S-711 (a)). Fehlt ein Feld, verweigert die Erteilung
    vor ihrem Nachweis (`planung.go_vorab_fortschreibung_pruefen`)."""
    S720_HANDLUNG = "planung.go_vorab_fortgeschrieben"
    S720_FREMDER_WEG = "chat"
    S720_FREMDE_GRUNDLAGE = "gruender_terminal"
    k6_ein, k6_antrag, zustimmen = gv.S711Fortschreibung.k6_ein, gv.S711Fortschreibung.k6_antrag, gv.S711Fortschreibung.zustimmen
    stand, k6_bericht, architekt_erteilt = gv.S711Fortschreibung.stand, gv.S711Fortschreibung.k6_bericht, gv.S711Fortschreibung.architekt_erteilt

    def setUp(self):
        super().setUp()
        self.ok(self.go_vorab())
        self.ok(self.erteilen(self.antrag))
        self.k6_ein()

    def s720_vorbereiten(self):
        kennung = self.k6_antrag()["id"]
        self.s720_freigabe = self.ok(self.zustimmen(kennung))["freigabe"]
        self.ok(self.k6_bericht(kennung))

    def s720_handlung(self):
        return self.architekt_erteilt(self.s720_freigabe)

    def test_s720_planung_go_vorab_fortgeschrieben_felder(self):
        """Positiv: Akteur und Weg plattform (E1), Grundlage die Kennung der Bindung (E2), Ziel das der Bindung; die Kettenzeile trägt denselben Weg."""
        self.s720_vorbereiten()
        (bindung,) = self.bindungen()
        with self.s720_geprueft() as gesehen:
            self.ok(self.s720_handlung())
        werte = [w for h, w in gesehen if h == self.S720_HANDLUNG]
        self.assertEqual(len(werte), 2, "vor dem Nachweis der Erteilung und an der Schreibstelle")
        for w in werte:
            self.assertEqual((w["akteur"], w["herkunft"], w["grundlage"], w["ziel"], w["weg"]), ("plattform", "plattform", bindung["id"], bindung["ziel"], "plattform"))
        (eintrag,) = self.entschieden(self.S720_HANDLUNG)
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"], eintrag["fuer"], eintrag["wie"]["weg"], eintrag["auftrag"], eintrag["daten"]["grundlage"]),
                         ("planung", "plattform", "unternehmensarchitekt", "plattform", "", bindung["id"]))

    def test_s720_planung_go_vorab_fortgeschrieben_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_planung_go_vorab_fortgeschrieben_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_planung_go_vorab_fortgeschrieben_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_planung_go_vorab_fortgeschrieben_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_planung_go_vorab_fortgeschrieben_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_planung_go_vorab_fortgeschrieben_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_planung_go_vorab_fortgeschrieben_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_planung_go_vorab_fortgeschrieben_weg_ungueltig(self):
        self.s720_weg_ungueltig()


class S720StabRueckgabe(Pflicht, sv.Aufbau):
    """stab.rueckgabe: der Stab in seinem Lauf, Grundlage die Kennung seines Schalters (F1), Ziel aus planung_ziele (F2)."""
    S720_HANDLUNG = "stab.rueckgabe"
    S720_FREMDER_WEG = "terminal"
    S720_FREMDE_GRUNDLAGE = "GV-1"

    def setUp(self):
        super().setUp()
        self.ziel = self.ziel_bereit()
        self.p = self.planung_offen()
        self.schalter_id = self.ein(stab_verben.RUECKGABE)

    def s720_handlung(self):
        with self.im_lauf():
            return stab_verben.rueckgabe(self.p, "Schnitt der Einheiten passt nicht")

    def test_s720_stab_rueckgabe_felder(self):
        with self.s720_geprueft() as gesehen:
            self.ok(self.s720_handlung())
        ((_, werte),) = gesehen
        self.assertEqual((werte["akteur"], werte["herkunft"], werte["grundlage"], werte["ziel"], werte["weg"]),
                         (sv.STAB, "lauf", self.schalter_id, [self.ziel], "lauf"))
        self.assertEqual(self.letzter("stab.rueckgabe")["wie"]["weg"], "lauf")

    def test_s720_stab_rueckgabe_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_stab_rueckgabe_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_stab_rueckgabe_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_stab_rueckgabe_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_stab_rueckgabe_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_stab_rueckgabe_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_stab_rueckgabe_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_stab_rueckgabe_weg_ungueltig(self):
        self.s720_weg_ungueltig()

    def test_s720_befund_stab_rueckgabe_grundlage_a_n(self):
        """Befund 1 (F1): Eine Freigabe A-n ist keine Grundlage des Stabs, nur der Schalter SVS-n."""
        self.assertEqual(self.s720_verweigert("grundlage", "A-7", "grundlage_ungueltig")["daten"]["erlaubt"], ["freigabe"])


class S720StabEpic(Pflicht, sv.Aufbau):
    """stab.epic_anlegen: Ziel ist der parent (F2); auch in der Stab-Sitzung (F3)."""
    S720_HANDLUNG = "stab.epic_anlegen"
    S720_FREMDER_WEG = "dauerauftrag"
    S720_FREMDE_GRUNDLAGE = "DA-1"

    def setUp(self):
        super().setUp()
        self.ziel = self.ziel_bereit()
        self.schalter_id = self.ein(stab_verben.EPIC_ANLEGEN)

    def s720_handlung(self):
        with self.im_lauf():
            return stab_verben.epic_anlegen(self.ziel, **sv.TEXT, kriterien=sv.KRITERIEN)

    def test_s720_stab_epic_anlegen_felder(self):
        """Positiv im Lauf und in der Stab-Sitzung: Weg lauf bzw. stab_sitzung (F3), Ziel der parent."""
        with self.s720_geprueft() as gesehen:
            self.ok(self.s720_handlung())
            with self.in_sitzung():
                self.ok(stab_verben.epic_anlegen(self.ziel, **sv.TEXT, kriterien=sv.KRITERIEN))
        self.assertEqual([(w["grundlage"], w["ziel"], w["weg"], w["herkunft"]) for _, w in gesehen],
                         [(self.schalter_id, self.ziel, "lauf", "lauf"), (self.schalter_id, self.ziel, "stab_sitzung", "stab_sitzung")])

    def test_s720_stab_epic_anlegen_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_stab_epic_anlegen_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_stab_epic_anlegen_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_stab_epic_anlegen_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_stab_epic_anlegen_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_stab_epic_anlegen_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_stab_epic_anlegen_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_stab_epic_anlegen_weg_ungueltig(self):
        self.s720_weg_ungueltig()

    def test_s720_befund_stab_epic_anlegen_grundlage_a_n(self):
        """Befund 1 (F1): Eine Freigabe A-n ist keine Grundlage des Stabs, nur der Schalter SVS-n."""
        self.assertEqual(self.s720_verweigert("grundlage", "A-7", "grundlage_ungueltig")["daten"]["erlaubt"], ["freigabe"])


class S720StabZweitesAuge(Pflicht, sv.Aufbau):
    """stab.zweites_auge: Ziel über die Story des Durchlaufs, sonst `ohne_ziel` (F2)."""
    S720_HANDLUNG = "stab.zweites_auge"
    S720_FREMDER_WEG = "chat"
    S720_FREMDE_GRUNDLAGE = "chat"

    def setUp(self):
        super().setUp()
        with self.als(sv.STAB):
            self.prozess = self.ok(prozesse.prozess_anlegen("Abnahme", "qualitaet", ["Prüfen", "Bestätigen"], vier_augen=True))["id"]
            tor = self.ok(prozesse.prozess_anlegen("Zieltor", "qualitaet", ["Prüfen", "Bestätigen"], vier_augen=True))["id"]
        with self.als(None):
            self.ok(prozesse.zieltore_setzen_mensch("gruender", [tor], [], sv.GRUND))
        self.schalter_id = self.ein(stab_verben.ZWEITES_AUGE)

    def start(self, story=""):
        with self.als("a1-autor-1"):
            return self.ok(prozesse.durchlauf_start(self.prozess, story=story))["id"]

    def s720_vorbereiten(self):
        self.durchlauf = self.start()

    def s720_handlung(self):
        with self.im_lauf():
            return stab_verben.zweites_auge(self.durchlauf, "fertig")

    def test_s720_stab_zweites_auge_felder(self):
        """Positiv ohne Story: `ohne_ziel` (F2). Mit einer Story im Durchlauf das Ziel über die parent-Kette."""
        self.s720_vorbereiten()
        with self.s720_geprueft() as gesehen:
            self.ok(self.s720_handlung())
        ((_, werte),) = gesehen
        self.assertEqual((werte["grundlage"], werte["ziel"], werte["weg"]), (self.schalter_id, kettenfelder.OHNE_ZIEL, "lauf"))
        ziel = self.ziel_bereit()
        mit_story = self.start(story=ziel)
        with kern.lesen() as db:
            lauf = db.execute("SELECT * FROM durchlaeufe WHERE id = ?", (mit_story,)).fetchone()
            self.assertEqual(kettenfelder.ziel_des_durchlaufs(db, lauf), ziel)
            self.assertEqual(kettenfelder.ziel_des_durchlaufs(db, {"story": "S-999"}), kettenfelder.OHNE_ZIEL)

    def test_s720_stab_zweites_auge_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_stab_zweites_auge_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_stab_zweites_auge_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_stab_zweites_auge_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_stab_zweites_auge_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_stab_zweites_auge_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_stab_zweites_auge_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_stab_zweites_auge_weg_ungueltig(self):
        self.s720_weg_ungueltig()

    def test_s720_befund_stab_zweites_auge_grundlage_a_n(self):
        """Befund 1 (F1): Eine Freigabe A-n ist keine Grundlage des Stabs, nur der Schalter SVS-n."""
        self.assertEqual(self.s720_verweigert("grundlage", "A-7", "grundlage_ungueltig")["daten"]["erlaubt"], ["freigabe"])


class S720ZielAkteur(Pflicht, sm.Aufbau):
    """messakteur.ziel_akteur: der Architekt mit Gruenders Wort im Chat (Weg C) oder der Gründer im eigenen Terminal."""
    S720_HANDLUNG = "messakteur.ziel_akteur"
    S720_FREMDER_WEG = "dauerauftrag"
    S720_FREMDE_GRUNDLAGE = "SVS-1"

    def setUp(self):
        super().setUp()
        self.ziel = self.ziel_bereit()
        self.ein(messakteur.ZIEL_AKTEUR)

    def s720_handlung(self):
        return self.akteur(self.ziel, "Architekt")

    def test_s720_messakteur_ziel_akteur_felder(self):
        """Positiv: Architekt mit Chat-Klausel (Grundlage chat, Weg chat, Herkunft C) und der Gründer (gruender_terminal, Weg terminal)."""
        with self.s720_geprueft() as gesehen:
            self.ok(self.s720_handlung())
            self.ok(self.gruender(self.ziel, "Gruender"))
        self.assertEqual([(w["akteur"], w["herkunft"], w["grundlage"], w["ziel"], w["weg"]) for _, w in gesehen],
                         [(sm.ARCHITEKT, "C", "chat", self.ziel, "chat"), ("mensch:gruender", "Terminal", "gruender_terminal", self.ziel, "terminal")])

    def test_s720_messakteur_ziel_akteur_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_messakteur_ziel_akteur_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_messakteur_ziel_akteur_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_messakteur_ziel_akteur_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_messakteur_ziel_akteur_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_messakteur_ziel_akteur_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_messakteur_ziel_akteur_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_messakteur_ziel_akteur_weg_ungueltig(self):
        self.s720_weg_ungueltig()


# Je Werkzeugschritt: Handlung der CLI für `werkzeugschritt.weg` und der Aufruf. Die Pflichtfelder prüft `_im_schritt` vor jeder Wirkung, die Angaben danach
# spielen für diese Tests keine Rolle.
WERKZEUG_AUFRUFE = {
    "werkzeugschritt.git_richten": ("produkt.richten", lambda: werkzeugschritt.git_richten("web", "vorgang_offen")),
    "werkzeugschritt.integrieren": ("produkt.integrieren", lambda: werkzeugschritt.integrieren("S-99")),
    "werkzeugschritt.uebernahme": ("produkt.uebernahme", lambda: werkzeugschritt.uebernahme("Z-99")),
    "werkzeugschritt.produkt_anlegen": ("produkt.anlegen", lambda: werkzeugschritt.produkt_anlegen("neu-webseite")),
    "werkzeugschritt.produkt_regeln": ("produkt.regeln", lambda: werkzeugschritt.produkt_regeln("neu-webseite", ["unittest"])),
    "werkzeugschritt.team_anlegen": ("team.anlegen", lambda: werkzeugschritt.team_anlegen("A2", "A", "Webauftritt", "Ihr baut.", [])),
    "werkzeugschritt.agent_anlegen": ("team.einstellen", lambda: werkzeugschritt.agent_anlegen("a1-texte-9", "A1", "Texte", "Texte schreiben", "Du schreibst.")),
    "werkzeugschritt.pruefumgebung_bauen": ("pruefumgebung.bauen", lambda: werkzeugschritt.pruefumgebung_bauen()),
    "werkzeugschritt.kriterium_ergebnis": ("kriterium.ergebnis", lambda: werkzeugschritt.kriterium_ergebnis("Z-1", "k1", "erfuellt", "AS-1")),
}


class Werkzeug(Pflicht, sw.Wege, FirmaTest):
    """Aufbau ohne eigene Tests: ein Werkzeugschritt, den der Architekt unter DA-1 begonnen hat, und der Schalter des Gründers für die Befugnis."""
    S720_FREMDER_WEG = "chat"
    S720_FREMDE_GRUNDLAGE = "chat"

    def setUp(self):
        super().setUp()
        self.cli_handlung, self.aufruf = WERKZEUG_AUFRUFE[self.S720_HANDLUNG]
        self.schritt_id, self.da = self.begonnen()
        self.ein(werkzeugschritt.HANDLUNGEN.get(self.cli_handlung) or werkzeugschritt.HANDLUNGEN_S724[self.cli_handlung])

    @contextlib.contextmanager
    def im_werkzeugschritt(self):
        """Der Kontext, den die CLI für `--als architekt --dauerauftrag DA-n --werkzeugschritt AS-n` setzt (`werkzeugschritt.weg`)."""
        with self.architekt_sitzung(), kern.im_kontext(kern.plattform_kontext("cli")):
            kontext = self.ok(werkzeugschritt.weg(self.cli_handlung, als="architekt", werkzeugschritt=self.schritt_id, dauerauftrag_id=self.da))["kontext"]
            with kern.im_kontext(kontext):
                yield

    def s720_handlung(self):
        with self.im_werkzeugschritt():
            return self.aufruf()

    def s720_felder_im_schritt(self):
        """Positiv: im Kontext des Werkzeugschritts Akteur Architekt, Herkunft und Grundlage der Dauerauftrag, Ziel der Bezug, Weg dauerauftrag."""
        with self.im_werkzeugschritt():
            werte = kettenfelder.pruefen(self.S720_HANDLUNG, ziel=self.zeile_bezug())
        self.assertEqual((werte["akteur"], werte["herkunft"], werte["grundlage"], werte["weg"]), (sw.ARCHITEKT, self.da, self.da, "dauerauftrag"))

    def zeile_bezug(self):
        with kern.lesen() as db:
            return db.execute("SELECT bezug FROM aussenschritte WHERE id = ?", (self.schritt_id,)).fetchone()[0]


class S720GitRichten(Werkzeug):
    S720_HANDLUNG = "werkzeugschritt.git_richten"

    def test_s720_werkzeugschritt_git_richten_felder(self):
        self.s720_felder_im_schritt()

    def test_s720_grundlage_da2_widerrufen(self):
        """E2: Ein widerrufener Dauerauftrag ist keine Grundlage. DA-2 wird erteilt und widerrufen; als Grundlage verweigert `grundlage_ungueltig`."""
        self.assertEqual(self.erteilt(), "DA-2")
        with kern.transaktion() as db:
            db.execute("UPDATE dauerauftraege SET widerrufen = ? WHERE id = 'DA-2'", (kern.jetzt_iso(),))
        self.assertEqual(self.s720_verweigert("grundlage", "DA-2", "grundlage_ungueltig")["daten"]["dauerauftrag"], "widerrufen")

    def test_s720_werkzeugschritt_git_richten_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_werkzeugschritt_git_richten_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_werkzeugschritt_git_richten_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_werkzeugschritt_git_richten_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_werkzeugschritt_git_richten_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_werkzeugschritt_git_richten_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_werkzeugschritt_git_richten_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_werkzeugschritt_git_richten_weg_ungueltig(self):
        self.s720_weg_ungueltig()


class S720Integrieren(Werkzeug):
    S720_HANDLUNG = "werkzeugschritt.integrieren"

    def test_s720_werkzeugschritt_integrieren_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_werkzeugschritt_integrieren_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_werkzeugschritt_integrieren_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_werkzeugschritt_integrieren_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_werkzeugschritt_integrieren_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_werkzeugschritt_integrieren_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_werkzeugschritt_integrieren_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_werkzeugschritt_integrieren_weg_ungueltig(self):
        self.s720_weg_ungueltig()


class S720Uebernahme(Werkzeug):
    S720_HANDLUNG = "werkzeugschritt.uebernahme"

    def test_s720_werkzeugschritt_uebernahme_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_werkzeugschritt_uebernahme_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_werkzeugschritt_uebernahme_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_werkzeugschritt_uebernahme_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_werkzeugschritt_uebernahme_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_werkzeugschritt_uebernahme_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_werkzeugschritt_uebernahme_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_werkzeugschritt_uebernahme_weg_ungueltig(self):
        self.s720_weg_ungueltig()


class S720ProduktAnlegen(Werkzeug):
    S720_HANDLUNG = "werkzeugschritt.produkt_anlegen"

    def test_s720_werkzeugschritt_produkt_anlegen_felder(self):
        self.s720_felder_im_schritt()

    def test_s720_werkzeugschritt_produkt_anlegen_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_werkzeugschritt_produkt_anlegen_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_werkzeugschritt_produkt_anlegen_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_werkzeugschritt_produkt_anlegen_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_werkzeugschritt_produkt_anlegen_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_werkzeugschritt_produkt_anlegen_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_werkzeugschritt_produkt_anlegen_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_werkzeugschritt_produkt_anlegen_weg_ungueltig(self):
        self.s720_weg_ungueltig()


class S720ProduktRegeln(Werkzeug):
    S720_HANDLUNG = "werkzeugschritt.produkt_regeln"

    def test_s720_werkzeugschritt_produkt_regeln_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_werkzeugschritt_produkt_regeln_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_werkzeugschritt_produkt_regeln_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_werkzeugschritt_produkt_regeln_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_werkzeugschritt_produkt_regeln_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_werkzeugschritt_produkt_regeln_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_werkzeugschritt_produkt_regeln_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_werkzeugschritt_produkt_regeln_weg_ungueltig(self):
        self.s720_weg_ungueltig()


class S720TeamAnlegen(Werkzeug):
    S720_HANDLUNG = "werkzeugschritt.team_anlegen"

    def test_s720_werkzeugschritt_team_anlegen_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_werkzeugschritt_team_anlegen_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_werkzeugschritt_team_anlegen_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_werkzeugschritt_team_anlegen_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_werkzeugschritt_team_anlegen_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_werkzeugschritt_team_anlegen_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_werkzeugschritt_team_anlegen_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_werkzeugschritt_team_anlegen_weg_ungueltig(self):
        self.s720_weg_ungueltig()


class S720AgentAnlegen(Werkzeug):
    S720_HANDLUNG = "werkzeugschritt.agent_anlegen"

    def test_s720_werkzeugschritt_agent_anlegen_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_werkzeugschritt_agent_anlegen_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_werkzeugschritt_agent_anlegen_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_werkzeugschritt_agent_anlegen_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_werkzeugschritt_agent_anlegen_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_werkzeugschritt_agent_anlegen_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_werkzeugschritt_agent_anlegen_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_werkzeugschritt_agent_anlegen_weg_ungueltig(self):
        self.s720_weg_ungueltig()


class S720PruefumgebungBauen(Werkzeug):
    S720_HANDLUNG = "werkzeugschritt.pruefumgebung_bauen"

    def test_s720_werkzeugschritt_pruefumgebung_bauen_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_werkzeugschritt_pruefumgebung_bauen_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_werkzeugschritt_pruefumgebung_bauen_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_werkzeugschritt_pruefumgebung_bauen_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_werkzeugschritt_pruefumgebung_bauen_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_werkzeugschritt_pruefumgebung_bauen_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_werkzeugschritt_pruefumgebung_bauen_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_werkzeugschritt_pruefumgebung_bauen_weg_ungueltig(self):
        self.s720_weg_ungueltig()


class S720KriteriumErgebnis(Werkzeug):
    S720_HANDLUNG = "werkzeugschritt.kriterium_ergebnis"

    def test_s720_werkzeugschritt_kriterium_ergebnis_akteur_fehlt(self):
        self.s720_fehlt("akteur")

    def test_s720_werkzeugschritt_kriterium_ergebnis_herkunft_fehlt(self):
        self.s720_fehlt("herkunft")

    def test_s720_werkzeugschritt_kriterium_ergebnis_grundlage_fehlt(self):
        self.s720_fehlt("grundlage")

    def test_s720_werkzeugschritt_kriterium_ergebnis_ziel_fehlt(self):
        self.s720_fehlt("ziel")

    def test_s720_werkzeugschritt_kriterium_ergebnis_zeit_fehlt(self):
        self.s720_fehlt("zeit")

    def test_s720_werkzeugschritt_kriterium_ergebnis_weg_fehlt(self):
        self.s720_fehlt("weg")

    def test_s720_werkzeugschritt_kriterium_ergebnis_grundlage_ungueltig(self):
        self.s720_grundlage_ungueltig()

    def test_s720_werkzeugschritt_kriterium_ergebnis_weg_ungueltig(self):
        self.s720_weg_ungueltig()


class S720Wertevorrat(FirmaTest):
    """E1, E2, F2 und die Regel „nie mensch:gruender bei einer Agentenhandlung“ an `kettenfelder.pruefen` selbst."""

    def test_s720_wertevorrat_weg(self):
        """E1: kern.WEGE mit lauf und plattform, ohne „D“; je Handlung nur ihre Wege."""
        self.assertEqual(kettenfelder.WEGE, ("terminal", "stab_sitzung", "chat", "dauerauftrag", "vollmacht", "lauf", "plattform"))
        self.assertNotIn("D", kettenfelder.WEGE)
        for handlung, regel in kettenfelder.HANDLUNGEN.items():
            with self.subTest(handlung=handlung):
                self.assertTrue(regel["wege"] and set(regel["wege"]) <= set(kettenfelder.WEGE))
        self.assertEqual(kettenfelder.HANDLUNGEN["planung.go_vorab"]["wege"], ("terminal", "vollmacht"))
        self.assertEqual(kettenfelder.HANDLUNGEN["planung.go_vorab_fortgeschrieben"]["wege"], ("plattform",))
        self.assertEqual(kettenfelder.HANDLUNGEN["stab.rueckgabe"]["wege"], ("lauf", "stab_sitzung"))

    def test_s720_wertevorrat_grundlage(self):
        """E2: DA-n, Go vorab (GV-n), Freigabe mit Kennung (SVS-n, A-n), Chat-Klausel, Vollmacht, gruender_terminal; alles andere ohne Art."""
        for wert, art in (("DA-5", "dauerauftrag"), ("GV-1", "go_vorab"), ("SVS-3", "freigabe"), ("A-7", "freigabe"), ("chat", "chat"), ("chat:" + "a" * 64, "chat"),
                          ("vollmacht", "vollmacht"), ("vollmacht:0.18.0", "vollmacht"), ("gruender_terminal", "gruender_terminal"),
                          ("D", ""), ("DA-0", ""), ("x", ""), ("", ""), (None, ""), ("chat:kurz", "")):
            with self.subTest(wert=wert):
                self.assertEqual(kettenfelder.grundlage_art(wert), art)
        self.assertEqual(kettenfelder.grundlage_aus_kontext(architekt("chat")), "chat")
        self.assertEqual(kettenfelder.grundlage_aus_kontext({**architekt("dauerauftrag"), "auftrag": {"art": "dauerauftrag", "id": "DA-4"}}), "DA-4")
        self.assertEqual(kettenfelder.grundlage_aus_kontext(GRUENDER_TERMINAL), "gruender_terminal")
        for k in (STAB_LAUF, {**GRUENDER_TERMINAL, "herkunft": "sitzung:s-1"}, {**architekt("chat"), "architekt_weg": ""}, None):
            with self.subTest(kontext=k):
                self.assertEqual(kettenfelder.grundlage_aus_kontext(k), "")

    def pruefen(self, kontext, handlung, **angaben):
        with kern.im_kontext(kontext):
            try:
                return kettenfelder.pruefen(handlung, **angaben)
            except kern.Verweigert as fehler:
                return fehler.grund

    def test_s720_ohne_ziel_nur_zweites_auge(self):
        """F2: `ohne_ziel` gilt nur für stab.zweites_auge; jede andere Handlung verweigert `ziel_ungueltig`."""
        self.assertEqual(self.pruefen(STAB_LAUF, "stab.zweites_auge", grundlage="SVS-1", ziel=kettenfelder.OHNE_ZIEL)["ziel"], kettenfelder.OHNE_ZIEL)
        for handlung in ("stab.rueckgabe", "stab.epic_anlegen"):
            with self.subTest(handlung=handlung):
                self.assertEqual(self.pruefen(STAB_LAUF, handlung, grundlage="SVS-1", ziel=kettenfelder.OHNE_ZIEL), "ziel_ungueltig")
                self.assertEqual(self.pruefen(STAB_LAUF, handlung, grundlage="SVS-1", ziel=["Z-1", kettenfelder.OHNE_ZIEL]), "ziel_ungueltig")
        self.assertEqual(self.pruefen(GRUENDER_TERMINAL, "planung.go_vorab", ziel=[kettenfelder.OHNE_ZIEL]), "ziel_ungueltig")

    def test_s720_akteur_nie_mensch_bei_agentenhandlung(self):
        """k12: Akteur als Rolle, nie `mensch:gruender` bei einer Agentenhandlung (`fachtabellen.pruefen`); auch der Weg stimmt dann nicht."""
        echt = kettenfelder.felder
        with mock.patch.object(kettenfelder, "felder", lambda *a, **kw: {**echt(*a, **kw), "akteur": "mensch:gruender"}):
            self.assertEqual(self.pruefen(STAB_LAUF, "stab.rueckgabe", grundlage="SVS-1", ziel="Z-1"), "akteur_mensch_ohne_beleg")
        self.assertEqual(self.pruefen(GRUENDER_TERMINAL, "stab.rueckgabe", grundlage="SVS-1", ziel="Z-1"), "weg_ungueltig")

    def test_s720_befund_stab_grundlage_nur_svs(self):
        """Befund 1 (F1): Die Stab-Handlungen nehmen als Grundlage nur SVS-n; A-n verweigert `grundlage_ungueltig`."""
        for handlung in ("stab.rueckgabe", "stab.epic_anlegen", "stab.zweites_auge"):
            with self.subTest(handlung=handlung):
                self.assertEqual(self.pruefen(STAB_LAUF, handlung, grundlage="SVS-1", ziel="Z-1")["grundlage"], "SVS-1")
                self.assertEqual(self.pruefen(STAB_LAUF, handlung, grundlage="A-7", ziel="Z-1"), "grundlage_ungueltig")

    def test_s720_unbekannte_handlung_verweigert(self):
        self.assertEqual(self.pruefen(STAB_LAUF, "m.neu", ziel="Z-1"), "kettenfelder_unbekannt")
        with self.assertRaises(kern.Verweigert) as r, kern.im_kontext(None), mock.patch.dict("os.environ", {"COASE_AGENT": ""}):
            kettenfelder.pruefen("stab.rueckgabe", grundlage="SVS-1", ziel="Z-1")
        self.assertEqual(r.exception.grund, "identitaet_fehlt")


class S720Liste(unittest.TestCase):
    """k1 (c): Die Tests lesen die Handlungen aus der Liste; eine gelistete Handlung ohne Test je Pflichtfeld macht den Lauf rot."""

    def test_s720_jede_gelistete_handlung_hat_pflichttests(self):
        self.assertEqual(pflichttest_fehler(HANDLUNGEN, testnamen()), [])
        self.assertEqual(set(kettenfelder.HANDLUNGEN), set(HANDLUNGEN), "eine Regel je gelisteter Handlung, keine dazu")

    def test_s720_handlung_ohne_pflichttest_macht_rot(self):
        """Negativfall: eine neue Handlung ohne Regel und ohne Tests, ein fehlender Test und ein Beleg, den es nicht gibt."""
        namen = testnamen()
        fehler = pflichttest_fehler(["m.neu"], namen, {}, {})
        self.assertEqual(fehler[0], "regel_fehlt:m.neu")
        self.assertEqual(fehler[1:], [f"test_fehlt:m.neu:{n}" for n in pflichttests("m.neu", {})])
        self.assertEqual(len(fehler), 9)
        ohne = namen - {"test_s720_stab_rueckgabe_zeit_fehlt"}
        self.assertEqual(pflichttest_fehler(["stab.rueckgabe"], ohne), ["test_fehlt:stab.rueckgabe:test_s720_stab_rueckgabe_zeit_fehlt"])
        falsch = {"planung.go_vorab": {**BELEGT["planung.go_vorab"], "akteur": "plattformen/tests/test_fachtabellen.py::Planungen::test_gibt_es_nicht"}}
        self.assertEqual(pflichttest_fehler(["planung.go_vorab"], namen, falsch), ["beleg_unbekannt:planung.go_vorab:akteur"])
        self.assertIn("test_fehlt:planung.go_vorab:test_s720_planung_go_vorab_akteur_fehlt", pflichttest_fehler(["planung.go_vorab"], namen, {}))

    def test_s720_befund_go_vorab_akteur_eigener_test(self):
        """Befund 2: Der Beleg für den Akteur von planung.go_vorab prüft keine Weigerung; die Liste verlangt deshalb den Ergänzungstest, die Herkunft bleibt
        über S-416 belegt (verweigert_ohne_und_mit_alt)."""
        name = "test_s720_befund_planung_go_vorab_akteur_verweigert"
        self.assertEqual(ergaenzungen("planung.go_vorab"), [name])
        self.assertEqual(ergaenzungen("planung.go_vorab_fortgeschrieben"), [])
        self.assertEqual(pflichttest_fehler(["planung.go_vorab"], testnamen() - {name}), [f"test_fehlt:planung.go_vorab:{name}"])
        with mock.patch.object(S720GoVorab, "S720_HANDLUNG", "planung.go_vorab_fortgeschrieben"):
            self.assertIn(f"test_fehlt:planung.go_vorab:{name}", pflichttest_fehler(["planung.go_vorab"], testnamen()))

    def test_s720_befund_pflichttest_nach_handlung(self):
        """Befund 3: Ein Pflichttest zählt nur in der Klasse, die die Handlung seines Namens über S720_HANDLUNG ausführt. Setzt S720Integrieren die falsche
        Handlung, fehlen werkzeugschritt.integrieren alle Pflichttests."""
        with mock.patch.object(S720Integrieren, "S720_HANDLUNG", "werkzeugschritt.git_richten"):
            fehler = pflichttest_fehler(HANDLUNGEN, testnamen())
        self.assertEqual(fehler, [f"test_fehlt:werkzeugschritt.integrieren:{n}" for n in pflichttests("werkzeugschritt.integrieren")])
        self.assertEqual(pflichttest_fehler(HANDLUNGEN, testnamen()), [])


if __name__ == "__main__":
    unittest.main()
