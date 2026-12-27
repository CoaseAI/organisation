# Wertschöpfungsketten: organisatorischer Rahmen über Einheiten hinweg

**Richtung Gruender (2026-11-01):** Das Konstrukt der Wertschöpfungsketten wird vollständig und systematisch übernommen. Teams können in Wertschöpfungsketten zusammenarbeiten, auch wenn sie nicht in einer Einheit sind. Das ist organisatorischer Rahmen. Wertschöpfungsketten sind Teil der Ablauforganisation. Das Modell der Wertschöpfungskette misst den Wertstrom einer Kette zusammenhängender User Stories, Features, Epics oder auch die produktionsunabhängigen Prozesse (Prozess-Plattform, `../bootstrap/README.md`).

Status: Entwurf, bei Agenten nicht erprobt. Quellen: Buch S. 136–140, 173–177, 246 f., 257, 411–429. Das Buch nennt keine Stufenzahl und keine geschlossene Definition. Lücken stehen unten.

## Was sie im Buch ist

- **Strukturelement:** Sie beschreibt die Zusammenarbeit einzelner Strukturelemente bei der vollständigen Fertigung eines Auftrags (S. 257, Tabelle S. 262).
- **Mindestbedingungen:** Ein Auftrag, für den mindestens zwei Teams gemeinsam eine begrenzte oder dauerhafte Leistung erbringen, und ein Auftraggeber mit genau einem Ansprechpartner (S. 137).
- **Merkmal:** Die Teams organisieren sich selbst und optimieren sich aus sich heraus (S. 137). Das Team bleibt voll eigenverantwortlich (S. 138), auch kaufmännisch (S. 418, 422).
- **Kein Team:** Einheit und Cluster sind selbst Teams (S. 362). Für die Kette sagt das Buch das nicht. Das Buch beschreibt für sie keinen Product Owner, keinen Agility Master, keinen eigenen Takt und kein eigenes Budget.
- **Quer zur Einheit:** Die Zugehörigkeit eines Teams zu einer Einheit soll keine Rolle spielen (S. 136). Alle Teams einer Kette in eine Einheit zu bündeln, gelang wegen der Komplexität nicht (S. 136, 173).
- **Getrennt von Prozessen:** Prozesse und Ketten sind oft verknüpft, das Buch führt sie aber bewusst getrennt (S. 257).

## Zwei Formen und drei Typen

| Form | Was sie ausmacht | Buch |
|---|---|---|
| **Moderierte Kette** | Die Teams arbeiten zusammen, brauchen dafür aber meist die Aggregationsteams, die das Gespräch anleiten. | – |
| **Kette in Eigenregie** | Die Teams optimieren ihre Leistungsbeziehungen selbst und steigern den Wert der Leistung, nicht nur die Leistung. Der Übergang ist fließend. | S. 419–421 |

Später kommen Auftraggeber und Schnittstellenpartner dazu (S. 421).

Teams ordnet das Buch beispielhaft nach Typen (S. 423 f.):

| Typ | Leistungsbeziehungen | Kommunikation | Produktion |
|---|---|---|---|
| A | wenige | in der Regel ein Teammitglied | jedes Modell |
| B | viele | mehr als ein Teammitglied | braucht Standardisierung, vorgefertigte Werkzeuge |
| C | nahezu unbegrenzt | kein Direktkontakt, Informationsplattform und Bestellkatalog | standardisierte Produkte |

Empfehlung des Buchs: überwiegend A, das von Lösungen des Typs C profitiert, B möglichst vermeiden (S. 424). **Schmerzgrenze:** höchstens drei Ketten je Team, darüber braucht es ein anderes Produktionsmodell (S. 139). S. 246 berichtet dagegen zwei bis zehn Ketten je Team im Schnitt. Die Grenze ist ein Erfahrungswert, die beiden Angaben passen nicht ganz zusammen. Bei Plattformen: `plattformen-bilden.md`.

## Entstehung

- Eine Kette soll aus dem Bedarf der beteiligten Teams wachsen und nicht angeordnet werden. Die moderierte Kette kommt allerdings meist erst in Gang, wenn jemand sie anstößt und eng begleitet; das übernimmt das Aggregationsteam.
- Wer dazugehört, ergibt sich aus den Anforderungen des Auftrags (S. 415). Das ändert sich laufend (S. 415, 173).
- Voraussetzungen: gemeinsames Commitment auf die Leistung, Reife für ein Backlog mit Aufgaben aus mehreren Richtungen (S. 137); für die Kette in Eigenregie Reife der Teams, Einhaltung des taktischen Rahmens, wirtschaftliche Tragfähigkeit, passende Werkzeuge (S. 420 f.).
- Der Aufbau braucht Zeit und mehrere Iterationen (S. 417).

## Rollen

| Rolle | Aufgabe | Buch |
|---|---|---|
| **Ansprechpartner** | von den Teams gewählt, vertritt die Leistung fachlich gegenüber dem Auftraggeber, moderiert Zusammenarbeit und Abhängigkeiten, handelt im Auftrag der Teams auch zu Budget und Verfügbarkeit | S. 137 f., 416 |
| **Teamvertreter** | je Team für Abstimmung und Koordination in der Kette | S. 138 |
| **Aggregationsteam** | stößt an, setzt Impulse, arbeitet am System der Ketten, entlastet, übernimmt keine Verantwortung; mit steigender Reife passiver | S. 137, 139, 416, 418 |
| **Team** | entscheidet auch im Konflikt selbst; der Ansprechpartner bindet die Unterstützungsstruktur nur wegen ihres breiteren Blicks ein | S. 138 |

## Das Regelwerk der Kette

Die Teams brauchen ein vereinbartes Regelwerk, und Prämissen je Auftrag werden gemeinsam festgelegt, jedes Team sagt zu. Eine Zusage ist einforderbar (S. 417). Das Buch gibt dazu Fragen vor, keine Antworten (Tabelle 16.1, S. 417 f.). Vorlage: `../templates/wertschoepfungskette.md`.

1. **Prämissen:** ein Ansprechpartner; so viel Leistung wie möglich, so viel Kommunikation wie nötig; kaufmännische Verantwortung beim Team.
2. **Struktur und Funktionsweise:** Wer vertritt die Teams beim Auftraggeber? Welche Aufgaben und welchen Handlungsrahmen hat der Vertreter? Wie ist der Arbeitsmodus untereinander? Wie der Modus der Weiterentwicklung? Wie funktioniert die übergreifende kaufmännische Steuerung und Aufteilung?
3. **Entscheidungen:** Anforderungen und Änderungen einbringen, Abnahme, gemeinsame Priorisierung, konkurrierende Aufträge, geänderte Terminzusagen, Eskalation.
4. **Vertreter:** Koordination mit dem Auftraggeber, Unterstützung der Teams, fachlicher Tiefgang.
5. **Aggregationsteams:** wie sie entlasten, ohne Verantwortung zu übernehmen, und in welchen Abständen sie am System arbeiten.

## Takt, Messung, Steuerung

- **Kein eigener Takt:** Jedes Team behält seinen Modus (S. 138), Zyklen dürfen sich unterscheiden (S. 417). In der Aufbauphase kommen die Vertreter in kurzen Iterationen zusammen, später gibt es regelmäßige Retrospektiven je Auftrag (S. 417).
- **Messen:** Die Werkzeuge geben den Teams kaufmännische Transparenz und zeigen die Leistungsbeziehungen (S. 421). Einzige genannte Beispielkennzahl: Durchlaufzeiten (S. 421).
- **Steuern:** Solange Budgets und Maßnahmen nur über die Aggregationsstrukturen liefen, traten die Ketten in den Hintergrund (S. 425). Erst eine Unternehmenssteuerung nach Wertschöpfungen brachte das Ergebnis (S. 425), und das Buch führt sie nicht aus. Die Gesamtsteuerung nennt es im Ausblick noch ungelöst (S. 246).

## Warnungen aus dem Buch

- Zusammenarbeit über Teams kostet Aufwand und Vorlaufzeit (S. 136, 173). Schon ab drei Teams wird die Abstimmung sehr komplex (S. 417).
- Teams optimieren zuerst lokal und ihren eigenen Geschäftsfall (S. 174, 233). Selbstoptimierung passiert selten von allein (S. 415).
- Wöchentliche Runden in den Aggregationsstrukturen nahmen den Teams die Zeit, die Ketten entstanden erst nach dem Zurückfahren (S. 424).
- Ketten stellen sehr hohe Anforderungen und setzen Reife voraus (S. 151, 177).
- Überzogene Zusagen sind auch mit Unterstützung nicht ohne Weiteres lösbar (S. 420).

## Bei Agenten (*Vorschlag*)

| Baustein | Vorschlag |
|---|---|
| Eintrag | Jede Kette ist ein Eintrag in der Prozess-Plattform P13 mit ID, Auftrag, Auftraggeber, Ansprechpartner, Teams, Regelwerk. Die Einträge sind Laufzeit, nicht Gerüst (`../bootstrap/repo-inhalt-und-sicherung.md`). |
| Anstoß | Der Agility Master einer Einheit sieht wiederkehrende Abhängigkeiten über Teams in den Codes und schlägt die Kette vor, wie im Buch das Aggregationsteam. Reife Teams legen sie selbst an. |
| Ansprechpartner | Die Teams bestimmen einen PO-Agenten. Gegenüber einem externen Auftraggeber bleibt jeder Kontakt L2 (Frage N9, Antwort Gruender). |
| Regelwerk | Fragen aus Tabelle 16.1 beantwortet die Kette in der Vorlage, bevor gearbeitet wird. Zusagen laufen über Codes der Extension. |
| Messung | Durchlaufzeit und Tokenkosten je Kette. Die Buchungsplattform P12 bucht jeden Aufwand auf User Story und Ketten-ID. So entstehen Kosten je Ergebnis über Einheiten hinweg (Kennzahl `durchlauf_je_kette`). |
| Prüfung | Über drei Ketten je Team meldet P13 eine Warnung an den Agility Master. |
| Konflikt | Die Teams lösen ihn; Tandems moderieren. Kommen zwei Einheiten nicht zusammen, entscheiden Gruender und das Sparring (**Richtung Gruender**, N10). |

## Gegenposition

- **Prozess und Kette:** Gruender führt Kette und Prozess in einer Plattform zusammen. Das Buch trennt sie bewusst, nennt dafür aber keinen Grund (S. 257). Unsere Lesart: Ketten ändern sich laufend (S. 173, 415), Prozesse sind festgelegte Schrittfolgen. *Vorschlag:* Beide liegen in P13, aber als getrennte Einträge.
- **Von selbst entstehen:** Eine angeordnete Kette trägt nicht den Willen der Teams, die sie ausfüllen sollen. Agenten haben aber keinen eigenen Antrieb zur Verbesserung. Ob sie je in Eigenregie arbeiten, ist ungetestet; es könnte bei der moderierten Kette bleiben.
- **Beziehungsebene:** Im Buch kam der Produktivitätsgewinn nicht aus schnellerem Arbeiten, sondern aus besseren Entscheidungen durch mehr Information und Beziehung (S. 234). Agenten haben keine Beziehung im Sinne des Buchs, der Effekt ist also nicht übertragbar belegt.

## Was das Buch nicht sagt

Kein Gründungsakt, kein laufendes Register (nur eine lückenhafte Übersicht, S. 246), kein Auflösungsverfahren, keine Abnahme für eine Kette; kein Rollentitel außer Ansprechpartner und Vertreter; kein Entscheidungsverfahren zwischen den Teams; kein Kennzahlensatz; kein ausdrückliches Kettenbudget; die kaufmännische Aufteilung nur als Frage (S. 418), und ob die Steuerung nach Wertschöpfungen ein Kettenbudget einschließt, bleibt offen (S. 425); kein Fallback, wenn der Konfliktmodus versagt (S. 138: nach Angabe des Buchs nie eingetreten). Die Begriffe Wertstrom und Value Stream kommen im Buch nicht vor, das ist Gruenders Wort.
