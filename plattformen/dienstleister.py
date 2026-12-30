"""S-1495 (Z-52, Vorlage v0.4 k1): das Dienstleisterregister. Das Soll je Dienstleister steht in `model/dienstleister.yaml` (geprüft vom Linter, LR36), den
Sperrzustand führt allein die DB (Tabelle `dienstleister_sperren`): Er schlägt die YAML. Die Adressen und Konten, unter denen ein Dienstleister schreibt, stehen
nur in der DB (`dienstleister_kontakte`), und nur der Gründer im eigenen Terminal ändert sie. Sperren und Entsperren (k10) und Buchungen (k8) gibt es hier noch
nicht. Checked by: tests/test_dienstleister_register.py.

S-1500 (Vorlage v0.4 k2): das Anlegen eines Teilauftrags (Tabelle `dienstleister_teilauftraege`), nur durch den E-PO einer in
`model/dienstleister_einheiten.yaml` zugelassenen Einheit und nur, wenn der Gründer den k9-Schalter `teilauftrag_anlegen` eingeschaltet hat (ausgeliefert aus).
Abnehmen, Ablehnen, Aufträge nach außen und Buchungen gibt es noch nicht. Checked by: tests/test_dienstleister_teilauftrag.py."""
import datetime
import fnmatch
import hashlib
import json
import math
from pathlib import PurePosixPath

import detail
import handlung_weg
import kern
import modell_abschnitte

REGISTER = "model/dienstleister.yaml"
ADRESSE_MAX = 200
EINHEITEN = "model/dienstleister_einheiten.yaml"
AUFTRAG = "auftrag.md"  # steht ohne Angabe auf jeder Positivliste (k4)
KLASSEN = ("oeffentlich", "intern-unkritisch")  # aufsteigend; alles andere (gesperrt, ohne Klasse) liegt darüber
PRUEFKRITERIEN = ("test", "linter", "schema")
AGB_TEAM = "Q6"
AUSGESCHLOSSENE_EINHEIT, AUSGESCHLOSSENES_PRODUKT = "O", "organisation"
TEXT_MAX, ANZAHL_MAX = 2000, 100


def register_pfad():
    return kern.geruest() / REGISTER


def soll():
    """Die Einträge des Registers. Ein fehlendes oder unlesbares Register ist eine Weigerung, nie eine leere Liste."""
    try:
        inhalt = modell_abschnitte.lesen(register_pfad())
    except modell_abschnitte.ModellFehler as fehler:
        raise kern.Verweigert("dienstleister_register_unlesbar", ursache=fehler.grund) from None
    eintraege = inhalt.get("dienstleister") if isinstance(inhalt, dict) else None
    if not isinstance(eintraege, list) or not all(isinstance(e, dict) and isinstance(e.get("id"), str) for e in eintraege):
        raise kern.Verweigert("dienstleister_register_unlesbar", ursache="form")
    return eintraege


def gesperrt(db, kennung):
    """Der Sperrzustand aus der DB; die YAML hat dazu nichts zu sagen."""
    return db.execute("SELECT 1 FROM dienstleister_sperren WHERE dienstleister = ?", (kennung,)).fetchone() is not None


@kern.antwortet
def liste():
    """`./firma dienstleister liste`: je Dienstleister das Soll aus der YAML und der Sperrzustand aus der DB, dazu die Zahl der Kontakte (nie die Adressen).
    Ein in der DB gesperrter Dienstleister ohne Eintrag in der YAML steht mit `soll: None` dabei. Liest nur."""
    eintraege = soll()
    with kern.lesen() as db:
        sperren = {z["dienstleister"]: dict(z) for z in db.execute("SELECT dienstleister, grund, von, ts FROM dienstleister_sperren")}
        kontakte = {z["dienstleister"]: z["n"] for z in db.execute("SELECT dienstleister, COUNT(*) AS n FROM dienstleister_kontakte GROUP BY dienstleister")}
    je_id = {e["id"]: e for e in eintraege}
    return {"dienstleister": [{"id": k, "soll": je_id.get(k), "gesperrt": k in sperren, "sperre": sperren.get(k), "kontakte": kontakte.get(k, 0)}
                              for k in [*je_id, *sorted(set(sperren) - set(je_id))]]}


def zulassung():
    """(zugelassene Einheiten, Höchstzahl offener Teilaufträge je Dienstleister) aus `model/dienstleister_einheiten.yaml`. Fehlt die Datei oder hat sie eine
    andere Form, ist das eine Weigerung, nie eine Zulassung."""
    try:
        inhalt = modell_abschnitte.lesen(kern.geruest() / EINHEITEN)
    except modell_abschnitte.ModellFehler as fehler:
        raise kern.Verweigert("dienstleister_einheiten_unlesbar", ursache=fehler.grund) from None
    einheiten = inhalt.get("einheiten") if isinstance(inhalt, dict) else None
    hoechstens = inhalt.get("offene_teilauftraege_je_dienstleister") if isinstance(inhalt, dict) else None
    if not isinstance(einheiten, list) or not all(isinstance(e, str) for e in einheiten) or type(hoechstens) is not int or hoechstens < 1:
        raise kern.Verweigert("dienstleister_einheiten_unlesbar", ursache="form")
    return einheiten, hoechstens


def datenklasse(db, pfad):
    """Die Datenklasse einer Paketdatei bestimmt die Plattform, nie eine Rolle. Klassenliste und Veröffentlichungsnachweis (k3) gibt es noch nicht: Bis dahin
    ist jede Datei außer `auftrag.md` ohne Klasse (None) und damit über jedem `datenklasse_max` (Unbekanntes wird verweigert)."""
    return None


def agb_pruefen(eintrag, heute, m):
    """Ohne AGB-Prüfung von Q6 mit einem Datum vor dem Tag der Einbindung kein Teilauftrag."""
    agb = eintrag.get("agb_pruefung")
    ursache = ""
    if not isinstance(agb, dict) or not str(agb.get("datei") or "").strip():
        ursache = "fehlt"
    elif agb.get("pruefer") != AGB_TEAM and kern.team_von(agb.get("pruefer"), m) != AGB_TEAM:
        ursache = "pruefer_nicht_q6"
    else:
        try:
            datum = datetime.date.fromisoformat(str(agb.get("datum")))
        except ValueError:
            ursache = "datum_fehlt"
        else:
            ursache = "" if datum < heute else "datum_nicht_vor_einbindung"
    if ursache:
        raise kern.Verweigert("agb_pruefung_fehlt", dienstleister=eintrag["id"], ursache=ursache)


def _frist(text):
    try:
        wert = datetime.datetime.fromisoformat(str(text).strip())
    except ValueError:
        raise kern.Verweigert("frist_ungueltig", erwartet="ISO-Zeitpunkt in der Zukunft") from None
    wert = wert if wert.tzinfo else wert.replace(tzinfo=datetime.timezone.utc)
    if wert <= datetime.datetime.fromisoformat(kern.jetzt_iso()):
        raise kern.Verweigert("frist_ungueltig", erwartet="ISO-Zeitpunkt in der Zukunft")
    return wert.astimezone(datetime.timezone.utc).isoformat(timespec="seconds")


def _paketdateien(paket):
    """Die Positivliste: relative Pfade ohne Umwege, `auftrag.md` immer und zuerst."""
    if not isinstance(paket, list) or len(paket) > ANZAHL_MAX:
        raise kern.Verweigert("paket_ungueltig")
    dateien = [AUFTRAG]
    for pfad in paket:
        rein = PurePosixPath(pfad) if isinstance(pfad, str) else None
        if rein is None or not pfad.strip() or rein.is_absolute() or ".." in rein.parts or str(rein) != pfad or "\\" in pfad or pfad.startswith("~"):
            raise kern.Verweigert("paket_ungueltig", datei=str(pfad)[:200])
        if pfad not in dateien:
            dateien.append(pfad)
    return dateien


def security_pfade_pruefen(story, m):
    """`teilauftrag_ausgeschlossen`, wenn der Story-Zweig gegenüber dem Hauptzweig einen Pfad ändert, den eine Fachreview-Regel mit `security_review` nennt.
    Ohne Arbeitsbaum gilt der Diff als leer; lässt er sich nicht lesen, wird verweigert. Git läuft hier, also außerhalb einer Transaktion. Auch für das Beginnen
    und das Übernehmen gedacht."""
    import fachreview
    import integration
    import prueflauf
    regeln = [r for r in fachreview.regeln(m).values() if r["faehigkeit"] == "security_review"]
    for baum in prueflauf.koepfe(story):
        if baum["produkt"] == AUSGESCHLOSSENES_PRODUKT:
            raise kern.Verweigert("teilauftrag_ausgeschlossen", ursache="produkt_organisation")
        dateien = integration.geaenderte_dateien(baum)
        if dateien is None:
            raise kern.Verweigert("teilauftrag_ausgeschlossen", ursache="diff_nicht_lesbar", produkt=baum["produkt"])
        for regel in regeln:
            if regel["produkt"] == baum["produkt"] and any(fnmatch.fnmatchcase(d, p) for d in dateien for p in regel["pfade"]):
                raise kern.Verweigert("teilauftrag_ausgeschlossen", ursache="security_pfad", regel=regel["id"])


def _zielbudget_rest_pruefen(db, ziel, topf, betrag):
    """Teilbudget höchstens: Zielbudget des Topfs minus Ist minus Reservierung laufender Läufe minus offene Teilbudgets (verbraucht ist davon noch nichts, k8
    kommt später). Liefert die Planung."""
    import buchung
    import controlling
    import launcher
    planung, status = controlling.planung_des_ziels(db, ziel) if ziel else ("", "")
    plan = controlling.zielbudget_eur(db, ziel, planung, topf) if planung and status not in ("abgeschlossen", "verworfen") else None
    if plan is None:
        raise kern.Verweigert("zielbudget_fehlt", ziel=ziel, topf=topf)
    kurs = controlling.kurs()
    laufend = sum(a.get("max_usd") or 0.0 for a in launcher.aktive_laeufe() if a.get("topf") == topf
                  and (a.get("ziel") if "ziel" in a else (buchung.ziel_von(db, a["story"]) if a.get("story") else "")) == ziel)
    offen = db.execute("SELECT COALESCE(SUM(teilbudget_eur), 0) FROM dienstleister_teilauftraege WHERE ziel = ? AND topf = ? AND status = 'offen'",
                       (ziel, topf)).fetchone()[0]
    rest = plan - (controlling.ziel_ist_usd(db, ziel, planung, topf) + laufend) * kurs - offen
    if betrag > round(rest, 2):
        raise kern.Verweigert("teilbudget_ueber_rest", ziel=ziel, topf=topf, rest_eur=round(max(0.0, rest), 2))
    return planung


@kern.werkzeug("Nur E-PO einer zugelassenen Einheit (model/dienstleister_einheiten.yaml): einen Teilauftrag einer Story an einen registrierten Dienstleister "
               "anlegen (S-1500, Vorlage v0.4 k2). paket: Positivliste relativer Pfade (auftrag.md steht immer darauf; andere Dateien haben noch keine "
               "Datenklasse und werden verweigert). frist: ISO-Zeitpunkt in der Zukunft. topf: betrieb oder weiterentwicklung. teilbudget_eur: höchstens der "
               "freie Rest des Zielbudgets. kriterien: eigene Kriterien, je ein Text. Ausgeschaltet, bis der Gründer `teilauftrag_anlegen` einschaltet "
               "(teilauftrag_anlegen_aus).")
@detail.ohne_zitat
def teilauftrag_anlegen(story: str, dienstleister: str, paket: list, frist: str, topf: str, teilbudget_eur: float, kriterien: list):
    import backlog  # spät: backlog führt dieses Werkzeug in seiner Liste und hält die Schalter des Gründers
    import buchung
    import controlling
    m = kern.modell()
    wer = kern.ich(m)
    if not backlog.schalter_an(backlog.TEILAUFTRAG_SCHALTER):
        raise kern.Verweigert("teilauftrag_anlegen_aus", schluessel=backlog.TEILAUFTRAG_SCHALTER, ersatz="./firma k9 schalten teilauftrag_anlegen an (nur der Gründer)")
    einheiten, hoechstens = zulassung()
    einheit = kern.einheit_des_po(wer["id"], m)
    if not einheit or einheit not in einheiten:
        raise kern.Verweigert("nur_e_po", zugelassen=einheiten)
    eintrag = next((e for e in soll() if e["id"] == dienstleister), None)
    if eintrag is None:
        raise kern.Verweigert("dienstleister_unbekannt", id=dienstleister)
    jetzt = kern.jetzt_iso()
    agb_pruefen(eintrag, datetime.date.fromisoformat(jetzt[:10]), m)
    dateien = _paketdateien(paket)
    frist = _frist(frist)
    if topf not in controlling.TOEPFE:
        raise kern.Verweigert("topf_ungueltig", erlaubt=list(controlling.TOEPFE))
    if type(teilbudget_eur) not in (int, float) or not math.isfinite(teilbudget_eur) or round(teilbudget_eur, 2) <= 0:
        raise kern.Verweigert("teilbudget_fehlt")
    betrag = round(float(teilbudget_eur), 2)
    if (not isinstance(kriterien, list) or not kriterien or len(kriterien) > ANZAHL_MAX
            or not all(isinstance(k, str) and k.strip() and len(k) <= TEXT_MAX for k in kriterien)):
        raise kern.Verweigert("pflichtfeld_leer:kriterien", hoechstens=ANZAHL_MAX, zeichen=TEXT_MAX)
    with kern.lesen() as db:
        zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
    if zeile is None or zeile["ebene"] != "story":
        raise kern.Verweigert("story_unbekannt")
    if zeile["einheit"] == AUSGESCHLOSSENE_EINHEIT or AUSGESCHLOSSENES_PRODUKT in ((m["teams"].get(zeile["team"]) or {}).get("produkte") or []):
        raise kern.Verweigert("teilauftrag_ausgeschlossen", ursache="einheit_o_oder_produkt_organisation")
    if zeile["einheit"] != einheit:
        raise kern.Verweigert("ausserhalb_einheit", einheit=zeile["einheit"])
    security_pfade_pruefen(story, m)
    with kern.transaktion() as db:  # BEGIN IMMEDIATE: zwei Anlagen zur selben Zeit sehen einander
        zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
        if zeile["status"] in ("abgenommen", "verworfen"):
            raise kern.Verweigert("status_falsch", status=zeile["status"])
        if eintrag.get("art") == "partner_kanal" and zeile["team"] != eintrag.get("team"):
            raise kern.Verweigert("falsches_team", team=eintrag.get("team"))
        if not db.execute(f"""SELECT 1 FROM kriterien k JOIN (SELECT schluessel, MAX(version) AS v FROM kriterien WHERE eintrag = ? GROUP BY schluessel) n
                              ON k.schluessel = n.schluessel AND k.version = n.v WHERE k.eintrag = ? AND k.pruefart IN ({', '.join('?' for _ in PRUEFKRITERIEN)})""",
                          (story, story, *PRUEFKRITERIEN)).fetchone():
            raise kern.Verweigert("pruefkriterium_fehlt", erlaubt=list(PRUEFKRITERIEN))
        if gesperrt(db, dienstleister):
            raise kern.Verweigert("dienstleister_gesperrt", id=dienstleister)
        hoechste = eintrag.get("datenklasse_max")
        for datei in dateien[1:]:
            klasse = datenklasse(db, datei)
            if klasse not in KLASSEN or hoechste not in KLASSEN or KLASSEN.index(klasse) > KLASSEN.index(hoechste):
                raise kern.Verweigert("datenklasse_ueber_max", datei=datei, klasse=klasse or "ohne_klasse", datenklasse_max=hoechste)
        offen = db.execute("SELECT COUNT(*) FROM dienstleister_teilauftraege WHERE dienstleister = ? AND status = 'offen'", (dienstleister,)).fetchone()[0]
        if offen >= hoechstens:
            raise kern.Verweigert("teilauftrag_offen", dienstleister=dienstleister, hoechstens=hoechstens)
        ziel = buchung.ziel_von(db, story)
        planung = _zielbudget_rest_pruefen(db, ziel, topf, betrag)
        kennung = kern.neue_id(db, "TA")
        texte = json.dumps([k.strip() for k in kriterien], ensure_ascii=False)
        db.execute("INSERT INTO dienstleister_teilauftraege (id, story, dienstleister, einheit, ziel, planung, topf, teilbudget_eur, frist, paket, kriterien, "
                   "status, von, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'offen', ?, ?)",
                   (kennung, story, dienstleister, einheit, ziel, planung, topf, betrag, frist, json.dumps(dateien, ensure_ascii=False), texte, wer["id"], jetzt))
        kern.nachweis("dienstleister.teilauftrag_anlegen", {"id": kennung, "story": story, "dienstleister": dienstleister, "topf": topf, "teilbudget_eur": betrag,
                                                            "frist": frist, "paket": dateien, "kriterien_sha256": hashlib.sha256(texte.encode("utf-8")).hexdigest()},
                      db=db)
    return {"id": kennung, "story": story, "dienstleister": dienstleister, "teilbudget_eur": betrag, "frist": frist, "paket": dateien}


@kern.antwortet
def kontakte_setzen_mensch(mensch, kennung, adressen, leeren=False):
    """`./firma dienstleister kontakte <id> --adresse <wert> …`: ersetzt die Adressen und Konten eines registrierten Dienstleisters; `--leeren` entfernt alle
    (nur ausdrücklich, nie durch eine leere Angabe). Nur der Gründer im eigenen Terminal, nicht auf dem Weg des Architekten, auch nicht mit Vollmacht. In der
    Kette steht nur die Zahl, nie eine Adresse."""
    handlung_weg.nur_gruender_terminal(mensch, "dienstleister.kontakte")
    akteur = kern.mensch_pruefen(mensch)
    if kennung not in {e["id"] for e in soll()}:
        raise kern.Verweigert("dienstleister_unbekannt", id=kennung)
    werte = [a.strip() for a in adressen or [] if a and a.strip()]
    if leeren and adressen:
        raise kern.Verweigert("adresse_und_leeren")
    if not werte and not leeren:
        raise kern.Verweigert("pflichtfeld_leer:adresse")
    if any(len(w) > ADRESSE_MAX for w in werte):
        raise kern.Verweigert("text_zu_lang:adresse", hoechstens=ADRESSE_MAX)
    werte = sorted(set(werte))
    with kern.transaktion() as db:
        db.execute("DELETE FROM dienstleister_kontakte WHERE dienstleister = ?", (kennung,))
        db.executemany("INSERT INTO dienstleister_kontakte (dienstleister, adresse, mensch, ts) VALUES (?, ?, ?, ?)",
                       [(kennung, w, mensch, kern.jetzt_iso()) for w in werte])
        kern.nachweis("dienstleister.kontakte", {"dienstleister": kennung, "anzahl": len(werte)}, akteur=akteur, db=db)
    return {"dienstleister": kennung, "kontakte": len(werte)}
