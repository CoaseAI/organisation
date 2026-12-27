"""S-502 (Z-39 B-k1, Träger H-46), S-573 (Z-40 k2, D-1): Fristuhr der Plattform, eine Stelle für verstrichene Zeit.

Eine Frist ruht, solange am Gegenstand eine Pause offen ist (Tabelle `pausen`). Ein leerer Gegenstand gilt für alle. Überlappungen zählen einmal. Pausen beginnt und
beendet nur die Plattform, je Art an ihrer Stelle: `ticket` schreibt `tickets` (S-573), `automat` schreibt `konsequenzautomat` (S-586), `stop` schreibt der Launcher und `zielmittel` der Takt
(S-599, `controlling.zielmittel_pausen`). `angehalten` schreibt `controlling` (S-456, Verb `ziel anhalten`/`ziel fortsetzen` und das automatische Anhalten nach G-35). Eine Pause am Ziel gilt für alles unter ihm. Ohne Pause ist die ganze Zeit seit `seit` verstrichen.
Checked by: tests/test_b_k1_ablaufgraph.py, tests/test_c_k2_tickets.py, tests/test_c_k3_automat.py, tests/test_c_k14_eskalation.py,
tests/test_c_k14_fristen_ruhen.py."""
from datetime import timedelta

import kern

ARTEN = ("ticket", "stop", "zielmittel", "automat", "angehalten")
HALT = ("stop", "zielmittel", "angehalten")  # S-599, S-456: Arten, in denen niemand arbeiten kann; `ruhe_min` zieht nur sie ab. `angehalten`: ein angehaltenes Ziel (S-456)
OHNE_TICKET = tuple(art for art in ARTEN if art != "ticket")  # S-573: Die Barriere liest Tickets je säumigem Team aus der Tickettabelle


def ohne_pausen_min(seit, jetzt, pausen):
    """Reine Rechnung ohne eigene Uhr: volle Minuten von `seit` bis `jetzt` ohne die Pausen [(von, bis)], bis leer heißt offen. Nie negativ."""
    start = kern.zeit_lesen(seit) if isinstance(seit, str) else seit
    return max(0, int((jetzt - start - _summe(start, jetzt, pausen)).total_seconds() // 60))


def _summe(start, jetzt, pausen):
    """Die Zeit zwischen `start` und `jetzt`, die in einer der Pausen liegt. Überlappungen zählen einmal."""
    zeiten = sorted((max(kern.zeit_lesen(von), start), min(kern.zeit_lesen(bis) if bis else jetzt, jetzt)) for von, bis in pausen)
    summe, ende = timedelta(), start
    for von, bis in zeiten:
        von = max(von, ende)
        if bis > von:
            summe, ende = summe + (bis - von), bis
    return summe


def verstrichen_min(db, seit, jetzt=None, gegenstand=None):
    """Volle Minuten seit `seit` (ISO-Text) ohne die Pausen am Gegenstand, nie negativ. `seit` ohne gültige Zeit wird verweigert (`zeit_ungueltig`)."""
    return ohne_pausen_min(seit, jetzt or kern.jetzt(), pausen(db, gegenstand))


def _gegenstaende(db, gegenstand):
    """S-599: der leere Gegenstand, der Gegenstand selbst, bei Außenschritt und Ticket ihr Eintrag, dazu das Ziel. Bei einer Planung (PL-n, auch PL-n:<Team>)
    alle ihre Ziele: Sie kommt nicht weiter, solange eines von ihnen gesperrt ist."""
    if not gegenstand:
        return [""]
    import buchung
    plan = gegenstand.partition(":")[0]
    if db.execute("SELECT 1 FROM planungen WHERE id = ?", (plan,)).fetchone():
        return list(dict.fromkeys(["", gegenstand, plan])) + [z["ziel"] for z in db.execute("SELECT ziel FROM planung_ziele WHERE planung = ? ORDER BY ziel", (plan,))]
    eintrag = gegenstand
    for tabelle, spalte in (("aussenschritte", "bezug"), ("tickets", "story")):
        zeile = db.execute(f"SELECT {spalte} AS eintrag FROM {tabelle} WHERE id = ?", (gegenstand,)).fetchone()
        if zeile:
            eintrag = zeile["eintrag"]
    return list(dict.fromkeys(["", gegenstand, plan, eintrag or "", buchung.ziel_von(db, eintrag) or ""]))


def pausen(db, gegenstand, arten=ARTEN):
    """S-599: die Pausen [(von, bis)], die am Gegenstand gelten; bis leer heißt offen."""
    wo = _gegenstaende(db, gegenstand)
    zeilen = db.execute(f"SELECT art, gegenstand, von, bis FROM pausen WHERE gegenstand IN ({','.join('?' * len(wo))}) AND art IN ({','.join('?' * len(arten))})",
                        (*wo, *arten)).fetchall()
    fremd = (gegenstand or "").partition(":")[0] if ":" in (gegenstand or "") else None  # S-573: Das Ticket eines anderen Teams an PL-n hält PL-n:<Team> nicht an
    return [(z["von"], z["bis"]) for z in zeilen if not (z["art"] == "ticket" and z["gegenstand"] == fremd)]


def ruhe_min(db, seit, jetzt, gegenstand, arten=HALT):
    """S-599: Minuten seit `seit`, die eine Frist am Gegenstand geruht hat. Ohne Pause genau 0."""
    return ohne_pausen_min(seit, jetzt, []) - ohne_pausen_min(seit, jetzt, pausen(db, gegenstand, arten))


def ruht(db, gegenstand, arten=HALT):
    """S-599: Ist am Gegenstand jetzt eine Pause der Arten offen (STOP, Sperre der Zielmittel)? Dann kann niemand an ihm arbeiten, und eine Zählung, die auf
    seine Arbeit wartet (Is-alive, `is_alive_wecken._bei_steht`), setzt aus."""
    return any(not bis for _, bis in pausen(db, gegenstand, arten))


def ruhe(db, seit, jetzt, gegenstand, arten=HALT):
    """S-599: wie `ruhe_min`, aber auf die Sekunde, für Fristen, die als Zeitpunkt feststehen (Merge-Queue)."""
    return _summe(kern.zeit_lesen(seit) if isinstance(seit, str) else seit, jetzt, pausen(db, gegenstand, arten))


def fenster_beginn(db, jetzt, minuten, gegenstand="", arten=HALT):
    """S-599: Beginn des gleitenden Fensters, das `minuten` ohne Ruhe umfasst und jetzt endet. Ohne Pause genau `minuten` vor `jetzt`."""
    fehlt, ende = timedelta(minutes=minuten), jetzt
    zeiten = sorted(((kern.zeit_lesen(von), min(kern.zeit_lesen(bis) if bis else jetzt, jetzt)) for von, bis in pausen(db, gegenstand, arten)),
                    key=lambda z: z[1], reverse=True)
    for von, bis in zeiten:  # von der jüngsten zurück; was überlappt, ist schon übersprungen
        if bis < ende:
            if ende - bis >= fehlt:
                break
            fehlt, ende = fehlt - (ende - bis), bis
        ende = min(ende, von)
    return ende - fehlt


def _art_pruefen(art):
    if art not in ARTEN:
        raise kern.Verweigert("pause_art_unbekannt", art=art, erlaubt=list(ARTEN))


def pause_beginnen(db, art, gegenstand, akteur):
    """Beginnt die Pause der Art am Gegenstand; idempotent, solange eine offen ist. Liefert, ob sie neu ist."""
    _art_pruefen(art)
    neu = db.execute("INSERT INTO pausen (art, gegenstand, von) SELECT ?, ?, ? WHERE NOT EXISTS "
                     "(SELECT 1 FROM pausen WHERE art = ? AND gegenstand = ? AND bis = '')", (art, gegenstand, kern.jetzt_iso(), art, gegenstand)).rowcount == 1
    if neu:
        kern.nachweis("fristuhr.pause_beginnen", {"art": art, "gegenstand": gegenstand, "durch": akteur}, db=db)
    return neu


def pause_beenden(db, art, gegenstand, akteur, nachweis=True):
    """Beendet die offene Pause der Art am Gegenstand. Liefert, ob es eine gab. `nachweis=False` nur für den Launcher: `launcher.oeffnen` steht schon
    in der Kette."""
    _art_pruefen(art)
    beendet = db.execute("UPDATE pausen SET bis = ? WHERE art = ? AND gegenstand = ? AND bis = ''", (kern.jetzt_iso(), art, gegenstand)).rowcount > 0
    if beendet and nachweis:
        kern.nachweis("fristuhr.pause_beenden", {"art": art, "gegenstand": gegenstand, "durch": akteur}, db=db)
    return beendet


def pause_ab(db, art, gegenstand, seit):
    """S-599: wie `pause_beginnen`, aber ab einem früheren Zeitpunkt (dem der STOP-Datei). Eine schon offene Pause bleibt, wie sie ist.
    Ohne eigenen Nachweis: Den Beginn belegt `launcher.stoppen`."""
    _art_pruefen(art)
    if offen(db, art, gegenstand):
        return False
    von = seit if kern.zeit_lesen(seit) < kern.jetzt() else kern.jetzt_iso()
    db.execute("INSERT INTO pausen (art, gegenstand, von) VALUES (?, ?, ?)", (art, gegenstand, von))
    return True


def offen(db, art, gegenstand=""):
    return db.execute("SELECT 1 FROM pausen WHERE art = ? AND gegenstand = ? AND bis = ''", (art, gegenstand)).fetchone() is not None
