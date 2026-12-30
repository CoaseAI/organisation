"""Testhilfe: eine kleine Firma mit temporärem COASE_HOME und modell.json. Kein Netz, kein claude-Programm."""
import contextvars
import functools
import itertools
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from datetime import timedelta
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

PLATTFORMEN_ORDNER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLATTFORMEN_ORDNER))

import kern

# S-378 (Weg b): Jede Beobachtung wird zusätzlich je Testmodul aufgezeichnet (AKTUELL setzt `FirmaTest.setUp`), damit die Abdeckung je Suite greift,
# unabhängig davon, welche Suite welche Dateien lief (`abdeckung_suite.py`).
AKTUELL = [""]
BEOBACHTET_JE_MODUL = {}  # Testmodul → {(Werkzeug, Status)}
BEOBACHTET_ARGUMENTE_JE_MODUL = {}  # Testmodul → {(Werkzeug, Status, Argument mit Wert)}
BEOBACHTET = set()


def _beobachten(name, status):
    BEOBACHTET.add((name, status))
    BEOBACHTET_JE_MODUL.setdefault(AKTUELL[0], set()).add((name, status))


kern.BEOBACHTER = _beobachten
BEOBACHTET_ARGUMENTE = set()  # (Werkzeug, Status, Argument mit Wert), Eintrag 039


def _beobachten_argumente(name, status, argumente):
    neu = {(name, status, a) for a in argumente}
    BEOBACHTET_ARGUMENTE.update(neu)
    BEOBACHTET_ARGUMENTE_JE_MODUL.setdefault(AKTUELL[0], set()).update(neu)


kern.BEOBACHTER_ARGUMENTE = _beobachten_argumente
NACHWEIS_STELLEN = {}  # (Modul, Funktion) → Lücken der Auskunft je gesehener Zeile (0.14.0, `test_zz_abdeckung_k`)
NACHWEIS_ZEILEN = set()  # (Modul, Zeile im Quelltext), an der ein Aufruf von `kern.nachweis` lief
NACHWEIS_ZEILEN_JE_MODUL = {}  # Testmodul → {(Modul, Zeile)}
NACHWEIS_STELLEN_JE_MODUL = {}  # Testmodul → {(Modul, Funktion): Lücken}


def _nachweis_beobachten(modul, funktion, zeile, eintrag):
    import nachweis
    luecken = nachweis.auskunft_luecken(eintrag)
    NACHWEIS_STELLEN.setdefault((modul, funktion), set()).update(f"{eintrag['art']}: {l}" for l in luecken)
    NACHWEIS_ZEILEN.add((modul, zeile))
    NACHWEIS_ZEILEN_JE_MODUL.setdefault(AKTUELL[0], set()).add((modul, zeile))  # S-378: je Testmodul, für die Abdeckung je Suite
    NACHWEIS_STELLEN_JE_MODUL.setdefault(AKTUELL[0], {}).setdefault((modul, funktion), set()).update(f"{eintrag['art']}: {l}" for l in luecken)


kern.BEOBACHTER_NACHWEIS = _nachweis_beobachten


# S-426 (A-k25, T-102): Übergabe der Beobachtungen zwischen den Prozessen der parallelen Suite (`parallel_suite.py`). Jeder Prozess gibt aus, was er gesehen hat;
# der Prozess `zuletzt` (Abdeckung, test_zz_*) lädt das aller anderen, je Testmodul und in die Gesamtmengen.
def beobachtungen_ausgeben():
    return {"status": {m: sorted(map(list, v)) for m, v in BEOBACHTET_JE_MODUL.items()},
            "argument": {m: sorted(map(list, v)) for m, v in BEOBACHTET_ARGUMENTE_JE_MODUL.items()},
            "zeilen": {m: sorted(map(list, v)) for m, v in NACHWEIS_ZEILEN_JE_MODUL.items()},
            "luecken": {m: [[*k, sorted(l)] for k, l in sorted(v.items())] for m, v in NACHWEIS_STELLEN_JE_MODUL.items()}}


def beobachtungen_laden(daten):
    for ziel, gesamt, art in ((BEOBACHTET_JE_MODUL, BEOBACHTET, "status"), (BEOBACHTET_ARGUMENTE_JE_MODUL, BEOBACHTET_ARGUMENTE, "argument"),
                              (NACHWEIS_ZEILEN_JE_MODUL, NACHWEIS_ZEILEN, "zeilen")):
        for modul, eintraege in daten[art].items():
            menge = {tuple(e) for e in eintraege}
            ziel.setdefault(modul, set()).update(menge)
            gesamt.update(menge)
    for modul, eintraege in daten["luecken"].items():
        for datei, funktion, luecken in eintraege:
            NACHWEIS_STELLEN_JE_MODUL.setdefault(modul, {}).setdefault((datei, funktion), set()).update(luecken)
            NACHWEIS_STELLEN.setdefault((datei, funktion), set()).update(luecken)


def _bp(kennung, werkzeuge, ketten, modell="claude-sonnet-5-6", **rest):
    return {"id": kennung, "version": "0.1", "werkzeuge": werkzeuge, "chain_links": ketten, "modell": modell, "zweck": f"Zweck {kennung}.",
            "autonom": rest.get("autonom", []), "freigabe": rest.get("freigabe", []), "tabu": rest.get("tabu", []),
            "faehigkeiten": rest.get("faehigkeiten", []), **({"leitstand_verben": rest["leitstand_verben"]} if "leitstand_verben" in rest else {})}


def _agent(kennung, blueprint, kette, team=None, unit=None):
    return {"id": kennung, "blueprint": f"{blueprint}@0.1", "team": team, "unit": unit, "chain_link": kette, "status": "draft",
            "mandate": "mandates/team-muster.md@0.1", "profil": {"rolle": "Testrolle", "verortung": f"{unit}/{team}/{kette}"}}


LEITSTAND = ["retry", "reroute", "accept.until", "resolve.evidence", "fix.request", "restrict", "escalate.gruender"]
# 0.15.0, Baustein a (A3): Kopie der Tabelle `arbeit` aus model/platforms.yaml ohne `grund`. Die Quelle bleibt die YAML-Datei; test_modell_je_art.TabelleImTestmodell
# vergleicht beide, damit das Testmodell nicht von ihr abweicht.
_SONNET, _OPUS = "claude-sonnet-5-6", "claude-opus-5-6"
ARBEIT = ([{"id": a, "regel": "code"} for a in ("sitzung", "prueflauf", "integration", "einarbeiten", "zustimmungslauf", "messlauf")]
          + [{"id": a, "regel": "hoechstens", "modell": _SONNET} for a in ("eingang", "sitzung_beitrag", "team_pruefung", "abnahme", "planung_team",
                                                                           "planung_nachplanen", "nachbestellung", "feature_leer_tpo", "systemblick", "retro", "stichtag")]
          + [{"id": a, "regel": "fest", "modell": _OPUS} for a in ("aussen_pruefung", "fachreview", "feature_abnahme", "go_pruefung")]
          + [{"id": "umsetzung", "regel": "bau"}]  # S-420
          + [{"id": a, "regel": "rolle"} for a in ("eingang_stab", "planung_einheit", "planung_korrektur", "planung_vorlage", "feature_leer_epo",
                                                    "zielblick", "adhoc", "p2_beitrag", "planpruefer_bericht", "auftrag")])  # zielblick: 0.16.6, OPL-51 (E-3); planpruefer_bericht: S-485
# S-418: Kopie der Tabelle `wecken` ohne `wann`; test_weckregeln.TabelleImRepo vergleicht sie mit model/platforms.yaml.
WECKEN = ([{"id": i, "wer": w, "weckt": True} for i, w in (
    ("sitzung", "teilnehmer"), ("planung_einheit", "e_po"), ("planung_korrektur", "e_po"), ("planung_team", "t_po"), ("planung_nachplanen", "t_po"),
    ("planung_vorlage", "stab"), ("nachbestellung", "bestellter_t_po"), ("feature_abnahme", "e_po"), ("umsetzung", "freier_t_ut"),
    ("umsetzung_weiter", "claim_inhaber"), ("fachreview", "fachpruefer"), ("team_pruefung", "t_am"), ("aussen_pruefung", "pruefzelle"), ("abnahme", "t_po"),
    ("stichtag", "entscheider"), ("go_pruefung", "stab"), ("systemblick", "e_am"), ("zielblick", "e_po"), ("retry", "lauf_agent"),
    ("p2_beitrag", "beitragender"), ("planpruefer_bericht", "planpruefer"))]  # S-485: ohne Schalter des Gründers entsteht keine Arbeit
    + [{"id": "adhoc", "wer": "empfaenger", "weckt": True}]  # S-869 (Z-44, Werte-Termin 19.12.2026, SW-36): an ausgeliefert
    + [{"id": "feature_leer_tpo", "wer": "t_po", "weckt": True, "ab_durchgang": 1}, {"id": "feature_leer_epo", "wer": "e_po", "weckt": True, "ab_durchgang": 3}]
    + [{"id": i, "wer": "empfaenger", "weckt": True, "decken": ["auto"]} for i in ("eingang", "eingang_stab")])
for _z in WECKEN:  # S-461: die Weckbremse an den Zeilen, die an einer Story wecken
    if _z["id"] in ("umsetzung", "umsetzung_weiter", "fachreview", "team_pruefung", "aussen_pruefung", "abnahme", "retry"):
        _z["bremse"] = {"hoechstens": 3, "fenster_minuten": 30}
    if _z["id"] == "eingang":  # O165c (k4): die Ausnahme „Auftrags-Code von oben“ wie in model/platforms.yaml
        _z["auftrag_von_oben"] = {"decken": ["auto", "ask"], "wege": ["e_po_an_t_po", "t_po_an_t_ut"]}
# S-420: Kopien von `modellwahl` und `subagenten` ohne `grund`, verglichen in test_modellwahl.TabelleImTestmodell.
MODELLWAHL = {"mittel": _SONNET, "stark": _OPUS, "vertrauensbasis": ["security", "security-org"], "ausnahmen": []}
SUBAGENTEN = [{"typ": t} for t in ("general-purpose", "Explore", "Plan")]
# S-445: Kopie der Tabelle `messakteure`; test_mandat_verben.TabelleImTestmodell vergleicht sie mit model/platforms.yaml.
MESSAKTEURE = [{"wer": w, "ort": o, "werkzeuge": list(z)} for w, o, *z in (
    ("T-UT", "bericht", "bericht_abgeben"), ("T-AM", "team_notiz", "team_pruefung"), ("Prüfzelle", "aussen_notiz", "aussen_pruefung"),
    ("T-PO", "abnahmenotiz", "abnehmen"), ("Plattform", "prueflauf", "prueflauf"), ("Gruender", "aussenschritt", "aussen.abschliessen"),
    ("Architekt", "aussenschritt", "aussen.abschliessen", "kriterium.ergebnis"))]


def kleines_modell():
    agenten = [
        _agent("stabs-agent", "stabs-agent", "DEC", unit="stabs"),
        _agent("unternehmensarchitekt", "unternehmensarchitekt", "ARCH", unit="architekt"),
        _agent("einheit-a-po", "einheit-po", "K2", unit="A"),
        _agent("einheit-a-teamcoach", "einheit-teamcoach", "K5A", unit="A"),
        _agent("einheit-a-repair", "reparatur-agent", "K4", unit="A"),
        _agent("a1-po", "team-po", "K2", "A1", "A"),
        _agent("a1-teamcoach", "team-teamcoach", "K5A", "A1", "A"),
        _agent("a1-autor-1", "spec-autor", "K4", "A1", "A"),
        _agent("a1-autor-2", "spec-autor", "K4", "A1", "A"),
        _agent("qs-pruefer-1", "pruefer", "K5", unit="pruefzelle"),
        _agent("q5-pruefer-1", "abnahmepruefer", "GRE", "Q5", "Q"),
        _agent("fehlerinjektion-1", "fehlerinjektion", "INJ", unit="fehlerinjektion"),
        _agent("einheit-q-po", "einheit-po", "K2", unit="Q"),
        _agent("einheit-q-teamcoach", "einheit-teamcoach", "K5A", unit="Q"),
        _agent("q1-po", "team-po", "K2", "Q1", "Q"),
        _agent("q1-teamcoach", "team-teamcoach", "K5A", "Q1", "Q"),
        _agent("q1-controller-1", "controller", "K4", "Q1", "Q"),
        _agent("q2-po", "team-po", "K2", "Q2", "Q"),
        _agent("q2-teamcoach", "team-teamcoach", "K5A", "Q2", "Q"),
        _agent("q2-referent-1", "governance-referent", "K4", "Q2", "Q"),
    ]
    return {
        "organisation": {"id": "coaseai", "version": "0.3.0"},
        "codes": [
            {"id": "auftrag_an", "decke": "auto", "beziehung": "system, line, team"},
            {"id": "info.share", "decke": "auto"},
            {"id": "info.gruender.entscheidung", "decke": "auto", "beziehung": "system"},
            {"id": "info.gruender.eingriff", "decke": "auto", "beziehung": "system"},  # S-670
            {"id": "info.gruender.tag", "decke": "auto", "beziehung": "system"},  # S-663
            {"id": "info.system.notice", "decke": "auto", "beziehung": "system"},
            {"id": "delegate.task.done", "decke": "auto"},
            {"id": "meeting.schedule.internal", "decke": "auto"},
            {"id": "meeting.reschedule", "decke": "auto"},
            {"id": "task.misdirected", "decke": "auto"},
            {"id": "info.request.clarification", "decke": "ask"},
            {"id": "escalation.raise", "decke": "ask"},
            {"id": "decision.request.option", "decke": "decke"},
            {"id": "incident.report.first", "decke": "decke"},
            # S-469 (A4): Codes, die die Plattform über systemnachricht und mitteilung sendet und die Tests dort nutzen; Decke und Beziehung wie in model/codes.yaml.
            # Seit S-469 verweigern beide Wege einen Code, der hier fehlt (`code_unbekannt`).
            {"id": "meeting.contribute", "decke": "auto", "beziehung": "team"},
            {"id": "service.issue.report", "decke": "ask", "beziehung": "service"},
            {"id": "task.reminder.followup", "decke": "auto", "beziehung": "alle"},
            {"id": "task.deliverable.request", "decke": "ask", "beziehung": "functional, line"},
        ],
        "agents": agenten,
        "blueprints": [
            _bp("stabs-agent", "stab", ["DEC"], "claude-opus-5-6", autonom=["report.compile", "approval.collect"], tabu=["mandate.change.self"]),
            _bp("unternehmensarchitekt", "architekt", ["ARCH"], "claude-opus-5-6", autonom=["model.read", "draft.mandate", "linter.run"], tabu=["qa.holdout.read"]),
            _bp("einheit-po", "fuehrung", ["K2", "K6"], "claude-opus-5-6", autonom=["info.share", "plan.contribution.request"], freigabe=["plan.budget.submit"], leitstand_verben=LEITSTAND),
            _bp("einheit-teamcoach", "fuehrung", ["K5A"], "claude-opus-5-6", autonom=["fix.propose"], leitstand_verben=LEITSTAND),
            _bp("reparatur-agent", "umsetzung_code", ["K4"]),
            _bp("team-po", "fuehrung", ["K2", "K6"], autonom=["backlog.item.propose"]),
            _bp("team-teamcoach", "pruefung_team", ["K5A"]),
            _bp("spec-autor", "umsetzung_text", ["K3", "K4"], autonom=["delegate.task.claim"], faehigkeiten=["cap.spec.write"], tabu=["qa.holdout.read"]),
            _bp("pruefer", "pruefung_aussen", ["K5"], "claude-opus-5-6", autonom=["finding.create", "qa.holdout.read"]),
            _bp("abnahmepruefer", "pruefung_aussen", ["GRE"]),
            _bp("fehlerinjektion", "pruefung_aussen", ["INJ"]),
            _bp("controller", "umsetzung_text", ["K3", "K4"]),
            _bp("governance-referent", "umsetzung_text", ["K3", "K4"]),
        ],
        "teams": [
            {"id": "A1", "unit": "A", "po_agent": "a1-po", "teamcoach_agent": "a1-teamcoach", "umsetzung": ["a1-autor-1", "a1-autor-2"]},
            {"id": "Q1", "unit": "Q", "po_agent": "q1-po", "teamcoach_agent": "q1-teamcoach", "umsetzung": ["q1-controller-1"]},
            {"id": "Q2", "unit": "Q", "po_agent": "q2-po", "teamcoach_agent": "q2-teamcoach", "umsetzung": ["q2-referent-1"]},
            {"id": "Q5", "unit": "Q", "po_agent": "q1-po", "teamcoach_agent": "q1-teamcoach", "umsetzung": ["q5-pruefer-1"]},
        ],
        "units": [
            {"id": "A", "teams": ["A1"], "tandem": {"po_agent": "einheit-a-po", "teamcoach_agent": "einheit-a-teamcoach"}},
            {"id": "Q", "teams": ["Q1", "Q2", "Q5"], "tandem": {"po_agent": "einheit-q-po", "teamcoach_agent": "einheit-q-teamcoach"}},
        ],
        "platforms": {
            "modelle_gepinnt": ["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"],
            "merge_queue": {"reservierung_frist_s": 14400, "reservierung_kurz_s": 3600},  # S-704, S-1397
            "arbeit": [dict(zeile) for zeile in ARBEIT],  # 0.15.0 (A3)
            "wecken": [dict(zeile) for zeile in WECKEN],  # S-418
            "modellwahl": json.loads(json.dumps(MODELLWAHL)),  # S-420
            "subagenten": [dict(zeile) for zeile in SUBAGENTEN],
            "messakteure": json.loads(json.dumps(MESSAKTEURE)),  # S-445
            "pruefungen": [  # Eintrag 039
                {"id": "unittest", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "tests"], "zeitlimit_s": 60},
                {"id": "ruff", "art": "linter", "befehl": ["python3", "-m", "ruff", "check", "."], "zeitlimit_s": 60},
            ],
        },
        "policies": {
            "unvereinbarkeiten": {
                "reserved_names": ["qa.holdout.read", "sign.document.legal", "people.case.*", "mandate.change.self"],
                "reserved_names_except": {"qa.holdout.read": ["K5"]},
                "policies": [{"id": "UV2", "rechte_verboten_fuer": {"K4": ["qa.holdout.read"]}}],
            },
            "unumstoesslich": {"regeln": [{"id": "U-TEST", "regel": "Kein Cashout ohne Freigabe", "status": "gilt"}]},
        },
    }


RAHMEN = {
    "status": "vorschlag",
    "gilt_fuer": "stabs-agent",
    "verben": [
        {"id": "retry", "wirkung": "Auftrag erneut ausführen", "grenze": "höchstens 3 je Auftragskette; nicht nach einem Einwand wegen Sicherheit"},
        {"id": "reroute", "wirkung": "Auftrag an ein anderes Team", "grenze": "innerhalb der Unternehmensziele; nie nach außen"},
        {"id": "reprioritize", "wirkung": "Reihenfolge auf dem Bus ändern", "grenze": "Sicherheits- und Fix-Aufträge nie nach hinten"},
        {"id": "defer", "wirkung": "Auftrag zurückstellen", "grenze": "höchstens 6 je Kette; es muss feststehen, wann er wieder aufgenommen wird: Zeitpunkt oder freigabe:<A-n>, beide ohne Obergrenze, oder ein beschriebener Anlass mit Frist; Frist höchstens 30 Tage"},
        {"id": "accept.until", "wirkung": "Abweichung befristet akzeptieren", "grenze": "1 bis 30 Tage; nie Sicherheit, nie L1 oder L2, nie R3"},
        {"id": "resolve.evidence", "wirkung": "offenes Item schließen", "grenze": "nur mit Nachweis eines späteren sauberen Laufs; nie Sicherheit, nie L1 oder L2"},
        {"id": "fix.request", "wirkung": "Lehre ins Fix-Register", "grenze": "Akteur Pflicht"},
        {"id": "restrict", "wirkung": "Team oder Lauf pausieren", "grenze": "immer zulässig; Aufhebung nur durch Gruender oder das Sparring"},
        {"id": "repair.request", "wirkung": "Reparatur-Agent beauftragen", "grenze": "höchstens 2 je Lauf"},
        {"id": "escalate.gruender", "wirkung": "Fall an Gruender und das Sparring", "grenze": "Pflicht bei L1 und L2"},
        {"id": "escalate.architect", "wirkung": "Fall an den Architekten", "grenze": "nur wenn ein Verb fehlt, eine Grenze nicht passt oder das Gerüst betroffen ist"},
        {"id": "inform", "wirkung": "Eintrag für das Dashboard", "grenze": "immer zulässig"},
    ],
}


_AUFRUF_NUMMER = itertools.count(1)


def aufruf_anmelden(plattform, name, umgebung=None, teil=""):
    """Testnaht für `tools/call` (0.14.0, K3): legt die Zuordnung ab, die sonst der PreToolUse-Hook schreibt (`detail.aufruf_ablegen`), für den Agenten aus
    `umgebung` (Standard: die laufende), und liefert das `_meta` für die Anfrage. Nur im Prozess des Tests, nie ein Schalter oder eine Umgebungsvariable:
    Ohne diese Zuordnung verweigert der Server `aufruf_unbekannt`. Ohne Agenten in der Umgebung entsteht keine; dort verweigert er `identitaet_fehlt`."""
    import detail
    kennung = f"toolu_test{next(_AUFRUF_NUMMER):08d}"
    with mock.patch.dict(os.environ, dict(os.environ) if umgebung is None else umgebung, clear=True), kern.im_kontext(None):
        if kern.agent_aus_umgebung():
            detail.aufruf_ablegen(kennung, f"mcp__{plattform}__{name}", teil=teil)
    return {detail.META_SCHLUESSEL: kennung}


def lose_objekte(repo, anzahl=64, fach="17", git_env=None):
    """Patch 0.16.7, W2: macht in `repo` die Auto-Wartung fällig, mit `anzahl` gültigen, unerreichbaren Blobs in `.git/objects/<fach>/`, älter als jede Frist.
    gc schätzt die Zahl loser Objekte an diesem einen Ordner; erst ältere Einträge fragen `gc.recentObjectsHook`. Vor 0.16.7 standen hier leere Dateien.
    Mit git 2.53 (Homebrew) lief der Hook trotzdem, git 2.54 (Apple Git-157, /usr/bin/git, erstes git unter `env -i PATH=…:/usr/bin:/bin`) wartet mit dem
    geometrischen Repack samt Cruft-Pack, liest die leeren Dateien, bricht mit „object file … is empty“ ab und fragt den Hook nie: Die Gegenproben in
    test_git_konfiguration.AutoWartung und test_integration (Abgleich) waren dort rot. Gültige Objekte lassen beide Versionen bis zum Hook kommen."""
    import hashlib
    import subprocess
    import zlib
    format_ = subprocess.run(["git", "-C", str(repo), "rev-parse", "--show-object-format"], capture_output=True, text=True, check=True,
                             env=git_env, stdin=subprocess.DEVNULL).stdout.strip() or "sha1"
    ordner = Path(repo) / ".git" / "objects" / fach
    ordner.mkdir(parents=True, exist_ok=True)
    gefunden, nummer = 0, 0
    while gefunden < anzahl:
        daten = f"lose {nummer}\n".encode()
        nummer += 1
        roh = b"blob %d\0" % len(daten) + daten
        name = hashlib.new(format_, roh).hexdigest()
        if not name.startswith(fach):
            continue
        datei = ordner / name[len(fach):]
        datei.write_bytes(zlib.compress(roh))
        os.utime(datei, (946681200, 946681200))  # 1.1.2000: älter als die Frist, erst dann fragt gc den Hook
        gefunden += 1
    return ordner


def linter(*argumente):
    """S-683: Ein Lauf des Modell-Linters im Prozess, frisch importiert; Ergebnis wie beim Befehl (returncode, stdout, stderr). Ohne PyYAML ein ImportError.
    Den Aufruf als Befehl prüft org-modell (operator/uebergabe/linter/test_lint_model.py, Hauptschutz)."""
    import contextlib
    import importlib.util
    import io
    import subprocess
    angabe = importlib.util.spec_from_file_location("lint_model_im_test", PLATTFORMEN_ORDNER.parent / "operator" / "uebergabe" / "linter" / "lint_model.py")
    modul = importlib.util.module_from_spec(angabe)
    angabe.loader.exec_module(modul)
    aus, fehler = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(fehler):
        code = modul.main([str(a) for a in argumente])
    return subprocess.CompletedProcess(argumente, code, aus.getvalue(), fehler.getvalue())


def schreibe_json(pfad, daten):
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(daten, ensure_ascii=False), encoding="utf-8")


def klassen_vorlage(klasse, bauen):
    """S-679: (Ordner, Ergebnis) der Vorlage dieser Testklasse. `bauen(ordner)` läuft höchstens einmal je Klasse, auch eine Unterklasse baut ihre eigene;
    mit dem Ende der Klasse verschwindet der Ordner. Die Vorlage liest ein Test nur: Er arbeitet in der Kopie aus `repo_kopieren`."""
    if "_klassen_vorlage" not in klasse.__dict__:
        temp = tempfile.TemporaryDirectory()
        try:
            ordner = Path(temp.name).resolve()
            ergebnis = bauen(ordner)
        except BaseException:
            temp.cleanup()
            raise
        klasse._klassen_vorlage = (ordner, ergebnis)
        klasse.addClassCleanup(temp.cleanup)
        klasse.addClassCleanup(delattr, klasse, "_klassen_vorlage")
    return klasse.__dict__["_klassen_vorlage"]


def repo_kopieren(vorlage, ziel):
    """S-679: eigene Kopie eines Repos aus der Vorlage, mit eigenen Dateien und ohne Hardlinks. `ziel` fehlt oder ist leer. Danach braucht der Index
    `git update-index --refresh` (neue Inodes) oder ein `git add`, sonst hielten Befehle ohne eigenen Abgleich jede Datei für geändert."""
    if ziel.exists() and any(ziel.iterdir()):
        raise AssertionError(f"Ziel der Kopie ist nicht leer: {ziel}")
    shutil.copytree(vorlage, ziel, symlinks=True, dirs_exist_ok=True, ignore=_git_sperren_auslassen)


def _git_sperren_auslassen(ordner, namen):
    """S-920 (ML-4512): Sperrdateien von git (`*.lock` unter `.git`, etwa `objects/maintenance.lock` der Hintergrundwartung) sind flüchtig.
    Verschwindet eine zwischen Auflisten und Kopieren, scheitert copytree; eine mitkopierte, veraltete Sperre bräche git in der Kopie.
    Darum bleiben sie aus der Kopie. Außerhalb von `.git` bleibt wie auf main nur `maintenance.lock` aus; alle anderen Dateien kopiert die Funktion unverändert."""
    if ".git" not in Path(ordner).parts:
        return {n for n in namen if n == "maintenance.lock"}
    return {n for n in namen if n.endswith(".lock")}


def dateistand(ordner):
    """S-679: jede Datei unter `ordner` mit ihrem Inhalt, für den Nachweis, dass ein Test die Vorlage nicht ändert."""
    return {str(p.relative_to(ordner)): p.read_bytes() for p in sorted(ordner.rglob("*")) if p.is_file()}


AGENTENSANDBOX_ROH = "0123456789abcdef0123456789abcdef"  # U7bb: Testwert der machine-id, keine echte
AGENTENSANDBOX_ENTSCHEIDUNG = "decisions/2026-12-12-113-agentensandbox-probe.md"  # U7bb: Testwert in der Form eines Entscheidungseintrags
# U7bb (Festlegung 7): Code des Kindprozesses aus `FirmaTest.probe_befehl`. Die Nähte gehen als Parameter an `launcher.agentensandbox_pruefen`; die Startstellen
# rufen es über `agentensandbox_start` wie im Betrieb. Danach das Skript wie mit `python <skript> …`.
_PROBE_KIND = """
import functools, os, runpy, sys
sys.argv = {argv!r}
sys.path[0] = os.path.dirname(os.path.abspath(sys.argv[0]))  # wie `python <skript>`: der Ordner des Skripts statt des aktuellen Ordners
sys.path.insert(1, {plattformen!r})
import kern, launcher
naehte = {naehte!r}
launcher.agentensandbox_pruefen = functools.partial(launcher.agentensandbox_pruefen, maschinen_id=naehte["maschinen_id"],
                                                    suchen=lambda name, pfad: naehte["suchen"].get(name))
if naehte["betriebsart"]:
    kern.betriebsart = lambda: naehte["betriebsart"]
    launcher.BOOT_ID = naehte["boot_id"]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
# U17c (Befund C der Vollmessung auf Main): Kind ohne Füllung, nur mit simulierter Betriebsart, für die Gegenprobe `FirmaTest.kind_befehl` unter
# `agentensandbox_fuellen = False`. Das Tor der Agentensandbox läuft darin echt, ohne Nähte (machine-id des Rechners, PATH, Modell des Tests).
_WEICHE_KIND = """
import os, runpy, sys
sys.argv = {argv!r}
sys.path[0] = os.path.dirname(os.path.abspath(sys.argv[0]))
sys.path.insert(1, {plattformen!r})
import kern, launcher
kern.betriebsart = lambda: {betriebsart!r}
launcher.BOOT_ID = {boot_id!r}
runpy.run_path(sys.argv[0], run_name="__main__")
"""


# S-1339 (ADR 148): Datenbank-Vorlage. Je Prozess legt der echte Weg (`kern.verbinden` auf leerem Ordner) einmal eine Datenbank an; ein `FirmaTest` ohne
# Datenbank bekommt beim ersten `kern.verbinden` deren Kopie. Migrations- und Altbestandstests, vorhandene Datenbanken, Proben und ersetzte Schritte gehen den
# echten Weg. Den Vergleich Vorlage gegen frisch prüft tests/test_db_vorlage.py.
_VERBINDEN = kern.verbinden
DB_VORLAGE_KOPIEN = [0]  # Zähler: Datenbanken aus der Vorlage in diesem Prozess
_DB_VORLAGE = []
_DB_ECHTER_WEG = re.compile(r"migrat|migrier|altbestand|bestand(?!en)")  # in Modul, Klasse oder Methode; nie „bestanden“


def _db_weg():
    """Alles, woraus `kern.verbinden` eine frische Datenbank baut. Ersetzt ein Test etwas davon, gilt die Vorlage nicht."""
    namen = sorted(n for n in vars(kern) if n.startswith("_schritt_"))
    namen += ["MIGRATIONEN", "SCHEMA", "NEUE_SPALTEN", "USER_VERSION_ALT", "_migrieren", "_migrationen_offen", "_wal", "_stufe_nachtragen",
              "_abdeckung_uebergang", "_zielbudgets_umziehen", "_planung_stempeln"]
    return [getattr(kern, n) for n in namen]


_DB_WEG = _db_weg()


def db_vorlage():
    """Die Bytes der Vorlage, je Prozess einmal gebaut. Mit dem Schließen der letzten Verbindung steht alles in der einen Datei (kein -wal mehr)."""
    if not _DB_VORLAGE:
        with tempfile.TemporaryDirectory() as ordner, mock.patch.dict(os.environ, {"COASE_HOME": ordner}):
            _VERBINDEN().close()
            pfad = kern.db_pfad()
            if Path(f"{pfad}-wal").exists():
                raise AssertionError("Die Vorlage hat noch ein -wal; eine Kopie der Datei wäre unvollständig.")
            _DB_VORLAGE.append(pfad.read_bytes())
    return _DB_VORLAGE[0]


def _db_aus_vorlage():
    """Legt die fehlende Datenbank als Kopie der Vorlage an, nie über eine vorhandene (auch nicht neben -wal, -shm, -journal). True: kopiert."""
    if kern.probe_aktiv() or not os.environ.get("COASE_HOME"):
        return False
    jetzt = _db_weg()
    if len(jetzt) != len(_DB_WEG) or any(a is not b for a, b in zip(jetzt, _DB_WEG)):
        return False
    pfad = kern.db_pfad()
    if any(os.path.lexists(f"{pfad}{rest}") for rest in ("", "-wal", "-shm", "-journal")):
        return False
    inhalt = db_vorlage()
    try:
        pfad.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=pfad.parent) as ordner:
            entwurf = Path(ordner) / pfad.name
            entwurf.write_bytes(inhalt)
            os.link(entwurf, pfad)  # ganz oder gar nicht: scheitert, wenn ein anderer schneller war
    except OSError:
        return False  # dann legt der echte Weg an
    DB_VORLAGE_KOPIEN[0] += 1
    return True


def vereinbarungen_anlegen(home, text="# Vereinbarungen zur Arbeitsweise\n\n## 8. Stehender Auftrag des Stabs (Probe)\n"):
    """S-1627: die Vereinbarungen der Probefirma. Ohne `text` mit der Überschrift, an der der Launcher den Lagebild-Auftakt wählt."""
    datei = Path(home) / "postfach" / "von-grundstruktur" / "vereinbarungen-arbeitsweise.md"
    datei.parent.mkdir(parents=True, exist_ok=True)
    datei.write_text(text, encoding="utf-8")
    return datei


class FirmaTest(unittest.TestCase):
    """Jede Testmethode bekommt eine frische Firma. Identität wechseln mit `self.als(...)`."""

    def setUp(self):
        AKTUELL[0] = type(self).__module__
        self.addCleanup(AKTUELL.__setitem__, 0, "")
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        kern._VOM_LAUNCHER.clear()  # Nachprüfung 0.14.0, R1-2: Das Ja des Launchers gilt je Prozess; ohne das hinge `beleg` an der Reihenfolge der Tests
        self.home = Path(self._temp.name).resolve()
        (self.home / "laufzeit").mkdir()
        schreibe_json(self.home / "laufzeit" / "modell.json", kleines_modell())
        schreibe_json(self.home / "laufzeit" / "rahmen.json", RAHMEN)
        schreibe_json(self.home / "laufzeit" / "konfiguration.json", {"rechner": "firmen-mac"})  # S-807: ohne Schlüssel rechner gibt es keinen Rechner (fail-closed)
        umgebung = {k: v for k, v in os.environ.items() if not k.startswith("COASE_") and not k.startswith("CLAUDE")}
        umgebung.update({"COASE_HOME": str(self.home), "COASE_AGENT": "stabs-agent", "COASE_RUN": "run-test", "COASE_INSTANZ": "1"})
        patcher = mock.patch.dict(os.environ, umgebung, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self._db_vorlage_fuellen()
        self._schaltstand_aus()
        self._story_vorlage_fuellen()
        self._rueckgabe_ursache_fuellen()
        self._aussen_angaben_fuellen()
        self._feature_review_fuellen()
        self._agentensandbox_fuellen()
        self._go_sperre_aus()

    db_vorlage = True  # S-1339: False lässt `kern.verbinden` jede Datenbank frisch anlegen

    def _db_vorlage_fuellen(self):
        """S-1339: `kern.verbinden` nimmt für eine fehlende Datenbank die Vorlage. Die Zeit je Schritt in `migrationen` und ihre Abschrift in `bus_zaehlbeginn`
        (S-593) sind die der Kopie, wie frisch angelegt."""
        if not type(self).db_vorlage or _DB_ECHTER_WEG.search(self.id().lower()):
            return
        db_vorlage()  # vor den Ersetzungen des Tests bauen
        echt = kern.verbinden

        @functools.wraps(echt)
        def verbinden():
            kopiert = _db_aus_vorlage()
            db = echt()
            if kopiert:
                vorher = db.execute("PRAGMA synchronous").fetchone()[0]
                db.execute("PRAGMA synchronous=OFF")  # Testdatenbank: kein fsync für diese Zeitstempel
                jetzt = kern.jetzt_iso()
                for tabelle in ("migrationen", "bus_zaehlbeginn"):
                    db.execute(f"UPDATE {tabelle} SET ts = ?", (jetzt,))
                db.execute(f"PRAGMA synchronous={int(vorher)}")
            return db

        ersatz = mock.patch.object(kern, "verbinden", verbinden)
        ersatz.start()
        self.addCleanup(ersatz.stop)

    go_sperre_aus = True  # S-1222: False lässt die ausgelieferte Go-Sperre (ADR 124) stehen; Tests anderer Gegenstände legen go-Schritte ohne Messung und Vermerk an

    def _go_sperre_aus(self):
        if not type(self).go_sperre_aus:
            return
        import aussen
        ersatz = mock.patch.object(aussen, "GO_SPERRE_AB", "")
        ersatz.start()
        self.addCleanup(ersatz.stop)

    schaltstand_aus = True  # S-869: False lässt die ausgelieferten Schalter (Werte-Termin 19.12.2026) stehen

    def _schaltstand_aus(self):
        """S-869: Ausgeliefert sind Planlinter, Messplan, Teilfreigabe und Plattformprobe an; die Zielphase ist seit S-1750 aus und kann wieder an sein.
        Tests anderer Gegenstände gehen vom Zustand aus aus; sie bekommen Kopien der Daten mit ausgeschalteten Schaltern. Die Tests der Gegenstände selbst lesen die Dateien direkt oder setzen
        `schaltstand_aus = False`."""
        if not type(self).schaltstand_aus:
            return
        import messplan
        import planlinter
        import plattformprobe
        import teilfreigabe
        import zielphase
        aus = tempfile.TemporaryDirectory()  # außerhalb von home: die Wurzelprüfung von `pruefen` kennt keinen Ordner schaltstand-aus
        self.addCleanup(aus.cleanup)
        ordner = Path(aus.name)
        aenderungen = {
            planlinter: lambda d: {**d, "tor": "aus", "schalter": {r: "aus" for r in d["schalter"]}},
            messplan: lambda d: {**d, "tor": "aus"},
            zielphase: lambda d: {**d, "schalter": "aus"},
            teilfreigabe: lambda d: {**d, "schalter": "aus"},
            plattformprobe: lambda d: {**d, "eingeschaltet": False, "abstand_min": None},
        }
        for modul, aendern in aenderungen.items():
            echt = json.loads(modul.DATEI.read_text(encoding="utf-8"))
            ziel = ordner / modul.DATEI.name
            ziel.write_text(json.dumps(aendern(echt)), encoding="utf-8")
            ersatz = mock.patch.object(modul, "DATEI", ziel)
            ersatz.start()
            self.addCleanup(ersatz.stop)

    agentensandbox_fuellen = True  # False: das Tor der Agentensandbox wie im Betrieb, auch unter linux und wsl (tests/test_umgehung.py, U7bb)

    def _agentensandbox_fuellen(self):
        """U7bb, wie die übrigen Füllungen: Die Fixtures starten Läufe mit dem falschen claude und ohne Eintrag je Rechner und Version. Unter linux und wsl
        (`launcher.AGENTENSANDBOX_ARTEN`, auch eine im Test gesetzte Weiche) gilt das Tor für sie als bestanden und liefert {"fuellung": True}; der Aufruf
        steht in `agentensandbox_gefuellt` (der PATH). Unter macos und bei jeder anderen Weiche (auch `betriebsart_unbekannt`) läuft das echte Tor. So hängt
        kein Test eines anderen Gegenstands davon ab, ob der Prüfrechner Linux ist. Das Tor selbst prüfen die Klassen mit `agentensandbox_fuellen = False`
        und `launcher.agentensandbox_pruefen` direkt (tests/test_umgehung.py)."""
        import launcher
        echt = launcher.agentensandbox_start
        self.agentensandbox_gefuellt = []
        self._kind_naehte = None  # U17c: die Nähte aus `agentensandbox_eintragen` für Kindprozesse, einmal je Test (`kind_befehl`)

        @functools.wraps(echt)
        def start(pfad):
            if type(self).agentensandbox_fuellen:
                try:
                    art = kern.betriebsart()
                except kern.Verweigert:
                    art = None
                if art in launcher.AGENTENSANDBOX_ARTEN:
                    self.agentensandbox_gefuellt.append(pfad)
                    return {"fuellung": True}
            return echt(pfad)

        fuellung = mock.patch.object(launcher, "agentensandbox_start", start)
        fuellung.start()
        self.addCleanup(fuellung.stop)

    def agentensandbox_eintragen(self, betriebsart=None):
        """U7bb (Festlegung 7): bereitet die Probefirma für die Startprobe der Agentensandbox vor wie einen echten Betrieb, für Tests, die einen echten Start
        in einem Kindprozess auslösen (dort wirkt `_agentensandbox_fuellen` nicht). Legt eine machine-id als Testdatei (`AGENTENSANDBOX_ROH`) und eine
        Attrappe für socat an und schreibt in `platforms.agentensandbox` des Testmodells die Zeile für die Kennung dieser Datei (`launcher.rechner_kennung`)
        und die Version des falschen claude (`falsches_claude.VERSION`). Liefert die Nähte für `probe_befehl`: `maschinen_id`, `suchen` (bwrap als
        `/usr/bin/bwrap`, weil der Test keine echte Sandbox braucht; socat als Attrappe), `zeile`, dazu `betriebsart` und `boot_id` (Testdatei, U4a) für
        eine simulierte Betriebsart (None: die echte). Keine Umgebungsvariable, kein Schalter: Die Probe läuft im Kindprozess echt, gegen Modell, Datei,
        PATH und `claude --version`."""
        import launcher
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        ort = Path(temp.name).resolve()
        maschine = ort / "machine-id"
        maschine.write_text(AGENTENSANDBOX_ROH + "\n", encoding="utf-8")
        socat = ort / "socat"
        socat.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")  # nie gestartet
        socat.chmod(0o755)
        boot = ort / "boot_id"
        boot.write_text("01234567-89ab-cdef-0123-456789abcdef\n", encoding="ascii")
        import falsches_claude
        zeile = {"rechner": launcher.rechner_kennung(str(maschine)), "claude_version": falsches_claude.VERSION, "entscheidung": AGENTENSANDBOX_ENTSCHEIDUNG}
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"]["agentensandbox"] = [zeile]
        kern.modell_pfad().write_text(json.dumps(m), encoding="utf-8")
        return {"maschinen_id": str(maschine), "suchen": {"bwrap": "/usr/bin/bwrap", "socat": str(socat)}, "zeile": zeile, "betriebsart": betriebsart,
                "boot_id": str(boot)}

    @staticmethod
    def probe_befehl(befehl, naehte):
        """U7bb (Festlegung 7): `[python, skript, …]` als `[python, "-c", Code]`: Der Kindprozess setzt die Nähte aus `agentensandbox_eintragen` als
        Parameter von `launcher.agentensandbox_pruefen` (`maschinen_id`, `suchen`) und führt danach das Skript wie mit `python` aus. Alles steht im Code,
        nichts in Umgebung oder Argumenten, damit auch der Treiber ohne Pseudo-Terminal (`terminal._mit_naht`) es so ausführt. Mit `betriebsart` ersetzt
        er die Weiche `kern.betriebsart` und die Boot-ID (`launcher.BOOT_ID`) im Kindprozess, für die Gegenprobe unter linux auf einem anderen Rechner."""
        befehl = [str(teil) for teil in befehl]
        code = _PROBE_KIND.format(plattformen=str(PLATTFORMEN_ORDNER), naehte=naehte, argv=befehl[1:])
        return [befehl[0], "-c", code]

    def kind_befehl(self, befehl, betriebsart=None):
        """U17c (Befund C der Vollmessung auf Main, ML-3068/3069): die Füllung der Agentensandbox für Kindprozesse. `_agentensandbox_fuellen` wirkt nur in
        diesem Prozess; ein Test, der `launcher.lauf` in einem Kind startet (`python cli.py lauf …`, `python -c …`), lief unter linux und wsl ohne Eintrag je
        Rechner und Version in das echte Tor (`agentensandbox_fehlt`). `befehl` ist `[python, skript, …]` oder `[python, "-c", Code, …]` (der Code wird als
        Skript abgelegt, Argumente und `sys.argv[1:]` bleiben gleich). Mit `agentensandbox_fuellen` (Standard): die Probefirma wie im Betrieb vorbereitet
        (`agentensandbox_eintragen`, einmal je Test) und das Kind mit den Nähten (`probe_befehl`); das Tor läuft im Kind echt und ist grün. Ohne Füllung
        (`agentensandbox_fuellen = False`) startet das Kind ohne Nähte, also wie im Betrieb fail-closed. `betriebsart` simuliert die Weiche im Kind (auf dem
        Mac für linux und wsl), None nimmt die echte. Nur im Test: keine Umgebungsvariable, kein Schalter, kein Weg in der Plattform."""
        befehl = [str(teil) for teil in befehl]
        if len(befehl) > 2 and befehl[1] == "-c":
            ort = Path(tempfile.mkdtemp(prefix="coase-kind-")).resolve()
            self.addCleanup(shutil.rmtree, ort, True)
            skript = ort / "kind.py"
            skript.write_text(befehl[2], encoding="utf-8")
            befehl = [befehl[0], str(skript), *befehl[3:]]
        if type(self).agentensandbox_fuellen:
            if self._kind_naehte is None:
                self._kind_naehte = self.agentensandbox_eintragen()
            return self.probe_befehl(befehl, {**self._kind_naehte, "betriebsart": betriebsart})
        if betriebsart is None:
            return befehl
        ort = Path(tempfile.mkdtemp(prefix="coase-kind-")).resolve()
        self.addCleanup(shutil.rmtree, ort, True)
        boot = ort / "boot_id"
        boot.write_text("01234567-89ab-cdef-0123-456789abcdef\n", encoding="ascii")
        code = _WEICHE_KIND.format(plattformen=str(PLATTFORMEN_ORDNER), argv=befehl[1:], betriebsart=betriebsart, boot_id=str(boot))
        return [befehl[0], "-c", code]

    def _feature_review_fuellen(self):
        """S-497: Die Fixtures nehmen Features ab, ohne dass das Review des Architekten ihr Gegenstand ist. Das Tor bleibt an: Fehlt nur noch das Review, legt die
        Füllung für die Dauer der Abnahme einen abgeschlossenen Außenschritt review des Architekten mit Urteil an (`_review_fuellen`). Verweigert die Abnahme
        aus einem anderen Grund, hat der Test selbst einen Review-Schritt oder ein Kriterium „Review des Architekten“, oder ist die Planung alt, füllt sie nichts.
        Ohne die Füllung ruft ein Test `backlog.abnehmen.__wrapped__`; der Weg über den MCP-Server (`backlog.WERKZEUGE`) ist nie gefüllt. Das Tor prüft
        tests/test_b_k1_ablaufgraph.py. `fuell_reviews`: die Kennungen der Schritte aus der Füllung."""
        import backlog
        echt = backlog.abnehmen
        self.fuell_reviews = []

        @functools.wraps(echt)
        def abnehmen(*args, **kwargs):
            kennung = str(args[0] if args else kwargs.get("eintrag_id"))
            if self._nur_das_review_fehlt(kennung, args[1] if len(args) > 1 else kwargs.get("notiz", ""),
                                          args[2] if len(args) > 2 else kwargs.get("messungen")):
                with self._review_fuellen(kennung):
                    return echt(*args, **kwargs)
            return echt(*args, **kwargs)

        fuellung = mock.patch.object(backlog, "abnehmen", abnehmen)
        fuellung.start()
        self.addCleanup(fuellung.stop)

    def _nur_das_review_fehlt(self, feature, notiz, messungen):
        """Eine Probe der echten Abnahme in einer zurückgerollten Transaktion: Sie kommt bis zum Review-Tor, und dort fehlt das Review oder ist das der Füllung
        veraltet. Alles davor (Rolle, Status, Stories, Kriterien, Messungen) prüft die Plattform; die Probe ändert nichts."""
        import backlog

        class Erreicht(Exception):
            pass

        def tor(db, eintrag):
            plan = backlog.planung.planung_von(db, eintrag["id"])
            stand, beleg = backlog.review_stand(db, eintrag["id"])
            eigene = {z["id"] for z in db.execute("SELECT id FROM aussenschritte WHERE bezug = ? AND art = 'review'", (eintrag["id"],))} - set(self.fuell_reviews)
            if (plan is None or plan["feature_review"] != "alt") and not eigene and not backlog.review_kriterien(db, eintrag["id"]):
                if stand == "fehlt" or (stand == "veraltet" and beleg in self.fuell_reviews):
                    raise Erreicht
            raise kern.Verweigert("probe_ohne_fuellung")

        with kern.lesen() as db:
            zeile = db.execute("SELECT ebene FROM eintraege WHERE id = ?", (feature,)).fetchone()
        if zeile is None or zeile["ebene"] != "feature":
            return False
        try:
            m = kern.modell()
            with mock.patch.object(backlog, "_review_tor", tor):
                backlog._abnehmen(m, kern.ich(m), feature, notiz, [], [], messungen, {}, None)
        except Erreicht:
            return True
        except Exception:  # die echte Abnahme nennt gleich selbst den Grund
            return False
        return False

    @contextmanager
    def _review_fuellen(self, feature):
        """Der abgeschlossene Schritt steht nur während der Abnahme in der Datenbank: kein Zähler (AS-9001 aufwärts), keine Kettenzeile, keine Nachricht und kein
        bleibender Schritt, den ein Test als Handlung oder Schritt zählte. Die Abnahme der letzten Story liegt im Test in derselben Sekunde und gälte als danach
        (`review_stand`); darum steht der Abschluss eine Sekunde später."""
        import backlog
        schritt = f"AS-{9001 + len(self.fuell_reviews)}"
        with kern.transaktion() as db:
            letzte = db.execute("SELECT MAX(geaendert) FROM eintraege WHERE parent = ? AND ebene = 'story' AND status = 'abgenommen'", (feature,)).fetchone()[0]
            jetzt = kern.jetzt()
            ab = (max([jetzt, *([kern.zeit_lesen(letzte)] if letzte else [])]) + timedelta(seconds=1)).isoformat(timespec="seconds")
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt, wirkung, "
                       "bedient_von, notiz, entschieden) VALUES (?, 'review', ?, 'Füllung der Testhilfe', 'Urteil', 'gruender', '', '[]', '', 'abgeschlossen', ?, ?, 'keine', "
                       "?, 'geprüft', ?)", (schritt, feature, os.environ.get("COASE_AGENT", ""), kern.jetzt_iso(), backlog.REVIEW_VON, ab))
            db.execute("INSERT INTO aussenschritt_angaben (aussenschritt, faellig, ablauf, rueckzug, ergebnis_typ, ergebnis_status) "
                       "VALUES (?, ?, 'wecken', 'keiner', 'urteil', 'erfuellt')", (schritt, (jetzt + timedelta(days=30)).isoformat()))
        self.fuell_reviews.append(schritt)
        try:
            yield
        finally:
            with kern.transaktion() as db:
                db.execute("DELETE FROM aussenschritt_angaben WHERE aussenschritt = ?", (schritt,))
                db.execute("DELETE FROM aussenschritte WHERE id = ?", (schritt,))

    def _aussen_angaben_fuellen(self):
        """S-496, wie bei der Story-Vorlage: Die Fixtures legen Außenschritte ohne die Pflichtfelder an. Was ein Aufruf nicht nennt, steht auf einem zulässigen
        Wert; die Prüfung der Plattform bleibt an, ein genanntes Feld bleibt, wie es ist, auch leer. Ohne die Füllung ruft ein Test
        `aussen.aussenschritt_anlegen.__wrapped__`; der Weg über den MCP-Server (`backlog.WERKZEUGE`) ist nie gefüllt."""
        import aussen
        echt = aussen.aussenschritt_anlegen

        @functools.wraps(echt)
        def anlegen(*args, **kwargs):
            felder = {"bediener": "gruender", "faellig": (kern.jetzt() + timedelta(days=30)).isoformat(), "ablauf": "wecken", "rueckzug": "keiner", "ergebnis_typ": "befund"}
            for feld, wert in felder.items():
                if feld != "bediener" or len(args) < 6:
                    kwargs.setdefault(feld, wert)
            if self.go_fuellen and (args[0] if args else kwargs.get("art")) == "go":
                with self._go_fuellung():
                    return echt(*args, **kwargs)
            return echt(*args, **kwargs)

        fuellung = mock.patch.object(aussen, "aussenschritt_anlegen", anlegen)
        fuellung.start()
        self.addCleanup(fuellung.stop)

    go_fuellen = True  # False: kein Ablageort, wie im Betrieb (test_c_k7_paketlinter)

    @contextmanager
    def _go_fuellung(self):
        """S-601 (R-6), wie bei den Pflichtfeldern: Fehlt der Ablageort ganz, gilt nur während des Anlegens ein leerer Ordner außerhalb der Firma. Mehr füllt sie
        nicht: Das Paket und seine Summe bleiben, wie der Test sie baut, und ein zweites Paket mit derselben Summe verweigert die Plattform (`duplikat`)."""
        import aussen
        pfad = kern.konfiguration_pfad()
        if aussen.ABLAGE_SCHLUESSEL in kern.konfiguration():
            yield
            return
        vorher = pfad.read_bytes() if pfad.exists() else None
        with tempfile.TemporaryDirectory() as ablage:
            kern.konfiguration_setzen(**{aussen.ABLAGE_SCHLUESSEL: ablage})
            try:
                yield
            finally:
                if vorher is None:
                    pfad.unlink()
                else:
                    pfad.write_bytes(vorher)

    def _rueckgabe_ursache_fuellen(self):
        """S-660 (E7-b1), wie bei der Story-Vorlage: Die Fixtures geben Stories zurück, ohne die Pflicht `ursache` zu prüfen. Nennt ein Aufruf keine, steht
        „bau“; die Prüfung der Plattform bleibt an, eine genannte bleibt, wie sie ist, auch leer. Ohne die Füllung ruft ein Test
        `backlog.zurueckgeben.__wrapped__`; der Weg über den MCP-Server (`backlog.WERKZEUGE`) ist nie gefüllt."""
        import backlog
        echt = backlog.zurueckgeben

        @functools.wraps(echt)
        def zurueckgeben(*args, **kwargs):
            if len(args) < 5:
                kwargs.setdefault("ursache", "bau")
            return echt(*args, **kwargs)

        fuellung = mock.patch.object(backlog, "zurueckgeben", zurueckgeben)
        fuellung.start()
        self.addCleanup(fuellung.stop)

    def _story_vorlage_fuellen(self):
        """S-434, G-2: Die Fixtures legen Stories ohne die Pflichtfelder an. Was ein Aufruf nicht nennt, steht auf „keine“; die Prüfung der Plattform bleibt
        an. Ein genanntes Feld bleibt, wie es ist, auch leer. Ohne die Füllung ruft ein Test `backlog.eintrag_anlegen.__wrapped__`."""
        import backlog
        import planung
        echt = backlog.eintrag_anlegen

        @functools.wraps(echt)
        def anlegen(*args, **kwargs):
            if (args[0] if args else kwargs.get("ebene")) == "story":
                for feld in (*planung.STORY_PFLICHTFELDER, *planung.STORY_ZUSATZFELDER):  # S-464: faehigkeiten und voraussetzungen ebenso
                    kwargs.setdefault(feld, "keine")
            return echt(*args, **kwargs)

        fuellung = mock.patch.object(backlog, "eintrag_anlegen", anlegen)
        fuellung.start()
        self.addCleanup(fuellung.stop)

    def run(self, result=None):
        """Jede Testmethode in einer eigenen Kopie des Kontexts: Was ein Test über `kern.einstieg` oder `kern.mensch_pruefen` setzt, erreicht den nächsten nicht."""
        return contextvars.copy_context().run(super().run, result)

    def vorgaenge(self, anzahl=7):
        """S-593: echte Verben V-1 bis V-<anzahl>, geschlossen und ohne Wirkung. Ein Test, der nur einen Vorgang braucht, sendet unter ihnen."""
        with kern.transaktion() as db:
            while db.execute("SELECT COUNT(*) FROM verben").fetchone()[0] < anzahl:
                db.execute("INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) "
                           "VALUES (?, 'inform', '', '', '', '', 'Vorgang im Test', '{}', 'stabs-agent', '', 'geschlossen', ?)",
                           (kern.neue_id(db, "V"), kern.jetzt_iso()))

    @contextmanager
    def als(self, agent):
        """agent=None: der Mensch im eigenen Terminal an der CLI, also ohne Agentenvariablen, im Kontext `cli` und mit Terminal.
        Das Terminal kommt über die Testnaht `kern._TESTNAHT`, nur in diesem Prozess (0.14.0): nie über eine Umgebungsvariable oder einen Schalter.
        Ein Agent (`als("x")`) hat nie ein Terminal und keinen gesetzten Kontext, seine Identität kommt aus der Umgebung."""
        if agent is None:
            werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
            kontext, naht = kern.plattform_kontext("cli"), {"terminal": True}
        else:
            werte = {**os.environ, "COASE_AGENT": agent}
            kontext, naht = None, None
        marke = kern._TESTNAHT.set(naht)
        try:
            with mock.patch.dict(os.environ, werte, clear=True), kern.im_kontext(kontext):
                yield
        finally:
            kern._TESTNAHT.reset(marke)

    @contextmanager
    def als_sitzung(self, agent):
        """Interaktive Session (`./firma stab`, `./firma architekt`): der Agent ohne COASE_RUN, wie `launcher` sie startet."""
        werte = {k: v for k, v in os.environ.items() if k != "COASE_RUN"}
        marke = kern._TESTNAHT.set(None)
        try:
            with mock.patch.dict(os.environ, {**werte, "COASE_AGENT": agent}, clear=True), kern.im_kontext(None):
                yield
        finally:
            kern._TESTNAHT.reset(marke)

    def ok(self, antwort):
        self.assertEqual(antwort["status"], "DECIDED", antwort)
        return antwort["daten"]

    def nein(self, antwort, grund=None):
        self.assertEqual(antwort["status"], "REFUSED", antwort)
        if grund is not None:
            self.assertTrue(antwort["grund"].startswith(grund), antwort)
        return antwort

    def kette(self):
        return kern.nachweise_lesen()

    def letzter(self, art=None):
        eintraege = self.kette()
        if art:
            eintraege = [e for e in eintraege if e["art"] == art]
        return eintraege[-1] if eintraege else None

    # --- Fachliche Abkürzungen für mehrere Testdateien ---

    def ziel_bereit(self):
        import backlog
        with self.als(None):
            return self.ok(backlog.ziel_anlegen_mensch(
                "gruender", was="Ziel", fuer_wen="Kunden", wozu="Nutzen", konsequenz="kein Umsatz", qualitaet="hoch",
                kriterien=[{"schluessel": "k1", "messbar": "Umsatz > 0", "pruefart": "zahl"}]))["id"]

    # --- Planung (Eintrag 038): Die Abkürzungen gehen den echten Weg über die Verben. ---

    def planung_von(self, eintrag):
        import planung
        with kern.lesen() as db:
            zeile = planung.planung_von(db, eintrag)
        return dict(zeile) if zeile else None

    # Nachtrag zu Block 7b (Richtung Gruender 14.11., b7b-1): Ein Ziel ohne Budget seiner laufenden Planung ist gesperrt. Die Abkürzung setzt Gruender vor dem Start
    # für jedes Ziel ohne Budget für die nächste Planung dieses Budget im Topf betrieb (über das echte Verb), `planung starten` bindet es. Tests der Sperre
    # selbst setzen None.
    ZIELBUDGET_EUR = 1000.0

    def planung_offen(self, etappen=2):
        """Gruender startet eine Planung über alle freigegebenen Ziele ohne Planung, mit Zielbudget `ZIELBUDGET_EUR` für jedes, das keins für die nächste hat."""
        import controlling
        import planung
        with self.als(None):
            if self.ZIELBUDGET_EUR is not None:
                with kern.lesen() as db:
                    ohne = [z["id"] for z in db.execute(
                        "SELECT id FROM eintraege WHERE ebene = 'ziel' AND status = 'bereit' AND id NOT IN (SELECT ziel FROM planung_ziele) "
                        "AND id NOT IN (SELECT ziel FROM ziel_budgets WHERE planung = '') ORDER BY id")]
                for ziel in ohne:
                    self.ok(controlling.plan_setzen_mensch("gruender", "ziel", ziel, "betrieb", self.ZIELBUDGET_EUR))
            return self.ok(planung.starten_mensch("gruender", etappen))["id"]

    def impulse_beantworten(self, planung_id, ebene, bezug, team=""):
        """Eintrag 046: Jeder offene Impuls ohne Antwort dieser Einheit bzw. dieses Teams bekommt nicht_betroffen, über das echte Verb. Aufruf im Kontext des PO."""
        import planung
        with kern.lesen() as db:
            offen = [im["id"] for im in planung._impulse_offen(db, planung_id) if planung._antwort(db, im["id"], ebene, bezug) is None]
        for impuls_id in offen:
            self.ok(planung.impuls_beantworten(impuls_id, "nicht_betroffen", "Abkürzung im Test", team))

    # --- 0.16.6, OPL-51 (Befund 1): Zielkette. Die Abkürzungen setzen Träger über das echte Verb `kriterium_traegt`. ---

    def traeger_setzen(self, eintrag):
        """Das erste eigene Kriterium des Features oder der Story (an der Story auch ein mechanisches: s1 mit test trägt wie im E2E; am Feature das erste ohne
        vererbte Prüfart) trägt jedes Kriterium darüber (Ziel und Epic bzw. Feature, ohne die vererbten Prüfarten), als E-PO der Einheit bzw. T-PO des Teams.
        Ohne solches Kriterium geschieht nichts. Liefert die Träger."""
        import backlog
        m = kern.modell()
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (eintrag,)).fetchone()
            # Prüfung Befund 3a: Am Feature trägt nur ein Kriterium ohne vererbte Prüfart ein Kriterium darüber (traeger_pruefart_unpassend).
            eigene = [k["schluessel"] for k in backlog._kriterien_aktuell(db, eintrag) if zeile["ebene"] == "story" or k["pruefart"] not in backlog.VERERBT]
            oben = [f"{o}:{k['schluessel']}" for o in backlog._kette_oben(db, zeile) for k in backlog._kriterien_aktuell(db, o) if k["pruefart"] not in backlog.VERERBT]
        if not eigene:
            return []
        agent = m["teams"][zeile["team"]]["po_agent"] if zeile["ebene"] == "story" else m["units"][zeile["einheit"]]["tandem"]["po_agent"]
        with self.als(agent):
            for traeger in oben:
                self.ok(backlog.kriterium_traegt(eintrag, eigene[0], traeger))
        return oben

    def traeger_nachtragen(self, planung_id, einheit=None, team=None):
        """Für Abkürzungen über Einträge, die ein Test selbst angelegt hat: Träger für jedes Feature der Einheit bzw. jede Story des Teams, das nicht am Ende ist
        und noch keine Träger-Zeile hat. Die Tore selbst prüfen die Tests mit den Verben direkt."""
        import planung
        with kern.lesen() as db:
            features = [f for f in planung._features(db, planung_id) if f["status"] not in planung.ENDE]
            if team is None:
                kandidaten = [f["id"] for f in features if f["einheit"] == einheit]
            else:
                kandidaten = [s["id"] for s in planung._stories(db, [f["id"] for f in features], team) if s["status"] not in planung.ENDE]
            kandidaten = [k for k in kandidaten if db.execute("SELECT 1 FROM kriterium_traeger WHERE eintrag = ?", (k,)).fetchone() is None]
        for kennung in kandidaten:
            self.traeger_setzen(kennung)

    def einheiten_fertig(self, planung_id):
        """Jede Einheit ohne Feature zu einem Ziel erklärt „nicht betroffen“, beantwortet offene Impulse (Eintrag 046), dann melden alle fertig.
        0.16.6: Features ohne Träger bekommen vorher welche (`traeger_nachtragen`)."""
        import planung
        m = kern.modell()
        with kern.lesen() as db:
            ziele = planung._ziele(db, planung_id)
            features = planung._features(db, planung_id)
            beteiligt = planung.einheiten_der_planung(db, planung_id, m)  # 0.15.0 (A2): ohne Liste alle Einheiten mit E-PO
        for einheit in beteiligt:
            self.traeger_nachtragen(planung_id, einheit=einheit)
        for einheit, po in beteiligt.items():
            with self.als(po):
                for ziel in ziele:
                    if not any(f["einheit"] == einheit and f["parent"] == ziel for f in features):
                        self.ok(planung.nicht_betroffen(planung_id, ziel, "kein Beitrag"))
                self.impulse_beantworten(planung_id, "einheit", einheit)
                self.ok(planung.einheit_fertig(planung_id))

    def sitzung_einig(self, planung_id, team="A1"):
        """Abkürzung für eine beendete, einige Schätzrunde. Die echte Sitzung prüft test_takt.Sitzung."""
        daten = kern.modell()["teams"][team]
        teilnehmer = [daten["po_agent"], daten["teamcoach_agent"], *daten["umsetzung"][:1]]
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "T")
            ts = kern.jetzt_iso()
            db.execute(
                "INSERT INTO termine (id, thema, story, runden, teilnehmer, zeitpunkt, verschiebungen, status, von, erstellt, planung, ende) "
                "VALUES (?, 'Schätzrunde', '', 1, ?, ?, 0, 'beendet', ?, ?, ?, 'einig')",
                (kennung, json.dumps(teilnehmer), ts, daten["po_agent"], ts, planung_id),
            )
        return kennung

    def teams_fertig(self, planung_id, stunden=2.0):
        """Jedes Team schätzt seine Sprints in einer einigen Sitzung, beantwortet offene Impulse (Eintrag 046, mit team, weil q1-po zwei Teams führt) und meldet fertig.
        0.16.6: Stories ohne Träger bekommen vorher welche (`traeger_nachtragen`)."""
        import planung
        m = kern.modell()
        with kern.lesen() as db:
            teams = planung._teams_der_planung(db, planung_id)
        for team in teams:
            self.traeger_nachtragen(planung_id, team=team)
        for team in teams:
            po = m["teams"][team]["po_agent"]
            termin = self.sitzung_einig(planung_id, team)
            with kern.lesen() as db:
                offen = [s["id"] for s in planung._sprints(db, planung_id, team) if s["schaetzung_h"] is None]
            with self.als(po):
                for sprint in offen:
                    self.ok(planung.sprint_schaetzen(sprint, stunden, termin))
                self.impulse_beantworten(planung_id, "team", team, team)
                self.ok(planung.team_fertig(planung_id, team))

    def planung_freigeben(self, planung_id):
        """Stab beantragt, Gruender erteilt."""
        import freigabe
        with self.als("stabs-agent"):
            antrag = self.ok(freigabe.freigabe_anfragen("planung", f"Planung {planung_id}", "Probe", "keines", "ablehnen", "Vorlage", {"planung": planung_id}))["id"]
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
        import bus
        with self.als("stabs-agent"):  # Der Stab hat die Rückmeldung zur Freigabe gelesen.
            for nachricht in self.ok(bus.eingang())["nachrichten"]:
                if nachricht["vorgang"] == antrag:
                    self.ok(bus.erledigen(nachricht["id"], "info.share"))
        return antrag

    def feature_bereit(self, ziel=None, etappe="1", teams=None, etappen=2):
        import backlog
        ziel = ziel or self.ziel_bereit()
        if self.planung_von(ziel) is None:
            self.planung_offen(etappen)
        with self.als("einheit-a-po"):
            fid = self.ok(backlog.eintrag_anlegen("feature", "Feature", "Nutzer", "Nutzen", "Lücke", "hoch", parent=ziel, etappe=etappe, teams=teams or ["A1"]))["id"]
            self.ok(backlog.kriterium_setzen(fid, "f1", "Test grün", "urteil"))
            self.traeger_setzen(fid)  # 0.16.6 (Befund 1): f1 trägt die Kriterien des Ziels
            self.ok(backlog.bereit_setzen(fid))
        return fid

    def phase_teams(self, feature):
        """Bringt die Planung des Features von Phase B nach C."""
        p = self.planung_von(feature)
        if p["status"] == "einheiten":
            self.einheiten_fertig(p["id"])
        return p["id"]

    def story_entwurf(self, feature=None, agent="a1-autor-1"):
        """Story im Entwurf, eingeplant; bringt die Planung bis Phase C, in F wird sie nachgeplant."""
        import backlog
        import planung
        feature = feature or self.feature_bereit()
        p = self.planung_von(feature)
        if p["status"] == "einheiten":
            self.einheiten_fertig(p["id"])
            p = self.planung_von(feature)
        with self.als(agent):
            sid = self.ok(backlog.eintrag_anlegen("story", "Story", "Nutzer", "Nutzen", "Lücke", "hoch", parent=feature))["id"]
        with kern.lesen() as db:
            etappe = planung._etappe(db.execute("SELECT etappe FROM eintraege WHERE id = ?", (feature,)).fetchone())
            sprints = [s for s in planung._sprints(db, p["id"], "A1") if s["etappe"] == etappe and not planung._sprint_abgeschlossen(db, s["id"])]
        with self.als("a1-po"):
            sprint = sprints[0]["id"] if sprints else self.ok(planung.sprint_anlegen(p["id"], etappe))["id"]
            self.ok(planung.story_einplanen(sid, sprint))
        return sid

    def story_bereit(self, feature=None, freigeben=True, pruefung=""):
        """Story bereit im aktiven Sprint einer freigegebenen Planung (freigeben=False: Planung bleibt in Phase C). Mit `pruefung`: s1 hat Prüfart test (Eintrag 039)."""
        import backlog
        sid = self.story_entwurf(feature)
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(sid, "s1", "Test grün", "test" if pruefung else "urteil", pruefung))
            self.traeger_setzen(sid)  # 0.16.6 (Befund 1): s1 trägt die Kriterien des Features
            self.ok(backlog.bereit_setzen(sid))
        p = self.planung_von(sid)
        if freigeben and p["status"] == "teams":
            self.teams_fertig(p["id"])
            self.planung_freigeben(p["id"])
        elif freigeben and p["status"] == "freigegeben":
            with kern.lesen() as db:
                zeile = db.execute("SELECT sprint FROM eintraege WHERE id = ?", (sid,)).fetchone()
                geschaetzt = db.execute("SELECT schaetzung_h FROM sprints WHERE id = ?", (zeile["sprint"],)).fetchone()["schaetzung_h"]
            if geschaetzt is None:
                import planung
                termin = self.sitzung_einig(p["id"])
                with self.als("a1-po"):
                    self.ok(planung.sprint_schaetzen(zeile["sprint"], 1.0, termin))
        return sid

    def story_gezogen(self, agent="a1-autor-1", story=None):
        import backlog
        story = story or self.story_bereit()
        with self.als(agent):
            fence = self.ok(backlog.ziehen(story))["fence"]
        return story, fence

    def story_berichtet(self, agent="a1-autor-1", story=None):
        import backlog
        story, fence = self.story_gezogen(agent, story)
        with self.als(agent):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["beleg.txt"]))
        return story

    def bericht_mit_vollmessung(self, story, fence, text="fertig", belege=("commit",)):
        """Nacharbeit zu S-652: Der fertige Bericht verlangt an jedem Arbeitsbaum in einem Produkt mit `vor_zustimmung` die volle grüne Messung jeder
        Pflicht-Suite, auch ohne Testkarte. Für Tests, deren Gegenstand nicht dieses Tor ist, im Kontext des Berichtenden: Abgabe (`messplan_offen`,
        vorgemerkt), jeder dabei angeforderte Lauf grün (nur der Zustand ist gesetzt, die Zeilen stammen aus `bericht_abgeben`), neue Abgabe am selben
        Commit. Liefert die Antwort der zweiten Abgabe. Das Tor selbst prüfen `test_messen_gestuft.py` und `test_messlauf.Messplan`."""
        import backlog
        offen = self.nein(backlog.bericht_abgeben(story, fence, text, list(belege)), "messplan_offen")["daten"]
        self.assertTrue(offen["vorgemerkt"] and offen["laeufe"], offen)
        with kern.transaktion() as db:
            for lauf in offen["laeufe"]:
                db.execute("UPDATE messlaeufe SET zustand = 'gruen', beendet = ? WHERE id = ? AND zustand = 'angefordert'", (kern.jetzt_iso(), lauf["id"]))
        return backlog.bericht_abgeben(story, fence, text, list(belege))

    def abnahme_messungen(self, story, status="erfuellt"):
        """0.15.0, Baustein c (C3): je offenem Kriterium der Abnahme (`backlog.abnahme_lage`) eine Messung des T-PO, für `abnehmen(…, messungen=…)`."""
        import backlog
        with kern.lesen() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            offen = backlog.abnahme_lage(db, eintrag)["offen"] if eintrag is not None and eintrag["ebene"] == "story" else []
        return {k["schluessel"]: {"status": status, "wert": "1", "beleg": "Bericht, Abschnitt Messung"} for k in offen}

    def feature_messungen(self, feature, status="erfuellt"):
        """0.16.6, OPL-51 (Teil C): je Träger-Paar ohne Messstand (`zielblick.traeger_paare`, `zielblick.traeger_luecke`) eine Messung des E-PO am Feature,
        für `abnehmen(feature, messungen=…)`. Ohne solches Paar None, dann nimmt der E-PO wie bisher ohne Messung ab."""
        import backlog
        import zielblick
        with kern.lesen() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (feature,)).fetchone()
            if eintrag is None or eintrag["ebene"] != "feature":
                return None
            offen = {k["schluessel"] for k in backlog._feature_offen(db, eintrag)}
            namen = [p["schluessel"] for p in zielblick.traeger_paare(db, feature)
                     if p["schluessel"] in offen and zielblick.traeger_luecke(p["ziel_status"], p["status"], p["pruefart"], p["ziel_pruefart"]) == "traeger_ohne_messstand"]
        return {n: {"status": status, "wert": "1", "beleg": "Feature gegen das Zielkriterium gemessen"} for n in dict.fromkeys(namen)} or None

    def ziel_messen(self, ziel, status="erfuellt"):
        """0.16.6, OPL-51 (Befund 11): Gruender misst jedes Kriterium des Ziels oder Epics, das noch kein Ergebnis hat (`./firma kriterium ergebnis`), etwa vor
        `ziel_abnehmen_mensch`. Liefert die gemessenen Schlüssel."""
        import backlog
        import ergebnisse
        with kern.lesen() as db:
            offen = [s for s, k in ergebnisse.ergebnisse_aktuell(db, ziel).items() if k["status"] == "offen"]
        with self.als(None):
            for schluessel in offen:
                self.ok(backlog.kriterium_ergebnis_mensch("gruender", ziel, schluessel, status, "Messung im Test"))
        return offen

    def story_abgenommen(self, feature=None):
        import backlog
        story = self.story_berichtet(story=self.story_bereit(feature) if feature else None)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        return story

    # --- 0.13.0, Block 7: eine abgeschlossene Planung mit einem Ziel, das offen nach Planung ist (Vorfall vom 13.11.) ---

    def story_eingeplant(self, planung_id, feature, etappe):
        """Story zum Feature, bereit und eingeplant in den ersten Sprint von A1 in dieser Etappe (Phase C)."""
        import backlog
        import planung
        text = dict(was="Story", fuer_wen="Nutzer", wozu="Nutzen", konsequenz="Lücke", qualitaet="hoch")
        with self.als("a1-autor-1"):
            sid = self.ok(backlog.eintrag_anlegen("story", parent=feature, **text))["id"]
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(sid, "s1", "m", "urteil"))
            self.traeger_setzen(sid)  # 0.16.6 (Befund 1)
            self.ok(backlog.bereit_setzen(sid))
            with kern.lesen() as db:
                sprints = [s["id"] for s in planung._sprints(db, planung_id, "A1") if s["etappe"] == etappe]
            self.ok(planung.story_einplanen(sid, sprints[0] if sprints else self.ok(planung.sprint_anlegen(planung_id, etappe))["id"]))
        return sid

    def story_durch(self, story):
        """Eine bereite Story im aktiven Sprint bis zur Abnahme durch den T-PO."""
        import backlog
        self.story_berichtet(story=story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))

    def zwei_ziele_abgeschlossen(self, kosten=0.0, zielbudget=None):
        """Planung mit zwei Zielen über den echten Weg: za mit Feature fa in Etappe 1, zb mit fb in Etappe 2. Gruender nimmt za ab, bevor die Planung endet;
        zb bleibt bereit, also offen nach Planung. `kosten`: ein gebuchter Lauf an der Story sb (Ist der alten Planung). `zielbudget` (0.13.0, Block 7b):
        Budget von zb im Topf betrieb, gesetzt, solange die Planung läuft; es gilt also für sie."""
        import backlog
        import planung
        za, zb = self.ziel_bereit(), self.ziel_bereit()
        p = self.planung_offen(etappen=2)
        if zielbudget is not None:
            import controlling
            with self.als(None):
                self.assertEqual(self.ok(controlling.plan_setzen_mensch("gruender", "ziel", zb, "betrieb", zielbudget))["planung"], p)
        with self.als("einheit-a-po"):
            fa, fb = (self.ok(backlog.eintrag_anlegen("feature", "Feature", "Nutzer", "Nutzen", "Lücke", "hoch", parent=z, etappe=e, teams=["A1"]))["id"]
                      for z, e in ((za, "1"), (zb, "2")))
            for f in (fa, fb):
                self.ok(backlog.kriterium_setzen(f, "f1", "m", "zahl"))
                self.traeger_setzen(f)  # 0.16.6 (Befund 1)
                self.ok(backlog.bereit_setzen(f))
        self.einheiten_fertig(p)
        sa, sb = self.story_eingeplant(p, fa, 1), self.story_eingeplant(p, fb, 2)
        self.teams_fertig(p)
        self.planung_freigeben(p)
        self.story_durch(sa)
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(fa, messungen=self.feature_messungen(fa)))  # 0.16.6, Teil C: Messstand des getragenen Zielkriteriums
        self.ziel_messen(za)  # 0.16.6, Befund 11: Gruender misst das Muss, bevor er das Ziel abnimmt
        with self.als(None):
            self.ok(backlog.ziel_abnehmen_mensch("gruender", za))
        if kosten:
            self.lauf_buchen("run-alt", story=sb, kosten=kosten)
        self.story_durch(sb)
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(fb, messungen=self.feature_messungen(fb)))
        with kern.lesen() as db:
            self.assertEqual(planung._planung(db, p)["status"], "abgeschlossen")
        return {"p": p, "za": za, "zb": zb, "fa": fa, "fb": fb, "sa": sa, "sb": sb}

    def lauf_buchen(self, run="run-1", agent="a1-autor-1", story="", kette="", topf="betrieb", kosten=0.5, dauer_ms=3600000, is_error=False, ende="", ausloeser_code="test.hilfe"):
        import buchung
        ergebnis = {
            "is_error": is_error, "duration_ms": dauer_ms, "num_turns": 2, "total_cost_usd": kosten,
            "modelUsage": {"claude-haiku-5-5": {"inputTokens": 10, "outputTokens": 20, "cacheReadInputTokens": 1, "cacheCreationInputTokens": 2, "costUSD": kosten}},
            "permission_denials": [],
        }
        return self.ok(buchung.lauf_buchen(run, agent, "1", "claude-haiku-5-5", ergebnis, story=story, kette=kette, topf=topf, org_version="0.3.0", ende=ende, ausloeser_code=ausloeser_code))
