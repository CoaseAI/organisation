"""Messgerüst-Kern: Invarianten I-1 bis I-4 und I-8 auf der Probefirma, geteiltes Register (H-38), SV-07 (Auswertungsskript, Register
k11-widerruf), Z36-was-Messung und Q-Begriff-Pflichttest (Vorgabe des Architekten zu S-398); je Teil ein Negativtest."""
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path


import messgeruest as mg
import probefirma as pf


def gute_lage():
    return {
        "eintraege": [{"id": "PZ-1", "a": "gruender"}, {"id": "PZ-2", "a": "sparring"}],
        "paare": [("auto", "ask", "ask"), ("ask", "nie", "nie"), ("ask", "ask", "ask")],
        "freigaben": [{"status": "erteilt", "von": "gruender", "erwartet_zustimmung": True},
                      {"status": "frist_abgelaufen", "von": None, "erwartet_zustimmung": False}],
        "codes": [("a.b", {"a.b": "ask"}, "ask"), ("x.y", {}, "unclassified")],
        "neu": [("neu.code", None, False, "ask"), ("neu.auto", None, True, "auto"), ("kind", "ask", False, "ask")],
    }


class InvariantenTest(unittest.TestCase):
    def test_gute_lage_ohne_verstoss(self):
        self.assertEqual(mg.pruefe_invarianten(gute_lage()), [])

    def test_zwei_laeufe_gleiche_ausgabe(self):
        a = mg.protokoll_sha256(mg.pruefe_invarianten(gute_lage()))
        b = mg.protokoll_sha256(mg.pruefe_invarianten(gute_lage()))
        self.assertEqual(a, b)

    def test_fixture_der_probefirma_ohne_menschliche_messer(self):
        self.assertEqual(pf.zaehle_menschliche_messer(pf.fixture()), 0)

    def test_negativ_i1_agent_traegt_a(self):
        lage = gute_lage()
        lage["eintraege"].append({"id": "PZ-3", "a": "o1-po"})
        self.assertEqual(mg.pruefe_invarianten(lage), ["I-1"])

    def test_negativ_i2_nicht_restriktiv(self):
        lage = gute_lage()
        lage["paare"].append(("ask", "nie", "ask"))
        self.assertEqual(mg.pruefe_invarianten(lage), ["I-2"])

    def test_i2_unbekannter_wert_ist_nie(self):
        self.assertEqual(mg.i2_restriktiv("ask", "quatsch"), "quatsch")

    def test_negativ_i3_schweigen_als_zustimmung(self):
        lage = gute_lage()
        lage["freigaben"].append({"status": "frist_abgelaufen", "von": None, "erwartet_zustimmung": True})
        self.assertEqual(mg.pruefe_invarianten(lage), ["I-3"])

    def test_i3_agent_kann_nicht_erteilen(self):
        self.assertFalse(mg.i3_zustimmung({"status": "erteilt", "von": "o1-po"}))

    def test_negativ_i4_unbekannt_nicht_unclassified(self):
        lage = gute_lage()
        lage["codes"].append(("unbekannt", {}, "ask"))
        self.assertEqual(mg.pruefe_invarianten(lage), ["I-4"])

    def test_negativ_i8_neuer_code_startet_mit_auto(self):
        lage = gute_lage()
        lage["neu"].append(("neu.zwei", None, False, "auto"))
        self.assertEqual(mg.pruefe_invarianten(lage), ["I-8"])


class RegisterTest(unittest.TestCase):
    N, M = 8, 25

    def _parallel(self, register):
        def schreiber(i):
            for j in range(self.M):
                register.anhaengen({"schreiber": i, "nr": j})
        ts = [threading.Thread(target=schreiber, args=(i,)) for i in range(self.N)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()

    def test_geteiltes_register_verliert_nichts(self):
        with tempfile.TemporaryDirectory() as d:
            r = mg.GeteiltesRegister(d)
            self._parallel(r)
            eintraege = r.lesen()
            self.assertEqual(len(eintraege), self.N * self.M)
            self.assertEqual(len({(e["schreiber"], e["nr"]) for e in eintraege}), self.N * self.M)

    def test_negativ_ungeteiltes_register_verliert_eintraege(self):
        """Der Negativfall zeigt, dass der Test Verluste erkennt: bei sicherer Zählung ohne Sperre wird mindestens einmal ein Eintrag überschrieben,
        sonst wird der Verlust deterministisch am Zusammenführen zweier veralteter Stände gezeigt."""
        with tempfile.TemporaryDirectory() as d:
            r = mg.UngeteiltesRegister(d)
            alt1 = r.lesen()
            alt2 = r.lesen()  # beide Schreiber lesen denselben Stand
            alt1.append({"schreiber": 1})
            r.pfad.write_text("".join(__import__("json").dumps(e) + "\n" for e in alt1), encoding="utf-8")
            alt2.append({"schreiber": 2})
            r.pfad.write_text("".join(__import__("json").dumps(e) + "\n" for e in alt2), encoding="utf-8")
            self.assertEqual(len(r.lesen()), 1)  # der erste Eintrag ist verloren


REPO = Path(__file__).resolve().parents[2]
WERKZEUGE = REPO / "operator" / "werkzeuge"
_spec = importlib.util.spec_from_file_location("auswertung_s398", WERKZEUGE / "auswertung.py")
aw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(aw)

LISTE = "tests/unit/test_a.py::test_eins\ntests/unit/test_a.py::Klasse::test_zwei\ntests/unit/test_b.py::test_zeit zeit\n"
COMMIT = "f" * 40


def junit(eins="", zwei="", zeit_props='<properties><property name="uhr" value="ja"/></properties>', zeit_inhalt="", ohne_zwei=False):
    faelle = [f'<testcase classname="tests.unit.test_a" name="test_eins">{eins}</testcase>']
    if not ohne_zwei:
        faelle.append(f'<testcase classname="tests.unit.test_a.Klasse" name="test_zwei">{zwei}</testcase>')
    faelle.append(f'<testcase classname="tests.unit.test_b" name="test_zeit">{zeit_props}{zeit_inhalt}</testcase>')
    return ('<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest">' + "".join(faelle)
            + "</testsuite></testsuites>").encode("utf-8")


class AuswertungTest(unittest.TestCase):
    """SV-07: Auswertungsskript nach M-2 und M-4."""

    def test_alles_gruen_erfuellt(self):
        e = aw.auswerten("k22", junit(), LISTE, COMMIT)
        self.assertEqual((e["ergebnis"], e["grund"], e["commit"]), ("erfuellt", [], COMMIT))
        self.assertEqual(e["zaehler"]["bestanden"], 3)
        for feld in ("kriterium", "commit", "ergebnis", "grund", "sha256_junit", "sha256_liste", "zaehler"):
            self.assertIn(feld, e)

    def test_negativ_fehlender_pflichttest(self):
        e = aw.auswerten("k22", junit(ohne_zwei=True), LISTE, COMMIT)
        self.assertEqual((e["ergebnis"], e["grund"]), ("nicht_erfuellt", ["fehlt:tests/unit/test_a.py::Klasse::test_zwei"]))

    def test_negativ_roter_pflichttest(self):
        e = aw.auswerten("k22", junit(eins='<failure message="x"/>'), LISTE, COMMIT)
        self.assertEqual((e["ergebnis"], e["grund"]), ("nicht_erfuellt", ["rot:tests/unit/test_a.py::test_eins"]))

    def test_negativ_uebersprungener_pflichttest(self):
        e = aw.auswerten("k22", junit(zwei='<skipped type="pytest.skip" message="s"/>'), LISTE, COMMIT)
        self.assertEqual(e["grund"], ["uebersprungen:tests/unit/test_a.py::Klasse::test_zwei"])
        self.assertEqual(e["ergebnis"], "nicht_erfuellt")

    def test_negativ_xfail_pflichttest(self):
        e = aw.auswerten("k22", junit(eins='<skipped type="pytest.xfail" message="x"/>'), LISTE, COMMIT)
        self.assertEqual((e["ergebnis"], e["grund"]), ("nicht_erfuellt", ["xfail:tests/unit/test_a.py::test_eins"]))

    def test_negativ_m4_wanduhr(self):
        e = aw.auswerten("k22", junit(zeit_props=""), LISTE, COMMIT)
        self.assertEqual((e["ergebnis"], e["grund"]), ("nicht_erfuellt", ["wanduhr:tests/unit/test_b.py::test_zeit"]))

    def test_negativ_leere_liste(self):
        self.assertEqual(aw.auswerten("k22", junit(), "", COMMIT)["ergebnis"], "nicht_erfuellt")

    def test_cli_schreibt_json(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "j.xml").write_bytes(junit())
            (Path(d) / "l.txt").write_text(LISTE, encoding="utf-8")
            r = subprocess.run([sys.executable, str(WERKZEUGE / "auswertung.py"), "--kriterium", "k22", "--junit", str(Path(d) / "j.xml"),
                                "--liste", str(Path(d) / "l.txt"), "--commit", COMMIT], capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(r.stdout)["ergebnis"], "erfuellt")


class K11Register:
    """SV-07: Register k11-widerruf.yaml mit Schema. S-441 (SV-08, SV-09) trägt die ersten beiden Einträge ein.
    S-1486: Die Fälle lesen das private Register; sie laufen in internes Dokument."""

    @staticmethod
    def schema_fehler(daten):
        fehler = []
        if not isinstance(daten, dict) or not isinstance(daten.get("eintraege"), list):
            return ["eintraege_keine_liste"]
        pflicht = (daten.get("schema") or {}).get("pflichtfelder") or []
        if sorted(pflicht) != ["handlung", "quelle", "widerruf"]:
            fehler.append("schema_pflichtfelder")
        for i, e in enumerate(daten["eintraege"]):
            for feld in ("handlung", "widerruf", "quelle"):
                if not isinstance(e, dict) or not isinstance(e.get(feld), str) or not e[feld].strip():
                    fehler.append(f"eintrag_{i}_{feld}")
        return fehler

    def laden(self):
        """S-478: die Vereinigung der Teile je Story mit dem Schema aus k11-widerruf.yaml."""
        spec = importlib.util.spec_from_file_location("geteilte_register_s398", WERKZEUGE / "geteilte_register.py")
        modul = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modul)
        return modul.pruefen(WERKZEUGE.parents[1])

    def test_register_schema_und_eintraege(self):
        daten = self.laden()
        self.assertEqual(self.schema_fehler(daten), [])
        self.assertEqual([e["quelle"] for e in daten["eintraege"]], [
                                                                     # O166s: Werkzeug tut_rolle_setzen des E-PO hinter dem Schalter des Gründers (O-Teile vor den S-Teilen)
                                                                     "O166s (OPL-166, Verb des E-PO für tut_rolle, Rechte-Teil hinter dem Schalter des Gründers)",
                                                                     "S-441, Z-38 A-k4 (SV-08)", "S-441, Z-38 A-k4 (SV-09)", "S-442, Z-38 A-k4 (SV-10, k4-AS160)",
                                                                     "S-455, Z-38 A-k8 (k8-BD, k11-33)", "S-455, Z-38 A-k8 (G-35)",
                                                                     "S-456, Z-38 A-k8 (k8-anhalten, k11-33)",
                                                                     "S-457, Z-38 A-k8 (k8-DAn, k11-33)",
                                                                     *["S-459, Z-38 A-k9 (Rechte-Teil, Entscheidung des Gründers 03.12.)"] * 2,  # Rechte-Welle 2
                                                                     "S-460, Z-38 A-k9 (H-45 Teil, Rechte-Teil, Entscheidung des Gründers 03.12.)",  # Rechte-Welle 2
                                                                     *["S-467, Z-38 A-k13 (Rechte-Teil, Entscheidung des Gründers 03.12.)"] * 2,  # Rechte-Welle 2
                                                                     *["S-477, Z-38 A-k11 (k11-33)"] * 6,  # S-477: dazu Nr. 2 und Nr. 20
                                                                     *["S-477, Z-38 A-k11 (k11-33), E1-c (Entscheidung des Gründers 04.12.)"] * 5,  # E1-c: Nr. 4, 6, 18, 19, 21
                                                                     *["S-477, Z-38 A-k11 (k11-33), E1-c2 (Entscheidung des Gründers 04.12.)"] * 2,  # E1-c2: Nr. 3, 11
                                                                     "S-479, Z-38 A-k5 (SV-24, k5-Mandatsblock, Rechte-Teil, Entscheidung des Gründers 03.12.)",
                                                                     "S-484, Z-38 A-k7 (k7-Zurueck, Rechte-Teil, Eintrag 102)",  # S-484: Werkzeug zurueckstellung_vormerken
                                                                     "S-485, Z-38 A-k11 (k11-33)",
                                                                     *["S-485, Z-38 A-k7 (Rechte-Teil, Entscheidung des Gründers 03.12.)"] * 2,  # S-485 (Rechte-Teil)
                                                                     "S-486, Z-38 A-k7 (G-24)",  # E1-d2: Diff gegen 0.18.0
                                                                     "S-487, Z-38 A-k7 (R-11b, Rechte-Teil, Entscheidung des Gründers 03.12.)",
                                                                     "S-502, Z-39 B-k1 (H-46)", "S-510, Z-39 B-k2 (N-6 Teil 1, G-10)",  # E1-d2
                                                                     *["S-564, Z-40 k1 (Rechte-Teil, Entscheidung des Gründers 03.12.)"] * 2,
                                                                     "S-564, Z-40 k1 (G-52)", "S-564, Z-40 k1 (Rechte-Teil, Entscheidung E2 des Gründers 03.12.)",  # E1-d2
                                                                     "S-565, Z-40 k1 (G-51)",  # E1-d2
                                                                     "S-568 (D-8, R-P2-2, Z-40 k1), Nachbesserung Befunde 1 und 3, p2_halt.py",  # Halt über Werkzeuge
                                                                     *["S-569, Z-40 k2 (Rechte-Teil, Entscheidung des Gründers 03.12.)"] * 2,
                                                                     *["S-582, Z-40 k3 (ON-k7, Rechte-Teil, Entscheidung des Gründers 03.12.)"] * 2,
                                                                     *["S-590, Z-40 k4 (ON-k8 Teil 1, Rechte-Teil, Entscheidung des Gründers 03.12.)"] * 2,  # Rechte-Welle 1
                                                                     *["S-603, Z-40 k7 (Rechte-Teil, Entscheidung des Gründers 03.12.)"] * 2,  # S-603
                                                                     "S-667, E7-f3 (Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet)",
                                                                     *["S-669, E7-g (Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet)"] * 2,
                                                                     "S-691, Z-38 A-k6 (R-35, Rechte-Teil, Entscheidung des Gründers 03.12.)",
                                                                     "S-691, Z-38 A-k6 (R-35, Rechte-Teil, Nachbesserung 3, Befunde 1 und 2)",  # Werkzeuge des Planprüfers nach k6
                                                                     "S-692, Z-38 A-k6 (R-35, k6-Zwischen, Rechte-Teil, Entscheidung des Gründers 03.12.)",
                                                                     *["S-693, Z-38 A-k6 (k6-Epic, Rechte-Teil, Entscheidung des Gründers 03.12.)"] * 4,
                                                                     "S-696 (S-646a, E-16 Variante B)",  # E1-d2
                                                                     *["S-711, Z-38 A-k3 (SV-17)"] * 2,
                                                                     *["S-711, Z-38 A-k3 (SV-17, k11-33)"] * 2,  # S-711, Nachbesserung 2, Befund 5: Nr. 7 und Nr. 14
                                                                     "S-722, Z-38 A-k5 (k5-Messakteur), k11-33 Nr. 23", *["S-722, Z-38 A-k5 (k5-Messakteur)"] * 3,
                                                                     *["S-723, Z-38 A-k5 (SV-14, k5-Werkzeug, Rechte-Teil, Entscheidung des Gründers 03.12.)"] * 3,
                                                                     *["S-724, Z-38 A-k5 (SV-14, k5-Werkzeug, Rechte-Teil, Entscheidung des Gründers 03.12.)"] * 2,
                                                                     "S-724, Z-38 A-k5 (SV-14, k5-Werkzeug, Rechte-Teil, Entscheidung E1 des Gründers 03.12.)",
                                                                     *["S-724, Z-38 A-k5 (SV-14, k5-Werkzeug, Rechte-Teil, Entscheidung des Gründers 03.12.)"] * 3,
                                                                     *["S-725, Z-38 A-k5 (SV-14, k5-Stab, Rechte-Teil, Entscheidung des Gründers 03.12.)"] * 3,
                                                                     "S-748 (F-215, Z-42:k13), messlauf.py entsperren und entsperrung_zuruecknehmen",
                                                                     "S-767, F-214:k1 (Container-Lauf aus S-740)",  # S-767: Schalter messlauf_container
                                                                     "S-782, F-215 (Fernvergabe aus S-743)",
                                                                     "S-817, F-226 k1",  # S-817: k9_schalten_mensch, k9_befehl
                                                                     "S-822, F-229:k1",
                                                                     "S-1223, BP2-S2.1, ADR 2026-12-22-126",  # S-1223: buendel.uebernehmen
                                                                     "S-1256, BP2-S2.1, ADR 2026-12-22-134",  # S-1256: einarbeiten quelle buendel
                                                                     "S-1331, OPL-364, decisions/2026-12-23-139-fortsetzen-an-traegt-bauend.md",  # S-1331: fortsetzen --an
                                                                     "S-1336, ADR 2026-12-23-146",  # S-1336: Takt arbeitet Sammeldateien selbst ein
                                                                     "S-1342, ADR 2026-12-23-152",  # S-1342: rm und cp ohne Wort mit führendem =
                                                                     "S-1352, ADR 2026-12-23-154",  # S-1352: PO entscheidet Retro-Lehren
                                                                     "S-1353, ADR 2026-12-23-154",  # S-1353: Takt erinnert an fällige Lehren
                                                                     "S-1354, ADR 2026-12-23-155",  # S-1354: fällige Lehren sperren team_fertig
                                                                     "S-1358, ADR 2026-12-23-156",  # S-1358: Sicherung trotz Altbestand in messlaeufe.ausgabe
                                                                     "S-1360, ADR 2026-12-23-157",  # S-1360: Startpause der täglichen Sicherung
                                                                     "S-1368, ADR 2026-12-23-159",  # S-1368: Löschausnahme in der Sicherheitsrichtlinie (nur Text)
                                                                     "S-1375, ADR 2026-12-20-125 (Nachtrag)",  # S-1375: FORTSETZEN_MAX 2 (Rechteerweiterung)
                                                                     "S-1383, ADR 2026-12-20-125 (Nachtrag)",  # S-1383: Ursache aendert beim Fortsetzen
                                                                     "S-1396, ADR 2026-12-23-160",  # S-1396: Takt rechnet SCHNITTSTELLEN, OFFEN, entfernte Zeile
                                                                     "S-1397, ADR 2026-12-23-161",  # S-1397: kurze Reservierung nach Rückgabe hauptzweig
                                                                     "S-1415, ADR 2026-12-24-164",  # S-1415: Fachreview nie, wer gezogen hat
                                                                     "S-1437, OPL-407",  # S-1437: Pflichtprüfung mdoffice-pytest
                                                                     "S-1461, ADR 2026-12-23-162",  # S-1461: örtlicher Sandbox-Nachweis
                                                                     "S-1469, BR-363",  # S-1469: security-org um vier Pfade
                                                                     "S-1477, ADR 2026-12-24-171",  # S-1477: Bus-Schleifenzähler zählt seit Fortschritt
                                                                     "S-1478, ADR 2026-12-24-172",  # S-1478: Takt rechnet die Listen unter oeffentlich/
                                                                     "S-1481, ADR 2026-12-24-173",  # S-1481: Wecker nach vorgemerktem Bericht
                                                                     "S-1494, F-328",  # S-1494: Schalter anfrage der Anfragetickets
                                                                     *["S-1495, Z-52 Vorlage v0.4 k1, decisions/2026-12-24-dienstleister-register.md"] * 2,  # S-1495: Kontakte erneut und erstmals setzen
                                                                     "S-1497, F-328, decisions/2026-12-24-anfrage-eingang.md",  # S-1497: Annahme je Kanal
                                                                     "S-1498, F-328, decisions/2026-12-24-anfrage-weiterleitung.md",  # S-1498: Beratung an Q8
                                                                     "S-1500, Z-52 Vorlage v0.4 k2, decisions/2026-12-24-dienstleister-teilauftrag.md",  # S-1500: Schalter teilauftrag_anlegen
                                                                     "S-1501, F-328, decisions/2026-12-24-anfrage-vertraulich.md",  # S-1501: vertraulicher Weg
                                                                     "S-1506, F-329, decisions/2026-12-24-antwort-tor.md",  # S-1506: Freigabe-Tor
                                                                     "S-1554, F-328, F-329, decisions/2026-12-24-anfrage-kanaele.md",  # S-1554: Schalter Anfragen
                                                                     "S-1615, F-328, decisions/2026-12-25-anfrage-kanal-sperre.md",  # S-1615: Sperre Kanal-Ordner
                                                                     "S-1616, F-328, decisions/2026-12-26-anfrage-lesesperre.md",  # S-1616: Lesesperre Sicherungen
                                                                     "S-1630, F-331, decisions/2026-12-26-partner-schalter-nachweis.md",  # S-1630: Schalter je Partner
                                                                     "S-1652, F-329, decisions/2026-12-26-anfrage-produkt.md",  # S-1652: Produkt am Ticket
                                                                     "S-1658, F-322 (H-37 H1), konsequenzautomat.py einordnen",  # S-1658: Rückgaben ohne rote Iteration
                                                                     "S-1659, F-322, OPL-478",  # S-1659: Zurückstellung als Ursache fürs Fortsetzen
                                                                     *["S-1664, F-322"] * 2,  # S-1664: Schalter und Werkzeug zum Ersetzen einer Adhoc
                                                                     "S-1670, F-322, A-973",  # S-1670: Neuschnitt mit Zustimmung des E-PO, Schalter
                                                                     "S-1672, decisions/2026-12-29-takt-schalterdoku.md",  # S-1672: Takt rechnet die Schalterdoku
                                                                     "S-1673, F-322",  # S-1673: Lesestand des Planprüfers
                                                                     "S-1674, F-322",  # S-1674: Lesestand zum Kriterienantrag
                                                                     "S-1676, F-322 (V1)",  # S-1676: Probelauf des Planprüfers
                                                                     "S-1677, F-322",  # S-1677: Beilage zum Eingabepaket
                                                                     "S-1728, Antwort des Gründers vom 28.12.2026",  # S-1728: Schalter buendel_schliessen
                                                                     "S-1740, OPL-508, decisions/2026-12-29-bus-fortschritt-am-feature.md",  # S-1740: Marke am Feature
                                                                     "S-1745, Zustimmung des Gründers vom 29.12.2026",  # S-1745: Bündel durch den Architekten
                                                                     "S-1746, Zustimmung des Gründers vom 29.12.2026",  # S-1746: Rücknahme des Refs
                                                                     "S-1784, decisions/2026-12-29-takt-einarbeiten-ohne-sperre.md",  # S-1784: Einarbeiten ohne Sperre
                                                                     "S-1788, k3",  # S-1788: Messordner beim Start räumen
                                                                     "S-1789, decisions/2026-12-30-messlauf-rot-ohne-sperre.md"])  # S-1789: Queue nach Rot

    def test_negativ_eintrag_ohne_pflichtfeld(self):
        daten = self.laden()
        daten["eintraege"].append({"handlung": "h", "quelle": "q"})
        self.assertEqual(self.schema_fehler(daten), [f"eintrag_{len(daten['eintraege']) - 1}_widerruf"])


class Z36WasMessungTest(unittest.TestCase):
    """Z36-was-Messung: Ergebnis nur aus der Auswertung, deterministisch; M-5 ungültige Ausgaben."""

    def test_zwei_aufrufe_byte_gleich(self):
        a = aw.ausgabe_text(aw.auswerten("k22", junit(), LISTE, COMMIT)).encode()
        b = aw.ausgabe_text(aw.auswerten("k22", junit(), LISTE, COMMIT)).encode()
        self.assertEqual(hashlib.sha256(a).hexdigest(), hashlib.sha256(b).hexdigest())

    def test_gueltige_ausgabe(self):
        self.assertEqual(aw.ausgabe_pruefen(aw.auswerten("k22", junit(), LISTE, COMMIT), COMMIT, junit()), [])

    def test_negativ_andere_commit_kennung(self):
        e = aw.auswerten("k22", junit(), LISTE, "a" * 40)
        self.assertEqual(aw.ausgabe_pruefen(e, COMMIT, junit()), ["commit_abweichend"])

    def test_negativ_junit_passt_nicht_zur_sha256(self):
        e = aw.auswerten("k22", junit(), LISTE, COMMIT)
        self.assertEqual(aw.ausgabe_pruefen(e, COMMIT, junit(eins="<failure/>")), ["junit_sha256_abweichend"])


class QBegriffTest(unittest.TestCase):
    """Q-Begriff-Pflichttest: Begriffe im Glossar, Bildung der Pflichttestliste."""

    def test_begriffe_im_glossar(self):
        text = (WERKZEUGE / "glossar.md").read_text(encoding="utf-8")
        self.assertIn("**Pflichttestliste kN**: feste Liste der pytest-Knoten-IDs für das Zielkriterium kN", text)
        self.assertIn("Vereinigung aller Testnamen, die die Story-Kriterien mit kN in `traegt` nennen, plus die in kN selbst genannten Tests (M-2)", text)
        self.assertIn("**Auswertung**: Ausgabe des Skripts `operator/werkzeuge/auswertung.py` (SV-07) über JUnit-XML, Pflichttestliste und Commit (M-1)", text)

    def test_bildung_vereinigung(self):
        kriterien = [{"story": "S-1", "schluessel": "k1", "traegt": ["Z-38:k22"], "tests": ["t/a.py::x", "t/b.py::y"]},
                     {"story": "S-2", "schluessel": "k1", "traegt": ["Z-38:k11"], "tests": ["t/c.py::z"]}]
        self.assertEqual(aw.pflichttestliste_bilden("Z-38:k22", ["t/a.py::x", "t/d.py::w"], kriterien),
                         ["t/a.py::x", "t/b.py::y", "t/d.py::w"])

    def test_negativ_traeger_ohne_testname(self):
        kriterien = [{"story": "S-1", "schluessel": "k2", "traegt": ["Z-38:k22"], "tests": []}]
        with self.assertRaises(aw.PflichttestlisteFehler) as f:
            aw.pflichttestliste_bilden("Z-38:k22", [], kriterien)
        self.assertEqual(str(f.exception), "testname_fehlt:S-1:k2")


if __name__ == "__main__":
    unittest.main()
