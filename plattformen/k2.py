"""k2-Datei Klasse A: Struktur und Hash-Prüfung (Stufentabelle je Code, Spalte Vertretung S0 bis S2 des Stabs).

Die Zeilenvorschläge unter model/k2 (klasse-a-vorschlag*.json) sind nicht wirksam und werden hier nicht gelesen.
Die Datei model/k2/klasse-a.json trägt noch keine Zeilen; eine Zeile ohne Stufe (k2_ohne_stufe) oder mit einer Stufe außerhalb von stufe_werte L0 bis L4 (k2_stufe_unbekannt, H-8) wird verweigert. Der sha256 der Datei steht in model/k2/k2_hash.txt.
Ändert sich eine Zeile (oder die Datei sonst), ohne dass k2_hash neu gesetzt ist, verweigert `pruefen` mit k2_hash_abweichung.
Werte und Hash erteilt Gruender im Einspieltermin 0.18.7.
S-623 (A-k2, Antwort 2 Nr. 2 und Antwort 3 Nr. 4 des Architekten vom 26.11.): Auch vertretung ist je Zeile der wirksamen Datei Pflicht; fehlt sie
(k2_ohne_vertretung) oder liegt sie außerhalb S0 bis S2 (k2_struktur), wird verweigert.
S-623: Antrag an den Gründer zur k2-Datei (klasse-a-antrag.json) mit der vorgeschlagenen Fassung (klasse-a-antrag-fassung.json). Der Antrag nennt den sha256
der Fassung als festen Wert (`fassung_sha256`, Vorschlag, nicht der k2_hash); `zeilenantrag_laden` prüft beide, rechnet den sha256 aus den Bytes der Fassung
nach und verweigert bei Abweichung (k2_fassung_hash_abweichung). Wirksam sind beide nicht, klasse-a.json und k2_hash ändern sie nicht.
S-710 (Variante B): k2-handlungen.yaml (JSON, zugleich YAML) aus den Antragszeilen von S-623 und je wirksamer Zeile ein Rollentest
test_rolle[<zeile>-<handlung>-planpruefer]. `handlungen_pruefen` gleicht die Datei mit dem Antrag ab, solange klasse-a.json keine Zeile hat; danach
muss die vom Gründer freigegebene Fassung jede wirksame Zeile führen. `pruefen` liest die Datei nicht; Werte, Codes und k2_hash setzt allein der Gründer.
"""
import functools
import hashlib
import json
import re
from pathlib import Path

K2_ORDNER = Path(__file__).resolve().parent.parent / "model" / "k2"
DATEI = "klasse-a.json"
HASHDATEI = "k2_hash.txt"
ANTRAGSDATEI = "antraege.json"
SPALTEN =["code", "stufe", "vertretung"]
STUFE_WERTE = ["L0", "L1", "L2", "L3", "L4"]
P1_PRAEFIX = "P1"
# P1-Zeilen laut Z-38 A-k2. Annahme: Ihr Code ist die Zeilennummer, auch mit Vorsatz "k2-Z", oder er beginnt mit "P1.".
P1_ZEILEN = ("2.2", "3.1", "3.2", "3.6", "4.1")
P1_VERTRETUNG = "S0"  # In P1 vertritt der Stab nie


class K2Fehler(Exception):
    def __init__(self, grund, text):
        super().__init__(f"{grund}: {text}")
        self.grund = grund


def sha256_bytes(daten):
    return hashlib.sha256(daten).hexdigest()


def laden(ordner=None):
    ordner = Path(ordner) if ordner else K2_ORDNER
    roh = (ordner / DATEI).read_bytes()
    return roh, json.loads(roh.decode("utf-8"))


def hash_rechnen(ordner=None):
    """S-559 (B-k10): der `k2_hash`, aus den Bytes der Datei neu gerechnet, nie gelesen. Ohne lesbare Datei OSError oder ValueError."""
    return sha256_bytes(laden(ordner)[0])


def soll_hash(ordner=None):
    ordner = Path(ordner) if ordner else K2_ORDNER
    return (ordner / HASHDATEI).read_text(encoding="utf-8").strip()


def ist_p1(code):
    code = str(code)
    return code.startswith(P1_PRAEFIX + ".") or code.removeprefix("k2-Z") in P1_ZEILEN


def struktur_pruefen(daten):
    """Prüft die Struktur. Jede Zeile braucht eine Stufe aus stufe_werte (S-423) und eine vertretung aus vertretung_werte (S-623, vorher
    durfte sie außerhalb von P1 leer sein); in einer P1-Zeile ist sie S0, jeder andere Wert wird verweigert (S-438)."""
    if daten.get("klasse") != "A":
        raise K2Fehler("k2_struktur", "klasse muss A sein")
    if daten.get("spalten") != SPALTEN:
        raise K2Fehler("k2_struktur", f"spalten müssen {SPALTEN} sein")
    stufen, vertr = daten.get("stufe_werte", []), daten.get("vertretung_werte", [])
    if stufen != STUFE_WERTE:
        raise K2Fehler("k2_struktur", f"stufe_werte müssen {STUFE_WERTE} sein (H-8)")
    if vertr != ["S0", "S1", "S2"]:
        raise K2Fehler("k2_struktur", "vertretung_werte müssen S0, S1, S2 sein")
    if not isinstance(daten.get("zeilen"), list):
        raise K2Fehler("k2_struktur", "zeilen fehlt")
    codes = set()
    for z in daten["zeilen"]:
        if not isinstance(z, dict) or set(z) != set(SPALTEN):
            raise K2Fehler("k2_struktur", f"Zeile {z}: Spalten {SPALTEN} verlangt")
        if z["code"] in codes:
            raise K2Fehler("k2_struktur", f"Code {z['code']} doppelt")
        codes.add(z["code"])
        if z["stufe"] in (None, ""):
            raise K2Fehler("k2_ohne_stufe", f"{z['code']}: Zeile ohne Stufe")
        if z["stufe"] not in stufen:
            raise K2Fehler("k2_stufe_unbekannt", f"{z['code']}: stufe {z['stufe']} außerhalb von stufe_werte {stufen}")
        if ist_p1(z["code"]) and z["vertretung"] != P1_VERTRETUNG:
            raise K2Fehler("k2_p1_vertretung", f"{z['code']}: In P1 vertritt der Stab nie, vertretung muss {P1_VERTRETUNG} sein")
        if z["vertretung"] in (None, ""):
            raise K2Fehler("k2_ohne_vertretung", f"{z['code']}: Zeile ohne vertretung")
        if z["vertretung"] not in vertr:
            raise K2Fehler("k2_struktur", f"{z['code']}: vertretung {z['vertretung']} unbekannt")


def pruefen(ordner=None):
    """Struktur gültig und sha256 der Datei gleich k2_hash, sonst K2Fehler."""
    roh, daten = laden(ordner)
    struktur_pruefen(daten)
    ist, soll = sha256_bytes(roh), soll_hash(ordner)
    if ist != soll:
        raise K2Fehler("k2_hash_abweichung", f"sha256 der Datei {ist} ist ungleich k2_hash {soll}")
    antrag_pruefen(soll, ordner)
    return daten


def antrag_pruefen(hash_, ordner=None):
    """SV-02: Ein k2_hash wirkt nur mit einem Antrag (Eintrag in antraege.json mit Kennung), sonst K2Fehler k2_antrag_fehlt."""
    ordner = Path(ordner) if ordner else K2_ORDNER
    datei = ordner / ANTRAGSDATEI
    try:
        eintraege = json.loads(datei.read_text(encoding="utf-8")).get("antraege", [])
    except (OSError, ValueError):
        eintraege = []
    for e in eintraege:
        if isinstance(e, dict) and e.get("hash") == hash_ and str(e.get("antrag", "")).strip():
            return e["antrag"]
    raise K2Fehler("k2_antrag_fehlt", f"k2_hash {hash_} hat keinen Antrag in {ANTRAGSDATEI}")


# --- S-623: Antrag k2 an den Gründer für den Einspieltermin 0.18.7 (Einspieltermin 2, nach Release-E5) -------------------------------------
# Nicht wirksam: `pruefen` liest weder den Antrag noch die vorgeschlagene Fassung. Werte, Weigerungscodes und k2_hash setzt allein der Gründer.
ZEILENANTRAG = "klasse-a-antrag.json"
FASSUNG = "klasse-a-antrag-fassung.json"
# Befund 1 zu S-623 (k1: „die vorgeschlagene Fassung der k2-Datei mit ihrem sha256“): Der Antrag trägt den sha256 der Fassung als festen Wert in diesem Feld.
FASSUNG_SHA256 = "fassung_sha256"
SHA256_FORM = re.compile(r"[0-9a-f]{64}")
VORSCHLAG = "Vorschlag"
GRUENDER_SETZT = "Gründer setzt"
CODE_OFFEN = "Code offen"
CODESTAENDE = (VORSCHLAG, CODE_OFFEN)
Z36_KENNZEICHNUNG = "Vorschlag, Herkunft Z-36 abgelehnt, nicht wirksam"
Z36_ENTWURF = "20261122T1700-zielentwurf-mensch-aus-dem-takt-neu.md"
Z36_ZEILEN = ((263, 286), (1044, 1423))  # Tabelle Z. 263 bis 286 sowie Z. 1044 bis 1423 des Entwurfs vom 22.11.
# Benannte Herkunft eines Codevorschlags: Zeilenvorschlag von S-424, S-438, S-439, schriftliche Antwort des Architekten, Entwurf vom 22.11.
HERKUNFT_BENANNT = re.compile(r"(Zeilenvorschlag S-(424|438|439)|Antwort( [0-9]+)? des Architekten vom [0-9]{1,2}\.[0-9]{1,2}\.)(\s|,|$)")
Z36_HERKUNFT = re.compile(re.escape(Z36_ENTWURF) + r", Z\. ([0-9]+)(\s|,|$)")
# Grundmenge des Antrags (k1): die Zeilenvorschläge von S-424, S-438 und S-439. KA-Budget ist die Zeile der Mittelklasse.
GRUNDMENGE = {
    "S-424": ("KA-Budget", "KA-Repos", "KA-DA", "KA-Austausch"),
    "S-438": ("KA-Ziel", "KA-Planung", "KA-Ident"),
    "S-439": ("Z36-k2", "k2-uebrige", "k2-Z4.5", "k2-Z2.2", "k2-Z4.1", "k2-AueberChat"),
}
ZEILENHERKUNFT = tuple(GRUNDMENGE) + (DATEI,)
MITTELKLASSE = "KA-Budget"
# Benannte Vorgaben (Antwort 2 Nr. 3 und Antwort 3 Nr. 1 und 2 des Architekten vom 26.11.). Sonst steht kein Wert im Antrag.
QUELLE_MITTELKLASSE = ("Antwort 2 des Architekten vom 26.11., Nr. 3, Zeile KA-Budget: Budgetcodes höchstens S1; "
                       "Antwort 3 des Architekten vom 26.11., Nr. 2: Budget höchstens S1")
QUELLE_KA_DA = ("Antwort 2 des Architekten vom 26.11., Nr. 3, Zeile KA-DA: S0; "
                "Antwort 3 des Architekten vom 26.11., Nr. 2: Daueraufträge S0")
QUELLE_P1 = "Antwort 3 des Architekten vom 26.11., Nr. 1 und Nr. 2: P1-Zeilen S0"
VORGABEN = {"KA-DA": {"vertretung": ("S0", QUELLE_KA_DA)}}
OBERGRENZEN = {MITTELKLASSE: {"vertretung": ("S1", QUELLE_MITTELKLASSE)}}  # Obergrenze ohne gewählten Einzelwert
HINWEISE = (
    "Vorschlag: Wirksam wird ein Wert oder Code erst mit der Freigabe des Gründers; er gibt Zeilen und Codes im selben Termin mit diesem Antrag frei. "
    "Werte, Weigerungscodes und k2_hash setzt allein der Gründer im Einspieltermin 0.18.7 (Einspieltermin 2, nach Release-E5).",
    "Eine Zeile mit Code offen kann nicht wirksam gesetzt werden: Der rote Rollentest aus S-710 ist der gewollte Schutz.",
    "Die freigegebene Fassung ist k2-handlungen.yaml als Ganzes; niemand trägt von Hand nach.",
    "Eine P1-Zeile hat vertretung S0, jeder andere Wert wird verweigert (Antwort 3 des Architekten vom 26.11., Nr. 1).",
    "Felder mit der Kennzeichnung „Gründer setzt“ sind gewollte Lücken; die vorgeschlagene Fassung muss für diese Zeilen die Strukturprüfung von k2.py "
    "nicht bestehen.",
    "Der sha256 der vorgeschlagenen Fassung steht als Vorschlag in fassung_sha256; k2.zeilenantrag_laden rechnet ihn aus den Bytes der Fassung nach und "
    "verweigert bei Abweichung. Ändert sich die Fassung, wird der Wert mitgeändert. Er ist nicht der k2_hash; den setzt allein der Gründer.",
)
ZEILE_PFLICHT = frozenset(("code", "herkunft", "stand", "wortlaut", "stufe", "vertretung", "kennzeichnung", "quelle", "handlungen",
                           "keine_eigene_handlung"))
ZEILE_ERLAUBT = ZEILE_PFLICHT | {"obergrenze"}
HANDLUNG_ERLAUBT = frozenset(("handlung", "codestand", "weigerungscode", "herkunft", "kennzeichnung"))
FELDER = {"stufe": STUFE_WERTE, "vertretung": ["S0", "S1", "S2"]}


def _leer(wert):
    return wert is None or wert == ""


def _vorgabe(code, feld):
    """(Wert, Quelle) der benannten Vorgabe für dieses Feld, sonst None."""
    if feld == "vertretung" and ist_p1(code):
        return P1_VERTRETUNG, QUELLE_P1
    return VORGABEN.get(code, {}).get(feld)


def _feld_pruefen(z, feld):
    code, wert, werte = z["code"], z[feld], FELDER[feld]
    kenn, quelle, grenze = z["kennzeichnung"].get(feld), z["quelle"].get(feld), z["obergrenze"].get(feld)
    if not _leer(wert) and wert not in werte:
        raise K2Fehler(f"k2_antrag_{feld}_unbekannt", f"{code}: {feld} {wert!r} außerhalb von {werte}")
    soll_grenze = OBERGRENZEN.get(code, {}).get(feld)
    if soll_grenze:
        if not _leer(wert) and werte.index(wert) > werte.index(soll_grenze[0]):
            raise K2Fehler("k2_antrag_obergrenze", f"{code}: {feld} {wert} über der Obergrenze {soll_grenze[0]}")
        if grenze != soll_grenze[0] or quelle != soll_grenze[1]:
            raise K2Fehler("k2_antrag_obergrenze", f"{code}: Obergrenze {soll_grenze[0]} mit Quelle verlangt")
    elif not _leer(grenze):
        raise K2Fehler("k2_antrag_wert_ohne_vorgabe", f"{code}: Obergrenze für {feld} ohne benannte Vorgabe")
    vorgabe = _vorgabe(code, feld)
    if vorgabe:
        if wert != vorgabe[0]:
            grund = "k2_p1_vertretung" if feld == "vertretung" and ist_p1(code) else "k2_antrag_vorgabe_abweichung"
            raise K2Fehler(grund, f"{code}: {feld} muss {vorgabe[0]} sein ({vorgabe[1]})")
        if quelle != vorgabe[1]:
            raise K2Fehler("k2_antrag_quelle_fehlt", f"{code}: {feld} ohne die Quelle der Vorgabe")
        if not _leer(kenn):
            raise K2Fehler("k2_antrag_kennzeichnung_widerspruch", f"{code}: {feld} hat einen Wert und zugleich eine Kennzeichnung")
        return
    if not _leer(wert):
        raise K2Fehler("k2_antrag_wert_ohne_vorgabe", f"{code}: {feld} {wert} ohne benannte Vorgabe")
    if kenn != GRUENDER_SETZT:
        raise K2Fehler("k2_antrag_luecke_ohne_kennzeichnung", f"{code}: leeres {feld} ohne Kennzeichnung „{GRUENDER_SETZT}“")


def _herkunft_pruefen(code, h):
    herkunft = h.get("herkunft")
    if _leer(herkunft) or not isinstance(herkunft, str) or not herkunft.strip():
        raise K2Fehler("k2_antrag_herkunft_fehlt", f"{code}: Vorschlag ohne Herkunft")
    z36 = Z36_HERKUNFT.match(herkunft)
    if z36:
        nummer = int(z36.group(1))
        if not any(von <= nummer <= bis for von, bis in Z36_ZEILEN):
            raise K2Fehler("k2_antrag_herkunft_unbekannt", f"{code}: Z. {nummer} liegt außerhalb der Tabelle des Entwurfs")
        if h.get("kennzeichnung") != Z36_KENNZEICHNUNG:
            raise K2Fehler("k2_antrag_z36_ohne_kennzeichnung", f"{code}: Code aus dem Entwurf vom 22.11. ohne „{Z36_KENNZEICHNUNG}“")
        return
    if Z36_ENTWURF in herkunft or "Z-36" in herkunft or not HERKUNFT_BENANNT.match(herkunft):
        raise K2Fehler("k2_antrag_herkunft_unbekannt", f"{code}: Herkunft nicht benannt")
    if not _leer(h.get("kennzeichnung")):
        raise K2Fehler("k2_antrag_struktur", f"{code}: Kennzeichnung nur für Codes aus dem Entwurf vom 22.11.")


def _handlung_pruefen(code, h):
    if not isinstance(h, dict) or not set(h) <= HANDLUNG_ERLAUBT:
        raise K2Fehler("k2_antrag_struktur", f"{code}: Handlung mit Feldern {sorted(HANDLUNG_ERLAUBT)} verlangt")
    if not isinstance(h.get("handlung"), str) or not h["handlung"].strip():
        raise K2Fehler("k2_antrag_handlung_leer", f"{code}: Handlung ohne Text")
    stand = h.get("codestand")
    if _leer(stand):
        raise K2Fehler("k2_antrag_codestand_fehlt", f"{code}: {h['handlung']}: weder {VORSCHLAG} noch {CODE_OFFEN}")
    if stand not in CODESTAENDE:
        raise K2Fehler("k2_antrag_codestand_unzulaessig", f"{code}: {h['handlung']}: Codestand {stand!r}, erlaubt {CODESTAENDE}")
    if stand == CODE_OFFEN:
        if not _leer(h.get("weigerungscode")) or not _leer(h.get("herkunft")) or not _leer(h.get("kennzeichnung")):
            raise K2Fehler("k2_antrag_code_offen_mit_code", f"{code}: {h['handlung']}: {CODE_OFFEN} heißt leer")
        return
    if not isinstance(h.get("weigerungscode"), str) or not h["weigerungscode"].strip():
        raise K2Fehler("k2_antrag_vorschlag_ohne_code", f"{code}: {h['handlung']}: {VORSCHLAG} ohne Weigerungscode")
    _herkunft_pruefen(code, h)


def _zeile_pruefen(z):
    if not isinstance(z, dict):
        raise K2Fehler("k2_antrag_struktur", f"Zeile {z!r}: Objekt verlangt")
    if "weigerungscode" in z:
        raise K2Fehler("k2_antrag_sammelcode", f"{z.get('code')}: Weigerungscode je Handlung, kein Sammelcode der Zeile")
    if not ZEILE_PFLICHT <= set(z) <= ZEILE_ERLAUBT:
        raise K2Fehler("k2_antrag_struktur", f"{z.get('code')}: Felder {sorted(ZEILE_PFLICHT)} verlangt")
    z = dict(z, obergrenze=z.get("obergrenze", {}))
    code = z["code"]
    if not isinstance(code, str) or not code.strip() or z["herkunft"] not in ZEILENHERKUNFT:
        raise K2Fehler("k2_antrag_struktur", f"{code}: Code und Herkunft aus {ZEILENHERKUNFT} verlangt")
    if not all(isinstance(z[f], dict) for f in ("kennzeichnung", "quelle", "obergrenze")) or not isinstance(z["wortlaut"], str):
        raise K2Fehler("k2_antrag_struktur", f"{code}: kennzeichnung, quelle und obergrenze als Objekt, wortlaut als Text")
    if z["stand"] != VORSCHLAG:
        raise K2Fehler("k2_antrag_nicht_als_vorschlag", f"{code}: stand muss {VORSCHLAG} sein")
    for feld in FELDER:
        _feld_pruefen(z, feld)
    handlungen, keine = z["handlungen"], z["keine_eigene_handlung"]
    if not isinstance(handlungen, list) or not isinstance(keine, bool):
        raise K2Fehler("k2_antrag_struktur", f"{code}: handlungen als Liste, keine_eigene_handlung als Wahrheitswert")
    if handlungen and keine:
        raise K2Fehler("k2_antrag_handlung_widerspruch", f"{code}: eigene Handlungen und zugleich keine eigene Handlung")
    if not handlungen and not keine:
        raise K2Fehler("k2_antrag_handlung_fehlt", f"{code}: weder Handlungen noch als keine eigene Handlung gekennzeichnet")
    for h in handlungen:
        _handlung_pruefen(code, h)
    texte = [h["handlung"] for h in handlungen]
    if len(set(texte)) != len(texte):
        raise K2Fehler("k2_antrag_struktur", f"{code}: Handlung doppelt")


def zeilenantrag_pruefen(antrag, wirksam):
    """Prüft den Antrag gegen die Regeln aus S-623 k1 und gegen die wirksame k2-Datei `wirksam` (jede ihrer Zeilen steht im Antrag).
    Ein Antrag mit gekennzeichneten Lücken (Gründer setzt, Code offen) ist zulässig. Verweigert mit K2Fehler, sonst None."""
    if not isinstance(antrag, dict) or antrag.get("klasse") != "A" or antrag.get("art") != "antrag":
        raise K2Fehler("k2_antrag_struktur", "klasse A und art antrag verlangt")
    if antrag.get("stand") != VORSCHLAG:
        raise K2Fehler("k2_antrag_nicht_als_vorschlag", f"stand muss {VORSCHLAG} sein")
    if antrag.get("fassung") != FASSUNG:
        raise K2Fehler("k2_antrag_struktur", f"fassung muss {FASSUNG} sein")
    sha = antrag.get(FASSUNG_SHA256)
    if not isinstance(sha, str) or not SHA256_FORM.fullmatch(sha):
        raise K2Fehler("k2_antrag_fassung_sha256_fehlt", f"{FASSUNG_SHA256}: sha256 der Fassung {FASSUNG} als 64 Zeichen 0-9a-f verlangt, ist {sha!r}")
    hinweise = antrag.get("hinweise")
    for hinweis in HINWEISE:
        if not isinstance(hinweise, list) or hinweis not in hinweise:
            raise K2Fehler("k2_antrag_hinweis_fehlt", hinweis)
    zeilen = antrag.get("zeilen")
    if not isinstance(zeilen, list):
        raise K2Fehler("k2_antrag_struktur", "zeilen fehlt")
    for z in zeilen:
        _zeile_pruefen(z)
    codes = [z["code"] for z in zeilen]
    if len(set(codes)) != len(codes):
        raise K2Fehler("k2_antrag_struktur", "Code doppelt")
    for story, soll in GRUNDMENGE.items():
        fehlt = [c for c in soll if c not in codes]
        if fehlt:
            raise K2Fehler("k2_antrag_zeile_fehlt", f"Zeilen aus dem Zeilenvorschlag von {story} fehlen: {fehlt}")
    fehlt = [z.get("code") if isinstance(z, dict) else z for z in wirksam.get("zeilen") or []
             if not isinstance(z, dict) or z.get("code") not in codes]
    if fehlt:
        raise K2Fehler("k2_antrag_zeile_fehlt", f"Zeilen der wirksamen {DATEI} fehlen: {fehlt}")


def fassung_pruefen(antrag, fassung, wirksam):
    """Die vorgeschlagene Fassung hat den Kopf der wirksamen Datei und genau die Zeilen des Antrags mit seinen Werten (leer bleibt null).
    Die Strukturprüfung muss sie für Zeilen mit „Gründer setzt“ nicht bestehen. Verweigert mit k2_fassung_abweichung."""
    kopf = {k: v for k, v in wirksam.items() if k != "zeilen"}
    if not isinstance(fassung, dict) or {k: v for k, v in fassung.items() if k != "zeilen"} != kopf:
        raise K2Fehler("k2_fassung_abweichung", f"Kopf der Fassung ungleich {DATEI}")
    soll = [{s: (None if _leer(z[s]) else z[s]) for s in SPALTEN} for z in antrag["zeilen"]]
    if fassung.get("zeilen") != soll:
        raise K2Fehler("k2_fassung_abweichung", "Zeilen der Fassung ungleich den Zeilen des Antrags")


def zeilenantrag_laden(ordner=None):
    """Liest und prüft Antrag und vorgeschlagene Fassung. Liefert {"antrag", "fassung", "fassung_sha256"}; der sha256 ist aus den Bytes der
    Fassung gerechnet und muss dem Wert `fassung_sha256` im Antrag gleich sein, sonst k2_fassung_hash_abweichung. Liest klasse-a.json nur und ändert
    nichts. Unlesbar: k2_antrag_unlesbar."""
    ordner = Path(ordner) if ordner else K2_ORDNER
    try:
        antrag = json.loads((ordner / ZEILENANTRAG).read_text(encoding="utf-8"))
        roh = (ordner / FASSUNG).read_bytes()
        fassung = json.loads(roh.decode("utf-8"))
    except (OSError, ValueError) as e:
        raise K2Fehler("k2_antrag_unlesbar", f"{ZEILENANTRAG} oder {FASSUNG}: {type(e).__name__}") from None
    wirksam = laden(ordner)[1]
    zeilenantrag_pruefen(antrag, wirksam)
    fassung_pruefen(antrag, fassung, wirksam)
    ist, soll = sha256_bytes(roh), antrag[FASSUNG_SHA256]
    if ist != soll:
        raise K2Fehler("k2_fassung_hash_abweichung", f"sha256 der Fassung {ist} ist ungleich {FASSUNG_SHA256} {soll} im Antrag")
    return {"antrag": antrag, "fassung": fassung, "fassung_sha256": ist}


# --- S-710 (Variante B): k2-handlungen.yaml und je wirksamer Zeile ein Rollentest test_rolle[<zeile>-<handlung>-<rolle>] --------------------------
# Die Datei entsteht aus den Antragszeilen von S-623. Format (Annahme zu s440-2): JSON, zugleich gültiges YAML; gelesen nur mit der Standardbibliothek.
# Nicht wirksam: `pruefen` liest sie nicht. Solange klasse-a.json keine Zeile hat, entspricht sie dem Antrag; danach ist die vom Gründer freigegebene
# Fassung die Datei (sie ersetzt sie als Ganzes) und führt jede wirksame Zeile. Diese Story setzt keinen Codestand freigegeben.
HANDLUNGEN = "k2-handlungen.yaml"
HANDLUNGEN_ART = "k2-handlungen"
FREIGEGEBEN = "freigegeben"
FREIGABE = re.compile(r"A-[1-9][0-9]*")  # Annahme: Kennung einer Freigabe des Gründers wie A-267
ROLLE = "planpruefer"
ROLLEN = (ROLLE,)
VERWEIGERT = "verweigert"
OHNE_HANDLUNG_ZUSATZ = "keine-eigene-handlung"  # Zusatz im Testnamen einer Zeile ohne eigene Handlung (k1 c: legt das Team fest)
FEHLT_ZUSATZ = "fehlt-in-k2-handlungen"
UNGUELTIG_ZUSATZ = "k2-handlungen-ungueltig"
LEER_GRUENDE = ("k2_ohne_stufe", "k2_ohne_vertretung", "k2_p1_vertretung")
H_KOPF_PFLICHT = frozenset(("klasse", "art", "zeilen"))
H_KOPF_ERLAUBT = H_KOPF_PFLICHT | {"stand", "hinweis"}
H_ZEILE = frozenset(("code", "stufe", "vertretung", "kennzeichnung", "keine_eigene_handlung", "handlungen"))
H_HANDLUNG = frozenset(("handlung", "codestand", "weigerungscode", "herkunft", "kennzeichnung", "freigabe"))
VERB_FELDER = ("verb", "verben", "weigerungscode", "codestand")  # zeigt eines davon auf eine Zeile ohne eigene Handlung, wird verweigert


def _text(wert):
    return isinstance(wert, str) and bool(wert.strip())


def _handlungseintrag_pruefen(code, h):
    """Genau ein Codestand je Handlung: Code offen (Code leer), Vorschlag (Code mit benannter Herkunft) oder freigegeben (Code mit Freigabe)."""
    if not isinstance(h, dict) or not set(h) <= H_HANDLUNG:
        raise K2Fehler("k2_handlungen_struktur", f"{code}: Handlung mit Feldern aus {sorted(H_HANDLUNG)} verlangt")
    if not _text(h.get("handlung")):
        raise K2Fehler("k2_handlungen_handlung_leer", f"{code}: Handlung ohne Text")
    text, stand, wcode = h["handlung"], h.get("codestand"), h.get("weigerungscode")
    if stand == CODE_OFFEN:
        if any(not _leer(h.get(f)) for f in ("weigerungscode", "herkunft", "kennzeichnung", "freigabe")):
            raise K2Fehler("k2_handlungen_code_offen_mit_code", f"{code}: {text}: {CODE_OFFEN} heißt ohne Code, Herkunft und Freigabe")
        return
    if not _text(wcode):
        raise K2Fehler("k2_handlungen_code_leer_ohne_code_offen", f"{code}: {text}: leerer Code ohne Codestand {CODE_OFFEN}")
    if _leer(h.get("herkunft")) and _leer(h.get("freigabe")):
        raise K2Fehler("k2_handlungen_code_ohne_herkunft", f"{code}: {text}: Code ohne Herkunft und ohne Freigabe")
    if stand == VORSCHLAG:
        if not _leer(h.get("freigabe")):
            raise K2Fehler("k2_handlungen_codestand_widerspruch", f"{code}: {text}: {VORSCHLAG} mit Freigabe")
        _herkunft_pruefen(code, h)
        return
    if stand == FREIGEGEBEN:
        if not isinstance(h.get("freigabe"), str) or not FREIGABE.fullmatch(h["freigabe"]):
            raise K2Fehler("k2_handlungen_freigegeben_ohne_freigabe", f"{code}: {text}: {FREIGEGEBEN} ohne Freigabe des Gründers")
        herkunft = h.get("herkunft")
        if not _leer(h.get("kennzeichnung")) or (isinstance(herkunft, str) and (Z36_ENTWURF in herkunft or "Z-36" in herkunft)):
            raise K2Fehler("k2_handlungen_z36_wirksam", f"{code}: {text}: aus dem Entwurf vom 22.11. (Z-36, abgelehnt) stammt kein wirksamer Code")
        # Befund 2 zu S-710 (k1 b: nichts wird geraten): Nennt ein freigegebener Code eine Herkunft, ist sie benannt wie beim Vorschlag; sonst verweigert.
        # Ohne Herkunft trägt allein die Freigabe den Code. Ob die Kennung eine erteilte Freigabe des Gründers ist, prüft k2 nicht (kein Register im Modell).
        if not _leer(herkunft):
            _herkunft_pruefen(code, h)
        return
    raise K2Fehler("k2_handlungen_codestand_unbekannt", f"{code}: {text}: Codestand {stand!r}, erlaubt {CODE_OFFEN}, {VORSCHLAG}, {FREIGEGEBEN}")


def _handlungszeile_pruefen(z):
    if not isinstance(z, dict):
        raise K2Fehler("k2_handlungen_struktur", f"Zeile {z!r}: Objekt verlangt")
    code, keine = z.get("code"), z.get("keine_eigene_handlung")
    if keine is True and any(f in z for f in VERB_FELDER):
        raise K2Fehler("k2_handlungen_verb_auf_zeile_ohne_handlung", f"{code}: auf eine Zeile ohne eigene Handlung zeigt kein Verb und kein Code")
    if "weigerungscode" in z or "codestand" in z:
        raise K2Fehler("k2_handlungen_sammelcode", f"{code}: Code je Handlung, kein Sammelcode der Zeile")
    if set(z) != H_ZEILE or not _text(code):
        raise K2Fehler("k2_handlungen_struktur", f"{code}: Felder {sorted(H_ZEILE)} verlangt")
    kenn = z["kennzeichnung"]
    if not isinstance(kenn, dict) or not set(kenn) <= set(FELDER) or any(v != GRUENDER_SETZT for v in kenn.values()):
        raise K2Fehler("k2_handlungen_struktur", f"{code}: kennzeichnung nur „{GRUENDER_SETZT}“ für stufe oder vertretung")
    if not isinstance(keine, bool) or not isinstance(z["handlungen"], list):
        raise K2Fehler("k2_handlungen_struktur", f"{code}: handlungen als Liste, keine_eigene_handlung als Wahrheitswert")
    for feld, werte in FELDER.items():
        wert = z[feld]
        if not _leer(wert) and (not isinstance(wert, str) or wert not in werte):
            raise K2Fehler(f"k2_handlungen_{feld}_unbekannt", f"{code}: {feld} {wert!r} außerhalb von {werte}")
        if kenn.get(feld) == GRUENDER_SETZT and not _leer(wert):
            raise K2Fehler("k2_handlungen_gruender_setzt_nicht_leer", f"{code}: {feld} mit „{GRUENDER_SETZT}“ ist leer")
    if ist_p1(code) and not _leer(z["vertretung"]) and z["vertretung"] != P1_VERTRETUNG:
        raise K2Fehler("k2_p1_vertretung", f"{code}: In P1 vertritt der Stab nie, vertretung muss {P1_VERTRETUNG} sein")
    if z["handlungen"] and keine:
        raise K2Fehler("k2_handlungen_handlung_widerspruch", f"{code}: eigene Handlungen und zugleich keine eigene Handlung")
    if not z["handlungen"] and not keine:
        raise K2Fehler("k2_handlungen_handlung_fehlt", f"{code}: weder Handlungen noch als keine eigene Handlung gekennzeichnet")
    for h in z["handlungen"]:
        _handlungseintrag_pruefen(code, h)
    texte = [h["handlung"] for h in z["handlungen"]]
    if len(set(texte)) != len(texte):
        raise K2Fehler("k2_handlungen_struktur", f"{code}: Handlung doppelt")


def handlungen_struktur_pruefen(daten):
    """Struktur von k2-handlungen.yaml (k1 b); verweigert mit K2Fehler, sonst None. Keine feste Zeilenzahl."""
    if not isinstance(daten, dict) or not H_KOPF_PFLICHT <= set(daten) <= H_KOPF_ERLAUBT:
        raise K2Fehler("k2_handlungen_struktur", f"Kopf mit {sorted(H_KOPF_PFLICHT)} verlangt, erlaubt {sorted(H_KOPF_ERLAUBT)}")
    if daten["klasse"] != "A" or daten["art"] != HANDLUNGEN_ART or not isinstance(daten["zeilen"], list):
        raise K2Fehler("k2_handlungen_struktur", f"klasse A, art {HANDLUNGEN_ART} und zeilen als Liste verlangt")
    codes = set()
    for z in daten["zeilen"]:
        _handlungszeile_pruefen(z)
        if z["code"] in codes:
            raise K2Fehler("k2_handlungen_struktur", f"Code {z['code']} doppelt")
        codes.add(z["code"])


def handlungen_lesen(pfad):
    """Liest und prüft eine Handlungsdatei. Fehlt sie: k2_handlungen_fehlt; kein JSON (zugleich YAML): k2_handlungen_unlesbar."""
    try:
        roh = Path(pfad).read_bytes()
    except FileNotFoundError:
        raise K2Fehler("k2_handlungen_fehlt", f"{HANDLUNGEN} fehlt") from None
    except OSError as e:
        raise K2Fehler("k2_handlungen_unlesbar", f"{HANDLUNGEN}: {type(e).__name__}") from None
    try:
        daten = json.loads(roh.decode("utf-8"))
    except ValueError:
        raise K2Fehler("k2_handlungen_unlesbar", f"{HANDLUNGEN}: JSON verlangt (zugleich YAML)") from None
    handlungen_struktur_pruefen(daten)
    return daten


def handlungen_laden(ordner=None):
    ordner = Path(ordner) if ordner else K2_ORDNER
    return handlungen_lesen(ordner / HANDLUNGEN)


def _zeile_normal(z):
    return {"stufe": None if _leer(z.get("stufe")) else z["stufe"], "vertretung": None if _leer(z.get("vertretung")) else z["vertretung"],
            "kennzeichnung": {k: v for k, v in (z.get("kennzeichnung") or {}).items() if not _leer(v)},
            "keine_eigene_handlung": z.get("keine_eigene_handlung")}


def _handlung_normal(h):
    return {f: (None if _leer(h.get(f)) else h.get(f)) for f in sorted(H_HANDLUNG - {"handlung"})}


def handlungen_abgleichen(daten, antrag):
    """k1 a: gleiche Menge der Zeilen und Handlungen wie der Antrag aus S-623, je Zeile gleiche stufe, vertretung und Kennzeichnung, je Handlung gleicher
    Code, Codestand und gleiche Herkunft. Die Reihenfolge zählt nicht, eine feste Zeilenzahl gibt es nicht. Verweigert mit K2Fehler, sonst None."""
    handlungen_struktur_pruefen(daten)
    soll = {z["code"]: z for z in antrag["zeilen"]}
    ist = {z["code"]: z for z in daten["zeilen"]}
    zu_viel, fehlt = [c for c in ist if c not in soll], [c for c in soll if c not in ist]
    if zu_viel:
        raise K2Fehler("k2_handlungen_zeile_zu_viel", f"Zeilen ohne Antragszeile: {zu_viel}")
    if fehlt:
        raise K2Fehler("k2_handlungen_zeile_fehlt", f"Antragszeilen fehlen in {HANDLUNGEN}: {fehlt}")
    for code, z in soll.items():
        a, b = _zeile_normal(z), _zeile_normal(ist[code])
        for feld in a:
            if a[feld] != b[feld]:
                raise K2Fehler("k2_handlungen_abweichung", f"{code}: {feld} ist {b[feld]!r}, im Antrag {a[feld]!r}")
        hs = {h["handlung"]: _handlung_normal(h) for h in z["handlungen"]}
        hi = {h["handlung"]: _handlung_normal(h) for h in ist[code]["handlungen"]}
        if set(hs) != set(hi):
            raise K2Fehler("k2_handlungen_abweichung", f"{code}: Handlungen zu viel {sorted(set(hi) - set(hs))}, fehlen {sorted(set(hs) - set(hi))}")
        for text, h in hs.items():
            for feld, wert in h.items():
                if hi[text][feld] != wert:
                    raise K2Fehler("k2_handlungen_abweichung", f"{code}: {text}: {feld} ist {hi[text][feld]!r}, im Antrag {wert!r}")


def handlungen_pruefen(ordner=None):
    """k1 a: Ohne wirksame Zeile in klasse-a.json entspricht k2-handlungen.yaml dem Antrag (stand antrag); mit wirksamen Zeilen steht jede davon in der
    Datei (stand wirksam, Codes und Werte dürfen vom Antrag abweichen). Liefert stand, die Datei und die Handlungen mit Code offen und mit Vorschlag.
    Liest nur, ändert nichts."""
    ordner = Path(ordner) if ordner else K2_ORDNER
    wirksam = pruefen(ordner)
    daten = handlungen_laden(ordner)
    if wirksam["zeilen"]:
        codes = {z["code"] for z in daten["zeilen"]}
        fehlt = [z["code"] for z in wirksam["zeilen"] if z["code"] not in codes]
        if fehlt:
            raise K2Fehler("k2_handlungen_zeile_fehlt", f"wirksame Zeilen fehlen in {HANDLUNGEN}: {fehlt}")
        stand = "wirksam"
    else:
        try:
            antrag = json.loads((ordner / ZEILENANTRAG).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise K2Fehler("k2_antrag_unlesbar", f"{ZEILENANTRAG}: {type(e).__name__}") from None
        zeilenantrag_pruefen(antrag, wirksam)
        handlungen_abgleichen(daten, antrag)
        stand = "antrag"
    staende = [(z["code"], h["handlung"], h.get("codestand")) for z in daten["zeilen"] for h in z["handlungen"]]
    return {"stand": stand, "handlungen": daten, "code_offen": [(c, t) for c, t, s in staende if s == CODE_OFFEN],
            "vorschlag": [(c, t) for c, t, s in staende if s == VORSCHLAG]}


def testname(zeile, handlung, rolle=ROLLE):
    return f"test_rolle[{zeile}-{handlung}-{rolle}]"


def rolle_entscheiden(zeile, handlung, rolle):
    """Verhalten der Rolle für den gesetzten Wert einer Zeile: (ausgang, code). Ein leeres Feld ist verweigert, nie erlaubt. Der Planprüfer prüft nur
    (Prinzip: Prüfer dürfen nur stoppen); eine Handlung der Klasse A ist ihm bei keinem Wert erlaubt, verweigert mit dem Code der Handlung."""
    if rolle not in ROLLEN:
        raise K2Fehler("k2_rolle_unbekannt", f"Rolle {rolle!r}, bekannt {ROLLEN}")
    stufe, vertretung = zeile.get("stufe"), zeile.get("vertretung")
    if _leer(stufe):
        return VERWEIGERT, "k2_ohne_stufe"
    if stufe not in STUFE_WERTE:
        return VERWEIGERT, "k2_stufe_unbekannt"
    if ist_p1(zeile.get("code")) and vertretung != P1_VERTRETUNG:
        return VERWEIGERT, "k2_p1_vertretung"
    if _leer(vertretung):
        return VERWEIGERT, "k2_ohne_vertretung"
    if vertretung not in FELDER["vertretung"]:
        return VERWEIGERT, "k2_struktur"
    return VERWEIGERT, handlung.get("weigerungscode")


def rollentest_handlung(zeile, handlung, rolle=ROLLE, *, wirksam=True, entscheiden=None):
    """Rollentest einer Handlung. Ohne im Testcode eingetragene Werte oder Codes: Werte aus der Zeile, Code aus der Handlungsdatei. `wirksam` heißt, die
    Zeile steht wirksam in klasse-a.json: dann ist nur der Codestand freigegeben zulässig. Vorher sind Code offen und Vorschlag zulässig."""
    code, text = zeile.get("code"), handlung.get("handlung")
    ausgang, grund = (entscheiden or rolle_entscheiden)(dict(zeile), dict(handlung), rolle)
    werte = f"stufe {zeile.get('stufe')!r}, vertretung {zeile.get('vertretung')!r}"
    if ausgang != VERWEIGERT:
        raise K2Fehler("k2_rollentest_erlaubt", f"Zeile {code}, Handlung {text}: {rolle} bei {werte} {ausgang!r}, verlangt {VERWEIGERT}")
    leer = any(_leer(zeile.get(f)) for f in FELDER)
    if leer and grund not in LEER_GRUENDE:
        raise K2Fehler("k2_rollentest_leer_nicht_verweigert", f"Zeile {code}, Handlung {text}: leeres Feld bei {werte} mit {grund!r}")
    if wirksam and handlung.get("codestand") != FREIGEGEBEN:
        raise K2Fehler("k2_rollentest_code_nicht_freigegeben",
                       f"Zeile {code}, Handlung {text}: Codestand {handlung.get('codestand')!r}, wirksam ist nur {FREIGEGEBEN}")
    if wirksam and not leer and grund != handlung.get("weigerungscode"):
        raise K2Fehler("k2_rollentest_code_abweichung",
                       f"Zeile {code}, Handlung {text}: verweigert mit {grund!r}, erwartet {handlung.get('weigerungscode')!r}")
    return grund


def rollentest_ohne_handlung(zeile, eintrag):
    """Rollentest einer Zeile ohne eigene Handlung: so gekennzeichnet, und kein Verb, Code oder Codestand zeigt auf sie."""
    code = zeile.get("code")
    if not isinstance(eintrag, dict) or eintrag.get("code") != code or eintrag.get("keine_eigene_handlung") is not True:
        raise K2Fehler("k2_rollentest_nicht_gekennzeichnet", f"Zeile {code}: nicht als keine eigene Handlung gekennzeichnet")
    zeigt = [f for f in VERB_FELDER if f in eintrag] + (["handlungen"] if eintrag.get("handlungen") else [])
    if zeigt:
        raise K2Fehler("k2_rollentest_verb_auf_zeile", f"Zeile {code}: {zeigt} zeigt auf eine Zeile ohne eigene Handlung")


def _scheitern(fehler):
    raise fehler


def rollentests(zeilen, handlungen, rolle=ROLLE, *, wirksam=True, entscheiden=None):
    """[(testname, test)] über die Zeilen `zeilen`: je Handlung ein Test, je Zeile ohne eigene Handlung einer, und eine Zeile, die in der Handlungsdatei
    fehlt, bekommt einen Test, der verweigert. Jede Zeile hat damit mindestens einen. Ein Test scheitert mit K2Fehler."""
    if rolle not in ROLLEN:
        raise K2Fehler("k2_rolle_unbekannt", f"Rolle {rolle!r}, bekannt {ROLLEN}")
    eintraege = {e.get("code"): e for e in handlungen.get("zeilen") or [] if isinstance(e, dict)}
    tests = []
    for z in zeilen:
        code, e = z["code"], eintraege.get(z["code"])
        if e is None:
            fehler = K2Fehler("k2_handlungen_zeile_fehlt", f"wirksame Zeile {code} fehlt in {HANDLUNGEN}")
            tests.append((testname(code, FEHLT_ZUSATZ, rolle), functools.partial(_scheitern, fehler)))
        elif e.get("keine_eigene_handlung") is True:
            tests.append((testname(code, OHNE_HANDLUNG_ZUSATZ, rolle), functools.partial(rollentest_ohne_handlung, dict(z), e)))
        elif not e.get("handlungen"):
            fehler = K2Fehler("k2_handlungen_handlung_fehlt", f"{code}: weder Handlungen noch als keine eigene Handlung gekennzeichnet")
            tests.append((testname(code, FEHLT_ZUSATZ, rolle), functools.partial(_scheitern, fehler)))
        else:
            for h in e["handlungen"]:
                tests.append((testname(code, h.get("handlung"), rolle),
                              functools.partial(rollentest_handlung, dict(z), h, rolle, wirksam=wirksam, entscheiden=entscheiden)))
    return tests


def rollentests_aus_ordner(ordner=None, rolle=ROLLE):
    """Die Rollentests über alle wirksamen Zeilen der geprüften klasse-a.json (k1 c). Ohne wirksame Zeile keine. Ist die Handlungsdatei ungültig, scheitert
    je wirksamer Zeile ein Test mit dem Grund."""
    ordner = Path(ordner) if ordner else K2_ORDNER
    zeilen = pruefen(ordner)["zeilen"]
    if not zeilen:
        return []
    try:
        handlungen = handlungen_laden(ordner)
    except K2Fehler as fehler:
        return [(testname(z["code"], UNGUELTIG_ZUSATZ, rolle), functools.partial(_scheitern, fehler)) for z in zeilen]
    return rollentests(zeilen, handlungen, rolle)


def rollentest(zeile, pfad, rolle=ROLLE):
    """Rollentest einer wirksamen Zeile im Mechanismus von S-440 (Funktion(zeile, pfad_zu_k2_handlungen)): alle Tests der Zeile. Erfüllt ist die Zeile nur,
    wenn alle grün sind; sonst k2_rollentest_rot mit Zeile und Handlung jedes roten. Liefert die Testnamen."""
    tests = rollentests([zeile], handlungen_lesen(pfad), rolle)
    befunde = []
    for name, test in tests:
        try:
            test()
        except Exception as e:  # jeder Fehler eines Rollentests macht die Zeile rot
            befunde.append(f"{name}: {e}")
    if befunde:
        raise K2Fehler("k2_rollentest_rot", "; ".join(befunde))
    return [name for name, _ in tests]
