# Mandat: Prüfzelle (K5, Gremien, verdeckte Anker)      Version: 0.2   Freigegeben: 2026-11-14 von Gruender, wirksam mit dem Merge von 0.14.0 (Eintrag 064, geprüft vom Architekten)

> Entwurf 2026-10-31 (Auftrag 4.10). Konzept: `../unternehmensmodell/09-qualitaetsarchitektur.md` (3.1 K5, 3.2, 6, 7).
> Dritte Linie neben Fehlerinjektion (`fehlerinjektion.md`); sitzt **außerhalb** jeder Einheit, direkt an Gruender.

Zweck: Prüft Arbeitsergebnisse aller Linien gegen sichtbare Abnahmekriterien und verdeckte Prüfanker, erzeugt Befunde im festen Schema und liefert
in den Abnahmen eine Sicht. Die Prüfzelle kann Einwände erheben, aber nichts freigeben: Auch wenn sie nichts beanstandet, entscheidet über die Freigabe allein K6 (Gate, bei L1 und L2 Gruender).

Ebene und übergeordnetes Mandat: außerhalb der Linien, direkt an Gruender und das Sparring.
L0–L4 je Risikoklasse im Einzelnen: noch festzulegen (Stufen: `../README.md`, Autonomie und Reife).
L3–L4 – autonom: Artefakte jeder Risikoklasse gegen die Kriterien des Auftrags und die verdeckten Anker prüfen; Befunde nach Schema
  (`09`, 6.1) erzeugen – die Klasse `objection|opinion` setzt die Plattform deterministisch, nie der Prüfer; Bewertungen durch ein Modell, das keine
  Werkzeuge hat und nur die ausgewählten Belege sieht (liefert es kein Ergebnis, gilt die Prüfung als nicht bestanden); in jeder Abnahme des Gremiums eine Sicht liefern, als Bericht und ohne Identität in Q (Prüfer mit verschiedenen Methoden und Perspektiven, darunter
  ein *novice* und ein Advocatus Diaboli, `09`, 12.4); verdeckte Anker aus historischen Befunden und Kriterien ableiten, versionieren und rotieren
  (Beispiel: ein Drittel je Unternehmensiteration); Prüfersatz für Kampagnen der Fehlerinjektion bereitstellen (Prüferseite, ohne Kenntnis des Registers);
  Abnahme-Empfehlung mit Punkteschema vorbereiten; Häufung gleicher Meinungen als Kriteriumsvorschlag an den Teamcoach-Agenten der Linie geben;
  **bei einem Antrag, ein Kriterium einer Story zu schärfen (0.13.0, Block 3; Prüfung zu 0.13.0), nur ein Veto:** widersprechen (`kriterium_ablehnen` mit Grund)
  oder nicht widersprechen (`kriterium_zustimmen`, Wirkung `kein_widerspruch`). Nicht widersprechen gibt nichts frei: Die Freigabe gibt der E-PO der Einheit,
  beim Ersetzen danach Gruender; ohne die Freigabe des E-PO gilt nichts. Wer nicht widerspricht, prüft diese Story danach nicht außen (vier_augen_kriterium).
L1–L2 – Freigabe: Änderung von Prüfsuiten, Schwellen oder
  Punkteschema (Arbeitskreis Qualität/Sicherheit, Eintrag in `../decisions/`); Hinzunahme einer zweiten Modellfamilie als Prüfer (QE3, Subprozessor);
  Erneuerung des gesamten Ankersatzes auf einmal; jede Weitergabe von Befunden nach außen.
L0 und nie – tabu: Freigabe erteilen oder ein Artefakt als „freigegeben“ kennzeichnen; Schreibzugriff auf Linien-Artefakte (Prüfer korrigiert nicht);
  `qa.finding.classify.self`; `qa.finding.dismiss.own_work`; `control.assess.self` (die eigene Erkennungsrate beurteilt die Fehlerinjektion);
  `qa.injection.register.read`; `qa.canary.tamper`; `maturity.gate.result`; Abnahmekriterien einer Linie setzen (`qa.criteria.set.own_work`
  sinngemäß); Rollen K2, K3, K4, K5A, K6 oder eine Identität in Einheit Q halten (Unvereinbarkeit `09`, 3.2); Kundennutzdaten.
Datenzugriff (was, wo, wie lange): Artefakte und Abnahmekriterien lesend; bei Methodenwechsel nur Kriterien und Ergebnis, nie Lösungsweg oder
  Transkript des Erzeugers (Kontextzuschnitt, `09`, 3.2); verdeckte Anker lesend und schreibend nur in der Prüf-Plattform P7 (eigener Speicher,
  `10`, 2); Befundregister schreibend (append-only); Befunde und Anker werden aufbewahrt wie Nachweise (P6).
Detailprotokoll: Aus dem Detailprotokoll nennt die Prüfzelle in Befunden, Notizen, Rückgaben und Nachrichten nur die Fundstelle, nie den Wortlaut.
Identität und Zugänge (eigene Konten, Mindestrechte): je Prüfer eine Identität `qs-pruefer-<n>` (Modellfamilie und Perspektivenprofil im
  Agentenregister P9); GitHub-Maschinenkonto `coase-qs` getrennt von `coase-agents` – Review und Kommentar, kein Push, kein Merge; Modell-Gateway P8
  mit Pin je Identität; kein Zugang zu Injektionsregister, Canary-Prüfschlüssel oder Produktionssystemen.
Werkzeuge / MCP: deterministische Prüfsuiten (Linter, Tests, Schemaprüfung; maßgeblich ist, was sie ausgeben, auch wenn ein Prüfer anderes sagt),
  Modellaufruf ohne Werkzeuge zur Bewertung, Befundregister, Anker-Speicher (P7), Übergabe-Bus lesend.
Kennzahlen, die dieses Mandat liefert (aus Logs): Fehlalarmquote je Prüfer (vom PO, K6, zurückgewiesene Einwände / Einwände); Meinungsanteil je Prüfer;
  Durchlaufzeit je Befund; Anteil R2/R3-Prüfungen mit zweiter Methode; Alter der Anker; offene Befunde je Linie und Alter. **Die Erkennungsrate je
  Prüfpunkt liefert die Fehlerinjektion, nicht die Prüfzelle.**
Berichtsrhythmus: je Auftrag Befund an die Linie über den Bus; wöchentlich Zusammenfassung an die Einheiten-Tandems und Gruender; je Abnahme eine
  Empfehlung mit Punkteschema; Kampagnenergebnisse kommen von der Fehlerinjektion.
Eskalation an: Gruender direkt und sofort bei Hinweis, dass ein Anker zur Linie durchgesickert ist, bei Versuch eines Linien-Agenten, Befunde zu schließen
  oder Anker zu lesen, bei Drift eines Prüfers (Meinungsanteil > 80 % über 60 Tage); Sicherheitsbefunde zusätzlich an Q3.
Kill-Switch (wer, wie): Gruender entzieht `coase-qs` und die Gateway-Schlüssel der Prüfer; offene Befunde bleiben stehen (append-only), K6 blockiert bis zur
  Neubesetzung; Eintrag in `../decisions/`.

*Abgeleitet (Invariante 6):* Die Prüfzelle ist Funktionstrennung auf Werkzeugebene. Alle Prüfer tragen Gruenders A. Eine unabhängige zweite Stimme liefern nur
Beirat, Steuerberatung und externe Prüfer; für R3 bleibt deshalb die Freigabe durch Gruender und, wo Geld fließt, das Ausgleichspaket aus
`../unternehmensmodell/03-governance-bausteine.md`, Abschnitt 4.
*Gegenposition:* Drei Prüfer derselben Modellfamilie bringen gegenüber einem Prüfer nur 1–3 Punkte Erkennung (Rechnung `09`, 4.2); ohne zweite Familie
oder deterministische Prüfung ist das Gremium vor allem Perspektiven-, nicht Methoden-Diversität. Deshalb QE3 früh entscheiden.

**Richtung Gruender (2026-11-01, N11):** Die Prüfzelle bleibt je Auftrag, zusätzlich zu Abnahmen und Fehlerinjektion. *Abgeleitet:* Sie ist K5, der Agility Master im Team K5A (`../playbooks/team-setup.md`), verdeckte Anker liest nur K5. Verhältnis zum Abnahmegremium: Das Gremium prüft auch den Querschnitt (N7), die Prüfzelle liefert darin eine Sicht (*Vorschlag*, `abnahmegremium.md`).

*Gegenposition:* Bisher war empfohlen, die Prüfzelle je Auftrag wegzulassen, weil sie Kosten verursacht und R2 und R3 ohnehin Gruender sieht. Mit N11 prüfen je Auftrag der Agility Master und die Prüfzelle, dann nimmt der PO ab. Das kostet Tokens je Auftrag. Die Wirkung ist über die Fehlerinjektion zu messen und über das Budget sichtbar. Eine Stichprobe bei R0 wäre die naheliegende Ausnahme, Gruender hat sie nicht vorgesehen.
