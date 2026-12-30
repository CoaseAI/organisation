"""Entscheidungsprotokoll 2 (S-402, Träger N-4 Teil Entscheidungspflicht, Z-38 A-k16): Entscheidungspflicht an den Zwischenschritten der Story.

Die Plattform trifft an vier Stellen eine Wahl und verlangt dort einen Eintrag des Agenten (ebene agent). Wer bucht: der Inhaber des Claims, mit
`schritt_entscheidung_buchen` (Plattform backlog, unten; S-643). Auch ein Eintrag aus `nachweis.entscheidung_buchen` zählt, wo die Rolle das Werkzeug hat.
Die Stellen:
`weg` (Wahl des Wegs: `arbeitsbaum_anlegen`, wenn der Arbeitsbaum neu entsteht), `commit` (`commit_erstellen`), `messlauf_rot` (Reaktion auf einen roten
Messlauf der Story: der nächste `commit_erstellen` oder `messlauf_anfordern` des Claim-Inhabers) und `bericht` (`bericht_abgeben`).

Der Eintrag nennt im `bezug` die Stelle: `<Story>:<Schritt>` (bei messlauf_rot `<Story>:messlauf_rot:<ML-n>`), danach darf Text folgen. Ein Eintrag trägt genau
einen Schritt (Tabelle `entscheidung_nutzung`, Hauptschlüssel die Entscheidung). Fehlt er, verweigert die Plattform mit `entscheidung_fehlt`; ein
Platzhalter (leer, nur Satzzeichen, tbd, todo, n/a, xxx, lorem, …) zählt nicht, auch nicht in Grund, Alternativen oder Quellen.

Ein- und ausgeschaltet über `platforms.entscheidungspflicht`: Liste der Schritte, die gelten; fehlt der Schlüssel, gilt keine Pflicht (Einführung ohne Bruch
für laufende Läufe; das Modell schaltet sie ein). Aus den Einträgen erzeugt `paket_schreiben` das Retro-Paket (Eingabe der Retro-Kaskade, `retro.anlegen`):
eine Datei laufzeit/retro/<Planung>-<Team>.json mit den Einträgen je Story, Zwischenschritt und Zeit; ohne Einträge entsteht keine Datei.
Checked by: `verlangen`, `paket_schreiben`; tests/test_entscheidungspflicht.py."""
import json
import re

import detail
import kern

SCHRITTE = ("weg", "commit", "messlauf_rot", "bericht")
PLATZHALTER = re.compile(
    r"(?:[\W_]*|tbd|todo|tba|n/?a|n\.a\.?|xx+|x+|lorem(?: ipsum)?.*|platzhalter|placeholder|keine?|nichts|siehe oben|wie oben|s\. ?o\.?|test|foo|bar|asdf+|später|spaeter|folgt)",
    re.I)
PAKET_ORDNER = "retro"


def _norm(text):
    return " ".join(str(text).split())


def ist_platzhalter(text):
    """Leer, nur Satzzeichen oder ein bekannter Platzhalter."""
    if not isinstance(text, str):
        return True
    return PLATZHALTER.fullmatch(_norm(text)) is not None


def aktive_schritte(m):
    liste = (m.get("platforms") or {}).get("entscheidungspflicht")
    return [s for s in liste if s in SCHRITTE] if isinstance(liste, list) else []


def _lesen(zeile):
    try:
        return json.loads(zeile)
    except (TypeError, ValueError):
        return []


def _gueltig(z):
    """Kein Feld des Eintrags ist ein Platzhalter."""
    felder = [z["entscheidung"], z["begruendung"], z["bezug"], *_lesen(z["optionen"]), *_lesen(z["quellen"])]
    return not any(ist_platzhalter(f) for f in felder)


def schluessel(story, schritt, gegenstand=""):
    return f"{story}:{schritt}" + (f":{gegenstand}" if gegenstand else "")


def _passt(bezug, praefix):
    b, p = _norm(bezug).casefold(), praefix.casefold()
    return b == p or b.startswith(p + " ")


def verlangen(db, m, wer_id, story, schritt, gegenstand=""):
    """Verbraucht den ältesten freien, gültigen Eintrag des Agenten für diese Stelle (in der Transaktion des Aufrufers: scheitert der Schritt, bleibt er frei;
    läuft der Schritt erst danach, wie bei `weg`, gibt ihn der Aufrufer mit `freigeben` zurück).
    Liefert die Kennung D-n, oder None, wenn der Schritt keine Pflicht ist. Sonst `entscheidung_fehlt`."""
    if schritt not in aktive_schritte(m):
        return None
    praefix = schluessel(story, schritt, gegenstand)
    zeilen = db.execute(
        "SELECT e.id, e.entscheidung, e.begruendung, e.optionen, b.quellen, b.bezug FROM entscheidungen e JOIN entscheidung_belege b ON b.id = e.id "
        "WHERE e.agent = ? AND e.ebene = 'agent' AND NOT EXISTS (SELECT 1 FROM entscheidung_nutzung n WHERE n.entscheidung = e.id) ORDER BY e.rowid",
        (wer_id,)).fetchall()
    passend = [z for z in zeilen if _passt(z["bezug"], praefix)]
    gut = [z for z in passend if _gueltig(z)]
    if not gut:
        raise kern.Verweigert("entscheidung_fehlt", schritt=schritt, bezug=praefix, platzhalter=bool(passend),
                              ersatz=f"`schritt_entscheidung_buchen` (Plattform backlog, eintrag_id {story}, schritt {schritt}, mit deinem Fence) mit echtem Grund, "
                                     "Alternativen und Quellen"
                                     + (" (der vorhandene Eintrag ist ein Platzhalter und zählt nicht)" if passend else "") + ", dann erneut.")
    db.execute("INSERT INTO entscheidung_nutzung (entscheidung, story, schritt, gegenstand, agent, ts) VALUES (?, ?, ?, ?, ?, ?)",
               (gut[0]["id"], story, schritt, gegenstand, wer_id, kern.jetzt_iso()))
    return gut[0]["id"]


def freigeben(db, kennung):
    """S-643 (D-411): Gibt den Eintrag wieder frei, wenn der Schritt nach dem Verbrauch außerhalb der Transaktion gescheitert ist (`weg`: Git)."""
    db.execute("DELETE FROM entscheidung_nutzung WHERE entscheidung = ?", (kennung,))


def messlauf_merken(db, m, kennung):
    """S-643 (D-411): Hält beim Anfordern eines Messlaufs fest, dass die Pflicht `messlauf_rot` gilt. Ein Lauf ohne diesen Vermerk (vor dem Einschalten) verlangt nie eine Reaktion."""
    if "messlauf_rot" in aktive_schritte(m):
        db.execute("INSERT INTO messlauf_pflicht (messlauf) VALUES (?)", (kennung,))


def roter_messlauf(db, story, wer_id):
    """Kennung des ältesten roten Messlaufs, auf den `wer_id` an der Story noch reagieren muss, sonst ''. Es zählt nur ein Lauf, den `wer_id` selbst in der
    laufenden Runde angefordert hat (auch über den Messplan, auch vor erneutem Ziehen) und der bei eingeschalteter Pflicht angefordert wurde (S-643, D-411)."""
    zeile = db.execute("SELECT l.id FROM messlaeufe l JOIN messlauf_pflicht p ON p.messlauf = l.id JOIN eintraege s ON s.id = l.story AND s.runde = l.runde "
                       "WHERE l.story = ? AND l.angefordert_von = ? AND l.zustand = 'rot' AND l.id NOT IN "
                       "(SELECT gegenstand FROM entscheidung_nutzung WHERE schritt = 'messlauf_rot' AND story = ?) ORDER BY l.rowid LIMIT 1",
                       (story, wer_id, story)).fetchone()
    return zeile["id"] if zeile else ""


@kern.werkzeug(
    "Entscheidung zu einem Zwischenschritt deiner Story buchen, bevor du ihn gehst (sonst entscheidung_fehlt). schritt: weg (vor `arbeitsbaum_anlegen`), "
    "commit (vor jedem `commit_erstellen`), messlauf_rot (nach einem roten Messlauf, den du in der laufenden Runde angefordert hast, vor dem nächsten `commit_erstellen`, `messlauf_anfordern` oder Bericht, "
    "der den Messplan anstößt; die Kennung ML-n setzt die Plattform) und bericht (vor `bericht_abgeben`, auch Zwischenstand). Nur als Claim-Inhaber mit gültigem "
    "Claim und Fence. Pflicht: entscheidung (was du tust), begruendung, optionen (Alternativen), quellen (Liste), bezug (worum es geht); leer, gleichlautend "
    "wird verweigert, ein Platzhalter (tbd, todo, n/a, …) zählt am Schritt nicht. Ein Eintrag trägt genau einen Schritt."
)
@detail.ohne_zitat
def schritt_entscheidung_buchen(eintrag_id: str, fence: int, schritt: str, entscheidung: str, begruendung: str, optionen: list, quellen: list, bezug: str):
    """S-643: der Buchungsweg der Claim-Inhaber, eng geschnitten: ebene fest agent, Stelle (`<Story>:<Schritt>`) setzt die Plattform, kein Titel, kein
    Stichtag (also nie ein Wecklauf, den ein T-UT ohne `entscheidung_pruefen` nicht abschließen könnte). Kein Lesen der Nachweiskette."""
    import nachweis  # spät: nachweis → bus → retro → entscheidungspflicht

    wer = kern.ich(kern.modell())
    if schritt not in SCHRITTE:
        raise kern.Verweigert("schritt_ungueltig", erlaubt=list(SCHRITTE))
    kern.pflicht(entscheidung=entscheidung, begruendung=begruendung, bezug=bezug)
    nachweis.felder_pruefen(entscheidung, begruendung, optionen, quellen, bezug)
    with kern.transaktion() as db:
        eintrag = db.execute("SELECT status, claim_agent, claim_ablauf, fence FROM eintraege WHERE id = ?", (eintrag_id,)).fetchone()
        if eintrag is None:
            raise kern.Verweigert("eintrag_unbekannt", id=eintrag_id)
        if eintrag["claim_agent"] != wer["id"] or eintrag["status"] not in ("gezogen", "in_arbeit"):
            raise kern.Verweigert("kein_claim")
        if eintrag["fence"] != fence:
            raise kern.Verweigert("fence_veraltet")
        if kern.zeit_lesen(eintrag["claim_ablauf"]) <= kern.jetzt():
            raise kern.Verweigert("claim_abgelaufen")
        gegenstand = ""
        if schritt == "messlauf_rot":
            gegenstand = roter_messlauf(db, eintrag_id, wer["id"])
            if not gegenstand:
                raise kern.Verweigert("kein_roter_messlauf")
        stelle = schluessel(eintrag_id, schritt, gegenstand)
        voll = f"{stelle} {_norm(bezug)}"
        kennung = nachweis.eintragen(db, wer["id"], "agent", stelle, optionen, entscheidung, begruendung, "", "", quellen, voll)
        kern.nachweis("nachweis.entscheidung_buchen", nachweis.nachweis_daten(kennung, "agent", stelle, "", voll), db=db)
    return {"id": kennung, "bezug": stelle}


def rot_verlangen(db, m, wer_id, story):
    """Reaktion auf einen roten Messlauf, falls einer offen ist und die Pflicht gilt."""
    if "messlauf_rot" not in aktive_schritte(m):
        return None
    ml = roter_messlauf(db, story, wer_id)
    return verlangen(db, m, wer_id, story, "messlauf_rot", ml) if ml else None


def retro_paket(db, team, planung=""):
    """Die Einträge der Stories des Teams (in der Planung, wenn genannt) je Story, Schritt und Zeit; [] ohne Einträge."""
    sql = ("SELECT n.story, n.schritt, n.gegenstand, n.ts AS zeit, e.id AS entscheidung, e.agent, e.entscheidung AS wahl, e.begruendung, e.optionen, b.quellen, b.bezug "
           "FROM entscheidung_nutzung n JOIN entscheidungen e ON e.id = n.entscheidung JOIN entscheidung_belege b ON b.id = e.id "
           "JOIN eintraege s ON s.id = n.story WHERE s.team = ?" + (" AND s.planung = ?" if planung else "") + " ORDER BY n.story, n.ts, n.rowid")
    return [{"story": z["story"], "schritt": z["schritt"], "gegenstand": z["gegenstand"], "zeit": z["zeit"], "entscheidung_id": z["entscheidung"], "agent": z["agent"],
             "entscheidung": z["wahl"], "begruendung": z["begruendung"], "optionen": _lesen(z["optionen"]), "quellen": _lesen(z["quellen"]), "bezug": z["bezug"]}
            for z in db.execute(sql, (team, *((planung,) if planung else ())))]


def paket_schreiben(db, team, planung):
    """Schreibt laufzeit/retro/<Planung>-<Team>.json. Ohne Einträge keine Datei: liefert dann None, sonst den Pfad."""
    eintraege = retro_paket(db, team, planung)
    if not eintraege:
        return None
    ordner = kern.laufzeit() / PAKET_ORDNER
    ordner.mkdir(parents=True, exist_ok=True)
    pfad = ordner / f"{planung}-{team}.json"
    pfad.write_text(json.dumps({"team": team, "planung": planung, "erzeugt": kern.jetzt_iso(), "eintraege": eintraege}, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    return pfad
