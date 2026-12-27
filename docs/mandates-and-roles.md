# Mandate und Rollen

Diese Seite erklärt, wer in der Organisation was tut. Sie ist eine Lesehilfe. Verbindlich sind die Mandate unter `mandates/` und das Modell unter `model/`.

## Grundbegriffe

- **Rolle:** die Vorlage für einen Agenten (im Modell „Blueprint“, unter `model/blueprints/`). Sie legt fest, wozu es den Agenten gibt und was er darf.
- **Mandat:** der schriftliche Auftrag eines Agenten oder Teams (unter `mandates/`): was er allein darf, was eine Freigabe braucht, was tabu ist.
- **Autonom, Freigabe, tabu:** Autonom heißt, der Agent handelt selbst. Freigabe heißt, ein Mensch entscheidet. Tabu heißt, der Agent tut es nicht.
- **Gründer:** der Mensch, der die Organisation führt und die Mandate freigibt. Neben ihm steht eine zweite menschliche Instanz als Gegenpol, das „Sparring“.

Ein Mandat gibt für sich keine Rechte: Rechte kommen aus Rolle und Werkzeugprofil. Nach unten wird ein Mandat nur enger. Kein Agent trägt die
Letztverantwortung, sie liegt bei Menschen.

## Aufbau

Die Organisation besteht aus Einheiten, eine Einheit aus Teams, ein Team aus Agenten. Ein Team hat immer einen Product Owner (PO), einen Agility Master (AM)
und ein Umsetzungsteam mit höchstens sieben Agenten. Eine Einheit hat ein Tandem aus Einheiten-PO und Einheiten-AM. Darüber stehen die Menschen.

Der PO gibt das Was vor und nimmt ab. Das Umsetzungsteam zieht sich die Aufgaben und entscheidet über das Wie. Der Agility Master prüft, ob nach den Regeln
gearbeitet wurde. Niemand prüft oder nimmt seine eigene Arbeit ab.

## Rollen im Team

### `team-po`: Product Owner eines Teams

Plant die Arbeit des Teams und setzt den Rahmen, etwa zeitlich. Er legt die Abnahmekriterien fest, bevor die Arbeit beginnt, hält Risiken nach und nimmt ein
Ergebnis inhaltlich ab, wenn es qualitätsgeprüft ist. Er setzt nicht selbst um.

### `team-teamcoach`: Agility Master eines Teams

Der Agility Master ist die Rolle für die Güte der Arbeitsweise, nicht für den Inhalt. Er ist damit der Gegenpol zum Product Owner.

- **Was er prüft:** Qualität, Prozesse, Einhaltung der Vorgaben und Sicherheit. Zum Beispiel: Wurden die einschlägigen Vorgaben vor der Arbeit gelesen?
- **Wann:** Er führt die Prüfung im Team durch, bevor ein Ergebnis zur Abnahme geht. Er darf nicht der Ersteller sein, und ein offener Einwand hält die Prüfung an.
- **Hilfe holen:** Er kann einen Spezialisten aus dem Querschnitt beauftragen, sich ein Zwischenergebnis oder Ergebnis anzusehen.
- **Lernen:** Er sichert den Risikoprozess des Teams und nimmt an der Retro teil. Lehren werden dort mit dem Ort gebucht, an dem sie wirken.
- **Autonom:** Prozess und Konsultationen prüfen, Spezialisten anfragen, Überlast melden, Korrekturen vorschlagen.
- **Braucht eine Freigabe:** eine Reifeprüfung beantragen, Teamregeln ändern, ein Risiko akzeptieren.
- **Tabu:** das Ergebnis einer Reifeprüfung setzen, Konsequenzen gegen ein Team verhängen, Kennzahlen über einzelne Mitarbeitende bilden.

## Rollen der Einheit

### `einheit-po`: Product Owner einer Einheit

Übersetzt die Ziele in Features: Er gibt das Was vor, definiert die Abnahmekriterien und nimmt die Features ab. Er priorisiert die Teams, löst
Abhängigkeiten und berichtet über die Einheit. Er greift nicht in das Wie der Teams ein.

### `einheit-teamcoach`: Agility Master einer Einheit

Ist Einheitencoach und Agility Master zugleich. Er arbeitet mit den Agility Mastern der Teams daran, dass in allen Teams Vorgaben, Qualitätsansprüche und
Normen eingehalten werden, und führt, indem er den Teams zuarbeitet.

- **Am System der Teams:** Er wertet Befunde über Teams hinweg aus, erkennt Abweichungen, achtet auf unterschiedliche Blickwinkel in den Teams und schlägt
  vor, wiederkehrende Urteile durch feste Regeln zu ersetzen.
- **Zusammen mit dem Einheiten-PO:** Beide bilden den Leitstand der Einheit und entscheiden interne Fälle innerhalb enger, vom Werkzeug geprüfter Grenzen.
- **Tabu:** das Ergebnis einer Reifeprüfung setzen, Konsequenzen verhängen, über Einzelne oder deren Gefühle urteilen.

## Weitere Rollen

### `stabs-agent`: Stabs-Agent

Referent der Geschäftsführung, also des Gründers und des Sparrings. Er entscheidet selbst nur innerhalb eines vorgegebenen Rahmens und nach vorgegebenen
Kriterien.

### `unternehmensarchitekt`: Unternehmensarchitekt

Arbeitet am System der Organisation: Modell, Rollen, Regeln und Plattformkonzepte. Er stimmt neuen Versionen der Organisation im Rahmen zu. Außerhalb des
Rahmens entscheidet der Gründer. Er steuert keine Agenten der laufenden Firma.

### `organisationsentwickler`: Umsetzung der Organisation

Setzt Änderungen an Modell, Mandaten, Plattform-Code, Bootstrap und Dokumentation um, mit Tests. Er ändert nie die laufende Firma selbst.

### `spec-autor`: Autor der Spezifikation

Schreibt und ändert Abschnitte der A2A-Erweiterung (Agent-to-Agent) gegen vorab gesetzte Abnahmekriterien.

### `referenz-implementierer`: Referenzimplementierung

Setzt die Spezifikation als Code um und testet selbst. Die eigenen Abnahmekriterien setzt er nie.

### `konformitaetspruefer`: Konformität

Baut und pflegt die Testsammlung, die Artefakte der Spezifikation nach festen Regeln prüft, und meldet Befunde.

### `plattform-entwickler`: Plattform und Sicherheit

Baut und betreibt die Plattformen, also die Skripte und Server, über die Agenten arbeiten.

### `reparatur-agent`: Fehlerbehebung

Sucht die Ursache gescheiterter Läufe der eigenen Einheit und behebt nur Kleines, je Änderungsvorschlag eine Datei.

### `scout`: Beobachtung des Umfelds

Liest Fachpresse, Normung, Regulierung und Wettbewerb und liefert Hinweise mit geprüften Quellen. Er kommuniziert nie nach außen.

### `controller`: Controlling

Plant, schätzt voraus, vergleicht Soll und Ist und rechnet ab. Er legt Berichte und Abrechnungen als Entwurf an; eine Korrektur veröffentlicht er nur mit Freigabe.

### `governance-referent`: Vorgaben und Qualitätsprozesse

Pflegt die Vorgaben und die Qualitätsprozesse der Organisation. Er entwirft sie; verbindlich wird eine Vorgabe erst mit Freigabe.

### `vertrieb-referent`: Markt und Vertrieb

Recherchiert, entwirft Inhalte und pflegt Kontakte. Alles, was nach außen geht, braucht eine Freigabe.

### `support-triage`: Sichtung von Anfragen

Ordnet Anfragen in eine feste Liste ein und entwirft Antworten aus geprüften Bausteinen. Der Text eines Kunden erreicht keinen anderen Agenten.

### `pruefer`: Prüfzelle

Prüft Ergebnisse gegen sichtbare und verdeckte Kriterien. Ein Prüfer kann mit einem Einwand stoppen, aber nichts freigeben.

### `fehlerinjektion`: Prüfung der Prüfer

Schleust markierte Fehler ein und misst, ob die Prüfstellen sie finden. Sie bewertet keine Arbeit der Linien und manipuliert keine Markierungen.

### `abnahmepruefer`: Abnahmegremium

Prüft neue Teams und Einheiten bei Gründung, Arbeitsbereitschaft und Abschluss, jeder aus einer eigenen Sicht. Das Ergebnis setzt ein Mensch.

### `chaos-agent`: Störungstests

Stört das laufende System in freigegebenen Störungsarten und prüft, ob die Schutzmechanismen greifen.

## Mandate

Jeder Abschnitt nennt, für wen das Mandat gilt, wozu es dient und seine wichtigste Grenze. Die Entwürfe unter `mandates/backup/` und `mandates/entwuerfe/`
trägt kein Agent, sie gehören nicht zur Mandatsliste.

### `mandates/team-muster.md`: Muster für jedes Team

Gilt für Teams ohne eigenes Mandat. Ein Team erbringt eine Leistung oder Teilleistung. Merge in den Hauptzweig, Auslieferung und jede Antwort an Kunden
brauchen eine Freigabe. Tabu sind unter anderem Zugriff auf Kundennutzdaten, das Verändern von Nachweisen und Zusagen zu Fristen oder Preisen.

### `mandates/einheit-a-tandem.md`: Tandem der Einheit für den Kern

Einheiten-PO und Einheiten-AM der Einheit, die Spezifikation und Referenz der A2A-Erweiterung verantwortet. Es entlastet die Teams, ohne ihnen
Verantwortung abzunehmen, und dient weiteren Einheiten als Muster. Alles, was nach außen geht oder Geld bewegt, braucht eine Freigabe.

### `mandates/einheit-o-tandem.md`: Tandem der Einheit Organisation

Verantwortet neue Versionen der Organisation als Produkt. In die laufende Firma kommt eine Version nur nach Zustimmung des Architekten und nach der Planung.
Das laufende Gerüst ändert das Tandem nie.

### `mandates/o1-organisation.md`: Team Organisation als Produkt

Setzt Änderungen an Modell, Mandatsentwürfen, Plattform-Code, Bootstrap, Tests und Dokumentation um. Tabu sind das Ändern der laufenden Firma, das
Veröffentlichen und die eigenen Abnahmekriterien.

### `mandates/stabs-agent.md`: Stabs-Agent

Führt das Mandatsregister, sammelt offene Freigaben, erstellt Berichte und koordiniert die Einheiten. Jede Änderung an einem Mandat und jede Mitteilung nach
außen braucht eine Freigabe; die einzige Ausnahme ist eng begrenzt und setzt ein vorab gegebenes Go eines Menschen voraus.

### `mandates/unternehmensarchitekt.md`: Unternehmensarchitekt

Pflegt das Soll-Modell, die Mandate, die Rollen und die Plattformkonzepte. Sein eigenes Mandat kann er nicht ändern.

### `mandates/q1-controlling.md`: Controlling und Finanzen

Belege erfassen, Rechnungen vorbereiten, Zahlungsströme voraussagen, Fristen verwalten, Planung und Abrechnung. Zahlungen auslösen und Verträge
unterschreiben sind tabu.

### `mandates/governance-team.md`: Governance

Pflegt Vorgaben und Qualitätsprozesse und misst, ob die Vorgaben wirken. Eine neue verbindliche Vorgabe braucht eine Freigabe. Die eigene Plattform prüft
das Team nicht.

### `mandates/q3-plattform.md`: Plattform und Sicherheit

Betreibt und sichert die laufenden Plattformen. Entwickelt wird in der Einheit Organisation. Geheimnisse lesen und Nachweise verändern sind tabu.

### `mandates/abnahmegremium.md`: Abnahmegremium

Prüft neue Teams, Einheiten und Strukturen zu drei Zeitpunkten und wiederholt nach einem Modellwechsel die Abschlussprüfung. Das Ergebnis setzt es nicht
selbst, und Arbeitsergebnisse korrigiert es nicht.

### `mandates/chaos-team.md`: Chaos-Team

Testet, ob die Mechanismen der Organisation unter Störung greifen. Störungen mit Außenwirkung oder an Kundendaten, Geld, Nachweisen und Sicherungen sind tabu.

### `mandates/markt-vertrieb.md`: Markt und Vertrieb

Zielkunden finden, Gespräche vorbereiten, Inhalte entwerfen, Kontakte pflegen. Jede Nachricht nach außen, jede Veröffentlichung und jede Preisaussage braucht
eine Freigabe.

### `mandates/reparatur-agent.md`: Fehlerbehebung je Einheit

Behebt kleine Fehler in Checklisten, Skills, Prompts und Skripten der eigenen Einheit. Mandate, Kriterien, Plattformen und Richtlinien fasst er nicht an.

### `mandates/pruefzelle.md`: Prüfzelle

Steht außerhalb der Linien. Sie prüft Ergebnisse aller Linien, erzeugt Befunde und kann Einwände erheben. Freigeben oder selbst korrigieren darf sie nicht.

### `mandates/fehlerinjektion.md`: Fehlerinjektion

Steht außerhalb der Linien. Sie misst mit bekannten, markierten Fehlern, ob die Prüfstellen finden, was sie finden sollen. Fehler ohne Markierung und Fehler
in der Produktion sind tabu.
