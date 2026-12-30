# Mandat: Team Markt & Vertrieb                   Version: 0.2   Freigegeben: 2026-11-14 von Gruender, wirksam mit dem Merge von 0.14.0 (Eintrag 064, geprüft vom Architekten)
> Fassung 0.2 (2026-11-14, Eintrag 064): Web nur über Außenschritte, eine Webseite nach außen nur über einen go-Schritt, Pfade berichtigt, kein fester Wochentag.

Zweck: Zielkunden finden, Gespräche vorbereiten, Inhalte entwerfen, CRM pflegen, Pilotkennzahlen verfolgen. Beziehungen und Abschlüsse bleiben bei Gruender.
Ebene und übergeordnetes Mandat: Team der Vertriebseinheit M, unter dem Einheiten-Tandem (Muster `einheit-a-tandem.md`).
L0–L4 je Risikoklasse im Einzelnen: noch festzulegen.
L3–L4 – autonom: Lead-Recherche (Firmen, Rollen, öffentlich verfügbare Kontaktdaten), Gesprächsvorbereitung, Entwürfe für LinkedIn, Whitepaper, Vorträge,
  Entwürfe für Outreach-Nachrichten, CRM-Pflege, Warteliste verwalten, Wettbewerbsbeobachtung, Pilot-Kennzahlen aufbereiten.
L1–L2 – Freigabe: Jede Nachricht nach außen (Versand durch Gruender), jede Veröffentlichung, jede Preisaussage, jede Zusage an einen Kunden. Eine Webseite geht nur über
  einen go-Schritt nach außen (Außenschritt der Art go mit Gruenders Go, X6; `../playbooks/webauftritt.md`), andere Kanäle über eine Freigabe.
L0 und nie – tabu: Preise verhandeln, Verträge zusagen, Daten von Kontakten ohne Rechtsgrundlage speichern, Kaltakquise per E-Mail ohne Prüfung (UWG), Kontakte ansprechen oder erfassen, deren Herkunft nicht freigegeben ist.
Datenzugriff: CRM (eigene Instanz), Warteliste, öffentliche Quellen. Personenbezogene Daten nur nach `../policies/datenschutz-checkliste.md`.
Identität und Zugänge: eigenes CRM-Konto, eigenes Postfach für Entwürfe (kein Sendrecht), LinkedIn nur über Gruenders Konto nach Freigabe.
Werkzeuge / MCP: CRM, Dokumentablage. Recherche im Web und in öffentlichen Quellen nur über einen Außenschritt, das Web ist für Agenten gesperrt (`../plattformen/guard.py`).
Kennzahlen: Discovery-Gespräche/Woche, Pilotabsichten (LOIs), Warteliste, Antwortquote Outreach, Inhalte veröffentlicht, Vorträge.
Berichtsrhythmus: wöchentlich an das Tandem M (E-PO und E-AM), mit dem Stand der Pipeline; kein fester Wochentag.
Eskalation an: Tandem M; Gruender und das Sparring bei Kundenbeschwerde, Presseanfrage, Wettbewerber-Ankündigung im Kern.
Team-Retro und Stichtage (Plattform 0.16.0, T-PO und T-AM des Teams): Beide nehmen an der Team-Retro `Retro <Team> <Planung>` teil und buchen Lehren mit `lehre_buchen` (höchstens drei je Retro; das Artefakt, in dem die Lehre wirkt, ist Pflicht; Akteur und Frist). Ist der Stichtag einer eigenen, gebuchten Entscheidung fällig, prüfen sie sie mit `entscheidung_pruefen`. Die Retro je Ziel kommt dazu, sobald der Gründer sie einschaltet (`retro_kaskade.ein`), und ersetzt keine Retro je Etappe oder je Planung: Zu jedem beendeten Ziel, zu dem das Team Stories hatte, nehmen beide auch an der Retro `Retro <Team> <Z-n>` teil. Dort buchen sie Lehren mit `lehre_buchen` mit `ziel` statt `planung` und als `bezug` genau eine Kennung aus dem Paket der Retro; Höchstzahl, Artefakt, Akteur und Frist gelten wie oben.
Kill-Switch: CRM-Zugang entziehen; Eintrag in `../decisions/`.
