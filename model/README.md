# model/ – Single Point of Truth, Phase 0 (Entwurf)

Stand: 2026-10-31 · Status: **Entwurf, nicht freigegeben** · Konzept: `../unternehmensmodell/10-plattformen-und-unternehmensarchitektur.md`, Abschnitt 4

Dieser Ordner ist das **Soll-Modell** des Unternehmens in maschinenlesbarer Form (Phase 0: YAML im Repo; ab Phase 1 wird daraus eine Datenbank erzeugt,
das Repo bleibt Freigabeschicht). Er enthält **nie Ist-Werte** (Zähler, Beträge, Laufzeiten) – die liegen in den Plattformen (U6). Jede Änderung ist
ein Pull Request; Merge nach `main` durch Gruender (Autonomiestufe L2); Versionen aus dem Produkt `organisation` stimmt im Rahmen der Architekt zu (Mandat 0.6), die Übernahme bleibt bei Gruender. Der Ordner ist geschützter Grundbestand: kein Agent hat Schreibrecht (`10`, PE11).

Grundstock nach Richtung Gruender (2026-11-01, `../bootstrap/README.md`): Einheiten A (coaseAI, zuerst), Q und M mit ihren Teams, Tandems und Agenten, seit 0.11.0 auch O (Organisation, Team O1, Eintrag 052), seit 0.15.1 B (mdOffice, nur das Tandem, Team B1 zur Laufzeit, Eintrag 067), dazu Scout und der Agent für Fehlerbehebung (`reparatur-agent`) der
Einheit A sowie Prüfzelle, Fehlerinjektion, Stabs-Agent und Architekt; Prinzipien, Plattformen, Unvereinbarkeiten, Kennzahlen, Ausnahmen, eine
Beziehung und das Reifegate der Einheit. Alle Agenten stehen auf `status: draft`. Freigegeben sind seit 2026-11-14 alle 15 Mandate, die ein Agent trägt, wirksam mit dem Merge von 0.14.0
(Eintrag 064, geprüft vom Architekten; nicht freigegeben sind `../mandates/README.md` und `../mandates/backup/`). Die Agenten bleiben trotzdem auf `draft`, denn `status` wirkt heute nicht: Der Launcher startet `draft` wie `aktiv` (`launcher.LAUFFAEHIG`), und der
Linter verlangt nur, dass kein Agent mit nicht freigegebenem Mandat auf `active` steht (LR1). Die Umstellung ändert Agentendateien
(außerhalb des Rahmens, A1), ist also Gruenders Entscheidung (`../plattformen/OFFEN.md`, e052-27 und m0140-1).

## Dateikonvention

| Pfad | Entität | Pflichtfelder |
|---|---|---|
| `organisation.yaml` | `organisation` | `id`, `version`, `unternehmensziele_monate`, `unternehmensiteration`, `erste_linie` (**Richtung Gruender**, N13, N20, N24) |
| `codes.yaml` | `code` | `id`, `decke`, `beziehung`, `bedeutung` (**Richtung Gruender**, N22: Stand der Codes für den Bus; erzeugt aus `../unternehmensmodell/05-code-katalog.md`) |
| `rahmen-stabs-agent.yaml` | `rahmen` | Grundrahmen des Stabs-Agenten mit Verben und Grenzen (**Richtung Gruender**, N15) |
| `principles.yaml` | `principle` | `id`, `text`, `herkunft`, `checked_by`, `gruppe` (organisation, technik, steuerung) |
| `platforms.yaml` | `platform` | `id`, `name`, `owner`, `pruefer`, `phase` |
| `policies/unvereinbarkeiten.yaml` | `policy` (Art `unvereinbarkeit`) | `id`, `regel`, `checked_by` |
| `policies/unumstoesslich.yaml` | `regel` (**Richtung Gruender**, N9) | `id`, `regel`, `festgelegt_von`, `gilt_fuer`, `status` |
| `units/<id>.yaml` | `unit` | `id`, `name`, `linie`, `tandem`, `teams`, `mehrwertfunktionen` (je mit `kpi`) |
| `teams/<id>.yaml` | `team` | `id`, `unit`, `zweck`, `po_agent`, `teamcoach_agent`, `umsetzung`, `mandate`; optional `produkte` (Liste der Produkte, in denen die T-UT arbeiten, Eintrag 052) |
| `blueprints/<id>.yaml` | `blueprint` | `id`, `version`, `typ`, `chain_links`, `autonom` (L3–L4), `freigabe` (L1–L2), `tabu` (L0 und nie), `modell` (**Richtung Gruender**, N22: je Rolle, *Vorschlag* für die Zuordnung), `werkzeuge` (Profil für den Launcher); beim Stabs-Agenten `entscheidet_im_rahmen` |
| `agents/<id>.yaml` | `agent` | `id`, `blueprint`, `team`, `unit`, `mandate`, `chain_link`, `identity`, `model_family`, `responsible_human`, `kill_switch`, `status`; dazu `profil` (Richtung Gruender: Fähigkeit und Erfahrung, Verortung, Typ; `../templates/agentenprofil.md`; Werte derzeit Beispiele, die Prüfung auf das Feld ist vorgemerkt) |
| `relationships/<a>__<b>.yaml` | `relationship` | `parties`, `codes` |
| `kpis.yaml` | `kpi` | `id`, `definition`, `quelle`, `akteur`, `sichtbar_fuer`, `klasse` (system, steuerung, organisation) |
| `exceptions.yaml` | `exception` | `regel`, `ausnahme`, `warum`, `begrenzt_durch`, `ablauf`, `freigabe` |
| `gates/<unit>.yaml` | `maturity_gate` | `unit`, `stufe`, `kriterien`, `ergebnis`, `gesetzt_von` |
| `norms/<norm>.yaml` | `norm_requirement` | `id`, `kapitel`, `text_kurz`, `control_refs`, `evidence_source` |
| `verantwortung.yaml` | Register der fachlich Verantwortlichen, Liste `eintraege` | `element`, `art` (plattform, modul, prozess, fachgebiet), `fachlich_verantwortlich` (Agent oder `architekt-kommissarisch`), `playbook` (Pfad im Repo oder leer), `stand` (JJJJ-MM-TT); einzige Quelle, je Element genau ein Eintrag (0.16.0, Baustein 1; LR28) |
| `testkarte.yaml` | Testkarte: Bereich oder Modul → Testdateien, fester Querschnittssatz, feste Testbasis, Testknoten je Teil der Zielkriterien | `bereiche` (`id`, `module`, `tests`), `querschnitt` (`linter`, `wege_matrix`, `statisch`; der frühere vierte Schlüssel ist gestrichen mit S-685, Eintrag 077), `testbasis` (`suiten`, `zeitlimit_max_s`, `vor_zustimmung`, `befehle`; gleich `platforms.yaml`, N-10), `kriterien` (`ziel`, `kriterium`, `teile` mit `teil`, `text`, `knoten`); LR29: jede Testdatei in `plattformen/tests` hat einen Bereich, jeder Knoten existiert, ein Zeitlimit über 3600 s ist ein Befund (Z-38 A-k24 Teil 1) |

Noch nicht angelegt (kommen mit der ersten Kontrolle, `10`, PE6): `processes/<id>.yaml` (`process`) und `controls/<id>.yaml` (`control`); Felder in `10`, 4.1. Ebenfalls noch ohne Ort: Goals auf Unternehmensebene (Richtung Gruender, 2026-10-31), sowie Stabs-Agent und Architekt, für die das Prüfprogramm noch keine Stelle kennt.

**Kette (Richtung Gruender, N11, N12):** `K2` PO (plant, setzt Kriterien) und `K6` PO (nimmt ab) · `K3` und `K4` Umsetzungsteam (zieht sich Aufgaben, setzt um) · `K5A` Agility Master (prüft Qualität, Prozesse, Vorgaben, Sicherheit) · `K5` Prüfzelle je Auftrag (verdeckte Anker nur hier) · `DEC` Stabs-Agent, Entscheider innerhalb des vorgegebenen Rahmens · `ARCH` Architekt · `INJ` Fehlerinjektion. Die Paare in UV1 prüft LR2 auch innerhalb eines Blueprints; sie gelten je Ebene und Auftrag. K1: Gruender und das Sparring. K7: Team im Betrieb.

Noch nicht umgebaut: eigene Mandate je Team der Produktion (A1 nutzt `../mandates/team-muster.md`), die Trennung der reservierten Namen in L0 und „nie“ und der alte Name `decision.accept.stage2`. Bis Launcher und eigene Konten bestehen, erzwingt die Trennung je Identität nur das Prüfprogramm. Prinzipien `RP1`–`RP17` sind Gruenders weitere Prinzipien und nicht als unumstößlich gesetzt; unumstößliche Regeln stehen in `policies/unumstoesslich.yaml`.

Fehlt noch: Das Prüfprogramm kennt die Felder `profil`, `gruppe`, `klasse` und `budget` nicht, sie sind also noch ungeprüft. `akteur` in `kpis.yaml` enthält bei einigen Kennzahlen Freitext („der jeweiligen Einheit“) als Notlösung für Phase 0; ein Generator, der dort eine Agenten-ID erwartet, bricht daran. `aufwandsgrenze` gibt es nur in `units/A.yaml`; das Verhältnis zum Budget klärt der Durchgang.

Verweise: `blueprint: spec-autor@0.1` (ID@Version), `mandate: mandates/einheit-a-tandem.md@0.5` (Pfad relativ zur Repo-Wurzel@Version),
`team: A1`, `unit: A`, Entscheidungen als `decisions/<id>`. `unit` ist eine Einheit aus `units/` oder eine der Stellen direkt an Gruender und das Sparring: `pruefzelle`, `fehlerinjektion`, `stabs`, `architekt`; Tandem-Agenten, Scout und die Agenten für Fehlerbehebung einer Einheit tragen `team: null`.

## Linter-Regeln (LR, umbenannt am 2026-11-01, weil L0–L4 Autonomiestufen sind; Phase 0: Teilmenge in GitHub Actions; vollständige Liste in `10`, 4.3)

| # | prüft | rot, wenn |
|---|---|---|
| LR1 | Agent | Pflichtfeld fehlt; Mandatsdatei fehlt; `status: active`, aber Mandat nicht freigegeben („Freigegeben: ______“) |
| LR2 | Identität | zwei Agenten teilen eine `identity`; eine Identität hält Rollen, die `policies/unvereinbarkeiten.yaml` ausschließt |
| LR3 | Chain-Link | K4 mit `qa.holdout.read` oder Schreibrecht auf Kriterien; K5 oder K5A mit Schreibrecht auf Linien-Artefakte |
| LR4 | tabu | ein reservierter Name (`03`, 3.2; `09`, 15; `policies/unvereinbarkeiten.yaml`: `reserved_names`, Ausnahmen je Kettenglied in `reserved_names_except`) steht in `autonom`, `freigabe`, `entscheidet_im_rahmen` oder `leitstand_verben` eines Blueprints |
| LR5 | Decke | `autonomy: auto` bei `ceiling: ask`; Decke über der Autonomiestufe |
| LR6 | Kaskade | Team-Policy weiter als Einheit oder Unternehmen |
| LR7 | Verweise | Datei, Blueprint@Version, Team, Einheit, Plattform, Entscheidungs-ID existiert nicht; `produkte` eines Teams ist keine Liste gültiger Produktnamen ohne Doppel (Eintrag 052) |
| LR8 | Irreversibles | R3-Handlung ohne Auftragstyp außerhalb des Ausführenden (U15) |
| LR9 | Plattform | kein Owner, kein Prüfer, oder Owner = Prüfer |
| LR10 | Normen | `norm_requirement` ohne `control_refs` oder `evidence_source` |
| LR11 | Einheit | keine Mehrwertfunktion mit Kennzahl; Tandem-Agent gehört zu einem Team derselben Einheit |
| LR12 | Signale | `kpi` ohne `akteur` |
| LR13 | Soll/Ist | Ist-Werte im Modell (Zähler, Beträge, Zeitstempel außer Freigabedaten) |
| LR14 | Ausnahmen | einer der Schlüssel `regel`, `ausnahme`, `warum`, `begrenzt_durch`, `ablauf`, `freigabe` fehlt oder ist leer. Ob eine Ausnahme abgelaufen ist, prüft LR14 nicht: `ablauf` ist Text, kein Datum (Nachprüfung 0.14.0, R3-12) |
| LR15 | Prinzip | ohne `checked_by` |
| LR16 | Modell-Pin | `model_family` fehlt oder nicht in `platforms.yaml` (P8) gepinnt |
| LR17 | Team | kein PO, kein Agility Master, Umsetzungsteam leer oder mit mehr als sieben Agenten (**Richtung Gruender**) |
| LR18 | Planung | Version fehlt, `planung.etappen` nicht `[2, 4]`, `planung.sprints_je_etappe` nicht 4, oder noch ein Zeitraum im Modell (`unternehmensziele_monate`, `unternehmensiteration`, `takt` in Einheit oder Team) (**Richtung Gruender** 2026-11-04, ändert N20; Eintrag 038) |
| LR20 | Codes und Rahmen | Code doppelt oder ohne gültige Decke; Verb ohne Grenze oder reserviert |
| LR21 | Werkzeuge | Blueprint ohne bekanntes Werkzeugprofil |
| LR22 | Prüfungen | Eintrag in `pruefungen` (`platforms.yaml`) ohne eindeutige `id`, mit unbekannter `art`, mit `befehl` ohne erlaubtes Präfix seiner `art` oder `zeitlimit_s` außerhalb 1 bis 3600 (Eintrag 039); `umgebung` nicht `pruefumgebung` oder `pruefumgebung-3.<minor>` mit Sperrdatei, `konfiguration_hauptzweig` nicht bei Ruff oder nicht relativ (Eintrag 042); `nur_vor_zustimmung` mit anderem Wert als `true` (Eintrag 052, Teil D) |
| LR23 | Prüfumgebung | `pruefumgebung.txt` oder `pruefumgebung-3.<minor>.txt` (Eintrag 042) mit einer Zeile ohne `name==version` und sha256-Prüfsumme, mit einer Option oder Quelle, mit einem Paket doppelt oder leer (Eintrag 039, Nachtrag 2026-11-04) |
| LR24 | Fachreviews | Eintrag in `fachreviews` (`platforms.yaml`) ohne eindeutige `id`, ohne `produkt` oder `faehigkeit`, ohne `pfade` oder mit absolutem Pfad (Eintrag 040); ein Pfadmuster, das keine Datei seines Produkts trifft, oder ein Produkt ohne Eintrag in `produkt_pruefungen` (S-514, N-11). Geprüft werden die Muster von `organisation` in diesem Repo, die eines anderen Produkts nur mit `--produkt <name>=<ordner>`; die Dateien liest er aus dem Dateisystem, nicht aus Git; ohne sie nennt der Linter sie als „Hinweis LR24: Pfadmuster nicht geprüft“, kein Befund und kein Nachweis |
| LR25 | Pflichtprüfungen | Eintrag in `produkt_pruefungen` (`platforms.yaml`) ohne `produkt`, mit einem Produkt doppelt, ohne `pruefungen`, mit einer unbekannten Prüfung oder ohne `quelle` (Eintrag 042); `herkunft` gesetzt, aber nicht `geruest` (Eintrag 052); eine Prüfung mit `nur_vor_zustimmung` in `pruefungen` (nur vor der Zustimmung, nie Pflicht je Story); `vor_zustimmung` leer, keine Liste von Prüfungen, mit Doppel oder mit unbekannter Prüfung (Eintrag 052, Teil D) |
| LR26 | Fähigkeiten für Fachreviews | Eintrag in `review_faehigkeiten` (`platforms.yaml`) ohne eindeutige gültige `id`, ohne `hinweis` oder `quelle`, oder die Quelldatei fehlt im Repo (Eintrag 049) |
| LR27 | Modell je Art der Arbeit | `arbeit` (`platforms.yaml`) fehlt, eine Art fehlt, ist doppelt oder wird von keinem Weg der Plattform erzeugt; `regel` nicht code, hoechstens, fest oder rolle; bei hoechstens und fest ein Modell, das nicht in `modelle_gepinnt` steht, bei code und rolle überhaupt ein Modell; code nicht genau für die Schritte ohne Modell; ein letztes Tor (aussen_pruefung, fachreview, feature_abnahme, go_pruefung) nicht fest Opus; `grund` fehlt (0.15.0, Baustein a) |
| LR28 | Verantwortung | `verantwortung.yaml` fehlt; ein Element (Plattform aus `platforms.yaml`, Modul `plattformen/*.py` ohne Tests, Prozess aus `processes/`, Fachgebiet qualitaet-iso, hr, vorgaben, prozesse) ohne Eintrag; ein Eintrag doppelt, mit unbekannter `art` oder für ein Element, das es nicht gibt; `fachlich_verantwortlich` weder Agent noch `architekt-kommissarisch`; `playbook` zeigt auf eine fehlende Datei; `stand` nicht JJJJ-MM-TT. Lücken (kommissarisch, ohne Playbook) sind kein Befund, sondern gezählte Hinweise (0.16.0, Baustein 1) |
| LR30 | Weck-Tabelle | `wecken` (`platforms.yaml`) fehlt; eine Weckregel ohne Zeile, auch eine Art, die Takt oder Planung im Quelltext neu erzeugen; eine Zeile doppelt oder zu einer Regel, die der Code nicht kennt; `wer` nicht aus den Werten, die der Code für die Regel kann; `weckt` nicht true oder false; `wann` fehlt; `ab_durchgang` (nur feature_leer_*) keine ganze Zahl ab 1; `decken` (nur eingang*) leer oder nicht aus auto, ask (S-418, Z-38 A-k17) |
| LR31 | Takt-Plist und Konfiguration | Nur wo es `bootstrap/` gibt: `bootstrap/vorlagen/de.coaseai.firma.takt.plist` fehlt oder besteht den strengen Parser nicht (XML nicht wohlgeformt, unbekanntes Element, doppelter oder unbekannter Schlüssel, falscher Typ, falsches Label, `ProgramArguments` oder `KeepAlive`, unbekannter Platzhalter, `~` oder `$`); `bootstrap/vorlagen/konfiguration.json` fehlt, ist kein JSON-Objekt oder nennt `max_parallel`. Mit `--konfiguration <pfad>` gilt Letzteres auch für diese Datei, etwa die der laufenden Firma beim Einspielen (S-422, Z-38 A-k18) |
| LR32 | Pflichtteams | Ein Pflichtteam (`PFLICHT_TEAMS` im Linter: M2 in Einheit M) fehlt in `teams/`, liegt in einer anderen Einheit, steht nicht in `units/<Einheit>.yaml`, hat eine leere `umsetzung` oder nennt einen Agenten (T-PO, T-AM, Umsetzung), der in `agents/` fehlt oder ein anderes Team trägt (S-493, Z-38 A-k27, N-13) |
| LR33 | Verb je Handlung | Nur wo es `plattformen/verblint.json` gibt (S-615): nicht lesbar, Zeile ohne ihre sechs Felder, Handlung doppelt, ohne Verb (außer `offen` mit Grund) oder ohne Nachricht und ohne Grund. Ob es die Verben gibt, prüft `plattformen/verblint.py` |
| LR34 | systemd-Units (Linux) | Nur wo es `bootstrap/` gibt: eine der Vorlagen `coaseai-takt.service`, `coaseai-waechter.service`, `coaseai-waechter.timer` in `bootstrap/vorlagen/linux/` fehlt oder ist nicht lesbar; im eigenen Zeilenleser eine Zeile außerhalb eines Abschnitts, ohne `=`, mit Schlüssel mit Leerzeichen oder mit `\` am Ende (Fortsetzung); unbekannter, doppelter oder fehlender Abschnitt; unbekannter Schlüssel (ein `StartLimit…` in `[Service]` mit „gehört nach [Unit]“), doppelter Schlüssel (außer `Environment`) oder fehlender Pflichtschlüssel; ein fester Wert weicht ab (Takt: `Type=simple`, `WorkingDirectory={{FIRMA}}`, `ExecStart={{FIRMA}}/firma takt --dauer`, `Restart=on-failure`, `RestartSec=60`, `KillMode=mixed`, `TimeoutStopSec=60`, `StartLimitIntervalSec=0` in `[Unit]`, `WantedBy=default.target`; Wächter: `Type=oneshot`, `WorkingDirectory={{FIRMA}}`, `ExecStart={{FIRMA}}/firma waechter`, ohne `Restart` und `[Install]`; Timer: `OnBootSec=300`, `OnUnitActiveSec=300`, `WantedBy=timers.target`) oder `Description` ist leer; `Environment` nicht genau `NAME=wert` (Name `[A-Z_][A-Z0-9_]*`, Wert ohne Leerzeichen und Anführungszeichen), Name doppelt, unbekannt oder Pflichtname fehlt (Takt `PATH` mit `{{CLAUDE_BIN_DIR}}:` vorn, `PYTHONUNBUFFERED=1`, `COASE_DIENST=coaseai-takt`; Wächter `PATH`, `PYTHONUNBUFFERED=1`), `COASE_HOME` (setzt der Wrapper); in einem Wert ein anderer Platzhalter als `{{FIRMA}}`, `{{CLAUDE_BIN_DIR}}` oder `~`, `$`, `%`. `wsl.conf` und `README.md` prüft die Regel nicht (U9a, Umzug WSL) |
| LR35 | E16-Kennungen | Eine E16-Kennung steht mehr als einmal in der ersten Zelle einer Tabellenzeile unter `decisions/` (samt Unterordnern), oder eine Datei `.md` dort ist nicht lesbar. Verweise im Text und `internes Dokument` zählen nicht; ohne `decisions/` kein Befund (OPL-345, S-1316) |
| LR19 | Unumstößlich | Regel ohne `festgelegt_von`, `gilt_fuer` oder gültigen `status` (**Richtung Gruender**: gesondert markiert von wem) |

## Wie daraus Policies entstehen

Aus `agents/*.yaml` (`chain_link`, `incompatible_with`), `blueprints/*.yaml` (`autonom`, `freigabe`, `tabu`) und `policies/unvereinbarkeiten.yaml` erzeugt ein
Generator je Identität: **erlaubt** (Werkzeuge der autonomen Handlungen, Grad nach Risikoklasse und Reife), **verweigert mit Ersatzweg** (L1–L2: die Antwort nennt den Freigabeweg),
**verweigert und protokolliert** (tabu, reservierte Namen), **nie gleichzeitig** (Unvereinbarkeiten). Phase 0: der Linter prüft, Rechte werden von
Hand gesetzt (GitHub-Maschinenkonten). Phase 1: Cedar-Policies für AgentCore Policy (`10`, 4.4 und 7.1).
