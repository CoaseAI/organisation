#!/usr/bin/env python3
"""Messregeln M-3 und M-5, Widerruf einer Messung und Abgleich des Registers k11-widerruf (S-476, SV-23, Z36-k11).

Baut auf `auswertung.py` (SV-07, M-1, M-2, M-4) auf und ändert es nicht: Seine Prüfsumme ist Teil des Planinhalts.

M-3 Basiswert: Die Artenliste nennt je Pflichttest eine Zeile `<knoten-id> neu` oder `<knoten-id> regression`. `basiswert` wertet eine JUnit-XML von
der Prüfumgebung mit dem Basis-Commit aus. Ein Test `neu`, der dort schon bestanden ist, steht als Befund `neu_gruen_auf_basis:<id>` und zählt nicht als Beleg.
Auf der Basis muss jeder Test `regression` gelaufen sein und die JUnit-XML mindestens einen Fall haben; sonst ist die Messung von einem nicht gelaufenen
Lauf nicht zu unterscheiden und verweigert. `basiswert_messen` (Befehl `basiswert`) liest beide Commits aus git: Die Prüfumgebung steht auf der Marke
`org-v0.18.0` und weicht davon nur in Dateien unter einem Ordner `tests` ab (die endgültigen Pflichttests).

M-5 Endstand und Widerruf: `festhalten` wertet aus und hängt die Messung mit dem Commit des Arbeitsbaums an eine Zeilendatei (JSON Lines) an. Jeder Aufruf
von `festhalten` und `gueltige` widerruft vorher jede Messung an einem anderen Commit mit einer eigenen Zeile. Die Zeile der Messung bleibt stehen. Ein Widerruf
wird nie zurückgenommen, auch wenn der Arbeitsbaum zum alten Commit zurückkehrt; dann ist neu zu messen. Der Commit kommt aus git, nicht aus der
Eingabe; ein geänderter Arbeitsbaum verweigert, auch durch eine unverfolgte Datei (JUnit-XML und Messungsdatei liegen außerhalb).
Grenze: Dass die JUnit-XML an diesem Commit entstand, belegt `festhalten` nicht; `festhalten_aus_messlauf` (M-1-Rest, S-532) schon. Darum verweigert der
Befehl `festhalten` (`festhalten_ohne_messlauf`); die Funktion bleibt Baustein von `festhalten_aus_messlauf`. Dieses nimmt nur die Datenbank der eigenen
Firma, `$COASE_HOME/laufzeit/firma.sqlite` (`coase_home_fehlt`, `datenbank_nicht_der_firma`, geprüft vor jedem Lesen); eine Kopie an anderem Ort zählt
nicht. Die Firma ist die von `COASE_HOME`; wer `COASE_HOME` umsetzt, wählt eine andere Firma (wie überall in der Plattform, `kern.db_pfad`).
Ein Test kann weiter die JUnit-XML seines eigenen Laufs fälschen. `festhalten`
verweigert nur eine JUnit-XML, die in derselben Datei schon für einen anderen Commit festgehalten ist. `lesen` verweigert eine Zeile, die in sich nicht stimmt;
eine von Hand geschriebene, in sich stimmige Zeile erkennt es nicht (keine Signatur).

Verhältnis zur Plattform: Diese Messungen sind die der Zielkriterien (Auswertung). Messläufe (`messlauf.py`), Vollmessungstor (S-652) und Übernahme (S-707)
bleiben unberührt: Das Tor bindet schon an den Commit, und die Übernahme braucht den grünen Lauf am alten Commit als Ursprung.

Z36-k11, SV-23: `grundmenge` liest HANDLUNGEN und Kettentypen aus dem Code eines Stands, `luecken` nennt, was gegenüber dem Basisstand neu ist und im Register
fehlt. Parameter eines Helfers, lokale Namen, Konstanten anderer Module und f-Texte werden aufgelöst; was offen bleibt, steht als `unaufgeloest` mit der
Prüfsumme der umgebenden Funktion da, damit jede Änderung an ihr wieder auffällt; gedeckt ist sie nur mit ihrer ganzen Kennung samt Prüfsumme (R-start2):
in `handlung` eines Eintrags, der die Handlung beschreibt und einen Widerrufstest hat, oder ohne widerrufbare Handlung in der eigenen Liste `unaufgeloest`
des Teils der Story ({stelle, grund, quelle}, R-start3). `ausgenommen` deckt nur Kettentypen.
`register_pruefen` (Befehl `register`) rechnet den Diff gegen den Basisstand
`k11-basis.json`, eingefroren mit dem Befehl `grundmenge` auf der Prüfumgebung. Ohne diese Datei gilt nichts als gedeckt (`basis_fehlt`).

M-6, M-7 (S-477): `reihenfolge_pruefen` (Befehl `reihenfolge`) prüft die Folge der Messschritte gegen eine Wellenliste aus der Eingabe, `ausgang_k14` leitet
den Ausgang von k14 aus dem von k1 ab; `endstand_pruefen` (Befehl `endstand`) wendet es an. `gueltige` gibt die Messungen ohne M-7 aus. Die Zuordnung der Kriterien zu den Wellen und den Bediener setzt das Werkzeug nicht.
Am Stand der Plattform rechnet `./firma messregeln pruefen` beides (`zaehlung.messregeln_pruefen_mensch`), nur der Gründer, mit den Wellen aus dem Aufruf.
Grenze: Im Ablauf verweigert nichts eine Messung außer der Reihe; ohne festgelegte Wellen gibt es dafür keinen Maßstab.
k11-33: `handlungen_pruefen` (Befehl `handlungen`) zählt die Mindestliste `k11-handlungen.yaml` gegen das Register; jede Handlung ohne Eintrag ist ein Verstoß,
außer sie entfällt durch eine belegte Entscheidung des Gründers (Feld `entfaellt`, E1-c3, Datei unter decisions/).

Nur Standardbibliothek (die Befehle `register` und `handlungen` lesen yaml), kein Netz.
"""
import argparse
import ast
import contextlib
import datetime
import fcntl
import importlib.util
import itertools
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location("auswertung_s476", Path(__file__).resolve().parent / "auswertung.py")
auswertung = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(auswertung)
_spec = importlib.util.spec_from_file_location("geteilte_register_s478", Path(__file__).resolve().parent / "geteilte_register.py")
geteilte_register = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(geteilte_register)

ARTEN = ("neu", "regression")
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
WIDERRUF_GRUND = "commit_geaendert"
BASIS_MARKE = "org-v0.18.0"
REGISTER_DATEI = "operator/werkzeuge/k11-widerruf.yaml"
BASIS_DATEI = "operator/werkzeuge/k11-basis.json"
HANDLUNGEN_DATEI = "operator/werkzeuge/k11-handlungen.yaml"
HANDLUNGEN_ZAHL = 33  # k11: „Mindestens diese 33 Handlungen (je einzeln gezählt)“
MESSSCHRITTE_OFFEN_MAX = 5  # M-6
# Warum eine Handlung der Mindestliste keinen Widerrufstest hat: Es gibt sie nicht, es fehlt nur der Test, oder es gibt keine Grundlage, die der Gründer zurücknimmt.
OFFEN_ARTEN = ("nicht_gebaut", "test_fehlt", "widerrufsweg_fehlt")
_NUMMER = re.compile(r"\bk11-33 Nr\. ([0-9]+)\b")


class MessregelFehler(ValueError):
    """Benannter Grund, aus dem eine Messregel nicht angewendet wird."""


# --- M-3 Basiswert -------------------------------------------------------------

def arten_lesen(text, pflicht):
    """{knoten-id: art} für genau die Pflichttests `pflicht`. Fehlende, doppelte, fremde und unbekannt markierte Zeilen verweigern."""
    arten = {}
    for zeile in text.splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#"):
            continue
        teile = zeile.split()
        if len(teile) != 2 or teile[1] not in ARTEN:
            raise MessregelFehler(f"art_ungueltig:{zeile}")
        if teile[0] in arten:
            raise MessregelFehler(f"art_doppelt:{teile[0]}")
        if teile[0] not in pflicht:
            raise MessregelFehler(f"art_ohne_pflichttest:{teile[0]}")
        arten[teile[0]] = teile[1]
    for knoten in pflicht:
        if knoten not in arten:
            raise MessregelFehler(f"art_fehlt:{knoten}")
    return arten


def basiswert(liste_text, arten_text, junit_basis, basis_commit, endstand):
    """M-3: der Test-Basiswert und seine Befunde; `belege` nennt die Tests `neu`, die auf der Basis rot oder nicht vorhanden sind."""
    for commit in (basis_commit, endstand):
        if not COMMIT.fullmatch(commit or ""):
            raise MessregelFehler(f"commit_ungueltig:{commit}")
    if basis_commit == endstand:
        raise MessregelFehler("basis_ist_endstand")
    pflicht = list(dict.fromkeys(knoten for knoten, _ in auswertung.liste_lesen(liste_text)))
    if not pflicht:
        raise MessregelFehler("liste_leer")
    arten = arten_lesen(arten_text, pflicht)
    faelle = auswertung.junit_lesen(junit_basis)
    if not faelle:
        raise MessregelFehler("junit_leer")
    for knoten in pflicht:  # ein Test `regression` gab es auf der Basis: Fehlt er, lief dort nicht die Pflichttestliste
        if arten[knoten] == "regression" and auswertung.knoten_zu_junit(knoten) not in faelle:
            raise MessregelFehler(f"regression_fehlt_auf_basis:{knoten}")
    belege, befunde = [], []
    neu = [knoten for knoten in pflicht if arten[knoten] == "neu"]
    for knoten in neu:
        fall = faelle.get(auswertung.knoten_zu_junit(knoten))
        status = fall["status"] if fall else "fehlt"
        if status in ("rot", "fehlt"):
            belege.append(knoten)
        elif status == "bestanden":
            befunde.append(f"neu_gruen_auf_basis:{knoten}")
        else:  # übersprungen, xfail, xpass: weder rot noch „nicht vorhanden“
            befunde.append(f"neu_{status}_auf_basis:{knoten}")
    return {"basis_commit": basis_commit, "endstand": endstand, "neu": len(neu), "regression": len(pflicht) - len(neu), "gesammelt": len(faelle),
            "rot_oder_nicht_vorhanden": len(belege), "belege": sorted(belege), "befunde": sorted(befunde),
            "text": f"Pflichttests `neu` auf dem Commit {basis_commit}: {len(belege)} von {len(neu)} rot oder nicht vorhanden",
            "sha256_junit": auswertung._sha256(junit_basis), "sha256_liste": auswertung._sha256(liste_text.encode("utf-8")),
            "sha256_arten": auswertung._sha256(arten_text.encode("utf-8"))}


# --- M-5 Endstand und Widerruf ---------------------------------------------------

def _git(ordner, *argumente):
    umgebung = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    antwort = subprocess.run(["git", "-C", str(ordner), *argumente], capture_output=True, text=True, env=umgebung)
    if antwort.returncode != 0:
        raise MessregelFehler("commit_unlesbar")
    return antwort.stdout.strip()


def basis_commit_lesen(ordner):
    """Der Commit der Prüfumgebung. Er ist der Commit der Marke BASIS_MARKE; abweichen dürfen nur Dateien unter einem Ordner `tests` (M-3)."""
    commit = _git(ordner, "rev-parse", "--verify", "HEAD^{commit}")
    try:
        marke = _git(ordner, "rev-parse", "--verify", f"refs/tags/{BASIS_MARKE}^{{commit}}")
    except MessregelFehler:
        raise MessregelFehler("basis_marke_fehlt") from None
    if commit != marke:
        raise MessregelFehler("basis_nicht_0180")
    geaendert = _git(ordner, "diff", "--name-only", "--no-renames", "-z", "HEAD").split("\0")
    geaendert += _git(ordner, "ls-files", "--others", "--exclude-standard", "--full-name", "-z").split("\0")
    if any(g and "tests" not in g.split("/")[:-1] for g in geaendert):
        raise MessregelFehler("basis_geaendert")
    return commit


def basiswert_messen(liste_text, arten_text, junit_basis, basis_ordner, ordner):
    """M-3: `basiswert` mit den Commits aus git: Prüfumgebung auf 0.18.0 und Arbeitsbaum des Endstands."""
    return basiswert(liste_text, arten_text, junit_basis, basis_commit_lesen(basis_ordner), endstand(ordner))


def endstand(ordner):
    """Der Commit des Arbeitsbaums. Er muss unverändert sein, auch ohne unverfolgte Dateien (außer ignorierten); sonst gehört eine Messung zu keinem Commit."""
    commit = _git(ordner, "rev-parse", "--verify", "HEAD^{commit}")
    if not COMMIT.fullmatch(commit):
        raise MessregelFehler("commit_unlesbar")
    if _git(ordner, "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"):
        raise MessregelFehler("arbeitsbaum_geaendert")
    return commit


@contextlib.contextmanager
def _sperre(pfad):
    with open(f"{pfad}.lock", "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield  # das Schließen gibt die Sperre frei


def _messung_stimmig(zeile, nummer):
    """Eine Messungszeile, wie `festhalten` sie schreibt: Felder, Reihenfolge der Kennungen, Ergebnis passend zu Gründen und Zählern."""
    zaehler, grund = zeile["zaehler"], zeile["grund"]
    if not all(isinstance(zeile[f], str) and zeile[f] for f in ("id", "kriterium", "commit", "ergebnis", "sha256_junit", "sha256_liste")):
        return False
    if "messlauf" in zeile and not (isinstance(zeile["messlauf"], str) and re.fullmatch(r"ML-[0-9]+", zeile["messlauf"])):
        return False
    if zeile["id"] != f"M-{nummer}" or not COMMIT.fullmatch(zeile["commit"]):
        return False
    if not all(re.fullmatch(r"[0-9a-f]{64}", zeile[f]) for f in ("sha256_junit", "sha256_liste")):
        return False
    if not isinstance(grund, list) or not all(isinstance(g, str) and g for g in grund) or not isinstance(zaehler, dict):
        return False
    if any(type(wert) is not int or wert < 0 for wert in zaehler.values()):
        return False
    schlecht = sum(zaehler[f] for f in ("fehlt", "rot", "uebersprungen", "xfail", "xpass", "wanduhr"))
    if zaehler["pflicht"] != zaehler["bestanden"] + schlecht:
        return False
    return len(grund) == (schlecht or int(not zaehler["pflicht"])) and zeile["ergebnis"] == ("nicht_erfuellt" if grund else "erfuellt")


def lesen(pfad):
    """Die Zeilen der Messungsdatei. Eine unlesbare Zeile verweigert, sie wird nie übergangen: Sie könnte ein Widerruf sein."""
    zeilen, kennungen, widerrufen = [], {}, set()
    if not Path(pfad).exists():
        return zeilen
    for nr, roh in enumerate(Path(pfad).read_text(encoding="utf-8").split("\n"), 1):
        if not roh:
            continue
        try:
            zeile = json.loads(roh)
            if zeile["art"] == "messung":
                neu, menge = zeile["id"], kennungen
                gut = _messung_stimmig(zeile, len(kennungen) + 1)
            elif zeile["art"] == "widerruf":
                neu, menge = zeile["messung"], widerrufen
                gut = (neu in kennungen and zeile["grund"] == WIDERRUF_GRUND and zeile["commit_alt"] == kennungen[neu]
                       and zeile["commit_neu"] != zeile["commit_alt"] and COMMIT.fullmatch(zeile["commit_neu"]))
            else:
                gut = False
            if not gut or neu in menge:
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise MessregelFehler(f"messungen_unlesbar:{nr}") from None
        if menge is kennungen:
            kennungen[neu] = zeile["commit"]
        else:
            widerrufen.add(neu)
        zeilen.append(zeile)
    return zeilen


def _anhaengen(pfad, zeilen):
    if not zeilen:
        return
    with open(pfad, "a", encoding="utf-8") as f:
        f.write("".join(auswertung.ausgabe_text(z) for z in zeilen))
        f.flush()
        os.fsync(f.fileno())


def _nicht_widerrufen(zeilen):
    weg = {z["messung"] for z in zeilen if z["art"] == "widerruf"}
    return [z for z in zeilen if z["art"] == "messung" and z["id"] not in weg]


def _widerrufen(pfad, commit):
    """Unter der Sperre: eine Widerrufszeile je noch gültiger Messung an einem anderen Commit; liefert alle Zeilen danach."""
    zeilen = lesen(pfad)
    neu = [{"art": "widerruf", "messung": z["id"], "grund": WIDERRUF_GRUND, "commit_alt": z["commit"], "commit_neu": commit}
           for z in _nicht_widerrufen(zeilen) if z["commit"] != commit]
    _anhaengen(pfad, neu)
    return zeilen + neu


def widerrufen(pfad, ordner):
    """Die Kennungen der Messungen, die dieser Aufruf widerruft, weil ihr Commit nicht mehr der des Arbeitsbaums ist. Wiederholbar."""
    with _sperre(pfad):
        commit = endstand(ordner)
        vorher = {z["id"] for z in _nicht_widerrufen(lesen(pfad))}
        return sorted(vorher - {z["id"] for z in _nicht_widerrufen(_widerrufen(pfad, commit))})


def festhalten(pfad, ordner, kriterium, junit, liste_text, messlauf=""):
    """Wertet aus und hält die Messung am Commit des Arbeitsbaums fest. Ein Ergebnis von Hand gibt es nicht (Z36-was-Messung).
    `messlauf` setzt nur `festhalten_aus_messlauf`; daran unterscheidet `gueltige` mit `nur_messlauf` die Zeilen."""
    if not kriterium:
        raise MessregelFehler("kriterium_fehlt")
    with _sperre(pfad):
        commit = endstand(ordner)
        zeilen = _widerrufen(pfad, commit)
        ergebnis = auswertung.auswerten(kriterium, junit, liste_text, commit)
        messungen = [z for z in zeilen if z["art"] == "messung"]
        if any(z["sha256_junit"] == ergebnis["sha256_junit"] and z["commit"] != commit for z in messungen):
            raise MessregelFehler("junit_von_anderem_commit")
        zeile = {"art": "messung", "id": f"M-{len(messungen) + 1}", **ergebnis, **({"messlauf": messlauf} if messlauf else {})}
        _anhaengen(pfad, [zeile])
        return zeile


def messlauf_beleg(datenbank, messlauf):
    """(commit, sha256) der JUnit-XML des grünen oder roten Messlaufs aus der Firmendatenbank, nur lesend. Fehlt sie oder die Zeile: verweigert."""
    try:
        with contextlib.closing(sqlite3.connect(Path(datenbank).resolve().as_uri() + "?mode=ro", uri=True)) as db:
            zeile = db.execute("SELECT j.commit_hash, j.sha256, l.commit_hash FROM messlauf_junit j JOIN messlaeufe l ON l.id = j.messlauf "
                               "WHERE j.messlauf = ? AND l.ursprung = '' AND l.zustand IN ('gruen', 'rot')", (messlauf,)).fetchone()
    except sqlite3.Error:
        raise MessregelFehler("datenbank_unlesbar") from None
    if zeile is None or zeile[0] != zeile[2]:
        raise MessregelFehler(f"messlauf_ohne_junit:{messlauf}")
    return zeile[0], zeile[1]


def firmen_datenbank():
    """Die Datenbank der eigenen Firma, gebildet wie `kern.db_pfad()` (ohne kern zu laden, das Werkzeug läuft ohne plattformen/)."""
    wert = os.environ.get("COASE_HOME")
    if not wert:
        raise MessregelFehler("coase_home_fehlt")
    return Path(wert) / "laufzeit" / "firma.sqlite"


def festhalten_aus_messlauf(pfad, ordner, kriterium, junit, liste_text, datenbank, messlauf):
    """S-532 (M-1-Rest, MP-d): wie `festhalten`, aber nur mit der JUnit-XML, die die Plattform in diesem Messlauf am Commit des Arbeitsbaums geschrieben hat.
    Die Zeile trägt den Messlauf, und wer prüft, vergleicht die Datei mit der Prüfsumme dort. Gelesen wird nur die Datenbank der eigenen Firma
    (`firmen_datenbank`); `datenbank` None heißt diese, jede andere Datei verweigert vor dem Lesen `datenbank_nicht_der_firma`, auch eine Kopie."""
    firma = firmen_datenbank()
    if datenbank is not None and Path(datenbank).resolve() != firma.resolve():
        raise MessregelFehler("datenbank_nicht_der_firma")
    commit, sha256 = messlauf_beleg(firma, messlauf)
    if commit != endstand(ordner):
        raise MessregelFehler("junit_commit_abweichend")
    if auswertung._sha256(junit) != sha256:
        raise MessregelFehler("junit_nicht_aus_messlauf")
    zeile = festhalten(pfad, ordner, kriterium, junit, liste_text, messlauf)
    if zeile["commit"] != commit:  # der Arbeitsbaum hat sich dazwischen bewegt
        raise MessregelFehler("junit_commit_abweichend")
    return zeile


def gueltige(pfad, ordner, nur_messlauf=False):
    """{kriterium: jüngste gültige Messung} am Commit des Arbeitsbaums. Widerruft vorher, was an einem anderen Commit hängt. `nur_messlauf` (S-532): nur
    Messungen aus `festhalten_aus_messlauf`."""
    with _sperre(pfad):
        commit = endstand(ordner)
        return {z["kriterium"]: z for z in _nicht_widerrufen(_widerrufen(pfad, commit))
                if z["commit"] == commit and (z.get("messlauf") or not nur_messlauf)}


def endstand_pruefen(pfad, ordner, kriterien, nur_messlauf=False):
    """M-5: die Gründe, aus denen die Messungen der genannten Zielkriterien nicht vollständig am Endstand liegen (leer: vollständig)."""
    if not kriterien:
        return ["kriterien_leer"]
    da = gueltige(pfad, ordner, nur_messlauf)
    if "k14" in kriterien and "k14" in da:  # M-7; mit `nur_messlauf` zählt auch ein nicht erfülltes k1 ohne Messlauf: Der Modus ist nie der lockerere
        for k1 in (da.get("k1"), gueltige(pfad, ordner).get("k1") if nur_messlauf else None):
            if k1:
                da = {**da, "k14": ausgang_k14(k1, da["k14"])}
    return sorted([f"messung_fehlt:{k}" for k in set(kriterien) if k not in da]
                  + [f"nicht_erfuellt:{k}" for k in set(kriterien) if k in da and da[k]["ergebnis"] != "erfuellt"])


# --- M-6 Reihenfolge, M-7 Ausgang k14 (S-477) ---------------------------------------

def _urteil(grund):
    return {"ergebnis": "nicht_erfuellt" if grund else "erfuellt", "grund": sorted(set(grund))}


def reihenfolge_pruefen(kriterien, wellen, ereignisse):
    """M-6. `kriterien`: alle Zielkriterien; `wellen`: Liste von Kriterienlisten (nur Eingabe, keine eingebaute Zuordnung); `ereignisse`: zeitlich geordnete
    Paare (art, kriterium) mit art `stories_abgenommen` (kriterium leer: die letzte Story ist abgenommen), `angelegt` oder `abgeschlossen`. Jedes Kriterium
    wird genau einmal gemessen, nach der Abnahme der letzten Story, höchstens fünf Schritte sind zugleich offen, und eine Welle beginnt erst, wenn jede
    vorige ganz abgeschlossen ist. Ein nicht oder mehrfach zugeordnetes Kriterium ergibt nicht_erfuellt."""
    grund = [] if kriterien else ["kriterien_leer"]
    welle = {}
    for nr, inhalt in enumerate(wellen):
        for k in inhalt:
            if k in welle:
                grund.append(f"welle_mehrfach:{k}")
            welle.setdefault(k, nr)
    grund += [f"welle_fehlt:{k}" for k in kriterien if k not in welle] + [f"welle_fremd:{k}" for k in welle if k not in kriterien]
    frei, angelegt, offen, fertig = False, set(), set(), set()
    for art, k in ereignisse:
        if art == "stories_abgenommen" and not k:
            frei = True
        elif art == "angelegt" and k in kriterien:
            if not frei:
                grund.append(f"vor_abnahme_der_stories:{k}")
            if k in angelegt:
                grund.append(f"mehrfach_gemessen:{k}")
            if k in welle and any(w < welle[k] and v not in fertig for v, w in welle.items()):
                grund.append(f"welle_zu_frueh:{k}")
            angelegt.add(k)
            offen.add(k)
            if len(offen) > MESSSCHRITTE_OFFEN_MAX:
                grund.append(f"zu_viele_offen:{k}")
        elif art == "abgeschlossen" and k in offen:
            offen.discard(k)
            fertig.add(k)
        else:
            grund.append(f"ereignis_ungueltig:{art}:{k}")
    return _urteil(grund + [f"messung_fehlt:{k}" for k in kriterien if k not in fertig])


def ausgang_k14(k1, k14):
    """M-7: Ist k1 `nicht_erfuellt`, ist k14 `nicht_erfuellt` mit Grund `k1_fehlt`; sonst gilt die Auswertung von k14. Beide sind Auswertungen (dict)."""
    if k1.get("ergebnis") not in ("erfuellt", "nicht_erfuellt") or k14.get("ergebnis") not in ("erfuellt", "nicht_erfuellt"):
        raise MessregelFehler("ergebnis_ungueltig")
    return {**k14, "ergebnis": "nicht_erfuellt", "grund": ["k1_fehlt"]} if k1["ergebnis"] == "nicht_erfuellt" else dict(k14)


# --- Z36-k11, SV-23: Register gegen den Code --------------------------------------

_FUNKTION = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


def _konstanten(baum):
    """Namen auf Modulebene, denen genau einmal und nirgends sonst (auch nicht über `global`) ein Wert zugewiesen wird, mit diesem Text."""
    innen = {id(k) for f in ast.walk(baum) if isinstance(f, _FUNKTION) for k in ast.walk(f)}
    namen = [k.id for k in ast.walk(baum) if isinstance(k, ast.Name) and not isinstance(k.ctx, ast.Load) and id(k) not in innen]
    namen += [n for k in ast.walk(baum) if isinstance(k, ast.Global) for n in k.names for _ in (0, 1)]
    return {ziel.id: knoten.value.value for knoten in baum.body
            if isinstance(knoten, ast.Assign) and isinstance(knoten.value, ast.Constant) and isinstance(knoten.value.value, str)
            for ziel in knoten.targets if isinstance(ziel, ast.Name) and namen.count(ziel.id) == 1}


class _Kettentypen:
    """Löst das erste Argument von `nachweis(…)` in seine möglichen Texte auf. Was nicht sicher aufzulösen ist, kommt nach `offen`."""

    def __init__(self, quellen):
        self.texte = quellen
        self.baeume = {name: ast.parse(text) for name, text in quellen.items()}
        self.konstanten = {name: _konstanten(baum) for name, baum in self.baeume.items()}
        self.eltern = {id(kind): knoten for baum in self.baeume.values() for knoten in ast.walk(baum) for kind in ast.iter_child_nodes(knoten)}
        self.offen, self.importe, self.verwendungen = set(), [], {}
        for name, baum in self.baeume.items():
            for k in ast.walk(baum):
                if isinstance(k, (ast.Import, ast.ImportFrom)):
                    self.importe.append((name, k))
                elif isinstance(k, (ast.Name, ast.Attribute)):
                    self.verwendungen.setdefault(k.id if isinstance(k, ast.Name) else k.attr, []).append((name, k))

    def melden(self, datei, knoten):
        """`Datei:Funktion:Ausdruck#Prüfsumme`; die Prüfsumme deckt die äußerste umgebende Anweisung, ein zweiter Aufruf darin ändert sie also."""
        aussen, name = knoten, ""
        while not isinstance(self.eltern.get(id(aussen)), (ast.Module, type(None))):
            aussen = self.eltern[id(aussen)]
        name = getattr(aussen, "name", "")
        quelle = ast.get_source_segment(self.texte[datei], aussen) or ""
        ausdruck = "" if isinstance(knoten, (*_FUNKTION, ast.ClassDef)) else " ".join((ast.get_source_segment(self.texte[datei], knoten) or "").split())
        self.offen.add(f"{datei}:{name}:{ausdruck}#{auswertung._sha256(quelle.encode('utf-8'))[:16]}")
        return set()

    def funktion(self, knoten):
        knoten = self.eltern.get(id(knoten))
        while knoten is not None and not isinstance(knoten, _FUNKTION):
            knoten = self.eltern.get(id(knoten))
        return knoten

    def werte(self, datei, knoten, gesehen=frozenset()):
        if isinstance(knoten, ast.Constant) and isinstance(knoten.value, str):
            return {knoten.value}
        if isinstance(knoten, ast.IfExp):
            return self.werte(datei, knoten.body, gesehen) | self.werte(datei, knoten.orelse, gesehen)
        if isinstance(knoten, ast.JoinedStr):
            teile = []
            for teil in knoten.values:
                if isinstance(teil, ast.FormattedValue):
                    if teil.conversion != -1 or teil.format_spec is not None:
                        return self.melden(datei, knoten)
                    teil = teil.value
                teile.append(self.werte(datei, teil, gesehen))
            return {"".join(wahl) for wahl in itertools.product(*teile)}  # ein offener Teil ist schon gemeldet
        if isinstance(knoten, ast.Attribute) and isinstance(knoten.value, ast.Name):
            wert = self.konstanten.get(f"{knoten.value.id}.py", {}).get(knoten.attr)
            return {wert} if wert is not None else self.melden(datei, knoten)
        if isinstance(knoten, ast.Name):
            return self.name(datei, knoten, gesehen)
        return self.melden(datei, knoten)

    def name(self, datei, knoten, gesehen):
        bereich = self.funktion(knoten)
        while bereich is not None:
            felder = bereich.args
            parameter = {a.arg for a in (*felder.posonlyargs, *felder.args, *felder.kwonlyargs, felder.vararg, felder.kwarg) if a is not None}
            innen = list(ast.walk(bereich))
            if any(isinstance(k, (ast.Global, ast.Nonlocal)) and knoten.id in k.names for k in innen):
                return self.melden(datei, knoten)
            bindungen = [k for k in innen if (isinstance(k, ast.Name) and k.id == knoten.id and not isinstance(k.ctx, ast.Load))
                         or (isinstance(k, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                             and k is not bereich and k.name == knoten.id)
                         or (isinstance(k, ast.alias) and (k.asname or k.name) == knoten.id) or (isinstance(k, ast.MatchMapping) and k.rest == knoten.id)]
            if knoten.id in parameter or bindungen:
                return self.lokal(datei, knoten, bereich, knoten.id in parameter, bindungen, gesehen)
            bereich = self.funktion(bereich)
        wert = self.konstanten[datei].get(knoten.id)
        return {wert} if wert is not None else self.melden(datei, knoten)

    def lokal(self, datei, knoten, bereich, parameter, bindungen, gesehen):
        marke = (id(bereich), knoten.id)
        if marke in gesehen:
            return self.melden(datei, knoten)
        gesehen = gesehen | {marke}
        werte = set()
        for bindung in bindungen:
            ziel, anweisung = bindung, self.eltern.get(id(bindung))
            wert = None
            if isinstance(anweisung, ast.Tuple):  # a, b = x, y
                paar, anweisung = anweisung, self.eltern.get(id(anweisung))
                if (isinstance(anweisung, ast.Assign) and paar in anweisung.targets and isinstance(anweisung.value, ast.Tuple)
                        and len(anweisung.value.elts) == len(paar.elts) and not any(isinstance(e, ast.Starred) for e in (*paar.elts, *anweisung.value.elts))):
                    wert = anweisung.value.elts[paar.elts.index(ziel)]
            elif isinstance(anweisung, ast.Assign) and ziel in anweisung.targets:
                wert = anweisung.value
            werte |= self.melden(datei, knoten) if wert is None or self.funktion(bindung) is not bereich else self.werte(datei, wert, gesehen)
        return werte | (self.parameter(datei, knoten, bereich, gesehen) if parameter else set())

    def parameter(self, datei, knoten, funktion, gesehen):
        """Die Werte eines Parameters aus allen Aufrufen einer Funktion auf Modulebene; jede andere Verwendung der Funktion ist offen."""
        felder = funktion.args
        if isinstance(funktion, ast.Lambda) or not isinstance(self.eltern.get(id(funktion)), ast.Module) or knoten.id in {
                a.arg for a in (felder.vararg, felder.kwarg) if a is not None}:
            return self.melden(datei, knoten)
        werte, aufrufe, modul = set(), 0, datei[:-3]
        if funktion.decorator_list:  # auch von außen aufrufbar
            self.melden(datei, knoten)
        stellen = [a.arg for a in (*felder.posonlyargs, *felder.args)]
        vorgaben = dict(zip(stellen[len(stellen) - len(felder.defaults):], felder.defaults))
        vorgaben.update({a.arg: v for a, v in zip(felder.kwonlyargs, felder.kw_defaults) if v is not None})
        for name, k in self.importe:
            if any((k.module == modul and a.name in (funktion.name, "*")) if isinstance(k, ast.ImportFrom) else (a.name == modul and a.asname) for a in k.names):
                self.melden(name, k)
        for name, k in self.verwendungen.get(funktion.name, ()):
            if isinstance(k, ast.Name):
                gemeint = name == datei
            else:
                gemeint = isinstance(k.value, ast.Name) and k.value.id == modul
            if not gemeint:
                continue
            ruf = self.eltern.get(id(k))
            if not isinstance(ruf, ast.Call) or ruf.func is not k or any(isinstance(a, ast.Starred) for a in ruf.args) or any(
                    w.arg is None for w in ruf.keywords):
                self.melden(name, k)
                continue
            aufrufe += 1
            stelle = stellen.index(knoten.id) if knoten.id in stellen else len(ruf.args)
            wert = ruf.args[stelle] if stelle < len(ruf.args) else next((w.value for w in ruf.keywords if w.arg == knoten.id), None)
            if wert is not None:
                werte |= self.werte(name, wert, gesehen)
            elif knoten.id in vorgaben:
                werte |= self.werte(datei, vorgaben[knoten.id], gesehen)
            else:
                self.melden(name, k)
        return werte if aufrufe else self.melden(datei, knoten)

    def lesen(self):
        typen = set()
        for datei, k in self.importe:
            if isinstance(k, ast.ImportFrom) and k.module == "kern" and any(a.name in ("nachweis", "*") for a in k.names):
                self.melden(datei, k)
        for datei, k in self.verwendungen.get("nachweis", ()):
            ruf = self.eltern.get(id(k))
            if not isinstance(ruf, ast.Call) or ruf.func is not k:
                if isinstance(k, ast.Attribute) and isinstance(k.value, ast.Name) and k.value.id == "kern" or (
                        isinstance(k, ast.Name) and isinstance(k.ctx, ast.Load) and datei == "kern.py"):
                    self.melden(datei, k)  # die Funktion als Wert: Ihre Aufrufe sind nicht zu sehen
                continue
            art = ruf.args[0] if ruf.args else next((w.value for w in ruf.keywords if w.arg == "art"), None)
            typen |= self.werte(datei, art) if art is not None else self.melden(datei, ruf)
        return typen


def _handlungen(baum):
    for knoten in baum.body:
        if isinstance(knoten, ast.Assign) and any(isinstance(z, ast.Name) and z.id == "HANDLUNGEN" for z in knoten.targets):
            try:
                wert = ast.literal_eval(knoten.value)
            except ValueError:
                break
            if isinstance(wert, (tuple, list)) and all(isinstance(h, str) for h in wert):
                return set(wert)
    raise MessregelFehler("handlungen_unlesbar")


def grundmenge(wurzel):
    """{handlungen, kettentypen, unaufgeloest} eines Stands: `dauerauftrag.HANDLUNGEN` und das erste Argument jedes Aufrufs `nachweis(…)` in
    `plattformen/*.py`, ohne Tests. `unaufgeloest` nennt, was nicht sicher als Text aufzulösen ist."""
    ordner = Path(wurzel) / "plattformen"
    try:
        leser = _Kettentypen({p.name: p.read_text(encoding="utf-8") for p in sorted(ordner.glob("*.py"))})
    except (OSError, ValueError, SyntaxError):
        raise MessregelFehler("stand_unlesbar") from None
    if "dauerauftrag.py" not in leser.baeume:
        raise MessregelFehler("handlungen_unlesbar")
    typen = leser.lesen()
    return {"handlungen": _handlungen(leser.baeume["dauerauftrag.py"]), "kettentypen": typen, "unaufgeloest": leser.offen}


def basis_einfrieren(ordner):
    """Der Inhalt von BASIS_DATEI: die Grundmenge der Prüfumgebung auf der Marke BASIS_MARKE mit ihrem Commit."""
    return {"commit": basis_commit_lesen(ordner), **{feld: sorted(menge) for feld, menge in grundmenge(ordner).items()}}


def basis_lesen(datei):
    """Die eingefrorene Grundmenge. Fehlt sie oder ist sie unvollständig, verweigert jeder Abgleich."""
    try:
        roh = Path(datei).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise MessregelFehler("basis_fehlt") from None
    felder = ("handlungen", "kettentypen", "unaufgeloest")
    try:
        daten = json.loads(roh)
        gut = (COMMIT.fullmatch(daten["commit"]) and daten["handlungen"] and daten["kettentypen"]
               and all(isinstance(daten[f], list) and all(isinstance(w, str) and w for w in daten[f]) for f in felder))
    except (ValueError, KeyError, TypeError):
        gut = False
    if not gut:
        raise MessregelFehler("basis_unlesbar")
    return {f: set(daten[f]) for f in felder}


def luecken(stand, basis, eintraege, stellen=()):
    """Was in `stand` gegenüber `basis` neu ist und in keinem Feld `handlung` des Registers als ganzes Wort steht. Eine unaufgelöste Stelle ist nur mit
    ihrer ganzen Kennung `unaufgeloest:<Datei>:<Funktion>:<Ausdruck>#<Prüfsumme>` genannt (R-start2): Ändert sich die umgebende Funktion, ändert sich die
    Prüfsumme, und die Stelle ist wieder offen. R-start3: `stellen` sind ganze Kennungen aus der Liste `unaufgeloest` des Registers; eine Stelle deckt
    dort nur genau ihre eigene Kennung (Gleichheit, kein Teiltext), nie eine Handlung oder einen Kettentyp."""
    texte = [str(e.get("handlung") or "") for e in eintraege]
    genau = set(stellen)

    def genannt(kennung):
        muster = re.compile(rf"(?<![\w.]){re.escape(kennung)}(?![\w]|\.\w)")
        return any(muster.search(t) for t in texte)

    return sorted([f"handlung_fehlt:{h}" for h in stand["handlungen"] - basis["handlungen"] if not genannt(h)]
                  + [f"kettentyp_fehlt:{k}" for k in stand["kettentypen"] - basis["kettentypen"] if not genannt(k)]
                  + [f"unaufgeloest:{u}" for u in stand["unaufgeloest"] - basis["unaufgeloest"]
                     if f"unaufgeloest:{u}" not in genau and not genannt(f"unaufgeloest:{u}")])


_TEST = re.compile(r"(?<![\w/])plattformen/tests/test_\w+\.py(?:::\w+){1,2}")


def register_tests(eintraege, wurzel, positivtests=None):
    """Jeder Eintrag nennt im Feld `widerruf` genau einen Testknoten, den es gibt, und keiner steht zweimal. Mit `positivtests` (Knoten der Widerrufstests) gilt
    1:1 in beiden Richtungen: Jeder steht im Register, und kein Eintrag nennt einen anderen. Ob der Test wirklich einen Widerruf prüft, sagt nur
    diese Liste. Liefert die Verstöße."""
    fehler, gesehen = [], set()
    for nr, eintrag in enumerate(eintraege):
        knoten = _TEST.findall(str(eintrag.get("widerruf") or ""))
        if len(knoten) != 1:
            fehler.append(f"test_anzahl:{nr}:{len(knoten)}")
            continue
        if knoten[0] in gesehen:
            fehler.append(f"test_doppelt:{knoten[0]}")
        gesehen.add(knoten[0])
        datei, *teile = knoten[0].split("::")
        try:
            ebene = ast.parse((Path(wurzel) / datei).read_text(encoding="utf-8")).body
        except (OSError, SyntaxError):
            ebene = []
        for i, teil in enumerate(teile):
            art = (ast.FunctionDef, ast.AsyncFunctionDef) if i == len(teile) - 1 else ast.ClassDef
            treffer = next((k for k in ebene if isinstance(k, art) and k.name == teil), None)
            if treffer is None or (i == len(teile) - 1 and not teil.startswith("test_")):
                fehler.append(f"test_unbekannt:{knoten[0]}")
                break
            ebene = treffer.body
    if positivtests is not None:
        fehler += [f"eintrag_fehlt:{k}" for k in sorted(set(positivtests) - gesehen)]
        fehler += [f"kein_positivtest:{k}" for k in sorted(gesehen - set(positivtests))]
    return fehler


def _yaml_lesen(datei):
    import yaml  # nur hier: Der übrige Teil braucht allein die Standardbibliothek
    try:
        daten = yaml.safe_load(Path(datei).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        raise MessregelFehler("register_unlesbar") from None
    if not isinstance(daten, dict):
        raise MessregelFehler("register_unlesbar")
    return daten


def ausgenommen_fehler(ausgenommen):
    """Z36-k11: Ein Kettentyp ohne widerrufbare Handlung steht als `ausgenommen` mit `handlung` und Pflichtfeld `grund`."""
    return [f"ausgenommen_ohne_{feld}:{nr}" for nr, e in enumerate(ausgenommen) for feld in ("handlung", "grund")
            if not isinstance(e.get(feld), str) or not e[feld].strip()]


UNAUFGELOEST_FELDER = ("stelle", "grund", "quelle")
_STELLE = re.compile(r"unaufgeloest:[^\s:#][^:#]*:[^:#]*:[^#]*#[0-9a-f]{16}")


def unaufgeloest_fehler(liste):
    """R-start3: die Verstöße der Liste `unaufgeloest` und die Kennungen, die sie gültig nennt. Ein Eintrag hat genau die Felder `stelle`, `grund` und
    `quelle` (nicht leer), `stelle` ist eine ganze Kennung `unaufgeloest:<Datei>:<Funktion>:<Ausdruck>#<16 Zeichen Prüfsumme>`. Gedeckt ist damit nur die
    Stelle mit genau dieser Kennung (`luecken`); nach einer Änderung der Funktion ist die Prüfsumme eine andere und die Stelle wieder offen. Liefert
    (fehler, gueltige Kennungen)."""
    fehler, gueltig = [], set()
    for nr, e in enumerate(liste):
        if set(e) != set(UNAUFGELOEST_FELDER):
            fehler.append(f"unaufgeloest_felder:{nr}")
            continue
        leer = [f"unaufgeloest_ohne_{feld}:{nr}" for feld in UNAUFGELOEST_FELDER if not isinstance(e[feld], str) or not e[feld].strip()]
        if leer:
            fehler += leer
            continue
        if not _STELLE.fullmatch(e["stelle"]):
            fehler.append(f"unaufgeloest_form:{nr}")
            continue
        gueltig.add(e["stelle"])
    return fehler, gueltig


def _register(wurzel):
    """Das Register k11-widerruf; die gerechnete Vereinigung der Teile je Story (S-478)."""
    return geteilte_register.pruefen(wurzel)


def register_pruefen(wurzel, positivtests=None, basis=None, eintraege=None, ausgenommen=(), unaufgeloest=()):
    """SV-23, Z36-k11: die Lücken und Verstöße des Registers im Stand `wurzel` gegen die eingefrorene Basis 0.18.0 (leer: vollständig). Ein Eintrag der Liste
    `ausgenommen` (S-477) deckt nur einen Kettentyp, nie eine Handlung aus `dauerauftrag.HANDLUNGEN` und nie eine unaufgelöste Stelle, und nur mit Grund
    (R-start3, E1-d2). Eine unaufgelöste Stelle deckt ein Eintrag in `eintraege`, der sie mit ganzer Kennung samt Prüfsumme in `handlung` nennt
    (R-start2, mit Widerrufstest), oder ein Eintrag der Liste `unaufgeloest` mit genau ihrer Kennung (`unaufgeloest_fehler`, R-start3)."""
    alt = basis_lesen(basis or Path(wurzel) / BASIS_DATEI)
    if eintraege is None:
        daten = _register(wurzel)
        eintraege, ausgenommen, unaufgeloest = daten.get("eintraege"), daten.get("ausgenommen", []), daten.get("unaufgeloest", [])
    for liste in (eintraege, ausgenommen, unaufgeloest):
        if not isinstance(liste, (list, tuple)) or not all(isinstance(e, dict) for e in liste):
            raise MessregelFehler("register_unlesbar")
    stand, fehler = grundmenge(wurzel), ausgenommen_fehler(ausgenommen)
    stellen_fehler, stellen = unaufgeloest_fehler(unaufgeloest)
    offen = luecken(stand, alt, eintraege, stellen)
    if not fehler:
        decken = set(luecken(stand, alt, [*eintraege, *ausgenommen], stellen))
        offen = [x for x in offen if x in decken or not x.startswith("kettentyp_fehlt:")]
    return offen + fehler + stellen_fehler + register_tests(eintraege, wurzel, positivtests)


ENTFAELLT_FELDER = ("grund", "entscheidung", "datum")
ENTFAELLT_ORDNER = ("decisions",)  # R-start2: _quellen/ liegt nur in einer Kopie, nie im Repo


def entfaellt_gueltig(feld, wurzel):
    """E1-c3: Eine Zeile der Mindestliste entfällt nur mit `entfaellt` = {grund, entscheidung, datum}, genau diesen Feldern: `grund` nicht leer,
    `entscheidung` der Pfad einer vorhandenen Datei unter decisions/ im Stand `wurzel` (relativ, ohne Ausweg aus dem Ordner), `datum` ein
    gültiges Datum JJJJ-MM-TT."""
    if not isinstance(feld, dict) or set(feld) != set(ENTFAELLT_FELDER) or not all(isinstance(feld[f], str) and feld[f].strip() for f in ENTFAELLT_FELDER):
        return False
    try:
        datetime.date.fromisoformat(feld["datum"])
    except ValueError:
        return False
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", feld["datum"]):
        return False
    teile = Path(feld["entscheidung"]).parts
    if Path(feld["entscheidung"]).is_absolute() or len(teile) < 2 or teile[0] not in ENTFAELLT_ORDNER or ".." in teile:
        return False
    basis = Path(wurzel).resolve()
    ziel = (basis / feld["entscheidung"]).resolve()
    return ziel.is_relative_to(basis / teile[0]) and ziel.is_file()


def handlungen_pruefen(zeilen, eintraege, wurzel):
    """k11-33, k11-Negativ: die Verstöße der Mindestliste (leer: jede der 33 Handlungen hat genau einen Eintrag im Register k11-widerruf mit einem eigenen,
    vorhandenen Widerrufstest). Die Liste selbst deckt nichts: Ein Eintrag nennt seine Handlung im Feld `handlung` mit `k11-33 Nr. <n>`; nur der Bestand
    vor S-477 steht als `eintrag` (Wortlaut seiner Handlung) an der Zeile. Ohne Eintrag bleibt `widerrufstest_fehlt:<nr>:<art>` mit der Art des Fehlens aus
    `offen`; an einer gedeckten Zeile zählt `offen` nicht mehr, so ändert eine Story nur ihren Teil des Registers. E1-c3: Eine Zeile mit vollständigem Feld
    `entfaellt` (`entfaellt_gueltig`, ohne `offen` und ohne Eintrag) ist kein Verstoß und zählt weiter als eine der 33; ein unvollständiges Feld ist
    `entfaellt_unvollstaendig:<nr>`, und die Zeile bleibt Pflicht."""
    for liste in (zeilen, eintraege):
        if not isinstance(liste, list) or not all(isinstance(z, dict) for z in liste):
            raise MessregelFehler("register_unlesbar")
    fehler = [] if [z.get("nr") for z in zeilen] == list(range(1, HANDLUNGEN_ZAHL + 1)) else [f"handlungen_nicht_genau_1_bis_{HANDLUNGEN_ZAHL}"]
    deckt = {}
    for e in eintraege:
        nummern = [int(n) for n in _NUMMER.findall(str(e.get("handlung") or ""))]
        nummern += [z.get("nr") for z in zeilen if z.get("eintrag") and z["eintrag"] == e.get("handlung")]
        if len(nummern) > 1:
            fehler.append(f"eintrag_mehrere_nummern:{','.join(map(str, nummern))}")
        for nr in nummern:
            if nr in deckt:
                fehler.append(f"nummer_doppelt:{nr}")
            elif nr not in [z.get("nr") for z in zeilen]:
                fehler.append(f"nummer_unbekannt:{nr}")
            deckt[nr] = e
    namen = set()
    for z in zeilen:
        nr, name, offen = z.get("nr"), z.get("handlung"), z.get("offen")
        if not isinstance(name, str) or not name.strip() or name in namen:
            fehler.append(f"handlung_ungueltig:{nr}")
        else:
            namen.add(name)
        if "entfaellt" in z:  # E1-c3: entfallen nur mit vollständigem Feld, nie zugleich gedeckt oder offen; sonst bleibt die Zeile Pflicht
            if not entfaellt_gueltig(z["entfaellt"], wurzel):
                fehler.append(f"entfaellt_unvollstaendig:{nr}")
            elif nr in deckt:
                fehler.append(f"entfaellt_und_gedeckt:{nr}")
            elif offen is not None:
                fehler.append(f"entfaellt_und_offen:{nr}")
            else:
                continue
        if nr in deckt:
            continue
        gut = isinstance(offen, dict) and offen.get("art") in OFFEN_ARTEN and isinstance(offen.get("grund"), str) and offen["grund"].strip()
        fehler.append(f"widerrufstest_fehlt:{nr}:{offen['art']}" if gut else f"offen_ohne_grund:{nr}")
    return fehler + register_tests([deckt[nr] for nr in sorted(deckt)], wurzel)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    teile = p.add_subparsers(dest="befehl", required=True)
    for name, felder in (("basiswert", ("liste", "arten", "junit", "basis-repo", "repo")),
                         ("festhalten", ("messungen", "repo", "kriterium", "junit", "liste")),
                         ("festhalten-aus-messlauf", ("messungen", "repo", "kriterium", "junit", "liste", "datenbank", "messlauf")),
                         ("widerrufen", ("messungen", "repo")), ("gueltige", ("messungen", "repo")), ("endstand", ("messungen", "repo", "kriterien")),
                         ("grundmenge", ("basis-repo",)), ("register", ("repo", "positivtests")), ("handlungen", ("repo",)),
                         ("reihenfolge", ("eingabe",))):
        t = teile.add_parser(name)
        for feld in felder:
            t.add_argument(f"--{feld}", required=feld != "datenbank")  # ohne --datenbank: die der eigenen Firma
        if name in ("gueltige", "endstand"):
            t.add_argument("--nur-messlauf", action="store_true")
    a = p.parse_args(argv)
    try:
        if a.befehl == "basiswert":
            antwort = basiswert_messen(Path(a.liste).read_text(encoding="utf-8"), Path(a.arten).read_text(encoding="utf-8"), Path(a.junit).read_bytes(),
                                       a.basis_repo, a.repo)
        elif a.befehl == "festhalten":  # S-532: eine Messung gibt es nur aus dem Messlauf der eigenen Firma
            raise MessregelFehler("festhalten_ohne_messlauf")
        elif a.befehl == "festhalten-aus-messlauf":
            antwort = festhalten_aus_messlauf(a.messungen, a.repo, a.kriterium, Path(a.junit).read_bytes(), Path(a.liste).read_text(encoding="utf-8"),
                                              a.datenbank, a.messlauf)
        elif a.befehl == "gueltige":
            antwort = gueltige(a.messungen, a.repo, a.nur_messlauf)
        elif a.befehl == "endstand":
            antwort = endstand_pruefen(a.messungen, a.repo, [k.strip() for k in a.kriterien.split(",") if k.strip()], a.nur_messlauf)
        elif a.befehl == "grundmenge":
            antwort = basis_einfrieren(a.basis_repo)
        elif a.befehl == "register":
            liste = [knoten for knoten, _ in auswertung.liste_lesen(Path(a.positivtests).read_text(encoding="utf-8"))]
            if not liste:
                raise MessregelFehler("liste_leer")
            antwort = register_pruefen(a.repo, liste)
        elif a.befehl == "handlungen":
            antwort = handlungen_pruefen(_yaml_lesen(Path(a.repo) / HANDLUNGEN_DATEI).get("handlungen"), _register(a.repo)["eintraege"], a.repo)
        elif a.befehl == "reihenfolge":
            eingabe = json.loads(Path(a.eingabe).read_text(encoding="utf-8"))
            if not isinstance(eingabe, dict) or set(eingabe) != {"kriterien", "wellen", "ereignisse"}:
                raise MessregelFehler("eingabe_ungueltig")
            try:
                antwort = reihenfolge_pruefen(**eingabe)
            except TypeError:
                raise MessregelFehler("eingabe_ungueltig") from None
        else:
            antwort = widerrufen(a.messungen, a.repo)
    except (ValueError, OSError, auswertung.ET.ParseError) as fehler:
        print(f"REFUSED {fehler}", file=sys.stderr)
        return 1
    sys.stdout.write(auswertung.ausgabe_text(antwort))
    if a.befehl == "reihenfolge":
        return int(antwort["ergebnis"] != "erfuellt")
    return int(a.befehl in ("register", "handlungen", "endstand") and bool(antwort))


if __name__ == "__main__":
    sys.exit(main())
