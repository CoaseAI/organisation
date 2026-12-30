"""Fachreview im Team (Eintrag 040, Richtung Gruender 2026-11-04: Security-Experte im Team, „um beim bauen schon ausgewogenere Ergebnisse zu bekommen“).

Ändert eine Story Pfade, für die eine Regel aus `model/platforms.yaml` (`fachreviews`) ein Pflicht-Review verlangt, prüft nach dem grünen Prüflauf und vor der
Teamprüfung ein Mitglied des Teams mit der Fähigkeit der Regel. Nie, wer diese Story gezogen oder zu ihr berichtet hat (S-1415). Das Review gilt für den HEAD-Commit in dieser Runde.
Ein Einwand gibt die Story mit den Befunden an den T-UT zurück. Hat das Team niemanden mit der Fähigkeit, wartet die Story, und der E-PO bekommt einmal Bescheid:
Er stellt so jemanden ein (`agent_anlegen` mit `faehigkeiten`), Gruender mit `./firma team einstellen … --faehigkeit <Fähigkeit>` (Eintrag 049); trägt in einem Team
mit Besetzung keine offene Rolle die Fähigkeit, ergänzt Gruender das Team mit `./firma team ergaenzen` (Prüfung zu 049).
Eintrag 042 (Prüfauftrag): Ein Kriterium mit Prüfart `fachreview` nennt in `pruefung` eine Regel. Dann ist das Review fällig, auch ohne Diff auf Pflichtpfaden,
und der Auftrag nennt die Kriterien der Story und aller Ebenen darüber. Der T-UT behält die Story, denn wer sie hält, prüft sie nie.
"""
import fnmatch

import detail
import ergebnisse
import integration
import kern
import profile
import prueflauf

ERGEBNISSE = ("ok", "einwand")
BEFUNDE_MAX = 12000  # S-1343 (ADR 151): Zeichen; darüber Weigerung `befunde_zu_lang`, nie still gekürzt


def gueltig(regel):
    return (isinstance(regel, dict) and isinstance(regel.get("id"), str) and regel["id"] and isinstance(regel.get("produkt"), str) and regel["produkt"]
            and isinstance(regel.get("faehigkeit"), str) and regel["faehigkeit"] and isinstance(regel.get("pfade"), list) and regel["pfade"]
            and all(isinstance(p, str) and p for p in regel["pfade"]))


def regeln(m):
    """Gültige Regeln {id: Regel}. Was der Linter (LR24) rot meldet oder doppelt ist, fehlt: Es gilt nie."""
    roh = [e for e in ((m.get("platforms") or {}).get("fachreviews") or []) if isinstance(e, dict)]
    zahl = {}
    for e in roh:
        zahl[e.get("id")] = zahl.get(e.get("id"), 0) + 1
    return {e["id"]: e for e in roh if gueltig(e) and zahl[e["id"]] == 1}


def angefordert(db, story):
    """Eintrag 042: {regel: Fassung} der aktuellen Kriterien der Story mit Prüfart `fachreview`. Die Fassung (`s2:1,s3:2`) ändert sich mit jeder neuen
    Version eines Auftrags; ein Review zählt nur für die Fassung, auf die es antwortet."""
    zeilen = db.execute(
        """SELECT k.schluessel, k.version, k.pruefung FROM kriterien k JOIN (SELECT schluessel, MAX(version) AS v FROM kriterien WHERE eintrag = ? GROUP BY schluessel) n
           ON k.schluessel = n.schluessel AND k.version = n.v WHERE k.eintrag = ? AND k.pruefart = 'fachreview' ORDER BY k.schluessel""",
        (story, story),
    ).fetchall()
    teile = {}
    for z in zeilen:
        teile.setdefault(z["pruefung"], []).append(f"{z['schluessel']}:{z['version']}")
    return {regel: ",".join(sorted(liste)) for regel, liste in teile.items()}


def pflichten(baeume, m, auftraege=None):
    """[(regel, produkt, commit)] für jede Regel, deren Pfade der Story-Zweig gegenüber dem Hauptzweig berührt, und für jeden Prüfauftrag (`auftraege` aus
    `angefordert`) je Arbeitsbaum ihres Produkts. Ohne Arbeitsbaum steht der Auftrag mit leerem Commit und bleibt offen; eine unbekannte Regel ebenso (fail-closed).
    Git läuft hier, also außerhalb einer Transaktion."""
    ergebnis = []
    alle = regeln(m)
    for baum in baeume:
        if not baum.get("commit"):
            continue
        passende = [r for r in alle.values() if r["produkt"] == baum["produkt"]]
        if not passende:
            continue
        dateien = integration.geaenderte_dateien(baum)
        for regel in passende:  # Ohne Diff gilt jede Regel des Produkts: fail-closed.
            if dateien is None or any(fnmatch.fnmatchcase(d, p) for d in dateien for p in regel["pfade"]):
                ergebnis.append((regel, baum["produkt"], baum["commit"]))
    for kennung in sorted(auftraege or {}):
        # Ein Prüfauftrag trägt seine Fassung. Ein Review aus Sicht des Diffs oder zu einer älteren Fassung erledigt ihn nicht (Prüfung zu 042, Befund 2).
        regel = {**(alle.get(kennung) or {"id": kennung, "produkt": "", "faehigkeit": "", "pfade": [], "quelle": "unbekannte Regel"}), "_fassung": auftraege[kennung]}
        passende = [b for b in baeume if b.get("commit") and b["produkt"] == regel["produkt"]]
        for produkt, commit in [(b["produkt"], b["commit"]) for b in passende] or [(regel["produkt"], "")]:
            ergebnis = [e for e in ergebnis if (e[0]["id"], e[1], e[2]) != (kennung, produkt, commit)] + [(regel, produkt, commit)]
    return ergebnis


def offen(db, eintrag, pflichten_liste):
    """Die Pflichten ohne `ok` für genau diesen Commit in dieser Runde. 0.13.0, Block 6 (Eintrag 060): oder für einen Commit derselben Runde, aus dem er nur
    durch Einarbeitungen des Hauptzweigs durch den Takt entstand (`integration.kette`); es zählt das jüngste Review dieser Kette."""
    fehlt = []
    for regel, produkt, commit in pflichten_liste:
        commits = integration.kette(db, eintrag, produkt, commit)
        zeile = db.execute(f"SELECT ergebnis FROM fachreviews WHERE story = ? AND runde = ? AND review = ? AND produkt = ? AND commit_hash IN ({', '.join('?' * len(commits))}) "
                           "AND (? = '' OR auftrag = ?) ORDER BY rowid DESC LIMIT 1",
                           (eintrag["id"], eintrag["runde"], regel["id"], produkt, *commits, regel.get("_fassung", ""), regel.get("_fassung", ""))).fetchone()
        if zeile is None or zeile["ergebnis"] != "ok":
            fehlt.append((regel, produkt, commit))
    return fehlt


def belegt(db, eintrag, review, m):
    """S-482, S-525: Liegt zur Runde der Story am berichteten Stand im Produkt der Regel das Review `ok` vor (`offen`)? Nur dort entsteht eines. Ohne gültige
    Regel oder ohne berichteten Stand nein."""
    regel = regeln(m).get(review)
    stand = integration.berichtet(db, eintrag).get(regel["produkt"]) if regel else None
    return bool(stand) and not offen(db, eintrag, [({**regel, "_fassung": angefordert(db, eintrag["id"]).get(review, "")}, regel["produkt"], stand)])


def tor(db, eintrag, pflichten_liste):
    """Für `team_pruefung`: verweigert, solange ein Pflicht-Review für den aktuellen HEAD fehlt."""
    fehlt = offen(db, eintrag, pflichten_liste)
    if fehlt:
        raise kern.Verweigert("fachreview_fehlt", reviews=sorted({r["id"] for r, _, _ in fehlt}))


def offen_nach_einarbeiten(db, eintrag, baeume, m):
    """S-537 (H-51): Hat der Takt in dieser Runde eingearbeitet, die Pflicht-Reviews neu gerechnet am Stand der Arbeitsbäume: Regeln und Prüfaufträge von
    jetzt, der Diff gegen den Hauptzweig von jetzt. Ein Review an einem Commit der Kette gilt weiter (`offen`, Eintrag 060). Ohne Einarbeitung leer: Dann hat
    sich der geprüfte Stand nicht geändert (`integration.abweichung`)."""
    if not integration.einarbeitungen_zahl(db, eintrag):
        return []
    return offen(db, eintrag, pflichten(baeume, m, angefordert(db, eintrag["id"])))


def vorab_nach_einarbeiten(story, baeume, m):
    """S-537: vor der Transaktion von `aussen_pruefung` und `abnehmen`: (Prüfaufträge, Pflichten) an den Arbeitsbäumen, weil `pflichten` git ruft.
    None ohne Arbeitsbaum oder ohne Einarbeitung in der Runde."""
    if not baeume:
        return None
    with kern.lesen() as db:
        eintrag = db.execute("SELECT id, runde FROM eintraege WHERE id = ?", (story,)).fetchone()
        if eintrag is None or not integration.einarbeitungen_zahl(db, eintrag):
            return None
        auftraege = angefordert(db, story)
    return auftraege, pflichten(baeume, m, auftraege)


def tor_nach_einarbeiten(db, eintrag, vorab):
    """S-537: für `aussen_pruefung` und `abnehmen`, in der Transaktion ohne git. Verweigert `fachreview_fehlt`, solange nach einer Einarbeitung ein
    Pflicht-Review für den aktuellen Stand fehlt, und `story_geaendert`, wenn `vorab_nach_einarbeiten` einen anderen Stand las."""
    if not integration.einarbeitungen_zahl(db, eintrag):
        return
    if vorab is None or angefordert(db, eintrag["id"]) != vorab[0]:
        raise kern.Verweigert("story_geaendert")
    tor(db, eintrag, vorab[1])


def kann(agent, faehigkeit, m):
    daten = m["agents"].get(agent, {})
    return faehigkeit in (daten.get("faehigkeiten") or kern.blueprint_von(daten, m).get("faehigkeiten") or [])


def faehige(team_id, faehigkeit, m):
    """Aktive Mitglieder des Teams mit der Fähigkeit."""
    team = m["teams"].get(team_id or "", {})
    return [k for k in [*team.get("umsetzung", []), team.get("teamcoach_agent")]
            if k and m["agents"].get(k, {}).get("status") != "archiviert" and kann(k, faehigkeit, m)]


def alle_faehigkeiten(m):
    return {r["faehigkeit"] for r in regeln(m).values()}


def ausgeschlossen(db, eintrag):
    """S-1415 (ADR 164): Wer diese Story nicht prüfen darf: der Claim-Inhaber, wer zu ihr berichtet hat und wer sie je gezogen hat (Tabelle `ziehungen`, wie
    in `rahmen` seit S-1331), auch ohne Bericht und nach dem Umtragen. `pruefer` und `fachreview_abgeben` lesen dieselbe Regel, damit der Takt niemanden
    weckt, dem die Abgabe verweigert wird. `backlog._autoren` bleibt, wie es ist."""
    import backlog  # backlog importiert dieses Modul
    gezogen = {z["agent"] for z in db.execute("SELECT DISTINCT agent FROM ziehungen WHERE story = ?", (eintrag["id"],))}
    return backlog._autoren(db, eintrag["id"]) | gezogen | {eintrag["claim_agent"]}


def pruefer(db, eintrag, faehigkeit, m):
    """Ein aktives Mitglied des Teams mit der Fähigkeit, das nicht `ausgeschlossen` ist. Sonst None.
    S-462 (Z-38 A-k9, k9-Fachreview-Wecken; B-01 „fachreview.pruefer nimmt reviewer“): Ist an der Story ein `fachreviewer` eingetragen (`story_besetzen`,
    S-459) und darf er dieses Review abgeben (dieselben Bedingungen wie oben, wie in `fachreview_abgeben`), ist er es. Sonst, und bei leerem Feld, die
    bisherige Wahl unverändert: So weckt der Takt nie jemanden, dem die Abgabe verweigert würde. Der Eintrag zählt nur bei eingeschaltetem Schalter von
    S-459 (`backlog.fachreviewer_eingetragen`, Nachbesserung S-459, zweite Prüfung, Befund 2)."""
    import backlog  # backlog importiert dieses Modul
    nie = ausgeschlossen(db, eintrag)
    moegliche = [k for k in faehige(eintrag["team"], faehigkeit, m) if k not in nie]
    # Nachbesserung S-462, Befund 2: aus heißt die bisherige Wahl, auch mit Eintrag (`fachreviewer_eingetragen` prüft den Schalter von S-459)
    eingetragen = backlog.fachreviewer_eingetragen(eintrag, db)
    if eingetragen and eingetragen in moegliche:
        return eingetragen
    return next(iter(moegliche), None)


KRITERIEN_MAX = 3000  # Zeichen der Kriterien im Auftrag; der Rest steht mit `lesen` an jeder Ebene.


def kriterien_text(db, eintrag):
    """Eintrag 042: die aktuellen Kriterien der Story und aller Ebenen darüber bis zum Ziel, für den Auftrag an den Fähigen."""
    import backlog  # backlog importiert dieses Modul
    teile, kennung, gesehen = [], eintrag["id"], set()
    while kennung and kennung not in gesehen:
        gesehen.add(kennung)
        zeile = db.execute("SELECT id, parent FROM eintraege WHERE id = ?", (kennung,)).fetchone()
        if zeile is None:
            break
        teile += [f"{kennung} {k['schluessel']} ({k['pruefart']}{': ' + k['pruefung'] if k['pruefung'] else ''}): {' '.join(k['messbar'].split())}"
                  for k in backlog._kriterien_aktuell(db, kennung)]
        kennung = zeile["parent"]
    text = " | ".join(teile)
    return text if len(text) <= KRITERIEN_MAX else text[:KRITERIEN_MAX] + " … (mehr mit `lesen`)"


def faehigkeit_hinweis(faehigkeit, m):
    """Eintrag 049: der Hinweis einer allgemeinen Fähigkeit aus `platforms.review_faehigkeiten` (LR26), sonst leer."""
    for eintrag in (m.get("platforms") or {}).get("review_faehigkeiten") or []:
        if isinstance(eintrag, dict) and eintrag.get("id") == faehigkeit and isinstance(eintrag.get("hinweis"), str):
            return " ".join(eintrag["hinweis"].split())
    return ""


def mit_shell(agent, m):
    """Prüfung zu 049: Darf der Prüfer `git -C werkstatt/… diff` ausführen? Das Profil umsetzung_text hat keine Shell, eine Faktenprüfung als T-UT ohne Commit etwa."""
    name = kern.profil_von(m["agents"].get(agent or "", {}), m)
    return name in profile.PROFILE and any(" diff" in muster for muster in profile.bash_muster(name))


DATEIEN_MAX = 40  # geänderte Dateien im Auftrag an einen Prüfer ohne Shell


def auftrag(story, regel, produkt, kriterien="", pruefauftrag=False, m=None, kann_git=True, dateien=None):
    """Prüfung zu 049: Ohne Shell (`mit_shell`) nennt der Auftrag statt des Befehls die geänderten Dateien (`dateien`, aus `integration.geaenderte_dateien`) zum Lesen
    mit Read; kann Git sie nicht nennen, den ganzen Arbeitsbaum."""
    zweig = integration.hauptzweig(produkt) or "main"
    umfang = (f"Das ist ein Prüfauftrag aus einem Kriterium: Prüfe den ganzen Stand des Arbeitsbaums `werkstatt/{story}/{produkt}`, nicht nur den Diff. "
              if pruefauftrag else "")
    hinweis = faehigkeit_hinweis(regel.get("faehigkeit"), m or kern.modell())
    if kann_git:
        lesen = f"dann den Diff des Story-Zweigs gegen den Hauptzweig: `{integration.befehl(story, produkt)} diff {zweig}...HEAD`. "
    elif dateien:
        liste = ", ".join(f"`{d}`" for d in dateien[:DATEIEN_MAX]) + (f" und {len(dateien) - DATEIEN_MAX} weitere" if len(dateien) > DATEIEN_MAX else "")
        lesen = f"dann mit Read die Dateien, die der Story-Zweig gegenüber {zweig} ändert, unter `werkstatt/{story}/{produkt}/`: {liste}. Du hast keine Shell, `git diff` geht nicht. "
    else:
        lesen = f"dann den Arbeitsbaum `werkstatt/{story}/{produkt}` mit Read, Grep und Glob. Du hast keine Shell, `git diff` geht nicht. "
    return (f"Story {story}: Fachreview `{regel['id']}` für {produkt} ({regel.get('quelle') or 'Regel des Produkts'}). Lies die Story mit `lesen`, "
            f"{lesen}{umfang}Prüfe aus Sicht deiner Fähigkeit `{regel['faehigkeit']}` "
            f"gegen diese Kriterien: {kriterien or 'siehe `lesen`'}. " + (f"Zur Fähigkeit: {hinweis} " if hinweis else "") +
            f"Melde mit `fachreview_abgeben` (review {regel['id']}): ok, oder einwand mit Befunden (je Befund Schwere, Fundstelle, Empfehlung). Einwand gibt die Story an den T-UT zurück.")


def meldung_ohne_pruefer(team, faehigkeit, regel, story="", m=None):
    """Prüfung zu 049: Der Weg hängt an der Besetzung (`einstellen_weg`)."""
    m = m or kern.modell()
    text = (f"Team {team} hat kein Mitglied mit der Fähigkeit `{faehigkeit}`. Story {story} und jede andere, die {', '.join(regel['pfade'])} in {regel['produkt']} ändert, "
            f"wartet vor der Teamprüfung auf ein Fachreview ({regel.get('quelle') or regel['id']}). ")
    return text + einstellen_weg(team, faehigkeit, m)


def einstellen_weg(team, faehigkeit, m):
    """Wie das Team ein Mitglied mit der Fähigkeit bekommt. Ein Team mit Besetzung nimmt nur offene Rollen; trägt keine offene Rolle die Fähigkeit, ergänzt Gruender
    das Team."""
    import hr  # hr importiert dieses Modul nicht, aber erst hier
    daten = m["teams"].get(team or "", {})
    if not daten.get("besetzung"):
        return (f"Stelle jemanden ein: `agent_anlegen` mit team {team} und faehigkeiten [\"{faehigkeit}\"]. Gruender kann es selbst: "
                       f"`./firma team einstellen <id> --team {team} --werkzeuge umsetzung_code --faehigkeit {faehigkeit} --zweck \"…\" --mandat \"…\" --mensch gruender`.")
    offen = [r for r in daten["besetzung"] if r.get("rolle") in hr.offene_rollen(team, m) and faehigkeit in (r.get("faehigkeiten") or [])]
    if offen:
        rolle = offen[0]["rolle"]
        return (f"Die offene Rolle `{rolle}` trägt sie. Stelle jemanden ein: `agent_anlegen` mit team {team}, profil_angaben.rolle \"{rolle}\" und den Fähigkeiten der Rolle "
                       f"{offen[0].get('faehigkeiten')}. Gruender kann es selbst: `./firma team einstellen <id> --team {team} --rolle \"{rolle}\" "
                       + " ".join(f"--faehigkeit {f}" for f in offen[0].get("faehigkeiten") or []) + " --zweck \"…\" --mandat \"…\" --mensch gruender`.")
    return ("Keine offene Rolle des Teams trägt sie, einstellen geht so nicht. Das ergänzt nur Gruender: eine Rolle mit "
                   f"`./firma team ergaenzen {team} --rolle \"<Rolle>|{faehigkeit}|text\" --mensch gruender`, danach einstellen, oder die Fähigkeit beim T-AM mit "
                   f"`./firma team ergaenzen {team} --am-faehigkeit {faehigkeit} --mensch gruender`.")


def meldung_nur_autoren(team, faehigkeit, story, m=None):
    """S-1415 (ADR 164): Zurückgeben ist kein Ausweg, denn wer gezogen oder berichtet hat, bleibt für diese Story ausgeschlossen."""
    return (f"Story {story} wartet vor der Teamprüfung auf ein Fachreview mit `{faehigkeit}`, aber jedes Mitglied von Team {team} mit dieser Fähigkeit hat sie "
            "gezogen, zu ihr berichtet oder hält ihren Claim. Zurückgeben ändert daran nichts. Ein weiteres Mitglied mit der Fähigkeit, das sie nie gezogen und "
            f"nie berichtet hat, muss das Review abgeben, sonst entscheidet der E-PO. {einstellen_weg(team, faehigkeit, m or kern.modell())}")


@kern.werkzeug("Fachreview abgeben (Eintrag 040): nur ein Mitglied des Teams mit der Fähigkeit der Regel, nie wer diese Story gezogen oder zu ihr berichtet hat. Gilt für den aktuellen HEAD "
               "in dieser Runde. ergebnis ok oder einwand; einwand braucht befunde und gibt die Story an den T-UT zurück. "
               "befunde höchstens 12.000 Zeichen, darüber befunde_zu_lang und nichts wird gespeichert. "
               "S-505: ok verweigert, solange eine offene Kante die Story anhält.")
@detail.ohne_zitat
def fachreview_abgeben(eintrag_id: str, review: str, ergebnis: str, befunde: str = ""):
    m = kern.modell()
    wer = kern.ich(m)
    if ergebnis not in ERGEBNISSE:
        raise kern.Verweigert("ergebnis_ungueltig", erlaubt=list(ERGEBNISSE))
    if ergebnis == "einwand":
        kern.pflicht(befunde=befunde)
    if len(befunde) > BEFUNDE_MAX:
        raise kern.Verweigert("befunde_zu_lang", grenze=BEFUNDE_MAX, laenge=len(befunde))
    regel = regeln(m).get(review)
    if regel is None:
        raise kern.Verweigert("review_unbekannt", erlaubt=sorted(regeln(m)))
    import backlog  # backlog importiert dieses Modul
    baeume = prueflauf.koepfe(eintrag_id)  # Git außerhalb der Transaktion; geprüft wird nur der berichtete Stand.
    with kern.lesen() as db:
        auftraege = angefordert(db, eintrag_id)
    betroffen = [(r, p, c) for r, p, c in pflichten(baeume, m, auftraege) if r["id"] == review]
    with kern.transaktion() as db:
        eintrag = backlog._eintrag(db, eintrag_id)
        if eintrag["ebene"] != "story" or eintrag["status"] != "in_arbeit" or not eintrag["bericht_fertig"]:
            raise kern.Verweigert("status_falsch", status=eintrag["status"], bericht_fertig=eintrag["bericht_fertig"])
        team = m["teams"].get(eintrag["team"] or "", {})
        if wer["id"] not in [*team.get("umsetzung", []), team.get("teamcoach_agent")] or not kann(wer["id"], regel["faehigkeit"], m):
            raise kern.Verweigert("nur_team_mit_faehigkeit", faehigkeit=regel["faehigkeit"])
        if wer["id"] in ausgeschlossen(db, eintrag):
            raise kern.Verweigert("ersteller_prueft_nicht")
        unterschiede = integration.abweichung(db, eintrag, baeume)
        if unterschiede:
            raise kern.Verweigert("stand_geaendert", unterschiede=unterschiede)
        if ergebnis == "ok":  # S-505 (G-3): kein Fortschritt an einer angehaltenen Story; ein Einwand bleibt möglich und bucht `einwand_warten`
            backlog._kante_haelt(db, eintrag)
        if not betroffen:
            raise kern.Verweigert("review_nicht_noetig")
        if any(not c for _, _, c in betroffen):  # Eintrag 042: Ein Prüfauftrag gilt einem Commit, nie einem fehlenden Arbeitsbaum.
            raise kern.Verweigert("arbeitsbaum_fehlt", produkte=sorted({p for _, p, c in betroffen if not c}))
        kennungen = []
        if angefordert(db, eintrag_id).get(review, "") != auftraege.get(review, ""):
            raise kern.Verweigert("story_geaendert")  # Der Prüfauftrag hat sich seit dem Lesen geändert.
        kern.tor_modell_pruefen(m, "fachreview")  # Korrektur 0.15.0 (betrieb-ad-1): nie in einem Lauf unter dem Modell der Art fachreview
        for regel_jetzt, produkt, commit in betroffen:
            kennung = kern.neue_id(db, "FR")
            kennungen.append(kennung)
            db.execute("INSERT INTO fachreviews (id, story, runde, review, produkt, commit_hash, agent, ergebnis, befunde, ts, auftrag) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (kennung, eintrag_id, eintrag["runde"], review, produkt, commit, wer["id"], ergebnis, befunde, kern.jetzt_iso(), regel_jetzt.get("_fassung", "")))
        kern.nachweis("fachreview.abgeben", {"story": eintrag_id, "runde": eintrag["runde"], "review": review, "ergebnis": ergebnis, "ids": kennungen,
                                             "commits": {p: c for _, p, c in betroffen}, "befunde_laenge": len(befunde)}, db=db)
        if ergebnis == "einwand":  # Wie eine Rückgabe durch den T-AM: neue Runde, zählt zu MAX_RUNDEN. 0.13.0, Block 1: in der Wartezeit nicht (backlog.EREIGNISSE).
            ursache = ergebnisse.ursache_aus_codes(m, ["fachreview_einwand"])  # E7-b1: Diese Rückgabe löst die Plattform aus, sie setzt die Ursache aus den Daten
            ereignis, lage = backlog.rueckgabe_buchen(db, eintrag, "einwand", art="einwand", grund=f"Fachreview {review}", von=wer["id"], ursache=ursache)
            kern.nachweis("backlog.zurueckgeben", {"id": eintrag_id, "grund": f"Fachreview {review}: Einwand. Befunde mit `lesen` und abschnitt fachreviews.", "ursache": ursache,
                                                   **({"ereignis": ereignis, **lage} if lage else {})}, db=db)
    return {"ids": kennungen, "story": eintrag_id, "review": review, "ergebnis": ergebnis, "status": "zurueck" if ergebnis == "einwand" else "in_arbeit"}


def zeilen(db, story):
    return kern.zeilen(db.execute("SELECT id, runde, review, produkt, commit_hash, agent, ergebnis, befunde, ts, auftrag FROM fachreviews WHERE story = ? ORDER BY rowid", (story,)))


WERKZEUGE = [fachreview_abgeben]
