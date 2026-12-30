"""0.15.0, Baustein c: Zählregeln nach dem grünen Prüflauf (Spec C2). Der Takt ruft `nach_prueflauf` im Hauptthread nach einem Prüflauf mit DECIDED.
Vertrag: Diese Funktion startet nie einen Lauf, schreibt Ergebnisse nur über `ergebnisse.ergebnis_schreiben` (Quelle zaehlung) und gibt eine Story bei
einem nicht erfüllten Zählergebnis über `prueflauf._zurueckgeben(..., art="zaehlung", kriterium=<Schlüssel>)` zurück. Fehler hier halten den Takt nicht an.

Messvorschrift (Spalte `kriterien.messung`, Spec C2, V2 schmal): JSON `{"regel": …, "quelle": …, "soll": {"op": "==|<=|>=", "wert": n}}`, nur bei Prüfart zahl.
Die Regel ist ein Name aus ZAEHLREGELN, nie ein Befehl (wie benannte Prüfungen, Eintrag 039). Die Form steht vor der Umsetzung fest: Das Kriterium ist ab
der Teamprüfung gesperrt (`backlog.KRITERIUM_AENDERBAR`), ändern geht nur über einen Antrag, und eine geänderte oder entfernte Form ist dort ersetzen.
- `tests_gezaehlt`: quelle `<prüfung>:<zahl>`, zahl aus ZAHLEN. Gezählt wird aus der Ausgabe des Prüflaufs dieser benannten Prüfung am berichteten Commit
  (`prueflaeufe.ausgabe`, das bereinigte Ende), Summe von unittest oder pytest. Ohne erkennbare Summe gibt es kein Ergebnis, nie erfüllt.
- `dateien_vorhanden`: quelle `<produkt>:<pfad>[,<pfad>…]`. Gezählt wird, wie viele der Pfade im berichteten Commit des Produkts stehen (`git ls-tree`
  der Plattform über `prueflauf._git`, also mit geprüfter Git-Konfiguration). Ohne Arbeitsbaum oder bei einem Fehler von git gibt es kein Ergebnis.
Diff-Regeln (geaendert_ausserhalb, geloescht, umbenannt) gibt es in 0.15.0 nicht (OPL).
"""
import fnmatch
import json
import os
import re
import subprocess
import unicodedata

import ergebnisse
import kern

ZAEHLREGELN = ("tests_gezaehlt", "dateien_vorhanden")
MESSLAUF_REGEL = "messlauf_gezaehlt"  # S-528 (R-17): Die Zahl entsteht nur aus einem Messlauf mit dem genannten Prüfskript, nie aus einer Eingabe.
MESSLAUF_VERSUCHE = 3  # Läufe ohne Ergebnis (Infrastruktur) je Commit; danach stößt die Plattform nicht mehr an (wie RUECKGABEN_MAX abgeleitet)
ZAHLEN = ("tests", "fehlschlaege", "fehler", "uebersprungen")
OPS = ("==", "<=", ">=")
PFADE_MAX = 20
WERT_MAX = 10 ** 9
FORM = '{"regel": "tests_gezaehlt|dateien_vorhanden|messlauf_gezaehlt", "quelle": "<prüfung>:<tests|fehlschlaege|fehler|uebersprungen> oder <produkt>:<pfad>' \
       '[,<pfad>…] oder <prüfung>@<testdatei oder testknoten>[,…]:<zahl>", ' \
       '"soll": {"op": "==|<=|>=", "wert": <ganze Zahl ab 0>}}'
ZAEHLBAR = (("python3", "-m", "unittest"), ("python3", "-m", "pytest"))  # Befehle, deren Summe `summe` lesen kann


def _ungueltig(grund="messung_ungueltig", **daten):
    return kern.Verweigert(grund, erwartet=FORM, **daten)


def _zaehlbare_pruefungen(m):
    """Benannte Prüfungen der Art test, die in einem Prüflauf laufen können (nicht nur vor der Zustimmung) und deren Summe sich lesen lässt."""
    import prueflauf  # spät: prueflauf ist groß, und ohne Messvorschrift braucht es ihn nicht
    return sorted(k for k, e in prueflauf.pruefungen(m).items()
                  if e.get("art") == "test" and not prueflauf.nur_vor_zustimmung(e) and tuple(e.get("befehl", ())[:3]) in ZAEHLBAR)


def messlauf_pruefungen(m):
    """S-528: {prüfung: [produkt]}, womit ein Messlauf ein Prüfskript ausführt: pytest-Prüfungen aus `vor_zustimmung` oder `messlauf_nur_mit_auswahl`."""
    import prueflauf
    bekannt, aus = prueflauf.pruefungen(m), {}
    for quelle in (prueflauf.vor_zustimmung(m), prueflauf.messlauf_nur_mit_auswahl(m)):
        for produkt, kennungen in quelle.items():
            for pid in kennungen:
                if (bekannt.get(pid) or {}).get("art") == "test" and prueflauf.ist_pytest(bekannt[pid]) and produkt not in aus.setdefault(pid, []):
                    aus[pid].append(produkt)
    return {pid: sorted(produkte) for pid, produkte in aus.items() if produkte}


def messlauf_quelle(quelle):
    """(prüfung, [auswahl], zahl) aus `<prüfung>@<eintrag>[,<eintrag>…]:<zahl>`. Von rechts getrennt: Ein Testknoten enthält selbst `::`."""
    vorn, _, zahl = quelle.rpartition(":")
    pid, _, auswahl = vorn.partition("@")
    return pid, auswahl.split(",") if auswahl else [], zahl


def ist_messlauf_form(messung):
    """Trägt die gespeicherte Messvorschrift die Regel MESSLAUF_REGEL? Unlesbares nie."""
    try:
        form = json.loads(messung or "{}")
    except (TypeError, ValueError):
        return False
    return isinstance(form, dict) and form.get("regel") == MESSLAUF_REGEL


def _quelle_pruefen(regel, quelle, m):
    import prueflauf
    if not isinstance(quelle, str) or ":" not in quelle:
        raise _ungueltig("messung_quelle_ungueltig", regel=regel)
    if regel == MESSLAUF_REGEL:
        pid, auswahl, zahl = messlauf_quelle(quelle)
        erlaubt = sorted(messlauf_pruefungen(m))
        if pid not in erlaubt or zahl not in ZAHLEN or not auswahl:
            raise _ungueltig("messung_quelle_ungueltig", regel=regel, pruefungen=erlaubt, zahlen=list(ZAHLEN))
        fest = prueflauf.auswahl_pruefen(auswahl, prueflauf.pruefungen(m)[pid])
        if fest != auswahl:  # feste Form: sortiert, ohne Doppelte; sonst gälten zwei Schreibweisen als zwei Vorschriften
            raise _ungueltig("messung_quelle_ungueltig", regel=regel, auswahl=fest)
        return
    links, _, rechts = quelle.partition(":")
    if regel == "tests_gezaehlt":
        erlaubt = _zaehlbare_pruefungen(m)
        if links not in erlaubt or rechts not in ZAHLEN:
            raise _ungueltig("messung_quelle_ungueltig", regel=regel, pruefungen=erlaubt, zahlen=list(ZAHLEN))
        return
    pfade = rechts.split(",")
    if not prueflauf.NAME.fullmatch(links) or not 1 <= len(pfade) <= PFADE_MAX or len(set(pfade)) != len(pfade) \
            or not all(prueflauf.DATEI.fullmatch(p) for p in pfade):
        raise _ungueltig("messung_quelle_ungueltig", regel=regel, pfade_max=PFADE_MAX)


def messung_pruefen(messung, pruefart, m=None):
    """Prüft eine Messvorschrift vor dem Einfügen (`backlog._kriterium_pruefen`). Erzwingt: nur bei Prüfart zahl (`messung_nur_zahl`), genau die Form
    FORM ohne weitere Schlüssel (`messung_ungueltig`), eine Regel aus ZAEHLREGELN (`zaehlregel_unbekannt`) und eine gültige Quelle je Regel
    (`messung_quelle_ungueltig`). Liefert die kanonische Form (sortiertes JSON), damit ein Antrag Fassungen vergleichen kann, oder '' ohne Form."""
    if messung is None or (isinstance(messung, str) and not messung.strip()):
        return ""
    if isinstance(messung, str):
        try:
            daten = json.loads(messung)
        except ValueError:
            raise _ungueltig() from None
    elif isinstance(messung, dict):
        daten = messung
    else:
        raise _ungueltig()
    if pruefart != "zahl":
        raise kern.Verweigert("messung_nur_zahl", pruefart=pruefart)
    if not isinstance(daten, dict) or set(daten) != {"regel", "quelle", "soll"}:
        raise _ungueltig()
    if daten["regel"] not in (*ZAEHLREGELN, MESSLAUF_REGEL):
        raise kern.Verweigert("zaehlregel_unbekannt", erlaubt=[*ZAEHLREGELN, MESSLAUF_REGEL])
    soll = daten["soll"]
    if not isinstance(soll, dict) or set(soll) != {"op", "wert"} or soll["op"] not in OPS or isinstance(soll["wert"], bool) \
            or not isinstance(soll["wert"], int) or not 0 <= soll["wert"] <= WERT_MAX:
        raise _ungueltig()
    _quelle_pruefen(daten["regel"], daten["quelle"], m or kern.modell())
    return json.dumps({"regel": daten["regel"], "quelle": daten["quelle"], "soll": {"op": soll["op"], "wert": soll["wert"]}},
                      ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def kurz(messung):
    """Anzeige einer Messvorschrift in einer Zeile, etwa `tests_gezaehlt unittest:fehlschlaege == 0`; '' ohne Form."""
    if not messung:
        return ""
    try:
        d = json.loads(messung)
        return f"{d['regel']} {d['quelle']} {d['soll']['op']} {d['soll']['wert']}"
    except (ValueError, KeyError, TypeError):
        return "Form unlesbar"


def am_stand(zeile, berichtet):
    """Gilt ein Zählergebnis für den berichteten Stand {produkt: commit}? Jedes Paar aus `produkt` und `commit_hash` (bei mehreren Produkten durch Komma
    getrennt, gleiche Reihenfolge) muss genau so berichtet sein. Ohne Produkt nie."""
    produkte, commits = (zeile["produkt"] or "").split(","), (zeile["commit_hash"] or "").split(",")
    return bool(zeile["produkt"]) and len(produkte) == len(commits) and all(berichtet.get(p) == c for p, c in zip(produkte, commits))


def ergebnis_am_stand(db, eintrag, kriterium, berichtet):
    """Das jüngste Ergebnis der Quelle zaehlung für genau diese Fassung am berichteten Stand, sonst None. Ein Ergebnis an einem anderen Commit (etwa vor
    einer Einarbeitung des Hauptzweigs) zählt nicht, eines aus einer anderen Quelle auch nicht: Eine Form misst nur die Plattform."""
    for zeile in db.execute("SELECT * FROM kriterium_ergebnisse WHERE eintrag = ? AND schluessel = ? AND version = ? AND quelle = 'zaehlung' ORDER BY rowid DESC",
                            (eintrag, kriterium["schluessel"], kriterium["version"])).fetchall():
        if am_stand(zeile, berichtet):
            return zeile
    return None


# --- Zählen nach dem grünen Prüflauf (C2) ----------------------------------

# Höchstens so viele automatische Rückgaben der Art zaehlung je Story (wie prueflauf.ROT_MAX). Abgeleitet, nicht von Gruender: Die Folge roter Läufe beginnt nach
# einem grünen Lauf bei 0, ohne Grenze liefe eine unerreichbare Form im Kreis. Danach gibt die Zählung nicht mehr zurück, das Ergebnis bleibt, und das
# Abnahmetor hält die Story (`backlog._ergebnisse_tor`, zaehlung_nicht_erfuellt): Der T-PO gibt dann von Hand zurück oder beantragt eine andere Form.
RUECKGABEN_MAX = 3


def summe(ausgabe, werkzeug="unittest"):
    """Die Summe am Ende einer Testausgabe {tests, fehlschlaege, fehler, uebersprungen} oder None, wenn keine erkennbar ist. unittest: die letzte Zeile
    `Ran N tests in …` und danach `OK` oder `FAILED`, Zahlen aus der Klammer (`prueflauf._RAN`, `prueflauf._ZAHL`). pytest: die letzte Summenzeile
    (`2 passed, 1 failed in 0.12s`, auch zwischen `=`, auch `no tests ran`), gelesen mit `prueflauf.pytest_summenzeile` wie im Messlauf (Patch 0.16.3,
    Prüfung zu Teil 2, Befunde 1 und 11: auch mit `2 subtests passed` von pytest 9). Liest nur das bereinigte Ende (`prueflaeufe.ausgabe`). Wer die Ausgabe
    nach der Summe fälscht, fälscht auch den Test (wie `prueflauf.unittest_summe`)."""
    import prueflauf
    zeilen = [z.strip() for z in (ausgabe or "").splitlines()]
    if werkzeug == "pytest":
        for zeile in reversed(zeilen):
            teile = prueflauf.pytest_summenzeile(zeile)
            if teile is not None:
                return prueflauf.pytest_zahlen(teile)
        return None
    ran = [i for i, z in enumerate(zeilen) if prueflauf._RAN.match(z)]
    if not ran:
        return None
    ende = next((z for z in zeilen[ran[-1] + 1:] if z.startswith(("OK", "FAILED"))), "")
    if not ende:
        return None
    zahlen = {k: int(v) for k, v in prueflauf._ZAHL.findall(ende)}
    return {"tests": int(prueflauf._RAN.match(zeilen[ran[-1]]).group(1)), "fehlschlaege": zahlen.get("failures", 0), "fehler": zahlen.get("errors", 0),
            "uebersprungen": zahlen.get("skipped", 0)}


def erfuellt(ist, soll):
    return {"==": ist == soll["wert"], "<=": ist <= soll["wert"], ">=": ist >= soll["wert"]}[soll["op"]]


def _formen(db, story):
    """Aktuelle Kriterien der Story mit Prüfart zahl und Messvorschrift, jedes mit gelesener Form."""
    zeilen = db.execute(
        """SELECT k.* FROM kriterien k JOIN (SELECT schluessel, MAX(version) AS v FROM kriterien WHERE eintrag = ? GROUP BY schluessel) n
           ON k.schluessel = n.schluessel AND k.version = n.v WHERE k.eintrag = ? AND k.pruefart = 'zahl' AND k.messung != '' ORDER BY k.schluessel""",
        (story, story)).fetchall()
    formen = []
    for z in zeilen:
        try:
            formen.append({**dict(z), "form": json.loads(z["messung"])})
        except ValueError:
            formen.append({**dict(z), "form": None})
    return formen


def _tests_zaehlen(form, laeufe, berichtet, m):
    """Zählt aus den Läufen dieses Prüflaufs (nur diese, über die Kennungen der Antwort). Je Produkt der jüngste Lauf der Prüfung; jeder muss am berichteten
    Commit liegen und eine Summe haben, sonst kein Ergebnis. Mehrere Produkte: die Summe über alle, Produkte und Commits mit Komma wie `am_stand`."""
    import prueflauf
    name, _, zahl = form["quelle"].partition(":")
    eintrag = prueflauf.pruefungen(m).get(name)
    if eintrag is None or name not in _zaehlbare_pruefungen(m):
        return None, "pruefung_unbekannt"
    je_produkt = {}
    for lauf in laeufe:
        if lauf["pruefung"] == name:
            je_produkt[lauf["produkt"]] = lauf
    if not je_produkt:
        return None, "kein_lauf"
    if any(not p or berichtet.get(p) != lauf["commit_hash"] for p, lauf in je_produkt.items()):
        return None, "nicht_am_berichteten_stand"
    gesamt = 0
    for lauf in je_produkt.values():
        zahlen = summe(lauf["ausgabe"], eintrag["befehl"][2])
        if zahlen is None:
            return None, "ohne_summe"
        gesamt += zahlen[zahl]
    produkte = sorted(je_produkt)
    return {"wert": gesamt, "produkt": ",".join(produkte), "commit_hash": ",".join(je_produkt[p]["commit_hash"] for p in produkte),
            "beleg": ", ".join(je_produkt[p]["id"] for p in produkte)}, ""


def _dateien_zaehlen(form, berichtet, baeume):
    """Zählt, wie viele der Pfade als Datei im berichteten Commit stehen: `git ls-tree -r` über `prueflauf._git` (geprüfte Konfiguration, ohne Netz) im
    Arbeitsbaum des Produkts, nur exakte Treffer (ein Ordner zählt nicht, er ist keine Datei). Ohne Arbeitsbaum, bei unsicherer Konfiguration oder einem
    Fehler von git kein Ergebnis."""
    import prueflauf
    produkt, _, rechts = form["quelle"].partition(":")
    pfade = rechts.split(",")
    commit = berichtet.get(produkt)
    if not commit:
        return None, "produkt_nicht_berichtet"
    baum = next((b for b in baeume if b["produkt"] == produkt and b["commit"]), None)
    if baum is None:
        return None, "kein_arbeitsbaum"
    try:
        fertig = prueflauf._git(baum["ordner"], "--literal-pathspecs", "ls-tree", "-r", "-z", "--full-tree", "--name-only", commit, "--", *pfade, zeit=30)
    except kern.Verweigert:
        return None, "git_konfiguration_unsicher"
    except (OSError, subprocess.TimeoutExpired):
        return None, "git_fehler"
    if fertig.returncode != 0:
        return None, "git_fehler"
    da = set(fertig.stdout.split("\0"))
    return {"wert": sum(p in da for p in pfade), "produkt": produkt, "commit_hash": commit, "beleg": f"git ls-tree {commit[:12]}"}, ""


def nach_prueflauf(story, antwort):
    """C2: Zählt nach einem grünen Prüflauf jede Messvorschrift der Story und schreibt je gezähltem Kriterium ein Ergebnis (Quelle zaehlung, von takt, mit
    Ist, Soll, Produkt und Commit). Erzwingt: gezählt wird nur nach einem grünen Lauf dieser Runde, nur aus diesem Lauf oder dem berichteten Commit, und nur
    wenn die Story sich währenddessen nicht bewegt hat (wie `prueflauf.ausfuehren`). Was nicht zählbar ist (keine Summe, kein Lauf der Prüfung, anderer
    Commit, kein Arbeitsbaum), bekommt kein Ergebnis: Dann misst der T-PO in der Abnahme (`backlog.abnahme_lage`, Grund nicht_gezaehlt). Am selben Stand
    zählt dieselbe Fassung nur einmal; ein vorhandenes Ergebnis gilt weiter, auch für die Rückgabe. Ist ein Kriterium nicht erfüllt, gibt der Takt die Story
    einmal an den T-UT zurück (Art zaehlung, erstes Kriterium), höchstens RUECKGABEN_MAX-mal je Story. Wirft nie für erwartbare Fälle: `takt._nebenher`
    würde sonst einen Fehler melden. Liefert eine Zeile für das Protokoll oder None."""
    import integration
    import prueflauf
    daten = (antwort or {}).get("daten") or {}
    if (antwort or {}).get("status") != "DECIDED" or daten.get("ergebnis") != "gruen":
        return None
    kennungen = [lauf.get("id") for lauf in daten.get("laeufe") or [] if isinstance(lauf, dict) and lauf.get("id")]
    m = kern.modell()
    with kern.lesen() as db:
        vorher = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
        if vorher is None or vorher["ebene"] != "story" or vorher["runde"] != daten.get("runde"):
            return None
        # S-528: Formen mit Prüfskript zählt nur der Aufruf aus `messlaeufe_zaehlen`, alle anderen nur der nach dem Prüflauf
        formen = [k for k in _formen(db, story) if ist_messlauf_form(k["messung"]) == bool(daten.get("messlauf"))]
        if not formen:
            return None
        berichtet = integration.berichtet(db, vorher)
        laeufe = [dict(z) for z in db.execute(f"SELECT * FROM prueflaeufe WHERE story = ? AND id IN ({','.join('?' * len(kennungen))}) ORDER BY rowid",
                                              (story, *kennungen))] if kennungen else []
    try:
        baeume = prueflauf.koepfe(story) if any(f["form"] and f["form"].get("regel") == "dateien_vorhanden" for f in formen) else []
    except kern.Verweigert:  # unsichere Git-Konfiguration: kein Arbeitsbaum, also kein Ergebnis für dateien_vorhanden
        baeume = []
    gezaehlt, nicht = {}, {}
    for k in formen:
        form = k["form"]
        # S-445: Auch die Zählung folgt „wer misst steht in Daten“. Nennt Feld oder Text einen anderen, entsteht kein Ergebnis.
        if not kern.plattform_zaehlt(k):
            nicht[k["schluessel"]] = "messakteur_ausserhalb"
            continue
        if not kern.messwerkzeug_erlaubt("Plattform", "prueflauf", m):
            nicht[k["schluessel"]] = "messwerkzeug_ausserhalb"
            continue
        if not form or form.get("regel") not in (*ZAEHLREGELN, MESSLAUF_REGEL):
            nicht[k["schluessel"]] = "form_unlesbar"
            continue
        if form["regel"] == MESSLAUF_REGEL:
            with kern.lesen() as db:
                ergebnis, grund = _messlauf_zaehlen(db, story, k, berichtet, m)
        else:
            ergebnis, grund = (_tests_zaehlen(form, laeufe, berichtet, m) if form["regel"] == "tests_gezaehlt" else _dateien_zaehlen(form, berichtet, baeume))
        if ergebnis:
            gezaehlt[k["schluessel"]] = ergebnis
        else:
            nicht[k["schluessel"]] = grund
    with kern.transaktion() as db:
        jetzt = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
        felder = ("status", "bericht_fertig", "runde", "fence")
        if tuple(jetzt[f] for f in felder) != tuple(vorher[f] for f in felder) or integration.berichtet(db, jetzt) != berichtet:
            return f"{story}: während der Zählung bewegt, nichts gezählt"
        geschrieben, rot = {}, []
        for k in formen:
            e = gezaehlt.get(k["schluessel"])
            if not e:
                continue
            soll = k["form"]["soll"]
            status = "erfuellt" if erfuellt(e["wert"], soll) else "nicht_erfuellt"
            schon = db.execute("SELECT id, status FROM kriterium_ergebnisse WHERE eintrag = ? AND schluessel = ? AND version = ? AND quelle = 'zaehlung' "
                               "AND produkt = ? AND commit_hash = ? ORDER BY rowid DESC LIMIT 1",
                               (story, k["schluessel"], k["version"], e["produkt"], e["commit_hash"])).fetchone()
            if schon:
                status = schon["status"]  # derselbe Stand ist schon gezählt: nicht doppelt
            else:
                geschrieben[k["schluessel"]] = ergebnisse.ergebnis_schreiben(
                    db, story, k["schluessel"], status, "zaehlung", e["beleg"], "takt", wert=str(e["wert"]), soll=f"{soll['op']} {soll['wert']}",
                    produkt=e["produkt"], commit_hash=e["commit_hash"], version=k["version"])["id"]
            if status == "nicht_erfuellt":
                rot.append(f"{k['schluessel']} ({kurz(k['messung'])}, Ist {e['wert']})")
        zurueck = steht = False
        # S-650: Zurück geht nur eine Story nach dem Bericht. Eine verworfene oder abgenommene bleibt, sonst verließe sie ihren Endzustand (die Runde ändert sich dabei nicht).
        if rot and jetzt["status"] in ("in_arbeit", "geprueft_team", "geprueft_aussen") and jetzt["bericht_fertig"]:
            bisher = db.execute("SELECT COUNT(*) FROM rueckgaben WHERE eintrag = ? AND art = 'zaehlung' AND automatisch = 1", (story,)).fetchone()[0]
            if bisher < RUECKGABEN_MAX:
                prueflauf._zurueckgeben(db, jetzt, "Zählung nicht erfüllt: " + "; ".join(rot) + ". T-UT: Stand an das Soll bringen, neu berichten. "
                                        "Ist die Form falsch, beantragt der T-PO eine andere (kriterium_aendern_beantragen).",
                                        art="zaehlung", kriterium=rot[0].split(" ")[0], codes=["zaehlung"])
                zurueck = True
            else:
                steht = True
        kern.nachweis("zaehlung.nach_prueflauf", {"story": story, "runde": jetzt["runde"], "ergebnisse": geschrieben, "nicht_gezaehlt": nicht,
                                                  "nicht_erfuellt": [r.split(" ")[0] for r in rot], "zurueckgegeben": zurueck, **({"steht": True} if steht else {})},
                      akteur="takt", db=db)
    teile = [f"{story} gezählt: {', '.join(gezaehlt) or 'nichts'}"]
    if nicht:
        teile.append("nicht gezählt (wer dann misst, sagt die Abnahme): " + ", ".join(f"{k} {g}" for k, g in nicht.items()))
    if zurueck:
        teile.append("nicht erfüllt, zurück an den T-UT: " + "; ".join(rot))
    if steht:
        teile.append(f"nicht erfüllt nach {RUECKGABEN_MAX} Rückgaben, keine weitere: der T-PO entscheidet in der Abnahme")
    return ", ".join(teile)



# --- Hinweis vor der Planfreigabe (C5) ---------------------------------------

def formen_je_ziel(db, planung_id, zeigen=5):
    """C5: Je Ziel der Planung die zahl-Kriterien an Stories darunter, die nicht am Ende sind: wie viele mit Messvorschrift (zählt die Plattform) und wie viele
    ohne (misst der T-PO in der Abnahme), dazu bis zu `zeigen` Kennungen ohne Form. Nur ein Hinweis für Gruender vor dem Erteilen, keine Sperre: Erteilen geht
    auch mit Kriterien ohne Form. Nur Stories, weil die Plattform nur dort zählt. Liefert [{ziel, mit, ohne, ohne_liste}] nur für Ziele mit solchen Kriterien."""
    import planung
    aus = []
    for ziel in planung._ziele(db, planung_id):
        zeilen = db.execute(
            f"""SELECT k.eintrag, k.schluessel, k.messung FROM kriterien k
                JOIN (SELECT eintrag, schluessel, MAX(version) AS v FROM kriterien GROUP BY eintrag, schluessel) n
                  ON k.eintrag = n.eintrag AND k.schluessel = n.schluessel AND k.version = n.v
                JOIN eintraege e ON e.id = k.eintrag
                WHERE k.eintrag IN ({kern.NACHFAHREN_SQL}) AND e.ebene = 'story' AND e.status NOT IN ('abgenommen', 'verworfen') AND k.pruefart = 'zahl'
                ORDER BY k.eintrag, k.schluessel""", (ziel,)).fetchall()
        if zeilen:
            ohne = [f"{z['eintrag']}:{z['schluessel']}" for z in zeilen if not z["messung"]]
            aus.append({"ziel": ziel, "mit": len(zeilen) - len(ohne), "ohne": len(ohne), "ohne_liste": ohne[:zeigen]})
    return aus


def hinweis_zeilen(db, planung_id):
    """Die Zeilen zu `formen_je_ziel` für `./firma freigabe` (art planung). Wer handelt: Gruender entscheidet beim Erteilen, eine Form setzt der T-PO vor der
    Teamprüfung (`kriterium_setzen` mit messung, danach nur über einen Antrag)."""
    zeilen = []
    for z in formen_je_ziel(db, planung_id):
        text = f"  Zahl-Kriterien an Stories unter {z['ziel']}: {z['mit']} mit Messvorschrift (zählt die Plattform), {z['ohne']} ohne (misst der T-PO)"
        if z["ohne"]:
            text += ": " + ", ".join(z["ohne_liste"]) + (" …" if z["ohne"] > len(z["ohne_liste"]) else "")
        zeilen.append(text)
    if any(z["ohne"] for z in formen_je_ziel(db, planung_id)):
        zeilen.append("  Hinweis, keine Sperre: Eine Form setzt der T-PO vor der Teamprüfung mit kriterium_setzen (messung), danach nur über einen Antrag.")
    return zeilen


# --- Zahl mit Prüfskript: Der Messlauf misst und setzt das Ergebnis (S-528, R-17, T-74) ---------

def _messlauf_ziel(form, berichtet, m):
    """(prüfung, auswahl, zahl, produkt) zu einer Form MESSLAUF_REGEL, oder None: Prüfung unbekannt, oder der berichtete Stand trägt nicht genau ein Produkt
    der Prüfung."""
    pid, auswahl, zahl = messlauf_quelle(form["quelle"])
    produkte = [p for p in messlauf_pruefungen(m).get(pid, []) if berichtet.get(p)]
    return (pid, auswahl, zahl, produkte[0]) if len(produkte) == 1 and zahl in ZAHLEN and auswahl else None


def _messlauf_zahl(lauf, zahl):
    """(Ist, '') oder (None, Grund). Es zählt nur ein selbst gemessener Lauf, der grün ist oder rot mit `exit 1` (Tests liefen, mindestens einer rot), mit
    mindestens einem Test. Liefen neue Testdateien der Story mit, gehört die Summe nicht mehr zur Vorschrift: kein Ergebnis."""
    if lauf["ursprung"]:
        return None, "uebernommen"
    if not (lauf["zustand"] == "gruen" or (lauf["zustand"] == "rot" and lauf["grund"] == "exit 1")):
        return None, "ohne_ergebnis"
    try:
        befund = json.loads(lauf["befund"] or "{}")
    except ValueError:
        befund = {}
    if befund.get("neu_mitgelaufen"):
        return None, "auswahl_ergaenzt"
    if befund.get("befehl_abweichend"):  # S-531 (RN-12): die Prüfung des Commits hat einen anderen Befehl als das Modell, dessen Befehl der Plan nennt
        return None, "befehl_gegen_plan"
    junit = befund.get("junit")  # S-535: nur die Zahlen der JUnit-XML, nicht die der Ausgabe
    if not isinstance(junit, dict) or any(type(junit.get(z)) is not int for z in ZAHLEN) or junit["tests"] < 1:
        return None, "ohne_junit"
    if (junit["fehlschlaege"] + junit["fehler"] > 0) != (lauf["zustand"] == "rot"):
        return None, "junit_gegen_lauf"
    return junit[zahl], ""


# S-535 (G-38): Ergebnis aus der JUnit-XML, gelesen von der Plattform. Das Auswertungsskript wird vor jeder Nutzung gegen feste Testdaten geprüft, die nicht
# in ihm stehen; weicht es ab, gibt es kein Ergebnis.
PROBE_JUNIT = (b'<testsuites><testsuite><testcase classname="t.m" name="a"/><testcase classname="t.m" name="b"><failure/></testcase>'
               b'<testcase classname="t.m" name="c"><skipped/></testcase><testcase classname="t.m" name="d"><skipped type="pytest.xfail"/></testcase>'
               b'<testcase classname="t.m" name="e"><error/></testcase></testsuite></testsuites>')
PROBE_STATUS = {("t.m", "a"): "bestanden", ("t.m", "b"): "rot", ("t.m", "c"): "uebersprungen", ("t.m", "d"): "xfail", ("t.m", "e"): "rot"}
PROBE_GRUND = {"t/m.py::a": [], "t/m.py::b": ["rot:t/m.py::b"], "t/m.py::c": ["uebersprungen:t/m.py::c"], "t/m.py::d": ["xfail:t/m.py::d"],  # paket-wirkwert: erfundener Testknoten der Probe
               "t/m.py::e": ["rot:t/m.py::e"], "t/m.py::f": ["fehlt:t/m.py::f"]}  # paket-wirkwert: erfundener Testknoten der Probe


def _auswertung_bytes():
    import planung
    return (planung.PRODUKT_WURZEL / planung.AUSWERTUNGSSKRIPT).read_bytes()


FREMDPRUEFUNG = "auswertung_fremdpruefung"  # laufzeit/konfiguration.json; den Wert setzt der Gründer, ohne ihn wirkt nichts


def _fremdpruefung(roh):
    """S-535 (G-38, Fremdprüfung des Skripts): {sha256, ersteller, geprueft_von} aus der Konfiguration. Ist der Wert gesetzt, gilt nur das Skript mit dieser
    Prüfsumme, geprüft von einer anderen Rolle als der, die es gebaut hat. Verweigert `fremdpruefung_ungueltig` und `auswertung_ungeprueft`."""
    import hashlib
    if not os.environ.get("COASE_HOME") or FREMDPRUEFUNG not in (werte := kern.konfiguration()):
        return
    wert = werte[FREMDPRUEFUNG]
    felder = ("sha256", "ersteller", "geprueft_von")
    if not isinstance(wert, dict) or set(wert) != set(felder) or not all(isinstance(wert[f], str) and wert[f].strip() for f in felder) \
            or wert["ersteller"].strip() == wert["geprueft_von"].strip():
        raise kern.Verweigert("fremdpruefung_ungueltig", erwartet=list(felder))
    if wert["sha256"] != hashlib.sha256(roh).hexdigest():
        raise kern.Verweigert("auswertung_ungeprueft")


def auswertung_geprueft():
    """Das Auswertungsskript als Modul, nachdem es die Probe bestanden hat. Verweigert `auswertung_fehlt`, `auswertung_probe_falsch` und die Gründe aus
    `_fremdpruefung`."""
    import types
    try:
        roh = _auswertung_bytes()
    except OSError:
        raise kern.Verweigert("auswertung_fehlt") from None
    _fremdpruefung(roh)  # vor der ersten Zeile des Skripts
    modul = types.ModuleType("auswertung_messlauf")
    try:
        exec(compile(roh, "auswertung.py", "exec"), modul.__dict__)  # dieselben Bytes, deren Prüfsumme im Planinhalt steht
        status = {k: v["status"] for k, v in modul.junit_lesen(PROBE_JUNIT).items()}
        gruende = {k: modul.auswerten("probe", PROBE_JUNIT, k, "c")["grund"] for k in PROBE_GRUND}
        stimmt = status == PROBE_STATUS and gruende == PROBE_GRUND
    except Exception:  # bewusst breit: Ein Skript, das an der Probe abbricht, ist nicht brauchbar
        stimmt = False
    if not stimmt:
        raise kern.Verweigert("auswertung_probe_falsch")
    return modul


def junit_zahlen(daten):
    """{tests, fehlschlaege, fehler, uebersprungen, sha256} aus der JUnit-XML eines Messlaufs oder {"grund": …}. Doppelt gelesen, hier und vom geprüften
    Auswertungsskript; nennen beide nicht dieselben Tests mit demselben Ausgang, gibt es keine Zahlen. Eine XML mit `<!` (DTD, Entitäten) wird nicht gelesen."""
    import hashlib
    import xml.etree.ElementTree as ET
    if not daten:
        return {"grund": "junit_fehlt"}
    try:
        if "<!" in daten.decode("utf-8"):
            return {"grund": "junit_unlesbar"}
        faelle = list(ET.fromstring(daten).iter("testcase"))
        gelesen = auswertung_geprueft().junit_lesen(daten)
    except (ValueError, ET.ParseError):
        return {"grund": "junit_unlesbar"}
    except kern.Verweigert as fehler:
        return {"grund": fehler.grund}
    zahlen, selbst = {z: 0 for z in ZAHLEN}, {}
    for fall in faelle:
        kinder = {kind.tag: kind for kind in fall}
        name = (fall.get("classname") or "", fall.get("name") or "")
        art = "fehler" if "error" in kinder else "fehlschlaege" if "failure" in kinder else ""
        xfail = "skipped" in kinder and kinder["skipped"].get("type") == "pytest.xfail"
        zahlen["tests"] += 1
        zahlen["fehlschlaege"] += art == "fehlschlaege"
        zahlen["fehler"] += art == "fehler"
        zahlen["uebersprungen"] += not art and "skipped" in kinder and not xfail
        if name in selbst:  # derselbe Test zweimal (Fehler im Abbau, Unter-Tests): nicht eindeutig
            return {"grund": "junit_doppelt"}
        selbst[name] = "rot" if art else "xfail" if xfail else "uebersprungen" if "skipped" in kinder else "bestanden"
    if selbst != {k: ("bestanden" if v["status"] == "xpass" else v["status"]) for k, v in gelesen.items()}:
        return {"grund": "junit_auswertung_abweichend"}
    return {**zahlen, "sha256": hashlib.sha256(daten).hexdigest()}


def _messlaeufe_zu(db, story, k, commit, produkt):
    """Die Messläufe, die die Plattform zu genau dieser Fassung des Kriteriums am Commit angestoßen hat (S-530), mit ihrem Zweck."""
    return [dict(z) for z in db.execute(
        "SELECT l.rowid AS nr, l.*, z.vorschrift, z.misst FROM messlaeufe l JOIN messlauf_zwecke z ON z.messlauf = l.id WHERE l.story = ? AND z.eintrag = ? AND z.schluessel = ? "
        "AND z.version = ? AND l.produkt = ? AND l.commit_hash = ? ORDER BY l.rowid", (story, story, k["schluessel"], k["version"], produkt, commit))]


def zweck_gegen_kriterium(lauf, k):
    """S-530 (RN-3, RN-5): '' oder der Grund, aus dem der Lauf das Kriterium nicht misst: andere Vorschrift, anderes Prüfskript, andere Auswahl, anderer
    Messender als die Plattform. RN-5 am Außenschritt: `paket_pruefen`."""
    pid, auswahl, _ = messlauf_quelle(k["form"]["quelle"])
    if lauf["vorschrift"] != k["messung"] or lauf["pruefung"] != pid or lauf["auswahl"] != json.dumps(auswahl, ensure_ascii=False):
        return "zweck_gegen_kriterium"
    return "" if lauf["misst"] == "Plattform" else "misst_abweichend"


# RN-5 am Außenschritt (S-530, final-onext.md:150, AS-129): Ein Kriterium nennt, was nicht ins Paket gehört, als `Paket ohne: [a.txt, docs/*.md, daten/]` in
# seinem Text. So ist es versioniert, steht im Plan-Hash und braucht kein neues Verb. Ohne die Angabe gilt nichts Neues. Hinter einem Schalter mit Stichtag:
# Es gilt nur für Fassungen, die ab `paket_ausschluesse_ab` (laufzeit/konfiguration.json, Wert des Gründers) gesetzt sind. Ohne Wert wirkt nichts.
AUSSCHLUSS_AB = "paket_ausschluesse_ab"
_AUSSCHLUSS = re.compile(r"\bPaket ohne:\s*(\[[^\[\]]*\])?", re.IGNORECASE)


def _gefaltet(text):
    return unicodedata.normalize("NFC", text).casefold()


def paket_ausschluesse(text):
    """Die Muster aus dem Text eines Kriteriums, sortiert. Eine Angabe ohne lesbare, nicht leere Liste verweigert `paket_ausschluss_unlesbar`."""
    muster = set()
    for treffer in _AUSSCHLUSS.finditer(text or ""):
        teile = [t.strip().strip("`\"'") for t in (treffer[1] or "")[1:-1].split(",")]
        if not all(t and not set(t.removeprefix("./").removesuffix("/").split("/")) & {"", ".", ".."} for t in teile):
            raise kern.Verweigert("paket_ausschluss_unlesbar", erwartet="Paket ohne: [<Pfad oder Muster>, …]")
        muster.update(teile)
    return sorted(muster)


def _ausgeschlossen(pfad, muster):
    """Trifft das Muster die Datei oder einen Ordner darüber, ab einem beliebigen Ordner? `daten` und `daten/` meinen alles darin, `daten/` nur als Ordner.
    Groß und klein gilt gleich."""
    teile, gesucht = _gefaltet(pfad).split("/"), _gefaltet(muster.removeprefix("./"))
    ende = len(teile) - gesucht.endswith("/")
    return any(fnmatch.fnmatchcase("/".join(teile[i:j]), gesucht.removesuffix("/")) for i in range(len(teile)) for j in range(i + 1, ende + 1))


def paket_pruefen(db, bezug, kriterium, paket, dateien):
    """Beim Anlegen und vor dem Beginnen eines Außenschritts, in dessen Transaktion: die Ausschlüsse des genannten Kriteriums, ohne eines die aller Kriterien des
    Bezugs und der Story, aus deren Arbeitsbaum das Paket stammt, {Eintrag:Schlüssel: [Muster]} für die Kette. Eine ausgeschlossene Datei im Paket verweigert
    `paket_ausgeschlossen`. Ohne Paket und ohne Stichtag (AUSSCHLUSS_AB) liest es nichts; ein ungültiger Stichtag verweigert `konfiguration_ungueltig`."""
    if not dateien or not (stichtag := kern.konfiguration().get(AUSSCHLUSS_AB, "")):
        return {}
    import aussen
    import backlog
    ab = kern.zeit_lesen(stichtag, "konfiguration_ungueltig")
    if kriterium:
        eintrag, _, schluessel = kriterium.rpartition(":")
        eintraege = [eintrag]
    else:
        schluessel, eintraege = "", [e for e in dict.fromkeys((bezug, aussen._paket_story(paket))) if e]
    aus = {}
    for eintrag, k in [(e, k) for e in eintraege for k in backlog._kriterien_aktuell(db, e)]:
        gilt = schluessel in ("", k["schluessel"]) and _AUSSCHLUSS.search(k["messbar"] or "") and kern.zeit_lesen(k["ts"]) >= ab
        muster = paket_ausschluesse(k["messbar"]) if gilt else []
        treffer = [(d, x) for d in dateien for x in muster if _ausgeschlossen(f"{paket}/{d}", x) or _ausgeschlossen(paket, x)]
        if treffer:
            raise kern.Verweigert("paket_ausgeschlossen", kriterium=f"{eintrag}:{k['schluessel']}", dateien=sorted({d for d, _ in treffer})[:20],
                                  muster=sorted({x for _, x in treffer}))
        if muster:
            aus[f"{eintrag}:{k['schluessel']}"] = muster
    return aus


def _messlauf_zaehlen(db, story, k, berichtet, m):
    """Wie `_tests_zaehlen`, nur mit Zweck (`zweck_gegen_kriterium`, S-530), aus dem jüngsten Messlauf mit Urteil am berichteten Commit, nie aus einem älteren an seiner Stelle. Liefert (ergebnis, grund)."""
    import planung
    ziel = _messlauf_ziel(k["form"], berichtet, m)
    if ziel is None:
        return None, "pruefung_unbekannt"
    if planung.messbefehl_weicht_ab(db, story, k, m):  # S-531 (RN-12): Befehl oder Skript seit dem Planantrag geändert
        return None, "befehl_gegen_plan"
    pid, auswahl, zahl, produkt = ziel
    laeufe = _messlaeufe_zu(db, story, k, berichtet[produkt], produkt)
    for lauf in reversed(laeufe):
        if lauf["zustand"] == "fehler" or lauf["ursprung"]:
            continue  # kein Urteil über den Commit, oder nicht selbst gemessen
        ist, grund = None, zweck_gegen_kriterium(lauf, k)
        if not grund:
            ist, grund = _messlauf_zahl(lauf, zahl)
        return (None, grund) if grund else ({"wert": ist, "produkt": produkt, "commit_hash": berichtet[produkt], "beleg": lauf["id"]}, "")
    return None, "kein_lauf"


def _messlauf_anstossen(db, eintrag, k, berichtet, m):
    """Fordert den Messlauf zum Kriterium an, wenn am berichteten Commit keiner offen ist und keiner ein Urteil hat. Liefert ML-n oder None. Die Grenze
    MESSLAUF_VERSUCHE zählt ab dem letzten Messlauf mit Urteil, den der T-UT oder T-PO an der Story mit derselben Prüfung angefordert hat: Er belegt, dass
    die Infrastruktur wieder misst."""
    import messlauf
    import planung
    ziel = _messlauf_ziel(k["form"], berichtet, m)
    if ziel is None or planung.messbefehl_weicht_ab(db, eintrag["id"], k, m):
        return None
    pid, auswahl, _, produkt = ziel
    laeufe = [z for z in _messlaeufe_zu(db, eintrag["id"], k, berichtet[produkt], produkt) if not z["ursprung"]]
    t_po = (m["teams"].get(eintrag["team"]) or {}).get("po_agent")
    belegt = db.execute("SELECT COALESCE(MAX(rowid), 0) FROM messlaeufe WHERE story = ? AND produkt = ? AND pruefung = ? AND ursprung = '' "
                        "AND vergleich = '' AND zustand IN ('gruen', 'rot') AND id NOT IN (SELECT messlauf FROM messlauf_zwecke)", (eintrag["id"], produkt, pid)).fetchone()[0]
    if any(z["zustand"] != "fehler" for z in laeufe) or sum(z["nr"] > belegt for z in laeufe) >= MESSLAUF_VERSUCHE or not t_po:
        return None
    zweck = {"schluessel": k["schluessel"], "version": k["version"], "messung": k["messung"], "misst": "Plattform"}
    for offen in messlauf._offene(db, eintrag["id"], produkt, pid):
        if offen["zustand"] == "angefordert" and messlauf.zwecke(db, offen["id"]) and offen["commit_hash"] == berichtet[produkt] \
                and offen["auswahl"] == json.dumps(auswahl, ensure_ascii=False):
            messlauf.zweck_festhalten(db, offen["id"], eintrag["id"], zweck)  # dieselbe Messung für ein zweites Kriterium: kein zweiter Lauf
            return offen["id"]
        return None  # je Story und Prüfung ein offener Lauf; danach weiter
    return messlauf._anlegen(db, eintrag, t_po, produkt, berichtet[produkt], pid, auswahl, zweck=zweck)["id"]


def messlauf_haelt(db, story):
    """S-528: Hält ein offener Messlauf Prüfung und Abnahme dieser Story an (Weigerung `messlauf_offen`), sodass der Takt niemanden dafür weckt? Nur an
    Stories mit einem Prüfskript-Kriterium, das die Plattform zählt. Liefert ML-n oder ''."""
    import messlauf
    if not any(ist_messlauf_form(k["messung"]) and kern.plattform_zaehlt(k) for k in _formen(db, story)):
        return ""
    return messlauf.offen_an(db, story) or ""


def _ohne_ergebnis_melden(db, eintrag, k, berichtet, grund, m):
    """Kommt von selbst kein Ergebnis mehr, erfährt es der T-PO, einmal je Fassung, Stand und letztem Lauf (gleicher Text: keine zweite Nachricht)."""
    import bus
    import planung
    t_po = (m["teams"].get(eintrag["team"]) or {}).get("po_agent")
    if not t_po:
        return
    ziel = _messlauf_ziel(k["form"], berichtet, m)
    laeufe = _messlaeufe_zu(db, eintrag["id"], k, berichtet[ziel[3]], ziel[3]) if ziel else []
    lauf = f"{laeufe[-1]['id']} {laeufe[-1]['zustand']} {laeufe[-1]['grund']}".strip() if laeufe else "kein Lauf"
    sonst = " Sonst `zurueckgeben`, danach `kriterium_aendern_beantragen` (in der Prüfung selbst nicht möglich)."
    if grund == "befehl_gegen_plan" and not planung.messbefehl_weicht_ab(db, eintrag["id"], k, m):  # S-531: nur die Prüfung am gemessenen Commit weicht ab
        weg = ("Die Prüfdefinition an diesem Commit hat einen anderen Befehl als das laufende Modell; `messlauf_anfordern` hilft nicht. Das Kriterium bleibt: "
               "`zurueckgeben`; an einem neuen Commit mit der laufenden Definition (etwa nach Einarbeiten des Hauptzweigs) misst die Plattform neu. Ändert die Story "
               "diese Prüfdefinition selbst, hat auch jeder neue Commit sie, und eine neue Fassung mit derselben Prüfung bleibt ohne Ergebnis: dann nach `zurueckgeben` "
               "entweder die Änderung der Prüfdefinition aus der Story nehmen oder mit `kriterium_aendern_beantragen` eine Fassung mit einer anderen Prüfung oder "
               "ohne Messlauf-Vorschrift beantragen (in der Prüfung selbst nicht möglich).")
        sonst = ""
    elif grund == "befehl_gegen_plan":  # S-531: gegen den festgehaltenen Stand; ein neuer Lauf oder Commit ändert daran nichts
        weg = "Messbefehl oder Auswertungsskript sind andere als festgehalten, `messlauf_anfordern` hilft nicht."
    elif ziel is None:
        weg = "Prüfung oder Produkt der Vorschrift passen nicht zum berichteten Stand."
    elif all(z["zustand"] == "fehler" or z["ursprung"] for z in laeufe):
        weg = "Lag es an der Infrastruktur und ist sie behoben: `messlauf_anfordern` mit derselben Prüfung (bei schon_gemessen mit anderer Auswahl); danach misst die Plattform neu."
    else:  # ein Lauf mit Urteil (grün oder rot) sperrt den Anstoß an diesem Commit
        weg = "An diesem Commit misst sie nicht noch einmal, `messlauf_anfordern` hilft nicht; ein neuer Commit wird neu gemessen."
    text = (f"{eintrag['id']}:{k['schluessel']} Fassung {k['version']}, Stand {', '.join(sorted(c[:12] for c in berichtet.values())) or 'ohne'}: Der Messlauf setzt "
            f"kein Ergebnis ({grund}; zuletzt {lauf}), und die Plattform wiederholt ihn nicht. {weg}{sonst}")
    if not db.execute("SELECT 1 FROM nachrichten WHERE von = 'takt' AND an = ? AND vorgang = ? AND inhalt = ?", (t_po, eintrag["id"], text)).fetchone():
        bus.systemnachricht(db, "takt", t_po, bus.meldung_code(t_po), eintrag["id"], text)


def messlaeufe_zaehlen():
    """S-528 (R-17), für den Takt: Je berichteter Story und Zahl-Kriterium mit Prüfskript (Regel MESSLAUF_REGEL) setzt die Plattform das Ergebnis aus dem
    Messlauf am berichteten Commit (`nach_prueflauf` mit `messlauf`) oder stößt ihn an. Niemand gibt die Zahl ein. Idempotent; ein neuer Commit
    (Einarbeitung) wird neu gemessen. STOP: nichts. Je Story eine Transaktion und eine Fehlergrenze."""
    m = kern.modell()
    if kern.stop_aktiv() or not kern.messwerkzeug_erlaubt("Plattform", "prueflauf", m):  # S-445: ohne Zeile misst die Plattform nicht, sie stößt auch nichts an
        return None
    aus, fehler = [], []
    with kern.lesen() as db:
        stories = [z["id"] for z in db.execute(f"SELECT id FROM eintraege WHERE {ZAEHLBAR_SQL} ORDER BY rowid")]
    for story in stories:
        try:
            aus += _story_zaehlen(story, m)
        except Exception as f:  # bewusst breit: Ein Fehler an einer Story hält keine andere an
            fehler.append((story, f))
    if fehler:  # erst am Ende, damit `takt._nebenher` ihn protokolliert und in die Kette schreibt; was gezählt und angestoßen ist, bleibt
        story, erster = fehler[0]
        raise RuntimeError(f"{len(fehler)} von {len(stories)} Stories nicht gezählt, zuerst {story}: {type(erster).__name__}; " + "; ".join(aus)) from erster
    return "; ".join(aus) or None


ZAEHLBAR_SQL = "ebene = 'story' AND bericht_fertig = 1 AND status IN ('in_arbeit', 'geprueft_team', 'geprueft_aussen')"


def _story_zaehlen(story, m):
    """Eine Story für `messlaeufe_zaehlen`, in eigener Transaktion. Liefert die Zeilen für das Protokoll."""
    import integration
    import messlauf
    aus, faellig = [], False
    with kern.transaktion() as db:
        zeile = db.execute(f"SELECT * FROM eintraege WHERE id = ? AND {ZAEHLBAR_SQL}", (story,)).fetchone()
        if zeile is None:
            return aus
        eintrag = dict(zeile)
        berichtet = integration.berichtet(db, eintrag)
        for k in _formen(db, story):
            if not ist_messlauf_form(k["messung"]) or not kern.plattform_zaehlt(k) or ergebnis_am_stand(db, story, k, berichtet) is not None:
                continue
            ergebnis, grund = _messlauf_zaehlen(db, story, k, berichtet, m)
            if ergebnis:
                faellig = True
                continue
            neu = _messlauf_anstossen(db, eintrag, k, berichtet, m)
            aus += [f"{story}:{k['schluessel']} {neu} angestoßen"] if neu else []
            if not neu and not messlauf.offen_an(db, story):
                _ohne_ergebnis_melden(db, eintrag, k, berichtet, grund, m)
    if faellig:
        aus += filter(None, [nach_prueflauf(story, {"status": "DECIDED", "daten": {"ergebnis": "gruen", "runde": eintrag["runde"], "messlauf": True}})])
    return aus


# --- M-6, M-7 und M-5 am Stand der Plattform (S-477, S-532) -------------------------------------

def _messregeln():
    """`operator/werkzeuge/messregeln.py` dieses Gerüsts als Modul."""
    import importlib.util
    import planung
    auswertung_geprueft()  # S-535: `messregeln.py` lädt das Auswertungsskript beim Import, also vorher Fremdprüfung und Probe
    spec = importlib.util.spec_from_file_location("messregeln_plattform", planung.PRODUKT_WURZEL / "operator" / "werkzeuge" / "messregeln.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def messereignisse(db, ziel, kette):
    """Die Ereignisse für M-6 aus der Datenbank: Messschritte am Ziel (ohne vor dem Beginnen abgelehnte) und die Abnahme der letzten Story aus der Nachweiskette. Eine Abnahme
    ohne Eintrag zählt nicht. Bei gleicher Sekunde steht das Anlegen vorn, also gegen den Messenden."""
    stories = db.execute(f"SELECT id, status FROM eintraege WHERE ebene = 'story' AND id IN ({kern.NACHFAHREN_SQL})", (ziel,)).fetchall()
    abgenommen = {z["id"] for z in stories if z["status"] == "abgenommen"}
    zeiten = {e["daten"].get("id"): e["ts"] for e in kette
              if e["art"] in ("backlog.abnehmen", "backlog.buendel_schliessen") and e["ergebnis"] == "DECIDED" and e["daten"].get("id") in abgenommen}
    ereignisse = []
    if abgenommen and set(zeiten) == abgenommen and all(z["status"] in ("abgenommen", "verworfen") for z in stories):
        ereignisse.append((max(zeiten.values(), key=kern.zeit_lesen), 1, "stories_abgenommen", ""))
    for z in db.execute("SELECT kriterium, erstellt, entschieden, status FROM aussenschritte WHERE art = 'messung' AND bezug = ? "
                        "AND (status <> 'abgelehnt' OR begonnen <> '') ORDER BY rowid", (ziel,)).fetchall():
        eintrag, _, schluessel = z["kriterium"].rpartition(":")
        if eintrag != ziel:  # das Kriterium eines Epics oder Features unter dem Ziel
            continue
        ereignisse.append((z["erstellt"], 0, "angelegt", schluessel))
        if z["status"] == "abgeschlossen":
            ereignisse.append((z["entschieden"], 2, "abgeschlossen", schluessel))
    return [(art, k) for _, _, art, k in sorted(ereignisse, key=lambda e: (kern.zeit_lesen(e[0]), e[1]))]


def _m7(mr, stand):
    """{} ohne k1 und k14 am Ziel, sonst der Ausgang von k14 nach M-7 aus den eingetragenen Ergebnissen. Hat eines kein gültiges oder ein veraltetes Ergebnis
    (S-529), gibt es keinen Ausgang: `ergebnis_ungueltig`, wie im Werkzeug."""
    status = {k: stand[k]["status"] for k in ("k1", "k14") if k in stand}
    if len(status) < 2:
        return {}
    ungueltig = [k for k in status if status[k] not in ("erfuellt", "nicht_erfuellt") or stand[k].get("veraltet")]
    if ungueltig:
        return {"k14": "ergebnis_ungueltig", "eingetragen": status["k14"], "grund": [f"ergebnis_ungueltig:{k}" for k in ungueltig]}
    aus = mr.ausgang_k14({"ergebnis": status["k1"]}, {"ergebnis": status["k14"], "grund": []})
    return {"k14": aus["ergebnis"], "eingetragen": status["k14"], "grund": aus["grund"]}


def _endstand(mr, messungen, repo, kriterien):
    """S-532: M-5 und M-7, immer im strengen Modus. Jede Zeile wird gegen den Messlauf in der Datenbank dieser Firma gerechnet, ein freier Pfad zählt nicht."""
    gruende = mr.endstand_pruefen(messungen, repo, kriterien, nur_messlauf=True)
    for k, zeile in sorted(mr.gueltige(messungen, repo, nur_messlauf=True).items()):
        if k in kriterien:
            try:
                stimmt = mr.messlauf_beleg(kern.db_pfad(), zeile["messlauf"]) == (zeile["commit"], zeile["sha256_junit"])
            except mr.MessregelFehler:
                stimmt = False
            gruende += [] if stimmt else [f"beleg_abweichend:{k}"]
    return sorted(gruende)


@kern.antwortet
def messregeln_pruefen_mensch(mensch, ziel, wellen, messungen="", repo=""):
    """`./firma messregeln pruefen Z-n --wellen "k2,k3;k1" [--messungen <Datei> --repo <Arbeitsbaum>]` (S-477, S-532): nur der Gründer im eigenen Terminal. Rechnet M-6
    und M-7 aus dem Stand der Plattform, mit der Messungsdatei auch den Endstand. Die Wellen gibt der Aufruf an, gespeichert wird nichts davon. Ändert an der Firma
    nichts; die Messungsdatei bekommt wie bei jedem Lesen die fälligen Widerrufe (M-5)."""
    import handlung_weg
    handlung_weg.lesen_nur_terminal(mensch, "messregeln.pruefen")
    kern.pflicht(ziel=ziel, wellen=wellen)
    if bool(messungen) != bool(repo):
        raise kern.Verweigert("messungen_und_repo")
    listen = [[k.strip() for k in welle.split(",")] for welle in wellen.split(";")]
    if not all(k for welle in listen for k in welle):
        raise kern.Verweigert("wellen_ungueltig", erwartet="k2,k3;k1")
    mr = _messregeln()
    with kern.lesen() as db:
        zeile = db.execute("SELECT ebene FROM eintraege WHERE id = ?", (ziel,)).fetchone()
        if zeile is None or zeile["ebene"] != "ziel":
            raise kern.Verweigert("ziel_unbekannt", ziel=ziel)
        stand = ergebnisse.ergebnisse_aktuell(db, ziel)
        m6 = mr.reihenfolge_pruefen(list(stand), listen, messereignisse(db, ziel, kern.nachweise_lesen()))
    m7 = _m7(mr, stand)
    ende = None
    if messungen:
        try:
            ende = _endstand(mr, messungen, repo, list(stand))
        except (ValueError, OSError) as fehler:
            import sicherung  # spät; der Befehl bekommt echte Pfade, die Weigerung und die Kette nie
            raise kern.Verweigert("messungen_unlesbar", ursache=sicherung.bereinigen(str(fehler))[:200]) from None
    erfuellt = m6["ergebnis"] == "erfuellt" and not (m7 and m7["k14"] != m7["eingetragen"]) and not ende
    return {"ziel": ziel, "ergebnis": "erfuellt" if erfuellt else "nicht_erfuellt", "m6": m6, "m7": m7, "endstand": ende}
