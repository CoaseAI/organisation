"""S-719 (E7-h, F-189): Das Feld `sperre_einspielen` am Release. Es zeigt gerechnet, ob nur der Gründer den Stand einer Release-Story einspielen kann.

Regel (erzwingt `sperre`; Checked by: tests/test_einspielsperre.py):
- Verglichen wird der berichtete Commit der Story im Produkt `organisation` mit dem laufenden Stand der Firma (Gerüst-`HEAD`), so wie
  `einspielen.vollmacht_stand_pruefen` vergleicht (`vollmacht.STAND_DIFF`, `vollmacht.stand_pfade`). Steht der Commit nicht im Gerüst, wird er nur lesend aus
  `produkte/organisation` gelesen; die geänderten Pfade sind dann die Pfade, deren Eintrag (Modus und Objekt) in den Bäumen beider Stände abweicht. Kein
  `fetch`, nichts wird ins Gerüst oder ins Produkt geschrieben. Lässt sich ein Stand oder die Pfadliste nicht bestimmen, gilt `geaendert=None`.
- Geprüft wird mit genau der Funktion des Einspielens unter Vollmacht, ohne die Frage nach dem Auftrag (`vollmacht.einspielen_sperre`). Das Feld ist ja genau
  dann, wenn sie verweigert; der Grund ist ihr `kern.Verweigert`: {code, datei, schluessel}. `datei` ist leer, wenn die Änderungen unbestimmbar sind,
  `schluessel` ist None außerhalb von `model/platforms.yaml`. Eine eigene Reihenfolge der Auslöser gibt es hier nicht.
- Release-Story nur aus `release_kennzeichen` (`mergequeue.ist_release`), nie aus einem Text.
- Gespeichert wird das Feld beim fertigen Bericht einer Release-Story (`vor_bericht` außerhalb, `festhalten` in der Transaktion des Berichts:
  `backlog.bericht_abgeben`, `messlauf.bericht_nach_vollmessung`). Der Agent trägt nichts ein. `firma lage` liest nicht nur den gespeicherten Wert, sondern
  rechnet bei jedem Aufruf neu gegen den laufenden Stand (`gesperrt`); entfällt die Abweichung, entfällt der Hinweis.
- S-719 Nachbesserung: `lage` rechnet nur die Release-Stories der Etappen laufender Planungen (`dashboard.release_der_etappen`, vor jedem git-Aufruf) und
  nur Stände, die nicht im laufenden Stand enthalten sind (`im_laufenden_stand`: Vorfahr des Gerüst-`HEAD`). Ein laut Kette (`sicherung.update`) früher
  eingespielter, inzwischen zurückgerollter Stand behält den Hinweis (Nachbesserung, Befund 2 der Kriterienprüfung 05.12.). Das gespeicherte Feld und
  `sperre` bleiben unverändert (k1 c).
- S-719 Nachbesserung (Befund 1): Kommt das Kennzeichen erst nach dem fertigen Bericht (an der Story oder am Feature), setzt `backlog.release_kennzeichnen`
  das Feld der schon berichteten Stories nach (`vor_kennzeichen` außerhalb, `nach_kennzeichen` in seiner Transaktion). So ist das Feld gesetzt, wenn `lage`
  den Hinweis zeigt, ohne auf den nächsten fertigen Bericht zu warten.
Keine neue Befugnis: Das Feld zeigt nur, was `einspielen --vollmacht` ohnehin verweigert. Nur Standardbibliothek."""
import json
import re
import subprocess

import kern
import mergequeue
import vollmacht

PRODUKT = "organisation"  # wie `zustimmung.ORG_PRODUKT`; zustimmung wird hier nicht importiert (es kennt backlog)
SPALTE = "sperre_einspielen"
HINWEIS = "Einspielen nur durch den Gründer"
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def _geruest():
    """Der Ordner des laufenden Gerüsts (Naht für Tests)."""
    return kern.geruest()


def _git(ordner, *teile):
    """git lesend über `integration._git` (ohne Hooks, ohne Netz, geprüfte Konfiguration im Produkt). None, wenn git nicht läuft oder verweigert wird."""
    import integration  # spät: integration kennt über planung viele Module
    try:
        return integration._git(ordner, *teile)
    except (kern.Verweigert, OSError, subprocess.SubprocessError):
        return None


def _leser(ordner, stand):
    def inhalt(pfad):
        antwort = _git(ordner, "show", "--end-of-options", f"{stand}:{pfad}")
        return antwort.stdout if antwort is not None and antwort.returncode == 0 else None
    return inhalt


def _vorhanden(ordner, commit):
    antwort = _git(ordner, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{commit}^{{commit}}")
    return antwort is not None and antwort.returncode == 0


def _baum(ordner, stand):
    """{Pfad: „Modus Typ Objekt“} aller Einträge im Baum des Stands, None, wenn git ihn nicht sicher liest."""
    antwort = _git(ordner, "ls-tree", "-r", "-z", "--full-tree", stand)
    if antwort is None or antwort.returncode != 0:
        return None
    eintraege = {}
    for zeile in antwort.stdout.split("\0"):
        if not zeile:
            continue
        kopf, trenner, pfad = zeile.partition("\t")
        if not trenner or not pfad:
            return None
        eintraege[pfad] = kopf
    return eintraege


def _nichts(pfad):
    return None


def stand(commit):
    """(alt, neu, geaendert) für `vollmacht.einspielen_sperre`: Leser des Gerüst-`HEAD` und des Commits, dazu die geänderten Pfade oder None."""
    geruest = _geruest()
    if not isinstance(commit, str) or not SHA.fullmatch(commit) or not (geruest / ".git").exists():
        return _nichts, _nichts, None
    if _vorhanden(geruest, commit):  # wie `einspielen.vollmacht_stand_pruefen`
        antwort = _git(geruest, *vollmacht.STAND_DIFF, "--end-of-options", "HEAD", commit, "--")
        return _leser(geruest, "HEAD"), _leser(geruest, commit), vollmacht.stand_pfade(antwort) if antwort is not None else None
    produkt = kern.home() / "produkte" / PRODUKT
    if not (produkt / ".git").exists() or not _vorhanden(produkt, commit):
        return _nichts, _nichts, None
    alt, neu = _baum(geruest, "HEAD"), _baum(produkt, commit)
    geaendert = None if alt is None or neu is None else sorted(p for p in set(alt) | set(neu) if alt.get(p) != neu.get(p))
    return _leser(geruest, "HEAD"), _leser(produkt, commit), geaendert


def sperre(commit):
    """Das Feld für den Stand `commit`: {sperre: True, grund: {code, datei, schluessel}} oder {sperre: False, grund: None}. Liest nur, ruft git."""
    alt, neu, geaendert = stand(commit)
    try:
        vollmacht.einspielen_sperre(alt, neu, geaendert)
    except kern.Verweigert as fehler:
        return {"sperre": True, "grund": {"code": fehler.grund, "datei": str(fehler.daten.get("datei") or ""),
                                          "schluessel": fehler.daten.get("schluessel") or None}}
    return {"sperre": False, "grund": None}


def vor_bericht(story, baeume):
    """Außerhalb der Transaktion des fertigen Berichts: das Feld zum Commit im Produkt organisation, wenn die Story ein Release ist, sonst None."""
    commit = next((b["commit"] for b in baeume or [] if b.get("produkt") == PRODUKT and b.get("commit")), None)
    if not commit:
        return None
    with kern.lesen() as db:
        eintrag = db.execute("SELECT id, parent FROM eintraege WHERE id = ?", (story,)).fetchone()
        if eintrag is None or not mergequeue.ist_release(db, eintrag):
            return None
    return {"commit": commit, **sperre(commit)}


def festhalten(db, story, vorab):
    """In der Transaktion des fertigen Berichts: schreibt das Feld aus `vor_bericht`. Ohne Feld (keine Release-Story, kein Commit in organisation) nichts."""
    if vorab is None:
        return
    db.execute("UPDATE eintraege SET sperre_einspielen = ? WHERE id = ?", (json.dumps(vorab, ensure_ascii=False, sort_keys=True), story))


def _berichtete(db, eintrag_id):
    """Stories mit fertigem Bericht (oder abgenommen) und berichtetem Stand im Produkt organisation in ihrer Runde, die `eintrag_id` sind oder unter ihm
    stehen (Story oder Feature des Kennzeichens), wie in `gesperrt`. [(Story, Commit)]. Liest nur."""
    zeilen = db.execute("SELECT e.id, b.commit_hash FROM eintraege e JOIN berichtsstaende b ON b.story = e.id AND b.runde = e.runde AND b.produkt = ? "
                        "WHERE e.ebene = 'story' AND e.status != 'verworfen' AND (e.bericht_fertig = 1 OR e.status = 'abgenommen') "
                        "AND (e.id = ? OR e.parent = ?) ORDER BY e.rowid", (PRODUKT, eintrag_id, eintrag_id)).fetchall()
    return [(z["id"], z["commit_hash"]) for z in zeilen if z["commit_hash"]]


def vor_kennzeichen(eintrag_id):
    """S-719 Nachbesserung (Befund 1): Außerhalb der Transaktion von `backlog.release_kennzeichnen` (release=true). Kommt das Kennzeichen erst nach dem
    fertigen Bericht, fehlte sonst das Feld, während `lage` den Hinweis zeigt. {Story: Feld} für jede Story aus `_berichtete`, deren Feld fehlt oder zu
    einem anderen Commit gehört; git je Commit höchstens einmal. Liest nur, ruft git."""
    with kern.lesen() as db:
        offen = [(story, commit) for story, commit in _berichtete(db, eintrag_id) if (feld(db, story) or {}).get("commit") != commit]
    je_commit, vorab = {}, {}
    for story, commit in offen:
        if commit not in je_commit:
            je_commit[commit] = sperre(commit)
        vorab[story] = {"commit": commit, **je_commit[commit]}
    return vorab


def nach_kennzeichen(db, vorab):
    """In der Transaktion von `backlog.release_kennzeichnen`, nach dem Setzen des Kennzeichens: schreibt die Felder aus `vor_kennzeichen`, nur wo die Story
    noch denselben Stand berichtet und ein Release ist. Liefert die Stories, deren Feld geschrieben wurde."""
    if not vorab:
        return []
    geschrieben = []
    for story, wert in vorab.items():
        eintrag = db.execute("SELECT id, parent FROM eintraege WHERE id = ?", (story,)).fetchone()
        if eintrag is None or not mergequeue.ist_release(db, eintrag):
            continue
        if (story, wert["commit"]) not in _berichtete(db, story):
            continue
        festhalten(db, story, wert)
        geschrieben.append(story)
    return geschrieben


def feld(db, story):
    """Das gespeicherte Feld der Story ({commit, sperre, grund}) oder None (nie gesetzt)."""
    zeile = db.execute("SELECT sperre_einspielen FROM eintraege WHERE id = ?", (story,)).fetchone()
    if zeile is None or not zeile["sperre_einspielen"]:
        return None
    return json.loads(zeile["sperre_einspielen"])


def im_laufenden_stand(commit):
    """S-719 Nachbesserung: Ist der Stand `commit` im laufenden Stand enthalten? Ja nur, wenn er im Gerüst liegt und Vorfahr des Gerüst-`HEAD` ist (oder HEAD
    selbst). Nein, wenn git es nicht sicher sagt. Dass das Gerüst laut Kette (`sicherung.update`) früher einmal auf ihm stand, reicht nicht: Nach einem
    Rückweg ist er nicht mehr enthalten, das Feld bleibt ja und `einspielen --vollmacht` verweigert weiter, also bleibt auch der Hinweis (k1 a, c, d)."""
    geruest = _geruest()
    if not isinstance(commit, str) or not SHA.fullmatch(commit) or not (geruest / ".git").exists() or not _vorhanden(geruest, commit):
        return False
    antwort = _git(geruest, "merge-base", "--is-ancestor", commit, "HEAD")
    return antwort is not None and antwort.returncode == 0


def gesperrt(stories=None):
    """{Story: Grund} je Release-Story aus `stories` (Kennungen; ohne Angabe die Release-Stories der Etappen laufender Planungen,
    `dashboard.release_der_etappen`) mit fertigem Bericht (oder abgenommen) und berichtetem Stand im Produkt organisation in ihrer Runde, die nur der Gründer
    einspielen kann; bei jedem Aufruf neu gegen den laufenden Stand gerechnet (k1 d). Verworfene zählen nicht. S-719 Nachbesserung: Ein im laufenden Stand
    enthaltener Stand (`im_laufenden_stand`, Vorfahr des Gerüst-`HEAD`) zählt nicht; ein laut Kette früher eingespielter, inzwischen zurückgerollter zählt.
    Ohne Story kein git. Liest nur, git nach dem Lesen der Datenbank, je Commit höchstens einmal."""
    if stories is None:
        import dashboard  # spät: dashboard importiert dieses Modul
        with kern.lesen() as db:
            stories = dashboard.release_der_etappen(db)
    stories = sorted(set(stories))
    if not stories:
        return {}
    with kern.lesen() as db:
        zeilen = db.execute("SELECT e.id, e.parent, b.commit_hash FROM eintraege e JOIN berichtsstaende b ON b.story = e.id AND b.runde = e.runde "
                            "AND b.produkt = ? WHERE e.ebene = 'story' AND e.status != 'verworfen' AND (e.bericht_fertig = 1 OR e.status = 'abgenommen') "
                            f"AND e.id IN ({', '.join('?' * len(stories))}) ORDER BY e.rowid", (PRODUKT, *stories)).fetchall()
        kandidaten = [(z["id"], z["commit_hash"]) for z in zeilen if mergequeue.ist_release(db, z)]
    if not kandidaten:
        return {}
    je_commit, aus = {}, {}
    for story, commit in kandidaten:
        if commit not in je_commit:
            je_commit[commit] = {"sperre": False, "grund": None} if im_laufenden_stand(commit) else sperre(commit)
        if je_commit[commit]["sperre"]:
            aus[story] = je_commit[commit]["grund"]
    return aus


def hinweis(story, grund):
    """„Einspielen nur durch den Gründer (S-n: <code>, <datei>, <schluessel>)“; leere Teile fallen weg."""
    teile = [grund.get("code") or "", grund.get("datei") or "", grund.get("schluessel") or ""]
    return f"{HINWEIS} ({story}: {', '.join(t for t in teile if t)})"
