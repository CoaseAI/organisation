# Einheit: Umsetzungsteam und Planung

Status: Entwurf nach dem Buch (S. 124 f., 360–363, 395–397; `../unternehmensmodell/02-ablauforganisation.md`, 3.1 und 3.2; `09`, 11.2).

## Richtung Gruender (2026-11-01)

Der PO einer Einheit hat zusammen mit dem Agility Master die gesamte Verantwortung für die Produktion, den Vertrieb oder den Querschnitt. Er plant, steuert, hält nach und kontrolliert die Teams der Einheit. Die Teams
erbringen Teilleistungen im Rahmen der Planung, die mit dem Einheiten-PO im Umsetzungsteam der Einheit erarbeitet wurde.

**Richtung Gruender:** Der Einheiten-PO gibt das Was vor und definiert, wann es anhand welcher Abnahmekriterien erreicht ist. Wie die Teams das in Teilleistungen schneiden, ist ihnen überlassen, Hauptsache, nach den Teamiterationen innerhalb der vorgegebenen Einheitenetappe (eine Einheiteniteration) sind die Ergebnisse erfolgt. Qualität und erfüllte Kriterien bzw. die Abnahme des Was erfolgen durch den Einheiten-PO. Struktur und Güte: `anforderungen-und-abnahme.md`.

**Richtung Gruender (N2):** Es gibt immer eine Einheit, auch wenn es nur ein Team gibt. **Richtung Gruender (N5):** Die Einheiten-POs verantworten die Leistungen, für die die Einheit steht.

**Richtung Gruender:** Der Einheiten-AM prüft, dass in allen Teams die notwendigen Vorgaben, Qualitätsansprüche und Normen eingehalten werden. Dabei steht er im Kontakt mit den Team-AM, die das für die jeweilige Teamleistung herunterbrechen.

**Richtung Gruender:** Einheiten-PO und Einheiten-AM tragen gemeinsam die Verantwortung für das Ganze. Sie führen, indem sie den Teams mit ihrem Mandat und ihren Fähigkeiten helfen, deren eigene Verantwortung zu erfüllen, ohne sie ihnen aus der Hand zu nehmen. **Richtung Gruender (N19):** Das Einheitenteam ist die Unterstützung für die Teamebene. Es kümmert sich nicht nur darum, dass die Features kommen, sondern auch darum, dass die Teams gut und effizient arbeiten können.

**Richtung Gruender (N19): eigene Termine.** Auf Einheitenebene gibt es auch PO- und AM-spezifische Termine. Der Einheiten-PO hat bis zu neun Team-PO, der Einheiten-AM bis zu neun Team-AM, mit denen sie in ihren Terminen und gegebenenfalls auch im Backlog spezifische Features für PO- oder AM-Aufgaben besprechen. Die Grenze von sieben gilt hier nicht.

*Abgeleitet:* Das A bleibt bei Menschen (Invariante 1, von N5 nicht geändert), „Verantwortung“ heißt bei Agenten operativ zuständig.

*Gegenposition:* Das Buch beschreibt das Herunterbrechen von Entscheidungen und das Nachkontrollieren als traditionellen Ansatz (S. 395). Gruenders Klärung liegt damit näher am Buch: Das Was und die Abnahme liegen oben, das Schneiden liegt bei den Teams. „Steuert und kontrolliert“ bleibt dort eine Abweichung, wo die Einheit in das Wie eingreift. Ob sie nach „Command and Control“ handelt, ist Prüfpunkt der Abnahme (S. 125 f.).

## Das Umsetzungsteam der Einheit

**Richtung Gruender:** Das Umsetzungsteam der Einheit sind die PO und Agility Master der Teams. Im Buch ist jede Einheit selbst ein Team: PO, Agility Master und als Umsetzungsteam je ein Vertreter der Teams (S. 362) bzw. deren PO und Agility Master (S. 71, 390). Die
Vertreter fehlte im Buch die Zeit (S. 123, 374), bei Agenten nimmt der Entwurf an, dass sie sie haben.

## Planung: erst von unten, dann von oben

**Richtung Gruender (2026-11-04):** „… dann gehen wir in eine Art von Unternehmensweiten Planning, bei dem alle E-PO's […] die Ziele in Features übersetzen und ggf. auch in die Aushandlung mit anderen E-PO's geht, um eventuelle Abhängigkeiten innerhalb der Etappen (mindestens zwei, max. vier) […] abzustimmen. Wenn das abgeschlossen ist, beginnt die feinere Planung auf Teamebene […].“ Umgesetzt in Eintrag 038: Der Takt weckt jeden E-PO; jede Einheit legt Features mit Etappe und Teams an oder erklärt „nicht betroffen“; Abhängigkeiten über Einheiten fragt der E-PO an, der andere E-PO nimmt an oder lehnt ab. Das E-UT stimmt sich in Sitzungen ab, Verben hat nur der E-PO. Der folgende *Vorschlag* bleibt als Hintergrund.

Vor `bereit_setzen` eines Features gleicht der E-PO es mit der Feature-Liste des Ziels ab: Jedes Muss-Kriterium des Ziels hat mindestens ein Feature als Träger, mehrere nur, wenn je Feature der Anteil genannt ist. Ein Feature, das ein anderes doppelt, wird verworfen, bevor Stories entstehen.

Im Buch (S. 395–397) initiieren die Teams die Inhalte, ein Werkzeug verdichtet sie für das Querschnittsteam, das sie mit Arbeitskreis oder Geschäftsführung bespricht. Wenige Themen gehen zurück, die Teams berücksichtigen sie oder besprechen sie mit den verantwortlichen Stellen.

*Vorschlag* für Agenten:

1. **Leitplanke:** Der Einheiten-PO schneidet den Korridor von Gruender in taktische Leitplanken, nur das Was (`leitplanken-und-unternehmenstakt.md`).
2. **Von unten:** Die Teams planen mit ihrem Detailwissen und nennen Teilleistungen, Kosten und Abhängigkeiten.
3. **Verdichten:** Das Umsetzungsteam der Einheit gleicht ab und löst Konflikte über Teams hinweg.
4. **Von oben:** Der Querschnitt konsolidiert über die Plattform (`10`, 2.1), Gruender und das Sparring besprechen das Ergebnis, wenige Korrekturen gehen zurück. Die Teams berücksichtigen sie oder besprechen sie mit der zuständigen Stelle (S. 397).
5. **Nachhalten:** Der Einheiten-PO hält die Teilleistungen nach, der Agility Master der Einheit das System der Teams.

## Was die Einheit den Teams bringen muss

Funktionen der Einheit (Tabelle 14.1, S. 363): Impediments auflösen, Orientierung geben, Weiterentwicklung fördern, Optimierung treiben, Vorgaben einhalten,
Übersetzungsarbeit, Informationen verdichten. Das Buch warnt vor leeren Hüllen (S. 164 f.). Die Teams beurteilen den Mehrwert (S. 124 f.). Wie im Buch hält
die Einheit beim Start eine Mehrwert-Hypothese fest, spätestens die Prüfung zur Arbeitsbereitschaft sieht sie an (S. 124).
