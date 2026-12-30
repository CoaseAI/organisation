"""0.15.0, Baustein d: Tagesblatt an Gruender (Spec D2). `takt.dauer` ruft `pflegen` vor der STOP-Prüfung je Durchgang. Vertrag: nur lesen und die Nachricht
sowie die Datei des Tages schreiben, nie einen Lauf starten, nie eine Weigerung in die Kette je Minute. Fehler hier halten den Takt nicht an.

Regeln (erzwingt `_pflegen`; Checked by: tests/test_tagesblatt.py):
- Je abgeschlossenem UTC-Tag genau ein Blatt: eine Systemnachricht an gruender (Code info.system.notice, Vorgang `tagesblatt:<Tag>`) und die Datei
  `laufzeit/dashboards/tagesblatt-<Tag>.md`. Die Marke `tagesblatt:<Tag>` in `takt_versuche` (Präfix in `takt.BLEIBEN`, gemeldet 0, also ohne Anzeige und
  ohne Einfluss auf die Ampel) steht in derselben Transaktion wie Nachricht und Nachweis. Steht sie schon, geschieht für den Tag nichts mehr.
- Nachholen wie `takt.PROTOKOLL_TAGE`: Fehlt die Marke eines der letzten NACHHOLEN_TAGE Tage (der Takt stand still), kommt das Blatt nach. Ausnahme beim
  ersten Mal (keine Marke `tagesblatt:` im Fenster, also auch nach mehr als NACHHOLEN_TAGE Tagen Stillstand): nur der Vortag, die Tage davor bekommen die
  Marke ohne Blatt (anzahl 0). Sonst kämen beim Update oder nach langem Stillstand sieben Nachrichten auf einmal. Marken vor dem Fenster zählen nicht (sie
  fallen in `_pflegen`). Tage vor dem ersten Eintrag der Nachweiskette bekommen weder Blatt noch Marke.
- Den Stand von jetzt (Ampel, Bei dir, Prozent je Ziel, Tragfähigkeit) trägt nur das jüngste Blatt eines Durchgangs, nachgeholte Blätter nur die Zahlen
  ihres Tags.
- Höchstens ZEILEN_MAX Zeilen mit Inhalt; was darüber hinausgeht, fällt weg und die letzte Zeile verweist auf `./firma lage`.
- Kontext: `dauer` hat keinen Plattformkontext wie `einmal`. Das Blatt schreibt unter `takt` (wie `einmal`, mit eigener Kennung in `herkunft`), in einer
  Kopie des Kontexts, damit der Wechsel nicht in den nächsten Durchgang von `einmal` durchschlägt.
- Akteur: Gruender liest das Blatt. Jede Zeile über einer Schwelle nennt, wer handelt.
Das Tagesprotokoll des Architekten (`takt._aussen_protokoll`) bleibt eine eigene Nachricht (Spec D2).

Dritter Schritt je Durchgang (Spec D6, `architekt_token_melden`): Fehlt die Token-Lieferung des Architekten zwei Tage in Folge, einmal je Lücke eine Nachricht an
den Architekten. Akteur: Architekt.

Zweiter Schritt je Durchgang, weil `takt.dauer` nur diesen Einhängepunkt hat (Spec D5, `wiederholungen_melden`): Dieselbe Kombination (Team, Art, Kriterium)
mindestens `dashboard.WIEDERHOLT_AB`-mal in `dashboard.RUECKGABE_TAGE` Tagen bekommt einmal je Kombination eine Systemnachricht an den T-PO des Teams (Vorgang
`rueckgabe_wiederholt:<Team>:<Art>:<Kriterium>`; die Nachricht selbst ist die Marke, eine zweite gibt es nie). Akteur: der T-PO (Kriterium schärfen oder anders
schneiden). Beide Schritte laufen, auch wenn einer scheitert; der Fehler geht danach an `takt._nebenher`.

S-663 (E7-e1, F-190), letzter Schritt je Durchgang (`gruender_tag_melden`): einmal je Kalendertag in Europe/Berlin ab 06:00 die Tageszusammenfassung
`info.gruender.tag` an den Gründer (Regeln am Abschnitt unten). Sie liefert keine Zusammenfassung für das Protokoll des Takts, wie `tagesprotokoll.pflegen`.
"""
import contextvars
import json
import math
import os
from datetime import timedelta
from zoneinfo import ZoneInfo

import bus
import dashboard
import einspielen
import kern
import tagesprotokoll
import tokenbericht
import vollmacht

MARKE = "tagesblatt:"
NACHHOLEN_TAGE = 7  # wie takt.PROTOKOLL_TAGE; takt importiert dieses Modul, nicht umgekehrt
ZEILEN_MAX = 15
BEI_DIR_IM_BLATT = 3
ZIELE_IM_BLATT = 3


WIEDERHOLT_VORGANG = "rueckgabe_wiederholt:"


def pflegen():
    """Vertrag: Liefert eine Zusammenfassung für das Protokoll des Takts (ohne Pfade) oder None. Jeder Schritt läuft in einer eigenen Kopie des Kontexts."""
    teile, fehler = [], None
    for schritt in (_pflegen, wiederholungen_melden, architekt_token_melden, tagesprotokoll.pflegen,  # S-453: schreibt nur die Datei, ohne Zusammenfassung
                    gruender_tag_melden):  # S-663: schreibt nur die Nachricht, ohne Zusammenfassung
        try:
            ergebnis = contextvars.copy_context().run(schritt)
        except Exception as f:  # bewusst breit: der andere Schritt läuft trotzdem, der erste Fehler geht an `takt._nebenher`
            fehler = fehler or f
            continue
        if ergebnis:
            teile.append(ergebnis)
    if fehler is not None:
        raise fehler
    return "; ".join(teile) or None


ARCHITEKT_VORGANG = "architekt_token_fehlt:"


def architekt_token_melden():
    """Spec D6, Signal: Fehlt die Lieferdatei des Architekten `tokenbericht.FEHLT_TAGE` abgeschlossene Tage in Folge (nicht vor dem Gründungstag), bekommt der
    Architekt einmal je Lücke eine Systemnachricht (Vorgang `architekt_token_fehlt:<erster Tag der Lücke>`). Der Takt weckt den Architekten nie, er liest sie im
    nächsten Lauf oder in der Session. Liefert eine Zusammenfassung oder None."""
    gestern = (kern.jetzt().date() - timedelta(days=1)).isoformat()
    gruendung = _gruendungstag()
    if gruendung is None:
        return None
    luecke = tokenbericht.fehlende_folge(gestern, ab=gruendung)
    if len(luecke) < tokenbericht.FEHLT_TAGE:
        return None
    vorgang = ARCHITEKT_VORGANG + luecke[0]
    with kern.lesen() as db:
        if db.execute("SELECT 1 FROM nachrichten WHERE vorgang = ? AND an = 'unternehmensarchitekt'", (vorgang,)).fetchone():
            return None
    kern.kontext_wechseln(_takt_kontext())
    text = (f"Token-Lieferung des Architekten fehlt seit {luecke[0]} ({len(luecke)} Tage, UTC): Datei laufzeit/eingang/architekt-token/<Tag>.json. "
            "Architekt: Lege sie je Tag mit operator/skills/coase-architect/scripts/token_bericht.py an. Bis dahin zeigt die Firma „nicht geliefert“.")
    with kern.transaktion() as db:
        if db.execute("SELECT 1 FROM nachrichten WHERE vorgang = ? AND an = 'unternehmensarchitekt'", (vorgang,)).fetchone():
            return None
        nachricht = bus.systemnachricht(db, "takt", "unternehmensarchitekt", "info.system.notice", vorgang, text)
        kern.nachweis("takt.architekt_token_fehlt", {"seit": luecke[0], "tage": len(luecke), "an": "unternehmensarchitekt", "nachricht": nachricht},
                      akteur="takt", db=db)
    return f"Token-Lieferung des Architekten fehlt seit {luecke[0]}"


def wiederholungen_melden():
    """Spec D5: je wiederholter Kombination ohne frühere Nachricht eine Systemnachricht an den T-PO des Teams und ein Nachweis `takt.rueckgabe_wiederholt`.
    Ohne Team oder ohne T-PO im Modell: keine Nachricht (es gibt niemanden, der handeln könnte). Liefert eine Zusammenfassung oder None."""
    with kern.lesen() as db:
        wiederholt = dashboard.rueckgaben_lage(db)["wiederholt"]
    if not wiederholt:
        return None
    m = kern.modell()
    gemeldet = []
    kontext = None
    for w in wiederholt:
        po = m["teams"].get(w["team"], {}).get("po_agent") if w["team"] else None
        if not po:
            continue
        vorgang = f"{WIEDERHOLT_VORGANG}{w['team']}:{w['art']}:{w['kriterium']}"
        with kern.lesen() as db:
            if db.execute("SELECT 1 FROM nachrichten WHERE vorgang = ? AND an = ?", (vorgang, po)).fetchone():
                continue
        if kontext is None:
            kontext = _takt_kontext()
            kern.kontext_wechseln(kontext)
        text = (f"Wiederholter Rückgabegrund in Team {w['team']}: {w['anzahl']} Rückgaben der Art {w['art']}"
                + (f" am Kriterium {w['kriterium']}" if w["kriterium"] else " ohne Kriterium") + f" in {dashboard.RUECKGABE_TAGE} Tagen "
                f"(Stories {', '.join(w['stories'])}). T-PO: Prüfe, ob das Kriterium schärfer gefasst werden muss (`kriterium_aendern_beantragen`) oder der Schnitt "
                "anders sein muss; sonst eskaliere mit `escalation.raise`. Die Gründe stehen an den Stories (`lesen`).")
        with kern.transaktion() as db:
            if db.execute("SELECT 1 FROM nachrichten WHERE vorgang = ? AND an = ?", (vorgang, po)).fetchone():
                continue
            nachricht = bus.systemnachricht(db, "takt", po, "info.system.notice", vorgang, text)
            kern.nachweis("takt.rueckgabe_wiederholt", {"team": w["team"], "art": w["art"], "kriterium": w["kriterium"], "anzahl": w["anzahl"], "stories": w["stories"],
                                                         "an": po, "nachricht": nachricht}, akteur="takt", db=db)
        gemeldet.append(f"{w['team']}:{w['art']}:{w['kriterium']}")
    return f"Rückgabegrund wiederholt {', '.join(gemeldet)}" if gemeldet else None


def _takt_kontext():
    """Kontext des Takts wie in `takt.einmal`: `plattform_wechseln("takt")` mit Kennung des Durchgangs in `herkunft`; der Aufrufer (launchd, ohne_terminal)
    hängt daran, wenn die CLI ihn vermerkt hat. Ohne jeden Kontext der Plattformkontext `takt` selbst."""
    davor = kern.kontext_oder_none()
    herkunft = f"takt:{kern.jetzt().strftime('%Y%m%dT%H%M%SZ')}-{os.getpid()}" + (
        f":{davor['herkunft']}" if davor is not None and davor["agent"] == "cli" and davor["herkunft"] != "cli" else "")
    if davor is None:
        return kern.plattform_kontext("takt", herkunft=herkunft)
    with kern.im_kontext(davor):
        kern.plattform_wechseln("takt", herkunft=herkunft)
        return kern.kontext()


def _gruendungstag():
    """Tag des ersten Eintrags der Nachweiskette (nur die erste Zeile wird gelesen), sonst None."""
    pfad = kern.nachweis_pfad()
    try:
        with open(pfad, encoding="utf-8") as datei:
            return str(json.loads(datei.readline()).get("ts", ""))[:10] or None
    except (OSError, ValueError, AttributeError):
        return None


def faellige_tage(db):
    """(Tage mit Blatt, Tage nur mit Marke) nach den Regeln oben. Liest nur."""
    heute = kern.jetzt().date()
    fenster = [(heute - timedelta(days=abstand)).isoformat() for abstand in range(NACHHOLEN_TAGE, 0, -1)]
    # Nur Marken im Fenster: Eine ältere Marke (der Takt stand länger still) machte sonst aus dem ersten Mal sieben Blätter auf einmal (betrieb-ad-5).
    marken = {z["schluessel"][len(MARKE):] for z in db.execute("SELECT schluessel FROM takt_versuche WHERE schluessel LIKE 'tagesblatt:%'")} & set(fenster)
    offen = [tag for tag in fenster if tag not in marken]
    if not offen:
        return [], []
    gruendung = _gruendungstag()
    offen = [tag for tag in offen if gruendung is not None and tag >= gruendung]  # vor der Gründung: kein Blatt und keine Marke
    ohne = []
    if not marken and offen:  # erstes Mal: nur der Vortag
        ohne, offen = offen[:-1], offen[-1:]
    return offen, ohne


def _abnahmen_je_tag(tage):
    """{Tag: abgenommene Stories} aus der Kette (backlog.abnehmen der Ebene story und backlog.buendel_schliessen, DECIDED). Ein schneller Vorfilter je Zeile wie `takt._aussen_protokoll`."""
    zahlen = dict.fromkeys(tage, 0)
    pfad = kern.nachweis_pfad()
    if not pfad.exists():
        return zahlen
    with open(pfad, encoding="utf-8") as datei:
        for zeile in datei:
            if '"backlog.abnehmen"' not in zeile and '"backlog.buendel_schliessen"' not in zeile:
                continue
            try:
                eintrag = json.loads(zeile)
            except ValueError:  # eine kaputte Zeile meldet `./firma pruefen`; das Blatt läuft weiter
                continue
            tag = str(eintrag.get("ts", ""))[:10]
            daten = eintrag.get("daten") if isinstance(eintrag.get("daten"), dict) else {}
            story = eintrag.get("art") == "backlog.buendel_schliessen" or (eintrag.get("art") == "backlog.abnehmen" and daten.get("ebene") == "story")
            if tag in zahlen and story and eintrag.get("ergebnis") == "DECIDED":
                zahlen[tag] += 1
    return zahlen


def _tag_zeilen(db, tag, abgenommen):
    """Zeilen mit den Zahlen genau dieses Tags."""
    verworfen = db.execute("SELECT COUNT(*) FROM verwerfungen WHERE ts LIKE ?", (f"{tag}%",)).fetchone()[0]
    rueck = db.execute("SELECT COUNT(*) AS n, COALESCE(SUM(automatisch), 0) AS auto FROM rueckgaben WHERE ts LIKE ?", (f"{tag}%",)).fetchone()
    token = tokenbericht.je_tag(db, [tag])[tag]
    return [f"- Am {tag}: abgenommen {abgenommen} Stories, verworfen {verworfen}, zurückgegeben {rueck['n']} (davon {rueck['auto']} durch den Takt)",
            f"- Token am {tag}, Firma: {token['laeufe']} Läufe, Input {tokenbericht._zahl(token['input_tokens'])}, Output {tokenbericht._zahl(token['output_tokens'])}, "
            f"Cache lesen {tokenbericht._zahl(token['cache_read'])}, {token['usd']:.2f} USD; Architekt: {tokenbericht.architekt_text(tag)} (`./firma token`)"]


def _stand_zeilen(db, s):
    """Zeilen mit dem Stand von jetzt, nur im jüngsten Blatt."""
    zeilen = [f"- Lage jetzt: {dashboard._ampel(s)}"]
    punkte = dashboard.bei_dir(db)
    zeilen.append(f"- Bei dir: {len(punkte) or 'nichts'}" + (" (Akteur Gruender, die ersten drei):" if punkte else ""))
    zeilen += [f"  - {z}" for z in dashboard.bei_dir_zeilen(punkte, hoechstens=BEI_DIR_IM_BLATT)]
    trag = s["tragfaehigkeit"] if "tragfaehigkeit" in s else dashboard.tragfaehigkeit(db, punkte=punkte)
    ueber = [z for z in trag if z["ueber"]]
    if ueber:  # Spec D2: Tragfähigkeit nur über der Schwelle, je Stelle mit Akteur
        zeilen.append("- Über der Schwelle: " + "; ".join(f"{z['stelle']} ({z['kennzahl']}) → {z['akteur']}" for z in ueber))
    wiederholt = (s["rueckgaben"] if "rueckgaben" in s else dashboard.rueckgaben_lage(db))["wiederholt"]
    if wiederholt:  # Spec D2: nur Wiederholungen, mit Akteur
        zeilen.append(f"- Rückgabegrund wiederholt ({dashboard.WIEDERHOLT_WER}): " + "; ".join(dashboard.wiederholung_text(w) for w in wiederholt))
    ziele = s["fortschritt"] if "fortschritt" in s else dashboard.fortschritt(db)  # zuletzt: Über ZEILEN_MAX fallen Ziele weg, nie die Signale davor
    zeilen += [f"- Ziel {dashboard.fortschritt_zeile(f)}" for f in ziele[:ZIELE_IM_BLATT]]
    if len(ziele) > ZIELE_IM_BLATT:
        zeilen.append(f"- und {len(ziele) - ZIELE_IM_BLATT} weitere Ziele: `./firma status`")
    return zeilen


def blatt(db, tag, abgenommen, s=None, nachgeholt_bis=""):
    """Text des Blatts für `tag`. Mit `s` (Ergebnis von `dashboard.stand`) dazu der Stand von jetzt. Höchstens ZEILEN_MAX Zeilen mit Inhalt."""
    zeilen = [f"# Tagesblatt {tag} (UTC)"]
    zeilen += _tag_zeilen(db, tag, abgenommen)
    zeilen += [f"- {einspielen.notfall_zeile(e)}" for e in einspielen.notfallpatches(tag)]  # S-703: vorn, damit das Kürzen sie nicht trifft
    if s is not None:
        zeilen += _stand_zeilen(db, s)
    else:
        zeilen.append(f"- Nachgeholt. Den Stand von jetzt zeigt das Blatt vom {nachgeholt_bis}.")
    schluss = "- Protokoll des Architekten: eigene Nachricht an Tagen mit Handlungen. Mehr: `./firma status`, `./firma lage`."
    if len(zeilen) + 1 > ZEILEN_MAX:
        zeilen = zeilen[:ZEILEN_MAX - 2] + ["- gekürzt, alles in `./firma lage`"]
    return "\n".join([*zeilen, schluss]) + "\n"


def _pflegen():
    with kern.lesen() as db:
        offen, ohne = faellige_tage(db)
    if not offen and not ohne:
        return None
    kern.kontext_wechseln(_takt_kontext())
    texte = {}
    if offen:
        s = dashboard.stand()  # einmal je Tag: liest die ganze Kette (Ampel)
        abnahmen = _abnahmen_je_tag(offen)
        with kern.lesen() as db:
            for tag in offen:
                texte[tag] = blatt(db, tag, abnahmen[tag], s if tag == offen[-1] else None, nachgeholt_bis=offen[-1])
        ordner = kern.laufzeit() / "dashboards"
        for tag, text in texte.items():  # vor der Transaktion: Die Datei ist ein Abbild, die Marke entscheidet
            kern.text_schreiben(ordner / f"tagesblatt-{tag}.md", text)
    gesendet = []
    with kern.transaktion() as db:
        db.execute("DELETE FROM takt_versuche WHERE schluessel LIKE 'tagesblatt:%' AND schluessel < ?",
                   (MARKE + (kern.jetzt().date() - timedelta(days=NACHHOLEN_TAGE)).isoformat(),))
        for tag in ohne:
            db.execute("INSERT OR IGNORE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, '', 0, 0)", (MARKE + tag,))
        for tag in offen:
            if db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (MARKE + tag,)).fetchone():
                continue  # ein anderer Durchgang war schneller
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, '', 1, 0)", (MARKE + tag,))
            nachricht = bus.systemnachricht(db, "takt", "gruender", "info.system.notice", MARKE + tag, texte[tag])
            lieferung = tokenbericht.architekt_lieferung(tag)  # Spec D6: Tag und sha256 der Lieferdatei, ohne Inhalt
            kern.nachweis("takt.tagesblatt", {"tag": tag, "nachricht": nachricht, "datei": f"laufzeit/dashboards/tagesblatt-{tag}.md",
                                              "zeilen": texte[tag].count("\n"), "nachgeholt": tag != offen[-1], "ohne_blatt": ohne,
                                              "architekt_token": lieferung.get("sha256") or tokenbericht.NICHT_GELIEFERT}, akteur="takt", db=db)
            gesendet.append(tag)
    return f"Tagesblatt {', '.join(gesendet)}" if gesendet else None


# --- S-663 (E7-e1, F-190): Tageszusammenfassung `info.gruender.tag` an den Gründer -------------------------------------------------------------------------
# Regeln (erzwingt `gruender_tag_melden`; Checked by: tests/test_tageszusammenfassung.py):
# - Wann: einmal je Kalendertag in Europe/Berlin (`zoneinfo`), beim ersten Durchgang von `takt.dauer` ab TAG_AB_STUNDE Uhr Ortszeit, wenn es für diesen
#   Kalendertag noch keine Nachricht `info.gruender.tag` gibt (Vorgang TAG_VORGANG + Tag). Die Nachrichten selbst sind der Merker: keine Marke, keine Migration.
#   Lief der Takt um 06:00 nicht, schreibt sie der nächste Durchgang desselben Tages; vergangene Tage bekommen keine eigene, die nächste deckt sie mit ab.
# - Zeitraum: alles nach der letzten `info.gruender.tag` (nach ihrer Zeile), höchstens TAG_FENSTER_TAGE Tage (`vollmacht.entscheidungen`).
# - Quelle: nur die Nachrichten `info.gruender.entscheidung` (S-646) mit den Feldern aus S-665 (`klasse`, `wert_alt`, `wert_neu`, `waehrung`), gelesen im Format von
#   `vollmacht.nachricht_text`. Die Klasse kommt nur aus dem Feld der Nachricht, nie aus einer Liste: Die Story führt keine Liste der weitreichenden
#   Handlungen und liest auch `vollmacht.weitreichend` nicht. Eine Nachricht ohne Feld `klasse` (Altbestand) zählt unter „Ohne Klasse“. Annahme (die Vorgabe
#   kennt nur die zwei Werte): Ein anderer Wert zählt ebenfalls dort, nie als Routine.
# - Inhalt, feste Reihenfolge: (1) je weitreichende Entscheidung eine Zeile, die jüngste zuerst, mit Kennung, Handlung, Gegenstand und Rücknahme;
#   (2) „Routine: n“, danach „Ohne Klasse: n“ nur, wenn n größer 0 ist; (3) „Budgetwirkung: “ mit der Summe aus wert_neu minus wert_alt je Währung, mit Vorzeichen
#   und zwei Nachkommastellen, ohne Budgetwerte „keine“; (4) „Offen beim Gründer: n, beim Architekten: m“ (`dashboard.bei_dir`, `dashboard.beim_architekten`),
#   danach je Liste mit mindestens einem Punkt der älteste mit Kennung und Alter in ganzen Stunden. Ohne Entscheidung im Zeitraum steht statt (1) bis (3)
#   „Keine Entscheidungen“.
# - Wirkung: keine. Code `info.*` (weckt niemanden, `bus.nur_kenntnis`), keine Frist, keine Marke des Takts, keine Frage um Zustimmung; die Einzelnachrichten
#   bleiben, wie sie sind. Kein Recht, kein Verb, kein Schalter. Sendet nur die Plattform (`bus.code_senden` verweigert den Code mit `nur_plattform`).
TAG_AB_STUNDE = 6
TAG_ZEITZONE = "Europe/Berlin"
TAG_FENSTER_TAGE = 7
TAG_VORGANG = "gruender_tag:"
TAG_KEINE = "Keine Entscheidungen"
TAG_TRENNER = " · "


def _titel(feld):
    """Der Titel einer Zeile von `info.gruender.entscheidung`, wie `vollmacht.nachricht_text` ihn schreibt."""
    return vollmacht.TITEL.get(feld, feld.capitalize())


def _felder(zeilen):
    """{Titel: Wert} einer Nachricht `info.gruender.entscheidung`, je Titel der erste Wert. Jede Zeile beginnt mit ihrem Titel (`vollmacht.nachricht_text`)."""
    felder = {}
    for zeile in zeilen:
        titel, trenner, wert = zeile.partition(": ")
        if trenner and titel not in felder:
            felder[titel] = wert.strip()
    return felder


def _zahl(text):
    try:
        wert = float(text)
    except (TypeError, ValueError):
        return None
    return wert if math.isfinite(wert) else None


def _budget(felder):
    """(Währung, wert_neu − wert_alt) oder None, wenn die Nachricht die drei Felder nicht vollständig und lesbar trägt."""
    alt, neu, waehrung = (felder.get(f) for f in vollmacht.BUDGET_FELDER)
    alt, neu = _zahl(alt), _zahl(neu)
    if alt is None or neu is None or not waehrung:
        return None
    return waehrung, neu - alt


def _betrag_text(wert):
    wert = 0.0 if abs(wert) < 0.005 else wert  # nie „-0.00“
    return f"{wert:+.2f}"


def _zeitpunkt(seit, jetzt):
    """Der Zeitpunkt eines Punkts, None ohne lesbaren (wie `dashboard._beim_eintrag`)."""
    try:
        zeit = kern.zeit_lesen(seit)
        _ = jetzt - zeit  # ein Zeitpunkt ohne Zeitzone zählt als unlesbar
        return zeit
    except (kern.Verweigert, ValueError, TypeError):
        return None


def _aeltester_bei_dir(punkte, jetzt):
    """(Kennung, Alter in ganzen Stunden) des ältesten Punkts „Bei dir“ nach seinem Zeitpunkt; gleich alte: der erste der Rangfolge. Hat kein Punkt einen
    lesbaren Zeitpunkt, der erste mit Alter None. None ohne Punkt."""
    datiert = [(zeit, p["kennung"]) for p in punkte if (zeit := _zeitpunkt(p.get("seit"), jetzt)) is not None]
    if datiert:
        zeit, kennung = min(datiert, key=lambda d: d[0])
        return kennung, max(0, int((jetzt - zeit).total_seconds() // 3600))
    return (punkte[0]["kennung"], None) if punkte else None


def _aeltester_text(wer, punkt):
    kennung, alter = punkt
    return f"Ältester Punkt {wer}: {kennung}, " + ("Alter unbekannt" if alter is None else f"{alter} h")


def offen_zeilen(db, jetzt):
    """Teil (4): die Zahl aus „Bei dir“ und „Beim Architekten“ (E7-e2), je mit dem ältesten Punkt. Nutzt nur die Listen des Dashboards. Liest nur."""
    bei_dir, beim = dashboard.bei_dir(db), dashboard.beim_architekten(db, jetzt)
    zeilen = [f"Offen beim Gründer: {len(bei_dir)}, beim Architekten: {len(beim)}"]
    if bei_dir:
        zeilen.append(_aeltester_text("beim Gründer", _aeltester_bei_dir(bei_dir, jetzt)))
    if beim:  # `beim_architekten` ordnet nach Alter, die Älteste zuerst
        zeilen.append(_aeltester_text("beim Architekten", (beim[0]["kennung"], beim[0]["alter_h"])))
    return zeilen


def entscheidungen_seit(db, bis_zeile):
    """Die Nachrichten `info.gruender.entscheidung` des Zeitraums: nach der Zeile `bis_zeile` (rowid der letzten `info.gruender.tag`, 0 ohne) und höchstens
    TAG_FENSTER_TAGE Tage alt, in der Reihenfolge ihrer Entstehung. Liest nur."""
    neuer = {z["id"] for z in db.execute("SELECT id FROM nachrichten WHERE code = ? AND rowid > ?", (bus.ENTSCHEIDUNG, bis_zeile))}
    return [e for e in vollmacht.entscheidungen(db, TAG_FENSTER_TAGE, codes=(bus.ENTSCHEIDUNG,)) if e["id"] in neuer]


def entscheidung_zeilen(liste):
    """Teile (1) bis (3) aus den Nachrichten des Zeitraums, oder „Keine Entscheidungen“. Rechnet nur."""
    if not liste:
        return [TAG_KEINE]
    weit, routine, ohne, budget = [], 0, 0, {}
    for e in liste:
        felder = _felder(e["zeilen"])
        klasse = felder.get(_titel("klasse"))
        if klasse == vollmacht.KLASSE_WEITREICHEND:
            weit.append((e, felder))
        elif klasse == vollmacht.KLASSE_ROUTINE:
            routine += 1
        else:
            ohne += 1
        wirkung = _budget(felder)
        if wirkung is not None:
            budget.setdefault(wirkung[0], []).append(wirkung[1])
    zeilen = [TAG_TRENNER.join([f"Weitreichend: {e['id']}", *(f"{_titel(f)}: {felder.get(_titel(f)) or '-'}" for f in ("handlung", "gegenstand", "ruecknahme"))])
              for e, felder in reversed(weit)]  # die jüngste zuerst
    zeilen.append(f"Routine: {routine}")
    if ohne:
        zeilen.append(f"Ohne Klasse: {ohne}")
    summen = [f"{_betrag_text(math.fsum(werte))} {waehrung}" for waehrung, werte in sorted(budget.items())]
    zeilen.append("Budgetwirkung: " + (", ".join(summen) if summen else "keine"))
    return zeilen


def tag_faellig(jetzt=None):
    """Der Kalendertag in Europe/Berlin (JJJJ-MM-TT), für den jetzt eine Nachricht fällig sein kann, oder None vor TAG_AB_STUNDE Uhr Ortszeit."""
    ort = (jetzt or kern.jetzt()).astimezone(ZoneInfo(TAG_ZEITZONE))
    return ort.date().isoformat() if ort.hour >= TAG_AB_STUNDE else None


# Der Merker: nur die Nachrichten `info.gruender.tag` der Plattform an den Gründer. Merker-Prüfung (`_gibt_es`) und Zeitraumgrenze (`gruender_tag_melden`)
# filtern gleich; eine Zeile mit dem Code aus einem anderen Weg hält die Zusammenfassung des Tages nicht auf (S-663 Nachbesserung, Befund 1).
_MERKER = "code = ? AND von = 'plattform' AND an = 'gruender'"


def _gibt_es(db, vorgang):
    return db.execute(f"SELECT 1 FROM nachrichten WHERE {_MERKER} AND vorgang = ?", (bus.TAGESZUSAMMENFASSUNG, vorgang)).fetchone() is not None


def gruender_tag_melden():
    """S-663: die Tageszusammenfassung nach den Regeln oben. Die offenen Punkte vor der Transaktion (sie lesen auch außerhalb der Datenbank), die
    Entscheidungen in derselben Transaktion wie die Nachricht, damit keine zwischen Zeitraum und Nachricht verloren geht. Liefert immer None."""
    jetzt = kern.jetzt()
    tag = tag_faellig(jetzt)
    if tag is None:
        return None
    vorgang = TAG_VORGANG + tag
    with kern.lesen() as db:
        if _gibt_es(db, vorgang):
            return None
        offen = offen_zeilen(db, jetzt)
    kern.kontext_wechseln(_takt_kontext())
    with kern.transaktion() as db:
        if _gibt_es(db, vorgang):
            return None  # ein anderer Durchgang war schneller
        letzte = db.execute(f"SELECT MAX(rowid) FROM nachrichten WHERE {_MERKER}", (bus.TAGESZUSAMMENFASSUNG,)).fetchone()[0] or 0
        text = "\n".join([*entscheidung_zeilen(entscheidungen_seit(db, letzte)), *offen])
        bus.plattform_senden(db, "plattform", "gruender", bus.TAGESZUSAMMENFASSUNG, vorgang, text)
    return None
