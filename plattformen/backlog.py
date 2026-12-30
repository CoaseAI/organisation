"""P11 Ziele und Backlog: Ebenen, Kriterien, Status, Claim mit Fence-Token, Prüfungen, Abnahme.

Status: entwurf → bereit → gezogen → in_arbeit → geprueft_team → geprueft_aussen → abgenommen, oder zurueck (dann erneut ziehbar).
Feature und Ziel: entwurf → bereit → abgenommen, sobald jedes Kind abgenommen oder verworfen ist und mindestens eines abgenommen (N18, Eintrag 048).
Eintrag 048: Aus jedem Status außer abgenommen führt `verworfen`, durch einen Menschen (`verwerfen_mensch`, `./firma verwerfen`), samt allen Nachfahren,
die nicht am Ende sind. S-510: Eine nie gezogene Story verwirft auch der T-PO mit Bestätigung des E-PO, nur wenn `story_verwerfen` eingeschaltet ist.
Abgenommen und verworfen sind das Ende (ENDE); einen Weg zurück gibt es nicht. Der Grund steht nur in der Tabelle `verwerfungen`.
Planung (Eintrag 038, `planung.py`): Features nur in Phase B einer Planung, Stories in Phase C, gezogen wird nur der aktive Sprint.
Prüfläufe (Eintrag 039, `prueflauf.py`): Kriterien mit Prüfart test, linter oder schema nennen eine benannte Prüfung, nur bei Stories. Die Plattform führt sie aus,
`team_pruefung` verweigert, solange sie in dieser Runde für den aktuellen HEAD nicht grün sind.
Eintrag 040: Ein mechanisches Kriterium an Feature, Epic oder Ziel vererbt seine benannte Prüfung an jede Story darunter. Ein fertiger Bericht steht auf dem
Hauptzweig des Produkts, die Abnahme spult ihn vor (`integration.py`). Berührt eine Story Pfade mit Pflicht-Review, prüft vorher ein Fachreview (`fachreview.py`).
Eintrag 046: Eine Story über der Rundengrenze, vom Takt als ohne Wirkung gemeldet oder von allen fähigen T-UT zurückgegeben, ist angehalten. Der T-PO setzt sie mit
`fortsetzen` und eigener Entscheidung fort (höchstens FORTSETZEN_MAX-mal wegen Grenze oder Wirkung), danach Gruender oder das Sparring mit `./firma story fortsetzen`.
0.13.0, Block 8 (VW-7, VW-8): Verwerfen nennt bei `laeuft` den Lauf und die frischen Fortsetzungen; eine frische Fortsetzung übersteuert nur `--trotz-fortsetzung`.
Mit `--nach-lauf` merkt es vor (`verwerfungen_vorgemerkt`), der Takt verwirft nach dem Lauf über `_verwerfen`.
0.13.0, Block 3 (Lücken d und h): Ein gesperrtes Kriterium einer Story ändert nur ein Antrag des T-PO (`kriterium_aendern_beantragen`, `kriterium_antraege`). Die
Plattform ordnet ein: schaerfen (Zustimmung von E-PO und Prüfzelle) oder ersetzen (E-PO, dann Freigabe Art kriterium bei Gruender). Kriterien tragen `misst` und `ort`
in fester Zuordnung (`MESSORTE`); misst der T-PO, verlangt `abnehmen` die Notiz und legt sie in `pruefungen` ab.
0.13.0, Block 2 (Lücke l): Nach Phase B legt der E-PO ein Korrektur-Feature nur mit `korrektur_zu` an (abgeschlossener Außenschritt go, messung oder review,
`planung._korrektur_pruefen`); es trägt höchstens eine Story. Die Abnahme einer Story prüft das Ende der Etappe (`planung.nach_abnahme`).
"""
import hashlib
import json
import os
import re
import sqlite3
import statistics
import subprocess
import unicodedata
from pathlib import Path

import abschlusscode
import ausfuehrbarkeit
import aussen
import bus
import detail
import dienstleister
import entscheidungspflicht
import etappenlauf
import ergebnisse
import fachreview
import fachtabellen
import firmenwissen
import gruenderbeleg
import eingriff
import einspielsperre
import integration
import invarianten
import handlung_weg
import kern
import konsequenzautomat
import mergequeue
import messlauf
import messplan as messplan_modul
import planlinter
import planung
import profile
import prueflauf
import sicherung
import spur
import teilfreigabe
import uebergaenge
import vergabe
import weckregeln
import werkstatt
import zaehlung
import ziel_ausgang
import zielauswertung
import zielblick

PRUEFARTEN = ("test", "schema", "linter", "zahl", "urteil", "fachreview")
# 0.13.0, Block 3 (Lücke d): Ordnung der Prüfarten von schwach nach stark, für die Einordnung eines Antrags. urteil < fachreview (Urteil mit Tor) < zahl (gemessener
# Wert) < test = linter = schema (die Plattform führt aus). Wird die Prüfart schwächer, ist der Antrag ersetzen. Zwischen test, linter und schema gibt es keine
# Rangfolge; ein Wechsel ändert die benannte Prüfung und ist darum ebenfalls ersetzen.
PRUEFART_RANG = {"urteil": 0, "fachreview": 1, "zahl": 2, "test": 3, "linter": 3, "schema": 3}
# 0.13.0, Block 3 (Lücke h): wer misst → der einzige Ort, an dem diese Rolle die Messung schreiben kann. Passt ort nicht zu misst: `ort_unpassend`.
MESSORTE = {"T-UT": "bericht", "T-AM": "team_notiz", "Prüfzelle": "aussen_notiz", "T-PO": "abnahmenotiz", "Plattform": "prueflauf", "Gruender": "aussenschritt",
            "Architekt": "aussenschritt"}
ORTE = tuple(dict.fromkeys(MESSORTE.values()))
MISST_SCHREIBWEISEN = {"Pruefzelle": "Prüfzelle", "Gruender": "Gruender"}
KRITERIUM_AENDERBAR = ("bereit", "gezogen", "in_arbeit", "zurueck")  # Block 3: Antrag und neue Version nur vor der Teamprüfung, an der Prüflauf und Fachreview hängen
WERTE_VON = ("", "gruender")  # S-632 (Planprüfung P-4): wer die Werte zu einem Feld der Klasse A setzt; leer heißt, das Kriterium berührt keines
VERERBT = (*prueflauf.MECHANISCH, "fachreview")  # Eintrag 040 und 042: Prüfarten, die Feature, Epic und Ziel an jede Story darunter vererben.
PRAEFIX = {"ziel": "Z", "epic": "E", "feature": "F", "story": "S"}
RUECKGABE_STATUS = ("gezogen", "in_arbeit", "geprueft_team", "geprueft_aussen")
ENDE = planung.ENDE  # Eintrag 048: abgenommen oder verworfen
CLAIM_MAX_MINUTEN = 10080
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
MAX_RUNDEN = 4  # je Story: Jede Rückgabe ändert den Zustand. Danach entscheidet der PO, nicht der nächste Lauf. Rückgaben nach einem Prüflauf zählen nicht (Eintrag 039).
FORTSETZEN_MAX = 2  # VZ-7 (Eintrag 125, Nachtrag; Gründer 23.12.2026): fester Wert, keine Option. So oft setzt der T-PO je Story eine Halt an Rundengrenze, Deckel oder ohne Wirkung fort, danach Gruender oder das Sparring. Halt C (alle fähigen T-UT haben zurückgegeben) zählt nicht und bleibt dem T-PO.
KENNUNG_IM_TEXT = r"(?<![\w-]){}(?![\w-])"  # Eintrag 046: S-1 trifft nicht in S-17.
# S-459 (Z-38 A-k9; Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet). Zwei Schalter (seit RS-02b drei) in der Tabelle `k9_schalter`, es gilt die jüngste Zeile je
# Schalter; nur der Stand genau an schaltet ein. Ohne Zeile, mit einem anderen Stand oder unlesbar ist er aus. Schreiben nur `_k9_schalten`, der Weg des Gründers
# im eigenen Terminal (`k9_einschalten_mensch`, `k9_ausschalten_mensch`, `handlung_weg.nur_gruender_terminal`) mit Nachweis in der Kette. Kein Werkzeug, kein
# Befehl ohne Terminalbindung, keine Konfiguration (Nachbesserung, Befund 3: laufzeit/konfiguration.json zählt nicht mehr), keine Vollmacht, kein Dauerauftrag.
# - BESETZEN_SCHALTER: das Werkzeug `story_besetzen` (nur der T-PO setzt `bauend` und `fachreviewer`); aus verweigert es `story_besetzen_aus`.
# - FORTSETZEN_SCHALTER: k9-Fortsetzen. Aus bleibt `fortsetzen_mensch` wie bisher, und `--an` verweigert `fortsetzen_an_aus`. Ein setzt das Sparring und der
#   Architekt (`--als architekt`, DA-1) nur mit einem Zielagenten `an`, der nicht der Agent der letzten Rückgabe ist, oder mit einer plattformbelegten Ursache
#   seit der letzten Fortsetzung fort, sonst `fortsetzen_ohne_aenderung` (E2: Gruender im eigenen Terminal bindet es nicht).
# - GERUEST_SCHALTER (RS-02b, Entscheidung des Architekten 09.12., Eintrag 096): `geruest_pflicht`, drittes Mitglied, ausgeliefert aus. An verweigern in einem
#   Produkt aus dem Gerüst `commit_erstellen` und der normale Weg von `messlauf_anfordern` jeden Stand, der den HEAD von `geruest/` nicht enthält
#   (`integration.geruest_pflicht_pruefen`: zweig_ohne_geruest, geruest_nicht_abgeglichen, geruest_unbestimmt). Aus ändert sich nichts, Eintrag 054 gilt
#   unverändert; ein engt 054 Teil A und Punkt 8 für Produkte aus dem Gerüst ein. Einschalten nur `k9_einschalten_mensch('gruender', 'geruest_pflicht', grund)`,
#   vorher `./firma produkt abgleichen organisation`; zurück mit `k9_ausschalten_mensch('gruender', 'geruest_pflicht', grund)`.
# - MANGEL_SCHALTER (S-529, RN-3; Entscheidung des Architekten 10.12. auf Gruenders „ich folge deinen Empfehlungen“, Eintrag 098): `mangel_verschieben`, viertes
#   Mitglied, ausgeliefert aus. Aus verweigern `mangel_verschieben` und `mangel_zustimmen` mit `mangel_verschieben_aus`, gleich nach der Identität und vor
#   jeder anderen Prüfung, ohne Wirkung. Die Sperre an der Feature-Abnahme (`mangel_offen`) liest die Tabelle auch ausgeschaltet (fail-closed); nur eine
#   Verschiebung mit verworfener Ziel-Story hält dann nicht mehr, denn ihr Rückweg (neu verschieben) braucht den Schalter (Nachbesserung 0.19.11).
# - VORMERKEN_SCHALTER (S-484, k7-Zurueck; Entscheidung des Architekten 10.12. auf Gruenders „ich folge deinen Empfehlungen“, Eintrag 102):
#   `zurueckstellung_vormerken`, fünftes Mitglied, ausgeliefert aus. Aus verweigert das Werkzeug `zurueckstellung_vormerken` des E-PO mit
#   `zurueckstellung_vormerken_aus`, gleich nach der Identität und vor jeder anderen Prüfung, ohne Wirkung; ebenso jeder Aufruf des Verbs
#   `planpruefung.zurueckstellung_vormerken` über MCP (`planpruefung.vormerkung_buchen`).
# - EINGANGSFILTER_SCHALTER (S-547 Nachbesserung für 0.19.11, G-42, H-27, D-10, T-07): `eingangsfilter`, sechstes Mitglied, ausgeliefert aus. An hält der
#   Eingang einen Text mit Sicherheitsbefund (`zielfilter.arten`) zurück, bevor er ein Modell erreicht: `bus.eingang` den Text von außen (extern) an einen
#   Agenten, `bus.eingang_mensch` auf dem Weg des Architekten (Chat, Dauerauftrag, Vollmacht) jeden Text außer einer Nachricht der Plattform selbst
#   (`bus.von_plattform`, extern 0). Im eigenen Terminal sieht der Gründer alles. Aus ändert sich nichts (D-10 voll). Macht nur strenger, gibt kein Recht.
# - RUECKNAHME_SCHALTER (S-484 Nachbesserung Runde 1 für 0.19.11, k7-Zurueck; Eintrag 110, ersetzt Punkt 4 von Eintrag 108): `zurueckstellung_zuruecknehmen`,
#   siebtes Mitglied, ausgeliefert aus. Aus verweigert `planung.zurueckstellung_zuruecknehmen_mensch` (`./firma planung zurueckstellung-zuruecknehmen`) mit
#   `zurueckstellung_zuruecknehmen_aus`, nach der Bindung an den Gründer im eigenen Terminal und vor jeder anderen Prüfung, ohne Wirkung.
# - STAB_NACHRICHTEN_SCHALTER und STAB_LAUF_SCHALTER (U17h, Nachbesserung U17f; Eintrag 117): `stab_nachrichten` und `stab_lauf_ohne_rueckfrage`, achtes
#   und neuntes Mitglied, ausgeliefert aus. Bis U17g lagen sie in laufzeit/konfiguration.json; seit U17h gilt nur noch die Tabelle (wie Befund 3 von S-459).
#   Leser sind nur `guard.Pruefung._stab_nachrichten_an` (SendMessage und ListAgents in der Stab-Sitzung) und `launcher._stab_overlay` (Overlay der
#   Stab-Sitzung: SendMessage und ListAgents bzw. `./firma lauf` und `./firma story fortsetzen` ohne Rückfrage), beide über `schalter_an`.
# - STAB_SITZUNG_VOLL_SCHALTER (U17t, Rest von U17r; Antwort des Architekten auf U17r-1, 14.12.; Nachtrag U17t an Eintrag 117): `stab_sitzung_voll`,
#   zehntes Mitglied, ausgeliefert aus, abtrennbar. An heißt: Sitzung voll, Lauf eingeschränkt. Die Stab-Sitzung mit gültigem Beleg bekommt alle
#   eingebauten Werkzeuge (`--agents` ohne `tools` und `disallowedTools`), `deny` der Einstellungen der Firma sperrt dort kein Werkzeug, sie startet im
#   Auto-Modus, und der Guard sperrt dort nur noch die harten Sperren (`guard.Pruefung.voll_werkzeug`). Läufe und die Sitzung des Architekten bleiben
#   unverändert. Leser sind nur `guard.Pruefung._stab_voll_an` und `launcher._stab_voll_an`, beide über `schalter_an`.
# - TUT_ROLLE_SCHALTER (O166s, OPL-166; Rahmen des Gründers 03.12.: neue Befugnisse nur wirkungslos ausgeliefert): `tut_rolle_setzen`, elftes Mitglied,
#   ausgeliefert aus. Aus verweigert das Werkzeug `hr.tut_rolle_setzen` des E-PO mit `tut_rolle_setzen_aus`, gleich nach der Identität und vor jeder anderen
#   Prüfung, ohne Wirkung. Einziger Leser ist `hr.tut_rolle_setzen` über `schalter_an`.
BESETZEN_SCHALTER = "story_besetzen"
FORTSETZEN_SCHALTER = "fortsetzen_k9"
GERUEST_SCHALTER = "geruest_pflicht"
MANGEL_SCHALTER = "mangel_verschieben"
VORMERKEN_SCHALTER = "zurueckstellung_vormerken"
EINGANGSFILTER_SCHALTER = "eingangsfilter"
RUECKNAHME_SCHALTER = "zurueckstellung_zuruecknehmen"
STAB_NACHRICHTEN_SCHALTER = "stab_nachrichten"
STAB_LAUF_SCHALTER = "stab_lauf_ohne_rueckfrage"
STAB_SITZUNG_VOLL_SCHALTER = "stab_sitzung_voll"
TUT_ROLLE_SCHALTER = "tut_rolle_setzen"
# - EINGRIFF_SPERRE_SCHALTER (S-876, Z-44; Rahmen des Gründers: neue Befugnisse nur wirkungslos ausgeliefert): `eingriff_sperre`, zwölftes Mitglied,
#   ausgeliefert aus. An verweigert `bericht_abgeben` mit fertig=true `eingriff_nicht_angekuendigt`, wenn der Eingriffsabgleich (`eingriff.abgleichen`) einen
#   Befund aendert/nicht_angekuendigt trägt; unklar und die übrigen Befunde sperren nie. Aus bleibt der Abgleich ein Hinweis. Einziger Leser ist
#   `eingriff.sperre_pruefen` über `schalter_an`; schalten nur der Gründer im eigenen Terminal (`./firma k9 schalten eingriff_sperre an --grund … --mensch gruender`).
EINGRIFF_SPERRE_SCHALTER = "eingriff_sperre"
# - DUBLETTE_SCHALTER und EIN_LAUF_SCHALTER (S-1317, F-304): `dublettensperre` und `ein_lauf_je_agent` (beide S-1056), dreizehntes und vierzehntes Mitglied,
#   ausgeliefert aus. Bis S-1056 lagen sie in laufzeit/konfiguration.json; seit S-1317 gilt nur noch die Tabelle. An verweigert `eintrag_anlegen`
#   `eintrag_dublette` und zählt eine verworfene Dublette nicht ins Korrekturkontingent, bzw. startet der Takt je Agent höchstens einen Modell-Lauf.
#   Leser sind `_dublette_pruefen`, `verworfene_dublette` und `takt.einmal`, alle über `schalter_an`.
DUBLETTE_SCHALTER = "dublettensperre"
EIN_LAUF_SCHALTER = "ein_lauf_je_agent"
# - TEILAUFTRAG_SCHALTER (S-1500, Vorlage v0.4 Bau 7), ausgeliefert aus. Aus verweigert `dienstleister.teilauftrag_anlegen` gleich nach der Identität
#   `teilauftrag_anlegen_aus`.
TEILAUFTRAG_SCHALTER = "teilauftrag_anlegen"
# - BUENDEL_SCHALTER (S-1728), ausgeliefert aus. Aus verweigert `buendel_schliessen` gleich nach der Identität (`buendel_schliessen_aus`).
BUENDEL_SCHALTER = "buendel_schliessen"
# - BUENDEL_ARCHITEKT_SCHALTER (S-1745, E16-21), ausgeliefert aus. Aus bekommt der Architekt bei `buendel uebernehmen` `nur_gruender_terminal` (einspielen.py).
BUENDEL_ARCHITEKT_SCHALTER = "buendel_uebernehmen_architekt"
K9_SCHALTER = (BESETZEN_SCHALTER, FORTSETZEN_SCHALTER, GERUEST_SCHALTER, MANGEL_SCHALTER, VORMERKEN_SCHALTER, EINGANGSFILTER_SCHALTER,
               RUECKNAHME_SCHALTER, STAB_NACHRICHTEN_SCHALTER, STAB_LAUF_SCHALTER, STAB_SITZUNG_VOLL_SCHALTER, TUT_ROLLE_SCHALTER, EINGRIFF_SPERRE_SCHALTER,
               DUBLETTE_SCHALTER, EIN_LAUF_SCHALTER, TEILAUFTRAG_SCHALTER, BUENDEL_SCHALTER, BUENDEL_ARCHITEKT_SCHALTER)
K9_AN, K9_AUS = "an", "aus"
TUT_ROLLE_ERSATZ = ("Den Schalter setzt nur der Gründer im eigenen Terminal (`backlog.k9_einschalten_mensch('gruender', 'tut_rolle_setzen', grund)`); bis "
                    "dahin bleibt die tut_rolle eines bestehenden T-UT, wie sie ist.")
BESETZEN_ERSATZ = ("Den Schalter setzt nur der Gründer im eigenen Terminal (`backlog.k9_einschalten_mensch('gruender', 'story_besetzen', grund)`); bis dahin bleibt "
                   "die Vergabe wie bisher.")
FORTSETZEN_ERSATZ = ("Den Schalter setzt nur der Gründer im eigenen Terminal (`backlog.k9_einschalten_mensch('gruender', 'fortsetzen_k9', grund)`); ohne ihn "
                     "fortsetzen ohne --an.")
MANGEL_ERSATZ = ("Den Schalter setzt nur der Gründer im eigenen Terminal (`backlog.k9_einschalten_mensch('gruender', 'mangel_verschieben', grund)`); bis dahin "
                 "bleibt der Mangel an seiner Story (zurueckgeben oder eine Story nachbestellen).")
VORMERKEN_ERSATZ = ("Den Schalter setzt nur der Gründer im eigenen Terminal (`backlog.k9_einschalten_mensch('gruender', 'zurueckstellung_vormerken', "
                    "grund)`); bis dahin stellt nur der Gründer zurück (`./firma planung zurueckstellen`) oder der Planantrag nennt die Liste "
                    "`zurueckstellungen`.")
RUECKNAHME_ERSATZ = ("Den Schalter setzt nur der Gründer im eigenen Terminal (`backlog.k9_einschalten_mensch('gruender', 'zurueckstellung_zuruecknehmen', "
                     "grund)`); bis dahin bleibt die Zurückstellung aus der Planfreigabe stehen, die Zielabnahme geht dann mit dem Kriterium als "
                     "zurückgestellt.")
URSACHE_ARTEN = ("prueflauf", "aussenschritt", "infra", "kriterium", "aendert", "zurueckstellung")  # S-459, Z36-k9: die plattformbelegten Ursachen (i) bis (iii), (iv) S-1056, (v) S-1383, (vi) S-1659, abschließend
# 0.13.0, Block 1: zweiter Deckel je Story und gezählter Runde, gegen Schleifen aus Ausnahmen, die nicht als Runde zählen. Gezählt werden Läufe und Kosten
# der Story in `laeufe` seit `deckel_seit`. Erreicht gilt derselbe Halt wie an der Rundengrenze: keine Vergabe, `ziehen` verweigert, der T-PO setzt fort.
# 0.18.2-1 (Richtung Gruender 2026-11-25): Standard 24 Läufe und 20 USD (vorher 12 und 5), einstellbar über `story_deckel_laeufe` und `story_deckel_usd` in
# laufzeit/konfiguration.json (`deckel_laeufe()`, `deckel_usd()`). Grund: Der Deckel je Lauf ist 8 USD; ein einziger Lauf hätte die Story sonst angehalten.
DECKEL_LAEUFE = 24
DECKEL_USD = 20.0


def deckel_laeufe():
    return kern.konfig_grenze("story_deckel_laeufe", DECKEL_LAEUFE, ganz=True)


def deckel_usd():
    return kern.konfig_grenze("story_deckel_usd", DECKEL_USD)


def schalter_an(schluessel, db=None):
    """S-459: Ist ein Schalter einer Befugnis eingeschaltet? Nur, wenn die jüngste Zeile in `k9_schalter` zu ihm den Stand an hat. Ohne Zeile, mit anderem
    Stand, mit unbekanntem Schalter oder unlesbarer Tabelle ist er aus (fail-closed). laufzeit/konfiguration.json zählt nicht (Befund 3). Liest nur."""
    if schluessel not in K9_SCHALTER:
        return False
    try:
        if db is None:
            with kern.lesen() as lese:
                zeile = lese.execute("SELECT stand FROM k9_schalter WHERE schalter = ? ORDER BY rowid DESC LIMIT 1", (schluessel,)).fetchone()
        else:
            zeile = db.execute("SELECT stand FROM k9_schalter WHERE schalter = ? ORDER BY rowid DESC LIMIT 1", (schluessel,)).fetchone()
    except sqlite3.Error:
        return False
    return zeile is not None and zeile["stand"] == K9_AN
# 0.13.0, Block 1: je Ereignis an einer Story, ob es als Runde zählt (gegen MAX_RUNDEN, Halt A) und ob es gegen den Deckel der laufenden Runde zählt.
# Ein Ereignis, das als Runde zählt, beginnt einen neuen Deckel (`deckel` False, `deckel_seit` wird neu); eines, das nicht als Runde zählt, bleibt im Deckel
# der laufenden Runde (`deckel` True), sonst setzte jede Ausnahme den Deckel zurück. `spalte` zählt Rückgaben, die nicht als Runde zählen; die Runde selbst
# steigt immer, denn Berichte, Befunde und Prüfläufe hängen an ihr. `gezaehlte_runden` zieht jede `spalte` ab.
# S-468 (H-37, Z-38 A-k13; Entscheidung des Gründers 03.12., E1): Eine Rückgabe im Wartezustand (Außenschritt, Vorgängerin, Feature-Abhängigkeit) zählt als
# Runde und beginnt einen neuen Deckel. Einzige Ausnahme ist die belegte infra-Rückgabe (S-467, `blockieren`), die gar keine Rückgabe bucht. Die Rotation bleibt:
# Wer in der Wartezeit zurückgibt, bekommt keine Marke rueckgabe: und darf die Story wieder bekommen (`zurueckgeben`). Die Spalte `warte_rueckgaben` wächst
# hier nicht mehr; was sie aus dem Bestand vor S-468 (und aus `prueflauf._zurueckgeben`) hält, zählt weiter nicht (WARTE_BESTAND in NICHT_GEZAEHLT).
EREIGNISSE = {
    "rueckgabe": {"runde": True, "deckel": False, "spalte": ""},  # `zurueckgeben` durch Claim-Inhaber, T-AM, T-PO oder Prüfzelle
    "einwand": {"runde": True, "deckel": False, "spalte": ""},  # Fachreview mit Einwand, wie eine Rückgabe (fachreview.py)
    "rueckgabe_warten": {"runde": True, "deckel": False, "spalte": ""},  # S-468 (H-37): während ein Außenschritt oder eine Vorgängerin offen ist; ohne Marke rueckgabe:
    "einwand_warten": {"runde": True, "deckel": False, "spalte": ""},  # S-468 (H-37): Fachreview-Einwand in derselben Lage
    "rueckgabe_auto": {"runde": False, "deckel": True, "spalte": "auto_rueckgaben"},  # Takt ohne Modell: Prüflauf, Stand, Hauptzweig (`prueflauf._zurueckgeben`); S-1276: art hauptzweig vor dem Bericht
    "infra": {"runde": False, "deckel": True, "spalte": ""},  # Lauf mit Ursache aus der Infrastruktur (Block 5): kein Versuch, aber ein Lauf in `laeufe`
    "einarbeiten": {"runde": False, "deckel": True, "spalte": ""},  # Block 6 (Eintrag 060): der Takt arbeitet den Hauptzweig ein, die Runde bleibt (`integration.einarbeiten`)
}
WARTE_BESTAND = "warte_rueckgaben"  # S-468: Rückgaben in der Wartezeit aus dem Bestand vor H-37; sie zählen weiter nicht als Runde
NICHT_GEZAEHLT = tuple(sorted({r["spalte"] for r in EREIGNISSE.values() if not r["runde"] and r["spalte"]} | {WARTE_BESTAND}))  # auto_rueckgaben, warte_rueckgaben


def _eintrag(db, kennung, adhoc=False):
    """S-590: Ein Adhoc geht nur durch `adhoc.anlegen` und `adhoc.abschliessen`. Jedes andere Verb am Eintrag verweigert ihn, auch das Verwerfen, sonst
    endete er an seinem Eigner vorbei. `adhoc=True` nur zum Lesen."""
    zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("eintrag_unbekannt", id=kennung)
    if zeile["ebene"] == "adhoc" and not adhoc:
        raise kern.Verweigert("adhoc_nur_eigner", id=kennung)
    return zeile


def _status(db, kennung, status):
    db.execute("UPDATE eintraege SET status = ?, geaendert = ? WHERE id = ?", (status, kern.jetzt_iso(), kennung))


def _kriterien_aktuell(db, kennung):
    return kern.zeilen(db.execute(
        """SELECT k.* FROM kriterien k JOIN (SELECT schluessel, MAX(version) AS v FROM kriterien WHERE eintrag = ? GROUP BY schluessel) n
           ON k.schluessel = n.schluessel AND k.version = n.v WHERE k.eintrag = ? ORDER BY k.schluessel""",
        (kennung, kennung),
    ))


def _einwaende_offen(db, eintrag):
    return db.execute(
        "SELECT COUNT(*) FROM befunde WHERE eintrag = ? AND runde = ? AND art = 'einwand' AND geschlossen IS NULL",
        (eintrag["id"], eintrag["runde"]),
    ).fetchone()[0]


def _sicherheitsbefunde_frueher_offen(db, eintrag):
    """S-912 (S-892/BF-465): Offene Einwände mit sicherheit=1 aus früheren Runden (n-1 und älter), nie geschlossen. Fail-closed: sie sperren Bericht und Abnahme."""
    return [z["id"] for z in db.execute(
        "SELECT id FROM befunde WHERE eintrag = ? AND runde < ? AND art = 'einwand' AND sicherheit = 1 AND geschlossen IS NULL ORDER BY ts, id",
        (eintrag["id"], eintrag["runde"]))]


def _kein_sicherheitsbefund_frueher(db, eintrag):
    offen = _sicherheitsbefunde_frueher_offen(db, eintrag)
    if offen:
        raise kern.Verweigert("sicherheitsbefund_offen", id=eintrag["id"], befunde=offen,
                              ersatz="Ein offener Sicherheitsbefund aus einer früheren Runde sperrt Bericht und Abnahme, bis er erledigt ist.")


def _kein_einwand(db, eintrag):
    if _einwaende_offen(db, eintrag):
        raise kern.Verweigert("einwand_offen", id=eintrag["id"])
    _kein_sicherheitsbefund_frueher(db, eintrag)


def antraege_offen(db, story):
    """S-635: die offenen Kriterienanträge des Eintrags, älteste zuerst; `freigabe` ist gesetzt, wenn der Antrag bei Gruender liegt. S-507: auch Feature und Ziel."""
    return kern.zeilen(db.execute("SELECT id, freigabe FROM kriterium_antraege WHERE eintrag = ? AND status = 'offen' ORDER BY rowid", (story,)))


def _kein_antrag_offen(db, story, ersatz=""):
    """S-635 (Planprüfung P-7): Solange ein Kriterienantrag an der Story offen ist, wird sie nicht abgenommen. In der Prüfung nimmt niemand den Antrag an
    (`KRITERIUM_AENDERBAR`); der Weg heraus ist Ablehnen, Zurückziehen oder die Rückgabe."""
    antraege = antraege_offen(db, story)
    if antraege:
        bei_gruender = [a["freigabe"] for a in antraege if a["freigabe"]]
        raise kern.Verweigert("kriterium_antrag_offen", antraege=[a["id"] for a in antraege], **({"freigaben": bei_gruender} if bei_gruender else {}),
                              ersatz=ersatz or "Erst den Antrag beenden: zurückziehen (`kriterium_ablehnen`), bei einer Freigabe entscheidet Gruender; oder die Story "
                                     "zurückgeben, dann entscheiden die Zustimmenden über den Antrag.")


def _vererbte_pruefungen(db, eintrag):
    """Eintrag 040: {(pruefart, pruefung)} der mechanischen Kriterien an Feature, Epic und Ziel über dem Eintrag; Eintrag 042: auch Prüfaufträge (fachreview)."""
    noetig, kennung, gesehen = set(), eintrag["parent"], set()
    while kennung and kennung not in gesehen:
        gesehen.add(kennung)
        oben = db.execute("SELECT parent FROM eintraege WHERE id = ?", (kennung,)).fetchone()
        if oben is None:
            break
        noetig |= {(k["pruefart"], k["pruefung"]) for k in _kriterien_aktuell(db, kennung) if k["pruefart"] in VERERBT}
        kennung = oben["parent"]
    return noetig


def _vererbte_fehlen(db, eintrag):
    # S-536: Das Kriterium einer Pfadregel läuft nur in deren Produkt; es ersetzt keine vererbte Prüfung.
    vorhanden = {(k["pruefart"], k["pruefung"]) for k in _kriterien_aktuell(db, eintrag["id"]) if not invarianten.regel_produkt(db, k)}
    return sorted(_vererbte_pruefungen(db, eintrag) - vorhanden)


def _autoren(db, kennung):
    return {z["agent"] for z in db.execute("SELECT DISTINCT agent FROM berichte WHERE eintrag = ?", (kennung,))}


def _kinder_abgenommen(db, kennung):
    """Eintrag 048: Jedes Kind ist abgenommen oder verworfen, und mindestens eines ist abgenommen. Sind alle verworfen, verwirft der Mensch den Eltern selbst."""
    kinder = [z["status"] for z in db.execute("SELECT status FROM eintraege WHERE parent = ?", (kennung,))]
    if not kinder:
        raise kern.Verweigert("keine_kinder", id=kennung)
    offen = [s for s in kinder if s not in ENDE]
    if offen:
        raise kern.Verweigert("kinder_offen", id=kennung, offen=len(offen))
    if "abgenommen" not in kinder:
        raise kern.Verweigert("kinder_alle_verworfen", id=kennung, verworfen=len(kinder),
                              ersatz=f"./firma verwerfen {kennung} --grund \"…\" --mensch gruender, oder neue Kinder anlegen")


def _zielfreigabe_offen(db, eintrag_id):
    """Die offene Zielfreigabe A-n zu diesem Eintrag, sonst None."""
    for zeile in db.execute("SELECT id, gegenstand FROM freigaben WHERE art = 'ziel' AND status = 'offen' ORDER BY erstellt, id").fetchall():
        if json.loads(zeile["gegenstand"]).get("eintrag") == eintrag_id:
            return zeile["id"]
    return None


def _in_freigabe(db, eintrag_id):
    """Was ein Mensch freigeben soll, ändert sich nicht mehr, solange er entscheidet."""
    return _zielfreigabe_offen(db, eintrag_id) is not None


def _einfuegen(db, ebene, parent, was, fuer_wen, wozu, konsequenz, qualitaet, einheit, team, etappe, status, ersteller):
    kennung = kern.neue_id(db, PRAEFIX[ebene])
    ts = kern.jetzt_iso()
    db.execute(
        """INSERT INTO eintraege (id, ebene, parent, fuer_wen, was, wozu, konsequenz, qualitaet, einheit, team, etappe, status, ersteller, erstellt, geaendert)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (kennung, ebene, parent or None, fuer_wen, was, wozu, konsequenz, qualitaet, einheit, team, etappe, status, ersteller, ts, ts),
    )
    return kennung


def _inhalt(felder):
    """S-1056: die fünf Textfelder ohne Unterschied in Groß/klein und Leerraum."""
    return tuple(" ".join(str(f or "").split()).casefold() for f in felder)


def _doppelt_zu(db, ebene, parent, felder):
    """S-1056: (vorhanden, ziel) eines nicht verworfenen Eintrags derselben Ebene mit gleichem Inhalt im selben Ziel, sonst (None, ziel). Das Ziel ist der
    oberste Elternknoten von `parent`; alles darunter zählt, auch über Features und Einheiten hinweg."""
    ziel = parent
    while True:
        zeile = db.execute("SELECT parent FROM eintraege WHERE id = ?", (ziel,)).fetchone()
        if zeile is None or not zeile["parent"]:
            break
        ziel = zeile["parent"]
    neu = _inhalt(felder)
    zeilen = db.execute("WITH RECURSIVE unter(id) AS (SELECT ? UNION SELECT e.id FROM eintraege e JOIN unter u ON e.parent = u.id) "
                        "SELECT id, was, fuer_wen, wozu, konsequenz, qualitaet FROM eintraege "
                        "WHERE id IN (SELECT id FROM unter) AND ebene = ? AND status != 'verworfen' ORDER BY rowid", (ziel, ebene))
    for z in zeilen:
        if _inhalt((z["was"], z["fuer_wen"], z["wozu"], z["konsequenz"], z["qualitaet"])) == neu:
            return z["id"], ziel
    return None, ziel


def _dublette_pruefen(db, ebene, parent, felder):
    """S-1056: `eintrag_dublette`, wenn im selben Ziel schon ein gleicher Eintrag liegt (`_doppelt_zu`). Nur bei eingeschaltetem k9-Schalter
    `dublettensperre` (S-1317)."""
    if not schalter_an(DUBLETTE_SCHALTER, db):
        return
    vorhanden, ziel = _doppelt_zu(db, ebene, parent, felder)
    if vorhanden:
        raise kern.Verweigert("eintrag_dublette", vorhanden=vorhanden, ziel=ziel, ersatz="Den vorhandenen Eintrag nutzen oder den Inhalt unterscheidbar machen.")


def verworfene_dublette(db, kennung):
    """S-1056 (OPL-204, Nachtrag): True, wenn der Eintrag verworfen ist und sein Inhalt im selben Ziel noch an einem nicht verworfenen steht. Nur bei
    eingeschaltetem k9-Schalter `dublettensperre` (S-1317)."""
    if not schalter_an(DUBLETTE_SCHALTER, db):
        return False
    z = db.execute("SELECT ebene, parent, status, was, fuer_wen, wozu, konsequenz, qualitaet FROM eintraege WHERE id = ?", (kennung,)).fetchone()
    if z is None or z["status"] != "verworfen":
        return False
    return _doppelt_zu(db, z["ebene"], z["parent"], (z["was"], z["fuer_wen"], z["wozu"], z["konsequenz"], z["qualitaet"]))[0] is not None


# S-529 (R-21): An Feature-Kriterien misst der E-PO in `abnehmen`. Kein Eintrag in MESSORTE: An Story, Epic und Ziel bleibt er `misst_unbekannt`. Werkzeug und
# Ort folgen der Datenzeile T-PO (`platforms.messakteure`), denn die Feature-Abnahme ist derselbe Weg.
FEATURE_MESSER = "E-PO"


def _messort(misst, ort, pruefart, ebene=""):
    """0.13.0, Block 3 (Lücke h): (misst, ort) geprüft, `misst` in der Schreibweise von `MESSORTE`. misst ohne ort bekommt den Ort der Rolle; beide leer bleibt
    gültig (Bestand). Die Plattform misst nur mechanisch (test, linter, schema), und was sie misst, misst niemand sonst."""
    misst, ort = (misst or "").strip() if isinstance(misst, str) else misst, (ort or "").strip() if isinstance(ort, str) else ort
    if ebene == "feature" and misst == FEATURE_MESSER:
        fest = MESSORTE["T-PO"]
        if kern.messakteure().get("T-PO", {}).get("ort") != fest:
            raise kern.Verweigert("messakteur_ohne_datenzeile", misst=misst)
        if ort not in ("", fest) or pruefart not in T_PO_PRUEFARTEN:
            raise kern.Verweigert("ort_unpassend", misst=misst, ort=ort, pruefart=pruefart, erlaubt=[fest])
        return misst, fest
    if not isinstance(misst, str) or (misst and MISST_SCHREIBWEISEN.get(misst, misst) not in MESSORTE):
        raise kern.Verweigert("misst_unbekannt", erlaubt=list(MESSORTE))
    misst = MISST_SCHREIBWEISEN.get(misst, misst)
    if not isinstance(ort, str) or (ort and ort not in ORTE):
        raise kern.Verweigert("ort_unbekannt", erlaubt=list(ORTE))
    if ort and not misst:
        raise kern.Verweigert("misst_fehlt", ort=ort, erlaubt=list(MESSORTE))
    if not misst:
        return "", ""
    akteure = kern.messakteure()  # S-445: Die Liste im Code ist die Obergrenze, die Datenzeile die Bedingung
    if akteure.get(misst, {}).get("ort") != MESSORTE[misst]:
        raise kern.Verweigert("messakteur_ohne_datenzeile", misst=misst, erlaubt=[w for w, z in akteure.items() if z.get("ort") == MESSORTE.get(w)])
    ort = ort or MESSORTE[misst]
    if ort != MESSORTE[misst]:
        raise kern.Verweigert("ort_unpassend", misst=misst, ort=ort, erlaubt=[MESSORTE[misst]])
    if (misst == "Plattform") != (pruefart in prueflauf.MECHANISCH):
        raise kern.Verweigert("ort_unpassend", misst=misst, ort=ort, pruefart=pruefart, erlaubt=[MESSORTE[misst]],
                              hinweis="Die Plattform misst nur test, linter und schema im Prüflauf, und diese Prüfarten misst nur sie.")
    return misst, ort


# 0.15.0, Baustein c (C1): Rang der Stufen für die Einordnung eines Antrags. Wird die Stufe schwächer (muss → soll → kann) oder fällt sie weg, ist es ersetzen.
STUFE_RANG = {"kann": 0, "soll": 1, "muss": 2}


def _stufe_pruefen(stufe, messbar):
    """0.15.0, Baustein c (C1): Stufe aus `ergebnisse.STUFEN` oder leer. Leer heißt: aus dem Textanfang wie der Nachtrag der Migration
    (`kern.STUFE_AM_ANFANG`). Erzwingt, dass eine gesetzte Stufe dem Textanfang nicht widerspricht (`stufe_widerspricht_text`): Ein „Muss: …“ wird nicht
    still zum Kann, sonst zählte „Prozent je Ziel“ (Baustein d) es falsch. Liefert die Stufe klein geschrieben oder ''."""
    if not isinstance(stufe, str):
        raise kern.Verweigert("stufe_ungueltig", erlaubt=list(ergebnisse.STUFEN))
    stufe = stufe.strip().lower()
    if stufe and stufe not in ergebnisse.STUFEN:
        raise kern.Verweigert("stufe_ungueltig", erlaubt=list(ergebnisse.STUFEN))
    treffer = kern.STUFE_AM_ANFANG.match(messbar or "")
    aus_text = treffer.group(1).lower() if treffer else ""
    if stufe and aus_text and stufe != aus_text:
        raise kern.Verweigert("stufe_widerspricht_text", stufe=stufe, text=aus_text)
    return stufe or aus_text


def _kriterium_pruefen(schluessel, messbar, pruefart, pruefung, m, misst="", ort="", stufe="", messung="", ebene=""):
    """Was `kriterium_setzen` und ein Antrag (Block 3) vor dem Einfügen prüfen. Liefert (pruefung, misst, ort, stufe, messung).
    0.15.0, Baustein c (C1): dazu Stufe (`_stufe_pruefen`) und Messvorschrift (`zaehlung.messung_pruefen`, kanonisch)."""
    kern.pflicht(schluessel=schluessel, messbar=messbar)
    if pruefart not in PRUEFARTEN:
        raise kern.Verweigert("pruefart_ungueltig", erlaubt=list(PRUEFARTEN))
    pruefung = pruefung if isinstance(pruefung, str) else None
    if pruefung is None:
        raise kern.Verweigert("pruefung_ungueltig")
    if pruefart in prueflauf.MECHANISCH:
        prueflauf.pruefung_pruefen(pruefart, pruefung, m or kern.modell())
    elif pruefart == "fachreview":  # Eintrag 042: Prüfauftrag, `pruefung` nennt die Regel eines Fachreviews.
        erlaubt = sorted(fachreview.regeln(m or kern.modell()))
        if not pruefung.strip():
            raise kern.Verweigert("pruefung_fehlt", erlaubt=erlaubt)
        if pruefung not in erlaubt:
            raise kern.Verweigert("fachreview_unbekannt", erlaubt=erlaubt)
    elif pruefung:
        raise kern.Verweigert("pruefung_nur_mechanisch", erlaubt=[*prueflauf.MECHANISCH, "fachreview"])
    misst, ort = _messort(misst, ort, pruefart, ebene)
    stufe = _stufe_pruefen(stufe, messbar)
    messung = zaehlung.messung_pruefen(messung, pruefart, m)
    if zaehlung.ist_messlauf_form(messung) and not kern.plattform_zaehlt({"messbar": messbar, "pruefart": pruefart, "misst": misst}):
        raise kern.Verweigert("messung_nur_plattform", misst=misst, ersatz="misst Plattform oder leer; die Zahl setzt der Messlauf")  # S-528 (R-17)
    return pruefung, misst, ort, stufe, messung


# S-656 (E7-c): Obergrenze für Teilkriterien im k1 einer Story. Der Wert steht in den Daten (`story_max_teilkriterien` in model/platforms.yaml).
STORY_MAX_TEILKRITERIEN = 5
# Zeile zählt: ohne Einrückung mit Listenzeichen („- “, „* “, „1.“ bis „99.“; „1.5“ ist keines), oder nach Einrückung und Listenzeichen mit Marke (a) bis (z).
ZEILE_TEILKRITERIUM = re.compile(r"(?:[-*] |[1-9][0-9]?\.(?![0-9]))|[ \t]*(?:(?:[-*] |[1-9][0-9]?\.)[ \t]*)?\([a-z]\)")
MARKE_NACH_STRICHPUNKT = re.compile(r";[ \t]*\([a-z]\)")  # zählt zusätzlich zur Zeile


def teilkriterien_anzahl(messbar):
    """S-656 (E7-c): jede Zeile höchstens einmal (`ZEILE_TEILKRITERIUM`), dazu jede Marke direkt nach einem Strichpunkt. Eingerückte Listenpunkte ohne Marke
    und Marken mitten im Satz zählen nicht."""
    return sum(bool(ZEILE_TEILKRITERIUM.match(z)) + len(MARKE_NACH_STRICHPUNKT.findall(z)) for z in messbar.splitlines())


def _umfang_pruefen(db, eintrag, messbar, m):
    """S-656 (E7-c): `story_zu_gross`, wenn das k1 einer Story mehr Teilkriterien trägt als `story_max_teilkriterien` (Standard STORY_MAX_TEILKRITERIEN). Bei
    einer neuen Fassung nur, wenn die Zahl gegenüber der gültigen Fassung steigt; Bestand bleibt. Keine Ausnahme. Ein Wert, der keine positive ganze Zahl ist,
    wird verweigert (`konfiguration_ungueltig`)."""
    grenze = m["platforms"].get("story_max_teilkriterien", STORY_MAX_TEILKRITERIEN)
    if type(grenze) is not int or grenze <= 0:
        raise kern.Verweigert("konfiguration_ungueltig", schluessel="story_max_teilkriterien", wert=str(grenze))
    anzahl = teilkriterien_anzahl(messbar)
    if anzahl <= grenze:
        return
    alt = _kriterium_aktuell(db, eintrag, "k1")
    if alt is None or anzahl > teilkriterien_anzahl(alt["messbar"]):
        raise kern.Verweigert("story_zu_gross", anzahl=anzahl, erlaubt=grenze, ersatz="Die Vorgabe in mehrere Stories schneiden.")


def _zahl_mit_pruefskript(ebene, pruefart, messbar, misst, messung, m):
    """S-528 (R-17, T-74): Gilt `kern.zahl_nur_messlauf`, braucht eine Zahl an einer Story ein Prüfskript (Regel messlauf_gezaehlt), das die Plattform zählt."""
    if ebene == "story" and pruefart == "zahl" and kern.zahl_nur_messlauf(kern.jetzt_iso(), m) \
            and not (zaehlung.ist_messlauf_form(messung) and kern.plattform_zaehlt({"messbar": messbar, "pruefart": pruefart, "misst": misst})):
        raise kern.Verweigert("zahl_ohne_pruefskript", ersatz="`messung` mit Regel messlauf_gezaehlt, misst Plattform oder leer")


# S-498 (B-k1): die Formen des Messzeitpunkts, im Text gesucht; die Form des Felds selbst prüft `planlinter._messzeitpunkt` (dieselbe wie in L3).
MESSZEITPUNKT_IM_TEXT = re.compile(r"(?<![\w:-])(?:etappe:[1-9]\d*|ziel_ende|termin:\d{4}-\d{2}-\d{2})(?![\w-])")


def _messzeitpunkt_pruefen(db, eintrag, messbar, messzeitpunkt):
    """S-498: Der Messzeitpunkt (`etappe:n`, `ziel_ende` oder `termin:JJJJ-MM-TT`) ohne Leerraum am Rand, leer bei leerer Angabe. Verweigert
    `messzeitpunkt_ungueltig`, `messzeitpunkt_nur_im_text` (der Text nennt einen, das Feld ist leer) und `messzeitpunkt_widerspricht_text` (der Text nennt eine
    Etappe oder das Zielende, das Feld etwas anderes; ein Termin im Text darf auch eine Frist sein). Die beiden Regeln zum Text gelten nicht in einer Planung
    des Bestands (`planungen.messzeitpunkt` alt)."""
    import planlinter
    if not isinstance(messzeitpunkt, str):
        raise kern.Verweigert("messzeitpunkt_ungueltig")
    messzeitpunkt = messzeitpunkt.strip()
    if messzeitpunkt and planlinter._messzeitpunkt(messzeitpunkt) is None:
        raise kern.Verweigert("messzeitpunkt_ungueltig", erwartet="etappe:n, ziel_ende oder termin:JJJJ-MM-TT")
    plan = planung.planung_von(db, eintrag)
    if plan is not None and not planung.regel_gilt(db, plan, "messzeitpunkt"):
        return messzeitpunkt
    im_text = set(MESSZEITPUNKT_IM_TEXT.findall(messbar)) if isinstance(messbar, str) else set()
    if im_text and not messzeitpunkt:
        raise kern.Verweigert("messzeitpunkt_nur_im_text", im_text=sorted(im_text), ersatz="kriterium_setzen mit messzeitpunkt")
    fest = {t for t in im_text if not t.startswith("termin:")}
    if fest and messzeitpunkt not in fest:
        raise kern.Verweigert("messzeitpunkt_widerspricht_text", im_text=sorted(fest), messzeitpunkt=messzeitpunkt)
    return messzeitpunkt


def _kriterium_einfuegen(db, eintrag, schluessel, messbar, pruefart, von, ebene, pruefung="", m=None, misst="", ort="", stufe="", messung="", messzeitpunkt=""):
    """Eintrag 039: Mechanische Prüfarten immer mit benannter Prüfung aus dem Modell. Ausgeführt wird nur an Stories, denn nur dort gibt es einen Arbeitsbaum.
    Eintrag 040: An Feature, Epic oder Ziel heißt ein mechanisches Kriterium, dass jede Story darunter diese Prüfung trägt (`bereit_setzen` prüft das).
    0.13.0, Block 3: dazu misst und ort (`_messort`). 0.15.0, Baustein c: dazu stufe und messung."""
    m = m or kern.modell()
    if ebene == "feature" and ist_einschub(db, eintrag):  # S-657 (E7-d): jeder Weg zu einem Kriterium, auch ein angenommener Antrag
        raise kern.Verweigert("einschub_ohne_kriterien", id=eintrag)
    pruefung, misst, ort, stufe, messung = _kriterium_pruefen(schluessel, messbar, pruefart, pruefung, m, misst, ort, stufe, messung, ebene)
    if ebene == "ziel":
        teilfreigabe.aenderung_pruefen(db, eintrag, schluessel)  # S-546: ein freigegebener Teil bleibt, wie er ist
    if ebene != "story" and zaehlung.ist_messlauf_form(messung):  # S-528: Nur an einer Story gibt es den berichteten Stand, den der Messlauf misst
        raise kern.Verweigert("messung_nur_story", regel=zaehlung.MESSLAUF_REGEL)
    _zahl_mit_pruefskript(ebene, pruefart, messbar, misst, messung, m)
    messzeitpunkt = _messzeitpunkt_pruefen(db, eintrag, messbar, messzeitpunkt)
    if ebene == "story" and schluessel == "k1":  # S-656 (E7-c): vor dem Einfügen, gegen die gültige Fassung
        _umfang_pruefen(db, eintrag, messbar, m)
    version = db.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM kriterien WHERE eintrag = ? AND schluessel = ?", (eintrag, schluessel)).fetchone()[0]
    db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts, pruefung, misst, ort, stufe, messung, messzeitpunkt) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (eintrag, schluessel, version, messbar, pruefart, von, kern.jetzt_iso(), pruefung, misst, ort, stufe, messung, messzeitpunkt))
    return version


def _story_felder(ebene, werte, kennung=""):
    """S-434, G-2: die gegebenen Pflichtfelder der Story-Vorlage ohne Leerraum am Rand; leere fallen weg. Nur an Stories.
    S-1163 (OPL-267): Ein `aendert`, das kein Repo-Pfad ist, verweigert `aendert_kein_pfad` und nennt die fehlerhaften Angaben (`eintrag`: die erste, `fehler`: alle,
    `story`: die Kennung, wo es sie schon gibt)."""
    if any(not isinstance(wert, str) for wert in werte.values()):
        raise kern.Verweigert("story_feld_ungueltig", felder=list(planung.STORY_PFLICHTFELDER))
    gegeben = {feld: werte[feld].strip() for feld in (*planung.STORY_PFLICHTFELDER, *planung.STORY_ZUSATZFELDER, planung.STORY_EINGANG)
               if werte[feld].strip()}
    if gegeben and ebene != "story":
        raise kern.Verweigert("story_feld_nur_story", ebene=ebene, felder=list(gegeben))
    fehler = planlinter.form_fehler(gegeben["aendert"]) if "aendert" in gegeben else []
    if fehler:
        raise kern.Verweigert("aendert_kein_pfad", eintrag=fehler[0]["wert"], fehler=fehler, story=kennung,
                              ersatz="`aendert` nennt Pfade im Repo des Produkts, relativ zu dessen Wurzel (plattformen/backlog.py, model/, adr/): kein absoluter Pfad, "
                                     "kein Präfix produkte/<produkt>/, kein Freitext, keine Klammern; nichts zu ändern: „keine“.")
    return gegeben


# S-657 (E7-d): Einschübe einer laufenden Etappe. Legt der T-PO eine Story ohne Feature an und nennt die laufende Etappe n, kommt sie unter das Feature
# „Einschübe Etappe n“ seiner Einheit in dieser Planung. Die Plattform legt es an, wenn es keines im Status bereit gibt, und kennzeichnet es in
# `einschub_features`. Es trägt keine Kriterien (`einschub_ohne_kriterien`), damit entsteht an ihm kein Messschritt. Kein neues Recht: Das Feature legt die
# Plattform an, nie eine Rolle; der T-PO legt wie bisher nur die Story an. Ohne `etappe` bleibt es bei `parent_fehlt`.
EINSCHUB_WAS = "Einschübe Etappe {}"
EINSCHUB_ERSTELLER = "plattform"


def ist_einschub(db, eintrag_id):
    """S-657: Trägt das Feature das Kennzeichen `einschub`?"""
    return db.execute("SELECT 1 FROM einschub_features WHERE feature = ?", (eintrag_id,)).fetchone() is not None


def _einschub_feature(db, team, einheit, etappe, m):
    """S-657 (E7-d), in der offenen Transaktion von `eintrag_anlegen`: das Feature „Einschübe Etappe n“ der Einheit in der freigegebenen Planung, deren aktive
    Etappe n ist. Gibt es dort eines im Status bereit, gilt es (das Team kommt in `feature_teams` dazu); sonst legt die Plattform es an, bereit, ohne
    Kriterien, unter dem ersten offenen Ziel der Planung, unter dem die Einheit ein lebendes Feature hat (sonst dem ersten offenen Ziel). Verweigert
    `etappe_ungueltig`, `etappe_nicht_laufend` (keine freigegebene Planung der Einheit mit aktiver Etappe n) und `planung_mehrdeutig`. Liefert (Feature, neu)."""
    wert = str(etappe).strip()
    if not wert.isdigit():
        raise kern.Verweigert("etappe_ungueltig", erwartet="die Nummer der laufenden Etappe")
    nummer = int(wert)
    laufend = [p for p in db.execute("SELECT * FROM planungen WHERE status = 'freigegeben' ORDER BY rowid").fetchall()
               if einheit in planung.einheiten_der_planung(db, p["id"], m)]
    passend = [p for p in laufend if p["aktive_etappe"] == nummer]
    if not passend:
        raise kern.Verweigert("etappe_nicht_laufend", etappe=nummer, laufend=[f"{p['id']}/E{p['aktive_etappe']}" for p in laufend],
                              ersatz="Ohne Feature nur in der laufenden Etappe einer freigegebenen Planung deiner Einheit; sonst die Story unter einem Feature "
                                     "anlegen (parent).")
    if len(passend) > 1:
        raise kern.Verweigert("planung_mehrdeutig", planungen=[p["id"] for p in passend], ersatz="Die Story unter einem Feature anlegen (parent).")
    plan = passend[0]
    da = db.execute("SELECT e.id FROM einschub_features x JOIN eintraege e ON e.id = x.feature WHERE x.planung = ? AND x.einheit = ? AND x.etappe = ? "
                    "AND e.status = 'bereit' ORDER BY x.rowid LIMIT 1", (plan["id"], einheit, nummer)).fetchone()
    if da is not None:
        db.execute("INSERT OR IGNORE INTO feature_teams (feature, team) VALUES (?, ?)", (da["id"], team))
        return da["id"], False
    ziele = planung._ziele_offen(db, plan["id"])
    eigene = {planung._ziel_von(db, f) for f in planung._features(db, plan["id"]) if f["einheit"] == einheit and f["status"] not in ENDE}
    ziel = next((z for z in ziele if z in eigene), ziele[0] if ziele else None)
    if ziel is None:
        raise kern.Verweigert("etappe_nicht_laufend", etappe=nummer, laufend=[], ersatz="Die Planung hat kein offenes Ziel mehr.")
    kennung = _einfuegen(db, "feature", ziel, EINSCHUB_WAS.format(nummer), "die Teams der Einheit",
                         f"Stories, die in Etappe {nummer} ohne Feature dazukommen, haben einen festen Ort.",
                         "Ohne dieses Feature bräuchte jeder Einschub ein von Hand gewähltes Feature.",
                         "Ohne eigene Kriterien; jede Story darunter trägt ihre.", einheit, None, str(nummer), "bereit", EINSCHUB_ERSTELLER)
    planung.feature_teams_setzen(db, kennung, [team])
    db.execute("INSERT INTO einschub_features (feature, planung, einheit, etappe, ts) VALUES (?, ?, ?, ?, ?)",
               (kennung, plan["id"], einheit, nummer, kern.jetzt_iso()))
    return kennung, True


@kern.werkzeug(
    "Eintrag anlegen. ziel: nur Stab, als Entwurf, gültig erst nach Freigabe. feature: nur E-PO, unter gültigem Ziel einer Planung in Phase B, "
    "mit etappe (1 bis n) und teams (Teams deiner Einheit). story: nur Team (T-UT oder T-PO), unter Feature für das eigene Team, in Phase C. epic: erst mit Clustern. "
    "0.13.0: Ein Korrektur-Feature nach Phase B (Planung in Phase C oder freigegeben) nur mit `korrektur_zu`, der Kennung AS-n eines abgeschlossenen Außenschritts "
    "der Art go, messung oder review mit Bezug in deiner Einheit; ein Team, nach der Freigabe in der aktiven Etappe, höchstens eine Story, höchstens zwei je "
    "Einheit und Planung (das Kontingent gibt Gruender mit der Planfreigabe). "
    "S-434: Nur Story: `aendert` (Dateien und Pfade, die sie ändert), `braucht` (Voraussetzungen) und `erzeugt` (was entsteht) sind Pflicht, "
    "sonst verweigern `bereit_setzen` und der Planantrag; gibt es nichts zu nennen, steht dort „keine“. Nachtragen im Entwurf mit `eintrag_aendern`. "
    "Die Kanten sind die Vorgängerinnen (`story_vorgaenger_setzen`). "
    "S-463: Nur Story: `faehigkeiten` (Pflicht, sonst verweigert `bereit_setzen` faehigkeit_unbekannt, S-464) und `voraussetzungen` (je Angabe eine Zeile, oder durch `,` oder `;` getrennt; nichts: „keine“) sind deine Angaben zum "
    "Bedarf; die Plattform prüft sie gegen `aendert` und nennt Lücken in der Vorlage. Trifft ein Prüfbefehl eine Fähigkeit, braucht `voraussetzungen` eine "
    "Kennung (AS-n, A-n oder `<art>:<name>`). "
    "S-504: Nur Story: `eingang` nennt die Knoten, auf denen sie aufbaut (Kennungen S-n, F-n, E-n, Z-n, A-n, AS-n oder `<art>:<kennung>`). Leer oder „keine“ geht nur, "
    "wenn Titel, WOZU und Kriterien keine solche Kennung nennen, sonst pflichtfeld_leer:eingang. "
    "S-656: Nur Story und nur T-PO: `k1` (Text messbar, Prüfart `k1_pruefart`) legt das Kriterium k1 im selben Schritt an. Trägt es mehr Teilkriterien als "
    "`story_max_teilkriterien` (Standard 5), verweigert story_zu_gross, und keine Story entsteht. "
    "S-657: Nur Story und nur T-PO: ohne `parent`, mit `etappe` gleich der laufenden Etappe n einer freigegebenen Planung deiner Einheit, kommt die Story unter "
    "das Feature „Einschübe Etappe n“; die Plattform legt es an, wenn es fehlt, und es trägt keine Kriterien. Läuft die Etappe nicht: etappe_nicht_laufend, "
    "und es entsteht nichts. "
    "S-1056: Ist `dublettensperre` eingeschaltet, verweigert ein Feature oder eine Story mit gleichem Inhalt im selben Ziel eintrag_dublette."
)
@detail.ohne_zitat
def eintrag_anlegen(ebene: str, was: str, fuer_wen: str, wozu: str, konsequenz: str, qualitaet: str, parent: str = "", etappe: str = "", teams: list = None,
                    korrektur_zu: str = "", aendert: str = "", braucht: str = "", erzeugt: str = "", k1: str = "", k1_pruefart: str = "urteil",
                    faehigkeiten: str = "", voraussetzungen: str = "", eingang: str = ""):
    m = kern.modell()
    wer = kern.ich(m)
    kennung_wer = wer["id"]
    if ebene not in PRAEFIX:
        raise kern.Verweigert("ebene_ungueltig", erlaubt=list(PRAEFIX))
    kern.pflicht(was=was, fuer_wen=fuer_wen, wozu=wozu, konsequenz=konsequenz, qualitaet=qualitaet)
    if not isinstance(korrektur_zu, str):
        raise kern.Verweigert("korrektur_zu_ungueltig")
    korrektur_zu = korrektur_zu.strip()
    vorlage_felder = _story_felder(ebene, {"aendert": aendert, "braucht": braucht, "erzeugt": erzeugt, "faehigkeiten": faehigkeiten,
                                           "voraussetzungen": voraussetzungen, "eingang": eingang})
    if korrektur_zu and ebene != "feature":
        raise kern.Verweigert("korrektur_nur_feature", ebene=ebene)
    if korrektur_zu and not aussen.KENNUNG.fullmatch(korrektur_zu):
        raise kern.Verweigert("korrektur_zu_ungueltig", erwartet="AS-n")
    einheit = team = None
    if ebene == "ziel":
        if not kern.ist_stab(kennung_wer):
            raise kern.Verweigert("ziel_nur_mensch_oder_stab", ersatz="freigabe_anfragen")
        if parent:
            raise kern.Verweigert("ziel_ohne_parent")
    elif ebene == "epic":
        raise kern.Verweigert("epic_erst_mit_clustern")
    elif ebene == "feature":
        einheit = kern.einheit_des_po(kennung_wer, m)
        if einheit is None:
            raise kern.Verweigert("feature_nur_einheiten_po")
    else:
        team = wer.get("team")
        if not team or not (kern.ist_ut(kennung_wer, team, m) or kern.ist_team_po(kennung_wer, team, m)):
            raise kern.Verweigert("story_nur_team")
        einheit = m["teams"][team]["unit"]
    if k1 and ebene != "story":
        raise kern.Verweigert("k1_nur_story", ebene=ebene)
    if k1 and not kern.ist_team_po(kennung_wer, team, m):  # Rechte wie `kriterium_setzen`
        raise kern.Verweigert("kriterien_nur_po")
    with kern.transaktion() as db:
        einschub = None
        if ebene == "story" and not parent and str(etappe if etappe is not None else "").strip() and kern.ist_team_po(kennung_wer, team, m):
            einschub = _einschub_feature(db, team, einheit, etappe, m)  # S-657 (E7-d): verweigert es, entsteht weder Story noch Feature
            parent = einschub[0]
        if ebene != "ziel":
            if not parent:
                raise kern.Verweigert("parent_fehlt")
            eltern = _eintrag(db, parent)
            erlaubt = ("ziel", "epic") if ebene == "feature" else ("feature",)
            if eltern["ebene"] not in erlaubt:
                raise kern.Verweigert("parent_falsche_ebene", erlaubt=list(erlaubt))
            if eltern["status"] != "bereit":
                raise kern.Verweigert("parent_nicht_gueltig", status=eltern["status"])
            if ebene == "story" and eltern["einheit"] != einheit:
                raise kern.Verweigert("feature_anderer_einheit")
            nachgeplant = 0
            if ebene == "feature":
                etappe, teams = planung.feature_pruefen(db, eltern, etappe, teams, einheit, m, korrektur_zu)
            else:
                nachgeplant = planung.story_pruefen(db, eltern, team)
                etappe = eltern["etappe"]  # Eine Story liegt immer in der Etappe ihres Features.
        if ebene != "ziel":
            _dublette_pruefen(db, ebene, parent, (was, fuer_wen, wozu, konsequenz, qualitaet))  # S-1056: verweigert es, entsteht nichts
        kennung = _einfuegen(db, ebene, parent, was, fuer_wen, wozu, konsequenz, qualitaet, einheit, team, etappe, "entwurf", kennung_wer)
        wissen = firmenwissen.beginnen(db, kennung) if ebene == "ziel" else ""  # S-515 (G-49): P1 beginnt mit Paket und Hash, sonst entsteht hier kein Ziel
        for feld, wert in vorlage_felder.items():  # S-434: Feldnamen aus planung.STORY_PFLICHTFELDER, nie aus der Eingabe
            db.execute(f"UPDATE eintraege SET {feld} = ? WHERE id = ?", (wert, kennung))
        if ebene == "feature":
            planung.feature_teams_setzen(db, kennung, teams)
            if korrektur_zu:  # 0.13.0, Block 2: In Phase C plant das Team neu, seine Fertig-Marke fällt
                db.execute("UPDATE eintraege SET korrektur_von = ? WHERE id = ?", (korrektur_zu, kennung))
                for t in teams:
                    planung._marke_loeschen(db, planung.planung_von(db, kennung)["id"], "team", t)
        elif ebene == "story" and nachgeplant:
            db.execute("UPDATE eintraege SET nachgeplant = 1 WHERE id = ?", (kennung,))
        if ebene in ("feature", "story"):
            planung.geaendert(db, {"id": kennung, "ebene": ebene, "einheit": einheit, "team": team})
        if k1:  # S-656: verweigert k1 (story_zu_gross), rollt die Transaktion auch die Story zurück
            _kriterium_einfuegen(db, kennung, "k1", k1, k1_pruefart, kennung_wer, ebene, m=m)
        if ebene == "story":  # S-504 (PS-1), nach k1: auch sein Text zählt; verweigert es, rollt die Transaktion die Story zurück
            planung.eingang_tor(db, _eintrag(db, kennung))
        kern.nachweis("backlog.eintrag_anlegen", {"id": kennung, "ebene": ebene, "parent": parent, **({"korrektur_zu": korrektur_zu} if korrektur_zu else {}),
                                                  **({"einschub": {"feature": einschub[0], "neu": einschub[1]}} if einschub else {}),
                                                  **({"k1_sha256": _sha256(k1)} if k1 else {}),
                                                  **({"firmenwissen_sha256": wissen} if wissen else {})}, db=db)
    return {"id": kennung, "status": "entwurf", **({"korrektur_zu": korrektur_zu, "etappe": etappe} if korrektur_zu else {}),
            **({"parent": parent, "einschub": einschub[0]} if einschub else {}),
            **({"firmenwissen_sha256": wissen} if wissen else {})}


@kern.werkzeug("Abnahmekriterium setzen (versioniert): im Entwurf, bei Features und Stories auch bereit, solange die Planung in Phase B oder C ist. pruefart: test, schema, linter, zahl, urteil, fachreview. "
               "test, schema und linter nur mit `pruefung`, dem Namen einer benannten Prüfung aus dem Modell (nie ein Befehl). An einer Story führt die Plattform sie aus; "
               "fachreview (Prüfauftrag) mit `pruefung`, der Regel eines Fachreviews: Das Mitglied mit der Fähigkeit prüft den Stand der Story, auch ohne Diff. "
               "An Feature, Epic oder Ziel muss jede Story darunter dieselbe Prüfung tragen. Story: T-PO. Feature: E-PO. Ziel: Stab. "
               "Verschärfen geht immer: An einer Story, die bereit, in Arbeit oder zurück ist, darf der T-PO ein Kriterium fachreview mit neuem schluessel setzen. "
               "Ein gesperrtes Kriterium einer Story ändert nur ein Antrag (`kriterium_aendern_beantragen`). 0.13.0: `misst` (wer misst: T-UT, T-AM, Prüfzelle, "
               "T-PO, Plattform, Gruender, Architekt) und `ort` (wo die Messung steht, fest je Rolle: bericht, team_notiz, aussen_notiz, abnahmenotiz, prueflauf, "
               "aussenschritt; ohne ort der Ort der Rolle, sonst ort_unpassend). Misst der T-PO (abnahmenotiz), verlangt `abnehmen` die Notiz. "
               "0.15.0: `stufe` muss, soll, kann oder leer (leer: aus dem Textanfang; widerspricht sie ihm, stufe_widerspricht_text). `messung` nur bei zahl, "
               "die Messvorschrift als JSON " + zaehlung.FORM + ": An einer Story zählt dann die Plattform nach dem grünen Prüflauf, nicht der T-PO. "
               "S-528: Neue zahl-Kriterien an Stories ab dem Zeitpunkt in `zahl_nur_messlauf_ab` brauchen ein Prüfskript (`messung` mit Regel messlauf_gezaehlt). "
               "0.16.6: Danach an Feature und Story mit `kriterium_traegt` nennen, welches Kriterium darüber es trägt. "
               "S-521: `ausnahme` nur bei Stufe soll oder kann: die Entscheidung D-n (Ebene einheit oder unternehmen, mit der Kennung des Eintrags), die eine Ausnahme "
               "erlaubt. Das Feld zeigt sie im Plan und ändert an der Abnahme nichts. "
               "S-498: `messzeitpunkt` sagt, wann gemessen wird: etappe:n, ziel_ende oder termin:JJJJ-MM-TT. Nennt der Text einen Messzeitpunkt, ist das Feld Pflicht "
               "(messzeitpunkt_nur_im_text); eine neue Fassung nennt ihn neu. "
               "S-632: `werte_von` leer oder gruender: Berührt das Kriterium ein Feld der Klasse A, setzt der Gründer dessen Werte; verlangt wird nur Struktur oder "
               "ein Vorschlag mit der Lücke „Gründer setzt“. "
               "S-656: Das k1 einer Story trägt höchstens `story_max_teilkriterien` Teilkriterien (Standard 5), sonst story_zu_gross; bei einer neuen Fassung "
               "nur, wenn die Zahl steigt. Gezählt: Zeilen mit Listenzeichen ohne Einrückung oder mit Marke (a) bis (z) am Anfang, dazu Marken nach Strichpunkt.")
@detail.ohne_zitat
def kriterium_setzen(eintrag_id: str, schluessel: str, messbar: str, pruefart: str, pruefung: str = "", misst: str = "", ort: str = "", stufe: str = "",
                     messung: str = "", ausnahme: str = "", messzeitpunkt: str = "", werte_von: str = ""):
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        ebene = eintrag["ebene"]
        darf = (
            (ebene == "story" and kern.ist_team_po(wer["id"], eintrag["team"], m))
            or (ebene == "feature" and kern.einheit_des_po(wer["id"], m) == eintrag["einheit"])
            or (ebene == "ziel" and kern.ist_stab(wer["id"]))
        )
        if not darf:
            raise kern.Verweigert("kriterien_nur_po")
        if ebene == "feature" and ist_einschub(db, eintrag_id):  # S-657 (E7-d): vor jeder Sperre nach Status, gleich in welcher Phase
            raise kern.Verweigert("einschub_ohne_kriterien", id=eintrag_id, ersatz="Das Feature „Einschübe Etappe n“ trägt keine Kriterien; jede Story darunter trägt ihre.")
        offen = eintrag["status"] == "entwurf" or (ebene in ("feature", "story") and eintrag["status"] == "bereit" and planung.kriterien_offen(db, eintrag))
        verschaerfen = not offen and ebene == "story" and pruefart == "fachreview" and eintrag["status"] in ("bereit", "in_arbeit", "zurueck")
        if not offen and not verschaerfen:
            raise kern.Verweigert("kriterien_gesperrt", status=eintrag["status"],  # 0.13.0, Block 3 (d): ändern nur über einen Antrag
                                  **({"ersatz": "kriterium_aendern_beantragen"} if eintrag["status"] in _antrag_status(ebene) else {}))
        if verschaerfen and any(k["schluessel"] == schluessel for k in _kriterien_aktuell(db, eintrag_id)):
            # Eintrag 042 (Prüfung, Befund 3): Ein Prüfauftrag kommt nur dazu. Er ersetzt kein Kriterium, auch kein Urteil und keinen anderen Auftrag.
            raise kern.Verweigert("nur_neues_kriterium", ersatz="kriterium_setzen mit einem neuen schluessel")
        if ebene == "ziel" and _in_freigabe(db, eintrag_id):
            raise kern.Verweigert("ziel_liegt_zur_freigabe")
        planung.aenderung_pruefen(db, eintrag)
        if isinstance(schluessel, str) and schluessel.startswith(invarianten.RESERVIERT):  # S-536: gehört der Plattform, auch vor dem ersten Treffer
            raise kern.Verweigert("schluessel_reserviert", schluessel=schluessel)
        import messakteur  # S-722 (a): spät, messakteur liest backlog; ausgeschaltet bleibt `misst` unverändert
        misst, standard = messakteur.standard(db, ebene, misst, ort, pruefart)
        version = _kriterium_einfuegen(db, eintrag_id, schluessel, messbar, pruefart, wer["id"], ebene, pruefung, m, misst, ort, stufe, messung, messzeitpunkt)
        ausnahme = _ausnahme_setzen(db, eintrag_id, schluessel, version, ausnahme)
        werte_von = _werte_von_setzen(db, eintrag_id, schluessel, version, werte_von)
        if ebene == "story" and eintrag["status"] != "entwurf" and _vererbte_fehlen(db, eintrag):  # Eintrag 040 (M3): eine bereite Story verliert ihre vererbte Prüfung nicht.
            raise kern.Verweigert("vererbte_pruefung_fehlt", fehlt=[f"{a}:{b}" for a, b in _vererbte_fehlen(db, eintrag)])
        planung.geaendert(db, eintrag)
        gesetzt = db.execute("SELECT misst, ort, stufe, messung, messbar, messzeitpunkt FROM kriterien WHERE eintrag = ? AND schluessel = ? AND version = ?",
                             (eintrag_id, schluessel, version)).fetchone()
        mandat = aussen.mandat_hinweis(kern.misst_aussen(gesetzt))  # S-444 (PL-32 Nr. 4.1): das Mandat steht schon hier, nicht erst beim Abschluss
        kern.nachweis("backlog.kriterium_setzen", {"id": eintrag_id, "schluessel": schluessel, "version": version, "pruefung": pruefung,
                                                   **({"verschaerft": True} if verschaerfen else {}),
                                                   **({"misst": gesetzt["misst"], "ort": gesetzt["ort"]} if gesetzt["misst"] else {}),
                                                   **({"standard_messakteur": standard} if standard else {}),
                                                   **({"stufe": gesetzt["stufe"]} if gesetzt["stufe"] else {}),
                                                   **({"messung": gesetzt["messung"]} if gesetzt["messung"] else {}),
                                                   **({"messzeitpunkt": gesetzt["messzeitpunkt"]} if gesetzt["messzeitpunkt"] else {}),
                                                   **({"ausnahme": ausnahme} if ausnahme else {}),
                                                   **({"werte_von": werte_von} if werte_von else {})}, db=db)
    return {"id": eintrag_id, "schluessel": schluessel, "version": version, **({"stufe": gesetzt["stufe"]} if gesetzt["stufe"] else {}),
            **({"messung": gesetzt["messung"]} if gesetzt["messung"] else {}), **({"ausnahme": ausnahme} if ausnahme else {}),
            **({"messzeitpunkt": gesetzt["messzeitpunkt"]} if gesetzt["messzeitpunkt"] else {}), **({"mandat": mandat} if mandat else {}),
            **({"werte_von": werte_von} if werte_von else {})}


def _ausnahme_setzen(db, eintrag, schluessel, version, ausnahme):
    """S-521 (G-40): hält die Entscheidung D-n einer Soll- oder Kann-Ausnahme im Feld `kriterien.ausnahme` fest, leer ändert nichts. Geprüft wie bei der Abnahme
    (`_entscheidung_zur_messung`); ein Muss oder ein Kriterium ohne Stufe hat keine (`ausnahme_nur_soll_kann`). Eine neue Fassung nennt sie neu."""
    stufe = db.execute("SELECT stufe FROM kriterien WHERE eintrag = ? AND schluessel = ? AND version = ?", (eintrag, schluessel, version)).fetchone()["stufe"]
    ausnahme = _ausnahme_pruefen(db, eintrag, schluessel, stufe, ausnahme)
    if ausnahme:
        db.execute("UPDATE kriterien SET ausnahme = ? WHERE eintrag = ? AND schluessel = ? AND version = ?", (ausnahme, eintrag, schluessel, version))
    return ausnahme


def _werte_von_setzen(db, eintrag, schluessel, version, werte_von):
    """S-632 (Planprüfung P-4): hält `werte_von` an dieser Fassung fest, leer ändert nichts. Eine neue Fassung nennt es neu."""
    werte_von = _werte_von_pruefen(werte_von)
    if werte_von:
        db.execute("UPDATE kriterien SET werte_von = ? WHERE eintrag = ? AND schluessel = ? AND version = ?", (werte_von, eintrag, schluessel, version))
    return werte_von


def _werte_von_pruefen(werte_von):
    if not isinstance(werte_von, str) or werte_von not in WERTE_VON:
        raise kern.Verweigert("werte_von_ungueltig", erlaubt=list(WERTE_VON))
    return werte_von


def _ausnahme_pruefen(db, eintrag, schluessel, stufe, ausnahme):
    """Die geprüfte Kennung ohne Leerraum am Rand, leer bei leerer Angabe; sonst verweigert wie in `_ausnahme_setzen`."""
    if not isinstance(ausnahme, str):
        raise kern.Verweigert("ausnahme_ungueltig")
    ausnahme = ausnahme.strip()
    if not ausnahme:
        return ""
    if (stufe or "").lower() not in STUFEN_MIT_ENTSCHEIDUNG:
        raise kern.Verweigert("ausnahme_nur_soll_kann", stufe=stufe)
    _entscheidung_zur_messung(db, eintrag, schluessel, ausnahme)
    return ausnahme


def _kette_oben(db, eintrag):
    """0.16.6, OPL-51: Einträge, deren Kriterien `eintrag` tragen darf. Ein Feature: das Ziel oder Epic darüber und dessen Ziel. Eine Story: ihr Feature."""
    if eintrag["ebene"] == "story":
        return [eintrag["parent"]] if eintrag["parent"] else []
    kette, kennung = [], eintrag["parent"]
    while kennung and kennung not in kette:
        oben = db.execute("SELECT id, ebene, parent FROM eintraege WHERE id = ?", (kennung,)).fetchone()
        if oben is None or oben["ebene"] not in ("ziel", "epic"):
            break
        kette.append(oben["id"])
        kennung = oben["parent"]
    return kette


@kern.werkzeug("0.16.6: Zielkette Ziel → Feature → Story. Nennt, welches Kriterium darüber dieses Kriterium trägt, oder löst die Zuordnung mit `entfernen`. "
               "Feature: E-PO der Einheit, `traeger` ein Kriterium des Ziels oder Epics darüber. Story: T-PO des Teams, `traeger` ein Kriterium ihres Features. "
               "Form `<Eintrag>:<Schlüssel>`, etwa Z-3:k1; mehrere Träger je Kriterium gehen. Erzeugt keine neue Fassung, Ergebnisse bleiben gültig. "
               "Am Feature trägt ein Kriterium mit vererbter Prüfart (linter, test, schema, fachreview) kein Zielkriterium ohne (traeger_pruefart_unpassend). "
               "Hinzufügen geht bis zur Abnahme, nach der Freigabe nur nachträglich; entfernen nur im Entwurf oder solange die Planung in Phase B oder C ist. "
               "Jedes Muss eines Ziels (auch ohne Stufe) braucht einen Träger, bevor die Einheit fertig meldet; jedes Muss eines Features eine Story, bevor das "
               "Team fertig meldet. Ist eine der beiden Fassungen veraltet, frischt ein neuer Aufruf sie auf.")
def kriterium_traegt(eintrag_id: str, schluessel: str, traeger: str, entfernen: bool = False):
    """0.16.6, OPL-51: Weigerungen in dieser Reihenfolge: traeger_nur_feature_oder_story, kriterien_nur_po (Rechte wie `kriterium_setzen`), kriterium_unbekannt,
    traeger_ungueltig, traeger_unbekannt, traeger_nicht_in_kette, traeger_pruefart_unpassend (Feature-Kriterium mit vererbter Prüfart für ein Ziel- oder
    Epic-Kriterium ohne, Prüfung Befund 3a), status_falsch (am Ende), planung_eingefroren (Vorlage, Antrag), traeger_gesperrt (entfernen außerhalb von Entwurf
    und Phase B/C, Ersatz je Status), traeger_fehlt (entfernen ohne Zeile). Eine bestehende Zeile mit aktuellen Fassungen kommt als DECIDED `schon_da`
    zurück, ohne Eintrag in der Kette. Wirkung: Zeile in `kriterium_traeger` anlegen, auffrischen oder löschen; die Fertig-Marke fällt (`planung.geaendert`).
    S-691: Gilt k6 (Schalter des Gründers an, Planprüfer gilt, Planung freigegeben), nach planung_eingefroren `traegt_nur_ueber_k6` ohne offenen Antrag auf das
    Kriterium; mit ihm nennt der Aufruf die Träger der neuen Fassung (`kriterium_k6_traeger`, `vorgemerkt`), wirksam erst mit der Erteilung."""
    m = kern.modell()
    wer = kern.ich(m)
    if not isinstance(entfernen, bool):
        raise kern.Verweigert("entfernen_ungueltig")
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        ebene = eintrag["ebene"]
        if ebene not in ("feature", "story"):
            raise kern.Verweigert("traeger_nur_feature_oder_story", ebene=ebene)
        darf = ((ebene == "story" and kern.ist_team_po(wer["id"], eintrag["team"], m))
                or (ebene == "feature" and kern.einheit_des_po(wer["id"], m) == eintrag["einheit"]))
        if not darf:
            raise kern.Verweigert("kriterien_nur_po")
        version = ergebnisse.aktuelle_version(db, eintrag_id, schluessel if isinstance(schluessel, str) else "")
        if version is None:
            raise kern.Verweigert("kriterium_unbekannt", eintrag=eintrag_id, schluessel=str(schluessel)[:64])
        oben = zielblick.traeger_lesen(traeger)
        if oben is None:
            raise kern.Verweigert("traeger_ungueltig", erwartet="<Eintrag>:<Schlüssel>, etwa Z-3:k1")
        traeger = f"{oben[0]}:{oben[1]}"
        traeger_version = ergebnisse.aktuelle_version(db, *oben)
        if traeger_version is None:
            raise kern.Verweigert("traeger_unbekannt", traeger=traeger)
        erlaubt = _kette_oben(db, eintrag)
        if oben[0] not in erlaubt:
            raise kern.Verweigert("traeger_nicht_in_kette", traeger=traeger, erlaubt=erlaubt,
                                  ersatz="Ein Feature trägt Kriterien seines Ziels oder Epics, eine Story Kriterien ihres Features.")
        if ebene == "feature" and not entfernen:  # 0.16.6, OPL-51 (Prüfung Befund 3a): sonst bräuchte das Muss weder Story noch Messung
            eigene_pruefart = _kriterium_aktuell(db, eintrag_id, schluessel)["pruefart"]
            oben_pruefart = _kriterium_aktuell(db, *oben)["pruefart"]
            if zielblick.pruefart_unpassend(eigene_pruefart, oben_pruefart):
                raise kern.Verweigert("traeger_pruefart_unpassend", pruefart=eigene_pruefart, traeger_pruefart=oben_pruefart,
                                      ersatz=f"Ein Kriterium mit Prüfart {eigene_pruefart} prüft jede Story mechanisch und belegt {traeger} nicht. Lege am Feature ein "
                                             "Kriterium mit Prüfart urteil oder zahl an, das den Wortlaut des Zielkriteriums trägt (`kriterium_setzen`), und ordne "
                                             "es zu; du misst es an der Feature-Abnahme.")
        if eintrag["status"] in ENDE:
            raise kern.Verweigert("status_falsch", status=eintrag["status"])
        planung.aenderung_pruefen(db, eintrag)
        antrag = _k6_traegt_antrag(db, eintrag, schluessel)  # S-691: None, solange k6 nicht gilt
        if antrag is not None:  # S-691 (Z36-k6): nach der Planfreigabe nur als Teil des offenen Antrags, wirksam mit seiner Erteilung
            liste = k6_traeger(db, antrag)
            if entfernen and traeger not in liste:
                raise kern.Verweigert("traeger_fehlt", traeger=traeger)
            if not entfernen and traeger in liste:
                return {"id": eintrag_id, "schluessel": schluessel, "traeger": traeger, "schon_da": True, "antrag": antrag["id"]}
            liste = sorted(set(liste) - {traeger}) if entfernen else sorted({*liste, traeger})
            db.execute("INSERT OR REPLACE INTO kriterium_k6_traeger (antrag, traeger, von, ts) VALUES (?, ?, ?, ?)",
                       (antrag["id"], json.dumps(liste, ensure_ascii=False), wer["id"], kern.jetzt_iso()))
            daten = {"id": eintrag_id, "schluessel": schluessel, "traeger": traeger, "entfernen": entfernen, "version": version, "traeger_version": traeger_version,
                     "antrag": antrag["id"], "vorgemerkt": True}
        else:
            if entfernen and not (eintrag["status"] == "entwurf" or planung.kriterien_offen(db, eintrag)):
                raise kern.Verweigert("traeger_gesperrt", status=eintrag["status"], ersatz=_traeger_gesperrt_ersatz(db, eintrag))
            vorhanden = db.execute("SELECT * FROM kriterium_traeger WHERE eintrag = ? AND schluessel = ? AND traeger = ?",
                                   (eintrag_id, schluessel, traeger)).fetchone()
            if entfernen and vorhanden is None:
                raise kern.Verweigert("traeger_fehlt", traeger=traeger)
            if not entfernen and vorhanden is not None and (vorhanden["version"], vorhanden["traeger_version"]) == (version, traeger_version):
                return {"id": eintrag_id, "schluessel": schluessel, "traeger": traeger, "schon_da": True}
            if entfernen:
                db.execute("DELETE FROM kriterium_traeger WHERE eintrag = ? AND schluessel = ? AND traeger = ?", (eintrag_id, schluessel, traeger))
            else:
                db.execute("INSERT OR REPLACE INTO kriterium_traeger (eintrag, schluessel, version, traeger, traeger_version, von, ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (eintrag_id, schluessel, version, traeger, traeger_version, wer["id"], kern.jetzt_iso()))
            planung.geaendert(db, eintrag)
            daten = {"id": eintrag_id, "schluessel": schluessel, "traeger": traeger, "entfernen": entfernen, "version": version, "traeger_version": traeger_version,
                     **({"aufgefrischt": True} if vorhanden is not None and not entfernen else {})}
        kern.nachweis("backlog.kriterium_traegt", daten, db=db)
    return daten


def _k6_traegt_antrag(db, eintrag, schluessel):
    """S-691 (Z36-k6, Entscheidung E1 des Gründers): Gilt k6 für den Eintrag (`planpruefung.k6_planung`), ändert sich `traegt` nur noch über einen offenen
    Antrag auf dieses Kriterium; ohne ihn `traegt_nur_ueber_k6`. Liefert den Antrag, None, solange k6 nicht gilt."""
    import planpruefung  # spät: planpruefung liest backlog
    if planpruefung.k6_planung(db, eintrag["id"]) is None:
        return None
    antrag = db.execute("SELECT * FROM kriterium_antraege WHERE eintrag = ? AND schluessel = ? AND status = 'offen'", (eintrag["id"], schluessel)).fetchone()
    if antrag is None:
        raise kern.Verweigert("traegt_nur_ueber_k6", ersatz="Nach der Planfreigabe ändert sich traegt nur mit einem Antrag (`kriterium_aendern_beantragen`), den "
                                                           "der Architekt mit Prüfbericht erteilt. Solange er offen ist, nennt `kriterium_traegt` die Träger der "
                                                           "neuen Fassung.")
    return antrag


def _kriterium_aktuell(db, eintrag_id, schluessel):
    """Die aktuelle Fassung eines Kriteriums (die Aufrufer haben geprüft, dass es eine gibt)."""
    return db.execute("SELECT * FROM kriterien WHERE eintrag = ? AND schluessel = ? ORDER BY version DESC LIMIT 1", (eintrag_id, schluessel)).fetchone()


def _traeger_gesperrt_ersatz(db, eintrag):
    """0.16.6, OPL-51 (Prüfung Befund 4): der Weg je Status der Planung. `traeger_gesperrt` kommt nur außerhalb von Entwurf und Phase B/C vor, in Vorlage und
    Antrag verweigert vorher `planung_eingefroren`."""
    p = planung.planung_von(db, eintrag["id"])
    status = p["status"] if p is not None else ""
    if status == "impuls":
        return "Nach der neuen Zielfreigabe ist die Planung wieder in Phase B; dann geht entfernen."
    if eintrag["ebene"] == "story":
        messen = "an der Abnahme der Story ehrlich (nicht erfüllt: `zurueckgeben`) und sag es deinem E-PO"
    else:
        messen = "an der Feature-Abnahme ehrlich (nicht erfüllt: eine Story beim T-PO nachbestellen) oder melde es Gruender mit escalate.gruender"
    return (f"Nach der Freigabe kommt nur ein Träger dazu, ein Impuls geht nicht mehr. Trägt das Kriterium das darüber nicht, miss es {messen}; "
            "verwerfen kann den Eintrag nur Gruender (`./firma verwerfen`).")


FELDER = ("was", "fuer_wen", "wozu", "konsequenz", "qualitaet")  # Eintrag 049: die Felder, die `eintrag_aendern` ändern darf; etappe und parent nicht


def _darf_anlegen(wer, eintrag, m):
    """Eintrag 049: wer diese Ebene anlegen darf. Ziel: Stab. Feature: E-PO der Einheit. Story: T-UT oder T-PO des Teams. Epic: niemand (nur ein Mensch)."""
    ebene = eintrag["ebene"]
    return ((ebene == "ziel" and kern.ist_stab(wer["id"]))
            or (ebene == "feature" and kern.einheit_des_po(wer["id"], m) == eintrag["einheit"])
            or (ebene == "story" and bool(eintrag["team"]) and (kern.ist_ut(wer["id"], eintrag["team"], m) or kern.ist_team_po(wer["id"], eintrag["team"], m))))


def _sha256(text):
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def _messplan_vorbereiten(wer, eintrag_id, text, andere, m):
    """S-539: (Feldwert, basis) des Messplans, vor der Transaktion, denn der Vorschlag liest mit git. Ohne Angabe und wo `eintrag_aendern` gleich selbst verweigert
    (unbekannt, kein Recht, falscher Status): ("", "")."""
    if text == "":
        return "", ""
    if not isinstance(text, str):
        raise kern.Verweigert("messplan_ungueltig", fehler=["kein_text"])
    if any(wert != "" for wert in andere.values()):
        raise kern.Verweigert("messplan_einzeln", ersatz="Erst die anderen Felder ändern, dann messplan allein: Der Vorschlag hängt an `aendert`.")
    with kern.lesen() as db:
        zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (eintrag_id,)).fetchone()
        if zeile is None or not _darf_anlegen(wer, zeile, m):
            return "", ""
        if zeile["ebene"] != "story":
            raise kern.Verweigert("story_feld_nur_story", ebene=zeile["ebene"], felder=["messplan"])
        if zeile["status"] != "entwurf" and not planung.bereit_aenderbar(db, zeile) and not planung.story_nachtragbar(db, zeile, ["messplan"]):  # S-508: wie `eintrag_aendern`
            return "", ""
        story, kriterien = dict(zeile), _kriterien_aktuell(db, eintrag_id)
    return messplan_modul.vorbereiten(story, kriterien, text, m), messplan_modul.basis(story, kriterien)


AENDERT_ZUSTIMMUNG_STATUS = ("bereit", "zurueck")


def _aendert_zustimmung(wer, eintrag, genannt, m):
    """S-1163 (OPL-267) Teil 3: `aendert` einer Story in bereit oder zurueck ändert nur der E-PO der Einheit der Story, und nur dieses Feld allein. Seine Änderung
    ist die Zustimmung; der T-PO und der T-UT verweigern `aendert_nur_mit_zustimmung`, bis der E-PO es tut (er bittet ihn über den Bus). True: Weg des E-PO.
    Sonst False (andere Felder, andere Status, andere Ebene gelten wie bisher)."""
    if "aendert" not in genannt or eintrag["ebene"] != "story" or eintrag["status"] not in AENDERT_ZUSTIMMUNG_STATUS:
        return False
    einheit = kern.einheit_des_po(wer["id"], m)
    if einheit is None or einheit != eintrag["einheit"]:
        raise kern.Verweigert("aendert_nur_mit_zustimmung", status=eintrag["status"], einheit=eintrag["einheit"],
                              ersatz="`aendert` einer Story in bereit oder zurück ändert der E-PO der Einheit: Bitte ihn über den Bus (Code, dann Text) mit dem neuen Wert.")
    if genannt != ["aendert"]:
        raise kern.Verweigert("aendert_allein", felder=genannt, ersatz="Der E-PO ändert in bereit oder zurück nur `aendert`, in einem Aufruf allein.")
    return True


@kern.werkzeug("Felder eines Eintrags ändern (Eintrag 049): was, fuer_wen, wozu, konsequenz, qualitaet; leer heißt unverändert, etappe und parent nie. Im Status entwurf, "
               "bereit nur wie unten (S-464, S-508), "
               "nie bei offener Zielfreigabe, nur wer die Ebene anlegen darf (Ziel: Stab, Feature: E-PO der Einheit, Story: T-UT oder T-PO des Teams). "
               "Nach einer abgelehnten Zielfreigabe: Felder hier ändern, Kriterien mit kriterium_setzen, dann erneut freigabe_anfragen. Die alten Texte zeigt `lesen` mit abschnitt aenderungen. "
               "S-434: An einer Story dazu die Pflichtfelder aendert, braucht und erzeugt, S-463: faehigkeiten und voraussetzungen. "
               "S-464: aendert, faehigkeiten und voraussetzungen in Phase C auch an einer bereiten Story, S-504: ebenso eingang. "
               "S-508: Nach der Planfreigabe alle Felder auch an einem bereiten Feature (E-PO der Einheit) und einer bereiten Story (T-PO des Teams). "
               "Einen neuen Einwand des Plan-Linters weigert sie dort, wenn dessen Tor an ist (planlinter_verstoss). "
               "S-539: `messplan` einer Story, allein in einem Aufruf und ebenfalls in Phase C auch an einer bereiten Story: „vorschlag“ übernimmt den Vorschlag der Plattform "
               "aus Testkarte und Kriterien, sonst JSON {stufen: [{zeitpunkt, tests}], neue_tests, kriterien: {schluessel: tests}, grund} mit zeitpunkt je_commit, "
               "vor_bericht oder vor_pruefung. Tests sind Testdateien, Knoten oder `pruefung:<id>`. Jedes Kriterium braucht einen Test (messplan_kriterium_ohne_test), "
               "eine Abweichung vom Vorschlag einen grund (messplan_grund_fehlt); die Weigerung nennt den Vorschlag. "
               "S-1163: `aendert` nennt Pfade im Repo des Produkts; ein absoluter Pfad, das Präfix produkte/<produkt>/, Freitext mit Leerraum oder Klammern verweigert "
               "aendert_kein_pfad (auch beim Anlegen). In bereit oder zurueck ändert `aendert` nur der E-PO der Einheit der Story, allein in einem Aufruf (Zustimmung); "
               "sonst aendert_nur_mit_zustimmung.")

@detail.ohne_zitat
def eintrag_aendern(eintrag_id: str, was: str = "", fuer_wen: str = "", wozu: str = "", konsequenz: str = "", qualitaet: str = "", aendert: str = "",
                    braucht: str = "", erzeugt: str = "", faehigkeiten: str = "", voraussetzungen: str = "", eingang: str = "", messplan: str = ""):
    m = kern.modell()
    wer = kern.ich(m)
    werte = {"was": was, "fuer_wen": fuer_wen, "wozu": wozu, "konsequenz": konsequenz, "qualitaet": qualitaet}
    vorlage_felder = {"aendert": aendert, "braucht": braucht, "erzeugt": erzeugt, "faehigkeiten": faehigkeiten, "voraussetzungen": voraussetzungen,
                      "eingang": eingang}
    plan, plan_basis = _messplan_vorbereiten(wer, eintrag_id, messplan, {**werte, **vorlage_felder}, m)
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        genannt = [feld for feld, wert in {**werte, **vorlage_felder, "messplan": messplan}.items() if wert != ""]
        epo_aendert = _aendert_zustimmung(wer, eintrag, genannt, m)  # S-1163 Teil 3: verweigert oder liefert True für den Weg des E-PO
        if not epo_aendert and not _darf_anlegen(wer, eintrag, m):
            raise kern.Verweigert("aendern_nur_wer_anlegt", ebene=eintrag["ebene"])
        bereit = planung.bereit_aenderbar(db, eintrag)  # S-508
        if eintrag["status"] != "entwurf" and not bereit and not epo_aendert and not planung.story_nachtragbar(db, eintrag, genannt):
            raise kern.Verweigert("nur_im_entwurf", status=eintrag["status"])
        if bereit and eintrag["ebene"] == "story" and not epo_aendert and not kern.ist_team_po(wer["id"], eintrag["team"], m):  # wie `bereit_setzen`; der T-UT ändert nur Entwürfe
            raise kern.Verweigert("bereit_nur_po")
        if eintrag["ebene"] == "ziel" and _in_freigabe(db, eintrag_id):
            raise kern.Verweigert("ziel_liegt_zur_freigabe", freigabe=_zielfreigabe_offen(db, eintrag_id), ersatz="Erst entscheidet Gruender über die offene Freigabe.")
        planung.aenderung_pruefen(db, eintrag)
        gegeben = {feld: wert for feld, wert in werte.items() if wert != ""}
        story_felder = _story_felder(eintrag["ebene"], vorlage_felder, eintrag_id)
        if plan and messplan_modul.basis(eintrag, _kriterien_aktuell(db, eintrag_id)) != plan_basis:  # S-539: zwischen Vorschlag und Transaktion geändert
            raise kern.Verweigert("messplan_veraltet", ersatz="Die Story hat sich währenddessen geändert: noch einmal setzen.")
        if plan:
            story_felder["messplan"] = plan
        if not gegeben and not story_felder:
            raise kern.Verweigert("nichts_zu_aendern", felder=list(FELDER))
        kern.pflicht(**gegeben)
        gegeben.update(story_felder)
        neu = {feld: wert for feld, wert in gegeben.items() if wert != eintrag[feld]}
        if not neu:
            raise kern.Verweigert("keine_aenderung")
        ausfuehrbarkeit.zuruecksetzen_pruefen(db, eintrag, neu, m)  # RS-24 (k3): nur mit dem Schalter vorbereitung_schwelle_b
        ts = kern.jetzt_iso()
        freigegeben = planung.planung_von(db, eintrag_id) if bereit else None
        einwaende = planlinter.vor_aenderung(db, freigegeben["id"], m) if bereit else None  # S-518: das zweite Tor der Planfreigabe
        db.execute(f"UPDATE eintraege SET {', '.join(f'{feld} = ?' for feld in neu)}, geaendert = ? WHERE id = ?", (*neu.values(), ts, eintrag_id))
        if eintrag["ebene"] == "story" and {"was", "wozu", "eingang"} & set(neu):  # S-504
            planung.eingang_tor(db, _eintrag(db, eintrag_id))
        kennungen = []
        for feld, wert in neu.items():
            kennung = kern.neue_id(db, "EA")
            kennungen.append(kennung)
            db.execute("INSERT INTO eintrag_aenderungen (id, eintrag, feld, vorher, nachher, von, ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (kennung, eintrag_id, feld, eintrag[feld], wert, wer["id"], ts))
        if bereit and eintrag["ebene"] == "story":  # nach dem Schreiben; eine Weigerung rollt es zurück
            ausfuehrbarkeit.aenderung_pruefen(db, _eintrag(db, eintrag_id), list(neu), m)
        if bereit:
            planlinter.nach_aenderung(db, freigegeben["id"], einwaende, m)
        planung.geaendert(db, eintrag)
        kern.nachweis("backlog.eintrag_aendern", {"id": eintrag_id, "felder": list(neu), "aenderungen": kennungen,
                                                  "sha256": {feld: {"vorher": _sha256(eintrag[feld]), "nachher": _sha256(wert)} for feld, wert in neu.items()}}, db=db)
    return {"id": eintrag_id, "felder": list(neu), "aenderungen": kennungen}


def aenderungen(db, eintrag_id):
    """Eintrag 049: die Änderungen an einem Eintrag (Entwurf, S-508 auch bereit), älteste zuerst."""
    return kern.zeilen(db.execute("SELECT id, feld, vorher, nachher, von, ts FROM eintrag_aenderungen WHERE eintrag = ? ORDER BY rowid", (eintrag_id,)))


@kern.werkzeug("Eintrag auf bereit setzen, nur mit Kriterien. Story: Team-PO. Feature: Einheiten-PO. Ziel nur über Freigabe.")
def bereit_setzen(eintrag_id: str):
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        ebene = eintrag["ebene"]
        if ebene == "ziel":
            raise kern.Verweigert("ziel_nur_ueber_freigabe", ersatz="freigabe_anfragen")
        darf = (ebene == "story" and kern.ist_team_po(wer["id"], eintrag["team"], m)) or (ebene == "feature" and kern.einheit_des_po(wer["id"], m) == eintrag["einheit"])
        if not darf:
            raise kern.Verweigert("bereit_nur_po")
        if eintrag["status"] != "entwurf":
            raise kern.Verweigert("status_falsch", status=eintrag["status"])
        if not _kriterien_aktuell(db, eintrag_id):
            raise kern.Verweigert("ohne_kriterien")
        fehlen = _vererbte_fehlen(db, eintrag) if ebene == "story" else []
        if fehlen:
            raise kern.Verweigert("vererbte_pruefung_fehlt", fehlt=[f"{a}:{b}" for a, b in fehlen],
                                  ersatz="kriterium_setzen mit dieser pruefart und pruefung an der Story, dann bereit_setzen")
        planung.aenderung_pruefen(db, eintrag)
        leer = planung.story_felder_fehlen(db, eintrag) if ebene == "story" else []
        if leer:  # S-434, G-2
            raise kern.Verweigert(f"pflichtfeld_leer:{leer[0]}", felder=leer,
                                  ersatz="Der T-UT oder T-PO trägt die Felder mit eintrag_aendern nach (nichts zu nennen: „keine“), dann bereit_setzen.")
        if ebene == "story":  # S-464: hier lässt sich alles noch ändern, an `team_fertig` nicht mehr
            ausfuehrbarkeit.bereit_pruefen(db, eintrag, m)
            messplan_modul.bereit_pruefen(db, eintrag, _kriterien_aktuell(db, eintrag_id))  # S-539: nur nachgeplant
            planlinter.nachgeplant_tor(db, eintrag, m)  # S-524 (H-20): nur nachgeplante Stories, nur, wo das Tor gilt
        etappe = planung.korrektur_bereit(db, eintrag)  # Prüfung zu 0.13.0 (R2-1): ein Korrektur-Feature liegt danach in der aktiven Etappe
        _status(db, eintrag_id, "bereit")
        planung.geaendert(db, eintrag)
        kern.nachweis("backlog.bereit_setzen", {"id": eintrag_id, **({"etappe": etappe} if etappe else {})}, db=db)
        if ebene == "story":  # RS-12 (S-736): Spur und Code des Übergangs
            spur.uebergang(db, eintrag_id, eintrag["status"], "bereit", "bereit_setzen")
    return {"id": eintrag_id, "status": "bereit", **({"etappe": etappe} if etappe else {})}


@kern.werkzeug("S-705: Release kennzeichnen (release=true) oder das Kennzeichen entfernen (false), an einer Story (T-PO ihres Teams oder E-PO ihrer Einheit) "
               "oder einem Feature (E-PO), nie durch den T-UT. Nur dieses Datenfeld zählt, nie ein Text. Release-Stories stehen in der Merge-Queue vor den "
               "anderen und reservieren die Hauptzweige schon mit dem ersten Pflicht-Messlauf am Kopf, der den Hauptzweig enthält, sonst mit dem fertigen Bericht.")
def release_kennzeichnen(eintrag_id: str, release: bool):
    m = kern.modell()
    wer = kern.ich(m)
    sperre_vorab = einspielsperre.vor_kennzeichen(eintrag_id) if release else {}  # S-719 Nachbesserung: git vor der Transaktion
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        ebene = eintrag["ebene"]
        if ebene not in ("story", "feature"):
            raise kern.Verweigert("release_nur_story_oder_feature", ebene=ebene)
        e_po = kern.einheit_des_po(wer["id"], m) == eintrag["einheit"]
        t_po = ebene == "story" and kern.ist_team_po(wer["id"], eintrag["team"], m)
        if not (e_po or t_po) or (ebene == "story" and kern.ist_ut(wer["id"], eintrag["team"], m)):
            raise kern.Verweigert("release_nur_po")
        if eintrag["status"] in ("abgenommen", "verworfen"):
            raise kern.Verweigert("status_falsch", status=eintrag["status"])
        if release:
            db.execute("INSERT OR IGNORE INTO release_kennzeichen (eintrag, von, ts) VALUES (?, ?, ?)", (eintrag_id, wer["id"], kern.jetzt_iso()))
            einspielsperre.nach_kennzeichen(db, sperre_vorab)  # S-719 Nachbesserung: das Feld schon berichteter Stories
        else:
            db.execute("DELETE FROM release_kennzeichen WHERE eintrag = ?", (eintrag_id,))
        mergequeue.fortschreiben(db, m)
        kern.nachweis("backlog.release_kennzeichnen", {"id": eintrag_id, "release": bool(release)}, db=db)
    return {"id": eintrag_id, "release": bool(release)}


@kern.werkzeug("Story ziehen: nur T-UT des Teams, nur bereit, zurueck oder mit abgelaufenem Claim, nur aus dem aktiven Sprint einer freigegebenen Planung. Liefert das Fence-Token für den Bericht. "
               "Über der Rundengrenze oder am Deckel je Runde verweigert es (angehalten), bis der T-PO die Story mit `fortsetzen` fortsetzt. "
               "Solange eine Vorgängerin weder abgenommen noch verworfen ist, verweigert es vorgaenger_offen. "
               "S-458: Wer schon einen offenen Claim hält, bekommt ut_hat_claim; ist das Fenster des gestaffelten Starts voll, staffel_fenster_voll.")
def ziehen(eintrag_id: str, minuten: int = 240):
    m = kern.modell()
    wer = kern.ich(m)
    if not 1 <= minuten <= CLAIM_MAX_MINUTEN:
        raise kern.Verweigert("minuten_ungueltig", hoechstens=CLAIM_MAX_MINUTEN)
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if eintrag["ebene"] != "story":
            raise kern.Verweigert("nur_stories_ziehbar")
        if not kern.ist_ut(wer["id"], eintrag["team"], m):
            raise kern.Verweigert("nur_ut_des_teams")
        if not vergabe.baut(wer["id"], m):  # S-604 (Z36-k9, k9-nurBauend): ein mitwirkender T-UT bekommt keinen Claim
            rolle = (m["agents"].get(wer["id"]) or {}).get("tut_rolle")
            raise kern.Verweigert("nur_bauend", rolle=rolle if isinstance(rolle, str) else None,
                                  ersatz="Zur Umsetzung zieht nur ein T-UT mit der Rolle bauend; die Rolle setzt das Modell (tut_rolle).")
        if db.execute("SELECT 1 FROM einschraenkungen WHERE art = 'team' AND ziel = ? AND status = 'aktiv'", (eintrag["team"],)).fetchone():
            raise kern.Verweigert("team_eingeschraenkt")
        status = eintrag["status"]
        abgelaufen = status in ("gezogen", "in_arbeit") and not eintrag["bericht_fertig"] and kern.zeit_lesen(eintrag["claim_ablauf"]) <= kern.jetzt()
        if status in ("gezogen", "in_arbeit") and not abgelaufen:
            raise kern.Verweigert("bereits_gezogen")
        if status not in ("bereit", "zurueck") and not abgelaufen:
            raise kern.Verweigert("status_falsch", status=status)
        wartet = aussen.offen_an(db, eintrag_id)
        if wartet:  # Eintrag 052: Die Story wartet auf einen Menschen. Auch kein Lauf von Hand zieht sie, sonst liefe die Arbeit am Ergebnis vorbei.
            raise kern.Verweigert("aussenschritt_offen", aussenschritt=wartet)
        mergequeue.fortschreiben(db, m, zieht=eintrag_id)  # S-705: ein abgelaufener Claim beendet die Release-Reservierung, bevor ein neuer ihn überschreibt; S-1723: wer zieht, behält die kurze
        darf, grund = planung.ziehbar(db, eintrag)  # Block 1: auch vorgaenger_offen
        if not darf:
            raise kern.Verweigert(grund, **({"vorgaengerinnen": planung.vorgaenger_offen(db, eintrag_id)} if grund == "vorgaenger_offen" else {}),
                                 **planung.ziehen_ersatz(grund))
        gesperrt = konsequenzautomat.sperre(db, eintrag)  # S-582: vor dem Halt, denn `fortsetzen` hebt die Sperre nicht auf; ausgeschaltet immer leer
        if gesperrt:
            raise kern.Verweigert(gesperrt, rote_iterationen=konsequenzautomat.rote_iterationen(eintrag, db))
        deckel = deckel_erreicht(db, eintrag)
        if runden_ueber(db, eintrag) or deckel:  # Eintrag 046: auch kein Lauf von Hand und kein retry, bis fortgesetzt ist. Sonst gälte FORTSETZEN_MAX nur für den Takt.
            raise kern.Verweigert("angehalten", grenze=runden_grenze(db, eintrag_id), **({"deckel": deckel_stand(db, eintrag)} if deckel else {}),
                                  ersatz=f"T-PO: entscheidung_buchen (nennt {eintrag_id}), dann fortsetzen. Danach Gruender oder das Sparring: ./firma story fortsetzen {eintrag_id}")
        andere = vergabe.offener_claim(db, wer["id"], ausser=eintrag_id, fuer=eintrag_id)
        if andere:  # S-458 (G-7, T-22): höchstens ein offener Claim je T-UT
            raise kern.Verweigert("ut_hat_claim", story=andere, ersatz=f"Schließe zuerst {andere} ab: fertiger Bericht oder zurueckgeben.")
        besetzen = schalter_an(BESETZEN_SCHALTER)
        if besetzen and wer["id"] == _feld(eintrag, "fachreviewer"):  # S-460, Befund 3 (k9): wer die Story fachlich prüft, setzt sie nicht um
            raise kern.Verweigert("fachreviewer_zieht_nicht", fachreviewer=wer["id"],
                                  ersatz="Umsetzen zieht ein anderer T-UT des Teams; den Fachreviewer wechselt nur der T-PO mit story_besetzen.")
        fence = eintrag["fence"] + 1
        ablauf = kern.in_minuten(minuten)
        db.execute(
            "UPDATE eintraege SET status = 'gezogen', claim_agent = ?, claim_instanz = ?, claim_ablauf = ?, fence = ?, geaendert = ? WHERE id = ?",
            (wer["id"], os.environ.get("COASE_INSTANZ", ""), ablauf, fence, kern.jetzt_iso(), eintrag_id),
        )
        # S-460 (Z36-k9, A1): `bauend` setzt die Plattform beim ersten Ziehen auf den ziehenden T-UT, nur mit dem Schalter von S-459, nie über einen
        # Eintrag hinweg (das ändert nur `story_besetzen`) und nie auf den Fachreviewer (der zieht nicht, oben). Kein Recht eines Agenten: Die Schreibstelle
        # ist das Ziehen selbst. Befund 3: Erstes Ziehen heißt das erste mit eingeschaltetem Schalter und leerem Feld, auch wenn die Story davor schon
        # gezogen war (fence > 0); sonst bliebe sie ohne `bauend`.
        bauend_neu = wer["id"] if besetzen and not _feld(eintrag, "bauend") else ""
        if bauend_neu:
            db.execute("UPDATE eintraege SET bauend = ? WHERE id = ?", (bauend_neu, eintrag_id))
        vergabe.buchen(db, eintrag_id, wer["id"])  # S-458: gestaffelter Start
        kern.nachweis("backlog.ziehen", {"id": eintrag_id, "fence": fence, "ablauf": ablauf, **({"bauend": bauend_neu} if bauend_neu else {})}, db=db)
        spur.uebergang(db, eintrag_id, status, "gezogen", "ziehen_nach_claim_ablauf" if abgelaufen else "ziehen")  # RS-12 (S-736): der Claim
    return {"id": eintrag_id, "fence": fence, "ablauf": ablauf, "status": "gezogen"}


def _arbeitsbaum(repo, ordner, zweig):
    """Legt den Worktree an oder findet den vorhandenen. Git läuft außerhalb der Transaktion. Die Identität kommt aus dem Repo.
    0.15.0, Baustein b (B5): ohne Hooks (`integration.OHNE_HOOKS`). Erzwingt: Ein Hook in `produkte/<p>/.git/hooks/` (post-checkout, reference-transaction,
    post-index-change) läuft nicht mit den Rechten des Menschen, wenn irgendeine Story einen Arbeitsbaum anlegt (Bestandsaufnahme b, 2.2 Zeile 6).
    Härtung zu 054: erst nach `prueflauf.git_konfiguration_pruefen`, denn `worktree add` checkt aus (Filter) und schaut in den Index (fsmonitor); dazu ohne
    geerbte GIT_*-Variablen, ohne Nachholen über das Netz und ohne fsmonitor (`sicherung.git_umgebung`, Prüfung zu 054, Befund 2)."""
    prueflauf.git_konfiguration_pruefen(repo)
    if (ordner / ".git").exists():
        return False
    ordner.parent.mkdir(parents=True, exist_ok=True)
    def git(*teile):
        return subprocess.run(["git", "-C", str(repo), *integration.OHNE_HOOKS, *teile], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              env=sicherung.git_umgebung())
    vorhanden = git("rev-parse", "--verify", "-q", f"refs/heads/{zweig}").returncode == 0
    fertig = git("worktree", "add", str(ordner), zweig) if vorhanden else git("worktree", "add", "-b", zweig, str(ordner))
    if fertig.returncode != 0:
        raise kern.Verweigert("arbeitsbaum_fehlgeschlagen", code=fertig.returncode)
    return True


def _werkstatt_ordner_pruefen(ordner, produkt):
    """Korrektur 0.15.0 (sicherheit-b-4): Erzwingt vor dem Anlegen, dass `werkstatt/<story>/<produkt>` unter `werkstatt/` liegt und keine Stufe davon
    (werkstatt, Story, Produkt) ein Symlink ist, auch kein hängender. Sonst `arbeitsbaum_fehlt` wie `werkstatt._arbeitsbaum`; nichts wird angelegt."""
    stufe, stufen = kern.home() / "werkstatt", []
    stufen.append(stufe)
    for teil in ordner.relative_to(stufe).parts:
        stufe = stufe / teil
        stufen.append(stufe)
    wurzel = kern.home().resolve() / "werkstatt"
    if any(s.is_symlink() for s in stufen) or not Path(os.path.realpath(ordner)).is_relative_to(wurzel):
        raise kern.Verweigert("arbeitsbaum_fehlt", produkte=[produkt], hinweis="werkstatt/<story>/<produkt> ist ein Symlink oder liegt außerhalb von werkstatt/.")


def _vorschlag_klon(geruest, ordner, zweig):
    """Ein eigener Klon, kein Worktree: Die Sandbox sperrt `geruest/` samt `.git`, darin könnte der Architekt nicht committen. Push geht an die Quelle des Gerüsts."""
    if (ordner / ".git").exists():
        return False
    ordner.parent.mkdir(parents=True, exist_ok=True)
    def git(*teile, repo=geruest):
        return subprocess.run(["git", "-C", str(repo), *teile], capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if git("clone", "--quiet", "--", str(geruest), str(ordner)).returncode != 0:
        raise kern.Verweigert("arbeitsbaum_fehlgeschlagen")
    quelle = git("remote", "get-url", "origin").stdout.strip()
    for teile in ((["remote", "set-url", "origin", quelle] if quelle else ["remote", "remove", "origin"]),
                  ["config", "--local", "user.name", git("config", "user.name").stdout.strip()],
                  ["config", "--local", "user.email", git("config", "user.email").stdout.strip()],
                  ["checkout", "--quiet", "-b", zweig]):
        if git(*teile, repo=ordner).returncode != 0:
            raise kern.Verweigert("arbeitsbaum_fehlgeschlagen")
    return True


@kern.werkzeug("Nach `ziehen`: legt den Arbeitsbaum zur Story an, `werkstatt/<story>/<produkt>` auf dem Zweig `story/<story>`, abgezweigt vom Hauptzweig des Produkts. Nur mit gültigem Claim und Fence-Token. "
               "`produkt` kann fehlen, wenn es nur eines gibt oder dein Team genau ein Produkt nennt (Eintrag 049); nennt dein Team Produkte, nur diese. "
               "Ein Produkt aus dem Gerüst (etwa organisation) nur, wenn dein Team es nennt (Eintrag 052). "
               "Committen danach mit `commit_erstellen`, einarbeiten mit `einarbeiten_anfordern`; git im Bash nur lesend, als `git -C werkstatt/<story>/<produkt> …`.")
@integration.meldet
def arbeitsbaum_anlegen(eintrag_id: str, fence: int, produkt: str = ""):
    m = kern.modell()
    wer = kern.ich(m)
    produkt = werkstatt.produkt_waehlen(m, wer, produkt)  # 0.15.0, Baustein b: dieselbe Wahl wie bei commit_erstellen und einarbeiten_anfordern
    repo = kern.home() / "produkte" / produkt
    with kern.lesen() as db:
        eintrag = _eintrag(db, eintrag_id)
    if eintrag["claim_agent"] != wer["id"] or eintrag["status"] not in ("gezogen", "in_arbeit"):
        raise kern.Verweigert("kein_claim")
    if eintrag["fence"] != fence:
        raise kern.Verweigert("fence_veraltet")
    if kern.zeit_lesen(eintrag["claim_ablauf"]) <= kern.jetzt():  # S-408 (A-k23 Teil 4, T-93): ohne gültigen Claim keine Handlung an der Story
        raise kern.Verweigert("claim_abgelaufen")
    ordner = kern.home() / "werkstatt" / eintrag_id / produkt
    _werkstatt_ordner_pruefen(ordner, produkt)  # Korrektur 0.15.0 (sicherheit-b-4): vor `.git`-Prüfung, mkdir und `worktree add`
    entscheidung = None
    if not (ordner / ".git").exists():  # S-402: Die Wahl des Wegs steht an, wenn der Arbeitsbaum entsteht; ein erneuter Aufruf kostet keinen Eintrag
        with kern.transaktion() as db:
            entscheidung = entscheidungspflicht.verlangen(db, m, wer["id"], eintrag_id, "weg")
    try:
        neu = _arbeitsbaum(repo, ordner, f"story/{eintrag_id}")
    except BaseException:
        if entscheidung:  # S-643 (D-411): Scheitert das Anlegen, bleibt der Eintrag frei; der zweite Versuch braucht keine neue Buchung
            with kern.transaktion() as db:
                entscheidungspflicht.freigeben(db, entscheidung)
        raise
    kern.nachweis("backlog.arbeitsbaum_anlegen", {"id": eintrag_id, "produkt": produkt, "neu": neu, **({"entscheidung": entscheidung} if entscheidung else {})})
    git = integration.befehl(eintrag_id, produkt)
    zweig = integration.hauptzweig(produkt) or "main"
    return {"ordner": f"werkstatt/{eintrag_id}/{produkt}", "zweig": f"story/{eintrag_id}", "neu": neu, "git": git,
            # 0.15.0, Baustein b (B9): Committen und Einarbeiten über die Werkzeuge; `git` bleibt die lesende Form für T-UT mit Shell.
            "hinweis": f"Committen: `commit_erstellen` mit eintrag_id {eintrag_id}, produkt {produkt} und einer nachricht. Den Hauptzweig ({zweig}) "
                       "arbeitet die Plattform ein (Merge-Queue). Du arbeitest ihn nur nach einer Rückgabe, deren Text es verlangt, ein, nie bei geändertem "
                       "Stand oder `objekte_unecht`: `einarbeiten_anfordern` mit quelle main, bei Konflikt Marken mit Edit lösen, dann `commit_erstellen`. "
                       "Ausnahme: Ist ein voller Lauf am eigenen Commit aus einem Grund der Umgebung rot (zum Beispiel sandbox_fehlt) und der Hauptzweig "
                       "inzwischen weiter, arbeitet der Umsetzer ihn ohne Rückgabe ein und misst den neuen Commit voll. "
                       f"Lesen mit Shell: `{git} status`, `{git} diff`, `{git} log`."}


@kern.werkzeug("Nur Architekt: eigener Klon des Gerüsts unter `werkstatt/architekt/<thema>/geruest` auf dem Zweig `vorschlag/<thema>`. Dort entsteht ein Vorschlag für die Grundstruktur, `geruest/` bleibt unberührt.")
def vorschlag_arbeitsbaum(thema: str):
    wer = kern.ich()
    if not kern.ist_architekt(wer["id"]):
        raise kern.Verweigert("nur_architekt")
    if not NAME.fullmatch(thema or ""):
        raise kern.Verweigert("thema_ungueltig")
    neu = _vorschlag_klon(kern.geruest(), kern.home() / "werkstatt" / "architekt" / thema / "geruest", f"vorschlag/{thema}")
    kern.nachweis("backlog.vorschlag_arbeitsbaum", {"thema": thema, "neu": neu})
    return {"ordner": f"werkstatt/architekt/{thema}/geruest", "zweig": f"vorschlag/{thema}", "neu": neu}


@kern.werkzeug("Bericht zu gezogener Story, nur mit gültigem Claim und Fence-Token. fertig=false ist ein Zwischenstand; fertig braucht Belege. "
               # S-429 (Z-38 A-k24 Teil 3, T-97)
               # S-652 (gestuft messen)
               "Hat die Story einen Arbeitsbaum in einem Produkt mit Pflicht-Suiten (vor_zustimmung), braucht fertig an dessen Commit eine volle grüne Messung jeder "
               "Pflicht-Suite, auch ohne Testkarte und auch, wenn die Story dort nichts ändert; eine "
               "Teilmessung, eine übernommene Messung oder eine Messung an einem anderen Commit zählt nicht. Fehlt eine, fordert die Plattform die Vollmessung "
               "selbst an und merkt den Bericht vor (messplan_offen, vorgemerkt): Ist die Vollmessung grün, nimmt sie den Bericht ohne neue Abgabe an, auch wenn "
               "dein Claim währenddessen abläuft (S-717); nur wer neu zieht, verwirft ihn. Ist ein "
               "Lauf nicht grün oder ohne Ergebnis, verfällt die Vormerkung, die Story bleibt bei dir, und ein Bericht am selben Commit verweigert messplan_rot. "
               "Ein neuer Commit verwirft die laufende Vollmessung. S-445: Bei Kriterien mit misst T-UT hältst du im fertigen Bericht in `messungen` "
               "{schlüssel: {status, wert, beleg}} fest, was du gemessen hast; Pflicht bei Stufe soll oder kann (messung_fehlt).")
@detail.ohne_zitat
def bericht_abgeben(eintrag_id: str, fence: int, zusammenfassung: str, belege: list = None, fertig: bool = True, messungen: dict = None):
    wer = kern.ich()
    kern.pflicht(zusammenfassung=zusammenfassung)
    if fertig and not belege:
        raise kern.Verweigert("bericht_ohne_beleg")
    if messungen and not fertig:  # S-445 (Fall S6): Nur der angenommene fertige Bericht bindet; ein Zwischenstand verwirft nichts stillschweigend
        raise kern.Verweigert("messung_nicht_offen", ersatz="`messungen` gehören in den fertigen Bericht.")
    baeume =prueflauf.koepfe(eintrag_id) if fertig else []  # Eintrag 040: Geprüft wird der Stand, der in den Hauptzweig kommt. Git außerhalb der Transaktion.
    if fertig:
        kaputt = integration.ungueltig(baeume)
        if kaputt:
            raise kern.Verweigert("arbeitsbaum_ungueltig", baeume=kaputt, ersatz=f"Jeder Arbeitsbaum steht auf story/{eintrag_id} und hat einen Commit.")
        offen = werkstatt.offen(eintrag_id)  # 0.15.0, Baustein b (B3): Eine offene Einarbeitung gehört erst abgeschlossen, sonst fehlte der eingearbeitete Stand.
        if offen:
            raise kern.Verweigert("einarbeitung_offen", produkte=offen, ersatz="Konflikte lösen, dann commit_erstellen; danach erneut berichten.")
        ohne = integration.ohne_hauptzweig(baeume)
        if ohne:
            raise kern.Verweigert("kein_hauptzweig", produkte=ohne, ersatz="In produkte/<produkt> ist kein Zweig ausgecheckt. Das richtet Gruender; gib die Story bis dahin nicht zurück.")
        fehlt = integration.fehlt_seit_rueckgabe(eintrag_id, baeume)  # S-1277: eng, nur nach einer Rückgabe der Art hauptzweig
        if fehlt:
            raise kern.Verweigert("hauptzweig_fehlt", produkte=fehlt,
                                  ersatz="Der Story-Zweig enthält den Hauptzweig der Rückgabe nicht. Arbeite ihn mit `einarbeiten_anfordern` (quelle main, je "
                                         "Produkt) ein, bei Konflikt Marken lösen und `commit_erstellen`, dann erneut berichten.")
        # S-704: Sonst wird der Bericht auch ohne eingearbeiteten Hauptzweig eingereiht; einarbeiten tut die Plattform, vorgespult wird nur mit Hauptzweig (`vorspulen`).
        with kern.lesen() as db:  # Eintrag 042: Ein Prüfauftrag gilt einem Commit. Ohne Arbeitsbaum im Produkt der Regel gibt es nichts zu prüfen.
            auftraege = fachreview.angefordert(db, eintrag_id)
        fehlen = sorted({p for _, p, c in fachreview.pflichten(baeume, kern.modell(), auftraege) if not c and p}) if auftraege else []
        if fehlen:
            raise kern.Verweigert("arbeitsbaum_fehlt", produkte=fehlen,
                                  ersatz="arbeitsbaum_anlegen für jedes Produkt, auch ohne Änderung; der Arbeitsbaum steht dann auf dem Hauptzweig. Dann erneut berichten.")
    # S-429 (A-k24 Teil 3), seit S-652 die Vollmessung: jede Pflicht-Suite voll am Commit. Git außerhalb der Transaktion. Eine Übernahme nach S-707 gibt es
    # hier nicht: Für den Bericht zählt nur, was am berichteten Commit selbst gemessen ist.
    plan, auswahl = messlauf.vollmessung_plan_auswahl(eintrag_id, baeume, kern.modell()) if fertig else ([], None)  # S-824: Auswahl der Story
    invarianten_vorab = invarianten.vor_bericht(eintrag_id, baeume) if fertig else None  # S-536: der Diff, ebenfalls außerhalb der Transaktion
    abgleich = eingriff.vor_bericht(eintrag_id, baeume) if fertig else None  # S-506 (H-6): ebenso
    sperre_vorab = einspielsperre.vor_bericht(eintrag_id, baeume) if fertig else None  # S-719 (E7-h): git außerhalb der Transaktion
    angestossen, pfadregeln = [], []
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if eintrag["status"] not in ("gezogen", "in_arbeit"):
            raise kern.Verweigert("status_falsch", status=eintrag["status"])
        if eintrag["bericht_fertig"]:
            raise kern.Verweigert("bericht_bereits_fertig")
        if eintrag["claim_agent"] != wer["id"]:
            raise kern.Verweigert("nicht_dein_claim")
        if fence != eintrag["fence"]:
            raise kern.Verweigert("fence_veraltet", aktuell=eintrag["fence"])
        if kern.zeit_lesen(eintrag["claim_ablauf"]) <= kern.jetzt():
            raise kern.Verweigert("claim_abgelaufen")
        if fertig:  # S-406 (A-k23 Teil 1, T-90): Sequenz Bau, Bericht, Messung, Prüfung, Abnahme; kein fertiger Bericht vor dem Ende eines Messlaufs
            _kein_sicherheitsbefund_frueher(db, eintrag)  # S-912: offener Sicherheitsbefund aus früherer Runde sperrt den fertigen Bericht
            eingriff.sperre_pruefen(db, abgleich, eintrag_id)  # S-876: hinter dem Schalter eingriff_sperre (ausgeliefert aus)
            laeuft = messlauf.offen_an(db, eintrag_id)
            if laeuft:
                raise kern.Verweigert("messlauf_offen", id=laeuft, ersatz="Der Messlauf läuft noch. Beende den Lauf, die Plattform weckt dich; berichte nach seinem Ende (`messlaeufe`).")
            pfadregeln = invarianten.tor_bericht(db, eintrag, invarianten_vorab, kern.modell())  # S-536 (R-22): vor jedem Anstoß einer Messung
            lage = messlauf.vollmessung_stand(db, plan)  # S-429 (A-k24 Teil 3): Prüfungen werden erst nach der grünen Messung geweckt
            rot = messlauf.bericht_rot(lage, plan, auswahl)  # S-824: nur Suiten der Auswahl der Story blockieren; Last-Zeitlimit siehe messlauf._last_neumessung
            if rot:
                raise kern.Verweigert("messplan_rot", laeufe=rot,
                                      ersatz="Die Vollmessung ist nicht grün, die Story bleibt bei dir (`messlaeufe` mit messlauf_id). Beheben, committen, erneut berichten.")
            # S-445: Fassungen und Stand der Abgabe. Gebunden wird erst der angenommene Bericht; bis dahin stehen sie nur in der Vormerkung.
            angaben = _schritt_angaben(db, eintrag, "T-UT", messungen, {b["produkt"]: b["commit"] for b in baeume if b["commit"]})
            if lage["fehlt"]:  # Anforderung und Vormerkung müssen stehen bleiben: Die Weigerung folgt erst nach der Transaktion
                entscheidung = entscheidungspflicht.verlangen(db, kern.modell(), wer["id"], eintrag_id, "bericht")  # S-402: mit der Abgabe, nicht mit der Annahme
                angestossen = messlauf.messplan_anstossen(db, kern.modell(), eintrag, wer["id"], lage["fehlt"])
                messlauf.bericht_vormerken(db, eintrag, wer["id"], fence, zusammenfassung, belege, plan, angestossen, entscheidung,
                                           schritt=json.dumps(angaben, ensure_ascii=False), auswahl=auswahl)
                invarianten.nachweisen(db, eintrag_id, pfadregeln)
        if not angestossen:
            # S-652: Eine Vormerkung derselben Abgabe (gleiche Runde und Fence) hat ihren Eintrag der Entscheidungspflicht schon verbraucht.
            merk = messlauf.vormerkung(db, eintrag_id) if fertig else None
            eigene = bool(merk) and (merk["runde"], merk["fence"], merk["agent"]) == (eintrag["runde"], fence, wer["id"])
            if eigene:
                entscheidung = merk["entscheidung"] or None
            else:
                entscheidung = entscheidungspflicht.verlangen(db, kern.modell(), wer["id"], eintrag_id, "bericht")  # S-402: kein Bericht ohne Eintrag
            kennung = kern.neue_id(db, "R")
            db.execute(
                "INSERT INTO berichte VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (kennung, eintrag_id, eintrag["runde"], wer["id"], eintrag["claim_instanz"], fence, zusammenfassung, json.dumps(belege or [], ensure_ascii=False), int(fertig), kern.jetzt_iso()),
            )
            db.execute("UPDATE eintraege SET status = 'in_arbeit', bericht_fertig = ?, geaendert = ? WHERE id = ?", (int(fertig), kern.jetzt_iso(), eintrag_id))
            weckregeln.bremse_loesen(db, eintrag_id)  # S-461: ein neuer Bericht erlaubt das Wecken wieder
            if fertig:
                integration.festhalten(db, eintrag, kennung, baeume)
                schritt_binden(db, eintrag, "T-UT", wer["id"], kennung, angaben)
                mergequeue.einreihen(db, eintrag_id, eintrag["runde"])
                mergequeue.fortschreiben(db, kern.modell())  # S-704: Ist die Story an der Reihe, reserviert sie mit dem Bericht
            if merk:  # Nacharbeit zu S-652: Eine fremde oder veraltete Vormerkung verfällt sichtbar (`messlauf.bericht_vormerkung_verworfen`). Erst hier,
                # weil die Kettenzeile sofort in der Datei steht: danach folgt nur noch die Zeile des Berichts.
                messlauf.vormerkung_loeschen(db, eintrag_id, "" if eigene else messlauf.VERWORFEN_CLAIM, akteur=None)
            invarianten.nachweisen(db, eintrag_id, pfadregeln)
            if fertig:  # S-506
                eingriff.festhalten(db, eintrag_id, eintrag["runde"], kennung, abgleich)
                einspielsperre.festhalten(db, eintrag_id, sperre_vorab)  # S-719: das Feld sperre_einspielen der Release-Story
            kern.nachweis("backlog.bericht_abgeben", {"id": eintrag_id, "bericht": kennung, "fertig": fertig, **({"entscheidung": entscheidung} if entscheidung else {}),
                                                      **({"stand": {b["produkt"]: b["commit"] for b in baeume if b["commit"]}} if fertig and baeume else {})}, db=db)
            spur.uebergang(db, eintrag_id, eintrag["status"], "in_arbeit", "bericht_abgeben")  # RS-12 (S-736)
    if angestossen:
        raise kern.Verweigert("messplan_offen", laeufe=angestossen, vorgemerkt=True,
                              ersatz="Die Plattform hat die Vollmessung aller Pflicht-Suiten am Commit angefordert und den Bericht vorgemerkt. Ist sie grün, "
                                     "nimmt die Plattform ihn ohne neue Abgabe an; sonst bleibt die Story bei dir (`messlaeufe`). Ein neuer Commit verwirft sie. "
                                     "Beende den Lauf, die Plattform weckt dich.")
    return {"id": kennung, "eintrag": eintrag_id, "status": "in_arbeit", "fertig": fertig}


def _stand_pruefen(db, eintrag, baeume):
    """Eintrag 040 (H1, H2): Jede Stufe nach dem Bericht prüft genau den berichteten Stand. Ein neuer Commit oder ein ungültiger Arbeitsbaum hält an."""
    unterschiede = integration.abweichung(db, eintrag, baeume)
    if unterschiede:
        raise kern.Verweigert("stand_geaendert", unterschiede=unterschiede, ersatz="Der Takt gibt die Story an den T-UT zurück; er berichtet neu.")


def _kante_haelt(db, eintrag):
    """S-505 (G-3): keine Prüfung, solange eine späte Kante die Story anhält."""
    haelt = planung.kante_haelt(db, eintrag)
    if haelt:
        raise kern.Verweigert(haelt[0], vorgaengerinnen=haelt[1], ersatz="Die Story wartet; der Takt weckt, sobald die Vorgängerin am Ende ist.")


def _pruefung_eintragen(db, eintrag, stufe, wer, notiz, neuer_status, **zusatz):
    kennung = kern.neue_id(db, "P")
    db.execute("INSERT INTO pruefungen VALUES (?, ?, ?, ?, ?, ?, ?)", (kennung, eintrag["id"], eintrag["runde"], stufe, wer, notiz, kern.jetzt_iso()))
    _status(db, eintrag["id"], neuer_status)
    kern.nachweis(f"backlog.{stufe}_pruefung", {"id": eintrag["id"], "status": neuer_status, **zusatz}, db=db)
    return kennung


@kern.werkzeug("Prüfung im Team bestanden (K5A): nur AM des Teams, nicht der Ersteller, kein offener Einwand, und jedes Kriterium mit Prüfart test, linter oder schema "
               "hat in dieser Runde einen grünen Prüflauf der Plattform für den aktuellen HEAD (sonst prueflauf_fehlt, prueflauf_rot, prueflauf_veraltet). "
               "Berührt die Story Pfade mit Pflicht-Review oder hat sie ein Kriterium fachreview, braucht es vorher ein Fachreview mit ok (sonst fachreview_fehlt). "
               "Die Pflichtprüfungen des Produkts (Eintrag 042) zählen wie Kriterien. Nicht bestanden heißt befund und zurueckgeben. "
               "S-445: Bei Kriterien mit misst T-AM hältst du in `messungen` {schlüssel: {status, wert, beleg}} fest, was du gemessen hast; Pflicht bei Stufe "
               "soll oder kann (messung_fehlt).")
@detail.ohne_zitat
def team_pruefung(eintrag_id: str, notiz: str = "", messungen: dict = None):
    m = kern.modell()
    wer = kern.ich(m)
    baeume = prueflauf.koepfe(eintrag_id)  # Git läuft außerhalb der Transaktion.
    with kern.lesen() as db:
        auftraege = fachreview.angefordert(db, eintrag_id)
    pflichten = fachreview.pflichten(baeume, m, auftraege)
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if not kern.ist_team_am(wer["id"], eintrag["team"], m):
            raise kern.Verweigert("nur_am_des_teams")
        if eintrag["status"] != "in_arbeit" or not eintrag["bericht_fertig"]:
            raise kern.Verweigert("status_falsch", status=eintrag["status"], bericht_fertig=eintrag["bericht_fertig"])
        if wer["id"] in _autoren(db, eintrag_id):
            raise kern.Verweigert("ersteller_prueft_nicht")
        _kein_einwand(db, eintrag)
        _stand_pruefen(db, eintrag, baeume)
        _kante_haelt(db, eintrag)
        laeuft = messlauf.offen_an(db, eintrag_id)  # S-406 (A-k23 Teil 1, T-90): Die Messung endet vor der Prüfung
        if laeuft:
            raise kern.Verweigert("messlauf_offen", id=laeuft, ersatz="Der Messlauf läuft noch. Beende den Lauf, die Plattform weckt dich; prüfe nach seinem Ende (`messlaeufe`).")
        if fachreview.angefordert(db, eintrag_id) != auftraege:
            raise kern.Verweigert("story_geaendert")  # Prüfung zu 042, Befund 7: Der Prüfauftrag hat sich seit dem Lesen geändert.
        fehlen = _vererbte_fehlen(db, eintrag)
        if fehlen:
            raise kern.Verweigert("vererbte_pruefung_fehlt", fehlt=[f"{a}:{b}" for a, b in fehlen])
        messlauf.nachmessung_tor(db, m, eintrag)  # S-471 (A-k24 Teil 3): nach einer Einarbeitung erst grün, dann prüfen
        commits = prueflauf.tor(db, eintrag, baeume)
        fachreview.tor(db, eintrag, pflichten)
        angaben = _schritt_angaben(db, eintrag, "T-AM", messungen, integration.berichtet(db, eintrag))
        kennung = _pruefung_eintragen(db, eintrag, "team", wer["id"], notiz, "geprueft_team", **({"commits": commits} if commits else {}))
        spur.uebergang(db, eintrag_id, eintrag["status"], "geprueft_team", "team_pruefung")  # RS-12 (S-736)
        schritt_binden(db, eintrag, "T-AM", wer["id"], kennung, angaben)
    return {"id": eintrag_id, "status": "geprueft_team"}


@kern.werkzeug("Prüfung außen bestanden (K5): nur Prüfzelle, nach der Teamprüfung, kein offener Einwand. Ohne Urteil kein Ja. Nie eine Prüfzelle, die einem Antrag "
               "auf ein Kriterium dieser Story zugestimmt hat (vier_augen_kriterium, 0.13.0). Hat der Takt den Hauptzweig eingearbeitet, erst nach grünem Prüflauf "
               "am neuen Commit (prueflauf_fehlt, prueflauf_rot, prueflauf_veraltet; 0.13.0) und mit den Pflicht-Reviews am neuen Stand (fachreview_fehlt, S-537). S-445: Bei Kriterien mit misst Prüfzelle hältst du in `messungen` "
               "{schlüssel: {status, wert, beleg}} fest, was du gemessen hast; Pflicht bei Stufe soll oder kann (messung_fehlt).")
@detail.ohne_zitat
def aussen_pruefung(eintrag_id: str, notiz: str = "", messungen: dict = None):
    m = kern.modell()
    wer = kern.ich(m)
    if not kern.ist_pruefzelle(wer):
        raise kern.Verweigert("nur_pruefzelle")
    baeume = prueflauf.koepfe(eintrag_id)
    vorab = fachreview.vorab_nach_einarbeiten(eintrag_id, baeume, m)  # S-537: git außerhalb der Transaktion
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if eintrag["status"] != "geprueft_team":
            raise kern.Verweigert("status_falsch", status=eintrag["status"])
        if wer["id"] in _autoren(db, eintrag_id):
            raise kern.Verweigert("ersteller_prueft_nicht")
        if wer["id"] in kriterium_pruefzellen(db, eintrag_id):  # 0.13.0, Block 3 (d): wer einem Kriterium zugestimmt hat, prüft nicht außen
            raise kern.Verweigert("vier_augen_kriterium", antraege=[z["id"] for z in db.execute(
                "SELECT id FROM kriterium_antraege WHERE eintrag = ? AND pruefzelle = ? ORDER BY rowid", (eintrag_id, wer["id"]))])
        _kein_einwand(db, eintrag)
        _stand_pruefen(db, eintrag, baeume)
        _kante_haelt(db, eintrag)
        laeuft = messlauf.offen_an(db, eintrag_id)  # S-406 (A-k23 Teil 1, T-90): Die Messung endet vor der Prüfung von außen
        if laeuft:
            raise kern.Verweigert("messlauf_offen", id=laeuft, ersatz="Der Messlauf läuft noch. Beende den Lauf, die Plattform weckt dich; prüfe nach seinem Ende (`messlaeufe`).")
        messlauf.nachmessung_tor(db, m, eintrag)  # S-471
        prueflauf.tor(db, eintrag, baeume)  # 0.13.0, Block 6: nach einer Einarbeitung des Takts laufen die Prüfläufe am neuen Commit neu
        fachreview.tor_nach_einarbeiten(db, eintrag, vorab)  # S-537 (H-51): und die Pflicht-Reviews werden neu gerechnet
        kern.tor_modell_pruefen(m, "aussen_pruefung")  # Korrektur 0.15.0 (betrieb-ad-1): nie in einem Lauf unter dem Modell der Art aussen_pruefung
        angaben = _schritt_angaben(db, eintrag, "Prüfzelle", messungen, integration.berichtet(db, eintrag))
        kennung = _pruefung_eintragen(db, eintrag, "aussen", wer["id"], notiz, "geprueft_aussen")
        spur.uebergang(db, eintrag_id, eintrag["status"], "geprueft_aussen", "aussen_pruefung")  # RS-12 (S-736)
        schritt_binden(db, eintrag, "Prüfzelle", wer["id"], kennung, angaben)
        architekt = _architekt_schritte(db, eintrag)
    return {"id": eintrag_id, "status": "geprueft_aussen", **({"messungen": architekt} if architekt else {})}


def _architekt_offen(db, eintrag):
    """S-527 (R-8): Die Muss-Kriterien (urteil, zahl) der Story, die der Architekt misst und die in der laufenden Runde noch kein Ergebnis aus einer Messung
    haben. Es gilt die jüngste Zeile: Nimmt der Architekt sein Ergebnis mit offen zurück, sperrt das Kriterium wieder. Leer, wenn die Regel nicht gilt
    (`planung.messregeln_gelten`). Eine Zahl mit Prüfskript misst nur der Messlauf."""
    if eintrag["ebene"] != "story" or not planung.messregeln_gelten(db, eintrag["id"]):
        return []
    offen = []
    for k in _kriterien_aktuell(db, eintrag["id"]):
        if k["pruefart"] not in T_PO_PRUEFARTEN or not planung.muss_des_architekten(k) or (k["pruefart"] == "zahl" and zaehlung.ist_messlauf_form(k["messung"])):
            continue
        e = db.execute("SELECT status FROM kriterium_ergebnisse WHERE eintrag = ? AND schluessel = ? AND version = ? AND runde = ? "
                       "AND quelle IN ('messung', 'aussenschritt') ORDER BY rowid DESC LIMIT 1",
                       (eintrag["id"], k["schluessel"], k["version"], eintrag["runde"])).fetchone()
        if e is None or e["status"] == "offen":
            offen.append(k)
    return offen


def _architekt_schritte(db, eintrag):
    """S-527 (R-8): legt je Kriterium aus `_architekt_offen` den Messschritt an der Story an, in der Transaktion der Außenprüfung: erst jetzt steht der Stand
    fest, und vorher sperrte er das Ziehen (`aussen.wartend`). Ein offener Schritt zu diesem Kriterium gilt weiter, gleich aus welcher Runde oder Planung und an
    welchem Bezug (R-7, Entdopplung); messbar ist er ab hier (`aussen.messbar`). Liefert die AS-n."""
    kennungen = []
    for k in _architekt_offen(db, eintrag):
        vorhanden = db.execute("SELECT id FROM aussenschritte WHERE art = 'messung' AND kriterium = ? AND status IN ('anfrage', 'in_arbeit') ORDER BY rowid",
                               (f"{eintrag['id']}:{k['schluessel']}",)).fetchone()
        if vorhanden:
            kennungen.append(vorhanden["id"])
            continue
        ergebnis = aussen.anlegen_intern(
            db, "messung", eintrag["id"], f"Messung an der Story: Kriterium {k['schluessel']} (Version {k['version']}) von {eintrag['id']}: {k['messbar']}.",
            f"Ergebnis mit Beleg, als Datei oder Notiz. Bis dahin wartet die Abnahme der Story {eintrag['id']}.", von="planung",
            kriterium=f"{eintrag['id']}:{k['schluessel']}")
        if ergebnis:
            kennungen.append(ergebnis["id"])
    return kennungen


# --- 0.15.0, Baustein c (Spec C3, C4): Abnahme als Code für zählbare Kriterien ------------------------------------------------------------------------------
T_PO_PRUEFARTEN = ("urteil", "zahl")  # was der T-PO misst, wenn weder Code noch ein Außenschritt es tut; test, linter, schema und fachreview haben ihr Tor
MISST_AUSSEN = ("Gruender", "Architekt")  # misst über einen Außenschritt der Art messung (`planung._messungen_anlegen`, sonst `_messungen_nachholen`), nicht der T-PO; Regel: `kern.misst_aussen`
MESSUNG_STATUS = ("erfuellt", "nicht_erfuellt")
# S-445 (BF-342): Diese Messakteure messen in ihrem eigenen Schritt der Story. `abnehmen` nimmt dafür keine Messung des T-PO (messung_nicht_offen), sondern
# verlangt den Beleg ihres Schritts in der laufenden Runde. Wert: (Stufe in `pruefungen`, leer: der fertige Bericht in `berichte`; Werkzeug des Schritts,
# das in den `werkzeuge` der Zeile in `platforms.messakteure` stehen muss).
SCHRITT_MESSER = {"T-UT": ("", "bericht_abgeben"), "T-AM": ("team", "team_pruefung"), "Prüfzelle": ("aussen", "aussen_pruefung")}
MESSUNG_FORM = {"<schlüssel>": {"status": "erfuellt|nicht_erfuellt", "wert": "gemessener Wert (Pflicht bei zahl)", "beleg": "Pfad:Zeile oder Kennung (P-n, PR-n, B-n)",
                                "entscheidung": "nur bei nicht_erfuellt und Stufe soll oder kann: Kennung D-n einer gebuchten Entscheidung (entscheidung_buchen), "
                                                "die die Story, ihr Feature, Epic oder Ziel nennt; dann wird trotzdem abgenommen"}}
# Korrektur 0.15.0 (N2): Stufen, deren nicht erfülltes Kriterium eine gebuchte Entscheidung trägt. Muss und ohne Stufe nie.
STUFEN_MIT_ENTSCHEIDUNG = ("soll", "kann")


def abnahme_lage(db, eintrag):
    """0.15.0, Baustein c (C3, C4): Wer misst welches aktuelle Kriterium einer Story für die Abnahme. Liefert {offen, ergebnisse, aussen, schritt, messlauf}:
    - `messlauf` (S-528, T-74): zahl mit Prüfskript ohne Ergebnis am berichteten Stand; nur der Messlauf setzt es, die Abnahme wartet. Gilt
      `kern.zahl_nur_messlauf`, auch jede andere zahl ohne Ergebnis der Zählung: Von Hand entsteht keines.
    - `schritt` (S-445): misst nach Feld T-UT, T-AM oder die Prüfzelle (`SCHRITT_MESSER`), noch ohne Ergebnis; nie der T-PO.
    - `ergebnisse`: Kriterien mit einem Ergebnis, das der T-PO nicht ersetzt. zahl mit Messvorschrift nur aus der Zählung am berichteten Stand
      (`zaehlung.ergebnis_am_stand`), urteil und zahl ohne Form aus einer Messung von Gruender oder dem Architekten (Quelle messung oder aussenschritt).
    - `offen`: was der T-PO in `abnehmen` mit `messungen` misst (Rückfall V1): urteil und zahl ohne Ergebnis, auch zahl mit Form, die nicht gezählt ist
      (`grund` nicht_gezaehlt, etwa ohne Prüflauf), damit die Story nicht ohne Weg stehen bleibt.
    - `aussen`: misst Gruender oder der Architekt (`kern.misst_aussen`: Feld misst oder Text, Korrektur 0.15.0), noch ohne Ergebnis; das misst der Außenschritt
      am Feature, nicht der T-PO.
    test, linter, schema (Prüflauf) und fachreview (Fachreview) haben ihr eigenes Tor und stehen hier nicht. Ein Ergebnis mit Status offen zählt nicht."""
    berichtet = integration.berichtet(db, eintrag)
    lage = {"offen": [], "ergebnisse": [], "aussen": [], "schritt": [], "messlauf": []}
    for k in _kriterien_aktuell(db, eintrag["id"]):
        if k["pruefart"] not in T_PO_PRUEFARTEN:
            continue
        basis = {"schluessel": k["schluessel"], "version": k["version"], "pruefart": k["pruefart"], "messbar": k["messbar"], "stufe": k["stufe"]}
        nur_messlauf = k["pruefart"] == "zahl" and (zaehlung.ist_messlauf_form(k["messung"]) or kern.zahl_nur_messlauf(k["ts"]))
        if nur_messlauf or k["pruefart"] == "zahl" and k["messung"] and kern.plattform_zaehlt(k):  # S-445: Wen die Zählung nicht ersetzt, für den gilt der Weg darunter
            e = zaehlung.ergebnis_am_stand(db, eintrag["id"], k, berichtet)
            if e is not None and e["status"] != "offen":
                lage["ergebnisse"].append({**basis, "status": e["status"], "wert": e["wert"], "soll": e["soll"], "quelle": e["quelle"], "ergebnis": e["id"]})
            elif nur_messlauf:
                lage["messlauf"].append(k["schluessel"])
            else:
                lage["offen"].append({**basis, "grund": "nicht_gezaehlt", "messung": zaehlung.kurz(k["messung"])})
            continue
        if _schritt_kriterium(k):
            bindung = _schritt_bindung(db, eintrag, k)[1]
            sperre, mensch = _sperrendes(db, eintrag, k, bindung is not None)
            neben = bindung is not None and bindung["status"] == "nicht_erfuellt"  # neben erfuellt von Gründer oder Sparring braucht es die Entscheidung
            e = sperre if sperre is not None else mensch if mensch is not None and mensch["status"] == "erfuellt" and not neben else None
            if e is None:
                lage["schritt"].append({**basis, "misst": k["misst"], "status": bindung["status"] if bindung else ""})
            else:
                lage["ergebnisse"].append({**basis, "status": e["status"], "wert": e["wert"], "soll": e["soll"], "quelle": e["quelle"], "ergebnis": e["id"]})
            continue
        e = db.execute("SELECT * FROM kriterium_ergebnisse WHERE eintrag = ? AND schluessel = ? AND version = ? AND quelle IN ('messung', 'aussenschritt') "
                       "ORDER BY rowid DESC LIMIT 1", (eintrag["id"], k["schluessel"], k["version"])).fetchone()
        e = _gezaehlt_nicht_erfuellt(db, eintrag["id"], k) or e
        if e is not None and e["status"] != "offen":
            lage["ergebnisse"].append({**basis, "status": e["status"], "wert": e["wert"], "soll": e["soll"], "quelle": e["quelle"], "ergebnis": e["id"]})
        elif kern.misst_aussen(k):
            lage["aussen"].append(k["schluessel"])
        else:
            lage["offen"].append({**basis, "grund": ""})
    return lage


def _gezaehlt_nicht_erfuellt(db, eintrag_id, k):
    """S-445 (BF-349 H4, eingegrenzt durch BF-350): Das jüngste gezählte Ergebnis zur geltenden Fassung am berichteten Stand, wenn es nicht_erfuellt ist, sonst
    None. Es hält an, auch wenn jetzt Gruender oder der Architekt misst; ein erfuellt aus messung oder aussenschritt löst es nicht ab. Eine Zählung an einem
    anderen Stand hält nicht an.
    S-534 (H-39, T-36): Auch wo die Plattform zählt, gilt ihr nicht_erfuellt für Anzeige und Feature-Tor; eine jüngere Handzeile erfuellt ersetzt es nicht."""
    if k["pruefart"] != "zahl" or not k["messung"]:
        return None
    z = zaehlung.ergebnis_am_stand(db, eintrag_id, k, integration.berichtet(db, _eintrag(db, eintrag_id)))
    return z if z is not None and z["status"] == "nicht_erfuellt" else None


def ergebnisse_mit_sperre(db, eintrag_id):
    """S-445 (k1 d, H6): `ergebnisse.ergebnisse_aktuell`, aber ein nicht abgelöstes nicht_erfuellt bleibt der Stand, auch wenn eine jüngere Zeile anders lautet.
    Für Anzeige (lesen, Dashboard, Zielblick) und Tore dieselbe Regel."""
    stand = ergebnisse.ergebnisse_aktuell(db, eintrag_id)
    eintrag = _eintrag(db, eintrag_id)
    if eintrag["ebene"] != "story":
        return stand
    for k in _kriterien_aktuell(db, eintrag_id):
        if k["pruefart"] not in T_PO_PRUEFARTEN:
            continue
        sperre = (_sperrendes(db, eintrag, k, _schritt_bindung(db, eintrag, k)[1] is not None)[0] if _schritt_kriterium(k)
                  else _gezaehlt_nicht_erfuellt(db, eintrag_id, k))
        if sperre is not None:
            stand[k["schluessel"]].update(status=sperre["status"], quelle=sperre["quelle"], wert=sperre["wert"], soll=sperre["soll"], beleg=sperre["beleg"],
                                          ts=sperre["ts"], ergebnis=sperre["id"])
    return stand


def _schritt_kriterium(k):
    """S-445 (k1 d): Ein urteil- oder zahl-Kriterium, das nach Feld `misst` der T-UT, der T-AM oder die Prüfzelle in ihrem Schritt misst."""
    return k["misst"] in SCHRITT_MESSER and not kern.misst_aussen(k)


def _stand_passt(db, eintrag, bindung):
    """S-445 (k1 d): Der gebundene Stand ist der berichtete. Hat der Takt danach eingearbeitet, muss je Produkt die Kette der Einarbeitungen dieser Runde den
    gebundenen Commit lückenlos mit dem berichteten verbinden (`integration.kette`). Ohne Arbeitsbaum nur, wenn die Runde keinen berichteten Stand hat."""
    berichtet = integration.berichtet(db, eintrag)
    gebunden = json.loads(bindung["stand"])
    if bindung["ohne_arbeitsbaum"]:
        return not gebunden and not berichtet
    return bool(gebunden) and set(gebunden) == set(berichtet) and all(gebunden[p] in integration.kette(db, eintrag, p, berichtet[p]) for p in gebunden)


def _schritt_bindung(db, eintrag, k):
    """S-445 (k1 d): (beleg, bindung, grund) zum Kriterium `k`. Maßgeblich ist nur der jüngste Schritt der Rolle in der laufenden Runde, kein Rückfall auf
    einen älteren und kein Zeitvergleich. Passt nicht alles, ist `bindung` None und `grund` kein_schritt, keine_bindung (auch Bestand), person, fassung,
    stufe (der bestandene Schritt ohne Angabe belegt bei soll oder kann nichts) oder stand."""
    stufe = SCHRITT_MESSER[k["misst"]][0]
    if stufe:
        beleg = db.execute("SELECT id, agent FROM pruefungen WHERE eintrag = ? AND runde = ? AND stufe = ? ORDER BY rowid DESC LIMIT 1",
                           (eintrag["id"], eintrag["runde"], stufe)).fetchone()
    else:
        beleg = db.execute("SELECT id, agent FROM berichte WHERE eintrag = ? AND runde = ? AND fertig = 1 ORDER BY rowid DESC LIMIT 1",
                           (eintrag["id"], eintrag["runde"])).fetchone()
    if beleg is None:
        return None, None, "kein_schritt"
    b = db.execute("SELECT * FROM schritt_bindungen WHERE schritt = ? AND schluessel = ?", (beleg["id"], k["schluessel"])).fetchone()
    if b is None:
        grund = "keine_bindung"
    elif (b["story"], b["runde"], b["misst"], b["person"]) != (eintrag["id"], eintrag["runde"], k["misst"], beleg["agent"]):
        grund = "person"
    elif b["version"] != k["version"]:
        grund = "fassung"
    elif b["herkunft"] == "schritt_bestanden" and not _ohne_ausnahme(k):
        grund = "stufe"
    elif not _stand_passt(db, eintrag, b):
        grund = "stand"
    else:
        return beleg, b, ""
    return beleg, None, grund


# Wie `kern.mensch_pruefen` den Gründer und das Sparring im eigenen Terminal speichert. Der Architekt steht dort unter eigenem Namen.
VON_MENSCH = tuple(f"mensch:{name}" for name in kern.MENSCHEN)


def _sperrendes(db, eintrag, k, schritt_gilt):
    """S-445 (k1 d): (sperre, mensch) zur geltenden Fassung eines Schritt-Kriteriums. `mensch` ist das jüngste Ergebnis des Gründers oder Sparrings oder None.
    `sperre` ist ein noch nicht abgelöstes nicht_erfuellt aus messung, aussenschritt oder Zählung oder None. Das des Gründers oder Sparrings löst nur ihr
    eigenes neues Ergebnis ab. Ein anderes löst ihr neues Ergebnis ab oder, wenn es eine Runde trägt, ein geltender
    Schritt (`schritt_gilt`) einer späteren Runde. Ohne Runde (Bestand) löst es nur ein Ergebnis des Gründers oder Sparrings ab. Reihenfolge ist die der
    Zeilen, kein Zeitvergleich."""
    zeilen = db.execute("SELECT rowid AS nr, * FROM kriterium_ergebnisse WHERE eintrag = ? AND schluessel = ? AND version = ? "
                        "AND quelle IN ('messung', 'aussenschritt', 'zaehlung') ORDER BY rowid", (eintrag["id"], k["schluessel"], k["version"])).fetchall()
    mensch = next((z for z in reversed(zeilen) if z["von"] in VON_MENSCH), None)
    if mensch is not None and mensch["status"] == "nicht_erfuellt":
        return mensch, mensch
    for z in reversed(zeilen):
        if z["status"] != "nicht_erfuellt" or z["von"] in VON_MENSCH or (mensch is not None and mensch["nr"] > z["nr"]):
            continue
        if z["runde"] is not None and schritt_gilt and z["runde"] < eintrag["runde"]:  # ein späteres erfuellt desselben Urhebers löst nichts ab
            continue
        return z, mensch
    return None, mensch


def _ohne_ausnahme(k):
    """Stufe soll oder kann: Nur hier gibt es die Ausnahme mit `entscheidung`, und nur hier sagt ein bestandener Schritt allein nichts über das Kriterium."""
    return (k["stufe"] or "").strip().lower() not in STUFEN_MIT_ENTSCHEIDUNG


def _schritt_angaben(db, eintrag, misst, messungen, stand):
    """S-445 (k1 d): Was der Schritt von T-UT (`bericht_abgeben`), T-AM (`team_pruefung`) oder Prüfzelle (`aussen_pruefung`) bindet: je Kriterium, das die
    Rolle misst, die Fassung bei der Abgabe, `stand` ({produkt: commit}, leer: ohne Arbeitsbaum) und `messungen` {schlüssel: {status, wert, beleg}}. Pflicht
    bei Stufe soll oder kann (`messung_fehlt`). Bei muss oder ohne Stufe ist der bestandene Schritt ohne Angabe die Aussage erfüllt (herkunft
    schritt_bestanden, wert und beleg leer), und nicht_erfuellt heißt zurückgeben (`kriterium_nicht_erfuellt`). Verweigert außerdem `messung_nicht_offen`,
    `messung_ungueltig`, `messwerkzeug_ausserhalb`. Schreibt nichts; ein Ergebnis entsteht erst bei `abnehmen`."""
    messungen = {} if messungen is None else messungen
    if not isinstance(messungen, dict):
        raise kern.Verweigert("messung_ungueltig", erwartet=MESSUNG_FORM)
    eigene = {k["schluessel"]: k for k in _kriterien_aktuell(db, eintrag["id"])
              if k["misst"] == misst and k["pruefart"] in T_PO_PRUEFARTEN and not kern.misst_aussen(k)}
    fremd = sorted(str(n) for n in messungen if n not in eigene)
    if fremd:
        raise kern.Verweigert("messung_nicht_offen", schluessel=fremd, offen=list(eigene))
    fehlt = [n for n, k in eigene.items() if not _ohne_ausnahme(k) and n not in messungen]
    if fehlt:
        raise kern.Verweigert("messung_fehlt", fehlt=fehlt, erwartet=MESSUNG_FORM,
                              hinweis="Bei Stufe soll oder kann hältst du in `messungen` fest, ob es erfüllt ist (ohne `entscheidung`).")
    werkzeug = SCHRITT_MESSER[misst][1]
    if eigene and not kern.messwerkzeug_erlaubt(misst, werkzeug):
        raise kern.Verweigert("messwerkzeug_ausserhalb", misst=misst, werkzeug=werkzeug)
    zeilen = {name: {"schluessel": name, "version": k["version"], "status": "erfuellt", "wert": "", "beleg": "", "herkunft": "schritt_bestanden"}
              for name, k in eigene.items() if name not in messungen}
    for name, angabe in messungen.items():
        k = eigene[name]
        wert = angabe.get("wert", "") if isinstance(angabe, dict) else None
        wert = str(wert) if isinstance(wert, (int, float)) and not isinstance(wert, bool) else wert
        if (not isinstance(angabe, dict) or not set(angabe) <= {"status", "wert", "beleg"} or angabe.get("status") not in MESSUNG_STATUS
                or not isinstance(wert, str) or not isinstance(angabe.get("beleg"), str) or not angabe["beleg"].strip()
                or (k["pruefart"] == "zahl" and not wert.strip())):
            raise kern.Verweigert("messung_ungueltig", schluessel=name, pruefart=k["pruefart"], erwartet=MESSUNG_FORM)
        if angabe["status"] == "nicht_erfuellt" and _ohne_ausnahme(k):
            raise kern.Verweigert("kriterium_nicht_erfuellt", kriterien=[name], ersatz=f"zurueckgeben mit art kriterium_nicht_erfuellt und kriterium {name}")
        zeilen[name] = {"schluessel": name, "version": k["version"], "status": angabe["status"], "wert": wert.strip(), "beleg": angabe["beleg"].strip(),
                        "herkunft": "angabe"}
    return {"stand": dict(stand), "kriterien": list(zeilen.values())}


def schritt_binden(db, eintrag, misst, person, schritt, angaben):
    """S-445 (k1 d): Bindet den angenommenen Schritt (R-n, P-n) an `angaben` aus `_schritt_angaben`, in derselben Transaktion. Für `backlog` und für die
    Annahme eines vorgemerkten Berichts (`messlauf.bericht_nach_vollmessung`). Nur anhängen."""
    stand = angaben["stand"]
    for z in angaben["kriterien"]:
        db.execute("INSERT INTO schritt_bindungen (schritt, story, runde, misst, person, schluessel, version, ohne_arbeitsbaum, stand, status, wert, beleg, "
                   "herkunft) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (schritt, eintrag["id"], eintrag["runde"], misst, person, z["schluessel"], z["version"], 0 if stand else 1,
                    json.dumps(stand, sort_keys=True), z["status"], z["wert"], z["beleg"], z["herkunft"]))


def _schritt_belege(db, eintrag, schritt, messungen):
    """S-445 (k1 d): Je Kriterium aus `lage["schritt"]` die Bindung des Schritts der Rolle (`_schritt_bindung`). Fehlt sie oder eine ihrer Angaben,
    `messung_messakteur_fehlt` mit `mangel`, bei jeder Stufe und auch mit D-n; Weg ist `zurueckgeben`. Der T-PO misst hier nichts. Hält die Rolle
    nicht_erfuellt fest (nur Stufe soll oder kann), nennt er in `messungen` nur {entscheidung: D-n}; ohne sie `kriterium_nicht_erfuellt`. Das Ergebnis führt
    Stand, Wert und Person aus der Bindung. Liefert (zeilen, rest): die Angaben fürs Ergebnis und die `messungen` ohne die verbrauchten."""
    rest = dict(messungen) if isinstance(messungen, dict) else messungen
    zeilen = []
    for k in schritt:
        name, misst = k["schluessel"], k["misst"]
        werkzeug = SCHRITT_MESSER[misst][1]
        beleg, bindung, grund = _schritt_bindung(db, eintrag, k)
        if bindung is None:
            raise kern.Verweigert("messung_messakteur_fehlt", kriterium=name, misst=misst, mangel=grund,
                                  ersatz=f"zurueckgeben (mit ursache): neue Runde, dann misst {misst} in seinem Schritt neu. Du misst es nicht.")
        if not kern.messwerkzeug_erlaubt(misst, werkzeug):
            raise kern.Verweigert("messwerkzeug_ausserhalb", misst=misst, werkzeug=werkzeug)
        status = bindung["status"]
        beschluss = ""
        if status == "nicht_erfuellt":
            angabe = rest.get(name) if isinstance(rest, dict) else None
            if (_ohne_ausnahme(k) or not isinstance(angabe, dict) or set(angabe) != {"entscheidung"} or not isinstance(angabe["entscheidung"], str)
                    or not angabe["entscheidung"].strip()):
                raise kern.Verweigert("kriterium_nicht_erfuellt", kriterien=[name], misst=misst,
                                      ersatz=f"zurueckgeben mit art kriterium_nicht_erfuellt und kriterium {name}" + (
                                          "" if _ohne_ausnahme(k) else f"; oder abnehmen mit messungen {{\"{name}\": {{\"entscheidung\": \"D-n\"}}}}"))
            beschluss = rest.pop(name)["entscheidung"].strip()
            _entscheidung_zur_messung(db, eintrag["id"], name, beschluss)
        angabe_da = bindung["herkunft"] == "angabe"
        notiz = (f"misst {misst}, Runde {eintrag['runde']}: " + ("festgehalten im Schritt" if angabe_da else "Schritt bestanden")
                 + (f"; Entscheidung {beschluss}, trotzdem abgenommen" if beschluss else ""))
        stand = json.loads(bindung["stand"])
        if bindung["ohne_arbeitsbaum"]:
            notiz += "; ohne Arbeitsbaum"
        elif stand != integration.berichtet(db, eintrag):  # `_stand_passt` hat die Kette geprüft
            notiz += "; commit_hash ist der Stand der Messung, danach hat der Takt den Hauptzweig eingearbeitet"
        zeilen.append({"schluessel": name, "version": k["version"], "status": status, "beleg": beleg["id"], "von": bindung["person"],
                       "produkt": ",".join(sorted(stand)), "commit_hash": ",".join(stand[p] for p in sorted(stand)),
                       "wert": bindung["wert"], "bezug": beschluss,
                       "notiz": notiz + (f". Beleg der Rolle: {bindung['beleg']}" if angabe_da else "")[:ergebnisse.TEXT_MAX - len(notiz)]})
    return zeilen, rest


def _messungen_pruefen(messungen, offen, db=None, eintrag_id="", am_feature=False):
    """0.15.0, Baustein c (C3): Erzwingt, dass der T-PO je offenem Schlüssel genau eine Messung {status, wert, beleg} übergibt (`messung_fehlt` mit den
    Schlüsseln und der verlangten Form, kein Kreislauf ohne Hinweis), keine für einen Schlüssel, den Code oder ein Außenschritt misst (`messung_nicht_offen`),
    jede in der Form (`messung_ungueltig`: status erfuellt oder nicht_erfuellt, beleg nicht leer, wert bei zahl). `nicht_erfuellt` heißt zurückgeben, nicht
    abnehmen (`kriterium_nicht_erfuellt`).
    Korrektur 0.15.0 (N2): Eine Messung mit status nicht_erfuellt darf `entscheidung` tragen (D-n). Bei Stufe soll oder kann nimmt der T-PO dann trotzdem
    ab; bei muss oder ohne Stufe bleibt es `kriterium_nicht_erfuellt`, gleich welche Kennung. Die Entscheidung muss gebucht sein (`entscheidung_unbekannt`)
    und die Story, ihr Feature, Epic oder Ziel in titel oder entscheidung nennen (`entscheidung_fremd`, wie bei `fortsetzen`). `entscheidung` neben erfuellt
    ist `messung_ungueltig`. Liefert {schluessel: {status, wert, beleg, entscheidung}}.
    0.16.6, OPL-51 (Befund 3): `am_feature` für die Messungen des E-PO am Feature (`_feature_messungen_pruefen`). Der Ersatz nennt dann die Handlung am
    Feature, eine Story beim T-PO nachbestellen, nicht `zurueckgeben` (eine Handlung an Stories)."""
    if messungen is None:
        messungen = {}
    if not isinstance(messungen, dict):
        raise kern.Verweigert("messung_ungueltig", erwartet=MESSUNG_FORM)
    namen = [k["schluessel"] for k in offen]
    fehlt = [n for n in namen if n not in messungen]
    if fehlt:
        raise kern.Verweigert("messung_fehlt", fehlt=fehlt, erwartet=MESSUNG_FORM,
                              hinweis="Je offenem Kriterium eine Messung in `messungen`; ist eines nicht erfüllt, `zurueckgeben` mit art kriterium_nicht_erfuellt "
                                      "(bei Stufe soll oder kann stattdessen mit `entscheidung` D-n abnehmen).")
    fremd = sorted(n for n in messungen if n not in namen)
    if fremd:
        raise kern.Verweigert("messung_nicht_offen", schluessel=fremd, offen=namen)
    sauber, stufen = {}, {}
    for k in offen:
        angabe = messungen[k["schluessel"]]
        wert = angabe.get("wert", "") if isinstance(angabe, dict) else None
        wert = str(wert) if isinstance(wert, (int, float)) and not isinstance(wert, bool) else wert
        beschluss = angabe.get("entscheidung", "") if isinstance(angabe, dict) else None
        if (not isinstance(angabe, dict) or not set(angabe) <= {"status", "wert", "beleg", "entscheidung"} or angabe.get("status") not in MESSUNG_STATUS
                or not isinstance(wert, str) or not isinstance(angabe.get("beleg"), str) or not angabe["beleg"].strip()
                or (k["pruefart"] == "zahl" and not wert.strip()) or len(angabe["beleg"]) > ergebnisse.TEXT_MAX or len(wert) > ergebnisse.TEXT_MAX
                or not isinstance(beschluss, str) or len(beschluss) > ergebnisse.TEXT_MAX
                or (beschluss.strip() and angabe["status"] != "nicht_erfuellt")):
            raise kern.Verweigert("messung_ungueltig", schluessel=k["schluessel"], pruefart=k["pruefart"], erwartet=MESSUNG_FORM)
        sauber[k["schluessel"]] = {"status": angabe["status"], "wert": wert.strip(), "beleg": angabe["beleg"].strip(), "entscheidung": beschluss.strip()}
        stufen[k["schluessel"]] = (k.get("stufe") or "").strip().lower()
    nicht = [n for n, m in sauber.items() if m["status"] == "nicht_erfuellt" and not (m["entscheidung"] and stufen[n] in STUFEN_MIT_ENTSCHEIDUNG)]
    if nicht:
        raise kern.Verweigert("kriterium_nicht_erfuellt", kriterien=nicht,
                              stufen={n: stufen[n] or "muss" for n in nicht},
                              ersatz=(FEATURE_NACHBESTELLEN.format(nicht[0]) if am_feature
                                      else f"zurueckgeben mit art kriterium_nicht_erfuellt und kriterium {nicht[0]}, Grund mit dem gemessenen Wert")
                                     + (f"; oder abnehmen mit entscheidung D-n (entscheidung_buchen, nennt {'das Feature' if am_feature else 'die Story'}) "
                                        "in der Messung" if stufen[nicht[0]] in STUFEN_MIT_ENTSCHEIDUNG else ""))
    for n, m in sauber.items():
        if m["entscheidung"]:
            _entscheidung_zur_messung(db, eintrag_id, n, m["entscheidung"])
    return sauber


ENTSCHEIDUNG_EBENEN = ("einheit", "unternehmen")  # Nachprüfung 0.15.0 (N2): buchen dürfen sie nur Tandem, Stab und Architekt (`nachweis.entscheidung_buchen`)


def _entscheidung_zur_messung(db, eintrag_id, schluessel, kennung):
    """Korrektur 0.15.0 (N2): Die Entscheidung D-n ist gebucht (`entscheidung_unbekannt`), hat die Ebene einheit oder unternehmen
    (`entscheidung_ebene_zu_tief`; so bucht sie nie der T-PO selbst) und nennt die Story oder einen ihrer Vorfahren (Feature, Epic, Ziel)
    in titel oder entscheidung (`entscheidung_fremd`). Die Tabelle `entscheidungen` hat keine Bezugsspalte; die Kennung im Text ist die engste Bindung,
    wie bei `fortsetzen`."""
    beschluss = db.execute("SELECT id, ebene, titel, entscheidung FROM entscheidungen WHERE id = ?", (kennung,)).fetchone() if db is not None else None
    if beschluss is None:
        raise kern.Verweigert("entscheidung_unbekannt", schluessel=schluessel, entscheidung=kennung,
                              ersatz=f"der E-PO bucht entscheidung_buchen (Ebene einheit) mit {eintrag_id} im titel, dann abnehmen mit ihrer Kennung in der Messung")
    if beschluss["ebene"] not in ENTSCHEIDUNG_EBENEN:  # Nachprüfung 0.15.0: kein T-PO schafft sich die Ausnahme selbst (Ebene agent oder team)
        raise kern.Verweigert("entscheidung_ebene_zu_tief", schluessel=schluessel, entscheidung=kennung, ebene=beschluss["ebene"],
                              erlaubt=list(ENTSCHEIDUNG_EBENEN), ersatz="eine Entscheidung des E-PO (Ebene einheit), des Stabs oder des Architekten (unternehmen)")
    kette = aussen._vorfahren(db, eintrag_id)
    text = f"{beschluss['titel']}\n{beschluss['entscheidung']}"
    if not any(re.search(KENNUNG_IM_TEXT.format(re.escape(e)), text) for e in kette):
        raise kern.Verweigert("entscheidung_fremd", schluessel=schluessel, entscheidung=kennung,
                              ersatz=f"eine Entscheidung, die {eintrag_id} oder ihr Feature, Epic oder Ziel in titel oder entscheidung nennt")


def _ergebnisse_tor(lage):
    """0.15.0, Baustein c (C2, C3): Ein nicht erfülltes Ergebnis von Code, Gruender oder dem Architekten hält die Abnahme an. Die Zählung gibt die Story im Takt
    vorher ohne Modell zurück; steht sie trotzdem hier, gibt der T-PO zurück."""
    gezaehlt = [e for e in lage["ergebnisse"] if e["status"] == "nicht_erfuellt" and e["quelle"] == "zaehlung"]
    if gezaehlt:
        raise kern.Verweigert("zaehlung_nicht_erfuellt", kriterien=[{"schluessel": e["schluessel"], "ist": e["wert"], "soll": e["soll"]} for e in gezaehlt],
                              ersatz=f"zurueckgeben mit art zaehlung und kriterium {gezaehlt[0]['schluessel']}")
    gemessen = [e["schluessel"] for e in lage["ergebnisse"] if e["status"] == "nicht_erfuellt"]
    if gemessen:
        raise kern.Verweigert("kriterium_nicht_erfuellt", kriterien=gemessen, ersatz=f"zurueckgeben mit art kriterium_nicht_erfuellt und kriterium {gemessen[0]}")
    if lage.get("messlauf"):  # S-528 (T-74): keine Zahl von Hand
        raise kern.Verweigert("zahl_nur_messlauf", kriterien=lage["messlauf"], ersatz="Läuft ein Messlauf, abwarten (`messlaeufe`); sonst zurueckgeben und "
                              "danach ein anderes Kriterium beantragen")


# --- 0.16.6, OPL-51, Teil C: Tor der Feature-Abnahme (Abschnitt 5, E-1, Befunde 2, 3, 7) ------------------------------------------------------------------
FEATURE_NACHBESTELLEN = ("nicht abnehmen: eine Story beim T-PO nachbestellen (`code_senden` und `inhalt_senden`), die {} erfüllt, und danach neu messen; "
                         "geht das nicht, escalate.gruender")


def _feature_offen(db, feature):
    """0.16.6, OPL-51 (Abschnitt 5): Was der E-PO am Feature in `abnehmen` mit `messungen` messen darf: eigene Kriterien mit Prüfart urteil oder zahl, deren
    aktuelles Ergebnis offen ist und die nicht Gruender oder der Architekt messen (`kern.misst_aussen`; die holt `_feature_messungen_nachholen` als Außenschritt
    nach). Anders als `abnahme_lage` an der Story ohne berichteten Stand und ohne Zählung. Liefert die Kriterien in der Form von `abnahme_lage` unter offen."""
    stand = ergebnisse.ergebnisse_aktuell(db, feature["id"])
    return [{"schluessel": k["schluessel"], "version": k["version"], "pruefart": k["pruefart"], "messbar": k["messbar"], "stufe": k["stufe"], "grund": ""}
            for k in _kriterien_aktuell(db, feature["id"])
            if k["pruefart"] in T_PO_PRUEFARTEN and stand.get(k["schluessel"], {}).get("status", "offen") == "offen" and kern.po_misst(k)]


def _feature_messungen_pruefen(db, feature_id, messungen, offen):
    """0.16.6, OPL-51 (Befund 3): Messungen des E-PO am Feature. Keine ist Pflicht: Ein Träger-Kriterium ohne Messstand hält erst `_feature_ziel_tor` an
    (`zielkriterium_ohne_messstand`), und ein Feature ohne Träger-Zeile nimmt der E-PO wie bisher ohne Messung ab (Altbestand). Erlaubt ist je Kriterium aus
    `_feature_offen` eine Messung (sonst `messung_nicht_offen`), in der Form und nach den Regeln von `_messungen_pruefen` (nicht erfüllt bei Muss oder ohne
    Stufe: `kriterium_nicht_erfuellt` mit dem Ersatz „Story beim T-PO nachbestellen“). Liefert {schluessel: {status, wert, beleg, entscheidung}}."""
    if messungen is None:
        return {}
    if not isinstance(messungen, dict):
        raise kern.Verweigert("messung_ungueltig", erwartet=MESSUNG_FORM)
    namen = [k["schluessel"] for k in offen]
    fremd = sorted(str(n) for n in messungen if n not in namen)
    if fremd:
        raise kern.Verweigert("messung_nicht_offen", schluessel=fremd, offen=namen,
                              hinweis="Am Feature misst du nur eigene Kriterien mit Prüfart urteil oder zahl, die noch kein Ergebnis haben und die nicht Gruender "
                                      "oder der Architekt messen.")
    return _messungen_pruefen(messungen, [k for k in offen if k["schluessel"] in messungen], db, feature_id, am_feature=True)


def _korrektur_eigene(db, feature_id):
    """S-529 (R-21): Prüft dieses Feature nur seine eigenen Kriterien? Ein Korrektur-Feature (`korrektur_von`), sobald M-17 beendet ist (`kern.m17_beendet`):
    Es behebt ja, was am Ziel nicht erfüllt gemessen ist. Davor sperrt ein nicht erfülltes Zielkriterium jedes Feature, das es trägt."""
    return bool(_eintrag(db, feature_id)["korrektur_von"]) and kern.m17_beendet()


def _ziel_neu_messen(db, feature_id):
    """S-529 (R-21): Nach der Abnahme eines Korrektur-Features ist ein nicht_erfuellt an den Zielkriterien, die es trägt, veraltet. Die Plattform legt am Ziel
    den Messschritt der Neumessung an und nennt darin den Anlass. Ist zu diesem Kriterium schon einer offen, gilt er. Das Ergebnis bekommt das Kennzeichen veraltet
    (`ergebnisse.veraltet_setzen`) und sperrt damit kein anderes Feature mehr. Ein Ergebnis schreibt die Plattform nicht: Bis zur Neumessung hält das alte die
    Zielabnahme. Liefert je Kriterium {kriterium, ergebnis, aussenschritt, neu}."""
    if not _korrektur_eigene(db, feature_id):
        return []
    veraltet = []
    for traeger, ergebnis in dict.fromkeys((p["traeger"], p["ziel_ergebnis"]) for p in zielblick.traeger_paare(db, feature_id)
                                           if p["ziel_status"] == "nicht_erfuellt" or p["ziel_veraltet"]):
        oben, _, schluessel = traeger.rpartition(":")
        eintrag = _eintrag(db, oben)
        schritt = aussen.anlegen_intern(db, "messung", oben if eintrag["ebene"] == "ziel" else eintrag["parent"],
                                        f"Neumessung, das Ergebnis ist veraltet durch Korrektur-Feature {feature_id}: Kriterium {schluessel} von {oben}.",
                                        "Ergebnis mit Beleg, als Datei oder Notiz. Bis dahin wartet die Abnahme des Ziels.", von="planung", kriterium=traeger)
        ergebnisse.veraltet_setzen(db, ergebnis, feature_id, schritt["id"] if schritt else "")
        veraltet.append({"kriterium": traeger, "ergebnis": ergebnis, "aussenschritt": schritt["id"] if schritt else "", "neu": bool(schritt and schritt["neu"])})
    return veraltet


def _feature_ziel_tor(db, feature_id, gemessen):
    """0.16.6, OPL-51 (Abschnitt 5, E-1, Befund 7): Für jedes Träger-Paar F:k → Z:k′ mit einem Muss an einer der beiden Seiten (`zielblick.traeger_paare`)
    braucht die Abnahme einen Messstand nach der einen Regel `zielblick.traeger_luecke`: Z:k′ ist `erfuellt`, oder F:k hat ein Ergebnis ungleich offen (auch
    in `gemessen`, diesem Aufruf), oder F:k hat eine vererbte Prüfart (deren Tor ist an den abgenommenen Stories gelaufen). Ein Stand, der nur aus den Stories
    abgeleitet ist, zählt nicht: Genau so war Z-19 grün, obwohl das Ziel nicht erreicht war.
    Weigert `kriterium_nicht_erfuellt` (`paare`), wenn Z:k′ `nicht_erfuellt` ist (Befund 7: am Zielkriterium zählt nur erfuellt, das sperrt jedes Feature,
    das es trägt) oder F:k nicht erfüllt ist, gleich aus welcher Quelle, auch mit Entscheidung D-n bei Stufe soll an F:k, solange Z:k′ ein Muss ist; sonst
    `zielkriterium_ohne_messstand` (`paare`, `messen`, `erwartet`). Ohne Träger-Zeile ist das Tor leer, es gilt das bisherige Verhalten (Altbestand)."""
    nicht, ohne, ziel_nicht = [], [], []
    korrektur = _korrektur_eigene(db, feature_id)
    # S-445: Feature-Kriterien, deren Feld einen anderen nennt, misst der E-PO nicht; wie bei „misst außen“ bleibt dafür nur escalate.gruender.
    fremde = {k["schluessel"] for k in _kriterien_aktuell(db, feature_id) if not kern.po_misst(k) and not kern.misst_aussen(k)}
    for paar in zielblick.traeger_paare(db, feature_id):
        if paar["schluessel"] in fremde and paar["pruefart"] in T_PO_PRUEFARTEN:
            paar = {**paar, "aussen": "anderer Messakteur"}
        status = gemessen[paar["schluessel"]]["status"] if paar["schluessel"] in gemessen else paar["status"]
        name = f"{paar['kriterium']}->{paar['traeger']}"
        if (paar["ziel_status"] == "nicht_erfuellt" and not korrektur) or status == "nicht_erfuellt":
            nicht.append(name)
            if paar["ziel_status"] == "nicht_erfuellt" and not korrektur:
                ziel_nicht.append(paar["traeger"])
        elif zielblick.traeger_luecke(paar["ziel_status"], status, paar["pruefart"], paar["ziel_pruefart"]) == "traeger_ohne_messstand":
            ohne.append((name, paar))
    if nicht:
        ersatz = FEATURE_NACHBESTELLEN.format(nicht[0].replace("->", " und damit "))
        if ziel_nicht:  # Prüfung Befund 4: eine Zwischenmessung am Zielkriterium, die erst eine spätere Etappe erfüllt
            erstes = ziel_nicht[0].replace(":", " ", 1)
            ersatz += (f"; ist das Zielkriterium ({', '.join(dict.fromkeys(ziel_nicht))}) nicht erfüllt gemessen, misst Gruender nach der neuen Story neu. Erfüllt "
                       "es erst eine spätere Etappe, melde es Gruender mit escalate.gruender: Er setzt die Messung zurück auf offen "
                       f"(`./firma kriterium ergebnis {erstes} --status offen --beleg \"…\" --mensch gruender`), dann misst du das Feature-Kriterium hier")
        raise kern.Verweigert("kriterium_nicht_erfuellt", paare=nicht, kriterien=list(dict.fromkeys(n.partition("->")[0] for n in nicht)), ersatz=ersatz)
    if ohne:
        unpassend = sorted({p["kriterium"] for _, p in ohne if p["unpassend"]})
        messen = sorted({p["schluessel"] for _, p in ohne if not p["aussen"] and not p["unpassend"]})
        aussen_offen = sorted({p["kriterium"] for _, p in ohne if p["aussen"] and not p["unpassend"]})
        ersatz = ([f"`abnehmen` mit `messungen` für {', '.join(messen)}: miss das Feature-Kriterium gegen den Wortlaut des Zielkriteriums (steht im Auftrag)"]
                  if messen else [])
        if aussen_offen:  # „misst außen“ ohne Ergebnis, auch wenn der Außenschritt abgelehnt ist: kein Weg für den E-PO, Gruender misst nach
            ersatz.append(f"{', '.join(aussen_offen)} misst laut Daten nicht du (Gruender, der Architekt oder ein anderer Messakteur): escalate.gruender, damit es gemessen wird "
                          f"(`./firma kriterium ergebnis {aussen_offen[0].replace(':', ' ', 1)} --status … --beleg \"…\" --mensch gruender`)")
        if unpassend:  # Prüfung Befund 3a: die Prüfart wurde nach dem Zuordnen vererbt; messen kann der E-PO sie nicht, Gruender misst das Zielkriterium
            ziele = sorted({p["traeger"] for _, p in ohne if p["unpassend"]})
            ersatz.append(f"{', '.join(unpassend)} hat eine vererbte Prüfart und belegt {', '.join(ziele)} nicht: escalate.gruender, damit Gruender das "
                          f"Zielkriterium misst (`./firma kriterium ergebnis {ziele[0].replace(':', ' ', 1)} --status … --beleg \"…\" --mensch gruender`)")
        raise kern.Verweigert("zielkriterium_ohne_messstand", paare=[n for n, _ in ohne], messen=messen, erwartet=MESSUNG_FORM, ersatz="; ".join(ersatz),
                              **({"aussen": aussen_offen} if aussen_offen else {}), **({"unpassend": unpassend} if unpassend else {}))


@kern.werkzeug("Abnehmen (K6). Story: Team-PO nach Außenprüfung. Nie, wer zu dieser Story einen Bericht abgegeben hat; wer die Story nur angelegt oder Kriterien gesetzt hat, darf abnehmen. "
               "Mit Arbeitsbaum spult die Abnahme den Hauptzweig des Produkts auf den Commit der Story vor; ist er weiter, verweigert sie (hauptzweig_weiter). "
               "Feature: Einheiten-PO, wenn jedes Kind abgenommen oder verworfen ist und mindestens eines abgenommen (Eintrag 048). Ziel nur Gruender oder das Sparring. "
               "0.13.0: Hat die Story ein Kriterium mit ort abnahmenotiz (misst der T-PO), ist `notiz` Pflicht (abnahmenotiz_fehlt) und steht in den Prüfungen. "
               "S-445: Was T-UT, T-AM oder die Prüfzelle misst, misst du nicht; es braucht den Beleg ihres Schritts (messung_messakteur_fehlt). Hält die Rolle bei "
               "soll oder kann nicht_erfuellt fest, nennst du in `messungen` nur {schlüssel: {entscheidung: D-n}}. "
               "Prüfläufe müssen am aktuellen Commit grün sein, auch nach einer Einarbeitung des Hauptzweigs durch den Takt (prueflauf_*); danach gelten auch die Pflicht-Reviews neu (fachreview_fehlt). "
               "0.15.0: Story: `messungen` je offenem Kriterium (urteil und zahl, die weder Code noch Gruender oder der Architekt misst; der Auftrag nennt sie) "
               "als {schlüssel: {status: erfuellt|nicht_erfuellt, wert, beleg}}, wert Pflicht bei zahl. Fehlt eines: messung_fehlt. Ist eines nicht erfüllt, "
               "nimm nicht ab, sondern `zurueckgeben` mit art kriterium_nicht_erfuellt und kriterium. Was die Plattform gezählt hat, misst du nicht "
               "(messung_nicht_offen); ein nicht erfülltes Zählergebnis verweigert zaehlung_nicht_erfuellt. "
               "Ausnahme (Korrektur 0.15.0): Bei Stufe soll oder kann darf eine nicht erfüllte Messung `entscheidung` tragen, die Kennung D-n einer gebuchten "
               "Entscheidung (entscheidung_buchen), die die Story, ihr Feature, Epic oder Ziel nennt; dann wird abgenommen, das Ergebnis bleibt nicht_erfuellt "
               "mit der Kennung. Bei muss oder ohne Stufe nie (kriterium_nicht_erfuellt); unbekannte Kennung: entscheidung_unbekannt, fremde: entscheidung_fremd. "
               "0.16.6, Feature: Trägt ein Kriterium des Features (`kriterium_traegt`) ein Ziel- oder Epic-Kriterium und ist eine der beiden Seiten ein Muss, "
               "braucht es einen Messstand: miss es in `messungen` (urteil und zahl ohne Ergebnis, Form wie an der Story) gegen den Wortlaut des "
               "Zielkriteriums; sonst zielkriterium_ohne_messstand. Ist es oder das Zielkriterium nicht erfüllt: kriterium_nicht_erfuellt, dann eine Story "
               "beim T-PO nachbestellen. Was Gruender oder der Architekt misst, legt die Abnahme als Außenschritt an (aussenschritt_offen). S-497: Ein Feature braucht ein Review "
               "des Architekten (review_fehlt, review_veraltet, review_nicht_erfuellt).")
@detail.ohne_zitat
def abnehmen(eintrag_id: str, notiz: str = "", messungen: dict = None):
    m = kern.modell()
    wer = kern.ich(m)
    vorgespult = []
    # 0.16.6, OPL-51 (Befund 2): am Feature immer, auch mit `messungen`; sonst ginge ein Kriterium, das Gruender oder der Architekt misst, ohne Messung durch
    nachgeholt = _feature_messungen_nachholen(m, wer, eintrag_id)
    if nachgeholt:  # Korrektur 0.15.0 (Restlücke): angelegt und committet, erst dann verweigert; sonst rollte die Weigerung den Außenschritt zurück
        raise kern.Verweigert("aussenschritt_offen", aussenschritt=nachgeholt[0], nachgeholt=nachgeholt)
    gegen = _release_gegenmessung_nachholen(m, wer, eintrag_id)  # S-1312: ebenso angefordert und committet, erst dann verweigert
    if gegen:
        raise _release_gegenmessung_verweigert(gegen)
    try:
        baeume = prueflauf.koepfe(eintrag_id)  # Git außerhalb der Transaktion, das Vorspulen am Ende der Prüfungen.
        befunde = _objekte_vorab(m, wer, eintrag_id, baeume)  # S-672: fsck außerhalb der Transaktion
        vorab = fachreview.vorab_nach_einarbeiten(eintrag_id, baeume, m)  # S-537: ebenso der Diff für die Pflicht-Reviews
        ergebnis = _abnehmen(m, wer, eintrag_id, notiz, baeume, vorgespult, messungen, befunde, vorab)
    except BaseException as fehler:
        integration.zuruecksetzen(vorgespult)
        # Härtung zu 054: Die Transaktion ist hier schon zurückgerollt. Eine unsichere Git-Konfiguration erreicht den T-PO als Grund
        # (`git_konfiguration_unsicher`, nichts vorgespult) und geht einmal an Stab und Gruender.
        integration.unsicher_melden(fehler)
        raise
    # S-654: erst nach der gespeicherten Abnahme und außerhalb des `try`; ein Fehler beim Räumen nimmt weder die Abnahme noch das Vorspulen zurück.
    geraeumt = werkstatt.raeumen([eintrag_id])
    return {**ergebnis, **({"arbeitsbaeume": geraeumt} if geraeumt else {})}


def _objekte_vorab(m, wer, eintrag_id, baeume):
    """S-672: Befund von fsck je Produkt der Story, nur wenn die Abnahme durch diesen T-PO überhaupt anstehen kann; sonst startet kein fsck, und die
    Transaktion verweigert mit ihrem Grund. Ändert sich das dazwischen, fehlt der Befund (`objekte_ungeprueft`)."""
    with kern.lesen() as db:
        zeile = db.execute("SELECT ebene, status, team FROM eintraege WHERE id = ?", (eintrag_id,)).fetchone()
    if zeile is None or zeile["ebene"] != "story" or zeile["status"] != "geprueft_aussen" or not kern.ist_team_po(wer["id"], zeile["team"], m):
        return {}
    return integration.objekte_vorab(b["produkt"] for b in baeume if b.get("commit"))


def _abnehmen(m, wer, eintrag_id, notiz, baeume, vorgespult, messungen=None, befunde=None, vorab=None):
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        ebene = eintrag["ebene"]
        if ebene in ("ziel", "epic"):
            raise kern.Verweigert("ziel_nur_mensch")
        # 0.16.6, OPL-51 (Abschnitt 5): `messungen_nur_story` entfällt; am Feature misst der E-PO (`_feature_offen`), Ziel und Epic sperrt ziel_nur_mensch.
        if ebene == "story":
            if not kern.ist_team_po(wer["id"], eintrag["team"], m):
                raise kern.Verweigert("nur_po_des_teams")
            if eintrag["status"] != "geprueft_aussen":
                raise kern.Verweigert("status_falsch", status=eintrag["status"])
        else:
            _feature_pruefen(db, m, wer, eintrag)
        if wer["id"] in _autoren(db, eintrag_id):
            raise kern.Verweigert("ersteller_nimmt_nicht_ab")
        wartet = aussen.offen_an(db, eintrag_id)
        if wartet:  # Eintrag 052, Punkt 8: Der Außenschritt hält auch die Abnahme an (blinde Prüfung 0.11.0, B2), nicht nur den Takt.
            raise kern.Verweigert("aussenschritt_offen", aussenschritt=wartet)
        if ebene == "story":
            vorgaengerinnen = planung.vorgaenger_offen(db, eintrag_id)  # S-705 (d): auch ohne Arbeitsbaum, wie beim Ziehen
            if vorgaengerinnen:
                raise kern.Verweigert("vorgaenger_offen", vorgaengerinnen=vorgaengerinnen)
            _kante_haelt(db, eintrag)  # S-505: auch eine offene Feature-Abhängigkeit
            laeuft = messlauf.offen_an(db, eintrag_id)  # S-406 (A-k23 Teil 1, T-90): Die Messung endet vor der Abnahme
            if laeuft:
                raise kern.Verweigert("messlauf_offen", id=laeuft, ersatz="Der Messlauf läuft noch. Beende den Lauf, die Plattform weckt dich; nimm nach seinem Ende ab (`messlaeufe`).")
            _kein_antrag_offen(db, eintrag_id)
        _kein_einwand(db, eintrag)
        gegen = _release_gegenmessung_offen(db, eintrag)  # S-1312: auch, wenn das Kennzeichen erst nach der Vorprüfung in `abnehmen` kam
        if gegen:
            raise _release_gegenmessung_verweigert(gegen)
        # 0.13.0, Block 3 (h): Misst der T-PO, steht seine Messung in der Notiz. Geprüft vor dem Vorspulen des Hauptzweigs.
        abnahmenotiz = [k["schluessel"] for k in _kriterien_aktuell(db, eintrag_id) if k["ort"] == "abnahmenotiz"] if ebene == "story" else []
        if abnahmenotiz and not (notiz or "").strip():
            raise kern.Verweigert("abnahmenotiz_fehlt", kriterien=abnahmenotiz)
        lage, gemessen, gemessen_k, schritt_belege, review = None, {}, [], [], {}
        if ebene == "story":  # 0.15.0, Baustein c: auch vor dem Vorspulen des Hauptzweigs
            lage = abnahme_lage(db, eintrag)
            _ergebnisse_tor(lage)
            architekt = [k["schluessel"] for k in _architekt_offen(db, eintrag)]
            if architekt:  # S-527 (R-8): auch ohne offenen Schritt, etwa nach einem abgelehnten
                raise kern.Verweigert("messung_architekt_offen", kriterien=architekt,
                                      ersatz=f"Der Architekt misst: ./firma kriterium ergebnis {eintrag_id} {architekt[0]} --status … --beleg \"…\" --als architekt")
            schritt_belege, eigene = _schritt_belege(db, eintrag, lage["schritt"], messungen)
            gemessen = _messungen_pruefen(eigene, lage["offen"], db, eintrag_id)
            gemessen_k = lage["offen"]
        else:  # 0.16.6, OPL-51 (Abschnitt 5, Befund 3): Messungen des E-PO am Feature, danach das Ziel-Tor je Träger-Paar
            offen = _feature_offen(db, eintrag)
            gemessen = _feature_messungen_pruefen(db, eintrag_id, messungen, offen)
            gemessen_k = [k for k in offen if k["schluessel"] in gemessen]
            _feature_ziel_tor(db, eintrag_id, gemessen)
            review = _review_tor(db, eintrag)
            _etappenfolge_tor(db, eintrag)  # S-612 (N-12 Teil 1): zuletzt, die Tore davor behalten ihren Grund
        if gemessen and not kern.messwerkzeug_erlaubt("T-PO", "abnehmen"):  # S-445: Story und Feature, derselbe Messakteur mit demselben Werkzeug
            raise kern.Verweigert("messwerkzeug_ausserhalb", misst="T-PO", werkzeug="abnehmen")
        if ebene == "story":
            _stand_pruefen(db, eintrag, baeume)
            prueflauf.tor(db, eintrag, baeume)  # 0.13.0, Block 6: grün am aktuellen Commit, auch nach einer Einarbeitung nach der Außenprüfung
            fachreview.tor_nach_einarbeiten(db, eintrag, vorab)  # S-537 (H-51): und die Pflicht-Reviews werden neu gerechnet
            messlauf.nachmessung_tor(db, m, eintrag)  # S-471: ebenso die Pflicht-Suiten nach einer Einarbeitung
            ziele = integration.berichtet(db, eintrag)  # Nie der HEAD von jetzt, immer der berichtete und geprüfte Commit.
            if ziele:
                vorgespult += integration.vorspulen(eintrag_id, ziele, befunde, db=db)
        db.execute("UPDATE eintraege SET status = 'abgenommen', abgenommen_von = ?, geaendert = ? WHERE id = ?", (wer["id"], kern.jetzt_iso(), eintrag_id))
        if ebene == "story":  # RS-13 (F-212): Spur und Code des Übergangs, vor jeder weiteren Zeile; das Feature bleibt draußen
            spur.uebergang(db, eintrag_id, eintrag["status"], "abgenommen", "abnehmen")
        if abnahmenotiz:
            db.execute("INSERT INTO pruefungen VALUES (?, ?, ?, ?, ?, ?, ?)", (kern.neue_id(db, "P"), eintrag_id, eintrag["runde"], "abnahme", wer["id"], notiz, kern.jetzt_iso()))
        kennungen = {}
        if gemessen:  # 0.15.0, Baustein c (C3): je Messung des T-PO ein Ergebnis, Quelle abnahme, am berichteten Stand; 0.16.6: am Feature ohne Stand
            stand = integration.berichtet(db, eintrag) if ebene == "story" else {}
            produkt, commit = ",".join(sorted(stand)), ",".join(stand[p] for p in sorted(stand))
            for k in gemessen_k:
                messung = gemessen[k["schluessel"]]
                # Korrektur 0.15.0 (N2): nicht erfüllt mit Entscheidung bleibt nicht_erfuellt, die Kennung steht in bezug und notiz
                beschluss = messung["entscheidung"]
                kennungen[k["schluessel"]] = ergebnisse.ergebnis_schreiben(db, eintrag_id, k["schluessel"], messung["status"], "abnahme", messung["beleg"], wer["id"],
                                                                           wert=messung["wert"], produkt=produkt, commit_hash=commit, version=k["version"],
                                                                           bezug=beschluss,
                                                                           notiz=(f"Entscheidung {beschluss}: Stufe {k['stufe']} nicht erfüllt, trotzdem abgenommen"
                                                                                  if beschluss else ""))["id"]
        if schritt_belege:  # S-445 (BF-342): Das Ergebnis läuft unter dem Messakteur, mit seinem Schritt als Beleg; die Abnahme trägt nur ein
            for z in schritt_belege:
                kennungen[z["schluessel"]] = ergebnisse.ergebnis_schreiben(
                    db, eintrag_id, z["schluessel"], z["status"], "messung", z["beleg"], z["von"], wert=z["wert"], bezug=z["bezug"],
                    produkt=z["produkt"], commit_hash=z["commit_hash"], version=z["version"], notiz=z["notiz"])["id"]
        # Korrektur 0.15.0 (Restlücke „misst außen“ ohne Außenschritt): Kam ein Kriterium, das Gruender oder der Architekt misst, nach Beginn der Etappe dazu
        # (neue Fassung, Nachplanung) oder liegt die Story außerhalb einer Planung, legt die Abnahme den Außenschritt am Feature nach, in dieser Transaktion.
        nachgeholt = _messungen_nachholen(db, eintrag, [(eintrag, lage["aussen"])]) if ebene == "story" else []
        veraltet = _ziel_neu_messen(db, eintrag_id) if ebene == "feature" else []  # S-529 (R-21)
        neu_messen = [v["aussenschritt"] for v in veraltet if v["neu"]]
        planung.nach_abnahme(db, eintrag_id)  # 0.13.0, Block 2: auch nach einer Story, denn ein Feature ist für seine Etappe fertig, wenn nur spätere offen sind
        kern.nachweis("backlog.abnehmen", {"id": eintrag_id, "ebene": ebene, "notiz": notiz, **({"hauptzweig": vorgespult} if vorgespult else {}),
                                           **({"messungen": nachgeholt} if nachgeholt else {}),
                                           **({"neu_messen": neu_messen} if neu_messen else {}), **({"veraltet": veraltet} if veraltet else {}),
                                           **({"ergebnisse": kennungen} if kennungen else {}), **review,
                                           **({"entscheidungen": {n: g["entscheidung"] for n, g in gemessen.items() if g["entscheidung"]}}
                                              if any(g["entscheidung"] for g in gemessen.values()) else {}),
                                           **({"code": {e["schluessel"]: e["ergebnis"] for e in lage["ergebnisse"]}} if lage and lage["ergebnisse"] else {})}, db=db)
    return {"id": eintrag_id, "status": "abgenommen", **({"hauptzweig": vorgespult} if vorgespult else {}), **({"ergebnisse": kennungen} if kennungen else {})}


def _release_gegenmessung_offen(db, eintrag):
    """S-1312 (F-304, Regel 2): die offenen Gegenmessungen einer Release-Abnahme; fehlende werden angefordert. Am Feature zählen seine abgenommenen
    Stories, denn sein Kennzeichen kann erst nach deren Abnahme kommen. Ohne `verteilung_schwer` leer."""
    stories = [eintrag] if eintrag["ebene"] == "story" else db.execute(
        "SELECT * FROM eintraege WHERE parent = ? AND ebene = 'story' AND status = 'abgenommen' ORDER BY id", (eintrag["id"],)).fetchall()
    return [o for s in stories if mergequeue.ist_release(db, s) for o in messlauf.release_gegenmessung_nachholen(db, s["id"], integration.berichtet(db, s))]


def _release_gegenmessung_nachholen(m, wer, eintrag_id):
    """Vor der Transaktion der Abnahme und in einer eigenen: In deren Transaktion rollte die Weigerung die angeforderte Gegenmessung zurück. Nur, wer jetzt
    abnehmen dürfte; alle anderen Weigerungen spricht `_abnehmen` aus."""
    if not messlauf.verteilung_ein():
        return []
    with kern.transaktion() as db:
        eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (eintrag_id,)).fetchone()
        if eintrag is None or eintrag["ebene"] not in ("story", "feature"):
            return []
        if eintrag["ebene"] == "feature":
            _feature_pruefen(db, m, wer, eintrag)
        elif eintrag["status"] != "geprueft_aussen" or not kern.ist_team_po(wer["id"], eintrag["team"], m):
            return []
        if wer["id"] in _autoren(db, eintrag_id):
            return []
        return _release_gegenmessung_offen(db, eintrag)


def _release_gegenmessung_verweigert(offen):
    return kern.Verweigert(messlauf.RELEASE_PFLICHT, offen=offen,
                           ersatz="Die Gegenmessung der Release-Story ist angefordert und läuft über den Takt; nimm nach ihrem Ende ab (`messlaeufe`). "
                                  "Bei Stand abweichend misst du den Commit neu (`messlauf_anfordern`).")


def _feature_pruefen(db, m, wer, eintrag):
    """Abnahme eines Features: Einheiten-PO der Einheit, Status bereit, jedes Kind am Ende und eines abgenommen (Eintrag 048). Korrektur 0.15.0
    (betrieb-ad-1): danach das Modell des Laufs (`kern.tor_modell_pruefen`, Art feature_abnahme)."""
    if kern.einheit_des_po(wer["id"], m) != eintrag["einheit"]:
        raise kern.Verweigert("nur_einheiten_po")
    if eintrag["status"] != "bereit":
        raise kern.Verweigert("status_falsch", status=eintrag["status"])
    _kinder_abgenommen(db, eintrag["id"])
    _kein_antrag_offen(db, eintrag["id"], ANTRAG_OBEN_ERSATZ)  # S-507: wie an der Story (S-635)
    offen = nacharbeit_offen(db, eintrag["id"])  # S-443 (k4-Nacharbeit)
    if offen:
        raise kern.Verweigert("nacharbeit_offen", id=eintrag["id"], einwaende=[e["id"] for e in offen], stories=sorted({e["story"] for e in offen}),
                              ersatz="eine Story beim T-PO bestellen und nach ihrer Abnahme `nacharbeit_erledigen`")
    etappen = etappenlauf.hindert_feature(db, eintrag)  # S-473 (A-k24 Teil 5)
    if etappen:
        raise kern.Verweigert("etappenlauf_offen", etappen=etappen, ersatz="Der Etappenlauf ist noch nicht grün; die Plattform misst.")
    _feature_ergebnisse_tor(db, eintrag["id"])
    _mangel_tor(db, eintrag["id"])  # S-529 (RN-3, Eintrag 098): ein zugestimmter, offener Mangel hält das Feature
    kern.tor_modell_pruefen(m, "feature_abnahme")


# --- S-612 (Z-40 k9, Träger N-12 Teil 1): Ein Feature wird nur in Etappenfolge abgenommen ---------------------------------------------------------------
# Regel: In einer freigegebenen Planung liegt die Etappe, auf deren Ende das Feature wartet (die letzte, in die es reicht, `planung._feature_lage`; dort hält
# es die Etappe, `planung._haelt`), nicht nach der aktiven. Sonst nähme die Abnahme einer späteren Etappe ihre Arbeit, die Planung spränge über sie, und die
# Zielmessschritte entstünden nicht zu Beginn der letzten Etappe (`planung._messungen_anlegen`). Ohne freigegebene Planung, und für Features ohne Etappe
# (Bestand), gilt die Regel nicht. Korrektur- und Einschub-Features liegen in der aktiven Etappe. Den Stand der Etappen davor nennt die Weigerung mit der Zahl
# aus E7-a (`dashboard.etappen_lage`, `dashboard.etappe_zeile`), die hier nicht neu gerechnet wird. Kein neues Verb, kein neues Recht.


def etappenfolge_offen(db, feature):
    """S-612: {planung, etappe, aktive_etappe}, wenn das Feature nach der Regel oben noch nicht abgenommen werden darf, sonst None. Liest nur. Auch der Takt
    weckt den E-PO zur Abnahme erst, wenn es None ist (`takt.faellige_arbeit`). Nachbesserung (Befund 1): None auch, wenn eine offene Story bis zur aktiven
    Etappe auf das Feature wartet (`_wartende_bis_aktiv`), sonst verklemmte die Planung."""
    plan = planung.planung_von(db, feature["id"])
    if plan is None or plan["status"] != "freigegeben" or not plan["aktive_etappe"]:
        return None
    etappe = planung._feature_lage(db, feature)[1]
    if etappe <= plan["aktive_etappe"] or _wartende_bis_aktiv(db, feature, plan):
        return None
    return {"planung": plan["id"], "etappe": etappe, "aktive_etappe": plan["aktive_etappe"]}


def _wartende_bis_aktiv(db, feature, plan):
    """S-612, Nachbesserung (Befund 1): offene Stories derselben Planung bis zur aktiven Etappe, die auf die Abnahme des Features warten, sortiert. Warten heißt
    hier: angenommene Feature-Abhängigkeit (`planung.feature_abhaengig_offen`), Vorgängerin (`story_vorgaenger`) oder ausdrückliche Kante (`ablauf_kanten`) auf
    das Feature, sein Epic oder sein Ziel (die werden erst mit ihm fertig). Eine solche Story hält ihre Etappe (`planung._haelt`), die Etappe endet also nie,
    wenn das Tor die Abnahme bis zur letzten Etappe des Features sperrt: Die Planung verklemmte (etwa eine Story des Features ist in eine spätere Etappe
    übergelaufen). Dann gilt wie vor S-612: Der E-PO nimmt ab, sobald das Feature fertig ist; der Schluss legt fehlende Zielmessschritte an. Liest nur."""
    oben, kennung = [feature["id"]], feature["parent"]
    for _ in range(3):  # Epic und Ziel über dem Feature
        zeile = db.execute("SELECT id, ebene, parent FROM eintraege WHERE id = ?", (kennung or "",)).fetchone()
        if zeile is None or zeile["ebene"] not in ("epic", "ziel"):
            break
        oben.append(zeile["id"])
        kennung = zeile["parent"]
    platz = ",".join("?" * len(oben))
    knoten = [f"{z['ebene']}:{z['id']}" for z in db.execute(f"SELECT id, ebene FROM eintraege WHERE id IN ({platz})", oben)]
    kandidaten = {z["id"] for z in db.execute(
        "SELECT s.id FROM abhaengigkeiten a JOIN eintraege s ON s.parent = a.von_feature AND s.ebene = 'story' "
        "WHERE a.auf_feature = ? AND a.status = 'angenommen'", (feature["id"],))}
    kandidaten |= {z["story"] for z in db.execute(f"SELECT story FROM story_vorgaenger WHERE vorgaengerin IN ({platz})", oben)}
    kandidaten |= {z["nach"].partition(":")[2] for z in db.execute(
        f"SELECT nach FROM ablauf_kanten WHERE nach LIKE 'story:%' AND von IN ({','.join('?' * len(knoten))})", knoten)} if knoten else set()
    wartend = []
    for kennung in sorted(kandidaten):
        story = db.execute("SELECT * FROM eintraege WHERE id = ? AND ebene = 'story'", (kennung,)).fetchone()
        if story is None or story["status"] in planung.ENDE:
            continue
        eigene = planung.planung_von(db, kennung)
        if eigene is not None and eigene["id"] == plan["id"] and planung.etappe_der_story(story) <= plan["aktive_etappe"]:
            wartend.append(kennung)
    return wartend


def _etappen_zeilen(db, lage):
    """S-612: die Zeilen aus E7-a zu den Etappen von der aktiven bis vor die des Features, nur für den Text der Weigerung. Ein Fehler beim Lesen hält die
    Weigerung nicht auf (dann leer)."""
    import dashboard  # spät: dashboard importiert dieses Modul
    try:
        return [dashboard.etappe_zeile(z) for z in dashboard.etappen_lage(db)
                if z["planung"] == lage["planung"] and lage["aktive_etappe"] <= z["etappe"] < lage["etappe"]]
    except Exception:  # nur Anzeige; die Weigerung selbst steht schon fest
        return []


def _etappenfolge_tor(db, feature):
    """S-612 (N-12 Teil 1): verweigert `feature_ausser_etappenfolge` nach `etappenfolge_offen`, in der Transaktion der Abnahme; nichts ändert sich."""
    lage = etappenfolge_offen(db, feature)
    if lage is None:
        return
    raise kern.Verweigert("feature_ausser_etappenfolge", id=feature["id"], **lage, etappen=_etappen_zeilen(db, lage),
                          ersatz=f"Erst endet die aktive Etappe {lage['aktive_etappe']}: ihre Features abnehmen (oder Gruender verwirft sie), dann rückt die Plattform "
                                 f"vor. Ist Etappe {lage['etappe']} aktiv, weckt der Takt dich zur Abnahme von {feature['id']}.")


# --- S-497 (Z-39 B-k1; G-27): Das Review des Architekten ist Tor der Feature-Abnahme ---

REVIEW_VON = "unternehmensarchitekt"
REVIEW_TEXT = "Review des Architekten"  # fester Anfang des Feature-Kriteriums (Z-39), nach „Muss: “, „Soll: “ oder „Kann: “


def review_stand(db, feature_id):
    """(status, beleg) des Reviews: fehlt, veraltet, nicht_erfuellt oder erfuellt. Beleg ist der jüngste abgeschlossene Außenschritt der Art review am Feature,
    den der Architekt selbst bedient und mit einem Urteil abgeschlossen hat, oder das jüngste Ergebnis des Architekten zur aktuellen Fassung eines Kriteriums
    „Review des Architekten“, das der Architekt misst. Der jüngste Beleg gilt. Er ist veraltet, wenn danach noch eine Story des Features abgenommen wurde;
    Zeiten stehen in Sekunden, darum gilt auch die gleiche Sekunde als veraltet (fail-closed).
    Ein Review durch einen anderen, eines an einer Story und ein Abschluss ohne Urteil zählen nicht."""
    belege = [(z["entschieden"], z["id"], z["ergebnis_status"]) for z in db.execute(
        "SELECT a.id, a.entschieden, f.ergebnis_status FROM aussenschritte a JOIN aussenschritt_angaben f ON f.aussenschritt = a.id "
        "WHERE a.bezug = ? AND a.art = 'review' AND a.kriterium = '' AND a.status = 'abgeschlossen' AND a.bedient_von = ? AND f.ergebnis_typ = 'urteil' ORDER BY a.rowid",
        (feature_id, REVIEW_VON))]
    for k in review_kriterien(db, feature_id):
        e = db.execute("SELECT id, status, ts, von, quelle FROM kriterium_ergebnisse WHERE eintrag = ? AND schluessel = ? AND version = ? ORDER BY rowid DESC LIMIT 1",
                       (feature_id, k["schluessel"], k["version"])).fetchone()
        if e is not None and e["von"] == REVIEW_VON and e["quelle"] in ("aussenschritt", "messung"):
            belege.append((e["ts"], e["id"], e["status"]))
    if not belege:
        return "fehlt", ""
    ts, beleg, status = max(enumerate(belege), key=lambda b: (kern.zeit_lesen(b[1][0]), b[0]))[1]  # bei gleicher Zeit der zuletzt angelegte
    if status != "erfuellt":
        return "nicht_erfuellt", beleg
    letzte = db.execute("SELECT MAX(geaendert) FROM eintraege WHERE parent = ? AND ebene = 'story' AND status = 'abgenommen'", (feature_id,)).fetchone()[0]
    return ("veraltet" if letzte and kern.zeit_lesen(letzte) >= kern.zeit_lesen(ts) else "erfuellt"), beleg


def review_kriterien(db, feature_id):
    """Die aktuellen Feature-Kriterien im festen Wortlaut, die der Architekt misst."""
    return [k for k in _kriterien_aktuell(db, feature_id)
            if k["misst"] == "Architekt" and re.sub(r"^(Muss|Soll|Kann):\s*", "", k["messbar"]).startswith(REVIEW_TEXT)]


def _review_tor(db, eintrag):
    """Keine Feature-Abnahme ohne Review des Architekten, auch nicht an einem Feature ohne Kriterien. Nicht für eine Planung aus dem Bestand
    (`planungen.feature_review` alt); jeder andere Wert und ein Feature ohne Planung gelten als pflicht. Weigert `review_fehlt`, `review_veraltet`,
    `review_nicht_erfuellt`. Liefert für die Kette, worauf die Abnahme ruht: {"review": AS-n oder Ergebnis} oder {"feature_review": "alt"}."""
    plan = planung.planung_von(db, eintrag["id"])
    if plan is not None and plan["feature_review"] == "alt":
        return {"feature_review": "alt"}
    status, beleg = review_stand(db, eintrag["id"])
    if status != "erfuellt":
        raise kern.Verweigert(f"review_{status}", id=eintrag["id"], **({"beleg": beleg} if beleg else {}),
                              ersatz="Lege am Feature mit `aussenschritt_anlegen` einen Schritt an: art review, wirkung keine, ergebnis_typ urteil. Der Architekt "
                                     "schließt ihn nach der letzten Story mit status erfuellt ab; danach nimmst du ab.")
    return {"review": beleg}


def _feature_ergebnisse_tor(db, feature_id):
    """Nachprüfung 0.15.0 (abnahme-c-3): Hat Gruender oder der Architekt ein Kriterium des Features oder einer seiner nicht verworfenen Stories in der aktuellen
    Fassung als nicht erfüllt gemessen (Quelle aussenschritt oder messung) und ist es ein Muss oder ohne Stufe, verweigert die Feature-Abnahme
    `kriterium_nicht_erfuellt`. Soll und Kann halten das Feature nicht: Wer misst, hat es gesehen, und Prozent je Ziel zeigt es. Ein späteres
    Ergebnis erfuellt derselben Fassung (`./firma kriterium ergebnis`) hebt die Sperre auf.
    0.16.6, OPL-51 (Abschnitt 5): Bei einem Kriterium mit Träger-Zeile zählt auch die Quelle abnahme; die Kette verträgt kein nicht erfülltes Muss.
    S-613: Die Liste rechnet `feature_muss_nicht_erfuellt`; dieselbe Regel liest `ziel_ausgang.feature_stand`."""
    offen = feature_muss_nicht_erfuellt(db, feature_id)
    if offen:
        raise kern.Verweigert("kriterium_nicht_erfuellt", kriterien=offen,
                              ersatz="eine Story nachplanen, die das Kriterium erfüllt, und neu messen lassen (`./firma kriterium ergebnis`); "
                                     "sonst entscheidet Gruender (verwerfen)")


def feature_muss_nicht_erfuellt(db, feature_id):
    """Die Kriterien `<Eintrag>:<Schlüssel>` des Features und seiner nicht verworfenen Stories, die die Feature-Abnahme mit `kriterium_nicht_erfuellt` halten
    (Regel in `_feature_ergebnisse_tor`). Liest nur."""
    quellen = [feature_id, *(z["id"] for z in db.execute("SELECT id FROM eintraege WHERE parent = ? AND ebene = 'story' AND status != 'verworfen' ORDER BY id",
                                                          (feature_id,)))]
    platz = ",".join("?" * len(quellen))
    tragend = {(z["eintrag"], z["schluessel"]) for z in db.execute(f"SELECT eintrag, schluessel FROM kriterium_traeger WHERE eintrag IN ({platz})", quellen)}
    offen = [f"{q}:{schluessel}" for q in quellen for schluessel, k in ergebnisse.ergebnisse_aktuell(db, q).items()
             if k["status"] == "nicht_erfuellt" and k["stufe"] not in ("soll", "kann")
             and (k["quelle"] in ("aussenschritt", "messung") or (k["quelle"] == "abnahme" and (q, schluessel) in tragend))]
    for q in quellen[1:]:  # S-445 (k1 d): Ein nicht abgelöstes nicht_erfuellt hält auch dann, wenn eine jüngere Zeile anders lautet
        story = _eintrag(db, q)
        for k in _kriterien_aktuell(db, q):
            if k["pruefart"] not in T_PO_PRUEFARTEN or k["stufe"] in STUFEN_MIT_ENTSCHEIDUNG or f"{q}:{k['schluessel']}" in offen:
                continue
            if (_sperrendes(db, story, k, _schritt_bindung(db, story, k)[1] is not None)[0] if _schritt_kriterium(k)
                    else _gezaehlt_nicht_erfuellt(db, q, k)) is not None:
                offen.append(f"{q}:{k['schluessel']}")
    return offen


def _feature_messungen_nachholen(m, wer, eintrag_id):
    """Korrektur 0.15.0 (Restlücke „misst außen“ ohne Außenschritt), vor der Transaktion der Abnahme und in einer eigenen: Hat das Feature selbst oder eine
    seiner abgenommenen Stories ein Kriterium unter `aussen` (`abnahme_lage`) ohne Außenschritt der Art messung, legt sie ihn am Feature an und committet.
    Danach verweigert `abnehmen` mit `aussenschritt_offen`; in der Transaktion der Abnahme rollte die Weigerung ihn zurück. Nur, wer das Feature jetzt
    abnehmen dürfte (`_feature_pruefen`, nicht Autor): Sonst weigert die Prüfung hier mit demselben Grund wie die Abnahme. Stories zählen mit, weil eine
    Story aus dem Bestand vor dieser Korrektur ohne Schritt abgenommen sein kann. Liefert die neuen AS-n."""
    with kern.transaktion() as db:
        eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (eintrag_id,)).fetchone()
        if eintrag is None or eintrag["ebene"] != "feature":
            return []
        _feature_pruefen(db, m, wer, eintrag)
        if wer["id"] in _autoren(db, eintrag_id):
            return []  # `_abnehmen` verweigert ersteller_nimmt_nicht_ab
        quellen = [eintrag, *db.execute("SELECT * FROM eintraege WHERE parent = ? AND ebene = 'story' AND status = 'abgenommen' ORDER BY id", (eintrag_id,)).fetchall()]
        neu = _messungen_nachholen(db, eintrag, [(q, abnahme_lage(db, q)["aussen"]) for q in quellen])
        if neu:
            kern.nachweis("backlog.messungen_nachgeholt", {"id": eintrag_id, "messungen": neu}, db=db)
        return neu


def _messungen_nachholen(db, eintrag, auftraege):
    """Korrektur 0.15.0 (Restlücke „misst außen“ ohne Außenschritt): `planung._messungen_anlegen` legt Messungen nur bei Beginn einer Etappe an. Für jedes
    Kriterium unter `aussen` (Paare (Eintrag, Schlüssel) in `auftraege`) ohne Außenschritt der Art messung mit `kriterium` = <Eintrag>:<Schlüssel>, gleich in
    welchem Status und an welchem Bezug, legt `aussen.anlegen_intern` einen am Feature an (an der Story das Feature darüber), wie die Planung: Bediener Gruender,
    `von` planung, Nachweis `aussen.anlegen_intern`. `faellig` = `PL-n/E<Etappe>` der Planung und Etappe des Eintrags (`planung.etappe_der_story`), damit
    `_messungen_anlegen` bei einer späteren Etappe keinen zweiten anlegt; ohne Planung leer. Liefert die neuen AS-n."""
    feature = eintrag if eintrag["ebene"] == "feature" else db.execute("SELECT * FROM eintraege WHERE id = ?", (eintrag["parent"] or "",)).fetchone()
    if feature is None or feature["ebene"] != "feature":
        return []
    neu = []
    for quelle, schluessel in auftraege:
        if not schluessel:
            continue
        fassungen = {k["schluessel"]: k for k in _kriterien_aktuell(db, quelle["id"])}
        plan = planung.planung_von(db, quelle["id"])
        etappe = planung.etappe_der_story(quelle) if quelle["ebene"] == "story" else planung._etappe(quelle)
        faellig = f"{plan['id']}/E{etappe or plan['aktive_etappe'] or 1}" if plan is not None else ""
        for name in schluessel:
            kriterium = f"{quelle['id']}:{name}"
            if db.execute("SELECT 1 FROM aussenschritte WHERE art = 'messung' AND kriterium = ?", (kriterium,)).fetchone():
                continue
            k = fassungen[name]
            zweck = (f"Messung, nachgeholt bei der Abnahme von {eintrag['id']}: Kriterium {name} (Version {k['version']}) von {quelle['id']}: {k['messbar']}. "
                     f"Erst messen, wenn alles unter {feature['id']} abgenommen oder verworfen ist (`./firma aussen zeigen` sagt „Messbar“); vorher misst man "
                     "einen unfertigen Stand.")
            erwartet = (f"Der gemessene Wert mit Zeitpunkt und Quelle, als Datei oder Notiz (`./firma aussen abschliessen <AS-n> --notiz \"…\" --mensch gruender`). "
                        f"Bis dahin wartet die Abnahme von Feature {feature['id']}.")
            ergebnis = aussen.anlegen_intern(db, "messung", feature["id"], zweck, erwartet, von="planung", kriterium=kriterium, faellig=faellig)
            if ergebnis and ergebnis["neu"]:  # None: Feature am Ende, dann hält nichts mehr
                neu.append(ergebnis["id"])
    return neu


def wartet(db, eintrag):
    """0.13.0, Block 1: Worauf die Story wartet, sonst {}: offener Außenschritt (`aussenschritt`), Vorgängerinnen, die nicht am Ende sind (`vorgaengerinnen`), oder,
    S-505, Features, von denen ihr Feature abhängt und die es nicht sind (`abhaengigkeiten`).
    S-527 (R-8): Der Messschritt zu einem Muss des Architekten zählt nicht. Er sperrt nur die Abnahme; eine Rückgabe daneben zählt als Runde."""
    lage = {}
    schritt = aussen.wartend(db, mit_abnahme=False).get(eintrag["id"])
    if schritt:
        lage["aussenschritt"] = schritt
    offen = planung.vorgaenger_offen(db, eintrag["id"])
    if offen:
        lage["vorgaengerinnen"] = offen
    offen = planung.feature_abhaengig_offen(db, eintrag["id"])
    if offen:
        lage["abhaengigkeiten"] = offen
    return lage


def rueckgabe_buchen(db, eintrag, ereignis="rueckgabe", art="", kriterium="", grund="", von="", *, ursache):
    """0.13.0, Block 1: neue Runde nach `zurueckgeben` (Ereignis rueckgabe) oder einem Fachreview-Einwand (einwand), in der offenen Transaktion. Wartet die Story
    (`wartet`), gilt das Ereignis `<ereignis>_warten`; seit S-468 (H-37) zählt es wie jede Rückgabe als Runde, es steht nur in der Kette. Was EREIGNISSE als
    Runde zählt, beginnt einen neuen Deckel.
    0.15.0 (Schema 14): dazu eine Zeile in `rueckgaben` mit Art aus `ergebnisse.RUECKGABE_ARTEN` (leer: sonstiges). Liefert (Ereignis, Lage aus `wartet`)."""
    lage = wartet(db, eintrag)
    if lage and f"{ereignis}_warten" in EREIGNISSE:  # S-1276: die zählfreie Rückgabe `rueckgabe_auto` hat keine Wartevariante
        ereignis = f"{ereignis}_warten"
    regel = EREIGNISSE[ereignis]
    ts = kern.jetzt_iso()
    zusatz, werte = "", []
    if regel["spalte"]:
        zusatz += f", {regel['spalte']} = {regel['spalte']} + 1"
    if regel["runde"] and not regel["deckel"]:
        zusatz += ", deckel_seit = ?"
        werte.append(ts)
    db.execute("UPDATE eintraege SET status = 'zurueck', claim_agent = NULL, claim_instanz = NULL, claim_ablauf = NULL, bericht_fertig = 0, runde = runde + 1, "
               f"rote_folge = CASE WHEN ? THEN rote_folge ELSE 0 END, geaendert = ?{zusatz} WHERE id = ?",
               (int(ereignis == "rueckgabe_auto"), ts, *werte, eintrag["id"]))  # S-1276: zählfrei setzt die Folge roter Läufe nicht zurück
    # RS-13 (F-212): Spur und Code des Übergangs für zurueckgeben, _infra_nachtrag und fachreview_abgeben, vor jeder weiteren Zeile; `art` bleibt in rueckgaben
    spur.uebergang(db, eintrag["id"], eintrag["status"], "zurueck", "zurueckgeben")
    kennung = ergebnisse.rueckgabe_schreiben(db, eintrag["id"], eintrag["runde"] + 1, art, von, kriterium=kriterium, grund=grund, ursache=ursache)
    if regel["runde"]:  # S-1658: nur, was die Rundengrenze zählt; sonst zöge der Automat es doppelt ab
        konsequenzautomat.einordnen(db, eintrag, kennung, lage, art, von=von, kriterium=kriterium, ursache=ursache)
    return ereignis, lage


@kern.werkzeug("Story zurückgeben, mit Grund: Claim-Inhaber, AM, PO des Teams oder Prüfzelle. Neue Runde, Claim frei, Einwände der alten Runde erledigt, die Folge roter Prüfläufe beginnt neu. "
               "Wartet die Story auf einen Außenschritt, eine Vorgängerin oder eine Feature-Abhängigkeit, zählt die Rückgabe trotzdem als Runde (S-468, H-37), und wer zurückgibt, darf sie wieder bekommen. "
               "Einzige Ausnahme: art infra mit einem Hindernis, das die Plattform belegt (offener werkzeug-Schritt an der Story); dann blockiert die Story ohne Runde. "
               "S-606: art infra gibt ein T-UT nur als bauender (tut_rolle); ein mitwirkender Halter des Claims bekommt nur_bauend, ohne art infra gibt er zurück wie bisher. "
               "Kann nur ein permission_denials-Eintrag deines laufenden Laufs das Hindernis belegen, merkt die Plattform die Rückgabe vor (infra_vorgemerkt) und "
               "entscheidet nach der Buchung des Laufs: blockiert oder infra_unbelegt. "
               "S-1276: art hauptzweig zählt vor dem fertigen Bericht nicht als Runde, wenn der Hauptzweig im Story-Zweig nachweislich fehlt (gezaehlt false, "
               "im Deckel der laufenden Runde); sonst zählt sie. "
               "0.15.0: art aus kriterium_nicht_erfuellt, stand_geaendert, hauptzweig, einwand, prueflauf, zaehlung, infra, sonstiges (leer: sonstiges; "
               "mit Konsequenzautomat ist prueflauf nicht wählbar, zaehlung nur der T-PO bei der Abnahme, stand_geaendert nur nach dem fertigen Bericht), "
               "kriterium optional der Schlüssel des Kriteriums, an dem es scheitert. "
               "E7-b1: `ursache` ist Pflicht, genau einer von infrastruktur, kriterium, bau, umfang (pflichtfeld_leer:ursache, ursache_unbekannt).")
@detail.ohne_zitat
def zurueckgeben(eintrag_id: str, grund: str, art: str = "", kriterium: str = "", ursache: str = ""):
    """`ursache` hat nur deshalb einen Standardwert, damit ein Aufruf ohne sie `pflichtfeld_leer:ursache` bekommt statt `parameter_fehlt` aus dem Schema."""
    m = kern.modell()
    wer = kern.ich(m)
    kern.pflicht(grund=grund, ursache=ursache)
    if ursache not in ergebnisse.URSACHEN:  # geprüft wird nur die Wertemenge; `ohne` gehört dem Bestand
        raise kern.Verweigert("ursache_unbekannt", erlaubt=list(ergebnisse.URSACHEN))
    if not isinstance(art, str) or (art and art not in ergebnisse.RUECKGABE_ARTEN):
        raise kern.Verweigert("rueckgabe_art_unbekannt", erlaubt=list(ergebnisse.RUECKGABE_ARTEN))
    if not isinstance(kriterium, str):
        raise kern.Verweigert("feld_ungueltig", feld="kriterium")
    main_fehlt = _hauptzweig_fehlt(eintrag_id) if art == "hauptzweig" else []  # S-1276: git außerhalb der Transaktion
    main_staende = integration.hauptzweig_staende(eintrag_id) if art == "hauptzweig" else {}  # S-1277: ebenso
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if eintrag["ebene"] != "story":
            raise kern.Verweigert("nur_stories")
        darf = (
            wer["id"] == eintrag["claim_agent"]
            or kern.ist_team_am(wer["id"], eintrag["team"], m)
            or kern.ist_team_po(wer["id"], eintrag["team"], m)
            or kern.ist_pruefzelle(wer)
        )
        if not darf:
            raise kern.Verweigert("rueckgabe_nicht_erlaubt")
        if eintrag["status"] not in RUECKGABE_STATUS:
            raise kern.Verweigert("status_falsch", status=eintrag["status"])
        if art == "infra" and wer["id"] == eintrag["claim_agent"] and kern.ist_ut(wer["id"], eintrag["team"], m) and not vergabe.baut(wer["id"], m):
            # S-606 (Z-40 k15, k13-Hindernis Teil C-E3; E1 des Gründers 03.12.): Am Hindernis wirkt nur der Bauende. Ein mitwirkender Halter gibt keine
            # infra-Rückgabe, vor jedem Schreiben: Status, Claim und Runde bleiben, es entsteht kein Hindernis.
            raise kern.Verweigert("nur_bauend", rolle=(m["agents"].get(wer["id"]) or {}).get("tut_rolle", ""), art=art,
                                  ersatz="Ein Hindernis (art infra) meldet nur der bauende T-UT. Gib ohne art infra zurück; die Rolle setzt das Modell (tut_rolle).")
        if kriterium and ergebnisse.aktuelle_version(db, eintrag_id, kriterium) is None:
            raise kern.Verweigert("kriterium_unbekannt", eintrag=eintrag_id, schluessel=kriterium)
        if art == "hauptzweig" and eintrag["bericht_fertig"] and eintrag["status"] in mergequeue.STUFEN:  # S-471: hauptzweig_weiter kostet keine Runde
            raise kern.Verweigert("hauptzweig_arbeitet_plattform_ein", ersatz="Den Hauptzweig arbeitet die Plattform ein und misst neu; bei einem Konflikt gibt sie selbst zurück.")
        rollen = [r for r, gilt in (("t_ut", wer["id"] == eintrag["claim_agent"]), ("t_am", kern.ist_team_am(wer["id"], eintrag["team"], m)),
                                    ("t_po", kern.ist_team_po(wer["id"], eintrag["team"], m)), ("pruefzelle", kern.ist_pruefzelle(wer))) if gilt]
        konsequenzautomat.code_pruefen(eintrag, art, rollen)  # S-583: ausgeschaltet ohne Wirkung
        lauf = kern.kontext().get("lauf") or ""
        hindernis = hindernis_belegt(db, eintrag, lauf) if art == "infra" else None  # S-467 (k1): nur die Art infra
        if hindernis:
            blockiert = blockieren(db, eintrag, hindernis, wer["id"])
            kern.nachweis("backlog.zurueckgeben", {"id": eintrag_id, "grund": grund, "art": art, "ursache": ursache, "status": "blockiert",
                                                   "hindernis": {"art": hindernis["art"], "kennung": hindernis["kennung"]},
                                                   **({"kriterium": kriterium} if kriterium else {})}, db=db)
            return {"id": eintrag_id, "status": "blockiert", "runde": eintrag["runde"], "gezaehlt": False, "hindernis": blockiert}
        if art == "infra" and wer["id"] == eintrag["claim_agent"] and infra_vormerkbar(db, eintrag, lauf, wer["id"]):
            # S-467 (Nachbesserung, Befund 1): permission_denials des laufenden Laufs kennt die Plattform erst nach seiner Buchung; entschieden wird dann.
            return _infra_vormerken(db, eintrag, lauf, wer["id"], grund, kriterium, ursache)
        # S-1276 (BF-546, ADR 129): Vor dem Bericht zählt die Rückgabe wegen des Hauptzweigs nicht, aber nur, wenn er im Story-Zweig nachweislich fehlt.
        frei = bool(main_fehlt) and not eintrag["bericht_fertig"] and eintrag["status"] in mergequeue.VOR_BERICHT
        ereignis, lage = rueckgabe_buchen(db, eintrag, "rueckgabe_auto" if frei else "rueckgabe", art=art, kriterium=kriterium, grund=grund,
                                          von=wer["id"], ursache=ursache)
        integration.rueckgabe_stand_merken(db, eintrag_id, main_staende)
        gezaehlt = EREIGNISSE[ereignis]["runde"]
        # Der Takt gibt ihm diese Story nicht noch einmal. Block 1: nicht in der Wartezeit, sonst stünde sie nach dem Warten in Halt C; S-468 (H-37): die
        # Rückgabe in der Wartezeit zählt jetzt als Runde, die Rotation bleibt wie bisher.
        if wer["id"] == eintrag["claim_agent"] and gezaehlt and not lage:
            db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, '', 1, 0)", (f"rueckgabe:{eintrag_id}:{wer['id']}",))
        unbelegt = {"infra": INFRA_UNBELEGT} if art == "infra" else {}  # S-467: ohne Beleg eine gewöhnliche Rückgabe
        # BP2-S2.3: Trägt der Rückgebende für diese Story die Marke `verweigert` (zweite gleiche Weigerung, kern.verweigerung_marke), steht sie in der Rückgabe.
        marke = db.execute("SELECT anzahl FROM takt_versuche WHERE schluessel = ? AND gemeldet = 1", (kern.verweigerung_marke(eintrag_id, wer["id"]),)).fetchone()
        verweigert = {kern.VERWEIGERT_MARKE: marke["anzahl"]} if marke else {}
        kern.nachweis("backlog.zurueckgeben", {"id": eintrag_id, "grund": grund, "art": art or "sonstiges", "ursache": ursache,
                                               **({"kriterium": kriterium} if kriterium else {}), **unbelegt, **verweigert,
                                               **({"ereignis": ereignis, **lage} if lage or frei else {}),
                                               **({"hauptzweig_fehlt": main_fehlt} if frei else {})}, db=db)
    return {"id": eintrag_id, "status": "zurueck", "runde": eintrag["runde"] + 1, "gezaehlt": gezaehlt, **({"wartet": lage} if lage else {}), **unbelegt, **verweigert}


def _hauptzweig_fehlt(story):
    """S-1276 (BF-546): Produkte der Story, deren Hauptzweig nachweislich fehlt. Verweigert git (unsichere Konfiguration), ist nichts belegt: Die Rückgabe
    geht trotzdem durch und zählt. Gemeldet wird hier nichts, das tut der Takt (`gitkonfig:`): `zurueckgeben` bekommt so keinen neuen Nachrichtenweg."""
    try:
        return integration.fehlt_nachweislich(prueflauf.koepfe(story))
    except kern.Verweigert:
        return []


# --- S-467 (Z-38 A-k13; Träger SV-21, G-34, Z36-k13): Ein Hindernis einer Story wird als Daten erfasst. ---
# Eine Rückgabe der Art infra nimmt die Plattform nur mit einem Hindernis an, das sie selbst belegt (`hindernis_belegt`). Als Hindernis gilt abschließend:
# (a) ein offener Außenschritt der Art werkzeug (`aussen.OFFEN`) mit der Story als Bezug oder mit seiner Kennung AS-n in `voraussetzungen`;
# (b) eine Fähigkeit in `laeufe.verweigerte_faehigkeiten` des zurückgebenden Laufs (die Spalte hält, was `ausfuehrbarkeit.verweigerte` der k10-Tabelle aus
#     `permission_denials` zuordnet), die die Story in `faehigkeiten` oder `voraussetzungen` nennt und die laut k10-Tabelle keinen Ersatzweg hat.
# Ein offenes Ticket (`tickets.hindernis`) zählt nicht. Mit Beleg bucht die Rückgabe keine Runde und keine Rotation: `blockieren` setzt blockiert und schreibt das
# Pflichtfeld Hindernis (Tabelle `hindernisse`). Ohne Beleg bleibt es eine gewöhnliche Rückgabe, Antwort und Kette tragen INFRA_UNBELEGT.
# Rechte-Teil (Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet; E1): `story_entsperren` darf nur der Architekt, mit einem gültigen Dauerauftrag, der
# die Handlung ENTSPERREN_HANDLUNG deckt (wie `ausfuehrbarkeit.kette`), und nur bei abgeschlossenem Hindernis oder mit dem Grund HINDERNIS_ENTFALLEN und Beleg.
# Davor steht der Schalter (Tabelle `entsperren_schalter`): Ohne Zeile oder mit einem anderen Stand als an ist er aus, ein unlesbarer Stand gilt als aus. Ihn
# setzt nur der Gründer im eigenen Terminal (`entsperren_einschalten_mensch`, `handlung_weg.nur_gruender_terminal`); kein Werkzeug, kein Befehl, keine
# Konfiguration, keine Vollmacht und kein Dauerauftrag. Den Ausgang über den Takt (bereit und Weckruf an den Bauenden) und die Eskalation baut S-468.
# Nachbesserung (Befund 1): `laeufe` hat die Zeile eines Laufs erst nach seiner Buchung, (b) sieht den zurückgebenden Lauf also nie, solange er läuft. Gibt der
# Claim-Inhaber in einem laufenden Lauf der Firma (`infra_vormerkbar`) infra zurück, und könnte nur (b) das Hindernis belegen, merkt die Plattform die Rückgabe
# vor (Tabelle `infra_vormerkungen`, Antwort INFRA_VORGEMERKT; Status, Claim und Runde bleiben). Nach der Buchung entscheidet `infra_nachtragen` (Launcher)
# mit derselben Prüfung: blockiert, sonst infra_unbelegt als gewöhnliche Rückgabe; hat sich die Story inzwischen geändert, verfällt die Vormerkung.
# Checked by: tests/test_infra_rueckgabe.py.
INFRA_UNBELEGT = "infra_unbelegt"
INFRA_VORGEMERKT = "infra_vorgemerkt"
VORMERKUNG_VERFALLEN = "verfallen"
HINDERNIS_ENTFALLEN = "hindernis_entfallen"
HINDERNIS_ARTEN = ("werkzeug", "permission_denials")
ENTSPERREN_HANDLUNG = "story.entsperren"
ENTSPERREN_DARF = "unternehmensarchitekt"
ENTSPERREN_AN, ENTSPERREN_AUS = "an", "aus"
ENTSPERREN_ERSATZ = ("Das Entsperren ist ausgeschaltet. Einschalten kann nur der Gründer im eigenen Terminal (`./firma story-entsperren einschalten --grund \"…\" "
                     "--mensch gruender`); bis dahin bleibt die Story blockiert, verwerfen kann sie ein Mensch.")


def hindernis_belegt(db, eintrag, lauf=""):
    """S-467 (k1): das von der Plattform belegte Hindernis der Story, sonst None. Liefert {art, kennung, lauf, faehigkeit}. Nur die beiden Fälle (a) und (b) oben,
    nie ein freier Textvergleich. Ein Fehler beim Lesen der k10-Tabelle oder der Spalte belegt nichts (fail-closed: infra_unbelegt). Liest nur."""
    story = eintrag["id"]
    genannt = [w for w in ausfuehrbarkeit._werte(_feld(eintrag, "voraussetzungen")) if aussen.KENNUNG.fullmatch(w)]
    offen = ", ".join("?" * len(aussen.OFFEN))
    auch = f" OR id IN ({', '.join('?' * len(genannt))})" if genannt else ""
    schritt = db.execute(f"SELECT id FROM aussenschritte WHERE art = 'werkzeug' AND status IN ({offen}) AND (bezug = ?{auch}) ORDER BY rowid LIMIT 1",
                         (*aussen.OFFEN, story, *genannt)).fetchone()
    if schritt is not None:
        return {"art": "werkzeug", "kennung": schritt["id"], "lauf": "", "faehigkeit": ""}
    if not lauf:
        return None
    zeile = db.execute("SELECT verweigerte_faehigkeiten FROM laeufe WHERE run = ? AND story = ?", (lauf, story)).fetchone()
    if zeile is None:
        return None
    try:
        gefunden = json.loads(zeile["verweigerte_faehigkeiten"] or "[]")
        ersatzweg = ausfuehrbarkeit.faehigkeiten()
    except (ValueError, TypeError, IndexError, kern.Verweigert):
        return None
    if not isinstance(gefunden, list):
        return None
    nennt = set(ausfuehrbarkeit._werte(_feld(eintrag, "faehigkeiten"))) | set(ausfuehrbarkeit._werte(_feld(eintrag, "voraussetzungen")))
    for faehigkeit in sorted({f for f in gefunden if isinstance(f, str)}):
        if faehigkeit in nennt and ersatzweg.get(faehigkeit) is False:
            return {"art": "permission_denials", "kennung": f"{lauf}:{faehigkeit}", "lauf": lauf, "faehigkeit": faehigkeit}
    return None


def blockieren(db, eintrag, hindernis, von):
    """S-467 (k1): die Story auf blockiert, in der offenen Transaktion, mit dem Pflichtfeld Hindernis. Keine Runde, kein neuer Deckel, der Claim ist frei,
    und weil nur `bereit` und `zurueck` ziehbar sind, zieht sie kein anderer T-UT (keine Rotation). Ohne Art aus HINDERNIS_ARTEN oder ohne Kennung verweigert
    `pflichtfeld_leer:hindernis`. Liefert das Hindernis mit seiner Kennung HN-n. S-505 stellt seinen Halt später auf diesen Namen um."""
    if eintrag["ebene"] != "story":
        raise kern.Verweigert("nur_stories")
    if eintrag["status"] not in RUECKGABE_STATUS:
        raise kern.Verweigert("status_falsch", status=eintrag["status"])
    angabe = hindernis if isinstance(hindernis, dict) else {}
    art, kennung = angabe.get("art"), str(angabe.get("kennung") or "").strip()
    if art not in HINDERNIS_ARTEN or not kennung:
        raise kern.Verweigert("pflichtfeld_leer:hindernis", erlaubt=list(HINDERNIS_ARTEN))
    ts = kern.jetzt_iso()
    db.execute("UPDATE eintraege SET status = 'blockiert', claim_agent = NULL, claim_instanz = NULL, claim_ablauf = NULL, bericht_fertig = 0, geaendert = ? "
               "WHERE id = ?", (ts, eintrag["id"]))
    zeile = kern.neue_id(db, "HN")
    db.execute("INSERT INTO hindernisse (id, story, art, kennung, lauf, faehigkeit, von, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
               (zeile, eintrag["id"], art, kennung, str(angabe.get("lauf") or ""), str(angabe.get("faehigkeit") or ""), von, ts))
    spur.uebergang(db, eintrag["id"], eintrag["status"], "blockiert", "blockieren")  # RS-12 (S-736): mit der Freigabe des Claims
    return {"id": zeile, "art": art, "kennung": kennung, "ts": ts}


def infra_vormerkbar(db, eintrag, lauf, agent):
    """S-467 (Nachbesserung, Befund 1): Ist `lauf` ein Lauf der Firma (`buchung.firmenlauf`) von `agent` an dieser Story, den der Launcher noch nicht gebucht
    hat (keine Zeile in `laeufe`, `prozess.json` nennt Story und Agent), und nennt die Story eine Fähigkeit ohne Ersatzweg nach der k10-Tabelle? Nur dann
    könnte (b) nach der Buchung ein Hindernis belegen. Unlesbares belegt nichts (False). Liest nur."""
    import buchung
    if not buchung.firmenlauf(lauf) or db.execute("SELECT 1 FROM laeufe WHERE run = ?", (lauf,)).fetchone() is not None:
        return False
    try:
        prozess = json.loads((kern.laufzeit() / "laeufe" / lauf / "prozess.json").read_text(encoding="utf-8"))
        ersatzweg = ausfuehrbarkeit.faehigkeiten()
    except (OSError, ValueError, kern.Verweigert):
        return False
    if not isinstance(prozess, dict) or prozess.get("story") != eintrag["id"] or prozess.get("agent") != agent:
        return False
    nennt = set(ausfuehrbarkeit._werte(_feld(eintrag, "faehigkeiten"))) | set(ausfuehrbarkeit._werte(_feld(eintrag, "voraussetzungen")))
    return any(ersatzweg.get(f) is False for f in nennt)


def _infra_vormerken(db, eintrag, lauf, von, grund, kriterium, ursache):
    """In der offenen Transaktion von `zurueckgeben`: die Vormerkung schreiben. Status, Claim und Runde bleiben, es gibt weder Runde noch Rotation. Eine zweite
    Vormerkung desselben Laufs an derselben Story verweigert `rueckgabe_vorgemerkt`."""
    if db.execute("SELECT 1 FROM infra_vormerkungen WHERE lauf = ? AND story = ?", (lauf, eintrag["id"])).fetchone():
        raise kern.Verweigert("rueckgabe_vorgemerkt", lauf=lauf, ersatz="Die infra-Rückgabe dieses Laufs entscheidet die Plattform nach seiner Buchung.")
    kennung = kern.neue_id(db, "IVM")
    db.execute("INSERT INTO infra_vormerkungen (id, lauf, story, von, zustand, grund, kriterium, ursache, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (kennung, lauf, eintrag["id"], von, zustand(eintrag), grund, kriterium, ursache, kern.jetzt_iso()))
    kern.nachweis("backlog.zurueckgeben", {"id": eintrag["id"], "grund": grund, "art": "infra", "ursache": ursache, "status": INFRA_VORGEMERKT,
                                           "vormerkung": kennung, "lauf": lauf, **({"kriterium": kriterium} if kriterium else {})}, db=db)
    return {"id": eintrag["id"], "status": eintrag["status"], "runde": eintrag["runde"], "gezaehlt": False, "infra": INFRA_VORGEMERKT, "vormerkung": kennung}


@kern.antwortet
def infra_nachtragen(lauf):
    """S-467 (Nachbesserung, Befund 1): nach der Buchung des Laufs (`launcher._infra_nachtrag`, nach `ausfuehrbarkeit.befund_melden`) jede offene Vormerkung
    dieses Laufs entscheiden. Ohne gebuchten Lauf geschieht nichts. Kein Werkzeug, kein Befehl."""
    with kern.transaktion() as db:
        if db.execute("SELECT 1 FROM laeufe WHERE run = ?", (lauf or "",)).fetchone() is None:
            return {"lauf": lauf, "nachtraege": []}
        offen = db.execute("SELECT * FROM infra_vormerkungen WHERE lauf = ? AND erledigt = '' ORDER BY rowid", (lauf,)).fetchall()
        return {"lauf": lauf, "nachtraege": [_infra_nachtrag(db, v) for v in offen]}


def _infra_nachtrag(db, v):
    """Eine Vormerkung entscheiden, wie `zurueckgeben` es im Lauf getan hätte: mit Beleg (`hindernis_belegt`, jetzt mit der gebuchten Zeile des Laufs) blockiert
    ohne Runde; sonst die gewöhnliche Rückgabe mit INFRA_UNBELEGT, Runde und Rotation. Hat sich die Story seit der Vormerkung geändert (Zustand, Claim), verfällt
    sie ohne Wirkung."""
    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (v["story"],)).fetchone()
    daten = {"id": v["story"], "vormerkung": v["id"], "lauf": v["lauf"]}
    if eintrag is None or eintrag["status"] not in RUECKGABE_STATUS or zustand(eintrag) != v["zustand"] or eintrag["claim_agent"] != v["von"]:
        ausgang, antwort = VORMERKUNG_VERFALLEN, {}
    else:
        hindernis = hindernis_belegt(db, eintrag, v["lauf"])
        if hindernis:
            blockiert = blockieren(db, eintrag, hindernis, v["von"])
            ausgang = "blockiert"
            antwort = {"status": "blockiert", "runde": eintrag["runde"], "gezaehlt": False, "hindernis": {"art": blockiert["art"], "kennung": blockiert["kennung"]}}
        else:
            ereignis, lage = rueckgabe_buchen(db, eintrag, art="infra", kriterium=v["kriterium"], grund=v["grund"], von=v["von"], ursache=v["ursache"])
            gezaehlt = EREIGNISSE[ereignis]["runde"]
            if gezaehlt and not lage:  # wie in `zurueckgeben`: Der Takt gibt dem Zurückgebenden diese Story nicht noch einmal
                db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, '', 1, 0)", (f"rueckgabe:{v['story']}:{v['von']}",))
            ausgang = INFRA_UNBELEGT
            antwort = {"status": "zurueck", "runde": eintrag["runde"] + 1, "gezaehlt": gezaehlt, "infra": INFRA_UNBELEGT, **({"ereignis": ereignis, **lage} if lage else {})}
    db.execute("UPDATE infra_vormerkungen SET ausgang = ?, erledigt = ? WHERE id = ?", (ausgang, kern.jetzt_iso(), v["id"]))
    kern.nachweis("backlog.infra_nachtrag", {**daten, "ausgang": ausgang, **antwort}, db=db)
    return {**daten, "ausgang": ausgang, **antwort}


def hindernis_offen(db, story):
    """S-467: das offene Hindernis einer Story (Zeile aus `hindernisse`, nicht entsperrt), sonst None. Liest nur."""
    return db.execute("SELECT * FROM hindernisse WHERE story = ? AND entsperrt = '' ORDER BY rowid DESC LIMIT 1", (story,)).fetchone()


def entsperren_an(db):
    """S-467: Ist das Verb story entsperren eingeschaltet? Nur, wenn die jüngste Entscheidung des Gründers an lautet. Ohne Zeile, ohne Tabelle oder mit einem
    anderen Stand aus (fail-closed)."""
    try:
        zeile = db.execute("SELECT stand FROM entsperren_schalter ORDER BY rowid DESC LIMIT 1").fetchone()
    except sqlite3.Error:
        return False
    return zeile is not None and zeile["stand"] == ENTSPERREN_AN


def _hindernis_abgeschlossen(db, hindernis):
    """Abgeschlossen ist (a) mit dem Status abgeschlossen des Außenschritts, (b) wenn die k10-Tabelle jetzt einen Ersatzweg nennt oder ein späterer gebuchter
    Lauf derselben Story die Fähigkeit versucht und gewährt bekommen hat: nicht in seinen `verweigerte_faehigkeiten`, und unter seinen gewährten Aufrufen
    (`detail.gewaehrte_aufrufe`) einer, den die Zuordnung der k10-Tabelle (`ausfuehrbarkeit.verweigerte`) dieser Fähigkeit zuordnet (Auslegung aus k13 und
    k10). Nachbesserung (Befund 2): Ein späterer Lauf, der die Fähigkeit nie versucht hat, schließt nichts ab; fehlt der Detailsatz, ist es nicht belegt."""
    import detail
    if hindernis["art"] == "werkzeug":
        zeile = db.execute("SELECT status FROM aussenschritte WHERE id = ?", (hindernis["kennung"],)).fetchone()
        return zeile is not None and zeile["status"] == "abgeschlossen"
    try:
        if ausfuehrbarkeit.faehigkeiten().get(hindernis["faehigkeit"]) is True:
            return True
    except kern.Verweigert:
        return False
    for zeile in db.execute("SELECT run, verweigerte_faehigkeiten FROM laeufe WHERE story = ? AND run != ? AND start > ? ORDER BY start",
                            (hindernis["story"], hindernis["lauf"], hindernis["ts"])):
        try:
            gefunden = json.loads(zeile["verweigerte_faehigkeiten"] or "[]")
        except (ValueError, TypeError):
            continue
        if (isinstance(gefunden, list) and hindernis["faehigkeit"] not in gefunden
                and hindernis["faehigkeit"] in ausfuehrbarkeit.verweigerte(detail.gewaehrte_aufrufe(zeile["run"]))):
            return True
    return False


def _entfallen_beleg(db, hindernis, beleg):
    """G-34 („Abgleich ohne Lücke oder Hindernis verworfen“): Der Beleg für HINDERNIS_ENTFALLEN ist ein abgelehnter Außenschritt, der zu genau diesem Hindernis
    gehört. Nachbesserung (Befund 2): Ein beliebiger abgelehnter Schritt an der Story genügt nicht mehr.
    (a) werkzeug: nur der Außenschritt des Hindernisses selbst, abgelehnt; damit ist das Hindernis verworfen und nicht mehr offen.
    (b) permission_denials: ein abgelehnter Vorbereitungsschritt (Art aus `ausfuehrbarkeit.SCHRITT_ARTEN`) an der Story, dessen `erwartet` die Fähigkeit des
        Hindernisses nennt (`<Story>:<Fähigkeit>`, Form aus `ausfuehrbarkeit.vorbereitung_pruefen`), abgelehnt (`entschieden`) nicht vor dem Hindernis.
        Auslegung aus G-34 und k10.
    Sonst False."""
    if not aussen.KENNUNG.fullmatch(beleg or ""):
        return False
    zeile = db.execute("SELECT id, art, bezug, status, erwartet, entschieden FROM aussenschritte WHERE id = ?", (beleg,)).fetchone()
    if zeile is None or zeile["status"] != "abgelehnt":
        return False
    if hindernis["art"] == "werkzeug":
        return zeile["id"] == hindernis["kennung"]
    treffer = re.match(re.escape(hindernis["story"]) + r":(\S+)", zeile["erwartet"] or "")
    if (zeile["bezug"] != hindernis["story"] or zeile["art"] not in ausfuehrbarkeit.SCHRITT_ARTEN or not hindernis["faehigkeit"]
            or treffer is None or treffer.group(1) != hindernis["faehigkeit"] or not zeile["entschieden"]):
        return False
    try:
        return kern.zeit_lesen(zeile["entschieden"]) >= kern.zeit_lesen(hindernis["ts"])
    except (kern.Verweigert, ValueError, TypeError):
        return False


@kern.antwortet
def story_entsperren(eintrag_id, grund, beleg=""):
    """S-467 (k1, G-34): eine blockierte Story wieder bereit setzen. Reihenfolge der Weigerungen: `schalter_aus` (für jeden Aufrufer, auch den Architekten mit
    Dauerauftrag oder Vollmacht), `nur_architekt` (auch der Bauende), `pflichtfeld_leer:grund`, `nur_stories`, `status_falsch`, `hindernis_fehlt`,
    `dauerauftrag_fehlt` (kein gültiger Dauerauftrag, der story.entsperren deckt), `hindernis_nicht_abgeschlossen` (weder abgeschlossen noch der Grund
    hindernis_entfallen) und `beleg_fehlt` (hindernis_entfallen ohne abgelehnten Außenschritt). Der Grund steht nur in der Tabelle, die Kette trägt sha256."""
    import dauerauftrag  # spät: dauerauftrag importiert vollmacht, beide brauchen backlog nicht
    m = kern.modell()
    wer = kern.ich(m)
    with kern.lesen() as db:
        an = entsperren_an(db)
    if not an:
        raise kern.Verweigert("schalter_aus", schalter="story_entsperren", ersatz=ENTSPERREN_ERSATZ)
    if wer["id"] != ENTSPERREN_DARF:
        raise kern.Verweigert("nur_architekt", verb=ENTSPERREN_HANDLUNG, mandat="nur der Architekt unter einem Dauerauftrag mit story.entsperren")
    if not isinstance(grund, str) or not grund.strip():
        raise kern.Verweigert("pflichtfeld_leer:grund")
    if not isinstance(beleg, str):
        raise kern.Verweigert("feld_ungueltig", feld="beleg")
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if eintrag["ebene"] != "story":
            raise kern.Verweigert("nur_stories")
        if eintrag["status"] != "blockiert":
            raise kern.Verweigert("status_falsch", status=eintrag["status"])
        hindernis = hindernis_offen(db, eintrag_id)
        if hindernis is None:
            raise kern.Verweigert("hindernis_fehlt", id=eintrag_id)
        auftrag = kern.architekt_auftrag() or {}
        if auftrag.get("art") == "dauerauftrag":
            grundlage = auftrag.get("id", "") if dauerauftrag.KENNUNG_FORM.fullmatch(str(auftrag.get("id", ""))) else ""
            grundlage = grundlage if grundlage and _deckt(db, grundlage) else ""
        else:
            grundlage = dauerauftrag.deckender(db, ENTSPERREN_HANDLUNG)
        if not grundlage:
            raise kern.Verweigert("dauerauftrag_fehlt", verb=ENTSPERREN_HANDLUNG,
                                  ersatz="Das Entsperren braucht einen gültigen Dauerauftrag des Gründers, der story.entsperren deckt.")
        if _hindernis_abgeschlossen(db, hindernis):
            ausgang = "abgeschlossen"
        elif grund != HINDERNIS_ENTFALLEN:
            raise kern.Verweigert("hindernis_nicht_abgeschlossen", hindernis=hindernis["kennung"],
                                  ersatz=f"Erst nach dem Abschluss des Hindernisses oder mit --grund {HINDERNIS_ENTFALLEN} und Beleg.")
        elif not _entfallen_beleg(db, hindernis, beleg):
            raise kern.Verweigert("beleg_fehlt", entsperrgrund=HINDERNIS_ENTFALLEN,
                                  ersatz="Beleg: der abgelehnte Außenschritt des Hindernisses (werkzeug) oder ein abgelehnter Vorbereitungsschritt "
                                         "<Story>:<Fähigkeit> zu ihm (permission_denials).")
        else:
            ausgang = HINDERNIS_ENTFALLEN
        ts = kern.jetzt_iso()
        db.execute("UPDATE eintraege SET status = 'bereit', geaendert = ? WHERE id = ? AND status = 'blockiert'", (ts, eintrag_id))
        db.execute("UPDATE hindernisse SET entsperrt = ?, entsperrt_von = ?, grundlage = ?, grund = ?, beleg = ? WHERE id = ?",
                   (ts, wer["id"], f"dauerauftrag:{grundlage}", sicherung.bereinigen(grund), beleg, hindernis["id"]))
        kern.nachweis("backlog.story_entsperren", {"id": eintrag_id, "hindernis": hindernis["kennung"], "ausgang": ausgang, "grundlage": f"dauerauftrag:{grundlage}",
                                                   "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest(), **({"beleg": beleg} if beleg else {})}, db=db)
        spur.uebergang(db, eintrag_id, "blockiert", "bereit", "story_entsperren")  # RS-12 (S-736)
    return {"id": eintrag_id, "status": "bereit", "hindernis": hindernis["kennung"], "ausgang": ausgang, "grundlage": f"dauerauftrag:{grundlage}"}


def _deckt(db, kennung):
    """Gilt der Dauerauftrag `kennung` jetzt und deckt er ENTSPERREN_HANDLUNG? Wie `dauerauftrag.deckender`, für genau diese Kennung."""
    import dauerauftrag
    zeile = db.execute("SELECT * FROM dauerauftraege WHERE id = ?", (kennung,)).fetchone()
    if zeile is None or zeile["widerrufen"]:
        return False
    jetzt = kern.jetzt()
    return (kern.zeit_lesen(zeile["beginn"]) <= jetzt and not (zeile["ende"] and kern.zeit_lesen(zeile["ende"]) <= jetzt)
            and ENTSPERREN_HANDLUNG in dauerauftrag.HANDLUNGEN and ENTSPERREN_HANDLUNG in dauerauftrag._umfang_lesen(zeile))


def _entsperren_schalten(mensch, grund, stand):
    """Der einzige Schreibweg in `entsperren_schalter`: nur der Gründer im eigenen Terminal, nie der Weg des Architekten, eine Stab-Sitzung oder ein Lauf."""
    art = "story_entsperren.einschalten" if stand == ENTSPERREN_AN else "story_entsperren.ausschalten"
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "SEN")
        db.execute("INSERT INTO entsperren_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?)",
                   (kennung, stand, sicherung.bereinigen(grund), mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    return {"id": kennung, "stand": stand}


@kern.antwortet
def entsperren_einschalten_mensch(mensch, grund):
    """S-467: das Verb story entsperren einschalten, nur der Gründer im eigenen Terminal. Ausgeliefert ist es aus."""
    return _entsperren_schalten(mensch, grund, ENTSPERREN_AN)


@kern.antwortet
def entsperren_ausschalten_mensch(mensch, grund):
    """S-467: derselbe Weg zurück. Danach verweigert `story_entsperren` wieder `schalter_aus`."""
    return _entsperren_schalten(mensch, grund, ENTSPERREN_AUS)


def _k9_schalten(mensch, schalter, grund, stand):
    """S-459 (Nachbesserung, Befund 3): der einzige Schreibweg in `k9_schalter`. Nur der Gründer im eigenen Terminal, nie der Weg des Architekten (auch nicht mit
    Dauerauftrag oder Vollmacht), eine Stab-Sitzung oder ein Lauf. Jeder Wechsel steht in der Kette (`<schalter>.einschalten` oder `.ausschalten`), der Grund nur
    in der Tabelle, die Kette trägt sha256."""
    art = f"{schalter}.einschalten" if stand == K9_AN else f"{schalter}.ausschalten"
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    if schalter not in K9_SCHALTER:
        raise kern.Verweigert("schalter_unbekannt", schalter=schalter, erlaubt=list(K9_SCHALTER))
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "SK9")
        db.execute("INSERT INTO k9_schalter (id, schalter, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?, ?)",
                   (kennung, schalter, stand, sicherung.bereinigen(grund), mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "schalter": schalter, "stand": stand, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()},
                      akteur=akteur, db=db)
    return {"id": kennung, "schalter": schalter, "stand": stand}


@kern.antwortet
def k9_einschalten_mensch(mensch, schalter, grund):
    """S-459: einen Schalter aus K9_SCHALTER einschalten, nur der Gründer im eigenen Terminal. Ausgeliefert sind beide aus."""
    return _k9_schalten(mensch, schalter, grund, K9_AN)


@kern.antwortet
def k9_ausschalten_mensch(mensch, schalter, grund):
    """S-459: derselbe Weg zurück. Danach verweigern `story_besetzen` und `fortsetzen_mensch --an` wieder."""
    return _k9_schalten(mensch, schalter, grund, K9_AUS)


@kern.antwortet
def k9_schalten_mensch(mensch, schalter, stand, grund):
    """S-817 (F-226 k1): der Weg von `./firma k9 schalten <Schalter> an|aus`. Gleiche Prüfungen und gleicher Nachweis wie `k9_einschalten_mensch` und
    `k9_ausschalten_mensch` (nur der Gründer im eigenen Terminal); ein anderer Stand als an oder aus verweigert `stand_noetig`. Das Eingangsfilter-Wächter
    (test_p1_probefirma) lässt nur `backlog` die Schreibverben aufrufen, darum steht die Verzweigung hier und nicht in der CLI."""
    if stand not in (K9_AN, K9_AUS):
        raise kern.Verweigert("stand_noetig")
    return _k9_schalten(mensch, schalter, grund, stand)


def k9_liste():
    """S-817: alle K9_SCHALTER mit Stand (`an` oder `aus`), in der Reihenfolge von K9_SCHALTER. Liest nur, fail-closed wie `schalter_an`."""
    with kern.lesen() as db:
        return {s: (K9_AN if schalter_an(s, db) else K9_AUS) for s in K9_SCHALTER}


# --- S-468 (Z-38 A-k13 Ausgang; Träger H-37, SV-21, Q-Begriff-Hindernis): die Reaktion der Plattform auf ein Hindernis. ---
# Hindernis ist ein von der Plattform belegter Grund für blockiert: die Zeile in `hindernisse`, die `blockieren` schreibt (S-467). Der Takt
# (`takt._hindernisse_fuehren`) prüft je Durchgang jede blockierte Story mit offenem Hindernis:
# - Ausgang (`hindernis_ausgang`): Ist der Außenschritt der Art werkzeug abgeschlossen (Status `abgeschlossen`), setzt die Plattform die Story auf bereit und
#   schließt das Hindernis (entsperrt_von takt). Den eingetragenen Bauenden (`bauend`, S-459) weckt derselbe Durchgang mit der Umsetzung (`takt._umsetzer`); ist
#   keiner eingetragen, nennt der Nachweis keinen, und die Vergabe bleibt wie sonst. Ein abgelehnter Schritt ist kein Abschluss; für ein Hindernis aus
#   permission_denials kennt die Plattform kein Abschluss-Ereignis, dort bleiben `story_entsperren` (S-467, Schalter aus) und die Eskalation.
# - Eskalation: Ist die Story so lange blockiert, wie die erste Stufe der Staffel aus S-458 als `mensch_min` nennt (heute 1440 Minuten), geht genau eine
#   Eskalation an diese Stufe (`eskalation.eskalieren`), nie an den Architekten (`eskalation.stufen`). Die Zeit zählt `fristuhr`, die Uhr ist `kern.jetzt`.
# Kein neues Verb, kein Werkzeug, keine Befugnis einer Rolle: Es handelt nur die Plattform an einem Fakt, den sie selbst belegt. Checked by: tests/test_infra_rueckgabe.py.
AUSGANG_VON = "takt"
AUSGANG_GRUNDLAGE = "hindernis_abgeschlossen"


def hindernisse_blockiert(db):
    """S-468: [(Story, offenes Hindernis)] jeder blockierten Story, deren Hindernis noch offen ist, nach Kennung. Eine blockierte Story ohne Hindernis zählt nicht:
    Ohne belegten Grund gibt es kein Hindernis (Q-Begriff-Hindernis). Liest nur."""
    paare = []
    for story in db.execute("SELECT * FROM eintraege WHERE ebene = 'story' AND status = 'blockiert' ORDER BY id").fetchall():
        hindernis = hindernis_offen(db, story["id"])
        if hindernis is not None:
            paare.append((story, hindernis))
    return paare


def hindernis_ausgang(db, story, hindernis, m):
    """S-468 (k1, Ausgang): in der offenen Transaktion des Takts. Ist das Hindernis der Art werkzeug und sein Außenschritt abgeschlossen, wird die Story bereit,
    das Hindernis ist entsperrt (entsperrt_von takt, Beleg der Schritt), und der Nachweis `takt.hindernis_abgeschlossen` nennt den eingetragenen Bauenden
    oder keinen. Runde, Deckel und Claim bleiben. Sonst None, ohne zu schreiben."""
    if story["status"] != "blockiert" or hindernis["art"] != "werkzeug" or hindernis["entsperrt"]:
        return None
    zeile = db.execute("SELECT status FROM aussenschritte WHERE id = ?", (hindernis["kennung"],)).fetchone()
    if zeile is None or zeile["status"] != "abgeschlossen":
        return None
    ts = kern.jetzt_iso()
    if db.execute("UPDATE eintraege SET status = 'bereit', geaendert = ? WHERE id = ? AND status = 'blockiert'", (ts, story["id"])).rowcount != 1:
        return None
    db.execute("UPDATE hindernisse SET entsperrt = ?, entsperrt_von = ?, grundlage = ?, grund = ?, beleg = ? WHERE id = ? AND entsperrt = ''",
               (ts, AUSGANG_VON, AUSGANG_GRUNDLAGE, AUSGANG_GRUNDLAGE, hindernis["kennung"], hindernis["id"]))
    bauend = bauend_aktiv(story, m, db)
    daten = {"id": story["id"], "hindernis": hindernis["id"], "art": hindernis["art"], "kennung": hindernis["kennung"], "status": "bereit", "bauend": bauend,
             "runde": story["runde"]}
    kern.nachweis("takt.hindernis_abgeschlossen", daten, akteur=AUSGANG_VON, db=db)
    spur.uebergang(db, story["id"], "blockiert", "bereit", "story_entsperren")  # RS-12 (S-736): die einzige Zeile blockiert -> bereit
    return daten


# --- Eintrag 046: angehaltene Stories fortsetzen. takt importiert backlog, nicht umgekehrt; deshalb liegen die Halte hier. ---

def zustand(eintrag):
    """Zustand einer Story für die Zähler des Takts (`umsetzung::<S>`). Die Zeichenkette bleibt genau so, sonst beginnen alle Zähler in der Firma neu."""
    return f"{eintrag['status']}|{eintrag['runde']}|{eintrag['geaendert']}"


def runden_grenze(db, story):
    """MAX_RUNDEN oder die Grenze der letzten Fortsetzung. Gezählt wird nie zurück, die Grenze steigt."""
    return max(MAX_RUNDEN, db.execute("SELECT COALESCE(MAX(grenze), 0) FROM fortsetzungen WHERE story = ?", (story,)).fetchone()[0])


def gezaehlte_runden(eintrag):
    """0.13.0, Block 1: die Runde ohne die Rückgaben, die nach EREIGNISSE nicht als Runde zählen (durch Prüflauf oder Takt; aus der Wartezeit nur der Bestand vor
    S-468, `WARTE_BESTAND`)."""
    return eintrag["runde"] - sum(eintrag[spalte] for spalte in NICHT_GEZAEHLT)


def runden_ueber(db, eintrag):
    """Halt A: gezählte Runden über der Grenze. S-585 (G-33): eingeschaltet nicht an einer Story mit erfülltem Impuls, dort folgt der Automat."""
    return gezaehlte_runden(eintrag) > runden_grenze(db, eintrag["id"]) and not konsequenzautomat.runden_frei(db, eintrag)


def deckel_stand(db, eintrag):
    """0.13.0, Block 1: Läufe und Kosten der Story in `laeufe`, die nach Beginn des Deckels der laufenden gezählten Runde gestartet sind (`deckel_seit`,
    leer: seit Anlage). Ein Lauf aus derselben Sekunde wie der Beginn zählt nicht: Er gehört zu dem, was vorher war, etwa zur Rückgabe selbst."""
    seit = eintrag["deckel_seit"] or ""
    zeile = db.execute("SELECT COUNT(*) AS n, COALESCE(SUM(kosten_usd), 0) AS usd FROM laeufe WHERE story = ? AND start > ?", (eintrag["id"], seit)).fetchone()
    return {"laeufe": zeile["n"], "usd": round(zeile["usd"], 4), "seit": seit, "grenze_laeufe": deckel_laeufe(), "grenze_usd": deckel_usd()}


def deckel_erreicht(db, eintrag):
    """Halt am Deckel je Runde: `deckel_laeufe()` Läufe oder `deckel_usd()` Kosten erreicht."""
    stand = deckel_stand(db, eintrag)
    return stand["laeufe"] >= stand["grenze_laeufe"] or stand["usd"] >= stand["grenze_usd"]


def gaben_zurueck(db, story):
    """T-UT, die diese Story selbst zurückgegeben haben (Marke `rueckgabe:<S>:<ut>`)."""
    return {z["schluessel"].rsplit(":", 1)[1] for z in db.execute("SELECT schluessel FROM takt_versuche WHERE schluessel LIKE ?", (f"rueckgabe:{story}:%",))}


def braucht_commit(db, eintrag):
    """Heuristik: ein eigenes oder vererbtes Kriterium test, linter oder schema, oder ein Arbeitsbaum unter werkstatt/<S>/. Nur das Dateisystem, kein git."""
    if prueflauf.mechanische(db, eintrag["id"]) or any(art in prueflauf.MECHANISCH for art, _ in _vererbte_pruefungen(db, eintrag)):
        return True
    ordner = kern.home() / "werkstatt" / eintrag["id"]
    if not ordner.is_dir() or ordner.is_symlink():
        return False
    return any((p / ".git").exists() for p in ordner.iterdir() if p.is_dir() and not p.is_symlink())


def faehige_ut(db, eintrag, m):
    """Aktive T-UT des Teams, die die Story umsetzen können. Hat das Team T-UT mit Shell und braucht die Story einen Commit, nur diese: Ein T-UT ohne Shell
    kann keine Tests laufen lassen. Committen und einarbeiten kann er seit 0.15.0 (Baustein b, B6) über `commit_erstellen` und `einarbeiten_anfordern`;
    die Auswahl bleibt wie bisher (OPL in doku-b). S-604 (k9-nurBauend): nur bauende T-UT (`vergabe.baut`); ein mitwirkender setzt die Story nicht um, darum
    hält Halt C auch, wenn nur er sie nicht zurückgegeben hat."""
    aktive = [k for k in m["teams"].get(eintrag["team"] or "", {}).get("umsetzung", []) if k in m["agents"] and m["agents"][k].get("status") != "archiviert"
              and vergabe.baut(k, m)]
    shell = [k for k in aktive if profile.bash_muster(kern.profil_von(m["agents"][k], m))]
    return shell if shell and braucht_commit(db, eintrag) else aktive


def _feld(eintrag, name):
    """Ein Feld der Story, das im Bestand vor der Migration fehlen kann; dann leer."""
    return (eintrag[name] if name in eintrag.keys() else "") or ""


def bauend_aktiv(eintrag, m, db=None):
    """S-459 (k9-nurBauend, A-16, B-01): der eingetragene `bauend`, solange er ein aktiver bauender T-UT des Teams ist (`vergabe.baut`), sonst ''. Leer heißt:
    Die Vergabe bleibt wie bisher (alle bauenden T-UT, S-604).
    Nachbesserung (zweite Prüfung, Befund 2): nur bei eingeschaltetem BESETZEN_SCHALTER. Schaltet der Gründer ihn wieder aus, wirkt ein schon gesetzter Wert
    nicht mehr (Vergabe, Halt C, Ausgang eines Hindernisses wie vor S-459); die Spalte bleibt, wie sie ist."""
    bauend = _feld(eintrag, "bauend")
    if not bauend or not schalter_an(BESETZEN_SCHALTER, db):
        return ""
    daten = m["agents"].get(bauend)
    if (not daten or daten.get("status") == "archiviert" or bauend not in m["teams"].get(eintrag["team"] or "", {}).get("umsetzung", [])
            or not vergabe.baut(bauend, m)):
        return ""
    return bauend


def fachreviewer_eingetragen(eintrag, db=None):
    """S-459 (Nachbesserung, zweite Prüfung, Befund 2): der eingetragene Fachreviewer, nur bei eingeschaltetem BESETZEN_SCHALTER, sonst ''. Aus wirkt ein schon
    gesetzter Wert nicht mehr (Wecken, Vergabe, Wahl des Fachreviewers in `fachreview.pruefer`)."""
    fachreviewer = _feld(eintrag, "fachreviewer")
    return fachreviewer if fachreviewer and schalter_an(BESETZEN_SCHALTER, db) else ""


def zur_umsetzung_weckbar(eintrag, agent, m, db=None):
    """S-459 (k1 (1)): Darf der Takt `agent` zur Umsetzung dieser Story wecken? Der eingetragene Fachreviewer nie. Ist `bauend` eingetragen und aktiv, nur er.
    Beides nur bei eingeschaltetem BESETZEN_SCHALTER (Befund 2 der zweiten Prüfung)."""
    if agent and agent == fachreviewer_eingetragen(eintrag, db):
        return False
    bauend = bauend_aktiv(eintrag, m, db)
    return not bauend or agent == bauend


def letzte_rueckgabe_von(db, story):
    """S-459 (E1): der Agent der letzten Rückgabe der Story, sonst ''. Liest nur."""
    letzte = db.execute("SELECT von FROM rueckgaben WHERE eintrag = ? ORDER BY rowid DESC LIMIT 1", (story,)).fetchone()
    return (letzte["von"] if letzte is not None else "") or ""


def an_pruefen(eintrag, an, m, db=None):
    """S-459 (E1): Zulässig als Zielagent `an` ist nur ein aktiver bauender T-UT des Teams; sonst `an_ungueltig`. Mit `db` (Fortsetzen und Takt) zusätzlich nur,
    wenn er nicht der Agent der letzten Rückgabe ist; das gilt für jeden Weg, auch für Gruender im eigenen Terminal (E2 nimmt ihn nur von
    `fortsetzen_ohne_aenderung` aus). Ohne `db` (`story_besetzen` prüft `bauend`) nur die Rolle.
    Mit `db` auch nie der eingetragene Fachreviewer (k1 (1): 0 Umsetzungsläufe durch ihn; Nachbesserung, dritte Prüfung, Befund 1/2). Das wirkt nur bei
    eingeschaltetem BESETZEN_SCHALTER, wie `fachreviewer_eingetragen`; damit verweigert `fortsetzen --an` ihn, und `fortsetzung_an` gibt ihn dem Takt nie."""
    daten = m["agents"].get(an)
    if (not daten or daten.get("status") == "archiviert" or an not in m["teams"].get(eintrag["team"] or "", {}).get("umsetzung", [])
            or not vergabe.baut(an, m)):
        raise kern.Verweigert("an_ungueltig", an=an, erwartet="ein aktiver bauender T-UT des Teams")
    if db is not None and an == letzte_rueckgabe_von(db, eintrag["id"]):
        raise kern.Verweigert("an_ungueltig", an=an, erwartet="nicht der Agent der letzten Rückgabe")
    if db is not None and an == fachreviewer_eingetragen(eintrag, db):
        raise kern.Verweigert("an_ungueltig", an=an, erwartet="nicht der eingetragene Fachreviewer")


def fortsetzung_an(db, eintrag, m):
    """S-459 (E1): Der Zielagent der letzten Fortsetzung in der laufenden Runde, solange er zulässig ist (`an_pruefen` mit der letzten Rückgabe), sonst ''. Der
    Takt vergibt genau diese Runde an ihn; `bauend` hat schon die Fortsetzung umgetragen (S-1331, Eintrag 139), hier wird nichts geschrieben. Nur bei
    eingeschaltetem FORTSETZEN_SCHALTER (Nachbesserung, zweite Prüfung, Befund 2): Aus wirkt ein schon gesetztes `an` nicht mehr; das umgetragene `bauend`
    bleibt und wirkt wie jedes andere nach `story_besetzen`."""
    if not schalter_an(FORTSETZEN_SCHALTER, db):
        return ""
    zeile = db.execute("SELECT an FROM fortsetzungen WHERE story = ? AND runde = ? ORDER BY rowid DESC LIMIT 1", (eintrag["id"], eintrag["runde"])).fetchone()
    an = (zeile["an"] if zeile is not None and "an" in zeile.keys() else "") or ""
    if not an:
        return ""
    try:
        an_pruefen(eintrag, an, m, db)
    except kern.Verweigert:
        return ""
    return an


def _von_der_plattform(zeile):
    """Hat die Plattform die Rückgabe geschrieben (Takt, Prüflauf, Launcher), nicht ein Lauf? Eine Art, die der Lauf selbst setzt, zählt nie."""
    return bool(zeile["automatisch"]) or zeile["von"] in bus.PLATTFORM_ABSENDER


def _wirklicher_akteur(akteur, weg):
    """S-1056 (OPL-216): Wer wirklich gehandelt hat, aus Akteur und Weg der Nachweiskette, nie aus dem Feld `mensch` (auf dem Weg des Architekten und in der
    Stab-Sitzung steht dort Gruender). '' heißt: nicht feststellbar."""
    akteur = akteur or ""
    if weg == "stab_sitzung":
        return kern.STAB_AGENT if akteur else ""
    if weg in ("chat", "dauerauftrag", "vollmacht"):
        return akteur if kern.ist_architekt(akteur) else ""
    if weg == "terminal":
        return akteur if akteur.startswith("mensch:") else ""
    return ""


def _fremde_kriterienaenderung(db, story, seit):
    """S-1056 (OPL-216): Gibt es seit `seit` eine erteilte Kriterienänderung der Story, die ein anderer wirklicher Akteur erteilt hat als der jetzt handelnde?"""
    wer = _wirklicher_akteur((kern.kontext_oder_none() or {}).get("agent"), kern.entscheidungsweg())
    if not wer:
        return False
    erteilt = db.execute("SELECT f.akteur, f.weg FROM kriterium_antraege k JOIN freigaben f ON f.id = k.freigabe WHERE k.eintrag = ? "
                         "AND k.status = 'angenommen' AND k.entschieden > ? AND f.status = 'erteilt'", (story, seit)).fetchall()
    return any(_wirklicher_akteur(z["akteur"], z["weg"]) not in ("", wer) for z in erteilt)


def _ergaenzte_fehlende_datei(db, eintrag, seit, rueckgabe):
    """S-1383 (OPL-387): Hat der E-PO der Einheit nach der letzten Rückgabe (`rueckgabe`) und Fortsetzung (`seit`) eine Datei in `aendert` ergänzt, die bei
    einer Weigerung `eingriff_nicht_angekuendigt` dieser Story (nach `seit`, nicht nach der Rückgabe) fehlte? Welche Datei fehlte, sagt nur die REFUSED-Zeile
    der Kette, nie ein Freitext. Die Datei war am Stand der Grenze nicht gedeckt und ist es jetzt. Die Kette wird nur gelesen, wenn es eine Änderung gibt."""
    m = kern.modell()
    aenderungen = db.execute("SELECT vorher, nachher, von FROM eintrag_aenderungen WHERE eintrag = ? AND feld = 'aendert' AND ts > ? ORDER BY rowid",
                             (eintrag["id"], max(seit, rueckgabe))).fetchall()
    vom_epo = [z for z in aenderungen if kern.einheit_des_po(z["von"], m) == eintrag["einheit"]]
    if not vom_epo:
        return False
    fehlend = set()
    for zeile in kern.nachweise_lesen():
        daten = zeile.get("daten") or {}
        if (zeile.get("art") == "backlog.bericht_abgeben" and zeile.get("ergebnis") == "REFUSED" and daten.get("grund") == "eingriff_nicht_angekuendigt"
                and daten.get("story") == eintrag["id"] and seit < zeile.get("ts", "") <= rueckgabe):
            fehlend.update(daten.get("dateien") or [])
    return any(not eingriff.gedeckt(aenderungen[0]["vorher"], datei) and eingriff.gedeckt(_feld(eintrag, "aendert"), datei)
               and any(not eingriff.gedeckt(z["vorher"], datei) and eingriff.gedeckt(z["nachher"], datei) for z in vom_epo)
               for datei in fehlend)


def _aufgehobene_zurueckstellung(db, story, seit):
    """S-1659 (H-37 H2, OPL-478): Ist nach `seit` (letzte Rückgabe und Fortsetzung) eine Zurückstellung (`defer`) der Story aufgehoben worden, und keine mehr
    offen? Aufgehoben heißt: durch `resolve.evidence` geschlossen (Zeile in `verben`) oder vom Takt am Fakt beendet (Kettenzeile `takt.verb_geschlossen` mit
    `geweckt`; verworfen und unbekannte Freigabe zählen nicht, eine zurückgenommene Zeile auch nicht). Wer jetzt fortsetzt, darf sie weder gesetzt noch selbst
    aufgehoben haben, sonst öffnete er sich das Fortsetzen selbst (wie bei `kriterium`, Entscheidung 138). Nie aus Freitext. Liest nur."""
    wer = _wirklicher_akteur((kern.kontext_oder_none() or {}).get("agent"), kern.entscheidungsweg())
    zeilen = db.execute("SELECT id, status, agent FROM verben WHERE verb = 'defer' AND gegenstand = ? ORDER BY ts, id", (story,)).fetchall()
    if any(z["status"] == "offen" for z in zeilen):
        return False
    for zurueck in zeilen:
        if zurueck["status"] != "geschlossen" or (wer and zurueck["agent"] == wer):
            continue
        aufgehoben = db.execute("SELECT agent FROM verben WHERE verb = 'resolve.evidence' AND gegenstand = ? AND ts > ?", (zurueck["id"], seit)).fetchall()
        if any(not wer or z["agent"] != wer for z in aufgehoben):
            return True
        ende = kern.nachweis_zeile("takt.verb_geschlossen", zurueck["id"])
        if (ende.get("daten") or {}).get("geweckt") is True and ende.get("ts", "") > seit:
            return True
    return False


def ursache_seit_fortsetzung(db, eintrag):
    """S-459 (Z36-k9, k9-Fortsetzen): die plattformbelegte Ursache seit der letzten Fortsetzung der Story, sonst ''. Abschließend:
    (i) `prueflauf`: eine Rückgabe der Art prueflauf, die die Plattform geschrieben hat;
    (ii) `aussenschritt`: ein seither abgeschlossener Außenschritt, der vor der letzten Rückgabe angelegt war, dort mit seiner Kennung genannt ist oder in
        `voraussetzungen` der Story steht und nicht vom Agenten der letzten Rückgabe angelegt wurde;
    (iii) `infra`: eine Rückgabe der Art infra, die die Plattform geschrieben hat (gemessen bei S-467/S-468);
    (iv) `kriterium` (S-1056, OPL-216): eine erteilte Kriterienänderung der Story (Antrag `angenommen`, seine Freigabe `erteilt`), entschieden nach der letzten
        Rückgabe und nach der letzten Fortsetzung, und erteilt von einem anderen wirklichen Akteur als dem, der jetzt fortsetzt (`_wirklicher_akteur`). Ein
        offener oder abgelehnter Antrag, eine Änderung ohne Freigabe und ein nicht feststellbarer Akteur auf einer der beiden Seiten zählen nicht;
    (v) `aendert` (S-1383, OPL-387): eine nach der letzten Rückgabe und Fortsetzung vom E-PO ergänzte Datei in `aendert`, die bei einer Weigerung
        `eingriff_nicht_angekuendigt` fehlte (`_ergaenzte_fehlende_datei`);
    (vi) `zurueckstellung` (S-1659, OPL-478): eine nach der letzten Rückgabe und Fortsetzung aufgehobene Zurückstellung der Story, ohne dass noch eine offen
        ist, und nicht von dem gesetzt oder aufgehoben, der jetzt fortsetzt (`_aufgehobene_zurueckstellung`).
    Ein entsperrtes Hindernis (S-467) erkennt (ii) noch nicht. Liest nur."""
    story = eintrag["id"]
    letzte_fortsetzung = db.execute("SELECT ts FROM fortsetzungen WHERE story = ? ORDER BY rowid DESC LIMIT 1", (story,)).fetchone()
    seit = letzte_fortsetzung["ts"] if letzte_fortsetzung else ""
    rueckgaben = db.execute("SELECT * FROM rueckgaben WHERE eintrag = ? ORDER BY rowid", (story,)).fetchall()
    for zeile in rueckgaben:
        if zeile["ts"] > seit and _von_der_plattform(zeile):
            if str(zeile["art"]).startswith("prueflauf"):
                return "prueflauf"
            if zeile["art"] == "infra":
                return "infra"
    letzte = rueckgaben[-1] if rueckgaben else None
    if letzte is None:
        return ""
    if _fremde_kriterienaenderung(db, story, max(seit, letzte["ts"])):  # S-1056 (OPL-216)
        return "kriterium"
    if _ergaenzte_fehlende_datei(db, eintrag, seit, letzte["ts"]):  # S-1383 (OPL-387)
        return "aendert"
    if _aufgehobene_zurueckstellung(db, story, max(seit, letzte["ts"])):  # S-1659
        return "zurueckstellung"
    genannt = set(aussen.KENNUNG.findall(letzte["grund"] or "")) | set(aussen.KENNUNG.findall(_feld(eintrag, "voraussetzungen")))
    for schritt in sorted(genannt):
        zeile = db.execute("SELECT * FROM aussenschritte WHERE id = ?", (schritt,)).fetchone()
        if (zeile is not None and zeile["status"] == "abgeschlossen" and (zeile["entschieden"] or "") > seit and zeile["erstellt"] < letzte["ts"]
                and zeile["von"] != letzte["von"]):
            return "aussenschritt"
    return ""


def aenderung_pruefen(db, eintrag, an):
    """S-459 (k1 (2), R-3/R-4, H-35): Ein Zielagent `an`, der nicht der Agent der letzten Rückgabe ist, oder eine Ursache aus `ursache_seit_fortsetzung`; sonst
    `fortsetzen_ohne_aenderung`. Ist `an` der Agent der letzten Rückgabe, ist er auch mit Ursache nicht zulässig (`an_ungueltig`, E1). Liefert, was die
    Fortsetzung trägt: `an` oder die Art der Ursache."""
    letzter = letzte_rueckgabe_von(db, eintrag["id"])
    if an and an != letzter:
        return "an"
    ursache = ursache_seit_fortsetzung(db, eintrag)
    if not ursache:
        raise kern.Verweigert("fortsetzen_ohne_aenderung", letzte_rueckgabe=letzter, ursachen=list(URSACHE_ARTEN),
                              ersatz="Seit der letzten Fortsetzung hat sich nichts geändert, das die Plattform belegt. Nenne mit --an einen anderen bauenden "
                                     "T-UT des Teams als den der letzten Rückgabe, warte auf eine Ursache (Prüflauf, abgeschlossener Außenschritt, "
                                     "Infrastruktur, erteilte Kriterienänderung, vom E-PO ergänzte fehlende Datei in `aendert`, aufgehobene Zurückstellung), "
                                     "oder lass die Story anders schneiden, eskalieren oder verwerfen.")
    if an:
        raise kern.Verweigert("an_ungueltig", an=an, erwartet="nicht der Agent der letzten Rückgabe")
    return ursache


# S-1314 (Punkt 6): Gründe in `wartezeiten`, die zur Liegezeit einer Story zählen, und der Basiswert aus Z-44, mit dem sie verglichen wird.
LIEGEZEIT_GRUENDE = ("kein_freier_ut", "max_parallel", "laeuft_schon", "weckbremse", "hauptzweig_reserviert", "messlauf", "nachmessung",
                     "kerne_belegt",  # S-1699: vorher als laeuft_schon gezählt
                     "etappenlauf_offen", "ohne_wirkung", "alle_gaben_zurueck", "einwand_offen", "kein_fachreviewer")
LIEGEZEIT_BASIS = {"median_h": 3.86, "n": 50}


def liegezeit(db):
    """Liegezeit je abgenommener Story in Stunden: Summe (bis − von) aus `wartezeiten` über LIEGEZEIT_GRUENDE, ohne solche Zeile 0; dazu der Median über alle
    abgenommenen Stories (None ohne Story) und der Basiswert. Liest nur. Checked by: tests/test_durchfluss.py (Liegezeit)."""
    sekunden = {z["id"]: 0.0 for z in db.execute("SELECT id FROM eintraege WHERE ebene = 'story' AND status = 'abgenommen' ORDER BY id")}
    platz = ",".join("?" * len(LIEGEZEIT_GRUENDE))
    for z in db.execute(f"SELECT gegenstand, von, bis FROM wartezeiten WHERE grund IN ({platz})", LIEGEZEIT_GRUENDE):
        if z["gegenstand"] in sekunden:
            sekunden[z["gegenstand"]] += (kern.zeit_lesen(z["bis"]) - kern.zeit_lesen(z["von"])).total_seconds()
    stunden = {story: wert / 3600 for story, wert in sekunden.items()}
    return {"median_h": round(statistics.median(stunden.values()), 2) if stunden else None, "n": len(stunden), "basis": dict(LIEGEZEIT_BASIS),
            "stories": {story: round(wert, 2) for story, wert in stunden.items()}}


def fortsetzungen_rest(db, story):
    """Wie oft der T-PO die Story noch wegen Rundengrenze oder Wirkung fortsetzen darf."""
    gezaehlt = db.execute("SELECT COUNT(*) FROM fortsetzungen WHERE story = ? AND zaehlt = 1 AND entscheidung IS NOT NULL", (story,)).fetchone()[0]
    return max(0, FORTSETZEN_MAX - gezaehlt)


def fortsetzung_der_runde(db, eintrag):
    """Die letzte Fortsetzung in der laufenden Runde, sonst None. Der Auftrag an den nächsten T-UT nennt sie, ohne Freitext."""
    return db.execute("SELECT id, entscheidung, von FROM fortsetzungen WHERE story = ? AND runde = ? ORDER BY rowid DESC LIMIT 1",
                      (eintrag["id"], eintrag["runde"])).fetchone()


def halt(db, eintrag, m, wer=""):
    """Warum der Takt diese Story nicht mehr vergibt. Erst die Voraussetzungen wie im Takt (kein offenes defer, kein laufender Lauf außer dem eigenen,
    ziehbarer Status, `planung.ziehbar`, also auch keine offene Vorgängerin,
    keine Sperre des Konsequenzautomaten, S-582), dann die Gründe: `runden` (Halt A), `deckel` (Deckel je Runde, Block 1),
    `ohne_wirkung` (Halt B, vom Takt gemeldet und mit aktuellem Zustand), `alle_gaben_zurueck` (Halt C). Ohne Grund REFUSED nicht_angehalten: Eine
    Fortsetzung auf Vorrat gibt es nicht."""
    kennung = eintrag["id"]
    if eintrag["ebene"] != "story":
        raise kern.Verweigert("nur_stories")
    if eintrag["status"] == "verworfen":  # Eintrag 048: vor zurueckgestellt, denn ein offenes defer an einer verworfenen Story schließt erst der Takt.
        raise kern.Verweigert("status_falsch", status=eintrag["status"])
    defer = db.execute("SELECT id, daten FROM verben WHERE verb = 'defer' AND status = 'offen' AND gegenstand = ? ORDER BY ts, id", (kennung,)).fetchone()
    if defer:  # Wie takt._zurueckgestellt: Sonst wäre die Fortsetzung verbraucht, bevor die Story überhaupt wieder läuft.
        daten = json.loads(defer["daten"] or "{}")  # Bedingung und Frist zeigen, wie lange es dauert; ein Zeitpunkt hat keine Obergrenze (OFFEN.md, e046-25).
        raise kern.Verweigert("zurueckgestellt", verb=defer["id"], bedingung=daten.get("bedingung", ""), frist=daten.get("frist", ""),
                              ersatz="Der Takt schließt das defer am Fakt (Eintrag 046). Steht die Story danach noch, setze dann fort.")
    lauf = db.execute("SELECT agent FROM sperren WHERE gegenstand = ? AND ablauf > ? AND agent != ?", (kennung, kern.jetzt_iso(), wer)).fetchone()
    if lauf:  # Wie takt._laufende_gegenstaende, aber der eigene Lauf zählt nicht.
        raise kern.Verweigert("laeuft", agent=lauf["agent"], ersatz="Warte, bis dieser Lauf endet.")
    status = eintrag["status"]
    abgelaufen = status in ("gezogen", "in_arbeit") and not eintrag["bericht_fertig"] and kern.zeit_lesen(eintrag["claim_ablauf"]) <= kern.jetzt()
    if status not in ("bereit", "zurueck") and not abgelaufen:
        raise kern.Verweigert("status_falsch", status=status)
    darf, grund = planung.ziehbar(db, eintrag)
    if not darf and grund not in vergabe.STAFFEL:  # S-458: Das volle Fenster hält das Ziehen auf, nicht die Entscheidung über den Halt
        raise kern.Verweigert(grund, **planung.ziehen_ersatz(grund))
    gesperrt = konsequenzautomat.sperre(db, eintrag)  # S-582: Eine Fortsetzung hebt die Sperre nicht auf, sie wäre verbraucht; ausgeschaltet immer leer
    if gesperrt:
        raise kern.Verweigert(gesperrt, rote_iterationen=konsequenzautomat.rote_iterationen(eintrag))
    gruende = []
    if runden_ueber(db, eintrag):
        gruende.append("runden")
    if deckel_erreicht(db, eintrag):
        gruende.append("deckel")
    if db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ? AND zustand = ? AND gemeldet = 1", (f"umsetzung::{kennung}", zustand(eintrag))).fetchone():
        gruende.append("ohne_wirkung")
    faehige = faehige_ut(db, eintrag, m)
    if faehige and not bauend_aktiv(eintrag, m, db) and set(faehige) <= gaben_zurueck(db, kennung):  # S-459: Rückgaben des Bauenden schließen ihn nicht aus
        gruende.append("alle_gaben_zurueck")
    if not gruende:
        raise kern.Verweigert("nicht_angehalten", runde=gezaehlte_runden(eintrag), grenze=runden_grenze(db, kennung), deckel=deckel_stand(db, eintrag))
    return gruende


def _fortsetzen(db, eintrag, gruende, von, entscheidung, grund, art, zaehlt, an_po="", an=""):
    """Wirkung beider Wege in der offenen Transaktion: genau eine weitere gezählte Runde, die Marke `umsetzung::<S>` fällt, bei Halt C auch die Rückgabe-Marken.
    Block 1: Am Deckel beginnt ein neuer Deckel (`deckel_seit`). `geaendert` wird neu: Ein Takt, der den Halt vorher gelesen hat, schreibt die Marke mit dem
    alten Zustand, und die sperrt dann nicht mehr. S-459 (E1): `an` ist der Zielagent dieser Runde (`fortsetzungen.an`). S-1331 (Eintrag 139, löst „bauend
    bleibt“ ab): Mit `an` trägt dieselbe Transaktion `eintraege.bauend` auf ihn um, sonst weckte der Takt ihn mit Claim nicht wieder; der Nachweis nennt
    `bauend_alt` und `bauend`. Ohne `an` bleibt `bauend`. Der Aufrufer hat `an` vorher geprüft."""
    konsequenzautomat.fortsetzen_pruefen(eintrag["id"])  # S-585: auch hier, falls ein dritter Weg dazukommt; ausgeschaltet ohne Wirkung
    story = eintrag["id"]
    alt = runden_grenze(db, story)
    neu = max(alt, gezaehlte_runden(eintrag))
    marken = [f"umsetzung::{story}"]
    if "alle_gaben_zurueck" in gruende:
        marken += [f"rueckgabe:{story}:{ut}" for ut in sorted(gaben_zurueck(db, story))]
    for schluessel in marken:
        db.execute("DELETE FROM takt_versuche WHERE schluessel = ?", (schluessel,))
    ts = kern.jetzt_iso()
    db.execute("UPDATE eintraege SET geaendert = ? WHERE id = ?", (ts, story))
    if "deckel" in gruende:
        db.execute("UPDATE eintraege SET deckel_seit = ? WHERE id = ?", (ts, story))
    kennung = kern.neue_id(db, "FS")
    db.execute("INSERT INTO fortsetzungen (id, story, runde, grenze, entscheidung, von, grund, halt, marken, zaehlt, ts, an) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (kennung, story, eintrag["runde"], neu, entscheidung, von, grund, json.dumps(gruende), json.dumps(marken), int(zaehlt), ts, an))
    if an:  # S-1331 (Eintrag 139)
        db.execute("UPDATE eintraege SET bauend = ? WHERE id = ?", (an, story))
    nachricht = None
    if an_po:  # Nur auf dem Weg für Menschen. Decke ask weckt nicht; vor dem Nachweis, der kommt als Letztes.
        wer = kern.zuschreibung_architekt(kern.architekt_auftrag()) or "von " + {"mensch:gruender": "Gruender", "mensch:sparring": "das Sparring"}.get(von, von)
        nachricht = bus.systemnachricht(db, von, an_po, "info.system.notice", story,
                                        f"Story {story} ist fortgesetzt, {wer} ({kennung}, Grenze {neu}). Der Takt vergibt sie wieder; der Hinweis steht in `lesen` mit abschnitt fortsetzungen. "
                                        "Du musst nichts tun.", decke="ask")
    kern.nachweis(art, {"id": kennung, "story": story, "runde": eintrag["runde"], "grenze_alt": alt, "grenze": neu, "entscheidung": entscheidung, "halt": gruende,
                        "marken": marken, **({"nachricht": nachricht} if nachricht else {}),
                        **({"an": an, "bauend_alt": _feld(eintrag, "bauend"), "bauend": an} if an else {})},
                  akteur=von if von.startswith("mensch:") else None, db=db)
    return {"id": kennung, "story": story, "grenze": neu, "halt": gruende, "marken": marken, "zaehlt": bool(zaehlt), **({"nachricht": nachricht} if nachricht else {}),
            **({"an": an} if an else {})}


@kern.werkzeug("Nur T-PO des Teams (Eintrag 046): eine angehaltene Story fortsetzen. Angehalten heißt: über der Rundengrenze, am Deckel je Runde "
               f"(Standard {DECKEL_LAEUFE} Läufe oder {DECKEL_USD:g} USD, einstellbar, seit Beginn der gezählten Runde, dann beginnt ein neuer Deckel), vom Takt als ohne Wirkung gemeldet, "
               "oder alle fähigen T-UT haben sie zurückgegeben. `entscheidung` ist deine eigene, noch unbenutzte Entscheidung (entscheidung_buchen), gebucht nach der letzten "
               "Änderung der Story, die die Story mit ihrer Kennung in titel oder entscheidung nennt; der nächste T-UT liest sie in `lesen` mit abschnitt fortsetzungen. Wirkung: genau eine weitere "
               "gezählte Runde, der Takt vergibt wieder; nach Rückgaben aller fähigen T-UT dürfen sie die Story wieder bekommen. Wegen Rundengrenze, Deckel oder ohne Wirkung "
               f"höchstens {FORTSETZEN_MAX}-mal je Story (VZ-7: danach setzen Gruender oder das Sparring fort; nach Rückgaben aller fähigen T-UT zählt es nicht). Wartet die Story auf eine Vorgängerin, verweigert es (vorgaenger_offen).")
@detail.ohne_zitat
def fortsetzen(eintrag_id: str, entscheidung: str):
    m = kern.modell()
    wer = kern.ich(m)
    konsequenzautomat.fortsetzen_pruefen(eintrag_id)  # S-585 (G-33): vor jedem Schreiben, die Entscheidung bleibt unverbraucht; ausgeschaltet ohne Wirkung
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if eintrag["ebene"] != "story":
            raise kern.Verweigert("nur_stories")
        if not kern.ist_team_po(wer["id"], eintrag["team"], m):
            raise kern.Verweigert("nur_po_des_teams")
        beschluss = db.execute("SELECT * FROM entscheidungen WHERE id = ?", (entscheidung,)).fetchone()
        if beschluss is None:
            raise kern.Verweigert("entscheidung_unbekannt", ersatz=f"entscheidung_buchen mit {eintrag_id} im titel, dann fortsetzen mit ihrer Kennung")
        if beschluss["agent"] != wer["id"]:
            raise kern.Verweigert("entscheidung_nicht_deine")
        if not re.search(KENNUNG_IM_TEXT.format(re.escape(eintrag_id)), f"{beschluss['titel']}\n{beschluss['entscheidung']}"):
            raise kern.Verweigert("entscheidung_fremd", ersatz=f"eine Entscheidung, die {eintrag_id} in titel oder entscheidung nennt")
        if db.execute("SELECT 1 FROM fortsetzungen WHERE entscheidung = ?", (entscheidung,)).fetchone():
            # Vor `veraltet`: Eine Fortsetzung setzt `geaendert` neu, sonst hieße eine benutzte Entscheidung meist nur veraltet.
            raise kern.Verweigert("entscheidung_verbraucht", ersatz="Jede Entscheidung trägt eine Fortsetzung; eine neue buchen")
        if kern.zeit_lesen(beschluss["ts"]) < kern.zeit_lesen(eintrag["geaendert"]):
            raise kern.Verweigert("entscheidung_veraltet", geaendert=eintrag["geaendert"], ersatz="eine neue Entscheidung buchen")
        gruende = halt(db, eintrag, m, wer["id"])
        zaehlt = bool({"runden", "deckel", "ohne_wirkung"} & set(gruende))  # Nur Halt C begrenzt die Rundengrenze selbst: Jeder solche Zyklus kostet eine gezählte Rückgabe.
        if zaehlt and not fortsetzungen_rest(db, eintrag_id):
            raise kern.Verweigert("grenze_fortsetzen", hoechstens=FORTSETZEN_MAX,
                                  ersatz=f"Gruender oder das Sparring: ./firma story fortsetzen {eintrag_id} --grund \"…\"; sonst anders schneiden oder eskalieren")
        ergebnis = _fortsetzen(db, eintrag, gruende, wer["id"], entscheidung, beschluss["titel"], "backlog.fortsetzen", zaehlt)
    return ergebnis


@kern.werkzeug("Nur T-PO des Teams der Story (S-459, Z-38 A-k9), ausgeschaltet bis zur Entscheidung des Gründers (story_besetzen_aus): besetzt die Story. "
               "`bauend` ist der T-UT, den der Takt zur Umsetzung allein weckt (ein aktiver bauender T-UT des Teams), `fachreviewer` der Fachreviewer, der nie "
               "zur Umsetzung geweckt wird (ein aktiver T-UT des Teams). Ein leeres Feld bleibt, wie es ist; mindestens eines ist Pflicht. Jede andere Rolle, "
               "auch der Architekt, bekommt nur_po_des_teams. Nicht an einer Story am Ende.")
def story_besetzen(eintrag_id: str, bauend: str = "", fachreviewer: str = ""):
    m = kern.modell()
    wer = kern.ich(m)
    if not schalter_an(BESETZEN_SCHALTER):  # vor jedem Lesen der Story
        raise kern.Verweigert("story_besetzen_aus", schluessel=BESETZEN_SCHALTER, ersatz=BESETZEN_ERSATZ)
    for name, wert in (("bauend", bauend), ("fachreviewer", fachreviewer)):
        if not isinstance(wert, str):
            raise kern.Verweigert("feld_ungueltig", feld=name)
    bauend, fachreviewer = bauend.strip(), fachreviewer.strip()
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if eintrag["ebene"] != "story":
            raise kern.Verweigert("nur_stories")
        if not kern.ist_team_po(wer["id"], eintrag["team"], m):
            raise kern.Verweigert("nur_po_des_teams")
        if eintrag["status"] in ENDE:
            raise kern.Verweigert("status_falsch", status=eintrag["status"])
        if not bauend and not fachreviewer:
            raise kern.Verweigert("pflichtfeld_leer:bauend")
        umsetzung = m["teams"].get(eintrag["team"] or "", {}).get("umsetzung", [])
        if bauend:
            try:
                an_pruefen(eintrag, bauend, m)
            except kern.Verweigert:
                raise kern.Verweigert("bauend_ungueltig", bauend=bauend, erwartet="ein aktiver bauender T-UT des Teams") from None
        if fachreviewer and (fachreviewer not in umsetzung or (m["agents"].get(fachreviewer) or {"status": "archiviert"}).get("status") == "archiviert"):
            raise kern.Verweigert("fachreviewer_ungueltig", fachreviewer=fachreviewer, erwartet="ein aktiver T-UT des Teams")
        neu = {"bauend": bauend or _feld(eintrag, "bauend"), "fachreviewer": fachreviewer or _feld(eintrag, "fachreviewer")}
        _besetzen_fachreviewer_pruefen(eintrag, neu, fachreviewer, m)  # S-462 (G-14, H-48, k9-fachreviewer)
        db.execute("UPDATE eintraege SET bauend = ?, fachreviewer = ? WHERE id = ?", (neu["bauend"], neu["fachreviewer"], eintrag_id))
        kern.nachweis("backlog.story_besetzen", {"id": eintrag_id, **neu}, db=db)
    return {"id": eintrag_id, **neu}


def _besetzen_fachreviewer_pruefen(eintrag, neu, gesetzt, m):
    """S-462 (Z-38 A-k9, G-14, H-48, k9-fachreviewer): Prüfung des Fachreviewers in `story_besetzen`, nach der Rollenprüfung von S-459. Liest nur.
    - Der Fachreviewer ist nie der Bauende, auch ohne Bedarf (Z-38 A-k9: „Der T-UT einer Story und ihr Fachreviewer sind getrennt“), auch wenn nur `bauend`
      wechselt: `fachreviewer_gleich_bauend`.
    - Ist nach dem Besetzen ein Fachreviewer eingetragen (gesetzt oder gespeichert, Nachbesserung Befund 1) und trifft der Bedarf aus `aendert` (S-463, `storyfelder.bedarf`) Pfadregeln aus `fachreviews`, hat er jede Fähigkeit
      dieser Regeln als aktives Mitglied des Teams (`fachreview.faehige`, wie beim Abgeben), sonst `fachreviewer_ohne_faehigkeit` (fail-closed, mehrere
      Fähigkeiten: alle). Ein Bedarf `unklar` hält das Besetzen nicht auf."""
    import storyfelder  # planung importiert storyfelder; spät wie dort
    if neu["fachreviewer"] and neu["fachreviewer"] == neu["bauend"]:
        raise kern.Verweigert("fachreviewer_gleich_bauend", fachreviewer=neu["fachreviewer"], bauend=neu["bauend"],
                              erwartet="ein anderer aktiver T-UT des Teams als bauend")
    # Nachbesserung S-462, Befund 1: geprüft wird der Fachreviewer, der nach dem Besetzen eingetragen ist, auch wenn nur `bauend` wechselt. Sonst schriebe
    # ein Wechsel des Bauenden einen gespeicherten Fachreviewer ohne die nötige Fähigkeit erneut in Feld und Kette.
    wer = neu["fachreviewer"]
    if not wer:
        return
    noetig = sorted({regel["faehigkeit"] for pfad in storyfelder.pfade(eintrag) for regel in storyfelder.produktregeln(eintrag, m)
                     if storyfelder.regel_trifft(pfad, regel)})  # die Einträge der Art fachreviewer aus `storyfelder.bedarf`, ohne den Teil Rechte (Guard)
    fehlt = [f for f in noetig if wer not in fachreview.faehige(eintrag["team"], f, m)]
    if fehlt:
        raise kern.Verweigert("fachreviewer_ohne_faehigkeit", fachreviewer=wer, faehigkeiten=fehlt,
                              erwartet="ein aktiver T-UT des Teams mit jeder Fähigkeit, die der Bedarf aus aendert verlangt")


def _beteiligt(wer, eintrag, m):
    team = eintrag["team"]
    return (
        kern.ist_pruefzelle(wer)
        or kern.ist_stab(wer["id"])
        or (team and (kern.ist_ut(wer["id"], team, m) or kern.ist_team_po(wer["id"], team, m) or kern.ist_team_am(wer["id"], team, m)))
        or (eintrag["einheit"] and kern.einheit_des_tandems(wer["id"], m) == eintrag["einheit"])
    )


@kern.werkzeug("Befund: art einwand (`kriterium` ist der Schlüssel des Kriteriums, dazu `beleg`; stoppt die Kette) oder meinung (wird nur gezählt). Erst der Befund, dann `zurueckgeben`. Nur Beteiligte. sicherheit=true markiert Sicherheitsbezug. "
               "Ein Einwand an einer abgenommenen Story lässt sie abgenommen und erzeugt am offenen Feature eine Nacharbeit (`nacharbeit_erledigen`); eine meinung dort oder ein abgenommenes Feature: bereits_abgenommen.")
@detail.ohne_zitat
def befund(eintrag_id: str, art: str, text: str = "", kriterium: str = "", beleg: str = "", sicherheit: bool = False):
    m = kern.modell()
    wer = kern.ich(m)
    if art not in ("einwand", "meinung"):
        raise kern.Verweigert("art_ungueltig", erlaubt=["einwand", "meinung"])
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if not _beteiligt(wer, eintrag, m):
            raise kern.Verweigert("nicht_beteiligt")
        feature = None  # S-443 (k4-Nacharbeit): gesetzt, wenn ein Einwand eine abgenommene Story trifft, deren Feature noch offen ist
        if eintrag["status"] == "abgenommen":
            if art == "einwand" and eintrag["ebene"] == "story":
                feature = db.execute("SELECT * FROM eintraege WHERE id = ? AND ebene = 'feature' AND status NOT IN ('abgenommen', 'verworfen')",
                                     (eintrag["parent"] or "",)).fetchone()
            if feature is None:
                raise kern.Verweigert("bereits_abgenommen")
        if eintrag["status"] == "verworfen":  # Eintrag 048
            raise kern.Verweigert("bereits_verworfen")
        if art == "einwand":
            if not kriterium.strip() or not beleg.strip():
                raise kern.Verweigert("einwand_braucht_kriterium_und_beleg")
            if kriterium not in {k["schluessel"] for k in _kriterien_aktuell(db, eintrag_id)}:
                raise kern.Verweigert("kriterium_unbekannt", kriterium=kriterium, erlaubt=sorted(k["schluessel"] for k in _kriterien_aktuell(db, eintrag_id)))
        elif not text.strip():
            raise kern.Verweigert("pflichtfeld_leer:text")
        kennung = kern.neue_id(db, "BF")
        db.execute(
            "INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            # Nach `zurueckgeben` gehört ein Einwand zur beendeten Runde. In der neuen hielte ihn niemand auf, er stoppte nur die Nacharbeit.
            (kennung, eintrag_id, eintrag["runde"] - 1 if art == "einwand" and eintrag["status"] == "zurueck" else eintrag["runde"], art, kriterium, beleg, text, int(sicherheit), wer["id"], kern.jetzt_iso()),
        )
        meinungen = db.execute("SELECT COUNT(*) FROM befunde WHERE eintrag = ? AND art = 'meinung'", (eintrag_id,)).fetchone()[0]
        offen = _einwaende_offen(db, eintrag)
        kern.nachweis("backlog.befund", {"id": kennung, "eintrag": eintrag_id, "art": art, "kriterium": kriterium, "sicherheit": sicherheit}, db=db)
        if feature is not None:
            _nacharbeit_melden(db, m, wer["id"], feature, eintrag_id, kennung)
    return {"id": kennung, "art": art, "stoppt": art == "einwand", "einwaende_offen": offen, "meinungen": meinungen,
            **({"nacharbeit": feature["id"]} if feature is not None else {})}


# --- S-443 (Z-38 A-k4, Träger k4-Nacharbeit): Einwand nach der Abnahme einer Story ---------------------------------------------------------------------------
# Keine eigene Tabelle und keine neue Eintragsebene: Die offene Nacharbeit eines Features sind die offenen Einwände der laufenden Runde an seinen abgenommenen
# Stories. Eine Abnahme verlangt, dass keiner offen ist (`_kein_einwand`), also entstanden sie alle danach. Je Feature gibt es so höchstens eine.
# Checked by: tests/test_arbeitsplatz.py::K4Nacharbeit.
def nacharbeit_offen(db, feature_id):
    """Die Einwände der offenen Nacharbeit eines Features, alt zuerst; leer heißt keine."""
    return kern.zeilen(db.execute(
        """SELECT b.id, b.eintrag AS story, b.kriterium, b.beleg, b.text, b.agent, b.ts FROM befunde b JOIN eintraege e ON e.id = b.eintrag
           WHERE e.parent = ? AND e.ebene = 'story' AND e.status = 'abgenommen' AND b.art = 'einwand' AND b.geschlossen IS NULL AND b.runde = e.runde
           ORDER BY b.ts, b.rowid""", (feature_id,)))


def _abgenommen_nach(story_id, befunde):
    """Wurde die Story echt nach jedem dieser Einwände abgenommen? Die Reihenfolge kommt aus der Nachweiskette (`seq`): `pruefungen` trägt eine Abnahme nur mit
    Abnahmenotiz, und die Zeitstempel zählen nur Sekunden. Fehlt eine der Zeilen, gilt nein."""
    abnahme, einwaende = 0, {}
    for e in kern.nachweise_lesen():
        if e.get("ergebnis") != "DECIDED":
            continue
        kennung = (e.get("daten") or {}).get("id")
        if e.get("art") in ("backlog.abnehmen", "backlog.buendel_schliessen") and kennung == story_id:  # S-1728: auch über ein Bündel
            abnahme = e["seq"]
        elif e.get("art") == "backlog.befund" and kennung in befunde:
            einwaende[kennung] = e["seq"]
    return len(einwaende) == len(befunde) and abnahme > max(einwaende.values())


def rueckgabe_etappenlauf(db, m, eintrag, lauf, suite, commit):
    """S-473 (A-k24 Teil 5): Die Plattform gibt die abgenommene Story zurück, die den roten Etappenlauf verursacht. `abgenommen` hat keinen Ausgang: Es entsteht
    eine Zeile in `rueckgaben` und ein Einwand, also die Nacharbeit am Feature. Ist das Feature schon abgenommen,
    nimmt es keine Nacharbeit an, und den Einwand könnte niemand schließen: dann Rückgabezeile und Meldung; den Weg öffnet `etappenlauf._ausgenommen`."""
    story = eintrag["id"]
    schluessel = (sorted(_kriterien_aktuell(db, story), key=lambda k: k["pruefart"] not in prueflauf.MECHANISCH) or [{"schluessel": ""}])[0]["schluessel"]
    text = f"Etappenlauf {lauf}: {suite} ist ab Commit {commit[:12]} rot, davor grün (Bisektion)."
    ergebnisse.rueckgabe_schreiben(db, story, eintrag["runde"], "prueflauf", "takt", kriterium=schluessel, grund=text, ursache="bau")
    feature = _eintrag(db, eintrag["parent"])
    if feature["status"] != "bereit":
        po = ((m["units"].get(feature["einheit"]) or {}).get("tandem") or {}).get("po_agent")
        an = po if po and po in m["agents"] and m["agents"][po].get("status") != "archiviert" else kern.STAB_AGENT
        bus.systemnachricht(db, "takt", an, bus.meldung_code(an), feature["id"],
                            f"{text} Verursacherin ist {story}, ihr Feature {feature['id']} ist schon abgenommen. Es wird nicht zusammengeführt; bestelle beim "
                            "T-PO die Nacharbeit als neue Story unter einem Feature dieser Planung, das noch bereit ist (sonst einer anderen Planung).",
                            decke="auto")
        return ""
    kennung = kern.neue_id(db, "BF")
    db.execute("INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts) VALUES (?, ?, ?, 'einwand', ?, ?, ?, 0, 'takt', ?)",
               (kennung, story, eintrag["runde"], schluessel, lauf, text, kern.jetzt_iso()))
    kern.nachweis("backlog.befund", {"id": kennung, "eintrag": story, "art": "einwand", "kriterium": schluessel, "sicherheit": False, "etappenlauf": lauf},
                  akteur="takt", db=db)
    _nacharbeit_melden(db, m, "takt", feature, story, kennung)
    return kennung


def _nacharbeit_melden(db, m, von, feature, story, befund_id):
    po = ((m["units"].get(feature["einheit"]) or {}).get("tandem") or {}).get("po_agent")
    an = po if po and po in m["agents"] and m["agents"][po].get("status") != "archiviert" else "stabs-agent"
    if an == von:
        return
    text = (f"Einwand {befund_id} an der abgenommenen Story {story}: Feature {feature['id']} hat eine offene Nacharbeit und ist bis zur Erledigung nicht "
            f"abnehmbar. Lies {feature['id']} mit `lesen` (nacharbeit), bestelle beim T-PO eine Story und nenne sie nach ihrer Abnahme mit "
            "`nacharbeit_erledigen`.")
    bus.systemnachricht(db, von, an, bus.meldung_code(an), feature["id"], text, decke="auto")


@kern.werkzeug("Nur E-PO der Einheit: die offene Nacharbeit eines Features erledigen (Einwände an abgenommenen Stories, `lesen` unter nacharbeit). `story_id` ist "
               "eine Story desselben Features, die nach dem letzten dieser Einwände abgenommen wurde und selbst keinen davon trägt. Schließt alle Einwände der "
               "Nacharbeit; bis dahin verweigert die Feature-Abnahme nacharbeit_offen. Einen anderen Weg gibt es nicht.")
def nacharbeit_erledigen(feature_id: str, story_id: str):
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        feature = _eintrag(db, feature_id)
        if feature["ebene"] != "feature":
            raise kern.Verweigert("kein_feature", ebene=feature["ebene"])
        if kern.einheit_des_po(wer["id"], m) != feature["einheit"]:
            raise kern.Verweigert("nur_einheiten_po")
        offen = nacharbeit_offen(db, feature_id)
        if not offen:
            raise kern.Verweigert("keine_nacharbeit", id=feature_id)
        story = _eintrag(db, story_id)
        if story["ebene"] != "story" or story["parent"] != feature_id:
            raise kern.Verweigert("story_nicht_im_feature", story=story_id)
        if story["status"] != "abgenommen":
            raise kern.Verweigert("status_falsch", status=story["status"])
        if story_id in {e["story"] for e in offen}:
            raise kern.Verweigert("story_mit_einwand", story=story_id)
        befunde = [e["id"] for e in offen]
        if not _abgenommen_nach(story_id, befunde):
            raise kern.Verweigert("nicht_nach_dem_einwand", story=story_id)
        db.executemany("UPDATE befunde SET geschlossen = ? WHERE id = ?", [(story_id, b) for b in befunde])
        kern.nachweis("backlog.nacharbeit_erledigen", {"id": feature_id, "story": story_id, "befunde": befunde}, db=db)
    return {"id": feature_id, "story": story_id, "erledigt": befunde}


@kern.werkzeug("Einträge auflisten, wahlweise je ebene, status, team, einheit, parent.", liest=True)
def liste(ebene: str = "", status: str = "", team: str = "", einheit: str = "", parent: str = ""):
    kern.ich()
    filter_ = {"ebene": ebene, "status": status, "team": team, "einheit": einheit, "parent": parent}
    bedingungen = [f"{spalte} = ?" for spalte, wert in filter_.items() if wert]
    werte = [wert for wert in filter_.values() if wert]
    sql = "SELECT * FROM eintraege" + (f" WHERE {' AND '.join(bedingungen)}" if bedingungen else "") + " ORDER BY erstellt, id"
    with kern.lesen() as db:
        eintraege = kern.zeilen(db.execute(sql, werte))
        for eintrag in eintraege:
            eintrag["einwaende_offen"] = _einwaende_offen(db, eintrag)
    return {"eintraege": eintraege}


# --- O187 (OPL-187): `lesen` kompakt, der Verlauf nur auf Anfrage und seitenweise ------------------------------------------------------------------------
# Lange Stories ergaben über 50 KB, die Antwort landete in einer Datei, die der Agent nicht lesen darf. Ohne `abschnitt` liefert `lesen` die kompakte Sicht
# (`_kompakt`), mit `abschnitt` einen Verlaufsabschnitt seitenweise (`_abschnitt_seite`). Gezählt und zerlegt wird wie in `planung_lesen` (S-825), mit denselben
# Hilfsfunktionen `planung._laenge`, `planung._zerlegen` und `planung._in_seiten`. Den vollen Eintrag wie bis O187 liefert nur `lesen_voll`, kein Werkzeug.
# Checked by: tests/test_o187_lesen_kompakt.py.
ABSCHNITTE = ("kriterien_historie", "kinder", "berichte", "pruefungen", "befunde", "prueflaeufe", "fachreviews", "rueckgaben", "fortsetzungen", "aenderungen",
              "aussenschritte", "messlaeufe", "vorgaengerinnen", "eingriff_abgleich", "kriterium_antraege", "planung_verlauf")
LESEN_HINWEIS = ("Kompakte Sicht. Der Verlauf kommt nur auf Anfrage: `lesen` mit `abschnitt` (ein Name aus `abschnitte`, dort mit der Zahl der Einträge), "
                 "seitenweise mit `seite`, solange `naechste_seite` gesetzt ist. Ein gekürztes Feld trägt `gekuerzt` und nennt den Abschnitt, aus dem es ganz kommt.")
SEITE_HINWEIS = ("Ein Eintrag, der allein über die Grenze käme, steht in Teilen {teil, wert}: `teil` ist sein Pfad ([n] im Abschnitt, .feld, #textN für "
                 "Abschnitte eines langen Textes), die Teile folgen in Reihenfolge. Weiter mit `seite`, solange `naechste_seite` gesetzt ist.")
# Felder der kompakten Sicht, die zu groß werden können, und der Abschnitt, aus dem man sie ganz bekommt. Zuerst werden diese gekürzt, dann jedes andere Feld.
KUERZBAR = {"kriterien": "kriterien_historie", "letzter_bericht": "berichte", "einwaende": "befunde", "letzte_rueckgabe": "rueckgaben"}
AUSZUG_ZEICHEN = 300
RUECKGABE_GRUND_MAX = 1000  # S-1277


def _grund_kurz(grund):
    """S-1277 (OPL-304): Rückgabegrund für `lesen`, ohne Secrets; über RUECKGABE_GRUND_MAX Zeichen gekürzt, mit Hinweis."""
    import sicherung
    text = sicherung.bereinigen(grund or "")
    if len(text) <= RUECKGABE_GRUND_MAX:
        return text
    return f"{text[:RUECKGABE_GRUND_MAX]} … [GEKÜRZT: {len(text)} Zeichen, gezeigt {RUECKGABE_GRUND_MAX}]"


def _eintrag_voll(db, eintrag_id):
    """Der volle Eintrag, genau wie `lesen` bis O187: Kopf, Kriterien und alle Verlaufsabschnitte (ABSCHNITTE). Liest nur."""
    eintrag = dict(_eintrag(db, eintrag_id, adhoc=True))
    eintrag["einwaende_offen"] = _einwaende_offen(db, eintrag)
    if eintrag["ebene"] == "feature":
        eintrag["nacharbeit"] = nacharbeit_offen(db, eintrag_id)  # S-443
    if etappenlauf.vorbehalt(db, eintrag):  # S-473: abgenommen, der Etappenlauf ist noch nicht grün
        eintrag["abnahme_unter_vorbehalt"] = True
    eintrag["kriterien"] = _kriterien_aktuell(db, eintrag_id)
    eintrag["teams"] = [z["team"] for z in db.execute("SELECT team FROM feature_teams WHERE feature = ? ORDER BY team", (eintrag_id,))]
    eintrag["kriterien_historie"] = kern.zeilen(db.execute("SELECT * FROM kriterien WHERE eintrag = ? ORDER BY schluessel, version", (eintrag_id,)))
    eintrag["kinder"] = kern.zeilen(db.execute("SELECT id, ebene, status FROM eintraege WHERE parent = ? ORDER BY id", (eintrag_id,)))
    eintrag["berichte"] = kern.zeilen(db.execute("SELECT * FROM berichte WHERE eintrag = ? ORDER BY ts, id", (eintrag_id,)))
    eintrag["pruefungen"] = kern.zeilen(db.execute("SELECT * FROM pruefungen WHERE eintrag = ? ORDER BY ts, id", (eintrag_id,)))
    eintrag["befunde"] = kern.zeilen(db.execute("SELECT * FROM befunde WHERE eintrag = ? ORDER BY ts, id", (eintrag_id,)))
    eintrag["prueflaeufe"] = kern.zeilen(db.execute("SELECT * FROM prueflaeufe WHERE story = ? ORDER BY rowid", (eintrag_id,)))
    eintrag["fachreviews"] = fachreview.zeilen(db, eintrag_id)
    eintrag["rueckgaben"] = [{**z, "grund": _grund_kurz(z["grund"])} for z in kern.zeilen(db.execute(  # E7-b1: Ursache; S-1277: Grund
        "SELECT id, runde, art, kriterium, automatisch, ursache, von, ts, grund FROM rueckgaben WHERE eintrag = ? ORDER BY rowid", (eintrag_id,)))]
    eintrag["invarianten"] = invarianten.geltende(db, eintrag_id)  # S-536: eigene und geerbte
    eintrag["vererbte_pruefungen"] = [f"{a}:{b}" for a, b in sorted(_vererbte_pruefungen(db, eintrag))]
    eintrag["meinungen"] = sum(1 for b in eintrag["befunde"] if b["art"] == "meinung")
    eintrag["fortsetzungen"] = [{**z, "halt": json.loads(z["halt"]), "marken": json.loads(z["marken"])} for z in kern.zeilen(db.execute(
        """SELECT f.*, e.titel AS entscheidung_titel, e.entscheidung AS entscheidung_text, e.begruendung AS entscheidung_begruendung
           FROM fortsetzungen f LEFT JOIN entscheidungen e ON e.id = f.entscheidung WHERE f.story = ? ORDER BY f.rowid""", (eintrag_id,)))]  # Eintrag 046
    eintrag["verwerfung"] = verwerfungen(db).get(eintrag_id)  # Eintrag 048: auch bei Nachfahren, `eintrag` ist dann der direkt verworfene
    eintrag["aenderungen"] = aenderungen(db, eintrag_id)  # Eintrag 049: Felder, die nach dem Anlegen im Entwurf geändert wurden, mit altem Text
    eintrag["aussenschritte"] = aussen.an_eintrag(db, eintrag_id)  # Eintrag 052: ohne Freitext, den liefert aussenschritt_zeigen
    eintrag["messlaeufe"] = messlauf.an_story(db, eintrag_id)  # Eintrag 054: ohne Ausgabe und Namen, die liefert `messlaeufe` mit `messlauf_id`
    eintrag["vorgaengerinnen"] = planung.vorgaengerinnen(db, eintrag_id)  # 0.13.0, Block 1
    eintrag["eingriff_abgleich"] = eingriff.an_story(db, eintrag_id)  # S-506
    eintrag["kriterium_antraege"] = kern.zeilen(db.execute("SELECT * FROM kriterium_antraege WHERE eintrag = ? ORDER BY rowid", (eintrag_id,)))  # 0.13.0, Block 3
    offen = planung.offen_nach_planung(db, ziel=eintrag_id)  # 0.13.0, Block 7: abgeleitet, kein Status
    eintrag["offen_nach_planung"] = offen[0]["planung"] if offen else None
    eintrag["ausgang"] = (ziel_ausgang.stand(db, eintrag_id, kern.modell()) if offen  # S-611 (G-30): Ausgang mit Frist bei offenem Muss
                          else ziel_ausgang.feature_stand(db, eintrag_id, kern.modell()) if eintrag["ebene"] == "feature" else None)  # S-613 (N-12 Teil 2)
    eintrag["abschlusscode"] = abschlusscode.lesen(db, eintrag_id)  # S-607 (G-61): {code, ts} eines beendeten Ziels, sonst None
    eintrag["planung_verlauf"] = kern.zeilen(db.execute("SELECT planung, grund, mensch, ts FROM planung_ziele_verlauf WHERE ziel = ? ORDER BY ts, planung", (eintrag_id,)))
    return eintrag


@kern.antwortet
def lesen_voll(eintrag_id):
    """O187 (k4): der volle Eintrag wie `lesen` bis O187, für interne Python-Aufrufer, die jeden Verlaufsabschnitt brauchen. Kein Werkzeug, liest nur."""
    kern.ich()
    with kern.lesen() as db:
        return _eintrag_voll(db, eintrag_id)


def _zustaende(zeilen, feld, offen):
    """{Zustand: Anzahl} der offenen Zeilen (`offen`), in der Reihenfolge von `offen`; Zustände ohne Zeile fehlen."""
    zahl = {}
    for z in zeilen:
        if z.get(feld) in offen:
            zahl[z[feld]] = zahl.get(z[feld], 0) + 1
    return {zustand: zahl[zustand] for zustand in offen if zustand in zahl}


def _gekuerzt(name, wert, abschnitt):
    """Die Marke für ein Feld, das die kompakte Sicht nicht ganz trägt: nie still abgeschnitten, mit Länge, Auszug und dem Abschnitt, aus dem es ganz kommt."""
    text = wert if isinstance(wert, str) else json.dumps(wert, ensure_ascii=False, default=str)
    ort = (f"ganz mit `lesen` und abschnitt {abschnitt}" + (" (bei einem Feature an den Stories der Nacharbeit)" if name == "nacharbeit" else "")
           if abschnitt else "in keinem Verlaufsabschnitt; der Auszug zeigt den Anfang")
    return {"gekuerzt": True, "feld": name, "zeichen": len(text), "abschnitt": abschnitt, "auszug": text[:AUSZUG_ZEICHEN],
            "hinweis": f"GEKÜRZT: {name} hat {len(text)} Zeichen und passt nicht in die kompakte Sicht; {ort}."}


def _kompakt(voll):
    """O187 (k1, k3): die kompakte Sicht aus dem vollen Eintrag. Kopf ohne Verlaufsabschnitte, die aktuellen Kriterien, der letzte Bericht, die offenen Einwände
    der laufenden Runde, die letzte Rückgabe, offene Außenschritte und Messläufe nur als Zahl je Zustand und `abschnitte` {Name: Anzahl}. Passt das nicht in
    `planung.SEITE_NUTZ_ZEICHEN` (Zählung wie `planung_lesen`), wird je Durchgang das größte Feld durch eine Marke (`_gekuerzt`) ersetzt, zuerst die Felder aus
    KUERZBAR, dann jedes andere."""
    kompakt = {k: w for k, w in voll.items() if k not in ABSCHNITTE}
    kompakt["letzter_bericht"] = voll["berichte"][-1] if voll["berichte"] else None
    kompakt["einwaende"] = [b for b in voll["befunde"] if b["art"] == "einwand" and b["runde"] == voll["runde"] and b["geschlossen"] is None]
    kompakt["letzte_rueckgabe"] = voll["rueckgaben"][-1] if voll["rueckgaben"] else None
    kompakt["aussenschritte_offen"] = _zustaende(voll["aussenschritte"], "status", aussen.OFFEN)
    kompakt["messlaeufe_offen"] = _zustaende(voll["messlaeufe"], "zustand", messlauf.OFFEN)
    kompakt["abschnitte"] = {name: len(voll[name]) for name in ABSCHNITTE}
    kompakt["hinweis"] = LESEN_HINWEIS
    fest = {"id", "ebene", "status", "abschnitte", "hinweis"}
    for nur_kuerzbar in (True, False):
        while planung._laenge(kompakt) > planung.SEITE_NUTZ_ZEICHEN:
            kandidaten = [(planung._laenge(w), k) for k, w in kompakt.items() if k not in fest and (k in KUERZBAR or not nur_kuerzbar)
                          and not (isinstance(w, dict) and w.get("gekuerzt") is True and w.get("feld") == k) and planung._laenge(w) > 2 * AUSZUG_ZEICHEN + 400]
            if not kandidaten:
                break
            name = max(kandidaten)[1]
            kompakt[name] = _gekuerzt(name, kompakt[name], KUERZBAR.get(name, "befunde" if name == "nacharbeit" else None))
    return kompakt


def _abschnitt_seite(eintrag_id, abschnitt, liste, seite):
    """O187 (k2, k3): eine Seite eines Verlaufsabschnitts. Ein Eintrag passt ganz oder wird wie in `planung_lesen` zerlegt (`planung._zerlegen`, Pfad `[n]`), die
    Seiten bildet `planung._in_seiten`. Ein ganzer Eintrag steht unverändert in `eintraege`, ein Teil als {teil, wert}."""
    stuecke = [s for n, e in enumerate(liste) for s in planung._zerlegen(f"[{n}]", e, planung.SEITE_NUTZ_ZEICHEN)]
    seiten = planung._in_seiten(stuecke, planung.SEITE_NUTZ_ZEICHEN)
    nr = seite or 1
    if nr > len(seiten):
        raise kern.Verweigert("seite_ausserhalb", seite=nr, seiten=len(seiten))
    eintraege = [t["wert"] if re.fullmatch(r"\[\d+\]", t["pfad"]) else {"teil": t["pfad"], "wert": t["wert"]} for t in seiten[nr - 1]]
    return {"eintrag_id": eintrag_id, "abschnitt": abschnitt, "seite": nr, "seiten": len(seiten), "naechste_seite": nr + 1 if nr < len(seiten) else None,
            "eintraege": eintraege, "hinweis": SEITE_HINWEIS}


@kern.werkzeug("Einen Eintrag lesen (O187). Ohne `abschnitt` die kompakte Sicht: alle Felder des Eintrags, `einwaende_offen` (Zahl), `meinungen`, `teams`, "
               "`invarianten`, `vererbte_pruefungen`, `verwerfung` (durch Gruender oder das Sparring, samt Grund), `abnahme_unter_vorbehalt`, bei einem Feature die "
               "offene Nacharbeit (`nacharbeit`), `offen_nach_planung`, `ausgang`, `abschlusscode`, die aktuellen Kriterien (`kriterien`), den letzten Bericht "
               "(`letzter_bericht`), die offenen Einwände der laufenden Runde (`einwaende`), die letzte Rückgabe mit Ursache (`letzte_rueckgabe`), offene "
               "Außenschritte und Messläufe nur als Zahl je Zustand (`aussenschritte_offen`, `messlaeufe_offen`) und `abschnitte` {Name: Anzahl Einträge}. "
               "Der Verlauf kommt nur auf Anfrage: `abschnitt` ist einer von kriterien_historie (Kriterien samt Versionen), kinder, berichte, pruefungen, "
               "befunde, prueflaeufe (Prüfläufe der Plattform mit Ausgabe), fachreviews, rueckgaben, fortsetzungen (Entscheidung des T-PO oder Hinweis von "
               "Gruender), aenderungen (alter und neuer Text), aussenschritte (ohne Text), messlaeufe (ohne Ausgabe), vorgaengerinnen, eingriff_abgleich, "
               "kriterium_antraege (Text, Art und Zustimmungen) und planung_verlauf; Antwort {eintrag_id, abschnitt, seite, seiten, naechste_seite, eintraege}. "
               "`seite` (ab 1, ohne Angabe Seite 1) blättert, solange `naechste_seite` gesetzt ist. Jede Antwort hat höchstens 40.000 Zeichen; ein Eintrag "
               "darüber kommt in Teilen {teil, wert}, ein zu großes Feld der kompakten Sicht gekürzt mit der Marke `gekuerzt` und dem Abschnitt, aus dem es ganz "
               "kommt. Unbekannter Abschnitt: abschnitt_unbekannt; ungültige Seite: seite_ungueltig; Seite zu groß: seite_ausserhalb.", liest=True)
def lesen(eintrag_id: str, abschnitt: str = "", seite: int = 0):
    kern.ich()
    if not isinstance(abschnitt, str) or (abschnitt and abschnitt not in ABSCHNITTE):
        raise kern.Verweigert("abschnitt_unbekannt", abschnitt=str(abschnitt)[:64], erlaubt=list(ABSCHNITTE))
    if isinstance(seite, bool) or not isinstance(seite, int) or seite < 0 or (seite and not abschnitt):
        raise kern.Verweigert("seite_ungueltig", erwartet="0 oder eine Zahl ab 1, nur mit abschnitt")
    with kern.lesen() as db:
        voll = _eintrag_voll(db, eintrag_id)
    if not abschnitt:
        return _kompakt(voll)
    return _abschnitt_seite(eintrag_id, abschnitt, voll[abschnitt], seite)


# --- 0.13.0, Block 3 (Lücke d): ein gesperrtes Kriterium ändern, nur über einen Antrag -----------------------------------------------------------------------

def _antrag(db, antrag_id):
    zeile = db.execute("SELECT * FROM kriterium_antraege WHERE id = ?", (antrag_id,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("antrag_unbekannt", id=antrag_id)
    return zeile


# Prüfung zu 0.13.0 (R4-6): Wörter, mit denen ein Zusatz das alte Kriterium aufweicht statt es zu schärfen (Disjunktion, Ausnahme, Ersatz), im gefalteten Text
# (`zustimmung._gefaltet`: ö wird o, ß wird ss, ohne Akzente und unsichtbare Formatzeichen, casefold). Ganze Wörter; alternativ, ausnahm, statt und except als
# Stamm (alternativ, Ausnahmen, stattdessen, anstatt, exception). Lieber eine Weigerung zu viel: Dann entscheidet Gruender über ersetzen.
# Nachprüfung zu 0.13.0 (N-3): dazu Verneinung (nicht, kein, nie, not, no), Bedingung (sofern, falls, wenn, soweit, nur, wo, if, when, where, unless), Toleranz
# und Unschärfe (höchstens, maximal, mindestens, bis zu, bis auf, abgesehen, toleriert, etwa, at most, at least), Empfehlung und Kann (optional, möglichst,
# empfohlen, ggf., gegebenenfalls, darf, kann, soll, should, may) und Absprache. Gefaltet geschrieben (hochstens, moglich, ggf ohne Punkt). Nicht auf der
# Liste: „ohne“ (schärft meist: „auch ohne Vorwissen“), „auch“, „und“. *Abgeleitet*, die Liste entscheidet Gruender; im Zweifel ersetzen, falsch positiv ist sicher.
# Wiederholung an 34c42eb (W-4): dazu Ausnahme, Genügen, Erlaubnis und Geltungsbereich (ausgenommen, genügt, zulässig, erlaubt, ignoriert, akzeptabel,
# okay, gilt, übersprungen; excluded, allowed, enough, applies, skip). Bleibt eine Wortliste; Schärfen als eigenes Teilkriterium ist Thema der Retro (OFFEN).
AUFWEICHEN = re.compile(
    r"(?<![^\W\d_])(?:oder|bzw|alternativ\w*|ausnahm\w*|ausser|es\s+sei\s+denn|(?:an)?statt\w*|ersatzweise|or|unless|except\w*"
    r"|nicht|nichts|kein\w*|nie|niemals|weder|sofern|falls|wenn|soweit|solange|sobald|insofern|insoweit|vorausgesetzt|vorbehalt\w*|bedingt|nur|lediglich|wo"
    r"|hochstens|maximal|max|mindestens|bis\s+zu|bis\s+auf|abgesehen|toler\w*|etwa|circa|ca|ungefahr|naherungsweise|weitgehend|grossteils|uberwiegend"
    r"|meist\w*|typisch\w*|durchschnitt\w*|mittel|median|(?:an)?sonst\w*|optional\w*|moglich\w*|empfohl\w*|empfehl\w*|ggf|gegebenenfalls|eventuell|evtl"
    r"|vielleicht|notfalls|bevorzugt|ideal\w*|wunschenswert|freiwillig|kann|konnen|darf|durfen|soll\w*|(?:ab|ruck)sprache\w*"
    r"|not|no|never|none|neither|if|when\w*|where\w*|provided|as\s+long\s+as|only|at\s+most|at\s+least|up\s+to|otherwise|else|approx\w*|about|around"
    r"|roughly|mostly|usually|typically|average|may|might|can|could|should|ideally|preferably|tolerat\w*"
    r"|ausgenommen|ausgeklammert|exklusiv\w*|genug\w*|reicht|zulassig\w*|erlaubt\w*|ignorier\w*|akzeptab\w*|okay|ok|gilt|gelten|ubersprung\w*|vernachlassig\w*"
    r"|excluded|exclud\w*|ignor\w*|acceptable|allowed|permitted|sufficient|enough|fine|skip\w*|applies|apply)(?![^\W\d_])")


def _angehaengt(zusatz):
    """Nachprüfung zu 0.13.0 (N-3): Steht der Zusatz als eigener Teil hinter dem alten Wortlaut? Er beginnt mit Leerraum oder mit `,`, `;`, `:` oder `.` und
    Leerraum, und gleich danach steht keine Ziffer. Sonst setzte er ein Wort oder eine Zahl des alten Textes fort („unter 200“ → „unter 2000 ms“, „unter 200,5“,
    „unter 200 000“, „grün“ → „grünlich“)."""
    rest = zusatz[1:] if zusatz[:1] in (",", ";", ":", ".") else zusatz
    danach = rest.lstrip()
    return len(danach) < len(rest) and not danach[:1].isdigit()


def _zusatz_weicht_auf(alt, neu):
    """Prüfung zu 0.13.0 (R4-6): Enthält, was die neue Fassung über den alten Text hinaus sagt, eine Disjunktion oder Ausnahme? Dann ist es kein Schärfen. Ein
    Buchstabe außerhalb von ASCII nach der Faltung zählt im Zweifel auch (wie `aussen._grenzwort`).
    Nachprüfung zu 0.13.0 (N-3): Schärfen heißt Anhängen. Beginnt die neue Fassung nicht mit dem alten Wortlaut (Text davor, etwa „Nicht erforderlich: …“),
    oder setzt der Zusatz den alten Text fort (`_angehaengt`), weicht er auf; ebenso mit einem Wort aus AUFWEICHEN (Verneinung, Bedingung, Toleranz)."""
    import zustimmung  # spät: zustimmung importiert backlog
    if not neu.startswith(alt):
        return True
    rest = neu[len(alt):]
    if rest and not _angehaengt(rest):
        return True
    zusatz = zustimmung._gefaltet(rest, False)
    return bool(AUFWEICHEN.search(zusatz)) or any(ord(z) > 127 and unicodedata.category(z).startswith("L") for z in zusatz)


def _antrag_art(alt, neu):
    """(art, gruende): schaerfen nur, wenn die neue Fassung mit dem alten Text wörtlich beginnt und nur anhängt, der Zusatz nichts aufweicht
    (`_zusatz_weicht_auf`, Prüfung und Nachprüfung zu 0.13.0), die benannte Prüfung bleibt, die Prüfart nach `PRUEFART_RANG` nicht schwächer wird und misst und
    ort bleiben (leer im Bestand: dürfen neu dazukommen). Sonst ersetzen, mit jedem Grund. Text vor dem alten Wortlaut ist `zusatz_weicht_auf`.
    0.15.0, Baustein c (C1): Die Stufe wird nicht schwächer und fällt nicht weg (`stufe_schwaecher`, STUFE_RANG), und eine Messvorschrift bleibt gleich
    (`messung_geaendert`, auch entfernt). Neu dazu bei leerem Bestand ist schärfen, wie misst und ort."""
    gruende = []
    if alt["messbar"] not in neu["messbar"]:
        gruende.append("alter_text_fehlt")
    elif _zusatz_weicht_auf(alt["messbar"], neu["messbar"]):
        gruende.append("zusatz_weicht_auf")
    if alt["pruefung"] and (neu["pruefung"], neu["pruefart"]) != (alt["pruefung"], alt["pruefart"]):
        gruende.append("pruefung_faellt_weg")
    if PRUEFART_RANG[neu["pruefart"]] < PRUEFART_RANG[alt["pruefart"]]:
        gruende.append("pruefart_schwaecher")
    gruende += [f"{feld}_geaendert" for feld in ("misst", "ort") if alt[feld] and neu[feld] != alt[feld]]
    stufe_alt, stufe_neu = alt.get("stufe") or "", neu.get("stufe") or ""  # Fassungen vor Schema 14 kennen beide Felder nicht
    if stufe_alt and (not stufe_neu or STUFE_RANG[stufe_neu] < STUFE_RANG[stufe_alt]):
        gruende.append("stufe_schwaecher")
    if alt.get("messung") and (neu.get("messung") or "") != alt["messung"]:
        gruende.append("messung_geaendert")
    if (alt.get("ausnahme") or "") != (neu.get("ausnahme") or ""):  # S-521: gesetzt, geändert oder weggefallen, nie still
        gruende.append("ausnahme_geaendert")
    if alt.get("messzeitpunkt") and (neu.get("messzeitpunkt") or "") != alt["messzeitpunkt"]:  # S-498: wie die Messvorschrift; neu dazu ist schärfen
        gruende.append("messzeitpunkt_geaendert")
    if (alt.get("werte_von") or "") != (neu.get("werte_von") or ""):  # S-632: ebenso
        gruende.append("werte_von_geaendert")
    return ("ersetzen" if gruende else "schaerfen"), gruende


def kriterium_pruefzellen(db, story):
    """Prüfzellen, die einem Antrag zu dieser Story zugestimmt haben, gleich mit welchem Ausgang. Sie prüfen die Story nicht außen (`vier_augen_kriterium`),
    der Takt weckt sie dafür nicht."""
    return {z["pruefzelle"] for z in db.execute("SELECT pruefzelle FROM kriterium_antraege WHERE eintrag = ? AND pruefzelle != ''", (story,))}


def _pruefzelle_fuer_antrag(db, eintrag, m):
    """Die Prüfzelle, die die Plattform um Zustimmung fragt: die letzte aktive in der Sortierung, die an der Story nicht mitgearbeitet hat. Der Takt gibt die
    Außenprüfung der ersten, die nicht zugestimmt hat. Ohne eine: None."""
    frei = sorted(k for k, a in m["agents"].items() if kern.ist_pruefzelle(a) and a.get("status") != "archiviert" and k not in _autoren(db, eintrag["id"]))
    return frei[-1] if frei else None


def _kriterium_zeile(k):
    return {feld: k[feld] for feld in ("version", "messbar", "pruefart", "pruefung", "misst", "ort", "stufe", "messung", *(f for f in ("ausnahme", "messzeitpunkt", "werte_von") if k[f]))}


# S-507 (Z-39 B-k2, N-5 Teil 1): Antrag auf ein geändertes Kriterium an Ziel oder Feature.
ANTRAG_EBENEN_OBEN = ("feature", "ziel")
ANTRAG_OBEN_ERSATZ = "Erst entscheidet Gruender über die Freigabe Art kriterium (`./firma freigabe erteilen` oder `ablehnen`), dann abnehmen."


def _antrag_status(ebene):
    """Status, in denen ein Kriterium dieser Ebene über einen Antrag änderbar ist. Ziel und Feature nur bereit, ein Epic nie."""
    return KRITERIUM_AENDERBAR if ebene == "story" else ("bereit",) if ebene in ANTRAG_EBENEN_OBEN else ()


def _antrag_oben_darf(wer, eintrag, m):
    """Wer an Ziel oder Feature das Kriterium setzt, darf die Änderung beantragen: Stab am Ziel, E-PO der Einheit am Feature. Ein E-PO oder der Stab an einem
    fremden Eintrag: `bezug_fremd`. Jeder andere stellt Anträge nur an Stories (`nur_story`)."""
    einheit = kern.einheit_des_po(wer["id"], m)
    if eintrag["ebene"] not in ANTRAG_EBENEN_OBEN or not (einheit or kern.ist_stab(wer["id"])):
        raise kern.Verweigert("nur_story", ebene=eintrag["ebene"])
    if not (kern.ist_stab(wer["id"]) if eintrag["ebene"] == "ziel" else einheit and einheit == eintrag["einheit"]):
        raise kern.Verweigert("bezug_fremd", bezug=eintrag["id"], erwartet="ein Feature deiner Einheit" if einheit else "ein Ziel")


def _antrag_eingefroren(db, eintrag):
    """`planung.aenderung_pruefen`, auch am Ziel: In Vorlage und Antrag ändert sich, worüber entschieden wird, nicht."""
    planung.aenderung_pruefen(db, eintrag)
    if eintrag["ebene"] == "ziel":
        p = planung.planung_von(db, eintrag["id"])
        if p is not None and p["status"] in planung.EINGEFROREN:
            raise kern.Verweigert("planung_eingefroren", status=p["status"])


def _antrag_oben_pruefen(db, eintrag, alt, neu):
    """Was ein Antrag an Ziel oder Feature nicht ändern kann, ohne die Planung zurückzusetzen oder ein Tor zu umgehen: eine vererbte Prüfung (die Stories darunter
    trügen sie nicht) und eine Messvorschrift, die nur an der Story zählt. Ein Zitat am Ziel hat der Ersteller gelesen, wie bei der Zielfreigabe."""
    if (alt["pruefart"], alt["pruefung"]) != (neu["pruefart"], neu["pruefung"]) and {alt["pruefart"], neu["pruefart"]} & set(VERERBT):
        raise kern.Verweigert("vererbte_pruefung_geaendert", ersatz="Eine vererbte Prüfung ändert nur eine neue Planung (`./firma planung impuls`).")
    if zaehlung.ist_messlauf_form(neu["messung"]):
        raise kern.Verweigert("messung_nur_story", regel=zaehlung.MESSLAUF_REGEL)
    if eintrag["ebene"] == "ziel" and firmenwissen._quellen(neu["messbar"]):
        firmenwissen.text_pruefen(db, eintrag["id"], eintrag["ersteller"], [neu["messbar"]])


def _antrag_ort(db, antrag):
    """„der Story S-1“, „des Features F-1“ oder „des Ziels Z-1“."""
    ebene = _eintrag(db, antrag["eintrag"])["ebene"]
    return {"feature": "des Features ", "ziel": "des Ziels "}.get(ebene, "der Story ") + antrag["eintrag"]


@kern.werkzeug("Nur T-PO des Teams, nur Story (0.13.0, Block 3): ein gesperrtes Kriterium ändern, mit Grund. Die Plattform ordnet ein: schaerfen, wenn die neue "
               "Fassung mit dem alten Text wörtlich beginnt und nur etwas anhängt (nach Leerraum oder Satzzeichen und Leerraum, ohne Ziffer gleich danach) und der "
               "Zusatz nichts aufweicht: keine Disjunktion, Ausnahme, Verneinung, Bedingung oder Toleranz (etwa oder, bzw, außer, statt, nicht, kein, sofern, falls, "
               "wenn, nur, höchstens, mindestens, möglichst, optional, ggf., nach Absprache, or, unless, except, not, if, at most), die benannte Prüfung bleibt, die Prüfart nicht schwächer wird (urteil < fachreview < zahl < test, linter, "
               "schema) und misst und ort bleiben (oder neu dazukommen). Dann gibt der E-PO der Einheit frei, und eine Prüfzelle widerspricht nicht "
               "(`kriterium_zustimmen`). Alles andere ist ersetzen: Freigabe des E-PO, dann Freigabe Art kriterium bei Gruender. Erst danach steht die neue Version; Prüflauf und Fachreview sind "
               "neu fällig. Nur, solange die Story bereit, gezogen, in Arbeit oder zurück ist, je Schlüssel ein offener Antrag. misst und ort wie bei kriterium_setzen. "
               "0.15.0: stufe und messung wie bei kriterium_setzen; eine schwächere oder entfallende Stufe und eine geänderte oder entfernte Messvorschrift sind ersetzen. "
               "S-521: ausnahme wie bei kriterium_setzen; die neue Fassung nennt sie neu. Gesetzt, geändert oder weggelassen ist sie ersetzen. "
               "S-498: messzeitpunkt wie bei kriterium_setzen; die neue Fassung nennt ihn neu. Geändert oder weggelassen ist er ersetzen. "
               "S-632: werte_von wie ausnahme. "
               "S-507: Im Status bereit auch an einem Feature (E-PO der Einheit) und an einem Ziel (Stab), ohne dass die Planung zurückfällt. Jede solche Änderung "
               "geht gleich als Freigabe Art kriterium an Gruender, der sie nur im eigenen Terminal erteilt oder ablehnt; eine vererbte Prüfung ändert sie nicht. Ein fremder "
               "Eintrag: bezug_fremd. S-554: An einem Ziel mit Zielvorgang (P1) verweigert es p1_fuehrt_plattform; dort ändert sich das Kriterium nur über P1.")
@detail.ohne_zitat
def kriterium_aendern_beantragen(eintrag_id: str, schluessel: str, messbar: str, pruefart: str, grund: str, pruefung: str = "", misst: str = "", ort: str = "",
                                 stufe: str = "", messung: str = "", ausnahme: str = "", messzeitpunkt: str = "", werte_von: str = ""):
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        oben = eintrag["ebene"] != "story"
        if oben:  # S-507
            _antrag_oben_darf(wer, eintrag, m)
        elif not kern.ist_team_po(wer["id"], eintrag["team"], m):
            raise kern.Verweigert("nur_t_po")
        kern.pflicht(grund=grund)
        gruenderbeleg.pruefen(grund, "backlog.kriterium_aendern_beantragen")  # OPL-213
        if eintrag["status"] not in _antrag_status(eintrag["ebene"]):
            raise kern.Verweigert("status_falsch", status=eintrag["status"], erlaubt=list(_antrag_status(eintrag["ebene"])))
        if eintrag["ebene"] == "ziel":  # S-554 (Entscheidung 100): Ein Ziel mit Zielvorgang ändert sein Kriterium nur über P1, vor jedem Schreiben
            import zielphase  # spät, wegen der Ladereihenfolge
            zielphase.kriterium_pruefen(db, eintrag_id)
        if db.execute("SELECT 1 FROM kriterien WHERE eintrag = ? AND schluessel = ? AND gesetzt_von = ?", (eintrag_id, schluessel, invarianten.VON)).fetchone():
            raise kern.Verweigert("kriterium_aus_pfadregel", schluessel=schluessel)  # S-536: Eine vererbte Pfadregel wählt niemand an der Story ab
        # Am Ziel setzt in Phase B und C niemand ein Kriterium (`kriterien_gesperrt`), dort gilt der Antrag auch dann.
        if eintrag["status"] == "bereit" and eintrag["ebene"] != "ziel" and planung.kriterien_offen(db, eintrag):
            raise kern.Verweigert("kriterien_offen", ersatz="kriterium_setzen")
        _antrag_eingefroren(db, eintrag)
        alt = next((k for k in _kriterien_aktuell(db, eintrag_id) if k["schluessel"] == schluessel), None)
        if alt is None:
            raise kern.Verweigert("kriterium_unbekannt", schluessel=schluessel, ersatz="Ein neues Kriterium kommt nur als Prüfauftrag dazu: kriterium_setzen mit pruefart fachreview")
        offen = db.execute("SELECT id FROM kriterium_antraege WHERE eintrag = ? AND schluessel = ? AND status = 'offen'", (eintrag_id, schluessel)).fetchone()
        if offen:
            raise kern.Verweigert("antrag_offen", antrag=offen["id"])
        pruefung, misst, ort, stufe, messung = _kriterium_pruefen(schluessel, messbar, pruefart, pruefung, m, misst, ort, stufe, messung, eintrag["ebene"])
        _zahl_mit_pruefskript(eintrag["ebene"], pruefart, messbar, misst, messung, m)
        neu = {"messbar": messbar, "pruefart": pruefart, "pruefung": pruefung, "misst": misst, "ort": ort, "stufe": stufe, "messung": messung,
               "ausnahme": _ausnahme_pruefen(db, eintrag_id, schluessel, stufe, ausnahme),
               "messzeitpunkt": _messzeitpunkt_pruefen(db, eintrag_id, messbar, messzeitpunkt),
               "werte_von": _werte_von_pruefen(werte_von)}
        if all(neu[feld] == alt[feld] for feld in neu):
            raise kern.Verweigert("kriterium_unveraendert")
        if oben:
            _antrag_oben_pruefen(db, eintrag, alt, neu)
        elif schluessel == "k1":  # S-656: schon der Antrag, nicht erst das Einfügen nach der Zustimmung
            _umfang_pruefen(db, eintrag_id, messbar, m)
        vorhanden = {(k["pruefart"], k["pruefung"]) for k in _kriterien_aktuell(db, eintrag_id) if k["schluessel"] != schluessel
                     and not invarianten.regel_produkt(db, k)} | {(pruefart, pruefung)}
        fehlt = sorted(_vererbte_pruefungen(db, eintrag) - vorhanden)
        if fehlt and not oben:  # Eintrag 040 (M3): auch über einen Antrag verliert eine Story ihre vererbte Prüfung nicht
            raise kern.Verweigert("vererbte_pruefung_fehlt", fehlt=[f"{a}:{b}" for a, b in fehlt])
        art, gruende = _antrag_art(alt, neu)
        kennung = kern.neue_id(db, "KA")
        db.execute("INSERT INTO kriterium_antraege (id, eintrag, schluessel, version_alt, messbar, pruefart, pruefung, misst, ort, grund, art, von, status, ts, "
                   "stufe, messung, ausnahme, messzeitpunkt, werte_von) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'offen', ?, ?, ?, ?, ?, ?)",
                   (kennung, eintrag_id, schluessel, alt["version"], messbar, pruefart, pruefung, misst, ort, grund, art, wer["id"], kern.jetzt_iso(), stufe, messung,
                    neu["ausnahme"], neu["messzeitpunkt"], neu["werte_von"]))
        freigabe_id = _antrag_freigabe(db, _antrag(db, kennung)) if oben else ""  # S-507: Über Ziel und Feature entscheidet nur Gruender
        an = [] if oben else [planung.einheiten(m).get(eintrag["einheit"])]
        if not oben and art == "schaerfen":
            an.append(_pruefzelle_fuer_antrag(db, eintrag, m))
        text = (f"Antrag {kennung}: Der T-PO {wer['id']} will Kriterium {schluessel} der Story {eintrag_id} ändern (Art {art}). Lies ihn mit `lesen` "
                f"({eintrag_id}, abschnitt kriterium_antraege), dann `kriterium_zustimmen` oder `kriterium_ablehnen` mit Grund."
                + (" Der E-PO gibt frei; die Prüfzelle widerspricht oder nicht (ein Veto, kein Freigaberecht). Wer als Prüfzelle nicht widerspricht, prüft die "
                   "Story danach nicht außen." if art == "schaerfen" else
                   " Nach deiner Zustimmung entscheidet Gruender über eine Freigabe der Art kriterium."))
        for empfaenger in [a for a in an if a]:
            bus.systemnachricht(db, "backlog", empfaenger, bus.meldung_code(empfaenger), kennung, text)
        kern.nachweis("backlog.kriterium_aendern_beantragen", {"id": kennung, "eintrag": eintrag_id, "schluessel": schluessel, "version_alt": alt["version"],
                                                               "art": art, "gruende": gruende, "pruefart": pruefart, "pruefung": pruefung, "misst": misst, "ort": ort,
                                                               **({"stufe": stufe} if stufe else {}), **({"messung": messung} if messung else {}),
                                                               **({"ausnahme": neu["ausnahme"], "ausnahme_alt": alt["ausnahme"]}
                                                                  if neu["ausnahme"] or alt["ausnahme"] else {}),
                                                               **({"messzeitpunkt": neu["messzeitpunkt"], "messzeitpunkt_alt": alt["messzeitpunkt"]}
                                                                  if neu["messzeitpunkt"] or alt["messzeitpunkt"] else {}),
                                                               **({"ebene": eintrag["ebene"], "freigabe": freigabe_id} if oben else {}),
                                                               **({"werte_von": neu["werte_von"], "werte_von_alt": alt["werte_von"]}
                                                                  if neu["werte_von"] or alt["werte_von"] else {}),
                                                               "messbar_sha256": _sha256(messbar), "grund_sha256": _sha256(grund)}, db=db)
    if oben:
        return {"id": kennung, "art": art, "gruende": gruende, "status": "offen", "zustimmung": ["gruender"], "freigabe": freigabe_id,
                "erteilbar_durch": ERTEILBAR_DURCH[eintrag["ebene"]]}
    return {"id": kennung, "art": art, "gruende": gruende, "status": "offen", "zustimmung": ["e_po", "pruefzelle"] if art == "schaerfen" else ["e_po", "gruender"],
            "erteilbar_durch": ERTEILBAR_DURCH["story", art]}


# OPL-214 (S-1170, ADR 2026-12-21-123): Wer einen Kriterienantrag erteilen kann, je Ebene (Antwort von `kriterium_aendern_beantragen`, Feld `erteilbar_durch`).
# Feature: Gruender im Terminal oder der Architekt unter Vollmacht nach Zustimmung des E-PO (E16-03, `_oben_erteilung_pruefen`). Ziel: Gruender im Terminal oder der
# Architekt mit Chat-Klausel, die die Antragskennung nennt. Story: Schärfen E-PO und Prüfzelle, Ersetzen Gruender.
ERTEILBAR_DURCH = {"feature": ["gruender", "architekt_vollmacht_nach_epo_zustimmung"], "ziel": ["gruender", "architekt_chat_klausel_mit_antragskennung"],
                   ("story", "schaerfen"): ["e_po", "pruefzelle"], ("story", "ersetzen"): ["gruender"]}

def fassung_einsetzen(db, antrag, m, k6=False):
    """Fügt die neue Fassung des Antrags ein (Kriterium, Ausnahme, werte_von) und liefert ihre Version. S-691: mit `k6` behält sie ihre Träger
    (`_k6_traeger_einsetzen`). Derselbe Weg für die Übernahme (`_antrag_anwenden`) und die Vorschau des Plan-Hashs nach der Änderung
    (`planpruefung.stand_nach_aenderung`), damit beide denselben Plan-Hash ergeben."""
    ebene = _eintrag(db, antrag["eintrag"])["ebene"]
    version = _kriterium_einfuegen(db, antrag["eintrag"], antrag["schluessel"], antrag["messbar"], antrag["pruefart"], antrag["von"], ebene, antrag["pruefung"], m,
                                   antrag["misst"], antrag["ort"], antrag["stufe"], antrag["messung"], antrag["messzeitpunkt"])
    _ausnahme_setzen(db, antrag["eintrag"], antrag["schluessel"], version, antrag["ausnahme"])  # S-521: noch einmal geprüft wie im Antrag
    _werte_von_setzen(db, antrag["eintrag"], antrag["schluessel"], version, antrag["werte_von"])
    if k6:
        _k6_traeger_einsetzen(db, antrag, version)
    return version


def k6_traeger(db, antrag):
    """S-691: die Träger, die die neue Fassung des Antrags haben soll: die mit `kriterium_traegt` genannten (`kriterium_k6_traeger`), sonst die jetzigen."""
    zeile = db.execute("SELECT traeger FROM kriterium_k6_traeger WHERE antrag = ?", (antrag["id"],)).fetchone()
    if zeile is not None:
        return json.loads(zeile["traeger"])
    return [z["traeger"] for z in db.execute("SELECT traeger FROM kriterium_traeger WHERE eintrag = ? AND schluessel = ? ORDER BY traeger",
                                             (antrag["eintrag"], antrag["schluessel"]))]


def _k6_traeger_einsetzen(db, antrag, version):
    """S-691 (Z36-k6): Unter k6 ändert sich `traegt` nur mit dem Antrag. Die neue Fassung trägt `k6_traeger` in den aktuellen Fassungen darüber, und die
    Träger-Zeilen auf das geänderte Kriterium folgen der neuen Fassung."""
    alt = {z["traeger"]: z["von"] for z in db.execute("SELECT traeger, von FROM kriterium_traeger WHERE eintrag = ? AND schluessel = ?",
                                                       (antrag["eintrag"], antrag["schluessel"]))}
    neu = k6_traeger(db, antrag)  # vor dem Löschen: ohne Vormerkung sind es die jetzigen Zeilen
    db.execute("DELETE FROM kriterium_traeger WHERE eintrag = ? AND schluessel = ?", (antrag["eintrag"], antrag["schluessel"]))
    ts = kern.jetzt_iso()
    for traeger in neu:
        oben = zielblick.traeger_lesen(traeger)
        traeger_version = ergebnisse.aktuelle_version(db, *oben) if oben is not None else None
        if traeger_version is None:
            continue
        db.execute("INSERT INTO kriterium_traeger (eintrag, schluessel, version, traeger, traeger_version, von, ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (antrag["eintrag"], antrag["schluessel"], version, traeger, traeger_version, alt.get(traeger, antrag["von"]), ts))
    db.execute("UPDATE kriterium_traeger SET traeger_version = ? WHERE traeger = ?", (version, f"{antrag['eintrag']}:{antrag['schluessel']}"))


def _antrag_anwenden(db, antrag, m, k6=False):
    """Fügt die neue Version ein (nach beiden Zustimmungen oder Gruenders Erteilung) und schließt den Antrag. Prüft noch einmal Status und Version, denn zwischen
    Antrag und Zustimmung kann die Story in die Prüfung gegangen oder das Kriterium nach einem Impuls neu gesetzt worden sein. Liefert die neue Version.
    S-691: mit `k6` bleiben die Träger (`fassung_einsetzen`), auch beim Ersetzen an der Story."""
    eintrag = _eintrag(db, antrag["eintrag"])
    oben = eintrag["ebene"] != "story"
    if eintrag["status"] not in _antrag_status(eintrag["ebene"]):
        raise kern.Verweigert("status_falsch", status=eintrag["status"], erlaubt=list(_antrag_status(eintrag["ebene"])),
                              ersatz="Den Antrag ablehnen und neu stellen, sobald der Eintrag bereit ist" if oben else
                              "Die Story ist schon in der Prüfung: erst zurueckgeben, dann erneut zustimmen")
    _antrag_eingefroren(db, eintrag)  # in Vorlage und Antrag einer Planung eingefroren, wie kriterium_setzen
    aktuell = db.execute("SELECT MAX(version) FROM kriterien WHERE eintrag = ? AND schluessel = ?", (antrag["eintrag"], antrag["schluessel"])).fetchone()[0]
    if aktuell != antrag["version_alt"]:
        raise kern.Verweigert("kriterium_geaendert", version=aktuell, version_alt=antrag["version_alt"], ersatz="neuer Antrag auf die aktuelle Version")
    version = fassung_einsetzen(db, antrag, m, k6)
    planung.messbefehl_festhalten(db, antrag["eintrag"], next(k for k in _kriterien_aktuell(db, antrag["eintrag"]) if k["schluessel"] == antrag["schluessel"]), m)  # S-531
    if not oben and _vererbte_fehlen(db, eintrag):
        raise kern.Verweigert("vererbte_pruefung_fehlt", fehlt=[f"{a}:{b}" for a, b in _vererbte_fehlen(db, eintrag)])
    db.execute("UPDATE kriterium_antraege SET status = 'angenommen', version_neu = ?, ablehnung = '', entschieden = ? WHERE id = ?",
               (version, kern.jetzt_iso(), antrag["id"]))
    if oben:
        # S-507: Die Planung fällt nicht zurück: Status und Stories bleiben. Auch die Träger-Zeilen bleiben, sonst entfiele das Tor der Feature-Abnahme;
        # `traeger_veraltet` zeigt sie, `kriterium_traegt` frischt sie auf. Nur wenn ein Impuls das Feature seit dem Antrag nach Phase B gebracht hat, fällt die
        # Marke seiner Einheit wie bei `kriterium_setzen`; nach der Planfreigabe und am Ziel ändert `geaendert` nichts.
        planung.geaendert(db, eintrag)
        p = planung.planung_von(db, eintrag["id"])
        stand = ("In Phase B meldet die Einheit danach neu fertig." if eintrag["ebene"] == "feature" and p is not None and p["status"] == "einheiten"
                 else "Die Planung bleibt, wie sie ist.")
        bus.systemnachricht(db, "backlog", antrag["von"], bus.meldung_code(antrag["von"]), antrag["id"],
                            f"Antrag {antrag['id']} angenommen: Kriterium {antrag['schluessel']} {_antrag_ort(db, antrag)} hat jetzt Version {version}. {stand} "
                            "Träger auf oder von der alten Fassung sind veraltet, `kriterium_traegt` frischt sie auf.")
        return version
    if antrag["art"] == "ersetzen" and not k6:  # 0.16.6, OPL-51 (Befund 9): Die neue Fassung ersetzt die alte; was sie trug, nennt der T-PO neu (`kriterium_traegt`).
        db.execute("DELETE FROM kriterium_traeger WHERE eintrag = ? AND schluessel = ?", (antrag["eintrag"], antrag["schluessel"]))
    planung.geaendert(db, eintrag)
    bus.systemnachricht(db, "backlog", antrag["von"], bus.meldung_code(antrag["von"]), antrag["id"],
                        f"Antrag {antrag['id']} angenommen: Kriterium {antrag['schluessel']} der Story {antrag['eintrag']} hat jetzt Version {version}. "
                        "Prüflauf und Fachreview sind dafür neu fällig.")
    return version


def _antrag_freigabe(db, antrag, verb="ersetzen"):
    """Art ersetzen nach der Zustimmung des E-PO: Freigabe Art kriterium bei Gruender (erteilen nur Gruender). Antragsteller ist der T-PO; er erfährt die Entscheidung.
    S-507: ebenso jeder Antrag an Ziel oder Feature, gleich beim Stellen; Antragsteller ist dann der Stab oder der E-PO.
    S-691: unter k6 auch schärfen (`verb`); erteilt dann der Architekt mit Prüfbericht (`planpruefung.k6_erteilung_pruefen`), ist diese Freigabe erledigt."""
    import freigabe  # freigabe importiert backlog
    alt = db.execute("SELECT * FROM kriterien WHERE eintrag = ? AND schluessel = ? AND version = ?",
                     (antrag["eintrag"], antrag["schluessel"], antrag["version_alt"])).fetchone()
    gegenstand = {"antrag": antrag["id"], "eintrag": antrag["eintrag"], "schluessel": antrag["schluessel"], "grund": antrag["grund"], "alt": _kriterium_zeile(alt),
                  "neu": {**{feld: antrag[feld] for feld in ("messbar", "pruefart", "pruefung", "misst", "ort", "stufe", "messung")},
                          **{f: antrag[f] for f in ("ausnahme", "messzeitpunkt", "werte_von") if antrag[f]}}}
    ebene = _eintrag(db, antrag["eintrag"])["ebene"]
    if ebene != "story":  # S-507: Gruender sieht, dass es nicht eine Story trifft
        gegenstand |= {"ebene": ebene, "art": antrag["art"]}
    zustimmung = f", Zustimmung des E-PO {antrag['e_po']}" if ebene == "story" else ""
    kennung = freigabe.antrag_einfuegen(
        db, "kriterium", gegenstand, f"Kriterium {antrag['schluessel']} {_antrag_ort(db, antrag)} {verb} (Antrag {antrag['id']})", antrag["grund"],
        "Die Abnahme misst danach gegen die neue Fassung; Prüflauf und Fachreview werden neu fällig.", "Ein neuer Antrag mit der alten Fassung (ersetzen).",
        f"kriterium_antraege {antrag['id']}{zustimmung}", antrag["von"])
    db.execute("UPDATE kriterium_antraege SET freigabe = ? WHERE id = ?", (kennung, antrag["id"]))
    return kennung


@kern.werkzeug("Einem Antrag auf ein geändertes Kriterium zustimmen (0.13.0, Block 3): Der E-PO der Einheit der Story gibt frei (wirkung freigabe). Eine Prüfzelle "
               "hat bei Art schaerfen nur ein Veto (Prüfung zu 0.13.0, Mandat der Prüfzelle): Mit diesem Werkzeug erklärt sie, dass sie nicht widerspricht "
               "(wirkung kein_widerspruch), mit `kriterium_ablehnen` widerspricht sie; das gibt nichts frei. Wer als Prüfzelle nicht widerspricht, prüft diese Story "
               "danach nie außen (vier_augen_kriterium). Schärfen: Liegen die Freigabe des E-PO und kein Widerspruch vor, fügt die Plattform die neue Version ein. "
               "Ersetzen: nach der Freigabe des E-PO geht eine Freigabe Art kriterium an Gruender, erst seine Erteilung fügt ein.")
def kriterium_zustimmen(antrag_id: str):
    import planpruefung  # spät: planpruefung liest backlog
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        antrag = _antrag(db, antrag_id)
        eintrag = _eintrag(db, antrag["eintrag"])
        e_po = bool(eintrag["einheit"]) and kern.einheit_des_po(wer["id"], m) == eintrag["einheit"]
        if not e_po and not kern.ist_pruefzelle(wer):
            raise kern.Verweigert("nur_e_po_oder_pruefzelle")
        if antrag["status"] != "offen":
            raise kern.Verweigert("antrag_entschieden", status=antrag["status"])
        rolle = "e_po" if e_po else "pruefzelle"
        # S-691: Unter k6 erteilt der Architekt mit Zustimmung des E-PO, auch an Ziel und Feature, wo die Freigabe schon beim Antrag entsteht.
        k6 = planpruefung.k6_planung(db, antrag["eintrag"]) is not None
        # OPL-214 (S-1170): Der E-PO stimmt einem Antrag auf ein Feature-Kriterium seiner Einheit zu; die Zustimmung steht in der Kette und ist Bedingung der
        # Erteilung unter Vollmacht (`_oben_erteilung_pruefen`). Ziel-Kriterien bleiben bei Gruender (liegt_bei_gruender).
        feature_zustimmung = eintrag["ebene"] == "feature" and rolle == "e_po"
        if antrag["freigabe"] and not (k6 and rolle == "e_po" and not antrag["e_po"]) and not feature_zustimmung:
            raise kern.Verweigert("liegt_bei_gruender", freigabe=antrag["freigabe"])
        # OPL-214: Einen Feature-Antrag stellt nur der E-PO der Einheit; seine Zustimmung ist ein eigener Schritt in der Kette und die Bedingung der Erteilung
        # unter Vollmacht. Darum gilt `antragsteller_stimmt_nicht_zu` dort nicht (außer unter k6, wo die Prüfung des Architekten die zweite Stimme ist).
        if wer["id"] == antrag["von"] and not (feature_zustimmung and not k6):  # S-691 (Nachbesserung, Befund 2): sonst wäre die Bedingung „Zustimmung E-PO“ am eigenen Feature-Antrag leer
            raise kern.Verweigert("antragsteller_stimmt_nicht_zu", antrag=antrag_id, von=antrag["von"],
                                  ersatz="Die Zustimmung gibt ein anderer als der Antragsteller; sonst entscheidet Gruender im eigenen Terminal über die Freigabe.")
        if rolle == "pruefzelle" and antrag["art"] != "schaerfen":
            raise kern.Verweigert("pruefzelle_nur_bei_schaerfen", art=antrag["art"], ersatz="Über ersetzen entscheidet Gruender (Freigabe Art kriterium) nach dem E-PO")
        if antrag[rolle]:
            raise kern.Verweigert("bereits_zugestimmt", rolle=rolle, von=antrag[rolle])
        if eintrag["status"] not in KRITERIUM_AENDERBAR:
            raise kern.Verweigert("status_falsch", status=eintrag["status"], erlaubt=list(KRITERIUM_AENDERBAR))
        if rolle == "pruefzelle" and wer["id"] in _autoren(db, eintrag["id"]):
            raise kern.Verweigert("ersteller_prueft_nicht")
        db.execute(f"UPDATE kriterium_antraege SET {rolle} = ?, {rolle}_ts = ? WHERE id = ?", (wer["id"], kern.jetzt_iso(), antrag_id))
        antrag = _antrag(db, antrag_id)
        daten = {"id": antrag_id, "rolle": rolle, "status": "offen"}
        if k6:  # S-691: keine Übernahme ohne den Architekten; die Zustimmung des E-PO steht mit Plan-Hash vorher und nachher in der Kette
            if rolle == "e_po":
                if not antrag["freigabe"]:
                    daten["freigabe"] = _antrag_freigabe(db, antrag, "schärfen" if antrag["art"] == "schaerfen" else "ersetzen")
                daten.update(k6=True, **planpruefung.plan_hashes(db, antrag, m))
        elif feature_zustimmung:  # OPL-214: nichts wird eingefügt; die Freigabe liegt seit dem Antrag vor, erteilt wird sie nach `_oben_erteilung_pruefen`
            daten["freigabe"] = antrag["freigabe"]
        elif antrag["art"] == "schaerfen" and antrag["e_po"] and antrag["pruefzelle"]:
            daten.update(status="angenommen", version=_antrag_anwenden(db, antrag, m))
            if rolle == "pruefzelle":  # Prüfung zu 0.13.0 (R4-7): Die Freigabe ist die des E-PO; die Prüfzelle hat nur nicht widersprochen
                daten["freigabe_von"] = antrag["e_po"]
        elif antrag["art"] == "ersetzen":
            daten["freigabe"] = _antrag_freigabe(db, antrag)
        kern.nachweis("backlog.kriterium_zustimmen", daten, db=db)
    wartet = [r for r in ("e_po", "pruefzelle") if not antrag[r]] if antrag["art"] == "schaerfen" and daten["status"] == "offen" else []
    if k6:  # S-691: Es fehlt nur noch die Erteilung durch den Architekten mit Prüfbericht, oder die Zustimmung des E-PO
        wartet = ["architekt"] if antrag["e_po"] else ["e_po"]
    elif feature_zustimmung:  # OPL-214: es fehlt nur noch die Erteilung der Freigabe (Gruender oder der Architekt unter Vollmacht)
        wartet = ["erteilung"]
    return {**daten, "art": antrag["art"], "wirkung": "freigabe" if rolle == "e_po" else "kein_widerspruch", **({"wartet_auf": wartet} if wartet else {})}


@kern.werkzeug("Einen offenen Antrag auf ein geändertes Kriterium ablehnen, mit Grund (0.13.0, Block 3): der E-PO der Einheit, eine Prüfzelle (bei schaerfen) "
               "oder der T-PO, der ihn gestellt hat (zurückziehen). Liegt er als Freigabe bei Gruender, entscheidet Gruender.")
@detail.ohne_zitat
def kriterium_ablehnen(antrag_id: str, grund: str):
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        antrag = _antrag(db, antrag_id)
        eintrag = _eintrag(db, antrag["eintrag"])
        darf = (bool(eintrag["einheit"]) and kern.einheit_des_po(wer["id"], m) == eintrag["einheit"] or wer["id"] == antrag["von"]
                or (kern.ist_pruefzelle(wer) and antrag["art"] == "schaerfen"))
        if not darf:
            raise kern.Verweigert("nur_beteiligte")
        kern.pflicht(grund=grund)
        if antrag["status"] != "offen":
            raise kern.Verweigert("antrag_entschieden", status=antrag["status"])
        if antrag["freigabe"]:
            raise kern.Verweigert("liegt_bei_gruender", freigabe=antrag["freigabe"])
        _antrag_schliessen(db, antrag, grund)
        if wer["id"] != antrag["von"]:
            bus.systemnachricht(db, "backlog", antrag["von"], bus.meldung_code(antrag["von"]), antrag_id,
                                f"Antrag {antrag_id} zu Kriterium {antrag['schluessel']} der Story {antrag['eintrag']} abgelehnt von {wer['id']}: {grund}")
        kern.nachweis("backlog.kriterium_ablehnen", {"id": antrag_id, "grund_sha256": _sha256(grund), "zurueckgezogen": wer["id"] == antrag["von"]}, db=db)
    return {"id": antrag_id, "status": "abgelehnt"}


def _antrag_schliessen(db, antrag, grund):
    db.execute("UPDATE kriterium_antraege SET status = 'abgelehnt', ablehnung = ?, entschieden = ? WHERE id = ?", (grund, kern.jetzt_iso(), antrag["id"]))


def kriterium_freigabe_wirken(db, freigabe_id, antrag_id):
    """Für `freigabe._wirken` (Art kriterium): Gruender erteilt. Der Antrag muss zu dieser Freigabe gehören und offen sein, oder vom Sparring über dieselbe
    Freigabe abgelehnt (N14: Gruender entscheidet danach anders). Liefert, was die Freigabe in `vorher` hält.
    S-691 (Z36-k6): Auf dem Weg des Architekten bei Schalter an (`planpruefung.k6_weg`) gelten statt der Bindung von Ziel und Feature an Gruender die Bedingungen
    von `planpruefung.k6_erteilung_pruefen`; danach schreibt die Plattform die Planfreigabe fort (`k6` in `vorher`). Gilt k6 für den Eintrag, bleiben auch auf
    jedem anderen Weg die Träger an der neuen Fassung.
    S-692 (R-35, k6-Zwischen): Liegt der Antrag im Bereich der Zwischenfreigabe (`planpruefung.zwischen_bereich`: Schalter an, Story, Ziel freigegeben), trägt
    `vorher` `zwischenfreigabe` (architekt auf dem Weg k6, gruender im Terminal); ohne Weg k6 verweigert `planpruefung.zwischen_erteilung_pruefen` den Architekten
    und die Stab-Sitzung."""
    import planpruefung  # spät: planpruefung liest backlog
    antrag = _antrag(db, antrag_id)
    if antrag["freigabe"] != freigabe_id or antrag["status"] == "angenommen":
        raise kern.Verweigert("antrag_passt_nicht", antrag=antrag_id, status=antrag["status"], freigabe=antrag["freigabe"])
    ebene, weg = _eintrag(db, antrag["eintrag"])["ebene"], kern.entscheidungsweg()
    if ebene == "ziel":  # S-554 (Entscheidung 100): auch ein schon gestellter Antrag wirkt an einem Ziel mit Zielvorgang nicht; ablehnen geht
        import zielphase  # spät, wegen der Ladereihenfolge
        zielphase.kriterium_pruefen(db, antrag["eintrag"])
    m = kern.modell()
    if planpruefung.k6_weg(db, antrag) is not None:
        zwischen = {"zwischenfreigabe": "architekt"} if planpruefung.zwischen_bereich(db, antrag) else {}
        k6 = planpruefung.k6_erteilung_pruefen(db, antrag, m)
        version = _antrag_anwenden(db, antrag, m, k6=True)
        return {"antrag": antrag_id, "version": version, "k6": planpruefung.fortschreiben(db, k6, freigabe_id), **zwischen}
    notweg = planpruefung.zwischen_erteilung_pruefen(db, antrag, weg)
    _oben_erteilung_pruefen(antrag, ebene, weg)  # Weg und Grundlage (Klausel mit sha256, Vollmacht) trägt die Kettenzeile der Erteilung selbst
    return {"antrag": antrag_id, "version": _antrag_anwenden(db, antrag, m, k6=planpruefung.k6_planung(db, antrag["eintrag"]) is not None),
            **({"zwischenfreigabe": notweg} if notweg else {})}


def _antragskennung_in(klausel, kennung):
    """OPL-214: Nennt die Klausel die Antragskennung wörtlich (ganze Kennung, nicht als Teil einer längeren wie KA-12 für KA-1)?"""
    return bool(kennung) and re.search(rf"(?<![A-Za-z0-9-]){re.escape(kennung)}(?![A-Za-z0-9])", str(klausel or "")) is not None


def _oben_erteilung_pruefen(antrag, ebene, weg):
    """OPL-214 (S-1170, ADR 2026-12-21-123, löst für die Erteilung `_oben_nur_gruender_terminal` ab): Wer eine Freigabe der Art kriterium an Feature oder Ziel erteilt.
    Story und Terminal des Gründers: wie bisher. Feature: auch der Architekt unter Vollmacht, aber nur nach Zustimmung des E-PO der Einheit
    (`kriterium_zustimmen`, Spalte `e_po`), sonst REFUSED `epo_zustimmung_fehlt`. Ziel: nur der Architekt mit Chat-Klausel, die die Antragskennung wörtlich
    nennt; unter bloßer Vollmacht, mit Dauerauftrag, in der Stab-Sitzung und ohne Kennung REFUSED `nur_gruender_terminal`. Liefert die Grundlage für die Kette."""
    if ebene == "story" or weg == "terminal":
        return None
    if ebene == "feature" and weg == "vollmacht":
        if not (antrag["e_po"] or "").strip():
            raise kern.Verweigert("epo_zustimmung_fehlt", antrag=antrag["id"], ebene=ebene, weg=weg,
                                  ersatz="Der E-PO der Einheit stimmt dem Antrag zuerst zu (kriterium_zustimmen); sonst erteilt Gruender im eigenen Terminal.")
        return {"epo_zustimmung": antrag["e_po"], "ebene": ebene}
    if ebene == "ziel" and weg == "chat" and _antragskennung_in((kern.architekt_auftrag() or {}).get("klausel"), antrag["id"]):
        return {"chat_klausel_antrag": antrag["id"], "ebene": ebene}
    raise kern.Verweigert("nur_gruender_terminal", handlung="freigabe.erteilen", ebene=ebene, weg=weg, ersatz=handlung_weg.ERSATZ)


def _oben_nur_gruender_terminal(handlung, ebene, weg):
    """S-507: An Ziel und Feature entscheidet nur Gruender im eigenen Terminal, auch das Nein; es hebt die Sperre der Abnahme auf. Die Zeile E16-03 wächst nicht um
    sie, weder für den Architekten noch für die Stab-Sitzung."""
    if ebene != "story" and weg != "terminal":
        raise kern.Verweigert("nur_gruender_terminal", handlung=handlung, ebene=ebene, weg=weg, ersatz=handlung_weg.ERSATZ)


def kriterium_freigabe_abgelehnt(db, freigabe_id, antrag_id, grund, mensch):
    """Für `freigabe.ablehnen` (Art kriterium): Der Antrag ist abgelehnt; der Antragsteller erfährt es über die Freigabe (`_beschliessen`). An einer Story lehnt
    auch das Sparring ab, an Ziel und Feature (S-507) nur Gruender im eigenen Terminal; eine Weigerung rollt das Ablehnen zurück."""
    antrag = _antrag(db, antrag_id)
    ebene = _eintrag(db, antrag["eintrag"])["ebene"]
    if ebene != "story" and mensch != "gruender":
        raise kern.Verweigert("nur_gruender", art="kriterium", ebene=ebene)
    _oben_nur_gruender_terminal("freigabe.ablehnen", ebene, kern.entscheidungsweg())
    if antrag["freigabe"] == freigabe_id and antrag["status"] == "offen":
        _antrag_schliessen(db, antrag, grund)


def verwerfungen(db):
    """Eintrag 048: {Kennung: {id, eintrag, grund, mensch, ts}} für jede verworfene Kennung. Die Tabelle ist klein, gesucht wird in Python, ohne json_each."""
    ergebnis = {}
    for zeile in db.execute("SELECT id, eintrag, grund, mensch, betroffen, ts FROM verwerfungen ORDER BY rowid"):
        for kennung in json.loads(zeile["betroffen"]):
            ergebnis[kennung] = {"id": zeile["id"], "eintrag": zeile["eintrag"], "grund": zeile["grund"], "mensch": zeile["mensch"], "ts": zeile["ts"]}
    return ergebnis


# --- S-510 (N-6 Teil 1, G-10): Der T-PO verwirft eine eigene, nie gezogene Story, der E-PO bestätigt ---------------

def _verwerfen_an():
    if not planung.story_verwerfen_an():
        raise kern.Verweigert("story_verwerfen_aus", schluessel=planung.VERWERFEN_SCHLUESSEL, ersatz="Ein Mensch kann die Story verwerfen.")


def _verwerf_antrag(db, antrag_id):
    zeile = db.execute("SELECT * FROM verwerf_antraege WHERE id = ?", (antrag_id,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("antrag_unbekannt", id=antrag_id)
    if zeile["status"] != "offen":
        raise kern.Verweigert("antrag_entschieden", status=zeile["status"])
    return zeile


def _verwerfen_durch_po_pruefen(db, eintrag, ersatz):
    """S-510: Was am Antrag und noch einmal an der Bestätigung gilt, ohne zu schreiben. Nie gezogen heißt Fence 0 im Status entwurf oder bereit. Der Ersatz ist
    eine andere Story derselben Planung, die nicht am Ende ist. VK-18: Wartet noch eine Story auf die verworfene, wird zuerst neu verdrahtet, sonst gälte ihr
    Warten als erfüllt. Offene Anträge und Außenschritte werden vorher geschlossen; hier lehnt sie niemand im Namen eines anderen ab."""
    import ablaufgraph
    if eintrag["ebene"] != "story":
        raise kern.Verweigert("nur_story", ebene=eintrag["ebene"])
    if eintrag["fence"] > 0:
        raise kern.Verweigert("schon_gezogen", ersatz="Eine gezogene Story verwirft nur ein Mensch.")
    if eintrag["status"] not in ("entwurf", "bereit"):
        raise kern.Verweigert("status_falsch", status=eintrag["status"], erlaubt=["entwurf", "bereit"])
    plan = planung.planung_von(db, eintrag["id"])
    if plan is None:
        raise kern.Verweigert("planung_fehlt")
    neu = _eintrag(db, ersatz)
    if neu["id"] == eintrag["id"] or neu["ebene"] != "story":
        raise kern.Verweigert("ersatz_ungueltig", erwartet="eine andere Story derselben Planung")
    if neu["status"] in ENDE:
        raise kern.Verweigert("ersatz_am_ende", status=neu["status"])
    if (planung.planung_von(db, ersatz) or {"id": None})["id"] != plan["id"]:
        raise kern.Verweigert("andere_planung", erwartet="eine andere Story derselben Planung")
    wartend = [z["story"] for z in db.execute("SELECT v.story FROM story_vorgaenger v JOIN eintraege e ON e.id = v.story WHERE v.vorgaengerin = ? "
                                              "AND e.status NOT IN ('abgenommen', 'verworfen') ORDER BY v.story", (eintrag["id"],))]
    kanten = [z["nach"] for z in db.execute("SELECT nach FROM ablauf_kanten WHERE von = ? ORDER BY nach", (ablaufgraph.knoten_id("story", eintrag["id"]),))]
    kanten = [k for k in kanten if not (ablaufgraph.zustand(db, k) or {}).get("erfuellt")]  # Wer am Ende ist, wartet nicht mehr; ein unbekannter Knoten zählt
    if kanten:
        raise kern.Verweigert("nachfolgerin_wartet", stories=wartend, knoten=kanten,
                              ersatz="Eine ausdrückliche Kante (knoten) löst kein Werkzeug: Solange sie wartet, verwirft nur ein Mensch die Story.")
    if wartend:
        raise kern.Verweigert("nachfolgerin_wartet", stories=wartend,
                              ersatz="Zuerst neu verdrahten: Der T-PO der wartenden Story löst die Vorgängerin mit `story_vorgaenger_entfernen` und setzt den Ersatz.")
    _offenes_vor_verwerfen_pruefen(db, eintrag["id"])


def _offenes_vor_verwerfen_pruefen(db, story_id):
    """S-510, auch für den Neuschnitt (S-1670): kein offener Kriterienantrag, kein offener Außenschritt und kein geltendes Go an der Story."""
    antraege = [a["id"] for a in antraege_offen(db, story_id)]
    if antraege:
        raise kern.Verweigert("kriterium_antrag_offen", antraege=antraege)
    schritte = [z["id"] for z in db.execute("SELECT id, bezug, paket, status, go_sha256, go_widerrufen FROM aussenschritte ORDER BY rowid")
                if story_id in (z["bezug"], aussen._paket_story(z["paket"]))
                and (z["status"] in aussen.OFFEN or (z["go_sha256"] and not z["go_widerrufen"]))]
    if schritte:
        raise kern.Verweigert("aussenschritt_offen", aussenschritte=schritte)


@kern.werkzeug(
    "Nur T-PO des Teams der Story, ausgeschaltet bis zur Freigabe: beantragt, eine eigene, nie gezogene Story (Entwurf oder bereit) zu verwerfen. grund und ersatz "
    "Pflicht; ersatz ist eine andere Story derselben Planung, die ihren Inhalt übernimmt. Wartet eine Story auf sie, verdrahtest du zuerst neu. "
    "Verworfen ist sie erst, wenn der E-PO mit `verwerfen_bestaetigen` zustimmt.")
@detail.ohne_zitat
def verwerfen_beantragen(eintrag_id: str, grund: str, ersatz: str):
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        _verwerfen_an()
        eintrag = _eintrag(db, eintrag_id)
        if eintrag["ebene"] != "story":
            raise kern.Verweigert("nur_story", ebene=eintrag["ebene"])
        if not kern.ist_team_po(wer["id"], eintrag["team"], m):
            raise kern.Verweigert("nur_t_po")
        kern.pflicht(grund=grund, ersatz=ersatz)
        e_po = planung.einheiten(m).get(eintrag["einheit"])
        if not e_po:
            raise kern.Verweigert("einheit_ohne_e_po", einheit=eintrag["einheit"])
        _verwerfen_durch_po_pruefen(db, eintrag, ersatz)
        _verwerfen_pruefen(db, wer["id"], eintrag_id)
        offen = db.execute("SELECT id FROM verwerf_antraege WHERE eintrag = ? AND status = 'offen'", (eintrag_id,)).fetchone()
        if offen:
            raise kern.Verweigert("antrag_offen", antrag=offen["id"])
        kennung = kern.neue_id(db, "VA")
        db.execute("INSERT INTO verwerf_antraege (id, eintrag, grund, ersatz, von, status, ts) VALUES (?, ?, ?, ?, ?, 'offen', ?)",
                   (kennung, eintrag_id, grund, ersatz, wer["id"], kern.jetzt_iso()))
        bus.systemnachricht(db, "backlog", e_po, bus.meldung_code(e_po), kennung,
                            f"Antrag {kennung} von {wer['id']}: Story {eintrag_id} verwerfen, Ersatz {ersatz}. Grund (Zitat): „{grund}“. Prüfe, ob der Ersatz den "
                            "Inhalt und die Kriterien trägt, dann `verwerfen_bestaetigen` oder `verwerfen_ablehnen` mit Grund.")
        kern.nachweis("backlog.verwerfen_beantragen", {"id": kennung, "eintrag": eintrag_id, "ersatz": ersatz, "grund_sha256": _sha256(grund)}, db=db)
    return {"id": kennung, "eintrag": eintrag_id, "ersatz": ersatz, "status": "offen", "e_po": e_po}


@kern.werkzeug("Nur E-PO der Einheit: bestätigt den Antrag VA-n eines T-PO, eine nie gezogene Story zu verwerfen. Die Plattform prüft alles erneut und verwirft die Story dann.")
def verwerfen_bestaetigen(antrag_id: str):
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        _verwerfen_an()
        antrag = _verwerf_antrag(db, antrag_id)
        eintrag = _eintrag(db, antrag["eintrag"])
        if kern.einheit_des_po(wer["id"], m) != eintrag["einheit"]:
            raise kern.Verweigert("nur_e_po_der_einheit")
        if wer["id"] == antrag["von"]:
            raise kern.Verweigert("nicht_der_antragsteller")
        _verwerfen_durch_po_pruefen(db, eintrag, antrag["ersatz"])
        pruefung = _verwerfen_pruefen(db, wer["id"], eintrag["id"])
        db.execute("UPDATE verwerf_antraege SET status = 'bestaetigt', entschieden_von = ?, entschieden = ? WHERE id = ?", (wer["id"], kern.jetzt_iso(), antrag_id))
        ergebnis = _verwerfen(db, wer["id"], wer["id"], eintrag["id"], antrag["grund"], m, pruefung=pruefung,
                              bestaetigung={"antrag": antrag_id, "ersatz": antrag["ersatz"], "beantragt_von": antrag["von"]})
    return {"id": antrag_id, "status": "bestaetigt", "verwerfung": ergebnis["id"], "eintrag": eintrag["id"], "ersatz": antrag["ersatz"], "planung": ergebnis["planung"]}


@kern.werkzeug("Nur E-PO der Einheit oder der T-PO, der den Antrag gestellt hat (zurückziehen): lehnt den Antrag VA-n ab, eine Story zu verwerfen; grund Pflicht. Die Story bleibt.")
@detail.ohne_zitat
def verwerfen_ablehnen(antrag_id: str, grund: str):
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        _verwerfen_an()
        antrag = _verwerf_antrag(db, antrag_id)
        eintrag = _eintrag(db, antrag["eintrag"])
        if kern.einheit_des_po(wer["id"], m) != eintrag["einheit"] and wer["id"] != antrag["von"]:
            raise kern.Verweigert("nur_beteiligte")
        kern.pflicht(grund=grund)
        db.execute("UPDATE verwerf_antraege SET status = 'abgelehnt', ablehnung = ?, entschieden_von = ?, entschieden = ? WHERE id = ?",
                   (grund, wer["id"], kern.jetzt_iso(), antrag_id))
        if wer["id"] != antrag["von"]:
            bus.systemnachricht(db, "backlog", antrag["von"], bus.meldung_code(antrag["von"]), antrag_id,
                                f"Antrag {antrag_id}, Story {antrag['eintrag']} zu verwerfen, abgelehnt von {wer['id']}. Grund (Zitat): „{grund}“")
        kern.nachweis("backlog.verwerfen_ablehnen", {"id": antrag_id, "grund_sha256": _sha256(grund), "zurueckgezogen": wer["id"] == antrag["von"]}, db=db)
    return {"id": antrag_id, "status": "abgelehnt"}


# --- S-529 (RN-3): einen Mangel an eine andere Story geben ---

MANGEL_FORM = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")


def _ziel_ueber(db, eintrag):
    """Das Ziel über einer Story oder None."""
    for _ in range(6):
        if eintrag["ebene"] == "ziel":
            return eintrag["id"]
        eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (eintrag["parent"] or "",)).fetchone()
        if eintrag is None:
            return None
    return None


def _zielkriterien_sha256(db, ziel):
    return _sha256(json.dumps([[k["schluessel"], k["version"], k["messbar"], k["pruefart"], k["stufe"]] for k in _kriterien_aktuell(db, ziel)], ensure_ascii=False))


def _mangel_pruefen(db, z):
    """Was beim Antrag und bei der Zustimmung gilt: Ziel-Story offen und im selben Ziel, ihr Kriterium trägt das betroffene Muss, Frist in der Zukunft.
    Liefert das Ziel."""
    quelle, ziel_story = _eintrag(db, z["story"]), _eintrag(db, z["ziel_story"])
    if quelle["ebene"] != "story" or ziel_story["ebene"] != "story" or quelle["id"] == ziel_story["id"]:
        raise kern.Verweigert("nur_stories")
    if ziel_story["status"] in ("abgenommen", "verworfen"):
        raise kern.Verweigert("ziel_story_am_ende", status=ziel_story["status"])
    ziel = _ziel_ueber(db, quelle)
    if ziel is None or ziel != _ziel_ueber(db, ziel_story):
        raise kern.Verweigert("anderes_ziel")
    oben, _, schluessel = z["muss"].rpartition(":")
    k = _kriterium_aktuell(db, oben, schluessel) if oben else None
    if k is None or (k["stufe"] or "") not in zielblick.MUSS:
        raise kern.Verweigert("muss_unbekannt", erwartet="<Eintrag>:<Schlüssel> eines Muss")
    if _kriterium_aktuell(db, z["ziel_story"], z["schluessel"]) is None or db.execute(
            "SELECT 1 FROM kriterium_traeger WHERE eintrag = ? AND schluessel = ? AND traeger = ?", (z["ziel_story"], z["schluessel"], z["muss"])).fetchone() is None:
        raise kern.Verweigert("kriterium_traegt_nicht", kriterium=f"{z['ziel_story']}:{z['schluessel']}", muss=z["muss"])
    try:
        vorbei = kern.zeit_lesen(z["frist"], "frist_ungueltig") <= kern.jetzt()
    except OverflowError:
        vorbei = True
    if vorbei:
        raise kern.Verweigert("frist_ungueltig", erwartet="Datum oder Zeitpunkt in der Zukunft")
    return ziel


def _mangel_juengste(db, mangel, story):
    """Der geltende Antrag zu einem Mangel einer Story: Der jüngste ersetzt jeden älteren, dem niemand zugestimmt hat. None ohne Antrag."""
    return db.execute("SELECT * FROM mangel_verschiebungen WHERE mangel = ? AND story = ? ORDER BY rowid DESC LIMIT 1", (mangel, story)).fetchone()


# S-529 (RN-3), Wirkung der Verschiebung (Entscheidung des Architekten 10.12., Eintrag 098). Die Quell-Story bleibt, wie sie ist: Die Plattform führt den Mangel
# dort nicht, also gibt die Verschiebung nichts frei. Mit der Zustimmung des E-PO übernimmt die Ziel-Story den Mangel; erledigt ist er, sobald sie abgenommen
# ist (ihre Abnahme verlangt das Kriterium, das das Muss trägt). Bis dahin hält er die Abnahme des Features, dessen Muss er nennt, und die des Features der
# Ziel-Story (`mangel_offen`, `_mangel_tor`); es gilt je Mangel und Quell-Story die jüngste zugestimmte Verschiebung. Rückweg: Ist die Ziel-Story verworfen
# oder die Frist vorbei, ohne dass sie abgenommen ist, darf der T-PO den Mangel neu verschieben (`_mangel_neu_moeglich`); bis zur neuen Zustimmung hält die
# alte weiter. Kein Ablehnen-Verb: Ohne Zustimmung wirkt ein Antrag nicht, ein neuer ersetzt ihn.
# Nachbesserung 0.19.11 (blinde Prüfung, Befunde 2 und 3): Ist der Schalter aus, gibt es den Rückweg nicht (`mangel_verschieben` verweigert). Dann endet die
# Sperre einer Verschiebung, deren Ziel-Story verworfen ist (oder fehlt); jede andere hält weiter (fail-closed) und endet mit der Abnahme der Ziel-Story oder,
# wenn Gruender sie verwirft, wie eben. Schaltet der Gründer wieder ein, hält sie wieder, und der Rückweg steht offen. `mangel_zustimmen` öffnet einen erledigten
# Mangel nicht neu: Ist die zuvor zugestimmte Verschiebung inzwischen erledigt (Ziel-Story abgenommen), verweigert es `bereits_verschoben`.


def _mangel_frist_vorbei(frist):
    """Ist die Frist vorbei? Eine unlesbare Frist gilt als vorbei (fail-closed)."""
    try:
        return kern.zeit_lesen(frist, "frist_ungueltig") <= kern.jetzt()
    except (kern.Verweigert, OverflowError, TypeError, ValueError):
        return True


def _mangel_neu_moeglich(db, z):
    """Rückweg: Darf zu einer zugestimmten Verschiebung neu verschoben werden? Nur, wenn ihre Ziel-Story nicht abgenommen ist und verworfen ist oder die Frist
    vorbei ist."""
    ziel_story = db.execute("SELECT status FROM eintraege WHERE id = ?", (z["ziel_story"],)).fetchone()
    status = ziel_story["status"] if ziel_story is not None else "verworfen"
    return status != "abgenommen" and (status == "verworfen" or _mangel_frist_vorbei(z["frist"]))


def mangel_offen(db, feature_id):
    """S-529 (Eintrag 098): die zugestimmten Verschiebungen, die die Abnahme des Features halten: je Mangel und Quell-Story die jüngste zugestimmte, deren
    Ziel-Story nicht abgenommen ist, und die ein Muss dieses Features nennt oder deren Ziel-Story unter ihm liegt. Liefert [{id, mangel, story, ziel_story,
    muss, frist, ueberfaellig}] in der Reihenfolge des Anlegens. Liest nur.
    Nachbesserung 0.19.11 (Befund 2): Bei ausgeschaltetem MANGEL_SCHALTER fehlt jede Verschiebung, deren Ziel-Story verworfen ist oder fehlt; ohne Schalter gibt
    es für sie keinen Rückweg (`mangel_verschieben_aus`), sonst sperrte sie das Feature für immer."""
    geltend = {}
    for z in db.execute("SELECT rowid AS nr, * FROM mangel_verschiebungen WHERE COALESCE(zugestimmt_von, '') != '' ORDER BY rowid").fetchall():
        geltend[(z["mangel"], z["story"])] = z
    rueckweg = schalter_an(MANGEL_SCHALTER, db) if geltend else True
    offen = []
    for z in sorted(geltend.values(), key=lambda z: z["nr"]):
        ziel_story = db.execute("SELECT status, parent FROM eintraege WHERE id = ?", (z["ziel_story"],)).fetchone()
        if ziel_story is not None and ziel_story["status"] == "abgenommen":
            continue
        if not rueckweg and (ziel_story is None or ziel_story["status"] == "verworfen"):
            continue
        if z["muss"].rpartition(":")[0] != feature_id and (ziel_story is None or ziel_story["parent"] != feature_id):
            continue
        offen.append({"id": z["id"], "mangel": z["mangel"], "story": z["story"], "ziel_story": z["ziel_story"], "muss": z["muss"], "frist": z["frist"],
                      "ueberfaellig": _mangel_frist_vorbei(z["frist"])})
    return offen


def _mangel_tor(db, feature_id):
    """S-529: verweigert die Feature-Abnahme mit `mangel_offen`, solange `mangel_offen` etwas nennt. Ändert nichts. Nachbesserung 0.19.11: Der Ersatz nennt
    den Rückweg über `mangel_verschieben` nur bei eingeschaltetem Schalter; aus nennt er Gruender, der die Ziel-Story verwirft (dann endet die Sperre)."""
    offen = mangel_offen(db, feature_id)
    if offen:
        ziel_story = offen[0]["ziel_story"]
        if schalter_an(MANGEL_SCHALTER, db):
            ersatz = (f"Erst die Ziel-Story {ziel_story} abnehmen. Ist sie verworfen oder die Frist vorbei, verschiebt der T-PO den Mangel neu "
                      "(`mangel_verschieben`, dann `mangel_zustimmen` des E-PO); sonst entscheidet Gruender (verwerfen).")
        else:
            ersatz = (f"Erst die Ziel-Story {ziel_story} abnehmen. Der Schalter mangel_verschieben ist aus, neu verschieben geht nicht; sonst verwirft Gruender "
                      f"die Ziel-Story ({_befehl_verwerfen(ziel_story, 'gruender')}), dann endet die Sperre.")
        raise kern.Verweigert("mangel_offen", verschiebungen=offen, ersatz=ersatz)


def _mangel_an():
    if not schalter_an(MANGEL_SCHALTER):
        raise kern.Verweigert("mangel_verschieben_aus", schluessel=MANGEL_SCHALTER, ersatz=MANGEL_ERSATZ)


@kern.werkzeug("Einen Mangel an eine andere Story geben (S-529): der T-PO der Story, an der er gefunden ist. mangel: seine Kennung; ziel_story: offen und im selben "
               "Ziel; kriterium: Schlüssel des Kriteriums dort, das laut `traegt` das betroffene Muss trägt; muss: <Eintrag>:<Schlüssel> dieses Muss; frist: "
               "Datum oder Zeitpunkt. Gilt erst mit `mangel_zustimmen` des E-PO; die Kriterien des Ziels bleiben dazwischen gleich. Ein neuer Antrag zu demselben Mangel "
               "der Story ersetzt den offenen; nach der Zustimmung verweigert es bereits_verschoben, außer die Ziel-Story ist verworfen oder die Frist vorbei "
               "(dann neu verschieben). Zugestimmt hält der Mangel die Abnahme des Features, dessen Muss er nennt, und die des Features der Ziel-Story "
               "(mangel_offen), bis die Ziel-Story abgenommen ist. Ausgeschaltet bis zur Freigabe des Gründers: mangel_verschieben_aus.")
@detail.ohne_zitat
def mangel_verschieben(mangel: str, story_id: str, ziel_story: str, kriterium: str, muss: str, frist: str):
    m = kern.modell()
    wer = kern.ich(m)
    _mangel_an()  # S-529 (Eintrag 098): der Schalter vor jeder anderen Prüfung
    kern.pflicht(mangel=mangel, story_id=story_id, ziel_story=ziel_story, kriterium=kriterium, muss=muss, frist=frist)
    if not MANGEL_FORM.fullmatch(mangel):
        raise kern.Verweigert("mangel_ungueltig")
    with kern.transaktion() as db:
        story = _eintrag(db, story_id)
        if story["ebene"] != "story" or not kern.ist_team_po(wer["id"], story["team"], m):
            raise kern.Verweigert("nur_po_des_teams")
        ziel = _mangel_pruefen(db, {"story": story_id, "ziel_story": ziel_story, "schluessel": kriterium, "muss": muss, "frist": frist})
        sha = _zielkriterien_sha256(db, ziel)
        juengste = _mangel_juengste(db, mangel, story_id)
        if juengste is not None and juengste["zugestimmt_von"] and not _mangel_neu_moeglich(db, juengste):
            raise kern.Verweigert("bereits_verschoben", id=juengste["id"], ziel_story=juengste["ziel_story"])
        if juengste is not None and (juengste["ziel_story"], juengste["schluessel"], juengste["muss"], juengste["frist"], juengste["kriterien_sha256"]) == (
                ziel_story, kriterium, muss, frist, sha):
            raise kern.Verweigert("duplikat", id=juengste["id"])
        kennung = kern.neue_id(db, "MV")
        db.execute("INSERT INTO mangel_verschiebungen (id, mangel, story, ziel_story, schluessel, muss, frist, ziel, kriterien_sha256, von, ts) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (kennung, mangel, story_id, ziel_story, kriterium, muss, frist, ziel, sha, wer["id"], kern.jetzt_iso()))
        kern.nachweis("backlog.mangel_verschieben", {"id": kennung, "mangel": mangel, "story": story_id, "ziel_story": ziel_story, "kriterium": kriterium,
                                                     "muss": muss, "frist": frist, "kriterien_sha256": sha}, db=db)
    return {"id": kennung, "wartet_auf": "e_po"}


@kern.werkzeug("Einer Mangelverschiebung (MV-n) zustimmen: nur der E-PO der Einheit der Ziel-Story. Sind die Kriterien des Ziels seit dem Antrag geändert, verweigert es "
               "(zielkriterien_geaendert). Danach hält der Mangel die Feature-Abnahme, bis die Ziel-Story abgenommen ist (mangel_offen). Ausgeschaltet bis zur "
               "Freigabe des Gründers: mangel_verschieben_aus.")
def mangel_zustimmen(verschiebung_id: str):
    m = kern.modell()
    wer = kern.ich(m)
    _mangel_an()  # S-529 (Eintrag 098): der Schalter vor jeder anderen Prüfung
    with kern.transaktion() as db:
        z = db.execute("SELECT * FROM mangel_verschiebungen WHERE id = ?", (verschiebung_id,)).fetchone()
        if z is None:
            raise kern.Verweigert("verschiebung_unbekannt")
        einheit = kern.einheit_des_po(wer["id"], m)
        if not einheit or einheit != _eintrag(db, z["ziel_story"])["einheit"]:
            raise kern.Verweigert("nur_e_po")
        if z["zugestimmt_von"]:
            raise kern.Verweigert("bereits_zugestimmt", von=z["zugestimmt_von"])
        juengste = _mangel_juengste(db, z["mangel"], z["story"])
        if juengste["id"] != verschiebung_id:
            raise kern.Verweigert("verschiebung_ersetzt", id=juengste["id"])
        # Nachbesserung 0.19.11 (Befund 3): Die zuvor zugestimmte Verschiebung desselben Mangels muss den Rückweg noch erlauben, wie beim Antrag. Ist ihre
        # Ziel-Story seither abgenommen, ist der Mangel erledigt; eine Zustimmung öffnete ihn neu.
        vorige = db.execute("SELECT * FROM mangel_verschiebungen WHERE mangel = ? AND story = ? AND COALESCE(zugestimmt_von, '') != '' ORDER BY rowid DESC "
                            "LIMIT 1", (z["mangel"], z["story"])).fetchone()
        if vorige is not None and not _mangel_neu_moeglich(db, vorige):
            raise kern.Verweigert("bereits_verschoben", id=vorige["id"], ziel_story=vorige["ziel_story"])
        ziel = _mangel_pruefen(db, z)
        if ziel != z["ziel"] or _zielkriterien_sha256(db, ziel) != z["kriterien_sha256"]:
            raise kern.Verweigert("zielkriterien_geaendert", ersatz="den Mangel neu verschieben")
        db.execute("UPDATE mangel_verschiebungen SET zugestimmt_von = ?, zugestimmt_ts = ? WHERE id = ?", (wer["id"], kern.jetzt_iso(), verschiebung_id))
        kern.nachweis("backlog.mangel_zustimmen", {"id": verschiebung_id, "mangel": z["mangel"], "story": z["story"], "ziel_story": z["ziel_story"],
                                                   "kriterien_sha256": z["kriterien_sha256"]}, db=db)
    return {"id": verschiebung_id, "verschoben": True}


@kern.werkzeug("Einen Adhoc (AH-n) schließen (S-590, ON-k8): nur sein eingetragener Eigner, mit Beleg in der Form des erwarteten Typs; danach kann die "
               "blockierte Story weiter. Verweigert adhoc_schliessen_aus, solange der Gründer das Schließen nicht eingeschaltet hat, vor jeder anderen Prüfung; "
               "sonst nicht_eigner, adhoc_unbekannt, status_falsch, beleg_platzhalter, beleg_passt_nicht.")
@detail.ohne_zitat
def adhoc_abschliessen(adhoc_id: str, beleg: str):
    import adhoc as ebene  # eigener Name: `adhoc` heißt in diesem Modul auch ein Parameter (`_eintrag`)
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        ebene.schliessen_pruefen(db)  # der Schalter vor jedem Lesen des Adhoc
        ebene.abschliessen(db, adhoc_id, beleg, wer["id"])  # Eigner, Status und Beleg prüft `abschliessen`; dort steht auch der Nachweis des Schritts
        kern.nachweis("backlog.adhoc_abschliessen", {"id": adhoc_id, "weg": "werkzeug"}, db=db)
    return {"id": adhoc_id, "status": "abgenommen"}


@kern.werkzeug("Eine festgefahrene Adhoc (AH-n) durch eine neue ersetzen (S-1664): nur der E-PO der Einheit der blockierten Story, mit Grund. Festgefahren "
               "stellt die Plattform selbst fest: Eigner archiviert, oder seit dem Anlegen nie geweckt, obwohl ein Weckversuch ohne STOP und ohne laufenden Lauf "
               "belegt ist. was, erwartet, erwartet_typ, empfaenger: die neue Adhoc an derselben Story und demselben Impuls, mit anderem Eigner; die alte endet "
               "im selben Schritt als verworfen. Verweigert adhoc_ersetzen_aus, solange der Gründer das Ersetzen nicht eingeschaltet hat, vor jeder anderen "
               "Prüfung; sonst ersatz_fehlt, adhoc_unbekannt, status_falsch, fremde_einheit, nur_e_po, eigner_wurde_geweckt, nicht_festgefahren, "
               "eigner_unveraendert, erwartet_platzhalter, erwartet_typ_unbekannt, empfaenger_unbekannt.")
@detail.ohne_zitat
def adhoc_ersetzen(adhoc_id: str, grund: str, was: str = "", erwartet: str = "", erwartet_typ: str = "", empfaenger: str = ""):
    import adhoc as ebene  # wie oben
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        neu, feststellung = ebene.ersetzen(db, adhoc_id, was, erwartet, erwartet_typ, empfaenger, grund, wer["id"])  # Schalter, Rolle und Stand prüft es
        kern.nachweis("backlog.adhoc_ersetzen", {"alt": adhoc_id, "neu": neu, "weg": "werkzeug"}, db=db)
    return {"id": neu, "ersetzt": adhoc_id, "feststellung": feststellung}


def _wenn_gelistet(werkzeug):
    """S-1664: Ein neues Werkzeug kommt erst ins Angebot, wenn der Gründer es in `model/werkzeug_positivliste.json` einträgt; unlesbar heißt nicht gelistet."""
    import profile
    try:
        return [werkzeug] if werkzeug.werkzeug["name"] in profile.werkzeug_positivliste().get("backlog", []) else []
    except kern.Verweigert:
        return []


@kern.werkzeug("Den Konsequenzimpuls an einer Story nach I2 geben (S-582, ON-k7): nur E-PO oder E-AM der Einheit der Story (Tandem; der E-UT berät im Termin). "
               f"ursache: was am System die Ursache ist, einer von {', '.join(konsequenzautomat.SYSTEM_URSACHEN)} (nicht die Ursache einer Rückgabe), "
               "tasks: Liste von {was, erwartet, erwartet_typ, empfaenger} (mindestens ein Adhoc-Task), "
               "erwartet: die Zahl roter Iterationen der Story, für die der Impuls gilt. Verweigert automat_ausgeschaltet und impuls_ohne_recht, solange der "
               "Gründer Automat und Impulsrecht nicht eingeschaltet hat; sonst nicht_tandem_der_einheit, status_falsch, stand_veraltet, impuls_schon_gegeben und "
               "die Weigerungen der Adhoc-Tasks.")
@detail.ohne_zitat
def konsequenz_impuls_geben(story: str, ursache: str, tasks: list, erwartet: int):
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        kennung = konsequenzautomat.impuls_geben(db, story, wer["id"], ursache, tasks, erwartet)  # Recht, Rolle und Stand prüft das Verb; hier keine eigene Befugnis
        kern.nachweis("backlog.konsequenz_impuls_geben", {"id": kennung, "story": story, "rote_iterationen": erwartet, "weg": "werkzeug"}, db=db)
    return {"id": kennung, "story": story, "rote_iterationen": erwartet}


@kern.werkzeug("Auftrag, Checkliste und Eingabepaket des Planprüfers zum offenen Planantrag lesen (S-485, G-31), mit plan_hash und eingabe_sha256 für "
               "`pruefung_abgeben`. Gibt das Paket eine Frage nicht her, trägt der Befund dazu das Feld nicht_pruefbar: true, nicht nur einen Freitext. "
               "Nur die vom Gründer benannte Identität des Planprüfers, unabhängig von der Planung. Verweigert planpruefer_werkzeug_aus, "
               "solange der Gründer das Werkzeug nicht eingeschaltet hat, vor jeder anderen Prüfung; sonst planpruefer_ausgeschaltet, planung_nicht_beantragt, "
               "pruefer_nicht_unabhaengig, nur_planpruefer. S-1673: Eine Antwort hat höchstens 40.000 Zeichen. Passt das Paket, kommt es ganz; sonst als "
               "{seite, seiten, teile: [{pfad, wert}], naechste_seite}, planung, plan_hash und eingabe_sha256 auf jeder Seite; `seite` (ab 1) ruft eine ab "
               "(seite_ungueltig, seite_ausserhalb). `pruefung_abgeben` verlangt, dass derselbe Lauf jede Seite gelesen hat.")
def planpruefung_lesen(planung_id: str, seite: int = 0):
    import planpruefung  # spät: planpruefung importiert dieses Modul in seinen Funktionen
    m = kern.modell()
    wer = kern.ich(m)
    # S-1673: kein `liest=True` mehr, der Lesestand wird geschrieben (Probe und Arten nur zum Lesen verweigern). Geschrieben wird nach dem Lesen, kurz.
    with kern.lesen() as db:
        antwort, nr, inhalt = planpruefung.auftrag_seite(planpruefung.auftrag_lesen(db, planung_id, wer["id"], m), seite)
    with kern.transaktion() as db:
        planpruefung.gelesen_merken(db, wer["id"], planung_id, inhalt, nr)
        kern.nachweis("backlog.planpruefung_lesen", {"planung": planung_id, "plan_hash": antwort["plan_hash"], "eingabe_sha256": antwort["eingabe_sha256"],
                                                     "seite": nr, "weg": "werkzeug"}, db=db)
    return antwort


@kern.werkzeug("Bericht des Planprüfers zum offenen Planantrag abgeben (S-485, G-31, k7-Bericht): ergebnis {planung, plan_hash, urteil, befunde}, je Befund "
               "regel, kennung, text, schwere und zitat; eingabe_sha256 aus `planpruefung_lesen`. Gibt das Paket eine Frage nicht her, trägt der Befund dazu das "
               "Feld nicht_pruefbar: true, nicht nur einen Freitext. Einmal je Plan-Hash und Eingabepaket. Der Bericht lehnt nichts "
               "ab und erteilt nichts; er steht in der Vorlage und am Impuls des Ablehnenden. Verweigert planpruefer_werkzeug_aus, solange der Gründer das "
               "Werkzeug nicht eingeschaltet hat, vor jeder anderen Prüfung; sonst wie das Verb (planpruefer_ausgeschaltet, planung_nicht_beantragt, "
               "pruefer_nicht_unabhaengig, nur_planpruefer, pruefung_eingabe_abweichend, pruefung_bereits_da und die Weigerungen des Berichts). S-1673: "
               "zuletzt seiten_ungelesen mit fehlende_seiten, solange dieser Lauf nicht jede Seite aus `planpruefung_lesen` gelesen hat.")
@detail.ohne_zitat
def pruefung_abgeben(planung_id: str, eingabe_sha256: str, ergebnis: dict):
    import planpruefung  # spät, wie oben
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        planpruefung.werkzeug_frei(db)  # der Schalter vor jedem Lesen der Planung
        antwort = planpruefung.bericht_buchen(db, planung_id, eingabe_sha256, ergebnis, wer["id"], m)  # Rolle, Stand und Bericht prüft das Verb; dort steht planung.pruefung
        kern.nachweis("backlog.pruefung_abgeben", {"id": antwort["id"], "planung": planung_id, "urteil": antwort["urteil"], "weg": "werkzeug"}, db=db)
    return antwort


@kern.werkzeug("Probelauf des Planprüfers stellen (S-1676), nur eine Identität der Prüfzelle, weder an V3 beteiligt noch als Planprüfer benannt: "
               "planinhalt_fehler (Objekt) mit fünf eingebauten Fehlern, fehler (fünf Kennungen, je eine im Fehlerplan) und planinhalt_sauber. Liefert zwei "
               "Paketkennungen PPP-n für `planpruefung_lesen`. Verweigert planpruefer_werkzeug_aus vor jeder anderen Prüfung, sonst nur_pruefzelle, "
               "waehler_an_v3_beteiligt, v3_beteiligte_unklar, waehler_als_planpruefer_vorgesehen, probelauf_material_ungueltig. Das Material der Vorprobe nie verwenden.")
@detail.ohne_zitat
def probelauf_material(planinhalt_fehler: dict, fehler: list, planinhalt_sauber: dict):
    import planpruefung  # spät, wie oben
    wer = kern.ich(kern.modell())
    with kern.transaktion() as db:
        antwort = planpruefung.probelauf_material_buchen(db, planinhalt_fehler, fehler, planinhalt_sauber, wer)  # dort steht planung.probelauf_material
        kern.nachweis("backlog.probelauf_material", {"probe": antwort["probe"], "weg": "werkzeug"}, db=db)
    return antwort


@kern.werkzeug("Die drei Rohberichte eines Probelaufs einreichen (S-1676), nur der Architekt: probe PPR-n, berichte die drei Kennungen PPB-n (zwei zum "
               "Fehlerplan, einer zum sauberen). Die Plattform rechnet das Ergebnis; einschalten kann danach nur der Gründer. Verweigert "
               "planpruefer_werkzeug_aus vor jeder anderen Prüfung, sonst nur_architekt, probelauf_unbekannt, probelauf_schon_gebucht, "
               "probelauf_berichte_unvollstaendig, probelauf_gepruefter_bucht_nie, waehler_als_planpruefer_vorgesehen, nur_planpruefer, probelauf_veraltet, probelauf_loesung_fehlt.")
@detail.ohne_zitat
def probelauf_buchen(probe: str, berichte: list):
    import planpruefung  # spät, wie oben
    wer = kern.ich(kern.modell())
    with kern.transaktion() as db:
        antwort = planpruefung.probelauf_buchen_db(db, probe, berichte, wer)  # dort steht planpruefer.probelauf_gebucht
        kern.nachweis("backlog.probelauf_buchen", {"probe": probe, "ergebnis": antwort["ergebnis"], "weg": "werkzeug"}, db=db)
    return antwort


# S-691, Nachbesserung 3 (Befunde 1 und 2): der Agentenweg des Planprüfers zum Bericht nach k6, hinter denselben Schaltern des Gründers wie S-485
# (`planpruefung.werkzeug_frei`) und S-691 (`planpruefung.k6_schalter`), ausgeliefert beide aus. Kein neuer Schalter, keine neue Identität.
@kern.werkzeug("Auftrag, Checkliste und Eingabepaket des Planprüfers zu einem offenen Antrag auf ein geändertes Kriterium an einer freigegebenen Planung "
               "lesen (S-691, Z36-k6): das Paket zum Stand nach der Änderung, mit plan_hash und eingabe_sha256 für `pruefung_kriterium_abgeben`. Ändert nichts am Plan; "
               "das Lesen steht in der Kette. "
               "Nur die vom Gründer benannte Identität des Planprüfers, unabhängig von der Planung. Verweigert planpruefer_werkzeug_aus, solange der Gründer "
               "das Werkzeug nicht eingeschaltet hat, vor jeder anderen Prüfung; sonst k6_aus, antrag_unbekannt, antrag_entschieden, planpruefer_ausgeschaltet, "
               "planung_nicht_freigegeben, pruefer_nicht_unabhaengig, nur_planpruefer. S-1674: Eine Antwort hat höchstens 40.000 Zeichen. Passt das "
               "Paket, kommt es ganz; sonst als {seite, seiten, teile: [{pfad, wert}], naechste_seite}, antrag, planung, die Plan-Hashes und eingabe_sha256 "
               "auf jeder Seite; `seite` (ab 1) ruft eine ab (seite_ungueltig, seite_ausserhalb). `pruefung_kriterium_abgeben` verlangt, dass derselbe Lauf "
               "jede Seite gelesen hat.")
def planpruefung_kriterium_lesen(antrag_id: str, seite: int = 0):
    import planpruefung  # spät, wie oben
    m = kern.modell()
    wer = kern.ich(m)
    # Kein `liest=True`: Die Vorschau des Stands nach der Änderung schreibt in einem Sicherungspunkt und rollt ihn zurück (`stand_nach_aenderung`), braucht
    # also eine Transaktion. Darum gilt das Werkzeug als schreibend (Probe, Arten nur zum Lesen) und hinterlässt einen Eintrag, wer welches Paket gelesen hat.
    with kern.transaktion() as db:
        antwort, nr, inhalt = planpruefung.auftrag_seite(planpruefung.kriterium_auftrag_lesen(db, antrag_id, wer["id"], m), seite)
        planpruefung.gelesen_merken(db, wer["id"], antwort["planung"], inhalt, nr)
        kern.nachweis("backlog.planpruefung_kriterium_lesen", {"antrag": antrag_id, "planung": antwort["planung"], "plan_hash": antwort["plan_hash"],
                                                               "eingabe_sha256": antwort["eingabe_sha256"], "seite": nr, "weg": "werkzeug"}, db=db)
    return antwort


@kern.werkzeug("Bericht des Planprüfers zu einem offenen Antrag auf ein geändertes Kriterium an einer freigegebenen Planung abgeben (S-691, Z36-k6): ergebnis "
               "{planung, plan_hash, urteil, befunde} zum Plan-Hash nach der Änderung, je Befund regel, kennung, text, schwere und zitat; eingabe_sha256 aus "
               "`planpruefung_kriterium_lesen`. Gibt das Paket eine Frage nicht her, trägt der Befund dazu das Feld nicht_pruefbar: true, nicht nur einen "
               "Freitext. Einmal je Plan-Hash und Eingabepaket. Der Bericht erteilt nichts; erteilen kann danach nur der Architekt mit "
               "Zustimmung des E-PO. Verweigert planpruefer_werkzeug_aus, solange der Gründer das Werkzeug nicht eingeschaltet hat, vor jeder anderen Prüfung; "
               "sonst wie das Verb (k6_aus, antrag_unbekannt, antrag_entschieden, planpruefer_ausgeschaltet, planung_nicht_freigegeben, "
               "pruefer_nicht_unabhaengig, nur_planpruefer, pruefung_eingabe_abweichend, pruefung_bereits_da und die Weigerungen des Berichts). S-1674: "
               "zuletzt seiten_ungelesen mit fehlende_seiten, solange dieser Lauf nicht jede Seite aus `planpruefung_kriterium_lesen` gelesen hat.")
@detail.ohne_zitat
def pruefung_kriterium_abgeben(antrag_id: str, eingabe_sha256: str, ergebnis: dict):
    import planpruefung  # spät, wie oben
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        planpruefung.werkzeug_frei(db)  # der Schalter vor jedem Lesen des Antrags
        antwort = planpruefung.kriterium_bericht_buchen(db, antrag_id, eingabe_sha256, ergebnis, wer["id"], m)  # Rolle, Stand und Bericht prüft das Verb
        kern.nachweis("backlog.pruefung_kriterium_abgeben", {"id": antwort["id"], "antrag": antrag_id, "urteil": antwort["urteil"], "weg": "werkzeug"}, db=db)
    return antwort


# S-484 (k7-Zurueck; Eintrag 102, Entscheidung des Architekten 10.12. auf Gruenders „ich folge deinen Empfehlungen“): der Agentenweg des E-PO zur Vormerkung in
# Phase B, hinter dem Schalter VORMERKEN_SCHALTER des Gründers, ausgeliefert aus. Rolle, Phase, Kriterium und Deckung prüft das Verb
# (`planpruefung.vormerkung_buchen`); hier kommt keine Befugnis dazu.

def vormerken_frei(db=None):
    """S-484: verweigert `zurueckstellung_vormerken_aus`, solange VORMERKEN_SCHALTER aus ist (ohne Zeile, anderer Stand, unlesbar). Liest nur."""
    if not schalter_an(VORMERKEN_SCHALTER, db):
        raise kern.Verweigert("zurueckstellung_vormerken_aus", schluessel=VORMERKEN_SCHALTER, ersatz=VORMERKEN_ERSATZ)


def ruecknahme_frei(db=None):
    """S-484 Nachbesserung Runde 1 (Eintrag 110): verweigert `zurueckstellung_zuruecknehmen_aus`, solange RUECKNAHME_SCHALTER aus ist (ohne Zeile, anderer
    Stand, unlesbar). Gerufen nur von `planung.zurueckstellung_zuruecknehmen_mensch`. Liest nur."""
    if not schalter_an(RUECKNAHME_SCHALTER, db):
        raise kern.Verweigert("zurueckstellung_zuruecknehmen_aus", schluessel=RUECKNAHME_SCHALTER, ersatz=RUECKNAHME_ERSATZ)


@kern.werkzeug("Ein Ziel- oder Epic-Kriterium in Phase B zum Zurückstellen vormerken (S-484, k7-Zurueck): nur der E-PO einer beteiligten Einheit, nur in "
               "Phase einheiten, nur für ein Kriterium, das in dieser Planung niemand trägt (kriterium: <Z-n|E-n>:<Schlüssel>, grund). Gedeckt ist es damit "
               "nicht: Die Vormerkung hält Phase B und C nicht auf, der Planantrag nennt sie in der Liste `zurueckstellungen`, wirksam wird sie erst mit der "
               "Erteilung durch den Gründer, und ein Impuls löscht sie. Verweigert zurueckstellung_vormerken_aus, solange der Gründer den Schalter nicht "
               "eingeschaltet hat, vor jeder anderen Prüfung; sonst wie das Verb (nur_e_po, planpruefer_ausgeschaltet, planung_nicht_in_phase_einheiten, "
               "einheit_nicht_in_planung, pflichtfeld_leer, text_zu_lang:grund, kriterium_ungueltig, kriterium_nicht_in_planung, kriterium_unbekannt, "
               "bereits_zurueckgestellt, kriterium_gedeckt).")
@detail.ohne_zitat
def zurueckstellung_vormerken(planung_id: str, kriterium: str, grund: str):
    import planpruefung  # spät, wie oben
    m = kern.modell()
    wer = kern.ich(m)
    vormerken_frei()  # der Schalter vor jeder anderen Prüfung
    with kern.transaktion() as db:
        antwort = planpruefung.vormerkung_buchen(db, planung_id, kriterium, grund, wer, m)  # dort steht planung.zurueckstellung_vorgemerkt
        kern.nachweis("backlog.zurueckstellung_vormerken", {"planung": planung_id, "kriterium": kriterium, "status": antwort["status"], "weg": "werkzeug"},
                      db=db)
    return antwort

# E1 a/b (Startvorlage 0.19.0, Entscheidung des Gründers 04.12., fail-closed): Werkzeuge, die nicht auf der Positivliste stehen, kommen nicht ins Angebot.
# `planung.story_schneiden` bleibt Funktion mit derselben Prüfung und Wirkung. Das Werkzeug dieses Namens (S-1670, A-973, `planung.story_neu_schneiden`) braucht
# die Zustimmung des E-PO und wird nur mit eigenem, ausgeliefert ausgeschaltetem Schalter angeboten. RS-36 (Entscheidung des Gründers 09.12., F5): Die drei Werkzeuge zum Verwerfen aus S-510 stehen wieder auf der Liste und hier;
# wirken können sie nur mit dem Schalter `story_verwerfen`. S-529 (Eintrag 098, auf Gruenders „ich folge deinen Empfehlungen“ vom 10.12.): ebenso
# `mangel_verschieben` und `mangel_zustimmen`, wirksam nur mit dem Schalter MANGEL_SCHALTER. S-484 (Eintrag 102): ebenso `zurueckstellung_vormerken` des
# E-PO, wirksam nur mit dem Schalter VORMERKEN_SCHALTER.
# Checked by: tests/test_e1ab_befund_werkzeuge.py, tests/test_b_k5_messregeln.py (MangelWerkzeuge), tests/test_s484_vormerken_werkzeug.py.

WERKZEUGE = [adhoc_abschliessen, *_wenn_gelistet(adhoc_ersetzen), konsequenz_impuls_geben, planpruefung_lesen, pruefung_abgeben, planpruefung_kriterium_lesen, pruefung_kriterium_abgeben, probelauf_material, probelauf_buchen, zurueckstellung_vormerken, eintrag_anlegen, eintrag_aendern, kriterium_setzen, kriterium_traegt, kriterium_aendern_beantragen, kriterium_zustimmen, kriterium_ablehnen, verwerfen_beantragen, verwerfen_bestaetigen, verwerfen_ablehnen, mangel_verschieben, mangel_zustimmen, bereit_setzen, release_kennzeichnen, ziehen, arbeitsbaum_anlegen, vorschlag_arbeitsbaum, bericht_abgeben, team_pruefung, aussen_pruefung, abnehmen, zurueckgeben, befund, nacharbeit_erledigen, liste, lesen,
             fortsetzen, story_besetzen, *planung.WERKZEUGE, *fachreview.WERKZEUGE, *aussen.WERKZEUGE, *messlauf.WERKZEUGE, *werkstatt.WERKZEUGE, *firmenwissen.WERKZEUGE, *invarianten.WERKZEUGE,
             entscheidungspflicht.schritt_entscheidung_buchen,  # S-643: Buchungsweg der Claim-Inhaber
             dienstleister.teilauftrag_anlegen]  # S-1500: nur E-PO, ausgeschaltet bis zum Schalter des Gründers


# --- Wege für Menschen und Freigabe (kein MCP) ---------------------------

P1_ZIEL_ERSATZ = ("Bei eingeschalteter Zielphase entsteht ein Ziel nur über P1: Gruender eröffnet den Vorgang (./firma ziel eroeffnen --thema \"…\"), "
                  "der Stab legt den Entwurf an, die Plattform führt Prüflauf, Runde und Zielantrag.")


def _ziel_anlegen_p1():
    """S-552 (k2-Zeile 3.1, „Ziel anlegen, Stab nur Entwurf“): Ist der Schalter der Zielphase an, legt `ziel anlegen` kein bereites Ziel mehr an der Plattform
    vorbei an, für jeden Weg (Gruender im eigenen Terminal, Stab-Sitzung, Vollmacht): REFUSED `p1_ziel_eroeffnen`. Unlesbare Daten des Schalters verweigern wie
    in `zielphase.aktiv` (`zielphase_daten_ungueltig`, fail-closed). Bei Schalter aus bleibt alles wie bisher, auch E16-05 in der Stab-Sitzung. Liest nur."""
    import zielphase  # spät, wegen der Ladereihenfolge
    if zielphase.aktiv():
        raise kern.Verweigert("p1_ziel_eroeffnen", ersatz=P1_ZIEL_ERSATZ)


@kern.antwortet
def ziel_anlegen_mensch(mensch, was, fuer_wen, wozu, konsequenz, qualitaet, kriterien, etappe=""):
    """Mensch über die CLI: Ziel mit Kriterien, sofort bereit. `kriterien`: Liste von {schluessel, messbar, pruefart}; test, schema und linter gibt es nur bei Stories.
    S-552: nur bei ausgeschalteter Zielphase (`_ziel_anlegen_p1`), geprüft nach Rolle und Pflichtfeldern, vor jedem Schreiben."""
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(was=was, fuer_wen=fuer_wen, wozu=wozu, konsequenz=konsequenz, qualitaet=qualitaet)
    if not kriterien:
        raise kern.Verweigert("ohne_kriterien")
    _ziel_anlegen_p1()
    with kern.transaktion() as db:
        kennung = _einfuegen(db, "ziel", None, was, fuer_wen, wozu, konsequenz, qualitaet, None, None, etappe, "bereit", akteur)
        for kriterium in kriterien:
            version = _kriterium_einfuegen(db, kennung, kriterium.get("schluessel"), kriterium.get("messbar"), kriterium.get("pruefart"), akteur, "ziel", kriterium.get("pruefung", ""),
                                           stufe=kriterium.get("stufe", ""), messung=kriterium.get("messung", ""), messzeitpunkt=kriterium.get("messzeitpunkt", ""))
            _werte_von_setzen(db, kennung, kriterium.get("schluessel"), version, kriterium.get("werte_von", ""))  # S-632
        wissen = firmenwissen.beginnen(db, kennung, status="bereit")  # S-515 (G-49): auch auf dem Weg des Menschen kein Ziel ohne Paket und Hash
        firmenwissen.text_pruefen(db, kennung, akteur, [was, fuer_wen, wozu, konsequenz, qualitaet, *(k["messbar"] for k in _kriterien_aktuell(db, kennung))])
        kern.nachweis("backlog.ziel_anlegen_mensch", {"id": kennung, "firmenwissen_sha256": wissen}, akteur=akteur, db=db)
    return {"id": kennung, "status": "bereit", "firmenwissen_sha256": wissen}


@kern.antwortet
def kriterium_ergebnis_mensch(mensch, eintrag_id, schluessel, status, beleg, wert="", notiz="", *, vorab=None, danach=None):
    """0.15.0, Baustein c (C6): Ergebnis je Kriterium über die CLI (`./firma kriterium ergebnis`), Quelle messung, für die aktuelle Fassung. Gruender und das
    Sparring im eigenen Terminal, der Architekt mit `--als architekt` und Grundlage (dann für Gruender, `kern.mensch_pruefen`). Nur anhängen: Ein neues Ergebnis
    ersetzt in der Anzeige das alte, die alte Zeile bleibt. Ein zahl-Kriterium mit Messvorschrift misst für die Abnahme nur die Zählung
    (`zaehlung.ergebnis_am_stand`). Verweigert wie `ergebnisse.ergebnis_schreiben` (Status, Beleg, Kriterium, Länge) und `eintrag_unbekannt`.
    Kein Rückübertrag alter Messberichte: Jede Zeile hier ist eine neue Messung mit Beleg.
    S-445 (BF-342): Der Architekt schreibt nur, was er laut Daten misst (`aussen.ergebnis_mandat_pruefen`: ausserhalb_mandat, messwerkzeug_ausserhalb).
    S-724 (Nachbesserung, Befund 2): `vorab(db)` und `danach(db, ergebnis)` gibt nur der Werkzeugschritt des Architekten mit
    (`werkzeugschritt.kriterium_ergebnis`): `vorab` prüft unter der Sperre dieser Transaktion vor jeder Prüfung und Zeile, `danach` schreibt den Nachweis des
    Schritts in derselben Transaktion."""
    akteur = kern.mensch_pruefen(mensch)
    architekt = bool(kern.architekt_auftrag())
    if architekt:  # Teil K2: handelt für Gruender, steht aber unter dem Architekten
        akteur = "unternehmensarchitekt"
    for name, wert_ in (("schluessel", schluessel), ("status", status), ("beleg", beleg), ("wert", wert), ("notiz", notiz)):
        if not isinstance(wert_, str):
            raise kern.Verweigert("feld_ungueltig", feld=name)
    with kern.transaktion() as db:
        if vorab is not None:
            vorab(db)
        _eintrag(db, eintrag_id)
        if architekt:
            aussen.ergebnis_mandat_pruefen(db, eintrag_id, schluessel)
        auswertung = zielauswertung.pruefen(db, eintrag_id, schluessel, status)  # S-721
        neu = ergebnisse.ergebnis_schreiben(db, eintrag_id, schluessel, status, "messung", beleg.strip(), akteur, wert=wert.strip(), notiz=notiz,
                                            **auswertung["ergebnis"])
        kern.nachweis("backlog.kriterium_ergebnis", {"id": neu["id"], "eintrag": eintrag_id, "schluessel": schluessel, "version": neu["version"], "status": status,
                                                     "quelle": "messung", "beleg_sha256": _sha256(beleg), **({"notiz_sha256": _sha256(notiz)} if notiz else {}), **auswertung["nachweis"]},
                      akteur=akteur, db=db)
        ergebnis = {"id": neu["id"], "eintrag": eintrag_id, "schluessel": schluessel, "version": neu["version"], "status": status}
        if danach is not None:
            danach(db, ergebnis)
    return ergebnis


@kern.antwortet
def epic_anlegen_mensch(mensch, parent, was, fuer_wen, wozu, konsequenz, qualitaet, kriterien):
    """Epics gibt es erst mit Clustern (N18). Bis dahin legt sie nur ein Mensch an: unter einem gültigen Ziel, sofort bereit."""
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(was=was, fuer_wen=fuer_wen, wozu=wozu, konsequenz=konsequenz, qualitaet=qualitaet)
    if not kriterien:
        raise kern.Verweigert("ohne_kriterien")
    with kern.transaktion() as db:
        eltern = _eintrag(db, parent)
        if eltern["ebene"] != "ziel" or eltern["status"] != "bereit":
            raise kern.Verweigert("parent_nicht_gueltig")
        kennung = _einfuegen(db, "epic", parent, was, fuer_wen, wozu, konsequenz, qualitaet, None, None, eltern["etappe"], "bereit", akteur)
        for kriterium in kriterien:
            version = _kriterium_einfuegen(db, kennung, kriterium.get("schluessel"), kriterium.get("messbar"), kriterium.get("pruefart"), akteur, "epic", kriterium.get("pruefung", ""),
                                           stufe=kriterium.get("stufe", ""), messung=kriterium.get("messung", ""), messzeitpunkt=kriterium.get("messzeitpunkt", ""))
            _werte_von_setzen(db, kennung, kriterium.get("schluessel"), version, kriterium.get("werte_von", ""))  # S-632
        kern.nachweis("backlog.epic_anlegen_mensch", {"id": kennung, "parent": parent}, akteur=akteur, db=db)
    return {"id": kennung, "status": "bereit"}


ZIEL_TROTZ = "ziel_trotz"  # 0.16.6, OPL-51 (Befund 11): Stufe der Zeile in `pruefungen`, die Gruenders Grund für eine Zielabnahme trotz offenem Muss hält


def _muss_offen(db, eintrag_id):
    """0.16.6, OPL-51 (Befund 11): Die Muss-Kriterien des Ziels oder Epics (auch leere Stufe), deren aktuelles Ergebnis nicht `erfuellt` ist, ohne die
    vererbten Prüfarten (VERERBT: deren Tor ist an jeder Story gelaufen). Liefert [{kriterium, status}]."""
    return [{"kriterium": f"{eintrag_id}:{schluessel}", "status": k["status"]} for schluessel, k in ergebnisse.ergebnisse_aktuell(db, eintrag_id).items()
            if (k["stufe"] or "") in zielblick.MUSS and k["pruefart"] not in VERERBT and k["status"] != "erfuellt"]


@kern.antwortet
def ziel_abnehmen_mensch(mensch, eintrag_id, trotz=False, grund=""):
    """Ziel oder Epic abnehmen: nur Gruender oder das Sparring, wenn jedes Kind abgenommen oder verworfen ist und mindestens eines abgenommen (N18, Eintrag 048)
    und am Eintrag kein Außenschritt offen ist (Eintrag 052, Punkt 8). S-533: Ein offener Messschritt zu einem Soll am Ziel hält nicht (`soll_offen` nennt ihn).
    0.16.6, OPL-51 (Befund 11): Ist ein Muss-Kriterium (auch leere Stufe, ohne VERERBT) nicht `erfuellt`, verweigert sie `muss_nicht_erfuellt` (`kriterien`).
    Ausweg nur für Gruender im eigenen Terminal: `trotz` mit `grund` (sonst nur_gruender_terminal auf dem Weg des Architekten, nur_gruender, pflichtfeld_leer:grund,
    text_zu_lang:grund). Der Grund steht nur in `pruefungen` (Stufe ZIEL_TROTZ, sichtbar in `lesen` mit abschnitt pruefungen), die Kette trägt sha256 und die offenen Kriterien.
    Ohne offenes Muss verweigert `trotz` mit `trotz_ohne_wirkung` (Prüfung des Diffs, Befund 9).
    S-488 (MP-c-R18): Antwort und Nachweis nennen unter `zurueckstellungen` die Zurückstellungen des Eintrags und die Zahl der nach dem Start der ersten Story
    (`planung.zurueckstellungen_bericht`); ohne Zurückstellung fehlt das Feld."""
    handlung_weg.architektenweg_pruefen("ziel.abnehmen")  # VZ-1a, E-16: die Zielabnahme überhaupt, nicht nur `trotz`, bleibt im Terminal
    if trotz is True and (kern.architekt_auftrag() or {}).get("art") != "vollmacht":  # Prüfung des Diffs, Befund 6: eine Ausnahme bleibt bei Gruender im
        kern.nur_gruender_terminal()  # eigenen Terminal, auch nicht auf sein Wort im Chat (wie go-vorab). S-647: Die Vollmacht deckt `--trotz` mit Grund (Vorgabe, Inhalt 2)
    akteur = kern.mensch_pruefen(mensch)
    if not isinstance(trotz, bool):
        raise kern.Verweigert("trotz_ungueltig")
    if trotz:
        if mensch != "gruender":
            raise kern.Verweigert("nur_gruender", ersatz="Ein Ziel mit offenem Muss nimmt nur Gruender ab.")
        kern.pflicht(grund=grund)
        if len(grund) > planung.GO_TEXT_MAX:
            raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if eintrag["ebene"] not in ("ziel", "epic"):
            raise kern.Verweigert("nur_ziel_oder_epic")
        if eintrag["status"] != "bereit":
            raise kern.Verweigert("status_falsch", status=eintrag["status"])
        _kinder_abgenommen(db, eintrag_id)
        wartet = aussen.haelt_zielabnahme(db, eintrag_id)
        if wartet:  # Eintrag 052, Punkt 8, wie in `_abnehmen`: Ein offener Außenschritt am Ziel oder Epic hält auch die Abnahme durch einen Menschen an.
            raise kern.Verweigert("aussenschritt_offen", aussenschritt=wartet)
        _kein_einwand(db, eintrag)
        _kein_antrag_offen(db, eintrag_id, ANTRAG_OBEN_ERSATZ)  # S-507
        offen = _muss_offen(db, eintrag_id)  # 0.16.6, OPL-51 (Befund 11): nach allen bisherigen Prüfungen
        if trotz and not offen:  # Prüfung des Diffs, Befund 9: sonst verfiele der Grund still
            raise kern.Verweigert("trotz_ohne_wirkung", ersatz=f"Jedes Muss ist erfüllt: ./firma ziel abnehmen {eintrag_id} --mensch gruender, ohne --trotz.")
        if offen and not trotz:
            raise kern.Verweigert("muss_nicht_erfuellt", kriterien=offen,
                                  ersatz=f"Gruender misst: ./firma kriterium ergebnis {offen[0]['kriterium'].replace(':', ' ', 1)} --status erfuellt --beleg \"…\" "
                                         f"--mensch gruender; sonst nimmt nur Gruender bewusst ab: ./firma ziel abnehmen {eintrag_id} --trotz --grund \"…\" --mensch gruender")
        if trotz:
            import vollmacht  # spät, wegen der Ladereihenfolge
            vollmacht.merken(trotz=True)  # S-665 (E7-f1): für die Klasse in `info.gruender.entscheidung`, ohne Vollmacht wirkungslos
        db.execute("UPDATE eintraege SET status = 'abgenommen', abgenommen_von = ?, geaendert = ? WHERE id = ?", (akteur, kern.jetzt_iso(), eintrag_id))
        if offen:
            db.execute("INSERT INTO pruefungen VALUES (?, ?, ?, ?, ?, ?, ?)", (kern.neue_id(db, "P"), eintrag_id, eintrag["runde"], ZIEL_TROTZ, akteur, grund,
                                                                             kern.jetzt_iso()))
        if eintrag["ebene"] == "ziel":  # S-607 (G-61): ein Epic hat keinen Abschlusscode
            abschlusscode.setzen(db, eintrag_id, "abgenommen", akteur, muss_offen=bool(offen))
        bericht = planung.zurueckstellungen_bericht(db, eintrag_id)
        zurueck = {"zurueckstellungen": bericht} if bericht else {}
        soll = aussen.soll_offen_am_ziel(db, eintrag_id)
        if soll:  # S-533: Sie halten nicht, stehen aber in Antwort und Nachweis
            zurueck["soll_offen"] = soll
        kern.nachweis("backlog.ziel_abnehmen_mensch", {"id": eintrag_id, **({"trotz": [k["kriterium"] for k in offen], "grund_sha256": _sha256(grund)}
                                                                             if offen else {}), **zurueck}, akteur=akteur, db=db)
        import zielphase  # spät, wegen der Ladereihenfolge
        zielphase.nach_ende(db, eintrag_id, "abgenommen")  # S-554
    return {"id": eintrag_id, "status": "abgenommen", **({"trotz": offen} if offen else {}), **zurueck}


# --- S-693 (Z-38 A-k6, k6-Epic; F-178): Epic anlegen und abnehmen durch den E-PO, hinter dem Schalter `prozesse.EPIC_E_PO`, ausgeliefert aus ---------------
# Agentenweg (`kern.ich`). Kein Werkzeug, kein Befehl und kein Profil ruft die beiden Funktionen; Werkzeug und Profil gibt der Gründer beim Einschalten frei.
# Dieselben Pflichtprüfungen wie die Menschenwege `epic_anlegen_mensch` und `ziel_abnehmen_mensch`, ohne `trotz` (eine Abnahme trotz offenem Muss bleibt bei
# Gruender). Auslegung „welcher E-PO“ wie S-483: Anlegen darf der E-PO einer Einheit, die an der Planung des Ziels beteiligt ist oder ein Feature unter dem Ziel
# hat; abnehmen der E-PO einer Einheit, die ein Feature unter dem Epic hat. Sonst `nicht_betroffen`. Checked by: tests/test_s693_k6_epic.py.

def _epic_schalter():
    """Der Schalter vor jeder anderen Prüfung: aus verweigert `epic_e_po_aus`."""
    import prozesse  # spät, wie die übrigen Schalter
    with kern.lesen() as db:
        schalter = prozesse.k6_schalter(db, prozesse.EPIC_E_PO)
    if schalter is None:
        raise kern.Verweigert("epic_e_po_aus", ersatz=prozesse.SCHALTER_ERSATZ)
    return schalter


def _e_po(m):
    wer = kern.ich(m)
    einheit = kern.einheit_des_po(wer["id"], m)
    if not einheit:
        raise kern.Verweigert("nur_e_po")
    return wer, einheit


def _einheit_am_ziel(db, ziel, einheit, m):
    """Ist die Einheit an der Planung des Ziels beteiligt, oder hat sie ein Feature unter ihm (direkt oder unter einem Epic), das nicht verworfen ist?"""
    plan = planung.planung_von(db, ziel)
    if plan is not None and einheit in planung.einheiten_der_planung(db, plan["id"], m):
        return True
    return db.execute("SELECT 1 FROM eintraege WHERE ebene = 'feature' AND einheit = ? AND status != 'verworfen' AND (parent = ? OR parent IN "
                      "(SELECT id FROM eintraege WHERE ebene = 'epic' AND parent = ?)) LIMIT 1", (einheit, ziel, ziel)).fetchone() is not None


@kern.antwortet
def epic_anlegen_e_po(parent, was, fuer_wen, wozu, konsequenz, qualitaet, kriterien):
    """S-693: Der E-PO legt ein Epic unter einem gültigen Ziel an, sofort bereit, wie `epic_anlegen_mensch`. Weigert `epic_e_po_aus` (Schalter aus, vor allem
    anderen), `nur_e_po`, `pflichtfeld_leer:<feld>`, `ohne_kriterien`, `parent_nicht_gueltig`, `nicht_betroffen`, sonst wie `_kriterium_einfuegen`."""
    schalter = _epic_schalter()
    m = kern.modell()
    wer, einheit = _e_po(m)
    kern.pflicht(was=was, fuer_wen=fuer_wen, wozu=wozu, konsequenz=konsequenz, qualitaet=qualitaet)
    if not kriterien:
        raise kern.Verweigert("ohne_kriterien")
    with kern.transaktion() as db:
        kennung = _epic_einfuegen(db, parent, was, fuer_wen, wozu, konsequenz, qualitaet, kriterien, wer["id"], einheit, m)
        kern.nachweis("backlog.epic_anlegen_e_po", {"id": kennung, "parent": parent, "einheit": einheit, "schalter": schalter}, db=db)
    return {"id": kennung, "status": "bereit"}


def _epic_einfuegen(db, parent, was, fuer_wen, wozu, konsequenz, qualitaet, kriterien, ersteller, einheit=None, m=None):
    """S-693, S-725: die Anlage eines Epics in der Transaktion des Aufrufers, gemeinsam für den E-PO (`epic_anlegen_e_po`) und das Verb des Stabs
    (`stab_verben.epic_anlegen`). Unter einem gültigen Ziel (`parent_nicht_gueltig`), mit `einheit` nur für eine betroffene Einheit (`nicht_betroffen`; None:
    ohne diese Prüfung, der Stab handelt für die Firma), sofort bereit, Kriterien wie `_kriterium_einfuegen`. Rolle, Schalter, Pflichtfelder und Nachweis
    prüft und schreibt der Aufrufer. Liefert die Kennung E-n."""
    eltern = _eintrag(db, parent)
    if eltern["ebene"] != "ziel" or eltern["status"] != "bereit":
        raise kern.Verweigert("parent_nicht_gueltig")
    if einheit is not None and not _einheit_am_ziel(db, parent, einheit, m or kern.modell()):
        raise kern.Verweigert("nicht_betroffen", einheit=einheit, ziel=parent)
    kennung = _einfuegen(db, "epic", parent, was, fuer_wen, wozu, konsequenz, qualitaet, None, None, eltern["etappe"], "bereit", ersteller)
    for kriterium in kriterien:
        version = _kriterium_einfuegen(db, kennung, kriterium.get("schluessel"), kriterium.get("messbar"), kriterium.get("pruefart"), ersteller, "epic", kriterium.get("pruefung", ""),
                                       stufe=kriterium.get("stufe", ""), messung=kriterium.get("messung", ""), messzeitpunkt=kriterium.get("messzeitpunkt", ""))
        _werte_von_setzen(db, kennung, kriterium.get("schluessel"), version, kriterium.get("werte_von", ""))
    return kennung


@kern.antwortet
def epic_abnehmen_e_po(eintrag_id):
    """S-693: Der E-PO nimmt ein Epic ab, mit den Prüfungen von `ziel_abnehmen_mensch`: jedes Kind am Ende und mindestens eines abgenommen, kein offener
    Außenschritt, kein Einwand, kein offener Kriterienantrag, jedes Muss erfüllt. Weigert `epic_e_po_aus` (vor allem anderen), `nur_e_po`, `nur_epic`,
    `status_falsch`, `nicht_betroffen`, dann wie `ziel_abnehmen_mensch` ohne `trotz` (`muss_nicht_erfuellt`)."""
    schalter = _epic_schalter()
    m = kern.modell()
    wer, einheit = _e_po(m)
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if eintrag["ebene"] != "epic":
            raise kern.Verweigert("nur_epic", ebene=eintrag["ebene"])
        if eintrag["status"] != "bereit":
            raise kern.Verweigert("status_falsch", status=eintrag["status"])
        if db.execute("SELECT 1 FROM eintraege WHERE parent = ? AND ebene = 'feature' AND einheit = ? AND status != 'verworfen' LIMIT 1",
                      (eintrag_id, einheit)).fetchone() is None:
            raise kern.Verweigert("nicht_betroffen", einheit=einheit, epic=eintrag_id)
        _kinder_abgenommen(db, eintrag_id)
        wartet = aussen.haelt_zielabnahme(db, eintrag_id)
        if wartet:
            raise kern.Verweigert("aussenschritt_offen", aussenschritt=wartet)
        _kein_einwand(db, eintrag)
        _kein_antrag_offen(db, eintrag_id, ANTRAG_OBEN_ERSATZ)
        offen = _muss_offen(db, eintrag_id)
        if offen:
            raise kern.Verweigert("muss_nicht_erfuellt", kriterien=offen,
                                  ersatz="Erst jedes Muss messen; eine Abnahme trotz offenem Muss nimmt nur Gruender im eigenen Terminal vor.")
        db.execute("UPDATE eintraege SET status = 'abgenommen', abgenommen_von = ?, geaendert = ? WHERE id = ?", (wer["id"], kern.jetzt_iso(), eintrag_id))
        bericht = planung.zurueckstellungen_bericht(db, eintrag_id)
        zurueck = {"zurueckstellungen": bericht} if bericht else {}
        soll = aussen.soll_offen_am_ziel(db, eintrag_id)
        if soll:
            zurueck["soll_offen"] = soll
        kern.nachweis("backlog.epic_abnehmen_e_po", {"id": eintrag_id, "einheit": einheit, "schalter": schalter, **zurueck}, db=db)
        import zielphase  # spät, wegen der Ladereihenfolge
        zielphase.nach_ende(db, eintrag_id, "abgenommen")
    return {"id": eintrag_id, "status": "abgenommen", **zurueck}


@kern.antwortet
def ziel_nachplanen_mensch(mensch, eintrag_id, grund):
    """0.13.0, Block 7 (Lücke p): Gruender oder das Sparring plant ein Ziel nach, das nach dem Abschluss seiner Planung bereit ist (offen nach Planung). Die Zeile
    zieht aus `planung_ziele` nach `planung_ziele_verlauf` (mit Grund), jeder Nachfahre am Ende bekommt den Stempel der alten Planung (`planung.stempeln`), und
    `./firma planung starten` nimmt das Ziel danach mit der bestehenden Abfrage auf. Das Ziel bleibt bereit, seine Kriterien bleiben gesperrt; abnehmen und
    verwerfen gehen weiter. Der Grund steht nur in der Tabelle, die Kette trägt sha256. Kein Werkzeug: Der Stab meldet es Gruender mit escalate.gruender."""
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(grund=grund)
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if eintrag["ebene"] != "ziel":
            raise kern.Verweigert("nur_ziel", ebene=eintrag["ebene"])
        if eintrag["status"] != "bereit":
            raise kern.Verweigert("status_falsch", status=eintrag["status"])
        zeile = db.execute("SELECT planung FROM planung_ziele WHERE ziel = ?", (eintrag_id,)).fetchone()
        if zeile is None:
            raise kern.Verweigert("ziel_ohne_planung", ersatz="./firma planung starten --etappen <1 bis 12> --mensch gruender")
        alt = planung._planung(db, zeile["planung"])
        if alt["status"] != "abgeschlossen":
            raise kern.Verweigert("planung_nicht_abgeschlossen", planung=alt["id"], status=alt["status"],
                                  ersatz="Ein Ziel einer laufenden Planung ändert `./firma planung impuls` oder `./firma planung entfernen`.")
        gestempelt = planung.stempeln(db, eintrag_id, alt["id"])
        db.execute("INSERT INTO planung_ziele_verlauf (ziel, planung, grund, mensch, ts) VALUES (?, ?, ?, ?, ?)", (eintrag_id, alt["id"], grund, mensch, kern.jetzt_iso()))
        db.execute("DELETE FROM planung_ziele WHERE ziel = ?", (eintrag_id,))
        kern.nachweis("backlog.ziel_nachplanen_mensch", {"id": eintrag_id, "planung": alt["id"], "gestempelt": gestempelt, "grund_sha256": _sha256(grund)},
                      akteur=akteur, db=db)
    return {"id": eintrag_id, "status": "bereit", "planung": alt["id"], "gestempelt": gestempelt,
            "weiter": "./firma planung starten --etappen <1 bis 12> --mensch gruender"}


@kern.antwortet
def fortsetzen_mensch(mensch, eintrag_id, grund, an=""):
    """Eintrag 046 (z8-10): Gruender oder das Sparring setzt eine angehaltene Story fort, ohne Entscheidung des T-PO und ohne Grenze, aber mit demselben Halt.
    `grund` ist der Hinweis an den nächsten T-UT; er steht in `lesen` mit abschnitt fortsetzungen, nicht in der Kette. Der T-PO bekommt eine Nachricht mit Decke ask, die ihn nicht weckt.
    S-459 (k9-Fortsetzen, R-3/R-4, H-35), nur mit eingeschaltetem FORTSETZEN_SCHALTER: `an` nennt den Zielagenten genau dieser Runde (E1, `an_pruefen`); das
    Sparring und der Architekt (`--als architekt`, DA-1) setzen nur mit einem `an`, der nicht der Agent der letzten Rückgabe ist, oder mit einer
    plattformbelegten Ursache fort (`aenderung_pruefen`); Gruender im eigenen Terminal bindet die Sperre nicht (E2). U17j: Gruender in der Stab-Sitzung (E16-16) bindet
    sie wie der Architekt. Ausgeschaltet bleibt alles wie bisher, und
    `an` verweigert `fortsetzen_an_aus`.
    S-1331 (Eintrag 139): `an` trägt `bauend` um (`_fortsetzen`), darum ist nie der eingetragene Fachreviewer zulässig, auch bei ausgeschaltetem
    `story_besetzen`."""
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(grund=grund)
    if not isinstance(an, str):
        raise kern.Verweigert("feld_ungueltig", feld="an")
    an = an.strip()
    k9 = schalter_an(FORTSETZEN_SCHALTER)
    if an and not k9:
        raise kern.Verweigert("fortsetzen_an_aus", schluessel=FORTSETZEN_SCHALTER, ersatz=FORTSETZEN_ERSATZ)
    gebunden = k9 and (mensch == "sparring" or bool(kern.architekt_auftrag()) or kern.stab_sitzung_aktiv())  # E2: die Rollen, nie der Gründer im eigenen Terminal
    # U17j (k2, Befund medium der blinden Prüfung von U17g): Die Stab-Sitzung (E16-16) bindet `fortsetzen_k9` wie der Weg des Architekten; sonst setzte die
    # Sitzung ohne Änderung fort, was der Architekt nicht darf. Ausgeschaltet bleibt alles wie bisher.
    konsequenzautomat.fortsetzen_pruefen(eintrag_id)  # S-585 (G-33, E-8: ja): auch Gruender, das Sparring und der Architekt; ausgeschaltet ohne Wirkung
    m = kern.modell()
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        gruende = halt(db, eintrag, m, akteur)
        if an:
            an_pruefen(eintrag, an, m, db)  # E1: auch für Gruender nie der Agent der letzten Rückgabe (Nachbesserung S-459, Befund 2)
            if an == _feld(eintrag, "fachreviewer"):  # S-1331: das Feld selbst, ohne Schalter; `bauend` und `fachreviewer` sind nie derselbe
                raise kern.Verweigert("an_ungueltig", an=an, erwartet="nicht der eingetragene Fachreviewer")
        if gebunden:
            aenderung_pruefen(db, eintrag, an)
        po = m["teams"].get(eintrag["team"] or "", {}).get("po_agent") or ""
        ergebnis = _fortsetzen(db, eintrag, gruende, akteur, None, grund, "backlog.fortsetzen_mensch", False, po, an=an)
    return ergebnis


# --- E2b (Startvorlage 0.19.0, Entscheidung des Gründers 04.12.): eine von außen gebaute Story als abgenommen buchen -----------------------------------------
# Nur der Gründer im eigenen Terminal (`handlung_weg.nur_gruender_terminal`): nie ein Agent, kein Werkzeug, nicht auf der Positivliste, nie die Stab-Sitzung,
# der Weg des Architekten, ein Dauerauftrag oder die Vollmacht (`handlung_weg.AUFRUFSTELLEN`: None). Der Übergang ist ereignisgebunden (`uebergaenge.json`,
# nur_ereignis, Ereignis EXTERN_EREIGNIS). `ref` ist der Commit, in dem die Story gebaut ist; die Plattform speichert ihn nur, ohne git. Kriterien bleiben, wie
# sie sind (kein Ergebnis „erfüllt“). Die Wirkung auf Feature, Epic und Ziel ist die der Abnahme: `planung.nach_abnahme`, und das Feature ist abnehmbar, sobald
# jedes Kind am Ende ist (`_kinder_abgenommen`). Der Takt hält das Verb nicht auf. Checked by: tests/test_e2b_extern_abnehmen.py.
EXTERN_EREIGNIS = "extern_abnehmen"
EXTERN_HANDLUNG = "story.extern_abnehmen"
EXTERN_NACHWEIS = "story.extern_abgenommen"
EXTERN_ABNEHMEN_VON = ('bereit', 'zurueck', 'wartet_mensch', 'in_arbeit')
EXTERN_REF = re.compile(r"[0-9a-f]{7,40}")  # wie `./firma zustimmungen --commit` (zustimmung.COMMIT_ANGABE): Anfang eines SHA, klein geschrieben


def _extern_laeuft(db, eintrag):
    """E2b: Hindert ein laufender Lauf (Sperre an der Story) oder, in Arbeit, ein lebender Claim? Liefert {agent, run, bis} oder None. Strenger als `_laeuft`:
    In Arbeit hindert der lebende Claim auch nach dem fertigen Bericht."""
    jetzt = kern.jetzt()
    lauf = db.execute("SELECT agent, run FROM sperren WHERE gegenstand = ? AND ablauf > ? ORDER BY agent", (eintrag["id"], kern.jetzt_iso())).fetchone()
    if lauf:
        return {"agent": lauf["agent"], "run": lauf["run"], "bis": ""}
    if eintrag["status"] == "in_arbeit" and eintrag["claim_agent"] and eintrag["claim_ablauf"] and kern.zeit_lesen(eintrag["claim_ablauf"]) > jetzt:
        return {"agent": eintrag["claim_agent"], "run": "", "bis": eintrag["claim_ablauf"]}
    return None


@kern.antwortet
def extern_abnehmen_mensch(mensch, eintrag_id, ref, grund):
    """E2b: `./firma story extern-abnehmen <S-n> --ref <commit> --grund "…" --mensch gruender`. Reihenfolge der Weigerungen: `nur_gruender_terminal` (Sparring,
    Agent, Stab-Sitzung, Weg des Architekten mit Dauerauftrag oder Vollmacht, ohne Terminal), `pflichtfeld_leer:ref`, `ref_ungueltig`, `pflichtfeld_leer:grund`,
    `text_zu_lang:grund`, `eintrag_unbekannt`, `nur_stories`, `status_falsch` (auch verworfen), `laeuft`. Schon abgenommen: DECIDED mit `unveraendert`, ohne
    zweiten Nachweis. Nachweis EXTERN_NACHWEIS mit {id, ref, grund, vorher}."""
    handlung_weg.nur_gruender_terminal(mensch, EXTERN_HANDLUNG)
    akteur = kern.mensch_pruefen(mensch)
    if not isinstance(ref, str) or not ref.strip():
        raise kern.Verweigert("pflichtfeld_leer:ref")
    if not EXTERN_REF.fullmatch(ref):
        raise kern.Verweigert("ref_ungueltig", erwartet="Commit: 7 bis 40 Zeichen 0-9a-f")
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if eintrag["ebene"] != "story":
            raise kern.Verweigert('nur_stories')
        if eintrag["status"] == "abgenommen":
            return {"id": eintrag_id, "status": "abgenommen", "unveraendert": True}
        if eintrag['status'] not in EXTERN_ABNEHMEN_VON or not uebergaenge.erlaubt('story', eintrag['status'], 'abgenommen', EXTERN_EREIGNIS):
            raise kern.Verweigert("status_falsch", status=eintrag["status"], erlaubt=list(EXTERN_ABNEHMEN_VON))
        hinderung = _extern_laeuft(db, eintrag)
        if hinderung:
            raise kern.Verweigert("laeuft", id=eintrag_id, **hinderung, ersatz="Warte, bis der Lauf endet oder der Claim abläuft; dann erneut.")
        vorher = eintrag["status"]
        db.execute("UPDATE eintraege SET status = 'abgenommen', abgenommen_von = ?, geaendert = ? WHERE id = ?", (akteur, kern.jetzt_iso(), eintrag_id))
        spur.uebergang(db, eintrag_id, vorher, "abgenommen", EXTERN_EREIGNIS)  # RS-13 (F-212): nur die Begleitzeile, keine neue Weigerung, kein Parameter
        planung.nach_abnahme(db, eintrag_id)  # dieselbe Wirkung auf Feature, Etappe und Planung wie `_abnehmen`
        kern.nachweis(EXTERN_NACHWEIS, {"id": eintrag_id, "ref": ref, "grund": sicherung.bereinigen(grund), "vorher": vorher}, akteur=akteur, db=db)
    geraeumt = werkstatt.raeumen([eintrag_id])  # wie `abnehmen`: nach der gespeicherten Buchung
    return {"id": eintrag_id, "status": "abgenommen", "vorher": vorher, "ref": ref, **({"arbeitsbaeume": geraeumt} if geraeumt else {})}


def extern_abnehmen_liste(mensch, kennungen, ref, grund):
    """E2b, Sammelaufruf: je Kennung ein eigener Aufruf von `extern_abnehmen_mensch`, in der Reihenfolge der Liste. Nach der ersten Weigerung endet er;
    `unveraendert` ist keine Weigerung. Liefert [(Kennung, Antwort)]."""
    ergebnisse_ = []
    for kennung in kennungen:
        antwort = extern_abnehmen_mensch(mensch, kennung, ref, grund)
        ergebnisse_.append((kennung, antwort))
        if antwort["status"] != "DECIDED":
            break
    return ergebnisse_


# --- S-1728: eine Einzelstory nach der Abnahme ihres Bündels schließen -----------------------------------------------------------------------------------
# Recht (Antwort des Gründers 28.12.2026): nur der T-PO der Einzelstory, nur für eine Story, die nachweislich in einem abgenommenen Bündel steckt. Schalter
# BUENDEL_SCHALTER, ausgeliefert aus. Ohne neuen Messlauf: Alle Belege hängen am abgenommenen Commit des Bündels, jeder fehlende hat seine eigene Weigerung.
# Welche Stories enthalten sind, steht nur im strukturierten Ergebnis eines Fachreviews des Bündels: `befunde` ist als Ganzes JSON
# {"enthaltene_stories": [{"story": "S-n", "kriterien": [{"schluessel": "k1", "version": 1, "fundstelle": "…", "urteil": "erfuellt"}]}]}.
# Freitext, `eingang` und eine bloße Erwähnung zählen nicht. Checked by: tests/test_buendel_schliessen.py.
BUENDEL_EREIGNIS = "buendel_schliessen"
BUENDEL_VON = ('in_arbeit', 'geprueft_team', 'geprueft_aussen')  # ohne wartet_mensch: das löst nur der Gründer
BUENDEL_URTEILE = ("erfuellt", "nicht_erfuellt", "offen")
BUENDEL_EIGENE_ROLLEN = ("T-PO", "Architekt", "Gruender")


def _buendel_vorfahr(produkt, vorfahr, nachfahr):
    """Steckt `vorfahr` in `nachfahr`? Ohne Ersatzobjekte; jeder git-Fehler zählt als nein."""
    return integration._git(integration._repo(produkt), *integration.OHNE_ERSATZ, "merge-base", "--is-ancestor", vorfahr, nachfahr).returncode == 0


def _buendel_zweig_kopf(produkt, story):
    """Der Kopf von story/<story> im Produkt, "" ohne Zweig."""
    antwort = integration._git(integration._repo(produkt), *integration.OHNE_ERSATZ, "rev-parse", "--verify", "-q", f"refs/heads/story/{story}")
    return antwort.stdout.strip() if antwort.returncode == 0 else ""


def _buendel_neue_commits(story, stand):
    """Produkte, deren Zweig story/<story> nicht auf dem berichteten Commit steht. Alle Produkte zählen: Ohne Bericht (`integration.abweichung`:
    nicht_berichtet) ist ein Zweig nur unschädlich, wenn er schon im Hauptzweig steckt."""
    neu = []
    for repo in sorted((kern.home() / "produkte").iterdir()):
        kopf = _buendel_zweig_kopf(repo.name, story) if (repo / ".git").exists() else ""
        if not kopf or kopf == stand.get(repo.name):
            continue
        zweig = integration.hauptzweig(repo.name)
        if repo.name in stand or not zweig or not _buendel_vorfahr(repo.name, kopf, f"refs/heads/{zweig}"):
            neu.append(repo.name)
    return neu


def _buendel_enthaltene(db, buendel, staende, nennungen):
    """Die Stories, deren Autoren das Bündel nicht prüfen: alle, die ein Fachreview nennt, und jede, deren berichteter Commit im abgenommenen Commit steckt und
    die noch offen oder über dieses Bündel geschlossen ist. So greift die Sperre auch, wenn der Prüfer seine eigene Story weglässt."""
    enthalten = set().union(*(set(s) for _, s in nennungen))
    for z in db.execute("SELECT s.story, s.produkt, s.commit_hash FROM berichtsstaende s JOIN eintraege e ON e.id = s.story AND e.runde = s.runde "
                        "WHERE s.story != ? AND (e.status NOT IN ('abgenommen', 'verworfen') "
                        "OR EXISTS (SELECT 1 FROM kriterium_ergebnisse k WHERE k.eintrag = e.id AND k.bezug = ?))",
                        (buendel["id"], buendel["id"])).fetchall():
        if z["story"] not in enthalten and z["produkt"] in staende and _buendel_vorfahr(z["produkt"], z["commit_hash"], staende[z["produkt"]]):
            enthalten.add(z["story"])
    return enthalten


def _buendel_mitwirkende(db, story):
    """Wer zur Story berichtet, sie gezogen oder den Claim hat: dieselbe Regel wie für den Prüfer der Story (`fachreview.ausgeschlossen`)."""
    zeile = db.execute("SELECT id, claim_agent FROM eintraege WHERE id = ?", (story,)).fetchone()
    return fachreview.ausgeschlossen(db, zeile or {"id": story, "claim_agent": None})


def _buendel_rolle(k):
    """Wer das Kriterium misst. Zuerst `kern.misst_aussen` (Feld oder Text), wie bei `abnehmen`; ohne Angabe der T-PO bei Abnahmenotiz, urteil und zahl."""
    rolle = kern.misst_aussen(k) or k["misst"] or ("T-PO" if k["ort"] == "abnahmenotiz" or k["pruefart"] in T_PO_PRUEFARTEN else "")
    return "Gruender" if k["ort"] == "aussenschritt" and rolle not in BUENDEL_EIGENE_ROLLEN else rolle


def _buendel_nennungen(db, buendel, staende):
    """[(Fachreview-Zeile, {story: {schluessel: Angabe}})] der ok-Reviews der Runde des Bündels, deren Commit im abgenommenen Commit steckt, älteste zuerst.
    Ein Ergebnis, das nicht genau die Form hat, nennt nichts (fail-closed). Nennt es eine Story oder eines ihrer Kriterien doppelt, steht dort None
    statt der Angaben: Sonst verdeckte die zweite Angabe die erste, auch ein nicht_erfuellt. Die anderen Stories bleiben schließbar (k3)."""
    gefunden = []
    for z in db.execute("SELECT * FROM fachreviews WHERE story = ? AND runde = ? AND ergebnis = 'ok' ORDER BY rowid", (buendel["id"], buendel["runde"])):
        if z["produkt"] not in staende or not _buendel_vorfahr(z["produkt"], z["commit_hash"], staende[z["produkt"]]):
            continue
        try:
            liste = json.loads(z["befunde"])["enthaltene_stories"]
            stories = {}
            for s in liste:
                angaben = {k["schluessel"]: k for k in s["kriterien"]}
                stories[s["story"]] = None if s["story"] in stories or len(angaben) != len(s["kriterien"]) else angaben
        except (ValueError, KeyError, TypeError):
            continue
        gefunden.append((z, stories))
    return gefunden


def _buendel_belege(db, m, buendel):
    """k1: die Belege am Bündel. Liefert {produkt: commit} des abgenommenen Stands."""
    if buendel["ebene"] != "story" or buendel["status"] != "abgenommen":
        raise kern.Verweigert("buendel_nicht_abgenommen", buendel=buendel["id"], status=buendel["status"])
    staende = integration.berichtet(db, buendel)
    fehlt = sorted(p for p, c in staende.items()
                   if not integration.hauptzweig(p) or not _buendel_vorfahr(p, c, f"refs/heads/{integration.hauptzweig(p)}"))
    if not staende or fehlt:
        raise kern.Verweigert("buendel_nicht_im_hauptzweig", buendel=buendel["id"], produkte=fehlt)
    for produkt, commit in sorted(staende.items()):
        for pid in messlauf.pflicht_am_buendel(m, produkt):
            lauf = messlauf._voll_gemessen(db, produkt, commit, pid)  # nur voll, selbst gemessen, ohne Auswahl
            if lauf is None or lauf["zustand"] != "gruen":
                raise kern.Verweigert("buendel_messung_fehlt", buendel=buendel["id"], produkt=produkt, commit=commit, pruefung=pid)
            zeile = db.execute("SELECT befund FROM messlaeufe WHERE id = ?", (lauf["id"],)).fetchone()
            try:
                uebersprungen = json.loads(zeile["befund"])["uebersprungen"]
            except (ValueError, KeyError, TypeError):
                uebersprungen = None
            if uebersprungen != 0:
                raise kern.Verweigert("buendel_messung_uebersprungen", buendel=buendel["id"], messlauf=lauf["id"], pruefung=pid, uebersprungen=uebersprungen)
    for stufe, grund in (("team", "buendel_teampruefung_fehlt"), ("aussen", "buendel_aussenpruefung_fehlt")):
        if not db.execute("SELECT 1 FROM pruefungen WHERE eintrag = ? AND runde = ? AND stufe = ?", (buendel["id"], buendel["runde"], stufe)).fetchone():
            raise kern.Verweigert(grund, buendel=buendel["id"])
    return staende


def _buendel_einzelstory(db, eintrag, wer, staende, buendel, baeume):
    """k2: Die Einzelstory ist unverändert im Bündel und an ihr ist nichts offen. Liefert ihren berichteten Stand."""
    bericht = db.execute("SELECT runde, ts FROM berichte WHERE eintrag = ? AND fertig = 1 ORDER BY rowid DESC LIMIT 1", (eintrag["id"],)).fetchone()
    if bericht is None:
        raise kern.Verweigert("bericht_fehlt", id=eintrag["id"])
    if bericht["runde"] != eintrag["runde"]:
        raise kern.Verweigert("bericht_alte_runde", id=eintrag["id"], bericht_runde=bericht["runde"], runde=eintrag["runde"])
    if eintrag["status"] not in BUENDEL_VON:
        raise kern.Verweigert("status_falsch", status=eintrag["status"], erlaubt=list(BUENDEL_VON))
    stand = integration.berichtet(db, eintrag)
    neu = _buendel_neue_commits(eintrag["id"], stand)
    if neu:
        raise kern.Verweigert("neuer_commit", id=eintrag["id"], produkte=neu)
    # wie `_stand_pruefen`; ein geräumter Arbeitsbaum hält nicht an, der berichtete Commit wird unten am Bündel geprüft
    unterschiede = [u for u in integration.abweichung(db, eintrag, baeume) if not u.endswith(":arbeitsbaum_fehlt")]
    if unterschiede:
        raise kern.Verweigert("stand_geaendert", id=eintrag["id"], unterschiede=unterschiede)
    draussen = sorted(p for p, c in stand.items() if p not in staende or not _buendel_vorfahr(p, c, staende[p]))
    if not stand or draussen:
        raise kern.Verweigert("commit_nicht_im_buendel", id=eintrag["id"], buendel=buendel, produkte=draussen)
    spaeter = [k["schluessel"] for k in _kriterien_aktuell(db, eintrag["id"]) if k["ts"] > bericht["ts"]]
    if spaeter:
        raise kern.Verweigert("kriterium_fassung_geaendert", id=eintrag["id"], kriterien=spaeter)
    if eintrag["claim_agent"] and eintrag["claim_ablauf"] and kern.zeit_lesen(eintrag["claim_ablauf"]) > kern.jetzt():
        raise kern.Verweigert("claim_lebt", id=eintrag["id"], agent=eintrag["claim_agent"], bis=eintrag["claim_ablauf"])
    lauf = db.execute("SELECT agent, run FROM sperren WHERE gegenstand = ? AND ablauf > ? AND agent != ?", (eintrag["id"], kern.jetzt_iso(), wer["id"])).fetchone()
    if lauf:
        raise kern.Verweigert("laeuft", id=eintrag["id"], agent=lauf["agent"], run=lauf["run"])
    messung = messlauf.offen_an(db, eintrag["id"])
    if messung:
        raise kern.Verweigert("messlauf_offen", id=messung)
    _kein_einwand(db, eintrag)
    _kein_antrag_offen(db, eintrag["id"])
    antrag = db.execute("SELECT id FROM verwerf_antraege WHERE eintrag = ? AND status = 'offen'", (eintrag["id"],)).fetchone()
    if antrag:
        raise kern.Verweigert("verwerf_antrag_offen", id=eintrag["id"], antrag=antrag["id"])
    schritt = aussen.offen_an(db, eintrag["id"])
    if schritt:
        raise kern.Verweigert("aussenschritt_offen", aussenschritt=schritt)
    vorgaengerinnen = planung.vorgaenger_offen(db, eintrag["id"])
    if vorgaengerinnen:
        raise kern.Verweigert("vorgaenger_offen", vorgaengerinnen=vorgaengerinnen)
    _kante_haelt(db, eintrag)
    if mergequeue.ist_release(db, eintrag):  # S-1741: die Gegenmessung (S-1312) am Commit des Bündels, nur lesend
        offen = messlauf.release_gegenmessung_am_commit(db, staende)
        if offen:
            raise kern.Verweigert(messlauf.RELEASE_PFLICHT, offen=offen,
                                  ersatz="Am Commit des Bündels ist die Gegenmessung offen oder abweichend. Schließe nach ihrem Ende (`messlaeufe`), "
                                         "sonst nimm die Story auf dem gewöhnlichen Weg ab.")
    return stand


def _buendel_urteile(db, eintrag, buendel, staende, messungen):
    """k3: je aktuellem Kriterium der Einzelstory (Kriterium, Status, Beleg, Wert, eigene Messung). Verweigert, was nicht erfüllt, nicht einzeln beurteilt
    oder ohne das eigene Ergebnis von T-PO, Architekt oder Gruender ist."""
    alle = _buendel_nennungen(db, buendel, staende)
    nennungen = [(z, s) for z, s in alle if eintrag["id"] in s]
    if not nennungen:
        raise kern.Verweigert("buendel_nennt_story_nicht", id=eintrag["id"], buendel=buendel["id"],
                              ersatz="Das Fachreview des Bündels nennt sie in `befunde` als JSON unter enthaltene_stories.")
    doppelt = [z["id"] for z, s in nennungen if s[eintrag["id"]] is None]
    if doppelt:
        raise kern.Verweigert("buendel_nennung_doppelt", id=eintrag["id"], buendel=buendel["id"], fachreviews=doppelt)
    review, stories = nennungen[-1]
    fremd = sorted(s for s in _buendel_enthaltene(db, buendel, staende, alle) if review["agent"] in _buendel_mitwirkende(db, s))
    if fremd or review["agent"] in _buendel_mitwirkende(db, buendel["id"]):
        raise kern.Verweigert("fachreview_von_autor", fachreview=review["id"], agent=review["agent"], stories=fremd)
    angaben = stories[eintrag["id"]]
    # jedes Review zählt, nicht nur das jüngste
    abgelehnt = {name for _, s in nennungen for name, a in s[eintrag["id"]].items() if a.get("urteil") == "nicht_erfuellt"}
    bisher = ergebnisse_mit_sperre(db, eintrag["id"])  # wie `abnehmen`: ein nicht abgelöstes nicht_erfuellt sperrt
    architekt = {k["schluessel"] for k in _architekt_offen(db, eintrag)}
    messungen = messungen or {}
    urteile, gemessen, fehlt = [], set(), []
    for k in _kriterien_aktuell(db, eintrag["id"]):
        name, muss = k["schluessel"], k["stufe"] not in ("soll", "kann")
        angabe = angaben.get(name)
        if angabe is None and muss:
            raise kern.Verweigert("muss_nicht_beurteilt", id=eintrag["id"], kriterium=name)
        if angabe is not None:
            if angabe.get("version") != k["version"]:
                raise kern.Verweigert("kriterium_fassung_geaendert", id=eintrag["id"], kriterien=[name])
            if angabe.get("urteil") not in BUENDEL_URTEILE or not str(angabe.get("fundstelle") or "").strip():
                raise kern.Verweigert("urteil_unvollstaendig", id=eintrag["id"], kriterium=name)
        urteil = angabe["urteil"] if angabe else bisher[name]["status"]
        if name in abgelehnt or "nicht_erfuellt" in (urteil, bisher[name]["status"]) or (muss and urteil != "erfuellt"):
            raise kern.Verweigert("kriterium_nicht_erfuellt", id=eintrag["id"], kriterium=name)
        rolle = _buendel_rolle(k)
        eigen = messungen.get(name) if rolle == "T-PO" else None
        if eigen is not None:
            if (not isinstance(eigen, dict) or eigen.get("status") != "erfuellt" or not str(eigen.get("beleg") or "").strip()
                    or (k["pruefart"] == "zahl" and not str(eigen.get("wert") or "").strip())):
                raise kern.Verweigert("messung_ungueltig", id=eintrag["id"], kriterium=name)
            gemessen.add(name)
            urteile.append((k, "erfuellt", str(eigen["beleg"]), str(eigen.get("wert") or ""), review))
            continue
        stelle = angabe["fundstelle"] if angabe else bisher[name]["beleg"]
        if rolle in BUENDEL_EIGENE_ROLLEN:  # auch bei soll und kann; für Architekt und Gründer zählt nur ihre Messung, wie in `abnahme_lage`
            if (bisher[name]["status"] != "erfuellt" or name in architekt
                    or (rolle != "T-PO" and bisher[name]["quelle"] not in ("messung", "aussenschritt"))):
                fehlt.append((rolle == "T-PO", name, rolle))  # erst alle Kriterien ansehen: ein nicht_erfuellt geht vor
                continue
            urteil, stelle = "erfuellt", f"{stelle}; eigenes Ergebnis {bisher[name]['ergebnis']} ({rolle})"  # das eigene Ergebnis bleibt nachvollziehbar
        urteile.append((k, urteil, str(stelle), bisher[name]["wert"], review))
    if fehlt:  # Architekt und Gründer vor dem T-PO, der mit dem Aufruf selbst misst
        _, name, rolle = min(fehlt)
        raise kern.Verweigert("eigenes_ergebnis_fehlt", id=eintrag["id"], kriterium=name, misst=rolle, alle=[n for _, n, _ in sorted(fehlt)])
    fremde = sorted(set(messungen) - gemessen)
    if fremde:
        raise kern.Verweigert("messung_nicht_offen", kriterien=fremde)
    return urteile


BUENDEL_WARTET = ("claim_lebt", "laeuft", "messlauf_offen", "aussenschritt_offen", "vorgaenger_offen",
                  "kriterium_antrag_offen", "verwerf_antrag_offen")  # vergeht von selbst oder durch andere


def buendel_weg(db, eintrag, baeume, m):
    """S-1728: Steckt die fertig berichtete Einzelstory schon in einem abgenommenen Bündel, das sie einzeln beurteilt? Dann schließt sie der T-PO mit
    `buendel_schliessen`; der Takt arbeitet sie nicht ein, gibt sie nicht zurück und misst sie nicht neu, und sie reserviert keinen Hauptzweig. Sonst bekäme
    ihr Zweig einen neuen Commit und sie wäre nicht mehr zu schließen. Liefert (bündel, "") für den Weckruf des T-PO, (bündel, grund), solange etwas anderes
    noch wartet, und None für den gewöhnlichen Weg: Schalter aus, kein solches Bündel, Belege fehlen, Stand oder Kriterien geändert, etwas nicht erfüllt, der
    T-PO ist selbst Autor, oder ein Ergebnis von Architekt oder Gründer fehlt ohne offenen Schritt (den legt erst die Außenprüfung an)."""
    if not schalter_an(BUENDEL_SCHALTER) or not eintrag["bericht_fertig"] or eintrag["status"] not in BUENDEL_VON:
        return None
    pakete = db.execute("SELECT * FROM eintraege e WHERE e.ebene = 'story' AND e.status = 'abgenommen' AND e.id != ? AND EXISTS (SELECT 1 FROM fachreviews f "
                        "WHERE f.story = e.id AND f.runde = e.runde AND f.ergebnis = 'ok' AND instr(f.befunde, 'enthaltene_stories') AND instr(f.befunde, ?)) "
                        "ORDER BY e.rowid DESC", (eintrag["id"], json.dumps(eintrag["id"]))).fetchall()
    po = m["teams"][eintrag["team"]]["po_agent"]
    for paket in pakete:
        if po in _autoren(db, eintrag["id"]) | _autoren(db, paket["id"]):
            continue
        wartet = ""
        try:
            staende = _buendel_belege(db, m, paket)
            try:
                _buendel_einzelstory(db, eintrag, {"id": po}, staende, paket["id"], baeume)
            except kern.Verweigert as fehler:
                laeuft = fehler.grund == messlauf.RELEASE_PFLICHT and all(o["stand"] == "offen" for o in fehler.daten["offen"])  # S-1741
                if fehler.grund not in BUENDEL_WARTET and not laeuft:
                    raise
                wartet = fehler.grund
            _buendel_urteile(db, eintrag, paket, staende, None)
        except kern.Verweigert as fehler:
            if fehler.grund != "eigenes_ergebnis_fehlt" or (fehler.daten["misst"] != "T-PO" and not wartet):  # der T-PO misst mit dem Aufruf selbst
                continue
        return paket["id"], wartet
    return None


@kern.werkzeug("S-1728: eine eigene Einzelstory als erledigt buchen, die nachweislich in einem abgenommenen Bündel steckt. Nur der T-PO der Einzelstory, ohne neuen "
               "Messlauf. buendel: die Bündel-Story (abgenommen, im Hauptzweig, alle Pflicht-Suiten samt org-linux und org-linux-voll grün ohne Auswahl und "
               "Übersprung, Team- und Außenprüfung). Ihr Fachreview nennt die enthaltenen Stories in befunde als JSON {enthaltene_stories: [{story, "
               "kriterien: [{schluessel, version, fundstelle, urteil}]}]}. messungen: für Kriterien, die der T-PO misst, {schlüssel: {status, wert, beleg}}. "
               "Ausgeschaltet, bis der Gründer buendel_schliessen einschaltet (buendel_schliessen_aus).")
@detail.ohne_zitat
def buendel_schliessen(eintrag_id: str, buendel: str, messungen: dict = None):
    m = kern.modell()
    wer = kern.ich(m)
    if not schalter_an(BUENDEL_SCHALTER):
        raise kern.Verweigert("buendel_schliessen_aus", schluessel=BUENDEL_SCHALTER, ersatz="./firma k9 schalten buendel_schliessen an (nur der Gründer)")
    kern.pflicht(eintrag_id=eintrag_id, buendel=buendel)
    baeume = prueflauf.koepfe(eintrag_id)  # Git außerhalb der Transaktion
    with kern.transaktion() as db:
        eintrag = _eintrag(db, eintrag_id)
        if eintrag["ebene"] != "story":
            raise kern.Verweigert("nur_stories")
        if not kern.ist_team_po(wer["id"], eintrag["team"], m):
            raise kern.Verweigert("nur_po_des_teams")
        if eintrag_id == buendel:
            raise kern.Verweigert("buendel_ist_die_story", id=eintrag_id)
        paket = _eintrag(db, buendel)
        if wer["id"] in _autoren(db, eintrag_id) | _autoren(db, buendel):
            raise kern.Verweigert("ersteller_nimmt_nicht_ab")
        staende = _buendel_belege(db, m, paket)
        _buendel_einzelstory(db, eintrag, wer, staende, buendel, baeume)
        urteile = _buendel_urteile(db, eintrag, paket, staende, messungen)
        if messungen and not kern.messwerkzeug_erlaubt("T-PO", "abnehmen"):  # S-445: die Messung des T-PO ist Teil seiner Abnahme
            raise kern.Verweigert("messwerkzeug_ausserhalb", misst="T-PO", werkzeug="abnehmen")
        produkt, commit = ",".join(sorted(staende)), ",".join(staende[p] for p in sorted(staende))
        kennungen = {}
        for k, status, stelle, wert, review in urteile:
            beleg = f"Bündel {buendel}, Commit {commit}, Fachreview {review['id']}: {stelle}"[:ergebnisse.TEXT_MAX]
            kennungen[k["schluessel"]] = ergebnisse.ergebnis_schreiben(db, eintrag_id, k["schluessel"], status, "abnahme", beleg, wer["id"], wert=wert,
                                                                       bezug=buendel, produkt=produkt, commit_hash=commit, version=k["version"])["id"]
        vorher = eintrag["status"]
        db.execute("UPDATE eintraege SET status = 'abgenommen', abgenommen_von = ?, geaendert = ? WHERE id = ?", (wer["id"], kern.jetzt_iso(), eintrag_id))
        spur.uebergang(db, eintrag_id, vorher, "abgenommen", BUENDEL_EREIGNIS)
        for tabelle in ("merge_warteschlange", "merge_reservierungen", "merge_kurz", "merge_release", "bericht_vormerkungen"):  # der Platz in der Warteschlange endet
            db.execute(f"DELETE FROM {tabelle} WHERE story = ?", (eintrag_id,))
        planung.nach_abnahme(db, eintrag_id)
        kern.nachweis("backlog.buendel_schliessen", {"id": eintrag_id, "buendel": buendel, "commits": staende, "vorher": vorher, "ergebnisse": kennungen}, db=db)
    geraeumt = werkstatt.raeumen([eintrag_id])
    return {"id": eintrag_id, "status": "abgenommen", "buendel": buendel, "ergebnisse": kennungen, **({"arbeitsbaeume": geraeumt} if geraeumt else {})}


WERKZEUGE = [*WERKZEUGE, buendel_schliessen]  # S-1728: nur der T-PO der Einzelstory, ausgeschaltet bis zum Schalter des Gründers


# --- Eintrag 048: verwerfen, nur ein Mensch -------------------------------

MARKEN_DES_TAKTS = ("budget:", "zielbudget:")  # hängen an Einheit und Ziel, nicht an einem Eintrag; der Takt räumt sie selbst


# --- 0.13.0, Block 1 (e046-9): Gilt eine gemeldete Zeile in takt_versuche noch? Für `takt.ohne_wirkung`, `./firma status` und die Ampel. ---

MELDEMARKEN_STORY = ("einwand:", "fachreviewer:", "umsetzer:", "fachregel:", "pruefzelle_fehlt:",  # <Präfix><Story>:<Runde>, je Story und Runde einmal gemeldet; pruefzelle_fehlt: Prüfung zu 0.13.0
                     "ziehsperre:")  # S-539: <Präfix><Story>:<Runde>:<Grund>; der Takt räumt sie auch, sobald der Grund weg ist
MELDEMARKEN = (*MELDEMARKEN_STORY, "hauptzweig:", "gitkonfig:", "prueflauf_infra:",  # gemeldete Fälle ohne eigene Arbeit; der Takt räumt sie je Durchgang
               "ziehdaten:",  # S-539, S-524: eine Meldung je Datei der Plattform und Grund (`planung.ZIEHEN_DATEN`)
               "gitobjekte:",  # Nachprüfung zu 0.13.0, N-1 (`integration.OBJEKTE_MARKE`)
               "fsckzeit:")  # S-672 (`integration.ZEIT_MARKE`): bleibt, bis ein fsck vollständig läuft
# Zähler ohne Meldung, nie eine Sperre: Die Notbremse (`takt.NOTBREMSE_MARKE`) zeigen Status und Ampel aus `laufzeit/notbremse.json`.
OHNE_ANZEIGE = ("notbremse:", "rueckgabe:", "aussen_geweckt:", "aussen_erinnert:", "aussen_protokoll:",  # Block 4: Tagesprotokoll des Architekten
                "aussen_messbar:", "aussen_verworfen:",  # Prüfung zu 0.13.0 (R2-3, R2-6): Zeitpunkt und Meldung, keine Sperre
                "repack:",  # S-672: Tag des letzten `git repack -d` je Produkt, keine Sperre
                "nebenher:", "tagesblatt:",  # 0.15.0 (o0150-d13): Fehlerzähler von takt._nebenher und Marke des Tagesblatts, keine Arbeit, keine Ampel
                "systemblick_einheit:",  # 0.16.0, Baustein 2: Weckruf je Planung und Einheit (`systemblick.MARKE`), keine Ampel
                "zielblick_einheit:",  # 0.16.6, OPL-51 (E-3): Weckruf je Planung, Etappe und Einheit (`zielblick.MARKE`), keine Ampel
                "weckbremse:")  # S-461: Weckzähler je Story und Agent (`weckregeln.BREMSE_MARKE`), eine Pause auf Zeit, keine Sperre


def marke_gilt(db, schluessel, stand):
    """Gilt eine gemeldete Zeile (Schlüssel, Zustand) noch? Meldemarke einer Story: nur, solange die Story nicht am Ende ist und ihre Runde gilt. Arbeit an
    einem Eintrag (`<art>:<agent>:<Eintrag>`): nur mit dem Zustand des Eintrags (`zustand`, auch mit Zusatz nach `|`, oder `weiter|…` beim Claim-Inhaber),
    nie am Ende. Eingang: nur, solange genau diese Nachrichten offen sind; retry: solange das Verb offen ist. Alles andere gilt, bis der Takt es räumt
    (lieber eine Zeile zu viel als eine verschwiegene Sperre). Liest nur Tabellen, kein git."""
    teile = schluessel.split(":")
    if schluessel.startswith(MELDEMARKEN_STORY):
        zeile = db.execute("SELECT status, runde FROM eintraege WHERE id = ?", (teile[1],)).fetchone() if len(teile) >= 3 else None
        return zeile is not None and zeile["status"] not in ENDE and str(zeile["runde"]) == teile[2]
    if schluessel.startswith(MELDEMARKEN) or len(teile) < 3:
        return True
    art, agent, gegenstand = schluessel.split(":", 2)
    if art == "eingang":
        offen = [z["id"] for z in db.execute(f"SELECT id FROM nachrichten WHERE status = 'offen' AND decke = 'auto' AND an = ? AND {bus.MIT_JOURNAL} ORDER BY id", (agent,))]
        return stand == ",".join(bus.weckende(db, offen))  # S-419 (R-5): wie der Zustand der Arbeit im Takt
    if art == "retry":
        verb = db.execute("SELECT status FROM verben WHERE id = ?", (gegenstand.split(":", 1)[-1],)).fetchone()
        return verb is None or verb["status"] == "offen"
    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (gegenstand,)).fetchone()
    if eintrag is None:
        return True
    if eintrag["status"] in ENDE:
        return False
    aktuell = zustand(eintrag)
    return stand == aktuell or stand.startswith(aktuell + "|") or stand == f"weiter|{eintrag['status']}|{eintrag['runde']}|{eintrag['fence']}"


def gemeldet_aktuell(db):
    """Schlüssel der gemeldeten Zeilen in takt_versuche, die noch gelten (`marke_gilt`), ohne die Notbremse; mit budget:, zielbudget: und Meldemarken."""
    return [z["schluessel"] for z in db.execute("SELECT schluessel, zustand FROM takt_versuche WHERE gemeldet = 1 ORDER BY schluessel").fetchall()
            if not z["schluessel"].startswith(OHNE_ANZEIGE) and marke_gilt(db, z["schluessel"], z["zustand"])]


def _nachfahren(db, kennung):
    return kern.zeilen(db.execute(
        """WITH RECURSIVE baum(id) AS (SELECT id FROM eintraege WHERE parent = ? UNION SELECT e.id FROM eintraege e JOIN baum b ON e.parent = b.id)
           SELECT e.* FROM eintraege e JOIN baum b ON e.id = b.id ORDER BY e.id""", (kennung,)))


def _laeuft(db, eintraege, claim_frei=""):
    """Eintrag 048, 0.13.0 Block 8: Hindert gerade Arbeit an einem betroffenen Eintrag? Erst die Sperre eines aktiven Laufs an irgendeinem der Einträge,
    dann ein lebender Claim ohne fertigen Bericht. Liefert die erste Hinderung {eintrag, agent, run, bis} (bei einem Claim ohne Lauf `run` leer und `bis`
    gesetzt) oder None. `claim_frei`: Der lebende Claim dieses Agenten hindert nicht (Ausführung einer Vormerkung); seine Sperre hindert weiter."""
    jetzt, jetzt_iso = kern.jetzt(), kern.jetzt_iso()
    for zeile in eintraege:
        lauf = db.execute("SELECT agent, run FROM sperren WHERE gegenstand = ? AND ablauf > ? ORDER BY agent", (zeile["id"], jetzt_iso)).fetchone()
        if lauf:
            return {"eintrag": zeile["id"], "agent": lauf["agent"], "run": lauf["run"], "bis": ""}
    for zeile in eintraege:
        if (zeile["status"] in ("gezogen", "in_arbeit") and not zeile["bericht_fertig"] and zeile["claim_agent"] and zeile["claim_ablauf"]
                and zeile["claim_agent"] != claim_frei and kern.zeit_lesen(zeile["claim_ablauf"]) > jetzt):
            return {"eintrag": zeile["id"], "agent": zeile["claim_agent"], "run": "", "bis": zeile["claim_ablauf"]}
    return None


def fortsetzungen_frisch(db, kennungen, seit=""):
    """0.13.0, Block 8 (VW-7): Fortsetzungen an diesen Stories, nach denen noch kein Lauf an der Story abgeschlossen ist. Ereignisbasiert, kein Kalendertag.
    Abgeschlossen heißt: gebucht in `laeufe`, ohne Fehler (ein Lauf, der an Anmeldung oder Kontingent scheiterte, hat die Entscheidung nicht umgesetzt) und
    gestartet nach der Fortsetzung; dieselbe Sekunde zählt nicht, wie beim Deckel. `seit`: nur Fortsetzungen danach (Ausführung einer Vormerkung).
    Liefert [{id, story, von, ts}] in der Reihenfolge des Anlegens."""
    if not kennungen:
        return []
    platz = ",".join("?" * len(kennungen))
    return kern.zeilen(db.execute(
        f"""SELECT f.id, f.story, f.von, f.ts FROM fortsetzungen f WHERE f.story IN ({platz}) AND f.ts > ?
            AND NOT EXISTS (SELECT 1 FROM laeufe l WHERE l.story = f.story AND l.is_error = 0 AND l.start > f.ts) ORDER BY f.rowid""", (*kennungen, seit)))


def _marken_loeschen(db, kennungen):
    """Marken des Takts an verworfenen Einträgen (`umsetzung::<S>`, `rueckgabe:<S>:<ut>`, `einwand:<S>:<runde>` und alle anderen mit der Kennung).
    Sonst zeigten `./firma status` und die Ampel sie für immer als „ohne Wirkung“."""
    weg = sorted(z["schluessel"] for z in db.execute("SELECT schluessel FROM takt_versuche").fetchall()
                 if not z["schluessel"].startswith(MARKEN_DES_TAKTS) and set(z["schluessel"].split(":")) & set(kennungen))
    for schluessel in weg:
        db.execute("DELETE FROM takt_versuche WHERE schluessel = ?", (schluessel,))
    return weg


def _eltern_ohne_abgenommene(db, eintrag):
    """Der Elterneintrag, wenn jetzt jedes seiner Kinder am Ende ist und keines abgenommen: Ihn nimmt niemand mehr ab, Gruender verwirft ihn selbst."""
    eltern = db.execute("SELECT id, status FROM eintraege WHERE id = ?", (eintrag["parent"] or "",)).fetchone()
    if eltern is None or eltern["status"] in ENDE:
        return []
    kinder = [z["status"] for z in db.execute("SELECT status FROM eintraege WHERE parent = ?", (eltern["id"],))]
    return [eltern["id"]] if all(s in ENDE for s in kinder) and "abgenommen" not in kinder else []


def _verwerfen_melden(db, akteur, eintrag_id, verwerfung, betroffen, m, auftrag=None):
    """Je eine Nachricht mit Decke ask an Stab, E-PO und T-PO der betroffenen Einträge, nur mit Kennungen. Sie weckt nicht; wer sie liest, weiß,
    warum Arbeit daran endet. Den Grund liest er in `lesen`. S-732: Mit `auftrag` (Weg des Architekten) nennt der Text ihn und die Grundlage; Absender bleibt
    `akteur`."""
    teams = {z["team"] for z in betroffen if z["team"]} | {t for z in betroffen if z["ebene"] == "feature" for t in planung._feature_teams(db, z["id"])}
    e_po = planung.einheiten(m)
    an = ["stabs-agent", *sorted({e_po[z["einheit"]] for z in betroffen if z["einheit"] in e_po}),
          *sorted({m["teams"][t]["po_agent"] for t in teams if m["teams"].get(t, {}).get("po_agent")})]
    wer = kern.zuschreibung_architekt(auftrag) or "von " + {"mensch:gruender": "Gruender", "mensch:sparring": "das Sparring"}.get(akteur, akteur)
    text = (f"{eintrag_id} ist verworfen, {wer} ({verwerfung}). Verworfen sind {', '.join(z['id'] for z in betroffen)}; Abgenommenes bleibt. "
            "Der Takt vergibt daran keine Arbeit mehr. Den Grund liest du mit `lesen` unter verwerfung. Offene Nachrichten dazu schließt du mit `erledigen`. Du musst nichts tun.")
    return [bus.systemnachricht(db, akteur, empfaenger, "info.system.notice", eintrag_id, text, decke="ask") for empfaenger in dict.fromkeys(an)]


def _befehl_verwerfen(eintrag_id, mensch, *flags):
    return f"./firma verwerfen {eintrag_id} --grund \"…\"{''.join(' ' + f for f in flags)} --mensch {mensch}"


def zielkriterien_ohne_traeger(db, kennungen):
    """S-613 (N-12 Teil 2): Die gemessenen Zielkriterien `<Z|E>:<Schlüssel>`, die nach dem Verwerfen von `kennungen` ohne Träger offen blieben. Gemessen heißt:
    ein Muss (auch leere Stufe) an einem Ziel oder Epic, das nicht am Ende ist, mit Messweg außen (`kern.misst_aussen`, daraus entsteht der Messschritt am
    Ziel), nicht `erfuellt`, in einer freigegebenen Planung mit Zielkette pflicht (davor halten `einheit_fertig`, Antrag und Erteilung die Lücke) und weder
    zurückgestellt noch im Antrag zur Zurückstellung vorgemerkt. Es bliebe offen, wenn ein betroffener Eintrag es heute trägt (Träger-Zeile eines nicht
    verworfenen Eintrags mit passender Prüfart, wie `zielblick.abdeckung`) und danach keiner mehr. Steht das Ziel oder Epic selbst unter `kennungen`, endet es
    mit; das Verwerfen des Ziels bleibt der Ausweg. Liest nur. Checked by: tests/test_c_k9_retro.py (S613Verwerfen)."""
    import planpruefung  # spät: planpruefung importiert dieses Modul
    weg = set(kennungen)
    if not weg:
        return []
    platz = ",".join("?" * len(weg))
    codes = sorted({z["traeger"] for z in db.execute(f"SELECT traeger FROM kriterium_traeger WHERE eintrag IN ({platz})", sorted(weg))})
    offen = []
    for code in codes:
        teile = zielblick.traeger_lesen(code)
        if teile is None or teile[0] in weg:
            continue
        oben = db.execute("SELECT id, ebene, status FROM eintraege WHERE id = ?", (teile[0],)).fetchone()
        if oben is None or oben["ebene"] not in ("ziel", "epic") or oben["status"] in ENDE:
            continue
        k = {z["schluessel"]: z for z in zielblick._kriterien(db, oben["id"])}.get(teile[1])
        if k is None or (k["stufe"] or "") not in zielblick.MUSS or not kern.misst_aussen(k):
            continue
        if ergebnisse.ergebnisse_aktuell(db, oben["id"]).get(teile[1], {}).get("status") == "erfuellt":
            continue
        plan = planung.planung_von(db, oben["id"])
        if plan is None or plan["status"] != "freigegeben" or zielblick.modus(db, plan["id"]) != "pflicht":
            continue
        if code in zielblick.zurueckgestellt(db, plan["id"]) or code in planpruefung.vorgemerkt(planpruefung.listen_der_planung(db, plan["id"])):
            continue
        tragend = []
        for z in db.execute("SELECT t.eintrag, t.schluessel FROM kriterium_traeger t JOIN eintraege e ON e.id = t.eintrag "
                            "WHERE t.traeger = ? AND e.status != 'verworfen' ORDER BY t.eintrag, t.schluessel", (code,)).fetchall():
            fk = {x["schluessel"]: x for x in zielblick._kriterien(db, z["eintrag"])}.get(z["schluessel"])
            if not zielblick.pruefart_unpassend(fk["pruefart"] if fk else "", k["pruefart"]):
                tragend.append(z["eintrag"])
        if tragend and all(e in weg for e in tragend):
            offen.append(code)
    return offen


def _verwerfen_pruefen(db, mensch, eintrag_id, nach_lauf=False, trotz_fortsetzung=False, fortsetzungen_seit="", claim_frei=""):
    """Alle Prüfungen von `_verwerfen`, ohne zu schreiben, in dieser Reihenfolge: eintrag_unbekannt, status_falsch, ziel_liegt_zur_freigabe,
    planung_eingefroren, zielkriterium_ohne_traeger (S-613), laeuft, mit `nach_lauf` bereits_vorgemerkt, dann fortsetzung_frisch (außer `trotz_fortsetzung`). Mit `nach_lauf` ist `laeuft` keine
    Weigerung: Die Hinderung steht dann in `hindernis`, und der Aufrufer merkt vor. Liefert {eintrag, betroffen, bleiben, kennungen, frisch, hindernis}."""
    eintrag = _eintrag(db, eintrag_id)
    if eintrag["status"] in ENDE:
        raise kern.Verweigert("status_falsch", status=eintrag["status"])
    if eintrag["status"] == "onhold":  # S-460: onhold ist ein Endzustand ohne Ausgang (uebergaenge.json), ENDE bleibt, wie es ist
        raise kern.Verweigert("status_falsch", status=eintrag["status"])
    antrag = _zielfreigabe_offen(db, eintrag_id) if eintrag["ebene"] == "ziel" else None
    if antrag:
        raise kern.Verweigert("ziel_liegt_zur_freigabe", freigabe=antrag, ersatz=f"./firma freigabe ablehnen {antrag} --grund \"…\" --mensch gruender, dann verwerfen")
    plan = planung.planung_von(db, eintrag_id)
    if plan is not None and plan["status"] in planung.EINGEFROREN:
        ersatz = (f"./firma freigabe ablehnen {plan['freigabe']} --grund \"…\" --impuls schnitt --mensch gruender, dann verwerfen" if plan["status"] == "beantragt"
                  else f"./firma planung impuls {plan['id']} --grund \"…\" --art schnitt --mensch gruender, dann verwerfen")
        raise kern.Verweigert("planung_eingefroren", planung=plan["id"], status=plan["status"], ersatz=ersatz)
    nachfahren = _nachfahren(db, eintrag_id)
    betroffen = sorted([dict(eintrag), *(n for n in nachfahren if n["status"] not in ENDE and n["status"] != "onhold")], key=lambda z: z["id"])
    bleiben = sorted(n["id"] for n in nachfahren if n["status"] in ENDE or n["status"] == "onhold")
    kennungen = [z["id"] for z in betroffen]
    ohne_traeger = zielkriterien_ohne_traeger(db, kennungen)  # S-613 (N-12 Teil 2): vor `laeuft`, auch keine Vormerkung
    if ohne_traeger:
        raise kern.Verweigert("zielkriterium_ohne_traeger", kriterien=ohne_traeger,
                              ersatz="Erst trägt ein Feature, das bleibt, das Kriterium (`kriterium_traegt`, E-PO), oder Gruender stellt es für die Planung zurück "
                                     "(`./firma planung zurueckstellen`), oder Gruender verwirft das Ziel selbst (`./firma verwerfen <Z-n> --grund \"…\" --mensch gruender`).")
    frisch = fortsetzungen_frisch(db, kennungen, fortsetzungen_seit)
    hindernis = _laeuft(db, betroffen, claim_frei)
    if hindernis and not nach_lauf:
        # Block 8 (VW-8): wer gerade arbeitet, welcher Lauf, und welche Fortsetzung noch frisch ist; der Ersatz ist zuerst das Vormerken.
        flags = ("--nach-lauf", "--trotz-fortsetzung") if frisch else ("--nach-lauf",)
        if hindernis["run"]:
            ersatz = (f"{_befehl_verwerfen(eintrag_id, mensch, *flags)}: Der Takt verwirft, sobald der Lauf {hindernis['run']} endet. "
                      "Sonst warte, bis der Lauf endet; ./firma stop beendet ihn.")
        else:
            ersatz = (f"{_befehl_verwerfen(eintrag_id, mensch, *flags)}: Der Takt verwirft im nächsten Durchgang, der Claim von {hindernis['agent']} zählt dann nicht. "
                      f"Sonst warte bis zum Ablauf des Claims, oder der T-UT, T-AM oder T-PO gibt {hindernis['eintrag']} mit `zurueckgeben` frei; dann verwerfen.")
        if frisch:
            ersatz += (f" Frisch fortgesetzt ({', '.join(f['id'] for f in frisch)}), danach lief noch kein Lauf daran: --trotz-fortsetzung nur, wenn du diese "
                       "Entscheidung bewusst übersteuerst.")
        lauf = {"run": hindernis["run"], "agent": hindernis["agent"]} if hindernis["run"] else None
        raise kern.Verweigert("laeuft", eintrag=hindernis["eintrag"], agent=hindernis["agent"], **({"bis": hindernis["bis"]} if hindernis["bis"] else {}),
                              lauf=lauf, fortsetzungen=frisch, ersatz=ersatz)
    if hindernis:
        offen = db.execute("SELECT id FROM verwerfungen_vorgemerkt WHERE status = 'offen' AND eintrag = ? ORDER BY rowid", (eintrag_id,)).fetchone()
        if offen:
            raise kern.Verweigert("bereits_vorgemerkt", vormerkung=offen["id"], ersatz="Der Takt verwirft nach dem Lauf; `./firma status` zeigt die Vormerkung.")
    if frisch and not trotz_fortsetzung:
        flags = ("--nach-lauf", "--trotz-fortsetzung") if hindernis else ("--trotz-fortsetzung",)
        raise kern.Verweigert("fortsetzung_frisch", fortsetzungen=frisch,
                              ersatz=(f"{_befehl_verwerfen(eintrag_id, mensch, *flags)}: {', '.join(f['story'] + ' (' + f['id'] + ', ' + f['von'] + ')' for f in frisch)} "
                                      "ist fortgesetzt, danach lief noch kein Lauf daran. Verwirf nur, wenn du diese Entscheidung bewusst übersteuerst; "
                                      "sonst warte den nächsten Lauf ab."))
    return {"eintrag": eintrag, "betroffen": betroffen, "bleiben": bleiben, "kennungen": kennungen, "frisch": frisch, "hindernis": hindernis}


def _verwerfen(db, akteur, mensch, eintrag_id, grund, m, trotz_fortsetzung=False, fortsetzungen_seit="", claim_frei="", vormerkung="", pruefung=None,
               bestaetigung=None):
    """Wirkung des Verwerfens in der offenen Transaktion, für drei Wege: `verwerfen_mensch`, die Ausführung einer Vormerkung im Takt (Block 8, dann mit
    `claim_frei`, `fortsetzungen_seit` und `vormerkung`; Akteur bleibt der Mensch der Vormerkung) und `verwerfen_bestaetigen` (S-510). Erst alle Prüfungen (`_verwerfen_pruefen`, ohne zu schreiben),
    dann die Wirkung, der Nachweis zuletzt; danach nur noch das Ende des Zielvorgangs mit eigenem Nachweis (`zielphase.nach_ende`, S-554). S-510: Mit `bestaetigung` ({antrag, ersatz, beantragt_von}) hat der E-PO den Antrag eines T-PO bestätigt; die Kette
    trägt dann `backlog.verwerfen_bestaetigen` unter dem E-PO, nie die Art des Menschen. S-1670: Beim Neuschnitt ruft `planung` mit `bestaetigung` und dazu
    `zugestimmt_von` auf; `antrag` ist dann die Kennung D-n der Entscheidung des E-PO, die Kette steht unter dem T-PO und nennt den E-PO in `zugestimmt_von`. Offene Vormerkungen an jetzt verworfenen Einträgen sind überholt (`abgebrochen`, `bereits_verworfen`)."""
    p = pruefung or _verwerfen_pruefen(db, mensch, eintrag_id, trotz_fortsetzung=trotz_fortsetzung, fortsetzungen_seit=fortsetzungen_seit, claim_frei=claim_frei)
    eintrag, betroffen, bleiben, kennungen = p["eintrag"], p["betroffen"], p["bleiben"], p["kennungen"]
    platz = ",".join("?" * len(kennungen))
    ts = kern.jetzt_iso()
    # S-607 (G-61): vor dem Statuswechsel lesen, danach ist das Ziel nicht mehr offen nach Planung.
    ende = ({"vorher": eintrag["status"], "muss_offen": bool(_muss_offen(db, eintrag_id)), "nach_planung": bool(planung.offen_nach_planung(db, ziel=eintrag_id))}
            if eintrag["ebene"] == "ziel" else None)
    # fence, runde, bericht_fertig und abgenommen_von bleiben als Verlauf; der Claim fällt, damit auch der Zweig „abgelaufen“ von `ziehen` nicht greift.
    db.execute(f"UPDATE eintraege SET status = 'verworfen', claim_agent = NULL, claim_instanz = NULL, claim_ablauf = NULL, geaendert = ? WHERE id IN ({platz})",
               (ts, *kennungen))
    kennung = kern.neue_id(db, "VW")
    db.execute("INSERT INTO verwerfungen (id, eintrag, grund, mensch, betroffen, ts) VALUES (?, ?, ?, ?, ?, ?)", (kennung, eintrag_id, grund, mensch, json.dumps(kennungen), ts))
    abhaengigkeiten = planung.abhaengigkeiten_schliessen(db, [z["id"] for z in betroffen if z["ebene"] == "feature"], f"Feature verworfen ({kennung})", akteur)
    marken = _marken_loeschen(db, kennungen)
    aussenschritte = aussen.bei_verwerfen(db, kennungen, mensch, kennung)  # Prüfung zu 0.13.0 (R2-2): kein Go an Verworfenem
    antraege, kriterium_freigaben = _antraege_bei_verwerfen(db, kennungen, mensch, kennung)  # Prüfung zu 0.13.0 (R2-8)
    for zeile in betroffen:
        planung.geaendert(db, zeile)
    verben = [z["id"] for z in db.execute(f"SELECT id FROM verben WHERE status = 'offen' AND gegenstand IN ({platz}) ORDER BY ts, id", kennungen)]
    plan_neu = planung.nach_verwerfen(db, eintrag_id, kennung, m)
    eltern = _eltern_ohne_abgenommene(db, eintrag)
    # S-732: Führt der Takt eine Vormerkung aus, steht die Grundlage nur in der Zeile der Vormerkung.
    auftrag = kern.architekt_auftrag() or (kern.nachweis_zeile("backlog.verwerfen_vorgemerkt", vormerkung).get("auftrag") if vormerkung else None)
    nachrichten = _verwerfen_melden(db, akteur, eintrag_id, kennung, betroffen, m, auftrag=auftrag)
    ueberholt = [z["id"] for z in db.execute(f"SELECT id FROM verwerfungen_vorgemerkt WHERE status = 'offen' AND id != ? AND eintrag IN ({platz}) ORDER BY rowid",
                                             (vormerkung, *kennungen))]
    for kennung_v in ueberholt:  # Block 8: Ihr Eintrag ist jetzt verworfen, die Ausführung im Takt bräche sonst mit status_falsch ab und meldete es Gruender.
        db.execute("UPDATE verwerfungen_vorgemerkt SET status = 'abgebrochen', abbruch = 'bereits_verworfen', verwerfung = ?, erledigt = ? WHERE id = ?",
                   (kennung, ts, kennung_v))
    # S-510: Ein offener Antrag an einer jetzt verworfenen Story hat keinen Gegenstand mehr.
    db.execute(f"UPDATE verwerf_antraege SET status = 'ueberholt', entschieden = ? WHERE status = 'offen' AND eintrag IN ({platz})", (ts, *kennungen))
    if vormerkung:
        db.execute("UPDATE verwerfungen_vorgemerkt SET status = 'ausgefuehrt', verwerfung = ?, erledigt = ? WHERE id = ?", (kennung, ts, vormerkung))
    zusatz = {**({"vormerkung": vormerkung} if vormerkung else {}), **({"vormerkungen_ueberholt": ueberholt} if ueberholt else {}),
              **({"trotz_fortsetzung": [f["id"] for f in p["frisch"]]} if p["frisch"] else {}),
              **({"aussenschritte": aussenschritte} if aussenschritte else {}), **({"kriterium_antraege": antraege} if antraege else {}),
              **({"kriterium_freigaben": kriterium_freigaben} if kriterium_freigaben else {})}
    if ende is not None:
        abschlusscode.setzen(db, eintrag_id, "verworfen", akteur, **ende)
    wache = [f for f in eltern if planung._feature_teams(db, f)]  # Prüfung zu 0.13.0 (R2-5): Die Feature-Wache weckt ihre T-PO schon im nächsten Durchgang
    daten = {"id": kennung, "eintrag": eintrag_id, "betroffen": kennungen, "marken": marken, "abhaengigkeiten": abhaengigkeiten,
             "verben": verben, "nachrichten": nachrichten, "planung": plan_neu, **zusatz}
    if bestaetigung is not None:
        kern.nachweis("backlog.verwerfen_bestaetigen", {**daten, **bestaetigung}, akteur=akteur, db=db)
    else:
        kern.nachweis("backlog.verwerfen_mensch", daten, akteur=akteur, db=db)
    for zeile in betroffen:  # RS-12 (S-736): je Story eine Zeile, auch für Nachfahren, nach dem Nachweis des Verwerfens; der Claim ist mit dem UPDATE frei
        if zeile["ebene"] == "story":
            spur.uebergang(db, zeile["id"], zeile["status"], "verworfen", "verwerfen")
    if ende is not None:
        import zielphase  # spät, wegen der Ladereihenfolge
        zielphase.nach_ende(db, eintrag_id, "verworfen")  # S-554
    return {"id": kennung, "eintrag": eintrag_id, "status": "verworfen", "betroffen": kennungen, "bleiben": bleiben, "eltern_ohne_abgenommene": eltern,
            "verben_offen": verben, "abhaengigkeiten": abhaengigkeiten, "marken": marken, "planung": plan_neu, "nachrichten": nachrichten, **zusatz,
            **({"hinweis_wache": f"{', '.join(wache)} hat danach weder offene noch abgenommene Stories. Der Takt weckt im nächsten Durchgang die T-PO zum "
                                 f"Nachplanen (Feature-Wache). Soll es weg, verwirf es jetzt: ./firma verwerfen {wache[0]} --grund \"…\" --mensch {mensch}."}
               if wache else {}),
            **({"hinweis_aussen": f"Offene Außenschritte an Verworfenem: {', '.join(aussenschritte['offen'])}. Lehne sie ab: ./firma aussen ablehnen <AS-n> "
                                  f"--grund \"Bezug verworfen\" --mensch {mensch}."} if aussenschritte.get("offen") else {})}


def _antraege_bei_verwerfen(db, kennungen, mensch, verwerfung):
    """Prüfung zu 0.13.0 (R2-8): Offene Anträge auf ein geändertes Kriterium an Verworfenem sind abgelehnt (Grund „Story verworfen (VW-n)“, S-507: ebenso Feature und Ziel); liegt einer
    als Freigabe Art kriterium bei Gruender, ist auch sie abgelehnt, von dem Menschen, der verworfen hat. Sonst stünden eine Freigabe, die nur noch scheitert, und
    Bitten um Zustimmung im Eingang. In der offenen Transaktion. Liefert (Anträge, abgelehnte Freigaben); beide stehen im Nachweis des Verwerfens."""
    if not kennungen:
        return [], []
    marken = ",".join("?" * len(kennungen))
    offen = db.execute(f"SELECT * FROM kriterium_antraege WHERE status = 'offen' AND eintrag IN ({marken}) ORDER BY rowid", kennungen).fetchall()
    freigaben = []
    for antrag in offen:
        ebene = {"feature": "Feature", "ziel": "Ziel"}.get(_eintrag(db, antrag["eintrag"])["ebene"], "Story")
        grund = f"{ebene} verworfen ({verwerfung})"
        _antrag_schliessen(db, antrag, grund)
        if antrag["freigabe"] and db.execute("UPDATE freigaben SET status = 'abgelehnt', mensch = ?, grund = ?, vorher = '{}', entschieden = ?, weg = ?, akteur = ?, "
                                             "herkunft = ? WHERE id = ? AND status = 'offen'", (mensch, grund, kern.jetzt_iso(), kern.entscheidungsweg(),
                                                                                   fachtabellen.akteur("freigaben", "akteur", "freigabe.ablehnen"),
                                                                                   fachtabellen.herkunft("freigaben", "herkunft", "freigabe.ablehnen"),
                                                                                   antrag["freigabe"])).rowcount:
            freigaben.append(antrag["freigabe"])
    return [a["id"] for a in offen], freigaben


def _vormerken(db, akteur, mensch, eintrag_id, grund, p):
    """Block 8 (VW-8): Zeile VV-n in `verwerfungen_vorgemerkt` mit dem Lauf und dem Agenten, die hindern. Der Grund steht nur in der Tabelle, nie in der Kette."""
    hindernis = p["hindernis"]
    kennung = kern.neue_id(db, "VV")
    db.execute("INSERT INTO verwerfungen_vorgemerkt (id, eintrag, grund, mensch, run, agent, status, ts) VALUES (?, ?, ?, ?, ?, ?, 'offen', ?)",
               (kennung, eintrag_id, grund, mensch, hindernis["run"], hindernis["agent"], kern.jetzt_iso()))
    frisch = [f["id"] for f in p["frisch"]]
    daten = {"id": kennung, "eintrag": eintrag_id, "betroffen": p["kennungen"], "laeuft": hindernis["eintrag"], "run": hindernis["run"], "agent": hindernis["agent"],
             **({"trotz_fortsetzung": frisch} if frisch else {})}
    kern.nachweis("backlog.verwerfen_vorgemerkt", daten, akteur=akteur, db=db)
    lauf = f"der Lauf {hindernis['run']} von {hindernis['agent']} endet" if hindernis["run"] else f"kein Lauf mehr daran ist (der Claim von {hindernis['agent']} zählt nicht)"
    return {**daten, "status": "vorgemerkt",
            "weiter": (f"Der Takt verwirft {eintrag_id} im ersten Durchgang, nachdem {lauf}. Er weckt bis dahin niemanden an den betroffenen Einträgen. Scheitert es "
                       "(abgenommen, eingefroren, Zielfreigabe, neue Fortsetzung), ist nichts verworfen und du bekommst eine Nachricht. `./firma status` zeigt die Vormerkung.")}


def _verwerfen_binden(vorhanden):
    """VZ-1a, E-16 (E16-07): Ein freigegebenes Ziel verwirft auf dem Weg des Architekten niemand ohne wirksame Vollmacht. S-447: Ein genehmigtes Ziel steht im
    Eintrag auf `bereit` (`freigabe._wirken`), darum zählt `bereit` auf jedem Architektenweg, auch mit Chat-Klausel und Dauerauftrag. Am Terminal ohne Wirkung.
    Liefert, ob der Eintrag ein freigegebenes Ziel ist. Checked by: tests/test_notweg.py (Probeliste), tests/test_vollmacht_zeilen.py."""
    if vorhanden is None or vorhanden["ebene"] != "ziel" or vorhanden["status"] not in ("freigegeben", "bereit"):
        return False
    handlung_weg.architektenweg_pruefen("verwerfen.ziel_freigegeben")
    return True


def _dauerwort_verwerfen(db, eintrag_id, vorhanden):
    """U17s (k2 c, Vereinbarungen Abschnitt 8.4, „Verwerfungen als Folge“): Mit einem Dauerwort als Klausel (`kern.dauerwort_aktiv`) verwirft der Aufruf nur ein
    Feature, unter dem kein Eintrag mehr steht, der nicht verworfen ist (also keine offene und keine abgenommene Story). Sonst REFUSED
    `dauerwort_ausserhalb_8_4` mit `fall` und den Kennungen, die bleiben, vor jeder Wirkung. Ohne Dauerwort ohne Wirkung. Liest nur."""
    if not kern.dauerwort_aktiv():
        return
    if vorhanden is None or vorhanden["ebene"] != "feature":
        kern.dauerwort_verweigern("verwerfen", eintrag=eintrag_id, fall="nur_feature", ebene=vorhanden["ebene"] if vorhanden is not None else "")
    kinder = [z["id"] for z in db.execute("SELECT id FROM eintraege WHERE parent = ? AND status != 'verworfen' ORDER BY id", (eintrag_id,))]
    if kinder:
        kern.dauerwort_verweigern("verwerfen", eintrag=eintrag_id, fall="feature_mit_story", stories=kinder)


def _stab_sitzung_verwirft(vorhanden):
    """VZ-1b (B2), U17g (OPL-145, Gruender 13.12.): Führt E-16 das Verwerfen dieses Eintrags in der Stab-Sitzung? Das freigegebene Ziel wie bisher; Story und
    Feature in jedem Status, wenn ihre Handlung aus `handlung_weg.VERWERFEN_STAB_SITZUNG` auf einer Zeile mit Stab-Sitzung ja steht (E16-07). Abgenommenes
    und Verworfenes verweigert danach `_verwerfen_pruefen` wie im Terminal (`status_falsch`). Ein unbekannter Eintrag, ein Epic und jedes andere Ziel: nein.
    Liest nur die Tabelle, nie `architektenweg_pruefen`."""
    if vorhanden is None:
        return False
    if vorhanden["ebene"] == "ziel":
        return vorhanden["status"] == "freigegeben"
    handlung = handlung_weg.VERWERFEN_STAB_SITZUNG.get(vorhanden["ebene"])
    zeile = handlung_weg.zeile_fuer(handlung) if handlung else None
    return zeile is not None and zeile["id"] in handlung_weg.STAB_SITZUNG_JA


# S-693 (Z-38 A-k6, k6-Epic; F-178): Verwerfen eines Features durch den Architekten bei Neuplanung, hinter dem Schalter `prozesse.FEATURE_VERWERFEN_ARCHITEKT`,
# ausgeliefert aus. Grundlage ist ein gültiger Dauerauftrag mit `feature.verwerfen` im Umfang (DA-2 ist widerrufen; ein Dauerauftrag nur mit `verwerfen`, wie
# DA-1, deckt es nicht). Auslegung von „bei Neuplanung“: Das Ziel des Features ist nachgeplant (`ziel_nachplanen_mensch`, Zeile in `planung_ziele_verlauf`),
# und seine neue Planung ist nicht freigegeben (keine oder eine Planung vor der Freigabe). Die übrigen Sperren von `verwerfen_mensch` bleiben.
NEUPLANUNG_ZU = ("freigegeben", "abgeschlossen")  # Status der neuen Planung, in denen es keine Neuplanung mehr ist


def _neu_geplant(db, feature):
    """Ist das Ziel des Features nachgeplant und seine neue Planung nicht freigegeben? Liest nur."""
    ziel = planung._ziel_von(db, feature)
    if not ziel or db.execute("SELECT 1 FROM planung_ziele_verlauf WHERE ziel = ? LIMIT 1", (ziel,)).fetchone() is None:
        return False
    plan = planung.planung_von(db, feature["id"])
    return plan is None or plan["status"] not in NEUPLANUNG_ZU


def _feature_verwerfen_architekt(db, eintrag):
    """Unter einem Dauerauftrag, in der Transaktion von `verwerfen_mensch`: False, wenn der Schalter aus ist oder der Eintrag kein Feature ist (dann bleibt die
    Weigerung von 0.14.0 wörtlich gleich). Eingeschaltet an einem Feature: `ausserhalb_dauerauftrag` (der Dauerauftrag gilt nicht oder hat
    `feature.verwerfen` nicht im Umfang), `feature_ohne_neuplanung`; sonst True. Liest nur."""
    import dauerauftrag  # spät: dauerauftrag braucht die Vollmacht und den Bus
    import prozesse
    if eintrag["ebene"] != "feature" or prozesse.k6_schalter(db, prozesse.FEATURE_VERWERFEN_ARCHITEKT) is None:
        return False
    kennung = str((kern.architekt_auftrag() or {}).get("id") or "")
    zeile = db.execute("SELECT * FROM dauerauftraege WHERE id = ?", (kennung,)).fetchone()
    umfang = dauerauftrag._umfang_lesen(zeile) if zeile is not None else []
    jetzt = kern.jetzt()
    if (zeile is None or zeile["widerrufen"] or kern.zeit_lesen(zeile["beginn"]) > jetzt or (zeile["ende"] and kern.zeit_lesen(zeile["ende"]) <= jetzt)
            or dauerauftrag.FEATURE_VERWERFEN not in umfang):
        raise kern.Verweigert("ausserhalb_dauerauftrag", id=kennung, handlung=dauerauftrag.FEATURE_VERWERFEN, umfang=umfang, ersatz=dauerauftrag.ERSATZ_CHAT)
    if not _neu_geplant(db, eintrag):
        raise kern.Verweigert("feature_ohne_neuplanung", feature=eintrag["id"],
                              ersatz="Nur bei Neuplanung: Das Ziel ist nachgeplant (./firma ziel nachplanen), seine neue Planung ist nicht freigegeben.")
    return True


@kern.antwortet
def verwerfen_mensch(mensch, eintrag_id, grund, nach_lauf=False, trotz_fortsetzung=False):
    """Eintrag 048 (z8-4): Gruender oder das Sparring verwirft Ziel, Epic, Feature oder Story samt allen Nachfahren, die nicht am Ende sind; Abgenommenes bleibt.
    Verwerfen löscht keine Arbeit: Zweige, Notizen in der Werkstatt und Buchungen bleiben; saubere Arbeitsbäume räumt es danach (S-654, `werkstatt.raeumen`). `grund` steht nur in der Tabelle `verwerfungen` und in `lesen`, nie in der
    Kette. Verweigert, solange an einem betroffenen Eintrag Arbeit läuft, das Ziel zur Freigabe liegt oder die Planung eingefroren ist. Offene Verben daran
    schließt der Takt im nächsten Durchgang (anlass verworfen). Kein Werkzeug: Stab und Tandem melden es Gruender mit escalate.gruender, ein Team über seinen E-PO
    (`rahmen.verb` nimmt nur Stab und Tandem an; Prüfung zu 048).
    0.13.0, Block 8 (VW-7, VW-8): Eine frische Fortsetzung an einem betroffenen Eintrag verweigert `fortsetzung_frisch`, außer mit `trotz_fortsetzung`.
    `nach_lauf` gilt nur, wenn `laeuft` der einzige Hinderungsgrund ist: Dann entsteht eine Vormerkung VV-n, und der Takt verwirft nach dem Lauf. Ohne
    laufende Arbeit wirkt das Flag nicht, es wird gleich verworfen."""
    akteur = kern.mensch_pruefen(mensch)
    with kern.lesen() as db:  # S-447: die Bindung vor der Pflichtprüfung, damit die Probe mit leerem Grund `nur_gruender_terminal` zeigt
        _verwerfen_binden(db.execute("SELECT ebene, status FROM eintraege WHERE id = ?", (eintrag_id,)).fetchone())
    kern.pflicht(grund=grund)
    m = kern.modell()
    with kern.transaktion() as db:
        vorhanden = db.execute("SELECT ebene, status FROM eintraege WHERE id = ?", (eintrag_id,)).fetchone()
        _dauerwort_verwerfen(db, eintrag_id, vorhanden)  # U17s: mit Dauerwort nur ein Feature ohne offene und ohne abgenommene Story, vor allem anderen
        if kern.stab_sitzung_aktiv() and not _stab_sitzung_verwirft(vorhanden):
            # VZ-1b (B2): E-16 (Zeile E16-07) führt in der Sitzung das freigegebene Ziel und, seit U17g (OPL-145), Story und Feature; Epic und jeder
            # andere Status eines Ziels bleiben dem Terminal. Story und Feature prüft danach `_verwerfen_pruefen` genau wie im Terminal.
            raise kern.Verweigert("nur_mensch_im_eigenen_terminal", stab_sitzung="handlung_nicht_in_liste")
        unter_vollmacht = (kern.architekt_auftrag() or {}).get("art") == "vollmacht"
        # S-647: E16-07 führt nur das freigegebene Ziel, mehr trägt die Vollmacht nicht. Die Bindung noch einmal in der Transaktion: Der Status kann sich geändert haben.
        if not _verwerfen_binden(vorhanden) and unter_vollmacht:
            raise kern.Verweigert("nur_gruender_terminal", handlung="verwerfen", vollmacht="nur_freigegebenes_ziel",
                                  ersatz="Ohne Vollmacht: unter einem Dauerauftrag (nur Stories) oder mit Gruenders Wort im Chat.")
        if unter_vollmacht:  # S-665 (E7-f1): Unter Vollmacht ist es hier immer ein freigegebenes Ziel; für die Klasse in `info.gruender.entscheidung`
            import vollmacht  # spät, wegen der Ladereihenfolge
            vollmacht.merken(ziel_freigegeben=True)
        if (kern.architekt_auftrag() or {}).get("art") == "dauerauftrag" and _eintrag(db, eintrag_id)["ebene"] != "story":
            # 0.14.0, Teil K2: Der Dauerauftrag deckt „Stories verwerfen“ (Eintrag 058, Punkt 6). Ziel, Epic und Feature brauchen Gruenders Wort.
            # S-693: eingeschaltet auch ein Feature bei Neuplanung unter `feature.verwerfen`; aus bleibt die Weigerung wörtlich gleich.
            if not _feature_verwerfen_architekt(db, _eintrag(db, eintrag_id)):
                raise kern.Verweigert("ausserhalb_dauerauftrag", handlung="verwerfen", erlaubt="story", ersatz="Mit Gruenders Wort im Chat (--chat-klausel …) oder Gruender im eigenen Terminal.")
        p = _verwerfen_pruefen(db, mensch, eintrag_id, nach_lauf=bool(nach_lauf), trotz_fortsetzung=bool(trotz_fortsetzung))
        if p["hindernis"]:
            return _vormerken(db, akteur, mensch, eintrag_id, grund, p)
        ergebnis = _verwerfen(db, akteur, mensch, eintrag_id, grund, m, pruefung=p)
    geraeumt = werkstatt.raeumen(ergebnis["betroffen"], akteur=akteur)  # S-654: nach der gespeicherten Verwerfung
    return {**ergebnis, **({"arbeitsbaeume": geraeumt} if geraeumt else {})}


# --- 0.13.0, Block 8: vorgemerktes Verwerfen, ausgeführt im Takt --------------------

def vorgemerkt(db):
    """{Kennung: VV-n} für den Eintrag jeder offenen Vormerkung und alle seine Nachfahren. Der Takt überspringt sie (`verwerfen_vorgemerkt`)."""
    ergebnis = {}
    for zeile in db.execute("SELECT id, eintrag FROM verwerfungen_vorgemerkt WHERE status = 'offen' ORDER BY rowid").fetchall():
        for kennung in [zeile["eintrag"], *(z["id"] for z in db.execute(kern.NACHFAHREN_SQL, (zeile["eintrag"],)))]:
            ergebnis.setdefault(kennung, zeile["id"])
    return ergebnis


def vormerkung_hindernis(db, vormerkung):
    """Hindert noch Arbeit die Ausführung dieser Vormerkung? Wie `_laeuft` an den Betroffenen; der lebende Claim des vorgemerkten Agenten zählt nicht.
    None auch, wenn der Eintrag fehlt oder am Ende ist: Dann verweigert `_verwerfen`, und die Vormerkung bricht ab."""
    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (vormerkung["eintrag"],)).fetchone()
    if eintrag is None or eintrag["status"] in ENDE:
        return None
    return _laeuft(db, [dict(eintrag), *(n for n in _nachfahren(db, eintrag["id"]) if n["status"] not in ENDE)], vormerkung["agent"])


def ziel_pruefen_fuer_freigabe(db, eintrag_id):
    """Darf dieses Ziel zur Freigabe? Entwurf, Ebene ziel, mit Kriterien. S-515 (G-49): mit Paket Firmenwissen, und jede zitierte Quelle hat der Ersteller gelesen."""
    eintrag = _eintrag(db, eintrag_id)
    if eintrag["ebene"] != "ziel":
        raise kern.Verweigert("kein_ziel")
    if eintrag["status"] != "entwurf":
        raise kern.Verweigert("status_falsch", status=eintrag["status"])
    if not _kriterien_aktuell(db, eintrag_id):
        raise kern.Verweigert("ohne_kriterien")
    felder = [eintrag[f] for f in ("was", "fuer_wen", "wozu", "konsequenz", "qualitaet")]
    firmenwissen.text_pruefen(db, eintrag_id, eintrag["ersteller"], felder + [k["messbar"] for k in _kriterien_aktuell(db, eintrag_id)])


def ziel_status_setzen(db, eintrag_id, status):
    """Wirkung der Freigabe in einer offenen Transaktion."""
    _status(db, eintrag_id, status)
