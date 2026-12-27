# Governance, Vorgaben und Normen (P4, Fachgebiet qualitaet-iso)

Status: Entwurf, abgeleitet aus `../model/platforms.yaml` (P4) und `../plattformen/SCHNITTSTELLEN.md`. Zuständig: Team Q2. Das Fachgebiet `qualitaet-iso` umfasst P4, die Prozessbibliothek und `model/norms/`.

## Wann
Vor der Arbeit die einschlägigen Vorgaben suchen und lesen; Pflichten der Teams nachhalten; eine Ausnahme beantragen.

## Ablauf
1. **Suchen und lesen:** `vorgaben_suchen`, `vorgabe_lesen` mit der Story. Jede Konsultation wird je Story protokolliert; der Agility Master des Teams prüft sie (`konsultationen`).
2. **Pflichten-Ampel:** Je Vorgabe ein Risiko, eine Frist und eine Eskalation. Nicht aufschiebbare Risikostufen bleiben nicht offen.
3. **Ausnahmen:** Von einer Vorgabe darf nur abweichen, wer die Abweichung in `../model/exceptions.yaml` eingetragen hat, mit dem Tag, an dem sie endet. Für unumstößliche Regeln (`../model/policies/unumstoesslich.yaml`) gibt es das nicht.
4. **Regeln, die nicht passen:** nach `regeln-hinterfragen.md`, nie still umgehen.
5. **Normen und Prozesse:** Änderungen an `model/norms/` und der Prozessbibliothek laufen als Version von `organisation` (Planung, Linter, Zustimmung des Architekten).

## Grenzen
Maßnahmenentwürfe und Übersetzungen für Prüfende sind erlaubt, das Urteil über Konformität bleibt bei Code und Prüfzelle.
