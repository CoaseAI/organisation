"""Ausführbarkeit einer Story vor `team_fertig`, Planantrag und Planfreigabe (S-464; Z-38 A-k10, G-25, G-26, R-1). Nur lesend.

Die Plattform gleicht jede Story gegen Profil, Guard, Sperren (nur Mensch im eigenen Terminal), Fachreview-Regel und Infrastruktur ab. `faehigkeiten` nimmt
nur Werte aus `model/k10-faehigkeiten.yaml` an oder allein „keine“. Erkannt wird über argv der Prüfbefehle und die Pfade der Story, nie über Prosa. Vor
`team_fertig` und dem Planantrag braucht jede Lücke einen angelegten Ausweg, vor der Planfreigabe ist sie erst gelöst, wenn der erneute Abgleich sie nicht
mehr findet (G-25); sonst `voraussetzung_offen`. Für den Bestand gilt die Regel nicht (`planungen.ausfuehrbarkeit` alt).
Ausgeschaltet, bis der Gründer es setzt: die Schwelle B (`schwelle_b`) und welche Freigabe-Art ein Rechte-Antrag ist (`RECHTE_ANTRAG_ARTEN`, bleibt leer).
RS-24 (Architekt 09.12., F7-Startwert): Die Schwelle B gilt nur mit dem Schalter `vorbereitung_schwelle_b` aus plattformschalter.json (nur genau
`{"ein": true}`, ausgeliefert fehlt er, also aus; einschalten darf nur Gruender). Der Wert steht als Kennzahl in plattformen/schwelle_b.json (`eur`, Startwert
"0": nur Vorbereitungsschritte ohne Kosten). Schalter aus, Datei fehlt oder Wert ungültig: None, wie bisher `schwelle_b_fehlt`. Am selben Schalter hängt
`zuruecksetzen_pruefen`: Wer an einer Story mit bestehendem AS-Bezug voraussetzungen oder faehigkeiten auf „keine“ setzt, wird verweigert
(`voraussetzung_zurueckgesetzt`). `OHNE_AUSWEG` bleibt: `terminal_mensch` hat keinen Ausweg. Abgeglichen wird
gegen den eingetragenen `bauend`, ohne Eintrag gegen alle T-UT (`storyfelder.bauende`). Der Ausweg „andere Rolle“ zählt, wenn ein anderer T-UT des Teams die
Lücke deckt; gelöst ist sie erst nach der Umbesetzung und dem neuen Abgleich. Das Besetzen selbst baut S-459.
Checked by: tests/test_ausfuehrbarkeit.py.
"""
import decimal
import fnmatch
import json
import os
import re
import shlex
from pathlib import Path

import handlung_weg
import kern
import profile
import storyfelder

# YAML, geschrieben als JSON (eine Teilmenge): Die Plattform hat zur Laufzeit kein PyYAML.
DATEI = Path(__file__).resolve().parents[1] / "model" / "k10-faehigkeiten.yaml"
SPALTEN = ("faehigkeit", "erkennung", "zuordnung", "ersatzweg")
ABSCHNITTE = {"begriffe", "zeilen"}
OHNE_ERSATZWEG = "–"
EINFACH = {"cp": "datei_kopieren", "shasum": "pruefsumme", "sha256sum": "pruefsumme", "rm": "datei_loeschen",
           **{n: "netz" for n in ("curl", "wget", "nc", "ssh", "scp", "sftp", "rsync")}}
BEFEHL_FAEHIGKEITEN = {"datei_kopieren": "cp a b", "pruefsumme": "shasum -a 256 a","datei_loeschen": "rm a", "skript_ausfuehren": "python3 a.py", "netz": "curl a"}
KETTE = re.compile(r"&&|\|\||;|\|")
UNKLAR = "&()`"  # Hintergrund, Unterschale, Ersetzung: Was dort läuft, steht nicht in argv[0]
SCHLUESSELORT = ".coase-arbeitsplatz"  # wie guard.GEHEIM
VORAUSSETZUNG = re.compile(r"AS-[1-9][0-9]*|A-[1-9][0-9]*|(?:ablage_go|identitaet|schluessel|konfiguration):[A-Za-z0-9_.-]+")
SCHRITT_ARTEN = ("werkzeug", "probe")
RECHTE_ANTRAG_ARTEN = ()  # Gründer setzt: Die Art bestimmt, wer ein Recht erteilt. Leer heißt: Kein Antrag zählt als Ausweg.
LUECKEN_NAMEN = ("pfad:", "pruefung:", "probe:")  # probe: die Lücken der Plattformprobe (S-577)
AUSWEG_SCHRITT = "Vorbereitungsschritt zur Planung, werkzeug durch den Architekten"
AUSWEG_ROLLE = "andere Rolle"
AUSWEG_RECHT = "Rechte-Antrag an die Organisation"
AUSWEG_IDENTITAET = "Identität durch den Gründer im Terminal"
AUSWEG_KEINER = "keiner: Die Story ohne diese Fähigkeit schneiden (Prüfbefehl, aendert oder Kriterium ändern)"
OHNE_AUSWEG = ("terminal_mensch", "fachreview_go")  # kein Schritt ändert eine Sperre oder die Fachreview-Regel; der erneute Abgleich fände die Lücke immer
LESEND = {"freigabe": "liste", "architekt": "lage"}  # die Aktionen, mit denen der Befehl kein Dialog am Terminal ist (dauerauftrag.NUR_TERMINAL)
ZEITPUNKTE = ("team_fertig", "planantrag", "planfreigabe")
SCHWELLE_B_SCHALTER = "vorbereitung_schwelle_b"  # RS-24; wie `plattformschalter.SCHWELLE_B`
SCHWELLE_B_DATEI = Path(__file__).resolve().parent / "schwelle_b.json"  # RS-24: {"hinweis", "eur"}; kein Code schreibt sie
ZURUECKSETZBAR = ("voraussetzungen", "faehigkeiten")  # RS-24 (k3): die Felder, deren Zurücksetzen auf „keine“ einen AS-Bezug verlöre


def schwelle_b_ein(m):
    """RS-24: Ist der Schalter `vorbereitung_schwelle_b` in `platforms` genau {"ein": true}? Alles andere ist aus."""
    platforms = m.get("platforms") if isinstance(m, dict) else None
    wert = platforms.get(SCHWELLE_B_SCHALTER) if isinstance(platforms, dict) else None
    return isinstance(wert, dict) and set(wert) == {"ein"} and wert["ein"] is True


def schwelle_b(m=None):
    """Die Schwelle B in EUR (Decimal) oder None. RS-24: nur mit dem Schalter `vorbereitung_schwelle_b` (ohne `m` aus `kern.modell()`), der Wert aus
    `SCHWELLE_B_DATEI` (plattformen/schwelle_b.json, `eur` als Text einer Zahl, endlich, ab 0; Startwert "0" durch den Architekten 09.12., ändern kann
    ihn Gruender im Werte-Termin F7). Schalter aus, Datei fehlt oder unlesbar, `eur` fehlt, ist kein Text, keine Zahl, negativ oder nicht endlich, oder jeder andere
    Fehler beim Laden: None, und jeder Vorbereitungsschritt wird mit `schwelle_b_fehlt` verweigert (fail closed)."""
    try:
        if not schwelle_b_ein(kern.modell() if m is None else m):
            return None
        roh = json.loads(SCHWELLE_B_DATEI.read_text(encoding="utf-8"))["eur"]
        if not isinstance(roh, str):
            return None
        wert = decimal.Decimal(roh)
        return wert if wert.is_finite() and wert >= 0 else None
    except Exception:
        return None


# --- Tabelle -----------------------------------------------------------------

def tabelle():
    """Die Zeilen der Fähigkeiten-Tabelle. Fehlt die Datei, ist sie unlesbar oder anders geformt: `k10_tabelle_ungueltig`."""
    try:
        daten = json.loads(DATEI.read_text(encoding="utf-8"))
        zeilen = daten["zeilen"]
        gueltig = set(daten) == ABSCHNITTE and isinstance(zeilen, list) and all(
            isinstance(z, dict) and set(z) == set(SPALTEN) and all(isinstance(w, str) and w for w in z.values()) for z in zeilen)
        gueltig = gueltig and bool(zeilen) and len({z["faehigkeit"] for z in zeilen}) == len(zeilen)
    except (OSError, ValueError, KeyError, TypeError):
        gueltig = False
    if not gueltig:
        raise kern.Verweigert("k10_tabelle_ungueltig")
    return zeilen


def faehigkeiten():
    """{Fähigkeit: hat sie einen Ersatzweg}"""
    return {z["faehigkeit"].strip("`"): z["ersatzweg"] != OHNE_ERSATZWEG for z in tabelle()}


# --- Erkennung ---------------------------------------------------------------

def _ketten_texte(text):
    """Die Teile eines Befehlstexts zwischen &&, ||, ;, | und Zeilenumbruch, nur außerhalb von Anführungszeichen. None, wenn sich die Kette nicht sicher
    trennen lässt: ein anderer Trenner, ein Teil ohne Befehl, eine Ersetzung oder Unterschale."""
    teile, trenner, anfang, zitat, i = [], [], 0, "", 0
    while i < len(text):
        zeichen = text[i]
        if zeichen == "\\" and zitat != "'":
            i += 2
            continue
        if zitat != "'" and (zeichen == "`" or text.startswith("$(", i)):
            return None
        if zitat:
            zitat = "" if zeichen == zitat else zitat
        elif zeichen in "'\"":
            zitat = zeichen
        elif (treffer := KETTE.match(text, i)) or zeichen == "\n":
            zeichenfolge = treffer.group() if treffer else "\n"
            teile.append(text[anfang:i])
            trenner.append(zeichenfolge)
            i += len(zeichenfolge)
            anfang = i
            continue
        elif zeichen in UNKLAR:
            return None
        i += 1
    teile.append(text[anfang:])
    for nr, teil in enumerate(teile):  # leer darf nur sein, was an einem Zeilenumbruch oder am Ende nach `;` steht
        davor, danach = trenner[nr - 1] if nr else "\n", trenner[nr] if nr < len(trenner) else "\n"
        if not teil.strip() and not (danach == "\n" and davor in ("\n", ";")):
            return None
    return [t for t in teile if t.strip()] or None


def argv_teile(befehl):
    """Die einfachen Befehle eines Prüfbefehls. Eine Liste ist schon argv; ein Text wird an &&, ||, ;, | und Zeilenumbruch getrennt und mit shlex zerlegt.
    Nicht zerlegbar: None."""
    if isinstance(befehl, list):
        return [befehl] if befehl and all(isinstance(w, str) for w in befehl) else None
    if not isinstance(befehl, str):
        return None
    texte = _ketten_texte(befehl)
    try:
        teile = [shlex.split(t) for t in texte or []]
    except ValueError:
        return None
    return teile if teile and all(teile) else None


def _firma_verb(argv):
    """(Verb, mögliche Aktionen, sichere Aktion) eines Aufrufs der Firma, sonst ("", [], ""). Ein Wort direkt nach einer Option kann ihr Wert oder die Aktion sein:
    Es ist möglich, aber nie sicher. Das erste Wort danach ohne Option davor schließt die Suche ab und ist sicher nicht bloß ein Wert."""
    for i, wort in enumerate(argv[:3]):
        if os.path.basename(wort) in ("firma", "firma.cmd", "cli.py"):
            break
    else:
        return "", [], ""
    rest = argv[i + 1:]
    while rest and rest[0].startswith("-"):
        rest = rest[1:]
    moeglich = []
    for davor, wort in zip(rest, rest[1:]):
        if wort.startswith("-"):
            continue
        moeglich.append(wort)
        if not davor.startswith("-") or "=" in davor:
            return rest[0], moeglich, wort
    return (rest[0] if rest else ""), moeglich, ""


def _ablage_pfad():
    wert = kern.konfiguration().get("ablage_go")
    return os.path.realpath(os.path.expanduser(wert.strip())) if isinstance(wert, str) and wert.strip() else ""


def startet_skript(argumente):
    """Ob python3 mit diesen Argumenten eine .py-Datei als Skript startet: das erste Argument ohne Option davor, das auf .py endet.
    -m und -c starten kein Skript; hinter -W und -X steht ein Optionswert. Ein späteres Argument (etwa ein Suchmuster) zählt nicht."""
    nr = 0
    while nr < len(argumente):
        wort = argumente[nr]
        if wort in ("-m", "-c") or (wort.startswith("-m") or wort.startswith("-c")) and not wort.startswith("--"):
            return False
        if wort in ("-W", "-X"):
            nr += 2
            continue
        if wort.startswith("-") and wort != "-":
            nr += 1
            continue
        return wort.endswith(".py")
    return False


def erkennen(argv, konfiguration=(), ablage=""):
    """Die Fähigkeiten eines einfachen Befehls nach der Spalte „Erkennung“."""
    kopf, argumente = os.path.basename(argv[0]), argv[1:]
    gefunden = {EINFACH[kopf]} if kopf in EINFACH else set()
    if kopf == "python3" and startet_skript(argumente):
        gefunden.add("skript_ausfuehren")
    verb, moeglich, aktion = _firma_verb(argv)
    if verb:
        handlungen = {verb, *(f"{verb}.{w}" for w in moeglich)}  # `plan` und `einspielen` stehen ohne Aktion in der Tabelle
        dialog = verb in ("freigabe", "stab", "architekt") and aktion != LESEND.get(verb)
        if dialog or handlungen & {*handlung_weg.CLI_NUR_TERMINAL, *handlung_weg.CLI_NUR_GRUENDER, *handlung_weg.FREIGABE_HANDLUNGEN}:
            gefunden.add("terminal_mensch")
        if "ablegen" in (verb, *moeglich):
            gefunden.add("ablage_go")
        if {"arbeitsplatz", "planpruefer"} & {verb, *moeglich}:
            gefunden.add("identitaet")
    for wort in argv:
        if ablage and os.path.isabs(os.path.expanduser(wort)) and Path(os.path.realpath(os.path.expanduser(wort))).is_relative_to(ablage):
            gefunden.add("ablage_go")
        if SCHLUESSELORT in wort.casefold().split("/"):
            gefunden.add("schluessel")
    if set(argumente) & set(konfiguration):
        gefunden.add("konfiguration")
    return gefunden


def erkennen_text(befehl):
    """Fähigkeiten eines ganzen Prüfbefehls, None wenn er nicht zerlegbar ist."""
    teile = argv_teile(befehl)
    return None if teile is None else set().union(*(erkennen(t) for t in teile))


def pruefbefehle(db, story, m):
    """Die Prüfbefehle der Story-Kriterien: [(Prüfung, befehl)], befehl None, wenn das Modell die Prüfung nicht genau einmal kennt."""
    import backlog
    import planung
    roh = [e for e in (m.get("platforms") or {}).get("pruefungen") or [] if isinstance(e, dict)]
    namen = {planung._pruefung_des_kriteriums(k) for k in backlog._kriterien_aktuell(db, story["id"])} - {""}
    ergebnis = []
    for name in sorted(namen):
        grund = name.partition("@")[0].strip()
        passend = [e for e in roh if e.get("id") == grund]
        ergebnis.append((name, passend[0].get("befehl") if len(passend) == 1 else None))
    return ergebnis


def _go_pfad(pfad):
    return "/go/" in f"/{storyfelder.normal(pfad)}/"


def _fachreview_go(db, story, m):
    """Pfad der Story unter `go/` und ein Pflicht-Fachreview: eine Pfadregel eines Produkts des Teams trifft ihn, oder ein Kriterium verlangt ein Review."""
    import fachreview
    pfade = [p for p in storyfelder.pfade(story) if _go_pfad(p)]
    return bool(pfade) and (bool(fachreview.angefordert(db, story["id"]))
                            or any(storyfelder.regel_trifft(p, r) for p in pfade for r in storyfelder.produktregeln(story, m)))


def erkannt(db, story, m):
    """({Fähigkeit: [argv, …]}, [nicht zerlegbare Prüfungen])"""
    konfiguration, ablage = kern.konfiguration(), _ablage_pfad()
    gefunden, unklar = {}, []
    for name, befehl in pruefbefehle(db, story, m):
        teile = argv_teile(befehl)
        if teile is None:
            unklar.append(name)
        for argv in teile or []:
            for faehigkeit in erkennen(argv, konfiguration, ablage):
                gefunden.setdefault(faehigkeit, []).append(argv)
    if ablage and any(os.path.isabs(p) and Path(os.path.realpath(p)).is_relative_to(ablage) for p in storyfelder.pfade(story)):
        gefunden.setdefault("ablage_go", [])
    if _fachreview_go(db, story, m):
        gefunden.setdefault("fachreview_go", [])
    return gefunden, unklar


# --- Pflichtfelder -------------------------------------------------------------

def _werte(text):
    return [a["wert"] for a in storyfelder.zerlegen(text)]


def felder_fehler(db, story, m):
    """[(code, daten)] der Pflichtfelder: `faehigkeit_unbekannt` (leer, unbekannt, „keine“ neben anderem oder trotz Treffer, eine erkannte Fähigkeit nicht
    genannt, oder `voraussetzungen` ohne Kennung trotz Treffer; „keine“ ist dort keine Kennung) und `voraussetzung_ungueltig` (keine Kennung)."""
    genannt, bekannt = _werte(story["faehigkeiten"]), faehigkeiten()
    gefunden, leer = erkannt(db, story, m)[0], storyfelder.leer(story["faehigkeiten"])
    fehlt = sorted(set(gefunden) - set(genannt))
    unbekannt = [w for w in genannt if w not in bekannt]
    ohne = bool(gefunden) and not _werte(story["voraussetzungen"])
    fehler = []
    if leer or unbekannt or fehlt or ohne:
        fehler.append(("faehigkeit_unbekannt", {"story": story["id"], "leer": leer, "unbekannt": unbekannt, "nicht_genannt": fehlt,
                                                "voraussetzungen_leer": ohne}))
    ungueltig = [w for w in _werte(story["voraussetzungen"]) if not VORAUSSETZUNG.fullmatch(w)]
    if ungueltig:
        fehler.append(("voraussetzung_ungueltig", {"story": story["id"], "ungueltig": ungueltig}))
    return fehler


# --- Abgleich ------------------------------------------------------------------

def _muster_trifft(muster, text):
    inhalt = muster.removeprefix("Bash(").removesuffix(")")
    if inhalt.endswith(":*"):
        return text == inhalt[:-2] or text.startswith(inhalt[:-2] + " ")
    return fnmatch.fnmatchcase(text, inhalt)


def darf_ausfuehren(agent, text, m):
    """Lassen Profil und Guard dieser Rolle den Befehl zu? Alles Unerwartete heißt nein; es wird nichts ausgeführt."""
    import guard
    name = kern.profil_von(m["agents"][agent], m)
    if name not in profile.PROFILE or not any(_muster_trifft(b, text) for b in profile.bash_muster(name)):
        return False
    if any(b.startswith("Bash(") and _muster_trifft(b, text) for b in profile.VERBOTEN):
        return False
    try:
        pruefung = guard.Pruefung({**m["agents"][agent], "id": agent}, m, str(kern.home()))
        pruefung.faehigkeit_probe = True  # S-1060: Frage nach der Rolle, nicht nach der Story des fragenden Laufs
        pruefung.werkzeug("Bash", {"command": text})
        return not pruefung.rueckfrage
    except Exception:
        return False


def _arbeitsplatz():
    import aussen
    return aussen.arbeitsplatz_nennen()["gueltig"]


def _konfiguriert(schluessel):
    wert = kern.konfiguration().get(schluessel)
    return wert not in (None, "", [], {})


def _infra_offen(art, name="", story=""):
    """Fehlt diese Infrastruktur? Emuliert: Es liest nur den Stand. Was sich nicht bestimmen lässt, fehlt. `story`: Kennung, für deren Planung der Planprüfer unabhängig sein muss."""
    import aussen
    if art == "ablage_go":
        return not aussen.ablage_nennen()["gueltig"]
    if art == "konfiguration":
        return not _konfiguriert(name)
    if art == "identitaet" and name != "arbeitsplatz":  # S-485: Die Identität des Planprüfers erteilt nur der Gründer
        import planpruefung
        return name != "planpruefer" or not planpruefung.identitaet_da(story)
    return not _arbeitsplatz()


def _luecke(story, faehigkeit, art, ausweg, bezug=""):
    return {"story": story["id"], "faehigkeit": faehigkeit, "art": art, "ausweg": ausweg, "bezug": bezug}


def _recht_luecke(story, faehigkeit, m, darf):
    """Die Lücke eines fehlenden Rechts. Deckt ein T-UT des Teams sie (`darf`), ist die andere Rolle der Ausweg, sonst der Rechte-Antrag."""
    andere = [a for a in storyfelder.umsetzer(story, m) if darf(a)]
    if andere:
        return _luecke(story, faehigkeit, "recht", AUSWEG_ROLLE, f"rolle:{andere[0]}")
    return _luecke(story, faehigkeit, "recht", AUSWEG_RECHT)


def _faehigkeit_luecken(story, faehigkeit, befehle, m):
    """Die Lücke zu einer genannten oder erkannten Fähigkeit, [] wenn sie gedeckt ist."""
    if faehigkeit in BEFEHL_FAEHIGKEITEN:
        texte = [shlex.join(argv) for argv in befehle] or [BEFEHL_FAEHIGKEITEN[faehigkeit]]
        agenten = storyfelder.bauende(story, m)

        def darf(agent):
            return all(darf_ausfuehren(agent, t, m) for t in texte)

        return [] if agenten and all(map(darf, agenten)) else [_recht_luecke(story, faehigkeit, m, darf)]
    if faehigkeit == "terminal_mensch":
        return [_luecke(story, faehigkeit, "sperre", AUSWEG_KEINER)]
    if faehigkeit == "fachreview_go":
        return [_luecke(story, faehigkeit, "fachreview", AUSWEG_KEINER)]
    if faehigkeit == "konfiguration":
        offen = [w for argv in befehle for w in argv[1:] if w in kern.konfiguration() and not _konfiguriert(w)]
        return [_luecke(story, faehigkeit, "konfiguration", AUSWEG_SCHRITT)] if offen else []
    planpruefer = any("planpruefer" in (verb, *moeglich) for verb, moeglich, _ in map(_firma_verb, befehle))
    if _infra_offen(faehigkeit, "planpruefer" if planpruefer else "arbeitsplatz", story["id"]):
        return [_luecke(story, faehigkeit, faehigkeit, AUSWEG_SCHRITT if faehigkeit == "ablage_go" else AUSWEG_IDENTITAET)]
    return []


def _schritt_geloest(zeile, story, gefunden, m, offen):
    """Abgeschlossen mit Ergebnis (Datei oder Notiz), und der erneute Abgleich findet den in `erwartet` genannten Zustand nicht mehr als Lücke (G-25); `offen`
    sind die Namen der übrigen Lücken der Story. Ein Ziel ohne prüfbaren Zustand löst nichts."""
    if zeile["status"] != "abgeschlossen" or not (zeile["notiz"].strip() or zeile["ergebnis"] not in ("", "[]")):
        return False
    ziel = zeile["erwartet"].split()[0].partition(":")[2]
    if VORAUSSETZUNG.fullmatch(ziel) and ":" in ziel:
        art, _, name = ziel.partition(":")
        return not _infra_offen(art, name, story["id"])
    ersatzweg = faehigkeiten()
    if ziel in ersatzweg:
        return ersatzweg[ziel] or not _faehigkeit_luecken(story, ziel, gefunden.get(ziel, []), m)
    return ziel.startswith(LUECKEN_NAMEN) and ziel not in offen


def vorbereitung_planung(db, kennung):
    """Die Planung, zu der der Außenschritt ein Vorbereitungsschritt ist, sonst ''."""
    zeile = db.execute("SELECT planung FROM aussenschritt_vorbereitung WHERE aussenschritt = ?", (kennung,)).fetchone()
    return zeile["planung"] if zeile else ""


def _voraussetzung_luecke(db, planung_id, story, kennung, gefunden, m, offen):
    """Die Lücke zu einer Voraussetzungs-Kennung oder None."""
    if kennung.startswith("AS-"):
        zeile = db.execute("SELECT * FROM aussenschritte WHERE id = ?", (kennung,)).fetchone()
        luecke = _luecke(story, kennung, "werkzeug", AUSWEG_SCHRITT)
        if (zeile is None or zeile["art"] not in SCHRITT_ARTEN or vorbereitung_planung(db, kennung) != planung_id or zeile["status"] == "abgelehnt"
                or zeile["bezug"] != story["id"] or not zeile["erwartet"].startswith(f"{story['id']}:")):
            return luecke
        return None if _schritt_geloest(zeile, story, gefunden, m, offen) else {**luecke, "bezug": kennung}
    if kennung.startswith("A-"):
        zeile = db.execute("SELECT art, status FROM freigaben WHERE id = ?", (kennung,)).fetchone()
        gilt = zeile is not None and zeile["art"] in RECHTE_ANTRAG_ARTEN
        if gilt and zeile["status"] == "erteilt":
            return None
        return {**_luecke(story, kennung, "recht", AUSWEG_RECHT), "bezug": kennung if gilt and zeile["status"] == "offen" else ""}
    art, _, name = kennung.partition(":")
    if not _infra_offen(art, name, story["id"]):
        return None
    return _luecke(story, kennung, art, AUSWEG_IDENTITAET if art in ("identitaet", "schluessel") else AUSWEG_SCHRITT)


def _ausweg(db, planung_id, story, luecke):
    """Die Kennung des angelegten Auswegs einer Lücke oder '': ein Vorbereitungsschritt, dessen `erwartet` mit `<Story>:<Fähigkeit oder Kennung>` beginnt,
    bei einem fehlenden Recht auch ein Rechte-Antrag aus den Voraussetzungen (solange `RECHTE_ANTRAG_ARTEN` leer ist, keiner). `OHNE_AUSWEG` hat nie einen."""
    if luecke["faehigkeit"] in OHNE_AUSWEG:
        return ""
    if luecke["bezug"]:
        return luecke["bezug"]
    for z in db.execute("SELECT a.id, a.art, a.erwartet FROM aussenschritte a JOIN aussenschritt_vorbereitung v ON v.aussenschritt = a.id "
                        "WHERE v.planung = ? AND a.bezug = ? AND a.status != 'abgelehnt' ORDER BY a.rowid",
                        (planung_id, story["id"])):
        if z["art"] in SCHRITT_ARTEN and z["erwartet"].split()[:1] == [f"{story['id']}:{luecke['faehigkeit']}"]:
            return z["id"]
    if luecke["art"] == "recht":
        for kennung in _werte(story["voraussetzungen"]):
            zeile = db.execute("SELECT art, status FROM freigaben WHERE id = ?", (kennung,)).fetchone()
            if zeile is not None and zeile["art"] in RECHTE_ANTRAG_ARTEN and zeile["status"] in ("offen", "erteilt"):
                return kennung
    import tickets
    return tickets.fuer_luecke(db, planung_id, story["id"], luecke)  # S-569: ein offenes Ticket ist ein Ausweg


def abgleich(db, planung_id, story, m):
    """Der Abgleich einer Story: jede Lücke mit Story, Fähigkeit, Art, Ausweg und der Kennung des angelegten Auswegs (`bezug`, sonst leer). Rein lesend."""
    gefunden, unklar = erkannt(db, story, m)
    genannt, ersatzweg = _werte(story["faehigkeiten"]), faehigkeiten()
    luecken = [_luecke(story, f"pruefung:{name}", "pruefbefehl", AUSWEG_SCHRITT) for name in unklar]
    for faehigkeit in sorted({*genannt, *gefunden}):
        if faehigkeit in ersatzweg and not ersatzweg[faehigkeit]:  # Ersatzwege zählen nicht als Lücke
            luecken += _faehigkeit_luecken(story, faehigkeit, gefunden.get(faehigkeit, []), m)
    produkte = m["teams"].get(story["team"] or "", {}).get("produkte") or []
    for bedarf in storyfelder.luecken(story, m):  # S-463; Fachreviewer (G-14) und die unklare Form stehen nur in der Lückenliste, sie sperren nicht
        if bedarf["art"] == "recht":
            luecken.append(_recht_luecke(story, f"pfad:{bedarf['wert']}", m,
                                         lambda a, pfad=bedarf["wert"]: storyfelder.darf_schreiben(a, story["id"], pfad, produkte, m)))
    if any(_go_pfad(p) for p in storyfelder.pfade(story)) and _infra_offen("ablage_go") and not any(l["faehigkeit"] == "ablage_go" for l in luecken):
        luecken.append(_luecke(story, "ablage_go", "ablage_go", AUSWEG_SCHRITT))
    import plattformprobe  # erst hier: es lädt den Prüflauf
    luecken += plattformprobe.luecken(db, story, m)  # S-577 (P3.8): ausgeschaltet ohne Wirkung
    offen = {l["faehigkeit"] for l in luecken}
    luecken += [l for k in _werte(story["voraussetzungen"]) if (l := _voraussetzung_luecke(db, planung_id, story, k, gefunden, m, offen))]
    return [{**l, "bezug": _ausweg(db, planung_id, story, l)} for l in luecken]


def _stories(db, planung_id, team, ohne=()):
    import planung
    features = [f["id"] for f in planung._features(db, planung_id) if f["status"] not in planung.ENDE]
    return [s for s in planung._stories(db, features, team) if s["status"] not in planung.ENDE and s["id"] not in ohne]


def _fehler_verweigern(fehler):
    for code in ("faehigkeit_unbekannt", "voraussetzung_ungueltig"):
        betroffen = [daten for c, daten in fehler if c == code]
        if betroffen:
            raise kern.Verweigert(code, stories=betroffen, ersatz="faehigkeiten und voraussetzungen setzt der T-UT oder T-PO mit eintrag_aendern: im Entwurf, "
                                  "in Phase C auch an einer bereiten Story, nach der Planfreigabe dort nur der T-PO (S-508). "
                                  "In Vorlage und Antrag ist die Planung eingefroren, dann erst zurück an die Einheiten.")


def bereit_pruefen(db, story, m):
    """Vor `bereit_setzen` einer Story: die Pflichtfelder wie in `pruefen` und keine Lücke, für die es nie einen Ausweg gibt (`OHNE_AUSWEG`)."""
    import planung
    zeile = planung.planung_von(db, story["id"])
    if zeile is None or not planung.regel_gilt(db, zeile["id"], "ausfuehrbarkeit"):
        return
    _fehler_verweigern(felder_fehler(db, story, m))
    luecken = [l for f in OHNE_AUSWEG if f in _werte(story["faehigkeiten"]) for l in _faehigkeit_luecken(story, f, [], m)]  # erkannt heißt hier schon genannt
    if luecken:
        raise kern.Verweigert("voraussetzung_offen", zeitpunkt="bereit_setzen", luecken=luecken)


def aenderung_pruefen(db, story, felder, m):
    """S-508: Nach der Planfreigabe ändert niemand eine bereite Story an deren Tor vorbei. Berührt die Änderung aendert, faehigkeiten oder voraussetzungen, gilt für
    die geänderte Story dieselbe Prüfung wie an der Planfreigabe (`pruefen`), für Planungen aus dem Bestand keine."""
    import planung
    zeile = planung.planung_von(db, story["id"])
    if zeile is None or not set(felder) & {"aendert", *planung.STORY_ZUSATZFELDER} or not planung.regel_gilt(db, zeile["id"], "ausfuehrbarkeit"):
        return
    _fehler_verweigern(felder_fehler(db, story, m))
    luecken = abgleich(db, zeile["id"], story, m)
    if luecken:
        raise kern.Verweigert("voraussetzung_offen", zeitpunkt="eintrag_aendern", luecken=luecken)


def offen(db, planung_id, team, m):
    """Was `pruefen` an `team_fertig` noch verweigern würde, als Liste für den Auftrag des T-PO (`code:Story` oder `voraussetzung_offen:Story:Fähigkeit`). Wirft
    nie: Der Takt darf an einer einzelnen Story nicht stehen bleiben."""
    import planung
    try:
        if not planung.regel_gilt(db, planung_id, "ausfuehrbarkeit"):
            return []
        stories = _stories(db, planung_id, team)
        fehler = [f"{code}:{s['id']}" for s in stories for code, _ in felder_fehler(db, s, m)]
        return fehler or [f"voraussetzung_offen:{l['story']}:{l['faehigkeit']}" for s in stories for l in abgleich(db, planung_id, s, m) if not l["bezug"]]
    except kern.Verweigert as weigerung:
        return [weigerung.grund]
    except Exception as fehler:
        return [f"ausfuehrbarkeit_nicht_pruefbar:{type(fehler).__name__}"]


def pruefen(db, planung_id, zeitpunkt, m, team=None, ohne=()):
    """Das Tor an den drei Zeitpunkten. Vor `team_fertig` und Planantrag sperrt eine Lücke ohne angelegten Ausweg, vor der Planfreigabe jede. Verweigert
    `faehigkeit_unbekannt`, `voraussetzung_ungueltig` oder `voraussetzung_offen` (mit `luecken`). `ohne`: die Stories, die der Antrag verwirft (G-9)."""
    import planung
    if zeitpunkt not in ZEITPUNKTE:
        raise ValueError("pruefen: zeitpunkt unbekannt")
    if not planung.regel_gilt(db, planung_id, "ausfuehrbarkeit"):
        return
    stories = _stories(db, planung_id, team, ohne)
    _fehler_verweigern([f for s in stories for f in felder_fehler(db, s, m)])
    luecken = [l for s in stories for l in abgleich(db, planung_id, s, m)]
    if zeitpunkt != "planfreigabe":
        luecken = [l for l in luecken if not l["bezug"]]
    if luecken:
        if zeitpunkt == "team_fertig":  # S-570: argv, Kandidaten und Tickets
            import tickets
            luecken = tickets.lagen(db, planung_id, luecken, m)
        raise kern.Verweigert("voraussetzung_offen", zeitpunkt=zeitpunkt, luecken=luecken, **(mit_ticket(db, planung_id, team, m) if zeitpunkt == "team_fertig" else {}))


def mit_ticket(db, planung_id, team, m):
    """S-570: {mit_ticket: [Lücke mit argv, Kandidaten und Tickets]} für `team_fertig`, {} ohne offenes Ticket. Ein Ticket ist der Ausweg seiner Lücke; unter den
    verweigerten Lücken steht es darum nie."""
    import planung
    import tickets
    if not planung.regel_gilt(db, planung_id, "ausfuehrbarkeit"):
        return {}
    liste = [l for s in _stories(db, planung_id, team) if tickets.hindernis(db, s["id"])
             for l in tickets.kandidatenliste(db, planung_id, s, m) if l["tickets"]]
    return {"mit_ticket": liste} if liste else {}


# --- Vorbereitungsschritt --------------------------------------------------------

def kosten_lesen(text):
    """Die Kostenangabe in EUR; Pflicht, 0 zulässig. Leer, negativ oder nicht endlich: `kosten_ungueltig`."""
    try:
        wert = decimal.Decimal(str(text).strip())
    except decimal.InvalidOperation:
        wert = None
    if wert is None or not wert.is_finite() or wert < 0:
        raise kern.Verweigert("kosten_ungueltig", erwartet="Betrag in EUR ab 0")
    return wert


def vorbereitung_pruefen(db, wer, eintrag, art, planung_id, kosten, erwartet, m):
    """Ein Vorbereitungsschritt zur Planung (genau dann, wenn `vorbereitung_planung` gesetzt ist): Anlegen nur Stab oder E-PO, zusätzlich zu `aussen._anlegerecht`; Art
    werkzeug oder probe; Bezug ist eine Story dieser Planung, `erwartet` beginnt mit `<Story>:<Ziel>`; Kosten höchstens B. Ohne B verweigert. Das Ziel ist eine Fähigkeit der Tabelle
    außer `OHNE_AUSWEG`, eine Infrastruktur `<art>:<name>` oder eine `pfad:`-, `pruefung:`- oder `probe:`-Lücke, die der Abgleich gerade nennt: nur das prüft er erneut."""
    import planung
    if not (kern.ist_stab(wer["id"]) or kern.einheit_des_po(wer["id"], m)):
        raise kern.Verweigert("anlegen_nicht_erlaubt", ersatz="Einen Vorbereitungsschritt legt der Stab oder der E-PO an.")
    if art not in SCHRITT_ARTEN:
        raise kern.Verweigert("art_ungueltig", erlaubt=list(SCHRITT_ARTEN))
    zeile = planung.planung_von(db, eintrag["id"])
    if eintrag["ebene"] != "story" or zeile is None or zeile["id"] != planung_id or zeile["status"] not in ("teams", "vorlage", "beantragt"):
        raise kern.Verweigert("vorbereitung_planung_ungueltig", erwartet="Bezug ist eine Story dieser Planung vor der Planfreigabe")
    treffer = re.match(re.escape(eintrag["id"]) + r":(\S+)", erwartet)
    ziel = treffer.group(1) if treffer else ""
    gueltig = (ziel in faehigkeiten() and ziel not in OHNE_AUSWEG) or (":" in ziel and VORAUSSETZUNG.fullmatch(ziel))
    if not gueltig and ziel.startswith(LUECKEN_NAMEN):
        gueltig = ziel in {l["faehigkeit"] for l in abgleich(db, planung_id, eintrag, m)}
    if not gueltig:
        raise kern.Verweigert("erwartet_ungueltig", erwartet=f"{eintrag['id']}:<Fähigkeit, <art>:<name> oder pfad:/pruefung:/probe:-Lücke>, dann nach einem Leerraum der Text")
    wert = kosten_lesen(kosten)
    grenze = schwelle_b(m)
    if grenze is None:
        raise kern.Verweigert("schwelle_b_fehlt", ersatz="Die Schwelle B gilt erst, wenn Gruender den Schalter vorbereitung_schwelle_b einschaltet (RS-24).")
    if wert > decimal.Decimal(str(grenze)):
        raise kern.Verweigert("kosten_ueber_b")
    return str(wert)


def as_bezug(db, eintrag):
    """RS-24 (k3): Die Kennungen des bestehenden AS-Bezugs einer Story: jede Kennung AS-n im bisherigen Wert von `voraussetzungen` und jeder Außenschritt mit
    `bezug` = Story, Status anfrage oder in_arbeit und einer Art außer messung und go. Abgeschlossene und abgelehnte Schritte zählen nicht."""
    import aussen
    kennungen = [w for w in _werte(eintrag["voraussetzungen"] or "") if aussen.KENNUNG.fullmatch(w)]
    for z in db.execute("SELECT id FROM aussenschritte WHERE bezug = ? AND status IN ('anfrage', 'in_arbeit') AND art NOT IN ('messung', 'go') ORDER BY rowid",
                        (eintrag["id"],)):
        kennungen.append(z["id"])
    return list(dict.fromkeys(kennungen))


def zuruecksetzen_pruefen(db, eintrag, neu, m):
    """RS-24 (k3, L-8503): Vor dem Schreiben in `backlog.eintrag_aendern`. Setzt die Änderung `voraussetzungen` oder `faehigkeiten` einer Story auf „keine“
    (keine Angabe mehr, `storyfelder.zerlegen` leer), obwohl ein AS-Bezug besteht (`as_bezug`), verweigert `voraussetzung_zurueckgesetzt`. Nur mit dem Schalter
    `vorbereitung_schwelle_b` und für Planungen mit der Regel `ausfuehrbarkeit`; sonst wie bisher erlaubt."""
    import planung
    felder = [f for f in ZURUECKSETZBAR if f in neu and not storyfelder.zerlegen(neu[f])]
    if not felder or eintrag["ebene"] != "story" or not schwelle_b_ein(m):
        return
    zeile = planung.planung_von(db, eintrag["id"])
    if zeile is None or not planung.regel_gilt(db, zeile["id"], "ausfuehrbarkeit"):
        return
    kennungen = as_bezug(db, eintrag)
    if kennungen:
        raise kern.Verweigert("voraussetzung_zurueckgesetzt", story=eintrag["id"], feld=felder[0], felder=felder, aussenschritte=kennungen,
                              ersatz="Eine echte Voraussetzung bleibt stehen: den Vorbereitungsschritt lösen lassen (Abschluss und neuer Abgleich) oder die Story "
                                     "ohne diese Fähigkeit schneiden (Prüfbefehl, aendert oder Kriterium ändern).")

def kette(db, zeile, bedient_von, verb):
    """Was der Ketteneintrag beim Bedienen eines Vorbereitungsschritts dazu trägt: die Planung und, wenn der Architekt bedient, als Grundlage den gültigen
    Dauerauftrag, der die Handlung deckt. Ohne ihn verweigert (`dauerauftrag_fehlt`)."""
    planung_id = vorbereitung_planung(db, zeile["id"])
    if not planung_id:
        return {}
    daten = {"planung": planung_id}
    if bedient_von == "unternehmensarchitekt":
        import dauerauftrag
        auftrag = kern.architekt_auftrag() or {}
        grundlage = auftrag.get("id", "") if auftrag.get("art") == "dauerauftrag" else dauerauftrag.deckender(db, verb)
        if not grundlage:
            raise kern.Verweigert("dauerauftrag_fehlt", verb=verb, ersatz="Ein Vorbereitungsschritt braucht einen gültigen Dauerauftrag, der das Bedienen deckt.")
        daten["grundlage"] = f"dauerauftrag:{grundlage}"
    return daten


# --- Lücke nach der Freigabe ---------------------------------------------------

def verweigerte(denials):
    """Die Fähigkeiten hinter `permission_denials` nach der Spalte „Zuordnung“, als sortierte Kennungen. Nie ein Befehl oder ein Pfad. Was sich nicht zuordnen
    lässt, fehlt: Weigerungscodes (terminal_mensch, identitaet, konfiguration, fachreview_go) stehen nicht in `permission_denials`."""
    gefunden, ablage = set(), _ablage_pfad()
    for d in denials:
        if not isinstance(d, dict):
            continue
        werkzeug, eingabe = d.get("tool_name"), d.get("tool_input") if isinstance(d.get("tool_input"), dict) else {}
        befehl, pfad = eingabe.get("command"), eingabe.get("file_path")
        if werkzeug == "WebFetch":
            gefunden.add("netz")
        elif werkzeug == "Bash" and isinstance(befehl, str) and befehl.split():
            woerter = befehl.split()
            if woerter[0] in EINFACH:
                gefunden.add(EINFACH[woerter[0]])
            elif woerter[0] == "python3" and startet_skript(woerter[1:]):
                gefunden.add("skript_ausfuehren")
        elif werkzeug in ("Write", "Edit") and isinstance(pfad, str) and "\0" not in pfad and ablage:
            if Path(os.path.realpath(os.path.join(kern.home(), os.path.expanduser(pfad)))).is_relative_to(ablage):  # relativ zählt ab der Firma, dem cwd des Laufs
                gefunden.add("ablage_go")
        elif werkzeug == "Read" and isinstance(pfad, str) and SCHLUESSELORT in pfad.casefold().split("/"):
            gefunden.add("schluessel")
    return sorted(gefunden)


@kern.antwortet
def befund_melden(lauf, story_id, gefunden):
    """Nach einem gebuchten Lauf: hält die verweigerten Fähigkeiten am Lauf fest und meldet je Story, Lauf und Fähigkeit einmal den Befund
    `k10_luecke_nach_freigabe` an den Architekten, wenn die Planung freigegeben ist, die Story die Fähigkeit nennt und kein Ersatzweg besteht."""
    import bus
    import planung
    with kern.transaktion() as db:
        db.execute("UPDATE laeufe SET verweigerte_faehigkeiten = ? WHERE run = ?", (json.dumps(gefunden), lauf))
        story = db.execute("SELECT * FROM eintraege WHERE id = ? AND ebene = 'story'", (story_id or "",)).fetchone()
        zeile = planung.planung_von(db, story_id) if story else None
        if zeile is None or zeile["status"] != "freigegeben":
            return {"befunde": []}
        genannt, ersatzweg = set(_werte(story["faehigkeiten"])), faehigkeiten()
        befunde = [f for f in gefunden if f in genannt and ersatzweg.get(f) is False]
        for faehigkeit in befunde:
            if db.execute("SELECT 1 FROM nachrichten WHERE vorgang = ? AND inhalt LIKE ?",
                          (story_id, f"k10_luecke_nach_freigabe: Lauf {lauf}, Fähigkeit {faehigkeit},%")).fetchone():
                continue
            bus.systemnachricht(db, "launcher", "unternehmensarchitekt", "info.system.notice", story_id,
                                f"k10_luecke_nach_freigabe: Lauf {lauf}, Fähigkeit {faehigkeit}, Planung {zeile['id']}. Die Rolle durfte nicht, was die Story nennt.")
            kern.nachweis("planung.k10_luecke_nach_freigabe", {"story": story_id, "lauf": lauf, "faehigkeit": faehigkeit, "planung": zeile["id"]}, db=db)
    return {"befunde": befunde}
