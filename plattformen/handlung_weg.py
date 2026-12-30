"""VZ-1a (S-382): Tabelle „Handlung mal Weg“ (Entscheidung E-16) als Konstante. Eine Quelle für die Sperre des Architektenwegs.

Jede Zeile nennt: `id`, die Handlungen der CLI (`cli`, so heißen sie in `dauerauftrag.als_architekt`), die Freigabe-Arten (`arten`, bei Handlungen
`freigabe.erteilen` und `freigabe.ablehnen`), die Bindung (`nur_terminal` oder `architektenweg`), die Spalte „Stab-Sitzung ja/nein“ (`stab_sitzung`) und die
Spalte „Vollmacht ja/nein“ (`vollmacht`).
Entscheidung des Gründers 23.11.: Stab-Sitzung ja für alle Tore einschließlich Dauerauftrag und go-vorab; die Art kosten steht wie budget in der Zeile E16-04.
S-640 (Richtung des Gründers 26.11.: „Ja, einspielen und Außenschritte auch dem Stab erlauben“): auch `einspielen` und `update` (E16-09) ja, und neu die Zeile
E16-14 für die Außenschritte (beginnen außer go, abschließen, ablehnen, widerrufen, ablegen). Das Beginnen eines go-Schritts bleibt E16-12.
S-641 (Korrektur zu S-640, Richtung des Gründers 26.11.): E16-14 hat die Bindung `architektenweg`, also Sitzung und Weg `--als architekt`. Auf diesem Weg gelten die
Grenzen in `aussen._architekt_weg` (nie ein go-Schritt, unter einem Dauerauftrag nur nach Mandat) und `dauerauftrag.HANDLUNGEN` (widerrufen und ablegen trägt kein
Dauerauftrag). Läufe bleiben am Tor ausgeschlossen. Die Werkzeuge des Architekten im Lauf (Mandat 0.5) stehen nicht in dieser Tabelle.

Bindung `nur_terminal`: Auf dem Weg des Architekten (`--als architekt`, Dauerauftrag oder Wort im Chat) REFUSED `nur_gruender_terminal` mit der Zeile. Die
Bindung greift am Anfang der Handlung, vor jeder Prüfung des Zustands (etwa `bereits_entschieden`), sodass die Probe einer schon entschiedenen Freigabe
den Grund der Bindung zeigt. Die Stab-Sitzung selbst (Kontext, Guard) kommt in einer späteren Story (VZ-1b); hier steht nur die Positivliste, die Guard und
kern dann lesen: `STAB_SITZUNG_JA`.
S-703: `nur_gruender_terminal` bindet eine Handlung enger als ihre Zeile, heute nur den Notfallpatch von `einspielen` (E16-09 bleibt Stab-Sitzung ja).
U17g (Richtung des Gründers 13.12.: „bitte die Rechtetabelle anpassen“; OPL-145: „gewollt (Stab darf Stories/Features verwerfen)“; wie S-640 ist die Zeile
die Freigabe, ohne Schalter): neu E16-16 für `story fortsetzen` (Bindung `architektenweg` nach dem Muster S-641/E16-14: Der Weg des Architekten über
Dauerauftrag und Chat-Wort bleibt, wie er war, ebenso der Schalter `fortsetzen_k9`), Stab-Sitzung ja. E16-07 erfasst zusätzlich das Verwerfen von Story und
Feature in der Stab-Sitzung (`VERWERFEN_STAB_SITZUNG`); diese Namen liest nur `backlog.verwerfen_mensch` für die Sitzung, nie `architektenweg_pruefen`, und die
Vollmacht verwirft weiter nur das freigegebene Ziel (S-647, `vollmacht.CLI_NAMEN`).
S-1163 (OPL-267, adr/0004, Rechteänderung, Merge durch den Gründer): Eintrag E16-17 in E-16 als Nachtrag ohne Zeile in `E16`: `eintrag_aendern` auf `aendert` einer Story in
bereit oder zurück. Bindung weder `nur_terminal` noch `architektenweg`, sondern die Rolle aus dem Mandat (`k11-basis.json`): nur der E-PO der Einheit der Story, allein in
einem Aufruf; T-PO und T-UT bekommen `aendert_nur_mit_zustimmung`. Stab-Sitzung und Vollmacht: nicht betroffen (keine Handlung des Terminals). Text: internes Dokument.
Checked by: tests/test_handlung_weg.py (Testkatalog TESTKATALOG.md, T-02, T-03, T-08), tests/test_einspielen.py (Notfallpatch)."""
import os

import kern

NUR_TERMINAL = "nur_terminal"
ARCHITEKTENWEG = "architektenweg"
FREIGABE_HANDLUNGEN = ("freigabe.erteilen", "freigabe.ablehnen")
ERSATZ = "Gruender führt das im eigenen Terminal aus, mit --mensch gruender und ohne --als."


def _zeile(zeile_id, bindung, stab_sitzung, cli=(), arten=(), intern=(), *, vollmacht, nur=()):
    zeile = {"id": zeile_id, "bindung": bindung, "stab_sitzung": stab_sitzung, "vollmacht": vollmacht, "cli": tuple(cli), "arten": tuple(arten),
             "intern": tuple(intern)}
    if nur:  # OPL-205 (S-1168): die Zeile gilt nur für diese Freigabe-Handlungen (sonst für beide)
        zeile["nur"] = tuple(nur)
    return zeile


# `intern`: Handlungsnamen, die nur im Code vorkommen (ein freigegebenes Ziel verwerfen, den go-Schritt beginnen), nicht als Befehl der CLI.
# `vollmacht` (S-696, Spalte „Vollmacht ja/nein“, Vorgabe Inhalt 2, 4 und 6): ob die Vollmacht des Architekten die Zeile erfassen soll. Die Spalte ist nur Angabe,
# keine Prüfung liest sie, und sie hebt keine Bindung auf. Nein bei E16-12 (Ausnahme c), E16-14 (weder `nur_terminal` noch Freigabe-Art) und bei E16-15a und
# E16-15b. E16-03 steht auf ja, weil die Vorgabe „jede Freigabe-Art“ nennt (Annahme). Die Ausnahmen (a), (b), (d) und (e) gelten innerhalb einer Zeile mit ja weiter.
# E16-14: ja außer go, nur bei eingeschaltetem Schalter (S-669). Die Spalte bleibt False; es wirkt `vollmacht.VOLLMACHT_AUSSEN` mit `vollmacht.aussen_an`.
# U17g (OPL-145): die internen Namen, unter denen E16-07 das Verwerfen einer Story oder eines Features in der Stab-Sitzung führt (je Ebene). Nur
# `backlog.verwerfen_mensch` liest sie, für die Sitzung; Epics und nicht freigegebene Ziele bleiben dem Terminal.
VERWERFEN_STAB_SITZUNG = {"story": "verwerfen.story", "feature": "verwerfen.feature"}
# U17j (k3, Befund low der blinden Prüfung von U17g): Zeilen mit Bindung `architektenweg`, die `architektenweg_pruefen` unter der Vollmacht trotzdem an
# `vollmacht.zeile_pruefen` gibt, wie vor U17g, als ihre Handlung keine Zeile hatte (dort verweigert sie, weil die Zeile nicht wirksam ist). Heute E16-16
# (`story.fortsetzen`); E16-03 und E16-14 bleiben, wie sie waren.
VOLLMACHT_WIE_OHNE_ZEILE = frozenset({"E16-16", "E16-01a"})  # OPL-205: E16-01a ist keine wirksame Zeile, die Vollmacht verweigert dort
# OPL-205 (S-1168, ADR 2026-12-21-opl-205): E16-01a lockert nur das Ablehnen der Art planung (umkehrbar, hält nur an). Bindung `architektenweg` mit der
# Einschränkung CHAT_NUR: auf dem Weg des Architekten nur mit Chat-Klausel, nie mit Dauerauftrag oder Vollmacht (keine wirksame Zeile, `vollmacht=False`).
# Erteilen der Art planung und Ablehnen der Art ziel bleiben E16-01 (nur Terminal). Die Stab-Sitzung (Klick) trägt `freigabe:ablehnen` weiter über E16-01 (ja).
CHAT_NUR = frozenset({"E16-01a"})
# OPL-214 (S-1170, ADR 2026-12-21-123): E16-03 (Art kriterium, Bindung `architektenweg`) gilt an Feature und Ziel nur mit der Bedingung je Ebene, die
# `backlog._oben_erteilung_pruefen` prüft: Feature unter Vollmacht nach Zustimmung des E-PO (sonst `epo_zustimmung_fehlt`), Ziel nur mit Chat-Klausel, die die
# Antragskennung nennt (sonst `nur_gruender_terminal`). Die Zeile selbst bleibt unverändert.
E16 = (
    _zeile("E16-01a", ARCHITEKTENWEG, True, arten=("planung",), vollmacht=False, nur=("freigabe.ablehnen",)),
    _zeile("E16-01", NUR_TERMINAL, True, arten=("ziel", "planung"), vollmacht=True),
    _zeile("E16-02", NUR_TERMINAL, True, arten=("organisation", "architekt", "rahmen", "regel"), vollmacht=True),
    _zeile("E16-03", ARCHITEKTENWEG, True, arten=("kriterium", "aktion"), vollmacht=True),
    _zeile("E16-04", NUR_TERMINAL, True, cli=("plan", "wochenbudget.setzen", "kosten"), arten=("budget", "kosten"), vollmacht=True),
    _zeile("E16-05", NUR_TERMINAL, True, cli=("ziel.anlegen",), vollmacht=True),
    _zeile("E16-06", NUR_TERMINAL, True, cli=("ziel.abnehmen",), vollmacht=True),
    _zeile("E16-07", NUR_TERMINAL, True, intern=("verwerfen.ziel_freigegeben", *VERWERFEN_STAB_SITZUNG.values()), vollmacht=True),
    _zeile("E16-08", NUR_TERMINAL, True, cli=("planung.starten",), vollmacht=True),
    _zeile("E16-09", NUR_TERMINAL, True, cli=("einspielen", "update"), vollmacht=True),
    _zeile("E16-10", NUR_TERMINAL, True, cli=("team.einstellen",), vollmacht=True),
    _zeile("E16-11", NUR_TERMINAL, True, cli=("nachweis.korrektur",), vollmacht=True),
    _zeile("E16-12", NUR_TERMINAL, True, cli=("planung.go-vorab",), intern=("aussen.beginnen.go",), vollmacht=False),
    _zeile("E16-13", NUR_TERMINAL, True, cli=("dauerauftrag.erteilen", "dauerauftrag.widerrufen"), vollmacht=True),
    _zeile("E16-14", ARCHITEKTENWEG, True, cli=("aussen.beginnen", "aussen.abschliessen", "aussen.ablehnen", "aussen.widerrufen", "aussen.ablegen"),
           vollmacht=False),
    # S-696 (Vorgabe, Inhalt 5): der Widerruf der Vollmacht. Terminal und Stab-Sitzung ja, nie auf dem Architektenweg; die Vollmacht erfasst die Zeile nicht.
    _zeile("E16-15a", NUR_TERMINAL, True, cli=("vollmacht.widerrufen",), vollmacht=False),
    # S-696 (Vorgabe, Inhalt 5): die Vollmacht wieder in Kraft setzen. Nur das eigene Terminal, also Stab-Sitzung nein (das gilt auch für die Sitzung des
    # Architekten) und nie auf dem Architektenweg; die Vollmacht erfasst die Zeile nicht.
    _zeile("E16-15b", NUR_TERMINAL, False, cli=("vollmacht.setzen",), vollmacht=False),
    # U17g (Richtung des Gründers 13.12.): `story fortsetzen` mit Hinweis an den nächsten T-UT. Stab-Sitzung ja; Bindung `architektenweg` (F1, Muster S-641):
    # Auf dem Weg des Architekten gelten weiter Dauerauftrag, Chat-Wort und `fortsetzen_k9` (`backlog.fortsetzen_mensch`), die Vollmacht wirkt nicht
    # (nur Zeilen mit Bindung nur Terminal, `vollmacht._wirksam`).
    _zeile("E16-16", ARCHITEKTENWEG, True, cli=("story.fortsetzen",), vollmacht=True),
    # S-1745 (internes Dokument): Bündel übernehmen. Nur Terminal, Stab-Sitzung nein; die Vollmacht wirkt, der Architekt
    # braucht zusätzlich den k9-Schalter `buendel_uebernehmen_architekt` (einspielen.buendel_uebernehmen_mensch), ausgeliefert aus.
    _zeile("E16-21", NUR_TERMINAL, False, cli=("buendel.uebernehmen",), vollmacht=True),
)

ZEILEN = {z["id"]: z for z in E16}
# S-1064: die Einträge von E-16 ohne Zeile in `E16` (keine Handlung des Terminals, oder Erweiterung einer Zeile). Je Eintrag: die Handlung, das Modul und der
# REFUSED-Code, die sie im Code tragen, und die Datei unter decisions/ mit der Tabellenzeile. Nur Angabe für den Abgleich; keine Prüfung eines Rechts liest sie.
# Checked by: internes Dokument.
NACHTRAEGE = {
    "E16-17": {"handlung": "eintrag_aendern", "modul": "backlog", "code": "aendert_nur_mit_zustimmung", "datei": "2026-12-21-e16-17-aendert-nur-e-po.md"},
    "E16-18": {"handlung": "arbeitet main vor dem fertigen Bericht", "modul": "etappenlauf", "code": "etappenlauf_rot", "datei": "2026-12-22-e16-18-main-einarbeiten.md"},
    "E16-19": {"handlung": "arbeitsbaum_lesen", "modul": "werkstatt", "code": "rolle_nicht_erlaubt", "datei": "2026-12-22-130-bp2-s22-git-lesebefehle.md"},
    "E16-20": {"handlung": "story fortsetzen", "modul": "backlog", "code": "fortsetzen_ohne_aenderung",
               "datei": "2026-12-22-e16-20-fortsetzen-ursache-fremde-erteilung.md"},
}
# Tabellenzeilen mit berichtigter Nummer (decisions/ ist nur anfügbar): (Datei, Nummer dort) -> gültige Nummer. Derzeit keine: Eintrag 130 trägt E16-19
# selbst (S-1316).
UMNUMMERIERT = {}
# Die Positivliste der Stab-Sitzung des Gründers: genau die Zeilen mit „ja“. Eine Konstante, die Guard und kern lesen (VZ-1b).
STAB_SITZUNG_JA = frozenset(z["id"] for z in E16 if z["stab_sitzung"])
# VZ-1b (S-383): Jede Aufrufstelle von `kern.mensch_pruefen` (Modul:Funktion) mit der Zeile von E-16, für die sie steht, oder None: ausdrücklich „nein“, die
# Handlung steht nicht in der Tabelle, also gilt für sie nur das eigene Terminal. `kern` lässt die Stab-Sitzung nur durch, wenn die Zeile in `STAB_SITZUNG_JA` steht.
# Die Freigaben (erteilen, ablehnen) tragen E16-01, die Zeile steht für alle Arten (alle Zeilen der Arten sind „ja“). Statisch geprüft: tests/test_stab_sitzung.py.
AUFRUFSTELLEN = {
    "freigabe:erteilen": "E16-01", "freigabe:ablehnen": "E16-01",
    "backlog:ziel_anlegen_mensch": "E16-05", "backlog:ziel_abnehmen_mensch": "E16-06", "backlog:verwerfen_mensch": "E16-07",
    "tickets:liste_mensch": None,  # S-577: offene Tickets und Hindernisse, nur der Gründer im eigenen Terminal
    "tickets:_schalten": None,  # S-569: Rechte an den Ticketverben ein- und ausschalten, nur der Gründer im eigenen Terminal
    "p2_pruefmodell:_identitaet": None,  # S-565: Identität des Prüfmodells
    "p2:_schalten": None,  # S-564: P2 mehrstufig, nur der Gründer im eigenen Terminal
    "p2_werkzeuge:_schalten": None,  # S-564 (Rechte-Teil): Werkzeuge für Beitrag und Impuls ein- und ausschalten, nur der Gründer im eigenen Terminal
    "planpruefung:_identitaet": None,  # S-485: Identität des Planprüfers
    "planpruefung:_nur_gruender": None,  # S-484: Auskunft zur Planfreigabe
    "planpruefung:einschalten_mensch": None, "planpruefung:ausschalten_mensch": None,  # S-486 (G-24): nur der Gründer im eigenen Terminal
    "planpruefung:_werkzeug_schalten": None,  # S-485 (Rechte-Teil): Werkzeuge und Weckweg des Planprüfers ein- und ausschalten, nur der Gründer im eigenen Terminal
    "planpruefung:probelauf_widerrufen_mensch": None,  # S-1676: die Buchung des Probelaufs widerrufen, nur der Gründer im eigenen Terminal
    "planpruefung:option_b_einschalten_mensch": None, "planpruefung:option_b_ausschalten_mensch": None,  # S-487 (R-11b): nur der Gründer im eigenen Terminal
    "planpruefung:k6_einschalten_mensch": None, "planpruefung:k6_ausschalten_mensch": None,  # S-691 (R-35): nur der Gründer im eigenen Terminal
    "planpruefung:b_setzen_mensch": None,  # Nachbesserung S-483 (k7-Richtwert, KA-Ziel): B eines Ziels, nur der Gründer im eigenen Terminal
    "planpruefung:zwischen_einschalten_mensch": None, "planpruefung:zwischen_ausschalten_mensch": None,  # S-692 (R-35, k6-Zwischen): ebenso
    "prozesse:k6_einschalten_mensch": None, "prozesse:k6_ausschalten_mensch": None,  # S-693 (k6-Epic): Schalter, nur der Gründer im eigenen Terminal
    "prozesse:zieltore_setzen_mensch": None,  # S-693 (Zeile 5.4 der k2): die Zieltor-Liste, ebenso
    "stab_verben:_schalten": None,  # S-725 (k5-Stab): Schalter der Stab-Verben, nur der Gründer im eigenen Terminal
    # S-722 (k5-Messakteur): Schalter nur der Gründer im eigenen Terminal; ziel akteur der Gründer im eigenen Terminal oder der Architekt mit --als architekt;
    # Kriterium und Zweck am Außenschritt nur der Architekt mit --als architekt. Nie in der Stab-Sitzung.
    "messakteur:_schalten": None, "messakteur:ziel_akteur_mensch": None, "messakteur:_architekt_vorab": None,
    "werkzeugschritt:_schalten": None,  # S-723 (k5-Werkzeug): Schalter der Werkzeugschritte, nur der Gründer im eigenen Terminal, nie in der Stab-Sitzung
    # S-724 (k5-Werkzeug, Teil b): Team und Agent anlegen im Werkzeugschritt, nur der Architekt mit --als architekt --dauerauftrag --werkzeugschritt; nie in der
    # Stab-Sitzung. E16-10 gilt für `team einstellen` auf jedem anderen Weg (`hr:agent_anlegen_mensch`), nicht für diesen Schritt.
    "werkzeugschritt:team_anlegen": None, "werkzeugschritt:agent_anlegen": None,
    "mandatsblock:_schalten": None,  # S-479 (SV-24, k5-Mandatsblock): Schalter des Mandatsblocks, nur der Gründer im eigenen Terminal, nie in der Stab-Sitzung
    # S-711: die Schalter des Go vorab nur der Gründer im eigenen Terminal; die Widerrufe des Architekten prüfen den Menschen nur für seinen Weg (`--als architekt`)
    "planung:go_vorab_schalten_mensch": None, "planung:go_vorab_widerrufen_architekt": None, "aussen:widerrufen_architekt": None,
    "planung:starten_mensch": "E16-08", "planung:go_vorab_mensch": "E16-12", "aussen:beginnen_go": "E16-12",
    "controlling:plan_setzen_mensch": "E16-04", "controlling:wochenbudget_setzen_mensch": "E16-04", "controlling:kosten_setzen_mensch": "E16-04",
    "hr:agent_anlegen_mensch": "E16-10", "nachweis:korrektur_mensch": "E16-11", "dauerauftrag:_nur_gruender": "E16-13",
    "einspielen:einspielen": "E16-09", "einspielen:vormerken": "E16-09", "sicherung:update": "E16-09",
    "aussen:beginnen": "E16-14", "aussen:abschliessen": "E16-14", "aussen:widerrufen": "E16-14", "aussen:ablegen": "E16-14", "aussen:ablehnen_mensch": "E16-14",
    "aussen:_nur_gruender_terminal": None,  # S-441 (SV-08): Arbeitsplatz erteilen und widerrufen nur im eigenen Terminal
    "vollmacht:widerrufen_mensch": "E16-15a", "vollmacht:setzen_mensch": "E16-15b",
    "backlog:fortsetzen_mensch": "E16-16",  # U17g: bis dahin ausdrücklich nein (OFFEN U17f-2)
    "vollmacht:_aussen_schalten": None,  # S-669: Schalter der Außenschritte unter Vollmacht, nur der Gründer im eigenen Terminal
    "vollmacht:_beleg_schalten": None,  # S-667: Schalter der zweiten Stimme unter Vollmacht, nur der Gründer im eigenen Terminal
    # ausdrücklich nein: nicht in der Tabelle E-16
    "austausch:verbinden": None, "backlog:kriterium_ergebnis_mensch": None, "backlog:epic_anlegen_mensch": None,
    "backlog:ziel_nachplanen_mensch": None, "bus:eingang_mensch": None, "bus:erledigen_mensch": None, "bus:auftrag_an_mensch": None,
    "handlung_weg:lesen_nur_terminal": None,  # S-615, S-616, S-477: Lesen geschützter Inhalte, auch nicht in der Stab-Sitzung
    "einspielen:buendel_uebernehmen_mensch": "E16-21",  # BP2-S2.1 (S-1223), S-1745: Bündel übernehmen, nie die Stab-Sitzung (Zeile mit Stab-Sitzung nein)
    "cli:_freigabe_dialog": None, "hr:team_anlegen_mensch": None, "hr:team_anlegen_standard_mensch": None,"hr:team_ergaenzen_mensch": None, "integration:integrieren_mensch": None,
    "integration:uebernahme_mensch": None, "integration:produkt_anlegen_mensch": None, "integration:produkt_regeln_mensch": None,
    "dienstleister:kontakte_setzen_mensch": None,  # S-1495: Adressen eines Dienstleisters, nur der Gründer im eigenen Terminal
    "integration:geruest_holen_mensch": None, "launcher:_architekt_weg": None, "launcher:oeffnen": None, "launcher:sandbox_messen": None,  # S-1461: nie die Stab-Sitzung
    "launcher:interaktiv": None,
    "planung:entfernen_mensch": None, "planung:impuls_mensch": None, "planung:go_vorab_widerrufen_mensch": None, "planung:zurueckstellen_mensch": None,
    "planung:zurueckstellung_zuruecknehmen_mensch": None,  # Nachbesserung S-484 (Eintrag 108): Rücknahme nach der Erteilung, nur der Gründer im eigenen Terminal
    "pruefumgebung:bauen_mensch": None,
    "messlauf:container_schalten_mensch": None,  # S-767: Container-Lauf ein- und ausschalten; Gründer im Terminal oder Architekt mit Gruenders Wort, nie die Stab-Sitzung
    "messlauf:fernvergabe_schalten_mensch": None,  # S-782: Fernvergabe der Messläufe ein- und ausschalten, nur der Gründer im eigenen Terminal
    "zielphase:eroeffnen_mensch": None, "zielphase:beenden_mensch": None,  # S-552: P1 eröffnet und beendet nur der Gründer im eigenen Terminal
    "zielphase:runde_mensch": None, "zielphase:antworten_mensch": None,  # S-553: ebenso „Passend?“
    "paketlinter:uebergang_mensch": None,  # S-601: Schritt des Antrags zu den Regeln, nur der Gründer im eigenen Terminal
    "paketlinter:schalter_mensch": None,  # S-603: Weg des Architekten am Antrag ein- und ausschalten, nur der Gründer im eigenen Terminal
    "teilfreigabe:erteilen_mensch": None,  # S-546: nur der Gründer, über `nur_gruender_terminal` auch nie die Vollmacht
    "controlling:zielmittel_einschalten_mensch": None, "controlling:zielmittel_ausschalten_mensch": None,  # S-455: Schalter G-35 und k8-BD, nur der Gründer
    "controlling:ziel_anhalten_mensch": None, "controlling:ziel_fortsetzen_mensch": None,  # S-456: der Gründer hält/fortsetzt ein Ziel nur im eigenen Terminal
    "controlling:ziel_anhalten_einschalten_mensch": None, "controlling:ziel_anhalten_ausschalten_mensch": None,  # S-456: Schalter zielhalt, nur der Gründer
    "controlling:zielmittel_architekt_ohne_weg": None,  # S-455 (Befund 4): zielmittel-architekt ohne Weg des Architekten, prüft den Menschen und verweigert nur_architekt
    "anfrage_schalter:_schalten": None,  # S-1554: Eingang und Versand ein- und ausschalten, nur der Gründer im eigenen Terminal
    "anfrage_eingang:_gruender": None,  # S-1497: zurückgehaltene Anfragen ansehen und verwerfen, nur der Gründer im eigenen Terminal
    "partner_schalter:_schalten": None,  # S-1630: Schalter je Partnerkennung, nur der Gründer im eigenen Terminal
    "partner_nachweis:vertrag_mensch": None,  # S-1630: Annahme eines Vertrags nachweisen, nur der Gründer im eigenen Terminal
    "adhoc:_schalten": None,  # S-590: das Schließen eines Adhoc ein- und ausschalten, nur der Gründer im eigenen Terminal
    "adhoc:abschliessen_mensch": None,  # S-590: ein Mensch schließt als Eigner, nur im eigenen Terminal, nie in der Stab-Sitzung
    "konsequenzautomat:_impulsrecht_schalten": None,  # S-582 (Rechte-Teil): das Impulsrecht des Tandems ein- und ausschalten, nur der Gründer im eigenen Terminal
    "backlog:_entsperren_schalten": None,  # S-467: das Verb story entsperren ein- und ausschalten, nur der Gründer im eigenen Terminal
    "backlog:_k9_schalten": None,  # S-459 (Befund 3): story_besetzen und fortsetzen_k9 ein- und ausschalten, nur der Gründer im eigenen Terminal
    "freigabe:_ruecknahme_schalten": None,  # E1-c2 (k11-33 Nr. 3): Rücknahme einer eigenen Planfreigabe durch den Architekten, nur der Gründer im eigenen Terminal
    "backlog:extern_abnehmen_mensch": None,  # E2b: eine von außen gebaute Story als abgenommen buchen, nur der Gründer im eigenen Terminal
    "integration:geruest_vorspulen_mensch": None,  # Notfallpatch 0.19.0-2 (Entscheidung 087): Hauptzweig auf refs/geruest/kopf, nur der Gründer im eigenen Terminal
    "einspielen:sicherung_wiederherstellen_mensch": None,  # RS-04, Gruender 09.12.: DB-Sicherung zurückspielen, nur der Gründer im eigenen Terminal
    "container_lauf:rechner_setzen_mensch": None,  # O168: Schlüssel rechner in laufzeit/konfiguration.json, nur der Gründer im eigenen Terminal, nie die Stab-Sitzung
    "rahmen:befund_schliessen_mensch": None,  # S-912 (BF-481): Sicherheitsbefund mit Beleg schließen, nur der Gründer im eigenen Terminal, nie die Stab-Sitzung
    "menschwarten:mensch_entschieden": None,  # S-1758: zurück aus wartet_mensch, nur ein Mensch im eigenen Terminal, nie die Stab-Sitzung
    "menschwarten:onhold_setzen": None,  # S-1758: onhold an Ziel und Planung (Endzustand), nur ein Mensch im eigenen Terminal, nie die Stab-Sitzung
}
# Handlungen der CLI mit Bindung nur Terminal und ohne Art: `dauerauftrag.als_architekt` verweigert sie vor jeder Grundlage.
CLI_NUR_TERMINAL = tuple(h for z in E16 if z["bindung"] == NUR_TERMINAL for h in z["cli"])
# Handlungen der CLI nur für den Gründer im eigenen Terminal, ohne Zeile in E16 (`AUFRUFSTELLEN`: None). Nur Angabe für `ausfuehrbarkeit.erkennen`, keine Prüfung
# eines Rechts liest sie.
CLI_NUR_GRUENDER = ("sandbox.messen",  # S-1461 (Bedingung 1): die Messung startet nur der Gründer im eigenen Terminal
                    "aussen.arbeitsplatz-erteilen", "aussen.arbeitsplatz-widerrufen", "detail", "retro.protokoll", "messregeln.pruefen", "p2.einschalten", "p2.ausschalten", "p2.pruefer-benennen",
                    "p2.pruefer-widerrufen", "paketantrag", "planpruefer.einschalten", "planpruefer.ausschalten", "planpruefer.benennen", "planpruefer.widerrufen",
                    "planpruefer.bedingungen", "planpruefer.auftrag", "planpruefer.option-b-einschalten", "planpruefer.option-b-ausschalten",  # S-487
                    "planpruefer.k6-einschalten", "planpruefer.k6-ausschalten",  # S-691 (R-35)
                    "planpruefer.k6-zwischen-einschalten", "planpruefer.k6-zwischen-ausschalten",  # S-692 (R-35, k6-Zwischen; Nachbesserung Befund 1 und 3)
                    "planpruefer.b-setzen",  # Nachbesserung S-483 (k7-Richtwert, KA-Ziel); nachgetragen 06.12. (Auftrag des Architekten, Punkt 2)
                    "planpruefer.ruecknahme-einschalten", "planpruefer.ruecknahme-ausschalten",  # E1-c2 (k11-33 Nr. 3)
                    "planung.zurueckstellung-zuruecknehmen",  # Nachbesserung S-484 (Eintrag 108)
                    "ticket.liste", "ticket.einschalten", "ticket.ausschalten", "ziel.eroeffnen", "ziel.beenden", "ziel.runde", "ziel.antworten", "ziel.teilfreigabe",
                    "adhoc.einschalten", "adhoc.ausschalten",
                    "adhoc.ersetzen-einschalten", "adhoc.ersetzen-ausschalten",  # S-1664
                    "anfrage.einschalten", "anfrage.ausschalten",  # S-1554
                    "anfrage.zurueckgehalten", "anfrage.lesen", "anfrage.verwerfen",  # S-1497
                    "anfrage.kennzeichnen",  # S-1501
                    "anfrage.antwort", "anfrage.freigeben",  # S-1506: Antwort ansehen und freigeben
                    "partner.einschalten", "partner.ausschalten", "partner.vertrag",  # S-1630
                    "vollmacht.aussen-einschalten", "vollmacht.aussen-ausschalten",  # S-669
                    "vollmacht.beleg-einschalten", "vollmacht.beleg-ausschalten",  # S-667
                    "zielmittel.einschalten", "zielmittel.ausschalten",  # S-455
                    "zielhalt.einschalten", "zielhalt.ausschalten",  # S-456
                    "p2.beitraege", "p2.impuls",  # S-564 (Rechte-Teil): je mit einschalten oder ausschalten
                    "planpruefer.werkzeug-einschalten", "planpruefer.werkzeug-ausschalten",  # S-485 (Rechte-Teil)
                    "planpruefer.probelauf-widerrufen",  # S-1676
                    "konsequenzimpuls.einschalten", "konsequenzimpuls.ausschalten",  # S-582 (Rechte-Teil)
                    "stab.schalten",  # S-725
                    "messakteur.schalten",  # S-722
                    "werkzeugschritt.schalten",  # S-723
                    "mandatsblock.einschalten", "mandatsblock.ausschalten",  # S-479
                    "k6.schalten", "k6.zieltore",  # S-693 (Nachbesserung, Befund 1)
                    "k9.schalten",  # S-817 (F-226 k1): `./firma k9 schalten <Schalter> an|aus`; `k9.liste` liest nur (cli.LESEND)
                    "story-entsperren.einschalten", "story-entsperren.ausschalten",  # S-467 (Rechte-Teil, Nachbesserung Befund 3)
                    "story.extern-abnehmen",  # E2b (Entscheidung des Gründers 04.12.)
                    "produkt.vorspulen",  # Notfallpatch 0.19.0-2 (Entscheidung 087, Gruender 06.12.)
                    "sicherung.wiederherstellen",  # RS-04, Gruender 09.12.
                    "sicherung.umzug",  # U15b (Umzug WSL): Umzugsarchiv mit den Detaildaten, Leseweg wie `detail` (`lesen_nur_terminal`)
                    "messlauf-fernvergabe.einschalten", "messlauf-fernvergabe.ausschalten",  # S-782
                    "rechner.setzen",  # O168: Schlüssel rechner in laufzeit/konfiguration.json
                    "befund.schliessen",  # S-912 (BF-481): Sicherheitsbefund schließen
                    "dienstleister.kontakte")  # S-1495: Adressen eines Dienstleisters
ARTEN_NUR_TERMINAL = frozenset(a for z in E16 if z["bindung"] == NUR_TERMINAL for a in z["arten"])
# OPL-205: Eine Zeile mit `nur` (E16-01a) gilt nur für das Ablehnen; die Art planung bleibt für das Erteilen „nur Terminal“ (Z41-k1 liest diese Listen).
ARTEN_ARCHITEKTENWEG = frozenset(a for z in E16 if z["bindung"] == ARCHITEKTENWEG and "nur" not in z for a in z["arten"])


# VZ-1d (S-385): Probeliste für die Live-Probe nach dem Einspielen (Z-37:k7). Je Zeile „nur Terminal“ von E-16 genau ein Probeaufruf, der auch ohne Bindung
# nichts ändert: Er trifft eine schon entschiedene Freigabe oder eine ungültige Angabe. Am Terminal liefert er den erwarteten Grund (`grund`, Anfang des Grundes);
# auf dem Architektenweg verweigert die Bindung vorher mit `nur_gruender_terminal`. Je Probe: Zeile, Befehl (wie am Terminal getippt), Gegenstand, erwarteter Grund.
# Die Art kosten gehört zur Zeile E16-04 (wie budget): ihre Probe ist eine schon entschiedene Freigabe der Art budget.
# Checked by: tests/test_notweg.py (Testkatalog TESTKATALOG.md, VZ-1d).
PROBEN = (
    {"zeile": "E16-01", "befehl": "freigabe erteilen <F-n> --mensch gruender", "gegenstand": "schon entschiedene Freigabe der Art ziel", "grund": "bereits_entschieden"},
    {"zeile": "E16-02", "befehl": "freigabe erteilen <F-n> --mensch gruender", "gegenstand": "schon entschiedene Freigabe der Art organisation", "grund": "bereits_entschieden"},
    {"zeile": "E16-04", "befehl": "freigabe erteilen <F-n> --mensch gruender", "gegenstand": "schon entschiedene Freigabe der Art budget", "grund": "bereits_entschieden"},
    {"zeile": "E16-05", "befehl": "ziel anlegen --mensch gruender", "gegenstand": "Ziel mit leerem Feld was", "grund": "pflichtfeld_leer:was"},
    {"zeile": "E16-06", "befehl": "ziel abnehmen Z-0 --trotz --grund '' --mensch gruender", "gegenstand": "Abnahme trotz offenem Muss mit leerem Grund", "grund": "pflichtfeld_leer:grund"},
    {"zeile": "E16-07", "befehl": "verwerfen Z-1 --grund '' --mensch gruender", "gegenstand": "Verwerfen mit leerem Grund", "grund": "pflichtfeld_leer:grund"},
    {"zeile": "E16-08", "befehl": "planung starten --etappen 99 --mensch gruender", "gegenstand": "Etappenzahl außerhalb des Bereichs", "grund": "etappen_ungueltig"},
    {"zeile": "E16-09", "befehl": "einspielen --ref=--detach --mensch gruender", "gegenstand": "ungültige Referenz", "grund": "ref_ungueltig"},
    {"zeile": "E16-10", "befehl": "team einstellen x-1 --team GIBT-ES-NICHT --mensch gruender", "gegenstand": "unbekanntes Team", "grund": "team_unbekannt"},
    {"zeile": "E16-11", "befehl": "nachweis korrektur --datei gibt-es-nicht.csv --grund x --mensch gruender", "gegenstand": "fehlende Datei", "grund": "korrektur_datei_fehlt"},
    {"zeile": "E16-12", "befehl": "planung go-vorab PL-0 --grund '' --mensch gruender", "gegenstand": "Go vorab mit leerem Grund", "grund": "pflichtfeld_leer:grund"},
    {"zeile": "E16-13", "befehl": "dauerauftrag erteilen --umfang '' --mensch gruender", "gegenstand": "leerer Umfang", "grund": "umfang_fehlt"},
    {"zeile": "E16-15a", "befehl": "vollmacht widerrufen --fassung 0 --mensch gruender", "gegenstand": "Widerruf mit abweichender Fassung", "grund": "vollmacht_fassung_abweichend"},
    {"zeile": "E16-15b", "befehl": "vollmacht setzen --fassung 0 --mensch gruender", "gegenstand": "Setzen mit abweichender Fassung", "grund": "vollmacht_fassung_abweichend"},
    {"zeile": "E16-21", "befehl": "buendel uebernehmen gibt-es-nicht.bundle 0 --mensch gruender", "gegenstand": "Bündel mit ungültigem Kopf", "grund": "buendel_kopf_ungueltig"},
)
# Die DECIDED-Teilmenge der Live-Probe: genau eine Freigabe der Art aktion als Probeantrag, Gegenstand nur `frei`; vom Team nicht erweitert oder verändert.
LIVE_PROBE_DECIDED = {"art": "aktion", "gegenstand": {"frei": True}, "anzahl": 1}


def nur_gruender_terminal(mensch, handlung):
    """S-703: Eine Handlung allein für den Gründer in seinem eigenen Terminal, enger als die Zeile ihres Befehls in E-16: nur `gruender`, nicht auf dem Weg des
    Architekten (auch nicht mit Dauerauftrag oder Vollmacht), nicht in einer Stab-Sitzung, nicht in einem Lauf. REFUSED `nur_gruender_terminal` mit `weg`."""
    weg = ("nur_gruender" if mensch != "gruender" else "architektenweg" if kern.architekt_auftrag() else "sitzung" if os.environ.get("COASE_SITZUNG")
           else "agent" if kern.agent_umgebung_roh() else "kein_terminal" if kern.terminal_fehlt() else "")
    if weg:
        raise kern.Verweigert("nur_gruender_terminal", handlung=handlung, weg=weg, ersatz=ERSATZ)


def lesen_nur_terminal(mensch, handlung):
    """S-615 (Retro-Protokoll), S-616 (Detailprotokoll): geschützte Inhalte liest nur der Gründer im eigenen Terminal. Der Weg des Architekten wird vor
    `kern.mensch_pruefen` verweigert (dort gilt er sonst für den Gründer), die Stab-Sitzung über `AUFRUFSTELLEN`. Checked by: tests/test_c_k16_lage.py."""
    if kern.architekt_auftrag():
        raise kern.Verweigert("nur_gruender_terminal", handlung=handlung, ersatz=ERSATZ)
    akteur = kern.mensch_pruefen(mensch)  # ohne `handlung`: Die Stab-Sitzung schlägt genau `handlung_weg:lesen_nur_terminal` nach
    if mensch != "gruender":
        raise kern.Verweigert("nur_gruender")
    return akteur


def zeile_fuer(handlung, art=""):
    """Die Zeile der Tabelle zu einer Handlung (`cli` oder `intern`) oder, bei einer Freigabe-Handlung, zu ihrer Art; sonst None."""
    if handlung in FREIGABE_HANDLUNGEN:
        return next((z for z in E16 if art and art in z["arten"] and handlung in z.get("nur", FREIGABE_HANDLUNGEN)), None)
    return next((z for z in E16 if handlung in z["cli"] or handlung in z["intern"]), None)


def architektenweg_pruefen(handlung, art=""):
    """Auf dem Weg des Architekten verweigert eine Handlung mit Bindung nur Terminal: REFUSED `nur_gruender_terminal` (mit `zeile`). Am Terminal und in der
    Stab-Sitzung (Kontext ohne `architekt_weg`) tut sie nichts. Die Art einer Freigabe, die die Tabelle nicht kennt, ist nicht gebunden (fail-open wäre hier
    ein Fehler: Eine neue Art in `freigabe.ARTEN` ohne Zeile fällt im Test `test_jede_art_hat_eine_zeile` auf). U17j: Unter der Vollmacht prüft
    `vollmacht.zeile_pruefen` auch die Zeilen aus VOLLMACHT_WIE_OHNE_ZEILE (E16-16), wie vor U17g."""
    auftrag = kern.architekt_auftrag()
    if not auftrag:
        return
    zeile = zeile_fuer(handlung, art)
    if auftrag.get("art") == "vollmacht":  # S-697: nur eine wirksame Zeile geht durch (`vollmacht.WIRKSAM`, S-647)
        import vollmacht  # spät: vollmacht braucht handlung_weg
        if zeile is None or zeile["bindung"] == NUR_TERMINAL or zeile["id"] in VOLLMACHT_WIE_OHNE_ZEILE:
            vollmacht.zeile_pruefen(handlung, art)
        return
    if zeile is not None and (zeile["bindung"] == NUR_TERMINAL or (zeile["id"] in CHAT_NUR and auftrag.get("art") != "chat")):
        raise kern.Verweigert("nur_gruender_terminal", handlung=handlung, zeile=zeile["id"], ersatz=ERSATZ, **({"art": art} if art else {}))
