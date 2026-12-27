# ADR-0001: Trennung von Technik-Repo und Firmen-Repo
Datum: 2026-09-10 · Status: akzeptiert
## Kontext
Das Technik-Repo `coaseAI` könnte Open-Core werden; Firmeninterna (Mandate, Kennzahlen, Risiken, Verträge) dürfen dort nie liegen.
Agenten sollen den Kontext sehen, den sie brauchen – und nichts darüber hinaus.
## Entscheidung
`coaseAI` enthält Produkt, Infrastruktur, Tests, Runbooks, Produkt-RACI und technische Freigaben (`ops/decisions/`).
`organisation` enthält Mandate der Firmenagenten, Firmenentscheidungen, KPIs, Playbooks, Risiken, Richtlinien, Pläne.
Der Stabs-Agent arbeitet ausschließlich im Firmen-Repo; Technik-Agenten ausschließlich im Technik-Repo.
## Konsequenzen
Zwei Entscheidungslogs (technisch/firmenweit), verknüpft über Verweise. Firmen-Repo bleibt privat.
