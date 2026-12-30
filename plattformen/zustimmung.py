"""Zustimmung des Architekten zu Versionen der Organisation (Entscheidungen 2026-11-11, E1–E3; mandates/unternehmensarchitekt.md@0.4, Eintrag 052).

Gegenstand ist ein Commit oder Tag im Produkt `organisation`, abgenommen vom T-PO eines Teams der Einheit O, mit grüner Pflichtprüfung für genau diesen Commit.
Im Verlauf darf auch die Story eines anderen Teams stecken, unter den Bedingungen aus `_fremde_story` und `SPERRE_FREMD` (S-1681).
Jede Bewegung des Hauptzweigs seit der Kopie des Gerüsts steht lückenlos in der Nachweiskette (Abnahme oder `./firma produkt integrieren`), und der Stand von
`geruest/` steckt in der Version. Die Einordnung ist deterministisch, kein Modell entscheidet: Verglichen wird der Baum des Commits mit dem Baum von `geruest/`
(HEAD), Datei für Datei über Modus und Blob, dazu die Versionsnummer in `model/organisation.yaml`. Im Rahmen: Zeile in `zustimmungen` (zugestimmt) und Nachweis.
Außerhalb: Zeile (ausserhalb), Freigabeantrag Art `organisation` an Gruender, Antwort REFUSED `ausserhalb_rahmen`. Eine Zustimmung wirkt in 0.11.0 nicht auf
`geruest/` (Übernahme ohne GitHub: E4, später).

Teil D (Gruender 2026-11-11: „Natürlich sollten alle Tests grün sein, bevor der Architekt zustimmen darf.“): Vor der Einordnung müssen die Prüfungen aus
`vor_zustimmung` (model/platforms.yaml) für genau diesen Commit grün sein, gelaufen vom Takt in der Sandbox des Prüflaufs (`testlauf`). Fehlt ein Ergebnis,
fordert `zustimmen` den Lauf an und verweigert; laufend, rot oder Infrastruktur verweigert ebenso. Ein Bericht eines Agenten oder ein Lauf außerhalb zählt nie.

Der Rahmen steht unten als Tabelle (`RAHMEN_BEREICHE`, `W0_MUSTER`, `IM_RAHMEN_CODE`, `AUSSERHALB`, `AUSNAHMEN`, `GRUENDUNG_MUSTER`, `SONDERREGELN`), nach
Gruenders Variante zu E1 und E3 (Teil R): Eine Lockerung durch Gruender ändert nur die Tabelle und ihre Tests. Diese Datei gehört selbst zu den Pfaden außerhalb des
Rahmens (A6): Der Architekt kann der Änderung seiner eigenen Einordnung nie zustimmen.
"""
import fnmatch
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unicodedata

import backlog
import freigabe
import integration
import kern
import kernbudget
import messlauf
import prueflauf

ORG_PRODUKT = "organisation"   # Teil A: Kopie des Gerüsts unter produkte/organisation, Herkunft geruest
ORG_EINHEIT = "O"
ORG_DATEI = "model/organisation.yaml"
VERSION_ZEILE = re.compile(r'^version:\s*"?(\d+)\.(\d+)\.(\d+)"?\s*(#.*)?$', re.M)
REF = re.compile(r"[0-9a-f]{7,40}|[A-Za-z0-9][A-Za-z0-9._/-]{0,99}")
FREIGABE_ID = re.compile(r"A-[0-9]{1,9}")
SHA = re.compile(r"[0-9a-f]{40}")
MODUS_VERBOTEN = ("120000", "160000")   # Symlink, Submodul
ZEIGEN_MAX = 50
ZEIGEN_STANDARD = 20  # Eintrag 054: so viele Zustimmungen zeigt `./firma zustimmungen` ohne --alle
COMMIT_ANGABE = re.compile(r"[0-9a-f]{7,40}")  # `./firma zustimmungen --commit`: Anfang eines SHA
ERGEBNISSE = ("zugestimmt", "ausserhalb", "freigegeben", "abgelehnt")
ARTEN = ("neu", "geaendert", "geloescht")
# Teil D: Zustände eines Zustimmungslaufs. Ein `fehler` mit einem Grund aus TESTLAUF_INFRA erlaubt eine neue Anforderung für denselben Commit; jeder andere
# `fehler` (zeitlimit, ausgabe_zu_gross, prozess_ueberlebt) verursacht der Code der Version, er zählt wie rot.
TESTLAUF_ZUSTAENDE = ("angefordert", "laeuft", "gruen", "rot", "fehler")
# `lauf_abgebrochen`: Der Takt brach während des Laufs ab. `lauf_ohne_wirkung`: Der Takt konnte die Anforderung MAX_VERSUCHE-mal nicht ausführen (takt.py).
# Eintrag 054: dieselbe Menge gilt für Messläufe und steht darum in `prueflauf` (SUITE_INFRA).
TESTLAUF_INFRA = prueflauf.SUITE_INFRA
TESTLAUF_HINWEIS = "Der Takt führt die Suiten in der Sandbox aus, je Takt eine; danach erneut zustimmen. Stand: `zustimmungen` (testlaeufe)."

# --- Der Rahmen als Tabelle ------------------------------------------------
# Eintrag 052, Teil R: Gruenders Variante zu E1 und E3 („2 Vorschlag“, 2026-11-11). Außerhalb liegen nur Invarianten, Prinzipien und der Rahmen selbst, die Mandate
# von Architekt und Stab, Rechte über das Muster hinaus, Budgets, alles nach außen, Sicherheit und eine neue Hauptnummer. Jeder Text einer Regel nennt ihren Grund.
# Muster: Text nach fnmatch über den ganzen Pfad (`*` passt auch über `/`) oder ein regulärer Ausdruck (ganzer Pfad). Regeln außerhalb (W0_MUSTER, AUSSERHALB,
# A9) vergleichen Texte ohne Groß- und Kleinschreibung (ein Checkout auf macOS oder Windows kennt sie nicht); ihre regulären Ausdrücke tragen dafür `re.I`.
# Jeder reguläre Ausdruck der Tabelle trägt `re.S`, damit `.` auch einen Zeilenumbruch trifft; ein Pfad mit Steuerzeichen ist ohnehin unklar (W0, `_unklar`).
# Bereiche und Ausnahmen vergleichen mit: Im Zweifel liegt ein Pfad außerhalb. Pfade, die sich mit einem anderen Pfad im Basisbaum oder in der Version nur in
# Groß- und Kleinschreibung oder Unicode-Form unterscheiden (auch ein Ordner davor), legte ein solcher Checkout übereinander; sie sind W0.

# Bereiche, in denen eine Änderung überhaupt im Rahmen liegen kann. Alles andere ist W0, auch neue Ordner auf oberster Ebene und README.md: Die Wurzel-CLAUDE.md
# importiert sie mit `@README.md`, Claude Code lädt ihren Text also als Anweisung (Prüfung zu Teil R; `test_importe_von_claude_md_ausserhalb` hält das fest).
RAHMEN_BEREICHE = ("adr/", "bootstrap/", "kpis/", "mandates/", "model/", "operator/", "plans/", "plattformen/", "playbooks/", "risks/", "structure/", "templates/")

# W0: der Rahmen selbst. Außerhalb der Bereiche liegen unternehmensmodell/ (Invarianten, Designregeln), decisions/, policies/, legal/, beirat/, CLAUDE.md, README.md
# und neue Ordner. In den Bereichen dazu: die Versionsregel (B-K4); Anweisungen und Einstellungen, die Claude Code in jeder Tiefe selbst lädt (CLAUDE.md,
# CLAUDE.local.md, AGENTS.md, .mcp.json, .claude/), samt dem Entwurf internes Dokument, den Gruender als CLAUDE.md übernimmt; Git-Steuerdateien (Name beginnt
# mit .git, etwa .gitattributes: export-ignore wirkt auf `git archive` im Prüflauf); Einstellungen, die Test-Runner, Shell und Editor beim Öffnen oder Testen
# selbst laden (pytest.ini, tox.ini, setup.cfg, pyproject.toml, .envrc, .env, .vscode/, .idea/): Sie wählen Tests ab oder starten Befehle wie conftest.py;
# geänderte oder gelöschte ADRs, denn ein angenommener ADR ist eine Entscheidung (ADR-0003 legt Identitäten und die Merge-Ausnahme fest).
W0 = ("W0", "Rahmen der Invarianten, Designregeln und Richtung Gruender (unternehmensmodell/, decisions/, policies/, legal/, beirat/, CLAUDE.md, README.md, neue Ordner, "
            "Versionsregel, Pfade in zweiter Schreibweise; Anweisungs- und Einstellungsdateien von Claude Code, Test-Runner, Shell und Editor und Git-Steuerdateien "
            "in jeder Tiefe, weil sie Agenten, Tests und Prüflauf steuern; geänderte oder gelöschte ADRs, weil ein angenommener ADR eine Entscheidung ist)")
W0_MUSTER = ("bootstrap/repo-inhalt-und-sicherung.md", "operator/CLAUDE-entwurf.md",  # paket-wirkwert: Muster der Klasse W0, die Datei ist privat
             re.compile(r"(?:.*/)?(?:CLAUDE\.md|CLAUDE\.local\.md|AGENTS\.md|\.mcp\.json)", re.I | re.S),
             re.compile(r"(?:.*/)?\.claude/.*", re.I | re.S),
             re.compile(r"(?:.*/)?\.git[^/]*(?:/.*)?", re.I | re.S),
             re.compile(r"(?:.*/)?(?:pytest\.ini|tox\.ini|setup\.cfg|pyproject\.toml|\.envrc|\.env|\.vscode/.*|\.idea/.*)", re.I | re.S),
             "adr/*")

# Folge der Einordnung (Eintrag 052; je Datei und Modul in plattformen/OFFEN.md, e052-7 und e052-19): Jedes Plattformmodul trägt eine Kontrolle oder läuft
# als MCP-Server mit vollem Zugriff auf `firma.sqlite` und `nachweis.jsonl`; geprüft wird der Code der neuen Version, nicht der heutige. operator/*.py startet
# Gruender mit seinen eigenen Rechten. Darum bleibt jede Python-Datei und jede ausführbare Datei außerhalb (A6), außer den Tests. „Übriger Plattform-Code“ ist
# heute leer.
# IM_RAHMEN_CODE: Pfade (Muster wie in AUSSERHALB), deren Änderung Gruender in den Rahmen nimmt, mit einer Zeile je Modul, sobald Kontrolle und Ablauf in getrennten
# Prozessen mit eigener Datengrenze laufen (OFFEN e052-19). Die Ausnahme gilt nur für die Art `geaendert`: Eine neue Python-Datei überdeckte in einem Ordner auf
# sys.path ein Modul der Standardbibliothek oder der Firma, eine gelöschte nähme einen Server. Eine Änderung dieser Tabelle ist selbst A6, also Gruenders Entscheidung.
IM_RAHMEN_CODE = ()

# (Regel, Text, Muster)
AUSSERHALB = (
    ("A1", "Mandat des Architekten (samt Agent, Blueprint und Skill): Er stimmt nie der Änderung seines eigenen Mandats zu", (
        "mandates/unternehmensarchitekt.md", "model/agents/unternehmensarchitekt.yaml", "model/blueprints/unternehmensarchitekt.yaml", "operator/skills/coase-architect/*")),
    ("A2", "Mandat und Rahmen des Stabs: seine Grenzen setzt nur Gruender (E1)", ("mandates/stabs-agent.md", "model/agents/stabs-agent.yaml", "model/blueprints/stabs-agent.yaml", "model/rahmen-stabs-agent.yaml")),
    ("A3", "Prinzipien, unumstößliche Regeln, Unvereinbarkeiten, Ausnahmen, Gate-Regeln: Prinzipien und Invarianten ändert nur Gruender (E1)", ("model/principles.yaml", "model/policies/*", "model/exceptions.yaml", "model/gates/*")),
    ("A4", "Autonomiestufen und Decken der Codes, auch je Beziehung (autonomy, ceiling, max_auto_per_day; Invarianten 2 und 8)", ("model/codes.yaml", "model/relationships/*")),
    ("A5", "Plattformen, Modelle, Pflichtprüfungen, Prüfumgebung, alles nach außen (START.md: Gruender kopiert daraus Befehle mit Außenwirkung, etwa die URL für "
           "--austausch-remote, und die Befehle für Vertrauen und Wiederherstellung; operator/README.md: Gruender übernimmt daraus Berechtigungen der Session)",
     ("model/platforms.yaml", "model/abschnitte/*", "model/dienstleister.yaml",  # S-1495 (Vorlage v0.4, Bau 1): nur mit Freigabe des Gründers
      "model/dienstleister_einheiten.yaml",  # S-1500: die zugelassenen Einheiten, wie das Register
      "plattformen/plattformschalter.json","model/werkzeug_positivliste.json","model/pruefumgebung*.txt", "bootstrap/START.md", "operator/README.md")),
    ("A6", "Rechte und Sicherheit: jeder ausführbare Code samt Bytecode und ausführbarer Dateien, denn jedes Plattformmodul läuft mit vollem Zugriff auf die Firma, "
           "und Gruender startet operator-Skripte mit seinen Rechten; dazu Blueprints, Agentendateien, Vorlagen der Firma und der Linter",
     ("model/blueprints/*", "model/agents/*", "*.py", "*.pyw", "*.pyz", "*.sh", "*.cmd", "*.pyc", "*.pyo", "*/__pycache__/*", "*.pth", "*.so", "*.pyd", "*.ps1", "*.bat", "*.exe",
      "bootstrap/vorlagen/*", "operator/uebergabe/linter/*")),
    ("A7", "Budgets (auch die Zeile budget: einer Einheit oder eines Teams): Geld gibt nur Gruender frei (E1)", ("plans/budget*", "plans/backup/budget*")),
    ("A8", "Struktur: Einheiten und Teams (wer T-PO, T-AM und T-UT ist, Budget); neu nur auf Gruenders Auftrag, je Auftrag einmal", ("model/units/*", "model/teams/*")),
)
# Tests im Rahmen: genau eine Ebene tief, nur `test_*.py` und die drei Hilfsdateien, nur neu oder geändert. conftest.py, *.pth, __init__.py, *.sh, Bytecode und
# Unterordner in den Testordnern bleiben außerhalb (sie liefen beim nächsten Testlauf mit Gruenders Rechten oder wählten Tests ab). Gelöschte Tests: A11.
# Jedes Muster erfasst eine Suite aus `vor_zustimmung` (test_zustimmung.py, `test_jede_test_ausnahme_laeuft_vor_der_zustimmung`). Unter bootstrap/ selbst nur
# bootstrap/test_ende_zu_ende.py und nur geändert (A6_AUSNAHMEN_GEAENDERT): Sie läuft in org-bootstrap über bootstrap/tests/test_ende_zu_ende_lauf.py. Jede
# andere bootstrap/test_*.py führte keine Suite aus, sie läge ungeprüft im Rahmen (blinde Prüfung 0.11.0, B4).
A6_AUSNAHMEN = (re.compile(r"plattformen/tests/test_[A-Za-z0-9_]+\.py", re.S), re.compile(r"bootstrap/tests/test_[A-Za-z0-9_]+\.py", re.S),
                "plattformen/tests/hilfe.py", "plattformen/tests/falsches_claude.py", "bootstrap/tests/bootstrap_hilfe.py")
A6_AUSNAHMEN_GEAENDERT = ("bootstrap/test_ende_zu_ende.py",)
A6_MODUS = ("100755",)   # ausführbare Datei, auch ohne Endung: immer A6, auch in den Testordnern und nie über die Gründung
A11_MUSTER = (*A6_AUSNAHMEN, *A6_AUSNAHMEN_GEAENDERT, re.compile(r"(?:.*/)?test_[^/]*\.py", re.I | re.S))   # gelöscht: jede Testdatei, auch außerhalb der Testordner
ENTSCHEIDUNG_NEU = re.compile(r"decisions/system/\d{4}-\d{2}-\d{2}-\d{3}-[a-z0-9-]+\.md", re.S)
ADR_NEU = re.compile(r"adr/\d{4}-[a-z0-9-]+\.md", re.S)   # benannt wie die ADRs im Baum; anders benannt bleibt W0 (wie bei den Entscheidungseinträgen)

# Neue Agentendateien aus Gruenders Auftrag (A8 Gründung, F7): nur diese Paare aus Blueprint und Kettenglied, also Rollen von Teams und Einheiten mit normalem Profil.
# Regel für die K4-Blueprints, gleich für alle elf: Profil umsetzung_code oder umsetzung_text (bei allen erfüllt), `autonom` und `freigabe` ohne irreversible
# Handlung, kein Sonderweg im Code, und die Rolle wirkt nicht selbst in einer Kategorie außerhalb des Rahmens (laufende Plattformen und Sicherheit, Budgets und
# Abrechnung, Vorgaben, Prüfung, nach außen). Im Rahmen danach:
#   organisationsentwickler (org.change.implement, linter.run, test.self.run): ändert nie das laufende Gerüst; jede Version geht durch `zustimmen`, und Code
#   und Blueprints sind dort immer A6. referenz-implementierer (code.change.propose, test.self.run; merge.main.request nur als Freigabe): arbeitet im Produkt
#   des Teams.
# Nicht in der Liste (nur wegen ihres Gegenstands, Rechte und Werkzeuge sind gewöhnlich; Gruender nimmt jede mit einer Zeile auf):
#   chaos-agent (chaos.inject.approved: stört das laufende System), controller (billing.draft, controlling.adjustment.publish: Budgets und Abrechnung),
#   governance-referent (policy.draft, policy.release: Vorgaben), konformitaetspruefer (finding.create, suite.rule.change: Prüfung für A1),
#   plattform-entwickler (platform.develop, platform.activate: betreibt und aktiviert die laufenden Plattformen, Sicherheit in Q3), support-triage
#   (support.answer.send, customer.config.change, Kundenfreitext: nach außen), vertrieb-referent (outreach.send, content.publish: nach außen).
# Nicht in der Liste mit eigenem Grund: reparatur-agent (selffix.pr.create; rahmen.repair.request schickt der Einheit an ihren ersten Reparatur-Agenten, ein
#   Sonderweg im Code), spec-autor (irreversible Handlung spec.release.publish, R3: Veröffentlichung).
# Nie: unternehmensarchitekt (ARCH), stabs-agent (DEC), pruefer (K5), abnahmepruefer (GRE), fehlerinjektion (INJ), scout (K2, keine Rolle eines Tandems).
GRUENDUNG_MUSTER = (("team-po", "K2"), ("team-teamcoach", "K5A"), ("einheit-po", "K2"), ("einheit-teamcoach", "K5A"),
                    ("organisationsentwickler", "K4"), ("referenz-implementierer", "K4"))
GRUENDUNG_TANDEM = ("einheit-po", "einheit-teamcoach")   # Tandem einer neuen Einheit: `team: null`; alle anderen gehören zu einem neuen Team

# Form neuer Dateien einer Gründung (Prüfung zu Teil R): zeilenweise ohne YAML, aber so eng, dass ein YAML-Leser dieselben Schlüssel und Werte sieht. Erlaubt sind
# nur diese Schlüssel in Spalte 0, je einmal; eingerückt nur unter einem Block. Art: "kennung" (ohne Anführung, `null` oder leer heißt keiner), "liste"
# ([a, b]), "wert" (einzeilig, ohne Anker, Alias, Tag, Blockskalar, einfache Anführung, Maskierung oder offene Klammer), {Schlüssel: Art} (Block, je Zeile
# zwei Leerzeichen eingerückt), "eintraege" (`  - schluessel: wert`, `    schluessel: wert`). Was hier fehlt, liegt außerhalb: an Agenten `rechte`,
# `werkzeuge`, `modell`, `faehigkeiten` (Fachreviewer über das Muster hinaus), `mandat_text` (wörtlich im Systemprompt); an Teams `besetzung`; an Einheiten und
# Teams `budget` (zusätzlich A7) und `aufwandsgrenze`.
GRUENDUNG_FORM = {
    "agents": {"id": "kennung", "blueprint": "kennung", "team": "kennung", "unit": "kennung", "chain_link": "kennung", "mandate": "wert", "identity": "wert",
               "model_family": "wert", "responsible_human": "wert", "kill_switch": "wert", "perspective": "wert", "profil": "wert", "incompatible_with": "wert",
               "status": "wert", "zweck": "wert"},
    "teams": {"id": "kennung", "unit": "kennung", "zweck": "wert", "status": "wert", "po_agent": "kennung", "teamcoach_agent": "kennung", "umsetzung": "liste",
              "mandate": "wert", "produkte": "liste", "risikoklassen": "liste", "business_case": {"kostenstelle": "wert"}},
    "units": {"id": "kennung", "name": "wert", "linie": "wert", "status": "wert", "tandem": {"po_agent": "kennung", "teamcoach_agent": "kennung"},
              "teams": "liste", "korridor_ref": "wert", "mehrwertfunktionen": "eintraege"},
}

# (Regel, die aufgehoben wird, Text, Muster, Arten der Änderung, Bedingung). Bedingung None: immer; "auftrag": neue Einheit oder neues Team, dessen Kennung
# (Dateiname ohne .yaml) in `strukturen` des erteilten Auftrags steht, in der Form aus GRUENDUNG_FORM, siehe `_struktur_neu`; "gruendung": neue Agentendatei
# einer solchen Struktur, siehe `_gruendung`; "teams": nur die Zeile `teams:` der Einheit wächst um neue Teams aus `strukturen`, siehe `_teams_ergaenzt`.
AUSNAHMEN = (
    ("W0", "neuer Entscheidungseintrag", (ENTSCHEIDUNG_NEU,), ("neu",), None),
    ("W0", "neuer ADR", (ADR_NEU,), ("neu",), None),
    ("A6", "Tests", A6_AUSNAHMEN, ("neu", "geaendert"), None),
    ("A6", "Ende-zu-Ende-Test unter bootstrap/, nur geändert (läuft in org-bootstrap)", A6_AUSNAHMEN_GEAENDERT, ("geaendert",), None),
    ("A6", "übriger Plattform-Code, von Gruender benannt (IM_RAHMEN_CODE)", IM_RAHMEN_CODE, ("geaendert",), None),
    ("A6", "neue Agentendatei eines neuen Teams oder einer neuen Einheit aus Gruenders Auftrag, Paar aus GRUENDUNG_MUSTER, Blueprint unverändert, nur Schlüssel aus "
           "GRUENDUNG_FORM", ("model/agents/*.yaml",), ("neu",), "gruendung"),
    ("A8", "Gründung auf Gruenders Auftrag (Art architekt mit strukturen): neue Einheit oder neues Team in der Form aus GRUENDUNG_FORM, besetzt nur mit neuen Agenten "
           "dieser Struktur", ("model/units/*.yaml", "model/teams/*.yaml"), ("neu",), "auftrag"),
    ("A8", "Einheit: nur die Zeile teams: um neue Teams aus Gruenders Auftrag ergänzt", ("model/units/*.yaml",), ("geaendert",), "teams"),
)

# Regeln ohne Pfadmuster, in dieser Reihenfolge nach AUSSERHALB.
SONDERREGELN = (
    ("A9", "Organisation: jede Zeile in model/organisation.yaml außer der Versionszeile (Planungsgrenzen, erste Linie: Richtung Gruender)"),
    ("A10", "Dateiart: Symlink oder Submodul, denn ihr Ziel liegt außerhalb des verglichenen Baums"),
    ("A11", "Tests gelöscht: Vor einer Zustimmung müssen alle Tests grün sein (Gruender, 2026-11-11); eine Version darf das nicht durch Löschen erreichen"),
    ("A12", "Wort von Gruender: neuer Entscheidungseintrag oder ADR, der Gruender nennt. Ein solcher Eintrag trägt nach dem Mandat Gruenders Ausnahmen, und nur Gruender "
            "bestätigt sein eigenes Wort"),
    ("V1", "neue Hauptnummer: Sie entscheidet nur Gruender (E1)"),
)

# Diese Schlüssel überlagern den Blueprint (kern.profil_von, kern.modell_von, hr, fachreview.kann, profile._mandat). GRUENDUNG_FORM lässt sie oben nicht zu;
# als Schlüssel auch in einem Wert (`profil: {modell: x}`) liegt die Datei im Zweifel außerhalb. Als Wort in einem Text („Modell und Mandate“) nicht.
AGENT_RECHTE = re.compile(r"\b(rechte|werkzeuge|modell|faehigkeiten|mandat_text)\b[\"']?[ \t]*:", re.I)
AGENT_ID = re.compile(r"[a-z][a-z0-9-]{0,63}")
FORM_OBEN = re.compile(r"([a-z_]+):((?: .*)?)")
FORM_BLOCK = re.compile(r"  ([a-z_]+):((?: .*)?)")
FORM_EINTRAG = re.compile(r"(?:  - |    )([a-z_]+):((?: .*)?)")
FORM_KENNUNG = re.compile(r"(?!(?:yes|no|true|false|on|off|null)$)[A-Za-z][A-Za-z0-9._@-]*", re.I)   # beginnt mit Buchstaben, kein Wahrheitswert von YAML
FORM_LISTE = re.compile(r"\[ *([A-Za-z][A-Za-z0-9._-]*(?: *, *[A-Za-z][A-Za-z0-9._-]*)*)? *\]")
FORM_ZEICHEN = ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")   # außer \n: YAML liest \r, \x85, U+2028 und U+2029 als Zeilenende, re.M nicht
MANDAT = re.compile(r"(mandates/[a-z0-9][a-z0-9-]*\.md)@[0-9][0-9.]*")
BLUEPRINT_VERSION = re.compile(r'^version:[ \t]*"?([0-9][0-9.]*)"?[ \t]*(#.*)?$', re.M)
TEAMS_ZEILE = re.compile(r"teams:[ \t]*\[([A-Za-z0-9, \t]*)\]([ \t]*#.*)?")
TEAMS_LOSE = re.compile(r"^[ \t]*[\"']?teams[\"']?[ \t]*:", re.M)
BUDGET_ZEILE = re.compile(r"[ \t]*[\"']?budget", re.I)
STRUKTUR = re.compile(r"[A-Z][0-9]{0,2}")   # wie freigabe.STRUKTUR
# Auf dem gefalteten Text (`_gefaltet`): die neutralen Wörter für den Gründer, auch als Wortteil (im Zweifel außerhalb),
# und am Wortanfang gesperrt oder mit Zeichen dazwischen. Umlautpunkte nimmt die Faltung vorher weg.
GRUENDER = re.compile(r"grunder|gruender|founder|(?<![a-z0-9])g[^a-z0-9]*r[^a-z0-9]*u(?:[^a-z0-9]*e)?[^a-z0-9]*n[^a-z0-9]*d[^a-z0-9]*e[^a-z0-9]*r")


# --- Git -------------------------------------------------------------------

def _repo():
    repo = kern.home() / "produkte" / ORG_PRODUKT
    if not (repo / ".git").exists():
        raise kern.Verweigert("produkt_unbekannt", produkt=ORG_PRODUKT)
    return repo


def _commit(repo, version):
    if not REF.fullmatch(version) or version.startswith("-"):
        raise kern.Verweigert("version_ungueltig")
    antwort = integration._git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{version}^{{commit}}")
    commit = antwort.stdout.strip()
    if antwort.returncode != 0 or not SHA.fullmatch(commit):
        raise kern.Verweigert("version_unbekannt", version=version)
    return commit


def _vorfahr(repo, alt, neu):
    return integration._git(repo, "merge-base", "--is-ancestor", alt, neu).returncode == 0


def _im_hauptzweig(repo, commit):
    zweig = integration.hauptzweig(ORG_PRODUKT)
    if not zweig:
        raise kern.Verweigert("kein_hauptzweig", produkt=ORG_PRODUKT)
    if not _vorfahr(repo, commit, f"refs/heads/{zweig}"):
        raise kern.Verweigert("nicht_im_hauptzweig", zweig=zweig)
    return zweig


def _kette(repo, zweig, commit):
    """B-K1: Start ist der Commit aus `integration.produkt_anlegen` (herkunft geruest). Jede Bewegung des Hauptzweigs danach steht in `backlog.abnehmen`
    (`hauptzweig`), `integration.vorspulen` oder `integration.geruest_vorgespult` (`produkte`; Notfallpatch 0.19.0-2, Entscheidung 087), je Schritt {produkt,
    zweig, alt, neu}, lückenlos: `alt` gleich dem `neu` davor. Der Hauptzweig
    steht jetzt auf dem letzten `neu`, und die Version ist eines davon oder der Start. Sonst hat jemand den Hauptzweig ohne Nachweis bewegt."""
    eintraege = [e for e in kern.nachweise_lesen() if e.get("ergebnis") == "DECIDED"]
    start = max((i for i, e in enumerate(eintraege) if e["art"] == "integration.produkt_anlegen" and e["daten"].get("produkt") == ORG_PRODUKT
                 and e["daten"].get("herkunft") == "geruest"), default=None)
    if start is None:
        raise kern.Verweigert("hauptzweig_ohne_nachweis", commit=commit, ursache="keine_kopie_des_geruests")
    stand = eintraege[start]["daten"].get("commit")
    staende = {stand}
    for e in eintraege[start + 1:]:
        feld = {"backlog.abnehmen": "hauptzweig", "integration.vorspulen": "produkte", "integration.geruest_vorgespult": "produkte"}.get(e["art"])
        schritte = e["daten"].get(feld) if feld else None
        for schritt in schritte if isinstance(schritte, list) else []:
            if not isinstance(schritt, dict) or schritt.get("produkt") != ORG_PRODUKT:
                continue
            if schritt.get("alt") != stand:
                raise kern.Verweigert("hauptzweig_ohne_nachweis", commit=schritt.get("alt"), ursache="luecke_vor_schritt", nachweis=e["seq"])
            stand = schritt.get("neu")
            staende.add(stand)
    kopf = integration._git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{zweig}^{{commit}}").stdout.strip()
    if kopf != stand:
        raise kern.Verweigert("hauptzweig_ohne_nachweis", commit=kopf, ursache="hauptzweig_weiter_als_nachweis")
    if commit not in staende:
        raise kern.Verweigert("hauptzweig_ohne_nachweis", commit=commit, ursache="version_kein_stand_des_hauptzweigs")


def _unklar(pfad):
    """Unklar heißt W0. Dazu jeder Pfad mit einem Steuerzeichen (Kategorie Cc, auch \\n, \\r, \\t): Git und APFS erlauben es im Namen, und ein Muster
    der Tabelle sähe den Pfad sonst anders (blinde Prüfung 0.11.0, B5)."""
    return "\\" in pfad or pfad.startswith("/") or ".." in pfad.split("/") or not pfad or any(unicodedata.category(z) == "Cc" for z in pfad)


def _baum(ordner, ref, grund="geruest_unlesbar"):
    """{pfad: (modus, sha)} über `ls-tree -r -z`. Datensätze `<modus> <typ> <sha>\\t<pfad>`, getrennt durch \\0."""
    antwort = integration._git(ordner, "ls-tree", "-r", "-z", "--full-tree", ref)
    if antwort.returncode != 0:
        raise kern.Verweigert(grund)
    baum = {}
    for satz in antwort.stdout.split("\0"):
        if not satz:
            continue
        kopf, _, pfad = satz.partition("\t")
        teile = kopf.split(" ")
        baum[pfad] = (teile[0], teile[2] if len(teile) > 2 else "")
    return baum


def _datei(ordner, ref, pfad):
    antwort = integration._git(ordner, "cat-file", "blob", f"{ref}:{pfad}")
    return antwort.stdout if antwort.returncode == 0 else None


def _version(text, seite):
    treffer = VERSION_ZEILE.findall(text or "")
    if len(treffer) != 1:
        raise kern.Verweigert("version_unlesbar", seite=seite)
    return tuple(int(t) for t in treffer[0][:3])


def _als_text(version):
    return ".".join(str(t) for t in version)


# --- Herkunft ----------------------------------------------------------------

def _story(db, commit, m):
    teams = m["units"].get(ORG_EINHEIT, {}).get("teams", [])
    for zeile in db.execute("SELECT e.* FROM berichtsstaende b JOIN eintraege e ON e.id = b.story AND e.runde = b.runde "
                            "WHERE b.produkt = ? AND b.commit_hash = ? AND e.ebene = 'story' ORDER BY b.rowid DESC", (ORG_PRODUKT, commit)):
        if zeile["status"] == "abgenommen" and zeile["team"] in teams and zeile["abgenommen_von"] == m["teams"].get(zeile["team"], {}).get("po_agent"):
            return dict(zeile)
    raise kern.Verweigert("version_nicht_abgenommen", commit=commit)


def _pflicht_gruen(db, eintrag, commit, m):
    ids = prueflauf.produkt_pruefungen(m).get(ORG_PRODUKT, [])
    if not ids:
        raise kern.Verweigert("ohne_pflichtpruefung", produkt=ORG_PRODUKT)
    fehlen = []
    for pid in ids:
        zeile = db.execute("SELECT ergebnis, commit_hash FROM prueflaeufe WHERE story = ? AND runde = ? AND kriterium = ? AND produkt = ? ORDER BY rowid DESC LIMIT 1",
                           (eintrag["id"], eintrag["runde"], prueflauf.PFLICHT + pid, ORG_PRODUKT)).fetchone()
        if zeile is None or zeile["ergebnis"] != "gruen" or zeile["commit_hash"] != commit:
            fehlen.append(prueflauf.PFLICHT + pid)
    if fehlen:
        raise kern.Verweigert("pflichtpruefung_fehlt", kriterien=fehlen)


def _autoren(db, eintrag):
    """Wer an der Story mitgearbeitet hat: Berichte, Ersteller und Prüfer der Story."""
    pruefer = {z["agent"] for z in db.execute("SELECT DISTINCT agent FROM pruefungen WHERE eintrag = ?", (eintrag["id"],))}
    return backlog._autoren(db, eintrag["id"]) | {eintrag["ersteller"]} | pruefer


# S-1681 (Wortlaut des Gründers vom 27.12.2026): Eine Story eines anderen Teams darf in der Version stecken, wenn ihr eigener T-PO sie abgenommen hat und die
# Prüfung der Prüfzelle vorliegt, aber nie, wenn sie Mandate, Richtlinien, Anweisungen oder diese Regel selbst ändert: Dann entscheidet der Gründer.
# Muster wie in AUSSERHALB, ohne Groß- und Kleinschreibung verglichen. Dazu sperrt `_gesperrte_pfade` neue Ordner auf oberster Ebene und unklare Pfade.
SPERRE_FREMD = (
    # Mandate und Richtlinien
    "mandates/*", "policies/*", "model/policies/*", "model/principles.yaml", "model/exceptions.yaml", "model/gates/*", "model/rahmen-stabs-agent.yaml",
    "model/agents/*", "model/blueprints/*", "model/teams/*", "model/units/*", "model/codes.yaml", "model/relationships/*", "model/norms/*",
    "model/verantwortung.yaml", "model/mandatsblock.json", "plattformen/mandatsblock.py", "unternehmensmodell/*", "decisions/*", "adr/*", "legal/*",
    "beirat/*", "playbooks/*", "templates/gruendung/*", "templates/blueprint-*/*", "operator/skills/*", "bootstrap/vorlagen/*", "README.md",
    *(muster for muster in W0_MUSTER if isinstance(muster, str)),  # einzelne Dateien und Ordner der Klasse W0
    # Anweisungen und Einstellungen von Claude Code in jeder Tiefe
    re.compile(r"(?:.*/)?(?:CLAUDE\.md|CLAUDE\.local\.md|AGENTS\.md|\.mcp\.json)", re.I | re.S),
    re.compile(r"(?:.*/)?\.claude(?:/.*)?", re.I | re.S),
    # alle Muster der Gruppen A1, A2 und A3
    *(muster for regel, _, je_regel in AUSSERHALB if regel in ("A1", "A2", "A3") for muster in je_regel),
    # diese Regel und ihre Tests
    "plattformen/zustimmung.py", "plattformen/tests/test_zustimmung*.py",
)


def _gesperrte_pfade(alt, neu):
    """S-1681: Die Pfade zwischen zwei Bäumen, die eine fremde Story nicht ändern darf: neu, geändert, gelöscht und umbenannt (alter und neuer Pfad). Im
    Zweifel gesperrt: unklare Pfade, Zeichen außerhalb von ASCII, zweite Schreibweise, Symlink und Submodul, neuer Ordner auf oberster Ebene."""
    kollisionen = _kollisionen(alt, neu)
    ordner = {_schluessel(p.split("/")[0]) for p in alt if "/" in p}
    return sorted(pfad for pfad in _aenderungen(alt, neu)
                  if _unklar(pfad) or not pfad.isascii() or _kollidiert(pfad, kollisionen)
                  or any(seite.get(pfad, ("",))[0] in MODUS_VERBOTEN for seite in (alt, neu))
                  or ("/" in pfad and _schluessel(pfad.split("/")[0]) not in ordner)
                  or any(_passt(pfad, muster, gross_klein=False) for muster in SPERRE_FREMD))


def _schritte_je_story():
    """({story: [(alt, neu)]}, {story: {commit}}) aus der Nachweiskette: die Bewegungen des Hauptzweigs von `organisation` je Story (wie `_kette`) und die
    Commits, die der T-UT der Story mit `commit_erstellen` angelegt hat."""
    felder = {"backlog.abnehmen": ("id", "hauptzweig"), "integration.vorspulen": ("story", "produkte")}
    je_story, commits = {}, {}
    for e in kern.nachweise_lesen():
        if e.get("ergebnis") == "DECIDED" and e["art"] == "backlog.commit_erstellen" and e["daten"].get("produkt") == ORG_PRODUKT:
            commits.setdefault(e["daten"].get("story"), set()).add(e["daten"].get("commit"))
        if e.get("ergebnis") != "DECIDED" or e["art"] not in felder:
            continue
        kennung, feld = felder[e["art"]]
        for schritt in e["daten"].get(feld) if isinstance(e["daten"].get(feld), list) else []:
            if isinstance(schritt, dict) and schritt.get("produkt") == ORG_PRODUKT:
                je_story.setdefault(e["daten"].get(kennung), []).append((schritt.get("alt"), schritt.get("neu")))
    return je_story, commits


def _fremde_story(db, repo, zeile, m, nachweise, vorfahren):
    """S-1681: Warum die abgenommene Story eines anderen Teams (oder mit falschem Abnehmer) die Version sperrt, als (ursache, pfade); None: zulässig.
    Was sie geändert hat, sind die Schritte, mit denen sie den Hauptzweig bewegt hat; ohne Schritt bis zu ihrem Stand ist das unbekannt (Sperre). Ebenso,
    wenn einer ihrer Commits in der Version steckt (`vorfahren`), aber mit dem Schritt einer anderen Story hineinkam (etwa als Bündel): Ihr eigener Schritt
    ist dann leer oder zeigt nur den Rest."""
    team = m["teams"].get(zeile["team"])
    if zeile["team"] in m["units"].get(ORG_EINHEIT, {}).get("teams", []) or not team or zeile["abgenommen_von"] != team.get("po_agent"):
        return "abnehmer", []
    if db.execute("SELECT 1 FROM pruefungen WHERE eintrag = ? AND runde = ? AND stufe = 'aussen'", (zeile["id"], zeile["runde"])).fetchone() is None:
        return "ohne_pruefzelle", []
    schritte, commits = nachweise
    eigene = schritte.get(zeile["id"], [])
    if zeile["stand"] not in {neu for _, neu in eigene} or not all(SHA.fullmatch(str(c)) for schritt in eigene for c in schritt):
        return "ohne_nachweis", []
    gebracht = set()
    for alt, neu in eigene:
        antwort = integration._git(repo, "rev-list", f"{alt}..{neu}")
        if antwort.returncode != 0:
            return "ohne_nachweis", []
        gebracht |= set(antwort.stdout.split())
    if (commits.get(zeile["id"], set()) & vorfahren) - gebracht:
        return "ohne_nachweis", []
    pfade = {p for alt, neu in eigene for p in _gesperrte_pfade(_baum(repo, alt, "version_unbekannt"), _baum(repo, neu, "version_unbekannt"))}
    return ("gesperrte_pfade", sorted(pfade)) if pfade else None


def _geruest_stand():
    """Commit des laufenden Gerüsts, von der Plattform selbst gelesen, nie aus einer Angabe des Aufrufers; "", wenn er sich nicht bestimmen lässt."""
    kopf = integration._git(kern.geruest(), "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    stand = kopf.stdout.strip()
    return stand if kopf.returncode == 0 and SHA.fullmatch(stand) else ""


def _herkunft(db, repo, commit, m, wer, basis_commit):
    """Der Baumvergleich ist kumulativ: Jede abgenommene Story, deren Stand in der Version steckt, zählt, nicht nur die letzte.
    S-1743: Als fremd geprüft wird nur, was neu ist, also nicht schon im laufenden Gerüst (`basis_commit`) steckt. Ohne diesen Stand oder wenn er nicht im
    Verlauf der Version liegt, wird alles geprüft. Autor ≠ Zustimmender gilt für den ganzen Verlauf."""
    antwort = integration._git(repo, "rev-list", commit)
    if antwort.returncode != 0:  # fail-closed: ohne Verlauf keine Prüfung von Herkunft und Autoren
        raise kern.Verweigert("version_unbekannt", version=commit)
    vorfahren = set(antwort.stdout.split())
    laufend = set()
    if basis_commit in vorfahren:
        antwort = integration._git(repo, "rev-list", basis_commit)
        if antwort.returncode == 0:
            laufend = set(antwort.stdout.split())
    teams = m["units"].get(ORG_EINHEIT, {}).get("teams", [])
    fremd, autoren, nachweise = {}, set(), None
    for zeile in db.execute("SELECT e.*, b.commit_hash AS stand FROM berichtsstaende b JOIN eintraege e ON e.id = b.story AND e.runde = b.runde "
                            "WHERE b.produkt = ? AND e.status = 'abgenommen'", (ORG_PRODUKT,)).fetchall():
        if zeile["stand"] not in vorfahren:
            continue
        if zeile["stand"] not in laufend and (zeile["team"] not in teams or zeile["abgenommen_von"] != m["teams"].get(zeile["team"], {}).get("po_agent")):
            nachweise = _schritte_je_story() if nachweise is None else nachweise
            sperre = _fremde_story(db, repo, zeile, m, nachweise, vorfahren)
            if sperre:
                fremd[zeile["id"]] = sperre
        autoren |= _autoren(db, dict(zeile))
    if fremd:
        raise kern.Verweigert("version_mit_fremder_story", stories=sorted(fremd), ursachen={s: u for s, (u, _) in fremd.items()},
                              pfade={s: p[:ZEIGEN_MAX] for s, (_, p) in fremd.items() if p})
    if wer["id"] in autoren:
        raise kern.Verweigert("eigene_aenderung", ersatz="Autor ≠ Zustimmender: Gruender entscheidet über diese Version.")


def _freigabe_architekt(db, auftrag):
    if not FREIGABE_ID.fullmatch(auftrag):
        raise kern.Verweigert("auftrag_ungueltig", ursache="form")
    zeile = db.execute("SELECT art, status, mensch, gegenstand FROM freigaben WHERE id = ?", (auftrag,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("auftrag_ungueltig", ursache="unbekannt")
    if zeile["art"] != "architekt":
        raise kern.Verweigert("auftrag_ungueltig", ursache="art")
    if zeile["status"] != "erteilt":
        raise kern.Verweigert("auftrag_ungueltig", ursache="nicht_erteilt")
    if zeile["mensch"] != "gruender":
        raise kern.Verweigert("auftrag_ungueltig", ursache="nicht_gruender")
    return json.loads(zeile["gegenstand"])


def auftrag_frei(db, auftrag, ausser=""):
    """B-K5: Ein Auftrag mit `strukturen` trägt genau eine Zustimmung mit Ergebnis zugestimmt oder freigegeben. Auch für `freigabe` beim Erteilen (Art organisation)."""
    if not auftrag:
        return
    zeile = db.execute("SELECT gegenstand FROM freigaben WHERE id = ?", (auftrag,)).fetchone()
    if zeile is None or not json.loads(zeile["gegenstand"]).get("strukturen"):
        return
    schon = db.execute("SELECT id FROM zustimmungen WHERE auftrag = ? AND id != ? AND ergebnis IN ('zugestimmt', 'freigegeben')", (auftrag, ausser)).fetchone()
    if schon:
        raise kern.Verweigert("auftrag_verbraucht", zustimmung=schon["id"])


def _strukturen(db, auftrag):
    if not auftrag:
        return set()
    strukturen = set(_freigabe_architekt(db, auftrag).get("strukturen") or [])
    auftrag_frei(db, auftrag)
    return strukturen


# --- Einordnung ----------------------------------------------------------------

def _passt(pfad, muster, gross_klein=True):
    if isinstance(muster, re.Pattern):
        return bool(muster.fullmatch(pfad))
    if gross_klein:
        return fnmatch.fnmatchcase(pfad, muster)
    return fnmatch.fnmatchcase(pfad.casefold(), muster.casefold())


def _schluessel(pfad):
    """Wie ein Dateisystem ohne Groß- und Kleinschreibung den Pfad sieht (APFS: auch ohne Unterschied der Unicode-Form)."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", pfad).casefold())


def _kollisionen(basis, neu):
    """Schlüssel von Pfaden und Ordnern, die es im Basisbaum und in der Version zusammen in mehr als einer Schreibweise gibt."""
    schreibweisen = {}
    for pfad in set(basis) | set(neu):
        teile = pfad.split("/")
        for n in range(1, len(teile) + 1):
            vorne = "/".join(teile[:n])
            schreibweisen.setdefault(_schluessel(vorne), set()).add(vorne)
    return {k for k, v in schreibweisen.items() if len(v) > 1}


def _kollidiert(pfad, kollisionen):
    teile = pfad.split("/")
    return any(_schluessel("/".join(teile[:n])) in kollisionen for n in range(1, len(teile) + 1))


def _im_bereich(pfad):
    return any(pfad == b or (b.endswith("/") and pfad.startswith(b)) for b in RAHMEN_BEREICHE)


def _form_zeichen_ok(text):
    """Kein Zeichen, das ein YAML-Leser anders trennt als `split("\\n")` (\\r, \\x85, U+2028, U+2029, BOM, Tab, \\0 und andere Steuer- und Formatzeichen)."""
    return not any(z != "\n" and unicodedata.category(z) in FORM_ZEICHEN for z in text)


def _form_wert(roh):
    """Wert hinter `schluessel:` ohne Kommentar, oder None, wenn YAML ihn anders lesen könnte: Anker, Alias, Tag, Blockskalar, einfache Anführung, Maskierung,
    Anführung oder Klammer über das Zeilenende hinaus. Ein Kommentar beginnt wie in YAML mit Leerzeichen und `#`."""
    wert = roh.strip(" ")
    if wert.startswith("#"):
        return ""
    wert = wert.split(" #", 1)[0].rstrip(" ")
    if not wert:
        return ""
    if wert[0] == '"':
        return wert if re.fullmatch(r'"[^"\\]*"', wert) else None
    if wert[0] in "-?:,@%#" or any(z in wert for z in "\"'\\&*!|>`"):
        return None
    tiefe = 0
    for i, z in enumerate(wert):
        tiefe += {"[": 1, "{": 1, "]": -1, "}": -1}.get(z, 0)
        if tiefe < 0 or (tiefe == 0 and z in "]}" and i != len(wert) - 1):
            return None
    if tiefe or (any(z in wert for z in "[]{}") and wert[0] not in "[{"):
        return None
    return wert


def _form_lesen(wert, art):
    """Wert nach Art; False heißt unzulässig."""
    if art == "kennung":
        if wert in ("", "null"):
            return None
        return wert if FORM_KENNUNG.fullmatch(wert) else False
    if art == "liste":
        treffer = FORM_LISTE.fullmatch(wert)
        if not treffer:
            return False
        teile = [t.strip() for t in treffer.group(1).split(",")] if treffer.group(1) else []
        return teile if all(FORM_KENNUNG.fullmatch(t) for t in teile) else False
    return wert


def _form(text, form):
    """Prüfung zu Teil R (F7): Liest eine neue Datei einer Gründung zeilenweise nach `form` (siehe GRUENDUNG_FORM). Liefert {schluessel: wert} oder None, wenn
    eine Zeile nicht in die Form passt; dann könnte ein YAML-Leser andere Schlüssel oder Werte sehen (Tag oder Anker vor dem Schlüssel, zweite Schreibweise,
    doppelter Schlüssel, Zeilenende, das nur YAML kennt, Merge-Schlüssel, Dokumentgrenze)."""
    if text is None or "<<" in text or not _form_zeichen_ok(text):
        return None
    werte, block = {}, None
    for zeile in text.split("\n"):
        if not zeile or zeile.startswith("#"):
            continue
        oben = FORM_OBEN.fullmatch(zeile)
        if oben:
            schluessel, roh = oben.groups()
            art, wert = form.get(schluessel), _form_wert(roh)
            if art is None or schluessel in werte or wert is None:
                return None
            if isinstance(art, dict) or art == "eintraege":
                if wert:
                    return None
                werte[schluessel], block = {}, (art, schluessel)
                continue
            gelesen = _form_lesen(wert, art)
            if gelesen is False:
                return None
            werte[schluessel], block = gelesen, None
            continue
        if block is None:
            return None
        art, schluessel = block
        treffer = (FORM_EINTRAG if art == "eintraege" else FORM_BLOCK).fullmatch(zeile)
        wert = _form_wert(treffer.group(2)) if treffer else None
        if wert is None:
            return None
        if art == "eintraege":
            continue
        innen = treffer.group(1)
        gelesen = _form_lesen(wert, art[innen]) if innen in art and innen not in werte[schluessel] else False
        if gelesen is False:
            return None
        werte[schluessel][innen] = gelesen
    return werte


def _vorhanden(pfad, basis, geaendert):
    """Die Datei gibt es in der Version."""
    return geaendert.get(pfad) == "neu" or (pfad in basis and geaendert.get(pfad) != "geloescht")


def _neue_struktur(kennung, ordner, strukturen, geaendert):
    """Kennung aus `strukturen`, deren Datei `model/<ordner>/<K>.yaml` in dieser Version neu ist."""
    return isinstance(kennung, str) and kennung in strukturen and bool(STRUKTUR.fullmatch(kennung)) and geaendert.get(f"model/{ordner}/{kennung}.yaml") == "neu"


def _neuer_agent(kennung, geaendert, inhalt, team, unit):
    """Agent, dessen Datei in dieser Version neu ist und der genau zu diesem Team (oder als Tandem ohne Team zu dieser Einheit) gehört."""
    if not isinstance(kennung, str) or not AGENT_ID.fullmatch(kennung) or geaendert.get(f"model/agents/{kennung}.yaml") != "neu":
        return False
    werte = _form(inhalt(f"model/agents/{kennung}.yaml"), GRUENDUNG_FORM["agents"])
    return werte is not None and werte.get("id") == kennung and werte.get("team") == team and werte.get("unit") == unit


def _mandat_ok(wert, team_mandat=None):
    """Ohne Mandat oder ein Mandat unter mandates/, das nicht außerhalb liegt (A1, A2); an einem Team-Agenten das Mandat seines Teams."""
    if wert is None or wert == "":
        return True
    treffer = MANDAT.fullmatch(wert)
    if not treffer or any(_passt(treffer.group(1), mu, gross_klein=False) for _, _, muster in AUSSERHALB for mu in muster):
        return False
    return team_mandat is None or wert == team_mandat


def _gruendung(pfad, strukturen, basis, geaendert, inhalt):
    """B-K5 (a) und F7, zeilenweise ohne YAML in der Form aus GRUENDUNG_FORM: `id:` ist der Dateiname, kein Wort `rechte`, `werkzeuge`, `modell`, `faehigkeiten`
    oder `mandat_text`. Das Paar aus `blueprint` (ohne `@Version`) und `chain_link` steht in GRUENDUNG_MUSTER, der Blueprint liegt unverändert im Basisbaum,
    und die `@Version` ist seine Version dort. Ein Team-Agent gehört zu einem in dieser Version neuen Team aus `strukturen` und trägt dessen Einheit (und, wenn
    überhaupt, dessen Mandat); ein Tandem-Agent hat `team: null` und gehört zu einer in dieser Version neuen Einheit aus `strukturen`."""
    kennung = _struktur_datei(pfad, "agents")
    if not strukturen or kennung is None:
        return False
    text = inhalt(pfad)
    if text is None or AGENT_RECHTE.search(text):
        return False
    werte = _form(text, GRUENDUNG_FORM["agents"])
    if werte is None or werte.get("id") != kennung or not AGENT_ID.fullmatch(kennung):
        return False
    name, at, version = (werte.get("blueprint") or "").partition("@")
    if not at or (name, werte.get("chain_link")) not in GRUENDUNG_MUSTER:
        return False
    team, unit = werte.get("team"), werte.get("unit")
    if name in GRUENDUNG_TANDEM:
        if team is not None or not _neue_struktur(unit, "units", strukturen, geaendert) or not _mandat_ok(werte.get("mandate")):
            return False
    else:
        if not _neue_struktur(team, "teams", strukturen, geaendert):
            return False
        team_werte = _form(inhalt(f"model/teams/{team}.yaml"), GRUENDUNG_FORM["teams"])
        if team_werte is None or unit is None or team_werte.get("unit") != unit or not _mandat_ok(werte.get("mandate"), team_werte.get("mandate")):
            return False
    blueprint = f"model/blueprints/{name}.yaml"
    if blueprint not in basis or blueprint in geaendert:
        return False
    versionen = BLUEPRINT_VERSION.findall(inhalt(blueprint) or "")   # unverändert, also der Text im Basisbaum
    return len(versionen) == 1 and versionen[0][0] == version


def _struktur_datei(pfad, ordner):
    """Kennung aus `model/<ordner>/<K>.yaml`, sonst None."""
    teile = pfad.split("/")
    if len(teile) == 3 and teile[:2] == ["model", ordner] and teile[2].endswith(".yaml"):
        return teile[2][:-5]
    return None


def _struktur_neu(pfad, strukturen, basis, geaendert, inhalt):
    """Prüfung zu Teil R (A8): Eine neue Einheit oder ein neues Team aus `strukturen` liegt nur im Rahmen, wenn die Datei in die Form aus GRUENDUNG_FORM passt
    (kein Budget, keine Besetzung) und nur neue Agenten dieser Struktur nennt. Ein Team trägt `unit:` einer Einheit, die es in der Version gibt, und nennt
    `organisation` in `produkte` nur in der Einheit O (A-K1, B-K10; die Plattform kennt hier kein Modell, also nur dieses Produkt aus dem Gerüst). Eine Einheit
    nennt unter `teams:` nur in dieser Version neue Teams aus `strukturen`, die sie in `unit:` nennen."""
    ordner = next((o for o in ("teams", "units") if _struktur_datei(pfad, o) is not None), None)
    kennung = _struktur_datei(pfad, ordner) if ordner else None
    if not _neue_struktur(kennung, ordner, strukturen, geaendert):
        return False
    werte = _form(inhalt(pfad), GRUENDUNG_FORM[ordner])
    if werte is None or werte.get("id") != kennung:
        return False
    if ordner == "teams":
        unit = werte.get("unit")
        if not isinstance(unit, str) or not STRUKTUR.fullmatch(unit) or not _vorhanden(f"model/units/{unit}.yaml", basis, geaendert):
            return False
        if ORG_PRODUKT in (werte.get("produkte") or []) and unit != ORG_EINHEIT:
            return False
        agenten = [werte.get("po_agent"), werte.get("teamcoach_agent"), *(werte.get("umsetzung") or [])]
        return _mandat_ok(werte.get("mandate")) and all(_neuer_agent(a, geaendert, inhalt, kennung, unit) for a in agenten if a is not None)
    tandem = werte.get("tandem") or {}
    if not all(_neuer_agent(a, geaendert, inhalt, None, kennung) for a in tandem.values() if a is not None):
        return False
    for team in werte.get("teams") or []:
        team_werte = _form(inhalt(f"model/teams/{team}.yaml"), GRUENDUNG_FORM["teams"]) if _neue_struktur(team, "teams", strukturen, geaendert) else None
        if team_werte is None or team_werte.get("unit") != kennung:
            return False
    return True


def _teams_liste(text):
    teile = [t.strip() for t in text.split(",")]
    if teile == [""]:
        return []
    return teile if all(STRUKTUR.fullmatch(t) for t in teile) else None


def _teams_ergaenzt(pfad, strukturen, geaendert, inhalt, inhalt_basis):
    """Teil R (A8): Eine geänderte Einheit liegt nur im Rahmen, wenn sich genau die Zeile `teams: [..]` ändert (zeilenweise ohne YAML, Kommentar gleich) und
    die neue Liste die alte ist, ergänzt um Kennungen aus `strukturen`, die in dieser Version als `model/teams/<K>.yaml` neu sind und in `unit:` diese Einheit
    nennen."""
    einheit = _struktur_datei(pfad, "units")
    if not strukturen or inhalt_basis is None or einheit is None:
        return False
    alt, neu = inhalt_basis(pfad), inhalt(pfad)
    if alt is None or neu is None or not _form_zeichen_ok(neu) or len(TEAMS_LOSE.findall(neu)) != 1:
        return False
    alt_z, neu_z = alt.split("\n"), neu.split("\n")
    anders = [i for i, (a, n) in enumerate(zip(alt_z, neu_z)) if a != n]
    if len(alt_z) != len(neu_z) or len(anders) != 1:
        return False
    a, n = TEAMS_ZEILE.fullmatch(alt_z[anders[0]]), TEAMS_ZEILE.fullmatch(neu_z[anders[0]])
    if not a or not n or a.group(2) != n.group(2):
        return False
    alte, neue = _teams_liste(a.group(1)), _teams_liste(n.group(1))
    if alte is None or neue is None or neue[:len(alte)] != alte or len(set(neue)) != len(neue):
        return False
    dazu = neue[len(alte):]
    return bool(dazu) and all(_neue_struktur(k, "teams", strukturen, geaendert)
                              and (_form(inhalt(f"model/teams/{k}.yaml"), GRUENDUNG_FORM["teams"]) or {}).get("unit") == einheit for k in dazu)


def _budget(text):
    """Zeilen eines Schlüssels `budget…` samt eingerückter Folgezeilen, ohne Leerzeilen."""
    teil, offen = [], None
    for zeile in text.split("\n"):
        tiefe = len(zeile) - len(zeile.lstrip(" \t"))
        if offen is not None and zeile.strip() and tiefe <= offen:
            offen = None
        if offen is None and BUDGET_ZEILE.match(zeile):
            offen = tiefe
        if offen is not None and zeile.strip():
            teil.append(zeile)
    return teil


def _budget_geaendert(pfad, art, inhalt, inhalt_basis):
    """Teil R: An einer geänderten Einheit oder einem geänderten Team nennt eine andere Zeile `budget` zusätzlich A7 (A8 gilt ohnehin); an einer neuen jede
    Zeile `budget` (Prüfung zu Teil R: Geld gibt nur Gruender frei, auch für eine Struktur aus seinem Auftrag)."""
    if art == "geloescht" or (_struktur_datei(pfad, "units") is None and _struktur_datei(pfad, "teams") is None):
        return False
    neu = inhalt(pfad)
    if art == "neu":
        return neu is not None and bool(_budget(neu))
    alt = inhalt_basis(pfad) if inhalt_basis is not None else None
    return alt is not None and neu is not None and _budget(alt) != _budget(neu)


def _gefaltet(text, ohne_tags):
    """Wie Gruender und ein Agent den Text lesen: HTML-Entitäten aufgelöst, auf Wunsch Tags entfernt, NFKD, ohne Akzente und andere kombinierende Zeichen (Mn, Me)
    und ohne unsichtbare Formatzeichen (Cf), ohne Groß- und Kleinschreibung."""
    text = html.unescape(text)
    if ohne_tags:
        text = re.sub(r"<[^<>]*>", "", text)
    text = "".join(z for z in unicodedata.normalize("NFKD", text) if unicodedata.category(z) not in ("Mn", "Me", "Cf"))
    return unicodedata.normalize("NFKD", text.casefold())


def _wort_von_gruender(pfad, art, inhalt):
    """Teil R (A12): Ein neuer Entscheidungseintrag oder ADR, der Gruender nennt (siehe GRUENDER und `_gefaltet`). Im Zweifel außerhalb: unlesbar, mit Ersatzzeichen
    U+FFFD (eine andere Kodierung) oder mit Buchstaben außerhalb von ASCII außer ß nach der Faltung (Kyrillisch, Griechisch und andere Zeichen, die wie lateinische
    aussehen)."""
    if art != "neu" or not (_passt(pfad, ENTSCHEIDUNG_NEU) or _passt(pfad, ADR_NEU)):
        return False
    text = inhalt(pfad)
    if text is None or "�" in text:
        return True
    for gefaltet in (_gefaltet(text, False), _gefaltet(text, True)):   # beide Lesarten: ein Tag verbirgt Text nur im Browser, `a < b … > c` gar nicht
        if any(z.isalpha() and not z.isascii() and z != "ß" for z in gefaltet) or GRUENDER.search(gefaltet):
            return True
    return False


def _ausnahme(regel, pfad, art, strukturen, basis, geaendert, inhalt, inhalt_basis=None):
    for kennung, _, muster, arten, bedingung in AUSNAHMEN:
        if kennung != regel or art not in arten or not any(_passt(pfad, mu) for mu in muster):
            continue
        if bedingung is None:
            return True
        if bedingung == "auftrag" and _struktur_neu(pfad, strukturen, basis, geaendert, inhalt):
            return True
        if bedingung == "gruendung" and _gruendung(pfad, strukturen, basis, geaendert, inhalt):
            return True
        if bedingung == "teams" and _teams_ergaenzt(pfad, strukturen, geaendert, inhalt, inhalt_basis):
            return True
    return False


def _aenderungen(basis, neu):
    pfade = {}
    for pfad in set(basis) | set(neu):
        if pfad not in basis:
            pfade[pfad] = "neu"
        elif pfad not in neu:
            pfade[pfad] = "geloescht"
        elif basis[pfad] != neu[pfad]:
            pfade[pfad] = "geaendert"
    return pfade


def _einordnen(basis, neu, basis_org, neu_org, basis_v, neu_v, strukturen, inhalt, inhalt_basis=None):
    """Liefert (regeln, pfade): je Regel in fester Reihenfolge {regel, text, ergebnis ok|ausserhalb, anzahl, pfade}, dazu die geänderten Pfade mit Art.
    `inhalt(pfad)` liest die Version, `inhalt_basis(pfad)` den Basisbaum (ohne ihn liegt jede geänderte Einheit außerhalb)."""
    geaendert = _aenderungen(basis, neu)
    kollisionen = _kollisionen(basis, neu)
    treffer = {regel: set() for regel, _ in [W0[:2], *[(r, t) for r, t, _ in AUSSERHALB], *SONDERREGELN]}
    for pfad, art in geaendert.items():
        if _unklar(pfad) or _kollidiert(pfad, kollisionen):
            treffer["W0"].add(pfad)
            if _unklar(pfad):
                continue
        if (not _im_bereich(pfad) or any(_passt(pfad, mu, gross_klein=False) for mu in W0_MUSTER)) and not _ausnahme("W0", pfad, art, strukturen, basis, geaendert, inhalt):
            treffer["W0"].add(pfad)
        for regel, _, muster in AUSSERHALB:
            if any(_passt(pfad, mu, gross_klein=False) for mu in muster) and not _ausnahme(regel, pfad, art, strukturen, basis, geaendert, inhalt, inhalt_basis):
                treffer[regel].add(pfad)
        if any(seite.get(pfad, ("",))[0] in A6_MODUS for seite in (basis, neu)):
            treffer["A6"].add(pfad)
        if _budget_geaendert(pfad, art, inhalt, inhalt_basis):
            treffer["A7"].add(pfad)
        if any(seite.get(pfad, ("",))[0] in MODUS_VERBOTEN for seite in (basis, neu)):
            treffer["A10"].add(pfad)
        if art == "geloescht" and any(_passt(pfad, mu) for mu in A11_MUSTER):
            treffer["A11"].add(pfad)
        if _wort_von_gruender(pfad, art, inhalt):
            treffer["A12"].add(pfad)
        if pfad != ORG_DATEI and _schluessel(pfad) == ORG_DATEI:
            treffer["A9"].add(pfad)   # eine zweite Schreibweise der Datei überschriebe sie beim Checkout
    if ORG_DATEI in geaendert and VERSION_ZEILE.sub("", basis_org or "") != VERSION_ZEILE.sub("", neu_org or ""):
        treffer["A9"].add(ORG_DATEI)
    if neu_v[0] != basis_v[0]:
        treffer["V1"].add(ORG_DATEI)
    texte = {W0[0]: W0[1], **{r: t for r, t, _ in AUSSERHALB}, **dict(SONDERREGELN)}
    regeln = [{"regel": r, "text": texte[r], "ergebnis": "ausserhalb" if p else "ok", "anzahl": len(p), "pfade": sorted(p)[:ZEIGEN_MAX]} for r, p in treffer.items()]
    return regeln, [{"pfad": p, "art": geaendert[p]} for p in sorted(geaendert)]


# --- Testbasis (Z-38 A-k24 Teil 1, N-10) ---------------------------------------
# Der Linter (LR29) prüft dieselben Regeln, läuft aber aus dem geprüften Commit. Hier prüft der Code der laufenden Plattform: Eine Version kann die Prüfung
# nicht im selben Commit abschwächen. Die Plattform selbst bleibt bei der Standardbibliothek: YAML liest ein Kindprozess mit dem Interpreter, mit dem sie auch
# den Linter startet (`.venv` der Firma, sonst ihr eigener). Er führt nur YAML_LESER aus, die Dateien der Version bekommt er als Daten.

TESTKARTE_DATEI = "model/testkarte.yaml"
PLATFORMS_DATEI = "model/platforms.yaml"
TESTS_ORDNER = "plattformen/tests/"
ZEITLIMIT_MAX_S = prueflauf.ZEITLIMIT_MAX
ABWEICHUNGEN_MAX = 20
YAML_ZEITLIMIT_S = 60
YAML_LESER = """\
import json, sys
try:
    import yaml
except ImportError:
    sys.exit(3)
try:
    sys.stdout.write(json.dumps([yaml.safe_load(t) for t in json.load(sys.stdin)]))
except Exception:
    sys.exit(2)
"""


def _zeitlimits(wert):
    """Jeder Wert eines Schlüssels `zeitlimit_s`, an jeder Stelle von platforms.yaml."""
    if isinstance(wert, dict):
        if "zeitlimit_s" in wert:
            yield wert["zeitlimit_s"]
        for teil in wert.values():
            yield from _zeitlimits(teil)
    elif isinstance(wert, list):
        for teil in wert:
            yield from _zeitlimits(teil)


def _ganzzahl(wert):
    return isinstance(wert, int) and not isinstance(wert, bool)


def _texte(wert):
    return isinstance(wert, list) and bool(wert) and all(isinstance(x, str) for x in wert)


def abweichungen_der_testbasis(karte, platforms, testdateien):
    """N-10: Abweichungen zwischen der festen Testbasis (`testbasis` der Testkarte), platforms.yaml und den Testdateien (Namen direkt unter
    plattformen/tests). Leere Liste heißt gleich. Fail-closed: Was fehlt oder die falsche Form hat, ist eine Abweichung."""
    basis = karte.get("testbasis") if isinstance(karte, dict) else None
    if not isinstance(basis, dict):
        return ["testbasis fehlt in der Testkarte"]
    if not isinstance(platforms, dict):
        return ["platforms.yaml ist kein Verzeichnis von Schlüsseln"]
    funde = []
    if any(not (_ganzzahl(z) and 0 < z <= ZEITLIMIT_MAX_S) for z in _zeitlimits(platforms)):
        funde.append(f"zeitlimit_s über {ZEITLIMIT_MAX_S} s oder keine positive Ganzzahl")
    if basis.get("zeitlimit_max_s") != ZEITLIMIT_MAX_S:
        funde.append(f"testbasis.zeitlimit_max_s ist nicht {ZEITLIMIT_MAX_S}")
    suiten, vor, fest = basis.get("suiten"), basis.get("vor_zustimmung"), basis.get("befehle")
    if not (_texte(suiten) and _texte(vor) and isinstance(fest, dict)):
        return funde + ["testbasis.suiten, vor_zustimmung oder befehle fehlt oder hat die falsche Form"]
    roh, zeilen = platforms.get("pruefungen"), platforms.get("produkt_pruefungen")
    if not (isinstance(roh, list) and isinstance(zeilen, list)):
        return funde + ["platforms.yaml: pruefungen oder produkt_pruefungen ist keine Liste"]
    eintraege = [e for e in roh if isinstance(e, dict) and isinstance(e.get("id"), str)]
    je_id = {e["id"]: e for e in eintraege}
    if len(je_id) != len(eintraege):
        funde.append("platforms.yaml: eine Prüfung steht doppelt in pruefungen")
    befehle = {i: e["befehl"] if _texte(e.get("befehl")) else [] for i, e in je_id.items()}
    unittests = sorted(i for i, b in befehle.items() if "unittest" in b and TESTS_ORDNER.rstrip("/") in b)
    if sorted(suiten) != unittests:
        funde.append(f"testbasis.suiten {sorted(suiten)} ist ungleich den unittest-Suiten über plattformen/tests in platforms.yaml {unittests}")
    soll_vor = prueflauf.vor_zustimmung({"platforms": platforms}).get(ORG_PRODUKT, [])  # so, wie die Plattform die Liste liest
    if vor != soll_vor:
        funde.append(f"testbasis.vor_zustimmung {vor} ist ungleich platforms.yaml vor_zustimmung {soll_vor}")
    funde += [f"testbasis.suiten {s} fehlt in testbasis.vor_zustimmung" for s in sorted(set(suiten) - set(vor))]
    if set(map(str, fest)) != set(vor):
        funde.append("testbasis.befehle nennt nicht genau die Suiten aus testbasis.vor_zustimmung")
    funde += [f"testbasis.befehle {s} ist ungleich dem Befehl in platforms.yaml" for s, b in fest.items() if b != (je_id.get(s) or {}).get("befehl")]
    muster = {i: befehle[i][befehle[i].index("-p") + 1] if "-p" in befehle[i][:-1] else "test*.py" for i in unittests}
    for datei in sorted(testdateien):
        treffer = [i for i, m in muster.items() if fnmatch.fnmatchcase(datei, m)]
        if len(treffer) != 1:
            funde.append(f"Testdatei {TESTS_ORDNER}{datei}: in {len(treffer)} Suiten der Testbasis statt in genau einer {treffer}")
    return funde


def _yaml_lesen(texte):
    """Die Daten je Text; None, wenn einer kein lesbares YAML ist (auch Werte ohne JSON-Form, etwa ein Datum). Fail-closed: ohne PyYAML `pyyaml_fehlt`,
    bei jedem anderen Ende des Lesers `yaml_leser_gescheitert`."""
    venv = kern.home() / ".venv" / "bin" / "python3"
    try:
        with tempfile.TemporaryDirectory(prefix="coase-yaml-") as leer:  # leerer Arbeitsordner: kein fremdes `yaml.py` im Suchpfad
            fertig = subprocess.run([str(venv if venv.exists() else sys.executable), "-I", "-c", YAML_LESER], input=json.dumps(texte), cwd=leer,
                                    capture_output=True, text=True, timeout=YAML_ZEITLIMIT_S)
    except (OSError, subprocess.SubprocessError):
        raise kern.Verweigert("yaml_leser_gescheitert") from None
    if fertig.returncode == 3:
        raise kern.Verweigert("pyyaml_fehlt")
    if fertig.returncode == 2:
        return None
    if fertig.returncode != 0:
        raise kern.Verweigert("yaml_leser_gescheitert")
    return json.loads(fertig.stdout)


def _testbasis_pruefen(commit, neu, datei, basis_datei):
    """Verweigert `testbasis_abweichung`, wenn die Testbasis der Version von ihrer platforms.yaml oder ihren Testdateien abweicht. Geprüft wird, sobald das
    laufende Gerüst oder die Version eine Testkarte hat: Eine Version wird die Testbasis auch nicht durch Löschen los. neu: Baum der Version; datei und
    basis_datei: Inhalt eines Pfads in Version und Gerüst, sonst None."""
    karte = datei(TESTKARTE_DATEI)
    if karte is None and basis_datei(TESTKARTE_DATEI) is None:
        return
    if karte is None:
        funde = [f"{TESTKARTE_DATEI} fehlt, das laufende Gerüst hat eine Testbasis"]
    else:
        geladen = _yaml_lesen([karte, datei(PLATFORMS_DATEI) or ""])
        if geladen is None:
            funde = [f"{TESTKARTE_DATEI} oder {PLATFORMS_DATEI} ist kein lesbares YAML"]
        else:
            namen = [p[len(TESTS_ORDNER):] for p in neu if p.startswith(TESTS_ORDNER) and fnmatch.fnmatchcase(p[len(TESTS_ORDNER):], "test_*.py")]
            funde = abweichungen_der_testbasis(*geladen, [n for n in namen if "/" not in n])
    if funde:
        raise kern.Verweigert("testbasis_abweichung", commit=commit, anzahl=len(funde), abweichungen=funde[:ABWEICHUNGEN_MAX])


# --- Tests vor der Zustimmung (Teil D) ------------------------------------------

def _testlauf_lage(zeile):
    """fehlt, ausstehend, laeuft, gruen, rot oder infra, aus der letzten Zeile je Commit und Prüfung."""
    if zeile is None:
        return "fehlt"
    if zeile["zustand"] == "angefordert":
        return "ausstehend"
    if zeile["zustand"] in ("laeuft", "gruen", "rot"):
        return zeile["zustand"]
    return "infra" if zeile["grund"] in TESTLAUF_INFRA else "rot"


def _messlauf_uebernehmbar(db, commit, pid, definition):
    """S-702 (e): Kennung des jüngsten grünen, vollen Pflicht-Messlaufs genau dieses Commits mit derselben Prüfungsdefinition, sonst None. `gruen` schließt
    rote, offene und abgelöste Läufe aus, die leere Auswahl jede Teilmessung. Ohne Definition (auch Bestand vor Schritt 017) wird nichts übernommen.
    S-741: Ein Vergleichslauf (`vergleich`) wird nie übernommen. S-749: Ein Container-Lauf nur mit grünem Mac-Rest am selben Commit (`messlauf.gekoppelt`)."""
    if not definition:
        return None
    for zeile in db.execute("SELECT id, zustand, grund, image_digest FROM messlaeufe WHERE produkt = ? AND commit_hash = ? AND pruefung = ? AND zustand = 'gruen' "
                            "AND auswahl = '' AND vergleich = '' AND definition = ? ORDER BY rowid DESC", (ORG_PRODUKT, commit, pid, definition)).fetchall():
        if (messlauf.gekoppelt(db, ORG_PRODUKT, commit, dict(zeile)) or {}).get("zustand") == "gruen":
            return zeile["id"]
    return None


def _uebernehmen(db, commit, pid, messlauf_id, offen, wer):
    """S-702 (e): Ein grüner Zustimmungslauf mit Herkunft `messlauf`. Eine offene, noch nicht begonnene Anforderung (`offen`) wird selbst grün, damit sie
    nicht doch noch misst."""
    jetzt = kern.jetzt_iso()
    if offen is None:
        kennung = kern.neue_id(db, "ZL")
        db.execute("INSERT INTO zustimmungslaeufe (id, produkt, commit_hash, pruefung, zustand, angefordert_von, angefordert, beendet, messlauf) "
                   "VALUES (?, ?, ?, ?, 'gruen', ?, ?, ?, ?)", (kennung, ORG_PRODUKT, commit, pid, wer["id"], jetzt, jetzt, messlauf_id))
    else:
        kennung = offen["id"]
        db.execute("UPDATE zustimmungslaeufe SET zustand = 'gruen', beendet = ?, messlauf = ? WHERE id = ?", (jetzt, messlauf_id, kennung))
    kern.nachweis("zustimmung.testlauf_uebernommen", {"id": kennung, "produkt": ORG_PRODUKT, "commit": commit, "pruefung": pid, "messlauf": messlauf_id},
                  db=db)


def _tests_vor_zustimmung(commit, m, wer):
    """In einer eigenen Transaktion: Für jede Prüfung aus `vor_zustimmung` die letzte Zeile in `zustimmungslaeufe` für genau diesen Commit. Fehlt sie, ist
    sie noch nicht begonnen oder endete sie mit Infrastruktur, übernimmt die Plattform zuerst einen passenden Messlauf (S-702 e, `_messlauf_uebernehmbar`).
    Gibt es keinen und fehlt die Zeile oder endete sie mit Infrastruktur, wird ein Lauf angefordert (idempotent: eine offene Anforderung je Commit und Prüfung). Liefert None, wenn alle grün sind,
    sonst (Grund, Daten) für die Verweigerung. Erst nach dem Commit verweigern, sonst rollte die Anforderung zurück."""
    ids = prueflauf.vor_zustimmung(m).get(ORG_PRODUKT, [])
    if not ids:
        return "ohne_tests_vor_zustimmung", {"produkt": ORG_PRODUKT}
    with kern.transaktion() as db:
        lagen, letzte = {}, {}
        for pid in ids:
            letzte[pid] = db.execute("SELECT * FROM zustimmungslaeufe WHERE produkt = ? AND commit_hash = ? AND pruefung = ? ORDER BY rowid DESC LIMIT 1",
                                     (ORG_PRODUKT, commit, pid)).fetchone()
            lagen[pid] = _testlauf_lage(letzte[pid])
        rot = [pid for pid in ids if lagen[pid] == "rot"]
        if rot:  # Rot ist endgültig für diesen Commit: keine neue Anforderung.
            return "tests_rot", {"commit": commit, "pruefungen": rot,
                                 "laeufe": [{"id": letzte[p]["id"], "pruefung": p, "zustand": letzte[p]["zustand"], "grund": letzte[p]["grund"],
                                             "ausgabe": letzte[p]["ausgabe"][-prueflauf.AUSGABE_MAX // 2:]} for p in rot]}
        bekannt = prueflauf.pruefungen(m)
        mac_rot = []  # S-749: Container-Lauf grün, Mac-Rest rot: Die Messung ist rot und zählt so
        for pid in ids:
            if lagen[pid] in ("fehlt", "infra", "ausstehend"):
                definition = prueflauf.definition_sha(bekannt.get(pid))
                herkunft = _messlauf_uebernehmbar(db, commit, pid, definition)
                if herkunft:
                    _uebernehmen(db, commit, pid, herkunft, letzte[pid] if lagen[pid] == "ausstehend" else None, wer)
                    lagen[pid] = "gruen"
                    continue
                rest = messlauf.mac_rest_rot(db, ORG_PRODUKT, commit, pid, definition)
                if rest:
                    mac_rot.append({"id": rest, "pruefung": pid, "zustand": "rot", "grund": "mac_rest_rot", "ausgabe": ""})
        if mac_rot:
            return "tests_rot", {"commit": commit, "pruefungen": [r["pruefung"] for r in mac_rot], "laeufe": mac_rot}
        infra = {pid: letzte[pid]["grund"] for pid in ids if lagen[pid] == "infra"}
        neu = []
        for pid in ids:
            if lagen[pid] in ("fehlt", "infra"):
                kennung = kern.neue_id(db, "ZL")
                db.execute("INSERT INTO zustimmungslaeufe (id, produkt, commit_hash, pruefung, zustand, angefordert_von, angefordert) VALUES (?, ?, ?, ?, 'angefordert', ?, ?)",
                           (kennung, ORG_PRODUKT, commit, pid, wer["id"], kern.jetzt_iso()))
                neu.append((kennung, pid))
        for kennung, pid in neu:  # Die Nachweise zuletzt in der Transaktion
            kern.nachweis("zustimmung.testlauf_angefordert", {"id": kennung, "produkt": ORG_PRODUKT, "commit": commit, "pruefung": pid,
                                                              "nach_infra": infra.get(pid, "")}, db=db)
    neu = [kennung for kennung, _ in neu]
    ausstehend = [pid for pid in ids if lagen[pid] in ("fehlt", "infra", "ausstehend")]
    laufen = [pid for pid in ids if lagen[pid] == "laeuft"]
    daten = {"commit": commit, "pruefungen": ausstehend + laufen, "ausstehend": ausstehend, "laufen": laufen, "angefordert": neu, "hinweis": TESTLAUF_HINWEIS}
    if infra:
        return "tests_infra", {**daten, "infra": [{"pruefung": p, "grund": g} for p, g in infra.items()]}
    if laufen:
        return "tests_laufen", daten
    if ausstehend:
        return "tests_ausstehend", daten
    return None


def testlauf_naechster(db):
    """Für den Takt: die älteste Anforderung, sonst None. Liest nur."""
    zeile = db.execute("SELECT * FROM zustimmungslaeufe WHERE zustand = 'angefordert' ORDER BY rowid LIMIT 1").fetchone()
    return dict(zeile) if zeile else None


LAUFEND_SCHLOSS = threading.Lock()
LAUFEND = set()  # S-227 (S-O4.3): Zustimmungsläufe, die dieser Prozess als abgekoppelte Arbeiter ausführt; `testlaeufe_abgebrochene_schliessen` lässt sie in Ruhe


def arbeiter_beginnt(kennung):
    with LAUFEND_SCHLOSS:
        LAUFEND.add(kennung)


def arbeiter_endet(kennung):
    with LAUFEND_SCHLOSS:
        LAUFEND.discard(kennung)


def testlaeufe_naechste(db, anzahl):
    """S-227 (S-O4.3) für den Takt (abgekoppelt, über denselben Arbeiterweg wie Messläufe): die ältesten `anzahl` Anforderungen. Liest nur."""
    if anzahl < 1:
        return []
    return [dict(z) for z in db.execute("SELECT * FROM zustimmungslaeufe WHERE zustand = 'angefordert' ORDER BY rowid LIMIT ?", (anzahl,))]


def laufende(db):
    """S-227: Kennungen der Zustimmungsläufe, die in der Datenbank laufen oder die dieser Prozess schon als Arbeiter belegt hat (für die gemeinsamen Slots)."""
    laeuft = {z[0] for z in db.execute("SELECT id FROM zustimmungslaeufe WHERE zustand = 'laeuft'")}
    with LAUFEND_SCHLOSS:
        return laeuft | set(LAUFEND)


def _testlauf_beenden(db, zeile, ergebnis, grund, ausgabe="", dauer_ms=0, nur_laufend=False):
    """Schreibt das Ende eines Zustimmungslaufs und den Nachweis `zustimmung.testlauf`: wer angefordert hat, wann, wann er endete, ohne die Ausgabe selbst.
    `nur_laufend` (normales Ende aus `testlauf`): nur, solange die Zeile noch `laeuft`. Hat ein zweiter Takt nach Ablauf der Sperre sie inzwischen als
    `lauf_abgebrochen` geschlossen, bleibt sie so; statt eines zweiten Ergebnisses steht der Nachweis `zustimmung.testlauf_verspaetet` in der Kette (blinde
    Prüfung 0.11.0, B6). Liefert dann None."""
    beendet = kern.jetzt_iso()
    bedingung = " AND zustand = 'laeuft'" if nur_laufend else ""
    geaendert = db.execute(f"UPDATE zustimmungslaeufe SET zustand = ?, grund = ?, ausgabe = ?, dauer_ms = ?, beendet = ? WHERE id = ?{bedingung}",
                           (ergebnis, grund, ausgabe, dauer_ms, beendet, zeile["id"])).rowcount
    if nur_laufend and geaendert == 0:
        jetzt = db.execute("SELECT zustand, grund FROM zustimmungslaeufe WHERE id = ?", (zeile["id"],)).fetchone()
        kern.nachweis("zustimmung.testlauf_verspaetet", {"id": zeile["id"], "produkt": zeile["produkt"], "commit": zeile["commit_hash"], "pruefung": zeile["pruefung"],
                                                         "ergebnis": ergebnis, "grund": grund, "zustand": jetzt["zustand"] if jetzt else "",
                                                         "zustand_grund": jetzt["grund"] if jetzt else "", "beendet": beendet, "dauer_ms": dauer_ms,
                                                         "ausgabe_sha256": hashlib.sha256(ausgabe.encode("utf-8")).hexdigest()}, akteur="takt", db=db)
        return None
    kern.nachweis("zustimmung.testlauf", {"id": zeile["id"], "produkt": zeile["produkt"], "commit": zeile["commit_hash"], "pruefung": zeile["pruefung"],
                                          "ergebnis": ergebnis, "grund": grund, "angefordert_von": zeile["angefordert_von"], "angefordert": zeile["angefordert"],
                                          "beendet": beendet, "dauer_ms": dauer_ms, "ausgabe_sha256": hashlib.sha256(ausgabe.encode("utf-8")).hexdigest()},
                  akteur="takt", db=db)
    return beendet


def testlaeufe_abgebrochene_schliessen():
    """Für den Takt, unter seiner Sperre vor der Suche nach Arbeit: Ein Lauf im Zustand `laeuft` stammt dann aus einem abgebrochenen Takt. Er endet als
    `fehler`/`lauf_abgebrochen` (Infrastruktur: `zustimmen` darf neu anfordern), sonst hieße die Antwort für immer `tests_laufen`."""
    with kern.transaktion() as db:
        with LAUFEND_SCHLOSS:
            eigene = set(LAUFEND)  # S-227: Läufe dieses Prozesses (abgekoppelte Arbeiter) sind nicht abgebrochen
        offen = [dict(z) for z in db.execute("SELECT * FROM zustimmungslaeufe WHERE zustand = 'laeuft' ORDER BY rowid") if z["id"] not in eigene]
        for zeile in offen:
            _testlauf_beenden(db, zeile, "fehler", "lauf_abgebrochen")
    return [z["id"] for z in offen]


def testlauf_aufgeben(kennung):
    """Für den Takt (Prüfung zu D, Befund 2): Konnte er eine Anforderung MAX_VERSUCHE-mal nicht ausführen, endet sie als `fehler`/`lauf_ohne_wirkung`
    (Infrastruktur). Sonst bliebe sie die älteste Anforderung, und keine spätere liefe je. `zustimmen` darf danach für denselben Commit neu anfordern."""
    with kern.transaktion() as db:
        zeile = db.execute("SELECT * FROM zustimmungslaeufe WHERE id = ? AND zustand = 'angefordert'", (kennung,)).fetchone()
        if zeile is not None:
            _testlauf_beenden(db, dict(zeile), "fehler", "lauf_ohne_wirkung")
    return zeile is not None


@kern.antwortet
def testlauf(kennung):
    """Takt-Schritt `zustimmungslauf`: eine angeforderte Prüfung auf genau ihrem Commit in der Sandbox des Prüflaufs (`prueflauf.commit_pruefen`). Kein Agent
    ruft das auf. STOP setzt die Anforderung zurück, sie läuft nach `firma start` neu."""
    if kern.stop_aktiv():
        raise kern.Verweigert("stop")
    m = kern.modell()
    with kern.transaktion() as db:
        zeile = db.execute("SELECT * FROM zustimmungslaeufe WHERE id = ?", (kennung,)).fetchone()
        if zeile is None:
            raise kern.Verweigert("zustimmungslauf_unbekannt", id=kennung)
        if zeile["zustand"] != "angefordert":
            raise kern.Verweigert("status_falsch", zustand=zeile["zustand"])
        db.execute("UPDATE zustimmungslaeufe SET zustand = 'laeuft', begonnen = ? WHERE id = ?", (kern.jetzt_iso(), kennung))
    try:
        with kernbudget.rang(zeile["angefordert"]):  # S-642: Wartende starten in der Reihenfolge ihrer Anforderung
            lauf = prueflauf.commit_pruefen(zeile["pruefung"], zeile["produkt"], zeile["commit_hash"], m)
    except kern.Verweigert:
        with kern.transaktion() as db:
            db.execute("UPDATE zustimmungslaeufe SET zustand = 'angefordert', begonnen = NULL WHERE id = ? AND zustand = 'laeuft'", (kennung,))
        raise
    except BaseException:  # Ein Absturz der Plattform ist kein Urteil über die Version: Infrastruktur, `zustimmen` darf neu anfordern.
        with kern.transaktion() as db:
            if db.execute("SELECT 1 FROM zustimmungslaeufe WHERE id = ? AND zustand = 'laeuft'", (kennung,)).fetchone():
                _testlauf_beenden(db, dict(zeile), "fehler", "lauf_abgebrochen")
        raise
    with kern.transaktion() as db:
        beendet = _testlauf_beenden(db, dict(zeile), lauf["ergebnis"], lauf["grund"], lauf["ausgabe"], lauf["dauer_ms"], nur_laufend=True)
    return {"id": kennung, "pruefung": zeile["pruefung"], "commit": zeile["commit_hash"], "ergebnis": lauf["ergebnis"], "grund": lauf["grund"], "dauer_ms": lauf["dauer_ms"],
            **({} if beendet else {"verspaetet": True})}


# --- Werkzeuge -----------------------------------------------------------------

def _bestehende(db, commit, basis_commit):
    """In der Schreibtransaktion gleich nach BEGIN IMMEDIATE: Zwei gleichzeitige Aufrufe ergeben nie zwei Zeilen oder zwei Anträge."""
    zeile = db.execute("SELECT * FROM zustimmungen WHERE commit_hash = ? AND basis_commit = ? ORDER BY rowid DESC LIMIT 1", (commit, basis_commit)).fetchone()
    if zeile is None:
        return
    if zeile["ergebnis"] in ("zugestimmt", "freigegeben"):
        raise kern.Verweigert("bereits_zugestimmt", id=zeile["id"])
    if zeile["ergebnis"] == "ausserhalb":
        raise kern.Verweigert("ausserhalb_rahmen", zustimmung=zeile["id"], freigabe_id=zeile["freigabe"],
                              regeln=[{"regel": r["regel"], "text": r["text"], "anzahl": r["anzahl"], "pfade": r["pfade"][:10]} for r in json.loads(zeile["regeln"]) if r["ergebnis"] == "ausserhalb"])
    raise kern.Verweigert("bereits_abgelehnt", id=zeile["id"], freigabe_id=zeile["freigabe"])


@kern.werkzeug(
    "Nur Architekt: einer Version der Organisation zustimmen. version: Commit oder Tag im Produkt `organisation`; er muss im Hauptzweig liegen, vom T-PO eines "
    "Teams der Einheit O abgenommen sein und grüne Pflichtprüfungen für genau diesen Commit haben. Die Plattform vergleicht mit `geruest/` und ordnet "
    "deterministisch ein. Hat das Gerüst oder die Version eine Testkarte, muss die Testbasis der Version gleich ihrer platforms.yaml und ihren Testdateien sein "
    "(sonst REFUSED testbasis_abweichung). Vorher müssen alle Testsuiten (vor_zustimmung) für genau diesen Commit grün sein, gelaufen vom Takt in der Sandbox: Fehlt ein Ergebnis, "
    "übernimmt zustimmen einen grünen Messlauf ohne Auswahl am identischen Commit mit derselben Prüfungsdefinition, sonst fordert es den Lauf an (REFUSED tests_ausstehend), sonst tests_laufen, tests_rot oder tests_infra; danach erneut zustimmen. "
    "Im Rahmen: Zustimmung ZU-n. Außerhalb: Freigabeantrag an Gruender (Art organisation), Antwort REFUSED ausserhalb_rahmen. "
    "Einer Version, an der du mitgearbeitet hast, stimmst du nie zu. auftrag: A-n eines erteilten Auftrags Gruenders (Art architekt), nur für neue Einheiten oder Teams.")
@integration.meldet  # Härtung zu 054: git im Produkt organisation; eine unsichere Konfiguration geht an Stab und Gruender
def zustimmen(version: str, begruendung: str, auftrag: str = ""):
    m = kern.modell()
    wer = kern.ich(m)
    if not kern.ist_architekt(wer["id"]):
        raise kern.Verweigert("nur_architekt")
    kern.pflicht(version=version, begruendung=begruendung)
    repo = _repo()
    commit = _commit(repo, version)
    zweig = _im_hauptzweig(repo, commit)
    _kette(repo, zweig, commit)
    basis_commit = _geruest_stand()  # S-1743: einmal gelesen, Herkunft und Vergleich nutzen denselben Stand
    with kern.lesen() as db:
        story = _story(db, commit, m)
        _pflicht_gruen(db, story, commit, m)
        _herkunft(db, repo, commit, m, wer, basis_commit)
        strukturen = _strukturen(db, auftrag)
    geruest = kern.geruest()
    if not basis_commit:
        raise kern.Verweigert("geruest_unlesbar")
    basis = _baum(geruest, basis_commit)
    if not _vorfahr(repo, basis_commit, commit):  # B-K2
        raise kern.Verweigert("basis_nicht_im_produkt", basis=basis_commit, ersatz=f"Das Produkt steht nicht auf dem laufenden Gerüst: ./firma produkt abgleichen {ORG_PRODUKT} --mensch gruender, danach führt eine Story von O1 den Stand zusammen (Eintrag 054, OFFEN e052-3)")
    neu = _baum(repo, commit, "version_unbekannt")
    if not _aenderungen(basis, neu):
        raise kern.Verweigert("keine_aenderung", commit=commit)
    basis_org, neu_org = _datei(geruest, basis_commit, ORG_DATEI), _datei(repo, commit, ORG_DATEI)
    basis_v, neu_v = _version(basis_org, "basis"), _version(neu_org, "neu")
    if neu_v <= basis_v:
        raise kern.Verweigert("version_nicht_erhoeht", basis=_als_text(basis_v), neu=_als_text(neu_v))
    _testbasis_pruefen(commit, neu, lambda pfad: _datei(repo, commit, pfad), lambda pfad: _datei(geruest, basis_commit, pfad))  # N-10, vor jedem Suitenlauf
    tests = _tests_vor_zustimmung(commit, m, wer)  # Teil D: alle Suiten grün für genau diesen Commit, vor der Einordnung und vor jedem Antrag an Gruender
    if tests:
        raise kern.Verweigert(tests[0], **tests[1])
    regeln, pfade = _einordnen(basis, neu, basis_org, neu_org, basis_v, neu_v, strukturen, lambda pfad: _datei(repo, commit, pfad),
                               lambda pfad: _datei(geruest, basis_commit, pfad))
    ausserhalb = [r for r in regeln if r["ergebnis"] == "ausserhalb"]
    ergebnis = "ausserhalb" if ausserhalb else "zugestimmt"
    werte = {"produkt": ORG_PRODUKT, "version": version, "commit_hash": commit, "org_version": _als_text(neu_v), "basis_commit": basis_commit,
             "basis_version": _als_text(basis_v), "story": story["id"], "pfade": json.dumps(pfade, ensure_ascii=False), "regeln": json.dumps(regeln, ensure_ascii=False),
             "ergebnis": ergebnis, "auftrag": auftrag, "begruendung": begruendung, "agent": wer["id"], "run": os.environ.get("COASE_RUN", ""), "ts": kern.jetzt_iso()}
    kette = {"produkt": ORG_PRODUKT, "commit": commit, "org_version": werte["org_version"], "basis_commit": basis_commit, "basis_version": werte["basis_version"],
             "story": story["id"], "auftrag": auftrag, "regeln": [{"regel": r["regel"], "ergebnis": r["ergebnis"], "anzahl": r["anzahl"]} for r in regeln]}
    with kern.transaktion() as db:
        _bestehende(db, commit, basis_commit)
        auftrag_frei(db, auftrag)
        kennung = kern.neue_id(db, "ZU")
        db.execute(f"INSERT INTO zustimmungen (id, {', '.join(werte)}) VALUES (?, {', '.join('?' for _ in werte)})", (kennung, *werte.values()))
        if not ausserhalb:
            kern.nachweis("zustimmung.zustimmen", {"id": kennung, "ergebnis": ergebnis, **kette}, db=db)
            return {"id": kennung, "ergebnis": ergebnis, "commit": commit, "org_version": werte["org_version"], "basis_version": werte["basis_version"],
                    "story": story["id"], "regeln": regeln, "pfade": len(pfade)}
        ids = [r["regel"] for r in ausserhalb]
        freigabe_id = freigabe.antrag_einfuegen(
            db, "organisation", {"zustimmung": kennung, "commit": commit, "org_version": werte["org_version"], "regeln": ids},
            f"Version {werte['org_version']} der Organisation übernehmen (Commit {commit[:12]}, Story {story['id']}), außerhalb des Rahmens: {', '.join(ids)}",
            begruendung, "; ".join(f"{r['regel']} {r['text']}: {r['anzahl']} Pfade" for r in ausserhalb), f"Ablehnen; die Firma bleibt auf {werte['basis_version']}.",
            f"Zustimmung {kennung}; Pflichtprüfung grün für {commit[:12]}; abgenommen von {story['abgenommen_von']}", wer["id"])
        db.execute("UPDATE zustimmungen SET freigabe = ? WHERE id = ?", (freigabe_id, kennung))
        kern.nachweis("zustimmung.zustimmen", {"id": kennung, "ergebnis": ergebnis, "freigabe": freigabe_id, **kette}, db=db)
    # Erst nach dem Commit: Ein Verweigert in der Transaktion rollte den Antrag zurück. Den REFUSED-Nachweis schreibt `kern.antwortet`.
    raise kern.Verweigert("ausserhalb_rahmen", zustimmung=kennung, freigabe_id=freigabe_id,
                          regeln=[{"regel": r["regel"], "text": r["text"], "anzahl": r["anzahl"], "pfade": r["pfade"][:10]} for r in ausserhalb])


def testlaeufe(db, grenze=ZEIGEN_MAX):
    """Teil D: die letzten Zustimmungsläufe, neueste zuerst, ohne Ausgabe."""
    return [dict(z) for z in db.execute("SELECT id, produkt, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, begonnen, beendet, dauer_ms "
                                        "FROM zustimmungslaeufe ORDER BY rowid DESC LIMIT ?", (grenze,))]


@kern.werkzeug("Zustimmungen lesen, neueste zuerst; ergebnis: zugestimmt, ausserhalb, freigegeben, abgelehnt oder leer für alle. "
               "Dazu testlaeufe: die letzten Läufe der Testsuiten vor der Zustimmung je Commit und Prüfung (angefordert, laeuft, gruen, rot, fehler).", liest=True)
def zustimmungen(ergebnis: str = ""):
    kern.ich()
    if ergebnis not in ("", *ERGEBNISSE):
        raise kern.Verweigert("ergebnis_ungueltig", erlaubt=list(ERGEBNISSE))
    with kern.lesen() as db:
        reihe = db.execute("SELECT * FROM zustimmungen WHERE (? = '' OR ergebnis = ?) ORDER BY rowid DESC LIMIT 50", (ergebnis, ergebnis)).fetchall()
        laeufe = testlaeufe(db)
    return {"zustimmungen": [{**dict(z), "pfade": json.loads(z["pfade"]), "regeln": json.loads(z["regeln"])} for z in reihe], "testlaeufe": laeufe}


WERKZEUGE = [zustimmen, zustimmungen]


# --- Weg für Menschen (CLI `firma zustimmungen`, kein MCP) ----------------------

def _org_version(commit):
    """Die Version aus `model/organisation.yaml` dieses Commits im Produkt, sonst „?“ (kein Produkt, Datei fehlt oder ist unlesbar, Git-Konfiguration des
    Produkts unsicher: Prüfung zu 054, Befund 10, die Ansicht bleibt lesbar und ruft dort kein git)."""
    repo = kern.home() / "produkte" / ORG_PRODUKT
    if not (repo / ".git").exists() or not SHA.fullmatch(commit or ""):
        return "?"
    try:
        inhalt = _datei(repo, commit, ORG_DATEI)
    except kern.Verweigert:  # git_konfiguration_unsicher; gemeldet wird beim nächsten Weg, der schreibt, und rot in `./firma pruefen`
        return "?"
    treffer = VERSION_ZEILE.findall(inhalt or "")
    return _als_text(tuple(int(z) for z in treffer[0][:3])) if len(treffer) == 1 else "?"


def _tests_je_commit(db, commit, ids):
    """Je Prüfung aus `vor_zustimmung` die letzte Zeile in `zustimmungslaeufe` für diesen Commit (ohne Ausgabe); eine Prüfung ohne Lauf mit Zustand „fehlt“."""
    tests = []
    for pid in ids:
        zeile = db.execute("SELECT id, zustand, grund, dauer_ms FROM zustimmungslaeufe WHERE produkt = ? AND commit_hash = ? AND pruefung = ? ORDER BY rowid DESC LIMIT 1",
                           (ORG_PRODUKT, commit, pid)).fetchone()
        tests.append({"pruefung": pid, **(dict(zeile) if zeile else {"id": "", "zustand": "fehlt", "grund": "", "dauer_ms": 0})})
    return tests


def _zustimmung_lesen(db, zeile, ids, voll):
    regeln = json.loads(zeile["regeln"])
    freigabe_zeile = db.execute("SELECT status FROM freigaben WHERE id = ?", (zeile["freigabe"],)).fetchone() if zeile["freigabe"] else None
    a11 = next((r["anzahl"] for r in regeln if r["regel"] == "A11"), 0)
    daten = {"id": zeile["id"], "ergebnis": zeile["ergebnis"], "org_version": zeile["org_version"], "basis_version": zeile["basis_version"],
             "commit": zeile["commit_hash"], "story": zeile["story"], "agent": zeile["agent"], "ts": zeile["ts"], "freigabe": zeile["freigabe"] or "",
             "freigabe_status": freigabe_zeile["status"] if freigabe_zeile else "", "mensch": zeile["mensch"] or "", "a11": a11,
             "tests": _tests_je_commit(db, zeile["commit_hash"], ids)}
    if voll:
        return {**daten, "regeln": regeln, "begruendung": zeile["begruendung"], "auftrag": zeile["auftrag"], "basis_commit": zeile["basis_commit"],
                "pfade_anzahl": len(json.loads(zeile["pfade"]))}
    return {**daten, "regeln": [{k: r[k] for k in ("regel", "ergebnis", "anzahl", "pfade")} for r in regeln if r["anzahl"] > 0]}


@kern.antwortet
def uebersicht_mensch(ergebnis="", kennung="", commit="", grenze=ZEIGEN_STANDARD):
    """Eintrag 054, Teil B (`./firma zustimmungen`): Was der Architekt je Version entschieden hat, welche Regeln gegriffen haben und wie die Suiten auf dem Commit
    standen. Nur lesen, ohne Agentenidentität (das Werkzeug `zustimmungen` braucht `kern.ich`). Ohne `kennung`: die Zustimmungen, neueste zuerst, höchstens
    `grenze`, je mit den Regeln mit Treffern, A11 immer, und den letzten Zustimmungsläufen je Prüfung; dazu die Commits mit Zustimmungsläufen, aber ohne
    Zustimmung (`zustimmen` verweigert vor dem Anlegen einer Zeile, solange die Suiten nicht grün sind), mit der Version dieses Commits im Produkt oder „?“.
    Mit `kennung`: eine Zustimmung mit allen Regeln samt Text und Pfaden, Begründung, Auftrag, Basis-Commit und Zahl der geänderten Pfade.
    Mit `commit` (Anfang eines SHA): nur dieser Commit. Messläufe stehen hier nicht, sie zählen nicht für die Zustimmung (`./firma messlaeufe`)."""
    if ergebnis not in ("", *ERGEBNISSE):
        raise kern.Verweigert("ergebnis_ungueltig", erlaubt=list(ERGEBNISSE))
    if commit and not COMMIT_ANGABE.fullmatch(commit):
        raise kern.Verweigert("commit_ungueltig", erwartet="7 bis 40 Zeichen 0-9a-f")
    if isinstance(grenze, bool) or not isinstance(grenze, int) or not 1 <= grenze <= ZEIGEN_MAX:
        raise kern.Verweigert("grenze_ungueltig", hoechstens=ZEIGEN_MAX)
    ids = prueflauf.vor_zustimmung(kern.modell()).get(ORG_PRODUKT, [])
    with kern.lesen() as db:
        if kennung:
            zeile = db.execute("SELECT * FROM zustimmungen WHERE id = ?", (kennung,)).fetchone()
            if zeile is None:
                raise kern.Verweigert("zustimmung_unbekannt", id=kennung)
            return {"zustimmung": _zustimmung_lesen(db, zeile, ids, True)}
        muster = (commit or "") + "%"
        reihe = db.execute("SELECT * FROM zustimmungen WHERE (? = '' OR ergebnis = ?) AND commit_hash LIKE ? ORDER BY rowid DESC LIMIT ?",
                           (ergebnis, ergebnis, muster, grenze)).fetchall()
        zustimmungen_ = [_zustimmung_lesen(db, z, ids, False) for z in reihe]
        ohne = [] if ergebnis else [z["commit_hash"] for z in db.execute(  # mit --ergebnis nur Zustimmungen: Ein Commit ohne Zeile hat kein Ergebnis
            "SELECT commit_hash, MAX(rowid) AS r FROM zustimmungslaeufe WHERE produkt = ? AND commit_hash LIKE ? "
            "AND commit_hash NOT IN (SELECT commit_hash FROM zustimmungen) GROUP BY commit_hash ORDER BY r DESC LIMIT ?", (ORG_PRODUKT, muster, grenze))]
        laeufe = [{"commit": c, "tests": _tests_je_commit(db, c, ids)} for c in ohne]
    for lauf in laeufe:
        lauf["org_version"] = _org_version(lauf["commit"])
    return {"zustimmungen": zustimmungen_, "laeufe_ohne_zustimmung": laeufe, "vor_zustimmung": ids, "grenze": grenze}
