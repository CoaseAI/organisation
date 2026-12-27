"""Hooks nach dem Geschehen (0.14.0, Baustein 2, Teil K3). Aufruf: <python> hook_ereignis.py <SubagentStop|PostToolUse>, Eingabe als JSON auf stdin.

- SubagentStop (Probe P3 am echten Claude Code 2.1.323): schließt die Teil-Identität, die `subagent_start.py` geöffnet hat. Eintrag `guard.subagent_stop` mit `teil`;
  die letzte Nachricht des Subagenten nur als Größe und sha256, Pfade der Transkripte gar nicht.
- PostToolUse: Detailsatz mit dem Ergebnis eines Werkzeugaufrufs (Status, Größe und sha256 der Ausgabe, Dauer), verbunden über `tool_use_id` mit dem Satz des Guards.

Dieser Hook sperrt nie: immer Exit 0 und nichts auf stdout. Exit 2 hielte bei SubagentStop den Subagenten am Leben. Sperren ist Sache des Guards.
"""
import contextvars
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

EREIGNISSE = ("SubagentStop", "PostToolUse")


def _status(antwort):
    """Was sich aus `tool_response` sicher lesen lässt. Die Form je Werkzeug ist nicht zugesagt (OFFEN.md, k3-3)."""
    if isinstance(antwort, dict):
        if antwort.get("is_error") or antwort.get("isError"):
            return "fehler"
        if antwort.get("interrupted"):
            return "abgebrochen"
    return "beendet"


def ausfuehren(ereignis, text):
    import detail
    import kern

    if ereignis not in EREIGNISSE:
        raise ValueError("ereignis_unbekannt")
    kern.einstieg("hook", ereignis)
    eingabe = json.loads(text or "{}")
    if not isinstance(eingabe, dict):
        raise ValueError("eingabe_form")
    teil, kennung = detail.teil_aus(eingabe), detail.kennung(eingabe.get("tool_use_id"))
    k = detail.kontext_mit_teil(teil, detail.verweis(kennung))
    if k is None:
        raise kern.Verweigert(kern.identitaet_fehlt_grund())  # Ohne Identität sperrt der Guard jedes Werkzeug, auch `Agent`: Hier kommt dann nichts an.
    kern.kontext_wechseln(k)
    if ereignis == "PostToolUse":
        kern.wie_ergaenzen(aufruf=kennung)
        detail.satz_schreiben(str(eingabe.get("tool_name")), "post", _status(eingabe.get("tool_response")), tool_use_id=kennung, teil=teil, ausgabe=eingabe.get("tool_response"),
                              sitzung_claude=eingabe.get("session_id"), dauer_ms=eingabe.get("duration_ms"))
        return
    ausgabe = detail.groesse_und_hash(eingabe.get("last_assistant_message") or "")
    detail.satz_schreiben("SubagentStop", "ende", "beendet", teil=teil, ausgabe=eingabe.get("last_assistant_message") or "", sitzung_claude=eingabe.get("session_id"))
    typ, subagent = str(eingabe.get("agent_type"))[:64], str(eingabe.get("agent_id"))[:64]
    kern.nachweis("guard.subagent_stop", {"typ": typ, "subagent": subagent, "ausgabe": ausgabe})
    # S-420 (R-30): Ein Subagent eines Laufs ohne Zeile in `subagent_laeufe` wird erkannt, auch wenn er kein Werkzeug gerufen hat (sonst sperrte ihn der Guard).
    import os

    import buchung

    lauf = os.environ.get("COASE_RUN") or ""
    if buchung.firmenlauf(lauf):
        if buchung.subagent_bekannt(lauf, str(eingabe.get("agent_id") or "")[:64], kern.agent_id()):
            buchung.subagent_beenden(lauf, subagent)
        else:
            kern.nachweis("guard.subagent_ohne_lauf", {"typ": typ, "subagent": subagent, "lauf": lauf}, "REFUSED")


def main(argumente):
    try:
        contextvars.copy_context().run(ausfuehren, argumente[0] if argumente else "", sys.stdin.read())  # der Teil gilt nur für diesen Aufruf
    except BaseException as fehler:
        print(f"hook_ereignis: nicht festgehalten ({type(fehler).__name__})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
