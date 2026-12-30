"""S-469 (Z-38 A-k15, Feature F-172; Träger ON-k1 Rest, R-2, MP-R2-Regression): Der Codekatalog ist vollständig, mit Regressionstest.

k1: Jede Schreibstelle der festen Liste verwendet nur Codes aus model/codes.yaml bzw. Rückgabe-Arten aus `ergebnisse.RUECKGABE_ARTEN`. Ein unbekannter Code wird
auch über `bus.systemnachricht` und `bus.mitteilung` mit `code_unbekannt` verweigert (`Laufzeit`). Der Linter `codelint.py` findet am echten Stand 0 Codes
außerhalb des Katalogs und 0 Schreibstellen außerhalb des Registers `codelint.json` (`EchterStand`). Die Negativtests bauen je einen Fehler in eine Kopie des
Codes ein und lassen denselben Linter darüber laufen, wie tests/test_statuslint.py (`EingebauterFehler`). Notiz zu k1: Der Abschlusscode `'mensch'` in
`bus.erledigen_mensch` ist durch den Katalogcode `bus.MITWISSEN` ersetzt, ohne Migration (`Laufzeit.test_s469_notiz_…`, `EingebauterFehler.test_s469_notiz_…`).
A4: Das Testmodell `hilfe.kleines_modell` trägt die Codes, die die Plattform über systemnachricht und mitteilung sendet."""
import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, kleines_modell

import bus
import codelint
import kern

CODES_YAML = PLATTFORMEN_ORDNER.parent / "model" / "codes.yaml"
UNBEKANNT = "erfunden.nicht_im_katalog"
EINGEBAUT = "plattformen/takt.py::eingebaut"
# Die feste Liste aus k1 (ON-k1 Rest), abschließend aus dem installierten Code benannt (Antwort A1, A2 zu S-469): (Datei, Funktion, Art, Weg).
FESTE_LISTE = {
    ("plattformen/bus.py", "_einfuegen", "senden", "sql"),
    ("plattformen/bus.py", "code_senden", "senden", "bus._einfuegen"),
    ("plattformen/bus.py", "systemnachricht", "senden", "bus._einfuegen"),
    ("plattformen/bus.py", "mitteilung", "senden", "bus._einfuegen"),
    ("plattformen/bus.py", "plattform_senden", "senden", "bus._einfuegen"),
    ("plattformen/bus.py", "auftrag_an", "senden", "bus._einfuegen"),
    ("plattformen/bus.py", "erledigen", "abschluss", "sql"),
    ("plattformen/bus.py", "erledigen_mensch", "abschluss", "sql"),
    ("plattformen/bus.py", "mitteilung", "abschluss", "sql"),
    ("plattformen/bus.py", "erledigte_meldungen_schliessen", "abschluss", "sql"),  # S-1742: Meldungen an den Gründer zu beendeten Vorgängen, mit MITWISSEN
    ("plattformen/sitzung.py", "_beitrag_buchen", "abschluss", "sql"),
    ("plattformen/nachweis.py", "entscheidung_pruefen", "abschluss", "sql"),
    ("plattformen/retro_kaskade.py", "lehre_entschieden", "abschluss", "sql"),  # S-1353: Entscheiden schließt die Erinnerung mit MITWISSEN
    ("plattformen/zielphase.py", "_schliessen", "abschluss", "sql"),
    ("plattformen/zielphase.py", "_auftrag_schliessen", "abschluss", "sql"),
    ("plattformen/eskalation.py", "abschliessen", "abschluss", "sql"),
    ("plattformen/eskalation.py", "gegenstand_beendet", "abschluss", "sql"),  # S-822
    ("plattformen/takt.py", "_mahnungen_erledigen", "abschluss", "sql"),  # S-1666: nur eigene Mahnungen des Takts zum Gegenstand, mit MITWISSEN
    ("plattformen/stab_verben.py", "_auge_code", "abschluss", "sql"),  # S-725 Nachbesserung (Befund 1): der Stab schließt als zweites Auge mit MITWISSEN
    ("plattformen/ergebnisse.py", "rueckgabe_schreiben", "rueckgabe", "sql"),
    ("plattformen/backlog.py", "rueckgabe_buchen", "rueckgabe", "ergebnisse.rueckgabe_schreiben"),
    ("plattformen/backlog.py", "rueckgabe_etappenlauf", "rueckgabe", "ergebnisse.rueckgabe_schreiben"),
    ("plattformen/prueflauf.py", "_zurueckgeben", "rueckgabe", "ergebnisse.rueckgabe_schreiben"),
}


def katalog_yaml():
    return {e["id"]: e for e in yaml.safe_load(CODES_YAML.read_text(encoding="utf-8"))["codes"]}


class Laufzeit(FirmaTest):
    """k1, Laufzeit: Jeder Weg in den Eingang verweigert einen Code, der nicht im Katalog des Modells steht, bevor er etwas schreibt."""

    def verweigert(self, schreiben):
        with self.assertRaises(kern.Verweigert) as fehler:
            with kern.transaktion() as db:
                schreiben(db)
        return fehler.exception

    def zeilen(self, vorgang):
        """(Nachrichten, Journaleinträge) zu einem Vorgang."""
        with kern.lesen() as db:
            return (db.execute("SELECT COUNT(*) FROM nachrichten WHERE vorgang = ?", (vorgang,)).fetchone()[0],
                    db.execute("SELECT COUNT(*) FROM nachrichten_journal WHERE vorgang = ?", (vorgang,)).fetchone()[0])

    def test_s469_k1_systemnachricht_verweigert_unbekannten_code(self):
        with kern.transaktion() as db:
            bus.systemnachricht(db, "takt", "stabs-agent", "info.system.notice", "v-s469-gut", "Hinweis")
        for code in (UNBEKANNT, "info.erfunden", "mensch", ""):  # auch unter info.* nur, was im Katalog steht
            with self.subTest(code=code):
                fehler = self.verweigert(lambda db: bus.systemnachricht(db, "takt", "stabs-agent", code, "v-s469"))
                self.assertEqual((fehler.grund, fehler.daten), ("code_unbekannt", {"code": code}))
        self.assertEqual(self.zeilen("v-s469"), (0, 0), "eine Weigerung hinterlässt weder Nachricht noch Journal")
        self.assertEqual(self.zeilen("v-s469-gut"), (1, 1))

    def test_s469_k1_mitteilung_verweigert_unbekannten_code(self):
        with kern.transaktion() as db:
            bus.mitteilung(db, "takt", "stabs-agent", "meeting.schedule.internal", "v-s469-gut")
        for code in (UNBEKANNT, "info.erfunden", "mensch", ""):
            with self.subTest(code=code):
                fehler = self.verweigert(lambda db: bus.mitteilung(db, "takt", "stabs-agent", code, "v-s469"))
                self.assertEqual((fehler.grund, fehler.daten), ("code_unbekannt", {"code": code}))
        self.assertEqual(self.zeilen("v-s469"), (0, 0))
        self.assertEqual(self.zeilen("v-s469-gut"), (1, 1))

    def test_s469_k1_jeder_weg_verweigert_denselben_code(self):
        """Negativtest über alle Wege in den Eingang und den Abschluss eines Agenten: derselbe unbekannte Code, dieselbe Weigerung."""
        self.vorgaenge()
        with self.als("a1-autor-1"):
            self.nein(bus.code_senden("a1-po", UNBEKANNT, "V-1"), "code_unbekannt")
        with self.als("a1-po"):
            self.nein(bus.erledigen("N-1", UNBEKANNT), "code_unbekannt")
        wege = (("systemnachricht", lambda db: bus.systemnachricht(db, "takt", "a1-po", UNBEKANNT, "v-s469-wege")),
                ("mitteilung", lambda db: bus.mitteilung(db, "takt", "a1-po", UNBEKANNT, "v-s469-wege")),
                ("plattform_senden", lambda db: bus.plattform_senden(db, "takt", "a1-po", UNBEKANNT, "v-s469-wege")),
                ("auftrag_an", lambda db: bus.auftrag_an(db, "gruender", "a1-po", "Anhang", UNBEKANNT, "v-s469-wege")))
        for name, schreiben in wege:
            with self.subTest(weg=name):
                self.assertEqual(self.verweigert(schreiben).grund, "code_unbekannt")
        self.assertEqual(self.zeilen("v-s469-wege"), (0, 0))

    def test_s469_notiz_erledigen_mensch_schliesst_mit_katalogcode(self):
        """Notiz zu k1: Gruender schließt eine Nachricht an sich mit MITWISSEN (info.cc.awareness), nicht mehr mit `'mensch'`."""
        self.vorgaenge()
        with self.als("a1-autor-1"):
            kennung = self.ok(bus.code_senden("gruender", "decision.request.option", "V-1"))["id"]
        with self.als(None):
            self.ok(bus.erledigen_mensch("gruender", kennung))
        with kern.lesen() as db:
            zeile = db.execute("SELECT status, erledigt_code FROM nachrichten WHERE id = ?", (kennung,)).fetchone()
        self.assertEqual(tuple(zeile), ("erledigt", bus.MITWISSEN))
        self.assertIn(zeile["erledigt_code"], codelint.katalog())
        self.assertNotIn("mensch", codelint.katalog())

    def test_s469_a4_testmodell_traegt_die_sendecodes(self):
        """A4: Das Testmodell kennt die Codes, die die Plattform über systemnachricht und mitteilung sendet, mit Decke und Beziehung aus model/codes.yaml."""
        katalog, modell = katalog_yaml(), {e["id"]: e for e in kleines_modell()["codes"]}
        for code in ("meeting.contribute", "service.issue.report", "task.reminder.followup", "task.deliverable.request"):
            with self.subTest(code=code):
                self.assertIn(code, modell)
                self.assertEqual((modell[code]["decke"], modell[code]["beziehung"]), (katalog[code]["decke"], katalog[code]["beziehung"]))
                with kern.transaktion() as db:
                    bus.systemnachricht(db, "takt", "a1-po", code, f"v-s469-{code}")
                self.assertEqual(self.zeilen(f"v-s469-{code}"), (1, 1))


class EchterStand(unittest.TestCase):
    """k1, statisch: der Linter am echten Stand."""

    def test_s469_k1_linter_ohne_befund(self):
        """0 Codes außerhalb des Katalogs, 0 Rückgabe-Arten außerhalb von RUECKGABE_ARTEN, 0 Schreibstellen außerhalb des Registers."""
        self.assertEqual(codelint.pruefen(), [])

    def test_s469_k1_register_ist_die_feste_liste(self):
        gefunden, _, _ = codelint.untersuchen()
        register = {(s["datei"], s["funktion"], s["art"], s["weg"]) for s in codelint.laden()["stellen"]}
        self.assertEqual(register, FESTE_LISTE)
        self.assertEqual(set(gefunden), FESTE_LISTE)

    def test_s469_k1_registerzeilen_mit_story_und_art(self):
        daten = codelint.laden()
        self.assertEqual(set(daten["helfer"]), {"bus._einfuegen", "ergebnisse.rueckgabe_schreiben"})
        for zeile in daten["stellen"]:
            with self.subTest(stelle=f"{zeile['datei']}::{zeile['funktion']}"):
                self.assertIn(zeile["art"], codelint.ARTEN)
                self.assertTrue(zeile["story"].strip())

    def test_s469_k1_katalog_wie_codes_yaml(self):
        """Der Linter liest den Katalog ohne PyYAML; er kennt genau die Kennungen der Datei."""
        self.assertEqual(codelint.katalog(), frozenset(katalog_yaml()))
        self.assertIn(bus.MITWISSEN, codelint.katalog())
        self.assertNotIn("mensch", codelint.katalog())


class EingebauterFehler(unittest.TestCase):
    """Negativtests: je ein Fehler in einer Kopie des Codes, derselbe Linter."""

    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.wurzel = Path(ordner.name)
        for name, pfad in codelint.dateien(codelint.WURZEL).items():
            ziel = self.wurzel / name
            ziel.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pfad, ziel)
        for name in codelint.statuslint.ORDNER:
            (self.wurzel / name).mkdir(exist_ok=True)

    def anhaengen(self, datei, code):
        pfad = self.wurzel / datei
        pfad.write_text(pfad.read_text(encoding="utf-8") + "\n\n" + code + "\n", encoding="utf-8")

    def ersetzen(self, datei, alt, neu):
        pfad = self.wurzel / datei
        text = pfad.read_text(encoding="utf-8")
        self.assertEqual(text.count(alt), 1, alt)
        pfad.write_text(text.replace(alt, neu), encoding="utf-8")

    def paare(self, register=None, codes=None):
        return sorted((b["art"], b["ort"]) for b in codelint.pruefen(self.wurzel, register, codes))

    def test_s469_k1_unveraenderte_kopie_ist_gruen(self):
        self.assertEqual(codelint.pruefen(self.wurzel), [])

    def test_s1340_befunde_mit_und_ohne_gemerkten_baum_byteweise_gleich(self):
        def befunde():
            return json.dumps(codelint.pruefen(self.wurzel), ensure_ascii=False).encode("utf-8")

        for zeile in ("", 'def eingebaut(db, k):\n    bus.systemnachricht(db, "takt", "gruender", "erfunden.x", "v")\n    f = bus._einfuegen'):
            with self.subTest(fehler=bool(zeile)):
                self.anhaengen("plattformen/takt.py", zeile)
                with mock.patch.object(codelint.statuslint, "_lesen_text", codelint.statuslint._lesen_text.__wrapped__):
                    ohne = befunde()
                self.assertEqual(befunde(), ohne)
                self.assertEqual(befunde(), ohne)  # zweiter Durchgang: alles gemerkt
                self.assertEqual(ohne != b"[]", bool(zeile))

    def test_s1340_geaenderte_datei_nach_dem_ersten_lesen_ist_rot(self):
        self.assertEqual(self.paare(), [])
        self.anhaengen("plattformen/takt.py", 'def eingebaut(db, k):\n    bus.systemnachricht(db, "takt", "gruender", "erfunden.x", "v")')
        self.assertEqual(self.paare(), [("code_unbekannt", EINGEBAUT)])
        self.ersetzen("plattformen/takt.py", "erfunden.x", "erfunden.y")  # gleiche Länge, wieder ein neuer Stand
        self.assertEqual([b["code"] for b in codelint.pruefen(self.wurzel)], ["erfunden.y"])

    def test_s469_k1_unbekannter_code_je_sendeweg_rot(self):
        faelle = {
            "systemnachricht": 'bus.systemnachricht(db, "takt", "gruender", "erfunden.x", "v")',
            "mitteilung": 'bus.mitteilung(db, "takt", "gruender", "erfunden.x", "v")',
            "plattform_senden": 'bus.plattform_senden(db, "takt", "gruender", code="erfunden.x", vorgang="v")',
            "code_senden": 'bus.code_senden("a1-po", "erfunden.x", "V-1")',
            "auftrag_an": 'bus.auftrag_an(db, "gruender", "a1-po", "Anhang", code="erfunden.x")',
            "erledigen": 'bus.erledigen("N-1", "erfunden.x")',
            "alias": 'import bus as bus_s469\n    bus_s469.systemnachricht(db, "takt", "gruender", "mensch", "v")',
        }
        for name, zeile in faelle.items():
            with self.subTest(weg=name):
                self.setUp()
                self.anhaengen("plattformen/takt.py", f"def eingebaut(db, k):\n    {zeile}")
                self.assertEqual(self.paare(), [("code_unbekannt", EINGEBAUT)])

    def test_s469_befund_from_import_sendeweg_rot(self):
        """Nachbesserung, Befund 1: Ein per `from bus import <weg>` (auch mit `as`, auf Modulebene oder in der Funktion) importierter Sendeweg mit einem
        Code außerhalb des Katalogs macht den Linter rot, wie `bus.<weg>(...)`. Gegenprobe: derselbe Weg mit einem Katalogcode bleibt grün."""
        faelle = {
            "modulebene": ("from bus import systemnachricht", 'systemnachricht(db, "takt", "gruender", "erfunden.x", "v")'),
            "funktion": ("", 'from bus import mitteilung\n    mitteilung(db, "takt", "gruender", "erfunden.x", "v")'),
            "alias": ("from bus import plattform_senden as ps", 'ps(db, "takt", "gruender", code="erfunden.x", vorgang="v")'),
            "paket": ("from plattformen.bus import code_senden", 'code_senden("a1-po", "erfunden.x", "V-1")'),
        }
        for name, (kopf, zeile) in faelle.items():
            with self.subTest(fall=name):
                self.setUp()
                self.anhaengen("plattformen/takt.py", f"{kopf}\n\n\ndef eingebaut(db, k):\n    {zeile}")
                self.assertEqual(self.paare(), [("code_unbekannt", EINGEBAUT)])
        self.setUp()
        self.anhaengen("plattformen/takt.py", 'from bus import systemnachricht\n\n\ndef eingebaut(db, k):\n'
                                              '    systemnachricht(db, "takt", "gruender", "info.system.notice", "v")')
        self.assertEqual(self.paare(), [])

    def test_s469_k1_konstante_als_code_rot(self):
        """Ein Name zählt wie ein Literal, wenn er eine Konstante des Moduls ist, auch `bus.NAME`; ein Parameter nicht (Gegenprobe)."""
        self.anhaengen("plattformen/takt.py", 'S469_CODE = "erfunden.x"\n\n\ndef eingebaut(db, k):\n    bus.systemnachricht(db, "takt", "gruender", S469_CODE, "v")')
        self.assertEqual(self.paare(), [("code_unbekannt", EINGEBAUT)])
        self.setUp()
        self.anhaengen("plattformen/bus.py", 'S469_CODE = "erfunden.y"')
        self.anhaengen("plattformen/takt.py", 'def eingebaut(db, k):\n    bus.mitteilung(db, "takt", "gruender", bus.S469_CODE, "v")')
        self.assertEqual(self.paare(), [("code_unbekannt", EINGEBAUT)])
        self.setUp()
        self.anhaengen("plattformen/takt.py", 'def eingebaut(db, code):\n    bus.systemnachricht(db, "takt", "gruender", code, "v")')
        self.assertEqual(self.paare(), [])

    def test_s469_notiz_mensch_wieder_eingebaut_rot(self):
        """Notiz zu k1: Der alte Abschlusscode `'mensch'` in `bus.erledigen_mensch` ist kein Katalogcode; die Kopie mit ihm ist rot."""
        self.ersetzen("plattformen/bus.py", "erledigt_code = ?, erledigt_ts = ? WHERE id = ?\", (MITWISSEN, kern.jetzt_iso(), id))",
                      "erledigt_code = 'mensch', erledigt_ts = ? WHERE id = ?\", (kern.jetzt_iso(), id))")
        self.assertEqual(self.paare(), [("code_unbekannt", "plattformen/bus.py::erledigen_mensch"), ("pruefung_fehlt", "plattformen/bus.py::erledigen_mensch")])

    def test_s469_k1_katalogpruefung_entfernt_rot(self):
        """Fehlt die Katalogprüfung in systemnachricht oder mitteilung, ist der Linter rot (`pruefung` im Register)."""
        for funktion, zeile in (("systemnachricht", "    _code_pruefen(code)  # S-469: ohne Prüfung gegen den Absender, aber nie ohne Katalog\n"),
                                ("mitteilung", "    _code_pruefen(code)  # S-469: vor dem Schreiben, eine Weigerung hinterlässt keine Zeile\n")):
            with self.subTest(funktion=funktion):
                self.setUp()
                self.ersetzen("plattformen/bus.py", zeile, "")
                self.assertEqual(self.paare(), [("pruefung_fehlt", f"plattformen/bus.py::{funktion}")])

    def test_s469_k1_schreibstelle_ausserhalb_des_registers_rot(self):
        faelle = (
            ("plattformen/backlog.py", 'db.execute("INSERT INTO nachrichten (id, von, an, code) VALUES (?, ?, ?, ?)", (k, k, k, k))', "senden", "sql"),
            ("plattformen/takt.py", "db.execute(\"UPDATE nachrichten SET status = 'erledigt', erledigt_code = ? WHERE id = ?\", (k, k))", "abschluss", "sql"),
            ("plattformen/takt.py", 'db.execute("update or ignore nachrichten set code = ? where id = ?", (k, k))', "abschluss", "sql"),
            ("plattformen/takt.py", 'db.execute("INSERT OR REPLACE INTO rueckgaben (id, art) VALUES (?, ?)", (k, k))', "rueckgabe", "sql"),
            ("plattformen/takt.py", "bus._einfuegen(db, 'takt', 'gruender', k, 'auto', 'v')", "senden", "bus._einfuegen"),
            ("plattformen/takt.py", "ergebnisse.rueckgabe_schreiben(db, k, 1, 'infra', 'takt')", "rueckgabe", "ergebnisse.rueckgabe_schreiben"),
        )
        for datei, zeile, art, weg in faelle:
            with self.subTest(zeile=zeile):
                self.setUp()
                self.anhaengen(datei, f"def eingebaut(db, k):\n    {zeile}")
                befunde = codelint.pruefen(self.wurzel)
                self.assertEqual([(b["art"], b["ort"], b["stelle_art"], b["weg"]) for b in befunde],
                                 [("nicht_im_register", f"{datei}::eingebaut", art, weg)])

    def test_s469_k1_andere_spalten_und_tabellen_sind_keine_schreibstelle(self):
        """Gegenprobe: Status, Priorität, das Journal, Lesen und ein Code nur im WHERE sind keine Schreibstelle eines Codes."""
        self.anhaengen("plattformen/takt.py", "def eingebaut(db, k):\n"
                                              "    db.execute(\"UPDATE nachrichten SET prio = 1, status = 'verworfen' WHERE code = 'erfunden.x'\")\n"
                                              "    db.execute('INSERT INTO nachrichten_journal (nachricht) VALUES (?)', (k,))\n"
                                              "    db.execute(\"SELECT * FROM nachrichten WHERE erledigt_code = 'erfunden.x'\")\n"
                                              "    bus.eingang_mensch('gruender')")
        self.assertEqual(self.paare(), [])

    def test_s469_k1_rueckgabe_art_ausserhalb_rot(self):
        faelle = (
            ("backlog.rueckgabe_buchen(db, k, art='erfunden', ursache='bau')", [("rueckgabe_art_unbekannt", EINGEBAUT)]),
            ("ergebnisse.rueckgabe_schreiben(db, k, 1, 'prueflauf_grenze', 'takt')", [("nicht_im_register", EINGEBAUT), ("rueckgabe_art_unbekannt", EINGEBAUT)]),
            ("ergebnisse.rueckgabe_schreiben(db, k, 1, 'prueflauf_grenze', 'takt', automatisch=True)", [("nicht_im_register", EINGEBAUT)]),
            ("backlog.rueckgabe_buchen(db, k, 'rueckgabe', 'infra', ursache='bau')", []),
        )
        for zeile, erwartet in faelle:
            with self.subTest(zeile=zeile):
                self.setUp()
                self.anhaengen("plattformen/takt.py", f"def eingebaut(db, k):\n    {zeile}")
                self.assertEqual(self.paare(), erwartet)

    def test_s469_k1_registerfehler_rot(self):
        """Eine Stelle ohne Zeile, eine Zeile ohne Stelle, doppelt, ohne Story, mit unbekannter Art."""
        stand = codelint.laden()
        index = next(i for i, s in enumerate(stand["stellen"]) if s["funktion"] == "erledigen_mensch")
        ohne = copy.deepcopy(stand)
        del ohne["stellen"][index]
        self.assertEqual(self.paare(ohne), [("nicht_im_register", "plattformen/bus.py::erledigen_mensch")])
        mehr = copy.deepcopy(stand)
        mehr["stellen"].append({"datei": "plattformen/bus.py", "funktion": "eingang", "art": "senden", "weg": "sql", "story": "S-469", "pruefung": ""})
        self.assertEqual(self.paare(mehr), [("register_ohne_stelle", "plattformen/bus.py::eingang")])
        doppelt = copy.deepcopy(stand)
        doppelt["stellen"].append(copy.deepcopy(stand["stellen"][index]))
        self.assertEqual(self.paare(doppelt), [("register_doppelt", "plattformen/bus.py::erledigen_mensch")])
        leer = copy.deepcopy(stand)
        leer["stellen"][index]["story"] = " "
        self.assertEqual(self.paare(leer), [("ohne_story", "plattformen/bus.py::erledigen_mensch")])
        fremd = copy.deepcopy(stand)
        fremd["stellen"][index]["art"] = "versand"
        ort = "plattformen/bus.py::erledigen_mensch"
        self.assertEqual(self.paare(fremd), [("art_unbekannt", ort), ("nicht_im_register", ort), ("register_ohne_stelle", ort)])

    def test_s469_k1_helfer_unter_anderem_namen_rot(self):
        for zeile in ("f = bus._einfuegen\n    f(db)", "from ergebnisse import rueckgabe_schreiben as s\n    s(db)"):
            with self.subTest(zeile=zeile):
                self.setUp()
                self.anhaengen("plattformen/takt.py", f"def eingebaut(db, k):\n    {zeile}")
                self.assertEqual(self.paare(), [("helfer_verweis", EINGEBAUT)])

    def test_s469_k1_signatur_eines_wegs_geaendert_rot(self):
        """Steht `code` nicht mehr an der Stelle, an der der Linter es liest, ist er rot statt blind."""
        self.ersetzen("plattformen/bus.py", "def systemnachricht(db, von, an, code, vorgang,", "def systemnachricht(db, von, empfaenger, an, code, vorgang,")
        self.assertEqual(self.paare(), [("weg_signatur", "plattformen/bus.py::systemnachricht")])

    def test_s469_k1_ohne_katalog_rot(self):
        arten = {art for art, _ in self.paare(codes=frozenset())}
        self.assertIn("katalog_leer", arten)
        self.assertIn("code_unbekannt", arten)


if __name__ == "__main__":
    unittest.main()
