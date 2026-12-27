# Kennzahlenkatalog der Firma

Alle Werte werden wöchentlich aus Logs, CRM und Buchhaltung erzeugt (Stabs-Agent), nie geschätzt. Annahmen sind als solche markiert. Die Tabelle sind **Steuerungs-KPIs** (`README.md`). System- und Organisations-KPIs stehen in `../model/kpis.yaml` und `../unternehmensmodell/09-qualitaetsarchitektur.md`, 14.

| Bereich | Kennzahl | Quelle | Ziel Monat 6 |
|---|---|---|---|
| Markt | Discovery-Gespräche pro Woche | CRM | 3–4 |
| Markt | Pilotabsichten (LOIs) kumuliert | CRM | – |
| Markt | Warteliste (qualifizierte Kontakte) | Website | 300 |
| Markt | Antwortquote Outreach | CRM | > 20 % |
| Markt | Veröffentlichungen / Vorträge | Content-Log | 1 Beitrag/Woche, 2 Vorträge |
| Produkt | E1 lokal grün | Testlauf | Woche 1 |
| Produkt | Testlauf-Status T1–T4 (täglich) | CI | grün |
| Produkt | Offene Security-Findings (hoch) | Review | 0 |
| Pilot | Akzeptanzquote Vorschläge (Mensch unverändert) | Konnektor-Log | > 80 % |
| Pilot | Eingabequalität (Quarantänequote) | Konnektor-Log | < 20 % |
| Pilot | Zeitersparnis je Klärfall (gemessen vs. Baseline) | Wochenbericht Kunde | > 50 % |
| Pilot | Stückkosten je Transaktion (Modell, KMS, Anker) | Konnektor-Log | bekannt, sinkend |
| Pilot | Onboarding-Dauer Gegenseite | Runbook | ≤ 2 Werktage |
| Kunde | Erstantwortzeit Support | Ticketsystem | < 4 h werktags |
| Kunde | Schriftliche Zahlungsbereitschaft | Vertrag | – |
| Finanzen | Burn / Monat, Runway | Buchhaltung | – |
| Organisation | Budget je Einheit gegen Ist (Richtung Gruender, 2026-11-01) | Controlling (P1) | wöchentlich im Bericht; Eskalation, wenn das Budget der Querschnittseinheit nicht reicht (Richtung Gruender), *Vorschlag:* ebenso bei anderen Einheiten |
| Organisation | Offene Freigaben und Alter | Entscheidungslog | keine > 3 Tage |
| Organisation | Gruenders Stunden/Woche in Freigaben | Zeitlog | < 5 h |
