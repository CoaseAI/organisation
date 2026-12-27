# Dashboards: was Menschen und führende Agenten sehen

**Richtung Gruender (2026-11-01):** Wir nutzen coaseAI als Kern für die Zusammenarbeit und Nachvollziehbarkeit der Agenten. Das Dashboard, das in coaseAI skizziert wird, ist hier auch Grundlage für AM/PO-Agenten auf Team-, Einheiten- oder Unternehmensebene, je nachdem, wie viele Abstraktionsebenen es gibt.

**Richtung Gruender:** Der Mensch sieht über das Dashboard, wie sein Backoffice arbeitet, an welchen Themen gearbeitet wurde und welche Entscheidungen ausstehen. Für die Zusammenarbeit zwischen dem Stabs-Agenten und Gruender und dem Sparring können wir das genauso machen: Der Stabs-Agent kennt das Dashboard mit den Themen, die auf Einheitenebene passieren, und sie gehen es gemeinsam durch, einschließlich aller Themen, die die Organisation von ihnen verlangt.

**Richtung Gruender:** Das Unternehmensdashboard zeigt die Prüfung außerhalb der Linien (Prüfzelle, Fehlerinjektion). Architekt und Stabs-Agent haben hier auch Zugriff, um wenn nötig Kontext herzustellen. Ziel ist, Gruender und dem Sparring ein gutes Gefühl über das Unternehmen und wie es steht zu geben.

Status: Entwurf. *Abgeleitet:* In coaseAI ist das bisher nur eine Skizze: eine Zeile für den Konnektor im Kundenbetrieb („traffic-light tile for the chain check, open approvals, metrics of the week, 12-week trend“, im Technik-Repo die Datei logging-validation.md unter docs/spec). Für die Zusammenarbeit von Agenten ist dort nichts beschrieben. Das Dashboard der Agenten muss also noch entworfen werden, die Einträge unten sind ein erster Zuschnitt.

## Ebenen (*Vorschlag*)

| Dashboard | Für | Zeigt | Quelle |
|---|---|---|---|
| **Backoffice** | ein Mensch mit seinem Agentenstab | Themen, ausstehende Entscheidungen, Rückmeldungen zu Protokollen. Inhalte nur über Freigaben aus persönlichen Ablagen | Extension, Codes und Status |
| **Team** | Team-PO, Team-AM | Stories und Status, Claims, Budget gegen Ist, offene Befunde, Risiken des Teams, Code-Verkehr | P11, P12, P1, Extension |
| **Einheit** | Einheiten-PO, Einheiten-AM, Stabs-Agent | Features und Etappe, Budget Betrieb und Weiterentwicklung, Doppelaufwand über Teams, Risiken der Einheit, Fälle des Leitstands | wie Team, verdichtet |
| **Unternehmen** | Gruender, das Sparring; Zugriff für Architekt und Stabs-Agent | Lage je Einheit, Unternehmensziele, Budget je Ziel, kognitives Budget, Freigaben und Alter, Risiken, Ergebnisse der Prüfung außerhalb der Linien | wie Einheit, plus P6, P7 |
| **Organisation** | Architekt, Gruender, das Sparring | alle Dashboards im Überblick, Reife, Struktur, Organisations-KPIs | P9, Extension |

## Regeln (*Abgeleitet* aus den Invarianten)

- **Werte kommen aus dem Log,** nicht aus Aussagen von Agenten. Ein Dashboard zeigt nur, was ein Werkzeug gebucht hat.
- **Gruender und das Sparring sehen dieselben Zahlen.**
- **Kennzahlen über Personen sieht nur die Person** (Invariante 7), auch im Backoffice.
- **Lesen, nicht steuern.** Ein Dashboard löst keine Handlung aus, ausstehende Entscheidungen gehen den Weg über die Freigabe (`freigabeprozess.md`). *Vorschlag.*

## Offen

- Wo es läuft: Das Technik-Repo hat es als Teil des Konnektors. Für die Firma reicht lokal zuerst eine erzeugte Datei, ohne eigene Plattform.
- Die Extension ist noch nicht gebaut (`zusammenarbeit-agenten.md`, N22). Bis dahin kommen die Code-Daten vom Bus P2.
