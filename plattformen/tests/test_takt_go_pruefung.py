# Herkunft: test_nachpruefung_0140_r3.py (S-685: nach Version benannte Datei aufgelöst, Klassen und Methoden unverändert übernommen).
# Geprüfte Module: takt (PaketGeaendert, ModellGepinnt, ModellNichtGepinnt, RetryBehaeltModell, WeckwegReparatur), aussen (PaketGeaendert, OSperreTeamLeer,
# OSperreMitO, Zwilling), bus (WeckwegReparatur).
"""Nachprüfung 0.14.0, R3 (blinde Prüfung „Go nach X6, Rollenschnitt, Mandate“, 2026-11-15). Je Befund mit Code ein Test, der am Stand 0dd3961 rot war
(9 FAIL, dazu `test_unveraendert_gegenprobe` als ERROR, weil das Feld `go_paket_geaendert` fehlte). Schon grün waren die übrigen Gegenproben
(`test_anderes_paket_gegenprobe`, `test_anderer_retry_gegenprobe`, `test_ausdruecklich_o_sperrt_weiter`, `OSperreMitO`, `test_gepinnt_im_echten_modell`,
`test_auto_von_irgendwem_weckt`). Entscheidungen des Architekten:
1. Der Takt weckt go_pruefung nur bei unverändertem Paket, sonst einmal je Zustand eine Nachricht an Stab und Gruender (R3-1).
2. Die O-Sperre greift nur bei ausdrücklicher Einheit O oder einem Team von O, nie über ein leeres `team` (R3-2).
5. Kein Vermerk des Stabs an einem Schritt mit der Prüfsumme eines Schritts, den er selbst angelegt hat (R3-5).
7. GO_PRUEFUNG_MODELL steht unter den gepinnten Modellen; sonst eine klare Weigerung im Takt statt stillem Stillstand (R3-7).
8. Ein retry eines go_pruefung-Laufs behält das feste Modell (R3-8).
R3-9 (Messsperre über Art und Bezug) ist nicht mit wenig Aufwand zu schließen und steht in OFFEN.md (r3-2), ohne Test.
Dazu R3-4 (Text): Ausnahme A-4 und Mandat Reparatur 0.3 beschreiben den Weckweg so, wie der Code ihn tut (`WeckwegReparatur`, am Code grün, am Text rot)."""
import json
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, kleines_modell, schreibe_json
from test_go import STAB, GoTest
from test_launcher import LauferTest
from test_modell_echt import MODELL, _lade, yaml
from test_rollenschnitt_go_pruefung import an_gruender, erinnern, go_arbeit
from test_zustimmung import modell_mit_o

import aussen
import bus
import cli
import kern
import takt


def vom_takt(vorgang):
    with kern.lesen() as db:
        return kern.zeilen(db.execute("SELECT an, decke, inhalt FROM nachrichten WHERE vorgang = ? AND von = 'takt' ORDER BY rowid", (vorgang,)))


class PaketGeaendert(LauferTest, GoTest):
    """R3-1. Checked by: `aussen.go_pruefung_lage` (über `go_paket_aenderung`) in `takt.faellige_arbeit`, `takt._go_pruefung_melden`, `takt._aussen_weiter`
    und `aussen._go_zeigen`."""

    def aendern(self, kennung, inhalt="<h1>weitergearbeitet</h1>\n"):
        (self.home / self.zeile(kennung)["paket"] / "README.md").write_text(inhalt, encoding="utf-8")

    def test_quelle_geaendert_weckt_nicht(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.aendern(kennung)
        self.assertEqual(go_arbeit(), [])
        for _ in range(4):
            durchgang = self.ok(takt.einmal())
            self.assertNotIn("go_pruefung", [g["art"] for g in durchgang["gestartet"]])
            geaendert = [u for u in durchgang["uebersprungen"] if u["gegenstand"] == kennung]
            self.assertEqual([(u["grund"], u["aenderung"]["teil"]) for u in geaendert], [("paket_geaendert", "quelle")])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM laeufe").fetchone()[0], 0, "kein Lauf, auch keiner über den Eingang des Stabs")
        meldungen = vom_takt(kennung)
        self.assertEqual(sorted((n["an"], n["decke"]) for n in meldungen), [("gruender", "auto"), (STAB, "ask")], "je einmal, die an den Stab weckt nicht")
        for n in meldungen:
            self.assertIn("Paket geändert, neuer go-Schritt nötig", n["inhalt"])
        self.assertIn(f"./firma aussen ablehnen {kennung}", next(n["inhalt"] for n in meldungen if n["an"] == "gruender"))

    def test_je_zustand_neu(self):
        """Stimmt die Quelle wieder, weckt der Takt wie sonst, und die Marke fällt; ändert sie sich danach erneut, meldet er neu."""
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.aendern(kennung)
        self.ok(takt.einmal())
        self.aendern(kennung, "<h1>Seite</h1>\n")  # derselbe Stand wie beim Anlegen
        self.assertEqual([a["gegenstand"] for a in go_arbeit()], [kennung])
        self.assertIn(("go_pruefung", kennung), [(g["art"], g["gegenstand"]) for g in self.ok(takt.einmal())["gestartet"]])
        self.aendern(kennung)
        self.ok(takt.einmal())
        self.assertEqual(sorted(n["an"] for n in vom_takt(kennung)), ["gruender", "gruender", STAB, STAB])

    def test_erinnerung_und_zeigen(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.aendern(kennung)
        erinnern(25)
        text = an_gruender(kennung)[-1]
        self.assertNotIn("der Takt weckt ihn dafür", text)
        self.assertIn("seit dem Anlegen geändert", text)
        daten = self.ok(self.mensch(aussen.zeigen_mensch, kennung))
        self.assertEqual((daten["go_pruefung_offen"], daten["go_paket_geaendert"]["teil"]), ("", "quelle"))
        self.assertNotIn("der Takt weckt ihn dafür", cli._aussen_text(daten))

    def test_unlesbar_haelt_den_takt_nicht_an(self):
        """Ein OSError beim Lesen, den `_go_paket` nicht selbst als Weigerung meldet, zählt als geändert; der Durchgang läuft weiter."""
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        with mock.patch.object(aussen, "_go_paket", side_effect=PermissionError("kein Leserecht")):
            self.assertEqual(go_arbeit(), [])
            self.assertEqual(self.ok(takt.einmal())["gestartet"], [])
        self.assertEqual(sorted(n["an"] for n in vom_takt(kennung)), ["gruender", STAB])

    def test_unveraendert_gegenprobe(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.assertEqual([a["gegenstand"] for a in go_arbeit()], [kennung])
        self.assertIsNone(self.ok(self.mensch(aussen.zeigen_mensch, kennung))["go_paket_geaendert"])


class OSperreTeamLeer(GoTest):
    """R3-2, im kleinen Modell ohne Einheit O (Einheiten A und Q). Checked by: `aussen._gehoert_zu_o`."""

    def test_team_leer_reicht_nicht(self):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET team = '' WHERE ebene != 'story'")
        self.ok(self.go_anlegen())

    def test_ausdruecklich_o_sperrt_weiter(self):
        """Die andere Richtung: Trägt ein Vorfahr ausdrücklich die Einheit O, bleibt es bei der Weigerung, auch ohne Team von O im Modell."""
        feature = self.eintrag(self.story)["parent"]
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET team = '' WHERE ebene != 'story'")
            db.execute("UPDATE eintraege SET einheit = 'O' WHERE id = ?", (feature,))
        self.assertEqual(self.nein(self.go_anlegen(), "go_nicht_aus_organisation")["daten"]["quelle"], "bezug")


class OSperreMitO(GoTest):
    """R3-2, im Modell mit Einheit O und Team O1: Ein leeres `team` an Vorfahren zählt nicht, ein Team von O schon."""

    def setUp(self):
        super().setUp()
        schreibe_json(kern.modell_pfad(), modell_mit_o())

    def test_beide_richtungen(self):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET team = '' WHERE ebene != 'story'")
        self.ok(self.go_anlegen())
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET team = 'O1' WHERE id = ?", (self.story,))
        self.nein(self.go_anlegen(agent=STAB, zweck="Go über das Team O1"), "go_nicht_aus_organisation")


class Zwilling(GoTest):
    """R3-5, wie `_einwand_bindet` an der Prüfsumme. Checked by: `aussen._stab_zwilling` in `aussen._go_vorab_recht` und `aussen._go_vorab_melden`."""

    def test_stab_zuerst(self):
        self.ok(self.go_vorab())
        eigener = self.ok(self.go_anlegen(agent=STAB, zweck="Go vom Stab"))
        # S-601 (R-6): ein zweiter Schritt mit derselben Summe erst, wenn Gruender den ersten abgelehnt hat
        doppelt = self.nein(self.go_anlegen(zweck="Go vom T-PO, dasselbe Paket"), "duplikat")
        self.assertEqual(doppelt["daten"]["aussenschritt"], eigener["id"])
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", eigener["id"], "der T-PO bittet"))
        zwilling = self.ok(self.go_anlegen(zweck="Go vom T-PO, dasselbe Paket"))
        self.assertEqual(eigener["paket_sha256"], zwilling["paket_sha256"])
        self.assertEqual(zwilling["go_vorab"], {"planung": self.p, "grund": "go_selbst_angelegt", "aussenschritt": eigener["id"]})
        self.assertNotIn(STAB, [n["an"] for n in self.nachrichten(zwilling["id"])], "keine Bitte an den Stab")
        self.assertEqual(go_arbeit(), [])
        self.assertEqual(self.nein(self.vermerk(zwilling["id"]), "go_selbst_angelegt")["daten"]["aussenschritt"], eigener["id"])
        self.assertEqual(self.go(zwilling["id"])["go"]["von"], "gruender", "das Go gibt dann Gruender")

    def test_po_zuerst(self):
        """Geändert mit S-601 (R-6: „Ein Duplikat über paket_sha256 … wird verweigert“): Solange der Schritt des T-PO offen ist, legt der Stab keinen mit
        derselben Summe an, und der Stab bleibt Prüfer. Den Zwilling gibt es nur im Bestand von vor R-6; den baut der Test von Hand."""
        self.ok(self.go_vorab())
        erster = self.ok(self.go_anlegen())["id"]
        self.assertEqual([a["gegenstand"] for a in go_arbeit()], [erster])
        self.assertEqual(self.nein(self.go_anlegen(agent=STAB, zweck="Go vom Stab, dasselbe Paket"), "duplikat")["daten"]["aussenschritt"], erster)
        self.assertEqual([a["gegenstand"] for a in go_arbeit()], [erster])
        eigener = self.ok(self.go_anlegen(agent=STAB, zweck="Go vom Stab", paket=self.paket(self.story, "stab", "<h1>Stab</h1>\n")))["id"]
        with kern.transaktion() as db:  # Bestand von vor R-6: dieselbe Summe an zwei Schritten
            db.execute("UPDATE aussenschritte SET paket_sha256 = ? WHERE id = ?", (self.zeile(erster)["paket_sha256"], eigener))
        self.assertEqual(go_arbeit(), [], "danach weckt der Takt ihn für den ersten nicht mehr")
        self.nein(self.vermerk(erster), "go_selbst_angelegt")

    def test_anderes_paket_gegenprobe(self):
        self.ok(self.go_vorab())
        self.ok(self.go_anlegen(agent=STAB, zweck="Go vom Stab", paket=self.paket(self.story, "stab", "<h1>Stab</h1>\n")))
        anderer = self.ok(self.go_anlegen())["id"]
        self.assertEqual([a["gegenstand"] for a in go_arbeit()], [anderer])
        self.ok(self.vermerk(anderer))


@unittest.skipIf(yaml is None or not MODELL.exists(), "PyYAML oder model/ fehlt")
class ModellGepinnt(unittest.TestCase):
    """R3-7. Checked by: dieser Test (echtes model/platforms.yaml)."""

    def test_gepinnt_im_echten_modell(self):
        self.assertIn(takt.GO_PRUEFUNG_MODELL, _lade(MODELL / "platforms.yaml")["modelle_gepinnt"])


class ModellNichtGepinnt(LauferTest, GoTest):
    """R3-7 zur Laufzeit. Checked by: `takt._hindernis` (modell_nicht_gepinnt) und `takt._go_pruefung_melden`."""

    def pins(self, ohne):
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"]["modelle_gepinnt"] = [x for x in kleines_modell()["platforms"]["modelle_gepinnt"] if x != ohne]
        for teil in ("blueprints", "agents"):
            for eintrag in m[teil]:
                if eintrag.get("modell") == ohne:
                    eintrag["modell"] = "claude-sonnet-5-6"
        schreibe_json(kern.modell_pfad(), m)

    def test_weigerung_einmal_gemeldet(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.pins(ohne=takt.GO_PRUEFUNG_MODELL)
        for _ in range(3):
            durchgang = self.ok(takt.einmal())
            self.assertNotIn("go_pruefung", [g["art"] for g in durchgang["gestartet"]], "kein Lauf, der am Launcher scheitert")
            self.assertIn({"gegenstand": kennung, "agent": STAB, "grund": "modell_nicht_gepinnt"}, durchgang["uebersprungen"])
        meldungen = vom_takt("go_pruefung")
        self.assertEqual([n["an"] for n in meldungen], ["gruender"])
        for teil in (takt.GO_PRUEFUNG_MODELL, "modelle_gepinnt", kennung):
            self.assertIn(teil, meldungen[0]["inhalt"])
        self.pins(ohne="")  # wieder gepinnt: Der Takt weckt wie sonst
        self.assertIn(("go_pruefung", kennung), [(g["art"], g["gegenstand"]) for g in self.ok(takt.einmal())["gestartet"]])


class RetryBehaeltModell(LauferTest, GoTest):
    """R3-8. Checked by: `takt._go_modell_behalten` in `takt.faellige_arbeit`."""

    def setUp(self):
        super().setUp()
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        next(b for b in m["blueprints"] if b["id"] == "stabs-agent")["modell"] = "claude-sonnet-5-6"
        schreibe_json(kern.modell_pfad(), m)

    def retry(self, gegenstand):
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "V")
            db.execute("INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) "
                       "VALUES (?, 'retry', ?, '', '', '', 'g', '{}', 'stabs-agent', '', 'offen', ?)", (kennung, gegenstand, kern.jetzt_iso()))
        return [a for a in takt.faellige_arbeit(kern.modell())[0] if a["art"] == "retry" and a["verb"] == kennung]

    def test_retry_eines_go_pruefung_laufs(self):
        self.ok(self.go_vorab())
        self.ok(self.go_anlegen())
        run = next(g["run"] for g in self.ok(takt.einmal())["gestartet"] if g["art"] == "go_pruefung")
        arbeit = self.retry(run)
        self.assertEqual([(a["agent"], a.get("modell")) for a in arbeit], [(STAB, takt.GO_PRUEFUNG_MODELL)])
        self.assertIn("`go_pruefung_vermerken`", arbeit[0]["auftrag"])

    def test_anderer_retry_gegenprobe(self):
        """Ein retry eines anderen Laufs des Stabs läuft weiter mit dem Modell der Rolle (kein `modell` in der Arbeit)."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, "
                       "kosten_usd, is_error, permission_denials) VALUES ('R-99', ?, '', 'claude-sonnet-5-6', '', '', '', '', 'steuerung', '', '', ?, ?, 1, 1, 0, 1, '[]')",
                       (STAB, kern.jetzt_iso(), kern.jetzt_iso()))
        ordner = kern.laufzeit() / "laeufe" / "R-99"
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / "auftrag.md").write_text("Lies deinen Eingang mit `eingang`.", encoding="utf-8")
        self.assertEqual([(a["agent"], a.get("modell")) for a in self.retry("R-99")], [(STAB, None)])


class WeckwegReparatur(FirmaTest):
    """R3-4: Der Takt weckt den Reparatur-Agenten für jede offene Nachricht mit Decke auto, gleich von wem; `repair.request` ist nur der vorgesehene Weg.
    Checked by: `takt.faellige_arbeit` (Arbeit eingang) und `bus.code_senden` (kein Absenderfilter); die Texte in A-4 und im Mandat sagen genau das."""

    def test_auto_von_irgendwem_weckt(self):
        self.vorgaenge()
        with self.als("a1-autor-1"):  # ein T-UT, nicht der Stab
            self.ok(bus.code_senden("einheit-a-repair", "delegate.task.done", "V-1"))
        self.assertIn(("eingang", "einheit-a-repair"), [(a["art"], a["agent"]) for a in takt.faellige_arbeit(kern.modell())[0]])

    def test_texte_sagen_es(self):
        repo = PLATTFORMEN_ORDNER.parent
        ausnahmen = " ".join((repo / "model" / "exceptions.yaml").read_text(encoding="utf-8").split())
        mandat = " ".join((repo / "mandates" / "reparatur-agent.md").read_text(encoding="utf-8").split())
        self.assertNotIn("geweckt nur über repair.request", ausnahmen)
        for text in (ausnahmen, mandat):
            self.assertIn("jede offene Nachricht mit Decke auto, gleich von wem", text)
        self.assertIn("Version: 0.3", mandat)
        self.assertIn("mandates/reparatur-agent.md@0.3", (repo / "model" / "agents" / "einheit-a-repair.yaml").read_text(encoding="utf-8"))
