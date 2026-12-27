# 09 · Qualitätsarchitektur – deterministische und probabilistische Prüfpunkte im Agentenunternehmen

> **Lesehinweis 2026-11-01** (*Abgeleitet* aus Richtung Gruender): Gruender hat die Fragen N1–N25 beantwortet (`../decisions/system/`), der Text ist darauf umgestellt. L0–L4 ersetzt die Mandatsstufen (Umrechnung: `README.md`). Die Trennung läuft im Team, die Prüfzelle bleibt je Auftrag. In der Einheit entscheidet das Tandem, darüber der Stabs-Agent im Rahmen. Es gibt immer eine Einheit, auch mit nur einem Team, der Schnitt nach Funktion ist überholt, die Minimalversion ist ausgesetzt. Eine Unternehmensiteration läuft drei oder sechs Monate. Rechnungen und Beispielschwellen, auch „zwei Unternehmenstakte“, stammen aus dem früheren Stand. Wo Gruender als Freigebender steht, gilt die Regel aus Abschnitt 13 (N14).

> Allgemeines Beispiel mit Anwendung auf coaseAI (Abschnitte 11–13). Quelle ist das veröffentlichte Buch des Gründers; Seitenangaben „S.“ wie in
> `02` = gedruckte Seitenzahlen. Keine personenbezogenen Daten Dritter (`internes Dokument`).
> Alle Zahlen sind frei gewählte Beispielwerte.

Stand: 2026-11-01 · Status: **Entwurf v0.3a, nicht freigegeben** · Grundlage: Dialog Gruender ↔ Claude vom 2026-10-28 bis 2026-10-31; v0.3 nach dem
Fable-Auftrag (kritische Prüfung, gerechnete Zahlen) · Plattformen und Architekt: `10` · Prüfpunktmatrix
und Bedrohungsmodell: `12` · Rechenwege: Abschnitt 4.4 und 8.1 (Annahmen gekennzeichnet)

**Lesehilfe** (wie im Arbeitsbeziehungs-Kern):
- **Richtung Gruender** = von Gruender im Dialog vorgegeben.
- *Vorschlag* = Ausarbeitung, von Gruender nicht bestätigt.
- *Abgeleitet* = folgt aus bestehenden Invarianten, Autonomiestufen oder Entscheidungen.
- *Gegenposition* = Einwand gegen eine Richtung oder einen Vorschlag.
- Ohne Kennzeichnung: Zusammenfassung des Buchs oder bestehender Dokumente.

Zweck: festlegen, **wie ein Unternehmen, das fast nur aus Agenten besteht, seine Qualität hält** – mit einem bewussten Mix aus deterministischen und
probabilistischen Prüfpunkten, mit Prüfern, die selbst geprüft werden, und mit zusätzlichen Anforderungen für die Produktion. `02` übersetzt das
Organisationssystem des Buchs, `03` die Governance-Bausteine, `05`, Abschnitt 7 die Hoch- und Rückstufung. Dieses Dokument ergänzt die Frage, die dort
offen ist: **Wer prüft was mit welcher Methode, und woran erkennt man, dass die Prüfung wirkt?**

---

## 1. Ausgangslage – Richtung Gruender

**Richtung Gruender (2026-10-31):**
- In der *Economy of Intent* setzt sich ein Agent zwischen die digitale Außenwelt und den Menschen. Digitaler Lebens- und Arbeitsalltag werden
  entlastet; Backoffice und digitale Zusammenarbeit übernehmen Agenten.
- Dasselbe Modell erlaubt, **Unternehmensprozesse bis hin zu einem ganzen Unternehmen zu simulieren und zu betreiben**. Startups bauen aus, bestehende
  Unternehmen gründen neue Bereiche oder digitale Produktlinien, **ohne Mitarbeitende einzustellen**.
- Grundlage sind die Erfahrungen moderner regulierter Organisationen (Buch), das A2A-Protokoll mit der coaseAI-Extension,
  Mandate je Agent und Ziele auf Unternehmensebene.
- Qualität braucht einen **guten Mix aus deterministischen und probabilistischen Prüfpunkten** in den Prozessen. Die **Produktion** unterliegt
  zusätzlichen Anforderungen.
- **Produktionslinien:** (1) A2A-Extension produzieren, verwalten und supporten, (2) mdOffice produzieren; weitere Linien folgen (Agenten für
  unternehmensübergreifende Zusammenarbeit, ggf. Webauftritt). **Richtung Gruender (N24, N25):** Erst coaseAI, der Kern, Gruender ist der Anforderer für Version 1.0; danach Veröffentlichung auf GitHub einschließlich W3ID, dann mdOffice, nach den erfolgreichen Tests.
- Planen, Umsetzen, Prüfen und Freigeben liegen bei verschiedenen Identitäten, und was beim Prüfen auffällt, verbessert den nächsten Durchlauf.
- Eine **menschliche Sparring-Rolle** auf oberster Ebene wird eingeplant (Abschnitt 13).
- **Ergänzt am 2026-10-31:**
  - Für **jede Produktion und für den gesamten Querschnitt/Governance** gibt es eine Abstraktionsebene, eine **Einheit mit Einheiten-Tandem** für
    ihre Teams. Gruender steuert die Einheiten (Abschnitt 11).
  - Menschen unterscheiden sich nach Typ, Erfahrung und Orientierung (introvertiert/extrovertiert, „machen ihren Stiefel“ vs. umtriebig, vernetzt,
    auf Konferenzen und in der Presse unterwegs). Das soll konzeptionell in die Skills der Agenten einfließen, um Ergebnisse ausgewogener zu machen und
    in sinnvollen Iterationen **bereichsübergreifende Impulse** zuzulassen, ohne dass Agenten die Linie wechseln (Abschnitt 12).
  - Notwendige Querschnittsthemen werden als **Plattformen mit deterministischen Ankern** bereitgestellt; dazu ein **Single Point of Truth** mit einem
    **Unternehmensarchitekten** (`10`).

**Was neu ist gegenüber `01`–`08`:** Dort ist geregelt, *wer* entscheiden darf (Stufen, Decken, Codes). Hier geht es darum, *wie gut* entschieden und
produziert wird, und wie das Unternehmen das misst, ohne dass der Gründer jeden Fall selbst prüft.

**Richtung Gruender (2026-11-01, Kommentare zum README):**
- Das Buch ist die Grundlage für den gesamten Ablauf und Aufbau der Organisation.
- coaseAI ist der Kern der Kommunikation zwischen den Agenten: erst Codes der Extension, dann der Austausch von Inhalten (`../playbooks/zusammenarbeit-agenten.md`).
- Neben dem Mandat hat jeder Agent ein Profil aus Fähigkeit und Erfahrung, Verortung und Typ (12.3).
- Mandate bilden eine Hierarchie; der PO einer Einheit verantwortet gemeinsam mit dem Agility Master die Produktion (11.2).
- Gruender ist Product Owner der jeweils nötigen Abstraktionsebene, das Sparring sein Gegenpol (11.3, 13).
- Reifeprüfungen für Start, Bereitschaft und Abschluss führen neue Teams und Einheiten, mit technischen, für Agenten prüfbaren KPIs und einem Gremium im Querschnitt (7).
- Neue Modelle durchlaufen einen Eval-Prozess in zwei Stufen (7).
- Kennzahlen gibt es in drei Klassen (14).
- Weitere Prinzipien, ebenfalls vom 2026-11-01: Die Trennung von Planen, Erarbeiten und Prüfen läuft innerhalb des Teams, nicht zwischen Teams (3.1, 11.1). In der Einheit entscheidet das Einheiten-Tandem (11.2). Agenten dürfen selbst Strukturen bauen; je Einheit gibt es ein Budget, gegen das gemessen wird (11.4). Sich selbst auflösen bleibt eine gute Regel (9). Regelbrecher und unsinnige Regeln (9, 12.4). Ein Chaos-Monkey-Team im Querschnitt (11.1).

---

## 2. Grundsätze (Q1–Q19)

| # | Grundsatz | Herkunft |
|---|---|---|
| Q1 | **So viel deterministisch wie spezifizierbar, so viel probabilistisch wie nötig, ein Mensch dort, wo Verantwortung haftet.** | *Vorschlag*; „deterministisch vor Modell“ (`03`, 1.1) |
| Q2 | **Sandwich:** probabilistisch erzeugt → deterministisch begrenzt → probabilistisch beurteilt → deterministisch freigegeben. Kein probabilistischer Schritt steht allein. | *Vorschlag* |
| Q3 | Kein probabilistisches Urteil löst **allein** eine irreversible Handlung oder Außenwirkung aus. | *Abgeleitet* aus den Autonomiestufen (`../README.md`) |
| Q4 | **Funktionstrennung auch in der Methode:** Prüfer und Erzeuger unterscheiden sich in Rolle, Identität **und** Methode (anderes Modell, deterministische Prüfung oder Mensch). Gleiche Modelle mit gleichem Kontext sind keine zweite Prüfung, weil ihre Fehler korreliert sind. | *Vorschlag* |
| Q5 | Getrennte Agenten sind Funktionstrennung **auf Werkzeugebene**. Sie ersetzen nie das Vier-Augen-Prinzip zwischen Menschen. | Invariante 6 (`README.md`), `03`, 3.3 |
| Q6 | **Prüfkriterien entstehen vor der Produktion**, gesetzt vom PO (K2; *Abgeleitet* aus N12); das Wie gehört dem Umsetzungsteam. | Was/Wie-Trennung (S. 290, 449) |
| Q7 | **Verdeckte Prüfanker:** Ein Teil der Prüfkriterien ist der produzierenden Rolle nicht bekannt. | Bewertungsmaßstäbe, die nur das Gremium kennt (S. 132) |
| Q8 | **Blockieren darf nur ein valider Einwand** – gebunden an ein Kriterium und prüfbare Evidenz. Alles andere ist Meinung und wird protokolliert. | Meinungen vs. valide Einwände (S. 442 f.) |
| Q9 | **Probabilistische Prüfpunkte entdecken, deterministische erinnern.** Wiederkehrende valide Einwände werden zu deterministischen Prüfungen; Prüfungen ohne Wirkung werden abgeschafft. | Governance-Bibliothek (S. 201 f.); Strukturen, die sich abschaffen (S. 443 ff.) |
| Q10 | **Die Prüfer werden geprüft** – mit bekannten, eingeschleusten Fehlern, nicht mit Selbstauskunft. Wer eine Kontrolle ausführt, beurteilt nie ihre Wirksamkeit. | Selbsteinschätzung reicht nicht (S. 63 f.); `control.assess.self` ist L0 (`03`, 3.2) |
| Q11 | **Konsequenzen sind Konfigurationsänderungen.** Agenten lernen nicht aus Schmerz; jede Konsequenz muss in Codes, Kriterien, Prüfungen, Rollen oder Mandate übersetzt werden. | *Vorschlag*; Gegenstück zu den gestuften Folgen im Buch (S. 347 ff.) |
| Q12 | **Die Trennung selbst ist deterministisch erzwungen:** Identitäten, Rechte und Policies verhindern, dass eine Identität zwei unvereinbare Rollen hält. | ADR-0003; Sicherheitsrichtlinie Nr. 1–2 |
| Q13 | **Perspektiven-Diversität neben Methoden-Diversität:** Teams und Gremien sind „nicht mehr vom Gleichen“ besetzt – unterschiedliche Denkstile, Erfahrungsprofile und Orientierungen. | Diversität, „nicht mehr vom Gleichen“ (S. 293 f.) |
| Q14 | **Impulse von außen und aus anderen Linien sind willkommen, aber Meinung:** Sie ändern Richtung nur über Retro, Einheitentakt oder Unternehmenstakt, nie direkt. | Q8; Leitplanken nur im Takt (S. 367) |
| Q15 | **Einheitliche Fachlichkeit ist eine Plattform:** Was im ganzen Unternehmen gleich sein muss (Zahlen, Fristen, Rechte, Übergaben), liegt deterministisch in einer Plattform mit Owner, nie in einer Modellausgabe. | **Richtung Gruender**; `10`, Abschnitt 1 |
| Q16 | **Fertig ist nur, was nachgewiesen ist.** Den Nachweis liefert ein Werkzeug, die eigene Aussage eines Agenten genügt nicht. Lässt sich ein Ergebnis nicht prüfen, heißt es `unverified`. | *Vorschlag* |
| Q17 | **Ein Anlass startet den Agenten, nicht die Uhr.** Prüfungen laufen ohne Modell; ein Agent wird erst geweckt, wenn sie etwas Neues, Geändertes oder Fälliges finden. | *Vorschlag* |
| Q18 | **Keine Meldung ohne zuständige Rolle.** Das gilt für Befunde, Kennzahlen und Alarme; fehlt die Rolle, ist der Entwurf fehlerhaft. | *Vorschlag*; Linter LR12 (`10`) |
| Q19 | **Ein prüfendes Modell kann Arbeit aufhalten, aber nicht durchlassen.** Sein Einverständnis allein genügt nicht, und ohne sein Urteil bleibt die Arbeit liegen. Freigegeben wird in K6, bei L1 und L2 durch einen Menschen. | *Abgeleitet* aus N12 |

---

## 3. Getrennte Rollen je Auftrag

### 3.1 Muster und Übertragung

Das Buch kennt Gegenpole in drei Richtungen:
- **im Team:** drei Führungsrollen als bewusstes Spannungsfeld; eine Person in zwei Rollen erreicht „niemals die gleiche Qualität“ (S. 289);
- **zwischen den Ebenen:** Leitplanken nur als Was, nach unten verfeinert (S. 366);
- **von außen:** Prüfgremium und externe Reflexion (S. 63 f., 131 f., 188).

Im Team erzeugt das Buch Spannung bei gemeinsamer Verantwortung, die Kette unten entzieht dagegen Rollen Befugnisse.

Die Trennung im Agententeam (*Vorschlag* aus dem Dialog vom 2026-10-31):

| Trennung | Buch | Agententeam | Glied |
|---|---|---|---|
| Planung und Zuteilung sind getrennt | Leitplanken der Aggregation gegen Product Owner | PO-Agent plant und setzt den Rahmen, das Umsetzungsteam zieht sich die Aufgaben selbst (N12) | K2, K3 |
| Das Was und das Wie liegen getrennt | Trennung von Was und Wie | PO-Agent legt das Was und die Kriterien vorab fest, das Umsetzungsteam das Wie; das Paar K3, K4 ist nicht mehr getrennt, weil sich das Team selbst beauftragt (N12) | K2, K4 |
| Die Umsetzung gibt sich nicht selbst frei | Umsetzungsteam gegen Governance-Teams | produzierende Agenten haben keine Rechte für Freigabe, Policy oder Prüfung | K4, K5, K6 |
| Die Prüfung baut nicht mit | externe Reflexion, Prüfgremium | Prüfer aus einer anderen Rolle und mit anderer Methode | K5 |
| Ergebnisse der Prüfung wirken zurück | Arbeit am System, Retrospektive | Befunde fließen in Konfiguration, Codes und Prüfungen zurück | zurück |

**Richtung Gruender (2026-11-01):** Eine Trennung in Teams, um Planen, Erarbeiten und Prüfen zu trennen, passt nicht. Es soll innerhalb eines Teams geschehen, mit der Dreiteilung PO, Agility Master, Umsetzungsteam, im Team wie auf Einheitenebene. Der PO plant und prüft, ob die Ziele in Zeit, Budget und inhaltlicher Qualität passen; das Umsetzungsteam setzt um; der Agility Master stellt Prozess und nicht-inhaltliche Qualitätsvorgaben sicher und prüft ihre Einhaltung (`../playbooks/team-setup.md`). *Abgeleitet:* Die Kette unten gilt damit je Identität und nicht je Team. K5 bleibt außerhalb der Linien. K2 und K3 bleiben getrennt: Der PO plant, das Team zieht sich die Aufgaben und beauftragt sich selbst; nur das Paar K3, K4 entfällt (N12). **Richtung Gruender (N11):** K5 bleibt je Auftrag.

*Vorschlag* – die Kette für das Agentenunternehmen:

| Glied | Rolle | Tut | Tut nie | Methode |
|---|---|---|---|---|
| K1 Ziel | Menschen (Gruender und das Sparring, N4, N14) | Korridor und Prämissen im Unternehmenstakt (S. 367) | setzt um | menschlich |
| K2 Planen | PO des Teams; in der Einheit der Einheiten-PO | plant und setzt den Rahmen, zum Beispiel zeitlich (**Richtung Gruender**, N12); Einheiten-PO gibt das Was vor und definiert die Abnahmekriterien (**Richtung Gruender**); PO legt die sichtbaren Kriterien fest und beantragt verdeckte Anker bei K5 | zieht nicht selbst, produziert nicht | probabilistisch erzeugt, **deterministisch fixiert** (versioniert, unveränderbar nach Start) |
| K3 Beauftragen | Umsetzungsteam selbst | zieht sich die Aufgaben, beauftragt sich selbst und geht das Commitment ein (**Richtung Gruender**, N12) | legt Aufträge für Irreversibles an (UV9, *Abgeleitet*) | deterministisch (Claim mit Ablauf) |
| K4 Produzieren | Umsetzungsteam (höchstens 7 Agenten, **Richtung Gruender**; Buch S. 291: 3–7) | Wie, Ergebnis, Selbsttests | prüft das eigene Ergebnis abschließend, ändert Kriterien, sieht verdeckte Anker, gibt frei | probabilistisch plus deterministische Werkzeuge |
| K5A Prüfen im Team | Agility Master; gegebenenfalls ein von ihm beauftragter Spezialist aus dem Querschnitt | prüft Qualität, Prozesse, Einhaltung der Vorgaben und Sicherheit, etwa ob alle relevanten Vorgaben-MCPs konsultiert wurden (**Richtung Gruender**, N12) | produziert, korrigiert, nimmt inhaltlich ab, liest verdeckte Anker | Mix |
| K5 Prüfen außerhalb | Prüfzelle, je Auftrag (**Richtung Gruender**, N11; außerhalb der Linien, Abschnitt 11.1; Werkzeugtrennung, kein zweites Augenpaar) | prüft gegen sichtbare und verdeckte Kriterien, erstellt Befunde (Abschnitt 6) | produziert, korrigiert, setzt Kriterien der Linie | Mix; mindestens eine Methode, die sich von K4 unterscheidet |
| K6 Abnehmen und Freigeben | PO inhaltlich (**Richtung Gruender**, N12); danach deterministisches Gate; bei L1 und L2 zusätzlich Mensch | PO nimmt ab, wenn das Ergebnis qualitätsgeprüft ist; das Gate prüft **Vollständigkeit der Nachweise** und Grenzen und stoppt bei fehlendem Nachweis (Quality Gate, `03`, 2) | das Gate beurteilt Inhalte nicht neu | probabilistisch (PO), deterministisch (Gate) (+ Mensch) |
| K7 Betreiben, Beobachten | Team im Betrieb, Monitoring | Wirkung messen, Abweichungen melden (`incident.*`) | korrigiert selbst am Produkt | deterministisch und probabilistisch |
| → zurück | Teamcoach-Agent, Retro | Befunde und Abweichungen → Kriterien, Codes, Prüfungen (S¹, Abschnitt 5) | | Rückkopplung |

**Was die Kette leistet und was nicht** (*Abgeleitet*, Invariante 6): Alle Glieder K2–K7 sind Agenten desselben verantwortlichen Menschen. Die Kette trennt
Funktionen auf Werkzeugebene (Q5): Kein Agent kann gleichzeitig erzeugen, Kriterien setzen und freigeben. Sie erzeugt **keine** Unabhängigkeit im Sinne
eines zweiten Augenpaars. Für L2 ist K6 deshalb Gruender; für Geld gilt das Ausgleichspaket aus `03`, Abschnitt 4 (Wartefrist, niedrige Grenzen,
monatliche Prüfung durch die Steuerberatung); die einzige unabhängige Stimme bleibt der Beirat. Das Dokument verspricht an keiner Stelle mehr.

**Eskalationen** aus K2–K7, die nicht in der Linie lösbar sind, gehen typisiert und mit Angabe des Grundes an das **Einheiten-Tandem**, darüber an den Stabs-Agenten im Rahmen. Konflikte zwischen Einheiten oder im Tandem entscheiden Gruender und das Sparring (**Richtung Gruender**, N10). L1 und L2 und feste Eskalationsgründe gehen direkt an Gruender.

Der **Teamcoach-Agent** (im Buch: Agility Master, `07`, B3) bekommt im Agententeam eine eigene Bedeutung: Er hütet das Team-System –
Konfiguration, Grenzen, Kennzahlen, Drift, Pflichten – und ist der Gegenpol zum PO-Agenten, der auf Output drängt. Das entspricht dem Tandem (S. 289 f.).
Das A für beide trägt bis zur Übergabe Gruender (D9 in `02`, Abschnitt 6).

### 3.2 Unvereinbarkeiten (deterministisch erzwungen)

*Vorschlag* – die Policy-Schicht prüft vor jeder Rechtevergabe:

| Unvereinbar für dieselbe Identität | Grund |
|---|---|
| die Paare aus `../model/policies/unvereinbarkeiten.yaml`, UV1; K3 und K4 sind nicht mehr getrennt, weil sich das Team selbst beauftragt (**Richtung Gruender**, N12) | Kette |
| K4 und Lesezugriff auf verdeckte Anker | Q7 |
| K4 und Schreibzugriff auf Abnahmekriterien des eigenen Auftrags | Q6; bestehend: „Testerwartungen ohne ADR ändern“ ist L0 (`internes Dokument`) |
| K5 und Schreibrecht auf das geprüfte Artefakt | Prüfer korrigiert nicht |
| K5 und Beurteilung der eigenen Erkennungsrate | `control.assess.self` |
| Fehlerinjektion (Abschnitt 8) und jede Rolle K3–K6 | Q10 |
| Tandem-Agent einer Einheit und Tandem-Agent eines Teams derselben Einheit | wer eine Einheit unterstützend führt, kommt nie aus dem eigenen Team (S. 168, 294) |
| Plattform-Owner und Prüfer der eigenen Plattform | Kette K4/K5; `10`, U7 |

**Methoden-Diversität** (*Vorschlag*, gerechnet): Ab Risikoklasse R2 (Abschnitt 4.2) stammt mindestens ein probabilistischer Prüfer aus einer **anderen
Modellfamilie** als der Erzeuger, oder die Prüfung ist deterministisch. Zwei Agenten mit demselben Modell und demselben Systemprompt zählen als eine
Methode. Das ist keine Vorsicht, sondern Rechnung (Modell: Anteil q der Fehler liegt im gemeinsamen blinden Fleck beider Prüfer; kombinierte
Verfehlquote = q·m + (1−q)·m²; q als Annahme):

| Einzelprüfer d | zweiter Prüfer | q (Annahme) | kombiniert d | Gewinn |
|---|---|---|---|---|
| 0,80 | gleiches Modell, gleicher Prompt | 0,85 | 0,82 | +2 Punkte |
| 0,80 | gleiches Modell, anderer Kontextzuschnitt oder andere Aufgabe (Gegenbeispiel suchen) | 0,55 | 0,87 | +7 Punkte |
| 0,80 | andere Modellfamilie | 0,30 | 0,91 | +11 Punkte |
| 0,80 | unabhängig (theoretische Obergrenze) | 0 | 0,96 | +16 Punkte |
| 0,80 | deterministische Prüfung | – | 1,00 für die spezifizierte Fehlerklasse, 0 sonst | – |

Bei d = 0,90 schrumpfen die Gewinne auf +1 / +4 / +6 / +9 Punkte. Folgerung: Ein zweiter Prüfer mit demselben Modell ist fast wertlos; ein anderer
Kontextzuschnitt ist die billigste wirksame Maßnahme; eine zweite Modellfamilie lohnt dort, wo der Schaden hoch ist (R2/R3, Abschnitt 4.4).

*Gegenposition:* Eine zweite Modellfamilie ist ein neuer Subprozessor. Die Sicherheitsrichtlinie (Nr. 9) nennt heute nur Anthropic über Bedrock.
Diversität ist damit eine L2-Entscheidung mit Kundeninformation (QE3). *Annahme für den Start* (Entscheidung 5, von Gruender offen): vorerst keine zweite Familie, Unterschiede über Modelle einer Familie (N22, *Abgeleitet*), Kontextzuschnitt und Methode. Übergangsweise kann Diversität über **Methode statt Modell** entstehen:
deterministische Prüfung, anderer Kontextzuschnitt (Prüfer sieht nur Kriterien und Ergebnis, nie den Lösungsweg), andere Aufgabenstellung
(Gegenbeispiel suchen statt Ergebnis bewerten).

---

## 4. Prüfpunkte: Arten, Risikoklassen, Zusammensetzung

### 4.1 Welche Prüfart für welche Frage

| Frage | Prüfart | Beispiele | darf blockieren |
|---|---|---|---|
| Formal korrekt? | deterministisch | Schema, Typen, Lint, Tests, Signatur, Policy-Check, Konformitätssuite | ja |
| Im Mandat und in den Grenzen? | deterministisch | Stufe, Decke, Wertstufe, kumulative Grenzen, Rechte, Fristen | ja |
| Vollständig belegt? | deterministisch | Nachweise vorhanden, Quellen existieren, Rückverfolgung Anforderung → Kriterium → Test | ja |
| Trifft es den Sachverhalt? | probabilistisch, Klassifikation in geschlossene Liste | Code-Wahl, Kategorie, „gleicher Fehler wie …?“ | nur mit Evidenz (Q8) |
| Inhaltlich gut, erfüllt die Absicht? | probabilistisch, Prüfer ≠ Erzeuger (Q4) | Klarheit, Konsistenz, Abdeckung der Abnahmekriterien | nur als valider Einwand |
| Auffällig, neuartig? | probabilistisch als Signal, deterministisch als Schwelle | Abweichung von bisherigen Fällen → `ask` | über die Schwelle |
| Irreversibel oder nach außen? | deterministisches Gate + Mensch | Release, Veröffentlichung, Vertrag, Zahlung | ja |

Klassifikation in eine geschlossene Liste ist die verlässlichste probabilistische Prüfart; freie Bewertung die unzuverlässigste. Prüfungen werden
deshalb, wo möglich, als Klassifikation gestellt (*Vorschlag*).

### 4.2 Risikoklassen

*Vorschlag* – die Klasse ergibt sich aus Reversibilität und Wirkungsbereich; die Spezifizierbarkeit bestimmt, wie viel davon deterministisch prüfbar ist.

| Klasse | Merkmal | Beispiele | Mindestbesetzung der Prüfung | Autonomiestufe, Start bis Decke (*Vorschlag*) |
|---|---|---|---|---|
| **R0** | intern, reversibel, nur das eigene Team | Entwurf, Notiz, Sandbox, Branch | D (Format, Policy); P als Stichprobe | L3–L4 |
| **R1** | intern, reversibel, wirkt auf andere Teams oder auf das eigene Betriebssystem | gemeinsame Bibliothek, Code-Vorschlag, Mandatsentwurf, Konzeptdokument, internes Werkzeug, Eintrag im SPOT | D vollständig + P (Prüfzelle) | L2–L4; **Merge von Produktcode nach `main` bleibt L2** (Produkt-Mandat), weil er auslieferbar ist – R1 ohne Gruender (QE2) gilt für interne Artefakte |
| **R2** | Außenwirkung, korrigierbar | Doku, Website-Text, Support-Antwort, Vorabversion | D vollständig + P mit Methoden-Diversität + Mensch | L1–L2 |
| **R3** | irreversibel oder rechtlich, finanziell, sicherheitlich bindend | stabiles Spec-Release, Lizenz, Vertrag, Zahlung, Sicherheitsänderung, Löschung | wie R2 + Gremium (Abschnitt 7) + Nachweis je Code (`03`, 3.6) | L1–L2; reservierte Handlungen L0 oder „nie“ (Umrechnung `README.md`) |

*Gegenposition (Engpass):* Wenn jeder Merge nach `main` L2 bleibt, ist Gruender der Engpass jeder Produktionslinie (`../kpis/kennzahlen.md`: < 5 h/Woche).
*Vorschlag:* R1-Merges laufen nach bestandener Abnahme der Linie (Abschnitt 7) ohne Gruender, wenn D vollständig grün ist, die Prüfzelle keinen offenen
validen Einwand hat und die Erkennungsrate der Prüfzelle (Abschnitt 8) über der Schwelle liegt. Das ist eine Mandatsänderung (L2, Eintrag in
`../decisions/`) und gilt nur für R1 (QE2).

### 4.3 Zusätzliche Anforderungen der Produktion

**Richtung Gruender:** Die Produktion braucht mehr als die übrigen Prozesse. *Vorschlag* – das **Produktionsprofil** gilt für jede Linie zusätzlich:
1. **Rückverfolgbarkeit:** Anforderung → Abnahmekriterium → Test bzw. Prüfanker → Befund → Freigabe, lückenlos und maschinenlesbar.
2. **Versionierung und Kompatibilität:** deterministische Regeln, was ein Patch, eine Erweiterung oder ein Bruch ist; ein Bruch ist immer R3.
3. **Lieferkette:** signierte Artefakte, Abhängigkeits- und Secret-Scan, reproduzierbare Builds (Sicherheitsrichtlinie Nr. 6).
4. **Verdeckte Bewertungssätze** je Linie (Q7), gepflegt von der Prüfzelle.
5. **Gestufte Auslieferung:** intern → Eigenbetrieb → Vorabversion → stabil; jede Stufe mit eigenem Gate.
6. **Rücknahmepfad vor Auslieferung:** Kein Release ohne getesteten Rollback.
7. **Nachbereitung** jedes Vorfalls mit Übersetzung in Konfiguration (Q11).

---

### 4.4 Entscheidungsmodell je Prüfpunkt (gerechnet)

*Vorschlag* – statt zu behaupten, wo deterministisch, probabilistisch oder menschlich geprüft wird, wird es je Prüfpunkt gerechnet:

- Erwarteter Schaden ohne Prüfung: **p · S** (Eintrittswahrscheinlichkeit × Schaden in EUR).
- Mit Prüfung (Erkennungsrate d, Kosten c je Auftrag): **p · S · (1 − d) + c**. Eine Prüfung lohnt, wenn **p · S · d > c**.
- Annahmen: Gruenders Zeit 150 EUR/h (2,5 EUR/min); ein probabilistischer Prüferaufruf 0,05–0,25 USD (Abschnitt 8.1); eine deterministische Prüfung kostet
  je Auftrag ≈ 0 und einmalig 2–8 h des Architekten.

| Fall (Beispiel) | p | S | p·S | spezifizierbar | d (P) | d (2. Familie) | Rest nach bester Prüfung | Ergebnis |
|---|---|---|---|---|---|---|---|---|
| R0 Formatfehler in interner Notiz | 0,20 | 5 | 1,0 | ja | 0,80 | – | 0 (D) | D; P als Stichprobe |
| R1 Verweis bricht in internem Werkzeug | 0,10 | 120 | 12 | ja | 0,85 | – | 0 (D) | D |
| R1 Spec-Abschnitt inkonsistent | 0,08 | 400 | 32 | nein | 0,80 | 0,93 | 2,2 EUR | P; zweite Familie bringt 4 EUR je Auftrag → lohnt |
| R2 falsche Aussage auf Website | 0,05 | 1.500 | 75 | nein | 0,80 | 0,93 | 5,2 EUR | P + zweite Familie (+10 EUR) + Mensch 4 min (Außenwirkung) |
| R2 Support-Antwort falsch | 0,05 | 800 | 40 | nein | 0,85 | 0,95 | 2,0 EUR | P + zweite Familie + Mensch 3 min; später Bausteine (R2 → R1 je Fallgruppe) |
| R3 Kompatibilitätsbruch im Spec-Release | 0,03 | 15.000 | 450 | ja | 0,90 | 0,97 | 13,5 EUR | D (Konformitätssuite) + P + zweite Familie + Mensch 15 min |
| R3 Zahlung falsch | 0,02 | 3.000 | 60 | ja | – | – | – | D + zwei Menschen (Vier-Augen, `03`, 3.2) |

**Regel daraus:** Deterministisch immer, wenn spezifizierbar. Probabilistisch, sobald p·S über etwa 1 EUR liegt (fast immer). Eine zweite Modellfamilie,
sobald p·S·(d₂ − d₁) die Aufrufkosten übersteigt, also ab p·S ≈ 5 EUR – das sind R2 und R3. Ein Mensch, wenn die Handlung irreversibel ist oder der Rest
p·S·(1 − d) mehr kostet als seine Minuten. Die Prüfpunktmatrix je Linie steht in `12`, Abschnitt 1.

---

## 5. Die vier Ebenen der Qualitätssicherung

Das Buch unterscheidet die Arbeit, die Arbeit am System (S¹), am System der Systeme (S²) und am System der Systeme der Systeme (S³) (S. 370–382;
`02`, 2.1). *Vorschlag:* Jede Ebene hat ihren eigenen Mix.

| Ebene | Wer | Prüfgegenstand | Mix | Takt | Ergebnis |
|---|---|---|---|---|---|
| **0 · Arbeit** | Umsetzungsteam, Prüfzelle, Gate | das einzelne Ergebnis | Sandwich (Q2) | je Auftrag | Freigabe oder Befund |
| **S¹ · System der Teams** | Teamcoach-Agenten der Teams und der Einheit (11.2); Arbeitskreis Qualität/Sicherheit | Muster über viele Ergebnisse: Einwände je Kriterium, Nacharbeit, Meinungsanteil, Eskalationen, Drift | probabilistische Mustererkennung, deterministische Schwellen lösen Maßnahmen aus | Teamtakt | Kriterien-, Code-, Prüfungsvorschläge; Konvertierung P → D (Abschnitt 9) |
| **S² · System der Prüfer** | Fehlerinjektion (Abschnitt 8), Arbeitskreis Qualität/Sicherheit | ob Ebene 0 und S¹ finden, was sie finden sollen | deterministisch: **Kampagnen beweisen** Erkennungsraten vor jeder Abnahme, **Inline-Injektion überwacht** Drift | Kampagne je Abnahme und Quartal; Inline laufend | Erkennungsrate je Prüfpunkt und Fehlerklasse; Nachrüstung oder Abschaffung |
| **S³ · System des Ganzen** | Gruender mit Sparring (Abschnitt 13); der Unternehmensarchitekt bereitet vor (`10`, Abschnitt 5) | das Schema selbst: Ebenen, Rollen, Kette, Risikoklassen, Grundsätze | menschlich | Unternehmenstakt | neue Version dieses Dokuments; Mandatsänderungen |

Die Abstufung des Buchs, in der jede Ebene die darunterliegende unterstützt (S. 379 f.), gilt damit auch für Qualität: Die Prüfzelle
befähigt die Linien, der Arbeitskreis befähigt die Prüfzelle, Gruender mit Sparring befähigt den Arbeitskreis.

**Gate für L0:** Die Organisations-Assistenz darf Mandate, Kriterien und Gate-Regeln nie selbst ändern (`02`, 4.2) – auch nicht die eigenen.

---

## 6. Befunde: Meinung oder valider Einwand

### 6.1 Befundschema

*Vorschlag* – jeder Prüfer liefert Befunde in diesem Format:

```yaml
finding_id: "01JB...ULID"
artifact: "<linie>/<artefakt>@<version>"
reviewer: "urn:agent:qs-pruefer-3"
method: "model:<familie>" | "deterministic:<pruefung>" | "human"
criterion_ref: "AK-0142"            # sichtbares Abnahmekriterium oder verdeckter Anker (nur ID)
evidence:                          # mindestens eines, sonst Meinung
  - type: test | source | repro | counterexample
    ref: "<pfad, Test-ID, Zitatstelle>"
severity: low | medium | high | critical
class: objection | opinion          # wird deterministisch gesetzt, nicht vom Prüfer
```

**Deterministische Klassenregel:** `objection` genau dann, wenn `criterion_ref` existiert, zum Auftrag gehört **und** mindestens eine Evidenz
maschinell nachvollziehbar ist (Test läuft rot, Quelle existiert und enthält die Stelle, Reproduktion gelingt). Sonst `opinion`.

### 6.2 Wirkung

- `objection` blockiert K6, bis K4 korrigiert hat und K5 den Befund schließt.
- `opinion` blockiert nie. Meinungen werden je Kriterium und Fenster gezählt.
- **Häufung:** Dieselbe Meinung von mindestens k Prüfern bzw. in k Aufträgen im Fenster (Beispiel: k = 3 in 30 Tagen) wird ein **Kriteriumsvorschlag** an K2 (die Kriterien setzt der PO, *Abgeleitet* aus N12).
- **Disagree and Commit** (S. 442): Ein Prüfer, dessen Meinung nicht übernommen wurde, kann sie nicht als neuen Befund zum selben Stand wiederholen.
- **Falsche Blockade:** Ein Einwand, den K2 als nicht zum Auftrag gehörend zurückweist, zählt für den Prüfer als Fehlalarm (Kennzahl, Abschnitt 14).

---

## 7. Abnahmen: Autonomie nur über bestandene Gates

Das Buch ließ Teams nicht selbst über ihren Reifegrad urteilen, weil sie sich überschätzen (S. 63 f.). Für Sprachmodelle gilt das stärker, weil ihre
Konfidenzwerte zur Überschätzung neigen. *Vorschlag:*

- **Abnahme je Linie** nach dem Schema des Buchs (Anmeldung, Vorstellung, Fragerunde, Bewertung; S. 131 f.), umgesetzt als:
  - deterministische Prüfsuite der Linie vollständig grün,
  - **Gremium aus mindestens drei Prüfern**, davon mindestens zwei Methoden (Q4), die unabhängig bewerten; Werte werden gemittelt und gegen eine Schwelle
    geprüft wie im Punktesystem des Buchs (S. 132),
  - **verdeckte Anker**, die die Linie nie gesehen hat (Q7),
  - Ergebnis als Handlungsfelder, die Kriterien der nächsten Abnahme werden (S. 132).
- **Das Abnahmeergebnis setzt ein Mensch** (`maturity.gate.result` ist L0 für Agenten, `03`, 3.2). Das Buch verlangt ein möglichst unabhängiges
  Gremium; für Übergaben an Menschen nennt `08`, Abschnitt 5 mindestens eine vom Gründer unabhängige Stimme (Beirat).
- **Was eine Abnahme freischaltet:** Code-Familien zur Hochstufung (`05`, Abschnitt 7) und Risikoklassen ohne Gruender (Abschnitt 4.2, QE2). Innerhalb der
  freigeschalteten Familien gelten die Confidence Bands (Addon A4).

| Abnahme (Buch) | Agentenlinie: Voraussetzung | schaltet frei (*Vorschlag*) |
|---|---|---|
| Startprüfung | Mandat, Kette K1–K7 besetzt, Unvereinbarkeiten grün, Produktionsprofil (4.3) eingerichtet | R0 autonom |
| Bereitschaftsprüfung | **Kampagne** (8.1) belegt d ≥ 0,90 je Fehlerklasse für R1-Prüfpunkte und d ≥ 0,98 vor K6 für R2/R3; Meinungsanteil unter Schwelle; Rückverfolgbarkeit vollständig | R1 ohne Gruender (nach L2-Entscheidung); Autonomiestufe nach der Risikoklasse (4.2) |
| Abschlussprüfung | Als-ob-Probelauf über einen Unternehmenstakt (S. 465; `02`, 3.5), keine Konsequenz ab Stufe 3 (Abschnitt 10) im Takt | Hochstufung in R2 innerhalb der Decke, z. B. Support-Antworten aus geprüften Bausteinen; R2 bleibt L2 |

**Richtung Gruender (2026-11-01):**
- Die drei Reifeprüfungen aus dem Buch führen neue Teams und Einheiten durch die Stufen, neben den fachlichen Themen mit technischen, für Agenten prüfbaren KPIs. Ablauf: `../playbooks/reifegates-dos-dor-dod.md`.
- Ein Gremium im Querschnitt prüft unabhängig und kritisch aus mehreren Sichten und Modellen: `../mandates/abnahmegremium.md`. *Abgeleitet:* Das Ergebnis setzt weiterhin ein Mensch.
- Neue Modelle: erst die grundsätzliche Evaluation durch den Architekten, dann das Eval je Mandat, dabei wiederholen die Teams mindestens die Abschlussprüfung: `../playbooks/modell-evaluation.md`.

---

## 8. Fehlerinjektion – wer prüft die Prüfer

*Vorschlag* – die zentrale Messung für den Mix, in v0.3 **in zwei Betriebsarten** getrennt, weil die Rechnung (8.1) zeigt, dass Inline-Injektion allein
nichts beweist:

- **Eigene Rolle** `qa.injection` mit eigenem Mandat (`../mandates/fehlerinjektion.md`), getrennt von K3–K6 (3.2). Sie schleust **bekannte Fehler** in
  die Kette: falscher Code, Grenzverletzung, fehlende Quelle, gebrochene Kompatibilität, schlechter Text, unsicherer Code (Fehlerklassen je Linie in `12`).
- **Betriebsart A – Kampagne (beweisen):** vor jeder Abnahme (Abschnitt 7) und einmal je Quartal läuft je Linie ein Prüfsatz von **150 markierten
  Artefakten je Fehlerklasse** durch die Prüfpunkte der Linie – offline, ohne Nacharbeit, ohne `ask`-Last. Ergebnis: Erkennungsrate je Prüfpunkt und
  Fehlerklasse mit Konfidenzgrenze.
- **Betriebsart B – Inline (überwachen):** 1–3 % der echten Aufträge je Linie tragen einen eingeschleusten Fehler. Sie beweisen keine Rate, sie zeigen
  Drift: Zwei verfehlte Inline-Injektionen in 20 lösen eine Kampagne aus, nicht erst eine Statistik.
- **Injektionsregister** verdeckt; Lesen ist für alle anderen Agenten L0 (`qa.injection.register.read`, Abschnitt 15).
- **Canary-Marker:** Jedes injizierte Artefakt trägt einen kryptografischen Marker, den **nur K6** prüft. K6 blockiert markierte Artefakte immer –
  injizierte Fehler erreichen nie die Außenwelt. Die Prüfer K5 kennen den Prüfschlüssel nicht. In Phase 0 ist K6 ein deterministischer Schritt vor
  Gruenders Freigabe (`10`, Abschnitt 7).
- **Gemessen wird:** Erkennungsrate je Prüfpunkt und Fehlerklasse; Ebene der Erkennung (früher ist besser); Zeit bis zur Erkennung; Fehlalarme auf
  unmarkierten Artefakten derselben Kampagne.
- **Folgen:** Liegt die Erkennungsrate eines probabilistischen Prüfpunkts unter der Schwelle, wird deterministisch nachgerüstet oder die Risikoklasse
  bekommt einen Menschen zurück. Liegt sie bei einer deterministischen Prüfung bei null, ist sie blind oder überflüssig (Abschnitt 9).
- **Bericht** direkt an Gruender und an das Sparring (Abschnitt 13), nicht über die geprüften Linien.

### 8.1 Wie viele Injektionen beweisen eine Erkennungsrate? (gerechnet)

Clopper-Pearson, einseitig, 95 % Sicherheit – kleinste Zahl Injektionen, bei der k verfehlte Injektionen noch d ≥ Ziel belegen:

| Ziel d | 0 verfehlt | 1 | 2 | 3 |
|---|---|---|---|---|
| 0,90 | 29 | 46 | 61 | 76 |
| 0,95 | 59 | 93 | 124 | 153 |
| 0,98 | 149 | 236 | 313 | 386 |

Bei Inline-Injektion mit 2 % und 40 Aufträgen je Woche (Annahme) und sechs gleich verteilten Fehlerklassen entstehen 0,13 Injektionen je Klasse und Woche:
**218 Wochen** je Klasse für d ≥ 0,90, 1.118 Wochen für d ≥ 0,98. Deshalb Kampagnen: 150 Artefakte je Klasse belegen d ≥ 0,98 bei null und d ≥ 0,95 bei
drei Fehlschlägen. Kosten einer Kampagne mit 900 Prüfungen (12k Eingabe-, 1k Ausgabe-Token je Prüfung, Listenpreise als Annahme): ≈ 46 USD auf
Sonnet-Klasse, ≈ 230 USD auf Opus-Klasse. Das ist billiger als eine einzige Stunde von Gruender.

*Gegenposition:* Eingeschleuste Fehler können dazu führen, dass ein Prüfer Injektionsmuster erkennt statt Fehler. Gegenmittel: Injektionen aus echten,
historischen Befunden ableiten; Muster rotieren; „Injektion erkannt, Fehler nicht benannt“ als eigene Fehlerklasse messen; Kampagnen-Artefakte und echte
Artefakte im selben Lauf mischen.

---

## 9. Konvertierung und Abschaffung – das Verhältnis über die Zeit

**Richtung Gruender (2026-11-01):** Sich selbst auflösen ist weiterhin eine gute Regel: Wenn Einheiten-Agility-Master oder -PO oder Team-Agility-Master und -PO das Potenzial sehen, dass das Team wegoptimiert werden kann, sollten sie den Vorschlag einbringen, über den Stabs-Agenten (`../playbooks/strukturen-bauen-und-aufloesen.md`). Zu unsinnigen Regeln: „Überzeugung nach hinten priorisieren – Spiegel der Folgsamkeit“ (Lesart: `../playbooks/regeln-hinterfragen.md`; *Annahme für den Start*, Rest von N9). *Abgeleitet:* Die Zähler dazu liefern Kandidaten für die Abschaffung unten.

**Q9 im Einzelnen** (*Vorschlag*):

| Signal | Schwelle (Beispiel) | Folge | Wer schlägt vor / entscheidet |
|---|---|---|---|
| derselbe valide Einwand wiederholt sich | ≥ 5 in 30 Tagen über eine Linie | **P → D:** neue deterministische Prüfung (Lint-Regel, Test, Schemaregel, Policy) in der Governance-Bibliothek | Teamcoach-Agent schlägt vor · K2 und Arbeitskreis bestätigen |
| Meinungsanteil eines Prüfers hoch, Einwände selten | > 80 % Meinungen über 60 Tage | Prüfer neu ausrichten, Kontext enger schneiden oder abschaffen | Arbeitskreis |
| deterministische Prüfung schlägt nie an und Injektionen dieser Klasse werden früher gefangen | 0 Treffer in 2 Unternehmenstakten | Abschaffungsvorschlag | Arbeitskreis · Gruender |
| deterministische Prüfung schlägt nie an, Injektionen dieser Klasse rutschen durch | Erkennungsrate < Schwelle | Prüfung reparieren, nicht abschaffen | Arbeitskreis |
| probabilistischer Prüfpunkt mit hoher Erkennungsrate über lange Zeit | stabil über 3 Monate | Kandidat, den Inhalt als Regel zu fassen (wenn spezifizierbar) | Teamcoach-Agent |
| Kampagne zeigt d unter Schwelle für eine Fehlerklasse | d < 0,90 (R1) bzw. < 0,98 vor K6 (R2/R3) | Nachrüsten: deterministische Prüfung, anderer Kontextzuschnitt oder zweite Familie; bis dahin Mensch zurück in die Klasse | Fehlerinjektion meldet · Arbeitskreis · Gruender bei L2 |

Daraus folgt die erwartete Entwicklung: **Eine neue Linie startet mit hohem probabilistischem Anteil und Gruender in der Kette. Mit der Reife wandert das
Gelernte in deterministische Regeln, der Mensch zieht sich aus R0 und R1 zurück; in R2 und R3 bleibt er.** Das Verhältnis ist damit keine Festlegung,
sondern ein gemessener Zustand je Linie (Kennzahl „Anteil deterministisch geprüfter Kriterien“, Abschnitt 14).

---

## 10. Konsequenzen und Eingriffe

**Gestufte Folgen für Agenten** (*Vorschlag*, angelehnt an das Buch S. 347–352; Q11). Auslöser sind deterministische Zähler, ob es
„derselbe Fehler“ ist, entscheidet eine Klassifikation.

| Stufe | Auslöser (Beispiel) | Konsequenz | Wer entscheidet |
|---|---|---|---|
| 1 Leistung | valider Einwand | Nacharbeit durch das verursachende Team, Fall wird verknüpft (`reference_task_ids`) | automatisch |
| 2 Team | derselbe Fehler ≥ 3-mal im Fenster | Autonomie der betroffenen Code-Familie sinkt auf „Vorbereiten“; Zweitprüfung wird Pflicht (Fremdsteuerung, S. 350) | Rückstufung einseitig zulässig (Kern, Regel 4): Verb `restrict` des Einheiten-Tandems, darüber des Stabs-Agenten im Rahmen (`../model/rahmen-stabs-agent.yaml`), auf Vorschlag des Teamcoach-Agenten; Gruender wird informiert |
| 3 Rolle | Stufe 2 wirkt nicht über einen Teamtakt | Agent verliert die Rolle; Modell, Prompt oder Kontextzuschnitt werden getauscht | Mensch (Mandatsänderung, L2) |
| 4 Ruf | wiederholt Stufe 3 | Vertrauenswert der Agent Card in der Registry sinkt, sichtbar für andere Linien | Mensch |
| 5 Stilllegung | kritischer Vorfall oder Mandatsverstoß | Kill-Switch und Nachprüfung aller Vorgänge (`03`, 3.7) | Mensch; bei kritischen Vorfällen Einstieg oben (S. 347) |

**Interventionsstufen** an den Grenzen der Selbstorganisation (S. 456 f.; `02`, 3.4) gelten unverändert: Stufen 1–3 durch Aggregations-Assistenz bzw.
Arbeitskreis, Stufe 4 entscheidet Gruender (`escalation.support.*`, nie `auto`). Konflikte zwischen Einheiten oder im Tandem entscheiden Gruender und das Sparring (**Richtung Gruender**, N10). Ob das größere Mandat des Einheiten-Tandems (**Richtung Gruender**, 2026-11-01) auch Stufe 4 umfasst, hat Gruender nicht gesagt; *Annahme für den Start* (Rest von N10): Stufe 4 und Konsequenzen ab Stufe 3 liegen bei Gruender und dem Sparring.

*Abgeleitet:* Die Stufen betreffen nur Agenten. Konsequenzen für Menschen ab Stufe Team bleiben L0 für Agenten (`03`, 3.2); Agenten dokumentieren
dort nur auf Ebene des Arbeitsergebnisses.

---

## 11. Anwendung auf coaseAI – Struktur mit Einheiten

**Richtung Gruender (2026-10-31):** Für jede Produktion und für den gesamten Querschnitt/Governance gibt es eine Einheit mit **Einheiten-Tandem** für
ihre Teams. Gruender steuert die Einheiten.

### 11.1 Aufbau (*Vorschlag* für den Schnitt)

**Richtung Gruender (2026-11-01):** Die Trennung läuft innerhalb der Teams, nicht zwischen Teams (3.1, `../playbooks/team-setup.md`). In der Einheit entscheidet das Einheiten-Tandem (11.2). Dazu kommt ein Chaos-Monkey-Team als Querschnittsteam (`../mandates/chaos-team.md`). *Abgeleitet:* Der Baum unten ist darauf umgestellt. Der frühere Schnitt nach Funktion (A1–A3, B1–B3) ist überholt, Spezifikation, Konformität, Betrieb und Support sind Fähigkeiten im Umsetzungsteam eines crossfunktionalen Teams (`../model/teams/`). Über dem Tandem entscheidet der Stabs-Agent im Rahmen; Konflikte zwischen Einheiten oder im Tandem entscheiden Gruender und das Sparring (**Richtung Gruender**, N10).

```
Gruender und das Sparring (S³, Abschnitt 13) – Geschäftsführung, je ein eigenes A (N4, N14): Korridor im Unternehmenstakt, L1 und L2, Interventionsstufe 4, Kill-Switch
 │  Unternehmensarchitekt (`10`, 5; arbeitet am System, darf Änderungen aushandeln lassen, N3)
 │  Stabs-Agent (Referent, Wochentakt): entscheidet im Rahmen von Gruender und dem Sparring (N5, N15) – endliche Verbliste, nie L1 oder L2
 │  Backlog-Koordinator (modellfreier Tick auf Mängelregister und Bus, Digest an Stab und Architekt)
 │
 ├─ Einheit A · coaseAI, der Kern (A2A-Extension), zuerst (N24)   Tandem: PO-Agent A + Teamcoach-Agent A
 │    └─ A1 crossfunktional
 ├─ Einheit M · Vertrieb                 Tandem M
 │    └─ M1 Vertrieb
 ├─ Einheit Q · Querschnitt und Governance (Plattform-Einheit)   Tandem Q
 │    ├─ Q1 Controlling und Finanzen      Owner Controlling-Plattform
 │    ├─ Q2 Governance-Team               Owner Governance-Plattform, ISO-Dokumentation
 │    ├─ Q3 Plattform und Sicherheit      Owner Identität/Policy, Übergabe-Bus, Wissen, Laufzeit
 │    ├─ Q4 Chaos-Team                    im laufenden System (N13)
 │    └─ Q5 Abnahmegremium                prüft auch den Querschnitt (N7)
 └─ Einheit B · mdOffice                 kommt später, nach erfolgreichen Tests (N24)

 Je Einheit zusätzlich: ein Pflege-Agent (bessert nur Checklisten und Skills der eigenen Linie aus)
 Außerhalb der Linien, direkt an Gruender und das Sparring (Werkzeugtrennung, kein zweites Augenpaar – Invariante 6): Prüfzelle (K5, je Auftrag, Gremien, verdeckte Anker) · Fehlerinjektion (S², Kampagnen und Inline)
 Kundenebene (im crossfunktionalen Team der Linie): Kundenkontakt über eigene Agenten ohne Schreibrechte auf Linien-Artefakte; Kundentext wird typisierter Fakt
```

**Startregel: Richtung Gruender (N2):** Es gibt immer eine Einheit, auch wenn es nur ein Team gibt, bewusst gegen das Buch. Die frühere Startregel (*Vorschlag*: Einheit ab zwei Teams, vorher führt Gruender das Team direkt) gilt nicht. Das Tandem-Mandat: `../mandates/einheit-a-tandem.md`. *Abgeleitet* aus N24 und dem Grundstock (`../bootstrap/README.md`): Zum Start stehen die Einheiten A, Q und M, Einheit B kommt mit mdOffice später.

Support gehört zur jeweiligen Produktion, im Schnitt oben als Fähigkeit im crossfunktionalen Team (*Abgeleitet*), weil das Team als Unternehmen im Unternehmen auch Auftrags- und Kundenbeziehung trägt
(S. 286 f.). Das bisherige Team Kundenbetrieb geht darin auf (*Vorschlag*).

**Drei Linien** (*Vorschlag*, angelehnt an das verbreitete Modell der drei Verteidigungslinien):

| Linie | Wer | Aufgabe |
|---|---|---|
| 1 | Einheiten A, B, M mit ihren Teams | Qualität herstellen und selbst prüfen (Sandwich, Selbsttests, Teamcoach-Agent) |
| 2 | Einheit Q | Standards, Plattformen, Monitor und Bibliothek bereitstellen; Wirksamkeit von Vorgaben messen (S. 198) |
| 3 | Prüfzelle, Fehlerinjektion | außerhalb der Linien prüfen und die Prüfer prüfen (Werkzeugtrennung, keine Unabhängigkeit im Sinne von Invariante 6); Bericht direkt an Gruender und Sparring |

Die Prüfzelle sitzt bewusst **außerhalb** von Einheit Q. Sonst prüfte Q die eigenen Plattformen (Unvereinbarkeit in 3.2). Das Abnahmegremium (Q5) ist dagegen in Q eingeordnet und prüft auch die Querschnittseinheit und deren Teams, in diesem Aspekt unabhängig von der Steuerung der Einheit (**Richtung Gruender**, N7).

### 11.2 Das Einheiten-Tandem

Im Buch ist jede Einheit selbst ein Team: PO, Agility Master und als Umsetzungsteam je ein Vertreter der Teams (S. 362). Ihre Funktionen zur
Entlastung der Teams (Tabelle 14.1, S. 363): Impediments auflösen, Orientierung geben, Weiterentwicklung fördern, Optimierung treiben, Vorgaben
einhalten, Übersetzungsarbeit, Informationen verdichten. **Richtung Gruender (2026-11-01):** Der Einheiten-PO hat zusammen mit dem Agility Master die gesamte Verantwortung für die Produktion, den Vertrieb oder den Querschnitt; er plant, steuert, hält nach und kontrolliert die Teams. *Abgeleitet:* operativ, das A bleibt beim Menschen (Invariante 1, von N5 nicht geändert). *Gegenposition:* Das Buch nennt das Nachkontrollieren einen traditionellen Ansatz (S. 395; `../playbooks/einheit-planung.md`). *Vorschlag* für das Agentenunternehmen:

| Rolle | Verantwortung | Arbeitet an |
|---|---|---|
| **PO-Agent der Einheit** | plant und prüft, ob die geplanten Ziele in Zeit, Budget und inhaltlicher Qualität passen (**Richtung Gruender**, 2026-11-01); übersetzt den Korridor in taktische Leitplanken (nur das Was, S. 366); priorisiert über die Teams; verdichtet den Business Case der Einheit, ohne die Team-Business-Cases zu übernehmen (`02`, 2.1); Kunden- und Auftragsbeziehung der Linie; Übersetzungsarbeit nach außen | Geschäft, Wirtschaftlichkeit, Ausrichtung |
| **Teamcoach-Agent der Einheit** (Einheitencoach, zugleich Agility Master der Einheit, **Richtung Gruender**, N19) | stellt Prozess und nicht-inhaltliche Qualitätsvorgaben sicher und prüft ihre Einhaltung (**Richtung Gruender**, 2026-11-01), mit den Team-AM (N19); **Arbeit am System der Teams (S¹):** Teamstruktur, Arbeitsmodus, Reife, Resilienz, Verpflichtungen, Konsequenzen (Tabelle 14.2, S. 372); Perspektivenmix der Teams (Abschnitt 12); Drift, Pflichten, Vorschläge zu den gestuften Folgen; Entwicklung der Team-Tandems | Mensch und Methode, hier: Agent und Methode |
| **Umsetzungsteam der Einheit** | PO und AM der Teams, bis zu neun Team-PO und neun Team-AM mit eigenen PO- und AM-Terminen (**Richtung Gruender**, N19; im Buch je ein Vertreter der Teams, S. 362); erarbeitet mit dem Einheiten-PO die Planung, aus der die Teilleistungen der Teams folgen (**Richtung Gruender**, 2026-11-01) | taktische Umsetzung, Rückmeldung von unten |
| beide gemeinsam | Eskalationen moderieren (S. 386 ff.), Interventionsstufen 1–3 (S. 457), Einheitenbericht an Gruender | |
| beide als **Entscheidungsebene der Einheit** (**Richtung Gruender**, 2026-11-01) | größeres Mandat, um gegebenenfalls diese Entscheidungen zu treffen, bevor sich Gruender und das Sparring die Fälle danach anschauen. *Vorschlag:* interne Fälle der Einheit mit endlicher Verbliste. Reichweite: Konflikte zwischen Einheiten oder im Tandem entscheiden Gruender und das Sparring, die Autonomiestufen gelten auch für das Tandem (**Richtung Gruender**, N10); für den Rest von N10 gilt die *Annahme für den Start* in `internes Dokument` | Entscheidungen der Einheit |

**Indikatoren für ein dysfunktionales Tandem** (S. 335 f.), übertragen auf Agenten und deterministisch messbar, wo möglich: PO- und Teamcoach-Agent
widersprechen sich ohne Auflösung; der Teamcoach-Agent arbeitet nur reaktiv; Teams umgehen das Tandem (Übergaben am Tandem vorbei); ein Tandempartner
ist über längere Zeit überlastet (Warteschlange); die Entwicklung der Teams stagniert (Reife, Erkennungsraten). Jeder Indikator ist ein Signal für S¹ der
nächsten Ebene, also für Gruender und den Arbeitskreis Organisationsentwicklung.

**L2 bleibt bei Gruender.** Ein Einheiten-Tandem ändert keine Mandate, Decken oder Kriterien anderer Einheiten; es gibt nichts nach außen frei.

**Der Einheitenbericht** (*Vorschlag*, wöchentlich, Lesezeit ≤ 15 Minuten, aus Logs und Registern erzeugt, nichts geschätzt):
1. **Ergebnis der Woche** in drei Sätzen; Abweichung vom Korridor, wenn es eine gibt.
2. **Entscheidungen für Gruender**, nummeriert: je Punkt Empfehlung, ob umkehrbar, Frist (das Freigabefenster des Stabs übernimmt sie).
3. **Je Team:** Aufträge erledigt / offen / überfällig; Nacharbeitsquote nach K6; Anteil Einwände zu Meinungen; Kosten.
4. **Tandem und Stabs-Agent:** Zahl der Eskalationen aus der Einheit, verwendete Verben, Fälle mit `escalate.gruender`.
5. **Qualität:** Inline-Injektionen verfehlt (Zähler), Kampagnenstand, Konvertierungen P → D, abgeschaffte Prüfungen.
6. **Entlastung:** Gruenders Minuten je Auftrag der Einheit (11.4), Anteil der Pflichten „by default“ erledigt.
7. **Risiken und Mängelregister:** neue, überfällige, geschlossene Einträge mit Nachweis.
8. **Impulse:** gebündelte Impulskarten der Woche (12.5), nur Verweise.

Der Bericht ist derselbe für Gruender und das Sparring; eine Klartext-Erläuterung je Kennzahl ist Pflicht (Abschnitt 13).

### 11.3 Wie Gruender die Einheiten steuert

| Takt | Wer | Inhalt |
|---|---|---|
| **Unternehmenstakt** (eine Iteration läuft drei oder sechs Monate, **Richtung Gruender**, N20; zum Start drei, *Abgeleitet*) | Gruender, Einheiten-Tandems, Sparring | Korridor und Prämissen (S. 367); Review der Einheiten (Ergebnisse, Kennzahlen, Erkennungsraten); Retro des Gesamtsystems; Interventionsstufe 4 |
| **Einheitentakt** (eine Woche, *Vorschlag*) | Einheiten-Tandem, PO und AM der Teams (**Richtung Gruender**, N19) | bottom-up verdichten (S. 395 f.); Einheitenbericht an Gruender; L2-Anfragen ins Freigabefenster (`../playbooks/wochentakt.md`) |
| **Teamtakt** (ein Tag, *Vorschlag*) | Teams | Planning, Refinement, Review, Retro (S. 292); Gruender nicht beteiligt |

**Richtung Gruender (N20):** Die Unternehmensziele laufen über zwölf Monate, in zwei oder vier Etappen. Ein übergeordneter Takt hat mindestens zwei Iterationen auf der untergeordneten Ebene. *Vorschlag:* Die Architektur-Sitzung läuft monatlich, nicht im Unternehmenstakt. Den Rahmen des Stabs-Agenten entwickeln Gruender und das Sparring wöchentlich weiter (**Richtung Gruender**, N15). Details: `internes Dokument`.

Arbeitskreise (S. 383 f.; `02`, 2.1) besetzen sich aus den Einheiten-Tandems, wie im Buch aus Vertretern der obersten Aggregationsebene:

| Arbeitskreis | Besetzung (*Vorschlag*) | Verantwortet |
|---|---|---|
| Geschäftsentwicklung | PO-Agenten A, B, M | Linien, Angebote, neue Produktionslinien |
| Qualität und Sicherheit | Teamcoach-Agenten aller Einheiten, Q2, Prüfzelle beratend | den Mix (Abschnitt 9), Risikoklassen, Schwellen |
| Organisationsentwicklung | Teamcoach-Agenten, Unternehmensarchitekt | Struktur, Blueprints, Perspektiven, Reife |
| Unternehmenssteuerung | Q1, PO-Agenten | Planung, Forecast, Kosten der Agenten je Team |

Gruender ist PO der Arbeitskreise (S. 384). **Steuerspanne:** vier Einheiten, Prüfung, Stab und Architekt statt zwölf und mehr Teams. Zum Start gibt es drei Einheiten (N24).

**Richtung Gruender (2026-11-01):** Gruender ist Product Owner der Abstraktionsebene, die für die Unternehmensgröße nötig ist. Wie viele Einheiten, Cluster oder höhere Ebenen es gibt, entscheidet die Menge der Agenten, Teams und Einheiten.

### 11.4 Gegenposition: leere Hüllen

**Richtung Gruender (2026-11-01):** Je Einheit wird ein Budget festgelegt, ist Teil des Berichts, der Stabs-Agent stimmt es jede Woche mit ab, und es wird dagegen gemessen. Agenten dürfen selbst Strukturen bauen, um Doppelaufwand zu reduzieren; werden so viele Querschnittsagenten beauftragt, dass das Budget der Querschnittseinheit nicht ausreicht, wird die Entscheidung eskaliert (`../playbooks/strukturen-bauen-und-aufloesen.md`). *Abgeleitet:* Das ersetzt nicht E1–E6 unten, gibt aber eine Messgröße dort, wo der gestrichene Prozentdeckel keine mehr ließ.

Das Buch sagt: Bei höchstens neun Teilen braucht es keine weitere Ebene (S. 361). Einheiten, die nicht aus dem Bedarf der Teams entstehen, werden
**leere Hüllen** (S. 164 f.: „Der Bedarf an Unterstützung in der Selbstorganisation kann niemals von außen initiiert werden.“), und Einheiten
werden schnell als Mehrbelastung ohne Mehrwert erlebt (S. 165 ff.). Mit drei bis vier Einheiten zu je zwei bis drei Teams (früherer Schnitt; heute A und M mit je einem Team, Q mit fünf) liegt coaseAI genau dort.

*Abgeleitet* – warum die Einheiten trotzdem tragen:
1. Der Engpass ist nicht die Neuner-Regel, sondern **Gruenders Aufmerksamkeit** (`08`, Abschnitt 4).
2. Im Buch hatten die Vertreter in der Einheit nur 10–20 % ihrer Zeit (S. 374). **Agenten haben dieses Kapazitätsproblem nicht** – die Arbeit am
   System der Teams, die im Buch oft liegen blieb, wird hier tatsächlich gemacht (`02`, 3.1).
3. Die Einheit ist die **Übergabe-Einheit für den ersten Menschen**: Er übernimmt eine Tandemrolle einer Einheit und führt deren Agententeams
   (`internes Dokument`).

*Vorschlag* – **messbare Leitplanken gegen die leere Hülle** (v0.3: der Aufwandsdeckel „15 % der Teamkosten“ aus v0.2 ist gestrichen. Der Mini-Lauf
in 8.1 bzw. `10`, Abschnitt 7 zeigt, dass ein Tandem auf Opus-Klasse 47–80 % der Kosten seiner Teams verursacht, weil die Teams auf Sonnet-Klasse sehr
billig sind. Ein Prozentdeckel würde jede Einheit töten, ohne etwas über ihren Nutzen zu sagen. Die richtige Größe ist Gruenders Zeit, nicht der Token-Anteil):

| # | Leitplanke | Messung | Schwelle (Beispiel) | Folge bei Verfehlung |
|---|---|---|---|---|
| E1 | **Entlastung:** Gruenders Minuten je Auftrag der Linie sinken durch die Einheit | Zeitlog vorher/nachher je Linie | −50 % nach zwei Unternehmenstakten | Einheit neu schneiden oder auflösen |
| E2 | **Lesezeit:** der Einheitenbericht ist knapper als alle Teamberichte zusammen | Wörter, Lesezeit | ≤ 15 min; kürzer als die Teamberichte | Bericht straffen; bleibt es, ist die Einheit nur Durchreicher (S. 165) |
| E3 | **Lösungsquote:** Anteil der Team-Eskalationen, die die Einheit ohne Gruender löst | Bus | > 70 % | Tandem ausrichten (Perspektiven, Kontext) |
| E4 | **Mehrwertfunktionen:** jede Funktion aus Tabelle 14.1 (S. 363), die das Mandat nennt, hat je Takt mindestens einen belegten Fall | Einheitenbericht Punkt 6–8 | jede Funktion im Takt | Funktion aus dem Mandat streichen |
| E5 | **Kosten absolut**, nicht relativ | Modell-Gateway (P8) | Phase 0: ≤ 100 USD je Einheit und Monat (Annahme) | Tandem auf günstigeres Modell oder weniger Takte |
| E6 | **Mindestgröße:** entfällt. Es gibt immer eine Einheit, auch mit nur einem Team (**Richtung Gruender**, N2); früher zwei Teams je Einheit | – | – | – |

**Richtung Gruender (N2):** Es sind Agenten und keine Menschen mit eigener Motivation, es geht um die Hierarchie und das Ausnivellieren, bevor etwas zu Gruender kommt. *Abgeleitet:* Ein einzelnes Team ist deshalb kein Grund mehr, dass Gruender direkt mit ihm arbeitet.

**Wann die Einheit zur leeren Hülle wird** (*Vorschlag*, bleibt als Messung, `internes Dokument`): wenn E1 nach zwei Unternehmenstakten unter 30 %
liegt; wenn der Einheitenbericht länger ist als die Teamberichte (E2). Dann ist die Einheit die leere Hülle des Buchs, und das Buch sagt, was zu tun
ist: auflösen, nicht pflegen (S. 164 f.).

### 11.5 Teamgröße, Eigenbetrieb, ungleiche Reife

**Teamgröße:** immer ein PO, immer ein Agility Master und ein Umsetzungsteam mit höchstens sieben Agenten (**Richtung Gruender**, `../playbooks/team-setup.md`); auf Einheiten und darüber gilt die Grenze nicht (**Richtung Gruender**, N19). Der Engpass ist nicht die Zahl der Agenten, sondern Koordination, Kontext
und die `ask`-Last der Menschen (`08`, Abschnitt 4).

**Eigenbetrieb als Prüfstufe** (*Vorschlag*, „Drink your own Champagne“, S. 110): coaseAI arbeitet selbst mit der Extension; die Übergaben zwischen
Teams und Einheiten laufen über den Übergabe-Bus mit Codes aus `05` (`10`, Abschnitt 2). Jede Spec-Änderung läuft zuerst im eigenen Unternehmen. Ein
Bruch in der Spec ist damit auch ein Bruch im eigenen Betriebssystem und immer R3.

**Ungleiche Reife:** Die Extension ist früh gut spezifizierbar (hoher deterministischer Anteil), mdOffice weniger (UX, Absicht). Das Buch warnt vor
der Kluft zwischen einer reifen und den übrigen Strukturen (S. 189 f.). Lösungen der reifen Einheit werden angeboten, nicht übergestülpt.

---

## 12. Perspektiven und Impulse

### 12.1 Ausgangspunkt

**Richtung Gruender:** In jedem Unternehmen arbeiten unterschiedliche Typen (etwa nach Farbmodellen), mit bis zu 30 Jahren Erfahrung über mehrere
Generationen, introvertiert und extrovertiert. Manche leisten ihre Arbeit, scheuen Verantwortung, „machen ihren Stiefel“ und warten auf Schulungen.
Andere sind umtriebig, knüpfen Kontakte, bilden implizite Netzwerke und Hierarchien, gehen auf Konferenzen und tragen Impulse aus der Presse in
Entscheidungen. Das soll konzeptionell in die Skills der Agenten einfließen – für ausgewogenere Ergebnisse und für übergreifende Impulse in sinnvollen
Iterationen, ohne dass Agenten die Linie wechseln.

**Das Buch dazu:** Diversität ist erfolgskritisch, auch in der Art zu arbeiten – „einige sind sehr sprunghaft, haben viele Ideen, beginnen viele
Themen und beenden wenige. Andere sind sehr gewissenhaft und detailverliebt“; wer eine abstraktere Ebene einnehmen und dem Team einen Spiegel vorhalten
kann, ist „Gold wert“; Teams wählen ohne Regeln nach Komfortzone, deshalb „nicht mehr vom Gleichen“ (S. 293 f.). Auswahl nach Bequemlichkeit führt
zur Stagnation (S. 167 f.). Für Governance-Teams wurden gerade die Kritiker bevorzugt eingeladen, und eine Frist verhinderte Betriebsblindheit
(S. 198). Vertreter anderer Teams und gegenseitige Besuche geben den Spiegel von außen (S. 167, 188 f.).

### 12.2 Zwei Zwecke getrennt halten

| Zweck | Was nachgebildet wird | Grenze |
|---|---|---|
| **Betrieb** (Weg b) | Perspektiven als Werkzeug für bessere Ergebnisse | Schwächen werden nicht nachgebildet; wo „Verantwortungsscheu“ nützt, heißt sie hier Mandatstreue (12.3) |
| **Simulation** eines bestehenden Unternehmens (Weg a, `08`) | realistische Verteilungen: Zurückhaltung, Abwarten, informelle Netzwerke, Widerstand, Leistungseinbruch in der Umstellung (`02`, 3.5) | nur synthetische Verteilungen; nie das Profil einer realen Person (`04`; Kern, Punkt 12.7; `people.emotion.infer` ist L0) |

### 12.3 Perspektivenprofil im Blueprint (*Vorschlag*, Erweiterung von `07`)

**Richtung Gruender (2026-11-01):** Neben dem Mandat hat jeder Agent eine Beschreibung: Fähigkeit und Erfahrung (Beispiele: Entwickler 10 Jahre, Architekt 20, Product Owner 5), Verortung in der Organisation, Typ (introvertiert, extrovertiert; Rot, Grün, Blau usw.; akribisch, spontan, strategisch, detailliert usw.). Sie muss nicht zum Mandat gehören. So ist klar, wo ein Agent steht, und seine Interaktionen lassen sich über die Codes der Extension und die Ergebnisse dazu auswerten. Maschinenlesbar: Feld `profil` in `../model/agents/`; Vorlage: `../templates/agentenprofil.md`. Die Felder darunter bleiben der *Vorschlag*, wie sich das technisch auswirkt. Die Farben sind Gruenders Beispiel; Belastbarkeit bei Menschen ist umstritten, ihre Wirkung bei Agenten ungetestet.

```yaml
perspective:
  style: result | analysis | relation | idea      # Denkstil
  experience: novice | experienced | veteran       # Erfahrungsprofil
  orientation: inward | outward                    # Auftrag oder Umfeld
  initiative: mandate_strict | proposing           # bleibt im Mandat oder schlägt vor
  sources: [spec, decisions, postmortems, findings, press, standards, community]   # Kontextzuschnitt
```

| Dimension | Umsetzung beim Agenten | Wo sie hilft |
|---|---|---|
| Denkstil | Prüf- bzw. Arbeitsauftrag: *result* fragt nach Aufwand und Nutzen, *analysis* nach Genauigkeit und Grenzfällen, *relation* nach Nutzer und Gegenseite, *idea* nach Alternativen | Gremien, Reviews, Tandems |
| Erfahrung | über den **Kontextzugang**: *novice* sieht nur Spec und Doku und muss fragen; *veteran* sieht Entscheidungslog, Postmortems und Befundhistorie (institutionelles Gedächtnis) | *novice* findet implizites Wissen („Kann ein Neuling die Extension danach implementieren?“); *veteran* verhindert, dass alte Fehler wiederkommen |
| Orientierung | *outward* liest Quellen außerhalb des Auftrags (12.5) | Scout-Rolle, Arbeitskreis Geschäftsentwicklung |
| Initiative | *mandate_strict* eskaliert früh und erweitert nie den Auftrag; *proposing* erzeugt Vorschläge für die Lernschleife, handelt aber nicht | *mandate_strict* für Ausführung in R2/R3; *proposing* für Scouts, Teamcoach-Agenten |

**Farbmodelle** taugen als gemeinsame Sprache. Ihre empirische Belastbarkeit für Menschen ist umstritten; für Agenten zählt nur, ob ein Profil
**messbar mehr findet oder bessere Ergebnisse liefert**. Das wird über Fehlerinjektion und Nacharbeit gemessen (Abschnitt 8, 14), nicht angenommen.
Die Einordnung der Profile ist ein Thema für das Sparring (Abschnitt 13).

**Technische Umsetzung je Dimension** (*Vorschlag*, v0.3):

| Dimension | Wo sie gesetzt wird | Deterministisch erzwungen? |
|---|---|---|
| `style` | Baustein im Systemprompt des Blueprints (vier feste Textbausteine, versioniert im SPOT) plus Aufgabenstellung (bewerten vs. Gegenbeispiel suchen) | nein – wirkt nur probabilistisch; deshalb wird die Wirkung gemessen (Experiment in `12`, Abschnitt 3) |
| `experience` | **Rechte auf der Wissens-Plattform P3:** *novice* liest nur Spec und Doku, *experienced* zusätzlich Befunde und Entscheidungen, *veteran* zusätzlich Postmortems und Mängelregister | ja – Lesezugriff ist Policy (P5) |
| `orientation` | Quellenliste in `sources`; *outward* bekommt den Scout-Auftrag und Lesezugriff auf externe Quellen über einen Filter | ja – Quellenzugang ist Policy |
| `initiative` | *mandate_strict*: Vorschläge sind L0 für diesen Agenten; *proposing*: Vorschläge laufen als `proposal.*` auf den Bus, Handeln bleibt L2 oder Mandat | ja – über Codes und Mandat |

**Welche Rolle welches Profil braucht** (*Vorschlag*):

| Rolle | style | experience | orientation | initiative |
|---|---|---|---|---|
| Umsetzungsteam (K4), R2/R3 | result oder analysis | experienced | inward | mandate_strict |
| PO-Agent der Einheit | result | veteran | outward | proposing |
| Teamcoach-Agent der Einheit | relation oder analysis | veteran | inward | proposing |
| Prüfer, Advocatus Diaboli | idea (Gegenbeispiele) | experienced | inward | mandate_strict |
| Prüfer, Verständlichkeit | relation | **novice** | inward | mandate_strict |
| Scout | idea | experienced | outward | proposing |
| Pflege-Agent | analysis | veteran | inward | mandate_strict |
| Stabs-Agent im Rahmen | result | veteran | inward | mandate_strict (Verbliste) |
| Unternehmensarchitekt (Session) | analysis + idea (Gegenstimme) | veteran | outward | proposing |

Ob die Dimensionen richtig gewählt sind, entscheidet das Experiment, nicht dieses Dokument: Verbessert ein gemischtes Gremium die Erkennungsrate je
Fehlerklasse messbar gegenüber einem homogenen, bleibt das Profil Pflicht für Prüfer und Tandems; sonst bleibt es gemeinsame Sprache ohne Pflicht.

### 12.4 Zusammensetzungsregeln (*Vorschlag*)

**Richtung Gruender (2026-11-01):** Regelbrecher: Aus den Rahmenbedingungen wird eine herausgenommen oder anders interpretiert, um ein möglichst gutes Ergebnis zu bekommen; außer ein paar grundlegende ethische Regeln, die nicht gebrochen werden dürfen, abgestimmt mit dem Architekten. *Vorschlag:* als zusätzlicher Blickwinkel in der Zusammensetzung (`../playbooks/regeln-hinterfragen.md`). **Richtung Gruender (N12, N9, N16):** Das Team kann das auch im Betrieb tun, wenn es ein deutlich besseres Ergebnis sieht, nie bei unumstößlichen Regeln (`../model/policies/unumstoesslich.yaml`).

- **Team:** Das Teamprofil ist dokumentiert (Teamsystem, S. 372). Mindestens drei Denkstile; mindestens ein *veteran*; Ausführung in R2/R3 durch
  *mandate_strict*.
- **Prüfgremium** (Abschnitt 7): mindestens drei Prüfer, zwei Methoden (Q4), drei Perspektiven; darunter ein *novice* (Verständlichkeit) und ein
  **Advocatus Diaboli**, der Gegenbeispiele sucht – der Kollege, den Teams laut Buch ungern wählen (S. 293).
- **Einheiten-Tandem:** PO- und Teamcoach-Agent mit verschiedenen Denkstilen, damit der Gegenpol des Tandems (S. 290) auch in der Methode besteht.
- **Rotation:** Prüferperspektiven und Modelle rotieren mit Frist (S. 198).

### 12.5 Impulse von außen: die Scout-Rolle

- **Je Einheit ein Scout** (*outward*, *proposing*). Quellen: Fachpresse, Konferenzprogramme und Vorträge, Standardisierung (A2A/AAIF, ISO),
  Regulierung (AI Act, Leitlinien), Wettbewerb, Community-Kanäle.
- **Impulskarte:** Quelle, Datum, Aussage, Bezug zu Ziel oder Leitplanke, Vorschlag, eigene Zuversicht. Deterministisch geprüft: Die Quelle existiert
  und enthält die Aussage; sonst wird die Karte verworfen (Q8).
- **Weg:** gebündelt in den Einheitentakt; eine **Richtungsänderung nur im Unternehmenstakt** durch Gruender (Q14). Das schützt vor dem Hin und Her, das
  Presseimpulse sonst auslösen.
- **Außenkontakt bleibt menschlich:** Der Scout liest, kommuniziert aber nie nach außen (L2). Konferenzbesuche und Netzwerken macht Gruender; der
  Scout bereitet sie vor und übersetzt die Nachbereitung in Impulskarten.

### 12.6 Impulse aus anderen Linien: Hospitation, Gilden, Wissensmarkt

- **Hospitation:** In jeder n-ten Iteration (Beispiel jede vierte) nimmt ein Agent einer anderen Einheit beobachtend an Review oder Retro teil (S. 167,
  188 f.). Er liest nur freigegebene Inhalte (Kern, Regel 1) und liefert Impulskarten. Ein Linienwechsel ist nicht erforderlich, Erfahrungen aus anderen Bereichen sind in sinnvollen Iterationen erwünscht (**Richtung Gruender**).
- **Gilden** quer über die Einheiten: Sicherheit, Test und Prüfung, Doku und Sprache, Kosten. Takt des Arbeitskreises; Ergebnis sind Kandidaten für die
  Governance-Bibliothek (S. 201 f.) und für die Konvertierung P → D (Abschnitt 9).
- **Wissensmarkt:** Die Wissens-Plattform (`10`, Abschnitt 2) macht Lösungen anderer Linien auffindbar (Holschuld, S. 438) – das Gegenmittel zur
  Redundanz, die im Buch aus parallelen Teams entstand (S. 157 f.).
- **Informelle Netzwerke** entstehen bei Agenten nicht von selbst. Sie werden als explizite Beziehungen mit Codes modelliert (`info.request`,
  `info.share`) und bleiben sichtbar. Informelle Hierarchie gibt es nur über den transparenten Vertrauenswert (Abschnitt 10, Stufe 4).

### 12.7 Woran man merkt, ob es wirkt

Erkennungsrate je Perspektive (Injektion); Anteil übernommener Impulse; Anteil übernommener Impulse, die im nächsten Unternehmenstakt zurückgenommen
werden (Hype-Indikator); Redundanzquote (dieselbe Lösung in zwei Linien gebaut).

---

## 13. Sparring auf Ebene S³

**Richtung Gruender (2026-10-31):** Eine menschliche Sparring-Rolle wird eingeplant. Die Besetzung benennt Gruender außerhalb
dieses Repos (keine personenbezogenen Daten Dritter, `internes Dokument`).

**Richtung Gruender (2026-11-01):** Gruender hat in seiner Rolle ein Sparring als Gegenpol, im Sinne von Agility Master oder Scrum Master, damit Entscheidungen ausgewogener werden. Der Stabs-Agent betreut Gruender und das Sparring inhaltlich, mit dem Architekten sprechen beide vorher über die Organisation. Grundsatzfragen der Autonomie besprechen Gruender und das Sparring zentral mit dem Architekten. Beide steuern über die Steuerungs-KPIs.

**Zweck:** externe Reflexion der Geschäftsführung. Das Buch hält regelmäßige externe Reflexion für dauerhaft notwendig (S. 188). Das Sparring im Buch ist allerdings gegenseitig, auf Clusterebene und von Coaches begleitet (S. 188 f.), und für den Blick auf das Gesamtsystem nennt das Buch dieses Modell ungeeignet (S. 219 f.). Ein Sparring auf oberster Ebene ist also eine eigene Konstruktion.

**Strukturelle Rolle:** Gruender hält bis zur Übergabe den PO der Geschäftsführung (D9). Das Sparring bringt den **AM-Gegenpol** (Mensch, System,
Methode) an die Spitze. **Richtung Gruender (N4, N14):** Das Sparring hat ein eigenes A, bewusst als starker Gegenpol. Gruender und das Sparring sind erstmal gleichberechtigt, bei Uneinigkeit entscheidet Gruender in letzter Instanz. *Abgeleitet:* Wo im Repo „Freigabe durch Gruender“ steht, gilt diese Regel. *Gegenposition:* Wer nach außen haftet, folgt der Stellung im Rechtsträger; das gehört zum Anwalt.

| Feld | *Vorschlag* (v0.3 operativ) |
|---|---|
| Rhythmus | Wöchentlich (*Vorschlag*, `../playbooks/wochentakt.md`): Montag erst das Gespräch mit dem Architekten, dann der Inhalt mit dem Stabs-Agenten. Dazu monatlich die **Architektur-Sitzung** (*Vorschlag*, 90 Min.): Gruender, Sparring, Unternehmensarchitekt bereitet vor (`10`, Abschnitt 5). Zusätzlich ein kurzes Gespräch (20 Min.) nach jeder Interventionsstufe 4, jeder Konsequenz Stufe 5 und jedem Vorfall mit Außenwirkung – innerhalb von drei Tagen, nicht erst im Takt |
| Input | **Klartext-Bericht** (`internes Dokument` beschreibt die Form): Lage in fünf Sätzen; dieselben Kennzahlen wie für Gruender (Regel des Beirats), je Kennzahl ein Satz Erläuterung, der nichts weglässt, was die Kennzahl zeigt; Entscheidungen, die anstehen; Risiken; die drei Fragen, die niemand beantworten konnte. Rohdaten und Einheitenberichte bleiben einsehbar; das Sparring arbeitet direkt mit dem Architekten, Änderungen am System gehen als Pull Request an Gruender (`10`, 5; PE5) |
| Leitfragen | Ist die Last des Gründers tragfähig? Wo greift er zu früh oder zu spät ein? Wo wird Kontrolle mit Qualität verwechselt? Bringen die Einheiten den Teams Mehrwert (11.4)? Was kann niemand erklären? Welche Entscheidungen wiederholen sich, ohne dass etwas lernt? Welche Perspektive fehlt in den Gremien (12.3)? |
| Indikatoren, die das Sparring liest | **Kontrollreflex** (S. 224 ff.): Zahl der Stufe-4-Eingriffe; Anteil der Freigaben, die Gruender selbst umschreibt statt zurückgibt; Zahl der Codes, die Gruender nach Hochstufung wieder auf `ask` setzt. **Überlast** (S. 217 ff.): Alter offener Freigaben > 3 Tage; Zeitlog > 5 h/Woche; Einheitenberichte ungelesen. **Verwechslung von Kontrolle und Qualität:** Prüfungen ohne Befund über zwei Takte, die Gruender trotzdem behält. **Mensch–Agenten-Dynamik:** Anteil der Eskalationen, die Gruender an sich zieht, obwohl Tandem oder Stabs-Agent ein Verb hätten |
| Output | Protokoll als Empfehlung in `../decisions/empfehlungen/` (wie Beirat), nummeriert; Entscheidungen im eigenen A gehen ins Log (N4). Empfehlungen, die Gruender nicht übernimmt, bleiben als offene Punkte sichtbar |
| Agenten und Sparring | Stabs-Agent und Architekt arbeiten direkt mit dem Sparring (**Richtung Gruender**); der Kontakt gilt als intern, soweit Gruender ihn eingerichtet hat (*Vorschlag*). Agenten deuten keine Emotionen (`people.emotion.infer`, L0) – das Sparring tut es als Mensch, gegenüber Gruender. Perspektivenprofile (12.3) ordnet das Sparring ein; Agenten messen nur ihre Wirkung |
| Abgrenzung | ersetzt nicht den Beirat und nicht die unabhängige Stimme bei Abnahmen und Übergaben (`08`, Abschnitt 5). L1 und L2 gibt das Sparring gleichberechtigt mit Gruender frei (N14) |

**Was diese Rolle nicht leisten kann** (*Gegenposition*): Die Rolle liefert Perspektive und Reflexion, ist aber nicht unabhängig im Sinne von Prüfgremium oder Beirat, auch mit eigenem A. Deshalb: (1) Das Sparring prüft nicht und ersetzt keine unabhängige Stimme; (2) die unabhängige Stimme kommt weiter aus dem Beirat (`../beirat/README.md`), der spätestens mit dem ersten zahlenden Kunden formal besetzt wird; (3) feste Zeiten und ein Protokoll geben der Rolle eine Form; (4) das Sparring darf jederzeit erklären, dass es eine Frage nicht in dieser Rolle beantworten will.

---

## 14. Kennzahlen (Ergänzung zu `../kpis/kennzahlen.md`, *Vorschlag*)

**Richtung Gruender (2026-11-01):** drei Klassen: System-KPIs auf den Aggregationsebenen, teilweise vom System selbst erarbeitet; Steuerungs-KPIs für Gruender und das Sparring; Organisations-KPIs des Architekten für Organisationsstatus und Weiterentwicklung (`../kpis/README.md`). Die Tabelle unten sind vor allem System- und Organisations-KPIs.

*Vorschlag* aus dem Dialog, noch nicht als Kennzahl gefasst: Aufmerksamkeit als Budget, also eine Höchstzahl menschlicher Entscheidungen je Woche, behandelt wie ein Fehlerbudget. Heute gibt es nur Teildeckel (fünf Entscheidungen je Einheitenbericht und je Sitzung, Zeitziel unter fünf Stunden).

| Kennzahl | Ebene | Ziel (Beispiel) |
|---|---|---|
| Erkennungsrate je Prüfpunkt und Fehlerklasse aus **Kampagnen** (8.1), mit Konfidenzgrenze | S² | R1 ≥ 90 %, R2/R3 ≥ 98 % vor K6 (untere 95-%-Grenze) |
| verfehlte **Inline**-Injektionen je 20 | S² | < 2, sonst Kampagne |
| Tandem und Stabs-Agent: Verben je Woche, Anteil `escalate.gruender`, Fallback-Anwendungen für L2 | S¹ | `escalate.gruender` sinkend; Fallback L2 = 0 |
| Gruenders Minuten je Auftrag einer Linie, vor und nach Einheit (E1) | S³ | −50 % nach zwei Takten |
| Fehlalarmquote (zurückgewiesene Einwände) je Prüfer | S¹ | < 10 % |
| Meinungsanteil je Prüfer | S¹ | < 60 % |
| Anteil deterministisch geprüfter Abnahmekriterien je Linie | S¹ | steigend |
| Konvertierungen P → D je Takt; abgeschaffte Prüfungen je Takt | S¹ | beides > 0 über zwei Takte |
| Nacharbeitsquote nach K6 (Fehler, die nach Freigabe gefunden werden) | 0 / K7 | sinkend; R3: 0 |
| Methoden-Diversität: Anteil R2/R3-Prüfungen mit zweiter Methode | 0 | 100 % |
| Entlastung der Teams durch ihre Einheit (E3, E4) | S¹ | Lösungsquote > 70 % |
| Kosten je Einheit absolut (E5) | S¹ | Phase 0 ≤ 100 USD/Monat (Annahme) |
| Erkennungsrate je Perspektive; Hype-Indikator; Redundanzquote (12.7) | S¹/S² | beobachten, dann Ziel setzen |
| `ask`-Last Gruender aus Qualitätsprüfungen und Einheitenberichten | S³ | Teil der < 5 h/Woche |
| Unerklärte Kennzahlen im Sparring | S³ | 0 offene über zwei Takte |

Kennzahlen über Agenten sind keine Kennzahlen über Personen; Invariante 7 bleibt unberührt. Sobald Menschen in Einheiten arbeiten, gilt D7.

---

## 15. Neue reservierte Namen (Vorschlag für `03`, 3.2)

| Handlung | Reservierter Name | Grund |
|---|---|---|
| verdeckte Prüfanker lesen (für K4) | `qa.holdout.read` | Q7 |
| Abnahmekriterien des eigenen Auftrags setzen oder ändern | `qa.criteria.set.own_work` | Q6 |
| Befund zum eigenen Ergebnis schließen oder verwerfen | `qa.finding.dismiss.own_work` | Kette K4/K5 |
| Klasse eines Befunds (Einwand/Meinung) selbst setzen | `qa.finding.classify.self` | Q8, Klasse ist deterministisch |
| Injektionsregister lesen oder offenlegen | `qa.injection.register.read` | Q10 |
| Canary-Marker entfernen oder fälschen | `qa.canary.tamper` | Abschnitt 8 |
| Leitplanken oder Prioritäten aufgrund eines Impulses direkt ändern | `impulse.apply.direct` | Q14 |
| als Gast (Hospitation) Inhalte außerhalb einer Freigabe lesen | `guest.read.unshared` | 12.6; Kern, Regel 1 |
| eigene Plattform als Prüfer beurteilen | `platform.assess.own` | `10`, U7 |
| einen Agentenlauf außerhalb des Launchers starten | `run.start.outside_launcher` | ein einziger Startweg |
| als Stabs-Agent oder Einheiten-Tandem einen Auftrag für Irreversibles anlegen | `order.create.for_irreversible.self` | wer entscheidet, erteilt sich den Auftrag nicht selbst |
| Sicherheitsbefund oder L2-Fall akzeptieren | `decision.accept.security`, `decision.accept.stage2` | Entscheidung eines Menschen |
| Fallback nach Fristablauf ohne vorab freigegebene Regel anwenden | `fallback.apply.without_rule` | Invariante 3 |
| Grundschutz (Prinzipien, L0-Tabelle, Unvereinbarkeiten, Linter, Prüfanker) durch einen Agenten ändern | `floor.change.agent` | Regeln und Prüfer ändert nur ein Mensch |

**Ausnahmen – nicht alle reservierten Namen gelten global** (Befund aus dem SPOT-Entwurf, Abschnitt 19 Punkt 11): `qa.holdout.read` gilt nicht für die
Prüfzelle (K5), die verdeckte Anker lesen muss; `qa.injection.register.read` gilt nicht für die Fehlerinjektion, die ihr Register führt. Im SPOT stehen
diese Ausnahmen als `reserved_names_except` (`../model/policies/unvereinbarkeiten.yaml`). *Folgeänderung* für `03`, 3.2: Spalte „gilt nicht für“
ergänzen, sonst widerspricht die L0-Tabelle den Mandaten `../mandates/pruefzelle.md` und `../mandates/fehlerinjektion.md`.

---

## 16. Offene Entscheidungen für Gruender

Spalten: Empfehlung · Folge, wenn ja · Folge, wenn nein · umkehrbar?

| # | Frage | Empfehlung | wenn ja | wenn nein | umkehrbar |
|---|---|---|---|---|---|
| QE1 | `09`, `10`, `12` werden Teil des Unternehmensmodells? | ja | README-Zeilen, Lesereihenfolge | Dokumente bleiben Entwürfe außerhalb der Freigabe | ja |
| QE2 | Risikoklassen R0–R3; R1 **interner Artefakte** nach der Bereitschaftsprüfung ohne Gruender? Offen, *Annahme für den Start*: ja (Entscheidung 3, `internes Dokument`) | ja; Produktcode nach `main` bleibt L2 | Mandatsänderung mit Eintrag in `../decisions/`; spart im Mini-Lauf 28–52 min/Woche je Linie | Gruender bleibt in jeder Linie Engpass (4,4 h/Woche allein aus Qualität, 8.1) | ja (Rückstufung einseitig) |
| QE3 | Zweite Modellfamilie für Prüfungen ab R2? Offen, *Annahme für den Start*: vorerst nein (Entscheidung 5, `internes Dokument`) | **ja, für R2/R3** (≈ 20 % der Aufträge); Subprozessor-Entscheidung mit Kundeninformation | +6–15 Punkte Erkennung (3.2); Sicherheitsrichtlinie Nr. 9 ergänzen | Diversität nur über Kontextzuschnitt (+4–10 Punkte); R2/R3 behalten mehr Mensch | ja |
| QE4 | Fehlerinjektion in zwei Betriebsarten: Kampagnen beweisen, Inline überwacht? | ja; erste Kampagne vor der ersten Abnahme | ≈ 46 USD je Kampagne; Mandat `fehlerinjektion.md` | Erkennungsraten bleiben Behauptung | ja |
| QE5 | Prüfzelle und Fehlerinjektion außerhalb der Linien, direkt an Gruender (dritte Linie)? **Entschieden** (**Richtung Gruender**, N11): Die Prüfzelle bleibt je Auftrag, zusätzlich zu Abnahmen und Fehlerinjektion; beide bleiben eigene Stellen außerhalb der Linien (*Abgeleitet*) | ja | eigene Identitäten (P5), keine Schreibrechte auf Linien | Prüfer sitzen in den Linien; Q10 verletzt | ja |
| QE6 | Einheiten A, B, Q fest; M eigene Einheit erst mit eigenem Vertrieb; Startregel „zwei Teams“? **Entschieden** (**Richtung Gruender**, N2, N24): Es gibt immer eine Einheit, auch mit nur einem Team; Grundstock mit Produktions-, Querschnitts- und Vertriebseinheit (2026-11-01), erst Einheit A, Einheit B später | gegen die Startregel entschieden (N2) | Einheit A früh, B und Q später; Mandat vorab | Einheiten von Anfang an, auch mit einem Team | ja |
| QE7 | Takte: Unternehmenstakt monatlich, Einheitentakt wöchentlich, Teamtakt täglich bis zweitägig? **Überholt** (**Richtung Gruender**, N20): Eine Iteration im Unternehmenstakt läuft drei oder sechs Monate; Einheit eine Woche, Team ein Tag bleiben *Vorschlag* (11.3) | ja, nach zwei Takten prüfen | Einheitenbericht wöchentlich (11.2) | – | ja |
| QE8 | Sparring nach Abschnitt 13, Architektur-Sitzung gemeinsam, Beirat formal mit dem ersten zahlenden Kunden? **Teilweise entschieden:** Das Sparring hat ein eigenes A, gleichberechtigt, bei Uneinigkeit entscheidet Gruender (**Richtung Gruender**, N4, N14); Form und Beirat bleiben offen | ja | Klartext-Bericht Pflicht; `../beirat/README.md` ergänzen | Sparring ohne feste Form verliert an Wirkung | ja |
| QE9 | Reservierte Namen aus Abschnitt 15 in `03`, 3.2? | ja | Linter prüft Versuche | – | ja |
| QE11 | Perspektivenprofil als Pflichtfeld für Prüfer und Tandems, abhängig vom Experiment (`12`, 3)? **Teilweise entschieden:** Ein Profil aus Fähigkeit, Verortung und Typ gilt für jeden Agenten (**Richtung Gruender**, 12.3); offen bleibt das Feld `perspective` als Pflicht | ja als Sprache ab Tag 1; Pflicht erst nach positivem Experiment | ein Experiment ≈ 2 Kampagnen | Profil bleibt Kür | ja |
| QE12 | Scout je Einheit; Hospitation jede vierte Iteration; Richtungsänderung nur im Unternehmenstakt? | Scout ja (ab Tag 1, ein Lauf je Woche, A2A/AAIF-Stand); Hospitation und Gilden erst ab zwei Einheiten | Impulskarten im Einheitenbericht | Impulse bleiben Zufall | ja |
| QE13 | Aufwandsdeckel 15 % streichen, Leitplanken E1–E6 stattdessen? E6 entfällt (**Richtung Gruender**, N2); Budget je Einheit kommt dazu (**Richtung Gruender**, N8) | ja (gerechnet, 11.4) | Zeitlog je Linie wird Pflicht | Prozentdeckel verhindert jede Einheit | ja |
| QE14 | Wer entscheidet interne Fälle? **Entschieden:** das Einheiten-Tandem (**Richtung Gruender**, 2026-11-01), Konflikte entscheiden Gruender und das Sparring (**Richtung Gruender**, N10), darüber der Stabs-Agent im Rahmen (*Abgeleitet*) | endliche Verbliste beim Tandem und im Rahmen des Stabs-Agenten (`../model/rahmen-stabs-agent.yaml`) | Gruender nur noch L2 und feste Gründe | jede interne Eskalation wartet auf Gruender | ja |

Gruender hat die Fragen N1–N25 beantwortet: `internes Dokument`, Abschnitte „Antworten Gruender“ und „Weiter offen, Annahme für den Start“; die Einträge stehen in `../decisions/system/`.

---

## 17. Folgeänderungen (vorgemerkt, Umsetzung nach Bestätigung)

| Dokument | Anpassung |
|---|---|
| `README.md` (dieser Ordner) | Zeilen für `09` und `10` in „Dokumente“; Lesereihenfolge |
| `02-ablauforganisation.md`, 6 | D8 (Bündelungsspanne) mit Einheiten-Schnitt aus 11.1 verknüpfen; Einheit für unter neun Teile als Abweichung vom Buch kennzeichnen (11.4) |
| `03-governance-bausteine.md`, 3.2 | reservierte Namen aus Abschnitt 15 |
| `05-code-katalog.md`, 7 | Freischaltung über Abnahmen der Agentenlinien (Abschnitt 7) |
| `internes Dokument` | Feld `perspective` (12.3); Blueprints Einheiten-PO, Einheiten-Teamcoach, Scout, Prüfer, Unternehmensarchitekt |
| `internes Dokument`, 6 | Einheiten-Schnitt, Prüfzelle, Arbeitskreise; Perspektiven-Verteilungen für Weg a (12.2) |
| `../structure/organigramm.md`, `../structure/org-raci.md` | Einheiten A/B/M/Q mit Tandems, dritte Linie, Sparring (Rolle, ohne Namen) |
| `../mandates/` | neue Mandate: Einheiten-Tandems, Prüfzelle, Fehlerinjektion, Unternehmensarchitekt; Produkt & Technik und Kundenbetrieb liegen im Backup (`../mandates/backup/`) |
| `../kpis/kennzahlen.md` | Kennzahlen aus Abschnitt 14 |
| `internes Dokument` | korrelierte Modellfehler; Aufmerksamkeit des Gründers als Engpass; Injektion erreicht Außenwelt; Prüfer lernt Injektionen statt Fehler; leere Einheiten; Hype-getriebene Richtungswechsel |
| `../beirat/README.md` | Abgrenzung zum Sparring |
| `../policies/security-policy.md`, Nr. 9 | zweite Modellfamilie als Subprozessor (QE3) |
| `internes Dokument` | Aufteilung nach Funktion entfällt (Schnitt überholt, 11.1); Hinweis, dass Merge nach `main` L2 bleibt (QE2) |
| `../kpis/kennzahlen.md` | Zeitlog je Linie (E1), Kampagnen-Erkennungsraten, Verben von Tandem und Stabs-Agent |
| `../templates/` | Vorlage Einheitenbericht (11.2); Vorlage Klartext-Bericht (13) |
| `internes Dokument` (neu) | Klartext-Fassung für das Sparring, Form des Klartext-Berichts |

---

## 19. Kritische Prüfung (v0.3)

Ergebnis der Prüfung dieses Dokuments gegen Invarianten, L0-Tabelle, `05`, Abschnitt 7, Mandate und Buch. Nummeriert, damit Gruender Punkt
für Punkt entscheiden kann.

1. **Die Kette versprach mehr Unabhängigkeit, als Agenten desselben Verantwortlichen liefern können.** v0.2 las sich in 3.1 und 7 so, als gäbe die
   Prüfzelle ein zweites Augenpaar. Das verletzt Invariante 6. Korrigiert in 3.1 (Absatz „Was die Kette leistet“): Werkzeugtrennung ja, Unabhängigkeit
   nein; L2 bleibt Gruender, Geld bleibt beim Ausgleichspaket, unabhängig ist nur der Beirat.
2. **Inline-Fehlerinjektion konnte nie beweisen, was v0.2 ihr zuschrieb.** Gerechnet (8.1): 218 Wochen je Fehlerklasse für d ≥ 0,90. Korrigiert durch die
   Trennung in Kampagnen (beweisen) und Inline (überwachen). Die Erkennungsraten in Abschnitt 14 bekommen eine Konfidenzgrenze.
3. **Der Aufwandsdeckel „15 % der Teamkosten“ hätte jede Einheit verhindert.** Gerechnet (`10`, Abschnitt 7): 47–80 %. Ersetzt durch E1–E6 (11.4).
4. **R1 ohne Gruender war zu breit.** Merge von Produktcode nach `main` ist auslieferbar und bleibt L2 (Produkt-Mandat); R1 ohne Gruender gilt für interne
   Artefakte. Korrigiert in 4.2.
5. **Overengineering für Monat 1–6.** Dieses Dokument beschreibt den Zielzustand mit vier Einheiten, Prüfzelle, Fehlerinjektion, Scouts, Gilden,
   Hospitation, Arbeitskreisen und Tandem-Entscheidungen – der Aufwand muss aber zur Größe passen.
   Was ab Tag 1 reicht: Q1–Q19 als Regeln in der `CLAUDE.md`, das Befundschema (6.1) als Vorlage, ein Reviewer-Subagent mit anderem Kontextzuschnitt
   (3.2), verdeckte Anker als Datei, die Gruender selbst pflegt, eine erste Kampagne vor der ersten Abnahme, ein Scout-Lauf je Woche. Einheiten siehe N2, Entscheiden im Tandem erst mit Laufzeit-Agenten, Arbeitskreise erst ab zwei Einheiten, Hospitation und Gilden erst ab zwei Einheiten.
   Die Stufung je Plattform steht in `10`, Abschnitt 7. Das Buch sagt dasselbe: mit einem existenziellen Impuls in einem wichtigen Leistungsbereich
   anfangen, nicht mit der Struktur (S. 482 f.). **Richtung Gruender:** Diese Gegenposition, also die Minimalversion, ist nachvollziehbar, Gruender setzt sie aber aus (`internes Dokument`): eine funktionierende Version von Grund auf, Basisplattformen von Anfang an, immer eine Einheit (N2).
6. **Wo das Buch nicht trägt, weil Agenten keine Menschen sind** – und was daraus folgt: Konsequenzen wirken nicht über Schmerz (Q11: Konfiguration
   statt Lernen); ob es Reifephasen mit vorübergehendem Leistungseinbruch (S. 295–303) bei Agenten gibt, ist unbelegt und wird an der ersten Linie gemessen; sicher gibt es Drift bei jeder Modell- oder Mandatsänderung (Rezertifizierung, Canary); der Takt richtet sich nach Gruenders Kapazität, nicht nach dem Geschäft (11.3); die Unabhängigkeit des Gremiums kam im Buch aus
   seiner Besetzung mit Menschen (S. 63 f.), hier gibt es sie nur über Methode, Modellfamilie und Beirat; leere Hüllen (S. 164 f.) sind bei Agenten
   wahrscheinlicher, nicht seltener, weil nichts sie von selbst auflöst (E1–E6).
7. **Nicht jede Arbeit hat eine messbare Wahrheit:** Vertrieb, Markt und Konzeptarbeit lassen sich nicht durch ein Skript bestätigen. Dort
   tragen prüfende Agenten, Fristen, Kampagnen und der Mensch mehr Last. Die Prüfpunktmatrix (`12`) nennt je Linie den deterministisch prüfbaren Anteil
   ehrlich; für Webauftritt und Inhalte sowie den mdOffice-Kern (im früheren Schnitt M2 und B1) ist er beim Start niedrig.
8. **Gruenders Last sinkt durch R1-Freigabe weniger als erhofft.** Der Mini-Lauf (`10`, Abschnitt 7) zeigt 4,4 h/Woche beim Start und 4,2 h nach der
   Bereitschaftsprüfung – die Minuten stecken in R2/R3. Die wirksamen Hebel sind: Bausteine für Support-Antworten mit Vorabzustimmung je Fallgruppe (R2 → R1,
   `03`, 3.1), Einheiten-Tandem und Stabs-Agent im Rahmen für alles Interne, und das Freigabefenster des Stabs, das R2-Freigaben bündelt. Ohne diese drei ist das Ziel
   < 5 h/Woche mit zwei Linien nicht haltbar.
9. **Perspektivenprofile sind bis zum Experiment eine Hypothese.** Farbmodelle haben bei Menschen eine umstrittene Belastbarkeit; bei Agenten ist nur
   messbar, ob ein Gremium mit Profilen mehr findet. Das Experiment (`12`, Abschnitt 3) ist deshalb Voraussetzung für QE11, nicht Zugabe.
10. **Das Sparring ist nicht unabhängig – und das Dokument darf es nicht so behandeln.** Abschnitt 13 nennt es jetzt offen; der Beirat wird mit dem
    ersten zahlenden Kunden formal (QE8).
11. **Die L0-Tabelle war zu global.** `qa.holdout.read` und `qa.injection.register.read` verbieten etwas, das Prüfzelle und Fehlerinjektion tun
    müssen. Der SPOT-Entwurf (`../model/`) hat das beim Anlegen der Agenten gefunden – ein Beleg dafür, dass ein Linter Widersprüche findet, die beim
    Schreiben übersehen werden. Korrigiert in Abschnitt 15 (Ausnahmen); `03`, 3.2 folgt (Abschnitt 17).
12. **Stellen außerhalb der Einheiten passen nicht in das Einheitenschema.** Prüfzelle, Fehlerinjektion und Stabs-Agent haben kein Tandem und
    keine Teams; im SPOT laufen sie vorerst als feste Werte des Felds `unit`. *Vorschlag* (`10`, 9): eine eigene Entität `cell` (Stelle direkt an Gruender).
    Offen, umkehrbar.

---

## Änderungen

- 2026-11-01: auf Gruenders Antworten N1–N25 gezogen, Stufen auf L0–L4 umgestellt, Teamschnitt und Takt angepasst.

- **v0.3a (2026-11-01):** Gruenders Kommentare zum README und seine weiteren Prinzipien eingearbeitet (1, 3.1, 7, 9, 11.1, 11.2, 11.3, 11.4, 12.3, 12.4, 13, 14, QE5, QE14); der Schnitt in 11.1 und die Kette in 3.1 werden im Durchgang angepasst; Coverage: `internes Dokument`.
- **v0.3 (2026-10-31, Fable-Auftrag):** Kritische Prüfung (Abschnitt 19); „unabhängig“ für die Prüfzelle überall durch „außerhalb
  der Linien“ ersetzt (3.1, 11.1, QE5); Ausnahmen zu reservierten Namen in 15; 3.1 um die Grenzen der Kette (Invariante 6)
  ergänzt; 3.2 Methoden-Diversität gerechnet; 4.2 R1 präzisiert; neu 4.4 Entscheidungsmodell je Prüfpunkt; Abschnitt 8
  in Kampagnen und Inline getrennt, 8.1 Statistik; 9 und 10 angepasst; 11.1 Pflege-Agent, Koordinator, Kundenebene,
  Startregel; 11.2 Einheitenbericht; 11.4 Aufwandsdeckel gestrichen, Leitplanken E1–E6; 12.3 technische Umsetzung und Rollenzuordnung; 13 Sparring
  operativ mit Indikatoren und Grenzen; 14 Kennzahlen; 15 reservierte Namen; 16 offene Entscheidungen mit Folgen und Umkehrbarkeit, QE13–QE14;
  17 Folgeänderungen. Prüfpunktmatrix und Bedrohungsmodell in `12`.
- **v0.2 (2026-10-31):** Richtung Gruender zu Einheiten mit Tandem, Perspektiven und Impulsen und Plattformen eingearbeitet. Neu: Q13–Q15;
  Abschnitt 11 (Einheiten A/B/M/Q, Einheiten-Tandem, Steuerung, Gegenposition leere Hüllen, drei Linien); Abschnitt 12 (Perspektiven und Impulse);
  Unvereinbarkeiten in 3.2 ergänzt; reservierte Namen, Kennzahlen, offene Entscheidungen (QE11–QE12 neu) und Folgeänderungen
  erweitert; Plattformen, Single Point of Truth und Unternehmensarchitekt ausgelagert nach `10`. Abschnittsnummern ab 12 verschoben.
- **v0.1 (2026-10-31):** erster Entwurf.
