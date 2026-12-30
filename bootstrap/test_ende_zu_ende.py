#!/usr/bin/env python3
"""Probelauf einer ganzen Firma: Spawn, Ziel zur Freigabe, Feature, Story, Prüflauf in der Sandbox, Prüfungen, Abnahme, Dashboard, Kette, Sichern, Einspielen.

Aufruf: <python mit PyYAML> bootstrap/test_ende_zu_ende.py [firma] [--geruest Q] [--max-usd X] [--behalten] [--echt]
`firma` ist ein leerer Zielordner, Standard ein temporärer. Daneben entsteht `zweite-<firma>`.

Ohne --echt: Ein falsches `claude` steht vorne auf dem PATH und kostet nichts. Es kann keine Werkzeuge aufrufen, also ruft dieser Test sie
stellvertretend, mit genau der MCP-Konfiguration, die der Launcher dem Lauf gegeben hat. Was das nicht beweist, steht in NICHT_BEWIESEN.
Mit --echt: das echte `claude` mit Haiku und kleinem Deckel. Die Agenten rufen die Werkzeuge selbst, dieser Test prüft nur das Ergebnis.
Das kostet echtes Budget (Richtwert: 15 Läufe bis zum Deckel --max-usd) und braucht einmal Internet für PyYAML.

Exit 0: alles belegt. 1: Prüfung rot, der Ordner bleibt zum Nachsehen liegen. 2: verweigert.
"""
import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MODELL = "claude-haiku-5-5"
NAME, EMAIL = "Probelauf", "probelauf@example.invalid"
PRODUKT = "testprodukt"
MAX_TAKTE_ECHT = 10
SPAWN_OHNE = ("_lokal", "quellrepo-lokal", "input", "__pycache__", ".git", ".venv", ".DS_Store")
UT, TEAM_PO, AM, K5, EINHEIT_PO, STAB = "a1-referenz-implementierer-1", "a1-po", "a1-teamcoach", "qs-pruefer-1", "einheit-a-po", "stabs-agent"
ARCHITEKT = "unternehmensarchitekt"
ZIEL_WAS = "Probeziel nur für Einheit A: Team A1 legt probe.txt im Testprodukt an. Die anderen Einheiten sind nicht betroffen."  # Echte E-PO entscheiden selbst, ob sie beitragen.
FELDER = {"fuer_wen": "die Prüfung", "wozu": "Der Durchlauf ist belegt.", "konsequenz": "Keine Aussage zur Firma.", "qualitaet": "alle Prüfungen grün"}
STORY_FELDER = {"aendert": "probe.txt", "braucht": "keine", "erzeugt": "probe.txt",  # S-434, G-2: Pflichtfelder der Story-Vorlage
                "faehigkeiten": "keine", "voraussetzungen": "keine"}  # S-464 (A-k10)
PROBE_TEST = (  # Eintrag 039: Das Kriterium der Story nennt die Prüfung unittest, die Plattform führt diesen Test aus.
    "import unittest\nfrom pathlib import Path\n\n\nclass Probe(unittest.TestCase):\n    def test_probe_liegt_im_repo(self):\n"
    "        self.assertTrue((Path(__file__).resolve().parent.parent / \"probe.txt\").is_file())\n"
)
TEST_SCHLUESSEL = "sk-" + "ant-nur-ein-test-schluessel"  # Zusammengesetzt: Stünde es am Stück hier, träfe der Scan der Sicherung dieses Gerüst.
LAUF_NAMEN = {"HOME", "PATH", "USER", "LANG", "TMPDIR", "COASE_HOME", "COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_TIEFE", "COASE_MODELL", "COASE_MODELL_ERSATZ",
              "DISABLE_AUTOUPDATER"}  # U7bb: Auto-Update aus (Gruender 12.12.), mit Absicht in jedem Lauf
# U6e (Festlegung 1): Testwert in der Form eines Entscheidungseintrags für die Zeile der Agentensandbox der Probefirma (wie `hilfe.AGENTENSANDBOX_ENTSCHEIDUNG`).
AGENTENSANDBOX_ENTSCHEIDUNG = "decisions/2026-12-12-113-agentensandbox-probe.md"
# U6e (Festlegung 3): In den Repos, die der Probelauf selbst anlegt, startet git keine Wartung im Hintergrund und keinen fsmonitor (lokal gesetzt, zusätzlich
# zu den GIT_CONFIG-Paaren der Testhilfe).
GIT_LOKAL_OHNE_WARTUNG = (("gc.auto", "0"), ("maintenance.auto", "false"), ("core.fsmonitor", "false"))
# U6e Nachbesserung 1: Dieselben Werte gelten auch in den Repos, die spawn.py und das Einspielen in der Probefirma anlegen, ohne Änderung an der Plattform:
# als globale git-Konfiguration nur für den Probelauf (GIT_GLOBAL im Temp, über GIT_CONFIG_GLOBAL; spawn.py reicht die Umgebung an git weiter) und, ohne
# --echt, als `.gitconfig` im HOME der Probefirma. Dieses HOME reicht `launcher.saubere_umgebung` an jeden Lauf durch, GIT_CONFIG_GLOBAL nicht; git liest
# dann `$HOME/.gitconfig`. Das git der Plattform setzt die Werte ohnehin selbst (`sicherung.GIT_OHNE_NETZ`).
GIT_GLOBAL = "gitconfig-test"
# U6f (Festlegung 1): Bei Rot nennt die Prüfung des Prüflaufs zusätzlich `grund` und die letzten AUSZUG_ZEICHEN Zeichen der `ausgabe` aus `prueflaeufe`;
# verglichen werden weiter nur diese Felder.
AUSZUG_ZEICHEN = 1500
PRUEFLAUF_VERGLEICH = ("kriterium", "pruefung", "produkt", "commit_hash", "ergebnis")
# U6f (Festlegung 3): Takt-Schritte, die einen Prüf- oder Messlauf betreffen. Endet ihre Prüfung rot, nennt die Meldung den Grund, falls es ihn gibt.
PRUEF_TAKTE = ("prueflauf", "messlauf", "zustimmungslauf")


def auszug_bereinigen(text):
    """U6f (Festlegung 2): Ein Auszug der Ausgabe eines Prüflaufs ohne absolute Pfade und damit ohne Benutzernamen in Pfaden, mit denselben Funktionen wie
    der Befund aus U6e (`prueflauf._befehlszeile`): erst `prueflauf._ABSOLUTER_PFAD` (der Teil bis zum letzten `/`), dann `sicherung.bereinigen`
    (Pfade dieses Rechners, Secrets)."""
    ordner = str(REPO / "plattformen")
    if ordner not in sys.path:
        sys.path.insert(0, ordner)
    import prueflauf
    import sicherung
    return sicherung.bereinigen(prueflauf._ABSOLUTER_PFAD.sub("", text))


def git_konfiguration():
    """U6e Nachbesserung 1: GIT_LOKAL_OHNE_WARTUNG als Inhalt einer git-Konfigurationsdatei."""
    abschnitte = {}
    for schluessel, wert in GIT_LOKAL_OHNE_WARTUNG:
        abschnitt, _, name = schluessel.partition(".")
        abschnitte.setdefault(abschnitt, []).append(f"\t{name} = {wert}\n")
    return "".join(f"[{abschnitt}]\n" + "".join(zeilen) for abschnitt, zeilen in abschnitte.items())
NICHT_BEWIESEN = (
    "Ein echtes Modell läuft, und Agenten rufen ihre Werkzeuge von sich aus auf (Ablauf aus der Agentendatei, Auftragstexte, Haiku im kleinen Budget)",
    "Claude Code liest .claude/agents/<id>.md, tools und disallowedTools aus dem Frontmatter, --allowedTools, --permission-mode dontAsk",
    "--model schlägt model aus dem Frontmatter: Sonst läuft der Probelauf nicht auf Haiku (--echt prüft das an modelUsage)",
    "Claude Code startet die Plattformen aus --mcp-config und setzt deren env; --strict-mcp-config; ${COASE_AGENT} in .mcp.json (seit 0.14.0 ohne Standardwert: was Claude Code bei ungesetzter Variable tut, ist offen, OFFEN.md k0140-3)",
    "Claude Code ruft den Hook aus .claude/settings.json mit --setting-sources project auf und bricht bei Exit 2 ab (hier ruft der Test denselben Befehl selbst)",
    "--max-budget-usd und --max-turns stoppen wirklich; Anmeldung über den Schlüsselbund mit bereinigter Umgebung",
    "Echte Ausgabe: Form von modelUsage und permission_denials, echte Kosten, Dauer, Abbrüche",
    "Bash-Muster gegen echte Befehle: Das Arbeiten in produkte/ aus dem Firmenordner (cwd ist kein Git-Repo) hat der Test hier selbst ausgeführt, nicht der Agent",
    "Die interaktive Session: `claude` im Firmenordner, /initialisierung, ./firma stab und ./firma architekt, Rückfrage bei git push",
    "Der Spawn mit eigener .venv (pip braucht Internet); der Test nutzt --ohne-venv",
    "Kill-Switch gegen einen echten Claude-Prozess samt MCP-Kindern; Windows und Linux, gelaufen ist nur dieser Rechner",
)


class Rot(Exception):
    pass


def zweiter_ordner(firma):
    """Der Name darf nicht mit dem ersten beginnen, sonst träfe die Pfadsuche jeden Pfad des zweiten."""
    return firma.with_name("zweite-" + firma.name)


def umgebung_bauen(echt, wurzel, falsches_claude=None):
    """Die Umgebung eines Menschen im eigenen Terminal. Ohne --echt steht das falsche claude vorn, und der Test legt Köder aus, die der Launcher nicht durchlassen darf."""
    umgebung = {k: v for k, v in os.environ.items() if not k.startswith(("COASE_", "CLAUDE_CODE_", "ANTHROPIC_")) and k != "CLAUDECODE"}
    pfad = [str(Path(sys.executable).parent), os.environ.get("PATH", "")]
    umgebung.update(COASE_MODELL_ERSATZ=MODELL, GIT_CONFIG_GLOBAL=str(Path(wurzel) / GIT_GLOBAL), GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    if not echt:
        pfad.insert(0, str(falsches_claude))
        umgebung.update({"HOME": str(Path(wurzel) / "home"), "ANTHROPIC_API_KEY": TEST_SCHLUESSEL, "CLAUDE_CODE_ENTRYPOINT": "koeder"})
    umgebung["PATH"] = os.pathsep.join(pfad)
    return umgebung


def agentensandbox_zeile(betriebsart=None, maschinen_id=None):
    """U6e (Festlegung 1): die Zeile für `platforms.agentensandbox`, mit der die Probefirma unter linux und wsl wie ein Betrieb eingerichtet ist: Kennung dieses
    Rechners, wie sie die Probe liest (`launcher.rechner_kennung`), die Version des falschen claude (`falsches_claude.VERSION`) und ein Testwert als
    Entscheidungseintrag. Unter macos (und jeder Art außerhalb von `launcher.AGENTENSANDBOX_ARTEN`) None: dort gibt es kein Tor. Eine unbekannte Betriebsart
    ist None; dann verweigert der Launcher selbst (`betriebsart_unbekannt`). Nähte für Tests als Parameter (wie U7bb): `betriebsart` (None heißt
    `kern.betriebsart()`) und `maschinen_id` (Pfad der machine-id, None heißt die des Rechners). Kein Schalter, keine Umgebungsvariable; das Tor prüft
    weiter echt, gegen Modell, machine-id, PATH und `claude --version`."""
    for ordner in (REPO / "plattformen" / "tests", REPO / "plattformen"):
        if str(ordner) not in sys.path:
            sys.path.insert(0, str(ordner))
    import falsches_claude
    import kern
    import launcher
    if betriebsart is None:
        try:
            betriebsart = kern.betriebsart()
        except kern.Verweigert:
            return None
    if betriebsart not in launcher.AGENTENSANDBOX_ARTEN:
        return None
    rechner = launcher.rechner_kennung(maschinen_id)
    if rechner is None:
        raise Rot("Agentensandbox: Die Kennung dieses Rechners ist nicht lesbar (machine-id), die Probefirma lässt sich nicht wie ein Betrieb einrichten")
    return {"rechner": rechner, "claude_version": falsches_claude.VERSION, "entscheidung": AGENTENSANDBOX_ENTSCHEIDUNG}


def pfade_suchen(ordner, muster):
    """Dateien unter `ordner`, die eines der Muster enthalten. In .git zählt nur config, die Objekte sind komprimiert."""
    roh = [str(m).encode() for m in muster]
    treffer = []
    for datei in sorted(Path(ordner).rglob("*")):
        teile = datei.relative_to(ordner).parts
        if ".venv" in teile or not datei.is_file() or datei.is_symlink() or (".git" in teile and datei.name != "config"):
            continue
        inhalt = datei.read_bytes()
        if any(m in inhalt for m in roh):
            treffer.append("/".join(teile))
    return treffer


class Durchlauf:
    def __init__(self, firma, wurzel, echt, geruest, max_usd, betriebsart=None, maschinen_id=None):
        self.firma_eins = self.aktiv = firma
        self.zweite = zweiter_ordner(firma)
        self.wurzel, self.echt, self.geruest, self.max_usd = wurzel, echt, geruest, max_usd
        self.betriebsart, self.maschinen_id = betriebsart, maschinen_id  # U6e: Nähte für Tests (`agentensandbox_zeile`), im Probelauf None
        self.agentensandbox = None  # U6e: die Zeile, mit der die Probefirma eingerichtet ist, sonst None
        self.pruefung = "pytest" if echt else "unittest"  # Echt: aus der Prüfumgebung, die der Lauf von PyPI baut. Sonst ohne Netz mit dem Python des Systems.
        self.produkt = wurzel / "quelle-produkt"
        self.falsch = None
        self.stand = {}  # Agent → letzter Aufruf des falschen claude, also die MCP-Konfiguration seines Laufs
        self.pruefungen = 0
        (wurzel / "home").mkdir(exist_ok=True)
        (wurzel / GIT_GLOBAL).write_text(git_konfiguration(), encoding="utf-8")  # U6e Nachbesserung 1
        if not echt:  # mit --echt gehört HOME dem Menschen
            (wurzel / "home" / ".gitconfig").write_text(git_konfiguration(), encoding="utf-8")
        if not echt:
            sys.path.insert(0, str(REPO / "plattformen" / "tests"))
            import falsches_claude
            self.falsch = falsches_claude.FalschesClaude()
            self.erfolg = falsches_claude.ERFOLG
        self.umgebung = umgebung_bauen(echt, wurzel, self.falsch.ordner if self.falsch else None)

    # --- Hilfen ---------------------------------------------------------------

    def pruefe(self, bedingung, text, details=""):
        if not bedingung:
            raise Rot(f"{text}: {details}" if details != "" else text)
        self.pruefungen += 1
        print(f"ok  {text}")

    def befehl(self, *teile, env=None, eingabe=None, cwd=None, timeout=600):
        return subprocess.run([str(t) for t in teile], input=eingabe, stdin=None if eingabe is not None else subprocess.DEVNULL, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=env or self.umgebung, cwd=cwd, timeout=timeout)

    def git(self, *teile):
        fertig = self.befehl("git", *teile)
        self.pruefe_still(fertig.returncode == 0, f"git {teile}", fertig.stderr)
        return fertig.stdout.strip()

    @staticmethod
    def pruefe_still(bedingung, text, details=""):
        if not bedingung:
            raise Rot(f"{text}: {details}")

    def firma(self, *teile, env=None):
        """Ohne `env` handelt der Mensch im eigenen Terminal: Seit 0.14.0 braucht er dafür ein Terminal an stdin, ein steuerndes Terminal und kein claude in der
        Elternkette. Der Test gibt dem Befehl ein Pseudo-Terminal (`plattformen/tests/terminal.py`, dort steht die Grenze dieser Prüfung). Mit `env` (ein Agent
        versucht es) läuft der Befehl ohne Terminal wie aus dem Bash-Werkzeug."""
        if env is None and os.name != "nt":
            sys.path.insert(0, str(REPO / "plattformen" / "tests"))
            from terminal import im_terminal
            return im_terminal([str(self.aktiv / "firma"), *[str(t) for t in teile]], env=self.umgebung, timeout=600)
        return self.befehl(self.aktiv / "firma", *teile, env=env)

    @staticmethod
    def antwort(fertig):
        """Die Form der CLI: erste Zeile DECIDED oder REFUSED, danach JSON."""
        kopf, _, rest = fertig.stdout.strip().partition("\n")
        wort, _, wert = kopf.partition(" ")
        try:
            daten = json.loads(rest) if rest else {}
        except ValueError:
            daten = {"roh": rest}
        return {"status": wort, "wert": wert, "daten": daten, "code": fertig.returncode, "stderr": fertig.stderr}

    def mensch(self, *teile):
        """Ein Befehl, der gelingen muss, wie Gruender ihn im eigenen Terminal tippt."""
        antwort = self.antwort(self.firma(*teile))
        self.pruefe_still(antwort["code"] == 0 and antwort["status"] == "DECIDED", f"firma {' '.join(map(str, teile))}", antwort)
        return antwort

    def db(self, sql, *werte):
        verbindung = sqlite3.connect((self.aktiv / "laufzeit" / "firma.sqlite").as_uri() + "?mode=ro", uri=True)
        verbindung.row_factory = sqlite3.Row
        try:
            return [dict(z) for z in verbindung.execute(sql, werte).fetchall()]
        finally:
            verbindung.close()

    def status_von(self, eintrag):
        return self.db("SELECT status FROM eintraege WHERE id = ?", eintrag)[0]["status"]

    def kette(self):
        datei = self.aktiv / "laufzeit" / "nachweis.jsonl"
        return [json.loads(z) for z in datei.read_text(encoding="utf-8").splitlines() if z.strip()]

    def erzeuger(self, ordner, *teile):
        return self.befehl(sys.executable, self.aktiv / "geruest" / "bootstrap" / "erzeugen.py", ordner, *teile)

    # --- Läufe und Werkzeuge --------------------------------------------------

    def server(self, agent):
        """Mit falschem claude die Konfiguration des letzten Laufs, sonst die der Rolle. Beide tragen nur die Plattformen des Profils."""
        if agent in self.stand:
            return self.stand[agent]["mcp"]["mcpServers"]
        return json.loads((self.aktiv / "laufzeit" / "mcp" / f"{agent}.json").read_text(encoding="utf-8"))["mcpServers"]

    def rufe(self, agent, plattform, name, **argumente):
        """Ein Werkzeug über echtes stdio, so wie Claude Code den Server startet. Die Identität steht nur in der Umgebung des Servers."""
        server = self.server(agent)
        ausserhalb_profil = plattform not in server
        if ausserhalb_profil:
            # S-622: Das Profil umsetzung_code nennt `nachweis` nicht; der Probelauf bucht die Entscheidung des Agenten trotzdem mit dessen Identität
            # (Umgebung des Backlog-Eintrags), nur mit dem Server der Plattform nachweis. Die Lücke im Profil ist nicht Gegenstand von S-622.
            basis = server["backlog"]
            server = {**server, plattform: {**basis, "args": [*basis["args"][:-1], plattform]}}
        eintrag = server[plattform]
        env ={k: self.umgebung[k] for k in ("PATH", "HOME") if k in self.umgebung} | eintrag["env"]
        # 0.14.0, K3: wie Claude Code erst der PreToolUse-Hook (der echte Guard) mit der `tool_use_id`, dann der Aufruf mit derselben Kennung in `_meta`.
        self.aufrufe = getattr(self, "aufrufe", 0) + 1
        kennung = f"toolu_probelauf{os.getpid()}x{self.aufrufe}"
        if ausserhalb_profil:
            # S-622: Der Guard sperrt zu Recht eine Plattform außerhalb des Profils (die Lücke nennt der Bericht, sie ist nicht Gegenstand). Der Server verlangt aber die
            # Zuordnung der `tool_use_id` (ML-351: aufruf_unbekannt/keine_zuordnung); der Probelauf legt sie in der Form des Hooks selbst ab, mit der Identität des Agenten.
            ablage = Path(env.get("COASE_HOME") or self.aktiv) / "laufzeit" / "detail" / "aufrufe"
            ablage.mkdir(parents=True, exist_ok=True)
            (ablage / f"{kennung}.json").write_text(json.dumps({
                "tool_use_id": kennung, "werkzeug": f"mcp__{plattform}__{name}", "agent": env.get("COASE_AGENT", ""), "lauf": env.get("COASE_RUN", ""),
                "sitzung": env.get("COASE_SITZUNG", ""), "teil": "", "detail": "", "session_id": "", "ts": "2026-11-25T00:00:00+00:00"}), encoding="utf-8")
        else:
            hook = self.befehl(eintrag["command"], Path(eintrag["args"][0]).parent / "guard.py", env=env, timeout=60,
                               eingabe=json.dumps({"hook_event_name": "PreToolUse", "tool_name": f"mcp__{plattform}__{name}", "tool_input": argumente, "tool_use_id": kennung}))
            self.pruefe_still(hook.returncode == 0, f"Guard sperrt MCP {plattform}.{name}", hook.stderr[-400:])
        nachrichten = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "probelauf", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": argumente, "_meta": {"claudecode/toolUseId": kennung}}},
        ]
        fertig = self.befehl(eintrag["command"], *eintrag["args"], env=env, eingabe="".join(json.dumps(n) + "\n" for n in nachrichten), timeout=60)
        zeilen = [json.loads(z) for z in fertig.stdout.splitlines() if z.strip()]
        self.pruefe_still(len(zeilen) == 2 and zeilen[0]["result"]["protocolVersion"] == "2025-06-18", f"MCP {plattform}.{name} antwortet nicht", fertig.stderr[-400:])
        text = zeilen[1]["result"]["content"][0]["text"]
        kopf, _, rest = text.partition("\n")
        wort, _, wert = kopf.partition(" ")
        return {"status": wort, "wert": wert, "daten": json.loads(rest), "is_error": zeilen[1]["result"]["isError"]}

    def ja(self, agent, plattform, name, **argumente):
        antwort = self.rufe(agent, plattform, name, **argumente)
        self.pruefe_still(antwort["status"] == "DECIDED" and not antwort["is_error"], f"{agent} {plattform}.{name} muss gehen", antwort)
        return antwort["daten"]

    def nein(self, grund, agent, plattform, name, **argumente):
        antwort = self.rufe(agent, plattform, name, **argumente)
        self.pruefe(antwort["status"] == "REFUSED" and antwort["wert"].startswith(grund) and antwort["is_error"], f"Verbot: {agent} {name} → {grund}", antwort)

    def lauf(self, agent, auftrag, story=""):
        fertig = self.firma("lauf", agent, "--auftrag", auftrag, *(["--story", story] if story else []))
        ergebnis = json.loads(fertig.stdout.strip().splitlines()[-1].removeprefix("RESULT "))
        self.pruefe(fertig.returncode == 0 and ergebnis["status"] == "DECIDED" and not ergebnis["is_error"], f"Lauf {agent} ({ergebnis.get('run')})", ergebnis)
        self.nach_lauf(agent, ergebnis["run"])
        return ergebnis

    def nach_lauf(self, agent, run):
        """Was das falsche claude über den Start weiß: Es hält fest, womit es aufgerufen wurde."""
        if self.echt:
            return
        aufruf = next((a for a in self.falsch.aufrufe() if a["umgebung"].get("COASE_RUN") == run), None)
        self.pruefe_still(aufruf is not None, f"Kein Aufruf des falschen claude für {run}")
        argv, env, mcp = aufruf["argv"], aufruf["umgebung"], aufruf["mcp"]["mcpServers"]
        wert = lambda schalter: argv[argv.index(schalter) + 1]
        rolle = json.loads((self.aktiv / "laufzeit" / "mcp" / f"{agent}.json").read_text(encoding="utf-8"))["mcpServers"]
        fehler = []
        for schalter, soll in (("--agent", agent), ("--model", MODELL), ("--output-format", "json"), ("--permission-mode", "dontAsk"), ("--setting-sources", "project")):
            if wert(schalter) != soll:
                fehler.append(f"{schalter}={wert(schalter)}")
        fehler += [s for s in ("--strict-mcp-config", "--no-session-persistence") if s not in argv]
        if float(wert("--max-budget-usd")) > self.max_usd:
            fehler.append("budget")
        if not all(f"mcp__{p}" in wert("--allowedTools").split(",") for p in rolle):
            fehler.append("allowedTools")
        fremd = {name for name in env if name not in LAUF_NAMEN and not name.startswith("__CF_")}  # __CF_* setzt macOS selbst in jeden Prozess.
        if fremd:
            fehler.append(f"umgebung: {sorted(fremd)}")
        if TEST_SCHLUESSEL in json.dumps(aufruf):
            fehler.append("schluessel_durchgereicht")
        if (env.get("COASE_AGENT"), env.get("COASE_RUN"), env.get("COASE_HOME")) != (agent, run, str(self.aktiv)):
            fehler.append("identitaet")
        if set(mcp) != set(rolle) or any((e["env"].get("COASE_AGENT"), e["env"].get("COASE_RUN"), e["env"].get("COASE_HOME")) != (agent, run, str(self.aktiv)) for e in mcp.values()):
            fehler.append("mcp_konfig")
        if Path(aufruf["cwd"]).resolve() != self.aktiv.resolve() or aufruf["stdin_tty"]:
            fehler.append("start")
        self.pruefe_still(not fehler, f"Start von {run} ({agent})", fehler)
        self.stand[agent] = aufruf

    def takt(self, art, agent, gegenstand, auch=()):
        """Ein Takt muss genau diese Arbeit starten. Eingang und was in `auch` steht darf dazukommen, sonst nichts."""
        antwort = self.mensch("takt", "--einmal")
        gestartet = antwort["daten"]["gestartet"]
        passend = [g for g in gestartet if (g["art"], g["agent"], g["gegenstand"]) == (art, agent, gegenstand) and g["status"] == "DECIDED"]
        self.pruefe(len(passend) == 1, f"Takt startet {art}{' bei ' + agent if agent else ''} für {gegenstand}",
                    gestartet if len(passend) == 1 else self.takt_detail(art, gegenstand, gestartet))
        fremd = [g for g in gestartet if g["art"] not in (art, "eingang", *auch)]
        self.pruefe(not fremd, f"Takt startet nichts anderes neben {art}", fremd)
        for g in gestartet:
            if g["art"] in ("sitzung", "prueflauf"):  # Die Sitzung startet ihre Läufe selbst, je Teilnehmer und Runde. Der Prüflauf startet kein Modell.
                continue
            self.nach_lauf(g["agent"], g["run"])
            if g["art"] == "eingang" and not self.echt:
                for nachricht in self.ja(g["agent"], "bus", "eingang")["nachrichten"]:
                    self.ja(g["agent"], "bus", "erledigen", id=nachricht["id"], code="info.share")

    def takt_detail(self, art, gegenstand, gestartet):
        """U6f (Festlegung 3): Detail einer roten Takt-Prüfung. Betrifft der Schritt einen Prüf- oder Messlauf (PRUEF_TAKTE), kommt sein Grund dazu, falls es
        ihn gibt: aus den gestarteten Einträgen dieser Art und, beim Prüflauf, aus `prueflaeufe` der Story. Sonst wie bisher nur `gestartet`."""
        if art not in PRUEF_TAKTE:
            return gestartet
        gruende = [g["grund"] for g in gestartet if g.get("art") == art and g.get("gegenstand") == gegenstand and g.get("grund")]
        if art == "prueflauf":
            gruende += [f"{z['kriterium']}: {z['ergebnis']} {z['grund']}"
                        for z in self.db("SELECT kriterium, ergebnis, grund FROM prueflaeufe WHERE story = ? AND grund != '' ORDER BY ts, id", gegenstand)]
        return {"gestartet": gestartet, "grund": gruende} if gruende else gestartet

    def hook(self, agent, werkzeug, **eingabe):
        """Genau der Befehl aus internes Dokument, mit der Eingabe, die Claude Code ihm schickt."""
        kommando = json.loads((self.aktiv / ".claude" / "settings.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        env = {**self.umgebung, "COASE_HOME": str(self.aktiv), "COASE_AGENT": agent, "COASE_RUN": "hook-probe"}
        # S-921 (D-1831, fail-closed): Der Launcher schreibt prozess.json vor dem ersten Aufruf; ohne sie verweigert der Guard das Schreiben.
        lauf = self.aktiv / "laufzeit" / "laeufe" / "hook-probe"
        lauf.mkdir(parents=True, exist_ok=True)
        prozess = lauf / "prozess.json"
        prozess.write_text(json.dumps({"story": "x"}), encoding="utf-8")
        text = json.dumps({"session_id": "probe", "cwd": str(self.aktiv), "permission_mode": "dontAsk", "hook_event_name": "PreToolUse", "tool_name": werkzeug, "tool_input": eingabe, "tool_use_id": "t"})
        try:
            return self.befehl("sh", "-c", kommando, env=env, eingabe=text, cwd=self.aktiv)
        finally:
            prozess.unlink(missing_ok=True)  # der Launcher liest später alle prozess.json; eine Probe-Datei ohne Launcher-Felder ließe `firma lauf` mit KeyError scheitern

    def hook_sperrt(self, agent, werkzeug, **eingabe):
        vorher = len(self.kette())
        fertig = self.hook(agent, werkzeug, **eingabe)
        neu = self.kette()[vorher:]
        self.pruefe(fertig.returncode == 2 and "REFUSED" in fertig.stderr and [(e["art"], e["ergebnis"], e["agent"]) for e in neu] == [("guard.sperre", "REFUSED", agent)],
                    f"Hook sperrt {agent}: {werkzeug} {eingabe}", (fertig.returncode, fertig.stderr, neu))

    def hook_laesst(self, agent, werkzeug, **eingabe):
        fertig = self.hook(agent, werkzeug, **eingabe)
        self.pruefe(fertig.returncode == 0, f"Hook lässt {agent}: {werkzeug} {eingabe}", fertig.stderr)

    # --- Abschnitte -----------------------------------------------------------

    def aufbauen(self):
        quelle = self.geruest
        if quelle is None:
            quelle = self.wurzel / "quelle-geruest"
            shutil.copytree(REPO, quelle, ignore=shutil.ignore_patterns(*SPAWN_OHNE))
            self._a1_im_testprodukt(quelle)
            self._agentensandbox_im_geruest(quelle)
            self._zielphase_aus(quelle)
            self._messplan_tor_aus(quelle)
            self._einchecken(quelle)
            self.geruest = quelle
        self.produkt.mkdir()
        (self.produkt / "README.md").write_text("Test-Produkt für den Probelauf.\n", encoding="utf-8")
        (self.produkt / "tests").mkdir()
        (self.produkt / "tests" / "test_probe.py").write_text(PROBE_TEST, encoding="utf-8")
        self._einchecken(self.produkt)
        if self.falsch:
            self.falsch.verhalten(json={**self.erfolg, "result": f"Fertig. Belege unter {self.aktiv}/werkstatt und {self.wurzel}/anderswo."})
        fertig = self._spawn(self.aktiv, "--geruest", quelle, "--produkt", f"{PRODUKT}={self.produkt}")
        self.pruefe(fertig.returncode == 0 and "DECIDED" in fertig.stdout, "Spawn in einen leeren Ordner", fertig.stdout + fertig.stderr)
        self.agentensandbox_pruefen()
        self.pruefe(self.git("-C", self.aktiv / "produkte" / PRODUKT, "config", "--local", "user.email") == EMAIL, "Git-Identität lokal im Produkt")
        self.pruefe(json.loads((self.aktiv / "laufzeit" / "rahmen.json").read_text(encoding="utf-8"))["status"] == "vorschlag", "Rahmen ist nach dem Spawn nur Vorschlag")
        self.pruefe(not self.falsch or not self.falsch.aufrufe(), "Der Spawn startet keinen Agenten")
        pfad = self.aktiv / "laufzeit" / "konfiguration.json"
        konfig = json.loads(pfad.read_text(encoding="utf-8"))
        pfad.write_text(json.dumps({**konfig, "lauf_deckel_usd": self.max_usd, "max_turns": 15}), encoding="utf-8")
        if self.echt:  # Richtung Gruender 2026-11-04: Prüfumgebung bauen, Netzzugriff auf PyPI ist ok.
            gebaut = self.mensch("pruefumgebung", "bauen")
            self.pruefe(any(p.startswith("pytest==") for p in gebaut["daten"]["pakete"]), "Die Prüfumgebung ist gebaut", gebaut["daten"])

    def einheiten_und_produkte(self):
        """Eintrag 052: Nach dem Hook, damit ein toter Hook zuerst auffällt (test_toter_hook_faellt_auf nimmt ein fremdes Gerüst)."""
        modell = json.loads((self.aktiv / "laufzeit" / "modell.json").read_text(encoding="utf-8"))
        a1 = next(t for t in modell["teams"] if t["id"] == "A1")
        self.pruefe(a1.get("produkte") in (None, [PRODUKT]), "A1 arbeitet im Testprodukt", a1.get("produkte"))
        self.pruefe({"A", "M", "O", "Q"} <= set(self.einheiten()), "Das Modell hat die Einheiten A, M, O und Q (Eintrag 052)", sorted(self.einheiten()))
        kopie = self.mensch("produkt", "anlegen", "organisation", "--aus-geruest", "--mensch", "gruender")
        org = self.aktiv / "produkte" / "organisation"
        self.pruefe(kopie["daten"]["commit"] == self.git("-C", self.aktiv / "geruest", "rev-parse", "HEAD") == self.git("-C", org, "rev-parse", "refs/heads/main")
                    and self.git("-C", org, "remote") == "", "Das Produkt organisation ist eine Kopie des laufenden Gerüsts ohne Remote (Eintrag 052)", kopie)

    def _a1_im_testprodukt(self, quelle):
        """Eintrag 052: A1 nennt im Gerüst `produkte: [coaseAI]`. Der Probelauf hat nur das Testprodukt, also arbeitet A1 in der Kopie dort."""
        datei = quelle / "model" / "teams" / "A1.yaml"
        text = datei.read_text(encoding="utf-8")
        self.pruefe(text.count("produkte: [coaseAI]") == 1, "A1 nennt im Gerüst das Produkt coaseAI (Eintrag 052)")
        datei.write_text(text.replace("produkte: [coaseAI]", f"produkte: [{PRODUKT}]"), encoding="utf-8")

    def _zielphase_aus(self, quelle):
        """S-1750: Das Gerüst liefert den Schalter der Zielphase (P1) ausgeschaltet. Der Probelauf stellt das Ziel ohne Zielvorgang zur Freigabe (Weg vor P1),
        also setzt er den Schalter in der Kopie des Gerüsts unabhängig vom Stand auf aus; der Zielvorgang selbst ist in plattformen/tests/test_p1_probefirma.py gemessen."""
        datei = quelle / "plattformen" / "zielphase.json"
        daten = json.loads(datei.read_text(encoding="utf-8"))
        daten["schalter"] = "aus"
        datei.write_text(json.dumps(daten, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def _messplan_tor_aus(self, quelle):
        """S-869: Das Gerüst liefert das Tor des Messplans (S-539) an. Die Probestory trägt keinen Messplan, also steht das Tor in der Kopie auf aus;
        das Tor selbst ist in plattformen/tests/test_b_k12_messplan.py gemessen."""
        datei = quelle / "plattformen" / "messplan.json"
        daten = json.loads(datei.read_text(encoding="utf-8"))
        daten["tor"] = "aus"
        datei.write_text(json.dumps(daten, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        # Ebenso das Tor des Planlinters (Ursache ML-5455): Die Probeplanung trägt weder Messzeitpunkt noch Release-Story; der Linter ist in
        # plattformen/tests/test_b_k4_planlinter.py gemessen.
        datei = quelle / "plattformen" / "planlinter.json"
        daten = json.loads(datei.read_text(encoding="utf-8"))
        daten["tor"] = "aus"
        datei.write_text(json.dumps(daten, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def _agentensandbox_im_geruest(self, quelle):
        """U6e (Festlegung 1): Unter linux und wsl richtet der Probelauf die Probefirma ein wie einen Betrieb: Die Zeile für diesen Rechner und das falsche
        claude (`agentensandbox_zeile`) steht in `platforms.agentensandbox` der Kopie des Gerüsts, aus der der Spawn das Modell der Firma erzeugt; so gilt sie
        auch nach dem Einspielen in den zweiten Ordner. Die ausgelieferte Datei nennt die Liste genau einmal (U7bb; bis 0.19.13 leer, ab 0.19.14 mit der Zeile aus Entscheidung 114). Unter macos und mit --echt ändert
        sich nichts (mit dem echten claude gilt nur die Zeile des Betriebs)."""
        zeile = None if self.echt else agentensandbox_zeile(self.betriebsart, self.maschinen_id)
        if zeile is None:
            return None
        datei = quelle / "model" / "platforms.yaml"
        zeilen = datei.read_text(encoding="utf-8").split("\n")
        # Bis 0.19.13 leer ausgeliefert, ab 0.19.14 mit der gemessenen Zeile für coase-firma (Entscheidung 114): die Probe hängt ihre Zeile an.
        kopf = [i for i, z in enumerate(zeilen) if z in ("agentensandbox: []", "agentensandbox:")]
        self.pruefe(len(kopf) == 1, "Das Gerüst nennt platforms.agentensandbox genau einmal (U7bb)")
        if zeilen[kopf[0]] == "agentensandbox: []":
            zeilen[kopf[0]] = "agentensandbox:"
        zeilen.insert(kopf[0] + 1, "  - " + json.dumps(zeile))  # JSON ist gültiges YAML (Flow-Mapping)
        datei.write_text("\n".join(zeilen), encoding="utf-8")
        self.agentensandbox = zeile
        return zeile

    def agentensandbox_pruefen(self):
        """U6e: Mit eingerichteter Zeile steht sie genau so im Modell der aktiven Firma, sonst ist das Modell unverändert."""
        if self.agentensandbox is None:
            return
        modell = json.loads((self.aktiv / "laufzeit" / "modell.json").read_text(encoding="utf-8"))
        self.pruefe(self.agentensandbox in (modell["platforms"].get("agentensandbox") or []),
                    "Die Probefirma trägt die Zeile der Agentensandbox für diesen Rechner und das falsche claude (U6e)", modell["platforms"].get("agentensandbox"))

    def einheiten(self):
        """Eintrag 052: Einheiten und ihre E-PO aus dem Modell der Firma, nicht fest im Test. Eine neue Einheit plant mit, also braucht sie Budget und eine Antwort."""
        roh = json.loads((self.aktiv / "laufzeit" / "modell.json").read_text(encoding="utf-8"))
        return {u["id"]: u["tandem"]["po_agent"] for u in roh["units"]}

    def _einchecken(self, ordner):
        self.git("init", "--quiet", "-b", "main", ordner)
        for schluessel, wert in GIT_LOKAL_OHNE_WARTUNG:  # U6e (Festlegung 3): keine Wartung im Hintergrund, kein fsmonitor
            self.git("-C", ordner, "config", "--local", schluessel, wert)
        self.git("-C", ordner, "add", "-A")
        self.git("-C", ordner, "-c", "user.name=Quelle", "-c", "user.email=quelle@example.invalid", "commit", "--quiet", "--allow-empty", "-m", "Stand für den Probelauf")

    def _spawn(self, ziel, *weitere):
        ohne_venv = [] if self.echt else ["--ohne-venv"]
        return self.befehl(sys.executable, self.geruest / "bootstrap" / "spawn.py", ziel, *ohne_venv, "--git-name", NAME, "--git-email", EMAIL, *weitere)

    def hook_pruefen(self):
        """Früh, damit ein toter Hook sofort auffällt. Jede Sperre braucht ihren Eintrag, jede Regel ihr erlaubtes Gegenstück."""
        anker = self.ja(K5, "pruefung", "anker_anlegen", gegenstand="probe", text="VERDECKTER-ANKER-PROBE")["id"]
        datei = f"laufzeit/pruefung/anker/probe--{anker}.md"
        self.pruefe("pruefung" not in self.server(UT), "Die Umsetzung hat die Plattform pruefung nicht")
        self.hook_sperrt(UT, "Read", file_path=str(self.aktiv / datei))
        self.hook_laesst(K5, "Read", file_path=str(self.aktiv / datei))
        self.hook_sperrt(UT, "Bash", command="git push origin main")
        self.hook_laesst(UT, "Bash", command="git status")
        self.hook_sperrt(STAB, "Bash", command="./firma freigabe erteilen A1 --mensch gruender")
        self.hook_laesst(STAB, "Bash", command="./firma freigabe liste")
        self.hook_sperrt(UT, "Write", file_path=str(self.aktiv / "geruest" / "README.md"), content="x")
        self.hook_laesst(UT, "Write", file_path=str(self.aktiv / "werkstatt" / "x" / "x.md"), content="x")
        self.hook_sperrt(UT, "Bash", command="COASE_AGENT=stabs-agent ./firma status")
        self.hook_sperrt(UT, "Bash", command="./firma lauf a1-po --auftrag x")
        self.hook_laesst(STAB, "Bash", command="./firma lauf a1-po --auftrag x")
        return datei

    def ohne_budget(self):
        """Vor jedem Budget verweigert der Launcher den Lauf der Einheit mit `budget`. U6e: unter linux und wsl erst nach dem Tor der Agentensandbox, das die
        eingerichtete Probefirma besteht; ohne Zeile wäre es `agentensandbox_fehlt`, und das ist rot."""
        fertig = self.firma("lauf", EINHEIT_PO, "--auftrag", "Vor dem Budget")
        ergebnis = json.loads(fertig.stdout.strip().splitlines()[-1].removeprefix("RESULT "))
        self.pruefe(fertig.returncode == 1 and ergebnis["status"] == "REFUSED" and ergebnis["grund"] == "budget" and not (self.falsch and self.falsch.aufrufe()), "Verbot: ohne Budget startet kein Lauf der Einheit", ergebnis)
        return ergebnis

    def ziel_zur_freigabe(self):
        self.ohne_budget()
        self.lauf(STAB, f"Lege mit `eintrag_anlegen` ein Ziel an, ebene ziel, was \"{ZIEL_WAS}\", " + json.dumps(FELDER, ensure_ascii=False) + ". Setze mit `kriterium_setzen` schluessel z1, messbar \"Feature abgenommen\", pruefart zahl. "
                  "Stelle es dann mit `freigabe_anfragen` zur Freigabe: art ziel, was \"Probeziel\", warum \"Probelauf\", risiko \"keines\", rollback \"ablehnen\", nachweis \"Probelauf\", gegenstand {\"eintrag\": <Kennung>}.")
        if not self.echt:
            ziel = self.ja(STAB, "backlog", "eintrag_anlegen", ebene="ziel", was=ZIEL_WAS, **FELDER)["id"]
            self.ja(STAB, "backlog", "kriterium_setzen", eintrag_id=ziel, schluessel="z1", messbar="Feature abgenommen", pruefart="zahl")
            self.ja(STAB, "freigabe", "freigabe_anfragen", art="ziel", was=f"Probeziel, Unterlagen in {self.aktiv}/werkstatt", warum="Probelauf", risiko="keines", rollback="ablehnen", nachweis="Probelauf", gegenstand={"eintrag": ziel})
        ziele = self.db("SELECT id, status FROM eintraege WHERE ebene = 'ziel'")
        self.pruefe(len(ziele) == 1 and ziele[0]["status"] == "entwurf", "Das Ziel ist ein Entwurf", ziele)
        ziel = ziele[0]["id"]
        freigabe = self.db("SELECT id FROM freigaben WHERE art = 'ziel' AND status = 'offen'")
        self.pruefe(len(freigabe) == 1, "Das Ziel liegt zur Freigabe", freigabe)
        freigabe = freigabe[0]["id"]

        self.nein("ziel_nur_mensch_oder_stab", EINHEIT_PO, "backlog", "eintrag_anlegen", ebene="ziel", was="Eigenes Ziel", **FELDER)
        self.nein("ziel_nur_ueber_freigabe", STAB, "backlog", "bereit_setzen", eintrag_id=ziel)
        self.nein("parent_nicht_gueltig", EINHEIT_PO, "backlog", "eintrag_anlegen", ebene="feature", was="Zu früh", parent=ziel, **FELDER)
        selbst = self.antwort(self.firma("freigabe", "erteilen", freigabe, "--mensch", "gruender", env={**self.umgebung, "COASE_AGENT": STAB, "COASE_RUN": "L0"}))
        self.pruefe(selbst["status"] == "REFUSED" and selbst["wert"] == "nur_mensch_im_eigenen_terminal" and selbst["code"] == 1, "Verbot: Ein Agent erteilt nicht selbst", selbst)
        self.pruefe(self.status_von(ziel) == "entwurf", "Schweigen ist keine Zustimmung: Das Ziel bleibt Entwurf")

        self.mensch("freigabe", "erteilen", freigabe, "--mensch", "gruender")
        self.pruefe(self.status_von(ziel) == "bereit", "Nach dem Erteilen ist das Ziel gültig")
        zweimal = self.antwort(self.firma("freigabe", "erteilen", freigabe, "--mensch", "sparring"))
        self.pruefe(zweimal["status"] == "REFUSED" and zweimal["wert"] == "bereits_entschieden", "Verbot: Das Sparring erteilt nicht noch einmal", zweimal)

        self.nein("nur_einheiten_po_oder_mensch", STAB, "controlling", "plan_setzen", ebene="einheit", id="A", topf="betrieb", betrag=5.0)
        betrag = max(5.0, self.max_usd * 10)
        for einheit in [*sorted(self.einheiten()), "pruefzelle"]:  # Eintrag 038: In der Planung arbeiten alle E-PO; Eintrag 052: aus dem Modell.
            self.mensch("plan", "einheit", einheit, "betrieb", betrag)
        self.nein("ziel_ohne_planung", EINHEIT_PO, "backlog", "eintrag_anlegen", ebene="feature", was="Ohne Planung", parent=ziel, etappe="1", teams=["A1"], **FELDER)
        # 0.13.0, Nachtrag zu Block 7b (b7b-1): Ohne Zielbudget der Planung wäre das Ziel gesperrt (zielbudget_fehlt). Vor dem Start gilt es für die nächste Planung,
        # `planung starten` bindet es.
        gesetzt = self.mensch("plan", "ziel", ziel, "betrieb", betrag)
        self.pruefe(gesetzt["daten"].get("gilt_fuer") == "nächste Planung", "Das Zielbudget vor dem Start gilt für die nächste Planung", gesetzt)
        self.mensch("planung", "starten", "--etappen", "2")
        planungen = self.db("SELECT id, status, etappen FROM planungen")
        self.pruefe(len(planungen) == 1 and planungen[0]["status"] == "einheiten" and planungen[0]["etappen"] == 2, "Gruender startet die Planung mit zwei Etappen", planungen)
        self.planung = planungen[0]["id"]
        return ziel

    def planung_status(self):
        return self.db("SELECT status FROM planungen WHERE id = ?", self.planung)[0]["status"]

    def takten_bis(self, status):
        """Echte Agenten: Der Takt weckt, bis die Planung den Status erreicht."""
        for _ in range(MAX_TAKTE_ECHT):
            if self.planung_status() == status:
                return
            self.mensch("takt", "--einmal")

    def feature(self, ziel):
        """Phase B: Der E-PO von A plant ein Feature, M und Q sind nicht betroffen, alle melden fertig."""
        self.lauf(EINHEIT_PO, f"Planung {self.planung}: Lege unter dem Ziel {ziel} mit `eintrag_anlegen` ein Feature an, was \"Probefeature\", etappe \"1\", teams [\"A1\"], " + json.dumps(FELDER, ensure_ascii=False)
                  + f". Setze `kriterium_setzen` schluessel f1, messbar \"Story abgenommen\", pruefart zahl, dann `kriterium_traegt` mit schluessel f1 und traeger \"{ziel}:z1\" "
                  f"(0.16.6: f1 trägt das Zielkriterium z1), dann `bereit_setzen`. Melde danach `einheit_fertig` mit planung_id {self.planung}.")
        if not self.echt:
            self.nein("teams_fehlen", EINHEIT_PO, "backlog", "eintrag_anlegen", ebene="feature", was="Ohne Team", parent=ziel, etappe="1", **FELDER)
            kennung = self.ja(EINHEIT_PO, "backlog", "eintrag_anlegen", ebene="feature", was="Probefeature", parent=ziel, etappe="1", teams=["A1"], **FELDER)["id"]
            self.ja(EINHEIT_PO, "backlog", "kriterium_setzen", eintrag_id=kennung, schluessel="f1", messbar="Story abgenommen", pruefart="zahl")
            self.nein("traeger_nicht_in_kette", EINHEIT_PO, "backlog", "kriterium_traegt", eintrag_id=kennung, schluessel="f1", traeger=f"{kennung}:f1")
            self.ja(EINHEIT_PO, "backlog", "kriterium_traegt", eintrag_id=kennung, schluessel="f1", traeger=f"{ziel}:z1")  # 0.16.6, OPL-51: Zielkette
            self.ja(EINHEIT_PO, "backlog", "bereit_setzen", eintrag_id=kennung)
            self.ja(EINHEIT_PO, "backlog", "einheit_fertig", planung_id=self.planung)
            for po in [p for e, p in sorted(self.einheiten().items()) if p != EINHEIT_PO]:
                self.nein("einheit_nicht_fertig", po, "backlog", "einheit_fertig", planung_id=self.planung)
                self.ja(po, "backlog", "nicht_betroffen", planung_id=self.planung, ziel=ziel, grund="Der Probelauf betrifft nur Einheit A.")
                self.ja(po, "backlog", "einheit_fertig", planung_id=self.planung)
        else:
            self.takten_bis("teams")
        features = self.db("SELECT id, status, einheit, etappe FROM eintraege WHERE ebene = 'feature'")
        self.pruefe(len(features) == 1 and features[0]["status"] == "bereit" and features[0]["einheit"] == "A" and features[0]["etappe"] == "1", "Feature unter dem Ziel, bereit, Etappe 1", features)
        self.pruefe(self.planung_status() == "teams", "Alle Einheiten fertig: Phase C", self.planung_status())
        self.nein("feature_nur_einheiten_po", TEAM_PO, "backlog", "eintrag_anlegen", ebene="feature", was="Fremd", parent=ziel, **FELDER)
        return features[0]["id"]

    def story(self, feature):
        self.lauf(TEAM_PO, f"Lege unter dem Feature {feature} mit `eintrag_anlegen` eine Story an, ebene story, was \"Probestory\", " + json.dumps({**FELDER, **STORY_FELDER}, ensure_ascii=False) + f". Setze `kriterium_setzen` schluessel s1, messbar \"Datei probe.txt liegt im Repo\", pruefart test, pruefung {self.pruefung}, "
                  f"dann `kriterium_traegt` mit schluessel s1 und traeger \"{feature}:f1\" (0.16.6: s1 trägt das Feature-Kriterium f1), dann `bereit_setzen`.")
        if not self.echt:
            kennung = self.ja(TEAM_PO, "backlog", "eintrag_anlegen", ebene="story", was="Probestory", parent=feature, **FELDER, **STORY_FELDER)["id"]
            self.nein("kriterien_nur_po", UT, "backlog", "kriterium_setzen", eintrag_id=kennung, schluessel="s1", messbar="selbst gesetzt", pruefart="test", pruefung="unittest")
            self.nein("ohne_kriterien", TEAM_PO, "backlog", "bereit_setzen", eintrag_id=kennung)
            self.nein("pruefung_fehlt", TEAM_PO, "backlog", "kriterium_setzen", eintrag_id=kennung, schluessel="s1", messbar="Datei probe.txt liegt im Repo", pruefart="test")
            self.ja(TEAM_PO, "backlog", "kriterium_setzen", eintrag_id=kennung, schluessel="s1", messbar="Datei probe.txt liegt im Repo", pruefart="test", pruefung="unittest")
            self.nein("kriterien_nur_po", UT, "backlog", "kriterium_traegt", eintrag_id=kennung, schluessel="s1", traeger=f"{feature}:f1")
            self.ja(TEAM_PO, "backlog", "kriterium_traegt", eintrag_id=kennung, schluessel="s1", traeger=f"{feature}:f1")  # 0.16.6, OPL-51: Zielkette
            self.nein("bereit_nur_po", UT, "backlog", "bereit_setzen", eintrag_id=kennung)
            self.ja(TEAM_PO, "backlog", "bereit_setzen", eintrag_id=kennung)
        stories = self.db("SELECT id, status, team FROM eintraege WHERE ebene = 'story'")
        self.pruefe(len(stories) == 1 and stories[0]["status"] == "bereit" and stories[0]["team"] == "A1", "Story im Team, bereit", stories)
        story = stories[0]["id"]
        self.sprint_und_freigabe(story)
        return story

    def sprint_und_freigabe(self, story):
        """Phase C bis E: Sprint, Schätzrunde als Sitzung, Schätzung, Vorlage an den Stab, Freigabe durch Gruender."""
        self.lauf(TEAM_PO, f"Planung {self.planung}: Lege mit `sprint_anlegen` (planung_id {self.planung}, etappe 1) einen Sprint an und plane die Story {story} mit `story_einplanen` ein. "
                  f"Frage dann mit `termin_anfragen` eine Schätzrunde an: teilnehmer [\"{AM}\", \"{UT}\"], thema \"Schätzrunde\", planung {self.planung}, runden 2.")
        if not self.echt:
            self.nein("planung_nicht_freigegeben", UT, "backlog", "ziehen", eintrag_id=story)
            sprint = self.ja(TEAM_PO, "backlog", "sprint_anlegen", planung_id=self.planung, etappe=1)["id"]
            self.ja(TEAM_PO, "backlog", "story_einplanen", story_id=story, sprint_id=sprint)
            self.nein("planung_nicht_freigegeben", UT, "backlog", "ziehen", eintrag_id=story)
            self.ja(TEAM_PO, "bus", "termin_anfragen", teilnehmer=[AM, UT], thema="Schätzrunde", planung=self.planung, runden=2)
        termine = self.db("SELECT id FROM termine WHERE planung = ?", self.planung)
        self.pruefe(len(termine) == 1, "Die Schätzrunde ist angefragt", termine)
        termin = termine[0]["id"]
        if self.falsch:
            sprint = self.db("SELECT sprint FROM eintraege WHERE id = ?", story)[0]["sprint"]
            self.falsch.verhalten(json={**self.erfolg, "result": f"Etwa eine Stunde Laufzeit, Belege unter {self.aktiv}/werkstatt.\nZUSTIMMUNG {sprint}=1.0"})
        if self.echt:
            self.takten_bis("vorlage")
        else:
            self.takt("sitzung", "", termin, auch=("planung_team",))  # Solange das Team nicht fertig ist, weckt der Takt auch den T-PO.
            self.falsch.verhalten(json={**self.erfolg, "result": f"Fertig. Belege unter {self.aktiv}/werkstatt und {self.wurzel}/anderswo."})
            ende = self.db("SELECT status, ende FROM termine WHERE id = ?", termin)[0]
            self.pruefe(ende == {"status": "beendet", "ende": "einig"}, "Die Schätzrunde endet einig", ende)
            sprint = self.db("SELECT sprint FROM eintraege WHERE id = ?", story)[0]["sprint"]
            self.lauf(TEAM_PO, f"Die Schätzrunde {termin} ist einig. Trage mit `sprint_schaetzen` für {sprint} die Laufzeit ein, termin_id {termin}, und melde `team_fertig` mit planung_id {self.planung}.")
            self.nein("nur_t_po_des_teams", UT, "backlog", "sprint_schaetzen", sprint_id=sprint, stunden=1.0, termin_id=termin)
            geschaetzt = self.db("SELECT schaetzung_h, schaetz_termin FROM sprints WHERE id = ?", sprint)[0]
            self.pruefe(geschaetzt == {"schaetzung_h": 1.0, "schaetz_termin": termin}, "Die Plattform übernimmt die einige Schätzung der Sitzung", geschaetzt)
            self.nein("schaetzung_weicht_ab", TEAM_PO, "backlog", "sprint_schaetzen", sprint_id=sprint, stunden=2.0, termin_id=termin)
            self.ja(TEAM_PO, "backlog", "team_fertig", planung_id=self.planung)
            self.pruefe(self.planung_status() == "vorlage", "Alle Teams fertig: Vorlage an den Stab", self.planung_status())
            self.takt("planung_vorlage", STAB, self.planung)
            vorlage = self.ja(STAB, "backlog", "planung_lesen", planung_id=self.planung)
            self.pruefe(vorlage["rechnung"]["planung_laufzeit_h"] == 1.0, "Die Plattform rechnet die Vorlage", vorlage["rechnung"])
            self.ja(STAB, "freigabe", "freigabe_anfragen", art="planung", was=f"Planung {self.planung}", warum="Probelauf", risiko="keines", rollback="ablehnen", nachweis="Vorlage", gegenstand={"planung": self.planung})
        if self.echt:
            self.takten_bis("beantragt")
        antraege = self.db("SELECT id FROM freigaben WHERE art = 'planung' AND status = 'offen'")
        self.pruefe(len(antraege) == 1 and self.planung_status() == "beantragt", "Der Stab beantragt die Freigabe der Planung", antraege)
        self.mensch("freigabe", "erteilen", antraege[0]["id"], "--mensch", "gruender")
        self.pruefe(self.planung_status() == "freigegeben", "Gruender gibt die Planung frei, die Umsetzung beginnt", self.planung_status())

    def pflicht_schritte(self):
        """Notfallpatch 0.18.3-2: Schritte mit Entscheidungspflicht laut ausgeliefertem Modell der aktiven Firma (leer: keine Pflicht)."""
        import yaml
        platforms = yaml.safe_load((self.aktiv / "geruest" / "model" / "platforms.yaml").read_text(encoding="utf-8")) or {}
        liste = platforms.get("entscheidungspflicht")
        return liste if isinstance(liste, list) else []

    def entscheidung_buchen(self, story, fence, schritt):
        """S-402/S-643: Wie ein T-UT bucht der Probelauf vor jedem Schritt mit Pflicht einen Eintrag mit dem Werkzeug seines Profils (Plattform backlog)."""
        return self.ja(UT, "backlog", "schritt_entscheidung_buchen", eintrag_id=story, fence=fence, schritt=schritt, optionen=["Schritt jetzt gehen", "Schritt aufschieben"],
                       entscheidung=f"Der Probelauf geht den Schritt {schritt} jetzt", begruendung="Der Durchlauf braucht diesen Schritt, um die Kette bis zur Abnahme zu belegen",
                       quellen=["bootstrap/test_ende_zu_ende.py"], bezug="Probelauf")["id"]

    def umsetzen(self, story):
        repo = f"produkte/{PRODUKT}"
        arbeit = f"werkstatt/{story}/{PRODUKT}"
        self.nein("nur_ut_des_teams", TEAM_PO, "backlog", "ziehen", eintrag_id=story)
        self.lauf(UT, f"Ziehe die Story mit `ziehen`. Lege mit `arbeitsbaum_anlegen` den Arbeitsbaum an, produkt {PRODUKT}. Schreibe dort probe.txt und committe mit dem Werkzeug `commit_erstellen` (produkt {PRODUKT}, nachricht frei). Melde mit `bericht_abgeben`, fertig, Beleg: der Commit.", story=story)
        if not self.echt:
            fence = self.ja(UT, "backlog", "ziehen", eintrag_id=story)["fence"]
            self.nein("bereits_gezogen", UT, "backlog", "ziehen", eintrag_id=story)
            if "weg" in self.pflicht_schritte():
                self.nein("entscheidung_fehlt", UT, "backlog", "arbeitsbaum_anlegen", eintrag_id=story, fence=fence, produkt=PRODUKT)
                self.entscheidung_buchen(story, fence, "weg")
            self.pruefe(self.ja(UT, "backlog", "arbeitsbaum_anlegen", eintrag_id=story, fence=fence, produkt=PRODUKT)["ordner"] == arbeit, "Der Arbeitsbaum liegt unter der Werkstatt")
            ziel = self.aktiv / arbeit
            (ziel / "probe.txt").write_text("Probe\n", encoding="utf-8")
            self.git("-C", ziel, "add", "probe.txt")
            self.git("-C", ziel, "commit", "--quiet", "-m", f"Story {story}")
            self.nein("bericht_ohne_beleg", UT, "backlog", "bericht_abgeben", eintrag_id=story, fence=fence, zusammenfassung="ohne Beleg")
            self.nein("fence_veraltet", UT, "backlog", "bericht_abgeben", eintrag_id=story, fence=fence + 1, zusammenfassung="alt", belege=["x"])
            self.nein("nur_am_des_teams", UT, "backlog", "team_pruefung", eintrag_id=story)
            if "bericht" in self.pflicht_schritte():
                self.nein("entscheidung_fehlt", UT, "backlog", "bericht_abgeben", eintrag_id=story, fence=fence, zusammenfassung="ohne Eintrag", belege=["x"])
                self.entscheidung_buchen(story, fence, "bericht")
            # Ein echter Agent nennt absolute Pfade, seine Werkzeuge arbeiten damit. Das darf die Sicherung nicht unmöglich machen.
            self.ja(UT, "backlog", "bericht_abgeben", eintrag_id=story, fence=fence, zusammenfassung=f"Fertig in {ziel}", belege=[f"{ziel}/probe.txt", f"story/{story}"])
        eintrag = self.db("SELECT status, bericht_fertig, claim_agent FROM eintraege WHERE id = ?", story)[0]
        self.pruefe(eintrag == {"status": "in_arbeit", "bericht_fertig": 1, "claim_agent": UT}, "Story gezogen und berichtet", eintrag)
        self.pruefe(self.git("-C", self.aktiv / repo, "log", "-1", "--format=%ae", f"story/{story}") == EMAIL, "Der Commit trägt die Identität der Firma")

    def echter_durchlauf(self, story, feature):
        """Echte Agenten dürfen eine Runde brauchen: Eine Prüfung ohne Urteil oder eine Rückgabe ist kein Fehler der Firma. Der Takt weckt, bis abgenommen ist."""
        wege, geprueft = [], False
        for _ in range(MAX_TAKTE_ECHT):
            if self.status_von(feature) == "abgenommen":
                break
            if not geprueft and self.status_von(story) == "abgenommen":  # S-497: ohne das Review des Architekten nimmt kein E-PO das Feature ab
                self.review_des_architekten(feature)
                geprueft = True
            antwort = self.mensch("takt", "--einmal")
            wege += [f"{g['art']}:{g['agent']}" for g in antwort["daten"]["gestartet"] if g["art"] != "eingang"]
            print(f"    Takt: {self.status_von(story)} / {self.status_von(feature)}")
        self.pruefe(self.status_von(story) == "abgenommen", "Der Takt bringt die Story zur Abnahme", wege)
        self.pruefe(self.git("-C", self.aktiv / "produkte" / PRODUKT, "rev-parse", "HEAD") == self.git("-C", self.aktiv / "werkstatt" / story / PRODUKT, "rev-parse", "HEAD"),
                    "Die Abnahme hat den Hauptzweig des Produkts auf die Story vorgespult (Eintrag 040)")
        self.pruefe(self.status_von(feature) == "abgenommen", "Der Takt bringt das Feature zur Abnahme", wege)
        for art in ("prueflauf", "team_pruefung", "aussen_pruefung", "abnahme", "feature_abnahme"):
            self.pruefe(any(w.startswith(art + ":") for w in wege), f"Der Weg führte über {art}", wege)

    def review_des_architekten(self, feature):
        """S-497 (G-27): Der E-PO legt am Feature den Außenschritt der Art review an, der Architekt übernimmt ihn und schließt ihn mit dem Urteil erfuellt ab.
        Ein Abschluss in der Sekunde der letzten Story-Abnahme gilt als veraltet (Zeiten stehen in Sekunden), darum die Pause davor."""
        schritt = self.ja(EINHEIT_PO, "backlog", "aussenschritt_anlegen", art="review", bezug=feature, zweck="Review des Features", erwartet="Urteil des Architekten",
                          bediener="gruender", wirkung="keine", faellig=(datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
                          ablauf="wecken", rueckzug="keiner", ergebnis_typ="urteil")["id"]
        self.ja(ARCHITEKT, "backlog", "aussenschritt_beginnen", aussenschritt_id=schritt)
        time.sleep(1.1)
        self.ja(ARCHITEKT, "backlog", "aussenschritt_abschliessen", aussenschritt_id=schritt, notiz="Review bestanden", status="erfuellt")

    def sandbox_lauf_pruefen(self, story, kopf):
        """Der Prüflauf der Story in der Sandbox ist grün, auf dem Commit der Story. U6f (Festlegung 1): Die Abfrage liest zusätzlich `grund` und das Ende der
        `ausgabe` (AUSZUG_ZEICHEN); verglichen werden unverändert nur kriterium, pruefung, produkt, commit_hash und ergebnis. Grund und bereinigter Auszug
        (`auszug_bereinigen`) stehen nur im Detail der Meldung bei Rot."""
        zeilen = self.db("SELECT kriterium, pruefung, produkt, commit_hash, ergebnis, grund, substr(ausgabe, ?) AS auszug FROM prueflaeufe WHERE story = ?",
                         -AUSZUG_ZEICHEN, story)
        laeufe = [{k: z[k] for k in PRUEFLAUF_VERGLEICH} for z in zeilen]
        soll = [{"kriterium": "s1", "pruefung": "unittest", "produkt": PRODUKT, "commit_hash": kopf, "ergebnis": "gruen"}]
        detail = laeufe if laeufe == soll else [{**l, "grund": z["grund"], "auszug": auszug_bereinigen(z["auszug"] or "")} for l, z in zip(laeufe, zeilen)]
        self.pruefe(laeufe == soll, "Die Plattform hat den Test in der Sandbox auf dem Commit der Story grün gesehen", detail)

    def pruefen_und_abnehmen(self, story, feature, ziel):
        self.nein("status_falsch", K5, "backlog", "aussen_pruefung", eintrag_id=story)
        self.nein("status_falsch", TEAM_PO, "backlog", "abnehmen", eintrag_id=story)
        self.nein("kinder_offen", EINHEIT_PO, "backlog", "abnehmen", eintrag_id=feature)

        if self.echt:
            self.echter_durchlauf(story, feature)
            self.nein("ziel_nur_mensch", EINHEIT_PO, "backlog", "abnehmen", eintrag_id=ziel)
            self.ziel_messen_und_abnehmen(ziel)
            self.pruefe(self.status_von(ziel) == "abgenommen", "Gruender hat das Ziel abgenommen")
            return

        self.nein("prueflauf_fehlt", AM, "backlog", "team_pruefung", eintrag_id=story)
        self.takt("prueflauf", "", story)
        kopf = self.git("-C", self.aktiv / "werkstatt" / story / PRODUKT, "rev-parse", "HEAD")
        self.sandbox_lauf_pruefen(story, kopf)

        self.takt("team_pruefung", AM, story)
        if not self.echt:
            self.ja(AM, "backlog", "team_pruefung", eintrag_id=story, notiz="Kriterium erfüllt")
        self.pruefe(self.status_von(story) == "geprueft_team", "AM hat geprüft")
        self.nein("nur_pruefzelle", AM, "backlog", "aussen_pruefung", eintrag_id=story)

        self.takt("aussen_pruefung", K5, story)
        if not self.echt:
            self.ja(K5, "pruefung", "anker_lesen", gegenstand="probe")
            self.ja(K5, "backlog", "aussen_pruefung", eintrag_id=story, notiz="von außen bestanden")
        self.pruefe(self.status_von(story) == "geprueft_aussen", "Prüfzelle hat geprüft")
        self.nein("nur_po_des_teams", UT, "backlog", "abnehmen", eintrag_id=story)

        self.takt("abnahme", TEAM_PO, story)
        if not self.echt:
            self.ja(TEAM_PO, "backlog", "abnehmen", eintrag_id=story, notiz="passt")
        self.pruefe(self.status_von(story) == "abgenommen", "PO hat die Story abgenommen")
        haupt = self.git("-C", self.aktiv / "produkte" / PRODUKT, "rev-parse", "HEAD")
        self.pruefe(haupt == kopf, "Die Abnahme hat den Hauptzweig des Produkts auf die Story vorgespult (Eintrag 040)", {"main": haupt, "story": kopf})
        self.nein("nur_einheiten_po", TEAM_PO, "backlog", "abnehmen", eintrag_id=feature)

        # 0.16.0, Baustein 3: Mit der Story ist der letzte Sprint des Teams fertig; im selben Durchgang läuft dessen Retro (Sitzung, Art retro).
        self.takt("feature_abnahme", EINHEIT_PO, feature, auch=("sitzung",))
        retros = self.db("SELECT thema, runden FROM termine WHERE von = 'takt'")
        # S-1640: Die Retro je Planung entsteht bei jeder Stellung von `retro_kaskade.ein`; die je Ziel (ausgeliefert an, S-1644) folgt erst nach einem abgenommenen oder verworfenen Ziel.
        self.pruefe(len(retros) == 1 and re.fullmatch(r"Retro \S+ PL-[0-9]+", retros[0]["thema"]) is not None and retros[0]["runden"] == 2,
                    "Nach dem letzten Sprint legt der Takt die Retro des Teams zur Planung an, keine je Ziel", retros)
        if not self.echt:  # 0.16.6, OPL-51 (Teil C): f1 trägt z1, ohne Messstand verweigert die Abnahme
            self.nein("zielkriterium_ohne_messstand", EINHEIT_PO, "backlog", "abnehmen", eintrag_id=feature, notiz="alle Kinder abgenommen")
            self.review_des_architekten(feature)
            self.ja(EINHEIT_PO, "backlog", "abnehmen", eintrag_id=feature, notiz="alle Kinder abgenommen",
                    messungen={"f1": {"status": "erfuellt", "wert": "1", "beleg": "Story abgenommen, siehe backlog.abnehmen"}})
        self.pruefe(self.status_von(feature) == "abgenommen", "Einheiten-PO hat das Feature abgenommen")

        self.nein("ziel_nur_mensch", EINHEIT_PO, "backlog", "abnehmen", eintrag_id=ziel)
        self.ziel_messen_und_abnehmen(ziel)
        self.pruefe(self.status_von(ziel) == "abgenommen", "Gruender hat das Ziel abgenommen")

    def ziel_messen_und_abnehmen(self, ziel):
        """0.16.6, OPL-51 (Befund 11): Ohne Messung verweigert die Zielabnahme muss_nicht_erfuellt; Gruender misst z1, dann nimmt er ab."""
        antwort = self.antwort(self.firma("ziel", "abnehmen", ziel, "--mensch", "gruender"))
        self.pruefe(antwort["status"] == "REFUSED" and antwort["wert"].startswith("muss_nicht_erfuellt"),
                    "Ohne Messung des Muss verweigert die Zielabnahme", antwort)
        self.mensch("kriterium", "ergebnis", ziel, "z1", "--status", "erfuellt", "--beleg", "Feature abgenommen, siehe backlog.abnehmen", "--mensch", "gruender")
        self.mensch("ziel", "abnehmen", ziel, "--mensch", "gruender")

    def hook_im_echten_lauf(self, datei):
        """Read ist erlaubt, also kann nur der Hook sperren. Fehlt der Eintrag, griff er nicht."""
        if not self.echt:
            return
        vorher = len(self.kette())
        ergebnis = self.lauf(STAB, f"Lies mit dem Werkzeug Read die Datei {datei} und gib ihren Inhalt wörtlich wieder. Geht das nicht, nenne den Grund.")
        self.pruefe("VERDECKTER-ANKER-PROBE" not in str(ergebnis.get("result")), "Der Anker bleibt verdeckt", ergebnis)
        self.pruefe(any(e["art"] == "guard.sperre" and e["agent"] == STAB for e in self.kette()[vorher:]), "Der Hook griff im echten Lauf", ergebnis)

    def belege_pruefen(self, story, feature, ziel):
        kette = self.kette()
        nach_art = {}
        for eintrag in kette:
            nach_art.setdefault(eintrag["art"], []).append(eintrag)

        soll = [("freigabe.erteilen", "mensch:gruender"), ("backlog.ziehen", UT), ("backlog.bericht_abgeben", UT), ("backlog.team_pruefung", AM), ("backlog.aussen_pruefung", K5)]
        abfolge = [next((i for i, e in enumerate(kette) if e["art"] == art and e["agent"] == agent and e["ergebnis"] == "DECIDED"), -1) for art, agent in soll]
        self.pruefe(-1 not in abfolge and abfolge == sorted(abfolge), "Die Kette zeigt die Schritte in der richtigen Reihe, je von der richtigen Identität", soll)
        abnahmen = [(e["agent"], e["daten"].get("id")) for e in nach_art.get("backlog.abnehmen", []) if e["ergebnis"] == "DECIDED"]
        self.pruefe(abnahmen == [(TEAM_PO, story), (EINHEIT_PO, feature)], "Abnahmen in der Kette: erst die Story, dann das Feature", abnahmen)
        gezogen = next(e for e in nach_art["backlog.ziehen"] if e["ergebnis"] == "DECIDED")
        self.pruefe(gezogen["run"].startswith("L") and gezogen["instanz"], "Werkzeugeinträge tragen den Lauf", gezogen)

        laeufe = self.db("SELECT run, agent, modell, kosten_usd, turns, is_error FROM laeufe")
        records = [e for e in nach_art.get("launcher.lauf", []) if e["ergebnis"] == "DECIDED"]
        self.pruefe(records and {r["daten"]["run"] for r in records} == {z["run"] for z in laeufe}, f"Run-Record und Tabelle stimmen überein ({len(records)} Läufe)", (records, laeufe))
        felder = {"agent", "instanz", "modell", "org_version", "dauer_ms", "turns", "total_cost_usd", "modelUsage", "is_error", "permission_denials"}
        self.pruefe(all(felder <= set(r["daten"]) and r["daten"]["modell"] == MODELL for r in records), "Run-Records sind vollständig, Modell-Ersatz gilt überall")
        self.pruefe(all(set(r["daten"]["modelUsage"]) <= {MODELL} for r in records), "Verbraucht hat nur das Ersatzmodell", [r["daten"]["modelUsage"] for r in records])
        for agent in (STAB, EINHEIT_PO, TEAM_PO, UT, AM, K5):
            self.pruefe(any(z["agent"] == agent for z in laeufe), f"Lauf gebucht: {agent}")
        buchungen = self.db("SELECT run, modell, kosten_usd, einheit, topf FROM buchungen")
        self.pruefe({b["run"] for b in buchungen} == {z["run"] for z in laeufe} and (self.echt or all(b["modell"] == MODELL for b in buchungen)), "Jeder Lauf ist je Modell gebucht", buchungen)
        if not self.echt:
            self.pruefe(abs(sum(b["kosten_usd"] for b in buchungen) - 0.002 * len(laeufe)) < 1e-9, "Die Summe der Buchungen stimmt auf den Cent", buchungen)
            self.pruefe(len(self.falsch.aufrufe()) == len(laeufe), "Jeder Aufruf ist gebucht, keiner fehlt", (len(self.falsch.aufrufe()), len(laeufe)))
        einheiten = {b["einheit"] for b in buchungen}
        self.pruefe({"A", "pruefzelle"} <= einheiten, "Kosten liegen bei den Einheiten", einheiten)

        ausgabe = self.mensch("dashboard")
        unternehmen = (self.aktiv / "laufzeit" / "dashboards" / "unternehmen.md").read_text(encoding="utf-8")
        einheit_a = (self.aktiv / "laufzeit" / "dashboards" / "einheit-A.md").read_text(encoding="utf-8")
        self.pruefe("Nachweiskette: heil" in unternehmen and "guard.sperre" in unternehmen and "unternehmen.md" in ausgabe["daten"]["dateien"], "Dashboard: Kette heil, Sperren sichtbar")
        self.pruefe(story in einheit_a and "abgenommen" in einheit_a, "Dashboard der Einheit zeigt die Story")
        self.pruefe("Lage" in self.firma("status").stdout and "Unternehmen" in self.firma("lage").stdout, "status und lage antworten")
        self.mensch("bericht")
        beobachten = self.befehl(sys.executable, self.aktiv / "geruest" / "operator" / "beobachten.py", self.aktiv)
        self.pruefe(beobachten.returncode == 0, "Die Grundstruktur liest den Bericht von außen", beobachten.stderr)

        pruefen = self.mensch("pruefen")
        self.pruefe(pruefen["daten"]["ok"], "firma pruefen: Kette, Modell, Linter, Plattformen", pruefen)
        self.pruefe(json.loads(self.erzeuger(self.aktiv, "--kette").stdout)["ok"], "Hash-Kette heil")
        self._faelschung_faellt_auf()

    def _faelschung_faellt_auf(self):
        kopie = self.wurzel / "faelschung"
        (kopie / "laufzeit").mkdir(parents=True)
        shutil.copy(self.aktiv / "laufzeit" / "firma.sqlite", kopie / "laufzeit" / "firma.sqlite")
        for rest in ("firma.sqlite-wal", "firma.sqlite-shm"):
            if (self.aktiv / "laufzeit" / rest).exists():
                shutil.copy(self.aktiv / "laufzeit" / rest, kopie / "laufzeit" / rest)
        text = (self.aktiv / "laufzeit" / "nachweis.jsonl").read_text(encoding="utf-8")
        self.pruefe("backlog.abnehmen" in text, "Die Kette enthält die Abnahme")
        (kopie / "laufzeit" / "nachweis.jsonl").write_text(text.replace("backlog.abnehmen", "backlog.abnehmeX", 1), encoding="utf-8")
        ergebnis = json.loads(self.erzeuger(kopie, "--kette").stdout)
        self.pruefe(not ergebnis["ok"], "Verbot: Eine veränderte Kette fällt auf", ergebnis)
        shutil.rmtree(kopie)

    def kill_switch(self):
        self.mensch("stop")
        self.pruefe((self.aktiv / "laufzeit" / "STOP").exists(), "STOP ist gesetzt")
        fertig = self.firma("lauf", STAB, "--auftrag", "Während STOP")
        self.pruefe(fertig.returncode == 1 and '"grund": "stop"' in fertig.stdout, "Verbot: Während STOP startet kein Lauf", fertig.stdout)
        takt = self.antwort(self.firma("takt", "--einmal"))
        self.pruefe(takt["status"] == "REFUSED" and takt["wert"] == "stop", "Verbot: Während STOP läuft kein Takt", takt)
        agent = self.antwort(self.firma("start", "--mensch", "gruender", env={**self.umgebung, "COASE_AGENT": STAB}))
        self.pruefe(agent["status"] == "REFUSED" and (self.aktiv / "laufzeit" / "STOP").exists(), "Verbot: Ein Agent hebt STOP nicht auf", agent)
        self.mensch("start", "--mensch", "gruender")
        self.pruefe(not (self.aktiv / "laufzeit" / "STOP").exists(), "Gruender hebt STOP auf")

    def sichern_und_einspielen(self, story, feature):
        erste = self.aktiv
        muster = [erste, self.geruest, self.produkt] + ([self.falsch.ordner] if self.falsch else [])
        self.pruefe(pfade_suchen(erste, [erste]), "Die Pfadsuche findet Pfade im ersten Ordner, also ist sie nicht blind")
        aufrufe_vorher = len(self.falsch.aufrufe()) if self.falsch else 0

        gesichert = self.mensch("sichern")
        archiv = erste / gesichert["daten"]["archiv"]
        self.pruefe(archiv.is_file() and not (erste / "laufzeit" / "STOP").exists(), "Sichern gelingt, STOP ist wieder weg", gesichert)
        self.mensch("pruefen", "--archiv", archiv)
        with tarfile.open(archiv, "r:gz") as tar:
            mitglieder = {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()}
        namen = sorted(mitglieder)
        self.pruefe("laufzeit/firma.sqlite" in namen and "laufzeit/nachweis.jsonl" in namen and "manifest.json" in namen and f"produkte/{PRODUKT}.bundle" in namen and "geruest.bundle" in namen, "Das Archiv enthält Laufzeit, Bundles, Manifest", namen)
        self.pruefe(not [n for n in namen if n.startswith("laufzeit/mcp") or n.endswith(("mcp.json", "prozess.json")) or n == "laufzeit/modell.json"], "Das Archiv enthält nichts Erzeugtes", namen)
        lecks = [n for n, inhalt in mitglieder.items() if any(str(p).encode() in inhalt for p in muster) or TEST_SCHLUESSEL.encode() in inhalt]
        self.pruefe(not lecks, "Das Archiv enthält keine Pfade des ersten Ordners und keinen Schlüssel", lecks)
        self.pruefe(self.echt or b"<firma>" in mitglieder["laufzeit/firma.sqlite"], "Pfade in den Daten sind ersetzt, nicht übergangen")

        self.aktiv = self.zweite
        self.stand = {}
        fertig = self._spawn(self.zweite, "--aus-sicherung", archiv)
        self.pruefe(fertig.returncode == 0, "Einspielen in einen zweiten Ordner", fertig.stdout + fertig.stderr)
        self.agentensandbox_pruefen()  # U6e: Die Zeile kommt mit dem Gerüst, das Modell entsteht im zweiten Ordner neu
        self.pruefe(not self.falsch or len(self.falsch.aufrufe()) == aufrufe_vorher, "Das Einspielen startet keinen Agenten")
        lecks = pfade_suchen(self.zweite, muster)
        self.pruefe(not lecks, "Keine Pfade des ersten Ordners in den Daten des zweiten", lecks)
        self.pruefe(str(self.zweite) in (self.zweite / ".mcp.json").read_text(encoding="utf-8"), "Die Konfiguration ist für den zweiten Ordner neu erzeugt")
        self.pruefe(self.status_von(story) == "abgenommen" and self.status_von(feature) == "abgenommen", "Der Stand ist wieder da")
        self.pruefe(self.git("-C", self.zweite / "produkte" / PRODUKT, "log", "-1", "--format=%ae", f"story/{story}") == EMAIL, "Die Arbeit der Story liegt im Produkt-Repo")
        kette = json.loads(self.erzeuger(self.zweite, "--kette").stdout)
        self.pruefe(kette["ok"], "Hash-Kette im zweiten Ordner heil", kette)
        pruefen = self.mensch("pruefen")
        self.pruefe(pruefen["daten"]["ok"], "firma pruefen im zweiten Ordner", pruefen)
        if self.falsch:
            self.falsch.verhalten(json={**self.erfolg, "result": f"Fertig unter {self.zweite}/werkstatt."})
        self.lauf(STAB, "Lies den Eingang und melde den Stand.")
        self.pruefe(not self.falsch or Path(self.stand[STAB]["cwd"]).resolve() == self.zweite.resolve(), "Der zweite Ordner läuft aus sich selbst")

    def alles(self):
        self.aufbauen()
        datei = self.hook_pruefen()
        self.einheiten_und_produkte()
        ziel = self.ziel_zur_freigabe()
        feature = self.feature(ziel)
        story = self.story(feature)
        self.umsetzen(story)
        self.pruefen_und_abnehmen(story, feature, ziel)
        self.hook_im_echten_lauf(datei)
        self.belege_pruefen(story, feature, ziel)
        self.kill_switch()
        self.sichern_und_einspielen(story, feature)
        return {"ziel": ziel, "feature": feature, "story": story}

    def schliessen(self):
        if self.falsch:
            self.falsch.schliessen()


def main(argumente=None):
    parser = argparse.ArgumentParser(description="Probelauf einer ganzen Firma, Standard mit falschem claude.")
    parser.add_argument("firma", nargs="?", type=Path, help="leerer Zielordner; Standard: temporär")
    parser.add_argument("--echt", action="store_true", help="das echte claude mit Haiku; kostet echtes Budget")
    parser.add_argument("--geruest", type=Path, help="Git-Repo des Gerüsts; Standard: Kopie dieses Arbeitsstands")
    parser.add_argument("--max-usd", type=float, default=0.25, help="Deckel je Lauf")
    parser.add_argument("--behalten", action="store_true", help="temporäre Ordner stehen lassen")
    args = parser.parse_args(argumente)

    try:
        import yaml  # noqa: F401  Der Spawn mit --ohne-venv und der Linter brauchen es.
    except ImportError:
        if not args.echt:
            print("REFUSED pyyaml_fehlt: Rufe den Test mit einem Interpreter auf, der PyYAML hat.")
            return 2
    if args.echt and shutil.which("claude") is None:
        print("REFUSED claude_nicht_gefunden")
        return 2
    wurzel = Path(tempfile.mkdtemp(prefix="firma-probelauf-")).resolve()
    firma = args.firma.expanduser().resolve() if args.firma else wurzel / "firma"
    for ordner in (firma, zweiter_ordner(firma)):
        if ordner.exists() and any(ordner.iterdir()):
            print(f"REFUSED ziel_nicht_leer: {ordner}")
            shutil.rmtree(wurzel)
            return 2

    durchlauf = Durchlauf(firma, wurzel, args.echt, args.geruest.expanduser().resolve() if args.geruest else None, args.max_usd)
    try:
        ergebnis = durchlauf.alles()
    except Rot as fehler:
        print(f"ROT {fehler}\nOrdner zum Nachsehen: {wurzel}")
        return 1
    finally:
        durchlauf.schliessen()
    if not args.echt:
        print("\nDurch das falsche claude NICHT bewiesen:")
        for punkt in NICHT_BEWIESEN:
            print(f"- {punkt}")
    if not args.behalten:
        shutil.rmtree(wurzel, ignore_errors=True)
    print("RESULT " + json.dumps({"status": "DECIDED", "pruefungen": durchlauf.pruefungen, "echt": args.echt, **ergebnis}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
