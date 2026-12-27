# Controlling und Aufwandsbuchung (P1, P12)

Status: Entwurf, abgeleitet aus `../model/platforms.yaml` (P1, P12) und `../plattformen/SCHNITTSTELLEN.md` (Werkzeuge je Plattform). Zuständig: Team Q1.

## Wann
Plan setzen, Soll gegen Ist lesen, Maßnahmen anlegen und nachhalten, Kosten je Ergebnis ansehen, Abrechnung.

## Ablauf
1. **Aufwand (P12, `buchung`):** Die Buchung kommt aus dem Run-Record, mit Aufgaben-ID und Ketten-ID. Von Hand wird nichts gebucht. Lesen: `aufwand_je`, `kosten_je_ergebnis`, `arbeitszeit`.
2. **Plan und Ist (P1, `controlling`):** `plan_setzen`, `soll_ist`, `forecast`. Kosten setzen (`kosten_setzen`) können nur Menschen.
3. **Maßnahmen:** Abweichung oder Lehre als Maßnahme (`massnahme_anlegen`), mit Akteur und Frist; Stand mit `massnahme_nachhalten`. Maßnahmen entstehen auch aus dem Systemblick der E-AM (`systemblick_melden`, höchstens 3 Punkte) und aus der Team-Retro (`lehre_buchen`, mit Artefakt). Eine Lehre hat höchstens 30 Tage Frist. Entscheiden können sie Akteur, Anleger, Stab und der T-PO des Teams (Ebene einheit: der E-PO): erledigt mit Beleg, verworfen mit Grund oder die Frist einmal mit Grund verlängert. Fällige Lehren zeigt `massnahmen` mit `nur_faellig` (ADR 154). An sie erinnert die Plattform den T-PO (sonst E-PO) mit höchstens einem Lauf je Tag; bleibt eine unentschieden, fragt nach 3 Tagen der Takt beim E-PO und nach weiteren 4 beim Stab nach.
4. **Abrechnung, Umlage, Kosten-Durchlauf:** nach den Anker-Regeln der Plattform (Rechnung, Buchungslogik, Plan-Ist, Fristen, Freigabestufen); Budgets über die Töpfe gehen als Freigabe an Gruender.

## Grenzen
Kommentarentwürfe und Auffälligkeiten sind Signale, keine Entscheidungen. Was Geld bewegt oder nach außen geht, braucht Freigabe (`freigabeprozess.md`).
