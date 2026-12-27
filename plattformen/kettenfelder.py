"""S-720 (Z-38 A-k12, Träger SV-06 nach D-320; Feature F-178): Pflichtfelder der Handlungsliste. Zitat Z-36 k12 (k12_nachweiskette_vollstaendig_muss):
„Jede neue Handlung schreibt einen Eintrag mit Pflichtfeldern. Fehlt ein Feld, wird die Handlung verweigert (Test je Feld): Akteur als Rolle, nie
`mensch:gruender` bei einer Agentenhandlung; Grundlage aus: DA-2; Dauerauftrag DA-n; Go vorab; Freigabe mit Kennung; Chat-Klausel; Ziel; Zeit; Weg: Terminal,
C oder D.“ Die Handlungsliste steht in tests/test_kette_felder.py (`HANDLUNGEN`, S-711); je gelisteter Handlung trägt `HANDLUNGEN` hier ihre Regel.

Jedes Plattformmodul einer gelisteten Handlung ruft `pruefen` an seiner Schreibstelle, vor dem Schreiben und vor `kern.nachweis`, in derselben Transaktion
(Muster `fachtabellen.akteur`). Fehlt ein Feld, verweigert es `pflichtfeld_leer:<feld>`; dann entsteht weder ein DECIDED-Eintrag noch eine Zeile in einer
Fachtabelle, nur die REFUSED-Zeile der Kette (Entscheidung F4 des Gründers 03.12.). Akteur und Herkunft verweigern mit den Gründen aus S-415 und S-416
(`akteur_fehlt`, `herkunft_fehlt`). Herkunft der Felder (`felder`):
- Akteur und Herkunft aus dem Kontext, geprüft wie in S-415 und S-416 (`fachtabellen.pruefen`, `fachtabellen.herkunft_pruefen`).
- Grundlage: von der Handlung genannt (Kennung des Schalters `SVS-n` beim Stab, Entscheidung F1; Kennung der Bindung `GV-n` bei der Fortschreibung des Go
  vorab), sonst aus dem Kontext (`grundlage_aus_kontext`). Entscheidung E2 des Gründers 03.12.: Dauerauftrag DA-n, Go vorab, Freigabe mit Kennung,
  Chat-Klausel, Vollmacht (Fassung) und für eine Handlung des Gründers im eigenen Terminal `gruender_terminal`. Ein widerrufener oder unbekannter
  Dauerauftrag (so DA-2) verweigert `grundlage_ungueltig`, ebenso jede Art, die die Handlung nicht nimmt.
- Ziel: von der Handlung genannt (Kennung oder Liste von Kennungen). `ohne_ziel` nur bei `stab.zweites_auge` (Entscheidung F2), sonst `ziel_ungueltig`.
- Zeit: `kern.jetzt_iso`, dieselbe Quelle wie `ts` der Kettenzeile.
- Weg: `kern.weg_aus_kontext`, derselbe Wert wie `wie.weg` der Kettenzeile. Entscheidung E1 des Gründers 03.12.: Wertevorrat `kern.WEGE` mit `lauf` und
  `plattform`, je Handlung nur die Wege, die sie nimmt; jeder andere Wert `weg_ungueltig`. „D“ aus k12 ist nicht erklärt und kommt nicht vor.
Die Prüfung nimmt Rechte nur weg und gibt keine: kein Schalter, kein neues Verb. Checked by: tests/test_kette_felder.py."""
import re
from datetime import datetime

import fachtabellen
import kern

FELDER = ("akteur", "herkunft", "grundlage", "ziel", "zeit", "weg")
WEGE = (*kern.WEGE, "lauf", "plattform")  # E1: der Wertevorrat der Kette (`kern.weg_aus_kontext`)
GRUENDER = "mensch:gruender"
GRUENDER_TERMINAL = "gruender_terminal"  # E2: Grundlage einer eigenen Handlung des Gründers im eigenen Terminal
OHNE_ZIEL = "ohne_ziel"  # F2: nur `stab.zweites_auge`, wenn kein Ziel ableitbar ist
# E2: die Arten der Grundlage mit ihrer Form. Chat und Vollmacht tragen die Prüfsumme der Klausel bzw. die Fassung, wenn der Kontext sie nennt; Klauseltext,
# Zeit und Sitzung prüft `dauerauftrag.als_architekt`, bevor ein Kontext auf diesem Weg entsteht.
GRUNDLAGEN = {
    "dauerauftrag": re.compile(r"DA-[1-9][0-9]{0,8}"),
    "go_vorab": re.compile(r"GV-[1-9][0-9]{0,8}"),
    "freigabe": re.compile(r"(?:SVS|A)-[1-9][0-9]{0,8}"),
    "chat": re.compile(r"chat(?::[0-9a-f]{64})?"),
    "vollmacht": re.compile(r"vollmacht(?::[0-9A-Za-z._-]{1,64})?"),
    GRUENDER_TERMINAL: re.compile(re.escape(GRUENDER_TERMINAL)),
}
SCHALTER = re.compile(r"SVS-[1-9][0-9]{0,8}")  # F1: die Kennung des Schalters des Gründers (`stab_verb_schalter`)
# F1, F3: Lauf des Stabs oder Stab-Sitzung, Grundlage nur der Schalter SVS-n; `formen` engt die Art `freigabe` (SVS-n oder A-n) auf diese Form ein
_STAB = {"wege": ("lauf", "stab_sitzung"), "grundlagen": ("freigabe",), "formen": {"freigabe": SCHALTER}}
_WERKZEUG = {"wege": ("dauerauftrag",), "grundlagen": ("dauerauftrag",)}  # S-723, S-724: nur unter dem Dauerauftrag, unter dem der Schritt begann
HANDLUNGEN = {
    "planung.go_vorab": {"wege": ("terminal", "vollmacht"), "grundlagen": (GRUENDER_TERMINAL, "vollmacht")},  # E1: Terminal, Vollmacht solange S-697 gilt
    "planung.go_vorab_fortgeschrieben": {"wege": ("plattform",), "grundlagen": ("go_vorab",)},  # E1: nur die Plattform; E2: Kennung der Bindung
    "stab.rueckgabe": _STAB,
    "stab.epic_anlegen": _STAB,
    "stab.zweites_auge": {**_STAB, "ohne_ziel": True},
    "messakteur.ziel_akteur": {"wege": ("chat", "terminal"), "grundlagen": ("chat", GRUENDER_TERMINAL)},  # Architekt mit Chat-Klausel oder der Gründer
    **{f"werkzeugschritt.{name}": _WERKZEUG for name in ("git_richten", "integrieren", "uebernahme", "produkt_anlegen", "produkt_regeln", "team_anlegen",
                                                           "agent_anlegen", "pruefumgebung_bauen", "kriterium_ergebnis")},
}


def grundlage_aus_kontext(k):
    """Die Grundlage, die der Kontext `k` belegt, sonst '': auf dem Weg des Architekten die Kennung des Dauerauftrags, `chat[:<sha256>]` oder
    `vollmacht[:<Fassung>]`; für den Gründer im eigenen Terminal `gruender_terminal`."""
    k = k or {}
    auftrag = dict(k.get("auftrag") or {}) if k.get("architekt_weg") else {}
    art = auftrag.get("art")
    if art == "dauerauftrag":
        return str(auftrag.get("id") or "")
    if art == "chat":
        sha = str(auftrag.get("sha256") or "")
        return f"chat:{sha}" if re.fullmatch(r"[0-9a-f]{64}", sha) else "chat"
    if art == "vollmacht":
        fassung = str(auftrag.get("fassung") or "")[:64]
        return f"vollmacht:{fassung}" if re.fullmatch(r"[0-9A-Za-z._-]{1,64}", fassung) else "vollmacht"
    if k.get("art_akteur") == "mensch" and k.get("mensch") == GRUENDER and k.get("agent") == GRUENDER and k.get("herkunft") == "terminal":
        return GRUENDER_TERMINAL
    return ""


def grundlage_art(wert):
    """Die Art einer Grundlage nach ihrer Form (`GRUNDLAGEN`), sonst ''."""
    if not isinstance(wert, str):
        return ""
    return next((art for art, form in GRUNDLAGEN.items() if form.fullmatch(wert)), "")


def felder(handlung, k, grundlage=None, ziel=None):
    """Die sechs Pflichtfelder der laufenden Handlung, ungeprüft. `grundlage` None: aus dem Kontext."""
    return {"akteur": fachtabellen.PLATTFORM if k.get("art_akteur") == fachtabellen.PLATTFORM else k.get("agent") or "",
            "herkunft": fachtabellen.herkunft_aus(k),
            "grundlage": grundlage_aus_kontext(k) if grundlage is None else grundlage,
            "ziel": ziel,
            "zeit": kern.jetzt_iso(),
            "weg": kern.weg_aus_kontext(k)}


def _leer(wert):
    if isinstance(wert, (list, tuple)):
        return not wert or any(_leer(w) for w in wert)
    return not isinstance(wert, str) or not wert.strip()


def _grundlage_pruefen(handlung, regel, wert):
    art = grundlage_art(wert)
    if art not in regel["grundlagen"]:
        raise kern.Verweigert("grundlage_ungueltig", handlung=handlung, grundlage=str(wert)[:64], erlaubt=list(regel["grundlagen"]))
    form = regel.get("formen", {}).get(art)
    if form is not None and not form.fullmatch(wert):  # F1: beim Stab nur SVS-n, nicht jede Freigabe mit Kennung
        raise kern.Verweigert("grundlage_ungueltig", handlung=handlung, grundlage=wert[:64], erlaubt=list(regel["grundlagen"]), form=form.pattern)
    if art == "dauerauftrag":  # E2: ein widerrufener Dauerauftrag (DA-2) ist keine Grundlage mehr
        with kern.lesen() as db:
            zeile = db.execute("SELECT widerrufen FROM dauerauftraege WHERE id = ?", (wert,)).fetchone()
        if zeile is None or zeile["widerrufen"]:
            raise kern.Verweigert("grundlage_ungueltig", handlung=handlung, grundlage=wert, dauerauftrag="unbekannt" if zeile is None else "widerrufen",
                                  erlaubt=list(regel["grundlagen"]))


def pruefen(handlung, grundlage=None, ziel=None):
    """Prüft die Pflichtfelder der gelisteten Handlung `handlung` im laufenden Kontext, vor dem Schreiben. Weigert `kettenfelder_unbekannt` (keine Regel);
    Akteur und Herkunft mit den Gründen aus S-415 und S-416 (`fachtabellen.pruefen`: `akteur_fehlt`, `akteur_mensch_ohne_beleg`, `akteur_ohne_rolle`;
    `fachtabellen.herkunft_pruefen`: `herkunft_fehlt`, `herkunft_unbelegt`, …); dann `pflichtfeld_leer:<feld>` für Grundlage, Ziel, Zeit und Weg in dieser
    Reihenfolge; dann `grundlage_ungueltig`, `ziel_ungueltig`, `zeit_ungueltig`, `weg_ungueltig` (je mit `erlaubt`). Ohne Identität `identitaet_fehlt`.
    Liefert die Felder."""
    regel = HANDLUNGEN.get(handlung)
    if regel is None:
        raise kern.Verweigert("kettenfelder_unbekannt", handlung=str(handlung)[:64])
    k = kern.kontext()
    werte = felder(handlung, k, grundlage, ziel)
    fachtabellen.pruefen(werte["akteur"], k)
    fachtabellen.herkunft_pruefen(werte["herkunft"], k)
    for feld in FELDER[2:]:
        if _leer(werte[feld]):
            raise kern.Verweigert(f"pflichtfeld_leer:{feld}", handlung=handlung)
    _grundlage_pruefen(handlung, regel, werte["grundlage"])
    ziele = list(werte["ziel"]) if isinstance(werte["ziel"], (list, tuple)) else [werte["ziel"]]
    if OHNE_ZIEL in ziele and (not regel.get("ohne_ziel") or len(ziele) > 1):
        raise kern.Verweigert("ziel_ungueltig", handlung=handlung, ziel=OHNE_ZIEL)
    try:
        datetime.fromisoformat(werte["zeit"])
    except ValueError:
        raise kern.Verweigert("zeit_ungueltig", handlung=handlung) from None
    if werte["weg"] not in WEGE or werte["weg"] not in regel["wege"]:
        raise kern.Verweigert("weg_ungueltig", handlung=handlung, weg=str(werte["weg"])[:32], erlaubt=list(regel["wege"]))
    return werte


def plattform_kontext(name):
    """Der Kontext, unter dem die Plattform `name` eine Handlung ohne Menschen schreibt (Weg plattform, Akteur plattform): `fuer` nennt, wer davor handelte,
    wie `kern._akteur_felder` für eine Plattformidentität; Prozess, Lauf, Sitzung und Beleg bleiben. Eine Grundlage des Architekten trägt er nicht."""
    davor = kern.kontext()
    fuer = davor["fuer"] if davor["agent"] == "cli" else davor["agent"]
    return {**kern.plattform_kontext(name, fuer=fuer, beleg=davor["beleg"], lauf=davor["lauf"], sitzung=davor["sitzung"]), "prozess": davor["prozess"]}


def ziel_des_durchlaufs(db, lauf):
    """F2: das Ziel eines Durchlaufs über seinen Gegenstand (die Story) und die parent-Kette (`buchung.ziel_von`); `ohne_ziel`, wenn keines ableitbar ist.
    Die Tabelle `durchlaeufe` trägt keine eigene Spalte für das Ziel. Liest nur."""
    import buchung  # spät, wie die übrigen Plattformmodule
    story = lauf["story"] if "story" in lauf.keys() else ""
    return (buchung.ziel_von(db, story) if story else "") or OHNE_ZIEL
