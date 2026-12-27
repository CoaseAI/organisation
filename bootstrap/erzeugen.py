#!/usr/bin/env python3
"""Erzeugt aus geruest/model alles, was die Firma zum Laufen braucht. Wird bei Spawn, Update und Restore neu geschrieben.

Aufruf: <python> <firma>/geruest/bootstrap/erzeugen.py <firma> [--python P] [--anlass neu|sicherung|update] [--pruefen] [--kette]
PyYAML braucht nur das Kompilieren. Erzeugte Dateien enthalten nur Pfade der aktuellen Maschine.
"""
import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "plattformen"))

import kern
import modell_abschnitte
import plattformschalter
import profile

ORDNER = (
    "werkstatt", "sicherung", "produkte", "postfach/an-grundstruktur", "postfach/von-grundstruktur",
    "laufzeit/laeufe", "laufzeit/sitzungen", "laufzeit/dashboards", "laufzeit/overlay", "laufzeit/mcp",
    ".claude/agents", ".claude/commands",
)
KOMMANDOS = ("initialisierung", "unternehmensziel", "lage", "montagsvorlage", "impuls")
MAX_ZEILEN_AGENT = 60
# U7a (Umzug WSL): Lesesperre der Agentensandbox
LESESPERRE_CLAUDE = "~/.claude"  # Anmeldung und Verläufe von Claude Code, auf jeder Plattform (Frage 9)
LESESPERRE_WSL = ("/mnt", "/mnt/wsl", "/mnt/wslg", "/usr/lib/wsl")  # Spiegel von `prueflauf.WSL_ORDNER` (prueflauf.py), ohne Import von prueflauf


# --- Modell ---------------------------------------------------------------

def kompilieren(geruest):
    """Der Vertrag aus plattformen/SCHNITTSTELLEN.md: neun Teile, nur *.yaml. 0.16.0, Baustein 1: `verantwortung` ist die Liste `eintraege` aus
    model/verantwortung.yaml, damit `./firma verantwortung` ohne PyYAML liest; ein Gerüst ohne die Datei ergibt eine leere Liste."""
    try:
        import yaml
    except ImportError:
        raise kern.Verweigert("pyyaml_fehlt") from None
    modell = Path(geruest) / "model"
    if not modell.is_dir():
        raise kern.Verweigert("kein_model_ordner")

    def lade(pfad):
        return yaml.safe_load(Path(pfad).read_text(encoding="utf-8"))

    def alle(name):
        return [lade(p) for p in sorted((modell / name).glob("*.yaml"))]

    try:
        platforms = modell_abschnitte.laden(modell)  # S-780: platforms.yaml und model/abschnitte, ohne Standardwert
    except modell_abschnitte.ModellFehler as fehler:
        raise kern.Verweigert(fehler.grund, **fehler.daten) from None
    roh = {
        "organisation": lade(modell / "organisation.yaml"),
        "codes": lade(modell / "codes.yaml")["codes"],
        "agents": alle("agents"),
        "blueprints": alle("blueprints"),
        "teams": alle("teams"),
        "units": alle("units"),
        "platforms": plattformschalter.mischen(platforms, Path(geruest) / "plattformen"),
        "policies": {name: lade(modell / "policies" / f"{name}.yaml") for name in ("unvereinbarkeiten", "unumstoesslich")},
        "verantwortung": (lade(modell / "verantwortung.yaml") or {}).get("eintraege") or [] if (modell / "verantwortung.yaml").exists() else [],
    }
    return json.loads(json.dumps(roh, ensure_ascii=False, default=str))


def rahmen_vorschlag(geruest):
    import yaml
    daten = yaml.safe_load((Path(geruest) / "model" / "rahmen-stabs-agent.yaml").read_text(encoding="utf-8"))
    daten["status"] = "vorschlag"
    return daten


def aktive_agenten(m):
    return {k: {**d, "id": k} for k, d in m["agents"].items() if d.get("status") != "archiviert"}


def _agent_pruefen(a, m):
    if profile.name_reserviert(a["id"]):
        raise kern.Verweigert("id_reserviert", agent=a["id"])
    if not kern.KENNUNG_FORM.fullmatch(str(a["id"])):  # 0.14.0: Eine Kennung in anderer Form erkennte der Kern nie als Agenten, jeder Lauf endete mit identitaet_fehlt
        raise kern.Verweigert("id_ungueltig", agent=a["id"])
    name = kern.profil_von(a, m)
    if name not in profile.PROFILE:
        raise kern.Verweigert("profil_unbekannt", agent=a["id"], profil=name)
    if kern.modell_von(a, m) not in m["platforms"].get("modelle_gepinnt", []):
        raise kern.Verweigert("modell_nicht_gepinnt", agent=a["id"])


# --- Konfiguration --------------------------------------------------------

def _shell_wort(text):
    return subprocess.list2cmdline([str(text)]) if os.name == "nt" else shlex.quote(str(text))


def hook_befehl(python, firma):
    """`|| exit 2`: Stürzt der Guard ab, wäre sein Exit-Code nicht blockierend. So bleibt der Hook fail closed."""
    guard = Path(firma) / "geruest" / "plattformen" / "guard.py"
    return f"{_shell_wort(python)} {_shell_wort(guard)} || exit 2"


def subagent_hook_befehl(python, firma):
    return f"{_shell_wort(python)} {_shell_wort(Path(firma) / 'geruest' / 'plattformen' / 'subagent_start.py')}"


def ereignis_hook_befehl(python, firma, ereignis):
    """0.14.0, K3: SubagentStop und PostToolUse halten nur fest und sperren nie, deshalb ohne `|| exit 2`."""
    return f"{_shell_wort(python)} {_shell_wort(Path(firma) / 'geruest' / 'plattformen' / 'hook_ereignis.py')} {ereignis}"


def statuszeile_befehl(python, firma):
    return f"{_shell_wort(python)} {_shell_wort(Path(firma) / 'geruest' / 'plattformen' / 'statuszeile.py')}"


def einstellungen(python, firma, netz=()):
    """Kein COASE_AGENT unter `env`: Das überschriebe die Identität, die der Launcher und `./firma architekt` setzen. `netz`: die Hosts der Netz-Positivliste;
    die Funktion liest selbst keine Konfiguration und braucht kein COASE_HOME, `erzeugen` reicht die Liste durch."""
    return {
        "agent": "stabs-agent",
        "env": {"COASE_HOME": str(firma), **profile.AUTOUPDATE_AUS},  # U7bb: Auto-Update aus, auf jeder Plattform
        "enabledMcpjsonServers": list(profile.PLATTFORMEN),
        "permissions": {
            # Interaktiv fragt die Session bei allem, was hier nicht erlaubt ist, zum Beispiel `./firma lauf`. Der Standard von Claude Code wäre der Auto-Modus. Läufe setzen `dontAsk` selbst.
            "defaultMode": "default",
            # Die Regeln gelten auch für jeden Lauf. Darum hier nur Lesendes, der Rest kommt je Profil vom Launcher.
            "allow": ["Read", "Grep", "Glob"] + profile._FIRMA_LESEN + [f"mcp__{p}" for p in profile.PLATTFORMEN],
            # `git push` steht nicht hier: Ihn sperrt seit S-690 der Guard jedem Agenten, auch dem Architekten interaktiv, im Lauf zusätzlich `--disallowedTools`.
            # VZ-1b: erteilen und ablehnen fehlen hier (`profile.EINSTELLUNGEN_VERBOTEN`), die Stab-Sitzung des Gründers führt sie aus; der Guard sperrt sie sonst.
            # U17f: ebenso SendMessage und ListAgents; der Guard lässt sie nur in der Stab-Sitzung hinter dem Schalter `stab_nachrichten` durch, im Lauf
            # sperren sie zusätzlich `--disallowedTools` (`profile.VERBOTEN`).
            # U17m (k2, Befund 1 auf Main 14.12.): ohne das feste `Bash(./firma freigabe)`. Der Stab hielt damit erteilen und ablehnen für gesperrt.
            # Außerhalb der Stab-Sitzung sperrt der Guard jede Freigabe und den Dialog ohne Aktion (`freigabe_nur_mensch`, `Pruefung._firma`), im Lauf
            # auch `--disallowedTools`; in der Sitzung verlangt die Plattform `--klausel`, und den Dialog verweigert sie dort (`cli:_freigabe_dialog`).
            "deny": [v for v in profile.EINSTELLUNGEN_VERBOTEN if v != "Bash(git push:*)"],
        },
        "sandbox": sandbox(netz),
        # Eintrag 040: Die Statuszeile bekommt die Kosten der Sitzung; `launcher.interaktiv` bucht sie danach. Läufe mit -p haben keine Statuszeile.
        "statusLine": {"type": "command", "command": statuszeile_befehl(python, firma)},
        "hooks": {
            "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": hook_befehl(python, firma)}]}],
            # Ein Subagent erbt die Rechte, aber nicht den Text der Agentendatei. Hier bekommt er die Regeln, unabhängig vom Typ.
            "SubagentStart": [{"matcher": "*", "hooks": [{"type": "command", "command": subagent_hook_befehl(python, firma)}]}],
            # 0.14.0, K3 (Proben P1 bis P3 an Claude Code 2.1.323): Das Ende des Subagenten kommt mit `teil` in die Kette, das Ergebnis jedes Werkzeugaufrufs
            # als Detailsatz nach `laufzeit/detail/`. Eine bestehende Firma bekommt beide mit `./firma update` (`sicherung.update` erzeugt diese Datei neu).
            "SubagentStop": [{"matcher": "*", "hooks": [{"type": "command", "command": ereignis_hook_befehl(python, firma, "SubagentStop")}]}],
            "PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": ereignis_hook_befehl(python, firma, "PostToolUse")}]}],
        },
    }


def lesesperre_wsl():
    """U7a (Umzug WSL): die WSL-Ordner, die Bash-Befehle der Agenten nicht lesen dürfen. Fragt `kern.betriebsart()` bei jedem Aufruf neu, ohne Cache:
    `wsl` liefert `LESESPERRE_WSL`, `macos` und `linux` liefern `()`. Bei `betriebsart_unbekannt` (etwa natives Windows) fail-closed `LESESPERRE_WSL`, damit
    `erzeugen` dort nicht scheitert; eine Sperre zu viel schadet nicht. Jede andere Ausnahme geht unverändert durch, auch ein `kern.Verweigert` mit anderem Grund."""
    try:
        art = kern.betriebsart()
    except kern.Verweigert as fehler:
        if fehler.grund == "betriebsart_unbekannt":
            return LESESPERRE_WSL
        raise
    return LESESPERRE_WSL if art == "wsl" else ()


def lesesperre_befunde(deny_read):
    """U7a (Umzug WSL): Befunde von `pruefen` zur Lesesperre in `deny_read` (der Liste `sandbox.filesystem.denyRead` der Einstellungen), in fester Reihenfolge:
    `sandbox_claude_offen`, wenn `LESESPERRE_CLAUDE` fehlt; `sandbox_wsl_offen`, wenn ein Eintrag aus `lesesperre_wsl()` fehlt. Liest selbst keine Datei.
    Behoben werden beide durch `./firma update` (schreibt die Einstellungen neu)."""
    befunde = []
    if LESESPERRE_CLAUDE not in deny_read:
        befunde.append("sandbox_claude_offen")
    if any(pfad not in deny_read for pfad in lesesperre_wsl()):
        befunde.append("sandbox_wsl_offen")
    return befunde


def autoupdate_befunde(env):
    """U7bb (Gruender 12.12.: „Auto-Update aus“): Befund von `pruefen` zu `env` der Einstellungen. `autoupdate_an`, wenn ein Wert aus `profile.AUTOUPDATE_AUS`
    fehlt oder abweicht, aber nur unter `linux` und `wsl`; bei `betriebsart_unbekannt` ebenso (fail-closed wie `lesesperre_wsl`), unter `macos` nie. Fragt
    `kern.betriebsart()` bei jedem Aufruf, liest selbst keine Datei. Behoben durch `./firma update` (schreibt die Einstellungen neu)."""
    try:
        art = kern.betriebsart()
    except kern.Verweigert as fehler:
        if fehler.grund != "betriebsart_unbekannt":
            raise
        art = None
    if art == "macos":
        return []
    env = env if isinstance(env, dict) else {}
    return [] if all(env.get(name) == wert for name, wert in profile.AUTOUPDATE_AUS.items()) else ["autoupdate_an"]


def sandbox(netz=()):
    """Zweite Grenze neben dem Guard: Der Guard liest Befehlszeilen, die Sandbox des Betriebssystems sieht auch, was ein aufgerufenes Skript tut, zum Beispiel selbst geschriebener Testcode.
    Nur Bash läuft darin. Plattformen und Hook laufen außerhalb, darum dürfen `laufzeit/` und die Anker hier gesperrt sein. `./firma` startet Läufe und braucht das Netz, der Guard prüft seine Befehle.
    0.15.0, Baustein b (B1, e049-19): `./produkte` samt jedem `.git` darin ist gesperrt. Erzwingt: Kein Skript eines Agenten (auch nicht Tests, die T-UT,
    T-AM oder Prüfzelle starten) schreibt Hooks, Refs, Objekte, Konfiguration oder den Hauptzweig eines Produkts oder legt ein Produkt an. Committen und
    Einarbeiten laufen über die Werkzeuge `commit_erstellen` und `einarbeiten_anfordern` (`plattformen/werkstatt.py`) außerhalb der Sandbox. `./werkstatt`
    bleibt schreibbar: Dort ändert der T-UT die Dateien seines Arbeitsbaums.
    S-690 (Z-38 A-k5): Das Netz regelt `profile.netzregel` mit den Hosts der Netz-Positivliste (`netz`, ohne Angabe keiner). `git push` läuft nicht mehr
    außerhalb der Sandbox; der Guard verweigert ihn jedem Agenten.
    U7a (Umzug WSL): `~/.claude` (Anmeldung und Verläufe von Claude Code) ist auf jeder Plattform gesperrt, unter `wsl` auch die WSL-Ordner (`LESESPERRE_WSL`,
    Spiegel von `prueflauf.WSL_ORDNER`). Ob die Sperre in Läufen mit `--settings` wirkt, misst der Architekt (OFFEN.md U7a-M0).
    U7a-Reparatur: Der feste Teil von `denyRead` bleibt ein reines Listenliteral (S-616, T-79: `test_c_k16_lage.Detailprotokoll.test_t79_sandbox_deny_read`
    liest ihn statisch mit `ast.literal_eval`); `~/.claude` steht darin als Text, gleich `LESESPERRE_CLAUDE` (`test_erzeugen.U7aLesesperre`). Nur der Teil, der
    von der Betriebsart abhängt, kommt danach dazu.
    U15c (Umzug WSL): `./sicherung/umzug` (Umzugsarchive mit `laufzeit/detail/`, `sicherung.UMZUG_ABLAGE`) ist gesperrt wie `./laufzeit/detail`; der Guard
    verdeckt denselben Ordner (`guard.UMZUG`). Eine bestehende Firma bekommt die Sperre mit `./firma update`.
    S-1616: ebenso `./laufzeit/anfrage_texte` und ganz `./sicherung` (die Archive tragen die Anfragetexte)."""
    sperren = {
        "denyWrite": ["./laufzeit", "./geruest", "./.claude", "./.venv", "./sicherung", "./.mcp.json", "./CLAUDE.md", "./firma", "./firma.cmd", "./postfach/von-grundstruktur",
                      "./produkte", "./postfach", "./CLAUDE.local.md", "./werkstatt/architekt"],  # paket-wirkwert: Sperre, die Datei soll es nicht geben. Z-44 P0-2 (S-891): Orte, die höher berechtigte Leser lesen
        "denyRead": ["./laufzeit/pruefung", "./laufzeit/detail", "~/.ssh", "~/.aws", "~/.gnupg", "~/.config/gh", "~/.netrc", "~/.git-credentials",
                     "~/.claude", "./sicherung/umzug", "~/.config/coase-kanaele",  # S-1615: Zugangsdaten der Kanäle, wie `guard.GEHEIM_PFADE`
                     "./laufzeit/anfrage_texte", "./sicherung"],  # S-1616: Anfragetexte und alle Sicherungen, wie `guard.ANFRAGE_TEXTE` und `guard.SICHERUNG`
    }
    sperren["denyRead"] += lesesperre_wsl()  # U7a: unter `wsl` (und bei unbekannter Betriebsart) die WSL-Ordner, sonst nichts
    return {
        **profile.netzregel(netz),
        "autoAllowBashIfSandboxed": False,
        "excludedCommands": list(profile.SANDBOX_AUSNAHMEN),  # S-730: dieselbe Liste wie in `--settings` (`profile.startsandbox`)
        "filesystem": sperren,
    }


def mcp_gesamt(python, firma):
    """.mcp.json für die interaktive Session: alle Plattformen, Identität aus der Umgebung. Seit 0.14.0 ohne Standardwert: Eine Session, die nicht über
    `./firma stab` oder `./firma architekt` gestartet ist, hat keine Identität, und jedes Werkzeug verweigert (`kern.agent_aus_umgebung` zählt auch den nicht
    aufgelösten Text als fehlend). `COASE_SITZUNG` ist die Kennung der Sitzung aus `launcher.interaktiv`, leer ohne sie: Daran hängen `wie.sitzung` und
    `beleg: launcher` an den Einträgen der Werkzeuge. Jedes `./firma update` schreibt die Datei neu."""
    server = {}
    for name in profile.PROFILE:
        server.update(profile.mcp_konfig(name, python, Path(firma) / "geruest" / "plattformen", {"COASE_HOME": str(firma), "COASE_AGENT": "${COASE_AGENT}", "COASE_SITZUNG": "${COASE_SITZUNG:-}"})["mcpServers"])
    return {"mcpServers": {p: server[p] for p in profile.PLATTFORMEN}}


def _alte_entfernen(ordner, muster, behalten):
    for datei in Path(ordner).glob(muster):
        if datei.name not in behalten:
            datei.unlink()


def erzeugen(python, anlass="update"):
    firma = kern.home()
    geruest = kern.geruest()
    vorlagen = geruest / "bootstrap" / "vorlagen"
    roh = kompilieren(geruest)
    vorschlag = rahmen_vorschlag(geruest)
    for ordner in ORDNER:
        (firma / ordner).mkdir(parents=True, exist_ok=True)
    kern.json_schreiben(kern.modell_pfad(), roh)
    if not kern.rahmen_pfad().exists():
        kern.json_schreiben(kern.rahmen_pfad(), vorschlag)
    m = kern.modell()
    agenten = aktive_agenten(m)
    for a in agenten.values():
        _agent_pruefen(a, m)
    plattformen = firma / "geruest" / "plattformen"
    for kennung, a in agenten.items():
        bp = kern.blueprint_von(a, m)
        kern.text_schreiben(kern.agenten_ordner() / f"{kennung}.md", profile.agentendatei(a, bp, m))
        umgebung = {"COASE_HOME": str(firma), "COASE_AGENT": kennung}
        kern.json_schreiben(firma / "laufzeit" / "mcp" / f"{kennung}.json", profile.mcp_konfig(kern.profil_von(a, m), python, plattformen, umgebung))
    _alte_entfernen(kern.agenten_ordner(), "*.md", {f"{k}.md" for k in agenten})
    _alte_entfernen(firma / "laufzeit" / "mcp", "*.json", {f"{k}.json" for k in agenten})
    kern.json_schreiben(firma / ".mcp.json", mcp_gesamt(python, firma))
    kern.json_schreiben(firma / ".claude" / "settings.json", einstellungen(python, firma, profile.netz_positivliste(kern.konfiguration())))
    version = str(m["organisation"].get("version", ""))
    kern.text_schreiben(firma / "CLAUDE.md", (vorlagen / "CLAUDE.md").read_text(encoding="utf-8").replace("{{version}}", version))
    for name in KOMMANDOS:
        shutil.copyfile(vorlagen / "commands" / f"{name}.md", firma / ".claude" / "commands" / f"{name}.md")
    shutil.copyfile(vorlagen / "firma", firma / "firma")
    (firma / "firma").chmod(0o755)
    (firma / "firma.cmd").write_bytes((vorlagen / "firma.cmd").read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    # 0.14.0: Beim Update schreibt danach noch der alte Prozess (`sicherung.update`) eine Zeile der Fassung 1. Der Grenzeintrag kommt deshalb erst mit dem
    # nächsten Eintrag eines neuen Prozesses; bei `neu` und `sicherung` sofort.
    kern.nachweis("bootstrap.erzeugen", {"anlass": anlass, "version": version, "commit": _git_wert(geruest, "rev-parse", "HEAD"), "agenten": len(agenten)}, akteur="bootstrap",
                  grenze_schreiben=anlass != "update")
    return {"version": version, "agenten": len(agenten)}


def _git_wert(repo, *argumente):
    fertig = subprocess.run(["git", "-C", str(repo), *argumente], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return fertig.stdout.strip() if fertig.returncode == 0 else ""


# --- Prüfen ---------------------------------------------------------------

def _plattform_probe(python, plattform, firma):
    """Startet den Server wie Claude Code und fragt die Werkzeuge ab."""
    anfrage = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "pruefen", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    umgebung = {**os.environ, "COASE_HOME": str(firma)}  # 0.14.0: `tools/list` braucht keine Identität
    fertig = subprocess.run(
        [str(python), str(Path(firma) / "geruest" / "plattformen" / "server.py"), plattform],
        input="".join(json.dumps(z) + "\n" for z in anfrage), capture_output=True, text=True, env=umgebung, timeout=30,
    )
    zeilen = [json.loads(z) for z in fertig.stdout.splitlines() if z.strip()]
    return len(zeilen) == 2 and bool(zeilen[1].get("result", {}).get("tools"))


def _linter(python, geruest):
    linter = Path(geruest) / "operator" / "uebergabe" / "linter" / "lint_model.py"
    if not linter.exists():
        return "linter_fehlt"
    fertig = subprocess.run([str(python), "-I", str(linter), str(geruest)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return "" if fertig.returncode == 0 else "linter_rot"


def pruefen(python):
    """Liefert die Befunde. Leer heißt: Die Firma steht. Prüft nur deterministisch, startet keinen Agenten."""
    firma = kern.home()
    befunde = []
    kette = kern.kette_pruefen()
    if not kette["ok"]:
        befunde.append(f"kette:{kette['fehler']}")
    try:
        m = kern.modell()
    except (kern.Verweigert, ValueError) as fehler:
        m = None
        befunde.append(f"modell:{fehler}")
    if m:
        for kennung, a in m["agents"].items():
            datei = kern.agenten_ordner() / f"{kennung}.md"
            if a.get("status") == "archiviert":
                if datei.exists():
                    befunde.append(f"archiviert_mit_datei:{kennung}")
            elif not datei.exists():
                befunde.append(f"agentendatei_fehlt:{kennung}")
            elif len(datei.read_text(encoding="utf-8").splitlines()) >= MAX_ZEILEN_AGENT:
                befunde.append(f"agentendatei_zu_lang:{kennung}")
            elif not (firma / "laufzeit" / "mcp" / f"{kennung}.json").exists():
                befunde.append(f"mcp_fehlt:{kennung}")
        befunde += [f"laufzeit_konflikt:{k}" for k in m.get("laufzeit_konflikte") or []]  # Prüfung zu 049: wie `./firma pruefen`, auch nach `./firma update`
    if not kern.rahmen_pfad().exists():
        befunde.append("rahmen_fehlt")
    try:
        server = json.loads((firma / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
        fehlend = set(profile.PLATTFORMEN) - set(server)
        if fehlend:
            befunde.append(f"plattformen_fehlen:{','.join(sorted(fehlend))}")
        einstellungen_jetzt = json.loads((firma / ".claude" / "settings.json").read_text(encoding="utf-8"))
        hooks = einstellungen_jetzt["hooks"]
        # 0.15.0, Baustein b (B1): Einstellungen von vor 0.15.0 lassen `./produkte` offen, ein Skript eines Agenten schriebe dann ins Git-Verzeichnis eines
        # Produkts. Erzwingt: `./firma pruefen` meldet es; Gruender behebt es mit `./firma update` (schreibt die Einstellungen neu, `erzeugen`).
        if "./produkte" not in einstellungen_jetzt["sandbox"]["filesystem"]["denyWrite"]:
            befunde.append("sandbox_produkte_offen")
        # Z-44 P0-2 (S-891): Postfach, Wurzeldatei der lokalen Anweisungen und Werkstatt des Architekten sind gesperrt; behoben durch `./firma update`.
        for pfad in ("./postfach", "./CLAUDE.local.md", "./werkstatt/architekt"):  # paket-wirkwert: Prüfung der Sperre, die Datei soll es nicht geben
            if pfad not in einstellungen_jetzt["sandbox"]["filesystem"]["denyWrite"]:
                befunde.append(f"sandbox_offen:{pfad}")
        if "./laufzeit/detail" not in (einstellungen_jetzt["sandbox"]["filesystem"].get("denyRead") or []):  # S-616 (T-79), behoben durch `./firma update`
            befunde.append("sandbox_detail_offen")
        befunde += lesesperre_befunde(einstellungen_jetzt["sandbox"]["filesystem"].get("denyRead") or [])  # U7a, behoben durch `./firma update`
        befunde += autoupdate_befunde(einstellungen_jetzt.get("env"))  # U7bb, behoben durch `./firma update`
        if not hooks["PreToolUse"]:
            befunde.append("hook_fehlt")
        if not hooks.get("SubagentStart"):
            befunde.append("subagent_hook_fehlt")
        for ereignis in ("SubagentStop", "PostToolUse"):  # 0.14.0, K3
            if not hooks.get(ereignis):
                befunde.append(f"hook_fehlt:{ereignis}")
    except (OSError, ValueError, KeyError):
        befunde.append("konfiguration_kaputt")
    for datei in ("guard.py", "subagent_start.py", "hook_ereignis.py", "detail.py", "cli.py"):
        if not (firma / "geruest" / "plattformen" / datei).exists():
            befunde.append(f"fehlt:{datei}")
    for name in KOMMANDOS:
        if not (firma / ".claude" / "commands" / f"{name}.md").exists():
            befunde.append(f"kommando_fehlt:{name}")
    if not (firma / "firma").exists() or not (firma / "firma.cmd").exists():
        befunde.append("wrapper_fehlt")
    konfig = kern.konfiguration()
    produkte = firma / "produkte"
    repos = [firma / "geruest"] + (sorted(p for p in produkte.iterdir() if p.is_dir()) if produkte.is_dir() else [])
    for repo in repos:
        if _git_wert(repo, "config", "--local", "user.email") != konfig["git_email"] or not konfig["git_email"]:
            befunde.append(f"git_identitaet:{repo.name}")
    for plattform in profile.PLATTFORMEN:
        if not _plattform_probe(python, plattform, firma):
            befunde.append(f"plattform_antwortet_nicht:{plattform}")
    linter = _linter(python, firma / "geruest")
    if linter:
        befunde.append(linter)
    kern.nachweis("bootstrap.pruefen", {"befunde": len(befunde)}, "REFUSED" if befunde else "DECIDED", akteur="bootstrap")
    return befunde


def main(argumente=None):
    parser = argparse.ArgumentParser(description="Erzeugt die Konfiguration einer Firma aus geruest/model.")
    parser.add_argument("firma", type=Path)
    parser.add_argument("--python", help="Interpreter für MCP-Server und Hook, Standard: .venv der Firma, sonst dieser hier")
    parser.add_argument("--anlass", default="update", choices=("neu", "sicherung", "update"))
    parser.add_argument("--pruefen", action="store_true", help="nur prüfen")
    parser.add_argument("--kette", action="store_true", help="nur die Nachweiskette prüfen und als JSON ausgeben")
    args = parser.parse_args(argumente)
    firma = args.firma.resolve()
    os.environ["COASE_HOME"] = str(firma)
    kern.einstieg("bootstrap", "pruefen" if args.pruefen else "kette" if args.kette else f"erzeugen {args.anlass}")
    for variable in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_TIEFE"):
        os.environ.pop(variable, None)
    venv = firma / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python3")
    python = args.python or (str(venv) if venv.exists() else sys.executable)
    try:
        if args.kette:
            print(json.dumps(kern.kette_pruefen(), ensure_ascii=False))
            return 0
        if args.pruefen:
            befunde = pruefen(python)
            print(json.dumps({"ok": not befunde, "befunde": befunde}, ensure_ascii=False))
            return 1 if befunde else 0
        print(json.dumps(erzeugen(python, args.anlass), ensure_ascii=False))
    except kern.Verweigert as fehler:
        print(f"REFUSED {fehler.grund} {json.dumps(fehler.daten, ensure_ascii=False)}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
