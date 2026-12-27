"""S-541 (G-43, T-56; Z-39 B-k7): Prüflauf eines Zielentwurfs in P1, Stub-Ebene.

Vor jedem Prüflauf baut die Plattform das Kontextpaket mit einer festen Abfrage (`kontextpaket`) und rechnet seinen sha256. Ohne Paket, mit einem fehlenden Teil
oder mit einem anderen Hash geht nichts an den Prüfer (`uebergeben`). Das Paket trägt keine Uhrzeit und keine Kennung des Laufs: Derselbe Stand gibt denselben Hash.
Der Hash des letzten Laufs steht im Zielantrag (`antrag_ergaenzen`); ist das Ziel danach geändert, verweigert der Antrag.

Dieses Modul ruft kein Modell auf: Zugelassen ist nur der Prüfer aus `zielpruefung.json` (Stub). Ein Ziel ohne Prüflauf geht den Weg wie bisher.
Nicht im Paket, weil die Datenbank sie nicht kennt: Learnings mit den Kennungen R-, RP- und ST- außerhalb der Maßnahmen. Offene Einwände (BF-), Retros (T-) und
Learnings übernimmt das Paket aus dem Firmenwissen von G-49 (`firmenwissen.paket`, zum Stand des Prüflaufs) samt dessen Zählung der Ausnahmen, gleicht es mit dem
gespeicherten Paket des Erstellers ab (`abgleich_g49`) und wendet dessen Ausnahmen auf jede Zeile an (`_ausnahmen_g49`).
Eine Einheit hat ein Ziel nur über seine Features. Ein neues Ziel hat keine, dann greift nur „gleiche Kennungen“; „gleiche Einheit“ greift bei einem Ziel, das nach
einem Impuls wieder Entwurf ist und seine Features behalten hat. Den Prüflauf stößt der Takt an (`zielphase.pruefen_und_vorlegen`, nur bei eingeschalteter Zielphase), mit dem Stub dieses Moduls.
S-542 (G-44, T-57): Der Prüfer ist nie der Ersteller (`pruefer_pruefen`, vor jedem Lauf und noch einmal beim Antrag). Er bekommt einen festen Auftrag mit
Checkliste. Ein Befund zählt nur mit Regel-ID und Schwere, sonst ist er ein Hinweis; eine Rückfrage besteht nur aus Feldern (Frage, Optionen, Bezug).
Einen Prüflauf führt nur ein Plattformprozess, und geprüft wird nur von einer Kennung der Prüfzelle (Kettenglied K5, Annahme): Der Ersteller startet den Lauf
nicht selbst und bestimmt keinen beliebigen Agenten. Offen: `pruefer` ist hier eine Funktion im selben Prozess, kein Lauf des Prüfers. Dass wirklich die genannte
Kennung prüft und dass ihr Modell ein anderes ist als das des Erstellers, belegt erst ein echter Prüferlauf über den Launcher.
S-547 (G-42): Vor jedem Lauf prüft `zielfilter.tor` den Zieltext und vor dem Prüfer `zielfilter.pruefen` das ganze Paket; ein Text mit Sicherheitsbefund erreicht ihn nie.
Checked by: tests/test_p1_probefirma.py."""
import copy
import json
import re
from pathlib import Path

import firmenwissen as g49  # S-515; als g49, weil `firmenwissen` hier die feste Abfrage ist
import kern
import planung
import zielfilter

DATEI = Path(__file__).with_name("zielpruefung.json")
VERSION = 1
PRUEFER = "stub"
KONTEXT_TEILE = ("aehnliche_ziele", "ergebnisse", "learnings", "laufende_ziele", "laufende_planungen", "budget_ist", "offene_punkte", "retros")
G49_TEILE = ("learnings", "offene_punkte", "retros")  # aus `firmenwissen.paket`: dieselbe Abfrage und dieselben Regeln wie das Paket des Erstellers
ZIEL_FELDER = ("was", "fuer_wen", "wozu", "konsequenz", "qualitaet")
KRITERIUM_FELDER = ("schluessel", "version", "messbar", "pruefart", "pruefung", "misst", "ort", "stufe", "messung")
ERGEBNIS_FELDER = {"ziel", "kontext_sha256", "befunde", "rueckfragen"}
CHECKLISTE = ("P1-WIDERSPRUCH", "P1-BUDGET", "P1-UEBERSCHNEIDUNG", "P1-LEARNING", "P1-MESSBARKEIT")  # keine Änderung der Daten lässt eine Regel weg
SCHWEREN = ("hoch", "mittel")
BEFUND_FELDER = {"regel", "schwere", "kennung", "text"}
RUECKFRAGE_FELDER = {"frage", "optionen", "bezug"}
KENNUNG = re.compile(r"\b[A-Z]{1,3}-?[0-9]+\b")


def regeln():
    """Die Daten des Prüflaufs; weichen sie von den festen Werten ab, verweigert `zielpruefung_daten_ungueltig`."""
    try:
        daten = json.loads(DATEI.read_text(encoding="utf-8"))
        gueltig = daten["version"] == VERSION and daten["pruefer"] == PRUEFER and tuple(daten["kontext_teile"]) == KONTEXT_TEILE
        gueltig = gueltig and tuple(r["regel"] for r in daten["checkliste"]) == CHECKLISTE and tuple(daten["schweren"]) == SCHWEREN
        gueltig = gueltig and all(isinstance(r["frage"], str) and r["frage"].strip() for r in daten["checkliste"])
    except (OSError, ValueError, KeyError, TypeError):
        gueltig = False
    if not gueltig:
        raise kern.Verweigert("zielpruefung_daten_ungueltig")
    return daten


def sha256(daten):
    return planung._sha256_kanonisch(daten)


def kriterium_felder(k):
    """Die Felder eines Kriteriums im Stand des Ziels. S-498, S-632: Messzeitpunkt und werte_von nur, wenn gesetzt; ohne sie bleibt jeder frühere Stand und Hash gleich."""
    return (*KRITERIUM_FELDER, *(f for f in ("messzeitpunkt", "werte_von") if k.get(f)))


def ziel_stand(db, ziel):
    """Felder und gültige Kriterien des Ziels: der Stand, auf den sich Paket, Vorlage und Antrag beziehen."""
    import backlog  # spät: backlog lädt über planung und freigabe viele Module
    eintrag = backlog._eintrag(db, ziel)
    return {"id": ziel, **{feld: eintrag[feld] for feld in ZIEL_FELDER},
            "kriterien": [{feld: k[feld] for feld in kriterium_felder(k)} for k in backlog._kriterien_aktuell(db, ziel)]}


def _kennungen(stand):
    texte = [stand["id"], *(stand[f] for f in ZIEL_FELDER), *(k["messbar"] for k in stand["kriterien"])]
    return {k for text in texte for k in KENNUNG.findall(text)}


def _einheiten(db, ziel):
    return {z["einheit"] for z in db.execute(f"SELECT einheit FROM eintraege WHERE einheit != '' AND id IN ({kern.NACHFAHREN_SQL})", (ziel,))}


def _platzhalter(werte):
    return ", ".join("?" for _ in werte)


def firmenwissen(db, stand, g49_jetzt=None):
    """Die feste Abfrage (P1.4): ähnliche Ziele (gleiche Einheit oder gleiche Kennungen), deren Ergebnisse und Messwerte, laufende Ziele und Planungen, Budget
    und Ist je ähnlichem und laufendem Ziel. Nur Daten der Plattform; Notizen, Belege und Gründe gehören nicht dazu. Learnings, offene Einwände und Retros
    (`G49_TEILE`) kommen aus dem Firmenwissen von G-49 (`firmenwissen.paket`) zum jetzigen Stand, mit dessen Filter `alle_lehren` und dessen Ausnahmen.
    `g49_jetzt`: dieses Paket, wenn der Aufrufer es schon gerechnet hat."""
    eigene_kennungen, eigene_einheiten = _kennungen(stand), _einheiten(db, stand["id"])
    alle = kern.zeilen(db.execute("SELECT id, was, wozu, status FROM eintraege WHERE ebene = 'ziel' AND id != ? ORDER BY id", (stand["id"],)))
    aehnlich = []
    for z in alle:
        einheit = sorted(eigene_einheiten & _einheiten(db, z["id"]))
        kennungen = sorted(eigene_kennungen & _kennungen(ziel_stand(db, z["id"])))
        if einheit or kennungen:
            aehnlich.append({**z, "gleiche_einheiten": einheit, "gleiche_kennungen": kennungen})
    laufend = [z for z in alle if z["status"] not in ("entwurf", *planung.ENDE)]
    ergebnisse = []
    for z in aehnlich:
        ergebnisse += kern.zeilen(db.execute(
            f"SELECT eintrag, schluessel, version, status, wert, soll, quelle FROM kriterium_ergebnisse WHERE eintrag = ? OR eintrag IN ({kern.NACHFAHREN_SQL}) "
            "ORDER BY eintrag, schluessel, version, rowid", (z["id"], z["id"])))
    nummern = sorted({z["id"] for z in (*aehnlich, *laufend)} | {stand["id"]})
    budget = kern.zeilen(db.execute(
        f"SELECT ziel, planung, topf, betrag_eur FROM ziel_budgets WHERE ziel IN ({_platzhalter(nummern)}) ORDER BY ziel, planung, topf", nummern))
    ist = [{"ziel": z["ziel"], "topf": z["topf"], "ist_usd": round(z["ist"], 6)} for z in db.execute(
        f"SELECT ziel, topf, SUM(kosten_usd) AS ist FROM buchungen WHERE ziel IN ({_platzhalter(nummern)}) GROUP BY ziel, topf ORDER BY ziel, topf", nummern)]
    bereiche = (g49_jetzt if g49_jetzt is not None else g49.paket(db, stand["id"]))["bereiche"]
    return {"aehnliche_ziele": aehnlich, "ergebnisse": ergebnisse,
            "laufende_ziele": laufend,
            "laufende_planungen": kern.zeilen(db.execute("SELECT id, status, etappen, aktive_etappe FROM planungen WHERE status NOT IN ('abgeschlossen', 'verworfen') ORDER BY id")),
            "budget_ist": {"budget": budget, "ist": ist}, **{teil: bereiche[teil] for teil in G49_TEILE}}


def _ausnahmen_g49(wissen):
    """(Firmenwissen ohne die Zeilen, die G-49 ausnimmt (`firmenwissen.sauber`: Secret, Pfad, Mailadresse, lokale Ablage), {Teil: Anzahl}). Wie `zielfilter.saeubern`
    nur für die Teile, die Listen von Zeilen sind; `budget_ist` trägt nur Kennungen, Töpfe und Beträge."""
    sauber, ausgenommen = {}, {}
    for teil, inhalt in wissen.items():
        sauber[teil] = [zeile for zeile in inhalt if g49.sauber(zeile)] if isinstance(inhalt, list) else inhalt
        if isinstance(inhalt, list) and len(sauber[teil]) < len(inhalt):
            ausgenommen[teil] = len(inhalt) - len(sauber[teil])
    return sauber, ausgenommen


def kontextpaket(db, ziel):
    """Das Kontextpaket zu diesem Zielentwurf: {ziel, firmenwissen, abgleich_g49}, mit `ausgenommen`, wenn Zeilen wegen der Ausnahmen von G-49 oder eines
    Sicherheitsbefunds fehlen (S-547); was G-49 in den `G49_TEILE` schon ausgenommen hat, zählt mit. `abgleich_g49`: der Hash des gespeicherten Pakets, das der
    Ersteller liest (`firmenwissen.paket_lesen`, Hash nachgerechnet), und die `G49_TEILE`, in denen der Stand des Prüflaufs davon abweicht. Der Hash des
    Kontextpakets bindet beides. Ohne gespeichertes oder bei verändertem Paket verweigert es (`p1_ohne_firmenwissen`, `firmenwissen_veraendert`)."""
    stand = ziel_stand(db, ziel)
    gespeichert, g49_sha256 = g49.paket_lesen(db, ziel)
    jetzt = g49.paket(db, ziel)
    wissen, ausgenommen = _ausnahmen_g49(firmenwissen(db, stand, jetzt))
    for teil in G49_TEILE:
        if jetzt["ausgenommen"].get(teil):
            ausgenommen[teil] = ausgenommen.get(teil, 0) + jetzt["ausgenommen"][teil]
    wissen, gefiltert = zielfilter.saeubern(wissen)
    for teil, anzahl in gefiltert.items():
        ausgenommen[teil] = ausgenommen.get(teil, 0) + anzahl
    abgleich = {"sha256": g49_sha256, "abweichend": [teil for teil in G49_TEILE if jetzt["bereiche"][teil] != gespeichert["bereiche"].get(teil)]}
    return {"ziel": stand, "firmenwissen": wissen, "abgleich_g49": abgleich, **({"ausgenommen": ausgenommen} if ausgenommen else {})}


def uebergeben(pruefer, auftrag):
    """T-56: die einzige Stelle, an der ein Auftrag den Prüfer erreicht. Ohne vollständiges Kontextpaket und passenden Hash verweigert sie vorher. Der Prüfer
    bekommt eine Kopie und ändert weder das Paket noch den Auftrag."""
    paket = auftrag.get("kontext")
    wissen = paket.get("firmenwissen") if isinstance(paket, dict) else None
    if not isinstance(wissen, dict) or set(wissen) != set(KONTEXT_TEILE) or any(wissen[t] is None for t in KONTEXT_TEILE):
        raise kern.Verweigert("zielpruefung_kontext_fehlt")
    if auftrag.get("kontext_sha256") != sha256(paket):
        raise kern.Verweigert("zielpruefung_kontext_hash")
    zielfilter.pruefen(paket)  # S-547, T-07
    return pruefer(copy.deepcopy(auftrag))


def _ergebnis_pruefen(ergebnis, auftrag):
    """Genau die Felder, und das Ergebnis nennt Ziel und Paket, auf die es antwortet."""
    if not isinstance(ergebnis, dict) or set(ergebnis) != ERGEBNIS_FELDER:
        raise kern.Verweigert("zielpruefung_ergebnis_ungueltig", erwartet=sorted(ERGEBNIS_FELDER))
    for feld in ("ziel", "kontext_sha256"):
        if ergebnis[feld] != auftrag[feld]:
            raise kern.Verweigert("zielpruefung_fremdes_paket", feld=feld)
    if not all(isinstance(ergebnis[f], list) for f in ("befunde", "rueckfragen")):
        raise kern.Verweigert("zielpruefung_ergebnis_ungueltig", erwartet="befunde und rueckfragen als Liste")
    befunde, hinweise = [], []
    for b in ergebnis["befunde"]:
        if not isinstance(b, dict) or not set(b) <= BEFUND_FELDER or not all(isinstance(w, str) for w in b.values()) or not b.get("text", "").strip():
            raise kern.Verweigert("zielpruefung_befund_ungueltig", erlaubt=sorted(BEFUND_FELDER))
        if not b.get("regel", "").strip():
            hinweise.append(b)  # ohne Regel-ID: ein Hinweis, der nichts sperrt
            continue
        if b["regel"] not in CHECKLISTE or b.get("schwere") not in SCHWEREN or not b.get("kennung", "").strip():
            raise kern.Verweigert("zielpruefung_befund_ungueltig", regeln=list(CHECKLISTE), schweren=list(SCHWEREN))
        befunde.append(b)
    for r in ergebnis["rueckfragen"]:
        if (not isinstance(r, dict) or set(r) != RUECKFRAGE_FELDER or not _text(r["frage"]) or not _text(r["bezug"]) or not isinstance(r["optionen"], list)
                or len(r["optionen"]) < 2 or not all(_text(o) for o in r["optionen"]) or len(set(r["optionen"])) != len(r["optionen"])):
            raise kern.Verweigert("zielpruefung_rueckfrage_ungueltig", erwartet=sorted(RUECKFRAGE_FELDER))
    return {**ergebnis, "befunde": befunde, "hinweise": hinweise}


def _text(wert):
    return isinstance(wert, str) and bool(wert.strip())


def _person(wert):
    return str(wert or "").strip().removeprefix("mensch:").casefold()


def ersteller(db, ziel):
    """Alle, von denen der Zieltext stammt: wer das Ziel angelegt, ein Kriterium gesetzt (jede Fassung) oder ein Feld geändert hat."""
    namen = [z[0] for z in db.execute("SELECT ersteller FROM eintraege WHERE id = ? UNION SELECT gesetzt_von FROM kriterien WHERE eintrag = ? "
                                      "UNION SELECT von FROM eintrag_aenderungen WHERE eintrag = ?", (ziel, ziel, ziel))]
    return {_person(n) for n in namen}


def pruefer_pruefen(db, ziel, kennung, m=None):
    """T-57: Der Prüfer ist ein Agent des Modells, keiner der Ersteller und aus der Prüfzelle. Ist ein Ersteller nicht bekannt, lässt sich das nicht ausschließen: verweigert."""
    agenten = (m or kern.modell())["agents"]
    if not _text(kennung) or kennung not in agenten or agenten[kennung].get("status") == "archiviert":
        raise kern.Verweigert("zielpruefung_pruefer_unbekannt", pruefer=str(kennung)[:64])
    von = ersteller(db, ziel)
    if not von or "" in von:
        raise kern.Verweigert("zielpruefung_ersteller_unbekannt", ziel=ziel)
    if _person(kennung) in von:
        raise kern.Verweigert("zielpruefung_pruefer_ist_ersteller", pruefer=kennung)
    if not kern.ist_pruefzelle(agenten[kennung]):
        raise kern.Verweigert("zielpruefung_pruefer_rolle", pruefer=kennung)


def _plattformlauf():
    """Ein Baustein der Plattform führt den Prüflauf, nie ein Agent, ein Mensch oder die CLI: Wer das Ziel schreibt, reicht keinen Prüfer herein."""
    k = kern.kontext()
    if k["art_akteur"] != "plattform" or k["agent"] == "cli":
        raise kern.Verweigert("zielpruefung_nur_plattform")


def stub(auftrag):
    """Der Prüfer der Plattform, solange nur der Stub zugelassen ist: Er ruft kein Modell und behauptet keine Prüfung. Je Regel der Checkliste steht ein Befund der
    Schwere hoch, den der Gründer zu „passend“ einzeln begründen muss. So bleibt keine Frage ungeprüft und unbemerkt."""
    return {"ziel": auftrag["ziel"], "kontext_sha256": auftrag["kontext_sha256"], "rueckfragen": [],
            "befunde": [{"regel": r["regel"], "schwere": SCHWEREN[0], "kennung": auftrag["ziel"], "text": f"Nicht geprüft (Stub, kein Modell): {r['frage']}"}
                        for r in auftrag["checkliste"]]}


def pruefer_waehlen(db, ziel, m):
    """Die Kennung der Prüfzelle, unter der der Takt den Stub führt: die erste zulässige in fester Reihenfolge. Ohne eine zulässige kein Prüflauf."""
    for kennung in sorted(m["agents"]):
        try:
            pruefer_pruefen(db, ziel, kennung, m)
        except kern.Verweigert as e:
            if e.grund not in ("zielpruefung_pruefer_unbekannt", "zielpruefung_pruefer_ist_ersteller", "zielpruefung_pruefer_rolle"):
                raise
        else:
            return kennung
    raise kern.Verweigert("zielpruefung_pruefer_fehlt", ziel=ziel)


def pruefen_lassen(db, ziel, pruefer, art, kennung):
    """Ein Prüflauf in der offenen Transaktion. `pruefer` ist der Stub, `kennung` seine Identität. Liefert {id, kontext_sha256, ergebnis}."""
    _plattformlauf()
    daten = regeln()
    if art != daten["pruefer"]:
        raise kern.Verweigert("zielpruefung_art_unzulaessig", art=str(art)[:64])
    eintrag = db.execute("SELECT ebene, status FROM eintraege WHERE id = ?", (ziel,)).fetchone()
    if eintrag is None or eintrag["ebene"] != "ziel":
        raise kern.Verweigert("kein_ziel")
    if eintrag["status"] != "entwurf":
        raise kern.Verweigert("status_falsch", status=eintrag["status"])
    pruefer_pruefen(db, ziel, kennung)
    zielfilter.tor(db, ziel)  # S-547: vor dem Paket und vor dem Prüfer
    paket = kontextpaket(db, ziel)
    auftrag = {"ziel": ziel, "checkliste": daten["checkliste"], "schweren": daten["schweren"], "kontext": paket, "kontext_sha256": sha256(paket)}
    ergebnis = _ergebnis_pruefen(uebergeben(pruefer, auftrag), auftrag)
    lauf = kern.neue_id(db, "ZP")
    db.execute("INSERT INTO ziel_prueflaeufe (id, ziel, pruefer, kontext, kontext_sha256, ergebnis, ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
               (lauf, ziel, kennung, json.dumps(paket, ensure_ascii=False, sort_keys=True), auftrag["kontext_sha256"],
                json.dumps(ergebnis, ensure_ascii=False, sort_keys=True), kern.jetzt_iso()))
    kern.nachweis("zielpruefung.pruefen_lassen", {"id": lauf, "ziel": ziel, "pruefer": kennung, "kontext_sha256": auftrag["kontext_sha256"],
                                                  "befunde": len(ergebnis["befunde"]), "rueckfragen": len(ergebnis["rueckfragen"])}, db=db)
    return {"id": lauf, "kontext_sha256": auftrag["kontext_sha256"], "ergebnis": ergebnis}


def ziel_status(db, ziel):
    zeile = db.execute("SELECT status FROM eintraege WHERE id = ?", (ziel,)).fetchone()
    return zeile["status"] if zeile is not None else ""


def letzter_lauf(db, ziel):
    return db.execute("SELECT * FROM ziel_prueflaeufe WHERE ziel = ? ORDER BY rowid DESC LIMIT 1", (ziel,)).fetchone()


def kontext_gueltig(db, lauf):
    """Der gespeicherte Paketinhalt passt zu seinem Hash, und das Ziel ist seit dem Lauf unverändert; sonst verweigert."""
    paket = json.loads(lauf["kontext"])
    if sha256(paket) != lauf["kontext_sha256"]:
        raise kern.Verweigert("zielpruefung_kontext_hash", lauf=lauf["id"])
    if paket["ziel"] != ziel_stand(db, lauf["ziel"]):
        raise kern.Verweigert("zielpruefung_veraltet", lauf=lauf["id"], ersatz="Nach der Änderung des Ziels einen neuen Prüflauf anfordern.")
    pruefer_pruefen(db, lauf["ziel"], lauf["pruefer"])  # wer nach dem Lauf am Ziel mitgeschrieben hat, war kein unabhängiger Prüfer
    return lauf["kontext_sha256"]


# Felder im Gegenstand eines Zielantrags, die nur die Plattform setzt.
ANTRAG_FELDER = ("kontext_sha256",)


def antrag_ergaenzen(db, gegenstand):
    """Der Gegenstand eines Zielantrags mit dem Hash des Kontextpakets aus dem letzten Prüflauf. Ohne Prüflauf unverändert. Ein mitgegebener Wert, den die
    Plattform nicht selbst rechnet, wird verweigert."""
    lauf = letzter_lauf(db, gegenstand.get("eintrag"))
    gerechnet = {} if lauf is None else {"kontext_sha256": kontext_gueltig(db, lauf)}
    for feld in ANTRAG_FELDER:
        if feld in gegenstand and gegenstand[feld] != gerechnet.get(feld):
            raise kern.Verweigert("zielantrag_hash_abweichung", feld=feld)
    return {**gegenstand, **gerechnet}
