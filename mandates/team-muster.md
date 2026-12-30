# Mandat: Team (Muster für Produktion, Vertrieb, Querschnitt)      Version: 0.1   Freigegeben: 2026-11-14 von Gruender, wirksam mit dem Merge von 0.14.0 (Eintrag 064, geprüft vom Architekten)

> Entwurf 2026-11-01. Ablauf: **Richtung Gruender** (N11, N12, `../playbooks/team-setup.md`). Die Rechte unten sind aus den früheren Mandaten übernommen (`internes Dokument`, `internes Dokument`) und umgemünzt, *Vorschlag*. Je Team kommen Zweck, Werkzeuge und Kennzahlen dazu.

Zweck: Ein Team erbringt eine Leistung oder Teilleistung in der Wertschöpfungskette. Es hat immer einen PO, immer einen Agility Master und ein ausgewogenes Umsetzungsteam mit höchstens sieben Agenten (**Richtung Gruender**).
Ebene und übergeordnetes Mandat: Team, unter dem Einheiten-Tandem (`einheit-a-tandem.md`).
L3–L4 – autonom:
  PO: planen und den Rahmen setzen, sichtbare Abnahmekriterien festlegen, Risiken nachhalten (**Richtung Gruender**), inhaltlich abnehmen (**Richtung Gruender**, N12).
  Umsetzungsteam: Aufgaben ziehen und zusagen, umsetzen (**Richtung Gruender**, N12); Code, Tests, Scans, Pull Requests, Runbook-Schritte ohne Änderung, Berichte; Anfragen sichten und Antwort entwerfen.
  Agility Master: Qualität, Prozesse, Einhaltung der Vorgaben und Sicherheit prüfen, gegebenenfalls einen Spezialisten aus dem Querschnitt beauftragen (**Richtung Gruender**, N12); Risikoprozess sichern (**Richtung Gruender**).
L1–L2 – Freigabe: Merge nach `main`, Deployments, Rotation, Kill-Switch, jede Änderung an Manifest oder Mandatsschema; jede Antwort an den Kunden, jede Änderung an Kundenkonfiguration, jede Kommunikation zu Incidents.
L0 und nie – tabu: Schlüssel exportieren, Belege oder Logs verändern, Testerwartungen ohne ADR ändern, Sicherheitscode durch den Security-Agenten selbst ändern; Zugriff auf Kundennutzdaten; Zusagen zu Fristen oder Preisen; das Umsetzungsteam ändert Abnahmekriterien des eigenen Auftrags nicht und legt keine Aufträge für Irreversibles selbst an (`../model/policies/unvereinbarkeiten.yaml`, UV3, UV9); alles in `../model/policies/unumstoesslich.yaml`.
L0–L4 je Risikoklasse im Einzelnen: `../unternehmensmodell/`, Abschnitt Risikoklassen, 5.
Datenzugriff (was, wo, wie lange): Artefakte des Teams, Vorgaben, Backlog; verdeckte Prüfanker nie; Kundennutzdaten nie.
Identität und Zugänge (eigene Konten, Mindestrechte): je Agent eine eigene Identität mit Mindestrechten.
Werkzeuge / MCP: Extension, P1, P4, P11, P12, P13, je Team weitere. Das Umsetzungsteam darf Subagenten und Schleifen innerhalb seines Laufs nutzen, mit denselben Rechten und Regeln (**Richtung Gruender**, 2026-11-02; `internes Dokument`).
Kennzahlen, die dieses Mandat liefert: je Team festzulegen, das Team kann ergänzen (**Richtung Gruender**, `../kpis/README.md`).
Berichtsrhythmus: in der Teamiteration; Abnahme am Ende der Einheiteniteration.
Eskalation an: Einheiten-Tandem.
Team-Retro und Stichtage (Plattform 0.16.0, T-PO und T-AM des Teams): Beide nehmen an der Team-Retro `Retro <Team> <Planung>` teil und buchen Lehren mit `lehre_buchen` (höchstens drei je Retro; das Artefakt, in dem die Lehre wirkt, ist Pflicht; Akteur und Frist). Ist der Stichtag einer eigenen, gebuchten Entscheidung fällig, prüfen sie sie mit `entscheidung_pruefen`. Die Retro je Ziel kommt dazu, sobald der Gründer sie einschaltet (`retro_kaskade.ein`), und ersetzt keine Retro je Etappe oder je Planung: Zu jedem beendeten Ziel, zu dem das Team Stories hatte, nehmen beide auch an der Retro `Retro <Team> <Z-n>` teil. Dort buchen sie Lehren mit `lehre_buchen` mit `ziel` statt `planung` und als `bezug` genau eine Kennung aus dem Paket der Retro; Höchstzahl, Artefakt, Akteur und Frist gelten wie oben.
Kill-Switch (wer, wie): Gruender entzieht die Identitäten; Eintrag in `../decisions/`.

**Möglichkeit zur Illegalität (Richtung Gruender, N12):** wenn das Team ein deutlich besseres Ergebnis sieht, falls gewisse Rahmenbedingungen nicht eingehalten werden. Unumstößliche Rahmenbedingungen sind ausgeschlossen (`../playbooks/regeln-hinterfragen.md`).
