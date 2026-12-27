"""S-722 (Z-38 A-k5, Träger SV-14, k5-Messakteur; R2a, Reststory aus S-445): Rechte des Architekten am Messakteur, ausgeliefert aus.

Vier Befugnisse, je hinter einem eigenen Schalter des Gründers (Tabelle `messakteur_schalter`, Migration `105_messakteur_schalter`):
- STANDARD (a, Zielentwurf 20261122T1700 Z. 417 und 1448): `backlog.kriterium_setzen` setzt an einem Kriterium eines Ziels bei leerem `misst` und leerem
  `ort` den Standard-Messakteur „Architekt“ (Ort aus seiner Zeile in `platforms.messakteure`). Nur neue Fassungen, keine Migration; mechanische Prüfarten
  misst weiter nur die Plattform, darum bleibt das Feld dort leer.
- ZIEL_AKTEUR (b, Z. 418, Inventar 3.3, OPL-44; `./firma ziel akteur <Z-n> --schluessel <k> --misst <Akteur>`): Der Architekt ändert nur den Messakteur eines
  Zielkriteriums, ohne das Ziel anzuhalten. Neue Fassung, in der nur `misst` und `ort` anders sind, alle übrigen Felder byte-gleich. Nur Werte mit Datenzeile
  (`backlog._messort`); von Gruender weg und zu Gruender hin nie (Zielentwurf Z. 412); nie bei offener Zielfreigabe, nie an einem Ziel am Ende, nie an einem
  eingefrorenen Teil einer Teilfreigabe (S-546) und nie an einem Kriterium, dessen aktuelle Fassung ein Ergebnis trägt (das fiele sonst auf offen).
- KRITERIUM (c, Z. 419 und 1449, Lücke 7.2, OPL-43; `./firma aussen kriterium-nachtragen <AS-n> --kriterium <Eintrag>:<k>`): Der Architekt setzt das Feld
  `kriterium` an einem bestehenden, offenen Außenschritt der Art messung nachträglich, mit denselben Prüfungen wie beim Anlegen (`aussen._kriterium_pruefen`).
- ZWECK (d, Z. 419, Lücke 7.2, Retro A16; Lesart L-d, Entscheidung E1 des Gründers 03.12.; `./firma aussen zweck <AS-n> --zweck … --impuls <IM-n>`): Der
  Architekt überarbeitet den Zweck eines Außenschritts nur, wenn der Schritt noch nicht begonnen ist (anfrage), keine Wirkung nach außen hat, sein Bezug zu
  einer Planung gehört, für die der genannte Impuls angelegt und noch offen ist (kein Antrag hat ihn geschlossen), der neue Zweck jede Freigabe-Kennung A-n
  des alten behält und nie an einem go-Schritt (der Zweck geht in den go-Hash ein). Alter und neuer Text stehen in
  `aussen_zweck_aenderungen`, die Kette trägt die Impuls-Kennung und sha256 von beiden.

Der Architekt handelt nur auf seinem Weg an der CLI (`--als architekt`) mit Gruenders Wort im Chat: kein Dauerauftrag, keine Vollmacht (`grundlage_unzulaessig`),
kein Agent der Firma und keine Stab-Sitzung (`kern.mensch_pruefen`, `handlung_weg.AUFRUFSTELLEN` nein). Der Gründer im eigenen Terminal ist nie
eingeschränkt: `ziel akteur` mit `--mensch gruender` hängt an keinem Schalter und darf auch von oder zu Gruender umstellen. Kein MCP-Werkzeug, kein Rahmen-Verb.
Schalten nur der Gründer im eigenen Terminal (`./firma messakteur schalten <Befugnis> an|aus --grund … --mensch gruender`,
`handlung_weg.nur_gruender_terminal`); kein Wert in laufzeit/konfiguration.json, keine Rolle, kein Dauerauftrag und keine Vollmacht setzt einen Schalter.
Es gilt die jüngste Zeile je Befugnis; ein Stand, der nicht genau `an` ist, gilt als aus. Checked by: tests/test_s722_messakteur.py."""
import hashlib
import json

import aussen
import backlog
import ergebnisse
import handlung_weg
import kern
import kettenfelder
import planung
import prozesse
import prueflauf
import teilfreigabe

STANDARD = "standard_messakteur"
ZIEL_AKTEUR = "ziel_akteur"
KRITERIUM = "kriterium_nachtragen"
ZWECK = "zweck_impuls"
BEFUGNISSE = (STANDARD, ZIEL_AKTEUR, KRITERIUM, ZWECK)
AN, AUS = "an", "aus"
SCHALTER_PRAEFIX = "MAS"
AENDERUNG_PRAEFIX = "AZ"
GRUND_MAX = prozesse.GRUND_MAX
STANDARD_AKTEUR = "Architekt"  # Zielentwurf Z. 1448: „Standard-Messakteur ist der Architekt“
GRUENDER = "Gruender"
ARCHITEKT_ID = "unternehmensarchitekt"
SCHALTER_ERSATZ = "Einschalten nur der Gründer im eigenen Terminal: ./firma messakteur schalten <Befugnis> an --grund … --mensch gruender."
NUR_ARCHITEKT_ERSATZ = ("Diese Befugnis hat nur der Architekt mit --als architekt und Gruenders Wort im Chat (--chat-klausel … --chat-zeit … --chat-sitzung …). "
                        "Gruender handelt im eigenen Terminal selbst.")
GRUENDER_ERSATZ = "Einen Messakteur von oder zu Gruender stellt nur der Gründer selbst um: ./firma ziel akteur <Z-n> --schluessel <k> --misst <Akteur> --mensch gruender"
ERGEBNIS_ERSATZ = ("Ein Kriterium mit Ergebnis stellt nur der Gründer selbst um (die neue Fassung beginnt offen): "
                   "./firma ziel akteur <Z-n> --schluessel <k> --misst <Akteur> --mensch gruender")


def schalter(db, befugnis):
    """Die Kennung der jüngsten Entscheidung des Gründers zu dieser Befugnis, wenn ihr Stand genau `an` ist; sonst None (keine Zeile, ein anderer Stand oder
    eine unbekannte Befugnis: aus). Liest nur."""
    if befugnis not in BEFUGNISSE:
        return None
    zeile = db.execute("SELECT id, stand FROM messakteur_schalter WHERE befugnis = ? ORDER BY rowid DESC LIMIT 1", (befugnis,)).fetchone()
    return zeile["id"] if zeile is not None and zeile["stand"] == AN else None


def _schalter_an(db, befugnis):
    kennung = schalter(db, befugnis)
    if kennung is None:
        raise kern.Verweigert(f"{befugnis}_aus", befugnis=befugnis, ersatz=SCHALTER_ERSATZ)
    return kennung


def _sha256(text):
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def _architekt_pruefen(handlung):
    """Nach `kern.mensch_pruefen` des Aufrufers: nur der Weg des Architekten (`nur_architekt`), nur mit Gruenders Wort im Chat (`grundlage_unzulaessig`)."""
    auftrag = kern.architekt_auftrag()
    if not auftrag:
        raise kern.Verweigert("nur_architekt", handlung=handlung, ersatz=NUR_ARCHITEKT_ERSATZ)
    if auftrag.get("art") != "chat":
        raise kern.Verweigert("grundlage_unzulaessig", handlung=handlung, grundlage=str(auftrag.get("art") or "")[:32],
                              ersatz="Kein Dauerauftrag und keine Vollmacht trägt diese Befugnis des Architekten.")


def _architekt_vorab(handlung, befugnis):
    """Weg, Grundlage und Schalter vor jeder anderen Prüfung. Liefert die Kennung des Schalters."""
    kern.mensch_pruefen("gruender")  # auf dem Weg des Architekten für Gruender; ein Agent der Firma und die Stab-Sitzung kommen hier nicht weiter
    _architekt_pruefen(handlung)
    with kern.lesen() as db:
        return _schalter_an(db, befugnis)


# --- (a) Standard-Messakteur ---------------------------------------------------

def standard(db, ebene, misst, ort, pruefart):
    """(a), in der Transaktion von `backlog.kriterium_setzen`: (misst, Kennung des Schalters), wenn der Standard greift, sonst (misst, ''). Er greift nur an
    einem Ziel, nur bei leerem `misst` und leerem `ort`, nur ohne mechanische Prüfart (die misst nur die Plattform), nur mit der Datenzeile des Architekten
    und nur bei eingeschaltetem Schalter. Sonst bleibt alles wie vorher."""
    leer = (misst is None or (isinstance(misst, str) and not misst.strip())) and (ort is None or (isinstance(ort, str) and not ort.strip()))
    if ebene != "ziel" or not leer or pruefart in prueflauf.MECHANISCH:
        return misst, ""
    kennung = schalter(db, STANDARD)
    if kennung is None or kern.messakteure().get(STANDARD_AKTEUR, {}).get("ort") != backlog.MESSORTE[STANDARD_AKTEUR]:
        return misst, ""
    return STANDARD_AKTEUR, kennung


# --- (b) ziel akteur -----------------------------------------------------------

@kern.antwortet
def ziel_akteur_mensch(mensch, eintrag_id, schluessel, misst):
    """(b): Messakteur eines Zielkriteriums ändern, ohne das Ziel anzuhalten. Der Architekt mit `--als architekt` und Gruenders Wort im Chat, hinter dem Schalter
    ziel_akteur; der Gründer im eigenen Terminal ohne Schalter. Weigert nur_mensch_im_eigenen_terminal (Agenten der Firma, Stab-Sitzung), grundlage_unzulaessig,
    ziel_akteur_aus (Weg des Architekten, vor allem Weiteren), nur_gruender (das Sparring), feld_ungueltig, pflichtfeld_leer:misst, eintrag_unbekannt, nur_ziel,
    status_falsch (abgenommen oder verworfen), ziel_liegt_zur_freigabe, kriterium_unbekannt, teil_eingefroren (S-546, auf jedem Weg), ergebnis_vorhanden
    (nur der Architekt: die aktuelle Fassung trägt ein Ergebnis), misst_unbekannt, messakteur_ohne_datenzeile, ort_unpassend,
    misst_gruender_nur_gruender (Architekt von oder zu Gruender; „von Gruender“ nach `kern.misst_aussen`, Feld oder Text), keine_aenderung. Wirkung: eine neue Fassung des Kriteriums, nur `misst` und `ort` anders; der
    Plan-Hash zeigt sie (`planung.KRITERIUM_MESSFELDER`), das Ziel und seine Planung behalten ihren Status."""
    akteur = kern.mensch_pruefen(mensch)
    architekt = bool(kern.architekt_auftrag())
    verb_schalter = ""
    if architekt:
        _architekt_pruefen("ziel.akteur")
        with kern.lesen() as db:
            verb_schalter = _schalter_an(db, ZIEL_AKTEUR)
    elif mensch != "gruender":
        raise kern.Verweigert("nur_gruender", ersatz="Den Messakteur eines Zielkriteriums stellt der Gründer um oder der Architekt auf seinem Weg.")
    for name, wert in (("eintrag_id", eintrag_id), ("schluessel", schluessel), ("misst", misst)):
        if not isinstance(wert, str):
            raise kern.Verweigert("feld_ungueltig", feld=name)
    if not misst.strip():
        raise kern.Verweigert("pflichtfeld_leer:misst", erlaubt=list(backlog.MESSORTE))
    with kern.transaktion() as db:
        if architekt:
            verb_schalter = _schalter_an(db, ZIEL_AKTEUR)  # unter der Sperre noch einmal
        eintrag = backlog._eintrag(db, eintrag_id)
        if eintrag["ebene"] != "ziel":
            raise kern.Verweigert("nur_ziel", ebene=eintrag["ebene"])
        if eintrag["status"] in backlog.ENDE:
            raise kern.Verweigert("status_falsch", status=eintrag["status"])
        if backlog._in_freigabe(db, eintrag_id):
            raise kern.Verweigert("ziel_liegt_zur_freigabe", freigabe=backlog._zielfreigabe_offen(db, eintrag_id),
                                  ersatz="Erst entscheidet Gruender über die offene Zielfreigabe.")
        alt = backlog._kriterium_aktuell(db, eintrag_id, schluessel)
        if alt is None:
            raise kern.Verweigert("kriterium_unbekannt", eintrag=eintrag_id, schluessel=schluessel[:64])
        teilfreigabe.aenderung_pruefen(db, eintrag_id, schluessel)  # Befund 1 (S-546): ein freigegebener Teil bekommt keine neue Fassung, auf keinem Weg
        ergebnis = ergebnisse.ergebnisse_aktuell(db, eintrag_id).get(schluessel, {}).get("ergebnis", "")
        if architekt and ergebnis:  # Befund 2: Die neue Fassung ließe das Ergebnis der alten fallen (`ergebnisse_aktuell`), „nur den Akteur“ wäre das nicht
            raise kern.Verweigert("ergebnis_vorhanden", ergebnis=ergebnis, ersatz=ERGEBNIS_ERSATZ)
        neu_misst, neu_ort = backlog._messort(misst, "", alt["pruefart"], "ziel")
        alt_misst = backlog.MISST_SCHREIBWEISEN.get((alt["misst"] or "").strip(), (alt["misst"] or "").strip())
        alt_aussen = kern.misst_aussen(alt)  # Nachbesserung Befund 1: „misst Gruender“ nach der Regel der Plattform, Feld ODER Text („Gruender gewinnt“)
        if architekt and (GRUENDER in (alt_misst, neu_misst) or alt_aussen == GRUENDER):
            raise kern.Verweigert("misst_gruender_nur_gruender", misst_alt=alt_misst, misst_neu=neu_misst, misst_aussen=alt_aussen, ersatz=GRUENDER_ERSATZ)
        if (neu_misst, neu_ort) == (alt["misst"], alt["ort"]):
            raise kern.Verweigert("keine_aenderung", misst=neu_misst)
        kettenfelder.pruefen("messakteur.ziel_akteur", ziel=eintrag_id)  # S-720 (SV-06): Pflichtfelder vor dem Schreiben
        werte = dict(alt)
        version = db.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM kriterien WHERE eintrag = ? AND schluessel = ?", (eintrag_id, schluessel)).fetchone()[0]
        werte.update(version=version, misst=neu_misst, ort=neu_ort, gesetzt_von=ARCHITEKT_ID if architekt else akteur, ts=kern.jetzt_iso())
        spalten = list(werte)
        db.execute(f"INSERT INTO kriterien ({', '.join(spalten)}) VALUES ({', '.join('?' * len(spalten))})", [werte[s] for s in spalten])
        daten = {"id": eintrag_id, "schluessel": schluessel, "version_alt": alt["version"], "version": version, "misst_alt": alt["misst"],
                 "ort_alt": alt["ort"], "misst": neu_misst, "ort": neu_ort, "status": eintrag["status"], **({"schalter": verb_schalter} if architekt else {}),
                 **({"ergebnis_alt": ergebnis} if ergebnis else {})}  # Befund 2: Stellt der Gründer um, steht das Ergebnis der alten Fassung im Nachweis
        if architekt:
            kern.nachweis("messakteur.ziel_akteur", {**daten, "architekt": True}, db=db)
        else:
            kern.nachweis("messakteur.ziel_akteur", daten, akteur=akteur, db=db)
    return {"id": eintrag_id, "schluessel": schluessel, "version": version, "misst": neu_misst, "ort": neu_ort, "status": eintrag["status"],
            **({"schalter": verb_schalter} if architekt else {})}


# --- (c) Feld kriterium nachträglich ------------------------------------------

def _schritt(db, aussenschritt_id):
    zeile = db.execute("SELECT * FROM aussenschritte WHERE id = ?", (aussenschritt_id if isinstance(aussenschritt_id, str) else "",)).fetchone()
    if zeile is None:
        raise kern.Verweigert("aussenschritt_unbekannt", id=str(aussenschritt_id)[:32])
    return zeile


@kern.antwortet
def kriterium_nachtragen_architekt(aussenschritt_id, kriterium=""):
    """(c): Der Architekt setzt das Feld `kriterium` an einem bestehenden, offenen Außenschritt, der noch keines trägt. Weigert
    nur_mensch_im_eigenen_terminal, nur_architekt, grundlage_unzulaessig, kriterium_nachtragen_aus (vor allem Weiteren), feld_ungueltig,
    pflichtfeld_leer:kriterium, aussenschritt_unbekannt, status_falsch, kriterium_schon_gesetzt, dann wie beim Anlegen (`aussen._kriterium_pruefen`:
    kriterium_nur_messung, kriterium_unbekannt, kriterium_ausserhalb_bezug, kriterium_misst_anderer, messschritt_der_plattform, duplikat; dazu RN-5 wie beim
    Anlegen, auch an einem begonnenen Schritt: paket_ausgeschlossen, paket_ausschluss_unlesbar, konfiguration_ungueltig)."""
    verb_schalter = _architekt_vorab("aussen.kriterium-nachtragen", KRITERIUM)
    if not isinstance(kriterium, str):
        raise kern.Verweigert("feld_ungueltig", feld="kriterium")
    kern.pflicht(kriterium=kriterium)
    kriterium = kriterium.strip()
    with kern.transaktion() as db:
        verb_schalter = _schalter_an(db, KRITERIUM)
        zeile = _schritt(db, aussenschritt_id)
        if zeile["status"] not in aussen.OFFEN:
            raise kern.Verweigert("status_falsch", status=zeile["status"], erlaubt=list(aussen.OFFEN))
        if zeile["kriterium"]:
            raise kern.Verweigert("kriterium_schon_gesetzt", kriterium=zeile["kriterium"])
        aussen._kriterium_pruefen(db, zeile["art"], zeile["bezug"], kriterium)
        # Nachbesserung Befund 2 (RN-5): Das Paket gegen die Ausschlüsse des neuen Kriteriums, wie beim Anlegen; auch an einem schon begonnenen Schritt,
        # dessen Prüfung vor dem Beginnen schon gelaufen ist (`zaehlung.paket_pruefen`)
        ausschluesse = aussen._paket_ausschluesse(db, zeile["bezug"], kriterium, zeile["paket"], json.loads(zeile["paket_dateien"] or "[]"))
        db.execute("UPDATE aussenschritte SET kriterium = ? WHERE id = ? AND kriterium = ''", (kriterium, zeile["id"]))
        kern.nachweis("messakteur.kriterium_nachtragen", {"id": zeile["id"], "bezug": zeile["bezug"], "kriterium": kriterium, "schalter": verb_schalter,
                                                          **({"paket_ausschluesse": ausschluesse} if ausschluesse else {}), "architekt": True}, db=db)
    return {"id": zeile["id"], "kriterium": kriterium, "schalter": verb_schalter}


# --- (d) Zweck bei einem Impuls ------------------------------------------------

@kern.antwortet
def zweck_ueberarbeiten_architekt(aussenschritt_id, zweck="", impuls=""):
    """(d), Lesart L-d: Der Architekt überarbeitet den Zweck eines Außenschritts bei einem Impuls. Weigert nur_mensch_im_eigenen_terminal, nur_architekt,
    grundlage_unzulaessig, zweck_impuls_aus (vor allem Weiteren), feld_ungueltig, pflichtfeld_leer:zweck, pflichtfeld_leer:impuls, text_zu_lang:zweck,
    aussenschritt_unbekannt, status_falsch (nicht anfrage: begonnen oder am Ende), zweck_nicht_go, zweck_mit_wirkung (Wirkung nicht keine),
    freigabe_kennung_entfernt (der neue Zweck lässt eine Kennung A-n des alten weg), bezug_ohne_planung, impuls_unbekannt, impuls_andere_planung,
    impuls_geschlossen (der nächste Antrag hat ihn geschlossen), keine_aenderung, duplikat."""
    verb_schalter = _architekt_vorab("aussen.zweck", ZWECK)
    for name, wert in (("zweck", zweck), ("impuls", impuls)):
        if not isinstance(wert, str):
            raise kern.Verweigert("feld_ungueltig", feld=name)
    kern.pflicht(zweck=zweck, impuls=impuls)
    aussen._texte(zweck=zweck)
    impuls = impuls.strip()
    with kern.transaktion() as db:
        verb_schalter = _schalter_an(db, ZWECK)
        zeile = _schritt(db, aussenschritt_id)
        if zeile["status"] != "anfrage":
            raise kern.Verweigert("status_falsch", status=zeile["status"], erlaubt=["anfrage"])
        if zeile["art"] == "go":
            raise kern.Verweigert("zweck_nicht_go", ersatz="Der Zweck eines go-Schritts geht in den go-Hash ein; für einen neuen Zweck legt das Team einen neuen go-Schritt an.")
        if zeile["wirkung"] != aussen.WIRKUNGEN[0]:  # Befund 3: Die Anweisung eines Schritts mit Wirkung nach außen (X6) schreibt der Architekt nicht um
            raise kern.Verweigert("zweck_mit_wirkung", wirkung=zeile["wirkung"], ersatz="Für einen anderen Zweck legt der Anleger einen neuen Außenschritt an.")
        entfernt = sorted(set(aussen.FREIGABE_KENNUNG.findall(zeile["zweck"])) - set(aussen.FREIGABE_KENNUNG.findall(zweck)))
        if entfernt:  # Befund 3: Die Kennung A-n im Zweck ist Grundlage von `aussen._mandat_pruefen`; der Architekt nimmt sie nicht heraus
            raise kern.Verweigert("freigabe_kennung_entfernt", freigaben=entfernt, ersatz="Der neue Zweck nennt jede Freigabe-Kennung des alten.")
        plan = planung.planung_von(db, zeile["bezug"])
        if plan is None:
            raise kern.Verweigert("bezug_ohne_planung", bezug=zeile["bezug"])
        gefunden = db.execute("SELECT id, planung, antrag FROM planung_impulse WHERE id = ?", (impuls,)).fetchone()
        if gefunden is None:
            raise kern.Verweigert("impuls_unbekannt", impuls=impuls[:32])
        if gefunden["planung"] != plan["id"]:
            raise kern.Verweigert("impuls_andere_planung", impuls=impuls, planung=plan["id"])
        if gefunden["antrag"] is not None:  # Befund 4: Der nächste Antrag schließt den Impuls (`planung.beantragt`); danach trägt er keine Änderung mehr
            raise kern.Verweigert("impuls_geschlossen", impuls=impuls, antrag=gefunden["antrag"])
        if zweck == zeile["zweck"]:
            raise kern.Verweigert("keine_aenderung")
        doppelt = db.execute("SELECT id FROM aussenschritte WHERE bezug = ? AND art = ? AND zweck = ? AND status IN ('anfrage', 'in_arbeit') AND id != ?",
                             (zeile["bezug"], zeile["art"], zweck, zeile["id"])).fetchone()
        if doppelt:
            raise kern.Verweigert("duplikat", aussenschritt=doppelt["id"])
        kennung = kern.neue_id(db, AENDERUNG_PRAEFIX)
        db.execute("INSERT INTO aussen_zweck_aenderungen (id, aussenschritt, impuls, vorher, nachher, von, ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (kennung, zeile["id"], impuls, zeile["zweck"], zweck, ARCHITEKT_ID, kern.jetzt_iso()))
        db.execute("UPDATE aussenschritte SET zweck = ? WHERE id = ?", (zweck, zeile["id"]))
        kern.nachweis("messakteur.zweck_ueberarbeiten", {"id": zeile["id"], "bezug": zeile["bezug"], "impuls": impuls, "planung": plan["id"],
                                                         "aenderung": kennung, "zweck_sha256": {"vorher": _sha256(zeile["zweck"]), "nachher": _sha256(zweck)},
                                                         "schalter": verb_schalter, "architekt": True}, db=db)
    return {"id": zeile["id"], "impuls": impuls, "aenderung": kennung, "schalter": verb_schalter}


# --- Schalter des Gründers -----------------------------------------------------

def _schalten(mensch, befugnis, grund, stand, art):
    """Nur der Gründer im eigenen Terminal (`nur_gruender_terminal` vor jeder anderen Prüfung), mit Grund; der Grund steht nur in der Tabelle, die Kette
    trägt sha256. Weigert `schalter_unbekannt`, `pflichtfeld_leer:grund`, `text_zu_lang:grund`."""
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    if befugnis not in BEFUGNISSE:
        raise kern.Verweigert("schalter_unbekannt", erlaubt=list(BEFUGNISSE))
    if not isinstance(grund, str) or not grund.strip():
        raise kern.Verweigert("pflichtfeld_leer:grund")
    if len(grund) > GRUND_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=GRUND_MAX)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, SCHALTER_PRAEFIX)
        db.execute("INSERT INTO messakteur_schalter (id, befugnis, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?, ?)",
                   (kennung, befugnis, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "befugnis": befugnis, "stand": stand, "grund_sha256": _sha256(grund)}, akteur=akteur, db=db)
    return {"id": kennung, "befugnis": befugnis, "stand": stand}


@kern.antwortet
def einschalten_mensch(mensch, befugnis, grund):
    """`./firma messakteur schalten <Befugnis> an --grund … --mensch gruender`, nur der Gründer im eigenen Terminal."""
    return _schalten(mensch, befugnis, grund, AN, "messakteur.einschalten")


@kern.antwortet
def ausschalten_mensch(mensch, befugnis, grund):
    """`./firma messakteur schalten <Befugnis> aus --grund … --mensch gruender`, auf demselben Weg: der Widerruf jeder Befugnis."""
    return _schalten(mensch, befugnis, grund, AUS, "messakteur.ausschalten")
