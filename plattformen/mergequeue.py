"""S-704: Merge-Queue der Plattform. Stories mit fertigem Bericht reihen sich je Produkt ein (FIFO nach dem Zeitpunkt des fertigen Berichts). Nur die Plattform
arbeitet den Hauptzweig ein, misst und spult vor, eine Story nach der anderen je Produkt.

Daten: `merge_warteschlange` (Platz je Story und Runde) und `merge_reservierungen` (je Produkt höchstens eine, mit Frist). Eine Story reserviert in einer
Transaktion die Hauptzweige aller Produkte ihres berichteten Stands, alle oder keinen. Wer wartet, hält seinen Platz auch gegen spätere Stories auf denselben
Produkten; die gemeinsame Reihenfolge über alle Produkte schließt eine Verklemmung aus. Eine Reservierung endet mit Abnahme oder Rückgabe (die Story ist nicht
mehr berichtet in dieser Runde), mit roter Schlussmessung oder mit Ablauf der Frist; nach Fristablauf reiht sich die Story hinten ein.
S-1397 (ADR 161), Ausnahme: Nach einer automatischen Rückgabe der Art hauptzweig behält die Story ihre Reservierung höchstens
`merge_queue.reservierung_kurz_s` (Tabelle `merge_kurz`, `kurz_halten`, `_kurz`), höchstens einmal hintereinander.
S-1723 (OPL-515): Reserviert ist nur, wer zusammenführen kann (`_weichen`). Wartet eine fertige Story mit aktuellem oder konfliktfreiem Stand, belegt weder
eine nicht einarbeitbare fertige Story noch eine nicht gezogene zurückgegebene den Hauptzweig; die erste geht zum Einarbeiten zurück und behält ihren Platz.

S-705, Release-Vorrang: Das Kennzeichen steht nur in `release_kennzeichen` (Story oder ihr Feature, `release_kennzeichnen`), nie in einem Text. Die
Release-Reservierung beginnt mit dem fertigen Bericht oder vorher mit einem Pflicht-Messlauf (angefordert, laufend oder grün, gleich welche Auswahl) am
aktuellen Kopf, wenn der Kopf jedes Produkts dessen Hauptzweig enthält. Beginn und Frist stehen je Story in `merge_release` und werden nie erneuert, auch nicht
in einer neuen Runde. Release-Stories stehen vor allen anderen, untereinander FIFO nach dem Beginn; eine bestehende Reservierung wird nicht verdrängt. `runde` ist
die Runde des letzten Auslösers. Nach Rückgabe (neue Runde), rotem Messlauf oder verlorenem Claim (`aktiv` = 0) braucht es wieder einen Auslöser. `verfallen` = 1
nach Fristablauf: Die Story zählt ab dann in jeder Runde wie jede andere. Einzige Ausnahme von der festen Frist: Unter Merge-Stopp (S-473) und an einer späten
Kante (S-505) steht sie still.
S-599 (D-18, F-4): Unter STOP und bei gesperrten Zielmitteln ruht jede Frist der Merge-Queue, die der Reservierung wie die des Release-Vorrangs. Gespeichert
bleibt `bis` ohne diese Ruhe, sie kommt beim Vergleich dazu (`_ruhe`).

Die Frist steht in `model/platforms.yaml` unter `merge_queue.reservierung_frist_s` (setzt der Architekt). Fehlt sie, reserviert die Plattform nichts.

OPL-202 (Fall S-863, AS-481): Wer auf einen Menschen wartet, reserviert nicht. Wartet heißt: Es gibt einen offenen Außenschritt (`anfrage`, `in_arbeit`)
mit `bezug` = Story, dessen Ausführender ein Mensch ist, so wie `menschwarten` ihn bestimmt (`an` Gruender, Sparring oder Architekt, MENSCH; ohne go-Schritt,
der seine Story nicht sperrt, `aussen.wartend`; ohne Schritt in der Nacharbeit, `aussen.ruht`; ohne verworfenen Bezug). Gelesen wird nur die Quelle der
Außenschritte (`menschwarten._aussenschritte`, `_menschen_warten`), nie die ganze Warteschlange; scheitert sie, wartet niemand, und `fortschreiben` schreibt
REFUSED `mergequeue.menschwarten_fehler` (N3). Wie bei S-505 hält die Story dann
keinen Platz vor, sonst warteten die anderen doch; ihre Zeile in `merge_warteschlange` (`seit`) bleibt, nach dem Außenschritt steht sie wieder vorne (FIFO).
Eine bestehende Reservierung endet im nächsten `fortschreiben` mit dem Grund GRUND_MENSCH (nicht `frist`, kein Hintenanstellen), Nachweis
`mergequeue.ende` mit Story, Runde, Produkten und Außenschritt-IDs. Ein Schritt, den ein Agent ausführt, hält nicht an. Das gilt auch für Release-Stories
(S-705); deren Beginn, Frist und Reihenfolge in `merge_release` bleiben unverändert (`_release` ist nicht geändert, die Frist läuft weiter).
Ausnahme, der Merge der Story läuft (`_merge_laeuft`): Die Plattform hat den Hauptzweig in dieser Runde eingearbeitet, der berichtete Stand eines Produkts ist
dieser Merge-Commit, ein Pflicht-Messlauf daran ist angefordert oder läuft (Schlussmessung), und jeder wartende Außenschritt ist nach dieser Einarbeitung
angelegt (`aussenschritte.erstellt` > `einarbeitungen.zeit`, Nachbesserung N1). Dann bleibt die Reservierung, und die Story reserviert wie bisher. Der Fall
kommt vor: `integration.einarbeiten` schreibt die Zeile in `einarbeitungen`, fordert die Schlussmessung an (`messlauf.nach_einarbeiten`) und reserviert in
derselben Transaktion; ein Außenschritt an einen Menschen kann danach jederzeit angelegt werden, während die Messung noch läuft. Gäbe die Plattform den
Hauptzweig dann frei, spulte eine andere Story ihn vor, und der gemessene Merge-Commit wäre veraltet (`hauptzweig_weiter`, neu einarbeiten und messen). Ist
die Schlussmessung grün oder rot, gilt die Regel oben wieder. Wartete die Story schon vor dem Einarbeiten, gilt die Ausnahme nie: Dann arbeitet die Plattform
sie gar nicht ein (`integration.einarbeiten` gibt `wartet_auf_mensch` zurück, ohne Merge und ohne Weigerung; der Takt plant für sie ohnehin nichts,
`takt.faellige_arbeit` überspringt jede Story in `aussen.wartend` mit Grund `aussenschritt`)."""
import json
import subprocess
from datetime import timedelta

import fristuhr
import kern

STUFEN = ("in_arbeit", "geprueft_team", "geprueft_aussen")
VOR_BERICHT = ("gezogen", "in_arbeit")
SPERRT_EINARBEITEN = ("angefordert", "laeuft", "rot")
LOEST_AUS = ("angefordert", "laeuft", "gruen")
GRUND_MENSCH = "wartet_auf_mensch"  # OPL-202: Grund in `mergequeue.ende`, nur Text
MENSCH = (*kern.MENSCHEN, "architekt")  # OPL-202: `an` in `menschwarten.liste` für die Menschen (Gruender, Sparring, Architekt über `menschwarten.schluessel`)
MESSUNG_LAEUFT = ("angefordert", "laeuft")  # OPL-202: Schlussmessung am Merge-Commit noch offen
KURZ_MAX_S = 3600  # S-1397 (ADR 161): länger hält nach einer Rückgabe nichts, auch nicht bei höherem Wert im Modell


def _menschen_warten(db):
    """OPL-202 (N3): ({Story: [AS-n]}, Fehler). Nur die Quelle der Außenschritte (`menschwarten._aussenschritte`, dieselben Filter wie in
    `menschwarten.liste`: offen, ohne verworfenen Bezug, ohne ruhende, ohne go-Schritt unter offener Go-Prüfung, Messung der Plattform erst ab messbar),
    davon nur die an einen Menschen (`an` in MENSCH) und ohne go-Schritte (`aussen.wartend`: ein go-Schritt sperrt seine Story nicht). Freigaben,
    Termine, wartet_mensch und Eskalationen fragt sie nicht: Ein Fehler dort lässt plan, sperre, verlangen und abnehmen nicht scheitern. Scheitert die
    Quelle selbst, wartet niemand (({}, Name des Fehlers)); den Nachweis schreibt `fortschreiben` (`mergequeue.menschwarten_fehler`). Liest nur."""
    import menschwarten  # spät: menschwarten liest aussen, und aussen kennt über backlog und planung diese Datei
    try:
        ohne_go = {z["id"] for z in db.execute("SELECT id FROM aussenschritte WHERE status IN ('anfrage', 'in_arbeit') AND art != 'go'")}
        if not ohne_go:
            return {}, ""
        je = {}
        for e in menschwarten._aussenschritte(db, kern.jetzt()):
            if e["kennung"] in ohne_go and e["an"] in MENSCH and e["bezug"]:
                je.setdefault(e["bezug"], []).append(e["kennung"])
    except Exception as fehler:  # lieber „wartet nicht“ als eine Merge-Queue, die an einer Anzeige scheitert
        return {}, type(fehler).__name__
    return {story: sorted(ids, key=lambda k: (len(k), k)) for story, ids in je.items()}, ""


def menschen_warten(db):
    """OPL-202: {Story: [AS-n]} der offenen Außenschritte, deren Ausführender ein Mensch ist (`_menschen_warten`). Liest nur, scheitert nie."""
    return _menschen_warten(db)[0]


def _merge_laeuft(db, m, eintrag, staende, wartende):
    """OPL-202 (k4, Nachbesserung N1): Läuft der Merge der Story, und kam das Warten erst danach? Ein berichteter Stand {produkt: commit} ist ein
    Merge-Commit der Plattform aus dieser Runde (`einarbeitungen.nach_commit`), ein Pflicht-Messlauf an diesen Commits ist angefordert oder läuft, und jeder
    wartende Außenschritt `wartende` [AS-n] ist nach dieser Einarbeitung angelegt (`aussenschritte.erstellt` > `einarbeitungen.zeit`, die jüngste Zeile
    dieser Commits). Wartete die Story schon vorher, gilt die Ausnahme nicht. Ein unlesbarer Zeitpunkt beweist nichts: dann False. Liest nur."""
    koepfe, zeiten = {}, []
    for p, c in staende.items():
        zeile = db.execute("SELECT MAX(zeit) AS zeit FROM einarbeitungen WHERE story = ? AND runde = ? AND produkt = ? AND nach_commit = ?",
                           (eintrag["id"], eintrag["runde"], p, c)).fetchone()
        if zeile["zeit"]:
            koepfe[p] = c
            zeiten.append(zeile["zeit"])
    if not koepfe or not pflicht_zustaende(db, m, eintrag, koepfe) & set(MESSUNG_LAEUFT):
        return False
    try:
        eingearbeitet = max(kern.zeit_lesen(z) for z in zeiten)
        for kennung in wartende:
            zeile = db.execute("SELECT erstellt FROM aussenschritte WHERE id = ?", (kennung,)).fetchone()
            if zeile is None or kern.zeit_lesen(zeile["erstellt"]) <= eingearbeitet:
                return False
    except kern.Verweigert:
        return False
    return True


def frist_s(m):
    wert = ((m.get("platforms") or {}).get("merge_queue") or {}).get("reservierung_frist_s")
    return wert if type(wert) is int and wert > 0 else None


def _ruhe(db, seit, jetzt, story):
    """S-599: wie lange die Frist der Story seit `seit` geruht hat; ein unlesbarer Zeitpunkt hat keine Ruhe."""
    try:
        return fristuhr.ruhe(db, seit, jetzt, story)
    except kern.Verweigert:
        return timedelta()


def kurz_frist_s(m):
    """S-1397: `merge_queue.reservierung_kurz_s`, nie mehr als KURZ_MAX_S. Fehlt der Wert, hält die Plattform nach einer Rückgabe nichts."""
    wert = ((m.get("platforms") or {}).get("merge_queue") or {}).get("reservierung_kurz_s")
    return min(wert, KURZ_MAX_S) if type(wert) is int and wert > 0 else None


def _kurz(db, jetzt):
    """S-1397 (ADR 161): [(eintrag, produkte, bis)] der geltenden kurzen Reservierungen. Sie gilt nur, solange die Zeilen der neuen Runde in
    `merge_reservierungen` stehen: Was sie einmal gelöst hat (Frist, andere Rückgabe, Außenschritt an einen Menschen, Zurückstellung), lässt sie nicht
    wieder aufleben. Mit dem fertigen Bericht wird sie zur gewöhnlichen (`einreihen`). Ein roter Messlauf der Runde oder ein offenes `defer` beendet sie.
    Liest nur."""
    zeilen = db.execute("SELECT e.* FROM merge_kurz k JOIN eintraege e ON e.id = k.story AND e.runde = k.runde "
                        "WHERE e.bericht_fertig = 0 AND e.status IN ('zurueck', 'gezogen', 'in_arbeit') ORDER BY k.ts, k.rowid").fetchall()
    if not zeilen:
        return []
    import rahmen  # spät, wie unten
    zurueckgestellt = rahmen.zurueckgestellt(db)
    gilt = []
    for zeile in zeilen:
        eintrag = dict(zeile)
        res = db.execute("SELECT produkt, bis, ts FROM merge_reservierungen WHERE story = ? AND runde = ? ORDER BY produkt",
                         (eintrag["id"], eintrag["runde"])).fetchall()
        if not res or eintrag["id"] in zurueckgestellt:
            continue
        if kern.zeit_lesen(res[0]["bis"]) + _ruhe(db, res[0]["ts"], jetzt, eintrag["id"]) <= jetzt:
            continue
        if db.execute("SELECT 1 FROM messlaeufe WHERE story = ? AND runde = ? AND zustand = 'rot' AND vergleich = ''",
                      (eintrag["id"], eintrag["runde"])).fetchone():
            continue
        gilt.append((eintrag, [r["produkt"] for r in res], res[0]["bis"]))
    return gilt


def kurz_halten(db, m, story, runde_alt):
    """S-1397 (ADR 161): In der Transaktion einer automatischen Rückgabe der Art hauptzweig, nach ihrer Zeile in `rueckgaben`. Hielt die Story in der Runde
    `runde_alt` eine Reservierung, behält sie diese höchstens `reservierung_kurz_s` in der neuen Runde. Höchstens einmal hintereinander: Folgt seit der
    letzten kurzen Reservierung nur auf automatische Rückgaben der Art hauptzweig wieder eine, gilt die Reihenfolge wie ohne sie."""
    sekunden = kurz_frist_s(m)
    if sekunden is None or frist_s(m) is None:
        return
    jetzt = kern.jetzt()
    res = db.execute("SELECT produkt, bis, ts FROM merge_reservierungen WHERE story = ? AND runde = ? ORDER BY produkt", (story, runde_alt)).fetchall()
    if not res or kern.zeit_lesen(res[0]["bis"]) + _ruhe(db, res[0]["ts"], jetzt, story) <= jetzt:
        return
    letzte = db.execute("SELECT id FROM rueckgaben WHERE eintrag = ? ORDER BY rowid DESC LIMIT 1", (story,)).fetchone()
    vorige = db.execute("SELECT r.rowid AS nr FROM merge_kurz k JOIN rueckgaben r ON r.id = k.rueckgabe WHERE k.story = ?", (story,)).fetchone()
    if vorige and not db.execute("SELECT 1 FROM rueckgaben WHERE eintrag = ? AND rowid > ? AND (automatisch = 0 OR art != 'hauptzweig')",
                                 (story, vorige["nr"])).fetchone():
        return
    bis = (jetzt + timedelta(seconds=sekunden)).isoformat(timespec="seconds")
    db.execute("UPDATE merge_reservierungen SET runde = ?, bis = ?, ts = ? WHERE story = ? AND runde = ?",
               (runde_alt + 1, bis, kern.jetzt_iso(), story, runde_alt))
    db.execute("INSERT OR REPLACE INTO merge_kurz (story, runde, rueckgabe, ts) VALUES (?, ?, ?, ?)", (story, runde_alt + 1, letzte["id"], kern.jetzt_iso()))
    kern.nachweis("mergequeue.kurz", {"story": story, "runde": runde_alt + 1, "produkte": [r["produkt"] for r in res], "bis": bis}, akteur="takt", db=db)


def haelt_hauptzweig(db, story, runde, produkt):
    """S-1714 (D-8044): Die Story hält in dieser Runde den Hauptzweig des Produkts, und die Reservierung gilt noch (Frist samt Ruhe, wie in `plan`). Liest nur."""
    res = db.execute("SELECT bis, ts FROM merge_reservierungen WHERE produkt = ? AND story = ? AND runde = ?", (produkt, story, runde)).fetchone()
    if res is None:
        return False
    jetzt = kern.jetzt()
    return kern.zeit_lesen(res["bis"]) + _ruhe(db, res["ts"], jetzt, story) > jetzt


def _platz_bleibt(db, story, runde):
    """S-1723: Die Story kam in der Runde davor durch eine automatische Rückgabe der Art hauptzweig aus der Queue; dann behält sie ihren Platz."""
    alt = db.execute("SELECT runde FROM merge_warteschlange WHERE story = ?", (story,)).fetchone()
    letzte = db.execute("SELECT art, automatisch FROM rueckgaben WHERE eintrag = ? ORDER BY rowid DESC LIMIT 1", (story,)).fetchone()
    return bool(alt and letzte and alt["runde"] == runde - 1 and letzte["automatisch"] and letzte["art"] == "hauptzweig")


def einreihen(db, story, runde):
    """Neuer Platz am Ende. Löschen und Einfügen, damit auch bei gleicher Sekunde die Zeilennummer die Reihenfolge hält. S-1397: Hält die Story mit dem
    fertigen Bericht noch ihre kurze Reservierung, wird daraus die gewöhnliche mit voller Frist. S-1723: Nach einer automatischen Rückgabe wegen des
    Hauptzweigs bleibt der alte Platz (`seit` und Zeilennummer), sonst käme sie hinter die später Gekommenen."""
    frist = frist_s(kern.modell())
    res = db.execute("SELECT r.bis, r.ts FROM merge_reservierungen r JOIN merge_kurz k ON k.story = r.story AND k.runde = r.runde "
                     "WHERE r.story = ? AND r.runde = ?", (story, runde)).fetchone()
    jetzt = kern.jetzt()
    if frist and res and kern.zeit_lesen(res["bis"]) + _ruhe(db, res["ts"], jetzt, story) > jetzt:
        db.execute("UPDATE merge_reservierungen SET bis = ?, ts = ? WHERE story = ? AND runde = ?",
                   ((jetzt + timedelta(seconds=frist)).isoformat(timespec="seconds"), kern.jetzt_iso(), story, runde))
    if _platz_bleibt(db, story, runde):
        db.execute("UPDATE merge_warteschlange SET runde = ? WHERE story = ?", (runde, story))
        return
    db.execute("DELETE FROM merge_warteschlange WHERE story = ?", (story,))
    db.execute("INSERT INTO merge_warteschlange (story, runde, seit) VALUES (?, ?, ?)", (story, runde, kern.jetzt_iso()))


def ist_release(db, eintrag):
    """S-705: Die Story oder ihr Feature ist in den Daten gekennzeichnet."""
    return db.execute("SELECT 1 FROM release_kennzeichen WHERE eintrag IN (?, ?)", (eintrag["id"], eintrag["parent"] or "")).fetchone() is not None


def _je_pflichtlauf(db, m, eintrag, koepfe, ganze_suite):
    """Zustände der Pflicht-Messläufe (`messlauf._messpruefungen`) der Story an den Commits `koepfe` {produkt: commit}: je Produkt, Prüfung und Auswahl der
    jüngste, der nicht abgelöst ist. `ganze_suite`: nur Läufe ohne Auswahl."""
    import messlauf  # spät: messlauf, integration und diese Datei kennen sich gegenseitig
    try:
        je_produkt = messlauf._messpruefungen(eintrag, "", m)
    except kern.Verweigert as fehler:
        if fehler.grund != "ohne_messpruefungen":
            raise
        return set()
    zustaende = set()
    for produkt, pruefungen in je_produkt.items():
        for pruefung in pruefungen:
            gesehen = set()
            for zeile in db.execute("SELECT zustand, auswahl FROM messlaeufe WHERE story = ? AND produkt = ? AND commit_hash = ? AND pruefung = ? "
                                    "AND vergleich = '' AND grund != 'abgeloest' ORDER BY rowid DESC", (eintrag["id"], produkt, koepfe.get(produkt, ""), pruefung)).fetchall():
                if zeile["auswahl"] not in gesehen and not (ganze_suite and zeile["auswahl"]):
                    gesehen.add(zeile["auswahl"])
                    zustaende.add(zeile["zustand"])
    return zustaende


def pflicht_zustaende(db, m, eintrag, koepfe):
    """Wie `_je_pflichtlauf`, nur die ganze Suite."""
    return _je_pflichtlauf(db, m, eintrag, koepfe, True)


def sperrt_einarbeiten(db, m, eintrag, baeume):
    """Ein Pflicht-Messlauf am aktuellen Commit ist angefordert, läuft oder ist rot: Der Takt arbeitet nicht ein und gibt nicht wegen des Hauptzweigs zurück.
    S-473: Rot allein sperrt nicht, wenn der eingearbeitete Hauptzweig selbst rot war (`etappenlauf.rot_vom_hauptzweig`)."""
    import etappenlauf  # spät, wie oben
    koepfe = {b["produkt"]: b["commit"] for b in baeume if b.get("commit")}
    sperrt = pflicht_zustaende(db, m, eintrag, koepfe) & set(SPERRT_EINARBEITEN)
    return bool(sperrt) and not (sperrt == {"rot"} and etappenlauf.rot_vom_hauptzweig(db, eintrag))


def _berichtet(db, story, runde):
    return {z["produkt"]: z["commit_hash"] for z in db.execute("SELECT produkt, commit_hash FROM berichtsstaende WHERE story = ? AND runde = ?", (story, runde))}


def _claim_gilt(eintrag, jetzt):
    return bool(eintrag["claim_agent"] and eintrag["claim_ablauf"]) and kern.zeit_lesen(eintrag["claim_ablauf"]) > jetzt


def _arbeitsbaeume(story):
    """({produkt: commit}, jeder Kopf enthält seinen Hauptzweig) der Arbeitsbäume. Liest git; was git nicht sicher sagt, ist ({}, False)."""
    import integration  # spät, wie oben
    import prueflauf
    try:
        baeume = prueflauf.koepfe(story)
        koepfe = {b["produkt"]: b["commit"] for b in baeume if b.get("commit")}
        enthalten = bool(koepfe) and not integration.ungueltig(baeume) and not integration.ohne_hauptzweig(baeume) and not integration.veraltet(baeume)
    except kern.Verweigert:
        return {}, False
    return koepfe, enthalten


def _release(db, m, jetzt, halt=()):
    """S-705: je offener Release-Story ihre Lage. Liefert (kandidaten, rot, verfallen, aus, pausen):
    kandidaten [(eintrag, produkte, neu)] mit laufender oder jetzt beginnender Release-Reservierung in FIFO-Reihenfolge nach dem Beginn,
    rot {(story, runde)} mit rotem Pflicht-Messlauf am Kopf, verfallen {(story, runde)} mit gerade abgelaufener Frist,
    aus {(story, runde)}: aktive Zeilen, die ihren Auslöser verlieren (rot oder Claim).
    S-473: Unter Merge-Stopp (`halt`, Läufe aus `etappenlauf.stopps`) beginnt keine Release-Reservierung, und die Frist einer begonnenen steht still
    (`pausen`, `merge_release_pausen`); gehaltene Zeit zählt nicht, der Beginn und damit die Reihenfolge bleiben. S-505: Ebenso, solange eine späte Kante
    die Story anhält (`planung.kante_haelt`)."""
    import planung  # spät, wie unten
    import etappenlauf  # spät: etappenlauf kennt über messlauf diese Datei
    zeilen = db.execute("SELECT e.* FROM eintraege e WHERE e.ebene = 'story' AND e.status IN ('gezogen', 'in_arbeit', 'geprueft_team', 'geprueft_aussen') "
                        "AND EXISTS (SELECT 1 FROM release_kennzeichen k WHERE k.eintrag IN (e.id, e.parent)) ORDER BY e.rowid").fetchall()
    kandidaten, rot, verfallen, aus, pausen = [], set(), set(), set(), []
    for zeile in zeilen:
        eintrag = dict(zeile)
        schluessel = (eintrag["id"], eintrag["runde"])
        merk = db.execute("SELECT rowid AS nr, * FROM merge_release WHERE story = ?", (eintrag["id"],)).fetchone()  # Beginn und Frist je Story
        if merk is not None and merk["verfallen"]:
            continue
        kante = planung.kante_haelt(db, eintrag) is not None
        gehalten = merk is not None and (kante or bool(halt and etappenlauf.gestoppt(db, eintrag, json.loads(merk["produkte"]), halt)))
        pause = db.execute("SELECT seit FROM merge_release_pausen WHERE story = ?", (eintrag["id"],)).fetchone() if merk is not None else None
        stand = frist = None
        if merk is not None:  # S-599: Die Zeit unter STOP zählt einmal, darum nicht noch einmal in der Pause des Merge-Stopps
            stand = kern.zeit_lesen(merk["bis"])
            if pause:
                stand += jetzt - kern.zeit_lesen(pause["seit"]) - _ruhe(db, pause["seit"], jetzt, eintrag["id"])
            frist = stand + _ruhe(db, merk["beginn"], jetzt, eintrag["id"])
        if gehalten and not pause and frist > jetzt or pause and not gehalten:
            pausen.append((eintrag["id"], gehalten, stand.isoformat(timespec="seconds")))
        if merk is not None and frist <= jetzt and not pause:
            verfallen.add(schluessel)
            continue
        aktiv = merk is not None and merk["runde"] == eintrag["runde"] and bool(merk["aktiv"])
        fertig = bool(eintrag["bericht_fertig"])
        if fertig:
            koepfe, enthalten = _berichtet(db, eintrag["id"], eintrag["runde"]), True
        elif eintrag["status"] in VOR_BERICHT and _claim_gilt(eintrag, jetzt):
            koepfe, enthalten = _arbeitsbaeume(eintrag["id"])
        else:
            if aktiv:
                aus.add(schluessel)
            continue
        zustaende = _je_pflichtlauf(db, m, eintrag, koepfe, False)
        if "rot" in zustaende:
            rot.add(schluessel)
            if aktiv:
                aus.add(schluessel)
            continue
        if not aktiv and not (koepfe if fertig else enthalten and zustaende & set(LOEST_AUS)):
            continue
        produkte = sorted(koepfe) or json.loads(merk["produkte"])
        if not aktiv and (kante or halt and etappenlauf.gestoppt(db, eintrag, produkte, halt)):
            continue
        reihe = (merk["beginn"], 0, merk["nr"]) if merk is not None else (jetzt.isoformat(timespec="seconds"), 1, len(kandidaten))
        bis = frist.isoformat(timespec="seconds") if merk is not None else (jetzt + timedelta(seconds=frist_s(m))).isoformat(timespec="seconds")
        kandidaten.append((reihe, eintrag, produkte, {"neu": not aktiv, "beginn": reihe[0], "bis": bis}))
    return [k[1:] for k in sorted(kandidaten, key=lambda k: k[0])], rot, verfallen, aus, pausen


def _kann(db, eintrag, staende):
    """S-1723: Kann die Plattform den berichteten Stand `staende` mit den Hauptzweigen zusammenführen? True: jeder Kopf enthält ihn oder ist ohne Urteil
    einarbeitbar (`integration.einarbeitbar`, Deckel). False: nachweislich nicht. None: nicht sicher zu sagen (anderer Stand als berichtet, git-Fehler);
    dann gilt die Reihenfolge wie ohne diese Prüfung. Ändert keinen Ref und keinen Arbeitsbaum."""
    import integration  # spät, wie oben
    import prueflauf
    try:
        baeume = prueflauf.koepfe(eintrag["id"])
        if integration.ungueltig(baeume) or {b["produkt"]: b["commit"] for b in baeume if b.get("commit")} != staende:
            return None
        alt = {a["produkt"] for a in integration.veraltet(baeume)}
        if not alt:
            return True
        if integration.einarbeitungen_zahl(db, eintrag) >= integration.EINARBEITEN_MAX:
            return False
        gruende = {p["grund"] for p in [integration.einarbeitbar(b) for b in baeume if b["produkt"] in alt] if not p["ok"]}
    except (kern.Verweigert, OSError, subprocess.TimeoutExpired):
        return None
    if "git_fehler" in gruende:
        return None
    return not gruende


def _ueber_buendel(db, eintrag, m):
    """`backlog.buendel_weg` für die Warteschlange. Was git nicht sicher sagt, bleibt in der Reihe."""
    import backlog  # spät: backlog kennt diese Datei
    import prueflauf
    if not backlog.schalter_an(backlog.BUENDEL_SCHALTER):
        return False
    try:
        return backlog.buendel_weg(db, eintrag, prueflauf.koepfe(eintrag["id"]), m) is not None
    except (kern.Verweigert, OSError, subprocess.TimeoutExpired):
        return False


def _weichen(db, schlange, jetzt, release, zieht):
    """S-1723 (OPL-515): Wer mit dem Hauptzweig nicht zusammenführen kann, belegt ihn nicht, solange eine fertige, zusammenführbare Story auf denselben
    Produkten wartet. Zwei Fälle: eine fertige Story mit `_kann` False, und eine kurze Reservierung, deren Story niemand gezogen hat (`zieht`: die Story, die
    gerade gezogen wird). Release-Stories mit laufender Release-Reservierung (`release`) weichen nicht; Git läuft nur, wenn auf den
    Produkten eine zweite fertige Story steht. Liefert (schlange, {(story, runde): grund} der Gewichenen, [(story, runde)], die zum Einarbeiten zurückgehen:
    jede, die nicht zusammenführen kann, wo immer sie in der Reihe stand)."""
    kann = {}

    def geht(i):
        if i not in kann:
            eintrag = schlange[i][0]
            kann[i] = _kann(db, eintrag, _berichtet(db, eintrag["id"], eintrag["runde"]))
        return kann[i]

    def andere(i):
        produkte = set(schlange[i][1])
        return [j for j, (e, p, rot, _) in enumerate(schlange) if j != i and e["bericht_fertig"] and not rot and produkte & set(p)]

    weg, gruende, zurueck = set(), {}, []
    for i, (eintrag, _, rot, _) in enumerate(schlange):
        schluessel = (eintrag["id"], eintrag["runde"])
        if schluessel in release or rot:
            continue
        if not eintrag["bericht_fertig"]:
            gezogen = eintrag["id"] == zieht or (eintrag["status"] in VOR_BERICHT and _claim_gilt(eintrag, jetzt))
            if not gezogen and any(geht(j) for j in andere(i)):
                weg.add(i)
                gruende[schluessel] = "nicht_gezogen"
        elif andere(i) and geht(i) is False:
            if any(geht(j) for j in andere(i)):
                weg.add(i)
                gruende[schluessel] = "nicht_zusammenfuehrbar"
                zurueck.append(schluessel)
    return [z for i, z in enumerate(schlange) if i not in weg], gruende, zurueck


def plan(db, m, zieht=""):
    """Liest nur. S-1723: `weichen` [(story, runde)], nur wenn nicht leer: Diese Stories gehen trotz fremder Reservierung zum Einarbeiten zurück (`_weichen`).
    Liefert {"enden": [(story, runde, grund)], "halter": {produkt: story}, "neu": [(story, runde, [produkt], bis)], "release": [(story, runde,
    [produkt], {neu, beginn, bis})], "release_aus": [(story, runde)], "verfallen": [(story, runde)], "pausen": [(story, hält,
    bis)]}: welche Reservierungen jetzt enden, wer danach je Produkt hält (samt der neuen), wer neu reserviert, welche Release-Reservierungen beginnen, ruhen oder
    verfallen und welche Release-Frist jetzt stillsteht oder weiterläuft. OPL-202 (N3): `menschwarten_fehler` nur, wenn die Quelle der Außenschritte
    scheiterte (`_menschen_warten`); dann wartet niemand auf einen Menschen."""
    frist = frist_s(m)
    leer = {"enden": [], "halter": {}, "neu": [], "release": [], "release_aus": [], "verfallen": [], "pausen": []}
    if frist is None:
        return leer
    jetzt = kern.jetzt()
    import etappenlauf  # spät: etappenlauf kennt über messlauf diese Datei
    halt = etappenlauf.stopps(db)
    release, release_rot, verfallen, aus, pausen = _release(db, m, jetzt, halt)
    vorne = {(e["id"], e["runde"]) for e, _, _ in release}
    schlange = []
    for zeile in db.execute("SELECT e.*, w.seit AS queue_seit FROM merge_warteschlange w JOIN eintraege e ON e.id = w.story AND e.runde = w.runde "
                            f"WHERE e.bericht_fertig = 1 AND e.status IN ({', '.join('?' * len(STUFEN))}) ORDER BY w.seit, w.rowid", STUFEN).fetchall():
        staende = _berichtet(db, zeile["id"], zeile["runde"])
        schluessel = (zeile["id"], zeile["runde"])
        if staende and schluessel not in vorne:
            rot = schluessel in release_rot or "rot" in pflicht_zustaende(db, m, dict(zeile), staende)
            schlange.append((dict(zeile), sorted(staende), rot, None))
    schlange = [(e, produkte, False, daten["bis"]) for e, produkte, daten in release] + schlange
    # S-1397 (ADR 161): kurze Reservierungen vor dem fertigen Bericht; die Filter darunter gelten für sie wie für alle
    schlange = [(e, produkte, False, bis) for e, produkte, bis in _kurz(db, jetzt)] + schlange
    import rahmen  # spät, wie in `_kurz`
    # S-1723 (k6): Wer zurückgestellt ist (offenes `defer`), den überspringt der Takt; er reserviert nicht, und vor ihm weicht niemand. Sein Platz bleibt.
    zurueckgestellt = rahmen.zurueckgestellt(db)
    schlange = [z for z in schlange if z[0]["id"] not in zurueckgestellt]
    # S-1728: Was nur noch über sein abgenommenes Bündel zu schließen ist, bewegt den Hauptzweig nicht mehr und reserviert ihn nicht
    schlange = [z for z in schlange if not _ueber_buendel(db, z[0], m)]
    if halt:  # S-473: Wen der Merge-Stopp hält, der reserviert nicht, sonst wartete die Nacharbeit auf ihn
        schlange = [z for z in schlange if not etappenlauf.gestoppt(db, z[0], z[1], halt)]
    import planung  # spät, wie oben
    # S-505 (G-3): Wen eine späte Kante hält, der reserviert nicht und hält keinen Platz vor, sonst wartete seine Vorgängerin auf ihn
    schlange = [z for z in schlange if not planung.kante_haelt(db, z[0])]
    # S-803 (Z-43): Wen ein angehaltenes Ziel hält, der reserviert nicht; eine bestehende Reservierung endet als `beendet`, sonst bremste das angehaltene Ziel die laufenden
    import buchung  # spät, wie oben
    import controlling
    schlange = [z for z in schlange if not controlling.ziel_angehalten(db, buchung.ziel_von(db, z[0]["id"]))]
    # OPL-202: Wer auf einen Menschen wartet, reserviert nicht und hält keinen Platz vor (wie S-505); sein `seit` bleibt. Außer sein Merge läuft und das
    # Warten kam erst danach (k4, N1).
    mensch, fehler = _menschen_warten(db)
    wartet = set()
    if mensch:
        bleibt = []
        for z in schlange:
            if z[0]["id"] in mensch and not _merge_laeuft(db, m, z[0], _berichtet(db, z[0]["id"], z[0]["runde"]), mensch[z[0]["id"]]):
                wartet.add((z[0]["id"], z[0]["runde"]))
            else:
                bleibt.append(z)
        schlange = bleibt
    reservierungen = db.execute("SELECT * FROM merge_reservierungen ORDER BY produkt").fetchall()
    schlange, gewichen, weichen = _weichen(db, schlange, jetzt, vorne, zieht)
    aktiv = {(e["id"], e["runde"]): (rot, produkte) for e, produkte, rot, _ in schlange}
    enden, halter, abgelaufen, gehalten = {}, {}, {s for s, _ in verfallen}, {}
    for res in reservierungen:
        gehalten.setdefault((res["story"], res["runde"]), set()).add(res["produkt"])
    for res in reservierungen:
        schluessel = (res["story"], res["runde"])
        if schluessel in wartet:
            enden[schluessel] = GRUND_MENSCH  # OPL-202 (k2): vor der Frist, die Story stellt sich nicht hinten an
        elif kern.zeit_lesen(res["bis"]) + _ruhe(db, res["ts"], jetzt, res["story"]) <= jetzt and schluessel[0] not in abgelaufen and (schluessel not in aktiv or not aktiv[schluessel][0]):
            enden[schluessel] = "frist"
            abgelaufen.add(res["story"])
        elif schluessel in release_rot or (schluessel in aktiv and aktiv[schluessel][0]):
            enden[schluessel] = "rote_schlussmessung"
        elif schluessel[0] in abgelaufen:
            enden[schluessel] = "frist"
        elif schluessel not in aktiv:
            enden[schluessel] = gewichen.get(schluessel, "beendet")
        elif set(aktiv[schluessel][1]) - gehalten[schluessel]:
            enden[schluessel] = "produkte_neu"  # S-705: ein weiteres Produkt vor dem Bericht; neu anstehen, alle oder keines
        else:
            halter[res["produkt"]] = res["story"]
    schlange.sort(key=lambda z: z[0]["id"] in abgelaufen)  # stabil: Abgelaufene hinten
    belegt, neu = set(halter), []
    for eintrag, produkte, rot, bis in schlange:
        if rot or eintrag["id"] in halter.values():
            continue
        if not belegt & set(produkte):
            neu.append((eintrag["id"], eintrag["runde"], produkte, bis or (jetzt + timedelta(seconds=frist)).isoformat(timespec="seconds")))
            halter.update({p: eintrag["id"] for p in produkte})
        belegt |= set(produkte)  # auch wer wartet, hält seinen Platz (FIFO)
    return {"enden": [(s, r, g) for (s, r), g in enden.items()], "halter": halter, "neu": neu,
            "release": [(e["id"], e["runde"], produkte, daten) for e, produkte, daten in release], "release_aus": sorted(aus), "verfallen": sorted(verfallen),
            "pausen": pausen, **({"weichen": weichen} if weichen else {}), **({"menschwarten_fehler": fehler} if fehler else {})}


def fortschreiben(db, m, zieht=""):
    """In einer Schreibtransaktion: beendete Reservierungen lösen, nach Fristablauf hinten einreihen, Release-Beginne festhalten, die nächsten reservieren
    (alle Produkte oder keines). OPL-202: Das Ende mit GRUND_MENSCH nennt `produkte` und `aussenschritte` und reiht nicht hinten ein. N3: Scheiterte die
    Quelle der Außenschritte, steht das hier als REFUSED `mergequeue.menschwarten_fehler` mit dem Namen des Fehlers in der Kette."""
    lage = plan(db, m, zieht)
    if lage.get("menschwarten_fehler"):
        kern.nachweis("mergequeue.menschwarten_fehler", {"fehler": lage["menschwarten_fehler"], "folge": "wartet_nicht"}, "REFUSED", akteur="takt", db=db)
    for story, runde in lage["release_aus"]:
        db.execute("UPDATE merge_release SET aktiv = 0 WHERE story = ?", (story,))
    for story, haelt, bis in lage["pausen"]:  # S-473: Die Release-Frist steht unter Merge-Stopp still
        if haelt:  # auch S-505: an einer späten Kante
            db.execute("INSERT INTO merge_release_pausen (story, seit) VALUES (?, ?)", (story, kern.jetzt_iso()))
        else:
            db.execute("UPDATE merge_release SET bis = ? WHERE story = ?", (bis, story))
            db.execute("DELETE FROM merge_release_pausen WHERE story = ?", (story,))
        kern.nachweis("mergequeue.release_pause", {"story": story, "haelt": haelt, "bis": bis}, akteur="takt", db=db)
    hinten = set()
    for story, runde in lage["verfallen"]:
        db.execute("UPDATE merge_release SET aktiv = 0, verfallen = 1 WHERE story = ?", (story,))
        kern.nachweis("mergequeue.release_verfallen", {"story": story, "runde": runde}, akteur="takt", db=db)
        hinten.add((story, runde))
    for story, runde, grund in lage["enden"]:
        daten = {"story": story, "runde": runde, "grund": grund}
        if grund == GRUND_MENSCH:  # OPL-202 (k2): welche Hauptzweige frei werden und auf welche Außenschritte die Story wartet
            daten["produkte"] = [z["produkt"] for z in db.execute("SELECT produkt FROM merge_reservierungen WHERE story = ? AND runde = ? ORDER BY produkt",
                                                                  (story, runde))]
            daten["aussenschritte"] = menschen_warten(db).get(story, [])
        db.execute("DELETE FROM merge_reservierungen WHERE story = ? AND runde = ?", (story, runde))
        if grund == "frist":
            hinten.add((story, runde))
        kern.nachweis("mergequeue.ende", daten, akteur="takt", db=db)
    for story, runde in sorted(hinten):
        if db.execute("SELECT 1 FROM merge_warteschlange WHERE story = ? AND runde = ?", (story, runde)).fetchone():
            einreihen(db, story, runde)
    for story, runde, produkte, daten in lage["release"]:
        if daten["neu"]:  # Beginn und Frist nur beim ersten Mal; danach lebt die Zeile mit der alten Frist wieder auf
            db.execute("INSERT INTO merge_release (story, runde, beginn, bis, produkte) VALUES (?, ?, ?, ?, ?) "
                       "ON CONFLICT (story) DO UPDATE SET aktiv = 1, runde = excluded.runde, produkte = excluded.produkte",
                       (story, runde, daten["beginn"], daten["bis"], json.dumps(produkte)))
            kern.nachweis("mergequeue.release_beginn", {"story": story, "runde": runde, "produkte": produkte, "beginn": daten["beginn"], "bis": daten["bis"]},
                          akteur="takt", db=db)
    for story, runde, produkte, bis in lage["neu"]:
        for produkt in produkte:
            db.execute("INSERT INTO merge_reservierungen (produkt, story, runde, bis, ts) VALUES (?, ?, ?, ?, ?)", (produkt, story, runde, bis, kern.jetzt_iso()))
        kern.nachweis("mergequeue.reserviert", {"story": story, "runde": runde, "produkte": produkte, "bis": bis}, akteur="takt", db=db)
    return lage


def _refs_der_wartenden(db, story):
    """S-1789: {Story: `integration.refstaende`} für `story` und jede Story, deren Köpfe `plan` lesen kann (Warteschlange, Reservierungen, Release). Liest nur
    die Datenbank und Dateien, ohne git."""
    import integration  # spät, wie oben
    zeilen = db.execute("SELECT w.story AS id FROM merge_warteschlange w JOIN eintraege e ON e.id = w.story AND e.runde = w.runde "
                        f"WHERE e.status IN ({', '.join('?' * len(STUFEN))}) "
                        "UNION SELECT story FROM merge_reservierungen UNION SELECT story FROM merge_kurz "
                        "UNION SELECT e.id FROM eintraege e WHERE e.ebene = 'story' AND e.status IN ('gezogen', 'in_arbeit', 'geprueft_team', 'geprueft_aussen') "
                        "AND EXISTS (SELECT 1 FROM release_kennzeichen k WHERE k.eintrag IN (e.id, e.parent))", STUFEN).fetchall()
    return {s: integration.refstaende(s) for s in {story, *(z["id"] for z in zeilen)}}


def fortschreiben_ohne_sperre(story, m):
    """S-1789 (D-8695): `fortschreiben` nach einem roten Messlauf der Story, ohne git und ohne Lesen des Modells in der Schreibtransaktion
    (`integration.ohne_git_buchen`). Haben sich Köpfe oder Hauptzweige während der Rechnung geändert, wird nicht gebucht, sondern neu gerechnet (höchstens
    `RUNDEN_VORRAT`-mal). False, wenn dabei nichts gebucht wurde; dann schreibt der nächste Durchgang des Takts die Queue fort."""
    import integration  # spät, wie oben
    with kern.modell_einmal(m):
        for _ in range(integration.RUNDEN_VORRAT):
            with kern.lesen() as db:
                vorher = _refs_der_wartenden(db, story)

            def buchen(db):
                if _refs_der_wartenden(db, story) != vorher:
                    raise kern.Verweigert("story_geaendert")
                fortschreiben(db, m)

            try:
                integration.ohne_git_buchen(story, buchen)
                return True
            except kern.Verweigert as fehler:
                if fehler.grund != "story_geaendert":
                    raise
    return False


def haelt_release_vor_bericht(db, m, eintrag):
    """S-705: Die Story hält vor dem fertigen Bericht eine Release-Reservierung. Liest nur."""
    if eintrag["bericht_fertig"] or eintrag["status"] not in VOR_BERICHT or not ist_release(db, eintrag):
        return False
    return eintrag["id"] in plan(db, m)["halter"].values()


def weicht(db, m, story):
    """S-1723: Die Story kann nicht zusammenführen und hat ihren Platz an der Reihe an eine wartende abgegeben; sie geht zum Einarbeiten zurück. Liest nur."""
    return any(s == story for s, _ in plan(db, m).get("weichen", []))


def sperre(db, m, story, produkte):
    """{produkt: Story}: Hauptzweige aus `produkte`, die eine andere Story reserviert hat. Liest nur. S-1723: Leer für eine Story, die weicht (`weicht`),
    damit der Takt sie zurückgibt; einarbeiten darf er sie dabei nicht (`integration.einarbeiten`)."""
    lage = plan(db, m)
    if any(s == story for s, _ in lage.get("weichen", [])):
        return {}
    halter = lage["halter"]
    return {p: halter[p] for p in sorted(produkte) if halter.get(p) not in (None, story)}


def verlangen(db, m, story, produkte):
    belegt = sperre(db, m, story, produkte)
    if belegt:
        raise kern.Verweigert("hauptzweig_reserviert", reserviert=belegt,
                              ersatz="Eine andere Story ist in der Merge-Queue an der Reihe. Warte; die Runde bleibt, der Takt weckt dich nach ihrem Ende.")
