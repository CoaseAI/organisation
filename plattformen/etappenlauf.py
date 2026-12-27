"""S-473 (Z-38 A-k24 Teil 5, T-99): der Etappenlauf. Sind alle Stories einer Etappe fertig, startet die Plattform die volle Suite am Hauptzweig jedes Produkts
mit Pflicht-Suiten (`vor_zustimmung`). Bis Grün steht die Abnahme unter Vorbehalt und die Etappe bleibt offen; die Release-Story der Etappe und die Stories
späterer Etappen beginnen erst bei Grün. Bei Rot stoppt sie das Zusammenführen, findet die verursachende Story per Bisektion und gibt sie zurück.

Daten: `etappenlaeufe` (je Planung, Etappe und Produkt gilt der jüngste; Zustand messen, bisektion, gruen, rot, ohne_ergebnis oder entfallen) und `etappenlauf_messungen`. Gemessen wird mit gewöhnlichen Messläufen, also in der
Sandbox und in derselben Warteschlange; den Stand schreibt nur `fortschreiben` im Takt, ein Schritt je Durchgang, git außerhalb der Transaktion.
Regelgruppe je Planung (`planungen.etappenlauf`, pflicht oder alt): Eine Planung von vor der Einführung läuft ohne Etappenlauf weiter.
Zurückgegeben wird eine abgenommene Story: `abgenommen` hat keinen Ausgang, darum eine Zeile in `rueckgaben` und ein Einwand, also die Nacharbeit am Feature
(S-443). Ohne Modell, ohne Agent.
Checked by: tests/test_etappenlauf.py, tests/test_etappenlauf_probefirma.py."""
import json

import kern
import messlauf
import planung as planungen
import prueflauf

ANFORDERER = "takt"  # `messlaeufe.angefordert_von`: Das Ergebnis liest die Plattform selbst, eine Nachricht je Lauf gibt es nicht
LAEUFT = ("messen", "bisektion")
FREI = ("gruen", "entfallen")  # hält nichts an; entfallen: Das Produkt hat keine Pflicht-Suiten mehr, der Lauf ist nicht grün
KOPF, PROBE = "kopf", "probe"
MAC = "mac_rest"  # S-793 k1: Art der Messung eines Kopplungspartners zu einem grünen Lauf im Container oder auf einem Messrechner; der Wert bleibt aus S-793,
# seit U13bd ist es jeder Partner aus `messlauf.kopplung()` (unter linux und wsl org-linux und org-linux-voll), nicht nur der Mac-Rest
# O170: Das Merkmal PARTNER_OHNE_ORT (U13bf) entfällt; die Partner haben unter linux und wsl ihren Ort in der Firma und werden angefordert.


def _pflicht(zeile):
    return zeile is not None and zeile["etappenlauf"] == "pflicht"


def letzter(db, planung, etappe, produkt):
    zeile = db.execute("SELECT * FROM etappenlaeufe WHERE planung = ? AND etappe = ? AND produkt = ? ORDER BY rowid DESC LIMIT 1",
                       (planung, str(etappe), produkt)).fetchone()
    return dict(zeile) if zeile else None


def _alle_letzten(db):
    """Je Planung, Etappe und Produkt der jüngste Lauf."""
    return kern.zeilen(db.execute("SELECT * FROM etappenlaeufe WHERE rowid IN (SELECT MAX(rowid) FROM etappenlaeufe GROUP BY planung, etappe, produkt) ORDER BY rowid"))


def _stories(db, planung_id):
    return [s for f in planungen._features(db, planung_id)
            for s in kern.zeilen(db.execute("SELECT * FROM eintraege WHERE parent = ? AND ebene = 'story' ORDER BY rowid", (f["id"],)))]


def faellig(db, m, planung_id, etappe):
    """{produkt: [abgenommene Stories]}, wenn die Etappe bis auf ihre Release-Story fertig ist und ein Produkt mit Pflicht-Suiten berührt, sonst {}. Ein
    Feature der Etappe ohne Story ist nicht fertig."""
    import mergequeue  # spät: mergequeue, planung und diese Datei kennen sich gegenseitig
    stories = [s for s in _stories(db, planung_id) if planungen.etappe_der_story(s) == etappe]
    if any(s["status"] not in planungen.ENDE and not mergequeue.ist_release(db, s) for s in stories):
        return {}
    mit_story = {z["parent"] for z in db.execute("SELECT DISTINCT parent FROM eintraege WHERE ebene = 'story'")}
    for f in planungen._features(db, planung_id):
        if planungen._etappe(f) == etappe and f["status"] not in planungen.ENDE and not planungen._haelt_nie(f) and f["id"] not in mit_story:
            return {}
    suiten, je = prueflauf.vor_zustimmung(m), {}
    for s in stories:
        if s["status"] == "abgenommen" and not mergequeue.ist_release(db, s):
            for z in db.execute("SELECT produkt FROM berichtsstaende WHERE story = ? AND runde = ? ORDER BY produkt", (s["id"], s["runde"])):
                if suiten.get(z["produkt"]):
                    je.setdefault(z["produkt"], []).append(s["id"])
    return je


def sperrt(db, planung_zeile, etappe, m=None):
    """Produkte, in denen der Etappenlauf dieser Etappe noch nicht grün ist, obwohl sie fertig ist, oder zuletzt rot war oder läuft. Liest nur."""
    if not _pflicht(planung_zeile):
        return []
    m, kennung = m or kern.modell(), planung_zeile["id"]
    offen = {z["produkt"] for z in _alle_letzten(db) if z["planung"] == kennung and z["etappe"] == str(etappe) and z["zustand"] not in FREI}
    for produkt, stories in faellig(db, m, kennung, etappe).items():
        lauf = letzter(db, kennung, etappe, produkt)
        if lauf is None or lauf["zustand"] != "gruen" or json.loads(lauf["stories"]) != stories:
            offen.add(produkt)
    return sorted(offen)


def hindert_ziehen(db, planung_zeile, story):
    """Die Release-Story einer Etappe und jede Story einer späteren Etappe warten auf den grünen Etappenlauf, außer der Nacharbeit (`_ist_nacharbeit`)."""
    if not _pflicht(planung_zeile):
        return False
    import mergequeue
    eigene, m = planungen.etappe_der_story(story), kern.modell()
    if not prueflauf.vor_zustimmung(m) and db.execute("SELECT 1 FROM etappenlaeufe LIMIT 1").fetchone() is None:
        return False
    etappen = sorted({planungen.etappe_der_story(s) for s in _stories(db, planung_zeile["id"])})
    gesperrt = any(sperrt(db, planung_zeile, e, m) for e in etappen if e >= 1 and (e < eigene or (e == eigene and mergequeue.ist_release(db, story))))
    return gesperrt and not _ist_nacharbeit(db, story)


def hindert_feature(db, feature):
    """Etappen mit Stories des Features, deren Etappenlauf aussteht, läuft oder rot ist. Ist die Etappe noch nicht fertig, hält das kein Feature auf: Ein
    anderes Feature derselben Etappe kann auf seine Abnahme warten (`planung.feature_abhaengig_offen`), und beide warteten aufeinander. Die Abnahme steht
    dann unter Vorbehalt (`vorbehalt`), und die Nacharbeit läuft unter einem anderen Feature (`_ausgenommen`)."""
    zeile = planungen.planung_von(db, feature["id"])
    if not _pflicht(zeile):
        return []
    etappen = {planungen.etappe_der_story(dict(s)) for s in db.execute("SELECT * FROM eintraege WHERE parent = ? AND ebene = 'story'", (feature["id"],)).fetchall()}
    return [e for e in sorted(etappen) if e >= 1 and sperrt(db, zeile, e)]


def vorbehalt(db, eintrag):
    """Die Abnahme der Story steht unter Vorbehalt: Der Etappenlauf ihrer Etappe ist in einem ihrer Produkte mit Pflicht-Suiten noch nicht grün.
    Ein abgenommenes Feature: mindestens eine seiner Stories."""
    if eintrag["ebene"] == "feature" and eintrag["status"] == "abgenommen":
        return any(vorbehalt(db, dict(s)) for s in db.execute("SELECT * FROM eintraege WHERE parent = ? AND ebene = 'story'", (eintrag["id"],)).fetchall())
    zeile = planungen.planung_von(db, eintrag["id"])
    if eintrag["ebene"] != "story" or eintrag["status"] != "abgenommen" or not _pflicht(zeile):
        return False
    suiten, etappe = prueflauf.vor_zustimmung(kern.modell()), planungen.etappe_der_story(eintrag)
    for z in db.execute("SELECT produkt FROM berichtsstaende WHERE story = ? AND runde = ?", (eintrag["id"], eintrag["runde"])):
        lauf = letzter(db, zeile["id"], etappe, z["produkt"])
        if suiten.get(z["produkt"]) and (lauf is None or lauf["zustand"] != "gruen" or eintrag["id"] not in json.loads(lauf["stories"])):
            return True
    return False


# --- Merge-Stopp -------------------------------------------------------------

def stopps(db):
    """Die Läufe, die das Zusammenführen in ihrem Produkt anhalten: rot oder in Bisektion, und danach, bis ein Lauf grün ist (`vorher_rot`). Nur in einer
    freigegebenen Planung: Eine verworfene oder abgeschlossene hält niemanden an."""
    return [z for z in _alle_letzten(db) if z["zustand"] not in FREI and (z["zustand"] in ("rot", "bisektion") or z["vorher_rot"])
            and _freigegeben(db, z)]


def _freigegeben(db, lauf):
    return (db.execute("SELECT status FROM planungen WHERE id = ?", (lauf["planung"],)).fetchone() or {"status": ""})["status"] == "freigegeben"


def klaert_rot(db, eintrag, produkte):
    """{produkt: Etappenlauf}: Produkte, in denen ein Etappenlauf noch misst oder den Merge-Stopp hält. Bis dahin steht nicht fest, ob eine rote Nachmessung
    der Story am Hauptzweig liegt; die Plattform gibt sie nicht zurück."""
    misst = {z["produkt"]: z["id"] for z in _alle_letzten(db) if z["zustand"] == "messen" and z["produkt"] in produkte and _freigegeben(db, z)}
    return {**misst, **gestoppt(db, eintrag, produkte)}


def rot_vom_hauptzweig(db, eintrag):
    """Der berichtete Commit entstand durch Einarbeiten, und danach endete ein Etappenlauf des Produkts rot: Das Rot der Nachmessung kann vom Hauptzweig
    stammen. Ist der inzwischen weiter, wird neu eingearbeitet und gemessen statt zurückgegeben; der neue Merge-Commit ist jünger als das Rot."""
    return db.execute("SELECT 1 FROM berichtsstaende b JOIN einarbeitungen i ON i.story = b.story AND i.runde = b.runde AND i.produkt = b.produkt "
                      "AND i.nach_commit = b.commit_hash JOIN etappenlaeufe l ON l.produkt = b.produkt AND l.beendet >= i.zeit "
                      "AND (l.zustand = 'rot' OR l.vorher_rot != '') WHERE b.story = ? AND b.runde = ?", (eintrag["id"], eintrag["runde"])).fetchone() is not None


def _rotkette(db, lauf):
    """Der Lauf und über `vorher_rot` die roten Läufe vor ihm, der jüngste zuerst."""
    kette, gesehen = [lauf], {lauf["id"]}
    while kette[-1]["vorher_rot"] and kette[-1]["vorher_rot"] not in gesehen:
        zeile = db.execute("SELECT * FROM etappenlaeufe WHERE id = ?", (kette[-1]["vorher_rot"],)).fetchone()
        if zeile is None:
            break
        gesehen.add(zeile["id"])
        kette.append(dict(zeile))
    return kette


def _seit_rot(lauf_kette, eintrag):
    """Nachgeplant, seit das Rot begann."""
    return bool(eintrag["nachgeplant"]) and eintrag["erstellt"] >= (lauf_kette[-1]["beendet"] or lauf_kette[-1]["begonnen"])


def _ausgenommen(db, lauf, eintrag):
    """Die Nacharbeit selbst darf zusammengeführt werden: Stories unter dem Feature der Verursacherin, solange es Stories annimmt (bereit). Ohne ermittelte
    Verursacherin, oder wenn ihr Feature schon abgenommen ist, die Stories der Etappe und, was seither in dieser Planung nachgeplant ist; nimmt dort kein
    Feature mehr eine Story an, auch das seither Nachgeplante anderer Planungen. Eine Release-Story ist in diesen Fällen keine Nacharbeit."""
    if lauf["zustand"] in LAEUFT:
        return False
    import mergequeue
    kette = _rotkette(db, lauf)
    ursache = next((z["ursache_story"] for z in kette if z["zustand"] == "rot"), "")
    feature = db.execute("SELECT f.id, f.status FROM eintraege s JOIN eintraege f ON f.id = s.parent WHERE s.id = ?", (ursache,)).fetchone() if ursache else None
    if feature is not None and feature["status"] == "bereit":
        return eintrag["parent"] == feature["id"]
    if mergequeue.ist_release(db, eintrag):
        return False
    zeile = planungen.planung_von(db, eintrag["id"])
    if zeile is not None and zeile["id"] == lauf["planung"]:
        return str(planungen.etappe_der_story(eintrag)) == lauf["etappe"] or _seit_rot(kette, eintrag)
    return _seit_rot(kette, eintrag) and all(f["status"] != "bereit" for f in planungen._features(db, lauf["planung"]))


def _ist_nacharbeit(db, story):
    """Die Nacharbeit zu einem roten Lauf ist ziehbar, auch in einer späteren Etappe als der roten: Nur sie führt zu Grün. Nie eine gekennzeichnete
    Release-Story, und nur, was seit dem Rot nachgeplant ist: Die geplanten Stories der späteren Etappe warten weiter."""
    if db.execute("SELECT 1 FROM release_kennzeichen WHERE eintrag = ?", (story["id"],)).fetchone():
        return False
    return any(_ausgenommen(db, z, story) and _seit_rot(_rotkette(db, z), story) for z in stopps(db))


def gestoppt(db, eintrag, produkte, laeufe=None):
    """{produkt: Etappenlauf}: Produkte aus `produkte`, in die diese Story gerade nicht zusammengeführt wird. Die Nacharbeit zu einem roten Lauf halten andere
    rote Läufe desselben Produkts nicht auf (sonst hielten sich zwei Planungen gegenseitig an), nur einer, der gerade misst."""
    halt = {}
    for produkt in sorted(produkte):
        hier = [z for z in (stopps(db) if laeufe is None else laeufe) if z["produkt"] == produkt]
        if any(_ausgenommen(db, z, eintrag) for z in hier):
            hier = [z for z in hier if z["zustand"] in LAEUFT]
        if hier:
            halt[produkt] = hier[0]["id"]
    return halt


def stopp_verlangen(db, story, produkte):
    """Vor jedem Vorspulen (`integration.vorspulen`), auf jedem Weg, ohne Rückgabe und ohne Runde."""
    laeufe = stopps(db)
    if not laeufe:
        return
    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
    halt = gestoppt(db, eintrag, produkte, laeufe) if eintrag is not None else {}
    if halt:
        raise kern.Verweigert("etappenlauf_rot", etappenlauf=halt, ersatz="Der Etappenlauf ist rot: Zusammengeführt wird erst wieder nach Nacharbeit und grünem Etappenlauf.")


# --- Wartelage für Is-alive ----------------------------------------------------

def _zuletzt(db, lauf, stories):
    """Letzter Fortschritt, von dem an die Frist zählt: der jüngste Zeitpunkt des Laufs und seiner Messungen; ohne Lauf oder mit Grün zu anderen Stories die letzte
    Abnahme. Nach ROT_MAX Läufen ohne Ergebnis an einem Tag ist der nächste Lauf erst am Folgetag fällig (`_neu_noetig`)."""
    zeiten = []
    if lauf is not None:
        zeiten += [lauf["begonnen"], lauf["beendet"]]
        for z in db.execute("SELECT l.angefordert, l.begonnen, l.beendet FROM etappenlauf_messungen e JOIN messlaeufe l ON l.id = e.messlauf WHERE e.etappenlauf = ?",
                            (lauf["id"],)):
            zeiten += [z["angefordert"], z["begonnen"], z["beendet"]]
        if lauf["zustand"] == "ohne_ergebnis" and _ohne_ergebnis_zahl(db, lauf) >= prueflauf.ROT_MAX:
            zeiten.append(kern.naechster_tag(lauf["beendet"]))
    if lauf is None or lauf["zustand"] in FREI:
        zeiten += [db.execute("SELECT geaendert FROM eintraege WHERE id = ?", (s,)).fetchone()["geaendert"] for s in stories]
    return max(kern.zeit_lesen(z) for z in zeiten if z)


def _kommt_voran(db, lauf, story):
    """Kann diese andere Story der Etappe vorankommen? Vor dem Ziehen nur, wenn sie ziehbar ist (`planung.ziehbar`: keine offene Vorgängerin, keine andere
    Sperre). Und kein Merge-Stopp hält sie in einem ihrer Produkte: dem des Laufs, den berichteten und, solange kein Bericht dieser Runde die Produkte
    festlegt, jedem angehaltenen Produkt ihres Teams (ohne Produkte am Team: jedem). Im Zweifel nein, dann gilt die Frist."""
    import integration
    import mergequeue
    if story["status"] in (*planungen.ENDE, "entwurf") or mergequeue.ist_release(db, story):
        return False
    if story["status"] in ("bereit", "zurueck") and not planungen.ziehbar(db, story)[0]:
        return False
    halten = stopps(db)
    produkte = {lauf["produkt"], *integration.berichtet(db, story)}
    if not story["bericht_fertig"]:
        team = kern.modell()["teams"].get(story["team"] or "", {}).get("produkte") or []
        produkte |= {z["produkt"] for z in halten if not team or z["produkt"] in team}
    return not gestoppt(db, story, produkte, halten)


def _auf_nacharbeit(db, lauf, story):
    """Der Lauf endete ohne Ergebnis, und `fortschreiben` beginnt keinen neuen, weil in seiner Etappe eine andere Story offen ist (nachgeplant): Das Warten gilt
    ihr, nicht der Messung. Es zählt nur eine Story, die vorankommen kann (`_kommt_voran`). Warten alle nur aufeinander, gilt die Frist."""
    if lauf is None or lauf["zustand"] != "ohne_ergebnis" or faellig(db, kern.modell(), lauf["planung"], int(lauf["etappe"])).get(lauf["produkt"]):
        return False
    return any(str(planungen.etappe_der_story(s)) == lauf["etappe"] and s["id"] != story["id"] and _kommt_voran(db, lauf, s)
               for s in _stories(db, lauf["planung"]))


def _lage(db, laeufe, story):
    """Aus [(Produkt, Lauf oder None, Stories)] höchstens eine Begründung (Grund, worauf, seit). Läuft noch eine Messung oder steht sie aus, zählt der älteste
    letzte Fortschritt; sonst ist nur noch Rot oder ein Ende ohne Ergebnis mit offener Nacharbeit (`_auf_nacharbeit`), dieses Warten hat keine Frist (None)."""
    nacharbeit = [z for z in laeufe if _auf_nacharbeit(db, z[1], story)]
    offen = [z for z in laeufe if (z[1] is None or z[1]["zustand"] != "rot") and z not in nacharbeit]
    if offen:
        return [("etappenlauf_offen", ", ".join(l["id"] if l else p for p, l, _ in offen), min(_zuletzt(db, l, s) for _, l, s in offen))]
    grund = "etappenlauf_nacharbeit" if len(nacharbeit) == len(laeufe) else "etappenlauf_rot"
    return [(grund, ", ".join(l["id"] for _, l, _ in laeufe), None)] if laeufe else []


def wartelage_ziehen(db, story):
    """Die Läufe, die `hindert_ziehen` für diese Story meint. Liest nur."""
    import mergequeue
    zeile, m, laeufe = planungen.planung_von(db, story["id"]), kern.modell(), []
    if not _pflicht(zeile):
        return []
    eigene = planungen.etappe_der_story(story)
    for etappe in sorted({planungen.etappe_der_story(s) for s in _stories(db, zeile["id"])}):
        if etappe >= 1 and (etappe < eigene or (etappe == eigene and mergequeue.ist_release(db, story))):
            stories = faellig(db, m, zeile["id"], etappe)
            laeufe += [(p, letzter(db, zeile["id"], etappe, p), stories.get(p, [])) for p in sperrt(db, zeile, etappe, m)]
    return _lage(db, laeufe, story)


def wartelage_zusammenfuehren(db, story, halt):
    """Die Läufe unter `halt` ({produkt: EL-n} aus `klaert_rot` oder `gestoppt`)."""
    return _lage(db, [(p, dict(db.execute("SELECT * FROM etappenlaeufe WHERE id = ?", (el,)).fetchone()), []) for p, el in sorted(halt.items())], story)


# --- Bisektion (reine Funktion) ---------------------------------------------

def bisektion(anzahl, bekannt, ab=0):
    """Nächster Schritt über die Positionen 0 (Basis, vor der Etappe) bis `anzahl`-1 (Kopf, rot gemessen). `bekannt` {position: grün?}. Liefert ("probe", i),
    ("ursache", i): i ist rot und der Vorgänger grün, oder ("ohne", None): schon die Basis ist rot.
    `ab` > 0 ist der Kopf des vorigen roten Laufs: Nach einer Nacharbeit ist die Folge nicht monoton (rot, grün, wieder rot), eine Halbierung ab der Basis
    könnte die schon behobene Story nennen. Dann vom Kopf rückwärts bis zum ersten Grün nach `ab`; ("weiter", None): keins, die alte Ursache besteht fort."""
    if ab:
        for i in range(anzahl - 2, ab, -1):
            if i not in bekannt:
                return "probe", i
            if bekannt[i]:
                return "ursache", i + 1
        return "weiter", None
    if 0 not in bekannt:
        return "probe", 0
    if not bekannt[0]:
        return "ohne", None
    bekannt = {**bekannt, anzahl - 1: False}
    rot = min(i for i, gruen in bekannt.items() if not gruen)
    gruen = max(i for i, g in bekannt.items() if g and i < rot)
    return ("ursache", rot) if rot - gruen == 1 else ("probe", (gruen + rot) // 2)


# --- Takt --------------------------------------------------------------------

def _ohne_ergebnis_zahl(db, lauf):
    """Läufe ohne Ergebnis zu denselben Stories am selben Kopf mit derselben Prüfumgebung, dieser mitgezählt."""
    return db.execute("SELECT COUNT(*) FROM etappenlaeufe WHERE planung = ? AND etappe = ? AND produkt = ? AND kopf = ? AND infra = ? AND stories = ? "
                      "AND zustand = 'ohne_ergebnis'", tuple(lauf[k] for k in ("planung", "etappe", "produkt", "kopf", "infra", "stories"))).fetchone()[0]


def _neu_noetig(db, lauf, stories, kopf, infra, suiten=None):
    """Ein neuer Lauf: bei anderen Stories der Etappe; nach Rot, sobald sich der Hauptzweig bewegt hat (unter dem Merge-Stopp bewegt ihn nur die Nacharbeit,
    auch die einer anderen Planung), ohne Verursacherin auch bei anderer Prüfumgebung; ohne Grün auch, sobald die Pflicht-Suiten (`suiten`) andere sind als
    die gemessenen. Ohne Ergebnis misst die Plattform selbst neu: sofort bis zu
    `prueflauf.ROT_MAX` Läufe am selben Stand, danach einmal je Kalendertag. O170: Die Ausnahme aus U13bf (Partner ohne Ort, `_wartet_auf_partner`)
    entfällt; die Partner misst die Plattform nativ in der Firma, ohne Ergebnis gilt für sie dieselbe Regel."""
    if lauf is None:
        return True
    if lauf["zustand"] in LAEUFT:
        return False
    if json.loads(lauf["stories"]) != stories or lauf["zustand"] == "entfallen":
        return True
    if lauf["zustand"] != "gruen" and suiten is not None and {z["pruefung"] for z in _messungen(db, lauf) if z["art"] == KOPF} != set(suiten):
        return True
    if lauf["zustand"] == "rot":
        return lauf["kopf"] != kopf or (not lauf["ursache_story"] and lauf["infra"] != infra)
    if lauf["zustand"] == "ohne_ergebnis":
        return ((lauf["kopf"], lauf["infra"]) != (kopf, infra) or _ohne_ergebnis_zahl(db, lauf) < prueflauf.ROT_MAX
                or lauf["beendet"][:10] < kern.jetzt_iso()[:10])
    return False


def _kette(db, produkt, stories, kopf):
    """[{commit, story}] von der Basis bis zum Kopf: jede abgenommene Story, deren berichteter Commit dazwischen liegt, auch die anderer Planungen, in der
    Reihenfolge des Hauptzweigs. [] ohne Basis (etwa von Hand zusammengeführt) oder ohne Antwort von git. Ruft git auf, nie in einer Transaktion."""
    import integration  # spät, wie oben
    repo = integration._repo(produkt)

    def zahl(commit):
        fertig = integration._git(repo, "rev-list", "--count", commit)
        return int(fertig.stdout) if fertig.returncode == 0 and fertig.stdout.strip().isdigit() else None

    alle = {z["commit_hash"]: z["story"] for z in db.execute(
        "SELECT b.commit_hash, b.story FROM berichtsstaende b JOIN eintraege e ON e.id = b.story AND e.runde = b.runde "
        "WHERE e.status = 'abgenommen' AND b.produkt = ?", (produkt,))}
    eigene = {c: zahl(c) for c, s in alle.items() if s in stories}
    if not eigene or None in eigene.values():
        return []
    erste = alle[min(eigene, key=eigene.get)]
    schritte = (kern.nachweis_zeile("backlog.abnehmen", erste).get("daten") or {}).get("hauptzweig") or []
    basis = next((s.get("alt") for s in schritte if isinstance(s, dict) and s.get("produkt") == produkt), "")
    if not basis:
        return []
    bereich = integration._git(repo, "rev-list", f"{basis}..{kopf}")
    if bereich.returncode != 0:
        return []
    drin = set(bereich.stdout.split())
    mitte = sorted((c for c in alle if c in drin), key=lambda c: (zahl(c) or 0, c))
    kette = [{"commit": basis, "story": ""}, *({"commit": c, "story": alle[c]} for c in mitte)]
    return kette if kette[-1]["commit"] == kopf else [*kette, {"commit": kopf, "story": ""}]


def _messen(db, lauf, eintrag, commit, pruefung, art):
    neu = messlauf._anlegen(db, eintrag, ANFORDERER, lauf["produkt"], commit, pruefung, [])
    db.execute("INSERT INTO etappenlauf_messungen (etappenlauf, messlauf, commit_hash, pruefung, art) VALUES (?, ?, ?, ?, ?)",
               (lauf["id"], neu["id"], commit, pruefung, art))


def _traegerin(db, lauf):
    return db.execute("SELECT * FROM eintraege WHERE id = ?", (json.loads(lauf["stories"])[-1],)).fetchone()


def _beginnen(db, m, planung_id, etappe, produkt, stories, kopf, infra, vorher):
    lauf = {"id": kern.neue_id(db, "EL"), "produkt": produkt, "stories": json.dumps(stories)}
    rot = vorher and vorher["zustand"] not in FREI and (vorher["zustand"] == "rot" or vorher["vorher_rot"])  # Grün beendet das Rot
    db.execute("INSERT INTO etappenlaeufe (id, planung, etappe, produkt, kopf, stories, zustand, infra, vorher_rot, begonnen) VALUES (?, ?, ?, ?, ?, ?, 'messen', ?, ?, ?)",
               (lauf["id"], planung_id, str(etappe), produkt, kopf, lauf["stories"], infra, vorher["id"] if rot else "", kern.jetzt_iso()))
    for pid in prueflauf.vor_zustimmung(m)[produkt]:
        _messen(db, lauf, _traegerin(db, lauf), kopf, pid, KOPF)
    kern.nachweis("etappenlauf.begonnen", {"id": lauf["id"], "planung": planung_id, "etappe": etappe, "produkt": produkt, "commit": kopf, "stories": stories},
                  akteur="takt", db=db)
    return lauf["id"]


def _enden(db, lauf, zustand, grund="", ursache=""):
    db.execute("UPDATE etappenlaeufe SET zustand = ?, grund = ?, ursache_story = ?, beendet = ? WHERE id = ?", (zustand, grund, ursache, kern.jetzt_iso(), lauf["id"]))
    kern.nachweis("etappenlauf.ende", {"id": lauf["id"], "planung": lauf["planung"], "etappe": lauf["etappe"], "produkt": lauf["produkt"], "commit": lauf["kopf"],
                                       "ergebnis": zustand, "grund": grund, "ursache": ursache}, akteur="takt", db=db)


def _po(m, einheit):
    po = ((m["units"].get(einheit) or {}).get("tandem") or {}).get("po_agent")
    return po if po and po in m["agents"] and m["agents"][po].get("status") != "archiviert" else kern.STAB_AGENT


def _melden(db, m, lauf, text):
    import bus
    an = _po(m, _traegerin(db, lauf)["einheit"])
    bus.systemnachricht(db, "takt", an, bus.meldung_code(an), lauf["planung"], text, decke="auto")


def _ergebnis(zeile):
    """gruen, rot, offen oder infra, wie `messlauf.messplan_stand` urteilt."""
    if zeile["zustand"] in messlauf.OFFEN:
        return "offen"
    if zeile["zustand"] == "fehler" and zeile["grund"] in messlauf.OHNE_ERGEBNIS | messlauf.COMMIT_INFRA:
        return "infra"
    return "gruen" if zeile["zustand"] == "gruen" else "rot"


def _messungen(db, lauf):
    """Die Messungen des Laufs mit Ergebnis. S-793 k1: Ein grüner Lauf im Container oder auf einem Messrechner (`image_digest`) zählt nur gekoppelt mit den
    Partnern am selben Commit in diesem Etappenlauf (Art MAC, `mac_rest_anfordern`), wie `messlauf.gekoppelt` bei Story-Läufen: ohne deren Ergebnis offen,
    ohne Ergebnis infra, ein roter macht ihn rot (Grund aus `messlauf.KOPPLUNG_ROT`, Kennung unter `mac_rest`). Ein Partner einer Story oder eines anderen
    Etappenlaufs zählt nicht. U13bd (Festlegung 2): Die Partner kommen aus `messlauf.kopplung()`, der einen Weiche (unter linux und wsl org-linux und
    org-linux-voll, sonst der Mac-Rest); hier steht keine eigene. O170: Fehlt ein Partner, ist der Lauf offen, unter jeder Betriebsart; die Plattform fordert
    ihn an (`mac_rest_anfordern`) und misst ihn unter linux und wsl nativ in der Firma (vorher U13bd/U13bf: infra, Merkmal PARTNER_OHNE_ORT)."""
    zeilen = kern.zeilen(db.execute(
        "SELECT e.commit_hash, e.pruefung, e.art, l.id, l.zustand, l.grund, l.image_digest FROM etappenlauf_messungen e JOIN messlaeufe l ON l.id = e.messlauf "
        "WHERE e.etappenlauf = ? ORDER BY e.rowid", (lauf["id"],)))
    partner = messlauf.kopplung()
    rest = {(z["commit_hash"], z["pruefung"]): z for z in zeilen if z["art"] == MAC}  # je Commit und Partner der jüngste
    ergebnis = []
    for z in zeilen:
        z = {**z, "ergebnis": _ergebnis(z)}
        if z["art"] != MAC and z["ergebnis"] == "gruen" and z["image_digest"]:
            stand = [(p, r, _ergebnis(r) if r is not None else "offen") for p, r in ((p, rest.get((z["commit_hash"], p))) for p in partner)]
            rot = next(((p, r) for p, r, e in stand if e == "rot"), None)
            if rot is not None:
                z.update({"ergebnis": "rot", "grund": messlauf.KOPPLUNG_ROT[rot[0]], "mac_rest": rot[1]["id"]})
            else:
                z["ergebnis"] = next((e for e in ("offen", "infra") if any(s[2] == e for s in stand)), "gruen")
        ergebnis.append(z)
    return ergebnis


def mac_rest_anfordern(db, lauf):
    """S-793 k1: Zu jedem grünen Lauf dieses Etappenlaufs im Container oder auf einem Messrechner fordert die Plattform die Partner am selben Commit an, als
    Messung dieses Etappenlaufs (Art MAC); einmal je Commit und Partner. Bleibt einer ohne Ergebnis, endet der Etappenlauf `ohne_ergebnis` und misst nach den
    Regeln von `_neu_noetig` neu. U13bd: Die Partner kommen aus `messlauf.kopplung()`. O170: auch unter linux und wsl jeder Partner (vorher ohne die
    Partner ohne Ort, `messlauf.partner_ohne_ort`). Liefert die Commits, zu denen ein Partner angefordert wurde."""
    zeilen = _messungen(db, lauf)
    da = {(z["commit_hash"], z["pruefung"]) for z in zeilen if z["art"] == MAC}
    neu = []
    for z in zeilen:
        if z["art"] == MAC or not z["image_digest"] or z["zustand"] != "gruen":
            continue
        for p in messlauf.kopplung():
            if (z["commit_hash"], p) in da:
                continue
            _messen(db, lauf, _traegerin(db, lauf), z["commit_hash"], p, MAC)
            da.add((z["commit_hash"], p))
            if z["commit_hash"] not in neu:
                neu.append(z["commit_hash"])
    return neu


def _frei(db, lauf, zustand, grund="", ursache=""):
    _enden(db, lauf, zustand, grund, ursache)
    feature = _traegerin(db, lauf)["parent"]
    zeile = planungen.planung_von(db, feature)
    if zeile is not None and zeile["id"] == lauf["planung"]:
        planungen.nach_abnahme(db, feature)  # Die Etappe, die nur der Etappenlauf offenhielt, endet jetzt


def _nacharbeit_laeuft(db, eintrag):
    """Die Story ist schon zurückgegeben: ein offener Einwand der Plattform, oder ihr Feature nimmt keine Nacharbeit mehr an (dann gab es keinen Einwand)."""
    return (db.execute("SELECT 1 FROM befunde WHERE eintrag = ? AND art = 'einwand' AND agent = 'takt' AND geschlossen IS NULL", (eintrag["id"],)).fetchone() is not None
            or db.execute("SELECT status FROM eintraege WHERE id = ?", (eintrag["parent"],)).fetchone()["status"] != "bereit")


def _rot(db, m, lauf, kette, suite, gruende):
    """Ein Schritt der Bisektion über die Messungen der ersten roten Suite. Gesucht wird nur nach dem letzten grünen Lauf der Etappe: Davor liegt behobenes
    Rot. Gab es seither einen roten Lauf, zählt sein Kopf als gemessen (`bisektion`, ab)."""
    import backlog
    messungen = {z["commit_hash"]: z for z in _messungen(db, lauf) if z["pruefung"] == suite and z["art"] == PROBE}
    if any(z["ergebnis"] == "offen" for z in messungen.values()):
        return
    if any(z["ergebnis"] == "infra" for z in messungen.values()):
        _ohne_ergebnis(db, m, lauf, "bisektion_infrastruktur", rot=True)
        return
    bekannt = {c: z["ergebnis"] == "gruen" for c, z in messungen.items()}
    gruen = db.execute("SELECT * FROM etappenlaeufe WHERE planung = ? AND etappe = ? AND produkt = ? AND zustand = 'gruen' "
                       "AND rowid < (SELECT rowid FROM etappenlaeufe WHERE id = ?) ORDER BY rowid DESC LIMIT 1",
                       (lauf["planung"], lauf["etappe"], lauf["produkt"], lauf["id"])).fetchone()
    if gruen is not None and any(z["pruefung"] == suite and z["ergebnis"] == "gruen" for z in _messungen(db, gruen) if z["art"] == KOPF):
        ab_gruen = next((i for i, k in enumerate(kette) if k["commit"] == gruen["kopf"]), 0)
        if ab_gruen:
            kette = kette[ab_gruen:]
            bekannt[kette[0]["commit"]] = True
    vorher, ab = next((z for z in _rotkette(db, lauf)[1:] if z["zustand"] == "rot"), None), 0
    if vorher is not None:
        pos = next((i for i, k in enumerate(kette[:-1]) if k["commit"] == vorher["kopf"]), 0)
        damals = next((z["ergebnis"] for z in _messungen(db, vorher) if z["art"] == KOPF and z["pruefung"] == suite), "")
        if pos and damals == "rot":
            ab = pos
        elif pos and damals == "gruen":  # eine andere Suite war rot: Diese war dort noch grün, gesucht wird nur danach
            kette = kette[pos:]
            bekannt[kette[0]["commit"]] = True
    kommits = [k["commit"] for k in kette]
    schritt, i = (bisektion(len(kette), {kommits.index(c): g for c, g in bekannt.items() if c in kommits}, ab) if len(kette) > 1 else ("ohne", None))
    if schritt == "probe":
        _messen(db, lauf, _traegerin(db, lauf), kommits[i], suite, PROBE)
        return
    story = kette[i]["story"] if schritt == "ursache" else vorher["ursache_story"] if schritt == "weiter" else ""
    commit = kette[i]["commit"] if schritt == "ursache" else next((k["commit"] for k in kette if k["story"] == story), lauf["kopf"])
    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone() if story else None
    _enden(db, lauf, "rot", f"{suite}: {gruende}" if story else f"{suite}: keine verursachende Story ermittelt", story)
    name = f"Etappenlauf {lauf['id']} von {lauf['planung']}, Etappe {lauf['etappe']}, {lauf['produkt']} ist "
    if eintrag is None:
        _melden(db, m, lauf, name + f"rot ({suite}), und die Bisektion nennt keine Story. Es wird nicht zusammengeführt; bestelle in dieser Etappe eine Story, "
                                    "die die Suite grün macht.")
    elif (schritt == "weiter" or _nacharbeit_gemeldet(db, lauf, story)) and _nacharbeit_laeuft(db, eintrag):
        _melden(db, m, lauf, name + f"weiter rot ({suite}); Verursacherin bleibt {story}, die Nacharbeit genügt noch nicht. Bestelle eine weitere Story.")
    else:
        backlog.rueckgabe_etappenlauf(db, m, eintrag, lauf["id"], suite, commit)


def _nacharbeit_gemeldet(db, lauf, story):
    """Ein anderer Etappenlauf hat dieselbe Story schon genannt: nicht zweimal zurückgeben, etwa wenn zwei Planungen denselben Fehler messen."""
    return db.execute("SELECT 1 FROM etappenlaeufe WHERE ursache_story = ? AND id != ?", (story, lauf["id"])).fetchone() is not None


def _ohne_ergebnis(db, m, lauf, grund, rot=False):
    if rot:  # Rot war gemessen: Der Merge-Stopp gilt weiter
        db.execute("UPDATE etappenlaeufe SET vorher_rot = id WHERE id = ? AND vorher_rot = ''", (lauf["id"],))
    _enden(db, lauf, "ohne_ergebnis", grund)
    if _ohne_ergebnis_zahl(db, lauf) == prueflauf.ROT_MAX:  # einmal je Stand, nicht je Wiederholung
        _melden(db, m, lauf, f"Etappenlauf {lauf['id']} von {lauf['planung']}, Etappe {lauf['etappe']}, {lauf['produkt']} endete {prueflauf.ROT_MAX}-mal ohne "
                             f"Ergebnis ({grund}). Die Plattform misst weiter einmal am Tag und sofort, wenn sich Prüfumgebung oder Hauptzweig ändern; die Etappe "
                             "bleibt bis dahin offen.")


def _weiter(db, m, lauf, kette):
    messungen = [z for z in _messungen(db, lauf) if z["art"] == KOPF]
    if lauf["zustand"] == "messen":
        if any(z["ergebnis"] == "offen" for z in messungen):
            return ""
        if not messungen or any(z["ergebnis"] == "infra" for z in messungen) and not any(z["ergebnis"] == "rot" for z in messungen):
            _ohne_ergebnis(db, m, lauf, "infrastruktur")
        elif not any(z["ergebnis"] == "rot" for z in messungen):
            _frei(db, lauf, "gruen")
        else:
            db.execute("UPDATE etappenlaeufe SET zustand = 'bisektion' WHERE id = ?", (lauf["id"],))
            kern.nachweis("etappenlauf.merge_stopp", {"id": lauf["id"], "produkt": lauf["produkt"], "rot": [z["id"] for z in messungen if z["ergebnis"] == "rot"]},
                          akteur="takt", db=db)
    if db.execute("SELECT zustand FROM etappenlaeufe WHERE id = ?", (lauf["id"],)).fetchone()["zustand"] == "bisektion":
        rot = next(z for z in messungen if z["ergebnis"] == "rot")
        _rot(db, m, lauf, kette, rot["pruefung"], rot["grund"] or rot["zustand"])
    return lauf["id"]


def _kopf(produkt):
    import integration
    zweig = integration.hauptzweig(produkt)
    antwort = integration._git(integration._repo(produkt), "rev-parse", "--verify", "--quiet", f"refs/heads/{zweig}") if zweig else None
    if antwort is None or antwort.returncode != 0:
        raise kern.Verweigert("kein_hauptzweig", produkt=produkt)
    return antwort.stdout.strip()


def _entfallen(m):
    """Läufe ohne Grün in einem Produkt, das keine Pflicht-Suiten mehr hat, enden als `entfallen`: Niemand mäße sie je wieder, Merge-Stopp und Sperren hielten
    ohne Ende. Bekommt das Produkt wieder Suiten, ist die Etappe neu fällig."""
    suiten = prueflauf.vor_zustimmung(m)

    def betroffen(db):
        return [z for z in _alle_letzten(db) if z["zustand"] not in FREI and not suiten.get(z["produkt"]) and _freigegeben(db, z)]

    with kern.lesen() as db:
        if not betroffen(db):
            return []
    with kern.transaktion() as db:
        laeufe = betroffen(db)
        for lauf in laeufe:
            _frei(db, lauf, "entfallen", "ohne_pflicht_suiten", lauf["ursache_story"])
    return [z["id"] for z in laeufe]


def fortschreiben(m):
    """Je Durchgang des Takts: offene Etappenläufe einen Schritt weiter, fällige beginnen. Ohne Modell. Ein Produkt ohne lesbaren Hauptzweig bleibt fällig
    (die Sperren halten). Unter STOP nichts. Liefert die Kennungen der bewegten Läufe."""
    if kern.stop_aktiv():
        return []
    bewegt, vorhaben, suiten = _entfallen(m), [], prueflauf.vor_zustimmung(m)
    with kern.transaktion() as db:  # S-793 k1: vor dem Urteil, sonst bliebe ein grüner Container-Lauf ohne Mac-Rest für immer offen
        for lauf in _alle_letzten(db):
            if lauf["zustand"] in LAEUFT and mac_rest_anfordern(db, lauf) and lauf["id"] not in bewegt:
                bewegt.append(lauf["id"])
    with kern.lesen() as db:
        pflicht = [dict(z) for z in db.execute("SELECT * FROM planungen WHERE status = 'freigegeben' AND etappenlauf = 'pflicht' ORDER BY erstellt, id").fetchall()]
        offene = [z for z in _alle_letzten(db) if z["zustand"] in LAEUFT and z["planung"] in {p["id"] for p in pflicht}]
        ketten = {}
        for lauf in offene:
            if all(z["ergebnis"] != "offen" for z in _messungen(db, lauf)):
                try:
                    ketten[lauf["id"]] = _kette(db, lauf["produkt"], json.loads(lauf["stories"]), lauf["kopf"])
                except kern.Verweigert:
                    continue
        for p in pflicht:
            for etappe in sorted({planungen.etappe_der_story(s) for s in _stories(db, p["id"])} - {0}):
                for produkt, stories in faellig(db, m, p["id"], etappe).items():
                    lauf = letzter(db, p["id"], etappe, produkt)
                    if lauf is not None and lauf["zustand"] in (*LAEUFT, "gruen") and (lauf["zustand"] != "gruen" or json.loads(lauf["stories"]) == stories):
                        continue
                    vorhaben.append((p["id"], etappe, produkt, stories))
    infra = prueflauf.infra_stand(m) if vorhaben else ""
    for kennung, kette in ketten.items():
        with kern.transaktion() as db:
            lauf = db.execute("SELECT * FROM etappenlaeufe WHERE id = ?", (kennung,)).fetchone()
            if lauf["zustand"] in LAEUFT and _weiter(db, m, dict(lauf), kette):
                bewegt.append(kennung)
    for planung_id, etappe, produkt, stories in vorhaben:
        try:
            kopf = _kopf(produkt)
        except kern.Verweigert:
            continue
        with kern.transaktion() as db:
            vorher = letzter(db, planung_id, etappe, produkt)
            if faellig(db, m, planung_id, etappe).get(produkt) == stories and _neu_noetig(db, vorher, stories, kopf, infra, suiten[produkt]):
                bewegt.append(_beginnen(db, m, planung_id, etappe, produkt, stories, kopf, infra, vorher))
    return bewegt
