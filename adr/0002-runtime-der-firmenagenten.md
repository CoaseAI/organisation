# ADR-0002: Runtime der Firmenagenten
Datum: 2026-09-10 · Status: vorgeschlagen (Entscheidung bis Ende Woche 2)
## Kontext
Technik-Agenten laufen in einer eigenen Entwicklungsumgebung (Technik-Runtime). Stabs-, Markt-, Finanz- und Kundenbetriebs-Agenten brauchen andere Werkzeuge (CRM, Bank lesend, Buchhaltung, Ticketsystem)
und dürfen keine Technik-Zugänge haben.
## Optionen
A) Die Technik-Runtime für alle Firmenagenten, je Agent eigene MCP-Anbindungen und eigene Identität; ein Log, ein Werkzeug.
B) Zweite Runtime für Firmenagenten (z. B. Claude-basierte Agenten mit MCP), die Technik-Runtime nur für Technik; klare Trennung, zwei Werkzeuge.
## Entscheidungskriterien
Eigene Identität je Agent möglich; Zugriffs-Log je Agent; Kill-Switch je Agent; Kosten; Wartung durch eine Person.
## Vorläufige Empfehlung
A für die ersten drei Monate (ein Werkzeug), B prüfen, sobald ein Mensch ein Team-Mandat übernimmt.
