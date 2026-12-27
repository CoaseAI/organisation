# Organigramm (agentenbasiert)

Entwurf nach Gruenders Kommentaren vom 2026-11-01. Seit Bootstrap v0 lässt sich diese Struktur starten (`../bootstrap/START.md`). Im Probelauf haben davon sechs Agenten gearbeitet, nur in Einheit A und in der Prüfzelle.

```
Gruender – Product Owner der obersten Ebene, CEO / CFO / COO: Mandate, Freigaben, Kill-Switch, A
  │  Gegenpol: das Sparring (Rolle, Person nicht in diesem Repo; eigenes A, gleichberechtigt, bei Uneinigkeit entscheidet Gruender, N4, N14)
  ├─ Unternehmensarchitekt: die Organisation selbst, am System bis zum Gesamtsystem, Überblick über alle Dashboards      → Gespräch zuerst
  ├─ Stabs-Agent: Referent von Gruender und dem Sparring, zugleich Entscheider im vorgegebenen Rahmen: Planung, Reporting, Risiken, Freigabefenster, Dashboard  → Gespräch danach
  ├─ Abstraktionsebenen je nach Größe (Cluster, weitere): die Menge entscheidet
  │    ├─ Produktionseinheit A (coaseAI, zuerst, N24); B (mdOffice, seit 0.15.1, Eintrag 067; Team B1 Produktdesign zur Laufzeit) und weitere
  │    ├─ Vertriebseinheit M: Vertrieb und Marketing, auch der Webauftritt (../playbooks/webauftritt.md)
  │    ├─ Organisationseinheit O: die agentenbasierte Organisation als Produkt, Team O1; arbeitet dem Architekten zu (Eintrag 052)
  │    └─ Querschnittseinheit Q: Controlling und Finanzen, Plattformen, Governance-Team, Abnahmegremium, Chaos-Team
  │       jede Einheit = Einheiten-PO + Agility Master (Einheitencoach-Agent) + Umsetzungsteam (PO und Agility Master der Teams); das Tandem ist der Leitstand; auch mit nur einem Team (N2)
  │         └─ Teams = PO + Agility Master (Teamcoach-Agent) + Umsetzungsteam (höchstens 7 Agenten)
  └─ Unternehmensdashboard: Prüfung außerhalb der Linien (Prüfzelle je Auftrag, N11; Fehlerinjektion); Zugriff für Architekt und Stabs-Agent
       Prüfzelle: zwei Prüfer mit verschiedenem Blickwinkel, qs-pruefer-1 (ideengetrieben, neu in der Rolle) und qs-pruefer-2 (analytisch, sehr erfahren,
       seit Plattform 0.13.0, Block 2); stimmt einer einer Schärfung zu, prüft der andere die Story außen
Quer dazu: Wertschöpfungsketten aus Teams verschiedener Einheiten (`../playbooks/wertschoepfungsketten.md`)
Extern (Menschen): Anwalt, Steuerberater, Security-Reviewer, Prozess-Advisor, Beirat
```

Team-Mandat: `../mandates/team-muster.md`. Die Team-Mandate aus der ersten Fassung liegen im Backup (`../mandates/backup/`).
Der Grundstock steht in `../bootstrap/README.md`. Menschliche Mandatsinhaber kommen nach `internes Dokument` hinzu, falls Gruender das für coaseAI so will (Frage 1.7).
Verantwortlichkeiten im Produktbetrieb: Produkt-RACI im Technik-Repo `coaseAI` (Ordner `docs/raci`, Datei `raci-deployment.md`).
