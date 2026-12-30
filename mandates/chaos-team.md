# Mandat: Chaos-Monkey-Team im Querschnitt            Version: 0.2   Freigegeben: 2026-11-14 von Gruender, wirksam mit dem Merge von 0.14.0 (Eintrag 064, geprüft vom Architekten)

> Entwurf 2026-11-01. **Richtung Gruender:** Ein Querschnittsteam bringt Störungen ins System und prüft, ob es greift bzw. ob es in den Mechanismen widerstandsfähig ist. **Richtung Gruender (N13):** im laufenden System. Es gibt an sich keine Testumgebung, die Organisation entwickelt sich schrittweise. Alles Weitere unten ist *Vorschlag*. Bezug: Definition of Done (`../playbooks/reifegates-dos-dor-dod.md`), Buch S. 122 (Resilienz; eine herbeigeführte Störung beschreibt das Buch in der Abnahme nicht).

Zweck: Testet, ob die Mechanismen des Unternehmens unter Störung greifen und widerstandsfähig sind. Abgrenzung: Die Fehlerinjektion (`fehlerinjektion.md`) prüft, ob Prüfer Fehler finden.
Ebene und übergeordnetes Mandat: Querschnitt, Einheit Q; Tandem nach Muster `einheit-a-tandem.md`.
L3–L4 – autonom: im laufenden System Störungen in einer Einheit auslösen, zum Beispiel: eine Rolle fällt aus, ein Budget wird als erschöpft gemeldet, ohne es zu verbrauchen, eine Plattform antwortet dieser Einheit falsch. Messen, was weiterläuft, was korrekt wartet und wie lange der Rückweg dauert. Bericht und Vorschläge an Architekt und betroffene Einheit.
L1–L2 – Freigabe: neue Arten von Störungen; Störungen, die mehr als eine Einheit zugleich treffen, zum Beispiel: das Modell ist nicht verfügbar, der Bus staut, Gruender ist zwei Wochen nicht erreichbar; alles, was das Störungsbudget überschreitet.
L0 und nie – tabu: Störungen mit Außenwirkung (Cashout, Kundenkontakt, Veröffentlichung, *Abgeleitet* aus N9), an Kundendaten, Geld, Nachweisen oder Backups; das Budget einer Einheit über ihre Grenze treiben (N9); Mechanismen selbst reparieren oder abschalten; das Ergebnis einer Abnahme setzen.
L0–L4 je Risikoklasse im Einzelnen: noch festzulegen.
Datenzugriff (was, wo, wie lange): Modell und Kennzahlen lesend; schreibend nur über die freigegebenen Störungsarten.
Identität und Zugänge (eigene Konten, Mindestrechte): eigene Identität, Rechte nur für die freigegebenen Störungsarten, jede Störung mit Marke im Log.
Werkzeuge / MCP: Kill-Switch je Störung, Bericht je Testreihe, Störungsbudget in P1.
Kennzahlen, die dieses Mandat liefert: `chaos_mechanismen_bestanden`, also der Anteil der Mechanismen, die unter Störung gegriffen haben; Dauer bis zur Rückkehr; Fälle, in denen etwas still weiterlief, das hätte warten müssen.
Berichtsrhythmus: je Testreihe; Übersicht je Unternehmensiteration.
Eskalation an: Tandem der Einheit Q, bei L2 und jedem Vorfall Gruender und das Sparring.
Team-Retro und Stichtage (Plattform 0.16.0, T-PO und T-AM des Teams): Beide nehmen an der Team-Retro `Retro <Team> <Planung>` teil und buchen Lehren mit `lehre_buchen` (höchstens drei je Retro; das Artefakt, in dem die Lehre wirkt, ist Pflicht; Akteur und Frist). Ist der Stichtag einer eigenen, gebuchten Entscheidung fällig, prüfen sie sie mit `entscheidung_pruefen`. Die Retro je Ziel kommt dazu, sobald der Gründer sie einschaltet (`retro_kaskade.ein`), und ersetzt keine Retro je Etappe oder je Planung: Zu jedem beendeten Ziel, zu dem das Team Stories hatte, nehmen beide auch an der Retro `Retro <Team> <Z-n>` teil. Dort buchen sie Lehren mit `lehre_buchen` mit `ziel` statt `planung` und als `bezug` genau eine Kennung aus dem Paket der Retro; Höchstzahl, Artefakt, Akteur und Frist gelten wie oben.
Kill-Switch (wer, wie): Gruender und das Tandem der Einheit Q stoppen die Testreihe; Eintrag im Log.

*Gegenposition:*
- Im laufenden System gibt es keinen Puffer. Auf einem einzelnen Rechner treffen Störungen auch echte Arbeit und echtes Budget. Das Buch beschreibt bei der Abnahme keine herbeigeführte Störung. *Vorschlag:* erst eine Störungsart zur Zeit, jede mit Kill-Switch, und vor der ersten Serie eine Sicherung im Safe State (`../bootstrap/repo-inhalt-und-sicherung.md`).
- Wer die Mechanismen im Betrieb prüft, darf nie die Prüfer täuschen, ohne dass das Log es markiert. Sonst fälscht er Erkennungsraten der Fehlerinjektion.
- Eine getrennte Probe kann der Nutzer jederzeit in einem separaten Ordner aufbauen (**Richtung Gruender**), das zählt dann aber nicht als Nachweis für das laufende System.
