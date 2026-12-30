"""0.16.0, Baustein 3 (T1, T2): Team-Retro nach dem letzten Sprint eines Teams in einer Planung, Lehren nur mit Artefakt.

T1: Sind alle Stories in den Sprints eines Teams einer Planung am Ende und ist mindestens eine abgenommen, legt der Takt einmal eine Sitzung an (`anlegen`,
aus `takt.einmal` vor `faellige_arbeit`): Tabelle termine, Thema `Retro <Team> <Planung>`, von `takt`, Teilnehmer T-PO, T-AM und die Umsetzer des Teams,
Rundenlimit RUNDEN, ohne `planung` (sonst wäre es eine Schätzrunde). Die Sitzung läuft den Weg jeder Sitzung (`sitzung.durchfuehren`), die Beiträge mit der
Art `retro`. Einmal je (Team, Planung), auch nach einem Neustart: Marke `retro_termin:<Team>:<Planung>` in takt_versuche (zustand T-n). Keine Flut nach dem
Update: Fehlt die Grundlinie BEGINN, bekommt jedes schon fertige Paar die Marke mit zustand VOR, ohne Termin; das schließt alle vor 0.16.0 abgeschlossenen
Planungen ein. Checked by: `anlegen`, die Marken in `takt.BLEIBEN`; tests/test_retro_stichtag.py.

T2: `lehre_buchen` legt eine Maßnahme an (massnahmen, ebene team): `was` beginnt mit `Retro <T-n>: `. Was als Lehre zählt, auch für die Grenze LEHREN_MAX je
Retro und im Protokoll, entscheidet allein `retro_kaskade.alle_lehren`;
`notiz` beginnt mit `Artefakt: <…>` (`controlling.ARTEFAKT`), und `massnahme_nachhalten` behält diese Zeile. Ohne Artefakt keine Lehre (artefakt_fehlt).
Nur Teilnehmer der Retro buchen. Das Werkzeug hängt an der Plattform bus, weil nur backlog, bus, vorgaben und freigabe in allen Profilen der Teilnehmer stehen.
Dieses Modul importiert `bus` nicht: `bus` führt das Werkzeug in seiner Liste.
"""
import hashlib
import json
import re

import controlling
import detail
import entscheidungspflicht
import handlung_weg
import kern
import retro_kaskade
import sicherung

VON = "takt"  # Nur der Takt legt eine Retro an. `takt` ist reserviert (kern.RESERVIERTE_NAMEN), `bus.termin_anfragen` setzt immer den Aufrufer als `von`.
RUNDEN = 2
LEHREN_MAX = 3
MARKE = "retro_termin:"  # takt_versuche: retro_termin:<Team>:<Planung>, zustand T-n oder VOR
BEGINN = "retro_beginn"  # takt_versuche: Grundlinie, zustand der Zeitpunkt des ersten Durchgangs mit 0.16.0
VOR = "vor_0160"
PRAEFIX = "Retro "


def thema(team, planung):
    return f"{PRAEFIX}{team} {planung}"


def ist_retro(termin):
    """Eine Sitzung ist eine Retro, wenn der Takt sie angelegt hat und ihr Thema die Form `Retro <Team> <Planung>` hat."""
    return termin["von"] == VON and str(termin["thema"]).startswith(PRAEFIX) and len(str(termin["thema"]).split()) == 3


def teile(termin):
    """(Team, Planung) einer Retro."""
    _, team, planung = str(termin["thema"]).split()
    return team, planung


def fertige_teams(db):
    """[(Planung, Team)] für jedes Team einer laufenden oder abgeschlossenen Planung, dessen Sprints nur noch Stories am Ende haben, mindestens eine abgenommen.
    Leere Sprints zählen nicht, eine verworfene Story hält keinen Sprint offen (Eintrag 048)."""
    return [(z["planung"], z["team"]) for z in db.execute(
        "SELECT s.planung, s.team, SUM(e.status NOT IN ('abgenommen', 'verworfen')) AS offen, SUM(e.status = 'abgenommen') AS abgenommen "
        "FROM sprints s JOIN eintraege e ON e.sprint = s.id JOIN planungen p ON p.id = s.planung "
        "WHERE p.status IN ('freigegeben', 'abgeschlossen') GROUP BY s.planung, s.team HAVING offen = 0 AND abgenommen > 0 ORDER BY s.planung, s.team")]


def fertige_etappen(db):
    """[(Planung, Team, Etappe)] für jede Etappe einer laufenden oder abgeschlossenen Planung, deren Sprints bei diesem Team nur noch Stories am Ende haben,
    mindestens eine abgenommen. Ist das Team mit der ganzen Planung fertig (`fertige_teams`), deckt dessen Retro auch diese Etappe: dann steht sie hier nicht."""
    ganz = set(fertige_teams(db))
    return [(z["planung"], z["team"], z["etappe"]) for z in db.execute(
        "SELECT s.planung, s.team, s.etappe, SUM(e.status NOT IN ('abgenommen', 'verworfen')) AS offen, SUM(e.status = 'abgenommen') AS abgenommen "
        "FROM sprints s JOIN eintraege e ON e.sprint = s.id JOIN planungen p ON p.id = s.planung "
        "WHERE p.status IN ('freigegeben', 'abgeschlossen') GROUP BY s.planung, s.team, s.etappe HAVING offen = 0 AND abgenommen > 0 "
        "ORDER BY s.planung, s.team, s.etappe") if (z["planung"], z["team"]) not in ganz]


ETAPPE = re.compile(r"(PL-[0-9]+)-E([0-9]+)")


def etappen_planung(planung, etappe):
    """Der Schlüssel `Planung` im Thema einer Etappen-Retro: `PL-1-E2`, einmal je (Team, Schlüssel)."""
    return f"{planung}-E{etappe}"


# --- Anhang-Schnittstelle (S-1058, OPL-46) -----------------------------------------------------
# Andere Plattformen und Tests hängen einer Retro Daten an: `anhang_registrieren(name, funktion)`; `funktion(db, team, planung, etappe)` liefert Text (etappe ist
# leer bei der Retro nach der ganzen Planung). `anlegen` sammelt je neue Retro alle Anhänge, schreibt sie nach laufzeit/retro/anhang/<T-n>-<name>.md und nennt
# Name und sha256 im Nachweis `retro.anlegen`. Ein Anhang, der scheitert, bricht die Retro nicht ab: sein Text ist der Fehler.
ANHANG_NAME = re.compile(r"[a-z][a-z0-9_]{0,40}")
ANHANG_ORDNER = "retro/anhang"
ANHAENGE = {}


def anhang_registrieren(name, funktion):
    if not isinstance(name, str) or ANHANG_NAME.fullmatch(name) is None or not callable(funktion):
        raise kern.Verweigert("anhang_ungueltig", name=str(name))
    ANHAENGE[name] = funktion


def anhang_entfernen(name):
    ANHAENGE.pop(name, None)


def anhaenge_schreiben(db, termin_id, team, planung, etappe=""):
    """Schreibt die Anhänge der Retro; liefert [{name, sha256}] in der Reihenfolge der Namen."""
    geschrieben = []
    for name in sorted(ANHAENGE):
        try:
            text = str(ANHAENGE[name](db, team, planung, etappe))
        except Exception as fehler:  # noqa: BLE001 - ein Anhang darf den Takt nie stoppen
            text = f"Anhang nicht lieferbar: {type(fehler).__name__}"
        text = sicherung.bereinigen(text).strip() + "\n"
        ordner = kern.laufzeit() / ANHANG_ORDNER
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / f"{termin_id}-{name}.md").write_text(text, encoding="utf-8")
        geschrieben.append({"name": name, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()})
    return geschrieben


def anhang_pfade(termin_id):
    ordner = kern.laufzeit() / ANHANG_ORDNER
    return sorted(ordner.glob(f"{termin_id}-*.md")) if ordner.is_dir() else []


def teilnehmer(team, m):
    """T-PO, T-AM und die Umsetzer des Teams, nur aktive, ohne Doppel (ein T-PO kann zwei Teams führen)."""
    daten = m["teams"].get(team) or {}
    namen = [daten.get("po_agent"), daten.get("teamcoach_agent"), *daten.get("umsetzung", [])]
    return [n for n in dict.fromkeys(namen) if n and n in m["agents"] and m["agents"][n].get("status") != "archiviert"]


def anlegen(m):
    """Je Durchgang des Takts, vor `faellige_arbeit`, damit die Sitzung im selben Durchgang läuft. Liefert die neuen Termine.
    Ein Team, das im Modell fehlt oder weniger als zwei aktive Teilnehmer hat, bekommt keine Retro und keine Marke: Kommt es zurück, folgt sie.
    S-1640: Die Retros je Etappe und je Planung entstehen bei jeder Stellung des Schalters; mit `retro_kaskade.ein` kommt die Retro je Ziel dazu."""
    ziel_ein = retro_kaskade.ein(m)
    neu = []
    with kern.transaktion() as db:
        if not ziel_ein:
            retro_kaskade.abgeschaltet(db)
        beginn = db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (BEGINN,)).fetchone() is not None
        marken = {z["schluessel"] for z in db.execute("SELECT schluessel FROM takt_versuche WHERE substr(schluessel, 1, ?) = ?", (len(MARKE), MARKE))}
        vorher = []
        paare = [*fertige_teams(db), *((etappen_planung(p, n), t) for p, t, n in fertige_etappen(db))]
        for planung_id, team in paare:
            schluessel = f"{MARKE}{team}:{planung_id}"
            if schluessel in marken:
                continue
            if not beginn:
                db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 0)", (schluessel, VOR))
                vorher.append(f"{team}:{planung_id}")
                continue
            namen = teilnehmer(team, m)
            if len(namen) < 2:
                continue
            kennung = kern.neue_id(db, "T")
            ts = kern.jetzt_iso()
            db.execute("INSERT INTO termine (id, thema, story, runden, teilnehmer, zeitpunkt, verschiebungen, status, von, erstellt) "
                       "VALUES (?, ?, '', ?, ?, ?, 0, 'angefragt', ?, ?)", (kennung, thema(team, planung_id), RUNDEN, json.dumps(namen), ts, VON, ts))
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 0)", (schluessel, kennung))
            treffer = ETAPPE.fullmatch(planung_id)
            basis, etappe = (treffer.group(1), treffer.group(2)) if treffer else (planung_id, "")
            paket = None if etappe else entscheidungspflicht.paket_schreiben(db, team, planung_id)  # S-402: Einträge der Zwischenschritte als Eingabe der Retro; ohne Einträge keine Datei
            anhaenge = anhaenge_schreiben(db, kennung, team, basis, etappe)
            kern.nachweis("retro.anlegen", {"id": kennung, "team": team, "planung": planung_id, "teilnehmer": namen, "runden": RUNDEN,
                                            **({"paket": paket.name} if paket else {}), **({"etappe": etappe} if etappe else {}),
                                            **({"anhaenge": anhaenge} if anhaenge else {})}, akteur="takt", db=db)
            neu.append(kennung)
        if not beginn:
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, ?, 0)", (BEGINN, kern.jetzt_iso(), len(vorher)))
            if vorher:  # Ohne unterdrückte Retro keine Zeile in der Kette, sonst stünde sie in jeder frischen Firma im ersten Durchgang.
                kern.nachweis("retro.beginn", {"id": BEGINN, "ohne_retro": vorher}, akteur="takt", db=db)
    if ziel_ein:  # S-608 (G-58): eigene Transaktion, eigene Marken `retro_termin:<Z-n>:…`; Doppel zur Planung sind gewollt
        neu += retro_kaskade.anlegen(m)
    return neu


def auftrag(termin, runde=1):
    """Zusatz zum Auftrag eines Beitrags in einer Retro (`sitzung._prompt`). S-608: in der Kaskade der Block der Runde."""
    if retro_kaskade.ist_kaskade(termin):
        return retro_kaskade.auftrag(termin, runde)
    team, planung = teile(termin)
    anhang = anhang_pfade(termin["id"])
    zusatz = ("Anhänge zur Retro: " + ", ".join(f"laufzeit/{ANHANG_ORDNER}/{p.name}" for p in anhang) + ". ") if anhang else ""
    return (zusatz + f"Das ist die Retro des Teams {team} zur Planung {planung}, nach dem letzten Sprint. Was hat getragen, was hat gebremst? Eine Lehre buchst du mit "
            f"`lehre_buchen` (team {team}, planung {planung}, lehre, artefakt, akteur, frist). artefakt ist Pflicht und nennt, wo die Lehre wirkt: ein Pfad im "
            f"Produkt oder Gerüst, eine Linter-Regel, ein Test, ein Kriterium oder ein Playbook. Ohne Artefakt ist es keine Lehre. Höchstens {LEHREN_MAX} Lehren "
            "je Retro für das ganze Team, lies vorher im Protokoll, was schon gebucht ist.")


def _ebene_pruefen(team, planung, ziel, ebene, m):
    """S-608: Der Schlüssel Ziel gilt nur über `ziel`, der Schlüssel Planung nur über `planung`; so trägt jede Lehre zu einem Ziel alle Pflichten der Kaskade."""
    if ebene not in ("team", "einheit"):
        raise kern.Verweigert("ebene_ungueltig", erlaubt=["team", "einheit"])
    if not ziel:
        if ebene != "team" or retro_kaskade.ZIEL.fullmatch(planung):
            raise kern.Verweigert("retro_unbekannt", team=team, planung=planung)
        return
    if planung:
        raise kern.Verweigert("ziel_oder_planung")
    if ebene == "einheit" and not retro_kaskade.lehren_einheit(m):
        raise kern.Verweigert("retro_ebene_aus", ebene=ebene)
    if retro_kaskade.ZIEL.fullmatch(ziel) is None or (team in m["teams"]) != (ebene == "team"):
        raise kern.Verweigert("retro_unbekannt", team=team, ziel=ziel)


@kern.werkzeug("Lehre aus einer Team-Retro als Maßnahme buchen (0.16.0). Nur Teilnehmer der Retro `Retro <team> <planung>`, höchstens drei je Retro. "
               "artefakt ist Pflicht: wo die Lehre wirkt (Pfad im Produkt oder Gerüst, Linter-Regel, Test, Kriterium, Playbook). akteur setzt sie bis frist um; frist liegt in der Zukunft, höchstens 30 Tage ab heute. "
               "Retro-Kaskade (S-608): Eine Retro zu einem Ziel nennt `ziel` (dann bleibt planung leer) und `ebene` team oder einheit (team ist dann die Einheit) "
               "und als `bezug` genau eine Kennung aus dem Paket der Retro (S-609).")
@detail.ohne_zitat
def lehre_buchen(team: str, planung: str, lehre: str, artefakt: str, akteur: str, frist: str, ziel: str = "", ebene: str = "team", bezug: str = ""):
    m = kern.modell()
    wer = kern.ich(m)
    kern.pflicht(team=team, lehre=lehre, **({"ziel": ziel} if ziel else {"planung": planung}))
    _ebene_pruefen(team, planung, ziel, ebene, m)
    if not isinstance(artefakt, str) or not artefakt.strip():
        raise kern.Verweigert("artefakt_fehlt", ersatz="Pfad im Produkt oder Gerüst, Linter-Regel, Test, Kriterium oder Playbook, an dem die Lehre wirkt")
    kern.agent(akteur, m)
    retro_kaskade.lehre_frist_pruefen(m, frist, kaskade=bool(ziel))  # Entscheidung 154: Zukunft, höchstens 30 Tage, Kaskade enger
    with kern.transaktion() as db:
        termin = db.execute("SELECT * FROM termine WHERE von = ? AND thema = ?", (VON, thema(team, ziel or planung))).fetchone()
        if termin is None:
            raise kern.Verweigert("retro_unbekannt", team=team, **({"ziel": ziel} if ziel else {"planung": planung}))
        if wer["id"] not in json.loads(termin["teilnehmer"]):
            raise kern.Verweigert("nicht_teilnehmer", termin=termin["id"])
        if ziel:  # S-609 (H-52, T-76): vor der Grenze LEHREN_MAX, geschrieben ist noch nichts
            bezug = retro_kaskade.bezug_pruefen(termin, bezug)
        artefakt = " ".join(artefakt.split())  # eine Zeile, damit sie keine Zeile `Bezug: ` oder `Beleg: ` mitbringt
        praefix = f"{PRAEFIX}{termin['id']}: "
        gebucht = len(retro_kaskade._lehren(db, termin["id"]))
        if gebucht >= LEHREN_MAX:
            raise kern.Verweigert("zu_viele_lehren", hoechstens=LEHREN_MAX, termin=termin["id"])
        kennung = kern.neue_id(db, "M")
        ts = kern.jetzt_iso()
        db.execute("INSERT INTO massnahmen VALUES (?, ?, ?, ?, ?, ?, 'offen', ?, ?, ?, ?)",
                   (kennung, ebene, team, praefix + lehre.strip(), akteur, frist, controlling.ARTEFAKT + artefakt.strip() + (f"\n{controlling.BEZUG}{bezug}" if ziel else ""), wer["id"], ts, ts))
        kern.nachweis("retro.lehre_buchen", {"id": kennung, "sitzung": termin["id"], "team": team, "planung": planung, "akteur": akteur, "frist": frist,
                                             "artefakt": artefakt.strip(), **({"ziel": ziel, "ebene": ebene, "bezug": bezug} if ziel else {})}, db=db)
    return {"id": kennung, "termin": termin["id"], "lehren": gebucht + 1, "hoechstens": LEHREN_MAX}


WERKZEUGE = [lehre_buchen]


# --- Protokoll (S-615, G-63; kein MCP) ------------------------------------------
# Das Protokoll einer Retro entsteht ohne Zutun beim Beenden der Sitzung (`sitzung.durchfuehren`): Der Schlussabschnitt steht vor dem Versand an die Teilnehmer
# und vor der Prüfsumme in der Datei, `sitzung.beendet` nennt deren sha256. Abruf: `./firma retro protokoll <T-n>`. Retros von vor S-615 haben keine Prüfsumme
# und bleiben abrufbar. Checked by: `schlussabschnitt`, `protokoll_mensch`; tests/test_c_k16_lage.py.
BESTAND = "ohne Prüfsumme (Bestand)"
ABSCHLUSS = "## Abschluss der Retro"
TRENNER = " · "


def protokoll_pfad(termin_id):
    return kern.laufzeit() / "sitzungen" / termin_id / "protokoll.md"


def protokoll_sha256(termin_id):
    return hashlib.sha256(protokoll_pfad(termin_id).read_bytes()).hexdigest()


def _paket(termin_id):
    """Name und sha256 des Pakets (S-402), das `anlegen` im Nachweis `retro.anlegen` nennt; `-` ohne Paket. Ein genanntes, aber nicht lesbares Paket bleibt genannt.
    In der Kaskade (S-608) gilt der sha256 der Kette; weicht die Datei inzwischen ab oder fehlt sie, steht das daneben."""
    beleg = next((e for e in reversed(kern.nachweise_lesen()) if e["art"] == "retro.anlegen" and e["ergebnis"] == "DECIDED"
                  and e["daten"].get("id") == termin_id), None)
    name = beleg["daten"].get("paket") if beleg else None
    if not name:
        return "-"
    soll = beleg["daten"].get("sha256")
    try:
        sha256 = hashlib.sha256((kern.laufzeit() / entscheidungspflicht.PAKET_ORDNER / name).read_bytes()).hexdigest()
    except OSError:
        return f"{name} · sha256 {soll or '-'} (nicht lesbar)"
    if soll and soll != sha256:
        return f"{name} · sha256 {soll} (Datei weicht ab: {sha256})"
    return f"{name} · sha256 {sha256}"


def schlussabschnitt(db, termin_id):
    """Paket und gebuchte Lehren der Retro, auch bei 0 Lehren."""
    lehren = retro_kaskade._lehren(db, termin_id)
    zeilen = ["", ABSCHLUSS, "", f"paket: {_paket(termin_id)}", f"lehren: {len(lehren)}"]
    for z in lehren:
        artefakt = next((n[len(controlling.ARTEFAKT):] for n in z["notiz"].splitlines() if n.startswith(controlling.ARTEFAKT)), "-")
        zeilen.append(sicherung.bereinigen(f"- {z['id']}{TRENNER}Artefakt: {artefakt} · Akteur: {z['akteur']} · Frist: {z['frist']}"))
    return "\n".join(zeilen) + "\n"


@kern.antwortet
def protokoll_mensch(mensch, termin_id):
    """`./firma retro protokoll <T-n>`: nur der Gründer im eigenen Terminal. Liest nur. Ein abweichender sha256 verweigert, ein fehlender heißt Bestand.
    `nachtrag` nennt die Lehren, die erst nach dem Schlussabschnitt gebucht sind: `lehre_buchen` prüft den Status der Sitzung nicht, das Protokoll bleibt, wie es
    versendet und geprüft ist."""
    handlung_weg.lesen_nur_terminal(mensch, "retro.protokoll")
    with kern.lesen() as db:
        termin = db.execute("SELECT * FROM termine WHERE id = ?", (termin_id,)).fetchone()
        lehren = [z["id"] for z in retro_kaskade._lehren(db, termin_id)]
    if termin is None or not ist_retro(termin):
        raise kern.Verweigert("retro_unbekannt", termin=termin_id)
    if termin["status"] != "beendet":
        raise kern.Verweigert("status_falsch", status=termin["status"])
    beleg = next((e for e in reversed(kern.nachweise_lesen()) if e["art"] == "sitzung.beendet" and e["ergebnis"] == "DECIDED"
                  and e["daten"].get("id") == termin["id"]), None)
    if beleg is None:
        raise kern.Verweigert("retro_protokoll_ohne_nachweis")
    try:
        roh = protokoll_pfad(termin["id"]).read_bytes()
    except OSError:
        raise kern.Verweigert("retro_protokoll_fehlt") from None
    sha256 = hashlib.sha256(roh).hexdigest()
    soll = beleg["daten"].get("protokoll_sha256", "")
    if soll and soll != sha256:
        raise kern.Verweigert("retro_protokoll_veraendert")
    # Die Beiträge sind Text von Agenten: keine Steuerzeichen ins Terminal.
    text = "".join(c if c in "\n\t" or c.isprintable() else "?" for c in roh.decode("utf-8", errors="replace"))
    abschluss = text.rpartition(f"\n{ABSCHLUSS}\n")[2].splitlines() if soll else []  # Bestand hat keinen Schlussabschnitt, also keinen Nachtrag
    nachtrag = [k for k in lehren if not any(z.startswith(f"- {k}{TRENNER}") for z in abschluss)] if soll else []
    return {"id": termin["id"], "sha256": sha256, "kopf": f"sha256 {sha256}" if soll else BESTAND, "text": text, "nachtrag": nachtrag}
