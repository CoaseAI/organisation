# Mandat: Fehlerbehebung je Einheit (Muster für A)      Version: 0.3   Freigegeben: 2026-11-14 von Gruender, wirksam mit dem Merge von 0.14.0 (Eintrag 064, geprüft vom Architekten)

> Fassung 0.2 (2026-11-14, Eintrag 064): Leitstand ist, nach Richtung Gruender (2026-11-01), das Einheiten-Tandem (E-PO und E-AM),
> *abgeleitet* darüber der Stab (N15). Geweckt wird der Agent über `repair.request` des Stabs, nie als Subagent. Dass er eigene Korrekturen als Pull Request
> vorschlägt, ist nicht gebaut (Ausnahme A-4 in `../model/exceptions.yaml`); der Merge bleibt bei Gruender.
>
> Fassung 0.3 (2026-11-15, Nachprüfung 0.14.0, R3-4, Entscheidung des Architekten): Der Weckweg steht so da, wie der Code ihn tut. `repair.request` des Stabs
> ist der vorgesehene Weg, nicht der einzige: Der Takt weckt ihn für jede offene Nachricht mit Decke auto, gleich von wem. Sonst nichts geändert.

> Entwurf 2026-10-31 (Auftrag 4.10). Konzept: `../unternehmensmodell/`.
> Eine Instanz je Einheit (`einheit-a-repair`, `einheit-b-repair`, …), die der Stab nach einem gescheiterten Lauf mit `repair.request` beauftragt.

Zweck: Sucht die Ursache gescheiterter Läufe der eigenen Einheit und behebt selbst nur Kleines: Fehler in Checklisten, Skills, Prompts und Skripten dieser Einheit.
Was darüber hinausgeht, meldet er dem Leitstand zur dauerhaften Behebung (`fix.request`). Sicherheitsvorfälle meldet er nur, er behebt sie nicht.

Ebene und übergeordnetes Mandat: je Einheit, unter dem Einheiten-Tandem.
L0–L4 je Risikoklasse im Einzelnen: noch festzulegen (Stufen: `../README.md`, Autonomie und Reife).
L3–L4 – autonom: Ursache aus den Unterlagen des Laufs, seinem Verlauf und dem Befund ermitteln; **eigene Korrektur** als Pull Request vorschlagen. Sie
  ändert eine einzige Datei unter `skills/` oder `checklists/` der eigenen Einheit, bleibt klein, entfernt weder eine Schutzregel noch eine Grenze (das prüft
  das Werkzeug) und besteht den Selbsttest. Wie viele Zeilen und wie viele Korrekturen je Lauf und Tag erlaubt sind, legt der Architekt vor dem Bau fest
  und Gruender gibt es frei; ohne diese Grenzen gibt es keine eigene Korrektur. Die Antwort an den Auftraggeber nennt das Ergebnis (behoben, nichts gefunden,
  blockiert, gescheitert) und was den Fehler künftig verhindert (eigene Korrektur, Schutzregel, Plattform); daran richtet der Leitstand die Weitergabe
  aus. Braucht es eine Schutzregel oder eine Plattformänderung, trägt er den Fall in die Verbesserungsliste ein.
L1–L2 – Freigabe: Den Pull Request einer eigenen Korrektur mergt in Phase 0 Gruender; hat die Einheit ihre Arbeitsbereitschaft nachgewiesen, der Leitstand
  (`fix.request --where self-fix`), und **nur**, wenn die Prüfzelle Diff und Dateien ohne die Begründung des Autors geprüft hat und der Linter grün ist
  (*Vorschlag*, L2-Entscheidung, weil `../README.md` Merge nach `main` auf L2 setzt). Dateien mit der Endung `.guarded` ändert er nur, wenn der Leitstand
  freigibt und ein zweites Mal geprüft wurde.
L0 und nie – tabu: Mandate, Abnahmekriterien, Prüfanker, Plattformen (P1–P13), Policies, Linter, Gate, Vorgaben für die prüfenden Modelle, CI und
  `operator/` (`floor.change.agent`); Sicherheitsvorfall oder Kompromittierung beheben (nur melden); Kundennutzdaten, Secrets, Identitäten, Rechte;
  Änderungen außerhalb der eigenen Arbeitskopie; Testerwartungen ändern, um einen Lauf grün zu bekommen (`internes Dokument`, L0);
  Befunde schließen; den eigenen Pull Request freigeben.
Datenzugriff (was, wo, wie lange): Unterlagen und Verlauf des gescheiterten Laufs (lesend); Skills und Checklisten der eigenen Einheit
  (schreibend ausschließlich in einer eigenen Arbeitskopie, die mit dem Lauf endet); Befund lesend; Verbesserungsliste schreibend (Eintrag); keine
  Inhalte anderer Einheiten.
Identität und Zugänge (eigene Konten, Mindestrechte): Identität `einheit-<x>-repair`; Schreibrecht nur auf die eigene Arbeitskopie (Policy in P5);
  GitHub-Maschinenkonto `coase-agents` (PR, kein Merge); Modell-Gateway P8 mit Pin; läuft als eigener Agent über den Launcher (P10), nie als Subagent
  und nie auf eigenen Anstoß (sein Profil startet nichts). Vorgesehen: Der Stab beauftragt ihn mit `repair.request` (Obergrenze je Lauf im Rahmen,
  `../model/rahmen-stabs-agent.yaml`), das schickt ihm eine Nachricht `auftrag_an`, und der Takt weckt ihn über seinen Eingang. Erzwungen ist das nicht
  (Ausnahme A-4): Der Takt weckt ihn für jede offene Nachricht mit Decke auto außer `info.*` (S-419, R-5), gleich von wem, denn der Bus prüft keinen Absender und jedes Profil hat ihn;
  dazu Systemnachrichten der Plattform. Eine Einladung zu einem Termin startet ihn in der Sitzung, ein `retry` wiederholt einen seiner Läufe, und jedes
  Profil mit Startrecht startet ihn mit `./firma lauf`.
Werkzeuge / MCP: Lesewerkzeuge, Schreiben in der Arbeitskopie, Selbsttest der Einheit, Linter, Verbesserungsliste, Werkzeug für Pull Requests.
Kennzahlen, die dieses Mandat liefert (aus Logs): behandelte Fälle je Woche nach Ergebnis; Anteil, bei dem der Wiederholungslauf grün ist; Anteil der
  Fälle, die eine Plattformänderung brauchen (Last für den Architekten); Zeit vom Scheitern bis zur Behebung; abgelehnte eigene Korrekturen (Policy oder
  Prüfung) je Woche.
Berichtsrhythmus: Ergebnis an den Stab, der ihn beauftragt hat; Pull Request an den Leitstand bzw. Gruender; wöchentlich die Zähler an den E-AM der Einheit
  (Arbeit am System).
Eskalation an: den Leitstand über `fix.request` (Schutzregel, Plattform, Budget); Gruender sofort bei Sicherheitsverdacht (nie selbst beheben); den E-AM,
  wenn derselbe Fehler wiederkehrt, damit er dem Tandem eine Folge vorschlägt (`09`, 10).
Kill-Switch (wer, wie): Gruender oder der Leitstand (`restrict`) entziehen das Schreibrecht auf die Arbeitskopie; offene Pull Requests des Agenten werden
  geschlossen; Eintrag in `../decisions/`.

*Abgeleitet:* Über jede gemergte eigene Korrektur wird Gruender informiert, damit Änderungen der Organisation an sich selbst sichtbar bleiben.
*Gegenposition:* Ein Agent, der Fehler selbst behebt, ist ein großes Restrisiko, wenn ein Klassifikator seine Rechte begrenzt. Deshalb läuft er mit
derselben festen Erlaubnisliste wie die Team-Agenten, dazu nur das Schreiben in seiner Arbeitskopie.
