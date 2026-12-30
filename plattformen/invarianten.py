"""Invarianten und Pfadregeln an Ziel und Feature, vererbt an jedes Feature und jede Story darunter (S-536, Z-39 B-k6, Träger ON-k6 und R-22).

Eine Zeile in `invarianten` gehört zu einem Ziel oder Feature und gilt dort und an allem darunter. Vererbt wird beim Lesen (`geltende`), nie durch Kopieren:
Eine Story kann nichts verlieren, was über ihr gilt. Zwei Arten:
- `pfad_gesperrt` (Invariante): Eine Story ändert keine Datei des Produkts, die ein Muster trifft. Sonst verweigert `bericht_abgeben` den fertigen Bericht
  (`invariante_verletzt`).
- `pfad_pruefung` (Pfadregel): Ändert eine Story so eine Datei, bekommt sie mit dem fertigen Bericht das Kriterium `pfad-<id>` mit der benannten Prüfung
  (test, linter, schema oder Regel eines Fachreviews). Ab da gelten die vorhandenen Tore: Prüflauf, Fachreview, Teamprüfung, Abnahme.
Das Kriterium läuft nur auf dem Arbeitsbaum im Produkt der Regel (`regel_produkt`).
Fail-closed: Kann git die Änderungen nicht nennen, verweigert der fertige Bericht (`invariante_verletzt` oder `aenderungen_unbekannt`); ein Pfad, den git
maskiert nennt, trifft jede Regel des Produkts. Offen aus ON-k6: `team_nicht` und `lesen_verboten` sind nicht gebaut, ihr Inhalt ist nicht definiert. Einen Weg, eine
Invariante zu ändern, abzuwählen oder zu löschen, gibt es nicht. Die Quelle verlangt dafür die Freigabe eines E-AM mit Grund; das Recht ist nicht vergeben."""
import fnmatch
import hashlib
import json

import detail
import fachreview
import integration
import kern
import planung
import prueflauf

ARTEN = ("pfad_gesperrt", "pfad_pruefung")
SCHLUESSEL = "pfad-"  # Kriterien der Plattform an der Story (`pfad-IV-n`); ein Antrag ändert sie nicht
RESERVIERT = SCHLUESSEL + "IV-"  # `kriterium_setzen` vergibt diesen Anfang nicht
VON = "plattform"


def muster_pruefen(pfade):
    """Die Muster, wie sie gelten: relativ, ohne Leerraum am Rand, `x/` als `x/*`, ohne Doppelte. Verglichen wird mit `_trifft`. Was nie trifft (leerer
    Abschnitt, offene Klammer, leerer Zeichenbereich), ist kein Muster. Ob es jetzt eine Datei trifft, zählt nicht: Es kann auch künftige Dateien meinen."""
    if not isinstance(pfade, list) or not pfade or not all(isinstance(p, str) and p.strip() for p in pfade):
        raise kern.Verweigert("pfade_ungueltig", erwartet="nicht leere Liste von Pfadmustern relativ zum Produkt")
    ergebnis = []
    for pfad in (p.strip() for p in pfade):
        if pfad.startswith("~") or {"", ".", ".."} & set(pfad.removesuffix("/").split("/")) or "\\" in pfad or not pfad.isprintable():
            raise kern.Verweigert("pfade_ungueltig", pfad=pfad[:64], erwartet="relativ zum Produkt, ohne ./, .., // und \\")
        regulaer = fnmatch.translate(pfad)
        if r"\[" in regulaer or "(?!)" in regulaer:  # fnmatch nähme die Klammer wörtlich oder träfe nie
            raise kern.Verweigert("pfade_ungueltig", pfad=pfad[:64], erwartet="[ nur mit ] und einem Zeichenbereich, der etwas trifft")
        pfad = pfad + "*" if pfad.endswith("/") else pfad
        if pfad not in ergebnis:
            ergebnis.append(pfad)
    return ergebnis


def geltende(db, kennung):
    """Die Invarianten und Pfadregeln des Eintrags: eigene und geerbte aller Ebenen darüber, in der Reihenfolge ihrer Anlage; `geerbt` sagt, ob sie von oben
    kommen. Ein unbekannter Eintrag hat keine."""
    kette, nr = [], kennung
    while nr and nr not in kette:
        zeile = db.execute("SELECT id, parent FROM eintraege WHERE id = ?", (nr,)).fetchone()
        if zeile is None:
            break
        kette.append(zeile["id"])
        nr = zeile["parent"]
    zeilen = db.execute(f"SELECT * FROM invarianten WHERE eintrag IN ({', '.join('?' * len(kette))}) ORDER BY rowid", kette).fetchall() if kette else []
    return [{**dict(z), "pfade": json.loads(z["pfade"]), "geerbt": z["eintrag"] != kennung} for z in zeilen]


def inhalt(regeln):
    """Was davon im Planinhalt steht: ohne Zeit, Person und Herkunft."""
    return [{feld: r[feld] for feld in ("id", "eintrag", "art", "produkt", "pfade", "pruefart", "pruefung")} for r in regeln]


def regel_produkt(db, kriterium):
    """Das Produkt der Pfadregel, aus der die Plattform das Kriterium gesetzt hat; '' bei jedem anderen Kriterium."""
    if kriterium["gesetzt_von"] != VON or not kriterium["schluessel"].startswith(RESERVIERT):
        return ""
    zeile = db.execute("SELECT produkt FROM invarianten WHERE id = ?", (kriterium["schluessel"][len(SCHLUESSEL):],)).fetchone()
    return zeile["produkt"] if zeile else ""


def anzeige(regeln):
    """Je Regel eine Zeile für die Entscheidungsgrundlage einer Freigabe."""
    return [f"  Invariante {r['id']} an {r['eintrag']}, nach der Erteilung nicht zurückzunehmen: {r['art']} in {r['produkt']}: {', '.join(r['pfade'])}"
            + (f" ({r['pruefart']} {r['pruefung']})" if r["pruefung"] else "") + f", Grund: {' '.join(r['grund'].split())}" for r in regeln]


def _trifft(datei, pfade):
    """Wie im Fachreview, dazu alles unter einem Pfad, den das Muster trifft: `plattformen` sperrt auch den Ordner. git maskiert Pfade mit Sonderzeichen in
    Anführungszeichen; so einer trifft immer."""
    return datei.startswith('"') or any(fnmatch.fnmatchcase(datei, m) for p in pfade for m in (p, p + "/*"))


def beruehrt(regeln, baeume):
    """[(Regel, [Dateien] oder None)] der Regeln, deren Pfade der Story-Zweig gegenüber dem Hauptzweig ändert; None, wenn git es nicht sagen kann. Ruft git auf,
    also außerhalb einer Transaktion."""
    ergebnis = []
    for baum in baeume:
        passende = [r for r in regeln if r["produkt"] == baum["produkt"]]
        if not passende:
            continue
        dateien = integration.geaenderte_dateien(baum)
        for regel in passende:
            treffer = None if dateien is None else [d for d in dateien if _trifft(d, regel["pfade"])]
            if treffer is None or treffer:
                ergebnis.append((regel, treffer))
    return ergebnis


def vor_bericht(story, baeume):
    """Für `bericht_abgeben`, vor der Transaktion: (geltende Regeln, berührte Regeln)."""
    with kern.lesen() as db:
        regeln = geltende(db, story)
    return regeln, beruehrt(regeln, baeume)


def tor_bericht(db, eintrag, vorab, m):
    """Für `bericht_abgeben`, in der Transaktion ohne git: Verweigert `story_geaendert`, wenn jetzt andere Regeln gelten als vor der Transaktion, und
    `invariante_verletzt`; `aenderungen_unbekannt`, wenn git für eine Pfadregel keine Auskunft gibt (kein dauerhaftes Kriterium auf Verdacht). Danach
    bekommt die Story je berührter Pfadregel ihr Kriterium, wenn es fehlt. Liefert die Schlüssel der neuen Kriterien, ohne Nachweis (`nachweisen`)."""
    import backlog  # backlog importiert dieses Modul
    regeln, betroffen = vorab
    if geltende(db, eintrag["id"]) != regeln:
        raise kern.Verweigert("story_geaendert")
    verletzt = [{"invariante": r["id"], "eintrag": r["eintrag"], "produkt": r["produkt"],
                 "dateien": ["unbekannt"] if d is None else d[:fachreview.DATEIEN_MAX]} for r, d in betroffen if r["art"] == "pfad_gesperrt"]
    if verletzt:
        raise kern.Verweigert("invariante_verletzt", verletzt=verletzt, ersatz="Nimm die Änderung an diesen Dateien zurück und berichte neu, oder gib die Story "
                                                                              "mit `zurueckgeben` und Grund zurück.")
    unbekannt = sorted({r["produkt"] for r, d in betroffen if d is None})
    if unbekannt:
        raise kern.Verweigert("aenderungen_unbekannt", produkte=unbekannt, ersatz="git nennt die Änderungen gerade nicht. Berichte neu, oder gib die Story mit "
                                                                                 "`zurueckgeben` und Grund zurück.")
    neu = []
    for regel, _ in betroffen:
        schluessel = SCHLUESSEL + regel["id"]
        if regel["art"] != "pfad_pruefung":
            continue
        alt = backlog._kriterium_aktuell(db, eintrag["id"], schluessel)
        if alt is not None and alt["gesetzt_von"] != VON:  # `kriterium_setzen` lässt den Schlüssel nicht zu; nie ein fremdes Kriterium ersetzen
            raise kern.Verweigert("kriterium_schluessel_belegt", schluessel=schluessel)
        if alt is not None:
            continue
        # Kennt das Modell die Prüfung nicht mehr, verweigert das Einfügen und damit der Bericht.
        backlog._kriterium_einfuegen(db, eintrag["id"], schluessel, f"Pfadregel {regel['id']} von {regel['eintrag']}: {regel['pruefung']} besteht.",
                                     regel["pruefart"], VON, "story", regel["pruefung"], m)
        neu.append(schluessel)
    return neu


def nachweisen(db, story, neu):
    """Nach allem, was den Bericht noch verweigern kann: Die Kettenzeile steht sofort in der Datei und geht nicht mit der Transaktion zurück."""
    if neu:
        kern.nachweis("invarianten.pfadregeln_wirken", {"story": story, "kriterien": neu}, db=db)


@kern.werkzeug(
    "S-536: Invariante oder Pfadregel an ein Ziel oder Feature setzen. Sie gilt dort und an jedem Feature und jeder Story darunter (`lesen`, invarianten). Rechte wie "
    "`kriterium_setzen`: Ziel nur Stab im Entwurf, Feature nur E-PO der Einheit, solange seine Kriterien offen sind. art pfad_gesperrt: Keine Story darunter ändert "
    "im `produkt` eine Datei, die ein Muster in `pfade` trifft (sonst invariante_verletzt beim fertigen Bericht). art pfad_pruefung: Ändert eine Story so eine Datei, "
    "bekommt sie mit dem fertigen Bericht das Kriterium mit `pruefart` (test, linter, schema, fachreview) und `pruefung`. Muster relativ zum Produkt, `x/` heißt "
    "alles darunter. Ändern, abwählen oder löschen geht nicht."
)
@detail.ohne_zitat
def invariante_setzen(eintrag_id: str, art: str, produkt: str, pfade: list, grund: str, pruefart: str = "", pruefung: str = ""):
    import backlog  # backlog importiert dieses Modul
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        eintrag = backlog._eintrag(db, eintrag_id)
        ebene = eintrag["ebene"]
        if ebene not in ("ziel", "feature"):
            raise kern.Verweigert("invariante_nur_ziel_oder_feature", ebene=ebene)
        if not ((ebene == "ziel" and kern.ist_stab(wer["id"])) or (ebene == "feature" and kern.einheit_des_po(wer["id"], m) == eintrag["einheit"])):
            raise kern.Verweigert("kriterien_nur_po")
        if not (eintrag["status"] == "entwurf" or (ebene == "feature" and eintrag["status"] == "bereit" and planung.kriterien_offen(db, eintrag))):
            raise kern.Verweigert("kriterien_gesperrt", status=eintrag["status"])
        if ebene == "ziel" and backlog._in_freigabe(db, eintrag_id):
            raise kern.Verweigert("ziel_liegt_zur_freigabe")
        planung.aenderung_pruefen(db, eintrag)
        kern.pflicht(grund=grund)
        if art not in ARTEN:
            raise kern.Verweigert("invariante_art_ungueltig", erlaubt=list(ARTEN))
        if not isinstance(produkt, str) or not prueflauf.NAME.fullmatch(produkt) or not (kern.home() / "produkte" / produkt).is_dir():
            raise kern.Verweigert("produkt_unbekannt")
        pfade = muster_pruefen(pfade)
        if art == "pfad_gesperrt":
            if pruefart or pruefung:
                raise kern.Verweigert("pruefung_nur_pfadregel")
        else:
            if pruefart not in backlog.VERERBT:
                raise kern.Verweigert("pruefart_ungueltig", erlaubt=list(backlog.VERERBT))
            pruefung = backlog._kriterium_pruefen("pfad", grund, pruefart, pruefung, m)[0]
            if pruefart == "fachreview" and fachreview.regeln(m)[pruefung]["produkt"] != produkt:  # sonst verlangte der Auftrag einen anderen Arbeitsbaum
                raise kern.Verweigert("pruefung_anderes_produkt", pruefung=pruefung)
        roh = json.dumps(pfade, ensure_ascii=False)
        if db.execute("SELECT 1 FROM invarianten WHERE eintrag = ? AND art = ? AND produkt = ? AND pfade = ? AND pruefart = ? AND pruefung = ?",
                      (eintrag_id, art, produkt, roh, pruefart, pruefung)).fetchone():
            raise kern.Verweigert("duplikat")
        kennung = kern.neue_id(db, "IV")
        db.execute("INSERT INTO invarianten (id, eintrag, art, produkt, pfade, pruefart, pruefung, grund, von, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (kennung, eintrag_id, art, produkt, roh, pruefart, pruefung, grund, wer["id"], kern.jetzt_iso()))
        planung.geaendert(db, eintrag)
        kern.nachweis("invarianten.invariante_setzen", {"id": kennung, "eintrag": eintrag_id, "art": art, "produkt": produkt, "pfade": pfade,
                                                        **({"pruefart": pruefart, "pruefung": pruefung} if pruefung else {}),
                                                        "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, db=db)
    return {"id": kennung, "eintrag": eintrag_id, "art": art, "pfade": pfade}


WERKZEUGE = [invariante_setzen]
