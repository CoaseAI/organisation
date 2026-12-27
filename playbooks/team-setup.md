# Teamsetup: Trennung im Team, nicht zwischen Teams

**Richtung Gruender (2026-11-01):** Planen, Umsetzen und Prüfen auf verschiedene Teams zu verteilen, passt nicht. Die Trennung soll innerhalb eines Teams liegen. Dafür gibt es die Dreiteilung PO, Agility Master (AM) und Umsetzungsteam (UT) in den Teams und genauso auf Einheitenebene.

**Richtung Gruender (2026-11-01):** Es gehört zur Organisationsentwicklung, Teams entsprechend der Aufgabe oder Teilaufgabe einer Einheit ausgewogen zu besetzen. Immer ein PO, immer ein AM und dann ein ausgewogenes UT mit höchstens sieben Agenten in unterschiedlicher Funktion, Fähigkeit und Skill. Je nachdem, welches Produkt oder welche Teilleistung das Team in der Wertschöpfungskette erbringt, ist es aufgestellt.

Status: Entwurf. Geprüft durch die Regel LR17 (`../model/README.md`). Buch: S. 288–291 (drei Rollen, Team fünf bis neun, UT drei bis sieben), S. 46 f. (drei fachlich getrennte Teams empfanden die Leistung über drei Teams als organisatorische Belastung und stellten sich crossfunktional auf), S. 446 f., 488 (crossfunktional).

## Ablauf im Team

**Richtung Gruender (N12):**

| Schritt | Wer | Was | Kette (*Abgeleitet*) |
|---|---|---|---|
| Ziel | Gruender und das Sparring | Ziele und Rahmen im Unternehmenstakt (*Abgeleitet*) | K1 |
| Planen | PO | plant und setzt den Rahmen, zum Beispiel zeitlich | K2 |
| Ziehen | Team (im Modell das UT) | zieht sich die Aufgaben, beauftragt sich also selbst und geht das Commitment ein | K3 |
| Umsetzen | UT | setzt im Team um | K4 |
| Prüfen | AM | prüft Qualität, Prozesse, Einhaltung der Vorgaben und Sicherheit, die operative Exzellenz, zum Beispiel: wurden alle relevanten Vorgaben-MCPs konsultiert? Gegebenenfalls beauftragt er einen anderen Agenten aus dem Querschnitt, der auf eine Aufgabe, Qualität oder Vorgabe spezialisiert ist, um sich Zwischenergebnisse oder Ergebnisse anzuschauen | K5A |
| Prüfen außerhalb | Prüfzelle | je Auftrag (**Richtung Gruender**, N11; die Einordnung vor der Abnahme ist *Abgeleitet*) | K5 |
| Abnehmen | PO | nimmt das Ergebnis inhaltlich ab, wenn es qualitätsgeprüft ist | K6 |
| Betreiben | Team (*Abgeleitet*) | Wirkung beobachten, Abweichungen melden | K7 |

**Richtung Gruender (N12):** Auch hier gilt die Möglichkeit zur Illegalität, wenn das Team ein deutlich besseres Ergebnis sieht, falls gewisse Rahmenbedingungen nicht eingehalten werden. Unumstößliche Rahmenbedingungen sind ausgeschlossen (`regeln-hinterfragen.md`).

**Einheitenebene:** Es gibt dieselben drei Rollen: Einheiten-PO, Einheiten-AM und als UT die PO und AM der Teams (**Richtung Gruender**). **Richtung Gruender (N19):** Der Einheitencoach ist gleichzeitig der Agility Master der Einheit. Die Grenze von sieben gilt nicht auf Einheiten oder höheren Ebenen. Das Buch nennt beide Lesarten: je ein Vertreter (S. 362), PO und AM der Teams (S. 71, 390). *Abgeleitet:* Die Vielfalt des UT bilden bei Agenten die Profile ab (`../templates/agentenprofil.md`).

**Richtung Gruender: mehrere Instanzen.** Ein Agent aus einem Umsetzungsteam kann auch mehrere Instanzen von sich haben, wenn sie gleichzeitig an mehreren Aufgaben arbeiten. Die Identität bleibt eindeutig, aber er kann, anders als ein Mensch, parallel komplexe Aufgaben erfüllen. *Abgeleitet:* LR2 prüft weiter die Identität. Der Launcher sperrt je Identität und Gegenstand, jeder Lauf trägt die Instanz im Run-Record.

**Richtung Gruender (2026-11-02):** Ein neuer Agent wird nicht einfach in der freien Wildbahn eingestellt, sondern immer in einem Team. Die Agenten, die eingestellt werden, können frei Subagenten erstellen und Schleifen anlegen. Sie haben nicht mehr Rechte und nicht weniger Leitplanken und unumstößliche Regeln als der Agent, der sie erstellt. *Abgeleitet:* Das gilt nicht von selbst, Hook und Guard setzen es durch (`internes Dokument`). Das Werkzeug `agent_anlegen` verweigert ohne Team, die Grenze von sieben gilt damit für jede Einstellung.

## Was daraus folgt (*Abgeleitet*)

- **Das Buch stützt die Selbstbeauftragung.** Jeder zieht sich Aufgaben selbst, gebunden an die Priorisierung (S. 290), das UT verantwortet Planung, Schätzung und Zusage (S. 205).
- **Die Trennung bleibt technisch erzwungen, aber je Identität statt je Team** (`../model/policies/unvereinbarkeiten.yaml`, UV1), und zwar je Ebene und Auftrag: Dass PO und AM eines Teams im UT der Einheit sitzen, verletzt das nicht. Bis Launcher und eigene Konten bestehen, prüft das nur das Prüfprogramm, rechtlich teilen sich viele Rollen noch das Konto `coase-agents`. Dass ein Team sich selbst beauftragt und die Arbeit dann auch macht, ist erlaubt. Getrennt bleibt je Auftrag: Die planende Identität übernimmt die Umsetzung nicht, die Prüfung liegt bei einer anderen als der umsetzenden und die Abnahme bei einer anderen als der prüfenden. Die Kriterien seines Auftrags ändert das Team nicht (UV3).
- **Keine Selbstbeauftragung für Unumkehrbares:** Aufträge für R3 legt das Team nicht selbst an (UV9).
- **Verdeckte Prüfanker** liest nur die Prüfzelle, nicht der AM.
- **Der Schnitt nach Funktion ist überholt** (`../unternehmensmodell/09-qualitaetsarchitektur.md`, 11.1). Spezifikation, Konformität, Betrieb und Support werden Fähigkeiten im UT eines Teams. Das Modell startet mit einem crossfunktionalen Team A1 für coaseAI (*Vorschlag*, `../model/teams/A1.yaml`). Weitere Teams entstehen, wenn die Einheit sie braucht.

## Gegenposition

- **Selbstkontrolle durch Kosten:** Je Auftrag prüfen AM und Prüfzelle, dann nimmt der PO ab, und der AM holt vielleicht noch einen Spezialisten. Das kostet Tokens und kann teurer sein als die Leistung selbst. Das Buch warnt vor Governance-Anforderungen als zusätzlicher Belastung (S. 197, 200) und vor Supportteams als Engpass (S. 399). Über P12 ist das messbar und sollte gemessen werden.
- **Der PO prüft gegen eigene Kriterien:** Er setzt die Kriterien und nimmt ab. Die Prüfzelle mit verdeckten Ankern ist das Gegengewicht, und ab R2 prüft sie mit anderer Methode oder anderem Modell (*Vorschlag*).
- **Abweichung vom Buch:** Das Buch verteilt Qualität auf UT (S. 205, 290) und AM (S. 204) und kennt die Abnahme durch den PO (S. 319). Abweichend sind die Prüfung je Auftrag durch den AM als eigener Schritt und dass das UT nicht mehr entscheidet, welche Qualitäten der PO vereinbart (S. 290).
- **Größe:** Das Buch nennt auch eine Untergrenze: Team mindestens fünf, UT mindestens drei (S. 288, 291). Gruender nennt nur die Obergrenze. LR17 verlangt mindestens einen Agenten im UT.
