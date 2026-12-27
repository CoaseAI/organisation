"""P12 Aufwandsbuchung. Nur der Launcher bucht (`lauf_buchen`, kein MCP-Werkzeug); Werkzeuge fragen nur ab."""
import json
import re

import kern

DIMENSIONEN = ("agent", "team", "einheit", "story", "kette", "ziel")


def ziel_von(db, story):
    """Geht von einer Story über die Eltern bis zum Ziel. Leer, wenn es keinen Bezug gibt. S-592: Ein Adhoc hat keine Eltern, sein Ziel ist das der Story, die
    er blockiert; so gelten Zielsperre und Zielbudget auch für seine Läufe."""
    kennung = story
    while kennung:
        zeile = db.execute("SELECT id, ebene, parent FROM eintraege WHERE id = ?", (kennung,)).fetchone()
        if zeile is None:
            return ""
        if zeile["ebene"] == "ziel":
            return zeile["id"]
        if zeile["ebene"] == "adhoc":
            blockiert = db.execute("SELECT blockiert FROM adhoc WHERE id = ?", (kennung,)).fetchone()
            kennung = blockiert["blockiert"] if blockiert else ""
        else:
            kennung = zeile["parent"]
    return ""


@kern.antwortet
def lauf_buchen(run, agent, instanz, modell, ergebnis, story="", kette="", topf="betrieb", org_version="", start="", ende="", art="", modell_grund="", ausloeser_code=""):
    """S-1032 (Z41-k5, K2): `ausloeser_code` ist Pflicht (leer verweigert); Belegung nach vorgabe.md §K2 (a) bis (h).
    Bucht einen Lauf aus dem Ergebnis-JSON von `claude -p`: eine Zeile je Modell aus `modelUsage`. Nur für den Launcher.
    0.15.0 (A3): `art` ist die Art der Arbeit (`platforms.arbeit`), leer bei Läufen ohne Art (Sitzung des Menschen, Modellprobe, Altbestand)."""
    kern.pflicht(run=run, agent=agent, ausloeser_code=str(ausloeser_code or "").strip())
    m = kern.modell()
    daten = m["agents"].get(agent, {})
    einheit = daten.get("unit") or ""
    team = daten.get("team") or ""
    kosten = float(ergebnis.get("total_cost_usd") or 0)
    nutzung = ergebnis.get("modelUsage") or {modell: {"costUSD": kosten}}
    ts = ende or kern.jetzt_iso()
    with kern.transaktion() as db:
        if db.execute("SELECT 1 FROM laeufe WHERE run = ?", (run,)).fetchone():
            raise kern.Verweigert("lauf_bereits_gebucht", run=run)
        ziel = ziel_von(db, story)
        db.execute(
            "INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, kosten_usd, "
            "is_error, permission_denials, art, modell_grund, ausloeser_code) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",  # 0.15.0: Spaltenliste, `art` gibt der Launcher mit
            (run, agent, instanz or "", modell or "", org_version, story, kette, ziel, topf, einheit, team, start or ts, ts,
             int(ergebnis.get("duration_ms") or 0), int(ergebnis.get("num_turns") or 0), kosten, int(bool(ergebnis.get("is_error"))),
             json.dumps(ergebnis.get("permission_denials") or [], ensure_ascii=False), str(art or ""), str(modell_grund or ""), str(ausloeser_code).strip()),
        )
        for name, werte in nutzung.items():
            db.execute(
                "INSERT INTO buchungen VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (kern.neue_id(db, "B"), run, agent, team, einheit, story, ziel, kette, topf, name, int(werte.get("inputTokens") or 0),
                 int(werte.get("outputTokens") or 0), int(werte.get("cacheReadInputTokens") or 0), int(werte.get("cacheCreationInputTokens") or 0),
                 float(werte.get("costUSD") or 0), ts),
            )
        # S-420 (R-30): Die Subagenten des Laufs sind mit ihm gebucht; ihre Kosten stecken in seinen.
        subagenten = db.execute("UPDATE subagent_laeufe SET gebucht = ?, ende = CASE ende WHEN '' THEN ? ELSE ende END WHERE lauf = ? AND agent = ?",
                                (run, ts, run, agent)).rowcount
        kern.nachweis("buchung.lauf_buchen", {"run": run, "agent": agent, "topf": topf, "kosten_usd": kosten, "modelle": sorted(nutzung),
                                              **({"subagenten": subagenten} if subagenten else {})}, db=db)
    return {"id": run, "kosten_usd": kosten, "zeilen": len(nutzung)}


def firmenlauf(lauf):
    """True, wenn der Launcher diesen Lauf führt: Er legt `laufzeit/laeufe/<run>/` vor dem Start an (wie `kern.tor_modell_pruefen`)."""
    return bool(lauf) and re.fullmatch(r"L-[0-9]+", lauf) is not None and (kern.laufzeit() / "laeufe" / lauf).exists()


def _spur_der_story(db, lauf):
    """S-615 (T-78): die Trace-ID der jüngsten Nachricht zur Story des Laufs (aus seiner `prozess.json`), sonst leer. Nie ein erfundener Wert: Leer ist die Lücke."""
    try:
        prozess = json.loads((kern.laufzeit() / "laeufe" / lauf / "prozess.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    story = prozess.get("story") if isinstance(prozess, dict) else ""
    if not isinstance(story, str) or not story:
        return ""
    zeile = db.execute("SELECT trace_id FROM nachrichten WHERE vorgang = ? AND trace_id != '' ORDER BY rowid DESC LIMIT 1", (story,)).fetchone()
    return zeile["trace_id"] if zeile else ""


def subagenten_ohne_trace(db, hoechstens=20):
    """S-615 (T-78, I-16): Subagentenläufe ohne Trace-ID: {anzahl, juengste: [{lauf, subagent}]}, jüngste zuerst. Der Bestand (`bestand`) zählt nicht."""
    anzahl = db.execute("SELECT COUNT(*) FROM subagent_laeufe WHERE trace_id = ''").fetchone()[0]
    zeilen = db.execute("SELECT lauf, subagent FROM subagent_laeufe WHERE trace_id = '' ORDER BY rowid DESC LIMIT ?", (hoechstens,))
    return {"anzahl": anzahl, "juengste": kern.zeilen(zeilen)}


def subagenten_lesen(db, kennung):
    """S-616: Subagentenläufe zu einem Lauf (L-n) oder einer Spur (TR-…), ohne Inhalte. `bestand` und leer sind keine Spur."""
    feld = "trace_id" if kennung.startswith("TR-") else "lauf"
    return kern.zeilen(db.execute(f"SELECT lauf, subagent, typ, agent, trace_id, start, ende FROM subagent_laeufe WHERE {feld} = ? ORDER BY rowid", (kennung,)))


def subagent_beginnen(lauf, subagent, typ, agent, modell_hoechstens=""):
    """S-420 (R-30): die Zeile zum Subagenten eines Laufs, angelegt vom SubagentStart-Hook. Ein zweiter Aufruf ändert nichts."""
    with kern.transaktion() as db:
        db.execute("INSERT OR IGNORE INTO subagent_laeufe (lauf, subagent, typ, agent, modell_hoechstens, start, trace_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (lauf, subagent, typ, agent, modell_hoechstens, kern.jetzt_iso(), _spur_der_story(db, lauf)))


def subagent_bekannt(lauf, subagent, agent):
    """True, wenn der Subagent als Lauf unter `lauf` des Agenten steht."""
    with kern.lesen() as db:
        return db.execute("SELECT 1 FROM subagent_laeufe WHERE lauf = ? AND subagent = ? AND agent = ?", (lauf, subagent, agent)).fetchone() is not None


def subagent_beenden(lauf, subagent):
    with kern.transaktion() as db:
        db.execute("UPDATE subagent_laeufe SET ende = ? WHERE lauf = ? AND subagent = ? AND ende = ''", (kern.jetzt_iso(), lauf, subagent))


@kern.werkzeug("Aufwand (Tokens, USD, Läufe) je agent, team, einheit, story, kette oder ziel; mit id nur dieser eine.", liest=True)
def aufwand_je(dimension: str, id: str = ""):
    kern.ich()
    if dimension not in DIMENSIONEN:
        raise kern.Verweigert("dimension_ungueltig", erlaubt=list(DIMENSIONEN))
    bedingung = f"WHERE {dimension} = ?" if id else f"WHERE {dimension} != ''"
    with kern.lesen() as db:
        ergebnis = kern.zeilen(db.execute(
            f"""SELECT {dimension} AS bezug, COUNT(DISTINCT run) AS laeufe, SUM(input_tokens + output_tokens + cache_read + cache_creation) AS tokens,
                       SUM(kosten_usd) AS kosten_usd FROM buchungen {bedingung} GROUP BY {dimension} ORDER BY kosten_usd DESC""",
            (id,) if id else (),
        ))
    return {"dimension": dimension, "zeilen": ergebnis}


@kern.werkzeug("Kosten je abgenommener Story, dazu Summe und Durchschnitt.", liest=True)
def kosten_je_ergebnis(einheit: str = ""):
    kern.ich()
    sql = """SELECT e.id AS story, e.einheit, e.team, COALESCE(SUM(b.kosten_usd), 0) AS kosten_usd
             FROM eintraege e LEFT JOIN buchungen b ON b.story = e.id
             WHERE e.ebene = 'story' AND e.status = 'abgenommen' AND (? = '' OR e.einheit = ?) GROUP BY e.id ORDER BY e.id"""
    with kern.lesen() as db:
        ergebnis = kern.zeilen(db.execute(sql, (einheit, einheit)))
    summe = sum(z["kosten_usd"] for z in ergebnis)
    return {"zeilen": ergebnis, "summe_usd": summe, "durchschnitt_usd": summe / len(ergebnis) if ergebnis else 0}


@kern.werkzeug("Geleistete Arbeitsstunden aus den Läufen, je Agent oder für einen.", liest=True)
def arbeitszeit(agent: str = ""):
    kern.ich()
    sql = """SELECT agent, COUNT(*) AS laeufe, SUM(dauer_ms) / 3600000.0 AS stunden FROM laeufe
             WHERE (? = '' OR agent = ?) GROUP BY agent ORDER BY agent"""
    with kern.lesen() as db:
        return {"zeilen": kern.zeilen(db.execute(sql, (agent, agent)))}


WERKZEUGE = [aufwand_je, kosten_je_ergebnis, arbeitszeit]
