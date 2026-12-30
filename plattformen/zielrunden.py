"""S-543 (G-46 nach der Karte, T-10, D-21; Z-39 B-k7): Runden eines Zielentwurfs in P1 mit Zähler, Vorlage und Antwortfeldern.

Nach jedem Prüflauf (`zielpruefung`) legt die Plattform eine Runde vor (`vorlegen`): Ziel, Abweichung zur Vorrunde, Befunde nach Schwere, Rückfragen. Den Zähler
führt nur die Plattform. Geantwortet wird nur in Feldern (`antworten`): Urteil, je Rückfrage eine der Optionen, je Befund der Schwere hoch eine Begründung.
„passend“ verlangt zu jedem Befund der Schwere hoch eine Begründung (`befund_hoch_offen`). Antworten darf nur Gruender im eigenen Terminal, gelesen aus dem Kontext;
den Befehl dafür (`./firma ziel antworten`) hat `zielphase` (S-553), und der Stab vertritt ihn hier nicht.
Eine offene Runde verklemmt das Ziel nicht: Gilt ihr Prüflauf nicht mehr (Ziel geändert, Prüfer nicht mehr zulässig), ersetzt `vorlegen` sie nach einem neuen Prüflauf.
Sie bekommt das Urteil `ueberholt` (eine passende behält ihres), bleibt im Protokoll und zählt nicht (Annahme: gescheitert ist nur eine Runde, die Gruender zurückgibt). Geantwortet wird auf die
laufende `nummer` der Vorlage, sie kommt je Ziel nur einmal vor: Eine Antwort auf die alte Vorlage trifft nie die neue.

S-1678: Antrag und Erteilung tragen unabhängig vom Schalter der Zielphase den Sicherheitsfilter auf Zieltext samt Kriterien und die Bindung an die beantragte
Fassung (`ziel_sha256`). Bei Schalter aus entfallen an einem Ziel ohne laufenden Vorgang Prüflauf und Runde (`phase_gilt`), auch wenn ein Lauf gespeichert ist.
Zielantrag (`antrag_ergaenzen`): Hat das Ziel einen Prüflauf und gilt die Zielphase, verlangt der Antrag eine Runde zu genau diesem Lauf mit Urteil passend. Nennt der Antrag einen
`k2_hash`, rechnet die Plattform ihn nach (T-10, D-21), beim Antrag und noch einmal vor der Wirkung der Erteilung; sie setzt ihn nicht. `k10_hash` ist der
Referenzwert des Gründers: Er bleibt unverändert im Gegenstand. Die Plattform rechnet den Wert der Fähigkeiten-Tabelle selbst und vergleicht (S-558, H-k10-Regel),
beim Antrag und vor der Wirkung der Erteilung. Am Ziel mit Vorgang gibt ihn der Gründer mit seiner Antwort „passend“ an (`--k10-hash`); ohne ihn weder Antwort noch
Antrag noch Erteilung (`k10_referenz_fehlt`). Offen: Ohne Vorgang vergleicht die Plattform nur, wenn der Antrag den Wert nennt. S-557 (H-k2-Regel): `k2_block_hash`
ist der sha256 über den Tabellenblock `| Inventar |` im Feld messbar eines Zielkriteriums (`k2_block_hash`, `k2_block_rechnen`), getrennt von `k2_hash` (Bytes der
k2-Datei). Nennt ein Antrag ihn, rechnet die Plattform ihn nach, beim Antrag und vor der Erteilung; am Ziel mit Vorgang setzt sie ihn selbst und verlangt ihn
(`zielphase._k2_regel`). Jedes andere Feld, dessen Name einen Hash nennt, wird in jeder Tiefe verweigert, beim Antrag und vor der Erteilung (`zielantrag_hash_nicht_pruefbar`). S-544: ebenso
jedes Feld, dessen Wert einen Hash trägt (`HASH_WERT`: mindestens 32 Hexzeichen am Stück oder ein Verfahren wie `sha256:`), unter welchem Namen auch immer.
Grenze: Ein Hash in anderer Kodierung (Base64 ohne Verfahrensnamen, kürzer als 32 Hexzeichen) wird am Wert nicht erkannt.
`vorlegen` ruft der Takt nach jedem Prüflauf (`zielphase.pruefen_und_vorlegen`). `antworten` ruft nur `zielphase.antworten_mensch` (S-553).
S-544 (G-47 nach der Karte, T-58): Die Plattform rechnet die Hashes von Vorlage und Antwort und je Kriterium den seines Wortlauts; niemand gibt einen an. Stimmt ein
gespeicherter Text nicht mehr zu seinem Hash, gilt die Runde nicht. Eine Antwort kann Kriterien einzeln zurückgeben (`teile_zurueck`). Ein zurückgegebener Teil
wirkt nicht: Mit ihm ist das Urteil nie passend, und das Ziel geht nicht zum Antrag und wird nicht freigegeben, bis sein Wortlaut geändert ist oder eine
spätere Runde denselben Wortlaut mit Urteil passend beantwortet. Der Antrag und die Erteilung verlangen beide die passende Runde zum letzten Prüflauf: Ein neuer
Lauf, eine offene oder zurückgegebene Runde und ein Antrag aus der Zeit vor dem ersten Prüflauf lassen die Erteilung nicht wirken. Ein Teil,
der nicht zurückkam, ist damit noch nicht freigegeben. Die Teilfreigabe beim Zielantrag steht in `teilfreigabe` (S-546, Schalter aus).
S-548 (G-45): Runde n mit Protokoll, Hinweis ab Runde 3. Die Werte stehen in `zielrunden.json`; sind sie ungültig, gibt es keine Runde. Nach der letzten Runde legt die
Plattform keine weitere vor (`zielrunden_erschoepft`). Der Zähler beginnt neu nach einer Zielfreigabe (sie
verbraucht die Runden, `verbrauchen`; nach Impuls oder Rücknahme verlangt der Antrag einen neuen Prüflauf und eine neue Runde, S-544) und, Annahme, nach einer
letzten Runde mit Urteil passend: Erschöpft ist er nur, wenn die letzte Runde zurückkam. Einen Weg nach dem Termin mit Gruender gibt es hier nicht.
Das Protokoll (`protokoll`) entsteht aus den gespeicherten Runden, sein Hash steht im Zielantrag. Den
Hinweis an den Ersteller und die Eskalation nach der letzten Runde (`erschoepft`) sendet `zielphase`.
Checked by: tests/test_p1_probefirma.py, tests/test_b_k10_p1_teile.py."""
import hashlib
import json
import re
from pathlib import Path

import k10
import k2
import kern
import teilfreigabe
import zielfilter
import zielpruefung

DATEI = Path(__file__).with_name("zielrunden.json")
VERSION = 1
HINWEISE = ("stab_von_aussen", "andere_systematik")
URTEILE = ("passend", "zurueck")
ANTWORT_FELDER = {"urteil", "antworten", "begruendungen"}
ANTWORT_FELDER_OPTIONAL = {"teile_zurueck", "k10_hash"}
ANTRAG_FELDER = ("vorlage_sha256", "antwort_sha256", "protokoll_sha256")
FASSUNG_FELD = "ziel_sha256"  # S-1678: die beantragte Fassung des Ziels, in jedem Zielantrag
UEBERHOLT = "ueberholt"
UEBERHOLT_GRUENDE = ("zielpruefung_veraltet", "zielpruefung_pruefer_unbekannt", "zielpruefung_pruefer_ist_ersteller", "zielpruefung_pruefer_rolle")
# S-557 (H-k2-Regel): `k2_block_hash` ist der Hash des Tabellenblocks `| Inventar |` aus dem Feld messbar eines Zielkriteriums; `k2_hash` bleibt der sha256 der
# Bytes von `model/k2/klasse-a.json` (T-10, S-559). Zwei Werte, zwei Namen (Entscheidung 101).
K2_BLOCK_FELD = "k2_block_hash"
K2_KOPF = "| Inventar |"
REFERENZ_FELDER = ("k2_hash", "k10_hash", K2_BLOCK_FELD)  # zulässig nur oben im Gegenstand, alle werden nachgerechnet
HASH_NAME = re.compile(r"hash|(?<![a-z])sha(?![a-z])")
# S-544 (Befund der Kriterienprüfung): ein Hash am Wert, unter welchem Namen auch immer. Eine Folge von mindestens 32 Hexzeichen (md5 und länger) ohne
# angrenzenden Buchstaben oder Ziffer, oder ein Verfahren mit Trenner davor (`sha256:`, `SHA-256=`, `md5-`).
HASH_WERT = re.compile(r"(?<![0-9a-z])[0-9a-f]{32,}(?![0-9a-z])|(?<![a-z])(?:sha-?(?:1|224|256|384|512)|md5|blake2[bs]?)(?![a-z0-9])\s*[:=-]", re.IGNORECASE)


def _json(daten):
    return json.dumps(daten, ensure_ascii=False, sort_keys=True)


def regeln():
    """{hinweise: {Runde: Hinweis}, letzte_runde} aus den Daten. Jede Runde nach den ersten beiden braucht ihren Hinweis, genau in der festen Reihenfolge; sonst
    verweigert `zielrunden_daten_ungueltig`."""
    try:
        daten = json.loads(DATEI.read_text(encoding="utf-8"))
        hinweise = {int(n): h for n, h in daten["hinweise"].items()}
        gueltig = (type(daten["letzte_runde"]) is int and daten["version"] == VERSION
                   and [hinweise[n] for n in sorted(hinweise)] == list(HINWEISE) and sorted(hinweise) == list(range(3, daten["letzte_runde"] + 1)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        gueltig = False
    if not gueltig:
        raise kern.Verweigert("zielrunden_daten_ungueltig")
    return {"hinweise": hinweise, "letzte_runde": daten["letzte_runde"]}


def protokoll(db, ziel):
    """Das Protokoll aller Runden eines Ziels, älteste zuerst, mit Prüfer, Hashes und Urteil. Eine geänderte Runde und eine Lücke im Zähler werden verweigert."""
    zeilen = []
    for nummer, zeile in enumerate(db.execute("SELECT * FROM ziel_runden WHERE ziel = ? ORDER BY nummer", (ziel,)).fetchall(), 1):
        if zeile["nummer"] != nummer:
            raise kern.Verweigert("zielrunde_protokoll_lueckenhaft", nummer=nummer)
        lauf = _lauf(db, zeile)
        vorlage = json.loads(pruefen(zeile)["vorlage"])
        zeilen.append({"nummer": nummer, "runde": zeile["runde"], "prueflauf": zeile["prueflauf"], "pruefer": lauf["pruefer"], "kontext_sha256": vorlage["kontext_sha256"],
                       "runden_hinweis": vorlage["runden_hinweis"], "befunde": len(vorlage["befunde"]), "rueckfragen": len(vorlage["rueckfragen"]),
                       "vorlage_sha256": zeile["vorlage_sha256"], "antwort_sha256": zeile["antwort_sha256"], "urteil": zeile["urteil"], "von": zeile["von"],
                       "vorgelegt": zeile["vorgelegt"], "beantwortet": zeile["beantwortet"]})
    return zeilen


def letzte(db, ziel):
    return db.execute("SELECT * FROM ziel_runden WHERE ziel = ? ORDER BY nummer DESC LIMIT 1", (ziel,)).fetchone()


def _lauf(db, zeile):
    """Der Prüflauf einer Runde; ohne ihn ist das Protokoll lückenhaft."""
    lauf = db.execute("SELECT * FROM ziel_prueflaeufe WHERE id = ?", (zeile["prueflauf"],)).fetchone()
    if lauf is None:
        raise kern.Verweigert("zielrunde_protokoll_lueckenhaft", nummer=zeile["nummer"], prueflauf=zeile["prueflauf"])
    return lauf


def _ueberholt(db, zeile):
    """Die offene Runde ist nicht mehr zu beantworten, weil ihr Prüflauf nicht mehr gilt. Ein verändertes Paket ist kein solcher Fall: verweigert."""
    try:
        zielpruefung.kontext_gueltig(db, _lauf(db, zeile))
    except kern.Verweigert as e:
        if e.grund not in UEBERHOLT_GRUENDE:
            raise
        return True
    return False


def abweichung(vorher, nachher):
    """Was sich am Ziel seit der Vorrunde geändert hat: [{stelle, vorher, nachher}], leer bei gleichem Stand."""
    def flach(stand):
        return {**{f: stand[f] for f in zielpruefung.ZIEL_FELDER},
                **{f"{k['schluessel']}.{f}": k[f] for k in stand["kriterien"] for f in zielpruefung.kriterium_felder(k) if f not in ("schluessel", "version")}}
    alt, neu = flach(vorher), flach(nachher)
    return [{"stelle": s, "vorher": alt.get(s), "nachher": neu.get(s)} for s in sorted(set(alt) | set(neu)) if alt.get(s) != neu.get(s)]


def teile(stand):
    """{Schlüssel: sha256 des Kriteriums ohne Fassungsnummer}: Derselbe Wortlaut mit demselben Messzeitpunkt (S-498) gibt
    denselben Hash, auch nach erneutem Setzen."""
    return {k["schluessel"]: zielpruefung.sha256({f: k[f] for f in zielpruefung.kriterium_felder(k) if f != "version"}) for k in stand["kriterien"]}


def pruefen(zeile):
    """Die gespeicherte Vorlage und Antwort passen zu den Hashes, die die Plattform beim Schreiben gerechnet hat; sonst gilt die Runde nicht."""
    for feld in ("vorlage", "antwort"):
        text = zeile[feld]
        if (zielpruefung.sha256(json.loads(text)) if text else "") != zeile[f"{feld}_sha256"]:
            raise kern.Verweigert("zielrunde_hash_abweichung", runde=zeile["runde"], feld=feld)
    return zeile


def teile_zurueck(db, ziel):
    """Die Kriterien des Ziels, deren Wortlaut in einer Runde oder mit einer Teilfreigabe (S-546) zurückkam, seither derselbe ist und danach in keiner Runde
    passend war."""
    jetzt = teile(zielpruefung.ziel_stand(db, ziel))
    zurueck = set()
    for zeile in db.execute("SELECT * FROM ziel_runden WHERE ziel = ? AND antwort != '' ORDER BY nummer", (ziel,)).fetchall():
        vorlage, antwort = json.loads(pruefen(zeile)["vorlage"]), json.loads(zeile["antwort"])
        if antwort["urteil"] == "passend":
            zurueck -= set(vorlage["teile"].items())
        zurueck |= {(s, vorlage["teile"][s]) for s in antwort.get("teile_zurueck", [])}
    zurueck |= {(s, summe) for s, summe, nummer in teilfreigabe.zurueckgegeben(db, ziel) if not _danach_passend(db, ziel, s, summe, nummer)}  # S-546
    return sorted(s for s, summe in jetzt.items() if (s, summe) in zurueck)


def _danach_passend(db, ziel, schluessel, summe, nummer):
    """S-546: Eine spätere Runde als die der Teilfreigabe hat genau diesen Wortlaut mit Urteil passend beantwortet."""
    runden = db.execute("SELECT * FROM ziel_runden WHERE ziel = ? AND nummer > ? AND antwort != ''", (ziel, nummer)).fetchall()
    return any(json.loads(r["antwort"])["urteil"] == "passend" and json.loads(pruefen(r)["vorlage"])["teile"].get(schluessel) == summe for r in runden)


def _vorlage(lauf, nummer, runde, vorrunde, hinweis):
    ergebnis = json.loads(lauf["ergebnis"])
    befunde = sorted(ergebnis["befunde"], key=lambda b: zielpruefung.SCHWEREN.index(b["schwere"]))  # stabil: je Schwere in der Reihenfolge des Prüfers
    stand = json.loads(lauf["kontext"])["ziel"]
    return {"ziel": stand, "nummer": nummer, "runde": runde, "runden_hinweis": hinweis, "prueflauf": lauf["id"], "teile": teile(stand), "kontext_sha256": lauf["kontext_sha256"],
            "abweichung": abweichung(json.loads(vorrunde["vorlage"])["ziel"], stand) if vorrunde is not None else [],
            "befunde": [{"nummer": str(n), **b} for n, b in enumerate(befunde, 1)], "hinweise": ergebnis["hinweise"],
            "rueckfragen": [{"nummer": str(n), **r} for n, r in enumerate(ergebnis["rueckfragen"], 1)]}


def vorlegen(db, ziel):
    """Legt die nächste Runde zum letzten Prüflauf vor, in der offenen Transaktion. Liefert die Vorlage."""
    lauf = zielpruefung.letzter_lauf(db, ziel)
    if lauf is None:
        raise kern.Verweigert("zielrunde_ohne_prueflauf", ziel=ziel)
    zielpruefung.kontext_gueltig(db, lauf)
    vorrunde = letzte(db, ziel)
    if vorrunde is not None:
        pruefen(vorrunde)
    offen = vorrunde is not None and not vorrunde["antwort"]
    if offen and not _ueberholt(db, vorrunde):
        raise kern.Verweigert("zielrunde_offen", runde=vorrunde["runde"])
    if vorrunde is not None and vorrunde["prueflauf"] == lauf["id"]:
        raise kern.Verweigert("zielrunde_ohne_prueflauf", ziel=ziel, ersatz="Jede Runde braucht einen eigenen Prüflauf.")
    daten = regeln()
    nummer = vorrunde["nummer"] + 1 if vorrunde is not None else 1
    runde = _naechste_runde(vorrunde, offen or _ohne_antrag(db, ziel, vorrunde), daten["letzte_runde"])
    if runde > daten["letzte_runde"]:
        raise kern.Verweigert("zielrunden_erschoepft", runden=vorrunde["runde"], ersatz="Termin mit Gruender statt einer weiteren Runde.")
    vorlage = _vorlage(lauf, nummer, runde, vorrunde, daten["hinweise"].get(runde, ""))
    if offen:
        db.execute("UPDATE ziel_runden SET urteil = ? WHERE ziel = ? AND nummer = ?", (UEBERHOLT, ziel, vorrunde["nummer"]))
    db.execute("INSERT INTO ziel_runden (ziel, nummer, runde, prueflauf, vorlage, vorlage_sha256, vorgelegt) VALUES (?, ?, ?, ?, ?, ?, ?)",
               (ziel, nummer, runde, lauf["id"], _json(vorlage), zielpruefung.sha256(vorlage), kern.jetzt_iso()))
    kern.nachweis("zielrunden.vorlegen", {"ziel": ziel, "nummer": nummer, "runde": runde, "ueberholt": vorrunde["nummer"] if offen else 0,
                                          "prueflauf": lauf["id"], "befunde": len(vorlage["befunde"]),
                                          "rueckfragen": len(vorlage["rueckfragen"]), "vorlage_sha256": zielpruefung.sha256(vorlage)}, db=db)
    return vorlage


def _naechste_runde(vorrunde, ueberholt, letzte_runde):
    """Der Zähler der nächsten Runde. Eine überholte Runde hat niemand beurteilt, sie zählt nicht, eine passende ohne Antrag (`_ohne_antrag`) auch nicht. Nach einer
    Freigabe und nach einer passenden letzten Runde, zu der ein Antrag lief, beginnt er neu."""
    if vorrunde is None or vorrunde["freigabe"] or (not ueberholt and vorrunde["urteil"] == "passend" and vorrunde["runde"] >= letzte_runde):
        return 1
    return vorrunde["runde"] if ueberholt else vorrunde["runde"] + 1


def _ohne_antrag(db, ziel, runde):
    """Am Ziel mit Vorgang: Die passende Runde kam nicht bis zum Antrag der Plattform, weil sie vorher veraltete. Zurückgegeben hat sie niemand."""
    import zielphase  # spät: zielphase lädt dieses Modul
    vorgang = zielphase.zu_ziel(db, ziel) if runde is not None and runde["urteil"] == "passend" and not runde["freigabe"] else None
    return vorgang is not None and runde["nummer"] > zielphase.antrag_runde(db, ziel)  # auch der Antrag eines beendeten Vorgangs zählt


def erschoepft(db, ziel):
    """Die letzte Runde kam zurück und war die letzte zulässige: keine weitere Runde, sondern ein Termin mit dem Gründer."""
    zeile = letzte(db, ziel)
    return zeile is not None and not zeile["freigabe"] and zeile["urteil"] == "zurueck" and zeile["runde"] >= regeln()["letzte_runde"]


def veraltet(db, ziel):
    """Die letzte Runde ist offen oder passend, trug noch keine Freigabe, und ihr Prüflauf gilt nicht mehr: Es braucht einen neuen Lauf und eine neue Runde."""
    zeile = letzte(db, ziel)
    return zeile is not None and not zeile["freigabe"] and zeile["urteil"] in ("", "passend") and _ueberholt(db, zeile)


def ziel_geaendert(db, runde):
    """Das Ziel lautet anders als im Prüflauf dieser Runde."""
    return json.loads(_lauf(db, runde)["kontext"])["ziel"] != zielpruefung.ziel_stand(db, runde["ziel"])


def verbrauchen(db, ziel, freigabe):
    """Die Zielfreigabe verbraucht alle bisherigen Runden: Keine trägt danach noch einen Antrag."""
    db.execute("UPDATE ziel_runden SET freigabe = ? WHERE ziel = ? AND freigabe = ''", (freigabe, ziel))
    teilfreigabe.verbrauchen(db, ziel, freigabe)  # S-546


def _gruender():
    """Gruender selbst im eigenen Terminal, aus dem Kontext: nie aus einem Argument, nie auf dem Weg des Architekten, nie in einer Stab-Sitzung."""
    kern.nur_gruender_terminal()
    k = kern.kontext()
    if k["art_akteur"] != "mensch" or k["agent"] != "mensch:gruender" or k["beleg"] != "tty" or kern.weg_aus_kontext(k) != "terminal":
        raise kern.Verweigert("nur_gruender_terminal")
    return k["agent"]


def _antwort_pruefen(antwort, vorlage):
    if not isinstance(antwort, dict) or not ANTWORT_FELDER <= set(antwort) <= ANTWORT_FELDER | ANTWORT_FELDER_OPTIONAL or not all(
            isinstance(antwort[f], dict) for f in ("antworten", "begruendungen")):
        raise kern.Verweigert("zielrunde_antwort_ungueltig", erwartet=sorted(ANTWORT_FELDER))
    if antwort["urteil"] not in URTEILE:
        raise kern.Verweigert("zielrunde_urteil_ungueltig", erlaubt=list(URTEILE))
    zurueck = antwort.get("teile_zurueck", [])
    if not isinstance(zurueck, list) or not all(isinstance(s, str) and s in vorlage["teile"] for s in zurueck):
        raise kern.Verweigert("zielrunde_teil_unbekannt", erlaubt=sorted(vorlage["teile"]))
    if zurueck and antwort["urteil"] == "passend":
        raise kern.Verweigert("zielrunde_teil_zurueck", teile=sorted(set(zurueck)))
    fragen = {r["nummer"]: r["optionen"] for r in vorlage["rueckfragen"]}
    offen = sorted(set(fragen) - set(antwort["antworten"]))
    if offen:
        raise kern.Verweigert("zielrunde_rueckfrage_offen", nummern=offen)
    falsch = sorted(str(n) for n, wahl in antwort["antworten"].items() if n not in fragen or wahl not in fragen[n])
    if falsch:
        raise kern.Verweigert("zielrunde_antwort_ungueltig", nummern=falsch)
    hoch = {b["nummer"] for b in vorlage["befunde"] if b["schwere"] == "hoch"}
    if set(antwort["begruendungen"]) - hoch or not all(isinstance(t, str) and t.strip() for t in antwort["begruendungen"].values()):
        raise kern.Verweigert("zielrunde_antwort_ungueltig", erwartet="Begründung nur je Befund der Schwere hoch, nicht leer")
    fehlt = sorted(hoch - set(antwort["begruendungen"]))
    if antwort["urteil"] == "passend" and fehlt:
        raise kern.Verweigert("befund_hoch_offen", nummern=fehlt)


def antworten(db, ziel, nummer, antwort):
    """Die Antwort auf die offene Runde mit dieser laufenden Nummer, nur in Feldern und einmal. Liefert {ziel, nummer, runde, urteil}."""
    akteur = _gruender()
    zeile = letzte(db, ziel)
    if zeile is not None and zielpruefung.ziel_status(db, ziel) != "entwurf":  # nach der Freigabe ändert keine Antwort mehr etwas
        raise kern.Verweigert("status_falsch", status=zielpruefung.ziel_status(db, ziel))
    if zeile is None or type(nummer) is not int or zeile["nummer"] != nummer:
        raise kern.Verweigert("zielrunde_unbekannt", ziel=ziel, nummer=str(nummer)[:16])
    runde = zeile["runde"]
    if zeile["antwort"]:
        raise kern.Verweigert("zielrunde_beantwortet", runde=runde)
    vorlage = json.loads(pruefen(zeile)["vorlage"])
    zielpruefung.kontext_gueltig(db, _lauf(db, zeile))
    _antwort_pruefen(antwort, vorlage)
    teilfreigabe.antwort_pruefen(db, ziel, antwort.get("teile_zurueck", []))  # S-546
    _k10_referenz_pruefen(db, ziel, antwort)
    db.execute("UPDATE ziel_runden SET antwort = ?, antwort_sha256 = ?, urteil = ?, von = ?, beantwortet = ? WHERE ziel = ? AND nummer = ?",
               (_json(antwort), zielpruefung.sha256(antwort), antwort["urteil"], akteur, kern.jetzt_iso(), ziel, nummer))
    kern.nachweis("zielrunden.antworten", {"ziel": ziel, "nummer": nummer, "runde": runde, "urteil": antwort["urteil"], "antwort_sha256": zielpruefung.sha256(antwort)}, db=db)
    return {"ziel": ziel, "nummer": nummer, "runde": runde, "urteil": antwort["urteil"], "antwort_sha256": zielpruefung.sha256(antwort)}


def _k10_referenz_pruefen(db, ziel, antwort):
    """S-558: An einem Ziel mit Vorgang gibt der Gründer mit „passend“ seinen Referenzwert `k10_hash` an, und die Plattform vergleicht. Weglassen umgeht den Vergleich
    nicht (`k10_referenz_fehlt`). Ohne Vorgang oder mit „zurueck“ gehört das Feld nicht in die Antwort."""
    import zielphase  # spät: zielphase lädt dieses Modul
    gefordert = antwort["urteil"] == "passend" and zielphase.zu_ziel(db, ziel) is not None
    if gefordert:
        k10.pruefen(antwort)
    elif "k10_hash" in antwort:
        raise kern.Verweigert("zielrunde_antwort_ungueltig", erwartet="k10_hash nur mit Urteil passend an einem Ziel mit Zielvorgang")


def k2_hash_pruefen(gegenstand):
    """T-10, D-21: Ein `k2_hash` im Zielantrag ist nie bloß behauptet. Die Plattform rechnet den sha256 der Datei nach; weicht er ab oder lässt er sich nicht
    rechnen, wird der Antrag verweigert. Ohne das Feld gilt der Antrag wie bisher."""
    if "k2_hash" not in gegenstand:
        return
    try:
        gerechnet = k2.hash_rechnen()
    except (OSError, ValueError):
        raise kern.Verweigert("k2_hash_nicht_pruefbar") from None
    if gegenstand["k2_hash"] != gerechnet:
        raise kern.Verweigert("k2_hash_abweichung", gerechnet=gerechnet)


def k2_block_hash(text):
    """S-557 (Hash-Regel k2): sha256 über den Tabellenblock ab der Zeile `| Inventar |` mit Trennzeile bis zur letzten zusammenhängenden `|`-Zeile; UTF-8,
    Zeilen mit LF verbunden, kein LF am Ende, Leerzeichen am Zeilenende entfernt, CRLF als LF (`k10.bloecke`). Text außerhalb zählt nicht. Ohne Block ''.
    Mehr als ein Block: `k2_block_mehrdeutig`."""
    gefunden = k10.bloecke(text if isinstance(text, str) else "", K2_KOPF)
    if len(gefunden) > 1:
        raise kern.Verweigert("k2_block_mehrdeutig", bloecke=len(gefunden))
    return hashlib.sha256(gefunden[0].encode("utf-8")).hexdigest() if gefunden else ""


def k2_block_rechnen(db, ziel):
    """S-557: der `k2_block_hash` des Ziels aus dem Feld messbar seiner gültigen Kriterien (die Fassung, die mit der Zielfreigabe erteilt wird), '' ohne Block.
    Tragen mehrere Kriterien oder ein Kriterium mehrere Blöcke, wird nicht geraten: `k2_block_mehrdeutig`."""
    werte = [(k["schluessel"], k2_block_hash(k["messbar"])) for k in zielpruefung.ziel_stand(db, ziel)["kriterien"]]
    mit = [(schluessel, wert) for schluessel, wert in werte if wert]
    if len(mit) > 1:
        raise kern.Verweigert("k2_block_mehrdeutig", kriterien=sorted(schluessel for schluessel, _ in mit))
    return mit[0][1] if mit else ""


def k2_block_pruefen(db, ziel, gegenstand, gefordert=False):
    """S-557: Ein `k2_block_hash` im Zielantrag ist nie bloß behauptet; die Plattform rechnet ihn aus den Kriterien nach, beim Antrag und vor der Wirkung der
    Erteilung (`k2_block_hash_abweichung`, auch wenn das Ziel keinen Block hat). `gefordert` (Ziel mit Vorgang, `zielphase._k2_regel`): Trägt ein Kriterium den
    Block, fehlt das Feld nicht (`k2_block_hash_fehlt`). Sonst ohne das Feld wie bisher."""
    if K2_BLOCK_FELD not in gegenstand and not gefordert:
        return
    gerechnet = k2_block_rechnen(db, ziel)
    if K2_BLOCK_FELD not in gegenstand:
        if gerechnet:
            raise kern.Verweigert("k2_block_hash_fehlt", ziel=ziel)
        return
    if gegenstand[K2_BLOCK_FELD] != gerechnet or not gerechnet:
        raise kern.Verweigert("k2_block_hash_abweichung", gerechnet=gerechnet)


def k10_hash_pruefen(gegenstand):
    """S-558 (H-k10-Regel): Nennt ein Zielantrag einen `k10_hash`, rechnet die Plattform den Wert der Fähigkeiten-Tabelle nach und verweigert jede Abweichung
    (`k10_hash_abweichend`, `k10_referenz_fehlt` bei leerem Wert, `k10_tabelle_ungueltig`). Sie setzt ihn nie. Ohne das Feld gilt der Antrag wie bisher."""
    if "k10_hash" in gegenstand:
        k10.pruefen(gegenstand)


def fremde_hashes_pruefen(gegenstand):
    """D-21: Hashes sind keine freien Felder. Zulässig sind nur die der Plattform, der nachgerechnete `k2_hash`, der nachgerechnete `k2_block_hash` (S-557) und
    der nachgerechnete Referenzwert `k10_hash`, alle
    nur oben im Gegenstand. Jedes andere Feld, dessen Name einen Hash nennt, wird in jeder Tiefe verweigert. S-544: ebenso jedes Feld, dessen Wert einen Hash
    trägt (`HASH_WERT`), in jeder Tiefe und auch in Listen; ausgenommen sind nur die Werte der zulässigen Felder oben, die die Plattform selbst rechnet oder
    nachrechnet. Die Weigerung nennt die Pfade, nie den Wert."""
    bekannt = {*REFERENZ_FELDER, *zielpruefung.ANTRAG_FELDER, *ANTRAG_FELDER, FASSUNG_FELD}
    am_namen = {pfad for pfad in _feldpfade(gegenstand) if HASH_NAME.search(pfad.rpartition(".")[2].casefold()) and pfad not in bekannt}
    am_wert = {pfad for pfad, wert in _feldwerte(gegenstand, bekannt) if HASH_WERT.search(wert)}
    fremd = sorted(am_namen | am_wert)
    if fremd:
        raise kern.Verweigert("zielantrag_hash_nicht_pruefbar", felder=fremd)


def _feldwerte(wert, bekannt, davor=""):
    """S-544: (Pfad, Text) für jeden Text und jede Zahl in jeder Tiefe, Pfade wie in `_feldpfade`. Die Werte der zulässigen Felder oben (`bekannt`) bleiben
    außen vor, ihre Namen prüft `_feldpfade` weiter."""
    if isinstance(wert, dict):
        for feld, inhalt in wert.items():
            name = str(feld).replace(".", "/")  # wie in `_feldpfade`
            if davor or name not in bekannt:
                yield from _feldwerte(inhalt, bekannt, f"{davor}.{name}" if davor else name)
    elif isinstance(wert, list):
        for inhalt in wert:
            yield from _feldwerte(inhalt, bekannt, f"{davor}.[]" if davor else "[]")
    elif isinstance(wert, str):
        yield davor, wert
    elif isinstance(wert, int) and not isinstance(wert, bool):
        yield davor, str(wert)


def _feldpfade(wert, davor=""):
    """Alle Feldnamen in jeder Tiefe als Pfad `a.b`, auch in Listen."""
    if isinstance(wert, dict):
        for feld, inhalt in wert.items():
            name = str(feld).replace(".", "/")  # ein Punkt im Namen täuscht keine andere Tiefe vor
            yield davor + name
            yield from _feldpfade(inhalt, f"{davor}{name}.")
    elif isinstance(wert, list):
        for inhalt in wert:
            yield from _feldpfade(inhalt, f"{davor}[].")


def phase_gilt(db, ziel):
    """S-1678: Prüflauf und Runde gehören bei Schalter an zu Antrag und Erteilung, und an einem Ziel, dessen Vorgang nicht beendet ist (dessen Tore gelten wie
    bisher unabhängig vom Schalter). Ungültige Schalterdaten: `zielphase_daten_ungueltig`."""
    import zielphase  # spät: zielphase lädt dieses Modul
    return zielphase.aktiv() or zielphase.zu_ziel(db, ziel) is not None


def _fassung(db, ziel):
    """S-1678: der Hash der jetzigen Fassung (`zielpruefung.ziel_stand`), erst nach dem Sicherheitsfilter auf Zieltext samt Kriterien. Unabhängig vom Schalter."""
    stand = zielpruefung.ziel_stand(db, ziel)
    zielfilter.pruefen(stand)
    return zielpruefung.sha256(stand)


def _fassung_binden(db, gegenstand):
    """S-1678: Den Hash der beantragten Fassung setzt die Plattform; ein mitgegebener anderer Wert wird verweigert."""
    summe = _fassung(db, gegenstand["eintrag"])
    if FASSUNG_FELD in gegenstand and gegenstand[FASSUNG_FELD] != summe:
        raise kern.Verweigert("zielantrag_hash_abweichung", feld=FASSUNG_FELD)
    return {**gegenstand, FASSUNG_FELD: summe}


def _fassung_pruefen(db, gegenstand):
    """S-1678: Erteilt wird nur genau die beantragte Fassung. Ein Antrag ohne gebundene Fassung wirkt nie."""
    if gegenstand.get(FASSUNG_FELD) != _fassung(db, gegenstand["eintrag"]):
        raise kern.Verweigert("zielantrag_hash_abweichung", feld=FASSUNG_FELD,
                              ersatz="Den Antrag ablehnen und zur jetzigen Fassung des Ziels neu beantragen.")


def antrag_ergaenzen(db, gegenstand):
    """Der Gegenstand eines Zielantrags mit den Hashes der Plattform, immer mit der gebundenen Fassung (S-1678). Ohne Prüflauf oder ohne Zielphase
    (`phase_gilt`) nur die Prüfung von `k2_hash`, `k10_hash` und der fremden Hashes."""
    fremde_hashes_pruefen(gegenstand)
    k2_hash_pruefen(gegenstand)
    k2_block_pruefen(db, gegenstand.get("eintrag"), gegenstand)  # S-557
    k10_hash_pruefen(gegenstand)
    if not phase_gilt(db, gegenstand["eintrag"]):
        mitgegeben = [f for f in (*zielpruefung.ANTRAG_FELDER, *ANTRAG_FELDER) if f in gegenstand]
        if mitgegeben:
            raise kern.Verweigert("zielantrag_hash_abweichung", felder=mitgegeben)
        teilfreigabe.eingefroren_pruefen(db, gegenstand["eintrag"], teile(zielpruefung.ziel_stand(db, gegenstand["eintrag"])))  # S-546
        return _fassung_binden(db, gegenstand)
    gegenstand = zielpruefung.antrag_ergaenzen(db, gegenstand)
    lauf = zielpruefung.letzter_lauf(db, gegenstand["eintrag"])
    if lauf is None:
        if any(feld in gegenstand for feld in ANTRAG_FELDER):
            raise kern.Verweigert("zielantrag_hash_abweichung", felder=list(ANTRAG_FELDER))
        return _fassung_binden(db, gegenstand)
    runde = _passende_runde(db, gegenstand["eintrag"], lauf)
    return _fassung_binden(db, {**gegenstand, **_runde_hashes(db, gegenstand, runde)})


def _passende_runde(db, ziel, lauf):
    """Die letzte Runde, wenn sie zum letzten Prüflauf gehört, mit Urteil passend beantwortet und noch nicht mit einer Freigabe verbraucht ist; sonst verweigert."""
    runde = letzte(db, ziel)
    if runde is None or runde["prueflauf"] != lauf["id"] or runde["urteil"] != "passend":
        raise kern.Verweigert("zielrunde_nicht_passend", ziel=ziel, runde=runde["runde"] if runde is not None else 0)
    if runde["freigabe"]:
        raise kern.Verweigert("zielrunde_verbraucht", freigabe=runde["freigabe"], ersatz="Nach einer Freigabe einen neuen Prüflauf und eine neue Runde anfordern.")
    return runde


def _runde_hashes(db, gegenstand, runde):
    """Die Hashes der passenden Runde, aus den gespeicherten Texten gerechnet. Ein mitgegebener anderer Wert und ein zurückgegebener Teil werden verweigert."""
    pruefen(runde)
    gerechnet = {"vorlage_sha256": zielpruefung.sha256(json.loads(runde["vorlage"])), "antwort_sha256": zielpruefung.sha256(json.loads(runde["antwort"])),
                 "protokoll_sha256": zielpruefung.sha256(protokoll(db, runde["ziel"]))}
    for feld in ANTRAG_FELDER:
        if feld in gegenstand and gegenstand[feld] != gerechnet[feld]:
            raise kern.Verweigert("zielantrag_hash_abweichung", feld=feld)
    zurueck = teile_zurueck(db, gegenstand["eintrag"])
    if zurueck:  # T-58: nur freigegebene Teile wirken
        raise kern.Verweigert("teil_nicht_freigegeben", teile=zurueck)
    teilfreigabe.eingefroren_pruefen(db, runde["ziel"], teile(zielpruefung.ziel_stand(db, runde["ziel"])))  # S-546
    return gerechnet


def freigabe_pruefen(db, gegenstand):
    """S-1678: die Prüfung vor der Wirkung der Zielfreigabe. Mit Zielphase (`phase_gilt`) wie `erteilung_pruefen`; sonst ohne Prüflauf und Runde, aber immer mit
    Sicherheitsfilter und gebundener Fassung."""
    if phase_gilt(db, gegenstand["eintrag"]):
        erteilung_pruefen(db, gegenstand)
        return
    fremde_hashes_pruefen(gegenstand)
    k2_hash_pruefen(gegenstand)
    k2_block_pruefen(db, gegenstand.get("eintrag"), gegenstand)  # S-557
    k10_hash_pruefen(gegenstand)
    teilfreigabe.eingefroren_pruefen(db, gegenstand["eintrag"], teile(zielpruefung.ziel_stand(db, gegenstand["eintrag"])))  # S-546
    _fassung_pruefen(db, gegenstand)


def erteilung_pruefen(db, gegenstand):
    """I-13, T-58: Vor der Wirkung der Zielfreigabe rechnet die Plattform die Hashes noch einmal und verlangt dieselbe passende Runde wie beim Antrag.
    Nur der Antrag zu einem Ziel ohne Prüflauf und ohne Hash einer Runde wirkt ohne Runde. Immer mit Sicherheitsfilter und gebundener Fassung (S-1678).
    Direkt ruft sie auch die Teilfreigabe, die ohne Runde nichts ist, unabhängig vom Schalter der Zielphase."""
    fremde_hashes_pruefen(gegenstand)
    k2_hash_pruefen(gegenstand)
    k2_block_pruefen(db, gegenstand.get("eintrag"), gegenstand)  # S-557
    k10_hash_pruefen(gegenstand)
    zurueck = teile_zurueck(db, gegenstand["eintrag"])
    if zurueck:
        raise kern.Verweigert("teil_nicht_freigegeben", teile=zurueck)
    lauf = zielpruefung.letzter_lauf(db, gegenstand["eintrag"])
    if lauf is None:
        if letzte(db, gegenstand["eintrag"]) is not None or any(feld in gegenstand for feld in (*zielpruefung.ANTRAG_FELDER, *ANTRAG_FELDER)):
            raise kern.Verweigert("zielantrag_hash_abweichung", felder=list(ANTRAG_FELDER))
        _fassung_pruefen(db, gegenstand)
        return
    runde = _passende_runde(db, gegenstand["eintrag"], lauf)
    gerechnet = {"kontext_sha256": zielpruefung.kontext_gueltig(db, lauf), **_runde_hashes(db, gegenstand, runde)}
    if any(gegenstand.get(feld) != wert for feld, wert in gerechnet.items()):
        raise kern.Verweigert("zielantrag_hash_abweichung", felder=sorted(gerechnet))
    _fassung_pruefen(db, gegenstand)
