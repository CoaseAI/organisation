# Weg einer Story

Von der Planung bis zur Abnahme, mit den Werkzeugen, die ihn tragen (Plattformen unter `../plattformen/`, hier `backlog.py`, `planung.py`, `werkstatt.py`, `fachreview.py`). Ablauf mit Besitzer und Schritten: `../playbooks/story-bearbeitung.md`.

1. **Planung.** Der Einheiten-PO legt Features an (`eintrag_anlegen`), der Team-PO legt Sprints an (`sprint_anlegen`), plant Stories ein (`story_einplanen`), schätzt (`sprint_schaetzen`) und meldet sein Team fertig (`team_fertig`; Einheit: `einheit_fertig`).
2. **Kriterien und bereit.** Der Team-PO setzt Abnahmekriterien vorab (`kriterium_setzen`) und die Story auf bereit (`bereit_setzen`).
3. **Ziehen.** Der Umsetzer zieht die Story (`ziehen`) und legt den Arbeitsbaum an (`arbeitsbaum_anlegen`).
4. **Bauen.** Committen mit `commit_erstellen`. Den Hauptzweig arbeitet die Plattform ein (Merge-Queue, `mergequeue.py`); der Umsetzer nur nach einer Rückgabe, deren Text es verlangt, nie bei geändertem Stand oder `objekte_unecht`, mit `einarbeiten_anfordern`. Ausnahme: Ist ein voller Lauf am eigenen Commit aus einem Grund der Umgebung rot (zum Beispiel sandbox_fehlt) und der Hauptzweig inzwischen weiter, arbeitet der Umsetzer ihn ohne Rückgabe ein und misst den neuen Commit voll.
5. **Bericht.** `bericht_abgeben` mit Belegen; die Plattform prüft Kriterien mit Prüfart test, linter oder schema selbst am Commit.
6. **Prüfung im Team.** Fachreview (`fachreview_abgeben`), dann `team_pruefung` durch den Agility Master.
7. **Prüfung außen.** `aussen_pruefung` durch die Prüfzelle; Einwände stoppen die Kette.
8. **Abnahme.** `abnehmen` durch den Team-PO, erst wenn jede Vorgängerin abgenommen oder verworfen ist; danach das Feature durch den Einheiten-PO. Mit `release_kennzeichnen` (PO) gekennzeichnete Stories stehen in der Merge-Queue vorn.
9. **Rückweg.** Scheitert ein Schritt: `zurueckgeben` mit Grund, die Story beginnt eine neue Runde.
