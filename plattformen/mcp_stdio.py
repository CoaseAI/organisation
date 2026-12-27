"""MCP über stdio: zeilenweises JSON-RPC, Protokoll 2025-06-18, ohne Abhängigkeit. Logs nur auf stderr."""
import contextvars
import json
import sys
import unicodedata

import detail
import kern
import sicherung

PROTOKOLL = "2025-06-18"
PY_TYPEN = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


def _fehler(kennung, code, meldung):
    return {"jsonrpc": "2.0", "id": kennung, "error": {"code": code, "message": meldung}}


def _ergebnis(kennung, daten):
    return {"jsonrpc": "2.0", "id": kennung, "result": daten}


def _argumente_fehler(schema, argumente):
    """Prüft Argumente gegen das Schema; liefert den Grund oder None."""
    if not isinstance(argumente, dict):
        return "argumente_kein_objekt"
    for name in schema["required"]:
        if name not in argumente:
            return f"parameter_fehlt:{name}"
    for name, wert in argumente.items():
        feld = schema["properties"].get(name)
        if feld is None:
            return f"parameter_unbekannt:{name}"
        typ = PY_TYPEN[feld["type"]]
        if not isinstance(wert, typ) or (isinstance(wert, bool) and feld["type"] != "boolean"):
            return f"parameter_typ:{name}"
    return None


VERBOTENE_KATEGORIEN = frozenset({"Cc", "Cf", "Co", "Cs", "Zl", "Zp"})  # S-892 (P0-3): Steuer-, Format-, Privat-, Surrogat- und Trennzeichen


def _verboten(zeichen):
    return zeichen != "\n" and unicodedata.category(zeichen) in VERBOTENE_KATEGORIEN


def maskieren(text):
    """S-892 (P0-3): Text eines Agenten für die Ausgabe im Terminal. Jedes verbotene Zeichen (Unicode Cc außer \\n, Cf, Co, Cs, Zl, Zp) wird durch eine sichtbare
    Ersatzform `<U+XXXX>` ersetzt; es erreicht das Terminal nie."""
    return "".join(f"<U+{ord(z):04X}>" if _verboten(z) else z for z in str(text))


def _saeubern(wert):
    """Was ein Agent einreicht, landet in Tabellen und Kette. Seine Werkzeuge arbeiten mit absoluten Pfaden; stünden die dort, bräche jede spätere Sicherung am Scan ab.
    S-892 (P0-3): Enthält ein Text (auch ein Schlüssel) ein verbotenes Zeichen, verweigert die Annahme `zeichen_unzulaessig`."""
    if isinstance(wert, str):
        if any(_verboten(z) for z in wert):
            raise kern.Verweigert("zeichen_unzulaessig")
        return sicherung.bereinigen(wert)
    if isinstance(wert, list):
        return [_saeubern(w) for w in wert]
    if isinstance(wert, dict):
        return {_saeubern(k): _saeubern(w) for k, w in wert.items()}
    return wert


def _inhalt(text, ist_fehler):
    return {"content": [{"type": "text", "text": text}], "isError": ist_fehler}


def _aufruf(werkzeuge, parameter, kennung=None, plattform=""):
    """Ein `tools/call`. 0.14.0, K3: Der Server ordnet den Aufruf über `params._meta["claudecode/toolUseId"]` dem Satz zu, den der PreToolUse-Hook abgelegt hat
    (`detail.aufruf_nachschlagen`): So tragen seine Einträge `teil` (Subagent) und `wie.aufruf` (die `tool_use_id`). Fehlt die Zuordnung, scheitert er geschlossen:
    REFUSED `aufruf_unbekannt`, Eintrag unter `mcp`. Je Aufruf entsteht ein Detailsatz, auch lesend, bei einem Parameterfehler und bei einer Weigerung.
    Nur hier, nicht in `kern.werkzeug`: Takt, CLI und Tests rufen die Funktionen direkt auf und brauchen keinen Hook."""
    name = parameter.get("name")
    argumente = parameter.get("arguments") or {}
    meta = parameter.get("_meta") if isinstance(parameter.get("_meta"), dict) else {}
    aufruf_id = detail.kennung(meta.get(detail.META_SCHLUESSEL))
    funktion = werkzeuge.get(name) if isinstance(name, str) else None
    teil = ""

    def satz(status, ausgabe=None):
        try:
            detail.satz_schreiben(f"mcp__{plattform}__{name}", "mcp", status, eingabe=argumente, tool_use_id=aufruf_id, teil=teil, ausgabe=ausgabe)
        except Exception as fehler:  # Der Satz des Hooks zu diesem Aufruf steht schon; der Server antwortet weiter.
            print(f"mcp: Detailsatz nicht geschrieben ({type(fehler).__name__})", file=sys.stderr)

    if funktion is None:
        satz("werkzeug_unbekannt")
        return None
    if kern.kontext_oder_none() is not None:  # Ohne Identität verweigert das Werkzeug selbst (`identitaet_fehlt`, Eintrag unter `mcp`).
        try:
            zuordnung = detail.aufruf_nachschlagen(meta.get(detail.META_SCHLUESSEL), plattform, name)
        except kern.Verweigert as fehler:
            kern.wie_ergaenzen(werkzeug=name, aufruf=aufruf_id)
            try:
                kern.nachweis("mcp.aufruf", {"grund": fehler.grund, "werkzeug": name, **fehler.daten}, "REFUSED", akteur="mcp")
            except Exception as innen:
                print(f"mcp: Nachweis nicht geschrieben ({type(innen).__name__})", file=sys.stderr)
            satz(f"REFUSED {fehler.grund}")
            return _inhalt(f"REFUSED {fehler.grund}\n{json.dumps(fehler.daten, ensure_ascii=False, sort_keys=True)}", True)
        teil = str(zuordnung.get("teil") or "")
        kern.kontext_wechseln(detail.kontext_mit_teil(teil, str(zuordnung.get("detail") or "")))
        kern.wie_ergaenzen(werkzeug=name, aufruf=aufruf_id)
    else:
        # Kennung des Servers plus die der Anfrage (nur Ziffern und Buchstaben): für die Weigerung ohne Identität.
        anfrage = "".join(z for z in str(kennung) if z.isalnum())[:24] if isinstance(kennung, (int, str)) and not isinstance(kennung, bool) else ""
        kern.wie_ergaenzen(werkzeug=name, aufruf=f"{kern.aufruf_kennung()}:{anfrage}" if anfrage else "")
    grund = _argumente_fehler(funktion.werkzeug["inputSchema"], argumente)
    if grund:
        satz(f"REFUSED {grund}")
        return _inhalt(f"REFUSED {grund}\n{{}}", True)
    # Der Aufruf läuft in einer Kopie des Kontexts (`verarbeiten`), der nächste beginnt wieder ohne.
    try:
        bereinigt = _saeubern(argumente)
    except kern.Verweigert as fehler:
        satz(f"REFUSED {fehler.grund}")
        return _inhalt(f"REFUSED {fehler.grund}\n{{}}", True)
    antwort = funktion(**bereinigt)
    text = kern.antwort_text(antwort)
    satz("DECIDED" if antwort["status"] != "REFUSED" else f"REFUSED {antwort['grund']}", ausgabe=text)
    return _inhalt(text, antwort["status"] == "REFUSED")


def verarbeiten(name, werkzeuge, nachricht):
    """Bearbeitet eine Nachricht. None heißt: keine Antwort (Notification)."""
    if not isinstance(nachricht, dict) or not isinstance(nachricht.get("method"), str):
        return _fehler(nachricht.get("id") if isinstance(nachricht, dict) else None, -32600, "ungueltige anfrage")
    methode, kennung = nachricht["method"], nachricht.get("id")
    if "id" not in nachricht:
        return None
    if methode == "initialize":
        return _ergebnis(kennung, {
            "protocolVersion": PROTOKOLL,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": f"coase-{name}", "version": "0.1"},
        })
    if methode == "ping":
        return _ergebnis(kennung, {})
    if methode == "tools/list":
        liste = [
            {schluessel: f.werkzeug[schluessel] for schluessel in ("name", "description", "inputSchema")}
            for f in werkzeuge.values()
        ]
        return _ergebnis(kennung, {"tools": liste})
    if methode == "tools/call":
        inhalt = contextvars.copy_context().run(_aufruf, werkzeuge, nachricht.get("params") if isinstance(nachricht.get("params"), dict) else {}, kennung, name)
        if inhalt is None:
            return _fehler(kennung, -32602, "unbekanntes werkzeug")
        return _ergebnis(kennung, inhalt)
    return _fehler(kennung, -32601, "unbekannte methode")


def bedienen(name, werkzeuge, ein=None, aus=None):
    """Liest bis EOF je Zeile eine Nachricht und schreibt je Anfrage eine Antwortzeile."""
    ein = ein or sys.stdin.buffer
    aus = aus or sys.stdout.buffer
    nach_name = {f.werkzeug["name"]: f for f in werkzeuge}
    for zeile in ein:
        if not zeile.strip():
            continue
        try:
            nachricht = json.loads(zeile.decode("utf-8"))
        except ValueError:
            antwort = _fehler(None, -32700, "kein json")
        else:
            antwort = verarbeiten(name, nach_name, nachricht)
        if antwort is not None:
            aus.write(json.dumps(antwort, ensure_ascii=False).encode("utf-8") + b"\n")
            aus.flush()
