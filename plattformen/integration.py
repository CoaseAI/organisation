"""Weg in den Hauptzweig (Eintrag 040, Richtung Gruender 2026-11-04: „Gerne den Weg auf den Hauptzweig gehen. Keine parallelen Stränge mehr.“).

Eine Story mit Arbeitsbaum steht beim fertigen Bericht auf dem Hauptzweig ihres Produkts (der ausgecheckte Zweig in `produkte/<produkt>`, meist `main`).
Der fertige Bericht hält den Stand je Produkt fest (`berichtsstaende`). Jede Stufe danach prüft gegen genau diesen Stand, und die Abnahme spult den Hauptzweig
per Fast-Forward auf ihn vor, nie auf einen späteren HEAD. Ein ungültiger Arbeitsbaum (falscher Zweig, losgelöst, ohne Commit) gilt nie als „kein Code“.
Ist der Hauptzweig inzwischen weiter oder hat sich der Stand geändert, geht die Story an den T-UT zurück. So gibt es je Produkt einen Strang.
Das ist der Hauptzweig der Firma; den Weg nach GitHub geht weiterhin nur Gruender (Stufe 2, im Produkt mit Eintrag in `ops/decisions/`).
Eintrag 049: Ein Produkt kann auch nur in der Firma leben, als lokales Git ohne Remote (`produkt_anlegen_mensch`, Register unter `laufzeit/overlay/produkte/`).
Der Weg in den Hauptzweig arbeitet nur mit lokalen Refs und gilt für solche Produkte unverändert; ein Übernahmepaket gibt es für sie nicht (`nur_in_der_firma`).
Eintrag 054, Teil C: `./firma produkt abgleichen <produkt>` holt den Commit, auf dem `geruest/` steht, nach `refs/geruest/kopf` im Produkt (Kopie des Gerüsts), ohne
den Hauptzweig zu bewegen; eine Story führt ihn zusammen, die Abnahme spult vor. Der Ref ist Bequemlichkeit, kein Beleg.
Härtung zu Eintrag 054: Jeder git-Aufruf hier geht über `prueflauf._git` und damit erst nach `prueflauf.git_konfiguration_pruefen`. Eine unsichere
Konfiguration im Produkt verweigert fail-closed (`git_konfiguration_unsicher`); `unsicher_melden` meldet sie einmal an Stab und Gruender.
0.13.0, Block 6 (Eintrag 060, lockert Eintrag 040): Ist der Hauptzweig nach dem fertigen Bericht weiter, arbeitet der Takt ihn ohne Modell ein, wenn dafür
kein Urteil nötig ist (`einarbeitbar`, `einarbeiten`); sonst geht die Story wie bisher an den T-UT zurück.
Nachprüfung zu 0.13.0, N-1: Vor jedem Einarbeiten und vor jedem Vorspulen prüft `objekte_pruefen` die Objektdatenbank des Produkts mit `git fsck`, fail-closed
(`objekte_unecht`); `unsicher_melden` meldet es einmal an Stab und Gruender. S-672: fsck läuft vor der Transaktion (`objekte_vorab`, `objekte_verlangen`).
"""
import contextlib
import fnmatch
import functools
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import traceback
import unicodedata
from datetime import timedelta
from pathlib import Path

import bus
import festpruefung
import handlung_weg
import kern
import mergequeue
import planung
import prueflauf

OHNE_HOOKS = ("-c", "core.hooksPath=/dev/null")  # Die Plattform läuft hier außerhalb der Sandbox; ein Hook aus dem Produkt soll dabei nicht laufen.
GERUEST_REF = "refs/geruest/kopf"  # Eintrag 054: Stand des laufenden Gerüsts im Produkt, geholt von `geruest_holen_mensch`
# Eintrag 054: Beim Holen nur das Dateiprotokoll. Der Fetch läuft mit Gruenders Rechten und liest die `.git/config` des Produkts, die alle Arbeitsbäume teilen.
# Zwei Schlüssel daraus führen beim Fetch einen Befehl aus (nachgestellt mit git 2.53): `core.alternateRefsCommand` (mit `objects/info/alternates`) und
# `core.fsmonitor`. Beide überschreibt der Aufruf; Alternates verweigert `geruest_holen_mensch` vorher.
NUR_DATEI = ("-c", "protocol.allow=never", "-c", "protocol.file.allow=always", "-c", "core.alternateRefsCommand=", "-c", "core.fsmonitor=false")
GRUND_UNSICHER = "git_konfiguration_unsicher"  # Härtung zu 054, siehe `prueflauf.GIT_UNSICHER`
ORG_VERSION = re.compile(r'^version:\s*"?(\d+)\.(\d+)\.(\d+)"?\s*(#.*)?$', re.M)  # wie zustimmung.VERSION_ZEILE; integration importiert zustimmung nicht
# Nachprüfung zu 0.13.0, N-1 (Rest von R1-1, OFFEN.md b6-17): Ein Skript mit Schreibrecht auf `produkte/<p>/.git` (e049-19) überschreibt das lose Objekt eines
# inneren Commits von main mit einem Commit gleichen Namens, dessen Elter der alte Stand der Story ist. git prüft den Hash innerer Commits beim Lesen nicht:
# merge-base lieferte den alten Stand, merge-tree den Baum von main, und `_baum_nachpruefen` rechnete auf demselben Graphen (nachgestellt mit git 2.53).
# `git fsck` rechnet den Hash jedes Objekts nach, lose und gepackt, und meldet die Abweichung. Es läuft in `produkte/<p>`; ein Arbeitsbaum teilt dessen
# `objects/` (fsck im Arbeitsbaum fände dasselbe, nachgestellt). Ohne commit-graph (`sicherung.GIT_IMMER`), ohne `--strict`, `--no-dangling` (lose Enden nach
# einem zurückgenommenen Merge sind kein Befund). `fsck.skipList` blendet einen falschen Hash nicht aus (nachgestellt).
# S-672 (Nachtrag des Architekten, 27.11.): fsck läuft vor der Datenbank-Transaktion (`objekte_vorab`), nie in ihr; die Transaktion liest nur das an HEAD und
# Packliste gebundene Ergebnis (`objekte_verlangen`). Befund Architekt: nach dem Räumen unter Last (50 bei 12 Kernen) 19 bis 27 s, zu viel für die frühere
# Grenze von 25 s. Die Grenze ist `platforms.fsck_zeit_s` (Standard FSCK_ZEIT_S). `zeitlimit` und `git` (nicht gestartet, durch Signal beendet) sind Befunde
# über die Infrastruktur, nicht über die Objekte: kein `objekte_unecht`, keine Rückgabe, FSCK_VERSUCHE Versuche im Abstand von FSCK_ABSTAND_S, danach eine
# Nachricht an den Architekten. Fail-closed bleibt: Ohne vollständigen fsck mit Ergebnis sauber wird weder eingearbeitet noch vorgespult.
# S-655 (Zeit von fsck und Arbeitsbäume): Ohne Argumente liest fsck zusätzlich je Arbeitsbaum Index, HEAD und Reflog, die Laufzeit wächst also mit der Zahl
# der Arbeitsbäume. Gemessen am 26.11.2026 mit dem Aufruf ohne Argumente: beim Architekten an einer Kopie mit 162 Arbeitsbäumen 64 s, ohne die
# abgeschlossenen 17 bis 21 s; am Produkt nach dem Entfernen von 126 Arbeitsbäumen 9 s. Mit Köpfen als Argumenten liest fsck diese Daten nicht. Darum
# übergibt `objekte_pruefen` jedes Ziel von `for-each-ref` und den HEAD des Hauptrepos (`_fsck_koepfe`). Den Hash jedes Objekts der Objektdatenbank, lose
# und gepackt, rechnet fsck unabhängig von den Argumenten nach (N-1). Fehlende Objekte findet es von diesen Köpfen aus. Nicht mehr Köpfe sind Indizes und
# Reflogs, auch die des Hauptrepos (OFFEN.md, s655-1). Das Verhältnis mit 150 Arbeitsbäumen misst `tests/test_arbeitsbaum_fsck.py`. Wie lange fsck über die
# Objektdatenbank selbst braucht, ändert S-655 nicht; dafür gilt die Grenze aus S-672.
GRUND_OBJEKTE = "objekte_unecht"
# `--no-references`: Sonst startet fsck zusätzlich `git refs verify`, die Prüfung des Formats der Ref-Datenbank, nicht der Objekte (OFFEN.md, s655-4). ML-1038
# maß ohne die Option noch Faktor 1,51. S-773 (Eintrag 093): Ein git, das die Option nicht kennt (2.47.3 im Mess-Image), bricht vor jeder Prüfung mit der
# Aufrufhilfe ab (Ende 129, nennt die Option). Nur dann läuft derselbe fsck ohne sie (`_fsck`); *Annahme:* Ein solches git startet in fsck kein
# `refs verify`, es prüft also dasselbe. Jedes andere Ende ungleich 0 bleibt `fsck` (fail-closed).
FSCK = ("fsck", "--no-dangling", "--no-progress", "--no-references")
OPTION_UNBEKANNT = 129  # Ende von git bei falschem Aufruf
FSCK_ZEIT_S = 180  # Standard, wenn `platforms.fsck_zeit_s` fehlt oder keine ganze Zahl über 0 ist; Messungen zu fsck im Block darüber
REFS_ZEIT_S = 30  # je Aufruf von `_fsck_koepfe` (zwei). *Annahme*, nicht gemessen; seit S-672 läuft das außerhalb der Transaktion, ein Ablauf ist `zeitlimit`
FSCK_VERSUCHE = 3  # Versuche in Folge mit Befund der Infrastruktur, danach Nachricht an den Architekten
FSCK_ABSTAND_S = 120
FSCK_RUHE_S = 3600  # *Annahme:* Nach der Meldung versucht ein Aufrufer es höchstens stündlich neu; der Takt wiederholt dann nicht mehr von sich aus
INFRA = ("zeitlimit", "git")
ZEIT_MARKE = "fsckzeit:"  # `fsckzeit:<produkt>` in takt_versuche: anzahl = Versuche in Folge, zustand = `<Zeit des letzten>|<ursache>`
GRUND_ZEIT = "objekte_zeitlimit"
GRUND_UNGEPRUEFT = "objekte_ungeprueft"
GRUENDE_WARTEN = (GRUND_ZEIT, GRUND_UNGEPRUEFT)  # zählen im Takt nicht als Versuch ohne Wirkung
ARCHITEKT = "unternehmensarchitekt"
REPACK_ZEIT_S = 600
OBJEKTE_MARKE = "gitobjekte:"  # `gitobjekte:<produkt>` in takt_versuche: einmal gemeldet, bis fsck wieder sauber ist (`takt._marken_raeumen`)


def _repo(produkt):
    return kern.home() / "produkte" / produkt


def _git(ordner, *teile, **rest):
    return prueflauf._git(ordner, *OHNE_HOOKS, *teile, **rest)


def _fsck_koepfe(repo):
    """S-655: Die Köpfe für fsck: jedes Ziel von `for-each-ref` und der HEAD des Hauptrepos. Liefert (Köpfe, "") oder (None, Ursache): `fsck`, wenn sich die
    Refs nicht sauber lesen lassen, `git`, wenn ein Signal git beendet hat (S-672: Befund über die Infrastruktur; sonst fiele der HEAD still weg). git
    übergeht einen kaputten Ref mit einer Warnung und Ende 0; ohne Argument für ihn sähe fsck ihn nicht mehr als Kopf, darum zählt jede Ausgabe auf stderr."""
    refs = prueflauf._git(repo, *OHNE_HOOKS, "for-each-ref", "--format=%(objectname)", zeit=REFS_ZEIT_S)
    if refs.returncode < 0:
        return None, "git"
    if refs.returncode != 0 or refs.stderr.strip():
        return None, "fsck"
    kopf = prueflauf._git(repo, *OHNE_HOOKS, "rev-parse", "--verify", "-q", "HEAD", zeit=REFS_ZEIT_S)  # ohne Commit: leer
    if kopf.returncode < 0:
        return None, "git"
    return sorted({*refs.stdout.split(), *kopf.stdout.split()}), ""


def _fsck(repo, koepfe):
    """S-773: `git fsck` mit FSCK; kennt git `--no-references` nicht, noch einmal ohne diese Option."""
    antwort = prueflauf._git(repo, *OHNE_HOOKS, *FSCK, *koepfe, zeit=fsck_zeit_s())
    if antwort.returncode == OPTION_UNBEKANNT and "no-references" in antwort.stderr:
        ohne = [teil for teil in FSCK if teil != "--no-references"]
        antwort = prueflauf._git(repo, *OHNE_HOOKS, *ohne, *koepfe, zeit=fsck_zeit_s())
    return antwort


def objekte_pruefen(produkt):
    """N-1: Ist die Objektdatenbank von `produkte/<produkt>` echt? "" wenn `git fsck` ohne Befund endet, sonst die Ursache: `fsck` (Befund, auch ein nicht
    sauber lesbarer Ref), `zeitlimit` (nicht in `fsck_zeit_s` fertig, die Refs nicht in REFS_ZEIT_S gelesen) oder `git` (nicht gestartet oder durch ein
    Signal beendet). Die Ausgabe von fsck trägt Pfade und Hashes und geht nirgendwohin. Eine unsichere Git-Konfiguration verweigert vorher wie jeder Aufruf
    (`git_konfiguration_unsicher`). Ein Versuch, ohne Datenbank. fsck bekommt die Köpfe als Argumente (`_fsck_koepfe`, S-655); so liest es nichts je
    Arbeitsbaum aus dem Index. Ein Repo ohne jeden Kopf prüft es ohne Argumente."""
    try:
        koepfe, ursache = _fsck_koepfe(_repo(produkt))
        if ursache:
            return ursache
        antwort = _fsck(_repo(produkt), koepfe)
    except subprocess.TimeoutExpired:
        return "zeitlimit"
    except OSError:
        return "git"
    if antwort.returncode < 0:
        return "git"
    return "" if antwort.returncode == 0 else "fsck"


def fsck_zeit_s():
    """S-672: die Zeitgrenze von fsck in Sekunden aus `model/platforms.yaml`, sonst FSCK_ZEIT_S."""
    try:
        wert = kern.modell()["platforms"].get("fsck_zeit_s")
    except Exception:  # ohne lesbares Modell gilt der Standard
        return FSCK_ZEIT_S
    return wert if type(wert) is int and wert > 0 else FSCK_ZEIT_S


def objekte_stand(produkt):
    """S-672: der Stand, an den ein Ergebnis von fsck gebunden ist: HEAD und die Packliste (Name, Größe und Inode jeder `.pack` und `.idx`). Ohne
    Änderungszeit: git setzt sie beim erneuten Schreiben eines schon gepackten Objekts neu."""
    antwort = _git(_repo(produkt), "rev-parse", "--verify", "-q", "HEAD")
    packs = []
    try:
        with os.scandir(_repo(produkt) / ".git" / "objects" / "pack") as eintraege:
            for e in eintraege:
                if e.name.endswith((".pack", ".idx")):
                    werte = e.stat(follow_symlinks=False)
                    packs.append((e.name, werte.st_size, werte.st_ino))
    except FileNotFoundError:
        pass
    return (antwort.stdout.strip() if antwort.returncode == 0 else "", tuple(sorted(packs)))


def _zeit_lage(zeile):
    """Aus einer Zeile `fsckzeit:<produkt>`: {ursache, versuch, naechster_ab}."""
    ts, _, ursache = zeile["zustand"].partition("|")
    abstand = FSCK_ABSTAND_S if zeile["anzahl"] < FSCK_VERSUCHE else FSCK_RUHE_S
    naechster = kern.zeit_lesen(ts) + timedelta(seconds=abstand)
    return {"ursache": ursache, "versuch": zeile["anzahl"], "naechster_ab": naechster.isoformat(timespec="seconds")}


def zeit_wartet(produkt):
    """S-672: Läuft nach einem Befund der Infrastruktur noch der Abstand bis zum nächsten Versuch? Dann {ursache, versuch, naechster_ab}, sonst None."""
    with kern.lesen() as db:
        zeile = db.execute("SELECT zustand, anzahl FROM takt_versuche WHERE schluessel = ?", (f"{ZEIT_MARKE}{produkt}",)).fetchone()
    if zeile is None:
        return None
    lage = _zeit_lage(zeile)
    return lage if kern.jetzt() < kern.zeit_lesen(lage["naechster_ab"]) else None


def _zeit_buchen(produkt, ursache, von):
    """S-672: zählt die Befunde der Infrastruktur in Folge. Ein vollständiger fsck (sauber oder mit Befund) beendet die Folge. Beim FSCK_VERSUCHE-ten geht je
    Folge einmal eine Nachricht an den Architekten, nie an den Gründer. Liefert bei einem Befund der Infrastruktur {ursache, versuch, naechster_ab}."""
    marke = f"{ZEIT_MARKE}{produkt}"
    with kern.transaktion() as db:
        zeile = db.execute("SELECT anzahl, gemeldet FROM takt_versuche WHERE schluessel = ?", (marke,)).fetchone()
        if ursache not in INFRA:
            if zeile is not None:
                db.execute("DELETE FROM takt_versuche WHERE schluessel = ?", (marke,))
            return None
        anzahl, gemeldet = (zeile["anzahl"], zeile["gemeldet"]) if zeile else (0, 0)
        anzahl += 1
        melden = anzahl >= FSCK_VERSUCHE and not gemeldet
        stand = f"{kern.jetzt_iso()}|{ursache}"
        db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, ?, ?)",
                   (marke, stand, anzahl, int(bool(gemeldet or melden))))
        if melden:
            grund = (f"git fsck ist {anzahl}-mal in Folge nicht in {fsck_zeit_s()} s fertig geworden" if ursache == "zeitlimit"
                     else f"git fsck ließ sich {anzahl}-mal in Folge nicht ausführen")
            text = (f"Produkt {produkt}: {grund}. Das ist ein Befund über die Infrastruktur, nicht über die Objekte. Keine Story geht deshalb zurück; ohne "
                    f"vollständigen fsck wird weder eingearbeitet noch abgenommen ({GRUND_ZEIT}). Neuer Versuch durch Einarbeiten oder Abnahme frühestens nach "
                    f"{FSCK_RUHE_S // 60} Minuten. Prüfe die Last, die Größe der Objektdatenbank und `fsck_zeit_s` in model/platforms.yaml.")
            nachricht = bus.systemnachricht(db, von, ARCHITEKT, "info.system.notice", marke, text)
            kern.nachweis("integration.objekte_zeitlimit", {"produkt": produkt, "ursache": ursache, "versuche": anzahl, "nachrichten": [nachricht]},
                          "REFUSED", akteur=von, db=db)
        return _zeit_lage({"zustand": stand, "anzahl": anzahl})


def objekte_vorab(produkte, von="integration"):
    """S-672: fsck je Produkt vor der Datenbank-Transaktion. Nie in einer offenen Transaktion rufen: Es schreibt in einer eigenen. Liefert je Produkt den
    Befund für `objekte_verlangen`: {ursache, stand} und bei einem Befund der Infrastruktur {versuch, naechster_ab}, oder {fehler} (Weigerung, die erst in
    der Transaktion wirkt, damit die Reihenfolge der Gründe bleibt). Läuft der Abstand zum nächsten Versuch noch, startet kein fsck."""
    befunde = {}
    for produkt in sorted(set(produkte)):
        try:
            lage = zeit_wartet(produkt)
            if lage:
                befunde[produkt] = lage
                continue
            try:
                stand = objekte_stand(produkt)  # vor fsck: Ändert sich der Stand während der Prüfung, gilt ihr Ergebnis nicht
                ursache = objekte_pruefen(produkt)
            except (OSError, subprocess.TimeoutExpired):
                stand, ursache = None, "git"
            befunde[produkt] = {"ursache": ursache, "stand": stand, **(_zeit_buchen(produkt, ursache, von) or {})}
        except kern.Verweigert as fehler:
            befunde[produkt] = {"fehler": fehler}
    return befunde


def objekte_verlangen(produkt, befunde):
    """S-672: in der Transaktion, ohne fsck. Verweigert, wenn für das Produkt nicht ein vollständiger fsck mit Ergebnis sauber am jetzigen Stand (HEAD und
    Packliste) vorliegt (fail-closed): `objekte_unecht` nur bei einem Befund von fsck, `objekte_zeitlimit` bei der Infrastruktur, `objekte_ungeprueft`,
    wenn es kein Ergebnis gibt oder der Stand sich geändert hat."""
    befund = (befunde or {}).get(produkt)
    if befund is None:
        raise kern.Verweigert(GRUND_UNGEPRUEFT, produkt=produkt, ursache="kein_ergebnis", ersatz="Wiederhole den Schritt; dann läuft fsck neu.")
    if "fehler" in befund:
        raise befund["fehler"]
    ursache = befund["ursache"]
    if ursache in INFRA:
        raise kern.Verweigert(GRUND_ZEIT, produkt=produkt, ursache=ursache, versuch=befund.get("versuch"), hoechstens=FSCK_VERSUCHE,
                              naechster_ab=befund.get("naechster_ab"),
                              ersatz="fsck ist nicht vollständig gelaufen (Infrastruktur, kein Befund über die Objekte). Wiederhole den Schritt ab "
                                     f"naechster_ab. Nach {FSCK_VERSUCHE} Versuchen meldet die Plattform es dem Architekten.")
    if ursache:
        objekte_verweigern(produkt, ursache)
    if objekte_stand(produkt) != befund["stand"]:
        raise kern.Verweigert(GRUND_UNGEPRUEFT, produkt=produkt, ursache="stand_geaendert",
                              ersatz="HEAD oder Packliste haben sich seit fsck geändert. Wiederhole den Schritt; dann läuft fsck neu.")


def repacken(produkt):
    """S-672: `git repack -d` im Produkt (lose Objekte in ein Pack, danach entfernt). "" bei Erfolg, sonst `zeitlimit`, `git`, `repack` oder der Grund
    einer Weigerung (unsichere Git-Konfiguration)."""
    try:
        antwort = prueflauf._git(_repo(produkt), *OHNE_HOOKS, "repack", "-d", "-q", zeit=REPACK_ZEIT_S)
    except subprocess.TimeoutExpired:
        return "zeitlimit"
    except OSError:
        return "git"
    except kern.Verweigert as fehler:
        return fehler.grund
    return "" if antwort.returncode == 0 else "repack"


def objekte_verweigern(produkt, ursache):
    raise kern.Verweigert(GRUND_OBJEKTE, produkt=produkt, ursache=ursache,
                          ersatz=f"Gruender prüft `git -C produkte/{produkt} fsck --no-dangling` und stellt die Objekte aus einer Sicherung oder dem Remote wieder "
                                 "her. Bis dahin arbeitet der Takt in diesem Produkt nicht ein, und keine Abnahme spult vor.")


def _objekte_melden(db, produkt, ursache, von):
    """N-1: einmal je Produkt (Marke `gitobjekte:<produkt>`, bis fsck wieder sauber ist) an Stab und Gruender, mit Nachweis, in der Transaktion `db`. Nennt die
    Ursache, nie die Ausgabe von fsck. Liefert die Kennungen der Nachrichten oder []."""
    produkt = produkt if prueflauf.NAME.fullmatch(produkt or "") else "?"
    marke = f"{OBJEKTE_MARKE}{produkt}"
    if db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (marke,)).fetchone():
        return []
    db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 1)", (marke, ursache))
    grund = {"fsck": "git fsck meldet Fehler: Mindestens ein Objekt ist nicht, was sein Name sagt, oder fehlt"}.get(ursache, ursache)
    text = (f"Die Plattform arbeitet in Produkt {produkt} nicht mehr ein und spult nicht vor: {grund} (Objektdatenbank unter produkte/{produkt}/.git). Ein "
            "überschriebenes Commit-Objekt gibt einem Commit andere Eltern, dann rechnete git auf einem verfälschten Graphen, und ein Merge oder Vorspulen "
            f"verlöre Arbeit. Einarbeiten geht an den T-UT zurück, Abnahmen verweigern mit {GRUND_OBJEKTE}. Gruender prüft "
            f"`git -C produkte/{produkt} fsck --no-dangling` und stellt die Objekte aus einer Sicherung oder dem Remote wieder her. Der Stab klärt, welche "
            "Story das Git-Verzeichnis beschrieben hat.")
    nachrichten = [bus.systemnachricht(db, von, an, "info.system.notice", marke, text) for an in ("stabs-agent", "gruender")]
    kern.nachweis("integration.objekte_unecht", {"produkt": produkt, "ursache": ursache, "nachrichten": nachrichten}, "REFUSED", akteur=von, db=db)
    return nachrichten


def unsicher_melden(fehler, von="integration"):
    """Härtung zu 054: Eine Weigerung `git_konfiguration_unsicher` geht einmal je Produkt und Befund an Stab und Gruender, nach dem Muster von
    `takt._hauptzweig_melden`: Marke `gitkonfig:<produkt>:<klassen>` in `takt_versuche`, Systemnachricht, Nachweis, in einer eigenen Transaktion. Nur rufen,
    wenn keine Transaktion offen ist, also nachdem die Weigerung aus ihr heraus ist (sonst nähme der Rollback die Nachricht mit oder BEGIN IMMEDIATE wartete).
    Die Nachricht nennt Klassen, nie rohe Schlüssel oder Werte. Scheitert die Meldung, bleibt die Weigerung. Liefert die Kennungen der Nachrichten oder [].
    Nachprüfung zu 0.13.0, N-1: ebenso `objekte_unecht` (`_objekte_melden`, Marke `gitobjekte:<produkt>`)."""
    if isinstance(fehler, kern.Verweigert) and fehler.grund == GRUND_OBJEKTE:
        try:
            with kern.transaktion() as db:
                return _objekte_melden(db, str(fehler.daten.get("produkt") or ""), str(fehler.daten.get("ursache") or ""), von)
        except Exception:
            traceback.print_exc(file=sys.stderr)
            return []
    if not isinstance(fehler, kern.Verweigert) or fehler.grund != GRUND_UNSICHER:
        return []
    produkt = str(fehler.daten.get("produkt") or "")
    produkt = produkt if prueflauf.NAME.fullmatch(produkt) else "?"
    ordner = str(fehler.daten.get("ordner") or "")
    klassen = sorted(str(k) for k in fehler.daten.get("schluessel") or [])
    marke = f"gitkonfig:{produkt}:{','.join(klassen)}"
    # Blinde Prüfung 0.13.0, R1-1 und R1-3: Klassen mit `/` und `shallow` sind Dateien oder Refs im Git-Verzeichnis, keine Schlüssel.
    text = (f"Die Plattform ruft in Produkt {produkt} kein git mehr auf: Die Git-Konfiguration oder das Git-Verzeichnis ({ordner or 'produkte/' + produkt}) "
            f"enthält {', '.join(klassen) or 'Unlesbares'}. Darüber startete git mit Gruenders Rechten einen Befehl, läse fremde Konfiguration oder Attribute oder "
            "rechnete auf einem verfälschten Commit-Graphen (Ersatzobjekte, Grafts, shallow). Abnahmen, Vorspulen, Einarbeiten, Berichte, Prüfläufe und "
            f"Abgleich dieses Produkts verweigern mit {GRUND_UNSICHER}. Gruender prüft `git -C produkte/{produkt} config --list --show-origin` und entfernt die "
            "Schlüssel; Klassen mit `/` und `shallow` sind Dateien oder Refs unter `.git` (`refs/replace/` samt `packed-refs`, `info/grafts`, `shallow`, "
            "`info/attributes`), die er prüft und entfernt. Der Stab klärt, welche Story sie gesetzt hat.")
    try:
        with kern.transaktion() as db:
            if db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (marke,)).fetchone():
                return []
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, '', 0, 1)", (marke,))
            nachrichten = [bus.systemnachricht(db, von, an, "info.system.notice", f"gitkonfig:{produkt}", text) for an in ("stabs-agent", "gruender")]
            kern.nachweis("integration.git_konfiguration_unsicher", {"produkt": produkt, "ordner": ordner, "schluessel": klassen, "nachrichten": nachrichten},
                          "REFUSED", akteur=von, db=db)
        return nachrichten
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return []


def meldet(funktion):
    """Unter `@kern.antwortet` oder `@kern.werkzeug`: Endet die Funktion mit `git_konfiguration_unsicher` oder `objekte_unecht` (N-1), meldet
    `unsicher_melden` das, wenn ihre Transaktionen schon zu sind. Die Weigerung geht unverändert weiter."""
    @functools.wraps(funktion)
    def huelle(*args, **kwargs):
        try:
            return funktion(*args, **kwargs)
        except kern.Verweigert as fehler:
            unsicher_melden(fehler)
            raise
    return huelle


def hauptzweig(produkt):
    """Name des ausgecheckten Zweigs in `produkte/<produkt>`, sonst None (losgelöster HEAD, kein Repo)."""
    antwort = _git(_repo(produkt), "symbolic-ref", "-q", "--short", "HEAD")
    name = antwort.stdout.strip() if antwort.returncode == 0 else ""
    return name or None


def befehl(story, produkt):
    """Die Git-Form, die ein T-UT mit Shell nutzen darf: relativer Pfad, `-C` vorneweg (`profile._GIT_ARBEIT`). Seit 0.15.0 (Baustein b, B4) nur lesend;
    committen und einarbeiten gehen über `werkstatt.commit_erstellen` und `werkstatt.einarbeiten_anfordern`."""
    return f"git -C werkstatt/{story}/{produkt}"


def ungueltig(baeume):
    """Arbeitsbäume, die nicht geprüft werden können: falscher Zweig, losgelöst, ohne Commit, fremd."""
    return [{"produkt": b["produkt"], "grund": b["grund"]} for b in baeume if b.get("grund")]


def _drauf(produkt, zweig, commit):
    return _git(_repo(produkt), "merge-base", "--is-ancestor", f"refs/heads/{zweig}", commit).returncode == 0


def stand(baeume):
    """Je Arbeitsbaum mit Commit: {produkt, commit, zweig, auf_hauptzweig}. Liest nur."""
    ergebnis = []
    for baum in baeume:
        if not baum.get("commit"):
            continue
        zweig = hauptzweig(baum["produkt"])
        ergebnis.append({"produkt": baum["produkt"], "commit": baum["commit"], "zweig": zweig, "auf_hauptzweig": bool(zweig) and _drauf(baum["produkt"], zweig, baum["commit"])})
    return ergebnis


def ohne_hauptzweig(baeume):
    """Produkte, in denen kein Zweig ausgecheckt ist. Dann kann niemand den Hauptzweig einarbeiten; das muss Gruender richten."""
    return sorted({s["produkt"] for s in stand(baeume) if not s["zweig"]})


def veraltet(baeume):
    """Produkte mit Hauptzweig, dessen Stand nicht im Story-Zweig steckt."""
    return [s for s in stand(baeume) if s["zweig"] and not s["auf_hauptzweig"]]


def fehlt_nachweislich(baeume):
    """S-1276 (BF-546): Produkte, deren Hauptzweig nachweislich nicht im Story-Zweig steckt. Anders als `veraltet` belegt nur `merge-base --is-ancestor`
    mit Exit 1 etwas, ohne Ersatzobjekte. Ein ungültiger Arbeitsbaum, kein Arbeitsbaum, kein Hauptzweig oder ein git-Fehler belegen nichts. Liest nur."""
    if ungueltig(baeume):
        return []
    fehlt = []
    for baum in baeume:
        zweig = hauptzweig(baum["produkt"]) if baum.get("commit") else None
        if zweig and _git(_repo(baum["produkt"]), *OHNE_ERSATZ, "merge-base", "--is-ancestor", f"refs/heads/{zweig}", baum["commit"]).returncode == 1:
            fehlt.append(baum["produkt"])
    return fehlt


def hauptzweig_commit(produkt):
    """S-489 (A-k7, H-24): Der Commit, auf dem der Hauptzweig von produkte/<produkt> steht, sonst None (kein Zweig, kein Commit, kein Repo). Liest nur; eine
    unsichere Git-Konfiguration verweigert wie jeder Aufruf fail-closed (`git_konfiguration_unsicher`), jeder andere Fehler zählt als None."""
    try:
        zweig = hauptzweig(produkt)
        if not zweig:
            return None
        antwort = _git(_repo(produkt), "rev-parse", "--verify", "-q", f"refs/heads/{zweig}")
    except OSError:
        return None
    return antwort.stdout.strip() if antwort.returncode == 0 else None


def geaenderte_dateien(baum):
    """Pfade, die der Story-Zweig gegenüber dem Hauptzweig ändert. None, wenn Git es nicht sagen kann: Das Fachreview gilt dann vorsorglich (fail-closed)."""
    zweig = hauptzweig(baum["produkt"])
    if not zweig or not baum.get("commit"):
        return None
    # -z: Sonst setzt git Pfade mit Umlauten in Anführungszeichen und schreibt sie oktal (core.quotepath)
    antwort = _git(baum["ordner"], "diff", "--name-only", "-z", "--no-renames", f"refs/heads/{zweig}...{baum['commit']}")
    if antwort.returncode != 0:
        return None
    return [z for z in antwort.stdout.split("\0") if z]


def berichtet(db, eintrag):
    """Der beim fertigen Bericht dieser Runde festgehaltene Stand {produkt: commit}."""
    return {z["produkt"]: z["commit_hash"] for z in db.execute("SELECT produkt, commit_hash FROM berichtsstaende WHERE story = ? AND runde = ?", (eintrag["id"], eintrag["runde"]))}


def festhalten(db, eintrag, bericht, baeume):
    for baum in baeume:
        if baum.get("commit"):
            db.execute("INSERT OR REPLACE INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, ?, ?, ?, ?)",
                       (eintrag["id"], eintrag["runde"], baum["produkt"], baum["commit"], bericht, kern.jetzt_iso()))


def abweichung(db, eintrag, baeume):
    """Unterschiede zwischen dem berichteten Stand und den Arbeitsbäumen jetzt. Leer heißt: geprüft wird, was berichtet wurde."""
    soll = berichtet(db, eintrag)
    ist = {b["produkt"]: b["commit"] for b in baeume if b.get("commit")}
    unterschiede = [f"{u['produkt']}:{u['grund']}" for u in ungueltig(baeume)]
    unterschiede += [f"{p}:neuer_commit" for p, c in soll.items() if p in ist and ist[p] != c]
    unterschiede += [f"{p}:arbeitsbaum_fehlt" for p in soll if p not in ist and not any(b["produkt"] == p for b in baeume)]
    unterschiede += [f"{p}:nicht_berichtet" for p in ist if p not in soll]
    return sorted(set(unterschiede))


def vorspulen(story, ziele, befunde=None, *, db):
    """Fast-Forward des Hauptzweigs jedes Produkts auf den berichteten Commit. `ziele` ist {produkt: commit}. Verweigert ohne Änderung, wenn ein Produkt
    keinen Hauptzweig hat, nicht sauber ist oder der Hauptzweig nicht im Commit steckt. Liefert [{produkt, zweig, alt, neu}] für `zuruecksetzen`.
    Nachprüfung zu 0.13.0, N-1: zuerst der Befund von fsck (`befunde` aus `objekte_vorab`, S-672), sonst `objekte_unecht`; ein überschriebener innerer
    Commit des Story-Zweigs ließe den Hauptzweig sonst im Commit stecken scheinen, und das Vorspulen nähme dessen Arbeit zurück.
    S-704: `db` ist die offene Schreibtransaktion. Hat eine andere Story einen der Hauptzweige reserviert, verweigert es `hauptzweig_reserviert`, auf jedem
    Weg (auch `integrieren_mensch`), ohne Rückgabe."""
    offen = planung.vorgaenger_offen(db, story)  # S-705 (d): auf jedem Weg, auch `integrieren_mensch`
    if offen:
        raise kern.Verweigert("vorgaenger_offen", vorgaengerinnen=offen)
    offen = planung.feature_abhaengig_offen(db, story)  # S-505 (G-3)
    if offen:
        raise kern.Verweigert("abhaengigkeit_offen", vorgaengerinnen=offen)
    mergequeue.verlangen(db, kern.modell(), story, ziele)
    import etappenlauf  # spät: etappenlauf kennt über messlauf diese Datei
    etappenlauf.stopp_verlangen(db, story, ziele)  # S-473 (A-k24 Teil 5): roter Etappenlauf, Merge-Stopp
    return _spulen(ziele, befunde)


def _spulen(ziele, befunde):
    """Der Teil von `vorspulen` ohne Story (Notfallpatch 0.19.0-2: auch `geruest_vorspulen_mensch`): je Produkt fsck-Befund, Hauptzweig, im Ziel, sauber;
    dann `merge --ff-only` im Checkout des Hauptzweigs (so bleiben Index und Arbeitsbaum des Produkts stimmig), bei einem Fehler alles zurück."""
    plan = []
    for produkt, commit in sorted(ziele.items()):
        objekte_verlangen(produkt, befunde)
        zweig = hauptzweig(produkt)
        if not zweig:
            raise kern.Verweigert("kein_hauptzweig", produkt=produkt)
        if not _drauf(produkt, zweig, commit):
            raise kern.Verweigert("hauptzweig_weiter", produkt=produkt, ersatz=f"Den Hauptzweig ({zweig}) arbeitet die Plattform ein (Merge-Queue). Der T-UT arbeitet ihn nur nach einer Rückgabe, deren Text es "
                                       f"verlangt, ein, nie bei geändertem Stand oder `objekte_unecht`: `einarbeiten_anfordern` mit produkt {produkt} und quelle main, dann neu berichten. "
                                       "Ausnahme: Ist ein voller Lauf am eigenen Commit aus einem Grund der Umgebung rot (zum Beispiel sandbox_fehlt) und der Hauptzweig "
                                       "inzwischen weiter, arbeitet der Umsetzer ihn ohne Rückgabe ein und misst den neuen Commit voll.")
        # Ohne Untermodule und ohne fsmonitor: `status` stiege sonst in jedes befüllte Untermodul ab, dessen Konfiguration niemand prüft (Prüfung zu 054, Befund 3)
        sauber = _git(_repo(produkt), "-c", "core.fsmonitor=false", "status", "--porcelain", "--untracked-files=no", "--ignore-submodules=all")
        if sauber.returncode != 0 or sauber.stdout.strip():
            raise kern.Verweigert("produkt_nicht_sauber", produkt=produkt)
        plan.append((produkt, zweig, commit))
    erledigt = []
    try:
        for produkt, zweig, commit in plan:
            alt = _git(_repo(produkt), "rev-parse", "HEAD").stdout.strip()
            if _git(_repo(produkt), "merge", "--ff-only", "--quiet", commit).returncode != 0:
                raise kern.Verweigert("vorspulen_fehlgeschlagen", produkt=produkt)
            erledigt.append({"produkt": produkt, "zweig": zweig, "alt": alt, "neu": commit})
    except BaseException:
        zuruecksetzen(erledigt)
        raise
    return erledigt


def zuruecksetzen(erledigt):
    """Nur nach einem Fehler im selben Schritt: der Hauptzweig zurück auf den alten Commit, wenn er noch auf dem neuen steht. Ein Fehlschlag steht in der Kette.
    Härtung zu 054: Ist die Konfiguration inzwischen unsicher, läuft kein git; das zählt als Fehlschlag, nicht als neue Ausnahme im Aufräumen."""
    for e in reversed(erledigt):
        try:
            kopf = _git(_repo(e["produkt"]), "rev-parse", "HEAD").stdout.strip()
            ok = kopf == e["neu"] and _git(_repo(e["produkt"]), "reset", "--keep", "--quiet", e["alt"]).returncode == 0
        except kern.Verweigert as fehler:
            kopf, ok = fehler.grund, False
        if not ok:
            kern.nachweis("integration.zuruecksetzen_fehlgeschlagen", {**e, "kopf": kopf}, "REFUSED", akteur="takt")


def zurueckgeben(db, eintrag, text, art="hauptzweig", *, codes):
    """Der Takt gibt die Story zurück. Zählt wie eine Rückgabe nach dem Prüflauf nicht zu MAX_RUNDEN. 0.15.0: mit Art (`ergebnisse.RUECKGABE_ARTEN`).
    E7-b1: `codes` ist Pflicht, daraus setzt die Plattform die Ursache."""
    prueflauf._zurueckgeben(db, eintrag, text, art=art, codes=codes)
    if art == "hauptzweig" and GRUND_OBJEKTE not in codes:  # S-1277: bei objekte_unecht arbeitet der T-UT nie ein, also verlangt der Bericht nichts
        rueckgabe_stand_merken(db, eintrag["id"], hauptzweig_staende(eintrag["id"]), akteur="takt")
        mergequeue.kurz_halten(db, kern.modell(), eintrag["id"], eintrag["runde"])  # S-1397 (ADR 161): nur diese automatische Rückgabe


# S-1277 (OPL-304): Der Stand des Hauptzweigs bei einer Rückgabe der Art hauptzweig steht in der Kette, `daten.id` ist die Kennung der Rückgabe.
RUECKGABE_STAND = "integration.rueckgabe_hauptzweig"


def hauptzweig_staende(story):
    """{produkt: Commit des Hauptzweigs} je Arbeitsbaum mit Commit. Verweigert git (unsichere Konfiguration), ist nichts bekannt: {}."""
    try:
        staende = {b["produkt"]: hauptzweig_commit(b["produkt"]) for b in prueflauf.koepfe(story) if b.get("commit")}
    except kern.Verweigert:
        return {}
    return {p: c for p, c in staende.items() if c}


def letzte_rueckgabe(db, story):
    return db.execute("SELECT id, art, kriterium, grund, runde FROM rueckgaben WHERE eintrag = ? ORDER BY rowid DESC LIMIT 1", (story,)).fetchone()


def rueckgabe_stand_merken(db, story, staende, akteur=None):
    """In der Transaktion der Rückgabe, nach ihrer Zeile in `rueckgaben`."""
    zeile = letzte_rueckgabe(db, story)
    if staende and zeile and zeile["art"] == "hauptzweig":
        kern.nachweis(RUECKGABE_STAND, {"id": zeile["id"], "story": story, "staende": staende}, akteur=akteur, db=db)


def rueckgabe_stand(kennung):
    """{produkt: Commit} zur Rückgabe `kennung`, sonst {}."""
    return kern.nachweis_zeile(RUECKGABE_STAND, kennung).get("daten", {}).get("staende") or {}


def fehlt_seit_rueckgabe(story, baeume):
    """Produkte, in denen der Story-Zweig den Hauptzweig-Stand der letzten Rückgabe (nur Art hauptzweig) nicht enthält. Ein Stand, den der Hauptzweig selbst
    nicht mehr enthält, zählt nicht: Einarbeiten brächte ihn nie. Liest nur."""
    with kern.lesen() as db:
        zeile = letzte_rueckgabe(db, story)
    if not zeile or zeile["art"] != "hauptzweig":
        return []
    staende, fehlt = rueckgabe_stand(zeile["id"]), []
    for baum in baeume:
        produkt, soll = baum["produkt"], staende.get(baum["produkt"])
        zweig = hauptzweig(produkt) if soll and baum.get("commit") else None
        if not zweig:
            continue
        repo = _repo(produkt)
        if (_git(repo, *OHNE_ERSATZ, "merge-base", "--is-ancestor", soll, f"refs/heads/{zweig}").returncode == 0
                and _git(repo, *OHNE_ERSATZ, "merge-base", "--is-ancestor", soll, baum["commit"]).returncode != 0):
            fehlt.append(produkt)
    return sorted(fehlt)


def grund_hauptzweig(story, produkte):
    """0.15.0, Baustein b (B9): nennt das Werkzeug `einarbeiten_anfordern`, nicht mehr `git merge` (das verweigert der Guard)."""
    return ("Hauptzweig ist weiter. Arbeite ihn mit `einarbeiten_anfordern` (quelle main) ein, bei Konflikt Marken lösen und `commit_erstellen`, und berichte neu: "
            + "; ".join(f"{p['produkt']}: Zweig {p['zweig']} in werkstatt/{story}/{p['produkt']}" for p in produkte) + ".")


def grund_stand(unterschiede):
    return ("Der Stand hat sich nach dem fertigen Bericht geändert (" + ", ".join(unterschiede) + "). Geprüft wird nur, was berichtet ist: "
            "Arbeitsbaum auf story/<story>, mit `commit_erstellen` committen, neu berichten. Den Hauptzweig arbeitet die Plattform ein.")


def grund_pruefstand(reviews):
    """S-537: Nach dem Einarbeiten fehlt ein Pflicht-Review, das vor der Teamprüfung hätte stehen müssen."""
    return ("Der Takt hat den Hauptzweig eingearbeitet, und der neu gerechnete Prüfstand trägt die Prüfung nicht mehr: Am aktuellen Stand fehlt das Fachreview "
            + ", ".join(f"`{r}`" for r in reviews) + ". Berichte neu; Fachreview, Team- und Außenprüfung laufen danach am neuen Stand.")


# --- Hauptzweig einarbeiten (0.13.0, Block 6, Eintrag 060) ------------------
# Eintrag 060 lockert Eintrag 040: Ist der Hauptzweig nach dem fertigen Bericht weiter, arbeitet der Takt ihn ohne Modell in den Story-Zweig ein (Arbeit
# `einarbeiten`), wenn kein Urteil nötig ist (`einarbeitbar`); sonst gibt er die Story wie bisher an den T-UT zurück. Eingearbeitet bleibt die Runde, der
# Berichtsstand wird der Merge-Commit der Firma, die Prüfläufe laufen an ihm neu (auch nach Team- und Außenprüfung; Tor in `aussen_pruefung` und `abnehmen`),
# ein Fachreview am alten Commit gilt weiter (`kette`). `bericht_abgeben` arbeitet nicht ein und nimmt den Bericht auch ohne eingearbeiteten Hauptzweig an (S-704, Merge-Queue `mergequeue`).

EINARBEITEN_MAX = 10  # Deckel (S-1028: von 5 auf 10): Einarbeitungen je Story und Runde (Schritte, gleich wie viele Produkte); danach wie bisher zurück an den T-UT
DATEIEN_MAX = 20  # Dateien je Grund in Antwort und Rückgabetext
GITLINK = "160000"  # Modus eines Untermoduls im Baum
# (c) Offene Vorgänge im Git-Verzeichnis des Arbeitsbaums: Ein Merge darüber verwürfe oder vermischte sie.
VORGAENGE = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "REBASE_HEAD", "rebase-merge", "rebase-apply", "BISECT_LOG", "sequencer")
# (d) Auf keiner Seite geändert, in keinem Ordner: `.gitmodules` (Untermodule) und `.gitattributes` (Filter, Merge- und Diff-Treiber, Zeilenenden; sie ändern,
# was Merge und Checkout schreiben, und lassen Treiber aus einer Konfiguration laufen, die die Plattform nicht prüft, OFFEN.md e054-14 (3)). Dazu Gitlinks.
GIT_STEUERDATEIEN = (".gitmodules", ".gitattributes")
# S-779 (Eintrag 094): Nur bei diesen Dateien arbeitet der Takt trotz Überschneidung ein, und nur, wenn beide Seiten dort nur Zeilen anhängen. Fest im Code,
# keine `.gitattributes`; Pfade genau so geschrieben. Jede weitere Datei braucht einen neuen Eintrag.
UNION_DATEIEN = ("plattformen/CHANGELOG.md", "plattformen/TESTKATALOG.md")
# S-1028 (Eintrag 094 gelockert): Zwei Sammeldateien rechnet der Takt mit einem strengen Zeilenleser selbst (`_manifest_rechnen`, `_testkarte_rechnen`), nicht
# als Union am Dateiende und ohne Textmerge: das Manifest der Paketliste (nur Zeilen der Plattformdateien) und die Testkarte (nur Testzeilen in der tests-Liste
# eines Bereichs, den es auf dem Hauptzweig gibt). Bei Überschneidung nur, wenn jeder Commit des Hauptzweigs seit der Basis über `zustimmen` kam (`_ueber_zustimmen`).
MANIFEST = "paket/manifest.txt"
TESTKARTE = "model/testkarte.yaml"
ZEILEN_DATEIEN = (MANIFEST, TESTKARTE)
# S-1336 (ADR 146, lockert die Einträge zu S-779 und S-1028): Diese Changelogs rechnet der Takt auch, wenn beide Seiten mitten in der Datei nur Zeilen
# einfügen (`einfuegungen_rechnen`), und im Manifest darf die Story neben Plattformdateien Zeilen nach MANIFEST_MUSTER zufügen. Beides fest im Code.
EINFUEGE_DATEIEN = ("CHANGELOG.md", "plattformen/CHANGELOG.md")
# S-1396 (ADR 160, lockert 146): Diese Dokumente rechnet der Takt nach dem fertigen Bericht auch, wenn der Dreiwegemerge dort ohne Konflikt endet (`_dreiwege`)
# oder beide Seiten nur Zeilen einfügen (`einfuegungen_rechnen`), beides nur mit lückenloser Nachweisfolge des Hauptzweigs. Fest im Code.
TEXT_DATEIEN = ("plattformen/SCHNITTSTELLEN.md", "plattformen/OFFEN.md")
# S-1478 (ADR 172, lockert 160): Diese Listen der öffentlichen Fassung rechnet der Takt wie TEXT_DATEIEN; dazu darf kein Eintrag doppelt entstehen
# (`_eindeutig`). Fest im Code.
OEFFENTLICH_DATEIEN = ("oeffentlich/zuordnung.tsv", "oeffentlich/neu.txt")  # paket-wirkwert: Namen für den Takt, beide Dateien sind privat
# S-1672 (lockert 160): Die Schalter- und Rechte-Doku rechnet der Takt nach dem fertigen Bericht nur als Dreiwegemerge ohne Konflikt, nie über die
# Einfüge-Regel (an derselben Stelle wäre die Reihenfolge offen), und nie mit doppelter Tabellenzeile (`_tabellen_eindeutig`). Fest im Code.
SCHALTERDOKU = "oeffentlich/ersatz/docs/switches-and-rights.md"  # paket-wirkwert: Name für den Takt, die Datei ist privat
MANIFEST_MUSTER = (re.compile(r"decisions/(?!.*\.\.)[A-Za-z0-9][A-Za-z0-9_.-]*\.md"),  # keine Unterordner, kein doppelter Punkt
                   re.compile(r"operator/werkzeuge/k11-widerruf\.d/S-[0-9]+\.yaml"),
                   re.compile(r"oeffentlich/(?!.*\.\.)(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+"))  # S-1478: nur, wenn die Story die Datei trägt
TESTZEILE = re.compile(rb"      - plattformen/tests/test_[A-Za-z0-9_]+\.py")
BEREICH_KOPF = re.compile(rb"  - id: ([A-Za-z0-9_-]+)")
TESTS_KOPF = b"    tests:"
EINTRAG_PRAEFIX = b"      - "
DATEI = "100644"  # Modus einer gewöhnlichen Datei im Baum
# (e) Sperrliste auf den Diff des Hauptzweigs, *Abgeleitet* und bewusst weit: Ändert der Hauptzweig seit der Merge-Basis eine dieser Dateien, arbeitet der
# Takt nicht ein, der T-UT tut es selbst. Es sind Dateien, deren Änderung Rechte, Lieferkette oder Regeln verschiebt: Workflows und Hooks laufen mit
# fremden Rechten, Lockfiles, Pins und Abhängigkeiten ändern, welcher fremde Code läuft, Policies und Regeln der Agenten ändern, was erlaubt ist. Ein Merge
# unter der Identität der Firma darf so etwas nicht ohne ein Mitglied des Teams in eine geprüfte Story tragen. Muster nach fnmatch in Kleinbuchstaben
# (macOS und Windows unterscheiden Groß- und Kleinschreibung nicht): ohne `/` über den Dateinamen in jedem Ordner, mit `/` über den ganzen Pfad, dort passt
# `*` auch über `/`. Lieber zu viel: Eine gesperrte Datei kostet nur den Weg von heute (Rückgabe an den T-UT).
# Blinde Prüfung 0.13.0, R1-5: Ein Muster `X/*` sperrt auch `X` selbst (`_gesperrt`): Als Datei oder Verweis angelegt (`.claude -> tools/agent`), zeigte
# es sonst ungesperrt auf einen Ordner, dessen Inhalt nicht auf der Liste steht. Dazu Regeln der Agenten in Unterordnern, `CLAUDE.local.md`, weitere CI,
# Hooks, `.envrc` (direnv führt sie beim Betreten aus), `.lfsconfig`, Devcontainer und VS-Code-Tasks; *Abgeleitet*, die Liste entscheidet Gruender.
SPERRLISTE = (
    (".github/*", "Workflows, Aktionen und Einstellungen von GitHub"),
    (".gitlab-ci.yml", "CI"), (".circleci/*", "CI"), ("jenkinsfile", "CI"), ("azure-pipelines.yml", "CI"), (".travis.yml", "CI"),
    ("bitbucket-pipelines.yml", "CI"),
    (".pre-commit-config.yaml", "Hooks"), (".husky/*", "Hooks"), ("*/.husky/*", "Hooks"), ("lefthook*.yml", "Hooks"), (".lefthook*.yml", "Hooks"),
    (".claude/*", "Regeln, Hooks und Rechte der Agenten im Produkt"), ("*/.claude/*", "Regeln, Hooks und Rechte der Agenten im Produkt"),
    ("claude.md", "Regeln der Agenten im Produkt"), ("claude.local.md", "Regeln der Agenten im Produkt"), ("agents.md", "Regeln der Agenten im Produkt"),
    (".mcp.json", "Server der Agenten, startet Befehle"),
    (".envrc", "direnv führt sie beim Betreten des Ordners aus"), (".lfsconfig", "Konfiguration von git-lfs, startet Befehle"),
    (".devcontainer/*", "Devcontainer, startet Befehle"), (".devcontainer.json", "Devcontainer, startet Befehle"), (".vscode/tasks.json", "Tasks des Editors"),  # paket-wirkwert: Sperrliste für Produkte
    ("model/policies/*", "Policies"),
    ("policies/*", "Policies"),
    ("model/platforms.yaml", "Pflichtprüfungen, Schalter und Grenzen der Plattform"), # S-779; S-1028: model/testkarte.yaml ist nicht mehr gesperrt (ZEILEN_DATEIEN)
    ("model/abschnitte/*", "Abschnitte des Plattformmodells: Listentests, Mess-Image, Messrechner"),  # S-780: aus model/platforms.yaml
    ("model/pruefumgebung*.txt", "Pins der Prüfumgebungen (Eintrag 056)"),
    ("*.lock", "Lockfile"), ("*.lockb", "Lockfile"), ("package-lock.json", "Lockfile"), ("npm-shrinkwrap.json", "Lockfile"), ("pnpm-lock.yaml", "Lockfile"),
    ("go.sum", "Lockfile"),
    ("requirements*.txt", "Pins"), ("requirements*.in", "Pins"), ("constraints*.txt", "Pins"), ("*requirements/*", "Pins"),
    (".npmrc", "Paketquelle"), (".yarnrc", "Paketquelle"), (".yarnrc.yml", "Paketquelle"), ("pip.conf", "Paketquelle"), ("pip.ini", "Paketquelle"),
    ("pyproject.toml", "Abhängigkeiten"), ("setup.py", "Abhängigkeiten"), ("setup.cfg", "Abhängigkeiten"), ("pipfile", "Abhängigkeiten"),
    ("package.json", "Abhängigkeiten"), ("go.mod", "Abhängigkeiten"), ("cargo.toml", "Abhängigkeiten"), ("gemfile", "Abhängigkeiten"),
)
# Für merge-tree: ohne Umbenennungen (bei getrennten Dateien ist das Ergebnis dann Datei für Datei die Seite, die geändert hat), ohne rerere, ohne fsmonitor,
# ohne Untermodule. Den Merge-Commit baut der Takt aus genau diesem Baum (`_zusammenfuehren`), nicht mit `git merge`.
MERGE_KONFIG = ("-c", "merge.renames=false", "-c", "merge.directoryRenames=false", "-c", "rerere.enabled=false", "-c", "core.fsmonitor=false",
                "-c", "submodule.recurse=false")
STATUS = ("-c", "core.fsmonitor=false", "status", "--porcelain", "-z", "--untracked-files=normal", "--ignore-submodules=all")  # wie `vorspulen`, mit unversionierten
# Unversionierte Dateien samt ignorierten (ohne `--exclude*` zeigt ls-files auch diese, ganze Ordner zusammengefasst): `read-tree -u` überschriebe eine
# ignorierte Datei, die der Hauptzweig versioniert, und das Zurücknehmen löschte sie (blinde Prüfung zu Block 6, M3). `core.excludesFile` und `info/exclude`
# wirken hier nicht.
UNVERSIONIERT = ("ls-files", "--others", "--directory", "-z")
LOG_KOPF = ("-c", "log.showSignature=false", "log", "-1", "--no-show-signature", "--no-mailmap", "--format=%H%x00%P%x00%T%x00%an%x00%ae%x00%cn%x00%ce%x00%B")
IDENTITAET_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}")
IDENTITAET_EMAIL = re.compile(r"[A-Za-z0-9._+-]{1,64}@[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63}){1,8}")
GRUENDE_EINARBEITEN = {
    "kein_commit": "der Arbeitsbaum hat keinen Commit",
    "kein_hauptzweig": "im Produkt ist kein Zweig ausgecheckt",
    "fremder_arbeitsbaum": "der Arbeitsbaum gehört nicht zum Produkt",
    "vorgang_offen": "im Arbeitsbaum ist ein Merge, Rebase, Cherry-Pick, Revert oder Bisect offen",
    "arbeitsbaum_nicht_sauber": "der Arbeitsbaum hat Änderungen oder unversionierte Dateien",
    "ignorierte_datei": "im Arbeitsbaum liegt eine ignorierte oder unversionierte Datei, die der Hauptzweig anlegt oder ändert",
    "keine_merge_basis": "Story-Zweig und Hauptzweig haben keine gemeinsame Basis",
    "mehrere_merge_basen": "Story-Zweig und Hauptzweig haben mehrere Merge-Basen",
    "git_steuerdatei": "eine Seite ändert .gitmodules oder .gitattributes",
    "untermodul": "eine Seite ändert ein Untermodul",
    "sperrliste": "der Hauptzweig ändert Dateien, die das Team selbst einarbeitet (Workflows, Lockfiles, Pins, Abhängigkeiten, Policies)",
    "dateien_ueberlappen": "beide Seiten ändern dieselben Dateien (auch nur in Groß- und Kleinschreibung oder als Ordner der anderen Seite)",
    "konflikt": "git meldet einen Konflikt",
    "festpruefung_rot": ("die festen Prüfungen sind auf dem Merge rot. Arbeite den Hauptzweig selbst ein (`einarbeiten_anfordern`, quelle main), behebe die "
                         "Befunde und schließe mit `commit_erstellen` ab"),
    "festpruefung_nicht_moeglich": "die festen Prüfungen können auf dem Merge nicht laufen; ohne sie gibt es keinen Merge-Commit",
    "git_fehler": "git konnte es nicht prüfen",
    "deckel": f"der Takt hat in dieser Runde schon {EINARBEITEN_MAX}-mal eingearbeitet",
    "git_identitaet_ungueltig": "die Identität der Firma für den Merge fehlt oder passt nicht (`git_identitaet` in laufzeit/konfiguration.json)",
    "einarbeiten_fehlgeschlagen": "der Merge ist gescheitert; der Takt hat nichts davon stehen lassen",
    "merge_baum_falsch": ("der Merge-Baum passt nicht zu Basis, Story-Zweig und Hauptzweig (Nachprüfung vor dem Checkout); der Takt hat nichts davon "
                          "stehen lassen. Arbeite den Hauptzweig selbst ein (`einarbeiten_anfordern`, quelle main) und prüfe dabei, ob deine Dateien drin sind"),
    "zuruecksetzen_fehlgeschlagen": ("der Merge ist gescheitert, und der Takt konnte seinen Stand nicht sicher zurücknehmen. Prüfe den Arbeitsbaum mit "
                                     "`status` und `log`, bevor du weiterarbeitest; Stab und Gruender sind benachrichtigt"),
    GRUND_OBJEKTE: ("git fsck meldet Fehler in der Objektdatenbank des Produkts (Nachprüfung zu 0.13.0, N-1): Ein Commit kann andere Eltern zeigen, als er hat. "
                    "Arbeite den Hauptzweig nicht selbst ein und berichte nicht neu, bevor Gruender das Produkt geprüft hat; dein git läse dieselben Objekte. "
                    "Stab und Gruender sind benachrichtigt"),
}


def firmen_identitaet():
    """Block 6: (name, email) der Merge-Commits des Takts aus `git_identitaet` in `laufzeit/konfiguration.json`, sonst die Vorgabe in
    `kern.KONFIG_STANDARD` („coaseAI Firma“, eine Adresse unter `.invalid`). Verweigert `git_identitaet_ungueltig` (`ursache`), wenn die Form nicht passt
    oder Name oder Adresse die des Menschen sind (`git_name`, `git_email`, mit denen die Firma Gruenders Repos einrichtet): Ein Merge der Firma trägt nie seine
    Identität. Blinde Prüfung 0.13.0, R1-6 (b): verglichen wie `_vergleichbar_name` und `_vergleichbar_adresse`, also auch die Umschrift eines Namens mit
    Akzent und eine Plus-Adresse. Ein Schutz gegen Fehlbedienung; einen Alias desselben Menschen erkennt er nicht."""
    konfig = kern.konfiguration()
    wert = konfig.get("git_identitaet")
    if not isinstance(wert, dict) or not isinstance(wert.get("name"), str) or not isinstance(wert.get("email"), str):
        raise kern.Verweigert("git_identitaet_ungueltig", ursache="form")
    name, email = wert["name"].strip(), wert["email"].strip()
    if not IDENTITAET_NAME.fullmatch(name) or not IDENTITAET_EMAIL.fullmatch(email):
        raise kern.Verweigert("git_identitaet_ungueltig", ursache="form")
    mensch_name, mensch_email = _vergleichbar_name(str(konfig.get("git_name") or "")), _vergleichbar_adresse(str(konfig.get("git_email") or ""))
    if (mensch_email[0] and _vergleichbar_adresse(email) == mensch_email) or (mensch_name and _vergleichbar_name(name) == mensch_name):
        raise kern.Verweigert("git_identitaet_ungueltig", ursache="identitaet_des_menschen")
    return name, email


def _vergleichbar_name(text):
    """R1-6 (b): ein Name, wie ihn ein Mensch noch als seinen erkennt: zerlegt (NFKD) ohne Akzente, ohne Groß- und Kleinschreibung, nur Buchstaben und
    Ziffern (`Gruender  Beispiel`, `Gruender Beispiel` und `gruender-beispiel` sind gleich)."""
    return "".join(z for z in unicodedata.normalize("NFKD", text).casefold() if z.isalnum())


def _vergleichbar_adresse(text):
    """R1-6 (b): (lokaler Teil ohne Plus-Zusatz, Domain), ohne Leerraum und ohne Groß- und Kleinschreibung (`Gruender+firma@Example.invalid` ist
    `gruender@example.invalid`). Leer bleibt ("", "")."""
    lokal, at, domain = text.strip().casefold().rpartition("@")
    return (lokal.split("+", 1)[0], domain) if at else (domain, "")


def _merge_konfig(name, email):
    """Für `commit-tree`: die Identität der Firma für Autor und Committer (auch `author.*` und `committer.*`, die `user.*` sonst übersteuerten), ohne
    Signatur, Nachricht als UTF-8. R1-6 (a): auch für `read-tree` und `update-ref` beim Einarbeiten und Zurücknehmen, damit das Reflog die Firma trägt und
    nicht die Identität aus der Konfiguration des Produkts."""
    paare = [(f"{rolle}.{feld}", wert) for rolle in ("user", "author", "committer") for feld, wert in (("name", name), ("email", email))]
    paare += [("commit.gpgSign", "false"), ("i18n.commitEncoding", "UTF-8")]
    return tuple(teil for schluessel, wert in paare for teil in ("-c", f"{schluessel}={wert}"))


def _schluessel(pfad):
    """Wie ein Dateisystem ohne Groß- und Kleinschreibung den Pfad sieht (macOS, Windows): NFC, casefold, ohne `/` am Ende."""
    return unicodedata.normalize("NFC", pfad).casefold().rstrip("/")


def _beruehrt(a, b):
    """Pfade aus `a` und `b`, die sich auf einem solchen Dateisystem treffen: gleich, oder einer ist ein Ordner des anderen (`y.txt` im Ordner `X` gegen `x`), je
    Treffer beide. Einträge mit `/` am Ende sind Ordner (`ls-files --directory`)."""
    def mit_ordnern(pfade):
        ergebnis = {}
        for pfad in pfade:
            teile = _schluessel(pfad).split("/")
            for ende in range(1, len(teile) + 1):
                ergebnis.setdefault("/".join(teile[:ende]), pfad)
        return ergebnis
    in_a, in_b = mit_ordnern(a), mit_ordnern(b)
    treffer = set()
    for pfade, andere in ((a, in_b), (b, in_a)):
        for pfad in pfade:
            if _schluessel(pfad) in andere:
                treffer |= {pfad, andere[_schluessel(pfad)]}
    return sorted(treffer)


def _gesperrt(pfad):
    """Grund aus SPERRLISTE für einen Pfad im Produkt, sonst None. Ein Muster `X/*` gilt auch für `X` selbst (R1-5); ohne `/` danach über den Dateinamen."""
    klein = pfad.lower()
    name = klein.rsplit("/", 1)[-1]
    for muster, grund in SPERRLISTE:
        for form in (muster, muster[:-2]) if muster.endswith("/*") else (muster,):
            if fnmatch.fnmatchcase(klein if "/" in form else name, form):
                return grund
    return None


def _geaendert(ordner, von, nach):
    """{Pfad: (Modus vorher, Modus nachher)} zwischen zwei Commits, ohne Umbenennungen (Plumbing `diff-tree -r -z --no-renames`, gleich `diff --name-only
    --no-renames`, dazu die Modi für Gitlinks). None, wenn git es nicht sagen kann."""
    antwort = _git(ordner, "diff-tree", "-r", "-z", "--no-renames", "--no-commit-id", von, nach, "--")
    if antwort.returncode != 0:
        return None
    teile = antwort.stdout.split("\0")
    ergebnis = {}
    for kopf, pfad in zip(teile[0::2], teile[1::2]):
        felder = kopf.lstrip(":").split()
        if len(felder) < 2 or not pfad:
            return None
        ergebnis[pfad] = (felder[0], felder[1])
    return ergebnis


def einarbeitbar(baum, main=None, ueberlappung=False):
    """Block 6: Kann der Takt den Hauptzweig ohne Urteil in diesen Arbeitsbaum einarbeiten? Ja nur, wenn
    (c) im Git-Verzeichnis des Arbeitsbaums kein Vorgang offen ist (VORGAENGE) und er sauber ist, auch ohne unversionierte Dateien; es genau eine Merge-Basis
    gibt; (d) keine Seite seit der Basis eine Datei aus GIT_STEUERDATEIEN oder einen Gitlink ändert; (e) keine Datei des Hauptzweig-Diffs auf der SPERRLISTE
    steht; (a) die Dateien beider Seiten seit der Basis getrennt sind, auch ohne Groß- und Kleinschreibung (NFC); keine unversionierte oder ignorierte
    Datei im Arbeitsbaum einen Pfad des Hauptzweig-Diffs trifft (`ignorierte_datei`, sonst überschriebe `read-tree -u` sie); (b) `git merge-tree
    --write-tree` ohne Konflikt endet, mit MERGE_KONFIG (Datei gegen Ordner bei gleicher Schreibung meldet merge-tree); danach (a) noch einmal für Datei gegen
    Ordner bei anderer Schreibung (`_beruehrt`).
    S-1071 (S1.1, ADR 129), nur vor dem fertigen Bericht (`ueberlappung=True`): Dieselbe Datei auf beiden Seiten (gleicher Pfad, ohne Sammeldatei aus UNION_DATEIEN
    und ZEILEN_DATEIEN) sperrt nicht für sich; `merge-tree` entscheidet, jeder Konflikt bleibt `konflikt`. Pfade, die sich nur durch Schreibung oder als Datei
    gegen Ordner treffen, bleiben `dateien_ueberlappen`. Sperrliste, Steuerdateien und Untermodule gelten unverändert.
    S-779, Ausnahme von (a) und (b): Stehen alle gemeinsamen Pfade in UNION_DATEIEN und fügen dort beide Seiten seit der Basis nur Zeilen am Dateiende an (`_union`),
    rechnet die Plattform diese Dateien selbst. S-1028: dasselbe für ZEILEN_DATEIEN (Manifest, Testkarte; strenger Zeilenleser), aber nur, wenn jeder Commit des
    Hauptzweigs seit der Basis über `zustimmen` kam (`_ueber_zustimmen`), sonst `dateien_ueberlappen`; ein Konflikt, den merge-tree genau dort meldet, zählt nicht, und der Baum trägt ihr Ergebnis (`_baum_mit`).
    S-1336 (ADR 146): dasselbe für EINFUEGE_DATEIEN, wenn beide Seiten irgendwo nur Zeilen einfügen; dafür gilt ebenfalls die lückenlose Nachweisfolge
    (das reine Anhängen nach S-779 braucht sie weiter nicht). Vor dem Bericht bleibt `CHANGELOG.md` sonst beim Dreiwegemerge nach S-1071.
    S-1396 (ADR 160), nur nach dem fertigen Bericht: Eine Datei aus TEXT_DATEIEN auf beiden Seiten geht mit Nachweisfolge wie eine überlappende Datei durch
    `_dreiwege` und `merge-tree`; endet der Dreiwegemerge dort mit Konflikt, rechnet die Plattform sie nur, wenn beide Seiten ausschließlich Zeilen einfügen.
    S-1478 (ADR 172): ebenso OEFFENTLICH_DATEIEN, aber nie mit einem doppelten Eintrag im Ergebnis (`_eindeutig`).
    S-1672: SCHALTERDOKU ebenso, aber nur als Dreiwegemerge ohne Konflikt und mit eindeutigen Tabellenzeilen; sonst bleibt sie beim T-UT.
    `main` ist der Commit des Hauptzweigs, einmal aufgelöst (ohne ihn löst die Funktion selbst auf). Liefert {produkt, ordner, zweig, alt, main, basis, baum,
    union, ok, grund, dateien}: `union` die selbst gerechneten Pfade, `grund` je Nein (Schlüssel aus GRUENDE_EINARBEITEN), `dateien` höchstens DATEIEN_MAX.
    Ändert keinen Ref und keinen Arbeitsbaum; es entstehen nur Objekte."""
    ergebnis = {"produkt": baum["produkt"], "ordner": baum["ordner"], "zweig": None, "alt": baum.get("commit") or "", "main": "", "basis": "", "baum": "",
                "union": [], "ok": False, "grund": "", "dateien": []}

    def nein(grund, dateien=()):
        ergebnis.update(grund=grund, dateien=sorted(dateien)[:DATEIEN_MAX])
        return ergebnis

    produkt, ordner, alt = ergebnis["produkt"], ergebnis["ordner"], ergebnis["alt"]
    if not alt:
        return nein("kein_commit")
    zweig = hauptzweig(produkt)
    if not zweig:
        return nein("kein_hauptzweig")
    ergebnis["zweig"] = zweig
    main = main or _ref_von(_repo(produkt), f"refs/heads/{zweig}")
    if not prueflauf.COMMIT.fullmatch(main or ""):
        return nein("git_fehler")
    ergebnis["main"] = main
    gitdir = prueflauf.arbeitsbaum_gitdir(ordner, produkt)
    if gitdir is None:
        return nein("fremder_arbeitsbaum")
    if any(os.path.lexists(gitdir / name) for name in VORGAENGE):
        return nein("vorgang_offen")
    sauber = _git(ordner, *STATUS)
    if sauber.returncode != 0:
        return nein("git_fehler")
    if sauber.stdout.strip("\0"):
        return nein("arbeitsbaum_nicht_sauber")
    basen = _git(ordner, "merge-base", "--all", alt, main)
    if basen.returncode not in (0, 1):
        return nein("git_fehler")
    basen = basen.stdout.split()
    if len(basen) != 1:
        return nein("mehrere_merge_basen" if basen else "keine_merge_basis")
    basis = ergebnis["basis"] = basen[0]
    story, haupt = _geaendert(ordner, basis, alt), _geaendert(ordner, basis, main)
    if story is None or haupt is None:
        return nein("git_fehler")
    beide_seiten = {**story, **haupt}
    steuer = [p for p in beide_seiten if p.rsplit("/", 1)[-1].lower() in GIT_STEUERDATEIEN]
    if steuer:
        return nein("git_steuerdatei", steuer)
    gitlinks = [p for p, modi in beide_seiten.items() if GITLINK in modi]
    if gitlinks:
        return nein("untermodul", gitlinks)
    gesperrt = [p for p in haupt if _gesperrt(p)]
    if gesperrt:
        return nein("sperrliste", gesperrt)
    gefaltet = {_schluessel(p) for p in haupt}
    gemeinsam = [p for p in story if _schluessel(p) in gefaltet]
    union = {}
    gleich = set()
    if ueberlappung:  # S-1071: gleicher Pfad auf beiden Seiten, keine Sammeldatei: merge-tree entscheidet unten, ein Konflikt bleibt `konflikt`
        gleich = {p for p in gemeinsam if p in haupt and p not in UNION_DATEIEN + ZEILEN_DATEIEN}
        # S-1336: nur Einfügungen mit Nachweisfolge rechnet der Takt selbst; alles andere entscheidet merge-tree wie bisher
        gleich -= {p for p in gleich if p in EINFUEGE_DATEIEN and _union(ordner, basis, alt, main, [p]) is not None
                   and _ueber_zustimmen(ordner, produkt, basis, main, mit_zustimmung=False)}
        gemeinsam = [p for p in gemeinsam if p not in gleich]
    if any(p in ZEILEN_DATEIEN for p in gemeinsam) and not _ueber_zustimmen(ordner, produkt, basis, main, mit_zustimmung=False):  # S-1041
        return nein("dateien_ueberlappen", gemeinsam)
    texte = [] if ueberlappung else [p for p in gemeinsam if p in (*TEXT_DATEIEN, *OEFFENTLICH_DATEIEN, SCHALTERDOKU) and p in haupt]
    if texte and _ueber_zustimmen(ordner, produkt, basis, main, mit_zustimmung=False):  # S-1396: ohne Nachweisfolge bleibt alles beim T-UT
        seiten = [_eintraege(ordner, c) for c in (basis, alt, main)]
        if any(s is None for s in seiten):
            return nein("git_fehler")
        gerechnet = {p: _dreiwege(ordner, *(s.get(p) for s in seiten)) for p in texte}
        gleich = {p for p, inhalt in gerechnet.items() if inhalt is not None and _eindeutig(p, inhalt)}
        gemeinsam = [p for p in gemeinsam if p not in gleich]
    if gemeinsam:
        eingefuegt = []
        union = _union(ordner, basis, alt, main, gemeinsam, eingefuegt) if all(p in haupt for p in gemeinsam) else None
        if union is None or (eingefuegt and not _ueber_zustimmen(ordner, produkt, basis, main, mit_zustimmung=False)):
            return nein("dateien_ueberlappen", gemeinsam)
    frei = _git(ordner, *UNVERSIONIERT)
    if frei.returncode != 0:
        return nein("git_fehler")
    getroffen = _beruehrt([p for p in frei.stdout.split("\0") if p], haupt)
    if getroffen:
        return nein("ignorierte_datei", getroffen)
    probe = _git(ordner, *MERGE_KONFIG, "merge-tree", "--write-tree", "-z", "--no-messages", alt, main)
    teile = probe.stdout.split("\0")
    if probe.returncode == 1:  # Konflikt: nach dem Baum je Eintrag `<modus> <objekt> <stufe>\t<pfad>`
        konflikte = {t.split("\t", 1)[1] for t in teile[1:] if "\t" in t}
        if not konflikte or not konflikte <= set(union):  # S-779: nur ein Konflikt genau in selbst gerechneten Dateien zählt nicht
            return nein("konflikt", konflikte)
    elif probe.returncode != 0:
        return nein("git_fehler")
    vorhergesagt = teile[0].strip()
    if not prueflauf.COMMIT.fullmatch(vorhergesagt):
        return nein("git_fehler")
    # Nach merge-tree, das Datei gegen Ordner bei gleicher Schreibung als Konflikt meldet: bei anderer Schreibung legte der Checkout beides übereinander
    # (blinde Prüfung zu Block 6, M2).
    ueber = [p for p in _beruehrt(list(story), list(haupt)) if p not in union and p not in gleich]
    if ueber:
        return nein("dateien_ueberlappen", ueber)
    if gleich:  # S-1276 (FR-411): was `_baum_nachpruefen` nicht selbst rechnet (Modus, Binärdatei, gleich angelegt oder gelöscht), bleibt beim T-UT
        seiten = [_eintraege(ordner, c) for c in (basis, alt, main)]
        if any(s is None for s in seiten):
            return nein("git_fehler")
        offen = [p for p in gleich if _dreiwege(ordner, *(s.get(p) for s in seiten)) is None]
        if offen:
            return nein("dateien_ueberlappen", offen)
    if union:
        vorhergesagt = _baum_mit(ordner, vorhergesagt, {p: (modus, _blob_schreiben(ordner, inhalt)) for p, (modus, inhalt) in union.items()})
        if vorhergesagt is None:
            return nein("git_fehler")
    ergebnis.update(ok=True, baum=vorhergesagt, union=sorted(union), ueberlappung=sorted(gleich))
    return ergebnis


def _zeilen(daten):
    """S-779: die Zeilen einer Textdatei als Bytes ohne Zeilenende. None ohne Zeilenende am Schluss (ein Anhängen verschmölze zwei Zeilen) oder mit
    Nullbyte (keine Textdatei)."""
    if not daten.endswith(b"\n") or b"\0" in daten:
        return None
    return daten[:-1].split(b"\n")


def union_anhaengen(basis, story, haupt):
    """S-779: der Inhalt einer Union-Datei aus den Bytes von Basis, Story-Zweig und Hauptzweig, ohne git, Attribute und Merge-Treiber. Beide Seiten beginnen
    mit allen Zeilen der Basis und hängen nur am Dateiende ganze Zeilen an. Das Ergebnis ist die Basis, dann die Zeilen des Hauptzweigs, dann die der Story
    (so hängt die Story auch bei der nächsten Einarbeitung nur am Ende an), gleiche Blöcke einmal. Sonst None, auch bei einer Zeile oberhalb des Endes."""
    zeilen = [_zeilen(daten) for daten in (basis, story, haupt)]
    if any(z is None for z in zeilen):
        return None
    vorher = zeilen[0]
    if any(seite[:len(vorher)] != vorher for seite in zeilen[1:]):
        return None
    von_story, von_haupt = zeilen[1][len(vorher):], zeilen[2][len(vorher):]
    ergebnis = vorher + von_haupt + ([] if von_story == von_haupt else von_story)
    return b"".join(zeile + b"\n" for zeile in ergebnis)


def _einfuegungen(basis, seite):
    """S-1336: {Stelle in `basis`: zugefügte Zeilen davor}, wenn `seite` alle Zeilen der Basis in ihrer Reihenfolge trägt, sonst None (geändert, gelöscht,
    verschoben). Jede Basiszeile wird ihrem ersten passenden Vorkommen zugeordnet: fest, unabhängig von der anderen Seite."""
    zeiger, dazu = 0, {}
    for zeile in seite:
        if zeiger < len(basis) and zeile == basis[zeiger]:
            zeiger += 1
        else:
            dazu.setdefault(zeiger, []).append(zeile)
    return dazu if zeiger == len(basis) else None


def einfuegungen_rechnen(basis, story, haupt):
    """S-1336: der Inhalt eines Changelogs aus den Bytes von Basis, Story-Zweig und Hauptzweig, wenn beide Seiten seit der Basis nur ganze Zeilen
    einfügen, an beliebiger Stelle. An derselben Stelle stehen zuerst die Zeilen der Story, dann die des Hauptzweigs (neue Einträge stehen oben; so bleibt
    der Eintrag der Story über einem Kopf, den der Hauptzweig dort neu eingefügt hat), gleiche Blöcke einmal. Sonst None."""
    zeilen = [_zeilen(daten) for daten in (basis, story, haupt)]
    if any(z is None for z in zeilen):
        return None
    von_story, von_haupt = _einfuegungen(zeilen[0], zeilen[1]), _einfuegungen(zeilen[0], zeilen[2])
    if von_story is None or von_haupt is None:
        return None
    ergebnis = []
    for stelle in range(len(zeilen[0]) + 1):
        eins, zwei = von_story.get(stelle, []), von_haupt.get(stelle, [])
        ergebnis += eins + ([] if eins == zwei else zwei) + zeilen[0][stelle:stelle + 1]
    return b"".join(zeile + b"\n" for zeile in ergebnis)


def _blob(ordner, objekt):
    """S-779: die rohen Bytes eines Blobs (ohne Filter, textconv und Ersatzobjekte), sonst None."""
    antwort = _git(ordner, *OHNE_ERSATZ, "cat-file", "blob", objekt, binaer=True)
    return antwort.stdout if antwort.returncode == 0 else None


def _zugefuegt(basis, seite):
    """S-1028: die Zeilen, die `seite` gegenüber `basis` nur zufügt (Basis ist Teilfolge der Seite), sonst None. Eine zugefügte Zeile, die schon in der Basis
    steht, gilt nicht als Zufügen (dann None): so ist die Zuordnung eindeutig."""
    vorhanden, zeiger, dazu = set(basis), 0, []
    for zeile in seite:
        if zeiger < len(basis) and zeile == basis[zeiger]:
            zeiger += 1
        elif zeile in vorhanden:
            return None
        else:
            dazu.append(zeile)
    return dazu if zeiger == len(basis) else None


def _eindeutig(pfad, inhalt):
    """S-1478: In OEFFENTLICH_DATEIEN steht jeder Eintrag (Text bis zum ersten Tab) nur einmal, sonst trügen beide Seiten denselben Pfad verschieden
    ein, und der Bau der öffentlichen Fassung bräche ab. Kommentare und Leerzeilen zählen nicht; S-1672: SCHALTERDOKU nach `_tabellen_eindeutig`;
    andere Dateien immer True."""
    if pfad == SCHALTERDOKU:
        return _tabellen_eindeutig(inhalt)
    if pfad not in OEFFENTLICH_DATEIEN:
        return True
    eintraege = [z.split(b"\t", 1)[0] for z in inhalt.split(b"\n") if z.strip() and not z.startswith(b"#")]
    return len(set(eintraege)) == len(eintraege)


def _tabellen_eindeutig(inhalt):
    """S-1672: Trugen beide Seiten denselben Schalter an verschiedenen Stellen ein, endet der Dreiwegemerge ohne Konflikt und doch zweifelhaft. Darum steht
    je Tabelle die erste Zelle nur einmal (in der Rechtetabelle die ganze Zeile, dort wiederholen sich Kennungen) und jede Marke `<!-- … -->` nur einmal."""
    marken, gesehen, marke, davor = set(), set(), b"", b""
    for zeile in inhalt.split(b"\n"):
        if zeile.startswith(b"|"):
            if not davor.startswith(b"|"):
                gesehen, marke = set(), davor
            schluessel = zeile if marke == b"<!-- rights -->" else zeile.split(b"|")[1].strip()
            if schluessel in gesehen:
                return False
            gesehen.add(schluessel)
        elif zeile.startswith(b"<!-- "):
            if zeile in marken:
                return False
            marken.add(zeile)
        davor = zeile
    return True


def _manifest_rechnen(basis, story, haupt, geloescht=frozenset(), vorhanden=frozenset()):
    """S-1028: Manifest der Paketliste aus den Bytes von Basis, Story-Zweig und Hauptzweig. Beide Seiten fügen seit der Basis nur Zeilen zu (nichts geändert,
    gelöscht, verschoben), und jede zugefügte Zeile der Story ist ein Pfad, den `festpruefung.PLATTFORM_DATEI` oder ein MANIFEST_MUSTER (S-1336) trifft, je einmal. Ergebnis: der Hauptzweig, dann
    die Zeilen der Story, die dort noch fehlen. Sonst None.
    S-1396 (ADR 160): Die Story darf die Zeile einer Datei entfernen, die in `geloescht` steht (die Story löscht sie, der Hauptzweig ändert sie nicht); sie
    fehlt dann auch im Ergebnis. Der Hauptzweig fügt weiter nur zu, die Zeile ändert er also nicht.
    S-1478 (ADR 172): Eine zugefügte Zeile unter `oeffentlich/` gilt nur, wenn ihre Datei in `vorhanden` steht (Dateien im Stand der Story)."""
    import festpruefung  # spät: festpruefung importiert diese Datei
    zeilen = [_zeilen(daten) for daten in (basis, story, haupt)]
    if any(z is None for z in zeilen):
        return None
    bleibt = set(zeilen[1])
    weg = {z for z in zeilen[0] if z not in bleibt and z.decode("utf-8", errors="surrogateescape") in geloescht}
    von_story, von_haupt = _zugefuegt([z for z in zeilen[0] if z not in weg], zeilen[1]), _zugefuegt(zeilen[0], zeilen[2])
    if von_story is None or von_haupt is None or len(set(von_story)) != len(von_story):
        return None
    try:
        muster = (festpruefung.PLATTFORM_DATEI, *MANIFEST_MUSTER)
        if not all(any(m.fullmatch(z.decode("utf-8")) for m in muster) for z in von_story):
            return None
        if any(z.startswith(b"oeffentlich/") and z.decode("utf-8") not in vorhanden for z in von_story):
            return None
    except UnicodeDecodeError:
        return None
    ergebnis = [z for z in zeilen[2] if z not in weg] + [z for z in von_story if z not in set(zeilen[2])]
    return b"".join(zeile + b"\n" for zeile in ergebnis)


def _testkarte_teile(zeilen):
    """S-1028: (Kopf, [(id, Zeilen vor der tests-Liste, Zeilen der tests-Liste)], Rest) der Testkarte, sonst None. Strenger Zeilenleser, kein YAML: Kopf bis
    `bereiche:`; jeder Bereich beginnt mit `  - id: <id>` und hat genau eine Zeile `    tests:`, danach nur Einträge `      - …`, Leerzeilen und Kommentare
    `      #`; der Rest beginnt bei der ersten nicht leeren Zeile ohne Einrückung (auch ein Kommentar `#` in Spalte 0, AS-546). Jede id steht einmal, jeder Eintrag einmal je Bereich."""
    if zeilen is None or zeilen.count(b"bereiche:") != 1:
        return None
    start = zeilen.index(b"bereiche:") + 1
    ende = next((i for i in range(start, len(zeilen)) if zeilen[i] and not zeilen[i].startswith(b" ")), len(zeilen))
    bloecke, ids = [], set()
    for zeile in zeilen[start:ende]:
        treffer = BEREICH_KOPF.fullmatch(zeile)
        if treffer:
            if treffer.group(1) in ids:
                return None
            ids.add(treffer.group(1))
            bloecke.append([treffer.group(1), [zeile], [], False])  # id, Zeilen vor der tests-Liste, Zeilen der tests-Liste, Marke gesehen
            continue
        if not bloecke:
            return None
        block = bloecke[-1]
        if not block[3]:
            if zeile == TESTS_KOPF:
                block[3] = True
            else:
                block[1].append(zeile)
        elif zeile.startswith(EINTRAG_PRAEFIX) or zeile == b"" or zeile.startswith(b"      #"):
            block[2].append(zeile)
        else:
            return None
    for kennung, vor, tests, gesehen in bloecke:
        eintraege = [z for z in tests if z.startswith(EINTRAG_PRAEFIX)]
        if not gesehen or len(set(eintraege)) != len(eintraege):
            return None
    return zeilen[:start], [(k, v, t) for k, v, t, _ in bloecke], zeilen[ende:]


def _testkarte_rechnen(basis, story, haupt):
    """S-1028: Testkarte aus den Bytes von Basis, Story-Zweig und Hauptzweig. Die Story fügt seit der Basis nur Zeilen `      - plattformen/tests/test_<name>.py`
    in der tests-Liste von Bereichen zu, die es auf dem Hauptzweig gibt; Kopf, Rest und alle anderen Zeilen bleiben gleich. Ergebnis: Testkarte des Hauptzweigs
    mit diesen Zeilen am Ende der tests-Liste desselben Bereichs (je Bereich einmal; dieselbe Datei darf in mehreren Bereichen stehen). Sonst None, auch bei
    Nullbyte, fehlendem Zeilenende, geänderter oder gelöschter Zeile, einem Bereich, der auf dem Hauptzweig fehlt oder dort keine Einträge hat."""
    # AS-545: Die echte Testkarte endet ohne Zeilenende. Das fehlende Schluss-Zeilenende gilt nur, wenn es auf allen drei Seiten fehlt (dann wird es
    # für die Rechnung ergänzt und im Ergebnis wieder entfernt); fehlt es nur auf einer Seite, bleibt es bei None.
    ohne_ende = [not daten.endswith(b"\n") for daten in (basis, story, haupt)]
    if any(ohne_ende) and not all(ohne_ende):
        return None
    if all(ohne_ende):
        basis, story, haupt = (daten + b"\n" for daten in (basis, story, haupt))
    teile = [_testkarte_teile(_zeilen(daten)) for daten in (basis, story, haupt)]
    if any(t is None for t in teile):
        return None
    if all(ohne_ende) and not teile[2][2]:
        return None  # die letzte Zeile muss im Rest liegen, nie in einer tests-Liste
    (kopf_b, bereiche_b, rest_b), (kopf_s, bereiche_s, rest_s), (kopf_h, bereiche_h, rest_h) = teile
    if kopf_b != kopf_s or rest_b != rest_s or [b[0] for b in bereiche_b] != [b[0] for b in bereiche_s]:
        return None
    dazu = {}
    for (kennung, vor_b, tests_b), (_, vor_s, tests_s) in zip(bereiche_b, bereiche_s):
        neu = _zugefuegt(tests_b, tests_s) if vor_b == vor_s else None
        if neu is None or len(set(neu)) != len(neu) or not all(TESTZEILE.fullmatch(z) for z in neu):
            return None
        if neu:
            dazu[kennung] = neu
    if any(kennung not in {b[0] for b in bereiche_h} for kennung in dazu):
        return None
    zeilen = list(kopf_h)
    for kennung, vor, tests in bereiche_h:
        if kennung in dazu:
            letzte = max((i for i, z in enumerate(tests) if z.startswith(EINTRAG_PRAEFIX)), default=None)
            if letzte is None:
                return None
            vorhanden = set(tests)
            tests = tests[:letzte + 1] + [z for z in dazu[kennung] if z not in vorhanden] + tests[letzte + 1:]
        zeilen += [*vor, TESTS_KOPF, *tests]
    zeilen += rest_h
    ergebnis = b"".join(zeile + b"\n" for zeile in zeilen)
    if _testkarte_teile(_zeilen(ergebnis)) is None:  # danach
        return None
    return ergebnis[:-1] if all(ohne_ende) else ergebnis  #: jede id einmal, jede Testzeile einmal je Bereich


def _ueber_zustimmen(ordner, produkt, basis, main, mit_zustimmung=True):
    """S-1028: Kamen alle Commits des Hauptzweigs seit der Basis über `zustimmen`? Ja nur, wenn die Nachweise der Bewegungen des Hauptzweigs
    (`backlog.abnehmen`, `integration.vorspulen`, `integration.geruest_vorgespult`; wie `zustimmung._kette`) für `produkt` eine lückenlose Folge alt → neu bilden,
    die an der Basis oder davor beginnt, bei `main` endet und deren Schritte im Bereich Basis..main jeweils eine Zustimmung `zugestimmt` oder `freigegeben` in
    `zustimmungen` tragen. Ein Commit ohne Nachweis (am Nachweis vorbei bewegt) oder ohne Zustimmung gilt als nein. S-1041: Mit `mit_zustimmung=False` entfällt die Prüfung gegen `zustimmungen`, die lückenlose Folge der Nachweise genügt. Fail-closed: jeder Fehler ist nein."""
    try:
        felder = {"backlog.abnehmen": "hauptzweig", "integration.vorspulen": "produkte", "integration.geruest_vorgespult": "produkte"}
        schritte = []
        for e in kern.nachweise_lesen():
            feld = felder.get(e.get("art")) if e.get("ergebnis") == "DECIDED" else None
            liste = (e.get("daten") or {}).get(feld) if feld else None
            schritte += [(s.get("alt"), s.get("neu")) for s in liste if isinstance(s, dict) and s.get("produkt") == produkt] if isinstance(liste, list) else []
        im_bereich = []
        for alt, neu in schritte:
            if (prueflauf.COMMIT.fullmatch(alt or "") and prueflauf.COMMIT.fullmatch(neu or "") and neu != basis
                    and _git(ordner, "merge-base", "--is-ancestor", basis, neu).returncode == 0
                    and _git(ordner, "merge-base", "--is-ancestor", neu, main).returncode == 0):
                im_bereich.append((alt, neu))
        if not im_bereich or im_bereich[-1][1] != main:
            return False
        if any(alt != davor for (_, davor), (alt, _) in zip(im_bereich, im_bereich[1:])):
            return False
        if _git(ordner, "merge-base", "--is-ancestor", im_bereich[0][0], basis).returncode != 0:
            return False
        if not mit_zustimmung:  # S-1041: für ZEILEN_DATEIEN genügt die lückenlose Folge der Nachweise
            return True
        with kern.lesen() as db:
            ok = {z["commit_hash"] for z in db.execute("SELECT commit_hash FROM zustimmungen WHERE produkt = ? AND ergebnis IN ('zugestimmt', 'freigegeben')", (produkt,))}
        return all(neu in ok for _, neu in im_bereich)
    except (kern.Verweigert, OSError, ValueError, KeyError, TypeError):
        return False


def _blob_schreiben(ordner, inhalt):
    antwort = _git(ordner, "hash-object", "-w", "-t", "blob", "--no-filters", "--stdin", binaer=True, input=inhalt)
    return antwort.stdout.decode("ascii", errors="replace").strip() if antwort.returncode == 0 else ""


def _union(ordner, basis, alt, main, pfade, eingefuegt=None):
    """S-779: {Pfad: (Modus, Inhalt)} für die gemeinsamen Pfade beider Seiten, selbst gerechnet aus den drei Commits. None, sobald einer nicht in
    UNION_DATEIEN, ZEILEN_DATEIEN (S-1028), EINFUEGE_DATEIEN (S-1336), TEXT_DATEIEN (S-1396) oder OEFFENTLICH_DATEIEN (S-1478) steht, auf einer der drei Seiten fehlt oder keine
    gewöhnliche Datei ist, oder seine Regel nicht passt. `eingefuegt` (Liste) sammelt die Pfade, die nur die Einfüge-Regel rechnet; dafür verlangt
    `einarbeitbar` die Nachweisfolge."""
    if any(p not in UNION_DATEIEN + ZEILEN_DATEIEN + EINFUEGE_DATEIEN + TEXT_DATEIEN + OEFFENTLICH_DATEIEN for p in pfade):
        return None
    seiten = [_eintraege(ordner, c) for c in (basis, alt, main)]
    if any(s is None for s in seiten):
        return None
    ergebnis = {}
    for pfad in pfade:
        werte = [s.get(pfad) for s in seiten]
        if any(w is None or w[0] != DATEI for w in werte):
            return None
        inhalte = [_blob(ordner, w[1]) for w in werte]
        neu = None
        if any(i is None for i in inhalte):
            pass
        elif pfad == MANIFEST:  # S-1396: Dateien, die die Story löscht und der Hauptzweig nicht geändert hat
            neu = _manifest_rechnen(*inhalte, {p for p, w in seiten[0].items() if p not in seiten[1] and seiten[2].get(p) == w},
                                    {p for p, w in seiten[1].items() if w[0] in (DATEI, "100755")})
        elif pfad in ZEILEN_DATEIEN:
            neu = _testkarte_rechnen(*inhalte)
        else:
            neu = union_anhaengen(*inhalte) if pfad in UNION_DATEIEN else None
            if neu is None and pfad in EINFUEGE_DATEIEN + TEXT_DATEIEN + OEFFENTLICH_DATEIEN:
                neu = einfuegungen_rechnen(*inhalte)
                if neu is not None and not _eindeutig(pfad, neu):
                    neu = None
                if neu is not None and eingefuegt is not None:
                    eingefuegt.append(pfad)
        if neu is None:
            return None
        ergebnis[pfad] = (DATEI, neu)
    return ergebnis


def _baum_mit(ordner, baum, ersatz):
    """S-779: `baum` mit den Dateien `ersatz` {Pfad: (Modus, Blob)} an ihren vorhandenen Stellen, aus `ls-tree` und `mktree`, ohne Index. None, wenn ein Pfad
    fehlt oder git scheitert."""
    antwort = _git(ordner, *OHNE_ERSATZ, "ls-tree", "-z", "--full-tree", baum, binaer=True)
    if antwort.returncode != 0:
        return None
    je_name = {}
    for pfad, wert in ersatz.items():
        name, _, rest = pfad.partition("/")
        je_name.setdefault(name.encode("utf-8"), {})[rest] = wert
    zeilen, gefunden = [], set()
    for zeile in filter(None, antwort.stdout.split(b"\0")):
        kopf, _, name = zeile.partition(b"\t")
        if name in je_name:
            modus, typ, objekt = kopf.split()
            unten = je_name[name]
            if "" in unten:
                if typ != b"blob" or not prueflauf.COMMIT.fullmatch(unten[""][1]):
                    return None
                modus, objekt = (teil.encode("ascii") for teil in unten[""])
            else:
                neu = _baum_mit(ordner, objekt.decode("ascii"), unten) if typ == b"tree" else None
                if neu is None:
                    return None
                objekt = neu.encode("ascii")
            zeile = b" ".join((modus, typ, objekt)) + b"\t" + name
            gefunden.add(name)
        zeilen.append(zeile + b"\0")
    if gefunden != set(je_name):
        return None
    lauf = _git(ordner, "mktree", "-z", binaer=True, input=b"".join(zeilen))
    neu = lauf.stdout.decode("ascii", errors="replace").strip()
    return neu if lauf.returncode == 0 and prueflauf.COMMIT.fullmatch(neu) else None


def einarbeitungen_zahl(db, eintrag):
    """Block 6: Schritte des Takts in dieser Runde (gegen EINARBEITEN_MAX)."""
    return db.execute("SELECT COUNT(DISTINCT id) FROM einarbeitungen WHERE story = ? AND runde = ?", (eintrag["id"], eintrag["runde"])).fetchone()[0]


def pruefstand(db, eintrag, baeume, pflichten, m):
    """S-537 (H-51): Der Prüfstand der Story, neu gerechnet am Stand `baeume`, für den Nachweis des Einarbeitens. `prueflauf`: je mechanischem Kriterium und
    Pflichtprüfung ok, rot, veraltet oder fehlt (`prueflauf.stand`); `fachreview`: Kennungen der Pflicht-Reviews aus `pflichten`, die hier noch fehlen;
    `vollmessung`: je Pflicht-Suite gruen, rot oder fehlt an genau diesem Commit (`messlauf.vollmessung_stand`). Nur lesend und ohne git: Er läuft nach dem
    Merge und vor der neuen Messung. Die Tore rechnen Prüfläufe und Reviews selbst neu; die Vollmessung am Merge-Commit fordert `messlauf.nach_einarbeiten` an und
    verlangt `messlauf.nachmessung_tor` (S-471)."""
    import fachreview  # spät: fachreview importiert diese Datei
    import messlauf  # spät, wie in mergequeue
    suiten = prueflauf.vor_zustimmung(m)
    voll = [(b["produkt"], b["commit"], pid, []) for b in baeume if b.get("commit") for pid in suiten.get(b["produkt"]) or []]
    je_lauf = [(lauf, messlauf.vollmessung_stand(db, [lauf])) for lauf in voll]
    return {"prueflauf": [{"kriterium": s["kriterium"], "produkt": s["produkt"], "stand": s["stand"]} for s in prueflauf.stand(db, eintrag, baeume, m)],
            "fachreview": sorted({r["id"] for r, _, _ in fachreview.offen(db, eintrag, pflichten)}),
            "vollmessung": [{"pruefung": lauf[2], "produkt": lauf[0], "stand": next(s for s in ("fehlt", "rot", "gruen") if lage[s])} for lauf, lage in je_lauf]}


def kette(db, eintrag, produkt, commit):
    """Block 6: `commit` und die Commits derselben Runde, aus denen er nur durch Einarbeitungen des Takts entstand (nach_commit → von_commit), neuester zuerst.
    Ein Fachreview an einem davon gilt für `commit` (`fachreview.offen`): Eine Einarbeitung bringt nur Dateien, die der Story-Zweig nicht ändert, außer den
    UNION_DATEIEN; dort fügt der Story-Zweig gegenüber dem Hauptzweig weiter dieselben Zeilen am Ende an (gleiche Blöcke stehen schon im Hauptzweig).
    S-1028: Dasselbe gilt für ZEILEN_DATEIEN (Manifest, Testkarte): Die Story fügt dort weiter nur dieselben Zeilen zu, die der Takt selbst gerechnet hat. Das
    Fachreview gilt weiter; eine Testzeile ändert keine Prüfung (`testbasis.befehle` bleiben an `platforms.yaml` auf der SPERRLISTE gebunden), und nach der
    Einarbeitung misst `messlauf.nach_einarbeiten` die Suiten voll (`messlauf._karten` liest die Testkarte des Hauptzweigs mit).
    S-1336: ebenso für EINFUEGE_DATEIEN; die Story fügt dort weiter nur ihre eigenen Zeilen ein. S-1396: für TEXT_DATEIEN bleibt die Änderung der Story
    gegenüber dem Hauptzweig erhalten (Dreiwegemerge oder Einfügungen), eine entfernte Manifestzeile bleibt entfernt. S-1478: ebenso OEFFENTLICH_DATEIEN.
    S-1672: ebenso SCHALTERDOKU (nur Dreiwegemerge); ihren Abgleich gegen den Code misst die Vollmessung am Merge-Commit neu."""
    ergebnis = [commit]
    while True:
        zeile = db.execute("SELECT von_commit FROM einarbeitungen WHERE story = ? AND runde = ? AND produkt = ? AND nach_commit = ? ORDER BY rowid DESC LIMIT 1",
                           (eintrag["id"], eintrag["runde"], produkt, ergebnis[-1])).fetchone()
        if zeile is None or zeile["von_commit"] in ergebnis:
            return ergebnis
        ergebnis.append(zeile["von_commit"])


def _kopf(ordner, ref="HEAD"):
    """[commit, eltern (Liste), baum, autor, autor_mail, committer, committer_mail, nachricht] eines Commits, sonst None."""
    antwort = _git(ordner, *LOG_KOPF, ref, "--")
    werte = antwort.stdout.split("\0", 7)
    if antwort.returncode != 0 or len(werte) != 8:
        return None
    return [werte[0], werte[1].split(), *werte[2:7], werte[7].rstrip("\n")]


def _zweig_ref(ordner, story):
    antwort = _git(ordner, "symbolic-ref", "-q", "HEAD")
    return antwort.stdout.strip() == f"refs/heads/story/{story}" and antwort.returncode == 0


def _index_auf(ordner, commit):
    """Steht der Index auf dem Baum von `commit`? (Ohne Inhalt der Dateien, ohne Treiber.)"""
    return _git(ordner, "diff-index", "--cached", "--quiet", "--no-ext-diff", "--no-textconv", "--ignore-submodules=all", commit, "--").returncode == 0


OHNE_ERSATZ = ("--no-replace-objects",)  # R1-1: für die eigene Nachprüfung, auch wenn die Umgebung (`sicherung.git_umgebung`) fehlte
LEER = "000000"  # Modus in `diff-tree` für einen Pfad, den es auf dieser Seite nicht gibt
STUECK = 200  # Pfade je git-Aufruf beim Zurücknehmen


def _eintraege(ordner, commit):
    """R1-1: {Pfad: (Modus, Objekt)} aller Einträge im Baum eines Commits (`ls-tree -r --full-tree`, ohne Ersatzobjekte). None, wenn git es nicht sagen
    kann."""
    antwort = _git(ordner, *OHNE_ERSATZ, "ls-tree", "-r", "-z", "--full-tree", commit)
    if antwort.returncode != 0:
        return None
    eintraege = {}
    for teil in antwort.stdout.split("\0"):
        if not teil:
            continue
        kopf, tab, pfad = teil.partition("\t")
        felder = kopf.split()
        if not tab or not pfad or len(felder) != 3:
            return None
        eintraege[pfad] = (felder[0], felder[2])
    return eintraege


def _dreiwege(ordner, basis, story, haupt):
    """S-1071: Inhalt eines Pfads, den beide Seiten ändern, aus den Einträgen (Modus, Objekt) von Basis, Story-Spitze und Hauptzweig: `git merge-file -p`
    (reine Dateien, keine Attribute, kein Treiber) ohne Konflikt. None bei fehlendem Eintrag, anderem Modus als DATEI, Binärdatei oder Konflikt."""
    if any(e is None or e[0] != DATEI for e in (basis, story, haupt)):
        return None
    inhalte = [_blob(ordner, e[1]) for e in (story, basis, haupt)]
    if any(i is None or b"\0" in i for i in inhalte):
        return None
    with tempfile.TemporaryDirectory() as temp:
        pfade = []
        for name, inhalt in zip(("story", "basis", "haupt"), inhalte):
            pfad = os.path.join(temp, name)
            with open(pfad, "wb") as datei:
                datei.write(inhalt)
            pfade.append(pfad)
        antwort = _git(ordner, "merge-file", "-p", "-L", "story", "-L", "basis", "-L", "haupt", *pfade, binaer=True)
    return antwort.stdout if antwort.returncode == 0 else None


def _baum_nachpruefen(ordner, pruefung, neu):
    """Blinde Prüfung 0.13.0, R1-1: eigene Nachprüfung des Merge-Baums vor `read-tree`, ohne Ersatzobjekte und unabhängig von merge-tree. Die Basis wird
    neu bestimmt und muss genau die geprüfte sein. Dann je Pfad aus Basis, Story-Spitze (`alt`), Hauptzweig (`main`) und neuem Commit: Ändert der
    Story-Zweig ihn seit der Basis, trägt der neue Baum genau den Eintrag der Story-Spitze (Modus und Objekt; fehlt er dort, fehlt er auch hier), ändert ihn
    der Hauptzweig, genau den des Hauptzweigs, sonst den der Basis. Ändern ihn beide, ist es kein Merge des Takts, außer bei einem Pfad aus UNION_DATEIEN
    oder ZEILEN_DATEIEN (S-779, S-1028): Dann rechnet sie den Inhalt selbst aus Basis, `alt` und `main` (`_union`, rohe Bytes, ohne Attribute) und verlangt genau diesen Modus und
    Inhalt. Liefert "" oder die Ursache (`basis`, `git`, `baum`). Grenze: Sie rechnet auf demselben Graphen wie merge-base. Eine falsche Basis selbst (Grafts, `shallow`) halten die Umgebung
    (`sicherung.git_umgebung`) und die Weigerung (`prueflauf._git_befunde`), nicht diese Prüfung; sie fängt einen Baum, der nicht aus den drei Seiten folgt."""
    alt, main, basis = pruefung["alt"], pruefung["main"], pruefung["basis"]
    basen = _git(ordner, *OHNE_ERSATZ, "merge-base", "--all", alt, main)
    if basen.returncode != 0 or basen.stdout.split() != [basis]:
        return "basis"
    seiten = [_eintraege(ordner, c) for c in (basis, alt, main, neu)]
    if any(s is None for s in seiten):
        return "git"
    vorher, story, haupt, ergebnis = seiten
    for pfad in set().union(*seiten):
        von_story, von_haupt = story.get(pfad) != vorher.get(pfad), haupt.get(pfad) != vorher.get(pfad)
        if von_story and von_haupt and pfad in (pruefung.get("ueberlappung") or ()):  # S-1071: selbst gerechneter Dreiwegemerge, ohne Konflikt
            soll = _dreiwege(ordner, vorher.get(pfad), story.get(pfad), haupt.get(pfad))
            ist = ergebnis.get(pfad)
            if soll is None or ist is None or ist[0] != DATEI or _blob(ordner, ist[1]) != soll:
                return "baum"
            continue
        if von_story and von_haupt:
            union = _union(ordner, basis, alt, main, [pfad])
            ist = ergebnis.get(pfad)
            if union is None or ist is None or ist[0] != union[pfad][0] or _blob(ordner, ist[1]) != union[pfad][1]:
                return "baum"
            continue
        soll = story.get(pfad) if von_story else haupt.get(pfad) if von_haupt else vorher.get(pfad)
        if ergebnis.get(pfad) != soll:
            return "baum"
    return ""


def _frei(ordner, pfade):
    """R1-2: unmittelbar vor `read-tree` wie in `einarbeitbar`: Der Arbeitsbaum ist sauber (`STATUS`), und keine unversionierte oder ignorierte Datei liegt
    auf einem Pfad, den read-tree schreibt. Danach stammt jede Abweichung auf diesen Pfaden vom Takt (`_baum_wiederherstellen`)."""
    sauber, frei = _git(ordner, *STATUS), _git(ordner, *UNVERSIONIERT)
    return (sauber.returncode == 0 and not sauber.stdout.strip("\0") and frei.returncode == 0
            and not _beruehrt([p for p in frei.stdout.split("\0") if p], list(pfade)))


def _zusammenfuehren(story, pruefung, identitaet, e):
    """Block 6: der Merge selbst, nach `einarbeitbar` in derselben Transaktion, ohne `git merge` (blinde Prüfung zu Block 6, H1 und H2): Porcelain-`merge`
    läse `branch.<zweig>.mergeoptions` aus der gemeinsamen `.git/config`, die ein Skript in der Werkstatt schreiben kann (`-F<datei>` trüge eine beliebige
    Datei in die Nachricht des Merge-Commits der Firma, `-s<name>` startete `git-merge-<name>` aus PATH). Darum aus Plumbing, jeder Schritt in `e` vermerkt:
    1. HEAD steht auf `story/<story>` und genau auf dem geprüften alten Stand, sonst `schritt` vorher (nichts geändert).
    2. `commit-tree` des von merge-tree vorhergesagten Baums mit den Eltern (alt, main), der Identität der Firma, ohne Signatur. Kein Hook, keine
       Zweigoptionen. Nachgeprüft am Objekt: Eltern, Baum, Autor, Committer, Nachricht.
    3. Blinde Prüfung 0.13.0, R1-1: `_baum_nachpruefen`, sonst verweigert er `merge_baum_falsch` (nichts geändert, zurück an den T-UT).
    4. R1-2: Die Pfade des Diffs alt → neu sind frei (`_frei`), sonst `schritt` arbeitsbaum (nichts geändert). Dann `e["baum"] = "begonnen"` und
       `read-tree -m -u alt neu`: Index und Arbeitsbaum auf den neuen Baum; verweigert, wenn eine betroffene Datei im Arbeitsbaum geändert ist. Scheitert es
       mittendrin, stehen schon Dateien von neu da; die Marke sagt dem Zurücknehmen, dass es nachsehen muss. Danach `e["baum"] = True`.
    5. `update-ref refs/heads/story/<story> neu alt`: nur, wenn der Zweig noch auf dem alten Stand steht (Compare-and-Swap, `e["zweig"]`).
    6. HEAD auf neu, Index auf neu, Arbeitsbaum sauber.
    read-tree und update-ref laufen mit der Identität der Firma (R1-6: Reflog). Sonst verweigert er `einarbeiten_fehlgeschlagen` (`schritt`); zurück nimmt
    der Aufrufer (`einarbeitung_zuruecksetzen`)."""
    name, email = identitaet
    ordner, alt, main = pruefung["ordner"], pruefung["alt"], pruefung["main"]
    ref = f"refs/heads/story/{story}"
    konfig = _merge_konfig(name, email)
    e["identitaet"] = identitaet  # für das Zurücknehmen (Reflog)

    def scheitern(schritt):
        raise kern.Verweigert("einarbeiten_fehlgeschlagen", produkt=e["produkt"], schritt=schritt)

    if not _zweig_ref(ordner, story) or _ref_von(ordner, "HEAD") != alt:
        scheitern("vorher")
    text = f"Hauptzweig {pruefung['zweig']} ({main[:12]}) eingearbeitet: Takt der Firma, ohne Modell (Eintrag 060)"
    if pruefung.get("union"):
        text += f"; Union selbst gerechnet (Eintrag 094): {', '.join(pruefung['union'])}"
    lauf = _git(ordner, *konfig, "commit-tree", "--no-gpg-sign", "-p", alt, "-p", main, "-m", text, pruefung["baum"])
    neu = lauf.stdout.strip()
    if lauf.returncode != 0 or not prueflauf.COMMIT.fullmatch(neu):
        scheitern("commit")
    e["neu"] = neu
    kopf = _kopf(ordner, neu)
    if kopf is None or kopf[0] != neu or kopf[1] != [alt, main] or kopf[2] != pruefung["baum"]:
        scheitern("ergebnis")
    if kopf[3:7] != [name, email, name, email]:
        scheitern("identitaet")
    if kopf[7] != text:
        scheitern("nachricht")
    ursache = _baum_nachpruefen(ordner, pruefung, neu)
    if ursache:
        raise kern.Verweigert("merge_baum_falsch", produkt=e["produkt"], schritt="baum", ursache=ursache)
    pfade = _geaendert(ordner, alt, neu)
    if pfade is None or not _frei(ordner, pfade):
        scheitern("arbeitsbaum")
    e["pfade"], e["baum"] = pfade, "begonnen"
    if _git(ordner, *konfig, "read-tree", "-m", "-u", alt, neu).returncode != 0:
        scheitern("arbeitsbaum")
    e["baum"] = True
    if _git(ordner, *konfig, "update-ref", "-m", text, ref, neu, alt).returncode != 0:
        scheitern("zweig")
    e["zweig"] = True
    sauber = _git(ordner, *STATUS)
    if not _zweig_ref(ordner, story) or _ref_von(ordner, "HEAD") != neu or not _index_auf(ordner, neu) or sauber.returncode != 0 or sauber.stdout.strip("\0"):
        scheitern("sauber")


def _durch_verweis(ordner, pfad):
    """Liegt ein Ordner auf dem Weg zu `pfad` als Verweis im Arbeitsbaum? Dann schriebe oder löschte Python durch ihn hindurch woanders."""
    teile = pfad.split("/")[:-1]
    return any(Path(ordner).joinpath(*teile[:ende]).is_symlink() for ende in range(1, len(teile) + 1))


def _baum_wiederherstellen(e):
    """Blinde Prüfung 0.13.0, R1-2: `read-tree -m -u alt neu` ist mittendrin gescheitert oder abgebrochen, bevor es den Index schrieb. Der Index steht dann
    noch auf alt, im Arbeitsbaum stehen schon Dateien von neu. Die Pfade des Diffs alt → neu (`e["pfade"]`) waren unmittelbar davor sauber und frei
    (`_frei`); eine Abweichung dort stammt also vom Takt. Zurück auf alt, nur auf diesen Pfaden: was alt nicht hat, löschen (samt Ordnern, die dadurch leer
    werden), den Rest mit `checkout-index -f` aus dem Index holen. Nie durch einen Verweis hindurch, nie einen ganzen Ordner (dann Fehlschlag). Wahr, wenn
    alles gelang; ob der Stand stimmt, prüft danach `_baum_auf_alt`."""
    ordner, pfade = Path(e["ordner"]), e.get("pfade")
    if pfade is None or not _index_auf(ordner, e["alt"]) or any(_durch_verweis(ordner, p) for p in pfade):
        return False
    weg = sorted((p for p, (vorher, _) in pfade.items() if vorher == LEER), reverse=True)
    holen = sorted(p for p, (vorher, _) in pfade.items() if vorher != LEER)
    for pfad in weg:
        ziel = ordner / pfad
        if ziel.is_symlink() or ziel.is_file():
            ziel.unlink()
        elif os.path.lexists(ziel):
            return False
        eltern = ziel.parent
        while eltern != ordner and eltern.is_dir() and not eltern.is_symlink() and not any(eltern.iterdir()):
            eltern.rmdir()
            eltern = eltern.parent
    if any((ordner / p).is_dir() and not (ordner / p).is_symlink() for p in holen):
        return False
    return all(_git(ordner, "checkout-index", "-f", "--", *holen[i:i + STUECK]).returncode == 0 for i in range(0, len(holen), STUECK))


def _baum_auf_alt(e):
    """R1-2: Stehen die Pfade, die der Takt geschrieben hat, wieder wie in alt? Die versionierten ohne Änderung gegen den Index (der auf alt steht), die alt
    nicht hat, gibt es nicht, und kein `index.lock` blieb liegen (etwa nach einem harten Abbruch; entfernen darf ihn kein Agent)."""
    ordner, pfade = Path(e["ordner"]), e.get("pfade") or {}
    gitdir = prueflauf.arbeitsbaum_gitdir(ordner, e["produkt"])
    if gitdir is None or os.path.lexists(gitdir / "index.lock"):
        return False
    if any(os.path.lexists(ordner / p) for p, (vorher, _) in pfade.items() if vorher == LEER):
        return False
    versioniert = sorted(p for p, (vorher, _) in pfade.items() if vorher != LEER)
    return all(_git(ordner, "diff", "--quiet", "--no-ext-diff", "--no-textconv", "--ignore-submodules=all", "--", *versioniert[i:i + STUECK]).returncode == 0
               for i in range(0, len(versioniert), STUECK))


def _zuruecknehmen(e):
    """Nur den eigenen Schritt zurücknehmen, nie fremde Arbeit: den Zweig per Compare-and-Swap von `neu` auf den alten Stand (steht dort ein fremder
    Commit, bleibt er, und es gilt als Fehlschlag), dann Index und Arbeitsbaum. Hat read-tree den Index geschrieben (`baum` wahr, oder `begonnen` und der
    Index auf neu, etwa nach einer Zeitgrenze), mit `read-tree -m -u neu alt` (verweigert, wenn jemand dort geändert hat); ist es mittendrin gescheitert
    (`begonnen`, Index auf alt), mit `_baum_wiederherstellen` (R1-2). Ohne eigenen Schritt (`baum`, `zweig`) gibt es nichts zurückzunehmen. Wahr, wenn
    danach HEAD auf `story/<story>` und der Zweig auf dem alten Stand steht, der Index auf dessen Baum und, wenn read-tree lief, die Pfade des Takts im
    Arbeitsbaum wie in alt (`_baum_auf_alt`); Änderungen anderer an anderen Pfaden bleiben. Mit der Identität der Firma (R1-6: Reflog)."""
    ordner, alt, neu = e["ordner"], e["alt"], e["neu"]
    baum = e.get("baum")
    if not baum and not e.get("zweig"):
        return True
    konfig = _merge_konfig(*e["identitaet"]) if e.get("identitaet") else ()
    if e.get("zweig") and _git(ordner, *konfig, "update-ref", "-m", "Einarbeiten zurückgenommen (Eintrag 060)", f"refs/heads/story/{e['story']}", alt,
                               neu).returncode != 0:
        return False
    if baum is True or (baum and _index_auf(ordner, neu)):
        if _git(ordner, *konfig, "read-tree", "-m", "-u", neu, alt).returncode != 0:
            return False
    elif baum and not _baum_wiederherstellen(e):
        return False
    return _zweig_ref(ordner, e["story"]) and _ref_von(ordner, "HEAD") == alt and _index_auf(ordner, alt) and (not baum or _baum_auf_alt(e))


def _zuruecksetzen_melden(fehlgeschlagen, db=None):
    """Konnte der Takt seinen Schritt nicht sicher zurücknehmen, hören es Stab und Gruender sofort (Systemnachricht, Vorgang die Story), dazu ein Nachweis.
    In der offenen Transaktion (`db`) oder in einer eigenen. Scheitert die Meldung, bleibt der ursprüngliche Fehler."""
    def schreiben(db):
        for e in fehlgeschlagen:
            text = (f"Story {e['story']}, Produkt {e['produkt']}: Der Takt konnte seinen Schritt beim Einarbeiten des Hauptzweigs nicht sicher zurücknehmen "
                    f"(Eintrag 060). Erwartet: story/{e['story']} auf {e['alt'][:12]}, Index auf dessen Baum; der Merge-Commit der Firma war "
                    f"{(e['neu'] or '–')[:12]}. Prüfen: `git -C werkstatt/{e['story']}/{e['produkt']} status` und `… log -3`, der Reflog hält den Verlauf.")
            nachrichten = [bus.systemnachricht(db, "takt", an, "info.system.notice", e["story"], text) for an in ("stabs-agent", "gruender")]
            kern.nachweis("integration.einarbeiten_zuruecksetzen_fehlgeschlagen",
                          {"story": e["story"], "produkt": e["produkt"], "alt": e["alt"], "neu": e["neu"], "main": e["main"], "nachrichten": nachrichten},
                          "REFUSED", akteur="takt", db=db)
    try:
        if db is not None:
            schreiben(db)
        else:
            with kern.transaktion() as eigene:
                schreiben(eigene)
    except Exception:  # Der Fehlschlag soll den ursprünglichen Fehler nicht verdecken.
        traceback.print_exc(file=sys.stderr)


def einarbeitung_zuruecksetzen(erledigt, db=None):
    """Block 6: nach einem Fehler im selben Schritt jeden begonnenen Merge zurücknehmen, den neuesten zuerst (wie `zuruecksetzen` beim Vorspulen). Jeder
    Fehler beim Zurücknehmen, auch eine unsichere Konfiguration (dann läuft kein git), ein Zeitlimit oder OSError, zählt als Fehlschlag dieses Produkts; die
    übrigen werden trotzdem zurückgenommen. Fehlschläge meldet `_zuruecksetzen_melden`. `db` nur aus der offenen Transaktion, sonst schriebe die Meldung an
    ihr vorbei. Leert `erledigt`, liefert die Fehlschläge."""
    fehlgeschlagen = []
    for e in reversed(erledigt):
        try:
            ok = _zuruecknehmen(e)
        except Exception:
            ok = False
        if not ok:
            fehlgeschlagen.append(e)
    erledigt.clear()
    if fehlgeschlagen:
        _zuruecksetzen_melden(fehlgeschlagen, db)
    return fehlgeschlagen


def grund_einarbeiten(grund, produkte=None):
    """Text für den T-UT, warum der Takt nicht selbst eingearbeitet hat. Dateinamen einzeilig und bereinigt (`_einzeilig`)."""
    teile = []
    for p in produkte or []:
        dateien = ", ".join(f"`{_einzeilig(d, 120)}`" for d in (p.get("befunde") or p.get("dateien", []))[:5])
        stand = f" (Hauptzweig {p['main'][:12]}, dein Kopf enthält ihn nicht)" if prueflauf.COMMIT.fullmatch(p.get("main") or "") else ""  # S-1028 (7)
        teile.append(f"{p['produkt']}: {GRUENDE_EINARBEITEN.get(p['grund'], p['grund'])}" + (f" ({dateien})" if dateien else "") + stand)
    return ("Der Takt hat nicht selbst eingearbeitet (Eintrag 060): " + ("; ".join(teile) if teile else GRUENDE_EINARBEITEN.get(grund, grund)) + ".")


def _nicht_eingearbeitet(db, eintrag, alt, grund, produkte=None):
    """Rückgabe wie bisher (Eintrag 040, `zurueckgeben`: neue Runde, zählt nicht gegen die Rundengrenze), dazu ein Nachweis mit den Gründen. Bei
    `objekte_unecht` (N-1) ohne den Rat, den Hauptzweig selbst einzuarbeiten: Das git des T-UT läse dieselben Objekte."""
    vorne = "" if grund == GRUND_OBJEKTE else grund_hauptzweig(eintrag["id"], alt) + " "
    zurueckgeben(db, eintrag, vorne + grund_einarbeiten(grund, produkte), codes=[grund, *(p["grund"] for p in produkte or [])])
    gruende = {p["produkt"]: p["grund"] for p in produkte or []}
    kern.nachweis("integration.nicht_eingearbeitet", {"story": eintrag["id"], "runde": eintrag["runde"], "grund": grund, "produkte": gruende}, "REFUSED",
                  akteur="takt", db=db)
    return {"story": eintrag["id"], "status": "zurueck", "grund": grund, "produkte": gruende}


def _feste_pruefungen(pruefungen):
    """S-432 (A-k23 Teil 7): Auch der Merge-Commit des Takts entsteht in einem Produkt aus dem Gerüst nur mit grünen festen Prüfungen. Sie laufen vor jedem
    Merge auf dem Baum aus merge-tree, den `_zusammenfuehren` committet. Liefert je Produkt ohne grünes Ergebnis {produkt, grund, befunde}."""
    aus_geruest = produkte_aus_geruest(kern.modell())
    nein = []
    for p in pruefungen:
        if p["produkt"] not in aus_geruest:
            continue
        try:
            festpruefung.pruefen(_git, p["ordner"], [p["alt"], p["main"]], p["baum"])
        except kern.Verweigert as fehler:
            if fehler.grund not in ("festpruefung_rot", "festpruefung_nicht_moeglich"):
                raise
            nein.append({"produkt": p["produkt"], "grund": fehler.grund, "befunde": fehler.daten.get("befunde", [])})
    return nein


# --- S-1784: Rechnen ohne Schreibtransaktion --------------------------------
# Der Takt hält beim Einarbeiten die Schreibsperre nicht, während git läuft. Er rechnet denselben Weg erst auf einer Kopie der Datenbank im Speicher (ohne
# Kette) und merkt sich dabei die Antworten von git. In der Transaktion läuft derselbe Code noch einmal, git kommt nur aus diesem Vorrat; vorher vergleicht er
# die Köpfe und Hauptzweige, die er aus den Dateien liest. Gemergt wird dazwischen, außerhalb der Transaktion.

_VORRAT = threading.local()
RUNDEN_VORRAT = 3


class MergeFaellig(Exception):
    """Der Weg verlangt einen Merge: `nach` (nach dem fertigen Bericht), die Prüfungen, die Identität und was die Buchung danach braucht."""

    def __init__(self, nach, pruefungen, identitaet, alt=(), baeume=(), pflichten=()):
        super().__init__("merge_faellig")
        self.nach, self.pruefungen, self.identitaet = nach, pruefungen, identitaet
        self.alt, self.baeume, self.pflichten = alt, baeume, pflichten


class _GitFehlt(BaseException):
    """In der Transaktion fehlt eine Antwort von git im Vorrat: zurückrollen und neu rechnen. BaseException, damit kein `except Exception` es schluckt."""


def _konfig_aufruf(args):
    """`git config --file <datei>`: die Prüfung der Git-Konfiguration (`prueflauf._konfig_lesen`). Sie gilt je Aufruf, ohne Zwischenspeicher."""
    return len(args) > 3 and list(args[1:3]) == ["config", "--file"]


def _git_schluessel(args, rest):
    """Was die Antwort eines git-Aufrufs bestimmt. Dateien im Temp-Ordner (`merge-file`) zählen mit ihrem Inhalt, ihr Name ist jedes Mal neu. Die Datei einer
    Konfigurationsprüfung zählt an jedem Ort mit Pfad und Inhalt: Eine geänderte Konfiguration hat keine Antwort im Vorrat."""
    temp = tempfile.gettempdir() + os.sep
    teile = []
    for teil in map(str, args):
        if teil.startswith(temp) and os.path.isfile(teil):
            with open(teil, "rb") as datei:
                teil = "inhalt:" + hashlib.sha256(datei.read()).hexdigest()
        teile.append(teil)
    if _konfig_aufruf(args):
        try:
            with open(args[3], "rb") as datei:
                teile.append("stand:" + hashlib.sha256(datei.read()).hexdigest())
        except OSError:
            teile.append("stand:unlesbar")
    env = rest.get("env") or {}
    return (tuple(teile), rest.get("input"), str(rest.get("cwd") or ""), bool(rest.get("text")), env.get("GIT_DIR"), env.get("GIT_WORK_TREE"))


class _GitAusVorrat:
    """Steht in `prueflauf` und `backlog` an der Stelle von `subprocess`. Ohne aktiven Vorrat in diesem Thread läuft alles unverändert."""

    def __init__(self, echt):
        self._echt = echt

    def __getattr__(self, name):
        return getattr(self._echt, name)

    def run(self, args, *weitere, **rest):
        aktiv = getattr(_VORRAT, "aktiv", None)
        if aktiv is None or not isinstance(args, (list, tuple)) or not args or args[0] != "git":
            return self._echt.run(args, *weitere, **rest)
        vorrat, rechnet = aktiv
        schluessel = _git_schluessel(args, rest)
        frisch = rechnet and _konfig_aufruf(args)  # beim Rechnen nie aus dem Vorrat
        if frisch or schluessel not in vorrat:
            if not rechnet:
                raise _GitFehlt()
            antwort = self._echt.run(args, *weitere, **rest)
            if frisch and _git_schluessel(args, rest) != schluessel:
                return antwort  # während des Lesens geändert: nicht merken, die Buchung rechnet dann neu
            vorrat[schluessel] = antwort
        return vorrat[schluessel]


@contextlib.contextmanager
def _aus_vorrat(vorrat, rechnet):
    import backlog  # spät: backlog kennt diese Datei
    for modul in (prueflauf, backlog):
        if not isinstance(modul.subprocess, _GitAusVorrat):
            modul.subprocess = _GitAusVorrat(modul.subprocess)
    davor = getattr(_VORRAT, "aktiv", None)
    _VORRAT.aktiv = (vorrat, rechnet)
    try:
        yield
    finally:
        _VORRAT.aktiv = davor


def _ref_datei(gitdir, gemeinsam):
    """(Ref, Commit) des HEAD in `gitdir`, nur aus Dateien gelesen (lose Refs, sonst `packed-refs` in `gemeinsam`). ("", "") ohne Antwort."""
    try:
        text = (gitdir / "HEAD").read_text(encoding="utf-8").strip()
        if not text.startswith("ref: "):
            return "", text
        ref = text[5:]
        if (gemeinsam / ref).is_file():
            return ref, (gemeinsam / ref).read_text(encoding="utf-8").strip()
        for zeile in (gemeinsam / "packed-refs").read_text(encoding="utf-8").splitlines():
            commit, _, name = zeile.partition(" ")
            if name == ref:
                return ref, commit
        return ref, ""
    except (OSError, UnicodeDecodeError):
        return "", ""


def refstaende(story):
    """{produkt: ((Zweig, Kopf) des Arbeitsbaums, (Hauptzweig, Commit))} ohne git, zum Vergleich in der Transaktion."""
    ergebnis = {}
    for ordner in sorted((kern.home() / "werkstatt" / story).glob("*")):
        gitdir = prueflauf.arbeitsbaum_gitdir(ordner, ordner.name)
        if gitdir is None:
            continue
        haupt = kern.home() / "produkte" / ordner.name / ".git"
        ergebnis[ordner.name] = (_ref_datei(gitdir, haupt), _ref_datei(haupt, haupt))
    return ergebnis


def ohne_git_buchen(story, buchen, staende=None):
    """Führt `buchen(db)` in einer Schreibtransaktion aus, ohne dass darin git läuft, und liefert sein Ergebnis. `buchen` muss die Bedingungen der Datenbank
    selbst neu prüfen. `staende` (`refstaende`): der Stand, auf dem schon außerhalb gerechnet wurde (nach einem Merge). Haben sich Köpfe oder Hauptzweige
    geändert, verweigert es `story_geaendert` und bucht nichts."""
    for _ in range(RUNDEN_VORRAT):
        vorher = refstaende(story) if staende is None else staende
        vorrat = {}
        kopie = sqlite3.connect(":memory:", isolation_level=None)
        kopie.row_factory = sqlite3.Row
        try:
            with kern.lesen() as db:
                db.backup(kopie)
            with kern.ohne_kette(), _aus_vorrat(vorrat, True):
                buchen(kopie)  # `Verweigert` und `MergeFaellig` gehen hier schon hinaus: Zu buchen ist dann nichts.
        finally:
            kopie.close()
        try:
            with kern.transaktion() as db:
                if refstaende(story) != vorher:
                    raise kern.Verweigert("story_geaendert")
                with _aus_vorrat(vorrat, False):
                    return buchen(db)
        except _GitFehlt:
            continue
    raise kern.Verweigert("story_geaendert")


def einarbeiten_ohne_sperre(story, pruefen, erledigt, befunde=None):
    """S-1784: Schritt `einarbeiten` des Takts. `pruefen(db)` liefert die unveränderte, freie Story (`takt._einarbeiten_frei`). Alle Merges oder keiner:
    Verweigert nach einem Merge etwas, nimmt der Aufrufer die Merges aus `erledigt` zurück."""
    vorher = refstaende(story)  # Stand, auf dem gerechnet wird; eine Rückgabe nach gescheitertem Merge gilt nur für ihn
    try:
        return ohne_git_buchen(story, lambda db: einarbeiten(db, pruefen(db), erledigt, befunde, aussen=True))
    except MergeFaellig as faellig:
        plan = faellig
    for p in plan.pruefungen:
        e = {"story": story, "produkt": p["produkt"], "ordner": p["ordner"], "alt": p["alt"], "neu": "", "main": p["main"], "baum": False, "zweig": False}
        erledigt.append(e)
        try:
            _zusammenfuehren(story, p, plan.identitaet, e)
        except kern.Verweigert as fehler:
            if not plan.nach:
                raise
            fehlgeschlagen = einarbeitung_zuruecksetzen(erledigt)
            if fehler.grund == GRUND_UNSICHER and not fehlgeschlagen:
                raise
            gescheitert = _gescheitert(fehler, fehlgeschlagen)

            def zurueck(db):
                eintrag = pruefen(db)
                if eintrag["status"] not in ("in_arbeit", "geprueft_team", "geprueft_aussen"):
                    raise kern.Verweigert("status_falsch", status=eintrag["status"])
                return _nicht_eingearbeitet(db, eintrag, plan.alt, gescheitert[0]["grund"], gescheitert)

            return ohne_git_buchen(story, zurueck, vorher)
    staende = refstaende(story)
    for e in erledigt:
        kopf, haupt = staende.get(e["produkt"], (("", ""), ("", "")))
        if kopf[1] != e["neu"] or haupt[1] != e["main"]:
            raise kern.Verweigert("story_geaendert")

    def buchen(db):
        eintrag = pruefen(db)
        _noch_frei(db, eintrag, plan)
        if plan.nach:
            return _buchen_nach_bericht(db, eintrag, erledigt, plan.baeume, plan.pflichten, plan.identitaet)
        return _buchen_vor_bericht(db, eintrag, erledigt, plan.identitaet)

    return ohne_git_buchen(story, buchen, staende)


def _noch_frei(db, eintrag, plan):
    """S-1784: Was vor dem Merge galt und sich währenddessen in der Datenbank ändern kann, unter der Schreibsperre noch einmal."""
    import etappenlauf  # spät: etappenlauf kennt über messlauf diese Datei
    m = kern.modell()
    if mergequeue.menschen_warten(db).get(eintrag["id"]):
        raise kern.Verweigert("story_geaendert")
    produkte = [b["produkt"] for b in plan.baeume if b.get("commit")] or [p["produkt"] for p in plan.pruefungen]
    etappenlauf.stopp_verlangen(db, eintrag["id"], produkte)
    if plan.nach:
        mergequeue.verlangen(db, m, eintrag["id"], produkte)
        if mergequeue.weicht(db, m, eintrag["id"]):
            raise kern.Verweigert("hauptzweig_reserviert", ersatz="Eine andere Story ist in der Merge-Queue an der Reihe.")
    if mergequeue.sperrt_einarbeiten(db, m, eintrag, plan.baeume):
        raise kern.Verweigert("pflicht_messlauf", ersatz="Ein Pflicht-Messlauf am aktuellen Commit ist angefordert, läuft oder ist rot.")
    if einarbeitungen_zahl(db, eintrag) >= EINARBEITEN_MAX:
        raise kern.Verweigert("story_geaendert")


def _gescheitert(fehler, fehlgeschlagen):
    if fehlgeschlagen:
        return [{"produkt": e["produkt"], "grund": "zuruecksetzen_fehlgeschlagen"} for e in fehlgeschlagen]
    # R1-1: Eine falsche Nachprüfung des Merge-Baums behält ihren Grund für den T-UT und die Kette.
    return [{"produkt": fehler.daten.get("produkt") or "", "grund": "merge_baum_falsch" if fehler.grund == "merge_baum_falsch" else "einarbeiten_fehlgeschlagen"}]


def einarbeiten_vor_bericht(db, eintrag, erledigt, befunde=None, aussen=False):
    """S-705: Notfallpatch während einer Release-Reservierung vor dem fertigen Bericht. Die Plattform arbeitet den Hauptzweig ein, wenn kein Urteil nötig ist
    (`einarbeitbar`, feste Prüfungen, Deckel); sonst bleibt es beim T-UT, ohne Rückgabe und ohne Runde. Kein Berichtsstand, die Reservierung bleibt.
    `erledigt` wie bei `einarbeiten`. S-1276 (FR-411): Unter Merge-Stopp (S-473) verweigert er `etappenlauf_rot`, wie nach dem Bericht."""
    kennung = eintrag["id"]
    baeume = prueflauf.koepfe(kennung)
    alt = veraltet(baeume)
    if not alt:
        return {"story": kennung, "status": "aktuell"}
    import etappenlauf  # spät: etappenlauf kennt über messlauf diese Datei
    etappenlauf.stopp_verlangen(db, kennung, [b["produkt"] for b in baeume if b.get("commit")])
    m = kern.modell()
    if mergequeue.sperrt_einarbeiten(db, m, eintrag, baeume) or einarbeitungen_zahl(db, eintrag) >= EINARBEITEN_MAX:
        return {"story": kennung, "status": "beim_t_ut"}
    identitaet = firmen_identitaet()
    produkte = {a["produkt"] for a in alt}
    for produkt in sorted(produkte):
        objekte_verlangen(produkt, befunde)
    pruefungen = [einarbeitbar(b, ueberlappung=True) for b in baeume if b["produkt"] in produkte]
    if any(not p["ok"] for p in pruefungen) or _feste_pruefungen(pruefungen):
        return {"story": kennung, "status": "beim_t_ut"}
    if aussen:  # S-1784: der Merge läuft außerhalb der Transaktion
        raise MergeFaellig(False, pruefungen, identitaet, alt, baeume)
    for p in pruefungen:
        e = {"story": kennung, "produkt": p["produkt"], "ordner": p["ordner"], "alt": p["alt"], "neu": "", "main": p["main"], "baum": False, "zweig": False}
        erledigt.append(e)
        _zusammenfuehren(kennung, p, identitaet, e)  # scheitert einer, nimmt der Aufrufer alle zurück
    return _buchen_vor_bericht(db, eintrag, erledigt, identitaet)


def _buchen_vor_bericht(db, eintrag, erledigt, identitaet):
    kennung = eintrag["id"]
    schritt, ts = kern.neue_id(db, "EI"), kern.jetzt_iso()
    for e in erledigt:
        db.execute("INSERT INTO einarbeitungen (id, story, runde, produkt, von_commit, nach_commit, main_sha, zeit) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (schritt, kennung, eintrag["runde"], e["produkt"], e["alt"], e["neu"], e["main"], ts))
    staende = [{"produkt": e["produkt"], "von": e["alt"], "nach": e["neu"], "main": e["main"]} for e in erledigt]
    kern.nachweis("integration.einarbeiten", {"id": schritt, "story": kennung, "runde": eintrag["runde"], "produkte": staende, "vor_bericht": True,
                                              "identitaet": identitaet[0]}, akteur="takt", db=db)
    return {"id": schritt, "story": kennung, "status": "eingearbeitet", "runde": eintrag["runde"], "produkte": staende}


def einarbeiten(db, eintrag, erledigt, befunde=None, aussen=False):
    """Block 6: Schritt `einarbeiten` in der offenen Transaktion `db`; sie serialisiert gegen Abnahme, Prüfungen und Rückgaben. Der Takt ruft es über
    `einarbeiten_ohne_sperre` (S-1784): git kommt dann aus dem Vorrat, und statt zu mergen wirft es mit `aussen` `MergeFaellig`. Entschieden wird hier, nicht
    beim Lesen der fälligen Arbeit:
    - Stand geändert: Rückgabe wie bisher (`grund_stand`). Ohne Hauptzweig: verweigert `kein_hauptzweig`. Hauptzweig nicht weiter: nichts zu tun.
    - Deckel (EINARBEITEN_MAX Schritte je Runde) erreicht, Identität der Firma ungültig, ein Produkt nicht `einarbeitbar` oder ein Merge gescheitert:
      Rückgabe wie bisher (`grund_hauptzweig` und Grund), nach `einarbeitung_zuruecksetzen` im selben Schritt.
    - Sonst je veraltetem Produkt der Merge (alle oder keiner), dann in derselben Transaktion: Berichtsstand auf den Merge-Commit (nur, wenn er noch auf dem
      alten steht), Zeilen in `einarbeitungen`, `geaendert` der Story neu, Nachweis `integration.einarbeiten`. Die Runde bleibt.
    `erledigt` füllt sich mit den begonnenen Merges. Scheitert danach etwas (Datenbank, Nachweis, Commit), nimmt der Aufrufer sie außerhalb der Transaktion
    zurück (`einarbeitung_zuruecksetzen`). Eine unsichere Git-Konfiguration verweigert ohne Rückgabe (`git_konfiguration_unsicher`).
    Nachprüfung zu 0.13.0, N-1: Vor `einarbeitbar` je veraltetem Produkt `objekte_verlangen` (S-672: `befunde` aus `objekte_vorab`, vor der Transaktion).
    Mit Befund von fsck kein Merge: Rückgabe mit `objekte_unecht` (ohne den Rat, selbst einzuarbeiten) und einmal je Produkt eine Nachricht an Stab und
    Gruender, in dieser Transaktion. Ohne vollständiges Ergebnis verweigert der Schritt ohne Rückgabe (`objekte_zeitlimit`, `objekte_ungeprueft`).
    OPL-202 (N1): Wartet die Story auf einen Menschen (`mergequeue.menschen_warten`), arbeitet die Plattform sie nicht ein: Antwort `wartet_auf_mensch` mit den
    Außenschritten, ohne git, ohne Merge, ohne Rückgabe und ohne Weigerung, wie `aktuell`. Sonst reservierte sie über die Schlussmessung den Hauptzweig."""
    kennung = eintrag["id"]
    wartet = mergequeue.menschen_warten(db).get(kennung)
    if wartet:
        return {"story": kennung, "status": "wartet_auf_mensch", "aussenschritte": wartet}
    if eintrag["ebene"] == "story" and eintrag["status"] in mergequeue.VOR_BERICHT and not eintrag["bericht_fertig"]:  # S-1071: jede Story vor dem Bericht
        return einarbeiten_vor_bericht(db, eintrag, erledigt, befunde, aussen)
    if eintrag["ebene"] != "story" or eintrag["status"] not in ("in_arbeit", "geprueft_team", "geprueft_aussen") or not eintrag["bericht_fertig"]:
        raise kern.Verweigert("status_falsch", status=eintrag["status"], bericht_fertig=eintrag["bericht_fertig"])
    baeume = prueflauf.koepfe(kennung)
    unterschiede = abweichung(db, eintrag, baeume)
    if unterschiede:
        zurueckgeben(db, eintrag, grund_stand(unterschiede), art="stand_geaendert", codes=["stand_geaendert"])
        return {"story": kennung, "status": "zurueck", "grund": "stand_geaendert"}
    ohne = ohne_hauptzweig(baeume)
    if ohne:
        raise kern.Verweigert("kein_hauptzweig", produkte=ohne)
    alt = veraltet(baeume)
    if not alt:
        return {"story": kennung, "status": "aktuell"}
    m = kern.modell()
    mergequeue.verlangen(db, m, kennung, [b["produkt"] for b in baeume if b.get("commit")])  # S-704: Wartende arbeitet die Plattform nicht ein
    import etappenlauf  # spät: etappenlauf kennt über messlauf diese Datei
    etappenlauf.stopp_verlangen(db, kennung, [b["produkt"] for b in baeume if b.get("commit")])  # S-473: den roten Hauptzweig arbeitet die Plattform nicht ein
    if mergequeue.sperrt_einarbeiten(db, m, eintrag, baeume):
        raise kern.Verweigert("pflicht_messlauf", ersatz="Ein Pflicht-Messlauf am aktuellen Commit ist angefordert, läuft oder ist rot.")
    if einarbeitungen_zahl(db, eintrag) >= EINARBEITEN_MAX:
        return _nicht_eingearbeitet(db, eintrag, alt, "deckel")
    try:
        identitaet = firmen_identitaet()
    except kern.Verweigert as fehler:
        return _nicht_eingearbeitet(db, eintrag, alt, fehler.grund)
    produkte = {a["produkt"] for a in alt}
    unecht = []
    for p in sorted(produkte):
        try:
            objekte_verlangen(p, befunde)
        except kern.Verweigert as fehler:
            if fehler.grund != GRUND_OBJEKTE:
                raise
            unecht.append({"produkt": p, "grund": GRUND_OBJEKTE, "ursache": fehler.daten.get("ursache")})
    if unecht:
        for u in unecht:
            _objekte_melden(db, u["produkt"], u["ursache"], "takt")
        return _nicht_eingearbeitet(db, eintrag, alt, GRUND_OBJEKTE, unecht)
    pruefungen = [einarbeitbar(b) for b in baeume if b["produkt"] in produkte]
    nein = [p for p in pruefungen if not p["ok"]]
    if not nein:
        nein = _feste_pruefungen(pruefungen)
    if nein:
        return _nicht_eingearbeitet(db, eintrag, alt, nein[0]["grund"], nein)
    if mergequeue.weicht(db, m, kennung):  # S-1723: nur zur Rückgabe an der fremden Reservierung vorbei, nie zum Einarbeiten
        raise kern.Verweigert("hauptzweig_reserviert", ersatz="Eine andere Story ist in der Merge-Queue an der Reihe.")
    # S-537: git für den Nachweis vor dem Merge, damit ein Fehler dabei keinen gelungenen Merge zurücknimmt. Die Dateien des Story-Zweigs ändert der Merge nicht.
    import fachreview  # spät, wie in `pruefstand`
    pflichten = fachreview.pflichten(baeume, m, fachreview.angefordert(db, kennung))
    if aussen:  # S-1784: der Merge läuft außerhalb der Transaktion
        raise MergeFaellig(True, pruefungen, identitaet, alt, baeume, pflichten)
    try:
        for p in pruefungen:
            e = {"story": kennung, "produkt": p["produkt"], "ordner": p["ordner"], "alt": p["alt"], "neu": "", "main": p["main"], "baum": False, "zweig": False}
            erledigt.append(e)
            _zusammenfuehren(kennung, p, identitaet, e)
    except kern.Verweigert as fehler:
        fehlgeschlagen = einarbeitung_zuruecksetzen(erledigt, db)
        if fehler.grund == GRUND_UNSICHER and not fehlgeschlagen:
            raise
        gescheitert = _gescheitert(fehler, fehlgeschlagen)
        return _nicht_eingearbeitet(db, eintrag, alt, gescheitert[0]["grund"], gescheitert)
    return _buchen_nach_bericht(db, eintrag, erledigt, baeume, pflichten, identitaet)


def _buchen_nach_bericht(db, eintrag, erledigt, baeume, pflichten, identitaet):
    kennung, m = eintrag["id"], kern.modell()
    schritt, ts, anzahl = kern.neue_id(db, "EI"), kern.jetzt_iso(), einarbeitungen_zahl(db, eintrag) + 1
    for e in erledigt:
        if db.execute("UPDATE berichtsstaende SET commit_hash = ?, ts = ? WHERE story = ? AND runde = ? AND produkt = ? AND commit_hash = ?",
                      (e["neu"], ts, kennung, eintrag["runde"], e["produkt"], e["alt"])).rowcount != 1:
            raise kern.Verweigert("story_geaendert")
        db.execute("INSERT INTO einarbeitungen (id, story, runde, produkt, von_commit, nach_commit, main_sha, zeit) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (schritt, kennung, eintrag["runde"], e["produkt"], e["alt"], e["neu"], e["main"], ts))
    db.execute("UPDATE eintraege SET geaendert = ? WHERE id = ?", (ts, kennung))
    staende = [{"produkt": e["produkt"], "von": e["alt"], "nach": e["neu"], "main": e["main"]} for e in erledigt]
    neu = {(e["produkt"], e["alt"]): e["neu"] for e in erledigt}  # S-537: neu gerechnet am Merge-Commit
    lage = pruefstand(db, eintrag, [{**b, "commit": neu.get((b["produkt"], b["commit"]), b["commit"])} for b in baeume],
                      [(r, p, neu.get((p, c), c)) for r, p, c in pflichten], m)
    import messlauf  # spät: messlauf kennt über prueflauf diese Datei
    messlauf.nach_einarbeiten(db, m, eintrag, staende)  # S-471: neu messen, ohne Rückgabe
    mergequeue.fortschreiben(db, m)  # S-704: Mit der Schlussmessung am Merge-Commit ist reserviert
    kern.nachweis("integration.einarbeiten", {"id": schritt, "story": kennung, "runde": eintrag["runde"], "produkte": staende, "anzahl": anzahl,
                                              "hoechstens": EINARBEITEN_MAX, "identitaet": identitaet[0], "pruefstand": lage}, akteur="takt", db=db)
    return {"id": schritt, "story": kennung, "status": "eingearbeitet", "runde": eintrag["runde"], "produkte": staende, "anzahl": anzahl}


@kern.antwortet
@meldet
def integrieren_mensch(mensch, story, *, vorab=None, danach=None):
    """`firma produkt integrieren <story>`: eine abgenommene Story von Hand in den Hauptzweig vorspulen, etwa eine von vor Eintrag 040. Mit Nachweis.
    Gibt es einen berichteten Stand der letzten Runde, gilt er; sonst der HEAD des Arbeitsbaums (Entscheidung des Menschen).
    S-723 (Nachbesserung, Befund 3): Nur der Werkzeugschritt des Architekten (`werkzeugschritt.integrieren`) gibt `vorab(db)` und `danach(db, ergebnis)` mit,
    die CLI nie. `vorab` prüft unter der Sperre dieser Transaktion vor dem Vorspulen, `danach` schreibt den Nachweis des Schritts in derselben Transaktion;
    scheitert er, geht der Hauptzweig zurück wie beim eigenen Nachweis."""
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(story=story)
    with kern.lesen() as db:
        eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
    if eintrag is None:
        raise kern.Verweigert("eintrag_unbekannt", id=story)
    if eintrag["ebene"] != "story" or eintrag["status"] != "abgenommen":
        raise kern.Verweigert("nur_abgenommene_story", status=eintrag["status"])
    baeume = prueflauf.koepfe(story)
    if ungueltig(baeume):
        raise kern.Verweigert("arbeitsbaum_ungueltig", baeume=ungueltig(baeume))
    befunde = objekte_vorab(b["produkt"] for b in baeume if b["commit"])  # S-672: fsck vor der Transaktion
    with kern.transaktion() as db:  # Serialisiert gegen `abnehmen`.
        if vorab is not None:
            vorab(db)
        ziele = berichtet(db, eintrag) or {b["produkt"]: b["commit"] for b in baeume if b["commit"]}
        if not ziele:
            raise kern.Verweigert("kein_arbeitsbaum")
        schon = sorted(p for p, c in ziele.items() if hauptzweig(p) and _git(_repo(p), "merge-base", "--is-ancestor", c, f"refs/heads/{hauptzweig(p)}").returncode == 0)
        offen = {p: c for p, c in ziele.items() if p not in schon}
        erledigt = vorspulen(story, offen, befunde, db=db) if offen else []
        try:
            kern.nachweis("integration.vorspulen", {"story": story, "produkte": erledigt, "schon_drin": schon}, akteur=akteur, db=db)
            if danach is not None:
                danach(db, {"story": story, "vorgespult": erledigt, "schon_drin": schon})
        except BaseException:
            zuruecksetzen(erledigt)
            raise
    return {"story": story, "vorgespult": erledigt, "schon_drin": schon}


# --- Übernahmepaket (Eintrag 042, Vorschlag 6) ----------------------------

ZIEL = re.compile(r"Z-[0-9]{1,9}")


def _einzeilig(text, laenge=300):
    """Texte von Agenten in die Vorlage für Gruender: eine Zeile, ohne Secrets, gekürzt (Prüfung zu 042, Befund 9)."""
    import sicherung
    return " ".join(sicherung.bereinigen(str(text or "")).split())[:laenge]


def _nachfahren(db, ziel):
    return kern.zeilen(db.execute(
        """WITH RECURSIVE baum(id) AS (SELECT id FROM eintraege WHERE parent = ? UNION SELECT e.id FROM eintraege e JOIN baum b ON e.parent = b.id)
           SELECT e.id, e.ebene, e.parent, e.status, e.team, e.was FROM eintraege e JOIN baum b ON e.id = b.id ORDER BY e.ebene, e.id""", (ziel,)))


def _hinzugefuegt(patch):
    """Die hinzugefügten Zeilen eines Patches, ohne die Kopfzeilen `+++`."""
    return "\n".join(z for z in patch.splitlines() if z.startswith("+") and not z.startswith("+++ "))


def _treffer_im_bundle(verlauf, diff):
    """Eintrag 046 (Prüfung zu z8-13): Arten von Pfaden dieses Rechners und Secrets in dem, was das Bundle nach GitHub trägt, nie die Werte.
    `verlauf` ist `git log -p` mit Nachrichten zwischen NUL: Gescannt werden jede Nachricht und die hinzugefügten Zeilen jedes Commits, auch was ein späterer
    Commit wieder entfernt, dazu die des Gesamtdiffs (Merges). Entfernte Zeilen stehen schon auf origin und zählen nicht."""
    import sicherung
    teile = verlauf.split("\0")
    text = "\n".join([*teile[1::2], *(_hinzugefuegt(p) for p in teile[2::2]), _hinzugefuegt(diff)])
    return sicherung.scan(text.encode("utf-8"))


def _produkt_stand(produkt, ordner):
    """Was der Hauptzweig hat und `origin/<hauptzweig>` nicht. Holt nichts aus dem Netz; der Stand von origin ist der des letzten Fetch.
    Schreibt `<produkt>.bundle` (alle Commits samt Merges, Prüfung zu 042, Befund 5, maßgeblich) und `<produkt>.diff` (Gesamtdiff nur zum Lesen,
    Pfade und Secrets ersetzt, Eintrag 046 zu z8-13: Sonst bricht ein Pfad im Code des Produkts `./firma sichern`). Was das Bundle roh trägt, nennt `treffer`
    nach Art, damit Gruender es vor dem Push sieht; `ersetzt` sagt, ob der Gesamtdiff vom Stand im Produkt abweicht."""
    import sicherung
    zweig = hauptzweig(produkt)
    if not zweig:
        return {"produkt": produkt, "grund": "kein_hauptzweig"}
    if (register(produkt) or {}).get("ort") == "firma":  # Eintrag 049: bleibt in der Firma, ohne Bundle und ohne Diff
        return {"produkt": produkt, "zweig": zweig, "grund": "nur_in_der_firma"}
    basis = f"refs/remotes/origin/{zweig}"
    if _git(_repo(produkt), "rev-parse", "--verify", "-q", f"{basis}^{{commit}}").returncode != 0:
        return {"produkt": produkt, "zweig": zweig, "grund": "origin_fehlt"}
    log = _git(_repo(produkt), "log", "--reverse", "--format=%H %s", f"{basis}..refs/heads/{zweig}")
    stat = _git(_repo(produkt), "diff", "--stat", f"{basis}...refs/heads/{zweig}")
    # Härtung zu 054: doppelt. `--submodule=short` (Prüfung zu 054, Befund 3): Mit `diff.submodule=diff` stiege der Diff sonst in ein befülltes Untermodul ab
    # und startete dort ein git mit dessen Konfiguration, das `--no-ext-diff` nicht erbt (nachgestellt mit git 2.53: `diff.external` des Untermoduls lief).
    diff = _git(_repo(produkt), "diff", "--binary", "--no-ext-diff", "--no-textconv", "--submodule=short", f"{basis}...refs/heads/{zweig}")
    verlauf = _git(_repo(produkt), "log", "-p", "--no-color", "--no-ext-diff", "--no-textconv", "--submodule=short", "--format=%x00%B%x00",
                   f"{basis}..refs/heads/{zweig}")
    if log.returncode != 0 or stat.returncode != 0 or diff.returncode != 0 or verlauf.returncode != 0:
        return {"produkt": produkt, "zweig": zweig, "grund": "git_fehler"}
    commits = [z.split(" ", 1) + [""] * (2 - len(z.split(" ", 1))) for z in log.stdout.splitlines() if z]
    if commits and _git(_repo(produkt), "bundle", "create", "--quiet", str(ordner / f"{produkt}.bundle"), f"refs/heads/{zweig}", f"^{basis}").returncode != 0:
        return {"produkt": produkt, "zweig": zweig, "grund": "git_fehler"}
    bereinigt = sicherung.bereinigen(diff.stdout)
    (ordner / f"{produkt}.diff").write_text(bereinigt, encoding="utf-8")
    kopf = _git(_repo(produkt), "log", "-1", "--format=%H %cI", basis).stdout.split()
    return {"produkt": produkt, "zweig": zweig, "grund": "", "basis": kopf[0] if kopf else "", "basis_datum": kopf[1] if len(kopf) > 1 else "",
            "commits": [[c, _einzeilig(s, 120)] for c, s in commits], "stat": stat.stdout,
            "treffer": _treffer_im_bundle(verlauf.stdout, diff.stdout), "ersetzt": bereinigt != diff.stdout}


def _entwurf(ziel, eintrag, stories, staende, fachreviews, version, verwerfungen=None):
    """Entwurf für `ops/decisions/` im Produkt, mit offener Entscheidung. Den Vorschlag, das Risiko und die Entscheidung schreibt Gruender."""
    zeilen = [f"# JJJJ-MM-TT-NNN · Merge: {_einzeilig(eintrag['was'], 80)}",
              f"Auftrag: Ziel {ziel} in Gruenders Firma: {_einzeilig(eintrag['was'], 600)} Wozu: {_einzeilig(eintrag['wozu'], 600)}",
              "Mandatsstufe: 2 (Merge nach main).",
              f"Herkunft: erarbeitet von Gruenders Firma aus Agenten (Organisation {version}), Ziel {ziel}, Stories {', '.join(s['id'] for s in stories) or 'keine'}.",
              "Inhalt:"]
    for stand in staende:
        if stand["grund"]:
            zeilen.append(f"- {stand['produkt']}: kein Patch ({stand['grund']}).")
            continue
        zeilen.append(f"- {stand['produkt']}, {len(stand['commits'])} Commits auf `{stand['zweig']}` gegenüber `origin/{stand['zweig']}` (Stand {stand['basis'][:7]} vom {stand['basis_datum']}). "
                      "Darunter können Commits anderer Ziele sein, die noch nicht auf GitHub sind:")
        zeilen += [f"  - `{c[0][:7]}` {c[1]}" for c in stand["commits"]]
    zeilen.append("Prüfung:")
    alle = [s for s in stories if s["ebene"] == "story"]
    offen = [s for s in alle if s["status"] not in planung.ENDE]
    verworfen = [s for s in alle if s["status"] == "verworfen"]
    zeilen.append(f"- Stories abgenommen: {sum(1 for s in alle if s['status'] == 'abgenommen')} von {len(alle)}"
                  + (f"; offen: {', '.join(s['id'] + ' (' + s['status'] + ')' for s in offen)}." if offen else "."))
    if verworfen:  # Eintrag 048: nur Kennungen, der Grund steht in der Firma
        zeilen.append(f"- verworfen: {', '.join(s['id'] + ' (' + (verwerfungen or {}).get(s['id'], '?') + ')' for s in verworfen)}.")
    for review in fachreviews:
        zeilen.append(f"- Fachreview {review['id']} ({review['review']}, {review['story']}, Runde {review['runde']}, `{review['commit_hash'][:7]}`): {review['ergebnis']}"
                      + (f"; Befunde: «{_einzeilig(review['befunde'])}»" if review["befunde"] else ""))
    zeilen += ["- Security-Review des Produkts nach dessen Regel `trust-chain.md`: offen.", "- CI des PR: offen.",
               "Vorschlag des Agenten: offen.", "Risiko: offen.", "Rollback: Revert des Merge-Commits.",
               "Entscheidung: ☐ freigegeben ☐ abgelehnt · Entscheider: Gruender · Zeitpunkt: offen",
               f"Nachweis: Übernahmepaket `laufzeit/uebernahme/{ziel}/`, Nachweiskette der Firma."]
    return "\n".join(zeilen) + "\n"


@kern.antwortet
@meldet
def uebernahme_mensch(mensch, ziel, *, vorab=None, danach=None):
    """`firma produkt uebernahme <ziel>`: Vorlage für den Weg nach GitHub, nach `laufzeit/uebernahme/<ziel>/`. Je Produkt Commits und Patch gegenüber
    `origin/<hauptzweig>`, Stories, Prüfläufe, Fachreviews und ein Entwurf für `ops/decisions/`. Liest nur, außer im eigenen Ordner; PR und Merge macht Gruender.
    Pfade im Paket sind relativ zur Firma, der Befehl zum Holen nimmt `$PWD` (Eintrag 046 zu z8-13): Das Paket liegt in der Sicherung und muss ihren Scan bestehen.
    S-723 (Nachbesserung, Befund 3): Nur der Werkzeugschritt des Architekten (`werkzeugschritt.uebernahme`) gibt `vorab(db)` und `danach(db, ergebnis)` mit,
    die CLI nie. Dann läuft das Schreiben des Ordners unter der Sperre einer Transaktion: `vorab` prüft vor dem ersten Schreiben, beide Nachweise stehen in
    derselben Transaktion, und scheitert einer, fällt der Ordner weg. Ohne die beiden bleibt der Weg, wie er war."""
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(ziel=ziel)
    if not ZIEL.fullmatch(ziel):
        raise kern.Verweigert("ziel_ungueltig")
    with kern.lesen() as db:
        eintrag = db.execute("SELECT * FROM eintraege WHERE id = ? AND ebene = 'ziel'", (ziel,)).fetchone()
        if eintrag is None:
            raise kern.Verweigert("ziel_unbekannt", id=ziel)
        eintrag = dict(eintrag)
        stories = _nachfahren(db, ziel)
        kennungen = [s["id"] for s in stories if s["ebene"] == "story"]
        marken = ",".join("?" * len(kennungen)) or "''"
        produkte = sorted({z["produkt"] for z in db.execute(f"SELECT DISTINCT produkt FROM berichtsstaende WHERE story IN ({marken})", kennungen)}
                          | {z["produkt"] for z in db.execute(f"SELECT DISTINCT produkt FROM prueflaeufe WHERE story IN ({marken}) AND produkt != ''", kennungen)})
        fachreviews = kern.zeilen(db.execute(f"SELECT * FROM fachreviews WHERE story IN ({marken}) ORDER BY rowid", kennungen))
        # Eintrag 048: Kennung VW-n je verworfener Story. integration importiert backlog nicht (backlog importiert integration), also hier die kleine Abfrage.
        verwerfungen = {k: z["id"] for z in db.execute("SELECT id, betroffen FROM verwerfungen ORDER BY rowid") for k in json.loads(z["betroffen"])}
        prueflaeufe = kern.zeilen(db.execute(
            f"""SELECT p.story, p.runde, p.kriterium, p.pruefung, p.produkt, p.commit_hash, p.ergebnis, p.grund FROM prueflaeufe p
                JOIN (SELECT story, kriterium, produkt, MAX(rowid) AS r FROM prueflaeufe WHERE story IN ({marken}) GROUP BY story, kriterium, produkt) n ON p.rowid = n.r
                ORDER BY p.story, p.kriterium""", kennungen))
    version = str(kern.modell().get("organisation", {}).get("version", ""))
    relativ = f"laufzeit/uebernahme/{ziel}"
    ordner = kern.home() / relativ  # nur die Ablage; in den Text des Pakets kommt `relativ`
    # S-723 (Befund 3): im Werkzeugschritt unter der Sperre einer Transaktion, sonst ohne (der Weg des Menschen wie bisher)
    im_schritt = vorab is not None or danach is not None
    with (kern.transaktion() if im_schritt else contextlib.nullcontext()) as db:
        if vorab is not None:
            vorab(db)
        try:
            kurz, treffer, stories_offen = _uebernahme_schreiben(akteur, ziel, ordner, relativ, eintrag, stories, produkte, fachreviews, verwerfungen,
                                                                 prueflaeufe, version)
            kern.nachweis("integration.uebernahme", {"ziel": ziel, "produkte": kurz, "treffer": treffer}, akteur=akteur, db=db)
            ergebnis = {"ziel": ziel, "ordner": relativ, "produkte": kurz, "treffer": treffer, **stories_offen}
            if danach is not None:
                danach(db, ergebnis)
        except BaseException:
            if im_schritt:  # kein Paket ohne die Nachweise des Werkzeugschritts
                shutil.rmtree(ordner, ignore_errors=True)
            raise
    return ergebnis


def _uebernahme_schreiben(akteur, ziel, ordner, relativ, eintrag, stories, produkte, fachreviews, verwerfungen, prueflaeufe, version):
    """Schreibt das Paket von `uebernahme_mensch` nach `ordner` (vorher geleert). Liefert (Produkte kurz, Treffer je Produkt, {offen, verworfen})."""
    shutil.rmtree(ordner, ignore_errors=True)
    ordner.mkdir(parents=True)
    staende = [_produkt_stand(p, ordner) for p in produkte]
    entwurf = _entwurf(ziel, eintrag, stories, staende, fachreviews, version, verwerfungen)
    (ordner / "entwurf-ops-decisions.md").write_text(entwurf, encoding="utf-8")
    hinweise = [f"git -C produkte/{s['produkt']} fetch origin, dann ./firma produkt uebernahme {ziel} --mensch gruender erneut" for s in staende if not s["grund"]]
    holen = [f"{s['produkt']}: `git -C <Klon von {s['produkt']}> fetch \"$PWD/{relativ}/{s['produkt']}.bundle\" {s['zweig']}:firma-{ziel.lower()}`"
             for s in staende if not s["grund"] and s["commits"]]
    uebersicht = [f"# Übernahmepaket {ziel}", "", f"Erzeugt {kern.jetzt_iso()} von {akteur}. Der Stand von origin ist der des letzten Fetch; aktualisieren: "
                  + ("; ".join(hinweise) or "–") + ".", "", "## Produkte", ""]
    for s in staende:
        if s["grund"] == "nur_in_der_firma":
            uebersicht.append(f"- {s['produkt']}: kein Paket, das Produkt bleibt in der Firma, kein Weg nach GitHub (Eintrag 049)")
            continue
        uebersicht.append(f"- {s['produkt']}: " + (f"kein Paket ({s['grund']})" if s["grund"] else
                          f"{len(s['commits'])} Commits, Bundle `{s['produkt']}.bundle` (mit Merges), Gesamtdiff `{s['produkt']}.diff` "
                          f"(zum Lesen, {'Pfade dieses Rechners oder Secrets ersetzt' if s['ersetzt'] else 'nichts ersetzt'}; maßgeblich ist das Bundle), "
                          f"Basis `origin/{s['zweig']}` {s['basis'][:7]} vom {s['basis_datum']}. Darunter können Commits anderer Ziele sein"))
        if not s["grund"] and s["treffer"]:  # Eintrag 046 (Prüfung zu z8-13): nur die Arten, nie die Werte; der Scan der Sicherung sieht das Bundle nicht.
            uebersicht.append(f"  - Achtung: Das Bundle trägt roh {', '.join(s['treffer'])} (in Commit-Nachrichten oder hinzugefügten Zeilen). Gruender prüft vor dem Push, "
                              f"etwa mit `git -C <Klon von {s['produkt']}> log -p origin/{s['zweig']}..firma-{ziel.lower()}`, und lässt es im Produkt beheben; "
                              "sonst geht es so nach GitHub.")
        if not s["grund"] and s["stat"]:
            uebersicht += ["", "```", s["stat"].rstrip("\n"), "```", ""]
    uebersicht += ["", "## Holen", ""]
    if holen:
        uebersicht += ["Im Firmenordner ausführen, `$PWD` setzt die Shell ein. `<Klon von …>` ist dein Klon des Produkts, absolut oder relativ zum Firmenordner. "
                       "Er braucht den Stand von origin, also dort vorher `git -C <Klon von …> fetch origin`.", ""]
    uebersicht += [f"- {h}" for h in holen or ["nichts zu holen"]]
    uebersicht += ["", "## Stories", ""] + [f"- {s['id']} ({s['ebene']}, {s['status']}): {_einzeilig(s['was'], 160)}" for s in stories]
    uebersicht += ["", "## Letzte Prüfläufe", ""] + [f"- {p['story']} {p['kriterium']} ({p['pruefung']}, {p['produkt']}, `{p['commit_hash'][:7]}`): {p['ergebnis']}"
                                                     + (f", {p['grund']}" if p["grund"] else "") for p in prueflaeufe]
    uebersicht += ["", "## Entwurf für ops/decisions/", "", "Liegt in `entwurf-ops-decisions.md`."]
    (ordner / "README.md").write_text("\n".join(uebersicht) + "\n", encoding="utf-8")
    daten = {"ziel": ziel, "produkte": staende, "stories": stories, "prueflaeufe": prueflaeufe,
             "fachreviews": fachreviews}
    kern.json_schreiben(ordner / "daten.json", daten)
    kurz = [{"produkt": s["produkt"], "grund": s["grund"], "commits": len(s.get("commits", []))} for s in staende]
    treffer = {s["produkt"]: s["treffer"] for s in staende if s.get("treffer")}  # Eintrag 046: Arten roh im Bundle je Produkt, nur Produkte mit Treffer.
    return kurz, treffer, {"offen": [s["id"] for s in stories if s["ebene"] == "story" and s["status"] not in planung.ENDE],
                           "verworfen": [s["id"] for s in stories if s["ebene"] == "story" and s["status"] == "verworfen"]}


# --- Produkte der Firma (Eintrag 049) -------------------------------------
# Richtung Gruender (2026-11-09): „Die konkreten Inhalte bzw. die Webseite selbst inkl. Designs gehören in den Firmenordner.“ Ein solches Produkt liegt nur auf diesem
# Rechner und im Archiv von `./firma sichern`; was zwischen zwei Sicherungen entsteht, geht bei einem Verlust des Rechners verloren (OFFEN.md, e049).

def _register_pfad(produkt):
    return kern.overlay_produkte_ordner() / f"{produkt}.json"


def register(produkt):
    """Der Registereintrag eines Produkts der Firma, sonst None."""
    pfad = _register_pfad(produkt) if isinstance(produkt, str) and prueflauf.NAME.fullmatch(produkt) else None
    return json.loads(pfad.read_text(encoding="utf-8")) if pfad is not None and pfad.is_file() else None


def mit_commit(produkt):
    """Hat das Produkt einen ausgecheckten Hauptzweig mit Commit? Für den Hinweis in `./firma pruefen`."""
    zweig = hauptzweig(produkt)
    return bool(zweig) and _git(_repo(produkt), "rev-parse", "--verify", "-q", f"refs/heads/{zweig}^{{commit}}").returncode == 0


def bekannte_produkte(m):
    """Prüfung zu 049: Produkte mit einer Zeile im Modell (Pflichtprüfungen oder Fachreviews, auch aus dem Register gemischt) oder im Register der Firma.
    Ein Ordner unter `produkte/` außerhalb dieser Menge hat keine Regel und keinen Menschen, der ihn angelegt hat; `./firma pruefen` meldet ihn."""
    platforms = m.get("platforms") or {}
    namen = ({e.get("produkt") for e in platforms.get("produkt_pruefungen") or [] if isinstance(e, dict)}
             | {e.get("produkt") for e in platforms.get("fachreviews") or [] if isinstance(e, dict)} | set(m.get("produkte_firma") or {}))
    return {n for n in namen if isinstance(n, str) and n}


def _im_modell(m):
    """Produkte mit einer Zeile im Modell des Repos (Pflichtprüfungen oder Fachreviews), ohne die aus dem Register gemischten."""
    platforms = m.get("platforms") or {}
    return ({e.get("produkt") for e in platforms.get("produkt_pruefungen") or [] if isinstance(e, dict) and e.get("ort") != "laufzeit"}
            | {e.get("produkt") for e in platforms.get("fachreviews") or [] if isinstance(e, dict) and e.get("ort") != "laufzeit"})


def produkte_aus_geruest(m):
    """Eintrag 052: Produkte, deren Zeile in `produkt_pruefungen` des Repos `herkunft: geruest` trägt. Ihr Repo ist eine Kopie des laufenden Gerüsts."""
    return {e.get("produkt") for e in (m.get("platforms") or {}).get("produkt_pruefungen") or []
            if isinstance(e, dict) and e.get("herkunft") == "geruest" and e.get("ort") != "laufzeit" and isinstance(e.get("produkt"), str)}


def _kopie_des_geruests(repo, konfig):
    """Eintrag 052: `produkte/<p>` als Kopie des Commits, auf dem `geruest/` steht (nach `./firma update` ein losgelöster HEAD), samt Tags, ohne Remote.
    Kein `git clone`: Der schriebe den Pfad des Gerüsts in origin und ins Reflog. FETCH_HEAD trägt ihn auch und wird gelöscht. Liefert den Commit."""
    quelle = _git(kern.geruest(), "rev-parse", "--verify", "-q", "HEAD^{commit}")
    if quelle.returncode != 0 or not quelle.stdout.strip():
        raise kern.Verweigert("geruest_ohne_commit")
    commit = quelle.stdout.strip()
    # Ohne Reflog beim Holen: Sonst stünde der Pfad des Gerüsts samt Befehl in `.git/logs/`. Die Identität vorher, damit `reset` mit ihr ins Reflog schreibt.
    for schritt in (("init", "--quiet"), ("symbolic-ref", "HEAD", "refs/heads/main"),
                    ("config", "--local", "user.name", konfig["git_name"]), ("config", "--local", "user.email", konfig["git_email"]),
                    ("-c", "core.logAllRefUpdates=false", "fetch", "--quiet", "--update-head-ok", "--no-write-fetch-head", "--", str(kern.geruest()),
                     f"{commit}:refs/heads/main", "refs/tags/*:refs/tags/*"),
                    ("reset", "--quiet", "--hard", "refs/heads/main")):
        if _git(repo, *schritt).returncode != 0:
            raise kern.Verweigert("git_fehler", schritt=schritt[2] if schritt[0] == "-c" else schritt[0])
    (repo / ".git" / "FETCH_HEAD").unlink(missing_ok=True)
    if _git(repo, "remote").stdout.strip() or _git(repo, "rev-parse", "refs/heads/main").stdout.strip() != commit:
        raise kern.Verweigert("git_fehler", schritt="pruefen")
    return commit


@kern.antwortet
@meldet
def produkt_anlegen_mensch(mensch, produkt, aus_geruest=False, *, vorab=None, danach=None):
    """`./firma produkt anlegen <name>`: `produkte/<name>` als lokales Git ohne Remote, HEAD auf main, Identität der Firma lokal (`erzeugen.py --pruefen`
    verlangt sie je Repo), ein erster Commit. Ohne `refs/heads/main` schlügen Vorspulen, Ruff aus dem Hauptzweig, der Diff des Fachreviews und die Sicherung fehl.
    Dazu das Register mit leeren Regeln. Bei einem Fehler wird nur entfernt, was eben angelegt wurde.
    S-724 (Nachbesserung, Befund 2): Anlage und Nachweis stehen in einer Transaktion. Nur der Werkzeugschritt des Architekten
    (`werkzeugschritt.produkt_anlegen`) gibt `vorab(db)` und `danach(db, ergebnis)` mit, die CLI nie: `vorab` prüft unter der Sperre vor der Anlage, `danach`
    schreibt den Nachweis des Schritts in derselben Transaktion; scheitert er, fällt die Anlage samt `integration.produkt_anlegen` weg."""
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(produkt=produkt)
    if not prueflauf.NAME.fullmatch(produkt):
        raise kern.Verweigert("produkt_ungueltig")
    repo = _repo(produkt)
    if repo.exists() or _register_pfad(produkt).exists():
        raise kern.Verweigert("produkt_vorhanden")
    m = kern.modell()
    kopie = produkt in produkte_aus_geruest(m)
    if aus_geruest and not kopie:
        raise kern.Verweigert("produkt_nicht_aus_geruest", erlaubt=sorted(produkte_aus_geruest(m)))
    if kopie and not aus_geruest:
        raise kern.Verweigert("produkt_im_modell", ersatz=f"./firma produkt anlegen {produkt} --aus-geruest --mensch <mensch>")
    if produkt in _im_modell(m) and not kopie:
        raise kern.Verweigert("produkt_im_modell", ersatz="Ein Produkt mit Zeile in model/platforms.yaml kommt über das Gerüst, nicht über die Firma.")
    konfig = kern.konfiguration()
    if not konfig.get("git_name") or not konfig.get("git_email"):
        raise kern.Verweigert("keine_git_identitaet")
    angelegt = []
    try:
        with kern.transaktion() as db:  # S-724 (Befund 2): Anlage, Nachweis und der Nachweis eines Werkzeugschritts gemeinsam oder gar nicht
            if vorab is not None:
                vorab(db)
            repo.mkdir(parents=True)
            angelegt.append(repo)
            if kopie:  # Eintrag 052: kein Register, die Pflichtprüfungen stehen im Modell; das Übernahmepaket meldet `origin_fehlt`
                commit = _kopie_des_geruests(repo, konfig)
                kern.nachweis("integration.produkt_anlegen", {"produkt": produkt, "commit": commit, "herkunft": "geruest"}, akteur=akteur, db=db)
                ergebnis = {"produkt": produkt, "zweig": "main", "commit": commit, "ordner": f"produkte/{produkt}", "herkunft": "geruest"}
            else:
                (repo / "README.md").write_text(f"# {produkt}\n\nProdukt der Firma, angelegt mit `./firma produkt anlegen` (Eintrag 049). Es bleibt in der Firma, "
                                                "ohne Remote.\n", encoding="utf-8")
                for schritt in (("init", "--quiet"), ("symbolic-ref", "HEAD", "refs/heads/main"), ("config", "--local", "user.name", konfig["git_name"]),
                                ("config", "--local", "user.email", konfig["git_email"]), ("add", "README.md"),
                                ("-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Produkt angelegt (Eintrag 049)")):
                    if _git(repo, *schritt).returncode != 0:
                        raise kern.Verweigert("git_fehler", schritt=schritt[0] if schritt[0] != "-c" else "commit")
                commit = _git(repo, "rev-parse", "refs/heads/main").stdout.strip()
                kern.json_schreiben(_register_pfad(produkt), {"produkt": produkt, "ort": "firma", "von": akteur, "erstellt": kern.jetzt_iso(), "pruefungen": [],
                                                              "fachreviews": []})
                angelegt.append(_register_pfad(produkt))
                kern.nachweis("integration.produkt_anlegen", {"produkt": produkt, "commit": commit}, akteur=akteur, db=db)
                ergebnis = {"produkt": produkt, "zweig": "main", "commit": commit, "ordner": f"produkte/{produkt}"}
            if danach is not None:
                danach(db, ergebnis)
    except BaseException:
        for pfad in reversed(angelegt):
            shutil.rmtree(pfad, ignore_errors=True) if pfad.is_dir() else pfad.unlink(missing_ok=True)
        raise
    return ergebnis


def _regel_lesen(text, andere, im_modell):
    """`id|faehigkeit|pfad,pfad` oder ein Dict mit diesen Feldern. Pfade relativ, ohne `..` (wie LR24)."""
    if isinstance(text, dict):
        teile = [text.get("id"), text.get("faehigkeit"), ",".join(text.get("pfade") or []) if isinstance(text.get("pfade"), list) else None]
    else:
        teile = str(text or "").split("|")
    if len(teile) != 3 or not all(isinstance(t, str) and t.strip() for t in teile):
        raise kern.Verweigert("regel_ungueltig", erwartet="id|faehigkeit|pfad,pfad")
    kennung, faehigkeit, pfade = teile[0].strip(), teile[1].strip(), [p.strip() for p in teile[2].split(",")]
    if not prueflauf.NAME.fullmatch(kennung):
        raise kern.Verweigert("regel_ungueltig", erwartet="id|faehigkeit|pfad,pfad")
    if kennung in im_modell:
        raise kern.Verweigert("regel_im_modell", id=kennung)
    if kennung in andere:
        raise kern.Verweigert("regel_doppelt", id=kennung)
    if not prueflauf.NAME.fullmatch(faehigkeit):
        raise kern.Verweigert("faehigkeit_ungueltig", faehigkeit=faehigkeit)
    if any(not p or p.startswith(("/", "\\")) or ":" in p or ".." in p.replace("\\", "/").split("/") for p in pfade):
        raise kern.Verweigert("pfade_ungueltig", erwartet="relativ im Produkt, ohne ..")
    return {"id": kennung, "faehigkeit": faehigkeit, "pfade": pfade, "quelle": "Register der Firma, ./firma produkt regeln (Eintrag 049)"}


def regel_in_gebrauch(db, regeln):
    """Prüfung zu 049: {regel: [Eintrag]} der offenen Einträge, deren aktuelles Kriterium mit Prüfart `fachreview` eine dieser Regeln nennt und die ihre
    Kriterien nicht mehr frei ändern können (nicht im Entwurf, nicht am Ende). Fehlte die Regel, wartete eine solche Story für immer (`fachreview_fehlt`,
    `review_unbekannt`), und der T-PO könnte das Kriterium nicht mehr ersetzen (`kriterien_gesperrt`, `nur_neues_kriterium`)."""
    if not regeln:
        return {}
    zeilen = db.execute(
        f"""SELECT k.pruefung, k.eintrag FROM kriterien k
            JOIN (SELECT eintrag, schluessel, MAX(version) AS v FROM kriterien GROUP BY eintrag, schluessel) n
              ON k.eintrag = n.eintrag AND k.schluessel = n.schluessel AND k.version = n.v
            JOIN eintraege e ON e.id = k.eintrag
            WHERE k.pruefart = 'fachreview' AND e.status != 'entwurf' AND e.status NOT IN ({', '.join('?' for _ in planung.ENDE)})
              AND k.pruefung IN ({', '.join('?' for _ in regeln)}) ORDER BY k.eintrag""", (*planung.ENDE, *sorted(regeln))).fetchall()
    ergebnis = {}
    for z in zeilen:
        liste = ergebnis.setdefault(z["pruefung"], [])
        if z["eintrag"] not in liste:
            liste.append(z["eintrag"])
    return ergebnis


def _security_pfade(regeln):
    """{id: Pfade} der Regeln eines Registers mit der Fähigkeit security_review."""
    return {r.get("id"): list(r.get("pfade") or []) for r in regeln if isinstance(r, dict) and r.get("faehigkeit") == "security_review"}


@kern.antwortet
def produkt_regeln_mensch(mensch, produkt, pruefungen=None, fachreviews=None, *, vorab=None, danach=None):
    """`./firma produkt regeln <name> [--pruefung ID]… [--fachreview "id|faehigkeit|pfad,pfad"]…`: ersetzt die angegebenen Listen im Register eines Produkts
    der Firma; None heißt unverändert, eine leere Liste leert (Prüfung zu 049, CLI `--keine-pruefung`, `--kein-fachreview`). Prüfungen nur mit Kennungen aus
    `platforms.pruefungen` (Befehle definiert die Firma nicht), Fachreviews nur mit einer id, die weder im Modell noch in einem anderen Register steht (sonst
    schaltete sie die Regel des Repos ab). Eine Regel, die ein gesperrtes Kriterium eines offenen Eintrags nennt, bleibt (`regel_in_gebrauch`). Der Nachweis
    nennt die Kennungen vorher und nachher, keinen Freitext. Scheitert er, steht das alte Register wieder da.
    S-724 (Nachbesserung, Befund 2): Register und Nachweis stehen in einer Transaktion; `vorab(db)` und `danach(db, ergebnis)` gibt nur der Werkzeugschritt des
    Architekten (`werkzeugschritt.produkt_regeln`) mit, wie bei `produkt_anlegen_mensch`."""
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(produkt=produkt)
    eintrag = register(produkt)
    if eintrag is None:
        raise kern.Verweigert("produkt_unbekannt", ersatz="./firma produkt anlegen <name>")
    if pruefungen is None and fachreviews is None:
        raise kern.Verweigert("nichts_zu_aendern", ersatz="--pruefung, --fachreview, --keine-pruefung oder --kein-fachreview")
    m = kern.modell()
    bekannt = prueflauf.pruefungen(m)
    neue_pruefungen = list(dict.fromkeys(eintrag.get("pruefungen") or [] if pruefungen is None else pruefungen))
    unbekannt = [p for p in neue_pruefungen if p not in bekannt]
    if unbekannt:
        raise kern.Verweigert("pruefung_unbekannt", pruefungen=unbekannt, erlaubt=sorted(bekannt))
    im_modell = {e.get("id") for e in (m.get("platforms") or {}).get("fachreviews") or [] if isinstance(e, dict) and e.get("ort") != "laufzeit"}
    andere = {r.get("id") for name, e in m.get("produkte_firma", {}).items() if name != produkt for r in e.get("fachreviews") or [] if isinstance(r, dict)}
    neue_regeln = []
    if fachreviews is None:
        neue_regeln = [r for r in eintrag.get("fachreviews") or [] if isinstance(r, dict)]
    for text in fachreviews or []:
        regel = _regel_lesen(text, andere | {r["id"] for r in neue_regeln}, im_modell)
        neue_regeln.append(regel)
    vorher = {"pruefungen": list(eintrag.get("pruefungen") or []), "fachreviews": [r.get("id") for r in eintrag.get("fachreviews") or [] if isinstance(r, dict)]}
    nachher = {"pruefungen": neue_pruefungen, "fachreviews": [r["id"] for r in neue_regeln]}
    security_vorher, security_nachher = _security_pfade(eintrag.get("fachreviews") or []), _security_pfade(neue_regeln)
    # S-1500 (Z-52, Vorlage v0.4, Bau 6): Fällt eine Regel mit security_review weg oder erfasst sie weniger Pfade, ist das Nur der Gründer. „Weniger“ heißt:
    # Ein bisheriges Muster fehlt wörtlich; ein Muster gegen ein anderes abzuwägen wäre geraten.
    if any(set(pfade) - set(security_nachher.get(regel, ())) for regel, pfade in security_vorher.items()):
        handlung_weg.nur_gruender_terminal(mensch, "produkt.security_verengen")
    security = {"security_pfade": {"vorher": security_vorher, "nachher": security_nachher}} if security_vorher or security_nachher else {}
    with kern.lesen() as db:
        gebraucht = regel_in_gebrauch(db, set(vorher["fachreviews"]) - set(nachher["fachreviews"]))
    if gebraucht:
        raise kern.Verweigert("regel_in_gebrauch", regeln=gebraucht,
                              ersatz="Erst nehmen T-PO und Gruender diese Einträge ab, oder Gruender verwirft sie (`./firma verwerfen`); danach die Regel entfernen.")
    pfad, alt = _register_pfad(produkt), _register_pfad(produkt).read_text(encoding="utf-8")
    ergebnis = {"produkt": produkt, "vorher": vorher, "nachher": nachher}
    try:
        with kern.transaktion() as db:  # S-724 (Befund 2): mit dem Nachweis eines Werkzeugschritts gemeinsam oder gar nicht
            if vorab is not None:
                vorab(db)
            kern.json_schreiben(pfad, {**eintrag, "pruefungen": neue_pruefungen, "fachreviews": neue_regeln, "geaendert": kern.jetzt_iso(), "geaendert_von": akteur})
            kern.nachweis("integration.produkt_regeln", {"produkt": produkt, "vorher": vorher, "nachher": nachher, **security}, akteur=akteur, db=db)
            if danach is not None:
                danach(db, ergebnis)
    except BaseException:  # Prüfung zu 049: ohne Nachweis kein neues Register (wie `produkt_anlegen_mensch` und `hr`)
        pfad.write_text(alt, encoding="utf-8")
        raise
    return ergebnis


# --- Abgleich mit dem laufenden Gerüst (Eintrag 054, Teil C) ------------------

def _geruest_kopf():
    antwort = _git(kern.geruest(), "rev-parse", "--verify", "-q", "HEAD^{commit}")
    commit = antwort.stdout.strip() if antwort.returncode == 0 else ""
    return commit if prueflauf.COMMIT.fullmatch(commit) else ""


def auf_geruest(produkt):
    """Für `./firma pruefen`: Steckt der HEAD von `geruest/` im Hauptzweig des Produkts? None, wenn es sich nicht sagen lässt (kein Repo, kein Hauptzweig)."""
    zweig, kopf = hauptzweig(produkt), _geruest_kopf()
    if not (_repo(produkt) / ".git").exists() or not zweig or not kopf:
        return None
    return _git(_repo(produkt), "merge-base", "--is-ancestor", kopf, f"refs/heads/{zweig}").returncode == 0


# RS-02b (Rest von RS-02, k1 und k2; Entscheidung des Architekten 09.12. auf Gruenders „bitte selbst klären“): Ist der Schalter `geruest_pflicht`
# (`backlog.GERUEST_SCHALTER`, Tabelle `k9_schalter`, nur der Gründer im eigenen Terminal) an, entsteht in einem Produkt aus dem Gerüst kein Commit
# (`werkstatt.commit_erstellen`) und kein Messlauf im normalen Weg (`messlauf.messlauf_anfordern`) auf einem Stand, der den HEAD von `geruest/` nicht enthält.
# Bezugspunkt ist `_geruest_kopf()` wie in `auf_geruest`, nicht `refs/geruest/kopf`. Ausgeliefert ist der Schalter aus; dann ruft die Prüfung kein git.
# Checked by: tests/test_rs02b_geruest_pflicht.py.
GERUEST_UNBESTIMMT_ERSATZ = "Gruender prüft geruest/"
GERUEST_ABGLEICH_ERSATZ = "Gruender holt den Stand: ./firma produkt abgleichen {produkt}"
GERUEST_EINARBEITEN_ERSATZ = "einarbeiten_anfordern mit quelle geruest, dann erneut"


def _enthaelt_kopf(repo, kopf, commit):
    """RS-02b: True, wenn `commit` den Commit `kopf` enthält (Rückgabe 0), False bei Rückgabe 1. Jede andere Rückgabe ist kein Nein, sondern
    `geruest_unbestimmt` (fail-closed)."""
    rueckgabe = _git(repo, "merge-base", "--is-ancestor", kopf, commit).returncode
    if rueckgabe == 0:
        return True
    if rueckgabe == 1:
        return False
    raise kern.Verweigert("geruest_unbestimmt", ersatz=GERUEST_UNBESTIMMT_ERSATZ)


def geruest_pflicht_pruefen(produkt, repo, commits, db=None, m=None):
    """RS-02b: verweigert mit `kern.Verweigert`, wenn der Schalter `geruest_pflicht` an ist, `produkt` aus dem Gerüst kommt und keiner der `commits` (die
    Eltern eines neuen Commits bzw. der gemessene Commit) den HEAD von `geruest/` enthält. `repo` ist der Arbeitsbaum oder `produkte/<produkt>`; beide sehen
    dieselben Objekte und Refs. `db`: eine offene Verbindung, über die der Schalter gelesen wird (sonst eine eigene Leseverbindung). Feste Reihenfolge:
    (a) Schalter aus oder Produkt nicht aus dem Gerüst: zurück ohne git. (b) Kein HEAD von `geruest/`: `geruest_unbestimmt`. (c) Das Objekt fehlt im Repo:
    `geruest_nicht_abgeglichen`. (d) Ein Commit enthält es: erlaubt. (e) `refs/geruest/kopf` fehlt oder enthält es nicht: `geruest_nicht_abgeglichen`.
    (f) Sonst `zweig_ohne_geruest`. Eine Rückgabe von `merge-base --is-ancestor` außer 0 und 1 ist `geruest_unbestimmt`."""
    import backlog  # spät: `backlog` importiert `integration`
    if not backlog.schalter_an(backlog.GERUEST_SCHALTER, db) or produkt not in produkte_aus_geruest(m if m is not None else kern.modell()):
        return
    kopf = _geruest_kopf()
    if not kopf:
        raise kern.Verweigert("geruest_unbestimmt", ersatz=GERUEST_UNBESTIMMT_ERSATZ)
    abgleich = GERUEST_ABGLEICH_ERSATZ.format(produkt=produkt)
    if _git(repo, "cat-file", "-e", f"{kopf}^{{commit}}").returncode != 0:
        raise kern.Verweigert("geruest_nicht_abgeglichen", geruest=kopf, ersatz=abgleich)
    for commit in commits:
        if _enthaelt_kopf(repo, kopf, commit):
            return
    ref = _ref_von(repo, GERUEST_REF)
    if not ref or not _enthaelt_kopf(repo, kopf, ref):
        raise kern.Verweigert("geruest_nicht_abgeglichen", geruest=kopf, ref=GERUEST_REF, ersatz=abgleich)
    raise kern.Verweigert("zweig_ohne_geruest", geruest=kopf, ersatz=GERUEST_EINARBEITEN_ERSATZ)


def _ref_von(repo, ref):
    antwort = _git(repo, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}")
    return antwort.stdout.strip() if antwort.returncode == 0 else ""


def _version_im_geruest(commit):
    antwort = _git(kern.geruest(), "cat-file", "blob", f"{commit}:model/organisation.yaml")
    treffer = ORG_VERSION.findall(antwort.stdout if antwort.returncode == 0 else "")
    return ".".join(treffer[0][:3]) if len(treffer) == 1 else "?"


def _schon_geholt(produkt, commit):
    """Gibt es den Nachweis `integration.geruest_geholt` für Produkt und Commit? Zusammen mit dem Ref auf demselben Commit heißt das `schon_geholt`."""
    return any(e["art"] == "integration.geruest_geholt" and e.get("ergebnis") == "DECIDED" and e["daten"].get("produkt") == produkt
               and e["daten"].get("commit") == commit for e in kern.nachweise_lesen())


def _empfaenger(produkt, m):
    """T-PO jedes Teams, das das Produkt in `produkte` nennt, der E-PO seiner Einheit, und der Stab."""
    an = []
    for team in m["teams"].values():
        if produkt in (team.get("produkte") or []):
            an += [team.get("po_agent"), m["units"].get(team.get("unit") or "", {}).get("tandem", {}).get("po_agent")]
    return [k for k in dict.fromkeys([*an, "stabs-agent"]) if k and k in m["agents"] and m["agents"][k].get("status") != "archiviert"]


# RS-02a (k3, Bau-Welle 2 aus T-101): Nach `produkt abgleichen` weckt der Hinweis den T-PO, der gerade eine Story im Produkt laufen hat; sonst bliebe der Ref
# liegen, bis er zufällig den Eingang liest, und `zustimmen` verweigerte `basis_nicht_im_produkt`. Aktiv heißt Status gezogen oder in Arbeit, dazu ein
# Arbeitsbaum `werkstatt/<story>/<produkt>`. E-PO, Stab und T-POs ohne solche Story bekommen weiter `info.system.notice`. Checked by:
# tests/test_rs02_geruest_weckt_t_po.py.
AKTIVE_STORY = ("gezogen", "in_arbeit")


def _t_po_mit_aktiver_story(db, produkt, m):
    """Menge der T-POs, deren Team eine Story im Status gezogen oder in Arbeit mit Arbeitsbaum `werkstatt/<story>/<produkt>` hat. Liest nur."""
    po = set()
    zeilen = db.execute(f"SELECT id, team FROM eintraege WHERE ebene = 'story' AND status IN ({', '.join('?' for _ in AKTIVE_STORY)})", AKTIVE_STORY)
    for z in zeilen.fetchall():
        team = m["teams"].get(z["team"] or "")
        if not team or not team.get("po_agent") or not prueflauf.STORY.fullmatch(z["id"] or ""):
            continue
        basis = kern.home() / "werkstatt" / z["id"]
        baum = basis / produkt
        if basis.is_symlink() or baum.is_symlink() or not baum.is_dir() or not os.path.lexists(baum / ".git"):
            continue
        po.add(team["po_agent"])
    return po


@kern.antwortet
@meldet
def geruest_holen_mensch(mensch, produkt):
    """`./firma produkt abgleichen <produkt>` (Eintrag 054, Teil C): holt den Commit, auf dem `geruest/` steht, nach `refs/geruest/kopf` im Produkt. Der
    Hauptzweig bewegt sich nicht (geprüft vor und nach dem Holen, `integration.hauptzweig`), die Arbeitsbäume bleiben unberührt. Wie `_kopie_des_geruests`:
    ohne Reflog, ohne Tags, ohne FETCH_HEAD und ohne Remote, dazu nur das Dateiprotokoll (`NUR_DATEI`), nicht mit Alternates. Unter derselben Sperre wie
    `abnehmen` (`kern.transaktion`). Danach eine Systemnachricht an T-PO, E-PO und Stab, für einen T-PO mit aktiver Story im Produkt weckend (RS-02a,
    `bus.meldung_code`), sonst `info.system.notice`; der Nachweis nennt beide Listen (`geweckt`, `zur_kenntnis`). Eine Story führt den Ref zusammen
    (seit 0.15.0, Baustein b: `einarbeiten_anfordern` mit quelle geruest). Eigene Nachweis-Art
    `integration.geruest_geholt`, nicht `integration.produkt_anlegen`: Den letzten solchen Eintrag nimmt `zustimmung._kette` als Start. `schon_geholt` nur, wenn
    der Ref auf dem Commit steht und der Nachweis dafür da ist; scheitert ein Schritt nach dem Holen, steht der Ref wieder wie vorher, außer die Konfiguration
    ist inzwischen unsicher (dann ruft auch das Zurücksetzen kein git, OFFEN.md e054-14 (1)). Auch unter STOP erlaubt,
    es startet nichts. Wer: Gruender oder das Sparring (F5)."""
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(produkt=produkt)
    if not prueflauf.NAME.fullmatch(produkt):
        raise kern.Verweigert("produkt_ungueltig")
    m = kern.modell()
    if produkt not in produkte_aus_geruest(m):
        raise kern.Verweigert("produkt_nicht_aus_geruest", erlaubt=sorted(produkte_aus_geruest(m)))
    repo = _repo(produkt)
    if not (repo / ".git").is_dir():
        raise kern.Verweigert("produkt_unbekannt", ersatz=f"./firma produkt anlegen {produkt} --aus-geruest --mensch {mensch}")
    commit = _geruest_kopf()
    if not commit:
        raise kern.Verweigert("geruest_ohne_commit")
    with kern.transaktion() as db:  # Serialisiert gegen `abnehmen` und `integrieren_mensch`: Sonst bewegte eine Abnahme den Hauptzweig während des Holens.
        zweig = hauptzweig(produkt)
        if not zweig:
            raise kern.Verweigert("kein_hauptzweig", produkt=produkt)
        vorher = _ref_von(repo, f"refs/heads/{zweig}")
        if _git(repo, "merge-base", "--is-ancestor", commit, f"refs/heads/{zweig}").returncode == 0:
            raise kern.Verweigert("schon_abgeglichen", commit=commit)
        alt = _ref_von(repo, GERUEST_REF)
        if alt == commit and _schon_geholt(produkt, commit):
            raise kern.Verweigert("schon_geholt", commit=commit, ref=GERUEST_REF)
        if (repo / ".git" / "objects" / "info" / "alternates").exists():  # Doppelt zu `prueflauf.git_konfiguration_pruefen`, das Alternates überall verweigert
            raise kern.Verweigert("git_fehler", schritt="alternates")
        try:
            if _git(repo, *NUR_DATEI, "-c", "core.logAllRefUpdates=false", "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules", "--",
                    str(kern.geruest()), f"+{commit}:{GERUEST_REF}").returncode != 0:
                raise kern.Verweigert("git_fehler", schritt="fetch")
            (repo / ".git" / "FETCH_HEAD").unlink(missing_ok=True)
            if _git(repo, "remote").stdout.strip() or _ref_von(repo, GERUEST_REF) != commit:
                raise kern.Verweigert("git_fehler", schritt="pruefen")
            if hauptzweig(produkt) != zweig or _ref_von(repo, f"refs/heads/{zweig}") != vorher:
                raise kern.Verweigert("git_fehler", schritt="hauptzweig")
            org_version = _version_im_geruest(commit)
            text = (f"Gerüst {org_version} ({commit[:12]}) liegt als `{GERUEST_REF}` im Produkt {produkt}. Eine Story führt es in den Hauptzweig: "
                    f"`einarbeiten_anfordern` mit produkt {produkt} und quelle geruest im Arbeitsbaum werkstatt/<story>/{produkt}, Konflikte lösen "
                    "(Marken mit Edit, dann `commit_erstellen`), die Version in `model/organisation.yaml` über {org_version} heben, "
                    "falls die Story eigene Änderungen trägt. Bis dahin verweigert zustimmen mit basis_nicht_im_produkt. Trägt der Hauptzweig nichts, was nicht "
                    f"im Gerüst ist, spult der Gründer ihn ohne Story vor: `./firma produkt vorspulen {produkt} --mensch gruender`.")
            wecken = _t_po_mit_aktiver_story(db, produkt, m)  # RS-02a (k3)
            nachrichten, geweckt, zur_kenntnis = [], [], []
            for an in _empfaenger(produkt, m):
                weckt = an in wecken
                nachrichten.append(bus.systemnachricht(db, akteur, an, bus.meldung_code(an) if weckt else "info.system.notice", produkt, text))
                (geweckt if weckt else zur_kenntnis).append(an)
            kern.nachweis("integration.geruest_geholt", {"produkt": produkt, "commit": commit, "ref": GERUEST_REF, "org_version": org_version,
                                                         "hauptzweig": vorher, "zweig": zweig, "nachrichten": nachrichten, "geweckt": geweckt,
                                                         "zur_kenntnis": zur_kenntnis}, akteur=akteur, db=db)
        except BaseException:  # Kein Ref ohne Nachweis und Nachricht: zurück auf den Stand von vorher
            if alt:
                _git(repo, "-c", "core.logAllRefUpdates=false", "update-ref", GERUEST_REF, alt)
            else:
                _git(repo, "update-ref", "-d", GERUEST_REF)
            (repo / ".git" / "FETCH_HEAD").unlink(missing_ok=True)
            raise
    return {"produkt": produkt, "commit": commit, "ref": GERUEST_REF, "org_version": org_version, "zweig": zweig, "hauptzweig": vorher, "nachrichten": nachrichten}


VORSPULEN_HANDLUNG = "produkt.vorspulen"  # Notfallpatch 0.19.0-2: nur der Gründer im eigenen Terminal (`handlung_weg.nur_gruender_terminal`)


@kern.antwortet
@meldet
def geruest_vorspulen_mensch(mensch, produkt):
    """`./firma produkt vorspulen <produkt> --mensch gruender` (Notfallpatch 0.19.0-2, Entscheidung 087): spult den Hauptzweig des Produkts auf `refs/geruest/kopf`
    vor, den Stand, den `produkt abgleichen` (`geruest_holen_mensch`) geholt hat. Nur ein reiner Fast-Forward und nur, wenn der Ref auf dem HEAD des laufenden
    Gerüsts steht. Weigerungen in dieser Reihenfolge: `nur_gruender_terminal` (vor jeder Prüfung), Menschenprüfung, `pflichtfeld_leer:produkt`,
    `produkt_ungueltig`, `produkt_nicht_aus_geruest`, `produkt_unbekannt`, `geruest_ohne_commit`; in der Transaktion `kein_hauptzweig`, `kopf_fehlt`,
    `kopf_nicht_geruest`, `kein_fast_forward`, `hauptzweig_reserviert` (S-704, jede Story), dann wie `vorspulen` `objekte_unecht` (fsck vorab, S-672),
    `produkt_nicht_sauber`, `vorspulen_fehlgeschlagen`. Enthält der Hauptzweig den Ref schon: DECIDED mit `unveraendert`, ohne Nachweis. Sonst Nachweis
    `integration.geruest_vorgespult` in derselben Transaktion; scheitert er, geht der Hauptzweig zurück (`zuruecksetzen`). Auch unter STOP: Der Weg ist für
    den Neustart nach einem Release gedacht. Merge-Stopp (S-473) und Vorgängerinnen einer Story prüft es nicht, es gibt keine Story."""
    handlung_weg.nur_gruender_terminal(mensch, VORSPULEN_HANDLUNG)
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(produkt=produkt)
    if not prueflauf.NAME.fullmatch(produkt):
        raise kern.Verweigert("produkt_ungueltig")
    m = kern.modell()
    if produkt not in produkte_aus_geruest(m):
        raise kern.Verweigert("produkt_nicht_aus_geruest", erlaubt=sorted(produkte_aus_geruest(m)))
    repo = _repo(produkt)
    if not (repo / ".git").is_dir():
        raise kern.Verweigert("produkt_unbekannt", ersatz=f"./firma produkt anlegen {produkt} --aus-geruest --mensch {mensch}")
    geruest = _geruest_kopf()
    if not geruest:
        raise kern.Verweigert("geruest_ohne_commit")
    befunde = objekte_vorab([produkt])  # S-672: fsck vor der Transaktion
    with kern.transaktion() as db:  # Serialisiert gegen `abnehmen`, `integrieren_mensch` und `geruest_holen_mensch`
        zweig = hauptzweig(produkt)
        if not zweig:
            raise kern.Verweigert("kein_hauptzweig", produkt=produkt)
        kopf = _ref_von(repo, GERUEST_REF)
        if not kopf:
            raise kern.Verweigert("kopf_fehlt", ref=GERUEST_REF, ersatz=f"./firma produkt abgleichen {produkt} --mensch {mensch}")
        if kopf != geruest:
            raise kern.Verweigert("kopf_nicht_geruest", kopf=kopf, geruest=geruest, ersatz=f"./firma produkt abgleichen {produkt} --mensch {mensch}")
        vorher = _ref_von(repo, f"refs/heads/{zweig}")
        if _git(repo, "merge-base", "--is-ancestor", kopf, f"refs/heads/{zweig}").returncode == 0:
            return {"produkt": produkt, "zweig": zweig, "commit": kopf, "hauptzweig": vorher, "unveraendert": True}
        if _git(repo, "merge-base", "--is-ancestor", f"refs/heads/{zweig}", kopf).returncode != 0:
            raise kern.Verweigert("kein_fast_forward", zweig=zweig, hauptzweig=vorher, kopf=kopf,
                                  ersatz=f"Der Hauptzweig trägt Commits, die nicht im Gerüst sind. Eine Story führt `{GERUEST_REF}` zusammen "
                                         f"(`einarbeiten_anfordern` mit quelle geruest).")
        mergequeue.verlangen(db, m, "", [produkt])  # S-704: keine Story hält den Hauptzweig
        erledigt = _spulen({produkt: kopf}, befunde)
        try:
            # `produkte` wie bei `integration.vorspulen`: `zustimmung._kette` liest jede Bewegung des Hauptzweigs lückenlos daraus
            kern.nachweis("integration.geruest_vorgespult", {"produkt": produkt, "zweig": zweig, "alt": vorher, "neu": kopf, "ref": GERUEST_REF,
                                                             "org_version": _version_im_geruest(kopf), "produkte": erledigt}, akteur=akteur, db=db)
        except BaseException:
            zuruecksetzen(erledigt)
            raise
    return {"produkt": produkt, "zweig": zweig, "commit": kopf, "hauptzweig": vorher, "vorgespult": erledigt}
