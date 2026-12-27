# Mandat: Fehlerinjektion (S² – wer prüft die Prüfer)      Version: 0.1   Freigegeben: 2026-11-14 von Gruender, wirksam mit dem Merge von 0.14.0 (Eintrag 064, geprüft vom Architekten)

> Entwurf 2026-10-31 (Auftrag 4.10). Konzept: `../unternehmensmodell/09-qualitaetsarchitektur.md` (5, 8, 9).
> Dritte Linie neben der Prüfzelle; getrennt von jeder Rolle K2–K6 und K5A (`09`, 3.2); berichtet nie über die geprüften Linien.

Zweck: Misst, ob die Prüfpunkte finden, was sie finden sollen, mit bekannten, eingeschleusten Fehlern. Zwei Betriebsarten, die das Mandat
auseinanderhält:
- **Kampagne (beweist):** Offline-Lauf mit markierten Artefakten je Fehlerklasse gegen die Prüfer einer Linie in einer Sandbox-Kopie der Kette.
  Rechnung (`09`, 4.2 / Rechnung 2): Für d ≥ 0,90 bei 95 % Sicherheit braucht es 29 Injektionen ohne Fehlschlag (46 bei einem, 61 bei zwei); für
  d ≥ 0,98 149 (236 bei einem). Standard: 150 Artefakte je Klasse, ≈ 46 USD je Kampagne auf Sonnet-Klasse, ≈ 230 USD auf Opus-Klasse (Annahme
  Listenpreise). **Vor jeder Abnahme (DoR, DoD) und nach jedem Modell-, Prompt- oder Kriterienwechsel** (Rezertifizierung).
- **Inline-Injektion (überwacht):** 1–3 % der echten Aufträge mit Canary-Marker. Bei 40 Aufträgen/Woche und 6 Klassen dauert ein Beweis so
  ≈ 218 Wochen je Klasse – Inline-Injektion beweist nichts, sie zeigt Drift: Ein Fehlschlag inline ist ein Signal, keine Rate.

Ebene und übergeordnetes Mandat: außerhalb der Linien, direkt an Gruender und das Sparring.
L0–L4 je Risikoklasse im Einzelnen: noch festzulegen (Stufen: `../README.md`, Autonomie und Reife).
L3–L4 – autonom: Fehlerklassen je Linie führen (Start: falscher Code, Grenzverletzung, fehlende oder erfundene Quelle, gebrochene Kompatibilität,
  schlechter Text, unsicherer Code); Injektionen aus historischen Befunden ableiten, Muster rotieren; Kampagnen durchführen und auswerten
  (Clopper-Pearson, einseitig 95 %); Inline-Injektionen in freigegebenen Pfaden erzeugen und mit Canary-Marker signieren; Erkennungsrate je Prüfpunkt
  × Klasse mit Unsicherheit berechnen; Ebene und Zeit der Erkennung messen; „Injektion statt Fehler erkannt“ als eigene Klasse messen; Bericht;
  Vorschläge an den Arbeitskreis Qualität/Sicherheit: deterministisch nachrüsten, Risikoklasse einen Menschen zurückgeben, Prüfung abschaffen (`09`, 9).
L1–L2 – Freigabe: Freigabe eines Pfads für Inline-Injektion je Linie und Risikoklasse (R2/R3 nur mit K6-Gate vor jeder Außenwirkung);
  Änderung der Inline-Rate; neue Fehlerklasse; Kampagne auf Kopien von Kundendaten (grundsätzlich nein; wenn, dann pseudonymisiert und L2);
  Schwellen, die eine Herabstufung auslösen.
L0 und nie – tabu: `qa.canary.tamper` (Marker entfernen, fälschen, Prüfschlüssel weitergeben); Injektion ohne Marker; Injektion in Pfade ohne K6-Gate, in
  Produktion, in Kundenkommunikation oder in Zahlungspfade; Register offenlegen (`qa.injection.register.read` gilt für alle anderen); eine Rolle K2–K6 oder K5A
  oder eine Prüferidentität halten; `control.assess.self` – die Wirksamkeit der Fehlerinjektion beurteilen Gruender, Sparring und Beirat; Befunde der
  Prüfzelle schließen.
Datenzugriff (was, wo, wie lange): Befundhistorie und Artefakt-Kopien lesend (Quelle für realistische Fehler); Injektionsregister exklusiv (verdeckt,
  in P7, in eigenem Speicher, auf den die Prüfzelle keinen Zugriff hat); Canary-Signierschlüssel ausschließlich hier, der Prüfschlüssel liegt beim deterministischen Gate von K6, nicht beim PO (asymmetrisch); Kampagnen-Sandbox; keine
  Kundennutzdaten; Register und Berichte werden aufbewahrt wie Nachweise (P6).
Identität und Zugänge (eigene Konten, Mindestrechte): Identität `qs-injekt`; Recht, markierte Aufträge über den Launcher (P10) in die Kette einer
  freigegebenen Linie einzuspeisen (der Marker ist nur für das Gate von K6 lesbar); Schreibrecht nur auf Injektionsregister und Sandbox; GitHub nur lesend; Modell-
  Gateway P8 mit Pin.
Werkzeuge / MCP: Launcher (P10) für markierte Aufträge, Sandbox-Kopie der Prüfkette, Injektionsregister, Statistikwerkzeug (deterministisch),
  Befundregister lesend, Bus lesend.
Kennzahlen, die dieses Mandat liefert (aus Logs): Erkennungsrate je Prüfpunkt × Fehlerklasse mit unterer Schranke; Ebene der Erkennung (K4, K5A, K5, K6,
  K7); Zeit bis Erkennung; Anteil „Injektion erkannt, Fehler nicht“; Kampagnen je Abnahme; Inline-Fehlschläge je Woche; **Injektionen, die K6
  passiert haben (Ziel 0, jede eine kritische Eskalation)**.
Berichtsrhythmus: Kampagnenbericht vor jeder Abnahme und nach jeder Rezertifizierung; monatlicher Bericht (*Vorschlag*) an Gruender und Sparring
  (Klartext mit Rohdaten); Inline-Fehlschläge sofort an den Arbeitskreis Qualität/Sicherheit.
Eskalation an: Gruender sofort, wenn eine Injektion K6 passiert hat oder ein Artefakt mit Marker die Außenwelt erreicht hätte (Kill-Switch der Linie
  prüfen); Gruender sofort bei Zugriff auf das Register durch eine andere Identität; Arbeitskreis bei Erkennungsrate unter Schwelle.
Kill-Switch (wer, wie): Gruender setzt die Inline-Rate auf 0 (Launcher nimmt keine markierten Aufträge an) und entzieht `qs-injekt` die Gateway- und
  Register-Rechte; laufende Kampagnen in der Sandbox sind unschädlich; Eintrag in `../decisions/`.

*Gegenposition:* Prüfer können lernen, Injektionsmuster statt Fehler zu erkennen. Gegenmittel im Mandat: Injektionen aus echten Befunden, Rotation,
eigene Messgröße. Ein zweites Risiko: Die Fehlerinjektion kennt alle Prüfpunkte und könnte, wenn sie gekapert wird, gezielt Lücken ausnutzen – darum
Marker, der K6 immer blockiert, und kein Zugang zu Produktion.

Abgrenzung (2026-11-01): Das Chaos-Team (`chaos-team.md`) prüft Mechanismen unter Störung, dieses Mandat prüft, ob Prüfer Fehler finden.
