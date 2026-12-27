# 05 · Code-Katalog – Startkatalog der reason_codes für das Unternehmensmodell

> Allgemeines Beispiel mit frei gewählten Werten. Alle Grenzwerte sind Beispielwerte.

Stand: 2026-10-26 · Status: Entwurf v0.1 zur Freigabe · Schema: `arbeitsbeziehungen-kern.md` (Technik-Repo `coaseAI`, Konzepte), Abschnitt 4.2

Zweck: ein einheitlicher Startkatalog, aus dem die Blueprints je Rolle (`internes Dokument`) ihre Codes ziehen. Grundsätze, die für alle Codes
gelten, stehen einmal in `README.md` unter „Invarianten“.

---

## 1. Konventionen

**Aus dem Kern (Stand 2026-10-26):**
- Ein Code gehört zu genau einer Beziehung.
- Jeder neue Code ohne Eltern startet mit `ask`, auch Codes aus dem Firmen-Grundstock. Ausnahme nur über Addon A1 (Vorab-Freigabe).
- Verfeinerte Kind-Codes erben vom Eltern-Code. Nach der Richtung im Kern (Gruender, 2026-10-26) gilt das nur, wenn der Eltern-Code eine inhaltliche Grenze hat
  (Wertgrenze oder Objektbereich). In gesperrten Familien legen nur die Menschen beider Seiten einen Kind-Code an (Kern, Abschnitt 6, Punkt 12.11).
- Die wirksame Autonomie ist der restriktivste Wert.
- Kumulative `limits` gelten je Code; wer sie erreicht, bekommt `ask`.

**Autonomiestufe = Decke je Code** (hier festgelegt, damit Stufe und Autonomie nicht verwechselt werden):

| Autonomiestufe | Bedeutung für den Code | Spalte „Nach Bewährung“ |
|---|---|---|
| L3–L4 | darf nach Bewährung `auto` werden | **auto-K.** (typischer Kandidat) oder **ask** (möglich, aber selten sinnvoll) |
| L1–L2 | Decke `ask`: Ein Mensch entscheidet immer | **Decke** (Erweiterungsvorschlag `ceiling: ask`) |
| L0 und „nie“ | kein Code mit Agentenbeteiligung; nur reservierter Name | – (Liste in `03-governance-bausteine.md`, 3.2) |

Eine Hochstufung **innerhalb** der Decke ist keine Mandatsänderung, sondern ein Cockpit-Eintrag (Abschnitt 7). Eine Änderung der Decke ist eine
Mandatsänderung (L2, Eintrag in `../decisions/`). Ein Blueprint darf die Decke eines Codes verschärfen (`ceiling: ask` im Blueprint), nie lockern.

**Wertstufen relativ zum Freigeber** (Kind-Codes `*.tier1|tier2|tier3`):

| Stufe | Wer entscheidet |
|---|---|
| tier1 | der Freigeber; nach Bewährung automatisch möglich |
| tier2 | der Freigeber persönlich |
| tier3 | nächste Ebene oder Gremium, als Folgefall |

Die Beispielwerte stehen nur an einer Stelle: `03-governance-bausteine.md`, 3.4.

**Vorab-Freigabe für neue Beziehungen** (z. B. bei hoher Fluktuation im Team) ist kein Teil des Grundstocks, sondern Addon A1 im Kern
(Abschnitt 11.2): eine bewusste Entscheidung des Menschen, sichtbar in jeder betroffenen Beziehung, mit Zustimmung der Gegenseite (Bedingungen im
Kern als Vorschlag).

**Geld-Regel:** Codes mit dem Zeichen ◆ bewegen Geld oder binden Mittel. Sie sind erst ab Governance-Stufe 2 (`03`, Abschnitt 4) auto-Kandidaten.
Alternativ kann eine L2-Entscheidung (Eintrag in `../decisions/`) die Decke für eine eng umrissene Fallgruppe anheben; eine persönliche Regel allein
reicht dafür nicht, weil restriktiv gewinnt. Davor gilt Decke `ask`. Für coaseAI ist die Anhebung ausgeschlossen, solange `../README.md` Geld auf L1 oder L2 setzt. Für coaseAI gelten zusätzlich die
Autonomiestufen aus `../README.md`: Alles, was Geld bewegt oder nach außen geht, ist L1 oder L2 (`README.md`, Invariante 9; N9).

**Vorschlagstakt:** Code-Vorschläge kommen gebündelt, höchstens eine Handvoll je Tag (Kern, Abschnitt 6). Standard ist 14-täglich bzw. der Takt der
Retrospektive.

---

## 2. Erweiterungsvorschläge zum Schema (nicht im Kern v0.1)

Diese Felder tauchen in den Mustern wiederholt auf. Sie sind **Vorschläge** für den Kern bzw. die A2A-Extension, keine Entscheidung (`08`, E2).

| Feld | Bedeutung | Anlass |
|---|---|---|
| **Anfrage-Metadaten** `value_tier`, `value {amount, currency}`, `deadline`, `object_key`, `purpose_class` | Strukturierte Angaben zur Anfrage (Kern 4.3). Der **Stab der sendenden Seite** setzt sie, und der Agent der Gegenseite wertet sie aus, ohne Inhalte zu lesen. **Vertrauensannahme:** Die Gegenseite kann die Angaben nicht prüfen; ihr Stab gleicht sie stichprobenartig mit dem freigegebenen Inhalt ab. **Bei Systemquellen ohne Agent** (Workflow, Mail ohne Gegenagent) setzt der eigene Stab die Metadaten; `auto` ist dann nur zulässig, wenn Code und Metadaten aus strukturierten Systemfeldern stammen, nicht aus Freitext – sonst `ask`, im Zweifel höher klassifiziert | Wertstufen, Splitting, Fristen und Duplikate lassen sich sonst nur mit Inhaltszugriff erkennen – das verletzt die Trennung von Verhandeln und Lesen; Freitext darf keine autonome Handlung steuern (Injection-Sperre) |
| `relationship_type` | `line` · `functional` · `peer` · `service` · `project` · `customer` · `board` · `external` · `system` · `team` · `chain` | Spiegelung mit doppelter Bindung (`01`, 2.3) |
| **Rollenadressierung** `urn:role:<blueprint>#<instanz>` mit Pflichtfeld `responsible: urn:person:…` (verantwortlicher Mensch; Prinzipal eines Rollen- oder Service-Agenten ist der Rechtsträger, Kern, Punkt 12.10); in Regeln `who: ["role:…", "system:…"]` | Beziehungen zwischen Rolleninstanzen statt nur zwischen Personen | Klone, Service-Pools (`01`, Modellregel 2) |
| **Gleicher verantwortlicher Mensch an beiden Enden** | Die Beziehung ist eine interne Schnittstelle, getrennt nur auf Werkzeugebene. Die beidseitige Zustimmung ist dann *eine* menschliche Entscheidung mit Cockpit-Eintrag; Vier-Augen-Codes bleiben gesperrt, bis ein zweiter Mensch da ist | Startpfad mit einem Gründer (`08`, E9) |
| `ceiling: ask` | höchste erreichbare Autonomie | Autonomiestufen L1–L2 |
| `evidence: required \| optional \| none` | Nachweis je Code zuschaltbar | Grundmuster, Abschnitt 6; `03`, 3.6 |
| `four_eyes: { humans: 2 }` | zwei verschiedene Menschen; Agent und verantwortlicher Mensch zählen als ein Augenpaar | `03`, 3.3 |
| `separation_of_duties: { not_same_responsible_as: <code> }` | Funktionstrennung: nie derselbe verantwortliche Mensch | `03`, 3.3 |
| `deadline_policy: answer_before_deadline` | vor Ablauf einer Einspruchsfrist aktiv antworten oder „in Prüfung“ melden | Einspruchsfristen |
| `escalate_to` | Rolle, an die eskaliert wird (fachlich vs. disziplinarisch) | `01`, Modellregel 3 |
| `expires` | Ablaufdatum, z. B. für Ausnahmen; nie stillschweigend verlängert | `03`, 1.3 |
| Limit-Schlüssel | `max_auto_per_day\|week\|month`, `sum_per_month`, `value_cap`, `max_auto_per_object`, `max_repeats_per_object`, `max_reminders_before_ask`, `max_rounds`, `on_limit` | kumulative Grenzen gegen Splitting und Endlosschleifen |
| `trust_scope: relationship \| blueprint` | Bewährung je Beziehung (Kern) oder gebündelt je Blueprint × Code × Gegenrolle | Skalierung (`08`, Abschnitt 4, E8) |

---

## 3. Namensraum (entschieden im Kern, Abschnitt 4.6, 2026-10-19)

**Wurzeln werden zentral gepflegt, Verfeinerung ist frei** – mit den Grenzen für gesperrte Familien (Kern, Abschnitt 6). In v0.1 legt coaseAI die
Wurzeln fest; später übernimmt das eine definierte Rolle im Unternehmen, voraussichtlich CIO oder CAIO. Im Modell schlägt der Organisations-Agent
vor, und dieser Mensch gibt frei (anfangs der Gründer). Teams, Zellen und Abteilungen legen eigene Codes unter `individual` an.

| Gruppe | Wurzeln | Pflege (Familie) |
|---|---|---|
| Zusammenarbeit | `info` · `meeting` · `decision` · `delegate` · `review` · `task` · `absence` · `people` · `escalation` | Organisationsentwicklung |
| Steuerung und Planung | `plan` · `report` · `budget` · `offer` | Finanzen (GOV) |
| Teamsystem (Ablauforganisation, `02`) | `guardrail` · `backlog` · `commitment` · `capacity` · `chain` · `maturity` · `org` · `board` | Organisationsentwicklung |
| Governance | `policy` · `control` · `audit` · `risk` · `compliance` · `partner` · `privacy` · `incident` · `crisis` · `quality` | jeweilige GOV-Familie |
| Querschnittsleistung | `service` · `procurement` · `invoice` · `payment` · `expense` · `masterdata` · `internal_service` · `contract` · `asset` · `access` | Finanzen, Einkauf, IT (GOV) |
| **Reserviert** (L0, nur Erkennung) | `sign` · `consequence` · `comms` · `authority` · `legal` · `investigation` · `mna` · `codetermination` · `evidence` · `mandate` | Organisationsentwicklung |
| Team-eigene Codes | `individual.<team>.*` | das jeweilige Team |
| Auffangbecken | `unclassified` | – |

---

## 4. Katalog

◆ = Geld-Regel (Abschnitt 1). Typische Beziehung nach `relationship_type`.

Kern und `mdoffice.md` nennen teils nur Familien (`info.request`, `meeting.schedule`, `decision.request`). Gemeint sind die Kind-Codes dieses
Katalogs. Für die Holschuld bei der Primärquelle (Kern, Abschnitt 4.6) fehlt noch ein eigener Kind-Code unter `info.request`.

### 4.1 Zusammenarbeit

| Code | Bedeutung | Typische Beziehung | Nach Bewährung | Kumulative Grenze (Beispiel) | Nachweis |
|---|---|---|---|---|---|
| `auftrag_an` | Auftrag an eine Rolle mit Anhang; weckt sie. Nur über das Verb `auftrag_an` oder von der Plattform. Eigenname des Verbs, darum ohne Namensraum (*Vorschlag*, S-419, R-29). `info.*` weckt dagegen nicht (R-5) | system, line, team | auto-K. | – | required |
| `info.share` | Information für die Gegenseite markiert (Kern) | alle | auto-K. | – | – |
| `info.forward.fyi` | Weiterleitung zur Kenntnis, ggf. mit Einordnung | line, functional | auto-K. (Digest; feste Kreise) | 5 je Tag und Kreis | – |
| `info.cc.awareness` | nur in Kopie („mitwissen, nicht handeln“) | alle | auto-K. | ab 3 Kopien im selben Vorgang → ask | – |
| `info.report.periodic` | Finanz-, Management-, Projektberichte | functional, project | auto-K. (mit Abweichungsmarker) | – | – |
| `info.broadcast` | Rundschreiben, Newsletter, Großverteiler | system | auto-K. | – | – |
| `info.system.notice` | Systemhinweis ohne Handlungsbedarf | system | auto-K. (Sicherheitshinweise ausgenommen) | – | – |
| `info.request.opinion` | Meinungsabfrage an einen Kreis (Holschuld) | functional, peer | ask | 1 Erinnerung je Frist | – |
| `info.request.clarification` | Rückfrage zu Zuständigkeit oder Bekanntheit | alle | ask | – | – |
| `info.provenance.request` | Herkunft erfragen. Antwort als strukturierter Wert `primary`, `secondary` oder `unknown`, keine eigenen Codes (Kern, Abschnitt 4.6, Vorschlag) | alle | auto-K. | – | – |
| – (Antwort `secondary`) | Verweis und Owner der Primärquelle nur, wenn die Freigabe des Primär-Owners es erlaubt; sonst leitet die Gegenseite die Anfrage weiter (Kern, Abschnitt 4.6, Vorschlag) | alle | ask | – | – |
| `info.share.external` | vertrauliche Information nach außen | external | Decke | 0 für die höchste Klasse | required |
| `meeting.schedule.internal` | Termin für 1:1 oder kleine Runde | alle internen | auto-K. | 3 Verschiebungen je Termin; Fokusblöcke höchstens zur Hälfte belegbar | – |
| `meeting.schedule.external` | Termin mit Partner, Beratung, Dienstleister | external | Decke | 2 Verschiebungen je Termin | – |
| `meeting.reschedule` | Verschiebung, auch nach verfallenen Vorschlägen | alle | auto-K. | **3 je Termin** (vgl. Kern, Regel 9) | – |
| `meeting.invite.series` | Serien- oder Verteiler-Einladung | system | auto-K. („mit Vorbehalt“) | – | – |
| `meeting.attendance.assess` | Teilnahme, Absage oder Delegation vorschlagen | peer, board | ask | – | – |
| `meeting.prepare.preread` | Vorab-Unterlage für ein Gremium aufbereiten | project, board | ask | – | – |
| `meeting.prepare.briefing` | Briefing der eigenen Führungskraft | line (oben) | Decke | – | – |
| `meeting.minutes.review` | Protokollentwurf mit Einspruchsfrist beantworten | project, board | Decke · `deadline_policy` | – | – |
| `review.pending.notice` | vor Fristende aktiv „noch in Prüfung“ melden | project, board, alle | auto-K. | – | – |
| `meeting.invite.speaker` | Anfrage für einen Beitrag zu einer Veranstaltung | external | Decke | – | – |
| `decision.request.position` | Bitte um Einschätzung | alle | Decke | – | – |
| `decision.request.option` | Auswahl vorbereiteter Optionen | line, peer | Decke | – | optional |
| `decision.request.budget.tier1` ◆ | Mittelfreigabe ohne Bestellbezug, unterste Stufe | line (unten) | auto-K. | 5 je Woche, Monatssumme (Beispiel 3.000 €), 1 automatischer Fall je Vorgang; nach 2 Erinnerungen → ask | optional |
| `decision.request.budget.tier2` ◆ | Mittelfreigabe, mittlere Stufe | line (unten) | Decke | – | optional |
| `decision.request.budget.tier3` ◆ | Weitergabe an die nächste Ebene (Folgefall) | line (oben) | Decke | – | required |
| `decision.request.budget.target` ◆ | Zielbudget, Kostenziel | functional | Decke | – | required |
| `decision.request.priority.conflict` | konkurrierende Aufträge | chain, line | ask | – | – |
| `review.draft.deadline` | Entwurf mit Einspruchsfrist beantworten | alle | Decke · `deadline_policy` | – | – |
| `review.document.decision_paper` | Beschlussvorlage mit Versionsrunden kommentieren | line, peer | Decke | **3 Runden, dann Termin** | – |
| `review.document.comment` | Kommentare in gemeinsamen Dokumenten sammeln | alle | auto-K. | – | – |
| `review.circulation.no_objection` | Zustimmung ohne Anmerkung im Umlauf | peer | auto-K. (nur ohne offene eigene Kommentare und ohne Bezug zu eigenem Budget oder Stellen) | – | – |
| `review.financial.monthly_commentary` | Monatskommentierung, Forecast | functional | ask | – | – |
| `review.content.external` | Freigabe von Vortrag, Interview, Veröffentlichung | external | Decke (zusätzlich Kommunikationsfunktion) | – | required |
| `review.test.verdict` | Prüfurteil an einer Story: bestanden oder nicht bestanden, mit Regel-ID und Nachweis (G-62; Wortlaut, Decke und Beziehung sind *Vorschlag*, S-602), Spalte Nachweis ebenso *Vorschlag* | team | ask | – | required |
| `task.deliverable.request` | Zulieferung oder Datenabfrage mit Frist und Vorlage annehmen und verteilen | functional, line | ask | 1 Erinnerung je Frist; fehlender Rücklauf ≠ Nullmeldung | – |
| `task.deliverable.submit` | konsolidierte Zulieferung abgeben | functional, line | Decke | – | – |
| `task.draft.prepare` | Antwortentwurf im Auftrag der eigenen Führungskraft | line (oben) | Decke | – | – |
| `task.reminder.followup` | Erinnerung an offenen Punkt zuordnen | alle | auto-K. | – | – |
| `task.reminder.recurring` | gleichlautende Statuserinnerung an festen Kreis | system, functional | auto-K. | – | – |
| `task.signature.route` | Unterschriftenlauf organisieren (nicht unterschreiben) | service | auto-K. | – | – |
| `task.travel.prepare` | Reise planen und vorbereiten | service | auto-K. | – | – |
| `task.receipt.confirm` | Quittung an Dritte (Assistenz, Workflow), verknüpft über `reference_task_ids` | service, system | auto-K. | – | – |
| `task.misdirected` | falsch zugestellter Vorgang | alle | auto-K. | – | – |
| `absence.notice` | Abwesenheitsnotiz der Gegenseite | alle | auto-K. (nie antworten) | – | – |
| `absence.delegation` | eigene Abwesenheit, Vertretung | peer, functional | ask | – | – |
| `delegate.task.assign` | Aufgabe mit Abnahmekriterien übertragen; die Annahme bindet Zeit eines Menschen (Kern, Abschnitt 4.6). Ein Sprintagent verteilt nur, was ein Mensch zugeteilt hat; Zähler nur im Cockpit der eigenen Seite (Kern, Punkt 12.6, Vorschlag) | line (unten), team | in der Linie Decke, im Team auto-K. (Kern, Punkt 12.6, Richtung Gruender) | höchstens n offene delegierte Aufgaben je Woche und Beziehung | – |
| `delegate.task.claim` | Aufgabe selbst ziehen und zusagen; das Team beauftragt sich selbst (**Richtung Gruender**, N12; Code ist *Vorschlag*) | team | auto-K. | – | – |
| `delegate.task.done` | Aufgabe als fertig zurückmelden | line (oben), team | auto-K. | – | – |
| `delegate.task.return` | Aufgabe zurückgeben, mit Begründungscode | line (oben), team | ask | – | – |
| `people.staffing.request` | Ressourcen- oder Rollenanfrage | peer | Decke | – | – |
| `people.nomination` | Benennung von Vertretung, Teilnehmenden | functional, line | Decke | – | – |
| `people.recognition` | Dank, Glückwunsch vorschlagen | alle | ask | – | – |
| `escalation.raise` | Eskalation eingehen und strukturieren (liegt sofort beim Menschen) | alle | ask | – | optional |
| `escalation.support.context` / `.orientation` / `.challenge` | Interventionsstufen 1–3 des Servant Leaders (`02`, 3.4) | line | ask | – | – |
| `escalation.support.intervene` | Interventionsstufe 4 im vorab vereinbarten Handlungsrahmen | line | Decke | – | required |
| `escalation.next_level` | Weitergabe an die nächste Ebene | line | ask | wiederholte Eskalation desselben Objekts → nächste Ebene | – |
| `escalation.close` | Abnahme durch den Initiator | alle | ask | – | – |
| `escalation.vendor.delivery` | Dienstleister liefert nicht | external, project | Decke | – | optional |
| `escalation.customer.risk` | drohende Eskalation beim Auftraggeber | customer | Decke | – | – |

### 4.2 Steuerung, Planung und Teamsystem

| Code | Bedeutung | Typische Beziehung | Nach Bewährung | Kumulative Grenze (Beispiel) | Nachweis |
|---|---|---|---|---|---|
| `plan.contribution.request` | Planbeitrag anfordern (GOV → BP/OPS) | functional | ask | 2 Nachforderungen je Planungsrunde | – |
| `plan.budget.submit` / `plan.budget.adjust` | bottom-up einreichen, top-down justieren | functional | Decke | – | – |
| `plan.forecast.submit` | Vorschau einreichen | functional | auto-K. | 1 je Periode, 2 Korrekturen | – |
| `report.periodic.submit` | Bericht an Steuerung | functional | auto-K. | 1 je Periode und Objekt; jede Korrektur danach → ask | – |
| `report.kpi.explain_deviation` | Abweichung erklären | functional | ask | 3 Rückfragen je Objekt | – |
| `budget.forecast.deviation` | Umsatz- oder Kostenabweichung | functional | ask | Schwelle (Beispiel 10 %) | – |
| `budget.cut_round` ◆ | Kürzungsvorgabe, Verteilung von Absenkungen | functional, peer | Decke | – | – |
| `offer.prepare` | Angebot nach Preisregel vorbereiten | customer | auto-K. (nur Vorbereitung) | – | – |
| `offer.send` ◆ | Angebot nach außen | customer, external | Decke | – | required |
| `offer.price.deviation` ◆ | Abweichung vom Kalkulationswert | functional, customer | Decke | – | optional |
| `offer.decline` | Auftrag ablehnen | customer | Decke | – | – |
| `guardrail.publish.corporate` / `.strategic` / `.tactical` | Leitplanke veröffentlichen | line | Decke | – | required |
| `guardrail.digest` / `guardrail.feedback` | Leitplanke verdichten / Rückmeldung nach oben | line | auto-K. | – | – |
| `backlog.item.propose` | Backlog-Eintrag vorschlagen | team | auto-K. | – | – |
| `backlog.priority.change` | Priorität ändern (A: Product Owner) | team | Decke | – | – |
| `backlog.adhoc.intake` | ungeplanten Auftrag aufnehmen | customer, team | ask | Kapazitätspuffer je Takt | – |
| `commitment.give` | Commitment gegenüber Auftraggeber | customer | Decke | – | required |
| `commitment.at_risk` | Commitment gefährdet – Info an alle Betroffenen | customer, chain | auto-K. | – | – |
| `capacity.overload.signal` | Überlast melden | team, line | auto-K. | – | – |
| `chain.commitment` / `chain.change.request` / `chain.acceptance` | Zusammenarbeit in der Wertschöpfungskette | chain | ask | – | optional |
| `chain.schedule.change` | Terminänderung an den Auftraggeber | customer | ask | Obergrenze je Auftrag | – |
| `maturity.selfassessment.share` | Selbsteinschätzung teilen (nur das Team gibt frei) | team, line | Decke | – | – |
| `maturity.gate.apply` | Abnahmeprüfung anmelden | board | Decke | – | required |
| `org.change.request` | Organisationsänderung | line, board | Decke | – | required |
| `org.team.found` / `.split` / `.dissolve` · `org.unit.assign` | Strukturänderungen | line | Decke | – | required |
| `org.handover.mandate` | Übergabe eines Mandats an einen Menschen (`08`, Abschnitt 5) | line, board | Decke | – | required |
| `board.submission.prepare` | Beitrag zu Leitungskreis oder Gremium einreichen | board | Decke | 2 Fristverschiebungen je Vorlage | – |
| `board.decision.communicate` | Beschluss an den beschlossenen Verteiler | board | ask | Erweiterung des Verteilers → ask | required |

### 4.3 Governance

| Code | Bedeutung | Typische Beziehung | Nach Bewährung | Kumulative Grenze (Beispiel) | Nachweis |
|---|---|---|---|---|---|
| `policy.draft` | Vorgabe entwerfen | functional | auto-K. | 5 Entwürfe je Woche | – |
| `policy.consult.request` | Konsultation zu einem Entwurf | functional | ask | 1 offene je Vorgabe, 2 Erinnerungen | – |
| `policy.deviation.request` | Abweichung von einer Vorgabe beantragen | functional | Decke | 3 offene Ausnahmen je Vorgabe | required |
| `policy.release` | Vorgabe in oder außer Kraft setzen | functional | Decke | – | required |
| `policy.exception.request` | befristete Ausnahme | functional | Decke · `expires` | – | required |
| `policy.review_due` | Überprüfungstermin erreicht | functional | auto-K. | – | – |
| `control.execute` | beschriebene, deterministische Kontrolle ausführen | functional | auto-K. | Frequenz laut Kontrollbeschreibung | required |
| `control.assess.effectiveness` | Wirksamkeit beurteilen | functional | Decke · `separation_of_duties` | nie derselbe verantwortliche Mensch wie bei `control.execute` | required |
| `audit.documents.request` | Unterlagen für Prüfung anfordern | functional | ask | 1 Fristverlängerung | – |
| `audit.finding.followup` | Maßnahme aus Prüfung nachhalten | functional | auto-K. | 3 Erinnerungen je Feststellung | – |
| `risk.report.periodic` | Regelbericht Risiko (Entwurf) | functional | ask | – | – |
| `risk.report.adhoc` | Ad-hoc-Risiko: erst Leitung, dann Zentrale | functional | Decke | ähnliche Risiken aggregieren | required |
| `risk.accept` | Risiko einer Vorgabe bewusst akzeptieren (A beim Teamcoach bzw. Leitung) | team, functional | Decke | – | required |
| `compliance.gift.customary` | übliche Zuwendung | line | auto-K. | 2 je Gegenüber und Quartal | required |
| `compliance.gift.approve` | Zuwendung außerhalb des Üblichen | line | Decke | – | required |
| `compliance.conflict.disclose` | Interessenkonflikt anzeigen | line | ask | – | required |
| `compliance.donation.request.tier1` … `.tier3` ◆ | Spende, Sponsoring | functional | Decke | Summe je Empfänger und Jahr bestimmt die Stufe | required |
| `partner.screening.check` | Sanktions- und Sperrlistenprüfung | system | auto-K. | – | required |
| `partner.screening.hit` | Treffer – Vorgang gestoppt | functional | Decke | – | required |
| `privacy.processing.new` | neue Verarbeitung personenbezogener Daten (Votum Datenschutz, Vetorecht) | functional | Decke | – | required |
| `incident.report.first` / `.followup` / `.final` | Meldekette; verfeinert `.security`, `.safety`, `.privacy`, `.damage` | alle → bestellte Rolle | Zustellung sofort, nie gedrosselt; Einstufung und Abschluss Mensch | Grenzen unterdrücken nie; Häufung → zusätzliche Eskalation | required |
| `crisis.level.confirm` | Krisenstufe ab der mittleren bestätigen | board | Decke | – | required |
| `quality.gate.check` | Gate prüfen, Stopp inklusive | functional | auto-K. | – | required |
| `quality.gate.override` | Gate übersteuern | functional | Decke | 1 je Gate und Vorgang | required |

### 4.4 Querschnittsleistung

| Code | Bedeutung | Typische Beziehung | Nach Bewährung | Kumulative Grenze (Beispiel) | Nachweis |
|---|---|---|---|---|---|
| `service.request.catalog` (`.it`, `.accounting`, `.procure`, `.training`) ◆ | Leistung nach Katalog abrufen | service | auto-K. | 20–50 je Tag; Kostenwirkung über tier1 → ask | – |
| `service.issue.report` | Störung oder Klärfall beim Service | service | ask | 3 Wiederholungen je Objekt, dann Gespräch zwischen Menschen | – |
| `procurement.request.create` | Bestellanforderung anlegen | line | auto-K. | 15 je Tag | – |
| `procurement.request.approve.tier1` ◆ | Bestellanforderung freigeben, eigene Kostenstelle | line, system | auto-K. | 5 je Tag, Monatssumme (Beispiel 5.000 €) | optional |
| `procurement.request.approve.tier2` / `.tier3` ◆ | Bestellanforderung, höhere Stufen | line, system | Decke | – | optional |
| `procurement.order.contract` ◆ | Beauftragung, Vertrags- oder Kontingentänderung | functional | Decke | 3 Wiedervorlagen je Vorgang | required |
| `procurement.order.change.increase` ◆ | Erhöhung nach Freigabe (Kette beginnt neu) | functional | Decke | – | required |
| `procurement.receipt.confirm.machine` | Eingang bei maschinellem Nachweis bestätigen | system | auto-K. · `separation_of_duties` | nur maschineller Nachweis; nie derselbe verantwortliche Mensch wie bei `procurement.request.create` | required |
| `procurement.emergency` ◆ | Notfallbeschaffung | line | Decke | 2 je Quartal | required |
| `invoice.match.three_way` | Dreifachabgleich, Zahlungsvorschlag (keine Zahlung) | system | auto-K. | 25 je Tag, 1 Wiederholung je Rechnung | required |
| `invoice.check` | Rechnungsprüfung im Workflow (sachliche Richtigkeit) | system | Decke | Erinnerung nach 5 Tagen | required |
| `invoice.send` | Rechnung an Kunden versenden (Außenwirkung) | customer | Decke | – | required |
| `invoice.deviation.quantity` / `.price` | Abweichung → Bedarfsträger / Einkauf | functional | ask | – | optional |
| `payment.receipt.match` | Zahlungseingang einer Ausgangsrechnung zuordnen | system | auto-K. | Abweichung → ask | required |
| `payment.release` ◆ | Zahlung freigeben | functional | Decke · `four_eyes` | – | required |
| `expense.travel.request.standard` ◆ | Reise im Standard | line | auto-K. | Kosten je Reise ≤ tier1, 6 je Monat | required |
| `expense.travel.request.exception` ◆ | Reiseausnahme, Veranstaltung, Messe | line | Decke | – | required |
| `expense.travel.settle` | Reise abrechnen | line | auto-K. | Erinnerung vor jeder Verfallsstufe | required |
| `expense.hospitality.request` ◆ | Bewirtung externer Gäste | line | Decke | Beispielwert je Person | required |
| `expense.gift.employee_occasion` ◆ | Anlass-Zuwendung nach Katalog | line | auto-K. | 1 je Anlass und Person | required |
| `masterdata.costcenter.change.own_unit` | Kostenstellenwechsel innerhalb der eigenen Einheit | system | auto-K. | Tageslimit | – |
| `masterdata.costcenter.change` | Kostenstellenwechsel über Einheitsgrenzen | system | ask | – | – |
| `masterdata.vendor.bank.change` | Bankdaten eines Lieferanten ändern (Zweitkanal) | functional | Decke · `four_eyes` | 1 je Lieferant und Quartal | required |
| `internal_service.request` ◆ | interne Leistung abrufen | service | auto-K. | – | – |
| `internal_service.agreement.approve` ◆ | interne Leistungsvereinbarung freigeben (Zeichnung bleibt Mensch) | functional | Decke | – | required |
| `internal_service.outsource.approve` ◆ | Fremdvergabe trotz internem Angebot | functional | Decke | – | required |
| `contract.supplement.review` | Nachtrag prüfen | project, functional | ask | 3 Nachträge je Vertrag ohne erneute Prüfung | required |
| `asset.disposal.request` | Verwertung über zentrale Stelle | functional | ask | – | required |
| `access.document.grant` | Lesezugriff auf eigenes Dokument | alle internen | auto-K. (Bereichsmitglieder, Projektkontext) | – | – |

---

## 5. Exemplare im Format des Kerns

```yaml
# Mittelfreigabe, unterste Stufe – Einheitenleitung → Bereichsleitung
code: "decision.request.budget.tier1"
relationship: ["urn:person:einheitenleitung", "urn:person:bereichsleitung"]
parent: "decision.request.budget"          # Eltern ohne Wertgrenze: Kind erbt nicht, startet mit ask (Kern, Abschnitt 6, Richtung Gruender)
autonomy: ask
limits: { max_auto_per_week: 5, sum_per_month: "3000 EUR (Beispiel)", max_auto_per_object: 1, max_reminders_before_ask: 2 }
relationship_type: line                    # Vorschlag
evidence: optional                         # Vorschlag
status: active
# Anfrage dazu (Kern 4.3 plus Metadaten-Vorschlag, gesetzt vom Stab der sendenden Seite):
#   { code: decision.request.budget.tier1, ref: "share://einheit/<objekt>", value_tier: tier1,
#     value: { amount: 800, currency: EUR }, deadline: "2026-10-23", object_key: "<vorgang>", purpose_class: team_event }
```

```yaml
# Protokoll mit Einspruchsfrist – Programmleitung → Bereichsleitung
code: "meeting.minutes.review"
relationship: ["urn:person:programmleitung", "urn:person:bereichsleitung"]
autonomy: ask
deadline_policy: answer_before_deadline    # Vorschlag
status: active
```

```yaml
# Zahlung – nie auto, zwei Menschen
code: "payment.release"
relationship: ["urn:role:buchhaltung#1", "urn:role:budgetverantwortung#1"]   # Vorschlag Rollenadressierung
responsible: { "urn:role:buchhaltung#1": "urn:person:a", "urn:role:budgetverantwortung#1": "urn:person:b" }
autonomy: ask
ceiling: ask
four_eyes: { humans: 2 }                   # Agent + verantwortlicher Mensch = ein Augenpaar
evidence: required
status: active
```

```yaml
# Kontrolle ausführen vs. Wirksamkeit beurteilen
code: "control.assess.effectiveness"
relationship: ["urn:role:prozessverantwortung#1", "urn:role:unabhaengige-beurteilung#1"]
responsible: { "urn:role:prozessverantwortung#1": "urn:person:c", "urn:role:unabhaengige-beurteilung#1": "urn:person:d" }
autonomy: ask
ceiling: ask
separation_of_duties: { not_same_responsible_as: "control.execute" }
evidence: required
status: active
```

```yaml
# Meldekette – Zustellung nie blockiert
code: "incident.report.first.privacy"
relationship: ["urn:person:meldende-person", "urn:role:datenschutz#1"]
responsible: { "urn:role:datenschutz#1": "urn:person:e" }
parent: "incident.report.first"
autonomy: ask                              # heißt hier: liegt sofort beim verantwortlichen Menschen
limits: { on_limit: "escalate_cluster" }   # Grenzen unterdrücken nie eine Meldung
evidence: required
status: active
```

---

## 6. Reservierte Namen (L0)

Maßgeblich ist die Tabelle in `03-governance-bausteine.md`, Abschnitt 3.2. Sie nennt je Handlung den reservierten Namen. Reservierte Namen tragen
keine Ausführung. Sie dienen nur dazu, Versuche als Verstoß zu erkennen und zu protokollieren. Reservierte Wurzeln stehen in Abschnitt 3 unter „Reserviert“.
Viele reservierte Namen liegen aber unter gewöhnlichen Wurzeln (z. B. `review.consent.by_silence`, `procurement.split`). Sie werden am
vollständigen Namen und am Inhalt erkannt, nicht am Präfix (vgl. Kern, Abschnitt 4.6, Vorschlag).

---

## 7. Hoch- und Rückstufung (Richtung festgelegt im Kern, Punkt 12.1 und Addon A4, Abschnitt 11.3)

**Kern:** Hoch- und Rückstufung sind manuell und laufen über den Lebenszyklus (Kern, Abschnitt 6):
- Hochstufung: beide Seiten stimmen zu, Regel-Agent nach Regel oder Mensch (Kern, Regel 3);
- Rückstufung: jede Seite allein und sofort (Kern, Regel 4);
- Eintrag im Cockpit (Kern, Regel 7),
- **kein** Eintrag in `../decisions/`. Dort stehen nur Änderungen an Blueprint, Rollenmandat oder Decke.

**Addon A4 – Confidence Bands:** Automatische Verfahren sind ein Addon nah am Kern. Getrennt werden zwei Dinge:
- **Entscheidungsrahmen:** Der Mensch legt die Grenzen fest. Im Modell sind das Decke, Wertstufen und kumulative Grenzen.
- **Confidence Band:** legt die Autonomie innerhalb dieser Grenzen fest. Innerhalb des Bandes darf für n Fälle allein entschieden werden. Das Band
  bestimmt auch, ob eine Autonomiestufe automatisch oder per `ask` erhöht wird.

Der Regel-Agent ermittelt bzw. schlägt im Interview (das Gespräch führt der Stab, Kern, Abschnitt 7) individuelle Kennzahlen vor, gesamt, je Code oder je Code-Gruppe; der Mensch bestätigt. Die Regeln
bleiben einfach.

Im Kern noch offen (Punkt 12.1): Was bedeutet „n Fälle allein entscheiden“ – ein Kontingent je Zeitraum oder eine Schwelle für die Hochstufung?
Dieses Dokument nutzt die zweite Lesart. *Vorschlag aus dem Kern:* Eine automatische Hochstufung ist ein Antrag nach Regel 3, die Gegenseite stimmt zu.

**Kennzahlen, die der Regel-Agent vorschlagen kann (Beispielwerte):**
- **Hochstufung nach n Fällen in Folge ohne Korrektur:** n = 20 für `info`, `meeting`, `task`, `report`, `absence`; n = 50 für Geld-Codes, sobald die
  Geld-Regel sie zulässt.
  - Erwarteter Aufwand für n = 20: etwa 22 Fälle bei 99 % Treffern, 25 bei 98 %, 36 bei 95 % und 72 bei 90 %.
  - Die Schwelle trennt allein schwach: Auch ein Code mit 95 % Treffern schafft 20 in Folge in gut jedem dritten Anlauf.
- **Rückstufungsvorschlag über ein rollierendes Fenster:** Beispiel mindestens 3 Korrekturen in den letzten 100 `auto`-Fällen. Würde jede einzelne
  Korrektur zurückstufen, läge der dauerhafte `ask`-Anteil bei etwa E·q / (1 + E·q); das sind 64 % bei q = 5 %, 18 % bei 1 % und 2 % bei 0,1 %
  (q = Korrekturquote, E = Fallzahl bis zur Hochstufung).
- **Freischaltung über Abnahmen** bei Teams aus Menschen (`02`, 3.5):

| Abnahme (Buch) | freischaltbare Familien (Vorschlag) |
|---|---|
| Gründung | `info`, `meeting`, `task`, `absence` |
| Arbeitsbereitschaft | `backlog`, `capacity`, `report` |
| Abschluss | `chain`, `decision.request.budget.tier1`, Katalogabrufe |

**Herabstufung (Richtung Gruender, Kern, Abschnitt 11.3 und Punkt 12.1):** nicht automatisch, sondern als `ask`, damit Fehlalarme die Automatisierung nicht ständig zurückdrehen.
- **Statistische Signale** (Fenster-Quote, Indikatoren der Ablehnungsphase aus `02`, 3.5) erzeugen deshalb nur einen **Rückstufungsvorschlag**.
  Indikatoren der Ablehnungsphase gehen zusätzlich als Coaching- und Reflexionsbedarf an den Teamcoach und den Organisations-Agenten.
- **Harte Signale stufen sofort herab.** Der Kern schlägt zwei vor (Abschnitt 11.3): einen deterministisch erkannten Versuch, eine Grenze zu
  überschreiten, und einen Sicherheitsvorfall. Dieses Modell ergänzt die Decke sowie Rollenwechsel oder Austritt des verantwortlichen Menschen. Das Not-Aus stuft keine Codes herab, es wirkt als
  persönliche Regel `ask` (Kern, 11.3). Der Widerruf durch den Menschen ist ohnehin
  Kernfunktion. Das bloße Erreichen einer kumulativen Grenze stuft nicht herab; nach Kern-Regel 9 geht nur der einzelne Fall auf `ask`.
- Ohne harte Signale arbeitet ein Code auf `auto` weiter, solange ein Mensch die Rückfrage nicht beantwortet. *Vorschlag aus dem Kern:* Solange sie
  offen ist, gelten halbierte kumulative Grenzen.

**Gebündelte Bewährung (Vorschlag E8):** Mit `trust_scope: blueprint` laufen die Zähler je Blueprint × Code × Gegenrolle statt je Beziehung.
- Eine Hochstufung gilt für alle Instanzen.
- Eine Korrektur betrifft nur die Instanz; ein Rückstufungsvorschlag für das ganze Bündel entsteht erst, wenn die Quote im Fenster über alle
  Instanzen die Schwelle überschreitet.

Das weicht von Kern 4.2 ab (Codes je Beziehung). Ohne diese Bündelung trägt die Skalierungsvision nicht (`08`, Abschnitt 4).
