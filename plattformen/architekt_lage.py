"""`./firma architekt lage` (Patch 0.16.7, W5): die Lage für die Session des Architekten auf einer Seite, nur lesend, in fester Reihenfolge.

1. Liegt bei Gruender: offene Freigaben und Außenschritte mit Bediener Gruender, je mit Alter.
2. Blockaden: Stories in Arbeit ohne lebenden Lauf, mit Grund: wartet auf Außenschritt, Lauf verwaist (prozess.json liegt, der Launcher lebt nicht mehr;
   wie `launcher.aufraeumen`, aber ohne aufzuräumen), ohne Wirkung (vom Takt gemeldete Arbeit), gemeldet (Meldemarke des Takts: einwand, fachreviewer,
   umsetzer, fachregel, pruefzelle_fehlt), Runden-Halt (Rundengrenze, Deckel, alle gaben zurück), Claim abgelaufen. Stories ohne erkannten Grund stehen in
   einer eigenen Zeile. Dazu Subagentenläufe ohne Trace-ID (S-615, T-78): Anzahl und höchstens die jüngsten 20.
3. Aktive Läufe (Launcher lebt) und verwaiste Läufe, Takt läuft ja oder nein (Herzschlag frisch und Prozess lebt, wie `sicherung._offen_beim_update`),
   Version des Gerüsts.
4. Messläufe der letzten 24 h je Story: Zahl, grün, rot, Messzeit, verbraucht gegen die Grenzen aus `messlauf`.
5. Planungen, die nicht abgeschlossen sind, mit Etappe und offenen Features; dazu Planungen mit Zielen offen nach Planung.
6. Lage (die Ampel aus `dashboard`) und Budget-Schwellen (Töpfe über 80 %, Ziele mit Mehrkosten), dazu je Einheit das Wochenbudget der ISO-Woche in USD: Plan,
   Ist, Rest (0.16.6, Teil 2; Akteur am erreichten Wochenbudget ist Gruender).
7. Eingang des Architekten (RS-61a, OPL-75): offene Nachrichten an `unternehmensarchitekt`, nur mit Journal (`bus.MIT_JOURNAL`), die älteste zuerst, höchstens
   EINGANG_HOECHSTENS, dazu die Gesamtzahl. Je Nachricht Kennung, Absender, Code, Vorgang und Alter, nie der Inhalt. Lesen bleibt `bus.eingang` in der
   Firmensitzung des Architekten, Erledigen `bus.erledigen`; die Liste „Beim Architekten“ (`dashboard.beim_architekten`) berührt das nicht.

`--json` gibt dieselben Daten aus, mit einem Block `signale` für Skripte (der Stand-Dienst des Architekten, W4): Zahlen und Kennungen, ohne Freitext.
Liest nur: kein `launcher.aufraeumen`, kein `safe_state_pruefen`, keine Zeile in der Kette. Checked by: tests/test_architekt_lage.py,
tests/test_rs61a_eingang_architekt.py."""
import json
from datetime import timedelta

import backlog
import buchung
import bus
import controlling
import dashboard
import kern
import launcher
import menschwarten
import messlauf
import planung

IN_ARBEIT = ("gezogen", "in_arbeit", "zurueck", "geprueft_team", "geprueft_aussen")  # begonnen, nicht am Ende
AUSSEN_OFFEN = ("anfrage", "in_arbeit")
PLANUNG_ENDE = ("abgeschlossen",)
OHNE_LAUF_SIGNAL_MIN = 60  # W4: Stories ohne Lauf länger als so viele Minuten
GRUENDE = ("wartet_auf_aussenschritt", "lauf_verwaist", "ohne_wirkung", "gemeldet", "runden_halt", "claim_abgelaufen")
HALT_ALS_GRUND = {"runden": "runden_halt", "deckel": "runden_halt", "alle_gaben_zurueck": "runden_halt", "ohne_wirkung": "ohne_wirkung"}
# RS-61a: Agentenkennung des Architekten im Bus (`bus.empfaenger_gueltig`); „architekt“ ist kein Agent (OPL-75).
ARCHITEKT = "unternehmensarchitekt"
EINGANG_HOECHSTENS = 20  # gezeigte Nachrichten im Block `eingang_architekt`
EINGANG_NEUESTE = 5  # Kennungen in `signale.eingang_architekt_neueste`


def _minuten(ts, jetzt):
    if not ts:
        return None
    try:
        return max(0, int((jetzt - kern.zeit_lesen(ts)).total_seconds() // 60))
    except kern.Verweigert:
        return None


def _abgelaufen(ts, jetzt):
    try:
        return kern.zeit_lesen(ts) <= jetzt
    except kern.Verweigert:
        return False


def alter_text(minuten):
    if minuten is None:
        return "?"
    if minuten < 60:
        return f"{minuten} min"
    if minuten < 48 * 60:
        return f"{minuten // 60} h {minuten % 60} min"
    return f"{minuten // 1440} d {minuten % 1440 // 60} h"


def _takt():
    """{laeuft, pid, herzschlag}. Liest nur die Datei des Dauerlaufs und fragt den Prozess."""
    import takt
    daten = takt._dauer_lesen() or {}
    pid = daten.get("pid")
    laeuft = (isinstance(pid, int) and not isinstance(pid, bool) and takt._dauer_frisch(daten) and launcher.prozess_start(pid) is not None)
    return {"laeuft": bool(laeuft), "pid": pid if laeuft else None, "herzschlag": daten.get("herzschlag") or ""}


def _bei_gruender(db, jetzt):
    freigaben = [{"id": z["id"], "art": z["art"], "von": z["von"], "erstellt": z["erstellt"], "alter_min": _minuten(z["erstellt"], jetzt)}
                 for z in db.execute("SELECT id, art, von, erstellt FROM freigaben WHERE status = 'offen' ORDER BY erstellt, id")]
    aussen = [{"id": z["id"], "art": z["art"], "bezug": z["bezug"], "status": z["status"], "erstellt": z["erstellt"], "alter_min": _minuten(z["erstellt"], jetzt)}
              for z in db.execute("SELECT id, art, bezug, status, erstellt FROM aussenschritte WHERE bediener = 'gruender' AND status IN (?, ?) ORDER BY rowid",
                                  AUSSEN_OFFEN)]
    return {"freigaben": freigaben, "aussenschritte": aussen}


def _eingang_architekt(db, jetzt):
    """RS-61a: ({anzahl, nachrichten}, Kennungen aller offenen, älteste zuerst). Nur offene Nachrichten an den Architekten mit Journal; je Nachricht
    {id, von, code, vorgang, alter_min}, nie `inhalt` (die Abfrage liest die Spalte nicht)."""
    zeilen = db.execute(f"SELECT id, von, code, vorgang, erstellt FROM nachrichten WHERE an = ? AND status = 'offen' AND {bus.MIT_JOURNAL} "
                        "ORDER BY erstellt, rowid", (ARCHITEKT,)).fetchall()
    nachrichten = [{"id": z["id"], "von": z["von"], "code": z["code"], "vorgang": z["vorgang"], "alter_min": _minuten(z["erstellt"], jetzt)}
                   for z in zeilen[:EINGANG_HOECHSTENS]]
    return {"anzahl": len(zeilen), "nachrichten": nachrichten}, [z["id"] for z in zeilen]


def _gemeldet_je_story(db):
    """({Story: [Arbeit]}, {Story: [Meldemarke]}) aus den gemeldeten, noch gültigen Zeilen des Takts (`backlog.gemeldet_aktuell`): Arbeit
    `<art>:<agent>:<S>` (ohne Wirkung) und Meldemarken `<Präfix><S>:<Runde>` (gemeldet, keine Arbeit). Budget-Marken hängen an Einheit oder Ziel und
    zählen hier nicht."""
    arbeit, marken = {}, {}
    for schluessel in backlog.gemeldet_aktuell(db):
        if schluessel.startswith(backlog.MARKEN_DES_TAKTS):
            continue
        teile = schluessel.split(":")
        if schluessel.startswith(backlog.MELDEMARKEN_STORY) and len(teile) >= 3:
            marken.setdefault(teile[1], []).append(schluessel)
        elif not schluessel.startswith(backlog.MELDEMARKEN) and len(teile) >= 3:
            arbeit.setdefault(schluessel.split(":", 2)[2], []).append(schluessel)
    return arbeit, marken


def _blockaden(db, m, jetzt, aktiv, verwaist=None):
    verwaist = verwaist or {}
    gemeldet, marken = _gemeldet_je_story(db)
    # MAX(a, b) ist in SQLite NULL, sobald ein Argument NULL ist (kein Lauf der Story mit Ende): dann zählt der letzte Start
    letzte = {z["story"]: z["ts"] for z in db.execute("SELECT story, MAX(COALESCE(MAX(start), ''), COALESCE(MAX(ende), '')) AS ts FROM laeufe "
                                                      "WHERE story != '' GROUP BY story")}
    blockaden, ohne_grund = [], []
    for e in db.execute(f"SELECT * FROM eintraege WHERE ebene = 'story' AND status IN ({','.join('?' * len(IN_ARBEIT))}) ORDER BY erstellt, id",
                        IN_ARBEIT).fetchall():
        if e["id"] in aktiv:
            continue
        gruende, details = [], {}
        schritte = [{"id": a["id"], "art": a["art"], "bediener": a["bediener"], "status": a["status"], "alter_min": _minuten(a["erstellt"], jetzt)}
                    for a in db.execute("SELECT id, art, bediener, status, erstellt FROM aussenschritte WHERE bezug = ? AND status IN (?, ?) ORDER BY rowid",
                                        (e["id"], *AUSSEN_OFFEN))]
        if schritte:
            gruende.append("wartet_auf_aussenschritt")
            details["aussenschritte"] = schritte
        if verwaist.get(e["id"]):
            gruende.append("lauf_verwaist")
            details["verwaist"] = verwaist[e["id"]]
        try:
            halt = backlog.halt(db, e, m)
        except kern.Verweigert:
            halt = []
        for grund in halt:
            if HALT_ALS_GRUND.get(grund) and HALT_ALS_GRUND[grund] not in gruende:
                gruende.append(HALT_ALS_GRUND[grund])
        if halt:
            details["halt"] = halt
        if gemeldet.get(e["id"]):
            if "ohne_wirkung" not in gruende:
                gruende.append("ohne_wirkung")
            details["gemeldet"] = gemeldet[e["id"]]
        if marken.get(e["id"]):
            gruende.append("gemeldet")
            details["marken"] = marken[e["id"]]
        if e["status"] in ("gezogen", "in_arbeit") and not e["bericht_fertig"] and e["claim_ablauf"] and _abgelaufen(e["claim_ablauf"], jetzt):
            gruende.append("claim_abgelaufen")
            details["claim"] = {"agent": e["claim_agent"] or "", "ablauf": e["claim_ablauf"]}
        zeile = {"story": e["id"], "status": e["status"], "runde": e["runde"], "team": e["team"] or "",
                 "ohne_lauf_min": _minuten(letzte.get(e["id"]) or e["geaendert"], jetzt), "gruende": sorted(gruende, key=GRUENDE.index), **details}
        (blockaden if gruende else ohne_grund).append(zeile)
    return blockaden, ohne_grund


def _messlaeufe(db, jetzt):
    seit = (jetzt - messlauf.FENSTER).isoformat(timespec="seconds")
    je = {}
    for z in db.execute("SELECT story, zustand, dauer_ms FROM messlaeufe WHERE angefordert > ? ORDER BY rowid", (seit,)):
        s = je.setdefault(z["story"], {"story": z["story"], "zahl": 0, "gruen": 0, "rot": 0, "fehler": 0, "offen": 0, "messzeit_s": 0})
        s["zahl"] += 1
        s[z["zustand"] if z["zustand"] in ("gruen", "rot", "fehler") else "offen"] += 1
        s["messzeit_s"] += int(z["dauer_ms"] or 0) // 1000
    stunde = (jetzt - timedelta(hours=1)).isoformat(timespec="seconds")
    letzte = db.execute("SELECT COUNT(*) AS n, COALESCE(SUM(zustand = 'rot'), 0) AS rot FROM messlaeufe WHERE angefordert > ?", (stunde,)).fetchone()
    stories = sorted(je.values(), key=lambda s: s["story"])
    return {"stories": stories, "zahl": sum(s["zahl"] for s in stories),
            "messzeit_s": sum(s["messzeit_s"] for s in stories),
            "letzte_stunde": {"zahl": letzte["n"], "rot": letzte["rot"]}}


def _planungen(db):
    aus = []
    for p in db.execute(f"SELECT id, status, etappen, aktive_etappe FROM planungen WHERE status NOT IN ({','.join('?' * len(PLANUNG_ENDE))}) ORDER BY erstellt, id",
                        PLANUNG_ENDE).fetchall():
        features = [z["id"] for z in db.execute(
            f"SELECT e.id FROM eintraege e JOIN planung_ziele z ON e.parent = z.ziel WHERE z.planung = ? AND e.ebene = 'feature' "
            f"AND e.status NOT IN ({','.join('?' * len(planung.ENDE))}) ORDER BY e.id", (p["id"], *planung.ENDE))]
        aus.append({"id": p["id"], "status": p["status"], "etappe": p["aktive_etappe"], "etappen": p["etappen"], "features_offen": features})
    offen_nach = [{"ziel": z["ziel"], "planung": z["planung"]} for z in planung.offen_nach_planung(db)]
    return aus, offen_nach


def _budget(s):
    toepfe = [{"einheit": b["einheit"], "topf": b["topf"], "anteil": round(b["anteil"], 3), "rest_eur": round(b["rest_eur"], 2)}
              for b in s["budget"] if b.get("warnung")]
    ziele = sorted({z["ziel"] for z in controlling.ziele_offen(s.get("ziele") or []) if z.get("mehrkosten")})
    woche = [{"einheit": w["einheit"], "woche": w["woche"], "plan_usd": round(w["plan_usd"], 2), "ist_usd": round(w["ist_usd"], 2), "rest_usd": round(w["rest_usd"], 2),
              "erhoeht": w["erhoeht"], "erreicht": w["erreicht"], "akteur": w["akteur"]} for w in s.get("wochenbudget") or []]
    return {"toepfe_ueber_80": toepfe, "ziele_mehrkosten": ziele, "steuerung_rest_usd": round(s.get("steuerung_rest_usd") or 0.0, 2), "wochenbudget": woche}


def daten(s=None):
    """Die Lage als Daten, für Text und `--json`. Liest nur. `s`: schon gelesener Stand aus `dashboard.stand` (`lagestand.py`)."""
    jetzt = kern.jetzt()
    m = kern.modell()
    s = s or dashboard.stand()
    laeufe, verwaiste = [], []
    for a in launcher.aktive_laeufe():  # mit prozess.json; lebend heißt wie bei `launcher.aufraeumen`: der Launcher lebt
        zeile = {"run": a.get("run", ""), "agent": a.get("agent", ""), "story": a.get("story", ""), "art": a.get("art", ""), "start": a.get("start", ""),
                 "seit_min": _minuten(a.get("start"), jetzt)}
        (laeufe if launcher._launcher_lebt(a) else verwaiste).append(zeile)
    aktiv = {a["story"] for a in laeufe if a["story"]}
    verwaist = {}
    for a in verwaiste:
        if a["story"]:
            verwaist.setdefault(a["story"], []).append(a["run"])
    with kern.lesen() as db:
        bei_gruender = _bei_gruender(db, jetzt)
        warten = menschwarten.signale(db, jetzt)  # S-472: Signal „wartet auf Außenschritt“, auch für Stories vor der Arbeit und Schritte des Architekten
        blockaden, ohne_grund = _blockaden(db, m, jetzt, aktiv, verwaist)
        mess = _messlaeufe(db, jetzt)
        planungen, offen_nach = _planungen(db)
        ohne_trace = buchung.subagenten_ohne_trace(db)
        stunde = (jetzt - timedelta(hours=1)).isoformat(timespec="seconds")
        pruef_rot = db.execute("SELECT COUNT(*) FROM prueflaeufe WHERE ergebnis = 'rot' AND ts > ?", (stunde,)).fetchone()[0]
        eingang, eingang_kennungen = _eingang_architekt(db, jetzt)  # RS-61a
    takt = _takt()
    lage = dashboard._ampel(s)
    budget = _budget(s)
    alle = blockaden + ohne_grund
    signale = {
        "freigaben_offen": sorted(f["id"] for f in bei_gruender["freigaben"]),
        "aussenschritte_gruender": sorted(a["id"] for a in bei_gruender["aussenschritte"]),
        "ohne_wirkung": sorted(b["story"] for b in blockaden if "ohne_wirkung" in b["gruende"]),
        "ohne_lauf_ueber_60_min": sorted(b["story"] for b in alle if (b["ohne_lauf_min"] or 0) > OHNE_LAUF_SIGNAL_MIN),
        "messlaeufe_1h": mess["letzte_stunde"], "prueflaeufe_rot_1h": pruef_rot, "lage": lage.split(":", 1)[0],
        "budget_schwellen": len(budget["toepfe_ueber_80"]) + len(budget["ziele_mehrkosten"]), "takt_laeuft": takt["laeuft"],
        "wochenbudget_erreicht": sorted(w["einheit"] for w in budget["wochenbudget"] if w["erreicht"]),  # 0.16.6, Teil 2: es handelt Gruender (D17)
        "laeufe_verwaist": sorted(a["run"] for a in verwaiste),
        "eingang_architekt_offen": eingang["anzahl"],  # RS-61a
        "eingang_architekt_neueste": eingang_kennungen[::-1][:EINGANG_NEUESTE],  # RS-61a: die jüngste zuerst
    }
    return {"zeit": jetzt.isoformat(timespec="seconds"), "bei_gruender": bei_gruender, "blockaden": blockaden, "ohne_grund": ohne_grund, "subagenten_ohne_trace": ohne_trace,
            "laeufe": laeufe, "laeufe_verwaist": verwaiste, "takt": takt, "version": s["version"], "stop": s["stop"], "messlaeufe": mess, "planungen": planungen,
            "wartet_auf_aussenschritt": warten, "eingang_architekt": eingang,
            "offen_nach_planung": offen_nach, "lage": lage, "budget": budget, "signale": signale}


GRUND_TEXT = {"wartet_auf_aussenschritt": "wartet auf Außenschritt", "lauf_verwaist": "Lauf verwaist", "ohne_wirkung": "ohne Wirkung", "gemeldet": "gemeldet",
              "runden_halt": "Runden-Halt", "claim_abgelaufen": "Claim abgelaufen"}


def _grund_zeile(b):
    teile = []
    for grund in b["gruende"]:
        if grund == "wartet_auf_aussenschritt":
            teile += [f"wartet auf Außenschritt {a['id']} ({a['art']}, für {a['bediener']}, {a['status']}, seit {alter_text(a['alter_min'])})"
                      for a in b["aussenschritte"]]
        elif grund == "runden_halt":
            teile.append(f"Runden-Halt ({', '.join(h for h in b.get('halt', []) if HALT_ALS_GRUND.get(h) == 'runden_halt')})")
        elif grund == "lauf_verwaist":
            teile.append(f"Lauf verwaist ({', '.join(b['verwaist'])}; Launcher lebt nicht, der nächste Takt räumt ab)")
        elif grund == "gemeldet":
            teile.append(f"gemeldet ({', '.join(b['marken'])})")
        elif grund == "claim_abgelaufen":
            teile.append(f"Claim abgelaufen ({b['claim']['agent'] or '?'}, {b['claim']['ablauf']})")
        else:
            teile.append(GRUND_TEXT[grund])
    return "; ".join(teile)


def text(d):
    z = [f"Lage des Architekten · {d['zeit']}", "", "1. Liegt bei Gruender"]
    if not d["bei_gruender"]["freigaben"] and not d["bei_gruender"]["aussenschritte"]:
        z.append("  nichts")
    z += [f"  Freigabe {f['id']} [{f['art']}] von {f['von']}, seit {alter_text(f['alter_min'])}" for f in d["bei_gruender"]["freigaben"]]
    z += [f"  Außenschritt {a['id']} [{a['art']}] zu {a['bezug'] or '–'}, {a['status']}, seit {alter_text(a['alter_min'])}" for a in d["bei_gruender"]["aussenschritte"]]
    z += ["", "2. Blockaden (Stories in Arbeit ohne lebenden Lauf)"]
    if not d["blockaden"]:
        z.append("  keine")
    z += [f"  {b['story']} ({b['status']}, Runde {b['runde']}, {b['team'] or 'ohne Team'}, ohne Lauf seit {alter_text(b['ohne_lauf_min'])}): {_grund_zeile(b)}"
          for b in d["blockaden"]]
    if d["ohne_grund"]:
        z.append("  Ohne Lauf, ohne erkannten Grund: " + ", ".join(f"{b['story']} ({b['status']}, {alter_text(b['ohne_lauf_min'])})" for b in d["ohne_grund"]))
    t = d["subagenten_ohne_trace"]
    if t["anzahl"]:
        z.append(f"  Subagenten ohne Trace-ID: {t['anzahl']}, zuletzt " + ", ".join(f"{s['lauf']}/{s['subagent']}" for s in t["juengste"]))
    for w in d["wartet_auf_aussenschritt"]:  # S-472
        z.append(f"  Signal: {w['bezug']} {w['grund']} {w['kennung']}, für {w['an']}, seit {alter_text(w['alter_min'])}"
                 + (f", Frist {w['frist_min']} min überschritten" if w["frist_ueberschritten"] else ""))
    z += ["", "3. Läufe, Takt, Version"]
    z.append(f"  Aktive Läufe: {len(d['laeufe']) or 'keine'}")
    z += [f"  {a['run']} {a['agent']} {a['story'] or a['art'] or ''} seit {alter_text(a['seit_min'])}".rstrip() for a in d["laeufe"]]
    if d["laeufe_verwaist"]:
        z.append("  Verwaiste Läufe (Launcher lebt nicht): " + ", ".join(f"{a['run']} {a['story'] or a['art'] or ''}".rstrip() for a in d["laeufe_verwaist"]))
    t = d["takt"]
    z.append(f"  Takt läuft: {'ja, PID ' + str(t['pid']) if t['laeuft'] else 'nein'}" + (f" (Herzschlag {t['herzschlag']})" if t["herzschlag"] else ""))
    z.append(f"  Version des Gerüsts: {d['version'] or '?'} · STOP: {'ja' if d['stop'] else 'nein'}")
    m = d["messlaeufe"]
    z += ["", "4. Messläufe der letzten 24 h"]
    z += [f"  {s['story'] or '–'}: {s['zahl']} (grün {s['gruen']}, rot {s['rot']}, Fehler {s['fehler']}, offen {s['offen']}), "
          f"Messzeit {s['messzeit_s']} s" for s in m["stories"]]
    z.append(f"  Firma: {m['zahl']} Läufe, Messzeit {m['messzeit_s']} s; letzte Stunde {m['letzte_stunde']['zahl']}, "
             f"rot {m['letzte_stunde']['rot']}")
    z += ["", "5. Planungen"]
    if not d["planungen"] and not d["offen_nach_planung"]:
        z.append("  keine offen")
    z += [f"  {p['id']} ({p['status']}, Etappe {p['etappe']} von {p['etappen']}): offene Features {', '.join(p['features_offen']) or 'keine'}" for p in d["planungen"]]
    if d["offen_nach_planung"]:
        z.append("  Offen nach Planung: " + ", ".join(f"{o['ziel']} ({o['planung']})" for o in d["offen_nach_planung"]))
    b = d["budget"]
    z += ["", "6. Lage und Budget", f"  Lage: {d['lage']}"]
    z.append("  Töpfe über 80 %: " + (", ".join(f"{t['einheit']}/{t['topf']} ({round(t['anteil'] * 100)} %)" for t in b["toepfe_ueber_80"]) or "keine"))
    z.append("  Ziele mit Mehrkosten: " + (", ".join(b["ziele_mehrkosten"]) or "keine") + f" · Steuerung Rest heute: {b['steuerung_rest_usd']} USD")
    if b["wochenbudget"]:  # 0.16.6, Teil 2
        z.append("  Wochenbudget (USD, ISO-Woche UTC): " + ", ".join(
            f"{w['einheit']} {w['woche']} Plan {w['plan_usd']:.2f}{' (erhöht)' if w['erhoeht'] else ''}, Ist {w['ist_usd']:.2f}, Rest {w['rest_usd']:.2f}"
            + (f", ERREICHT, es handelt {w['akteur']}" if w["erreicht"] else "") for w in b["wochenbudget"]))
    else:
        z.append("  Wochenbudget: keine Einheit hat eines")
    e = d["eingang_architekt"]  # RS-61a
    z += ["", f"7. Eingang des Architekten ({e['anzahl']})"]
    if not e["nachrichten"]:
        z.append("  nichts")
    z += [f"  {n['id']} [{n['code']}] von {n['von']}, Vorgang {n['vorgang'] or '–'}, seit {alter_text(n['alter_min'])}" for n in e["nachrichten"]]
    if e["anzahl"] > len(e["nachrichten"]):
        z.append(f"  und {e['anzahl'] - len(e['nachrichten'])} weitere")
    if e["anzahl"]:
        z.append("  Lesen: bus.eingang in der Firmensitzung des Architekten · erledigen: bus.erledigen")
    return "\n".join(z) + "\n"


def ausgeben(als_json=False):
    d = daten()
    return json.dumps(d, ensure_ascii=False, sort_keys=True) + "\n" if als_json else text(d)
