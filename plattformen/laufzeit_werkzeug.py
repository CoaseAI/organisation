"""S-594 (Z-40 k5, R-15 Teil C-E2, NZ-5): die zweite gleiche Verweigerung im Lauf. Verweigert die Plattform zwei Läufen der Umsetzung an derselben Story dieselbe
Fähigkeit, legt der Takt einen Außenschritt der Art werkzeug an der Story an. Bis er endet, wartet sie: kein Lauf und keine gezählte Runde. Ein Recht entsteht
dadurch nicht; was fehlt, macht oder ändert, wer den Schritt bedient, auf seinem eigenen Weg.

Gezählt wird `laeufe.verweigerte_faehigkeiten` (S-465), je Lauf einmal. Nur eine Fähigkeit ohne Ersatzweg, die nach Profil und Guard auch wirklich fehlt
(`ausfuehrbarkeit`): Hat sie ein anderer T-UT des Teams, ist er der Ausweg und es kommt kein Schritt, der auch ihn sperrte; und nie eine, an der kein Schritt etwas ändert (`OHNE_AUSWEG`). Nach einer Ablehnung kommt kein zweiter Schritt, nach einem Abschluss
erst nach zwei neuen Verweigerungen. Checked by: tests/test_c_k5_laufzeit.py."""
import json

import ausfuehrbarkeit
import aussen
import kern
import planung

VERWEIGERUNGEN = 2  # final-onext k10
ZUSTAENDE = ("bereit", "zurueck", "gezogen", "in_arbeit")


def verweigerungen(db, story, m):
    """{Fähigkeit: Zahl der Läufe der Umsetzung an dieser Story, denen sie verweigert wurde}"""
    zahl = {}
    for z in db.execute("SELECT agent, verweigerte_faehigkeiten AS v FROM laeufe WHERE story = ? AND verweigerte_faehigkeiten NOT IN ('', '[]')", (story["id"],)):
        if kern.ist_ut(z["agent"], story["team"] or "", m):
            for faehigkeit in json.loads(z["v"]):
                zahl[faehigkeit] = zahl.get(faehigkeit, 0) + 1
    return zahl


def faellig(db, story, m):
    """[(Fähigkeit, Zahl)], zu denen jetzt ein Werkzeug-Schritt fehlt, sortiert."""
    if story["ebene"] != "story" or story["status"] not in ZUSTAENDE or story["bericht_fertig"]:
        return []
    plan = planung.planung_von(db, story["id"])
    if plan is None or plan["status"] != "freigegeben" or not planung.regel_gilt(db, plan["id"], "ausfuehrbarkeit"):
        return []
    ersatzweg, ergebnis = None, []
    for faehigkeit, zahl in sorted(verweigerungen(db, story, m).items()):
        letzter = db.execute("SELECT w.zahl, a.status FROM laufzeit_werkzeuge w JOIN aussenschritte a ON a.id = w.aussenschritt "
                             "WHERE w.story = ? AND w.faehigkeit = ? ORDER BY w.zahl DESC LIMIT 1", (story["id"], faehigkeit)).fetchone()
        if zahl - (letzter["zahl"] if letzter else 0) < VERWEIGERUNGEN or (letzter and letzter["status"] != "abgeschlossen"):
            continue
        ersatzweg = ausfuehrbarkeit.faehigkeiten() if ersatzweg is None else ersatzweg
        if (ersatzweg.get(faehigkeit) is False and faehigkeit not in ausfuehrbarkeit.OHNE_AUSWEG
                and any(l["ausweg"] != ausfuehrbarkeit.AUSWEG_ROLLE for l in ausfuehrbarkeit._faehigkeit_luecken(story, faehigkeit, [], m))):
            ergebnis.append((faehigkeit, zahl))
    return ergebnis


def durchgang(m):
    """Je Durchgang des Takts, vor der Arbeit: legt die fälligen Schritte an. Liefert [(Story, Fähigkeit, AS-n)]."""
    with kern.lesen() as db:
        stories = [z["id"] for z in db.execute(
            "SELECT DISTINCT e.id FROM eintraege e JOIN laeufe l ON l.story = e.id WHERE e.ebene = 'story' AND l.verweigerte_faehigkeiten NOT IN ('', '[]') "
            f"AND e.status IN ({', '.join('?' * len(ZUSTAENDE))}) ORDER BY e.id", ZUSTAENDE)]
    ergebnis = []
    for kennung in stories:
        with kern.transaktion() as db:
            story = db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone()
            for faehigkeit, zahl in faellig(db, story, m):
                schritt = aussen.werkzeug_intern(
                    db, kennung, f"Fähigkeit {faehigkeit}: in {zahl} Läufen an {kennung} verweigert. Die Story wartet, bis dieser Schritt endet.",
                    f"Die Arbeit mit {faehigkeit} ist erledigt und das Ergebnis liegt bei, oder der Eigner des Rechts hat es auf seinem Weg erteilt; die Notiz nennt, was gilt.",
                    lambda neu: db.execute("INSERT INTO laufzeit_werkzeuge (story, faehigkeit, zahl, aussenschritt, ts) VALUES (?, ?, ?, ?, ?)",
                                           (kennung, faehigkeit, zahl, neu, kern.jetzt_iso())))
                ergebnis.append((kennung, faehigkeit, schritt))
    return ergebnis
