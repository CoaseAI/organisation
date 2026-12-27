"""Falsches `claude` auf dem PATH für Tests. Es bildet das JSON von `claude -p` nach und schreibt jeden Aufruf in eine Datei. Kein Modellaufruf, kein Netz."""
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

ERFOLG = {
    "type": "result", "subtype": "success", "is_error": False, "duration_ms": 10, "num_turns": 1, "result": "ok", "session_id": "x", "total_cost_usd": 0.002,
    "usage": {"input_tokens": 2, "output_tokens": 5, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
    "modelUsage": {"claude-haiku-5-5": {"inputTokens": 2, "outputTokens": 5, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0, "costUSD": 0.002}},
    "permission_denials": [],
}
# U7bb (Festlegung 7): Version, die das falsche claude auf `--version` nennt. Ein Testwert, nie eine Version von Claude Code; ein Test, der die Startprobe
# der Agentensandbox unter linux oder wsl bestehen will, trägt sie in `platforms.agentensandbox` ein (hilfe.FirmaTest.agentensandbox_eintragen).
VERSION = "0.0.1"
# U6e Reparatur: Ohne LANG und LC_* (der Launcher reicht nur LANG durch, und nur wenn es gesetzt ist) läuft Python in der C-Locale und setzt dann selbst
# LC_CTYPE in die eigene Umgebung (PEP 538, Locale-Koerzierung). Aufgezeichnet würde so ein Name, den der Aufrufer nie übergeben hat. Darum startet `env`
# den Interpreter mit PYTHONCOERCECLOCALE=0 (ohne Koerzierung schaltet Python in der C-Locale den UTF-8-Modus ein, PEP 540), und die Aufzeichnung lässt genau
# diesen einen Namen weg, wenn der Aufrufer ihn nicht selbst übergeben hat (U6e Nachbesserung 1, KOERZIERUNG_VORHER).
KOERZIERUNG_AUS = "PYTHONCOERCECLOCALE"
# U6e Nachbesserung 1 (low): Die erste Zeile merkt sich vorher, was der Aufrufer für PYTHONCOERCECLOCALE übergeben hat (`env -S` ersetzt `${NAME}` durch den
# Wert, ein fehlender Name wird leer), als `x<Wert>` unter KOERZIERUNG_VORHER. Die Aufzeichnung nimmt PYTHONCOERCECLOCALE nur dann aus, wenn der Aufrufer ihn
# nicht übergeben hat, sonst steht dort sein Wert; KOERZIERUNG_VORHER selbst steht nie darin. Grenze: Ein übergebener leerer Wert sieht aus wie keiner.
KOERZIERUNG_VORHER = "KOERZ_VORHER"

SKRIPT = """#!/usr/bin/env -S @KOERZIERUNG_VORHER@=x${{@KOERZIERUNG_AUS@}} @KOERZIERUNG_AUS@=0 {python}
import json, os, signal, sys, time, uuid
from pathlib import Path
if sys.argv[1:] == ["--version"]:  # U7bb (Festlegung 7): die Version des Stubs für die Startprobe, ohne Aufzeichnung und ohne Verhalten
    sys.stdout.write("@VERSION@ (Claude Code)\\n")
    sys.exit(0)
ordner = Path({ordner!r})
def ablegen(name, text):  # S-1605: atomar, damit aufrufe(), enden() und ausgeblieben() nie eine halb geschriebene Datei sehen; „.teil“ trifft keines ihrer Muster
    vorlaeufig = ordner / "aufrufe" / (name + ".teil")
    vorlaeufig.write_text(text)
    os.replace(vorlaeufig, ordner / "aufrufe" / name)
verhalten = json.loads((ordner / "verhalten.json").read_text())
mcp = None
if "--mcp-config" in sys.argv:
    datei = Path(sys.argv[sys.argv.index("--mcp-config") + 1])
    mcp = json.loads(datei.read_text()) if datei.exists() else None
umgebung = dict((name, wert) for name, wert in os.environ.items() if name not in ("@KOERZIERUNG_AUS@", "@KOERZIERUNG_VORHER@"))  # gesetzt von der ersten Zeile
vorher = os.environ.get("@KOERZIERUNG_VORHER@", "x")[1:]
if vorher:  # U6e Nachbesserung 1: vom Aufrufer übergeben, also sichtbar wie jeder andere Name
    umgebung["@KOERZIERUNG_AUS@"] = vorher
aufruf = dict(argv=sys.argv[1:], umgebung=umgebung, cwd=os.getcwd(), mcp=mcp, stdin_tty=sys.stdin.isatty(), start=time.time(), pid=os.getpid(),
              stdin=sys.stdin.read() if "-p" in sys.argv else "")
if verhalten.get("schlafen") or verhalten.get("signal_frist"):
    if verhalten.get("schlafen"):
        aufruf["schlafen"] = verhalten["schlafen"]
    ablegen(str(time.time_ns()) + "-" + uuid.uuid4().hex + ".json", json.dumps(aufruf))
    if verhalten.get("signal_frist"):  # S-706: Der Lauf endet erst auf das Signal des Tests. Die Frist begrenzt nur das Warten; bleibt das Signal aus, merkt er das vor und endet mit Fehler.
        schluss = time.monotonic() + verhalten["signal_frist"]
        while not (ordner / "signal").exists():
            if time.monotonic() >= schluss:
                ablegen(uuid.uuid4().hex + ".ausgeblieben", str(os.getpid()))
                sys.stderr.write("falsches claude: Signal des Tests ausgeblieben")
                sys.exit(3)
            time.sleep(0.02)
    else:
        time.sleep(verhalten["schlafen"])
    aufruf["ende"] = time.time()
    ablegen(str(time.time_ns()) + "-ende-" + uuid.uuid4().hex + ".txt", json.dumps(dict(start=aufruf["start"], ende=aufruf["ende"])))
else:
    ablegen(str(time.time_ns()) + "-" + uuid.uuid4().hex + ".json", json.dumps(aufruf))
ausgabe = verhalten.get("ausgabe")
if ausgabe is None:
    agent = sys.argv[sys.argv.index("--agent") + 1] if "--agent" in sys.argv else ""
    daten = dict(verhalten["json"])
    if agent in verhalten.get("result_je_agent", dict()):
        daten["result"] = verhalten["result_je_agent"][agent]
    ausgabe = json.dumps(daten)
sys.stdout.write(ausgabe)
sys.stderr.write(verhalten.get("stderr", ""))
sys.exit(verhalten.get("exit", 0))
""".replace("@VERSION@", VERSION).replace("@KOERZIERUNG_AUS@", KOERZIERUNG_AUS).replace("@KOERZIERUNG_VORHER@", KOERZIERUNG_VORHER)


class FalschesClaude:
    """Legt das Skript an und stellt es vorne auf den PATH (der Aufrufer patcht os.environ)."""

    def __init__(self):
        self._temp = tempfile.TemporaryDirectory()
        self.ordner = Path(self._temp.name).resolve()
        (self.ordner / "aufrufe").mkdir()
        skript = self.ordner / "claude"
        skript.write_text(SKRIPT.format(python=sys.executable, ordner=str(self.ordner)), encoding="utf-8")
        skript.chmod(skript.stat().st_mode | stat.S_IEXEC)
        self.verhalten()
        self.path = str(self.ordner) + os.pathsep + os.environ.get("PATH", "")

    def verhalten(self, **werte):
        """json=dict, ausgabe=str (roh), exit=int, schlafen=s, signal_frist=s (warten auf `signal_geben`), stderr=str, result_je_agent=dict"""
        (self.ordner / "signal").unlink(missing_ok=True)
        daten = {"json": ERFOLG, **werte}
        (self.ordner / "verhalten.json").write_text(json.dumps(daten), encoding="utf-8")

    def aufrufe(self):
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((self.ordner / "aufrufe").glob("*.json"))]

    def enden(self):
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((self.ordner / "aufrufe").glob("*-ende-*.txt"))]

    def signal_geben(self):
        """Lässt alle Läufe enden, die mit signal_frist warten, auch später gestartete."""
        (self.ordner / "signal").touch()

    def ausgeblieben(self):
        """Läufe, die ihre signal_frist ohne Signal ausgeschöpft haben."""
        return sorted((self.ordner / "aufrufe").glob("*.ausgeblieben"))

    def schliessen(self):
        self._temp.cleanup()
