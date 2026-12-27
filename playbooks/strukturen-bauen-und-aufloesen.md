# Strukturen selbst bauen und wieder auflösen

Status: Entwurf. Wann überhaupt eine gemeinsame Struktur sinnvoll ist: `plattformen-bilden.md`. Buch: S. 157 ff. (Mut zur Redundanz), S. 161 f. (Werkzeugteams), S. 398–400 (Helfer werden zum Engpass), S. 428, 443–445 (sich überflüssig machen).

## Bauen

**Richtung Gruender (2026-11-01):** Die Agenten dürfen selbst Strukturen bauen, um Doppelaufwände zu reduzieren, die zum Beispiel ein Agility Master einer Einheit über mehrere Teams erkennt. Das sind Supportstrukturen als neue Agenten oder Skills in der Querschnittseinheit oder neue Plattformen (MCP), die für alle gelten. Bei einem lokalen Unternehmen laufen MCP-Server auf dem Rechner; wo sie sich nicht einfach installieren lassen, sind es einfach Python-Skripte, die lokal ausgeführt werden, wenn Agenten die Plattform nutzen.

Ablauf (*Vorschlag*):
1. **Erkennen:** Der Einheiten-AM sieht denselben Aufwand in mehreren Teams (Befundmuster, Codes der Extension).
2. **Beauftragen:** Die Querschnittseinheit bekommt den Auftrag mit erwartetem Nutzen und Stichtag.
3. **Bauen:** am einfachsten Mittel zuerst: Skript vor Skill, Skill vor neuem Agenten.
4. **Eintragen:** im Rahmen des Budgets ohne Einzelfreigabe (**Richtung Gruender**, N17). *Abgeleitet* aus N8, N17: Mandat und Profil im Laufzeit-Register P9, gebucht auf das Budget für Weiterentwicklung. Der neue Agent bekommt nie mehr Rechte als der, der ihn gebaut hat. Bewährt sich die Struktur, schlägt der Architekt sie als Pull Request für `../model/` vor.
   **Richtung Gruender (2026-11-02):** Auch eine Supportstruktur wird nie ohne Team eingestellt. *Abgeleitet:* Ein neuer Helfer der Querschnittseinheit sitzt also in einem Team von Q.
5. **Messen:** Sinkt der Aufwand in den Teams? Wenn nicht, wird die Struktur aufgelöst.

## Budget

**Richtung Gruender (2026-11-01):** Je Einheit wird ein Budget festgelegt. Es ist Teil des Berichts, der Stabs-Agent stimmt es jede Woche mit ab, und es wird dagegen gemessen. Werden so viele Querschnittsagenten beauftragt, dass das Budget der Querschnittseinheit nicht ausreicht, wird die Entscheidung eskaliert.

*Vorschlag:* Die Zahlen liefert die Controlling-Plattform (`../unternehmensmodell/10-plattformen-und-unternehmensarchitektur.md`, 2.1), die Kennzahl ist `budget_je_einheit`. Eskaliert wird an Gruender und das Sparring, und dasselbe gilt für jede andere Einheit, deren Budget nicht reicht.

## Gegenposition

- Im Buch wurde aus den Supportteams mit wachsender Zahl betreuter Teams ein Engpass, und statt Prozesse und Werkzeuge zu verbessern, baute man weitere Supportteams (S. 399). Das Budget ist die Bremse dagegen. Ob sie reicht, ist ungetestet, weil Helfer-Agenten sehr billig sein könnten.
- Bisher gilt: Ohne freigegebenes Mandat läuft kein Agent, und jede Mandatsänderung ist L2 (`../mandates/README.md`). Selbst gebaute Agenten stehen dazu in Spannung. **Richtung Gruender (N8):** Es gibt je Einheit zusätzlich ein Budget für Weiterentwicklung, und Budgetgrenzen sind unbrechbar (N9). **Richtung Gruender (N17):** Die Agenten werden für die Aufgaben schnell mehr Experte sein als Gruender und das Sparring. Warum sollte es im Rahmen des Budgets dann nicht gemacht werden. *Abgeleitet:* Selbst gebaute Agenten, Skills und Plattformen liegen im Laufzeit-Register (P9). Das Gerüst in `../model/` bleibt beim gemergten Pull Request, Bewährtes wandert dorthin über den Architekten. Ein neuer Agent bekommt nie mehr Rechte als der, der ihn gebaut hat.
- Das Buch fordert den Mut zur Redundanz unter Prämissen (S. 158) und nennt es ein traditionelles Managementprinzip, doppelte Aufgaben vor die Klammer zu ziehen; mit zunehmendem Umfang wirke das kontraproduktiv (S. 399). Das steht in Spannung zu „Doppelaufwände reduzieren“. *Abgeleitet:* Werkzeuge, die jede Linie selbst einsetzt (S. 161 f.), passen besser als Helfer, die Aufgaben übernehmen.

## Auflösen

**Richtung Gruender (2026-11-01):** Sich selbst auflösen ist weiterhin eine gute Regel. Wenn Einheiten-AM oder -PO oder Team-AM und -PO das Potenzial sehen, dass das Team wegoptimiert werden kann, sollten sie diesen Vorschlag einbringen, über den Stabs-Agenten.

Ablauf (*Vorschlag*): Vorschlag mit Begründung und Kosten an den Stabs-Agenten, Besprechung mit Gruender und dem Sparring, Entscheidung als Eintrag im Log. Bei Umbau eine Verbleibsliste (zu jeder bisherigen Aufgabe ihr neuer Ort oder die Streichung), Lehren in die Verbesserungsliste. Kennzahl: `aufloesungsvorschlaege`.

Das Buch fragt, ob eine Rolle den Auftrag hat, sich selbst abzuschaffen, und ob das System die Unsicherheit dabei senkt (S. 445). *Abgeleitet:* Agenten fehlt diese Unsicherheit, aber auch ein eigener Antrieb. Deshalb gehört der Auftrag ins Mandat.
