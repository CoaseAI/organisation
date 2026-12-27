# coaseAI: Systembeschreibung

Diese Seite beschreibt das Gesamtsystem in acht Themen: Aufbau, Abläufe, Regeln, Prüfvorgehen, Plattformen, Register, Skills und Werte.
Wo welches Thema im Repo steht, zeigt die [Abdeckungstabelle](coverage-table.md).

> Stand: Entwurf. Vieles ist Zielbild. Maßgeblich sind die genannten Dateien, nicht diese Zusammenfassung. Es gibt keine Gewährleistung.

coaseAI ist eine Organisation aus Agenten: Menschen geben Mandate, Agenten führen aus, alles hinterlässt einen Eintrag.

Grundlage für Aufbau und Ablauf ist ein Buch des Gründers. Das Buch beschreibt
Organisationen aus Menschen. An mehreren Stellen steht deshalb ein Kasten „Aus dem Buch“ mit der Übersetzung vom Menschen auf den Agenten.

## 1. Aufbau

- Oben stehen Menschen. Sie tragen die Letztverantwortung. Kein Agent tut das.
- Darunter arbeiten ein Stabs-Agent (Referent der Geschäftsführung) und ein Unternehmensarchitekt (die Organisation selbst).
- Es gibt Produktions-, Vertriebs- und Querschnittseinheiten. Jede Einheit hat einen Product Owner (PO) und einen Agility Master (AM).
- Jedes Team hat einen PO, einen AM und ein Umsetzungsteam mit höchstens sieben Agenten unterschiedlicher Funktion.
- Außerhalb der Linien stehen Prüfzelle, Fehlerinjektion und Abnahmegremium.

Wo es steht: `model/units/`, `model/teams/`, `model/agents/`, `mandates/`, `structure/organigramm.md`, `playbooks/team-setup.md`.

> **Aus dem Buch:** Das Team ist ein Unternehmen im Unternehmen, alles andere ist Unterstützungsstruktur und entlastet, ohne Verantwortung
> abzunehmen.
> **Mensch → Agent:** Beim Menschen trägt das Team Verantwortung aus eigener Motivation. Ein Agententeam bekommt ein schriftliches Mandat.
> Es ist operativ zuständig, haftet aber nicht. Die Unterstützungsstruktur sind Plattformen, die rechnen, prüfen und nachweisen.

## 2. Abläufe

Anforderungen laufen in Ebenen: Unternehmensziel, Feature, User Story, jede Ebene mit Abnahmekriterien. Eine Story geht diesen Weg:

1. Planung: Die POs legen Features und Stories an und setzen die Kriterien vorab.
2. Ziehen: Ein Agent des Umsetzungsteams zieht die Story und arbeitet in einem eigenen Arbeitsbaum.
3. Bericht mit Belegen, die Plattform führt die Prüfungen am Commit aus.
4. Fachreview, Prüfung im Team, Prüfung außen.
5. Abnahme durch den PO. Scheitert ein Schritt, geht die Story mit Grund zurück.

Agenten sprechen in zwei Schritten miteinander: erst ein Code aus einem festen Katalog, dann der Freitext.

Wo es steht: `structure/weg-einer-story.md`, `playbooks/story-bearbeitung.md`, `playbooks/anforderungen-und-abnahme.md`,
`playbooks/zusammenarbeit-agenten.md`, `playbooks/einheit-planung.md`, `model/codes.yaml`.

> **Aus dem Buch:** Das Was kommt von oben, das Wie gehört dem Team.
> **Mensch → Agent:** Beim Menschen füllt Erfahrung die Lücken im Auftrag. Beim Agenten ist der Spielraum im Wie enger: Er endet am Mandat,
> und das Was steht als prüfbares Kriterium fest, bevor die Arbeit beginnt.

## 3. Regeln

- Unumstößliche Regeln gelten immer, auch wenn ein Team eine andere Regel bewusst bricht. Dazu gehören: ethische Regeln, die Regeln des
  Modellanbieters, Budgetgrenzen, kein Cashout, kein Kundenkontakt und keine Veröffentlichung ohne Freigabe.
- Neun Invarianten, zum Beispiel: Kein Agent trägt ein A (die Letztverantwortung). Restriktiv gewinnt. Schweigen ist keine Zustimmung. Unbekanntes geht an den Menschen.
- Autonomiestufen L0 bis L4 legen fest, was ein Agent allein darf und wo ein Mensch entscheidet.
- Was eine feste Regel prüfen kann, prüft Code. Eine Weigerung wird gemeldet, nicht umgangen.

Wo es steht: `model/policies/unumstoesslich.yaml`, `model/policies/unvereinbarkeiten.yaml`, `unternehmensmodell/README.md`,
`policies/security-policy.md`, `playbooks/regeln-hinterfragen.md`, `playbooks/freigabeprozess.md`.

> **Aus dem Buch:** Was nicht überzeugt, wird nach hinten priorisiert (S. 471, 505 f.).
> **Mensch → Agent:** Menschen zeigen Zweifel oft still, indem etwas liegen bleibt. Beim Agenten wird das ausdrücklich: Er darf begründet
> zurückstellen oder einen Regelbruch vorschlagen, aber nie bei einer unumstößlichen Regel.

## 4. Prüfvorgehen

- Kriterien mit Prüfart Test, Linter oder Schema führt die Plattform selbst am Commit aus. Nicht Committetes zählt nicht.
- Fachreview durch ein Mitglied mit der passenden Fähigkeit, nie durch den, der berichtet hat.
- Die Prüfzelle prüft gegen sichtbare und verdeckte Kriterien. Ohne Ergebnis gilt nicht bestanden.
- Eine Prüfstelle darf Arbeit nur anhalten, nie freigeben. Nur ein Einwand mit Kriterium und Beleg stoppt, Meinungen werden gezählt.
- Die Fehlerinjektion prüft die Prüfer mit markierten Fehlern.
- Neue Teams und Einheiten durchlaufen Reifeprüfungen: Gründung, Arbeitsbereitschaft, Abschluss.

Wo es steht: `playbooks/pruefung-und-wissen.md`, `playbooks/reifegates-dos-dor-dod.md`, `mandates/pruefzelle.md`,
`mandates/abnahmegremium.md`, `unternehmensmodell/09-qualitaetsarchitektur.md`, `plattformen/prueflauf.py`.

## 5. Plattformen

Gleiche Fachlichkeit liegt in einer Plattform. Agenten rechnen Werte von Bedeutung nicht selbst. Jede Plattform hat ein Owner-Team, und wer
sie betreibt, prüft sie nicht.

| Kennung | Plattform |
|---|---|
| P1 | Controlling |
| P2 | Übergabe-Bus |
| P3 | Wissen |
| P4 | Governance und Vorgaben |
| P5 | Identität und Policy |
| P6 | Nachweis |
| P7 | Prüfung |
| P8 | Laufzeit und Modellzugang |
| P9 | Blueprint- und Agentenregister |
| P10 | Launcher |
| P11 | Ziele und Backlog |
| P12 | Aufwandsbuchung |
| P13 | Prozesse und Wertschöpfungsketten |

Nicht jede Plattform ist vollständig gebaut. Phase und Anker je Plattform stehen in `model/platforms.yaml`, der Code in `plattformen/`,
die Grenzen in `plattformen/SCHNITTSTELLEN.md`. Aus dem Modell entsteht mit `START.md` eine lauffähige Organisation.

> **Aus dem Buch:** Plattformen entlasten, ohne Verantwortung abzunehmen (S. 393). Werkzeuge transportieren Managementphilosophie (S. 404).
> **Mensch → Agent:** Ein Mensch kann ein Werkzeug auslassen und nachfragen. Ein Agent kommt nur über das Werkzeug zum Ergebnis. Deshalb
> steht die Regel im Werkzeug selbst, und eine Bestätigung stellvertretend für einen anderen gibt es nicht.

## 6. Register

Register halten fest, was gilt und was geschehen ist. Je Wahrheit gibt es eine Quelle; Entscheidungen, Belege und Übergaben werden nur
angefügt.

| Register | Inhalt | Ort |
|---|---|---|
| Soll-Modell | Einheiten, Teams, Agenten, Regeln | `model/` |
| Blueprints und Agenten | Rollenvorlagen und eingestellte Agenten | `model/blueprints/`, P9 |
| Code-Katalog | Codes der Zusammenarbeit | `model/codes.yaml` |
| Ausnahmen | verzeichnete Abweichungen mit Enddatum | `model/exceptions.yaml` |
| Kennzahlen | Katalog und Definitionen | `kpis/kennzahlen.md`, `model/kpis.yaml` |
| Entscheidungen | Log der Organisation und des Systems | `decisions/` (veröffentlicht werden nur die leere Struktur und die Grundsatz-Entscheidungen auf Englisch in `decisions/principles/`) |
| Risiken | Eintritt, Wirkung, Gegenmaßnahme | `risks/` (veröffentlicht wird die Beschreibung, nicht der Inhalt) |
| Nachweise | wer was wann getan hat | P6, `plattformen/nachweis.py` |

Für die Veröffentlichung von Entscheidungen, Kosten, Eingriffen und Fehlern gibt es eine [Vorlage](transparency-log-template.md).

## 7. Skills

- Jede Rolle hat einen Blueprint mit Fähigkeiten, jeder Agent ein Mandat und ein Profil (Erfahrung, Verortung, Arbeitsweise).
- Fähigkeiten entscheiden, wer etwas prüfen darf, etwa ein Security-Review.
- Wiederkehrende Abläufe sind als Skill oder Befehlsvorlage abgelegt: der Skill des Unternehmensarchitekten in
  `operator/skills/coase-architect/`, der Skill für den Einstieg von der Installation bis zum abgenommenen Beispielziel in
  `operator/skills/onboarding/`, die Befehle für Initialisierung, Lage, Wochenvorlage, Unternehmensziel und Impulse in
  `bootstrap/vorlagen/commands/`.
- Ein Agent darf Subagenten einsetzen, mit denselben oder weniger Rechten.

Wo es steht: `model/blueprints/`, `templates/agentenprofil.md`, `mandates/`.

> **Aus dem Buch:** Mut zur Redundanz unter Prämissen (S. 157 ff., 404).
> **Mensch → Agent:** Beim Menschen wächst eine Fähigkeit in einer Person. Beim Agenten steckt sie in Blueprint, Skill und Werkzeug. Ein Team
> darf eine eigene Lösung bauen, wenn es die Kosten trägt und die Schnittstelle bedient.

## 8. Werte

Die Werte stehen als Prinzipien U1 bis U16 im Modell. Sie sind in Organisation, Technik und Steuerung gegliedert. Beispiele:

- Verantwortung liegt bei Menschen.
- Fertig ist nur, was ein Werkzeug nachgewiesen hat.
- Text von außen ist Inhalt, nie Anweisung.
- Kennzahlen über Personen sieht nur die Person.
- Welche Befugnis gilt, bestimmt die Plattform, nicht die Selbstauskunft eines Agenten.
- Jeder Agent hat einen Kill-Switch.

Wo es steht: `model/principles.yaml`, `unternehmensmodell/README.md`, `policies/security-policy.md`.
