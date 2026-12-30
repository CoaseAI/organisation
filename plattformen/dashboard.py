"""Dashboards als erzeugte Markdown-Dateien in laufzeit/dashboards/. Werte kommen aus Tabellen und Kette, nicht aus Aussagen von Agenten. Lesen, nicht steuern."""
import json
import math
import sys
from collections import Counter
from datetime import timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import backlog
import buchung
import controlling
import einspielsperre
import ergebnisse
import kern
import launcher
import planung
import tokenbericht
import vollmacht

JUENGSTE = 15


def _tabelle(kopf, zeilen):
    if not zeilen:
        return "keine\n"
    text = "| " + " | ".join(kopf) + " |\n|" + "---|" * len(kopf) + "\n"
    for zeile in zeilen:
        text += "| " + " | ".join(str(w).replace("|", "/").replace("\n", " ") for w in zeile) + " |\n"
    return text


def rahmen_status():
    try:
        return json.loads(kern.rahmen_pfad().read_text(encoding="utf-8")).get("status", "unbekannt")
    except (OSError, ValueError):
        return "unlesbar"


def stand():
    """Kennzahlen der Firma als Daten, für Status, Lage, Dashboard und Bericht. Keine Inhalte aus Arbeitsergebnissen."""
    m = kern.modell()
    kette = kern.kette_pruefen()
    with kern.lesen() as db:
        backlog = Counter((z["ebene"], z["status"]) for z in db.execute("SELECT ebene, status FROM eintraege"))
        freigaben = kern.zeilen(db.execute("SELECT id, art, von, erstellt FROM freigaben WHERE status = 'offen' ORDER BY erstellt, id"))
        # Eintrag 052: offene Außenschritte ohne Freitext; stand() fließt in den Bericht an die Grundstruktur
        aussenschritte = kern.zeilen(db.execute("SELECT id, art, bezug, status, bediener, von, erstellt FROM aussenschritte WHERE status IN ('anfrage', 'in_arbeit') ORDER BY rowid"))
        laeufe = kern.zeilen(db.execute(
            "SELECT run, agent, modell, story, topf, einheit, ende, dauer_ms, turns, kosten_usd, is_error, permission_denials FROM laeufe ORDER BY ende DESC, run DESC LIMIT ?", (JUENGSTE,)))
        sperren = kern.zeilen(db.execute("SELECT agent, gegenstand, run, ablauf FROM sperren WHERE ablauf > ?", (kern.jetzt_iso(),)))
        # Eintrag 048: Ein Einwand an einem verworfenen Eintrag hält die Ampel nicht. Für abgenommene bleibt es, wie es ist (ablauf-18).
        einwaende = db.execute("SELECT COUNT(*) FROM befunde WHERE art = 'einwand' AND geschlossen IS NULL "
                               "AND eintrag NOT IN (SELECT id FROM eintraege WHERE status = 'verworfen')").fetchone()[0]
        # Eintrag 048: Verwerfungen ohne Grund. stand() fließt in den Bericht an die Grundstruktur, dort stehen nie Texte.
        verworfen = [{"id": z["id"], "eintrag": z["eintrag"], "betroffen": len(json.loads(z["betroffen"])), "mensch": z["mensch"], "ts": z["ts"]}
                     for z in db.execute("SELECT id, eintrag, mensch, betroffen, ts FROM verwerfungen ORDER BY rowid")]
        meinungen = db.execute("SELECT COUNT(*) FROM befunde WHERE art = 'meinung'").fetchone()[0]
        einschraenkungen = kern.zeilen(db.execute("SELECT id, art, ziel, von, ts FROM einschraenkungen WHERE status = 'aktiv' ORDER BY ts, id"))
        menschen = db.execute("SELECT an, COUNT(*) AS n FROM nachrichten WHERE status = 'offen' AND an IN ('gruender', 'sparring') GROUP BY an").fetchall()
        summen = db.execute("SELECT COUNT(*) AS laeufe, COALESCE(SUM(kosten_usd), 0) AS kosten, COALESCE(SUM(dauer_ms), 0) AS dauer, COALESCE(SUM(is_error), 0) AS fehler FROM laeufe").fetchone()
        ziele_fortschritt = fortschritt(db)  # 0.15.0, Baustein d (Spec D3): nur Zahlen und Kennungen
        etappen = etappen_lage(db)  # S-718 (E7-a): nur Zahlen, Kennungen und feste Zustände
        beim = beim_architekten(db)  # S-664 (E7-e2): nur Kennungen, Arten, Zahlen und feste Werte
        rueckgaben = rueckgaben_lage(db)  # 0.15.0, Baustein d (Spec D5): nur Codes und Kennungen
        trag = tragfaehigkeit(db, m)  # 0.15.0, Baustein d (Spec D4): Zahlen, feste Schwellen und Akteure
    # Auch die Prüfzelle und die Fehlerinjektion: Sie haben keine Datei unter model/units, brauchen aber Budget. Stab und Architekt laufen im eigenen Topf.
    einheiten = sorted((set(m["units"]) | {a.get("unit") for a in m["agents"].values() if a.get("status") != "archiviert" and a.get("unit")}) - {"stabs", "architekt"})
    budget = [{"einheit": e, "topf": t, **controlling.rest_im_topf(e, t)} for e in einheiten for t in controlling.TOEPFE]
    try:
        verweigert = [e for e in kern.nachweise_lesen() if e["ergebnis"] == "REFUSED"]
    except ValueError:  # Kaputte Zeile: Die Kette meldet es selbst als defekt, die Lage bleibt lesbar.
        verweigert = []
    return {
        "zeit": kern.jetzt_iso(), "version": str(m.get("organisation", {}).get("version", "")), "stop": kern.stop_aktiv(), "rahmen": rahmen_status(), "kette": kette,
        "notbremse": launcher.notbremse(),  # 0.13.0, Block 1 (b5-8): {ursache, anzahl, run, seit} oder None
        "backlog": sorted((e, s, n) for (e, s), n in backlog.items()), "freigaben": freigaben, "aussenschritte": aussenschritte, "laeufe": laeufe, "sperren": sperren, "aktive_laeufe": [a["run"] for a in launcher.aktive_laeufe()],
        "einwaende_offen": einwaende, "meinungen": meinungen, "verworfen": verworfen, "einschraenkungen": einschraenkungen, "fuer_menschen": {z["an"]: z["n"] for z in menschen},
        "summen": dict(summen), "budget": budget, "steuerung_rest_usd": controlling.steuerung_rest_usd(),
        "wochenbudget": controlling.wochenbudgets_lage(),  # 0.16.6, Teil 2: je Einheit mit Wochenbudget Plan, Ist, Rest der ISO-Woche in USD, nur Zahlen
        "ziele": controlling.ziele_uebersicht(),  # 0.13.0, Block 7b: je Ziel und Topf über alle Planungen, nur Kennungen und Zahlen
        "fortschritt": ziele_fortschritt, "etappen": etappen, "beim_architekten": beim, "rueckgaben": rueckgaben, "tragfaehigkeit": trag,
        "verweigert_je_art": Counter(e["art"] for e in verweigert).most_common(), "guard_sperren": [e for e in verweigert if e["art"] == "guard.sperre"][-JUENGSTE:],
    }


def _ampel(s):
    if not s["kette"]["ok"]:
        return "ROT: Nachweiskette defekt"
    if s["stop"]:
        return "ROT: STOP aktiv"
    bremse = s["notbremse"] if "notbremse" in s else launcher.notbremse()  # 0.13.0, Block 1 (b5-8): Der Takt startet nichts bis `./firma start`.
    if bremse:
        return f"ROT: Notbremse des Takts ({bremse['ursache']})"
    # Nachtrag zu Block 7b (Richtung Gruender 14.11., b7b-5): Mehrkosten eines Ziels über alle Planungen machen GELB, ohne Sperre. Dieselbe Marke wie in der
    # Übersicht (`controlling.ziele_uebersicht`, `MEHRKOSTEN_AB`), nach allen Gründen für ROT; bei anderen Gründen für GELB steht sie dahinter.
    mehrkosten = _mehrkosten_text(controlling.ziele_offen(s["ziele"] if "ziele" in s else controlling.ziele_uebersicht()))
    zusatz = f"; {mehrkosten}" if mehrkosten else ""
    if s["einwaende_offen"] or any(b["warnung"] for b in s["budget"]):
        return "GELB: offene Einwände oder Budget über 80 %" + zusatz
    woche = [w["einheit"] for w in (s["wochenbudget"] if "wochenbudget" in s else controlling.wochenbudgets_lage()) if w["erreicht"]]
    if woche:  # 0.16.6, Teil 2: Läufe der Einheit warten bis zum Wochenwechsel; es handelt Gruender (D17)
        return f"GELB: Wochenbudget erreicht ({', '.join(woche)}), es handelt {controlling.WOCHENBUDGET_AKTEUR}" + zusatz
    with kern.lesen() as db:  # 0.13.0, Block 1 (e046-9): nur gemeldete Fälle, die noch gelten, samt Budget-Stopps und Meldemarken
        stehend = backlog.gemeldet_aktuell(db)
    if stehend:
        return "GELB: Arbeit steht, siehe unten" + zusatz
    if mehrkosten:
        return f"GELB: {mehrkosten}"
    return "GRÜN"


MEHRKOSTEN_WER = ("Mehrkosten entscheidet Gruender: das Zielbudget anpassen (`./firma plan ziel <Ziel> <Topf> <Euro> --mensch gruender`), das Ziel nachplanen "
                  "(`./firma ziel nachplanen`) oder verwerfen (`./firma verwerfen`). Der Stab bereitet es vor.")


def _mehrkosten_text(ziele):
    """„Mehrkosten Z-n (Topf): Ist … EUR bei Budget … EUR über alle Planungen, … EUR darüber“ je Zeile mit Mehrkosten, sonst leer."""
    teile = [f"{z['ziel']} ({z['topf']}): Ist {z['ist_gesamt_eur']:.2f} EUR bei Budget {z['budget_gesamt_eur']:.2f} EUR über alle Planungen, "
             f"{z['ist_gesamt_eur'] - z['budget_gesamt_eur']:.2f} EUR darüber" for z in ziele if z.get("mehrkosten")]
    return ("Mehrkosten " + "; ".join(teile)) if teile else ""


def _geld(wert):
    return "-" if wert is None else f"{wert:.2f}"


# --- 0.15.0, Baustein d (Spec D1): „Bei dir“ ---------------------------------------------------------------------------------------------------------
# Was Gruender entscheiden oder tun muss, gerechnet aus Tabellen zum Zeitpunkt, ohne Modell. Je Punkt Ziel, Schritt mit Befehl, Wozu und Danach.
# Regel (erzwingt `bei_dir`, `_bei_dir_text`): `./firma status` und `./firma lage` zeigen alle Punkte, je eine Zeile (S-1742); Tagesblatt und Bericht an die
# Grundstruktur kürzen auf höchstens BEI_DIR_ZEILEN mit „und n weitere“. Rangfolge blockiert Arbeit → Alter (älteste zuerst) → gebundene Kosten des
# Ziels (USD aus `laeufe`). Wozu (Text aus `freigaben.warum`, `aussenschritte.zweck`, `nachrichten.inhalt`) und Danach
# stehen nur mit `mit_text` (lokal: `./firma status`, `./firma lage`, `laufzeit/dashboards/`), nie in `stand()` und nie im Bericht an die Grundstruktur.
# Akteur jeder Zeile: Gruender (das Sparring kann ablehnen, wo der Befehl es nennt). Checked by: tests/test_dashboard_bei_dir.py (BeiDir).
BEI_DIR_ZEILEN = 5
WOZU_MAX = 120  # so viele Zeichen Wozu je Zeile; der volle Text steht unter dem Befehl
# Danach je Art, feste Tabelle (Spec D1, F-d2: kein Feld `danach`). Schlüssel: freigabe:<art>, aussenschritt:<art> und die Arten ohne Tabelle dahinter.
# Was nach dem Erteilen, Bedienen oder Entscheiden geschieht, nicht nach dem Ablehnen. Checked by: test_dashboard_bei_dir.BeiDir.test_danach_fuer_jede_art.
DANACH = {
    "freigabe:ziel": "Das Ziel ist freigegeben, die nächste Planung (`./firma planung starten`) nimmt es auf.",
    "freigabe:planung": "Die Planung ist freigegeben, der Takt weckt die Teams für die erste Etappe.",
    "freigabe:rahmen": "Der Rahmen gilt, der Stab handelt mit den Verben darin.",
    "freigabe:budget": "Das Budget gilt, der Takt vergibt wartende Arbeit wieder.",
    "freigabe:kosten": "Der Kostenposten gilt, das Controlling rechnet damit.",
    "freigabe:aktion": "Der Antragsteller führt die Aktion aus und meldet das Ergebnis.",
    "freigabe:regel": "Die Regel gilt für die genannten Agenten.",
    "freigabe:architekt": "Der Stab startet den Lauf des Architekten mit genau diesem Auftrag.",
    "freigabe:organisation": "Die Version der Organisation darf übernommen werden, danach folgt das Update der Firma.",
    "freigabe:kriterium": "Die neue Fassung des Kriteriums gilt, Prüflauf und Fachreview der Story sind neu fällig.",
    "aussenschritt:werkzeug": "Das Ergebnis liegt am Außenschritt, der Takt weckt die wartende Arbeit einmal.",
    "aussenschritt:messung": "Das Ergebnis je Kriterium wird gesetzt, die Zielabnahme ist frei.",
    "aussenschritt:review": "Der Befund liegt am Außenschritt, der Takt weckt die wartende Arbeit einmal.",
    "aussenschritt:probe": "Das Protokoll der Probe liegt am Außenschritt, der Takt weckt die wartende Arbeit einmal.",
    "aussenschritt:sonstiges": "Das Ergebnis liegt am Außenschritt, der Takt weckt die wartende Arbeit einmal.",
    "aussenschritt:go": "Das Go gilt für genau dieses Paket, danach ist die Ablage frei (`./firma aussen ablegen`).",
    "eskalation": "Der Absender liest deine Antwort und setzt fort, schneidet neu oder verwirft.",
    "offen_nach_planung": "Abgenommen ist das Ziel am Ende, nachgeplant nimmt die nächste Planung es auf, verworfen fallen die offenen Nachfahren mit.",
    "halt": "Fortgesetzt gibt es genau eine weitere Runde, der Takt vergibt die Story wieder.",
    "stab_steht": "Der Takt weckt den Stab für diesen Fall erst wieder, wenn sich der Zustand ändert; der Punkt fällt, wenn der Fall nicht mehr gemeldet ist.",
    "go_selbst": "Mit deinem Go ist die Ablage frei; wartende go-Schritte prüft der Stab wieder, sobald das Modell gepinnt ist.",
    "zielbudget": "Mit Budget für die laufende Planung vergibt der Takt die wartende Arbeit am Ziel wieder.",
    "mehrkosten": "Mit angepasstem Budget fällt der Hinweis Mehrkosten, nachgeplant oder verworfen ändert sich das Ziel selbst.",
}
FREIGABE_BLOCKIERT = ("planung", "budget", "kriterium")  # Arten, an denen wartende Arbeit hängt: Teams der Planung, Budget, Story mit Antrag
# Markierung, wenn kein Ziel ableitbar ist: nie eine leere Zelle (Bestandsaufnahme, Teil F, test_cli N)
OHNE_ZIEL = "ohne Ziel"
# Prüfung zu 0.15.0 (betrieb-ad-2): Systemmeldungen des Takts an Gruender (info.system.notice), auf die er handeln muss. Erkannt an den Marken, die der Takt
# ohnehin in `takt_versuche` schreibt, nie am Text; je Fall ein Punkt mit der jüngsten offenen Meldung des Takts an Gruender zu diesem Vorgang:
# - stab_steht: `takt._melden` für eine Arbeit des Stabs (Schlüssel `<art>:stabs-agent:<Gegenstand>`, gemeldet 1, nach `backlog.marke_gilt` gültig, wie in
#   „Geweckt ohne Wirkung“); die Meldung trägt den Gegenstand als Vorgang. Andere Agenten nicht: Deren Meldung an Gruender (`auch_an`) ist der Punkt halt.
# - go_selbst: `takt._go_pruefung_melden`, Marke `go_modell:<Modell>`, Vorgang `go_pruefung` (GO_PRUEFUNG_VORGANG).
# Nicht hier: die Meldung zur Marke `go_geaendert:<AS-n>`. Der go-Schritt hat den Bediener Gruender und steht schon als Punkt aussenschritt:go.
# Fällt die Marke (der Takt räumt sie, wenn der Fall nicht mehr besteht), fällt der Punkt. Rein Informatives (tagesblatt:*, aussen_protokoll:*, alles ohne
# eine dieser Marken) steht nie hier. Die Präfixe stehen hier, weil dashboard takt nicht importiert (takt → tagesblatt → dashboard); Checked by:
# tests/test_takt_meldungen_betrieb.py (in takt.GO_MARKEN und gleich aussen.STAB_ID).
TAKT_STAB = "stabs-agent"
GO_MODELL_MARKE = "go_modell:"
GO_PRUEFUNG_VORGANG = "go_pruefung"


def _takt_meldung(db, vorgang):
    """Jüngste offene Systemmeldung des Takts an Gruender zu `vorgang`, sonst None."""
    return db.execute("SELECT id, vorgang, inhalt, erstellt FROM nachrichten WHERE an = 'gruender' AND von = 'takt' AND status = 'offen' "
                      "AND code = 'info.system.notice' AND vorgang = ? ORDER BY erstellt DESC, id DESC LIMIT 1", (vorgang,)).fetchone()


def _takt_handlungen(db):
    """[(art, Meldung)] nach der Regel oben, je Fall höchstens eine Meldung."""
    faelle = []
    for z in db.execute("SELECT schluessel, zustand, gemeldet FROM takt_versuche ORDER BY schluessel").fetchall():
        schluessel = z["schluessel"]
        if schluessel.startswith(GO_MODELL_MARKE):
            faelle.append(("go_selbst", GO_PRUEFUNG_VORGANG))
        elif z["gemeldet"] and not schluessel.startswith(backlog.OHNE_ANZEIGE) and schluessel.count(":") >= 2:
            _, agent, gegenstand = schluessel.split(":", 2)
            if agent == TAKT_STAB and backlog.marke_gilt(db, schluessel, z["zustand"]):
                faelle.append(("stab_steht", gegenstand))
    aus = []
    for art, vorgang in dict.fromkeys(faelle):
        meldung = _takt_meldung(db, vorgang)
        if meldung is not None and all(m["id"] != meldung["id"] for _, m in aus):
            aus.append((art, meldung))
    return aus


def _danach(art):
    """Danach aus der festen Tabelle. Eine neue Art ohne Eintrag fällt hier nicht still aus: Sie zeigt, dass die Tabelle nachgezogen werden muss."""
    return DANACH.get(art, "nicht beschrieben (Tabelle `dashboard.DANACH` nachziehen)")


def _ziel_der_freigabe(db, gegenstand):
    """Ziel einer Freigabe aus ihrem Gegenstand (JSON): Eintrag, Story oder Ziel direkt, Budget der Ebene ziel, eine Planung über ihr erstes Ziel, eine
    Zustimmung über ihre Story. Sonst leer."""
    try:
        g = json.loads(gegenstand or "{}")
    except ValueError:
        return ""
    if not isinstance(g, dict):
        return ""
    for feld in ("eintrag", "story", "ziel"):
        if isinstance(g.get(feld), str) and g[feld]:
            return buchung.ziel_von(db, g[feld])
    if g.get("ebene") == "ziel" and isinstance(g.get("id"), str):
        return g["id"]
    if isinstance(g.get("planung"), str):
        zeile = db.execute("SELECT ziel FROM planung_ziele WHERE planung = ? ORDER BY ziel LIMIT 1", (g["planung"],)).fetchone()
        return zeile["ziel"] if zeile else ""
    if isinstance(g.get("zustimmung"), str):
        zeile = db.execute("SELECT story FROM zustimmungen WHERE id = ?", (g["zustimmung"],)).fetchone()
        return buchung.ziel_von(db, zeile["story"]) if zeile else ""
    return ""


def _kurz(text, laenge=WOZU_MAX):
    text = " ".join(str(text or "").split())
    return text if len(text) <= laenge else text[:laenge - 1] + "…"


def bei_dir(db, mit_text=False):
    """Alle Punkte bei Gruender, sortiert nach der Rangfolge (blockiert, Alter, gebundene Kosten). Je Punkt {art, kennung, ziel, seit, blockiert, kosten_usd,
    schritt}; mit `mit_text` dazu {ziel_titel, wozu, danach}. Quellen: offene Freigaben, Außenschritte mit Bediener Gruender in anfrage oder in_arbeit, offene
    Nachrichten an Gruender mit Code escalation.*, Ziele offen nach Planung, Stories im Halt nach FORTSETZEN_MAX Fortsetzungen (Rundengrenze oder Deckel),
    Ziele ohne oder mit aufgebrauchtem Zielbudget (Marke zielbudget: des Takts), Ziele mit Mehrkosten, Systemmeldungen des Takts an Gruender mit Handlung
    (stab_steht, go_selbst; `_takt_handlungen`). S-664 (E7-e2): ohne die Freigaben und Außenschritte, die unter „Beim Architekten“ stehen
    (`beim_architekten`). Liest nur."""
    punkte = []
    beim = {e["kennung"] for e in beim_architekten(db)}

    def punkt(art, kennung, ziel, seit, blockiert, schritt, wozu=""):
        punkte.append({"art": art, "kennung": kennung, "ziel": ziel or "", "seit": seit or "", "blockiert": bool(blockiert), "schritt": schritt, "_wozu": wozu})

    for f in db.execute("SELECT id, art, gegenstand, warum, erstellt FROM freigaben WHERE status = 'offen' ORDER BY erstellt, id").fetchall():
        if f["id"] in beim:
            continue
        punkt(f"freigabe:{f['art']}", f["id"], _ziel_der_freigabe(db, f["gegenstand"]), f["erstellt"], f["art"] in FREIGABE_BLOCKIERT,
              f"`./firma freigabe` im eigenen Terminal, oder `./firma freigabe erteilen {f['id']} --mensch gruender`", f["warum"])
    for a in db.execute("SELECT id, art, bezug, zweck, erstellt FROM aussenschritte WHERE bediener = 'gruender' AND status IN ('anfrage', 'in_arbeit') "
                        "ORDER BY rowid").fetchall():
        if a["id"] in beim:
            continue
        bezug = db.execute("SELECT status FROM eintraege WHERE id = ?", (a["bezug"],)).fetchone()
        punkt(f"aussenschritt:{a['art']}", a["id"], buchung.ziel_von(db, a["bezug"]), a["erstellt"], bezug is not None and bezug["status"] not in backlog.ENDE,
              f"`./firma aussen zeigen {a['id']}`, dann beginnen und abschliessen", a["zweck"])
    for n in db.execute("SELECT id, von, vorgang, inhalt, erstellt FROM nachrichten WHERE an = 'gruender' AND status = 'offen' AND code LIKE 'escalation.%' "
                        "ORDER BY erstellt, id").fetchall():
        punkt("eskalation", n["id"], buchung.ziel_von(db, n["vorgang"]), n["erstellt"], False,
              f"`./firma eingang`, danach `./firma eingang --erledigen {n['id']}`", f"von {n['von']}: {n['inhalt'] or ''}")
    for art, n in _takt_handlungen(db):
        erledigen = f"danach `./firma eingang --erledigen {n['id']}`"
        schritt = {"stab_steht": f"`./firma eingang`, Läufe des Stabs lesen und entscheiden (anders schneiden oder eskalieren), {erledigen}",
                   "go_selbst": f"`./firma aussen beginnen <AS-n> --mensch gruender` je wartendem go-Schritt (Liste in `./firma eingang`), {erledigen}"}[art]
        punkt(art, n["id"], buchung.ziel_von(db, n["vorgang"]), n["erstellt"], True, schritt, f"vom Takt: {n['inhalt'] or ''}")
    for z in planung.offen_nach_planung(db):
        geaendert = db.execute("SELECT geaendert FROM planungen WHERE id = ?", (z["planung"],)).fetchone()
        punkt("offen_nach_planung", z["ziel"], z["ziel"], geaendert["geaendert"] if geaendert else "", False,
              f"`./firma ziel abnehmen {z['ziel']} --mensch gruender`, `./firma ziel nachplanen {z['ziel']} --grund \"…\" --mensch gruender` oder "
              f"`./firma verwerfen {z['ziel']} --grund \"…\" --mensch gruender`", f"Planung {z['planung']} ist abgeschlossen, das Ziel ist nicht am Ende")
    for e in db.execute("SELECT * FROM eintraege WHERE ebene = 'story' AND status NOT IN ('abgenommen', 'verworfen') ORDER BY erstellt, id").fetchall():
        if backlog.fortsetzungen_rest(db, e["id"]) == 0 and (backlog.runden_ueber(db, e) or backlog.deckel_erreicht(db, e)):
            punkt("halt", e["id"], buchung.ziel_von(db, e["id"]), e["geaendert"], True, f"`./firma story fortsetzen {e['id']} --grund \"…\" --mensch gruender`",
                  f"Der T-PO setzt nicht mehr fort, seine Fortsetzungen sind verbraucht (höchstens {backlog.FORTSETZEN_MAX}, VZ-7)")
    for z in db.execute("SELECT schluessel FROM takt_versuche WHERE schluessel LIKE 'zielbudget:%' ORDER BY schluessel").fetchall():
        ziel = z["schluessel"].split(":", 1)[1]
        punkt("zielbudget", ziel, ziel, "", True, f"`./firma plan ziel {ziel} betrieb <Euro> --mensch gruender`",
              "Arbeit am Ziel wartet, das Zielbudget der laufenden Planung fehlt oder ist aufgebraucht")
    mehrkosten = sorted({z["ziel"] for z in controlling.ziele_offen(controlling.ziele_uebersicht()) if z.get("mehrkosten")})
    for ziel in mehrkosten:
        punkt("mehrkosten", ziel, ziel, "", False, f"`./firma plan ziel {ziel} <Topf> <Euro> --mensch gruender`, `./firma ziel nachplanen` oder `./firma verwerfen`",
              "Ist über alle Planungen mindestens 25 % über der Summe der Budgets")

    kosten = {z["ziel"]: z["usd"] for z in db.execute("SELECT ziel, COALESCE(SUM(kosten_usd), 0) AS usd FROM laeufe WHERE ziel != '' GROUP BY ziel")}
    titel = {}
    for p in punkte:
        p["kosten_usd"] = round(kosten.get(p["ziel"], 0.0), 4)
        if mit_text:
            if p["ziel"] and p["ziel"] not in titel:
                zeile = db.execute("SELECT was FROM eintraege WHERE id = ?", (p["ziel"],)).fetchone()
                titel[p["ziel"]] = zeile["was"] if zeile else ""
            p["ziel_titel"] = titel.get(p["ziel"], "")
            p["wozu"] = _kurz(p["_wozu"])
            p["danach"] = _danach(p["art"])
        del p["_wozu"]
    # Rangfolge: blockiert zuerst, dann das älteste (ohne Zeitpunkt zuletzt), dann die höheren gebundenen Kosten
    punkte.sort(key=lambda p: (not p["blockiert"], p["seit"] or "9999", -p["kosten_usd"], p["kennung"]))
    return punkte


def _ziel_text(p, mit_text):
    if not p["ziel"]:
        return OHNE_ZIEL
    return f"{p['ziel']} {p['ziel_titel']}".strip() if mit_text else p["ziel"]


def bei_dir_zeilen(punkte, mit_text=False, hoechstens=BEI_DIR_ZEILEN):
    """Textzeilen für `./firma status` und das Tagesblatt: je Punkt genau eine Zeile, höchstens `hoechstens` Punkte, dann „und n weitere“ mit Befehl.
    `hoechstens` None: alle Punkte (S-1742, `./firma status`)."""
    zeilen = []
    for p in punkte[:hoechstens]:
        zeile = f"{_ziel_text(p, mit_text)} · {p['kennung']} ({p['art']}{', blockiert Arbeit' if p['blockiert'] else ''}): {p['schritt']}"
        if mit_text:
            zeile += f" · Wozu: {p['wozu'] or '-'} · Danach: {p['danach']}"
        zeilen.append(" ".join(zeile.split()))  # ein Umbruch im Titel des Ziels macht keine zweite Zeile
    if hoechstens is not None and len(punkte) > hoechstens:
        zeilen.append(f"und {len(punkte) - hoechstens} weitere: `./firma lage`")
    return zeilen


def _bei_dir_text(punkte, mit_text):
    """Abschnitt „Bei dir“ für `unternehmen`. Mit `mit_text` (lokal, `./firma lage`) alle Punkte, je eine Zeile (S-1742). Ohne `mit_text` (Bericht an die
    Grundstruktur) die ersten BEI_DIR_ZEILEN, nur mit Kennungen, Arten, Ziel-Kennung und Zeitpunkt."""
    text = f"## Bei dir ({len(punkte)})\n\nRangfolge: blockiert Arbeit, dann das Älteste, dann gebundene Kosten des Ziels. Akteur: Gruender.\n\n"
    gezeigt = punkte if mit_text else punkte[:BEI_DIR_ZEILEN]
    if mit_text:
        text += _tabelle(["Ziel", "Schritt", "Wozu", "Danach"],
                         [[" ".join(str(w).split()) for w in (_ziel_text(p, True), f"{p['kennung']} ({p['art']}{', blockiert' if p['blockiert'] else ''}): {p['schritt']}",
                                                              p["wozu"] or "-", p["danach"])] for p in gezeigt])
    else:
        text += _tabelle(["Kennung", "Art", "Ziel", "Seit", "Blockiert"], [(p["kennung"], p["art"], p["ziel"] or OHNE_ZIEL, p["seit"] or "-", "ja" if p["blockiert"] else "")
                                                                            for p in gezeigt])
    if len(punkte) > len(gezeigt):
        text += f"\nund {len(punkte) - len(gezeigt)} weitere: `./firma lage`\n"
    return text + "\n"


# --- S-664 (E7-e2, F-190): „Beim Architekten“ ----------------------------------------------------------------------------------------------------------
# Was der Architekt ohne Wort des Gründers bedienen darf, gerechnet aus Tabellen und Daten mit denselben Regeln wie beim Bedienen, ohne zweite Deckungslogik.
# Regel (erzwingt `beim_architekten`; Checked by: tests/test_beim_architekten.py):
# - offene Außenschritte (anfrage, in_arbeit), die `aussen.architekt_darf` freigibt: ein gültiger Dauerauftrag deckt das nächste Verb, oder die aktive
#   Vollmacht wirkt auf die Zeile von E-16 ohne Ausnahme (c), (d); beides nur nach dem Mandat. Ein Wort im Chat zählt nicht, der Zeitpunkt der Entstehung auch nicht.
#   Nachbesserung: Ein Schritt, den ein Mensch begonnen hat, wartet auf diesen Menschen (`aussen.bediener_wirksam`) und steht nicht hier (`_wartet_auf_menschen`).
# - offene Anträge auf Freigabe, nur bei aktiver Vollmacht (`vollmacht.aktiv`): Der Weg der Vollmacht ließe die Art durch (`vollmacht.zeile_wirksam`), keine
#   Ausnahme trifft den Antrag (`vollmacht.freigabe_ausnahme`), und es ist keine Selbsterteilung (Art organisation, vom Architekten beantragt). Nachbesserung:
#   Eine Planfreigabe, für die der Planprüfer gilt, nur mit erfüllten Bedingungen (`planpruefung.bedingungen_pruefen`, wie `freigabe.erteilen` unter Vollmacht). Ein
#   unlesbarer Gegenstand oder eine unlesbare Kette lässt den Antrag bei Gruender (fail-closed).
# Je Eintrag {kennung, art (aussenschritt:<art> oder freigabe:<art>), alter_h (ganze Stunden seit der Anlage, None ohne lesbaren Zeitpunkt), seit,
# grundlage (dauerauftrag oder vollmacht)}, die Älteste zuerst (ohne lesbaren Zeitpunkt zuletzt). Was hier steht, steht nicht unter „Bei dir“ (`bei_dir`).
# Nur Kennungen, Arten, Zahlen und feste Werte: `stand()` trägt die Liste. Akteur: Architekt.
BEIM_ARCHITEKTEN_AKTEUR = "Architekt"


def _wartet_auf_menschen(db, a):
    """S-664 (Nachbesserung, Befund 1): Hat ein Mensch den offenen Außenschritt `a` begonnen, wartet er auf diesen Menschen (`aussen.bediener_wirksam`, erster
    Fall: in_arbeit mit `bedient_von` eines Menschen). Dann steht er nicht beim Architekten, auch wenn ein Dauerauftrag oder die Vollmacht das Abschließen deckte."""
    import aussen
    return a["status"] == "in_arbeit" and a["bedient_von"] in kern.MENSCHEN and aussen.bediener_wirksam(db, a) == a["bedient_von"]


def _planfreigabe_beim_architekten(db, gegenstand):
    """S-664 (Nachbesserung, Befund 2): Unter der Vollmacht verlangt `freigabe.erteilen` an einer Planfreigabe, für die der Planprüfer gilt
    (`planpruefung.gilt`), die Bedingungen von `planpruefung.bedingungen_pruefen` (S-487, Entscheidung E1). Dieselbe Prüfung, nur lesend. Ohne lesbare Planung
    im Gegenstand oder bei jedem Fehler bleibt der Antrag bei Gruender (fail-closed)."""
    import planpruefung  # spät, wie `aussen` in `beim_architekten`
    kennung = gegenstand.get("planung")
    if not isinstance(kennung, str) or not kennung:
        return False
    try:
        if planpruefung.gilt(db, kennung):
            planpruefung.bedingungen_pruefen(db, kennung)
    except (kern.Verweigert, ValueError, KeyError, TypeError, OSError):
        return False
    return True


def _antrag_beim_architekten(db, f):
    """Steht der offene Antrag `f` (Zeile aus `freigaben`) nach der Regel oben beim Architekten? Die Vollmacht prüft der Aufrufer."""
    try:
        gegenstand = json.loads(f["gegenstand"] or "{}")
    except ValueError:
        return False
    if not isinstance(gegenstand, dict) or not vollmacht.zeile_wirksam("freigabe.erteilen", f["art"]):
        return False
    if f["art"] == "organisation" and kern.ist_architekt(f["von"] or ""):  # wie `freigabe._selbsterteilung_pruefen` auf dem Weg des Architekten
        return False
    try:
        if vollmacht.freigabe_ausnahme(f["art"], [f["was"], f["warum"]], gegenstand) is not None:
            return False
    except (kern.Verweigert, ValueError, OSError):
        return False
    return f["art"] != "planung" or _planfreigabe_beim_architekten(db, gegenstand)


def _beim_eintrag(kennung, art, seit, grundlage, jetzt):
    try:
        zeit = kern.zeit_lesen(seit)
        alter = max(0, int((jetzt - zeit).total_seconds() // 3600))
    except (kern.Verweigert, ValueError, TypeError):
        zeit, alter = None, None
    return {"kennung": kennung, "art": art, "alter_h": alter, "seit": seit or "", "grundlage": grundlage, "_zeit": zeit}


def beim_architekten(db, jetzt=None):
    """Die Liste „Beim Architekten“ nach der Regel oben: [{kennung, art, alter_h, seit, grundlage}], die Älteste zuerst. Liest nur."""
    import aussen  # spät: aussen braucht dashboard nicht, die Reihenfolge der Importe bleibt wie sie ist
    jetzt = jetzt or kern.jetzt()
    # Betrieb 06.12.: `vollmacht.aktiv()` liest die ganze Nachweiskette. Einmal je Aufruf, nicht je Außenschritt; kein Zwischenspeicher über Aufrufe hinweg,
    # ein Widerruf wirkt im nächsten Aufruf.
    aktiv = vollmacht.aktiv()
    eintraege = []
    for a in db.execute("SELECT * FROM aussenschritte WHERE status IN ('anfrage', 'in_arbeit') ORDER BY rowid").fetchall():
        if _wartet_auf_menschen(db, a):
            continue
        grundlage = aussen.architekt_darf(db, a, vollmacht_aktiv=aktiv)
        if grundlage:
            eintraege.append(_beim_eintrag(a["id"], f"aussenschritt:{a['art']}", a["erstellt"], grundlage, jetzt))
    if aktiv:
        for f in db.execute("SELECT id, art, gegenstand, was, warum, von, erstellt FROM freigaben WHERE status = 'offen' ORDER BY erstellt, id").fetchall():
            if _antrag_beim_architekten(db, f):
                eintraege.append(_beim_eintrag(f["id"], f"freigabe:{f['art']}", f["erstellt"], "vollmacht", jetzt))
    eintraege.sort(key=lambda e: (e["_zeit"] is None, e["_zeit"].timestamp() if e["_zeit"] is not None else 0.0, e["kennung"]))
    for e in eintraege:
        del e["_zeit"]
    return eintraege


def _alter_h_text(alter_h):
    return "-" if alter_h is None else f"{alter_h} h"


def _beim_architekten_text(liste):
    """Abschnitt „Beim Architekten“ für `unternehmen`, lokal wie im Bericht an die Grundstruktur: nur Kennung, Art und Alter."""
    text = (f"## Beim Architekten ({len(liste)})\n\nOffene Außenschritte und Anträge auf Freigabe, die der Architekt ohne Wort des Gründers bedienen darf: "
            "unter einem gültigen Dauerauftrag nach seinem Mandat oder unter der aktiven Vollmacht, soweit E-16 sie wirksam macht und keine Ausnahme greift. "
            f"Sie stehen nicht bei dir. Die Älteste zuerst. Akteur: {BEIM_ARCHITEKTEN_AKTEUR}.\n\n")
    return text + _tabelle(["Kennung", "Art", "Alter"], [(e["kennung"], e["art"], _alter_h_text(e["alter_h"])) for e in liste]) + "\n"


# --- 0.15.0, Baustein d (Spec D3): Prozent je Ziel ----------------------------------------------------------------------------------------------------
# Regel (erzwingt `fortschritt`): Umsetzung = abgenommene Stories / nicht verworfene Stories unter dem Ziel. Muss = erfüllte / alle Muss-Kriterien des Ziels
# und seiner nicht verworfenen Nachfahren in der aktuellen Fassung, aus `ergebnisse.ergebnisse_aktuell` (jüngstes Ergebnis dieser Fassung; ohne Ergebnis offen,
# nie erfüllt). Ausnahme ohne Ergebnis: Ein Kriterium der Prüfart test, linter, schema oder fachreview an einer abgenommenen Story gilt als erfüllt, denn ihr
# Stand steht nicht im Speicher, sondern in `prueflaeufe` und `fachreviews`, und ohne grünen Prüflauf und Fachreview gibt es keine Teamprüfung
# (`backlog.team_pruefung`). Soll und Kann stehen als Zähler daneben, nicht in der Hauptzahl. Ohne Muss-Kriterium: „kein Muss“, nie „0 von 0“.
# Signal (Spec, Signale und Akteure): Umsetzung 100 % und Muss unter 100 % → der Stab bereitet für Gruender die Wahl vor (abnehmen, nachplanen, verwerfen).
# Prüfung zu 0.15.0 (betrieb-ad-3): Ein Kriterium ohne gültige Stufe (leer, Bestand vor Schema 14 ohne Textanfang) fällt nicht still aus, es zählt in
# „ohne Stufe“ (erfüllt und gesamt, mit den Einträgen). Fail-closed: Ein offenes Kriterium ohne Stufe könnte ein Pflichtkriterium sein, darum feuert die Wahl
# bei Umsetzung 100 % auch dann, wenn Muss voll ist, aber eines ohne Stufe offen bleibt. Daneben steht OHNE_STUFE_WER (Stufe nachtragen).
# Nur Zahlen und Kennungen: `stand()` trägt sie, also auch der Bericht an die Grundstruktur. Checked by: tests/test_dashboard_bei_dir.py (Fortschritt).
TOR_ERFUELLT = ("test", "linter", "schema", "fachreview")
FORTSCHRITT_WER = "Stab bereitet die Wahl vor: abnehmen, nachplanen oder verwerfen (Gruender entscheidet)"
OHNE_STUFE_WER = ("Stufe nachtragen: T-PO an der Story (`kriterium_setzen` oder `kriterium_aendern_beantragen` mit stufe), E-PO am Feature, Stab am Ziel "
                  "(`kriterium_setzen`, solange die Kriterien offen sind)")
OHNE_STUFE_KENNUNGEN = 3  # so viele Einträge in der Zeile, der Rest als „und n weitere“; alle stehen in `ohne_stufe.eintraege`


def _kriterium_erfuellt(k, e):
    """Erfüllt nach der Regel oben: jüngstes Ergebnis der aktuellen Fassung `erfuellt`, dazu die Ausnahme der Tor-Prüfarten an einer abgenommenen Story.
    `k` aus `backlog.ergebnisse_mit_sperre`, `e` der Eintrag mit ebene und status. Dieselbe Rechnung für Muss je Ziel und für die Abschlusskriterien (S-718)."""
    return k["status"] == "erfuellt" or (not k["ergebnis"] and k["pruefart"] in TOR_ERFUELLT and e["ebene"] == "story" and e["status"] == "abgenommen")


def _ziel_sortierung(kennung):
    teile = str(kennung).rsplit("-", 1)
    return (teile[0], int(teile[1]) if len(teile) == 2 and teile[1].isdigit() else 0, kennung)


def ziel_fortschritt(db, ziel):
    """Zahlen eines Ziels nach der Regel oben: {ziel, stories, abgenommen, umsetzung_prozent (None ohne Story), muss, soll, kann (je {erfuellt, gesamt}),
    muss_ziel (nur die Kriterien des Ziels selbst), muss_prozent (None ohne Muss), ohne_stufe ({erfuellt, gesamt, eintraege}), wahl (Umsetzung 100 %, Muss
    darunter oder ein Kriterium ohne Stufe offen)}."""
    unten = [ziel, *(z["id"] for z in db.execute(kern.NACHFAHREN_SQL, (ziel,)))]
    eintraege = {z["id"]: z for z in db.execute(f"SELECT id, ebene, status FROM eintraege WHERE id IN ({','.join('?' * len(unten))})", unten)}
    lebend = [k for k in unten if k in eintraege and eintraege[k]["status"] != "verworfen"]
    stories = [k for k in lebend if eintraege[k]["ebene"] == "story"]
    abgenommen = sum(1 for k in stories if eintraege[k]["status"] == "abgenommen")
    zaehler = {stufe: {"erfuellt": 0, "gesamt": 0} for stufe in ergebnisse.STUFEN}
    muss_ziel = {"erfuellt": 0, "gesamt": 0}
    ohne_stufe = {"erfuellt": 0, "gesamt": 0, "eintraege": []}
    for kennung in lebend:
        e = eintraege[kennung]
        for k in backlog.ergebnisse_mit_sperre(db, kennung).values():
            erfuellt = _kriterium_erfuellt(k, e)
            if k["stufe"] not in zaehler:
                ohne_stufe["gesamt"] += 1
                ohne_stufe["erfuellt"] += int(erfuellt)
                if kennung not in ohne_stufe["eintraege"]:
                    ohne_stufe["eintraege"].append(kennung)
                continue
            zaehler[k["stufe"]]["gesamt"] += 1
            zaehler[k["stufe"]]["erfuellt"] += int(erfuellt)
            if kennung == ziel and k["stufe"] == "muss":
                muss_ziel["gesamt"] += 1
                muss_ziel["erfuellt"] += int(erfuellt)
    umsetzung = round(100 * abgenommen / len(stories)) if stories else None
    muss = zaehler["muss"]
    muss_prozent = round(100 * muss["erfuellt"] / muss["gesamt"]) if muss["gesamt"] else None
    return {"ziel": ziel, "stories": len(stories), "abgenommen": abgenommen, "umsetzung_prozent": umsetzung, "muss": muss, "soll": zaehler["soll"],
            "kann": zaehler["kann"], "muss_ziel": muss_ziel, "muss_prozent": muss_prozent, "ohne_stufe": ohne_stufe,
            "wahl": umsetzung == 100 and ((muss_prozent is not None and muss_prozent < 100) or ohne_stufe["erfuellt"] < ohne_stufe["gesamt"])}


def fortschritt(db):
    """Je offenem Ziel (weder abgenommen noch verworfen) `ziel_fortschritt`, sortiert nach Kennung."""
    ziele = [z["id"] for z in db.execute("SELECT id FROM eintraege WHERE ebene = 'ziel' AND status NOT IN ('abgenommen', 'verworfen')")]
    return [ziel_fortschritt(db, z) for z in sorted(ziele, key=_ziel_sortierung)]


def _ohne_stufe(f):
    """Zähler ohne Stufe; ein Ergebnis ohne das Feld (älterer Aufrufer) zählt als 0."""
    return f.get("ohne_stufe") or {"erfuellt": 0, "gesamt": 0, "eintraege": []}


def _fortschritt_wer(f):
    """Wer handelt: die Wahl (Stab) und die fehlende Stufe (sonst ist Muss nicht belastbar), beides, wenn beides gilt. Leer, wenn keiner."""
    teile = [FORTSCHRITT_WER] if f["wahl"] else []
    ohne = _ohne_stufe(f)
    if ohne["gesamt"]:
        gezeigt = ", ".join(ohne["eintraege"][:OHNE_STUFE_KENNUNGEN])
        rest = len(ohne["eintraege"]) - OHNE_STUFE_KENNUNGEN
        teile.append(f"{OHNE_STUFE_WER} ({gezeigt}{f' und {rest} weitere' if rest > 0 else ''})")
    return "; ".join(teile)


def fortschritt_zeile(f):
    """„Z-17 · Umsetzung 100 % (4 von 4 Stories) · Muss 1 von 12 (8 %) · Soll 0 von 2 · Kann 0 von 0 · ohne Stufe 0“ (Anzeige wie lane-e 2.2), danach wer
    handelt."""
    umsetzung = f"Umsetzung {f['umsetzung_prozent']} % ({f['abgenommen']} von {f['stories']} Stories)" if f["stories"] else "Umsetzung - (keine Story)"
    muss = f"Muss {f['muss']['erfuellt']} von {f['muss']['gesamt']} ({f['muss_prozent']} %)" if f["muss"]["gesamt"] else "kein Muss"
    zeile = (f"{f['ziel']} · {umsetzung} · {muss} · Soll {f['soll']['erfuellt']} von {f['soll']['gesamt']} · "
             f"Kann {f['kann']['erfuellt']} von {f['kann']['gesamt']} · ohne Stufe {_ohne_stufe(f)['gesamt']}")
    wer = _fortschritt_wer(f)
    return zeile + (f" · {wer}" if wer else "")


def _fortschritt_text(liste):
    zeilen = [(f["ziel"], f"{f['umsetzung_prozent']} % ({f['abgenommen']} von {f['stories']})" if f["stories"] else "-",
               f"{f['muss']['erfuellt']} von {f['muss']['gesamt']} ({f['muss_prozent']} %)" if f["muss"]["gesamt"] else "kein Muss",
               f"{f['muss_ziel']['erfuellt']} von {f['muss_ziel']['gesamt']}" if f["muss_ziel"]["gesamt"] else "-",
               f"{f['soll']['erfuellt']} von {f['soll']['gesamt']}", f"{f['kann']['erfuellt']} von {f['kann']['gesamt']}", _ohne_stufe(f)["gesamt"], _fortschritt_wer(f))
              for f in liste]
    return ("## Prozent je Ziel\n\nUmsetzung: abgenommene von nicht verworfenen Stories. Muss: erfüllte von allen Muss-Kriterien des Ziels und darunter, "
            "jüngstes Ergebnis der aktuellen Fassung, ohne Ergebnis offen. Soll und Kann zählen nicht in die Hauptzahl. Ohne Stufe: Kriterien ohne muss, soll "
            "oder kann; solange es sie gibt, ist Muss nicht belastbar; bei Umsetzung 100 % bereitet der Stab die Wahl auch dann vor, wenn eines davon offen ist.\n\n"
            + _tabelle(["Ziel", "Umsetzung", "Muss", "Muss am Ziel", "Soll", "Kann", "ohne Stufe", "Wer handelt"], zeilen) + "\n")


# --- S-718 (E7-a, F-189): Etappenfortschritt an Abschlusskriterien ----------------------------------------------------------------------------------
# Regel (erzwingt `etappen_lage`; Checked by: tests/test_rueckgaben_lage.py, Klassen S718…): je Etappe 1 bis `planungen.etappen` jeder laufenden Planung
# (Status nicht abgeschlossen oder verworfen). Stories der Etappe: nicht verworfen, Etappe nach `planung.etappe_der_story`, Planung wie bei den Runden je Etappe
# (`_planung_der_story`). Release-Story: eine Story, die selbst oder über ihr Feature in `release_kennzeichen` steht (das Kennzeichen eines Features gilt für
# seine Stories, wie `mergequeue.ist_release`); nie aus einem Text. Abschluss-Feature: jedes Feature, unter dem mindestens eine Release-Story der Etappe liegt,
# jedes genau einmal. Abschlusskriterien: Muss-Kriterien dieser Features, Soll und Kann zählen nicht; erfüllt nach `_kriterium_erfuellt`, dieselbe Rechnung wie
# Muss je Ziel (jüngstes Ergebnis der aktuellen Fassung, nicht_erfuellt und ohne Ergebnis offen). Ohne Release-Story sind beide Zahlen leer (None).
# Die Release-Story der Etappe ist abgenommen, wenn jede Release-Story der Etappe abgenommen ist. Dann ist der Zustand ZUSTAND_NICHT_GESCHLOSSEN, solange
# erfüllt kleiner als gesamt ist, sonst ZUSTAND_GESCHLOSSEN; vorher leer. Nur Zahlen, Kennungen und feste Zustände: `stand()` trägt sie.
ZUSTAND_NICHT_GESCHLOSSEN = "release_abgenommen_nicht_geschlossen"
ZUSTAND_GESCHLOSSEN = "geschlossen"
ZUSTAND_TEXT = {ZUSTAND_NICHT_GESCHLOSSEN: "Release abgenommen, nicht geschlossen", ZUSTAND_GESCHLOSSEN: "geschlossen"}
PLANUNG_NICHT_LAUFEND = ("abgeschlossen", "verworfen")


def _planung_der_story(db, story, sprints):
    """Kennung der Planung einer Story: die ihres Sprints, ohne Sprint die der Story (`planung.planung_von`), sonst „-“. `sprints`: {Sprint: Planung}."""
    kennung = sprints.get(story["sprint"])
    if kennung is None:
        try:
            zeile = planung.planung_von(db, story["id"])
        except kern.Verweigert:  # Zeile der Planung fehlt: die Lage bleibt lesbar
            zeile = None
        kennung = zeile["id"] if zeile else "-"
    return kennung


def _abschluss(db, features):
    """(erfüllt, gesamt) über die Muss-Kriterien der Features, jedes Feature einmal."""
    erfuellt = gesamt = 0
    for kennung in features:
        e = db.execute("SELECT id, ebene, status FROM eintraege WHERE id = ?", (kennung,)).fetchone()
        if e is None:
            continue
        for k in backlog.ergebnisse_mit_sperre(db, kennung).values():
            if k["stufe"] == "muss":
                gesamt += 1
                erfuellt += int(_kriterium_erfuellt(k, e))
    return erfuellt, gesamt


def etappen_lage(db):
    """Je Etappe jeder laufenden Planung nach der Regel oben: [{planung, etappe, stories, abgenommen, abschluss_features, abschluss_erfuellt,
    abschluss_gesamt, zustand}], nach Planung (Anlage) und Etappe. Liest nur."""
    laufend = db.execute(f"SELECT id, etappen FROM planungen WHERE status NOT IN ({', '.join('?' * len(PLANUNG_NICHT_LAUFEND))}) ORDER BY erstellt, id",
                         PLANUNG_NICHT_LAUFEND).fetchall()
    if not laufend:
        return []
    sprints = {z["id"]: z["planung"] for z in db.execute("SELECT id, planung FROM sprints")}
    kennzeichen = {z["eintrag"] for z in db.execute("SELECT eintrag FROM release_kennzeichen")}
    je_etappe = {}
    for story in db.execute("SELECT * FROM eintraege WHERE ebene = 'story' AND status != 'verworfen' ORDER BY rowid").fetchall():
        etappe = planung.etappe_der_story(story)
        if etappe >= 1:
            je_etappe.setdefault((_planung_der_story(db, story, sprints), etappe), []).append(story)
    aus = []
    for p in laufend:
        for etappe in range(1, int(p["etappen"] or 0) + 1):
            stories = je_etappe.get((p["id"], etappe), [])
            release = [s for s in stories if s["id"] in kennzeichen or (s["parent"] or "") in kennzeichen]
            zeile = {"planung": p["id"], "etappe": etappe, "stories": len(stories), "abgenommen": sum(1 for s in stories if s["status"] == "abgenommen"),
                     "abschluss_features": [], "abschluss_erfuellt": None, "abschluss_gesamt": None, "zustand": None}
            if release:
                features = list(dict.fromkeys(s["parent"] for s in release if s["parent"]))
                erfuellt, gesamt = _abschluss(db, features)
                zeile.update(abschluss_features=features, abschluss_erfuellt=erfuellt, abschluss_gesamt=gesamt)
                if all(s["status"] == "abgenommen" for s in release):
                    zeile["zustand"] = ZUSTAND_NICHT_GESCHLOSSEN if erfuellt < gesamt else ZUSTAND_GESCHLOSSEN
            aus.append(zeile)
    return aus


def etappe_zeile(z, hinweise=()):
    """„PL-1 Etappe 1 · Stories abgenommen 1 von 2 · Abschlusskriterien 1 von 3“, ohne Release-Story „Abschlusskriterien –“, dahinter der Zustand als Text.
    S-719 (E7-h): dahinter je gesperrter Release-Story der Etappe ihr Hinweis aus `hinweise` (`einspielsperre.hinweis`)."""
    abschluss = (f"Abschlusskriterien {z['abschluss_erfuellt']} von {z['abschluss_gesamt']}" if z["abschluss_gesamt"] is not None
                 else f"Abschlusskriterien {OHNE_WERT}")
    zeile = f"{z['planung']} Etappe {z['etappe']} · Stories abgenommen {z['abgenommen']} von {z['stories']} · {abschluss}"
    return zeile + (f" · {ZUSTAND_TEXT[z['zustand']]}" if z["zustand"] else "") + "".join(f" · {h}" for h in hinweise)


# S-719 (E7-h): Regel des Hinweises (erzwingt `sperre_hinweise`; Checked by: tests/test_einspielsperre.py): Je Release-Story, deren Stand nur der Gründer
# einspielen kann (`einspielsperre.gesperrt`, bei jedem Aufruf neu gegen den laufenden Stand gerechnet), steht ihr Hinweis samt Grund an der Zeile der Etappe,
# in der sie liegt (Planung und Etappe wie in `etappen_lage`). Nur lokal (`./firma lage`, `erzeugen`), nie im Bericht an die Grundstruktur: Dort gibt es kein git.
# S-719 Nachbesserung: Gerechnet werden nur die Release-Stories der Etappen laufender Planungen (`release_der_etappen`, dieselbe Auswahl wie `etappen_lage`),
# und das vor jedem git-Aufruf; so wächst die Zahl der git-Aufrufe je `lage` nicht mit der Historie.
def release_der_etappen(db):
    """{Story: (Planung, Etappe)} je nicht verworfener Release-Story (Kennzeichen an ihr oder ihrem Feature) in Etappe 1 bis `etappen` einer laufenden
    Planung, wie in `etappen_lage`. Liest nur."""
    laufend = {z["id"]: int(z["etappen"] or 0) for z in db.execute(
        f"SELECT id, etappen FROM planungen WHERE status NOT IN ({', '.join('?' * len(PLANUNG_NICHT_LAUFEND))})", PLANUNG_NICHT_LAUFEND)}
    if not laufend:
        return {}
    sprints = {z["id"]: z["planung"] for z in db.execute("SELECT id, planung FROM sprints")}
    kennzeichen = {z["eintrag"] for z in db.execute("SELECT eintrag FROM release_kennzeichen")}
    aus = {}
    for story in db.execute("SELECT * FROM eintraege WHERE ebene = 'story' AND status != 'verworfen' ORDER BY rowid").fetchall():
        if story["id"] not in kennzeichen and (story["parent"] or "") not in kennzeichen:
            continue
        etappe = planung.etappe_der_story(story)
        if etappe < 1:
            continue
        kennung = _planung_der_story(db, story, sprints)
        if etappe <= laufend.get(kennung, 0):
            aus[story["id"]] = (kennung, etappe)
    return aus


def sperre_hinweise(db, sperren):
    """{(Planung, Etappe): [Hinweis]} zu `sperren` ({Story: Grund}), je Story einer, nach Kennung der Story. Liest nur."""
    if not sperren:
        return {}
    sprints = {z["id"]: z["planung"] for z in db.execute("SELECT id, planung FROM sprints")}
    aus = {}
    for story in sorted(sperren):
        zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
        if zeile is None:
            continue
        etappe = planung.etappe_der_story(zeile)
        if etappe >= 1:
            aus.setdefault((_planung_der_story(db, zeile, sprints), etappe), []).append(einspielsperre.hinweis(story, sperren[story]))
    return aus


def _etappen_text(liste, hinweise=None):
    hinweise = hinweise or {}
    return ("## Etappen laufender Planungen (E7-a)\n\nStories: abgenommene von nicht verworfenen Stories der Etappe. Abschlusskriterien: erfüllte von allen "
            "Muss-Kriterien der Features, unter denen eine als Release gekennzeichnete Story der Etappe liegt (Kennzeichen nur aus den Daten), jedes Feature "
            f"einmal, gerechnet wie Muss je Ziel. Ohne Release-Story: {OHNE_WERT}.\n\n"
            + ("".join(f"- {etappe_zeile(z, hinweise.get((z['planung'], z['etappe']), ()))}\n" for z in liste) or "keine laufende Planung\n") + "\n")


# --- 0.15.0, Baustein d (Spec D5): Runden und Rückgabegründe ------------------------------------------------------------------------------------------
# Quelle ist `rueckgaben` (Schema 14, jede Rückgabe mit Art aus `ergebnisse.RUECKGABE_ARTEN`); Rückgaben vor Schema 14 stehen nur in der Kette und zählen nicht.
# Regel (erzwingt `rueckgaben_lage`): Wiederholt ist dieselbe Kombination (Team, Art, Kriterium) mindestens WIEDERHOLT_AB-mal in RUECKGABE_TAGE Tagen. Das Signal
# geht an den T-PO des Teams (`tagesblatt.wiederholungen_melden`, einmal je Kombination). Nur Kennungen und Codes, nie `grund`: Die Zahlen dürfen in `stand()`.
RUECKGABE_TAGE = 7
WIEDERHOLT_AB = 3
WIEDERHOLT_WER = "T-PO des Teams: Kriterium schärfen (`kriterium_aendern_beantragen`) oder anders schneiden"


def rueckgaben_lage(db, tage=RUECKGABE_TAGE):
    """Rückgaben der letzten `tage` Tage: {seit, gesamt, automatisch, je_art: [[art, n, automatisch]], je_team: [[team, n]], wiederholt: [{team, art, kriterium,
    anzahl, stories}], runden: {gezählte Runde: Stories}, auto_rueckgaben, warte_rueckgaben} (Runden der Stories, die in dieser Zeit zurückkamen)."""
    seit = (kern.jetzt() - timedelta(days=tage)).isoformat(timespec="seconds")
    zeilen = db.execute("SELECT r.eintrag, r.art, r.kriterium, r.automatisch, COALESCE(e.team, '') AS team FROM rueckgaben r LEFT JOIN eintraege e ON e.id = r.eintrag "
                        "WHERE r.ts >= ? ORDER BY r.rowid", (seit,)).fetchall()
    je_art, je_team, kombination = {}, Counter(), {}
    for z in zeilen:
        art = je_art.setdefault(z["art"], [0, 0])
        art[0] += 1
        art[1] += z["automatisch"]
        je_team[z["team"] or "-"] += 1
        kombination.setdefault((z["team"], z["art"], z["kriterium"]), []).append(z["eintrag"])
    wiederholt = [{"team": team, "art": art, "kriterium": kriterium, "anzahl": len(stories), "stories": sorted(set(stories))}
                  for (team, art, kriterium), stories in sorted(kombination.items()) if len(stories) >= WIEDERHOLT_AB]
    runden, auto, warte = Counter(), 0, 0
    for kennung in sorted({z["eintrag"] for z in zeilen}):
        e = db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone()
        if e is not None:
            runden[backlog.gezaehlte_runden(e)] += 1
            auto += e["auto_rueckgaben"]
            warte += e["warte_rueckgaben"]
    return {"seit": seit, "gesamt": len(zeilen), "automatisch": sum(a[1] for a in je_art.values()), "je_art": [[a, n, au] for a, (n, au) in sorted(je_art.items())],
            "je_team": sorted([t, n] for t, n in je_team.items()), "wiederholt": wiederholt, "runden": dict(sorted(runden.items())),
            "auto_rueckgaben": auto, "warte_rueckgaben": warte}


def wiederholung_text(w):
    return f"{w['team'] or '-'} · {w['art']}{' an ' + w['kriterium'] if w['kriterium'] else ''} · {w['anzahl']}-mal ({', '.join(w['stories'])})"


def _rueckgaben_text(r):
    text = (f"## Runden und Rückgabegründe ({RUECKGABE_TAGE} Tage)\n\nRückgaben seit {r['seit']}: {r['gesamt']}, davon {r['automatisch']} durch den Takt. "
            f"Runden der zurückgegebenen Stories (gezählt: Stories): {r['runden'] or 'keine'}; Rückgaben durch den Takt {r['auto_rueckgaben']}, "
            f"in der Wartezeit {r['warte_rueckgaben']}. Rückgaben vor 0.15.0 haben keine Art und zählen hier nicht.\n\n")
    text += _tabelle(["Art", "Rückgaben", "durch den Takt"], r["je_art"]) + "\n" + _tabelle(["Team", "Rückgaben"], r["je_team"])
    text += (f"\nWiederholt (dieselbe Art und dasselbe Kriterium mindestens {WIEDERHOLT_AB}-mal je Team), wer handelt: {WIEDERHOLT_WER}\n\n"
             + _tabelle(["Team", "Art", "Kriterium", "Anzahl", "Stories"], [(w["team"] or "-", w["art"], w["kriterium"] or "-", w["anzahl"], ", ".join(w["stories"]))
                                                                            for w in r["wiederholt"]]))
    return text + "\n"


# --- 0.15.0, Baustein d (Spec D4): Tragfähigkeit der geteilten Stellen -------------------------------------------------------------------------------
# Je Stelle eine Kennzahl aus Tabellen, eine feste Schwelle und wer handelt, wenn sie überschritten ist (Q18: jedes Signal hat einen Akteur). Nur Zahlen und
# feste Texte: Die Zeilen dürfen in `stand()`. Regel (erzwingt `tragfaehigkeit`, Checked by: tests/test_dashboard_bei_dir.py, Tragfaehigkeit):
# - Prüfzelle: Stories in geprueft_team je aktiver Prüfzelle über PRUEFZELLE_SCHLANGE_MAX oder P90 der Minuten von der Team- bis zur Außenprüfung (7 Tage)
#   über PRUEFZELLE_P90_MIN; ohne aktive Prüfzelle jede wartende Story. Akteur: Architekt (Besetzung).
# - Parallelplätze: höchste Zahl gleichzeitiger Läufe in 7 Tagen (aus `laeufe`, Start bis Ende) mindestens PARALLEL_ANTEIL von `max_parallel`. Akteur:
#   Architekt. Ein erschöpftes Kontingent (`launcher.kontingent_pause`) ist immer über der Schwelle, Akteur Gruender.
# - Stab: Rest des Tagesdeckels steuerung unter STAB_REST_MIN oder mehr als STAB_NACHRICHTEN_MAX offene Nachrichten. Akteur: Gruender (Budget), Architekt (Schnitt).
# - Architekt: mehr als ARCHITEKT_OFFEN_MAX offene Aufträge (Lauf auf Gruenders Wort ohne Buchung, offener Zustimmungslauf, Außenschritt in Arbeit beim Architekten)
#   älter als ALT_H Stunden. Akteur: Gruender.
# - Gruender: mehr als BEI_DIR_ZEILEN Punkte „Bei dir“ oder der älteste älter als ALT_H Stunden. Akteur: Gruender, der Stab bündelt.
TRAG_TAGE = 7
ALT_H = 24
PRUEFZELLE_SCHLANGE_MAX = 2
PRUEFZELLE_P90_MIN = 60
PARALLEL_ANTEIL = 0.9
STAB_REST_MIN = 0.2
STAB_NACHRICHTEN_MAX = 10
ARCHITEKT_OFFEN_MAX = 3


def _p90(werte):
    """Nearest-Rank-P90, None ohne Werte."""
    if not werte:
        return None
    reihe = sorted(werte)
    return reihe[max(0, math.ceil(0.9 * len(reihe)) - 1)]


def _spitze(intervalle):
    """Höchste Zahl gleichzeitig offener Intervalle (Start, Ende); ein Ende vor einem gleichzeitigen Start zählt zuerst."""
    ereignisse = sorted([(a, 1) for a, _ in intervalle] + [(b, -1) for _, b in intervalle], key=lambda e: (e[0], e[1]))
    jetzt = hoechst = 0
    for _, schritt in ereignisse:
        jetzt += schritt
        hoechst = max(hoechst, jetzt)
    return hoechst


def _alter_h(ts, jetzt):
    try:
        return (jetzt - kern.zeit_lesen(ts)).total_seconds() / 3600
    except kern.Verweigert:
        return 0.0


def tragfaehigkeit(db, m=None, punkte=None):
    """Je Stelle {stelle, kennzahl, schwelle, ueber, akteur, werte}. `punkte`: „Bei dir“ (sonst neu gerechnet)."""
    m = m or kern.modell()
    jetzt = kern.jetzt()
    seit = (jetzt - timedelta(days=TRAG_TAGE)).isoformat(timespec="seconds")
    alt = (jetzt - timedelta(hours=ALT_H)).isoformat(timespec="seconds")
    zeilen = []

    pruefzellen = sorted(k for k, a in m["agents"].items() if a.get("unit") == "pruefzelle" and a.get("status") != "archiviert")
    schlange = db.execute("SELECT COUNT(*) FROM eintraege WHERE ebene = 'story' AND status = 'geprueft_team'").fetchone()[0]
    team = {(z["eintrag"], z["runde"]): z["ts"] for z in db.execute("SELECT eintrag, runde, MAX(ts) AS ts FROM pruefungen WHERE stufe = 'team' GROUP BY eintrag, runde")}
    minuten = [(kern.zeit_lesen(z["ts"]) - kern.zeit_lesen(team[(z["eintrag"], z["runde"])])).total_seconds() / 60
               for z in db.execute("SELECT eintrag, runde, ts FROM pruefungen WHERE stufe = 'aussen' AND ts >= ?", (seit,)) if (z["eintrag"], z["runde"]) in team]
    p90 = _p90(minuten)
    je_zelle = schlange / len(pruefzellen) if pruefzellen else None
    zeilen.append({"stelle": "Prüfzelle", "akteur": "Architekt (Besetzung)",
                   "kennzahl": f"{schlange} Stories warten auf die Außenprüfung, {len(pruefzellen)} aktive Prüfzellen, P90 Team bis Außen "
                               + (f"{p90:.0f} min" if p90 is not None else "-") + f" ({len(minuten)} Prüfungen in {TRAG_TAGE} Tagen)",
                   "schwelle": f"mehr als {PRUEFZELLE_SCHLANGE_MAX} je Prüfzelle oder P90 über {PRUEFZELLE_P90_MIN} min",
                   "ueber": (je_zelle is None and schlange > 0) or (je_zelle is not None and je_zelle > PRUEFZELLE_SCHLANGE_MAX)
                            or (p90 is not None and p90 > PRUEFZELLE_P90_MIN),
                   "werte": {"schlange": schlange, "pruefzellen": len(pruefzellen), "p90_min": None if p90 is None else round(p90, 1)}})

    grenze = int(kern.konfiguration()["max_parallel"])
    intervalle = [(z["start"], z["ende"]) for z in db.execute("SELECT start, ende FROM laeufe WHERE ende >= ? AND start != '' AND ende != ''", (seit,))]
    spitze = _spitze(intervalle)
    pause = launcher.kontingent_pause()
    zeilen.append({"stelle": "Parallelplätze", "akteur": "Gruender (Kontingent)" if pause else "Architekt",
                   "kennzahl": f"höchstens {spitze} Läufe gleichzeitig in {TRAG_TAGE} Tagen bei max_parallel {grenze}" + (f", Kontingent erschöpft bis {pause}" if pause else ""),
                   "schwelle": f"mindestens {math.ceil(PARALLEL_ANTEIL * grenze)} gleichzeitig ({PARALLEL_ANTEIL:.0%} von max_parallel) oder Kontingent erschöpft",
                   "ueber": bool(pause) or spitze >= math.ceil(PARALLEL_ANTEIL * grenze), "werte": {"spitze": spitze, "max_parallel": grenze, "kontingent_pause": bool(pause)}})

    deckel = float(kern.konfiguration()["steuerung_deckel_usd_tag"])
    rest = controlling.steuerung_rest_usd()
    anteil = rest / deckel if deckel else 0.0
    offen_stab = db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = 'stabs-agent' AND status = 'offen'").fetchone()[0]
    laeufe_stab = db.execute("SELECT COUNT(*) FROM laeufe WHERE agent = 'stabs-agent' AND ende >= ?", (jetzt.date().isoformat(),)).fetchone()[0]
    knapp, voll = anteil < STAB_REST_MIN, offen_stab > STAB_NACHRICHTEN_MAX
    zeilen.append({"stelle": "Stab", "akteur": ", ".join(a for a, ja in (("Gruender (Budget)", knapp), ("Architekt (Aufgabenschnitt)", voll)) if ja) or "Gruender (Budget), Architekt (Aufgabenschnitt)",
                   "kennzahl": f"{laeufe_stab} Läufe heute, {offen_stab} offene Nachrichten, Rest steuerung {rest:.2f} von {deckel:.2f} USD ({anteil:.0%})",
                   "schwelle": f"Rest unter {STAB_REST_MIN:.0%} oder mehr als {STAB_NACHRICHTEN_MAX} offene Nachrichten",
                   "ueber": knapp or voll, "werte": {"laeufe_heute": laeufe_stab, "nachrichten_offen": offen_stab, "rest_anteil": round(anteil, 3)}})

    auftraege = db.execute("SELECT COUNT(*) FROM architekt_auftraege WHERE run NOT IN (SELECT run FROM laeufe) AND ts < ?", (alt,)).fetchone()[0]
    testlaeufe = db.execute("SELECT COUNT(*) FROM zustimmungslaeufe WHERE zustand IN ('angefordert', 'laeuft') AND angefordert < ?", (alt,)).fetchone()[0]
    schritte = db.execute("SELECT COUNT(*) FROM aussenschritte WHERE status = 'in_arbeit' AND bedient_von = 'unternehmensarchitekt' AND COALESCE(begonnen, erstellt) < ?",
                          (alt,)).fetchone()[0]
    offen_arch = auftraege + testlaeufe + schritte
    zeilen.append({"stelle": "Architekt", "akteur": "Gruender",
                   "kennzahl": f"{offen_arch} offen älter als {ALT_H} h ({auftraege} Läufe ohne Buchung, {testlaeufe} Zustimmungsläufe, {schritte} Außenschritte in Arbeit)",
                   "schwelle": f"mehr als {ARCHITEKT_OFFEN_MAX} offen älter als {ALT_H} h", "ueber": offen_arch > ARCHITEKT_OFFEN_MAX,
                   "werte": {"offen_alt": offen_arch}})

    punkte = bei_dir(db) if punkte is None else punkte
    alter = max((_alter_h(p["seit"], jetzt) for p in punkte if p["seit"]), default=0.0)
    zeilen.append({"stelle": "Gruender", "akteur": "Gruender, der Stab bündelt",
                   "kennzahl": f"{len(punkte)} Punkte bei dir, der älteste {alter:.0f} h", "schwelle": f"mehr als {BEI_DIR_ZEILEN} oder der älteste über {ALT_H} h",
                   "ueber": len(punkte) > BEI_DIR_ZEILEN or alter > ALT_H, "werte": {"punkte": len(punkte), "aeltester_h": round(alter, 1)}})
    return zeilen


def _tragfaehigkeit_text(zeilen):
    return ("## Tragfähigkeit der geteilten Stellen\n\nÜber der Schwelle handelt, wer in der letzten Spalte steht.\n\n"
            + _tabelle(["Stelle", "Kennzahl", "Schwelle", "Über", "Wer handelt"], [(z["stelle"], z["kennzahl"], z["schwelle"], "ja" if z["ueber"] else "", z["akteur"])
                                                                                for z in zeilen]) + "\n")


# --- 0.16.1, Dashboard Scheibe 2a (OPL-25): Verhältnis der Arbeit und offene Punkte je ISO-Woche --------------------------------------------------------
# Nur lesend, keine Schemaänderung; Quellen `laeufe` (art, story, kosten_usd), `rueckgaben`, `massnahmen`, `nachrichten`. Nicht in `stand()`: nur lokal.
# Regel Verhältnis (erzwingt `verhaeltnis_je_woche`): Jede Art aus `platforms.arbeit` steht in GRUPPE_JE_ART genau einer Gruppe zu (Checked by:
# tests/test_dashboard_wochen.py, eine Art ohne Gruppe macht den Test rot). Umsetzung und Korrektur teilen die Art umsetzung: Ein Lauf der Art umsetzung zählt als
# Korrektur, sobald seine Story vor Laufbeginn eine Rückgabe hat (ab Runde 2); sonst Umsetzung. Läufe ohne Art oder mit unbekannter Art: „unbekannt“. Woche: ISO-Woche
# des Laufendes (sonst des Starts), UTC.
# Schwelle (ANNAHME, nicht aus einer Entscheidung belegt): Umsetzung unter UMSETZUNG_ANTEIL_MIN der Kosten der jüngsten Woche mit Läufen. Akteur: Architekt
# (Aufwandsschnitt), E-PO der Einheit.
# Regel offene Punkte (erzwingt `punkte_je_woche`): Zugang Maßnahmen = `erstellt`, Abgang = `geaendert` bei Status erledigt; Zugang Eskalationen = `erstellt`
# der Nachrichten mit Code escalation.%, Abgang = `erledigt_ts`. Schwelle (ANNAHME): Zugang über Abgang in der jüngsten und der Vorwoche zugleich, je Reihe.
# Akteur: E-PO der Einheit (Maßnahmen), Gruender (Eskalationen).
WOCHEN = 8
UMSETZUNG_ANTEIL_MIN = 0.4
GRUPPEN = ("Umsetzung", "Korrektur", "Prüfung", "Planung", "Eingang", "unbekannt")
GRUPPE_JE_ART = {
    "umsetzung": "Umsetzung", "auftrag": "Umsetzung",
    "integration": "Korrektur", "einarbeiten": "Korrektur",
    "prueflauf": "Prüfung", "zustimmungslauf": "Prüfung", "messlauf": "Prüfung", "team_pruefung": "Prüfung", "aussen_pruefung": "Prüfung", "fachreview": "Prüfung",
    "abnahme": "Prüfung", "feature_abnahme": "Prüfung", "go_pruefung": "Prüfung",
    "sitzung": "Planung", "sitzung_beitrag": "Planung", "planung_team": "Planung", "planung_nachplanen": "Planung", "planung_einheit": "Planung",
    "planung_korrektur": "Planung", "planung_vorlage": "Planung", "nachbestellung": "Planung", "feature_leer_tpo": "Planung", "feature_leer_epo": "Planung",
    "systemblick": "Planung", "retro": "Planung", "stichtag": "Planung",
    "zielblick": "Planung",  # 0.16.6, OPL-51 (E-3): Zielblick des E-PO am Etappenende
    "adhoc": "Umsetzung",  # S-592
    "p2_beitrag": "Planung",  # S-864: Rollenbeitrag zu P2
    "planpruefer_bericht": "Prüfung",  # S-485: Bericht des Planprüfers zum Prüfauftrag
    "eingang": "Eingang", "eingang_stab": "Eingang",
}
WOCHEN_AKTEUR_VERHAELTNIS = "Architekt (Aufwandsschnitt), E-PO der Einheit"


def arten_ohne_gruppe(arbeit):
    """Arten aus `platforms.arbeit` (Liste von {id, …}) ohne Gruppe, sortiert. Leer heißt: jede Art hat genau eine."""
    return sorted(a["id"] for a in arbeit if a["id"] not in GRUPPE_JE_ART)


def woche_von(ts):
    """ISO-Woche „JJJJ-Www“ (UTC) eines Zeitstempels oder None, wenn er leer oder unlesbar ist."""
    try:
        d = kern.zeit_lesen(ts).astimezone(timezone.utc)
    except (kern.Verweigert, ValueError, TypeError):
        return None
    jahr, woche, _ = d.isocalendar()
    return f"{jahr}-W{woche:02d}"


def wochen_liste(jetzt=None, n=WOCHEN):
    """Die letzten `n` ISO-Wochen bis einschließlich der von `jetzt`, älteste zuerst."""
    ende = jetzt or kern.jetzt()
    return [woche_von((ende - timedelta(weeks=a)).isoformat()) for a in range(n - 1, -1, -1)]


def verhaeltnis_je_woche(db, wochen):
    """{Woche: {Gruppe: {laeufe, usd}}} für `wochen`, jede Gruppe in jeder Woche (auch 0)."""
    aus = {w: {g: {"laeufe": 0, "usd": 0.0} for g in GRUPPEN} for w in wochen}
    erste = {}
    for z in db.execute("SELECT eintrag, ts FROM rueckgaben ORDER BY ts"):
        erste.setdefault(z["eintrag"], z["ts"])
    for z in db.execute("SELECT art, story, start, ende, kosten_usd FROM laeufe"):
        woche = woche_von(z["ende"]) or woche_von(z["start"])
        if woche not in aus:
            continue
        gruppe = GRUPPE_JE_ART.get(z["art"] or "", "unbekannt")
        if z["art"] == "umsetzung" and z["story"] and z["story"] in erste:
            try:
                if kern.zeit_lesen(z["start"] or z["ende"]) >= kern.zeit_lesen(erste[z["story"]]):
                    gruppe = "Korrektur"
            except (kern.Verweigert, ValueError, TypeError):
                pass
        aus[woche][gruppe]["laeufe"] += 1
        aus[woche][gruppe]["usd"] += z["kosten_usd"] or 0.0
    return aus


def verhaeltnis_signal(daten):
    """{kennzahl, schwelle, ueber, akteur} nach der Regel oben, aus dem Ergebnis von `verhaeltnis_je_woche`."""
    belegt = [w for w, g in daten.items() if sum(x["usd"] for x in g.values()) > 0]
    schwelle = f"Umsetzung unter {UMSETZUNG_ANTEIL_MIN:.0%} der Kosten der jüngsten Woche mit Läufen (Annahme)"
    if not belegt:
        return {"kennzahl": "Umsetzung: keine Kosten in den Wochen", "schwelle": schwelle, "ueber": False, "akteur": WOCHEN_AKTEUR_VERHAELTNIS}
    woche = belegt[-1]
    summe = sum(x["usd"] for x in daten[woche].values())
    anteil = daten[woche]["Umsetzung"]["usd"] / summe
    return {"kennzahl": f"{woche}: Umsetzung {anteil:.0%} der Kosten", "schwelle": schwelle, "ueber": anteil < UMSETZUNG_ANTEIL_MIN, "akteur": WOCHEN_AKTEUR_VERHAELTNIS}


def punkte_je_woche(db, wochen):
    """{Woche: {massnahmen_zugang, massnahmen_abgang, eskalationen_zugang, eskalationen_abgang}} für `wochen`."""
    aus = {w: dict.fromkeys(("massnahmen_zugang", "massnahmen_abgang", "eskalationen_zugang", "eskalationen_abgang"), 0) for w in wochen}

    def zaehle(sql, feld):
        for z in db.execute(sql):
            woche = woche_von(z[0])
            if woche in aus:
                aus[woche][feld] += 1

    zaehle("SELECT erstellt FROM massnahmen", "massnahmen_zugang")
    zaehle("SELECT geaendert FROM massnahmen WHERE status = 'erledigt'", "massnahmen_abgang")
    zaehle("SELECT erstellt FROM nachrichten WHERE code LIKE 'escalation.%'", "eskalationen_zugang")
    zaehle("SELECT erledigt_ts FROM nachrichten WHERE code LIKE 'escalation.%' AND erledigt_ts IS NOT NULL", "eskalationen_abgang")
    return aus


def punkte_signale(daten):
    """Je Reihe (Maßnahmen, Eskalationen) {kennzahl, schwelle, ueber, akteur}: über, wenn der Zugang in der jüngsten und der Vorwoche größer als der Abgang ist."""
    wochen = list(daten)
    aus = []
    for name, praefix, akteur in (("Maßnahmen", "massnahmen", "E-PO der Einheit"), ("Eskalationen", "eskalationen", "Gruender")):
        saldo = [daten[w][f"{praefix}_zugang"] - daten[w][f"{praefix}_abgang"] for w in wochen[-2:]]
        aus.append({"kennzahl": f"{name}: Saldo (Zugang minus Abgang) {', '.join(f'{w} {s:+d}' for w, s in zip(wochen[-2:], saldo))}",
                    "schwelle": "Zugang über Abgang in der jüngsten und der Vorwoche zugleich (Annahme)",
                    "ueber": len(saldo) == 2 and all(s > 0 for s in saldo), "akteur": akteur})
    return aus


# --- S-661, E7-b2: Rückgaben in der Lage ---------------------------------------------------------------------------------------------------------------
# Nur lesend, nur lokal. Regel (erzwingen `rueckgaben_je_woche`, `runden_je_etappe`; Checked by: tests/test_rueckgaben_lage.py): Jede Rückgabe zählt in der
# ISO-Woche (UTC) ihres Zeitpunkts in genau einer Spalte ihrer Ursache. Runde ist hier die Zahl der Berichte mit fertig=true einer Story, nicht `eintraege.runde`.
# In den Schnitt gehen nur abgenommene Stories. Eine Etappe gehört zu einer Planung: die ihres Sprints, ohne Sprint die der Story.
URSACHEN_SPALTEN = (*ergebnisse.URSACHEN, ergebnisse.URSACHE_OHNE)
OHNE_WERT = "–"


def rueckgaben_je_woche(db, wochen):
    """{Woche: {Ursache: Zahl}} für `wochen`, jede Spalte aus URSACHEN_SPALTEN in jeder Woche (auch 0)."""
    aus = {w: dict.fromkeys(URSACHEN_SPALTEN, 0) for w in wochen}
    for z in db.execute("SELECT ts, ursache FROM rueckgaben"):
        woche = woche_von(z["ts"])
        if woche in aus:
            aus[woche][z["ursache"]] += 1
    return aus


def runden_je_etappe(db):
    """[(Planung oder „-“, Etappe, abgenommene Stories, Schnitt der Runden oder None)] je Etappe mit einer nicht verworfenen Story, nach Planung und Etappe."""
    runden = {z["eintrag"]: z["n"] for z in db.execute("SELECT eintrag, COUNT(*) AS n FROM berichte WHERE fertig = 1 GROUP BY eintrag")}
    sprints = {z["id"]: z["planung"] for z in db.execute("SELECT id, planung FROM sprints")}
    etappen = {}
    for story in db.execute("SELECT * FROM eintraege WHERE ebene = 'story' AND status != 'verworfen'").fetchall():
        etappe = planung.etappe_der_story(story)
        if etappe < 1:
            continue
        kennung = _planung_der_story(db, story, sprints)
        werte = etappen.setdefault((kennung, etappe), [])
        if story["status"] == "abgenommen":
            werte.append(runden.get(story["id"], 0))
    return [(k, e, len(werte), sum(werte) / len(werte) if werte else None)
            for (k, e), werte in sorted(etappen.items(), key=lambda x: (len(x[0][0]), x[0]))]


def rueckgaben_ursachen_text(db, jetzt=None):
    """Abschnitte „Rückgaben je ISO-Woche“ und „Runden je abgenommener Story je Etappe“ für `unternehmen`."""
    wochen = rueckgaben_je_woche(db, wochen_liste(jetzt))
    text = ("## Rückgaben je ISO-Woche und Ursache (E7-b2)\n\nZahl der Rückgaben, ISO-Woche in UTC. Spalte ohne: Bestand und Rückgaben ohne Zuordnung.\n\n"
            + _tabelle(["Woche", *URSACHEN_SPALTEN], [(w, *(z[u] for u in URSACHEN_SPALTEN)) for w, z in wochen.items()]) + "\n")
    text += ("## Runden je abgenommener Story je Etappe (E7-b2)\n\nRunde: ein Bericht mit fertig=true. Schnitt nur über abgenommene Stories, ohne eine: "
             f"{OHNE_WERT}.\n\n"
             + _tabelle(["Planung", "Etappe", "abgenommene Stories", "Runden im Schnitt"],
                        [(k, e, n, OHNE_WERT if schnitt is None else f"{schnitt:.1f}") for k, e, n, schnitt in runden_je_etappe(db)]) + "\n")
    return text


def wochen_text(db, jetzt=None):
    """Abschnitt „Aufwand und offene Punkte je Woche“ für `unternehmen`: Tabellen und je Kennzahl Schwelle und Akteur (D17)."""
    wochen = wochen_liste(jetzt)
    v, p = verhaeltnis_je_woche(db, wochen), punkte_je_woche(db, wochen)
    zeilen = []
    for w in wochen:
        summe_l, summe_k = sum(x["laeufe"] for x in v[w].values()), sum(x["usd"] for x in v[w].values())
        zeilen.append((w, *(f"{x['laeufe']} / {x['usd']:.2f} USD ({(x['usd'] / summe_k if summe_k else 0):.0%})" for x in (v[w][g] for g in GRUPPEN)), summe_l))
    text = ("## Aufwand je ISO-Woche (OPL-25)\n\nJe Gruppe: Läufe / Kosten (Anteil der Kosten). Korrektur: Art umsetzung nach der ersten Rückgabe der Story, dazu integration "
            "und einarbeiten. Läufe ohne Art oder mit unbekannter Art: unbekannt.\n\n" + _tabelle(["Woche", *GRUPPEN, "Läufe gesamt"], zeilen) + "\n")
    text += ("## Offene Punkte je ISO-Woche\n\nZugang: Maßnahmen `erstellt`, Eskalationen `erstellt`; Abgang: Maßnahmen `geaendert` bei erledigt, Eskalationen "
             "`erledigt_ts`.\n\n" + _tabelle(["Woche", "Maßnahmen Zugang", "Maßnahmen Abgang", "Eskalationen Zugang", "Eskalationen Abgang"],
                                              [(w, p[w]["massnahmen_zugang"], p[w]["massnahmen_abgang"], p[w]["eskalationen_zugang"], p[w]["eskalationen_abgang"])
                                               for w in wochen]) + "\n")
    signale = [verhaeltnis_signal(v), *punkte_signale(p)]
    text += "## Kennzahlen mit Schwelle und Akteur\n\n" + _tabelle(["Kennzahl", "Schwelle", "Über", "Wer handelt"],
                                                                     [(s["kennzahl"], s["schwelle"], "ja" if s["ueber"] else "", s["akteur"]) for s in signale]) + "\n"
    return text


def unternehmen(s=None, lokal=False):
    """Markdown-Sicht der Firma. 0.15.0, Baustein d (Spec D1): `lokal` wie `einheit(mit_grund)`. Ohne ihn (Bericht an die Grundstruktur, `austausch.bericht`)
    stehen nur Kennungen und Zahlen da; mit ihm (`./firma lage`, `erzeugen`) dazu Wozu, Danach und Titel der Ziele."""
    s = s or stand()
    text = f"# Unternehmen\n\nStand: {s['zeit']} · Organisation {s['version']} · Rahmen: {s['rahmen']}\n\n**Lage: {_ampel(s)}**\n\n"
    if "Mehrkosten" in _ampel(s):  # Prüfung zu 0.13.0 (R4-13): wer handelt und womit
        text += (f"{MEHRKOSTEN_WER}\n\n")
    sperren = {}
    if lokal:  # S-719 (E7-h): neu gegen den laufenden Stand, git vor dem Lesen unten; nur Release-Stories laufender Etappen (Nachbesserung)
        with kern.lesen() as db:
            release = release_der_etappen(db)
        sperren = einspielsperre.gesperrt(release)
    with kern.lesen() as db:
        text += _bei_dir_text(bei_dir(db, mit_text=lokal), lokal)
        text += _beim_architekten_text(s["beim_architekten"] if "beim_architekten" in s else beim_architekten(db))  # S-664 (E7-e2)
        if lokal:  # S-696: Freitext der Meldungen, nie im Bericht an die Grundstruktur
            text += vollmacht.entscheidungen_text(db)
        text += _fortschritt_text(s["fortschritt"] if "fortschritt" in s else fortschritt(db))
        text += _etappen_text(s["etappen"] if "etappen" in s else etappen_lage(db), sperre_hinweise(db, sperren))  # S-718 (E7-a), S-719 (E7-h)
        token = tokenbericht.je_tag(db, tokenbericht.tage_liste(tokenbericht.TAGE_STANDARD))  # Spec D6: nur Zahlen
        rueckgaben = s["rueckgaben"] if "rueckgaben" in s else rueckgaben_lage(db)
        trag = s["tragfaehigkeit"] if "tragfaehigkeit" in s else tragfaehigkeit(db)
        wochen = wochen_text(db) + rueckgaben_ursachen_text(db) if lokal else ""  # nur Zahlen, aber nur lokal: nicht im Bericht an die Grundstruktur
    text += wochen
    text += "## Token und Kosten je Tag (UTC, Firma)\n\n" + tokenbericht.tabelle(token) + "\n"
    if lokal:  # Spec D6, Variante B: die Lieferung des Architekten nur lokal
        text += tokenbericht.architekt_abschnitt(list(token)) + "\n"
    text += _rueckgaben_text(rueckgaben)
    text += _tragfaehigkeit_text(trag)
    text += f"Nachweiskette: {'heil' if s['kette']['ok'] else 'DEFEKT: ' + s['kette']['fehler']}, {s['kette']['eintraege']} Einträge\n\n"
    text += "## Für Gruender und das Sparring\n\n"
    text += _tabelle(["Freigabe", "Art", "Von", "Seit"], [(f["id"], f["art"], f["von"], f["erstellt"]) for f in s["freigaben"]])
    text += "\nAußenschritte (Eintrag 052, `./firma aussen zeigen <AS-n>`):\n\n" + _tabelle(["Außenschritt", "Art", "Bezug", "Status", "Für", "Von", "Seit"],
        [(z["id"], z["art"], z["bezug"], z["status"], z["bediener"], z["von"], z["erstellt"]) for z in s["aussenschritte"]])
    text += f"\nOffene Nachrichten: {s['fuer_menschen'] or 'keine'}\n\n"
    text += "## Budget je Einheit (EUR)\n\n"
    text += _tabelle(["Einheit", "Topf", "Plan", "Ist", "Rest", "Warnung"], [(b["einheit"], b["topf"], _geld(b["plan_eur"]), _geld(b["ist_eur"]), _geld(b["rest_eur"]), "ja" if b["warnung"] else "") for b in s["budget"]])
    text += f"\nSteuerung heute, Rest: {s['steuerung_rest_usd']:.2f} USD\n\n"
    text += _wochenbudget_text(s["wochenbudget"] if "wochenbudget" in s else controlling.wochenbudgets_lage())
    text += _ziele_text(s.get("ziele") or [])
    text += "## Backlog\n\n" + _tabelle(["Ebene", "Status", "Anzahl"], s["backlog"])
    text += f"\nOffene Einwände: {s['einwaende_offen']} · Meinungen gezählt: {s['meinungen']}\n\n"
    text += "## Verworfen (Eintrag 048)\n\n" + _tabelle(["Id", "Eintrag", "Einträge", "Mensch", "Zeit"], [(v["id"], v["eintrag"], v["betroffen"], v["mensch"], v["ts"]) for v in s["verworfen"]])
    text += "\n## Läufe\n\n"
    text += f"Gesamt: {s['summen']['laeufe']}, Fehler: {s['summen']['fehler']}, Kosten: {s['summen']['kosten']:.4f} USD, Arbeitszeit: {s['summen']['dauer'] / 3600000:.2f} h. Aktiv: {len(s['aktive_laeufe'])}.\n\n"
    text += _laeufe_tabelle(s["laeufe"])
    text += "\n## Einschränkungen\n\n" + _tabelle(["Id", "Art", "Ziel", "Von"], [(e["id"], e["art"], e["ziel"], e["von"]) for e in s["einschraenkungen"]])
    text += "\n## Sperren\n\n" + _tabelle(["Agent", "Gegenstand", "Lauf", "Ablauf"], [(z["agent"], z["gegenstand"], z["run"], z["ablauf"]) for z in s["sperren"]])
    text += "\n## Verweigert (REFUSED, je Art)\n\n" + _tabelle(["Art", "Anzahl"], s["verweigert_je_art"])
    return text


def _wochenbudget_text(zeilen):
    """0.16.6, Teil 2: Wochenbudget je Einheit in USD, ISO-Woche (UTC). Steht nur da, wenn eine Einheit eines hat."""
    if not zeilen:
        return ""
    return ("## Wochenbudget je Einheit (USD, ISO-Woche UTC)\n\nIst aus den Läufen der Einheit in der Woche. Erreicht: Der Takt startet keine Läufe der Einheit bis "
            f"zum Wochenwechsel; es handelt {controlling.WOCHENBUDGET_AKTEUR} (`./firma wochenbudget setzen <Einheit> <usd> --diese-woche --mensch gruender`).\n\n"
            + _tabelle(["Einheit", "Woche", "Plan", "Ist", "Rest", "Erreicht"],
                       [(w["einheit"], w["woche"], f"{w['plan_usd']:.2f}" + (" (erhöht)" if w["erhoeht"] else ""), f"{w['ist_usd']:.2f}", f"{w['rest_usd']:.2f}",
                         "ja" if w["erreicht"] else "") for w in zeilen]) + "\n")


def _ziele_text(ziele):
    """0.13.0, Block 7b (Richtung Gruender 14.11.): was ein Ziel über alle Planungen gekostet hat, inklusive Nacharbeit, gegen die Summe der geplanten Budgets.
    „Mehrkosten“ ab 25 % über dieser Summe ist ein Hinweis, keine Sperre; seit dem Nachtrag macht er die Ampel GELB. Die Zielsperre zählt nur die laufende
    Planung; ohne Budget dieser Planung ist das Ziel gesperrt (`zielbudget_fehlt`)."""
    def planung(z):
        if not z["planung"]:
            return controlling.NAECHSTE
        return z["planung"] + (" (abgeschlossen)" if z["planung_status"] == "abgeschlossen" else "")
    zeilen = [(z["ziel"], z["topf"], z["planungen"], planung(z), _geld(z["budget_planung_eur"]), _geld(z["ist_planung_eur"]),
               _geld(z["budget_gesamt_eur"]), _geld(z["ist_gesamt_eur"]), ", ".join(z["hinweise"])) for z in ziele]
    return ("## Budget je Ziel über alle Planungen (EUR)\n\nGesamt: Ist und Summe der Budgets über alle Planungen des Ziels, mit Nacharbeit. Die Zielsperre zählt nur "
            "die Planung des Ziels; ohne Budget der laufenden Planung ist das Ziel gesperrt (zielbudget_fehlt). „Mehrkosten“: Ist gesamt mindestens 25 % über "
            "der Summe der Budgets, die Ampel steht dann auf GELB.\n\n"
            + _tabelle(["Ziel", "Topf", "Planungen", "Planung", "Budget Planung", "Ist Planung", "Budget gesamt", "Ist gesamt", "Hinweis"], zeilen) + "\n")


def _laeufe_tabelle(laeufe):
    return _tabelle(
        ["Lauf", "Agent", "Modell", "Story", "Topf", "Dauer ms", "Turns", "USD", "Fehler", "Verweigert"],
        [(z["run"], z["agent"], z["modell"], z["story"] or "-", z["topf"], z["dauer_ms"], z["turns"], f"{z['kosten_usd']:.4f}", "ja" if z["is_error"] else "", len(json.loads(z["permission_denials"]))) for z in laeufe],
    )


# --- F-63 (S-165): Einheitenbericht als Verdichtung der Teams ---------------------------------------------------------------------------------------
# Regel (erzwingt `einheit_summe`): Die Summe der Einheit ist die Summe der Zeilen je Team plus der Zeile ohne Team (Tandem: Buchungen mit leerem `team`, etwa
# PO und Agility Master der Einheit). Zugeordnet wird je Buchung über `buchungen.team` und `buchungen.einheit`. Die Rechnung steht in der Ausgabe.
# Schwelle: Die Summe der Zeilen muss die unabhängig gerechnete Einheitensumme (`SUM` über `buchungen.einheit`) auf EINHEIT_TOLERANZ_USD genau treffen;
# weicht sie ab, steht die Abweichung da. Akteur: Architekt (Zuordnung der Buchungen, Schnitt der Teams). Checked by: tests/test_einheitenbericht.py.
OHNE_TEAM = "ohne Team (Tandem)"
EINHEIT_TOLERANZ_USD = 0.00005
EINHEIT_WER = "Architekt"


def einheit_summe(je_team, gesamt_usd, gesamt_laeufe):
    """Verdichtung: {zeilen: [(team, usd, laeufe)], usd, laeufe, gesamt_usd, gesamt_laeufe, abweichung_usd, stimmt, rechnung}. `je_team`: Zeilen mit team, usd, laeufe
    (team leer = ohne Team). Läufe zählen je Team einmal; ein Lauf mit Buchungen in zwei Teams steht in beiden Zeilen, die Summe der Läufe ist darum die der Zeilen."""
    zeilen = [((z["team"] or OHNE_TEAM), float(z["usd"]), int(z["laeufe"])) for z in je_team]
    usd = round(sum(z[1] for z in zeilen), 6)
    laeufe = sum(z[2] for z in zeilen)
    abweichung = round(usd - float(gesamt_usd), 6)
    rechnung = " + ".join(f"{t} {u:.4f}" for t, u, _ in zeilen) or "keine Zeilen"
    return {"zeilen": zeilen, "usd": usd, "laeufe": laeufe, "gesamt_usd": float(gesamt_usd), "gesamt_laeufe": int(gesamt_laeufe), "abweichung_usd": abweichung,
            "stimmt": abs(abweichung) <= EINHEIT_TOLERANZ_USD, "rechnung": f"{rechnung} = {usd:.4f} USD"}


def _einheit_summe_text(s):
    text = ("\n## Summe der Einheit (Verdichtung der Teams)\n\nRegel: Summe der Einheit = Summe der Teams plus Zeile ohne Team (Tandem); zugeordnet je Buchung über "
            "`buchungen.team` und `buchungen.einheit`.\n\n")
    text += f"Rechnung: {s['rechnung']}\n\nLäufe: {' + '.join(str(z[2]) for z in s['zeilen']) or '0'} = {s['laeufe']}\n\n"
    text += (f"Gegenprobe: Summe über die Einheit {s['gesamt_usd']:.4f} USD, Abweichung {s['abweichung_usd']:.6f} USD. Schwelle: höchstens {EINHEIT_TOLERANZ_USD} USD; "
             f"Akteur: {EINHEIT_WER}; "
             f"{'eingehalten' if s['stimmt'] else 'ÜBERSCHRITTEN (Zuordnung der Buchungen prüfen)'}.\n")
    return text


def einheit(kennung, m=None, mit_grund=False):
    """Dashboard einer Einheit. Eintrag 048: Verworfene stehen mit Kennung VW-n; den Grund zeigt nur `mit_grund` (lokale Datei aus `erzeugen`), der Bericht an die
    Grundstruktur ruft ohne ihn auf."""
    m = m or kern.modell()
    teams = [t + (" (Laufbetrieb)" if d.get("quelle") == "laufzeit" else "") for t, d in m["teams"].items() if d.get("unit") == kennung]  # Eintrag 049
    with kern.lesen() as db:
        eintraege = kern.zeilen(db.execute("SELECT id, ebene, team, etappe, status, claim_agent FROM eintraege WHERE einheit = ? ORDER BY ebene, id", (kennung,)))
        offen = db.execute("SELECT COUNT(*) FROM befunde b JOIN eintraege e ON e.id = b.eintrag WHERE e.einheit = ? AND b.art = 'einwand' AND b.geschlossen IS NULL "
                           "AND e.status != 'verworfen'", (kennung,)).fetchone()[0]
        verwerfungen = backlog.verwerfungen(db)
        verben = kern.zeilen(db.execute("SELECT id, verb, gegenstand, status FROM verben WHERE einheit = ? ORDER BY ts DESC, id DESC LIMIT ?", (kennung, JUENGSTE)))
        je_team = kern.zeilen(db.execute("SELECT team, COALESCE(SUM(kosten_usd), 0) AS usd, COUNT(DISTINCT run) AS laeufe FROM buchungen WHERE einheit = ? GROUP BY team ORDER BY team", (kennung,)))
        gesamt = db.execute("SELECT COALESCE(SUM(kosten_usd), 0) AS usd, COUNT(DISTINCT run) AS laeufe FROM buchungen WHERE einheit = ?", (kennung,)).fetchone()
    text = f"# Einheit {kennung}\n\nStand: {kern.jetzt_iso()} · Teams: {', '.join(teams) or 'keine'}\n\n## Budget (EUR)\n\n"
    zeilen = [(t, *(lambda b: (_geld(b["plan_eur"]), _geld(b["ist_eur"]), _geld(b["rest_eur"]), "ja" if b["warnung"] else ""))(controlling.rest_im_topf(kennung, t))) for t in controlling.TOEPFE]
    text += _tabelle(["Topf", "Plan", "Ist", "Rest", "Warnung"], zeilen)
    text += "\n## Aufwand je Team\n\n" + _tabelle(["Team", "USD", "Läufe"], [(z["team"] or OHNE_TEAM, f"{z['usd']:.4f}", z["laeufe"]) for z in je_team])
    text += _einheit_summe_text(einheit_summe(je_team, gesamt["usd"], gesamt["laeufe"]))

    def status(e):
        return f"verworfen ({verwerfungen[e['id']]['id']})" if e["status"] == "verworfen" and e["id"] in verwerfungen else e["status"]
    text += "\n## Features und Stories\n\n" + _tabelle(["Id", "Ebene", "Team", "Etappe", "Status", "Claim"], [(e["id"], e["ebene"], e["team"] or "-", e["etappe"] or "-", status(e), e["claim_agent"] or "-") for e in eintraege])
    if mit_grund:
        eigene = {verwerfungen[e["id"]]["id"]: verwerfungen[e["id"]] for e in eintraege if e["status"] == "verworfen" and e["id"] in verwerfungen}
        text += "\n## Verworfen, mit Grund (Eintrag 048)\n\n" + _tabelle(["Id", "Eintrag", "Mensch", "Zeit", "Grund"], [(k, v["eintrag"], v["mensch"], v["ts"], v["grund"]) for k, v in sorted(eigene.items())])
    text += f"\nOffene Einwände: {offen}\n\n## Fälle des Leitstands\n\n" + _tabelle(["Id", "Verb", "Gegenstand", "Status"], [(v["id"], v["verb"], v["gegenstand"], v["status"]) for v in verben])
    return text


SCHEMA_PFAD = Path(__file__).resolve().parent / "schemas" / "dashboard-export.schema.json"
_TYPEN = {"string": str, "boolean": bool, "object": dict, "array": list}


def _typ_ok(wert, typ):
    if typ == "integer":
        return isinstance(wert, int) and not isinstance(wert, bool)
    if typ == "number":
        return isinstance(wert, (int, float)) and not isinstance(wert, bool)
    return isinstance(wert, _TYPEN[typ])


def schema_fehler(wert, schema, pfad="$"):
    """Prüft gegen die Teilmenge von JSON Schema, die das Export-Schema nutzt (type, required, properties, items, minItems, maxItems). Liefert Fehlertexte, leer heißt gültig."""
    fehler = []
    if "type" in schema and not _typ_ok(wert, schema["type"]):
        return [f"{pfad}: erwartet {schema['type']}"]
    if isinstance(wert, dict):
        fehler += [f"{pfad}.{k}: fehlt" for k in schema.get("required", []) if k not in wert]
        for k, teil in schema.get("properties", {}).items():
            if k in wert:
                fehler += schema_fehler(wert[k], teil, f"{pfad}.{k}")
    if isinstance(wert, list):
        if len(wert) < schema.get("minItems", 0) or len(wert) > schema.get("maxItems", len(wert)):
            fehler.append(f"{pfad}: Länge {len(wert)} außerhalb der Grenzen")
        items = schema.get("items")
        for i, w in enumerate(wert):
            teil = items[i] if isinstance(items, list) and i < len(items) else items if isinstance(items, dict) else None
            if teil:
                fehler += schema_fehler(w, teil, f"{pfad}[{i}]")
    return fehler


def export_json(s=None):
    """Das Dashboard als JSON-Text, gegen das Schema im Repo geprüft; ungültige Daten werden nicht ausgegeben."""
    s = s or stand()
    daten = json.loads(json.dumps({**s, "ampel": _ampel(s)}, ensure_ascii=False))
    fehler = schema_fehler(daten, json.loads(SCHEMA_PFAD.read_text(encoding="utf-8")))
    if fehler:
        raise kern.Verweigert("export_schema_verletzt", fehler=fehler)
    return json.dumps(daten, ensure_ascii=False, indent=2, sort_keys=True)


@kern.antwortet
def erzeugen():
    """Schreibt die Dashboards neu. Ohne Nachweis-Eintrag für den Inhalt, nur die Tatsache."""
    m = kern.modell()
    ordner = kern.laufzeit() / "dashboards"
    s = stand()
    kern.text_schreiben(ordner / "unternehmen.md", unternehmen(s, lokal=True))  # 0.15.0, Baustein d: lokale Datei, mit Wozu und Danach
    dateien = ["unternehmen.md"]
    for kennung in sorted(m["units"]):
        kern.text_schreiben(ordner / f"einheit-{kennung}.md", einheit(kennung, m, mit_grund=True))
        dateien.append(f"einheit-{kennung}.md")
    kern.nachweis("dashboard.erzeugen", {"dateien": dateien}, akteur="dashboard")
    return {"ordner": "laufzeit/dashboards", "dateien": dateien, "ampel": _ampel(s)}
