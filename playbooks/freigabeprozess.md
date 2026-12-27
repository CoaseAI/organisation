# Freigabeprozess (L2)

1. Agent stellt eine Freigabeanfrage nach `templates/freigabeanfrage.md` (Was, Warum, Risiko, Rollback, Nachweis).
2. Stabs-Agent prüft Vollständigkeit, ordnet Priorität zu, legt sie ins Montags-/Freitags-/Mittagsfenster.
3. Gruender entscheidet; Entscheidung wird Eintrag in `decisions/` (Firma) bzw. `coaseAI/ops/decisions/` (Technik).
4. Der ausführende Agent verweist im Ergebnis (PR, Versand, Zahlungsvorbereitung) auf die Entscheidungs-ID. *Vorschlag:* Die Freigabe gilt nur für den benannten Inhaltsstand; jede Änderung danach ist eine neue Freigabe.
5. Ohne Entscheidungs-ID keine Ausführung – technisch erzwungen, wo möglich (GitHub-Environment, kein Sendrecht, Bank lesend).
