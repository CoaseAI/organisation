"""SubagentStart-Hook: Gibt jedem Subagenten die Regeln seines Auftraggebers mit und hält den Start in der Nachweiskette fest.

Im echten Lauf geprüft (Claude Code 2.1.316): Ein Subagent erbt Werkzeugrechte, Guard, Identität und Deckel, aber nicht den Text der Agentendatei. `general-purpose` liest nur die
CLAUDE.md, `Explore` und `Plan` gar nichts. Dieser Hook bringt die Regeln zu allen drei. Er kann den Start nicht verhindern, darum prüft der Guard vorher, dass die Regeln feststehen.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main():
    """Erst die Regeln ausgeben, dann den Nachweis schreiben: Eine gestörte Kette (abgeschnittene Zeile, Sperre der Datenbank) darf den Regeltext nicht verhindern.
    ASCII-sicheres JSON, weil der Launcher LANG durchreicht und eine Kodierung ohne Gedankenstrich sonst die Ausgabe abbricht."""
    try:
        import kern
        import profile

        kern.einstieg("hook", "SubagentStart")
        eingabe = json.loads(sys.stdin.read() or "{}")
        m = kern.modell()
        ich = kern.ich(m)
        text = profile.subagent_regeln(ich, kern.blueprint_von(ich, m), m)
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": text}}, ensure_ascii=True) + "\n")
        sys.stdout.flush()
    except Exception as fehler:
        print(f"subagent_start: {type(fehler).__name__}", file=sys.stderr)
        return 1
    try:  # S-420 (R-30): der Subagent als Lauf unter dem Lauf des Auftraggebers. Scheitert das, sperrt der Guard seine Werkzeuge (subagent_ohne_lauf).
        import os

        import buchung

        lauf, subagent = os.environ.get("COASE_RUN") or "", str(eingabe.get("agent_id") or "")[:64]
        if subagent and buchung.firmenlauf(lauf):
            buchung.subagent_beginnen(lauf, subagent, str(eingabe.get("agent_type"))[:64], ich["id"], os.environ.get("COASE_MODELL") or "")
    except Exception as fehler:
        print(f"subagent_start: Lauf des Subagenten nicht angelegt ({type(fehler).__name__}), der Guard sperrt seine Werkzeuge", file=sys.stderr)
    try:
        import detail

        k = detail.kontext_mit_teil(detail.teil_aus(eingabe))  # 0.14.0, K3: Der Starteintrag trägt `teil`, wie alle Aufrufe des Subagenten und sein Ende (`hook_ereignis.py`)
        if k is not None:
            kern.kontext_wechseln(k)
        kern.nachweis("guard.subagent_start", {"typ": str(eingabe.get("agent_type"))[:64], "subagent": str(eingabe.get("agent_id"))[:64]})
    except Exception as fehler:
        print(f"subagent_start: Nachweis nicht geschrieben ({type(fehler).__name__}), Regeln sind ausgegeben", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
