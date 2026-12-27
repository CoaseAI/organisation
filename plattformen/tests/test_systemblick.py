"""0.16.0, Baustein 2: Systemblick des E-AM nach einer abgeschlossenen Planung.

Geprüft: Marke beim Abschluss (S1), einmal je Planung und Einheit, auch nach `./firma start`, alte Planungen ohne Marke wecken nicht; der Auftrag ohne Modell
(S2); das Werkzeug `systemblick_melden` mit Wirkung und jeder Weigerung (S3); nur lesende Werkzeuge in der Art systemblick (Werkzeug und Launcher); Modell
hoechstens Sonnet (S4)."""
import json
import os
from unittest import mock

from hilfe import FirmaTest, schreibe_json
from test_launcher import LauferTest

import backlog
import controlling
import kern
import launcher
import profile
import systemblick
import takt

SONNET = "claude-sonnet-5-6"


def marken():
    with kern.lesen() as db:
        return {z["schluessel"]: z["zustand"] for z in db.execute("SELECT schluessel, zustand FROM takt_versuche WHERE schluessel LIKE 'systemblick\\_einheit:%' ESCAPE '\\'")}


def modell_aendern(aenderung):
    """Schreibt laufzeit/modell.json neu; `kern.modell` liest ohne Cache."""
    pfad = kern.modell_pfad()
    m = json.loads(pfad.read_text(encoding="utf-8"))
    aenderung(m)
    schreibe_json(pfad, m)


def mit_einheit_o(m):
    """Die Einheit O mit E-PO, erst nach dem Abschluss: Sonst müsste ihr E-PO in der Planung der Abkürzungen mitplanen."""
    m["agents"].append({"id": "einheit-o-po", "blueprint": "einheit-po@0.1", "team": None, "unit": "O", "chain_link": "K2", "status": "draft",
                        "mandate": "mandates/team-muster.md@0.1"})
    m["units"].append({"id": "O", "teams": [], "tandem": {"po_agent": "einheit-o-po", "teamcoach_agent": "einheit-o-teamcoach"}})


class Wecken(LauferTest):
    """S1, S4: Abschluss setzt die Marke, der Takt weckt den E-AM einmal mit Art systemblick (hoechstens Sonnet, nur lesend)."""

    def setUp(self):
        super().setUp()
        self.budget()

    def systemblick_gestartet(self, antwort):
        return [(g["agent"], g["gegenstand"]) for g in self.ok(antwort)["gestartet"] if g["art"] == "systemblick"]

    def test_abschluss_setzt_marke_und_weckt_einmal(self):
        p = self.zwei_ziele_abgeschlossen()["p"]
        self.assertEqual(marken(), {f"systemblick_einheit:{p}:A": "faellig"})
        self.assertEqual(self.systemblick_gestartet(takt.einmal()), [("einheit-a-teamcoach", f"systemblick:{p}:A")])
        aufruf = [a for a in self.claude.aufrufe() if a["argv"][a["argv"].index("--agent") + 1] == "einheit-a-teamcoach"][-1]
        argv = aufruf["argv"]
        self.assertEqual(argv[argv.index("--model") + 1], SONNET, "Rolle Opus, Art hoechstens Sonnet")
        self.assertIn(f"Systemblick zu Planung {p}, Einheit A", argv[1])
        erlaubt, verboten = argv[argv.index("--allowedTools") + 1].split(","), argv[argv.index("--disallowedTools") + 1].split(",")
        self.assertFalse([w for w in erlaubt if w.startswith("Bash")], "keine Shell")
        self.assertIn("mcp__controlling", erlaubt)
        for name in ("Bash", "Write", "Edit", "Bash(./firma lauf:*)"):
            self.assertIn(name, verboten)
        self.assertEqual(marken(), {f"systemblick_einheit:{p}:A": "geweckt"})
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT art FROM laeufe WHERE agent = 'einheit-a-teamcoach'").fetchone()["art"], "systemblick")
        self.assertEqual(self.systemblick_gestartet(takt.einmal()), [], "einmal je Planung und Einheit")

    def test_firma_start_laesst_marken_stehen(self):
        """`./firma start` löscht die Zähler des Takts, nicht die Weckrufe: Ein fälliger bleibt fällig, ein verbrauchter verbraucht."""
        p = self.zwei_ziele_abgeschlossen()["p"]
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertEqual(marken(), {f"systemblick_einheit:{p}:A": "faellig"})
        takt.einmal()
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertEqual(marken(), {f"systemblick_einheit:{p}:A": "geweckt"})
        self.assertEqual(self.systemblick_gestartet(takt.einmal()), [])

    def test_alte_planung_ohne_marke_weckt_nicht(self):
        """Vor 0.16.0 abgeschlossen heißt: keine Marke. Dann weckt der Takt nie, auch nicht nach einem Update."""
        self.zwei_ziele_abgeschlossen()
        with kern.transaktion() as db:
            db.execute("DELETE FROM takt_versuche WHERE schluessel LIKE 'systemblick\\_einheit:%' ESCAPE '\\'")
        self.assertNotIn("systemblick", [a["art"] for a in takt.faellige_arbeit()[0]])
        self.assertEqual(self.systemblick_gestartet(takt.einmal()), [])

    def test_ungezaehlter_lauf_verbraucht_den_weckruf_nicht(self):
        p = self.zwei_ziele_abgeschlossen()["p"]
        with mock.patch.object(launcher, "lauf", lambda *a, **k: {"status": "REFUSED", "id": None, "grund": "gesperrt", "daten": {}}):
            takt.einmal()
        self.assertEqual(marken(), {f"systemblick_einheit:{p}:A": "faellig"})

    def test_ohne_aktiven_e_am_keine_arbeit(self):
        self.zwei_ziele_abgeschlossen()
        modell_aendern(lambda m: next(a for a in m["agents"] if a["id"] == "einheit-a-teamcoach").update(status="archiviert"))
        self.assertNotIn("systemblick", [a["art"] for a in takt.faellige_arbeit()[0]])


class Auftrag(FirmaTest):
    """S2: Rückgaben je Team, Story und Kriterium, Vorgaben mit und ohne Konsultation, Besetzung mit Lücken, Stories über der Grenze; ohne Freitext."""

    def test_auftrag_aus_den_tabellen(self):
        lage = self.zwei_ziele_abgeschlossen()
        sa, sb, p = lage["sa"], lage["sb"], lage["p"]
        (kern.geruest() / "policies").mkdir(parents=True)
        for name in ("sicherheit", "stil"):
            (kern.geruest() / "policies" / f"{name}.md").write_text(f"# {name}\n", encoding="utf-8")
        with kern.transaktion() as db:
            for i, (story, kriterium) in enumerate(((sa, "s1"), (sa, "s1"), (sb, ""))):
                db.execute("INSERT INTO rueckgaben (id, eintrag, runde, art, kriterium, automatisch, grund, von, ts) VALUES (?, ?, 1, ?, ?, 0, 'geheimer Grund', 'a1-teamcoach', ?)",
                           (f"RK-{i}", story, "kriterium_nicht_erfuellt" if kriterium else "hauptzweig", kriterium, kern.jetzt_iso()))
            db.execute("INSERT INTO konsultationen VALUES ('KO-1', 'policies/sicherheit.md', ?, 'a1-autor-1', 'r', ?)", (sa, kern.jetzt_iso()))
            db.execute("UPDATE eintraege SET runde = ? WHERE id = ?", (backlog.MAX_RUNDEN + 2, sb))

        def sicherheit(m):
            m["platforms"]["fachreviews"] = [{"id": "sec", "produkt": "web", "faehigkeit": "security_review", "pfade": ["*"]}]
            next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = ["web"]
            next(a for a in m["agents"] if a["id"] == "a1-autor-2")["faehigkeiten"] = ["security_review"]
        modell_aendern(sicherheit)
        with kern.lesen() as db:
            text = systemblick.auftrag(db, p, "A", kern.modell())
        self.assertIn(f"Systemblick zu Planung {p}, Einheit A (Teams A1, 2 Stories)", text)
        self.assertIn(f"A1: {sa}/s1 kriterium_nicht_erfuellt 2×", text)
        self.assertIn(f"A1: {sb}/ohne Kriterium hauptzweig 1×", text)
        self.assertNotIn("geheimer Grund", text, "kein Freitext aus Rückgaben")
        self.assertIn("Vorgaben konsultiert (Anzahl): policies/sicherheit.md: 1", text)
        self.assertIn("Ohne Konsultation: policies/stil.md", text)
        self.assertIn("A1: 2 aktive Umsetzer (a1-autor-1, a1-autor-2)", text)
        self.assertIn("security_review: a1-autor-2", text)
        self.assertIn("kein zweiter Fachprüfer für security_review", text)
        self.assertIn(f"{sb} (A1, abgenommen): {backlog.MAX_RUNDEN + 2} gezählte Runden", text)
        self.assertNotIn(f"{sa} (A1", text)
        self.assertIn("`systemblick_melden`", text)

    def test_leere_lage(self):
        p = self.zwei_ziele_abgeschlossen()["p"]
        with kern.lesen() as db:
            text = systemblick.auftrag(db, p, "A", kern.modell())
        for teil in ("Rückgaben je Team, Story/Kriterium und Art: keine.", "Vorgaben konsultiert (Anzahl): keine.", "ohne Pflicht-Review, keine Lücke",
                     "Stories über der Rundengrenze: keine."):
            self.assertIn(teil, text)


class Melden(FirmaTest):
    """S3: Wirkung und Weigerungen von `systemblick_melden`."""

    def setUp(self):
        super().setUp()
        self.p = self.zwei_ziele_abgeschlossen()["p"]
        modell_aendern(mit_einheit_o)

    def melden(self, punkte, agent="einheit-a-teamcoach", planung=None, einheit="A"):
        with self.als(agent):
            return systemblick.systemblick_melden(planung or self.p, einheit, punkte)

    def test_wirkung_massnahme_und_nachricht_ohne_wecken(self):
        daten = self.ok(self.melden([{"adressat": "architekt", "text": "Prüfregel fehlt"}, {"adressat": "querschnitt", "text": "Zweiter Prüfer"},
                                     {"adressat": "einheit-o", "text": "Playbook schärfen"}]))
        self.assertEqual(len(daten["massnahmen"]), 3)
        with kern.lesen() as db:
            massnahmen = [dict(z) for z in db.execute("SELECT * FROM massnahmen ORDER BY id")]
            nachrichten = [dict(z) for z in db.execute(f"SELECT * FROM nachrichten WHERE id IN ({','.join('?' * 3)}) ORDER BY id", daten["nachrichten"])]
        self.assertEqual([(z["ebene"], z["bezug"], z["akteur"], z["status"], z["von"]) for z in massnahmen],
                         [("einheit", "A", a, "offen", "einheit-a-teamcoach") for a in ("unternehmensarchitekt", "einheit-q-po", "einheit-o-po")])
        self.assertTrue(massnahmen[0]["was"].startswith(f"Systemblick {self.p}: Prüfregel fehlt"))
        kern.zeit_lesen(massnahmen[0]["frist"])
        self.assertEqual({(z["an"], z["decke"], z["status"], z["vorgang"]) for z in nachrichten},
                         {(a, "ask", "offen", f"systemblick:{self.p}:A") for a in ("unternehmensarchitekt", "einheit-q-po", "einheit-o-po")})
        self.assertFalse([a for a in takt.faellige_arbeit()[0] if a["art"] == "eingang" and a["agent"] in ("einheit-q-po", "einheit-o-po")], "Decke ask weckt nicht")
        eintrag = self.letzter("systemblick.systemblick_melden")
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"]), ("einheit-a-teamcoach", "agent"))
        self.assertEqual(eintrag["daten"]["adressaten"], ["architekt", "querschnitt", "einheit-o"])

    def test_zu_viele_punkte(self):
        self.nein(self.melden([{"adressat": "architekt", "text": f"P{i}"} for i in range(4)]), "zu_viele_punkte")

    def test_adressat_unbekannt(self):
        self.nein(self.melden([{"adressat": "gruender", "text": "x"}]), "adressat_unbekannt")
        modell_aendern(lambda m: next(a for a in m["agents"] if a["id"] == "einheit-o-po").update(status="archiviert"))
        self.nein(self.melden([{"adressat": "einheit-o", "text": "x"}]), "adressat_unbekannt")

    def test_schon_gemeldet(self):
        self.ok(self.melden([{"adressat": "architekt", "text": "eins"}]))
        self.nein(self.melden([{"adressat": "querschnitt", "text": "zwei"}]), "schon_gemeldet")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM massnahmen").fetchone()[0], 1)

    def test_nicht_e_am(self):
        for agent, einheit in (("a1-teamcoach", "A"), ("einheit-a-po", "A"), ("einheit-q-teamcoach", "A"), ("einheit-a-teamcoach", "Q"), ("einheit-a-teamcoach", "X")):
            with self.subTest(agent=agent, einheit=einheit):
                self.nein(self.melden([{"adressat": "architekt", "text": "x"}], agent=agent, einheit=einheit), "nicht_e_am")

    def test_form_und_planung(self):
        self.nein(self.melden([]), "pflichtfeld_leer:punkte")
        self.nein(self.melden(["text"]), "punkt_ungueltig")
        self.nein(self.melden([{"adressat": "architekt", "text": " "}]), "pflichtfeld_leer:text")
        self.nein(self.melden([{"adressat": "architekt", "text": "x"}], planung="PL-999"), "planung_unbekannt")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'freigegeben' WHERE id = ?", (self.p,))
        self.nein(self.melden([{"adressat": "architekt", "text": "x"}]), "planung_nicht_abgeschlossen")


class NurLesen(FirmaTest):
    """S3: In einem Lauf der Art systemblick gehen nur lesende Werkzeuge und `systemblick_melden` (Art aus prozess.json, wie der Launcher sie schreibt)."""

    def lauf(self, art, agent="einheit-a-teamcoach"):
        ordner = kern.laufzeit() / "laeufe" / os.environ["COASE_RUN"]
        ordner.mkdir(parents=True, exist_ok=True)
        kern.json_schreiben(ordner / "prozess.json", {"run": os.environ["COASE_RUN"], "agent": agent, "modell": SONNET, "art": art})

    def test_schreibendes_werkzeug_verweigert(self):
        lage = self.zwei_ziele_abgeschlossen()
        p = lage["p"]
        self.lauf("systemblick")
        with self.als("einheit-a-teamcoach"):
            self.nein(controlling.massnahme_anlegen("einheit", "A", "selbst umsetzen", "a1-po", "2026-12-31"), "art_nur_lesen")
            self.nein(backlog.eintrag_anlegen("ziel", "Ziel", "Kunden", "Nutzen", "Lücke", "hoch"), "art_nur_lesen")
            self.ok(controlling.massnahmen())
            self.ok(backlog.lesen(lage["sa"]))
            self.ok(systemblick.systemblick_melden(p, "A", [{"adressat": "architekt", "text": "Punkt"}]))
        self.assertEqual(self.letzter("controlling.massnahme_anlegen")["ergebnis"], "REFUSED")

    def test_andere_art_unberuehrt(self):
        self.lauf("eingang")
        with self.als("einheit-a-teamcoach"):
            self.ok(controlling.massnahme_anlegen("einheit", "A", "Nachhalten", "a1-po", "2026-12-31"))

    def test_profil_der_art(self):
        erlaubt, verboten = profile.allowed_tools("fuehrung", "systemblick"), profile.disallowed_tools("fuehrung", "systemblick")
        self.assertEqual([w for w in erlaubt if not w.startswith("mcp__")], ["Read", "Grep", "Glob"])
        for name in ("Bash", "Write", "Edit", "Agent", "Bash(./firma lauf:*)", "Bash(./firma takt:*)"):
            self.assertIn(name, verboten)
        self.assertIn("Bash(./firma lauf:*)", profile.allowed_tools("fuehrung"), "ohne Art wie bisher")
        self.assertNotIn("Bash", profile.disallowed_tools("fuehrung"))
