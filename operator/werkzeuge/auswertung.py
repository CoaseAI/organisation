#!/usr/bin/env python3
"""Auswertungsskript (S-398, SV-07; Begriffe in operator/werkzeuge/glossar.md).

Eingabe: eine JUnit-XML (pytest --junitxml), eine Pflichttestliste kN (je Zeile eine pytest-Knoten-ID) und eine Commit-Kennung.
Ausgabe: JSON mit kriterium, commit, ergebnis (erfuellt | nicht_erfuellt), grund, sha256_junit, sha256_liste und den Zählern.

Regel für erfuellt (M-2): Die gesammelten Tests der JUnit-XML umfassen die ganze Pflichttestliste, jeder Pflichttest ist bestanden,
fehlgeschlagen, übersprungen, xfail, xpass und abgewählt sind je 0. Sonst nicht_erfuellt mit Grund fehlt:<id>, rot:<id>,
uebersprungen:<id>, xfail:<id>, xpass:<id>.

M-4 Uhr: Ein Pflichttest mit Zeitbedingung trägt in der Liste die Marke ` zeit` hinter der Knoten-ID. Er muss in der JUnit-XML die
Eigenschaft `uhr` mit Wert `ja` tragen (die Fixture `uhr` setzt sie mit record_property("uhr", "ja")); sonst Grund wanduhr:<id>.

M-5: `ausgabe_pruefen` erklärt eine Ausgabe für ungültig, deren Commit nicht der des Aufrufs ist oder deren sha256_junit nicht zur
JUnit-XML passt. Die Ausgabe ist deterministisch (sortierte Schlüssel, sortierte Gründe), zwei Aufrufe mit gleicher Eingabe sind byte-gleich.

Nur Standardbibliothek; kein Netz, keine Eingabe von Hand: Das Ergebnis entsteht nur hier (Z36-was-Messung).
"""
import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET

MARKE_ZEIT = "zeit"


def _sha256(daten):
    return hashlib.sha256(daten).hexdigest()


def liste_lesen(text):
    """Pflichttestliste: je Zeile `<knoten-id>` oder `<knoten-id> zeit`; leere Zeilen und # Kommentare zählen nicht."""
    eintraege = []
    for zeile in text.splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#"):
            continue
        teile = zeile.split()
        if len(teile) > 2 or (len(teile) == 2 and teile[1] != MARKE_ZEIT):
            raise ValueError(f"liste_zeile_ungueltig:{zeile}")
        eintraege.append((teile[0], len(teile) == 2))
    return eintraege


def knoten_zu_junit(knoten_id):
    """pytest-Knoten-ID -> (classname, name) wie in pytest --junitxml (Datei ohne .py, / zu ., Klassen mit .)."""
    teile = knoten_id.split("::")
    if len(teile) < 2 or not teile[0].endswith(".py"):
        raise ValueError(f"knoten_ungueltig:{knoten_id}")
    modul = teile[0][:-3].replace("/", ".")
    return ".".join([modul] + teile[1:-1]), teile[-1]


def junit_lesen(daten):
    """JUnit-XML -> {(classname, name): {"status": ..., "uhr": bool}}."""
    wurzel = ET.fromstring(daten)
    faelle = {}
    for fall in wurzel.iter("testcase"):
        status = "bestanden"
        for kind in fall:
            if kind.tag in ("failure", "error"):
                status = "rot"
            elif kind.tag == "skipped":
                status = "xfail" if (kind.get("type") or "") == "pytest.xfail" else "uebersprungen"
        uhr = any(p.get("name") == "uhr" and p.get("value") == "ja" for p in fall.iter("property"))
        props_xpass = any(p.get("name") == "xpass" for p in fall.iter("property"))
        if props_xpass and status == "bestanden":
            status = "xpass"
        faelle[(fall.get("classname") or "", fall.get("name") or "")] = {"status": status, "uhr": uhr}
    return faelle


def auswerten(kriterium, junit_daten, liste_text, commit):
    """Kern der Auswertung; gibt ein dict zurück (siehe Modulkopf)."""
    faelle = junit_lesen(junit_daten)
    liste = liste_lesen(liste_text)
    zaehler = {"pflicht": len(liste), "bestanden": 0, "fehlt": 0, "rot": 0, "uebersprungen": 0, "xfail": 0, "xpass": 0, "wanduhr": 0,
               "gesammelt": len(faelle)}
    grund = []
    for knoten_id, zeitbedingt in liste:
        fall = faelle.get(knoten_zu_junit(knoten_id))
        if fall is None:
            zaehler["fehlt"] += 1  # nicht gesammelt oder abgewählt
            grund.append(f"fehlt:{knoten_id}")
            continue
        if fall["status"] != "bestanden":
            zaehler[fall["status"]] += 1
            grund.append(f"{fall['status']}:{knoten_id}")
            continue
        if zeitbedingt and not fall["uhr"]:
            zaehler["wanduhr"] += 1
            grund.append(f"wanduhr:{knoten_id}")
            continue
        zaehler["bestanden"] += 1
    if not liste:
        grund.append("liste_leer")
    return {
        "kriterium": kriterium,
        "commit": commit,
        "ergebnis": "nicht_erfuellt" if grund else "erfuellt",
        "grund": sorted(grund),
        "sha256_junit": _sha256(junit_daten),
        "sha256_liste": _sha256(liste_text.encode("utf-8")),
        "zaehler": zaehler,
    }


def ausgabe_text(ergebnis):
    """Deterministische Form der Ausgabe."""
    return json.dumps(ergebnis, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


class PflichttestlisteFehler(ValueError):
    """Benannter Fehler beim Bilden der Pflichttestliste (Q-Begriff-Pflichttest)."""


def pflichttestliste_bilden(kn, tests_in_kn, story_kriterien):
    """Pflichttestliste kN (M-2): Vereinigung der Testnamen aller Story-Kriterien mit kN in `traegt` und der in kN selbst genannten Tests.
    story_kriterien: Liste von dicts mit `story`, `schluessel`, `traegt` (Liste) und `tests` (Liste). Fehlt einem Träger von kN der Testname,
    scheitert die Bildung mit PflichttestlisteFehler."""
    ids = set(tests_in_kn or [])
    for k in story_kriterien:
        if kn not in (k.get("traegt") or []):
            continue
        tests = [t for t in (k.get("tests") or []) if t and t.strip()]
        if not tests:
            raise PflichttestlisteFehler(f"testname_fehlt:{k.get('story')}:{k.get('schluessel')}")
        ids.update(tests)
    return sorted(ids)


def ausgabe_pruefen(ausgabe, commit, junit_daten):
    """M-5: Liste der Gründe, warum eine Ausgabe ungültig ist (leer: gültig)."""
    fehler = []
    if ausgabe.get("commit") != commit:
        fehler.append("commit_abweichend")
    if ausgabe.get("sha256_junit") != _sha256(junit_daten):
        fehler.append("junit_sha256_abweichend")
    return fehler


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--kriterium", required=True)
    p.add_argument("--junit", required=True)
    p.add_argument("--liste", required=True)
    p.add_argument("--commit", required=True)
    a = p.parse_args(argv)
    with open(a.junit, "rb") as f:
        junit = f.read()
    with open(a.liste, encoding="utf-8") as f:
        liste = f.read()
    sys.stdout.write(ausgabe_text(auswerten(a.kriterium, junit, liste, a.commit)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
