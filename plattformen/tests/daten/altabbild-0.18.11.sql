-- RS-04a (Feature FK-38, Quelle OPL-73): Testdaten-Abbild einer Datenbank der Linie 0.18.x für test_migration.py (MigrationAltabbild).
-- Herkunft: Tag org-v0.18.11, Datei _quellen/beilagen/ALTSCHEMA-0.18.x.sql (Schema einer frischen DB aus org-v0.18.11, plattformen/kern.py verbinden(),
-- user_version 16), geliefert am 2026-12-08.
-- Schema: Wortlaut der Beilage. Einzige Änderung: Die zwei Trigger auf nachrichten_journal stehen hinter den Tabellen und Indizes, nicht am Anfang
-- (SQLite legt einen Trigger nur auf eine bestehende Tabelle an; die Beilage ist nach Art sortiert).
-- Zeilen: erfunden, je Tabelle genau eine (migrationen: zwei), keine Betriebsdaten. Gewählt so, dass kein Schritt aus MIGRATIONEN sie fachlich umschreibt:
-- plaene ohne Ebene ziel (003 zöge sie nach ziel_budgets um), kriterien mit gesetzter Stufe (004 trüge sie sonst nach).
-- RS-04an (Berichtigung): Der Vermerkstand in migrationen ist NICHT der einer echten DB. Das Abbild vermerkt nur 001_tabellen und 002_spalten; eine echte DB
-- aus org-v0.18.11 hat alle Schritte 001 bis 022_schrittbindung vermerkt (Stand 0aa46ac7, MIGRATIONEN in plattformen/kern.py), im Betrieb laufen nur 023
-- und folgende. Wer diesen Stand braucht, trägt 003 bis 022 nach dem Laden nach: test_migration.py, VERMERKT_0_18_11 (MigrationAltabbildEchterVermerkstand).
-- Ohne den Nachtrag laufen 003 bis 022 noch einmal und verdecken eine Spalte, die im Rumpf eines schon gelaufenen Schritts ergänzt wurde.
PRAGMA user_version=16;
CREATE TABLE abdeckung_migration (
  planung TEXT PRIMARY KEY, status TEXT NOT NULL, abdeckung TEXT NOT NULL, marken TEXT NOT NULL, ts TEXT NOT NULL, nachweis INTEGER NOT NULL DEFAULT 0);
CREATE TABLE abhaengigkeiten (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, von_feature TEXT NOT NULL, auf_feature TEXT NOT NULL, grund TEXT NOT NULL, status TEXT NOT NULL,
  angefragt_von TEXT NOT NULL, entschieden_von TEXT, antwort TEXT, erstellt TEXT NOT NULL, entschieden TEXT);
CREATE TABLE architekt_auftraege (
  run TEXT PRIMARY KEY, weg TEXT NOT NULL, referenz TEXT NOT NULL, auftraggeber TEXT NOT NULL, auftrag_sha256 TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE aussen_uebernahmen (
  id TEXT PRIMARY KEY, aussenschritt TEXT NOT NULL, datei TEXT NOT NULL, story TEXT NOT NULL, ziel TEXT NOT NULL, bytes INTEGER NOT NULL, sha256 TEXT NOT NULL,
  agent TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE aussenschritte (
  id TEXT PRIMARY KEY, art TEXT NOT NULL, bezug TEXT NOT NULL, zweck TEXT NOT NULL, erwartet TEXT NOT NULL, bediener TEXT NOT NULL,
  paket TEXT NOT NULL, paket_dateien TEXT NOT NULL, paket_sha256 TEXT NOT NULL,
  status TEXT NOT NULL, von TEXT NOT NULL, erstellt TEXT NOT NULL,
  mensch TEXT, begonnen TEXT, ergebnis TEXT NOT NULL DEFAULT '[]', notiz TEXT NOT NULL DEFAULT '', grund TEXT NOT NULL DEFAULT '', entschieden TEXT,
  kriterium TEXT NOT NULL DEFAULT '', faellig TEXT NOT NULL DEFAULT '', bedient_von TEXT NOT NULL DEFAULT '',
  go_sha256 TEXT NOT NULL DEFAULT '', go_von TEXT NOT NULL DEFAULT '', go_zeit TEXT NOT NULL DEFAULT '', go_planung TEXT NOT NULL DEFAULT '',
  go_widerrufen TEXT NOT NULL DEFAULT '', go_widerruf_von TEXT NOT NULL DEFAULT '', go_widerruf_grund TEXT NOT NULL DEFAULT '', go_pruefung TEXT NOT NULL DEFAULT '', wirkung TEXT NOT NULL DEFAULT '');
CREATE TABLE befunde (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, runde INTEGER NOT NULL, art TEXT NOT NULL, kriterium TEXT NOT NULL, beleg TEXT NOT NULL,
  text TEXT NOT NULL, sicherheit INTEGER NOT NULL, agent TEXT NOT NULL, ts TEXT NOT NULL, geschlossen TEXT);
CREATE TABLE bericht_vormerkungen (
  story TEXT PRIMARY KEY, runde INTEGER NOT NULL, agent TEXT NOT NULL, instanz TEXT, fence INTEGER NOT NULL, zusammenfassung TEXT NOT NULL,
  belege TEXT NOT NULL, plan TEXT NOT NULL, entscheidung TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL, schritt TEXT NOT NULL DEFAULT '');
CREATE TABLE berichte (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, runde INTEGER NOT NULL, agent TEXT NOT NULL, instanz TEXT, fence INTEGER NOT NULL,
  zusammenfassung TEXT NOT NULL, belege TEXT NOT NULL, fertig INTEGER NOT NULL, ts TEXT NOT NULL);
CREATE TABLE berichtsstaende (
  story TEXT NOT NULL, runde INTEGER NOT NULL, produkt TEXT NOT NULL, commit_hash TEXT NOT NULL, bericht TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (story, runde, produkt));
CREATE TABLE buchungen (
  id TEXT PRIMARY KEY, run TEXT NOT NULL, agent TEXT NOT NULL, team TEXT NOT NULL, einheit TEXT NOT NULL, story TEXT NOT NULL, ziel TEXT NOT NULL, kette TEXT NOT NULL,
  topf TEXT NOT NULL, modell TEXT NOT NULL, input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, cache_read INTEGER NOT NULL, cache_creation INTEGER NOT NULL,
  kosten_usd REAL NOT NULL, ts TEXT NOT NULL);
CREATE TABLE dauerauftraege (
  id TEXT PRIMARY KEY, umfang TEXT NOT NULL, von TEXT NOT NULL, beginn TEXT NOT NULL, ende TEXT NOT NULL DEFAULT '', notiz TEXT NOT NULL DEFAULT '',
  erteilt TEXT NOT NULL, widerrufen TEXT NOT NULL DEFAULT '', widerruf_von TEXT NOT NULL DEFAULT '', widerruf_grund TEXT NOT NULL DEFAULT '', akteur TEXT NOT NULL DEFAULT '', widerruf_akteur TEXT NOT NULL DEFAULT '', herkunft TEXT NOT NULL DEFAULT '', widerruf_herkunft TEXT NOT NULL DEFAULT '');
CREATE TABLE dauerauftrag_planfreigabe (id TEXT PRIMARY KEY, einheit TEXT NOT NULL, hoechst_usd REAL NOT NULL);
CREATE TABLE durchlaeufe (
  id TEXT PRIMARY KEY, prozess TEXT NOT NULL, prozess_version INTEGER NOT NULL, story TEXT NOT NULL, kette TEXT NOT NULL, gestartet_von TEXT NOT NULL, start TEXT NOT NULL,
  ende TEXT, beendet_von TEXT, ergebnis TEXT, freigabe TEXT, tokens INTEGER, kosten_usd REAL);
CREATE TABLE einarbeitungen (
  id TEXT NOT NULL, story TEXT NOT NULL, runde INTEGER NOT NULL, produkt TEXT NOT NULL, von_commit TEXT NOT NULL, nach_commit TEXT NOT NULL,
  main_sha TEXT NOT NULL, zeit TEXT NOT NULL, PRIMARY KEY (id, produkt));
CREATE TABLE einschraenkungen (id TEXT PRIMARY KEY, art TEXT NOT NULL, ziel TEXT NOT NULL, grund TEXT NOT NULL, von TEXT NOT NULL, status TEXT NOT NULL, ts TEXT NOT NULL, aufgehoben_von TEXT, aufgehoben_ts TEXT);
CREATE TABLE eintraege (
  id TEXT PRIMARY KEY, ebene TEXT NOT NULL, parent TEXT, fuer_wen TEXT NOT NULL, was TEXT NOT NULL, wozu TEXT NOT NULL,
  konsequenz TEXT NOT NULL, qualitaet TEXT NOT NULL, einheit TEXT, team TEXT, etappe TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL, ersteller TEXT NOT NULL, erstellt TEXT NOT NULL, geaendert TEXT NOT NULL,
  claim_agent TEXT, claim_instanz TEXT, claim_ablauf TEXT, fence INTEGER NOT NULL DEFAULT 0,
  bericht_fertig INTEGER NOT NULL DEFAULT 0, runde INTEGER NOT NULL DEFAULT 1, abgenommen_von TEXT,
  sprint TEXT, nachgeplant INTEGER NOT NULL DEFAULT 0, auto_rueckgaben INTEGER NOT NULL DEFAULT 0, rote_folge INTEGER NOT NULL DEFAULT 0,
  warte_rueckgaben INTEGER NOT NULL DEFAULT 0, deckel_seit TEXT NOT NULL DEFAULT '', planung TEXT NOT NULL DEFAULT '',
  etappe_sprint TEXT NOT NULL DEFAULT '', korrektur_von TEXT NOT NULL DEFAULT '', aendert TEXT NOT NULL DEFAULT '', braucht TEXT NOT NULL DEFAULT '', erzeugt TEXT NOT NULL DEFAULT '');
CREATE TABLE eintrag_aenderungen (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, feld TEXT NOT NULL, vorher TEXT NOT NULL, nachher TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE entscheidung_belege (id TEXT PRIMARY KEY, quellen TEXT NOT NULL, bezug TEXT NOT NULL);
CREATE TABLE entscheidung_nutzung (
  entscheidung TEXT PRIMARY KEY, story TEXT NOT NULL, schritt TEXT NOT NULL, gegenstand TEXT NOT NULL DEFAULT '', agent TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE entscheidungen (
  id TEXT PRIMARY KEY, ebene TEXT NOT NULL, titel TEXT NOT NULL, optionen TEXT NOT NULL, entscheidung TEXT NOT NULL, begruendung TEXT NOT NULL, erwartung TEXT NOT NULL, stichtag TEXT NOT NULL, agent TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE etappen_zeiten (planung TEXT NOT NULL, etappe INTEGER NOT NULL, start TEXT NOT NULL, ende TEXT, PRIMARY KEY (planung, etappe));
CREATE TABLE fachreviews (
  id TEXT PRIMARY KEY, story TEXT NOT NULL, runde INTEGER NOT NULL, review TEXT NOT NULL, produkt TEXT NOT NULL, commit_hash TEXT NOT NULL,
  agent TEXT NOT NULL, ergebnis TEXT NOT NULL, befunde TEXT NOT NULL, ts TEXT NOT NULL, auftrag TEXT NOT NULL DEFAULT '');
CREATE TABLE feature_teams (feature TEXT NOT NULL, team TEXT NOT NULL, PRIMARY KEY (feature, team));
CREATE TABLE feature_wache (
  feature TEXT PRIMARY KEY, seit TEXT NOT NULL, durchgaenge INTEGER NOT NULL DEFAULT 0, t_po_geweckt TEXT NOT NULL DEFAULT '', e_po_geweckt TEXT NOT NULL DEFAULT '');
CREATE TABLE fortsetzungen (
  id TEXT PRIMARY KEY, story TEXT NOT NULL, runde INTEGER NOT NULL, grenze INTEGER NOT NULL,
  entscheidung TEXT UNIQUE, von TEXT NOT NULL, grund TEXT NOT NULL,
  halt TEXT NOT NULL, marken TEXT NOT NULL, zaehlt INTEGER NOT NULL, ts TEXT NOT NULL);
CREATE TABLE freigaben (
  id TEXT PRIMARY KEY, art TEXT NOT NULL, gegenstand TEXT NOT NULL, was TEXT NOT NULL, warum TEXT NOT NULL, risiko TEXT NOT NULL, rollback TEXT NOT NULL, nachweis TEXT NOT NULL,
  von TEXT NOT NULL, status TEXT NOT NULL, mensch TEXT, grund TEXT, vorher TEXT, erstellt TEXT NOT NULL, entschieden TEXT, weg TEXT NOT NULL DEFAULT '', antrag_akteur TEXT NOT NULL DEFAULT '', akteur TEXT NOT NULL DEFAULT '', antrag_herkunft TEXT NOT NULL DEFAULT '', herkunft TEXT NOT NULL DEFAULT '');
CREATE TABLE go_ablagen (
  id TEXT PRIMARY KEY, aussenschritt TEXT NOT NULL, ort TEXT NOT NULL, dateien TEXT NOT NULL, bytes INTEGER NOT NULL, paket_sha256 TEXT NOT NULL,
  go_von TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL, akteur TEXT NOT NULL DEFAULT '', herkunft TEXT NOT NULL DEFAULT '');
CREATE TABLE go_pruefungen (id TEXT PRIMARY KEY, planung TEXT NOT NULL, ergebnis TEXT NOT NULL, notiz TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE impuls_antworten (
  impuls TEXT NOT NULL, ebene TEXT NOT NULL, bezug TEXT NOT NULL, antwort TEXT NOT NULL, text TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (impuls, ebene, bezug));
CREATE TABLE ketten (id TEXT PRIMARY KEY, auftrag TEXT NOT NULL, auftraggeber TEXT NOT NULL, teams TEXT NOT NULL, ansprechpartner TEXT NOT NULL, regelwerk TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE konsultationen (id TEXT PRIMARY KEY, vorgabe TEXT NOT NULL, story TEXT NOT NULL, agent TEXT NOT NULL, run TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE kosten (posten TEXT PRIMARY KEY, art TEXT NOT NULL, jahreswert_eur REAL NOT NULL, gesetzt_von TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE kriterien (
  eintrag TEXT NOT NULL, schluessel TEXT NOT NULL, version INTEGER NOT NULL, messbar TEXT NOT NULL, pruefart TEXT NOT NULL,
  gesetzt_von TEXT NOT NULL, ts TEXT NOT NULL, pruefung TEXT NOT NULL DEFAULT '', misst TEXT NOT NULL DEFAULT '', ort TEXT NOT NULL DEFAULT '', stufe TEXT NOT NULL DEFAULT '', messung TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (eintrag, schluessel, version));
CREATE TABLE kriterium_antraege (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, schluessel TEXT NOT NULL, version_alt INTEGER NOT NULL, messbar TEXT NOT NULL, pruefart TEXT NOT NULL,
  pruefung TEXT NOT NULL DEFAULT '', misst TEXT NOT NULL DEFAULT '', ort TEXT NOT NULL DEFAULT '', grund TEXT NOT NULL, art TEXT NOT NULL, von TEXT NOT NULL,
  e_po TEXT NOT NULL DEFAULT '', e_po_ts TEXT NOT NULL DEFAULT '', pruefzelle TEXT NOT NULL DEFAULT '', pruefzelle_ts TEXT NOT NULL DEFAULT '',
  freigabe TEXT NOT NULL DEFAULT '', status TEXT NOT NULL, version_neu INTEGER NOT NULL DEFAULT 0, ablehnung TEXT NOT NULL DEFAULT '',
  entschieden TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL, stufe TEXT NOT NULL DEFAULT '', messung TEXT NOT NULL DEFAULT '');
CREATE TABLE kriterium_ergebnisse (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, schluessel TEXT NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL,
  wert TEXT NOT NULL DEFAULT '', soll TEXT NOT NULL DEFAULT '', quelle TEXT NOT NULL, bezug TEXT NOT NULL DEFAULT '',
  produkt TEXT NOT NULL DEFAULT '', commit_hash TEXT NOT NULL DEFAULT '', beleg TEXT NOT NULL, notiz TEXT NOT NULL DEFAULT '',
  von TEXT NOT NULL, ts TEXT NOT NULL,
  runde INTEGER);
CREATE TABLE kriterium_traeger (
  eintrag TEXT NOT NULL, schluessel TEXT NOT NULL, version INTEGER NOT NULL, traeger TEXT NOT NULL, traeger_version INTEGER NOT NULL,
  von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (eintrag, schluessel, traeger));
CREATE TABLE kriterium_zurueckgestellt (
  planung TEXT NOT NULL, kriterium TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (planung, kriterium));
CREATE TABLE laeufe (
  run TEXT PRIMARY KEY, agent TEXT NOT NULL, instanz TEXT NOT NULL, modell TEXT NOT NULL, org_version TEXT NOT NULL, story TEXT NOT NULL, kette TEXT NOT NULL,
  ziel TEXT NOT NULL, topf TEXT NOT NULL, einheit TEXT NOT NULL, team TEXT NOT NULL, start TEXT NOT NULL, ende TEXT NOT NULL, dauer_ms INTEGER NOT NULL,
  turns INTEGER NOT NULL, kosten_usd REAL NOT NULL, is_error INTEGER NOT NULL, permission_denials TEXT NOT NULL, art TEXT NOT NULL DEFAULT '', modell_grund TEXT NOT NULL DEFAULT '');
CREATE TABLE massnahmen (
  id TEXT PRIMARY KEY, ebene TEXT NOT NULL, bezug TEXT NOT NULL, was TEXT NOT NULL, akteur TEXT NOT NULL, frist TEXT NOT NULL, status TEXT NOT NULL, notiz TEXT NOT NULL,
  von TEXT NOT NULL, erstellt TEXT NOT NULL, geaendert TEXT NOT NULL);
CREATE TABLE merge_release (
  story TEXT PRIMARY KEY, runde INTEGER NOT NULL, beginn TEXT NOT NULL, bis TEXT NOT NULL, produkte TEXT NOT NULL,
  aktiv INTEGER NOT NULL DEFAULT 1, verfallen INTEGER NOT NULL DEFAULT 0);
CREATE TABLE merge_reservierungen (produkt TEXT PRIMARY KEY, story TEXT NOT NULL, runde INTEGER NOT NULL, bis TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE merge_warteschlange (story TEXT PRIMARY KEY, runde INTEGER NOT NULL, seit TEXT NOT NULL);
CREATE TABLE messlaeufe (
  id TEXT PRIMARY KEY, produkt TEXT NOT NULL, story TEXT NOT NULL, runde INTEGER NOT NULL, team TEXT NOT NULL, commit_hash TEXT NOT NULL,
  pruefung TEXT NOT NULL, zustand TEXT NOT NULL, grund TEXT NOT NULL DEFAULT '', angefordert_von TEXT NOT NULL, angefordert TEXT NOT NULL,
  begonnen TEXT, beendet TEXT, ausgabe TEXT NOT NULL DEFAULT '', befund TEXT NOT NULL DEFAULT '', dauer_ms INTEGER NOT NULL DEFAULT 0,
  auswahl TEXT NOT NULL DEFAULT '', definition TEXT NOT NULL DEFAULT '', ursprung TEXT NOT NULL DEFAULT '', umfeld TEXT NOT NULL DEFAULT '');
CREATE TABLE migrationen (name TEXT PRIMARY KEY, ts TEXT NOT NULL);
CREATE TABLE nachrichten (
  id TEXT PRIMARY KEY, von TEXT NOT NULL, an TEXT NOT NULL, code TEXT NOT NULL, decke TEXT NOT NULL, vorgang TEXT NOT NULL, frist TEXT NOT NULL,
  fingerprint TEXT NOT NULL, status TEXT NOT NULL, prio INTEGER NOT NULL DEFAULT 0, inhalt TEXT, extern INTEGER NOT NULL DEFAULT 0,
  erstellt TEXT NOT NULL, erledigt_code TEXT, erledigt_ts TEXT, trace_id TEXT NOT NULL DEFAULT '', antwort_auf TEXT NOT NULL DEFAULT '');
CREATE TABLE nachrichten_journal (lfd INTEGER PRIMARY KEY, nachricht TEXT NOT NULL, ereignis TEXT NOT NULL CHECK (ereignis IN ('eingang', 'bestand', 'inhalt')), von TEXT NOT NULL, an TEXT NOT NULL, code TEXT NOT NULL, vorgang TEXT NOT NULL, inhalt_sha256 TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL);
CREATE TABLE nachweis_kopf (id INTEGER PRIMARY KEY CHECK (id = 1), seq INTEGER NOT NULL, hash TEXT NOT NULL);
CREATE TABLE nicht_betroffen (planung TEXT NOT NULL, ziel TEXT NOT NULL, einheit TEXT NOT NULL, grund TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (planung, ziel, einheit));
CREATE TABLE plaene (
  ebene TEXT NOT NULL, bezug TEXT NOT NULL, topf TEXT NOT NULL, betrag_eur REAL NOT NULL, gesetzt_von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (ebene, bezug, topf));
CREATE TABLE planfreigaben_dauerauftrag (
  freigabe TEXT PRIMARY KEY, dauerauftrag TEXT NOT NULL, planung TEXT NOT NULL, einheit TEXT NOT NULL, betrag_usd REAL NOT NULL, hoechst_usd REAL NOT NULL,
  rechnung TEXT NOT NULL, ts TEXT NOT NULL, gemeldet TEXT NOT NULL DEFAULT '');
CREATE TABLE planung_fertig (planung TEXT NOT NULL, ebene TEXT NOT NULL, bezug TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (planung, ebene, bezug));
CREATE TABLE planung_impulse (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, art TEXT NOT NULL, grund TEXT NOT NULL, von TEXT NOT NULL, freigabe TEXT, staende TEXT NOT NULL, ts TEXT NOT NULL, antrag TEXT);
CREATE TABLE planung_ziele (ziel TEXT PRIMARY KEY, planung TEXT NOT NULL);
CREATE TABLE planung_ziele_verlauf (ziel TEXT NOT NULL, planung TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (ziel, planung));
CREATE TABLE planungen (
  id TEXT PRIMARY KEY, status TEXT NOT NULL, etappen INTEGER NOT NULL, aktive_etappe INTEGER NOT NULL DEFAULT 0,
  gestartet_von TEXT NOT NULL, erstellt TEXT NOT NULL, geaendert TEXT NOT NULL, freigabe TEXT,
  go_vorab TEXT NOT NULL DEFAULT '', go_vorab_von TEXT NOT NULL DEFAULT '', go_vorab_ts TEXT NOT NULL DEFAULT '', go_vorab_grund TEXT NOT NULL DEFAULT '',
  go_vorab_pruefung TEXT NOT NULL DEFAULT '', go_vorab_widerruf_von TEXT NOT NULL DEFAULT '', go_vorab_widerruf_ts TEXT NOT NULL DEFAULT '',
  go_vorab_widerruf_grund TEXT NOT NULL DEFAULT '', abdeckung TEXT NOT NULL DEFAULT 'pflicht', impuls_termin INTEGER NOT NULL DEFAULT 0, einheiten TEXT NOT NULL DEFAULT '', start_akteur TEXT NOT NULL DEFAULT '', go_vorab_akteur TEXT NOT NULL DEFAULT '', go_vorab_widerruf_akteur TEXT NOT NULL DEFAULT '', planfreigabe_akteur TEXT NOT NULL DEFAULT '', zurueckstellung_akteur TEXT NOT NULL DEFAULT '', fortschreibung_akteur TEXT NOT NULL DEFAULT '', start_herkunft TEXT NOT NULL DEFAULT '', go_vorab_herkunft TEXT NOT NULL DEFAULT '', go_vorab_widerruf_herkunft TEXT NOT NULL DEFAULT '', planfreigabe_herkunft TEXT NOT NULL DEFAULT '', zurueckstellung_herkunft TEXT NOT NULL DEFAULT '', fortschreibung_herkunft TEXT NOT NULL DEFAULT '', story_vorlage TEXT NOT NULL DEFAULT 'pflicht');
CREATE TABLE prozesse (
  id TEXT NOT NULL, version INTEGER NOT NULL, name TEXT NOT NULL, art TEXT NOT NULL, schritte TEXT NOT NULL, vier_augen INTEGER NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (id, version));
CREATE TABLE prueflaeufe (
  id TEXT PRIMARY KEY, story TEXT NOT NULL, runde INTEGER NOT NULL, kriterium TEXT NOT NULL, version INTEGER NOT NULL, pruefung TEXT NOT NULL,
  produkt TEXT NOT NULL, commit_hash TEXT NOT NULL, ergebnis TEXT NOT NULL, grund TEXT NOT NULL, ausgabe TEXT NOT NULL, dauer_ms INTEGER NOT NULL, ts TEXT NOT NULL);
CREATE TABLE pruefungen (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, runde INTEGER NOT NULL, stufe TEXT NOT NULL, agent TEXT NOT NULL, notiz TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE regeln (id TEXT PRIMARY KEY, regel TEXT NOT NULL, gilt_fuer TEXT NOT NULL, festgelegt_von TEXT NOT NULL, beantragt_von TEXT NOT NULL, status TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE release_kennzeichen (eintrag TEXT PRIMARY KEY, von TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE rueckgaben (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, runde INTEGER NOT NULL, art TEXT NOT NULL, kriterium TEXT NOT NULL DEFAULT '',
  automatisch INTEGER NOT NULL DEFAULT 0, grund TEXT NOT NULL DEFAULT '', von TEXT NOT NULL, ts TEXT NOT NULL,
  ursache TEXT NOT NULL DEFAULT 'ohne');
CREATE TABLE schaetz_zaehlbeginn (planung TEXT NOT NULL, von TEXT NOT NULL, ab_termin INTEGER NOT NULL, PRIMARY KEY (planung, von));
CREATE TABLE schritt_bindungen (
  schritt TEXT NOT NULL, story TEXT NOT NULL, runde INTEGER NOT NULL, misst TEXT NOT NULL, person TEXT NOT NULL, schluessel TEXT NOT NULL,
  version INTEGER NOT NULL, ohne_arbeitsbaum INTEGER NOT NULL, stand TEXT NOT NULL, status TEXT NOT NULL, wert TEXT NOT NULL DEFAULT '',
  beleg TEXT NOT NULL DEFAULT '', herkunft TEXT NOT NULL, PRIMARY KEY (schritt, schluessel));
CREATE TABLE sperren (agent TEXT NOT NULL, gegenstand TEXT NOT NULL, run TEXT NOT NULL, ablauf TEXT NOT NULL, PRIMARY KEY (agent, gegenstand));
CREATE TABLE sprints (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, team TEXT NOT NULL, etappe INTEGER NOT NULL, nummer INTEGER NOT NULL,
  schaetzung_h REAL, schaetz_termin TEXT, nachgeplant INTEGER NOT NULL DEFAULT 0, von TEXT NOT NULL, erstellt TEXT NOT NULL);
CREATE TABLE story_vorgaenger (story TEXT NOT NULL, vorgaengerin TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (story, vorgaengerin));
CREATE TABLE struktur_posten (id TEXT PRIMARY KEY, agent TEXT NOT NULL, einheit TEXT NOT NULL, topf TEXT NOT NULL, von TEXT NOT NULL, run TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE subagent_laeufe (lauf TEXT NOT NULL, subagent TEXT NOT NULL, typ TEXT NOT NULL, agent TEXT NOT NULL, modell_hoechstens TEXT NOT NULL DEFAULT '', start TEXT NOT NULL, ende TEXT NOT NULL DEFAULT '', gebucht TEXT NOT NULL DEFAULT '', PRIMARY KEY (lauf, subagent));
CREATE TABLE takt_durchgang (id INTEGER PRIMARY KEY CHECK (id = 1), nummer INTEGER NOT NULL, ts TEXT NOT NULL);
CREATE TABLE takt_versuche (schluessel TEXT PRIMARY KEY, zustand TEXT NOT NULL, anzahl INTEGER NOT NULL, gemeldet INTEGER NOT NULL DEFAULT 0);
CREATE TABLE termine (
  id TEXT PRIMARY KEY, thema TEXT NOT NULL, story TEXT NOT NULL, runden INTEGER NOT NULL, teilnehmer TEXT NOT NULL, zeitpunkt TEXT NOT NULL,
  verschiebungen INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL, von TEXT NOT NULL, erstellt TEXT NOT NULL,
  planung TEXT NOT NULL DEFAULT '', ende TEXT NOT NULL DEFAULT '', werte TEXT NOT NULL DEFAULT '');
CREATE TABLE verben (
  id TEXT PRIMARY KEY, verb TEXT NOT NULL, gegenstand TEXT NOT NULL, kette TEXT NOT NULL, lauf TEXT NOT NULL, einheit TEXT NOT NULL, grund TEXT NOT NULL, daten TEXT NOT NULL,
  agent TEXT NOT NULL, instanz TEXT NOT NULL, status TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE verwerfungen (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, betroffen TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE verwerfungen_vorgemerkt (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, run TEXT NOT NULL, agent TEXT NOT NULL, status TEXT NOT NULL,
  verwerfung TEXT NOT NULL DEFAULT '', abbruch TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL, erledigt TEXT);
CREATE TABLE wartezeiten (
  gegenstand TEXT NOT NULL, grund TEXT NOT NULL, von_durchgang INTEGER NOT NULL, bis_durchgang INTEGER NOT NULL, von TEXT NOT NULL, bis TEXT NOT NULL);
CREATE TABLE wochenbudget_meldungen (
  einheit TEXT NOT NULL, woche TEXT NOT NULL, plan_usd REAL NOT NULL, ist_usd REAL NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (einheit, woche, plan_usd));
CREATE TABLE wochenbudgets (
  einheit TEXT NOT NULL, woche TEXT NOT NULL, betrag_usd REAL NOT NULL, gesetzt_von TEXT NOT NULL, ts TEXT NOT NULL, akteur TEXT NOT NULL DEFAULT '', herkunft TEXT NOT NULL DEFAULT '', PRIMARY KEY (einheit, woche));
CREATE TABLE zaehler (name TEXT PRIMARY KEY, wert INTEGER NOT NULL);
CREATE TABLE ziel_budgets (
  ziel TEXT NOT NULL, planung TEXT NOT NULL, topf TEXT NOT NULL, betrag_eur REAL NOT NULL, gesetzt_von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (ziel, planung, topf));
CREATE TABLE zustimmungen (
  id TEXT PRIMARY KEY, produkt TEXT NOT NULL, version TEXT NOT NULL, commit_hash TEXT NOT NULL, org_version TEXT NOT NULL,
  basis_commit TEXT NOT NULL, basis_version TEXT NOT NULL, story TEXT NOT NULL, pfade TEXT NOT NULL, regeln TEXT NOT NULL,
  ergebnis TEXT NOT NULL, freigabe TEXT, auftrag TEXT NOT NULL DEFAULT '', begruendung TEXT NOT NULL,
  agent TEXT NOT NULL, run TEXT NOT NULL, ts TEXT NOT NULL, mensch TEXT, entschieden TEXT);
CREATE TABLE zustimmungslaeufe (
  id TEXT PRIMARY KEY, produkt TEXT NOT NULL, commit_hash TEXT NOT NULL, pruefung TEXT NOT NULL, zustand TEXT NOT NULL, grund TEXT NOT NULL DEFAULT '',
  angefordert_von TEXT NOT NULL, angefordert TEXT NOT NULL, begonnen TEXT, beendet TEXT, ausgabe TEXT NOT NULL DEFAULT '', dauer_ms INTEGER NOT NULL DEFAULT 0, messlauf TEXT NOT NULL DEFAULT '');
CREATE INDEX architekt_auftraege_referenz ON architekt_auftraege (referenz);
CREATE INDEX aussen_uebernahmen_story ON aussen_uebernahmen (story);
CREATE INDEX aussenschritte_bezug ON aussenschritte (bezug, status);
CREATE INDEX einarbeitungen_story ON einarbeitungen (story, runde, produkt, nach_commit);
CREATE INDEX eintrag_aenderungen_eintrag ON eintrag_aenderungen (eintrag);
CREATE INDEX entscheidung_nutzung_story ON entscheidung_nutzung (story, schritt);
CREATE INDEX fachreviews_story ON fachreviews (story, runde, review, produkt);
CREATE INDEX fortsetzungen_story ON fortsetzungen (story);
CREATE INDEX go_ablagen_aussenschritt ON go_ablagen (aussenschritt);
CREATE INDEX go_pruefungen_planung ON go_pruefungen (planung);
CREATE INDEX kriterium_antraege_eintrag ON kriterium_antraege (eintrag, schluessel, status);
CREATE INDEX kriterium_ergebnisse_kriterium ON kriterium_ergebnisse (eintrag, schluessel, version);
CREATE INDEX kriterium_traeger_traeger ON kriterium_traeger (traeger);
CREATE INDEX messlaeufe_commit ON messlaeufe (commit_hash, pruefung);
CREATE INDEX messlaeufe_story ON messlaeufe (story, pruefung);
CREATE INDEX messlaeufe_zustand ON messlaeufe (zustand);
CREATE INDEX nachrichten_an ON nachrichten (an, status);
CREATE UNIQUE INDEX nachrichten_journal_ankunft ON nachrichten_journal (nachricht) WHERE ereignis IN ('eingang', 'bestand');
CREATE INDEX nachrichten_journal_nachricht ON nachrichten_journal (nachricht);
CREATE INDEX prueflaeufe_story ON prueflaeufe (story, runde, kriterium, version, produkt);
CREATE INDEX rueckgaben_eintrag ON rueckgaben (eintrag);
CREATE INDEX story_vorgaenger_vorgaengerin ON story_vorgaenger (vorgaengerin);
CREATE INDEX verwerfungen_eintrag ON verwerfungen (eintrag);
CREATE INDEX verwerfungen_vorgemerkt_status ON verwerfungen_vorgemerkt (status, eintrag);
CREATE INDEX wartezeiten_gegenstand ON wartezeiten (gegenstand, grund, bis_durchgang);
CREATE INDEX zustimmungen_commit ON zustimmungen (commit_hash, basis_commit);
CREATE INDEX zustimmungslaeufe_commit ON zustimmungslaeufe (commit_hash, pruefung);
CREATE INDEX zustimmungslaeufe_zustand ON zustimmungslaeufe (zustand);
CREATE TRIGGER nachrichten_journal_kein_delete BEFORE DELETE ON nachrichten_journal BEGIN SELECT RAISE(ABORT, 'journal_nur_anhaengen'); END;
CREATE TRIGGER nachrichten_journal_kein_update BEFORE UPDATE ON nachrichten_journal BEGIN SELECT RAISE(ABORT, 'journal_nur_anhaengen'); END;
-- Zeilen (erfunden).
INSERT INTO abdeckung_migration (planung, status, abdeckung, marken, ts, nachweis) VALUES ('PL-1', 'abgeschlossen', 'alt', '[]', '2026-11-20T10:00:00+00:00', 1);
INSERT INTO abhaengigkeiten (id, planung, von_feature, auf_feature, grund, status, angefragt_von, erstellt) VALUES ('AB-1', 'PL-1', 'F-2', 'F-3', 'Testgrund', 'offen', 'einheit-a-po', '2026-11-20T10:00:00+00:00');
INSERT INTO architekt_auftraege (run, weg, referenz, auftraggeber, auftrag_sha256, ts) VALUES ('R-1', 'terminal', 'DA-1', 'gruender', 'aa00', '2026-11-20T10:00:00+00:00');
INSERT INTO aussen_uebernahmen (id, aussenschritt, datei, story, ziel, bytes, sha256, agent, ts) VALUES ('AU-1', 'AS-1', 'messung.txt', 'S-4', 'messung.txt', 12, 'bb00', 'a1-autor-1', '2026-11-20T10:00:00+00:00');
INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt, mensch) VALUES ('AS-1', 'messung', 'S-4', 'Testzweck', 'Testergebnis', 'gruender', 'paket/AS-1', '[]', 'cc00', 'abgeschlossen', 'a1-po', '2026-11-20T10:00:00+00:00', 'gruender');
INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts) VALUES ('BF-1', 'S-4', 1, 'einwand', 'k1', 'beleg.txt', 'Testbefund', 80, 'a1-teamcoach', '2026-11-20T10:00:00+00:00');
INSERT INTO bericht_vormerkungen (story, runde, agent, fence, zusammenfassung, belege, plan, ts) VALUES ('S-4', 1, 'a1-autor-1', 1, 'Testbericht', '[]', '{}', '2026-11-20T10:00:00+00:00');
INSERT INTO berichte (id, eintrag, runde, agent, fence, zusammenfassung, belege, fertig, ts) VALUES ('BE-1', 'S-4', 1, 'a1-autor-1', 1, 'Testbericht', '[]', 1, '2026-11-20T10:00:00+00:00');
INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES ('S-4', 1, 'organisation', 'dd00', 'BE-1', '2026-11-20T10:00:00+00:00');
INSERT INTO buchungen (id, run, agent, team, einheit, story, ziel, kette, topf, modell, input_tokens, output_tokens, cache_read, cache_creation, kosten_usd, ts) VALUES ('B-1', 'R-2', 'a1-autor-1', 'A1', 'A', 'S-4', 'Z-1', 'K4', 'betrieb', 'claude-sonnet-5-5', 100, 50, 0, 0, 0.25, '2026-11-20T10:00:00+00:00');
INSERT INTO dauerauftraege (id, umfang, von, beginn, erteilt) VALUES ('DA-1', 'planfreigabe', 'gruender', '2026-11-20', '2026-11-20T10:00:00+00:00');
INSERT INTO dauerauftrag_planfreigabe (id, einheit, hoechst_usd) VALUES ('DA-1', 'A', 10.0);
INSERT INTO durchlaeufe (id, prozess, prozess_version, story, kette, gestartet_von, start) VALUES ('D-1', 'P-1', 1, 'S-4', 'K4', 'a1-po', '2026-11-20T10:00:00+00:00');
INSERT INTO einarbeitungen (id, story, runde, produkt, von_commit, nach_commit, main_sha, zeit) VALUES ('EA-1', 'S-4', 1, 'organisation', 'ee00', 'ee01', 'ee02', '2026-11-20T10:00:00+00:00');
INSERT INTO einschraenkungen (id, art, ziel, grund, von, status, ts) VALUES ('EI-1', 'restrict', 'a1-autor-2', 'Testgrund', 'einheit-a-po', 'aufgehoben', '2026-11-20T10:00:00+00:00');
INSERT INTO eintraege (id, ebene, parent, fuer_wen, was, wozu, konsequenz, qualitaet, einheit, team, status, ersteller, erstellt, geaendert) VALUES ('S-4', 'story', 'F-2', 'T-PO', 'Testwas', 'Testwozu', 'Testkonsequenz', 'Testqualität', 'A', 'A1', 'abgenommen', 'a1-po', '2026-11-20T10:00:00+00:00', '2026-11-20T10:00:00+00:00');
INSERT INTO eintrag_aenderungen (id, eintrag, feld, vorher, nachher, von, ts) VALUES ('EAE-1', 'S-4', 'was', 'alt', 'neu', 'a1-po', '2026-11-20T10:00:00+00:00');
INSERT INTO entscheidung_belege (id, quellen, bezug) VALUES ('E-1', '[]', 'S-4');
INSERT INTO entscheidung_nutzung (entscheidung, story, schritt, agent, ts) VALUES ('E-1', 'S-4', 'bericht', 'a1-autor-1', '2026-11-20T10:00:00+00:00');
INSERT INTO entscheidungen (id, ebene, titel, optionen, entscheidung, begruendung, erwartung, stichtag, agent, ts) VALUES ('E-1', 'team', 'Testtitel', '["a","b"]', 'a', 'Testgrund', 'Testerwartung', '2026-12-01', 'a1-po', '2026-11-20T10:00:00+00:00');
INSERT INTO etappen_zeiten (planung, etappe, start) VALUES ('PL-1', 1, '2026-11-20T10:00:00+00:00');
INSERT INTO fachreviews (id, story, runde, review, produkt, commit_hash, agent, ergebnis, befunde, ts) VALUES ('FR-1', 'S-4', 1, 'security', 'organisation', 'dd00', 'qs-pruefer-1', 'ok', '[]', '2026-11-20T10:00:00+00:00');
INSERT INTO feature_teams (feature, team) VALUES ('F-2', 'A1');
INSERT INTO feature_wache (feature, seit) VALUES ('F-2', '2026-11-20T10:00:00+00:00');
INSERT INTO fortsetzungen (id, story, runde, grenze, entscheidung, von, grund, halt, marken, zaehlt, ts) VALUES ('FO-1', 'S-4', 1, 3, 'E-1', 'a1-po', 'Testgrund', 'deckel', '[]', 1, '2026-11-20T10:00:00+00:00');
INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) VALUES ('FG-1', 'planfreigabe', 'PL-1', 'Testwas', 'Testwarum', 'gering', 'keiner', 'beleg', 'stabs-agent', 'erteilt', '2026-11-20T10:00:00+00:00');
INSERT INTO go_ablagen (id, aussenschritt, ort, dateien, bytes, paket_sha256, go_von, mensch, ts) VALUES ('GA-1', 'AS-1', 'ablage/AS-1', '[]', 0, 'cc00', 'gruender', 'gruender', '2026-11-20T10:00:00+00:00');
INSERT INTO go_pruefungen (id, planung, ergebnis, notiz, von, ts) VALUES ('GP-1', 'PL-1', 'ok', 'Testnotiz', 'stabs-agent', '2026-11-20T10:00:00+00:00');
INSERT INTO impuls_antworten (impuls, ebene, bezug, antwort, text, von, ts) VALUES ('I-1', 'team', 'A1', 'angenommen', 'Testtext', 'a1-po', '2026-11-20T10:00:00+00:00');
INSERT INTO ketten (id, auftrag, auftraggeber, teams, ansprechpartner, regelwerk, von, ts) VALUES ('KE-1', 'Testauftrag', 'einheit-a-po', '["A1"]', 'a1-po', 'standard', 'einheit-a-po', '2026-11-20T10:00:00+00:00');
INSERT INTO konsultationen (id, vorgabe, story, agent, run, ts) VALUES ('KO-1', 'V-1', 'S-4', 'a1-autor-1', 'R-2', '2026-11-20T10:00:00+00:00');
INSERT INTO kosten (posten, art, jahreswert_eur, gesetzt_von, ts) VALUES ('rechner', 'fix', 1200.0, 'gruender', '2026-11-20T10:00:00+00:00');
INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts, stufe) VALUES ('S-4', 'k1', 1, 'Muss: Test grün.', 'test', 'a1-po', '2026-11-20T10:00:00+00:00', 'muss');
INSERT INTO kriterium_antraege (id, eintrag, schluessel, version_alt, messbar, pruefart, grund, art, von, status, ts) VALUES ('KA-1', 'S-4', 'k1', 1, 'Muss: Test grün.', 'test', 'Testgrund', 'aendern', 'a1-po', 'abgelehnt', '2026-11-20T10:00:00+00:00');
INSERT INTO kriterium_ergebnisse (id, eintrag, schluessel, version, status, quelle, beleg, von, ts) VALUES ('KR-1', 'S-4', 'k1', 1, 'erfuellt', 'prueflauf', 'PL-L-1', 'plattform', '2026-11-20T10:00:00+00:00');
INSERT INTO kriterium_traeger (eintrag, schluessel, version, traeger, traeger_version, von, ts) VALUES ('Z-1', 'k1', 1, 'F-2', 1, 'einheit-a-po', '2026-11-20T10:00:00+00:00');
INSERT INTO kriterium_zurueckgestellt (planung, kriterium, grund, mensch, ts) VALUES ('PL-1', 'Z-1:k2', 'Testgrund', 'gruender', '2026-11-20T10:00:00+00:00');
INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, kosten_usd, is_error, permission_denials) VALUES ('R-2', 'a1-autor-1', 'i-1', 'claude-sonnet-5-5', '0.18.11', 'S-4', 'K4', 'Z-1', 'betrieb', 'A', 'A1', '2026-11-20T10:00:00+00:00', '2026-11-20T10:05:00+00:00', 300000, 12, 0.25, 0, '[]');
INSERT INTO massnahmen (id, ebene, bezug, was, akteur, frist, status, notiz, von, erstellt, geaendert) VALUES ('M-1', 'team', 'A1', 'Testmaßnahme', 'a1-teamcoach', '2026-12-01', 'offen', '', 'a1-teamcoach', '2026-11-20T10:00:00+00:00', '2026-11-20T10:00:00+00:00');
INSERT INTO merge_release (story, runde, beginn, bis, produkte) VALUES ('S-4', 1, '2026-11-20T10:00:00+00:00', '2026-11-20T11:00:00+00:00', '["organisation"]');
INSERT INTO merge_reservierungen (produkt, story, runde, bis, ts) VALUES ('organisation', 'S-4', 1, '2026-11-20T11:00:00+00:00', '2026-11-20T10:00:00+00:00');
INSERT INTO merge_warteschlange (story, runde, seit) VALUES ('S-5', 1, '2026-11-20T10:00:00+00:00');
INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert) VALUES ('ML-1', 'organisation', 'S-4', 1, 'A1', 'dd00', 'org-plattform', 'fertig', 'a1-autor-1', '2026-11-20T10:00:00+00:00');
INSERT INTO migrationen (name, ts) VALUES ('001_tabellen', '2026-11-01T08:00:00+00:00');
INSERT INTO migrationen (name, ts) VALUES ('002_spalten', '2026-11-01T08:00:00+00:00');
INSERT INTO nachrichten (id, von, an, code, decke, vorgang, frist, fingerprint, status, erstellt) VALUES ('N-1', 'a1-po', 'a1-autor-1', 'TASK.ASSIGN', 'auto', 'S-4', '2026-11-21T10:00:00+00:00', 'ff00', 'erledigt', '2026-11-20T10:00:00+00:00');
INSERT INTO nachrichten_journal (lfd, nachricht, ereignis, von, an, code, vorgang, ts) VALUES (1, 'N-1', 'eingang', 'a1-po', 'a1-autor-1', 'TASK.ASSIGN', 'S-4', '2026-11-20T10:00:00+00:00');
INSERT INTO nachweis_kopf (id, seq, hash) VALUES (1, 7, '0000000000000000000000000000000000000000000000000000000000000007');
INSERT INTO nicht_betroffen (planung, ziel, einheit, grund, von, ts) VALUES ('PL-1', 'Z-1', 'Q', 'Testgrund', 'einheit-q-po', '2026-11-20T10:00:00+00:00');
INSERT INTO plaene (ebene, bezug, topf, betrag_eur, gesetzt_von, ts) VALUES ('einheit', 'A', 'betrieb', 500.0, 'gruender', '2026-11-20T10:00:00+00:00');
INSERT INTO planfreigaben_dauerauftrag (freigabe, dauerauftrag, planung, einheit, betrag_usd, hoechst_usd, rechnung, ts) VALUES ('FG-1', 'DA-1', 'PL-1', 'A', 5.0, 10.0, '{}', '2026-11-20T10:00:00+00:00');
INSERT INTO planung_fertig (planung, ebene, bezug, von, ts) VALUES ('PL-1', 'einheit', 'A', 'einheit-a-po', '2026-11-20T10:00:00+00:00');
INSERT INTO planung_impulse (id, planung, art, grund, von, staende, ts) VALUES ('PI-1', 'PL-1', 'schnitt', 'Testgrund', 'gruender', '{}', '2026-11-20T10:00:00+00:00');
INSERT INTO planung_ziele (ziel, planung) VALUES ('Z-1', 'PL-1');
INSERT INTO planung_ziele_verlauf (ziel, planung, grund, mensch, ts) VALUES ('Z-1', 'PL-1', 'Testgrund', 'gruender', '2026-11-20T10:00:00+00:00');
INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert, abdeckung, story_vorlage) VALUES ('PL-1', 'abgeschlossen', 2, 'gruender', '2026-11-20T10:00:00+00:00', '2026-11-20T10:00:00+00:00', 'alt', 'alt');
INSERT INTO prozesse (id, version, name, art, schritte, vier_augen, von, ts) VALUES ('P-1', 1, 'Testprozess', 'team', '[]', 0, 'a1-teamcoach', '2026-11-20T10:00:00+00:00');
INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) VALUES ('PL-L-1', 'S-4', 1, 'k1', 1, 'test', 'organisation', 'dd00', 'gruen', '', '', 1000, '2026-11-20T10:00:00+00:00');
INSERT INTO pruefungen (id, eintrag, runde, stufe, agent, notiz, ts) VALUES ('PR-1', 'S-4', 1, 'team', 'a1-teamcoach', 'Testnotiz', '2026-11-20T10:00:00+00:00');
INSERT INTO regeln (id, regel, gilt_fuer, festgelegt_von, beantragt_von, status, ts) VALUES ('RG-1', 'Testregel', 'A', 'einheit-a-po', 'einheit-a-teamcoach', 'gilt', '2026-11-20T10:00:00+00:00');
INSERT INTO release_kennzeichen (eintrag, von, ts) VALUES ('S-4', 'a1-po', '2026-11-20T10:00:00+00:00');
INSERT INTO rueckgaben (id, eintrag, runde, art, von, ts) VALUES ('RU-1', 'S-4', 1, 'inhalt', 'a1-po', '2026-11-20T10:00:00+00:00');
INSERT INTO schaetz_zaehlbeginn (planung, von, ab_termin) VALUES ('PL-1', 'a1-po', 0);
INSERT INTO schritt_bindungen (schritt, story, runde, misst, person, schluessel, version, ohne_arbeitsbaum, stand, status, herkunft) VALUES ('SB-1', 'S-4', 1, 'T-UT', 'a1-autor-1', 'k1', 1, 0, 'dd00', 'erfuellt', 'bericht');
INSERT INTO sperren (agent, gegenstand, run, ablauf) VALUES ('a1-autor-1', 'S-5', 'R-2', '2026-11-20T11:00:00+00:00');
INSERT INTO sprints (id, planung, team, etappe, nummer, von, erstellt) VALUES ('SP-1', 'PL-1', 'A1', 1, 1, 'a1-po', '2026-11-20T10:00:00+00:00');
INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES ('S-5', 'S-4', 'a1-po', '2026-11-20T10:00:00+00:00');
INSERT INTO struktur_posten (id, agent, einheit, topf, von, run, ts) VALUES ('SPO-1', 'a1-autor-2', 'A', 'weiterentwicklung', 'einheit-a-po', 'R-2', '2026-11-20T10:00:00+00:00');
INSERT INTO subagent_laeufe (lauf, subagent, typ, agent, start) VALUES ('R-2', 'sub-1', 'Explore', 'a1-autor-1', '2026-11-20T10:01:00+00:00');
INSERT INTO takt_durchgang (id, nummer, ts) VALUES (1, 42, '2026-11-20T10:00:00+00:00');
INSERT INTO takt_versuche (schluessel, zustand, anzahl) VALUES ('umsetzung:S-5', 'offen', 1);
INSERT INTO termine (id, thema, story, runden, teilnehmer, zeitpunkt, status, von, erstellt) VALUES ('T-1', 'Testthema', 'S-4', 1, '["a1-po","a1-autor-1"]', '2026-11-21T09:00:00+00:00', 'beendet', 'a1-po', '2026-11-20T10:00:00+00:00');
INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) VALUES ('VB-1', 'retry', 'S-4', 'K5A', 'R-2', 'A', 'Testgrund', '{}', 'einheit-a-teamcoach', 'i-1', 'ausgefuehrt', '2026-11-20T10:00:00+00:00');
INSERT INTO verwerfungen (id, eintrag, grund, mensch, betroffen, ts) VALUES ('VW-1', 'S-6', 'Testgrund', 'gruender', '[]', '2026-11-20T10:00:00+00:00');
INSERT INTO verwerfungen_vorgemerkt (id, eintrag, grund, mensch, run, agent, status, ts) VALUES ('VV-1', 'S-6', 'Testgrund', 'gruender', 'R-2', 'a1-autor-1', 'erledigt', '2026-11-20T10:00:00+00:00');
INSERT INTO wartezeiten (gegenstand, grund, von_durchgang, bis_durchgang, von, bis) VALUES ('S-5', 'vorgaengerin', 40, 42, '2026-11-20T09:00:00+00:00', '2026-11-20T10:00:00+00:00');
INSERT INTO wochenbudget_meldungen (einheit, woche, plan_usd, ist_usd, ts) VALUES ('A', '2026-W47', 20.0, 21.5, '2026-11-20T10:00:00+00:00');
INSERT INTO wochenbudgets (einheit, woche, betrag_usd, gesetzt_von, ts) VALUES ('A', '2026-W47', 20.0, 'gruender', '2026-11-20T10:00:00+00:00');
INSERT INTO zaehler (name, wert) VALUES ('story', 6);
INSERT INTO ziel_budgets (ziel, planung, topf, betrag_eur, gesetzt_von, ts) VALUES ('Z-1', 'PL-1', 'betrieb', 300.0, 'gruender', '2026-11-20T10:00:00+00:00');
INSERT INTO zustimmungen (id, produkt, version, commit_hash, org_version, basis_commit, basis_version, story, pfade, regeln, ergebnis, begruendung, agent, run, ts) VALUES ('ZU-1', 'organisation', '0.18.11', 'dd00', '0.18.11', 'dc00', '0.18.10', 'S-4', '[]', '[]', 'zugestimmt', 'Testbegründung', 'unternehmensarchitekt', 'R-1', '2026-11-20T10:00:00+00:00');
INSERT INTO zustimmungslaeufe (id, produkt, commit_hash, pruefung, zustand, angefordert_von, angefordert) VALUES ('ZL-1', 'organisation', 'dd00', 'org-plattform', 'fertig', 'unternehmensarchitekt', '2026-11-20T10:00:00+00:00');
