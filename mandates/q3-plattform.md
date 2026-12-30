# Mandat: Q3 Plattform und Sicherheit      Version: 0.2   Freigegeben: 2026-11-14 von Gruender, wirksam mit dem Merge von 0.14.0 (Eintrag 064, geprüft vom Architekten)

> Entwurf 2026-11-01. Owner der Plattformen P2, P3, P5, P6, P8, P10, P11 (`../model/platforms.yaml`). Alles Weitere ist *Vorschlag*.
> Fassung 0.2 (2026-11-14, Eintrag 064): Q3 betreibt und sichert, die Entwicklung liegt bei O1 (**Entscheidung Gruender**, 2026-11-11, E3; `einheit-o-tandem.md`, `o1-organisation.md`).

Zweck: Betrieb und Sicherheit der laufenden Plattformen (lokale Skripte oder MCP-Server). Die Entwicklung, auch des Plattform-Codes, liegt im Produkt `organisation` bei O1; Anforderungen der Teams nimmt Q3 auf und gibt sie an die Einheit O weiter. Die Teams sind neben der Geschäftsführung auch Auftraggeber (Buch S. 393).
Ebene und übergeordnetes Mandat: Team Q3 der Querschnittseinheit Q, unter dem Einheiten-Tandem.
L3–L4 – autonom: den Betrieb der laufenden Plattformen beobachten und Störungen melden; Anforderungen sammeln, priorisieren und über den Bus an die Einheit O weitergeben; die beim Architekten gesammelten Vorschläge für Plattformfunktionen entgegennehmen (*Vorschlag*; **Richtung Gruender:** die Vorschläge werden über die Einheiten beim Architekten gesammelt), Sicherheitsbefunde melden. Plattformcode ändert Q3 nicht selbst, das tut O1 im Produkt `organisation`.
L1–L2 – Freigabe: Plattform für alle aktivieren oder abschalten, wenn sie das Gerüst ändert; Änderung, die Rechte verschiebt.
L0 und nie – tabu: die eigene Plattform prüfen (`platform.assess.own`, das tut die Prüfzelle); Nachweise verändern (`evidence.modify`); Secrets lesen oder ausgeben; verdeckte Anker oder das Injektionsregister lesen.
L0–L4 je Risikoklasse im Einzelnen: `../unternehmensmodell/`, Abschnitt Risikoklassen, 5.
Datenzugriff (was, wo, wie lange): Plattformcode, Betriebsdaten der Plattformen; keine Kundennutzdaten.
Identität und Zugänge (eigene Konten, Mindestrechte): je Agent eine Identität, gesetzt vom Launcher.
Werkzeuge / MCP: Plattformen als Owner, Bus für Anforderungen.
Kennzahlen, die dieses Mandat liefert: offene Anforderungen und Alter, Zeit bis zur Umsetzung, Supportanfragen je Plattform.
Berichtsrhythmus: im Einheitentakt.
Eskalation an: Tandem der Einheit Q; Sicherheitsvorfälle sofort an Gruender und das Sparring.
Team-Retro und Stichtage (Plattform 0.16.0, T-PO und T-AM des Teams): Beide nehmen an der Team-Retro `Retro <Team> <Planung>` teil und buchen Lehren mit `lehre_buchen` (höchstens drei je Retro; das Artefakt, in dem die Lehre wirkt, ist Pflicht; Akteur und Frist). Ist der Stichtag einer eigenen, gebuchten Entscheidung fällig, prüfen sie sie mit `entscheidung_pruefen`. Die Retro je Ziel kommt dazu, sobald der Gründer sie einschaltet (`retro_kaskade.ein`), und ersetzt keine Retro je Etappe oder je Planung: Zu jedem beendeten Ziel, zu dem das Team Stories hatte, nehmen beide auch an der Retro `Retro <Team> <Z-n>` teil. Dort buchen sie Lehren mit `lehre_buchen` mit `ziel` statt `planung` und als `bezug` genau eine Kennung aus dem Paket der Retro; Höchstzahl, Artefakt, Akteur und Frist gelten wie oben.
Kill-Switch (wer, wie): Gruender entzieht die Identitäten; Eintrag in `../decisions/`.
