# Mandate der Firmenagenten

Ein Mandat je Agent oder Team. Vorlage unten. Änderungen an einem Mandat sind selbst eine L2-Entscheidung (Eintrag in `decisions/`, Zuordnung zu den zwei Logs: `decisions/README.md`).
Jedes Mandat hat eine Version und ein Datum der Freigabe durch Gruender; der Architekt prüft, Gruender gibt frei. Freigegeben sind seit 2026-11-14 alle 15 Mandate, die ein Agent trägt, wirksam mit dem Merge von 0.14.0 (Eintrag 064). Die Freigabe ist ein Akt der Dokumentation und der Verantwortung, kein Schalter: Rechte geben Blueprint und Profil (`../plattformen/profile.py`), was ein Mandat darüber hinaus nennt, gilt nicht (Ausnahme A-1 in `../model/exceptions.yaml`). Ändert sich der Text unter der Kopfzeile, steigt die Version, und Gruender gibt die neue Fassung frei; das erzwingt heute nichts (`../plattformen/OFFEN.md`, e052-21). Kein Mandat, das ein Agent trägt, steht ohne Freigabe (Checked by: `MandateFreigegeben.test_kein_getragenes_mandat_ohne_freigabe` in `../plattformen/tests/test_modell_echt.py`). **Richtung Gruender (N17):** Im Rahmen des Budgets bauen Agenten Strukturen ohne Einzelfreigabe. *Abgeleitet:* Das Mandat liegt dann im Laufzeit-Register P9, ein Mandat im Gerüst braucht weiter die Freigabe. **Richtung Gruender (2026-11-02):** Eingestellt wird immer in ein Team. **Richtung Gruender (N14):** Gruender und das Sparring sind gleichberechtigt, bei Uneinigkeit entscheidet Gruender in letzter Instanz. *Abgeleitet:* Das gilt überall, wo unten „von Gruender“ steht.

**Richtung Gruender (2026-11-01):** Bei den Mandaten fokussieren wir uns erstmal auf Produktion, Querschnitt und Vertrieb. Weitere Mandate liegen im Backup: `backup/`.

| Bereich | Mandate |
|---|---|
| Steuerung | `stabs-agent.md`, `unternehmensarchitekt.md` |
| Team | `team-muster.md` (Muster für jedes Team) |
| Produktion | `einheit-a-tandem.md` (Muster für jedes Einheiten-Tandem), `reparatur-agent.md` |
| Querschnitt | `q1-controlling.md`, `governance-team.md`, `q3-plattform.md`, `abnahmegremium.md`, `chaos-team.md` |
| Vertrieb | `markt-vertrieb.md` |
| Organisation | `einheit-o-tandem.md` (Tandem der Einheit O), `o1-organisation.md` (Team O1), Eintrag 052 |
| Prüfung außerhalb der Linien | `pruefzelle.md`, `fehlerinjektion.md` |

**Richtung Gruender:** Stabs-Agent, Architekt und Prüfung außerhalb der Linien bleiben aktiv. *Vorschlag* zur Zuordnung: Im Backup liegen `internes Dokument`, `internes Dokument` und `internes Dokument` aus der ersten Fassung sowie ein nicht aktiver Entwurf für Entscheidungen über Internes, dessen Rolle beim Stabs-Agenten liegt (N5). Die Rechte daraus sind in `team-muster.md` übernommen. In `entwuerfe/` liegen Entwürfe künftiger Fassungen (S-512: Q3 0.3, Plattform-Betriebsteam); sie sind nicht freigegeben, kein Agent trägt sie, und wirksam bleibt die Fassung, die `../model/` nennt. Die Mandate in `backup/` sind nicht freigegeben und bleiben Entwurf; Eintrag 064 schließt den nie entschiedenen Eintrag 002.

Mandat des Architekten 0.4: Laufzeit-Rolle, Zustimmung im Rahmen (Entscheidung 2026-11-11, Eintrag 052). Fassung 0.5: dazu Außenschritte der Arten werkzeug, messung, review und probe bedienen, nie bei Merge, Go oder Budget, mit Tagesprotokoll an Gruender (Richtung Gruender 2026-11-13, Eintrag 058). Fassung 0.6: Rollenschnitt (Richtung Gruender 2026-11-14, Eintrag 064), er arbeitet am Unternehmen, ist Ansprechpartner der Einheit O, die Go-Prüfung geht an den Stab; Verweise auf den Dauerauftrag und auf Gruenders Wort im Chat. Mandat des Stabs 0.4: den Architekten nur auf Gruenders Auftrag beauftragen. Fassung 0.5: Go-Prüfung unter einem Go vorab, nie an einem selbst angelegten go-Schritt; Zugänge nach Profil `stab`. Mit Korrekturen freigegeben sind außerdem Tandem A 0.4, Reparatur 0.2, Q3 0.2 und M1 0.2 (Eintrag 064). Reparatur 0.3 (Nachprüfung 0.14.0, R3-4): nur der Weckweg, so wie der Code ihn tut.

## Hierarchie

**Richtung Gruender (2026-11-01):** Mandate können eine Hierarchie abbilden. Der PO einer Einheit hat zusammen mit dem Agility Master die gesamte Verantwortung für die Produktion, den Vertrieb oder den Querschnitt, die Teams erbringen Teilleistungen (`../playbooks/einheit-planung.md`). Die Einheiten-POs verantworten die Leistungen, für die die Einheit steht (N5). *Abgeleitet:* Die Ebene darüber setzt den Rahmen: Gruender, gegebenenfalls Cluster, Einheit, Team, Agent. Ein Mandat wird nach unten nur enger (Invariante 2, U9). Das A bleibt bei einem Menschen (Invariante 1; Gruender hat sie mit N5 nicht geändert).

## Profil

**Richtung Gruender (2026-11-01):** Neben dem Mandat hat jeder Agent ein Profil: Fähigkeit und Erfahrung, Verortung in der Organisation, Typ. Es muss nicht zum Mandat gehören. Vorlage: `../templates/agentenprofil.md`; Feld `profil` in `../model/agents/`.

## Vorlage
```
# Mandat: <Agent/Team>            Version: 0.x   Freigegeben: JJJJ-MM-TT von Gruender
Zweck:
Ebene (Team, Einheit, Cluster, Querschnitt, direkt an Gruender) und übergeordnetes Mandat:
L3–L4 – autonom:
L1–L2 – Freigabe:
L0 und nie – tabu:
L0–L4 je Risikoklasse im Einzelnen (Stufen: ../README.md, Autonomie und Reife):
Datenzugriff (was, wo, wie lange):
Identität und Zugänge (eigene Konten, Mindestrechte):
Werkzeuge / MCP:
Kennzahlen, die dieses Mandat liefert:
Berichtsrhythmus:
Eskalation an:
Kill-Switch (wer, wie):
```
