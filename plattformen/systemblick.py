"""0.16.0, Baustein 2: Systemblick des E-AM nach einer abgeschlossenen Planung.

Ist eine Planung abgeschlossen, weckt der Takt je Einheit mit Teams in dieser Planung einmal deren E-AM (`teamcoach_agent` der Einheit) mit der Art
`systemblick`. Der Auftrag entsteht ohne Modell aus den Tabellen (`auftrag`): Rückgaben je Team, Story und Kriterium, Nutzung der Vorgaben, Besetzung
je Team mit Lücken, Stories über der Rundengrenze. Der E-AM meldet höchstens MAX_PUNKTE Punkte mit `systemblick_melden`; je Punkt entstehen eine Maßnahme
und eine Nachricht an den Adressaten mit Decke ask, die nicht weckt. Umsetzen tut er nichts: In der Art systemblick gehen nur lesende Werkzeuge und dieses
(`profile.NUR_LESEN_JE_ART`, erzwungen in `kern.art_nur_lesen_pruefen` und im Launcher über `profile.allowed_tools`/`disallowed_tools`).

Welche Planungen wecken (S1): nur die, die nach dem Einspielen von 0.16.0 abgeschlossen werden. Beim Abschluss (`planung._status` mit abgeschlossen, die
einzige Stelle, durch die alle Abschlusswege gehen) legt `vormerken` je Einheit eine Marke `<MARKE><Planung>:<Einheit>` in `takt_versuche` mit Zustand
`faellig` an. Ohne Marke weckt nichts, also wecken alte Planungen nie, ohne Stichtag und ohne Lesen der Kette. Nach einem gezählten Lauf setzt der Takt
den Zustand `geweckt` (`geweckt`); so bleibt es bei einem Weckruf, auch nach einem Neustart und nach `./firma start` (Präfix in `takt.BLEIBEN`, Ausnahme in
`launcher.oeffnen`). Die Marke hat gemeldet 0 und steht in `backlog.OHNE_ANZEIGE`: keine Ampel, kein „ohne Wirkung“.
Checked by: tests/test_systemblick.py; Linter LR27 (Art systemblick, hoechstens Sonnet).
"""
import bus
import kern

ART = "systemblick"
MARKE = "systemblick_einheit:"  # takt_versuche: <MARKE><Planung>:<Einheit>, zustand faellig oder geweckt
FAELLIG, GEWECKT = "faellig", "geweckt"
MAX_PUNKTE = 3
# Adressat → Einheit, deren E-PO die Maßnahme und die Nachricht bekommt; leer heißt der Architekt. Querschnitt ist die Einheit Q (Controlling, Plattform,
# Abnahme), Organisation als Produkt die Einheit O.
ADRESSATEN = {"architekt": "", "einheit-o": "O", "querschnitt": "Q"}
FRIST_TAGE = 14  # Frist der Maßnahme ab dem Melden; der Adressat hält sie mit `massnahme_nachhalten` nach
TEXT_MAX = 2000
LISTE_MAX = 30  # so viele Vorgaben ohne Konsultation nennt der Auftrag einzeln, der Rest steht als Zahl da
CODE = "info.system.notice"


def vorgang(planung_id, einheit):
    return f"{ART}:{planung_id}:{einheit}"


def e_am(einheit, m):
    """Der aktive E-AM (`teamcoach_agent` im Tandem) der Einheit, sonst None."""
    kennung = ((m["units"].get(einheit) or {}).get("tandem") or {}).get("teamcoach_agent")
    daten = m["agents"].get(kennung or "")
    return kennung if daten is not None and daten.get("status") != "archiviert" else None


def teams_je_einheit(db, planung_id, m):
    """{Einheit: [Teams]} aller Teams mit einem Feature der Planung, auch am Ende (`planung._teams_der_planung` ließe die abgenommenen weg)."""
    import planung
    ergebnis = {}
    for feature in planung._features(db, planung_id):
        for team in planung._feature_teams(db, feature["id"]):
            einheit = (m["teams"].get(team) or {}).get("unit")
            if einheit and team not in ergebnis.setdefault(einheit, []):
                ergebnis[einheit].append(team)
    return {e: sorted(t) for e, t in sorted(ergebnis.items())}


def vormerken(db, planung_id):
    """Beim Abschluss der Planung, in der Transaktion des Abschlusses: je Einheit mit Teams eine Marke `faellig`. Eine bestehende Marke bleibt."""
    for einheit in teams_je_einheit(db, planung_id, kern.modell()):
        db.execute("INSERT OR IGNORE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 0)", (f"{MARKE}{planung_id}:{einheit}", FAELLIG))


def faellig(db, m):
    """[(Planung, Einheit, E-AM)] für jede Marke `faellig` einer Einheit mit aktivem E-AM. Liest nur."""
    ergebnis = []
    for zeile in db.execute("SELECT schluessel FROM takt_versuche WHERE schluessel LIKE ? ESCAPE '\\' AND zustand = ? ORDER BY schluessel",
                            (MARKE.replace("_", "\\_") + "%", FAELLIG)).fetchall():
        planung_id, _, einheit = zeile["schluessel"][len(MARKE):].rpartition(":")
        agent = e_am(einheit, m)
        if planung_id and agent:
            ergebnis.append((planung_id, einheit, agent))
    return ergebnis


def geweckt(planung_id, einheit):
    """Nach dem gezählten Lauf (`takt._gelaufen`) ist der eine Weckruf verbraucht."""
    with kern.transaktion() as db:
        db.execute("UPDATE takt_versuche SET zustand = ?, anzahl = 1 WHERE schluessel = ?", (GEWECKT, f"{MARKE}{planung_id}:{einheit}"))


# --- Auftrag ohne Modell (S2) ----------------------------------------------

def _stories(db, planung_id, teams):
    import planung
    return [s for s in planung._stories(db, [f["id"] for f in planung._features(db, planung_id)]) if s["team"] in teams]


def _rueckgaben(db, stories):
    """Zeilen „Team: Story/Kriterium Art n×“, nur Kennungen, Arten und Zahlen; der Grund (Freitext) steht nur in `lesen`."""
    if not stories:
        return []
    team = {s["id"]: s["team"] for s in stories}
    zeilen = db.execute(f"SELECT eintrag, kriterium, art, COUNT(*) AS n FROM rueckgaben WHERE eintrag IN ({','.join('?' * len(team))}) "
                        "GROUP BY eintrag, kriterium, art ORDER BY eintrag, kriterium, art", list(team)).fetchall()
    return [f"{team[z['eintrag']]}: {z['eintrag']}/{z['kriterium'] or 'ohne Kriterium'} {z['art']} {z['n']}×" for z in zeilen]


def _vorgaben(db, stories):
    """(konsultiert {Vorgabe: Anzahl}, ohne Konsultation [Vorgabe]) über die Stories der Einheit in dieser Planung."""
    import vorgaben
    konsultiert = {}
    if stories:
        ids = [s["id"] for s in stories]
        for z in db.execute(f"SELECT vorgabe, COUNT(*) AS n FROM konsultationen WHERE story IN ({','.join('?' * len(ids))}) GROUP BY vorgabe ORDER BY vorgabe", ids):
            konsultiert[z["vorgabe"]] = z["n"]
    return konsultiert, sorted(set(vorgaben._index()) - set(konsultiert))


def _besetzung(team_id, m):
    """Zeile zur Besetzung eines Teams: aktive Umsetzer, Prüffähigkeiten aus den Fachreview-Regeln seiner Produkte, Lücken."""
    import fachreview
    team = m["teams"].get(team_id) or {}
    aktiv = [k for k in team.get("umsetzung", []) if (m["agents"].get(k) or {"status": "archiviert"}).get("status") != "archiviert"]
    noetig = sorted({r["faehigkeit"] for r in fachreview.regeln(m).values() if r["produkt"] in (team.get("produkte") or [])})
    faehige = {f: fachreview.faehige(team_id, f, m) for f in noetig}
    luecken = ([] if aktiv else ["kein aktiver Umsetzer"]) + [
        f"{'kein' if not wer else 'kein zweiter'} Fachprüfer für {f}" for f, wer in faehige.items() if len(wer) < 2]
    teile = [f"{team_id}: {len(aktiv)} aktive Umsetzer ({', '.join(aktiv) or 'keine'})",
             "Prüffähigkeiten " + ("; ".join(f"{f}: {', '.join(w) or 'niemand'}" for f, w in faehige.items()) or "ohne Pflicht-Review")]
    return ", ".join(teile) + (f", Lücken: {'; '.join(luecken)}" if luecken else ", keine Lücke")


def _ueber_der_grenze(db, stories):
    import backlog
    zeilen = []
    for s in stories:
        runden = backlog.gezaehlte_runden(s)
        if runden > backlog.MAX_RUNDEN:
            fortsetzungen = db.execute("SELECT COUNT(*) FROM fortsetzungen WHERE story = ?", (s["id"],)).fetchone()[0]
            zeilen.append(f"{s['id']} ({s['team']}, {s['status']}): {runden} gezählte Runden, Grenze {backlog.MAX_RUNDEN}, {fortsetzungen} Fortsetzungen")
    return zeilen


def auftrag(db, planung_id, einheit, m):
    """Auftrag an den E-AM, deterministisch aus den Tabellen. Nur Kennungen, Arten und Zahlen, nie Freitext aus Rückgaben oder Nachrichten."""
    teams = teams_je_einheit(db, planung_id, m).get(einheit, [])
    stories = _stories(db, planung_id, teams)
    rueckgaben = _rueckgaben(db, stories)
    konsultiert, ohne = _vorgaben(db, stories)
    ueber = _ueber_der_grenze(db, stories)
    ohne_text = ", ".join(ohne[:LISTE_MAX]) + (f" und {len(ohne) - LISTE_MAX} weitere" if len(ohne) > LISTE_MAX else "")
    return " ".join([
        f"Systemblick zu Planung {planung_id}, Einheit {einheit} (Teams {', '.join(teams) or 'keine'}, {len(stories)} Stories). Die Planung ist abgeschlossen; "
        "die Zahlen unten hat die Plattform ohne Modell gezählt.",
        "Rückgaben je Team, Story/Kriterium und Art: " + ("; ".join(rueckgaben) if rueckgaben else "keine") + ".",
        "Vorgaben konsultiert (Anzahl): " + (", ".join(f"{v}: {n}" for v, n in konsultiert.items()) if konsultiert else "keine") + ". "
        "Ohne Konsultation: " + (ohne_text or "keine") + ".",
        "Besetzung: " + " | ".join(_besetzung(t, m) for t in teams) + "." if teams else "Besetzung: keine Teams.",
        "Stories über der Rundengrenze: " + ("; ".join(ueber) if ueber else "keine") + ".",
        f"Schau auf das System, nicht auf einzelne Stories: Was hat die Arbeit gebremst, was fehlt an Regeln, Plattform oder Besetzung? Melde höchstens "
        f"{MAX_PUNKTE} Punkte mit `systemblick_melden` (planung {planung_id}, einheit {einheit}, punkte: [{{adressat, text}}]), adressat architekt (Gerüst, "
        "Regeln, Plattform), einheit-o (Organisation als Produkt) oder querschnitt (Controlling, Plattform und Sicherheit, Abnahme). Je Punkt entstehen eine "
        "Maßnahme und eine Nachricht an den Adressaten. Du meldest einmal je Planung und Einheit und setzt nichts selbst um: In diesem Lauf gehen nur lesende "
        "Werkzeuge und dieses. Gibt es nichts zu melden, endest du ohne Meldung.",
    ])


# --- Werkzeug (S3) ---------------------------------------------------------

def _adressat_agent(adressat, m):
    """Agent zum Adressaten: der Architekt oder der aktive E-PO der Einheit; sonst None."""
    if adressat not in ADRESSATEN:
        return None
    einheit = ADRESSATEN[adressat]
    kennung = "unternehmensarchitekt" if not einheit else ((m["units"].get(einheit) or {}).get("tandem") or {}).get("po_agent")
    daten = m["agents"].get(kennung or "")
    return kennung if daten is not None and daten.get("status") != "archiviert" else None


@kern.werkzeug("Systemblick, nur der E-AM der Einheit, nach dem Weckruf des Takts zu einer abgeschlossenen Planung: höchstens drei Punkte "
               "[{adressat: architekt|einheit-o|querschnitt, text}]. Je Punkt eine Maßnahme (Ebene einheit, Akteur der Adressat) und eine Nachricht mit "
               "Decke ask, die nicht weckt. Einmal je Planung und Einheit; du setzt nichts selbst um.")
def systemblick_melden(planung: str, einheit: str, punkte: list):
    m = kern.modell()
    wer = kern.ich(m)
    if wer["id"] != e_am(einheit, m):
        raise kern.Verweigert("nicht_e_am", einheit=einheit)
    if not punkte:
        raise kern.Verweigert("pflichtfeld_leer:punkte")
    if len(punkte) > MAX_PUNKTE:
        raise kern.Verweigert("zu_viele_punkte", hoechstens=MAX_PUNKTE, anzahl=len(punkte))
    gelesen = []
    for punkt in punkte:
        if not isinstance(punkt, dict):
            raise kern.Verweigert("punkt_ungueltig", form="{adressat, text}")
        agent = _adressat_agent(punkt.get("adressat"), m)
        if agent is None:
            raise kern.Verweigert("adressat_unbekannt", adressat=str(punkt.get("adressat"))[:64], erlaubt=list(ADRESSATEN))
        text = punkt.get("text")
        kern.pflicht(text=text)
        gelesen.append((punkt["adressat"], agent, text.strip()[:TEXT_MAX]))
    with kern.transaktion() as db:
        zeile = db.execute("SELECT status FROM planungen WHERE id = ?", (planung,)).fetchone()
        if zeile is None:
            raise kern.Verweigert("planung_unbekannt", planung=planung)
        if zeile["status"] != "abgeschlossen":
            raise kern.Verweigert("planung_nicht_abgeschlossen", planung=planung, status=zeile["status"])
        kennung_vorgang = vorgang(planung, einheit)
        if db.execute("SELECT 1 FROM nachrichten WHERE von = ? AND vorgang = ?", (wer["id"], kennung_vorgang)).fetchone():
            raise kern.Verweigert("schon_gemeldet", planung=planung, einheit=einheit)
        ts, frist = kern.jetzt_iso(), kern.in_minuten(FRIST_TAGE * 24 * 60)
        massnahmen, nachrichten = [], []
        for adressat, agent, text in gelesen:
            kennung = kern.neue_id(db, "M")
            db.execute("INSERT INTO massnahmen VALUES (?, 'einheit', ?, ?, ?, ?, 'offen', '', ?, ?, ?)",
                       (kennung, einheit, f"Systemblick {planung}: {text}", agent, frist, wer["id"], ts, ts))
            massnahmen.append(kennung)
            nachrichten.append(bus.systemnachricht(db, wer["id"], agent, CODE, kennung_vorgang, f"Systemblick {planung}, Einheit {einheit} (Maßnahme {kennung}): {text}",
                                                   decke="ask"))
        kern.nachweis("systemblick.systemblick_melden", {"planung": planung, "einheit": einheit, "adressaten": [a for a, _, _ in gelesen],
                                                         "massnahmen": massnahmen, "nachrichten": nachrichten}, db=db)
    return {"planung": planung, "einheit": einheit, "massnahmen": massnahmen, "nachrichten": nachrichten}


WERKZEUGE = [systemblick_melden]
