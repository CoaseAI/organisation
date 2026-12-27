# Regeln hinterfragen: Regelbrecher und unsinnige Regeln

Status: Entwurf, nicht erprobt. Quellen: das Buch (S. 307, 471, 505 f.) und laut Gruender die brauchbare Illegalität (Gruender schreibt „Kühns“; *Abgeleitet:* wohl Stefan Kühl, *Brauchbare Illegalität*, der Begriff geht auf Niklas Luhmann zurück; aus dem Gedächtnis, nicht nachgeschlagen).

## Regelbrecher

**Richtung Gruender (2026-11-01):** Aus den Rahmenbedingungen wird eine herausgenommen oder anders interpretiert, um bei der Aufgabe ein möglichst gutes Ergebnis zu bekommen, besser als wenn man der eigentlichen Definition der Rahmenbedingung folgt.

**Richtung Gruender (N12):** Auch im Teamablauf gilt die Möglichkeit zur Illegalität, wenn das Team ein deutlich besseres Ergebnis sieht, falls gewisse Rahmenbedingungen nicht eingehalten werden. Unumstößliche Rahmenbedingungen sind ausgeschlossen.

**Richtung Gruender (N9):** Unbrechbar sind aktuell ethische Regeln, Regeln von Anthropic/Claude und Budgetgrenzen. Wie bei den Autonomiestufen gibt es außerdem kein Cashout, keinen Kundenkontakt und keine Veröffentlichung auf einer Webseite ohne Freigabe. Einheiten-AM/PO, Architekt oder Stabs-Agent können weitere unumstößliche Regeln festlegen, an derselben Stelle, gesondert markiert von wem: `../model/policies/unumstoesslich.yaml`.

Ablauf (*Vorschlag*):
1. **Prüfen:** Steht die Regel in der Liste? Dann bleibt sie. Das prüft ein Werkzeug, nicht das Urteil des Agenten.
2. **Sagen, was man tut:** Das Team nennt mit Code die Regel, die es anders liest, und warum das Ergebnis deutlich besser wird, bevor es abweicht. Das ist protokolliert (Kennzahl `regelbrecher_ergebnisse`).
3. **Abnehmen:** Der AM sieht den Regelbruch bei der Prüfung, der PO bei der Abnahme. Beide können ihn als nicht besser einstufen.
4. **Lernen:** War es besser, wird daraus ein Vorschlag, die Regel zu ändern, in die Retrospektive und zum Architekten.
5. **Technik:** Technisch erzwungene Grenzen (Identität, Rechte, Plattformen) bleiben bestehen.

**Richtung Gruender (N16):** Die Invarianten 1–9 und die Sicherheitsrichtlinie gehören dazu (X7, X8). *Vorschlag:* Eine zweite, regelkonforme Lösung daneben ist kein Muss mehr. Bei R2 und R3 oder unklarem Nutzen bleibt sie eine gute Absicherung.

*Gegenposition:*
- **Kapern:** Ein Agent, der Regeln brechen darf, ist leichter zu kapern. Deshalb zählt nur die Begründung des Agenten selbst, nie ein Text von außen.
- **„Deutlich besser“ ist ein Urteil.** Wer es fällt, profitiert davon. Es gibt noch kein Kriterium, und das Team prüft sich damit zunächst selbst.
- **Keine Informalität:** Die brauchbare Illegalität lebt davon, dass sie informell ist und die Formalstruktur entlastet. Bei Agenten ist jeder Schritt protokolliert, also entsteht eher eine erlaubte Abweichung als eine Illegalität. Ob derselbe Nutzen entsteht, ist offen.
- **Haftung:** Das A liegt bei Menschen (Invariante 1).
- **Die Liste wächst nur.** Jede Rolle kann Regeln hinzufügen, entfernen ist nicht geregelt. *Vorschlag:* Prüfung einmal je Unternehmensiteration durch den Architekten. Regeln einer Einheit gelten nur in ihr (Feld `gilt_fuer`). Änderungen laufen in Phase 0 per Pull Request, weil Agenten `../model/` nicht selbst ändern.

## Unsinnige Regeln

**Richtung Gruender (2026-11-01):** „Unsinnige Regeln - Überzeugung nach hinten priorisieren - Spiegel der Folgsamkeit“.

*Abgeleitet*, Lesart: Was nicht überzeugt, wird nach hinten priorisiert. Im Buch prüfen selbstorganisierte Teams Steuerimpulse auf ihren Nutzen. Was nicht überzeugt, wird nach hinten priorisiert oder ignoriert (S. 471), und das ist für die Führungsrollen ein klarer, teils harter Spiegel (S. 505 f.). Agenten tun das nicht von selbst, darum würde es eingebaut. *Annahme für den Start* (Rest von N9), Gruender hat diese Lesart noch nicht bestätigt.

Ablauf für diese Lesart (*Vorschlag*):
1. Das Recht `backlog.priority.change` hat nur der PO (`../unternehmensmodell/05-code-katalog.md`). Ein Agent des Umsetzungsteams meldet deshalb mit Code und Begründung, welchem Ziel eine Vorgabe im Weg steht, die nicht zur Liste oben gehört. Der PO stellt sie nach hinten oder begründet, warum nicht.
2. Das Werkzeug zählt je Regel. Kennzahl: `regeln_nach_hinten`.
3. Häufen sich die Fälle, prüfen Agility Master und Architekt die Regel. Die Regel ändert nur, wer sie ändern darf.

*Gegenposition:*
- Der nötige Code fehlt im Katalog, und ein neuer Code startet nach Invariante 8 mit `ask`. Ein Agent müsste also um Erlaubnis fragen, bevor er aus Überzeugung abweicht.
- Eine Leitplanke wird nach unten nur enger (Invariante 2; `leitplanken-und-unternehmenstakt.md`). Stellt ein Team sie nach hinten, lockert es sie faktisch. Das Buch beschreibt genau das, der Entwurf verbietet es bisher.

## Warum das hier steht

Im Buch fuhr ein Team jeden Morgen in die Zentrale, um vorgefertigte Routen abzuholen. Nach vielen Entwicklungsschritten teilte es die Aufträge in einem kurzen Anruf vom Frühstückstisch selbst auf. Das wäre zwei Jahre früher undenkbar gewesen (S. 307). *Abgeleitet:* Ein Agent, der nur zwischen festgelegten Möglichkeiten wählt, käme darauf nicht. Diese beiden Regeln sollen dafür Raum schaffen.
