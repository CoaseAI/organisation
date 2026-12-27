"""`./firma kette <Z-n oder S-n>`: lesende Sicht auf die Nachweiskette je Ziel oder Story (F-63, S-165). Schreibt nichts, auch keinen Nachweis-Eintrag.
Bei einem Ziel steht am Ende die Zählung des Durchlaufs ab der Planfreigabe (S-480, `pruefermodus`), bei einem Ziel mit Zielvorgang davor die der P1 (S-556).
Je Eintrag: wer, was, wann und wie (Grundlage), aus `nachweis.auskunft`, in zeitlicher Folge (seq aufsteigend)."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import aussen
import backlog
import ergebnisse
import fachreview
import integration
import invarianten
import kern
import nachweis
import pruefermodus
import zielblick

KENNUNG = re.compile(r"[ZS]-[0-9]+")
# Die Regel steht in jeder Ausgabe (Kriterium k4_kette).
ZUORDNUNG = ("Zuordnung: Ein Eintrag gehört zur Kennung, wenn ein Feld in `daten` (Text oder Liste von Texten) genau diese Kennung trägt, oder wenn `wie.lauf` "
             "(bei Fassung 1 `run`) einen Lauf nennt, dessen `laeufe.story` diese Kennung hat. Bei einem Ziel zählen das Ziel, alle Nachfahren und `laeufe.ziel`.")


def kennungen(db, kennung):
    """Menge der Kennungen, die zu `kennung` gehören: bei S-n nur sie, bei Z-n das Ziel und alle Nachfahren."""
    if kennung.startswith("S-"):
        return {kennung}
    return {kennung, *(z["id"] for z in db.execute(kern.NACHFAHREN_SQL, (kennung,)))}


def laeufe_zu(db, ids):
    """Läufe, deren Story (oder bei einem Ziel das Ziel) in `ids` steht."""
    marken = ",".join("?" * len(ids))
    liste = sorted(ids)
    return {z["run"] for z in db.execute(f"SELECT run FROM laeufe WHERE story IN ({marken}) OR ziel IN ({marken})", liste + liste)}


def _in_daten(daten, ids):
    for wert in daten.values():
        if isinstance(wert, str) and wert in ids:
            return True
        if isinstance(wert, list) and any(isinstance(w, str) and w in ids for w in wert):
            return True
    return False


def _lauf(eintrag):
    wie = eintrag.get("wie") if isinstance(eintrag.get("wie"), dict) else {}
    return str(wie.get("lauf") or eintrag.get("run") or "")


def zuordnen(eintraege, ids, laeufe):
    """Die Einträge der Kette, die zu `ids` gehören, nach seq aufsteigend (Regel: `ZUORDNUNG`)."""
    treffer = [e for e in eintraege if _in_daten(nachweis._daten(e), ids) or (_lauf(e) and _lauf(e) in laeufe)]
    return sorted(treffer, key=lambda e: nachweis._seq(e))


def zeile(antwort):
    """Eine Textzeile: seq, wann, wer (für wen), was, wie."""
    wer, fuer, was, wie = antwort["wer"], antwort["fuer_wen"], antwort["was"], antwort["wie"]
    grundlage = ", ".join(f"{k} {wie[k]}" for k in ("prozess", "werkzeug", "befehl", "lauf", "sitzung", "beleg") if wie.get(k))
    return (f"{antwort['seq']} | {antwort['wann']} | wer {wer['identitaet']} ({wer['art_akteur']}) für {fuer['identitaet']} | "
            f"was {was['art']} {was['ergebnis']} {was['gegenstand']} | wie {grundlage}")


def _berichtete(db, story, produkt, commit):
    """S-482: der berichtete Stand und die früheren, aus denen er nur durch Einarbeitungen entstand (`integration.kette`). Eine Einarbeitung vor dem Bericht
    (S-705) endet die Folge: Ihr Ausgang war nie ein berichteter Stand. Ebenso, wenn der Bericht fehlt."""
    commits = integration.kette(db, story, produkt, commit)
    bericht = db.execute("SELECT r.ts FROM berichtsstaende b JOIN berichte r ON r.id = b.bericht WHERE b.story = ? AND b.runde = ? AND b.produkt = ?",
                         (story["id"], story["runde"], produkt)).fetchone()
    for nummer, (nach, von) in enumerate(zip(commits, commits[1:]), 1):
        zeit = db.execute("SELECT MAX(zeit) FROM einarbeitungen WHERE story = ? AND runde = ? AND produkt = ? AND von_commit = ? AND nach_commit = ?",
                          (story["id"], story["runde"], produkt, von, nach)).fetchone()[0]
        if bericht is None or zeit < bericht["ts"]:
            return commits[:nummer]
    return commits


def _vererbt_unbelegt(db, ziel):
    """S-482: Die Muss-Kriterien des Ziels mit vererbter Prüfart, deren Messung nicht an jeder abgenommenen Story darunter belegt ist: in der Runde der Abnahme
    der jüngste Prüflauf je Produkt grün und ohne ein Produkt, das fehlt; bei fachreview das Review `ok` im Produkt der Regel, denn nur dort entsteht eines
    (`fachreview.belegt`). Jeweils am berichteten Stand oder an einem früheren, aus dem er nur durch Einarbeitungen der Plattform nach dem Bericht entstand. Ein ausdrückliches `nicht_erfuellt` am Ziel gilt immer als nicht belegt. Strenger als die
    Zielabnahme, die sie nicht ansieht."""
    m = kern.modell()
    stories = db.execute(f"SELECT id, runde FROM eintraege WHERE ebene = 'story' AND status = 'abgenommen' AND id IN ({kern.NACHFAHREN_SQL})", (ziel,)).fetchall()

    def am_stand(story, zeilen):
        erlaubt = {p: _berichtete(db, story, p, c) for p, c in integration.berichtet(db, story).items()}
        return all(z["commit_hash"] in erlaubt.get(z["produkt"], ()) for z in zeilen.values())

    def alle_produkte(story, k, je):
        staende = set(integration.berichtet(db, story))
        produkt = invarianten.regel_produkt(db, k)  # wie `prueflauf._paare`
        return ({produkt} if produkt in staende else staende) <= set(je)

    def belegt(story, muss):
        if muss["pruefart"] == "fachreview":
            return fachreview.belegt(db, story, muss["pruefung"], m)
        eigene = [k for k in backlog._kriterien_aktuell(db, story["id"]) if (k["pruefart"], k["pruefung"]) == (muss["pruefart"], muss["pruefung"])]
        laeufe = [{z["produkt"]: z for z in db.execute(
            "SELECT produkt, ergebnis, commit_hash FROM prueflaeufe WHERE story = ? AND runde = ? AND kriterium = ? AND version = ? ORDER BY rowid",
            (story["id"], story["runde"], k["schluessel"], k["version"]))} for k in eigene]
        return bool(laeufe) and all(je and all(z["ergebnis"] == "gruen" for z in je.values()) and am_stand(story, je) and alle_produkte(story, k, je)
                                    for k, je in zip(eigene, laeufe))

    ausdruecklich = ergebnisse.ergebnisse_aktuell(db, ziel)

    return [f"{ziel}:{k['schluessel']}" for k in backlog._kriterien_aktuell(db, ziel) if k["pruefart"] in backlog.VERERBT
            and (k["stufe"] or "") in zielblick.MUSS and (ausdruecklich[k["schluessel"]]["status"] == "nicht_erfuellt" or not (stories and all(belegt(s, k) for s in stories)))]


def endzustand(db, ziel):
    """S-482 (SV-25): der Endzustand „bereit zur Zielabnahme“, nur lesend: alle Muss mit Messung erfüllt, am Ziel
    `erfuellt` (`backlog._muss_offen`, wie `backlog.ziel_abnehmen_mensch`) oder, bei vererbter Prüfart, an jeder abgenommenen Story belegt (`_vererbt_unbelegt`), kein Eintrag unter dem Ziel offen, mindestens ein Kind abgenommen,
    kein Außenschritt am Ziel oder darunter offen (auch kein go an einer Story), kein Einwand und kein Kriterienantrag am Ziel. Wie die Zielabnahme
    (S-533, `aussen.haelt_zielabnahme`) zählt ein offener Messschritt zu einem Soll am Ziel nicht. `antraege_offen` steht nur bei einem Antrag. None ohne dieses Ziel. Die Abnahme selbst gehört nicht dazu."""
    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ? AND ebene = 'ziel'", (ziel,)).fetchone()
    if eintrag is None:
        return None
    unten = [dict(z) for z in db.execute(f"SELECT id, parent, status FROM eintraege WHERE id IN ({kern.NACHFAHREN_SQL}) ORDER BY id", (ziel,))]
    ids = [ziel, *(e["id"] for e in unten)]
    schritte = [z["id"] for z in db.execute(f"SELECT id FROM aussenschritte WHERE status IN ({','.join('?' * len(aussen.OFFEN))}) "
                                            f"AND bezug IN ({','.join('?' * len(ids))}) ORDER BY rowid", (*aussen.OFFEN, *ids))]
    soll = set(aussen.soll_offen_am_ziel(db, ziel))
    antraege = [a["id"] for a in backlog.antraege_offen(db, ziel)]  # S-507, wie `backlog.ziel_abnehmen_mensch`
    d = {"status": eintrag["status"], "muss_offen": sorted([*(k["kriterium"] for k in backlog._muss_offen(db, ziel)), *_vererbt_unbelegt(db, ziel)]),
         "eintraege_offen": [e["id"] for e in unten if e["status"] not in backlog.ENDE],
         "kind_abgenommen": any(e["parent"] == ziel and e["status"] == "abgenommen" for e in unten),
         "aussenschritte_offen": [s for s in schritte if s not in soll],
         "einwaende_offen": backlog._einwaende_offen(db, eintrag),
         **({"antraege_offen": antraege} if antraege else {})}
    d["bereit"] = bool(d["status"] == "bereit" and d["kind_abgenommen"]
                       and not (d["muss_offen"] or d["eintraege_offen"] or d["aussenschritte_offen"] or d["einwaende_offen"] or antraege))
    return d


def endzustand_zeile(d):
    """Eine Textzeile zum Endzustand; beginnt nie mit einer Ziffer wie die Einträge."""
    if d is None:
        return "Endzustand: Ziel unbekannt."
    if d["status"] != "bereit":
        return f"Endzustand: Ziel im Status {d['status']}, nicht bereit zur Zielabnahme."
    if d["bereit"]:
        return "Endzustand: bereit zur Zielabnahme."
    gruende = [f"{name} {', '.join(d[feld])}" for feld, name in (("muss_offen", "Muss nicht erfüllt:"), ("eintraege_offen", "offen darunter:"),
                                                                ("aussenschritte_offen", "Außenschritt offen:")) if d[feld]]
    gruende += [f"Kriterienantrag offen: {', '.join(d['antraege_offen'])}"] if d.get("antraege_offen") else []
    gruende += ["kein Kind abgenommen"] * (not d["kind_abgenommen"]) + [f"Einwände offen: {d['einwaende_offen']}"] * bool(d["einwaende_offen"])
    return f"Endzustand: nicht bereit zur Zielabnahme ({'; '.join(gruende)})."


def durchlauf(ziel, eintraege, db):
    """S-480 (SV-25, k1-Zaehlung): Zählung des Prüfermodus ab der Planfreigabe der Planung des Ziels, nur lesend. None ohne geltende Planfreigabe: ohne Planung,
    vor der Freigabe, nach einem Impuls (er leert `planungen.freigabe`) oder wenn die Kettenzeile fehlt. Zeiten der Nachrichten sind sekundengenau; eine aus
    der Sekunde der Planfreigabe zählt mit. `kosten_usd` ist die Summe der gebuchten Kosten der Läufe seither. `nachrichten_bestand` sind Nachrichten von vor
    Schritt 008 ohne Trace-ID; sie zählen nicht als Lücke. Gezählt wird die ganze Firma, auch andere Ziele.
    Ein Ende hat die Zählung nicht: Den Endzustand liest `endzustand` (S-482), im Zeitpunkt der Ausgabe; die Zielabnahme danach ist eine Handlung eines Menschen.
    S-481 (k1-Beginn Teil): `beginn` ist die Reihenfolge vor der Planfreigabe (`pruefermodus.beginn_reihenfolge`); sie ändert `ok` nicht."""
    planung = db.execute("SELECT p.id, p.status, p.freigabe FROM planung_ziele z JOIN planungen p ON p.id = z.planung WHERE z.ziel = ?", (ziel,)).fetchone()
    if planung is None or planung["status"] not in ("freigegeben", "abgeschlossen"):
        return None
    beginn = pruefermodus.planfreigabe(eintraege, planung["freigabe"])
    if beginn is None:
        return None
    nachrichten = [dict(z) for z in db.execute("SELECT * FROM nachrichten WHERE erstellt >= ?", (beginn["ts"],))]
    schritt = db.execute("SELECT ts FROM migrationen WHERE name = '008_nachrichten_trace'").fetchone()
    bestand = [n for n in nachrichten if pruefermodus.ist_bestand(n, schritt["ts"] if schritt else "")]
    ergebnis = pruefermodus.durchlauf(eintraege, [n for n in nachrichten if n not in bestand], beginn)
    kosten = {z["run"]: z["kosten_usd"] for z in db.execute("SELECT run, kosten_usd FROM laeufe")}
    return {"planung": planung["id"], "freigabe": planung["freigabe"], "seq": beginn["seq"], **ergebnis,
            "nachrichten_bestand": len(bestand), "kosten_usd": sum(kosten.get(run) or 0.0 for run in ergebnis["laeufe"]),
            "beginn": pruefermodus.beginn_reihenfolge(eintraege, ziel, beginn)}


def durchlauf_zeile(d):
    """Eine Textzeile zur Zählung; beginnt nie mit einer Ziffer wie die Einträge. Den Satz zum Beginn (S-481) gibt es nur, wenn `d` ihn trägt."""
    if d is None:
        return "Durchlauf: keine geltende Planfreigabe, nichts gezählt."
    text = (f"Durchlauf ab Planfreigabe {d['freigabe']} von {d['planung']} (nach seq {d['seq']}, ganze Kette, alle Ziele): Handlungen mit Akteur Mensch {d['handlungen_mensch']}, "
            f"Nachrichten ohne Trace-ID oder Code {d['nachrichten_ohne_spur']}, Modellaufrufe {len(d['laeufe'])}, Kosten {d['kosten_usd']:.4f} USD, "
            f"Go vorab nach der Planfreigabe {d['go_vorab_danach']}. "
            f"Interaktive Sitzungen {d['sitzungen']}, Nachrichten im Bestand ohne Trace-ID (nicht gezählt) {d['nachrichten_bestand']}.")
    beginn = d.get("beginn")
    if beginn:
        text += (f" Beginn bis zur Planfreigabe (Zielfreigabe, Planungsstart, blinde Prüfung, Go vorab): Reihenfolge verletzt: "
                 f"{', '.join(beginn['reihenfolge_verletzt']) or 'nichts'}, nicht in der Kette: {', '.join(beginn['fehlt']) or 'nichts'}.")
    return text


def p1_zaehlung(ziel, eintraege, db):
    """S-556 (k1-Beginn): Zählung in P1 ab dem Zielvorgang bis zur ersten geltenden Planfreigabe, nur lesend. Nach einem Impuls vor der Umsetzung gilt sie nicht
    mehr, P1 läuft dann bis zur nächsten. None ohne Zielvorgang oder ohne dessen Kettenzeile: Dann beginnt die Zählung wie bisher
    erst mit der Planfreigabe."""
    vorgang = _p1_vorgang(ziel, eintraege, db)
    if not vorgang:
        return None
    planung, freigabe = _p1_planung(ziel, eintraege, db, pruefermodus.p1_beginn(eintraege, vorgang))
    return pruefermodus.p1_zaehlung(eintraege, vorgang, ziel, planung, freigabe)


def _p1_vorgang(ziel, eintraege, db):
    """Kennung des offenen Zielvorgangs, sonst die des Vorgangs, der mit dem Ziel endete (`zielphase.nach_ende`, S-554): Abnahme und Verwerfen nehmen die Zählung
    nicht weg. Ein von Gruender beendeter Vorgang zählt nicht."""
    import zielphase  # spät: zielphase lädt über zielpruefung die Planung
    offen = zielphase.zu_ziel(db, ziel)
    if offen is not None:
        return offen["id"]
    letzte = next((z for z in reversed(eintraege) if z.get("art") in ("zielphase.nach_ende", "zielphase.beenden") and z.get("ergebnis") == "DECIDED"
                   and isinstance(z.get("daten"), dict) and z["daten"].get("ziel") == ziel), None)
    return (letzte["daten"].get("id") or "") if letzte is not None and letzte["art"] == "zielphase.nach_ende" else ""


def _p1_planung(ziel, eintraege, db, beginn):
    """(Planung, Planfreigabe), an denen P1 endet: die erste Planung des Ziels, deren geltende Planfreigabe nach dem Beginn in der Kette steht. Ein nachgeplantes
    Ziel hat frühere Planungen nur noch in `planung_ziele_verlauf`; Umsetzung und Abschluss der ersten gehören nicht zu P1. Ohne eine solche: die aktuelle."""
    planungen = db.execute("SELECT p.id, p.status, p.freigabe FROM planung_ziele_verlauf z JOIN planungen p ON p.id = z.planung WHERE z.ziel = ? ORDER BY z.ts, z.rowid",
                           (ziel,)).fetchall()
    planungen += db.execute("SELECT p.id, p.status, p.freigabe FROM planung_ziele z JOIN planungen p ON p.id = z.planung WHERE z.ziel = ?", (ziel,)).fetchall()
    for planung in planungen:
        zeile = pruefermodus.planfreigabe(eintraege, planung["freigabe"]) if planung["status"] in ("freigegeben", "abgeschlossen") else None
        if zeile is not None and beginn is not None and zeile["seq"] > beginn["seq"]:
            return planung["id"], planung["freigabe"]
    return (planungen[-1]["id"], "") if planungen else ("", "")


def p1_zeile(d):
    """Eine Textzeile zur Zählung in P1; beginnt nie mit einer Ziffer wie die Einträge."""
    bis = f"bis zur Planfreigabe (seq {d['bis']})" if d["bis"] is not None else "bis heute, keine geltende Planfreigabe"
    return (f"P1 ab Zielvorgang {d['vorgang']} (nach seq {d['seq']}) {bis}: Handlungen mit Akteur Mensch {d['handlungen_mensch']} (ganze Kette, kein Soll), "
            f"Reihenfolge verletzt: {', '.join(d['reihenfolge_verletzt']) or 'nichts'}, nicht in der Kette: {', '.join(d['fehlt']) or 'nichts'}.")


def bericht(kennung, eintraege, db):
    """Text der Ausgabe. Verweigert kennung_ungueltig, wenn `kennung` weder Z-n noch S-n ist."""
    if not KENNUNG.fullmatch(kennung or ""):
        raise kern.Verweigert("kennung_ungueltig", erlaubt="Z-n oder S-n")
    ids = kennungen(db, kennung)
    treffer = zuordnen(eintraege, ids, laeufe_zu(db, ids))
    sicht = nachweis.sicht(eintraege)
    text = f"Nachweiskette zu {kennung}: {len(treffer)} Einträge, zeitliche Folge (seq aufsteigend), nur lesend.\n{ZUORDNUNG}\n"
    for e in treffer:
        text += zeile(nachweis.auskunft(e, sicht)) + "\n"
    if kennung.startswith("Z-"):
        p1 = p1_zaehlung(kennung, eintraege, db)
        text += p1_zeile(p1) + "\n" if p1 is not None else ""
        text += durchlauf_zeile(durchlauf(kennung, eintraege, db)) + "\n" + endzustand_zeile(endzustand(db, kennung)) + "\n"
    return text


def kette(kennung):
    """Aufruf für die CLI: liest Kette und Datenbank."""
    eintraege = kern.nachweise_lesen()
    with kern.lesen() as db:
        return bericht(kennung, eintraege, db)
