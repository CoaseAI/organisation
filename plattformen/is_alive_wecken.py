"""S-404 (H-18; Z-38 A-k20): Is-alive, Wecken ohne Mensch. Die Reaktionen auf zwei Zustände aus `is_alive.pruefen`, je Durchgang des Takts:

- wartet: Die Plattform merkt sich, worauf eine Story wartet. Liegt dieser Fakt nicht mehr vor (Außenschritt entschieden, Messlauf beendet, Vorgängerin am
  Ende), weckt sie. Ein Fakt ist, was in `is_alive.json` unter `gruende` mit `fakt` steht. Eine abgelaufene Frist ist kein Fakt.
  RS-17: Läuft die Story nur, weil ein Prüf- oder Messlauf des Takts an ihr lebt (`takt_arbeit` im Befund, kein Lauf des Launchers), bleibt das Gemerkte
  stehen; nach dem Ende des Laufs weckt die Plattform am Fakt wie sonst.
- haengt: Die Plattform beendet die Läufe der Story und startet sie einmal neu, höchstens `neustarts` je Status und Runde.
  S-604 (k9-nurBauend, Nachbesserung): Ein T-UT des Teams, der nicht baut (`vergabe.baut`), bekommt auch den Weckruf zum Neustart nicht.

Der Weckruf hat den Absender `plattform`, kein Mensch und kein Agent stößt ihn an. Startet der Takt an der Story ohnehin einen Lauf, ist das der Weckruf; die
Nachricht dazu ist dann sofort erledigt (`bus.mitteilung`), sonst entstünde ein zweiter Lauf. Startet er keinen, weckt die offene Nachricht den Empfänger über
den Eingang. Hält der Takt die Story zurück (übersprungen, angehalten, Prüflauf der Plattform, Empfänger belegt), bleibt der Weckruf offen bis zu einem
späteren Durchgang.

S-405 (N-4 Teil Is-alive):
- steht: Eine negative Prüfung zählt sofort beim ersten Befund, danach frühestens nach `schwellen.pruefabstand_min`. Bis zur Grenze weckt die Plattform die
  nächste Rolle (nicht doppelt, wenn derselbe Durchgang die Story schon geweckt hat). Mit der Prüfung Nummer `reaktionen.negativ_bis_eskalation` sendet sie
  die Eskalation an Ziel und Code der ersten Zeile von `eskalation`, einmal je Status, Runde und Folge. `laeuft` und Warten auf einen Fakt beginnen die Folge
  neu, ebenso nach geschlossener Eskalation eine neue Bewegung (S-1755, `_neue_folge`); die kurzen Gründe ohne Fakt (Übergabe, Plattformarbeit) und `haengt`
  unterbrechen sie sonst nicht. Eine zurückgehaltene Story wird nicht geweckt, aber eskaliert.
  Angehalten (Notbremse, Kontingent) zählt keine Prüfung. S-599 (D-18): Bei STOP und bei Sperre der Zielmittel (`fristuhr.ruht`) zählt keine Prüfung, und
  der Prüfabstand rechnet ohne die Ruhe; die Folge beginnt dadurch nicht neu.
- Pflicht zum Is-alive-Eintrag: Jede gezählte negative Prüfung schreibt `isalive.eintrag` in die Kette, in derselben Transaktion wie Marke und Nachricht.
  Scheitert der Eintrag, gibt es auch keine Nachricht.
- Nach einem vollständigen Durchgang schreibt die Plattform den Herzschlag, den `is_alive_waechter` von außerhalb des Takts prüft.

Gemerkt wird in `takt_versuche` unter `isalive:` (anzahl und gemeldet 0, sie zählen nirgends als Fall ohne Wirkung).
S-460 (Befund 1, H-45 Teil): Ist an der Story eine Eskalation der Staffel mit der Frist `umsetzung` offen, zählt jede gezählte negative Prüfung gegen diese Frist
(`eskalation.umsetzung_zaehlen`), auch nach der eigenen Eskalation (Eintrag mit Reaktion `gezaehlt`, keine Nachricht). Weiter stuft nur
`eskalation.weiterstufen`; Is-alive bleibt bei eskalation[0].
OPL-202 (k5): Steht eine berichtete Story, weil eine andere den Hauptzweig hält (`hauptzweig_reserviert`, `is_alive.hauptzweig_halter`), nennen Weckruf und
Eskalation den Halter (Story, Runde, Produkt, `bis`) und, wenn er auf einen Menschen wartet, dessen Außenschritte; der Is-alive-Eintrag trägt sie unter
`hauptzweig_reserviert`.
S-1337 (ADR 145): Trägt der Halter (`is_alive._halter_traegt`), wartet die Story auf den Fakt `hauptzweig_reserviert`: keine negative Prüfung, keine
Eskalation, auch nicht gegen die Frist `umsetzung`. Das Obige gilt, wenn der Halter nicht trägt.
Checked by: `reagieren`; tests/test_is_alive_wecken.py, tests/test_is_alive_eskalation.py.
"""
import json
from datetime import timedelta

import bus
import fristuhr
import is_alive
import is_alive_waechter
import kern
import konsequenzautomat
import launcher
import vergabe

MARKE = "isalive:"
WARTEN = MARKE + "warten:"      # zustand: {"grund", "auf"}
NEUSTART = MARKE + "neustart:"  # zustand: {"stand", "anzahl", "offen", "laeufe", "agenten"}
STEHT = MARKE + "steht:"        # zustand: {"stand", "anzahl", "letzte", "eskaliert"}
ABSENDER = "plattform"
CODE = bus.AUFTRAG  # S-419 (R-5): `info.*` weckt nicht, der Weckruf ist ein Auftrag
EINTRAG = "isalive.eintrag"
# Gründe, unter denen die Plattform selbst noch misst oder den Merge-Stopp hält. Ihr `auf` ist eine Liste, die sich beim Warten ändert: Solange einer davon
# vorliegt, auch mit abgelaufener Frist, ist das Warten nicht zu Ende.
MESSGRUENDE = ("etappenlauf_offen", "etappenlauf_rot", "etappenlauf_nacharbeit", "nachmessung")
# Nachbesserung S-460 (vierte Prüfung, Befund 1): Anfang des Grunds, mit dem Is-alive eine stehende Story eskaliert (`_bei_steht`). Nur die Plattform schreibt
# ihn; `eskalation.system_code` erkennt daran, dass der Grund der laufenden Eskalation der Stillstand ist (und nicht etwa die Grenze der Fortsetzungen, k9).
STEHT_GRUND = "Is-alive {story}: Die Story steht"


def _lesen(db, schluessel):
    zeile = db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone()
    return json.loads(zeile["zustand"]) if zeile else None


def _merken(db, schluessel, daten):
    db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 0)",
               (schluessel, json.dumps(daten, ensure_ascii=False, sort_keys=True)))


def _vergessen(db, schluessel):
    db.execute("DELETE FROM takt_versuche WHERE schluessel = ?", (schluessel,))


def _wecken(db, story, ersatz, start, uebersprungen, arbeit, text, anlass, m):
    """Weckt an der Story, wenn das jetzt geht. `ersatz` liefert den Empfänger, falls der Takt keinen Lauf an der Story startet. True: geweckt."""
    kennung = story["id"]
    an_der_story = [a for a in arbeit if a.get("story") == kennung]
    if any(u.get("gegenstand") == kennung for u in uebersprungen) or any(a.get("steht") for a in an_der_story):
        return False
    lauf = next((a for a in start if a.get("story") == kennung and a.get("agent")), None)
    if lauf:
        an, weg = lauf["agent"], "takt"
        nachricht = bus.mitteilung(db, ABSENDER, an, CODE, kennung, text)
    else:
        if an_der_story:  # Arbeit ohne Agenten (Prüflauf, Einarbeiten) oder noch nicht startbar: die Plattform ist selbst dran
            return False
        an, weg = ersatz(), "eingang"
        daten = m["agents"].get(an or "")
        if daten is None or daten.get("status") == "archiviert" or kern.ist_architekt(an) or any(a.get("agent") == an for a in start):
            return False
        nachricht = bus.plattform_senden(db, ABSENDER, an, CODE, kennung, text)
    kern.nachweis("isalive.geweckt", {"story": kennung, "an": an, "anlass": anlass, "weg": weg, "nachricht": nachricht}, akteur="takt", db=db)
    return True


def _nachgelesen(db, story, daten, m, weiter, aufrufe=None):
    """S-1720: das Urteil über die Story aus frisch gelesenen Ständen, unmittelbar bevor die Plattform handelt. `aufrufe` ist der Stand des Durchgangs aus dem
    Detailprotokoll: Ein neuer Lauf zählt schon mit seinem Beginn. Ohne ihn, nur vor dem Beenden eines Laufs, wird auch das Protokoll frisch gelesen."""
    with is_alive.nachlesen():
        return is_alive.pruefen(db, story, m, daten=daten, aufrufe=aufrufe, weiter=weiter)


def _loescht_marken(db, befund, angehalten):
    """S-1720: Löscht ein nach dem gemerkten Stand lebender Lauf gleich eine Marke der Story (`_am_fakt`, `_bei_steht`)? Ist er inzwischen zu Ende, ginge der
    Weckruf am Fakt verloren: Sein Launcher ist oft der Takt selbst und lebt weiter, das Ende zeigt nur die gelöschte `prozess.json`."""
    if not is_alive.gemerkt() or befund["zustand"] not in ("laeuft", "haengt") or not (befund["laeufe"] or befund["klaerung"]):
        return False
    marken = [WARTEN] + ([STEHT] if befund["zustand"] == "laeuft" and not angehalten else [])
    return any(_lesen(db, marke + befund["story"]) is not None for marke in marken)


def _zu_beenden(kennung):
    return [lauf for lauf in is_alive.lebende_laeufe(kennung) if launcher._kind_lebt(lauf) and not kern.ist_architekt(lauf.get("agent") or "")]


def _beenden(db, story, befund, daten, m, weiter=None):
    """haengt: die Läufe der Story beenden, wenn für diesen Status und diese Runde noch ein Neustart frei ist. S-1720: Der einmal gelesene Stand allein
    beendet nichts; vor dem Signal urteilt `_nachgelesen` neu (Lauf zu Ende, PID fremd, neuer Lauf, neue Bewegung: nichts wird beendet)."""
    kennung = story["id"]
    laeufe = _zu_beenden(kennung)
    if not laeufe:
        return None
    stand = f"{story['status']}|{story['runde']}"
    marke = _lesen(db, NEUSTART + kennung)
    anzahl = marke["anzahl"] if marke and marke["stand"] == stand else 0
    hart = bool(anzahl) and bool({lauf["run"] for lauf in laeufe} & set(marke["laeufe"]))
    if not hart and anzahl >= daten["reaktionen"]["neustarts"]:
        return None
    if is_alive.gemerkt():  # S-1720 (k3): Nachlesen
        befund = _nachgelesen(db, story, daten, m, weiter)
        if befund is None or befund["zustand"] != "haengt":
            return None
        with is_alive.nachlesen():
            laeufe = _zu_beenden(kennung)
        if not laeufe:
            return None
    kennungen = sorted(lauf["run"] for lauf in laeufe)
    if anzahl and set(kennungen) & set(marke["laeufe"]):  # schon beendet und noch am Leben: SIGTERM hat nicht gereicht
        for lauf in laeufe:
            if lauf["run"] in marke["laeufe"]:
                launcher._kind_beenden(lauf, hart=True)
        return {"story": kennung, "reaktion": "hart_beendet", "laeufe": kennungen}
    if anzahl >= daten["reaktionen"]["neustarts"]:
        return None
    _merken(db, NEUSTART + kennung, {"stand": stand, "anzahl": anzahl + 1, "offen": True, "laeufe": kennungen,
                                     "agenten": sorted({lauf.get("agent") or "" for lauf in laeufe} - {""})})
    for lauf in laeufe:
        launcher._kind_beenden(lauf)
    kern.nachweis("isalive.beendet", {"story": kennung, "laeufe": kennungen, "letzte_bewegung": befund["letzte_bewegung"]}, akteur="takt", db=db)
    return {"story": kennung, "reaktion": "beendet", "laeufe": kennungen}


def _neu_starten(db, story, start, uebersprungen, arbeit, m):
    """Nach dem Beenden: Sobald kein beendeter Lauf mehr da ist, weckt die Plattform einmal für den Neustart."""
    kennung = story["id"]
    marke = _lesen(db, NEUSTART + kennung)
    # S-1720: Der einmal gelesene Stand reicht: Ein beendeter Lauf kommt nicht zurück, veraltet zögert er den Weckruf nur um einen Durchgang.
    if not marke or not marke["offen"] or set(marke["laeufe"]) & {lauf.get("run") for lauf in is_alive._aktive_laeufe()}:
        return None
    text = (f"Is-alive {kennung}: Der Lauf {', '.join(marke['laeufe'])} hing ohne Bewegung und ohne gültige Begründung. Die Plattform hat ihn beendet "
            "und startet einmal neu.")
    # S-604 (k9-nurBauend, Nachbesserung Befund 2): Ein T-UT des Teams, der nicht baut (mitwirkend oder ungültige Rolle, `vergabe.baut`), bekommt auch über
    # den Neustart keinen Weckruf; der Weg über `_naechster_akteur` prüft das schon.
    agenten = [a for a in marke["agenten"] if not (kern.ist_ut(a, story["team"], m) and not vergabe.baut(a, m))]
    if not _wecken(db, story, lambda: next(iter(agenten), None), start, uebersprungen, arbeit, text, "neustart", m):
        return None
    _merken(db, NEUSTART + kennung, marke | {"offen": False})
    return {"story": kennung, "reaktion": "neu_gestartet", "laeufe": marke["laeufe"]}


def _am_fakt(db, story, befund, daten, naechster, start, uebersprungen, arbeit, m, weiter=None, aufrufe=None):
    """wartet: den Fakt merken, auf den die Story wartet; liegt der gemerkte nicht mehr vor, wecken."""
    kennung = story["id"]
    grund = befund["begruendung"]
    if grund and daten["gruende"][grund["grund"]].get("fakt"):  # sie wartet (noch oder jetzt auf etwas anderes)
        neu = {"grund": grund["grund"], "auf": grund["auf"]}
        if _lesen(db, WARTEN + kennung) != neu:
            _merken(db, WARTEN + kennung, neu)
        return None
    gemerkt = _lesen(db, WARTEN + kennung)
    if gemerkt is None:
        return None
    if befund["zustand"] in ("laeuft", "haengt"):  # Jemand arbeitet schon daran, oder der Neustart ist die Reaktion
        if befund.get("takt_arbeit") and not befund["laeufe"]:
            return None  # RS-17: Nur ein Prüf- oder Messlauf des Takts lebt; das Gemerkte bleibt, geweckt wird am Fakt nach seinem Ende
        _vergessen(db, WARTEN + kennung)
        return None
    kandidaten = is_alive._wartekandidaten(db, story, befund["lebt"], kern.zeit_lesen(befund["letzte_bewegung"]), weiter)
    if any(k[0] == gemerkt["grund"] and k[1] == gemerkt["auf"] or {k[0], gemerkt["grund"]} <= set(MESSGRUENDE)
           or k[0] == gemerkt["grund"] == is_alive.HAUPTZWEIG for k in kandidaten):  # S-1337: Ein neuer Halter ist dasselbe Warten
        return None  # Der Fakt steht noch aus, nur seine Frist ist abgelaufen
    if gemerkt["grund"] == "termin" and db.execute("SELECT 1 FROM termine WHERE id = ? AND status = 'laeuft'", (gemerkt["auf"],)).fetchone():
        return None  # Die Sitzung läuft noch, ihr Ergebnis ist der Fakt
    if is_alive.gemerkt():  # S-1720: Ein seit dem Lesen begonnener Lauf arbeitet schon daran, oder die Story wartet jetzt auf einen anderen Fakt
        befund = _nachgelesen(db, story, daten, m, weiter, aufrufe)
        grund = befund["begruendung"]
        if befund["zustand"] in ("laeuft", "haengt") or (grund and daten["gruende"][grund["grund"]].get("fakt")):
            return _am_fakt(db, story, befund, daten, naechster, start, uebersprungen, arbeit, m, weiter, aufrufe)  # endet oben, vor dem Nachlesen
    erwartet = befund["erwartet"]
    fakt = f"{gemerkt['grund']} {gemerkt['auf']}".strip()
    text = (f"Is-alive {kennung}: Das Warten ist zu Ende ({fakt}). Nächstes Ereignis laut Übergangstabelle: {erwartet['ereignis']} ({erwartet['akteur']}).")
    if not _wecken(db, story, lambda: naechster(db, story, erwartet["akteur"]), start, uebersprungen, arbeit, text, fakt, m):
        return None
    _vergessen(db, WARTEN + kennung)
    return {"story": kennung, "reaktion": "geweckt", "fakt": fakt}


def _klaerung_fuehren(db, story, m):
    """S-1647: merkt, dass an einer gesperrten Story ein Lauf zur Klärung lebt, und beim ersten Durchgang danach sein Ende. Vor `is_alive.pruefen`."""
    schluessel = is_alive.KLAERUNG + story["id"]
    if story["status"] not in ("bereit", "zurueck", "gezogen", "in_arbeit"):
        return
    if konsequenzautomat.sperrlage(db, story) and is_alive.klaerungslaeufe(db, story, m):
        _merken(db, schluessel, {"bis": ""})
    elif (marke := _lesen(db, schluessel)) and not marke["bis"]:
        _merken(db, schluessel, {"bis": kern.jetzt_iso()})


def eskalationsziel(daten, ab=""):
    """Die erste Datenzeile von `eskalation`, mit `ab` (S-1647, gesperrte Story) die erste Zeile mit diesem Ziel; fehlt sie, verweigert sie wie ohne Ziel,
    es gibt keinen Ersatz. Ohne Ziel oder Code verweigert die Plattform, statt eine stehende Story still liegen zu lassen.
    S-460 (NZ-11, Nachbesserung Befund 1): Nennt die Zeile den Architekten (Rolle oder Kennung), verweigert sie `eskalationsziel_architekt` wie
    `eskalation.stufen`, bevor etwas geschrieben ist; die erste Zeile liest Is-alive an `stufen` vorbei."""
    import eskalation  # erst hier: eskalation lädt is_alive beim Aufruf
    zeilen = daten.get("eskalation")
    if ab:
        zeilen = [z for z in zeilen or () if z.get("ziel") == ab]
    if not zeilen or not zeilen[0].get("ziel") or not zeilen[0].get("code"):
        raise kern.Verweigert("eskalationsziel_fehlt")
    ziel = zeilen[0]["ziel"]
    if ziel in eskalation.NIE_ZIEL or kern.ist_architekt(str(ziel)):
        raise kern.Verweigert("eskalationsziel_architekt", stufe=1, ziel=str(ziel))
    return zeilen[0]


def _neue_folge(db, kennung, befund):
    """S-1755 (BF-759): Ist die Eskalation der Story geschlossen und hat sie sich seit der letzten gezählten Prüfung bewegt, beginnt ein neues Warten und mit
    ihm die Folge von vorn. Sonst bliebe es ohne Fakt (Übergabe, Plattformarbeit) nach Ablauf ohne Weckruf und ohne Eskalation."""
    import eskalation  # erst hier: eskalation lädt is_alive beim Aufruf
    marke = _lesen(db, STEHT + kennung)
    if not marke or not marke["eskaliert"] or kern.zeit_lesen(befund["letzte_bewegung"]) <= kern.zeit_lesen(marke["letzte"]):
        return
    if eskalation.offen(db, kennung) is None:  # bei offener Eskalation keine zweite
        _vergessen(db, STEHT + kennung)


def _bei_steht(db, story, befund, daten, naechster, start, uebersprungen, arbeit, schon_geweckt, m, weiter=None, aufrufe=None):
    """steht: die negative Prüfung zählen, die nächste Rolle wecken oder eskalieren, und in jedem Fall den Is-alive-Eintrag schreiben."""
    kennung = story["id"]
    grund = befund["begruendung"]
    if befund["zustand"] == "laeuft" or (grund and daten["gruende"][grund["grund"]].get("fakt")):
        _vergessen(db, STEHT + kennung)
        return None
    if befund["zustand"] in ("wartet", "steht"):  # S-1755: schon beim Beginn des neuen Wartens, damit auch `takt._is_alive_vorbereiten` die Marke so sieht
        _neue_folge(db, kennung, befund)
    if befund["zustand"] != "steht":
        return None
    if fristuhr.ruht(db, kennung):  # S-599 (D-18): STOP oder gesperrte Zielmittel, niemand kann an der Story arbeiten; die Marke bleibt, wie sie ist
        return None
    stand = f"{story['status']}|{story['runde']}"
    marke = _lesen(db, STEHT + kennung)
    if not marke or marke["stand"] != stand:
        marke = {"stand": stand, "anzahl": 0, "letzte": None, "eskaliert": False}
    jetzt = kern.jetzt()
    if marke["letzte"] and jetzt - kern.zeit_lesen(marke["letzte"]) < timedelta(
            minutes=daten["schwellen"]["pruefabstand_min"] + fristuhr.ruhe_min(db, marke["letzte"], jetzt, kennung)):  # S-599: ohne die Ruhe
        return None
    import eskalation  # S-460 (Befund 1): erst hier, eskalation lädt is_alive beim Aufruf
    if marke["eskaliert"] and eskalation.offen(db, kennung) is None:  # ohne offene Eskalation gibt es nichts zu zählen
        return None
    if is_alive.gemerkt():  # S-1720: Ein nach dem Lesen begonnener Lauf zählt, bevor die Prüfung zählt
        befund = _nachgelesen(db, story, daten, m, weiter, aufrufe)
        grund = befund["begruendung"]
        if befund["zustand"] == "laeuft" or (grund and daten["gruende"][grund["grund"]].get("fakt")):
            _vergessen(db, STEHT + kennung)
            return None
        if befund["zustand"] != "steht":
            return None
    if marke["eskaliert"]:
        # S-460, Befund 1: Nach der Eskalation zählt jede weitere negative Prüfung gegen die Frist `umsetzung` der laufenden Runde der Staffel; Is-alive
        # sendet nichts mehr (einmal je Status und Runde, an eskalation[0]). Ohne offene Runde mit dieser Frist bleibt es wie bisher: nichts.
        runde = eskalation.umsetzung_zaehlen(db, kennung, stand)
        if runde is None:
            return None
        anzahl = marke["anzahl"] + 1
        _merken(db, STEHT + kennung, {"stand": stand, "anzahl": anzahl, "letzte": jetzt.isoformat(timespec="seconds"), "eskaliert": True})
        kern.nachweis(EINTRAG, {"story": kennung, "stand": stand, "pruefung": anzahl, "zustand": "steht", "erwartet": befund["erwartet"],
                                "letzte_bewegung": befund["letzte_bewegung"], "reaktion": "gezaehlt", "staffel": runde}, akteur="takt", db=db)
        return None
    runde = eskalation.umsetzung_zaehlen(db, kennung, stand)  # eine Eskalation der Staffel aus einem anderen Grund (S-459: Grenze der Fortsetzungen)
    anzahl = marke["anzahl"] + 1
    erwartet = befund["erwartet"]
    abgelaufen = [f"{a['grund']} {a['auf']}".strip() for a in befund["abgelaufen"]
                  if daten["gruende"][a["grund"]].get("fakt") and a["grund"] != is_alive.HAUPTZWEIG]  # S-1337: den Halter nennt der Satz darunter
    with is_alive.nachlesen():  # S-1720: Ein seit dem Lesen erledigter oder neuer Außenschritt des Halters zählt, wie im Urteil
        halter = is_alive.hauptzweig_halter(db, story, m)  # OPL-202 (k5): wer den Hauptzweig hält, auf den die Story wartet
    lage = (f"Status {story['status']}, Runde {story['runde']}: kein lebender Lauf, keine gültige Begründung, letzte Bewegung {befund['letzte_bewegung']}. "
            f"Nächstes Ereignis laut Übergangstabelle: {erwartet['ereignis']} ({erwartet['akteur']})."
            + (f" Frist abgelaufen beim Warten auf: {', '.join(abgelaufen)}." if abgelaufen else "")
            + (" Hauptzweig reserviert (hauptzweig_reserviert) von: " + "; ".join(
                f"{h['story']} (Runde {h['runde']}, Produkt {h['produkt']}, bis {h['bis']}"
                + (f", wartet auf Menschen: {', '.join(h['aussenschritte'])}" if h.get("aussenschritte") else "") + ")" for h in halter) + "." if halter else ""))
    eintrag = {"story": kennung, "stand": stand, "pruefung": anzahl, "zustand": "steht", "erwartet": erwartet, "letzte_bewegung": befund["letzte_bewegung"]}
    if halter:
        eintrag["hauptzweig_reserviert"] = halter
    if runde is not None:
        eintrag["staffel"] = runde
    ergebnis = None
    sperr = daten["sperre"] if befund["gesperrt"] else {}  # S-1647: an einer gesperrten Story sofort und erst ab E-PO
    eskaliert = anzahl >= (1 if sperr.get("sofort") else daten["reaktionen"]["negativ_bis_eskalation"])
    if eskaliert:
        zeile = eskalationsziel(daten, sperr.get("eskalation_ab", ""))
        nachricht = bus.plattform_senden(db, ABSENDER, zeile["ziel"], zeile["code"], kennung,
                                         f"{STEHT_GRUND.format(story=kennung)}, Eskalation nach {anzahl} negativen Prüfungen. {lage}")
        eintrag |= {"reaktion": "eskaliert", "ziel": zeile["ziel"], "nachricht": nachricht}
        ergebnis = {"story": kennung, "reaktion": "eskaliert", "ziel": zeile["ziel"]}
    elif schon_geweckt:
        eintrag["reaktion"] = "geweckt"
    else:
        text = f"Is-alive {kennung}: Die Story steht. {lage}"
        if _wecken(db, story, lambda: naechster(db, story, erwartet["akteur"]), start, uebersprungen, arbeit, text, "steht", m):
            eintrag["reaktion"] = "geweckt"
            ergebnis = {"story": kennung, "reaktion": "geweckt", "anlass": "steht"}
        else:
            eintrag["reaktion"] = "nicht_geweckt"
    _merken(db, STEHT + kennung, {"stand": stand, "anzahl": anzahl, "letzte": jetzt.isoformat(timespec="seconds"), "eskaliert": eskaliert})
    kern.nachweis(EINTRAG, eintrag, akteur="takt", db=db)
    return ergebnis


def reagieren(m, naechster, start, uebersprungen, arbeit, angehalten=False, daten=None, weiter=None):
    """Ein Durchgang. `start` sind die Läufe, die der Takt jetzt startet, `arbeit` alle fälligen, `uebersprungen` das Zurückgehaltene.
    `naechster(db, story, akteur)` nennt den Agenten zur Rolle aus der Übergangstabelle. `angehalten` (Notbremse, Kontingent): nur merken, nichts beenden und
    niemanden wecken, denn kein Lauf könnte folgen. `weiter`: aus `is_alive.hauptzweig_weiter`, sonst hier gefragt, vor der ersten Transaktion. Liefert die Reaktionen.
    S-1720: Läufe und wartende Menschen werden einmal gelesen (`is_alive.einmal_lesen`)."""
    daten = daten or is_alive.laden()
    with is_alive.einmal_lesen(daten):
        return _durchgang(m, naechster, start, uebersprungen, arbeit, angehalten, daten, weiter)


def _durchgang(m, naechster, start, uebersprungen, arbeit, angehalten, daten, weiter):
    aufrufe = is_alive.werkzeugaufrufe(kern.jetzt())
    weiter = is_alive.hauptzweig_weiter() if weiter is None else weiter
    if angehalten:  # jede Story gilt als zurückgehalten
        with kern.lesen() as db:
            start, uebersprungen = [], [{"gegenstand": z["id"]} for z in db.execute("SELECT id FROM eintraege WHERE ebene = 'story'")]
    reaktionen, offen = [], set()
    geprueft = list(daten["erwartet"])  # nur diese Status prüft Is-alive; abgeschlossene Stories kosten keine Schreibtransaktion
    with kern.lesen() as db:
        stories = db.execute(f"SELECT id FROM eintraege WHERE ebene = 'story' AND status IN ({', '.join('?' * len(geprueft))}) ORDER BY id", geprueft).fetchall()
    for kennung in (z["id"] for z in stories):
        with kern.transaktion() as db:  # je Story eine Transaktion: Marke, Nachricht und Nachweis gelten zusammen
            story = db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone()
            _klaerung_fuehren(db, story, m)
            befund = is_alive.pruefen(db, story, m, daten=daten, aufrufe=aufrufe, weiter=weiter)
            if befund is None:
                continue
            offen.add(kennung)
            if _loescht_marken(db, befund, angehalten):
                befund = _nachgelesen(db, story, daten, m, weiter, aufrufe)
            neustart = None
            if befund["zustand"] == "haengt":
                if not angehalten:
                    reaktionen.append(_beenden(db, story, befund, daten, m, weiter))
            else:
                neustart = _neu_starten(db, story, start, uebersprungen, arbeit, m)
            am_fakt = _am_fakt(db, story, befund, daten, naechster, start, uebersprungen, arbeit, m, weiter, aufrufe)
            reaktionen += [neustart, am_fakt]
            if not angehalten:
                reaktionen.append(_bei_steht(db, story, befund, daten, naechster, start, uebersprungen, arbeit, bool(neustart or am_fakt), m, weiter, aufrufe))
    with kern.transaktion() as db:
        for zeile in db.execute("SELECT schluessel FROM takt_versuche WHERE schluessel LIKE ?", (MARKE + "%",)).fetchall():
            if zeile["schluessel"].rsplit(":", 1)[1] not in offen:
                _vergessen(db, zeile["schluessel"])
    is_alive_waechter.herzschlag_schreiben()  # erst am Ende: Bricht ein Durchgang ab, altert der Herzschlag, und der Wächter meldet
    return [r for r in reaktionen if r]
