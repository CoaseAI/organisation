# Identität, Nachweis und Launcher (P5, P6, P10)

Status: Entwurf, abgeleitet aus `../model/platforms.yaml` (P5, P6, P10), `../adr/0003-identitaeten-fuer-firmenagenten.md` und `../plattformen/SCHNITTSTELLEN.md`. Zuständig: Team Q3 (Betrieb und Sicherheit der laufenden Plattformen).

## Wann
Eine Identität oder Rechte ändern, einen Nachweis lesen oder prüfen, eine Entscheidung buchen, einen Lauf starten oder sperren.

## Ablauf
1. **Identität und Policy (P5):** Rechte werden vor der Vergabe gegen die Policies geprüft, die aus dem Modell abgeleitet sind (Linter LR2–LR4). Rechte ausweiten oder den Kill-Switch umgehen ist tabu; Kill-Switch bedient Gruender (`P5:disable(<agent>)`).
2. **Nachweis (P6, `nachweis`):** Die Kette ist append-only mit Zeugen und Zeitstempel. Lesen mit `eintrag_lesen`, Kette prüfen mit `kette_pruefen`. Eine Entscheidung mit Stichtag buchen mit `entscheidung_buchen`; bei fälligem Stichtag prüft nur, wer gebucht hat, mit `entscheidung_pruefen` (`eingetreten`, `notiz`), einmal. Nachweise werden nie verändert.
3. **Launcher (P10):** einziger Startpfad für Agenten. Der Launcher setzt Identität, Pin, Budget und Ergebnisschema, legt den Run-Ordner an und schreibt den Run-Record. Je (Agent, Job, Gegenstand) gibt es eine Sperre.

## Grenzen
Wer berichtet, bewertet die eigene Arbeit nicht (`platform.assess.own`). Änderungen an Sicherheitscode gehen durch das Fachreview `security-org`.
