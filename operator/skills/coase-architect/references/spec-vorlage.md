# Vorlage für die Änderungsbeschreibung (Spec) – `specs/JJJJ-MM-TT-<thema>.md`

> Entwurf 2026-10-31. Hält fest, was entschieden ist, was verworfen wurde und was als Nächstes geschieht.
> Lesen, wenn: eine mittlere oder große Änderung ansteht.

```markdown
# Spec: <Thema>
Datum: JJJJ-MM-TT · Status: Entwurf | freigegeben (Entscheidungs-ID) · Autor: Unternehmensarchitekt · Größe: mittel | groß

## Ziel
Ein bis drei Sätze: Was soll danach anders sein, für wen, woran erkennbar.

## Kontext
Was gilt schon (Richtung Gruender mit Datum, Invarianten, Mandate, Entscheidungen), welche Lücke oder welcher Vorfall löst die Änderung aus.

## Bereits entschieden (im Gespräch mit Gruender)
1. …

## Entscheidung
Das Zielbild in Worten; betroffene Dokumente, Mandate, Plattformen, Rollen; Kennzeichnung (Richtung Gruender / Vorschlag / Abgeleitet).

## Verworfene Alternativen
| Alternative | Warum nicht |
|---|---|

## Prüfkriterien (vor dem Bau festgelegt, sichtbar)
| # | Kriterium | Nachweis (Werkzeug, nie Aussage) |
|---|---|---|
| AK-1 | … | check-links grün / Linter grün / Datei existiert / Beispiel durchläuft |

## Grenzen und Risiken
Was die Änderung nicht tut; welche Invariante oder L0-Handlung sie berührt (muss „keine“ sein oder eine Gegenposition tragen).

## Signale und Akteure
Jede neue Kennzahl, jeder neue Befund oder Alarm mit der Rolle, die handelt.

## Ausnahmen
Regel · Ausnahme · Warum · Begrenzt durch · Ablauf – oder „keine“.

## Offene Fragen für Gruender
Nummeriert, je mit empfohlener Antwort und ob umkehrbar.

## Nächster Schritt
Plan unter `plans/JJJJ-MM-TT-<thema>.md` (oder: direkt bauen, wenn mittel).
```
