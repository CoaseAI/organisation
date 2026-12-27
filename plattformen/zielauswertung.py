"""S-721 (Z-38 A-k5, Z. 428): Ergebnis am Zielkriterium mit Pflichttestliste nur aus der Auswertung. Nur einschränkend: Ohne Liste, an Feature und Story und beim
Zurücksetzen auf `offen` prüft das Modul nichts; es gibt niemandem ein Recht.

Auswertung nach M-1: die JUnit-XML eigener, voller Messläufe der Plattform (angefordert von `takt`, ohne Auswahl, nicht übernommen) am Kopf des Hauptzweigs, zu
einer Story unter dem Ziel, deren Prüfsumme die Plattform beim Messen festgehalten hat (`messlauf_junit`), ausgewertet vom geprüften Auswertungsskript
(`zaehlung.auswertung_geprueft`). Es braucht jede pytest-Suite (`suiten`) jedes Produkts unter dem Ziel; hat eines keine, gilt keine Auswertung. Je Suite gilt der jüngste Lauf mit
Urteil, und ein Pflichttest muss in jeder Suite seines Produkts bestehen. Steht er in keiner
XML, fehlt er nur dann, wenn jedes Produkt seinen Pfad misst; sonst ist offen, zu welchem er gehört, und er ist nicht gemessen. Alles andere heißt `auswertung_fehlt`.
Die Läufe fordert `messen` im Takt selbst an, sobald unter dem Ziel alles am Ende ist; der Etappenlauf am selben Kopf zählt mit.
Grenzen: Die Marke ` zeit` (M-4) steht nicht im Kriterium und wird hier nicht gesetzt. Ein Produkt ohne pytest-Suite in seiner Zeile misst `messen` nicht.
Checked by: tests/test_zielauswertung.py."""
import hashlib
import json
import os
import subprocess

import kern

# Ein Name, den kein Testlauf trägt: Was sich nicht eindeutig auflösen lässt, zählt als fehlender Pflichttest.
NICHT_AUFGELOEST = "nicht_aufgeloest.py::{name}"
ANFORDERER = "takt"  # wie `etappenlauf.ANFORDERER`; nur für solche Läufe schreibt `messlauf.ausfuehren` ohne Zweck eine JUnit-XML
NACHLAUF_TAGE = 7  # S-721-4 (Annahme): so viele Läufe je Suite, Kopf und Definition nach den ersten `prueflauf.ROT_MAX`, höchstens einer je Kalendertag
SCHALTER_VOLL = frozenset({"-q"})  # M-1: keine Schalter, die Tests weglassen (-k, --deselect, -x, --lf)


def pflichttestliste(db, ziel, schluessel):
    """Die Pflichttestliste des Zielkriteriums in der aktuellen Fassung aller Träger (M-2, `planung._pflichttestlisten`), [] ohne Tests."""
    import backlog
    import planung
    ids = [ziel, *(z["id"] for z in db.execute(f"SELECT id FROM eintraege WHERE status <> 'verworfen' AND id IN ({kern.NACHFAHREN_SQL})", (ziel,)))]
    texte, traeger = {}, []
    for nr in ids:
        ebene = db.execute("SELECT ebene FROM eintraege WHERE id = ?", (nr,)).fetchone()["ebene"]
        for k in backlog._kriterien_aktuell(db, nr):
            texte[f"{nr}:{k['schluessel']}"] = (ebene, k["messbar"])
            traeger += [(nr, k["schluessel"], z["traeger"]) for z in db.execute(
                "SELECT traeger FROM kriterium_traeger WHERE eintrag = ? AND schluessel = ?", (nr, k["schluessel"]))]
    return planung._pflichttestlisten([f"{ziel}:{schluessel}"], texte, traeger)[0]["tests"]


def _junit(kennung, sha256):
    """Die Bytes der JUnit-XML des Messlaufs oder None: keine Datei, ein Link oder eine andere Prüfsumme."""
    try:
        with open(os.open(kern.laufzeit() / "messlauf_junit" / f"{kennung}.xml", os.O_RDONLY | os.O_NOFOLLOW), "rb") as datei:
            daten = datei.read()
    except OSError:
        return None
    return daten if hashlib.sha256(daten).hexdigest() == sha256 else None


def _kopf(produkt):
    """Der Commit am Kopf des Hauptzweigs oder "": kein Repo, kein Zweig, git nicht lesbar."""
    import integration
    import prueflauf
    repo = kern.home() / "produkte" / produkt
    if not (repo / ".git").is_dir():
        return ""
    try:
        zweig = integration.hauptzweig(produkt)
        antwort = prueflauf._git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{zweig}^{{commit}}") if zweig else None
    except (OSError, subprocess.SubprocessError, kern.Verweigert, prueflauf._Fehler):
        return ""
    return antwort.stdout.strip() if antwort is not None and antwort.returncode == 0 else ""


def suiten(m, produkt):
    """Die pytest-Suiten, deren volle Läufe die Auswertung des Produkts braucht: die aus `vor_zustimmung`, ohne eine solche die aus `messlauf_nur_mit_auswahl`
    (Grenze: S-676 lässt diese Suite „für Messläufe mit Auswahl“ zu; ob die Zielmessung sie voll messen darf, ist zu entscheiden, OFFEN.md S-721-4). Leer, wenn die Zeile eine unbekannte Prüfung oder eine Suite nennt, deren Befehl
    nicht voll misst (fail-closed)."""
    import prueflauf
    bekannt = prueflauf.pruefungen(m)
    pflicht = prueflauf.vor_zustimmung(m).get(produkt, [])
    if any(p not in bekannt for p in pflicht):
        return []
    liste = [p for p in pflicht if prueflauf.ist_pytest(bekannt[p])] or prueflauf.messlauf_nur_mit_auswahl(m).get(produkt, [])
    rest = [a for p in liste for a in bekannt[p]["befehl"][len(prueflauf.PYTEST):]]
    return [] if any("::" in a or (a.startswith("-") and a not in SCHALTER_VOLL) for a in rest) else liste


def _verlangt(db, ziel, m):
    """[(produkt, [Suite])] der Produkte, in denen eine nicht verworfene Story unter dem Ziel einen berichteten Stand hat; ohne pytest-Suite mit
    leerer Liste."""
    produkte = [z["produkt"] for z in db.execute(
        "SELECT DISTINCT b.produkt FROM berichtsstaende b JOIN eintraege e ON e.id = b.story AND e.runde = b.runde "
        f"WHERE e.status <> 'verworfen' AND e.id IN ({kern.NACHFAHREN_SQL}) ORDER BY b.produkt", (ziel,)).fetchall()]
    return [(p, suiten(m, p)) for p in produkte]


def _gemessen(name, suiten_, m):
    """Liegt die Knoten-ID in einem Pfad einer dieser Suiten eines Produkts? Eine Suite ohne Pfad misst alles in ihrem Produkt, in keinem anderen."""
    import prueflauf
    bekannt = prueflauf.pruefungen(m)
    datei = name.split("::")[0]
    for suite in suiten_:
        pfade = [a.rstrip("/") for a in bekannt[suite]["befehl"][len(prueflauf.PYTEST):] if not a.startswith("-")]
        if not pfade or any(p == "." or datei == p or datei.startswith(p + "/") for p in pfade):
            return True
    return False


def _aussicht(liste, verlangt, m):
    """Kann eine Auswertung gelingen? Jedes Produkt hat eine Suite, und jede Knoten-ID liegt in den Pfaden mindestens eines Produkts."""
    return all(s for _, s in verlangt) and all(any(_gemessen(n, s, m) for _, s in verlangt) for n in liste if "::" in n)


def _gleicher_befehl(befund, definition):
    """Lief mit der Definition des Commits derselbe Befehl, den das Modell jetzt nennt? Verglichen werden alle Felder von `planung.befehl_felder`; ein Befund von
    vor dieser Prüfsumme hat nur den Befehl."""
    import planung
    if "pruefung_sha256" in befund:
        return befund["pruefung_sha256"] == planung.befehl_sha(definition)
    return befund.get("pruefung_befehl") == (planung.befehl_felder(definition) or {}).get("befehl")


def _gilt(zeile, m):
    """Urteil mit dem Befehl des laufenden Modells, und die Zahlen der JUnit-XML passen zum Ausgang des Laufs."""
    import prueflauf
    definition = prueflauf.pruefungen(m).get(zeile["pruefung"])
    try:
        befund = json.loads(zeile["befund"] or "{}")
    except ValueError:
        return False
    junit = befund.get("junit") if isinstance(befund, dict) else None
    if definition is None or not isinstance(junit, dict) or any(type(junit.get(z)) is not int for z in ("tests", "fehlschlaege", "fehler")):
        return False
    if befund.get("befehl_abweichend") or befund.get("neu_mitgelaufen"):
        return False
    gleich = _gleicher_befehl(befund, definition) if befund.get("pruefung_aus_commit") else zeile["definition"] == prueflauf.definition_sha(definition)
    rot = junit["fehlschlaege"] + junit["fehler"] > 0
    return gleich and junit["tests"] > 0 and (zeile["zustand"], zeile["grund"]) == (("rot", "exit 1") if rot else ("gruen", ""))


def _lauf(db, ziel, produkt, kopf, suite, m):
    """(Zeile, Bytes) des jüngsten vollen Laufs der Suite am Kopf oder None: kein Lauf, ohne JUnit oder nicht geltend. Kein älterer ersetzt den jüngsten."""
    zeile = db.execute("SELECT m.*, j.sha256 FROM messlaeufe m LEFT JOIN messlauf_junit j ON j.messlauf = m.id AND j.commit_hash = m.commit_hash "
                       "WHERE m.produkt = ? AND m.commit_hash = ? AND m.pruefung = ? AND m.angefordert_von = ? AND m.ursprung = '' AND m.auswahl = '' "
                       f"AND m.zustand IN ('gruen', 'rot') AND m.story IN ({kern.NACHFAHREN_SQL}) ORDER BY m.rowid DESC LIMIT 1",
                       (produkt, kopf, suite, ANFORDERER, ziel)).fetchone()
    if zeile is None or not zeile["sha256"] or not _gilt(zeile, m):
        return None
    daten = _junit(zeile["id"], zeile["sha256"])
    return None if daten is None else (dict(zeile), daten)


def _laeufe(db, ziel, m):
    """Je verlangter Suite (Zeile, Bytes); [], sobald einer fehlt."""
    laeufe = []
    for produkt, liste in _verlangt(db, ziel, m):
        if not liste:
            return []
        kopf = _kopf(produkt)
        for suite in liste:
            lauf = _lauf(db, ziel, produkt, kopf, suite, m) if kopf else None
            if lauf is None:
                return []
            laeufe.append(lauf)
    return laeufe


def _zuordnen(modul, liste, je_produkt):
    """{produkt: [Knoten]}: jeder Name zu dem einen Produkt, dessen JUnit-XML ihn trägt; eine Knoten-ID bleibt, `test_x` wird zum einzigen gleichnamigen Test.
    Was kein oder mehr als ein Test ist, steht als fehlender Pflichttest beim ersten Produkt."""
    ziel = {p: [] for p in je_produkt}
    for name in liste:
        if "::" in name:
            treffer = [(p, name) for p, faelle in je_produkt.items() if modul.knoten_zu_junit(name) in faelle]
        else:
            treffer = [(p, f"{klasse.replace('.', '/')}.py::{test}") for p, faelle in je_produkt.items() for klasse, test in faelle if test == name]
        if len(treffer) == 1 and modul.knoten_zu_junit(treffer[0][1]) in je_produkt[treffer[0][0]]:
            ziel[treffer[0][0]].append(treffer[0][1])
        else:
            ziel[next(iter(ziel))].append(name if "::" in name and not treffer else NICHT_AUFGELOEST.format(name=name.split("::")[-1]))
    return ziel


def auswerten(db, ziel, schluessel, liste, m=None):
    """Die Auswertung zur Liste als {ergebnis, grund, laeufe: [{messlauf, produkt, commit, sha256_junit, sha256_liste}]} oder None ohne geltende Messläufe.
    Ein Test, der in einer XML doppelt vorkommt, heißt ebenfalls None: Das Skript sähe nur den letzten."""
    import xml.etree.ElementTree as ET
    import zaehlung
    m = m or kern.modell()
    laeufe = _laeufe(db, ziel, m)
    verlangt = _verlangt(db, ziel, m)
    if not laeufe or not _aussicht(liste, verlangt, m):
        return None
    modul = zaehlung.auswertung_geprueft()
    je_produkt, ergebnisse = {}, []
    try:
        for zeile, daten in laeufe:
            if "<!" in daten.decode("utf-8"):
                return None
            faelle = modul.junit_lesen(daten)
            if len(list(ET.fromstring(daten).iter("testcase"))) != len(faelle):
                return None
            je_produkt.setdefault(zeile["produkt"], set()).update(faelle)
        for name in (n for n in liste if "::" in n):
            if not any(modul.knoten_zu_junit(name) in faelle for faelle in je_produkt.values()) and not all(_gemessen(name, s, m) for _, s in verlangt):
                return None
        knoten = _zuordnen(modul, liste, je_produkt)
        for zeile, daten in laeufe:
            if knoten[zeile["produkt"]]:
                text = "".join(f"{k}\n" for k in knoten[zeile["produkt"]])
                ergebnisse.append((zeile, modul.auswerten(f"{ziel}:{schluessel}", daten, text, zeile["commit_hash"])))
    except (ValueError, KeyError, ET.ParseError):
        return None
    return {"ergebnis": "erfuellt" if all(e["ergebnis"] == "erfuellt" for _, e in ergebnisse) else "nicht_erfuellt",
            "grund": sorted({g for _, e in ergebnisse for g in e["grund"]}),
            "laeufe": [{"messlauf": z["id"], "produkt": z["produkt"], "commit": z["commit_hash"], "sha256_junit": e["sha256_junit"],
                        "sha256_liste": e["sha256_liste"]} for z, e in ergebnisse]}


def _offen(db, ziel, verlangt, m):
    """Ein Zielkriterium mit Pflichttestliste ohne `erfuellt`, zu dem eine Auswertung gelingen kann."""
    import ergebnisse
    listen = (pflichttestliste(db, ziel, s) for s, k in ergebnisse.ergebnisse_aktuell(db, ziel).items() if k["status"] != "erfuellt")
    return any(liste and _aussicht(liste, verlangt, m) for liste in listen)


def _zaehlt_zur_grenze(zeile, m):
    """Zählt der beendete Lauf auf die Obergrenze? Nur ein Urteil (gruen, rot) mit der geltenden Definition: Ein Infrastrukturfehler (`fehler`) und eine seither
    geänderte Definition sagen nichts darüber, ob der nächste Lauf gilt. Lief die Definition des Commits, zählt der Lauf, solange der Befehl des Modells (alle Felder,
    `_gleicher_befehl`) von ihr abweicht wie beim Lauf oder noch derselbe ist. Das sagt nur, ob weiter gemessen wird; als Ergebnis gilt allein `_gilt`."""
    import prueflauf
    if zeile["zustand"] not in ("gruen", "rot"):
        return False
    definition = prueflauf.pruefungen(m).get(zeile["pruefung"])
    try:
        befund = json.loads(zeile["befund"] or "{}")
    except ValueError:
        befund = {}
    if not isinstance(befund, dict) or not befund.get("pruefung_aus_commit"):
        return zeile["definition"] == prueflauf.definition_sha(definition)
    gleich = zeile["definition"] == prueflauf.definition_sha(definition) or _gleicher_befehl(befund, definition)
    return not gleich if befund.get("befehl_abweichend") else gleich


def _faellig(db, ziel, produkt, kopf, suite, m):
    """Ist an diesem Kopf ein Lauf fällig: „ja“, „“ oder „ende“ (keiner mehr)? Kein offener Lauf; bis `prueflauf.ROT_MAX` sofort, danach einer je Kalendertag, gleich wie
    der letzte endete. Nach `ROT_MAX` und `NACHLAUF_TAGE` Läufen, die zählen (`_zaehlt_zur_grenze`), ist Ende; ein reparierter Befehl oder eine reparierte
    Infrastruktur löst wieder einen Lauf aus, spätestens am nächsten Kalendertag."""
    import messlauf
    import prueflauf
    zeilen = db.execute("SELECT zustand, beendet, pruefung, definition, befund FROM messlaeufe WHERE produkt = ? AND commit_hash = ? AND pruefung = ? AND angefordert_von = ? AND ursprung = '' "
                        f"AND auswahl = '' AND story IN ({kern.NACHFAHREN_SQL}) ORDER BY rowid", (produkt, kopf, suite, ANFORDERER, ziel)).fetchall()
    if any(z["zustand"] in messlauf.OFFEN for z in zeilen):
        return ""
    if sum(_zaehlt_zur_grenze(z, m) for z in zeilen) >= prueflauf.ROT_MAX + NACHLAUF_TAGE:
        return "ende"
    return "ja" if len(zeilen) < prueflauf.ROT_MAX or (zeilen[-1]["beendet"] or "")[:10] < kern.jetzt_iso()[:10] else ""


def _ende_melden(db, ziel, produkt, kopf, suite, m):
    """Einmal je Ziel, Suite, Kopf und Definition: Die Plattform misst an diesem Kopf nicht weiter. Der Stab bringt es zu Gruender."""
    import bus
    import prueflauf
    marke = f"Suite {suite} in {produkt} am Stand {kopf[:12]}, Definition {prueflauf.definition_sha(prueflauf.pruefungen(m).get(suite))[:12]}"
    if db.execute("SELECT 1 FROM nachrichten WHERE von = 'takt' AND vorgang = ? AND instr(inhalt, ?) > 0", (ziel, marke)).fetchone():
        return
    text = (f"Ziel {ziel}: {marke}, kein Messlauf gilt als Auswertung, auch nicht nach {NACHLAUF_TAGE} weiteren Läufen. Die Plattform fordert hier keinen "
            "mehr an, und das Zielkriterium bleibt `auswertung_fehlt`, bis der Hauptzweig weitergeht oder die Definition der Prüfung sich ändert. Den Grund zeigt `./firma messlaeufe`.")
    bus.systemnachricht(db, "takt", "stabs-agent", bus.meldung_code("stabs-agent"), ziel, text)


def _infra_melden(db, ziel, produkt, kopf, suite):
    """Einmal je Ziel, Suite und Kopf: So viele Läufe wie bis zur Obergrenze endeten ohne Urteil. Die Plattform misst weiter; nur erfahren soll es der Stab."""
    import bus
    import prueflauf
    anzahl = db.execute("SELECT COUNT(*) FROM messlaeufe WHERE produkt = ? AND commit_hash = ? AND pruefung = ? AND angefordert_von = ? AND ursprung = '' AND auswahl = '' "
                        f"AND zustand = 'fehler' AND story IN ({kern.NACHFAHREN_SQL})", (produkt, kopf, suite, ANFORDERER, ziel)).fetchone()[0]
    marke = f"Suite {suite} in {produkt} am Stand {kopf[:12]}, Infrastrukturfehler"
    if anzahl < prueflauf.ROT_MAX + NACHLAUF_TAGE or db.execute("SELECT 1 FROM nachrichten WHERE von = 'takt' AND vorgang = ? AND instr(inhalt, ?) > 0",
                                                                (ziel, marke)).fetchone():
        return
    text = (f"Ziel {ziel}: {marke}: {anzahl} Messläufe endeten ohne Urteil. Die Plattform misst weiter, höchstens einmal je Kalendertag. Nichts davon zählt als "
            "erfüllt, das Zielkriterium bleibt `auswertung_fehlt`, bis ein Lauf ein Urteil hat. Den Grund zeigt `./firma messlaeufe`.")
    bus.systemnachricht(db, "takt", "stabs-agent", bus.meldung_code("stabs-agent"), ziel, text)


def messen(m):
    """Je Durchgang des Takts, ohne Modell: Ist unter einem Ziel alles am Ende und mindestens ein Kind abgenommen, und ist ein Kriterium mit Pflichttestliste
    nicht `erfuellt`, fordert die Plattform je verlangter Suite ohne geltenden Lauf am Kopf des Hauptzweigs einen vollen Lauf an, an der jüngsten abgenommenen
    Story des Produkts. Git außerhalb der Transaktion. Unter STOP nichts. Liefert die Kennungen der angeforderten Läufe."""
    import backlog
    import messlauf
    if kern.stop_aktiv():
        return []
    vorhaben, neu = [], []
    with kern.lesen() as db:
        ziele = [z["id"] for z in db.execute("SELECT id FROM eintraege WHERE ebene = 'ziel' AND status = 'bereit' ORDER BY rowid").fetchall()]
        for ziel in ziele:
            unten = db.execute(f"SELECT status FROM eintraege WHERE id IN ({kern.NACHFAHREN_SQL})", (ziel,)).fetchall()
            if all(z["status"] in backlog.ENDE for z in unten) and any(z["status"] == "abgenommen" for z in unten):
                verlangt = _verlangt(db, ziel, m)
                for produkt, liste in verlangt if _offen(db, ziel, verlangt, m) else ():  # sonst gälte kein Lauf
                    kopf = _kopf(produkt)
                    vorhaben += [(ziel, produkt, kopf, s) for s in liste if kopf and _lauf(db, ziel, produkt, kopf, s, m) is None]
    for ziel, produkt, kopf, suite in vorhaben:
        with kern.transaktion() as db:
            story = db.execute("SELECT e.* FROM eintraege e JOIN berichtsstaende b ON b.story = e.id AND b.runde = e.runde "
                               f"WHERE b.produkt = ? AND e.status = 'abgenommen' AND e.id IN ({kern.NACHFAHREN_SQL}) ORDER BY e.rowid DESC LIMIT 1",
                               (produkt, ziel)).fetchone()
            faellig = _faellig(db, ziel, produkt, kopf, suite, m) if story is not None else ""
            if story is not None and faellig != "ende":
                _infra_melden(db, ziel, produkt, kopf, suite)
            if faellig == "ende":
                _ende_melden(db, ziel, produkt, kopf, suite, m)
            elif faellig:
                neu.append(messlauf._anlegen(db, dict(story), ANFORDERER, produkt, kopf, suite, [])["id"])
    return neu


def pruefen(db, eintrag, schluessel, status):
    """Vor `ergebnisse.ergebnis_schreiben` auf den Wegen von Mensch, Stab und Architekt, in deren Transaktion. Liefert {produkt, commit_hash} für das Ergebnis und
    unter `nachweis` die Angaben für die Kette; leer, wo nichts zu prüfen ist. Verweigert `auswertung_fehlt` und `auswertung_abweichend`."""
    zeile = db.execute("SELECT ebene FROM eintraege WHERE id = ?", (eintrag,)).fetchone()
    leer = {"ergebnis": {}, "nachweis": {}}
    if status not in ("erfuellt", "nicht_erfuellt") or zeile is None or zeile["ebene"] != "ziel":
        return leer
    liste = pflichttestliste(db, eintrag, schluessel)
    if not liste:
        return leer
    a = auswerten(db, eintrag, schluessel, liste)
    if a is None:
        raise kern.Verweigert("auswertung_fehlt", kriterium=f"{eintrag}:{schluessel}", pflichttests=len(liste))
    if a["ergebnis"] != status:
        raise kern.Verweigert("auswertung_abweichend", kriterium=f"{eintrag}:{schluessel}", auswertung=a["ergebnis"], messlauf=a["laeufe"][0]["messlauf"],
                              gruende=a["grund"][:20])
    erster, *weitere = [{k: lauf[k] for k in ("messlauf", "commit", "sha256_junit", "sha256_liste")} for lauf in a["laeufe"]]
    staende = {(lauf["produkt"], lauf["commit"]) for lauf in a["laeufe"]}  # am Ergebnis steht ein Stand; mehrere stehen nur in der Kette
    return {"ergebnis": dict(zip(("produkt", "commit_hash"), staende.pop())) if len(staende) == 1 else {},
            "nachweis": {"auswertung": {**erster, **({"weitere": weitere} if weitere else {})}}}
