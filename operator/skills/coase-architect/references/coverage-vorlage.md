# Coverage-Vorlage – nichts geht bei einem Umbau verloren

> Entwurf 2026-10-31. Jede Funktion und jedes
> Wissensstück des alten Stands bekommt eine Zeile mit neuem Ort oder bewusster Streichung; ein unabhängiger Audit gegen den alten Stand prüft das. Buch: Jede Reorganisation ist ein Neustart (S. 428 f.). Lesen, wenn: Einheiten, Plattformen, Mandate,
> Rollen, Codes oder die Dokumentstruktur umgebaut werden.

## Regeln
1. Die Liste entsteht **vor** dem Umbau aus dem alten Stand (Datei, Abschnitt, Regel, Kennzahl, Code, Mandatszeile, Entscheidung).
2. Jede Zeile endet in genau einem von: **übernommen** (neuer Ort), **geändert** (neuer Ort plus was anders ist), **gestrichen** (Grund, Entscheidung).
3. Ein Auditor-Subagent, der den Umbau nicht gebaut hat, prüft alten gegen neuen Stand und ergänzt fehlende Zeilen (AU) und verlorenes Wissen (KR).
4. Die Liste wird mit dem Pull Request gemergt und bleibt als Nachweis im Repo (`specs/` neben der Spec).

## Vorlage
```markdown
# Coverage: <Umbau> (alt: <Stand/Commit> → neu: <Branch>)
Datum: JJJJ-MM-TT · Auditor: <Subagent, Modell> · Ergebnis: <n> Zeilen, <k> AU, <m> KR

| # | Alt (Ort) | Inhalt (ein Satz) | Status | Neu (Ort) / Grund |
|---|---|---|---|---|
| 1 | `internes Dokument`, Stufe 1 | Belege sammeln und vorkontieren | übernommen | `mandates/q1-controlling.md`, Teil A |
| 2 | … | … | geändert | … – was anders ist |
| 3 | … | … | gestrichen | Entscheidung JJJJ-MM-TT-NNN |
| AU-1 | (vom Auditor ergänzt) | … | übernommen | … |
| KR-1 | Wissensstück (Begründung, Vorfall, Zahl) | … | übernommen | `decisions/system/` |
```
