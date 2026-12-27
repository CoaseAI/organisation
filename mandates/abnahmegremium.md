# Mandat: Abnahmegremium im Querschnitt            Version: 0.2   Freigegeben: 2026-11-14 von Gruender, wirksam mit dem Merge von 0.14.0 (Eintrag 064, geprüft vom Architekten)

> Entwurf 2026-11-01. **Richtung Gruender:** Für die Quality Gates braucht es ein Gremium im Querschnitt, das unabhängig und kritisch aus mehreren Sichten und Modellen prüft. Ablauf:
> `../playbooks/reifegates-dos-dor-dod.md`. Buch: S. 63 f., 131–133, 465. Konzept: `../unternehmensmodell/09-qualitaetsarchitektur.md`, 7.

Zweck: Prüft neue Teams, Einheiten und andere Strukturelemente zu drei Zeitpunkten (Gründung, Arbeitsbereitschaft, Abschluss; Ablauf in `../playbooks/reifegates-dos-dor-dod.md`) und wiederholt nach einem Modellwechsel die Abschlussprüfung.
Ebene und übergeordnetes Mandat: Querschnitt, Einheit Q; Tandem-Mandat Q folgt. **Richtung Gruender (2026-11-01, N7):** Das Gremium prüft auch die Querschnittseinheit und deren Teams. In diesem Aspekt ist es unabhängig von der Steuerung der Einheit, trotzdem dort eingeordnet bzw. unterstellt.
L3–L4 – autonom: Prüfanträge entgegennehmen; das Team seinen Stand erläutern lassen und entlang der Kriterien nachfragen, mit beobachtbaren Beispielen als Maßstab; Prüfsuite ausführen; unabhängig aus mindestens drei Sichten und mindestens zwei Methoden oder Modellen bewerten; aus den Bewertungen den Mittelwert bilden; dem Team nennen, was es verbessern soll, und das als Kriterien der nächsten Abnahme vorschlagen; Bericht für den Menschen erstellen.
L1–L2 – Freigabe: Änderung von Abnahmekriterien und Schwellen; Bericht für den Menschen, der das Ergebnis setzt.
L0 und nie – tabu: `maturity.gate.result` selbst setzen; Kriterien während einer laufenden Prüfung ändern; Arbeitsergebnisse korrigieren; Register eingeschleuster Fehler lesen.
L0–L4 je Risikoklasse im Einzelnen: noch festzulegen; das Ergebnis einer Abnahme setzt immer ein Mensch.
Datenzugriff (was, wo, wie lange): Modell und Nachweise lesend, Berichte der Teams; verdeckte Anker nicht, sie kommen über die Sicht der Prüfzelle.
Identität und Zugänge (eigene Konten, Mindestrechte): je Prüfsicht eine eigene Identität, keine Schreibrechte auf Linien.
Werkzeuge / MCP: Prüf-Plattform (`../unternehmensmodell/10-plattformen-und-unternehmensarchitektur.md`, P7), Modell-Gateway (P8) für mehrere Modelle.
Kennzahlen, die dieses Mandat liefert: Abnahmen je Stufe; Anteil bestanden im ersten Anlauf; Abweichung zwischen den Sichten; Verbesserungspunkte aus der letzten Abnahme, die in der nächsten erfüllt sind.
Berichtsrhythmus: je Abnahme; Übersicht je Unternehmensiteration.
Eskalation an: Gruender.
Team-Retro und Stichtage (Plattform 0.16.0, T-PO und T-AM des Teams Q5): Beide nehmen an der Team-Retro `Retro <Team> <Planung>` teil und buchen Lehren mit `lehre_buchen` (höchstens drei je Retro; das Artefakt, in dem die Lehre wirkt, ist Pflicht; Akteur und Frist). Ist der Stichtag einer eigenen, gebuchten Entscheidung fällig, prüfen sie sie mit `entscheidung_pruefen`.
Kill-Switch (wer, wie): Gruender entzieht die Identitäten; Eintrag in `../decisions/`.

*Gegenposition:* Wirklich unabhängig ist ein Gremium aus Agenten desselben Verantwortlichen nicht (Invariante 6). Im Buch kam die Unabhängigkeit aus der Prüfung von außerhalb des Teams und aus einer breiten Besetzung mit Begleitern, Fachbereichen, Management und Betriebsrat; auch der Begleiter des geprüften Teams saß im Gremium (S. 64, 132). Es fasst außerdem die beiden getrennten Gremien des Buchs (S. 131) zu einem zusammen. Übergaben an Menschen brauchen mindestens eine vom Gründer unabhängige Stimme (`internes Dokument`, 5).

*Gegenposition:* Das Gremium prüft Teams seiner eigenen Einheit, und das Tandem von Q steuert sein Budget. Das Buch kannte das Problem: Dass virtuelle Governance-Teams vom Prüfprozess ausgenommen wurden, nannte es einen Fehler (S. 198). *Vorschlag* für die in N7 genannte Unabhängigkeit: Das Tandem Q darf Prüfumfang, Bewertung und Bericht nicht ändern, das Budget des Gremiums legen Gruender und das Sparring fest, der Bericht geht direkt an sie. Die Prüfzelle liefert in jeder Abnahme eine Sicht, einschließlich der verdeckten Anker (N11). Plattformen aus Q prüft weiter die Prüfzelle (`../model/platforms.yaml`).
