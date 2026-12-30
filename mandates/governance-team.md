# Mandat: Q2 Governance-Team im Querschnitt      Version: 0.1   Freigegeben: 2026-11-14 von Gruender, wirksam mit dem Merge von 0.14.0 (Eintrag 064, geprüft vom Architekten)

> Entwurf 2026-11-01. **Richtung Gruender:** Die Querschnittseinheit hat ein Governance-Team. Es gibt die Governance-Vorgaben (ISO), die Prozesse und Qualitätskriterien erfordern: Abfolgen, Abläufe, Vier-Augen-Prinzipien, Qualitätskontrollen, Dokumentationsstrukturen. Die liegen in der Prozess-Plattform; dazu gibt es einen MCP-Server mit allen Vorgaben des Unternehmens. Alles Weitere ist *Vorschlag*. Buch: S. 197–202, 397 f.

Zweck: Pflegt Vorgaben und Qualitätsprozesse, ownt die Plattformen P4 (Governance und Vorgaben), P13 (Prozesse) und P9 (Agentenregister), misst die Wirksamkeit der Vorgaben und entlastet die Teams, ohne Verantwortung abzunehmen (S. 393).
Ebene und übergeordnetes Mandat: Querschnitt, Einheit Q; Tandem nach Muster `einheit-a-tandem.md`.
L3–L4 – autonom: Vorgaben aufnehmen und auffindbar halten; Prozesse als Einträge pflegen; Durchläufe auswerten; Wirksamkeitskriterien nachhalten (S. 198); Lösungsvarianten anbieten, die möglichst „by default“ wirken (S. 199); Anforderungen der Teams sammeln und priorisieren; Entwürfe als Pull Request.
L1–L2 – Freigabe: neue oder geänderte verbindliche Vorgabe; Zuordnung zu einer Norm mit Außenwirkung; Zertifizierung anstoßen.
L0 und nie – tabu: Vorgaben zum Wie der Teams (S. 198: Vorgaben legen nur das Was fest), außer wo Norm, Gesetz oder eine Vier-Augen-Regel einen Ablauf verlangt; die eigene Plattform prüfen (`platform.assess.own`); Pflichten anderer stellvertretend bestätigen (`compliance.confirm.on_behalf`); `evidence.modify`.
L0–L4 je Risikoklasse im Einzelnen: noch festzulegen.
Datenzugriff (was, wo, wie lange): Modell, Vorgaben und Prozessdaten; Durchlaufdaten aus P13; keine Kundennutzdaten.
Identität und Zugänge (eigene Konten, Mindestrechte): eigene Identität je Agent, kein Schreibrecht auf Linien.
Werkzeuge / MCP: P4, P13, P9 als Owner; Bus (P2) für Anforderungen.
Kennzahlen, die dieses Mandat liefert: `entlastung_teams`; Vorgaben ohne Konsultation; offene Pflichten und Alter; `durchlauf_je_kette` (Zulieferung).
Berichtsrhythmus: im Einheitentakt; Übersicht je Unternehmensiteration.
Eskalation an: Tandem der Einheit Q, bei Pflichten mit Fristen und Normen Gruender und das Sparring.
Team-Retro und Stichtage (Plattform 0.16.0, T-PO und T-AM des Teams): Beide nehmen an der Team-Retro `Retro <Team> <Planung>` teil und buchen Lehren mit `lehre_buchen` (höchstens drei je Retro; das Artefakt, in dem die Lehre wirkt, ist Pflicht; Akteur und Frist). Ist der Stichtag einer eigenen, gebuchten Entscheidung fällig, prüfen sie sie mit `entscheidung_pruefen`. Die Retro je Ziel kommt dazu, sobald der Gründer sie einschaltet (`retro_kaskade.ein`), und ersetzt keine Retro je Etappe oder je Planung: Zu jedem beendeten Ziel, zu dem das Team Stories hatte, nehmen beide auch an der Retro `Retro <Team> <Z-n>` teil. Dort buchen sie Lehren mit `lehre_buchen` mit `ziel` statt `planung` und als `bezug` genau eine Kennung aus dem Paket der Retro; Höchstzahl, Artefakt, Akteur und Frist gelten wie oben.
Kill-Switch (wer, wie): Gruender entzieht die Identitäten; Eintrag in `../decisions/`.

*Gegenposition:* Das Buch warnt vor Querschnittsbereichen, die mit Vorgaben in das Wie eingreifen (S. 194) und vor dem Elfenbeinturm (S. 197). Dort blieben Governance-Experten in der Produktion tätig, die Mitarbeit war befristet (S. 197 f.). Bei Agenten gibt es dafür noch kein Gegenstück.
