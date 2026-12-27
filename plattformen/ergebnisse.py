"""0.15.0, Vertrag (Schema 14): Ergebnisse je Kriterium (`kriterium_ergebnisse`) und Rückgaben mit Art (`rueckgaben`), Schreiben und Lesen an einer Stelle.

Schreiben: Zählung nach dem Prüflauf (Baustein c), Abnahme des T-PO (c), Außenschritt mit Kriterium (c), Messung über die CLI (c), jede Rückgabe einer Story
(`backlog.rueckgabe_buchen`, `prueflauf._zurueckgeben`). Lesen: Dashboard, Tagesblatt, Prozent je Ziel (d), Auftrag des T-PO (c).

Dieses Modul importiert nur `kern`, damit `prueflauf`, `integration`, `fachreview`, `backlog`, `aussen`, `takt` und `dashboard` es nutzen können. Es hat
kein Werkzeug und schreibt keinen Nachweis: Der Aufrufer schreibt seinen Nachweis in derselben Transaktion und trägt die Kennung darin. Texte (`notiz`,
`grund`, `beleg`) stehen nur in der Datenbank.
"""
import json

import kern

STATUS = ("erfuellt", "nicht_erfuellt", "offen")
QUELLEN = ("zaehlung", "abnahme", "aussenschritt", "messung")
STUFEN = ("muss", "soll", "kann")
RUECKGABE_ARTEN = ("kriterium_nicht_erfuellt", "stand_geaendert", "hauptzweig", "einwand", "prueflauf", "zaehlung", "infra", "sonstiges")
PLATTFORM_ARTEN = ("prueflauf_grenze",)  # S-584 (G-28): setzt nur die Plattform (`prueflauf.ausfuehren`), nie `zurueckgeben`
URSACHEN = ("infrastruktur", "kriterium", "bau", "umfang")  # E7-b1: Ursache einer Rückgabe
URSACHE_OHNE = "ohne"  # E7-b1: Bestand und Rückgaben ohne Zuordnung; wird nicht nachgetragen
URSACHE_VORRANG = ("umfang", "kriterium", "bau", "infrastruktur")  # E7-b1: bei mehreren Codes; `infrastruktur` nur, wenn kein anderer Wert zutrifft
TEXT_MAX = 2000  # Beleg, Notiz, Grund, Wert: mehr gehört in eine Datei, auf die der Beleg zeigt


def _kurz(name, wert):
    if not isinstance(wert, str):
        raise kern.Verweigert("feld_ungueltig", feld=name)
    if len(wert) > TEXT_MAX:
        raise kern.Verweigert("feld_zu_lang", feld=name, max=TEXT_MAX)
    return wert


def aktuelle_version(db, eintrag, schluessel):
    """Höchste Fassung des Kriteriums oder None."""
    zeile = db.execute("SELECT MAX(version) FROM kriterien WHERE eintrag = ? AND schluessel = ?", (eintrag, schluessel)).fetchone()
    return zeile[0] if zeile and zeile[0] is not None else None


def _nur_messlauf(db, eintrag, schluessel, version):
    """S-528: Trägt die Fassung eine Messvorschrift, die nur ein Messlauf zählt (`zaehlung.MESSLAUF_REGEL`), oder ist sie eine Zahl an einer Story, für die
    `kern.zahl_nur_messlauf` gilt? Dieses Modul importiert nur `kern`."""
    zeile = db.execute("SELECT k.messung, k.pruefart, k.ts, e.ebene FROM kriterien k LEFT JOIN eintraege e ON e.id = k.eintrag "
                       "WHERE k.eintrag = ? AND k.schluessel = ? AND k.version = ?", (eintrag, schluessel, version)).fetchone()
    if zeile["pruefart"] == "zahl" and zeile["ebene"] == "story" and kern.zahl_nur_messlauf(zeile["ts"]):
        return True
    try:
        form = json.loads(zeile["messung"] or "{}")
    except (TypeError, ValueError):
        return False
    return isinstance(form, dict) and form.get("regel") == "messlauf_gezaehlt"


def ergebnis_schreiben(db, eintrag, schluessel, status, quelle, beleg, von, wert="", soll="", bezug="", produkt="", commit_hash="", notiz="", version=None):
    """Hängt ein Ergebnis an, in der offenen Transaktion. Ohne `version` gilt die aktuelle Fassung. Verweigert `kriterium_unbekannt`, `version_unbekannt`,
    `ergebnis_status_ungueltig`, `ergebnis_quelle_ungueltig`, `beleg_fehlt`. Liefert {id, version}."""
    if status not in STATUS:
        raise kern.Verweigert("ergebnis_status_ungueltig", erlaubt=list(STATUS))
    if quelle not in QUELLEN:
        raise kern.Verweigert("ergebnis_quelle_ungueltig", erlaubt=list(QUELLEN))
    if not isinstance(beleg, str) or not beleg.strip():
        raise kern.Verweigert("beleg_fehlt")
    for name, feld in (("beleg", beleg), ("wert", wert), ("soll", soll), ("bezug", bezug), ("produkt", produkt), ("commit_hash", commit_hash), ("notiz", notiz),
                       ("von", von)):
        _kurz(name, feld)
    aktuell = aktuelle_version(db, eintrag, schluessel)
    if aktuell is None:
        raise kern.Verweigert("kriterium_unbekannt", eintrag=eintrag, schluessel=schluessel)
    if version is None:
        version = aktuell
    elif not db.execute("SELECT 1 FROM kriterien WHERE eintrag = ? AND schluessel = ? AND version = ?", (eintrag, schluessel, version)).fetchone():
        raise kern.Verweigert("version_unbekannt", eintrag=eintrag, schluessel=schluessel, version=version)
    if status == "erfuellt" and quelle != "zaehlung" and _nur_messlauf(db, eintrag, schluessel, version):
        raise kern.Verweigert("zahl_nur_messlauf", eintrag=eintrag, schluessel=schluessel)  # S-528 (T-74, I-8): an der einen Schreibstelle
    kennung = kern.neue_id(db, "KE")
    zeile = db.execute("SELECT runde FROM eintraege WHERE id = ?", (eintrag,)).fetchone()  # S-445: Ob eine Runde später ist, steht in Daten
    db.execute("INSERT INTO kriterium_ergebnisse (id, eintrag, schluessel, version, status, wert, soll, quelle, bezug, produkt, commit_hash, beleg, notiz, von, ts, "
               "runde) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (kennung, eintrag, schluessel, version, status, wert, soll, quelle, bezug, produkt, commit_hash, beleg, notiz, von, kern.jetzt_iso(),
                zeile["runde"] if zeile else None))
    return {"id": kennung, "version": version}


def ergebnisse_aktuell(db, eintrag):
    """Je Schlüssel der aktuellen Fassung: Stufe, Prüfart, Messvorschrift und das jüngste Ergebnis dieser Fassung (Einfügereihenfolge). Ohne Ergebnis gilt
    `offen` mit leerer Quelle. Ergebnisse älterer Fassungen zählen nicht. Liefert {schluessel: {...}}, sortiert nach Schlüssel.
    S-529 (R-21): `veraltet` {feature, schritt} steht nur an einem Ergebnis, das ein Korrektur-Feature veraltet hat (`veraltet_setzen`)."""
    kriterien = db.execute(
        """SELECT k.schluessel, k.version, k.pruefart, k.stufe, k.messung FROM kriterien k
           JOIN (SELECT schluessel, MAX(version) AS v FROM kriterien WHERE eintrag = ? GROUP BY schluessel) n ON k.schluessel = n.schluessel AND k.version = n.v
           WHERE k.eintrag = ? ORDER BY k.schluessel""", (eintrag, eintrag)).fetchall()
    aus = {}
    for k in kriterien:
        e = db.execute("SELECT id, status, wert, soll, quelle, beleg, ts FROM kriterium_ergebnisse WHERE eintrag = ? AND schluessel = ? AND version = ? "
                       "ORDER BY rowid DESC LIMIT 1", (eintrag, k["schluessel"], k["version"])).fetchone()
        aus[k["schluessel"]] = {"version": k["version"], "pruefart": k["pruefart"], "stufe": k["stufe"], "messung": k["messung"],
                                "status": e["status"] if e else "offen", "quelle": e["quelle"] if e else "", "wert": e["wert"] if e else "",
                                "soll": e["soll"] if e else "", "beleg": e["beleg"] if e else "", "ts": e["ts"] if e else "", "ergebnis": e["id"] if e else ""}
        alt = db.execute("SELECT feature, schritt FROM ergebnisse_veraltet WHERE ergebnis = ?", (e["id"],)).fetchone() if e else None
        if alt:
            aus[k["schluessel"]]["veraltet"] = dict(alt)
    return aus


def veraltet_setzen(db, ergebnis, feature, schritt):
    """S-529 (R-21): Dieses Ergebnis ist veraltet durch das Korrektur-Feature, `schritt` (AS-n oder leer) misst neu. Ein Ergebnis schreibt das nicht: Der Status
    bleibt, bis eine neue Zeile ihn ablöst. Ein späteres Korrektur-Feature ersetzt die Angabe."""
    db.execute("INSERT OR REPLACE INTO ergebnisse_veraltet (ergebnis, feature, schritt, ts) VALUES (?, ?, ?, ?)", (ergebnis, feature, schritt, kern.jetzt_iso()))


def ursache_aus_codes(m, codes):
    """E7-b1: Ursache einer automatischen Rückgabe aus ihren Codes nach der Tabelle `platforms.rueckgabe_ursachen` (model/platforms.yaml). Treffen mehrere
    Werte zu, gilt der erste in URSACHE_VORRANG. Steht kein Code in der Tabelle, `ohne`: Die Plattform rät nicht, und die Rückgabe scheitert daran nie.
    Dass kein Code fehlt, prüft tests/test_rueckgabe_ursache.py."""
    tabelle = {z.get("code"): z.get("ursache") for z in (m.get("platforms", {}).get("rueckgabe_ursachen") or []) if isinstance(z, dict)}
    gefunden = {tabelle.get(c) for c in codes}
    return next((u for u in URSACHE_VORRANG if u in gefunden), URSACHE_OHNE)


def rueckgabe_schreiben(db, eintrag, runde, art, von, kriterium="", automatisch=False, grund="", ursache=URSACHE_OHNE):
    """Hängt eine Rückgabe an, in der offenen Transaktion. `runde` ist die neue Runde nach der Rückgabe. Leere Art gilt als `sonstiges`.
    E7-b1: `ursache` aus URSACHEN oder `ohne`. Verweigert `rueckgabe_art_unbekannt`, `ursache_unbekannt`. Liefert die Kennung."""
    art = art or "sonstiges"
    if art not in RUECKGABE_ARTEN and not (automatisch and art in PLATTFORM_ARTEN):
        raise kern.Verweigert("rueckgabe_art_unbekannt", erlaubt=list(RUECKGABE_ARTEN))
    if ursache not in (*URSACHEN, URSACHE_OHNE):
        raise kern.Verweigert("ursache_unbekannt", erlaubt=list(URSACHEN))
    _kurz("kriterium", kriterium)
    kennung = kern.neue_id(db, "RK")
    db.execute("INSERT INTO rueckgaben (id, eintrag, runde, art, kriterium, automatisch, grund, von, ts, ursache) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (kennung, eintrag, runde, art, kriterium, 1 if automatisch else 0, (grund or "")[:TEXT_MAX], von, kern.jetzt_iso(), ursache))
    return kennung
