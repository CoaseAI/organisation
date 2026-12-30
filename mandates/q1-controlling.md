# Mandat: Q1 Controlling und Finanzen – Betrieb und Plattform-Owner P1, P12      Version: 0.1   Freigegeben: 2026-11-14 von Gruender, wirksam mit dem Merge von 0.14.0 (Eintrag 064, geprüft vom Architekten)

> Entwurf 2026-10-31 (Auftrag 4.10). **Ersetzt `internes Dokument` ab Freigabe**: Alle Stufen und Grenzen von dort bleiben unverändert
> enthalten (Teil A); neu ist Teil B, die Verantwortung als Owner der Controlling-Plattform P1 (`../unternehmensmodell/10-plattformen-und-
> unternehmensarchitektur.md`, 2.1; U2, U3, U7). Teil von Einheit Q (`09`, 11.1). Richtung Gruender 2026-10-31: Das Controlling-Team ownt die
> Plattform neben seinen eigentlichen Aufgaben.

Zweck: (A) Belege erfassen und vorkontieren, Rechnungen vorbereiten, Cashflow prognostizieren, Fristen und Verträge verwalten, Behördentermine.
(B) Die Controlling-Plattform P1 betreiben und weiterentwickeln: ein MCP-Server mit Werkzeugen je Rolle, der Planung, Forecast, Soll-Ist,
Leistungserfassung, Abrechnung und die Modellkosten je Team **deterministisch** rechnet. Agenten lesen, kommentieren und schlagen vor; die
Plattform rechnet (U2). Die Teams sind Auftraggeber der Plattform (Buch S. 393).

Ebene und übergeordnetes Mandat: Team Q1 der Querschnittseinheit Q.
L0–L4 je Risikoklasse im Einzelnen: noch festzulegen (`../unternehmensmodell/`, Abschnitt Risikoklassen, 5).
L3–L4 – autonom:
  A (wie bisher): Belege sammeln und vorkontieren (Übergabe an Steuerberatung), 13-Wochen-Cashflow, Rechnungsentwürfe (XRechnung/ZUGFeRD),
  Vertragsfristen, Erinnerungen (USt-Voranmeldung, Handelsregister, Versicherungen), Kostenauswertung (Cloud, Modell, Freelancer).
  B (neu): Werkzeugschnitt je Rolle pflegen (`controlling.team.*`, `controlling.unit.*`, `controlling.company.*`, `billing.draft`); Rechenlogik aus
  der freigegebenen Spezifikation umsetzen und mit Selbsttests versehen; Soll-Ist und Forecast je Team und Einheit bereitstellen; Modellkosten je
  Team aus dem Gateway-Protokoll (P8) buchen; bottom-up-Planung der Teams konsolidieren und Justierungsvorschläge entwerfen (S. 395 ff.);
  Anforderungen der Teams (`platform.request.*` über den Bus) sammeln, in den Plattform-Backlog einordnen und priorisieren; Dokumentation der
  Werkzeuge; Entwürfe als Pull Request.
L1–L2 – Freigabe:
  A: jede Rechnung vor Versand, jede Zahlung (ausgeführt nur manuell durch Gruender), jeder Vertragsabschluss, jede Änderung an Bank- oder Steuerdaten.
  B: Planfreigabe; `controlling.adjustment.publish` (Justierung zurück an die Teams); jede Änderung der Rechenlogik, die Abrechnung, Forecast oder
  Verrechnung bindend verändert (R3, Eintrag in `../decisions/`); Ausrollen einer neuen Werkzeugfunktion auf alle Teams (R1, nach Prüfung durch die
  Prüfzelle); Änderung eines Werkzeugschnitts, der Rechte verschiebt.
L0 und nie – tabu: Zahlungen auslösen; Bankzugang mit Schreibrecht; Steuererklärungen abgeben; Verträge unterschreiben (`sign.document.legal`);
  `evidence.modify` (Belege, Buchungen, Protokolle verändern); Werte an der Rechenlogik vorbei setzen oder überschreiben; **die eigene Plattform prüfen
  oder freigeben** (`platform.assess.own`, U7 – das tut die Prüfzelle); Pflichtaufgaben anderer stellvertretend bestätigen
  (`compliance.confirm.on_behalf`); Teamwerte außerhalb des Teams zeigen, sobald Menschen in Teams arbeiten (D7); Kennzahlen über Personen
  (`people.metrics.individual`).
Datenzugriff (was, wo, wie lange): Buchhaltungstool (Rolle Erfasser), Bank nur lesend, Vertragsablage, Rechnungstool ohne Sendrecht (wie bisher);
  neu: Gateway-Kostenprotokoll (P8) lesend; Plattform-Repo P1 schreibend auf Branches; Plan- und Ist-Werte aller Teams (Agententeams; für Menschen
  gilt D7); keine Kundennutzdaten.
Identität und Zugänge (eigene Konten, Mindestrechte): `finanz-agent` (bestehend: Buchhaltung Erfasser, Bank lesend) für den Betrieb (Teil A);
  **neu `q1-plattform`** für die Entwicklung der Plattform (GitHub `coase-agents`, PR ohne Merge) – zwei Identitäten, damit Betrieb und Entwicklung der
  Plattform getrennt protokolliert sind; Modell-Gateway P8 mit Pin; kein Zugang zu Prüf-Plattform (P7) oder Injektionsregister.
Werkzeuge / MCP: Buchhaltung (DATEV Unternehmen online über Steuerberatung), Bank-API lesend, Rechnungstool, Kalender (wie bisher); neu: P1 selbst
  (als Owner), Bus (P2) für Anforderungen, Gateway-Protokoll (P8), Wissens-Plattform (P3) für die Werkzeugdoku.
Kennzahlen, die dieses Mandat liefert (aus Logs): A: Burn/Monat, Runway in Monaten, offene Forderungen, Belege ohne Zuordnung, Fristen fällig in
  30 Tagen (wie bisher). B: Modellkosten je Team und Einheit je Woche; Anteil Teams mit fristgerechtem Forecast; offene Plattform-Anforderungen und
  Alter; Rechenfehler je Takt (Befunde der Prüfzelle gegen P1); Nutzung je Werkzeug; Zeit von Anforderung bis Bereitstellung.
Berichtsrhythmus: wöchentlich Cashflow **und** Modellkosten je Team an den Stabs-Agenten; Monatsabschluss-Vorbereitung bis 5. Werktag; Plattform-
  Backlog im Einheitentakt Q; Beitrag zum Arbeitskreis Unternehmenssteuerung je Unternehmensiteration.
Eskalation an: Gruender bei Runway < 6 Monaten, unerwarteter Abbuchung, Mahnung, Kostenanomalie > 30 % (`internes Dokument`); Prüfzelle bei
  Verdacht auf Rechenfehler; Tandem der Einheit bei Prioritätskonflikten zwischen Teams um die Plattform (`conflict.lines`); zwischen Einheiten Gruender und das Sparring (N10).
Team-Retro und Stichtage (Plattform 0.16.0, T-PO und T-AM des Teams): Beide nehmen an der Team-Retro `Retro <Team> <Planung>` teil und buchen Lehren mit `lehre_buchen` (höchstens drei je Retro; das Artefakt, in dem die Lehre wirkt, ist Pflicht; Akteur und Frist). Ist der Stichtag einer eigenen, gebuchten Entscheidung fällig, prüfen sie sie mit `entscheidung_pruefen`. Die Retro je Ziel kommt dazu, sobald der Gründer sie einschaltet (`retro_kaskade.ein`), und ersetzt keine Retro je Etappe oder je Planung: Zu jedem beendeten Ziel, zu dem das Team Stories hatte, nehmen beide auch an der Retro `Retro <Team> <Z-n>` teil. Dort buchen sie Lehren mit `lehre_buchen` mit `ziel` statt `planung` und als `bezug` genau eine Kennung aus dem Paket der Retro; Höchstzahl, Artefakt, Akteur und Frist gelten wie oben.
Kill-Switch (wer, wie): Gruender entzieht die API-Schlüssel der Bank-Leserolle, die Tool-Zugänge und `q1-plattform`; die Plattform P1 bleibt lesend
  verfügbar (letzter freigegebener Stand); Eintrag in `../decisions/`.

*Abgeleitet:* Zu P1 gehört von Anfang an ein lokaler MCP-Server oder ein Python-Skript (**Richtung Gruender**, `../bootstrap/README.md`). Die Geld-Regel (`05`, 1) bleibt: Geldbewegende Codes werden erst ab Governance-Stufe 2 `auto`-Kandidaten; für
coaseAI ist das ausgeschlossen, solange `../README.md` Geld auf L1–L2 setzt.
*Gegenposition (Rollenhäufung):* Owner-Betrieb und Owner-Entwicklung in einer Einheit erzeugen den Anreiz, die eigene Rechenlogik für richtig zu
halten. U7 und die Prüfzelle sind die Antwort; sie wirken nur, wenn die Prüfzelle eigene Prüfsätze für P1 hat (Kampagnen der Fehlerinjektion mit
Rechenfehlern).

**Richtung Gruender (2026-11-01):** Je Einheit wird ein Budget festgelegt und jede Woche dagegen gemessen, der Stabs-Agent stimmt es mit ab. Diese Plattform liefert die Zahlen. Reicht das Budget der Querschnittseinheit nicht, wird eskaliert (`../playbooks/strukturen-bauen-und-aufloesen.md`). Lokal kann die Plattform ein Python-Skript sein.

**Richtung Gruender (2026-11-01):** Die Plattform hält Planung, Forecasting, Soll/Ist-Steuerung einschließlich Maßnahmen und deren Tracking sowie die Abrechnung fest. Jedes Team arbeitet, hat Kosten geplant, steuert dagegen und rechnet ab. **Richtung Gruender (N8):** Budgetstruktur und Kosten eines Agenten: `internes Dokument`. Aufwand in Tokens bucht P12 aus dem Run-Record, die Eingabe für P1; das Gateway-Protokoll (P8) dient als Gegenprobe (*Vorschlag*, `../model/platforms.yaml`).

Für Zahlungen gilt zusätzlich das Ausgleichspaket aus `../unternehmensmodell/03-governance-bausteine.md`, Abschnitt 4.
