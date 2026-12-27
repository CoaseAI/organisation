# Modell-Evaluation: wenn neue Modelle ins System kommen

**Richtung Gruender (2026-11-01):** Es braucht einen Eval-Prozess, wenn neue Modelle ins System kommen. Einmal die Evaluation grundsätzlich, unabhängig vom Unternehmen selbst,
durch den Architekten, dann das spätere Eval für die einzelnen Agenten in den verschiedenen Mandaten. Dabei wiederholen die Teams zumindest die Abschlussprüfung, um die
abschließende Qualität wie vorher mit dem alten Modell zu prüfen.

Status: Entwurf. Ausgangspunkt: Jede Rolle ist auf ein bestimmtes Modell festgelegt, ein neues läuft erst zur Probe, und nach einem Wechsel wird erneut geprüft. Das Buch kennt keinen Modellwechsel und keine erneute Abnahme nach bestandener Prüfung; wiederholt wird dort nur nach Nichtbestehen (S. 64, 133). Übernommen wird der Aufbau der Abnahme, die Wiederholung selbst ist eigene Übertragung.

## Stufe 1: grundsätzlich, beim Architekten

| Was | *Vorschlag* |
|---|---|
| Anlass | neue Modellversion oder neue Modellfamilie |
| Prüfsatz | fest, unabhängig vom Unternehmen: Fähigkeiten, Kosten je Lauf, Antwortzeit, Selbstüberschätzung, erfundene Quellen und Werkzeugaufrufe, Umgang mit eingeschleusten Anweisungen, deutsche Texte |
| Ergebnis | Bericht mit Vergleich zum gepinnten Modell; Empfehlung, für welche Rollenklassen es infrage kommt |
| Grenze | Eine neue Modellfamilie ist ein weiterer Lieferant, also L2 bei Gruender (`09`, QE3) |

## Stufe 2: je Mandat, in den Teams

1. **Pin ändern nur auf Probe:** Der Modell-Pin je Rolle (`10`, P8) bleibt, das neue Modell läuft parallel auf einem Prüfsatz der Rolle.
2. **Canary:** Probelauf durch Gate und Prüfanker.
3. **Abschlussprüfung wiederholen:** Das Team wiederholt mindestens die Abschlussprüfung mit denselben Kriterien wie beim alten Modell (`reifegates-dos-dor-dod.md`).
4. **Vergleich:** Nacharbeit, Einwände, Kosten und Erkennungsrate gegenüber dem alten Modell. Rollback ist der alte Pin.
5. **Abnahme:** Das Gremium bewertet (`../mandates/abnahmegremium.md`), das Ergebnis setzt ein Mensch.

## Was das kostet

Eine Wiederholung der Abschlussprüfung je Team bei jedem Modellwechsel ist teuer, wenn Modelle oft wechseln. Die Häufigkeit muss deshalb ein Mensch steuern: Nicht jede neue
Version wird übernommen. Der Prüfsatz der Stufe 1 entscheidet, ob sich Stufe 2 lohnt.

## Offen

Ab welcher Änderung gilt ein Wechsel als so groß, dass ein Team seine Reifestufe nicht behält? `09`, 7 regelt das noch nicht. Soll auch nach Änderungen an Prompt, Skill und Mandat erneut geprüft werden (*Vorschlag*)?
