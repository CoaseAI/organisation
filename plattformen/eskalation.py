"""S-458 (SV-19, MP-c-R10, R-10; Z-38 A-k9): die Stufen der Eskalation als Daten. Einzige Quelle ist `eskalation` in `is_alive.json`.

- Je Zeile eine Stufe in der Reihenfolge der Liste: Ziel, Code und die Fristen. Wer Ziel ist, steht nur in den Daten (A-280 verwirft der Gründer, E1 vom 03.12.; der Architekt ist nie Ziel, S-460).
  Ein Ziel ist eine Rolle aus ROLLEN oder die Kennung eines Agenten.
- Is-alive liest die erste Zeile unverändert (`is_alive_wecken.eskalationsziel`) und gibt die Rolle an `bus.plattform_senden`; dort löst `empfaenger`
  sie zum Gegenstand auf. Lässt sie sich nicht auflösen, verweigert `empfaenger_unbekannt`; es gibt keinen Ersatz-Empfänger.
- Fristen je Stufe: `planung_min` (Minuten in der Planung), `umsetzung` (Schlüssel unter `reaktionen`: Zahl der negativen Prüfungen von Is-alive, keine
  eigene Zeit) und `mensch_min` (Minuten, solange das Hindernis bei einem Menschen liegt). Die Werte sind eine Vorgabe des Gründers (R-10).

S-574 (D-2): Je Gegenstand gibt es höchstens eine offene Eskalation (Tabelle `eskalationen`, eindeutiger Index). Kommt am selben Gegenstand ein zweiter Grund
dazu, gehört er zu ihr: Derselbe Empfänger bekommt keine zweite (einen Grund, der entschieden werden muss, aber als Auftrag), ein anderer bekommt sie als nächste Stufe (`eskalation_empfaenger`).
Ein Mensch bekommt aus `melden` jeden Fall als `escalation.raise`: Nur die steht in der Liste dessen, was auf ihn wartet.
Sie endet mit ihrem Anlass (`beenden`). Eine, die über die Staffel läuft (S-598), schließt nur `abschliessen`; ein Grund aus S-574 ändert dann nichts an ihrer Runde.
Fristen der Retro, Fristen der Außenschritte und die Stab-Verben an den Gründer und den Architekten gehen über `melden` und enden mit ihrem Anlass (`anlass_beenden`).
Ebenso die Fristen der Wartezustände (S-735, Grund `wartefrist`): Sie enden, sobald der Gegenstand den Zustand verlassen hat, und ersetzen als vorläufiger Grund
keinen anderen.
Nachrichten zu einer Eskalation aus `aufnehmen` (Tickets, P2) gehen mit `stufe=None` hinaus und eröffnen keine zweite.
Ebenso, mit dem Vorgang als Gegenstand (wie die Staffel): die Weigerung in P1, die als `escalation.raise` an den Gründer geht (`P1_WEIGERUNG`, am ZV neben der Staffel),
und jede `escalation.raise`, die ein Agent über `bus.code_senden` sendet (`AGENT_CODE`). Beide enden mit ihrem Anlass, also wenn keine `escalation.raise` dazu mehr offen ist.
Die Nachricht des Agenten bleibt seine: Sie wird nicht zum Auftrag (das ginge an `nur_ueber_auftrag_an` vorbei), und ein Grund eines Agenten ersetzt nie einen der Plattform.

S-598 (H-42, H-45 Teil C-E2; Z-40 k14): Jede Eskalation der Plattform an ein Ziel der Staffel steht in `eskalationen`, je Gegenstand höchstens eine offene.
- Jede Nachricht an die laufende oder eine höhere Stufe ist eine Runde und hat ihre eigene Frist aus den Daten der Stufe, gezählt ab dieser Nachricht: `mensch`, wenn der
  Gegenstand auf einen Menschen wartet (`menschwarten`), `planung` an einer Planung, einem Zielvorgang oder einem Entwurf, sonst `umsetzung` (die Zahl der negativen Prüfungen, keine Zeit).
  Sind die Daten ungültig, geht die Eskalation trotzdem ab, ohne Frist. Die Pausen kennt `fristuhr`.
- Die Staffel fällt nie zurück: Eine Nachricht an eine niedrigere Stufe (Is-alive sendet immer an die erste) gehört zur Eskalation, ändert aber weder Stufe noch
  Runde, Frist und Empfänger.
- `beantworten` (beim Erledigen einer Nachricht der Eskalation) verlangt einen Antwortcode aus `eskalation_abschluss` in `is_alive.json`. Die Antwort des Empfängers
  auf die laufende Runde schließt die Eskalation ab, in onhold, wenn der Gegenstand onhold ist. Die Liste der Codes ist leer: Bis sie festgelegt ist, verweigert jeder
  Abschluss, und `beantworten` prüft nichts.
- Den Zielvorgang (ZV-n, T-11) stuft `zielphase.frist_pruefen` weiter, mit derselben Nachricht und derselben Buchung. Nach der letzten Stufe geht er an Gruender; das ist keine Stufe.
- `weiterstufen` gibt eine abgelaufene Eskalation im Takt an die nächste Stufe, sobald Antwortcodes festgelegt sind.
- `eskalieren` gibt den Gegenstand an die erste bzw. nächste Stufe. Kein Werkzeug ruft es auf; S-459: Der Takt ruft es für eine Story an der Grenze der
  Fortsetzungen, nur ohne offene Eskalation am Gegenstand (`takt._grenze_eskalieren`).
- Eine Planung kennt kein Team und keine Einheit: T-PO und E-PO lösen sich an ihr nicht auf (`empfaenger_unbekannt`), nur der Stab oder die Kennung eines Agenten.

S-460 (Z-38 A-k9; H-45 Teil, NZ-11 im Übergang, A-225, A-209): Kein Eskalationsziel ist der Architekt (`stufen` verweigert `eskalationsziel_architekt`). Bis der
Konsequenzautomat (C-E2, S-596) eingespielt ist, endet die Staffel nach der letzten Stufe der Daten beim Stab. Ist dort die Frist der Runde abgelaufen, der Stab
hat nicht geantwortet und keine Vorlage des Stabs an den Gründer zum Gegenstand ist offen (`vorlage_offen`), setzt der Takt die Story auf onhold und schließt die
Eskalation mit dem Abschlusscode aus den Daten ab, beides in einer Transaktion (`staffel_ende`). Nur an Stories, nur aus den Zuständen, die Is-alive prüft
(`onhold_ausgaenge`). Schalter `staffel_onhold` in laufzeit/konfiguration.json, nur genau true, ausgeliefert aus (`onhold_an`); den Wert setzt nur der Gründer.
Ohne Schalter, ohne `eskalation_abschluss.onhold_code` (ausgeliefert leer) oder mit einem Code, der kein Antwortcode ist, geschieht nach der letzten Stufe nichts.
Der Architekt bekommt nur eine Kopie zur Information, wenn eine Eskalation die letzte Stufe erreicht und ihr Grund das System betrifft (`kopie_architekt` in
is_alive.json, nur `infra`); er ist auch dann kein Ziel, keine Stufe und kein Empfänger einer Runde (`_kopie_architekt`). Ob der Grund das System betrifft,
sagen die Daten am Gegenstand (`system_code`: offenes Hindernis, Art oder Ursache der jüngsten Rückgabe), nicht nur der Anfang des Grundtexts (zweite
Nachbesserung, Befund 2). Is-alive liest eskalation[0] an `stufen` vorbei; `is_alive_wecken.eskalationsziel` verweigert den Architekten dort ebenso (Befund 1).
`ueber_staffel` sagt, ob ein Gegenstand
über die Staffel gelaufen ist (k9-Negativ). Nachbesserung S-460: Die Frist `umsetzung` zählt Is-alive (`umsetzung_zaehlen`, `abgelaufen`), sonst erreichte
eine Story ohne Fortschritt das Ende nie (Befund 1). Wartet der Gegenstand auf einen Menschen (`wartet_auf_menschen`: Außenschritt, Freigabe, Termin), setzt
`staffel_ende` kein onhold; die Eskalation bleibt offen (Befund 2). Checked by: tests/test_eskalation_ende.py.
Nicht hier: was der Konsequenzautomat nach der letzten Stufe tut (S-596) und die Zeile „wartet auf Gründer“ (S-596). Eine Eskalation außerhalb der Staffel hat keine Runde,
Frist und keinen Antwortcode, keine Quelle nennt sie dafür: Tickets, P2, Retro, Außenschritte, P1 (Weigerung), die Stab-Verben an den Gründer und den Architekten und
`code_senden` stehen nur in der Tabelle. `escalation.next_level` über `code_senden` steht nicht darin. Läuft am selben Gegenstand die Staffel, gehören ihre Nachrichten zu deren Zeile, aber nicht zu deren Runden: Der Abschluss der Staffel erledigt sie nicht.
S-733 (D-6): Steht der Gegenstand in wartet_mensch (`menschwarten.wartet`), läuft keine Stufe: `eskalieren` verweigert `gegenstand_wartet_mensch`, `weiterstufen` lässt ihn stehen.
Nachbesserung S-733 (Befund 1): Solange er wartet, beginnt die Frist der laufenden Runde in jedem Durchgang neu (`_runden_ruhen`); nach der Rückkehr hat die Stufe
ihre volle Frist und stuft nicht sofort weiter.
Checked by: `stufen`, `empfaenger`; tests/test_staffel.py. `aufnehmen`, `beenden`; tests/test_c_k2_tickets.py. `melden`, `anlass_beenden`; tests/test_c_k14_eskalation.py. S-598: tests/test_c_k14_eskalation.py.
S-574 P1 und `code_senden`: tests/test_c_k2_tickets.py (Klasse EineEskalationAlleWege).

S-596 (G-37, NZ-11, k9-Eskalation Teil C-E2, R-10 Teil C-E2; Z-40 k14): Ausgang ist `staffel_ende` (S-460), dieselben Schalter, kein neuer. Löst sich eine
Stufe in `eskalieren` oder `weiterstufen` zum Architekten auf, verweigert sie `eskalationsziel_architekt` (T-45: Weigerung, kein Weckweg); `weiterstufen` lässt
die Eskalation dann, wo sie ist. Dasselbe gilt auf dem Weg von Is-alive in die Staffel: `bus.plattform_senden` verweigert jede Runde, deren Empfänger der Architekt
wäre, bevor etwas geschrieben ist (Befund 1 der Nachbesserung). Nach dem Ausgang onhold an der letzten Stufe steht die Zeile „wartet auf Gründer“ in `menschwarten.liste` (nur Anzeige, keine
Nachricht an den Gründer, kein Übergang aus onhold). Der OPL-Befund aus G-37 ist nicht gebaut. Nachbesserung S-596 (Sammelbefunde): `weiterstufen` schreibt die
Weigerung `eskalationsziel_architekt` als REFUSED `eskalation.weiterstufen` in die Kette, einmal je Eskalation und Runde (Befund 1); die Zeile hängt an der Marke
`staffel_ende:<ES-n>` aus `staffel_ende`, nicht an der Zahl der Stufen in den Daten (Befund 2); entfällt jede Stufe nach der laufenden, weil ihr Empfänger
derselbe ist, ist die laufende die letzte (`_am_ende`, Befund 3). Checked by: tests/test_c_k14_eskalation.py (test_t43_…,
test_t44_…, test_t45_…, test_t49_…, test_t70_…, test_zeile_wartet_auf_gruender, test_s596_…).
"""
import json
from datetime import timedelta

import kern
import spur

ROLLEN = ("T-PO", "E-PO", "Stab")
P1_WEIGERUNG = "p1_weigerung"  # S-574 (D-2): eine Weigerung in P1, die als escalation.raise an den Gründer geht (`zielphase._weigerung_schreiben`)
AGENT_CODE = "agent_code"  # S-574 (D-2): escalation.raise eines Agenten über `bus.code_senden`
# Nachbesserung S-735 (Befund 2): die Frist eines Wartezustands (`takt._wartefrist_auswerten`). Ihr Anlass hält, solange der Gegenstand im Zustand steht, zu dem
# die Marke `wartefrist:<Kennung>:<Zustand>` des Takts gilt und seit ihr eine Nachricht zu diesem Vorgang hinausging (`_WARTEFRIST_HAELT`).
WARTEFRIST = "wartefrist"
# Nachbesserung S-502 (H-46 Ablauf): ein Außenschritt über seiner Fälligkeit mit `ablauf` eskalieren (`takt._aussen_ablauf`). Ihr Anlass hält, solange ein
# Schritt am Bezug offen ist, dessen Marke `aussen_erinnert:<AS-n>:ablauf` gilt, und seit ihr eine Nachricht an den Stab dazu hinausging (`_AUSSEN_ABLAUF_HAELT`).
AUSSEN_ABLAUF = "aussen_ablauf"
# S-1666: die Eskalation nach den Tagesmahnungen (`takt._mahnen`). Ihr Anlass hält, solange die Marke `mahnung:<Gegenstand>` steht.
MAHNUNG = "mahnung"
ANLASS_GRUENDE = ("retro_frist", "aussen_frist", "stab_verb", P1_WEIGERUNG, AGENT_CODE, WARTEFRIST, AUSSEN_ABLAUF, MAHNUNG)  # S-574: sie enden mit ihrem Anlass (`anlass_beenden`)
VORLAEUFIG = ("barriere_frist", *ANLASS_GRUENDE)  # S-574: Gründe, die von selbst enden; sie ersetzen nie einen Grund, der eine Entscheidung braucht
AUSGAENGE = ("geloest", "onhold")  # wartet_mensch ist kein Ende (D-6)
PLATTFORM = "takt"
# S-460 (NZ-11, A-225, A-209): kein Eskalationsziel ist der Architekt, weder als Rolle noch mit seiner Kennung.
ARCHITEKT = "unternehmensarchitekt"
NIE_ZIEL = ("Architekt", ARCHITEKT)
ONHOLD = "onhold"
SCHALTER_ONHOLD = "staffel_onhold"  # laufzeit/konfiguration.json, nur genau true; setzt nur der Gründer
KOPIE_CODE = "info.system.notice"  # die Kopie an den Architekten, sofort mit bus.MITWISSEN erledigt
# Nachbesserung S-596, Befund 2: Marke `staffel_ende:<ES-n>` in `takt_versuche`, geschrieben nur von `staffel_ende` mit dem Ausgang onhold nach der letzten
# Stufe. Sie trägt die Zeile „wartet auf Gründer“ (`menschwarten._gruender`), unabhängig davon, wie viele Stufen die Daten später haben.
STAFFEL_ENDE_MARKE = "staffel_ende:"


def _zahl(wert):
    return isinstance(wert, int) and not isinstance(wert, bool) and wert > 0


def stufen(daten=None):
    """[{stufe, ziel, code, planung_min, negative_pruefungen, mensch_min}] in der Reihenfolge der Daten. Eine Zeile ohne Ziel, ohne Code oder ohne gültige
    Frist wird verweigert, nie ergänzt."""
    import is_alive  # erst hier: is_alive lädt planung, planung lädt bus, bus lädt dieses Modul
    daten = daten if daten is not None else is_alive.laden()
    zeilen = daten.get("eskalation")
    if not zeilen:
        raise kern.Verweigert("eskalationsziel_fehlt")
    ergebnis = []
    for nummer, zeile in enumerate(zeilen, 1):
        if not zeile.get("ziel") or not zeile.get("code"):
            raise kern.Verweigert("eskalationsziel_ungueltig", stufe=nummer, ziel=str(zeile.get("ziel") or ""))
        if zeile["ziel"] in NIE_ZIEL:  # S-460 (NZ-11): Eskalationen zu Inhalten gehen an den Stab, nie an den Architekten
            raise kern.Verweigert("eskalationsziel_architekt", stufe=nummer, ziel=str(zeile["ziel"]))
        fristen = zeile.get("fristen") or {}
        negativ = daten["reaktionen"].get(fristen.get("umsetzung"))
        for feld, wert in (("planung_min", fristen.get("planung_min")), ("umsetzung", negativ), ("mensch_min", fristen.get("mensch_min"))):
            if not _zahl(wert):
                raise kern.Verweigert("eskalationsfrist_fehlt", stufe=nummer, feld=feld)
        ergebnis.append({"stufe": nummer, "ziel": zeile["ziel"], "code": zeile["code"], "planung_min": fristen["planung_min"],
                         "negative_pruefungen": negativ, "mensch_min": fristen["mensch_min"]})
    return ergebnis


def empfaenger(db, rolle, gegenstand, m):
    """Der Agent zur Rolle am Gegenstand (Kennung eines Eintrags): T-PO seines Teams, E-PO seiner Einheit oder der Stab. Die Kennung eines
    Agenten bleibt, wie sie ist."""
    zeile = db.execute("SELECT team, einheit FROM eintraege WHERE id = ?", (gegenstand,)).fetchone()
    team = (m["teams"].get(zeile["team"] or "") if zeile else None) or {}
    an = rolle
    if rolle == "T-PO":
        an = team.get("po_agent")
    elif rolle == "E-PO":
        einheit = team.get("unit") or (zeile["einheit"] if zeile else "") or ""
        an = ((m["units"].get(einheit) or {}).get("tandem") or {}).get("po_agent")
    elif rolle == "Stab":
        an = kern.STAB_AGENT
    agent = m["agents"].get(an or "")
    if agent is None or agent.get("status") == "archiviert":
        raise kern.Verweigert("empfaenger_unbekannt", an=rolle, gegenstand=gegenstand)
    return an


# --- S-574 (D-2): eine offene Eskalation je Gegenstand ----------------------------------

def offen(db, gegenstand):
    """Die offene Eskalation am Gegenstand oder None."""
    return db.execute("SELECT * FROM eskalationen WHERE gegenstand = ? AND ende = ''", (gegenstand,)).fetchone()


def offen_fuer_plattform(db, gegenstand):
    """Nachbesserung S-574 (Befund 5): die offene Eskalation am Gegenstand, die eine Eskalation der Plattform dort aufhält, oder None. Eine, die nur den Grund
    eines Agenten trägt (`AGENT_CODE` aus `bus.code_senden`, noch ohne Nachricht der Staffel), hält keine auf: Ein Agent hat kein Recht, die Staffel am
    Gegenstand zu unterdrücken. Eskaliert die Plattform dann, übernimmt die Staffel dieselbe Zeile (`runde_buchen`); es bleibt eine je Gegenstand."""
    zeile = offen(db, gegenstand)
    if zeile is not None and not zeile["nachricht"] and zeile["grund"] == AGENT_CODE:
        return None
    return zeile


def _stufe(zeile):
    """Die Stufe der Staffel, auf der die Eskalation steht; 0, solange keine Nachricht der Staffel zu ihr gehört (nur aus `aufnehmen`)."""
    return zeile["stufe"] if zeile and zeile["nachricht"] else 0


def _hat(db, kennung, an, stufe, grund):
    """Vermerkt `an` als Empfänger der Eskalation. Liefert, ob er neu ist."""
    return db.execute("INSERT OR IGNORE INTO eskalation_empfaenger (eskalation, an, stufe, grund, ts) VALUES (?, ?, ?, ?, ?)",
                      (kennung, an, stufe, grund, kern.jetzt_iso())).rowcount == 1


def aufnehmen(db, gegenstand, grund, an, runde=0):
    """(Kennung, neu): nimmt einen Grund in die offene Eskalation des Gegenstands auf oder eröffnet sie. `neu` heißt, dass `an` sie noch nicht hat; nur dann
    sendet der Aufrufer `escalation.raise`. Ein leeres `an` heißt: niemand da, sie ist ohne Empfänger offen. Gesendet wird hier nichts. Läuft sie über die Staffel (S-598), bleiben Grund, Stufe und Runde, wie sie sind."""
    zeile = offen(db, gegenstand)
    if zeile is None:
        kennung = kern.neue_id(db, "ES")
        db.execute("INSERT INTO eskalationen (id, gegenstand, grund, stufe, runde, seit) VALUES (?, ?, ?, 1, ?, ?)", (kennung, gegenstand, grund, runde, kern.jetzt_iso()))
        stufe = 1
    else:
        kennung = zeile["id"]
        haben = [z["an"] for z in db.execute("SELECT an FROM eskalation_empfaenger WHERE eskalation = ?", (kennung,))]
        neu = bool(an and haben) and an not in haben  # ohne bisherigen Empfänger ist er der erste, keine nächste Stufe
        stufe = zeile["stufe"] + (1 if neu else 0)
        if zeile["nachricht"]:
            stufe = zeile["stufe"]
        else:
            bleibt = zeile["grund"] if grund in VORLAEUFIG else grund
            db.execute("UPDATE eskalationen SET grund = ?, runde = ?, stufe = ? WHERE id = ?", (bleibt, runde, stufe, kennung))
    neu = bool(an) and _hat(db, kennung, an, stufe, grund)
    kern.nachweis("eskalation.aufnehmen", {"id": kennung, "gegenstand": gegenstand, "grund": grund, "an": an, "runde": runde, "stufe": stufe, "neu": neu}, db=db)
    return kennung, neu


def beenden(db, gegenstand, ausgang, grund=""):
    """Beendet die offene Eskalation am Gegenstand, mit `grund` nur, wenn sie ihn zuletzt trägt. Liefert, ob es eine gab. Danach ist eine neue möglich.
    Eine, die über die Staffel läuft (S-598), beendet sie nicht: Die verlangt die Antwort des Empfängers (`abschliessen`)."""
    zeile = offen(db, gegenstand)
    if zeile is None or zeile["nachricht"] or (grund and zeile["grund"] != grund):
        return False
    db.execute("UPDATE eskalationen SET ende = ?, ausgang = ? WHERE id = ?", (kern.jetzt_iso(), ausgang, zeile["id"]))
    kern.nachweis("eskalation.beenden", {"id": zeile["id"], "gegenstand": gegenstand, "ausgang": ausgang}, db=db)
    return True


# Der wartende Schritt ist an den Stab eskaliert, seit der Bediener zuletzt davon hörte (Marke sofort: Zeitpunkt und Bediener). Die zweite Meldung an den
# Architekten als Bediener trägt dieselbe Marke frist und ist keine Eskalation.
_AUSSEN_WARTET = ("SELECT 1 FROM aussenschritte a JOIN takt_versuche f ON f.schluessel = 'aussen_erinnert:' || a.id || ':frist' "
                  "JOIN takt_versuche s ON s.schluessel = 'aussen_erinnert:' || a.id || ':sofort' WHERE a.bezug = ? AND a.status = 'anfrage' AND EXISTS "
                  "(SELECT 1 FROM nachrichten n WHERE n.vorgang = 'aussen_frist:' || a.id AND n.von = 'takt' AND n.an = ? AND n.code NOT LIKE 'info.%' "
                  "AND n.erstellt >= substr(s.zustand, 1, instr(s.zustand || ' ', ' ') - 1))")
# Nachbesserung S-735 (Befund 2): Der Gegenstand steht noch in dem Zustand, dessen Frist der Takt ausgewertet hat (Marke wartefrist:<Kennung>:<Zustand>, ihr
# Zustand ist der Zeitpunkt), und seit der Marke ging dazu eine Nachricht hinaus. Der Zustand ist je Tabelle die Spalte status.
_WARTEFRIST_HAELT = ("SELECT 1 FROM takt_versuche v JOIN (SELECT status FROM freigaben WHERE id = ?1 UNION ALL SELECT status FROM termine WHERE id = ?1 "
                     "UNION ALL SELECT status FROM aussenschritte WHERE id = ?1 UNION ALL SELECT status FROM eintraege WHERE id = ?1 "
                     "UNION ALL SELECT status FROM planungen WHERE id = ?1) g ON v.schluessel = 'wartefrist:' || ?1 || ':' || g.status "
                     "WHERE EXISTS (SELECT 1 FROM nachrichten n WHERE n.vorgang = v.schluessel AND n.von = 'takt' AND n.erstellt >= v.zustand)")
# Nachbesserung S-735 (Befund 1 der zweiten Prüfung): Die Frist eines Außenschritts eskaliert an seinem Bezug (wie `aussen_frist`, D-2). Sie hält, solange ein
# Außenschritt am Bezug noch in dem Zustand steht, dessen Marke gilt, und seit ihr eine Nachricht dazu hinausging.
_WARTEFRIST_AUSSEN_HAELT = ("SELECT 1 FROM aussenschritte a JOIN takt_versuche v ON v.schluessel = 'wartefrist:' || a.id || ':' || a.status WHERE a.bezug = ? "
                            "AND EXISTS (SELECT 1 FROM nachrichten n WHERE n.vorgang = v.schluessel AND n.von = 'takt' AND n.erstellt >= v.zustand)")
# Nachbesserung S-502 (H-46 Ablauf): Ein Schritt am Bezug ist noch offen, seine Marke ablauf steht (Zustand: Zeitpunkt), und seit ihr ging dazu eine Nachricht
# des Takts an den Stab hinaus, die keine Kenntnis ist.
_AUSSEN_ABLAUF_HAELT = ("SELECT 1 FROM aussenschritte a JOIN takt_versuche v ON v.schluessel = 'aussen_erinnert:' || a.id || ':ablauf' WHERE a.bezug = ? "
                        "AND a.status IN ('anfrage', 'in_arbeit') AND EXISTS (SELECT 1 FROM nachrichten n WHERE n.vorgang = 'aussen_frist:' || a.id "
                        "AND n.von = 'takt' AND n.an = ? AND n.code NOT LIKE 'info.%' AND n.erstellt >= v.zustand)")


# S-1666: Eine eskalierte Mahnung am Gegenstand selbst oder an einem seiner Außenschritte (Marke mahnung:<Gegenstand>, JSON) ist noch nicht erledigt.
_MAHNUNG_HAELT = ("SELECT 1 FROM takt_versuche WHERE (schluessel = 'mahnung:' || ?1 OR schluessel IN (SELECT 'mahnung:' || id FROM aussenschritte WHERE bezug = ?1)) "
                  "AND json_extract(zustand, '$.eskaliert')")


def _anlass_haelt(db, zeile):
    """Läuft noch die Retro, wartet noch ein gemeldeter Außenschritt am Gegenstand, oder ist eine `escalation.raise` dazu bei einem Empfänger offen?"""
    gegenstand = zeile["gegenstand"]
    return any(db.execute(sql, werte).fetchone() for sql, werte in (
        ("SELECT 1 FROM termine WHERE id = ? AND status IN ('angefragt', 'laeuft')", (gegenstand,)),
        (_AUSSEN_WARTET, (gegenstand, kern.STAB_AGENT)),
        (_WARTEFRIST_HAELT, (gegenstand,)),
        (_WARTEFRIST_AUSSEN_HAELT, (gegenstand,)),
        (_AUSSEN_ABLAUF_HAELT, (gegenstand, kern.STAB_AGENT)),
        (_MAHNUNG_HAELT, (gegenstand,)),
        ("SELECT 1 FROM nachrichten n JOIN eskalation_empfaenger e ON e.an = n.an WHERE e.eskalation = ? AND n.vorgang = ? AND n.code = 'escalation.raise' "
         "AND n.status = 'offen'", (zeile["id"], gegenstand))))


def _zu_ende(db, gegenstand=""):
    marken = ", ".join("?" * len(ANLASS_GRUENDE))
    return [z for z in db.execute(f"SELECT * FROM eskalationen WHERE ende = '' AND nachricht = '' AND grund IN ({marken}) AND (? = '' OR gegenstand = ?) ORDER BY rowid",
                                  (*ANLASS_GRUENDE, gegenstand, gegenstand)).fetchall() if not _anlass_haelt(db, z)]


def mahnung_beendet(db, gegenstand):
    """S-1666: Die Marke einer Mahnung ist gefallen. Beendet die Eskalation aus einer Mahnung am Gegenstand, außer ein anderer Anlass hält sie noch."""
    for zeile in _zu_ende(db, gegenstand):
        if zeile["grund"] == MAHNUNG:
            beenden(db, gegenstand, "anlass_beendet", MAHNUNG)


def anlass_beenden():
    """S-574 (D-2): je Durchgang des Takts. Eine Eskalation aus `melden` endet mit ihrem Anlass; danach ist am Gegenstand wieder eine möglich."""
    with kern.lesen() as db:
        if not _zu_ende(db):
            return
    with kern.transaktion() as db:
        for zeile in _zu_ende(db):
            beenden(db, zeile["gegenstand"], "anlass_beendet")


GEGENSTAND_BEENDET = "gegenstand_beendet"  # S-822 (F-229:k1): Ausgang einer Eskalation, deren Gegenstand abgenommen oder verworfen ist
ENDZUSTAENDE = ("abgenommen", "verworfen")
_BEENDETE_GEGENSTAENDE = ("SELECT e.* FROM eskalationen e JOIN eintraege t ON t.id = e.gegenstand WHERE e.ende = '' AND t.status IN (?, ?) ORDER BY e.rowid")
# S-847 (F-229:k1): offene `escalation.raise` an einem abgenommenen oder verworfenen Vorgang, auch ohne Eskalationszeile (Altfälle, auch an Gruender)
_BEENDETE_NACHRICHTEN = ("SELECT n.id, n.an, n.vorgang FROM nachrichten n JOIN eintraege t ON t.id = n.vorgang WHERE n.code = 'escalation.raise' "
                         "AND n.status = 'offen' AND t.status IN (?, ?) ORDER BY n.rowid")


def gegenstand_beendet(db=None):
    """S-822 (F-229:k1): Beendet jede offene Eskalation, auch eine der Staffel (S-598), deren Gegenstand abgenommen oder verworfen ist: Ausgang
    `gegenstand_beendet`, Akteur Plattform, Nachweis `eskalation.gegenstand_beendet` je Eskalation. Die offenen Nachrichten der Staffel sind danach erledigt
    (mit `bus.MITWISSEN`), denn niemand muss mehr antworten. Eine Eskalation an einem offenen Gegenstand bleibt offen. Derselbe Durchgang beendet beim ersten Lauf
    die Altfälle. Ohne `db` je Durchgang des Takts (eigene Transaktion, nur wenn etwas zu beenden ist). Liefert die Kennungen."""
    if db is None:
        with kern.lesen() as lesend:
            if not (lesend.execute(_BEENDETE_GEGENSTAENDE, ENDZUSTAENDE).fetchall() or lesend.execute(_BEENDETE_NACHRICHTEN, ENDZUSTAENDE).fetchall()):
                return []
        with kern.transaktion() as schreibend:
            return gegenstand_beendet(schreibend)
    import bus
    ts, kennungen = kern.jetzt_iso(), []
    for zeile in db.execute(_BEENDETE_GEGENSTAENDE, ENDZUSTAENDE).fetchall():
        db.execute("UPDATE eskalationen SET ende = ?, ausgang = ? WHERE id = ?", (ts, GEGENSTAND_BEENDET, zeile["id"]))
        db.execute("UPDATE nachrichten SET status = 'erledigt', erledigt_code = ?, erledigt_ts = ? WHERE status = 'offen' "
                   "AND id IN (SELECT nachricht FROM eskalation_nachrichten WHERE eskalation = ?)", (bus.MITWISSEN, ts, zeile["id"]))
        kern.nachweis("eskalation.gegenstand_beendet", {"id": zeile["id"], "gegenstand": zeile["gegenstand"], "ausgang": GEGENSTAND_BEENDET, "akteur": PLATTFORM,
                                                         "stufe": zeile["stufe"], "eskalationsrunde": zeile["runde"]}, akteur=PLATTFORM, db=db)
        kennungen.append(zeile["id"])
    for n in db.execute(_BEENDETE_NACHRICHTEN, ENDZUSTAENDE).fetchall():  # S-847: Nachrichten ohne Eskalationszeile; je Schließung ein Nachweis
        db.execute("UPDATE nachrichten SET status = 'erledigt', erledigt_code = ?, erledigt_ts = ? WHERE id = ? AND status = 'offen'", (bus.MITWISSEN, ts, n["id"]))
        kern.nachweis("eskalation.gegenstand_beendet", {"id": n["id"], "nachricht": n["id"], "gegenstand": n["vorgang"], "an": n["an"], "ausgang": GEGENSTAND_BEENDET,
                                                         "akteur": PLATTFORM}, akteur=PLATTFORM, db=db)
        kennungen.append(n["id"])
    return kennungen


def melden(db, von, gegenstand, grund, an, vorgang, text):
    """S-574 (D-2): nimmt den Grund in die Eskalation am Gegenstand auf und benachrichtigt `an` mit `escalation.raise`. Liegt eine der Plattform dazu noch unbeantwortet
    bei ihm, bekommt ein Agent stattdessen einen Auftrag zu ihr, mit derselben Decke (er weckt nicht mehr als sie) und mit Diagnosepaket (S-597). Ein Mensch bekommt jeden Fall
    als `escalation.raise`. Nach der Antwort ist der nächste Fall wieder eine, auch wenn die Zeile noch offen ist. Liefert die Kennung der Nachricht."""
    import bus
    for zeile in _zu_ende(db, gegenstand):  # der Durchgang, der sie beendet, kommt erst noch
        beenden(db, zeile["gegenstand"], "anlass_beendet")
    vorher = db.execute("SELECT MIN(p.ts) FROM eskalation_empfaenger p JOIN eskalationen e ON e.id = p.eskalation WHERE e.gegenstand = ? AND p.an = ?",
                        (gegenstand, an)).fetchone()[0]  # seit wann er an diesem Gegenstand Empfänger ist, vor diesem Fall
    kennung, _ = aufnehmen(db, gegenstand, grund, an)
    if an in kern.MENSCHEN or not _liegt_bei(db, von, gegenstand, an, vorher):
        return bus.systemnachricht(db, von, an, "escalation.raise", vorgang, text, decke="ask")
    return bus.systemnachricht(db, von, an, bus.AUFTRAG, vorgang, f"Zur offenen Eskalation {kennung}: {text}", decke="ask", paket=True)


def _liegt_bei(db, von, gegenstand, an, seit):
    """Hat `an` eine unbeantwortete `escalation.raise` der Plattform zum Gegenstand, unmittelbar oder zu einem seiner Außenschritte (Vorgang `aussen_frist:<AS-n>`
    oder, Nachbesserung S-735, `wartefrist:<AS-n>:<Zustand>`, seit S-1666 auch `mahnung:<AS-n>` und `mahnung:<Gegenstand>`)? Nachbesserung S-735 (dritte Prüfung, Befund 1): ebenso die Frist eines Wartezustands am
    Gegenstand selbst (Vorgang `wartefrist:<Gegenstand>:<Zustand>`, etwa einer Story, einer Planung, einer Freigabe oder eines Termins). Vom Absender `von` selbst (ein
    Stab-Verb steht unter dem Stab) zählt eine nur, wenn `an` am Gegenstand schon Empfänger war, `seit`. Die eines anderen Agenten zählt nie."""
    import bus
    sender = sorted(bus.PLATTFORM_ABSENDER)
    eigene = f"wartefrist:{gegenstand}:"
    return db.execute("SELECT 1 FROM nachrichten WHERE an = ? AND code = 'escalation.raise' AND status = 'offen' AND (vorgang = ? OR vorgang IN "
                      "(SELECT 'aussen_frist:' || id FROM aussenschritte WHERE bezug = ?) OR vorgang IN "
                      "(SELECT 'wartefrist:' || id || ':' || status FROM aussenschritte WHERE bezug = ?) OR vorgang = 'mahnung:' || ? OR vorgang IN "
                      "(SELECT 'mahnung:' || id FROM aussenschritte WHERE bezug = ?) OR substr(vorgang, 1, ?) = ?) "
                      f"AND (von IN ({', '.join('?' * len(sender))}) OR (von = ? AND ? <= erstellt))",
                      (an, gegenstand, gegenstand, gegenstand, gegenstand, gegenstand, len(eigene), eigene, *sender, von, seit)).fetchone() is not None


# --- Runde, Frist, Antwort und Abschluss (S-598) ---------------------------

def _frist(db, stufe, gegenstand):
    """(Art, Wert) der Frist der Stufe am Gegenstand."""
    import menschwarten
    if any(e["bezug"] == gegenstand or e["kennung"] == gegenstand for e in menschwarten.liste(db)):
        return "mensch", stufe["mensch_min"]
    eintrag = db.execute("SELECT status FROM eintraege WHERE id = ?", (gegenstand,)).fetchone()
    if gegenstand.startswith(("PL-", "ZV-")) or (eintrag and eintrag["status"] == "entwurf"):
        return "planung", stufe["planung_min"]
    return "umsetzung", stufe["negative_pruefungen"]


def runde_vorbereiten(db, ziel, gegenstand, nummer=0):
    """Stufe und Frist der nächsten Runde, vor der Nachricht, liest nur. `nummer` nennt die Stufe, sonst gilt die erste mit diesem Ziel. None: kein Ziel der Staffel.
    Ungültige oder fremde Daten halten die Eskalation an eine Rolle nicht auf: Stufe 0, ohne Frist. Ohne Frist ist auch eine Nachricht unter der laufenden Stufe."""
    runde = {"stufe": 0, "frist": "", "frist_bis": ""} if nummer or ziel in ROLLEN else None
    try:
        stufe = next((s for s in stufen() if (s["stufe"] == nummer if nummer else s["ziel"] == ziel)), None)
        art, wert = _frist(db, stufe, gegenstand) if stufe else ("", 0)
    except (kern.Verweigert, ValueError, KeyError, TypeError, AttributeError):
        return runde
    if stufe is None:
        return runde
    laufend = offen(db, gegenstand)
    if stufe["stufe"] < _stufe(laufend):
        return {"stufe": stufe["stufe"], "frist": "", "frist_bis": ""}
    bis = "" if art == "umsetzung" else (kern.jetzt() + timedelta(minutes=wert)).isoformat(timespec="seconds")
    return {"stufe": stufe["stufe"], "frist": f"{art}:{wert}", "frist_bis": bis}


def runde_buchen(db, gegenstand, runde, empfaenger_agent, nachricht, grund):
    """Eröffnet die Eskalation am Gegenstand oder bucht die nächste Runde der offenen; unter ihrer Stufe kommt nur die Nachricht dazu. Liefert die Angaben für den
    Nachweis der Nachricht, bei einer Nachricht ohne eigene Runde die der laufenden.
    RS-16 (S-460-N1): Der Grund bleibt ab der ersten Nachricht der Staffel. Eine spätere Runde, auch die von Is-alive an eskalation[0], ändert
    `eskalationen.grund` nicht; ihr Text steht in der Nachricht und beim Empfänger (`_hat`). Hat die offene Zeile noch keine Nachricht der Staffel (nur aus
    `aufnehmen`), beginnt die Staffel jetzt, und der Grund wird gesetzt. Die Kopie an den Architekten richtet sich nach dem gespeicherten Grund."""
    ts, zeile = kern.jetzt_iso(), offen(db, gegenstand)
    kennung = zeile["id"] if zeile else kern.neue_id(db, "ES")
    db.execute("INSERT INTO eskalation_nachrichten (nachricht, eskalation) VALUES (?, ?)", (nachricht, kennung))
    if runde["stufe"] < _stufe(zeile):
        return {"eskalation": kennung, "stufe": zeile["stufe"], "eskalationsrunde": zeile["runde"], "frist": zeile["frist"], "ohne_runde": True}
    gespeichert = zeile["grund"] if zeile is not None and zeile["nachricht"] else (grund or "")  # RS-16: ab der ersten Nachricht der Staffel bleibt er
    if zeile is None:
        nummer = 1
        db.execute("INSERT INTO eskalationen (id, gegenstand, grund, stufe, runde, seit, frist, frist_bis, empfaenger, nachricht) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?)",
                   (kennung, gegenstand, gespeichert, runde["stufe"], ts, runde["frist"], runde["frist_bis"], empfaenger_agent, nachricht))
    else:
        nummer = zeile["runde"] + 1 if zeile["nachricht"] else 1  # vorher nur aus `aufnehmen`: Die Staffel beginnt jetzt
        db.execute("UPDATE eskalationen SET grund = ?, stufe = ?, runde = ?, seit = ?, frist = ?, frist_bis = ?, empfaenger = ?, nachricht = ? WHERE id = ?",
                   (gespeichert, runde["stufe"], nummer, ts, runde["frist"], runde["frist_bis"], empfaenger_agent, nachricht, kennung))
    _hat(db, kennung, empfaenger_agent, runde["stufe"], grund or "")
    _kopie_architekt(db, gegenstand, runde["stufe"], zeile, gespeichert, empfaenger_agent)
    return {"eskalation": kennung, "stufe": runde["stufe"], "eskalationsrunde": nummer, "frist": runde["frist"]}


def abgelaufen(db, jetzt=None):
    """Offene Eskalationen, deren Frist vorbei ist, liest nur. Frist in Minuten: Die Zeit zählt `fristuhr`. Frist `umsetzung:N` (S-460, Befund 1): Is-alive
    hat seit der Nachricht der laufenden Runde N negative Prüfungen an der Story im selben Stand gezählt (`umsetzung_zaehlen`)."""
    import fristuhr
    ergebnis = []
    for z in db.execute("SELECT * FROM eskalationen WHERE ende = '' AND (frist_bis != '' OR frist LIKE 'umsetzung:%') ORDER BY rowid").fetchall():
        if z["frist_bis"]:
            if fristuhr.verstrichen_min(db, z["seit"], jetzt, z["gegenstand"]) >= int(z["frist"].split(":", 1)[1]):
                ergebnis.append(z["id"])
            continue
        marke = _umsetzung_marke(db, z["gegenstand"])
        try:
            noetig = int(z["frist"].split(":", 1)[1])
        except ValueError:
            continue
        if z["nachricht"] and marke.get("eskalation") == z["id"] and marke.get("runde") == z["runde"] and marke.get("pruefungen", 0) >= noetig > 0:
            ergebnis.append(z["id"])
    return ergebnis


# S-460, Befund 1: Die Frist `umsetzung` ist die Zahl der negativen Prüfungen von Is-alive, keine Zeit. Gezählt wird je Eskalation, Runde und Stand der Story
# (Status|Runde) in `takt_versuche`; unter dem Präfix von Is-alive räumt `is_alive_wecken.reagieren` die Marke mit ihrer Story.
UMSETZUNG_MARKE = "isalive:umsetzung:"


def _umsetzung_marke(db, gegenstand):
    zeile = db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = ?", (UMSETZUNG_MARKE + gegenstand,)).fetchone()
    try:
        marke = json.loads(zeile["zustand"]) if zeile else {}
    except ValueError:
        return {}
    return marke if isinstance(marke, dict) else {}


def umsetzung_zaehlen(db, gegenstand, stand):
    """S-460, Befund 1: Is-alive meldet eine gezählte negative Prüfung an der Story (`is_alive_wecken._bei_steht`), in seiner Transaktion. Zählt sie gegen die
    Frist `umsetzung` der laufenden Runde, wenn am Gegenstand eine Eskalation der Staffel mit dieser Frist offen ist. Eine neue Runde oder ein neuer Stand der
    Story beginnt die Zählung neu. Liefert {eskalation, eskalationsrunde, pruefungen, frist} oder None (keine solche Eskalation). Is-alive sendet dafür nichts:
    weiter stuft nur `weiterstufen`, Is-alive bleibt bei eskalation[0]."""
    zeile = offen(db, gegenstand)
    if zeile is None or not zeile["nachricht"] or zeile["frist_bis"] or not zeile["frist"].startswith("umsetzung:"):
        return None
    marke = _umsetzung_marke(db, gegenstand)
    gleich = (marke.get("eskalation"), marke.get("runde"), marke.get("stand")) == (zeile["id"], zeile["runde"], stand)
    pruefungen = (marke.get("pruefungen", 0) if gleich else 0) + 1
    db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 0)",
               (UMSETZUNG_MARKE + gegenstand, json.dumps({"eskalation": zeile["id"], "runde": zeile["runde"], "stand": stand, "pruefungen": pruefungen},
                                                         sort_keys=True)))
    return {"eskalation": zeile["id"], "eskalationsrunde": zeile["runde"], "pruefungen": pruefungen, "frist": zeile["frist"]}


def eskalieren(db, gegenstand, grund, m):
    """Gibt den Gegenstand an die erste Stufe oder, ist seine Eskalation offen, an die nächste. Nach der letzten verweigert `letzte_stufe`. Liefert die Kennung.
    S-733 (D-6): Steht der Gegenstand in wartet_mensch, verweigert `gegenstand_wartet_mensch`: T-PO, E-PO und Stab können das Hindernis beim Gründer nicht lösen."""
    import bus
    import menschwarten
    kern.pflicht(gegenstand=gegenstand, grund=grund)
    if menschwarten.wartet(db, gegenstand):
        raise kern.Verweigert("gegenstand_wartet_mensch", gegenstand=gegenstand, an="gruender")
    zeile, alle = offen(db, gegenstand), stufen()
    nummer = _stufe(zeile) + 1
    if nummer > len(alle):
        raise kern.Verweigert("letzte_stufe", gegenstand=gegenstand, eskalation=zeile["id"])
    stufe = alle[nummer - 1]
    _nie_architekt(empfaenger(db, stufe["ziel"], gegenstand, m), nummer, gegenstand)  # S-596 (T-45): auch nicht als aufgelöster Empfänger
    bus.plattform_senden(db, "plattform", stufe["ziel"], stufe["code"], gegenstand, grund, stufe=nummer)
    return offen(db, gegenstand)["id"]


def _nie_architekt(an, nummer, gegenstand):
    """S-596 (T-45; A-225, A-209, NZ-11): Löst sich eine Stufe zum Architekten auf, verweigert sie `eskalationsziel_architekt`. Es gibt keinen Weckweg zu ihm
    (bus: Mensch und Architekt weckt der Takt nie) und keinen Ersatz-Empfänger."""
    if an in NIE_ZIEL or kern.ist_architekt(an or ""):
        raise kern.Verweigert("eskalationsziel_architekt", stufe=nummer, ziel=str(an), gegenstand=gegenstand)


def weiterstufen():
    """S-598 (H-45): je Durchgang des Takts. Ist die Frist der laufenden Runde abgelaufen, geht die Eskalation an die nächste Stufe der Daten, mit eigener Runde und
    Frist. Der Schalter sind die Antwortcodes: Ohne festgelegte könnte niemand antworten, dann geschieht nichts. Den Zielvorgang stuft `zielphase` weiter. Eine
    Stufe, deren Empfänger die laufende Runde schon hat, entfällt (nie an sich selbst); lässt sich eine nicht auflösen, bleibt die Eskalation, wo sie ist (kein
    Ersatz-Empfänger). Ist die Nachricht der laufenden Runde schon erledigt, bleibt sie auch dort. Nach der letzten Stufe gilt `staffel_ende` (S-460), ohne
    Schalter geschieht dort nichts. Checked by: tests/test_c_k14_eskalation.py, tests/test_eskalation_ende.py.
    Nachbesserung S-733 (Befund 1, D-6): Vorher ruht die Runde jeder Eskalation, deren Gegenstand in wartet_mensch steht (`_runden_ruhen`)."""
    _runden_ruhen()
    if not antwortcodes():
        return
    import bus
    with kern.lesen() as db:
        if not abgelaufen(db):
            return
    m, alle = kern.modell(), stufen()
    with kern.transaktion() as db:
        for kennung in abgelaufen(db):
            zeile = db.execute("SELECT * FROM eskalationen WHERE id = ?", (kennung,)).fetchone()
            try:
                stufe = _naechste_stufe(db, zeile, alle, m, weigern=True)
            except kern.Verweigert as fehler:  # Nachbesserung S-596, Befund 1: die Weigerung steht in der Kette, die Eskalation bleibt, wo sie ist
                _weigerung_festhalten(db, zeile, fehler)
                continue
            if stufe is not None:
                bus.plattform_senden(db, PLATTFORM, stufe["ziel"], stufe["code"], zeile["gegenstand"], zeile["grund"], stufe=stufe["stufe"])
                kern.nachweis("eskalation.weiterstufen", {"id": kennung, "gegenstand": zeile["gegenstand"], "von": zeile["stufe"], "stufe": stufe["stufe"]},
                              akteur=PLATTFORM, db=db)
            else:
                staffel_ende(db, zeile, alle, m)  # S-460: nach der letzten Stufe; ausgeschaltet geschieht nichts


# Nachbesserung S-596, Befund 1: Marke je Eskalation und Runde, deren Weiterstufen verweigert ist (`_weigerung_festhalten`). So steht die Weigerung einmal je
# Runde in der Kette und nicht in jedem Durchgang des Takts.
WEIGERUNG_MARKE = "eskalation_weigerung:"


def _weigerung_festhalten(db, zeile, fehler):
    """Nachbesserung S-596, Befund 1 (T-45): Verweigert die nächste Stufe (`eskalationsziel_architekt`), schreibt der Takt die Weigerung als REFUSED
    `eskalation.weiterstufen` in die Kette, einmal je Eskalation und Runde. Die Eskalation bleibt, wo sie ist; es gibt keinen Ersatz-Empfänger und keine
    Nachricht. Liefert, ob die Zeile neu geschrieben ist."""
    schluessel = f"{WEIGERUNG_MARKE}{zeile['id']}:{zeile['runde']}"
    if db.execute("INSERT OR IGNORE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 0)",
                  (schluessel, kern.jetzt_iso())).rowcount != 1:
        return False
    kern.nachweis("eskalation.weiterstufen", {**fehler.daten, "id": zeile["id"], "gegenstand": zeile["gegenstand"], "von": zeile["stufe"],
                                              "eskalationsrunde": zeile["runde"], "grund": fehler.grund}, "REFUSED", akteur=PLATTFORM, db=db)
    return True


# Nachbesserung S-733 (Befund 1): offene Runden der Staffel mit einer Frist in Minuten.
_RUNDEN_MIT_ZEIT = "SELECT * FROM eskalationen WHERE ende = '' AND nachricht != '' AND frist_bis != '' ORDER BY rowid"


def _runden_ruhen():
    """Nachbesserung S-733 (Befund 1, D-6: „24 h je Stufe bleibt für Hindernisse, die eine Stufe lösen kann“): je Durchgang des Takts. Steht der Gegenstand einer
    offenen Runde in wartet_mensch, kann die laufende Stufe das Hindernis nicht lösen; ihre Frist beginnt deshalb mit jedem Durchgang neu (`seit` und `frist_bis`
    ab jetzt, Stufe, Runde, Empfänger und Nachricht bleiben). Nach der Rückkehr hat die Stufe ihre volle Frist. Ohne wartenden Gegenstand keine Transaktion."""
    import menschwarten
    with kern.lesen() as db:
        if not any(menschwarten.wartet(db, z["gegenstand"]) for z in db.execute(_RUNDEN_MIT_ZEIT).fetchall()):
            return
    with kern.transaktion() as db:
        jetzt = kern.jetzt()
        for zeile in db.execute(_RUNDEN_MIT_ZEIT).fetchall():
            if not menschwarten.wartet(db, zeile["gegenstand"]):
                continue
            try:
                bis = (jetzt + timedelta(minutes=int(zeile["frist"].split(":", 1)[1]))).isoformat(timespec="seconds")
            except (ValueError, IndexError):
                bis = zeile["frist_bis"]
            db.execute("UPDATE eskalationen SET seit = ?, frist_bis = ? WHERE id = ?", (kern.jetzt_iso(), bis, zeile["id"]))


def _naechste_stufe(db, zeile, alle, m, weigern=False):
    """Die Stufe, an die eine abgelaufene Eskalation geht, oder None. S-733 (D-6): nie, solange der Gegenstand in wartet_mensch steht.
    Nachbesserung S-596, Befund 1: Löst sich die nächste Stufe zum Architekten auf, ist es None; mit `weigern` (nur `weiterstufen`) geht die Weigerung
    `eskalationsziel_architekt` an den Aufrufer."""
    import menschwarten
    gegenstand = zeile["gegenstand"]
    stand = db.execute("SELECT status FROM eintraege WHERE id = ?", (gegenstand,)).fetchone()
    if not zeile["nachricht"] or not zeile["stufe"] or gegenstand.startswith("ZV-") or (stand and stand["status"] in ("abgenommen", "verworfen")):
        return None
    if menschwarten.wartet(db, gegenstand):
        return None  # S-733: kein Stufenlauf an Rollen ohne Befugnis; an den Gründer erinnert der Takt (`takt._mensch_erinnern`)
    if db.execute("SELECT 1 FROM nachrichten WHERE id = ? AND status = 'offen'", (zeile["nachricht"],)).fetchone() is None:
        return None  # schon beantwortet, bevor es Antwortcodes gab: Der Empfänger könnte sie nicht mehr schließen
    for stufe in alle[zeile["stufe"]:]:
        try:
            an = empfaenger(db, stufe["ziel"], gegenstand, m)
        except kern.Verweigert:
            return None
        if an != zeile["empfaenger"]:
            try:
                _nie_architekt(an, stufe["stufe"], gegenstand)  # S-596 (T-45): die Eskalation bleibt, wo sie ist
            except kern.Verweigert:
                if weigern:
                    raise
                return None
            return stufe
    return None


def _am_ende(db, zeile, alle, m):
    """Nachbesserung S-596, Befund 3: Steht die Eskalation an der letzten Stufe, die noch gilt? Ja an der letzten Stufe der Daten und dort, wo jede folgende
    Stufe entfällt, weil sich ihr Empfänger zu dem der laufenden Runde auflöst (nie an sich selbst). Lässt sich eine folgende nicht auflösen oder steht die
    Eskalation auf einer Stufe, die die Daten nicht mehr haben, ist sie nicht am Ende (kein Ersatz-Empfänger)."""
    if not zeile["stufe"] or zeile["stufe"] > len(alle):
        return False
    try:
        return all(empfaenger(db, s["ziel"], zeile["gegenstand"], m) == zeile["empfaenger"] for s in alle[zeile["stufe"]:])
    except kern.Verweigert:
        return False


def antwortcodes():
    """Die festgelegten Antwortcodes; leer, solange keine oder keine gültigen in den Daten stehen."""
    import is_alive
    daten = is_alive.laden().get("eskalation_abschluss")
    codes = daten.get("antwortcodes") if isinstance(daten, dict) else None
    return tuple(codes) if isinstance(codes, list) and all(isinstance(c, str) and c.strip() for c in codes) else ()


def _code_pruefen(code, erlaubt):
    import bus
    kern.pflicht(antwort_code=code)
    eintrag = kern.modell()["codes"].get(code)
    if code not in erlaubt or eintrag is None:
        raise kern.Verweigert("antwortcode_unbekannt", code=code, erlaubt=list(erlaubt))
    if bus.nur_kenntnis(code):  # H-42: eine Kenntnisnahme ist keine Antwort
        raise kern.Verweigert("antwortcode_keine_antwort", code=code)
    if eintrag.get("decke") not in ("auto", "ask"):
        raise kern.Verweigert("decke_mensch_entscheidet", code=code)


def _onhold(db, gegenstand):
    zeile = db.execute("SELECT status FROM eintraege WHERE id = ? UNION ALL SELECT status FROM planungen WHERE id = ?", (gegenstand, gegenstand)).fetchone()
    return zeile is not None and zeile["status"] == "onhold"


def beantworten(db, nachricht, code, agent):
    """Von `bus.erledigen`, vor dem Erledigen durch den Empfänger: Gehört die Nachricht zu einer offenen Eskalation, muss der Code ein Antwortcode sein. An der
    laufenden Runde ist die Antwort der Abschluss; an einer früheren schließt sie nichts, denn die Sache liegt beim Empfänger der laufenden. Ohne festgelegte
    Codes geschieht nichts."""
    zeile = db.execute("SELECT e.* FROM eskalation_nachrichten n JOIN eskalationen e ON e.id = n.eskalation WHERE n.nachricht = ? AND e.ende = ''", (nachricht,)).fetchone()
    erlaubt = antwortcodes() if zeile else ()
    if not erlaubt:
        return
    _code_pruefen(code, erlaubt)
    if zeile["nachricht"] == nachricht:
        onhold = _onhold(db, zeile["gegenstand"])
        abschliessen(db, zeile["id"], "onhold" if onhold else "geloest", code, PLATTFORM if onhold else agent)


def abschliessen(db, kennung, ausgang, antwort_code, akteur):
    """Beendet die Eskalation. `geloest` nur durch den Empfänger der laufenden Runde, `onhold` nur durch die Plattform und erst, wenn der Gegenstand onhold ist.
    Verweigert in dieser Reihenfolge: eskalation_unbekannt, eskalation_beendet, ausgang_unbekannt, nicht_empfaenger, ausgang_passt_nicht,
    antwortcode_nicht_festgelegt, dann den Code. Die offenen Nachrichten aller Runden sind danach erledigt, die früheren mit `bus.MITWISSEN`."""
    import bus
    zeile = db.execute("SELECT * FROM eskalationen WHERE id = ?", (kennung,)).fetchone()
    if zeile is None or not zeile["nachricht"]:  # ohne Nachricht der Staffel: endet mit ihrem Anlass (`beenden`)
        raise kern.Verweigert("eskalation_unbekannt", id=kennung)
    if zeile["ende"]:
        raise kern.Verweigert("eskalation_beendet", id=kennung)
    if ausgang not in AUSGAENGE:
        raise kern.Verweigert("ausgang_unbekannt", erlaubt=list(AUSGAENGE))
    if akteur != (PLATTFORM if ausgang == "onhold" else zeile["empfaenger"]):
        raise kern.Verweigert("nicht_empfaenger", id=kennung)
    if (ausgang == "onhold") != _onhold(db, zeile["gegenstand"]):
        raise kern.Verweigert("ausgang_passt_nicht", ausgang=ausgang)
    erlaubt = antwortcodes()
    if not erlaubt:
        raise kern.Verweigert("antwortcode_nicht_festgelegt", id=kennung)
    _code_pruefen(antwort_code, erlaubt)
    ts = kern.jetzt_iso()
    db.execute("UPDATE eskalationen SET ausgang = ?, antwort_code = ?, ende = ? WHERE id = ?", (ausgang, antwort_code, ts, kennung))
    db.execute("UPDATE nachrichten SET status = 'erledigt', erledigt_code = CASE WHEN id = ? THEN ? ELSE ? END, erledigt_ts = ? WHERE status = 'offen' "
               "AND id IN (SELECT nachricht FROM eskalation_nachrichten WHERE eskalation = ?)", (zeile["nachricht"], antwort_code, bus.MITWISSEN, ts, kennung))
    kern.nachweis("eskalation.abschliessen", {"id": kennung, "gegenstand": zeile["gegenstand"], "stufe": zeile["stufe"], "eskalationsrunde": zeile["runde"],
                                              "ausgang": ausgang, "antwort_code": antwort_code, "akteur": akteur}, db=db)
    return {"id": kennung, "ausgang": ausgang, "ende": ts}


# --- S-460 (Z-38 A-k9; H-45 Teil, NZ-11, k9-Negativ): das Ende der Staffel ------------------------------------

def onhold_an():
    """Ist der Schalter `staffel_onhold` eingeschaltet? Nur genau true in laufzeit/konfiguration.json. Fehlt er, ist er etwas anderes oder ist die Datei
    unlesbar, ist er aus (fail-closed). Liest nur; es gibt dafür kein Werkzeug, keinen Befehl und keine Zeile der Vollmacht."""
    try:
        return kern.konfiguration().get(SCHALTER_ONHOLD) is True
    except (kern.Verweigert, OSError, ValueError, TypeError, AttributeError):
        return False


def onhold_code():
    """Der Abschlusscode, mit dem die Plattform beim Ausgang onhold abschließt (`eskalation_abschluss.onhold_code` in is_alive.json). Ausgeliefert leer, den Wert
    setzt der Gründer. Leer, solange er fehlt, leer ist oder kein festgelegter Antwortcode ist."""
    import is_alive
    try:
        daten = is_alive.laden().get("eskalation_abschluss")
    except (OSError, ValueError):
        return ""
    code = daten.get("onhold_code") if isinstance(daten, dict) else None
    return code if isinstance(code, str) and code.strip() and code in antwortcodes() else ""


def onhold_ausgaenge():
    """Die Story-Zustände, aus denen die Plattform nach der letzten Stufe onhold setzt (Entscheidung des Gründers 03.12., E2): die Zustände, die Is-alive prüft
    (`erwartet` in is_alive.json), soweit die Übergangstabelle sie nach onhold erlaubt. Ein neuer Zustand in `erwartet` ohne Zeile in uebergaenge.json zählt
    nicht."""
    import is_alive
    import uebergaenge
    erwartet = is_alive.laden().get("erwartet")
    return tuple(z for z in (erwartet if isinstance(erwartet, dict) else {}) if uebergaenge.erlaubt("story", z, ONHOLD))


def vorlage_offen(db, gegenstand):
    """A3: Liegt eine Vorlage des Stabs an den Gründer zum Gegenstand offen (`melden` über die Stab-Verben, escalation.raise an gruender)? Dann bleibt die Eskalation
    offen, und der Takt setzt kein onhold."""
    return db.execute("SELECT 1 FROM nachrichten WHERE von = ? AND an = 'gruender' AND code = 'escalation.raise' AND vorgang = ? AND status = 'offen'",
                      (kern.STAB_AGENT, gegenstand)).fetchone() is not None


def wartet_auf_menschen(db, gegenstand):
    """S-460, Befund 2: Wartet der Gegenstand auf einen Menschen (`menschwarten.liste`: offener Außenschritt, offene Freigabe oder Termin bei Gruender, dem
    Sparring oder dem Architekten)? Dann setzt der Takt kein onhold, denn onhold ist ein Endzustand ohne Ausgang; die Eskalation bleibt offen. Liest nur."""
    import menschwarten
    return any(e["bezug"] == gegenstand or e["kennung"] == gegenstand for e in menschwarten.liste(db))


def staffel_ende(db, zeile, alle, m=None):
    """Die abgelaufene Runde an der letzten Stufe der Daten, in der offenen Transaktion von `weiterstufen`. Mit Schalter, an einer Story in einem Zustand aus
    `onhold_ausgaenge`, ohne Antwort des Empfängers und ohne offene Vorlage an den Gründer: Status onhold und `abschliessen` mit dem Abschlusscode, durch die
    Plattform, beides oder keines (Savepoint). Liefert die Kennung der Eskalation oder None. Für Ziel und Planung gibt es keinen Weg nach onhold (S-596).
    Nachbesserung S-596: Letzte Stufe ist auch die, nach der jede folgende entfällt (`_am_ende`, Befund 3). Mit dem Ausgang steht die Marke
    `STAFFEL_ENDE_MARKE` (Befund 2): An ihr hängt die Zeile „wartet auf Gründer“, nicht an der Zahl der Stufen, die die Daten später haben."""
    if not onhold_an() or not zeile["nachricht"] or not _am_ende(db, zeile, alle, m or kern.modell()):
        return None
    if db.execute("SELECT 1 FROM nachrichten WHERE id = ? AND status = 'offen'", (zeile["nachricht"],)).fetchone() is None:
        return None
    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (zeile["gegenstand"],)).fetchone()
    if eintrag is None or eintrag["ebene"] != "story" or eintrag["status"] not in onhold_ausgaenge():
        return None
    if vorlage_offen(db, eintrag["id"]):
        return None
    if wartet_auf_menschen(db, eintrag["id"]):  # Befund 2: was bei einem Menschen liegt, endet nicht unumkehrbar in onhold
        return None
    code = onhold_code()
    if not code:
        return None
    try:
        _code_pruefen(code, antwortcodes())
    except kern.Verweigert:
        return None
    vorher = eintrag["status"]
    db.execute("SAVEPOINT staffel_onhold")
    try:
        db.execute("UPDATE eintraege SET status = 'onhold', claim_agent = NULL, claim_instanz = NULL, claim_ablauf = NULL, geaendert = ? "
                   "WHERE id = ? AND status = ?", (kern.jetzt_iso(), eintrag["id"], vorher))
        abschliessen(db, zeile["id"], ONHOLD, code, PLATTFORM)
        db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 0)",
                   (STAFFEL_ENDE_MARKE + zeile["id"], kern.jetzt_iso()))  # Befund 2: im selben Savepoint wie Status und Abschluss
    except kern.Verweigert:
        db.execute("ROLLBACK TO SAVEPOINT staffel_onhold")
        db.execute("RELEASE SAVEPOINT staffel_onhold")
        return None
    db.execute("RELEASE SAVEPOINT staffel_onhold")
    kern.nachweis("eskalation.staffel_onhold", {"id": zeile["id"], "gegenstand": eintrag["id"], "von": vorher, "stufe": zeile["stufe"],
                                                "eskalationsrunde": zeile["runde"], "antwort_code": code}, akteur=PLATTFORM, db=db)
    spur.uebergang(db, eintrag["id"], vorher, ONHOLD, "staffel_onhold")  # RS-12 (S-736): mit der Freigabe des Claims
    return zeile["id"]


def kopie_gruende(daten=None):
    """Die Gründe, die das System betreffen (`kopie_architekt` in is_alive.json, ausgeliefert nur `infra`). Ungültige Daten: keine."""
    import is_alive
    daten = daten if daten is not None else is_alive.laden()
    liste = daten.get("kopie_architekt") if isinstance(daten, dict) else None
    return tuple(liste) if isinstance(liste, list) and all(isinstance(c, str) and c.strip() for c in liste) else ()


def grund_code(grund):
    """Der Code am Anfang des Grunds einer Eskalation: alles vor dem ersten Doppelpunkt oder Leerraum („infra: Hindernis HN-1“ ist infra)."""
    text = grund.strip() if isinstance(grund, str) else ""
    teile = text.split(":", 1)[0].split(None, 1)
    return teile[0] if teile else ""


URSACHE_CODE = {"infrastruktur": "infra"}  # Nachbesserung S-460, Befund 2 (A8): die Ursache einer Rückgabe als Code der Liste `kopie_architekt`


def system_code(db, gegenstand, grund, gruende):
    """Nachbesserung S-460, Befund 2 (A8): der Code aus `gruende`, mit dem der Grund einer Eskalation das System betrifft, oder ''. Quelle sind die Daten am
    Gegenstand, nicht der Freitext: ein offenes Hindernis (die belegte infra-Rückgabe, S-467, bucht keine Rückgabe) zählt als `infra`; sonst die jüngste
    Rückgabe mit ihrer Art (`infra`, backlog.EREIGNISSE) oder ihrer Ursache (`infrastruktur` → `infra`). Dazu bleibt der Code am Anfang des Grunds
    (`grund_code`), den nur die Plattform schreibt (k1 (5): „Code infra“). Liest nur.
    Dritte Nachbesserung, Befund 1/2: Die Rückgabe zählt nur, solange sie den laufenden Stand trägt, also die Story noch `zurueck` aus ihr steht. Ist die Story
    seither wieder gezogen (Zugang repariert, ein T-UT zieht neu), ist eine alte infra-Rückgabe nicht mehr der Grund der laufenden Eskalation (Stillstand).
    Vierte Nachbesserung, Befund 1: Die Rückgabe ist an die laufende Eskalation gebunden (`_rueckgabe_ist_grund`): Ihr Grund ist der Stillstand, mit dem
    Is-alive die Story eskaliert (`is_alive_wecken.STEHT_GRUND`), und die Rückgabe lag vor ihrem Beginn. Eine Eskalation aus einem anderen Grund, etwa die
    Grenze der Fortsetzungen (k9), bekommt aus einer Rückgabe keinen Systemcode, auch wenn die Story noch `zurueck` steht."""
    code = grund_code(grund)
    if code and code in gruende:
        return code
    if "infra" in gruende and db.execute("SELECT 1 FROM hindernisse WHERE story = ? AND entsperrt = ''", (gegenstand,)).fetchone():
        return "infra"
    zeile = db.execute("SELECT r.art, r.ursache, r.ts FROM rueckgaben r JOIN eintraege e ON e.id = r.eintrag WHERE r.eintrag = ? AND e.status = 'zurueck' "
                       "ORDER BY r.rowid DESC LIMIT 1", (gegenstand,)).fetchone()
    if zeile is None or not _rueckgabe_ist_grund(db, gegenstand, grund, zeile["ts"]):
        return ""
    for kandidat in (zeile["art"], URSACHE_CODE.get(zeile["ursache"] or "")):
        if kandidat and kandidat in gruende:
            return kandidat
    return ""


def _rueckgabe_ist_grund(db, gegenstand, grund, ts):
    """Vierte Nachbesserung S-460, Befund 1: Ist die jüngste Rückgabe (Zeitpunkt `ts`), aus der die Story `zurueck` steht, der Grund dieser Eskalation? Nur wenn
    der Grund der Stillstand ist, mit dem Is-alive eskaliert (Anfang `is_alive_wecken.STEHT_GRUND`, nur die Plattform schreibt ihn), und, ist am Gegenstand
    eine Eskalation offen, die Rückgabe nicht nach ihrem Beginn liegt (die erste Nachricht der Eskalation, sonst `seit`). Liest nur."""
    import is_alive_wecken
    if not isinstance(grund, str) or not grund.startswith(is_alive_wecken.STEHT_GRUND.format(story=gegenstand)):
        return False
    laufend = offen(db, gegenstand)
    if laufend is None:
        return True
    beginn = db.execute("SELECT MIN(n.erstellt) FROM eskalation_nachrichten z JOIN nachrichten n ON n.id = z.nachricht WHERE z.eskalation = ?",
                        (laufend["id"],)).fetchone()[0] or laufend["seit"]
    return bool(ts) and ts <= beginn


def _kopie_architekt(db, gegenstand, stufe, vorher, grund, empfaenger_agent=""):
    """NZ-11: Erreicht eine Eskalation zum ersten Mal die letzte Stufe und betrifft ihr Grund das System (`system_code`), bekommt der Architekt eine Kopie zur
    Information (`bus.mitteilung`, sofort mit MITWISSEN erledigt, weckt nicht). Er wird dadurch weder Ziel noch Empfänger der Eskalation. Liefert die Kennung oder ''.
    Dritte Nachbesserung, Befund 1 (Nebenpunkt): Letzte Stufe ist wie in `staffel_ende` die, nach der jede folgende entfällt (`_am_ende`), nicht nur die
    letzte Zeile der Daten."""
    try:
        alle, m = stufen(), kern.modell()
        gruende = kopie_gruende()
    except (kern.Verweigert, OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""
    jetzt = {"stufe": stufe, "gegenstand": gegenstand, "empfaenger": empfaenger_agent}
    schon = vorher is not None and vorher["nachricht"] and _am_ende(db, vorher, alle, m)
    if schon or not gruende or not _am_ende(db, jetzt, alle, m):
        return ""
    code = system_code(db, gegenstand, grund, gruende)
    if not code:
        return ""
    import bus
    return bus.mitteilung(db, PLATTFORM, ARCHITEKT, KOPIE_CODE, gegenstand,
                          f"Kopie zur Information (NZ-11): Die Eskalation zu {gegenstand} liegt beim Stab, ihr Grund betrifft das System ({code}). "
                          "Du bist kein Eskalationsziel und musst nichts tun.")


def ueber_staffel(db, gegenstand, m=None):
    """k9-Negativ (A7): Ist der Gegenstand über die Staffel gelaufen? Befunde sind jede Eskalation mit Stufe oder Runde der Staffel (`runde:<ES-n>`) und jede
    Nachricht der Eskalation an T-PO, E-PO oder Stab zum Gegenstand (`nachricht:<N-n>`). Leer heißt nein. Eskalationen an den Gründer über `melden` haben keine
    Runde und zählen nicht. Liest nur."""
    import diagnosepaket
    m = m or kern.modell()
    befunde = [f"runde:{z['id']}" for z in db.execute("SELECT id FROM eskalationen WHERE gegenstand = ? AND (nachricht != '' OR runde > 0) ORDER BY rowid",
                                                      (gegenstand,))]
    an = {kern.STAB_AGENT}
    for rolle in ROLLEN:
        try:
            an.add(empfaenger(db, rolle, gegenstand, m))
        except kern.Verweigert:
            continue
    marken = ", ".join("?" * len(diagnosepaket.ESKALATION))
    befunde += [f"nachricht:{z['id']}" for z in db.execute(f"SELECT id, an FROM nachrichten WHERE vorgang = ? AND code IN ({marken}) ORDER BY rowid",
                                                           (gegenstand, *diagnosepaket.ESKALATION)) if z["an"] in an]
    return befunde
