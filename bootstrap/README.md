# Bootstrap: die Organisation von Grund auf aufbauen

**Richtung Gruender (2026-11-01):** Es gibt einen Bootstrap-Ansatz, mit dem sich die autonome Organisation aus einem leeren Ordner mit den Installationsdokumenten
aufbauen lässt: erst lokal, später auf einer AWS-Kontostruktur (später festzulegen, derzeit Platzhalter). Der Grundstock legt fest, was es grundsätzlich gibt.

Stand: 2026-11-01 · Status: **Bootstrap v0, läuft auf macOS.** Der Weg für Gruender steht in `START.md`, der Befehl ist `bootstrap/spawn.py`. Er baut aus diesem Repo eine Firma in einem leeren Ordner: `model/` wird in die Laufzeit der Firma kompiliert, die Plattformen aus `plattformen/` laufen lokal als MCP-Server, die Agentendateien entstehen aus den Blueprints. Geprüft mit `bootstrap/test_ende_zu_ende.py --echt`: Ziel, Feature, Story, Commit, Prüfungen, Abnahmen, Sicherung, Einspielen in einen zweiten Ordner, mit echtem `claude` und Haiku. Einheiten-PO, Team-PO und den ersten Umsetzungslauf startet der Test mit `firma lauf`, die Prüfungen und Abnahmen danach der Takt. Offene Befunde: `../plattformen/OFFEN.md`.

## Grundstock

**Richtung Gruender:** was es grundsätzlich gibt, zum Beispiel mindestens Stabs-Agent, Architekt, eine Produktionseinheit, eine Querschnittseinheit, eine Vertriebseinheit und weitere.

| Element | Mandat | Modell | Stand |
|---|---|---|---|
| Gruender und das Sparring | – (Menschen, je eigenes A; Reichweite beim Sparring: N14) | – | Rolle des Sparrings: `unternehmensmodell/09-qualitaetsarchitektur.md`, 13 |
| Stabs-Agent | `mandates/stabs-agent.md` | `model/agents/stabs-agent.yaml` | Mandat v0.3 |
| Unternehmensarchitekt | `mandates/unternehmensarchitekt.md` | `model/agents/unternehmensarchitekt.yaml` | Mandat v0.3, Skill in `operator/` |
| Produktionseinheit A (coaseAI, der Kern, zuerst: **Richtung Gruender**, N24) | `mandates/einheit-a-tandem.md`, `mandates/team-muster.md` | `model/units/A.yaml` mit Team A1 | im Modell |
| Querschnittseinheit Q | `mandates/q1-controlling.md`, `mandates/governance-team.md`, `mandates/abnahmegremium.md`, `mandates/chaos-team.md`; Tandem nach Muster `mandates/einheit-a-tandem.md` | `model/units/Q.yaml` mit Teams Q1–Q5 | im Modell |
| Vertriebseinheit M | `mandates/markt-vertrieb.md`; Tandem nach Muster `mandates/einheit-a-tandem.md` | `model/units/M.yaml` mit Team M1 | im Modell |
| Organisationseinheit O (Eintrag 052) | `mandates/einheit-o-tandem.md`, `mandates/o1-organisation.md` | `model/units/O.yaml` mit Team O1, Produkt `organisation` | im Modell seit 0.11.0 |
| Produktionseinheit B, mdOffice (Eintrag 067) | Tandem nach Muster `mandates/einheit-a-tandem.md` | `model/units/B.yaml` ohne Team im Gerüst; Team B1 Produktdesign und Produkt mdoffice entstehen zur Laufzeit (`./firma produkt anlegen`, `./firma team anlegen`) | im Modell, Team zur Laufzeit |

**Richtung Gruender (2026-11-01, N2):** Es gibt immer eine Einheit, auch wenn es nur ein Team gibt. **Richtung Gruender (N11):** Die Prüfzelle bleibt je Auftrag, dazu Abnahmen und Fehlerinjektion. **Richtung Gruender:** Der Leitstand ist das Einheiten-Tandem.

**Richtung Gruender (2026-11-01):** Die Gegenposition, also die Minimalversion, ist nachvollziehbar, Gruender setzt sie aber aus. Wir brauchen eine funktionierende Version des Unternehmens, die von Grund auf hier auf dem Rechner ausgerollt werden kann, um in der Produktion ein Produkt zu erarbeiten, einschließlich aller notwendigen querschnittlichen und vertrieblichen Aktivitäten.

## Basisplattformen

**Richtung Gruender:** Dafür braucht es von Anfang an einige Basisplattformen (MCP-Server) mit einem Grundstock an Funktionen. Die Grundstockthemen werden noch festgelegt. Bisher genannt:

| Thema | Was (**Richtung Gruender**) | Katalog |
|---|---|---|
| Controlling | Planung, Forecasting, Soll/Ist-Steuerung mit Maßnahmen und deren Tracking, Abrechnung. Jedes Team arbeitet, hat Kosten geplant, steuert dagegen und rechnet ab | P1 |
| Ziele und Backlog | Unternehmensziele, Epics, Features, User Stories und Abnahmekriterien eintragen und per Status nachhalten, deterministisch | P11 |
| Buchungssystem | wie viel Aufwand (Tokens) ein Agent in eine Aufgabe gebucht hat, später Kosten je Ergebnis oder Outcome | P12 |
| Prozesse und Wertschöpfungsketten | Wertstrom messen; Prozesse erstellen, festlegen, ändern; Durchläufe messen und nach Tokenkosten bewerten. Dazu Governance-Vorgaben wie ISO: Abfolgen, Abläufe, Vier-Augen-Prinzipien, Qualitätskontrollen, Dokumentationsstrukturen. Alle Geschäftsprozesse und Qualitätsprozesse (Zulassung, Zertifizierung, Nachweise, gesetzliche Vorgaben) | P13 |
| HR | aktuelle Liste der Agenten, einschließlich neuer und archivierter, mit Fähigkeiten, geleisteten Arbeitsstunden gesamt und Verortung in der Struktur | P9 |
| Vorgaben | alle Vorgaben, die Agenten berücksichtigen sollen: Datenschutz, Security, Compliance, Architektur, Normungen | P4 |
| Technische Plattformen | nicht unbedingt MCP, sondern API-Endpunkte, zum Beispiel AWS; bewusst erstmal native Dienste des Cloud-Anbieters, bevor eigene Betriebsteams oder eine Betriebseinheit entstehen | `technische_plattformen` in `model/platforms.yaml` |

*Vorschlag*, ebenfalls für den Betrieb nötig: der Bus für Übergaben (P2), Identität und Kill-Switch (P5), Nachweis (P6), Prüfung (P7), Modellzugang (P8), der Launcher als einziger Startpfad (P10). Zuschnitt so dünn wie möglich, Owner in `model/platforms.yaml`. Nicht im Grundstock: Wissen (P3) über eine Dateisuche hinaus.

*Gegenposition:* Das Buch rät, Werkzeuge zuerst dezentral entstehen zu lassen, weil der zentrale Ansatz früh scheitert (S. 403). Zwölf Plattformen und drei Einheiten (seit 0.11.0 vier) vor dem ersten Kunden sind viel. Gruender setzt die Gegenposition aus (Entscheidung 006): Wir brauchen eine funktionierende Version mit einigen Basisplattformen von Grund auf. `playbooks/plattformen-bilden.md`.

## Vom leeren Ordner zur lokalen Organisation

| Schritt | Was | Erledigt, wenn |
|---|---|---|
| 0 Voraussetzungen | Rechner, Git, GitHub-CLI, Python 3.12 oder 3.14, Claude Code (installiert und angemeldet, wie in `../paket/firma-gruenden.md`, §1) | Werkzeuge melden ihre Version |
| 1 Repos | leeren Ordner anlegen; Firmen-Repo und Technik-Repo klonen oder neu anlegen; **lokale Git-Identität setzen**, nie die globale | `git config user.email` zeigt die Adresse, die für dieses Projekt gelten soll |
| 2 Regeln | `README.md`, `CLAUDE.md`, Invarianten (`unternehmensmodell/README.md`), Vorlagen (`templates/`), Richtlinien (`policies/`) | Verweisprüfung ohne neue Fehler (`operator/skills/coase-architect/scripts/check-links.py`) |
| 3 Modell | Grundstock in `model/` anlegen: Einheiten (Budget nur als Verweis, Beträge in P1), Prinzipien, Plattformen, Unvereinbarkeiten, Kennzahlen. Basisplattformen laufen lokal: MCP-Server auf dem Rechner, oder Python-Skripte, wo sie sich nicht einfach installieren lassen (**Richtung Gruender**). Version der Organisation setzen (`model/organisation.yaml`) | Prüfprogramm grün (`operator/uebergabe/linter/lint_model.py`) |
| 4 Mandate | je Agent ein Mandat, je Agent ein Profil (`templates/agentenprofil.md`); Freigabe durch Gruender, Eintrag in `decisions/` | „Freigegeben:“ ist ausgefüllt, in dieser Grundstruktur seit 0.14.0 bei allen 15 Mandaten, die ein Agent trägt (Eintrag 064; `plattformen/tests/test_modell_echt.py`). Die Freigabe steuert nichts, Rechte geben Blueprint und Profil (Ausnahme A-1). *Abgeleitet, v0:* Technisch hält das Budget ab: Ohne freigegebenes Budget läuft außer Stab und Architekt kein Agent. Die Agenten stehen im Modell weiter auf `draft`. Mit der Budgetfreigabe gibt Gruender eine Einheit zum Probebetrieb frei (Entscheidung 035) |
| 5 Rollen | Architekt und Stabs-Agent einrichten (`operator/README.md`, `internes Dokument`) | beide Rollen melden ihren Auftrag, jede mit eigener Identität |
| 6 Takt | erstes Gespräch mit dem Architekten, erste Montagsvorlage des Stabs (`playbooks/wochentakt.md`) | Wochenbericht liegt vor |
| 7 Erste Linie | erste Produktionseinheit durch die Prüfung zur Gründung (`playbooks/reifegates-dos-dor-dod.md`) | Ergebnis von einem Menschen gesetzt, Eintrag im Log |

## Von lokal nach AWS (Platzhalter)

**Richtung Gruender:** AWS kommt als Plattform, wenn der Prototyp des L4-Unternehmens Gruenders Rechner verlässt. Die Kontostruktur wird später festgelegt.

Platzhalter:
- Kontostruktur: `unternehmensmodell/10-plattformen-und-unternehmensarchitektur.md`, Abschnitt 7.1 und Frage PE8 (Mehrkonten mit Service Control Policies, *Vorschlag*). Die Aussagen zu AWS-Diensten sind
  nicht vollständig belegt (Prüfbericht, Abschnitt 7).
- Auslöser: `10` nennt ihn an zwei Stellen unterschiedlich. Das ist beim Durchgang durch `10` zu klären.

## Was hier noch fehlt

- die Arbeitskreise, auf die einige Mandate noch verweisen, haben kein Mandat,
- der Betrieb auf Linux und Windows ist nicht getestet, die Sandbox nur auf macOS,
- ein Durchlauf mit den Modellen aus dem Modell. Geprüft ist Haiku für alle, die anderen Modelle nur mit `firma pruefen --modelle`,
- Anbindung der Technischen Plattformen und von P5, P8 (Identität, Modellzugang): Die Identität ist logisch, alle Läufe nutzen dieselbe Anmeldung,
- Prüfpunkte für P11–P13 im Prüfbericht (`../unternehmensmodell/12-pruefpunkte-und-bedrohungsmodell.md`).

Grenzen, die man kennen sollte, stehen in `../plattformen/SCHNITTSTELLEN.md` unter „Grenzen“.

Was ins Repo gehört, Version der Organisation und Sicherung im Safe State: `repo-inhalt-und-sicherung.md`.
