# Kennzahlen

**Richtung Gruender (2026-11-01):** Es gibt drei Klassen (Spalte „Was“ und die Erhebung durch den Architekten). *Vorschlag:* die übrigen Einträge der Spalten „Wer erhebt“ und „Wer steuert damit“.

| Klasse | Was | Wer erhebt | Wer steuert damit |
|---|---|---|---|
| **System** | entsteht auf den einzelnen Aggregationsebenen, teilweise vom System selbst erarbeitet | Teams, Einheiten, Querschnitt, Prüfung außerhalb der Linien | die jeweilige Ebene |
| **Steuerung** | für die Steuerung des Unternehmens durch Gruender und das Sparring getroffen | Stabs-Agent | Gruender und das Sparring |
| **Organisation** | Organisationsstatus und Möglichkeiten der Weiterentwicklung | Unternehmensarchitekt | Gruender und das Sparring mit dem Architekten |

Katalog: `kennzahlen.md`. Definitionen mit Akteur: `../model/kpis.yaml`, Feld `klasse`. Kennzahlen zur Qualität: `../unternehmensmodell/09-qualitaetsarchitektur.md`, 14.

„Wer erhebt“ meint die Erhebung; der Akteur in `../model/kpis.yaml` ist, wer auf den Wert reagieren muss.

**Richtung Gruender (2026-11-01):** Teams und Einheiten können Kennzahlen ergänzen. *Vorschlag:* Sie nennen Akteur und Quelle (`09`, Q18) und führen die Kennzahl in ihrer Laufzeit. Bewährt sie sich über das Team hinaus, kommt sie per Pull Request in `../model/kpis.yaml`. Im Buch entstanden neue Kennzahlen zuerst in den Teams (S. 228, 273).

Wochenwerte als `JJJJ-WW.md` in diesem Ordner (Vorlage: `../templates/wochenbericht.md`), mit dem ersten Laufzeit-Agenten in der Laufzeit (**Richtung Gruender**, N13; `../bootstrap/repo-inhalt-und-sicherung.md`). Rohdaten in `raw/`, nicht versioniert.

Grundregeln: Werte kommen aus Logs, nie aus Schätzungen. Jede Kennzahl hat einen Akteur (`09`, Q18). Kennzahlen über Personen sieht nur die Person (Invariante 7).
