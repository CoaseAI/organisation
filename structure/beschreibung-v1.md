# Beschreibung der agentenbasierten Organisation, v1

> **Kopf, keine Aussage über die Organisation.** Stand 2026-11-12, Entwurf. Lesehilfe: Die Sätze der Abschnitte 1 bis 6 tragen ihre Fundstelle in Klammern (`Datei, Abschnitt`), Pfade relativ zum Repo `organisation`.

## 1. Aufbau und Rollen

- Oberste Ebene sind Gruender (Product Owner, A) und das Sparring als Gegenpol mit eigenem A; bei Uneinigkeit entscheidet Gruender (`README.md`, Aufbau, N4, N14; `structure/organigramm.md`).
- Kein Agent trägt ein A; „verantworten“ heißt bei Agenten operativ zuständig (`README.md`, Aufbau, Invariante 1).
- Neben den Linien stehen der Stabs-Agent (Referent, Entscheider im vorgegebenen Rahmen) und der Unternehmensarchitekt (die Organisation selbst) (`README.md`, Aufbau; `mandates/stabs-agent.md`, `mandates/unternehmensarchitekt.md`).
- Einheiten gibt es immer, auch mit nur einem Team (N2). Jede Einheit besteht aus Einheiten-PO, Agility Master (Einheitencoach) und Umsetzungsteam; das Tandem ist der Leitstand (`README.md`, Aufbau; `structure/organigramm.md`).
- Grundstock heute: Produktionseinheit A, Querschnittseinheit Q (Teams Q1–Q5), Vertriebseinheit M, Organisationseinheit O (Team O1, seit 0.11.0) und Produktionseinheit B (mdOffice, Eintrag 067; `model/units/B.yaml` ohne Team im Gerüst, Team B1 entsteht zur Laufzeit) (`bootstrap/README.md`, Grundstock; `model/units/`).
- Ein Team hat PO, Agility Master und ein Umsetzungsteam mit höchstens sieben Agenten; die Sieben-Regel gilt nicht für Einheiten (`README.md`, Jeder Agent: Mandat und Profil, N19; `playbooks/team-setup.md`).
- Rollen im Team: PO plant und setzt den Rahmen, das Team zieht sich die Aufgaben, der Agility Master prüft Qualität, Prozesse, Vorgaben und Sicherheit, der PO nimmt inhaltlich ab (`README.md`, Prinzipien A, N12).
- Der Einheiten-PO gibt das Was vor und definiert die Abnahmekriterien; der Einheiten-AM prüft in allen Teams Vorgaben, Qualität und Normen (`README.md`, Aufbau; `playbooks/einheit-planung.md`).
- Außerhalb der Linien stehen Prüfzelle je Auftrag (N11) und Fehlerinjektion; ihre Ergebnisse laufen im Unternehmensdashboard zusammen (`README.md`, Aufbau; `playbooks/dashboards.md`).
- Jeder Agent hat ein schriftliches Mandat (autonom, Freigabe, tabu) und ein Profil (Fähigkeit, Erfahrung, Typ) (`README.md`, Jeder Agent; `templates/agentenprofil.md`; `model/agents/`).
- Autonomie läuft über die Stufen L0–L4; „nie“ ist keine Stufe (`README.md`, Autonomie und Reife, N6).
- Ziele, Features, Stories haben ein Format (User Story mit Abnahmekriterien) auf drei Ebenen; Epics erst mit Clustern (`README.md`, Abläufe über Teams hinweg, N18; `playbooks/anforderungen-und-abnahme.md`).
- Planung: Etappen mindestens zwei, höchstens vier, höchstens vier Sprints je Etappe (`model/organisation.yaml`, planung).

## 2. Architektur

- Agenten arbeiten gegen Plattformen (MCP-Server oder lokale Python-Skripte), die Fachlichkeit als Funktionen anbieten; das ist der deterministische Zwischenpunkt (`README.md`, Prinzipien B; `model/platforms.yaml`).
- Basisplattformen von Anfang an (Richtung Gruender): Controlling (P1), Ziele und Backlog (P11), Buchung (P12), Prozesse (P13), HR (P9), Vorgaben (P4); als Vorschlag, ebenfalls für den Betrieb nötig: Bus (P2), Identität und Kill-Switch (P5), Nachweis (P6), Prüfung (P7), Modellzugang (P8), Launcher (P10) (`bootstrap/README.md`, Basisplattformen; `model/platforms.yaml`).
- Der Code liegt in `plattformen/`, zur Laufzeit nur Python-Standardbibliothek (`README.md`, Struktur; `plattformen/SCHNITTSTELLEN.md`).
- Jedes Werkzeug antwortet `DECIDED` oder `REFUSED` mit Grund; der Nachweis wird zuletzt geschrieben, damit ein Rollback keinen Eintrag für Nichtgeschehenes hinterlässt (`plattformen/SCHNITTSTELLEN.md`, Antwortform).
- Das Modell `model/` ist die eine Quelle der Wahrheit; es wird nach `laufzeit/modell.json` kompiliert (`README.md`, Prinzipien B; `plattformen/SCHNITTSTELLEN.md`, modell.json).
- Gerüst und Laufzeit sind getrennt: Gerüst im Repo, Protokolle, Status, Backlog, Bus und Plattformdaten in der Laufzeit (`bootstrap/repo-inhalt-und-sicherung.md`, Trennung).
- Zusammenarbeit der Agenten: erst ein Code über den Bus P2 (bis die Extension läuft; danach über die A2A-Extension), dann Freitext; Text von außen bleibt Daten, nie Anweisung (`README.md`, Wie Agenten zusammenarbeiten, N22, Z. 41, 45 und 47; `model/platforms.yaml`, P2 = Übergabe-Bus).
- Unumstößlich: ethische Regeln, Regeln von Anthropic und Claude, Budgetgrenzen, Invarianten 1–9, Sicherheitsrichtlinie; kein Cashout, Kundenkontakt oder Veröffentlichung auf einer Webseite ohne Freigabe; Freigabe heißt nur Gruenders Go für genau das Paket (X6) (`README.md`, Prinzipien A, N9, N16, Z. 120; `model/policies/unumstoesslich.yaml`).
- Entscheidungen stehen append-only in zwei Logs: Organisation und System (`README.md`, Entscheidungen; `decisions/README.md`).
- Kosten: fixe und variable Kosten werden anteilig auf Agenten umgelegt, Tokens in Euro angenommen, Budget je Einheit und je Unternehmensziel (`README.md`, Prinzipien C, N8, N21, N23; `internes Dokument`).

## 3. Probabilistisch und deterministisch

- Leitsatz: so viel deterministisch wie spezifizierbar, so viel probabilistisch wie nötig, ein Mensch dort, wo Verantwortung haftet (`README.md`, Prinzipien B).
- Was sich mit einer festen Regel lösen lässt, geht nicht an ein Modell; modellgestützte Prüfungen finden Neues, feste Prüfungen halten Bekanntes dauerhaft fest (`README.md`, Prinzipien B).
- Deterministisch, darf blockieren: Schema, Lint, Tests, Mandats- und Grenzprüfung, Vollständigkeit der Nachweise (`unternehmensmodell/09-qualitaetsarchitektur.md`, 4.1).
- Probabilistisch: Klassifikation in eine geschlossene Liste ist die verlässlichste Art, freie Bewertung die unzuverlässigste; sie blockiert nur mit Evidenz oder als valider Einwand (`unternehmensmodell/09-qualitaetsarchitektur.md`, 4.1).
- Irreversibles oder nach außen Wirkendes: deterministisches Gate plus Mensch (`unternehmensmodell/09-qualitaetsarchitektur.md`, 4.1).
- Fertig ist nur, was ein Werkzeug nachgewiesen hat; die eigene Meldung eines Agenten genügt nicht (`README.md`, Prinzipien B).
- Vorschläge zu möglichen Plattformfunktionen werden über die Einheiten beim Architekten gesammelt, wenn es wiederkehrende Aufgaben sind, die man standardisieren oder deterministisch abbilden kann (`README.md`, Abläufe über Teams hinweg; `playbooks/plattformen-bilden.md`).
- Kriterien der Prüfart `test`, `linter`, `schema` prüft die Plattform selbst am Commit (`plattformen/prueflauf.py`).

## 4. Prüfstrukturen gegen Halluzinationen

- Die Aufgaben sind auf 8 Glieder verteilt: K1 Ziel, K2 Planen, K3 Beauftragen, K4 Produzieren, K5A Prüfen im Team, K5 Prüfen außerhalb, K6 Abnehmen und Freigeben, K7 Betreiben, Beobachten; diese Aufteilung wirkt auf Werkzeugebene: Kein Agent kann gleichzeitig erzeugen, Kriterien setzen und freigeben (`unternehmensmodell/09-qualitaetsarchitektur.md`, 3.1).
- Unvereinbarkeiten werden technisch je Identität erzwungen (`model/policies/unvereinbarkeiten.yaml`, UV1; `unternehmensmodell/09-qualitaetsarchitektur.md`, 3.2).
- Grenze der Kette: K2–K7 sind Agenten desselben Menschen; sie verteilt die Aufgaben, erzeugt kein zweites Augenpaar. Unabhängig ist nur der Beirat (`unternehmensmodell/09-qualitaetsarchitektur.md`, 3.1; `beirat/`).
- Nur ein valider Einwand mit Kriterium und Beleg stoppt, Meinungen werden gezählt (`README.md`, Prinzipien A; `unternehmensmodell/09-qualitaetsarchitektur.md`, 6).
- Eine Prüfstelle darf Arbeit nur anhalten, nie freigeben, und wie gut sie arbeitet, wird selbst kontrolliert (`README.md`, Prinzipien B).
- Wer prüft, hat das Geprüfte nicht selbst erzeugt; verdeckte Kriterien sieht das produzierende Team nie (`unternehmensmodell/09-qualitaetsarchitektur.md`, 3.1, K4/K5; `mandates/pruefzelle.md`).
- Fehlerinjektion: Kampagnen beweisen Erkennungsraten, Inline-Injektion überwacht Drift (`unternehmensmodell/09-qualitaetsarchitektur.md`, 5 und 8; `mandates/fehlerinjektion.md`).
- Vier Ebenen: Arbeit, System der Teams (S¹), System der Prüfer (S²), System des Ganzen (S³) (`unternehmensmodell/09-qualitaetsarchitektur.md`, 5).
- Nachweise sind nur anfügbar; Belege und Logs ändern ist „nie“ (`README.md`, Prinzipien B und Autonomie, Tabelle).
- Reifeprüfungen zu Gründung, Arbeitsbereitschaft und Abschluss; Autonomie nur über bestandene Abnahmen (`README.md`, Autonomie und Reife; `README.md`, Prinzipien A, Z. 112; `playbooks/reifegates-dos-dor-dod.md`).
- Der Agility Master prüft Einhaltung der Vorgaben, etwa ob alle relevanten Vorgaben-MCPs konsultiert wurden; Vorgaben liegen in P4 (`README.md`, Prinzipien A, N12; `bootstrap/README.md`, Basisplattformen, P4).
- Neue Modelle durchlaufen eine zweistufige Evaluation (`README.md`, Autonomie und Reife; `playbooks/modell-evaluation.md`).
- Chaos-Team stört das laufende System und prüft, ob die Mechanismen greifen (`README.md`, Prinzipien B, N13; `mandates/chaos-team.md`).

## 5. Bootstrap

- Die Organisation entsteht aus einem leeren Ordner mit einem Befehl, erst lokal, später AWS (Platzhalter) (`bootstrap/README.md`; `bootstrap/START.md`).
- `bootstrap/spawn.py` baut aus dem Repo eine Firma in einem leeren Ordner und ruft dafür `bootstrap/erzeugen.py` auf; `model/` wird in die Laufzeit kompiliert, die Agentendateien entstehen aus den Blueprints, und `bootstrap/erzeugen.py` schreibt die MCP-Konfiguration (`.mcp.json`, `laufzeit/mcp/<kennung>.json`) (`bootstrap/README.md`, Kopf; `bootstrap/spawn.py`, `_erzeugen_und_pruefen`; `bootstrap/erzeugen.py`).
- Geprüft durch `bootstrap/test_ende_zu_ende.py`: Ziel bis Abnahme, Sicherung, Einspielen in einen zweiten Ordner (`bootstrap/README.md`, Kopf).
- Die Minimalversion (`unternehmensmodell/10-plattformen-und-unternehmensarchitektur.md`, 7.2) ist ausgesetzt; verlangt ist eine vollständige, lokal ausrollbare Firma (`bootstrap/README.md`, Grundstock, Richtung Gruender 2026-11-01).
- Bootstrap und Sicherung dürfen nichts von einem bestimmten Rechner voraussetzen (`README.md`, Bootstrap, 2026-11-01).
- Sicherung nur im Safe State, wenn nichts arbeitet; Secrets nie im Repo, nie im Backup im Klartext (`bootstrap/repo-inhalt-und-sicherung.md`, Kopf und Trennung; `plattformen/sicherung.py`).
- Offene Befunde des Bootstrap stehen in `plattformen/OFFEN.md` (`bootstrap/README.md`, Kopf).

## 6. Versionierung

- Die Organisation hat eine Versionsnummer, geführt in `model/organisation.yaml`, Schlüssel `version`; Erhöhen regelt `bootstrap/repo-inhalt-und-sicherung.md` (`model/organisation.yaml`, Kopfkommentar; `README.md`, Bootstrap, N13).
- Regel LR18 meldet eine fehlende Version und prüft die Planungsgrenzen in `model/organisation.yaml` (`model/organisation.yaml`, Kopfkommentar; `model/README.md`, LR18).
- Ins Repo gehört nur das Gerüst; Protokolle, Arbeitsergebnisse, Status nicht (`README.md`, Bootstrap, N13; `bootstrap/repo-inhalt-und-sicherung.md`, Trennung).
- Es gibt keine Testumgebung im laufenden System; eine Testumgebung entsteht per Bootstrap in einem separaten Ordner (`bootstrap/repo-inhalt-und-sicherung.md`, Kopf, N13).
- Änderungen an `model/` ändert nur ein von Gruender gemergter Pull Request; Ausnahme: ein Merge durch den Architekten, den Gruender im Entscheidungseintrag wörtlich gibt (Eintrag 053, Ausnahme zu ADR-0003) (`README.md`, Prinzipien C; `internes Dokument`; `mandates/unternehmensarchitekt.md`, „außer bei einer Ausnahme“).
- Jede Freigabe durch Gruender steht mit Datum, Grund, Nachweis in `decisions/` (`README.md`, Entscheidungen; `decisions/README.md`).
- Neue Versionen der Organisation aus dem Produkt `organisation` schlägt das Team O1 mit Freigabe vor; das laufende Gerüst ändert es nie (`mandates/o1-organisation.md`; `mandates/unternehmensarchitekt.md`).
- Heute liegen Wochenwerte in `kpis/`, Freigaben von Gruender in `decisions/` und das Risikoregister in `internes Dokument`; mit dem ersten Laufzeit-Agenten wandern sie in den Laufzeit-Ordner, Freigaben von Gruender bleiben als Nachweis auch dort append-only (`bootstrap/repo-inhalt-und-sicherung.md`, „Was sich dadurch ändert“).

## Prüfhinweis

> Kopf, keine Aussage über die Organisation: 6 von 6 Abschnitten. Fundstellen sind Pfade im Repo `organisation` im Stand dieses Zweigs.
