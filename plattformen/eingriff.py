"""S-506 (H-6, F-8, TS-5): `aendert`, `braucht` und `erzeugt` einer Story gegen den tatsächlichen Eingriff, also gegen das, was ihr Story-Zweig gegenüber dem
Hauptzweig ändert (`integration.geaenderte_dateien`).

Der Abgleich läuft mit jedem fertigen Bericht einer Story mit Arbeitsbaum und steht je Runde in `eingriff_abgleich`. Er ist ein Befund, keine Sperre. Ein
Befund je Abweichung, als {feld, grund, wert}:
- aendert/nicht_angekuendigt: Datei geändert, aber weder von `aendert` noch von `erzeugt` gedeckt
- aendert/nicht_geaendert: angekündigter Pfad ohne Änderung
- erzeugt/nicht_erzeugt: angekündigter Pfad, zu dem im Story-Zweig keine neue Datei gehört
- braucht/braucht_fehlt: Pfad, den es im Hauptzweig nicht gibt
- <feld>/unklar: eine Angabe, die sich nicht sicher vergleichen lässt: Prosa, ein Testname ohne Datei, oder ein einzelnes Wort ohne Pfadform (`Makefile`,
  `src_neu`, `freigabe.py`, auch ein Verb oder Code), zu dem keine Datei passt. Eine Lücke, nie „kein Bedarf“; <feld>/leer: keine Angabe in einer Planung mit Pflichtfeldern
- alle/unlesbar: git gibt für ein Produkt keine Auskunft; dann keine Aussage über Pfade
Kennungen stehen in keinem Diff und werden nicht verglichen. Ein einzelnes Wort deckt eine Datei dieses Namens (`storyfelder.pfade`).

S-670 (E7-i1): `melden`, der Befehl `./firma eingriff melden`, erfasst einen Betriebseingriff des Architekten (Abschnitt am Ende).
"""
import fnmatch
import hashlib
import json
import os
import re
import subprocess

import kern
import planung
import storyfelder

FELDER = ("aendert", "braucht", "erzeugt")


def _angaben(text):
    """[(Pfad, sicher, Angabe)] der Angaben, die ein Pfad sein können; ein Testknoten steht für seine Datei, ohne Datei ist der Pfad leer, es sei
    denn, die Angabe ist nur ein einzelnes Wort. `sicher`: Die Angabe
    ist der Form nach ein Pfad, sonst kann sie auch etwas anderes meinen."""
    ergebnis = []
    for angabe in storyfelder.zerlegen(text):
        wert, art = angabe["wert"], angabe["art"]
        if art == "kennung" or re.search(r"\s", wert):
            continue
        pfad = re.split(r"::|\[", wert)[0] if art == "testknoten" else wert
        if art == "testknoten" and not pfad.endswith(".py"):
            pfad = wert if wert == pfad else ""  # ein einzelnes Wort `test_…` kann eine Datei oder ein Ordner sein, aber nie sicher
        ergebnis.append((pfad, art == "pfad" or (art == "testknoten" and pfad.endswith(".py")), wert))
    return ergebnis


def passt(angabe, produkt, datei):
    """Deckt die Angabe diese Datei, mit oder ohne vorangestelltes Produkt? Ein Ordner deckt alles darunter."""
    ganz = storyfelder.normal(angabe)
    for kandidat in {ganz, "*" if ganz.rstrip("/") == produkt else ganz.removeprefix(produkt + "/")}:
        if fnmatch.fnmatchcase(datei, storyfelder.pfad_muster(kandidat)) or datei.startswith(kandidat.rstrip("/") + "/"):
            return True
    return False


def lesen(baeume):
    """{produkt: (geänderte Dateien, Dateien des Hauptzweigs)} der Arbeitsbäume, (None, None), wenn git keine Auskunft gibt. Außerhalb jeder Transaktion."""
    import integration  # spät: `messlauf` holt dieses Modul ebenfalls spät
    ergebnis = {}
    for baum in baeume:
        ergebnis[baum["produkt"]] = (None, None)
        try:
            geaendert = integration.geaenderte_dateien(baum)
            antwort = integration._git(baum["ordner"], "ls-tree", "-r", "-z", "--name-only", f"refs/heads/{integration.hauptzweig(baum['produkt'])}")
        except (kern.Verweigert, OSError, subprocess.SubprocessError):
            continue
        if geaendert is not None and antwort.returncode == 0:
            ergebnis[baum["produkt"]] = (geaendert, [z for z in antwort.stdout.split("\0") if z])
    return ergebnis


def abgleichen(story, eingriff, pflicht=True):
    """Die Befunde, rein rechnend. `pflicht`: Ein leeres Feld ist ein Befund (nicht im Bestand ohne Story-Vorlage)."""
    befunde = []
    for feld in FELDER:
        if storyfelder.leer(story[feld]):
            if pflicht:
                befunde.append({"feld": feld, "grund": "leer", "wert": ""})
            continue
        befunde += [{"feld": feld, "grund": "unklar", "wert": a["wert"]} for a in storyfelder.zerlegen(story[feld])
                    if a["art"] == "unklar" and re.search(r"\s", a["wert"])]
    unlesbar = sorted(p for p, (geaendert, _) in eingriff.items() if geaendert is None)
    if unlesbar:
        return befunde + [{"feld": "alle", "grund": "unlesbar", "wert": p} for p in unlesbar]
    geaendert = [(p, d) for p, (dateien, _) in eingriff.items() for d in dateien]
    haupt = [(p, d) for p, (_, dateien) in eingriff.items() for d in dateien]
    neu = [paar for paar in geaendert if paar not in set(haupt)]
    angaben = {feld: _angaben(story[feld]) for feld in FELDER}
    if pflicht or not all(storyfelder.leer(story[f]) for f in ("aendert", "erzeugt")):
        gedeckt = [w for feld in ("aendert", "erzeugt") for w, _, _ in angaben[feld] if w]
        befunde += [{"feld": "aendert", "grund": "nicht_angekuendigt", "wert": f"{p}/{d}"} for p, d in geaendert if not any(passt(w, p, d) for w in gedeckt)]
    for feld, menge, grund in (("aendert", geaendert, "nicht_geaendert"), ("erzeugt", neu, "nicht_erzeugt"), ("braucht", haupt, "braucht_fehlt")):
        befunde += [{"feld": feld, "grund": grund if sicher else "unklar", "wert": w if sicher else angabe} for w, sicher, angabe in angaben[feld]
                    if not (w and any(passt(w, p, d) for p, d in menge))]
    return befunde


def vor_bericht(story_id, baeume):
    """Vor der Transaktion des fertigen Berichts: die Befunde, None ohne Arbeitsbaum. Ruft git."""
    if not baeume:
        return None
    with kern.lesen() as db:
        story = db.execute("SELECT * FROM eintraege WHERE id = ?", (story_id,)).fetchone()
        if story is None:
            return None
        zeile = planung.planung_von(db, story_id)
    return abgleichen(story, lesen(baeume), pflicht=zeile is None or zeile["story_vorlage"] != "alt")


def gedeckt(text, datei):
    """Deckt eine Angabe aus `text` (Feld `aendert`) die Datei `<produkt>/<pfad>`, wie im Abgleich (`abgleichen`)?"""
    produkt, _, pfad = datei.partition("/")
    return any(wert and passt(wert, produkt, pfad) for wert, _, _ in _angaben(text))


def sperre_pruefen(db, befunde, story=""):
    """S-876: Ist der k9-Schalter `eingriff_sperre` an und trägt der Abgleich einen Befund aendert/nicht_angekuendigt, verweigert der fertige Bericht
    `eingriff_nicht_angekuendigt`. Nur dieser Befund sperrt, `unklar` und alle anderen nie. Ohne Abgleich (kein Arbeitsbaum) keine Sperre. Aus: ohne Wirkung.
    S-1383: Die REFUSED-Zeile der Kette nennt Story und fehlende Dateien; nur sie belegt später, welche Datei fehlte (`backlog.ursache_seit_fortsetzung`)."""
    import backlog  # spät: backlog importiert dieses Modul
    if not befunde:
        return
    nicht = [b for b in befunde if b["feld"] == "aendert" and b["grund"] == "nicht_angekuendigt"]
    if nicht and backlog.schalter_an(backlog.EINGRIFF_SPERRE_SCHALTER, db):
        fehler = kern.Verweigert("eingriff_nicht_angekuendigt", schluessel=backlog.EINGRIFF_SPERRE_SCHALTER, dateien=[b["wert"] for b in nicht[:20]],
                                 ersatz="Der Eingriff ändert Dateien, die `aendert` und `erzeugt` nicht nennen: Eintrag korrigieren (Pflichtfelder der Story) oder die Änderung zurücknehmen, dann erneut berichten.")
        fehler.kette = {"story": story, "dateien": [b["wert"] for b in nicht[:200]]}
        raise fehler


def festhalten(db, story_id, runde, bericht, befunde, akteur=None):
    """In der Transaktion des fertigen Berichts, vor seiner Kettenzeile: je Runde ein Abgleich. Kettenzeile nur bei einer Abweichung."""
    if befunde is None:
        return
    db.execute("INSERT OR REPLACE INTO eingriff_abgleich (story, runde, bericht, befunde, ts) VALUES (?, ?, ?, ?, ?)",
               (story_id, runde, bericht, json.dumps(befunde, ensure_ascii=False), kern.jetzt_iso()))
    if befunde:
        kern.nachweis("eingriff.abweichung", {"id": story_id, "runde": runde, "bericht": bericht, "befunde": befunde[:20], "anzahl": len(befunde)}, akteur=akteur, db=db)


def an_story(db, story_id):
    """Die Abgleiche der Story, ältester zuerst (für `backlog.lesen`)."""
    return [{"runde": z["runde"], "bericht": z["bericht"], "befunde": json.loads(z["befunde"]), "ts": z["ts"]}
            for z in db.execute("SELECT * FROM eingriff_abgleich WHERE story = ? ORDER BY runde", (story_id,))]


# --- S-670 (E7-i1, F-190): Betriebseingriff melden ---------------------------------------------------------------------------------------------------
# Ein Betriebseingriff ist eine Handlung des Architekten an Dateien oder Repos der Firma ohne Befehl der Plattform, etwa das Räumen der Arbeitsbäume am
# 26.11. `./firma eingriff melden --als architekt …` erfasst ihn. Die Meldung erlaubt keinen Eingriff und prüft seine Zulässigkeit nicht inhaltlich; ob und
# in welchen Grenzen Eingriffe zulässig sind, setzt der Gründer (E7-i2). Kein neues Recht: keine Zeile in E-16, kein Weg der Vollmacht, keine Grundlage
# (Dauerauftrag, Wort im Chat, Vollmacht). `info.gruender.entscheidung` bleibt den Handlungen unter `--vollmacht` vorbehalten.
# Wer meldet: nur der Architekt aus seiner Session außerhalb der Firma, mit denselben Schranken wie der Weg der Vollmacht (`dauerauftrag.als_architekt`):
# keine Variable der Firma, kein Lauf und keine Sitzung in der Elternkette (streng, fail-closed), CLAUDECODE gesetzt.
# Was entsteht, in einer Transaktion: die Nachricht `info.gruender.eingriff` der Plattform an den Gründer mit den sechs Feldern (weckt niemanden, keine Frist,
# `bus.nur_kenntnis`) und ein Nachweis der Art `eingriff` unter dem Architekten, ohne Freitext (Kennungen und die Prüfsumme des Inhalts). Die Lage zeigt die
# Meldung unter „Vom Architekten entschieden“ (`vollmacht.ANZEIGE_CODES`).
# Annahmen (die Vorgabe legt sie nicht fest): Ein Anlass ist eine Kennung S-n einer Story oder AS-n eines Außenschritts. Die Folge ist eine Story S-n oder der
# Pfad einer vorhandenen Datei relativ zum Ordner der Firma, dieselbe Prüfung wie die Rücknahme in der Form „Pfad“ (`vollmacht._datei_vorhanden`); ob die Datei
# eine Vorgabe ist, prüft die Plattform nicht. Der Nachweis steht unter dem Architekten aus eigenem Mandat (`fuer` leer, Herkunft `eingriff_meldung`).
# Checked by: `melden`; tests/test_eingriff_melden.py.
ART = "eingriff"
VORGANG = "eingriff:"
HERKUNFT = "eingriff_meldung"
# Die sechs Pflichtfelder in dieser Reihenfolge, mit dem Titel ihrer Zeile in der Nachricht.
MELDUNG_FELDER = (("anlass", "Anlass"), ("handlung", "Handlung"), ("messung_vorher", "Messung vorher"), ("messung_nachher", "Messung nachher"),
                  ("ruecknahme", "Rücknahme"), ("folge", "Folge"))
STORY_FORM = re.compile(r"S-[1-9][0-9]{0,8}")
AUSSENSCHRITT_FORM = re.compile(r"AS-[1-9][0-9]{0,8}")
ERSATZ = ("Den Betriebseingriff meldet nur der Architekt aus seiner Session außerhalb der Firma: ./firma eingriff melden --als architekt --anlass … "
          "--handlung … --messung-vorher … --messung-nachher … --ruecknahme … --folge …")


def _story(db, kennung):
    return STORY_FORM.fullmatch(kennung) is not None and db.execute(
        "SELECT 1 FROM eintraege WHERE id = ? AND ebene = 'story'", (kennung,)).fetchone() is not None


def _aussenschritt(db, kennung):
    return AUSSENSCHRITT_FORM.fullmatch(kennung) is not None and db.execute(
        "SELECT 1 FROM aussenschritte WHERE id = ?", (kennung,)).fetchone() is not None


def _nur_architekt(als, grundlage):
    """Wer meldet, ist der Architekt außerhalb der Firma. Reihenfolge: `nur_architekt` (ohne `--als architekt`, also jede andere Rolle und der Mensch),
    `architekt_nur_ausserhalb_der_firma` (Variable der Firma, oder der Aufruf stammt aus einem Lauf oder einer Sitzung), `architekt_nur_aus_claude_sitzung`,
    `grundlage_nicht_vorgesehen` (eine Grundlage des Wegs des Architekten: Die Meldung braucht und nimmt keine)."""
    import dauerauftrag  # spät: dauerauftrag braucht vollmacht, beide brauchen dieses Modul nicht
    if als != "architekt":
        raise kern.Verweigert("nur_architekt", ersatz=ERSATZ)
    if kern.agent_umgebung_roh():
        raise kern.Verweigert("architekt_nur_ausserhalb_der_firma", umgebung="COASE_AGENT")
    for variable in dauerauftrag.FIRMA_VARIABLEN[1:]:
        if os.environ.get(variable):
            raise kern.Verweigert("architekt_nur_ausserhalb_der_firma", umgebung=variable)
    aus = dauerauftrag._firma_prozess(streng=True)
    if aus:
        raise kern.Verweigert("architekt_nur_ausserhalb_der_firma", prozess=aus)
    if not os.environ.get("CLAUDECODE"):
        raise kern.Verweigert("architekt_nur_aus_claude_sitzung", ersatz=ERSATZ)
    if grundlage:
        raise kern.Verweigert("grundlage_nicht_vorgesehen", ersatz="Ohne --dauerauftrag, --chat-… und --vollmacht: Die Meldung erlaubt nichts.")


def _kontext():
    """Der Architekt aus eigenem Mandat, ohne Grundlage und ohne Weg: `kern.architekt_auftrag` bleibt leer."""
    import dauerauftrag
    return {"agent": dauerauftrag.ARCHITEKT, "art_akteur": "agent", "fuer": "", "herkunft": HERKUNFT, "beleg": "umgebung", "prozess": kern.prozess_name(),
            "lauf": "", "sitzung": "", "mensch": "", "auftrag": None}


@kern.antwortet
def melden(als="", anlass="", handlung="", messung_vorher="", messung_nachher="", ruecknahme="", folge="", grundlage=False):
    """`./firma eingriff melden --als architekt --anlass <S-n|AS-n> --handlung … --messung-vorher … --messung-nachher … --ruecknahme … --folge <S-n|Pfad>`.
    Weigert erst wie `_nur_architekt`, dann `pflichtfeld_leer:<feld>` (anlass, handlung, messung_vorher, messung_nachher, ruecknahme, folge),
    `anlass_unbekannt`, `folge_unbekannt`, `ruecknahme_ungueltig` (die vier Formen aus `vollmacht.ruecknahme_pruefen`, E7-f4). Jede Weigerung steht unter dem,
    der aufgerufen hat, und es entsteht weder Nachricht noch Nachweis. Liefert die Kennung der Nachricht und die bereinigten Felder."""
    import bus  # spät, wie `integration` oben
    import sicherung
    import vollmacht
    _nur_architekt(als, grundlage)
    werte = {"anlass": anlass, "handlung": handlung, "messung_vorher": messung_vorher, "messung_nachher": messung_nachher, "ruecknahme": ruecknahme,
             "folge": folge}
    kern.pflicht(**werte)
    werte = {feld: " ".join(sicherung.bereinigen(wert).split()) for feld, wert in werte.items()}  # einzeilig: Kein Wert täuscht ein weiteres Feld vor
    kern.pflicht(**werte)
    with kern.lesen() as db:
        if not (_story(db, werte["anlass"]) or _aussenschritt(db, werte["anlass"])):
            raise kern.Verweigert("anlass_unbekannt", erwartet="Kennung einer Story (S-n) oder eines Außenschritts (AS-n), die es gibt")
        folge_story = _story(db, werte["folge"])
    if not (folge_story or vollmacht._datei_vorhanden(werte["folge"])):
        raise kern.Verweigert("folge_unbekannt", erwartet="Kennung einer Story (S-n), die es gibt, oder Pfad einer vorhandenen Datei relativ zum Ordner der Firma")
    werte["ruecknahme"] = vollmacht.ruecknahme_pruefen(werte["ruecknahme"])
    text = "\n".join(f"{titel}: {werte[feld]}" for feld, titel in MELDUNG_FELDER)
    vorgang = f"{VORGANG}{kern.aufruf_kennung()}"
    kern.kontext_wechseln(_kontext())
    with kern.transaktion() as db:
        kennung = bus.plattform_senden(db, "plattform", "gruender", bus.EINGRIFF, vorgang, text)
        kern.nachweis(ART, {"nachricht": kennung, "vorgang": vorgang, "anlass": werte["anlass"], "folge": werte["folge"],
                            "inhalt_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}, db=db)
    return {"id": kennung, "nachricht": kennung, "vorgang": vorgang, **werte}
