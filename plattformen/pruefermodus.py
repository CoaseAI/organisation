"""Prüfermodus der Probefirma: zählt, ohne selbst zu handeln, was ein Durchlauf an Menschen und an Nachrichten ohne Spur enthält.

Zwei Zahlen, beide sollen 0 sein:
- `handlungen_mensch`: gezählt werden Kettenzeilen, nicht Befehle: die, deren Akteur ein Mensch ist (`kern.MENSCHEN`, auch als `mensch:<name>`, oder `art_akteur` mensch) oder der Architekt
  (`unternehmensarchitekt`). Die Plattform, ein Agent und der Stub-Fachreviewer zählen nicht.
- `nachrichten_ohne_spur`: Nachrichten ohne Trace-ID oder ohne Code. Eine Nachricht zählt einmal, auch wenn beides fehlt.

Die Funktionen lesen nur übergebene Zeilen (Kettenzeilen als dict, Nachrichten als dict); sie ändern nichts und brauchen keine Datenbank.
Ein Negativfall mit einer eingebauten Handlung, die eine Kettenzeile schreibt, zählt genau 1. Ein Befehl mit Folgezeilen unter demselben Akteur (etwa an einem
Ziel mit Vorgang) zählt jede davon (OFFEN S-556-1).
Daneben findet `uebergaben_ohne_code` die Übergaben an Subagenten, die der Trace nicht trägt (S-643, T-53); `zaehlen` zählt sie nicht mit.
S-480 (SV-25, k1-Zaehlung): Gezählt wird ab der Planfreigabe (`planfreigabe`, `durchlauf`); der produktive Aufrufer ist `kette.durchlauf` (`./firma kette Z-n`).
S-556 (k1-Beginn): Ein Ziel, das P1 über die Plattform durchläuft, hat davor eine eigene Zählung ab dem Zielvorgang (`p1_zaehlung`). Sie ändert `ok` nicht.
S-481 (k1-Beginn Teil): Der Durchlauf nennt die feste Reihenfolge vor der Planfreigabe samt blinder Prüfung (`beginn_reihenfolge`), auch ohne Zielvorgang. Sie ändert `ok` nicht.
Checked by: tests/test_pruefermodus.py, tests/test_probefirma_durchlauf.py, tests/test_b_k10_p1_teile.py."""
import kern

ARCHITEKT = "unternehmensarchitekt"
_MENSCH_VORSATZ = "mensch:"
SPUR_FELD = "vorgang"  # Spalte der Tabelle `nachrichten` (plattformen/bus.py)


def _name(wert):
    """Akteur ohne Vorsatz `mensch:`, kleingeschrieben und ohne Leerraum; kein Text ergibt ''."""
    text = wert.strip().lower() if isinstance(wert, str) else ""
    return text[len(_MENSCH_VORSATZ):] if text.startswith(_MENSCH_VORSATZ) else text


def akteur_ist_mensch(zeile):
    """Wahr, wenn die Kettenzeile von einem Menschen oder dem Architekten stammt (Felder `agent` und `art_akteur`; `fuer` zählt nicht, es nennt nur, für wen gehandelt wird)."""
    if _name(zeile.get("art_akteur")) == "mensch":
        return True
    name = _name(zeile.get("agent"))
    return name in kern.MENSCHEN or name == ARCHITEKT


def handlungen_mensch(eintraege):
    """Die Kettenzeilen mit Akteur Mensch oder Architekt, in der Reihenfolge der Eingabe."""
    return [zeile for zeile in eintraege if akteur_ist_mensch(zeile)]


def _leer(wert):
    return not (isinstance(wert, str) and wert.strip())


def ohne_spur(nachricht):
    """Wahr, wenn Spur oder Code fehlen oder leer sind. Die Spur einer Nachricht ist in der Tabelle `nachrichten` (bus.py) das Feld `vorgang`. Trägt die Zeile
    auch das Feld `trace_id` (Schritt 008, S-400), muss es ebenfalls gefüllt sein."""
    if "trace_id" in nachricht and _leer(nachricht["trace_id"]):
        return True
    return _leer(nachricht.get(SPUR_FELD)) or _leer(nachricht.get("code"))


def ist_bestand(nachricht, stichtag):
    """Wahr, wenn der Nachricht nur die Trace-ID fehlt und sie vor `stichtag` (Zeit des Schritts 008) entstand: Im Bestand ist die Trace-ID leer, das ist keine
    Lücke. Fehlen Vorgang oder Code, ist sie nie Bestand, ohne Stichtag auch nicht."""
    return bool(stichtag and "trace_id" in nachricht and _leer(nachricht["trace_id"]) and (nachricht.get("erstellt") or stichtag) < stichtag
                and not ohne_spur({k: v for k, v in nachricht.items() if k != "trace_id"}))


def nachrichten_ohne_spur(nachrichten):
    return [nachricht for nachricht in nachrichten if ohne_spur(nachricht)]


# S-643 (T-53, I-16): Die Übergabe an einen Subagenten läuft über das Werkzeug Agent, nicht über den Bus. Gedeckt ist sie nur durch eine Nachricht im
# Vorgang `subagent:<lauf>:<subagent>` mit Trace-ID und Code; sonst ist sie eine Lücke im Trace. Kein Werkzeug schreibt heute eine solche Nachricht.
def vorgang_subagent(lauf, subagent):
    return f"subagent:{lauf}:{subagent}"


def uebergaben_ohne_code(subagenten, nachrichten):
    """Die Übergaben (Zeilen aus `subagent_laeufe`: `lauf`, `subagent`) ohne Nachricht mit Trace-ID und Code, in der Reihenfolge der Eingabe."""
    gedeckt = {n.get(SPUR_FELD) for n in nachrichten if not _leer(n.get("trace_id")) and not _leer(n.get("code"))}
    return [z for z in subagenten if vorgang_subagent(z["lauf"], z["subagent"]) not in gedeckt]


def zaehlen(eintraege, nachrichten):
    """Ergebnis des Prüfermodus: beide Zahlen und `ok` (beide 0)."""
    mensch = len(handlungen_mensch(eintraege))
    spur = len(nachrichten_ohne_spur(nachrichten))
    return {"handlungen_mensch": mensch, "nachrichten_ohne_spur": spur, "ok": mensch == 0 and spur == 0}


# S-480 (SV-25, k1-Zaehlung): der Durchlauf ab der Planfreigabe. Gezählt wird die ganze Kette danach, nicht nur, was sich einem Ziel zuordnen lässt: Die
# Probefirma hat ein einziges Beispielziel, und eine Handlung ohne Bezug soll nicht durchrutschen. Vorgabenkonflikt: Der Trägertext zu k1-Zaehlung nimmt das Go
# eines Außenschritts, den Einwand und den Antrag über D mit Entscheid aus; A-k1 (Z-38) verlangt 0 Handlungen mit Akteur Mensch ohne Ausnahme. Es gilt A-k1.
PLANFREIGABE = "freigabe.erteilen"
GO_VORAB = "planung.go_vorab"
MODELLAUFRUF = "launcher.lauf_angenommen"  # schreibt `launcher.lauf` vor dem Start von claude
MODELLBUCHUNG = "buchung.lauf_buchen"  # Modellprobe und interaktive Sitzung schreiben kein MODELLAUFRUF; ihre Läufe stehen nur in der Buchung
SITZUNG = "launcher.interaktiv"  # Beginn einer interaktiven Sitzung; ohne Statuszeile wird sie nie gebucht


def _daten(zeile):
    daten = zeile.get("daten")
    return daten if isinstance(daten, dict) else {}


def planfreigabe(eintraege, freigabe):
    """Die Kettenzeile der Planfreigabe `freigabe` (FR-n der geltenden Vorlage) oder None. Ohne diese Zeile beginnt keine Zählung."""
    for zeile in eintraege:
        if (zeile.get("art") == PLANFREIGABE and zeile.get("ergebnis") == "DECIDED" and _daten(zeile).get("art") == "planung"
                and freigabe and _daten(zeile).get("id") == freigabe):
            return zeile
    return None


def go_vorab_danach(eintraege, planung):
    """S-481 (k1-Beginn): Die erteilten Go vorab der Planung unter den Kettenzeilen nach der Planfreigabe. Das Go vorab gehört vor die Planfreigabe; danach ist
    jedes ein Fehler der Reihenfolge."""
    return [zeile for zeile in eintraege if zeile.get("art") == GO_VORAB and zeile.get("ergebnis") == "DECIDED" and _daten(zeile).get("planung") == planung]


def modellaufrufe(eintraege, seq):
    """Die Läufe (L-n) unter den Kettenzeilen nach `seq`, je einmal, in der Reihenfolge der Kette: vom Launcher angenommen oder nur gebucht. Die Buchung eines
    Laufs, der schon bis `seq` angenommen war, zählt nicht. Eine Sitzung, die davor begann und danach gebucht wird, zählt (fail-closed): Sie lief danach weiter."""
    vorher, laeufe = set(), {}
    for zeile in eintraege:
        if zeile.get("ergebnis") != "DECIDED" or zeile.get("art") not in (MODELLAUFRUF, MODELLBUCHUNG):
            continue
        run = _daten(zeile).get("run", "")
        if zeile.get("seq", 0) > seq:
            laeufe[run] = None
        elif zeile["art"] == MODELLAUFRUF:
            vorher.add(run)
    return [run for run in laeufe if run not in vorher]


def durchlauf(eintraege, nachrichten, beginn):
    """Ergebnis von `zaehlen` über die Kettenzeilen nach `beginn` (die Planfreigabe selbst zählt nicht), dazu `laeufe` (die Modellaufrufe seither),
    `sitzungen` (seither begonnene interaktive Sitzungen; eine gebuchte steht auch in `laeufe`) und `go_vorab_danach` (S-481). `nachrichten` sind die Nachrichten
    seit der Planfreigabe. `ok` verlangt auch 0 Läufe und 0 Sitzungen (k1-Stubs) und 0 Go vorab nach der Planfreigabe (k1-Beginn)."""
    danach = [zeile for zeile in eintraege if zeile.get("seq", 0) > beginn["seq"]]
    laeufe = modellaufrufe(eintraege, beginn["seq"])
    sitzungen = sum(1 for zeile in danach if zeile.get("art") == SITZUNG and zeile.get("ergebnis") == "DECIDED")
    ergebnis = zaehlen(danach, nachrichten)
    go = len(go_vorab_danach(danach, (_daten(beginn).get("gegenstand") or {}).get("planung")))
    return {**ergebnis, "laeufe": laeufe, "sitzungen": sitzungen, "go_vorab_danach": go, "ok": ergebnis["ok"] and not laeufe and not sitzungen and not go}


# S-556 (k1-Beginn, P1-Teil): der Beginn über die Plattform. Vor der Planfreigabe handeln Menschen zu Recht (P1.7, P1.9, P1.12); ein Soll für diese Zahl ist nicht
# vorgegeben, und ob der Durchlauf P1 mitprüft, ist nicht entschieden. Deshalb wird hier nur gezählt: `ok` und die Zählung ab der Planfreigabe bleiben, wie sie sind.
P1_BEGINN = "zielphase.eroeffnen"
PLANUNGSSTART = "planung.starten"
PLANUNG_NEU = "planung.neu"
IMPULS = "planung.impuls"
ABLEHNEN = "freigabe.ablehnen"
BLINDE_PRUEFUNG = "planung.pruefung"
BESTANDEN = "bestanden"
GO_WIDERRUF = "planung.go_vorab_widerrufen"


def p1_beginn(eintraege, vorgang):
    """Die Kettenzeile, mit der die Plattform den Zielvorgang `vorgang` (ZV-n) eröffnet hat, oder None."""
    return next((z for z in eintraege if z.get("art") == P1_BEGINN and z.get("ergebnis") == "DECIDED" and vorgang and _daten(z).get("id") == vorgang), None)


def reihenfolge(eintraege, ziel, planung, plan_hash=""):
    """[(Name, seq oder None)] der Schritte in der festen Reihenfolge nach `eintraege` (Kettenzeilen nach dem Beginn bis zur Planfreigabe). Es gilt je Schritt nur,
    was am Ende noch steht: Ein Impuls nimmt Planungsstart und blinde Prüfung zurück, mit Art ziele auch die Zielfreigabe; `planung.neu` ist dann der neue Start.
    Eine abgelehnte Zielfreigabe und ein widerrufenes Go vorab gelten nicht. Ein Go vorab übersteht den Impuls wie auf der Plattform und steht danach vor seinen
    Vorgängern, also verletzt. Die blinde Prüfung gilt nur bestanden und, ist `plan_hash` genannt, nur zu ihm (`_geprueft`)."""
    zielfreigabe = start = go = None
    antrag, neu, pruefungen = "", False, []
    for zeile in eintraege:
        if zeile.get("ergebnis") != "DECIDED":
            continue
        art, daten, seq = zeile.get("art"), _daten(zeile), zeile["seq"]
        gegenstand = daten.get("gegenstand") if isinstance(daten.get("gegenstand"), dict) else {}
        betrifft = isinstance(daten.get("ziele"), list) and ziel in daten["ziele"]
        if art == PLANFREIGABE and daten.get("art") == "ziel" and gegenstand.get("eintrag") == ziel:
            zielfreigabe, antrag = seq, daten.get("id") or ""
            start = seq if neu else start  # `planung.neu` entsteht in der Transaktion dieser Freigabe, seine Zeile steht davor
        elif art == ABLEHNEN and antrag and daten.get("id") == antrag:
            zielfreigabe, antrag = None, ""
        elif not planung or daten.get("planung") != planung:
            continue
        elif art == PLANUNGSSTART and betrifft:
            start = seq
        elif art == PLANUNG_NEU:
            start, neu = seq, True
        elif art == IMPULS and not daten.get("nach_start"):
            start, neu, pruefungen = None, False, []
            if daten.get("art") == "ziele" and betrifft:
                zielfreigabe, antrag = None, ""
        elif art == BLINDE_PRUEFUNG:
            pruefungen.append(zeile)
        elif art == GO_VORAB:
            go = seq
        elif art == GO_WIDERRUF:
            go = None
    return [("Zielfreigabe", zielfreigabe), ("Planungsstart", start), ("blinde Prüfung", _geprueft(pruefungen, plan_hash)), ("Go vorab", go)]


def _geprueft(pruefungen, plan_hash):
    """seq der letzten blinden Prüfung zum Plan-Hash, None, wenn eine zum selben Stand (Plan-Hash und Eingabepaket) nicht bestanden ist. Grenze: Ob die Identität
    des Prüfers später widerrufen wurde, steht nicht in der Kette; auch ihr nicht bestandener Bericht zählt hier (fail-closed)."""
    stand = [(_daten(z).get("plan_hash"), _daten(z).get("eingabe_sha256")) for z in pruefungen]
    passend = [z for z, s in zip(pruefungen, stand) if s[0] and (not plan_hash or s[0] == plan_hash)]
    if not passend:
        return None
    letzte = passend[-1]
    gleich = [z for z, s in zip(pruefungen, stand) if s == (_daten(letzte).get("plan_hash"), _daten(letzte).get("eingabe_sha256"))]
    return letzte["seq"] if all(_daten(z).get("ergebnis") == BESTANDEN for z in gleich) else None


def p1_zaehlung(eintraege, vorgang, ziel, planung, freigabe):
    """Die Zählung in P1: ab der Zeile des Zielvorgangs bis zur Planfreigabe `freigabe` (beide zählen nicht mit), ohne geltende Planfreigabe bis zum Ende der
    Kette. None, wenn die Kette den Beginn nicht trägt. `reihenfolge_verletzt` nennt die Schritte, die vor ihrem Vorgänger stehen; ein fehlender Schritt steht
    in `fehlt` und verletzt nichts. Was nach Impuls, Widerruf oder Ablehnung nicht mehr gilt, fehlt (`reihenfolge`). Ein Go vorab nach der Planfreigabe zählt `durchlauf`."""
    beginn = p1_beginn(eintraege, vorgang)
    if beginn is None:
        return None
    ende = planfreigabe(eintraege, freigabe)
    danach = [z for z in eintraege if z.get("seq", 0) > beginn["seq"] and (ende is None or z["seq"] < ende["seq"])]
    gegenstand = _daten(ende).get("gegenstand") if ende is not None else None
    schritte = reihenfolge(danach, ziel, planung, gegenstand.get("plan_hash") if isinstance(gegenstand, dict) else "")
    verletzt, letzter = [], beginn["seq"]
    for name, seq in schritte:
        if seq is not None and seq < letzter:
            verletzt.append(name)
        letzter = max(letzter, seq or 0)
    return {"vorgang": vorgang, "seq": beginn["seq"], "bis": ende["seq"] if ende is not None else None, "handlungen_mensch": len(handlungen_mensch(danach)),
            "fehlt": [name for name, seq in schritte if seq is None] + ["Planfreigabe"] * (ende is None), "reihenfolge_verletzt": verletzt}


def beginn_reihenfolge(eintraege, ziel, beginn):
    """S-481 (k1-Beginn Teil): die feste Reihenfolge vor der Planfreigabe `beginn` (ihre Kettenzeile, `planfreigabe`): Zielfreigabe, Planungsstart, blinde
    Prüfung, Go vorab, dann die Planfreigabe selbst. Gelesen werden nur die Kettenzeilen vor ihr, nach den Regeln von `reihenfolge`: Was Impuls, Ablehnung oder
    Widerruf zurücknehmen, fehlt; die blinde Prüfung (`planung.pruefung`) gilt nur bestanden und zum Plan-Hash der Planfreigabe. Planung und Plan-Hash stehen im
    Gegenstand der Planfreigabe. `schritte` nennt je Schritt [Name, seq oder None], `reihenfolge_verletzt` die Schritte, die vor einem früheren Schritt stehen,
    `fehlt` die, die nicht in der Kette stehen; ein fehlender Schritt verletzt nichts. Nur lesend; `ok` des Durchlaufs ändert sie nicht (wie `p1_zaehlung`)."""
    gegenstand = _daten(beginn).get("gegenstand")
    gegenstand = gegenstand if isinstance(gegenstand, dict) else {}
    davor = [zeile for zeile in eintraege if zeile.get("seq", 0) < beginn["seq"]]
    schritte = reihenfolge(davor, ziel, gegenstand.get("planung"), gegenstand.get("plan_hash") or "")
    verletzt, letzter = [], 0
    for name, seq in schritte:
        if seq is not None and seq < letzter:
            verletzt.append(name)
        letzter = max(letzter, seq or 0)
    return {"schritte": [[name, seq] for name, seq in schritte], "fehlt": [name for name, seq in schritte if seq is None], "reihenfolge_verletzt": verletzt}
