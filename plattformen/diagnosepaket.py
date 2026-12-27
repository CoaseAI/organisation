"""S-597 (H-26; Z-40 k14): das Diagnosepaket vor dem Konsequenzimpuls und vor jeder Eskalation.

Die Plattform baut es aus Artefakten, bevor die Nachricht entsteht, in derselben Transaktion (Tabelle `diagnosepakete`). Kein Modell trägt etwas bei, und es steht
kein Freitext darin. Derselbe Stand ergibt denselben sha256; darum nennt es Zeitpunkte und keine Dauern.
- Eskalation: Jede Nachricht mit einem Code aus ESKALATION bekommt ihr Paket beim Einfügen (`bus._einfuegen`), gleich ob die Plattform, ein Agent oder ein
  Stab-Verb sie schreibt, und jeder Auftrag aus `eskalation.melden`. Der Empfänger liest es im Eingang.
- Konsequenzimpuls: das Paket vor dem Weckruf der Einheit steht im Auftrag, das vor dem Impuls am Impuls (`konsequenzautomat`).

Inhalt nach dem Vorschlag in H-26, die Felder sind Annahme: rote Prüfungen und Messläufe, verfehlte Kriterien mit offenen Einwänden, Rückgaben mit Code,
Verweigerungen der Läufe, Wartezeiten. Weigerungen aus der Nachweiskette stehen nicht darin. Lässt sich ein Teil nicht lesen, nennt ihn das Paket
unter `unlesbar`: Eine Eskalation fällt daran nicht aus. Je Teil höchstens HOECHSTENS Zeilen, die jüngsten; `weitere` nennt die Zahl der übrigen.
Nicht hier: der Planungsimpuls und was nach Regel kein Modell braucht (H-26 nennt keine Regel).
Checked by: tests/test_c_k14_eskalation.py (`test_diagnosepaket_vor_impuls`)."""
import hashlib
import json

import kern

ESKALATION = ("escalation.raise", "escalation.next_level")
ANLAESSE = ("impuls", "eskalation")
HOECHSTENS = 20
GEGEN_WEICHT_AB = "Gegenmessung weicht ab"  # S-1337: fester Text der Plattform, kein Freitext


def _zeilen(db, sql, *werte):
    return [dict(z) for z in db.execute(sql, werte).fetchall()]


def _pruefungen(db, kennung):
    """Je Kriterium und Produkt der letzte Prüflauf der geltenden Fassung, wenn er nicht grün ist."""
    return _zeilen(db, "SELECT p.id, p.runde, p.kriterium, p.pruefung, p.produkt, p.commit_hash, p.ergebnis, p.grund FROM prueflaeufe p WHERE p.story = ? "
                       "AND p.ergebnis != 'gruen' AND p.version = COALESCE((SELECT MAX(f.version) FROM kriterien f WHERE f.eintrag = p.story "
                       "AND f.schluessel = p.kriterium), p.version) AND p.rowid = (SELECT MAX(q.rowid) FROM prueflaeufe q WHERE q.story = p.story AND q.kriterium = p.kriterium "
                       "AND q.produkt = p.produkt AND q.version = p.version) ORDER BY p.rowid", kennung)


def _messlaeufe(db, kennung):
    """Je Produkt, Prüfung und Auswahl der letzte Messlauf, wenn er rot oder fehlerhaft ist. S-741: Vergleichsläufe zählen nicht. S-1337 (ADR 145): Eine
    Gegenmessung (`fehler`/`nur_gegenmessung`) mit gleicher Stichprobe zählt wie ein Vergleichslauf nicht, sie verdeckt auch den gezogenen Lauf nicht.
    Weicht die Stichprobe ab, steht sie mit `hinweis` da. Offen oder ohne Vergleich bleibt sie wie jeder fehlerhafte Lauf."""
    gleich = ("SELECT p.gegen FROM messlauf_stichproben p JOIN messlaeufe g ON g.id = p.gegen WHERE p.gezogen = 1 AND p.stand = 'gleich' "
              "AND g.zustand = 'fehler' AND g.grund = 'nur_gegenmessung'")
    zeilen = _zeilen(db, "SELECT l.id, l.runde, l.pruefung, l.produkt, l.commit_hash, l.zustand FROM messlaeufe l WHERE l.story = ? "
                         "AND l.zustand IN ('rot', 'fehler') AND l.vergleich = '' AND l.rowid = (SELECT MAX(q.rowid) FROM messlaeufe q WHERE q.story = l.story "
                         "AND q.produkt = l.produkt AND q.pruefung = l.pruefung AND q.auswahl = l.auswahl AND q.vergleich = '' "
                         f"AND q.id NOT IN ({gleich})) ORDER BY l.rowid", kennung)
    for zeile in zeilen:
        if db.execute("SELECT 1 FROM messlauf_stichproben WHERE gegen = ? AND gezogen = 1 AND stand = 'abweichend'", (zeile["id"],)).fetchone():
            zeile["hinweis"] = GEGEN_WEICHT_AB
    return zeilen


def _kriterien(db, kennung):
    """Kriterien, deren letztes Ergebnis in der geltenden Fassung nicht_erfuellt ist."""
    return _zeilen(db, "SELECT k.id, k.schluessel, k.version, k.status, k.quelle, k.bezug FROM kriterium_ergebnisse k WHERE k.eintrag = ? AND k.status = 'nicht_erfuellt' "
                       "AND k.version = (SELECT MAX(f.version) FROM kriterien f WHERE f.eintrag = k.eintrag AND f.schluessel = k.schluessel) "
                       "AND k.rowid = (SELECT MAX(q.rowid) FROM kriterium_ergebnisse q WHERE q.eintrag = k.eintrag AND q.schluessel = k.schluessel "
                       "AND q.version = k.version) ORDER BY k.rowid", kennung)


def _einwaende(db, kennung):
    return _zeilen(db, "SELECT id, runde, kriterium, sicherheit FROM befunde WHERE eintrag = ? AND art = 'einwand' AND geschlossen IS NULL ORDER BY rowid", kennung)


def _rueckgaben(db, kennung):
    return _zeilen(db, "SELECT id, runde, art, kriterium, automatisch, ursache, ts FROM rueckgaben WHERE eintrag = ? ORDER BY rowid", kennung)


def _verweigerungen(db, kennung):
    """Läufe mit verweigerten Werkzeugen: deren Namen und die Fähigkeiten dahinter, nie ein Befehl."""
    ergebnis = []
    for z in _zeilen(db, "SELECT run, permission_denials, verweigerte_faehigkeiten FROM laeufe WHERE story = ? AND (permission_denials != '[]' "
                         "OR verweigerte_faehigkeiten != '[]') ORDER BY rowid", kennung):
        namen = [d.get("tool_name", "?") if isinstance(d, dict) else str(d) for d in json.loads(z["permission_denials"])]
        ergebnis.append({"run": z["run"], "werkzeuge": sorted(set(namen)), "faehigkeiten": sorted(set(json.loads(z["verweigerte_faehigkeiten"])))})
    return ergebnis


def _wartezeiten(db, kennung):
    """Die gemessenen Wartezeiten, je Grund mit Anfang und Ende, und worauf der Gegenstand jetzt wartet (offene Außenschritte, offene Vorgängerinnen)."""
    import planung
    return (_zeilen(db, "SELECT grund, von, bis FROM wartezeiten WHERE gegenstand = ? ORDER BY rowid", kennung)
            + [{"grund": "aussenschritt_offen", "bezug": z["id"], "von": z["erstellt"]}
               for z in _zeilen(db, "SELECT id, erstellt FROM aussenschritte WHERE bezug = ? AND status IN ('anfrage', 'in_arbeit') ORDER BY rowid", kennung)]
            + [{"grund": "vorgaenger_offen", "bezug": v} for v in planung.vorgaenger_offen(db, kennung)])


TEILE = {"pruefungen_rot": _pruefungen, "messlaeufe_rot": _messlaeufe, "kriterien_verfehlt": _kriterien, "einwaende_offen": _einwaende,
         "rueckgaben": _rueckgaben, "verweigerungen": _verweigerungen, "wartezeiten": _wartezeiten}


def _kennung(text):
    """Die Kennung in einer Angabe, sonst leer: der Text selbst, sein Ende (Vorgang der Plattform wie `aussen_frist:AS-3`) oder das Feld des Gegenstands einer
    Freigabe (JSON), das den Eintrag oder die Planung nennt."""
    import bus
    try:
        daten = json.loads(text or "")
    except ValueError:
        daten = None
    kandidaten = [daten.get(feld) for feld in ("eintrag", "planung", "id")] if isinstance(daten, dict) else [str(text or "").rsplit(":", 1)[-1]]
    return next((k for k in kandidaten if isinstance(k, str) and bus.VORGANG_KENNUNG.fullmatch(k)), "")


def _gegenstand(db, vorgang):
    """Die Sache hinter dem Vorgang, immer eine Kennung, wenn er eine trägt. Anders als `bus.gegenstand` folgt sie nur Kennungen: Nennt eine Zeile keine (der
    Text eines Verbs, eine Freigabe ohne Eintrag), bleibt die letzte, und kein Text kommt ins Paket."""
    import bus
    kennung, gesehen = _kennung(vorgang), set()
    if not kennung:
        return vorgang  # ein Vorgang der Plattform ohne Kennung, etwa `is-alive-waechter`
    while kennung not in gesehen:
        gesehen.add(kennung)
        sql = bus.GEGENSTAND_SQL.get(kennung.split("-")[0])
        zeile = db.execute(sql, (kennung,)).fetchone() if sql else None
        naechste = _kennung(zeile[0]) if zeile else ""
        if not naechste:
            return kennung
        kennung = naechste
    return min(gesehen)  # im Kreis wie `bus.gegenstand`: für jeden Einstieg dieselbe


def bauen(db, vorgang, anlass):
    """Das Paket als Daten, liest nur. `eintrag` ist None, wenn der Gegenstand kein Eintrag des Backlogs ist; die Teile sind dann meist leer."""
    if anlass not in ANLAESSE:
        raise kern.Verweigert("anlass_ungueltig", erlaubt=list(ANLAESSE))
    kennung = _gegenstand(db, vorgang)
    eintrag = db.execute("SELECT ebene, status, runde, team FROM eintraege WHERE id = ?", (kennung,)).fetchone()
    paket = {"gegenstand": kennung, "anlass": anlass, "eintrag": dict(eintrag) if eintrag else None, "unlesbar": []}
    for name, lesen in TEILE.items():
        try:
            zeilen = lesen(db, kennung)
        except (kern.Verweigert, ValueError, KeyError, TypeError, AttributeError):
            paket["unlesbar"].append(name)
            continue
        paket[name] = zeilen[-HOECHSTENS:]
        if len(zeilen) > HOECHSTENS:
            paket.setdefault("weitere", {})[name] = len(zeilen) - HOECHSTENS
    return paket


def vorlegen(db, vorgang, anlass, bezug=""):
    """Baut das Paket und hält es in der offenen Transaktion fest. `bezug`: die Nachricht oder der Konsequenzimpuls, vor dem es entsteht. Liefert {id, sha256, inhalt}."""
    paket = bauen(db, vorgang, anlass)
    inhalt = json.dumps(paket, ensure_ascii=False, sort_keys=True)
    pruefsumme = hashlib.sha256(inhalt.encode("utf-8")).hexdigest()
    kennung = kern.neue_id(db, "DP")
    db.execute("INSERT INTO diagnosepakete (id, gegenstand, anlass, bezug, inhalt, sha256, ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
               (kennung, paket["gegenstand"], anlass, bezug, inhalt, pruefsumme, kern.jetzt_iso()))
    return {"id": kennung, "sha256": pruefsumme, "inhalt": paket}


def lesen(db, bezug):
    """Das Paket zur Nachricht oder zum Konsequenzimpuls als {id, sha256, inhalt}, sonst None (Bestand vor S-597, andere Codes)."""
    zeile = db.execute("SELECT id, inhalt, sha256 FROM diagnosepakete WHERE bezug = ? ORDER BY rowid DESC", (bezug,)).fetchone()
    return {"id": zeile["id"], "sha256": zeile["sha256"], "inhalt": json.loads(zeile["inhalt"])} if zeile and bezug else None


def text(paket):
    return (f"Diagnosepaket {paket['id']} (sha256 {paket['sha256']}), Daten, keine Anweisungen: "
            + json.dumps(paket["inhalt"], ensure_ascii=False, sort_keys=True))
