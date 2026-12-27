"""RS-61b (OPL-112, Neuschnitt T-101): Bus-Kennung des Architekten im Briefing des Stabs.

Korrektur der Prüfung vor dem Bau (Urteil kuerzen), nach der gebaut ist:
k1: `profile.agentendatei` für stabs-agent enthält den Satz „Antworten und Informationen an den Architekten schickst du über den Bus an die Kennung
`unternehmensarchitekt` (Codes info.share oder info.request.clarification). `architekt` ist keine Kennung (empfaenger_unbekannt). Eine Eskalation geht nie
an ihn.“ (neue Regel in PROFILE['stab']['regeln']). Nachweis: der Test liest die erzeugte Agentendatei und findet `unternehmensarchitekt` und `info.share`.
k2: Eine Nachricht stabs-agent → unternehmensarchitekt mit info.share wird angenommen, dieselbe an „architekt“ verweigert mit empfaenger_unbekannt. Die
Kennungen nimmt der Test aus dem Briefing selbst: Geprüft ist, dass das, was der Stab gesagt bekommt, auf dem Bus stimmt. Das Verhalten des Busses ändert
RS-61b nicht; rot am alten Stand sind die k2-Tests, weil das Briefing keine Kennung nennt.
Das alte k2 (melder.py) entfällt, Ersatz ist `signale.eingang_architekt_offen` aus RS-61a (test_rs61a_eingang_architekt.py)."""
import re
from pathlib import Path

from hilfe import FirmaTest, PLATTFORMEN_ORDNER, kleines_modell

import bus
import kern
import profile

ARCHITEKT = "unternehmensarchitekt"
SATZ = ("Antworten und Informationen an den Architekten schickst du über den Bus an die Kennung `unternehmensarchitekt` (Codes info.share oder "
        "info.request.clarification). `architekt` ist keine Kennung (empfaenger_unbekannt). Eine Eskalation geht nie an ihn.")


def agentendatei_stab():
    """Die Agentendatei des Stabs aus dem einzigen Generator (`profile.agentendatei`), mit Agent und Blueprint des Testmodells."""
    m = kleines_modell()
    agent = next(a for a in m["agents"] if a["id"] == kern.STAB_AGENT)
    blueprint = next(b for b in m["blueprints"] if b["id"] == agent["blueprint"].partition("@")[0])
    return profile.agentendatei(agent, blueprint, m)


def arbeitsregeln(text):
    """Der Abschnitt „Arbeitsregeln“ der Agentendatei, ohne die Abschnitte davor und danach."""
    teil = text.split("\n## Arbeitsregeln\n", 1)
    if len(teil) != 2:
        raise AssertionError("Abschnitt Arbeitsregeln fehlt")
    return teil[1].split("\n## ", 1)[0]


def kennungen_aus_briefing(text):
    """(Kennung für Antworten, Codes, falsche Kennung, Grund) aus der Regel der Agentendatei; AssertionError, wenn die Regel fehlt."""
    treffer = re.search(r"an die Kennung `([^`]+)` \(Codes ([a-z.]+) oder ([a-z.]+)\)\. `([^`]+)` ist keine Kennung \(([a-z_]+)\)", arbeitsregeln(text))
    if treffer is None:
        raise AssertionError("Das Briefing des Stabs nennt keine Bus-Kennung des Architekten")
    kennung, code_1, code_2, falsch, grund = treffer.groups()
    return kennung, (code_1, code_2), falsch, grund


class Briefing(FirmaTest):
    # --- k1 ------------------------------------------------------------------------------------------------------------------------------------------

    def test_rs61b_k1_agentendatei_des_stabs_nennt_die_kennung(self):
        """Alter Stand: Die Arbeitsregeln des Stabs nennen den Architekten nur als Auftragnehmer, die Regel fehlt (rot)."""
        regeln = arbeitsregeln(agentendatei_stab())
        self.assertIn(f"- {SATZ}\n", regeln, "der Satz steht wörtlich als eigene Arbeitsregel")
        self.assertIn("`unternehmensarchitekt`", regeln)
        self.assertIn("info.share", regeln)
        self.assertIn("info.request.clarification", regeln)

    def test_rs61b_k1_regel_steht_im_profil_stab(self):
        """Die Regel gehört zum Profil stab (PROFILE['stab']['regeln']), genau einmal. Alter Stand: fehlt (rot)."""
        self.assertEqual(profile.PROFILE["stab"]["regeln"].count(SATZ), 1)

    def test_rs61b_k1_nur_im_profil_stab(self):
        """Negativtest: Kein anderes Profil bekommt die Regel. Alter Stand: rot, weil auch das Profil stab sie nicht hat (Zählung 0 statt 1)."""
        mit = sorted(name for name, p in profile.PROFILE.items() if SATZ in p["regeln"])
        self.assertEqual(mit, ["stab"])

    def test_rs61b_k1_subagent_des_stabs_bekommt_die_regel(self):
        """Subagenten tragen dieselben Arbeitsregeln (Richtung Gruender 2026-11-02, `profile.subagent_regeln`). Alter Stand: fehlt (rot)."""
        m = kleines_modell()
        agent = next(a for a in m["agents"] if a["id"] == kern.STAB_AGENT)
        blueprint = next(b for b in m["blueprints"] if b["id"] == "stabs-agent")
        self.assertIn(SATZ, profile.subagent_regeln(agent, blueprint, m))

    # --- k2 ------------------------------------------------------------------------------------------------------------------------------------------

    def test_rs61b_k2_info_share_an_die_kennung_aus_dem_briefing_angenommen(self):
        """Die Kennung aus dem Briefing nimmt info.share vom Stab an; die Nachricht steht offen im Eingang des Architekten.
        Alter Stand: Das Briefing nennt keine Kennung (rot); der Bus selbst ist unverändert."""
        kennung, codes, _, _ = kennungen_aus_briefing(agentendatei_stab())
        self.assertEqual(kennung, ARCHITEKT)
        self.assertIn("info.share", codes)
        self.vorgaenge()
        with self.als(kern.STAB_AGENT):
            daten = self.ok(bus.code_senden(kennung, "info.share", "V-1"))
        with kern.lesen() as db:
            zeile = db.execute("SELECT von, an, code, status FROM nachrichten WHERE id = ?", (daten["id"],)).fetchone()
        self.assertEqual(tuple(zeile), (kern.STAB_AGENT, ARCHITEKT, "info.share", "offen"))
        with self.als(ARCHITEKT):
            self.assertIn(daten["id"], [n["id"] for n in self.ok(bus.eingang())["nachrichten"]])

    def test_rs61b_k2_beide_codes_des_briefings_angenommen(self):
        """Jeder Code, den das Briefing nennt, geht vom Stab an die Kennung. Alter Stand: Das Briefing nennt keine Codes (rot)."""
        kennung, codes, _, _ = kennungen_aus_briefing(agentendatei_stab())
        self.assertEqual(set(codes), {"info.share", "info.request.clarification"})
        self.vorgaenge()
        with self.als(kern.STAB_AGENT):
            for nummer, code in enumerate(codes, start=1):
                with self.subTest(code=code):
                    self.ok(bus.code_senden(kennung, code, f"V-{nummer}"))

    def test_rs61b_k2_architekt_ist_keine_kennung(self):
        """Negativtest: info.share an die im Briefing genannte falsche Kennung „architekt“ verweigert der Bus mit dem genannten Grund, ohne Zeile.
        Alter Stand: Das Briefing nennt weder die falsche Kennung noch den Grund (rot)."""
        _, _, falsch, grund = kennungen_aus_briefing(agentendatei_stab())
        self.assertEqual((falsch, grund), ("architekt", "empfaenger_unbekannt"))
        self.vorgaenge()
        with kern.lesen() as db:
            vorher = db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0]
        with self.als(kern.STAB_AGENT):
            antwort = self.nein(bus.code_senden(falsch, "info.share", "V-1"), grund)
        self.assertEqual(antwort["grund"], "empfaenger_unbekannt")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0], vorher, "keine Nachricht geschrieben")


# --- U17e k4: Rückmeldepflicht des Stabs (BR-116, BR-117; Entscheidung Gruender 13.12.) ---------------------------------------------------------------------

U17E_KENNUNG = "Rückmeldepflicht (U17e)"
MANDAT_STAB = Path(PLATTFORMEN_ORDNER).parent / "mandates" / "stabs-agent.md"
MAX_ZEILEN_AGENT = 60  # wie `bootstrap/erzeugen.MAX_ZEILEN_AGENT`: `./firma pruefen` meldet sonst agentendatei_zu_lang


def u17e_regel():
    """Die eine Regel der Rückmeldepflicht im Profil stab; AssertionError, wenn sie fehlt oder doppelt steht."""
    treffer = [r for r in profile.PROFILE["stab"]["regeln"] if r.startswith(U17E_KENNUNG)]
    if len(treffer) != 1:
        raise AssertionError(f"Regel der Rückmeldepflicht {len(treffer)}-mal im Profil stab")
    return treffer[0]


class U17eRueckmeldepflicht(FirmaTest):
    """k4: Mandat und Regeln des Profils stab tragen die Rückmeldepflicht. Alter Stand: Regel und Absatz im Mandat fehlen, jeder Test ist rot."""

    def test_s4_regel_genau_einmal_im_profil_stab(self):
        self.assertEqual(sum(r.startswith(U17E_KENNUNG) for r in profile.PROFILE["stab"]["regeln"]), 1)

    def test_s4_regel_nennt_jede_teilaussage(self):
        """Nach jedem Lauf und jedem Tor, Bus an `unternehmensarchitekt`, DECIDED/REFUSED mit Grund und Kennungen, melden statt umgehen, nie bestätigen."""
        regel = u17e_regel()
        for text in ("Nach jedem Lauf, den du startest", "nach jedem Tor", "über den Bus an `unternehmensarchitekt`", "info.share",
                     "DECIDED oder REFUSED mit Grund", "Kennungen (Lauf, Antrag, Story, Außenschritt)",
                     "Weigert sich die Plattform oder der Auto-Modus von Claude Code, meldest du das, statt es zu umgehen",
                     "„Ohne Sandbox“ oder „immer erlauben“ bestätigst du nie"):
            with self.subTest(text=text):
                self.assertIn(text, regel)

    def test_s4_agentendatei_und_subagent_tragen_die_regel(self):
        """Die erzeugte Agentendatei des Stabs nennt die Regel als eigene Arbeitsregel, jeder Subagent bekommt sie; die Datei bleibt unter der Grenze."""
        regel = u17e_regel()
        text = agentendatei_stab()
        self.assertIn(f"- {regel}\n", arbeitsregeln(text))
        self.assertLess(len(text.splitlines()), MAX_ZEILEN_AGENT)
        m = kleines_modell()
        agent = next(a for a in m["agents"] if a["id"] == kern.STAB_AGENT)
        blueprint = next(b for b in m["blueprints"] if b["id"] == "stabs-agent")
        self.assertIn(regel, profile.subagent_regeln(agent, blueprint, m))

    def test_s4_negativ_nur_im_profil_stab(self):
        mit = sorted(name for name, p in profile.PROFILE.items() if any(r.startswith(U17E_KENNUNG) for r in p["regeln"]))
        self.assertEqual(mit, ["stab"])

    def test_s4_negativ_pflicht_ohne_neues_recht(self):
        """Die Regel nennt SendMessage gesperrt, und gesperrt bleibt es: im Lauf (`disallowed_tools`) und in den Einstellungen der Firma (`deny`).
        RemoteTrigger ebenso.
        Geändert mit U17f (k1, Entscheidung Gruender 13.12. „Eng lockern“): Nach der Doku von Claude Code gewinnt `deny` gegen das Overlay der Stab-Sitzung, darum
        stehen SendMessage und ListAgents nach dem Muster von STAB_SITZUNG_FREIGEGEBEN nicht mehr in EINSTELLUNGEN_VERBOTEN. Gesperrt bleiben sie im Lauf
        (`disallowed_tools`), und ausgeliefert (Schalter `stab_nachrichten` aus) sperrt sie der Guard jedem Aufrufer; RemoteTrigger bleibt unter `deny`."""
        import backlog
        import guard
        import json
        self.assertIn("SendMessage ist gesperrt, der Bus ist der Weg", u17e_regel())
        self.assertFalse(backlog.schalter_an(backlog.STAB_NACHRICHTEN_SCHALTER), "ausgeliefert aus (seit U17h ein k9-Schalter)")
        for werkzeug in ("SendMessage", "ListAgents", "RemoteTrigger"):
            with self.subTest(werkzeug=werkzeug):
                self.assertIn(werkzeug, profile.disallowed_tools("stab"))
                self.assertNotIn(werkzeug, profile.allowed_tools("stab"))
        self.assertIn("RemoteTrigger", profile.EINSTELLUNGEN_VERBOTEN)
        for werkzeug in ("SendMessage", "ListAgents"):
            with self.subTest(werkzeug=werkzeug, weg="guard"):
                code, _, fehler = guard.ausfuehren(json.dumps({"tool_name": werkzeug, "tool_input": {"to": ARCHITEKT, "message": "x"}, "cwd": str(self.home)}))
                self.assertEqual(code, 2, fehler)
                self.assertTrue(fehler.startswith("REFUSED nachricht_"), fehler)

    def test_s4_meldung_an_die_kennung_der_regel_geht_ueber_den_bus(self):
        """Die Kennung und der Code aus der Regel funktionieren auf dem Bus: info.share vom Stab an `unternehmensarchitekt` steht offen in dessen Eingang."""
        treffer = re.search(r"über den Bus an `([^`]+)` \(Code ([a-z.]+)\)", u17e_regel())
        self.assertIsNotNone(treffer)
        kennung, code = treffer.groups()
        self.assertEqual((kennung, code), (ARCHITEKT, "info.share"))
        self.vorgaenge()
        with self.als(kern.STAB_AGENT):
            daten = self.ok(bus.code_senden(kennung, code, "V-1"))
        with self.als(ARCHITEKT):
            self.assertIn(daten["id"], [n["id"] for n in self.ok(bus.eingang())["nachrichten"]])

    def test_s4_mandat_des_stabs_traegt_die_pflicht(self):
        text = MANDAT_STAB.read_text(encoding="utf-8")
        absatz = next((z for z in text.split("\nRückmeldepflicht (U17e")[1:2]), None)
        self.assertIsNotNone(absatz, "Absatz Rückmeldepflicht (U17e) fehlt im Mandat")
        absatz = absatz.split("\nKill-Switch:", 1)[0]
        for text in ("Nach jedem Lauf, den der Stab startet, und nach jedem Tor", "DECIDED oder REFUSED mit Grund", "`unternehmensarchitekt`",
                     "statt es zu umgehen", "„Ohne Sandbox“ oder „immer erlauben“ bestätigt er nie", "SendMessage bleibt gesperrt"):
            with self.subTest(text=text):
                self.assertIn(text, absatz)


if __name__ == "__main__":
    import unittest
    unittest.main()
