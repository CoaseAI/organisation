"""E1 a/b, Nachbesserung (Befund 1, Startvorlage 0.19.0, Entscheidung des Gründers 04.12.): Der Server backlog bietet kein Werkzeug an, das nicht auf der
Positivliste steht (fail-closed). Die Funktionen bleiben und sind direkt aufrufbar (test_b_k2_verwerfen, test_b_k5_messregeln, test_b_k2_kanten_korrektur
prüfen ihre Wirkung). RS-36 (Eintrag 095, Entscheidung Gruender 09.12., F5): Die drei Werkzeuge zum Verwerfen stehen wieder auf der Liste und im Angebot. S-529
(Eintrag 098, Entscheidung des Architekten 10.12. auf Gruenders „ich folge deinen Empfehlungen“): ebenso `mangel_verschieben` und `mangel_zustimmen`, hinter dem
Schalter `mangel_verschieben` (test_b_k5_messregeln.MangelWerkzeuge). S-1670 (A-973): `story_schneiden` steht auf der Liste, ohne Schalter des Gründers aber
weiter nicht im Angebot."""
import json
import os
import pathlib

from hilfe import FirmaTest
from test_mcp import Sitzung

import backlog
import kern
import planung
import profile

OHNE_ANGEBOT = ("story_schneiden",)  # S-1670 (A-973): gelistet, aber ausgeliefert ohne Angebot; die zwei `mangel_*` stehen seit S-529 im Angebot
# Nachbesserung 0.19.11 (blinde Prüfung, Befund 4): Die zwei `mangel_*`, die OHNE_LISTE seit S-529 nicht mehr nennt, prüft diese Datei weiter: gelistet, aber
# hinter dem Schalter `mangel_verschieben`, ausgeliefert aus (`test_e1ab_befund_mangel_werkzeuge_gelistet_aber_ausgeschaltet`).
HINTER_SCHALTER = {"mangel_verschieben": {"mangel": "M5-01", "story_id": "S-1", "ziel_story": "S-2", "kriterium": "s1", "muss": "F-1:f1", "frist": "2099-01-01"},
                   "mangel_zustimmen": {"verschiebung_id": "MV-1"}}
VERWERFEN = ("verwerfen_beantragen", "verwerfen_bestaetigen", "verwerfen_ablehnen")  # RS-36: Reihenfolge wie in backlog.WERKZEUGE vor f65d8036


class E1abBefund(FirmaTest):
    def test_e1ab_befund_backlog_bietet_nur_werkzeuge_der_positivliste(self):
        """Der genaue Grund: Diese drei (bis RS-36 dazu die drei Verwerfen-Werkzeuge) standen in backlog.WERKZEUGE, aber nicht auf der Liste."""
        liste = profile.werkzeug_positivliste()["backlog"]
        namen = [w.werkzeug["name"] for w in backlog.WERKZEUGE]
        self.assertEqual([w.werkzeug["name"] for w in profile.werkzeuge_zugelassen("backlog", backlog.WERKZEUGE) if w.werkzeug["name"] in OHNE_ANGEBOT], [])
        self.assertTrue(set(OHNE_ANGEBOT) <= set(namen))
        self.assertEqual(sorted(set(namen) - set(liste)), [])

    def test_e1ab_befund_positivliste_nennt_nur_vorhandene_werkzeuge(self):
        """Kein Recht ohne Schalter: Die Liste nennt `story_schneiden` (A-973), der ausgelieferte Schalter ist aus, und sie nennt nichts, was es nicht gibt."""
        liste = profile.werkzeug_positivliste()["backlog"]
        self.assertFalse(planung.neuschnitt_an())
        self.assertEqual(sorted(set(liste) - {w.werkzeug["name"] for w in backlog.WERKZEUGE}), [])

    def test_e1ab_befund_server_listet_und_ruft_sie_nicht(self):
        """Über den echten stdio-Server: nicht in tools/list, tools/call ist ein unbekanntes Werkzeug (-32602)."""
        s = Sitzung("backlog", {**os.environ, "COASE_AGENT": "stabs-agent"})
        self.addCleanup(s.schliessen)
        namen = {w["name"] for w in s.anfrage("tools/list")["result"]["tools"]}
        self.assertTrue(namen)
        self.assertEqual(sorted(namen & set(OHNE_ANGEBOT)), [])
        for name in OHNE_ANGEBOT:
            with self.subTest(werkzeug=name):
                self.assertEqual(s.anfrage("tools/call", {"name": name, "arguments": {}})["error"]["code"], -32602)
        self.assertEqual(s.schliessen(), b"")

    def test_e1ab_befund_mangel_werkzeuge_gelistet_aber_ausgeschaltet(self):
        """Befund 4 (0.19.11): Statt „nicht im Angebot“ gilt für die zwei `mangel_*` seit S-529 „im Angebot, ohne Wirkung“: Liste und tools/list nennen sie,
        ihr Schalter ist ausgeliefert aus (keine Zeile in k9_schalter, auch nicht über laufzeit/konfiguration.json), und jeder Aufruf über den echten
        Server verweigert `mangel_verschieben_aus`, ohne Zeile in mangel_verschiebungen. Fällt der Schalter weg, ist dieser Test rot."""
        liste = profile.werkzeug_positivliste()["backlog"]
        self.assertLessEqual(set(HINTER_SCHALTER), set(liste))
        self.assertEqual(backlog.MANGEL_SCHALTER, "mangel_verschieben")
        self.assertNotIn(backlog.MANGEL_SCHALTER, kern.konfiguration())
        self.assertFalse(backlog.schalter_an(backlog.MANGEL_SCHALTER))
        s = Sitzung("backlog", {**os.environ, "COASE_AGENT": "stabs-agent"})
        self.addCleanup(s.schliessen)
        namen = {w["name"] for w in s.anfrage("tools/list")["result"]["tools"]}
        self.assertLessEqual(set(HINTER_SCHALTER), namen)
        for name, argumente in HINTER_SCHALTER.items():
            with self.subTest(werkzeug=name):
                antwort = s.anfrage("tools/call", {"name": name, "arguments": argumente})
                self.assertTrue(antwort["result"]["isError"], antwort)
                self.assertTrue(antwort["result"]["content"][0]["text"].startswith("REFUSED mangel_verschieben_aus"), antwort)
        self.assertEqual(s.schliessen(), b"")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM mangel_verschiebungen").fetchone()[0], 0)

    def test_e1ab_befund_funktionen_bleiben(self):
        """Nur aus dem Angebot: Die Funktionen der drei aus E1-ab gibt es weiter, mit derselben Hülle (Identität aus der Umgebung, Antwortform); die zwei
        `mangel_*` sind seit S-529 wieder im Angebot (Eintrag 098)."""
        for modul, name in [(backlog, "mangel_verschieben"), (backlog, "mangel_zustimmen"), (planung, "story_schneiden")]:
            with self.subTest(werkzeug=name):
                self.assertTrue(callable(getattr(modul, name)))
                self.assertEqual(getattr(modul, name).werkzeug["name"], name)
        with self.als("fremd"):
            self.nein(backlog.verwerfen_ablehnen("VA-1", "x"), "unbekannte_identitaet")
            self.nein(backlog.mangel_zustimmen("MV-1"), "unbekannte_identitaet")


class RS36Verwerfen(FirmaTest):
    """RS-36 (k1, Entscheidung Gruender 09.12., F5): Die drei Werkzeuge zum Verwerfen aus S-510 stehen auf der Positivliste und im Angebot des Servers backlog.
    Wirken können sie erst mit dem Schalter `story_verwerfen`; ausgeliefert ist er aus."""

    def test_rs36_positivliste_nennt_die_drei(self):
        """k1.a: die drei Verwerfen-Werkzeuge unter backlog, die Liste bleibt sortiert."""
        liste = profile.werkzeug_positivliste()["backlog"]
        for name in VERWERFEN:
            with self.subTest(werkzeug=name):
                self.assertIn(name, liste)
        self.assertEqual(liste, sorted(liste))

    def test_rs36_werkzeuge_wieder_im_modul_und_in_der_abdeckung(self):
        """k1.b: Die drei stehen wieder in backlog.WERKZEUGE, direkt nach `kriterium_ablehnen` wie vor f65d8036, und in der Abdeckung unter org-plattform."""
        namen = [w.werkzeug["name"] for w in backlog.WERKZEUGE]
        stelle = namen.index("kriterium_ablehnen")
        self.assertEqual(namen[stelle + 1:stelle + 4], list(VERWERFEN))
        zuordnung = json.loads((pathlib.Path(__file__).resolve().parent / "abdeckung_zuordnung.json").read_text(encoding="utf-8"))
        for name in VERWERFEN:
            with self.subTest(werkzeug=name):
                self.assertIn(f"backlog.{name}", zuordnung["werkzeuge"]["org-plattform"])

    def test_rs36_server_bietet_die_drei_an_und_verweigert_ausgeschaltet(self):
        """k1.c: Über den echten stdio-Server: tools/list enthält die drei. Mit vollständigen, typgerechten Argumenten verweigert jeder Aufruf mit
        `story_verwerfen_aus`, weil der Schalter wie ausgeliefert fehlt, und es entsteht weder ein Antrag noch eine Verwerfung. Die drei übrigen bleiben -32602."""
        self.assertNotIn("story_verwerfen", kern.konfiguration())  # ausgelieferter Stand: keine Zeile, also aus
        s = Sitzung("backlog", {**os.environ, "COASE_AGENT": "stabs-agent"})
        self.addCleanup(s.schliessen)
        namen = {w["name"] for w in s.anfrage("tools/list")["result"]["tools"]}
        self.assertLessEqual(set(VERWERFEN), namen)
        self.assertEqual(sorted(namen & set(OHNE_ANGEBOT)), [])
        argumente = {"verwerfen_beantragen": {"eintrag_id": "S-1", "grund": "x", "ersatz": "S-2"},
                     "verwerfen_bestaetigen": {"antrag_id": "VA-1"},
                     "verwerfen_ablehnen": {"antrag_id": "VA-1", "grund": "x"}}
        for name in VERWERFEN:
            with self.subTest(werkzeug=name):
                antwort = s.anfrage("tools/call", {"name": name, "arguments": argumente[name]})
                self.assertNotIn("error", antwort)
                self.assertTrue(antwort["result"]["isError"], antwort)
                text = antwort["result"]["content"][0]["text"]
                self.assertTrue(text.startswith("REFUSED story_verwerfen_aus"), text)
        for name in OHNE_ANGEBOT:
            with self.subTest(werkzeug=name):
                self.assertEqual(s.anfrage("tools/call", {"name": name, "arguments": {}})["error"]["code"], -32602)
        self.assertEqual(s.schliessen(), b"")
        with kern.lesen() as db:
            for tabelle in ("verwerf_antraege", "verwerfungen"):
                with self.subTest(tabelle=tabelle):
                    self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {tabelle}").fetchone()[0], 0)
