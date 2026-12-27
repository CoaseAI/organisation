"""P9 HR: Agentenliste aus Modell und Overlay, Stunden aus den Läufen; Agenten anlegen und archivieren (N17).

Eintrag 049 (Richtung Gruender 2026-11-09: „gerne das neue Team in der Einheit für den Webauftritt einstellen“): Teams im Laufbetrieb. `team_anlegen` gründet ein
Team mit eigenem T-PO und T-AM (Blueprints des Repos, keine freien Rechte) und einer Besetzung im Soll; die Umsetzer kommen danach mit `agent_anlegen` je offener
Rolle. Das Team liegt unter `laufzeit/overlay/teams/`, `kern.modell()` mischt es ein. Gruender und das Sparring gründen und stellen ein über `./firma team anlegen`
und `./firma team einstellen` (`team_anlegen_mensch`, `agent_anlegen_mensch`), ohne Topf und ohne Erbauer-Grenzen. Ob die Mischung fachlich ausgewogen ist,
urteilen Mensch und T-AM nach dem Playbook, nicht der Code. Prüfung zu 049: `./firma team ergaenzen` (`team_ergaenzen_mensch`) gibt einem solchen Team später
weitere Rollen, Fähigkeiten des T-AM oder Produkte.

Blinde Prüfung 0.11.0 (B3; Richtung Gruender: „Solange er neue Strukturen nach meinen Auftrag gründet“): Im Lauf (`COASE_RUN` gesetzt) gründet der Architekt nur
Teams, deren Kennung in `strukturen` seines Auftrags steht, und stellt nur in einem solchen Team ein (`_auftrag_des_architekten`). In der Session mit Gruender
(ohne `COASE_RUN`) bleibt es wie in Eintrag 049.
"""
import json
import math
import os
import re
import sys

import controlling
import kern
import profile
import prueflauf
import sicherung

UT_GRENZE = 7
ANLEGBARE_PROFILE = ("umsetzung_code", "umsetzung_text")
TEAMS_LAUFZEIT_MAX = 3  # Eintrag 049: Teams aus dem Laufbetrieb je Einheit auf dem Werkzeugweg (Vorschlag, OFFEN.md e049); für Menschen keine Grenze
TEAM_BLUEPRINTS = {"po": ("team-po", "K2", "T-PO"), "am": ("team-teamcoach", "K5A", "T-AM")}  # Blueprint im Repo, Kettenglied, Rolle im Profil
ROLLEN_PROFIL = {True: "umsetzung_code", False: "umsetzung_text"}  # `committet` einer Rolle: Wer committen muss, bekommt Bash und Git


def _stunden(db):
    return {z["agent"]: z["stunden"] for z in db.execute("SELECT agent, SUM(dauer_ms) / 3600000.0 AS stunden FROM laeufe GROUP BY agent")}


def _kurz(kennung, daten, m, stunden):
    return {
        "id": kennung,
        "status": daten.get("status"),
        "blueprint": daten.get("blueprint"),
        "werkzeuge": kern.profil_von(daten, m),
        "modell": kern.modell_von(daten, m),
        "faehigkeiten": daten.get("faehigkeiten") or kern.blueprint_von(daten, m).get("faehigkeiten") or [],
        "einheit": daten.get("unit"),
        "team": daten.get("team"),
        "kettenglied": daten.get("chain_link"),
        "verortung": (daten.get("profil") or {}).get("verortung"),
        "stunden": stunden.get(kennung, 0.0),
    }


@kern.werkzeug("Agentenliste mit neuen und archivierten: Status, Fähigkeiten, Verortung, Stunden. Filter status, einheit, team.", liest=True)
def agenten_liste(status: str = "", einheit: str = "", team: str = ""):
    m = kern.modell()
    kern.ich(m)
    with kern.lesen() as db:
        stunden = _stunden(db)
    ergebnis = [_kurz(k, d, m, stunden) for k, d in sorted(m["agents"].items())]
    if status:
        ergebnis = [a for a in ergebnis if a["status"] == status]
    if einheit:
        ergebnis = [a for a in ergebnis if a["einheit"] == einheit]
    if team:
        ergebnis = [a for a in ergebnis if a["team"] == team]
    return {"agenten": ergebnis, "anzahl": len(ergebnis)}


@kern.werkzeug("Einen Agenten lesen, auch archiviert: Kurzangaben, Mandat, Profil, Rechte, Läufe.", liest=True)
def agent_lesen(id: str):
    m = kern.modell()
    kern.ich(m)
    daten = m["agents"].get(id)
    if daten is None:
        raise kern.Verweigert("agent_unbekannt", id=id)
    with kern.lesen() as db:
        stunden = _stunden(db)
        laeufe = db.execute("SELECT COUNT(*) FROM laeufe WHERE agent = ?", (id,)).fetchone()[0]
    bp = kern.blueprint_von(daten, m)
    return {
        **_kurz(id, daten, m, stunden),
        "mandat": daten.get("mandate"),
        "mandat_text": daten.get("mandat_text"),
        "profil": daten.get("profil"),
        "rechte": daten.get("rechte") or bp.get("autonom") or [],
        "tabu": bp.get("tabu") or [],
        "laeufe": laeufe,
    }


def _erbauer_einheit(wer, m):
    """Nur ein Einheiten-Tandem (eigene Einheit) oder der Architekt (None heißt: alle)."""
    if kern.ist_architekt(wer["id"]):
        return None
    einheit = kern.einheit_des_tandems(wer["id"], m)
    if einheit is None:
        raise kern.Verweigert("nur_tandem_oder_architekt")
    return einheit


def _strukturen_im_lauf():
    """B3: `strukturen` des Auftrags zum laufenden `COASE_RUN`: Zeile in `architekt_auftraege`, deren `referenz` eine von Gruender erteilte Freigabe der Art
    `architekt` ist. Ohne Zeile, auf dem Weg gruender (ohne Referenz) oder bei einer Freigabe, die nicht mehr passt: leer (im Zweifel kein Auftrag)."""
    run = os.environ.get("COASE_RUN", "")
    with kern.lesen() as db:
        zeile = db.execute("SELECT referenz FROM architekt_auftraege WHERE run = ?", (run,)).fetchone()
        freigabe = db.execute("SELECT art, status, mensch, gegenstand FROM freigaben WHERE id = ?", (zeile["referenz"],)).fetchone() if zeile and zeile["referenz"] else None
    if freigabe is None or (freigabe["art"], freigabe["status"], freigabe["mensch"]) != ("architekt", "erteilt", "gruender"):
        return set()
    try:
        strukturen = json.loads(freigabe["gegenstand"]).get("strukturen") or []
    except (ValueError, AttributeError):
        return set()
    return {s for s in strukturen if isinstance(s, str)} if isinstance(strukturen, list) else set()


def _auftrag_des_architekten(wer, team):
    """B3: Der Architekt gründet und besetzt im Lauf nur, was Gruenders Auftrag nennt (`strukturen`). In der Session mit Gruender (ohne `COASE_RUN`) frei, wie in 049.
    Tandems prüft das nicht: Sie bleiben in ihrer eigenen Einheit (`_erbauer_einheit`)."""
    if not wer or not kern.ist_architekt(wer["id"]) or not os.environ.get("COASE_RUN"):
        return
    if team not in _strukturen_im_lauf():
        raise kern.Verweigert("struktur_ohne_auftrag", team=team,
                              ersatz="Nur auf Gruenders Auftrag: Freigabe der Art architekt mit strukturen, Lauf mit --weg stab --referenz A-n, oder die Session mit Gruender.")


def _rechte_des_erbauers(wer, m):
    return set(kern.blueprint_von(wer, m).get("autonom", [])) | set(wer.get("rechte", []))


def _sauber(wert):
    """Eintrag 049: Texte gehen in Overlay, Agentendatei und Kette. Ein Pfad dieses Rechners bräche später `./firma sichern` (wie `mcp_stdio._saeubern`)."""
    if isinstance(wert, str):
        return sicherung.bereinigen(wert)
    if isinstance(wert, list):
        return [_sauber(w) for w in wert]
    if isinstance(wert, dict):
        return {k: _sauber(w) for k, w in wert.items()}
    return wert


def _agent_schreiben(daten, m, geschrieben):
    """Eintrag 049: Overlay, Agentendatei und MCP-Konfiguration wie beim Erzeugen (`erzeugen.py`). Ohne MCP-Datei meldete `erzeugen.py --pruefen` mcp_fehlt.
    Jede geschriebene Datei steht danach in `geschrieben`, damit `_entfernen` sie bei einem Fehler wieder nimmt."""
    kennung = daten["id"]
    overlay = kern.overlay_ordner() / f"{kennung}.json"
    kern.json_schreiben(overlay, daten)
    geschrieben.append(overlay)
    datei = kern.agenten_ordner() / f"{kennung}.md"
    kern.text_schreiben(datei, profile.agentendatei(daten, kern.blueprint_von(daten, m), m))
    geschrieben.append(datei)
    mcp = kern.laufzeit() / "mcp" / f"{kennung}.json"
    kern.json_schreiben(mcp, profile.mcp_konfig(kern.profil_von(daten, m), sys.executable, kern.geruest() / "plattformen", {"COASE_HOME": str(kern.home()), "COASE_AGENT": kennung}))
    geschrieben.append(mcp)


def _entfernen(geschrieben):
    """Dateien rollen nicht mit der Datenbank zurück (SCHNITTSTELLEN.md, Grenzen). Was eben geschrieben wurde, geht wieder."""
    for pfad in reversed(geschrieben):
        pfad.unlink(missing_ok=True)


def _posten(db, kennung, einheit, von):
    db.execute("INSERT INTO struktur_posten VALUES (?, ?, ?, 'weiterentwicklung', ?, ?, ?)",
               (kern.neue_id(db, "SP"), kennung, einheit, von, os.environ.get("COASE_RUN", ""), kern.jetzt_iso()))


def besetzung_ist(team, m):
    """Eintrag 049: {Rolle: Agent} der aktiven Umsetzer des Teams, die Rolle aus `profil.rolle`."""
    ist = {}
    for kennung in m["teams"].get(team, {}).get("umsetzung", []):
        daten = m["agents"].get(kennung, {})
        rolle = (daten.get("profil") or {}).get("rolle") if isinstance(daten.get("profil"), dict) else None
        if rolle and daten.get("status") != "archiviert":
            ist.setdefault(rolle, kennung)
    return ist


def offene_rollen(team, m):
    return [r["rolle"] for r in m["teams"].get(team, {}).get("besetzung") or [] if r.get("rolle") not in besetzung_ist(team, m)]


# S-578 (G-57 mit R-3 Teil C-E3, R-3/R-4, Q-Begriff-bauend; Z-40 k8): Rolle und Skills des T-UT als Daten, ohne Rechtewirkung. Ein T-UT ist ein aktiver Agent
# in `umsetzung` seines Teams. Seine Rolle heißt in Code und Modell `bauend`; das optionale Feld `tut_rolle` am Agenten setzt sie, ohne Feld gilt `bauend`.
# Skills sind die vorhandenen `faehigkeiten` (am Agenten zuerst, sonst aus dem Blueprint, wie `_kurz`); eine eigene Skill-Liste gibt es nicht, also keine
# Migration. Kein Werkzeug, kein Verb, kein Recht: Profil, Rechte und Takt lesen diese Werte nicht.
# S-579 (H-13; Z-40 k8): Die Mitwirkung gilt im T-UT als zweite Rolle `mitwirkend`, gesetzt wie `bauend` über das Feld `tut_rolle` am Agenten. Sie gilt nur für
# einen T-UT (aktiv, in `umsetzung` seines Teams), nie für T-PO, T-AM, Stab, Architekt oder Prüfzelle. Auch sie ist Datum ohne Rechtewirkung: Claim, Takt,
# Profil und Rechte lesen sie nicht. Mitwirkende je Story und das Verb, mit dem der T-PO sie setzt, baut diese Story nicht (neues Verb mit Wirkung, OFFEN S-579).
# S-604 (Z36-k9, k9-nurBauend; Z-40 k15): Claim und Takt lesen die Rolle seither, an einer Stelle (`vergabe.baut`): Zur Umsetzung zieht und wird geweckt nur ein
# bauender T-UT. Profil und Rechte lesen sie weiter nicht.
TUT_ROLLE_STANDARD = "bauend"
TUT_ROLLE_MITWIRKEND = "mitwirkend"
TUT_ROLLEN = (TUT_ROLLE_STANDARD, TUT_ROLLE_MITWIRKEND)


def tut_rolle(kennung, m):
    """Rolle des T-UT `kennung`. Verweigert `agent_unbekannt`, `kein_tut` (kein aktiver Agent in `umsetzung` seines Teams) und `tut_rolle_unbekannt`."""
    daten = m["agents"].get(kennung) if isinstance(kennung, str) else None
    if daten is None:
        raise kern.Verweigert("agent_unbekannt", id=kennung if isinstance(kennung, str) else None)
    team = daten.get("team")
    if not team or kennung not in (m["teams"].get(team, {}).get("umsetzung") or []) or daten.get("status") == "archiviert":
        raise kern.Verweigert("kein_tut", id=kennung)
    rolle = daten.get("tut_rolle", TUT_ROLLE_STANDARD)
    if not isinstance(rolle, str) or rolle not in TUT_ROLLEN:
        raise kern.Verweigert("tut_rolle_unbekannt", id=kennung, rolle=rolle if isinstance(rolle, str) else None, erlaubt=list(TUT_ROLLEN))
    return rolle


_rolle_des_tut = tut_rolle  # O166s: im Werkzeug `tut_rolle_setzen` heißt der Parameter `tut_rolle` (Schema) und überdeckt den Namen


# O166 (OPL-166, Basis ba321350): Befund 15.12.: `agent_anlegen` und `_einstellen` nahmen kein `tut_rolle` an, ohne Feld gilt `bauend` (oben); so weckte die
# Vergabe (`takt._freier_ut` → `vergabe.baut`) die reinen Fachprüfer o1-security-3 und -4 zum Bauen.
# k1: `tut_rolle` ist Parameter beim Einstellen (Werkzeug `agent_anlegen`, `./firma team einstellen --tut-rolle`, `agent_anlegen_mensch`), erlaubt sind nur
# die Werte der Plattform (TUT_ROLLEN); jeder andere verweigert `tut_rolle_unbekannt` vor jedem Schreiben.
# k2: Ohne Angabe leitet `rolle_beim_einstellen` deterministisch aus Rechten und Fähigkeiten im Modell ab: Ein Agent ohne das Recht zu ziehen (BAURECHT,
# `kern.recht`) mit Fähigkeiten, die alle Prüf-Fähigkeiten sind (`pruef_faehigkeiten`: die Fähigkeiten der Regeln aus `fachreviews` samt Registern der Firma
# und die allgemeinen `review_faehigkeiten`), wird `mitwirkend`; sonst bleibt `bauend` wie bisher (dann ohne Feld am Agenten). Der Text des Mandats zählt
# nicht (Freitext, nicht deterministisch lesbar). Die Ableitung gilt nur beim Einstellen; den Bestand stellt sie nicht um (k5, OFFEN O166-2).
# Keine Befugnis kommt dazu: Wer einstellt, durfte es schon; die Rolle nimmt nur Weckruf und Claim zur Umsetzung weg (`vergabe.baut`), Rechte und Profil
# bleiben. Ein Verb, das die Rolle eines bestehenden T-UT ändert (k3), baut O166 nicht (neues Verb mit Wirkung, OFFEN O166-1), O166r ebenso nicht (k1).
BAURECHT = "delegate.task.claim"  # das Recht zu ziehen (Blueprints der Bauenden, `kern.recht`; tests/test_c_k15_mitwirkend.py)
# O166r (k4, Befund low „Baurecht trennt nicht“): Ein neuer Agent aus `agent_anlegen` hat keinen Blueprint und `rechte` meist leer, also nie BAURECHT; das
# Recht zu ziehen trennt Prüfer und Bauende darum nur im Modell (Blueprints), nicht beim Einstellen. Das Merkmal, das jeder neue Agent deterministisch trägt,
# ist sein Werkzeugprofil `werkzeuge` (Pflicht beim Einstellen, nur ANLEGBARE_PROFILE): `umsetzung_code` ist das Profil, das committen darf (Bash und Git,
# ROLLEN_PROFIL[True]), also bauen. Wer es trägt, ist nie ein reiner Prüfer, auch mit lauter Prüf-Fähigkeiten. Ein reiner Prüfer hat damit kein Recht zu
# ziehen, kein Profil zum Committen und nur Prüf-Fähigkeiten.
BAU_PROFIL = ROLLEN_PROFIL[True]
TUT_ROLLE_LOCKERT = "tut_rolle_lockert"  # O166r (k3): ein Agent gibt für einen reinen Prüfer `bauend` an


def pruef_faehigkeiten(m):
    """O166 (k2): Fähigkeiten, die nur prüfen: die Fähigkeit jeder gültigen Regel aus `platforms.fachreviews` (mit den Registern der Firma, `kern.modell`)
    und jede `id` aus `platforms.review_faehigkeiten`. Liest nur."""
    import fachreview  # spät: fachreview liest hr nur in `meldung_ohne_pruefer`, hr braucht es erst hier
    allgemeine = (m.get("platforms") or {}).get("review_faehigkeiten") or []
    return fachreview.alle_faehigkeiten(m) | {e["id"] for e in allgemeine if isinstance(e, dict) and isinstance(e.get("id"), str) and e["id"]}


def _committet(daten, m):
    """O166r (k4): Trägt der Agent das Profil zum Committen (BAU_PROFIL)? `werkzeuge` am Agenten zuerst, sonst aus dem Blueprint."""
    return (daten.get("werkzeuge") or kern.blueprint_von(daten, m).get("werkzeuge")) == BAU_PROFIL


def nur_pruefend(daten, m):
    """O166 (k2), O166r (k4): Prüft dieser Agent nur? Ja, wenn er kein BAURECHT hat (Blueprint oder `rechte`, `kern.recht`), nicht das Profil zum Committen
    trägt (BAU_PROFIL, `_committet`) und seine Fähigkeiten (am Agenten zuerst, sonst aus dem Blueprint, wie `tut_skills`) nicht leer und alle aus
    `pruef_faehigkeiten` sind. Im Zweifel nein: ohne Fähigkeiten, mit einer anderen Fähigkeit oder einem Wert, der keine Liste von Texten ist, bleibt es beim
    Standard `bauend`."""
    if not isinstance(daten, dict) or kern.recht(daten, BAURECHT, m) or _committet(daten, m):
        return False
    faehigkeiten = daten.get("faehigkeiten") or kern.blueprint_von(daten, m).get("faehigkeiten") or []
    if not isinstance(faehigkeiten, list) or not faehigkeiten:
        return False
    pruefend = pruef_faehigkeiten(m)
    return all(isinstance(f, str) and f in pruefend for f in faehigkeiten)


def _tut_rolle_pruefen(tut_rolle):
    """O166 (k1): '' ohne Angabe (auch None), sonst der angegebene Wert aus TUT_ROLLEN; jeder andere verweigert `tut_rolle_unbekannt` mit `erlaubt`."""
    if tut_rolle is None or tut_rolle == "":
        return ""
    if not isinstance(tut_rolle, str) or tut_rolle not in TUT_ROLLEN:
        raise kern.Verweigert("tut_rolle_unbekannt", rolle=tut_rolle if isinstance(tut_rolle, str) else None, erlaubt=list(TUT_ROLLEN))
    return tut_rolle


def rolle_beim_einstellen(tut_rolle, daten, m):
    """O166 (k1, k2): (Rolle, ins Feld schreiben?) für einen neuen T-UT. Mit Angabe gilt sie (geprüft wie `_tut_rolle_pruefen`); ohne Angabe `mitwirkend`,
    wenn `nur_pruefend`, sonst `bauend`, das dann wie bisher ohne Feld bleibt."""
    angegeben = _tut_rolle_pruefen(tut_rolle)
    if angegeben:
        return angegeben, True
    if nur_pruefend(daten, m):
        return TUT_ROLLE_MITWIRKEND, True
    return TUT_ROLLE_STANDARD, False


def tut_skills(kennung, m):
    """Skills des T-UT `kennung`: seine `faehigkeiten`, ohne Dubletten. Verweigert wie `tut_rolle` und `skills_ungueltig` (keine Liste nicht leerer Texte)."""
    tut_rolle(kennung, m)
    daten = m["agents"][kennung]
    skills = daten.get("faehigkeiten") or kern.blueprint_von(daten, m).get("faehigkeiten") or []
    if not isinstance(skills, list) or not all(isinstance(s, str) and s.strip() for s in skills):
        raise kern.Verweigert("skills_ungueltig", id=kennung)
    return list(dict.fromkeys(skills))


def tut(team, m):
    """Der T-UT eines Teams: je aktivem Agenten in `umsetzung` {agent, rolle, skills}, in der Reihenfolge des Modells. Verweigert `team_unbekannt`."""
    daten = m["teams"].get(team) if isinstance(team, str) else None
    if daten is None:
        raise kern.Verweigert("team_unbekannt", id=team if isinstance(team, str) else None)
    mitglieder = [k for k in daten.get("umsetzung") or [] if (m["agents"].get(k) or {}).get("status") != "archiviert"]
    return [{"agent": k, "rolle": tut_rolle(k, m), "skills": tut_skills(k, m)} for k in mitglieder]


# S-580 (D-13; Z-40 k8, nach H-13/S-579): Das Kapazitätsmodell kennt die Mitwirkung. Bisher gab es nur Sprints, `etappe_voll` und `max_parallel`, kein
# Modell je T-UT. `tut_kapazitaet` rechnet je T-UT eines Teams die Stories, die er hält (`claim_agent`, Status nicht verworfen), als gebaut und die, an denen
# er mitwirkt, als mitgewirkt (Nachbesserung unten). Das Gewicht je Rolle ist Datum des Gründers (`platforms.tut_kapazitaet_gewicht`,
# {bauend: Zahl, mitwirkend: Zahl}), ausgeliefert ohne Wert. Ohne Wert gibt es nur die Anzeige (Zahlen, `last` None); auch mit Wert sperrt nichts:
# Einplanen, Ziehen, Claim, Takt und Rechte lesen die Rechnung nicht (`sperre` immer False). Kein Werkzeug, kein Verb, kein Recht, keine Migration.
# Nachbesserung S-580 (Befund 1): Seit S-604 zieht nur ein bauender T-UT (`vergabe.baut`); ein Claim ist also immer Bauen. Eine gehaltene Story zählt darum als
# gebaut, gleich welche Rolle der Halter heute hat (bisher zählte ein Altclaim nach einem Rollenwechsel rückwirkend als mitgewirkt, und eine echte Mitwirkung
# erschien nie). Die Mitwirkung je Story nennt der Aufrufer (`mitwirkung`, {Story: [T-UT]}); eine Quelle dafür hat die Plattform nicht (OFFEN S-579, S-580).
# Ohne Angabe ist sie nicht erfasst (`mitwirkung_erfasst` False, mitgewirkt 0). Gewichtet wird je Beitrag: gebaut mit dem Gewicht `bauend`, mitgewirkt mit
# dem Gewicht `mitwirkend`.
KAPAZITAET_GEWICHT = "tut_kapazitaet_gewicht"


def kapazitaet_gewichte(m):
    """{Rolle: Gewicht oder None} aus `platforms.tut_kapazitaet_gewicht`. Ohne Eintrag hat keine Rolle einen Wert. Verweigert `kapazitaet_gewicht_ungueltig`:
    kein Objekt, eine Rolle außerhalb von TUT_ROLLEN oder ein Wert, der keine endliche Zahl über 0 ist (None heißt: diese Rolle ohne Wert)."""
    roh = (m.get("platforms") or {}).get(KAPAZITAET_GEWICHT)
    if roh is None:
        return {r: None for r in TUT_ROLLEN}
    if not isinstance(roh, dict) or not all(isinstance(r, str) and r in TUT_ROLLEN for r in roh):
        raise kern.Verweigert("kapazitaet_gewicht_ungueltig", erlaubt=list(TUT_ROLLEN))
    for rolle, wert in roh.items():
        if wert is not None and (isinstance(wert, bool) or not isinstance(wert, (int, float)) or not math.isfinite(wert) or wert <= 0):
            raise kern.Verweigert("kapazitaet_gewicht_ungueltig", rolle=rolle, erlaubt=list(TUT_ROLLEN))
    return {r: roh.get(r) for r in TUT_ROLLEN}


def _story_felder(story):
    try:
        return story["id"], story["team"], story["status"], story["claim_agent"]
    except (KeyError, IndexError, TypeError):
        raise kern.Verweigert("stories_ungueltig", felder=["id", "team", "status", "claim_agent"])


def _mitwirkung_pruefen(mitwirkung):
    """Nachbesserung S-580 (Befund 1): None (nicht erfasst) oder {Story-Kennung: Liste oder Tupel von Agentenkennungen}. Verweigert `mitwirkung_ungueltig`."""
    if mitwirkung is None:
        return {}
    if not isinstance(mitwirkung, dict) or not all(
            isinstance(s, str) and s.strip() and isinstance(wer, (list, tuple)) and all(isinstance(a, str) and a.strip() for a in wer)
            for s, wer in mitwirkung.items()):
        raise kern.Verweigert("mitwirkung_ungueltig", erwartet="{Story: [T-UT]}")
    return {s: set(wer) for s, wer in mitwirkung.items()}


def _last(gebaut, mitgewirkt, gewichte):
    """Last eines T-UT: gebaut mal Gewicht `bauend` plus mitgewirkt mal Gewicht `mitwirkend`. None ohne jeden Wert oder wenn einem gezählten Beitrag der Wert fehlt."""
    g_bau, g_mit = gewichte[TUT_ROLLE_STANDARD], gewichte[TUT_ROLLE_MITWIRKEND]
    if (g_bau is None and g_mit is None) or (gebaut and g_bau is None) or (mitgewirkt and g_mit is None):
        return None
    return gebaut * (g_bau or 0) + mitgewirkt * (g_mit or 0)


def tut_kapazitaet(team, m, stories, mitwirkung=None):
    """Kapazität des T-UT von `team` aus `stories` (Liste von Zeilen oder Objekten mit id, team, status, claim_agent; der Aufrufer wählt den Ausschnitt, etwa eine
    Etappe) und `mitwirkung` ({Story: [T-UT]}, None: nicht erfasst). Je T-UT {agent, rolle, gebaut, mitgewirkt, stories, last}: gebaut sind die Stories, die er
    hält (ein Claim ist seit S-604 immer Bauen, darum unabhängig von seiner heutigen Rolle), mitgewirkt die, an denen er laut `mitwirkung` mitwirkt und die er
    nicht hält; `stories` ist die Summe. Dazu `gebaut` und `mitgewirkt` des Teams, `mitwirkung_erfasst`, `gewicht` je Rolle, `last` (Summe der Lasten, None,
    sobald einem T-UT der Wert fehlt) und `sperre` (immer False). Jede Story zählt je T-UT einmal; verworfene und fremde Stories zählen nicht, ebenso Halter und
    Mitwirkende, die kein T-UT des Teams sind, und Mitwirkung an Stories außerhalb des Ausschnitts. Verweigert wie `tut`, dazu `stories_ungueltig`,
    `mitwirkung_ungueltig` und `kapazitaet_gewicht_ungueltig`."""
    mitglieder = tut(team, m)
    gewichte = kapazitaet_gewichte(m)
    if not isinstance(stories, (list, tuple)):
        raise kern.Verweigert("stories_ungueltig", felder=["id", "team", "status", "claim_agent"])
    beteiligt = _mitwirkung_pruefen(mitwirkung)
    gebaut = {e["agent"]: set() for e in mitglieder}
    mitgewirkt = {e["agent"]: set() for e in mitglieder}
    halter_je_story = {}
    for story in stories:
        kennung, story_team, status, halter = _story_felder(story)
        if story_team == team and status != "verworfen":
            halter_je_story.setdefault(kennung, set()).add(halter)
            if halter in gebaut:
                gebaut[halter].add(kennung)
    for kennung, halter in halter_je_story.items():
        for agent in beteiligt.get(kennung, ()):
            if agent in mitgewirkt and agent not in halter:
                mitgewirkt[agent].add(kennung)
    zeilen = []
    for eintrag in mitglieder:
        bau, mit = len(gebaut[eintrag["agent"]]), len(mitgewirkt[eintrag["agent"]])
        zeilen.append({"agent": eintrag["agent"], "rolle": eintrag["rolle"], "gebaut": bau, "mitgewirkt": mit, "stories": bau + mit,
                       "last": _last(bau, mit, gewichte)})
    lasten = [z["last"] for z in zeilen]
    ohne_wert = None in lasten or all(g is None for g in gewichte.values())
    return {
        "team": team, "tut": zeilen,
        "gebaut": sum(z["gebaut"] for z in zeilen), "mitgewirkt": sum(z["mitgewirkt"] for z in zeilen), "mitwirkung_erfasst": mitwirkung is not None,
        "gewicht": gewichte, "last": None if ohne_wert else sum(lasten), "sperre": False,
    }


def _besetzung_pruefen(team, m, profil_angaben, werkzeuge, faehigkeiten):
    """Eintrag 049: In ein Team mit Besetzung nur in eine offene Rolle, mit ihren Fähigkeiten und dem Profil, das zu `committet` passt."""
    soll = m["teams"][team].get("besetzung")
    if not soll:
        return
    rolle = str((profil_angaben or {}).get("rolle") or "").strip() if isinstance(profil_angaben, dict) else ""
    if not rolle:
        raise kern.Verweigert("rolle_fehlt", erlaubt=offene_rollen(team, m))
    passend = next((r for r in soll if r.get("rolle") == rolle), None)
    if passend is None:
        raise kern.Verweigert("rolle_nicht_im_team", erlaubt=[r.get("rolle") for r in soll])
    if rolle in besetzung_ist(team, m):
        raise kern.Verweigert("rolle_besetzt", agent=besetzung_ist(team, m)[rolle], offen=offene_rollen(team, m))
    fehlt = [f for f in passend.get("faehigkeiten") or [] if f not in (faehigkeiten or [])]
    if fehlt:
        raise kern.Verweigert("faehigkeiten_fehlen", fehlt=fehlt)
    if werkzeuge != ROLLEN_PROFIL[bool(passend.get("committet"))]:
        raise kern.Verweigert("profil_passt_nicht_zur_rolle", erwartet=ROLLEN_PROFIL[bool(passend.get("committet"))])


def _agent_frei(id, m):
    """Prüfung zu 049: vor und nach `BEGIN IMMEDIATE` (`_einstellen`, `_team_gruenden`). Zwei Läufe, die gleichzeitig prüfen, sähen sonst beide eine freie Kennung."""
    if id in m["agents"] or (kern.overlay_ordner() / f"{id}.json").exists():
        raise kern.Verweigert("id_vergeben", id=id)


def _team_platz(team, m, profil_angaben, werkzeuge, faehigkeiten):
    if len(m["teams"][team].get("umsetzung", [])) >= UT_GRENZE:
        raise kern.Verweigert("ut_grenze", hoechstens=UT_GRENZE)
    _besetzung_pruefen(team, m, profil_angaben, werkzeuge, faehigkeiten)


def _einstellen(m, akteur, wer, id, einheit, mandat_text, profil_angaben, werkzeuge, zweck, team, modell, rechte, faehigkeiten, *, tut_rolle="", vorab=None,
                danach=None):
    """Kern von `agent_anlegen` (`wer` ist der Agent) und `agent_anlegen_mensch` (`wer` None: Gruender oder das Sparring, ohne Erbauer-Einheit, Erbauer-Plattformen,
    Erbauer-Rechte und Topf). `akteur` steht als Erbauer im Overlay, im Posten und in der Kette.
    Prüfung zu 049: Kennung, Grenze und Besetzung werden in der Transaktion mit dem frischen Modell noch einmal geprüft; die Rolle steht ohne Rand im Profil.
    S-724 (Nachbesserung, Befund 2): `vorab(db)` und `danach(db, ergebnis)` wie bei `_team_gruenden`, nur vom Werkzeugschritt `werkzeugschritt.agent_anlegen`.
    O166 (k1, k2): `tut_rolle` wie `rolle_beim_einstellen`; steht die Rolle im Feld, nennen sie Overlay, Antwort und Kette (`tut_rolle`)."""
    eigene = _erbauer_einheit(wer, m) if wer else None
    _tut_rolle_pruefen(tut_rolle)  # O166 (k1): vor jeder anderen Prüfung, die schreiben könnte
    if not isinstance(id, str) or not kern.KENNUNG_FORM.fullmatch(id):  # 0.14.0: dieselbe Form, an der `kern.agent_aus_umgebung` einen Agenten erkennt (höchstens 64 Zeichen)
        raise kern.Verweigert("id_ungueltig")
    if profile.name_reserviert(id):
        raise kern.Verweigert("id_reserviert")  # Eine Agentendatei `general-purpose` überdeckte den eingebauten Typ samt Modell.
    if id in m["agents"]:
        raise kern.Verweigert("id_vergeben")
    kern.pflicht(mandat_text=mandat_text, zweck=zweck, team=team)  # Richtung Gruender (2026-11-02): Niemand wird ohne Team eingestellt.
    if not profil_angaben:
        raise kern.Verweigert("profil_fehlt")
    if isinstance(profil_angaben, dict) and isinstance(profil_angaben.get("rolle"), str):
        profil_angaben = {**profil_angaben, "rolle": profil_angaben["rolle"].strip()}  # sonst bliebe „Texte“ offen, obwohl „Texte “ besetzt ist
    if einheit not in m["units"]:
        raise kern.Verweigert("einheit_unbekannt")
    if eigene and einheit != eigene:
        raise kern.Verweigert("ausserhalb_einheit")
    if werkzeuge not in ANLEGBARE_PROFILE:
        raise kern.Verweigert("profil_nicht_anlegbar", erlaubt=list(ANLEGBARE_PROFILE))
    if wer:
        fehlend = set(profile.plattformen(werkzeuge)) - set(profile.plattformen(kern.profil_von(wer, m)))
        if fehlend:
            raise kern.Verweigert("mehr_plattformen_als_erbauer", plattformen=sorted(fehlend))
    rechte = rechte or []
    ueberschuss = set(rechte) - (_rechte_des_erbauers(wer, m) if wer else set())
    if ueberschuss:
        raise kern.Verweigert("mehr_rechte_als_erbauer", rechte=sorted(ueberschuss))
    reserviert = [r for r in rechte if kern.ist_reserviert(r, m=m)]
    if reserviert:
        raise kern.Verweigert("recht_reserviert", rechte=reserviert)
    vorlagen = {recht for bp in m["blueprints"].values() for recht in bp.get("autonom") or []}
    ohne = sorted(set(rechte) - vorlagen)
    if ohne:  # S-721 (A-k5, Z. 444): ein Recht, das keine Vorlage hat
        raise kern.Verweigert("recht_ohne_vorlage", rechte=ohne)
    gepinnt = m["platforms"].get("modelle_gepinnt") or []
    if gepinnt and modell not in gepinnt:
        raise kern.Verweigert("modell_nicht_gepinnt", modell=modell)
    if m["teams"].get(team, {}).get("unit") != einheit:
        raise kern.Verweigert("team_nicht_in_einheit")
    _auftrag_des_architekten(wer, team)
    _team_platz(team, m, profil_angaben, werkzeuge, faehigkeiten)
    if wer and controlling.rest_im_topf(einheit, "weiterentwicklung")["rest_eur"] <= 0:
        raise kern.Verweigert("budget", topf="weiterentwicklung")
    daten = {
        "id": id, "team": team, "unit": einheit, "chain_link": "K4", "status": "aktiv", "identity": f"lokal:{id}", "responsible_human": "Gruender",
        "mandat_text": _sauber(mandat_text), "zweck": _sauber(zweck), "profil": _sauber(profil_angaben), "werkzeuge": werkzeuge, "modell": modell, "rechte": rechte,
        "faehigkeiten": faehigkeiten or [], "erbauer": akteur, "erstellt": kern.jetzt_iso(),
    }
    rolle, mit_feld = rolle_beim_einstellen(tut_rolle, daten, m)  # O166 (k1, k2): Angabe oder Ableitung aus Rechten und Fähigkeiten
    if wer and rolle == TUT_ROLLE_STANDARD and mit_feld and nur_pruefend(daten, m):
        # O166r (k3): Ein Agent (Werkzeug `agent_anlegen`, auch der Werkzeugschritt) lockert die Ableitung nicht: für einen reinen Prüfer nur `mitwirkend`.
        # Gruender und das Sparring (`wer` None) dürfen weiter überstimmen. Vor jedem Schreiben.
        raise kern.Verweigert(TUT_ROLLE_LOCKERT, rolle=rolle, abgeleitet=TUT_ROLLE_MITWIRKEND, erlaubt=[TUT_ROLLE_MITWIRKEND])
    if mit_feld:
        daten["tut_rolle"] = rolle
    geschrieben = []
    ergebnis = {"id": id, "status": "aktiv", "topf": "weiterentwicklung", **({"tut_rolle": rolle} if mit_feld else {})}
    try:
        with kern.transaktion() as db:
            if vorab is not None:
                vorab(db)
            frisch = kern.modell()
            _agent_frei(id, frisch)
            _team_platz(team, frisch, profil_angaben, werkzeuge, faehigkeiten)
            _posten(db, id, einheit, akteur)
            _agent_schreiben(daten, m, geschrieben)
            kern.nachweis("hr.agent_anlegen", {"id": id, "einheit": einheit, "team": team, "werkzeuge": werkzeuge, "topf": "weiterentwicklung",
                                               **({"tut_rolle": rolle} if mit_feld else {})}, akteur=akteur, db=db)
            if danach is not None:
                danach(db, ergebnis)
    except BaseException:
        _entfernen(geschrieben)
        raise
    return ergebnis


@kern.werkzeug(
    "Agent einstellen (N17): nur Einheiten-Tandem oder Architekt (im Lauf nur in ein Team aus `strukturen` seines Auftrags), im Budget Weiterentwicklung, immer in ein "
    "bestehendes Team der Einheit. Mandatstext und Profil Pflicht. "
    "werkzeuge: umsetzung_code oder umsetzung_text. rechte nur Teilmenge des Erbauers. UT höchstens sieben. Schreibt das Overlay, die Agentendatei und die MCP-Datei. "
    "Hat das Team eine Besetzung (Eintrag 049, `teams_liste`), nur in eine offene Rolle: profil_angaben.rolle, die Fähigkeiten der Rolle in faehigkeiten, "
    "werkzeuge umsetzung_code, wenn die Rolle committet, sonst umsetzung_text. "
    "O166: tut_rolle bauend oder mitwirkend (sonst tut_rolle_unbekannt); ohne Angabe wird mitwirkend, wer nur prüft (kein Recht zu ziehen, nicht "
    "umsetzung_code, nur Fähigkeiten aus den Fachreviews), sonst bauend; für ihn verweigert bauend (tut_rolle_lockert). Mitwirkende werden nie zur "
    "Umsetzung geweckt und ziehen nicht."
)
def agent_anlegen(id: str, einheit: str, mandat_text: str, profil_angaben: dict, werkzeuge: str, zweck: str, team: str, modell: str = "claude-sonnet-5-6", rechte: list = None, faehigkeiten: list = None,
                  tut_rolle: str = ""):
    m = kern.modell()
    wer = kern.ich(m)
    return _einstellen(m, wer["id"], wer, id, einheit, mandat_text, profil_angaben, werkzeuge, zweck, team, modell, rechte, faehigkeiten, tut_rolle=tut_rolle)


def _rollen_pruefen(besetzung):
    """Eintrag 049: 1 bis UT_GRENZE Rollen {rolle, faehigkeiten, committet}, Rollen eindeutig, je Rolle mindestens eine Fähigkeit (Name wie `prueflauf.NAME`)."""
    if not isinstance(besetzung, list) or not besetzung:
        raise kern.Verweigert("besetzung_fehlt")
    rollen = []
    for eintrag in besetzung:
        rolle = eintrag.get("rolle") if isinstance(eintrag, dict) else None
        if not isinstance(rolle, str) or not rolle.strip():
            raise kern.Verweigert("besetzung_ungueltig", feld="rolle", rolle=rolle if isinstance(rolle, str) else None)
        faehigkeiten = eintrag.get("faehigkeiten")
        if not isinstance(faehigkeiten, list) or not faehigkeiten or not all(isinstance(f, str) for f in faehigkeiten):
            raise kern.Verweigert("besetzung_ungueltig", feld="faehigkeiten", rolle=rolle)
        if not isinstance(eintrag.get("committet"), bool):
            raise kern.Verweigert("besetzung_ungueltig", feld="committet", rolle=rolle)
        rollen.append({"rolle": _sauber(rolle.strip()), "faehigkeiten": list(dict.fromkeys(faehigkeiten)), "committet": eintrag["committet"]})
    namen = [r["rolle"] for r in rollen]
    if len(set(namen)) != len(namen):
        raise kern.Verweigert("rolle_doppelt", rollen=sorted({n for n in namen if namen.count(n) > 1}))
    if len(rollen) > UT_GRENZE:
        raise kern.Verweigert("besetzung_zu_gross", hoechstens=UT_GRENZE)
    _faehigkeiten_pruefen([f for r in rollen for f in r["faehigkeiten"]])
    return rollen


def _faehigkeiten_pruefen(faehigkeiten):
    falsch = [f for f in faehigkeiten if not isinstance(f, str) or not prueflauf.NAME.fullmatch(f)]
    if falsch:
        raise kern.Verweigert("faehigkeit_ungueltig", faehigkeiten=[f if isinstance(f, str) else None for f in falsch])
    return list(dict.fromkeys(faehigkeiten))


def _team_frei(id, m):
    if id in m["teams"] or (kern.overlay_teams_ordner() / f"{id}.json").exists():
        raise kern.Verweigert("team_vergeben")


def _teams_grenze(einheit, m):
    laufend = [t for t, d in m["teams"].items() if d.get("unit") == einheit and d.get("quelle") == "laufzeit" and d.get("status") != "aufgeloest"]
    if len(laufend) >= TEAMS_LAUFZEIT_MAX:
        raise kern.Verweigert("teams_grenze", hoechstens=TEAMS_LAUFZEIT_MAX, teams=sorted(laufend))


def _produkte_pruefen(produkte, m):
    """Prüfung zu 049: Ein Produkt des Teams muss es geben (Zeile im Modell oder Register, `integration.bekannte_produkte`). Ein Tippfehler sperrte sonst jeden
    Arbeitsbaum des Teams (`produkt_nicht_im_team`), ohne dass `./firma pruefen` es merkt."""
    import integration  # integration braucht hr nicht, aber erst hier
    produkte = produkte or []
    if not isinstance(produkte, list) or not all(isinstance(p, str) and prueflauf.NAME.fullmatch(p) for p in produkte):
        raise kern.Verweigert("produkt_ungueltig")
    bekannt = integration.bekannte_produkte(m)
    unbekannt = [p for p in produkte if p not in bekannt]
    if unbekannt:
        raise kern.Verweigert("produkt_unbekannt", produkte=unbekannt, erlaubt=sorted(bekannt))
    return list(dict.fromkeys(produkte))


def _produkte_aus_geruest_pruefen(produkte, einheit, m):
    """Eintrag 052 (B-K10): Auf dem Weg eines Agenten nennt ein neues Team ein Produkt aus dem Gerüst (etwa organisation) nur, wenn seine Einheit schon ein Team
    hat, das dieses Produkt nennt. Sonst gründete ein Tandem einer anderen Einheit ein Team mit Arbeitsbaum in der Kopie des Gerüsts. Der Weg eines Menschen bleibt frei."""
    import integration
    eigene = {p for t in m["teams"].values() if t.get("unit") == einheit and isinstance(t.get("produkte"), list) for p in t["produkte"]}
    fremd = sorted(p for p in produkte if p in integration.produkte_aus_geruest(m) and p not in eigene)
    if fremd:
        raise kern.Verweigert("produkt_aus_geruest_fremd", produkte=fremd)


def _team_gruenden(m, akteur, wer, id, einheit, zweck, mandat_text, besetzung, am_faehigkeiten, produkte, *, vorab=None, danach=None):
    """Kern von `team_anlegen` (`wer` ist der Agent) und `team_anlegen_mensch` (`wer` None: ohne Erbauer-Grenzen, Topf und Grenze je Einheit).
    T-PO und T-AM bekommen die Rolle aus dem Blueprint des Repos und keine freien Rechte; die Team-Datei wird zuletzt geschrieben.
    S-724 (Nachbesserung, Befund 2): `vorab(db)` und `danach(db, ergebnis)` gibt nur der Werkzeugschritt des Architekten mit (`werkzeugschritt.team_anlegen`):
    `vorab` prüft unter der Sperre der Transaktion vor dem Schreiben, `danach` schreibt den Nachweis des Schritts in derselben Transaktion."""
    eigene = _erbauer_einheit(wer, m) if wer else None
    if eigene and einheit != eigene:
        raise kern.Verweigert("ausserhalb_einheit")
    if einheit not in m["units"]:
        raise kern.Verweigert("einheit_unbekannt")
    if not isinstance(id, str) or not re.fullmatch(re.escape(einheit) + r"[0-9]{1,2}", id):
        raise kern.Verweigert("team_id_ungueltig", erwartet=f"{einheit} und eine oder zwei Ziffern, etwa {einheit}2")
    _team_frei(id, m)
    kern.pflicht(zweck=zweck, mandat_text=mandat_text)
    rollen = _rollen_pruefen(besetzung)
    am_extra = _faehigkeiten_pruefen(am_faehigkeiten or [])
    produkte = _produkte_pruefen(produkte, m)
    if wer:
        _produkte_aus_geruest_pruefen(produkte, einheit, m)
        _auftrag_des_architekten(wer, id)
    kennungen = {art: f"{id.lower()}-{'po' if art == 'po' else 'teamcoach'}" for art in TEAM_BLUEPRINTS}
    for kennung in kennungen.values():
        if profile.name_reserviert(kennung):
            raise kern.Verweigert("id_reserviert", id=kennung)
        _agent_frei(kennung, m)
    blueprints = {art: m["blueprints"].get(bp) for art, (bp, _, _) in TEAM_BLUEPRINTS.items()}
    if not all(blueprints.values()):
        raise kern.Verweigert("blueprint_fehlt", blueprints=[TEAM_BLUEPRINTS[a][0] for a, bp in blueprints.items() if not bp])
    if wer:
        fehlend = {p for bp in blueprints.values() for p in profile.plattformen(bp["werkzeuge"])} - set(profile.plattformen(kern.profil_von(wer, m)))
        if fehlend:
            raise kern.Verweigert("mehr_plattformen_als_erbauer", plattformen=sorted(fehlend))
        if controlling.rest_im_topf(einheit, "weiterentwicklung")["rest_eur"] <= 0:
            raise kern.Verweigert("budget", topf="weiterentwicklung")
        _teams_grenze(einheit, m)
    jetzt, zweck, mandat_text = kern.jetzt_iso(), _sauber(zweck), _sauber(mandat_text)
    agenten = []
    for art, (bp_id, kette, rolle) in TEAM_BLUEPRINTS.items():
        kennung = kennungen[art]
        daten = {
            "id": kennung, "blueprint": f"{bp_id}@{blueprints[art].get('version')}", "team": id, "unit": einheit, "chain_link": kette, "status": "aktiv",
            "identity": f"lokal:{kennung}", "responsible_human": "Gruender", "mandat_text": mandat_text, "zweck": f"{rolle} von Team {id}: {zweck}",
            "profil": {"rolle": rolle, "verortung": f"{einheit}/{id}/{kette}"}, "erbauer": akteur, "erstellt": jetzt,
        }
        if art == "am" and am_extra:  # Vereinigt mit dem Blueprint: `fachreview.kann` liest das Feld am Agenten zuerst.
            daten["faehigkeiten"] = list(dict.fromkeys([*(blueprints[art].get("faehigkeiten") or []), *am_extra]))
        agenten.append(daten)
    team = {"id": id, "unit": einheit, "zweck": zweck, "mandat_text": mandat_text, "po_agent": kennungen["po"], "teamcoach_agent": kennungen["am"], "umsetzung": [],
            "besetzung": rollen, "status": "aktiv", "erbauer": akteur, "erstellt": jetzt, "quelle": "laufzeit", **({"produkte": produkte} if produkte else {})}
    geschrieben = []
    ergebnis = {"id": id, "einheit": einheit, "po": kennungen["po"], "am": kennungen["am"], "rollen": [r["rolle"] for r in rollen],
                "offen": [r["rolle"] for r in rollen]}
    try:
        with kern.transaktion() as db:
            if vorab is not None:
                vorab(db)
            frisch = kern.modell()  # Prüfung zu 049: Eine zweite Gründung derselben Kennung, die vor uns geprüft hat, kommt hier nicht mehr durch.
            _team_frei(id, frisch)
            for kennung in kennungen.values():
                _agent_frei(kennung, frisch)
            if wer:
                _teams_grenze(einheit, frisch)
            for daten in agenten:
                _posten(db, daten["id"], einheit, akteur)
                _agent_schreiben(daten, m, geschrieben)
            datei = kern.overlay_teams_ordner() / f"{id}.json"
            kern.json_schreiben(datei, team)
            geschrieben.append(datei)
            kern.nachweis("hr.team_anlegen", {"id": id, "einheit": einheit, "po": kennungen["po"], "am": kennungen["am"], "rollen": [r["rolle"] for r in rollen]},
                          akteur=akteur, db=db)
            if danach is not None:
                danach(db, ergebnis)
    except BaseException:
        _entfernen(geschrieben)
        raise
    return ergebnis


@kern.werkzeug(
    "Team gründen (Eintrag 049): nur Einheiten-Tandem (eigene Einheit) oder Architekt (im Lauf nur ein Team aus `strukturen` seines Auftrags), im Budget "
    "Weiterentwicklung, höchstens drei Teams aus dem Laufbetrieb je Einheit. "
    "id: Einheit und eine oder zwei Ziffern, etwa M2. besetzung: 1 bis 7 Rollen [{rolle, faehigkeiten, committet}], committet true heißt umsetzung_code. "
    "Legt T-PO (<id>-po, Blueprint team-po) und T-AM (<id>-teamcoach, team-teamcoach) mit dem Mandatstext an, am_faehigkeiten gibt dem T-AM weitere Fähigkeiten. "
    "produkte: die Produkte, in denen das Team arbeitet (optional, nur bekannte). Die Umsetzer stellst du danach mit agent_anlegen je offener Rolle ein."
)
def team_anlegen(id: str, einheit: str, zweck: str, mandat_text: str, besetzung: list, am_faehigkeiten: list = None, produkte: list = None):
    m = kern.modell()
    wer = kern.ich(m)
    return _team_gruenden(m, wer["id"], wer, id, einheit, zweck, mandat_text, besetzung, am_faehigkeiten, produkte)


@kern.werkzeug("Teams mit Quelle (modell oder laufzeit, Eintrag 049), T-PO, T-AM, Umsetzern, Produkten, Besetzung im Soll (`besetzung`) und Ist (`ist`, Rolle zu Agent) "
               "und offenen Rollen. Filter einheit.", liest=True)
def teams_liste(einheit: str = ""):
    m = kern.modell()
    kern.ich(m)
    ergebnis = []
    for kennung, team in sorted(m["teams"].items()):
        if einheit and team.get("unit") != einheit:
            continue
        ergebnis.append({"id": kennung, "einheit": team.get("unit"), "quelle": team.get("quelle") or "modell", "zweck": team.get("zweck"), "status": team.get("status"),
                         "po": team.get("po_agent"), "am": team.get("teamcoach_agent"), "umsetzung": team.get("umsetzung", []), "produkte": team.get("produkte") or [],
                         "besetzung": team.get("besetzung") or [], "ist": besetzung_ist(kennung, m) if team.get("besetzung") else {}, "offen": offene_rollen(kennung, m)})
    return {"teams": ergebnis, "anzahl": len(ergebnis)}


@kern.werkzeug("Agent archivieren: nur Einheiten-Tandem (eigene Einheit) oder Architekt. Nie Stab, Architekt, Tandems, PO und AM eines Teams, nie sich selbst.")
def agent_archivieren(id: str, grund: str):
    m = kern.modell()
    wer = kern.ich(m)
    eigene = _erbauer_einheit(wer, m)
    kern.pflicht(grund=grund)
    daten = kern.agent(id, m)
    if id == wer["id"]:
        raise kern.Verweigert("nicht_sich_selbst")
    fuehrung = kern.ist_stab(id) or kern.ist_architekt(id) or kern.einheit_des_tandems(id, m) is not None
    team = daten.get("team")
    if fuehrung or (team and (kern.ist_team_po(id, team, m) or kern.ist_team_am(id, team, m))):
        raise kern.Verweigert("rolle_nicht_archivierbar")
    if eigene and daten.get("unit") != eigene:
        raise kern.Verweigert("ausserhalb_einheit")
    pfad = kern.overlay_ordner() / f"{id}.json"
    ueber = json.loads(pfad.read_text(encoding="utf-8")) if pfad.exists() else {"id": id}
    ueber.update(status="archiviert", archiviert_von=wer["id"], archiviert_am=kern.jetzt_iso(), archiviert_grund=grund)
    with kern.transaktion() as db:
        kern.json_schreiben(pfad, ueber)
        (kern.agenten_ordner() / f"{id}.md").unlink(missing_ok=True)
        (kern.laufzeit() / "mcp" / f"{id}.json").unlink(missing_ok=True)  # Eintrag 049: wie beim Erzeugen, Archivierte haben keine MCP-Datei
        kern.nachweis("hr.agent_archivieren", {"id": id, "grund": grund}, db=db)
    return {"id": id, "status": "archiviert"}


# O166s (OPL-166, Basis umbau/umzug-O166r; Rahmen des Gründers 03.12.: neue Befugnisse nur wirkungslos ausgeliefert, hinter einem Schalter, der ohne Wert
# aus ist und den nur der Gründer im eigenen Terminal setzt): Verb des E-PO, das die `tut_rolle` eines bestehenden T-UT seiner Einheit ändert (O166-1,
# O166r-1). Schalter `backlog.TUT_ROLLE_SCHALTER` (`tut_rolle_setzen`, Tabelle `k9_schalter`, Muster S-459): ohne Zeile aus, setzen nur
# `backlog.k9_einschalten_mensch('gruender', 'tut_rolle_setzen', grund)` (`handlung_weg.nur_gruender_terminal`); kein Werkzeug, keine Konfiguration, keine
# Vollmacht, kein Dauerauftrag, kein Takt schaltet ihn ein. Aus verweigert das Verb `tut_rolle_setzen_aus` gleich nach der Identität, vor jeder anderen
# Prüfung, ohne Wirkung. An: nur der E-PO (`units.<E>.tandem.po_agent`), nur für einen T-UT seiner Einheit (`hr.tut_rolle`, sonst `ausserhalb_einheit`),
# nur die Werte aus TUT_ROLLEN. `bauend` nur mit Baurecht, dasselbe Merkmal wie O166r (k4): Werkzeugprofil BAU_PROFIL (`_committet`); sonst
# `tut_rolle_lockert`, die Rolle bleibt. Overlay und Kettenzeile `hr.tut_rolle_setzen` (wer, was, wann, wie aus `kern.nachweis`) entstehen nur zusammen: in
# einer Transaktion, die Kettenzeile als Letztes (Vertrag von `kern.nachweis`); scheitert eins, bleibt das alte Overlay und keine DECIDED-Zeile. Profil,
# Rechte und Agentendatei bleiben; die Rolle liest nur `vergabe.baut` (Weckruf und Claim zur Umsetzung).
TUT_ROLLE_SETZEN_AUS = "tut_rolle_setzen_aus"
# O166t (OPL-166, Nachbesserung O166s nach blinder Prüfung, BEFUNDE-O166s.json): k1 „nie Wirkung ohne Spur“: Die Kettenzeile `hr.tut_rolle_setzen` (DECIDED)
# ist geschrieben und committet, bevor `kern.json_schreiben` das Overlay per os.replace ersetzt. Scheitert das Schreiben danach, verweigert das Verb
# `tut_rolle_overlay_gescheitert` (REFUSED-Zeile hinter der DECIDED-Zeile), das Overlay bleibt alt. k2: Vor der Kettenzeile und vor dem Schreiben liest das
# Verb das Overlay unter der Sperre der Transaktion neu (dieselbe wie `agent_archivieren`); weicht es vom gelesenen Stand ab, `tut_rolle_overlay_geaendert`,
# nichts mehr geschrieben. Ein archivierter T-UT bleibt so archiviert. Damit gilt der Satz oben „Kettenzeile als Letztes“ nicht mehr (OFFEN O166s-6, O166t).
TUT_ROLLE_OVERLAY_GESCHEITERT = "tut_rolle_overlay_gescheitert"
TUT_ROLLE_OVERLAY_GEAENDERT = "tut_rolle_overlay_geaendert"


def _nur_e_po(wer, m):
    """O166s: die Einheit, deren E-PO `wer` ist; sonst `nur_e_po` (auch der E-AM, T-PO, Stab, Architekt)."""
    einheit = kern.einheit_des_tandems(wer["id"], m)
    tandem = ((m["units"].get(einheit) or {}).get("tandem") or {}) if einheit else {}
    if not einheit or tandem.get("po_agent") != wer["id"]:
        raise kern.Verweigert("nur_e_po")
    return einheit


@kern.werkzeug(
    "O166s: tut_rolle eines bestehenden T-UT deiner Einheit ändern (bauend oder mitwirkend), nur der E-PO. Ausgeliefert aus: ohne den Schalter des "
    "Gründers (tut_rolle_setzen) verweigert es tut_rolle_setzen_aus. Fremde Einheit: ausserhalb_einheit. bauend nur, wenn der T-UT das Profil "
    "umsetzung_code trägt (Baurecht), sonst tut_rolle_lockert. Mitwirkende werden nie zur Umsetzung geweckt und ziehen nicht."
)
def tut_rolle_setzen(agent: str, tut_rolle: str):
    import backlog  # spät: backlog hält das Register der Schalter des Gründers (K9_SCHALTER), hr braucht es nur hier
    m = kern.modell()
    wer = kern.ich(m)
    if not backlog.schalter_an(backlog.TUT_ROLLE_SCHALTER):
        raise kern.Verweigert(TUT_ROLLE_SETZEN_AUS, schluessel=backlog.TUT_ROLLE_SCHALTER, ersatz=backlog.TUT_ROLLE_ERSATZ)
    einheit = _nur_e_po(wer, m)
    neu = _tut_rolle_pruefen(tut_rolle)
    if not neu:
        raise kern.Verweigert("tut_rolle_unbekannt", rolle=None, erlaubt=list(TUT_ROLLEN))
    alt = _rolle_des_tut(agent, m)  # agent_unbekannt, kein_tut (auch T-PO, T-AM, Archivierte), tut_rolle_unbekannt
    daten = m["agents"][agent]
    if daten.get("unit") != einheit:
        raise kern.Verweigert("ausserhalb_einheit", id=agent, einheit=daten.get("unit"))
    if neu == TUT_ROLLE_STANDARD and not _committet(daten, m):
        raise kern.Verweigert(TUT_ROLLE_LOCKERT, rolle=neu, erlaubt=[TUT_ROLLE_MITWIRKEND], baurecht=BAU_PROFIL)
    if neu == alt:
        raise kern.Verweigert("tut_rolle_unveraendert", id=agent, rolle=alt)
    pfad = kern.overlay_ordner() / f"{agent}.json"
    alt_text = _overlay_text(pfad)
    ueber = {**(json.loads(alt_text) if alt_text is not None else {"id": agent}), "tut_rolle": neu}
    # O166t (k1, k2): erst die Kettenzeile, committet, dann das Overlay. Beide Schritte lesen das Overlay unter der Sperre (BEGIN IMMEDIATE, dieselbe wie in
    # `agent_archivieren`) neu und vergleichen es mit dem Stand oben; weicht es ab, verweigert das Verb und schreibt nichts mehr.
    with kern.transaktion() as db:
        _overlay_wie_gelesen(pfad, alt_text, agent)
        versuch = kern.nachweis("hr.tut_rolle_setzen", {"id": agent, "einheit": einheit, "team": daten.get("team"), "vorher": alt, "rolle": neu}, db=db)
    geschrieben = False
    try:
        with kern.transaktion():
            _overlay_wie_gelesen(pfad, alt_text, agent, versuch=versuch["seq"])
            kern.json_schreiben(pfad, ueber)  # atomar (Temp-Datei, os.replace): scheitert es, bleibt das alte Overlay
            geschrieben = True
    except kern.Verweigert:
        raise
    except Exception as fehler:
        if not geschrieben:  # Die Weigerung steht als REFUSED hinter der DECIDED-Zeile: Versuch und Scheitern
            raise _in_kette(kern.Verweigert(TUT_ROLLE_OVERLAY_GESCHEITERT, id=agent, versuch=versuch["seq"], fehler=type(fehler).__name__),
                            agent, versuch["seq"]) from None
        # Overlay und Kettenzeile stehen; nur das Ende der Transaktion ohne Datenbankschreiben scheiterte.
    return {"id": agent, "einheit": einheit, "vorher": alt, "tut_rolle": neu}


def _overlay_text(pfad):
    return pfad.read_text(encoding="utf-8") if pfad.exists() else None


def _overlay_wie_gelesen(pfad, alt_text, agent, versuch=None):
    """O166t (k2): Unter der Sperre der Transaktion steht das Overlay noch so, wie `tut_rolle_setzen` es gelesen hat; sonst (etwa `agent_archivieren`
    dazwischen) `tut_rolle_overlay_geaendert`, ohne zu schreiben. `versuch`: die Nummer der DECIDED-Zeile, wenn sie schon steht."""
    if _overlay_text(pfad) != alt_text:
        raise _in_kette(kern.Verweigert(TUT_ROLLE_OVERLAY_GEAENDERT, id=agent, **({"versuch": versuch} if versuch is not None else {}),
                                        ersatz="Rolle neu lesen (agent_lesen) und erneut aufrufen"), agent, versuch)


def _in_kette(fehler, agent, versuch):
    """O166u (k1, Befund 1 aus BEFUNDE-O166t.json): Die REFUSED-Zeile von `tut_rolle_overlay_gescheitert` und `tut_rolle_overlay_geaendert` nennt in der Kette
    selbst den Agenten (`id`) und, wenn die DECIDED-Zeile schon steht, den Versuch (`versuch` = deren seq). So ist die Zuordnung Versuch–Scheitern aus der
    Kette lesbar, auch wenn eine Zeile von `agent_archivieren` dazwischen steht."""
    fehler.kette = {"id": agent, **({"versuch": versuch} if versuch is not None else {})}
    return fehler


WERKZEUGE = [agenten_liste, agent_lesen, agent_anlegen, agent_archivieren, team_anlegen, teams_liste, tut_rolle_setzen]


# --- Wege für Menschen (Eintrag 049, kein MCP) ----------------------------

@kern.antwortet
def team_anlegen_mensch(mensch, id, einheit, zweck, mandat_text, besetzung, am_faehigkeiten=None, produkte=None):
    """`./firma team anlegen`: Gruender oder das Sparring gründen ein Team. Ohne Topf und ohne Grenze je Einheit; der Posten geht trotzdem nach `struktur_posten`."""
    akteur = kern.mensch_pruefen(mensch)
    return _team_gruenden(kern.modell(), akteur, None, id, einheit, zweck, mandat_text, besetzung, am_faehigkeiten, produkte)


# --- Standardvorlagen (S-1058, OPL-46) -------------------------------------
# Neue Teams und Einheiten entstehen ohne Handnacharbeit: `team_vorlage` füllt alles, was `team_anlegen` verlangt und was nicht vom Fall abhängt (Mandat, Besetzung,
# Fähigkeiten des T-AM); `einheit_dateien` erzeugt die Dateien einer neuen Einheit für das Gerüst (E-PO und E-AM aus den Blueprints, Anbindung an den Querschnitt).
STANDARD_BESETZUNG = [
    {"rolle": "Umsetzung", "faehigkeiten": ["umsetzung"], "committet": True},
    {"rolle": "Fachprüfung", "faehigkeiten": ["fachpruefung"], "committet": False},
]
STANDARD_AM_FAEHIGKEITEN = ["qualitaet_pruefen", "retro_moderation"]
STANDARD_MANDAT = ("Dieses Team zieht seine Stories aus dem aktiven Sprint, setzt sie um und meldet mit Belegen. Mandat, Rechte und Fähigkeiten folgen den Blueprints "
                   "team-po und team-teamcoach; nach jeder Etappe öffnet die Plattform die Retro, Lehren brauchen ein Artefakt.")
QUERSCHNITT = "Q"  # Einheit, an die jede neue Einheit angebunden wird (Controlling, Governance, Plattform)


def team_vorlage(id, einheit, zweck):
    """Die Angaben für `team_anlegen`/`team_anlegen_mensch` mit der Standardvorlage; der Aufrufer nennt nur Kennung, Einheit und Zweck."""
    kern.pflicht(zweck=zweck)
    return {"id": id, "einheit": einheit, "zweck": zweck, "mandat_text": STANDARD_MANDAT,
            "besetzung": [dict(r, faehigkeiten=list(r["faehigkeiten"])) for r in STANDARD_BESETZUNG], "am_faehigkeiten": list(STANDARD_AM_FAEHIGKEITEN)}


@kern.antwortet
def team_anlegen_standard_mensch(mensch, id, einheit, zweck):
    """`./firma team anlegen` ohne Besetzung und Mandat: gründet das Team mit der Standardvorlage."""
    akteur = kern.mensch_pruefen(mensch)
    v = team_vorlage(id, einheit, zweck)
    return _team_gruenden(kern.modell(), akteur, None, v["id"], v["einheit"], v["zweck"], v["mandat_text"], v["besetzung"], v["am_faehigkeiten"], None)


def einheit_dateien(id, name, linie, m=None):
    """Dateien einer neuen Einheit für das Gerüst, relativ zum Repo: `model/units/<ID>.yaml`, `model/agents/einheit-<id>-po.yaml` und `-teamcoach.yaml`.
    Der E-PO trägt das Mandat des Einheiten-Tandems, beide hängen am Blueprint; die Einheit nennt den Querschnitt als Anbindung. Schreibt nichts."""
    m = m or kern.modell()
    if not isinstance(id, str) or not re.fullmatch(r"[A-Z]", id):
        raise kern.Verweigert("einheit_id_ungueltig", erwartet="ein Großbuchstabe")
    if id in m["units"]:
        raise kern.Verweigert("einheit_vorhanden", id=id)
    if QUERSCHNITT not in m["units"]:
        raise kern.Verweigert("querschnitt_fehlt", einheit=QUERSCHNITT)
    kern.pflicht(name=name, linie=linie)
    klein = id.lower()
    po, am = f"einheit-{klein}-po", f"einheit-{klein}-teamcoach"
    name, linie = _sauber(name), _sauber(linie)
    einheit = (f"id: {id}\nname: {name}\nlinie: {linie}\nstatus: draft\ntandem:\n  po_agent: {po}\n  teamcoach_agent: {am}\nteams: []\n"
               f"anbindung_querschnitt: {QUERSCHNITT}\nbudget: {{betrieb: festzulegen, weiterentwicklung: festzulegen}}\n"
               "mehrwertfunktionen:\n  - funktion: Impediments auflösen\n    kpi: entlastung_teams\n"
               "  - funktion: Orientierung geben (taktische Leitplanken, nur das Was)\n    kpi: leitplanken_je_takt\n"
               "  - funktion: Informationen verdichten (Einheitenbericht)\n    kpi: gruender_minuten_je_auftrag\n")
    # Linter LR1/LR3/LR11: perspective vollständig, Sperren des Glieds in incompatible_with, im Tandem verschiedener Denkstil (09 12.4).
    angaben = {
        po: ("einheit-po", "K2", "Product Owner", "{style: result, experience: veteran, orientation: outward, initiative: proposing}",
             "[K3, K4, K5, K5A, qa.holdout.read, order.create.for_irreversible.self]"),
        am: ("einheit-teamcoach", "K5A", "Agility Master", "{style: analysis, experience: veteran, orientation: inward, initiative: proposing}",
             "[K4, K6, people.metrics.individual, control.assess.self, order.create.for_irreversible.self, write.line_artifact]"),
    }
    agenten = {}
    for kennung, (blueprint, kette, rolle, perspektive, sperren) in angaben.items():
        agenten[f"model/agents/{kennung}.yaml"] = (
            f"id: {kennung}\nblueprint: {blueprint}@0.1\nteam: null\nunit: {id}\nmandate: mandates/einheit-a-tandem.md@0.5\nchain_link: {kette}\n"
            f"identity: lokal:{kennung}\nmodel_family: anthropic\nresponsible_human: Gruender\nkill_switch: P5:disable({kennung})\n"
            f"perspective: {perspektive}\nprofil: {{rolle: {rolle}, verortung: {id}/{kette}}}\nincompatible_with: {sperren}\nstatus: draft\n")
    return {f"model/units/{id}.yaml": einheit, **agenten}


@kern.antwortet
def agent_anlegen_mensch(mensch, id, team, rolle, zweck, mandat_text, faehigkeiten=None, werkzeuge="", modell="claude-sonnet-5-6", erfahrung_jahre=0, tut_rolle=""):
    """`./firma team einstellen`: Gruender oder das Sparring stellen einen Umsetzer ein. Die Einheit kommt aus dem Team, ohne `werkzeuge` gilt das Profil der Rolle.
    Dieselben Prüfungen wie `agent_anlegen`, ohne Erbauer-Einheit, Erbauer-Plattformen, Erbauer-Rechte und Topf; freie Rechte gibt es hier nicht.
    O166: `tut_rolle` (`--tut-rolle`) wie bei `agent_anlegen`."""
    akteur = kern.mensch_pruefen(mensch)
    return _einstellen_in_team(kern.modell(), akteur, None, id, team, rolle, zweck, mandat_text, faehigkeiten, werkzeuge, modell, erfahrung_jahre,
                               tut_rolle=tut_rolle)


def _einstellen_in_team(m, akteur, wer, id, team, rolle, zweck, mandat_text, faehigkeiten, werkzeuge, modell, erfahrung_jahre, *, tut_rolle="", vorab=None,
                        danach=None):
    """Kern von `agent_anlegen_mensch` (`wer` None) und von `werkzeugschritt.agent_anlegen` (S-724, Befund 1: `wer` ist der Architekt, also mit den
    Erbauer-Grenzen und dem Topf wie auf seinem Werkzeug `agent_anlegen`). Die Einheit kommt aus dem Team, ohne `werkzeuge` gilt das Profil der Rolle.
    `vorab` und `danach` reicht es an `_einstellen` weiter (S-724, Nachbesserung, Befund 2), `tut_rolle` ebenso (O166; der Werkzeugschritt gibt keine an)."""
    daten = m["teams"].get(team or "")
    if daten is None:
        raise kern.Verweigert("team_unbekannt", id=team)
    einheit = daten.get("unit")
    rolle = str(rolle or "").strip()
    if not werkzeuge:
        passend = next((r for r in daten.get("besetzung") or [] if r.get("rolle") == rolle), None)
        if daten.get("besetzung") and passend is None:  # Prüfung zu 049: sonst `profil_nicht_anlegbar` statt der offenen Rollen
            _besetzung_pruefen(team, m, {"rolle": rolle}, "", faehigkeiten)
        werkzeuge = ROLLEN_PROFIL[bool(passend.get("committet"))] if passend else ""
    profil_angaben = {**({"rolle": rolle} if rolle else {}), "verortung": f"{einheit}/{team}/K4", **({"erfahrung_jahre": erfahrung_jahre} if erfahrung_jahre else {})}
    return _einstellen(m, akteur, wer, id, einheit, mandat_text, profil_angaben, werkzeuge, zweck, team, modell, [], faehigkeiten, tut_rolle=tut_rolle, vorab=vorab,
                       danach=danach)


@kern.antwortet
def team_ergaenzen_mensch(mensch, id, besetzung=None, am_faehigkeiten=None, produkte=None):
    """`./firma team ergaenzen <T> [--rolle "Rolle|f1,f2|commit"]… [--am-faehigkeit f]… [--produkt p]…` (Prüfung zu 049): Gruender oder das Sparring ergänzen ein
    Team aus dem Laufbetrieb um Rollen, Fähigkeiten des T-AM oder Produkte. Nur ergänzen, nie entfernen. Sonst bliebe eine Story mit einem Fachreview, dessen
    Fähigkeit im Team keine Rolle trägt, für immer stehen: Besetzung und T-AM standen nach dem Gründen fest. Teams des Modells ändert das Gerüst."""
    akteur = kern.mensch_pruefen(mensch)
    m = kern.modell()
    team = m["teams"].get(id or "")
    if team is None:
        raise kern.Verweigert("team_unbekannt", id=id)
    if team.get("quelle") != "laufzeit":
        raise kern.Verweigert("team_aus_dem_modell", ersatz="Teams aus model/teams/ ändert das Gerüst (Pull Request, ./firma update).")
    if not (besetzung or am_faehigkeiten or produkte):
        raise kern.Verweigert("nichts_zu_aendern", ersatz="--rolle, --am-faehigkeit oder --produkt")
    alt_rollen = team.get("besetzung") or []
    rollen = _rollen_pruefen([*alt_rollen, *(besetzung or [])]) if besetzung else alt_rollen
    neue_produkte = _produkte_pruefen([*(team.get("produkte") or []), *(produkte or [])], m) if produkte else list(team.get("produkte") or [])
    am_id = team.get("teamcoach_agent")
    am_pfad = kern.overlay_ordner() / f"{am_id}.json"
    extra = _faehigkeiten_pruefen(am_faehigkeiten or [])
    if extra and not am_pfad.exists():
        raise kern.Verweigert("am_fehlt", agent=am_id)
    am_alt = json.loads(am_pfad.read_text(encoding="utf-8")) if extra else None
    am_neu = None
    if extra:
        bisher = am_alt.get("faehigkeiten") or kern.blueprint_von(am_alt, m).get("faehigkeiten") or []
        am_neu = {**am_alt, "faehigkeiten": list(dict.fromkeys([*bisher, *extra]))}
    datei = kern.overlay_teams_ordner() / f"{id}.json"
    team_alt = datei.read_text(encoding="utf-8")
    team_neu = {**json.loads(team_alt), "besetzung": rollen, **({"produkte": neue_produkte} if neue_produkte else {}), "geaendert": kern.jetzt_iso(), "geaendert_von": akteur}
    sicherung_alt = {datei: team_alt}
    if am_neu is not None:
        agentendatei = kern.agenten_ordner() / f"{am_id}.md"
        sicherung_alt[am_pfad] = am_pfad.read_text(encoding="utf-8")
        sicherung_alt[agentendatei] = agentendatei.read_text(encoding="utf-8") if agentendatei.exists() else None
    neu = {"rollen": [r["rolle"] for r in rollen[len(alt_rollen):]], "am_faehigkeiten": extra, "produkte": [p for p in neue_produkte if p not in (team.get("produkte") or [])]}
    try:
        with kern.transaktion() as db:
            kern.json_schreiben(datei, team_neu)
            if am_neu is not None:
                kern.json_schreiben(am_pfad, am_neu)
                kern.text_schreiben(kern.agenten_ordner() / f"{am_id}.md", profile.agentendatei(am_neu, kern.blueprint_von(am_neu, m), m))
            kern.nachweis("hr.team_ergaenzen", {"id": id, **neu}, akteur=akteur, db=db)
    except BaseException:
        for pfad, text in sicherung_alt.items():
            if text is None:
                pfad.unlink(missing_ok=True)
            else:
                pfad.write_text(text, encoding="utf-8")
        raise
    return {"id": id, **neu, "offen": offene_rollen(id, kern.modell())}
